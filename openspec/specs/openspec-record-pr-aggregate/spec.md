# openspec-record-pr-aggregate Specification

## Purpose
`scripts/openspec_record_pr.py` records the completing PR and archives a change, but before this change it never copied the change's `specs/<capability>/spec.md` into the readable `openspec/specs/` set. A bot-implemented change's capability therefore sits only in `archive/`, and the rulebook's…

## Requirements

# openspec-record-pr-aggregate

### Requirement: The record-pr archive path aggregates capability specs additively

When the record-pr path archives a change, every `specs/<capability>/spec.md` whose
capability is MISSING from `openspec/specs/` SHALL be created there, carrying a real
derived Purpose (the ONE `openspec_purpose` derivation) and the delta's requirements
under `## Requirements`. An EXISTING capability spec SHALL NEVER be rewritten or
shrunk (rule 3b).

#### Scenario: a missing capability spec is created

Given a scratch root whose active change adds a capability whose spec is missing,
When the record-pr path archives it,
Then `openspec/specs/<capability>/spec.md` exists with a Purpose, `## Requirements`, and the delta's requirement; the delta header is stripped.

- **Test:** tests/test_openspec_record_pr_aggregate.py::test_record_creates_a_missing_capability_spec

#### Scenario: the aggregated Purpose is real, not the placeholder

Given a capability spec created by the archive path,
When its Purpose is read,
Then it is a real derived line, never `TBD - created by archiving change`.

- **Test:** tests/test_openspec_record_pr_aggregate.py::test_the_aggregated_purpose_is_real_not_a_placeholder

#### Scenario: an existing capability spec is never touched

Given a scratch root whose capability spec already exists,
When the record-pr path archives a change for the same capability,
Then the existing spec is left byte-identical.

- **Test:** tests/test_openspec_record_pr_aggregate.py::test_an_existing_capability_spec_is_never_touched

#### Scenario: the change still archives

Given the aggregation runs,
When the record-pr path completes,
Then the change moved to `archive/` and is no longer active.

- **Test:** tests/test_openspec_record_pr_aggregate.py::test_the_change_is_still_archived
