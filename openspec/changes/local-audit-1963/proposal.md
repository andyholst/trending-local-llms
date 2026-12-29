# Proposal: local-audit-1963

Issue: #1963

## Why
PR #1967 already declares the no-GHCR/no-GitHub rule, but the owner's latest directive also bans GitLab runners, executable agent rulebooks, and duplicate PRs. Those behaviors need an explicit rulebook home and a regression guard rather than remaining in chat.

## What Changes
- Expand `AGENTS.md` §2 rule 1b to prohibit every GHCR artifact/registry write and every GitHub or GitLab runner/workflow execution, including `.bak` files and executable use of `AGENTS.md` or agent SOUL/skill files.
- Add an `AGENTS.md` §7b delivery bullet requiring a freshly fetched `origin/master`, a worktree, and reuse of an existing PR instead of a duplicate PR.
- Add a local-only §7b full-suite bullet: when no image/PR is published and no GitHub/GitLab pipeline is triggered, every TLL lane runs full `make test` (and `make validate` for data/contract changes).
- Add `tests/test_local_audit_rulebook.py` and its `AGENTS.md` §8 guard row plus the rule-3c declaration.
- Make the #1578 rulebook guard content-anchored so additive `AGENTS.md` edits do not break its absolute-line and §8-length pins.
- Move the existing local-CI README section into `render_readme` so README regeneration is drift-clean.
- Remove the publishing-image test module and its publishing assertions, retaining workflow inspection coverage in `tests/test_workflows.py`.
- Make disabled `.bak` workflows readable by inspection, architecture, and guard checks without activating pipelines; regenerate `ARCHITECTURE.md` and lock temporary runner links with `tests/test_test_runner.py`.
- Give `tests/test_local_report.py` a direct `main()` runner so the unit-test wiring guard is green.
- Resolve the raw `StairCut` spelling to the registered `TandemLLM` runtime in `ENGINE_NAME_ALIASES`, removing the stale REPEAT failure without depending on network metadata.
- Track the change in `openspec/changes/local-audit-1963/`, regenerate `OPENSPEC.md`, and record the per-issue analysis in `findings/1963.md`.

## Impact
PR #1967 is updated in place. No workflow or `.bak` file is edited, no image is built or published, and no data contract, model JSON, raw feed, or generated model README table is changed.

## Not covered
Schema-contract evolution, supported-engine maintenance, one-month feed collection, and model README regeneration remain separate work.
