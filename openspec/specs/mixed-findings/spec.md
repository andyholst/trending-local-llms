# mixed-findings Specification

## Purpose
A mixed findings file (finding + `- none`) is refused by parse(), never read as EMPTY. The owed §8 row and its guard must be locked in the rulebook.

## Requirements

# mixed-findings
## Requirement
A mixed findings file (finding + `- none`) is refused by parse(), never read as EMPTY.

#### Scenario: the row is locked
- **Given** the guard exists
- **When** the rulebook is read
- **Then** the §8 row names it
- **Test:** tests/test_file_findings.py::test_a_mixed_finding_and_none_file_is_refused
