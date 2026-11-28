# Tasks: pipeline-failure-ledger-guards-1873

- [x] Fetch `origin/master` (`715982377693f2c7717caba68a130b0a95eb199f`) and cut the worktree/branch `fix/pipeline-failure-ledger-guards-1873`
- [x] Append four ledger rows (45514736549/#1682, 45452146950/#1681, 45352106216/#1585, 45352014306/#1584) from each issue's own error block, with merged fix PRs #1684, #1673, #1564 and #1564
- [x] Name collected guards already on disk (`tests/test_query_coverage.py`, `tests/test_pipeline_failure_issue.py`, `tests/test_openspec_index_repair.py`) — no dead duplicate guard module added
- [x] Add `test_four_prematurely_closed_runs_are_guarded_when_closed` to `tests/test_pipeline_failure_guard.py`, drive the real `verdict` seam with all four issues CLOSED (23 checks, 0 failed), and prove the RED shape when attribution is stripped
- [x] Verify `make pipeline-failure-guard-check` is green on this head with the four issues OPEN (reviewer closes them only after merge)
- [x] Write `findings/1873.md` with Evidence / Why / Done when for the repair and the guard coverage
- [x] Run the fast offline gates: focused guard module, `make lint`, OpenSpec task/index checks
- [x] Open a READY PR whose title and body both carry `Closes #1873`, record `PR:` on this change, archive it and regenerate `OPENSPEC.md`
- [x] Hand over to `tll-reviewer` with the exact instruction to close #1682, #1681, #1585 and #1584 only after the guard is green on the merged head
