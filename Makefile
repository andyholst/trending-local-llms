# trending-local-llms — Makefile
#
# SINGLE source of truth for every CI/local stage. Every public `make X`
# target runs the command INSIDE the Docker container (Python deps + Hermes CLI
# baked in), so the pipeline is agnostic to host system changes — the runner's
# Python/pip/Hermes are never relied on.
#
#   make docker-build       build the image once
#   make refresh            full pipeline in container  (setup,search,merge,validate,test)
#   make validate           validate in container
#   make test               unit tests in container
#   make fix                correct a red CI in container
#
# Internal recipes are prefixed `_` (host commands); public names are docker
# wrappers. The repo is bind-mounted at /workspace, so all data (raw snapshots,
# models.json, README, snapshots) writes back to the host.
#
# Requires (passed into the container): NOUS_API_KEY, FIRECRAWL_API_KEY.
#
# Local CI on the host (chained + parallel): the Actions pipelines are disabled
# for this fork (issue #1939). `make local-check` validates the registry
# `dagger/local-stages.json`; `make local-run` executes the graph — lint,
# openspec-check and image-cache in phase 0, validate and test in phase 1 —
# concurrently per phase under per-stage timeouts, with `FLAGS=` forwarding
# `--dry-run` / `--only <stage>` / `--no-fast-fail` / `--output` / `--pr`.
# Every invocation writes `local-report.md` (gitignored scratch); `--pr <n>`
# posts it as a PR comment — only with the flag, never from a test. These two
# targets run on the HOST by design (HOST-EXCEPTION) — the rest of the repo
# runs in the container.

SHELL := /bin/bash

# ---- nerve supervision plugin credential (issue #120) ------------------------
# The nerve plugin is baked into the image as CODE (Dockerfile, pinned to the
# Hermes plugin catalog commit) and is the ONLY consumer of this credential. The
# NAME below is the one the plugin actually resolves — measured at the pinned
# revision, hermes_nerve/client.py::PROVIDER_API_KEY_ENV:
#   openrouter -> OPENROUTER_API_KEY   (the plugin's own default jev_provider)
#   typesafe   -> TYPESAFE_API_KEY     <- PRODUCTION runs this provider
#   opencode   -> OPENCODE_API_KEY
# The provider is NOT the plugin's default: it is the one this setup runs, read
# from the host Hermes that mirrors this pipeline
# (`plugins.entries.nerve.settings.jev_provider = typesafe`, `typesafe_model =
# jev-latest`, `TYPESAFE_API_KEY` in the profile env). Wiring the default
# (`openrouter`) forwards a name production never sets, so the plugin fails on
# `TYPESAFE_API_KEY is not configured` — the silent failure AGENTS.md rule 3e
# forbids. There is NO `JEV_KEY` upstream (plugin source and the Hermes plugin
# catalog entry that pins it both say so), so that name would register a variable
# nothing reads. The key itself is never written anywhere: it reaches the
# container only as `-e $(NERVE_KEY_ENV)` at run time.
NERVE_PROVIDER := typesafe
NERVE_KEY_ENV  := TYPESAFE_API_KEY
NERVE_MODEL    := jev-latest

IMAGE := trending-local-llms:latest
# ---- credentials the AGENT's shell must see (issue #359) ----------------------
# Hermes STRIPS provider credentials from its terminal tool on purpose
# (tools/environments/local_env_policy.py: FIRECRAWL_API_KEY, HF_TOKEN, NOUS_API_KEY
# ... are blocklisted, and env_passthrough can never re-allow one). So a key passed
# as `-e FIRECRAWL_API_KEY` reaches the container and Hermes, and the agent's `curl`
# still sends an EMPTY Bearer — measured: every refresh search leg got HTTP 401 while
# the step listing showed `FIRECRAWL_API_KEY: ***`. The one sanctioned way through is
# `_HERMES_FORCE_<NAME>`, which Hermes unwraps to `<NAME>` in the terminal child.
# ONE list: every credential a container receives. On the HOST, make exports
# `_HERMES_FORCE_<NAME>` from `<NAME>` (by reference — the value is never on a command
# line or in a recipe), only when `<NAME>` is set, and the run wrappers forward it by
# NAME. Inside a container (`/.dockerenv`) nothing is re-exported, so
# `make agent-shell-keys-check` proves what `docker run` forwarded, not what an inner
# make re-created. `IN_CONTAINER` is overridable for the tests only.
AGENT_SHELL_KEYS := NOUS_API_KEY FIRECRAWL_API_KEY HF_TOKEN GH_TOKEN $(NERVE_KEY_ENV)
AGENT_FORCE_PREFIX := _HERMES_FORCE_
IN_CONTAINER ?= $(if $(wildcard /.dockerenv),1,)
ifeq ($(IN_CONTAINER),)
$(foreach k,$(AGENT_SHELL_KEYS),$(if $(value $(k)),$(eval export $(AGENT_FORCE_PREFIX)$(k) = $$($(k)))))
endif
AGENT_SHELL_FORWARD := $(foreach k,$(AGENT_SHELL_KEYS),-e $(AGENT_FORCE_PREFIX)$(k))

# The container's OWN stdio is a pipe (`docker run` without a TTY), so a Python child
# block-buffers its output and writes nothing until it exits — which made a running fix round
# invisible even to a host that streamed it (issue #591, measured: run 39183131652, one line and
# then over an hour of silence). `PYTHONUNBUFFERED=1` is set EXPLICITLY (`-e NAME=value`, never a
# forwarded host value) so every Python process in the container — Hermes, and every
# `make`-invoked script — flushes each line into the stream the redactor is already reading.
DOCKER_RUN := docker run --rm -v "$$PWD":/workspace -w /workspace \
	-e PYTHONUNBUFFERED=1 \
	-e NOUS_API_KEY -e FIRECRAWL_API_KEY -e HF_TOKEN -e GH_TOKEN -e $(NERVE_KEY_ENV) $(AGENT_SHELL_FORWARD) $(IMAGE)

# The TEST image layers the CURRENT requirements-test.txt on top of the base
# image at build time, so unit/QA tests (which need markdown-it-py + tabulate
# to validate the README tables) never depend on the base image's Sunday-only
# rebuild. `make test` / `make validate` run inside THIS image in CI.
TEST_IMAGE := trending-local-llms-test:latest
# What Dockerfile.test layers on. Defaults to the PUBLISHED base (CI pulls it);
# pass `BASE_IMAGE=$(IMAGE)` to layer on the base just built here — the path CI
# takes when the published base was not built from this Dockerfile (issue #135).
BASE_IMAGE ?= ghcr.io/andyholst/trending-local-llms:latest
TEST_REQUIREMENTS := requirements-test.txt
# A git WORKTREE's gitdir lives OUTSIDE $PWD, so a container mounting only the
# worktree cannot answer `git ls-files` (measured: `fatal: not a git repository:
# .../worktrees/<name>` — it made the trailing-newline lint test red in a worktree
# and green in a clone). Mount the common git dir at its host path so the
# in-container suite sees exactly the tracked-file set the host does. Empty (no
# extra mount) when the directory is not a git checkout at all.
GIT_COMMON_DIR := $(shell cd "$$(git rev-parse --git-common-dir 2>/dev/null)" 2>/dev/null && pwd)
# `docker run --rm` removes the container only after the container exits. A killed
# client (a tool timeout) leaves it running (issue #720). The wrapper names the
# run and removes it when that client dies.
TEST_RUN := bash scripts/docker_test_run.sh --rm -v "$$PWD":/workspace $(if $(GIT_COMMON_DIR),-v "$(GIT_COMMON_DIR):$(GIT_COMMON_DIR)",) -w /workspace \
	-e PYTHONUNBUFFERED=1 \
	-e NOUS_API_KEY -e FIRECRAWL_API_KEY -e HF_TOKEN -e GH_TOKEN -e $(NERVE_KEY_ENV) $(AGENT_SHELL_FORWARD) $(TEST_IMAGE)


HERMES_MODEL := deepseek/deepseek-v4-flash-0731
NOUS_BASE   := https://inference-api.nousresearch.com/v1
# The ONE name of the model alias every hermes call passes with `-m` (issue #207):
# `_setup` writes `model.aliases.$(HERMES_ALIAS).*` and `_hermes-alias-check` reads
# the same name back, so the two can never drift.
HERMES_ALIAS := nous-deepseek
# The Hermes install pin, used by the ONE installer seam
# (`scripts/install_hermes_ci.sh`) that both `make _setup` and the image build go
# through. Override on the command line to point at a mirror or a pinned release:
#   make setup HERMES_INSTALL_URL=https://…/install.sh
# `tests/test_install_hermes_ci.py` asserts these defaults match the Dockerfile's
# ARG defaults, so the image and the host path install from the same place.
HERMES_INSTALL_URL ?= https://hermes-agent.nousresearch.com/install.sh
HERMES_PACKAGE     ?= hermes-agent
# The pinned Hermes agent VERSION (issue #218): the seam asserts `hermes
# --version` equals it and bakes the verified version into the image. Raise it
# TOGETHER with the Dockerfile's ARG HERMES_VERSION default; an upgrade is then
# an explicit, reviewable change instead of whatever the channel serves.
HERMES_VERSION     ?= 1.0.0
# The upstream release CHANNEL the pin-freshness check queries (issue #1094, rule
# 6d): `scripts/hermes_pin_freshness.py` READS this line — the channel repo has
# no other spelling in scripts/, so an upstream move is a one-line edit HERE,
# inside the install-pin block the Dockerfile ARGs and
# `tests/test_install_hermes_ci.py` already pair.
HERMES_CHANNEL_REPO ?= NousResearch/hermes-agent
# Raise the per-reply output cap. The deepseek model was truncating its reply
# mid-search (hit the default max_tokens), dropping the incomplete action and
# failing `make refresh`. At 8000 the heavier Metal search still
# truncated mid-payload; 16000 gives headroom (the model card supports up to
# 384K output). Input context is also raised to the model's 1M-token ceiling
# (model card: 1M input / 384K output) so a long AGENTS.md + skill + mirrors
# page is never squeezed. One variable each so CI + local runs agree.
# The current pin, deepseek/deepseek-v4-flash-0731, publishes
# max_completion_tokens 65536 (/v1/models, 2026-10-29). HERMES_MAX_TOKENS sits
# on that cap. A larger value is accepted SILENTLY and clamped, which is how
# 384000 once hid the real cap.
# `make model-caps` checks this live against the catalog (no declared cap -> no
# false alarm; if a cap is declared it must be >= HERMES_MAX_TOKENS).

HERMES_MAX_TOKENS    := 65536
HERMES_CONTEXT_WINDOW := 1048576
# Reasoning per hermes call. Measured on the deepseek flash family: the SKU
# thinks by default and takes a generic `reasoning` switch (V4.1 Flash also
# exposes `reasoning_effort`). Effort 'low' STILL produces reasoning tokens, and
# a long multi-query search burned the whole 65,536-token budget on them
# ('No visible answer was produced ... reasoning consumed the entire budget').
# 'none' sends reasoning.enabled=false -> 0 reasoning tokens (measured). The
# searches are mechanical (scrape -> extract -> write JSON), so thinking OFF;
# the repair agent diagnoses a failure report, so it keeps a little (low).
HERMES_REASONING     := none
HERMES_FIX_REASONING := low
# Bound ONE Hermes fix round (issue #383). Without a bound the round that never
# returns is killed by the JOB's `timeout-minutes: 120` — measured on run
# 39124432576, where 1 h 58 m of the 2 h budget went on round 1 of 3 and the loop's
# own failure path never ran. The value is passed to `_fix` (which bounds the
# `hermes` call itself, so the container is reaped cleanly) and read by
# `scripts/fix_loop.sh` as the host-level backstop, so both are the SAME number.
HERMES_FIX_TIMEOUT   := 1800

# The NON-INTERACTIVE flag set every `hermes -z` recipe MUST pass (issue #351).
# `--yolo` alone is NOT enough: it covers "dangerous command approval prompts"
# only (hermes --help), while `--accept-hooks` is a SEPARATE flag for "unseen
# shell hooks". Measured on run 39079759124 (2026-10-17): the implementer's
# headless run stopped on an input prompt and DETACHED — "Input required;
# detached without cancelling. Resume this session interactively." — after
# 10m21s, returning rc=2 that the pipeline could only report as "no
# implementation". One variable, so a recipe can never carry half the set.
HERMES_NONINTERACTIVE := --yolo --accept-hooks

# ---- every public target that runs the agent SCRUBS its stream (issue #351/355) ----
# An agent's output IS the job's console log, and GitHub masks only the values it
# REGISTERS — a transformed one (URL-encoded, base64, a slice) sails past. The
# redaction lives HERE, in the public targets, because they are the ONE seam every
# caller shares: a workflow step (`make search-<backend>`), a bot script (`make fix`
# from `scripts/fix_loop.sh`) and a human all get it by calling `make`, and a new
# leg cannot forget it. `hermes-run.log` is gitignored; the REDACTED copy is what a
# workflow uploads as its artifact.
HERMES_LOG      := hermes-run.log
HERMES_LOG_SCRUBBED := hermes-run.scrubbed.log
# There is deliberately NO `HERMES_LOG_TAIL` knob (issue #630): the seam is LIVE `--stream`,
# which prints every redacted line as it arrives, so a "how many lines get printed" knob would
# change nothing — the only bound is `scripts/scrub_log.py`'s own `--tail` default in `--in`
# (post-mortem) mode. `make check-makefile-knobs` refuses a declared-but-unread knob, so a
# dead one cannot come back silently.
# `$(call scrubbed_run,<command>)`: run it, STREAMING through the redactor, and keep the
# command's own exit status (a red run must stay red). `scripts/scrub_log.py` reads the secret
# values BY NAME from this environment — the runner passes them with `env:`, the docker call
# forwards the NAMES — so a value the agent printed, in any spelling, never reaches the console.
#
# The redaction is LIVE, not a post-mortem (issue #591). It used to capture the whole stream into
# `$(HERMES_LOG)` and print only its tail once the command had ENDED, so a fix round printed one
# line and then nothing for over an hour (measured: fix-bot run 39183131652, the whole step empty
# in `gh run view --log` while it ran) and "is fix-bot working?" was answerable only from a
# post-mortem. Now each line is MASKED and then printed, flushed as it arrives, so the job log
# answers that question while the round runs — and the raw capture and the redacted copy are both
# still written for the artifact. `bash -o pipefail` is what keeps the command's status: a
# pipeline in `/bin/sh` would report the redactor's own 0 and turn a red leg green.
#
# The capture APPENDS per invocation (issue #631): `scripts/fix_loop.sh` runs up to FIX_ROUNDS
# `make fix` rounds against the SAME $(HERMES_LOG), and every round opened the captures with
# mode "w" — so the last round truncated the transcripts of all the earlier ones, including the
# detached-round message the artifact exists to keep (issue #566). `--append` opens both files
# in append mode behind a timestamped delimiter, so the one artifact file holds EVERY round.
#
# The command is passed to `bash -c` as a POSITIONAL argument (`$1`), never spliced into the
# script text (issue #632). The old seam interpolated `$(1)` inside a single-quoted script, so a
# caller whose command contained a single quote — which AGENTS.md §4 TELLS prompts to use ("prose
# inside a prompt uses single quotes") — closed the `-c` string early: bash parsed the rest of the
# prose as a command and the leg died with a syntax error far from its cause. `$(subst ','\'',…)`
# shell-escapes every quote in the value, `'$1'` hands it to bash untouched, and `eval "$$1"` runs
# it with the same parsing (and the same exit status under pipefail) the splice had.
#
# Slice 5 of #712 (#1496): the redactor is an interpreter too, so it runs through the ONE
# `$(PYTHON_RUN)` python-env seam instead of the host's `python3` — the same image every other
# migrated utility recipe uses, so a host with Docker but not the pinned Python still scrubs. The
# harness is injected at the REDACTOR end of the pipeline (`cmd | $(PYTHON_RUN) python3 …`), never
# around the command being scrubbed: those agent legs are already `$(DOCKER_RUN)`/`$(TEST_RUN)`
# containers and wrapping them again would be docker-in-docker. The capture contract is unchanged
# (raw + redacted files, `--append` per round, streamed masked lines, the command's own status).
define scrubbed_run
	@bash -o pipefail -c 'eval "$$1" 2>&1 | $(PYTHON_RUN) python3 scripts/scrub_log.py --stream --append --raw "$$2" --out "$$3"; st=$${PIPESTATUS[0]} rt=$${PIPESTATUS[1]}; if [ "$$st" = 0 ] && [ "$$rt" != 0 ]; then st="$$rt"; fi; if [ "$$st" = 141 ]; then printf "%s\n" "[scrub-log] FAIL: the agent stream closed with SIGPIPE (exit 141) and NO redacted line was captured — classified as quiet/agent-failed, not a source outage (issue #1747)" >&2; fi; exit "$$st"' _ '$(subst ','\'',$(1))' '$(subst ','\'',$(HERMES_LOG))' '$(subst ','\'',$(HERMES_LOG_SCRUBBED))'
endef


## ---------------------------------------------------------------------------
## Build the image (do this once; CI does it in its own cached step)
## ---------------------------------------------------------------------------

.PHONY: docker-build
docker-build:
	docker build -t $(IMAGE) .

# The test image is FROM the base, so build the base first when it is missing.
.PHONY: docker-test-build
docker-test-build:
	docker build -f Dockerfile.test --build-arg BASE_IMAGE=$(BASE_IMAGE) -t $(TEST_IMAGE) .

# ---- runner images: pulled when published for THIS revision, else built -------
# The single code path every workflow and developer uses (issue #141). The
# publisher (refresh-bot) pushes the tags this decides on:
#   ghcr.io/<owner>/trending-local-llms:dockerfile-<sha12>       (base)
#   ghcr.io/<owner>/trending-local-llms-test:test-<sha12>        (test image)
IMAGE_REPO ?= ghcr.io/andyholst/trending-local-llms

.PHONY: image-tags image-ensure image-ensure-base image-ensure-test announce-image-fallback
image-tags:
	python3 scripts/ensure_image.py tags

# Both images (base + test): what a job that runs the suite needs.
image-ensure:
	python3 scripts/ensure_image.py ensure

# The base alone: what a job that only runs the image needs.
image-ensure-base:
	python3 scripts/ensure_image.py ensure-base

image-ensure-test:
	python3 scripts/ensure_image.py ensure-test

# (issue #1120) announce on the PR which runner images the corrupt-tag fallback
# (#1118) built WITHOUT a pull. ONE marker-deduplicated comment through
# `scripts/announce_image_fallback.py`; qa-validate's `validate` job calls it
# when its image-ensure / openspec-check steps captured a fallback. Inputs are
# PR=<n> IMAGES="<image>=<tag> …" RUN_URL=<run page> (env or make variables).
announce-image-fallback: ## Announce on the PR which runner images were built without a pull (issue #1120)
	PR="$(PR)" IMAGES="$(IMAGES)" RUN_URL="$(RUN_URL)" python3 scripts/announce_image_fallback.py --post

# ---- the agent image: publishing is a deliberate, guarded act (issue #206) ----
# The base image IS the agent image — it bakes the Hermes CLI and the pinned nerve
# plugin, and every bot job runs inside it — so publishing it is privileged, not a
# side effect of a data refresh. `.github/workflows/publish-agent-image.yml` runs
# these three, in this order: the owner/collaborator guard, the push probe, the
# publish. Publishing is what makes the hash tag exist, so every later `image-ensure`
# PULLS the toolchain instead of rebuilding it (measured on #220: a PR that did not
# touch the Dockerfile still paid a nine-minute build).
agent-image-ref: ## Print the GHCR refs of the agent image for this revision's Dockerfile
	python3 scripts/ensure_image.py ref

agent-image-push-check: ## CI: prove the ambient credential can PUSH the agent image, before the build
	python3 scripts/ensure_image.py push-check

publish-agent-image: ## Build + push the agent image when its hash tag is absent (FORCE=1 rebuilds the same inputs)
	python3 scripts/ensure_image.py publish $(if $(FORCE),--force=$(FORCE),)

.PHONY: agent-image-smoke agent-image-published-check
agent-image-smoke: ## Prove the agent image is published or built locally AND every provisioned fleet profile has its prompts (issue #1214)
	python3 scripts/agent_image_smoke.py

agent-image-published-check: ## Strict owner check: the agent image must be PUBLISHED, not merely built (issue #1214)
	python3 scripts/agent_image_smoke.py --require-published

# ---- the rebuild decision, as data (issue #208) ------------------------------
# `refresh-bot`'s `build` and `openspec-image` jobs read this instead of computing
# the rule inline. The day comes from HERE (`date +%u`, one call site in the repo),
# the published-tag probes go through the same `docker` seam the tests fake, and
# `scripts/ensure_image.py decide` owns the rule — so every branch is tested
# instead of being observable only by running the pipeline (#135, #141).
# `FORCE` is parsed strictly in the script: FORCE=0/false means OFF.
rebuild-decision: ## Print built/test_built/publish_openspec + tags + reasons (FORCE=<bool>, DOW=<1-7>)
	@python3 scripts/ensure_image.py decide --force "$(if $(FORCE),$(FORCE),false)" --dow "$(if $(DOW),$(DOW),$$(date +%u))"

# ---- OpenSpec (spec-driven change tracking; Dockerized CLI) ------------------
# Every change is a TRACKED change: openspec/changes/<name>/ holds proposal.md,
# specs/<capability>/spec.md and tasks.md, created BEFORE the code is written and
# validated before the PR. `OPENSPEC.md` at the root is the generated index of
# every change (active + archived) — the one file that references them all.
#
# The CLI runs in its own image (openspec/Dockerfile), pulled by content hash or
# built here: ONE code path, identical locally and in CI, no host npm install
# (AGENTS.md: no fallback implementations).
OPENSPEC_VERSION := 1.10.0
OPENSPEC_IMAGE := trending-local-llms-openspec:latest
# Runs as the invoking user, so the change dirs the CLI creates are owned by the
# repo's owner and not by root (measured: `openspec new change` as root left a
# root-owned change directory the working tree could not write to).
OS_OPTS := --rm --user $$(id -u):$$(id -g) -e HOME=/tmp -v "$$PWD":/repo:rw -w /repo $(OPENSPEC_IMAGE)

