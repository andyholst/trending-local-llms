#!/usr/bin/env python3
"""Post-refresh data-gap analysis (issue #115).

Every refresh acquires new data and merges it into `data/models.json`. This
stage asks the question the merge cannot: **what does the store still not
capture** — and files it as a GitHub issue, so the missing dimension is a
tracked work item instead of a paragraph in a PR body.

The flagship gap is memory that is not VRAM. The store records `vram_tier` /
`vram_min` and nothing else, while
  * the CPU and Metal tables are RAM-bound (Apple Silicon is unified memory —
    "VRAM" and system RAM are one pool),
  * llama.cpp partial offload keeps the un-offloaded layers + the KV cache in
    system RAM for every "8-48 GB GPU" entry,
  * MoE offload (Strata) splits experts across GPU / RAM / SSD,
and `skills/gather-data.md` already asks the search agent for "VRAM / RAM" — a
figure the contract (`additionalProperties: false`) prunes silently, which is
why it survives only as free text inside `quant` / `why` / notes.

  data_gap_analysis.py                  # report to stdout
  data_gap_analysis.py --out report.md
  data_gap_analysis.py --baseline FILE  # set the baseline path (default data/gap_baseline.json)
  data_gap_analysis.py --issue          # file ONE issue when the signature changed
  data_gap_analysis.py --write-baseline # record the signature as the baseline, filing nothing
  data_gap_analysis.py --check          # exit 1 when the gap set changed (CI-visible)

The baseline is written on TWO paths: `--issue` records it when it files (so a
day with the same gap set files nothing), and `--write-baseline` records it
WITHOUT filing — the repair for a baseline write lost to a rebase or a refresh
PR closed before it merged, reachable as `make data-gap-baseline`.

Report only by default: it never fails the data PR. Stdlib only.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# The refresh run's window block (issue #199) — the ONE composer this and the aggregate
# PR step both use, so an issue filed BY a refresh carries the same block as the PR.
sys.path.insert(0, str(Path(__file__).resolve().parent))

import refresh_run_block  # noqa: E402
# The label this filer writes is the QUEUE's own first label (issue #661, rule 6j):
# `issue_queue.QUEUE_LABELS` is the ONE list the sweep, the reviewer and this filer
# all read — a second literal copy here would drift silently if the queue renamed.
import issue_queue  # noqa: E402
# The owed-row stamping pair (issue #765): the ONE marker writer and the ONE
# derivation, shared with scripts/file_findings.py (rule 6d).
import bot_markers  # noqa: E402
import owed_row_derive  # noqa: E402
# The ONE raw-row -> store-model resolver (rule 6d): the classification below maps
# each captured row to the store id ingest would give it, so it can never disagree
# with the merge about which model a post belongs to.
import update_trending  # noqa: E402
#: Which refusal stages are about a measurement's IDENTITY rather than a ranked
#: dimension (issue #888): derived from update_trending's own stage registry, so the
#: analysis and the writer can never disagree about which seam is which (rule 6d).
IDENTITY_REFUSAL_STAGES = tuple(
    s for s in update_trending.REFUSAL_STAGES
    if s not in update_trending.REFUSAL_STAGE_DIMENSIONS
)

# The ONE declared-estimate detector (rule 6d, issue #936): the same `(est)` marker
# the validator reads, from a stdlib-only module both the container and the host
# filer can import. A second copy of the pattern here would drift silently.
import declared_estimate  # noqa: E402
DATA = Path(os.environ.get("TRENDING_DATA_DIR", str(ROOT / "data")))
STORE = DATA / "models.json"
CONTRACT = DATA / "model_contract.json"
SEARCH_CONTRACT = DATA / "search_contract.json"
RAW_DIR = DATA / "raw"
# The append-only ledger the ingest refusal seams write (issue #888): every dropped
# measurement with its backend, model, engine, reason and source post. It is what
# lets this analysis tell "refused at ingest" from "never captured".
REFUSALS = DATA / "refusals.json"

#: The identity-refusal that means "this post measures ANOTHER model" (the #468
#: seam). Its stage name has ONE registry — `update_trending.REFUSAL_STAGES`;
#: `tests/test_data_gap_analysis.py` fails if this spelling drifts from it.
#: A capture refused for this stage states nothing for the model it was refused
#: for (issue #1007) — the gap scan skips its text.
MISATTRIBUTION_STAGE = "refuse_misattributed_measurements"
DEFAULT_BASELINE = DATA / "gap_baseline.json"
LABEL = issue_queue.QUEUE_LABELS[0]
LABEL_COLOR = "5319e7"
LABEL_DESCRIPTION = "Post-refresh data-gap analysis (missing requirement dimensions in the store)"

# Requirement dimensions the index SHOULD carry. `key` is the structured key the
# contract must declare for the dimension to be representable at all; `text` is
# how the figure shows up today when it is only prose (measured on the store).

# A capacity that is QUALIFIED as MEMORY is not a weight footprint: `16GB on VRAM`,
# `60GB RAM`, `256GB unified memory` name the machine, not the weights. #213 fixed
# the BARE capacity; this piece closes the same claim when a weights word happens to
# sit nearby — `"MXFP4-engram GGUF, 32K context at fp16, 16GB on VRAM"` put `GGUF`
# within 24 characters of a card's VRAM and was reported as a weights figure (#456).
_WEIGHT_CAPACITY = (r"\d[\d,]*(?:\.\d+)?\s*(?:gb|mb)\b"
                    r"(?!\s*(?:on\s+)?(?:vram|ram|system\s+ram|unified|ddr\d|gddr\d))")

# A context window is a FIGURE the number MODIFIES, never the topic word:
# `80k context`, `256K ctx.`, `262,144-token context`, `context window 131072` and
# `64K kv cache` state one; `context lookup`, `kv-cache q4_0` and a `25K-token
# document reproduction` do not, and `30 tok/s` is throughput. The old pattern
# matched ANY `context`/`kv-cache` word or a bare `NN k`, which reported four models
# as stating a window in prose that is not there (#456).
_CTX_TEXT = re.compile(
    r"\b\d[\d,]*(?:\.\d+)?\s*(?:[km])?\s*[- ]?(?:tokens?\s+)?(?:context(?:\s+window)?|ctx|kv[- ]?cache)\b"
    r"|\b(?:context(?:\s+window)?|ctx|kv[- ]?cache)\b(?:\s+size)?\s*(?:of\s+|[:=]\s*|at\s+)?"
    r"\d[\d,]*(?:\.\d+)?\s*(?:[km]\b|[- ]?(?:tokens?|tok)(?!/s)\b)"
    r"|\b(?:context(?:\s+window)?|ctx)\b(?:\s+size)?\s*(?:of\s+|[:=]\s*|at\s+)?\d{4,}\b",
    re.I)

# `flash` alone is not a storage medium — `Flash Attention` is an attention KERNEL,
# and reading it as an SSD reported `"GPU offload, Flash Attention, 262,144-token
# context"` as a storage requirement (#456). Likewise `stream` alone is the decode /
# serving mode as often as it is storage-streaming: "single-stream decode", "aggregate
# across 8 concurrent streams", "multi-stream" are concurrency words, never an expert
# paged to disk — so a hyphenated compound (`single-stream`, `multi-stream`,
# `stream-decode`) is refused as evidence (#456's class again, measured on a refresh
# reading `oMLX (SSD caching), single-stream decode` back as a storage requirement).
# Weight-file size and GPU-layer offload are not storage streaming either (issue #1019):
# "Unsloth IQ4_XS (~14.6GB on disk), 25 layers offloaded" states a FILE SIZE on disk and a
# LAYER-COUNT offload — `_STORAGE_MEDIUM` refuses `disk` when a `[GKMT]B on ` size sits right
# before it, and the offload word is refused when `layer`/`layers ` sits right before it.
_STORAGE_MEDIUM = (r"(?:ssd|nvme|flash[- ]?(?:storage|memory|drive)"
                   r"|(?<!GB on )(?<!MB on )(?<!TB on )(?<!KB on )disk|hdd|storage)")
_STORAGE_OFFLOAD = r"(?:(?<!layer )(?<!layers )offload\w*)"
_STORAGE_TEXT = re.compile(
    rf"\b(?:{_STORAGE_OFFLOAD}|(?<!-)stream\w*|expert\w*|mmap\w*)\b[^.\n]{{0,32}}\b{_STORAGE_MEDIUM}\b"
    rf"|\b{_STORAGE_MEDIUM}\b[^.\n]{{0,32}}\b(?:{_STORAGE_OFFLOAD}|(?<!-)stream\w*|expert\w*|mmap\w*)\b",
    re.I)

#: Engines that stream experts from storage, so a model measured on one HAS a storage story.
_STREAMING_ENGINES = ("strata",)

# What a post uses to spell an engine BUILD (issue #214). The old detector matched only
# `flag` / `n-gpu-layers` / `--x`, and the phrasings captures actually carry match none of
# them: `BigMoeOnEdge on stock llama.cpp (untouched upstream, submodule)`, `MLX 4-bit Swift
# 1.5 adapter`, `Q4_0 KV cache, native MTP draft` — sentences that state WHICH build the
# run needs, yet `unstructured:engine_min_version` stayed empty and the models read as "no
# captured post states it", which made issue #163's headline gap look unactionable (#214).
# Precision is the constraint, not coverage (#213's class): the version must sit beside an
# ENGINE or BUILD word, never beside a capacity or a speed, so `Q4_K_M (~14.6GB) … 150
# tok/s` and a bare card name stay NOT build claims. Matching stays per field (#456).
#
# Throughput is not a build (issue #998): `llama.cpp 306.9 tokens/s` states HOW FAST, and the
# plain `<version>` read the `306.9` as an engine build — so `qwen2.5-0.5b` and `gemma-4-e4b`
# surfaced as "stated in prose only, an ingest job", and structuring them would store a speed
# as a version (rule 2 fabrication). A `<version>` immediately followed by a throughput unit
# (`tokens/s` / `tok/s` / `TPS`) is refused at the version token itself, so every
# build-vs-speed branch below stops matching it while a real build (`llama.cpp build 2.1,
# measured 306.9 tokens/s`) still does — the lookahead only bites when the very next word is a
# rate.
# A throughput figure is a rate in EVERY spelling the posts use (issue #1020): #998's
# lookahead read only `tokens/s`/`tok/s`/`TPS`, so `llama.cpp 21.11 t/s` and the
# `/sec(ond)` spelling still read a speed as a build. A bare `t` is safe to admit because
# every alternative must still land on the `/s…` unit, and the lookbehind keeps it from
# eating the tail of a word.
_TPUT_RATE = (r"(?:tokens?|tok)s?\s*/\s*(?:s|secs?|seconds?)\b|\btps\b"
              r"|\b(?:tokens?|tok)s?\s+per\s+sec(?:ond)?s?\b"
              r"|(?<![\w.])ts?\s*/\s*(?:s|secs?|seconds?)\b")
# a version immediately followed by a quant bit-width is a QUANT, not a build (#1025):
# "MLX weights (~7GB), 1.72 bits/weight" states bits/weight, no engine build.
_BIT_WIDTH = r"bits?\b|bpw\b"
# a build version must not be immediately followed by a throughput unit or a bit-width,
# and the version must be DIGIT-COMPLETE (#1025: `\d+\.\d+` alone matched "1.7" inside
# "1.72 bits/weight" — the lookahead then saw "2 bits" and passed, refueling the exact
# collision this guard exists to refuse): `(?!\d)` forces the token to end where a real
# version ends, so every backtracking prefix of "1.72" is refused too.
_BUILD_VERSION = rf"\d+\.\d+(?:\.\d+)?(?!\d)(?!\s*(?:{_TPUT_RATE}|{_BIT_WIDTH}))"
# A bare engine name beside a throughput figure is a SPEED, not a build side (issue #1020):
# `345.9 vs llama.cpp's 306.9 tokens/s` puts the rate on the ENGINE side of the adjacency,
# where the version-side #998 lookahead never bites, so the version→engine branch read the
# comparison speed `345.9` as an engine build. When the engine name is immediately followed
# by `'s <N> <rate>` / `<N> <rate>` the match is refused at the engine token; an engine name
# followed by anything else (`llama.cpp build 2.1`, `llama.cpp (fast: 90 tokens/s)`) is not.
_TPUT_AFTER_ENGINE = rf"(?!\s*(?:['’]s?)?\s*\d+(?:\.\d+)?\s*(?:{_TPUT_RATE}))"
# `cuda` inside the toolchain compound `C++/CUDA` (or `C/CUDA`) names the implementation
# LANGUAGE, not an engine the run used (#1020, `SonicBoom 0.0.3 (C++/CUDA, MLIR compiler…)`);
# a `CUDA` after anything else (a space, `CUDA 12.4`) still matches.
_ENGINE_BUILD_NAMES = (r"llama\.cpp|llama-cpp|llamacpp|ollama|vllm|sglang|exllam\w*|"
                       r"koboldcpp|lmdeploy|mlx|tgi|ctranslate2|llama\.rb|(?<!C\+\+/)(?<!C/)cuda")
_ENGINE_MIN_TEXT = re.compile(
    r"\bflag\b|\bn[-_]gpu[-_]layers\b|\b--\w"  # the old claims, kept
    rf"|\b(?:{_ENGINE_BUILD_NAMES})\b[^.\n]{{0,24}}?\b{_BUILD_VERSION}\b"
    rf"|\b{_BUILD_VERSION}\b[^.\n]{{0,24}}?\b(?:{_ENGINE_BUILD_NAMES})\b{_TPUT_AFTER_ENGINE}"
    r"|\b(?:llama\.cpp|llama-cpp|llamacpp)\b[^.\n]{0,12}?\bb\d{3,6}\b"
    r"|\bb\d{3,6}\b[^.\n]{0,12}?\b(?:llama\.cpp|llama-cpp|llamacpp)\b"
    r"|\b(?:untouched upstream|stock llama\.cpp|from source|built from source|source build"
    r"|nightly build|main branch|master branch|bleeding edge|submodule)\b"
    r"|\bcommit [0-9a-f]{7,12}\b"
    rf"|\b(?:adapter|fork)\b[^.\n]{{0,24}}?\b{_BUILD_VERSION}\b"
    rf"|\b{_BUILD_VERSION}\b[^.\n]{{0,24}}?\b(?:adapter|fork)\b"
    r"|\bq[45][0-9_]*\b[^.\n]{0,16}\b(?:kv[- ]?cache|cache[- ]?type)\b"
    r"|\b(?:kv[- ]?cache|cache[- ]?type)\b[^.\n]{0,16}\bq[45][0-9_]*\b"
    r"|\bnative\b[^.\n]{0,16}\bdraft\b|\bdraft\b[^.\n]{0,16}\bnative\b",
    re.I)


def _model_own_versions(model: dict) -> set[str]:
    """The version tokens the model's OWN id/name/full_name spell (issue #1025):
    `glm-5.3-flash` → {"5.3"}, `qwen3.8-27b-ps5lm-native` → {"3.8"}. A match whose only
    version is one of these is the model's NAME restated, not an engine build."""
    text = f"{model.get('id') or ''} {model.get('name') or ''} {model.get('full_name') or ''}"
    return set(re.findall(r"\d+\.\d+(?:\.\d+)?", text))


