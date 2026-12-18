# local-stages

## ADDED Requirements

### Requirement: The stage registry is the single source of truth for the local runner

The registry (`dagger/local-stages.json`) MUST declare every stage the host runner executes, with at least: name, make target, group (parallel grouping), needs (dependencies, stage names), timeout_minutes and write_class.

#### Scenario: A reader can follow the issue to the registry

- **Given** the registry at `dagger/local-stages.json`
- **When** a reviewer reads the proposal (Issue: #1960) and the registry
- **Then** every stage the runner will execute is declared (lint, openspec-check, validate, test, image-cache) with its target, group, needs, timeout and write class
- **Test:** tests/test_local_stages.py::test_every_stage_is_validly_shaped

### Requirement: The guard fails loudly on a broken registry

The guard MUST exit non-zero (exit 2, never a silent skip) and name the defect: a missing make target, a dangling `needs` edge, a duplicate stage name, an unknown write class, a bad timeout, a cycle or an unknown registry version.

#### Scenario: An out-of-tree make target is rejected

- **Given** a registry whose stage targets a make target that does not exist in the live Makefile
- **When** `make local-check` is run
- **Then** it exits non-zero naming the defect
- **Test:** tests/test_local_stages.py::test_broken_registry_exits_2

#### Scenario: A dangling needs edge is rejected

- **Given** a registry whose stage needs a stage name that does not exist
- **When** the guard runs
- **Then** it exits non-zero naming the dangling edge
- **Test:** tests/test_local_stages.py::test_dangling_needs_exits_2

#### Scenario: A cycle in needs is rejected

- **Given** a registry where stage A needs B and B needs A
- **When** the guard runs
- **Then** it exits non-zero naming the cycle
- **Test:** tests/test_local_stages.py::test_cyclic_needs_exits_2
