# live-smoke-offline-data-check Specification

## Purpose
`live-smoke` — a required `qa-validate` check — ends with a real network fetch:

## Requirements

# live-smoke-offline-data-check

### Requirement: live-smoke's data step is an offline store-existence check, not a network scrape

The `qa-validate` `live-smoke` job SHALL end its data step with the OFFLINE existence check
`make verify-store-exists` — which asserts `data/models.json`, `data/measurements.json` and
`data/posts.json` exist and are non-empty — and SHALL NOT run the network-bound
`make validate-fetch` (the real Firecrawl->lightbrd `--require-hits` scrape). The merge gate
must not depend on a third-party mirror being up (owner directive, issue #1922), so a mirror
outage cannot redden every open PR at once (the #1919 / #1278 / #1279 class).

#### Scenario: live-smoke runs the offline check and not the network fetch

- **Given** the `qa-validate` workflow's `live-smoke` job
- **When** its steps are read
- **Then** it runs `make verify-store-exists` and does NOT run `make validate-fetch`
- **Test:** tests/test_workflows.py::test_qa_validate
