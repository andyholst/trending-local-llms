# Proposal: refresh-safe-data-guard

Issue: #1925
PR: #1926

## Why

`tests/test_dgx_spark_hardware_clarification_1868.py` pins whole-file sha256 digests of `data/models.json`, `data/posts.json` and the normalised `data/measurements.json` store (`EXPECTED_MODELS_DIGEST` / `EXPECTED_POSTS_DIGEST` / `EXPECTED_OTHERS_DIGEST`). Those files are rewritten by EVERY legitimate refresh — the `generated_utc` stamp moves, engagement rollups grow, posts re-serialise (rule 3b: counters only grow). Measured live: qa-validate run 48499573600 on PR #1912 fails exactly this one module (`FAIL models.json unchanged`, `FAIL posts.json unchanged`), blocking the pending refresh PR for over 24 h and inviting either hand-editing three constants per tick or deleting the guard wholesale. A whole-file digest of a file that changes by design is a stale snapshot, not a regression guard.

## What Changes

- Remove `EXPECTED_MODELS_DIGEST` / `EXPECTED_POSTS_DIGEST` / `EXPECTED_OTHERS_DIGEST` and their comparisons from `tests/test_dgx_spark_hardware_clarification_1868.py`; keep every structural assertion of the #1868 clarification (verbatim original text as leading substring, DGX-Spark tokens, sibling-post citation, exactly-two-rows footprint, row identity fields, store shape, CUDA classification).
- Add `tests/test_no_byte_pins_on_refreshable_data.py`: an AST scanner refusing any test module that pins an `EXPECTED_*DIGEST` 64-hex constant or calls `sha256()` on bytes read from `ROOT/"data"` — the defect shape is locked red-first against a string fixture of the measured PR #1912 failure.
- Add the §8 row for the new guard in `AGENTS.md` (rule 3c declaration posted on issue #1925; human sign-off review-required).
- Record the finding in `findings/1925.md`.

## Impact

No data format, contract, image or workflow wiring change. `make test` picks the new module up automatically (run_tests.sh globs `tests/test_*.py`), so the guard runs on every PR without a new stage. Value monotonicity stays with `scripts/validate.py::check_no_value_loss` — unchanged.

## Not covered

- No validator-stage or Makefile change (the guard lives in `tests/`, already wired through `make test`).
- No other test module touched; no data values altered; no merge, no master push.