# ---- the python-env seam (issue #712, Slice 1) -----------------------------
# Every `python3 scripts/…` `_command` runs inside the python-env image via this
# ONE seam, so a host with Docker but not the pinned Python/deps still runs the
# targets (OS-agnostic make). `$$PWD` is bind-mounted at /workspace (mounted src,
# so scripts/ + the Makefile are reachable and hero writes land back on host).
# The recipe stays a PURE command (`python3 scripts/X.py ...`) — the container
# harness lives here, not per-recipe.
PYTHON_IMAGE := trending-local-llms-python-env:latest
# Runs as the invoking user (like OS_OPTS) so a write lands owned by the repo's
# owner; PYTHONUNBUFFERED mirrors DOCKER_RUN so Python output streams live
# (issue #591). No HOME=/tmp: these scripts don't need a writable $HOME.
# PYTHON_RUN is the docker harness ONLY (mount, workdir, user, env) — the
# recipe keeps the pure command (`python3 scripts/X.py ...`), so a reader sees
# exactly what runs and the container seam stays in one place (issue #712).
# Inside a container there is no docker to run, so the SAME assignment forks to
# an EMPTY harness and the recipe uses the container's own interpreter (issue
# #1411). The fork lives here, never in a second definition.
# Slice 4b (#1495) adds the SAME GIT_COMMON_DIR mount TEST_RUN uses so a routed
# recipe can read the repo's real git dir (a worktree's gitdir lives outside
# $PWD), plus conditional forwarding of the fix-loop self-archive baseline path
# and its SELF_ARCHIVE_* env so `self-archive-snapshot`/`-guard` behave on a real
# repository exactly as they do on the host. Both stay pure `python3 scripts/…`.
# Slice 5 (#1496) adds `-e FIRECRAWL_API_KEY`, the one credential the search pre-flight
# (`_search-preflight`) proves through this seam, so the check reads the value the AGENT will
# get rather than a name the container drops — the same fixed name list DOCKER_RUN forwards.
# Slice 6 (#1808): `-i` attaches stdin. PYTHON_RUN is the REDACTOR end of the `scrubbed_run`
# pipe (`cmd | $(PYTHON_RUN) python3 scripts/scrub_log.py --stream …`). A `docker run` WITHOUT
# `-i` closes the container's stdin, so scrub_log.py --stream read EOF immediately (measured:
# refresh run 46000947806, `[scrub-log] stream: 0 line(s)`), exited, and the still-writing agent
# died with SIGPIPE (141) before any redacted line was captured. `-i` forwards the live pipe;
# the #1747 classification and pipefail status stay untouched, so a genuinely dead agent still
# fails. `-i` is harmless for the many `python3 scripts/…` callers that never read stdin.
PYTHON_RUN := $(if $(IN_CONTAINER),,docker run --rm -i --user $$(id -u):$$(id -g) -v "$$PWD":/workspace $(if $(GIT_COMMON_DIR),-v "$(GIT_COMMON_DIR):$(GIT_COMMON_DIR)",) $(if $(SELF_ARCHIVE_BASELINE),-v "$(dir $(SELF_ARCHIVE_BASELINE)):$(dir $(SELF_ARCHIVE_BASELINE))",) -w /workspace \
	-e PYTHONUNBUFFERED=1 -e FIRECRAWL_API_KEY $(if $(SELF_ARCHIVE_BASELINE),-e SELF_ARCHIVE_BASELINE,) -e SELF_ARCHIVE_REF -e SELF_ARCHIVE_RESTORE $(PYTHON_IMAGE))

# ---- host-only exceptions to the python-env seam (issue #712, Slice 2) ------
# Not every host `python3 scripts/…` target routes through PYTHON_RUN; these stay
# on the runner, deliberately (each is doc'd at its own target too):
#  - gh-bound verifiers (openspec-archive-check, data-gap-issue/baseline,
#    code-review-file, file-findings, verify-closure, pr-closure, pr-health):
#    they read GitHub state / file issues, so they need the runner's `gh`+token;
#    the python-env image deliberately carries no gh.
#  - lint / lint-fix and check-commit-authorship: they run BEFORE `image-ensure`
#    in qa-validate by design ("cheapest gate first, needs no image"; the latter
#    is Git-only) — routing them through the container would force a python-env
#    build at the top of the guard job on every fresh runner. Kept host-side.
#  - pr-closure.yml's message gates (pr-message-check, issue-message-check,
#    commit-message-check): that workflow runs them on a webhook BEFORE any
#    image-ensure, so routing them would force a python-env build at the top of
#    the closure gate on every event. Kept host-side (issue #712 Slice 3, #1399).
#  - refresh-pr-body: its default path composes the refresh WINDOW through
#    `gh api` (refresh_run_block.py — no gh in the image, and PYTHON_RUN forwards
#    no run env), and its WINDOW_FILE is a host path the container cannot see.
#    Kept host-side (issue #712 Slice 3, #1399).
#  - pipeline-failure-ledger-pr-body: its RUN_URL is read from the ENV
#    (`os.environ.get("RUN_URL")`), which `PYTHON_RUN` does not forward into the
#    container, and its LEDGER is a host path. Kept host-side (#1399).
#  - findings-check-for-pr (issue #1454): it reads the webhook payload at
#    `$GITHUB_EVENT_PATH`, a RUNNER path the python-env container does not mount —
#    measured on PR #1480 run 45288434759 (`FileNotFoundError: …/event.json`).
#    Kept host-side, exactly like `make pr-closure`.
#  - pr-title / pr-body / architecture-pr-body: pure stdlib and container-clean
#    on a Docker host, but the in-container suite cannot exercise a docker-routed
#    recipe (no `docker` in the test image) — deferred to #1411, not routed here.
#  - already-$(TEST_RUN)/$(DOCKER_RUN)-wrapped seams (validate, update_trending,
#    data-gaps report) must NOT be rewrapped (no docker-in-docker).
#
# Slice 5 of #712 (#1496) makes the list MECHANICAL: `make check-no-bare-host-python`
# (scripts/check_no_bare_host_python.py, part of `make lint`) fails when any public target
# outside this list reaches a bare host `python3`/`pip`/`uv` — or a bare pip-tools console script
# (`pip-compile`, `pip-sync`, `pip-tools`; #1593, which the shorter `pip` spelling could not see)
# — through a recipe line, a `$(call …)` macro body, a `$(shell …)` parse-time exec, or one make
# hop into a private `_x` recipe in BOTH spellings (`$(MAKE) … _x` and the plain `make _x`; #1596).
# The authoritative copy is EXCEPTIONS in that script; the mirror below carries
# the SAME names, and tests/test_os_agnostic_make.py fails when the two drift. Categories: image
# build/selection (the docker seam itself), gh/GitHub-state bound, host git identity/worktree, the
# cheapest pre-image-ensure guards, and host orchestration/local probes.
# HOST-EXCEPTIONS-BEGIN
#   `agent-aux-local-sync` `agent-hermes-smoke` `agent-image-published-check`
#   `agent-image-push-check` `agent-image-ref` `agent-image-smoke` `agent-model-chain-check`
#   `agent-model-chain-report` `agent-profile-model-render` `agent-profile-provision`
#   `announce-image-fallback` `auto-merge-head-check` `auto-merge-rebase` `base-advance`
#   `base-check` `base-rebase` `bot-health` `branch-adopt` `check-branch-protection`
#   `check-commit-authorship` `check-conflict-markers` `check-counter-parity`
#   `check-gh-json-fields` `check-makefile-knobs` `check-no-bare-host-python`
#   `check-pytest-imports` `check-workflow-guards` `check-working-files` `code-review-file`
#   `code-review-scan` `comment-monitor` `comment-watch` `commit-authorship-report`
#   `commit-message-check` `data-gap-baseline` `data-gap-issue` `dispatch-check`
#   `file-findings` `findings-check-for-pr` `fleet-host-reconcile` `fleet-host-sync-check`
#   `free-model-refresh` `free-model-refresh-pr-body` `freshness-alarm` `ghost-run-alarm`
#   `git-identity` `hermes-pin-channel-record` `hermes-pin-freshness` `image-ensure`
#   `image-ensure-base` `image-ensure-test` `image-manifest-check` `image-tags`
#   `issue-message-check` `issue-outcome` `issue-pick` `issue-queue` `issue-skip-note`
#   `issue-state` `issue-thread` `issue-verdict` `keeper-pr` `lint` `lint-fix` `local-check` `local-run`
#   `local-endpoint-probe` `local-endpoint-probe-check` `master-alarm` `model-type-report`
#   `openspec-archive-check` `openspec-image` `openspec-manifest-check` `owed-rows-check`
#   `pipeline-failure-attribute` `pipeline-failure-guard-check` `pipeline-failure-issue`
#   `pr-closure` `pr-draft-check` `pr-health` `pr-message-check` `publish-agent-image` `python-env-image`
#   `qa-report` `queued-alarm` `rebuild-decision` `refresh-require-tip` `refresh-run-block`
#   `refresh-sync` `reset-working-files` `review-issue-body-hash` `review-issue-check-markers`
#   `review-issue-finish` `review-issue-guard` `review-issue-mark` `review-issue-pick`
#   `secret-scan` `secret-scan-history` `secret-scan-self-test` `security-scan-self-test`
#   `stale-claim-sweep` `sweep-alarm` `verify-closure` `watch-monitor` `worktree-new` `worktree-resume`
# HOST-EXCEPTIONS-END

.PHONY: openspec-image python-env-image openspec-new openspec-validate openspec-status openspec-archive openspec-shell openspec-tasks-check openspec-spec-tests-check openspec-duplicate-check openspec-index openspec-index-check openspec-index-drift openspec-index-repair openspec-index-repair-pr-body openspec-invalid-change-check openspec-invalid-change-repair openspec-invalid-change-repair-pr-body openspec-archive-check openspec-record-pr openspec-backlog-check openspec-binding-check openspec-check file-findings findings-check action-pin-check openspec-manifest-check image-manifest-check test-image-smoke
openspec-image: ## Ensure the OpenSpec CLI image (pull the published hash tag, else build it)
	python3 scripts/ensure_image.py ensure-openspec

python-env-image: ## Ensure the python-env image for the PYTHON_RUN seam (build from Dockerfile.python-env when absent; no registry probe; SKIPPED in-container — no docker to build/pull with)
ifeq ($(IN_CONTAINER),)
	@python3 scripts/ensure_image.py ensure-python >&2
else
	@:
endif

openspec-new: openspec-image ## openspec new change <NAME>
	@test -n "$(NAME)" || { echo "Usage: make openspec-new NAME=<kebab-name>"; exit 1; }
	docker run $(OS_OPTS) openspec new change $(NAME)

openspec-validate: openspec-image ## openspec validate <NAME> (fail-closed gate)
	@test -n "$(NAME)" || { echo "Usage: make openspec-validate NAME=<change>"; exit 1; }
	docker run $(OS_OPTS) openspec validate $(NAME)

openspec-status: openspec-image ## openspec status (every change and its progress)
	docker run $(OS_OPTS) openspec status

openspec-archive: openspec-image python-env-image ## Move a completed change to openspec/changes/archive/<NAME>
	@test -n "$(NAME)" || { echo "Usage: make openspec-archive NAME=<change>"; exit 1; }
	docker run $(OS_OPTS) openspec archive $(NAME) -y
	$(PYTHON_RUN) python3 scripts/openspec_archive_newline.py --name "$(NAME)"
	$(PYTHON_RUN) python3 scripts/openspec_purpose.py --name "$(NAME)"
	$(PYTHON_RUN) python3 scripts/openspec_aggregate_specs.py --name "$(NAME)"

openspec-shell: openspec-image ## Interactive shell into the repo with the openspec CLI
	docker run --rm -it -v "$$PWD":/repo:rw -w /repo $(OPENSPEC_IMAGE) /bin/sh

openspec-tasks-check: python-env-image ## Fail when an ACTIVE change still has an unticked `- [ ]` task; `- [~] … — blocked: <who/why>` is reported as review-required (NAME=<change> for one)
	$(PYTHON_RUN) python3 scripts/check_openspec_tasks.py $(NAME)

openspec-spec-tests-check: python-env-image ## Fail when an ACTIVE change's spec cites a `- **Test:** <path>::<test>` that does not resolve: `<path>` must exist and, for a Python module, the `<test>` must be defined top-level in it (NAME=<change> for one) (issue #621)
	$(PYTHON_RUN) python3 scripts/check_openspec_test_lines.py $(NAME)

openspec-duplicate-check: python-env-image ## Fail when two ACTIVE changes declare an ADDED/MODIFIED capability Requirement with the SAME heading of the SAME kind (issue #622; NAME=<change> for one)
	$(PYTHON_RUN) python3 scripts/openspec_duplicate_check.py $(NAME)

openspec-backlog-check: python-env-image ## Fail when the ACTIVE OpenSpec backlog hits MAX 50 — auto-merge to master is blocked until the tail is archived (issue #938)
	$(PYTHON_RUN) python3 scripts/openspec_backlog_check.py

openspec-manifest-check: ## Refuse a published OpenSpec image tag unless its manifest answers linux/arm64 AND linux/amd64 (issue #919) — host docker, like rebuild-decision; pass TAG=<exact published tag>
	@python3 scripts/openspec_manifest_check.py --tag "$(TAG)"

image-manifest-check: LABEL ?= image-manifest-check
image-manifest-check: ## Refuse a published base/test image tag unless its manifest answers linux/arm64 AND linux/amd64 (issue #958) — the same both-paths gate as openspec-manifest-check, over the ONE verdict in scripts/image_manifest_check.py; pass TAG=<exact published tag> LABEL=<base|test>
	@python3 scripts/image_manifest_check.py --tag "$(TAG)" --label "$(LABEL)"
test-image-smoke: ## Run the published test image under linux/arm64 QEMU and prove its test-layer libraries import (issue #958) — the run-proof half of the publish gate; pass TAG=<exact published tag>
	@if [ -z "$(TAG)" ]; then echo "[test-image-smoke] FAIL: pass TAG=<exact published tag>"; exit 2; fi
	docker run --rm --platform linux/arm64 "$(TAG)" python3 -c "import markdown_it, tabulate; print('test-image arm64 ok')"
openspec-binding-check: python-env-image ## Fail when an ACTIVE change binds no Issue and declares no keeper exemption — caught before the PR, not at the record step (issue #952)
	$(PYTHON_RUN) python3 scripts/openspec_binding_check.py

# watch-monitor is owned by the canonical target below (issue #1266/#1282, #1360):
# PR #1243's early duplicate was dropped in the rebase onto that target.
comment-monitor: ## Emit the sorted IDs of comments newer than the cursor (deterministic cron change-detector, issue #1243)
	@python3 scripts/comment_monitor.py $(ARGS)

comment-watch: ## Report new trending-local-llms issue/PR comments via `gh` (issue #1243); --mark-read advances the local cursor after the agent has looked and replied
	@python3 scripts/comment_watch.py $(ARGS)
model-type-report: ## Derive a read-only model-type trending rollup from models.json + measurements.json (issue #1246); never edits either store
	@python3 scripts/model_type_rollup.py $(ARGS)

.PHONY: trend-aggregates
trend-aggregates: ## Write only the additive six-month type_trends/engine_trends/engagement_trends fields into data/models.json (issues #1973 and #1976)
	@python3 scripts/update_trending.py --write-aggregates

openspec-index: python-env-image ## Regenerate the root OPENSPEC.md index from openspec/changes/**
	$(PYTHON_RUN) python3 scripts/openspec_index.py --write

openspec-index-check: python-env-image ## Fail when OPENSPEC.md is stale, or a change on disk has no row
	$(PYTHON_RUN) python3 scripts/openspec_index.py --check

# Issue #1822: ONE pure verdict seam for the #1239 merge-tree step. The workflow
# captures the unmerged paths before its abort and passes git's own SHAs here;
# only a generated-OPENSPEC.md conflict with a real master advance is retryable.
# The index check itself is NEVER routed through this seam — it still runs
# unchanged on the merged tree for both verdicts. Host `_` recipe + docker
# wrapper through the python-env seam (rule 6d/6m); the leading `@` keeps the
# verdict the ONLY stdout line so `verdict=$(make …)` in the step is parseable.
.PHONY: _merge-tree-index-classify merge-tree-index-classify
_merge-tree-index-classify:
	@$(PYTHON_RUN) python3 scripts/merge_tree_index.py --conflicts "$(CONFLICTS)" --base-before "$(BASE_BEFORE)" --master-after "$(MASTER_AFTER)"

merge-tree-index-classify: python-env-image ## Classify a merge-tree conflict as GENERATED_ADVANCE (generated index + master moved) or REAL_CONFLICT (issue #1822)
	@$(MAKE) --no-print-directory _merge-tree-index-classify

# Issue #1634: `--check` only WARNs inside MAX_OPENSPEC_INDEX_DRIFT and exits 0,
# so a drifted index keeps `validate` GREEN and the event-driven `index-repair`
# keeper (gated on a RED validate) never wakes. This target reports the SAME
# `index_drift()` count as one line, `drift=<n>`, and exits 0 for ANY drift — it
# is a REPORT, never a gate, so nothing newly reds. qa-validate's validate job
# reads it and wakes `index-repair` on a green push whose index drifted.
openspec-index-drift: python-env-image ## Print the ONE root-index drift measure as `drift=<n>` (exit 0 for any drift; a report beside `--check`, issue #1634)
	@$(PYTHON_RUN) python3 scripts/openspec_index.py --drift

# The event-driven keeper for a red master index gate (issue #304, rule 6q). A
# merged PR archives its change, so `master`'s tree no longer matches the
# committed OPENSPEC.md and the push-to-master `validate` goes red — with no PR
# repair path. qa-validate's `index-repair` job runs exactly this target against
# the post-merge tree that just went red; the DRIFT= verdict (rule 6d) decides
# whether the workflow may land a keeper PR, and the workflow re-decides nothing.
openspec-index-repair: python-env-image ## Classify a stale OPENSPEC.md against THIS tree and regenerate it when the drift is index-only (DRIFT=none|index-only; issue #304)
	$(PYTHON_RUN) python3 scripts/openspec_index_repair.py --classify-and-write

openspec-index-repair-pr-body: python-env-image ## Print the index-repair keeper PR body — no closing keyword, it records drift (MASTER_SHA=… RUN_URL=… required; issue #304; RUN_GREEN=1/INDEX_DRIFT=<n> state the run's real conclusion, #1651)
	@$(PYTHON_RUN) python3 scripts/openspec_index_repair.py --print-pr-body --master-sha "$(MASTER_SHA)" --run-url "$(RUN_URL)" $(if $(filter 1,$(RUN_GREEN)),--run-green,) $(if $(INDEX_DRIFT),--index-drift "$(INDEX_DRIFT)",)

# The sibling keeper for the OTHER way the OpenSpec gate goes red (issue #962,
# measured on run 43610043055): an ACTIVE change that reached `master` as a bare
# proposal — no `specs/<capability>/spec.md`, no `tasks.md` — reds
# `openspec validate --changes` while `OPENSPEC.md` is perfectly current, so
# `make openspec-index-repair` answers `DRIFT=none` and owns nothing, and every
# open PR's `validate` waits behind it. `make openspec-tasks-check` cannot see the
# shape either: it walks only the changes that HAVE a tasks.md. This is the
# deterministic Python half (no CLI image needed) plus the honest repairer: the
# incomplete change is ARCHIVED with its keeper exemption, never completed by a
# keeper (rule 2 — a keeper writes no spec and no task list).
openspec-invalid-change-check: python-env-image ## Fail when an ACTIVE change is structurally incomplete (no proposal.md, no specs/<capability>/spec.md, or no tasks.md checklist) — the shape `openspec validate --changes` refuses and `openspec-index-repair` cannot own (issue #962)
	$(PYTHON_RUN) python3 scripts/openspec_invalid_change_repair.py --check

openspec-invalid-change-repair: python-env-image ## Archive every structurally incomplete ACTIVE change (keeper exemption stamped on its proposal, index regenerated; nothing is invented) (REPAIR=none|archived; issue #962)
	$(PYTHON_RUN) python3 scripts/openspec_invalid_change_repair.py --classify-and-archive $(if $(RUN_ID),--run-id "$(RUN_ID)",)

openspec-invalid-change-repair-pr-body: python-env-image ## Print the invalid-change keeper PR body — no closing keyword, it records the archive (MASTER_SHA=… RUN_URL=… required; issue #962)
	@$(PYTHON_RUN) python3 scripts/openspec_invalid_change_repair.py --print-pr-body --master-sha "$(MASTER_SHA)" --run-url "$(RUN_URL)" $(if $(RUN_ID),--run-id "$(RUN_ID)",)

# The lifecycle's END (rule 6f, issue #183): a change whose PR merged must be
# archived in that PR, so an ACTIVE change naming a merged PR is a defect. Needs
# `gh` (PR state is a GitHub fact); run on the host, where the token lives —
# inside the agent container `gh` is absent, so it is NOT part of `openspec-check`
# (which the fix loop runs in the container) but its own step in qa-validate.
openspec-archive-check: ## Fail when an ACTIVE change names a MERGED PR, references a CLOSED issue with no recorded PR, would be stranded by the PR being validated (PR=<n>), or an issue that PR closes is named by NO change (rules 6f/#518/#779/#1109; host-side: needs gh)
	python3 scripts/openspec_archive_check.py $(if $(PR),--pr $(PR),)

