# vram-tier-audit

## ADDED Requirements

### Requirement: Every validate run reports the per-VRAM-tier RAM/weight/freshness gaps

The validator's `data` stage SHALL carry `check_vram_tier_audit` — a report-only
check that, per `vram_tier` value, names the rows with no measured RAM floor
(`system_ram_min`), no weight (`weight_gb`), a newest capture (`last_seen`) older
than `data_gap_analysis.STALE_DAYS`, and a `not stated` tier, plus a TOTAL line.
It SHALL never fail the build: filling a gap is a data-collection act (rule 2).

#### Scenario: The audit runs on every validate and never reddens

- **Given** the repository at any head that has landed issue #1902
- **When** `scripts/validate.py --only data` runs the check
- **Then** it prints the per-tier report and the FAILURES list is untouched
- **Test:** `tests/test_vram_tier_audit.py::test_the_audit_check_exists_and_is_report_only`

#### Scenario: Every gap class is counted and named on a known store

- **Given** a fixture store with one row per gap class and an injected `as_of`
- **When** the audit runs
- **Then** the 16GB tier line, the `not stated` tier line, the named no-RAM and
  stale rows, and the TOTAL line all carry the hand-computed counts
- **Test:** `tests/test_vram_tier_audit.py::test_the_audit_names_every_gap_class_on_a_known_store`

#### Scenario: The real-store report matches independently computed counts

- **Given** `data/models.json` at the current head
- **When** the audit runs with an injected `as_of`
- **Then** its TOTAL line equals the counts computed independently from the store
  (no figure is hardcoded in the test)
- **Test:** `tests/test_vram_tier_audit.py::test_the_audit_against_the_real_store_matches_an_independent_count`

### Requirement: The README flags unmeasured RAM floors explicitly

`render_readme` SHALL state how many model rows carry no measured `system_ram_min`
— unmeasured, never invented (rule 2) — and point at the per-tier audit that
enumerates them. The paragraph SHALL carry no date (date-stability gate).

#### Scenario: The flag is rendered with the right count and no date

- **Given** a fixture store whose rows' RAM presence is known
- **When** `render_readme` runs
- **Then** the flag paragraph states the exact count and contains no ISO date
- **Test:** `tests/test_vram_tier_audit.py::test_the_readme_flags_unmeasured_ram_floors`
