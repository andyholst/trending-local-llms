## Why
The OpenSpec reference gate's active-twin diagnosis (`tests/test_openspec_spec_tests.py`, filed while implementing #1477) owes its AGENTS.md §8 row. A guarded module with no row can be dropped silently by a later edit, and the gate's `- **Test:**` cite-resolution plus the active-twin diagnosis are unnamed in the rulebook.

## What Changes
Add a NEW §8 row naming `tests/test_openspec_spec_tests.py` and the guards it pins (`test_an_active_twin_of_an_archived_change_is_diagnosed` and its reference-gate siblings).

## Impact
AGENTS.md §8 (new row) and `tests/test_rulebook_error_block_region_first_1578.py` (`S8_SECTION_LINES` re-seated 245→246); the guard module is already landed by #1477.

## Not covered
Other owed rows; the reference gate's own implementation.

Issue: #1486
PR: #1923
