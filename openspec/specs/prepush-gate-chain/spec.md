# prepush-gate-chain Specification

## Purpose
Every pre-push gate today is a separate manual invocation — `make lint`, `make findings-check`, `make openspec-check`, `make owed-rows-check`, `make pipeline-failure-guard-check`, the owed-row pin modules — run one at a time in whatever order the moment remembers. Measured in this session: PR…

## Requirements

# Spec: prepush-gate-chain

### Requirement: The pre-push chain runs every fast gate in order and fails fast

`make prepush-check` SHALL run the fast local gate chain in ONE command — `lint`, the findings pre-push guard, `openspec-check`, `architecture-check`, `pipeline-failure-guard-check`, `owed-rows-check` — in that order, stopping at the first red step and printing a per-step banner so a lane knows which gate notified it. The owed-rows step is a REPORT: its ledger-trust exit 2 (an unreadable/malformed ledger item) is WARNED, because repairing the ledger is the queued-alarm sweep's job and not this push's gate.

#### Scenario: a green chain on an implementation branch

- **Given** a feature branch that names an issue and carries a well-formed `findings/<issue>.md`
- **When** `make prepush-check` runs
- **Then** every step passes and the chain exits 0
- **Test:** tests/test_prepush_check.py::test_the_chain_names_every_required_gate_in_order

#### Scenario: a red gate stops the chain

- **Given** a gate that exits non-zero
- **When** the chain reaches that step
- **Then** no later step runs and the chain exits non-zero (make's own fail-fast on the recipe's commands — no `-`-prefixed line may swallow a failure)
- **Test:** tests/test_prepush_check.py::test_the_chain_fails_fast_and_banners_every_step

#### Scenario: a pre-existing malformed ledger item does not gate the push

- **Given** an owed-row ledger carrying an unreadable/malformed item (its repair is the queued-alarm sweep's job)
- **When** the chain reaches the owed-row report step
- **Then** the step WARNs and the chain still completes
- **Test:** tests/test_prepush_check.py::test_the_chain_fails_fast_and_banners_every_step

### Requirement: The findings step is shape-aware

The chain's findings pre-push step SHALL mirror the CI gate's shape exemption: keeper and refresh branches carry no implemented issue (rule 6e), so the step reports SKIPPED for them instead of reddening a push that names no issue.

#### Scenario: a keeper or refresh branch skips the findings step

- **Given** a branch matching `ci/keeper-%` or `ci/trending-refresh-%`
- **When** the chain runs
- **Then** the findings step reports SKIPPED and the chain continues with the remaining gates
- **Test:** tests/test_prepush_check.py::test_the_findings_step_is_shape_exempt_for_keeper_and_refresh_branches

#### Scenario: an implementation branch resolves its issue from the branch

- **Given** an implementation branch that names an issue
- **When** the findings step runs
- **Then** it delegates to `findings-check-for-pr PREPUSH=1` (#1804), which resolves the issue from the branch and refuses a missing or malformed analysis
- **Test:** tests/test_prepush_check.py::test_the_findings_step_resolves_its_issue_from_the_branch

### Requirement: CI runs the same command

The chain SHALL be wired into `qa-validate`'s `validate` job, so the command CI runs is byte-identical to the command a lane runs locally (rule 6m).

#### Scenario: qa-validate calls the chain

- **Given** `.github/workflows/qa-validate.yml`
- **When** the `validate` job's steps are read
- **Then** one step runs `make prepush-check`
- **Test:** tests/test_prepush_check.py::test_qa_validate_calls_the_same_command

### Requirement: The chain stays fast — the full suite is CI-only

The chain SHALL NOT run the full test suite or the live smoke locally; those stay CI-only (owner directive 2026-11-23, #1423/#1589).

#### Scenario: the chain never runs the full suite locally

- **Given** the chain's recipe
- **When** it is parsed
- **Then** it invokes no `make test`, no bare pytest and no direct test-runner call — only the fast gate targets above
- **Test:** tests/test_prepush_check.py::test_the_chain_never_runs_the_full_suite_locally
