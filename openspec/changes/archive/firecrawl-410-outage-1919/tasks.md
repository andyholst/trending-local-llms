# Tasks — firecrawl-410-outage-1919

- [x] 1. `scripts/update_trending.py::fetch_via_firecrawl`: wrap `urlopen` in `except urllib.error.HTTPError` — a 410 Gone or 5xx from Firecrawl's OWN endpoint raises `UpstreamOutage` (excused, loud, #291); 4xx propagate unchanged. `UpstreamOutage` + `fetch_via_firecrawl` docstrings updated for the two outage shapes.
- [x] 2. `tests/test_firecrawl_fetch.py`: three new guards through the REAL local-server seam (no mocks, rule 6m) — 410 → `UpstreamOutage`, full 410 run → non-blocking outage, 5xx → `UpstreamOutage`. RED on base `c14618c` (rc=1, 4 FAIL) / GREEN here (full suite 98/0).
- [x] 3. `findings/1919.md` — the mirror/technique restoration recorded as a finding (the excuse unblocks merges; it does not restore data collection). No §8 row owed: `test_firecrawl_fetch.py` is already registered in AGENTS.md §8.
- [x] 4. `ARCHITECTURE.md` §7 quick-pointer + `make architecture-refresh` (the docstring edits stale the §10 inventory block, issue #947).
- [x] 5. `OPENSPEC.md` regenerated; `make openspec-check`, `make lint`, `make architecture-check`, `make findings-check ISSUE=1919` pass.
- [x] 6. Commit, push `ci/firecrawl-410-outage-1919`, open the PR (one `Closes #1919`), `openspec-record-pr ISSUE=1919 PR=<n>` records and archives, then monitor the pipeline to green.
