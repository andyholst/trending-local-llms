# local-run

**Issue:** #1961

## Why

Everything runs on the host now (chained + parallel). The runner — `make local-run` — is the one command that executes every stage in `dagger/local-stages.json`: independent stages run concurrently, `needs` edges are honoured, a stage whose dependency failed is reported SKIPPED and never attempted, fail-fast by default.

## What Changes

- `scripts/local_run.py` — the runner: loads the registry, topologically phases it, runs phase by phase (stages in a phase concurrently), reports per-stage verdicts (name, target, command, rc, duration) and returns 0/1/2.
- `make local-run` — the host target, wired (host exception, same pattern as `local-check`), forwarding `FLAGS=` for `--dry-run`, `--only`, `--no-fast-fail`, `--output`.
- `tests/test_local_run.py` — RED then GREEN: dry-run is green; missing/unknown/broken registries exit 2; `--only` honours transitive needs; a deliberately-broken stage reds and its dependent reports SKIP.

## Impact

The registry (#1960) gets executed locally in one command, chained and in parallel — the report is what the PR comment carries (#1962).

## What is not covered

The report/PR-comment mechanism (#1962) and the audit/docs (#1963). No .bak file is edited; nothing is pushed or published.
