# local-run

## ADDED Requirements

### Requirement: The runner executes the registry chained and in parallel

`make local-run` MUST run every stage in `dagger/local-stages.json`: stages with no un-run dependencies execute concurrently, `needs` edges are honoured, and a stage whose dependency failed is reported SKIPPED — never attempted.

#### Scenario: Independent stages run concurrently

- **Given** a registry with stages in the same phase
- **When** the runner starts
- **Then** all those stages execute concurrently in one phase
- **Test:** tests/test_local_run.py::test_dry_run_is_green

#### Scenario: A dependency failure skips the dependent

- **Given** stage B needs stage A and stage A fails
- **When** the runner executes the graph
- **Then** stage B is reported SKIPPED and never attempted
- **Test:** tests/test_local_run.py::test_broken_fixture_fails_fast

### Requirement: The runner fails loudly on a broken registry

It MUST exit non-zero (exit 2) naming the defect, never a silent skip: a missing registry, a `--only` target not in the registry, a missing target makes the whole run fail before any stage is attempted.

#### Scenario: A missing registry is refused

- **Given** a registry path that does not exist
- **When** the runner is invoked
- **Then** it exits 2 naming the defect
- **Test:** tests/test_local_run.py::test_broken_registry_exits_2

#### Scenario: --only honours transitive needs

- **Given** a `--only test` invocation
- **When** the plan is computed
- **Then** the plan carries test's transitive needs (image-cache)
- **Test:** tests/test_local_run.py::test_only_honours_transitive_needs
