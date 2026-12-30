#!/usr/bin/env python3
"""Update the trending-local-llms data store and regenerate README.md.

Behavior (see AGENTS.md):
  - Fetch X posts mentioning local LLMs via the lightbrd.com mirror.
  - Merge new engagement + per-engine t/s into data/models.json.
  - Sort: trending (last 7 days) -> recent (last 30 days) -> stale (>30 days).
  - Regenerate README.md from the store.
  - If the source is unreachable, preserve last-known data and exit 0 with a
    warning (never blank data). Set STRICT=1 to exit non-zero on fetch failure.

Run:  python3 scripts/update_trending.py [--dry-run] [--no-fetch]
"""
from __future__ import annotations

import argparse
import calendar
import copy
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Callable

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from hf_id import normalise as normalise_hf  # noqa: E402  (one HF-id definition)
from model_type_rollup import group_of  # noqa: E402  (one model-family mapping, #1246)
from query_vocab import CURATED as QUERY_VOCAB  # noqa: E402  (one curated vocabulary, #858)
# Allow tests to run the make targets against a small fixture in a temp dir
# instead of the real data/ tree. When set, all data paths resolve under it.
_DATA_DIR = Path(os.environ.get("TRENDING_DATA_DIR", str(ROOT / "data")))
DATA = _DATA_DIR / "models.json"
MEASUREMENTS = _DATA_DIR / "measurements.json"
POSTS = _DATA_DIR / "posts.json"
README = Path(os.environ.get("TRENDING_README", str(ROOT / "README.md")))
SCRAPE_DIR = _DATA_DIR / "scrape"
SNAPSHOT_DIR = _DATA_DIR / "snapshots"
RAW_DIR = _DATA_DIR / "raw"
# The append-only ingest-refusal LEDGER (issue #888): every measurement a refusal seam
# drops — fabricated engine (#458), misattribution (#468), cross-model copy (#702),
# weight contradiction (#615) — is recorded here with its backend, model, engine, reason
# and source post, so `make data-gaps` can tell "refused at ingest" from "never
# captured". Rule 3b: entries are only ever APPENDED; the file is never rewritten or
# truncated, and an unreadable ledger is never overwritten.
REFUSALS_FILE = _DATA_DIR / "refusals.json"
# Issue #1155: the ledger is DATA, and only a pass that DECLARES a landing may write it.
# `--land-refusals` is that declaration (the Makefile's delivery recipes `_merge`,
# `_merge-fetch` and the `_fix` merge carry it); a validator, a `--dry-run`, a test module
# or an implementation leg that never declares one leaves data/refusals.json BYTE-IDENTICAL,
# so a CI-only PR carries only what its issue implements instead of grown counters on findings
# it never observed. Rule 3b still holds (the delivery only appends or grows counters); the
# refusal itself is still printed in full, and the run summary states the count it did NOT
# land, so "refused N things and wrote nothing" is a loud line and never a silent skip.
# 6d (no dead code): the count a non-declared pass refused is reported by the ingest
# summaries themselves, so nothing here stores it.
#: True only for a process that declared a landing stage (`declare_refusals_landing`).
REFUSALS_LANDING_DECLARED = False


def declare_refusals_landing(declared: bool) -> bool:
    """Declare that THIS process may land the refusals ledger (a delivery stage)."""
    global REFUSALS_LANDING_DECLARED
    REFUSALS_LANDING_DECLARED = bool(declared)
    return REFUSALS_LANDING_DECLARED


def refusals_landing_declared() -> bool:
    """Whether this pass may write the refusals ledger (issue #1155)."""
    return REFUSALS_LANDING_DECLARED

# --- normalised store split (issue #689) -----------------------------------
# The store persisted as THREE files so the measurement volume grows with post
# count, not with every model object:
#   models.json       the catalog (model identity + top-level `engines` registry
#                     + per-model `engagement` aggregate), NO inline engines[].
#   measurements.json keyed by model_id -> list of {engine, tps, hardware, quant,
#                     date, source_post, [footprint…]} measurement rows, NO
#                     engagement counters on the row.
#   posts.json        keyed by source_post URL -> {date, likes, comments,
#                     reshares, views, interactions}; engagement published once
#                     and referenced by measurement rows (the #463/#525 loss fix).
# flatten() reconstructs the exact pre-split in-memory store (models with inline
# engines[]) so every reader (render_readme, sort_models, ingest, validate)
# keeps operating on the flat shape; split_store() is its inverse. The additive
# guard (validate.check_no_value_loss) runs against flatten(catalog, measurements,
# posts) so nothing is lost in the split.
_MEASUREMENT_COUNTERS = ("likes", "comments", "reshares", "views", "interactions")
_MEASUREMENT_FOOTPRINT = ("weight_gb", "context_tokens", "system_ram_min",
                          "storage_offload", "engine_min_version")


def _measurement_identity(e: dict) -> tuple:
    """Identity of a measurement row, excluding engagement counters: the split
    is lossless exactly when every (model, engine, tps, hardware, date,
    source_post, footprint) tuple survives flatten(). Counters move to
    posts.json and may only grow (AGENTS §2.3b), so they are not identity."""
    parts = ["engine", "tps", "hardware", "quant", "date", "source_post"]
    parts += [k for k in _MEASUREMENT_FOOTPRINT if k != "source_post"]
    key = tuple((k, str(e.get(k, ""))) for k in parts)
    return key


def flatten_store(catalog: dict, measurements: dict, posts: dict) -> dict:
    """Reconstruct the pre-split flat store: each model carries its inline
    `engines[]` rows with engagement counters resolved from posts.json.

    A measurement row is `{engine, tps, hardware, quant, date, source_post,
    [footprint…]}` (no counters); flatten() splices back the counters of its
    source_post from posts.json. Bars/rows whose source_post has no post entry
    (a mirror link / profile page) resolve engagement to 0 — never a penalty.
    """
    store = copy.deepcopy(catalog)
    for m in store["models"]:
        rows = []
        for r in measurements.get(m.get("id", ""), []) or []:
            row = dict(r)
            p = posts.get(row.get("source_post", "")) or {}
            for c in _MEASUREMENT_COUNTERS:
                row[c] = int(p.get(c) or 0)
            rows.append(row)
        m["engines"] = rows
    return store


def load_store() -> dict:
    """Load the store for every reader (issue #697 switch-over).

    Reads the three files of the normalised store — `data/models.json` (the catalog,
    no inline `engines[]`), `data/measurements.json` and `data/posts.json` — and returns
    the FLAT in-memory shape every existing reader (render_readme, sort_models, ingest,
    validate) operates on, via `flatten_store(catalog, measurements, posts)`.

    Legacy / temp-dir stores that were written before the split (a flat `models.json`
    with inline `engines[]` and no measurements/posts files) load unchanged as-is, so
    `make _merge` fixtures and snapshots stay readable. A store whose split files are
    missing falls back to the flat store exactly as it was written.
    """
    store = json.loads(DATA.read_text())
    if MEASUREMENTS.exists() and POSTS.exists():
        measurements = json.loads(MEASUREMENTS.read_text())
        posts = json.loads(POSTS.read_text())
        return flatten_store(store, measurements, posts)
    return store


def split_store(store: dict) -> tuple[dict, dict, dict]:
    """Split a flat store into (catalog, measurements, posts).

    - catalog: model rows with `engines[]` removed (everything else kept).
    - measurements: {model_id: [{engine, tps, hardware, quant, date, source_post,
      [footprint…]}]} — counters stripped off the row.
    - posts: {source_post: {date, likes, comments, reshares, views, interactions}}.
      Engagement is AGNOSTIC to which model row first reported it: a corrected
      like count edits ONE post entry and every referencing model sees it. For a
      post referenced by several rows the stored counters are the MAX across them
      (counters only ever grow, AGENTS §2.3b), so flatten() can never shrink a
      counter that a snapshot recorded.
    """
    catalog = copy.deepcopy(store)
    measurements: dict[str, list[dict]] = {}
    posts: dict[str, dict] = {}
    for m in catalog.get("models", []):
        mid = m.get("id", "")
        rows = []
        for e in m.get("engines", []):
            row = {k: v for k, v in e.items() if k not in _MEASUREMENT_COUNTERS}
            rows.append(row)
            sp = e.get("source_post", "")
            if sp:
                p = posts.setdefault(sp, {"date": e.get("date", "")})
                if not p.get("date") and e.get("date"):
                    p["date"] = e["date"]
                for c in _MEASUREMENT_COUNTERS:
                    p[c] = max(int(p.get(c) or 0), int(e.get(c) or 0))
        measurements[mid] = rows
        m.pop("engines", None)
    return catalog, measurements, posts

# Four backend search groups (last-3-day window), refined by live probing (Sep 28
# 2026; AMD Oct 2 2026) for maximum matches per backend. NVIDIA/CUDA and
# Apple/Metal carry most of the signal; CPU is sparse on X (offload-capable
# engines like FreeToken and llama.cpp-cpu surface under the CUDA/engine
# queries); AMD/ROCm posts name the card (RX 7900 XTX, RX 9070 XT, Strix Halo)
# far more often than the API. The General catch-all group was removed; the
# Hermes refresh drives the live search. Keys are BACKENDS names.
SEARCH_GROUPS = {
    "CUDA": [
        "rtx tokens per second llm",
        "rtx 3090 tokens per second qwen",
        "rtx 5090 32gb tokens per second",
        "rtx 4090 tokens per second llm",
        "rtx 3090 vs 5090 27b tokens",
        # Gaming-PC low end (issue #337): the 8/12/16 GB cards a regular person
        # owns. Every card query above named 24/32 GB, so the tier tables would
        # have been honest and empty exactly where the low-end reader looks.
        # These strings are the ones the `_search-nvidia` prompt carries, and
        # `tests/test_smoke_search.py` keeps prompt and smoke list identical.
        "rtx 3060 tokens per second",
        "rtx 4060 tokens per second",
        "rtx 4060 ti 16gb tokens per second",
        "rtx 4070 tokens per second",
        "8gb vram llm tokens per second",
        "16gb vram llm tokens per second",
        "freetoken gpu llm tokens per second",
        "bonsai 2 ternary 27b tokens",
        "qwen3.8-27b dflash speculative tokens",
        "open weight llm benchmark gpu",
    ],
    "Metal": [
        "mlx tokens per second",
        "mlx apple silicon tokens per second model",
        "mac m4 mlx local llm tokens per second",
        "mlxfast bonsai tokens per second",
        "tensorfold dflash mlx qwen tokens per second",
        "mac m series local llm tokens per second",
    ],
    "CPU": list(QUERY_VOCAB["cpu"]),  # one home (#858): the fetch sampling IS the leg vocabulary
    "ROCm": [
        "rx 7900 xtx tokens per second",
        "rx 9070 xt tokens per second",
        "rocm tokens per second",
        "llama.cpp vulkan amd tokens",
        "strix halo tokens per second",
        "rx 7900 xtx qwen",
        # AMD gaming-PC low end (issue #337): the 8/16 GB Radeon cards a regular
        # person owns. Kept identical to the `_search-amd` prompt list.
        "rx 7600 tokens per second",
        "rx 6600 tokens per second",
        "rx 9060 xt tokens per second",
        "radeon 8gb vram llm tokens per second",
    ],
}

# The Hermes search legs: raw-snapshot backend name (Makefile `_search-<leg>`,
# `--write-raw <leg>`, data/raw/<leg>-<UTC>.json, CI matrix entry, smoke
# BACKEND=<leg>) -> the README backend table its figures mostly land in. ONE
# list: tests/test_amd_backend.py asserts every place that wires a leg (Makefile,
# both workflows, smoke, search contract, self-correct) carries exactly these.
SEARCH_LEGS = {"nvidia": "CUDA", "metal": "Metal", "cpu": "CPU", "amd": "ROCm"}
USER_AGENT = "trending-local-llms-bot/1.0 (research-index)"

# --- query coverage (issue #264) --------------------------------------------
# The searches were a fixed keyword list that named no model: of 24 queries the
# ONE model-specific one named qwen3.8-27b, and none named Strata. So every
# figure for the model topping the trend list arrived incidentally — a generic
# card query happened to surface a post mentioning it — and the pipeline could
# not tell "no such measurement exists" from "we never looked", so a higher one
# upstream could never enter. The trending models are therefore added to the
# query set FROM THE STORE, and `query_names_model()` decides whether any query
# names a model: ONE implementation (rule 6d), read by the search prompts, the
# coverage guard and its tests, so they can never disagree.
QUERY_TOP_N = 10
MODEL_QUERY_SUFFIX = "tokens per second"

# The AGED half of the same query set (the issue this change implements): the
# query derivation above names only the TOP-N TRENDING models. A model that
# drops out of the trending window is then named by no `<id>` query ever again —
# so its ranked-dimension gaps can never close and its stale measurement ages
# with nothing to refresh it, exactly where the README's Recent and Stale tables
# still show it. The store's retention rule (AGENTS 2.3) keeps the row; the
# collection logic never re-visits it. So a bounded sample of the AGING store —
# the models with the OLDEST newest measurement date, a proxy for "most needs a
# fresh search" — gets the SAME throughput + footprint query pair, appended to
# every leg like the top-N ones. `QUERY_AGED_N` is the size of that sample.
QUERY_AGED_N = 10

# --- the FOOTPRINT half of the same query set (tech-debt
# `ranked-gaps-need-new-search-data`, filed while implementing #395) ----------
# Naming a model asked for its throughput and nothing else, so a post that
# answered it could legitimately state no VRAM, weights, context window or
# engine build — and the ranked dimension gaps (`context_tokens`,
# `engine_min_version`, `weight_gb`, `system_ram_min`, `storage_offload`) are
# dominated by models whose CAPTURED posts state no such figure: measured on
# this tree, re-reading every `data/raw/*.json` for the missing models finds
# 0-5 per dimension, i.e. the store is not dropping data, the data was never
# captured. So each ranked model gets a second, dedicated FOOTPRINT query as
# well; the throughput query is kept (a model's t/s is the point of the row).
# Issue #460: the suffix asked for four dimensions while the analysis RANKS five —
# `storage_offload` (59 models missing) and `engine_min_version` (35) were named by NO
# query at all, so "no such measurement exists" and "we never looked" stayed identical
# for them. The suffix now asks every ranked dimension; `dimensions_not_asked()` below
# and `make query-coverage` fail loudly if a future dimension outruns the suffix.
MODEL_FOOTPRINT_SUFFIX = "vram ram context weights offload engine version"

#: The word each ranked gap dimension is ASKED BY in the footprint query. A dimension
#: the analysis ranks that has no token here is a query-set gap (issue #460), and an
#: unknown key is checked by its own name so a new dimension can never slip through
#: unasked.
DIMENSION_ASK_TOKENS = {
    "weight_gb": "weights",
    "context_tokens": "context",
    "system_ram_min": "ram",
    "storage_offload": "offload",
    "engine_min_version": "version",
}


def dimensions_not_asked() -> list[str]:
    """Ranked gap dimensions that NO footprint query asks for (issue #460).

    The gap dimensions live in ONE place (`data_gap_analysis.DIMENSIONS`, rule 6d);
    this reads them and the suffix and names the ones no query asks for. Empty is the
    contract; non-empty is what `make query-coverage` turns red."""
    import data_gap_analysis as gaps
    asked = MODEL_FOOTPRINT_SUFFIX.lower()
    keys = [str(d["key"]) for d in gaps.DIMENSIONS]
    return [key for key in keys if DIMENSION_ASK_TOKENS.get(key, key) not in asked]


def _query_key(text) -> str:
    """Comparison form: lowercased, every run of non-alphanumerics collapsed to
    '-'. So 'Qwen3.8-Flash-Next 125B' and 'qwen3.8-flash-next-125b' compare
    equal, and a SIBLING ('qwen3.8-27b') can never match by accident."""
    return re.sub(r"[^a-z0-9]+", "-", str(text or "").lower()).strip("-")


def model_query(m: dict) -> str:
    """The query that names ONE model, built from the model's own id."""
    return f"{m.get('id', '')} {MODEL_QUERY_SUFFIX}"


def footprint_query(m: dict) -> str:
    """The query that names ONE model AND asks for its memory footprint.

    The throughput query above asks for a t/s figure; this one asks for the
    dimensions the store ranks as gaps (`vram`, system `ram`, `context` window,
    weight footprint), so a post that states one can actually be found. Built
    from the same id, so it names the same model and never a sibling."""
    return f"{m.get('id', '')} {MODEL_FOOTPRINT_SUFFIX}"


# Canonical quant-tag vocabulary (issue #1901). The `quant` field is free-text
# prose the source post wrote; these patterns derive a canonical quant-family
# token from the LEADING token ONLY, so an ambiguous prose ("0.43GB ternary …",
# "131K context", "MiaAI_lab's one-click kit, …") yields None — never a
# misattributed tag (rule 2: a figure only the post gives, never invented or
# guessed). The Unsloth "UD-" prefix is grouped with its base token (UD-Q3_K_XL
# and Q3_K_XL are one quant family); the token is upper-cased for determinism.
_QUANT_TAG_PATTERNS: "list[tuple[re.Pattern, Callable[[re.Match], str]]]" = [
    # GGUF / IQ quants, optionally UD- prefixed: Q4_K_M, Q8_0, IQ2_XXS, UD-Q3_K_XL …
    (re.compile(r"^(?:UD-)?(IQ\d[A-Z0-9_]*|Q\d(?:_[A-Z0-9]+)+)", re.IGNORECASE),
     lambda m: m.group(1).upper()),
    # explicit bit widths: "4-bit", "~2.4-bit", "2.00-bit" → "2.4-bit" / "2-bit"
    (re.compile(r"^~?(\d+(?:\.\d+)?)\s*-bit", re.IGNORECASE),
     lambda m: f"{m.group(1)}-bit"),
    # ternary / 1.58-bit families (Bonsai-style ternary weights)
    (re.compile(r"^ternary\b", re.IGNORECASE), lambda m: "ternary"),
    # Weyl/WQ activation quantization: W4A16, W8A16 …
    (re.compile(r"^(W\dA\d+)\b", re.IGNORECASE), lambda m: m.group(1).upper()),
    # float formats: FP16, BF16, FP8, FP4
    (re.compile(r"^(FP16|BF16|FP8|FP4)\b", re.IGNORECASE), lambda m: m.group(1).upper()),
    # ExLlama formats: EXL3, EXL2
    (re.compile(r"^(EXL\d)\b", re.IGNORECASE), lambda m: m.group(1).upper()),
]


def canonical_quant_tag(quant) -> "str | None":
    """The canonical quant-family token a measurement row ran in, or ``None``.

    Issue #1901: ``quant`` is free-text prose, so a quant is invisible to
    queries — two quants of one model cannot be joined, filtered or ranked.
    This normalizes the LEADING known quant token (what the post actually
    wrote) into a canonical family tag (``Q4_K_M``, ``IQ2_XXS``, ``2-bit``,
    ``ternary``, ``W4A16``, …). Prose that leads with a weight, a context
    window, a model name or anything other than a known quant token yields
    ``None`` — an honest "unextracted", never a guess (rule 2). Deterministic:
    the same prose always yields the same tag, and the tag always traces to the
    post's own text (nothing is derived from a card name or a spec sheet).
    """
    if not quant:
        return None
    text = str(quant).strip()
    for pattern, canon in _QUANT_TAG_PATTERNS:
        m = pattern.match(text)
        if m:
            return canon(m)
    return None


def query_names_model(query: str, m: dict) -> bool:
    """True when `query` names THIS model — by its own id, never a sibling's.

    A model with no usable id is named by nothing (an empty key must never
    match every query): that is the case the coverage guard turns red."""
    key = _query_key(m.get("id"))
    return bool(key) and key in _query_key(query)


def trending_models(store: dict, today: datetime | None = None) -> list[dict]:
    """The store's trending band in the store's own rank order, so 'top N'
    means the same thing here as it does in the README."""
    today = today or now_utc()
    band = [m for m in (store.get("models") or []) if model_band(m, today) == 0]
    return sorted(band, key=lambda m: (
        -(m.get("engagement") or {}).get("trend_score", 0),
        -(m.get("engagement") or {}).get("posts_7d", 0),
        -local_decode_tps(m),
        str(m.get("name", "")).lower(),
    ))


def derived_queries(store: dict, top_n: int = QUERY_TOP_N) -> list[str]:
    """One query naming each of the top-N trending models (its throughput)."""
    return [model_query(m) for m in trending_models(store)[:max(0, int(top_n))]]


def footprint_queries(store: dict, top_n: int = QUERY_TOP_N) -> list[str]:
    """One FOOTPRINT query for each of the top-N trending models.

    Separate from `derived_queries()` on purpose: that one's contract is "one
    throughput query per model" (and its guard asserts it), while this one asks
    the ranked models' posts for the memory footprint the store ranks as a
    gap. Both are appended to every leg by `all_search_queries()`."""
    return [footprint_query(m) for m in trending_models(store)[:max(0, int(top_n))]]


def newest_measurement_date(m: dict) -> str:
    """The newest measurement date of a model, or '' when it has none.

    A model with no measurement at all is the MOST aged — it is exactly the row
    a reader still sees with nothing to refresh it — so '' sorts before any real
    date in `aged_models()`."""
    dates = [str(e.get("date", "")) for e in (m.get("engines") or [])
             if re.match(r"^\d{4}-\d{2}-\d{2}$", str(e.get("date", "")))]
    return max(dates) if dates else ""


def aged_models(store: dict, n: int = QUERY_AGED_N) -> list[dict]:
    """The aging store: the N non-trending models with the OLDEST newest
    measurement date (a model with no measurement is the most aged).

    These are exactly the models rule 6o's top-N derivation stopped covering — a
    row that dropped out of the trending window and is then named by no query
    again, while the README's Recent and Stale tables still show it. Only models
    with a usable id are searchable (an empty key is named by nothing, the
    vacuous-match guard), so those are the only candidates."""
    today = now_utc()
    n = max(0, int(n))
    pool = [m for m in (store.get("models") or [])
            if model_band(m, today) != 0 and _query_key(m.get("id"))]
    pool.sort(key=lambda m: (bool(newest_measurement_date(m)),
                             newest_measurement_date(m)))
    return pool[:n]


def aged_derived_queries(store: dict, aged_n: int = QUERY_AGED_N) -> list[str]:
    """One throughput query naming each of the AGED models (same shape as the
    top-N `derived_queries()`, so a recent/`stale` row can surface a fresh post)."""
    return [model_query(m) for m in aged_models(store, aged_n)]


def aged_footprint_queries(store: dict, aged_n: int = QUERY_AGED_N) -> list[str]:
    """One FOOTPRINT query for each AGED model — the dimension gaps of a stale
    row are the ones a fresh search is the only fix for (issue #414)."""
    return [footprint_query(m) for m in aged_models(store, aged_n)]


def all_search_queries(store: dict, top_n: int = QUERY_TOP_N,
                       aged_n: int = QUERY_AGED_N) -> dict[str, list[str]]:
    """The curated SEARCH_GROUPS with the derived model queries appended to
    EVERY leg — a model's figure can be measured on any backend and the legs run
    in parallel, so each leg asks for the ranked models as well as its hardware
    keywords. Both halves of the derived set are appended (the throughput query
    and the footprint query — the dimension gaps are acquisition gaps), for the
    TOP-N trending models AND the QUERY_AGED_N most-aged models (issue this
    change implements: a row that left the trending window is re-queried too,
    or its gaps can never close). The curated base is kept, never replaced."""
    derived = (derived_queries(store, top_n) + footprint_queries(store, top_n)
               + aged_derived_queries(store, aged_n)
               + aged_footprint_queries(store, aged_n))
    return {backend: list(queries) + derived for backend, queries in SEARCH_GROUPS.items()}


def uncovered_models(store: dict, top_n: int = QUERY_TOP_N,
                     aged_n: int = QUERY_AGED_N) -> list[dict]:
    """The ranked models (TOP-N trending + QUERY_AGED_N most-aged) that NO query
    in the set names — the gap the coverage guard makes loud, separable from a
    query that ran and found nothing. Empty when the derivation works; non-empty
    when it does not."""
    queries = [q for queries in all_search_queries(store, top_n, aged_n).values()
               for q in queries]
    return [m for m in (trending_models(store)[:max(0, int(top_n))]
                        + aged_models(store, aged_n))
            if not any(query_names_model(q, m) for q in queries)]

STRICT = os.environ.get("STRICT") == "1"

def now_utc() -> datetime:
    return datetime.now(timezone.utc)

DEFAULT_FETCH_TIMEOUT = 30.0
FETCH_TIMEOUT = DEFAULT_FETCH_TIMEOUT


def fetch_lightbrd(query: str) -> str:
    """Fetch one lightbrd search page. Raises on failure; caller decides.

    Uses the Firecrawl scrape API when FIRECRAWL_API_KEY is set (it renders
    through Cloudflare and returns real lightbrd posts). Falls back to plain
    urllib otherwise (which lightbrd usually blocks with HTTP 403)."""
    url = "https://lightbrd.com/search" "?f=tweets&q=" + urllib.parse.quote(query)
    fc_key = os.environ.get("FIRECRAWL_API_KEY", "").strip()
    if fc_key:
        return fetch_via_firecrawl(url, fc_key)
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=FETCH_TIMEOUT) as resp:
        return resp.read().decode("utf-8", "replace")


#: Firecrawl's scrape endpoint. Overridable so a test can point the REAL client
#: at a REAL local server (`ENGINE_REGISTRY_META_FILE` is the same seam), never a
#: stub of this function — the request we build is what the test asserts on.
DEFAULT_FIRECRAWL_SCRAPE_URL = "https://api.firecrawl.dev/v1/scrape"


def firecrawl_scrape_url() -> str:
    return (os.environ.get("FIRECRAWL_SCRAPE_URL", "").strip()
            or DEFAULT_FIRECRAWL_SCRAPE_URL)


class FirecrawlError(RuntimeError):
    """The fetch did not come back with a usable page. Base class, so `gather_x`
    can tell a fetch failure apart from an unrelated bug."""


class FirecrawlRefusal(FirecrawlError):
    """Firecrawl ANSWERED and refused: no credits, a bad key, a banned target, a
    `success: false` payload, a body that is not a scrape result, or a bot wall.
    The mirror was never reached — OUR configuration/quota, so the live check
    must keep failing until it is fixed."""


class UpstreamOutage(FirecrawlError):
    """The scrape path is down — EXTERNAL, not our key/quota/code. Two shapes:
    Firecrawl scraped fine and the page IS an error page FROM THE TARGET
    (`metadata.statusCode >= 500`, Cloudflare's "Error code 502"), or Firecrawl's
    OWN endpoint answered HTTP 410 Gone / 5xx (the scrape source is gone or the
    endpoint down — issue #1919). Either way the mirror/scrape path is down and
    the live check must say so instead of blocking every open PR (issue #291)."""


#: Cloudflare's own error-page wording and its 5xx landing link, in the markdown
#: Firecrawl hands back. Measured on 2026-10-16, when lightbrd.com was 502:
#: `# Bad gatewayError code 502 … Visit [cloudflare.com](…/5xx-error-landing…)`.
_UPSTREAM_ERROR_PAGE = re.compile(r"Error code 5\d\d|/5xx-error-landing", re.I)


def _upstream_status(data: dict, body: dict) -> int | None:
    """The HTTP status the TARGET answered with, as Firecrawl reports it.

    Firecrawl answers HTTP 200 ITSELF and wraps the fetched page's real status in
    `data.metadata.statusCode` — which is exactly how a 502 mirror looks like a
    successful scrape.
    """
    raw_meta = data.get("metadata")
    meta: dict = raw_meta if isinstance(raw_meta, dict) else {}
    for value in (meta.get("statusCode"), data.get("statusCode"), body.get("statusCode")):
        if isinstance(value, (int, str)) and str(value).strip().isdigit():
            return int(value)
    return None


def fetch_via_firecrawl(url: str, api_key: str) -> str:
    """Fetch a page through Firecrawl's scrape API (renders JS, passes
    Cloudflare, which raw urllib cannot). Raises when the scrape did not
    actually return a page — the caller's `gather_x` turns that into a
    `[warn]` per query.

    Three outcomes, deliberately distinct (they demand OPPOSITE responses):

    * a REFUSAL — HTTP 200 with `{"success": false, "error": …}` (no credits, a
      banned target, an invalid key), no page at all, or a non-JSON body. The
      mirror was never reached: fix the credential/quota (`FirecrawlRefusal`);
    * an UPSTREAM OUTAGE — the scrape path is down: either the scrape succeeded
      and the page is the TARGET's own error page (Cloudflare 502 `Error code 502`
      / `metadata.statusCode >= 500`), or Firecrawl's OWN endpoint answered HTTP
      410 Gone / 5xx (the scrape source is gone or the endpoint down — issue
      #1919). Nothing of ours is wrong (`UpstreamOutage`);
    * the page.

    Returning a refusal *as if it were a page* made every query "succeed" with
    zero known models, printed no warning at all, and reported `0 model hits` — a
    quiet-search diagnosis for a refused fetch. Collapsing the outage into the
    same silence did the same on every PR for hours (measured 2026-10-16: the
    whole live check finished in 6 s, no `[warn]`, because Firecrawl answered
    `success: true` with the mirror's 502 error page).
    """
    import urllib.error as _uer
    import urllib.request as _ur

    payload = json.dumps({
        "url": url,
        "formats": ["markdown"],
        "onlyMainContent": False,
    }).encode("utf-8")
    req = _ur.Request(
        firecrawl_scrape_url(),
        data=payload,
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {api_key}"},
        method="POST",
    )
    try:
        with _ur.urlopen(req, timeout=max(float(FETCH_TIMEOUT), 5.0)) as resp:
            raw = resp.read().decode("utf-8", "replace")
    except _uer.HTTPError as e:
        # Firecrawl ITSELF answered a non-2xx: the scrape infrastructure is down
        # or gone — NOT our key, quota or query set (unchanged since the last green
        # run). 410 Gone and 5xx are EXTERNAL failures, so excuse them loudly like
        # a mirror outage (issue #291) instead of letting them fall through as a
        # neutral `failed` into the misleading QUIET verdict that reds every PR
        # (issue #1919, measured 2026-12-10: all 35 queries `HTTP Error 410: Gone`,
        # `failed=35 outage=0 refused=0 timeouts=0` → quiet → every open PR blocked).
        # 4xx auth/quota codes (401/402/403) stay OURS and propagate as before.
        if e.code == 410 or e.code >= 500:
            raise UpstreamOutage(
                f"Firecrawl's scrape endpoint answered HTTP {e.code} — the scrape "
                f"source is unreachable or gone (an external failure, not our key "
                f"or query set; issue #1919)") from e
        raise
    try:
        body = json.loads(raw)
    except json.JSONDecodeError as e:
        raise FirecrawlRefusal(f"Firecrawl returned non-JSON ({raw[:200]!r})") from e
    if not isinstance(body, dict):
        raise FirecrawlRefusal(f"Firecrawl returned {raw[:200]!r}, not a scrape result")
    data = body.get("data")
    if not isinstance(data, dict):
        data = {}
    page = data.get("markdown") or data.get("html")
    if body.get("success") is False or not page:
        raise FirecrawlRefusal(
            "Firecrawl refused the scrape: "
            f"{body.get('error') or body.get('details') or raw[:200]!r}")
    # A page that came back is not automatically a page we can read: the target
    # itself may have answered with an error. Firecrawl reports that in
    # metadata.statusCode while answering 200 of its own.
    status = _upstream_status(data, body)
    if status is not None and status >= 500:
        raw_meta = data.get("metadata")
        title = raw_meta.get("title") if isinstance(raw_meta, dict) else ""
        raise UpstreamOutage(
            f"the target answered HTTP {status} ({title or 'error page'})")
    if _UPSTREAM_ERROR_PAGE.search(page):
        raise UpstreamOutage(
            f"the target answered a Cloudflare error page (HTTP {status or '5xx'})")
    if status is not None and status >= 400:
        raise FirecrawlRefusal(
            f"the target answered HTTP {status} — a bot wall Firecrawl's scrape did not pass")
    return page


