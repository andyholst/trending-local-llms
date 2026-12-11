# tasks

- [x] Wire capability-spec aggregation into the record-pr archive path: create MISSING
  capability specs additively with a real derived Purpose (the ONE `openspec_purpose`
  derivation); never touch an existing spec (verified: guard drives the real `record()`)
- [x] Add `tests/test_openspec_record_pr_aggregate.py` — RED-first guard (missing created,
  existing untouched, Purpose real, change still archives) (verified: module green 9/0)
- [x] RED proof (rule 6c): the OLD `origin/master` record path creates NO aggregated spec
  (verified red on the old code, green on the new)
- [x] Existing `tests/test_openspec_record_pr.py` stays green with the change (verified 19/0)
- [x] Update the ARCHITECTURE.md §6 row for `scripts/openspec_record_pr.py` (rule 6h)
- [x] Pre-push proofs green: `make lint`, `make prepush-check`, guard modules via
  `scripts/run_tests.sh` (verified before commit)
