# agent-delivery-rules capability spec

## ADDED Requirements

### Requirement: Registry publication and remote CI runners are prohibited
The rulebook shall prohibit publishing any GHCR artifact or writing to any registry and shall prohibit running or enabling GitHub or GitLab CI runners or workflow files. It shall state that `.bak` workflows and `AGENTS.md`/agent SOUL/skill files are not executable runners.

#### Scenario: the shipped rulebook names every prohibition
**Given** the updated `AGENTS.md`
**When** the rulebook guard reads §2 rule 1b
**Then** the rule names GHCR, any registry, GitHub, GitLab, workflow execution, and non-executable agent rulebooks
- **Test:** tests/test_local_audit_rulebook.py::test_rulebook_bans_registry_publication_and_remote_runners

### Requirement: Delivery reuses a fresh worktree and an existing PR
Before pushing or creating a PR, the agent shall fetch the latest upstream default branch, work from a worktree cut from that fetched base, search for an existing PR covering the same scope, and update that PR rather than opening a duplicate. One issue belongs to one PR.

#### Scenario: a duplicate PR cannot be opened for work already covered
**Given** an open PR covering the same issue and scope
**When** the delivery guard reads §7b
**Then** the rule requires the freshly fetched `origin/master`, a worktree, reuse of the existing PR, and one-issue-per-PR delivery
- **Test:** tests/test_local_audit_rulebook.py::test_rulebook_requires_fresh_base_and_pr_dedup

### Requirement: Local-only TLL work requires full local tests
When no image/PR is published and no GitHub or GitLab pipeline is triggered, every TLL lane shall run the full `make test` in its worktree; data/contract changes shall also run `make validate`. The rule shall prohibit publishing or triggering a remote runner as a substitute for local verification.

#### Scenario: local-only work cannot skip the full suite
**Given** a TLL lane with no publishing or remote pipeline
**When** the rulebook guard reads §7b and §8
**Then** the rule requires full `make test`, prohibits publishing or triggering, and names the guard
- **Test:** tests/test_local_audit_rulebook.py::test_rulebook_requires_full_local_suite_without_remote_pipelines

### Requirement: README regeneration includes the local-CI section
`render_readme` shall generate the existing local-CI section instead of requiring a hand-edit of `README.md`.

#### Scenario: the same store is rendered repeatedly
**Given** the corrected store and the existing README with the local-CI section
**When** `make render-readme` runs
**Then** the README is byte-identical to the re-render and a second run changes nothing
- **Test:** tests/test_render_only.py::test_render_only_touches_the_readme_and_nothing_else
- **Test:** tests/test_cross_model_attribution.py::test_the_readme_renders_no_copied_row

### Requirement: Rulebook guards tolerate additive rulebook edits
The #1578 guard shall locate the approved §6r and §8 clauses by content rather than absolute line numbers or §8 section length.

#### Scenario: additive AGENTS.md lines do not break the guard
**Given** the updated `AGENTS.md` with additional lines before the approved clauses
**When** the guard reads the real file
**Then** both approved clauses are found and every stale needle is refused
- **Test:** tests/test_rulebook_error_block_region_first_1578.py::test_rulebook_names_region_first_at_both_approved_anchors

### Requirement: The new behavior has a guard and a rule-3c declaration
The §8 guard row shall name the regression module and issue #1963, and the §7b declaration shall identify the §2 and §7b changes as review-required.

#### Scenario: dropping the guard or declaration turns the suite red
**Given** the updated rulebook
**When** the guard checks the §8 row and declaration
**Then** the row names `tests/test_local_audit_rulebook.py` and #1963 and the declaration names #1963
- **Test:** tests/test_local_audit_rulebook.py::test_rulebook_guard_row_and_declaration
