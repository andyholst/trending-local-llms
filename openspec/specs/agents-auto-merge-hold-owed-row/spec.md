# agents-auto-merge-hold-owed-row Specification

## Purpose
Issue #1709 declared a §8 owed row for `test_auto_merge_holds_a_non_conforming_body`, a guard already shipped in `tests/test_workflows.py`, but the rulebook never named it. At base `3b7d6acd0f7068452817477c7d4ca04ba219baaa` the needle occurs 0 times in `AGENTS.md`, so `make owed-rows-check…

## Requirements

### Requirement: The §8 auto-merge row names the message-pattern hold guard

`AGENTS.md` §8 SHALL describe the message-pattern hold guard by extending the EXISTING `tests/test_workflows.py` / `test_auto_merge` / issue #787 row — never by adding a row — with the verbatim clause naming `test_auto_merge_holds_a_non_conforming_body` exactly once. The extension SHALL name the message-pattern hold contract: a non-conforming body can never be squashed because the hold step writes its verdict and the merge step is gated by that hold verdict, so a body the push gate refuses cannot land through auto-merge. No other `AGENTS.md` line, mixed-shape row wording, or schema/data/workflow/schedule change is introduced.

#### Scenario: The existing row is extended, not replaced by a new row

- **Given** `AGENTS.md` at base `3b7d6acd0f7068452817477c7d4ca04ba219baaa` with exactly one §8 row naming `tests/test_workflows.py` / `test_auto_merge` / issue #787 at line 2326
- **When** the authorized extension lands
- **Then** the tree diff is exactly one physical line changed at 2326, there is still exactly one row for that module, the row's pipe count is unchanged at 3, and every other `AGENTS.md` line is byte-identical
- **Test:** tests/test_owed_rows.py::test_a_landed_owed_row_is_reported_with_evidence

#### Scenario: The hold guard is named exactly once

- **Given** the landed §8 row
- **When** the rulebook is read for the guard's reviewable home
- **Then** `test_auto_merge_holds_a_non_conforming_body`, `message-pattern hold contract`, `a non-conforming body can never be squashed`, `gated by that hold verdict` and `PR #1708` each occur exactly once in `AGENTS.md`, and the owed-row ledger reports the #1709 needle as LANDED at `AGENTS.md:2326`
- **Test:** tests/test_owed_rows.py::test_a_landed_owed_row_is_reported_with_evidence

#### Scenario: A non-conforming body is held out of the squash message

- **Given** the live guard `tests/test_workflows.py::test_auto_merge_holds_a_non_conforming_body`, defined at line 1507 and called from `main()` at line 3648
- **When** the guard runs against the auto-merge path
- **Then** it enforces that a non-conforming body can never be squashed: the hold step writes its verdict and the merge step is gated by that verdict, so a body the push gate refuses cannot land through auto-merge
- **Test:** tests/test_workflows.py::test_auto_merge_holds_a_non_conforming_body
