# disabled-workflow-tests capability spec

## ADDED Requirements

### Requirement: Publishing-image tests are removed while workflow inspection remains
The publishing-image test module and its publishing assertions shall be removed. Workflow inspection shall remain in `tests/test_workflows.py`, and the disabled publish workflow shall have inspection coverage rather than a publishing test.

#### Scenario: the disabled publish workflow has no publishing test to run
**Given** a tree with disabled workflows and no publishing-image test module
**When** the workflow coverage guard runs
**Then** the publish workflow is covered by workflow inspection and no publishing test is executed
- **Test:** tests/test_workflows.py::test_every_pipeline_is_exercised_on_a_pr_or_names_its_coverage

### Requirement: Disabled workflows are inspected without activating pipelines
When workflows are disabled as `.bak` files, inspection, architecture, and guard checks shall read their unchanged content. The test runner may expose temporary untracked `.yml` links only for the suite and shall remove them on every exit.

#### Scenario: the suite runs against disabled workflow content and cleans up
**Given** a scratch tree containing a disabled `.bak` workflow
**When** the real test runner executes
**Then** a temporary `.yml` link is present during the run, the inspection passes, and the link is removed on exit
- **Test:** tests/test_test_runner.py::test_disabled_workflow_links_are_temporary
- **Test:** tests/test_architecture.py::test_real_repo_description_is_current

### Requirement: Every discovered test module has a direct runner
Every `tests/test_*.py` module with test functions shall have a `main()` runner that calls those functions and exits non-zero on failure.

#### Scenario: the local report module is discovered by CI
**Given** `tests/test_local_report.py` with its report tests
**When** the unit-test wiring guard reads the module
**Then** `main()` exists, names every test function, and exits through `raise SystemExit(main())`
- **Test:** tests/test_workflows.py::test_unit_tests_really_run
