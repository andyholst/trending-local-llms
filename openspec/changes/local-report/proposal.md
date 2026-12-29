# local-report — why/what/impact

## Why
The host runner (issue #1961) reports a verdict on the terminal only. The refined delivery (#1942) requires the stages actually executed to be reported as a PR comment on the closing PR — exactly what "the reports of the stages that have been run as a PR comment and what commands were executed" asks for.

## What Changes
- `scripts/local_run.py` gains `--output` (default `local-report.md`, never committed — gitignored scratch class) and `--pr <n>` (posts the report as a PR comment through `gh pr comment`, default `github.token`).
- The report is written for every invocation — dry-run writes it as a clearly-labelled DRY report (no stage is claimed to have run), a real run writes the verdict + per-stage rows (stage, target, command, rc, duration, SKIP/RED/OK status).
- `--pr` with `--dry-run` is refused loudly: a PR comment must never claim stages ran that did not.
- Posting happens only when the `--pr` flag is passed; offline/without `--pr`, nothing is posted.
- `make local-run FLAGS="--output <file>"` forwards both flags (PR=1965 style is refused — the PR comment is a flag on the runner, not on make).

## Impact
The closing PR (#1963) can post the stage report as a PR comment ("literally one that run them all in order") — the reviewer sees, per run, every stage executed, the command that ran, and the exit code. Offline, the same report is a file.

## What is not covered
- The actual PR comment is posted once, in the closing PR (#1963), never from a test — posting is a real side effect and is not exercised by the test suite.
- The report is not validated against a CI run id; the reviewer is the sign-off.

Issue: #1962