# Recording half of the change lifecycle (issue #518): once the PR that will
# complete a change EXISTS, ITS PR number is written into the change's proposal
# and the index is regenerated — so no change can be merged-and-forgotten with a
# vacuous "none names a PR" again. Host-side (writes only the tree), called by
# issue-bot after `gh pr create`. REFUSES (exit 2) when no active change names
# the given issue, so a recording that matched nothing is loud, never silent.
openspec-record-pr: python-env-image ## Write `PR: #<PR>` into every ACTIVE change whose `Issue:` is `#<ISSUE>`, then regenerate the index
	@test -n "$(ISSUE)" && test -n "$(PR)" || { echo "Usage: make openspec-record-pr ISSUE=<n> PR=<m>"; exit 1; }
	@$(PYTHON_RUN) python3 scripts/openspec_record_pr.py --issue "$(ISSUE)" --pr "$(PR)"

openspec-check: openspec-image openspec-tasks-check openspec-duplicate-check openspec-index-check openspec-spec-tests-check openspec-backlog-check openspec-binding-check openspec-invalid-change-check ## CI gate: every active change validates, no task unticked or blocked, no two changes propose the same rule, every `- **Test:**` reference resolves, the ACTIVE backlog is under the 50 cap (issue #938), every ACTIVE change binds the Issue its PR closes or declares `Binding-exempt:` (issue #952), every ACTIVE change is structurally complete — proposal + spec + tasks (issue #962), the index current
	docker run $(OS_OPTS) openspec validate --changes
	@echo "[openspec-check] OK: active changes validate, no task is unticked, no two ACTIVE changes propose the same Requirement, every \`- **Test:**\` reference resolves, every ACTIVE change carries proposal.md + specs/<capability>/spec.md + tasks.md, OPENSPEC.md is current (a task marked 'blocked: <who/why>' is reported above as review-required)"

file-findings: ## File ONE issue per finding in the per-issue analysis file findings/<issue>.md (host-side: needs gh + the repo; ISSUE=<n>)
	python3 scripts/file_findings.py --file $(if $(PR),--pr $(PR)) $(if $(ISSUE),--issue $(ISSUE))

findings-check: python-env-image ## Fail when the analysis file (findings/<issue>.md, from ISSUE=<n>) is missing or a finding lacks evidence / why / done-when (issue #1493)
	$(PYTHON_RUN) python3 scripts/file_findings.py --check $(if $(ISSUE),--issue "$(ISSUE)",)

# (issue #1454) The SAME gate, made SHAPE-AWARE so a direct worktree PR cannot be green
# while rule 6g's mandatory analysis is absent — without reddening every keeper, refresh,
# docs or architecture PR that carries no analysis file (the §6q repo-wide-red hazard).
# Since #1493 the file it requires is PER ISSUE (`findings/<issue>.md`, resolved from the
# branch), so two sibling PRs never collide on it.
# The predicate is `scripts/pr_closure.implementation_shaped`, the ONE parser (rule 6d):
# only a branch/body that CLAIMS an implementation owes the file. HOST-SIDE, like
# `make pr-closure`: it reads the webhook payload by PATH (`--event "$GITHUB_EVENT_PATH"`),
# a RUNNER path the python-env container does not mount — measured on PR #1480 run
# 45288434759 (`FileNotFoundError: …/event.json`). Nothing is interpolated into the recipe
# (rule 3f/#351). `FINDINGS_BRANCH` defaults to the checkout's own branch for the fix loop,
# which has no PR yet; a push or dispatch event carries no `pull_request` and is a green no-op.
FINDINGS_BRANCH ?= $(shell git rev-parse --abbrev-ref HEAD 2>/dev/null)
findings-check-for-pr: ## Shape-aware analysis gate: fail when an implementation-shaped PR has no findings/<issue>.md; keepers/refreshes/docs are exempt (issue #1454, per-issue seam #1493). PREPUSH=1 ISSUE=<n> is the fast offline pre-push guard (issue #1804).
	python3 scripts/file_findings.py --check $(if $(PREPUSH),--prepush,) $(if $(ISSUE),--issue "$(ISSUE)",) $(if $(PR_EVENT),--event "$(PR_EVENT)",) $(if $(FINDINGS_BRANCH),--branch "$(FINDINGS_BRANCH)",) $(if $(BODY_FILE),--body-file "$(BODY_FILE)",)

# The ONE pre-push chain (issue #1907, owner directive 2026-12-10): every fast local
# gate in ONE command, fail-fast, per-step banner — the command a lane runs before a
# push and the command qa-validate's validate job runs are byte-identical (rule 6m).
# The full suite + live smoke stay CI-only (owner directive 2026-11-23, #1423/#1589),
# so this chain never runs them. The findings step mirrors the CI gate's shape
# exemption: keeper/refresh branches carry no implemented issue (rule 6e) and are
# SKIPPED instead of reddened; every other step delegates to the ONE existing target.
PREPUSH_BRANCH := $(shell git rev-parse --abbrev-ref HEAD 2>/dev/null)
PREPUSH_EXEMPT := $(filter ci/keeper ci/keeper-% ci/trending-refresh-%,$(PREPUSH_BRANCH))
PREPUSH_REPO := $(shell git remote get-url origin 2>/dev/null | sed -E 's#^https://github.com/##; s#^git@github.com:##; s#[.]git$$##')
.PHONY: prepush-check
prepush-check: ## The ONE pre-push chain: lint → findings pre-push (#1804) → OpenSpec (6f) → architecture (6h) → pipeline-failure ledger (#802) → owed-rows report (#523) — fail-fast, per-step banner; full suite + live smoke stay CI-only (issue #1907)
	@echo "[prepush] 1/6 lint (rule 6i + the bundled lint gates)"
	@$(MAKE) --no-print-directory lint
ifeq ($(PREPUSH_EXEMPT),)
	@echo "[prepush] 2/6 findings pre-push (rule 6g, issue #1804)"
	@rc=0; $(MAKE) --no-print-directory findings-check-for-pr PREPUSH=1 || rc=$$?; \
	if [ "$$rc" = "2" ]; then \
		echo "[prepush] 2/6 findings pre-push SKIPPED — no issue bound to this branch (master, a CI merge commit, or a branch naming no issue; CI's shape-aware gate owns it)"; \
	elif [ "$$rc" != "0" ]; then \
		echo "[prepush] FAIL at step 2 — findings pre-push refused"; exit "$$rc"; \
	fi
else
	@echo "[prepush] 2/6 findings pre-push SKIPPED — branch $(PREPUSH_BRANCH) names no issue (keeper/refresh shape, rule 6e)"
endif
	@echo "[prepush] 3/6 OpenSpec gate (rule 6f)"
	@$(MAKE) --no-print-directory openspec-check
	@echo "[prepush] 4/6 architecture description (rule 6h)"
	@$(MAKE) --no-print-directory architecture-check
	@echo "[prepush] 5/6 pipeline-failure ledger (issue #802)"
	@$(MAKE) --no-print-directory pipeline-failure-guard-check
	@echo "[prepush] 6/6 owed-row ledger report (issue #523, report-only)"
	@rc=0; $(MAKE) --no-print-directory owed-rows-check REPO="$(PREPUSH_REPO)" || rc=$$?; \
	if [ "$$rc" = "2" ]; then \
		echo "[prepush] 6/6 owed-row ledger WARN — unreadable/malformed item(s): repairing the ledger is the queued-alarm sweep's job, not this push's gate"; \
	elif [ "$$rc" != "0" ]; then \
		echo "[prepush] FAIL at step 6 — owed-rows-check"; exit "$$rc"; \
	fi
	@echo "[prepush] PASS — every fast gate green; push when ready (full suite + live smoke are CI-only)"

# Immutable-SHA pin guard (issue #735, #714 Slice 1, folding #717): every
# third-party workflow `uses:` ref must be a 40-hex SHA or on the allow-ref list,
# and every third-party tool image (Makefile *_IMAGE / scripts / Dockerfile ARG)
# must be pinned (digest or fleet `<sha12>` tag) or allowlisted. Fails closed.
# Current mutable refs are on an allowlist with allow-till deadlines (the
# migration slices of #714/#715 will pin them); a NEW mutable ref is refused.
action-pin-check: python-env-image ## Fail when a third-party workflow uses: ref or tool-image tag is mutable and not allowlisted (issue #735)
	$(PYTHON_RUN) python3 scripts/action_pin_check.py

architecture-check: python-env-image ## Fail when ARCHITECTURE.md misses a make target, a workflow or a script — or its generated inventory is stale (rule 6h)
	$(PYTHON_RUN) python3 scripts/architecture_check.py
	$(PYTHON_RUN) python3 scripts/architecture_bot.py --check

# The LIVING half of this document (issue #479): the inventory of every pipeline
# (its triggers, its jobs, the make targets they call), the product end to end and
# one line per script is DERIVED from the tree, between two markers, so it cannot
# rot into prose nobody re-reads. `architecture-bot.yml` runs this on dispatch (the
# owner directive 2026-11-15, issue #1029, left `refresh-bot.yml` the only pipeline
# with a cron) and opens
# a PR only when the block changed; `architecture-check` above fails while it is
# stale, so the dispatched bot repairs drift instead of the drift living for weeks.
architecture-refresh: python-env-image ## Regenerate ARCHITECTURE.md's inventory block from the tree (rule 6h, issue #479)
	$(PYTHON_RUN) python3 scripts/architecture_bot.py --write

# The event-driven keeper for a red master ARCHITECTURE block gate (issue #861, rule 6q) —
# the sibling of `openspec-index-repair` (#304) for the OTHER half of the generated pair.
# A merged PR that moved a target/script/job without `architecture-refresh` reds the
# push-to-master `validate` with no PR repair path; the Wednesday-scheduled `architecture-bot`
# of that day left the merge queue red for days (measured after merge `91eb093`; the
# pipeline is dispatch-only since issue #1029). qa-validate's
# `architecture-repair` job runs exactly this target against the post-merge tree that just
# went red; the DRIFT= verdict (rule 6d) decides whether the workflow may land a keeper PR,
# and the workflow re-decides nothing.
.PHONY: architecture-block-repair architecture-block-repair-pr-body
architecture-block-repair: python-env-image ## Classify a stale ARCHITECTURE.md inventory block against THIS tree and regenerate it when the drift is block-only (DRIFT=none|block-only; issue #861)
	$(PYTHON_RUN) python3 scripts/architecture_block_repair.py --classify-and-write

architecture-block-repair-pr-body: python-env-image ## Print the architecture-repair keeper PR body — no closing keyword, it records drift (MASTER_SHA=… RUN_URL=… required; issue #861)
	@$(PYTHON_RUN) python3 scripts/architecture_block_repair.py --print-pr-body --master-sha "$(MASTER_SHA)" --run-url "$(RUN_URL)"

# ---- the PR closes the issue it implements (rule 6e, issue #284) -------------
# The PR body is the only artifact in the pipeline whose whole purpose is "this merge
# closes that issue", and the only one with no guard on its content. GitHub binds a
# closing keyword to ONE reference, so `Closes #1 and #2` closes #1 and leaves #2 open
# (measured: PR #272 left #276 open after merging). Host-side, and it reads the webhook
# payload by PATH so nothing is ever interpolated into a run: block.
PR_EVENT ?= $(GITHUB_EVENT_PATH)

# The repository's agent identity has ONE definition (scripts/agent_identity.py, issue #325):
# every committing job calls this seam, and the authorship guard reads the same module. A new
# committing workflow therefore inherits the identity by construction, and a change to the
# address is one edit.
.PHONY: _git-identity git-identity
_git-identity:
	python3 scripts/agent_identity.py --git-config

git-identity:
	$(MAKE) _git-identity

# ONE keeper-PR landing sequence (issue #869): every keeper job lands its reviewed PR through
# this seam instead of hand-spelling the branch/commit/push/body sequence — see
# scripts/keeper_pr.py for the order (nothing-to-land, refuse-extra-changes, #960 mergeable-only
# dedupe, one agent-identity commit, body from the keeper's own BODY_TARGET, no closing keyword).
.PHONY: _keeper-pr keeper-pr
_keeper-pr:
	python3 scripts/keeper_pr.py --file "$(FILE)" --branch-prefix "$(BRANCH_PREFIX)" \
		--commit-message "$(COMMIT_MESSAGE)" --pr-title "$(PR_TITLE)" \
		--body-target "$(BODY_TARGET)" $(if $(BODY_ARGS),--body-args "$(BODY_ARGS)",) \
		$(if $(DEDUPE),--dedupe,)

keeper-pr:
	$(MAKE) _keeper-pr FILE="$(FILE)" BRANCH_PREFIX="$(BRANCH_PREFIX)" \
		COMMIT_MESSAGE="$(COMMIT_MESSAGE)" PR_TITLE="$(PR_TITLE)" \
		BODY_TARGET="$(BODY_TARGET)" BODY_ARGS="$(BODY_ARGS)" DEDUPE="$(DEDUPE)"
# After the MERGE: did the issue the body claimed to close actually close? `make pr-closure`
# PREDICTS it; this proves it (issue #288 — PR #272 left #276 open with every job green).
.PHONY: _verify-closure verify-closure
_verify-closure:
	python3 scripts/verify_closure.py --pr "$(PR)" $(if $(REPO),--repo "$(REPO)",)

verify-closure:
	$(MAKE) _verify-closure PR="$(PR)" REPO="$(REPO)"

# A conflicting PR runs NO workflows (issue #442): its checks are ABSENT, not failed, so an
# empty check list looks like a quiet queue. The DECISION lives in scripts/pr_health.py; this
# target is how the sweep and a human reach it.
.PHONY: _pr-health pr-health _pr-draft-check pr-draft-check
_pr-health:
	python3 scripts/pr_health.py $(if $(REPO),--repo "$(REPO)",) $(if $(COMMENT),--comment,) $(if $(REBASE),--rebase,)

# #1563 — the ready-for-review assertion: exit 1 when ANY open draft PR carries a bound
# issue (GitHub's `closingIssuesReferences` or the issue its branch encodes). The DECISION
# lives in scripts/pr_health.py::draft_findings (rule 6d); this target only forwards REPO.
# Read-only (no gh comment, no rebase, no push) and offline apart from the one `gh pr list`.
_pr-draft-check:
	python3 scripts/pr_health.py $(if $(REPO),--repo "$(REPO)",) --draft-only

pr-draft-check: ## Fail when a DRAFT PR carries a bound issue — fleet PRs go up READY FOR REVIEW, never draft (#1563; REPO=<owner/name>)
	@$(MAKE) --no-print-directory _pr-draft-check REPO="$(REPO)"

# REPORT-ONLY since issue #814 for the DISPATCHED repairer (retired); issue #818 added the
# rebaser half: REBASE=1 rebases behind-and-clean bot-owned (ci/) PR heads onto the fetched
# base and pushes them to their own PR head. Conflicted PRs and human branches stay
# report-only — the sweep never rewrites one.
pr-health:
	$(MAKE) _pr-health REPO="$(REPO)" COMMENT="$(COMMENT)" REBASE="$(REBASE)"

# #1049: the merge-time gate qa-validate's `auto-merge` job runs BEFORE its squash step. The
# DECISION (not-open/draft/conflicting/human-owned/refs-unreadable/current/behind-and-clean-bot)
# lives in scripts/auto_merge_rebase.py's pure `classify`; the git half reuses scripts/pr_health.py's
# ONE rebaser, which now regenerates OPENSPEC.md on every rebased tree before pushing, so the
# squash can only land a head whose generated index matches the merge-time tree. Host target:
# needs gh + git (like verify-closure and _pr-health — the agent image carries neither). Prints
# `verdict=<name>` and `rebased=true|false` for the workflow to parse (rule 3d allowlist).
.PHONY: _auto-merge-rebase auto-merge-rebase
_auto-merge-rebase:
	python3 scripts/auto_merge_rebase.py --pr "$(PR)" $(if $(REPO),--repo "$(REPO)",)

auto-merge-rebase: ## Auto-merge pre-squash gate (issue #1049): classify the PR against the fetched master; rebase a behind-and-clean bot branch onto it, regenerate OPENSPEC.md on the rebased tree, push --force-with-lease; prints `verdict=` and `rebased=true|false` (PR=<n>, REPO=<owner/name>)
	@$(MAKE) _auto-merge-rebase PR="$(PR)" REPO="$(REPO)"

_auto-merge-head-check:
	python3 scripts/auto_merge_head_check.py --pr "$(PR)" $(if $(REPO),--repo "$(REPO)",) --event-head "$(EVENT_HEAD)"

auto-merge-head-check: ## Refuse an auto-merge squash whose PR head moved after validation (issue #1184); prints `head_moved=true|false` naming both SHAs (PR=<n>, REPO=<owner/name>, EVENT_HEAD=<validated sha>)
	@$(MAKE) _auto-merge-head-check PR="$(PR)" REPO="$(REPO)" EVENT_HEAD="$(EVENT_HEAD)"

pr-closure: ## Fail when this PR does not close the issue its branch implements (rule 6e)
	@test -n "$(PR_EVENT)" -o -n "$(BRANCH)" || { echo "Usage: make pr-closure [PR_EVENT=<event json>] | [BRANCH=<head ref> BODY_FILE=<pr body>]"; exit 1; }
	python3 scripts/pr_closure.py $(if $(PR_EVENT),--event "$(PR_EVENT)",--branch "$(BRANCH)" $(if $(BODY_FILE),--body-file "$(BODY_FILE)",))

pr-message-check: ## Fail when this PR does not follow the message pattern / close what it implements (issue #771)
	@test -n "$(PR_EVENT)" -o -n "$(BRANCH)" -o -n "$(PR)" || { echo "Usage: make pr-message-check [PR_EVENT=<event json>] | [PR=<n> reads the live PR body] | [BRANCH=<head ref> BODY_FILE=<pr body>]"; exit 1; }
	@python3 scripts/pr_body.py $(if $(PR_EVENT),--event "$(PR_EVENT)",$(if $(PR),--check-live-pr "$(PR)",--check-body-file "$(BODY_FILE)" $(if $(BRANCH),--branch "$(BRANCH)",)))

issue-message-check: ## Fail when an ISSUE body does not follow the message pattern (five ## sections, issue #771)
	@test -n "$(ISSUE_EVENT)" -o -n "$(BODY_FILE)" || { echo "Usage: make issue-message-check [ISSUE_EVENT=<event json>] | [BODY_FILE=<issue body>]"; exit 1; }
	@python3 scripts/pr_body.py $(if $(ISSUE_EVENT),--issue-event "$(ISSUE_EVENT)",--check-issue-file "$(BODY_FILE)" $(if $(ISSUE),--issue "$(ISSUE)",))

commit-message-check: ## Fail when a COMMIT message does not follow the message pattern / close what it implements (issue #771)
	@test -n "$(BODY_FILE)" || { echo "Usage: make commit-message-check BODY_FILE=<commit message> [BRANCH=<head ref>] [ISSUE=<n>]"; exit 1; }
	@python3 scripts/pr_body.py --check-commit-file "$(BODY_FILE)" $(if $(BRANCH),--branch "$(BRANCH)",) $(if $(ISSUE),--issue "$(ISSUE)",)

# ---- where work starts: a worktree off the freshly fetched base (rule 6n) ----
# ONE implementation (scripts/worktree_base.py) of the fetch, the assertion and the
# refusal, shared by CI (`make base-check` before a branch is cut, `IN_PLACE=1` when the
# fresh checkout IS the working copy) and by a human locally (`make worktree-new`). Host
# targets on purpose: git and its credentials live here, not in a container that would
# write root-owned objects into the shared .git (issue #271).
base-check: ## Fail unless this checkout IS the freshly fetched <BASE> (CI runs it before it cuts a branch)
	python3 scripts/worktree_base.py check $(if $(BASE),--base $(BASE),)

# The ADVANCE shape (issue #448): for a CI job that has written NOTHING yet. `base-check`
# refuses a checkout that is merely behind — the right answer where the tree carries work,
# and a scheduled data loss where it does not: refresh-bot's `aggregate` asserts its base
# after ~40 min of searching, and `master` routinely merges in that window (measured: run
# 39329834698, 4/4 legs green, HEAD 2 commits behind, whole refresh discarded). This
# fast-forwards a CLEAN checkout onto the fetched tip and refuses only a dirty tree or a
# HEAD with commits the base does not have. Same ONE implementation (rule 6d/6m).
branch-adopt: ## Cut or attach BRANCH at COMMIT time, reporting behind_base=N and asserting NO base; with ISSUE= a NEW branch's name must implement it (issue #500, #807) (BRANCH=, BASE=, ISSUE=)
	@test -n "$(BRANCH)" || { echo "Usage: make branch-adopt BRANCH=<branch> [BASE=master] [ISSUE=<n>]"; exit 1; }
	python3 scripts/worktree_base.py adopt --branch "$(BRANCH)" --base "$(if $(BASE),$(BASE),master)" $(if $(ISSUE),--issue $(ISSUE),)

base-rebase: ## Fetch the base and rebase BRANCH onto it; a conflict KEEPS the work and still SUCCEEDS (`base_rebase=conflict`) (BRANCH=, BASE=)
	@test -n "$(BRANCH)" || { echo "Usage: make base-rebase BRANCH=<branch> [BASE=master]"; exit 1; }
	@rc=0; python3 scripts/worktree_base.py rebase --branch "$(BRANCH)" --base "$(if $(BASE),$(BASE),master)" || rc=$$?; \
	if [ $$rc -eq 3 ]; then echo "base_rebase=conflict"; exit 0; fi; exit $$rc

base-advance: ## Fetch <BASE> and fast-forward this clean checkout onto it (a job that has written nothing yet)
	python3 scripts/worktree_base.py advance $(if $(BASE),--base $(BASE),)

# A refresh PR is entirely GENERATED files that every merge rewrites, so a branch cut
# from a base the queue has already left is a whole-file conflict waiting for
# `auto-merge` (issue #177: PR #164 rebased twice in one hour, then `GraphQL: Pull
# Request has merge conflicts` while `validate` + `live-smoke` were green).
# `refresh-sync` moves the generated tree onto the fetched tip and KEEPS the raw
# snapshots, so the caller re-runs `make merge` and re-derives the store/README/baseline
# instead of applying a stale copy of them; `refresh-require-tip` is the guard that then
# refuses to publish a branch the base has left. Host targets, like their `base-*` kin:
# git lives on the runner, not in the container.
refresh-sync: ## Move a refresh's generated tree onto the fetched <BASE>, keeping its raw snapshots (issue #177)
	@python3 scripts/refresh_base.py sync $(if $(BASE),--base $(BASE),)

