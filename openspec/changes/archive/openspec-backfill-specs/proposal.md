# openspec-backfill-specs

Issue: #1933
PR: #1934

## Why

327 capability specs sat only in `openspec/changes/archive/` and never reached the readable `openspec/specs/` set (measured on master `e4e980f`: 467 missing spec entries across 327 unique capabilities). The rulebook's capability descriptions therefore diverge from the changes that produced them. The aggregation was wired only into `openspec-record-pr` (#1928); the `openspec-archive` CLI recipe did not aggregate, so the invariant would drift on that path too.

## What Changes

- Factor the capability-spec aggregation into ONE helper, `scripts/openspec_aggregate_specs.py` (`aggregate_change` / `aggregate_archived` + a `--name` CLI), used by BOTH archive paths — `openspec-record-pr` now delegates to it (rule 6d, ONE implementation) and the `openspec-archive` recipe runs it after the purpose derivation.
- Retrofill the 327 historical capability specs tree-wide via the shared helper, additively (rule 3b: only MISSING specs are created, each with a real derived Purpose from the ONE `openspec_purpose` derivation, issue #1492).
- Add `tests/test_openspec_backfill_specs.py` — RED-first guard: aggregation creates/skips correctly, the real tree has NO missing archived capability, the recipe wires the helper, record-pr delegates, the CLI runs. Auto-collected by `make test` (rule 6d).
- No AGENTS.md diff, no new CI target: a data/aggregation retrofill + guard following the #1492/#1782/#1928 openspec-seam precedent — no rule-3c sign-off owed.

## Impact

- The readable capability set (391 specs) now matches the archived changes; both archive paths keep it current.
- The guard locks the invariant so a re-introduced gap reddens `make test`.

## Not covered

- Re-deriving divergent Purposes from a capability's own requirements instead of the archived proposal's `## Why` — that is issue #1931 (reviewer ruling), not this lane.
