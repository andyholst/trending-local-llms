# local-report — tasks

- [x] Write tests/test_local_report.py — 6 tests on fixture registries (dry-run report write, --pr + --dry-run refused, fixture FAIL report, default name, --pr flag present, gitignore) — RED (3 failures) on the base tree
- [x] scripts/local_run.py: --output default local-report.md (written for every invocation, DRY-labelled in dry-run), --pr posts via gh pr comment, --pr + --dry-run refused
- [x] gitignore local-report.md (scratch class, never committed)
- [x] OpenSpec change local-report: proposal + spec (2 ADDED Requirements, 5 scenarios) + tasks
- [x] scripts/local_run.py: stage output captured in full and included as a pure log in the report (fenced `log` block per stage under "## Stage output (pure log)")
- [x] tests/test_local_report.py: test_report_carries_the_pure_log — RED on base, GREEN here (6/6 → 7/7)
- [x] make openspec-validate + openspec-check + index green
