# vram-tier-audit Specification

## Purpose
The per-VRAM-tier completeness + freshness audit (`tests/test_vram_tier_audit.py`, filed while implementing #1902) owes its AGENTS.md §8 row. A guarded module with no row can be dropped silently by a later edit, and the audit's REPORT-ONLY contract plus the README's unmeasured-RAM flag are unnamed…

## Requirements

# vram-tier-audit

### Requirement: The VRAM-tier audit guard is named in the rulebook

The per-VRAM-tier audit guard carries its §8 row.

#### Scenario: the row is locked

- **Given** the VRAM-tier audit guard exists
- **When** the rulebook is read
- **Then** the §8 row names `tests/test_vram_tier_audit.py` and the audit check `scripts/validate.py::check_vram_tier_audit`
- **Test:** tests/test_vram_tier_audit.py::test_the_audit_check_exists_and_is_report_only
