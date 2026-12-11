# stale-claim Specification

## Purpose
The stale-claim sweep exempts a still-LIVE run and keeps the doubled pair for a CONCLUDED run. The owed §8 row and its guard must be locked in the rulebook.

## Requirements

# stale-claim
## Requirement
The stale-claim sweep exempts a still-LIVE run and keeps the doubled pair for a CONCLUDED run.

#### Scenario: the row is locked
- **Given** the guard exists
- **When** the rulebook is read
- **Then** the §8 row names it
- **Test:** tests/test_stale_claim_sweep.py::test_the_live_exemption_guard_is_red_on_the_base_revision
