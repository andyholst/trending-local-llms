# Proposal: agents-8-slice-resolution-row-1796

Issue: #1796
PR: #1877

## Why

`tests/test_file_findings.py` shipped the slice-resolution guards in PR #1794 —
canonical findings file wins, exactly one `findings/<issue>-*.md` slice stands in,
zero keeps the loud missing-file failure, two or more is a loud ambiguity naming
every match. `AGENTS.md` §8, the table that states what each guard catches, still
names only the earlier per-issue/filing behaviours on that module's row at line
2381. A later edit can drop the one slice rule with no reviewable row to lose it
from — the rule-6h harm recorded in `findings/1778.md`. Measured at the fetched
base `3b7d6acd0f7068452817477c7d4ca04ba219baaa`: each of the two guard names
occurs 0 times in `AGENTS.md`, and the owed-row ledger reports
`#1796 section=8 needle='test_slice_resolution_covers_the_three_measured_shapes' OUTSTANDING`.

This is the rule-3c-declared §8 row. The architect filed a byte-exact design
(`7245688898`), corrected it (`7245721854`) after finding that the first AFTER
fence dropped the existing third prepush test name, and the reviewer signed a
PROCESS PASS (`7245885381`) on the CORRECTED fence only. This landing applies
that approved text VERBATIM. The implementer held when the base moved from
`cc984dae` to `3b7d6acd`; the planner re-dispatched that base (`7246041377`)
after confirming the row is byte-identical at both shas.

## What Changes

- Extend the EXISTING §8 row for `tests/test_file_findings.py` at `AGENTS.md:2381`
  IN PLACE — one physical line, no second row. Keep every earlier character of
  the row (including all three prepush test names) byte-identical, and replace
  only its trailing ` |` with the approved clause naming the one slice-resolution
  rule (canonical wins, one slice stands in, ambiguity is loud; never a guess —
  set `--path` to the slice this PR owns) and its two guard tests.
- Add `findings/1796.md` recording the owed-row marker and the byte-exact provenance.
- List this change in `OPENSPEC.md` by regeneration, never by hand.

§8 ONLY. No §7b bullet, no clause appended to the shared `Rule 3c note`, no new
guard code, and no change to `tests/test_file_findings.py`: both tests already
ship and are green. The row documents behaviour PR #1794 already landed.

## Impact

Rulebook prose plus a findings record. No data, contract, schema, API, table
shape, workflow, label or schedule change; the diff is additive within ONE
existing table cell. Pipe count stays 3, each new needle occurs exactly once,
the file still ends `0a`, and no other AGENTS.md line changes. The real ledger
moves `OUTSTANDING` → `LANDED AGENTS.md:2381`. The protected-file write is
signed off under rule 3c: owner authorization on #1796 and harness gate off
with backups recorded on #1841.

## Not covered

- No second row and no reword of the other `tests/test_file_findings.py` row (line 2484).
- No rework of the design: the corrected fence is copied verbatim, not retyped.
- No test verdict of our own: `tll-tester` owns the acceptance-criteria verdict.
- The pre-existing `#1581 section=6r NO SUCH SECTION` ledger problem is out of scope.
