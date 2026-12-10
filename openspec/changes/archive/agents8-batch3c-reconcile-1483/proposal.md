## Why
The new host-reconciliation guard (`tests/test_fleet_host_reconcile.py`) and its `make fleet-host-reconcile` classify/land step owe their AGENTS.md §8 row and the §7b M:-wake duty that names them. A guarded module with no row can be dropped silently by a later edit, and the reconcile wake step is unnamed in the fleet duty.

## What Changes
Extend the EXISTING §8 fleet-lifecycle row (not duplicated) to name `tests/test_fleet_host_reconcile.py` and its guards, and name `make fleet-host-reconcile` in §7b's M:-wake duty as the classify/land step.

## Impact
AGENTS.md §8 (fleet-lifecycle row, extended in place) and §7b (M:-wake duty); the reconcile guard module is already landed by #1464/#1860.

## Not covered
Other owed rows; the reconcile seam's own implementation.

Issue: #1483
PR: #1918