refresh-require-tip: ## Fail unless the refresh branch contains the freshly fetched <BASE> (issue #177)
	python3 scripts/refresh_base.py require-tip $(if $(BASE),--base $(BASE),)

worktree-new: ## Start a new branch off the freshly fetched base, in a worktree; with ISSUE= the branch name is validated through the pr-closure parser at the cut (issue #807) (IN_PLACE=1 for the CI checkout)
	@test -n "$(BRANCH)" || { echo "Usage: make worktree-new BRANCH=<branch> [BASE=master] [IN_PLACE=1] [DIR=<path>] [ISSUE=<n>]"; exit 1; }
	python3 scripts/worktree_base.py new --branch "$(BRANCH)" $(if $(BASE),--base $(BASE),) $(if $(IN_PLACE),--in-place,) $(if $(DIR),--dir "$(DIR)",) $(if $(ISSUE),--issue $(ISSUE),)

worktree-resume: ## Resume an existing branch — fetched first, so a re-run of a one-ref checkout works
	@test -n "$(BRANCH)" || { echo "Usage: make worktree-resume BRANCH=<branch> [BASE=master] [IN_PLACE=1] [DIR=<path>]"; exit 1; }
	python3 scripts/worktree_base.py resume --branch "$(BRANCH)" $(if $(BASE),--base $(BASE),) $(if $(IN_PLACE),--in-place,) $(if $(DIR),--dir "$(DIR)",)

# ---- linefeeds: every tracked text file ends with a newline (issue #186) -----
# A file without a final newline makes git print `\ No newline at end of file`
# and turns the next append into a spurious last-line change. `make lint` is the
# gate (a `qa-validate` step, the first check in the fix loop), `make lint-fix`
# the repair. Pure python, so host and container agree.
# A conflict marker in a tracked file is never acceptable: in a PARSED file (Makefile, a
# workflow, a module) it does not merely look wrong, it makes every later `make` fail — the
# measured run 40202490846 died with `Makefile:588: *** missing separator` after one was
# committed. `#583` removed the producer; this is the last line of defence (issue #588).
.PHONY: _check-conflict-markers
_check-conflict-markers:
	python3 scripts/check_conflict_markers.py

.PHONY: check-conflict-markers
check-conflict-markers: ## Fail when a tracked file carries a merge-conflict block (issue #588)
	@$(MAKE) --no-print-directory _check-conflict-markers

# Every tests/test_*.py is a SCRIPT (issue #768): scripts/run_tests.sh runs each module in its own
# process and the TEST image deliberately has NO pytest, so an `import pytest` is host-green and
# dies only in the TEST image — measured as a ~15-minute red validate job (run 42800200326). The
# guard refuses the import and the `pytest.` API use at the gate that runs first everywhere.
.PHONY: _check-pytest-imports
_check-pytest-imports:
	python3 scripts/check_pytest_imports.py

.PHONY: check-pytest-imports
check-pytest-imports: ## Fail when a test module imports or calls pytest — the TEST image has none (issue #768)
	@$(MAKE) --no-print-directory _check-pytest-imports

# Plain `pytest` collects the `test_*` functions and never calls `main()`, so a module whose
# own `check()` counter is non-zero still reports `N passed` (issue #1301: the seam said
# `FAILED 19 | FAILED 2` while pytest said `5 passed`, run 45029201948). `tests/conftest.py`
# loads `scripts/check_counter_parity.py`, which reads each module's counter after its tests
# and fails the session. This target is the tree-wide drift check: a check()-module with no
# readable counter is exactly the shape whose two verdicts can disagree.
.PHONY: _check-counter-parity
_check-counter-parity:
	python3 scripts/check_counter_parity.py --root .

.PHONY: check-counter-parity
check-counter-parity: ## Fail when a check()-counter test module cannot be observed by plain pytest (#1301)
	@$(MAKE) --no-print-directory _check-counter-parity

# A `NAME ?=` knob is what an operator sets. When nothing in the runner's tree reads it, the
# operator's act changes nothing silently — measured with HERMES_LOG_TAIL, dead ever since the
# seam went live (--stream, issue #591) yet still declared (issue #630). The guard names the
# file:line and refuses the knob; the same rule as rule 6d's no-dead-code, on the Makefile.
.PHONY: _check-makefile-knobs
_check-makefile-knobs:
	python3 scripts/check_makefile_knobs.py

.PHONY: check-makefile-knobs
check-makefile-knobs: ## Fail when the Makefile declares a `?=` knob no recipe or script reads (issue #630)
	@$(MAKE) --no-print-directory _check-makefile-knobs

# §6j tree-wide identity-guard scan (issue #816): every .github/workflows/*.yml is
# scanned and its REAL guard script is executed for every caller class, the cron
# bypass and repository-event admissions are proved, and an `environment:` approval
# gate is refused — no pipeline may wait on a human to start. Bundled into lint,
# which is the FIRST gate of qa-validate's validate job and of scripts/fix_loop.sh.
.PHONY: _check-workflow-guards
_check-workflow-guards:
	python3 scripts/check_workflow_guards.py

.PHONY: check-workflow-guards
check-workflow-guards: ## Fail when a workflow .yml lacks its guard, gates a start on a human, or its guard misdecides a caller class (issue #816)
	@$(MAKE) --no-print-directory _check-workflow-guards

# The gh --json field contract (issue #1158): every `gh run list` request in scripts/ is READ and
# every field it asks for is checked against the set the REAL CLI answers. `make ghost-run-alarm`
# died on `htmlUrl` — a field gh has never had — while its test stub answered any request, so the
# alarm that exists to name 0-job ghost runs never named one. Bundled into lint, the FIRST gate of
# qa-validate's validate job and of scripts/fix_loop.sh.
.PHONY: _check-gh-json-fields
_check-gh-json-fields:
	python3 scripts/gh_json_fields.py --scan

.PHONY: check-gh-json-fields
check-gh-json-fields: ## Fail when a `gh … --json` request asks for a field gh cannot answer, or a `gh api … --jq` path is one the recorded endpoint shape does not carry (issues #1158/#1160/#1668)
	@$(MAKE) --no-print-directory _check-gh-json-fields

# The bot's working files, in ONE list (issue #543). They are gitignored, but both bots unstage
# them explicitly before `git add -A` because a name written before the ignore entry lands — or
# created in another checkout — can be staged anyway, and a committed `issue.md` publishes
# scratch inside the repository (the #390 class: a 0-byte `qa-report.txt.notes` reached PR #387).
# The list used to be two identical `git reset -q -- …` lines in `issue-bot.yml`, a third copy in
# `fix-bot.yml` and a fourth in `.gitignore`.
WORKING_FILES := scripts/issue_bot_working_files.txt

.PHONY: _reset-working-files
_reset-working-files:
	python3 scripts/reset_working_files.py

.PHONY: reset-working-files
reset-working-files: ## Unstage the bot's working files (one list: $(WORKING_FILES); issue #543)
	@$(MAKE) --no-print-directory _reset-working-files

.PHONY: _check-working-files
_check-working-files:
	python3 scripts/reset_working_files.py --check

.PHONY: check-working-files
check-working-files: ## Fail when a name in the bot's working-file list is not gitignored (issue #543)
	@$(MAKE) --no-print-directory _check-working-files

# Slice 5 of #712 (#1496): the mechanical half of "no public target outside the documented
# host-only exceptions invokes a bare host python3/pip/uv". It reads the REAL Makefile and fails
# naming the target and line; the exception list lives in ONE place
# (scripts/check_no_bare_host_python.py::EXCEPTIONS) and the same names are mirrored between the
# HOST-EXCEPTIONS-BEGIN/END markers above the PYTHON_RUN seam, with tests/test_os_agnostic_make.py
# proving the two agree. Host-side by design, like lint: it runs before any image exists.
.PHONY: _check-no-bare-host-python
_check-no-bare-host-python:
	python3 scripts/check_no_bare_host_python.py

.PHONY: check-no-bare-host-python
check-no-bare-host-python: ## Fail when a non-exception public make target reaches a bare host python3/pip/uv or a bare pip-tools console script through a recipe, a called macro, a $(shell) exec or either make-hop spelling (issue #712 Slice 5, #1496; #1593; #1596)
	@$(MAKE) --no-print-directory _check-no-bare-host-python

.PHONY: lint lint-fix local-check local-run
lint: ## Fail when a tracked text file does not end with a newline, a tracked Python module raises a SyntaxWarning, a bot leg lost its project skill or its model chain, or a non-exception public target reaches a bare host python3/pip/uv or a bare pip-tools console script
	python3 scripts/lint_linefeeds.py
	python3 scripts/lint_syntax.py
	$(MAKE) --no-print-directory check-agent-skills
	$(MAKE) --no-print-directory check-working-files
	$(MAKE) --no-print-directory check-no-bare-host-python
	$(MAKE) --no-print-directory check-conflict-markers
	$(MAKE) --no-print-directory check-pytest-imports
	$(MAKE) --no-print-directory check-counter-parity
	$(MAKE) --no-print-directory check-makefile-knobs
	$(MAKE) --no-print-directory check-workflow-guards
	$(MAKE) --no-print-directory check-gh-json-fields
	$(MAKE) --no-print-directory agent-model-chain-check
	$(MAKE) --no-print-directory local-endpoint-probe-check

lint-fix: ## Append the missing final newline to every tracked text file that lacks one
	python3 scripts/lint_linefeeds.py --fix

local-check: ## Validate the local stage registry (dagger/local-stages.json) — exit 2 on any missing make target, dangling needs edge, duplicate name, cycle or malformed stage (issue #1960)
	python3 scripts/local_stages.py --check

local-run: ## Run the local stage graph — independent stages in parallel, needs edges honoured, fail-fast by default; use FLAGS="--dry-run" to print the plan without executing anything (issue #1961)
	python3 scripts/local_run.py $(FLAGS)
## ---------------------------------------------------------------------------
## Internal recipes (host commands) — wrapped by the docker public targets
## ---------------------------------------------------------------------------

.PHONY: _setup
_setup:
	@# ONE installer path (issue #207): the same seam the image build runs —
	@# already installed -> HERMES_INSTALL_URL -> `uv tool install`, else FAIL
	@# loudly. There is no second, curl-pipe-bash implementation to drift from it.
	@HERMES_INSTALL_URL=$(HERMES_INSTALL_URL) HERMES_PACKAGE=$(HERMES_PACKAGE) \
		scripts/install_hermes_ci.sh
	hermes --version
	hermes config set model.aliases.$(HERMES_ALIAS).model $(HERMES_MODEL)
	hermes config set model.aliases.$(HERMES_ALIAS).provider custom
	hermes config set model.aliases.$(HERMES_ALIAS).base_url $(NOUS_BASE)
	hermes config set model.aliases.$(HERMES_ALIAS).key_env NOUS_API_KEY
	hermes config set model.aliases.$(HERMES_ALIAS).max_tokens $(HERMES_MAX_TOKENS)
	hermes config set model.aliases.$(HERMES_ALIAS).context_window $(HERMES_CONTEXT_WINDOW)
	@# The nerve plugin is baked into this image as code (Dockerfile). Only its
	@# NON-SECRET setting is written to config.yaml — the credential itself is
	@# never here: the plugin resolves it by NAME
	@# ($(NERVE_KEY_ENV)) from the environment, which the run wrappers inject
	@# with `-e $(NERVE_KEY_ENV)` (AGENTS.md rule 3e).
	@if hermes plugins list 2>/dev/null | grep -qi 'nerve'; then \
		echo "== nerve plugin present; pinning its Jev provider ($(NERVE_PROVIDER), model $(NERVE_MODEL)) — the key stays in the env =="; \
		hermes config set plugins.entries.nerve.settings.jev_provider $(NERVE_PROVIDER); \
		hermes config set plugins.entries.nerve.settings.typesafe_model $(NERVE_MODEL); \
	else \
		echo "== nerve plugin NOT installed in this image; \`make nerve-check\` fails until it is =="; \
	fi
	@# The bot legs run one-shot `hermes` with `--yolo --accept-hooks` (issue #351) in a
	@# runner. Those two flags approve SHELL prompts and HOOKS — they do NOT answer
	@# the model's own `clarify` tool. A leg that asks a question therefore prints
	@# "Input required; detached without cancelling" and exits 3, killing that leg's
	@# refresh (measured on the amd leg, run 40407812898, and the cpu leg, run
	@# 40872677522). The root fix is to REMOVE the tool, not to trust the prompt to
	@# not use it: disable the `clarify` toolset here, once, at provision time, so no
	@# recipe can resurrect it. Strict on failure: an agent that can still ask is the bug.
	@hermes tools disable clarify >/dev/null 2>&1 || \
		{ echo "FAIL: 'hermes tools disable clarify' unsupported — the bot's legs can still call \`clarify\` and DETACH (the recurring refresh-leg failure)"; exit 1; }
	@# The bot contracts live in agents/skills and every leg preloads one with
	@# `hermes -s` (issue #549). Register the checkout's directory in THIS Hermes
	@# home and read it back: a container where `-s` resolves nothing would run
	@# every leg with no contract at all and still report success.
	$(MAKE) --no-print-directory _hermes-skills-register
	$(MAKE) --no-print-directory _hermes-skills-check

# Prove the image carries the agent it claims to carry (issue #207). `_setup` is
# the ONE writer of the alias — from HERMES_ALIAS / HERMES_MODEL / NOUS_BASE, the
# same variables this check reads — and the IMAGE BUILD runs this right after it,
# so a wrong model pin, a provider that is not `custom` or a `key_env` that is not
# NOUS_API_KEY fails the BUILD instead of a bot run (measured on #124: with no
# alias Hermes auto-routed to HF_TOKEN and died with `HTTP 403`).
# It reports EVERY mismatch, not just the first, and never prints a credential.
.PHONY: _hermes-alias-check
_hermes-alias-check:
	@fail=0; \
	for want in "model=$(HERMES_MODEL)" "provider=custom" "base_url=$(NOUS_BASE)" \
	            "key_env=NOUS_API_KEY" "max_tokens=$(HERMES_MAX_TOKENS)" \
	            "context_window=$(HERMES_CONTEXT_WINDOW)"; do \
		key="$${want%%=*}"; expect="$${want#*=}"; \
		got="$$(hermes config get "model.aliases.$(HERMES_ALIAS).$$key" 2>/dev/null || true)"; \
		if [ "$$got" = "$$expect" ]; then \
			echo "[hermes-alias] ok: $(HERMES_ALIAS).$$key = $$got"; \
		else \
			echo "[hermes-alias] FAIL: $(HERMES_ALIAS).$$key is '$${got:-<unset>}', expected '$$expect'"; \
			fail=1; \
		fi; \
	done; \
	if [ "$$fail" != "0" ]; then \
		echo "[hermes-alias] the image does not carry the alias the bots call with -m $(HERMES_ALIAS) — refusing"; \
		exit 1; \
	fi; \
	echo "[hermes-alias] OK: alias $(HERMES_ALIAS) matches the Makefile pin (the key itself arrives at run time)"

## ---------------------------------------------------------------------------
## Every agent leg runs from a project SKILL, never from an inline rulebook (issue #549)
## ---------------------------------------------------------------------------
# A leg's contract used to be one inline `hermes -z` string in this file, and nothing told the
# model it was running with nobody watching it. Measured on the issue-bot sweep: three of five runs
# on 2026-10-24/25 died with `Input required; detached without cancelling` (rc=3), because
# `--yolo --accept-hooks` answers shell and hook prompts but NOT the agent's own `clarify` tool.
# The contract now lives in `agents/skills/<name>/SKILL.md` (the layout Hermes discovers from a
# registered directory), each leg preloads it with `-s <skill>,bot-unattended`, and its inline
# prompt is a pointer plus that run's parameters. `scripts/check_agent_skills.py` (through
# `make check-agent-skills`, part of `make lint`) fails a leg that preloads nothing, names a skill
# that does not exist, inlines the unattended contract again, or grows past its pointer budget.
#
# The directory has to be REGISTERED in this container's Hermes home, or `-s` resolves nothing and
# every leg runs with no contract at all — so `_setup` registers it and reads it back (the image
# build runs `_setup`, and `WORKDIR /workspace` is where the repo is mounted at run time too).
HERMES_SKILLS_DIR := $(CURDIR)/agents/skills
HERMES_HOME_DIR ?= $(if $(HERMES_HOME),$(HERMES_HOME),$(HOME)/.hermes)

.PHONY: _hermes-skills-register
_hermes-skills-register:
	python3 scripts/hermes_skills_register.py --home "$(HERMES_HOME_DIR)" --dir "$(HERMES_SKILLS_DIR)"

.PHONY: hermes-skills-register
hermes-skills-register: ## Register this checkout's agents/skills in the container's Hermes home so `hermes -s <name>` resolves (issue #549)
	$(DOCKER_RUN) make _hermes-skills-register

.PHONY: _hermes-skills-check
_hermes-skills-check:
	@python3 scripts/hermes_skills_register.py --home "$(HERMES_HOME_DIR)" --dir "$(HERMES_SKILLS_DIR)" --check

.PHONY: _check-agent-skills
_check-agent-skills:
	python3 scripts/check_agent_skills.py check

.PHONY: check-agent-skills
check-agent-skills: python-env-image ## Fail when a bot leg preloads no skill, names a missing one, inlines the unattended contract, or the AGENTS.md rule is gone (issue #549)
	$(PYTHON_RUN) python3 scripts/check_agent_skills.py check

.PHONY: agent-skills-report
agent-skills-report: python-env-image ## Print every agent leg with its prompt size and preloaded skills, and every skill's frontmatter (issue #549)
	$(PYTHON_RUN) python3 scripts/check_agent_skills.py report


# The trending-model queries (issue #264). The searches were a fixed keyword list
# that named no model - of 24 queries the ONE model-specific one named qwen3.8-27b,
# so every figure for the model topping the trend list arrived incidentally and a
# higher one upstream could never enter. These come from the ONE implementation in
# scripts/update_trending.py (rule 6d), through scripts/query_coverage.py, so the
# prompts and the guard can never disagree. Recursive (=) so the script runs only
# when a prompt actually uses it, never on every make invocation.
#
# Slice 5 of #712 (#1496): the parse-time execs go through `$(PYTHON_RUN)` too, so expanding
# `_search-*` needs the CONTAINER's interpreter, not the host's. They stay recursive (`=`), so
# the seam still starts only when a leg prompt actually reads the list.
MODEL_QUERIES = $(shell $(PYTHON_RUN) python3 scripts/query_coverage.py --queries 2>/dev/null)

# The curated vocabulary of each leg comes from ONE reviewed home —
# scripts/query_vocab.py (issue #858). The CPU leg's hand-copied words captured
# zero models for eight refreshes while every gate stayed green, because three
# copies (this file, scripts/smoke_search.py, and a near-copy in
# update_trending.SEARCH_GROUPS) could each drift and nothing read the WORDS.
# Recursive (=): the script runs only when a leg prompt uses the list.
NVIDIA_KEYWORDS = $(shell $(PYTHON_RUN) python3 scripts/query_vocab.py --print nvidia 2>/dev/null)
METAL_KEYWORDS = $(shell $(PYTHON_RUN) python3 scripts/query_vocab.py --print metal 2>/dev/null)
CPU_KEYWORDS = $(shell $(PYTHON_RUN) python3 scripts/query_vocab.py --print cpu 2>/dev/null)
AMD_KEYWORDS = $(shell $(PYTHON_RUN) python3 scripts/query_vocab.py --print amd 2>/dev/null)

# The guard: every top-N trending model must be named by a query in the set the
# searches use. Exit 1 when one is not, so a stale or broken derivation is LOUD
# and separable from "the query ran and found nothing" (issue #264).
.PHONY: query-coverage
query-coverage: python-env-image ## Report which of the top trending models the search queries name, and fail when one is named by none (TOP=N, default 10)
	$(PYTHON_RUN) python3 scripts/query_coverage.py $(if $(TOP),--top $(TOP),)

# ---- the four search legs: ONE skill, four parameter sets (issue #638) ------
# The rules a search leg obeys — the fixed scrape request, the key read BY NAME, the
# terminal-tool pin, the engine rule, the five measurement dimensions, the post-URL and
# counter rule, the per-query write, the AMD/ROCm rules — live in
# `agents/skills/data-search/SKILL.md`, which every leg preloads with
# `-s data-search,bot-unattended`. The recipe is a POINTER plus THIS run's parameters:
# the backend, its keyword list, the derived model queries and the write command.
# A rule is therefore corrected in ONE reviewed file, and `make check-agent-skills`
# fails a leg whose prompt grows back into a rulebook (PROMPT_BUDGET).
.PHONY: _search-nvidia
_search-nvidia:
	hermes -z "Follow the preloaded skill data-search. Parameters: backend=nvidia; keywords=($(NVIDIA_KEYWORDS)); model_queries=$(MODEL_QUERIES); write_raw=python3 scripts/update_trending.py --write-raw nvidia < payload.json. AGENTS.md governs." \
		-m $(HERMES_ALIAS) --reasoning $(HERMES_REASONING) $(HERMES_NONINTERACTIVE) -s data-search,bot-unattended

.PHONY: _search-metal
_search-metal:
	hermes -z "Follow the preloaded skill data-search. Parameters: backend=metal; keywords=($(METAL_KEYWORDS)); model_queries=$(MODEL_QUERIES); write_raw=python3 scripts/update_trending.py --write-raw metal < payload.json. AGENTS.md governs." \
		-m $(HERMES_ALIAS) --reasoning $(HERMES_REASONING) $(HERMES_NONINTERACTIVE) -s data-search,bot-unattended

