## ADDED Requirements

### Requirement: The six filer-family owed §8 rows are written and pinned

`AGENTS.md` §8 MUST carry the four owed needles on the EXISTING `tests/test_pipeline_failure_issue.py`
row (#1444, #1611, #1637, #1674 — extended in place, never a second row) and the two owed needles
on the EXISTING `tests/test_filer_owed_rows.py` row (#1388, #1655). Each needle MUST appear
verbatim and contiguous. `tests/test_agents_rows.py` MUST fail when either row is removed or
stops naming its needles, so the owed rows cannot rot back to prose.

#### Scenario: the four filer-module needles are on the one row

- **Given** the §8 table of `AGENTS.md` after this change
- **When** `tests/test_agents_rows.py::test_the_filer_read_cap_and_error_class_rows_are_written`
  searches it
- **Then** the one `tests/test_pipeline_failure_issue.py` row names all nine test functions —
  the read cap and branch set (#1444), the error-class grouping and its dry run (#1611), the
  cancelled/empty-signature blockage guards (#1637) and the cancelled-push guards (#1674)
- **Test:** tests/test_agents_rows.py::test_the_filer_read_cap_and_error_class_rows_are_written

#### Scenario: the two filer-owed-rows refusal needles are on the one row

- **Given** the §8 table of `AGENTS.md` after this change
- **When** `tests/test_agents_rows.py::test_the_filer_owed_rows_refusal_pins_are_written`
  searches it
- **Then** the one `tests/test_filer_owed_rows.py` row names
  `test_a_derived_needle_already_in_the_section_is_refused` (#1388) and
  `test_an_explicit_owed_row_section_that_is_not_a_heading_is_refused` (#1655)
- **Test:** tests/test_agents_rows.py::test_the_filer_owed_rows_refusal_pins_are_written

#### Scenario: a removed row goes red

- **Given** either §8 row deleted from `AGENTS.md`
- **When** `tests/test_agents_rows.py` runs
- **Then** its pin fails naming the missing guard row (rule 6c: each pin is RED on the base
  revision where the needles occur 0 times)
- **Test:** tests/test_agents_rows.py::test_the_filer_read_cap_and_error_class_rows_are_written

#### Scenario: the owed-row ledger reports all six rows LANDED

- **Given** the six issues' registered owed-row markers (`section=8`, the six needles) and
  the §8 rows containing those needles verbatim
- **When** `make owed-rows-check` walks the queue against this tree
- **Then** all six rows report `LANDED` with their `AGENTS.md:<line>` evidence and no
  OUTSTANDING item for #1444/#1611/#1637/#1674/#1388/#1655
- **Test:** tests/test_owed_rows.py::test_a_landed_owed_row_is_reported_with_evidence
