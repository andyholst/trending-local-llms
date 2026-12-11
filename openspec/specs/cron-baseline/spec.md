# cron-baseline Specification

## Purpose
`tests/test_comment_watch.py::test_cron_monitor` asserted

## Requirements

### Requirement: The cron baseline is relative to the run date

`tests/test_comment_watch.py::test_cron_monitor` SHALL assert that the cursor
`scripts/comment_monitor.since()` writes falls within one day of the current UTC
date minus one day, and SHALL NOT carry a hardcoded calendar month.

#### Scenario: The baseline is current UTC date minus one day

- **Given** a fresh cursor path and the real `scripts/comment_monitor.since()` on the current UTC date
- **When** `since()` is called once and the returned value is parsed
- **Then** it lies in `[now - 25h, now - 23h]`, i.e. the current UTC date minus one day within a two-hour window that absorbs a run crossing midnight
- **Test:** tests/test_comment_watch.py::test_cron_monitor

#### Scenario: A second since() call does not move the cursor

- **Given** the cursor the first `since()` call wrote
- **When** `since()` is called again and the file is re-read
- **Then** the second return value equals the first and the stored value is unchanged
- **Test:** tests/test_comment_watch.py::test_cron_monitor