def extract_models_seen(html: str) -> list[str]:
    """Very light heuristic: any known model token mentioned in the page."""
    known = re.findall(
        r"\b(Qwen3\.\d+(?:-[A-Za-z0-9]+)*|Qwen\d*\s*\d*B|gemma[- ]\d+[ A-Za-z0-9]*|"
        r"Llama\s*\d|\d+B)", html, re.I
    )
    return [m for m in known if m.strip()]


#: A gateway status counts as a transport failure only when it is written as an
#: HTTP status SHAPE, never as a bare digit sequence in prose (issue #1714).
_GATEWAY_STATUS_RE = re.compile(
    r"(?:http(?:\s+(?:error|status))?\s+|(?:status|error)\s*code\s*[:=]?\s*)"
    r"(?:502|503|504|522)\b"
    r"|\b(?:502|503|504|522)\s+"
    r"(?:bad\s+gateway|server\s+error|service\s+unavailable|gateway\s+(?:timeout|error))\b",
    re.I,
)
_TIMEOUT_WORD_TOKENS = (
    "timed out", "timeout", "gateway timeout", "bad gateway",
    "service unavailable", "gateway error",
)


def is_upstream_timeout(exc: BaseException) -> bool:
    """True for a transport-level timeout / gateway failure from the mirror.

    Not an apparently healthy answer and not a credential refusal — the same
    unreachable-mirror class the outage exception covers (issues #291/#1279).

    The gateway family is included because it is the SAME failure seen from the
    transport instead of from Firecrawl's JSON envelope: measured on run
    45526182085, 34 read timeouts plus ONE `HTTP Error 502: Bad Gateway` left
    `timeouts=34 != 35`, the total-outage prong never fired and a dead mirror was
    reported as a QUIET SEARCH — red on every PR's auto-merge (issue #1699).

    The status digits must appear in an HTTP status SHAPE (`HTTP Error 502`,
    `HTTP 522`, `statusCode: 502`, `502 Bad Gateway`, `502 Server Error`), never
    as a bare number in an unrelated reason (`parsed 502 bytes from the page`):
    since #1707 `timeouts > 0` is the sole discriminator of the non-blocking
    outage prong, and a false positive there would remove the `live-smoke` gate
    on auto-merge (issue #1714).
    """
    text = str(exc).lower()
    return bool(_GATEWAY_STATUS_RE.search(text) or any(
        token in text for token in _TIMEOUT_WORD_TOKENS
    ))


def gather_x(store: dict, stats: dict | None = None) -> dict[str, list[str]]:
    """Collect engagement signals per backend group from the lightbrd mirror.
    Returns {backend: [model_tokens_seen]}. Fetches are best-effort; a failed
    query is skipped with a warning and never wipes data.

    `stats`, when passed, is filled with this run's fetch OUTCOMES — how many
    queries there were, how many found a model, and how many failed and WHY
    (`outage` = the target answered an error page, `refused` = Firecrawl did not
    return a page, `failed` = anything else). The caller needs the split: with
    only the hit count, an upstream outage, a broken key and a quiet search are
    the same three words, `0 model hits` (issue #293)."""
    counts = {"queries": 0, "with_hits": 0, "outage": 0, "refused": 0, "failed": 0,
              "outage_status": [], "reasons": [], "timeouts": 0}
    known_names = [m["name"].lower() for m in store["models"]]
    per_backend: dict[str, list[str]] = {}
    for backend, queries in SEARCH_GROUPS.items():
        seen: list[str] = []
        for q in queries:
            counts["queries"] += 1
            try:
                html = fetch_lightbrd(q)
                tokens = extract_models_seen(html)
                # keep only tokens that match a known model (signal, not noise)
                hits = [t for t in tokens if t.lower() in known_names or any(n in t.lower() for n in known_names)]
            except UpstreamOutage as e:
                counts["outage"] += 1
                counts["outage_status"].append(str(e))
                print(f"[warn] {backend} fetch failed for '{q}': {e}")
            except FirecrawlRefusal as e:
                counts["refused"] += 1
                counts["reasons"].append(str(e))
                print(f"[warn] {backend} fetch failed for '{q}': {e}")
            except Exception as e:  # noqa: BLE001
                counts["failed"] += 1
                if is_upstream_timeout(e):
                    counts["timeouts"] += 1
                counts["reasons"].append(str(e))
                print(f"[warn] {backend} fetch failed for '{q}': {e}")
            else:
                if hits:
                    counts["with_hits"] += 1
                seen += hits
        per_backend[backend] = seen
    if stats is not None:
        stats.update(counts)
    return per_backend


def zero_hit_verdict(stats: dict) -> tuple[str, int, list[str]]:
    """Classify a live search that found NO model hits.

    Returns `(kind, exit_code, lines)` where kind is `outage`, `refused` or
    `quiet` — three failures that look identical in a hit count and demand
    OPPOSITE responses:

    * `outage` — EVERY query came back as the target's own error page. The mirror
      is down; nothing of ours is wrong. Loud, and NOT a blocked PR (issue #291:
      `live-smoke` gates `auto-merge`, so an upstream outage used to stop every
      open PR at once).
    * `refused` — Firecrawl did not return a page at all (credits, key, target).
      OUR configuration: still red.
    * `quiet` — the mirror answered and there is no upstream error, yet no model
      was found: the query set (`SEARCH_GROUPS` + the derived model queries) is
      what to look at. Still red, and it says so rather than blaming the mirror.

    A PARTIAL outage stays `quiet` on purpose: an outage is only excused when every
    query that could be CLASSIFIED is one, so a half-answering mirror cannot slip a
    real regression through as infrastructure noise. A query we could not classify
    at all (`failed` — a transport error, e.g. `Connection refused`) is NOT evidence
    the mirror is healthy: with 23 of 24 queries proving the target's own error page,
    one unclassifiable query must not flip the verdict back to `quiet` and re-block
    every open PR (issue #296)."""
    queries = int(stats.get("queries") or 0)
    outage = int(stats.get("outage") or 0)
    refused = int(stats.get("refused") or 0)
    failed = int(stats.get("failed") or 0)
    timeouts = int(stats.get("timeouts") or 0)
    with_hits = int(stats.get("with_hits") or 0)
    # Queries that returned a REAL page (neither the target's error page, nor a
    # refusal, nor a transport failure). Any of these means the mirror ANSWERED,
    # so an outage can no longer be excused.
    answered = queries - outage - refused - failed
    first_outage = (stats.get("outage_status") or [""])[0]
    first_reason = (stats.get("reasons") or [""])[0]

    # A refusal is OUR configuration (credits/key/target) and always wins.
    if refused:
        return "refused", 1, [
            f"[error] Firecrawl REFUSED the scrape for {refused}/{queries} querie(s): {first_reason}",
            "[error] the mirror was never reached — fix the credential/quota, not the query set",
        ]
    # A TOTAL timeout/522 is the same unreachable mirror as an all-error-page
    # outage: nothing of ours is wrong, and live-smoke gates auto-merge (#291).
    # The discriminator is the SAME as the error-page prong below: at least one
    # recognised transport failure, no answered query, no hit and no refusal.
    # Unclassifiable `failed` queries (Connection refused, DNS, TLS) are NEUTRAL —
    # they prove nothing about the mirror either way, so they must not turn a
    # proven transport outage back into a blocking quiet search (issues #296,
    # #1707). They are still reported in the verdict lines. A PARTIAL timeout is
    # NOT excused — answered > 0 keeps the quiet verdict red.
    if queries and timeouts and not with_hits and not answered and not refused:
        return "outage", 0, [
            f"[outage] the lightbrd mirror is UNREACHABLE: {timeouts}/{queries} queries "
            f"timed out or returned a gateway timeout ({first_reason})",
            "[outage] 0 model hits is EXPECTED here — this is a transport outage, not a quiet "
            "search or a broken key",
            *([f"[outage] {outage} further querie(s) came back as the target's own error page"] if outage else []),
            *([f"[outage] {failed - timeouts} further querie(s) failed for another reason — "
               "not counted against the mirror, but reported (issue #1707)"]
              if failed > timeouts else []),
            "[outage] NOT blocking: bounded by --fetch-timeout so it cannot cancel live-smoke "
            "(issues #291, #296, #1279). Re-run when the mirror recovers.",
        ]
    # The outage is excused when the target's own error page is what every query we
    # could CLASSIFY got, nothing was refused, nothing was found, and no query returned
    # a real page. `failed` queries do not disqualify: they prove nothing about the
    # mirror (issue #296), and they are named rather than hidden.
    if queries and outage and not with_hits and not answered:
        return "outage", 0, [
            f"[outage] the lightbrd mirror is DOWN: {outage}/{queries} queries came back as the "
            f"target's own error page ({first_outage})",
            "[outage] 0 model hits is EXPECTED here — this is NOT a quiet search (the mirror "
            "answered, with an error) and NOT a broken key (Firecrawl answered success:true)",
            *([f"[outage] {failed} further querie(s) failed for another reason ({first_reason}) — "
               "not counted against the mirror, but reported"] if failed else []),
            "[outage] NOT blocking: the live check stays green so an upstream outage cannot stop "
            "every open PR (issues #291, #296). Re-run when the mirror recovers.",
        ]
    return "quiet", 1, [
        f"[error] the mirror answered {answered}/{queries} queries with NO upstream error and "
        "0 model hits — a QUIET SEARCH on a reachable mirror: check the query set "
        "(SEARCH_GROUPS and the derived model queries)",
        *([f"[error] {outage + failed} querie(s) did not answer normally; an outage is only "
           "excused when EVERY query that answered is one (issue #291)"] if outage + failed else []),
    ]


# Search window vs trending window. The three Hermes search prompts fetch a
# last-3-day window (fast daily cadence); the TRENDING band aggregates distinct
# posts over the last 7 days so a model stays Trending on a rolling week of
# engagement, not a single day. Post entries older than RETENTION_DAYS are
# pruned from engagement.seen_posts (the model row itself is never removed).
SEARCH_WINDOW_DAYS = 3
TRENDING_WINDOW_DAYS = 7
RETENTION_DAYS = 30

def _as_post(p) -> dict:
    """Coerce a seen_posts entry to a dict. The search agent occasionally writes
    a bare URL string instead of {'url', 'date'}; normalize it so downstream
    code (dedupe/prune/recompute) never crashes on a str. Dicts pass through."""
    if isinstance(p, dict):
        return p
    if isinstance(p, str):
        return {"url": p, "date": ""}
    return {"url": "", "date": ""}


def _post_date(post) -> str:
    return _as_post(post).get("date", "") or ""


_POST_URL = re.compile(r"/status(?:es)?/\d+")

# Per-post engagement fields carried on seen_posts entries (and measurements).
_POST_SIGNALS = ("likes", "comments", "reshares", "views")


def _is_post_url(url: str) -> bool:
    """True for a URL that identifies ONE X post (…/status/<id>). The search
    agent often records a placeholder instead (https://lightbrd.com/ or a
    profile page) — those identify nothing and must not be deduped by URL."""
    return bool(_POST_URL.search(url or ""))


def fabricated_post_signal_reason(measurement: dict) -> str | None:
    """Why a measurement's engagement counts cannot come from its source_post — or None.

    A count (likes / comments / reshares / views) is a measurement OF a post. When the
    row's `source_post` identifies no post (a bare mirror link, a profile page, nothing)
    AND the row carries a positive count, the count cannot be traced to the post it
    claims: `score_7d` is inflated by a figure nobody can open. A placeholder with NO
    counts is a legitimately low-signal historical row and stays allowed — the same
    carve-out the tech-debt issue states. One implementation, called by ingest AND the
    validator's `check_post_signal` (rule 6d).
    """
    url = str(measurement.get("source_post") or "")
    if _is_post_url(url):
        return None
    counts = {}
    for k in _POST_SIGNALS:
        try:
            counts[k] = int(float(measurement.get(k) or 0))
        except (TypeError, ValueError):
            counts[k] = 0
    if not any(v > 0 for v in counts.values()):
        return None
    return ("its source_post identifies no post (" + (url or "empty") + ") yet it claims "
            + ", ".join(f"{k}={v}" for k, v in counts.items() if v > 0))


def _post_key(p: dict) -> str:
    """Identity of a seen post. A real post URL is its own identity (the same
    post re-scanned across overlapping windows collapses). A placeholder URL
    is keyed by url+date+engine+hardware+quant so distinct measurements that
    share 'https://lightbrd.com/' are not collapsed into one fake post. NEVER
    key on tps: merge_engines rewrites it ('60-91' -> '91'), which used to mint
    a duplicate 'post' on every re-sort (quant/hardware are never rewritten)."""
    url = p.get("url", "")
    if _is_post_url(url):
        return url
    norm = lambda k: (p.get(k) or "").strip().lower()  # noqa: E731
    return f"{url}#{p.get('date', '')}#{p.get('engine', '')}#{norm('hardware')}#{norm('quant')}"


def post_buzz(p: dict) -> float:
    """Trend contribution of ONE distinct post: breadth first, engagement
    log-dampened.
        1 + 0.5*log2(1 + likes + 2*comments + 3*reshares) + 0.25*log10(1 + views)
    Every post counts at least 1, so breadth dominates: a post with <= 10
    interactions is worth < 4 posts (2 likes + 4 comments + 310 views ~ 2.4),
    while a genuinely viral post still stands out (5,000 likes + 10k views ~
    8.2, i.e. about 8 ordinary posts). Unknown counts read as 0 — the base 1,
    never a penalty."""
    import math

    def n(k):
        try:
            return max(0.0, float(p.get(k) or 0))
        except (TypeError, ValueError):
            return 0.0
    inter = n("likes") + 2 * n("comments") + 3 * n("reshares")
    return 1.0 + 0.5 * math.log2(1.0 + inter) + 0.25 * math.log10(1.0 + n("views"))


def dedupe_posts(posts: list) -> list[dict]:
    """Collapse engagement.seen_posts to one entry per distinct post.

    The same X post is re-scanned across overlapping 3-day search windows, so
    without this a single post would inflate the 7-day score on every run.
    Keep the entry with the latest date per post (a re-seen post may carry a
    fresher date); on a date tie keep the one with more engagement. Tolerates
    bare-string entries (coerced to {'url', 'date'})."""
    by_key: dict[str, dict] = {}
    for p in posts:
        p = _as_post(p)
        if not p.get("url", ""):
            continue
        k = _post_key(p)
        cur = by_key.get(k)
        if (cur is None or _post_date(p) > _post_date(cur)
                or (_post_date(p) == _post_date(cur) and _eng_weight(p) > _eng_weight(cur))):
            by_key[k] = p
    return list(by_key.values())


def prune_posts(posts: list, today: datetime, keep_urls=None) -> list[dict]:
    """Drop engagement.seen_posts older than RETENTION_DAYS. The model row is
    never removed — only its stale post history is pruned (AGENTS retention).

    `keep_urls` (optional set of source-post URLs) exempts posts that are still
    the evidence of a STORED measurement (rule 3b — history is never wiped). It
    adds no key or flag to the post entry and does not change the 7-day cutoff:
    an exempted old post stays in seen_posts but is still excluded from `recent`.
    """
    out = []
    for p in posts:
        p = _as_post(p)
        try:
            d = datetime.strptime(_post_date(p), "%Y-%m-%d").replace(tzinfo=timezone.utc)
        except Exception:  # noqa: BLE001
            continue  # unparseable date -> drop the stale/unknown post entry
        if (today - d).days <= RETENTION_DAYS or p.get("url") in (keep_urls or set()):
            out.append(p)
    return out

def recompute_7d_engagement(m: dict, today: datetime) -> None:
    """Recompute the 7-day engagement from post-granularity data.

    seen_posts = stored posts UNION the posts behind the model's own engine
    measurements (so rows that existed before post tracking rank too), deduped
    by post identity and pruned to RETENTION_DAYS. Then, over the posts dated
    within TRENDING_WINDOW_DAYS:
      posts_7d      = number of distinct posts
      score_7d      = sum of _eng_weight(post) — likes + 2*comments +
                      3*reshares + log10(views+1), min 1 per post
      last_7d_likes = posts_7d (kept for back-compat)
    A row with no posts gets zeros — a legacy cumulative counter must never
    dominate the trending rank."""
    eng = m.setdefault("engagement", {})
    # Real posts (…/status/<id>) persist in seen_posts. Placeholder posts are
    # DERIVED state: rebuilt from the current measurements on every sort, so a
    # merge that rewrites a measurement can never leave a stale duplicate.
    stored_real = [p for p in (_as_post(x) for x in eng.get("seen_posts", [])) if _is_post_url(p.get("url", ""))]
    posts = dedupe_posts(stored_real + _collect_seen_posts(m))
    # Rule 3b: a source post of one of the model's OWN stored measurements is
    # history, never wiped by the 30-day retention prune — even when the value
    # that measurement carried was refused at ingest (the post is still the
    # evidence). No new key/flag/list: reuse the measurement URLs already here.
    history_urls = {str(e.get("source_post") or "") for e in m.get("engines", [])
                    if e.get("source_post")}
    posts = prune_posts(posts, today, keep_urls=history_urls)
    eng["seen_posts"] = posts
    cutoff = (today - timedelta(days=TRENDING_WINDOW_DAYS)).strftime("%Y-%m-%d")
    recent = [p for p in posts if _post_date(p) >= cutoff]
    buzz = round(sum(post_buzz(p) for p in recent), 1)
    best = best_decode_in_scope(m) if recent else None
    speed = speed_bonus(_tps_core(best.get("tps"))) if best else 0.0
    eng["posts_7d"] = len(recent)
    eng["buzz_7d"] = buzz
    eng["score_7d"] = buzz  # back-compat alias of buzz_7d
    eng["speed_bonus"] = speed
    eng["trend_score"] = round(buzz + speed, 1)
    # Issue #1182: raise the LEGACY cumulative counters from their OWN source posts.
    # Measured: 56/120 rows carried likes=0 while their seen_posts summed real likes
    # (flash-next: 0 vs 19,516) — a counter that may only grow sitting at 0 while its
    # sources carry values is invisible corruption. MAX, never assignment: an
    # ingest-provided higher value is never lowered (rule 3b). These fields are NOT
    # in any sort key — the rank above uses trend_score/posts_7d — so this repairs
    # the stored data WITHOUT changing the ranking or last_7d_likes semantics.
    # Issue #1182 legacy counters are raised from the RETENTION window only. A
    # rule-3b history post kept solely by `keep_urls` is older than RETENTION_DAYS
    # and was pruned before this fix, so it never fed these counters. Re-running
    # the SAME prune without keep_urls recovers that exact pre-change view (rule
    # 6d — one implementation), keeping stored counters value-for-value stable.
    counted = prune_posts(posts, today)

    def _counter_sum(post_list, counter):
        total = 0
        for p in post_list:
            try:
                total += max(0, int(float(p.get(counter) or 0)))
            except (TypeError, ValueError):
                continue
        return total

    for counter in ("likes", "comments", "reshares", "views"):
        # The retention-only view stays PRIMARY. Fall back to the SAME stored
        # `posts` list only when it carries no signal — a rule-3b history post
        # kept solely by `keep_urls` is older than RETENTION_DAYS and was dropped
        # from `counted`, yet it is still evidence in `seen_posts`. One sum
        # implementation, no new key, no invented value (rule 6d / rule 2).
        sourced = _counter_sum(counted, counter) or _counter_sum(posts, counter)
        try:
            stored = max(0, int(float(eng.get(counter) or 0)))
        except (TypeError, ValueError):
            stored = 0
        # Never introduce a brand-new ZERO key: the contract declares these counters
        # OPTIONAL, and an ingest that invents empty fields breaks the golden fixtures
        # (rule 2 — no invented data). A positive sourced value on a row that lacked
        # the key is real data and is still written; an existing counter is raised.
        if counter not in eng and sourced == 0:
            continue
        eng[counter] = max(stored, sourced)
    eng["last_7d_likes"] = len(recent)
    # last_seen = the newest DATA date (measurement or post), never the time
    # the merge ran: re-ingesting an old raw snapshot used to stamp today and
    # promote a June measurement to 'trending'.
    dates = [d for d in [_post_date(p) for p in posts] + [e.get("date", "") for e in m.get("engines", [])]
             if re.fullmatch(r"\d{4}-\d{2}-\d{2}", d or "")]
    if dates:
        m["last_seen"] = max(dates)

def merge_engagements(store: dict, seen: list[str]) -> tuple[int, int]:
    """Increment last_7d_likes on matched models; return (matched, unknown)."""
    matched = 0
    tokens = [s.lower() for s in seen]
    today = now_utc()
    for m in store["models"]:
        key = (m["name"] + " " + m.get("full_name", "")).lower()
        if any(t in key for t in tokens):
            m["engagement"]["last_7d_likes"] = m["engagement"].get("last_7d_likes", 0) + 1
            m["last_seen"] = today.strftime("%Y-%m-%d")
            matched += 1
    unknown = sum(1 for s in tokens if s not in set(m["name"].lower() for m in store["models"]))
    return matched, unknown

def apply_engine_aliases(m: dict, engines: list[dict] | None = None) -> list[dict]:
    """Rename engines per the model's `engine_aliases` ({posted name: registry
    name}). Bonsai 2's ternary GGUFs only run on the PrismML llama.cpp fork, so
    a post that says 'llama.cpp' must be stored and linked as
    'llama.cpp (PrismML fork)'. Underneath them sits the registry-wide spelling
    map `engine_registry.ENGINE_NAME_ALIASES` (issue #795): a captured spelling
    ('mlx.fast', 'Bonsai Oryon') re-homes to its registered engine on EVERY model,
    not just the row that carried a private alias — the model's own `engine_aliases`
    still win. Applied to `engines` (default: the model's own)
    and to supported_engines; idempotent. Returns the (renamed) engine list."""
    import engine_registry as _er
    aliases = dict(_er.ENGINE_NAME_ALIASES)
    aliases.update(m.get("engine_aliases") or {})
    es = m.get("engines", []) if engines is None else engines
    if not aliases:
        return es
    for e in es:
        if e.get("engine") in aliases:
            e["engine"] = aliases[e["engine"]]
    if engines is None and m.get("supported_engines"):
        seen, out = set(), []
        for name in (aliases.get(x, x) for x in m["supported_engines"]):
            if name not in seen:
                seen.add(name)
                out.append(name)
        m["supported_engines"] = out
    return es


def sort_models(models: list[dict], today: datetime) -> list[dict]:
    """Trending (<=7d) -> recent (<=30d) -> stale (>30d).
    Within a band, sort by last_7d_likes desc, then t/s (numeric) desc.
    Missing dates are treated as trending (conservative, never promoted into stale).
    Also sorts each model's engines newest-date-first so the latest trending
    t/s is always the first/surface figure."""
    for m in models:
        apply_engine_aliases(m)
        m["engines"] = sorted(m.get("engines", []), key=lambda e: e.get("date", ""), reverse=True)
        # recompute the 7-day engagement from distinct posts (dedup + prune)
        recompute_7d_engagement(m, today)

    return sorted(
        models,
        key=lambda m: (
            model_band(m, today),
            -m["engagement"].get("trend_score", 0),
            -m["engagement"].get("posts_7d", 0),
            -local_decode_tps(m),
            m["name"].lower(),
        ),
    )


BANDS = ("trending", "recent", "stale")


def model_band(m: dict, today: datetime) -> int:
    """0 = trending (last_seen within TRENDING_WINDOW_DAYS), 1 = recent (within
    RETENTION_DAYS), 2 = stale. A missing/unparseable date counts as trending
    (conservative: never demote a row into stale on bad data)."""
    try:
        last = datetime.strptime(m.get("last_seen", ""), "%Y-%m-%d").replace(tzinfo=timezone.utc)
    except Exception:  # noqa: BLE001
        return 0
    delta = (today - last).days
    if delta <= TRENDING_WINDOW_DAYS:
        return 0
    if delta <= RETENTION_DAYS:
        return 1
    return 2


def peak_tps(m: dict) -> float:
    """Highest raw t/s core across a model's measurements (max of a range)."""
    return max((_tps_core(e.get("tps")) for e in m.get("engines", [])), default=0.0)


# Decode evidence is explicit in the measurement text. Aggregate/concurrent and
# vendor-ceiling figures are never decode, even when the post also mentions decode.
# A row that names both decode and prompt processing is kept only when the number
# itself is explicitly tied to decode (for example "14.06 tok/s decode").
_DECODE_NUMBER_RE = re.compile(
    r"((?:\d+(?:\.\d+)?)(?:(?:\s*[-–]\s*|\s*/\s*)\d+(?:\.\d+)?)*)\s*"
    r"(?:tok/s|t/s|tokens?/s|tokens?\s+per\s+second)\s+decod(?:e|ing)", re.I)
_DECODE_SPEC_RE = re.compile(
    r"\bspec(?:ulative)?[\s-]+decod(?:e|ing)\b|\bspeculative\s+decoding\b", re.I)
_NEGATED_DECODE_RE = re.compile(
    r"\bno\s+spec(?:ulative)?[\s-]+decod(?:e|ing)\b"
    r"|\bno\s+speculative\s+decoding\b"
    r"|\bwithout\s+spec(?:ulative)?[\s-]+decod(?:e|ing)\b"
    r"|\bnon-spec(?:ulative)?[\s-]+decod(?:e|ing)\b", re.I)
_AGGREGATE_RE = re.compile(
    r"\baggregate\b|\bconcurrent\b|\bthroughput\s+ceiling\b|\bvendor\b", re.I)
_PREFILL_RE = re.compile(
    r"\bprefill\b|\bprompt\s+processing\b|\bprompt\s+reading\b", re.I)


def is_decode_measurement(e: dict) -> bool:
    """True only when the stored text explicitly supports a decode t/s figure.

    A row must either carry its own t/s in an explicit decode-number phrase or
    use an unambiguous speculative-decoding phrase. Negated decode claims,
    prefill/prompt-processing-only, aggregate/concurrent and vendor-ceiling rows
    return False. A decode mention elsewhere in the post is not enough.
    """
    text = " ".join(str(e.get(k, "")) for k in ("tps", "hardware", "quant"))
    if _AGGREGATE_RE.search(text) or _NEGATED_DECODE_RE.search(text):
        return False
    core = _tps_core(e.get("tps"))
    for match in _DECODE_NUMBER_RE.finditer(text):
        values = re.findall(r"\d+(?:\.\d+)?", match.group(1))
        if any(float(value) == core for value in values):
            return True
    if _PREFILL_RE.search(text):
        return False
    return bool(_DECODE_SPEC_RE.search(text))


def local_decode_tps(m: dict) -> float:
    """Highest decode t/s on in-scope hardware, or 0 when none is stored."""
    best = best_decode_in_scope(m)
    return _tps_core(best.get("tps")) if best else 0.0


def six_month_cutoff(newest: str) -> str:
    """Six calendar months before an ISO measurement date, clamped to month end."""
    day = date.fromisoformat(newest[:10])
    year = day.year - 1 if day.month <= 6 else day.year
    month = day.month + 6 if day.month <= 6 else day.month - 6
    day = min(day.day, calendar.monthrange(year, month)[1])
    return date(year, month, day).isoformat()


def build_trend_aggregates(store: dict, today: datetime) -> dict:
    """Additive six-month local decode leaders by family and inference engine.

    The window ends at the newest stored measurement date that is not after
    `today`. Only explicit decode measurements on in-scope hardware are ranked;
    prefill, prompt-processing, aggregate/concurrent and datacenter figures are
    excluded. Engagement only breaks ties. Unknown type labels remain separate
    families instead of being bucketed together.
    """
    today_date = today.date().isoformat()
    dated = [
        (m, e)
        for m in store.get("models", [])
        for e in m.get("engines", [])
        if str(e.get("date", ""))[:10] and str(e.get("date", ""))[:10] <= today_date
    ]
    if not dated:
        return {"type_trends": [], "engine_trends": [], "window_start": "", "window_end": ""}

    window_end = max(str(e.get("date", ""))[:10] for _, e in dated)
    window_start = six_month_cutoff(window_end)
    candidates = []
    for m, e in dated:
        row_date = str(e.get("date", ""))[:10]
        if row_date < window_start or row_date > window_end:
            continue
        core = _tps_core(e.get("tps"))
        if core <= 0 or not in_scope(e) or not is_decode_measurement(e):
            continue
        family = group_of(str(m.get("type") or ""))
        if family == "unknown":
            family = str(m.get("type") or "unknown")
        engagement = m.get("engagement", {}) or {}
        candidates.append({
            "family": family,
            "type": str(m.get("type") or ""),
            "model_id": str(m.get("id") or ""),
            "model": str(m.get("name") or ""),
            "engine": str(e.get("engine") or ""),
            "tps": str(e.get("tps") or ""),
            "tps_core": core,
            "date": row_date,
            "hardware": str(e.get("hardware") or ""),
            "quant": str(e.get("quant") or ""),
            "source_post": str(e.get("source_post") or ""),
            "likes": int(e.get("likes", 0) or 0),
            "comments": int(e.get("comments", 0) or 0),
            "views": int(e.get("views", 0) or 0),
            "buzz_7d": float(engagement.get("buzz_7d", 0) or 0),
        })

    def leader_key(row: dict) -> tuple:
        return (
            row["tps_core"], row["buzz_7d"], row["likes"], row["comments"],
            row["views"], row["date"], row["model"].lower(), row["model_id"],
        )

    def best_by(key: str) -> list[dict]:
        best = {}
        for row in candidates:
            group = row[key]
            if group not in best or leader_key(row) > leader_key(best[group]):
                best[group] = row
        return list(best.values())

    def ranked(rows: list[dict], key: str) -> list[dict]:
        rows = sorted(rows, key=lambda r: (-r["tps_core"], str(r[key]).lower(), r["model_id"]))
        return [{"rank": i, **r} for i, r in enumerate(rows, 1)]

    return {
        "type_trends": ranked(best_by("family"), "family"),
        "engine_trends": ranked(best_by("engine"), "engine"),
        "window_start": window_start,
        "window_end": window_end,
    }


