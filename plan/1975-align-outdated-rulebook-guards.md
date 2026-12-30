# 1975 - Align outdated rulebook guards with current AGENTS.md draft
> status: in progress
> issue: https://github.com/andyholst/trending-local-llms/issues/1975
> summary: Keep the current AGENTS.md draft byte-identical while explicitly retiring or updating tests and guards that require numbered-rulebook sections absent from that draft.

## Acceptance criteria
- [x] `AGENTS.md` remains byte-identical to `origin/master` (Git blob `5b48c2a7c9d0a5d6b2030766a9a4187133dad7d7`).
- [x] Tests and guards requiring missing §6–§8 content are retired or updated to match the current draft; obsolete assertions are printed as `[retired]`, not silently skipped.
- [x] Real artifact checks remain active, including ARCHITECTURE anchors, OpenSpec binding, and owed-row derivation.
- [x] The pre-existing six-month OpenSpec binding defect is fixed by `Issue: #1973` in its proposal.
- [x] Full `make test` was run before PR creation: rc=0, 212 modules passed; 159 retired numbered-rulebook assertions were reported.
- [x] The PR includes this plan and an OpenSpec change bound to Issue #1975.
