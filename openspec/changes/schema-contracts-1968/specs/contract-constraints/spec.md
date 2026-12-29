# contract-constraints capability spec

## ADDED Requirements

### Requirement: Stored per-engine t/s is a clean numeric measurement
The model contract shall reject t/s values containing prose, thousands separators, multipliers, empty strings or other non-numeric text. It shall accept integers, decimals, ranges and the documented estimate markers.

#### Scenario: malformed stored t/s is refused before ingest
**Given** a store measurement whose tps is `2.55x`, `1,415` or empty
**When** the real model contract validates that store
**Then** schema validation reports the tps pattern failure
- **Test:** tests/test_validate.py::test_model_contract_tps_pattern

#### Scenario: existing clean t/s forms remain valid
**Given** tps values such as `39.3`, `~50`, `67-71`, `35.5-43.7` and `22 (est)`
**When** the real model contract validates them
**Then** the contract accepts them and the pattern agrees with the validator grammar
- **Test:** tests/test_validate.py::test_model_contract_tps_pattern

### Requirement: Supported engine entries are non-empty and unique
Both contracts shall reject an empty supported-engine string and duplicate entries. The model contract shall require a non-empty supported_engines list; the optional search-contract key may be an empty raw list because ingest derives support from measurements.

#### Scenario: duplicate or empty supported engines are refused
**Given** supported_engines values such as `["llama.cpp", "llama.cpp"]` or `[""]`
**When** the real model and search contracts validate the row
**Then** schema validation rejects the row
- **Test:** tests/test_validate.py::test_supported_engine_contract_constraints

#### Scenario: an absent optional search key remains valid
**Given** a raw model with no `supported_engines` key
**When** the real search contract validates it
**Then** the optional key is not required
- **Test:** tests/test_validate.py::test_supported_engine_contract_constraints

#### Scenario: an empty raw supported_engines list remains valid
**Given** a raw model with `supported_engines: []`
**When** the real search contract validates it
**Then** the raw empty list is accepted, while the stored model contract rejects an empty list
- **Test:** tests/test_validate.py::test_supported_engine_contract_constraints

### Requirement: Contract prose stays aligned with the schema
The prose shall state the clean t/s grammar and non-empty/unique supported-engine constraints without changing any model-level required cell.

#### Scenario: the shipped contract and prose pass the real seam
**Given** the updated model contract and `MODEL_CONTRACT.md`
**When** the real contract-prose check reads both files
**Then** no property/required disagreement is reported
- **Test:** tests/test_contract_prose.py::test_the_real_store_and_contract_are_green
