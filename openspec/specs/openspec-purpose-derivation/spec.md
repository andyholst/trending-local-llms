# openspec-purpose-derivation Specification

## Purpose
`openspec archive <name> -y` writes every aggregated `openspec/specs/<capability>/spec.md`

## Requirements

# openspec-purpose-derivation

### Requirement: The archive seam fills the TBD Purpose it leaves behind

`make openspec-archive` SHALL, immediately after the CLI archive, replace the
`TBD - created by archiving change <name>. Update Purpose after archive.` line in every
aggregated `openspec/specs/<capability>/spec.md` carrying THAT change's placeholder with a
one-line purpose derived from the archived proposal's `## Why` section (falling back to
`## What Changes`). A spec whose Purpose is already real SHALL be left byte-identical. A
missing archive dir, or a placeholder whose proposal yields no line, SHALL refuse loudly
(exit 2) rather than report a vacuous clean.

#### Scenario: a planted TBD archive gets its Purpose derived from the proposal's Why

Given a scratch root whose `openspec/changes/archive/<name>/proposal.md` carries a `## Why`
line and whose `openspec/specs/<capability>/spec.md` carries the TBD placeholder for `<name>`,
When `scripts/openspec_purpose.py --name <name> --root <root>` runs,
Then the placeholder line is replaced by that Why line, the `## Purpose` heading and every
other byte stay, and the run announces the filled spec.

- **Test:** tests/test_openspec_purpose.py::test_the_seam_derives_the_purpose_from_the_proposal_why

#### Scenario: an empty Why falls back to What Changes

Given a proposal whose `## Why` section is empty and whose `## What Changes` carries a line,
When the seam runs,
Then the What Changes line becomes the Purpose.

- **Test:** tests/test_openspec_purpose.py::test_falls_back_to_what_changes_when_why_is_empty

#### Scenario: a real Purpose is never rewritten

Given an aggregated spec whose Purpose is already real (no TBD placeholder),
When the seam runs,
Then the spec is left byte-identical and the run announces a no-op OK.

- **Test:** tests/test_openspec_purpose.py::test_a_real_purpose_spec_is_left_byte_identical

#### Scenario: a missing archive dir refuses instead of passing vacuously

Given a root with no archive directory for the named change,
When the seam runs,
Then it exits non-zero and refuses naming the missing change.

- **Test:** tests/test_openspec_purpose.py::test_a_missing_archive_dir_is_refused

#### Scenario: a placeholder with no usable proposal refuses

Given an archive dir whose proposal.md is missing, and an aggregated spec carrying the
placeholder,
When the seam runs,
Then it exits 2 and refuses naming the proposal.

- **Test:** tests/test_openspec_purpose.py::test_a_placeholder_without_a_usable_proposal_is_refused

#### Scenario: the derived Purpose is one line and markdown-free

Given a proposal whose Why line carries bold markers and a bullet,
When the seam runs,
Then the filled Purpose is a single line with bold markers stripped.

- **Test:** tests/test_openspec_purpose.py::test_the_derivation_is_single_line_and_markdown_free

#### Scenario: the placeholder grammar equals the measured CLI output

Given the placeholder the CLI actually wrote on this tree (measured 2026-12-11 on
`openspec/specs/agent-leg-skills/spec.md`),
When `placeholder_line("agent-leg-skills")` is compared to it,
Then they are byte-for-byte equal, so the seam can never match a shape the CLI never writes.

- **Test:** tests/test_openspec_purpose.py::test_the_placeholder_grammar_matches_the_measured_cli_output

#### Scenario: the archive recipe wires the seam after the CLI archive

Given the `openspec-archive` Makefile recipe,
When its body is inspected,
Then it calls `scripts/openspec_purpose.py` and calls it after `openspec archive $(NAME) -y`.

- **Test:** tests/test_openspec_purpose.py::test_the_archive_recipe_wires_the_purpose_seam
