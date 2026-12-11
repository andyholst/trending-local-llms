# endpoint Specification

## Purpose
The local-tier probe's caps and refusals carry their §8 row. The owed §8 row and its guard must be locked in the rulebook.

## Requirements

# endpoint

### Requirement: The local-tier probe guard owes a §8 row

The local-tier probe's caps and refusals carry their §8 row.

#### Scenario: the row is locked

- **Given** the guard exists
- **When** the rulebook is read
- **Then** the §8 row names it
- **Test:** tests/test_local_endpoint_probe.py::test_a_slow_endpoint_is_capped_by_the_timeout_pin