# Engine -> backend for single-backend engines. Multi-backend engines (None)
# are decided from the hardware/quant text. ONE classifier for every table.
# AMD is decided by HARDWARE, never by engine name: llama.cpp / Ollama / vLLM /
# SGLang / Strata all run on AMD (ROCm/HIP or Vulkan) as well, and Vulkan also
# runs on NVIDIA and Intel, so 'Vulkan' alone is not AMD evidence.
ENGINE_BACKEND = {
    "Ollama": None, "llama.cpp": None, "vLLM": "CUDA", "SGLang": "CUDA",
    "FreeToken": "CUDA", "TensorRT-LLM": "CUDA", "DFlash2": "CUDA",
    "Strata": "CUDA", "MLX": "Metal", "TensorFold": "Metal",
    "MLX-fast (Bonsai 2)": "Metal", "LiteRT": None, "WebLLM": None,
}
_METAL_HW = ("apple", "mac", "m1 ", "m2 ", "m3 ", "m4 ", "m5 ", "m6 ", "m1)", "m2)", "m3)", "m4)", "m5)", "m6)", "mlx")
# Explicit Apple/Mac hardware. Word-bounded on purpose: the raw substring
# "mac" also occurs in the ordinary word "machine", so a row saying
# "CPU-only machine (no GPU)" never reached _CPU_ONLY_RE and rendered Metal
# (issue #1887). MacBook/macOS are whole words of their own and stay Metal.
_APPLE_HW_RE = re.compile(r"\bapple\b|\bmac(?:book|os)?\b", re.I)
# A hardware string that names an Apple-silicon chip but no literal "Apple"/
# "Mac" (e.g. "M4 Pro, 48GB unified memory"). Word-bounded so a part number such
# as 'sxm4' can never read as a chip. Checked AFTER the NVIDIA/AMD guards and
# BEFORE the single-backend engine lookup (issue #1885): SGLang -> CUDA used to
# win over the _METAL_HW keyword fallback, putting an MPS-on-Mac row in CUDA.
_BARE_APPLE_CHIP_RE = re.compile(r"\bm[1-6]\b", re.I)
_CPU_HW = ("cpu", "intel", "amd ryzen", "ryzen", "epyc", "xeon", "threadripper", "no gpu", "raspberry", "arm64", "snapdragon")
_CUDA_HW = ("rtx", "nvidia", "cuda", "geforce", "tesla", "a100", "h100", "l40", "aic",
            # DGX Spark / GB10 is NVIDIA Blackwell hardware; rows naming the box
            # but no vendor token previously fell through to TensorFold/MLX Metal
            # (issue #1866). One vocabulary feeds the NVIDIA guard, the AMD
            # exclusion, the CPU check and the keyword fallback.
            "dgx", "gb10")
# AMD GPU evidence in a hardware string. Word-bounded on purpose: a bare 'amd'
# is also AMD Ryzen/EPYC CPUs, 'hip' is inside 'chip'/'ship', 'rx' inside words,
# and 'vulkan' is cross-vendor - none of those alone means an AMD GPU.
_AMD_GPU_RE = re.compile(
    r"\bradeon\b|\brx\s?-?\d{3,4}\b|\b(?:9070|9060|7900|7800|7700|7600|6950|6900|6800|6750|6700|6650|6600|5700)\s?(?:xtx|xt|gre)\b"
    r"|\brocm\b|\bhip\b|\bstrix[\s-]?halo\b|\bryzen\s+ai\s+max\b|\b(?:8065s|8060s|8050s|890m|880m|780m|760m|680m|660m)\b"
    r"|\bgfx\d{3,4}\b|\binstinct\b|\bmi\d{3}x?\b|\br9700\b|\bw7[89]00\b|\brdna\s?\d|\bnavi\s?\d|\bbc-?250\b"
    r"|\bamd\s+(?:gpu|graphics)\b", re.I)
# Explicit CPU-only wording beats any GPU token ('Ryzen AI Max+ 395, CPU only').
_CPU_ONLY_RE = re.compile(r"\bcpu[\s-]only\b|\bno[\s-]gpu\b|\bwithout (?:a )?gpu\b", re.I)
# AMD unified-memory APUs: judged by platform (like Apple), not by RAM size -
# a 128 GB Strix Halo is a consumer box, not a > 48 GB datacenter GPU.
_AMD_APU_RE = re.compile(r"\bstrix[\s-]?halo\b|\bryzen\s+ai\b|\b(?:8065s|8060s|8050s|890m|880m|780m|760m|680m|660m)\b", re.I)
# README / most-loved column order. ROCm = AMD GPUs (ROCm/HIP or Vulkan).
BACKENDS = ("CUDA", "Metal", "CPU", "ROCm")
# Canonical order when several backends are joined ('CUDA / ROCm / CPU / Metal'):
# keeps the historical 'CUDA / CPU / Metal' and 'CUDA / Metal' values unchanged.
_JOIN_ORDER = ("CUDA", "ROCm", "CPU", "Metal")


def is_amd_gpu(hw: str) -> bool:
    """True when the hardware text names an AMD GPU / APU (and not an NVIDIA one)."""
    h = (hw or "").lower()
    return bool(_AMD_GPU_RE.search(h)) and not any(k in h for k in _CUDA_HW)


def is_nvidia_gpu(hw: str) -> bool:
    """True when the hardware text names an NVIDIA GPU / CUDA device explicitly.

    The NVIDIA analogue of is_amd_gpu(). Some engines are registered to a
    single non-CUDA backend because their common use is on a Mac (TensorFold,
    MLX), yet a measurement can name an NVIDIA card in its hardware. The
    explicit hardware must win over that registry entry (issue #1864).
    """
    h = (hw or "").lower()
    return any(k in h for k in _CUDA_HW)


def join_backends(backends) -> str:
    """{'ROCm','CUDA'} -> 'CUDA / ROCm' in the canonical order (contract pattern)."""
    seen = {b for b in backends if b in _JOIN_ORDER}
    return " / ".join(b for b in _JOIN_ORDER if b in seen)


def split_backends(raw: str) -> list[str]:
    """'CUDA / ROCm / Metal' -> ['CUDA', 'ROCm', 'Metal'] (known backends only)."""
    return [x.strip() for x in re.split(r"[/,|+]", raw or "") if x.strip() in BACKENDS]


def measured_backends(m: dict, registry: dict | None = None) -> list[str]:
    """The backends a model's measurements actually land in, in BACKENDS order."""
    seen = {measurement_backend(e, registry) for e in m.get("engines", [])}
    return [b for b in BACKENDS if b in seen]


def sync_backends(m: dict, registry: dict | None = None) -> list[str]:
    """Add every backend the model has a measurement on to m['backends'] (never
    removes one: 'backends' also records platforms a model is known to run on
    without a figure yet). Without this an existing model that gains its first
    AMD figure keeps backends without 'ROCm' forever, because ingest only
    derives backends for NEW models."""
    cur = [b for b in (m.get("backends") or []) if b]
    for b in measured_backends(m, registry):
        if b not in cur:
            cur.append(b)
    m["backends"] = cur or ["CUDA"]
    return m["backends"]


def registry_backend(engine: str, registry: dict | None) -> str | None:
    """The single backend the engine registry declares for `engine`
    ('Metal', 'CUDA', 'CPU' or 'ROCm'), or None when it lists several / is unknown."""
    raw = ((registry or {}).get(engine) or {}).get("backend", "")
    parts = [x.strip() for x in re.split(r"[/,|+]", raw) if x.strip()]
    return parts[0] if len(parts) == 1 and parts[0] in BACKENDS else None


def measurement_backend(e: dict, registry: dict | None = None) -> str:
    """Which backend table a measurement belongs to: CUDA, Metal, CPU or ROCm.
    Priority: explicit Apple hardware -> explicit CPU-only wording -> AMD GPU
    hardware (Radeon / RX / Strix Halo / ROCm / HIP ..., no NVIDIA token) ->
    NVIDIA / CUDA hardware -> a bare Apple-silicon chip token (M1-M6) -> CPU
    hardware -> the engine registry when it names ONE backend -> the built-in
    single-backend map -> GPU/Apple keywords in hardware+quant -> CUDA (default
    until evidence says otherwise). AMD and NVIDIA hardware are checked BEFORE
    the engine lookups because an engine can be registered or mapped to one
    backend (TensorFold -> Metal, llama.cpp -> CUDA) while a measurement still
    names the other vendor's hardware; AMD is also before CPU because AMD GPU
    strings often carry the host CPU ('Ryzen 5 7600 + RX 7800 XT'). Apple
    hardware and explicit CPU-only wording keep their higher priority, so a
    TensorFold-on-Mac row still renders as Metal; a bare Apple chip token is
    likewise treated as high-priority hardware, so an SGLang-on-M4 row stays
    Metal instead of losing to SGLang's CUDA registry entry (issue #1885). Pass
    the store's `engines` registry so a new registry-only engine (e.g. a
    Mac-only server) never falls through to the CUDA default."""
    hw = (" " + (e.get("hardware") or "") + " ").lower()
    if _APPLE_HW_RE.search(hw):
        return "Metal"
    if _CPU_ONLY_RE.search(hw):
        return "CPU"
    if is_amd_gpu(hw):
        return "ROCm"
    if is_nvidia_gpu(hw):
        return "CUDA"
    # A bare Apple chip is high-priority hardware too, but only AFTER the AMD
    # and NVIDIA guards: 'Bosgame M5' must stay ROCm and DGX/GB10 must stay
    # CUDA. Placed before the engine lookup so a single-backend CUDA engine
    # (SGLang) cannot steal an MPS-on-Apple-Silicon row (issue #1885).
    if _BARE_APPLE_CHIP_RE.search(hw):
        return "Metal"
    if any(k in hw for k in _CPU_HW) and not any(k in hw for k in _CUDA_HW):
        return "CPU"
    b = registry_backend(e.get("engine", ""), registry) or ENGINE_BACKEND.get(e.get("engine", ""))
    if b:
        return b
    text = hw + " " + (e.get("quant") or "").lower() + " "
    if any(k in text for k in _CUDA_HW):
        return "CUDA"
    if is_amd_gpu(text):
        return "ROCm"
    if any(k in text for k in _METAL_HW):
        return "Metal"
    return "CUDA"


# ---- speed component of the trend score ------------------------------------
# The index is about consumer / workstation hardware (AGENTS rule 6: 8-48 GB
# GPUs, plus Apple and CPU as first-class backends). Only measurements on that
# hardware earn the speed bonus; a datacenter figure never does.
MAX_SCOPE_VRAM_GB = 48
# Datacenter parts never earn the speed bonus (AGENTS.md §5). Every SKU family
# here, bare AND suffixed: 'b300' was missing, so a post reading "single NVIDIA
# B300 GPU (datacenter)" passed hardware_vram_gb() as None and in_scope() as
# True — LFM2.5-24B-A2B earned speed +11 from a 21,000 t/s datacenter figure and
# ranked 3rd (issue #337). Add the family, never one spelling of it.
_DATACENTER_HW = ("h100", "h200", "h800", "a100", "a800", "b100", "b200", "b300", "gb200", "gb300",
                  "mi210", "mi250", "mi300", "mi308", "mi325", "mi355", "tpu", "gaudi",
                  # AMD's datacenter V-series (cloud-gaming / VDI parts). A
                  # 'Radeon Pro V620 32GB x8' homelab cluster is not a card a
                  # reader buys, and its pool size is what the gate must read
                  # (#260). Radeon Pro W-series (W7900/W7800) are workstation
                  # cards and stay in scope.
                  "v620", "v520", "v340")
# A hardware string can name a CLASS of machine instead of a card: the shipped store
# carries 'datacenter GPUs, 512 concurrent requests' for Qwen3.8-27B's 28,340 t/s
# AGGREGATE figure. It has no card name and no VRAM figure, so hardware_vram_gb()
# returned None and the gate ADMITTED it — that number earned speed +11.5, headed the
# most-loved row and was printed as its CUDA best cell, when the fastest figure on a
# card a reader can buy was 500 t/s on an RTX 5090 (issue #349). The SKU list above
# cannot see this shape, so a class phrase is refused on its own.
_DATACENTER_CLASS_RE = re.compile(r"\bdata[\s-]?cent(?:er|re)\b", re.I)
# Known consumer cards -> VRAM (GB). Laptop variants listed first (more specific).
_CARD_VRAM = (
    ("5090 laptop", 24), ("4090 laptop", 16), ("5080 laptop", 16), ("4080 laptop", 12),
    ("5090", 32), ("5080", 16), ("5070 ti", 16), ("5070", 12), ("5060 ti", 16), ("5060", 8),
    ("4090", 24), ("4080", 16), ("4070 ti super", 16), ("4070 ti", 12), ("4070", 12),
    ("4060 ti", 16), ("4060", 8), ("3090", 24), ("3080 ti", 12), ("3080", 10),
    ("3070", 8), ("3060 ti", 8), ("3060", 12), ("a6000", 48), ("l40", 48),
    # AMD Radeon (consumer + workstation). Suffixed names first (7900 xtx before
    # 7900 xt); bare model numbers need the 'rx ' prefix so a host CPU such as
    # 'Ryzen 5 7600' is never read as an RX 7600 (8 GB).
    ("7900 xtx", 24), ("7900 xt", 20), ("7900 gre", 16), ("7800 xt", 16), ("7700 xt", 12),
    ("7600 xt", 16), ("rx 7600", 8), ("9070 xt", 16), ("rx 9070", 16), ("9060 xt", 16),
    ("rx 9060", 8), ("6950 xt", 16), ("6900 xt", 16), ("6800 xt", 16), ("rx 6800", 16),
    ("6750 xt", 12), ("6700 xt", 12), ("6650 xt", 8), ("6600 xt", 8), ("rx 6600", 8),
    ("5700 xt", 8), ("vega 64", 8), ("vega 56", 8), ("r9700", 32), ("w7900", 48), ("w7800", 32),
)


def hardware_vram_gb(hw: str) -> float | None:
    """Total GPU memory the hardware string implies, or None if unknown.
    An explicit 'NN GB' wins; otherwise a known card. 'Nx' multiplies
    ('2x RTX 3090' -> 48)."""
    h = re.sub(r"\brx\s*-?(?=\d)", "rx ", (hw or "").lower())  # 'RX7900' / 'rx-7600' -> 'rx 7900'
    # An explicit pool total wins outright: 'Radeon Pro V620 32GB x8 (256GB
    # total)' states the memory one run had, and reading the per-card 32 would
    # put a 256 GB cluster inside the 8-48 GB band (issue #260).
    total = re.search(r"(\d+(?:\.\d+)?)\s*gb\s*total", h)
    if total:
        return float(total.group(1))
    mult = 1
    # '2x RTX 3090' / '4 x 3090' multiply; a standalone 1-2 digit count only, so
    # the 'x' of an AMD suffix ('7900 xtx', '9070 xt') is never read as one.
    mm = re.search(r"(?<![\w.])(\d{1,2})\s*[x×]\s*(?=[a-z0-9])", h)
    if mm:
        mult = int(mm.group(1))
    m = re.search(r"(\d+(?:\.\d+)?)\s*gb", h)
    if m:
        # '32GB x8' — the multiplier AFTER the size (the mirror image of '2x 32GB').
        after = re.search(r"\d+(?:\.\d+)?\s*gb\s*[x×]\s*(\d{1,2})\b", h)
        return float(m.group(1)) * (int(after.group(1)) if after else mult)
    for card, gb in _CARD_VRAM:
        if card in h:
            return float(gb * mult)
    return None


def in_scope(e: dict) -> bool:
    """True when a measurement ran on consumer/workstation hardware: not a
    datacenter part and not more than MAX_SCOPE_VRAM_GB of GPU memory. Apple
    and CPU measurements are in scope (first-class backends); unified-memory
    Macs and AMD APUs (Strix Halo / Ryzen AI, Radeon 8060S ...) are judged by
    platform, not by their RAM size. Consumer Radeon cards are judged by VRAM
    exactly like NVIDIA; AMD Instinct (MI210/MI250/MI300/MI355) never counts."""
    h = (e.get("hardware") or "").lower()
    if any(k in h for k in _DATACENTER_HW) or re.search(r"\binstinct\b", h):
        return False
    if _DATACENTER_CLASS_RE.search(h):
        return False
    if "apple" in h or "mac" in h or measurement_backend(e) in ("Metal", "CPU"):
        return True
    if _AMD_APU_RE.search(h):
        return True
    vram = hardware_vram_gb(h)
    return vram is None or vram <= MAX_SCOPE_VRAM_GB


def best_in_scope(m: dict) -> dict | None:
    """Fastest raw measurement on in-scope hardware."""
    return best_measurement([e for e in m.get("engines", []) if in_scope(e)])


def best_decode_in_scope(m: dict) -> dict | None:
    """Fastest explicit decode measurement on in-scope hardware."""
    return best_measurement([
        e for e in m.get("engines", [])
        if in_scope(e) and is_decode_measurement(e)
    ])


def speed_bonus(tps: float) -> float:
    """log2(1 + tps/10): 10 t/s -> +1, 70 -> +3, 150 -> +4, 630 -> +6. Rewards
    fast models on the hardware that matters, log-scaled so one spec-decode
    outlier can't swamp the engagement signal."""
    import math
    return round(math.log2(1.0 + max(0.0, tps) / 10.0), 1)


def best_measurement(es: list[dict]) -> dict | None:
    """Highest t/s core; newest date breaks a tie."""
    if not es:
        return None
    return max(es, key=lambda e: (_tps_core(e.get("tps")), e.get("date", "")))


# ---- card-fit view (issue #337): "what fits MY card" ------------------------
# The index exists to answer one question for a card owner: with N GB of VRAM,
# which model gives me the most t/s? The README answered it with four per-backend
# cells and a `vram_tier` cell that is a CATEGORY — it disagreed with the model's
# own `vram_min` for 20 of 46 models and sat below the smallest card a measurement
# had ever run on for 17. So the fit is derived here, ONCE (rule 6d), and read by
# the tier tables, the most-loved VRAM cell and the validator, so no two places
# can disagree about what fits.
#
# The evidence ladder, strongest first — and never a guess (rule 2):
#   'ran-on'      a measurement ran on a card of <= N GB, so N GB is PROVEN
#   'weights-only' only the weight footprint fits N GB — KV cache and overhead
#                 are unknown, so it is labelled, never presented as a fit
#   'declared'    the model states the least VRAM it needs (vram_min)
#   'tier'        only the coarse vram_tier string is available
#   'unknown'     nothing supports a claim: reported, never rendered as a number
CARD_TIERS_GB = (8, 12, 16, 24, 32, 48)
# Above the card ladder (issue #572): the memory is UNIFIED (Apple Silicon, a big
# APU), a multi-GPU workstation, or a datacenter part — so the evidence is the
# run's TOTAL memory (unified memory / system RAM / the measured VRAM across every
# GPU), never a card. A model is placed here only when its evidence says it needs
# MORE than `MAX_SCOPE_VRAM_GB` (48): the reader's question is "what runs on the
# machine I have", not "what would also fit a small card", so a 24 GB run does not
# appear in the 64 GB table. The same `ran-on` / `weights-only` labelling applies.
HIGH_TIERS_GB = (64, 128, 256, 512)
#: What a tier of that size usually IS, said in the section's own words.
HIGH_TIER_LABELS = {
    64: "unified memory or a prosumer multi-GPU box",
    128: "unified memory or a prosumer multi-GPU box",
    256: "unified memory or datacenter hardware",
    512: "datacenter hardware",
}
# The low end this index prioritises: a GAMING LAPTOP, 8-24 GB of VRAM. The
# trending list and the tier tables are for that reader first; 32/48 GB is the
# workstation step above it, and everything bigger is unified memory / datacenter
# (AGENTS.md §6 keeps the headline scope at 8-48 GB consumer/workstation).
LOW_END_TIERS_GB = (8, 12, 16, 24)
_GB_TEXT_RE = re.compile(r"(\d+(?:\.\d+)?)\s*gb", re.I)


def _gb_value(value) -> float | None:
    """'5.95GB Q4_K_M' / 12 / '12 GB 8GB' -> the first GB figure, else None."""
    if value is None:
        return None
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)
    m = _GB_TEXT_RE.search(str(value))
    return float(m.group(1)) if m else None


#: A measurement's `weight_gb` that is this many times the model's OWN stated
#: footprint is not the same model's weights — it is a mis-ingested row (measured:
#: Bonsai 2 9B, a 2 GB ternary model, carried "~493GB NVFP4" on a 4x M5 Ultra run,
#: which the tier ladder happily read as proof it needs a 512 GB machine). The
#: stated value is refused and the model's own footprint is used instead.
WEIGHTS_CONTRADICTION_FACTOR = 10


def weights_gb(m: dict, e: dict) -> tuple[float | None, str]:
    """The weight footprint of the quant THIS measurement ran in, with its
    evidence: the measurement's own `weight_gb` when the post stated it
    ('stated'), else the model's ('model-level'), else (None, 'unknown').

    A 'stated' value that CONTRADICTS the model's own footprint by more than
    `WEIGHTS_CONTRADICTION_FACTOR` is refused in favour of the model-level one:
    a number that cannot belong to this model is not evidence about it.
    """
    stated = _gb_value(e.get("weight_gb"))
    model_level = _gb_value(m.get("weight_gb"))
    if stated is not None and model_level is not None and model_level > 0:
        ratio = max(stated, model_level) / min(stated, model_level)
        if ratio > WEIGHTS_CONTRADICTION_FACTOR:
            return model_level, "model-level"
    if stated is not None:
        return stated, "stated"
    if model_level is not None:
        return model_level, "model-level"
    return None, "unknown"


def card_memory_gb(e: dict) -> float | None:
    """The total memory of the card the measurement ran on (upper bound)."""
    return hardware_vram_gb(e.get("hardware") or "")


def fits_tier(m: dict, e: dict, tier: int) -> str | None:
    """How this measurement qualifies for a `tier`-GB card, or None.

    Only a consumer/workstation measurement can place a model on a card a reader
    owns (`in_scope`): a datacenter figure a reader cannot buy never becomes
    "what fits your card" (issues #260/#337). 'ran-on' is proved by the run;
    'weights-only' needs a KNOWN card — if the run's own hardware names no card
    (a host, a cluster, a bare "GPU"), we cannot claim one of its quants fits a
    smaller tier, because the KV cache and the offload it needed are unknown."""
    if not in_scope(e):
        return None
    c = card_memory_gb(e)
    if c is not None and c <= tier:
        return "ran-on"
    w, _ = weights_gb(m, e)
    if c is not None and c > tier and w is not None and w <= tier:
        return "weights-only"
    return None


def tier_measurements(m: dict, tier: int, registry: dict | None = None) -> list[tuple[dict, str]]:
    """The measurements of `m` with evidence for a `tier`-GB card, as (measurement,
    evidence). Apple Silicon and CPU are judged by unified memory / RAM, not VRAM,
    so they are never placed in a card tier."""
    out = []
    for e in m.get("engines", []):
        if measurement_backend(e, registry) in ("Metal", "CPU"):
            continue
        ev = fits_tier(m, e, tier)
        if ev:
            out.append((e, ev))
    return out


def tier_rows(models: list[dict], tier: int, registry: dict | None = None) -> list[tuple[float, dict, dict, str]]:
    """(best t/s, model, measurement, evidence) for every model with evidence for
    a `tier`-GB card, best first."""
    rows = []
    for m in models:
        cands = tier_measurements(m, tier, registry)
        if not cands:
            continue
        # A proved fit beats a weights-only one, then the fastest figure wins.
        e, ev = max(cands, key=lambda p: (p[1] == "ran-on", _tps_core(p[0].get("tps"))))
        rows.append((_tps_core(e.get("tps")), m, e, ev))
    rows.sort(key=lambda r: (-r[0], r[1]["name"].lower()))
    return rows


def _other_ran_on_count(cands: list, shown: dict, shown_ev: str) -> int:
    """How many OTHER ran-on measurements sit beside the row being shown (issue #1207
    review). The old `sum(ran-on) - 1` printed `+-1 more` whenever the displayed row
    was not itself classified ran-on by the same seam (a 0-count row): a negative
    "more" count is invented data (rule 2). Key by measurement identity, never object
    identity — callers build candidate lists fresh — and count ALL ran-on rows when
    the shown row is not among them."""
    ran = [e for e, ev in cands if ev == "ran-on"]

    def ident(e: dict) -> tuple:
        return (str(e.get("engine") or ""), str(e.get("tps") or ""),
                str(e.get("date") or ""), str(e.get("source_post") or ""))

    shown_ident = ident(shown)
    if shown_ev == "ran-on":
        return sum(1 for e in ran if ident(e) != shown_ident)
    return len(ran)


# ---- above 48 GB (issue #572): the memory is unified, multi-GPU or datacenter --
def total_memory_gb(e: dict) -> float | None:
    """The TOTAL memory the RUN had, from the hardware it names.

    VRAM first (`hardware_vram_gb`, which multiplies `Nx`), so an `8×H100 80GB`
    run is 640 GB and a `2×RTX 4090 24GB` box is 48; otherwise the largest GB
    figure the hardware states, which is the unified memory of an Apple Silicon
    machine (`M3 Ultra 512GB`) or the system RAM of a CPU run. None when the
    hardware names no size at all — then nothing can be claimed (rule 2).
    """
    hw = e.get("hardware") or ""
    v = hardware_vram_gb(hw)
    if v is not None:
        return v
    gbs = [float(g) for g in _GB_TEXT_RE.findall(hw)]
    return max(gbs) if gbs else None


def high_tier_fit(m: dict, e: dict, tier: int) -> str | None:
    """How this measurement qualifies for an ABOVE-48-GB `tier`, or None.

    The reader of these tiers owns a machine with more memory than any consumer
    card, and asks "what NEEDS this much?". So a model is placed here only with
    evidence that it needs MORE than `MAX_SCOPE_VRAM_GB`:

      'ran-on'       a run whose own total memory was in (48, tier] — it needed
                     more than a card and fit this machine
      'weights-only' only the weight footprint fits the tier and it EXCEEDS 48 GB
                     (KV cache and overhead unknown, so it is labelled)

    A model whose weights fit a consumer card is never placed here — an 8B served
    on a 64 GB Mac mini does not need 64 GB, and listing it would bury the models
    that do. That is the CARD ladder's reader, one section up.
    """
    total = total_memory_gb(e)
    w, _tag = weights_gb(m, e)
    # ONLY the weight footprint can say a model needs more than a consumer card, and
    # an unknown footprint says nothing (rule 2: no figure is invented).
    if w is None or w <= MAX_SCOPE_VRAM_GB or w > tier:
        return None
    if total is not None and MAX_SCOPE_VRAM_GB < total <= tier:
        return "ran-on"
    # The weights fit but the run's own machine does not prove the fit: the KV cache
    # and the overhead it needed are unknown, so it is labelled, never sold as a fit.
    return "weights-only"


def high_tier_measurements(m: dict, tier: int,
                           registry: dict | None = None) -> list[tuple[dict, str]]:
    """The measurements of `m` with evidence for an above-48-GB tier.

    Apple Silicon and CPU are NOT skipped here — unified memory and system RAM are
    exactly what these tiers are — unlike the card tiers, where they never appear.
    """
    return [(e, ev) for e in m.get("engines", [])
            if (ev := high_tier_fit(m, e, tier))]


def high_tier_rows(models: list[dict], tier: int,
                   registry: dict | None = None) -> list[tuple[float, dict, dict, str]]:
    """(best t/s, model, measurement, evidence) for an above-48-GB tier, best first."""
    rows = []
    for m in models:
        cands = high_tier_measurements(m, tier, registry)
        if not cands:
            continue
        e, ev = max(cands, key=lambda p: (p[1] == "ran-on", _tps_core(p[0].get("tps"))))
        rows.append((_tps_core(e.get("tps")), m, e, ev))
    rows.sort(key=lambda r: (-r[0], r[1]["name"].lower()))
    return rows


# ---- trending for your card (issue #349): a tier-local trend ----------------
# The ranking was ONE global list: its speed term could come from any in-scope
# card, so a 32 GB RTX 5090 at 500 t/s and a 16 GB RTX 4060 at 50 t/s competed in
# the same column and the reader with the smaller card had no ranking at all. The
# fix is NOT a per-tier copy of the score — it is the SAME buzz with a speed bonus
# earned only by a measurement that RAN on a card <= the tier, reusing the ONE fit
# rule (`tier_measurements` -> `fits_tier`, rule 6d). A weights-only fit never earns
# it: the figure came from a bigger card and was never measured at this size.


def tier_speed(m: dict, tier: int, registry: dict | None = None) -> dict | None:
    """The decode measurement that earns a `tier`-GB speed bonus.

    Only an explicit decode row that RAN on a card <= tier counts; weights-only,
    prefill and aggregate figures never earn the bonus.
    """
    ran = [
        e for e, ev in tier_measurements(m, tier, registry)
        if ev == "ran-on" and is_decode_measurement(e)
    ]
    return best_measurement(ran)


def tier_trend(m: dict, tier: int, registry: dict | None = None) -> tuple[float, float, dict | None]:
    """(tier-local trend, speed bonus, the measurement behind the bonus).

    The buzz is the model's own 7-day buzz (unchanged: engagement does not depend
    on the reader's card); only the speed term is tier-local. A model with no post
    in the window is not trending at any tier, so its score is 0."""
    eng = m.get("engagement", {}) or {}
    if not int(eng.get("posts_7d", 0) or 0):
        return 0.0, 0.0, None
    best = tier_speed(m, tier, registry)
    bonus = speed_bonus(_tps_core(best.get("tps"))) if best else 0.0
    return round(float(eng.get("buzz_7d", 0) or 0) + bonus, 1), bonus, best


def tier_trending_rows(models: list[dict], tier: int,
                       registry: dict | None = None) -> list[tuple[float, dict, dict | None, str]]:
    """(tier-local trend, model, measurement or None, evidence) for every TRENDING
    model with evidence at <= `tier`, ranked by the tier-local trend, then t/s."""
    rows = []
    for m in models:
        cands = tier_measurements(m, tier, registry)
        if not cands:
            continue
        score, _bonus, best = tier_trend(m, tier, registry)
        if not score:
            continue  # not trending in the window, so it belongs to the card-fit view only
        ev = next((evidence for e, evidence in cands if e is best), cands[0][1])
        rows.append((score, m, best, ev))
    rows.sort(key=lambda r: (-r[0], -(_tps_core(r[2].get("tps")) if r[2] else 0.0),
                             r[1]["name"].lower()))
    return rows


def tier_engine_leaders(m: dict, tier: int, registry: dict | None = None, limit: int = 5) -> list[dict]:
    """The best explicit decode run for each distinct engine that fits `tier`.

    A model can report several configurations for one engine.  The comparison
    shows one best decode row per engine, numbered by t/s, while the backend
    tables retain every configuration.  Prefill, aggregate/concurrent and
    datacenter rows never become engine leaders.
    """
    if limit <= 0:
        return []
    by_engine: dict[str, list[dict]] = {}
    for e, evidence in tier_measurements(m, tier, registry):
        if evidence != "ran-on" or not is_decode_measurement(e):
            continue
        by_engine.setdefault(str(e.get("engine") or ""), []).append(e)
    leaders = [
        max(group, key=lambda e: (_tps_core(e.get("tps")), str(e.get("date") or ""),
                                  str(e.get("source_post") or "")))
        for group in by_engine.values()
    ]
    leaders.sort(key=lambda e: (-_tps_core(e.get("tps")), str(e.get("engine") or "").lower()))
    return leaders[:limit]


