# Tasks: apple-silicon-before-registry-1885

- [x] Post the signed working-claim and pass the twice-claim race guard on issue #1885; fetch `origin/master` and cut worktree/branch `fix/apple-silicon-before-registry-1885` from base `8a371fea168eea6123347ce3a6d34235bea1b198`
- [x] Reproduce the defect with a read-only real-store probe: 24 bare M1–M6 rows = 21 Metal + 2 Bosgame-M5 ROCm + exactly 1 CUDA defect (qwen3-0.6b M4 Pro)
- [x] Add the word-bounded bare Apple-chip guard in `scripts/update_trending.py::measurement_backend()` after the NVIDIA/AMD guards and before the registry lookup, leaving #1864 and #1866/#1868 behaviour untouched
- [x] Add the real-file guard `tests/test_apple_silicon_before_registry_1885.py` (14 checks, real `flatten_store()` + store registry, no mocks) invoked from its `main()` and auto-collected by `scripts/run_tests.sh`; RED on untouched base (PASSED 11 | FAILED 3, rc=1) and GREEN on the fixed head (PASSED 14 | FAILED 0, rc=0)
- [x] Run all four sibling classifier guards on the head: nvidia-before-registry (32/0), dgx-gb10-cuda (37/0), dgx-spark-clarification-1868 (21/0), amd-backend (122/0)
- [x] Run `make render-readme` twice (host and container recipes): rc=0, byte-identical README sha256 `5ee9b02cbc0c9700bf0bddfa6fd966a1cd2fa522031f2959ccc86198f3eaa715`, only the qwen3-0.6b row moves CUDA→Metal
- [x] Add this change dir (proposal + Given/When/Then spec + ticked tasks), regenerate `OPENSPEC.md`, and write `findings/1885.md`
- [x] Run the fast offline gates at the exact head: `make lint`, `make openspec-check`, `make architecture-check`, `make findings-check ISSUE=1885`, and the new test module; push and let CI run the full `make test`
- [x] Open a single-purpose READY PR whose title and body both carry `Closes #1885`, run `make pr-message-check PR=<n>`, record the PR on the change with `make openspec-record-pr ISSUE=1885 PR=<n>`, and post the PR handover on the issue thread
