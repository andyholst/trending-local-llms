# Tasks — vram-tier-audit-1902

- [x] 1. `scripts/validate.py`: `check_vram_tier_audit(store, as_of=None)` — report-only, the four gap classes + TOTAL; registered in the `data` stage (rules 6d/6m wiring via `_validate-data`'s `--only` list, proven by `tests/test_validate.py::test_every_check_is_wired_to_a_stage_and_a_makefile_target`).
- [x] 2. `scripts/update_trending.py`: the unmeasured-RAM flag in `render_readme` (deterministic count, no date); `README.md` regenerated via the issue-#195 render-only seam (`make _render-readme`) — "README in sync with JSON" verified.
- [x] 3. `tests/test_vram_tier_audit.py`: RED on base `8026989` (rc=1, 6 FAIL) / GREEN on this branch (rc=0, 12 PASS); `tests/test_validate.py` 203/0 and `tests/test_readme_render.py` 57/0 stay green; `python3 scripts/validate.py --only data` prints the audit with the real counts (63 RAM / 68 weight / 110 stale / 1 not stated).
- [x] 4. `findings/1902.md` — the owed AGENTS.md §8 row declared with the registered owed-row marker; `make file-findings ISSUE=1902` files the tracker issue after the fix loop is green (rule 6g).
- [x] 5. `OPENSPEC.md` regenerated; `make openspec-check`, `make lint`, `make architecture-check`, `make findings-check ISSUE=1902` pass.
- [~] 6. Land the AGENTS.md §8 row naming `tests/test_vram_tier_audit.py` — blocked: rule 3c human sign-off (AGENTS.md is protected in a headless leg; the full row text is in `findings/1902.md`)
- [x] 7. Commit, push `ci/vram-tier-audit-1902`, open the PR (one `Closes #1902`), `openspec-record-pr ISSUE=1902 PR=<n>` records and archives, then monitor the pipeline to green.