.PHONY: _search-cpu
_search-cpu:
	hermes -z "Follow the preloaded skill data-search. Parameters: backend=cpu; keywords=($(CPU_KEYWORDS)); model_queries=$(MODEL_QUERIES); write_raw=python3 scripts/update_trending.py --write-raw cpu < payload.json. AGENTS.md governs." \
		-m $(HERMES_ALIAS) --reasoning $(HERMES_REASONING) $(HERMES_NONINTERACTIVE) -s data-search,bot-unattended

.PHONY: _search-amd
_search-amd:
	hermes -z "Follow the preloaded skill data-search, including its AMD leg's own rules. Parameters: backend=amd; keywords=($(AMD_KEYWORDS)); model_queries=$(MODEL_QUERIES); write_raw=python3 scripts/update_trending.py --write-raw amd < payload.json. AGENTS.md governs." \
		-m $(HERMES_ALIAS) --reasoning $(HERMES_REASONING) $(HERMES_NONINTERACTIVE) -s data-search,bot-unattended

.PHONY: _search
_search:
	@echo "== running 4 searches in parallel (each writes its own data/raw/<backend>-<UTC>.json) =="
	@make -j4 _search-nvidia _search-metal _search-cpu _search-amd

# The live Firecrawl -> lightbrd reachability probe was RETIRED from CI: it timed
# out repeatedly (HTTP 522 / read timeouts) and cancelled `live-smoke` at 25m,
# reddening every PR on a third-party mirror (issues #1278/#1279). The probe
# remains an OFFLINE unit test (tests/test_smoke_search.py); no pipeline probes
# the mirror for reachability. The real data fetch (validate-fetch) still runs.
.PHONY: _search-smoke
_search-smoke:
	python3 tests/test_smoke_search.py

# Live Hermes routing smoke: ONE tiny real call through the exact alias the
# search/fix recipes use, with every provider key the pipeline passes (incl.
# HF_TOKEN). Catches a broken alias, a dead NOUS key, or hermes silently
# routing to another provider (the HF 403 that killed every fix-bot run) in
# seconds instead of after a 20-minute search. Skips when NOUS_API_KEY is unset.
HERMES_SMOKE_TIMEOUT := 90
# Live model-catalog guard: HERMES_MODEL exists on the endpoint, HERMES_MAX_TOKENS
# fits its real max_completion_tokens, and it accepts `reasoning`. Skips w/o key.
.PHONY: _model-caps
_model-caps:
	python3 scripts/model_caps_check.py --base $(NOUS_BASE) --model $(HERMES_MODEL) --max-tokens $(HERMES_MAX_TOKENS)

.PHONY: _hermes-smoke
_hermes-smoke:
	HERMES_SMOKE_TIMEOUT=$(HERMES_SMOKE_TIMEOUT) bash scripts/hermes_smoke.sh

.PHONY: _correct-raw
_correct-raw:
	python3 scripts/self_correct_raw.py

# Weekly Hermes update. Runs only on Sunday (or UPDATE_HERMES=1 forced). The
# Dockerfile bakes this via `make _update-hermes` (the host recipe), and the
# CI build job only rebuilds the image on Sunday — so Hermes is updated at
# most once per week. The search/aggregate jobs use the prebuilt image as-is
# (no per-run update).
.PHONY: _update-hermes
_update-hermes:
	@if [ "$$(scripts/hermes_update_needed.sh)" = "1" ]; then \
		echo "== weekly hermes update (Sunday or UPDATE_HERMES=1) =="; \
		hermes update || echo "(update failed; using existing)"; \
	else \
		echo "== no hermes update needed (not Sunday, UPDATE_HERMES unset) =="; \
	fi

.PHONY: _fix
_fix:
	timeout $(HERMES_FIX_TIMEOUT) hermes -z "Follow the preloaded skill pr-fix. Inputs: qa-report.txt at the repo root (the failing checks' own output) and AGENTS.md. Repair the cause, run the gates the skill names, and do not push or merge." \
		-m $(HERMES_ALIAS) --reasoning $(HERMES_FIX_REASONING) $(HERMES_NONINTERACTIVE) -s pr-fix,bot-unattended
	# A repair round IS a delivery stage: it re-merges the raw the run gathered, so it
	# declares the refusal landing (issue #1155) instead of leaving the count unlanded.
	python3 scripts/update_trending.py --land-refusals  # merge corrected raw -> models.json
	python3 scripts/validate.py --only links  # fail-fast: confirm the fix actually resolved the links

.PHONY: _merge
# SINCE is forwarded only when it is SET (rule 3d: an empty value is missing). A refresh
# that re-derives its store on a moved base (issue #177) passes the oldest capture stamp it
# gathered: the base's own `generated_utc` can be NEWER than that snapshot, and the derived
# boundary would then skip the very data the run collected (issue #175).
# `--land-refusals` (issue #1155): the merge is the DELIVERY stage that folds the raw the
# refresh captured into the store, so it is the stage that declares a refusal landing.
# Every other pass over the tree — a validator, `--dry-run`, a test module, an
# implementation leg — reports refusals and leaves data/refusals.json byte-identical.
_merge:
	python3 scripts/update_trending.py --land-refusals $(if $(SINCE),--since "$(SINCE)",)

.PHONY: _merge-fetch
# A `--fetch` merge is a delivery too — it matched live engagement and ingests raw (#1155).
_merge-fetch:
	python3 scripts/update_trending.py --fetch --land-refusals

.PHONY: _validate
_validate:
	python3 scripts/validate.py

.PHONY: _validate-fetch
_validate-fetch:
	python3 scripts/update_trending.py --fetch --require-hits --dry-run --fetch-timeout $(if $(FETCH_TIMEOUT),$(FETCH_TIMEOUT),5)

.PHONY: _validate-data
_validate-data:
	python3 scripts/validate.py --only data,removal

.PHONY: _validate-schema
_validate-schema:
	python3 scripts/validate.py --only schema,docs

# Report (never fails) unregistered engines in the raw snapshots and what
# ingest will decide for each: registered / not-engine / unknown / no-repo.
# Runs in every refresh search job and the aggregate, so a new engine shows up
# in the refresh run instead of first failing PR CI.
.PHONY: _engine-check
_engine-check:
	python3 scripts/engine_registry.py --check-raw data/raw

# Record GitHub metadata for every registry engine the OFFLINE test fixture
# lacks (issue #334). Ingest already fetches this to classify a new engine; the
# fixture is what `tests/test_engine_registry.py` proves "a registered engine is
# never refused" against, so a refresh that registers one used to turn `make
# test` red while `make validate` stayed green. Runs in the refresh aggregate
# AFTER the merge (the merge is what registers the engine) and before qa-report.
.PHONY: _engine-meta-capture
_engine-meta-capture:
	python3 scripts/engine_registry.py --capture-meta

.PHONY: _nerve-check
# Which keys to prove: all of them by default; a leg that receives a SUBSET narrows it, so the
# check never fails on a key the job legitimately lacks (the search job carries Firecrawl and the
# Hugging Face token, not the Nous or nerve credentials).
AGENT_SHELL_CHECK_KEYS ?= $(AGENT_SHELL_KEYS)
_agent-shell-keys-check:
	python3 scripts/agent_shell_keys_check.py $(AGENT_SHELL_CHECK_KEYS)

.PHONY: agent-shell-keys-check
agent-shell-keys-check: ## Prove every container credential is visible in the AGENT's shell (Hermes strips them; issue #359)
	$(DOCKER_RUN) make _agent-shell-keys-check AGENT_SHELL_CHECK_KEYS="$(AGENT_SHELL_CHECK_KEYS)"

_nerve-check:
	python3 scripts/nerve_key_check.py

.PHONY: nerve-check
nerve-check:
	$(TEST_RUN) make _nerve-check

.PHONY: _validate-search
_validate-search:
	python3 scripts/validate.py --only search,mapping
	python3 scripts/engine_guide_check.py
	python3 scripts/query_coverage.py
	python3 tests/test_mapping.py && python3 tests/test_validate.py && python3 tests/test_validate_readme.py && python3 tests/test_ingest_render.py && python3 tests/test_aggregate_recovery.py && python3 tests/test_7day_aggregation.py && python3 tests/test_fixture_mapping.py && python3 tests/test_validate_links.py
	python3 scripts/self_correct_raw.py

.PHONY: _validate-readme
_validate-readme:
	python3 scripts/validate.py --only readme

.PHONY: _validate-links
_validate-links:
	python3 scripts/validate.py --only links
	python3 tests/test_validate_links.py

.PHONY: _validate-mapped
_validate-mapped:
	python3 scripts/validate.py --only data,schema,mapping,removal
	python3 tests/test_mapping.py && python3 tests/test_validate.py && python3 tests/test_aggregate_recovery.py && python3 tests/test_7day_aggregation.py && python3 tests/test_fixture_mapping.py && python3 tests/test_validate_links.py && python3 tests/test_engagement_contract.py && python3 tests/test_amd_backend.py

# The refresh aggregate job's QA pass (issue #147). Every target here runs (in
# the container) and its FINDINGS are reported — but a target that could not run
# at all (docker 125 = no image, 127 = no such command) FAILS the job: green must
# mean "the data landed and the QA pass actually ran".
QA_REPORT_TARGETS := validate validate-search validate-fetch validate-mapped test

.PHONY: qa-report
qa-report:
	bash scripts/qa_report.sh $(QA_REPORT_TARGETS)


.PHONY: _test
_test:
	bash scripts/run_tests.sh

# Every tests/test_*.py is a SCRIPT (it exits non-zero on its own failures), not a pytest
# test: `scripts/run_tests.sh` runs each in its own process and stops at the first red
# (issues #176/#192 — the old recipe tried pytest first, discarded its stderr, and
# fell back to a hand-maintained chain a new module could miss).

.PHONY: _requirements-test
_requirements-test:
	python3 -m piptools compile --quiet --output-file $(TEST_REQUIREMENTS) requirements-test.in

.PHONY: _requirements
_requirements:
	pip install --quiet pip-tools
	pip-compile --quiet --output-file requirements.txt requirements.in
	@echo "== regenerated requirements.txt from requirements.in =="

# Regenerate EVERY requirements-*.txt from its *.in (base + any test pairs)
# with ONE command. Iterates all requirements*.in in the repo root.
.PHONY: _generate-requirements
_generate-requirements:
	pip install --quiet pip-tools
	@for f in requirements*.in; do \
		out=$${f%.in}.txt; \
		echo "== pip-compile $$f -> $$out =="; \
		pip-compile --quiet --output-file $$out $$f; \
	done
	@echo "== regenerated all requirements*.txt from requirements*.in =="

## ---------------------------------------------------------------------------
## Public targets — EVERYTHING runs inside the Docker container
## ---------------------------------------------------------------------------

# Soft-validation refresh: gather + merge are HARD (a broken merge must abort),
# but validation/testing failures are recorded and reported, NOT fatal. This
# lets the CI "Commit + open PR" step always land the merged data as a PR so
# qa-validate can flag issues and the repair loop can repair them on the PR branch.
# If validation were fatal here, a data-quality problem would abort refresh
# before any PR is opened and nobody could ever review or fix it.
.PHONY: _refresh
_refresh:
	@echo "== _setup =="; make _setup || exit 1
	@echo "== _search (parallel, soft) =="; make _search || echo "[refresh] one or more searches failed; aggregating the successful ones"
	@echo "== _merge =="; make _merge || exit 1
	@echo "== _validate (soft) =="; make _validate || echo "[refresh] _validate reported issues (see above); opening PR for review"
	@echo "== _validate-search (soft) =="; make _validate-search || echo "[refresh] _validate-search reported issues (see above)"
	@echo "== _validate-mapped (soft) =="; make _validate-mapped || echo "[refresh] _validate-mapped reported issues (see above)"
	@echo "== _test (soft) =="; make _test || echo "[refresh] _test reported failures (see above)"
	@echo "== refresh complete (data landed; validation findings reported above) =="

.PHONY: update-hermes
update-hermes:
	$(DOCKER_RUN) make _update-hermes

.PHONY: setup
setup:
	$(DOCKER_RUN) make _setup

# `hermes-alias-check`: run `_hermes-alias-check` against the image the bots use,
# on demand (the image build runs the same recipe, so a broken pin cannot be
# published even if nobody runs this).
.PHONY: hermes-alias-check
hermes-alias-check:
	$(DOCKER_RUN) sh -c "make _setup 1>&2 && make _hermes-alias-check"

.PHONY: search-nvidia
search-nvidia:
	@$(MAKE) --no-print-directory _search-preflight BACKEND=nvidia
	$(call scrubbed_run,$(DOCKER_RUN) sh -c "make _setup && make _search-nvidia")

.PHONY: search-metal
search-metal:
	@$(MAKE) --no-print-directory _search-preflight BACKEND=metal
	$(call scrubbed_run,$(DOCKER_RUN) sh -c "make _setup && make _search-metal")

.PHONY: search-cpu
search-cpu:
	@$(MAKE) --no-print-directory _search-preflight BACKEND=cpu
	$(call scrubbed_run,$(DOCKER_RUN) sh -c "make _setup && make _search-cpu")

.PHONY: search-amd
search-amd:
	@$(MAKE) --no-print-directory _search-preflight BACKEND=amd
	$(call scrubbed_run,$(DOCKER_RUN) sh -c "make _setup && make _search-amd")

.PHONY: search
search:
	@$(MAKE) --no-print-directory _search-preflight BACKEND=nvidia
	$(call scrubbed_run,$(DOCKER_RUN) sh -c "make _setup && make _search")

# Every search leg runs this FIRST (issue #357). A leg whose Firecrawl key is missing
# or empty used to run anyway: the agent could not authenticate, spent its turns
# hunting for the key, and wrote `export FIRECRAWL_API_KEY=<what to put here>` into an
# open log — a public-log placeholder one paste away from a real value (#355). So the
# leg checks the credential it needs and the backend it reaches BEFORE the agent
# starts: `require_env.py` fails loudly on a missing/empty name (never printing a
# value), then the EXISTING `search-smoke` proves the key is accepted and the mirror
# answers — one implementation, the same one `live-smoke` runs (rule 6d).
# Both credentials the leg uses are then proven in the AGENT's shell (issue #363): the
# Firecrawl key the scrape sends, and HF_TOKEN, which the leg needs to verify a model's
# Hugging Face link (an unauthenticated lookup is rate-limited, so a gated repo reads as
# missing and the leg writes the marketing name). A leg whose job stopped forwarding
# either one fails HERE, loudly and before the agent, naming the variable.
.PHONY: _search-preflight
_search-preflight: python-env-image
	@$(PYTHON_RUN) python3 scripts/require_env.py FIRECRAWL_API_KEY --why "the search legs cannot scrape lightbrd.com without it"
	@$(MAKE) --no-print-directory search-smoke BACKEND=$(BACKEND)
	@$(MAKE) --no-print-directory agent-shell-keys-check AGENT_SHELL_CHECK_KEYS="FIRECRAWL_API_KEY HF_TOKEN"

.PHONY: search-smoke
search-smoke:
	$(DOCKER_RUN) make _search-smoke

.PHONY: model-caps
model-caps:
	$(DOCKER_RUN) make _model-caps

.PHONY: hermes-smoke
hermes-smoke:
	$(DOCKER_RUN) sh -c "make _setup 1>&2 && make _hermes-smoke"

# Live pipeline smoke: real Firecrawl->lightbrd scrape for every nvidia/metal/
# cpu/amd query (`SEARCH_SMOKE_BUDGET ?= 20` per query) + a real Hermes call through
# the search alias in the BOT pipelines (never in main CI, rule 6t).
.PHONY: pipeline-smoke
pipeline-smoke: search-smoke model-caps hermes-smoke

.PHONY: correct-raw
correct-raw:
	$(DOCKER_RUN) make _correct-raw

.PHONY: fix
fix:
	$(call scrubbed_run,$(TEST_RUN) sh -c "make _setup && make _correct-raw && make _fix HERMES_FIX_REASONING=$(HERMES_FIX_REASONING) HERMES_FIX_TIMEOUT=$(HERMES_FIX_TIMEOUT) && make _merge")

.PHONY: merge
merge:
	$(DOCKER_RUN) make _merge SINCE="$(SINCE)"

# Render the README from the store WITHOUT merging raws: no `generated_utc` bump, no
# snapshot (issue #195). A template or docs change uses this, so the PR carries the
# README and nothing else — the store churn a `make merge` would add is not the change.
.PHONY: _render-readme
_render-readme:
	python3 scripts/update_trending.py --render-only

.PHONY: render-readme
render-readme:
	$(DOCKER_RUN) make _render-readme

.PHONY: merge-fetch
merge-fetch:
	$(DOCKER_RUN) sh -c "make _merge-fetch"

.PHONY: cron-install-check
cron-install-check: python-env-image ## Verify the fleet cron installation has a no-agent watchdog and a monitor-gated agent using the repo-owned C/R/M detector (issue #1270)
	$(PYTHON_RUN) python3 scripts/cron_install_check.py

.PHONY: vetted-performance
vetted-performance: python-env-image ## Read-only top measured t/s per VRAM band with vetted evidence (issue #1252)
	@$(PYTHON_RUN) python3 scripts/vetted_performance.py $(ARGS)
.PHONY: agent-hermes-smoke
agent-hermes-smoke: ## Offline smoke of the new agent image Hermes call path: pin, installer, chain request shape (issue #1273)
	python3 scripts/agent_hermes_smoke.py

.PHONY: validate
validate:
	$(TEST_RUN) make _validate

.PHONY: validate-fetch
validate-fetch:
	$(TEST_RUN) make _validate-fetch

# Owner directive (2026-12-10, issue #1922): the live-smoke job's final step was a
# REAL Firecrawl->lightbrd network scrape (`make validate-fetch --require-hits`)
# bound to an external mirror. A mirror outage (issue #1919: HTTP 410 on all 35
# queries) reddened every open PR and blocked auto-merge. This OFFLINE target
# replaces it in the live-smoke job: pure filesystem — no network, no credential,
# no --require-hits — so it can never redden a PR because of an external service.
.PHONY: verify-store-exists
verify-store-exists: ## Offline data-store existence check — live-smoke's offline stand-in for the retired network fetch (issue #1922)
	@python3 scripts/verify_store_exists.py

.PHONY: validate-data
validate-data:
	$(TEST_RUN) make _validate-data

.PHONY: validate-schema
validate-schema:
	$(TEST_RUN) make _validate-schema

.PHONY: engine-check
engine-check:
	$(DOCKER_RUN) make _engine-check

.PHONY: engine-meta-capture
engine-meta-capture: ## Capture GitHub metadata for registry engines the offline test fixture lacks
	$(DOCKER_RUN) make _engine-meta-capture

.PHONY: validate-search
validate-search:
	$(TEST_RUN) make _validate-search

.PHONY: validate-readme
validate-readme:
	$(TEST_RUN) make _validate-readme

.PHONY: engine-guide-check
engine-guide-check: ## The README engine/server guide matches the store registry and measured engines (issue #1220)
	$(TEST_RUN) python3 scripts/engine_guide_check.py

.PHONY: validate-links
validate-links:
	$(TEST_RUN) make _validate-links

.PHONY: validate-mapped
validate-mapped:
	$(TEST_RUN) make _validate-mapped

# ---- post-refresh data-gap analysis (issue #115) -----------------------------
# Every refresh asks what the acquired data still does NOT capture (system RAM
# first: the store has vram_tier/vram_min and nothing else) and files it as ONE
# issue (label data-gap-analysis) when the gap set changed vs data/gap_baseline.json.
# Report only: it never fails the data PR.
.PHONY: _data-gaps
_data-gaps:
	python3 scripts/data_gap_analysis.py

.PHONY: data-gaps
data-gaps:
	$(TEST_RUN) make _data-gaps

# HOST-side on purpose (issue #150): filing needs the `gh` CLI + the repo, and
# the test image carries neither (measured: `command -v gh` -> not found, so the
# step died with FileNotFoundError: 'gh' and the whole refresh job went red with
# the data PR skipped). The script is stdlib-only, so the runner runs it as-is.
# `data-gaps` (the report) needs no `gh` and stays in the image — hence no
# internal `_data-gap-issue` wrapper here (rule 6d: no target without a caller).
.PHONY: data-gap-issue
data-gap-issue:
	python3 scripts/data_gap_analysis.py --issue

# The filer's repair half (issue #174). `--issue` writes the baseline only when
# it FILES, so the "record the gap signature without filing" path had no target
# and no workflow: the flag was dead (rule 6d) and the ability to re-record a
# baseline lost by a rebase or a refresh PR closed without merging could not be
# exercised — so it could not be tested either. HOST-side like `data-gap-issue`
# (it writes data/gap_baseline.json as the caller, never as root through the
# container mount), and deliberately NOT in the refresh pipeline: run there it
# would set the baseline to the current gap set on every refresh and silently
# stop the analysis filing anything.
.PHONY: data-gap-baseline
data-gap-baseline:
	python3 scripts/data_gap_analysis.py --write-baseline

# The refresh run's window as a machine-readable block (issue #199): the REAL job
# timestamps read from the API (never a wall clock at PR-open time), with the marker
# line written by the shared helper (scripts/bot_markers.py, #197). The PR `aggregate`
# opens, and the data-gap issue `make data-gap-issue` files, both carry it — so an
# in-flight refresh is readable from the artifact a human actually opens.
# Host-run, like `data-gap-issue`: `gh` and the repo live on the runner, not in the
# image (issue #150).
.PHONY: refresh-run-block
refresh-run-block:
	python3 scripts/refresh_run_block.py render

# The implementation PR body is COMPOSED, never spelled in a workflow heredoc (issue
# #287): the body is what DECIDES whether the issue closes on merge (rule 6e), so its
# text belongs to a target that a test can run and that `make pr-closure` can read —
# not to a YAML block only a substring assertion could see. Both recipe lines are
# `@`-silenced: the workflow redirects this target's stdout into `pr-body.md`, so an
# echoed command line must never reach the body. Slice 3 of #712 (#1399) routed
# the keeper `*-pr-body` composers through `$(PYTHON_RUN)`; the three
# implementation/architecture composers (`pr-title`, `pr-body`,
# `architecture-pr-body`) and `refresh-pr-body` stay host-side — see the seam
# exception block above and #1411.
.PHONY: refresh-pr-body
refresh-pr-body: ## Print the REFRESH PR body: the run's window block + the contract (issue #542)
	@python3 scripts/pr_body.py --for refresh $(if $(WINDOW_FILE),--window-file "$(WINDOW_FILE)",)

