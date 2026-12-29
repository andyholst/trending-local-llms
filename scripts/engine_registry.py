#!/usr/bin/env python3
"""Engine registry: classify + auto-register new inference engines at ingest.

A search that finds a measurement on an engine missing from the registry used
to fail only at PR CI ("engine 'X' has no repo url in engines registry") and
cost a fix-bot LLM round that repeated the search — and nothing stopped a
harness / agent framework / app from being registered as an inference engine
(refresh PR #72: 'DeepSeekHarness' -> deepseek-ai/deepseek-harness, "Everything
is a Plugin", an agent harness).

Now the search agent records the engine's GitHub repo as `engine_repo` on the
measurement, and at ingest:
  - classify_repo(meta) -> ("engine" | "not-engine" | "unknown", reason) from
    the GitHub repo's description, topics and name. A not-engine signal always
    wins over an engine signal.
  - register_new_engines() registers a NEW engine only when its engine_repo is
    a reachable github.com repo classified "engine" (backend inferred from its
    measurements, note cites the source post, auto=true). "not-engine" and
    "unknown" are NEVER registered: validation keeps failing and a human /
    the implementer's repair loop decides.
  - engine_repo is stripped from measurements (the store contract never sees it).

CLI (issue #972):
  python3 scripts/engine_registry.py --check-raw data/raw   # unregistered engines in raw snapshots
  A WARN first seen within --refresh-window-days (default 7 = one refresh) is
  new: report-only, exit 0. A WARN first seen older (oldest dated capture
  naming it) is a REPEAT: the check FAILS until a human registers the engine,
  declares the spelling in ENGINE_NAME_ALIASES, or declines it in NON_ENGINE_*.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import urllib.error
import urllib.request
from datetime import date, datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# Known NOT-inference-engine repos / names. The validator (check_engine_kind)
# fails a registry entry that matches; extend when one slips through.
NON_ENGINE_REPOS = {
    "deepseek-ai/deepseek-harness",
}
NON_ENGINE_NAMES = {
    "deepseekharness",
}

#: The engine SPELLING map — ONE definition (issue #795, rule 6d). A raw capture
#: that names one of these keys stores its figures under the VALUE (a registered
#: engine); the key itself is never registered. An alias only resolves when its
#: target IS in the engine registry — an alias to a missing engine keeps the loud
#: WARN, so this map can never hide a genuinely unknown engine. Each entry states
#: its decision:
#: - 'mlx.fast': the spelling 49 raw search snapshots use for the engine the
#:   registry knows as 'MLX-fast (Bonsai 2)'
#:   (github.com/Layr-Labs/mlxfast-bonsai2-27b-engine). Without the map it
#:   decides 'no-repo' on every `make engine-check` run forever; the figure is
#:   the same engine under two spellings.
#: - 'Bonsai Oryon': PACKAGING, not an engine (issue #795 decision):
#:   github.com/SatoruGoj0/Bonsai-Oryon packages PrismML's llama.cpp fork + ggml
#:   as one .deb — `classify_repo` answers 'unknown: no inference-engine signal',
#:   and the rule is that harnesses/apps are never engines. Its captured figures
#:   (e.g. 34.8 t/s prompt processing on a Lenovo Snapdragon X laptop,
#:   th3ycallmeibra/status/2111135412119117896) re-home to
#:   'llama.cpp (PrismML fork)' — the engine that actually produced them.
ENGINE_NAME_ALIASES = {
    "mlx.fast": "MLX-fast (Bonsai 2)",
    "Bonsai Oryon": "llama.cpp (PrismML fork)",
    # The post names StairCut as the decoding technique; the registered runtime
    # is TandemLLM. Keep the raw spelling from becoming a stale REPEAT WARN.
    "StairCut": "TandemLLM",
}


def canonical_engine_name(name: object, registry: dict | None = None) -> str:
    """The registry name a captured engine spelling stores under (issue #795).

    The alias applies only when the target IS registered — an unregistered target
    keeps the raw name so the classification still WARNs loudly (the spelling map
    resolves known spellings; it never hides an unknown engine)."""
    raw = str(name or "")
    canon = ENGINE_NAME_ALIASES.get(raw)
    if canon and (registry is None or canon in (registry or {})):
        return canon
    return raw


# STRONG not-engine signals always win: these repos are never inference
# engines even when they mention one ("agent framework on top of vLLM").
_NOT_ENGINE = re.compile(
    r"\b(harness|agent(?:ic)? framework|agents? sdk|agent platform|plugins?|plug-ins?|"
    r"benchmark(?:ing)? suite|benchmarks for|"
    r"leaderboard|eval(?:uation)? (?:framework|harness|suite)|prompt library|awesome list|dataset)\b", re.I)
# APP not-engine signals: a chat/web UI or app is not an engine ("desktop app
# chat UI, supports llama.cpp") — UNLESS the repo explicitly calls itself an
# inference server/engine/runtime. mlx-serve ("Native LLM inference server for
# Apple Silicon ... Zig backend, Swift frontend macOS app") ships a GUI next to
# its server and was refused on 'frontend' (refresh PR #80).
_APP_NOT_ENGINE = re.compile(
    r"\b(chat ?ui|web ?ui|frontend|front-end|desktop app|mobile app|chat app|chatbot app)\b", re.I)
_SELF_ENGINE = re.compile(
    r"\b(?:llm |model )?inference (?:engine|server|runtime)\b|\b(?:llm )?serving engine\b", re.I)
# WEAK not-engine signal: a bare 'benchmark' only counts when there is no
# engine signal — 'MLX inference speedup benchmark engine' (MLX-fast Bonsai 2,
# a registered engine) is an engine.
_WEAK_NOT_ENGINE = re.compile(r"\bbenchmark(?:s|ing)?\b", re.I)
_ENGINE = re.compile(
    r"\b(inference (?:engine|server|runtime|framework|library)|llm (?:inference|serving|runtime|engine)|"
    r"serving (?:engine|framework|system)|model serving|runtime for (?:llms?|language models)|"
    r"gguf|ggml|llama\.cpp|bitnet|cuda kernels?|metal kernels?|quantized inference|"
    r"speculative decoding|token(?:s)? per second|tensorrt|mlx|onnx runtime|vllm|sglang|"
    r"rocm|hip kernels?|vulkan (?:backend|inference|compute))\b", re.I)
# Author-declared ENGINE topics — the exception to "a strong not-engine signal
# always wins", and the same shape as the app rule above: a repo that SHIPS an
# inference engine next to a bundled layer is an engine. 0xBakeer/TandemLLM
# describes itself as "An environment where open models work as agents: a
# first-level harness with routing, skills, memory and sandboxed tools, on an
# engine that drafts and verifies its own tokens" while its own TOPICS are
# `inference-engine`, `llm-inference` — and the post it came from says
# "TandemLLM: Combining AI Agents and Inference in One Stack … using StairCut
# speculative decoding to speed up Qwen3.8-27B" (issue: the refresh recorded the
# TECHNIQUE as the engine, `StairCut`, because the classifier refused the repo
# the post actually names). The deny-list still wins, and a harness that does
# NOT declare an engine in its topics stays refused.
_TOPIC_ENGINE = re.compile(
    r"\b(inference[ -]engine|inference[ -]server|llm[ -]inference|model[ -]serving)\b", re.I)


def repo_slug(url: str) -> str | None:
    """'https://github.com/Owner/Repo(.git)(/...)' -> 'owner/repo' (lowercase); else None."""
    m = re.match(r"^https?://(?:www\.)?github\.com/([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+?)(?:\.git)?(?:[/?#].*)?$",
                 (url or "").strip())
    return f"{m.group(1)}/{m.group(2)}".lower() if m else None


def classify_repo(meta: dict | None, name: str = "") -> tuple[str, str]:
    """Decide whether a GitHub repo is an inference engine.
    `meta` is the GitHub repo JSON (full_name, description, topics) or None."""
    if not meta:
        return "unknown", "no repo metadata"
    slug = (meta.get("full_name") or "").lower()
    if slug in NON_ENGINE_REPOS or re.sub(r"[^a-z0-9]", "", name.lower()) in NON_ENGINE_NAMES:
        return "not-engine", "listed in NON_ENGINE_REPOS / NON_ENGINE_NAMES"
    text = " ".join([meta.get("full_name") or "", meta.get("description") or "",
                     " ".join(t.replace("-", " ") for t in (meta.get("topics") or []))])
    neg = _NOT_ENGINE.search(text)
    if neg:
        # A repo whose own TOPICS declare an inference engine is an engine even
        # when the description also names a bundled harness (see _TOPIC_ENGINE);
        # the deny-list above still wins, and a harness with no engine topic
        # stays refused.
        topics = " ".join(t.replace("-", " ") for t in (meta.get("topics") or []))
        own_topic = _TOPIC_ENGINE.search(topics)
        if own_topic:
            return "engine", (f"repo declares an {own_topic.group(0).lower()!r} in its topics "
                              f"(its {neg.group(0).lower()!r} is a bundled layer)")
        return "not-engine", f"repo describes a {neg.group(0).lower()!r}, not an inference engine"
    app = _APP_NOT_ENGINE.search(text)
    if app:
        own = _SELF_ENGINE.search(meta.get("description") or "")
        if not own:
            return "not-engine", f"repo describes a {app.group(0).lower()!r}, not an inference engine"
        return "engine", f"repo calls itself an {own.group(0).lower()!r} (its {app.group(0).lower()!r} is a bundled app)"
    pos = _ENGINE.search(text)
    if pos:
        return "engine", f"repo describes {pos.group(0).lower()!r}"
    weak = _WEAK_NOT_ENGINE.search(text)
    if weak:
        return "not-engine", f"repo describes a {weak.group(0).lower()!r} and no inference engine"
    return "unknown", "no inference-engine signal in description/topics"


# Registry key pattern — single source: data/model_contract.json propertyNames.
def _registry_name_pattern() -> re.Pattern:
    try:
        c = json.loads((ROOT / "data" / "model_contract.json").read_text())
        return re.compile(c["properties"]["engines"]["propertyNames"]["pattern"])
    except Exception:  # noqa: BLE001
        return re.compile(r"^[A-Za-z0-9 ._()-]+$")


def fetch_repo_meta(url: str) -> dict | None:
    """GitHub repo metadata for a github.com URL, or None (not GitHub / 404 /
    error). Offline mode: ENGINE_REGISTRY_META_FILE points at a JSON
    {"repos": {"owner/repo": meta}} cache (tests and dry runs)."""
    slug = repo_slug(url)
    if not slug:
        return None
    cache = os.environ.get("ENGINE_REGISTRY_META_FILE")
    if cache:
        repos = {k.lower(): v for k, v in json.loads(Path(cache).read_text()).get("repos", {}).items()}
        return repos.get(slug)
    req = urllib.request.Request(f"https://api.github.com/repos/{slug}",
                                 headers={"Accept": "application/vnd.github+json",
                                          "User-Agent": "trending-local-llms-engine-registry"})
    tok = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
    if tok:
        req.add_header("Authorization", f"Bearer {tok}")
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return json.loads(r.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, ValueError):
        return None


def _infer_backend(measurements: list[dict]) -> str:
    sys.path.insert(0, str(ROOT / "scripts"))
    try:
        import update_trending as ut
    finally:
        sys.path.pop(0)
    # One backend -> that backend; several -> joined in the canonical order
    # (ut.join_backends: 'CUDA / ROCm', 'CUDA / ROCm / Metal', 'CUDA / CPU /
    # Metal' ...), exactly the values the contract's backend enum allows.
    # An AMD-only engine therefore registers as 'ROCm', never 'CUDA'.
    return ut.join_backends(ut.measurement_backend(e) for e in measurements) or "CUDA"


def register_new_engines(store: dict, models: list[dict], fetch=fetch_repo_meta) -> list[dict]:
    """Register NEW engines found in raw `models` when their engine_repo is a
    reachable GitHub repo classified as an inference engine. Strips
    engine_repo from every measurement. Returns one decision per new engine:
    {engine, repo, decision: registered|not-engine|unknown|no-repo|unreachable, reason}."""
    reg = store.setdefault("engines", {})
    by_engine: dict[str, list[tuple[dict, dict]]] = {}
    for m in models:
        for e in m.get("engines", []) or []:
            name = e.get("engine")
            if name and name not in reg:
                # A declared spelling of an ALREADY-registered engine (issue #795):
                # the figure re-homes to the registry name at ingest
                # (update_trending.apply_engine_aliases); classifying the spelling as
                # a new engine would WARN forever ('mlx.fast': no-repo). An alias
                # whose target is NOT registered falls through — the WARN stays loud.
                canon = canonical_engine_name(name, reg)
                if canon != name:
                    continue
                by_engine.setdefault(name, []).append((m, e))
    out = []
    name_ok = _registry_name_pattern()
    for name, rows in by_engine.items():
        repos = [e.get("engine_repo") for _, e in rows if e.get("engine_repo")]
        repo = repos[0] if repos else ""
        meas = [e for _, e in rows]
        post = next((e.get("source_post") for e in meas if e.get("source_post")), "")
        slugs = sorted({repo_slug(r) or r for r in repos})
        if not name_ok.match(name):
            out.append({"engine": name, "repo": repo, "decision": "invalid-name",
                        "reason": f"engine name does not match the registry pattern {name_ok.pattern}"})
            continue
        if len(slugs) > 1:
            out.append({"engine": name, "repo": ", ".join(slugs), "decision": "conflict",
                        "reason": "measurements give different engine_repo values"})
            continue
        if not repo:
            out.append({"engine": name, "repo": "", "decision": "no-repo",
                        "reason": "search did not record engine_repo"})
            continue
        if not repo_slug(repo):
            out.append({"engine": name, "repo": repo, "decision": "unknown",
                        "reason": "engine_repo is not a github.com repository URL"})
            continue
        meta = fetch(repo)
        if meta is None:
            out.append({"engine": name, "repo": repo, "decision": "unreachable",
                        "reason": "GitHub repo not found / unreachable"})
            continue
        kind, why = classify_repo(meta, name)
        if kind != "engine":
            out.append({"engine": name, "repo": repo, "decision": kind, "reason": why})
            continue
        url = "https://github.com/" + (meta.get("full_name") or repo_slug(repo) or "")
        desc = (meta.get("description") or "").strip()
        reg[name] = {
            "backend": _infer_backend(meas),
            "url": url,
            "note": (f"Auto-registered from {post}" if post else "Auto-registered")
                    + (f" — {desc[:120]}" if desc else ""),
            "auto": True,
        }
        out.append({"engine": name, "repo": url, "decision": "registered", "reason": why})
    for m in models:
        for e in m.get("engines", []) or []:
            e.pop("engine_repo", None)
    return out


def check_raw(raw_dir: Path, store: dict, fetch=fetch_repo_meta) -> list[dict]:
    """Report (never write) what register_new_engines would decide for the raw snapshots."""
    models = []
    for f in sorted(raw_dir.glob("*.json")):
        try:
            models += json.loads(f.read_text()).get("models", [])
        except Exception:  # noqa: BLE001
            continue
    shadow = {"engines": dict(store.get("engines", {}))}
    return register_new_engines(shadow, json.loads(json.dumps(models)), fetch=fetch)


META_FIXTURE = ROOT / "tests" / "fixtures" / "github_meta.json"


def capture_meta(store: dict, path: Path = META_FIXTURE, fetch=fetch_repo_meta) -> list[str]:
    """Record GitHub metadata for every REGISTERED engine the offline fixture
    lacks, and return the slugs added.

    `tests/fixtures/github_meta.json` is what the classifier is tested against
    offline ("a registered engine is never refused"), so a refresh that
    auto-registers a new engine makes `make test` fail while `make validate`
    stays green — measured on PR #330, which registered TokenSpeed and Magnitude
    (issue #334). Ingest already FETCHES this metadata to classify the engine
    (`register_new_engines` -> `fetch_repo_meta`); this keeps the fixture in step
    with the registry instead of leaving it to a hand edit. Writes only when
    something was missing, and never invents an entry for a repo it could not
    read."""
    doc = json.loads(path.read_text()) if path.exists() else {"repos": {}}
    repos = doc.setdefault("repos", {})
    have = {k.lower() for k in repos}
    added: list[str] = []
    for name, v in sorted(store.get("engines", {}).items()):
        url = v.get("url", "") if isinstance(v, dict) else ""
        slug = repo_slug(url)
        if not slug or slug in have:
            continue
        meta = fetch(url)
        if not isinstance(meta, dict):
            print(f"[engine-meta] WARN {name!r}: no GitHub metadata for {slug} — fixture left alone")
            continue
        repos[slug] = {"full_name": meta.get("full_name") or slug,
                       "description": meta.get("description") or "",
                       "topics": meta.get("topics") or []}
        added.append(slug)
    if added:
        doc["repos"] = dict(sorted(repos.items()))
        path.write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n")
    return added


#: A raw capture's filename carries its search-time date (`<backend>-YYYYMMDD-HHMMSS.json`,
#: written once by the search leg and never rewritten — rule 3b), so the OLDEST dated
#: capture naming an engine spelling is its verifiable FIRST SEEN date (issue #972).
_DATE_CAPTURE = re.compile(r"-([0-9]{8})-[0-9]{6}\.json$")

#: The reason classify_repo gives for a spelling a human already declined in the tree.
#: A declared refusal is SETTLED: it is not an unresolved WARN, it is a recorded decision.
DECLINED_REASON = "listed in NON_ENGINE_REPOS / NON_ENGINE_NAMES"


def capture_date(name: str) -> "date | None":
    """The capture date encoded in a raw snapshot filename ('cpu-20261002-103802.json'
    -> date(2026, 10, 2)); None for a capture whose filename carries no date."""
    m = _DATE_CAPTURE.search(name)
    if not m:
        return None
    try:
        return datetime.strptime(m.group(1), "%Y%m%d").date()
    except ValueError:
        return None


def engine_first_seen(raw_dir: Path, names: set[str]) -> dict[str, "date | None"]:
    """For each engine name, the OLDEST dated capture date that mentions it. A name
    present only in UNDATED captures maps to None: its age cannot be proven from the
    store, so it is reported but never counted as a repeat (issue #972)."""
    seen: dict[str, "date | None"] = {}
    dated: set[str] = set()
    for f in sorted(raw_dir.glob("*.json")):
        d = capture_date(f.name)
        try:
            models = json.loads(f.read_text()).get("models", [])
        except Exception:  # noqa: BLE001
            continue
        for m in models:
            for e in m.get("engines", []) or []:
                name = e.get("engine")
                if name not in names:
                    continue
                if d is None:
                    seen.setdefault(name, None)
                    continue
                dated.add(name)
                cur = seen.get(name)
                if cur is None or d < cur:
                    seen[name] = d
    for name in seen:
        if name in dated and seen[name] is None:
            seen[name] = None  # unreachable by construction; keeps the None case honest
    return seen


def decision_settled(d: dict) -> bool:
    """A decision that is already RESOLVED: the engine is registered, or a human
    declined the spelling in NON_ENGINE_REPOS / NON_ENGINE_NAMES. Only unsettled
    decisions are WARNs a repeat window can make fail (issue #972)."""
    return d["decision"] == "registered" or (
        d["decision"] == "not-engine" and DECLINED_REASON in d["reason"])


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--check-raw", metavar="DIR")
    ap.add_argument("--capture-meta", action="store_true",
                    help="record GitHub metadata for every registered engine the offline "
                         "test fixture lacks (issue #334)")
    ap.add_argument("--meta-file", default=str(META_FIXTURE))
    ap.add_argument("--store", default=str(Path(os.environ.get("TRENDING_DATA_DIR", ROOT / "data")) / "models.json"))
    ap.add_argument("--refresh-window-days", type=int, default=7,
                    help="a WARN first seen within this many days is NEW (report-only); "
                         "first seen OLDER is a repeat past one refresh and FAILS the check "
                         "(issue #972). Default 7 = the weekly refresh cadence.")
    ap.add_argument("--now", default="", metavar="YYYY-MM-DD",
                    help="override today's date (deterministic runs and tests)")
    args = ap.parse_args()
    store = json.loads(Path(args.store).read_text())
    if args.capture_meta:
        added = capture_meta(store, Path(args.meta_file))
        for slug in added:
            print(f"[engine-meta] captured {slug}")
        if not added:
            print("[engine-meta] OK: the offline fixture already covers every registered engine")
        return 0
    if not args.check_raw:
        ap.error("one of --check-raw DIR or --capture-meta is required")
    raw_dir = Path(args.check_raw)
    decisions = check_raw(raw_dir, store)
    if not decisions:
        print("[engine-check] OK: every engine in the raw snapshots is registered (or auto-registrable)")
        return 0
    window = args.refresh_window_days
    now = date.fromisoformat(args.now) if args.now else datetime.now(timezone.utc).date()
    warn_names = {d["engine"] for d in decisions if not decision_settled(d)}
    first_seen = engine_first_seen(raw_dir, warn_names)
    repeats: list[dict] = []
    for d in decisions:
        suffix = ""
        if decision_settled(d):
            flag = "OK  "
            if d["decision"] != "registered":
                suffix = " (declared refusal — settled)"
        else:
            fs = first_seen.get(d["engine"])
            if fs is None:
                flag = "WARN"
                suffix = " [first seen unknown: named only in undated captures]"
            else:
                age = (now - fs).days
                if age > window:
                    flag = "WARN"
                    suffix = f" [first seen {fs.isoformat()}, {age}d old: REPEAT past one refresh ({window}d)]"
                    repeats.append(d)
                else:
                    flag = "WARN"
                    suffix = f" [first seen {fs.isoformat()}, {age}d old: new within one refresh]"
        print(f"[engine-check] {flag} {d['engine']!r}: {d['decision']} — {d['reason']}"
              + (f" ({d['repo']})" if d["repo"] else "") + suffix)
    bad = [d for d in decisions if not decision_settled(d)]
    if bad:
        print(f"[engine-check] {len(bad)} engine(s) will FAIL validation unless registered by a human or the implementer's repair loop "
              f"(harnesses/apps/benchmarks must not be registered).")
    if repeats:
        names = ", ".join(sorted({d["engine"] for d in repeats}))
        print(f"[engine-check] FAIL: {len(repeats)} engine(s) have WARNed for longer than one refresh "
              f"({window}d): {names} — a repeat must be RESOLVED before the next refresh: register the engine, "
              f"declare its spelling in engine_registry.ENGINE_NAME_ALIASES, or decline it in "
              f"NON_ENGINE_REPOS / NON_ENGINE_NAMES.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
