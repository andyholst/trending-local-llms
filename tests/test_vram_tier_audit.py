#!/usr/bin/env python3
"""The per-VRAM-tier completeness + freshness audit (issue #1902).

The owner directive of 2026-12-10 asks that every VRAM tier answer what a card
needs in RAM and weight — and that the tier tables cannot silently rot (#1234's
class: a row whose capture aged out while the row itself stayed, rule 3). This
module pins the two artifacts that do it:

- `scripts/validate.py::check_vram_tier_audit` — REPORT ONLY, registered in the
  `data` stage of the validator's stage map, so every `make validate` re-runs it
  (the refresh pipeline's aggregate job runs `make validate`; rule 6d/6m wiring is
  proven by `tests/test_validate.py::test_every_check_is_wired_to_a_stage_and_a_makefile_target`).
- `update_trending.render_readme`'s explicit unmeasured-RAM flag (issue #1902
  Done-when 2): the README states how many rows carry no measured `system_ram_min`
  — unmeasured, never invented (rule 2) — and points at the audit that enumerates
  them.

It is RED on the base revision (the check does not exist there — the module raises
AttributeError on `V.check_vram_tier_audit`) and GREEN on this change.
`scripts/run_tests.sh` globs it into `make test`; the owed AGENTS.md §8 row for this
module is declared in `findings/1902.md` (rule 3c — AGENTS.md is protected in a
headless leg).
"""
from __future__ import annotations

import contextlib
import io
import json
import re
import sys
from datetime import date, datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import validate as V  # noqa: E402
import update_trending as UT  # noqa: E402

TODAY = datetime(2026, 10, 1, tzinfo=timezone.utc)
AS_OF = date(2026, 12, 10)  # the audit's injected staleness reference (issue #1902)
_PASS = 0
_FAIL = 0


def check(name, cond, detail: object = ""):
    global _PASS, _FAIL
    if cond:
        _PASS += 1
        print(f"  ok  {name}")
    else:
        _FAIL += 1
        print(f"  FAIL {name}" + (f"  [{detail}]" if detail else ""))


def _fixture_store() -> dict:
    """A known store: one row per gap class, so every count is pinned by hand."""
    engines = {"llama.cpp": {"backend": "CUDA / CPU / Metal", "note": "n",
                             "url": "https://github.com/ggml-org/llama.cpp"}}

    def _m(mid, tier, last_seen, **kw):
        m = {
            "id": mid, "name": mid, "full_name": mid, "type": "LLM", "license": "Apache 2.0",
            "params": "8B", "hf": f"org/{mid}", "vram_tier": tier, "vram_min": "8GB",
            "backends": ["CUDA"], "supported_engines": ["llama.cpp"],
            "formats": [{"name": mid, "hf": f"org/{mid}"}], "why": "w",
            "engines": [{"engine": "llama.cpp", "tps": "50", "hardware": "RTX 4070",
                         "quant": "Q4_K_M", "date": last_seen,
                         "source_post": "https://lightbrd.com/x"}],
            "last_seen": last_seen,
            "engagement": {"likes": 0, "comments": 0, "views": 0,
                           "last_7d_likes": 0, "seen_posts": []},
        }
        m.update(kw)
        return m

    return {"engines": engines, "models": [
        # 16GB tier: fresh, no RAM floor, no weight ...
        _m("fresh-no-ram", "16GB", "2026-12-01"),
        # ... and stale (2026-01-01 < cutoff 2026-11-10), with a RAM floor but no weight
        _m("stale-no-weight", "16GB", "2026-01-01", system_ram_min="32GB"),
        # a row whose tier was never stated, complete otherwise
        _m("not-stated", "not stated", "2026-12-01", system_ram_min="32GB", weight_gb="5GB"),
    ]}


def _run_audit(store: dict, as_of: date) -> str:
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        V.check_vram_tier_audit(store, as_of=as_of)
    return out.getvalue()


