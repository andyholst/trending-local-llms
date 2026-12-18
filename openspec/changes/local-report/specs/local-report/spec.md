# local-report capability spec

## ADDED Requirements

### Requirement: The report file is written for every invocation
The runner shall write a typed Markdown report (`local-report.md` by default, `--output` overrides) for every invocation — the dry-run path writes it as a clearly-labelled DRY report (verdict `DRY`, rows marked `PLANNED`), a real run writes the verdict and per-stage rows (stage, target, command, rc, duration, SKIP/RED/OK status). A report file must never be committed (gitignored scratch class).

#### Scenario: dry-run writes a labelled report
**Given** the real registry and `--dry-run --output <file>`
**When** the runner prints the plan
**Then** the report file exists and reads `DRY` + `PLANNED` rows and says no stage was executed
- **Test:** tests/test_local_report.py::test_dry_run_writes_a_report_file

#### Scenario: a real run writes the verdict and per-stage rows
**Given** a fixture registry with a deliberately broken stage and `--output <file>`
**When** the runner fails
**Then** exit 1 and the report file reads `FAIL`, lists the broken stage row and the dependent's `SKIP` row
- **Test:** tests/test_local_report.py::test_fixture_run_writes_a_report_and_returns_1

### Requirement: PR posting is behind the flag and refused with dry-run
The runner shall post the report as a comment on the named PR only when `--pr <n>` is passed (through `gh pr comment`, default token), and refuse loudly when `--pr` is combined with `--dry-run` (a PR comment must never claim stages ran that did not). Without `--pr`, no network call is made.

#### Scenario: --pr combined with --dry-run is refused
**Given** the real registry and `--dry-run --pr 1`
**When** the runner is invoked
**Then** exit 2 and `--dry-run` is named in the error message
- **Test:** tests/test_local_report.py::test_pr_with_dry_run_is_refused

#### Scenario: the default report name is local-report.md
**Given** the runner's `--output` default
**When** `scripts/local_run.py` is read
**Then** the default is `local-report.md` and the path is gitignored
- **Test:** tests/test_local_report.py::test_report_file_default_name_is_local_report_md
- **Test:** tests/test_local_report.py::test_report_file_is_gitignored

### Requirement: The report carries the full stage output as a pure log
The runner shall write the stage's captured stdout+stderr into the report — every stage's raw run output as a fenced `log` block under a "## Stage output (pure log)" section — so another agent can read exactly how the CI steps went (not just name/rc/duration). A skipped stage is reported as skipped with no output; a dry-run report reports no output.

#### Scenario: a real run includes the stage's captured output verbatim
**Given** a fixture registry with a deliberately broken stage and `--output <file>`
**When** the runner fails
**Then** the report file reads "## Stage output (pure log)", contains the captured `make` error verbatim inside a fenced `log` block, and the dry-run path writes no output block
- **Test:** tests/test_local_report.py::test_report_carries_the_pure_log
