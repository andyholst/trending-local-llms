# refresh-safe-data-guards Specification

## Purpose
`tests/test_dgx_spark_hardware_clarification_1868.py` pins whole-file sha256 digests of `data/models.json`, `data/posts.json` and the normalised `data/measurements.json` store (`EXPECTED_MODELS_DIGEST` / `EXPECTED_POSTS_DIGEST` / `EXPECTED_OTHERS_DIGEST`). Those files are rewritten by EVERY…

## Requirements

### Requirement: No test byte-pins a refreshable data store

No module under `tests/` SHALL pin a whole-file digest of `data/models.json`, `data/posts.json` or `data/measurements.json`, whether as an `EXPECTED_*DIGEST` 64-hex constant or as a `sha256()` call over bytes read from `ROOT/"data"`. The scanner SHALL refuse both shapes and SHALL scan every shipped `tests/test_*.py` module.

#### Scenario: The measured defect shape is refused

- **Given** a module holding the exact shape measured on run 48499573600 — an `EXPECTED_MODELS_DIGEST` 64-hex constant plus `hashlib.sha256((ROOT / "data" / "models.json").read_bytes())`
- **When** `scan_source` runs on it
- **Then** it returns problems naming the digest constant and the data-store hash
- **Test:** tests/test_no_byte_pins_on_refreshable_data.py::test_the_shipped_defect_shape_is_refused

#### Scenario: Structural hashing stays green

- **Given** a module hashing an in-memory normalised clone (`hashlib.sha256(blob)`) with no `ROOT/"data"` reference
- **When** `scan_source` runs on it
- **Then** it returns no problems
- **Test:** tests/test_no_byte_pins_on_refreshable_data.py::test_structural_hashing_is_green

#### Scenario: The shipped tree carries no byte pin

- **Given** every `tests/test_*.py` module in the tree, including the #1868 module after its pins were removed
- **When** the live scan runs
- **Then** no module reports a problem, and the #1868 module is confirmed present in the scan (non-vacuous coverage)
- **Test:** tests/test_no_byte_pins_on_refreshable_data.py::test_no_shipped_test_pins_a_refreshable_store

### Requirement: The #1868 clarification stays provable without byte pins

The DGX-Spark guard SHALL keep asserting the clarification structurally — both rows preserve the ORIGINAL hardware text verbatim as a leading substring, name the NVIDIA DGX Spark (GB10), cite the sibling post, touch exactly two rows, keep their identity fields (engine/tps/date/source_post), parse with their store shape, and still classify CUDA — on EVERY refresh head, with no whole-file digest compared.

#### Scenario: The clarification survives a refresh

- **Given** the shipped store on any refresh head carrying the #1868 clarification
- **When** the guard module runs against the real store
- **Then** every structural check passes and no digest constant is compared
- **Test:** tests/test_dgx_spark_hardware_clarification_1868.py::test_clarification_is_additive_and_names_dgx_spark

#### Scenario: The footprint is exactly two rows

- **Given** the shipped measurements store
- **When** `normalised_row_count` runs
- **Then** it returns 2 — the clarification's exact footprint, no more
- **Test:** tests/test_dgx_spark_hardware_clarification_1868.py::test_normalisation_touches_exactly_two_rows