.PHONY: architecture-pr-body
architecture-pr-body: python-env-image ## Print the ARCHITECTURE PR body (no closing keyword; issue #542)
	@$(PYTHON_RUN) python3 scripts/pr_body.py --for architecture --run-url "$(RUN_URL)"

.PHONY: pr-title
pr-title: python-env-image ## Print the implementation PR TITLE for ISSUE=<n> [KIND=data-gap|tech-debt] (issue #541)
	@test -n "$(ISSUE)" || { echo "Usage: make pr-title ISSUE=<n> [KIND=data-gap|tech-debt]"; exit 1; }
	@$(PYTHON_RUN) python3 scripts/pr_body.py --issue "$(ISSUE)" --title --kind "$(if $(KIND),$(KIND),data-gap)"

.PHONY: pr-body
pr-body: python-env-image ## Print the implementation PR body for ISSUE=<n> [BRANCH=<head branch>]
	@test -n "$(ISSUE)" || { echo "Usage: make pr-body ISSUE=<n> [BRANCH=<head branch>]"; exit 1; }
	@$(PYTHON_RUN) python3 scripts/pr_body.py --issue "$(ISSUE)" $(if $(BRANCH),--branch "$(BRANCH)",)

# ---- secret scan: no credential may reach the repo (issue #122) --------------
# gitleaks (MIT, the most widely adopted FOSS secret scanner) runs in ITS OWN
# container image, pinned by tag: the pipeline image has no docker inside, so the
# scanner cannot live in it. `make secret-scan` scans the working tree (staged
# files included) — run it BEFORE every push; CI runs it on every PR.
GITLEAKS_IMAGE := ghcr.io/gitleaks/gitleaks:v8.30.1@sha256:c00b6bd0aeb3071cbcb79009cb16a60dd9e0a7c60e2be9ab65d25e6bc8abbb7f
GITLEAKS_RUN := docker run --rm -v "$$PWD":/repo -w /repo $(GITLEAKS_IMAGE)

# ---- weekly container/dependency vulnerability scan (issue #715, Slice 1) ----
# One image PER scanner, each pinned to an immutable index digest (the
# tool-image seam in `scripts/action_pin_check.py` accepts `@sha256:…`), so the
# guard serves every scanner without an accumulating allowlist. `$$PWD` is
# bind-mounted at /workspace; each scanner runs against it in its own image,
# the same GITLEAKS_RUN shape above. The weekly `security-scan.yml` schedule +
# findings wiring + gate fail are Slices 2/3 of #715 — these targets are the
# pinned images the schedule will run.
TRIVY_IMAGE := ghcr.io/aquasecurity/trivy:0.76.1@sha256:790fd66d1697395d8693d1acaa1ea702406a20f109b6fc7bac8db623eca6c06c
TRIVY_RUN := docker run --rm -v "$$PWD":/workspace -w /workspace $(TRIVY_IMAGE)
CONTAINERFILE_IMAGE := ghcr.io/hadolint/hadolint:v2.12.0@sha256:30a8fd2e785ab6176eed53f74769e04f125afb2f74a6c52aef7d463583b6d45e
CONTAINERFILE_RUN := docker run --rm -v "$$PWD":/workspace -w /workspace $(CONTAINERFILE_IMAGE)
GRYPE_IMAGE := ghcr.io/anchore/grype:v0.104.2@sha256:7416f2fada8bd8f99095d955a6fed700b714b51ceb8150f838920932954b04aa
GRYPE_RUN := docker run --rm -v "$$PWD":/workspace -w /workspace $(GRYPE_IMAGE)
SYFT_IMAGE := ghcr.io/anchore/syft:v1.26.0@sha256:de078f51704a213906970b1475edd6006b8af50aa159852e125518237487b8c6
SYFT_RUN := docker run --rm -v "$$PWD":/workspace -w /workspace $(SYFT_IMAGE)

.PHONY: trivy-scan containerfile-scan grype-scan syft-sbom
trivy-scan: ## Trivy container/dependency vulnerability scan of the working tree (DIR=<scan dir>; exit 1 on a finding; run by security-scan.yml, issue #1185)
	$(TRIVY_RUN) fs --scanners vuln --quiet --no-progress --exit-code 1 $(if $(DIR),$(DIR),/workspace)

containerfile-scan: ## Containerfile/Dockerfile linter (hadolint) over the repo's Dockerfiles (exit 1 on a violation; run by security-scan.yml, issue #1185)
	$(CONTAINERFILE_RUN) /workspace/Dockerfile /workspace/Dockerfile.test /workspace/Dockerfile.python-env

grype-scan: ## Grype container/dependency vulnerability scan of the working tree (DIR=<scan dir>; exit 1 on a finding; run by security-scan.yml, issue #1185)
	$(GRYPE_RUN) dir:$(if $(DIR),$(DIR),/workspace) --quiet

syft-sbom: ## Syft software-bill-of-materials of the working tree (DIR=<scan dir>; writes the SBOM to stdout; run by security-scan.yml, issue #1185)
	@test -n "$(OUT)" || { echo "Usage: make syft-sbom OUT=<sbom.json> [DIR=<scan dir>]"; exit 1; }
	$(SYFT_RUN) dir:$(if $(DIR),$(DIR),/workspace) -o syft-json --quiet > $(OUT)

.PHONY: security-scan-self-test
security-scan-self-test: ## Prove the scanners are not a false green: a planted known-CVE fixture MUST fail trivy+grype, a clean one pass (issue #715; run by security-scan.yml, issue #1185)
	python3 scripts/security_scan_self_test.py

# The gate's file set is what git could commit (issue #836): gitleaks dir mode
# walks EVERY checked-out file and never consults .gitignore, so a local
# `make test` compiling the fixture fakes into tests/__pycache__/*.pyc used to go
# red on bytecode no commit could ever carry. The scan writes its findings as a
# JSON report; `scripts/secret_scan_report.py` is the ONE verdict — findings on
# paths git itself ignores (git check-ignore) are reported as gitignored
# artifacts, findings in committable files fail the gate.
# The report path is UNIQUE PER RUN (measured while fixing #836): a host-side
# `rm -f` immediately followed by the container creating the SAME path hits a
# stale virtiofs dentry — gitleaks FTLs "Report path is not writable: … no such
# file or directory" and the gate falsely reads BROKEN; a pause "fixes" it,
# which means the fixed name is a flaky gate. The container therefore only ever
# creates a path that never existed in the mount session; a glob sweep at the
# start clears a report left by a killed run.
.PHONY: _secret-scan
_secret-scan:
	@rm -f .secret-scan-report*.json; \
	REPORT=$$(python3 -c 'import time,os;print(".secret-scan-report-%d-%d.json" % (time.time_ns(), os.getpid()))'); \
	$(GITLEAKS_RUN) dir /repo --config /repo/.gitleaks.toml --redact --no-banner \
		--report-format json --report-path /repo/$$REPORT --exit-code 0; \
	python3 scripts/secret_scan_report.py --report $$REPORT; \
	STATUS=$$?; rm -f $$REPORT; exit $$STATUS

.PHONY: secret-scan
secret-scan:
	@$(MAKE) _secret-scan || { \
		echo "SECRET SCAN FAILED: a credential shape is present in the working tree."; \
		echo "Remove the value, rotate the key in the provider + in the GitHub secret, and only"; \
		echo "then push. Never add it to .gitleaks.toml to make the scan pass — an allowlist is"; \
		echo "for a documented PLACEHOLDER, never for a real value."; \
		exit 1; }

.PHONY: _secret-scan-history
_secret-scan-history:
	@if [ -f .git ]; then \
		echo "SECRET SCAN (history) needs a real clone: this checkout is a git worktree (.git is a file)."; \
		echo "Run it in the primary checkout or in CI."; \
		exit 1; \
	fi
	$(GITLEAKS_RUN) git /repo --config /repo/.gitleaks.toml --redact --no-banner --exit-code 1

.PHONY: secret-scan-history
secret-scan-history:
	@$(MAKE) _secret-scan-history

# Prove the scan is not a false green: a planted fake credential MUST be caught.
.PHONY: secret-scan-self-test
secret-scan-self-test:
	python3 scripts/secret_scan_self_test.py

# The no-secret-VALUE guard (issue #219): gitleaks only catches a committed
# credential VALUE; this catches the run-time leak shapes — a printed value
# (`echo "$NOUS_API_KEY"`), a value on a command line (`-e KEY=$KEY`), a
# `${{ secrets.X }}` in a `run:` block, a `set -x` beside a key read, a bare
# `env` dump, a committed credential-shaped literal. Pure python + host
# filesystem scan, so host and container agree (like `make lint`).
.PHONY: check-secret-output secret-output-report
check-secret-output: python-env-image ## CI: fail when any file prints a secret's VALUE, passes it on a command line, xtraces it, dumps the environment around it, or commits a credential-shaped literal
	$(PYTHON_RUN) python3 scripts/check_secret_output.py check
secret-output-report: python-env-image ## Show which files name a secret-shaped variable, and whether any prints it
	$(PYTHON_RUN) python3 scripts/check_secret_output.py report

# ---- agent-log redaction (issue #351) ----------------------------------------
# A bot job's agent stream must never be printed raw: it is captured to a file and
# THIS is the only thing that prints — the secret VALUES present in the environment
# are read BY NAME (the names live in scripts/check_secret_output.py, one list) and
# every spelling of each (raw, URL-encoded, base64) plus every credential SHAPE is
# replaced with `***`, and the printed part is bounded to a tail. Pure python +
# host filesystem, so a runner and a local run agree (like `make lint`).
# `make check-secret-output` refuses a workflow that captures a stream without it.
.PHONY: scrub-log
scrub-log: python-env-image ## Redact a captured agent log and print at most a bounded tail, never the raw stream (FILE=… [LOG_OUT=…] [TAIL=40])
	@test -n "$(FILE)" || { echo "scrub-log: FILE=<the captured log> is required"; exit 2; }
	@$(PYTHON_RUN) python3 scripts/scrub_log.py --in "$(FILE)" $(if $(LOG_OUT),--out "$(LOG_OUT)",) --tail $(or $(TAIL),40)

# ---- commit-authorship guard (issue #317) -----------------------------------
# The only identities on this repo are Andy Holst and Asimov Agent. Nothing read a
# commit's MESSAGE or a commit's IDENTITY: `make secret-scan` reads credential
# values, `make check-secret-output` reads run-time leak shapes, `make pr-closure`
# reads the PR body — so a `Co-authored-by: Hermes Agent <hermes@nousresearch.com>`
# trailer landed on master. The trailer is SYNTHESIZED by GitHub at squash time
# from the AUTHOR identity of a commit inside the PR (measured: 054b0c8 is authored
# `Hermes Agent <hermes@nousresearch.com>`, committed `Andy Holst`, message with NO
# trailer), so the guard reads the identity AND the message. The default range is
# `origin/master..HEAD` — the commits a PR adds; history is never rewritten. A range
# that cannot be read fails loudly (exit 2), so a shallow CI checkout can never read
# as "no commits, pass" — the validate checkout uses `fetch-depth: 0`.
.PHONY: check-commit-authorship commit-authorship-report
check-commit-authorship: ## CI: fail when a commit's author/committer identity or a crediting trailer is not an allowed one (issue #317)
	python3 scripts/check_commit_authorship.py check
commit-authorship-report: ## Show every commit in the range with its author, committer and subject
	python3 scripts/check_commit_authorship.py report

# ---- fix-loop self-archive guard (issue #812; container-routed since #1495) --
# `scripts/fix_loop.sh` runs these two around every Hermes round. A round once ran
# `make openspec-archive` on its OWN change: the tree landed with the change moved
# into openspec/changes/archive/ while the PR was still open — green on every gate,
# and blind to `make openspec-archive-check` (#779), which reads the ACTIVE changes.
# `self-archive-snapshot` records the changes active after the loop's base merge
# (a merge may legitimately archive; a round may not); `self-archive-guard` refuses
# (and, with SELF_ARCHIVE_RESTORE=1, restores) a baseline-active change that vanished
# from the tree mid-run. Git-only: it reads the tree the loop is repairing.
# #712 Slice 4b (#1495) routes both through $(PYTHON_RUN) with the git-common-dir
# mount and the fix-loop baseline env/path forwarding added to that seam, keeping
# each recipe a PURE `python3 scripts/…` command.
.PHONY: self-archive-snapshot self-archive-guard
self-archive-snapshot: python-env-image ## Record the OpenSpec changes active now as the fix loop's baseline (SELF_ARCHIVE_BASELINE)
	$(PYTHON_RUN) python3 scripts/self_archive_guard.py snapshot
self-archive-guard: python-env-image ## Fail when a change active at the baseline is gone from the tree (issue #812); SELF_ARCHIVE_RESTORE=1 restores it first
	$(PYTHON_RUN) python3 scripts/self_archive_guard.py check

# ---- fleet model chain: ONE source, rendered lane configs, a gate (issue #1140) --
# `agents/model_chain.json` is the ONE definition of the model chain every Hermes fleet
# lane runs on: the free primary FIRST, the free fallbacks in list order, the credential-less
# local_fallback tier after the free steps (issue #1192), the pinned paid model LAST as the
# last resort. `agent-profile-model-render` renders each lane's Hermes
# profile config from it (the author-side mutation target, like `lint-fix`);
# `agent-model-chain-check` is bundled into `make lint`, so `qa-validate`'s `validate` job
# and `scripts/fix_loop.sh` both run it: it refuses a lane config that drifted from the
# chain, a chain that lost its primary/fallback/local/last-resort shape, a last resort that is
# not the Makefile's $(HERMES_MODEL) under $(HERMES_ALIAS), and any credential VALUE —
# every remote entry names `key_env` only, the local tier names none (rule 3e).
.PHONY: _agent-profile-model-render agent-profile-model-render
_agent-profile-model-render:
	python3 scripts/agent_model_chain.py --write

agent-profile-model-render: ## Render every fleet lane's Hermes profile config from agents/model_chain.json (issue #1140)
	@$(MAKE) --no-print-directory _agent-profile-model-render

.PHONY: _agent-model-chain-check agent-model-chain-check _agent-model-chain-report
_agent-model-chain-check:
	python3 scripts/agent_model_chain.py --check
_agent-model-chain-report:
	python3 scripts/agent_model_chain.py --report

agent-model-chain-check: ## Fail when a lane config drifted from the chain, the chain lost its shape, or a credential value appeared (issue #1140)
	@$(MAKE) --no-print-directory _agent-model-chain-check

agent-model-chain-report: ## Print the fleet model chain in the order it is used (issue #1140)
	@$(MAKE) --no-print-directory _agent-model-chain-report

# `agent-profile-model-render` renders the chain into the REPOSITORY (issue #1140). Issue #1142
# measured the half nobody built: no target copied a rendered lane config into the Hermes profile
# home that actually runs the lane, so `~/.hermes/profiles/tll-*/config.yaml` carried a different
# provider/model than the chain the gate enforces ("green in the repo, wrong on the machine").
# `agent-profile-provision` is that seam: it copies `agents/tll-<lane>/config.yaml` into
# `<profiles-home>/tll-<lane>/config.yaml`, keeps whatever was there as a
# `config.yaml.bak-<UTC>` backup (rule 3b: a stored file is never destroyed), REFUSES a lane whose
# config drifted from the chain (a live home must never receive what `agent-model-chain-check`
# would red), and REFUSES with exit 2 — naming the variable — when a `key_env` the chain names is
# absent (`scripts/require_env.py`, issue #357), because a keyless lane fails inside a model call
# instead of at a gate (rule 3e). Lanes and bytes come from `agent_model_chain` (rule 6d), never a
# second renderer or a hand-kept lane list. qa-validate's `live-smoke` job runs it against a runner
# temp home so the seam is executed by the pipeline, never only by a human (rule 6m).
# Issue #1192 widens it: PROFILE=<name>[,<name>…] merges the rendered chain into NON-lane homes
# (only `model:`/`model_aliases:`/`fallback_providers:` replaced, every other block kept
# byte-for-byte), and `default` names the Hermes home's own config.yaml beside the profiles root.
LANE ?=
ALL ?=
PROFILE ?=
CHECK ?=
PROFILES_HOME ?=
comma := ,
PROVISION_ARGS := $(if $(LANE),--lane $(LANE),)$(if $(ALL), --all,)$(if $(PROFILE), $(foreach p,$(subst $(comma), ,$(PROFILE)),--profile $(p)),)$(if $(CHECK), --check,)$(if $(PROFILES_HOME), --profiles-home $(PROFILES_HOME),)

.PHONY: _agent-profile-provision agent-profile-provision
_agent-profile-provision:
	python3 scripts/agent_profile_provision.py$(if $(PROVISION_ARGS), $(PROVISION_ARGS),)

agent-profile-provision: ## Copy a fleet lane's rendered chain config into its Hermes profile home (backup kept); refuses without the credential the chain names; CHECK=1 reports host drift read-only (issues #1142/#1204)
	@$(MAKE) --no-print-directory _agent-profile-provision

# ---- fleet: the local tier's id reaches the host's AUXILIARY blocks (issue #1198) ----
# provision owns model/model_aliases/fallback_providers; custom_providers[strata] and the moa
# presets ALSO name the local model, and the chain's local_fallback id must reach them too.
# No credential: the seam writes only credential-less local-tier references (rule 3e).
AUX_SYNC_ARGS := $(if $(PROFILE), $(foreach p,$(subst $(comma), ,$(PROFILE)),--profile $(p)),)$(if $(ALL_PROFILES), --all-profiles,)$(if $(CHECK), --check,)$(if $(DRY_RUN), --dry-run,)$(if $(PROFILES_HOME), --profiles-home $(PROFILES_HOME),)

.PHONY: _agent-aux-local-sync agent-aux-local-sync
_agent-aux-local-sync:
	python3 scripts/agent_aux_local_sync.py$(if $(AUX_SYNC_ARGS), $(AUX_SYNC_ARGS),)

agent-aux-local-sync: ## Sync the chain's local-tier model id into custom_providers[strata] + moa presets (PROFILE=<name>[,...] incl. `default`, or ALL_PROFILES=1; CHECK=1 reports drift; backup kept; issue #1198)
	@$(MAKE) --no-print-directory _agent-aux-local-sync
# ---- weekly free-tier refresh: the chain's free models are a LIVE truth (issue #1195) ----
# The free set moves between reads (413 -> 415 models in two days while `:free` stayed at 5),
# and a remembered list silently rots. `free-model-refresh` re-reads GET <chain.base_url>/models
# with the credential by NAME, updates ONLY the free steps of agents/model_chain.json (survivors
# keep order/aliases, new ids append, retired ids drop, contexts follow the read), NEVER touches
# the local_fallback tier or the paid pin, and writes nothing when the set is unchanged. It rides
# refresh-bot's Wednesday cron as a deterministic job (rule 6t: the ONLY scheduled pipeline) and
# lands any change through the shared `keeper-pr` seam — never a direct push, never a model call.
.PHONY: _free-model-refresh free-model-refresh _free-model-refresh-pr-body free-model-refresh-pr-body
_free-model-refresh:
	python3 scripts/free_model_refresh.py --write

free-model-refresh: ## Refresh the chain's free tier from the live Nous catalogue; a no-op when unchanged (issue #1195)
	@$(MAKE) --no-print-directory _free-model-refresh

_free-model-refresh-pr-body:
	RUN_URL="$(RUN_URL)" python3 scripts/free_model_refresh.py --pr-body

free-model-refresh-pr-body: ## Print the free-model-refresh keeper PR body — no closing keyword, it records the read (RUN_URL=…; issue #1195)
	@$(MAKE) --no-print-directory _free-model-refresh-pr-body RUN_URL="$(RUN_URL)"

# ---- daily wiki/doc freshness checker (issue #1773, rule 6t)
# The check is OFFLINE and deterministic: truth is derived from data/models.json
# (canonical model names + generated_utc), the generated README render, and the
# ARCHITECTURE.md inventory block — no network, no model call, no doc mutation.
# A RED --check means a false claim must be UPDATED or an obsolete doc ARCHIVED;
# --apply prints the keeper PR body a human reviews and writes NO doc. Both run
# through the ONE python-env seam (no bare host interpreter) and are driven by a
# single job on refresh-bot's existing cadence — rule 6t admits no new schedule.
.PHONY: _wiki-maintenance wiki-maintenance _wiki-maintenance-check wiki-maintenance-check
_wiki-maintenance:
	$(PYTHON_RUN) python3 scripts/wiki_maintenance.py --apply

wiki-maintenance: python-env-image ## Print the wiki-maintenance keeper PR body — never edits a doc (issue #1773)
	@$(MAKE) --no-print-directory _wiki-maintenance

_wiki-maintenance-check:
	$(PYTHON_RUN) python3 scripts/wiki_maintenance.py --check

wiki-maintenance-check: python-env-image ## Fail when a wiki/doc claim is stale or a doc is obsolete (issue #1773)
	@$(MAKE) --no-print-directory _wiki-maintenance-check

# ---- the chain's LOCAL tier: a capped live probe + an offline staleness check (issue #1352)
# The `local_fallback` tier (issue #1192) is the owner's own box. When it goes silent a lane
# blocks until its own client timeout before the paid last resort, and NO gate sees it:
# `agent-model-chain-check` is a static shape/render gate and was green through both states
# (measured, issue #1194). `local-endpoint-probe` is the live half (host-run, capped): it reads
# the tier's OWN endpoint/model from the ONE chain, POSTs a one-token chat completion, and
# records the result in `agents/model_chain.json`'s `measured.local` (`last_probe` + an additive
# `probe_history`). `local-endpoint-probe-check` is the offline half, bundled into `make lint`:
# it refuses a missing record or one that did not follow the chain, and REPORTS staleness
# loudly WITHOUT touching the endpoint — so auto-merge never depends on a host box (rule 6t:
# no model call, no network gate). The watcher runs the live half on its H-tick and lands the
# record through `make keeper-pr` when the recorded state changes (ok<->down) or at least daily.
LOCAL_PROBE_TIMEOUT_SECONDS ?= 20
LOCAL_PROBE_MAX_AGE_HOURS ?= 24
LOCAL_PROBE_HISTORY_MAX ?= 50

