# Proposal: agents8-filer-row-1655

Issue: #1655
PR: #1906

## Why

Issue #1655 is one of six filer-family owed §8 rows landed by the attended batch change `agents8-filer-owed-rows-1444` (PR #1906): the guard shipped registered in `make test` but the rulebook row could not be written by a headless leg (rule 3c), so it became an owed-row ledger item. The owner directive of 2026-12-10 granted full permissions to complete the repository's PRs and issues — this attended run is the rule-3c sign-off. Rule 6f (#1109): every issue a PR closes is named by the `Issue:` line of a change, so this issue carries its own tracked change.

## What Changes

- `AGENTS.md` §8: the EXISTING row this issue's owed marker names is extended IN PLACE with the needle `test_an_explicit_owed_row_section_that_is_not_a_heading_is_refused` (one physical line, never a duplicate).
- `tests/test_agents_rows.py` pins the row so a dropped needle reddens `make test`.
- `findings/1655.md` carries the registered owed-row marker on the per-issue seam (#1493).

## Impact

- Additive-only (rule 3b): one row extension; no behaviour change. `make owed-rows-check` reports #1655 LANDED with `AGENTS.md:<line>` evidence.

## What is NOT covered

- The other five owed rows of the batch — each carries its own tracked change in this PR.

