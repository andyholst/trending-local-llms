# Proposal: agents-collab-doc-guards-1841

Issue: #1841
PR: #1872

## Why

Issue #1841 declared a §8 owed row for three guards that were already shipped in
`tests/test_fleet_lifecycle.py`, but the rulebook never named them. At base
`c8f3a5431964205c5456074fa94bce53ab2333f5` each of the three guard names occurs 0
times in `AGENTS.md`, so `make owed-rows-check` still reported the row OUTSTANDING.
Rule 6h requires a regression guard to have a rulebook row naming the behaviour it
locks. Owner comment `7244211479` authorized the protected write, planner dispatch
`7244217663` scoped it, and reviewer PASS `7230394674` confirmed the exact
landing shape.

## What Changes

- Extend the EXISTING `tests/test_fleet_lifecycle.py` + `make fleet-host-sync-check`
  §8 row at `AGENTS.md:2514` IN PLACE — one physical line, never a duplicate row —
  to name exactly `test_the_canonical_collaboration_doc_covers_every_lane_and_the_board_protocol`,
  `test_agents_readme_points_at_the_canonical_collaboration_doc` and
  `test_the_collaboration_doc_keeps_cadence_distinct_from_a_timer`, plus the
  canonical-doc / cadence-not-timer contract (`docs/fleet-collaboration.md` as the
  one reader-facing source of truth, `agents/README.md` as a pointer, and the
  weekly pass as work the planner performs rather than a cron or timer).
- Add `findings/1841.md` recording the missing row, the authorization chain and
  the done evidence.

## Impact

- `AGENTS.md` §8 — one row extended in place; the owed-row ledger then reports the
  #1841 needle as LANDED with `AGENTS.md:2514` evidence.
- `findings/1841.md` — this landing's analysis record.
- No schema, data, workflow, workflow schedule, README, skill or label change;
  no breaking change and no new capability beyond naming already-shipped guards.

## Not covered

- Any other §8 row or rulebook section; no new row is added.
- Mixed-shape row wording, which belongs to an independent signed landing.
