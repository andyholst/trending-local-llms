## ADDED Requirements

### Requirement: Literal Apple/Mac hardware is word-bounded

`scripts/update_trending.py::measurement_backend()` SHALL recognise literal Apple hardware with word boundaries (`apple`, `mac`, `macbook`, `macos`) and SHALL NOT treat the ordinary word `machine` as Apple hardware. A measurement whose hardware says `CPU-only machine (no GPU)` SHALL reach the explicit CPU-only rule and return `CPU` BEFORE the AMD/NVIDIA guards, the bare M1–M6 chip fallback and the engine lookups. Genuine Apple/Mac/MacBook rows SHALL still return `Metal`, and the NVIDIA/AMD/chip precedence of #1864/#1866/#1868/#1885 SHALL be unchanged.

#### Scenario: The two reported CPU-only-machine rows classify CPU

- **Given** the real shipped store flattened by `flatten_store()` with its own engines registry, including the two `qwen3.6-35b-a3b` rows whose hardware is `"CPU-only machine (no GPU)"` and whose engines are `llama.cpp` and `Ollama`
- **When** `measurement_backend()` classifies those rows
- **Then** both return `CPU`, not `Metal`
- **Test:** tests/test_mac_word_boundary_1887.py::test_cpu_only_machine_rows_are_cpu

#### Scenario: Every genuine Apple/Mac row stays Metal

- **Given** the real shipped store and the 164 rows whose hardware carries a word-bounded `apple`/`mac`/`macbook`/`macos` token (the genuine subset of the 166 rows the old unbounded `"mac"` check matched)
- **When** `measurement_backend()` classifies each row
- **Then** every one returns `Metal`; none is lost to the CPU-only, AMD, NVIDIA or engine-lookup branches
- **Test:** tests/test_mac_word_boundary_1887.py::test_genuine_apple_rows_stay_metal

#### Scenario: NVIDIA, AMD and bare-chip precedence is unchanged

- **Given** the real DGX/GB10 rows plus synthetic rows combining a bare Apple chip with an NVIDIA token, an AMD APU token, a literal Mac and explicit CPU-only wording
- **When** `measurement_backend()` classifies them
- **Then** DGX/GB10 and bare-chip-plus-NVIDIA return `CUDA`, bare-chip-plus-AMD returns `ROCm`, a bare chip named with `Mac` returns `Metal`, explicit CPU-only wording returns `CPU`, and the word `machine` alone never matches the literal-Apple rule
- **Test:** tests/test_mac_word_boundary_1887.py::test_nvidia_amd_and_chip_precedence_is_unchanged

### Requirement: The generated README reflects the corrected classification

`make render-readme` SHALL regenerate `README.md` from the unchanged store so the two `qwen3.6-35b-a3b` CPU-only-machine figures move out of the Metal best cell/table into the CPU ones. Two consecutive renders SHALL be byte-identical, and no data file SHALL change.

#### Scenario: The CPU-only figures move into the CPU tables deterministically

- **Given** the corrected classifier and the unchanged store
- **When** `make render-readme` runs twice on the PR head
- **Then** both renders are byte-identical, the 3.47 and 1.34 t/s CPU-only-machine figures appear in the CPU column/table and not the Metal one, and no data file is modified
- **Test:** tests/test_mac_word_boundary_1887.py::test_cpu_only_machine_rows_are_cpu
