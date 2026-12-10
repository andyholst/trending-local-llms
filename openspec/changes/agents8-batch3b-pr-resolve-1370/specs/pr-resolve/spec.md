# pr-resolve

## ADDED Requirements

### Requirement: The first-seen-post-merge PR resolver is named in the watch_monitor §8 row

The first-seen-post-merge PR resolver is named in the watch_monitor §8 row.

#### Scenario: the row is locked

- **Given** the guard exists
- **When** the rulebook is read
- **Then** the §8 row names it
- **Test:** tests/test_watch_monitor.py::test_r_marker_resolves_a_pr_first_seen_after_the_merge
