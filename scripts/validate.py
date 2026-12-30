#!/usr/bin/env python3
"""QA validation for the trending-local-llms data store + README.

Runs in CI (on PRs) and locally. Enforces the no-removal guarantee and the
data-quality rules from AGENTS.md:

  1. No model that existed in a previous snapshot may be removed from the
     current store (retention, not deletion), and nothing that existed in that
     snapshot may lose a key, a measurement, a t/s or an engagement counter
     (additive only — AGENTS.md §2).
  2. New models may be added; they must be valid.
  3. Every model has: name, full_name, HF link, license, params, VRAM tier,
     and at least one engine measurement with engine name + t/s + repo link.
  4. Within each backend table, models sort by highest t/s (descending).
  5. Existing models keep their history; a model with a newer measurement
     updates its t/s rather than being replaced/removed.

Exit code 0 = pass, 1 = fail. Prints a report.

Run:  python3 scripts/validate.py [--snapshot-dir data/snapshots]
"""
from __future__ import annotations

import argparse
import itertools
import json
import os
import collections
import re
import socket
import sys
import time
import urllib.error
import urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from hf_id import normalise as normalise_hf  # noqa: E402  (one HF-id definition)
import check_contract_prose as contract_prose  # noqa: E402  (ONE contract<->prose seam, issue #1394)
from env_int import env_float, env_int  # noqa: E402  (empty means missing — issue #487)

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))  # import update_trending helpers
# Allow tests to run the make targets against a small fixture in a temp dir.
_DATA_DIR = Path(os.environ.get("TRENDING_DATA_DIR", str(ROOT / "data")))
DATA = _DATA_DIR / "models.json"
MEASUREMENTS = _DATA_DIR / "measurements.json"
POSTS = _DATA_DIR / "posts.json"
SNAPSHOT_DIR = _DATA_DIR / "snapshots"
README = Path(os.environ.get("TRENDING_README", str(ROOT / "README.md")))
CONTRACT = _DATA_DIR / "model_contract.json"
MODEL_CONTRACT_MD = _DATA_DIR / "MODEL_CONTRACT.md"
MEASUREMENTS_CONTRACT = _DATA_DIR / "measurements_contract.json"
POSTS_CONTRACT = _DATA_DIR / "posts_contract.json"
SEARCH_CONTRACT = _DATA_DIR / "search_contract.json"
RAW_DIR = _DATA_DIR / "raw"

# Text file extensions that must end with a newline
TEXT_EXTS = (".json", ".md", ".yml", ".yaml", ".py", ".toml", ".sh", ".txt", ".cfg")
TEXT_NAMES = ("Makefile",)

FAILURES: list[str] = []


def fail(msg: str) -> None:
    FAILURES.append(msg)
    print(f"  FAIL: {msg}")


def model_ids(store: dict) -> set[str]:
    return {m["id"] for m in store["models"]}


def check_no_duplicates(store: dict) -> None:
    """No duplicate models in data/models.json — by id AND by name."""
    ids = [m.get("id") for m in store["models"]]
    names = [m.get("name") for m in store["models"]]
    dup_ids = {x for x in ids if ids.count(x) > 1}
    dup_names = {x for x in names if names.count(x) > 1}
    if dup_ids:
        fail(f"duplicate model ids in models.json: {sorted(dup_ids)}")
    if dup_names:
        fail(f"duplicate model names in models.json: {sorted(dup_names)}")
    if not dup_ids and not dup_names:
        print(f"  OK: no duplicate models ({len(ids)} unique)")


def _normalize_tps(tps) -> str:
    """Normalize a t/s string for duplicate detection: strip estimate markers
    ((est)/(estimated)) and whitespace, lowercase. So '39.3' and '39.3 (est)'
    are detected as the SAME measurement, while genuine ranges ('67-71') and
    comments ('233 (DFlash spec-decode)') stay distinct."""
    return (tps or "").strip().lower().replace("(est)", "").replace("(estimated)", "").strip()


def check_no_duplicate_engines(store: dict) -> None:
    """Within each model, no duplicate engine row. Two rows are duplicates when
    they share (engine, date, hardware, normalized-tps, quant) — where the tps
    is normalized (est markers + whitespace stripped), so '39.3' and '39.3 (est)'
    count as the same measurement. Different hardware, t/s range, or date is a
    legitimate distinct measurement, NOT a duplicate."""
    bad = 0
    for m in store["models"]:
        seen = {}
        for e in m.get("engines", []):
            key = (e.get("engine"), e.get("date"), e.get("hardware"),
                   _normalize_tps(e.get("tps")), e.get("quant"))
            if key in seen:
                bad += 1
                fail(f"{m.get('id','?')}: duplicate engine row ({e.get('engine')}, {e.get('date')}, {e.get('hardware')}, {e.get('tps')})")
            seen[key] = True
    if not bad:
        print(f"  OK: no duplicate engine rows in any model")


def _hermes_prompt_ok(line: str) -> tuple[bool, str]:
    """Validate a make-recipe `hermes -z "..."` line: the prompt body between the
    -z double-quotes must contain only BACKSLASH-escaped quotes (the JSON `\\"`),
    never an unescaped `"` — an unescaped quote closes the -z string early and
    turns the rest of the prompt into stray args (hermes errors out). The line
    must also END with a `\\` continuation: without it make runs the next recipe
    line (`-m <alias> --yolo`) as a SEPARATE command, so hermes starts with no
    model alias and auto-picks whatever provider key is in the env (HF_TOKEN ->
    Hugging Face 403). This is a dry-run guard: validate the prompt shell string
    BEFORE the hermes LLM call."""
    import re as _re
    line = line.lstrip()
    m = _re.match(r'hermes\s+[^"]*?"(.*)"\s*\\?\s*$', line, _re.DOTALL)
    if not m:
        return False, "no hermes -z \"...\" form"
    if not line.rstrip().endswith("\\"):
        return False, "missing trailing \\ continuation (the -m <alias> line would run as a separate command)"
    body = m.group(1)
    for i, ch in enumerate(body):
        if ch == '"' and not (i > 0 and body[i - 1] == "\\"):
            return False, f"unescaped quote in prompt body at offset {i}"
    return True, ""


def check_hermes_prompts() -> None:
    """Validate every `hermes -z "..."` prompt in the Makefile (the 4 search +
    repair prompts). A prompt whose -z body has an unescaped quote breaks the
    shell command (hermes errors: '... is not a hermes command') and silently
    kills every search. Dry-run the prompt strings before they reach the LLM."""
    import re as _re
    makefile = ROOT / "Makefile"
    if not makefile.exists():
        fail("hermes-prompts: Makefile missing")
        return
    bad = 0
    prompts = 0
    for line in makefile.read_text().splitlines():
        if not _re.match(r"\t?hermes -z", line):
            continue
        prompts += 1
        ok, why = _hermes_prompt_ok(line)
        if not ok:
            bad += 1
            fail(f"hermes-prompts: bad prompt: {why}: {line.strip()[:60]}...")
    if not bad:
        print(f"  OK: all {prompts} hermes -z prompts are valid shell strings (dry-run)")


# A t/s value must be a CLEAN number: optional estimate tilde, a number, an
# optional range, and an optional "(est)" suffix — NOTHING ELSE. Any embedded
# text (comments, "decode", "DFlash spec-decode") is INVALID: t/s is a numeric
# measurement, and the descriptive context belongs in quant/hardware/note, not
# in the tps string. Valid: 39.3, ~50, 67-71, 35.5-43.7, 99.7, 22 (est). Invalid:
# '233 (DFlash spec-decode), 74.9 stock', '~237 decode', '~38 (1 user)',
# 'a few (est)', '52-60 output / 1250 prompt'.
_TPS_CLEAN = re.compile(r"^~?\s?\d+(?:\.\d+)?(?:-\d+(?:\.\d+)?)?(?:\s*\(est\))?$")


def check_tps_shape(store: dict) -> None:
    """Every engine t/s must be a CLEAN numeric value (optional '~', int/float,
    optional range, optional '(est)' suffix) with NO embedded text. Rejects a
    search that wrote a numeric placeholder mixed with prose or comments —
    t/s is a measurement, context belongs in quant/hardware/note."""
    bad = 0
    for m in store["models"]:
        for e in m.get("engines", []):
            t = e.get("tps", "")
            if t and not _TPS_CLEAN.match(t.strip()):
                bad += 1
                fail(f"{m.get('id','?')}: engine '{e.get('engine')}' tps is not a clean number: {t!r}")
    if not bad:
        print("  OK: all engine tps are clean numeric values")


def check_latest_tps(store: dict) -> None:
    """Each model's engine list is ordered newest-date-first, so the README
    (which renders per engine) always surfaces the LATEST trending t/s first,
    never a stale older value."""
    bad = 0
    for m in store["models"]:
        dates = [e.get("date", "") for e in m.get("engines", [])]
        if dates != sorted(dates, reverse=True):
            bad += 1
            fail(f"{m.get('id','?')}: engines not ordered newest-date-first: {dates}")
    if not bad:
        print(f"  OK: all models ordered newest t/s date first (latest trending t/s surfaced)")


def check_engine_kind(store: dict) -> None:
    """Only INFERENCE ENGINES belong in the registry. Fails an entry whose url
    or name is a known non-engine (scripts/engine_registry.NON_ENGINE_REPOS /
    NON_ENGINE_NAMES — e.g. deepseek-ai/deepseek-harness, an agent harness that
    fix-bot registered as a CPU engine on refresh PR #72), and an auto-registered
    entry (auto: true) whose note doesn't cite where it came from."""
    sys.path.insert(0, str(ROOT / "scripts"))
    try:
        import engine_registry as er
    finally:
        sys.path.pop(0)
    bad = 0
    for name, v in store.get("engines", {}).items():
        slug = er.repo_slug(v.get("url", ""))
        if slug in er.NON_ENGINE_REPOS or re.sub(r"[^a-z0-9]", "", name.lower()) in er.NON_ENGINE_NAMES:
            bad += 1
            fail(f"engine-kind: '{name}' ({v.get('url')}) is not an inference engine (harness/app/benchmark) — "
                 f"do not register it; record the runtime the post actually used")
        if v.get("auto") and "Auto-registered" not in (v.get("note") or ""):
            bad += 1
            fail(f"engine-kind: auto-registered '{name}' must cite its source in the note")
    if not bad:
        print(f"  OK: all {len(store.get('engines', {}))} registered engines are inference engines")


def check_engine_aliases(store: dict) -> None:
    """A model's engine_aliases ({posted name: registry name}) must point at a
    registered engine with a known-good repo URL, and NO measurement or
    supported engine on that model may still carry the aliased-away name —
    otherwise the README links the stock engine for a model that needs a fork
    (Bonsai 2 'llama.cpp' figures linked to ggml-org/llama.cpp, which rejects
    its PTQ1_0/PQ2_0 files)."""
    reg = store.get("engines", {})
    bad = 0
    for m in store.get("models", []):
        for src, dst in (m.get("engine_aliases") or {}).items():
            if dst not in reg or not reg[dst].get("url"):
                bad += 1
                fail(f"{m.get('id','?')}: engine alias '{src}' -> '{dst}' is not a registered engine with a url")
            elif KNOWN_ENGINE_URLS.get(dst) and reg[dst]["url"] != KNOWN_ENGINE_URLS[dst]:
                bad += 1
                fail(f"{m.get('id','?')}: alias target '{dst}' url {reg[dst]['url']} != known-good {KNOWN_ENGINE_URLS[dst]}")
            left = [e.get("tps") for e in m.get("engines", []) if e.get("engine") == src]
            if left or src in (m.get("supported_engines") or []):
                bad += 1
                fail(f"{m.get('id','?')}: engine '{src}' should be '{dst}' (engine_aliases) but still appears: {left}")
    if not bad:
        print("  OK: engine aliases resolve to registered forks; no aliased-away engine left")


def check_supported_engines(store: dict) -> None:
    """Every model lists the engines it is supported by (supported_engines),
    and each engine in that list has a measurement in the engines array."""
    for m in store["models"]:
        se = m.get("supported_engines")
        if not se:
            fail(f"{m.get('id','?')}: missing 'supported_engines' list")
            continue
        measured = {e.get("engine") for e in m.get("engines", [])}
        for eng in se:
            if eng not in measured:
                fail(f"{m.get('id','?')}: supported_engine '{eng}' has no measurement in engines")
    print(f"  OK: all {len(store['models'])} models list supported_engines")


def check_no_removal(store: dict, snap_dir: Path) -> None:
    snaps = sorted(snap_dir.glob("trending-*.json"))
    if not snaps:
        print("  (no prior snapshots — nothing to compare for removal)")
        return
    prev = json.loads(snaps[-1].read_text())
    prev_ids = model_ids(prev)
    cur_ids = model_ids(store)
    removed = prev_ids - cur_ids
    if removed:
        fail(f"models removed from previous snapshot {snaps[-1].name}: {sorted(removed)}")
    else:
        print(f"  OK: no models removed (prev {len(prev_ids)} -> cur {len(cur_ids)})")


# --- additive-only: no key / value loss (AGENTS.md §2) -----------------------
#
# `check_no_removal` only compares MODEL IDS. Everything else could disappear
# silently: an optional key (`engagement.seen_posts`, a measurement's
# `hardware`/`quant`), a whole measurement, an engagement counter. The contract
# (additionalProperties: false) catches an UNDECLARED key and a missing
# REQUIRED one, never a dropped optional one — and never a shrunk value.
# This check compares the store against the newest snapshot and fails when
# anything that existed there lost a key, a measurement, a t/s or a counter.

# Lists of objects inside a model row whose entries may legitimately collapse or
# reorder — merge_engines collapses concordant measurements, and placeholder
# posts are rebuilt from the measurements on every sort. Their KEYS are
# therefore compared per model as a union, not per element.
_KEY_UNION_LISTS = ("engines", "seen_posts", "formats")

# Scalar lists inside a model row that may only ever GROW: a backend, a
# supported engine or a format recorded once stays recorded (AGENTS.md §2.3).
_GROW_ONLY_LISTS = ("backends", "supported_engines")

# Engagement counters. Summed per (engine, GPU size): ingest keeps the HIGHER
# value for the same measurement, so a lower total means a figure was lost.
_COUNTERS = ("likes", "comments", "reshares", "views", "interactions")

# Findings printed before the report is summarised (a broken merge can lose
# hundreds of keys at once and the CI log stays readable).
_REPORT_LIMIT = 25


def _missing_key_paths(prev, cur, path=()):
    """Yield the key paths present in the snapshot (`prev`) but gone from `cur`.

    Dicts are walked key by key. A list of objects is compared by the UNION of
    its entries' keys, so collapsing or reordering entries (which the pipeline
    does legitimately) is not reported as loss, while a key that disappeared
    from every entry of that list is.
    """
    if isinstance(prev, dict) and isinstance(cur, dict):
        for key, value in prev.items():
            if key not in cur:
                yield path + (key,)
            else:
                yield from _missing_key_paths(value, cur[key], path + (key,))
    elif (isinstance(prev, list) and isinstance(cur, list) and prev and isinstance(prev[0], dict)
          and path and path[-1] in _KEY_UNION_LISTS):
        before = set().union(*[set(e) for e in prev if isinstance(e, dict)])
        after = set().union(*[set(e) for e in cur if isinstance(e, dict)]) if cur else set()
        for key in sorted(before - after):
            yield path + (key,)


def _by_engine_size(measurements: list) -> dict:
    """Group measurements by (engine, GPU size).

    The GPU SIZE — not the full hardware string — is the group key, so a
    reworded hardware string ('RTX 4090' -> 'RTX 4090 24GB') is not a loss, and
    a rewritten quant is not either.
    """
    import update_trending as ut

    out: dict = {}
    for e in measurements:
        out.setdefault((e.get("engine", ""), ut._gpu_size(e.get("hardware", ""))), []).append(e)
    return out


def check_no_value_loss(store: dict, snap_dir: Path) -> None:
    """No key, measurement, t/s or counter that existed in the newest snapshot
    may be lost from the store. Additive only: keys may be ADDED, never removed
    or narrowed (AGENTS.md §2; the contract versioning rule in §6b)."""
    import update_trending as ut

    snaps = sorted(snap_dir.glob("trending-*.json"))
    if not snaps:
        print("  (no prior snapshots — nothing to compare for value loss)")
        return
    prev = json.loads(snaps[-1].read_text())
    snap_name = snaps[-1].name
    by_id = {m.get("id"): m for m in store["models"]}
    findings: list[str] = []

    for pm in prev.get("models", []):
        model_id = pm.get("id")
        cm = by_id.get(model_id)
        if cm is None:
            continue  # a removed model is check_no_removal's failure, not ours

        for path in _missing_key_paths(pm, cm):
            findings.append(f"{model_id}: key '{'.'.join(str(p) for p in path)}' present in {snap_name} is gone")

        for field in _GROW_ONLY_LISTS:
            lost = [x for x in pm.get(field, []) if x not in (cm.get(field) or [])]
            if lost:
                findings.append(f"{model_id}: {field} lost {lost}")

        before = _by_engine_size(pm.get("engines", []))
        after = _by_engine_size(cm.get("engines", []))
        for key in sorted(before, key=str):
            engine, size = key
            label = f"{engine} on {size or 'unspecified hardware'}"
            if key not in after:
                findings.append(f"{model_id}: measurement {label} ({len(before[key])} in {snap_name}) is gone")
                continue
            best_before = max(ut._tps_core(e.get("tps")) for e in before[key])
            best_after = max(ut._tps_core(e.get("tps")) for e in after[key])
            if best_after < best_before:
                findings.append(f"{model_id}: {label} t/s lowered {best_before} -> {best_after}")
            for counter in _COUNTERS:
                was = sum(e.get(counter, 0) for e in before[key])
                now = sum(e.get(counter, 0) for e in after[key])
                if now < was:
                    findings.append(f"{model_id}: {label} {counter} lowered {was} -> {now}")

    if not findings:
        print(f"  OK: additive-only — no key/value loss vs {snap_name} ({len(store['models'])} models)")
        return

    for f in findings[:_REPORT_LIMIT]:
        fail(f)
    if len(findings) > _REPORT_LIMIT:
        fail(f"... and {len(findings) - _REPORT_LIMIT} more key/value losses vs {snap_name}")


