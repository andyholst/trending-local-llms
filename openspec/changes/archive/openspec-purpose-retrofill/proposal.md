# openspec-purpose-retrofill

Issue: #1929
PR: #1930

## Why

The 63 aggregated `openspec/specs/<capability>/spec.md` files archived before the #1492
purpose-derivation seam still carry the CLI's literal placeholder `TBD - created by
archiving change <name>. Update Purpose after archive.` (measured on master `c943396`,
2026-12-11). The readable capability set cannot tell a reader which behaviour each
capability owns, and the "update after archive" instruction has no owner.

## What Changes

- Retrofill every remaining TBD Purpose: for each aggregated spec carrying the placeholder,
  resolve its archived change (date-prefixed dirs via `resolve_archive`) and replace the
  placeholder line with a one-line purpose derived from that proposal's `## Why` (fallback
  `## What Changes`) — the SAME derivation the #1492 seam uses. Measured: all 63 derivable,
  0 fallbacks, 0 refused.
- Add `tests/test_no_tbd_purposes.py` — a RED-first guard that scans the REAL specs
  directory and refuses ANY remaining TBD placeholder, proves non-vacuity by flagging a
  planted placeholder, and pins the grammar against the measured CLI output. Auto-collected
  by `make test` (rule 6d).
- No script, no Makefile target, no AGENTS.md diff: this is a one-off additive data act plus
  its guard, following the newline-seam precedent (issue #1782) — no rule-3c sign-off owed.

## Impact

- The readable capability set gains a stated one-line Purpose per capability; the TBD
  placeholder is gone from every aggregated spec.
- The guard locks the state: any reintroduced placeholder reddens `make test`.

## Not covered

- Re-deriving Purposes from the spec's own `## Requirements` instead of the archived
  proposal's `## Why` — recorded as a finding in `findings/1929.md` (56 of 63 specs name a
  change whose slug differs from the capability slug, so a derived Purpose may describe the
  change's purpose rather than the capability's behaviour); a reviewer rules on that.
- The record-pr archive path's spec aggregation (issue #1928) — separate.
