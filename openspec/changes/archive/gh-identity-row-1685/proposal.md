# Proposal: gh-identity-row-1685

Issue: #1685
PR: #1911

## Why

Issue #1685 is one of the six gh-identity/field-contract owed §8 rows landed by the attended batch change `gh-identity-owed-rows-1667` (PR #1911): the guard shipped registered in `make test` but the rulebook row could not be written by a headless leg (rule 3c), so it became an owed-row ledger item. The owner directive of 2026-12-10 granted full permissions to complete the repository's PRs and issues — this attended run is the rule-3c sign-off. Rule 6f (#1109): every issue a PR closes is named by the `Issue:` line of a change, so this issue carries its own tracked change.

## What Changes

- `AGENTS.md` §8: the EXISTING `tests/test_gh_json_fields.py` §8 row (extended in place by the batch change) names the needle `test_a_planted_json_projection_path_is_refused` (extended in place / added by the batch, one physical line per row, never a duplicate).
- `tests/test_agents_rows.py::test_the_gh_identity_owed_rows_are_written` pins the row so a dropped needle reddens `make test`.
- `findings/1685.md` carries the registered owed-row marker on the per-issue seam (#1493).

## Impact

- Additive-only (rule 3b): row text only; no behaviour change. `make owed-rows-check` reports #1685 LANDED with `AGENTS.md:<line>` evidence.

## What is NOT covered

- The other five owed rows of the batch — each carries its own tracked change in this PR.