def check_model_fields(store: dict) -> None:
    for m in store["models"]:
        for field in ("id", "name", "full_name", "hf", "license", "params", "vram_tier", "vram_min"):
            if not m.get(field):
                fail(f"{m.get('id','?')}: missing field '{field}'")
        if not m.get("engines"):
            fail(f"{m.get('id','?')}: no engine measurements")
            continue
        for e in m["engines"]:
            if not e.get("engine"):
                fail(f"{m.get('id','?')}: engine measurement missing engine name")
            if not e.get("tps"):
                fail(f"{m.get('id','?')}: engine '{e.get('engine')}' missing t/s")
            # engine must have a repo link in the engine registry
            eng = store["engines"].get(e["engine"], {})
            if not eng.get("url"):
                fail(f"{m.get('id','?')}: engine '{e.get('engine')}' has no repo url in engines registry")
        # formats must be {name, hf} objects with per-format HF links, and vram_min required
        if m.get("formats"):
            if isinstance(m["formats"][0], str):
                fail(f"{m.get('id','?')}: formats must be '{{name, hf}}' objects (per-format HF link), got strings")
                continue  # don't iterate strings (would crash on .get)
            for f in m["formats"]:
                if not f.get("name") or not f.get("hf"):
                    fail(f"{m.get('id','?')}: format entry missing name or hf link")


def check_contract_prose() -> None:
    """The prose companion of the schema must agree with it (issue #1394).

    Delegates every verdict to `scripts/check_contract_prose.py` — the ONE seam
    (rule 6d) — so the validator's `docs` stage and the standalone CLI read the
    same rows against the same schema. An undecidable read is a failure here, not
    a vacuous pass.
    """
    found = contract_prose.check(MODEL_CONTRACT_MD.parent, CONTRACT, MODEL_CONTRACT_MD)
    if found:
        for line in found:
            fail(f"contract-prose: {line}")
        return
    print(f"  OK: MODEL_CONTRACT.md agrees with model_contract.json "
          f"({len(contract_prose.model_items(json.loads(CONTRACT.read_text())))} properties)")


def check_schema(store: dict) -> None:
    """Validate data/models.json against data/model_contract.json (JSON Schema).
    This is the single machine-checkable definition of the model contract."""
    try:
        import jsonschema  # noqa: F401
    except ImportError:
        fail("schema: 'jsonschema' is not installed — run `pip install jsonschema` (CI installs it)")
        return
    if not CONTRACT.exists():
        fail("data/model_contract.json missing")
        return
    schema = json.loads(CONTRACT.read_text())
    try:
        jsonschema.validate(instance=store, schema=schema)
    except jsonschema.ValidationError as e:
        fail(f"schema: {e.message} (at {list(e.absolute_path or [])})")
    else:
        print(f"  OK: models.json conforms to model_contract.json ({len(store['models'])} models)")


def check_measurements_contract() -> None:
    """Validate data/measurements.json against data/measurements_contract.json.
    Each measurement row is {engine, tps, hardware, quant, date, source_post,
    [footprint…]} — NO engagement counters (those live in posts.json). Absent
    file = additive slice not generated (a temp-dir fixture), not a failure."""
    try:
        import jsonschema  # noqa: F401
    except ImportError:
        fail("measurements-contract: 'jsonschema' is not installed")
        return
    if not MEASUREMENTS.exists():
        print("  (no data/measurements.json — additive slice not yet generated)")
        return
    if not MEASUREMENTS_CONTRACT.exists():
        fail("data/measurements_contract.json missing")
        return
    data = json.loads(MEASUREMENTS.read_text())
    schema = json.loads(MEASUREMENTS_CONTRACT.read_text())
    try:
        jsonschema.validate(instance=data, schema=schema)
    except jsonschema.ValidationError as e:
        fail(f"measurements-contract: {e.message} (at {list(e.absolute_path or [])})")
    else:
        print(f"  OK: measurements.json conforms to measurements_contract.json "
              f"({sum(len(v) for v in data.values())} measurement rows)")


def check_posts_contract() -> None:
    """Validate data/posts.json against data/posts_contract.json. Keyed by
    source_post URL -> {date, likes, comments, reshares, views, interactions}.
    Absent file = additive slice not generated (a temp-dir fixture), not a
    failure."""
    try:
        import jsonschema  # noqa: F401
    except ImportError:
        fail("posts-contract: 'jsonschema' is not installed")
        return
    if not POSTS.exists():
        print("  (no data/posts.json — additive slice not yet generated)")
        return
    if not POSTS_CONTRACT.exists():
        fail("data/posts_contract.json missing")
        return
    data = json.loads(POSTS.read_text())
    schema = json.loads(POSTS_CONTRACT.read_text())
    try:
        jsonschema.validate(instance=data, schema=schema)
    except jsonschema.ValidationError as e:
        fail(f"posts-contract: {e.message} (at {list(e.absolute_path or [])})")
    else:
        print(f"  OK: posts.json conforms to posts_contract.json ({len(data)} posts)")


def check_split_flatten(store: dict) -> None:
    """Prove the normalised split is lossless: the shipped data/measurements.json
    and data/posts.json must be exactly split_store(flat models.json), and
    flatten() of those files must reconstruct the same inline store. This is the
    #689 flatten-equality guard (the #463/#525 loss class): a split that drops a
    measurement row or shrinks a footprint reddens the PR here, while the flat
    store stays the canonical thing every existing reader keeps using."""
    import update_trending as ut
    if not (MEASUREMENTS.exists() and POSTS.exists()):
        print("  (no split store files — additive slice not yet generated)")
        return
    shipped_measurements = json.loads(MEASUREMENTS.read_text())
    shipped_posts = json.loads(POSTS.read_text())
    expected_catalog, expected_measurements, expected_posts = ut.split_store(store)

    problems = []
    if shipped_measurements != expected_measurements:
        problems.append("data/measurements.json does not match split_store(models.json)")
    if shipped_posts != expected_posts:
        problems.append("data/posts.json does not match split_store(models.json)")

    # flatten() of the SHIPPED files must rebuild the same measurement rows
    flat = ut.flatten_store(expected_catalog, shipped_measurements, shipped_posts)
    by_id = {m["id"]: m for m in store["models"]}
    found = total = 0
    for m in flat["models"]:
        cur = by_id.get(m["id"])
        if cur is None:
            continue
        old_rows = {ut._measurement_identity(e) for e in cur.get("engines", [])}
        new_rows = {ut._measurement_identity(e) for e in m.get("engines", [])}
        total += len(old_rows)
        dropped = old_rows - new_rows
        if dropped:
            problems.append(f"model {m['id']} lost measurements {sorted(dropped)[:3]}")
        else:
            found += len(old_rows)

    import collections
    old_posts = collections.defaultdict(lambda: collections.defaultdict(int))
    for m in store["models"]:
        for e in m.get("engines", []):
            sp = e.get("source_post", "")
            for c in ("likes", "comments", "reshares", "views", "interactions"):
                old_posts[sp][c] += int(e.get(c) or 0)
    new_posts = collections.defaultdict(int)
    for m in flat["models"]:
        for e in m.get("engines", []):
            sp = e.get("source_post", "")
            for c in ("likes", "comments", "reshares", "views", "interactions"):
                new_posts[sp] += int(e.get(c) or 0)
    shrunk = [sp for sp in old_posts
              if any(new_posts[sp] < old_posts[sp][c] for c in ("likes", "comments", "reshares", "views", "interactions"))]
    if shrunk:
        problems.append(f"engagement shrunk for posts {sorted(shrunk)[:3]}")

    if problems:
        for p in problems:
            fail(f"split-flatten: {p}")
    else:
        print(f"  OK: split files == split_store(models.json) ({found}/{total} measurements, counters preserved)")


def check_search_contract() -> None:
    """Validate every data/raw/*.json (Firecrawl per-search snapshot) against
    data/search_contract.json. Catches a search that dropped required fields
    BEFORE it aggregates into models.json — so no silent data loss."""
    try:
        import jsonschema  # noqa: F401
    except ImportError:
        fail("search-contract: 'jsonschema' is not installed — run `pip install jsonschema` (CI installs it)")
        return
    if not SEARCH_CONTRACT.exists():
        fail("data/search_contract.json missing")
        return
    schema = json.loads(SEARCH_CONTRACT.read_text())
    if not RAW_DIR.exists():
        print("  (no data/raw snapshots yet)")
        return
    raws = sorted(RAW_DIR.glob("*.json"))
    if not raws:
        print("  (no data/raw snapshots yet)")
        return
    bad = 0
    for p in raws:
        try:
            data = json.loads(p.read_text())
            jsonschema.validate(instance=data, schema=schema)
        except jsonschema.ValidationError as e:
            bad += 1
            fail(f"search {p.name}: {e.message} (at {list(e.absolute_path or [])})")
        except Exception as e:  # noqa: BLE001
            bad += 1
            fail(f"search {p.name}: {e}")
    if not bad:
        print(f"  OK: all {len(raws)} search snapshots conform to search_contract.json")


def check_measurement_alias_map(store: dict, raw_dir: Path | None = None) -> None:
    """The attribution exception mapping is DATA (issue #652), so it must be CHECKED:
    every `measurement_model_aliases` counterpart on a row must be a model id IN the
    store. A dangling counterpart is a silent no-op at ingest — the exception names
    a model that does not exist, the measurement is still refused, and nothing says
    so. That is the exact class rule 3b exists to prevent, so this gate fails.

    Issue #884: the search contract declares the SAME key, so a raw search snapshot
    may RECORD an exception instead of only refusing one — and a dangling counterpart
    must be caught where it appears. When `raw_dir` is given (the pipeline passes the
    real `data/raw`; a test passes a fixture directory — the #877 seam shape, never a
    stand-in for the check), every raw model item carrying the key is validated
    against the store too, and a refusal names BOTH sides: the snapshot file and its
    raw model, the dangling counterpart, and the store it must resolve in.
    `raw_dir=None` is the store-only mode the #652 tests lock — it never reads the
    repository's own raw files behind a fixture store."""
    ids = {str(m.get("id") or "").lower() for m in store.get("models", [])}
    by_id = {str(m.get("id") or "").lower(): m for m in store.get("models", [])}
    bad = 0
    seen = 0
    for m in store.get("models", []):
        aliases = m.get("measurement_model_aliases") or []
        if not isinstance(aliases, list):
            bad += 1
            fail(f"{m.get('id','?')}: measurement_model_aliases is not a list")
            continue
        for mid in aliases:
            seen += 1
            if str(mid or "").strip().lower() not in ids:
                bad += 1
                fail(f"{m.get('id','?')}: measurement_model_aliases counterpart "
                     f"'{mid}' is not a model id in the store (dangling exception)")
            else:
                # issue #1207: a counterpart whose declared params identity DIFFERS is a
                # different model size — never a measurement alias. ONE implementation
                # (rule 6d): the same reason the ingest merge REFUSES at write time. The
                # shipped store's historical pairs are LOAD-BEARING (they justify cross-row
                # measurements awaiting owner rulings, #1210) — report them, never red every
                # PR for history an agent cannot repair (the #650/#458/#459 precedent). The
                # hard write-time refusal is the ingest merge; this is the visible ledger.
                import update_trending as ut
                other = by_id.get(str(mid).strip().lower())
                reason = ut.cross_identity_alias_reason(m, other) if other else None
                if reason:
                    print(f"  REPORT: {m.get('id','?')}: cross-identity alias '{mid}' "
                          f"needs owner review (issues #1207/#1210) — {reason}")
    if raw_dir is not None and raw_dir.exists():
        for p in sorted(raw_dir.glob("*.json")):
            try:
                data = json.loads(p.read_text())
            except Exception as e:  # noqa: BLE001
                # the search stage owns snapshot parse errors; this gate reads
                # only the alias key and must not crash on a malformed file
                fail(f"{p.name}: cannot parse to check measurement_model_aliases: {e}")
                bad += 1
                continue
            for m in data.get("models", []):
                aliases = m.get("measurement_model_aliases") or []
                if not isinstance(aliases, list):
                    bad += 1
                    fail(f"{p.name}: model '{m.get('id', m.get('name', '?'))}': "
                         "measurement_model_aliases is not a list")
                    continue
                for mid in aliases:
                    seen += 1
                    if str(mid or "").strip().lower() not in ids:
                        bad += 1
                        fail(f"{p.name}: model '{m.get('id', m.get('name', '?'))}': "
                             f"measurement_model_aliases counterpart '{mid}' is not a "
                             "model id in data/models.json — a captured exception must "
                             "name a stored model on BOTH sides (issue #884)")
    if not bad:
        print(f"  OK: measurement alias map resolves ({seen} documented counterpart(s))")


def check_raw_mapping(store: dict) -> None:
    """Verify every data/raw/*.json search model maps to a known position in
    data/models.json — by id, then name, then hf (cross-store priority) — or is
    an explicitly new model. This proves the raw search data is mappable to the
    right place, so nothing lands in the wrong position or silently duplicates.
    Mirrors resolve_model_mapping() in update_trending.py."""
    import update_trending as ut
    if not RAW_DIR.exists():
        print("  (no data/raw snapshots yet)")
        return
    raws = sorted(RAW_DIR.glob("*.json"))
    if not raws:
        print("  (no data/raw snapshots yet)")
        return
    ok = 0
    for p in raws:
        data = json.loads(p.read_text())
        for m in data.get("models", []):
            res = ut.resolve_model_mapping(m, store)
            rid = (m.get("id") or "").lower()
            if res["status"] == "existing":
                ok += 1
            else:
                # legitimately new — id must not collide with an existing id
                if rid and any(rid == (sm.get("id") or "").lower() for sm in store["models"]):
                    fail(f"{p.name}: model '{m.get('name')}' id '{rid}' collides with an existing id but didn't map")
                else:
                    ok += 1  # new model, fine
    print(f"  OK: {ok} raw search models mapped/verified against models.json ({len(raws)} raw files)")


def check_newline_terminators() -> None:
    """Enforce that every tracked text file ends with a newline terminator."""
    import subprocess

    try:
        out = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True, check=True).stdout
        tracked = [ln for ln in out.splitlines() if ln.strip()]
    except Exception as e:  # noqa: BLE001
        print(f"  (could not list tracked files: {e})")
        return

    bad = []
    for rel in tracked:
        p = ROOT / rel
        if not p.is_file():
            continue
        name = p.name
        if not (p.suffix in TEXT_EXTS or name in TEXT_NAMES):
            continue
        data = p.read_bytes()
        if not data:
            continue
        if not data.endswith(b"\n"):
            bad.append(rel)
    if bad:
        for b in sorted(bad):
            fail(f"missing trailing newline: {b}")
    else:
        print(f"  OK: all {len(tracked)} tracked files end with a newline")


def _ut():
    """scripts/update_trending.py — the ONE source of BACKENDS / BACKEND_LABEL /
    measurement_backend, so the validator can never disagree with the renderer
    about which backend tables exist (a hard-coded CUDA/Metal/CPU list here
    silently skipped any new backend table, e.g. ROCm)."""
    sys.path.insert(0, str(ROOT / "scripts"))
    try:
        import update_trending as ut
    finally:
        sys.path.pop(0)
    return ut


def backend_headings() -> list[tuple[str, str]]:
    """[(backend, emoji)] for every README backend table, in BACKENDS order."""
    ut = _ut()
    return [(b, ut.BACKEND_LABEL[b][0]) for b in ut.BACKENDS]


