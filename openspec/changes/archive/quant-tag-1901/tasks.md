# Tasks — quant-tag-1901

- [x] 1. `scripts/update_trending.py`: `canonical_quant_tag(quant)` + `_QUANT_TAG_PATTERNS` — leading known quant token → canonical family tag; ambiguous prose → `None` (rule 2, never invent). `Callable` import added for the pattern-table annotation.
- [x] 2. `scripts/validate.py`: `check_quant_tag_coverage(store)` — report-only, derives on the fly (never stores — `split_store` rewrites measurements.json on every write), registered in the `data` stage (rules 6d/6m wiring proven by `test_every_check_is_wired_to_a_stage_and_a_makefile_target`). Real coverage: 204/611 rows (33%).
- [x] 3. `tests/test_quant_tag.py`: RED on base `8e8371d` (rc=1, 3 FAIL) / GREEN on this branch (rc=0, 28 PASS); `tests/test_validate.py` 204/0 and `tests/test_vram_tier_audit.py` 12/0 stay green; `python3 scripts/validate.py --only data` prints the coverage line with the real counts.
- [x] 4. `findings/1901.md` — the owed AGENTS.md §8 row declared with the registered owed-row marker; `make file-findings ISSUE=1901` files the tracker after the fix loop is green (rule 6g).
- [x] 5. `OPENSPEC.md` regenerated; `make openspec-check`, `make lint`, `make architecture-check`, `make findings-check ISSUE=1901` pass.
- [~] 6. Land the AGENTS.md §8 row naming `tests/test_quant_tag.py` — blocked: rule 3c human sign-off (AGENTS.md is protected in a headless leg; the full row text is in `findings/1901.md`)
- [x] 7. Commit, push `ci/quant-tag-1901`, open the PR (one `Closes #1901`), `openspec-record-pr ISSUE=1901 PR=<n>` records and archives, then monitor the pipeline to green.
