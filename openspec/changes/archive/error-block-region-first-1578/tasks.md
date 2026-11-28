# Tasks: error-block-region-first-1578

- [x] Fetch `origin/master` and cut a worktree at `9514ff8418607b490c8bd87584f729e815a88f59`
- [x] Replace `AGENTS.md:940` (rule 6r) with the approved AFTER fence, verbatim
- [x] Replace `AGENTS.md:2448` (§8 row) with the approved AFTER fence, verbatim
- [x] Prove changed lines exactly `[940, 2448]`, old needles 1 → 0, §8 pipes 4 → 4, no section drift, trailing `0a`
- [x] Add the RED-first guard driving the real `extract_error_block` plus the two rulebook byte pins
- [x] Write `findings/1578.md` with Evidence / Why / Done when
- [x] Regenerate `OPENSPEC.md` with `scripts/openspec_index.py --write`
- [x] Run `make lint`, `make owed-rows-check REPO=andyholst/trending-local-llms`, openspec-check and archive-check
- [x] Push the branch and open a READY PR closing #1578 with `Closes #1578` in title and body
