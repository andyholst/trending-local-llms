# Tasks: agents8-filer-owed-rows-1444

- [x] The owed text was read from each issue's own body, not re-invented (#1444/#1611/#1637/#1674/#1388/#1655) — each issue's `Done when` + `Owed-row` marker quoted verbatim into the row extensions and the findings records
- [x] The tracked change exists (this directory) before the edit
- [x] §8: the EXISTING `tests/test_pipeline_failure_issue.py` row extended IN PLACE with the read-cap/branch-set (#1444), error-class (#1611), empty-signature (#1637) and cancelled-push (#1674) needles — one physical line, no duplicate — verified: `make owed-rows-check` reports all four `LANDED AGENTS.md:2449`
- [x] §8: the EXISTING `tests/test_filer_owed_rows.py` row extended IN PLACE with the derived-needle (#1388) and non-heading-section (#1655) refusal needles — verified: both report `LANDED AGENTS.md:2488`
- [x] `tests/test_agents_rows.py` gains `test_the_filer_read_cap_and_error_class_rows_are_written` and `test_the_filer_owed_rows_refusal_pins_are_written`, registered in `main()` — verified: the suite passes 137/0 on this head, and RED-FIRST on `origin/master`'s `AGENTS.md` all 9 filer needles + both refusal needles answer RED (9/9 + 2/2 absent at the base)
- [x] `findings/<issue>.md` records each of the six landings on the per-issue seam, each carrying the registered owed-row marker — verified: `make findings-check ISSUE=1444` OK, the other five well-formed via `--check --path`
- [x] `make owed-rows-check` reports all six rows LANDED with `AGENTS.md:<line>` evidence — measured: `landed=7 outstanding=20 problems=1` (the six + pre-landed #1633; the one problem is the pre-existing malformed #1581 marker, not this change)
- [x] Gates green on the branch: `make lint` rc=0, `python3 tests/test_agents_rows.py` 137/0, `python3 tests/test_owed_rows.py` green, index regenerated (`make openspec-index`: 2 active, 639 archived)

Ship contract (outside the checklist — merge-time acts, rule 6f): the PR carries paired `closes` bindings for #1444/#1611/#1637/#1674/#1388/#1655; qa-validate archives this change at the merge (`make openspec-record-pr`), and the owner directive of 2026-12-10 (full permissions to complete the repository's PRs and issues) is the attended rule-3c sign-off recorded in each findings file.
