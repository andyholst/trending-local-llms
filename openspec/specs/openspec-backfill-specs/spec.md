# openspec-backfill-specs Specification

## Purpose
327 capability specs sat only in `openspec/changes/archive/` and never reached the readable `openspec/specs/` set (measured on master `e4e980f`: 467 missing spec entries across 327 unique capabilities). The rulebook's capability descriptions therefore diverge from the changes that produced them.…

## Requirements

# openspec-backfill-specs

### Requirement: No archived change leaves a capability spec missing

Every capability whose spec an archived change ADDED SHALL be present in
`openspec/specs/`, created additively (rule 3b) with a real derived Purpose (the ONE
`openspec_purpose` derivation). The aggregation lives in ONE helper
(`scripts/openspec_aggregate_specs.py`) used by both archive paths.

#### Scenario: aggregation creates a missing capability spec

Given a scratch change whose capability spec is missing,
When the shared helper aggregates it,
Then the capability spec exists with a real Purpose and `## Requirements`.

- **Test:** tests/test_openspec_backfill_specs.py::test_aggregate_change_creates_a_missing_spec

#### Scenario: aggregation never rewrites an existing spec

Given a capability spec that already exists,
When the shared helper aggregates a change for the same capability,
Then the existing spec is left byte-identical.

- **Test:** tests/test_openspec_backfill_specs.py::test_aggregate_change_skips_an_existing_spec

#### Scenario: the real tree has no missing archived capability

Given the retrofilled tree,
When every archived change's capability specs are checked against `openspec/specs/`,
Then nothing is missing.

- **Test:** tests/test_openspec_backfill_specs.py::test_the_real_tree_has_no_missing_archived_capability

#### Scenario: both archive paths wire the ONE helper

Given the Makefile and `openspec_record_pr`,
When the aggregation helper is inspected,
Then the `openspec-archive` recipe runs it and `openspec_record_pr` delegates to it.

- **Test:** tests/test_openspec_backfill_specs.py::test_the_open_spec_archive_recipe_wires_the_helper
- **Test:** tests/test_openspec_backfill_specs.py::test_record_pr_delegates_to_the_shared_helper
