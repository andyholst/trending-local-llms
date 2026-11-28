# Tasks: perpetual-loop-mirrors-1876

- [x] Re-read the #1876 thread + dispatch, post the signed working claim, apply the twice-claim race guard, fetch `origin/master` (`3b7d6acd0f7068452817477c7d4ca04ba219baaa`) and cut the worktree/branch `fix/perpetual-loop-mirrors-1876`.
- [x] Add `tests/test_perpetual_loop_mirrors.py` as a real-file RED-first guard; prove it fails on the untouched base (5 passed / 2 failed, rc=1).
- [x] Propagate the operational rule into `agents/tll-planner/skills/tll-planner/SKILL.md`; verify the guard's skill half is green (21 passed / 1 failed, rc=1 — the remaining failure is the SOUL half).
- [~] Add the four-point "Perpetual loop" section to `agents/tll-planner/SOUL.md` — blocked: rule 3c human sign-off (SOUL.md protected in a headless leg; the harness refused the write and explicitly forbade retrying via another path). Exact intended diff is on issue #1876.
- [x] Record the blocked protected write as a finding in `findings/1876.md`.
- [x] Add this OpenSpec change: proposal + Given/When/Then capability spec + task checklist, and regenerate `OPENSPEC.md`.
- [x] Run the fast offline checks available on this head (focused guard, `make lint`, `make openspec-check`, `make architecture-check`, `make findings-check ISSUE=1876`) and report their verdicts on the issue.
