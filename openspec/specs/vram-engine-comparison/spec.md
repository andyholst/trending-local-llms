# vram-engine-comparison Specification

## Purpose
The `Trending for your card` tables use `tier_trending_rows`, which excludes models without a 7-day trending score and shows at most one engine/configuration per model. The existing store contains 121 models and 624 measurements; the card-fit view has 22 models at 8GB and 35 at 16GB, so valid…

## Requirements

### Requirement: All-model VRAM decode comparison
MUST include every model with card evidence in each `Up to N GB` table. Models MUST be ordered by the best explicit decode t/s that ran on hardware fitting the tier, highest first.

#### Scenario: A card-evidence model with decode evidence
Given a model with card evidence and a decode run on a fitting card,
when the card table is rendered,
then the model appears with its best decode t/s ahead of slower decode rows.
- **Test:** `tests/test_vram_engine_comparison.py::main` — coverage and ordering checks.

### Requirement: Per-model engine leaders
Each model MUST show up to five distinct inference engines, numbered 1 through 5. Each entry shall be the engine's best eligible decode measurement and retain hardware, quant and date. Prefill, prompt-processing, aggregate/concurrent, datacenter and weights-only measurements shall not become engine leaders.

#### Scenario: Several engines and configurations for one model
Given several engines and configurations for one model,
when comparisons are derived, then the fastest eligible decode row for each distinct engine is shown in descending t/s order.
- **Test:** `tests/test_vram_engine_comparison.py::main` — distinct-engine, best-per-engine and decode-exclusion checks.

### Requirement: Labelled non-decode evidence
Models without an explicit decode run at a tier MUST remain visible with a clear label. Non-decode measurements may remain as raw evidence but shall not drive decode ranking.

#### Scenario: A model has only weights-only or non-decode evidence
Given a model has only weights-only or non-decode evidence at a tier,
when the table is rendered, then the model remains visible and is labelled rather than assigned a decode speed.
- **Test:** `tests/test_vram_engine_comparison.py::main` and `tests/test_trending_for_your_card.py::main` — weights-only and non-decode checks.

### Requirement: Generated README and validation
The README card section and `scripts/validate.py` MUST use the same `tier_comparison_rows()` derivation. The architecture inventory shall be regenerated when the README section heading changes.

#### Scenario: A rendered README and a changed section heading
Given a rendered README and a changed section heading,
when validation and architecture checks run, then the derived rows match and the generated inventory is current.
- **Test:** `tests/test_vram_engine_comparison.py::main` and `python3 scripts/architecture_bot.py --check`.
