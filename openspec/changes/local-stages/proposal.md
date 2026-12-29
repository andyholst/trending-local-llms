# local-stages

**Issue:** #1960

## Why

Everything runs on the host now, chained and in parallel — GitHub Actions is disabled. The runner needs ONE ordered, checkable stage registry (`dagger/local-stages.json`) that is the single source of truth for the stages: lint, openspec-check, validate, test, image-cache — each with its make target, its group, the stages it needs and a write class.

## What Changes

- `dagger/local-stages.json` — the registry: versioned, one record per stage (name, target, group, needs, timeout_minutes, write_class).
- `scripts/local_stages.py` — loads the registry and fails loudly (exit 2) on a missing make target, a dangling `needs` edge, a duplicate stage name, a cycle, an unknown write class or a bad timeout. Never edits a file.
- `make local-check` — wires the guard into make; stdlib-only, host-side by design (documented host exception) so it can run before any image exists.
- `tests/test_local_stages.py` — drives the real script and the real registry against the real Makefile: every stage target exists, every stage is validly shaped, `needs` is acyclic, and the guard exits non-zero on a broken registry / dangling needs / cycle.

## Impact

The host runner (issue #1961) inherits an ordered, validated stage set instead of re-deriving it per call. The registry is the trail a reader follows from the issue to the OpenSpec implementation.

## What is not covered

The runner itself (`make local-run`), the report/PR-comment mechanism and the docs/audit — later sub-issues (#1961, #1962, #1963). The `.bak` workflows are never edited; the registry stages only `make` targets.
