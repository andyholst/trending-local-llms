# Tasks: agents-collab-doc-guards-1841

- [x] Extend the EXISTING `tests/test_fleet_lifecycle.py` / `make fleet-host-sync-check` §8 row at `AGENTS.md:2514` IN PLACE with the three approved guard names and the canonical-doc / cadence-not-timer contract
- [x] Verify one physical line changed, pipe count 3 unchanged, one row for that module, each new needle exactly once, no other AGENTS.md line, no mixed-shape wording, no schema/data/workflow/schedule change
- [x] Write `findings/1841.md` with the missing-row evidence, the owner authorization / planner dispatch / reviewer PASS chain and the done-when criteria
- [x] Run `make owed-rows-check REPO=andyholst/trending-local-llms` and confirm #1841 flips from OUTSTANDING to `LANDED AGENTS.md:2514`
- [x] OpenSpec change (proposal bound to `Issue: #1841`, Given/When/Then spec with real `- **Test:**` references, all tasks ticked) + `OPENSPEC.md` regenerated
- [x] Fast offline gates green (`make lint`, `make openspec-check`, archive-check, targeted `tests/test_fleet_lifecycle.py`)
- [x] PR opened READY with `Closes #1841` in title AND body; `qa-validate` merges on green `validate` + `live-smoke`
