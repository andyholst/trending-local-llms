# Tasks: mac-word-bound-cpu-only-1887

- [x] Post the signed working-claim and pass the ~60 s twice-claim race guard on issue #1887; fetch `origin/master` and cut worktree/branch `fix/apple-mac-word-bound-1887` from base `a0a7a4944804101972f5bed0250e475db29150aa`
- [x] Reproduce the defect with a real-store probe over `flatten_store()`: 166 rows carry the raw `mac` substring, 164 are genuine Apple/Mac hardware and exactly 2 are the `qwen3.6-35b-a3b` `"CPU-only machine (no GPU)"` rows rendered Metal
- [x] Add the real-file guard `tests/test_mac_word_boundary_1887.py` (12 checks, real `flatten_store()` + store registry, no mocks) invoked from its `main()` and auto-collected by `scripts/run_tests.sh`; RED on the untouched base (PASSED 11 | FAILED 1, rc=1) and GREEN on the fixed head (PASSED 12 | FAILED 0, rc=0)
- [x] Word-bound the literal Apple/Mac guard in `scripts/update_trending.py::measurement_backend()` with `_APPLE_HW_RE`, leaving the bare M1–M6 fallback and the #1864/#1866/#1885 NVIDIA/AMD guards untouched; all four sibling classifier guards stay green
- [x] Regenerate `README.md` with `--render-only`: two byte-identical renders, both CPU-only figures move Metal→CPU, zero data-file changes
- [x] Add this change dir (proposal + Given/When/Then spec + ticked tasks), write `findings/1887.md`, regenerate `OPENSPEC.md`, and pass `make openspec-check`
- [x] Run the fast offline gates at the exact head (`make lint`, the targeted test module, `python3 scripts/pr_body.py --check-body-file … --branch …`), open a single-purpose READY PR whose title and body both carry `Closes #1887`, record it on the change and hand over on the issue thread
