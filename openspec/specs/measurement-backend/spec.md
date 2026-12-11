# measurement-backend Specification

## Purpose
`measurement_backend()` in `scripts/update_trending.py` promises that explicit Apple hardware keeps highest priority, but a bare Apple-silicon chip token ("M4 Pro, 48GB unified memory") was only recognised by the `_METAL_HW` keyword fallback at the END of the classifier. The single-backend engine…

## Requirements

### Requirement: A bare Apple-silicon chip token outranks a single-backend engine

`scripts/update_trending.py::measurement_backend()` SHALL recognise a word-bounded M1–M6 chip token in a measurement's `hardware` as high-priority Apple hardware and SHALL return `Metal` BEFORE consulting the engines registry or the built-in engine-to-backend map. The check SHALL run AFTER the existing NVIDIA (`is_nvidia_gpu()`) and AMD (`is_amd_gpu()`) hardware guards, so `Bosgame M5` AMD-APU rows remain `ROCm` and NVIDIA DGX/GB10 rows remain `CUDA`. Explicit Apple/Mac hardware and explicit CPU-only wording SHALL keep their higher priority. The NVIDIA-before-registry guard of #1864 and the AMD guard of #1866/#1868 SHALL be unchanged.

#### Scenario: The reported qwen3-0.6b M4 Pro row classifies Metal

- **Given** the real shipped store flattened by `flatten_store()` with its own engines registry, including the `qwen3-0.6b` row whose hardware is `"M4 Pro, 48GB unified memory"` and whose engine is `SGLang` (mapped to a single CUDA backend)
- **When** `measurement_backend()` classifies that row
- **Then** it returns `Metal`, not `CUDA`
- **Test:** tests/test_apple_silicon_before_registry_1885.py::test_defect_row_is_metal

#### Scenario: Every bare Apple-chip row keeps its backend

- **Given** the real shipped store and all 24 rows whose hardware carries a word-bounded bare M1–M6 token and no literal `Apple`/`Mac`
- **When** `measurement_backend()` classifies each row
- **Then** the 22 non-AMD rows return `Metal` and the 2 AMD-guarded `"Bosgame M5"` rows return `ROCm`; no bare-chip row falls through to a single-backend engine lookup
- **Test:** tests/test_apple_silicon_before_registry_1885.py::test_every_bare_chip_row_keeps_its_backend

#### Scenario: NVIDIA, AMD, Apple and CPU-only precedence is unchanged

- **Given** the real DGX/GB10 rows plus synthetic rows combining a bare Apple chip with an NVIDIA token, an AMD APU token, a literal `Mac` and explicit CPU-only wording
- **When** `measurement_backend()` classifies them
- **Then** DGX/GB10 rows and the bare-chip-plus-NVIDIA row return `CUDA`, the bare-chip-plus-AMD row returns `ROCm`, the literal-Mac row returns `Metal`, and CPU-only wording returns `CPU`
- **Test:** tests/test_apple_silicon_before_registry_1885.py::test_nvidia_amd_and_apple_precedence_is_unchanged

### Requirement: The generated README reflects the corrected classification

`make render-readme` SHALL regenerate the README from the unchanged store so the 65.9 t/s qwen3-0.6b measurement moves from the CUDA best cell/table into the Metal ones, and two consecutive renders SHALL be byte-identical with no unrelated section changes.

#### Scenario: The qwen3-0.6b figure moves into the Metal tables deterministically

- **Given** the corrected classifier and the unchanged store
- **When** `make render-readme` runs twice on the PR head
- **Then** both renders are byte-identical, the qwen3-0.6b 65.9 t/s figure appears in the Metal column/table and not the CUDA one, and no unrelated README section changes
- **Test:** tests/test_apple_silicon_before_registry_1885.py::test_defect_row_is_metal
