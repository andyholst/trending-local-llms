# Raise the pinned Hermes agent version to the upstream channel (v1.0.0)

**Issue:** #1897 (this issue), complementing #1889 (the already-filed 0.23.4→0.23.6 pin-lag issue, now superseded by the 0.23.6→1.0.0 drift)
PR: #1898
**Capability:** `hermes-toolchain` (the install pin contract: `HERMES_VERSION`/`ARG HERMES_VERSION`/`tests/fixtures/hermes_releases_latest.json`, rule 6k / issue #218)

## Why

`make hermes-pin-freshness REPO=andyholst/trending-local-llms` measured, on 2026-12-09T10:25:34+00:00:

```
pin=0.23.6 channel=v1.0.0 DRIFT — the upstream release channel is strictly newer than the pinned agent version
```

The Makefile/Dockerfile pin (`0.23.6`) now lags the upstream stable channel (`v1.0.0`). A pinned build is reproducible but silently ages (rule 6k): every image keeps baking `0.23.6` while the channel moved to `v1.0.0`, and the drift surfaces at the next image build — indeed, PR #1896's `validate` and `live-smoke` both fail at `image-ensure` with `the installed agent is NOT the pinned version: pinned 0.23.6, installed 1.0.0`. Filed by `make hermes-pin-freshness` (issue #1897) and re-verified locally before this change.

## What Changes

- Raise BOTH pins together (rule 6k, never one pin alone): `Makefile:120` `HERMES_VERSION ?= 1.0.0` and `Dockerfile:53` `ARG HERMES_VERSION="1.0.0"`.
- Re-record the release-channel fixture via the ONE recorder seam (`make hermes-pin-channel-record`, issue #1163) so the recorded payload agrees with the raised pin (never hand-authored bytes).
- Update `openspec/specs/hermes-toolchain/spec.md`, whose scenario asserts "both name `0.23.6`", to name `1.0.0`.
- Verify with `make hermes-pin-freshness REPO=andyholst/trending-local-llms` → `pin=1.0.0 channel=v1.0.0 OK`, exit 0; plus `make test` green.

## Not covered

- Issue #1889 (the 0.23.4→0.23.6 pin-lag) — superseded: its done-when is subsumed by this raise (both pins name the current channel, not 0.23.6). No new artifact owed here; #1889 stays open for the reviewer to close after this lands.
- The live `image-ensure` build in PR #1896 — this PR bumps the pin only; #1896's CI red is the SAME drift (validate/live-smoke fail at `image-ensure`) and will be unblocked once this lands and #1896 rebases.

## Acceptance

- [ ] `make hermes-pin-freshness REPO=andyholst/trending-local-llms` prints `pin=1.0.0 channel=v1.0.0 OK` and exits 0.
- [ ] `make hermes-pin-freshness REPO=andyholst/trending-local-llms FROM_FILE=tests/fixtures/hermes_releases_latest.json` prints OK offline.
- [ ] `make test` green.
