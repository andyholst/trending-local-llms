# Tasks

- [x] 1. Raise BOTH pins together: `Makefile:120` `HERMES_VERSION ?= 1.0.0` and `Dockerfile:53` `ARG HERMES_VERSION="1.0.0"` (rule 6k, one change, never one pin alone).
- [x] 2. Re-record `tests/fixtures/hermes_releases_latest.json` through the ONE recorder seam (`make hermes-pin-channel-record TO=tests/fixtures/hermes_releases_latest.json`) — never authored bytes.
- [x] 3. Update `openspec/specs/hermes-toolchain/spec.md` (the scenario asserting "both name `0.23.6`") to name `1.0.0`.
- [x] 4. Verify: `make hermes-pin-freshness REPO=andyholst/trending-local-llms` prints `pin=1.0.0 channel=v1.0.0 OK`, exit 0; `FROM_FILE=...` prints OK offline; `tests/test_install_hermes_ci.py` and `tests/test_hermes_pin_freshness.py` green (the 4 `seam: nothing available` failures are identical on the clean tree — pre-existing host-env gaps, not this change). Full `make test` is verified by the PR CI (the docker image build is the CI path, not local).
- [ ] 5. Commit, push, open the PR (Closes #1897).
