# Tasks: perpetual-watch-loop-doc-1880

- [x] Read issue #1880 in full and re-read the thread for a competing live claim after the twice-claim window
- [x] Fetch `origin/master` and cut worktree `docs-perpetual-watch-loop-1880` at the fetched tip (9514ff84)
- [x] Add §8 "Perpetual CI/PR watch loop — a session cadence, not a timer" to `docs/fleet-collaboration.md` with the three stated points, keeping every existing §7 heading and cross-reference byte-identical
- [x] Add one cross-reference from `docs/weekly-lane-maintenance.md` to the new section
- [x] Add one real-file guard assertion to `tests/test_weekly_lane_maintenance_doc.py` mirroring the house shape, and register it in `main()`
- [x] Run `python3 tests/test_weekly_lane_maintenance_doc.py` and `python3 tests/test_fleet_lifecycle.py` green on the change
- [x] Run `make lint`, `make openspec-check`, `make architecture-check` and `make test` green at the exact head
- [x] Regenerate `OPENSPEC.md` so the change is listed with its issue, capability spec and task progress
- [x] Run `make pr-message-check PR=<n>` green and open a PR whose title and body both say `Closes #1880`
- [x] Post the signed `pr #1880` handover, a machine-tagged status and the signed done/handover on issue #1880, mirrored on the PR
