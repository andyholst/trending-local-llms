# Tasks: gh-identity-row-1671

- [x] The owed text was read from issue #1671's own body (its `Done when` + registered owed marker), not re-invented.
- [x] The tracked change exists (this directory) before the edit — rule 6f.
- [x] §8: the EXISTING `tests/test_gh_json_fields.py` §8 row (extended in place by the batch change) names `test_a_planted_jq_path_is_refused` — verified: `make owed-rows-check` reports #1671 LANDED AGENTS.md:<line>.
- [x] `tests/test_agents_rows.py` pins the needle — verified: the suite passes on this head and answers RED on `origin/master`'s `AGENTS.md`.
- [x] `findings/1671.md` carries the registered owed-row marker — verified: `make findings-check ISSUE=1671` OK.

Ship contract (outside the checklist — merge-time acts, rule 6f): PR #1911 carries the paired `closes` bindings; `make openspec-record-pr ISSUE=1671 PR=1911` records AND archives this change at the merge; the owner directive of 2026-12-10 is the attended rule-3c sign-off recorded in `findings/1671.md`.