.PHONY: _local-endpoint-probe local-endpoint-probe _local-endpoint-probe-check local-endpoint-probe-check
_local-endpoint-probe:
	python3 scripts/local_endpoint_probe.py --probe --timeout $(LOCAL_PROBE_TIMEOUT_SECONDS) --history-max $(LOCAL_PROBE_HISTORY_MAX)

local-endpoint-probe: ## Probe the chain's local tier endpoint and record it (capped, host-run; issue #1352)
	@$(MAKE) --no-print-directory _local-endpoint-probe

_local-endpoint-probe-check:
	python3 scripts/local_endpoint_probe.py --check --max-age-hours $(LOCAL_PROBE_MAX_AGE_HOURS)

local-endpoint-probe-check: ## Offline: the recorded local-tier probe exists, follows the chain, and reports staleness (issue #1352)
	@$(MAKE) --no-print-directory _local-endpoint-probe-check


# ---- fleet lifecycle / fetched-base divergence gate (issue #1209) -----------
# The issue thread is the ONE shared board. After fetching upstream master, every
# host proves its lane bytes and the AGENTS.md lifecycle rules still match that
# FETCHED base before taking an issue. BASE defaults to origin/master; CI passes
# BASE=HEAD with PROFILES_HOME=agents (the repo tree), which exercises the same
# seam without needing a host profile home.
FLEET_SYNC_ARGS := $(if $(BASE),--base $(BASE),--base origin/master)$(if $(PROFILES_HOME), --profiles-home $(PROFILES_HOME),)$(if $(EXPECT_REF), --expect-ref $(EXPECT_REF),)

.PHONY: _fleet-host-sync-check fleet-host-sync-check
_fleet-host-sync-check:
	python3 scripts/fleet_host_sync_check.py$(if $(FLEET_SYNC_ARGS), $(FLEET_SYNC_ARGS),)

fleet-host-sync-check: ## Refuse a host fleet whose lane bytes / AGENTS.md lifecycle rules drift from the fetched base (BASE=origin/master, PROFILES_HOME=..., issue #1209)
	@$(MAKE) --no-print-directory _fleet-host-sync-check

# ---- fleet mirror reconciliation (issue #1464) ------------------------------
# The sync check REFUSES divergence but names no direction. This seam reuses its comparison
# inputs (ONE definition of which files, against which base -- rule 6d) and adds classify +
# lossless union + backup-first write. Default destination is the HOST profile home (the M:
# wake refresh); DEST=<worktree> lands the same computed union under agents/<lane>/<rel> for
# the reviewed PR. Report-only by default; WRITE=1 writes. `config.yaml` is out of scope
# (#1198/#1204 -- agent-profile-provision owns it).
FLEET_RECONCILE_ARGS := $(if $(BASE),--base $(BASE),--base origin/master)$(if $(PROFILES_HOME), --profiles-home $(PROFILES_HOME),)$(if $(ROOT), --root $(ROOT),)$(if $(DEST), --dest $(DEST),)$(if $(WRITE), --write,)$(if $(EXPECT_REF), --expect-ref $(EXPECT_REF),)$(if $(ATTESTED), --attended-signoff,)$(if $(RULEBOOK), --rulebook $(RULEBOOK),)

.PHONY: _fleet-host-reconcile fleet-host-reconcile
_fleet-host-reconcile:
	python3 scripts/fleet_host_reconcile.py$(if $(FLEET_RECONCILE_ARGS), $(FLEET_RECONCILE_ARGS),)

fleet-host-reconcile: ## Classify a divergent fleet mirror + host rulebook and land the lossless union (BASE=origin/master, PROFILES_HOME=..., DEST=..., WRITE=1, ATTESTED=1 for protected rule 3c writes, RULEBOOK=..., EXPECT_REF=..., issue #1464/#1860)
	@$(MAKE) --no-print-directory _fleet-host-reconcile

.PHONY: _watch-monitor watch-monitor
WATCH_MONITOR_ARGS := $(if $(REPO),--repo $(REPO),)$(if $(STATE),--state $(STATE),)$(if $(GH),--gh $(GH),)$(if $(CHECK),--check,)
WATCH_HEARTBEAT_SECONDS ?= 0

_watch-monitor:
	python3 scripts/watch_monitor.py --heartbeat-seconds $(WATCH_HEARTBEAT_SECONDS)$(if $(WATCH_MONITOR_ARGS), $(WATCH_MONITOR_ARGS),)

watch-monitor: ## Deterministic C/R/M/H change detector for the fleet watcher (`CHECK=1` for the offline CI contract, issues #1266/#1282)
	@$(MAKE) --no-print-directory _watch-monitor

.PHONY: _stale-claim-sweep stale-claim-sweep
STALE_CLAIM_SWEEP_ARGS := $(if $(REPO),--repo $(REPO),)$(if $(GH),--gh $(GH),)$(if $(LIMIT),--limit $(LIMIT),)$(if $(CHECK),--check,)
# The grace pairs (`#1265` §2a / Child 2), pinned in `scripts/stale_claim_sweep.py` and overridable
# HERE so the owner can tune them without a code change; `--check` refuses any value below the
# floors the module also pins. Seconds: 90/180 min silent, doubled to 180/360 when run-bearing.
STALE_CLAIM_STALE_SECONDS ?= 5400
STALE_CLAIM_RELEASE_SECONDS ?= 10800
STALE_CLAIM_LIVE_STALE_SECONDS ?= 10800
STALE_CLAIM_LIVE_RELEASE_SECONDS ?= 21600

_stale-claim-sweep:
	python3 scripts/stale_claim_sweep.py --stale-after $(STALE_CLAIM_STALE_SECONDS) --release-after $(STALE_CLAIM_RELEASE_SECONDS) --live-stale-after $(STALE_CLAIM_LIVE_STALE_SECONDS) --live-release-after $(STALE_CLAIM_LIVE_RELEASE_SECONDS)$(if $(STALE_CLAIM_SWEEP_ARGS), $(STALE_CLAIM_SWEEP_ARGS),)

stale-claim-sweep: ## Report-only stale working-claim sweep over open issue threads (`S:<issue>:<claim-id>:<verdict>` lines; `CHECK=1` is the offline CI contract, issue #1610 / #1626 / #1265 Child 1-2)
	@$(MAKE) --no-print-directory _stale-claim-sweep

# ---- the dispatch guard: refuse a stale target, bound lane concurrency (#1416) --
# The owner directive (measured on asimov@mac 2026-11-23: 7 concurrent tll-implementer
# lanes, load 7.08, one 95-min lane on an issue that was already CLOSED): nothing
# refused a dispatch whose target was already closed/merged and nothing bounded how
# many lanes run. `scripts/dispatch_guard.py` is the ONE implementation of both rules;
# this target is how a planner or watcher consults it BEFORE spawning a lane.
#
# ISSUE=<n>       the issue a lane is about to start (required)
# REGISTRY=<path> the caller-owned active-lane registry, OUTSIDE the repository
#                 (default ~/.hermes/active-lanes.json; the guard refuses a path that
#                 resolves inside the repo). An absent file counts 0.
# CEILING=<n>     the ONE concurrency ceiling (default 3 = ACTIVE_LANE_CEILING)
# REPO=<o/n>      owner/name read live through gh (default andyholst/trending-local-llms)
# FROM_FILE=<p>   a recorded issue/PR payload instead of gh (offline; tests use it)
# COMMENTS_FILE=<p>  a recorded ISSUE-THREAD payload instead of reading the comments live
#                 (offline; tests use it). Live mode reads them through `gh api`.
# MACHINE=<user@host>  the caller's machine id; default derives it from the host
#                 (`TLL_MACHINE` in the environment overrides). The cross-host check
#                 refuses only a DIFFERENT named host (#1569).
# CLAIMS="<p1> <p2>"  repo-relative paths this dispatch will touch (space-separated);
#                 refuses when an ACTIVE registry lane already claims an overlapping path
#                 (issue #1458). The script's own flag is repeatable `--claim <path>`;
#                 GNU make rejects a literal `--claim` after the target, so make callers
#                 pass CLAIMS=. No CLAIMS = the pre-#1458 check only.
# JSON=1           print the verdict as JSON
#
# Exit 0 = allow · 1 = refuse (closed issue / merged bound PR / over the ceiling /
# a path an ACTIVE lane claims / a NEWER ACTIVE working-claim held by another host)
# · 2 = undecidable (no registry, unreadable registry, unreadable GitHub state).
.PHONY: dispatch-check
# A VERDICT the caller ACTS on: `make dispatch-check` exits NON-ZERO when the guard
# refuses — a closed issue, a merged bound PR, an active-lane count above the ceiling, a
# path an ACTIVE lane already claims, or another host's newer ACTIVE working-claim on the
# issue thread — and prints WHY (`REFUSE` + each reason, plus `active_lanes=N/ceiling`).
# Exit 0 = allowed. Exit 2 = the guard could not decide at all (no registry, an
# unreadable one, an unreadable GitHub state): that is a defect in the invocation, not a
# verdict, and it stays distinct from a refusal so a planner never reads "undecidable" as
# "refused".
dispatch-check: ## Refuse a dispatch onto a CLOSED issue or one whose bound PR is MERGED, above the active-lane ceiling, onto a path an ACTIVE lane already claims, or onto an issue ANOTHER host's newer ACTIVE working-claim holds — exit non-zero with the reason (ISSUE=, REGISTRY=, CEILING=3, REPO=, FROM_FILE=, COMMENTS_FILE=, MACHINE=user@host, CLAIMS="p1 p2", JSON=1; issues #1416/#1458/#1569)
	@test -n "$(ISSUE)" || { echo "Usage: make dispatch-check ISSUE=<n> [REGISTRY=<path>] [CEILING=<n>] [REPO=<owner/name>] [FROM_FILE=<recorded.json>] [COMMENTS_FILE=<thread.json>] [MACHINE=<user@host>] [CLAIMS=\"p1 p2\"] [JSON=1]"; exit 2; }
	@out=$$(python3 scripts/dispatch_guard.py --issue "$(ISSUE)" \
		--registry "$(if $(REGISTRY),$(REGISTRY),$(or $(TLL_ACTIVE_LANES),$(HOME)/.hermes/active-lanes.json))" \
		--ceiling "$(if $(CEILING),$(CEILING),3)" \
		$(foreach c,$(CLAIMS),--claim "$(c)" ) \
		$(if $(MACHINE),--machine "$(MACHINE)",) \
		$(if $(COMMENTS_FILE),--comments-file "$(COMMENTS_FILE)",) \
		$(if $(REPO),--repo "$(REPO)",) \
		$(if $(FROM_FILE),--from-file "$(FROM_FILE)",) \
		$(if $(JSON),--json,) 2>&1); rc=$$?; printf '%s\n' "$$out"; \
	case $$rc in 0) exit 0;; 1) exit 1;; *) echo "[dispatch-check] rc=$$rc (undecidable — no registry, an unreadable one, or an unreadable GitHub state)" >&2; exit $$rc;; esac

# ---- issue-bot: implement ONE filed data-gap issue (issue #113) --------------
# The issue's title + body are written to issue.md at the repo root by
# `.github/workflows/issue-bot.yml`; the agent reads it FIRST and implements
# exactly that issue, additive only, with everything wired to a make target.
.PHONY: _implement-issue
_implement-issue:
	hermes -z "Follow the preloaded skill issue-implement. Parameters: issue=#$(ISSUE); input=issue.md at the repo root; base=the freshly fetched origin/master that make base-check proved. Write triage.md first, then the change and its analysis at findings/<issue>.md (one file per issue; the shared root findings.md was the sibling-conflict seam removed in #1493). Do not push, do not merge, do not touch master." \
		-m $(HERMES_ALIAS) --reasoning $(HERMES_FIX_REASONING) $(HERMES_NONINTERACTIVE) -s issue-implement,bot-unattended

# The implementer's stream is redacted LIVE, inside the target (issue #629): the
# workflow used to capture `make implement-issue > implement.log` and scrub it only
# AFTER the agent ended, so the step printed nothing while the agent ran and the
# raw log lived in the runner's workspace the whole time. `scrubbed_run` (#591)
# masks each line before it reaches the console and writes both captures itself.
.PHONY: implement-issue
implement-issue:
	# `_setup` MUST run in the SAME container as the hermes call, exactly like
	# every other public hermes target (`search-*`, `fix`, `hermes-smoke`): it is
	# what writes `model.aliases.nous-deepseek.*` into that container's
	# ~/.hermes/config.yaml. Without it Hermes starts with NO alias and
	# auto-routes to whatever provider key is in the env — measured on the first
	# issue-bot run (#124, run 38502619350): `HF_TOKEN` -> Hugging Face ->
	# `HTTP 403 ... does not have sufficient permissions to call Inference Providers`.
	#
	# This leg (and review-issue, review-issue-window, fix) runs in the TEST image
	# ($(TEST_RUN)), which layers requirements-test.txt (markdown-it-py, tabulate,
	# pyyaml) onto the base — the leg must SELF-VERIFY its own change against the
	# canonical suite, and `make test`/`make validate`/`python3 scripts/run_tests.sh`
	# red `test_amd_backend.py` on a base python without markdown-it-py while CI
	# runs those gates in the TEST image (issue #833, measured on run 43110467252).
	$(call scrubbed_run,$(TEST_RUN) sh -c "make _setup && make _implement-issue")
# Log names the run artifact uploads; the seam writes both captures (issue #629).
implement-issue: HERMES_LOG := implement.log
implement-issue: HERMES_LOG_SCRUBBED := implement.scrubbed.log

# ---- the implementer's queue + the issue reviewer (issue #179) ----------------
# TWO bots share ONE queue of `data-gap-analysis` issues: `issue-bot` implements
# one per dispatched run (oldest first; the owner directive 2026-11-15, issue #1029,
# left `refresh-bot.yml` the only pipeline with a cron), the issue reviewer refines
# the ones nobody has
# started. They must never write the same issue at once, so the reviewer keeps a
# quiet window around an implementer start — REVIEW_GAP_HOURS before the sweep
# reaches the issue and the same gap after it started. ONE constant, read by both
# bots through ONE queue implementation (scripts/issue_queue.py, rule 6d):
# `issue-bot`'s pick runs `make issue-queue` instead of keeping its own copy of
# the rule in shell.
REVIEW_GAP_HOURS := 3

.PHONY: issue-queue
issue-queue: ## Print the implementer's queue (oldest first) with each issue's window and its reviewer verdict hold
	python3 scripts/issue_queue.py --gap-hours $(REVIEW_GAP_HOURS)

# The ONE line a sweep reads (issues #547/#548). The workflow used to re-derive its pick
# from `make issue-queue`'s row with a `sed` expression of its own, so the producer and
# the reader were two implementations of one contract and only one had a test against
# the real output. Here the producer names its own value: `issue=<n>`, or `issue=` when
# nothing is takeable. No slicing, no second parser in YAML.
.PHONY: issue-pick
issue-pick: ## Print the ONE key=value line a sweep reads (`issue=<n>` or `issue=`; issues #547/#548)
	@python3 scripts/issue_queue.py --pick --gap-hours $(REVIEW_GAP_HOURS) $(if $(RUN),--run $(RUN),)

# The reviewer's VERDICT is a hold, not advice (issue #200): while a verdict label
# (`needs-refinement`, and the obsolete/duplicate/already-fixed family) is FRESH —
# younger than VERDICT_TTL_HOURS, measured from the reviewer's newest marker
# comment, because a label carries no timestamp — the sweep takes another issue,
# and this target says so ON the held issue (one comment per review round). A
# comment, never a label: the verdict belongs to the reviewer or a human.
issue-skip-note: ## Say on the held issue why the sweep skipped it (one comment per review round)
	python3 scripts/issue_queue.py --skip-note --gap-hours $(REVIEW_GAP_HOURS)

# The implementer's TRIAGE verdict, applied DETERMINISTICALLY (issue #210): the
# implementer reads the whole thread and writes triage.md; this is the only thing
# that acts on it — `implement` does nothing (the run continues to its PR),
# `refine` posts ONE restatement + `agent:refined`, `close` posts the reason with
# its cited EVIDENCE, closes the issue and applies `agent:closed`. A close with no
# EVIDENCE, a refine with no restatement, and an unknown verdict all exit 2.
# The sweep skips a decided issue through the SHARED queue rule (#210), never a
# second copy in shell.
issue-state: ## Print the issue's state: exit 0 = open, 4 = closed, 2 = unreadable (ISSUE=<n>, REPO=) (issue #520)
	python3 scripts/issue_verdict.py --state --issue "$(ISSUE)" $(if $(REPO),--repo "$(REPO)",)

issue-verdict: ## Apply the implementer's TRIAGE verdict from triage.md (ISSUE=<n>, TRIAGE_FILE=<path>)
	@python3 scripts/issue_verdict.py $(if $(ISSUE),--issue $(ISSUE),) $(if $(TRIAGE_FILE),--file $(TRIAGE_FILE),)

# The sweep's OWN outcome on a run that died before its verdict. The `implement` job speaks on
# the issue it picked only from a step that OWNS a comment (the verdict step, or the outcome
# comment gated on `verdict == implement`), so a run that started and then died (a resolver that
# could not read the issue, a refused base/image/smoke step, an agent that wrote no triage.md)
# posted the start marker and NOTHING ELSE: the issue kept showing an implementer in flight, and
# the queue lost that hour with no artifact on the queue item itself. The DECISION lives in
# scripts/sweep_outcome.py (rule 6d) — and it refuses one comment per run, deduped on the run id,
# so a re-run of the same run writes nothing. Every empty argument is TOLERATED (rule #487: an
# empty value forwarded into an int() crashed a whole sweep before it read a PR).
issue-outcome: ## Say on the picked issue that the sweep died before its verdict (ISSUE=<n>, REPO=, RUN_ID=, RUN_URL=, BRANCH=, STAGES=, VERDICT=, CLOSED=1)
	@python3 scripts/sweep_outcome.py --issue "$(ISSUE)" \
		$(if $(REPO),--repo "$(REPO)",) \
		$(if $(RUN_ID),--run-id "$(RUN_ID)",) \
		$(if $(RUN_URL),--run-url "$(RUN_URL)",) \
		$(if $(BRANCH),--branch "$(BRANCH)",) \
		$(if $(STAGES),--stages "$(STAGES)",) \
		$(if $(VERDICT),--verdict "$(VERDICT)",) \
		$(if $(CLOSED),--closed,) \
		--post

# The implementer's INPUT (issue #210): the WHOLE thread — title, body, every
# comment oldest-first with author and ISO8601Z, then the decision instruction the
# verdict answers. The reviewer was already told to read the whole thread; the
# implementer read only the body, so an issue whose fifth comment narrowed the
# request was implemented wrongly.
issue-thread: ## Print an issue's whole thread for the implementer (ISSUE=<n>, REPO=<owner/name>)
	@python3 scripts/issue_thread.py $(if $(ISSUE),--issue $(ISSUE),) $(if $(REPO),--repo $(REPO),)

# The queued-run alarm (issue #252): a job whose runner label matches nothing does not fail —
# it stays `queued` forever, so the run never concludes and every PR's checks sit at "pending".
# The DECISION lives in scripts/queued_run_alarm.py (rule 6d); the workflow calls this target.
# Exit 1 when a job is stuck, so the dispatched run goes red (issue #1029 retired this
# pipeline's cron).
.PHONY: _freshness-alarm
_freshness-alarm:
	python3 scripts/freshness_alarm.py $(if $(REPO),--repo "$(REPO)",) $(if $(MAX_AGE_HOURS),--max-age-hours $(MAX_AGE_HOURS),)

.PHONY: freshness-alarm
freshness-alarm: ## Fail when the newest refresh snapshot is older than MAX_AGE_HOURS (issue #452)
	@$(MAKE) --no-print-directory _freshness-alarm

.PHONY: _bot-health
_bot-health:
	python3 scripts/bot_health.py $(if $(REPO),--repo "$(REPO)",) $(if $(LIMIT),--limit $(LIMIT),)

.PHONY: bot-health
bot-health: ## Fail when a cron or dispatch-only pipeline's own runs are all red (issues #488/#1186)
	@$(MAKE) --no-print-directory _bot-health

# The owed-row ledger (issue #523): open issues carry `owed-row` markers naming the AGENTS.md
# §/row they are owed; this reads the ledger and reports each row as LANDED (with its
# AGENTS.md line) or OUTSTANDING, so a covered issue is closed on evidence, not on re-reading a
# thread. Host-side like the other gh-bound verifiers (it reads live issue state with the
# runner's gh); the DECISION lives in scripts/owed_rows_check.py (rule 6d). Exit 0 = a report
# was produced (a landed or outstanding row is news, not a failure); exit 2 = the ledger could
# not be read or a marker is malformed. Called by queued-alarm's alarm job, never a PR gate.
.PHONY: _owed-rows-check
_owed-rows-check:
	python3 scripts/owed_rows_check.py --repo "$(REPO)" $(if $(LIMIT),--limit $(LIMIT),)

.PHONY: owed-rows-check
owed-rows-check: ## Report the owed-row ledger: open issues' owed AGENTS.md rows vs the rulebook (REPO=<owner/name>, LIMIT=300; issue #523)
	@test -n "$(REPO)" || { echo "Usage: make owed-rows-check REPO=<owner/repo> [LIMIT=300]"; exit 1; }
	@$(MAKE) --no-print-directory _owed-rows-check

