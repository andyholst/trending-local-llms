## ADDED Requirements

### Requirement: Every closed historical pipeline failure carries an append-only ledger row

A diagnosed pipeline run whose issue is CLOSED SHALL have exactly one ledger row in
`data/pipeline_failures.json` naming its error class, a fix PR already merged on master, and a
guard test module that `make test` collects. The row SHALL carry the diagnosis from the run's own
filing; no diagnosis SHALL be invented. Existing rows SHALL be left byte-identical — repair is
append-only (rule 3b, issue #802).

#### Scenario: Four prematurely closed filings are recorded without rewriting the ledger

- **Given** runs 45514736549 (#1682), 45452146950 (#1681), 45352106216 (#1585) and 45352014306 (#1584) were closed with no ledger row, and their issues are reopened
- **When** the ledger repair lands
- **Then** exactly one row per run is appended with a diagnosis, a merged fix PR and a collected guard, and every pre-existing row is unchanged
- **Test:** tests/test_pipeline_failure_guard.py::test_four_prematurely_closed_runs_are_guarded_when_closed

### Requirement: The gate stays green when those four issues are closed again

`make pipeline-failure-guard-check` SHALL exit 0 after a reviewer closes the four issues, because
each row already names a landed fix PR and a real guard test module. The green SHALL be earned by
the rows: with the same CLOSED marker states but the four attributions removed, the gate SHALL
exit 1.

#### Scenario: All four marker issues are CLOSED

- **Given** the four appended rows and marker states placing all four issues in state CLOSED
- **When** the real `verdict` seam judges the committed ledger
- **Then** it exits 0 and reports every row as diagnosed, attributed and guarded
- **Test:** tests/test_pipeline_failure_guard.py::test_four_prematurely_closed_runs_are_guarded_when_closed

#### Scenario: The green is not vacuous

- **Given** the same CLOSED marker states but the four rows stripped of `fix_pr` and `guard`
- **When** the real `verdict` seam judges that ledger
- **Then** it exits 1 with the closed-without-guard refusal for those runs
- **Test:** tests/test_pipeline_failure_guard.py::test_four_prematurely_closed_runs_are_guarded_when_closed
