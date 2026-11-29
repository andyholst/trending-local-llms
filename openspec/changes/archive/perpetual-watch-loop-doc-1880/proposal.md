# Proposal: perpetual-watch-loop-doc-1880

Issue: #1880
PR: #1881

## Why

The reader-facing fleet docs describe the weekly maintenance pass as a cadence, the shared issue
board, the lane roster and the unbounded/dual-surface handovers, but they never say that the
planner session itself runs a perpetual CI/PR watch loop. A reader can therefore mistake the
absence of a timer for the absence of the loop, ask for a cron or a second dispatcher, or treat a
stable/green board as `LOOP_COMPLETE` and stop early. The runtime rule lives in the protected
rulebook; the canonical reader-facing description was missing.

## What Changes

- Add §8 "Perpetual CI/PR watch loop — a session cadence, not a timer" to
  `docs/fleet-collaboration.md`, stating the three points from #1880: the loop is owner-started,
  perpetual, has no Hermes cron, no new GitHub Actions `schedule:`, no second dispatcher and no
  `LOOP_COMPLETE`; each tick re-fetches, monitors main/PR CI, routes RED, lets `qa-validate`
  auto-merge GREEN without a hand merge, and dispatches the next actionable issue through
  `tll-implementer` → reviewer → tester → gate; a stable/green board is normal and only the owner
  stops the loop.
- Add one cross-reference from `docs/weekly-lane-maintenance.md` to that new section so the weekly
  checklist and the between-passes loop are discoverable from each other.
- Add one guard assertion to `tests/test_weekly_lane_maintenance_doc.py` that reads the real docs
  and fails when the new section or its cross-reference is removed, mirroring the existing
  house shape.

The new section is §8 because the fetched base already carries §7 (the unbounded/dual-surface
handover section); the issue's "§7" was written against an older checkout and is an example, not a
renumbering instruction. All existing §7 headings and cross-references stay byte-identical.

## Impact

Docs, one doc-test module and one OpenSpec change only. No protected `AGENTS.md` / `SOUL.md` edit,
no workflow or Actions schedule, no `cron/jobs.json`, no `data/` or generated README-table change,
no runtime behaviour change, no PR merge and no label change.

## Not covered

No new lane, no new pipeline, no change to who can dispatch a lane, and no change to the CI gate
set. This change describes the loop; it does not implement or alter it.
