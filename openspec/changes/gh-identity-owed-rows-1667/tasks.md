# Tasks: gh-identity-owed-rows-1667

Issue: #1667 · #1671 · #1685 · #1721 · #1701 · #1687

- [x] Read the six issues' Done-when text and registered markers.
- [x] Correct the §6s push-identity sentence (LOCAL intent is not evidence; `push_identity_proved=` is; credential scope stays the owner's ruling — #1667).
- [x] Extend the `tests/test_auto_merge_rebase.py` §8 row in place with #1667's four guards.
- [x] Extend the `tests/test_gh_json_fields.py` §8 row in place with BOTH read surfaces and the four `--jq`-surface guards, dropping the "stay exempt" wording (#1671/#1685/#1721).
- [x] Add the NEW §8 row for `tests/test_verify_closure.py` naming both credential guards (#1687/#1701).
- [x] Pin the rows in `tests/test_agents_rows.py` (RED-first against `origin/master`: the needles are absent at the base).
- [x] Write the six `findings/<issue>.md` records with the registered owed-row markers; `make findings-check` rc=0 for all six.
- [x] `make owed-rows-check` reports all six LANDED with `AGENTS.md:<line>` evidence; `make lint` rc=0; `make openspec-check` rc=0.

## Shipping contract (not a checklist item)

The PR body carries the five-section message pattern and the paired `Closes` bindings (#1063 precedent); `make openspec-record-pr` records AND archives this change at the PR head; qa-validate's `openspec-archive-check` and `auto-merge` land it once `validate` + `live-smoke` are green on the exact head.

