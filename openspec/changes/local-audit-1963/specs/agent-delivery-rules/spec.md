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

### Requirement: The new behavior has a guard and a rule-3c declaration
The §8 guard row shall name the regression module and issue #1963, and the §7b declaration shall identify the §2 and §7b changes as review-required.

#### Scenario: dropping the guard or declaration turns the suite red
**Given** the updated rulebook
**When** the guard checks the §8 row and declaration
**Then** the row names `tests/test_local_audit_rulebook.py` and #1963 and the declaration names #1963
- **Test:** tests/test_local_audit_rulebook.py::test_rulebook_guard_row_and_declaration
