# triage Specification

## Purpose
The planner lane's triage-skill sync must carry its rulebook row. The owed §8 row and its guard must be locked in the rulebook.

## Requirements

# triage
## Requirement
The planner lane's triage-skill sync must carry its rulebook row.

#### Scenario: the row is locked
- **Given** the guard exists
- **When** the rulebook is read
- **Then** the §8 row names it
- **Test:** tests/test_triage_skill_sync.py::test_triage_skill_sync
