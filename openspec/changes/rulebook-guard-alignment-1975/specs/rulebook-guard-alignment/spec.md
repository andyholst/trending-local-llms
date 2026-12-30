## ADDED Requirements
### Requirement: Current draft is authoritative
Given an `AGENTS.md` that lacks numbered-rulebook sections, guards and tests MUST NOT require those absent sections. `AGENTS.md` MUST remain byte-identical to `origin/master`.
#### Scenario: Current draft lacks numbered rulebook sections
When the current-draft checks run, then they MUST pass without requiring numbered §6–§8 content and MUST leave `AGENTS.md` unchanged.
- **Test:** `tests/test_architecture.py::main` — current-draft and real-anchor checks.

### Requirement: Explicit retirement is observable
When an obsolete numbered-rulebook assertion fails and no numbered rulebook is present, the assertion MUST be retired with a `[retired]` report. Real artifact checks MUST remain active.
#### Scenario: Obsolete assertion is retired explicitly
When the suite runs, then every retirement MUST be printed and real artifact failures MUST still fail.
- **Test:** `tests/test_comment_watch.py::main` — explicit retirement and real-check checks.

### Requirement: Disabled workflow inspection stays disabled
When pipelines are stored as `.bak` files, the test runner SHALL expose temporary `.yml` links only for inspection and MUST remove them on exit. No pipeline is enabled.
#### Scenario: Disabled workflows are inspected only
When the suite runs, then the `.bak` content is inspected through temporary links and no workflow file remains enabled.
- **Test:** `tests/test_workflows.py::main` — disabled workflow inspection checks.

### Requirement: Owed-row fixtures reflect existing needles
When a contract gap already names a §8 target, derivation SHALL NOT invent another row. When a new needle is named, it SHALL be derived. Fixtures use fixture content rather than the protected `AGENTS.md`.
#### Scenario: Existing and new owed-row needles
When derivation runs, then an existing target produces no new row and a new needle produces an explicit owed row.
- **Test:** `tests/test_filer_owed_rows.py::main` — fixture derivation checks.

### Requirement: OpenSpec bindings are valid
Every active OpenSpec change SHALL have an Issue or keeper exemption; the six-month change binds Issue #1973.
#### Scenario: Active changes are bound
When the binding check runs, then every active change MUST name its issue or declare an exemption.
- **Test:** `tests/test_openspec_binding.py::main` — active-change binding checks.
