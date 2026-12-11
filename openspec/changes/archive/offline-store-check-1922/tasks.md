# Tasks — offline-store-check-1922

- [x] 1. `scripts/verify_store_exists.py`: OFFLINE data-store existence check — `data/models.json`, `data/measurements.json`, `data/posts.json` present and non-empty; pure filesystem, no network/credential/mirror. exit 0 pass, exit 1 naming the offending file. `make verify-store-exists` rc=0 on the real store.
- [x] 2. Makefile target `verify-store-exists` — the public seam that runs the check (rule 6m); `validate-fetch` left intact for manual use.
- [x] 3. `.github/workflows/qa-validate.yml`: `live-smoke` data step "Search returns data (real Firecrawl->lightbrd, --require-hits)" / `make validate-fetch` → "Data store present (offline existence check, no network)" / `make verify-store-exists`; header comment rewritten to match.
- [x] 4. `tests/test_workflows.py::test_qa_validate` (rule 6b): the guard now requires live-smoke to run `make verify-store-exists` and NOT `make validate-fetch`. RED on base (rc=1, 1 FAIL) / GREEN here (1571 | 0).
- [x] 5. `findings/1922.md` — the stale AGENTS.md §6b live-smoke description recorded as a finding (rule 3c-protected headlessly). No §8 row owed: `tests/test_workflows.py` is already registered.
- [x] 6. `ARCHITECTURE.md` target-table + §4 `live-smoke` row + §6 script row, and `make architecture-refresh` (the §10 inventory block); `make architecture-check` green.
- [x] 7. Commit, push `ci/live-smoke-offline-store-check-1922`, open the PR (one `Closes #1922`), `openspec-record-pr ISSUE=1922 PR=<n>` records and archives, then monitor the pipeline to green.