def engine_min_claim(model: dict, text: str) -> re.Match | None:
    """The ONE engine-build claim reader (issue #1025).

    `fill_engine_min_version` and the gap scan both go through this so the detector stays
    ONE implementation (rule 6d). A build-phrase match whose version tokens are ALL the
    model's own version tokens is a model-version collision — "RED-SNOW-5.3-FLASH-MLX"
    on `glm-5.3-flash`, "2-bit Qwen 3.8 27B (PS5LM, llama.cpp port)" on
    `qwen3.8-27b-ps5lm-native` — and is refused; a later genuine build phrase in the same
    text still claims. Structuring such a match would store a model version as an engine
    build (rule 2 fabrication, the #998/#1006 class)."""
    own: set[str] | None = None
    for hit in _ENGINE_MIN_TEXT.finditer(text):
        versions = re.findall(r"\d+\.\d+(?:\.\d+)?", hit.group(0))
        if versions:
            if own is None:
                own = _model_own_versions(model)
            if all(v in own for v in versions):
                continue
        return hit
    return None


# A benchmark POINT is not a stated window (issue #1017): a post that ran a model at
# several context sizes to report throughput — `0K context (21.11 t/s at 32K, 21.58 at
# 8K)`, `61 TPS at 100K context, 50 TPS at 200K` — states NO single window. The raw
# `_CTX_TEXT` matched a sweep point and the gap scan then reported the model as
# "stated in prose only, an ingest job", when there is nothing singular to structure
# and only a new search can close the gap. `context_tokens_claim` refuses a match
# whose figure is one of the throughput-qualified points of a multi-point sweep
# segment; a window stated outside a sweep still claims, and a lone benchmark point
# stays claimable (conservative: only MULTI-point sweeps are refused).
_THROUGHPUT_WORD = re.compile(r"\b(?:t/s|tok[ ]?/s|toks/s|tps)\b", re.I)
_SIZE_FIGURE = re.compile(r"\b(\d[\d,]*(?:\.\d+)?)\s*([kKmM])?\b")


def _figure_value(s: str) -> float | None:
    """The token count a figure spelling carries: "32K" → 32000, "200K" → 200000,
    "131072" → 131072. None when the text names no figure."""
    m = re.search(r"(\d[\d,]*(?:\.\d+)?)\s*([kKmM])\b", s)
    if m:
        return float(m.group(1).replace(",", "")) * (1000 if m.group(2) in "kK" else 1_000_000)
    m = re.search(r"\d[\d,]*(?:\.\d+)?", s)
    return float(m.group(0).replace(",", "")) if m else None


def _sweep_sizes(segment: str) -> set[float]:
    """Context sizes stated NEXT TO a throughput figure inside one `;`/`.`/newline
    segment. A figure that is itself the speed (`21.11 t/s`) or a speed at a point
    (`21.58 at 8K`) is not a size and is skipped."""
    sizes: set[float] = set()
    for m in _SIZE_FIGURE.finditer(segment):
        after = segment[m.end():m.end() + 12]
        if _THROUGHPUT_WORD.match(after.strip()[:8]) or re.match(r"\s*(?:at|@)\s*\d", after):
            continue  # this figure IS a throughput reading, not a context size
        try:
            num = float(m.group(1).replace(",", ""))
        except ValueError:
            continue
        if m.group(2):
            num *= 1000 if m.group(2) in "kK" else 1_000_000
        window = segment[max(0, m.start() - 30):m.end() + 30]
        if _THROUGHPUT_WORD.search(window):
            sizes.add(num)
    return sizes


def context_tokens_claim(model: dict, text: str) -> re.Match | None:
    """The ONE context-window claim reader (issue #1017, rule 6d) — the
    `context_tokens` dimension's `claim` wrapper, reached through `dim_claim` like
    `engine_min_claim` (#1025), so the gap scan and every consumer that re-checks a
    classification share it."""
    # A `.` ends a sentence only when whitespace follows it: `21.11` must never be
    # cut into `21` / `11`, or a sweep's points scatter across fragments undetected.
    segments = re.split(r";|\n|(?<=\.)(?=\s)", text)
    spans: list[tuple[int, int, set[float]]] = []
    pos = 0
    for seg in segments:
        spans.append((pos, pos + len(seg), _sweep_sizes(seg)))
        pos += len(seg) + 1
    for hit in _CTX_TEXT.finditer(text):
        for start, end, sizes in spans:
            if start <= hit.start() < end and len(sizes) >= 2:
                core = _figure_value(hit.group(0))
                if core is not None and core in sizes:
                    break  # a sweep POINT, not a stated window
        else:
            return hit
    return None


def dim_claim(dim: dict):
    """The ONE claim reader for a dimension (issue #1025, rule 6d): the dimension's
    `claim` wrapper when it declares one, else the raw detector's search. `analyse()`
    and every consumer that RE-CHECKS a classification — e.g. the real-store guard in
    tests/test_data_gap_analysis.py — share this one reader, so a narrowed claim can
    never read as a contradiction on one side and a gap on the other."""
    claim = dim.get("claim")
    if claim:
        return claim
    return lambda m, t: dim["text"].search(t)


def _params_b(model: dict) -> float | None:
    """The parameter count in billions, read from the model's own `params` string."""
    m = re.search(r"(\d+(?:\.\d+)?)\s*B\b", str(model.get("params") or ""), re.I)
    return float(m.group(1)) if m else None


def _is_moe(model: dict) -> bool:
    """MoE, as the store spells it: `35B-A3B` (active params) or the word itself."""
    params = str(model.get("params") or "")
    return bool(re.search(r"\b\d+(?:\.\d+)?B-A\d+(?:\.\d+)?B\b", params, re.I)
                or "moe" in params.lower())


def _applies_storage_offload(model: dict) -> bool:
    """A storage-offload REQUIREMENT only exists for a model that cannot fit otherwise.

    MoE is the case the dimension describes (experts split across GPU/RAM/SSD) and a model in
    the tens of billions is the other; a dense 2B model has no expert to stream and no reason
    to page weights, so counting it "missing storage_offload" filed a gap no post can ever
    close and inflated the rank impact of the dimension (issue #469).
    """
    if _is_moe(model):
        return True
    size = _params_b(model)
    if size is not None and size >= 30:
        return True
    return any(str(e.get("engine") or "").strip().lower() in _STREAMING_ENGINES
               for e in (model.get("engines") or []))


def _applies_always(_model: dict) -> bool:
    """The default: a dimension every model can state (weights, context, engine build)."""
    return True


