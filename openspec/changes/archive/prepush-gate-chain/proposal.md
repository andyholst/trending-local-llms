# Proposal: prepush-gate-chain

Issue: #1907
PR: #1909

## Why

Every pre-push gate today is a separate manual invocation — `make lint`, `make findings-check`, `make openspec-check`, `make owed-rows-check`, `make pipeline-failure-guard-check`, the owed-row pin modules — run one at a time in whatever order the moment remembers. Measured in this session: PR #1906's `validate` went red in CI on a single missing trailing newline (rule 6i) that one local `make lint` before the push would have caught. The owner directive of 2026-12-10 asks for "the standard make file command" to "run all these steps locally through one chained command so you get notified in time being doing a pr push to remote." `make findings-check-for-pr PREPUSH=1` (issue #1804) is already the sanctioned fast offline pre-push seam for the findings gate — nothing chains it with the other fast gates, and the full suite stays CI-only by the owner directive of 2026-11-23 (#1423/#1589).

## What Changes

- `Makefile`: one new public target `prepush-check` — the fast local gate chain in ONE command, fail-fast, per-step banner: `lint` → findings pre-push (rule 6g/#1804, shape-aware) → `openspec-check` (rule 6f) → `architecture-check` (rule 6h) → `pipeline-failure-guard-check` (#802) → `owed-rows-check` (report-only, #523). It delegates to the EXISTING targets via `$(MAKE)` — no new script, no duplicated logic (rule 6d).
- `.github/workflows/qa-validate.yml`: one new step in the `validate` job calling `make prepush-check`, so the command a lane runs locally and the command CI runs are byte-identical (rule 6m).
- `tests/test_prepush_check.py`: the new guard — the chain names every required gate in order, fails fast, delegates through `$(MAKE)` (no bare host python), the findings step is shape-exempt for keeper/refresh branches, qa-validate calls the same command, the chain never runs the full suite locally.
- `ARCHITECTURE.md`: the target row + the regenerated §10 inventory block.
- `AGENTS.md` §8: the new guard's row (rule 6c; rule-3c declaration on issue #1907).

## Impact

- `qa-validate`'s `validate` job gains one early step (minutes; every sub-gate is idempotent and already runs in the same job).
- No data, contract, image or pipeline-schedule change.

## What is NOT covered

- The full suite (`make test`) and `live-smoke` stay CI-only — the chain deliberately does not run them (#1423/#1589).
- `owed-rows-check` stays report-only (rc=0): the chain reports outstanding rows, it does not gate a push on them.
- The malformed owed marker of issue #1581 (ledger `problems=1`) is pre-existing and out of scope.
