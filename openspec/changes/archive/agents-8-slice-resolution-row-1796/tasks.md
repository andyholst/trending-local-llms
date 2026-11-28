# Tasks: agents-8-slice-resolution-row-1796

- [x] Create the tracked change before any edit (proposal + capability spec + task checklist)
- [x] Extend the EXISTING `AGENTS.md` §8 row at line 2381 IN PLACE with the reviewer-approved CORRECTED AFTER text from comment 7245721854, verbatim — one physical line, no second row, 3 pipes → 3 pipes, all three prepush test names preserved, both new needles once
- [x] Verify byte invariants against the fetched base: only line 2381 differs, line count unchanged, file ends `0a`, the BEFORE fence round-trips to the base row byte-for-byte
- [x] Write `findings/1796.md` with the real owed-row marker and signed provenance; no defect left unrecorded
- [x] Run the fast offline gates: `make lint`, `python3 scripts/lint_linefeeds.py`, and `make owed-rows-check REPO=andyholst/trending-local-llms` reporting `#1796 ... LANDED AGENTS.md:2381`
- [x] Regenerate `OPENSPEC.md` with `scripts/openspec_index.py --write`; prove `make openspec-check` green on this head
- [x] Commit as `Andy Holst <andy.holst@protonmail.com>` with the five-section message pattern, `Closes #1796` in BOTH the commit title and the PR body
- [x] Push with an explicit `--force-with-lease` against the branch sha read from the remote, then open one READY PR with `Closes #1796` in title and body
- [x] Record and archive this change on the PR (`make openspec-record-pr ISSUE=1796 PR=<n>`), verify `openspec_archive_check.py --pr <n>`, and prove real CI registered on the exact head
- [x] After `qa-validate` merges, re-read the shipped `AGENTS.md` row on `origin/master` and confirm issue #1796 actually went CLOSED; hand over on the issue thread
