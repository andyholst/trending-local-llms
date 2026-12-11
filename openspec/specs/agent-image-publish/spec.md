# agent-image-publish Specification

## Purpose
Run `45657191852` test-image job `139359390667` pulled the published arm64 test image and then died with `exec /usr/local/bin/python3: exec format error` (exit 255) at `make test-image-smoke`. #1739 registered a QEMU handler in the `build` job only; the `test-image` job's host-side `docker run…

## Requirements

# agent-image-publish

### Requirement: The test-image arm64 smoke declares its own QEMU handler

The `test-image` job of `refresh-bot.yml` SHALL register
`docker/setup-qemu-action@99012661954931238ded8c8b007157a8430204e1` with exactly
`platforms: linux/arm64` BEFORE the step that runs `make test-image-smoke`. The handler registered
in the `build` job SHALL NOT be relied on: each job runs on its own runner. No second platform set
or arch selector SHALL be introduced.

#### Scenario: the published arm64 test image is executed on an amd64 runner

- **Given** the `test-image` job with an arm64 `docker run --platform linux/arm64`
- **When** `test_test_image_arm64_smoke_declares_qemu_handler` inspects that job
- **Then** exactly one pinned QEMU step precedes the smoke, its platform is `linux/arm64`, and the guard fails on the previously tokenless-handler job
- **Test:** tests/test_workflows.py::test_test_image_arm64_smoke_declares_qemu_handler
