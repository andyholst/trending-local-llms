# Tasks: prepush-gate-chain

Issue: #1907

- [x] File the origin issue with the rule-3c declaration (#1907).
- [x] Create the change with `make openspec-new NAME=prepush-gate-chain` before any code (rule 6f).
- [x] Add the `prepush-check` target to the Makefile: six fast gates in order, fail-fast, per-step banner, `$(MAKE)` delegation only (no bare host python — rule 6m), shape-aware findings step (`ci/keeper-%` / `ci/trending-refresh-%` exempt), `owed-rows-check` REPO derived from the git remote.
- [x] Wire `make prepush-check` into `qa-validate`'s `validate` job as an early step (rule 6m).
- [x] Add `tests/test_prepush_check.py` — five checks, RED on the base tree (the target does not exist there, rule 6c).
- [x] Add the AGENTS.md §8 row for the guard (rule 6c; rule-3c declaration on #1907, attended sign-off = the owner directive of 2026-12-10).
- [x] Write `findings/1907.md` (rule 6g).
- [x] Update ARCHITECTURE.md's target table and regenerate §10 with `make architecture-refresh` (rule 6h).
- [x] `make lint` rc=0, `make prepush-check` green on this branch, `make openspec-check` rc=0, `python3 tests/test_prepush_check.py` green, `scripts/run_tests.sh` green.

## Shipping contract (not a checklist item)

The PR body carries the five-section message pattern and `Closes #1907`; `make openspec-record-pr ISSUE=1907 PR=<n>` records AND archives this change at the PR head; qa-validate's `openspec-archive-check` and `auto-merge` land it once `validate` + `live-smoke` are green on the exact head.
