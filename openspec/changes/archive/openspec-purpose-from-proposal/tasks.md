# tasks

- [x] Add `scripts/openspec_purpose.py` — derive a one-line Purpose from the archived
  proposal's `## Why` (fallback `## What Changes`), replace the measured TBD placeholder in
  every aggregated spec carrying it, refuse loudly on a missing archive dir or unusable
  proposal (verified: guard module green, refusals exercised)
- [x] Wire the seam into the `openspec-archive` Makefile recipe after the CLI archive and
  the newline seam (verified: recipe-wiring assertion green)
- [x] Add `tests/test_openspec_purpose.py` — RED-first, grammar pinned against the measured
  CLI placeholder, scratch-tree fixtures driving the real script (verified: module green)
- [x] ARCHITECTURE.md §6 row for the script + §10 inventory regenerated via
  `make architecture-refresh` in the same commit (verified: architecture-check green)
- [x] Pre-push proofs green: `make lint`, `make prepush-check`, guard modules run via
  `scripts/run_tests.sh` (verified before commit)
