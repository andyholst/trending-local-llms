# Firecrawl's own endpoint failure is an excused outage, not a neutral failure

Issue: #1919
PR: #1921
**Capability:** `firecrawl-endpoint-outage` (new — Firecrawl's own endpoint failure becomes an excused outage)

## Why

`live-smoke` — a required `qa-validate` check — is red on EVERY branch (master and
all open PRs) because the scrape path answers HTTP 410 Gone for all 35 queries
(measured 2026-12-10, runs 48574254474 / 48584132418 / 48589456737; last green
48570519971 at 14:39Z). The 410 comes from Firecrawl's OWN scrape endpoint, not
from the target: `fetch_via_firecrawl` only inspects Firecrawl's HTTP **200**
envelopes, so a non-2xx raises `urllib.error.HTTPError` at `urlopen` uncaught,
propagates to `gather_x`'s generic handler and is counted as a NEUTRAL `failed`
(`failed=35 outage=0 refused=0 timeouts=0`). `zero_hit_verdict` then falls through
every excusing prong to the misleading **QUIET** verdict (exit 1) — an external
infrastructure failure reding every open PR at once, the exact #291 anti-pattern.
lightbrd.com itself answers 403 to a direct probe (it is up, bot-blocking urllib),
so the failure is in the Firecrawl scrape path.

## What Changes

- MODIFY `scripts/update_trending.py::fetch_via_firecrawl` — wrap the `urlopen` in
  `except urllib.error.HTTPError`: a **410 Gone or 5xx** from Firecrawl's OWN
  endpoint is an EXTERNAL scrape-infrastructure failure, raised as `UpstreamOutage`
  (excused, loud — issue #291) instead of falling through as a neutral `failed`.
  4xx auth/quota codes (401/402/403) stay OURS and propagate unchanged. This also
  closes the `500` gap: `is_upstream_timeout` only recognises 502/503/504/522, so a
  500 was previously an unexcused neutral failure.
- UPDATE the `UpstreamOutage` class + `fetch_via_firecrawl` docstrings — the outage
  now covers two shapes (the target's error page, and Firecrawl's own endpoint
  answering 410/5xx).
- ADD `tests/test_firecrawl_fetch.py` — three guards driven through the REAL local
  server seam (`FIRECRAWL_SCRAPE_URL`, no mocks, rule 6m): a 410 → `UpstreamOutage`,
  a full 410 run → non-blocking outage verdict, a 5xx → `UpstreamOutage`. RED on
  base (rc=1, 4 FAIL), GREEN here (full suite 98/0).
- ADD `findings/1919.md` — the mirror/technique restoration recorded as a finding
  (this change excuses the failure; it does not restore data collection).
- UPDATE `ARCHITECTURE.md` §7 — one quick-pointer line naming the guard (rule 6h).

## Impact

- `live-smoke` stops reding every PR on an external Firecrawl endpoint failure — the
  outage is excused (loud, exit 0) per #291, so PRs can merge again.
- A real regression (our key/quota, a quiet search on a reachable mirror) still
  blocks: 4xx and answered-but-empty runs are unaffected.
- The engagement mirror/technique restoration (a new source or a fixed endpoint) is
  NOT covered here — it is recorded as a finding and needs owner/fleet input.

## Not covered

- **Restoring the mirror / updating the technique** (the issue's "What is needed"):
  whether lightbrd.com is decommissioned or the Firecrawl endpoint moved, and a new
  engagement source if so — a data-pipeline act needing owner/fleet input and
  Firecrawl access, tracked as a finding. This change only stops the external failure
  from blocking every PR.
- **Classifying a 4xx from Firecrawl's endpoint as a refusal** (a bad key is currently
  a neutral `failed`, which still blocks via the quiet verdict) — left unchanged; the
  urgent need is the external-failure excuse.
- Writing the AGENTS.md §8 row — not owed: `tests/test_firecrawl_fetch.py` is already
  registered there; this change extends an existing guard, it adds no new one.
