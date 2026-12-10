## ADDED Requirements

### Requirement: The error-class grouping owed §8 row is written and pinned

`AGENTS.md` §8 MUST carry the owed needle `test_the_master_schedule_half_files_one_issue_per_error_class` verbatim and contiguous on the EXISTING row this issue's owed marker names, and `tests/test_agents_rows.py` MUST fail when the row is removed or stops naming the needle.

#### Scenario: the owed needle is on the row

- **Given** the §8 table of `AGENTS.md` after this change
- **When** `tests/test_agents_rows.py::test_the_filer_read_cap_and_error_class_rows_are_written` searches it
- **Then** the row names `test_the_master_schedule_half_files_one_issue_per_error_class` and `make owed-rows-check` reports #1611 LANDED with `AGENTS.md:<line>` evidence
- **Test:** tests/test_agents_rows.py::test_the_filer_read_cap_and_error_class_rows_are_written

