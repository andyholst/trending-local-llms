# engine-alias-resolution capability spec

## ADDED Requirements

### Requirement: Known technique spellings resolve to registered runtimes
The engine registry shall resolve the raw `StairCut` spelling to the registered `TandemLLM` runtime. This prevents a stale REPEAT warning when GitHub metadata is unavailable or unreachable.

#### Scenario: shipped raw snapshots contain StairCut
**Given** shipped raw snapshots naming `StairCut` and a registry containing `TandemLLM`
**When** the engine registry check runs
**Then** `StairCut` is canonicalized to `TandemLLM`, the check exits 0, and no REPEAT line is emitted
- **Test:** tests/test_engine_registry.py::test_shipped_raw_has_no_stale_warn
