# openspec-reference-gate Specification

## Purpose
The OpenSpec reference gate's active-twin diagnosis (`tests/test_openspec_spec_tests.py`, filed while implementing #1477) owes its AGENTS.md §8 row. A guarded module with no row can be dropped silently by a later edit, and the gate's `- Test:` cite-resolution plus the active-twin diagnosis are…

## Requirements

# openspec-reference-gate

### Requirement: The OpenSpec reference gate's active-twin diagnosis is named in the rulebook

The OpenSpec reference gate's active-twin diagnosis carries its §8 row.

#### Scenario: the row is locked

- **Given** the OpenSpec reference gate guard exists
- **When** the rulebook is read
- **Then** the §8 row names `tests/test_openspec_spec_tests.py` and the twin-diagnosis guard `test_an_active_twin_of_an_archived_change_is_diagnosed`
- **Test:** tests/test_openspec_spec_tests.py::test_an_active_twin_of_an_archived_change_is_diagnosed
