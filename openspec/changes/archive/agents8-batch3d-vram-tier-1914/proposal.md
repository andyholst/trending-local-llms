## Why
The per-VRAM-tier completeness + freshness audit (`tests/test_vram_tier_audit.py`, filed while implementing #1902) owes its AGENTS.md §8 row. A guarded module with no row can be dropped silently by a later edit, and the audit's REPORT-ONLY contract plus the README's unmeasured-RAM flag are unnamed in the rulebook.

## What Changes
Add a NEW §8 row naming `tests/test_vram_tier_audit.py` and the guards it pins (`scripts/validate.py::check_vram_tier_audit`, REPORT ONLY in the `data` stage, and `update_trending.render_readme`'s unmeasured-RAM flag).

## Impact
AGENTS.md §8 (new row) and `tests/test_rulebook_error_block_region_first_1578.py` (`S8_SECTION_LINES` re-seated 244→245); the audit guard module is already landed by #1902.

## Not covered
Other owed rows; the audit check's own implementation.

Issue: #1914
PR: #1920
