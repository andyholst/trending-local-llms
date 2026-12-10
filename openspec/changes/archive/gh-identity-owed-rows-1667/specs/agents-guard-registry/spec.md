# Spec: agents-guard-registry

## ADDED Requirements

### Requirement: The gh-identity and field-contract owed rows are WRITTEN

The six owed §8 rows (#1667/#1671/#1685/#1721/#1701/#1687) are extended or added IN PLACE, each carrying its ledger needle verbatim and contiguous, and `tests/test_agents_rows.py` pins them so a dropped row reddens `make test`.

#### Scenario: the rebase row names the proven-identity guards

- **Given** the §8 row for `tests/test_auto_merge_rebase.py`
- **When** it is read
- **Then** it names `test_the_seam_proves_the_pushed_identity_from_githubs_own_run` and its three sibling guards, and §6s states the printed identity line is LOCAL intent, not evidence
- **Test:** tests/test_agents_rows.py::test_the_gh_identity_owed_rows_are_written

#### Scenario: the field-contract row names both read surfaces

- **Given** the §8 row for `tests/test_gh_json_fields.py`
- **When** it is read
- **Then** it names `test_a_planted_jq_path_is_refused`, `test_a_planted_json_projection_path_is_refused`, `test_identity_jq_pick_rename_is_caught` and `test_the_api_read_surface_is_recorded`, and carries no "stay exempt" wording for the `--jq` surface
- **Test:** tests/test_agents_rows.py::test_the_gh_identity_owed_rows_are_written

#### Scenario: the closure-proof row exists

- **Given** the §8 table
- **When** it is read
- **Then** a row for `tests/test_verify_closure.py` names `test_the_merge_job_proves_closure_with_a_credential_that_can_read_issues` and `test_a_gh_failure_names_the_credential_variable_in_use`
- **Test:** tests/test_agents_rows.py::test_the_gh_identity_owed_rows_are_written

#### Scenario: the ledger reports the rows LANDED

- **Given** the six issues' registered owed-row markers
- **When** `make owed-rows-check` runs on this tree
- **Then** each issue reports LANDED with its `AGENTS.md:<line>` evidence
- **Test:** tests/test_owed_rows.py::main

