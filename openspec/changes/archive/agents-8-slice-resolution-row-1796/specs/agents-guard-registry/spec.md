# agents-guard-registry

## ADDED Requirements

### Requirement: The §8 guard row names the slice-resolution rule

`AGENTS.md` §8 MUST carry, in the EXISTING row for `tests/test_file_findings.py`
at line 2381 and nowhere else, the one slice-resolution rule — canonical wins,
one slice stands in, ambiguity is loud (never a guess; set `--path` to the slice
this PR owns) — together with the two real tests that lock it. The row's text
SHALL match the reviewer-approved CORRECTED landing text on #1796 byte-for-byte,
including all three pre-existing prepush test names.

#### Scenario: three measured shapes resolve by the one rule

- **Given** the canonical findings file is absent and zero, one, or two sibling `findings/<issue>-*.md` files exist, or the canonical file itself exists
- **When** resolution runs through the real `file_findings` seam
- **Then** canonical wins, one slice stands in, zero keeps the original missing-file path, and two or more is a LOUD ambiguity naming both — while the single-issue and explicit-`--path` paths stay unchanged
- **Test:** tests/test_file_findings.py::test_slice_resolution_covers_the_three_measured_shapes

#### Scenario: the real shape gate accepts a slice file end to end

- **Given** the real `file_findings.py --check` CLI running from a relocated tree containing only `findings/<issue>-<slice>.md`
- **When** the gate resolves the analysis file
- **Then** it exits 0 and names the slice, while the same branch with no analysis file still fails and names the canonical file
- **Test:** tests/test_file_findings.py::test_the_shape_gate_accepts_a_slice_file_end_to_end

#### Scenario: the owed-row ledger reports the row LANDED

- **Given** the landing tree with the extended §8 row
- **When** `python3 scripts/owed_rows_check.py --repo andyholst/trending-local-llms` runs
- **Then** it reports `#1796 section=8 needle='test_slice_resolution_covers_the_three_measured_shapes' LANDED AGENTS.md:2381`; on the base alone it reports OUTSTANDING
- **Test:** tests/test_file_findings.py::test_slice_resolution_covers_the_three_measured_shapes
