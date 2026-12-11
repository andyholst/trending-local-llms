# tasks

- [x] Factor the capability-spec aggregation into ONE helper
  `scripts/openspec_aggregate_specs.py` (aggregate_change / aggregate_archived +
  `--name` CLI) (verified: guard drives the REAL helper)
- [x] `openspec-record-pr` delegates to the shared helper (rule 6d, ONE implementation)
  (verified: `tests/test_openspec_record_pr.py` 19/0 and `test_openspec_record_pr_aggregate.py`
  9/0 stay green after the refactor)
- [x] Wire the helper into the `openspec-archive` CLI recipe so that path also aggregates
  (verified: recipe grep in the guard)
- [x] Retrofill the 327 historical capability specs tree-wide, additively (rule 3b)
  (verified: 327 created, aggregated_caps 391, still_missing 0)
- [x] Add `tests/test_openspec_backfill_specs.py` — RED-first guard (verified: module green 8/0)
- [x] RED proof (rule 6c): the pre-retrofill `origin/master` tree has 467 missing spec
  entries; after the retrofill, zero (verified red on old code, green on new)
- [x] Update the ARCHITECTURE.md §6 row for `scripts/openspec_aggregate_specs.py` (rule 6h)
- [x] Pre-push proofs green: `make lint`, `make prepush-check`, guard modules via
  `scripts/run_tests.sh` (verified before commit)
