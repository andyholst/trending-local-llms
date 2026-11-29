# Proposal: rulebook-store-shape

Issue: #1402
PR: #1883

## Why

`AGENTS.md` §4's first bullet still teaches the pre-#689 physical store:
`data/models.json` as "canonical store" carrying a list of per-engine t/s
measurements. The shipped store is a three-file split — a catalog, per-engine
measurement rows keyed by `model_id`, and engagement published once per source
post — that every reader reassembles through `load_store()` / `flatten_store()`.
An agent reading the rulebook sees a store that does not exist and can report a
false store loss. Reviewer PASS: comments 7158849047 (accepted design),
7230313464 and 7230316658 (byte verification).

## What Changes

- Replace ONLY the 8-line span at `AGENTS.md:1346-1353` with the reviewed
  14-line span (before sha256 `8a6fa61c…`, after sha256 `2c7b0d9c…`), so §4's
  first bullet names `data/models.json`, `data/measurements.json`,
  `data/posts.json` and the `load_store()` / `flatten_store()` seam and drops
  the stale "canonical store" / "per-engine t/s measurements" wording.
- Add a names-only, §4-bounded guard in `tests/test_split_store.py` reading the
  REAL rulebook (rule 6m, no fixture); proven RED on the untouched base and
  GREEN on the head. The coexisting footprint pin stays green unchanged.
- No schema, contract, table, data, workflow, cron, README or behavior change.
  `AGENTS.md` is hand-maintained, so no generator literal is touched.

## Impact

Two files: `AGENTS.md` (one contiguous prose span) and
`tests/test_split_store.py` (one guard + one registration). All other §4
sentences, the §8 rows, and the three shipped store files are untouched.
Rule 3c: the protected `AGENTS.md` write is owner-authorized in-thread
(comment 7248757587).

## Not covered

- The two related "README is regenerated from `data/models.json`" generator
  literals in `scripts/update_trending.py` are a different concern and stay
  out of this slice; a separate issue can reconcile them.
- `ARCHITECTURE.md` §2 + `docs/store.md` (#1395/#1482) are already landed.
- No contract versioning: no data shape changes.