DIMENSIONS = (
    {
        "key": "system_ram_min",
        "label": "system RAM / unified memory requirement",
        "text": re.compile(r"\b\d+(?:\.\d+)?\s*(?:gb|mb|tb)\b[^.\n]{0,20}\bram\b|\bram\b[^.\n]{0,20}\b\d+(?:\.\d+)?\s*(?:gb|mb)\b", re.I),
        "why": "CPU and Metal tables are RAM-bound; partial offload + KV cache live in system RAM",
    },
    {
        "key": "weight_gb",
        "label": "weight footprint per format + quant",
        # A bare capacity is NOT a weights figure: "RX 9070 XT 16GB" is a card, "M3 Ultra
        # 256GB" is unified memory, "67K-token prompt" is context. Counting those as
        # `unstructured` reported 18 claims that do not exist and sent a backfill hunting for
        # weights in text that never stated one (issue #213). The number must sit next to a
        # weights word, and a capacity qualified as memory is refused whatever is beside it.
        "text": re.compile(
            rf"\b(?:weights?|gguf|quants?|on[- ]disk|file size)\b[^.\n]{{0,24}}\b{_WEIGHT_CAPACITY}"
            rf"|\b{_WEIGHT_CAPACITY}[^.\n]{{0,24}}\b(?:weights?|gguf|quants?|on[- ]disk)\b",
            re.I),
        # `hardware` names the CARD, never the weights (a GPU's VRAM would be read as a
        # footprint the run does not have).
        "skip_fields": ("hardware",),
        "why": "the real budget a run needs before any context is allocated",
    },
    {
        "key": "context_tokens",
        "label": "context window / KV-cache cost",
        "text": _CTX_TEXT,
        # The claim reader (#1017, rule 6d): a multi-point benchmark sweep states no
        # window, and `dim_claim` is how the scan and every re-check share that refusal.
        "claim": context_tokens_claim,
        "why": "KV cache scales with context and consumes RAM and VRAM alike",
    },
    {
        "key": "storage_offload",
        "label": "storage-offload requirement (experts on SSD)",
        # A storage offload needs a MEDIUM and an offload/streaming wording in the same
        # sentence: "offloaded to the CPU" is a RAM story, "2.1GB on disk" is a file size,
        # and a machine's own SSD is not a requirement of the model. The old pattern
        # (`\bssd\b|\bdisk\b|\boffload`) flagged all of them, so five models were re-filed
        # as a storage gap on every refresh and a reader could not tell a storage
        # requirement from a memory one (issues #413/#367).
        "text": _STORAGE_TEXT,
        # Not every model CAN have one (issue #469): a dense 2B row was counted "missing"
        # on every refresh for a requirement that cannot apply to it.
        "applies": _applies_storage_offload,
        "why": "MoE engines (Strata) run big models by streaming experts from storage",
    },
    {
        "key": "engine_min_version",
        "label": "engine minimum version / required flags",
        "text": _ENGINE_MIN_TEXT,  # flags AND the build phrasings posts use (#214)
        # The claim reader (#1025): a model-version collision never claims.
        "claim": engine_min_claim,
        "why": "many figures only reproduce on a specific engine build or with explicit flags",
    },
)

# Fields whose free text is scanned for a dimension that has no structured key.
TEXT_FIELDS = ("quant", "hardware", "why")

#: Fields of a CAPTURED row that are NOT evidence a post states a figure. The row's `why`
#: is the search agent's ranking summary of the model — an agent re-acquiring a known model
#: restates the store's own sentence, which made issue #470's untraceable `gemma-4-12b`
#: `256K ctx.` look like an ingest job while the post it cites states no window (measured on
#: the 2026-10-28 nvidia legs). A measurement's fields stay evidence: they are the run's
#: own record.
CAPTURE_ROW_SKIP_FIELDS = ("why",)
STALE_DAYS = 30

#: A gap dimension whose issue was CLOSED stays judged for this long (issue #491). The verdict a
#: triage reached is a judgement about the DIMENSION ("this is not implementable from the store"),
#: not about one issue: without this, closing files the same dimension again on the next refresh and
#: the queue's throughput is close operations nobody can keep up with. After this window the claim
#: is re-examined — and a dimension the signature no longer carries is not affected at all.
JUDGED_DAYS = 21


def dimension_of(entry: str) -> str:
    """The dimension a signature entry names: `missing:storage_offload` -> `storage_offload`."""
    return entry.split(":", 1)[1] if ":" in entry else entry


