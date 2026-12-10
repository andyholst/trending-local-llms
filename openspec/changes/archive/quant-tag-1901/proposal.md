# Canonical quant-tag derivation + coverage audit

Issue: #1901
PR: #1915
**Capability:** `quant-tag` (new — the quant dimension becomes canonical/queryable)

## Why

The owner directive of 2026-12-10 asks for models split into quant-level entries
with per-engine t/s/RAM/VRAM. Measured at base `8e8371d37bb6e2ef010bdb33803f8f02da41bd73`:
`data/measurements.json` holds 611 measurement rows whose `quant` field is
free-text prose — **583 distinct strings** (`"~2.4-bit (Mirai S)"`,
`"Q4_K_M + Flash Attention + Q8_0 KV cache + MTP …"`, `"MiaAI_lab's one-click
kit, EXL3 4.0 bpw …"`). A quant is therefore invisible to queries: two quants of
one model cannot be joined, filtered or ranked, and a reader asking "what runs a
Q4 quant of model X at what t/s" gets no structured answer. The first honest step
of the refactor is to make the quant dimension canonical WITHOUT inventing a
figure: derive a canonical family tag from the post's own prose (rule 2).

## What Changes

- ADD `scripts/update_trending.py::canonical_quant_tag(quant)` — derives a
  canonical quant-family token (`Q4_K_M`, `IQ2_XXS`, `Q3_K_XL`, `2-bit`, `2.4-bit`,
  `ternary`, `W4A16`, `FP16`, `BF16`, `EXL3`) from the LEADING known token of the
  post's prose. The Unsloth `UD-` prefix is grouped with its base token. Prose
  that leads with a weight, a context window or a model name yields `None` — an
  honest "unextracted", never a misattributed tag (rule 2). Deterministic.
- ADD `scripts/validate.py::check_quant_tag_coverage` — REPORT ONLY, registered in
  the `data` stage (every `make validate` re-runs it, incl. the refresh aggregate;
  rules 6d/6m wiring proven by
  `tests/test_validate.py::test_every_check_is_wired_to_a_stage_and_a_makefile_target`).
  Derives the tag on the fly and reports coverage — measured: **204 of 611
  measurement rows canonicalize (33%)**; the rest are unextracted prose.
- ADD `tests/test_quant_tag.py` — pins the derivation's conservativeness (21
  hand-built cases, every one tracing to the store's own prose), the check's
  report-only contract + coverage count, and the real-store count against an
  independent iteration (no hardcoded figure). RED on base (rc=1, 3 FAIL), GREEN
  here (rc=0, 28 PASS).
- ADD `findings/1901.md` — the owed AGENTS.md §8 row declared with the registered
  owed-row marker (rule 3c); `make file-findings ISSUE=1901` files the tracker once
  green (rule 6g).
- UPDATE `ARCHITECTURE.md` §7 — one quick-pointer line naming the guard (rule 6h).

## Impact

- `make validate` gains one report-only line — it never fails the build (the
  coverage number is a measurement, not a gate; filling the unextracted prose is
  a data-collection act, rule 2).
- `canonical_quant_tag` is the reusable seam the follow-up store population and
  README rendering will call; it changes no stored data and no contract.
- The owed §8 row stays OUTSTANDING until a human signs off (rule 3c).

## Not covered

- **Persisting the tag into the store** (a `quant_tag` key on measurement rows):
  `split_store` rebuilds `measurements.json` on every write (update_trending.py
  line ~4212), so a derived field must ride the write path — a separate, reviewed
  change that also widens `measurements_contract.json` (additive, rule 3b) and
  updates `MODEL_CONTRACT.md` prose (`check_contract_prose`). This change derives
  on the fly and reports coverage; it stores nothing.
- **README per-tier tables rendering quant + RAM floor** (Done-when 3): the tier
  tables are currently empty (a collection gap, issue #337) — rendering from
  structured data lands with the store population, not before it.
- **Canonical extraction of ambiguous prose** (a weight or kit name leading):
  deliberately `None` — extracting it would risk misattribution (rule 2). Those
  rows stay unextracted until a post states the quant cleanly.
- Writing the AGENTS.md §8 row itself (rule 3c human sign-off — owed via the marker).
