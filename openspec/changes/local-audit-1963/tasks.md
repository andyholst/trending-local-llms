# Tasks: local-audit-1963

- [x] Expand §2 rule 1b for global no-GHCR/no-registry and no-GitHub/GitLab-runner behavior — VERIFIED: `python3 tests/test_local_audit_rulebook.py` (3/3)
- [x] Add the §7b fresh-base/no-duplicate-PR bullet and the §8 guard row plus rule-3c declaration — VERIFIED: `python3 tests/test_local_audit_rulebook.py` (3/3)
- [x] Add `tests/test_local_audit_rulebook.py` — VERIFIED: RED on `origin/master` (3 failures), GREEN on `ci/local-audit` (3/3)
- [x] Add OpenSpec tracking and `findings/1963.md`; regenerate `OPENSPEC.md` — VERIFIED: `make openspec-validate NAME=local-audit-1963`; `make openspec-index` (5 active)
- [x] Run targeted tests and fast offline gates — VERIFIED: new guard 3/3; local-stage suites 11/11, 14/14, 7/7; `make local-check` green; `make lint` and `make architecture-check` still red only on the pre-existing disabled-workflow/`.bak` drift
- [x] Add the local-only full-suite rule and guard — VERIFIED: `python3 tests/test_local_audit_rulebook.py` 4/4 green and RED on `origin/master`; full local `make test` executed (124 passed, 87 failed on pre-existing disabled-workflow/`.bak` tests); `test_agents_store_rows.py` 13/13 green
- [x] Make the #1578 rulebook guard content-anchored — VERIFIED: old absolute-line/§8-length guard was red on the current head (2 failures); updated guard is 16/16 green on the current head and `origin/master`
- [x] Make README regeneration include the local-CI section — VERIFIED: `make render-readme` rc=0; `python3 tests/test_render_only.py` 11/11; `python3 tests/test_cross_model_attribution.py` 103/103