def judged_dimensions(previous: dict | None, as_of: str) -> dict[str, str]:
    """The dimensions still inside their judged window, with the stamp that judged them."""
    out: dict[str, str] = {}
    judged = (previous or {}).get("judged") or {}
    try:
        here = datetime.strptime(as_of, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return out
    for dim, stamp in judged.items():
        try:
            when = datetime.strptime(str(stamp), "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
        except (TypeError, ValueError):
            continue
        if (here - when).days < JUDGED_DAYS:
            out[dim] = str(stamp)
    return out


def load(path: Path, default=None):
    if not path.exists():
        return default
    return json.loads(path.read_text())


def _load_flat_store():
    """Load the store the way every reader does (issue #697 switch-over): the
    flat in-memory view, reconstructed from the catalog + measurements + posts
    when the split files are present, else the legacy flat models.json as-is."""
    import update_trending as UT  # noqa: E402  (sys.path inserts scripts/)
    if not (DATA / "measurements.json").exists() or not (DATA / "posts.json").exists():
        raw = load(STORE)
        if raw is None:
            return None
        # legacy flat store / temp-dir fixture: return unchanged (it already has engines[])
        return raw
    store = load(STORE)
    if store is None:
        return None
    try:
        return UT.flatten_store(store, load(DATA / "measurements.json", {}),
                                load(DATA / "posts.json", {}))
    except Exception:
        return store  # degrade to the catalog as-is rather than mask a reader bug


def contract_keys() -> dict:
    """The keys the contracts can actually hold, so a dimension the store cannot
    represent is reported as a CONTRACT gap (the field is pruned at ingest)."""
    model, measurement = set(), set()
    c = load(CONTRACT, {}) or {}
    items = ((c.get("properties") or {}).get("models") or {}).get("items") or {}
    model = set((items.get("properties") or {}).keys())
    eng = (items.get("properties") or {}).get("engines") or {}
    measurement = set(((eng.get("items") or {}).get("properties") or {}).keys())
    s = load(SEARCH_CONTRACT, {}) or {}
    sitems = ((s.get("properties") or {}).get("models") or {}).get("items") or {}
    return {
        "model": model,
        "measurement": measurement,
        "search_model": set((sitems.get("properties") or {}).keys()),
    }


def _stated(m: dict, key: str) -> bool:
    """Is `key` captured for this model — on its own row OR on any of its measurements?

    #337/#376 deliberately moved a run's footprint onto the measurement (`weight_gb`,
    `context_tokens`, `system_ram_min`, `storage_offload`, `engine_min_version`), and both
    contracts declare every such dimension OPTIONAL on a measurement item. A value that lives
    only there is CAPTURED, and counting it as missing re-filed the same gap issue on every
    refresh — #364 then #376 both topped out at `storage_offload` while the store held it
    (issues #368/#388).
    """
    if m.get(key) not in (None, "", [], {}):
        return True
    return any(e.get(key) not in (None, "", [], {}) for e in (m.get("engines") or []))


def _dim_texts(row: dict, dim: dict) -> list[str]:
    """The free text of ONE row (a store model OR a captured raw row) a dimension scans.

    Free text lives on the row (`quant`/`why`) AND on every measurement (`hardware` is a
    dimension's own `skip_fields` decision), and both shapes are the same in the store and in
    a raw snapshot — so one builder serves both. One field at a time, never a CONCATENATION: a
    "within N characters" pattern applied to joined fields matches two words that never shared
    a sentence (issue #456).
    """
    fields = [f for f in TEXT_FIELDS if f not in dim.get("skip_fields", ())]
    texts = [str(row.get(f, "")) for f in fields]
    texts += [str(e.get(f, "")) for e in (row.get("engines") or []) for f in fields]
    return texts


def _tps_number(value) -> float | None:
    """The numeric value of a reported t/s figure, or None if it is not a number."""
    try:
        return float(str(value).strip())
    except (TypeError, ValueError):
        return None


def _norm_citation(p) -> str:
    """The ONE citation spelling used for refusal pairing (issue #1007).

    The ledger's `source_post` and a raw capture's `source_post` describe the same
    post; comparing them must not hinge on host, trailing slash, or casing —
    `captured_text` and `_join_measurement_identity` skip refused captures through
    this ONE normalization, never a private copy (rule 6d)."""
    s = str(p or "").strip().lower()
    if s.endswith("/"):
        s = s[:-1]
    if "x.com" in s:
        s = s.replace("x.com", "lightbrd.com")
    return s


def _post_identity(e: dict) -> tuple[str, str, str]:
    """(engine, hardware, source_post) — the measured-run identity WITHOUT the t/s.

    A rule-3b t/s raise (AGENTS.md §2.3b: `merge_engines` may only RAISE a
    measurement's t/s at ingest) moves the stored figure above the captured one,
    so the exact four-field tuple no longer matches after a legitimate raise
    (issue #912). The post itself is what proves "the same run"; tps is then
    compared NUMERICALLY (stored >= captured), never string-wise.
    """
    return (str(e.get("engine") or ""), str(e.get("hardware") or ""),
            str(e.get("source_post") or ""))


def _join_measurement_identity(store: dict, out: dict, raw_dir: Path,
                               refused_pairs: set | None = None) -> tuple[int, list[tuple]]:
    """Trace captured text to the store row that UNIQUELY owns the measurement (issue #411).

    The measured defect: one post cited by two raw ids; its figure merged onto a variant
    row while its footprint sentence stayed captured under the sibling id — so the variant's
    captured bucket was empty and its cell read as an ACQUISITION gap although the post that
    states it sits in the snapshots. The captured cell is therefore also keyed by MEASUREMENT
    identity — the exact (engine, tps, hardware, source_post) tuple that
    `update_trending._cross_model_identity` defines (rule 6d, a deliberate SEPARATE key from
    the DATE-keyed cross-row duplicate identity `cross_row_duplicate_identity` reads, issues
    #971/#795: this JOIN traces a footprint sentence to the ONE store row that physically ran
    it, so it keys on the hardware that ran it, not the date) — never by raw row name.

    A captured ENGINE row's field text is added to the bucket of the store model that carries
    that tuple, and ONLY when exactly one store row carries it. Two carriers is a JOINT
    figure — ownership is ambiguous, the text is copied to NEITHER (the #458/#651 rule that
    a joint figure belongs to no single row); zero carriers means no store cell exists to
    trace to, so the text is attributed to nothing. This never MOVES a measurement between
    rows (analysis-only; the store is untouched) and never credits text to a row that does
    not carry the very measurement the sentence describes.

    Issue #912 widens the JOIN, not the key: when the exact tuple finds no carrier because
    a rule-3b ingest RAISE moved the stored t/s, the post identity
    `(engine, hardware, source_post)` is consulted and the t/s is compared NUMERICALLY —
    a unique store carrier whose t/s is >= the captured figure is the same run, and its
    text is credited. A measurement with NO source post keeps the strict rule (the only
    link is the t/s itself: numeric equality). A post identity that matches a store row but
    whose t/s comparison FAILS is returned as a MISS so `captured_text` reports it loudly —
    never silently dropped. Returns (repaired_through_a_raise, missed_identities).
    """
    owners: dict[tuple, set[str]] = {}
    owners_by_post: dict[tuple, list[tuple[str, float | None]]] = {}
    for m in store.get("models") or []:
        mid = str(m.get("id") or "")
        if not mid:
            continue
        for e in m.get("engines") or []:
            if isinstance(e, dict):
                owners.setdefault(update_trending._cross_model_identity(e), set()).add(mid)
                owners_by_post.setdefault(_post_identity(e), []).append(
                    (mid, _tps_number(e.get("tps"))))
    if not owners:
        return 0, []
    repaired = 0
    missed: list[tuple] = []
    for path in sorted(raw_dir.glob("*.json")):
        data = load(path, {}) or {}
        for row in data.get("models", []) or []:
            if not isinstance(row, dict):
                continue
            for e in row.get("engines") or []:
                if not isinstance(e, dict):
                    continue
                ident = update_trending._cross_model_identity(e)
                carriers = set(owners.get(ident) or ())
                via_raise = False
                if not carriers:
                    post_key = _post_identity(e)
                    raw_num = _tps_number(e.get("tps"))
                    candidates = owners_by_post.get(post_key) or []
                    if post_key[2]:
                        matches = {mid for mid, store_num in candidates
                                   if raw_num is not None and store_num is not None
                                   and store_num >= raw_num}
                    else:
                        matches = {mid for mid, store_num in candidates
                                   if raw_num is not None and store_num is not None
                                   and store_num == raw_num}
                    if matches:
                        carriers = matches
                        via_raise = True
                    elif candidates:
                        missed.append(ident)  # post identity matched, t/s did not
                        continue
                if len(carriers) != 1:
                    continue  # joint (two owners) or unowned: the text is copied to no row
                mid = next(iter(carriers))
                if refused_pairs and (mid, _norm_citation(e.get("source_post"))) in refused_pairs:
                    # (issue #1007) a capture the #468 seam REFUSED for this exact
                    # (model, post) is credited through NEITHER identity path: the join's
                    # post-identity + rule-3b raise must not hand back prose the ingest
                    # seam already declared belongs to a different model. This is the
                    # bypass that let the refused 0xbelorix sentence state `80k context`
                    # for `qwen-3.6-27b` after the scan itself skipped the row.
                    continue
                if via_raise:
                    repaired += 1
                bucket = out.setdefault(mid, {})
                for f in TEXT_FIELDS:
                    v = e.get(f)
                    if isinstance(v, str) and v.strip() and v not in bucket.setdefault(f, []):
                        bucket[f].append(v)
    return repaired, missed


def captured_text(store: dict, raw_dir: Path = RAW_DIR,
                  refusals: list[dict] | None = None) -> dict[str, dict[str, list[str]]]:
    """Per STORE model id, the free text of every CAPTURED post, keyed by field.

    The record of what the search actually brought back (`data/raw/*.json`), keyed by the id
    `update_trending.resolve_model_mapping` gives the row — the same resolver ingest uses, so
    the analysis can never attribute a post to a different model than the merge did. The
    values are kept PER FIELD (never one concatenated blob), so a dimension's own
    `skip_fields` and a "within N characters" pattern still only ever match text that shared
    a sentence.

    This is what separates an ACQUISITION gap (no captured post states the figure — only a
    new search can close it) from an INGEST gap (a post states it and the store has no
    structured value). Reported per dimension, never as a reason to invent a value.

    The row's OWN `why` is deliberately NOT evidence: it is the search agent's ranking
    summary of the MODEL, not the post's words, and an agent that re-acquires a known model
    restates what the store already said. Measured on the 2026-10-28 nvidia legs, which
    carried the store's own `Best overall personal-agent model. Multimodal + audio, 256K ctx.`
    for `gemma-4-12b` while the post they cite (`…/marcospaulosd/status/2114521574212796923`)
    states no window and no audio at all — crediting that echo turned issue #470's untraceable
    figure into a fake "ingest job" that no ingest change could ever close honestly. A
    MEASUREMENT's fields are that run's record and stay evidence.
    MEASUREMENTS are evidence — and a captured ENGINE row is keyed by its own identity as
    well as by its raw row (issue #411): a figure whose (engine, tps, hardware, source_post)
    tuple is carried by exactly ONE store row contributes that tuple's footprint text to
    THAT row's bucket, even when the raw row sat under a different id — the measured shape
    where a variant's cell read as un-captured while its own post's sentence sat under a
    sibling. A tuple carried by two store rows (joint) or by none is attributed to nobody.
    See `_join_measurement_identity`.
    A capture the pipeline has already REFUSED for that model states NOTHING for it
    (issue #1007). The ledger's `refuse_misattributed_measurements` rows (#468 seam)
    name (model, post): the seam PROVED the post measures a different model than the
    row — e.g. a `quant` field carrying "Qwen 3.5 35B … 80k context" recorded on the
    `qwen-3.6-27b` row. Search captures posts, not proofs, so that text still sits in
    the raw snapshot, and the gap scan read it as the model's CAPTURED prose —
    flagging `context_tokens` "stated in prose only" from a sentence about another
    model. A refused capture contributes no text: every source (the row or an engine
    row) whose `source_post` the ledger refused for the resolved store id is skipped.
    """
    out: dict[str, dict[str, list[str]]] = {}
    if not raw_dir.exists():
        return out
    misrefused: dict[str, set[str]] = {}
    for r in refusals or []:
        if str(r.get("stage") or "") == MISATTRIBUTION_STAGE:
            post = _norm_citation(r.get("source_post"))
            if post:
                misrefused.setdefault(str(r.get("model")), set()).add(post)
    for path in sorted(raw_dir.glob("*.json")):
        data = load(path, {}) or {}
        for row in data.get("models", []) or []:
            if not isinstance(row, dict):
                continue
            res = update_trending.resolve_model_mapping(row, store)
            if res.get("status") != "existing":
                continue
            bucket = out.setdefault(str(res.get("id")), {})
            refused_posts = misrefused.get(str(res.get("id"))) or set()
            sources = [row] + list(row.get("engines") or [])
            for source in sources:
                if (isinstance(source, dict)
                        and _norm_citation(source.get("source_post")) in refused_posts):
                    continue
                for f in TEXT_FIELDS:
                    if source is row and f in CAPTURE_ROW_SKIP_FIELDS:
                        continue
                    value = source.get(f) if isinstance(source, dict) else None
                    if isinstance(value, str) and value.strip():
                        bucket.setdefault(f, []).append(value)
    repaired, missed = _join_measurement_identity(
        store, out, raw_dir,
        refused_pairs={(mid, p) for mid, posts in misrefused.items() for p in posts})
    if repaired or missed:
        print(f"  measurement-identity: {repaired} trace(s) joined through a rule-3b t/s "
              f"raise, {len(missed)} identity miss(es) credited to no row")
        for ident in missed[:5]:
            print(f"    missed: engine={ident[0]!r} tps={ident[1]!r} "
                  f"hardware={ident[2]!r} post={ident[3]!r}")
    return out


def captured_dim_texts(capture: dict, model_id, dim: dict) -> list[str]:
    """The captured text ONE dimension scans for ONE model (its own fields only)."""
    bucket = (capture or {}).get(str(model_id)) or {}
    return [t for f in TEXT_FIELDS if f not in dim.get("skip_fields", ())
            for t in bucket.get(f, [])]


def has_real_post(model: dict) -> bool:
    """Does any of the model's measurements cite a real `…/status/<id>` post?

    The ONE definition of "a post behind this row" for the untraceable-figure class: a
    bare mirror URL and a profile page name no post, so they support no sentence (rule 3,
    `source_post` must be the post itself). `update_trending._is_post_url` is the resolver,
    never a second copy of the URL shape.
    """
    return any(update_trending._is_post_url(str(e.get("source_post", "")))
               for e in (model.get("engines") or []))


#: The class name `make data-gaps` reports and the issue body names. A figure can be
#: STATED in a model's own `why`/`quant` prose and still be untraceable: no captured post
#: states it, so no change can move it into the structured key without breaking the rule
#: that every stored figure traces to a real post (issue #470).
UNTRACEABLE = "untraceable"


def stated_untraceable(store: dict, capture: dict | None = None,
                       raw_dir: Path = RAW_DIR) -> dict[str, list[str]]:
    """Per dimension: model ids whose ONLY statement of the figure no post supports.

    This is its own class, and the reason is the whole point of #470: the analysis used to
    report these models as `unstructured` — "stated in prose only, an ingest job" — which
    reads as structurable work, while the store holds no post for the sentence that states
    it. An ingest job on them can only invent the attribution or delete the prose (rule
    3b), so the fix is a CAPTURE job: a search that brings back the post stating it, or a
    prompt that stops writing a model-level figure no post supports.

    A model is in the class when the dimension's `text` pattern matches the model's OWN
    free text (`why`/`quant`/`hardware`) and NO captured post's text does. A model whose
    captured post DOES state it is an ingest job (`unstructured`/`captured_prose`) and is
    not reported here — the difference is whether the sentence has a post behind it.

    The one implementation of the class: `scripts/validate.py`'s
    `check_untraceable_figures` imports it, so the report and CI cannot disagree (rule 6d).
    """
    if capture is None:
        # Same ledger-aware scan as `analyse` (rule 6d): a capture refused as
        # misattributed is not a captured post here either (#1007).
        capture = captured_text(store, raw_dir, refusals=load_refusals())
    out: dict[str, list[str]] = {}
    for dim in DIMENSIONS:
        ids = []
        for m in store.get("models") or []:
            if _stated(m, dim["key"]):
                continue
            if not any(dim["text"].search(t) for t in _dim_texts(m, dim)):
                continue                      # states no figure at all — a missing dimension
            if any(dim["text"].search(t) for t in captured_dim_texts(capture, m.get("id", "?"), dim)):
                continue                      # a captured post states it — an INGEST job
            ids.append(m.get("id", "?"))
        out[dim["key"]] = ids
    return out


def unattributed_figures(store: dict) -> dict[str, list[str]]:
    """Per dimension: models whose stated figure has NO real post on the row at all.

    A stricter half of the same defect, and the half CI can FAIL on: the model's prose
    states a requirement figure while every one of its measurements cites a placeholder
    or a profile page. Nothing on the row can ever attribute that sentence, so it must
    never be written (the search prompt says so) and `check_untraceable_figures` refuses
    it. The shipped store holds none of these, so the check is green on history while a
    new one turns the PR red — the shape the issue asks the "validate pair" to stop.
    """
    out: dict[str, list[str]] = {}
    for dim in DIMENSIONS:
        ids = [m.get("id", "?") for m in (store.get("models") or [])
               if not _stated(m, dim["key"])
               and not has_real_post(m)
               and any(dim["text"].search(t) for t in _dim_texts(m, dim))]
        out[dim["key"]] = ids
    return out


def load_refusals(path: Path | None = None) -> list[dict]:
    """The ledger of measurements the ingest seams REFUSED (issue #888), or [] when absent.

    The path resolves at CALL time (issue #1007): `REFUSALS` is a module constant tests
    rebind, and a def-time default argument would freeze the shipped path and silently
    read the real ledger where a planted one was meant.

    Written by `update_trending.record_ingest_refusals` at every refusal seam. A missing
    ledger is normal (nothing has been refused yet); an unreadable one is reported loudly
    and read as no refusals — never as licence to rewrite it (rule 3b).
    """
    path = REFUSALS if path is None else Path(path)
    if not path.exists():
        return []
    try:
        doc = json.loads(path.read_text())
    except Exception as exc:  # noqa: BLE001
        print(f"[data-gaps] refusals ledger {path.name} is unreadable ({exc}) — "
              f"reporting no refusals rather than guessing", file=sys.stderr)
        return []
    rows = doc.get("refusals") if isinstance(doc, dict) else None
    if not isinstance(rows, list):
        print(f"[data-gaps] refusals ledger {path.name} has no 'refusals' list — "
              f"reporting no refusals", file=sys.stderr)
        return []
    return [r for r in rows if isinstance(r, dict)]


def stale_last_seen(store: dict) -> list[dict]:
    """Rows whose newest captured post aged out of the trending window while a SIBLING
    built on the SAME base has newer captured evidence (issue #1183).

    The store-wide newest `last_seen` is the clock — never the wall clock (rule 2: no
    invented date). A sibling is another row whose name/full_name names this row's base
    family stem (the stale `qwen3.8-flash-next-125b` stem `qwen3.8-flash-next` appears
    in `Edge0-145B (Qwen3.8-Flash-Next base)`) with a newer `last_seen`. The threshold
    is update_trending.TRENDING_WINDOW_DAYS (7) — the SAME window the rank uses, so a
    row absent from the trending tables is exactly the row whose capture aged out.
    Additive: this only REPORTS; it never shrinks a row or re-sorts history (rule 3b)."""
    models = store.get("models") or []
    dated = [(m, str(m.get("last_seen") or "")) for m in models]
    newest = max((d for _, d in dated if d), default="")
    if not newest:
        return []
    try:
        newest_dt = datetime.strptime(newest, "%Y-%m-%d").date()
    except ValueError:
        return []
    cutoff = (newest_dt - timedelta(days=update_trending.TRENDING_WINDOW_DAYS)).isoformat()

    def stem(mid: object) -> str:
        s = re.sub(r"[^a-z0-9]+", "-", str(mid or "").lower()).strip("-")
        return re.split(r"-(?:\d+(?:\.\d+)?[bm]|[a-z]+\d+b)", s)[0]

    def blurb(m: dict) -> str:
        return re.sub(r"[^a-z0-9]+", " ", " ".join(
            str(m.get(k) or "") for k in ("id", "name", "full_name")).lower())

    stale: list[dict] = []
    for m, d in dated:
        if not d or d >= cutoff:
            continue
        try:
            lag = (newest_dt - datetime.strptime(d, "%Y-%m-%d").date()).days
        except ValueError:
            continue
        base = stem(m.get("id"))
        if len(base) < 5:
            continue
        needle = base.replace("-", " ")
        siblings = [o for o in models
                    if o is not m and needle in blurb(o)
                    and str(o.get("last_seen") or "") > d]
        if not siblings:
            continue
        best = max(siblings, key=lambda o: str(o.get("last_seen") or ""))
        stale.append({"id": m.get("id"), "last_seen": d, "newest_in_store": newest,
                      "lag_days": lag, "sibling": best.get("id"),
                      "sibling_last_seen": str(best.get("last_seen"))})
    return sorted(stale, key=lambda x: str(x["id"]))


def analyse(store: dict, contract: dict, raw_dir: Path = RAW_DIR,
            refusals: list[dict] | None = None) -> dict:
    """The gap report: per-dimension coverage, free-text-only mentions, and the
    store/maintenance gaps the refresh cannot see."""
    models = store.get("models") or []
    declared_model = contract["model"] | contract["search_model"]
    # issue #1183: a row with no recent capture while a SIBLING on the same base is
    # current is a declared acquisition gap — the pipeline cannot tell "no post exists"
    # from "we stopped finding it" without this signal.
    stale_capture = stale_last_seen(store)
    declared_measurement = contract["measurement"]
    gaps: list[str] = []          # volatile-ish findings, reported but not signatured
    missing: dict[str, list[str]] = {}   # dimension -> model ids with no structured value
    not_applicable: dict[str, list[str]] = {}   # dimension -> ids the dimension cannot apply to
    unstructured: dict[str, list[str]] = {}
    captured: dict[str, list[str]] = {}   # prose only in the CAPTURE, not in the store text
    not_captured: dict[str, list[str]] = {}   # NO captured post states it — a new search is the fix
    untraceable: dict[str, list[str]] = {}    # store prose states it, NO post states it (#470)
    contract_gaps: dict[str, str] = {}
    # (issue #936) rule 2's published placeholders: values MARKED `(est)` are not
    # missing and not prose — they are declared estimates, and a declared estimate is
    # by its own marker the class of value a footprint query (rule 6o) can replace
    # with a measured post. Without this class the acquisition chain never re-asks
    # for them and a projection ships as advice forever.
    declared_estimates = declared_estimate.footprint_estimates(models)

    # The refusal ledger is read FIRST: a capture the ingest seams already refused
    # states nothing for the model it was refused for (#1007), so `captured_text`
    # needs it before the scan classifies any prose.
    refused_rows = load_refusals() if refusals is None else refusals

    # What the search actually brought back, per store id (the record of each real post).
    # One scan for every dimension: this is what tells an ACQUISITION gap from an INGEST gap.
    capture = captured_text(store, raw_dir, refusals=refused_rows)

    # "REFUSED at ingest" is a third class beside those two (issue #888): the search
    # DID capture the figure and a refusal seam (#458/#468/#702/#615) dropped it for a
    # named reason, citing the post. Reporting it as "not stated by any captured post"
    # would send a re-search after posts the pipeline already holds; the ledger names
    # which seam dropped which measurement, so the analysis says so instead.
    refused_at_ingest: dict[str, list[dict]] = {}
    refused_dimensions: dict[str, list[str]] = {}
    for r in refused_rows:
        rid = str(r.get("model") or "unknown")
        refused_at_ingest.setdefault(rid, []).append({
            k: r.get(k) for k in ("utc", "stage", "backend", "engine", "reason", "source_post",
                                  "seen_count")
        })
        dim = update_trending.REFUSAL_STAGE_DIMENSIONS.get(str(r.get("stage") or ""))
        if dim and rid not in refused_dimensions.setdefault(dim, []):
            refused_dimensions[dim].append(rid)

    for dim in DIMENSIONS:
        key = dim["key"]
        if key not in declared_model and key not in declared_measurement:
            contract_gaps[key] = (
                f"`{key}` is not declared in model_contract.json/search_contract.json — "
                f"the value is pruned at ingest, so {dim['label']} cannot be stored")
        applies = dim.get("applies") or _applies_always
        applicable = [m for m in models if applies(m)]
        not_applicable[key] = [m.get("id", "?") for m in models if m not in applicable]
        # Dimensions may narrow the claim with a reader (#1025); `dim_claim` is the ONE
        # reader so the scan and any re-check share it.
        reader = dim_claim(dim)
        ids = [m.get("id", "?") for m in applicable if not _stated(m, key)]
        missing[key] = ids
        text_models = []
        capture_only = []
        uncaptured = []
        untraceable_ids = []
        for m in applicable:
            if _stated(m, key):
                continue
            mid = m.get("id", "?")
            # The model's OWN prose (the store side, unchanged) …
            own = any(reader(m, t) for t in _dim_texts(m, dim))
            # … and the CAPTURED post's prose, which the store may have pruned — the same
            # rule, over the text the search actually recorded. Computed once, because the
            # PAIR decides the class: a sentence a captured post states is an INGEST job,
            # a sentence only the store states is UNTRACEABLE (issue #470).
            post = any(reader(m, t) for t in captured_dim_texts(capture, mid, dim))
            if own and post:
                text_models.append(mid)
            elif post:
                capture_only.append(mid)
            elif own:
                # Stated in the store, stated by NO captured post: there is nothing an
                # ingest job can point the structured value at. Its own class, because
                # reporting it as "prose only, an ingest job" sends triage to work no
                # post can close (§ #470).
                untraceable_ids.append(mid)
            # … and neither: no post we ever captured states this figure at all.
            else:
                uncaptured.append(mid)
        unstructured[key] = text_models
        captured[key] = capture_only
        not_captured[key] = uncaptured
        untraceable[key] = untraceable_ids

    # maintenance gaps the merge/sort cannot report
    as_of = None
    gen = store.get("generated_utc")
    if gen:
        as_of = datetime.strptime(gen, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    cutoff = (as_of - timedelta(days=STALE_DAYS)).date() if as_of else None
    stale = []
    for m in models:
        dates = sorted(str(e.get("date", "")) for e in (m.get("engines") or []))
        if cutoff and (not dates or dates[-1] < cutoff.isoformat()):
            stale.append(m.get("id", "?"))
    thin = [f"{m.get('id', '?')}/{e.get('engine', '?')}"
            for m in models for e in (m.get("engines") or [])
            if not e.get("hardware") or not e.get("quant")]
    estimated = [f"{m.get('id', '?')}/{e.get('engine', '?')}:{e.get('tps')}"
                 for m in models for e in (m.get("engines") or [])
                 if "est" in str(e.get("tps", "")).lower()]
    empty_legs = []
    # Per backend and newest 8-digit run date: files seen and models captured.
    # (issue #856) A leg whose EVERY snapshot of its newest run captured nothing
    # is a collection failure, not a quiet query — see the STARVED LEG rule below.
    leg_runs: dict[str, dict[str, list[int]]] = {}
    for f in sorted(raw_dir.glob("*.json")) if raw_dir.exists() else []:
        d = load(f, {}) or {}
        n_models = len(d.get("models") or [])
        if not n_models:
            empty_legs.append(f.name)
        parts = f.name[:-len(".json")].split("-")
        if len(parts) >= 3 and parts[1].isdigit() and len(parts[1]) == 8:
            agg = leg_runs.setdefault(parts[0], {}).setdefault(parts[1], [0, 0])
            agg[0] += 1
            agg[1] += n_models
    starved_legs = []
    for backend in sorted(leg_runs):
        leg_dates = leg_runs[backend]
        latest = max(leg_dates)
        n_files, n_captured = leg_dates[latest]
        if n_files and n_captured == 0:
            starved_legs.append(f"{backend}@{latest}:{n_files}")

    for key, ids in missing.items():
        if ids:
            un = len(not_captured.get(key, []))
            unt = len(untraceable.get(key, []))
            gaps.append(f"{len(ids)}/{len(models)} models have no structured `{key}` "
                        f"({un} not stated by any captured post — a new search is the only fix; "
                        f"{len(ids) - un - unt} stated in prose only — an ingest job; "
                        + (f"{unt} stated but untraceable — no post behind the figure; " if unt else "")
                        + f"e.g. {', '.join(ids[:5])})")
    for key, ids in unstructured.items():
        if ids:
            gaps.append(f"{len(ids)} model(s) name the value only in free text, not in `{key}`: "
                        f"{', '.join(ids[:5])}")
    for key, ids in untraceable.items():
        if ids:
            gaps.append(f"{len(ids)} model(s) state the value in `{key}`'s free text with NO post "
                        f"behind it (untraceable — a capture job, not an ingest job): "
                        f"{', '.join(ids[:5])}")
    if stale:
        gaps.append(f"{len(stale)} model(s) have no measurement in the last {STALE_DAYS} days: "
                    f"{', '.join(stale[:5])}")
    if thin:
        gaps.append(f"{len(thin)} measurement(s) carry no hardware or no quant: {', '.join(thin[:5])}")
    if estimated:
        gaps.append(f"{len(estimated)} measurement(s) are estimates: {', '.join(estimated[:5])}")
    # (issue #936) its own finding class: a FOOTPRINT value declared `(est)` is not the
    # t/s estimate above — it is a card-table figure the refresh can RE-ASK for.
    n_est_values = sum(len(v) for v in declared_estimates.values())
    if n_est_values:
        gaps.append(f"{n_est_values} declared (est) footprint value(s) across "
                    f"{len(declared_estimates)} field(s) are re-askable — the derived "
                    f"footprint queries (rule 6o) already name these models, so a new "
                    f"search can replace each with a measured post: "
                    f"{', '.join(sorted(e for v in declared_estimates.values() for e in v)[:5])}")
    # Empty raw legs are INFORMATIONAL one by one: a per-query write legitimately
    # captures nothing (the query had no hits). WHOLE-LEG starvation is the defect
    # (issue #856): when EVERY snapshot of a backend's newest run captured 0 models,
    # the leg's queries hit nothing at all — that is a collection failure, it enters
    # the signature, and it files like any other gap.
    informational = []
    if empty_legs:
        informational.append(f"{len(empty_legs)} raw leg(s) captured 0 models "
                             f"(a query with no hits — informational)")
    for s in starved_legs:
        backend, stamp, files = s.split("@")[0], s.split("@")[1].split(":")[0], s.split(":")[-1]
        gaps.append(f"STARVED LEG {backend}: all {files} snapshot(s) of its newest run "
                    f"({stamp}) captured 0 models — every query in that leg hit nothing "
                    f"while other legs captured on the same refresh (issue #856)")

    # signature = what the STORE cannot hold STRUCTURALLY — one entry per DIMENSION, never
    # one per model (issue #472). It used to be per model (`missing:storage_offload:<id>`),
    # so every model the store gained that lacked the key GREW the signature, the filer read
    # that as "the gap set changed", and it filed the SAME dimension again: 12
    # `storage_offload` issues since 2026-10-15, counts 31 → 38 → 39 → 40 → 41 → 42 → 59,
    # each one triaged to refine/close and re-filed the next day. A dimension now files
    # ONCE and stays one issue until it closes — `already_filed()` still refuses a second
    # while one is open, and a NEW dimension still changes the signature and files.
    # The per-model detail (`missing`, `unstructured`) stays in the report and in the issue
    # BODY, so a human still sees which models and how many.
    signature = sorted(
        [f"contract:{k}" for k in contract_gaps]
        # A dimension with nothing missing is NOT a gap: the list carries the key with an
        # EMPTY list once every model states it, and naming it would keep filing it for ever.
        + [f"missing:{k}" for k in missing if missing[k]]
        + [f"unstructured:{k}" for k in unstructured]
        # A starved leg (issue #856) names the BACKEND only — never the run date — so a
        # starvation that continues is one stable entry that files once (the #472 lesson),
        # and `already_filed()` holds it to one open issue until the leg captures again.
        + [f"starved_leg:{s.split('@')[0]}" for s in starved_legs]
        # A refusal at ingest (issue #888) is named at DIMENSION granularity — the same
        # granularity that files at most ONE issue per gap (#472). The first refusal for
        # a dimension changes the signature and files; repeats of the same class do not
        # spam. The identity seams (fabricated engine, misattribution, cross-model copy)
        # share one entry because they are the same work: fix what the capture names.
        + [f"refused:{k}" for k in refused_dimensions if refused_dimensions[k]]
        + (["refused:measurement-identity"]
           if any(str(r.get("stage") or "") in IDENTITY_REFUSAL_STAGES
                  for r in refused_rows) else [])
        # (issue #936) one entry per FIELD that carries a declared estimate — never one
        # per model, for the same #472 reason: the per-model detail lives in the report
        # and the issue BODY, and the signature stays stable while the class persists.
        # issue #1183: ONE class entry (never one per model — the #472 churn lesson);
        # the per-row evidence lives in the report + issue BODY.
        + (["stale_last_seen"] if stale_capture else [])
        + [f"reask_estimate:{k}" for k in declared_estimates if declared_estimates[k]]
    )
    return {
        "as_of": gen,
        "models": len(models),
        "dimensions": {d["key"]: {"label": d["label"], "why": d["why"]} for d in DIMENSIONS},
        "contract_gaps": contract_gaps,
        "missing": missing,
        "not_captured": not_captured,
        # Its own class, deliberately NOT a signature entry: a signature entry files an
        # issue, and an issue for a sentence no post backs would file the same dimension
        # again every refresh (the #472 churn) while only a new CAPTURE can retire it.
        "untraceable": untraceable,
        "captured_prose": captured,
        "not_applicable": not_applicable,
        "unstructured": unstructured,
        # Issue #888: per-model ledger entries of everything a refusal seam dropped,
        # and which ranked dimension each dropped value took away (the stage->dimension
        # map lives in update_trending.REFUSAL_STAGE_DIMENSIONS — rule 6d, one copy).
        "refused_at_ingest": refused_at_ingest,
        "refused_dimensions": refused_dimensions,
        # (issue #936) the re-askable class: field -> model/engine:field=value entries
        # whose value carries the declared-estimate marker.
        "declared_estimates": declared_estimates,
        "maintenance": {"stale": stale, "thin_measurements": thin,
                        "estimated": estimated, "empty_raw_legs": empty_legs,
                        "starved_legs": starved_legs},
        "stale_last_seen": stale_capture,
        "findings": gaps,
        "informational": informational,
        "signature": signature,
    }


def rank_impact(report: dict) -> list[tuple[str, int]]:
    """Gaps ranked by how many models they unblock (a dimension that is missing on
    every model outranks a per-model maintenance item)."""
    ranked = []
    for key, ids in report["missing"].items():
        if ids:
            ranked.append((key, len(ids)))
    for key, ids in report["unstructured"].items():
        if ids:
            ranked.append((f"unstructured:{key}", len(ids)))
    return sorted(ranked, key=lambda kv: (-kv[1], kv[0]))


def _gap_kind(report: dict, key: str) -> str:
    """How many of a dimension's models no captured post states, and how many it does.

    THE point of this change: a ranked gap that reads `66 model(s)` looks like ingest work,
    while measured against the captured snapshots 61 of those models' posts state no such
    figure at all — only a new search can close it. `unstructured:<dim>` entries are prose-only
    mentions by construction, so they are an ingest job one and all.
    """
    dim = key.split(":", 1)[1] if key.startswith("unstructured:") else key
    ids = (report.get("missing") or {}).get(dim) if not key.startswith("unstructured:") else None
    if ids is None:
        prose = len((report.get("unstructured") or {}).get(dim) or [])
        return f" — {prose} stated in prose only (ingest gap)" if prose else ""
    un = len((report.get("not_captured") or {}).get(dim) or [])
    unt = len((report.get("untraceable") or {}).get(dim) or [])
    ingest = len(ids) - un - unt
    parts = []
    if un:
        parts.append(f"{un} not stated by any captured post (acquisition gap)")
    if ingest:
        parts.append(f"{ingest} stated in prose only (ingest gap)")
    if unt:
        # Its own kind, never folded into "ingest": no post states the sentence, so a
        # structured value cannot be attributed to one (#470).
        parts.append(f"{unt} stated but untraceable — no post behind the figure (capture gap)")
    refused_here = list((report.get("refused_dimensions") or {}).get(dim) or [])
    if refused_here:
        # Issue #888: these figures WERE captured and a refusal seam dropped them for a
        # named reason — the ledger names the seam and the post. A re-search is the
        # wrong fix; the capture or the alias is. Named so it is never read as the
        # acquisition/ingest work the other parts describe.
        parts.append(f"{len(refused_here)} refused at ingest — captured then dropped "
                     f"(fix the capture, not the query)")
    return f" — {', '.join(parts)}" if parts else ""


def render(report: dict) -> str:
    lines = [
        "# data-gap analysis",
        "",
        f"- as of: `{report['as_of']}`",
        f"- models: {report['models']}",
        f"- gap signature entries: {len(report['signature'])}",
        "",
        "## Gaps, ranked by models unblocked",
        "",
    ]
    if report.get("baseline_as_of"):
        age = report.get("baseline_age_days")
        when = f"{age} day(s) before this analysis" if age is not None else "age unknown"
        lines.insert(5, f"- baseline: recorded `{report['baseline_as_of']}` ({when})")
    for key, n in rank_impact(report):
        lines.append(f"- **{key}** — {n} model(s)" + _gap_kind(report, key))
    if not report["findings"]:
        lines.append("- none")
    lines += ["", "## Not stated by any captured post (a new search is the only fix)", ""]
    acquisition = {k: v for k, v in (report.get("not_captured") or {}).items() if v}
    for key, ids in sorted(acquisition.items(), key=lambda kv: (-len(kv[1]), kv[0])):
        lines.append(f"- **{key}** — {len(ids)} model(s) no captured post states a figure for: "
                     f"{', '.join(ids[:6])}" + (" …" if len(ids) > 6 else ""))
    if not acquisition:
        lines.append("- none")
    lines += ["", "## Stated in prose only (an ingest job, not a search)", ""]
    ingest = {k: v for k, v in (report.get("unstructured") or {}).items() if v}
    for key, ids in sorted(ingest.items(), key=lambda kv: (-len(kv[1]), kv[0])):
        lines.append(f"- **{key}** — {len(ids)} model(s): " + ", ".join(ids[:6])
                     + (" …" if len(ids) > 6 else ""))
    for key, ids in sorted((report.get("captured_prose") or {}).items()):
        if ids:
            lines.append(f"- **{key}** — {len(ids)} model(s) whose CAPTURED post states it but whose "
                         f"store row does not: " + ", ".join(ids[:6]) + (" …" if len(ids) > 6 else ""))
    if not ingest and not any((report.get("captured_prose") or {}).values()):
        lines.append("- none")
    # The class issue #470 asks for: the store STATES the figure, but no post does, so no
    # ingest change can move it into the structured key without inventing the attribution
    # (`tests/test_data_gap_analysis.py::test_structured_dimensions_trace_to_a_real_post`
    # is the rule it would break). Named as its own job — a CAPTURE job — so nobody reads
    # it as the ingest work the section above describes.
    lines += ["", "## Stated but untraceable (no post behind the figure — a capture job)", ""]
    untraceable = {k: v for k, v in (report.get("untraceable") or {}).items() if v}
    for key, ids in sorted(untraceable.items(), key=lambda kv: (-len(kv[1]), kv[0])):
        lines.append(f"- **{key}** — {len(ids)} model(s) state it in free text and NO captured "
                     f"post does, so there is nothing to attribute the value to: "
                     + ", ".join(ids[:6]) + (" …" if len(ids) > 6 else ""))
    if not untraceable:
        lines.append("- none")
    # Issue #888: the distinction the report exists to make. A "not captured" row for a
    # model whose figure a refusal seam DROPPED sends a re-search after posts already
    # held; the ledger names the seam, the engine and the post, so it is stated here as
    # its own class instead. Bounded per model; the ledger stays complete.
    lines += ["", "## Refused at ingest (captured, then dropped — the ledger names the post)", ""]
    refused_map = report.get("refused_at_ingest") or {}
    shown = 0
    for mid in sorted(refused_map):
        rows = refused_map[mid]
        for r in rows[:4]:
            shown += 1
            lines.append(f"- **{mid}** ({r.get('backend')}, `{r.get('stage')}`) engine "
                         f"{str(r.get('engine'))!r}: {str(r.get('reason'))[:140]}; "
                         f"post {r.get('source_post')}")
        if len(rows) > 4:
            lines.append(f"- **{mid}** — {len(rows) - 4} more refusal(s) recorded in "
                         f"data/refusals.json")
    # Issue #1148: a record is a FINDING and `seen_count` is how many validation passes hit it.
    # The total counts OBSERVATIONS (at least 1 per record), so collapsing a repeat into a
    # counter can never SHRINK a number an earlier report printed (rule 3b).
    def _observations(refusal: dict) -> int:
        try:
            return max(1, int(refusal.get("seen_count") or 1))
        except (TypeError, ValueError):
            return 1

    total_refused = sum(_observations(r) for rows in refused_map.values() for r in rows)
    if total_refused > shown:
        lines.append(f"- … recorded in full in data/refusals.json ({total_refused} total)")
    if not refused_map:
        lines.append("- none (ledger empty or absent)")
    # (issue #936) the re-askable class: rule 2's published placeholders, per model+field.
    lines += ["", "## Declared (est) footprint values (re-askable — a footprint query can replace them)", ""]
    est = {k: v for k, v in (report.get("declared_estimates") or {}).items() if v}
    for key, entries in sorted(est.items(), key=lambda kv: (-len(kv[1]), kv[0])):
        lines.append(f"- **{key}** — {len(entries)} declared estimate(s): "
                     + ", ".join(sorted(entries)[:6]) + (" …" if len(entries) > 6 else ""))
    if not est:
        lines.append("- none")
    lines += ["", "## Dimensions that cannot apply (never counted as missing)", ""]
    na = {k: v for k, v in (report.get("not_applicable") or {}).items() if v}
    for key, ids in sorted(na.items()):
        lines.append(f"- **{key}** — {len(ids)} model(s) cannot have one: {', '.join(ids[:6])}"
                     + (" …" if len(ids) > 6 else ""))
    if not na:
        lines.append("- none")
    lines += ["", "## Contract gaps (the store cannot hold the value)", ""]
    for key, why in report["contract_gaps"].items():
        lines.append(f"- {why}")
    if not report["contract_gaps"]:
        lines.append("- none")
    lines += ["", "## Findings", ""]
    lines += [f"- {f}" for f in report["findings"]] or ["- none"]
    return "\n".join(lines) + "\n"


def changed(report: dict, baseline_path: Path) -> tuple[bool, dict | None]:
    previous = load(baseline_path)
    if previous is None:
        return True, None
    return report["signature"] != previous.get("signature", []), previous


def baseline_info(baseline_path: Path, as_of: str) -> dict | None:
    """The recorded baseline's `as_of` and how many days before this analysis it was written.

    The baseline was written and never read (issue #307): it is the dedup key that decides
    whether a gap set is "new", so a stale one suppresses a filing (`signature unchanged`)
    for gaps that describe a month-old store — and nothing in the output said when it was
    recorded or how old it was.
    """
    previous = load(baseline_path) or {}
    recorded_raw = previous.get("as_of")
    if not recorded_raw:
        return None
    info = {"baseline_as_of": recorded_raw, "baseline_age_days": None}
    try:
        recorded = datetime.strptime(recorded_raw, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
        here = datetime.strptime(as_of, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return info
    info["baseline_age_days"] = (here - recorded).days
    return info


def write_baseline(report: dict, path: Path, judged: dict[str, str] | None = None) -> None:
    """Record the gap signature — and the dimension verdicts already reached (issue #491)."""
    payload: dict = {"as_of": report["as_of"], "signature": report["signature"]}
    if judged:
        payload["judged"] = dict(sorted(judged.items()))
    path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n")


def signature_id(report: dict) -> str:
    """A stable id for the whole gap SET, independent of `as_of`.

    No longer the dedup key: dedup is per signature ENTRY (issue #996), because a
    whole-set hash made ONE volatile entry — a fluctuating `starved_leg` — change the
    hash and re-file every persistent dimension that shared the set (three identical
    `context_tokens` issues in five hours, #981/#991/#994). Kept as a helper for callers
    that ask whether the gap STATE changed as a whole (e.g. tests/test_ingest_refusal_ledger.py).
    """
    return hashlib.sha256("\n".join(report["signature"]).encode()).hexdigest()[:12]


def entry_id(entry: str) -> str:
    """A stable id for ONE signature entry (`missing:context_tokens`, `starved_leg:cpu`, …),
    independent of `as_of`. The per-ENTRY dedup key (issue #996): a filed issue carries one
    marker per entry it claims, and `already_filed()` is consulted per entry, so a refresh
    re-files ONLY the entries with no open issue — the persistent dimensions stay one open
    issue until closed, while a starved leg still files once while starved."""
    return hashlib.sha256(entry.encode()).hexdigest()[:12]


def marker(eid: str) -> str:
    """The invisible marker a filed issue carries for ONE signature entry, searched for on
    the next run. A body carries one of these per entry it claims (issue #996)."""
    return f"<!-- data-gap-signature: {eid} -->"


def already_filed(eid: str) -> tuple[str | None, list[dict]]:
    """The URL of an OPEN issue already carrying this signature ENTRY's marker, or None.

    Per-ENTRY dedup (issue #996): consulted once per signature entry, so an entry that
    already sits behind an open issue is not re-filed alongside the entries that are new.
    The baseline only reaches the repository through the refresh PR, so between filing and
    that merge every run computes "changed" from the same old baseline and would file the
    same issue again (two crons a day can both do it) — and a refresh PR closed without
    merging would re-file it forever. A CLOSED issue does not block: a closed gap-issue
    means the work was done or dropped, so the entry re-appearing later is new information,
    not a duplicate (#157).
    """
    out = subprocess.run(
        ["gh", "issue", "list", "--state", "all", "--label", LABEL,
         "--search", f"{eid} in:body", "--json", "number,state,url,closedAt"],
        text=True, capture_output=True)
    if out.returncode != 0:
        raise SystemExit(f"[data-gaps] gh issue list failed: {out.stderr.strip()}")
    try:
        items = json.loads(out.stdout or "[]")
    except json.JSONDecodeError:
        items = []
    open_url: str | None = None
    closed: list[dict] = []
    for item in items:
        if item.get("state") == "OPEN" and open_url is None:
            open_url = str(item.get("url") or item.get("number"))
        elif item.get("state") == "CLOSED":
            closed.append(item)
    return open_url, closed


def label_exists() -> bool:
    """Does the repo already carry LABEL?"""
    out = subprocess.run(["gh", "label", "list", "--search", LABEL, "--json", "name"],
                         text=True, capture_output=True)
    if out.returncode != 0:
        raise SystemExit(f"[data-gaps] gh label list failed: {out.stderr.strip()}")
    try:
        return LABEL in {str(l.get("name", "")) for l in json.loads(out.stdout or "[]")}
    except json.JSONDecodeError:
        return False


def ensure_label_exists() -> None:
    """Create LABEL when the repo does not have it yet, or fail loudly.

    GitHub IGNORES a label it does not know instead of refusing the create, so a
    filing made before the label exists lands UNLABELLED while `gh issue create`
    still returns 0 — and `gh issue edit --add-label` then refuses it, which is
    the shape measured on master (issue #277, the same shape #161 recorded): the
    filed issue carried nothing, the step was `continue-on-error`, and BOTH bot
    queues stayed empty while every run reported green. Creating the label first
    is what makes the label land instead of being dropped.
    """
    if label_exists():
        return
    out = subprocess.run(["gh", "label", "create", LABEL, "--color", LABEL_COLOR,
                          "--description", LABEL_DESCRIPTION], text=True, capture_output=True)
    if not label_exists():
        why = (out.stderr or out.stdout or "").strip() or f"gh exited {out.returncode} without a message"
        raise SystemExit(
            f"[data-gaps] the repo does not carry `{LABEL}` and it could not be created — the "
            f"bot chain triggers on that label, so every filing would be invisible; failing "
            f"instead of reporting it. gh said: {why}")


def ensure_label(number: str) -> None:
    """Make the filed issue carry LABEL, or fail loudly (issue #161).

    The label is the trigger of the downstream chain: `issue-bot.yml` reacts to
    newly opened issues, its sweep picks open `data-gap-analysis` ones — one
    implementer per issue. Measured: the CLI created the issue and returned 0
    while applying NO label (the label exists and is appliable to that issue), so
    the filing was invisible to both bots and nothing was red.
    """
    def labels() -> set[str]:
        out = subprocess.run(["gh", "issue", "view", number, "--json", "labels"],
                             text=True, capture_output=True)
        if out.returncode != 0:
            raise SystemExit(f"[data-gaps] gh issue view {number} failed: {out.stderr.strip()}")
        try:
            return {str(l.get("name", "")) for l in json.loads(out.stdout or "{}").get("labels", [])}
        except json.JSONDecodeError:
            return set()

    if LABEL in labels():
        return
    # The label must EXIST before an edit can apply it: GitHub ignores a label it
    # does not know, which is how a filing lands unlabelled while `gh` returns 0.
    ensure_label_exists()
    # REST, not `gh issue edit --add-label`: the latter goes through GraphQL
    # `addLabelsToLabelable`, which a host authenticated with the owner PAT cannot
    # call (issue #1764/#1766) — it creates the issue, then crashes before the label
    # lands, leaving a queue-invisible unlabelled finding. `repos/:owner/:repo` is
    # gh's current-repo shorthand, so no explicit repo argument is needed; the REST
    # path works with the same token AND the CI default token.
    edit = subprocess.run(["gh", "api", "-X", "POST",
                           f"repos/:owner/:repo/issues/{number}/labels",
                           "-f", f"labels[]={LABEL}"], text=True, capture_output=True)
    if LABEL not in labels():
        # `gh`'s OWN diagnosis is the actionable half: measured (issue #277), the
        # refusal is `Resource not accessible by personal access token` because the
        # step ran with a PAT that declares no Issues scope. Swallowing it left
        # "the label did not stick" with no cause and no fix.
        why = (edit.stderr or edit.stdout or "").strip() or f"gh exited {edit.returncode} without a message"
        raise SystemExit(
            f"[data-gaps] issue {number} does not carry `{LABEL}` after re-applying it — the "
            f"bot chain triggers on that label, so this filing would be invisible; failing "
            f"instead of reporting it. gh said: {why}")


def issue_body(report: dict, previous: dict | None, entries: list[str] | None = None) -> tuple[str, str]:
    """The issue body and title for a changed gap set — the ONE implementation the filer uses.

    Split out of `file_issue()` so the text a human reads is testable without a `gh` on PATH:
    it names, per ranked gap, whether it is an ACQUISITION gap (no captured post states the
    figure) or an INGEST gap (a post states it, the store holds no structured value).

    `entries` (issue #996) is the set of signature entries THIS issue claims — one marker per
    entry, so `already_filed()` can later be consulted per entry. Defaults to the whole
    signature (every entry), which is exactly what the caller passes when there are no
    pre-existing open issues."""

    added = sorted(set(report["signature"]) - set((previous or {}).get("signature", [])))
    entries = report["signature"] if entries is None else entries
    ranked = rank_impact(report)
    body = [
        "## Goal",
        "",
        "Close the data gaps the refresh acquired but the store does not capture.",
        "Every item below is real data the search sees and the contract drops or",
        "leaves unstructured — never invent a value, and never remove a key",
        "(additive contract changes only; a new key is OPTIONAL, never `required`).",
        "",
        "Each ranked gap says WHICH kind it is: **not stated by any captured post** is an",
        "acquisition gap (the captured snapshots state no such figure for those models, so a",
        "new search is the only fix — the footprint queries in the refresh ask the ranked",
        "models for it), while **stated in prose only** is an ingest job.",
        "",
        "## Ranked gaps",
        "",
    ]
    if report.get("stale_last_seen"):
        body += [
            "## Stale `last_seen` (capture hole)",
            "",
            "These rows have no captured post inside the 7-day trending window while a",
            "sibling built on the SAME base has newer captured evidence. The list is not",
            "dropping them for a ranking bug — the capture is missing. Fix with a targeted",
            "search, never by inventing a value (rule 2); the gap is additive (rule 3b).",
            "",
        ]
        for s in report["stale_last_seen"]:
            body.append(
                f"- `{s['id']}`: last seen {s['last_seen']} ({s['lag_days']}d behind the "
                f"store's newest {s['newest_in_store']}); sibling `{s['sibling']}` seen "
                f"{s['sibling_last_seen']}")
        body.append("")
    body += [f"- **{k}** — {n} model(s)" + _gap_kind(report, k) for k, n in ranked] or ["- none"]
    acquisition = {k: v for k, v in (report.get("not_captured") or {}).items() if v}
    if acquisition:
        body += ["", "## Not stated by any captured post (acquisition gap)", ""]
        body += [f"- **{k}** — {len(ids)} model(s): " + ", ".join(ids[:10])
                 + (" …" if len(ids) > 10 else "")
                 for k, ids in sorted(acquisition.items(), key=lambda kv: (-len(kv[1]), kv[0]))]
    untraceable = {k: v for k, v in (report.get("untraceable") or {}).items() if v}
    if untraceable:
        body += ["", "## Stated but untraceable (a capture job, not an ingest job)", "",
                 "The store's own prose states these figures and NO captured post does, so",
                 "there is no post to attribute the structured value to. Structuring them",
                 "would invent the attribution (`tests/test_data_gap_analysis.py::",
                 "test_structured_dimensions_trace_to_a_real_post`), and deleting the prose",
                 "would break additive-only (rule 3b). What closes them is a SEARCH that",
                 "brings back the post stating the figure — and a prompt that stops writing",
                 "a model-level figure no post supports."]
        body += [f"- **{k}** — {len(ids)} model(s): " + ", ".join(ids[:10])
                 + (" …" if len(ids) > 10 else "")
                 for k, ids in sorted(untraceable.items(), key=lambda kv: (-len(kv[1]), kv[0]))]
    # (issue #936) the re-askable class with the model+field named for each entry —
    # the whole point of filing it: the derived footprint queries (rule 6o) can be
    # aimed at exactly these models and fields on the next refresh.
    est = {k: v for k, v in (report.get("declared_estimates") or {}).items() if v}
    if est:
        body += ["", "## Declared (est) footprint values (re-askable — model+field named)", "",
                 "Each value below carries rule 2's `(est)` marker: a published projection,",
                 "not a measurement. The refresh's derived footprint queries already name",
                 "these trending models for vram/ram/context/weights/offload/engine-build",
                 "figures (rule 6o), so re-ask each named model+field and replace the",
                 "estimate with the measured post — never delete the estimate first",
                 "(additive-only, rule 3b)."]
        body += [f"- **{k}** — {len(entries)} declared estimate(s): "
                 + ", ".join(sorted(entries)[:10]) + (" …" if len(entries) > 10 else "")
                 for k, entries in sorted(est.items(), key=lambda kv: (-len(kv[1]), kv[0]))]
    body += ["", "## Contract gaps", ""]
    body += [f"- {why}" for why in report["contract_gaps"].values()] or ["- none"]
    if added:
        body += ["", "## New since the last analysis", ""] + [f"- `{a}`" for a in added[:40]]
    body += ["", "## Full report", "", "```", render(report).strip(), "```"]
    # The window of the run that FILED this, at the TOP (issue #199): the same block the
    # refresh PR carries, from the same composer — so an issue filed BY a refresh can be
    # told apart from one filed by an earlier run. "" only when there is no run to
    # describe (a local `make data-gap-issue`); a `gh` read that fails raises instead.
    block = refresh_run_block.current_block()
    if block:
        body = [*block.splitlines(), "", *body]
    # Owed rulebook rows (issue #765): when the body this filer composes names an
    # AGENTS.md section AND an identifier a landed row would carry, stamp the
    # registered owed-row marker so `make owed-rows-check` reports the row as
    # outstanding/landed without re-reading the thread. Derived through the ONE
    # derivation (rule 6d) against the live AGENTS.md; nothing stated -> nothing
    # stamped, and the ledger says NO MARKER.
    try:
        agents_path = Path(os.environ.get("TLL_AGENTS_FILE", str(ROOT / "AGENTS.md")))
        agents_text = agents_path.read_text(encoding="utf-8")
    except OSError:
        agents_text = ""
    owed = owed_row_derive.derive_rows("\n".join(body), agents_text)
    if owed:
        body += ["", "## Owed rulebook rows", ""] + [
            f"- **Owed-row:** {bot_markers.owed_row_marker(r['section'], r['needle'])}"
            for r in owed]
    # The marker lets the NEXT run recognise this gap set (issue #157): one marker PER
    # signature entry this issue claims (issue #996), so `already_filed()` can be consulted
    # per entry — a refresh re-files only the entries with no open issue, and a volatile
    # `starved_leg` entry no longer re-claims the persistent dimensions already tracked.
    body += [""] + [marker(entry_id(e)) for e in entries]
    title = (f"data-gap: {ranked[0][0]} ({ranked[0][1]} models)" if ranked else "data-gap: refresh analysis")
    # (issue #1002) the returned body MUST end with a trailing newline: the
    # dedup marker is the body's FINAL line, and a fake-gh `issue create` stub
    # that reads line-by-line (`while read`) drops the last marker line unless
    # the body terminates with a newline. This renderer and those stubs are
    # coupled by that contract — the append below and the stub comments pin it
    # so a change to either side alone cannot silently remake a re-file risk.
    return "\n".join(body) + "\n", title


def file_issue(report: dict, previous: dict | None, entries: list[str] | None = None) -> str:
    """One issue per changed gap set: `issue_body()`'s text, filed with the label the bots read.

    `entries` (issue #996) is the subset of signature entries this issue newly claims. Defaults
    to the whole signature (every entry is new)."""
    text, title = issue_body(report, previous, entries)
    # The label must exist BEFORE the create: GitHub silently ignores an unknown
    # label, so `--label` below would be dropped and the filing would be invisible
    # to both bots while `gh` still exits 0 (issue #277).
    ensure_label_exists()
    out = subprocess.run(
        ["gh", "issue", "create", "--title", f"{title} ({report['as_of']})",
         "--body-file", "-", "--label", LABEL],
        input=text, text=True, capture_output=True)
    if out.returncode != 0:
        raise SystemExit(f"[data-gaps] gh issue create failed: {out.stderr.strip()}")
    url = out.stdout.strip()
    # The label is what the downstream bot chain triggers on; a create that
    # returns 0 without it files an issue nothing will ever implement (#161).
    ensure_label(url.rstrip("/").split("/")[-1])
    return url


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Post-refresh data-gap analysis")
    ap.add_argument("--out", help="write the markdown report here (default stdout)")
    ap.add_argument("--baseline", default=str(DEFAULT_BASELINE))
    ap.add_argument("--issue", action="store_true", help="file ONE issue when the gap set changed")
    ap.add_argument("--check", action="store_true", help="exit 1 when the gap set changed")
    ap.add_argument("--write-baseline", action="store_true",
                    help="record the current gap signature as the baseline (no issue)")
    a = ap.parse_args(argv)

    store = _load_flat_store()
    if store is None:
        print(f"[data-gaps] {STORE} missing", file=sys.stderr)
        return 1
    report = analyse(store, contract_keys())

    baseline_path = Path(a.baseline)
    is_changed, previous = changed(report, baseline_path)
    # WHICH baseline this run compared against, and how old it is (issue #307). A
    # stale baseline suppresses a filing silently ("signature unchanged"), so its age
    # belongs in the report AND in the run log.
    info = baseline_info(baseline_path, report["as_of"])
    if info:
        report.update(info)
        age = info["baseline_age_days"]
        if age is not None and age >= STALE_DAYS:
            report["findings"] = list(report["findings"]) + [
                f"the gap baseline was recorded {age} days ago ({info['baseline_as_of']}) — "
                f"older than {STALE_DAYS} days: an unchanged gap set files nothing, so "
                f"re-record it with `make data-gap-baseline` if the gaps look stale"]
    text = render(report)
    if a.out:
        Path(a.out).write_text(text)
    else:
        print(text)
    if info:
        age = info["baseline_age_days"]
        print(f"[data-gaps] baseline: recorded {info['baseline_as_of']}"
              + (f" ({age} day(s) before this analysis)" if age is not None else " (age unknown)"),
              file=sys.stderr)
        if age is not None and age >= STALE_DAYS:
            print(f"[data-gaps] baseline is STALE ({age} days, threshold {STALE_DAYS}) — "
                  f"an unchanged gap set files nothing; `make data-gap-baseline` re-records it",
                  file=sys.stderr)
    print(f"[data-gaps] signature {'CHANGED' if is_changed else 'unchanged'} "
          f"({len(report['signature'])} entries, {len(rank_impact(report))} ranked gaps)",
          file=sys.stderr)
    refused_map = report.get("refused_at_ingest") or {}
    refused_n = sum(len(v) for v in refused_map.values())
    print(f"[data-gaps] refused at ingest: {refused_n} measurement(s) across "
          f"{len(refused_map)} model(s) (ledger {REFUSALS.name}; issue #888 — these are "
          f"NOT 'never captured')", file=sys.stderr)

    if a.write_baseline:
        write_baseline(report, baseline_path)
        print(f"[data-gaps] baseline written to {baseline_path} ({len(report['signature'])} entries)",
              file=sys.stderr)
    if a.issue and is_changed:
        judged = dict((previous or {}).get("judged") or {})
        # Per-ENTRY dedup (issue #996). The whole-set hash made ONE volatile entry — a
        # fluctuating `starved_leg` — change the signature and re-file every persistent
        # dimension that shared the set (#981/#991/#994). Each entry now carries its OWN
        # marker and `already_filed()` is consulted per entry, so a refresh re-files ONLY
        # the entries with no open issue.
        already: dict[str, tuple[str | None, list[dict]]] = {}
        for entry in report["signature"]:
            already[entry] = already_filed(entry_id(entry))
        # A CLOSED issue carrying an entry's marker is a JUDGEMENT about the dimension it named
        # (issue #491): the triage read the thread and decided the gap is not implementable from
        # the store. Remember when, so the next refresh does not file that dimension again for
        # JUDGED_DAYS. (Per entry now, not per set — a closed starved-leg issue judges nothing
        # about the persistent dimensions.)
        for _e, (_open, _closed) in already.items():
            for item in _closed:
                stamp = str(item.get("closedAt") or "")
                if stamp:
                    judged[dimension_of(_e)] = stamp
        recent = judged_dimensions({"judged": judged}, report["as_of"])
        undecided = [e for e in report["signature"] if dimension_of(e) not in recent]
        # Entries that are genuinely new here — no OPEN issue carries their marker, and their
        # dimension was not recently judged.
        fresh = [e for e in undecided if already[e][0] is None]
        if fresh:
            url = file_issue(report, previous, fresh)
            print(f"[data-gaps] filed {url} ({len(fresh)} new entry(ies))", file=sys.stderr)
            write_baseline(report, baseline_path, judged)
        else:
            # Nothing implements here: every entry is either already behind an open issue
            # (dedup, #157) or was judged inside its window (#491).
            for _e, (_open, _closed) in already.items():
                if _open:
                    print(f"[data-gaps] {_e} already filed: {_open} — no duplicate",
                          file=sys.stderr)
            for dim, stamp in sorted(recent.items()):
                print(f"[data-gaps] {dim}: judged at {stamp} — not re-filing within "
                      f"{JUDGED_DAYS} days (issue #491)", file=sys.stderr)
            write_baseline(report, baseline_path, judged)
    elif a.issue:
        print("[data-gaps] no new gap set — no issue filed", file=sys.stderr)
    if a.check and is_changed:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