def check_backend_sort(store: dict) -> None:
    """Verify each README backend table is sorted by highest t/s descending.
    Parses the rendered tables (the store itself is sorted by engagement for
    the most-loved list; the backend tables are the t/s-sorted view). Every
    backend in update_trending.BACKENDS (CUDA, Metal, CPU, ROCm) must have its
    table — a missing one fails."""
    if not README.exists():
        fail("README.md missing")
        return
    text = README.read_text()
    # Each backend table: header line "# <emoji> <title>" then a markdown table.
    # Find the table under each backend heading.
    lines = text.split("\n")
    for backend, emoji in backend_headings():
        # find the backend heading, then take only the markdown table block
        # that immediately follows it (stop at the first non-table line).
        start = next((i for i, ln in enumerate(lines) if ln.startswith(f"# {emoji}")), None)
        if start is None:
            fail(f"README missing {backend} backend table")
            continue
        rows = []
        peak_col = None
        for ln in lines[start + 1:]:
            if not ln.strip():
                continue  # skip blank lines between heading and table
            if not ln.startswith("|"):
                break  # end of the table block
            if "---" in ln:
                continue
            cells = [c.strip() for c in _split_row(ln)]
            if cells and cells[0] == "Model":
                # Current layout has a dedicated numeric 'Peak t/s' column: read
                # it BY HEADER NAME, so hardware text in the measurements cell
                # ('RTX 5090') can never be read as t/s.
                peak_col = cells.index("Peak t/s") if "Peak t/s" in cells else None
                continue
            if peak_col is not None and peak_col < len(cells):
                nums = [float(x) for x in re.findall(r"\d+(?:\.\d+)?", cells[peak_col])]
                if nums:
                    rows.append(max(nums))
                continue
            # Legacy layout: only the LAST cell holds t/s figures. Parsing the
            # whole row picks up Params ("125B"->125) and VRAM ("12GB"->12).
            cell = cells[-1] if cells else ""
            # The last cell is "engine tps (YYYY-MM-DD); engine tps (date); ...".
            # Strip the embedded dates FIRST so the YEAR (2026) is not counted as
            # t/s, then take the max tps WITHOUT any <1000 bound — a legitimate
            # 1000+ t/s (e.g. spec-decode 1250) must count.
            # Drop markdown link TARGETS first: an engine repo URL carries
            # digits (github.com/Niko1221/Strata -> 1221 read as t/s, which
            # flagged a correctly-sorted refresh PR as unsorted).
            cell = re.sub(r"\]\([^)]*\)", "]", cell)
            no_dates = re.sub(r"\(\d{4}-\d{2}-\d{2}\)", "", cell)
            nums = [float(x) for x in re.findall(r"(\d+\.?\d*)", no_dates)]
            if nums:
                rows.append(max(nums))
        if rows != sorted(rows, reverse=True):
            fail(f"{backend} README table not sorted by t/s descending: {rows}")
        else:
            print(f"  OK: {backend} README table sorted by t/s desc ({len(rows)} rows)")


def _split_row(line: str) -> list[str]:
    """Split a markdown table row on unescaped pipes."""
    return re.split(r"(?<!\\)\|", line.strip().strip("|"))


def _readme_sections(text: str) -> dict[str, list[str]]:
    """Map each top-level backend heading / the most-loved heading to the table
    rows that follow it."""
    sections: dict[str, list[str]] = {}
    heads = {f"# {emoji}": b for b, emoji in backend_headings()}
    cur = None
    for ln in text.split("\n"):
        head = next((h for h in heads if ln.startswith(h)), None)
        if head:
            cur = heads[head]
        elif ln.startswith("## ❤️"):
            cur = "loved"
        elif ln.startswith("#"):
            cur = None
        elif cur and ln.startswith("|") and "---" not in ln:
            sections.setdefault(cur, []).append(ln)
    return sections


def check_readme_measurements(store: dict) -> None:
    """Every engine measurement appears in ITS OWN backend table (the one
    update_trending.measurement_backend assigns), in its model's row, with its
    engine name and its exact t/s in bold — and the most-loved row shows the
    true best t/s for each backend. A substring check ('50' anywhere in the
    README) let a measurement rendered in the wrong table, or dropped, pass."""
    if not README.exists():
        fail("README.md missing")
        return
    sys.path.insert(0, str(ROOT / "scripts"))
    try:
        import update_trending as ut
    finally:
        sys.path.pop(0)
    sec = _readme_sections(README.read_text())
    bad = 0

    def row_for(rows: list[str], name: str) -> str:
        return next((r for r in rows if f"**{name}**" in _split_row(r)[0]), "")

    for m in store["models"]:
        for e in m.get("engines", []):
            b = ut.measurement_backend(e, store.get("engines", {}))
            row = row_for(sec.get(b, []), m["name"])
            if not row:
                bad += 1
                fail(f"readme-measurements: {m['name']} has a {b} measurement but no row in the {b} table")
                continue
            if f"**{e.get('tps')}**" not in row or e.get("engine", "") not in row:
                bad += 1
                fail(f"readme-measurements: {m['name']} {e.get('engine')} {e.get('tps')} t/s missing from its {b} row")
        loved = row_for(sec.get("loved", []), m["name"])
        if not loved:
            bad += 1
            fail(f"readme-measurements: {m['name']} missing from the most-loved table")
            continue
        cells = _split_row(loved)
        # most-loved columns: Model | Status | Trend | <one per BACKENDS> | VRAM | Why
        for idx, b in enumerate(ut.BACKENDS, start=3):
            same = [e for e in m.get("engines", []) if ut.measurement_backend(e, store.get("engines", {})) == b]
            # The figure a card owner reads must be an explicit decode measurement
            # on in-scope hardware (<= 48 GB consumer/workstation, Apple, CPU),
            # exactly what render_readme publishes (issue #1978).
            best = ut.best_measurement([
                e for e in same if ut.in_scope(e) and ut.is_decode_measurement(e)
            ])
            cell = cells[idx].strip() if idx < len(cells) else ""
            want = f"**{best['tps']}**" if best else "—"
            if not cell.startswith(want):
                bad += 1
                fail(f"readme-measurements: most-loved {b} cell for {m['name']} should start with {want!r}, got {cell[:40]!r}")
        # VRAM column: the LEAST VRAM the model needs, with its evidence — never
        # the coarse vram_tier string (it disagreed with vram_min for 20 of 46
        # models, issue #337).
        need, _ev = ut.vram_need(m)
        vcell = cells[-2].strip() if len(cells) >= 2 else ""
        if need == "unknown":
            if "not stated" not in vcell:
                bad += 1
                fail(f"readme-measurements: most-loved VRAM cell for {m['name']} should say 'not stated', got {vcell[:40]!r}")
        elif not vcell.startswith(f"**{need}**"):
            bad += 1
            fail(f"readme-measurements: most-loved VRAM cell for {m['name']} should start with **{need}** "
                 f"(least needed to run), got {vcell[:40]!r}")
    if not bad:
        print("  OK: every measurement is in its own backend row; most-loved shows the best in-scope decode figure per backend and the least VRAM needed")


def _card_section(text: str) -> str:
    """The `## 🖥️ Pick your card` section body (issues #337)."""
    lines = text.split("\n")
    start = next((i for i, ln in enumerate(lines) if ln.startswith("## 🖥️")), None)
    if start is None:
        return ""
    out = []
    for ln in lines[start + 1:]:
        if ln.startswith("## "):
            break
        out.append(ln)
    return "\n".join(out)


def check_card_tables(store: dict) -> None:
    """The card-fit view: "I have N GB — what fits?" (issue #337).

    The section must exist with one block per tier and an anchor index, every
    model the ONE fit function (`update_trending.tier_rows`) places in a tier must
    be listed there, the rows must be sorted by t/s descending, and a
    `weights-only` row must never be presented as a proven fit. A model silently
    dropped from a tier — or a tier that renders as "nothing fits" while the store
    has evidence for it — fails here.
    """
    if not README.exists():
        fail("README.md missing")
        return
    ut = _ut()
    reg = store.get("engines", {})
    sec = _card_section(README.read_text())
    if not sec:
        fail("card-fit: README has no '## 🖥️ Pick your card' section")
        return
    bad = 0
    for t in ut.CARD_TIERS_GB + ut.HIGH_TIERS_GB:
        if f"[{t} GB](#{t}-gb)" not in sec:
            bad += 1
            fail(f"card-fit: the anchor index does not link the {t} GB tier")
    blocks: dict[int, list[str]] = {}
    cur = None
    for ln in sec.split("\n"):
        if ln.startswith("### "):
            try:
                cur = int(ln[4:].strip().split()[0])
            except (ValueError, IndexError):
                cur = None
        elif cur and ln.startswith("|") and "---" not in ln and not ln.startswith("| Model"):
            blocks.setdefault(cur, []).append(ln)
    # The card ladder and the ABOVE-48-GB ladder (issue #572) are two different
    # questions over the same evidence, so each tier is compared with ITS OWN
    # function: a >48 GB row is never validated against the card rule.
    tiers = [(t, ut.tier_rows, ut.tier_measurements, "card") for t in ut.CARD_TIERS_GB]
    tiers += [(t, ut.high_tier_rows, ut.high_tier_measurements, "above-48") for t in ut.HIGH_TIERS_GB]
    for t, rows_fn, meas_fn, kind in tiers:
        expected = rows_fn(store["models"], t, reg)
        rows = blocks.get(t, [])
        if not expected:
            # An empty tier is legitimate ONLY as a loud collection-gap line.
            if "collection gap" not in sec.split(f"### {t} GB")[-1].split("### ")[0]:
                bad += 1
                fail(f"card-fit[{kind}]: {t} GB has no evidence in the store and the README does not say so as a collection gap")
            continue
        got = []
        for r in rows:
            cells = _split_row(r)
            m = re.search(r"\*\*(.+?)\*\*", cells[0] if cells else "")
            tps = cells[1].strip() if len(cells) > 1 else ""
            got.append((m.group(1) if m else "", tps))
            if len(cells) >= 5 and not (cells[4].strip().startswith("ran on") or "weights-only" in cells[4]):
                bad += 1
                fail(f"card-fit[{kind}]: {t} GB row for {got[-1][0]} carries no evidence tag: {cells[4][:40]!r}")
        want = [(row[1]["name"], ut._fmt_num(row[0])) for row in expected]
        if got != want:
            bad += 1
            fail(f"card-fit[{kind}]: {t} GB rows differ from the store's evidence. readme={got[:4]} store={want[:4]}")
        nums = [ut._tps_core(c[1]) for c in got]
        if nums != sorted(nums, reverse=True):
            bad += 1
            fail(f"card-fit[{kind}]: {t} GB rows are not sorted by t/s descending: {nums[:6]}")
    if not bad:
        placed = sum(1 for m in store["models"]
                     if any(ut.tier_measurements(m, t, reg) for t in ut.CARD_TIERS_GB))
        n_meas = sum(len(m.get("engines", [])) for m in store["models"])
        with_fp = sum(1 for m in store["models"] for e in m.get("engines", []) if e.get("weight_gb"))
        print(f"  OK: card-fit section lists every model with evidence in each of the "
              f"{len(ut.CARD_TIERS_GB)} card tiers and the {len(ut.HIGH_TIERS_GB)} above-48-GB "
              f"tiers, sorted, evidence-tagged")
        # REPORT ONLY (never fails here): how much of the store can answer the
        # question at all. A thin low end is a data gap for the searches to close,
        # reported in every validate run instead of being invisible (issue #337).
        high_placed = sum(1 for m in store["models"]
                          if any(ut.high_tier_measurements(m, t, reg) for t in ut.HIGH_TIERS_GB))
        print(f"  above-48-GB coverage (report only): {high_placed} model(s) have evidence of needing "
              f"more than {ut.MAX_SCOPE_VRAM_GB} GB — the ladder is only as good as the weight footprints "
              f"the search captures")
        print(f"  card-fit coverage (report only): {placed}/{len(store['models'])} models have card evidence; "
              f"{with_fp}/{n_meas} measurements carry their own weight_gb (a footprint per run); "
              + " · ".join(f"{t} GB: {len(ut.tier_rows(store['models'], t, reg))}"
                           for t in ut.CARD_TIERS_GB))


def _trending_card_section(text: str) -> str:
    """The `## 🔥 Trending for your card` section body (issue #349)."""
    lines = text.split("\n")
    start = next((i for i, ln in enumerate(lines) if ln.startswith("## 🔥 Trending for your card")), None)
    if start is None:
        return ""
    out = []
    for ln in lines[start + 1:]:
        if ln.startswith("## "):
            break
        out.append(ln)
    return "\n".join(out)


def check_card_trending(store: dict) -> None:
    """Validate the all-model VRAM decode comparison (issue #1984).

    The first card section must contain every model with card evidence, ordered
    by the best explicit decode t/s that ran on hardware fitting the tier.  Each
    model's cell must show the same numbered, distinct-engine leaders derived from
    the store.  The tier-local trend score remains checked separately.
    """
    if not README.exists():
        fail("README.md missing")
        return
    ut = _ut()
    reg = store.get("engines", {})
    models = ut.sort_models(json.loads(json.dumps(store.get("models", []))), ut.snapshot_as_of(store))
    text = README.read_text()
    sec = _trending_card_section(text)
    if not sec:
        fail("trending-for-your-card: README has no '## 🔥 Trending for your card' section")
        return
    most = next((i for i, ln in enumerate(text.split("\n")) if ln.startswith("## ❤️ Most loved")), None)
    here = next((i for i, ln in enumerate(text.split("\n")) if ln.startswith("## 🔥 Trending for your card")), None)
    bad = 0
    if most is not None and here is not None and here > most:
        bad += 1
        fail("trending-for-your-card: the section must come ABOVE the most-loved ('No limit') list")
    heads = [int(m.group(1)) for m in re.finditer(r"^### Up to (\d+) GB", sec, re.M)]
    if heads != list(ut.CARD_TIERS_GB):
        bad += 1
        fail(f"trending-for-your-card: tier headings are {heads}, expected {list(ut.CARD_TIERS_GB)} (low end first)")
    for t in ut.CARD_TIERS_GB:
        if f"(#up-to-{t}-gb)" not in sec:
            bad += 1
            fail(f"trending-for-your-card: the selector does not link the {t} GB tier")
    for t in ut.CARD_TIERS_GB:
        block = sec.split(f"### Up to {t} GB", 1)[-1].split("### ", 1)[0]
        expected = ut.tier_comparison_rows(models, t, reg)
        if not expected:
            if "collection gap" not in block:
                bad += 1
                fail(f"trending-for-your-card: {t} GB has no card evidence and does not say so as a collection gap")
            continue
        got = []
        for row in (ln for ln in block.split("\n")
                    if ln.startswith("|") and "---" not in ln and not ln.startswith("| Model")):
            cells = _split_row(row)
            name = re.search(r"\*\*(.+?)\*\*", cells[0] if cells else "")
            trend = re.search(r"\*\*([\d.]+)\*\*", cells[1] if len(cells) > 1 else "")
            speed = re.search(r"speed \+([\d.]+) \(([\d.]+) t/s", cells[1] if len(cells) > 1 else "")
            got.append((
                name.group(1) if name else "",
                float(trend.group(1)) if trend else None,
                float(speed.group(1)) if speed else None,
                float(speed.group(2)) if speed else None,
                cells,
            ))
        if [g[0] for g in got] != [r[1]["name"] for r in expected]:
            bad += 1
            fail(f"trending-for-your-card: {t} GB rows differ from the all-model decode comparison. "
                 f"readme={[g[0] for g in got][:4]} store={[r[1]['name'] for r in expected][:4]}")
            continue
        for got_row, expected_row in zip(got, expected):
            _name, shown_score, shown_bonus, shown_tps, cells = got_row
            score, m, best, _evidence, leaders = expected_row
            if shown_score is None or abs(shown_score - score) > 0.05:
                bad += 1
                fail(f"trending-for-your-card: {t} GB row for {m['name']} shows trend {shown_score}, "
                     f"the tier-local score is {score}")
            want_tps = ut._tps_core(best.get("tps")) if best else None
            _score, want_bonus, _trend_best = ut.tier_trend(m, t, reg)
            if want_bonus <= 0:
                if shown_tps is not None or shown_bonus is not None:
                    bad += 1
                    fail(f"trending-for-your-card: {t} GB row for {m['name']} assigns a decode speed without a tier-local trend")
            elif (shown_tps is None or shown_bonus is None or
                  abs(shown_tps - want_tps) > 0.01 or abs(shown_bonus - want_bonus) > 0.01):
                bad += 1
                fail(f"trending-for-your-card: {t} GB speed term for {m['name']} is {shown_tps} t/s, "
                     f"the fastest eligible decode measurement is {want_tps} t/s")
            speed_parts = cells[2].split("<br>") if len(cells) > 2 else []
            if len(leaders):
                if len(speed_parts) != len(leaders):
                    bad += 1
                    fail(f"trending-for-your-card: {t} GB row for {m['name']} has {len(speed_parts)} engine entries, expected {len(leaders)}")
                for rank, (part, fit_e) in enumerate(zip(speed_parts, leaders), 1):
                    if (not part.lstrip().startswith(f"{rank}. ") or fit_e.get("engine", "") not in part
                            or f"**{fit_e['tps']}**" not in part):
                        bad += 1
                        fail(f"trending-for-your-card: {t} GB row for {m['name']} engine entry {rank} differs from the store")
            elif any(re.match(r"\s*\d+\.\s", part) for part in speed_parts):
                bad += 1
                fail(f"trending-for-your-card: {t} GB row for {m['name']} has engine entries without an eligible decode run")
    if not bad:
        print(f"  OK: 'Trending for your card' lists every card-evidence model in {len(ut.CARD_TIERS_GB)} tiers, "
              "sorted by decode t/s with up to five distinct engines per model")


