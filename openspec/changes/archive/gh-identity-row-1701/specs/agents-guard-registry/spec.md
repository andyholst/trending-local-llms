## ADDED Requirements

### Requirement: The credential-variable-in-use owed §8 row is written and pinned

`AGENTS.md` §8 MUST carry the owed needle `test_a_gh_failure_names_the_credential_variable_in_use` verbatim and contiguous on the NEW `tests/test_verify_closure.py` §8 row this batch adds, and `tests/test_agents_rows.py` MUST fail when the row is removed or stops naming the needle.

#### Scenario: the owed needle is on the row

- **Given** the §8 table of `AGENTS.md` after this change
- **When** `tests/test_agents_rows.py::test_the_gh_identity_owed_rows_are_written` searches it
- **Then** the row names `test_a_gh_failure_names_the_credential_variable_in_use` and `make owed-rows-check` reports #1701 LANDED with `AGENTS.md:<line>` evidence
- **Test:** tests/test_agents_rows.py::test_the_gh_identity_owed_rows_are_written

