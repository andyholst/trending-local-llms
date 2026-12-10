# openspec-reference-gate

## ADDED Requirements

### Requirement: The OpenSpec reference gate's active-twin diagnosis is named in the rulebook

The OpenSpec reference gate's active-twin diagnosis carries its §8 row.

#### Scenario: the row is locked

- **Given** the OpenSpec reference gate guard exists
- **When** the rulebook is read
- **Then** the §8 row names `tests/test_openspec_spec_tests.py` and the twin-diagnosis guard `test_an_active_twin_of_an_archived_change_is_diagnosed`
- **Test:** tests/test_openspec_spec_tests.py::test_an_active_twin_of_an_archived_change_is_diagnosed
