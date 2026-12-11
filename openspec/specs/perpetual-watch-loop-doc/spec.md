# perpetual-watch-loop-doc Specification

## Purpose
The reader-facing fleet docs describe the weekly maintenance pass as a cadence, the shared issue

## Requirements

### Requirement: the collaboration doc names the perpetual CI/PR watch loop as a session cadence

`docs/fleet-collaboration.md` SHALL carry a section titled "Perpetual CI/PR watch loop — a session
cadence, not a timer" that states the loop is owner-started with `hermes -p tll-planner chat` and
PERPETUAL: no Hermes cron, no new GitHub Actions `schedule:`, no second dispatcher, no timer that
ends it and no `LOOP_COMPLETE` while work remains. It SHALL state that a stable/green board is a
normal steady state and that only the owner stops the loop.

#### Scenario: a reader looks for what keeps the fleet moving between weekly passes

- **Given** a person or a new bot on any host reads the canonical collaboration doc
- **When** they look for the CI/PR watch cadence
- **Then** they find the perpetual, owner-started, no-cron/no-second-dispatcher loop and the
  explicit statement that a green board is not a finish condition
- **Test:** tests/test_weekly_lane_maintenance_doc.py::test_the_collaboration_doc_describes_the_perpetual_watch_loop

### Requirement: each tick re-fetches, routes RED, merges GREEN at the exact head and dispatches the next issue

The section SHALL describe each tick as: re-fetch `origin/master` and re-read signed thread state;
monitor main and open-PR pipelines and route a RED one to its owning lane on the issue thread; let
`qa-validate` auto-merge a GREEN PR by squash without the planner hand-merging, using `--admin` or
pushing the base branch; and dispatch the next actionable issue through `tll-implementer` →
reviewer → tester → gate with a signed, twice-claimed, lease-checked branch.

#### Scenario: a PR goes red while the loop is running

- **Given** the planner has re-fetched the base and read the board
- **When** an open PR's pipeline is RED
- **Then** the loop routes the red to the owning lane with a signed issue comment, and a green PR
  is merged only by `qa-validate` auto-merge at the exact validated head
- **Test:** tests/test_weekly_lane_maintenance_doc.py::test_the_collaboration_doc_describes_the_perpetual_watch_loop

### Requirement: both docs point at each other and a real-file guard locks the wording

`docs/weekly-lane-maintenance.md` SHALL cross-reference the perpetual watch loop section, and
`tests/test_weekly_lane_maintenance_doc.py` SHALL read both real docs and fail when the section,
the per-tick points or the cross-reference is removed. Every pre-existing doc needle in that
module and in `tests/test_fleet_lifecycle.py` SHALL stay intact.

#### Scenario: a later edit removes the section

- **Given** both docs and the guard are on `origin/master`
- **When** a later change deletes the watch-loop section or its cross-reference
- **Then** the guard goes red naming the missing wording, while the pre-existing doc needles stay green
- **Test:** tests/test_weekly_lane_maintenance_doc.py::test_the_collaboration_doc_describes_the_perpetual_watch_loop
