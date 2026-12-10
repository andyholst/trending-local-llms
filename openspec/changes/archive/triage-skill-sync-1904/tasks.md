# Tasks

- [x] 1. Sync the issue-triage procedure ADDITIVELY into `agents/tll-planner/skills/tll-issue-triage/SKILL.md`, verbatim from issue #1904 (rule 3b — nothing removed; the planner's own lane skill untouched beside it).
- [x] 2. Add the mirror guard `tests/test_triage_skill_sync.py` (the `test_parallel_lane_rulebook` pattern): skill existence + frontmatter name, the additive half, and the Done-when needles — verified RED on the base revision `f6a10eff`, GREEN on this change.
- [x] 3. `ARCHITECTURE.md` §7 quick-pointer line for the new guard, in the same change (rule 6h).
- [x] 4. `findings/1904.md` carries the owed §8 row with the registered owed-row marker; `make file-findings ISSUE=1904` files the tracker issue once the fix loop is green (rule 6g).
- [x] 5. Regenerate the root `OPENSPEC.md` index (`make openspec-index`) and pass `make openspec-check`.
- [~] 6. Land the AGENTS.md §8 row naming `tests/test_triage_skill_sync.py` and the guard `test_triage_skill_sync` — blocked: rule 3c human sign-off (AGENTS.md protected in a headless leg)
- [x] 7. Commit, push, open the PR (Closes #1904) and record + archive the change through `make openspec-record-pr ISSUE=1904`.