def test_the_audit_check_exists_and_is_report_only():
    """The check exists and never appends to FAILURES — it is a report, not a gate."""
    check("audit: the validator defines check_vram_tier_audit",
          hasattr(V, "check_vram_tier_audit"), "attribute missing on the base revision")
    if not hasattr(V, "check_vram_tier_audit"):
        return
    before = len(V.FAILURES)
    _run_audit(_fixture_store(), AS_OF)
    check("audit: report-only — FAILURES untouched", len(V.FAILURES) == before,
          str(V.FAILURES[before:]))


def test_the_audit_names_every_gap_class_on_a_known_store():
    """Every Done-when gap class is counted and named on the fixture store."""
    if not hasattr(V, "check_vram_tier_audit"):
        check("audit: gap classes named", False, "check_vram_tier_audit missing on the base revision")
        return
    out = _run_audit(_fixture_store(), AS_OF)
    check("audit: the 16GB tier line counts both gap rows",
          "16GB: 2 row(s) — no RAM floor: 1, no weight: 2, capture older than 30d: 1" in out,
          out)
    check("audit: the not-stated tier is its own line",
          "not stated: 1 row(s)" in out, out)
    check("audit: the no-RAM row is named", "no RAM floor: fresh-no-ram" in out, out)
    check("audit: the stale row is named", "stale capture: stale-no-weight" in out, out)
    check("audit: the TOTAL line sums the classes",
          "TOTAL: no RAM floor: 1, no weight: 2, capture older than 30d: 1, tier not stated: 1" in out,
          out)


def test_the_audit_against_the_real_store_matches_an_independent_count():
    """The report on data/models.json matches counts computed independently (no hardcode)."""
    if not hasattr(V, "check_vram_tier_audit"):
        check("audit: real-store counts", False, "check_vram_tier_audit missing on the base revision")
        return
    store = json.loads((ROOT / "data" / "models.json").read_text(encoding="utf-8"))
    models = store["models"] if isinstance(store, dict) else store
    exp_ram = sum(1 for m in models if not m.get("system_ram_min"))
    exp_weight = sum(1 for m in models if not m.get("weight_gb"))
    out = _run_audit(store, AS_OF)
    check("audit: real-store TOTAL RAM count matches the independent count",
          f"TOTAL: no RAM floor: {exp_ram}," in out, f"expected {exp_ram}, got: {out[-200:]}")
    check("audit: real-store TOTAL weight count matches the independent count",
          f"no weight: {exp_weight}," in out, f"expected {exp_weight}")


def test_the_readme_flags_unmeasured_ram_floors():
    """render_readme states the unmeasured-RAM count (Done-when 2) and carries no date."""
    s = _fixture_store()
    md = UT.render_readme(s, TODAY)
    exp = sum(1 for m in s["models"] if not m.get("system_ram_min"))
    flag = f"**RAM floors are stated where a post measured them**: {exp} of {len(s['models'])} model rows"
    check("readme: the unmeasured-RAM flag is rendered with the right count", flag in md, md[:400])
    check("readme: the flag points at the per-tier audit",
          "per-tier audit (`make validate`, data stage) enumerates every gap by tier" in md, md[:400])
    line = next((ln for ln in md.splitlines() if ln.startswith("**RAM floors")), "")
    check("readme: the flag paragraph carries no date (date-stable)",
          line and not re.search(r"\d{4}-\d{2}-\d{2}", line), line)


def main() -> int:
    print("vram-tier completeness + freshness audit (issue #1902)")
    test_the_audit_check_exists_and_is_report_only()
    test_the_audit_names_every_gap_class_on_a_known_store()
    test_the_audit_against_the_real_store_matches_an_independent_count()
    test_the_readme_flags_unmeasured_ram_floors()
    print(f"\nPASSED {_PASS} | FAILED {_FAIL}")
    return 1 if _FAIL else 0


if __name__ == "__main__":
    raise SystemExit(main())