# Rule 1's mechanical guard (issue #959): "never push master directly" had no
# enforcement — master had zero branch protection and direct pushes landed
# (measured 2026-11-14: e571aa3, 4c7c555). The guard reads the base branch's
# protection (live `gh api` on the host, or a recorded payload via FROM_FILE —
# the fixture seam rule 6m allows) and refuses any shape that is not the one
# admitting ONLY qa-validate's auto-merge squash: strict required contexts
# naming `validate` + `live-smoke`, enforce_admins true. Exit 1 = absent or
# relaxed (named); exit 2 = the read itself failed, never a silent clean.
# Read-only: APPLYING the protection is an owner-approved repository-settings
# act (issue #959). Run by queued-alarm's alarm job (the sweep half the
# issue names; issue #1029 made that sweep dispatch-only), never a PR gate — the check needs the owner PAT to read
# protection state, and a PR must not hold a secret it cannot read.
.PHONY: _check-branch-protection
_check-branch-protection:
	python3 scripts/check_branch_protection.py $(if $(REPO),--repo "$(REPO)",) --branch "$(if $(BRANCH),$(BRANCH),master)" $(if $(FROM_FILE),--from-file "$(FROM_FILE)",)

.PHONY: check-branch-protection
check-branch-protection: ## Guard Rule 1: the base branch must carry auto-merge-shaped branch protection (REPO=<owner/name> or FROM_FILE=<recorded.json>, BRANCH=master; issue #959)
	@test -n "$(REPO)" || test -n "$(FROM_FILE)" || { echo "Usage: make check-branch-protection REPO=<owner/repo> [BRANCH=master] [FROM_FILE=<recorded.json>]"; exit 1; }
	@$(MAKE) --no-print-directory _check-branch-protection

# Hermes pin freshness (issue #1091, rule 6k): the Makefile's `HERMES_VERSION ?=` and
# the Dockerfile's `ARG HERMES_VERSION` pin the agent version every fleet image bakes
# (issue #218 pins the two together). The check reads BOTH pins back — a silent
# disagreement is the #218 defect and refuses with exit 2 before the channel is even
# consulted — and compares the pin against the upstream release channel
# (`gh api repos/$(HERMES_CHANNEL_REPO)/releases/latest` — the channel repo is
# read from the install-pin block above, issue #1094; or a recorded payload via
# FROM_FILE — the same fixture seam as check-branch-protection): equal -> `pin=<v>
# channel=<v> OK` exit 0; channel strictly newer -> files ONE marker-deduplicated
# tech-debt issue naming the remedy (raise BOTH pins together per #218) and exits 1,
# loudly; pin ahead -> reported (AHEAD), exit 0; unreadable channel -> exit 2, never a
# silent clean. Host-side like the other gh-bound verifiers. Run by queued-alarm's
# alarm job (report-and-file), never a PR gate.
.PHONY: _hermes-pin-freshness
_hermes-pin-freshness:
	python3 scripts/hermes_pin_freshness.py --repo "$(REPO)" --channel-repo "$(HERMES_CHANNEL_REPO)" $(if $(FROM_FILE),--from-file "$(FROM_FILE)",) $(if $(DRY),--dry-run,)

.PHONY: hermes-pin-freshness
hermes-pin-freshness: ## Compare the pinned Hermes agent version against the upstream release channel (REPO=<owner/name> or FROM_FILE=<recorded.json>, DRY=1 previews; issue #1091)
	@test -n "$(REPO)" || { echo "Usage: make hermes-pin-freshness REPO=<owner/repo> [FROM_FILE=<recorded.json>] [DRY=1]"; exit 1; }
	@$(MAKE) --no-print-directory _hermes-pin-freshness

# The RECORDER half (issue #1163): `tests/fixtures/hermes_releases_latest.json` is what
# `make test`'s offline half asserts against, and nothing wrote it — a pin raise had to
# hand-copy `gh api …/releases/latest` into the fixture, the step that silently goes stale
# or wrong (a stale fixture makes the offline gate assert against a release this repository
# no longer ships). This target writes the payload the ONE `read_channel` seam READS (the
# live `gh api` stdout — never an authored document), and a failed read (no gh, no network,
# a payload with no `tag_name`/`published_at`) refuses loudly with exit 2 BEFORE any write,
# so the old fixture stays byte-identical. Host-side like the other gh-bound recorders.
.PHONY: _hermes-pin-channel-record
_hermes-pin-channel-record:
	python3 scripts/hermes_pin_freshness.py --record "$(TO)" --channel-repo "$(HERMES_CHANNEL_REPO)" $(if $(FROM_FILE),--from-file "$(FROM_FILE)",)

.PHONY: hermes-pin-channel-record
hermes-pin-channel-record: ## Write the recorded Hermes release-channel payload through the ONE seam (TO=<path>, default tests/fixtures/hermes_releases_latest.json; FROM_FILE=<recorded.json> for offline; issue #1163)
	@test -n "$(TO)" || { echo "Usage: make hermes-pin-channel-record TO=<path> [FROM_FILE=<recorded.json>]"; exit 1; }
	@$(MAKE) --no-print-directory _hermes-pin-channel-record

.PHONY: queued-alarm
sweep-alarm: ## Fail loudly when the WEEKLY issue sweep has not been DELIVERED (REPO=<owner/name>; the window is the script's weekly default unless MAX_AGE_HOURS is supplied — issue #804)
	@test -n "$(REPO)" || { echo "Usage: make sweep-alarm REPO=<owner/repo> [MAX_AGE_HOURS=<hours>]"; exit 1; }
	python3 scripts/sweep_alarm.py --repo "$(REPO)" $(if $(MAX_AGE_HOURS),--max-age-hours "$(MAX_AGE_HOURS)",)

queued-alarm: ## Report jobs stuck in `queued` far too long, and optionally comment once per affected run (REPO=<owner/name>, MINUTES=30, COMMENT=1)
	@test -n "$(REPO)" || { echo "Usage: make queued-alarm REPO=<owner/repo> [MINUTES=30] [COMMENT=1]"; exit 1; }
	python3 scripts/queued_run_alarm.py --repo "$(REPO)" --minutes "$(if $(MINUTES),$(MINUTES),30)" $(if $(COMMENT),--comment,)

# The master-alarm (issue #527): a deterministic gate in qa-validate's `validate` job goes red on
# a push to master AFTER `auto-merge`, and every repair path in this repo needs a PR — so a red
# master has no repairer and stays red until a human notices (measured: run 39625708799). This
# alarm reads the NEWEST push-to-master qa-validate run and exits 1 when it is red, so the
# dispatched alarm job goes RED in the Actions tab instead of staying quiet (issue #1029
# retired queued-alarm's cron). The DECISION lives in
# scripts/master_alarm.py (rule 6d); the KEEPER/ALARM table for every validate gate lives beside
# it. Host-side (needs gh + Makefile), called by queued-alarm's alarm job, never a PR gate.
.PHONY: _master-alarm
_master-alarm:
	python3 scripts/master_alarm.py --repo "$(REPO)" $(if $(LIMIT),--limit $(LIMIT),)

.PHONY: master-alarm
master-alarm: ## Fail when the newest push-to-master qa-validate run is red, so a broken master has a signal (REPO=<owner/name>, LIMIT=10; issue #527)
	@test -n "$(REPO)" || { echo "Usage: make master-alarm REPO=<owner/repo> [LIMIT=10]"; exit 1; }
	@$(MAKE) --no-print-directory _master-alarm

# The ghost-run alarm (issue #1115): a `pull_request` qa-validate run that COMPLETED with ZERO
# jobs — never failed, never RAN — leaves the PR at `no checks reported` with auto-merge
# UNSTABLE forever (measured on PRs #1100/#1114, runs 43839409260/43839409495/44004650575, after
# a bot push under the wrong credential identity). No alarm read pull_request runs: master-alarm
# reads pushes, queued-alarm reads queued runs, sweep-alarm reads issue-bot deliveries. The
# DECISION lives in scripts/ghost_run_alarm.py (rule 6d); host-side, called by queued-alarm's
# alarm job, never a PR gate.
.PHONY: _ghost-run-alarm
_ghost-run-alarm:
	python3 scripts/ghost_run_alarm.py --repo "$(REPO)" $(if $(WINDOW_HOURS),--window-hours $(WINDOW_HOURS),) $(if $(LIMIT),--limit $(LIMIT),)

.PHONY: ghost-run-alarm
ghost-run-alarm: ## Fail when a pull_request qa-validate run completed with zero jobs (REPO=<owner/name>, WINDOW_HOURS=168; issue #1115)
	@test -n "$(REPO)" || { echo "Usage: make ghost-run-alarm REPO=<owner/repo> [WINDOW_HOURS=168]"; exit 1; }
	@$(MAKE) --no-print-directory _ghost-run-alarm

# After a failure, KEEP TRACKING the main pipelines (issue #802). The alarms above SAY a run is
# red; this filer READS it: for every concluded-bad main-pipeline run inside the window that is
# not yet in the ledger `data/pipeline_failures.json`, it fetches the failed job's log (one
# retry), extracts a bounded error block, scrubs it through the shared redactor (rule 3f) and
# files ONE `tech-debt` issue carrying the run, the scrubbed block and the exact `make`
# reproduction command — deduped by the ledger run id and the registered `pipeline-run-failure`
# marker. The DECISION lives in scripts/pipeline_failure_issue.py (rule 6d); the fix lands as its
# OWN reviewed change (rule 6g) — this filer never fixes anything. The sweep's stamp pass (issue
# #1099) then raises `fix_pr` + `guard` onto every row whose issue a MERGED, guard-carrying fix PR
# closed, so the rule-6r raise lands through this same target instead of a manual keeper cycle.
# Host-side, called by queued-alarm's alarm job after the alarms.
.PHONY: _pipeline-failure-issue
_pipeline-failure-issue:
	python3 scripts/pipeline_failure_issue.py --repo "$(REPO)" --window-hours "$(if $(WINDOW_HOURS),$(WINDOW_HOURS),192)" $(if $(DRY),--dry,) $(if $(LEDGER),--ledger "$(LEDGER)",)

.PHONY: pipeline-failure-issue
pipeline-failure-issue: ## Diagnose each unfiled main-pipeline failure from its logs and file it as a tech-debt issue; stamp fix_pr+guard for rows a merged fix PR closed (REPO=<owner/name>, WINDOW_HOURS=192, DRY=1 previews; issues #802, #1099)
	@test -n "$(REPO)" || { echo "Usage: make pipeline-failure-issue REPO=<owner/repo> [WINDOW_HOURS=192] [DRY=1]"; exit 1; }
	@$(MAKE) --no-print-directory _pipeline-failure-issue

# The QA half of the same rule (issue #802): every ledger entry whose fix PR has landed must name
# a guard test under tests/ that `make test` collects, and an issue CLOSED with no fix PR and no
# guard is RED — closed-without-a-guard is reintroducible, which is the defect this gate exists to
# refuse. Open entries are reported, never red. Runs in qa-validate's validate job on every PR.
.PHONY: _pipeline-failure-guard-check
_pipeline-failure-guard-check:
	python3 scripts/pipeline_failure_guard_check.py $(if $(REPO),--repo "$(REPO)",) $(if $(LEDGER),--ledger "$(LEDGER)",)

.PHONY: pipeline-failure-guard-check
pipeline-failure-guard-check: ## Refuse a closed pipeline-failure issue with no fix PR + guard test (REPO=<owner/name> optional; issue #802)
	@$(MAKE) --no-print-directory _pipeline-failure-guard-check

# The ledger itself must LAND on master (the sweep runs on a checkout it never pushes to, and
# direct pushes to master are refused — rule 1). Same pattern as the architecture-bot PR: the
# filer appends to `data/pipeline_failures.json`, and this body composes the PR that commits the
# append. It implements no issue, so it carries NO closing keyword (rule 6e) — the issues it
# records are referenced, never closed by the ledger PR.
.PHONY: pipeline-failure-ledger-pr-body
pipeline-failure-ledger-pr-body: ## Print the ledger-update PR body from data/pipeline_failures.json (no closing keyword; issue #802)
	@python3 scripts/pipeline_failure_issue.py --print-pr-body $(if $(LEDGER),--ledger "$(LEDGER)",)

# The attribution half of rule 6r (issue #1053): the stamp pass raises a row only when a MERGED,
# guard-carrying fix PR CLOSED that row's issue, and the measured verdict-held rows (#826/#827/#828)
# sit outside that shape forever (rule 6j: a decided hold never expires). Without them the ledger's
# diagnosed-but-unattributed tail is invisible and a landed fix has no honest way to be recorded.
# No RUN/FIX_PR/GUARD/EVIDENCE: REPORT every such row (reads GitHub, writes nothing, exit 0).
# With all four: raise that ONE row, and the seam REFUSES (exit 2, nothing written) a claim whose PR
# is unmerged, whose guard `make test` does not collect or is not tied to that fix, whose EVIDENCE
# names nothing the fix touched, or whose row is not diagnosed. ONE implementation in
# scripts/pipeline_failure_issue.py, reached only through this target (rules 6d/6m).
.PHONY: pipeline-failure-attribute
pipeline-failure-attribute: ## Report the diagnosed ledger rows that name no fix PR, or attribute ONE on a proven attestation (REPO=<owner/name>; RUN=<run-id> FIX_PR=<merged PR#> GUARD=tests/test_<g>.py[::<test>] EVIDENCE="<path:line | make target>" to stamp; issue #1053)
	@test -n "$(REPO)" || { echo "Usage: make pipeline-failure-attribute REPO=<owner/repo> [RUN=<run-id> FIX_PR=<merged PR#> GUARD=tests/test_<g>.py[::<test>] EVIDENCE=\"<proof>\"]"; exit 1; }
	@if [ -n "$(RUN)" ]; then \
		python3 scripts/pipeline_failure_issue.py --repo "$(REPO)" --attribute --run "$(RUN)" \
			--fix-pr "$(FIX_PR)" --guard "$(GUARD)" --evidence "$(EVIDENCE)" \
			$(if $(LEDGER),--ledger "$(LEDGER)",); \
	else \
		python3 scripts/pipeline_failure_issue.py --repo "$(REPO)" --attribute-report \
			$(if $(LEDGER),--ledger "$(LEDGER)",); \
	fi

# The code-review bot (issue #253): it reads the TREE and the PIPELINES and files what is
# actually wrong. Every check in scripts/code_review.py is DETERMINISTIC (no model), so a scan
# is free and cannot invent a finding; `file` writes ONE issue per NEW finding, marker-deduped
# and capped per run. Its whole output is issues (rule 6g): it never edits code, never merges.
.PHONY: code-review-scan code-review-file
code-review-scan: ## The code-review bot's checks: tree + pipelines -> findings (REPO=<owner/name>, STATIC=1 skips the checks that read the GitHub API, JSON=1 machine output; writes nothing)
	@test -n "$(REPO)" || { echo "Usage: make code-review-scan REPO=<owner/repo> [STATIC=1] [JSON=1]"; exit 1; }
	python3 scripts/code_review.py scan --repo "$(REPO)" $(if $(STATIC),--static-only,) $(if $(JSON),--json,)
code-review-file: ## File ONE issue per NEW code-review finding, capped per run (REPO=<owner/name>, CAP= issues per run, DRY=1 previews) — never edits code, never merges
	@test -n "$(REPO)" || { echo "Usage: make code-review-file REPO=<owner/repo> [CAP=3] [DRY=1]"; exit 1; }
	python3 scripts/code_review.py file --repo "$(REPO)" --cap "$(if $(CAP),$(CAP),3)" $(if $(DRY),--dry,)

.PHONY: review-issue-pick
review-issue-pick: ## Choose the ONE issue this review run works (action=/issue=/path=)
	@python3 scripts/issue_review.py --pick --gap-hours $(REVIEW_GAP_HOURS) $(if $(RUN),--run $(RUN),)

# Every reviewer target that takes ISSUE= takes the NUMBER the pick printed. A value
# carrying diagnostics is a parse defect upstream and MUST fail here, naming it,
# instead of dying inside argparse (measured: `--finish 266 position=-1 window=open
# reason=decided:agent:refined` -> `unrecognized arguments`, run 39040689085; issue #344).
.PHONY: _review-issue-number
_review-issue-number:
	@case "$(ISSUE)" in ''|*[!0-9]*) echo "ISSUE must be the issue NUMBER the pick printed, got '$(ISSUE)' - the pick's diagnostics must never ride on the issue= line (issue #344)"; exit 2;; esac

# Open the reviewer's window BEFORE anything is written: the `review-in-progress`
# label is what `issue-bot`'s pick defers to, and (body path) one marker comment
# `<!-- issue-review: <ISO8601Z> -->` records the instant for the next run.
.PHONY: review-issue-mark
review-issue-mark: _review-issue-number ## Open the reviewer's window on ISSUE= (PATH=body|window)
	@python3 scripts/issue_review.py --mark $(ISSUE) --path $(PATH) $(if $(RUN),--run $(RUN),)

# The TOCTOU re-check, run after the mark and BEFORE the write: the implementer
# may have started while the review was being prepared, in which case the body
# must not be touched (`PATH=window` re-checks the reply path instead).
.PHONY: review-issue-guard
review-issue-guard: _review-issue-number ## Re-check that ISSUE= may still be written (PATH=body|window)
	python3 scripts/issue_review.py --guard $(ISSUE) --for $(PATH) --gap-hours $(REVIEW_GAP_HOURS) $(if $(RUN),--run $(RUN),)

.PHONY: review-issue-body-hash
review-issue-body-hash: _review-issue-number ## Print the body hash of ISSUE= (proves the window path edited nothing)
	@python3 scripts/issue_review.py --body-hash $(ISSUE)

.PHONY: review-issue-check-markers
review-issue-check-markers: _review-issue-number ## Fail when FILE= dropped an invisible marker from ISSUE='s body
	python3 scripts/issue_review.py --check-markers $(ISSUE) --file $(if $(FILE),$(FILE),issue-body.md)

.PHONY: review-issue-finish
review-issue-finish: _review-issue-number ## Close the reviewer's window on ISSUE=
	python3 scripts/issue_review.py --finish $(ISSUE)

# The reviewer's judgement, in the container like every other hermes call. The
# issue (body + comments) is written to issue.md by the workflow; the agent
# writes the REWRITTEN body to issue-body.md and its one summary comment to
# comment.md - the workflow does the `gh` write, so no token ever reaches the
# container.
.PHONY: _review-issue
_review-issue:
	hermes -z "Follow the preloaded skill issue-review on its BODY path. Parameters: issue=#$(ISSUE); input=issue.md at the repo root (body and whole thread). Write issue-body.md, comment.md and findings/<issue>.md." \
		-m $(HERMES_ALIAS) --reasoning $(HERMES_FIX_REASONING) $(HERMES_NONINTERACTIVE) -s issue-review,bot-unattended

# Live redaction inside the target, the same seam as `implement-issue` (issue #629).
.PHONY: review-issue
review-issue:
	# `_setup` in the SAME container as the hermes call, exactly like
	# `implement-issue` (#124: without the alias Hermes auto-routes to whatever
	# provider key is in the env -> HF_TOKEN -> HTTP 403).
	$(call scrubbed_run,$(TEST_RUN) sh -c "make _setup && make _review-issue")
review-issue: HERMES_LOG := review.log
review-issue: HERMES_LOG_SCRUBBED := review.scrubbed.log

# The WINDOW path: an implementer has STARTED this issue. The body is off-limits
# for REVIEW_GAP_HOURS, so the reviewer replies instead - one bounded comment
# with the reminders its review found - and files what it found as its own
# `tech-debt` issues. It writes comment.md (the reply) and findings/<issue>.md, and it
# must NOT write issue-body.md: the workflow proves the body is unchanged.
.PHONY: _review-issue-window
_review-issue-window:
	hermes -z "Follow the preloaded skill issue-review on its WINDOW path. Parameters: issue=#$(ISSUE); input=issue.md at the repo root. Write comment.md and findings/<issue>.md, never issue-body.md." \
		-m $(HERMES_ALIAS) --reasoning $(HERMES_FIX_REASONING) $(HERMES_NONINTERACTIVE) -s issue-review,bot-unattended

# Live redaction inside the target, the same seam (issue #629).
.PHONY: review-issue-window
review-issue-window:
	$(call scrubbed_run,$(TEST_RUN) sh -c "make _setup && make _review-issue-window")
review-issue-window: HERMES_LOG := review.log
review-issue-window: HERMES_LOG_SCRUBBED := review.scrubbed.log

.PHONY: test
test:
	@out="$$(mktemp)"; \
	$(TEST_RUN) make _test 2>&1 | tee "$$out"; rc=$${PIPESTATUS[0]}; \
	if ! grep -q '^\[test\] ' "$$out"; then \
		echo "[harness] FAIL: 'make test' captured NO '[test]' line from the suite (suite rc=$$rc) — the suite's stream never reached the capture; an rc over an empty capture is UNVERIFIABLE (issue #911)" >&2; \
		rm -f "$$out"; exit 1; \
	fi; \
	n_ok=$$(grep -c '^\[test\] ok ' "$$out" || true); \
	if ! grep -q '^\[harness\] suite identity:' "$$out"; then \
		echo "[harness] FAIL: 'make test' captured NO suite identity line (suite rc=$$rc) — the runner never named the uid it measured, so a green suite cannot be told from a run whose permission plants were walked through by the container's default uid (issue #1147)" >&2; \
		rm -f "$$out"; exit 1; \
	fi; \
	n_gap=$$(grep -c '^\[harness\] coverage-gap ' "$$out" || true); \
	echo "[harness] captured $$n_ok per-module trace(s), $$n_gap declared coverage-gap report(s) and the verdict line (suite rc=$$rc)" >&2; \
	rm -f "$$out"; exit $$rc

.PHONY: requirements generate-requirements
requirements:
	$(DOCKER_RUN) make _requirements

# docker wrapper -> _generate-requirements (handles all *.in files via pip-compile)
generate-requirements:
	$(DOCKER_RUN) make _generate-requirements

.PHONY: refresh
refresh:
	$(DOCKER_RUN) make _refresh

.PHONY: all
all: refresh
