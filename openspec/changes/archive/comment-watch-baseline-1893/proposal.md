Issue: #1893
PR: #1894

# Proposal: comment-watch-baseline-1893

Closes #1893.

## Why

`tests/test_comment_watch.py::test_cron_monitor` asserted
`CW_MON.since(cursor).startswith("2026-11-")` — a hardcoded calendar month.
`scripts/comment_monitor.since()` writes the current UTC date minus one day, so
on 2026-12-04 the baseline is `2026-12-03T…Z` and the assertion is false. It was
green on master's last `qa-validate` (2026-11-30, still November) and expired
since: run 47188236314 on PR #1892 red with `test_comment_watch.py::test_cron_monitor`
as the single failure (`FAILED 35 | FAILED 1`), the same on #1891 and #1890. The
defect is the test's expectation, not the watcher — `since()` correctly writes
`now - 1 day` once and never rewinds. A date-frozen fixture reddens every PR
that runs `make test` and blocks the three refresh PRs that are otherwise ready.

## What Changes

- Replace the hardcoded `2026-11-` prefix with a computed expectation: the cursor
  must fall in `[now-25h, now-23h]`, i.e. the current UTC date minus one day within
  a two-hour window that absorbs a run crossing midnight.
- Add the idempotence assertion the issue asks for: a second `since()` call returns
  the same cursor and the file still holds it, proving the baseline is written once
  rather than re-stamped.
- Leave the other 35 checks of the module untouched, including the `#1243`
  rulebook and Makefile wiring pins.

## Impact

One test file, `tests/test_comment_watch.py`. No product behaviour change:
`scripts/comment_monitor.py` is not touched and still writes `now - 1 day` once.
No data, contract, Makefile, workflow, image or schema change. The module goes
from `PASSED 35 | FAILED 1` on the base commit to `PASSED 37 | FAILED 0` on the
head, and the new assertion is not vacuous — a baseline written as "today" instead
of "yesterday" fails it (verified in the worktree before the temporary patch was
restored).

## Not covered

- `test_watcher`'s injected clock (`NOW = 2026-11-22`) is a deliberate fake input
  pinning `default_since(NOW)`, not a real-date fixture; changing it would weaken
  that pin.
- The window is two hours wide around `now - 1 day`. A clock jump larger than that
  between the `before` capture and the write would need a wider window; no
  environment here exhibits one.
