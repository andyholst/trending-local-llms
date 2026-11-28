# Tasks: agents-auto-merge-hold-row-1709

- [x] Extend the EXISTING `tests/test_workflows.py` / `test_auto_merge` / issue #787 §8 row at `AGENTS.md:2326` IN PLACE with the verbatim clause naming `test_auto_merge_holds_a_non_conforming_body` and the message-pattern hold contract
- [x] Verify one physical line changed, pipe count 3 unchanged, one row for that module, each new needle exactly once, no second row, no other AGENTS.md line changed, file ends in `0a`, no schema/data/workflow/schedule change
- [x] Write `findings/1709.md` with the missing-row evidence, the owner authorization / planner dispatch / architect design / reviewer PASS chain and the done-when criteria
- [x] Run `make owed-rows-check REPO=andyholst/trending-local-llms` and confirm #1709 flips from OUTSTANDING to `LANDED AGENTS.md:2326`
- [x] OpenSpec change (proposal bound to `Issue: #1709`, Given/When/Then spec with real `- **Test:**` references, all tasks ticked) + `OPENSPEC.md` regenerated
- [x] Fast offline gates green (`make lint`, `make openspec-check`, archive-check, targeted `tests/test_owed_rows.py` and `tests/test_workflows.py`)
- [x] PR opened READY with `Closes #1709` in title AND body; `qa-validate` merges on green `validate` + `live-smoke`