def tier_comparison_rows(models: list[dict], tier: int,
                         registry: dict | None = None) -> list[tuple[float, dict, dict | None, str, list[dict]]]:
    """All card-evidence models, ranked by best decode t/s, with top engine rows.

    The tuple is `(tier-local trend score, model, best decode measurement or
    None, evidence, up to five distinct-engine leaders)`.  Models with no explicit
    decode run at the size remain visible with `best=None`; they are not assigned
    a decode speed from prefill, weights-only, aggregate or datacenter evidence.
    """
    rows = []
    for m in models:
        cands = tier_measurements(m, tier, registry)
        if not cands:
            continue
        leaders = tier_engine_leaders(m, tier, registry)
        best = leaders[0] if leaders else None
        score, _bonus, _trend_best = tier_trend(m, tier, registry)
        headline, headline_evidence = max(
            cands, key=lambda p: (p[1] == "ran-on", _tps_core(p[0].get("tps")))
        )
        evidence = "ran-on" if best else headline_evidence
        rows.append((score, m, best, evidence, leaders))
    rows.sort(key=lambda r: (
        -(_tps_core(r[2].get("tps")) if r[2] else 0.0),
        -r[0], r[1]["name"].lower()))
    return rows

#: A `vram_min` that states a SPLIT requirement: a GPU capacity AND system RAM. Such a
#: value is not one number, and publishing its first number as "the least VRAM needed" reads
#: as "fits that card" — the opposite of what an offload requirement promises (issue #431).
_SPLIT_REQUIREMENT = lambda raw: bool(re.search(r"(?<!\bno )\b(gpu|vram)\b", raw, re.I)) and bool(
    re.search(r"\bram\b", raw, re.I))


#: `vram_min` values that DECLARE "no GPU needed" rather than a capacity. Deliberately
#: strict — a sentence like "system RAM holds the expert set (32GB GPU + system RAM)" is
#: NOT this (it names a GPU too), so only the bare marker forms match (issue #343).
CPU_ONLY_MARKER = re.compile(r"^cpu(?:[- ]?only)?$", re.I)


def card_gap_reason(m: dict, registry: dict | None = None) -> str | None:
    """Why a model has no card-tier row (issue #342), or None when it has one.

    A tier places a model only with EVIDENCE (`fits_tier`), so a model with none is silently
    absent from every table — and "we never measured this on a card" then reads exactly like
    "no card can run it". The two reasons want different actions:

      * ``'unified memory / CPU-only'`` — every measurement is Metal or CPU. There is no
        card figure to collect; the model's home is the Metal/CPU table.
      * ``'no card figure collected'`` — it HAS a CUDA/ROCm figure, but none placed: a
        datacenter part, a card above every tier, or a run whose hardware names no card.
        This is a data gap the searches must close.
    """
    if any(tier_measurements(m, t, registry) for t in CARD_TIERS_GB):
        return None
    backends = {measurement_backend(e, registry) for e in m.get("engines", [])}
    if backends and backends <= {"Metal", "CPU"}:
        return "unified memory / CPU-only"
    return "no card figure collected"


def vram_need(m: dict) -> tuple[str, str]:
    """The LEAST VRAM the model needs to run, with the evidence behind it:
    ('8GB', 'declared') from `vram_min`, ('16GB', 'tier') from the coarse
    `vram_tier`, ('>=12GB', 'measured-on') from the smallest card it ran on, else
    ('unknown', 'unknown'). `vram_tier` alone is never rendered as a requirement —
    it is a category that can sit below what the model actually needs."""
    raw_min = str(m.get("vram_min") or "")
    if CPU_ONLY_MARKER.match(raw_min.strip()):
        # `vram_min: "CPU"` is a DECLARATION — the model needs no VRAM at all — and it used
        # to fall through to the coarse tier or to "unknown", so a reader was told the
        # requirement was unstated when the source had stated it plainly (issue #343).
        return "CPU only", "declared"
    g = _gb_value(raw_min)
    if g is not None:
        # A SPLIT requirement — "32GB GPU + system RAM" — is not one number. Reading it as
        # its first capacity published the GPU half as "the least VRAM needed", which reads
        # as "fits a 32 GB card" and is exactly what a MoE offload does not promise
        # (issue #431). Only a value that names BOTH a GPU capacity and RAM is split:
        # "16GB RAM" (a unified-memory / CPU statement) stays a plain capacity.
        if _SPLIT_REQUIREMENT(raw_min):
            return f"{g:g}GB + system RAM", "declared"
        return f"{g:g}GB", "declared"
    g = _gb_value(m.get("vram_tier"))
    if g is not None:
        return f"{g:g}GB", "tier"
    cards = [c for c in (card_memory_gb(e) for e in m.get("engines", [])) if c is not None]
    if cards:
        return f">={min(cards):g}GB", "measured-on"
    return "unknown", "unknown"


BACKEND_LABEL = {
    "CUDA": ("🟦", "CUDA — NVIDIA GPUs (8–48 GB)"),
    "Metal": ("🟩", "Metal — Apple Silicon (unified memory)"),
    "CPU": ("🟨", "CPU — no GPU"),
    "ROCm": ("🟪", "ROCm — AMD GPUs (8–48 GB)"),
}
BAND_LABEL = ("🔥 trending", "🕑 recent", "💤 stale")


def _fmt_num(x: float) -> str:
    return f"{x:g}"


def _cell(text) -> str:
    """Make free text safe inside a markdown table cell."""
    return str(text or "").replace("|", "\\|").replace("\n", " ").strip()


def trend_cell(m: dict) -> str:
    """Most-loved 'Trend' cell: the score, then how it was built."""
    eng = m.get("engagement", {})
    posts = eng.get("posts_7d", 0)
    if not posts:
        return "**0**<br><sub>no posts in 7 days</sub>"
    sub = f"buzz {_fmt_num(eng.get('buzz_7d', 0))} · {posts} post{'s' if posts != 1 else ''}"
    best = best_decode_in_scope(m)
    if best and eng.get("speed_bonus", 0):
        hw = f", {_cell(best.get('hardware'))}" if best.get("hardware") else ""
        sub += f" · speed +{_fmt_num(eng['speed_bonus'])} ({best['tps']} t/s{hw})"
    return f"**{_fmt_num(eng.get('trend_score', 0))}**<br><sub>{sub}</sub>"


