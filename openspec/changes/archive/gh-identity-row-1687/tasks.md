# Tasks: gh-identity-row-1687

- [x] The owed text was read from issue #1687's own body (its `Done when` + registered owed marker), not re-invented.
- [x] The tracked change exists (this directory) before the edit — rule 6f.
- [x] §8: the NEW `tests/test_verify_closure.py` §8 row this batch adds names `test_the_merge_job_proves_closure_with_a_credential_that_can_read_issues` — verified: `make owed-rows-check` reports #1687 LANDED AGENTS.md:<line>.
- [x] `tests/test_agents_rows.py` pins the needle — verified: the suite passes on this head and answers RED on `origin/master`'s `AGENTS.md`.
- [x] `findings/1687.md` carries the registered owed-row marker — verified: `make findings-check ISSUE=1687` OK.

Ship contract (outside the checklist — merge-time acts, rule 6f): PR #1911 carries the paired `closes` bindings; `make openspec-record-pr ISSUE=1687 PR=1911` records AND archives this change at the merge; the owner directive of 2026-12-10 is the attended rule-3c sign-off recorded in `findings/1687.md`.