#: The capacity categories `data/MODEL_CONTRACT.md` documents, plus `CPU` for a run with no
#: GPU. NOT an enum in the contract: narrowing `vram_tier` to one would reject the store as
#: it is (rule 3b), which is why this is a vocabulary report, not a gate (issue #341).
VRAM_TIER_CATEGORIES = ("8GB", "12GB", "16GB", "24GB", "32GB", "48GB")


def check_vram_tier_vocabulary(store: dict) -> None:
    """REPORT ONLY (issue #341): the `vram_tier` vocabulary the store actually uses.

    `vram_tier` is a bare string in the contract, and the crawl writes what a post says, so
    one category arrives spelled several ways (`48` and `48GB`), `CPU` is not a capacity at
    all, and `9GB`/`18GB` are measurements rather than categories. This prints the
    distribution and the two defect shapes — a competable spelling, and a value outside the
    documented set — and never fails: the answer is a contract decision (issue #343), not a
    red build.
    """
    counts = collections.Counter((m.get("vram_tier") or "(none)") for m in store.get("models", []))
    bare = sorted(v for v in counts if re.fullmatch(r"\d+(?:\.\d+)?", str(v)))
    outside = sorted(v for v in counts
                     if v != "(none)" and v != "CPU" and v not in VRAM_TIER_CATEGORIES
                     and not re.fullmatch(r"\d+(?:\.\d+)?", str(v)))
    print("  vram_tier (report only): "
          + ", ".join(f"{v}×{n}" for v, n in counts.most_common()))
    if bare:
        print(f"  vram_tier: {len(bare)} value(s) carry no unit ({', '.join(bare)}) — "
              f"a bare number is one spelling of NNGB")
    if outside:
        print(f"  vram_tier: {len(outside)} value(s) outside the documented categories "
              f"({', '.join(outside)}) — report only, see #341/#343")


def check_card_gap_report(store: dict) -> None:
    """REPORT ONLY (issue #342): name the models with no card-tier row, and why.

    The tier tables place a model only where there is evidence, so the models that are
    absent are invisible — and a model nobody measured on a card looks the same as one no
    card can run. Splitting the two reasons is what lets a data PR act: one of them is ours
    to close with a search, the other is not a gap at all.
    """
    import update_trending as ut

    reg = store.get("engines", {})
    missing = [m for m in store["models"] if ut.card_gap_reason(m, reg)]
    unified = [m["name"] for m in missing if ut.card_gap_reason(m, reg) == "unified memory / CPU-only"]
    no_card = [m["name"] for m in missing if ut.card_gap_reason(m, reg) == "no card figure collected"]
    print(f"  card gaps (report only): {len(missing)}/{len(store['models'])} models have no "
          f"card-tier row — {len(unified)} unified memory / CPU-only (their tables are Metal/CPU), "
          f"{len(no_card)} with no card figure collected (a data gap for the searches)")
    if no_card:
        shown = ", ".join(no_card[:12]) + (" …" if len(no_card) > 12 else "")
        print(f"  no card figure collected: {shown}")


def check_vram_min_vocabulary(store: dict) -> None:
    """REPORT ONLY (issue #431): the `vram_min` values that are prose, not a capacity.

    `vram_min` is a free string and the crawl writes what the post says, so a split
    requirement ("32GB GPU + system RAM") or a CPU marker lives next to plain `8GB`. The
    renderer now names the split instead of publishing its first number; this prints the
    values a human may want to structure, and never fails.
    """
    import update_trending as ut

    prose = sorted({str(m.get("vram_min")) for m in store.get("models", [])
                    if m.get("vram_min") and ut._gb_value(m.get("vram_min")) is not None
                    and not re.fullmatch(r"\s*\d+(?:\.\d+)?\s*GB\s*", str(m.get("vram_min")), re.I)
                    and not re.fullmatch(r"\s*\d+(?:\.\d+)?\s*", str(m.get("vram_min")))})
    if prose:
        print(f"  vram_min (report only): {len(prose)} prose value(s) — "
              + " · ".join(p[:60] for p in prose))


def check_vram_tier_audit(store: dict, as_of: "date | None" = None) -> None:
    """REPORT ONLY (issue #1902): the per-VRAM-tier completeness + freshness audit.

    The owner directive of 2026-12-10 asks that every VRAM tier answer what a card
    needs in RAM and weight — and that the tier tables cannot silently rot (#1234's
    class: a row whose capture aged out while the row itself stayed, rule 3). This
    prints, per `vram_tier` value, the four gap classes the issue names: rows with no
    measured RAM floor (`system_ram_min`), rows with no weight (`weight_gb`), rows
    whose newest capture (`last_seen`) is older than the retention window
    (`data_gap_analysis.STALE_DAYS`), and the rows whose tier is `not stated`. It
    never fails: filling a gap is a data-collection act (rule 2 — never invent), and
    the report — re-run by every `make validate`, including the refresh pipeline's
    aggregate job — is what keeps the gaps visible instead of silent.
    """
    import data_gap_analysis as gaps

    as_of_d = as_of if as_of is not None else date.today()
    cutoff = (as_of_d - timedelta(days=gaps.STALE_DAYS)).isoformat()
    tiers: dict[str, list[dict]] = {}
    for m in store.get("models", []):
        tiers.setdefault(str(m.get("vram_tier") or "(none)"), []).append(m)
    print(f"  vram-tier audit (report only, issue #1902): {len(store.get('models', []))} model "
          f"rows across {len(tiers)} tier value(s); as of {as_of_d.isoformat()}, capture cutoff "
          f"{cutoff} ({gaps.STALE_DAYS}-day retention):")
    for tier in sorted(tiers):
        rows = tiers[tier]
        no_ram = [str(m.get("id", "?")) for m in rows if not m.get("system_ram_min")]
        no_weight = [str(m.get("id", "?")) for m in rows if not m.get("weight_gb")]
        stale = [str(m.get("id", "?")) for m in rows
                 if m.get("last_seen") and str(m["last_seen"]) < cutoff]
        print(f"    {tier}: {len(rows)} row(s) — no RAM floor: {len(no_ram)}, "
              f"no weight: {len(no_weight)}, capture older than {gaps.STALE_DAYS}d: {len(stale)}")
        if no_ram:
            print(f"      no RAM floor: {', '.join(no_ram[:10])}" + (" …" if len(no_ram) > 10 else ""))
        if stale:
            print(f"      stale capture: {', '.join(stale[:10])}" + (" …" if len(stale) > 10 else ""))
    tot_ram = sum(1 for m in store.get("models", []) if not m.get("system_ram_min"))
    tot_weight = sum(1 for m in store.get("models", []) if not m.get("weight_gb"))
    tot_stale = sum(1 for m in store.get("models", [])
                    if m.get("last_seen") and str(m["last_seen"]) < cutoff)
    unstated = sum(len(v) for k, v in tiers.items() if k in ("not stated", "(none)"))
    print(f"    TOTAL: no RAM floor: {tot_ram}, no weight: {tot_weight}, "
          f"capture older than {gaps.STALE_DAYS}d: {tot_stale}, tier not stated: {unstated}")


def check_quant_tag_coverage(store: dict) -> None:
    """REPORT ONLY (issue #1901): how many measurement rows carry a canonical
    quant tag the store can filter/rank by. The `quant` field is free-text
    prose the source post wrote; `update_trending.canonical_quant_tag` derives
    a canonical family token from its LEADING known token — the post's own text,
    never invented or guessed (rule 2). Derived on the fly, never stored:
    `split_store` rewrites measurements.json on every write, so a persisted
    derived field must ride the write path (a separate reviewed change). Rows
    whose prose leads with a weight, a context window or a model name are
    honestly 'unextracted', never misattributed."""
    ut = _ut()
    rows = 0
    tagged = 0
    for m in store.get("models", []):
        for e in m.get("engines", []):
            rows += 1
            if ut.canonical_quant_tag(e.get("quant")):
                tagged += 1
    pct = (100.0 * tagged / rows) if rows else 0.0
    print(f"  quant-tag coverage (report only, issue #1901): {tagged} of {rows} "
          f"measurement rows canonicalize to a known quant token ({pct:.0f}%); "
          f"the rest are unextracted prose, never misattributed (rule 2)")


def check_backends_cover_measurements(store: dict) -> None:
    """Every backend a model has a measurement on is listed in its `backends`
    (the README table it renders in must be one the model claims). Catches an
    existing model that gained an AMD figure on ingest but kept backends
    without 'ROCm' — ingest/normalize now sync it (update_trending.sync_backends)."""
    ut = _ut()
    reg = store.get("engines", {})
    bad = 0
    for m in store.get("models", []):
        missing = [b for b in ut.measured_backends(m, reg) if b not in (m.get("backends") or [])]
        if missing:
            bad += 1
            fail(f"backends: {m.get('id')} has {', '.join(missing)} measurement(s) but backends={m.get('backends')}")
    if not bad:
        print("  OK: every model's backends cover the backends its measurements render in")


