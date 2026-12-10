## ADDED Requirements

### Requirement: The planted --jq path refusal owed §8 row is written and pinned

`AGENTS.md` §8 MUST carry the owed needle `test_a_planted_jq_path_is_refused` verbatim and contiguous on the EXISTING `tests/test_gh_json_fields.py` §8 row (extended in place by the batch change), and `tests/test_agents_rows.py` MUST fail when the row is removed or stops naming the needle.

#### Scenario: the owed needle is on the row

- **Given** the §8 table of `AGENTS.md` after this change
- **When** `tests/test_agents_rows.py::test_the_gh_identity_owed_rows_are_written` searches it
- **Then** the row names `test_a_planted_jq_path_is_refused` and `make owed-rows-check` reports #1671 LANDED with `AGENTS.md:<line>` evidence
- **Test:** tests/test_agents_rows.py::test_the_gh_identity_owed_rows_are_written

