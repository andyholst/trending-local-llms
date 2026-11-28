# Proposal: pipeline-failure-ledger-guards-1873

Issue: #1873
PR: #1874

## Why

Four diagnosed pipeline-failure filings were closed as superseded without ledger rows. `make pipeline-failure-guard-check` refused that shape (rule 3b append-only, issue #802) and red every open PR. The issues were reopened, but the durable record is still owed: each run must name its diagnosed error class, the fix PR already merged on master, and a real collected guard test.

## What Changes

- Append four rows to `data/pipeline_failures.json`, one per run: 45514736549 (#1682), 45452146950 (#1681), 45352106216 (#1585), 45352014306 (#1584). No existing row or value is rewritten; only the top-level `updated_utc` advances (87 -> 91 rows).
- Attribute each row only from evidence already on the board and in the tree: #1682 to merged PR #1684 (aged-out trending band misgraded as query-coverage wiring), #1681 to merged PR #1673 (cancelled push-to-master with an empty error shape), and #1585/#1584 to merged PR #1564 (generated `OPENSPEC.md` index stale after a master merge, red at the merge-tree step).
- Name an existing collected guard module per class: `tests/test_query_coverage.py`, `tests/test_pipeline_failure_issue.py`, `tests/test_openspec_index_repair.py`. No new guard module is added for a class already locked.
- Add `test_four_prematurely_closed_runs_are_guarded_when_closed` to `tests/test_pipeline_failure_guard.py`: it drives the real gate with all four issues CLOSED through the documented injected marker-state seam and proves the green is not vacuous by stripping the attributions and requiring a RED.

## Impact

Ledger data and one focused test only. No schema, contract, workflow, schedule, label or master push changes. The four issues stay OPEN until a reviewer closes them after the guard is green on the merged head; this PR closes only #1873.

## Not covered

- The four historical fix PRs themselves (already merged) and any new diagnosis of the other open filings.
