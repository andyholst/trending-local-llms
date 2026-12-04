# Tasks: comment-watch-baseline-1893

- [x] Post the signed working-claim and pass the twice-claim race guard on issue #1893; fetch `origin/master` and cut worktree/branch `fix/comment-watch-baseline-1893` from base `cf2dd217e50876eccee14f7e694d502e752c7720` (behind_base=0)
- [x] Reproduce the defect: `python3 tests/test_comment_watch.py` on the base gives `FAILED 35 | FAILED 1`, the single failure `monitor baselines the cursor once` (`baseline.startswith("2026-11-")`), while `since()` writes `2026-12-03T…Z`
- [x] Replace the hardcoded month with a computed `now - 1 day` expectation in `[now-25h, now-23h]`, plus the second-call idempotence assertion; leave the other 35 checks and `test_watcher`'s injected clock untouched
- [x] Run the targeted module: `PASSED 37 | FAILED 0`; prove the assertion has teeth by temporarily making `since()` write "today" (FAIL, then restore) and re-run green
- [x] Add this OpenSpec change (proposal + Given/When/Then spec + ticked tasks) and regenerate `OPENSPEC.md`
- [x] Run the fast offline gates: `make lint` (all components, host python), the targeted module, and the openspec sub-checks
- [x] Commit, push a READY-for-review PR whose title and body both carry `Closes #1893`, record the PR and archive the change, confirm CI registered on the new head, and hand over on the issue thread
