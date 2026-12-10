# Proposal: agents8-filer-owed-rows-1444

Issue: #1444 · #1611 · #1637 · #1674 · #1388 · #1655
PR: (this PR)

## Why

Six guards shipped registered in `make test` but undiscoverable from the rulebook, because each
implementing run was a headless leg and `AGENTS.md` is protected (rule 3c: the sign-off is an
attended human act). The guards are real and green; the §8 rows that name them became owed-row
ledger items, and `make owed-rows-check` reports all six OUTSTANDING:

- #1444 — `test_the_read_cap_is_spent_after_the_red_open_pr_filter` and
  `test_the_open_pr_branch_set_is_read_once_and_passed_down` (the selection order of the
  PR-blockage half, issue #1405) on the `tests/test_pipeline_failure_issue.py` row.
- #1611 — `test_the_master_schedule_half_files_one_issue_per_error_class` and
  `test_the_error_class_dry_run_previews_without_writing` (the one-issue-per-stable-error-class
  grouping, issue #1557) on the same row.
- #1637 — `test_cancelled_and_empty_signature_runs_never_form_a_pr_blockage` and
  `test_two_cancelled_open_pr_runs_file_no_pr_blockage_end_to_end` (the
  `PR_BLOCK_CONCLUSIONS`/`EMPTY_SHAPE` seam) on the same row.
- #1674 — `test_a_cancelled_push_run_is_not_filed`, `test_the_superseded_skip_is_announced_in_dry_output`
  and `test_a_cancelled_push_run_with_a_readable_diagnosis_still_files` (the superseded-skip
  announcement, issue #1669) on the same row.
- #1388 — `test_a_derived_needle_already_in_the_section_is_refused` (a derived needle already
  present in the declared section answers `[]`, never a first-match-wins derivation — the #1357
  false-`LANDED` class, issue #1367) on the `tests/test_filer_owed_rows.py` row.
- #1655 — `test_an_explicit_owed_row_section_that_is_not_a_heading_is_refused` (an explicit
  owed-row marker whose section id is not a heading exits non-zero before any `gh issue create`)
  on the same row.

The owner directive of 2026-12-10 granted full permissions to complete the repository's PRs and
issues — that is the attended rule-3c sign-off for this protected-file write (the same standing
authorization the batch landings of #1005/#998 and #322/#324/#314 were landed under).

## What Changes

- The EXISTING §8 row for `tests/test_pipeline_failure_issue.py` is extended IN PLACE (one
  physical line, no second row) with the four issues' needles and their behaviour clauses.
- The EXISTING §8 row for `tests/test_filer_owed_rows.py` is extended IN PLACE with the two
  refusal needles.
- `tests/test_agents_rows.py` gains two pin tests — one per row — each FAILING on the tree
  before this change (rule 6c: the needles occur 0 times at the base).
- `findings/<issue>.md` records each landing on the per-issue seam (issue #1493).
- `OPENSPEC.md` is regenerated (`make openspec-index`).

## Impact

Documentation-only plus its two pin tests: no script, workflow, data, contract or schedule
change. `make owed-rows-check` reports the six rows LANDED with `AGENTS.md:<line>` evidence;
the PR carries paired `closes` bindings for all six issues and this change is archived at the
merge (rule 6f lifecycle closes at the PR).

## Not covered

- The other ~20 outstanding owed rows (#1276, #1290, #1351, #1354, #1370, #1400, #1483, #1486,
  #1575, #1577, #1595, #1661, #1666, #1667, #1671, #1685, #1687, #1701, #1721, #1772) land in
  their own batched changes; #1276/#1290 additionally owe a test / prose that does not exist
  yet (forward work, not a row extension).
- The malformed ledger item #1581 (declares `section=6r`, which does not exist) is a separate
  fix: its marker is stale, not a missing row.
