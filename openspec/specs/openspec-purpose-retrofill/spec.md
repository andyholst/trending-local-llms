# openspec-purpose-retrofill Specification

## Purpose
The 63 aggregated `openspec/specs/<capability>/spec.md` files archived before the #1492

## Requirements

# openspec-purpose-retrofill

### Requirement: No aggregated spec keeps a TBD Purpose

Every aggregated `openspec/specs/<capability>/spec.md` SHALL carry a real one-line Purpose
derived from its archived proposal's `## Why` (falling back to `## What Changes`), never the
CLI's `TBD - created by archiving change <name>. Update Purpose after archive.` placeholder.
A guard SHALL scan the real specs directory and refuse ANY remaining placeholder, and SHALL
prove the scan is non-vacuous.

#### Scenario: the retrofilled tree carries no TBD Purpose

Given the real `openspec/specs/` directory after the retrofill,
When the guard scans it,
Then zero specs carry the TBD placeholder.

- **Test:** tests/test_no_tbd_purposes.py::test_the_scan_is_green_on_the_retrofilled_tree

#### Scenario: a planted placeholder is refused

Given a scratch root whose one aggregated spec carries the measured TBD placeholder,
When the guard scans it,
Then it flags exactly one problem and extracts the change name.

- **Test:** tests/test_no_tbd_purposes.py::test_the_scan_flags_a_planted_placeholder

#### Scenario: the scan reads the directory, never a constant zero

Given a scratch root with three planted TBD placeholders,
When the guard scans it,
Then it reports three problems, proving the scan reads the real directory.

- **Test:** tests/test_no_tbd_purposes.py::test_the_scan_counts_every_planted_placeholder

#### Scenario: the grammar round-trips against the measured CLI output

Given the placeholder measured on this tree before the retrofill,
When the guard's independent grammar regex extracts the change name,
Then it recovers `agent-leg-skills` byte-for-byte.

- **Test:** tests/test_no_tbd_purposes.py::test_the_placeholder_grammar_round_trips
