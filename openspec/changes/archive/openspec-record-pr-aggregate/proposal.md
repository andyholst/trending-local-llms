# openspec-record-pr-aggregate

Issue: #1928
PR: #1932

## Why

`scripts/openspec_record_pr.py` records the completing PR and archives a change, but before this change it never copied the change's `specs/<capability>/spec.md` into the readable `openspec/specs/` set. A bot-implemented change's capability therefore sits only in `archive/`, and the rulebook's capability descriptions silently diverge from the changes that produced them (measured: 327 unique capabilities missing tree-wide, 467 missing spec entries).

## What Changes

- Wire the aggregation half into the record-pr archive path: after archiving a change, for each `specs/<capability>/spec.md`, CREATE the capability spec in `openspec/specs/` if it is MISSING — additively (rule 3b), carrying a real derived Purpose (the ONE `openspec_purpose.derive_purpose` derivation, issue #1492) and the delta's requirements under `## Requirements`. An EXISTING capability spec is never touched; an undeterminable proposal leaves the capability missing (additive-safe).
- Add `tests/test_openspec_record_pr_aggregate.py` — RED-first guard driving the REAL `record()` against a scratch root: a missing spec is created, an existing one is byte-identical, the Purpose is real (not TBD), the change still archives. Auto-collected by `make test` (rule 6d).
- Update the ARCHITECTURE.md §6 row for `scripts/openspec_record_pr.py` so the description stays true (rule 6h).
- No AGENTS.md diff, no new make target: an openspec-seam behaviour addition following the #1492/#1782 precedent — no rule-3c sign-off owed.

## Impact

- Future bot-archived changes reach the readable `openspec/specs/` set with a real Purpose.
- The guard locks the aggregation and the additive-only property.

## Not covered

- The 327 HISTORICAL missing capability specs (archived before any aggregation) — recorded as a finding in `findings/1928.md`; a tree-wide retrofill is a separate, large change.
- Merging MODIFIED deltas into an existing capability spec (additive-only forbids rewriting it here).
