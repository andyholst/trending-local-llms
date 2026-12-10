## ADDED Requirements

### Requirement: The read-credential closure-proof owed §8 row is written and pinned

`AGENTS.md` §8 MUST carry the owed needle `test_the_merge_job_proves_closure_with_a_credential_that_can_read_issues` verbatim and contiguous on the NEW `tests/test_verify_closure.py` §8 row this batch adds, and `tests/test_agents_rows.py` MUST fail when the row is removed or stops naming the needle.

#### Scenario: the owed needle is on the row

- **Given** the §8 table of `AGENTS.md` after this change
- **When** `tests/test_agents_rows.py::test_the_gh_identity_owed_rows_are_written` searches it
- **Then** the row names `test_the_merge_job_proves_closure_with_a_credential_that_can_read_issues` and `make owed-rows-check` reports #1687 LANDED with `AGENTS.md:<line>` evidence
- **Test:** tests/test_agents_rows.py::test_the_gh_identity_owed_rows_are_written

