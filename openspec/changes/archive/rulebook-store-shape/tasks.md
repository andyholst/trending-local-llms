# Tasks: rulebook-store-shape (#1402)

- [x] Verify the before span `AGENTS.md:1346-1353` sha256 is `8a6fa61c289be32b36801998d5f15b4e067b07ae44ed7813ab63dd73eefed5c6` (8 lines / 612 chars / 618 bytes) on freshly fetched `origin/master` `1ee1b381f2bb`, and STOP on any drift
- [x] Build the reviewed 14-line after span from a file and verify sha256 `2c7b0d9c8a53fa700aca1dd870984926d81815b365398367f251395675941267` (1076 chars / 1086 bytes)
- [x] Replace ONLY that contiguous span in `AGENTS.md`; git diff shows 8 lines replaced by 14 and nothing else
- [x] Add the §4-bounded names-only guard in `tests/test_split_store.py` and register it in `main()` — RED on base rc=1 (6 fails), GREEN on head rc=0 (25 pass)
- [x] Confirm the coexisting footprint pin `tests/test_measurement_footprint.py::test_the_rulebook_names_every_measurement_dimension` is green before and after (64/0 both)
- [x] Create the tracked OpenSpec change `rulebook-store-shape` (proposal with `Issue: #1402`, `store-docs` spec with two Given/When/Then ACs, fully ticked tasks) and list it in `OPENSPEC.md`
- [x] Write `findings/1402.md` (rule 6g) recording the RED-on-base / GREEN-on-head evidence
- [x] Run all fast gates green at the exact head: `make lint`, `make openspec-check`, `make architecture-check`, `make openspec-archive-check`, `make findings-check ISSUE=1402`, the two targeted doc guards, and a zero-diff `make render-readme`; CI runs the full `make test` / `validate` / `live-smoke`
- [x] Commit as `Andy Holst <andy.holst@protonmail.com>`, push the issue-bound branch with `--force-with-lease`, open a ready-for-review PR with `Closes #1402` in BOTH title and body, and hand over on the issue thread
