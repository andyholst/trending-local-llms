#!/usr/bin/env python3
"""Rule 6r / §8 must name the REGION-FIRST error block the real filer emits (issue #1578).

The two approved lines (architect design 7247445634, reviewer PROCESS PASS 7247542858) replace
stale "log order" claims. This module pins those exact bytes AND drives the REAL
`scripts/pipeline_failure_issue.py::extract_error_block` on the repo's real planted log, so the
documentation and the behaviour it describes are locked together. RED against the base blob, where
line 940 still carried `always presented in log order` and the §8 row `the block keeps log order`.
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "tests"))

import pipeline_failure_issue as F  # noqa: E402
import test_pipeline_failure_error_block as TP  # noqa: E402
import test_pipeline_failure_issue as PF  # noqa: E402

check = PF.check

#: Byte-exact approved clauses from design 7247445634 (fences 2 and 4 of that comment).
S6R_AFTER = (
    "     `FAIL:`/`PASSED … | FAILED 0` chatter ONLY for spare room, presented region-first "
    "(issue #1466): the failing region's own lines come FIRST (log order inside that region), "
    "lines from another step region follow ONE `[filer] … FILLER …` marker, never raw log-order chatter,"
)
S8_CLAUSE = (
    "and the block is presented region-first (issue #1466): the failing region's own lines "
    "come first, lines from another step region follow ONE `[filer] … FILLER …` marker — "
    "never raw log-order chatter,"
)
OLD_NEEDLES = ("always presented in log order", "the block keeps log order", "keeps log order")


def test_rulebook_names_region_first_at_both_approved_anchors() -> None:
    print("\n#1578: rule 6r:940 and the §8 guard row name region-first, never log order")
    raw = (ROOT / "AGENTS.md").read_bytes()
    lines = raw.decode("utf-8").split("\n")
    check("§6r line 940 is the approved AFTER fence byte-for-byte",
          len(lines) > 940 and lines[939] == S6R_AFTER,
          lines[939][:200] if len(lines) > 940 else "")
    check("§8 line 2448 carries the approved region-first clause",
          len(lines) > 2448 and S8_CLAUSE in lines[2447],
          lines[2447][-300:] if len(lines) > 2448 else "")
    check("the §8 row keeps 'never raw log-order chatter'",
          len(lines) > 2448 and "never raw log-order chatter" in lines[2447], "")
    for needle in OLD_NEEDLES:
        check(f"stale needle {needle!r} is gone", not any(needle in line for line in lines), needle)
    check("the §8 row keeps its four pipes", lines[2447].count("|") == 4,
          str(lines[2447].count("|")))
    check("no line inserted or deleted (no section drift)",
          len(lines) == 2530 and raw.count(b"\n") == 2529,
          f"{len(lines)} lines, {raw.count(bytes([10]))} LF")
    check("the file still ends with 0a", raw.endswith(b"\n"), "")


def test_real_filer_puts_the_failing_region_before_one_filler_marker() -> None:
    print("\n#1578: the documented region-first presentation is the REAL filer's output")
    block = F.extract_error_block(TP.MEASURED_LOG)
    filler = [i for i, line in enumerate(block) if line.startswith(F._FILLER_MARKER_PREFIX)]
    diag = [i for i, line in enumerate(block)
            if "OPENSPEC.md is stale" in line or "openspec-index-check] Error 1" in line
            or "exit code 2." in line]
    chatter = [i for i, line in enumerate(block)
               if "FAIL: m1" in line or "PASSED 199 | FAILED 0" in line]
    check("exactly ONE [filer] FILLER marker separates the regions", len(filler) == 1, str(filler))
    check("the failing region's own lines come first",
          bool(diag) and bool(filler) and max(diag) < filler[0], str(diag))
    check("other-step chatter follows the FILLER marker",
          bool(chatter) and bool(filler) and filler[0] < min(chatter), str(chatter[:5]))
    check("the marker names the region it kept and the lines it left out",
          len(filler) == 1 and "FILLER context" in block[filler[0]]
          and TP.FAILED_REGION in block[filler[0]],
          block[filler[0]] if filler else "")
    check("chatter never appears before the diagnosis",
          bool(diag) and bool(chatter) and max(diag) < min(chatter), "")


def main() -> int:
    test_rulebook_names_region_first_at_both_approved_anchors()
    test_real_filer_puts_the_failing_region_before_one_filler_marker()
    print(f"\nPASSED {PF._checks_passed} | FAILED {PF._checks_failed}")
    return 0 if PF._checks_failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
