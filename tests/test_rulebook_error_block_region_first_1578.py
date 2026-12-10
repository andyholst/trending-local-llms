#!/usr/bin/env python3
"""Rule 6r / §8 must name the REGION-FIRST error block the real filer emits (issue #1578).

The two approved lines (architect design 7247445634, reviewer PROCESS PASS 7247542858) replace
stale "log order" claims. This module pins those exact bytes AND drives the REAL
`scripts/pipeline_failure_issue.py::extract_error_block` on the repo's real planted log, so the
documentation and the behaviour it describes are locked together. RED against the base blob, where
line 940 still carried `always presented in log order` and the §8 row `the block keeps log order`.
The §8 row is found by its unique clause text, not by an absolute whole-file line: an approved
insertion in §4 (issue #1402) shifts §8 down without changing a byte of it.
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

#: Derived from the approved rulebook board, not from an absolute line number: the
#: clause sits this far inside §8 and §8's own length is byte-stable on base and head.
#: An insertion BEFORE §8 is tolerated; an edit INSIDE §8 still fails this module.
S8_CLAUSE_OFFSET_IN_SECTION = 157
S8_SECTION_LINES = 243


def test_rulebook_names_region_first_at_both_approved_anchors() -> None:
    print("\n#1578: rule 6r:940 and the §8 guard row name region-first, never log order")
    raw = (ROOT / "AGENTS.md").read_bytes()
    lines = raw.decode("utf-8").split("\n")
    check("§6r line 940 is the approved AFTER fence byte-for-byte",
          len(lines) > 940 and lines[939] == S6R_AFTER,
          lines[939][:200] if len(lines) > 940 else "")
    h8 = next((i for i, line in enumerate(lines)
               if line.startswith("## 8. Regression guards")), None)
    check("§8 heading is present", h8 is not None, "")
    clause_rows = [i for i, line in enumerate(lines) if S8_CLAUSE in line]
    check("the approved §8 region-first clause appears exactly once",
          len(clause_rows) == 1, str(clause_rows))
    row = clause_rows[0] if clause_rows else -1
    check("the clause row is INSIDE §8 (content anchor, not an absolute line)",
          h8 is not None and row > h8, f"§8 heading={h8} row={row}")
    check("the §8 row keeps 'never raw log-order chatter'",
          row >= 0 and "never raw log-order chatter" in lines[row], "")
    for needle in OLD_NEEDLES:
        check(f"stale needle {needle!r} is gone", not any(needle in line for line in lines), needle)
    check("the §8 row keeps its four pipes", row >= 0 and lines[row].count("|") == 4,
          str(lines[row].count("|")) if row >= 0 else "no row")
    s8_end = next((i for i in range((h8 or 0) + 1, len(lines))
                   if lines[i].startswith("## ")), len(lines))
    check("no §8 section drift (clause offset inside §8)",
          row - (h8 or 0) == S8_CLAUSE_OFFSET_IN_SECTION,
          f"offset={row - (h8 or 0)} expected={S8_CLAUSE_OFFSET_IN_SECTION}")
    check("no §8 section drift (section length)",
          s8_end - (h8 or 0) == S8_SECTION_LINES,
          f"length={s8_end - (h8 or 0)} expected={S8_SECTION_LINES}")
    check("the line split is consistent with the file's LFs",
          len(lines) - 1 == raw.count(b"\n"),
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
