# firecrawl-endpoint-outage Specification

## Purpose
`live-smoke` — a required `qa-validate` check — is red on EVERY branch (master and

## Requirements

# firecrawl-endpoint-outage

### Requirement: Firecrawl's own endpoint answering 410 or 5xx is an excused outage

`update_trending.fetch_via_firecrawl` SHALL classify a non-2xx that Firecrawl's OWN
scrape endpoint answers — an `HTTP 410 Gone`, or any `5xx` — as an `UpstreamOutage`
(an EXTERNAL scrape-infrastructure failure), so `gather_x` counts it as an `outage`
and `zero_hit_verdict` excuses it (loud, exit 0) instead of it falling through as a
NEUTRAL `failed` into the blocking QUIET verdict. It SHALL leave 4xx auth/quota codes
(401/402/403) to propagate unchanged (ours, still blocking). This covers the `500`
that `is_upstream_timeout` does not recognise (it knows only 502/503/504/522).

#### Scenario: A 410 from Firecrawl's endpoint is an outage, not a neutral failure

- **Given** the local scrape endpoint answers HTTP 410 Gone for the scrape request
- **When** `fetch_via_firecrawl` runs
- **Then** it raises `UpstreamOutage` naming the 410, not an `HTTPError`
- **Test:** tests/test_firecrawl_fetch.py::test_firecrawl_410_gone_is_an_excused_outage_not_a_neutral_failure

#### Scenario: A 5xx from Firecrawl's endpoint is an outage too

- **Given** the local scrape endpoint answers HTTP 500 for the scrape request
- **When** `fetch_via_firecrawl` runs
- **Then** it raises `UpstreamOutage` naming the 500, not an `HTTPError`
- **Test:** tests/test_firecrawl_fetch.py::test_firecrawl_5xx_is_an_excused_outage_too

#### Scenario: A full run of endpoint failures is a non-blocking outage

- **Given** every query's scrape answers HTTP 410 from Firecrawl's own endpoint
- **When** `gather_x` collects and `zero_hit_verdict` classifies the run
- **Then** every query is counted as an `outage` (none a neutral `failed`) and the
  verdict is `outage` with exit code 0 — it does not block the PR
- **Test:** tests/test_firecrawl_fetch.py::test_a_full_run_of_firecrawl_410s_is_a_non_blocking_outage
