## ADDED Requirements

### Requirement: The non-heading-section refusal owed §8 row is written and pinned

`AGENTS.md` §8 MUST carry the owed needle `test_an_explicit_owed_row_section_that_is_not_a_heading_is_refused` verbatim and contiguous on the EXISTING row this issue's owed marker names, and `tests/test_agents_rows.py` MUST fail when the row is removed or stops naming the needle.

#### Scenario: the owed needle is on the row

- **Given** the §8 table of `AGENTS.md` after this change
- **When** `tests/test_agents_rows.py::test_the_filer_owed_rows_refusal_pins_are_written` searches it
- **Then** the row names `test_an_explicit_owed_row_section_that_is_not_a_heading_is_refused` and `make owed-rows-check` reports #1655 LANDED with `AGENTS.md:<line>` evidence
- **Test:** tests/test_agents_rows.py::test_the_filer_owed_rows_refusal_pins_are_written

