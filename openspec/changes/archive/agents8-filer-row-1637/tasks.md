# Tasks: agents8-filer-row-1637

- [x] The owed text was read from issue #1637's own body (its `Done when` + registered owed marker), not re-invented.
- [x] The tracked change exists (this directory) before the edit — rule 6f.
- [x] §8: the EXISTING row extended IN PLACE with `test_cancelled_and_empty_signature_runs_never_form_a_pr_blockage` — verified: `make owed-rows-check` reports #1637 LANDED AGENTS.md:<line>.
- [x] `tests/test_agents_rows.py` pins the needle — verified: the suite passes on this head and answers RED on `origin/master`'s `AGENTS.md`.
- [x] `findings/1637.md` carries the registered owed-row marker — verified: `make findings-check ISSUE=1637` OK.

Ship contract (outside the checklist — merge-time acts, rule 6f): PR #1906 carries the paired `closes` bindings; `make openspec-record-pr ISSUE=1637 PR=1906` records AND archives this change at the merge; the owner directive of 2026-12-10 is the attended rule-3c sign-off recorded in `findings/1637.md`.

