# fleet-reconcile Specification

## Purpose
The new host-reconciliation guard (`tests/test_fleet_host_reconcile.py`) and its `make fleet-host-reconcile` classify/land step owe their AGENTS.md §8 row and the §7b M:-wake duty that names them. A guarded module with no row can be dropped silently by a later edit, and the reconcile wake step is…

## Requirements

# fleet-reconcile

### Requirement: The host-reconciliation guard and its wake step are named in the rulebook

The new reconciliation guard carries its §8 row and §7b names its classify/land step.

#### Scenario: the row and the wake step are locked

- **Given** the reconcile guard exists
- **When** the rulebook is read
- **Then** the §8 fleet-lifecycle row names `tests/test_fleet_host_reconcile.py` and §7b's M:-wake duty names `make fleet-host-reconcile`
- **Test:** tests/test_fleet_host_reconcile.py::test_forward_host_classifies_and_write_keeps_a_backup