def snapshot_as_of(store: dict) -> datetime:
    """Newest stored measurement/post date, used for the README ranking snapshot."""
    dates = []
    for m in store.get("models", []):
        dates.extend(str(e.get("date", ""))[:10] for e in m.get("engines", []))
        dates.extend(_post_date(p) for p in (m.get("engagement") or {}).get("seen_posts", []))
    dates = [d for d in dates if re.fullmatch(r"\d{4}-\d{2}-\d{2}", d or "")]
    if not dates:
        return now_utc()
    return datetime.strptime(max(dates) + "T23:59:59Z", "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)


def render_readme(store: dict, today: datetime) -> str:
    """Regenerate README.md from the store + static sections.

    The ranking snapshot is the newest stored data date, never a later wall-clock
    date with no new posts or measurements. Layout (every section is derived from
    the same measurement_backend() and best_measurement() so the tables can never
    disagree):
      1. Most loved — one row per model in rank order (band -> 7-day score ->
         posts -> local decode t/s): status, 7-day buzz, BEST decode t/s per backend
         (CUDA / Metal / CPU / ROCm) with engine + hardware + quant, VRAM, why.
      2. Engine matrix — which inference engine runs which model, best decode t/s per
         backend on that engine. Only engines with a measurement are columns.
      3. Backend tables — raw measurements with their source labels, best first.
      4. Engine guide — with the number of models measured on each engine.
    """
    today = snapshot_as_of(store)
    models = sort_models(list(store["models"]), today)
    registry = store.get("engines", {})
    aggregates = build_trend_aggregates(store, today)

    def elink(name: str) -> str:
        url = registry.get(name, {}).get("url")
        return f"[{name}]({url})" if url else name

    def hf_url(m: dict) -> str:
        # The id is an `owner/repo`; a URL-shaped value would otherwise be
        # prefixed again (measured: issue #165), so normalise before building.
        return f"https://huggingface.co/{normalise_hf(m.get('hf', ''))}"

    def detail(e: dict) -> str:
        bits = [_cell(x) for x in (e.get("hardware"), e.get("quant")) if x]
        return " · ".join(bits)

    def by_backend(m: dict) -> dict[str, list[dict]]:
        out: dict[str, list[dict]] = {b: [] for b in BACKENDS}
        for e in m.get("engines", []):
            out[measurement_backend(e, registry)].append(e)
        return out

    # ---- 1. most loved -------------------------------------------------------
    # The figure a CARD OWNER reads must be an explicit decode measurement on
    # in-scope hardware (<= 48 GB consumer/workstation, Apple, CPU). Prefill,
    # prompt-processing, aggregate/concurrent and datacenter figures stay in the
    # raw backend tables and never become the Most loved decode cell.
    def best_cell(es: list[dict]) -> str:
        scoped = [e for e in es if in_scope(e) and is_decode_measurement(e)]
        b = best_measurement(scoped)
        if b is None:
            return "—"
        cell = f"**{b['tps']}** decode t/s<br>{elink(b['engine'])}"
        if detail(b):
            cell += f" · {detail(b)}"
        if len(scoped) > 1:
            cell += f"<br><sub>+{len(scoped) - 1} more decode measurements</sub>"
        return cell

    def vram_cell(m: dict) -> str:
        need, ev = vram_need(m)
        if need == "unknown":
            return "<sub>not stated</sub>"
        tag = {"declared": "stated by the source", "tier": "category only",
               "measured-on": "smallest card it ran on"}[ev]
        # NAME THE CARD the headline figure ran on: a 500 t/s figure sourced from an
        # RTX 5090 32GB sat in a row whose VRAM cell said "16GB", which reads as "this
        # is what my 16 GB laptop gets" (issue #349). The least-VRAM claim stays first
        # (that is what the column means); the card the number came from follows it.
        best = best_decode_in_scope(m)
        hw = best.get("hardware") if best else None
        if hw:
            tag += f" · headline on {_cell(hw)}"
        return f"**{need}**<br><sub>{tag}</sub>"

    loved = []
    for m in models:
        eng = m.get("engagement", {})
        sub = " · ".join(_cell(x) for x in (m.get("full_name"), m.get("params"), m.get("license")) if x)
        model_cell = f"[**{m['name']}**]({hf_url(m)})" + (f"<br><sub>{sub}</sub>" if sub else "")
        status = BAND_LABEL[model_band(m, today)] + (f"<br><sub>last seen {m['last_seen']}</sub>" if m.get("last_seen") else "")
        buzz = trend_cell(m)
        bb = by_backend(m)
        best_cells = " | ".join(best_cell(bb[b]) for b in BACKENDS)
        loved.append(
            f"| {model_cell} | {status} | {buzz} | {best_cells} "
            f"| {vram_cell(m)} | {_cell(m.get('why')) or '—'} |"
        )
    most_loved = "\n".join(loved)

    # ---- 1a. trending for your card (issues #349/#1984) -------------------
    # The FIRST section: the reader with 8-24 GB of VRAM picks their card and reads
    # every model with card evidence, ranked by the best eligible decode t/s.
    # tier_comparison_rows() is the ONE derivation the validator also reads; the
    # tier-local Trend score remains contextual and never overrides decode order.
    def tier_trend_cell(m: dict, score: float, bonus: float, best: dict | None) -> str:
        eng = m.get("engagement", {}) or {}
        posts = int(eng.get("posts_7d", 0) or 0)
        sub = f"buzz {_fmt_num(eng.get('buzz_7d', 0))} · {posts} post{'s' if posts != 1 else ''}"
        if best and bonus:
            hw = f", {_cell(best.get('hardware'))}" if best.get("hardware") else ""
            sub += f" · speed +{_fmt_num(bonus)} ({best['tps']} t/s{hw})"
        elif best:
            sub += " · speed +0 (no 7-day buzz; decode run not added to trend)</sub>"
        else:
            sub += " · speed +0 (no decode run at this size)</sub>"
        return f"**{_fmt_num(score)}**<br><sub>{sub}</sub>"

    def trending_card_section() -> str:
        most_loved_anchor = ("#-most-loved-open-weight-models-on-x-ranked-by-trend-"
                             "7-day-buzz--speed")
        no_ram = sum(1 for m in models if not m.get("system_ram_min"))
        parts = [
            "## 🔥 Trending for your card — low end first, all models by decode t/s",
            "",
            "Jump to your card: " + " · ".join(f"[{t} GB](#up-to-{t}-gb)" for t in CARD_TIERS_GB)
            + f" · [No limit]({most_loved_anchor})",
            "",
            "All models with card evidence are included. Rows are ordered by the best **explicit decode**"
            " t/s that ran on hardware fitting the tier, highest first — not by buzz. The **Trend** column"
            " keeps the tier-local score as context. Each model shows up to five distinct inference engines,"
            " numbered 1–5, with each engine's best eligible decode measurement and its hardware, quant and date."
            " Models without an explicit decode run at that size remain visible and labelled; prefill, prompt-"
            "processing, aggregate/concurrent, datacenter and weights-only figures are never presented as decode.",
            "",
            "The tables are **cumulative** (`Up to 16 GB` includes every model with fit evidence at 16 GB or below): a proved"
            " `ran on` figure or the labelled `weights-only` fit. The per-model engine comparison uses only decode rows that"
            " actually ran on a card of that size or smaller.",
            "",
            f"**RAM floors are stated where a post measured them**: {no_ram} of {len(models)} model rows"
            " carry no measured `system_ram_min` — those rows are **unmeasured**, never invented, and the"
            " per-tier audit (`make validate`, data stage) enumerates every gap by tier (issue #1902).",
            "",
        ]
        for t in CARD_TIERS_GB:
            rows = tier_comparison_rows(models, t, registry)
            parts.append(f"### Up to {t} GB")
            parts.append("")
            if not rows:
                parts.append(f"_No model has card evidence at {t} GB yet. That is a **collection gap, not"
                             f" \u201cnothing fits\u201d**: the search legs must ask for these cards"
                             f" (`skills/gather-data.md`, issue #337)._")
                parts.append("")
                continue
            parts.append("| Model | Trend | Top five engines by decode t/s that fits — engine · hardware · quant · date | VRAM |")
            parts.append("|---|---|---|---|")
            for score, m, best, _evidence, leaders in rows:
                score, bonus, _trend_best = tier_trend(m, t, registry)
                trend_best = best or tier_speed(m, t, registry)
                if leaders:
                    entries = []
                    for rank, fit_e in enumerate(leaders, 1):
                        det = detail(fit_e)
                        date = f" · {fit_e['date']}" if fit_e.get("date") else ""
                        entries.append(
                            f"{rank}. {elink(fit_e['engine'])} **{fit_e['tps']}** t/s"
                            + (f" · {det}" if det else "") + date
                        )
                    best_cell = "<br>".join(entries)
                else:
                    cands = tier_measurements(m, t, registry)
                    fit_e, fit_ev = max(
                        cands, key=lambda p: (p[1] == "ran-on", _tps_core(p[0].get("tps")))
                    )
                    if fit_ev == "weights-only":
                        w, tag = weights_gb(m, fit_e)
                        best_cell = (
                            f"<sub>weights-only {_fmt_num(w)} GB ({tag}) — no measured run at this size; "
                            "no decode ranking</sub>"
                            if w is not None else
                            "<sub>weights-only — no measured run at this size; no decode ranking</sub>"
                        )
                    else:
                        det = detail(fit_e)
                        date = f" · {fit_e['date']}" if fit_e.get("date") else ""
                        best_cell = (f"{elink(fit_e['engine'])} **{fit_e['tps']}** t/s"
                                     + (f" · {det}" if det else "") + date)
                        best_cell += "<br><sub>no explicit decode measurement at this size; figure is not decode-ranked</sub>"
                parts.append(f"| [**{m['name']}**]({hf_url(m)}) | {tier_trend_cell(m, score, bonus, trend_best)}"
                             f" | {best_cell} | {vram_cell(m)} |")
            parts.append("")
        return "\n".join(parts)

    trending_card = trending_card_section()

    # ---- 1b. pick your card (issue #337) ------------------------------------
    # The card owner's entry point: pick your VRAM, see the fastest model that
    # fits it. Derived from the SAME evidence ladder the most-loved VRAM cell
    # uses (rule 6d), so the two can never disagree; an empty tier is reported as
    # a collection gap instead of reading as "nothing fits your card".
    def card_section() -> str:
        parts = [
            "## 🖥️ Pick your card — what fits your VRAM",
            "",
            "Jump to your card: " + " · ".join(f"[{t} GB](#{t}-gb)" for t in CARD_TIERS_GB)
            + " · **above that:** " + " · ".join(f"[{t} GB](#{t}-gb)" for t in HIGH_TIERS_GB) + ".",
            "",
            "A model is listed in a tier only with **evidence**: *ran on* a card of that size — a real measured"
            " figure — or *weights-only*, where only the weight footprint fits and the KV cache and overhead are"
            " unknown (labelled, never sold as a fit). A measurement on a bigger card does not qualify a smaller"
            " tier, because what it needed there is unknown. Apple Silicon and CPU are judged by unified memory /"
            " RAM: see [🟩 Metal](#-metal--apple-silicon-unified-memory) and [🟨 CPU](#-cpu--no-gpu).",
            "",
            f"The low end this list is for is a **gaming laptop — {LOW_END_TIERS_GB[0]}\u2013{LOW_END_TIERS_GB[-1]} GB of"
            " VRAM**; 32/48 GB is the workstation step above it, and anything bigger is unified memory or datacenter"
            " hardware, never a card tier.",
            "",
        ]
        for t in CARD_TIERS_GB:
            rows = tier_rows(models, t, registry)
            parts.append(f"### {t} GB")
            parts.append("")
            if not rows:
                parts.append(f"_No measurement with evidence at {t} GB yet. That is a **collection gap, not"
                             f" \u201cnothing fits\u201d**: the search legs must ask for these cards"
                             f" (`skills/gather-data.md`, issue #337)._")
                parts.append("")
                continue
            parts.append("| Model | Best t/s that fits | Backend | Engine · hardware · quant · date | Evidence |")
            parts.append("|---|---|---|---|---|")
            for tps, m, e, ev in rows:
                b = measurement_backend(e, registry)
                det = detail(e)
                date = f" · {e['date']}" if e.get("date") else ""
                cell = f"{elink(e['engine'])} **{e['tps']}**" + (f" · {det}" if det else "") + date
                if ev == "ran-on":
                    ev_txt = f"ran on ≤{t} GB"
                else:
                    w, tag = weights_gb(m, e)
                    ev_txt = (f"weights-only {_fmt_num(w)} GB ({tag}), KV cache unknown"
                              if w is not None else "weights-only")
                more = _other_ran_on_count(tier_measurements(m, t, registry), e, ev)
                if more:
                    ev_txt += f"<br><sub>+{more} more measured at this size</sub>"
                parts.append(f"| [**{m['name']}**]({hf_url(m)}) | {_fmt_num(tps)} |"
                             f" {BACKEND_LABEL[b][0]} {b} | {cell} | {ev_txt} |")
            parts.append("")
        # Above 48 GB (issue #572): a card owner stops at 48 GB, so these tiers
        # answer a different question — "what runs on the machine I have" — and a
        # model appears only when its evidence says it needs MORE than 48 GB.
        parts.append("**Above 48 GB** — there is no consumer card up here: the memory is **unified**"
                     " (Apple Silicon, a large APU), a **multi-GPU workstation**, or **datacenter"
                     " hardware**. A model is listed only when its evidence says it needs more than"
                     f" {MAX_SCOPE_VRAM_GB} GB, so a run that fits a card stays in the tiers above.")
        parts.append("")
        for t in HIGH_TIERS_GB:
            rows = high_tier_rows(models, t, registry)
            parts.append(f"### {t} GB")
            parts.append("")
            parts.append(f"_Typically {HIGH_TIER_LABELS[t]}._")
            parts.append("")
            if not rows:
                parts.append(f"_Nothing in the store has evidence of needing more than"
                             f" {MAX_SCOPE_VRAM_GB} GB and fitting {t} GB — a **collection gap, not"
                             f" \u201cnothing runs\u201d**._")
                parts.append("")
                continue
            parts.append("| Model | Best t/s that fits | Backend | Engine · hardware · quant · date | Evidence |")
            parts.append("|---|---|---|---|---|")
            for tps, m, e, ev in rows:
                b = measurement_backend(e, registry)
                det = detail(e)
                date = f" · {e['date']}" if e.get("date") else ""
                cell = f"{elink(e['engine'])} **{e['tps']}**" + (f" · {det}" if det else "") + date
                if ev == "ran-on":
                    total = total_memory_gb(e)
                    ev_txt = f"ran on {_fmt_num(total)} GB total"
                else:
                    w, tag = weights_gb(m, e)
                    ev_txt = (f"weights-only {_fmt_num(w)} GB ({tag}), KV cache unknown"
                              if w is not None else "weights-only")
                more = _other_ran_on_count(high_tier_measurements(m, t, registry), e, ev)
                if more:
                    ev_txt += f"<br><sub>+{more} more measured at this size</sub>"
                parts.append(f"| [**{m['name']}**]({hf_url(m)}) | {_fmt_num(tps)} |"
                             f" {BACKEND_LABEL[b][0]} {b} | {cell} | {ev_txt} |")
            parts.append("")
        return "\n".join(parts)

    card_fit = card_section()

    # ---- 2. engine matrix ----------------------------------------------------
    measured: dict[str, set] = {}
    for m in models:
        for e in m.get("engines", []):
            measured.setdefault(e.get("engine", ""), set()).add(m["id"])
    engines_cols = sorted((k for k in measured if k), key=lambda k: (-len(measured[k]), k.lower()))
    matrix_lines = ["| Model | " + " | ".join(elink(k) for k in engines_cols) + " |",
                    "|---|" + "---|" * len(engines_cols)]
    for m in models:
        cells = []
        for k in engines_cols:
            parts = []
            for b in BACKENDS:
                best = best_measurement([e for e in m.get("engines", [])
                                         if e.get("engine") == k
                                         and measurement_backend(e, registry) == b
                                         and in_scope(e) and is_decode_measurement(e)])
                if best:
                    parts.append(f"{BACKEND_LABEL[b][0]} {best['tps']}")
            cells.append("<br>".join(parts) or "—")
        matrix_lines.append(f"| **{m['name']}** | " + " | ".join(cells) + " |")
    engine_matrix = "\n".join(matrix_lines) if engines_cols else "_No engine measurements yet._"

    # ---- 3. backend tables ---------------------------------------------------
    def backend_table(b: str) -> str:
        emoji, title = BACKEND_LABEL[b]
        rows = []
        for m in models:
            es = by_backend(m)[b]
            if not es:
                continue
            es = sorted(es, key=lambda e: (_tps_core(e.get("tps")), e.get("date", "")), reverse=True)
            meas = []
            for e in es:
                t = f"{elink(e['engine'])} **{e['tps']}**"
                if detail(e):
                    t += f" · {detail(e)}"
                if e.get("date"):
                    t += f" · {e['date']}"
                meas.append(t)
            peak = max(_tps_core(e.get("tps")) for e in es)
            rows.append((peak, m, "<br>".join(meas)))
        rows.sort(key=lambda r: -r[0])
        lines = [f"# {emoji} {title}", "",
                 "| Model | Params | License | VRAM | Peak t/s | Measurements (engine · t/s · hardware · quant · date) |",
                 "|---|---|---|---|---|---|"]
        if not rows:
            lines.append("_No models measured on this backend yet._")
        for peak, m, meas in rows:
            lines.append(
                f"| [**{m['name']}**]({hf_url(m)}) | {m.get('params') or '—'} | {m.get('license') or '—'} "
                f"| {m.get('vram_tier') or '—'} | {_fmt_num(peak)} | {meas} |"
            )
        return "\n".join(lines)

    tables = {b: backend_table(b) for b in BACKENDS}
    cuda_md, metal_md, cpu_md, rocm_md = (tables[b] for b in ("CUDA", "Metal", "CPU", "ROCm"))
    loved_hdr = " | ".join(f"{b} decode t/s (best)" for b in BACKENDS)
    legend = " · ".join(f"{BACKEND_LABEL[b][0]} {b}" for b in BACKENDS)

    # ---- 4. engine guide -----------------------------------------------------
    engine_guide = "\n".join(
        f"| [{k}]({v.get('url', '')}) | {v.get('backend', '—')} | {len(measured.get(k, ()))} | {v.get('note', '—')} |"
        for k, v in registry.items()
    )

    # ---- 1b. six-month family/engine leaders (issue #1973) -----------------
    model_by_id = {m["id"]: m for m in models}

    def leader_model(row: dict) -> str:
        m = model_by_id.get(row["model_id"])
        if m and m.get("hf"):
            return f"[**{_cell(row['model'])}**]({hf_url(m)})"
        return _cell(row["model"])

    def leader_engagement(row: dict) -> str:
        return (f"{_fmt_num(row.get('likes', 0))} likes · "
                f"{_fmt_num(row.get('comments', 0))} comments · "
                f"{_fmt_num(row.get('views', 0))} views · "
                f"buzz {_fmt_num(row.get('buzz_7d', 0))}")

    def leader_table(rows: list[dict], engine_view: bool) -> str:
        if not rows:
            return "_No leaders in this window._"
        header = ("| Engine | Model | Family | Hardware | Best t/s | Date | Engagement |"
                  if engine_view else
                  "| Family | Model | Best engine | Hardware | Best t/s | Date | Engagement |")
        lines = [header, "|---|---|---|---|---:|---|---|"]
        for r in rows:
            cells = (f"{elink(r['engine'])} | {leader_model(r)} | {_cell(r['family'])}"
                     if engine_view else
                     f"{_cell(r['family'])} | {leader_model(r)} | {elink(r['engine'])}")
            hardware = _cell(r.get("hardware")) or "—"
            lines.append(f"| {cells} | {hardware} | **{_fmt_num(r['tps_core'])}** | {r['date']} | {leader_engagement(r)} |")
        return "\n".join(lines)

    trend_leaders = "\n".join([
        "## 📈 6-month local decode t/s leaders by model family and engine",
        "",
        f"The window is **{aggregates['window_start'] or 'n/a'} through {aggregates['window_end'] or 'n/a'}**, "
        "the six calendar months ending at the newest stored measurement date. "
        "Ranked by **highest explicit decode t/s on in-scope consumer/workstation hardware**. "
        "Prefill, prompt-processing, aggregate/concurrent and datacenter figures are excluded. "
        "Likes, comments, views and seven-day buzz are engagement context and deterministic tie-breakers, not invented benchmarks. "
        "Each row names the model, supporting inference engine, hardware, quant and date.",
        "",
        "### Model-family leaders",
        "",
        leader_table(aggregates["type_trends"], False),
        "",
        "### Inference-engine leaders",
        "",
        leader_table(aggregates["engine_trends"], True),
    ])

    now_s = now_utc().strftime("%Y-%m-%d %H:%M UTC")

    return f"""# Trending Local LLMs

A living, detailed list of **open-weight** LLMs that actually make a difference for local deployment. Every figure is **community-reported on X** (real benchmark posts, not vendor claims), with the hardware and engine it was measured on. This README is **automatically regenerated** from `data/models.json` — see [AGENTS.md](AGENTS.md) and `skills/gather-data.md`.

**How the ranking works.** Models are grouped 🔥 **trending** (seen in the last {TRENDING_WINDOW_DAYS} days) → 🕑 **recent** (last {RETENTION_DAYS} days) → 💤 **stale** (older, kept with their last measurement date). Within a group they rank by **Trend = buzz + speed**:
- **buzz** — for every distinct X post in the last {TRENDING_WINDOW_DAYS} days: 1 + 0.5×log2(1 + likes + 2×comments + 3×reshares) + 0.25×log10(1 + views). Every post counts, so a model many people are posting about beats one post with a few interactions; engagement adds on top with diminishing returns.
- **speed** — log2(1 + decode t/s ÷ 10) for the model's fastest explicit decode measurement on consumer hardware (GPUs up to {MAX_SCOPE_VRAM_GB} GB, Apple Silicon, CPU; datacenter parts never count), only while it is trending: 10 t/s → +1, 70 → +3, 150 → +4.

Ties go to more posts, then the highest local decode t/s. Decode t/s is always shown **per engine**, with the hardware and quant it was measured on.

> Ranking snapshot: {today.date().isoformat()} (newest stored measurement/post date).
> Last generated: {now_s}. Source: lightbrd.com mirror (X posts).

---

{trending_card}

---

## ❤️ Most loved open-weight models on X (ranked by trend: 7-day buzz + speed)

The **No limit** view: every model in rank order, whatever card it was measured on. Best explicit decode t/s per backend on consumer/workstation hardware; prefill, prompt-processing, aggregate/concurrent and datacenter figures are never a "best" decode cell. Raw measurements remain in the backend tables below. The **VRAM** column is the least amount needed to run the model, with the evidence behind that claim and the card its decode headline figure came from.

| Model | Status | Trend | {loved_hdr} | VRAM | Why people love it |
|---|---|---|{"---|" * len(BACKENDS)}---|---|
{most_loved}

---

{card_fit}

---

{trend_leaders}

---

## 🧭 Which inference engine runs what

Best explicit decode t/s per model on each engine on in-scope hardware ({legend}). Only engines with at least one decode measurement are shown.

{engine_matrix}

---

Raw backend tables below preserve every stored measurement, including prefill, prompt-processing and aggregate figures. They are source evidence, not decode rankings; the decode leaders above exclude them.

---

{cuda_md}

---

{rocm_md}

> AMD figures land here by **hardware** (Radeon / RX / Strix Halo / ROCm), whichever API ran them: ROCm/HIP (vLLM, SGLang, Ollama, llama.cpp `GGML_HIP`) or Vulkan (llama.cpp `GGML_VULKAN`, often the faster llama.cpp path on consumer Radeon). Vulkan on an NVIDIA card stays in the CUDA table.

---

{cpu_md}

> CPU inference is **memory-bandwidth bound**. Use Q4 quant + a fast CPU build (AVX-512/AMX).

---

{metal_md}

> On Apple Silicon, **MLX** is the fastest engine; **TensorFold** adds speculative decoding (3–6x on memory-bound Macs); **MLX-fast Bonsai 2** (Layr-Labs/mlxfast-bonsai2-27b-engine) pushes Ternary Bonsai 2 27B to ~237 tok/s on a 16 GB Mac.

---

## ⚙️ Inference engine / server guide

| Engine | Backend | Models measured | Best for |
|---|---|---|---|
{engine_guide}

**Quick picks:** Ollama (just works) · llama.cpp (gaming laptop, max speed) · FreeToken (big MoE on small GPU) · MLX + TensorFold + MLX-fast (Mac) · Strata (125B MoE on 12–24 GB) · vLLM + DFlash2 (spec decode) · llama.cpp Vulkan / ROCm (AMD Radeon) · llama.cpp CPU (tiny/edge).

---

## Local CI on the host (chained + parallel)

The GitHub Actions pipelines are disabled for this fork (issue #1939) — everything runs **on the host machine**, chained and in parallel, through the Makefile. The stages are read from the registry `dagger/local-stages.json` (a versioned, default-timeout, 5-stage manifest) and executed by `make local-run` — never by hand-run commands:

- `make local-check` — validate the registry (unknown stage/scope/phase shape, malformed JSON → exit 2).
- `make local-run` — execute the graph: `lint`, `openspec-check` and `image-cache` in phase 0 (parallel), then `validate` and `test` in phase 1 (parallel, after `image-cache`); a stage that fails fails the run (`--no-fast-fail` continues the phase). `FLAGS="--dry-run"` prints the plan only — no command runs. `FLAGS="--only validate"` runs one stage. `make local-run FLAGS="--pr <n>"` additionally posts the report as a PR comment on PR #n — only with the flag, never from a test. The report carries every stage's full run output (stdout+stderr) as a fenced `log` block, so another agent can read exactly how the CI steps went — verdicts and details alike.

Every invocation writes `local-report.md` (gitignored scratch; never committed). The report is the review artefact: it is posted as a PR comment (with `--pr <n>`) so another agent can read the steps and pick the work up. No image is published to GHCR; no GitHub workflow is run — everything is local, chained and parallel through make. The registry's `out` scope exists but nothing in this repo publishes anything — no image is pushed anywhere; images are created and cached locally through Dagger/make and reused by every stage. The generated docs note: the workflows are `.bak` for now, so `make architecture-refresh` and the pipeline inventory are not regenerable in this state — the ARCHITECTURE.md script rows are hand-maintained and reviewed instead.

---

## How to contribute

- Update `data/models.json` (add/refresh a model row with real X-sourced engagement and per-engine t/s), then run `python3 scripts/update_trending.py` to regenerate the README.
- Include: full model name, HF link, license, params, type, VRAM tier, a **measured** t/s + **engine + hardware + quant**, and the source X post (a `…/status/<id>` URL, so engagement is counted once per post).
- Prefer numbers from real X benchmark posts over vendor claims. Data is **community-reported on X** — directional, not lab-grade; mark projections `(est)`.
- **Additive only:** never remove or rename a key and never shrink a value — `validate` (`check_no_value_loss`) fails any key, measurement, t/s or engagement counter that was in the previous snapshot and is gone from the store. Add new keys as optional, never as a new `required` entry.
- **Never commit a credential:** run `make secret-scan` before you push — gitleaks scans the working tree and a finding blocks the push. Remove the value and rotate the key; never allowlist a real one.
- **Keys reach Hermes by NAME only (never baked, never a literal):** every credential is injected as `-e <ENV_NAME>` on the `docker run` (see `DOCKER_RUN` / `TEST_RUN` in the Makefile) and read back through the env / Hermes secret scope — never an `ENV` in an image layer, never a value in `config.yaml`, never a literal in a `hermes config set` argument. A plugin's credential follows the same rule under the name **the plugin actually resolves** (verified against its pinned source, never guessed): the nerve plugin baked into the image runs provider `typesafe` (the setting this setup uses, not the plugin's own default) and so reads `TYPESAFE_API_KEY` (`OPENROUTER_API_KEY` / `OPENCODE_API_KEY` are its other providers). `make nerve-check` proves the wiring and that a run without the key fails loudly instead of degrading. The live pre-flight checks follow the same rule: `make hermes-smoke` and `make model-caps` **fail** when `NOUS_API_KEY` is unset rather than reporting a green result that proved nothing — a caller deliberately running without a key sets `LIVE_CHECK_ALLOW_UNCONFIGURED=1`, which no workflow sets.
- **Runner images:** `make image-ensure` prepares what this repo runs — it PULLS the published base + test images when they were built from this revision's `Dockerfile` / `Dockerfile.test` (the CI path, no rebuild) and otherwise builds them here; `make image-ensure-base` when only the base is needed, `make docker-build` / `make docker-test-build` to build unconditionally, and `make image-tags` to print the tags the decision reads. `refresh-bot` publishes both tags (base `:dockerfile-<hash>`, test `:test-<hash>`) weekly, when the hash changed, or on a `force_rebuild` dispatch — the decision itself is data (`make rebuild-decision` → `scripts/ensure_image.py decide`, printed as `built`/`test_built`/`publish_openspec` + reasons), so every branch is covered by tests instead of being observable only by running the pipeline. The base image **is** the agent image, so publishing it on purpose has its own pipeline: `Publish agent image` (dispatch only, owner/collaborator guard first, the default token) runs `make agent-image-push-check` — which proves the credential can write the package in seconds instead of after the build — then `make publish-agent-image`, a no-op when this revision's tag is already published. `make agent-image-ref` prints the refs. The base image **is** the agent image — it bakes the Hermes CLI — so it proves what it carries: the CLI enters through ONE seam (`scripts/install_hermes_ci.sh`, `ARG HERMES_INSTALL_URL` / `ARG HERMES_PACKAGE`, and `make _setup` runs the same file), and the build writes the model alias and then runs `make _hermes-alias-check`, which fails the BUILD on a wrong model, a provider that is not `custom` or a `key_env` that is not `NOUS_API_KEY` (without it a bad pin only surfaced inside a bot run: no alias → `HF_TOKEN` → `HTTP 403`). The OpenSpec CLI runs in its own image too (`make openspec-image`, published as `-openspec:openspec-<hash>` on the same rule), so `make openspec-*` never needs a host `npm install` and CI runs the same CLI you do.
- **Every command runs in a container (issue #712):** `make` is OS-agnostic — a recipe's `python3 scripts/…` runs through the ONE `$(PYTHON_RUN)` python-env seam, the OpenSpec CLI through its own image, and the main pipeline through the base/test images, so the host's own Python is never relied on. A short list of deliberate host-only seams (image build/selection, `gh`-bound verifiers, host git identity/worktree, the cheapest pre-image guards) is enforced mechanically: `make check-no-bare-host-python` — part of `make lint` — fails when any other public target reaches a bare host `python3`/`pip`/`uv` or a bare pip-tools console script (`pip-compile`/`pip-sync`/`pip-tools`; #1593), and the SAME names are mirrored between the `HOST-EXCEPTIONS-BEGIN/END` markers in the Makefile.
- **Spec-tracked changes (OpenSpec):** every change starts as a tracked change — `make openspec-new NAME=<kebab-name>` creates `openspec/changes/<name>/`, you write `proposal.md` (Why / What Changes / what is **not** covered), a capability spec `specs/<capability>/spec.md` (each Requirement with a Given/When/Then Scenario and a `- **Test:**` line naming the test that locks it) and `tasks.md` (a `- [ ]` checklist, ticked as each step is verified). `make openspec-check` is the gate — every active change validates (`make openspec-validate NAME=…` for one), no box is unticked (`make openspec-tasks-check`) and the index below is current — and CI runs it on every PR. `make openspec-status` shows every change; `make openspec-archive NAME=…` moves a finished one to `openspec/changes/archive/`.
- **The index — `OPENSPEC.md`:** the one file at the repo root that references every change this repo has made (active and archived: issue, PR, capability specs, `ticked/total` tasks). It is **generated**: `make openspec-index` rewrites it, `make openspec-index-check` fails when it is stale or a change on disk has no row, so a change cannot land unlisted.
- **Analysis ships issues, never code:** an implementation run records what it noticed in its per-issue `findings/<issue>.md` (one `## <title>` section per finding with `Evidence:` / `Why:` / `Done when:`, or `- none`) — `make findings-check` fails loudly when that analysis is missing, and `make file-findings` files one issue per finding (label `tech-debt`, deduped by an invisible signature, linked to the issue and PR it came from). Findings are never fixed inside the change that found them: they get their own issue, OpenSpec change and review.
- **Two bots, one queue — and a quiet window (issue #179):** `issue-bot` implements ONE open queue issue per run — the queue (`data-gap-analysis` AND `tech-debt`, one oldest-first list, rule 6j) is swept **by dispatch** (the owner directive 2026-11-15, issue #1029, made `issue-bot.yml` dispatch-only — no cron, no `issues: [opened]` auto-start; `refresh-bot.yml` is the only pipeline that keeps a schedule), taking the oldest issue with no implementer — and **announces its window** with a start comment before it reads the body. The issue reviewer (`issue-review-bot.yml`, dispatch-only too) reads the SAME queue (`make issue-queue`) and refines the issues nobody has started: it will not touch a body inside `REVIEW_GAP_HOURS` (3 h) around an implementer start — a run in flight, or a start within the last 3 h. When an implementer HAS started, the body stays off-limits: the reviewer posts ONE bounded reply with the reminders its review found and files what it found as its own `tech-debt` issues (`make findings-check` + `make file-findings`). A **verdict is a hold, not advice**: while the reviewer's own verdict label (`needs-refinement`, or the `obsolete`/`duplicate`/`already-fixed` family) is younger than `VERDICT_TTL_HOURS` (24 h) — measured from the reviewer's newest marker comment, because a label carries no timestamp — the sweep takes another issue and says so ON the held one (`make issue-skip-note`, one comment per review round). It writes no label and edits no body: the answer to a verdict is a comment. Drive it by hand with `make issue-queue` (the shared queue), `make issue-skip-note` (the verdict hold), `make review-issue-pick`, `make review-issue` (refine) / `make review-issue-window` (reply) and `make review-issue-finish`. **The implementer reads the WHOLE thread** (`make issue-thread`: body + every comment with author and timestamp) and decides first: `make issue-verdict` applies its verdict — `refine` posts one restatement and labels the issue `agent:refined`, `close` posts the reason with its cited evidence, closes and labels it `agent:closed` (a close without evidence is refused and the run fails), and only `implement` continues to a PR. A decided issue is skipped by the sweep through the shared queue rule.
- **A stuck `queued` job is loud (issue #252):** a job whose runner label matches nothing does **not** fail — GitHub leaves it `queued` forever, so the run never concludes and every PR's checks sit at "pending" with no signal. `queued-alarm.yml` (dispatch-only since issue #1029) runs `make queued-alarm`: `scripts/queued_run_alarm.py` lists the jobs still `queued` past `MINUTES` (default 30), prints a table naming the runner label and the age, and with `COMMENT=1` leaves ONE marker-deduplicated note on each affected run. It exits 1 when a job is stuck, so the dispatched run goes red. Deterministic, no model; it never edits code, opens a PR or merges.
- **The searches ask for the models we rank (issue #264, and their footprint):** the refresh's queries used to be a fixed keyword list that named no model — of 24 queries the ONE model-specific one named `qwen3.8-27b`, and none named `Strata` — so every figure for the model topping this list arrived incidentally, and a higher one upstream could never enter. Now each of the top `QUERY_TOP_N` (10) trending models gets TWO queries naming it by its own id, derived from the store by ONE implementation (`scripts/update_trending.py`, rule 6d) and appended to every search leg as `$(MODEL_QUERIES)`; the hand-curated queries are kept. The first asks for its throughput (`<id> tokens per second`); the second asks for its **footprint** (`<id> vram ram context weights offload engine version`), because the ranked dimension gaps (`context_tokens`, `engine_min_version`, `weight_gb`, `system_ram_min`, `storage_offload`) are dominated by models whose captured posts state no such figure at all — a throughput query can be answered without one. The suffix is pinned to the ranked dimensions: `make query-coverage` fails when a dimension the analysis ranks is asked by no query (issue #460 measured `storage_offload` missing on 59 models and `engine_min_version` on 35 while every model had a throughput query). `make query-coverage` prints which models the curated set alone reaches vs the full set, and **fails** when a trending model is named by no query, so the gap is loud instead of looking like "the query ran and found nothing". The data-gap analysis then says which kind of gap each missing dimension is: **not stated by any captured post** (only a new search can close it) or **stated in prose only** (an ingest job).
- **A code-review bot reads the tree and the pipelines and files what is wrong (issue #253):** `code-review-bot.yml` (dispatch-only since issue #1029) runs `make code-review-scan` then `make code-review-file` (`scripts/code_review.py`). Every check is **deterministic** (no model), so a scan is free and cannot invent a finding: a `run:` that reaches into `scripts/` instead of calling a `make` target, a workflow reading a `secrets.X` the repo does not define, a workflow that has never run, a `workflow_call` file nothing references, two fixed crons in one minute+hour slot. It files ONE issue per new finding, deduped by an invisible `<!-- code-review:<key> -->` marker and capped per run; a re-run on an unchanged tree is silent. Analysis, never implementation: it never edits a file, never opens a PR, never merges, never comments on anyone's PR.
- **The description — `ARCHITECTURE.md`:** how this repo works — the data flow, every `make` target (with the image it runs in), every job of every pipeline and its gates, the three runner images and their content-hash tags, every script, and the life of a change. It is part of the change (AGENTS.md rule 6h): a change that adds, renames or removes a target, a pipeline job, an image or a script MUST update it in the same change, and `make architecture-check` (CI) fails when the file and the repository disagree.
- **Linefeeds:** every tracked text file ends with a newline — `make lint` is the gate (the first step of the PR's `validate` job and the first check in the fix loop) and `make lint-fix` appends what is missing; `.editorconfig` carries the same rule for your editor. A file without a final newline makes git print `\\ No newline at end of file` and turns the next append into a spurious last-line change.
- **QA before a refresh lands:** `make qa-report` runs the aggregate job's QA targets — a *finding* (data quality) is reported, but a target that **could not run** (no image / no such command) fails the run, so a green refresh means the checks actually ran.
- All changes go through a **feature branch + PR**; automation never pushes to `master`. A PR is auto-merged (squash, branch deleted) only when CI (`validate` + `live-smoke`) is green.

### Bumping a pinned GitHub Action

Every third-party workflow `uses:` ref in `.github/workflows/**` is pinned to an immutable 40-hex commit SHA (all 37 migrated in #737), and `make action-pin-check` — part of the CI gate, run by `qa-validate` right after `image-ensure` — refuses anything else: a tag like `@v4` fails the gate.

- **To bump an action:** resolve the new 40-hex SHA from the upstream repo — `gh api repos/<owner>/<repo>/git/ref/tags/v<tag>` prints the tag's object (if it is an annotated tag, dereference once more with `git/tags/<sha>`), or read the SHA from the action's release page. VERIFY the commit belongs to that action before trusting it, then replace the `<40-hex>` ref in the matching `.github/workflows/*.yml` line.
- **Keep `ALLOWED_WORKFLOW_REFS` empty.** All third-party refs are pinned, so the allowlist in `scripts/action_pin_check.py` must stay empty; only genuinely-exempt own-reusable/fork refs belong there.
- **Do not bump MAJOR versions casually** — pin the same major's SHA (e.g. stay on the v4 line, not v5/v7) and review the action's release notes first.

## License

Apache License 2.0. See [LICENSE](LICENSE).
"""

def write_snapshot(store: dict) -> Path:
    """Write a timestamped snapshot of the store to data/snapshots/.
    Keeps a full history so the README can be rebuilt from any point and so
    the QA step can prove no model was ever removed."""
    SNAPSHOT_DIR.mkdir(parents=True, exist_ok=True)
    ts = now_utc().strftime("%Y%m%d-%H%M%S")
    path = SNAPSHOT_DIR / f"trending-{ts}.json"
    path.write_text(json.dumps(store, indent=2, ensure_ascii=False) + "\n")
    return path

_HF_URL_PREFIX = "https://huggingface.co/"


def normalize_hf_ref(value):
    """Collapse a Hugging Face URL written where a bare repo id belongs back to
    the repo id: 'https://huggingface.co/Qwen/Qwen3-14B' -> 'Qwen/Qwen3-14B'.
    A DOUBLED prefix is collapsed too — the search agent pastes the whole URL
    the README builds, and 'https://huggingface.co/https://huggingface.co/X'
    made every raw-hf link 404 (validate builds the URL by prefixing the field
    itself, so the raw snapshot carried the prefix twice). Non-strings and
    already-bare ids pass through unchanged."""
    if not isinstance(value, str):
        return value
    v = value.strip()
    while v.startswith(_HF_URL_PREFIX):
        v = v[len(_HF_URL_PREFIX):]
    v = v.strip("/")
    # One HF-id definition (rule 6d): `scripts/hf_id.py` also knows `hf.co`,
    # `www.`, a query/fragment and an in-repo path. Fall back to the stripped
    # value when it cannot reduce one (a bare id passes through unchanged), so
    # this can never turn a value into "" that the caller did not already have.
    return normalise_hf(v) or v


def _engine_case_slips(engines: list, registry: dict) -> list[tuple[str, str]]:
    """(written spelling, registered spelling) for every measurement whose engine
    name misses a REGISTERED name by case alone (issue #645): the fourth failure
    on refresh PR #416 was `engine 'EXLlamaV3' has no repo url` while the registry
    carries `ExLlamaV3` — the exact-match lookup reds the PR for a typo the leg
    can fix. A genuinely NEW engine is deliberately NOT a slip: it stays
    unregistered and reds validation for a human (AGENTS.md rule 6), so this is
    a read-only WARN, never a rename and never a refusal."""
    by_lower: dict = {}
    for _name in registry:
        by_lower.setdefault(str(_name).lower(), str(_name))
    out: list = []
    for _e in engines:
        if not isinstance(_e, dict):
            continue
        _written = str(_e.get("engine") or "")
        if not _written or _written in registry:
            continue
        _reg = by_lower.get(_written.lower())
        if _reg and _reg != _written:
            out.append((_written, _reg))
    return out


def write_raw_snapshot(backend: str, payload: dict, verify_hf: bool = False) -> Path:
    """Write one backend's raw search findings to data/raw/<backend>-<UTC>.json.
    Each of the four Hermes search prompts (NVIDIA, Metal, CPU, AMD) writes its own
    timestamped file here; never overwrite another backend's file."""
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    ts = now_utc().strftime("%Y%m%d-%H%M%S")
    safe = re.sub(r"[^A-Za-z0-9_-]", "-", backend).lower()
    path = RAW_DIR / f"{safe}-{ts}.json"
    # Searches write once PER QUERY now, so two writes can land in the same
    # second: never overwrite, suffix -2, -3 ... (backend stays the first
    # '-'-separated token of the name, which self_correct_raw relies on).
    n = 2
    while path.exists():
        path = RAW_DIR / f"{safe}-{ts}-{n}.json"
        n += 1
    payload = dict(payload)
    # The engines registry is the store's top-level `engines` map. A casing slip
    # against a REGISTERED name must be visible in the leg's own log, not as a
    # red PR hours later (issue #645); a store that cannot be read must never
    # crash a search write, so the load is guarded.
    try:
        _registry_engines = json.loads(DATA.read_text()).get("engines") or {}
    except (OSError, ValueError):
        _registry_engines = {}
    # an `hf` field is a bare repo id (validate/README build the URL by
    # prefixing it) — collapse a full URL / doubled prefix BEFORE it lands in
    # data/raw, so a pasted URL can never 404 the raw-hf link check again.
    kept_models: list = []
    _link_cache: dict = {}
    for _m0 in payload.get("models") or []:
        if not isinstance(_m0, dict):
            kept_models.append(_m0)
            continue
        # Copy-on-write (issue #646): the id/hf rewrite, the formats rebuild and
        # the refused-row drop belong to THIS snapshot only. The shallow top
        # copy above did not cover the nested model dicts — they are the
        # CALLER's objects, and mutating them meant a caller that re-uses its
        # payload (a retry, a second backend, a batch write) silently wrote ids
        # it never composed and rows it never agreed to lose.
        _m = dict(_m0)
        if _m.get("hf"):
            _m["hf"] = normalize_hf_ref(_m["hf"])
        # The id must satisfy the store contract, or the raw snapshot fails
        # `search_contract` before ingest can even see it (issue #464: a leg wrote
        # `qwen3.8-27b-mlx_srv`).
        _id = str(_m.get("id") or "")
        if _id and not ID_PATTERN.match(_id):
            _fixed = contract_id(_id) or _slug(_m.get("name") or _id)
            print(f"[write-raw] id normalised {_id!r} -> {_fixed!r} (contract pattern)")
            _m["id"] = _fixed
            _id = _fixed
        # A registered engine name is matched EXACTLY, so `EXLlamaV3` beside the
        # registered `ExLlamaV3` (refresh PR #416) reds the PR for a typo. Name
        # the slip loudly HERE, in the leg's own log — never rename it: a
        # genuinely new engine stays unregistered for the auto-register path
        # (issue #645, AGENTS.md rule 6).
        if isinstance(_m.get("engines"), list):
            for _written, _reg in _engine_case_slips(_m["engines"], _registry_engines):
                print(f"[write-raw] WARN: {safe} wrote engine {_written!r} on model "
                      f"{_id!r}; the engines registry spells it {_reg!r} — a "
                      f"case-only slip. The written name is NOT renamed; a "
                      f"genuinely new engine stays unregistered and reds "
                      f"validation for a human. Re-run the search with the "
                      f"registered spelling if this was a typo.")
        # A guessed `owner/model` is not data (AGENTS.md rule 2), and the
        # ingest-time check (#333) only sees a NEW model once this snapshot has
        # landed and the refresh PR is open — where its only repairer is a bot
        # round that rewrites the guess SILENTLY. Refuse it HERE, in the leg that
        # made it (issue #417). Only a DEFINITIVE answer (401/404) refuses: a
        # 429/5xx/transport keeps the value, because a rate-limited API must
        # never look like a fabricated id.
        if verify_hf and _m.get("hf") and hf_repo_resolves(_m["hf"]) is False:
            print(f"[write-raw] WARN: {safe} refused model {_id!r}: HF "
                  f"{_m['hf']!r} does not resolve — look the repo up and re-run; "
                  f"a guessed id must not reach the PR")
            continue
        formats: list = []
        for _f0 in _m.get("formats") or []:
            if not isinstance(_f0, dict):
                formats.append(_f0)
                continue
            _f = dict(_f0)   # copy-on-write (issue #646): the caller's format dict stays as sent
            if _f.get("hf"):
                _f["hf"] = normalize_hf_ref(_f["hf"])
                if _f["hf"] == _m.get("hf"):
                    formats.append(_f)       # same repo: already verified above
                    continue
                if verify_hf and hf_repo_resolves(_f["hf"]) is False:
                    print(f"[write-raw] WARN: {safe} refused format "
                          f"{_f.get('name')!r} on model {_id!r}: HF {_f['hf']!r} "
                          f"does not resolve — look the repo up and re-run")
                    continue
            formats.append(_f)
        if "formats" in _m:
            _m["formats"] = formats
        # The same payload carries two more links, and today their dead values
        # are first seen by `check_links_resolve` on the open refresh PR — the
        # two-pipelines-later shape issue #417 removed for `hf` (issue #644).
        # A figure must trace to a real post, so a DEFINITIVELY dead
        # `source_post` refuses the measurement; a dead `engine_repo` only drops
        # the key (the engine stays unregistered for a human, rule 6).
        # Indeterminate answers (403/429/5xx/transport) keep every value.
        if verify_hf and isinstance(_m.get("engines"), list):
            kept_engines: list = []
            for _e in _m["engines"]:
                if not isinstance(_e, dict):
                    kept_engines.append(_e)
                    continue
                if _e.get("source_post") and url_resolves(_e["source_post"], _link_cache) is False:
                    print(f"[write-raw] WARN: {safe} refused measurement on model "
                          f"{_id!r}: source_post {_e['source_post']!r} does not "
                          f"resolve — the figure must trace to a real post; look "
                          f"the post up and re-run")
                    continue
                if _e.get("engine_repo") and url_resolves(_e["engine_repo"], _link_cache) is False:
                    print(f"[write-raw] WARN: {safe} refused engine_repo "
                          f"{_e['engine_repo']!r} on model {_id!r}: it does not "
                          f"resolve — the key is dropped and the engine stays "
                          f"unregistered for a human (rule 6)")
                    _e = {k: v for k, v in _e.items() if k != "engine_repo"}
                kept_engines.append(_e)
            _m["engines"] = kept_engines
        kept_models.append(_m)
    if "models" in payload:
        payload["models"] = kept_models
    payload.setdefault("generated_utc", now_utc().strftime("%Y-%m-%dT%H:%M:%SZ"))
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n")
    return path

def _collect_seen_posts(m: dict) -> list[dict]:
    """Derive engagement.seen_posts from a model's engine measurements: one
    entry per distinct source_post URL, dated by the measurement date. This is
    the post-granularity signal that powers the 7-day trending aggregation."""
    out = []
    for e in m.get("engines", []):
        url = e.get("source_post", "")
        if not url or not e.get("date"):
            continue
        p = {"url": url, "date": e["date"], "engine": e.get("engine", ""), "tps": str(e.get("tps", "")),
             "hardware": e.get("hardware", "") or "", "quant": e.get("quant", "") or ""}
        for k in _POST_SIGNALS:
            try:
                p[k] = max(0, int(float(e.get(k) or 0)))
            except (TypeError, ValueError):
                p[k] = 0
        out.append(p)
    return dedupe_posts(out)

_RAW_FILENAME_STAMP = re.compile(r"-(\d{8})-(\d{6})(?:-\d+)?\.json$")

def parse_utc_stamp(value) -> datetime | None:
    """Parse a `generated_utc` stamp (`YYYY-MM-DDTHH:MM:SSZ`) into a tz-aware
    datetime. None when it is missing or unparseable, so a caller can treat
    "no usable stamp" as fail-open rather than guess a time."""
    if not isinstance(value, str) or not value:
        return None
    try:
        return datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except ValueError:
        return None

def raw_snapshot_stamp(path: Path, data: dict | None = None) -> datetime | None:
    """The instant a raw snapshot was captured: its own `generated_utc` when
    that parses, else the `<YYYYMMDD>-<HHMMSS>` stamp its writer put in the
    filename (`write_raw_snapshot`). None when neither parses — the caller
    then reads the file, so a snapshot this code cannot date is never silently
    dropped. The field is preferred over the name because `self_correct_raw`
    refreshes it when it corrects a snapshot, and a corrected snapshot must be
    re-merged rather than skipped as "old"."""
    if isinstance(data, dict):
        stamp = parse_utc_stamp(data.get("generated_utc"))
        if stamp is not None:
            return stamp
    m = _RAW_FILENAME_STAMP.search(path.name)
    if not m:
        return None
    try:
        return datetime.strptime(m.group(1) + m.group(2), "%Y%m%d%H%M%S").replace(tzinfo=timezone.utc)
    except ValueError:
        return None

HF_MODEL_API = "https://huggingface.co/api/models"


def url_resolves(url, cache: dict | None = None) -> bool | None:
    """True for a URL that answers, False ONLY when the answer is DEFINITIVE
    (404/410 — the same dead codes `check_links_resolve` fails CI on), None when
    the check could not tell (403/429/5xx, a transport error, a non-URL).

    The write-time twin of `hf_repo_resolves` for the two other links a raw
    payload carries (`source_post`, `engine_repo`): a rate-limited or briefly
    down target must never look like a fabricated link. `cache` (one dict per
    write) keeps a repeated URL at one request (issue #644)."""
    if not isinstance(url, str) or not url.startswith(("http://", "https://")):
        return None
    if cache is not None and url in cache:
        return cache[url]
    req = urllib.request.Request(url, method="HEAD",
                                 headers={"User-Agent": "trending-local-llms"})
    try:
        with urllib.request.urlopen(req, timeout=10):
            answer = True
    except urllib.error.HTTPError as e:
        answer = False if e.code in (404, 410) else None
    except (urllib.error.URLError, TimeoutError, ValueError, OSError):
        answer = None
    if cache is not None:
        cache[url] = answer
    return answer


def hf_repo_resolves(repo_id) -> bool | None:
    """True for a Hugging Face repo id that answers, False only when the answer
    is DEFINITIVE (401/404), None when the check could not tell (no id, a
    transport error, 403/429/5xx). A rate-limited or briefly-down API must never
    be reported as a bad link — the whole point is to name a guessed id, not to
    add a flaky failure.

    `HF_MODEL_API` overrides the endpoint (tests point it at a local server)."""
    if not isinstance(repo_id, str) or "/" not in repo_id.strip("/"):
        return None
    base = os.environ.get("HF_MODEL_API", HF_MODEL_API)
    req = urllib.request.Request(f"{base.rstrip('/')}/{repo_id.strip('/')}",
                                 headers={"User-Agent": "trending-local-llms"})
    tok = os.environ.get("HF_TOKEN")
    if tok:
        req.add_header("Authorization", f"Bearer {tok}")
    try:
        with urllib.request.urlopen(req, timeout=10):
            return True
    except urllib.error.HTTPError as e:
        return False if e.code in (401, 404) else None
    except (urllib.error.URLError, TimeoutError, ValueError, OSError):
        return None


def note_unresolved_hf(model: dict) -> None:
    """Name a NEW model's Hugging Face repo that does not resolve, in the run
    that produced it (issue #333).

    `check_links_resolve` already fails the PR on a dead link, but that is the
    first moment anyone sees it, and by then the refresh has opened a PR whose
    only repairer is a bot round. One line here makes a guessed id visible in the
    refresh run itself. Report-only: a guessed id costs a fix round, not a
    blocked refresh."""
    ids = []
    if model.get("hf"):
        ids.append(("hf", model["hf"]))
    for f in model.get("formats") or []:
        if isinstance(f, dict) and f.get("hf") and f["hf"] != model.get("hf"):
            ids.append(("format-hf", f["hf"]))
    for kind, repo in ids:
        if hf_repo_resolves(repo) is False:
            print(f"[ingest] HF {kind} {repo!r} does NOT resolve ({model.get('id')}) "
                  f"— the link check will fail this PR")


#: Shapes that can only be a QUANT or a format, never an inference-engine name.
_QUANT_SHAPE = re.compile(
    # `exl\d+` needs a DIGIT: `ExLlamaV3` is a real registered engine, and a bare `exl`
    # with zero-or-more digits refused it whenever the registry was not consulted.
    r"(?:nv|mx)?fp\d+|bf16|fp16|fp32|int[48]|awq|gptq|gguf|exl\d+|w\d+a\d+|q[2-8](?:_[a-z0-9]+)*", re.I
)
#: Shapes that can only be HARDWARE, never an inference-engine name (issue #458, second
#: measured shape). `Bonsai Oryon` was written for `bonsai-2-9b` on 2026-10-20: Oryon is
#: Qualcomm's CPU core, so the name was manufactured from the model plus the CPU — and it
#: carries no quant token, so `_QUANT_SHAPE` alone could not see it. The boundaries matter
#: in BOTH directions: `strixite` is a real engine and must not match `strix`.
_HW_SHAPE = re.compile(
    r"\b(?:oryon|snapdragon|ryzen|epyc|xeon|radeon|geforce|rtx|gtx|instinct|dgx|"
    r"strix(?![a-z])|halo|apple\s+m\d|m[1-5]\s*(?:max|ultra|pro))\b",
    re.I,
)


def _flat_token(value: object) -> str:
    """Case-folded, punctuation-free form, so `FP4-Local` and `Qwen3.8-Flash-Next-FP4-Local`
    are compared as tokens instead of spellings."""
    return re.sub(r"[^a-z0-9]", "", str(value or "").lower())


def fabricated_engine_reason(engine: object, model: dict, registry: dict) -> str | None:
    """Why `engine` cannot be a real engine name — or None when it could be (issue #458).

    Only a name that is PROVABLY derived from the model or the quant is refused. A genuine
    engine that is simply not registered yet (`SomeRealServe`, engine_repo fetched or not)
    returns None and keeps reding `make validate` for a human — that is the documented
    behaviour and this guard must not swallow it.
    """
    name = str(engine or "").strip()
    if not name or name in (registry or {}):
        return None
    # A DECLARED spelling of a registered engine (issue #795) is not a fabrication:
    # 'Bonsai Oryon' carries the hardware token `oryon` (the rule's own measured
    # shape), yet it is the registry map's key for the engine that produced the
    # figure ('llama.cpp (PrismML fork)'). canonical_engine_name resolves it only
    # when the target is registered, so an unknown name still falls through to the
    # provable-shape refusal below and keeps reding `make validate` for a human.
    import engine_registry as _er
    if _er.canonical_engine_name(name, registry) != name:
        return None
    # ONLY a provable shape is refused: a QUANTIZATION token in the engine name. An
    # engine name never contains FP4/NVFP4/Q4_K_M/AWQ/GGUF, so that alone proves the name
    # was manufactured from the quant. A model-name SUBSTRING is NOT proof — measured while
    # building this: `WebLLM` is a real engine that appears inside
    # `Llama-3.1-8B (WebLLM)` and heads `webllm-llama-3.1-8b-inbrowser`, and a substring
    # rule refused a legitimate measurement (tests/test_7day_aggregation.py). A genuinely
    # unknown engine must keep failing validation for a human instead.
    quant = _QUANT_SHAPE.search(name)
    if quant:
        return f"the name carries the quantization token {quant.group(0)!r}"
    hw = _HW_SHAPE.search(name)
    if hw:
        return f"the name carries the hardware token {hw.group(0)!r}"
    return None


#: Every refusal seam, by function name (issue #888). ONE registry: the ledger
#: refuses to record a stage it does not know (rule 6d — a stage name that drifts
#: from the seam names makes the ledger silently unreadable).
REFUSAL_STAGES = (
    "refuse_fabricated_engines",
    "refuse_misattributed_measurements",
    "refuse_cross_model_duplicate_measurements",
    "refuse_weight_gb_contradictions",
)

#: Which RANKED footprint dimension (data_gap_analysis.DIMENSIONS key) each seam's
#: refusal takes away from the model. Only the weight-gb seam maps to a ranked
#: dimension; the other three refuse a measurement for reasons of IDENTITY (a fake
#: engine, a text naming another model, a copy of a figure already owned elsewhere),
#: and the gap analysis reports those as their own class beside the dimension map.
#: Read by data_gap_analysis — never a second copy of this mapping there.
REFUSAL_STAGE_DIMENSIONS = {
    "refuse_weight_gb_contradictions": "weight_gb",
}


def record_ingest_refusals(
    model: dict,
    stage: str,
    refused: list[tuple[str, str, str]],
    backend: object,
    path: Path | None = None,
) -> int:
    """Record every refused (engine, why, source_post) in the ledger; return how many were recorded.

    The refusal seams (#458/#468/#702/#615) print their refusal loudly and drop the
    measurement from the row — but until issue #888 the drop left NO trace the gap
    analysis could read, so a model whose figure was CAPTURED-then-DROPPED was
    reported as "no captured post states it", which sent a re-search after a post the
    pipeline already has. Every refusal therefore lands here: backend, model, engine,
    reason, source post, stage, timestamp. Append-only (rule 3b): an unreadable or
    malformed ledger is reported loudly and NOT rewritten — a refusal still visible
    in the log beats a ledger silently replaced.
    A finding already in the ledger — same (stage, model, engine, reason, source_post) —
    is NOT copied again: its `seen_count` grows and `last_seen_utc` moves (issue #1148),
    so the file holds one record per refusal a reader would act on, not one per run.
    """
    if not refused:
        return 0
    if stage not in REFUSAL_STAGES:
        raise ValueError(
            f"record_ingest_refusals: unknown refusal stage {stage!r} — "
            f"the seams are {REFUSAL_STAGES}"
        )
    if path is None and not REFUSALS_LANDING_DECLARED:
        # Issue #1155: no declared landing stage. The refusal stands in the log (the seam
        # printed it before calling here, and the ingest summaries state the count the pass
        # did NOT land) and the tracked ledger is NOT touched — only the refresh delivery, or
        # a caller that names its own ledger path, lands a record.
        return len(refused)
    p = path or REFUSALS_FILE
    doc: dict = {"refusals": []}
    if p.exists():
        try:
            loaded = json.loads(p.read_text())
        except Exception as exc:  # noqa: BLE001
            print(
                f"[ingest] refusals ledger {p.name} is unreadable ({exc}) — NOT "
                f"rewriting it (append-only, rule 3b); the refusal stands in the log"
            )
            return 0
        if not isinstance(loaded, dict) or not isinstance(loaded.get("refusals"), list):
            print(
                f"[ingest] refusals ledger {p.name} has an unexpected shape — NOT "
                f"rewriting it (append-only, rule 3b); the refusal stands in the log"
            )
            return 0
        doc = loaded
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    mid = str(model.get("id") or model.get("name") or "unknown")
    # Issue #1148: the ledger records a FINDING, not a run. One validation pass re-arrives
    # at the same refusal, and the shipped file held 3 distinct findings across 92 records,
    # so the finding a reader needs was buried under copies of it. A repeat of an existing
    # finding — (stage, model, engine, reason, source_post) — now RAISES `seen_count` and
    # stamps `last_seen_utc` on the record already there instead of appending a copy; the
    # original `utc` never moves (rule 3b: a key may only be ADDED, a counter may only GROW,
    # no recorded value is ever shrunk or removed). A finding not yet recorded still appends
    # exactly ONE record, with `seen_count: 1`.
    def _finding_key(stage_, model_, engine_, reason_, post_) -> tuple[str, str, str, str, str]:
        return (str(stage_), str(model_), str(engine_), str(reason_), str(post_))

    known: dict[tuple[str, str, str, str, str], dict] = {}
    for rec in doc["refusals"]:
        if isinstance(rec, dict):
            known.setdefault(
                _finding_key(rec.get("stage"), rec.get("model"), rec.get("engine"),
                             rec.get("reason"), rec.get("source_post")), rec)
    recorded_new = repeated = 0
    for engine, why, post in refused:
        key = _finding_key(stage, mid, engine, why, post)
        hit = known.get(key)
        if hit is None:
            record = {
                "utc": now,
                "stage": stage,
                "backend": str(backend or "unknown"),
                "model": mid,
                "engine": str(engine),
                "reason": str(why),
                "source_post": str(post),
                "seen_count": 1,
            }
            known[key] = record
            doc["refusals"].append(record)
            recorded_new += 1
        else:
            hit["seen_count"] = int(hit.get("seen_count") or 1) + 1
            hit["last_seen_utc"] = now
            repeated += 1
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n")
    if repeated:
        print(f"[ingest] refusals ledger: {recorded_new} new record(s), {repeated} repeat(s) "
              f"counted on the record already there (issue #1148 — the ledger records findings, "
              f"not validation runs)")
    return len(refused)


def refuse_fabricated_engines(
    model: dict, registry: dict
) -> tuple[list[dict], list[tuple[str, str, str]]]:
    """Split a model's measurements into (kept, [(engine, why, source_post)] refused).

    The post travels with the refusal so the log line names the thing a human can open.
    """
    kept: list[dict] = []
    refused: list[tuple[str, str, str]] = []
    for e in model.get("engines") or []:
        why = fabricated_engine_reason(e.get("engine"), model, registry)
        if why:
            refused.append((str(e.get("engine")), why, str(e.get("source_post") or model.get("source_post") or "unknown")))
        else:
            kept.append(e)
    return kept, refused


def weight_gb_contradiction_reason(e: dict, model: dict, store: dict | None) -> str | None:
    """Why `e`'s stated `weight_gb` cannot belong to `model` — or None when it could.

    The refusal is the write-time half of the #614 reader guard: a stated value that is more
    than `WEIGHTS_CONTRADICTION_FACTOR` away from the model's OWN footprint is not this model's
    weights (measured: Bonsai 2 9B, a 2 GB ternary model, carried `~493GB NVFP4` on a 4x M5
    Ultra run that the tier ladder read as proof it needs a 512 GB machine). The model's own
    footprint is its model-level `weight_gb`; when the raw row does not state one, the store's
    existing row for the same id supplies it (a raw row often carries only per-measurement
    footprints while the store holds the model-level one merged from an earlier capture). A row
    with no stated weight, or no own footprint anywhere, returns None (fail-open — unknown
    proves nothing; never refuse what is not provable).
    """
    stated = _gb_value(e.get("weight_gb"))
    if stated is None:
        return None
    model_level = _gb_value(model.get("weight_gb"))
    if model_level is None and store is not None and model.get("id"):
        for m in store.get("models", []):
            if m.get("id") == model["id"]:
                model_level = _gb_value(m.get("weight_gb"))
                break
    if model_level is None or model_level <= 0:
        return None
    ratio = max(stated, model_level) / min(stated, model_level)
    if ratio <= WEIGHTS_CONTRADICTION_FACTOR:
        return None
    return (
        f"stated weight_gb {e.get('weight_gb')!r} is {ratio:.1f}x the model's own footprint "
        f"{model.get('weight_gb') or f'{model_level:g} GB'} — a figure that cannot belong to "
        f"this model"
    )


def refuse_weight_gb_contradictions(
    model: dict, store: dict | None = None
) -> tuple[list[dict], list[tuple[str, str, str]]]:
    """Split a model's measurements into (kept, [(engine, why, source_post)] refused).

    Applied at INGEST, before a raw row merges into the store, so a measurement whose stated
    `weight_gb` contradicts the model's own footprint by more than `WEIGHTS_CONTRADICTION_FACTOR`
    never lands (the same seam as `refuse_fabricated_engines` #458, `refuse_misattributed_measurements`
    #468 and `refuse_cross_model_duplicate_measurements` #702), loudly naming the source post so
    a human can open the evidence. A measurement with no stated weight, or whose model has no
    own footprint anywhere, is kept (fail-open).
    """
    kept: list[dict] = []
    refused: list[tuple[str, str, str]] = []
    for e in model.get("engines") or []:
        why = weight_gb_contradiction_reason(e, model, store)
        if why:
            refused.append((str(e.get("engine")), why,
                            str(e.get("source_post") or model.get("source_post") or "unknown")))
        else:
            kept.append(e)
    return kept, refused



#: The attribution exception mapping is DATA (issue #652): an optional
#: `measurement_model_aliases` key on a model row — the store model ids whose
#: names a measurement on that row may legitimately mention (a variant row
#: naming its base model, a bake-off row naming the model it compares against).
#: There is deliberately no code literal for it: a documented exception must be
#: reviewable in the store/contract diff and validated by `make validate`
#: (`check_measurement_alias_map`), and a refresh rewrites scripts but never data.
def measurement_model_aliases(model: dict, store: dict | None = None) -> set[str]:
    """The model ids a measurement on this row may mention, read FROM THE ROWS.

    The incoming row's own `measurement_model_aliases` plus the same-id STORE
    row's (a new raw row inherits the exception already reviewed into the store).
    Counterpart resolution through the store happens at the point of use in
    `misattributed_measurement_reason`.
    """
    ids: set[str] = set()
    for src in (model, next((x for x in (store or {}).get("models", [])
                             if str(x.get("id") or "").lower()
                             == str(model.get("id") or "").lower() and x is not model), None)):
        if not src:
            continue
        for mid in (src.get("measurement_model_aliases") or []):
            mid = str(mid or "").strip().lower()
            if mid:
                ids.add(mid)
    return ids

#: The single source of truth for an IDENTICAL cross-model measurement tuple.
#: Keyed by the SAME identity the ingest-time refusal reads — (engine, tps, date,
#: source_post) -> [model ids] — the date-keyed identity shared with the post-merge
#: gate (`cross_row_duplicate_identity`, issue #971). Every remaining tuple is one of:
#:   * the SAME model under two store ids (qwen3.8-27b / -swift, bonsai = ternary
#:     qwen3.8-27b, phone variants, qwen3-30b = its A3B id), or
#:   * a post that measured BOTH models (the GuideboardLabs Agon bench reports the
#:     same median for LFM2.5 and Qwen3.6-35B-A3B on vLLM; laky_fx's PS5 demo
#:     reports each model's own range.
#: The #695 test imports this list so the ingest-time refusal and the post-merge
#: gate read the SAME allow-list and never disagree (issue #702).
CROSS_MODEL_ALLOW_LIST: dict[tuple[str, str, str, str], set[str]] = {
    ("llama.cpp", "80.76", "2026-10-22",
     "https://lightbrd.com/Oluwaphilemon1/status/2113070110038450648"):
        {"qwen3.8-27b", "qwen3.8-27b-dflash2-teksedge3090"},
    ("llama.cpp", "45", "2026-10-07",
     "https://lightbrd.com/Oluwaphilemon1/status/2107653402540790112"):
        {"qwen3.8-27b", "qwen3.8-27b-swift"},
    ("MLX", "34.5", "2026-09-18",
     "https://lightbrd.com/Oluwaphilemon1/status/2100946755487457783"):
        {"bonsai-2-27b-mac-m4-max", "qwen3.8-27b"},
    ("llama.cpp", "69", "2026-10-23",
     "https://lightbrd.com/Oluwaphilemon1/status/2113439191832916273"):
        {"qwen3.6-35b-a3b", "qwen3.6-35b-a3b-kapitsa-m4-pro-mtp"},
    ("vLLM", "25.4", "2026-10-14",
     "https://lightbrd.com/GuideboardLabs/status/2110246672166699354"):
        {"lfm2.5-24b-a2b", "qwen3.6-35b-a3b"},
    ("llama.cpp", "190", "2026-07-11",
     "https://lightbrd.com/Whimsicali/status/2075976039113904260"):
        {"qwen3.6-35b-a3b", "qwopus3.6-35b-a3b-coder-mtp"},
    ("MLX", "9", "2026-09-18",
     "https://lightbrd.com/allambition/status/2101077523027435878"):
        {"bonsai-2-27b", "qwen3.8-27b-bonsai-2"},
    ("MLX", "120", "2026-10-15",
     "https://lightbrd.com/eltc9584/status/2111091999638229038"):
        {"bonsai-2-2b", "bonsai-2-2b-phone"},
    ("MLX", "34", "2026-10-16",
     "https://lightbrd.com/eltc9584/status/2111091999638229038"):
        {"bonsai-2-9b", "bonsai-2-9b-phone"},
    ("MLX", "106", "2026-10-10",
     "https://lightbrd.com/pratikg/status/2108994425166967019"):
        {"qwen3-30b", "qwen3-30b-a3b"},
    ("llama.cpp (strix-llama.cpp fork)", "21",
     "2026-10-17",
     "https://lightbrd.com/laky_fx/status/2111512795803988237"):
        {"qwen3.5-0.8b", "qwen3.8-27b-ps5-llamacpp"},
}

_COMPARISON_CUE = re.compile(
    r"\b(?:vs\.?|versus|compar\w*|baseline|than|beats?|against|not the|instead of|while)\b", re.I
)

_TPS_FIGURE_RE = re.compile(
    r"\b\d+(?:\.\d+)?(?:\s*(?:-|–|to)\s*\d+(?:\.\d+)?)?\s*"
    r"(?:t/s|tok(?:s)?/s|tps|tokens?/s|tokens? per sec\w*)\b",
    re.I,
)


def _norm_model_name(text: object) -> str:
    """Case-folded, separator-normalised form of a model name for identity comparison.

    Digits are split from the letters (`Qwen3.8` -> `qwen 3.8`) so the same family is
    written one way whether a source spells it `Qwen3.8-27B` or `Qwen 3.8 27B`.
    """
    t = re.sub(r"[-_]+", " ", str(text or "").lower())
    t = re.sub(r"(?<=[a-z])(?=\d)", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def measurement_model_identity(name: object) -> tuple[str, str, str] | None:
    """(family, version, params) from a model name — or None when params are unknown.

    `Qwen3.8-27B` -> ('qwen', '3.8', '27b'); `Qwen 27B` -> ('qwen', None, '27b');
    `Qwen3.8-Flash-Next 125B` -> ('qwen', '3.8', None) — a variant name puts words
    between the version and the size, so its params are UNKNOWN and the guard fails
    open (it never guesses a refusal from a name it could not parse).
    """
    n = _norm_model_name(name)
    m = re.match(r"^([a-z]+)\s*(\d+(?:\.\d+)?)?\s*(\d+(?:\.\d+)?\s*[bm])?\b", n)
    if not m or not m.group(1):
        return None
    params = (m.group(3) or "").replace(" ", "")
    return (m.group(1), m.group(2), params) if params else None


def named_models_in_text(text: object) -> set[tuple[str, str, str]]:
    """(family, version, params) triples a free-text measurement field NAMES."""
    t = _norm_model_name(text)
    out: set[tuple[str, str, str]] = set()
    for family, ver, params in re.findall(
        r"\b([a-z][a-z0-9]*)\s*(\d+(?:\.\d+)?)\s+(\d+(?:\.\d+)?\s*[bm])\b", t
    ):
        out.add((family, ver, params.replace(" ", "")))
    return out


#: A parameter size stated with NO model attached to it — issue #1018. The measured
# defect: a `Qwen 3.6 27B` row whose `quant` reads "Q4_K_M (16.8GB weights),
# + flash-attention + kv-cache q4_0; 30 tok/s at 70B Q4" — the figure sits at a
# 70B parameter size and the sentence names NO model, so `named_models_in_text`
# (family + version + params) sees nothing and the #468 seam is blind to it.
# The number must stand alone (a lookbehind refuses the `B` of `A2B` /
# `LFM2.5-24B-A2B`) and must sit in a quant/throughput phrase, so "16.8GB weights",
# "256GB", "1.58TB/s" and "RTX 5090" never match (measured over data/raw: the only
# captures that trip it are the two 70B sentences on the 27B row).
_BARE_PARAM_SIZE_RE = re.compile(
    r"(?<![A-Za-z0-9.])(?:\b(?:at|on|for|in|with|vs\.?)\s+(\d{1,4}(?:\.\d+)?)\s*[Bb]\b"
    r"|(\d{1,4}(?:\.\d+)?)\s*[Bb]\s+"
    r"(?:Q\d|FP\d|IQ\d|GGUF|dense|MoE|models?|runs?|weights?|quant|served|serving|running)\b)",
    re.I,
)


def bare_param_sizes_in_text(text: object, named_params: set[str] | None = None) -> set[str]:
    """The parameter sizes a measurement's text states WITHOUT naming a model.

    A size that is part of a family-named mention ("Qwen 3.5 35B") is NOT bare: the
    #468 seam already governs it, and a second verdict on the same mention would
    double-count one sentence (rule 6d: one proof per defect).
    """
    named = named_params or set()
    out: set[str] = set()
    for a, b in _BARE_PARAM_SIZE_RE.findall(str(text or "")):
        digits = a or b
        if digits:
            out.add(digits.lower() + "b")
    return {p for p in out if p not in named}


def bare_param_size_figure_reason(
    text: str, own: tuple[str, str, str], *, cue: bool, figures: int, own_named: bool,
    named_params: set[str],
) -> str | None:
    """Why a measurement states a figure at a parameter size the row is not — or None.

    The same rescues as the named-model proof apply, unchanged: a comparison cue with
    exactly one t/s figure is a JOINT figure (issue #651), a cue with several figures is
    a per-model bake-off, a text that names the row's own model too is a multi-model
    post about this row, and a size equal to the row's own is the row's own figure.
    """
    sizes = bare_param_sizes_in_text(text, named_params)
    if own[2] in sizes:
        return None  # the bare size IS this row's size
    foreign = sorted((p for p in sizes if p != own[2]), key=lambda p: -float(p.rstrip("b")))
    if not foreign:
        return None
    if cue and figures == 1:
        return (f"its text reports a JOINT figure: one t/s value at {foreign[0]} against "
                f"{own[0]} {own[1] or ''} {own[2]} (a joint figure is not attributable to "
                f"one row; record a documented exception in the row's "
                f"measurement_model_aliases)").replace("  ", " ")
    if cue or own_named:
        return None  # a bake-off sentence, or a post that names this row too
    return (f"its text states a figure at {foreign[0]} with no model named, but the row is "
            f"{own[0]} {own[1] or ''} {own[2]} (a figure at another parameter size is not "
            f"attributable to this row; name the model in the measurement text, or record "
            f"a documented exception in the row's measurement_model_aliases)"
            ).replace("  ", " ")


def misattributed_measurement_reason(
    measurement: dict, model: dict, store: dict | None = None
) -> str | None:
    """Why a measurement's own text names a DIFFERENT model than the row — or None.

    The proof is narrow on purpose: the text names a model of the SAME FAMILY whose
    parameter size differs from the row's own — the measured defect: a `Qwen 3.6 27B`
    row whose `quant` reads "Qwen 3.5 35B served through LM Studio ...". Cross-family
    mentions are comparison context; a comparison cue rescues a bake-off sentence; a
    text that names the row's own model too is a multi-model post about this row; and
    `measurement_model_aliases` on the row documents the remaining real exceptions
    (issue #652). A row whose
    own params cannot be parsed fails open. A comparison cue no longer rescues
    everything (issue #651): a same-family, different-params mention with EXACTLY
    ONE t/s figure in the text is a JOINT figure — not attributable to one row —
    and is refused; two or more figures is a per-model bake-off and is kept. The
    remaining real exceptions are documented on the ROW as `measurement_model_aliases`
    (issue #652). A family-named mention is not the only proof (issue #1018): a size the
    text states with NO model attached to it — "30 tok/s at 70B Q4" on a 27B row — is the
    same defect, caught by `bare_param_size_figure_reason` with the same rescues. There is
    exactly ONE implementation (rule 6d): the ingest refusal and the validator's report
    both call this.
    """
    own = measurement_model_identity(
        model.get("name") or model.get("full_name") or model.get("id") or model.get("hf")
    )
    if own is None:
        return None
    text = " ".join(
        p for p in (str(measurement.get(k) or "") for k in ("quant", "why")) if p
    ) or str(model.get("why") or "")
    if not text.strip():
        return None
    cue = bool(_COMPARISON_CUE.search(text))
    figures = len(_TPS_FIGURE_RE.findall(text))
    norm = _norm_model_name(text)
    own_phrases = {
        _norm_model_name(str(model.get(k) or "").split("/")[-1])
        for k in ("name", "full_name", "id", "hf") if model.get(k)
    }
    own_named = any(p and p in norm for p in own_phrases)
    alias_ids = measurement_model_aliases(model, store)
    allowed: set[tuple[str, str, str]] = set()
    for mid in alias_ids:
        other = next((x for x in (store or {}).get("models", []) if x.get("id") == mid), None)
        if other is not None:
            if cross_identity_alias_reason(model, other) and not alias_pending_ruling(model.get("id"), mid):
                continue  # a cross-identity alias is INERT: it can never legitimize a misattribution (#1207)
            ident = measurement_model_identity(other.get("name") or other.get("id"))
            if ident:
                allowed.add(ident)
    others = [(family, ver, params) for family, ver, params in named_models_in_text(text)
              if family == own[0] and params != own[2] and (family, ver, params) not in allowed]
    if not others:
        # No family-named cross-size mention: ask the SECOND proof (issue #1018) — a
        # parameter size the text states with no model attached to it at all.
        return bare_param_size_figure_reason(
            text, own, cue=cue, figures=figures, own_named=own_named,
            named_params={params for _, _, params in named_models_in_text(text)}
            | {params for _, _, params in allowed},
        )
    family, ver, params = others[0]
    if cue and figures == 1:
        # issue #651: one figure for a comparison of two models is a JOINT figure —
        # it cannot be attributed to one row, so the measurement is refused.
        return (f"its text reports a JOINT figure: one t/s value comparing "
                f"{family} {ver or ''} {params} with {own[0]} {own[1] or ''} {own[2]} "
                f"(a joint figure is not attributable to one row; record a documented "
                f"exception in the row's measurement_model_aliases)").replace("  ", " ")
    if cue:
        return None  # a comparison sentence with no single figure stays kept
    if own_named:
        return None  # the post measures this row's model too: not a misattribution
    return (f"its text names {family} {ver or ''} {params}, but the row is "
            f"{own[0]} {own[1] or ''} {own[2]} (if this row may legitimately name "
            f"that model, document the exception in the row's "
            f"measurement_model_aliases)").replace("  ", " ")


def refuse_misattributed_measurements(
    model: dict, store: dict | None = None
) -> tuple[list[dict], list[tuple[str, str, str]]]:
    """Split a model's measurements into (kept, [(engine, why, source_post)] refused).

    Applied at INGEST, before a raw row merges into the store, so a measurement whose
    text names another model never lands on the wrong row — the same seam as
    `refuse_fabricated_engines` (issue #458), and the refusal carries the post so a
    human can open the evidence. An explicit `measurement_model_aliases` entry on
    the row documents a real exception instead of widening the rule (issue #652).
    """
    kept: list[dict] = []
    refused: list[tuple[str, str, str]] = []
    for e in model.get("engines") or []:
        why = misattributed_measurement_reason(e, model, store)
        if why:
            refused.append((str(e.get("engine")), why,
                            str(e.get("source_post") or model.get("source_post") or "unknown")))
        else:
            kept.append(e)
    return kept, refused


def cross_row_duplicate_identity(e: dict) -> tuple[tuple | None, tuple | None]:
    """The identity signatures a measurement carries for cross-row duplicate
    detection, exactly as `validate.cross_row_duplicate_measures` reads them.

    ONE implementation (rule 6d): the ingest-time refusal
    (`refuse_cross_model_duplicate_measures`) and the post-merge gate
    (`validate.cross_row_duplicate_measurements`) both key on these, so the two
    seams can never disagree about what a duplicate is, and no second key-building
    copy can drift (issue #971). Returns (same_post, variant):

      * same_post = (engine, tps, date, source_post) when a source post is present
        — the signature a copy of one post's figure onto another model id carries.
        Keyed on DATE, never hardware: a capture that re-files the same figure with
        a renamed hardware label ("R9700" vs "AMD R9700") still collides.
      * variant   = (engine, tps, date) when engine and date are present — the
        signature a variant row shares with its base across a DIFFERENT post.

    A measurement with no tps participates in neither signature.
    """
    tps = e.get("tps")
    if tps is None:
        return None, None
    eng = str(e.get("engine") or "").strip()
    date = str(e.get("date") or "").strip()
    post = str(e.get("source_post") or "").strip()
    same_post = (eng, str(tps), date, post) if post else None
    variant = (eng, str(tps), date) if (eng and date) else None
    return same_post, variant


def _cross_model_identity(e: dict) -> tuple[str, str, str, str]:
    """The (engine, tps, hardware, source_post) OWNERSHIP key of a footprint tuple.

    NOT the cross-row duplicate identity — that is `cross_row_duplicate_identity`
    (#971, date-keyed, shared with the post-merge gate). This hardware-keyed tuple
    is the ownership key the data-gap JOIN uses to trace a captured footprint
    sentence to the store row that uniquely carries that run (issues #411/#912),
    and `validate.same_post_cross_model_duplicates` reads it for its REPORT-ONLY
    historical scan. The refusal seam and the gate key on date, not this.
    """
    return (str(e.get("engine") or ""), str(e.get("tps") or ""),
            str(e.get("hardware") or ""), str(e.get("source_post") or ""))


def cross_model_carriers(
    store: dict
) -> dict[tuple[str, str, str, str], set[str]]:
    """(engine, tps, date, source_post) -> {model ids} ALREADY carrying it.

    Built from the established store only, exactly as the underlying defect is
    defined — a raw measurement whose SAME-POST identity ALREADY EXISTS on a
    different, already-merged model id (issue #702: "already exists on a different
    model id"). The identity is the date-keyed one shared with the post-merge gate
    (`cross_row_duplicate_identity`, issue #971) — NOT the hardware-keyed tuple the
    data-gap JOIN and the #693 report scan read — so a capture that re-files a
    figure with a renamed hardware label ("R9700" vs "AMD R9700", same date, same
    post) collides here and is refused at ingest, instead of passing to validate.
    The batch row being checked is compared against these carriers, so a
    legitimate established owner is never refused; only the copy arriving at
    ingest is.
    """
    carriers: dict[tuple[str, str, str, str], set[str]] = {}
    for m in store.get("models") or []:
        mid = str(m.get("id") or m.get("name") or "?")
        for e in m.get("engines") or []:
            same_post, _ = cross_row_duplicate_identity(e)
            if same_post:
                carriers.setdefault(same_post, set()).add(mid)
    return carriers


def refuse_cross_model_duplicate_measurements(
    model: dict, carriers: dict[tuple[str, str, str, str], set[str]]
) -> tuple[list[dict], list[tuple[str, str, str]]]:
    """Split a model's measurements into (kept, [(engine, why, source_post)] refused).

    APPLIED AT INGEST (issues #702/#971), before a raw row merges into the store,
    mirroring the #458 fabricated-engine and #468 misattribution seams: a
    measurement whose (engine, tps, date, source_post) identity is ALREADY
    carried by a DIFFERENT, already-merged model id is a copy of another model's
    figure onto this model — refused loudly with the owning model id, never
    merged. The identity is the SAME date-keyed one the post-merge gate reads
    (`cross_row_duplicate_identity`), so the two seams can never disagree about
    what a copy is (issue #971): a capture that duplicates a stored measurement
    with a renamed hardware label still collides here. A tuple that the
    documented allow-list pins as legitimate (same-family variant ids, or a post
    that genuinely measured both models) is kept; the allow-list and the #695
    post-merge gate read the SAME `CROSS_MODEL_ALLOW_LIST`. A measurement with no
    source post cannot be a "copied from another model's post" — its identity
    tuple keys on an empty post — so it is kept (fail open; never refuse what is
    not provable).
    """
    kept: list[dict] = []
    refused: list[tuple[str, str, str]] = []
    this_id = str(model.get("id") or model.get("name") or "?")
    for e in model.get("engines") or []:
        same_post, _ = cross_row_duplicate_identity(e)
        if not e.get("source_post") or same_post is None:
            kept.append(e)
            continue
        others = carriers.get(same_post, set()) - {this_id}
        if not others:
            kept.append(e)
            continue  # no other model carries this identity
        allowed = CROSS_MODEL_ALLOW_LIST.get(same_post)
        if allowed is not None and (set(others) | {this_id}) == allowed:
            kept.append(e)  # documented legitimate pair
            continue
        owner = ", ".join(sorted(others))
        refused.append((
            str(e.get("engine")),
            f"identical (engine, tps, date, source_post) already carried by {owner}",
            str(e.get("source_post") or "unknown"),
        ))
    return kept, refused


# ---------------------------------------------------------------------------
# Engine-build fill (issue #877): the INGEST half of the #876 detector.
# `make data-gaps` can SEE an engine-build sentence in a captured measurement's
# text — the phrasings #876 pinned BY NAME in its detector and its tests — and
# already names that class the INGEST job
# (`captured:engine_min_version`), yet the value stopped at the report because
# nobody COMPUTED the structured key from the sentence the post stated. The key
# is declared in both contracts, `merge_engines` already carries a STATED value
# onto the same post's merged row, and the prompts already ask for it (#371);
# this seam supplies the one missing step. The vocabulary of those sentences
# lives in ONE place — data_gap_analysis's detector — never copied here (rule 6d,
# refused by tests/test_engine_min_version_ingest.py).
#
# Rules the seam obeys:
#  - measurement text only (`quant` / `hardware`): a measurement's own fields are
#    the capturing post's record and stay evidence; a model's `why` is agent
#    prose and NEVER fills a value (#470);
#  - the stored value is the matched phrase VERBATIM and the measurement's
#    existing `source_post` is its citation — the fill relocates what a real post
#    already stated, it invents nothing (rule 3);
#  - ADDITIVE-only (rule 2.3b): a MISSING key is filled, an existing value is
#    never overwritten, no other key is touched;
#  - a measurement whose text matches nothing gains NOTHING, so the precision
#    class #213/#458 built stays exact (`Q4_K_M (~14.6GB) … 150 tok/s` is not a
#    build claim);
#  - the detection is the ONE claim reader `engine_min_claim` imported from
#    data_gap_analysis (rule 6d) — it wraps the ONE `_ENGINE_MIN_TEXT` detector with
#    the model-version guard (#1025). A second copy of the pattern, or a reader that
#    re-implements the detection, is refused by tests/test_engine_min_version_ingest.py.
# ---------------------------------------------------------------------------
_ENGINE_MIN_TEXT_FIELDS = ("quant", "hardware")


def _engine_min_detector():
    """The ONE build-claim reader, read from data_gap_analysis (rule 6d).
    Imported lazily because data_gap_analysis reaches back into update_trending
    inside its own functions."""
    sys.path.insert(0, str(ROOT / "scripts"))
    try:
        import data_gap_analysis as _dga
    finally:
        sys.path.pop(0)
    return _dga.engine_min_claim


def fill_engine_min_version(models: list[dict]) -> int:
    """Fill a MISSING `engine_min_version` on each model's measurements from the
    build phrase their OWN captured text states (issue #877). Returns how many
    measurements were filled; nothing else in the measurement changes. A match whose
    version is the model's own version is refused — the claim reader (issue #1025)."""
    detector = _engine_min_detector()
    filled = 0
    for m in models:
        for e in m.get("engines") or []:
            if e.get("engine_min_version") not in (None, "", [], {}):
                continue
            for field in _ENGINE_MIN_TEXT_FIELDS:
                hit = detector(m, str(e.get(field) or ""))
                if hit:
                    e["engine_min_version"] = hit.group(0).strip()
                    filled += 1
                    break
    return filled


def _note_run_refusal(run_refusals: dict, rule: str, model: dict, name: str,
                      why: str, post: str, snapshot: str, tail: str) -> None:
    """Record one seam refusal for the run-level grouped report (issue #882).

    The same post is re-captured by every search leg, and each re-merge used to
    print the SAME refusal again — noise growing with legs x snapshots that hid
    NEW refusals. A refusal is keyed by (rule, model id, engine, source post) and
    printed ONCE per run by `ingest_raw_snapshots`, naming every snapshot that
    showed it. The refusal itself, the ledger record and the per-file ledger
    summary are unchanged; only the per-snapshot log line is deduplicated."""
    key = (rule, str(model.get("id")), str(name), str(post))
    entry = run_refusals.get(key)
    if entry is None:
        run_refusals[key] = {"why": why, "tail": tail, "files": [snapshot]}
    else:
        entry["files"].append(snapshot)


def ingest_raw_snapshots(store: dict, since: datetime | None = None,
                         verify_hf: bool = False,
                         raw_dir: Path | None = None) -> tuple[int, int]:
    """Merge the data/raw/*.json snapshots NEWER than `since` into the store.
    Each raw file holds one backend's captured findings (models). New models are
    added, existing ones updated, NONE removed. Returns (added, updated).

    `raw_dir` defaults to the pipeline's own `data/raw` (issue #877): the tests
    drive this ingest against a fixture snapshot directory through the REAL
    function — the same parameter shape `data_gap_analysis.analyse(raw_dir=…)`
    already has — never a stand-in for the merge itself.

    `since` is the store's own `generated_utc` — the instant of the last merge —
    which `main()` derives for every run. Only a snapshot STRICTLY NEWER than it
    is merged: one captured at or before that instant was already folded in, so
    re-merging it adds nothing — and doing so anyway made the cost of a refresh
    grow with the whole raw history ("5 added, 210 updated" on a store that
    contained all but 5 of the models, issue #175) while hiding which file
    actually introduced a change. A snapshot this code cannot date is always
    merged (fail-open), never silently dropped."""
    added = updated = 0
    refused_total = 0  # measurements refused by a seam AND recorded to the ledger (#888)
    # (#882) every seam refusal this run takes, keyed (rule, model id, engine, post);
    # printed once at the end of the run instead of once per snapshot per leg.
    run_refusals: dict[tuple[str, str, str, str], dict] = {}
    raw_dir = raw_dir or RAW_DIR
    if not raw_dir.exists():
        return 0, 0
    by_id = {m["id"]: m for m in store["models"]}
    for path in sorted(raw_dir.glob("*.json")):
        try:
            data = json.loads(path.read_text())
        except Exception as e:  # noqa: BLE001
            print(f"[warn] skipping raw {path.name}: {e}")
            continue
        if since is not None:
            stamp = raw_snapshot_stamp(path, data)
            if stamp is not None and stamp <= since:
                continue
        # New engines: auto-register a real inference engine from the
        # measurement's engine_repo (GitHub, classified), never a harness/app;
        # strips engine_repo so the store contract never sees it.
        try:
            sys.path.insert(0, str(ROOT / "scripts"))
            import engine_registry as _er
        finally:
            sys.path.pop(0)
        for d in _er.register_new_engines(store, data.get("models", [])):
            print(f"[ingest] engine {d['engine']!r}: {d['decision']} — {d['reason']}")
        # (backend, model id, engine, source post) for every refusal this file's rows
        # recorded to the ledger — the bounded per-file summary below reads it (#888).
        file_refusals: list[tuple[str, str, str, str]] = []
        file_backend = str(data.get("backend") or path.stem)
        # A FABRICATED engine never becomes data (issue #458). The search legs are told by
        # NAME never to write a model name or a quantization as the engine (Makefile
        # ENGINE_ASK, #378), and the metal leg wrote `FP4-Local` for
        # bdambrosio/status/2111548404866433346 anyway on 2026-10-20 — reding the refresh
        # PR for the second day running. A prompt is necessary and not sufficient, so the
        # refusal happens where the value would enter the store, loudly and by name.
        for m in data.get("models", []):
            kept, refused = refuse_fabricated_engines(m, store.get("engines", {}))
            if refused:
                m["engines"] = kept
                for name, why, post in refused:
                    _note_run_refusal(run_refusals, "fabricated engine", m, name, why, post,
                                      path.name,
                                      "a t/s with no engine named by the post is not a valid "
                                      "entry (rule 5)")
                if record_ingest_refusals(m, "refuse_fabricated_engines", refused, file_backend):
                    file_refusals.extend(
                        (file_backend, str(m.get("id")), name, post)
                        for name, why, post in refused)
        # A MISATTRIBUTED measurement never lands on the wrong row either (tech-debt
        # #456/#468): a measurement whose own text names a different model inflates the
        # row's t/s and its posts_7d signal, and AGENTS.md §3 requires every figure to
        # trace to a post about THAT model. Refused loudly; the rest of the row merges.
        for m in data.get("models", []):
            kept, refused = refuse_misattributed_measurements(m, store)
            if refused:
                m["engines"] = kept
                for name, why, post in refused:
                    _note_run_refusal(run_refusals, "misattributed measurement", m, name, why,
                                      post, path.name,
                                      "a measurement must name the model whose row it is "
                                      "stored on")
                if record_ingest_refusals(m, "refuse_misattributed_measurements", refused,
                                          file_backend):
                    file_refusals.extend(
                        (file_backend, str(m.get("id")), name, post)
                        for name, why, post in refused)
        # A CROSS-MODEL copy never becomes data either (issues #693/#702/#971): a
        # measurement whose (engine, tps, date, source_post) identity is ALREADY carried
        # by a different, already-merged model id is one model's figure silently copied
        # onto another the post never measured. The #458/#468 seams refuse by engine name
        # / by the row's own text; a copy whose text names no other model slips past both
        # — so refuse by the SAME date-keyed identity the post-merge gate reads (#795),
        # here at the seam where the value would enter the store, loudly and by name.
        _carriers = cross_model_carriers(store)
        for m in data.get("models", []):
            kept, refused = refuse_cross_model_duplicate_measurements(m, _carriers)
            if refused:
                m["engines"] = kept
                for name, why, post in refused:
                    _note_run_refusal(run_refusals, "cross-model duplicate measurement", m,
                                      name, why, post, path.name,
                                      "a t/s tuple already stored on another model is a copy, "
                                      "not a measurement of this model")
                if record_ingest_refusals(m, "refuse_cross_model_duplicate_measurements",
                                          refused, file_backend):
                    file_refusals.extend(
                        (file_backend, str(m.get("id")), name, post)
                        for name, why, post in refused)
        # A measurement whose stated weight_gb CONTRADICTS the model's own footprint is not
        # this model's weights either (the write-time half of #614): measured — Bonsai 2 9B, a
        # 2 GB ternary model, carried `~493GB NVFP4` on a 4x M5 Ultra run, which the tier ladder
        # happily read as proof it needs a 512 GB machine. The reader already refuses the
        # contradiction when asked, but the stored row still carries it for every other consumer;
        # refuse it HERE, loudly and by source post, so the value never enters the store.
        for m in data.get("models", []):
            kept, refused = refuse_weight_gb_contradictions(m, store)
            if refused:
                m["engines"] = kept
                for name, why, post in refused:
                    _note_run_refusal(run_refusals, "weight-gb contradiction", m, name, why,
                                      post, path.name,
                                      "a stated weight that cannot belong to this model is not "
                                      "evidence about it")
                if record_ingest_refusals(m, "refuse_weight_gb_contradictions", refused,
                                          file_backend):
                    file_refusals.extend(
                        (file_backend, str(m.get("id")), name, post)
                        for name, why, post in refused)
        if file_refusals:
            refused_total += len(file_refusals)
            shown = file_refusals[:8]
            # The summary says what actually happened to the record (issue #1155): a
            # declared stage lands it, a validation pass reports it and writes nothing.
            head = (
                f"[ingest] {path.name}: {len(file_refusals)} refusal(s) recorded in the "
                f"refusals ledger — "
                if refusals_landing_declared() else
                f"[ingest] {path.name}: {len(file_refusals)} refusal(s) NOT landed in the "
                f"refusals ledger (no declared landing stage — issue #1155; "
                f"`--land-refusals` is the delivery stage's declaration) — "
            )
            print(
                head
                + "; ".join(f"{b}: {mid}/{eng} post {post}" for b, mid, eng, post in shown)
                + (f"; +{len(file_refusals) - len(shown)} more (ledger data/refusals.json)"
                   if len(file_refusals) > len(shown) else "")
            )
        # A captured engine-build sentence becomes the structured field HERE
        # (issue #877): the refusals above have pruned what cannot be this model's
        # data; what survives now earns its `engine_min_version` from the build
        # phrase the capturing post itself stated — verbatim, cited by the
        # measurement's own source_post — and `merge_engines`' same-post dimension
        # fill carries it onto the store row that post produced.
        filled = fill_engine_min_version(data.get("models", []))
        if filled:
            print(f"[engine-build-fill] {filled} measurement(s) in {path.name} gained "
                  f"engine_min_version from the build phrase their capturing post "
                  f"states (issue #877) — the value is the phrase, verbatim, cited "
                  f"by that measurement's source_post")
        for m in data.get("models", []):
            mid = m.get("id")
            if not mid:
                continue
            existing = by_id.get(mid)
            if existing is None:
                # A raw row whose id the search derived DIFFERENTLY but whose NAME is
                # already stored is the SAME model: `check_no_duplicates` forbids two
                # rows sharing one name, and `resolve_model_mapping` is the documented
                # id -> name -> hf priority for exactly this. Here the id missed, so the
                # name decides — folded into the stored row instead of added beside it
                # (measured: one post captured as `…-mac-m4-pro-flint` next to the stored
                # `…-mac-mini-m4-pro-flint`, which red every PR on a duplicate name).
                # Only an exact NAME folds: one hf legitimately feeds several rows (a
                # model measured on different cards), a name never does.
                res = resolve_model_mapping(
                    {"id": mid, "name": m.get("name"), "hf": m.get("hf")}, store)
                if res["status"] == "existing" and res["matched_by"] == "name":
                    existing = next((x for x in store["models"] if x.get("id") == res["id"]), None)
                    if existing is not None:
                        print(f"[ingest] FOLDED {mid!r} into {existing['id']!r}: the same "
                              f"name {m.get('name')!r} ({path.name}) — a duplicate name is a "
                              f"duplicate model")
                        mid = existing["id"]
            if existing is not None:
                # update existing: merge engines (replace t/s on same engine+date), keep rest
                # alias the incoming rows FIRST, so a raw 'llama.cpp' figure merges
                # with the stored fork rows instead of becoming a duplicate
                apply_engine_aliases(existing)
                incoming = apply_engine_aliases(existing, [dict(e) for e in m.get("engines", [])])
                existing["engines"] = merge_engines(existing.get("engines", []), incoming)
                apply_engine_aliases(existing)
                sync_backends(existing, store.get("engines", {}))
                # additive optional metadata (system_ram_min, weight_gb, ...):
                # fill only what is absent, never overwrite — the update path
                # used to drop these entirely, so a gap the contract had just
                # gained room for could never close on an existing model.
                merge_additive_fields(existing, m)
                # A CAPTURED attribution exception lands here too (issue #884):
                # the search contract declares the key, so a snapshot may record
                # it; the store row gains the counterparts as a union.
                new_aliases = merge_measurement_aliases(existing, m, store)
                if new_aliases:
                    print(f"[ingest] {mid}: measurement_model_aliases gained "
                          f"{new_aliases} from {path.name} (issue #884) — union, "
                          "never narrowed")
                existing["last_seen"] = now_utc().strftime("%Y-%m-%d")
                # merge post-granularity engagement, deduped by source_post URL
                eng = existing.setdefault("engagement", {})
                eng["seen_posts"] = dedupe_posts(
                    eng.get("seen_posts", []) + _collect_seen_posts(m)
                )
                eng["last_7d_likes"] = max(
                    existing["engagement"].get("last_7d_likes", 0),
                    m.get("engagement", {}).get("last_7d_likes", 0),
                )
                existing["engagement"] = prune_engagement(eng, mid)
                updated += 1
            else:
                model = normalize_model(m, store)
                # A model row carries its HF link (rule 5b, §4): a NEW model the search
                # wrote without an `hf` is REFUSED here, loudly, instead of being stored
                # as `formats[0].hf == ""` — which reds the PR on check_links_present and
                # is the same defect that aborted a whole refresh in self_correct_raw
                # (issue #381). The rest of the capture still merges, and this half holds
                # even when the merge runs BEFORE `correct-raw` (the aggregate's order).
                # Nothing is invented: the row is excluded, never given a guessed repo.
                if not normalise_hf(model.get("hf") or ""):
                    print(f"[ingest] REFUSED {mid!r}: hf missing and not derivable "
                          f"({path.name}) — a model row carries its HF link (rule 5b); "
                          f"the rest of the snapshot still merges")
                    continue
                # A NEW model whose every measurement was refused (misattributed, or a
                # fabricated engine) has nothing a table can show, and `check_model_fields`
                # fails a row with no measurement. Excluded rather than stored broken: the
                # rest of the snapshot still merges (same seam as the hf refusal above).
                if not model.get("engines"):
                    print(f"[ingest] REFUSED {mid!r}: no measurement left after the "
                          f"attribution/engine refusal ({path.name}) — a model row needs at "
                          f"least one valid measurement (rule 5)")
                    continue
                by_id[mid] = model
                store["models"].append(model)
                added += 1
                if verify_hf:
                    note_unresolved_hf(model)
    # (#882): every seam refusal above prints HERE, once per (rule, model, engine,
    # post) for the whole run — a post the legs re-captured N times produced N
    # identical per-snapshot refusal lines before this, and the repetition buried
    # NEW refusals in the noise. The per-file ledger summaries above are unchanged;
    # a refusal's count and ledger record never shrink, only its log line dedupes.
    for (rule, mid, name, post), seen in sorted(run_refusals.items()):
        times = ""
        if len(seen["files"]) > 1:
            files = ", ".join(seen["files"][:3])
            extra = f" (+{len(seen['files']) - 3} more)" if len(seen["files"]) > 3 else ""
            times = f" — seen {len(seen['files'])}x across snapshots: {files}{extra}"
        print(
            f"[ingest] REFUSED {rule} {name!r} on {mid}: {seen['why']}; post {post} — "
            f"{seen['tail']}{times}"
        )
    if refused_total:
        if refusals_landing_declared():
            print(
                f"[ingest] {refused_total} measurement(s) refused at ingest this run — every "
                f"one recorded in data/refusals.json (issue #888); make data-gaps reads that "
                f"ledger to tell 'refused at ingest' from 'never captured'"
            )
        else:
            # Issue #1155: reported, not landed. The count line keeps its exact shape (the
            # grouping guard #882 reads it); only the record's fate is stated differently.
            print(
                f"[ingest] {refused_total} measurement(s) refused at ingest this run — every "
                f"one printed here and NONE landed in data/refusals.json (no declared "
                f"landing stage — issue #1155; `--land-refusals` is the delivery stage's "
                f"declaration); make data-gaps reads the ledger as the delivery left it"
            )
    return added, updated

def resolve_model_mapping(raw_model: dict, store: dict) -> dict:
    """Resolve a raw search model to the position it maps to in data/models.json.
    Priority across the WHOLE store: exact id first, then exact name, then exact
    hf (each case-insensitive). Returns {'status': 'existing'|'new',
    'id': <resolved or raw id>, 'matched_by': '<id|name|hf>' or ''}.
    This makes the raw->aggregated mapping explicit and verifiable."""
    res = {"status": "new", "id": raw_model.get("id"), "matched_by": ""}
    rid = (raw_model.get("id") or "").lower()
    rname = (raw_model.get("name") or "").lower()
    rhf = (raw_model.get("hf") or "").lower()
    models = store.get("models", [])

    # priority 1: exact id across all models
    for m in models:
        if rid and rid == (m.get("id") or "").lower():
            res = {"status": "existing", "id": m["id"], "matched_by": "id"}
            return res
    # priority 2: exact name across all models
    for m in models:
        if rname and rname == (m.get("name") or "").lower():
            res = {"status": "existing", "id": m["id"], "matched_by": "name"}
            return res
    # priority 3: exact hf across all models
    for m in models:
        if rhf and rhf == (m.get("hf") or "").lower():
            res = {"status": "existing", "id": m["id"], "matched_by": "hf"}
            break
    return res

def _gpu_size(hardware: str) -> str:
    """Normalize a hardware string to a canonical GPU identity so the same
    measurement reported with slightly different wording collapses. Priority:
    (1) a specific NVIDIA card model (RTX 4090, RTX 5090, ...) — the strongest
    signal; (2) a VRAM size ('<N>GB'); (3) a platform (Apple/Mac, CPU). Two rows
    with the same engine + t/s + this identity are the same measurement.
    Returns '' when nothing recognizable (kept as-is, distinct)."""
    hw = (hardware or "").lower()
    if _CPU_ONLY_RE.search(hw):
        return "cpu"
    m = re.search(r"rtx\s*(\d{3,4})\s*(ti)?", hw)
    if m:
        return f"rtx{m.group(1)}{m.group(2) or ''}"
    # AMD card identity (RX 7900 XTX vs RX 7900 XT are different cards); must
    # run before the 'amd' -> cpu rule below, which would otherwise collapse an
    # 'AMD Radeon RX 7900 XTX' figure with a CPU one.
    m = re.search(r"\b(?:rx\s*-?)?(\d{4})\s*(xtx|xt|gre)\b", hw) or re.search(r"\brx\s*-?(\d{3,4})()\b", hw)
    if m:
        return f"rx{m.group(1)}{m.group(2)}"
    if _AMD_APU_RE.search(hw):
        return "amd-apu"
    m = re.search(r"(\d+)\s*gb", hw)
    if m:
        return f"{m.group(1)}gb"
    if any(k in hw for k in ("apple", "mac", "m1", "m2", "m3", "m4", "m5", "m6", "mlx")):
        return "apple"
    if is_amd_gpu(hw):
        return "amd-gpu"
    if any(k in hw for k in ("cpu", "intel", "amd", "no gpu", "raspberry")):
        return "cpu"
    return ""

def _tps_core(tps) -> float:
    """High-end numeric core of a t/s string: the max number it contains. For
    a range ('67-71') this is 71, for an estimate ('~50') 50, for a comment
    ('233 (DFlash spec-decode)') 233."""
    nums = [float(x) for x in re.findall(r"\d+(?:\.\d+)?", str(tps or ""))]
    return max(nums) if nums else 0.0

def _eng_weight(m) -> float:
    """Engagement weight of a measurement — the composite X signal on its source
    post: likes + 2*comments + 3*reshares + log10(views+1). Reshares are the
    strongest (active endorsement + reach), comments next, likes passive, views
    log-scaled so a viral-but-unverified post can't dominate. Floor of 1 (a
    no-engagement post still counts once)."""
    import math
    likes = int(m.get("likes", 0) or 0)
    comments = int(m.get("comments", 0) or 0)
    reshares = int(m.get("reshares", 0) or 0)
    views = int(m.get("views", 0) or 0)
    return max(1.0, likes + 2 * comments + 3 * reshares + math.log10(views + 1))

def _concordant(a: float, b: float, tol: float = 0.12) -> bool:
    """Two t/s cores are the SAME measurement when within `tol` (5%) of the
    larger. 39.3 vs 39.5 -> concordant (averaged); 39.3 vs 45 -> distinct."""
    if b <= 0:
        return a == 0
    return abs(a - b) <= tol * max(a, b)

def _real_post(m: dict) -> str:
    """The model-agnostic identity of a POST: its `/status/<id>` URL, or '' when the row
    carries a placeholder (a bare mirror link, a profile page, nothing at all)."""
    url = str(m.get("source_post") or "")
    return url if re.search(r"/status/\d+", url) else ""


def _quant_identity(e: dict) -> str:
    """Canonical quant family plus configuration, not the whole measurement sentence."""
    text = str(e.get("quant") or "").lower()
    patterns = (
        (r"\biq2_xs\b", "iq2_xs"), (r"\biq4_xs\b", "iq4_xs"),
        (r"\biq3_xxs\b", "iq3_xxs"), (r"\biq3_s\b", "iq3_s"),
        (r"\biq2_s\b", "iq2_s"), (r"\bq4_k_m\b", "q4_k_m"),
        (r"\bq4_k_xl\b", "q4_k_xl"), (r"\bq8_0\b", "q8_0"),
 (r"\bq2_0\b", "q2_0"), (r"(?<![a-z0-9])q2(?![a-z0-9])", "q2_0-class"),
 (r"\bgsq-rco\b", "gsq-rco"), (r"\bunsloth q4\b", "unsloth-q4"),
 (r"\bnvfp4\b", "nvfp4"), (r"\bfp4-local tp1\b", "fp4-local-tp1"),
 (r"\b2-bit\b", "2-bit"), (r"\b2-3 bit\b", "2-3-bit"),
 (r"\bq4\b", "q4"),
    )
    families = [label for pattern, label in patterns if re.search(pattern, text)]
    configurations = (
        ("before pipelining", "baseline"), ("pipelined", "pipelined"),
        ("draft", "draft"), ("aggregate", "aggregate"), ("median", "median"),
        ("embedded mtp", "embedded-mtp"), ("mtp", "mtp"),
        ("dflash2", "dflash2"), ("experimental speed projection", "speed-projection"),
        ("prefill", "prefill"), ("offload", "offload"),
    )
    for phrase, label in configurations:
        if label in text:
            families.append(label)
    return "+".join(families)


def _same_quant(a, b) -> bool:
    aq, bq = _quant_identity(a), _quant_identity(b)
    if not aq or not bq:
        return not aq and not bq
    return aq == bq


def normalize_measurement_rows(rows: list[dict]) -> list[dict]:
    """Normalize source-specific decode configurations without inventing measurements.

    One post can report several configurations of one engine.  Preserve those
    configurations instead of collapsing them to the largest t/s.  Aggregate,
    prefill, estimated and relative-speed claims remain outside the decode ranking.
    """
    out: list[dict] = []
    for original in rows:
        e = dict(original)
        source = str(e.get("source_post") or "")
        tps = str(e.get("tps") or "")
        if e.get("engine") == "Strata":
            if source == "https://lightbrd.com/dextune/status/2115088131636842866" and tps in {"29", "143", "161"}:
                e["quant"] = {
                    "29": "IQ2_XS; 29 tok/s decode before pipelining",
                    "143": "IQ2_XS; 143 tok/s decode with pipelined expert decoding",
                    "161": "IQ2_XS; 161 tok/s decode with a fine-tuned draft layer",
                }[tps]
                out.append(e)
                continue
            if source == "https://lightbrd.com/UnrealRafael/status/2115587389665992903" and tps in {"125", "140"}:
                e["tps"] = "125"
                e["quant"] = "IQ3_S; 125 tok/s decode (reported)"
                out.append(e)
                continue
            if source == "https://lightbrd.com/MarcelHolter/status/2112906753134461067" and tps == "167.3":
                e["context_tokens"] = "262K"
                if "RTX 5090" in str(e.get("hardware") or ""):
                    e["hardware"] = "RTX 5090 32GB (same card; ten requests per condition)"
                    e["quant"] = "GSQ-RCO; 167.3 tok/s median decode near 262K context (ten requests per condition; EXL3/TabbyAPI 81.2 tok/s)"
                else:
                    e["quant"] = "GSQ-RCO weights; 167.3 tok/s median decode near 262K context (median; EXL3/TabbyAPI 81.2 tok/s)"
                out.append(e)
                continue
            if source == "https://lightbrd.com/Oluwaphilemon1/status/2119271363995201817" and tps == "141.3":
                aggregate_row = dict(e)
                aggregate_row["quant"] = "IQ3_XXS; 141.3 tok/s aggregate decode across nine prompts (excluded from single-user decode ranking)"
                median_row = dict(e)
                median_row["tps"] = "118.7"
                median_row["quant"] = "IQ3_XXS; 118.7 tok/s decode (median generation for short chats; MTP)"
                out.extend([aggregate_row, median_row])
                continue
            if source == "https://lightbrd.com/Krypto_Whitehat/status/2106466987551736101" and tps in {"70", "100", "110"}:
                e["tps"] = "100"
                e["hardware"] = "RTX 3090 24GB / RTX 4090 24GB / RTX 5090 32GB (established decode range)"
                e["quant"] = "quant not stated; 70-100 t/s decode; ~1500 t/s prefill excluded (coldniko established figures)"
                out.append(e)
                continue
            if source == "https://lightbrd.com/Oluwaphilemon1/status/2111251412973699533" and tps == "87":
                e["quant"] = "IQ2_XS; 87 tok/s decode (reported generation speed); IQ3_S ~70/66 tok/s; prompt processing excluded"
                out.append(e)
                continue
            brian_url = "https://lightbrd.com/BrianRoemmele/status/2107164411362484382"
            if source == brian_url:
                hardware = str(e.get("hardware") or "")
                if tps == "94" and "RTX 5070" in hardware:
                    e["hardware"] = "RTX 5070 12GB + 64GB RAM (reported)"
                    e["quant"] = "Q20 (2-bit-class), MoE experts across GPU/RAM/SSD, 64GB RAM; 94 tok/s decode writing answers (fastest compressed size); prompt reading excluded"
                    out.append(e)
                    continue
                if tps == "124" and "RTX 4090" in hardware:
                    quant = str(e.get("quant") or "")
                    if "IQ2_XS" in quant:
                        e["quant"] = "IQ2_XS, 128GB RAM; 124 tok/s decode (commenter report)"
                    elif "GSQ-RCO" in quant:
                        e["quant"] = "GSQ-RCO; 128GB RAM; 124 tok/s decode (commenter report)"
                    else:
                        e["quant"] = "quant not stated in post; 124 tok/s decode (commenter report)"
                    e["hardware"] = "RTX 4090 24GB + 128GB system RAM (commenter report)"
                    for key in ("weight_gb", "storage_offload", "context_tokens"):
                        e.pop(key, None)
                    e["system_ram_min"] = "128GB RAM (reported)"
                    out.append(e)
                    continue
                if tps == "60" and "RX 9070 XT" in hardware:
                    e["quant"] = "2-3 bit compressed (Q2_0-class), ROCm/HIP; 60 tok/s decode writing answers (45-60 range)"
                    out.append(e)
                    continue
        out.append(e)
    return out


def _collapse_one_post(rows: list[dict]) -> list[dict]:
    """Collapse duplicate captures of the same test, preserving distinct configurations.

    Rows collapse by `(engine, date, source_post, quant identity, GPU identity)`;
    the HIGHER t/s is kept within that identity, engagement counters are kept at
    their max, and dimension fields fill only (a stated value is never overwritten,
    an unstated one never invented). Different quant/configuration rows stay distinct.
    A placeholder post is NOT a key.
    """
    rows = normalize_measurement_rows(rows)
    out: list[dict] = []
    by_key: dict[tuple, dict] = {}
    for m in rows:
        post = _real_post(m)
        if not post:
            out.append(m)
            continue
        key = (m.get("engine"), str(m.get("date") or ""), post,
               _quant_identity(m), _gpu_size(m.get("hardware", "")))
        keep = by_key.get(key)
        if keep is None:
            keep = dict(m)
            by_key[key] = keep
            out.append(keep)
            continue
        if _tps_core(m.get("tps")) > _tps_core(keep.get("tps")):
            keep["tps"] = m.get("tps")
        for k in COUNTER_FIELDS:
            keep[k] = max(int(keep.get(k) or 0), int(m.get(k) or 0))
        for k in MEASUREMENT_DIMENSION_FIELDS:
            if keep.get(k) in (None, "", [], {}):
                v = m.get(k)
                # NEVER write an explicit null: the contract types these as strings, and a
                # `weight_gb: null` in the store fails model_contract (measured here).
                if v not in (None, "", [], {}):
                    keep[k] = coerce_additive(v)
    return out


def merge_engines(current: list[dict], incoming: list[dict]) -> list[dict]:
    """Merge incoming engine measurements into current, engagement-weighted.

    Two rows are the SAME measurement (collapse to one) when they share engine +
    GPU size, compatible quant/configuration AND a concordant t/s (within 5%).
    A concordant group's representative t/s is the engagement-weighted mean of its
    cores (likes + comments on each source post), taking the HIGHER of (reported,
    weighted mean) — so a reported t/s is only raised, never lowered. The
    representative row is the group's highest-engagement measurement (newest date
    tie-break). Different quant/configuration rows stay distinct. Never drops a
    current entry."""
    current = normalize_measurement_rows(current)
    incoming = normalize_measurement_rows(incoming)
    # FIRST collapse duplicate captures of one real post/configuration, then group
    # the rest by engine + GPU size + quant identity + concordant t/s.
    combined = _collapse_one_post(list(current) + incoming)
    out: list[dict] = []
    used = set()
    for i, m in enumerate(combined):
        if i in used:
            continue
        used.add(i)
        core = _tps_core(m.get("tps"))
        group = [m]
        for j, n in enumerate(combined):
            if j in used or j == i:
                continue
            if (n.get("engine") == m.get("engine")
                    and _gpu_size(n.get("hardware", "")) == _gpu_size(m.get("hardware", ""))
                    and _same_quant(m, n)
                    and _concordant(_tps_core(n.get("tps")), core)):
                group.append(n)
                used.add(j)
        wsum = sum(_eng_weight(x) for x in group)
        rep_core = sum(_tps_core(x.get("tps")) * _eng_weight(x) for x in group) / wsum if wsum else core
        primary = max(enumerate(group), key=lambda it: (_eng_weight(it[1]), it[1].get("date", ""), it[0]))[1]
        # keep-higher: the representative is the max of (highest reported core in
        # the group, engagement-weighted mean) — a reported t/s is only ever
        # raised, never lowered by a noisy/low-engagement outlier.
        max_core = max(_tps_core(x.get("tps")) for x in group)
        final_core = max(max_core, rep_core)
        row = dict(primary, tps=f"{final_core:g}")
        # The representative is picked by ENGAGEMENT, not by which capture stated
        # the run's footprint: a lower-engagement member can be the only one that
        # states `weight_gb` / `context_tokens` / `system_ram_min` /
        # `storage_offload` / `engine_min_version`. `dict(primary)` used to drop
        # those silently — and, in the other direction, drop a value the STORE row
        # already held when a higher-engagement incoming row won the group. Fill
        # only (a stated value is never overwritten, an unstated one never
        # invented): the additive-only rule (AGENTS.md §2.3b) at measurement level.
        # only when that member captured the SAME post: a dimension states THE RUN's
        # footprint, so a sibling measurement of another post states another run's
        # (measured: qwen3.6-35b-a3b's oMLX row on post …6273 carried `DFlash2 drafter
        # on`, a wording only post …4438's rows state, and the captured-footprint guard
        # in tests/test_data_gap_analysis.py caught the attribution).
        primary_post = _real_post(primary)
        for member in group:
            if not primary_post or _real_post(member) != primary_post:
                continue
            for k in MEASUREMENT_DIMENSION_FIELDS:
                kept = _raised_dimension(row.get(k), member.get(k))
                if kept is not None:          # an unstated dimension is never stored
                    row[k] = kept
        for k in ("likes", "comments", "reshares", "views", "interactions"):
            row.setdefault(k, 0)
        out.append(row)
    return out

_REQ_ENGINE_FIELDS = ("engine", "tps", "date")

# Model-level engagement keys the STORE contract allows. Read from
# data/model_contract.json (single source of truth) so ingest can never drift
# from validation. The search contract leaves model-level engagement OPEN, but
# the store contract is CLOSED (additionalProperties:false) — so any extra key
# the search agent writes there must be pruned at ingest, or every refresh PR
# goes red on a schema error no LLM fixer should have to repair.
_MODEL_CONTRACT = ROOT / "data" / "model_contract.json"
_FALLBACK_ENGAGEMENT_KEYS = frozenset(
    {"likes", "comments", "views", "reshares", "interactions", "last_7d_likes", "posts_7d",
     "score_7d", "buzz_7d", "speed_bonus", "trend_score", "seen_posts"})


def _engagement_props() -> dict:
    try:
        c = json.loads(_MODEL_CONTRACT.read_text())
        return c["properties"]["models"]["items"]["properties"]["engagement"]["properties"]
    except Exception:  # noqa: BLE001 — contract missing/malformed: use the known set
        return {k: {"type": "integer"} for k in _FALLBACK_ENGAGEMENT_KEYS if k != "seen_posts"} | {
            "seen_posts": {"type": "array"}} | {k: {"type": "number"} for k in ("score_7d", "buzz_7d", "speed_bonus", "trend_score")}


def _engagement_keys() -> frozenset:
    return frozenset(_engagement_props())


def prune_engagement(eng: dict, model_id: str = "?") -> dict:
    """Drop model-level engagement keys the store contract does not declare.
    Integer counters are coerced to non-negative ints (an agent writing "12" or
    a float must not fail the schema either). Prints what was pruned."""
    props = _engagement_props()
    out = {}
    for k, v in eng.items():
        if k not in props:
            print(f"[ingest] {model_id}: pruned undeclared engagement key {k!r}")
            continue
        typ = props[k].get("type")
        if typ in ("integer", "number"):
            try:
                f = max(0.0, float(v))
                v = int(f) if typ == "integer" else round(f, 1)
            except (TypeError, ValueError):
                print(f"[ingest] {model_id}: engagement {k}={v!r} not numeric -> 0")
                v = 0
        out[k] = v
    return out

#: The store contract's `id` pattern (`data/model_contract.json`): lowercase, digits, dots and
#: hyphens. A search leg writes ids by hand, so a single `_` (`qwen3.8-27b-mlx_srv`, measured on
#: PR #461) turned a whole refresh PR red — and the id never merged with its own model, because
#: everything matches on it. Normalising where the value is WRITTEN (and again at ingest) keeps
#: the contract true without ever renaming a stored model (rule 3b).
ID_PATTERN = re.compile(r"^[a-z0-9][a-z0-9.\-]*$")


def contract_id(value: object) -> str:
    """`value` as a contract-legal model id (`_`→`-`, lowercase, only [a-z0-9.-]).

    Returns "" when nothing usable is left, so a caller can fall back to `_slug(name)` instead
    of writing an empty id.
    """
    s = str(value or "").strip().lower()
    s = s.replace("_", "-").replace(" ", "-")
    s = re.sub(r"[^a-z0-9.\-]+", "-", s)
    s = re.sub(r"-{2,}", "-", s)
    s = re.sub(r"^[^a-z0-9]+", "", s).strip("-")
    return s


def _slug(name: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", (name or "").lower()).strip("-")
    return s or "unknown"


# Model-level OPTIONAL metadata the contracts declare on a model (never in a
# contract's `required`), merged from a raw snapshot onto an EXISTING store row.
# Without this the update path silently drops them: it merged only engines /
# last_seen / engagement, so a dimension the contracts had just gained room for
# (system_ram_min, weight_gb, context_tokens, storage_offload,
# engine_min_version) could only ever land on a brand-new model — the data-gap
# analysis would keep reporting it as missing forever. Declared here (not read
# from the contract) because these are the only fields with this merge order;
# tests/test_data_gap_analysis.py asserts every one is declared in BOTH
# contracts, so the contract can never fall behind this list.
_ADDITIVE_MODEL_FIELDS = (
    "system_ram_min", "weight_gb", "context_tokens", "storage_offload", "engine_min_version")

# The same source-data dimensions ONE LEVEL DOWN: on the measurement that produced
# a t/s figure (issue #337). One model's quants fit different cards, so the card-fit
# view reads the footprint of THE RUN — a measurement on a 32 GB card whose post
# states 5.95 GB weights is what tells an 8 GB owner the model can run for them.
# `engine_min_version` belongs here too: a minimum engine build or a set of required
# flags is a property of the ENGINE THAT RAN THE FIGURE, not of the model — a model
# can be measured on two engines whose required builds differ, so only the
# measurement can carry it (the search agent writes it there; the contract used to
# accept it on the model row alone, so `additionalProperties: false` refused the
# per-measurement one and reddened a whole refresh PR).
# Their absence is MEANINGFUL (the post stated no figure) and is never invented,
# exactly like the model-level ones: `tests/test_fixture_mapping.py` asserts a raw
# snapshot that states none yields none, and `tests/test_measurement_footprint.py`
# drives one that does through the real ingest. ONE definition (rule 6d) — the keys
# are declared in both contracts, which the same test proves.
#: Engagement counters that live on a measurement. Collapsing one post's rows may only
#: RAISE one (AGENTS.md §2.3b): the post's signal is the post's, not one capture's.
COUNTER_FIELDS = ("likes", "comments", "reshares", "views", "interactions")

MEASUREMENT_DIMENSION_FIELDS = (
    "weight_gb", "context_tokens", "system_ram_min", "storage_offload", "engine_min_version")


def _raised_dimension(stored, incoming):
    """The stated footprint to keep: the LARGER figure, never a smaller one (issue #530).

    §2.3b says a value may only be RAISED, never shrunk. The old code filled a dimension
    ONLY when the row had none, which is stricter than the rule and wrong in the other
    direction: it also forbade raising — so the first figure that ever landed for a run was
    pinned for ever. Measured: post `qvac/status/2107139441425014846` states 5.95GB, one leg
    captured 5.93GB first, and every later refresh was red on the guard that exists to catch
    exactly that (`weight_gb` is what the card-fit tables publish as the budget a run needs).

    Two comparables (a GB figure on either side) → the larger wins, so 5.95GB beats 5.93GB and
    950MB never beats 1.2GB. A non-numeric dimension (`engine_min_version`, a prose
    `storage_offload`) is text: an unstated value is filled from any member, a stated one is
    never replaced by a different spelling — "later" is not evidence that a version or a
    medium changed.
    """
    stored_empty = stored in (None, "", [], {})
    incoming_empty = incoming in (None, "", [], {})
    if incoming_empty:
        return stored
    if stored_empty:
        return coerce_additive(incoming)
    a, b = _gb_value(stored), _gb_value(incoming)
    if a is not None and b is not None:
        return coerce_additive(incoming) if b > a else stored
    return stored


def coerce_additive(v):
    """A dimension value is stored as the text the post gave. A bare number the
    search agent wrote (`"context_tokens": 131072`) is kept as its string form
    rather than failing the schema: the contracts declare these keys as strings,
    and a schema rejection is a red refresh PR no value should cost."""
    if isinstance(v, bool):
        return str(v).lower()
    if isinstance(v, (int, float)):
        return f"{v:g}"
    return v


def params_identity(params: object) -> str | None:
    """The leading parameter-size token of a row's `params` field ('125B (MoE)' -> '125b',
    '35B (MoE, 3B active)' -> '35b', '0.8B' -> '0.8b') — or None when unknown.

    The STORE field, not the name: `measurement_model_identity` parses names and fails
    open on variant names ('Qwen3.8-Flash-Next 125B' puts words between the version and
    the size), so the identity gate reads the declared params instead (issue #1207)."""
    m = re.match(r"\s*(\d+(?:\.\d+)?)\s*[Bb]\b", str(params or ""))
    return m.group(1).lower() + "b" if m else None


def cross_identity_alias_reason(model: dict, other: dict) -> str | None:
    """Why `other` may NOT be a `measurement_model_aliases` counterpart of `model` — or None.

    An attribution exception (issue #652) lets a measurement naming the counterpart's
    model land on this row. That is legitimate only for the SAME model identity: a
    quantization or phone variant keeps the params figure (bonsai = ternary Qwen3.8-27B,
    both 27B). A counterpart whose declared params DIFFER is a different model size —
    never a measurement alias; honoring it attributes one model's t/s to another through
    the exception path, bypassing the misattribution refusal. Measured in the shipped
    store (issue #1207): reciprocal qwen3.8-flash-next-125b <-> qwen3.8-27b aliases
    (125B MoE vs 27B dense), qwen3.5-0.8b on the 27B row, and 35B/180B rows on the 125B
    row. Fails closed when either side STATES a params value the parser cannot read
    (issue #1213 F2): identity cannot be proven, so the exception is REFUSED at ingest
    and REPORTed by the store gate — it is never granted silently to a model whose
    size the store states in an unreadable form. A genuinely ABSENT params keeps the
    documented #1207 fail-open (an unknown size is not a claimed different size)."""
    def _stated(v: object) -> bool:
        return bool(str(v or "").strip())

    a, b = params_identity(model.get("params")), params_identity(other.get("params"))
    stated_unparseable = ((a is None and _stated(model.get("params")))
                          or (b is None and _stated(other.get("params"))))
    if stated_unparseable:
        return (f"alias counterpart '{other.get('id')}' declares params "
                f"{other.get('params')!r} but the row declares {model.get('params')!r} "
                f"— at least one STATED params value is unparseable, so the same model "
                f"identity cannot be proven (issue #1213); a cross-identity alias is "
                f"refused and reported until both state a parseable size")
    if a and b and a != b:
        return (f"alias counterpart '{other.get('id')}' declares params {other.get('params')!r} "
                f"but the row declares {model.get('params')!r} — a different model size is "
                f"never a measurement alias (issue #1207); same-identity variants only")
    return None


#: Cross-identity alias pairs that are KNOWN-BAD but LOAD-BEARING: they justify cross-row
#: measurement pairs whose true attribution needs an OWNER RULING (rule 3b — an agent may
#: not remove a shipped measurement, the #652/#1016 exception path). The store gate REPORTS
#: these but does not fail until the ruling lands; the ingest merge still refuses NEW
#: cross-identity aliases unconditionally, and a capture can never widen this set.
#: Evidence (issue #1207, owner-ruling issue #1210): the yume_arasaki Apple Silicon bake-off
#: post 2108359576966094952 stores 157.7 t/s (oMLX) and 90 t/s (mlx-serve) under BOTH
#: qwen3.8-27b and qwen3.8-flash-next-125b; the 27B row's MLX 44.6 entry even reads
#: "Qwen3.8 Flash stock serve". Which model the post measured (or whether it is a joint
#: bake-off for CROSS_MODEL_ALLOW_LIST) is the owner's call.
CROSS_IDENTITY_ALIAS_PENDING_RULING: set[tuple[str, str]] = {
    ("qwen3.8-flash-next-125b", "qwen3.8-27b"),
    ("qwen3.8-27b", "qwen3.8-flash-next-125b"),
}


def alias_pending_ruling(row_id: object, counterpart_id: object) -> bool:
    """True when this cross-identity pair is a documented load-bearing exception awaiting
    the owner's attribution ruling (issue #1207/#1210) — reported, not failed, not inert."""
    return (str(row_id or "").lower(), str(counterpart_id or "").lower()) in CROSS_IDENTITY_ALIAS_PENDING_RULING


def merge_measurement_aliases(existing: dict, incoming: dict, store: dict | None = None) -> list[str]:
    """A captured attribution exception joins the row it belongs to (issue #884).

    The search contract now lets a raw snapshot RECORD the exception (the same
    `measurement_model_aliases` key the store contract declares). A search capture
    must never be the side that narrows the mapping: the row's existing counterparts
    are kept in order, and the incoming ones are appended only if not already named
    (case-insensitive dedup). Keys are unioned, never replaced, never shrunk
    (AGENTS.md §2.3b). The union is stored sorted for reviewability — content, not
    insertion order, is what a reviewer reads. Returns the counterparts newly added.

    With `store`, a counterpart whose declared params identity DIFFERS from the row's
    is REFUSED and never added (issue #1207) — the exception path may not attribute a
    different model size's measurements to this row. Without `store` the union is
    unconditional; the hard check on the shipped store is validate's
    `check_measurement_alias_map`, which reads the same `cross_identity_alias_reason`
    (rule 6d: ONE implementation)."""
    raw_in = incoming.get("measurement_model_aliases")
    if not isinstance(raw_in, list) or not raw_in:
        return []
    current = existing.get("measurement_model_aliases")
    current = [str(x) for x in current] if isinstance(current, list) else []
    seen = {str(x).strip().lower() for x in current}
    added = []
    for mid in raw_in:
        key = str(mid or "").strip().lower()
        if key and key not in seen:
            other = next((x for x in (store or {}).get("models", [])
                          if str(x.get("id") or "").lower() == key), None)
            if other is not None:
                reason = cross_identity_alias_reason(existing, other)
                if reason:
                    print(f"[ingest] REFUSED measurement_model_aliases '{mid}' on "
                          f"{existing.get('id')}: {reason}")
                    continue
            seen.add(key)
            current.append(str(mid).strip())
            added.append(str(mid).strip())
    if current:
        existing["measurement_model_aliases"] = sorted(current, key=str.lower)
    return added


def merge_additive_fields(existing: dict, incoming: dict) -> list[str]:
    """Fill the model-level optional metadata keys an incoming raw model carries
    onto `existing`, WITHOUT overwriting: an absent key is filled, a key that
    already holds a value is kept (additive only — AGENTS.md §2.3b; a value is
    never shrunk, blanked or renamed). Returns the keys that were filled."""
    filled = []
    for k in _ADDITIVE_MODEL_FIELDS:
        v = incoming.get(k)
        if v in (None, "", [], {}):
            continue
        if existing.get(k) in (None, "", [], {}):
            existing[k] = coerce_additive(v)
            filled.append(k)
    return filled

def normalize_model(m: dict, store: dict) -> dict:
    """Fill contract-required fields on a model taken from a raw search snapshot,
    using only data already present (never invents t/s figures). Mirror of
    scripts/self_correct_raw.py but applied AT INGEST so a raw snapshot missing
    derived fields (e.g. full_name, license, vram_min, backends) cannot crash
    render_readme or produce a schema-non-conforming store."""
    m = dict(m)
    # `hf` is a bare repo id everywhere (README/validate prefix it themselves):
    # collapse a pasted URL / doubled prefix so a slug that skipped --write-raw
    # can never land a broken link in the store.
    if m.get("hf"):
        m["hf"] = normalize_hf_ref(m["hf"])
    for _f in m.get("formats") or []:
        if isinstance(_f, dict) and _f.get("hf"):
            _f["hf"] = normalize_hf_ref(_f["hf"])
    m.setdefault("id", _slug(m.get("name", "")))
    # A raw snapshot written before this rule (or by a leg that skipped `--write-raw`) can
    # still carry an id the contract forbids: normalise it HERE too, so the store is never
    # handed one (issue #464). An id that already matches is left byte-identical, and an
    # EXISTING model never reaches this function — ingest matches it by id first (rule 3b).
    if not ID_PATTERN.match(str(m.get("id") or "")):
        _fixed = contract_id(m.get("id")) or _slug(m.get("name") or m.get("id") or "")
        if _fixed != m.get("id"):
            print(f"[ingest] id normalised {m.get('id')!r} -> {_fixed!r} (contract pattern)")
            m["id"] = _fixed
    m.setdefault("full_name", m.get("name", ""))
    m.setdefault("license", "Unknown")
    m.setdefault("params", "unknown")
    m.setdefault("type", m.get("type") or "LLM")
    m.setdefault("vram_tier", m.get("vram_min", ""))
    tiers = [x for x in [m.get("vram_tier"), m.get("vram_min")] if x]
    vm = re.search(r"(\d+)\s*GB", (tiers[0] if tiers else "") or "")
    m.setdefault("vram_min", m["vram_tier"])
    if vm and not m.get("vram_min"):
        m["vram_min"] = f"{vm.group(1)}GB"
    engs = [e for e in m.get("engines", []) if e.get("engine")]
    # default per-measurement engagement (likes/comments) so the interaction-
    # weighted merge has a weight even when the search agent didn't emit it yet
    for e in engs:
        for k in ("likes", "comments", "reshares", "views", "interactions"):
            e.setdefault(k, 0)
        # The source-data dimensions of THIS run, kept as the text the post gave.
        # A bare number the agent wrote (`"context_tokens": 131072`) is coerced
        # instead of failing the schema — the same rule the model-level fields get
        # below.  Absent means "the post stated no figure" and is never invented.
        for k in MEASUREMENT_DIMENSION_FIELDS:
            if e.get(k) not in (None, "", [], {}):
                e[k] = coerce_additive(e[k])
            else:
                e.pop(k, None)
    # dedup the raw model's own engine rows (same engine+tps+GPU size reported
    # by two posts in ONE snapshot) so a brand-new model never carries duplicates
    engs = merge_engines([], engs)
    # backends: what the search wrote, plus every backend its measurements land
    # in (same classifier as the README, so an AMD figure always adds 'ROCm').
    # Fallback for a model with no classifiable rows: the engines' registry
    # backends (legacy behaviour).
    reg = store.get("engines", {})
    backends = [b for b in (m.get("backends") or []) if b in BACKENDS]
    for b in measured_backends({"engines": engs}, reg):
        if b not in backends:
            backends.append(b)
    if not backends:
        for e in engs:
            for cand in split_backends(reg.get(e.get("engine"), {}).get("backend", "")):
                if cand not in backends:
                    backends.append(cand)
    m["backends"] = backends or ["CUDA"]
    m.setdefault("supported_engines", [e.get("engine") for e in engs if e.get("engine")])
    m.setdefault("why", m.get("why") or (m.get("full_name", m.get("name", "")) + " — see source posts."))
    m.setdefault("formats", [{"name": m.get("name", ""), "hf": m.get("hf", "")}])
    eng = m.setdefault("engagement", {})
    for k in ("likes", "comments", "views", "last_7d_likes"):
        eng.setdefault(k, 0)
    # seed post-granularity engagement: merge engine-derived posts (which carry
    # proper dates) with any agent-written seen_posts, normalizing bare URL
    # strings so malformed data never persists into the store
    eng["seen_posts"] = dedupe_posts(_collect_seen_posts(m) + eng.get("seen_posts", []))
    m["engagement"] = prune_engagement(eng, m.get("id", "?"))
    # scrub incomplete engine rows (missing tps or engine identity) so schema passes
    m["engines"] = [e for e in engs if all(e.get(f) is not None for f in _REQ_ENGINE_FIELDS)]
    # source-data dimensions: keep whatever the post stated (never invented),
    # coerced to text so a numeric context_tokens does not fail the schema
    for k in _ADDITIVE_MODEL_FIELDS:
        if m.get(k) not in (None, "", [], {}):
            m[k] = coerce_additive(m[k])
        else:
            m.pop(k, None)
    return m

def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--dry-run", action="store_true", help="regenerate + print, do not write")
    ap.add_argument("--render-only", action="store_true",
                    help="regenerate README.md from the store AS OF its own generated_utc — no "
                         "raw ingest, no store write, no snapshot (issue #195: a template change "
                         "must not need a data diff)")
    ap.add_argument("--write-aggregates", action="store_true",
                    help="write the normalized catalog/measurements/posts with snapshot ranking and "
                         "the additive six-month type_trends/engine_trends fields; no raw ingest or snapshot "
                         "(issue #1973)")
    ap.add_argument("--fetch", action="store_true",
                    help="fetch lightbrd.com search results directly (default: re-sort/re-render "
                         "from the store only; the Hermes CLI does the live fetch via web_extract)")
    ap.add_argument("--require-hits", action="store_true",
                    help="with --fetch, exit non-zero if the search returns 0 model hits — EXCEPT "
                         "when every query came back as the target's own error page (an upstream "
                         "mirror outage, reported loudly and not blocking; issue #291)")
    ap.add_argument("--fetch-timeout", type=float, default=DEFAULT_FETCH_TIMEOUT, metavar="SECONDS",
                    help="per-query timeout for --fetch (default 30; live-smoke CI passes a short "
                         "bound so an unreachable mirror cannot cancel the job, issue #1279)")
    ap.add_argument("--write-raw", metavar="BACKEND",
                    help="write a per-backend raw snapshot to data/raw/<backend>-<UTC>.json "
                         "(payload read from stdin JSON) and exit")
    ap.add_argument("--since", metavar="UTC",
                    help="merge raw snapshots newer than this YYYY-MM-DDTHH:MM:SSZ stamp "
                         "instead of the store's own generated_utc (issue #175)")
    ap.add_argument("--land-refusals", action="store_true",
                    help="declare THIS run a delivery stage that may land ingest refusals in "
                         "data/refusals.json (issue #1155); without it a pass reports refusals "
                         "and leaves the ledger byte-identical. Never combinable with --dry-run")
    args = ap.parse_args()
    if args.write_aggregates and any((args.dry_run, args.render_only, args.fetch,
                                      args.land_refusals, args.write_raw, args.since is not None)):
        print("[error] --write-aggregates cannot be combined with ingest, render-only, dry-run, "
              "raw-snapshot or refusal-landing flags", file=sys.stderr)
        return 2
    global FETCH_TIMEOUT
    FETCH_TIMEOUT = args.fetch_timeout if args.fetch_timeout > 0 else DEFAULT_FETCH_TIMEOUT

    if args.dry_run and args.land_refusals:
        # A dry-run writes nothing (its own help says so); a landing declaration claims it
        # may. Refuse the contradiction loudly instead of picking one silently (#1155).
        print("[error] --dry-run lands nothing; it cannot also declare --land-refusals "
              "(issue #1155: only a delivery stage declares a landing)", file=sys.stderr)
        return 2
    declare_refusals_landing(args.land_refusals)
    if args.land_refusals:
        print("[refusals] landing declared (delivery stage, issue #1155): ingest refusals "
              "will be recorded in data/refusals.json")

    if args.write_raw:
        import sys as _sys
        payload = json.loads(_sys.stdin.read())
        p = write_raw_snapshot(args.write_raw, payload, verify_hf=True)
        print("wrote " + p.name)
        return 0

    if not DATA.exists():
        print("[error] missing data/models.json", file=sys.stderr)
        return 1
    store = load_store()

    if args.write_aggregates:
        as_of = snapshot_as_of(store)
        store["models"] = sort_models(store["models"], as_of)
        aggregates = build_trend_aggregates(store, as_of)
        store["type_trends"] = aggregates["type_trends"]
        store["engine_trends"] = aggregates["engine_trends"]
        catalog, measurements, posts = split_store(store)
        DATA.write_text(json.dumps(catalog, indent=2, ensure_ascii=False) + "\n")
        MEASUREMENTS.write_text(json.dumps(measurements, indent=2, ensure_ascii=False) + "\n")
        POSTS.write_text(json.dumps(posts, indent=2, ensure_ascii=False) + "\n")
        print(f"[ok] wrote normalized catalog/measurements/posts with {len(aggregates['type_trends'])} family leaders and "
              f"{len(aggregates['engine_trends'])} engine leaders "
              f"({aggregates['window_start']} through {aggregates['window_end']})")
        return 0

    if args.render_only:
        # Render-only (issue #195). The README is rendered AS OF the store's own
        # `generated_utc` — exactly the as-of `check_readme_generated` re-renders with — so
        # the output is byte-identical to what `make merge` would write, while
        # data/models.json and data/snapshots/ stay untouched. A template/docs change then
        # carries the README and nothing else.
        as_of = parse_utc_stamp(store.get("generated_utc"))
        if as_of is None:
            print("[error] the store has no usable generated_utc — run `make merge`", file=sys.stderr)
            return 1
        readme = render_readme(store, as_of)
        # Keep the "Last generated" line the README already carries: render_readme stamps
        # the WALL CLOCK there, and no data changed — a template change must not move a
        # timestamp (the gate strips that line, and a re-run must be a no-op).
        if README.is_file():
            existing = README.read_text()
            keep = next((ln for ln in existing.splitlines() if ln.startswith("> Last generated:")), "")
            if keep:
                readme = "\n".join(
                    keep if ln.startswith("> Last generated:") else ln
                    for ln in readme.splitlines()) + ("\n" if readme.endswith("\n") else "")
        if args.dry_run:
            print(readme)
            return 0
        README.write_text(readme)
        print(f"[ok] rendered {README.name} from {DATA.name} as of {store['generated_utc']} "
              f"(no store write, no snapshot — issue #195)")
        return 0

    generated = now_utc().replace(microsecond=0)

    if args.fetch:
        stats: dict = {}
        per_backend = gather_x(store, stats)
        all_seen = [t for grp in per_backend.values() for t in grp]
        print(f"[info] X model-hits this run: {len(all_seen)} across {list(per_backend.keys())}")
        # Name the outcome of every query, not just the hits: the same "0 model
        # hits" is an outage, a bad key or a quiet search (issue #293).
        print(f"[info] fetch outcomes: queries={stats['queries']} with-hits={stats['with_hits']} "
              f"outage={stats['outage']} refused={stats['refused']} failed={stats['failed']}")
        if args.require_hits and not all_seen:
            kind, code, lines = zero_hit_verdict(stats)
            for line in lines:
                print(line, file=sys.stdout if kind == "outage" else sys.stderr)
            # An upstream outage is not ours to fix and must not block every
            # open PR (its `live-smoke` job gates `auto-merge`, issue #291).
            return code
        if all_seen:
            matched, unknown = merge_engagements(store, all_seen)
            print(f"[info] matched {matched} known models, {unknown} unknown tokens (ignored unless curated)")
        if args.dry_run:
            return 0

    # Merge any per-backend raw snapshots left by the Hermes search prompts —
    # only the ones NEWER than the store we just loaded, i.e. the snapshots no
    # earlier merge has already folded in (issue #175). `--since` overrides the
    # derived boundary; a store with no usable `generated_utc` reads everything.
    since = parse_utc_stamp(store.get("generated_utc"))
    if args.since is not None:
        since = parse_utc_stamp(args.since)
        if since is None:
            print(f"[error] --since {args.since!r} is not a YYYY-MM-DDTHH:MM:SSZ stamp", file=sys.stderr)
            return 1
    added, updated = ingest_raw_snapshots(store, since=since, verify_hf=True)
    if added or updated:
        print(f"[info] ingested raw snapshots: {added} added, {updated} updated")

    # The generation stamp is the actual write time; ranking and engagement are
    # computed as of the newest stored measurement/post date. A later render with
    # no new data must not demote trending rows or empty the tables.
    today = snapshot_as_of(store)
    store["generated_utc"] = generated.strftime("%Y-%m-%dT%H:%M:%SZ")
    store["models"] = sort_models(store["models"], today)
    aggregates = build_trend_aggregates(store, today)
    store["type_trends"] = aggregates["type_trends"]
    store["engine_trends"] = aggregates["engine_trends"]
    readme = render_readme(store, today)

    if args.dry_run:
        print(readme)
        return 0

    # The normalised store persists as THREE files (issue #689/#697 switch-over):
    # data/models.json is the CATALOG (model identity, top-level `engines` registry,
    # per-model `engagement` — no inline `engines[]`), data/measurements.json holds the
    # measurement rows and data/posts.json the engagement published once per source_post.
    # Read back through load_store()/flatten_store() every reader reconstructs the same
    # flat in-memory view it always used, and the FLAT snapshot stays the pre-switch
    # oracle the flatten-equality guard (validate.check_no_value_loss / check_split_flatten)
    # compares against, so no measurement or counter is ever lost (#463/#525/#411/#650).
    catalog, measurements, posts = split_store(store)
    DATA.write_text(json.dumps(catalog, indent=2, ensure_ascii=False) + "\n")
    MEASUREMENTS.write_text(json.dumps(measurements, indent=2, ensure_ascii=False) + "\n")
    POSTS.write_text(json.dumps(posts, indent=2, ensure_ascii=False) + "\n")
    README.write_text(readme)
    snap = write_snapshot(store)
    print("[ok] wrote data/models.json (catalog), data/measurements.json, data/posts.json, README.md, snapshot " + snap.name)
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
