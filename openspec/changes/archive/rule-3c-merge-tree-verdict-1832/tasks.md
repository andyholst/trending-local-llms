# Tasks: rule-3c-merge-tree-verdict-1832

- [x] Re-extract the two approved fenced blocks from comment `7222102182` and apply them from those constants — no retyping
- [x] APPEND addition 1 to the single `Rule 3c note:` line at `AGENTS.md:2290`, one space + sentence, same physical line
- [x] INSERT addition 2 as one new §8 table line immediately after the #1239 row at `AGENTS.md:2425`
- [x] Verify each distinctive needle occurs exactly once, `Rule 3c note:` occurs once, two §8 rows name the module, final byte `0a`, no other AGENTS.md line changed and removing both edits rebuilds the base byte-for-byte
- [x] Write `findings/1832.md` with the evidence, owner authorization / planner dispatch / reviewer PASS chain and done criteria
- [x] OpenSpec change (proposal bound to `Issue: #1832`, Given/When/Then spec with real `- **Test:**` references, every task ticked) and `OPENSPEC.md` regenerated
- [x] Fast offline gates green (`make lint`, `make openspec-check`, archive-check, targeted tests)
- [x] PR opened READY with `Closes #1832` in title AND body; `qa-validate` merges on green `validate` + `live-smoke`; issue verified CLOSED after merge
