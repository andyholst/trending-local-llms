# Per-VRAM-tier completeness + freshness audit

Issue: #1902
PR: #1913
**Capability:** `vram-tier-audit` (new — per-tier RAM/weight/freshness visibility)

## Why

The owner directive of 2026-12-10 asks that every VRAM tier answer what a card
needs in RAM and weight — up to date and accordingly correct. Measured at the
fetched base `80269894370e06bbd632a59a34d45fc80664dc7c`: `system_ram_min` is
missing on 63/120 model rows, `weight_gb` on 68/120, one row's `vram_tier` is
`not stated`, and 110/120 rows have a newest capture (`last_seen`) older than the
30-day retention window as of 2026-12-10 (#1234's class: Qwen3.8-Flash-Next rows
aged out of the trending tables while their model rows stayed). Nothing audited
this per tier — the only detection was ad hoc (#1234 was found by hand), so a tier
table can silently contain rows with no RAM floor or months-old captures.

## What Changes

- ADD `check_vram_tier_audit(store, as_of=None)` to `scripts/validate.py` — REPORT
  ONLY (the report-only family next to `check_vram_tier_vocabulary` /
  `check_card_gap_report`): per `vram_tier`, the four gap classes issue #1902
  names (no RAM floor, no weight, capture older than `data_gap_analysis.STALE_DAYS`,
  tier `not stated`), plus a TOTAL line. Registered in the `data` stage — every
  `make validate` re-runs it, including the refresh pipeline's aggregate job
  (rules 6d/6m: the stage is selected by `_validate-data`'s `--only` list, proven
  by `tests/test_validate.py::test_every_check_is_wired_to_a_stage_and_a_makefile_target`).
- ADD the README's explicit unmeasured-RAM flag to `update_trending.render_readme`
  (Done-when 2's flagging path): "**RAM floors are stated where a post measured
  them**: N of M model rows carry no measured `system_ram_min` — unmeasured, never
  invented" + a pointer to the audit. Deterministic count, no date (date-stable).
- REGENERATE `README.md` via the issue-#195 render-only seam (`make _render-readme`).
- ADD `tests/test_vram_tier_audit.py` — pins the check's existence + report-only
  contract, every gap class on a known fixture, the real-store TOTAL against
  independently computed counts (no hardcoded figures), and the README flag. RED
  on the base revision (rc=1, 6 FAIL), GREEN on this change (rc=0, 12 PASS).
- ADD `findings/1902.md` — the owed AGENTS.md §8 row declared with the registered
  owed-row marker (rule 3c); `make file-findings ISSUE=1902` files the tracker
  issue once the fix loop is green (rule 6g).
- UPDATE `ARCHITECTURE.md` §7 — one quick-pointer line naming the new guard (rule 6h).

## Impact

- `make validate` gains one report-only line set — it never fails the build
  (filling a gap is a data-collection act, rule 2 — never invent); the report is
  what keeps the gaps visible instead of silent.
- The README grows one paragraph in the trending section; `test_readme_render.py`
  (57/0) and the validator's readme stage stay green (the flag carries no date, so
  the date-stability gate is untouched).
- The owed §8 row stays OUTSTANDING until a human signs off (rule 3c — the shape
  of the rows blocked on #1591): declared via the marker + a `- [~]` blocked task,
  never a bare `- [ ]`.

## Not covered

- Filling the 63 missing RAM floors / 68 missing weights from real posts — that is
  data collection (rule 2: never invent); the footprint analysis
  (`update_trending.MODEL_FOOTPRINT_SUFFIX` comments) shows those figures were
  never captured, so filling them is a search-leg task, a separate lane. The audit
  + README flag make the gaps visible and honest; the per-gap fill follows.
- Writing the AGENTS.md §8 row itself (rule 3c human sign-off — owed via the marker).
- Any change to the data model itself (quant-level structure is #1901) or any new
  make target / pipeline job / cron (rule 6t: none added; the check rides the
  existing `data` stage).
