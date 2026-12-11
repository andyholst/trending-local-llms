# pr-resolve Specification

## Purpose
The first-seen-post-merge PR resolver is named in the watch_monitor §8 row. The owed §8 row and its guard must be locked in the rulebook.

## Requirements

# pr-resolve

### Requirement: The first-seen-post-merge PR resolver is named in the watch_monitor §8 row

The first-seen-post-merge PR resolver is named in the watch_monitor §8 row.

#### Scenario: the row is locked

- **Given** the guard exists
- **When** the rulebook is read
- **Then** the §8 row names it
- **Test:** tests/test_watch_monitor.py::test_r_marker_resolves_a_pr_first_seen_after_the_merge
