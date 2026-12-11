# quant-tag Specification

## Purpose
The owner directive of 2026-12-10 asks for models split into quant-level entries

## Requirements

# quant-tag

### Requirement: A measurement row's quant canonicalizes to a family tag, or to nothing

`update_trending.canonical_quant_tag` SHALL derive a canonical quant-family token
from the LEADING known quant token of a measurement row's `quant` prose — the
token the source post actually wrote — and SHALL return `None` when the prose
leads with anything other than a known quant token (a weight, a context window,
a model name). It SHALL be deterministic and SHALL never invent a tag (rule 2).

#### Scenario: A known leading token canonicalizes to its family

- **Given** quant prose whose first token is a known quant (`Q4_K_M`, `IQ2_XXS`,
  `UD-Q3_K_XL`, `~2.4-bit`, `ternary`, `W4A16`, `FP16`, `EXL3`)
- **When** `canonical_quant_tag` runs
- **Then** it returns the canonical family token (the `UD-` prefix grouped with
  its base, bit widths normalized, case upper-cased)
- **Test:** `tests/test_quant_tag.py::test_canonical_quant_tag_exists_and_is_conservative`

#### Scenario: Ambiguous prose yields None, never a guess

- **Given** quant prose that leads with a weight, a context window or a model
  name (`"0.43GB ternary …"`, `"131K context"`, `"Qwen 3.5 35B …"`)
- **When** `canonical_quant_tag` runs
- **Then** it returns `None` — an honest "unextracted", never a misattributed tag
- **Test:** `tests/test_quant_tag.py::test_canonical_quant_tag_exists_and_is_conservative`

### Requirement: Every validate run reports canonical quant-tag coverage, report-only

The validator's `data` stage SHALL carry `check_quant_tag_coverage` — a
report-only check that derives the tag on the fly (never storing it) and reports
how many measurement rows canonicalize to a known quant token. It SHALL never
fail the build: the coverage number is a measurement, and filling the
unextracted prose is a data-collection act (rule 2).

#### Scenario: The check exists, is report-only, and counts a tagged row

- **Given** the repository at any head that has landed issue #1901
- **When** `check_quant_tag_coverage` runs on a fixture store
- **Then** it prints the coverage line and the FAILURES list is untouched
- **Test:** `tests/test_quant_tag.py::test_coverage_check_exists_and_is_report_only`

#### Scenario: The real-store coverage equals an independent iteration

- **Given** `data/models.json` + `data/measurements.json` at the current head
- **When** the check runs
- **Then** its reported `tagged of rows` equals the count computed by iterating
  the store directly with `canonical_quant_tag` (no figure is hardcoded)
- **Test:** `tests/test_quant_tag.py::test_coverage_check_matches_an_independent_count_on_the_real_store`
