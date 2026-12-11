# tasks

- [x] Retrofill every remaining TBD Purpose: resolve each aggregated spec's archived change
  (date-prefixed via `resolve_archive`) and replace the placeholder with a one-line purpose
  derived from the proposal's `## Why` (fallback `## What Changes`) — measured filled=63,
  refused=0, remaining-TBD=0 (verified by the guard scan)
- [x] Add `tests/test_no_tbd_purposes.py` — RED-first guard scanning the real specs dir,
  non-vacuity via planted placeholders, grammar pinned against the measured CLI output
  (verified: module green 6/0 on this tree)
- [x] RED proof (rule 6c): the guard flags the OLD pre-retrofill spec from `origin/master`
  (1 problem, placeholder present) — verified red on the old code, green on the new
- [x] Pre-push proofs green: `make lint`, `make prepush-check`, guard modules via
  `scripts/run_tests.sh` (verified before commit)