def _as_of(store: dict) -> datetime:
    gen = store.get("generated_utc", "")
    try:
        return datetime.strptime(gen, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except ValueError:
        return datetime.now(timezone.utc)


def check_readme_engine_links(store: dict) -> None:
    """Every engine linked in README.md points at that engine's registry URL,
    and every registry URL for a known engine is its known-good repo. Guards
    the Bonsai 2 case (a figure linked to stock llama.cpp instead of the
    PrismML fork) and any renderer change that links the wrong repo."""
    if not README.exists():
        fail("README.md missing")
        return
    reg = store.get("engines", {})
    bad = 0
    for name, url in re.findall(r"\[([^\]]+)\]\((https?://[^)]+)\)", README.read_text()):
        if name in reg and reg[name].get("url") != url:
            bad += 1
            fail(f"readme-engine-links: [{name}] links {url}, registry says {reg[name].get('url')}")
    for name, v in reg.items():
        if KNOWN_ENGINE_URLS.get(name) and v.get("url") != KNOWN_ENGINE_URLS[name]:
            bad += 1
            fail(f"readme-engine-links: registry {name} url {v.get('url')} != known-good {KNOWN_ENGINE_URLS[name]}")
    if not bad:
        print("  OK: every README engine link matches the registry and the known-good repo")


SCHEDULED_BOT_PIPELINES = (
    "issue-bot.yml", "issue-review-bot.yml", "queued-alarm.yml",
    "refresh-bot.yml", "architecture-bot.yml", "pr-health.yml",
    "bot-health.yml", "code-review-bot.yml",
)
_HOURLY_CADENCE = re.compile(r"hourly|per hour|every hour|each hour|\ban hour", re.IGNORECASE)
_OTHER_WEEKDAY = re.compile(r"\bMonday\b|\bTuesday\b|\bThursday\b|\bFriday\b|\bSaturday\b|\bSunday\b")
_CRON_EXPR = re.compile(r"\b\d{1,2} (?:\d{1,2}|\*) \* \* \d\b")


def check_readme_bot_cadence(store: dict) -> None:
    """Generated README prose must not claim a bot cadence the pipeline no
    longer has (issue #863): every scheduled pipeline runs once a week, on
    Wednesday (tests/test_workflows.py pins the crons), so a line naming a
    scheduled pipeline that says 'hourly'/'per hour' or names another weekday
    is drift. A cron expression quoted on such a line must be one the named
    workflow actually carries — a number with no workflow behind it is as
    wrong as a wrong day. Deterministic; report-only nowhere: it FAILS."""
    if not README.exists():
        fail("README.md missing")
        return
    crons: dict[str, list[str]] = {}
    for name in SCHEDULED_BOT_PIPELINES:
        wf = ROOT / ".github" / "workflows" / name
        if wf.exists():
            crons[name] = re.findall(r'cron:\s*"([^"]+)"', wf.read_text(encoding="utf-8"))
    bad = 0
    for i, line in enumerate(README.read_text(encoding="utf-8").splitlines(), 1):
        named = [n for n in SCHEDULED_BOT_PIPELINES if n in line]
        if not named:
            continue
        if _HOURLY_CADENCE.search(line):
            bad += 1
            fail(f"readme-bot-cadence: README.md:{i} claims an hourly cadence for "
                 f"{', '.join(named)} — every scheduled pipeline runs once a week, on Wednesday")
        for day in _OTHER_WEEKDAY.findall(line):
            bad += 1
            fail(f"readme-bot-cadence: README.md:{i} claims {day} for "
                 f"{', '.join(named)} — the pinned cadence is weekly on Wednesday")
        for quoted in _CRON_EXPR.findall(line):
            want = [c for n in named for c in crons.get(n, [])]
            if want and quoted not in want:
                bad += 1
                fail(f"readme-bot-cadence: README.md:{i} quotes cron '{quoted}' "
                     f"for {', '.join(named)} — that workflow schedules {want}")
    if not bad:
        print("  readme bot cadence: every scheduled pipeline's cadence matches the pinned weekly-Wednesday crons")


def check_readme_ranking(store: dict) -> None:
    """The most-loved table must be in EXACTLY the trend order the store sorts
    to (band -> trend_score -> posts_7d -> local decode t/s -> name, as of
    the newest stored data date), and each Trend cell must show that model's
    trend_score and post count. Catches a renderer that orders by something else,
    a hand reorder, or a displayed score that isn't the one used to rank."""
    if not README.exists():
        fail("README.md missing")
        return
    sys.path.insert(0, str(ROOT / "scripts"))
    try:
        import update_trending as ut
    finally:
        sys.path.pop(0)
    models = ut.sort_models(json.loads(json.dumps(store.get("models", []))), ut.snapshot_as_of(store))
    rows = [r for r in _readme_sections(README.read_text()).get("loved", [])
            if not _split_row(r)[0].strip().startswith("Model")]
    names = [re.sub(r"^\[\*\*(.*?)\*\*\].*$", r"\1", _split_row(r)[0].strip()) for r in rows]
    want = [m["name"] for m in models]
    bad = 0
    if names != want:
        bad += 1
        fail(f"readme-ranking: most-loved order {names} != trend order {want}")
    for m, r in zip(models, rows):
        cells = _split_row(r)
        cell = cells[2].strip() if len(cells) > 2 else ""
        eng = m.get("engagement", {})
        score = f"**{ut._fmt_num(eng.get('trend_score', 0))}**"
        posts = eng.get("posts_7d", 0)
        if not cell.startswith(score) or (posts and f"{posts} post" not in cell):
            bad += 1
            fail(f"readme-ranking: {m['name']} Trend cell should show {score} and {posts} post(s), got {cell[:60]!r}")
    if not bad:
        print(f"  OK: most-loved table is in trend order; {len(rows)} Trend cells match the store")


def post_signal_coverage(models: list[dict]) -> tuple[int, int, int, int]:
    """(measurements, with a real …/status/<id> source_post, with any engagement count,
    with a positive views count).

    The views count (issue #873): a capture mapped by guess stores `views: 0` beside real
    likes, and 41% of the store did exactly that. Views drive `score_7d` the most, so the
    coverage of it is what makes a counter-mapping regression visible.
    """
    sys.path.insert(0, str(ROOT / "scripts"))
    try:
        import update_trending as ut
    finally:
        sys.path.pop(0)
    total = real = counted = viewed = 0
    for m in models:
        for e in m.get("engines", []):
            total += 1
            real += bool(ut._is_post_url(e.get("source_post", "")))
            counted += any(int(float(e.get(k) or 0)) > 0 for k in ("likes", "comments", "reshares", "views"))
            viewed += int(float(e.get("views") or 0)) > 0
    return total, real, counted, viewed


def fabricated_post_signal(models: list[dict]) -> list[tuple[str, str, str, str]]:
    """Measurements that claim engagement counts from a source_post that identifies no post.

    A count (likes/comments/reshares/views) is a measurement OF a post. When the row's
    `source_post` is a placeholder — a bare mirror link, a profile page, nothing — the
    count cannot be traced to the post it claims, so `score_7d` is inflated by a figure
    nobody can open. That is the "reports the placeholder instead of accepting it" half
    of the tech-debt issue: a placeholder with NO counts is a legitimately low-signal
    historical row and stays a warning; a placeholder that CLAIMS signal is a failure.
    """
    sys.path.insert(0, str(ROOT / "scripts"))
    try:
        import update_trending as ut
    finally:
        sys.path.pop(0)
    out: list[tuple[str, str, str, str]] = []
    for m in models:
        for e in m.get("engines", []):
            why = ut.fabricated_post_signal_reason(e)
            if why:
                out.append((str(m.get("name") or m.get("id") or "?"),
                            str(e.get("engine") or "?"), str(e.get("tps") or "?"),
                            why))
    return out


def misattributed_measurements(models: list[dict]) -> list[tuple[str, str, str, str, str]]:
    """Measurements whose own text names a DIFFERENT model than the row they sit on.

    The detection has exactly ONE implementation — `update_trending.
    misattributed_measurement_reason`, which the ingest refusal also calls (rule 6d) —
    so the validator's report and the ingest seam can never disagree. The scan is
    REPORT ONLY on purpose: the shipped store holds one row written before the ingest
    refusal (`qwen-3.6-27b`, whose `quant` reads "Qwen 3.5 35B ..."), and reding every
    PR for history it cannot repair is what #458/#459 refused to do. The ingest seam
    stops new ones; this line keeps the historical one visible.
    """
    sys.path.insert(0, str(ROOT / "scripts"))
    try:
        import update_trending as ut
    finally:
        sys.path.pop(0)
    out: list[tuple[str, str, str, str, str]] = []
    for m in models:
        for e in m.get("engines", []):
            why = ut.misattributed_measurement_reason(e, m, {"models": models})
            if why:
                out.append((str(m.get("name") or m.get("id") or "?"),
                            str(e.get("engine") or "?"), str(e.get("tps") or "?"),
                            str(e.get("source_post") or "?"), why))
    return out


def check_measurement_attribution(store: dict) -> None:
    """REPORT ONLY (never fails): a measurement whose text names another model."""
    mis = misattributed_measurements(store.get("models", []))
    if not mis:
        print("  OK: measurement-attribution scan: every measurement's text names its own row")
        return
    print(f"  WARN: measurement-attribution scan: {len(mis)} measurement(s) name a DIFFERENT "
          f"model than the row they are stored on — a misplaced figure (ingest now refuses "
          f"these; this is the history it cannot repair)")
    for name, engine, tps, post, why in mis[:10]:
        print(f"    - {name}: {engine} {tps} t/s — {why}; post {post}")
    if len(mis) > 10:
        print(f"    ... and {len(mis) - 10} more")


def weight_gb_contradiction_hits(store: dict) -> list[tuple]:
    """(model_id, engine, tps, weight_gb, model_footprint, source_post) of every measurement
    whose stated `weight_gb` contradicts its model's OWN footprint by more than
    `WEIGHTS_CONTRADICTION_FACTOR`. Report-only; the ingest refusal (#615) prevents new ones, so
    a hit here is a regression the store already carries — loud, never silent (issue #615)."""
    import update_trending as _ut  # one implementation of _gb_value / the factor (rule 6d)
    hits: list[tuple] = []
    for m in store.get("models", []):
        model_level = _ut._gb_value(m.get("weight_gb"))
        if not model_level or model_level <= 0:
            continue
        mid = m.get("id") or m.get("name") or "?"
        for e in m.get("engines", []):
            stated = _ut._gb_value(e.get("weight_gb"))
            if not stated or stated <= 0:
                continue
            ratio = max(stated, model_level) / min(stated, model_level)
            if ratio > _ut.WEIGHTS_CONTRADICTION_FACTOR:
                hits.append((mid, e.get("engine"), e.get("tps"), e.get("weight_gb"),
                             m.get("weight_gb"), e.get("source_post") or "unknown"))
    return hits


def check_weight_gb_contradictions(store: dict) -> None:
    """REPORT ONLY (never fails): a measurement whose stated weight cannot belong to its model.

    The write-time refusal (#615) drops a contradictory measurement at ingest, so any row that
    carries one is a shipped regression this scan names — the same report-only shape as the
    #459 duplicate-run and #531 source-post-readback scans: history is not reded for what it
    cannot repair, but a regression is never silent.
    """
    import update_trending as _ut  # noqa: F401  (kept for the one-implementation comment)
    hits = weight_gb_contradiction_hits(store)
    if not hits:
        print("  OK: weight-gb scan: no measurement contradicts its model's own footprint")
        return
    print(f"  WARN: weight-gb scan: {len(hits)} measurement(s) carry a weight that contradicts "
          f"their model's OWN footprint — ingest now refuses these; a hit here is shipped data "
          f"that cannot belong (issue #615)")
    for mid, engine, tps, wg, mf, post in hits[:10]:
        print(f"    - {mid}: {engine} {tps} t/s — stated {wg!r} vs model footprint {mf!r}; post {post}")
    if len(hits) > 10:
        print(f"    ... and {len(hits) - 10} more")



def check_untraceable_figures(store: dict) -> None:
    """A stated figure with no post behind it: FAIL the unattributable, REPORT the history.

    A requirement figure (context window, weight footprint, system RAM, storage offload,
    engine build) written into a model's own `why`/`quant`/`hardware` prose has no
    structured home AND no post of its own: the measurement's `source_post` is where a
    figure's attribution lives, so a model-level sentence no post states can never be moved
    into `context_tokens`/`weight_gb` without inventing the attribution that
    `tests/test_data_gap_analysis.py::test_structured_dimensions_trace_to_a_real_post`
    forbids (issue #470).

    Two halves, because history and new data are not the same thing:

    * **FAIL** — the prose states a figure while NO measurement on the row cites a real
      `…/status/<id>` post. Nothing on the row can ever attribute it, so it must never be
      written; the shipped store holds none, which is what makes this a gate rather than a
      standing red.
    * **REPORT** — the prose states a figure and at least one real post exists on the row,
      but no CAPTURED post states it. That is the untraceable class `make data-gaps` lists
      (a capture job, never an ingest one); it is history the store cannot repair without
      breaking additive-only (rule 3b), so it is reported, never failed.

    The classification has ONE implementation — `data_gap_analysis.unattributed_figures` /
    `stated_untraceable` (rule 6d) — so the CI line and the filed report cannot disagree.
    """
    sys.path.insert(0, str(ROOT / "scripts"))
    try:
        import data_gap_analysis as gaps
    finally:
        sys.path.pop(0)
    for key, ids in sorted(gaps.unattributed_figures(store).items()):
        for mid in ids:
            fail(f"untraceable figure: `{mid}` states `{key}` in its free text while NO "
                 f"measurement cites a real …/status/<id> post — a model-level figure no post "
                 f"supports cannot be structured; put the figure on the measurement whose post "
                 f"states it")
    untraceable = {k: v for k, v in gaps.stated_untraceable(store).items() if v}
    if not untraceable:
        print("  OK: untraceable-figure scan: every stated figure has a captured post behind it")
        return
    total = sum(len(v) for v in untraceable.values())
    print(f"  WARN: untraceable-figure scan: {total} model(s) state a requirement figure that NO "
          f"captured post states — a capture job, not an ingest one (listed by `make data-gaps`)")
    for key, ids in sorted(untraceable.items(), key=lambda kv: (-len(kv[1]), kv[0])):
        print(f"    - {key}: " + ", ".join(ids[:6]) + (" …" if len(ids) > 6 else ""))


def check_post_signal(store: dict) -> None:
    """Coverage report — and a FAILURE for a fabricated signal.

    It reports how much of the engagement ranking rests on real per-post data: a
    measurement whose source_post is a placeholder or that carries no counts scores the
    minimum 1 in score_7d, so low coverage means the rank is close to a plain post count.
    Old data is legitimately placeholder-only, hence a warning for coverage.

    It FAILS when a measurement relies on a placeholder source_post AND claims engagement
    counts (the tech-debt issue's "reports the placeholder instead of accepting it"): the
    count cannot be traced to a post, so the figure is fabricated attribution. A
    placeholder with no counts stays allowed — that is the low-signal, static historical
    row the issue's carve-out protects.
    """
    def line(label, models):
        total, real, counted, viewed = post_signal_coverage(models)
        if not total:
            return
        pct = lambda n: f"{100 * n / total:.0f}%"
        flag = "OK" if real == total and counted == total else "WARN"
        print(f"  {flag}: post-signal {label}: {real}/{total} ({pct(real)}) real post URLs, "
              f"{counted}/{total} ({pct(counted)}) with engagement counts, "
              f"{viewed}/{total} ({pct(viewed)}) with views")
        for name, engine, tps, why in fabricated_post_signal(models):
            fail(f"post-signal {label}: {name} ({engine} {tps} t/s) {why} — a count cannot "
                 f"come from a placeholder post")
    line("store", store.get("models", []))
    if RAW_DIR.exists():
        for f in sorted(RAW_DIR.glob("*.json")):
            try:
                line(f"raw/{f.name}", json.loads(f.read_text()).get("models", []))
            except Exception as e:  # noqa: BLE001
                print(f"  WARN: post-signal raw/{f.name}: unreadable ({e})")


def same_post_cross_model_duplicates(models: list[dict]) -> list[tuple[str, list[str]]]:
    """Identical (engine, tps, hardware, source_post) measured on TWO model IDs.

    Issue #693: one source post's t/s copies onto a second, different model the
    post never measured (gemma-3-1b inherited Gemma 3 27B's 18 t/s from pratikg's
    six-model Mac mini test; gemma-4-26b-a4b inherited LFM 2.5's 50.7 t/s from
    PaulGugAI's S1 speed test). Same-family variant IDs legitimately share one
    measurement (qwen3.8-27b / qwen3.8-27b-swift, bonsai = ternary qwen, phone
    variants), as do posts that measured both models (an Agon bench reporting the
    same median for two models). The scan prints every identical tuple that sits
    on two IDs, REPORT ONLY (same pattern as the duplicate-run scan, #459): the
    data fix repairs the shipped copies and the test locks the allow-list; reding
    every PR for a copy nobody has proven to be one is what #458/#459 refused.

    Returns (source_post, [model ids]) for every such tuple.
    """
    key = lambda e: (str(e.get("engine") or ""), str(e.get("tps") or ""),
                     str(e.get("hardware") or ""), str(e.get("source_post") or ""))
    by_key: dict[tuple, list[str]] = {}
    for m in models:
        for e in m.get("engines", []):
            by_key.setdefault(key(e), []).append(str(m.get("id") or m.get("name") or "?"))
    out = []
    for k, ids in by_key.items():
        uniq = sorted(set(ids))
        if len(uniq) > 1:
            out.append((k[3], uniq))
    return sorted(out, key=lambda x: (x[0], x[1]))


def check_cross_model_attribution(store: dict) -> None:
    """REPORT ONLY (never fails): a t/s tuple stored identically on two model IDs.

    Same-post cross-model duplicates (issue #693). The shipped store's two copies
    are repaired by the data fix; this scan keeps the class visible on every
    `data`-stage run, and the OpenSpec test locks the documented allow-list so a
    NEW copy fails the test while history stays unredded.
    """
    dups = same_post_cross_model_duplicates(store.get("models", []))
    if not dups:
        print("  OK: same-post cross-model scan: no (engine, tps, hardware, source_post) "
              "tuple is stored on two model IDs")
        return
    print(f"  WARN: same-post cross-model scan: {len(dups)} tuple(s) stored identically "
          f"on two model IDs — a copy of one model's figure onto another, or a "
          f"legitimate same-family/same-benchmark vote (check the pairs below)")
    for post, ids in dups[:10]:
        print(f"    - {post}")
        print(f"        on: {', '.join(ids)}")
    if len(dups) > 10:
        print(f"    ... and {len(dups) - 10} more")


# ---------------------------------------------------------------------------
# Cross-row duplicate measurements (issue #795): the FAILING gate.
#
# Issue #693 built a report-only scan keyed on (engine, tps, HARDWARE, source_post)
# because no one had proven the shipped pairs to be copies (#458/#459 refused to red
# every PR over history). #795 makes the class an aligned contract: a measurement
# (engine + tps + DATE + source_post) under two model ids FAILS `make validate`.
# The date key is the variant-row trap: a variant id renames hardware ("R9700" vs
# "AMD R9700"), so the hardware-keyed scan misses the same figure copied onto a
# `qwen3.8-27b-swift`-style row, while engine+tps+date+post is stable through the
# rename. A variant id sharing (engine, tps, date) across two DIFFERENT posts is the
# same defect class — the issue's measured pair `961.6 t/s (TokenSpeed)` under
# `qwen3.8-27b` and `qwen3.8-27b-twin-turbo` sits on two posts — so a date-only
# signature fires between VARIANT-RELATED ids (one normalized id is a prefix of the
# other); two unrelated models reporting the same figure on the same day is a
# coincidence, not a copy, and stays legal. A pair may stay only when justified as
# data: a `measurement_model_aliases` exception (#652 vehicle — reviewable in the
# store diff, checked by check_measurement_alias_map) on either row. No shipped row
# is removed to pass the gate (rule 3b).

def _norm_model_id(s: object) -> str:
    return str(s or "").strip().lower().replace("_", "-")


def _measurement_model_aliases(model: dict) -> set[str]:
    """The row's declared measurement counterpart ids (#652 vehicle), normalized."""
    return {str(x or "").strip().lower()
            for x in (model.get("measurement_model_aliases") or []) if str(x or "").strip()}


def _ids_variant_relation(a: str, b: str) -> bool:
    """True when one normalized model id is a prefix of the other — the variant-row
    shape (`qwen3-30b` ⊂ `qwen3-30b-a3b`, `qwen3.8-27b` ⊂ `qwen3.8-27b-twin-turbo`)."""
    if not a or not b or a == b or len(a) < 4 or len(b) < 4:
        return False
    return b.startswith(a) if len(a) <= len(b) else a.startswith(b)


def cross_row_duplicate_measurements(models: list[dict]) -> list[tuple[str, tuple, list[str]]]:
    """Undocumented cross-row duplicates: (rule, identity key, [model ids]).

    rule 'same post': engine+tps+date+source_post under two ids — the same post's
    figure filed as two models. rule 'variant pair': engine+tps+date under two
    VARIANT-RELATED ids (distinct posts) — the duplicate the hardware-keyed scan
    cannot see because variants rename their hardware. Pairs justified by a
    `measurement_model_aliases` entry on either row OR pinned allow-list-exact in
    `CROSS_MODEL_ALLOW_LIST` are NOT returned (a justified exception is data, reviewed
    in the store diff, not a copy). Issue #1213 F1: the post-merge gate must honour the
    SAME justification source as ingest, so a documented pair can drop its alias
    without redding `validate --only data`.
    The identity signatures come from the ONE shared `cross_row_duplicate_identity`
    (issue #971, rule 6d) — the same function the ingest-time refusal builds its
    carriers from, so the two seams can never disagree about what a duplicate is.
    """
    exact: dict[tuple, set[str]] = {}
    variant: dict[tuple, set[str]] = {}
    import update_trending as ut  # one implementation of the cross-row identity (rule 6d)
    for m in models:
        mid = _norm_model_id(m.get("id"))
        if not mid:
            continue
        for e in m.get("engines", []) or []:
            same_post, var_key = ut.cross_row_duplicate_identity(e)
            if same_post:
                exact.setdefault(same_post, set()).add(mid)
            if var_key:
                variant.setdefault(var_key, set()).add(mid)

    def justified(a: str, b: str, key: tuple) -> bool:
        # issue #1213 F1: ONE justification seam. Ingest's
        # `refuse_cross_model_duplicate_measures` accepts a duplicate when its
        # identity key is allow-list-exact; the post-merge gate must accept the
        # same pair even after its store-side alias is migrated away.
        allowed = ut.CROSS_MODEL_ALLOW_LIST.get(key)
        if allowed is not None and {_norm_model_id(x) for x in allowed} == {a, b}:
            return True
        for model in models:
            mid = _norm_model_id(model.get("id"))
            if mid == a:
                if b in _measurement_model_aliases(model):
                    return True
            elif mid == b:
                if a in _measurement_model_aliases(model):
                    return True
        return False

    out: list[tuple[str, tuple, list[str]]] = []
    flagged_pairs: set[tuple[str, str]] = set()
    for key, ids in exact.items():
        if len(ids) < 2:
            continue
        for pair in itertools.combinations(sorted(ids), 2):
            if justified(pair[0], pair[1], key):
                continue
            flagged_pairs.add(pair)
            out.append(("same post", key, list(pair)))
    for key, ids in variant.items():
        if len(ids) < 2:
            continue
        for pair in itertools.combinations(sorted(ids), 2):
            if pair in flagged_pairs or justified(pair[0], pair[1], key):
                continue
            if not _ids_variant_relation(*pair):
                continue
            out.append(("variant pair", key, list(pair)))
    return out


def check_no_duplicate_measurements(store: dict) -> None:
    """(issue #795, rule 6d) FAIL when one measurement is duplicated across model
    rows without a justification recorded in the data."""
    found = cross_row_duplicate_measurements(store.get("models", []) or [])
    for rule, key, ids in found[:20]:
        eng, tps = key[0], key[1]
        tail = f"{key[2]} | {key[3]}" if len(key) == 4 else key[2]
        fail(f"cross-row duplicate measurement ({rule}): '{tps} t/s ({eng})' "
             f"[{tail}] is stored under {' and '.join(ids)} — merge the rows, justify "
             "the pair with `measurement_model_aliases` on one of them, or pin it "
             "allow-list-exact in `CROSS_MODEL_ALLOW_LIST` (issues #795/#1213)")
    if len(found) > 20:
        fail(f"cross-row duplicate measurements: {len(found) - 20} more")


def duplicate_runs(models: list[dict]) -> list[tuple[str, str, str, str, list[str]]]:
    """One physical run stored twice under two engine names (issue #459).

    `merge_engines` keys a measurement on (engine, hardware, quant), so a RENAMED
    engine — a fabricated name, a renamed fork, a fixed typo — appends a second row
    instead of updating the first. The same post, the same date and the same t/s
    under two engine names is one run, and a reader comparing engines is told two
    engines did what one did.

    Returns (model name, source_post, date, t/s, [engines]) for every such group.
    """
    out: list[tuple[str, str, str, str, list[str]]] = []
    for m in models:
        groups: dict[tuple[str, str, str], list[str]] = {}
        for e in m.get("engines", []):
            post, date, tps = (e.get("source_post") or "").strip(), (e.get("date") or "").strip(), \
                str(e.get("tps") or "").strip()
            if not post or "lightbrd.com" not in post or "/status/" not in post:
                continue          # a placeholder post cannot identify a run
            if not date or not tps:
                continue
            groups.setdefault((post, date, tps), []).append(str(e.get("engine") or ""))
        for (post, date, tps), engines in groups.items():
            uniq = sorted(set(engines))
            if len(uniq) > 1:
                out.append((str(m.get("name") or m.get("id") or "?"), post, date, tps, uniq))
    return out


def check_duplicate_runs(store: dict) -> None:
    """REPORT ONLY (never fails): one run counted under two engine names.

    It is report-only FIRST on purpose (issue #459): the existing data still holds
    rows written before `refuse_fabricated_engines` (issue #458) refused an engine
    named after a quantization, so failing here would red every PR for history it
    cannot repair. A report makes the drift visible in every refresh run instead of
    letting it accumulate, and a later change can make it a failure once the store
    is clean.
    """
    dups = duplicate_runs(store.get("models", []))
    if not dups:
        print("  OK: duplicate-run scan: no run is stored under two engine names")
        return
    # A COMPARISON post legitimately reports one figure for two engines, so this is a
    # report, never a verdict: it names both engines so a human can tell a renamed
    # engine (one run stored twice) from a benchmark that measured two.
    print(f"  WARN: duplicate-run scan: {len(dups)} figure(s) appear under more than one engine "
          f"name for the same post — a renamed engine, or a comparison post (check the pairs below)")
    for name, post, date, tps, engines in dups[:10]:
        print(f"    - {name}: {tps} t/s on {date} under {', '.join(engines)} — {post}")
    if len(dups) > 10:
        print(f"    ... and {len(dups) - 10} more")


#: The footprint dimensions a measurement carries with its figure (per measurement, not per
#: model — issue #337). These are the "dimension values" the source-post readback re-derives
#: from the captured post text, in the same order the contracts declare them.
#: (issue #789) The split the report-only scan could not make until #788 measured the
#: precision: the four NUMERIC/HARD fields carry figure tokens (`5.95GB`, `262144`, `110K`)
#: a captured post either states or does not — a parser miss cannot hide one — so a stored
#: value its post nowhere states is a FAILING gate. `engine_min_version` is free-text
#: distillation (10 of #531's 23 flags were prose like `llama.cpp dev build with PR #27342,
#: --spec-type draft-dflash…` the post never restates verbatim), so gating on it reds
#: refresh PRs on parser misses — the outcome #458/#459 refused — and it stays report-only.
#: ONE declaration; the scan, the gate and the tests all read these tuples.
_SOURCE_POST_GATE_FIELDS = ("weight_gb", "context_tokens", "system_ram_min", "storage_offload")
_SOURCE_POST_REPORT_FIELDS = ("engine_min_version",)
_SOURCE_POST_FOOTPRINT = _SOURCE_POST_GATE_FIELDS + _SOURCE_POST_REPORT_FIELDS

#: A free-text source is not evidence for every field: a card's VRAM (`RTX 5090 32GB`) is a
#: machine's memory, never a weight footprint, so `hardware` must not "confirm" a stored
#: `weight_gb` — the same rule data_gap_analysis applies when it classifies weight figures
#: (issue #213). Every other footprint field may be confirmed by the run's hardware wording.
_SOURCE_POST_HARDWARE_SKIP = {"weight_gb"}


def _readback_norm(s: str) -> str:
    """Spacing/commas-insensitive lowercase form for reading a figure out of captured text.

    `5.95GB` and `5.95 GB` and `262,144` and `262144` must all be the same token, because a
    stored value and a captured post phrase them differently while being the same figure.
    Parentheses/brackets are stripped too (issue #788): a stored annotation like
    `official checkpoints (no extreme quantization)` must confirm against the post's own
    phrase `official checkpoints, no extreme quantization` — the annotation brackets are
    presentation, not a different figure.
    """
    return re.sub(r"[\s,()\[\]{}]+", "", str(s).lower())


#: AGENTS.md §2's canonical estimate marker. A footprint value carrying `(est)` is a DECLARED
#: estimate (rule 2 allows it explicitly) — individually attributable by the marker on its row,
#: so the readback scan never flags it as a contradiction (issue #788 Done-when: the residue
#: must be a near-zero, individually-attributable one).
_DECLARED_ESTIMATE = re.compile(r"\(\s*(?:est|estimated)\b", re.I)


_READBACK_FIGURE = re.compile(r"(\d[\d,]*(?:\.\d+)?)\s*(gb|mb|tb|kb|k)?\b", re.I)


def _readback_figure_tokens(s: str) -> set[str]:
    """The distinctive figure tokens of a value or a captured text.

    A capacity (`5.95gb`, `110k`) is one token; a bare number only counts when it is long
    enough to be a context window (`262144`, `131072`) rather than a random count in prose.
    Two values share a figure when their token sets intersect — the test that decides whether a
    stored value was actually stated by the captured post.
    """
    out: set[str] = set()
    for num, unit in _READBACK_FIGURE.findall(str(s)):
        n = re.sub(r"[, ]", "", num)
        u = (unit or "").strip().lower()
        if u:
            out.add(f"{n}{u}")
        elif len(n) >= 4:
            out.add(n)
    return out


def source_post_capture_index(raw_dir: Path = RAW_DIR) -> dict[str, dict]:
    """PER source_post URL, what `data/raw/*.json` holds for that post.

    The recorded free text of the run (the captured measurement's `quant`/`hardware` — the
    post's own words, NOT the row's `why`, which is the search agent's ranking summary of the
    model; the same discipline data_gap_analysis applies) plus the structured footprint
    fields the agent captured on the row and on the measurement (a NEW capture states figures
    as structured fields, which is exactly how the #530 defect was noticed).

    Returns `{source_post: {"text": [free strings], "values": {field: [structured]}}}`.
    """
    index: dict[str, dict] = {}
    if not raw_dir.exists():
        return index
    for path in sorted(raw_dir.glob("*.json")):
        try:
            data = json.loads(path.read_text())
        except Exception:  # noqa: BLE001  (an unreadable snapshot is reported, never fatal)
            continue
        for row in data.get("models", []) or []:
            row_values = {f: row.get(f) for f in _SOURCE_POST_FOOTPRINT}
            for e in row.get("engines", []) or []:
                sp = str(e.get("source_post") or "")
                if not sp:
                    continue
                bucket = index.setdefault(sp, {"text": [], "values": {}})
                for src_field, t in (("quant", e.get("quant")), ("hardware", e.get("hardware"))):
                    if isinstance(t, str) and t.strip():
                        bucket["text"].append((src_field, t))
                for f in _SOURCE_POST_FOOTPRINT:
                    for src in (row_values, e):
                        v = src.get(f)
                        if isinstance(v, str) and v.strip():
                            bucket["values"].setdefault(f, []).append(v)
    return index


def source_post_figure_flags(store: dict, raw_dir: Path = RAW_DIR) -> list[tuple[str, str, str, str, str, str]]:
    """Report-only: stored footprint values their captured post nowhere states.

    The core of issue #531. For every measurement whose `source_post` appears in `data/raw/*`,
    each stored footprint value is checked against the capture: it is SUPPORTED when it appears
    in the captured post text (whole-value, spacing-normalised, or as a shared figure token)
    OR in the capture's own structured value for that field. A stored value that appears in
    NEITHER is a contradiction — the store publishes a figure the post it cites did not state.

    Returns (model id, engine, tps, field, stored value, source_post) flags. Report-only on
    purpose: prose footprint fields (`engine_min_version`) are often a parser's distillation
    the capture does not restate verbatim, so reding every PR on a parser miss is exactly what
    #458/#459 refused; a later change turns this into a gate once its precision is measured.
    """
    index = source_post_capture_index(raw_dir)
    flags: list[tuple[str, str, str, str, str, str]] = []
    for m in store.get("models", []):
        for e in m.get("engines", []):
            sp = str(e.get("source_post") or "")
            if "lightbrd.com" not in sp or "/status/" not in sp:
                continue                # a placeholder/profile page names no post to re-read
            bucket = index.get(sp)
            if bucket is None:
                continue                # no captured text for this post — cannot re-derive
            for f in _SOURCE_POST_FOOTPRINT:
                v = e.get(f)
                if v in (None, "", [], {}):
                    continue
                if _DECLARED_ESTIMATE.search(str(v)):
                    continue            # declared estimate (rule 2): attributable, not a contradiction
                if _readback_supported(str(v), f, bucket):
                    continue
                flags.append((str(m.get("id") or "?"), str(e.get("engine") or "?"),
                              str(e.get("tps") or "?"), f, str(v), sp))
    return flags


def source_post_declared_estimates(store: dict) -> int:
    """Count footprint values carrying an explicit `(est)` marker (issue #788).

    These are estimates the store DECLARES (rule 2) — the attributable half of the residue:
    reported alongside the flag count so a shrink toward zero is visible, never hidden.
    """
    n = 0
    for m in store.get("models", []):
        for e in m.get("engines", []):
            for f in _SOURCE_POST_FOOTPRINT:
                v = e.get(f)
                if v not in (None, "", [], {}) and _DECLARED_ESTIMATE.search(str(v)):
                    n += 1
    return n


def _readback_supported(value: str, field: str, bucket: dict) -> bool:
    """Is `value` stated by the capture of its source post (free text AND its own fields)?

    Free text: the captured measurement's `quant`/`hardware` (hardware skipped for a weight
    footprint — a card's VRAM is not a weights figure). The capture's OWN structured value for
    the same field. Either confirming the stored value (whole form or a shared figure token)
    makes it supported.
    """
    norm = _readback_norm(value)
    tokens = _readback_figure_tokens(value)
    text = bucket.get("text") or []
    for src_field, t in text:
        if field in _SOURCE_POST_HARDWARE_SKIP and src_field == "hardware":
            continue                    # a card's VRAM is never a weight footprint (issue #213)
        if norm in _readback_norm(t) or (tokens and tokens & _readback_figure_tokens(t)):
            return True
    for s in (bucket.get("values") or {}).get(field, []):
        # Structured SAME-field captures confirm both ways (issue #788): the capture's own
        # distillation `MTP=2` supports the store's fuller distillation `llama.cpp with MTP=2`
        # of the same claim. Free text stays one-way (a fragment of prose confirms nothing).
        if norm in _readback_norm(s) or _readback_norm(s) in norm \
                or (tokens and tokens & _readback_figure_tokens(s)):
            return True
    return False


def check_source_post_readback(store: dict) -> None:
    """Hard footprint fields FAIL the data stage; the prose field stays report-only (issue #789).

    Issue #531 built the scan report-only because a parser miss must not red a refresh;
    issue #788 reconciled the flagged residue to 0 and pinned it; issue #789 splits the
    verdict on the measured precision: a contradicted value of a NUMERIC/HARD field
    (`weight_gb`, `context_tokens`, `system_ram_min`, `storage_offload` — figure tokens a
    post either states or not) is a FAILURE naming model, engine, tps, field, value and post,
    because `data/models.json` publishing a figure its own citation contradicts is the defect
    the scan exists to catch, and the card-fit tables publish it as measured advice.
    `engine_min_version` stays a WARN: its stored values are often a parser's distillation
    the capture does not restate verbatim, and reding refresh PRs on that is what #458/#459
    refused. A declared `(est)` value is attributable on either side (rule 2), never flagged.
    """
    flags = source_post_figure_flags(store, RAW_DIR)
    est = source_post_declared_estimates(store)
    est_note = f" ({est} footprint value(s) carry an explicit `(est)` marker — declared estimates, rule 2)" if est else ""
    hard = [f for f in flags if f[3] in _SOURCE_POST_GATE_FIELDS]
    prose = [f for f in flags if f[3] in _SOURCE_POST_REPORT_FIELDS]
    if not hard and not prose:
        print("  OK: source-post readback: every unmarked stored footprint value is stated by "
              "the captured post it cites" + est_note)
        return
    for mid, engine, tps, field, value, post in hard:
        fail(f"source-post readback ({field} is a gated hard field): {mid} ({engine} {tps} t/s) "
             f"stores {field}={value!r} but the cited post states it in NEITHER its capture "
             f"fields nor its text — {post} (correct it to the capture's figure or declare it "
             f"with '(est)', issue #789)")
    if prose:
        print(f"  WARN: source-post readback: {len(prose)} prose-footprint value(s) "
              f"({', '.join(_SOURCE_POST_REPORT_FIELDS)}) appear in NEITHER the capture's "
              f"fields NOR the post text — distillation the post does not restate verbatim "
              f"(report only until its precision is measured, issues #531/#789)" + est_note)
        for mid, engine, tps, field, value, post in prose[:15]:
            print(f"    - {mid} ({engine} {tps} t/s): {field}={value!r} — {post}")
        if len(prose) > 15:
            print(f"    ... and {len(prose) - 15} more")


# ---------------------------------------------------------------------------
# Model-level footprint copies (issue #934): the catalog copy is gated against
# the model's OWN captured data — its measurement rows and its raw captures.
# ---------------------------------------------------------------------------

def model_capture_footprint_index(raw_dir: Path = RAW_DIR) -> dict[str, dict[str, list]]:
    """PER model key a raw capture used, the footprint values captured FOR that model.

    The model-level copy on the catalog row was seeded from the search snapshots:
    `data/raw/*.json` records row-level footprint values keyed by model id/name. This is the
    model's own capture pool — the same structured semantics as the source-post pool (#788),
    keyed by model instead of by post.
    """
    index: dict[str, dict[str, list]] = {}
    if not raw_dir.exists():
        return index
    for path in sorted(raw_dir.glob("*.json")):
        try:
            data = json.loads(path.read_text())
        except Exception:  # noqa: BLE001  (an unreadable snapshot is skipped, never fatal)
            continue
        for row in data.get("models", []) or []:
            keys = {str(row.get("id") or ""), str(row.get("name") or "")}
            keys.discard("")
            if not keys:
                continue
            for f in _SOURCE_POST_FOOTPRINT:
                # row-level AND measurement-level captures — a search snapshot states a figure
                # on the model row or on the measurement that cites the post (both are captures
                # of this model; the source-post pool reads them the same way, #788)
                sources = [row] + list(row.get("engines", []) or [])
                for src in sources:
                    v = src.get(f)
                    if isinstance(v, str) and v.strip():
                        for k in keys:
                            index.setdefault(k, {}).setdefault(f, []).append(v)
    return index


#: Bare K/M notation: a model-level copy writes `200000`, a capture writes `200K`. Same figure.
_COPY_KM = re.compile(r"(\d+(?:\.\d+)?)(k|m)", re.I)


def _copy_figures(value: str) -> set[str]:
    """Figure tokens of a model-level or captured value, K/M notation EXPANDED.

    `_readback_figure_tokens` keeps the unit it read (`200k`); a raw number (`200000`) is its
    own token. Both forms are the same context window, so the bare-k/m tokens are expanded to
    their number too — tokens already resolved to `gb`/`mb`/`tb` units are untouched.
    """
    out = _readback_figure_tokens(value)
    expanded: set[str] = set()
    for tok in out:
        m = _COPY_KM.fullmatch(tok)
        if m:
            num, suf = m.group(1), m.group(2).lower()
            expanded.add(num + "000" if suf == "k" else num + "000000")
    return out | expanded


def _footprint_copy_supported(value: str, field: str, candidates: list[str]) -> bool:
    """Does a model-level copy match a captured SAME-field value — a measurement row or raw capture?

    The structured two-way semantics of `_readback_supported`'s structured branch (whole form
    normalized either way, or a shared figure token), with `_copy_figures`' K/M expansion. One
    matching implementation shared by the pool and the gate (rule 6d).
    """
    norm = _readback_norm(value)
    tokens = _copy_figures(value)
    for s in candidates:
        if norm in _readback_norm(s) or _readback_norm(s) in norm \
                or (tokens and tokens & _copy_figures(s)):
            return True
    return False


def model_level_declared_estimates(store: dict) -> int:
    """Model-level footprint values carrying the canonical `(est)` marker (rule 2, issue #788's
    model-side twin): declared estimates are individually attributable, never drift."""
    n = 0
    for m in store.get("models", []):
        for f in _SOURCE_POST_FOOTPRINT:
            v = m.get(f)
            if v not in (None, "", [], {}) and _DECLARED_ESTIMATE.search(str(v)):
                n += 1
    return n


def model_level_declared_engine_estimates(store: dict) -> list[tuple[str, str]]:
    """Model-level `engine_min_version` values carrying the canonical `(est)` marker (rule 2).

    Both the #789 source-post readback and the #934 copy gate SKIP declared estimates as
    individually attributable, so these values were COUNTED but never NAMED in any report
    (issue #1129) — including `SonicBoom 0.0.3 (C++/CUDA, MLIR compiler, zero Python) (est)`,
    a toolchain compound no detector will re-claim (#1020). A stored value no detector will
    ever claim is a candidate for a human rule-3b decision, and it must be VISIBLE to be
    decided. Returns `(model id, stored value)` pairs. Report-only: never a gate failure.
    """
    out: list[tuple[str, str]] = []
    for m in store.get("models", []):
        v = m.get("engine_min_version")
        if v in (None, "", [], {}):
            continue
        sval = str(v)
        if _DECLARED_ESTIMATE.search(sval):
            out.append((str(m.get("id") or "?"), sval))
    return out


def model_level_footprint_flags(store: dict, raw_dir: Path = RAW_DIR):
    """Model-level footprint copies that NO capture of their own model states (issue #934).

    For every catalog row, every unmarked footprint value: SUPPORTED when it matches one of the
    model's own measurement rows OR a raw capture keyed to the same id/name. Returns
    `(hard_flags, prose_flags)` — HARD footprint fields are the gate's subject,
    `engine_min_version` distillations stay report-only (the #789 verdict).
    """
    captures = model_capture_footprint_index(raw_dir)
    posts = source_post_capture_index(raw_dir)
    flags: list[tuple[str, str, str]] = []
    prose_flags: list[tuple[str, str, str]] = []
    for m in store.get("models", []):
        mid = str(m.get("id") or "?")
        pool = captures.get(mid) or {}
        rows = m.get("engines", []) or []
        cited = {str(e.get("source_post") or "") for e in rows
                 if "lightbrd.com" in str(e.get("source_post") or "")
                 and "/status/" in str(e.get("source_post") or "")}
        for f in _SOURCE_POST_FOOTPRINT:
            v = m.get(f)
            if v in (None, "", [], {}):
                continue
            sval = str(v)
            if _DECLARED_ESTIMATE.search(sval):
                continue  # declared estimate (rule 2): attributable, not drift
            candidates = list(pool.get(f) or [])
            candidates += [str(e[f]) for e in rows if e.get(f)]
            for sp in cited:
                bucket = posts.get(sp)
                if bucket:
                    candidates += list((bucket.get("values") or {}).get(f) or [])
            if not _footprint_copy_supported(sval, f, candidates):
                (prose_flags if f in _SOURCE_POST_REPORT_FIELDS else flags).append((mid, f, sval))
    return flags, prose_flags


def check_model_footprint_copy(store: dict) -> None:
    """A model-level footprint copy that traces to NOTHING fails the data stage (issue #934).

    The measurement-side copy has been readback-checked against its cited post since #788; the
    catalog-side copy was never cross-checked against the model's own data — 72 model-level
    fields matched no measurement row when the gap was measured. HARD footprint values FAIL:
    a divergent figure is reconciled to a captured value or carries the canonical `(est)`
    marker (rule 2), never kept silently. `engine_min_version` distillations remain
    report-only — reding every PR on a prose parser miss is the #789 refusal.
    """
    flags, prose_flags = model_level_footprint_flags(store)
    estimates = model_level_declared_estimates(store)
    # (est) engine builds are counted but never named by either report class (#1129):
    # surface them by name for the human rule-3b decision, report-only (rule 3b additive).
    est_engine = model_level_declared_engine_estimates(store)
    if est_engine:
        print(f"  report: {len(est_engine)} model-level engine_min_version declared-estimate "
              f"value(s) are rule-3b human-decision candidates (report-only, #1129):")
        for mid, v in est_engine:
            print(f"    - {mid}: engine_min_version={v!r} "
                  f"— declared estimate no detector will re-claim (issues #1020/#1129)")
    if not flags:
        print(f"  OK: model-level hard footprint copies trace to their model's measurements or "
              f"captures ({estimates} declared estimates; "
              f"{len(prose_flags)} prose distillations report-only).")
        return
    for mid, f, v in flags[:_REPORT_LIMIT]:
        fail(f"{mid}: model-level {f} {v!r} matches no measurement row and no capture of the model "
             f"— reconcile to a captured value or mark it (est)")
    if len(flags) > _REPORT_LIMIT:
        fail(f"... and {len(flags) - _REPORT_LIMIT} more untraceable model-level footprint copies")
    if prose_flags:
        print(f"  report: {len(prose_flags)} model-level engine_min_version distillations no "
              f"capture restates (report-only, #789 precedent).")


def check_readme_has_all_models(store: dict) -> None:
    if not README.exists():
        fail("README.md missing")
        return
    text = README.read_text()
    for m in store["models"]:
        if m["name"] not in text:
            fail(f"model '{m['name']}' not present in README.md")
    print(f"  OK: all {len(store['models'])} models present in README.md")


_MOST_LOVED_HDR = "## ❤️ Most loved open-weight models on X (ranked by trend: 7-day buzz + speed)"


def check_models_order_matches_readme(store: dict) -> None:
    """The store models[] array must be in the README 'Most loved' table order.

    Producers vendoring data/models.json + README (llgenie sync_registry)
    enforce strict order equality: the 'Most loved' table lists every model in
    rank order (the render's sort_models output), so the committed models[]
    array and the README rows must agree. A drift (models.json order != README
    order) breaks that contract — #708 caught the 24-position drift #695
    introduced. This guard mirrors the vendored check_readme_matches so a
    producer reorder can't silently diverge again.
    """
    if not README.exists():
        fail("README.md missing")
        return
    text = README.read_text()
    if _MOST_LOVED_HDR not in text:
        # Fixture-tolerant: a README without the 'Most loved' table (e.g. the
        # harness fixture's placeholder) is NOT enforceable, so report-skip
        # rather than fail — the enforcement README sails (the real committed
        # README always has the table; there the strict 0-divergence check runs).
        print("  SKIP: README has no 'Most loved' table (order guard not enforceable here)")
        return
    section = text.split(_MOST_LOVED_HDR, 1)[1].split("\n## ", 1)[0]
    readme_order = re.findall(r"^\| \[\*\*(.+?)\*\*\]", section, re.M)
    json_order = [m["name"] for m in store["models"]]
    n = min(len(json_order), len(readme_order))
    divergences = [i for i in range(n) if json_order[i] != readme_order[i]]
    if len(json_order) != len(readme_order):
        fail(f"models.json count ({len(json_order)}) != README 'Most loved' count ({len(readme_order)})")
    if divergences:
        first = ", ".join(f"[{i}]{json_order[i]} != {readme_order[i]}" for i in divergences[:6])
        fail(f"models.json order != README 'Most loved' order at {len(divergences)} position(s): {first}")
        return
    print(f"  OK: models.json order == README 'Most loved' order ({len(json_order)} models, 0 divergences)")


def check_readme_sync(store: dict) -> None:
    """Verify README.md is in sync with data/models.json — i.e. BOTH changed
    together. Every model and every engine measurement in the JSON must appear
    in the README, and the README's 'Last generated' must match the store's
    generated_utc. A PR that updates the JSON but not the README (or vice
    versa) fails here."""
    if not README.exists():
        fail("README.md missing")
        return
    text = README.read_text()
    # 1. every model + its engine measurements must be in the README
    for m in store["models"]:
        if m["name"] not in text:
            fail(f"sync: model '{m['name']}' in JSON but missing from README")
        for e in m.get("engines", []):
            if str(e.get("tps", "")) not in text:
                fail(f"sync: model '{m['name']}' engine '{e.get('engine')}' t/s '{e.get('tps')}' in JSON but missing from README")
    # 2. generated timestamp must match (README regenerated from this store)
    gen = store.get("generated_utc", "")
    if gen:
        # README shows "Last generated: <date> <time> UTC" — compare the date part
        gen_date = gen[:10]
        if gen_date not in text:
            fail(f"sync: README 'Last generated' does not match store generated_utc {gen}")
    print(f"  OK: README in sync with JSON ({len(store['models'])} models, timestamps match)")


def check_readme_generated(store: dict) -> None:
    """Prove README.md was actually PRODUCED by the generator (make merge /
    scripts/update_trending.py), not hand-edited. Re-renders the README from the
    current store via render_readme() and diffs against disk, ignoring only the
    'Last generated' timestamp line (which is a per-run wall-clock value)."""
    import sys as _sys  # noqa: F401
    if not README.exists():
        fail("README.md missing")
        return
    on_disk = README.read_text()
    try:
        sys.path.insert(0, str(ROOT / "scripts"))
        import update_trending as ut
        # Render as of the store's own generation time: status bands and the
        # 7-day score are date-relative, so re-rendering with the wall clock
        # would flag a correct README as stale a few days after it merged.
        as_of = datetime.now(timezone.utc)
        gen = store.get("generated_utc", "")
        if gen:
            try:
                as_of = datetime.strptime(gen, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
            except ValueError:
                pass
        expected = ut.render_readme(json.loads(json.dumps(store)), as_of)
        sys.path.pop(0)
    except Exception as e:  # noqa: BLE001
        fail(f"readme-generated: could not render from store: {e}")
        return
    # strip the timestamp line on both sides
    def strip_ts(s: str) -> str:
        return "\n".join(ln for ln in s.splitlines() if not ln.startswith("> Last generated:"))
    if strip_ts(on_disk) != strip_ts(expected):
        fail("README.md is NOT regenerated from models.json — it was hand-edited or stale. "
             "Run `make render-readme` (template/docs change, no snapshot — issue #195) or "
             "`make merge` (new data).")
    else:
        print("  OK: README.md matches the generator output (produced by make render-readme or "
              "make merge, not hand-edited)")


def check_readme_tables_wellformed(store: dict) -> None:
    """Force-validate every markdown table in README.md with a real parser
    (markdown-it-py's table extension), checking:
      - every table parses as a proper markdown table (markdown-it refuses a
        broken separator / misaligned table, so a table that fails to parse is
        itself a failure),
      - the separator row has the SAME number of columns as the header,
      - every data row has the SAME number of cells as the header,
      - no cell is empty where a value is required.
    This is the guard that keeps the README tables renderable and correctly
    formatted — a broken column count or a missing cell fails CI here."""
    try:
        from markdown_it import MarkdownIt
    except ImportError:
        fail("readme-tables: 'markdown-it-py' is not installed (run `make generate-requirements`)")
        return
    if not README.exists():
        fail("README.md missing")
        return
    md = MarkdownIt("commonmark").enable("table")
    tokens = md.parse(README.read_text())
    tables = [t for t in tokens if t.type == "table_open"]
    if not tables:
        fail("readme-tables: no markdown tables parsed from README.md (tables malformed)")
        return
    # Column-consistency + empty-cell scan (markdown-it token stream doesn't give
    # per-row cell counts directly, so walk the plain table blocks).
    lines = README.read_text().split("\n")
    bad = 0
    i = 0
    while i < len(lines):
        if lines[i].startswith("|"):
            hdr = lines[i]
            sep = lines[i + 1] if i + 1 < len(lines) else ""
            # split on UNESCAPED pipes only: GFM renders '\|' as a literal pipe
            hdr_cols = len(_split_row(hdr))
            sep_cols = len(_split_row(sep)) if sep.startswith("|") else 0
            if sep_cols != hdr_cols:
                bad += 1
                fail(f"readme-tables: separator has {sep_cols} cols, header has {hdr_cols}: {hdr[:60]}")
            j = i + 2
            while j < len(lines) and lines[j].startswith("|"):
                cells = [c.strip() for c in _split_row(lines[j])]
                if len(cells) != hdr_cols:
                    bad += 1
                    fail(f"readme-tables: row has {len(cells)} cells, header has {hdr_cols}: {lines[j][:60]}")
                else:
                    for ci, cell in enumerate(cells):
                        if not cell:
                            bad += 1
                            hcells = _split_row(hdr)
                            col = hcells[ci].strip() if ci < len(hcells) else str(ci)
                            fail(f"readme-tables: empty cell in column '{col}': {lines[j][:60]}")
                j += 1
            i = j
        else:
            i += 1
    if not bad:
        print(f"  OK: all {len(tables)} README tables well-formed (columns + cells filled)")


# Known-good engine repo URLs. When a link check finds a wrong/dead engine URL,
# the repair loop (or this validator's auto-fix) can correct it to the canonical repo.
KNOWN_ENGINE_URLS = {
    "llama.cpp": "https://github.com/ggml-org/llama.cpp",
    "Ollama": "https://github.com/ollama/ollama",
    "vLLM": "https://github.com/vllm-project/vllm",
    "SGLang": "https://github.com/sgl-project/sglang",
    "FreeToken": "https://github.com/FlashML-org/FreeToken",
    "TensorRT-LLM": "https://github.com/NVIDIA/TensorRT-LLM",
    "MLX": "https://github.com/ml-explore/mlx",
    "TensorFold": "https://github.com/ashhart/TensorFold",
    "MLX-fast (Bonsai 2)": "https://github.com/Layr-Labs/mlxfast-bonsai2-27b-engine",
    "LiteRT": "https://github.com/google-ai-edge/LiteRT",
    "Strata": "https://github.com/Niko1221/Strata",
    "DFlash2": "https://github.com/z-lab/dflash",
    "WebLLM": "https://github.com/mlc-ai/web-llm",
    "llama.cpp (PrismML fork)": "https://github.com/PrismML-Eng/llama.cpp",
}


# Known-good Hugging Face repo ids. When a model's HF link 404s and we know the
# canonical repo, the validator auto-corrects the store's hf field (so the
# repair round has a concrete repair). Unknown models are reported for manual review.
KNOWN_HF_IDS = {
    "bonsai-2-27b": "prism-ml/Ternary-Bonsai-2-27B-gguf",
    "qwen3.8-27b": "Qwen/Qwen3.8-27B",
    "qwen3-8b": "Qwen/Qwen3-8B",
    "gemma-4-12b": "google/gemma-4-12B-it",
    "qwen3-14b": "Qwen/Qwen3-14B",
    "qwen-3.6-27b": "Qwen/Qwen3.6-27B",
    "muse-glimmer-30b": "meta-models/Muse-Glimmer-30B",
}


def _lookup_hf_id(model_id: str) -> str | None:
    """Return the canonical HF repo id for a model id, or None if unknown."""
    return KNOWN_HF_IDS.get(model_id)


# Statuses that mean "the link is fine but we can't verify right now" — rate
# limits (429), bot-blocks (403), and server errors (5xx). Lenient links
# (source_post via the lightbrd.com X mirror, which bot-blocks, and README links)
# accept all of these as reachable.
_INDETERMINATE = {403, 429, 500, 502, 503, 504}
# Strict links (HF / engine repos) still treat 403 as dead (gated / blocked),
# but a rate limit, server error or timeout says nothing about whether the repo
# exists. These are RETRIED with backoff; if they never settle, the link is
# reported as UNVERIFIED (warning), not dead. Treating them as dead is what
# turned PRs #83 and #84 red: after `make fix` link-checked all ~245 links,
# the next `make validate` got 429s from Hugging Face and reported ~40 repos
# that all exist (Qwen/Qwen3-8B, deepseek-ai/DeepSeek-R1-Distill-Qwen-1.5B, ...)
# as "does not resolve", so the fix-bot never pushed its (correct) fix.
_RETRYABLE = {429, 500, 502, 503, 504}
LINK_OK, LINK_DEAD, LINK_UNVERIFIED = "ok", "dead", "unverified"
_LINK_RETRIES = env_int("LINKCHECK_RETRIES", 3)
_LINK_BACKOFF = env_float("LINKCHECK_BACKOFF", 2)
_LINK_MAX_WAIT = 30.0
_sleep = time.sleep  # patched in tests
# One result per URL per process. models.json + raw snapshots repeat the same
# HF repo many times (86 HF links, 15 unique); checking each once is what keeps
# a full validate under the HF rate limit.
_LINK_CACHE: dict[str, str] = {}
# Lenient verdicts (README / source_post), keyed the same way: the same URL is
# probed once per run whichever kind asks for it.
_LENIENT_CACHE: dict[str, bool] = {}


def _retry_after(e: urllib.error.HTTPError, attempt: int) -> float:
    try:
        ra = float(e.headers.get("Retry-After", "")) if e.headers else None
    except (TypeError, ValueError):
        ra = None
    wait = ra if ra is not None else _LINK_BACKOFF * (2 ** attempt)
    return max(0.0, min(wait, _LINK_MAX_WAIT))


def _probe(url: str, timeout: float) -> tuple[str, str]:
    """One HEAD (GET fallback) probe with retries. Returns (status, detail):
    ok = HTTP 2xx; dead = definitive (404/410/401/403/DNS failure);
    unverified = still 429/5xx/timeout after _LINK_RETRIES retries."""
    headers = {"User-Agent": "trending-local-llms-linkcheck/1.0"}
    if url.startswith("https://huggingface.co/") and os.environ.get("HF_TOKEN"):
        headers["Authorization"] = "Bearer " + os.environ["HF_TOKEN"]
    detail = ""
    for attempt in range(_LINK_RETRIES + 1):
        wait = None
        for method in ("HEAD", "GET"):
            try:
                req = urllib.request.Request(url, method=method, headers=headers)
                with urllib.request.urlopen(req, timeout=timeout) as resp:
                    code = resp.status
            except urllib.error.HTTPError as e:
                code = e.code
                if code in _RETRYABLE:
                    wait = _retry_after(e, attempt)
            except urllib.error.URLError as e:
                if isinstance(e.reason, socket.gaierror):
                    return LINK_DEAD, f"DNS: {e.reason}"
                detail, code = f"network: {e.reason}", None
            except (TimeoutError, socket.timeout, ConnectionError, OSError) as e:
                detail, code = f"network: {e.__class__.__name__}", None
            if code is not None:
                if 200 <= code < 300:
                    return LINK_OK, f"HTTP {code}"
                detail = f"HTTP {code}"
                if code in (405, 501):  # HEAD not allowed -> try GET
                    continue
                if code not in _RETRYABLE:
                    return LINK_DEAD, detail
            # retryable status or network error: GET won't fare better now
            break
        if attempt < _LINK_RETRIES:
            _sleep(wait if wait is not None else _LINK_BACKOFF * (2 ** attempt))
    return LINK_UNVERIFIED, f"{detail} after {_LINK_RETRIES + 1} attempts"


def _link_status(url: str, timeout: float = 8.0) -> str:
    """ok / dead / unverified for a URL (cached per process)."""
    if not url or not url.startswith(("http://", "https://")):
        return LINK_DEAD
    if url not in _LINK_CACHE:
        status, detail = _probe(url, timeout)
        _LINK_CACHE[url] = status
        if status == LINK_UNVERIFIED:
            print(f"  WARN: link unverified ({detail}): {url}")
    return _LINK_CACHE[url]


def _link_ok(url: str, timeout: float = 8.0, strict: bool = True) -> bool:
    """Return True if the URL is reachable. strict=True (default) requires HTTP
    2xx — used for public model / inference-server links (Hugging Face, engine
    repos) that must genuinely resolve. strict=False also accepts indeterminate
    (403/429/5xx) — used for source_post (X mirror bot-blocks) and README links.
    Rate limits / 5xx / timeouts are retried with backoff (Retry-After honoured)
    before giving up. When HF_TOKEN is set (repo secret), Hugging Face requests
    are authenticated with it. check_links_resolve uses _link_dead instead, so a
    strict link that stays rate-limited is a warning, not a dead link."""
    if not url or not url.startswith(("http://", "https://")):
        return False
    if not strict:
        return _link_lenient_ok(url, timeout)
    return _link_status(url, timeout) == LINK_OK


def _link_lenient_ok(url: str, timeout: float = 8.0) -> bool:
    """Lenient verdict for README / source_post links: dead ONLY on a definitive
    status (404/410/401, or DNS), observed after the same bounded retry/backoff as
    the strict probe. Anything that could not be verified (429/5xx/timeout, and
    403 for lenient kinds) counts as reachable and is WARNed with its evidence.

    It used to be a single HEAD->GET pass with `except Exception: continue`, so a
    timeout or connection reset returned False and `check_links_resolve` reported
    "does not resolve" with no status and no attempt count. Measured (#143):
    PR #142's validate went red on
    `[readme] README.md: https://github.com/vllm-project/vllm does not resolve`
    — a live repo — while the same commit passed on master minutes earlier and was
    green on a re-run. One observation must not decide a link's existence.
    """
    if url in _LENIENT_CACHE:
        return _LENIENT_CACHE[url]
    status, detail = _probe(url, timeout)
    if status == LINK_DEAD:
        # 401/404/410/DNS are definitive. 403 is a bot-block: the content is
        # there, the probe was refused — lenient kinds accept it.
        ok = detail == "HTTP 403"
    else:
        if status == LINK_UNVERIFIED:
            print(f"  WARN: link unverified ({detail}): {url}")
        ok = True
    _LENIENT_CACHE[url] = ok
    return ok


def _unverified(url: str) -> bool:
    """True when the last strict probe of url never settled (429/5xx/timeout)."""
    return _LINK_CACHE.get(url) == LINK_UNVERIFIED


def _link_dead(url: str, strict: bool) -> bool:
    """True only when the link is DEFINITELY dead. A strict link that stays
    rate-limited / 5xx / timing out is unverified: warned about, not failed."""
    if _link_ok(url, strict=strict):
        return False
    return not (strict and _unverified(url))


def _extract_links(store: dict) -> list[tuple[str, str, str]]:
    """Collect (kind, owner, url) for every link in models.json + README + raw
    snapshots. kind is engine-registry|model-hf|format-hf|source_post|readme|raw."""
    out: list[tuple[str, str, str]] = []
    for k, v in store.get("engines", {}).items():
        if v.get("url"):
            out.append(("engine-registry", k, v["url"]))
    for m in store.get("models", []):
        mid = m.get("id", "?")
        if m.get("hf"):
            out.append(("model-hf", mid,
                        "https://huggingface.co/" + normalise_hf(m["hf"])))
        for f in m.get("formats", []):
            if f.get("hf"):
                out.append(("format-hf", mid,
                        "https://huggingface.co/" + normalise_hf(f["hf"])))
        for e in m.get("engines", []):
            if e.get("source_post"):
                out.append(("source_post", mid, e["source_post"]))
    if README.exists():
        for u in re.findall(r"https?://[^\s)\]>]+", README.read_text()):
            out.append(("readme", "README.md", u.rstrip(".,;:")))
    if RAW_DIR.exists():
        for rp in sorted(RAW_DIR.glob("*.json")):
            try:
                data = json.loads(rp.read_text())
            except Exception:  # noqa: BLE001
                continue
            for m in data.get("models", []):
                mid = m.get("id", "?")
                if m.get("hf"):
                    out.append(("raw-hf", f"{rp.name}/{mid}",
                            "https://huggingface.co/" + normalise_hf(m["hf"])))
                for e in m.get("engines", []):
                    if e.get("source_post"):
                        out.append(("raw-source_post", f"{rp.name}/{mid}", e["source_post"]))
    return out


def check_links_present(store: dict) -> None:
    """Every model must carry an HF link and every engine measurement an
    inference-server source_post link — in models.json AND in every raw search
    snapshot. A MISSING link (not just a dead one) fails here, so a search that
    drops hf/source_post is caught before it aggregates into models.json."""
    bad = 0
    for m in store.get("models", []):
        mid = m.get("id", "?")
        if not m.get("hf"):
            bad += 1
            fail(f"link-present: model '{mid}' missing HF link (hf)")
        for e in m.get("engines", []):
            if not e.get("source_post"):
                bad += 1
                fail(f"link-present: model '{mid}' engine '{e.get('engine')}' missing source_post link")
    if RAW_DIR.exists():
        for rp in sorted(RAW_DIR.glob("*.json")):
            try:
                data = json.loads(rp.read_text())
            except Exception:  # noqa: BLE001
                continue
            for m in data.get("models", []):
                mid = m.get("id", "?")
                if not m.get("hf"):
                    bad += 1
                    fail(f"link-present: {rp.name}/{mid} missing HF link (hf)")
                for e in m.get("engines", []):
                    if not e.get("source_post"):
                        bad += 1
                        fail(f"link-present: {rp.name}/{mid} engine '{e.get('engine')}' missing source_post link")
    if not bad:
        print(f"  OK: all models + raw snapshots carry HF + source_post links")


def check_links_resolve(store: dict) -> None:
    """Verify every link in models.json, README.md, and data/raw/*.json resolves
    (HTTP 2xx/3xx). A dead or wrong link fails CI. Known-good engine repo URLs
    and HF repo ids are auto-corrected in the store (so the repair round has a
    concrete repair); unknown dead links are reported for manual review."""
    links = _extract_links(store)
    if not links:
        print("  (no links to check)")
        return
    bad = 0
    fixed = 0
    unverified = 0
    # HF + engine/inference links must be STRICT 2xx (public model links that
    # must genuinely resolve). source_post (X mirror bot-blocks) and README links
    # are lenient (indeterminate 403/429/5xx is not a dead link).
    _STRICT_KINDS = {"model-hf", "format-hf", "raw-hf", "engine-registry"}
    for kind, owner, url in links:
        # QA: a known owner must point at its canonical link. A wrong-but-
        # resolving link (e.g. the fix-bot wrote a different model's HF id that
        # happens to return 200) is a FAILURE, not silently accepted — this is
        # how we verify a fixed link actually matches the model / inference
        # server, not just that it resolves.
        canonical = None
        canonical_id = None
        if kind == "engine-registry" and owner in KNOWN_ENGINE_URLS:
            canonical = KNOWN_ENGINE_URLS[owner]
        elif kind in ("model-hf", "format-hf"):
            canonical_id = _lookup_hf_id(owner)
            if canonical_id:
                canonical = "https://huggingface.co/" + normalise_hf(canonical_id)
        if canonical and url != canonical:
            strict = kind in _STRICT_KINDS
            if not _link_ok(canonical, strict=strict) and strict and _unverified(canonical):
                unverified += 1
                print(f"  WARN: [{kind}] {owner}: canonical {canonical} unverified (rate-limited/5xx); left as {url}")
                continue
            if _link_ok(canonical, strict=strict):
                # correct the store to the canonical link
                if kind == "engine-registry":
                    store["engines"][owner]["url"] = canonical
                else:
                    for m in store.get("models", []):
                        if m.get("id") == owner:
                            if kind == "model-hf":
                                m["hf"] = canonical_id
                            else:
                                for f in m.get("formats", []):
                                    if f.get("hf") and "https://huggingface.co/" + normalise_hf(f["hf"]) == url:
                                        f["hf"] = canonical_id
                fixed += 1
                print(f"  FIXED: {owner} {kind} {url} -> {canonical}")
                continue
            bad += 1
            fail(f"link: [{kind}] {owner}: {url} does not match known-good {canonical}")
            continue
        if not _link_dead(url, strict=(kind in _STRICT_KINDS)):
            if kind in _STRICT_KINDS and _unverified(url):
                unverified += 1
            continue
        bad += 1
        fail(f"link: [{kind}] {owner}: {url} does not resolve")
    if fixed:
        print(f"  auto-fixed {fixed} link(s) to known-good repos")
    if unverified:
        print(f"  WARN: {unverified} strict link(s) unverified (rate-limited/5xx/timeout after retries) — not counted as dead")
    if not bad:
        print(f"  OK: all {len(links)} links resolve ({fixed} auto-fixed, {unverified} unverified)")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--snapshot-dir", default=str(SNAPSHOT_DIR))
    ap.add_argument("--only", default="",
                    help="comma-separated subset of checks to run (e.g. data,schema,search,mapping,readme). "
                         "Empty = run all.")
    args = ap.parse_args()
    snap_dir = Path(args.snapshot_dir)
    only = {s.strip() for s in args.only.split(",") if s.strip()}

    if not DATA.exists():
        print("FAIL: data/models.json missing")
        return 1
    import update_trending as _ut
    store = _ut.load_store()

    checks = []
    def add(label, name, fn):
        if not only or name in only or label in only:
            checks.append((label, fn))

    # Every check is registered here under a STAGE name; the stage must be reachable
    # from a Makefile target CI runs (`_validate` runs them all; `_validate-data`,
    # `_validate-mapped`, `_validate-search`, `_validate-readme`, `_validate-links`
    # run `--only <stage>` subsets). tests/test_validate.py::test_every_check_is_wired
    # fails on a check that no stage runs or a stage no target selects — no dead
    # validator function may exist.
    add("no-removal guarantee", "removal", lambda: check_no_removal(store, snap_dir))
    add("additive-only (no key/value loss)", "removal", lambda: check_no_value_loss(store, snap_dir))
    add("no duplicate models", "data", lambda: check_no_duplicates(store))
    add("models.json order == README Most loved order", "data", lambda: check_models_order_matches_readme(store))
    add("vram_tier vocabulary (report only)", "data", lambda: check_vram_tier_vocabulary(store))
    add("vram_min vocabulary (report only)", "data", lambda: check_vram_min_vocabulary(store))
    add("vram-tier completeness audit (report only)", "data", lambda: check_vram_tier_audit(store))
    add("quant-tag coverage audit (report only)", "data", lambda: check_quant_tag_coverage(store))
    add("card gaps (report only)", "readme", lambda: check_card_gap_report(store))
    add("no duplicate engines", "data", lambda: check_no_duplicate_engines(store))
    add("tps starts with a numeric token", "data", lambda: check_tps_shape(store))
    add("hermes prompts are valid shell (dry-run)", "data", lambda: check_hermes_prompts())
    add("latest t/s surfaced", "data", lambda: check_latest_tps(store))
    add("supported engines", "data", lambda: check_supported_engines(store))
    add("engine aliases (model-specific forks)", "data", lambda: check_engine_aliases(store))
    add("registry holds only inference engines", "data", lambda: check_engine_kind(store))
    add("model fields + links", "schema", lambda: check_model_fields(store))
    add("schema conformance (model_contract.json)", "schema", lambda: check_schema(store))
    # The prose companion of the schema moves with it (issue #1394): stage `docs`,
    # reached by `_validate` (all stages) and `_validate-schema` (`--only schema,docs`).
    add("contract <-> prose sync (MODEL_CONTRACT.md vs model_contract.json)", "docs",
        lambda: check_contract_prose())
    add("measurements conformance (measurements_contract.json)", "schema", lambda: check_measurements_contract())
    add("posts conformance (posts_contract.json)", "schema", lambda: check_posts_contract())
    add("split flatten guard (flatten == store)", "schema", lambda: check_split_flatten(store))
    add("search/raw contract (search_contract.json)", "search", lambda: check_search_contract())
    add("raw -> models.json mapping", "mapping", lambda: check_raw_mapping(store))
    # The attribution exception mapping is data (issue #652): the mapping stage owns
    # the mapping checks, and `mapping` appears in `_validate-mapped`
    # (`--only search,mapping`) and `_validate`'s `--only data,schema,mapping,removal`.
    add("measurement alias map counterparts resolve", "mapping",
        lambda: check_measurement_alias_map(store, raw_dir=RAW_DIR))
    add("newline terminators", "data", lambda: check_newline_terminators())
    add("backend sort by t/s", "readme", lambda: check_backend_sort(store))
    add("README tables well-formed", "readme", lambda: check_readme_tables_wellformed(store))
    add("links present (HF + source_post in models + raw)", "links", lambda: check_links_present(store))
    add("links resolve (models.json + README + raw)", "links", lambda: check_links_resolve(store))
    add("README completeness", "readme", lambda: check_readme_has_all_models(store))
    add("JSON <-> README sync", "readme", lambda: check_readme_sync(store))
    add("measurements in their backend rows", "readme", lambda: check_readme_measurements(store))
    add("card-fit tables (what fits your card)", "readme", lambda: check_card_tables(store))
    add("trending for your card (tier-local trend)", "readme", lambda: check_card_trending(store))
    add("backends cover measurements", "data", lambda: check_backends_cover_measurements(store))
    add("post-signal coverage + fabricated-signal refusal", "data", lambda: check_post_signal(store))
    # A measurement whose text names a DIFFERENT model than its row (tech-debt #456/#468):
    # report only, because the shipped store holds one row written before the ingest
    # refusal and reding every PR for history it cannot repair is what #458/#459 refused.
    add("measurement attribution (report only)", "data", lambda: check_measurement_attribution(store))
    add("weight-gb contradiction (report only)", "data", lambda: check_weight_gb_contradictions(store))
    add("untraceable stated figures (fail unattributable, report the class)", "data",
        lambda: check_untraceable_figures(store))
    # One physical run under two engine names (issue #459): report only, because the
    # history predates the ingest refusal and cannot be repaired by reding every PR.
    add("duplicate-run scan (report only)", "data", lambda: check_duplicate_runs(store))
    add("same-post cross-model scan (report only)", "data", lambda: check_cross_model_attribution(store))
    # Cross-row duplicate measurements (issue #795): the same-post signature AND the
    # variant-pair signature FAIL unless the pair is justified as data through
    # `measurement_model_aliases`. Stage 'data' -> `_validate-data` (and `_validate`).
    add("no duplicate measurements (cross-row gate)", "data",
        lambda: check_no_duplicate_measurements(store))
    add("source-post readback (hard fields fail, prose report only)", "data",
        lambda: check_source_post_readback(store))
    # Model-level footprint copies (issue #934): the catalog copy must trace to the model's own
    # measurement rows or its raw captures; hard fields FAIL, engine_min_version report-only.
    # Stage 'data' -> `_validate-data` (and `_validate`).
    add("model footprint copy traces to captures (hard fail, prose report only)", "data",
        lambda: check_model_footprint_copy(store))
    add("most-loved in trend order", "readme", lambda: check_readme_ranking(store))
    add("README bot cadence matches the pinned crons", "readme", lambda: check_readme_bot_cadence(store))
    add("README engine links", "readme", lambda: check_readme_engine_links(store))
    add("README regenerated by make merge", "readme", lambda: check_readme_generated(store))

    for label, fn in checks:
        print(f"== QA: {label} ==")
        fn()

    if FAILURES:
        print(f"\nQA FAILED: {len(FAILURES)} issue(s)")
        return 1
    print("\nQA PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
