# live-smoke's data step is an offline store-existence check, not a network scrape

Issue: #1922
PR: #1924
**Capability:** `live-smoke-offline-data-check` (new — live-smoke's data step becomes an offline store-existence check)

## Why

`live-smoke` — a required `qa-validate` check — ends with a real network fetch:
`make validate-fetch` scrapes Firecrawl->lightbrd with `--require-hits`. Bound to a
third-party mirror, that step reddens EVERY open PR at once when the mirror is down —
the #1919 failure class (HTTP 410 on all 35 queries, runs 48574254474 / 48584132418 /
48589456737) and #1278/#1279 before it. Owner directive (2026-12-10, issue #1922):
the merge gate must not depend on whether a third-party mirror is up; the data step
proves only what the repository owns — that its data store exists.

## What Changes

- ADD `scripts/verify_store_exists.py` — an OFFLINE existence check: `data/models.json`,
  `data/measurements.json`, `data/posts.json` exist and are non-empty; pure filesystem,
  no network, no credential, no mirror. exit 0 on pass, exit 1 naming the missing/empty file.
- ADD the Makefile target `verify-store-exists` — the public seam that runs the check (rule 6m).
- MODIFY `.github/workflows/qa-validate.yml` — the `live-smoke` data step "Search returns data
  (real Firecrawl->lightbrd, --require-hits)" / `make validate-fetch` becomes "Data store present
  (offline existence check, no network)" / `make verify-store-exists`; the header comment matches.
- UPDATE `tests/test_workflows.py::test_qa_validate` (rule 6b) — the existing guard that pinned
  the network fetch now requires live-smoke to run `make verify-store-exists` and NOT
  `make validate-fetch`. RED on base (rc=1, the #1922 assertion FAIL) / GREEN here (1571 | 0).
- `validate-fetch` stays a target for manual use — only the live-smoke CI step was swapped.
- UPDATE `ARCHITECTURE.md` — the target-table rows (`validate-fetch` annotated manual-only,
  `verify-store-exists` added), the §4 `live-smoke` job row (now the offline data step), the §6
  script row, and `make architecture-refresh` for the §10 inventory block (rule 6h).
- ADD `findings/1922.md` — the stale AGENTS.md §6b live-smoke description recorded as a finding
  (AGENTS.md is rule 3c-protected in a headless leg, so the correction is filed, not edited).

## Impact

- `live-smoke` no longer reddens every PR on a third-party mirror outage — the data step is
  offline and deterministic. A missing or empty data store still blocks (exit 1).
- The real-search proof (`validate-fetch`, `--require-hits`) stays available for manual/local
  use; it is no longer a merge gate.
- No credential is needed for the live-smoke data step.

## Not covered

- **Restoring the engagement mirror / technique** (the data-collection source): whether
  lightbrd.com is decommissioned or a new engagement source is needed — a data-pipeline act
  needing owner/fleet input. This change only removes the mirror from the merge gate.
- **The AGENTS.md §6b live-smoke description** (still names `validate-fetch` as the data step):
  AGENTS.md is rule 3c-protected in a headless leg — recorded as a finding, not edited here.
- Writing a new AGENTS.md §8 row — not owed: `tests/test_workflows.py` is already registered
  there; this change extends an existing guard, it adds no new one.
