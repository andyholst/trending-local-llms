# Tasks: gh-identity-row-1701

- [x] The owed text was read from issue #1701's own body (its `Done when` + registered owed marker), not re-invented.
- [x] The tracked change exists (this directory) before the edit — rule 6f.
- [x] §8: the NEW `tests/test_verify_closure.py` §8 row this batch adds names `test_a_gh_failure_names_the_credential_variable_in_use` — verified: `make owed-rows-check` reports #1701 LANDED AGENTS.md:<line>.
- [x] `tests/test_agents_rows.py` pins the needle — verified: the suite passes on this head and answers RED on `origin/master`'s `AGENTS.md`.
- [x] `findings/1701.md` carries the registered owed-row marker — verified: `make findings-check ISSUE=1701` OK.

Ship contract (outside the checklist — merge-time acts, rule 6f): PR #1911 carries the paired `closes` bindings; `make openspec-record-pr ISSUE=1701 PR=1911` records AND archives this change at the merge; the owner directive of 2026-12-10 is the attended rule-3c sign-off recorded in `findings/1701.md`.

