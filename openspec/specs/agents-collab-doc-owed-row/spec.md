# agents-collab-doc-owed-row Specification

## Purpose
Issue #1841 declared a §8 owed row for three guards that were already shipped in

## Requirements

### Requirement: The §8 fleet-lifecycle row names the canonical collaboration-doc guards

`AGENTS.md` §8 SHALL describe the canonical collaboration-doc guards by extending the EXISTING `tests/test_fleet_lifecycle.py` + `make fleet-host-sync-check` row — never by adding a row — with the three test names `test_the_canonical_collaboration_doc_covers_every_lane_and_the_board_protocol`, `test_agents_readme_points_at_the_canonical_collaboration_doc` and `test_the_collaboration_doc_keeps_cadence_distinct_from_a_timer`, each appearing exactly once. The extension SHALL name the canonical-doc / cadence-not-timer contract: `docs/fleet-collaboration.md` is the one reader-facing source of truth for the board, formats and lanes, `agents/README.md` is only a cross-link to it, and the weekly pass is a cadence of planner work the owner starts — not a cron or a timer. No other `AGENTS.md` line, mixed-shape wording, or schema/data/workflow/schedule change is introduced.

#### Scenario: The existing row is extended, not replaced by a new row

- **Given** `AGENTS.md` at base `c8f3a5431964205c5456074fa94bce53ab2333f5` with exactly one §8 row naming `tests/test_fleet_lifecycle.py` at line 2514
- **When** the authorized extension lands
- **Then** the tree diff is exactly one line changed at 2514, there is still exactly one row for that module, the row's pipe count is unchanged at 3, and every other `AGENTS.md` line is byte-identical
- **Test:** tests/test_owed_rows.py::test_a_landed_owed_row_is_reported_with_evidence

#### Scenario: The three guards are each named once

- **Given** the landed §8 row
- **When** the rulebook is read for the guards' reviewable home
- **Then** each of the three guard names occurs exactly once in `AGENTS.md`, and the owed-row ledger reports the #1841 needle as LANDED at `AGENTS.md:2514`
- **Test:** tests/test_owed_rows.py::test_a_landed_owed_row_is_reported_with_evidence

#### Scenario: The canonical doc covers the board, formats and every lane

- **Given** the shipped `docs/fleet-collaboration.md`
- **When** `test_the_canonical_collaboration_doc_covers_every_lane_and_the_board_protocol` runs against the real document
- **Then** it finds the issue-thread board, the signed claim/dispatch/handover formats and every lane, returning zero failures
- **Test:** tests/test_fleet_lifecycle.py::test_the_canonical_collaboration_doc_covers_every_lane_and_the_board_protocol

#### Scenario: The short profile README is a pointer, not a second source of truth

- **Given** the shipped `agents/README.md`
- **When** `test_agents_readme_points_at_the_canonical_collaboration_doc` runs against the real file
- **Then** it finds the cross-link to `../docs/fleet-collaboration.md` and the word "canonical", returning zero failures
- **Test:** tests/test_fleet_lifecycle.py::test_agents_readme_points_at_the_canonical_collaboration_doc

#### Scenario: Cadence stays distinct from a timer

- **Given** the shipped `docs/fleet-collaboration.md`
- **When** `test_the_collaboration_doc_keeps_cadence_distinct_from_a_timer` runs against the real document
- **Then** it keeps the weekly-pass-is-work boundary and names "no Hermes cron in the fleet", "never a cron" and "not a timer", returning zero failures
- **Test:** tests/test_fleet_lifecycle.py::test_the_collaboration_doc_keeps_cadence_distinct_from_a_timer
