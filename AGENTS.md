# AGENTS.md — Operating behavior for agents in this repo

This file defines how any agent (a coding agent, a Hermes refresh session, or
an AI maintainer) behaves when working in **trending-local-llms**. Read it
before doing anything. If a contributor reverts a change and points here, that
change violated one of these rules.

## 1. What this repo is

A living index of **open-weight LLMs** that people actually run locally,
ranked by **real X engagement** and **measured t/s per inference engine**. Every
figure is community-reported on X (actual posts, not vendor claims), with the
hardware, quant and engine it was measured on. Data spans a rolling window but
retains 30 days of history.

## 2. Hard rules (non-negotiable)

1. **Never push to `master`/`main` directly — by manual action or automation.**
   Every change lands on a **feature branch** and is merged via a **PR**. A PR
   is **auto-merged** (squash, feature branch deleted) by qa-validate's
   `auto-merge` job ONLY when `validate` AND `live-smoke` are green on the
   exact head commit; a red PR stays open for a human. No workflow may merge
   from anywhere else, use `--admin`, or push to `master`. This is **guarded,
   not promised** (issue #959): `master` carries branch protection — `strict`
   required status checks naming `validate` + `live-smoke`, and
   `enforce_admins` — so GitHub itself refuses a direct push and the squash is
   the only path in, and `make check-branch-protection`
   (`scripts/check_branch_protection.py`, run by the owner-dispatched `queued-alarm`
   sweep) fails when that protection is missing or weakened. Applying or
   restoring the setting is an owner-approved repository-settings act; no
   workflow may write it.
1b. **Never publish any GHCR artifact or write to any registry, and never run or enable
   GitHub or GitLab CI runners or workflow files — globally and ever.** This includes
   `.bak` workflows and the `publish-agent-image` seam. `AGENTS.md` and agent
   SOUL/skill files are rulebooks, never executable runners. GHCR publishing is
   globally disabled for every agent and pipeline in this repository. While the
   pipelines are disabled, the CI-dependent auto-merge and green-by-CI duties in rules
   1, 6e and 7b are suspended; only host `make` targets may be run. No automation may
   re-enable a workflow or publish an image (issue #1963).
2. **Never fabricate data.** No engagement number, like count, or t/s figure
   may be invented. It must trace to a **real X post** (via the lightbrd.com
   mirror technique in `skills/gather-data.md`) or be marked explicitly as
   `(est)` / `estimated` when it is a reasonable projection from quant size.
   This is **guarded, not promised**: `tests/test_data_gap_analysis.py`
   (`make test`) requires every filed data-gap issue body to END with its
   registered `data-gap-signature` dedup marker as a complete line — measured
   (#1002, landed PR #1003) that an unterminated body loses that marker line in
   any line-reading tool, so re-running the filer re-creates an already-filed
   gap forever. A finding is filed once, traceable, and never re-filed by
   amnesia.
3. **Never wipe history.** If a model stops trending or gets no new updates,
   it stays in the data store and the README — it just sorts **further down**.
   Only remove a model with an explicit human decision (e.g. confirmed dead
   repo / wrong model).
3b. **Additive only — never remove a key or a value.** In `data/models.json`,
   `data/raw/*.json`, `data/snapshots/*.json` and the contract files an
   existing key is never removed or renamed, and no existing value is ever
   shrunk, by any automation: keys may only be ADDED (optional — never added to
   a contract's `required`), a measurement's t/s may only be RAISED, the
   engagement counters may only GROW, and `backends` / `supported_engines` /
   `formats` may only gain members. Loss is a defect, not a simplification: a
   field the search asks for but the contract refuses (its `additionalProperties:
   false` prunes it) is dropped SILENTLY, so widening a contract additively —
   with the tests, rule 6b — is the fix, never a deletion. A genuine removal is
   a human decision; for a contract it is a new `data/*_contract.vN.json` (§6b),
   never an edit in place. Enforced by
   `scripts/validate.py::check_no_value_loss` (`make validate`,
   `make validate-data`).
3c. **An issue that changes this file's behaviour must say so.** If a filed
   issue requires AGENTS.md to change (a new stage, a new rule, a changed
   pipeline contract), the issue MUST carry a comment stating exactly which
   section changes and why, and that part of the work is review-required — a
   reviewer signs off on the AGENTS.md diff before the implementation merges.
4. **Engagement-first, t/s second.** In the "most loved" rank: models are
   ranked by 7-day X engagement (likes/comments/views/interactions), with
   highest t/s as the tie-breaker **within** a rank. Do not reorder the whole
   table purely by t/s.
5. **t/s is always per engine.** A bare "40 tok/s" with no engine is not a
   valid entry. Format: `t/s (engine, hardware/quant)`.
5b. **Every entry carries its links.** Each model row must include its Hugging
   Face link, and every engine measurement must link to the engine's repo
   (or the specific model/draft repo that produced the figure when that is
   more precise, e.g. a DFlash2 draft). No bare engine name without a link
   in the generated tables or the engine guide.
6. **Backends are equal categories, not primary/secondary.** NVIDIA (CUDA),
   AMD (ROCm), Apple (Metal), and CPU each render as a **first-class table**. A model
   measured on multiple backends appears under each with its own engine + t/s.
   The headline scope is GPU models serving **8–48 GB VRAM** (consumer/
   workstation) on NVIDIA and AMD alike; CPU and Metal tables exist alongside,
   not demoted below it. **AMD is classified by hardware, never by engine
   name**: a figure whose hardware names an AMD GPU/APU (Radeon, RX 7900 XTX,
   R9700, Strix Halo / Ryzen AI Max, ROCm, HIP …, and no NVIDIA token) is ROCm,
   whichever engine ran it (llama.cpp, Ollama, vLLM, SGLang, Strata). Vulkan is
   cross-vendor: it goes in `quant`, and Vulkan on an RTX card stays CUDA. Do
   not invent API-suffixed pseudo-engines (`llama.cpp (Vulkan)`, `vLLM (ROCm)`)
   — they split one engine's figures across names.
   Do not pull in datacenter-only multi-TB models as top-line entries.
6b. **Change the data/format/contract → update the tests, in the same change.**
   Any edit to a contract (`model_contract.json`, `search_contract.json`), a
   data format (models.json model shape, raw search-snapshot shape), the README
   template, or a validator rule MUST update the corresponding tests in the
   same commit so `make test` still passes. The contract shape lives in per-file
   helpers — `good_store()`/`store()`/`sample_store()`/`cuda_table()` — so a
   format change is a one-place edit that ripples to all assertions. When a
   requirement changes, update the fixture helper(s) plus any test that asserts
   on the changed field; never leave a test suite that only matches the old
   contract. CI runs `make test` on every pipeline, so a contract change without
   a test update goes red and must not be merged.
6c. **The pipeline is code too — test it, not just the data.** Every failure
   that reached CI so far was in the orchestration layer (a Makefile recipe, a
   reasoning budget, a token scope, an approval gate, a shell loop), which data
   tests cannot see. Any change to the `Makefile` hermes recipes, the
   `.github/workflows/*.yml` wiring, `scripts/fix_loop.sh` or the live smoke
   targets MUST keep (or extend) the guards in §8 green in the same change. A
   regression fixed without a test that FAILS on the old code is not fixed.
   Verify a new guard by running it against the old file (`git show
   origin/master:<file>`) and confirming it goes red.

6d. **No dead code — every Python entry point is wired to the Makefile.** A new
   script, subcommand or validator check MUST be reachable from a `make` target
   that CI actually runs: either **bundled** into an existing stage (a validator
   check is registered in `scripts/validate.py`'s stage map in `main()` AND that
   stage appears in a `_validate-*` recipe's `--only` list) or **added as its own
   target** following the same pattern (internal `_name` host recipe + public
   docker-wrapper target, plus the CI job that calls it). A function or script
   nothing calls is a defect, not a spare part: the validator's registrations also
   carry the stage->target mapping in a comment, and
   `tests/test_validate.py::test_every_check_is_wired_to_a_stage_and_a_makefile_target`
   fails on a `check_*` no stage registers, on a stage no `--only` list selects,
   and proves `--only <stage>` really executes the check. Every `--only` list in
   the Makefile is the contract; a check reachable only by accident (bundled into
   no list, run by nothing) fails this test.

6e. **An agent-implemented issue ends in a monitored, green, squashed PR — and
   it announces its window before it implements (issue #179).** An issue filed by
   the analysis (`data-gap-analysis`) is implemented by `issue-bot.yml`: **before
   `make implement-issue` it posts ONE start comment on the issue**
   (`<!-- issue-bot-start: <ISO8601Z> -->`, the branch and the run URL, with the
   default `github.token` — the owner PAT cannot comment), on BOTH entry paths
   (an owner `workflow_dispatch` with an issue number, or the empty-number backlog sweep —
   the former `issues: [opened]` and weekly-cron entry paths were removed by issue #1029,
   rule 6t), because the run reads the body ONCE
   at its start and the reviewer must never rewrite the text it already read. Its
   `pick` also DEFERS to a live review: an issue carrying a reviewer marker
   (`<!-- issue-review: … run=<id> -->`) younger than `REVIEW_GAP_HOURS` is
   skipped for the next candidate — the two bots partition the queue by state AND
   by time. The `review-in-progress` label the reviewer also sets is advisory
   (it is removed at the end of every run): a label carries no timestamp, so a
   label left by a cancelled run must never hold an issue for ever. The agent works on a feature branch cut from `master` with
   the tests and the AGENTS.md row in the same branch, **opens the PR**
   (`closes #<issue>`, owner PAT so CI really runs) — **ready for review, NEVER
   `--draft`**: `auto-merge` requires `pull_request.draft == false`, so a draft
   is valid, green and permanently unmergeable, and the run then reports success
   over a change no job can land (measured: an implementation parked PR #272 as a
   draft for a rule-3c review). Holding a change for review is the reviewable PR
   plus the required checks, never a draft flag (issue #276) — and its body
   **closes the issue it implements**, with ONE closing keyword bound to THAT
   issue. GitHub links a keyword to the single reference that follows it, so
   `Closes #271 and #276` closes #271 and leaves #276 open after the merge
   (measured on PR #272: the change landed, the issue stayed open, and the
   shared bot queue would have offered it again); and a PR whose branch
   implements no issue closes NONE — the refresh PR *references* its tracking
   issue (its `Closes #1` named the long-closed meta issue). A KEEPER PR — an
   archive move, an index or architecture regeneration, a ledger append — also
   implements NONE, and it references the issue whose run observed the drift:
   its branch carries the declared keeper shape `ci/keeper-<slug>[-<issue>]` so
   `make pr-closure` reads the trailing number as a REFERENCE, and a keeper that
   writes `Closes #N` is refused as the false claim (issue #872). `make pr-closure`
   refuses both shapes on every PR, so a merged PR always closes what it says it
   does (issue #284) — then it
   **monitors the pipeline that PR triggered and fixes it until every check is
   green** — one
   implementer per issue (`concurrency: issue-bot-<n>`), never a parallel run for
   the same objective. The merge is a **squash merge with a proper Conventional
   Commit message** (qa-validate's `auto-merge` job performs it once `validate`
   and `live-smoke` are green). **Before that squash, `make auto-merge-rebase`
   (`scripts/auto_merge_rebase.py`, issue #1049) is auto-merge's pre-squash gate:** when the PR
   head is BEHIND `master`, bot-owned and clean, it rebases the branch onto the fetched base and
   regenerates `OPENSPEC.md` on the rebased tree; `rebased=true` skips the squash so CI on the new
   head lands the merge at the validated head, and a human-owned or conflicting branch stays
   report-only, never rewritten (the §6s partition). A run that stops at "branch pushed" is a defect.
   **A CURRENT bot head gets the same regeneration (issue #1645):** carrying `master` does not make
   a generated file current — a merge wave can archive a change while the PR waits and the file
   still renders an older tree — so the gate runs the ONE sync core (`pr_health.sync_branch`) with
   no rebase and lease-pushes ONLY when one of the two generators actually changes its file; the
   verdict prints `regenerated` and the same `rebased=true` skip. The decision is a BYTE difference
   between the committed `OPENSPEC.md`/`ARCHITECTURE.md` and that tree's own `--write` output —
   never `MAX_OPENSPEC_INDEX_DRIFT` or `--drift`, which are deliberate gate slack (#1415).
   The agent never merges, never pushes `master`, and never invents a value to
   close a gap — an unverifiable one is reported on the issue instead.
   **Before it implements, the run DECIDES what the issue is — the `triage.md`
   verdict (#494).** It re-checks the issue against the base it actually fetched
   (`make base-check`, rule 6n — never the clone's stale tip), writes `triage.md`
   with ONE of three verdicts — `implement`, `refine` or `close` — and
   `make issue-verdict` applies it: `refine` posts one restatement and labels the
   issue `agent:refined`, `close` posts the reason, closes it and labels it
   `agent:closed`, and only `implement` continues to a PR. A `close` or a
   `refine` MUST carry an `EVIDENCE:` block, and `scripts/issue_verdict.py`
   REFUSES one that names nothing in the tree — no `path:line`, no checkable
   path, no `make`/`python3`/`gh` command (exit 2, loudly). A stale issue is
   therefore closed on PROOF, never on prose: the refusal is the only thing
   standing between a lazy close and a live gap buried by an agent that found
   the wording inconvenient.
   **A close of an owed-row issue quotes the ledger ON the thread (#766).** When
   the issue being closed declares an `owed-row` marker (#523), `make issue-verdict`
   appends the ledger's own row states to the close comment — `LANDED` with its
   `AGENTS.md:<line>` proof, or `OUTSTANDING` — built by `owed_rows_check.owed_row_close_note`
   from the same `row_states` the report walks (rule 6d: never a second landing
   decision). A malformed marker, a marker naming a section that no longer exists,
   or an unreadable thread or rulebook REFUSES the close (exit 2, nothing written):
   a close may never launder a broken ledger read.
   **A sweep that STARTS and then dies before its verdict says so ON the issue
   (#498).** The `implement` job speaks from the steps that own a comment — the
   verdict step for `refine`/`close`, `Report the outcome on the issue` for
   `implement` — so a run that failed before them (a resolver that could not read
   the issue, a refused checkout or base assertion, an image/smoke failure, an
   agent that wrote no `triage.md`) posted the start marker and then NOTHING: the
   issue showed "an implementer has started" for ever. One final `always()` step
   now calls `make issue-outcome`, and the DECISION plus the body live in
   `scripts/sweep_outcome.py` (rule 6d): it owes a comment only when the run
   resolved an OPEN issue, implemented, produced NO verdict and was not closed in
   flight (the already-fixed notice owns that), it writes ONCE per run (deduped on
   the run id, carrying the registered `issue-bot-outcome` marker), and a refusal
   exits 2 loudly instead of reporting a pass.

**The MESSAGE PATTERN (issue #771) — every issue, PR body and commit message.** Every
artifact this repo composes must follow ONE parseable message pattern: the five sections
`## Why` / `## What` / `## How` / `## Benefits` / `## Technical Solution` in order, each
with content, and the PR body / squash commit ends with the single `closes <issue>` claim
(rule 6e). The implementation PR body is COMPOSED with these sections by
`scripts/pr_body.py::render`, and the pipeline VALIDATES it: `make pr-message-check`
(`scripts/pr_body.py::section_problems` + `pr_closure.check`, one implementation) runs in
`pr-closure.yml` on the webhook payload on `opened`/`edited`/`synchronize`, so a PR that
skips, empties or misorders a section is refused before auto-merge. A refresh or
architecture body implements no issue and is not a five-section artifact; the check skips
the sections for it, exactly as the closure check discriminates by branch. The squash
commit message follows by construction — its title comes from `pr_body.title()` and its
body is the validated PR body — and bot-filed issues use the same sections. The SAME gate
also lands the other two artifacts: a `push` to `master` runs `make commit-message-check`
on the squash message (the issue is read from the message's own implementation CLAIM —
`pr_closure.implemented_issue_from_message`: an `implement #<n>` verb in the title or a
closing binding — never from the first `#<n>` the message names, since
`refs/heads/master` encodes none and an archive commit `chore(openspec): archive …
#845/#846 … (#851)` references merged PRs it does not implement; reading a bare reference
made every rule-6f-mandated archive red on push, issue #852), and an
`issues:opened/edited/reopened` event runs
`make issue-message-check` on an issue body that DECLARES the pattern by carrying the
invisible `message-pattern-opt-in` marker (declared ONCE in `scripts/bot_markers.py`,
rule 6j) — a structured data-gap/tech-debt issue
(own schema, no marker) is never forced through the five-section shape, while a declared
issue that skips a section is refused.

6f. **Every change is a TRACKED OpenSpec change, and the root `OPENSPEC.md`
   index is how you find them (MANDATORY).** Work MUST start by creating the
   change (`make openspec-new NAME=<kebab-name>`) — before any code — and the
   change MUST carry `openspec/changes/<name>/proposal.md` (Why / What Changes /
   Impact / what is **not** covered), at least one capability spec
   `openspec/changes/<name>/specs/<capability>/spec.md`, and a `tasks.md`
   `- [ ]` checklist with one box per implemented step, ticked the moment that
   step is VERIFIED. Every Requirement states the behaviour; every
   `#### Scenario:` has separate `Given` / `When` / `Then` lines **and** a
   `- **Test:** <path>::<test>` line naming the test that locks it (a scenario
   whose test does not exist is a defect, and so is a test whose scenario does
   not). `make openspec-check` — every active change validates, no unticked box
   and every blocked box reported (`- [~] … — blocked: <who/why>`, a
   review-required change, never counted as done), the index is current — MUST
   pass before the PR is ready; qa-validate runs it
   on every PR.
   The change lifecycle closes AT THE PR: qa-validate also runs
   `make openspec-archive-check PR=<n>` (issue #779) — the check reads the
   validated PR's own closing issues (through `scripts/pr_closure.py`'s parser)
   and REFUSES, before the merge, any ACTIVE change whose `Issue:` is one of
   them, **whether or not the change names a `PR:` line** (issue #866 removed
   that exemption: every stranding measured after #779 — #851/#862/#889/#891,
   keepers #871/#892/#893 — was the RECORDED-BUT-UNARCHIVED shape, green on the
   PR and red on the push). The merging head must already ARCHIVE the change it
   closes (`make openspec-record-pr ISSUE=<n> PR=<pr>` records AND archives),
   and archiving a change the PR does NOT close stays a different, #812-governed
   act. The SAME check asks the mirror question (issue #1109): every issue the PR
   CLOSES must be named by the `Issue:` line of at least one change — ACTIVE or
   ARCHIVED — in the PR head's tree, or the close is REFUSED as untracked work
   (measured 2026-11-17: NO gate reads the PR's closes — and the re-measurement
   corrected this clause's first evidence: recent history is tracked, every
   close in master's last 60 commits names a change, and PRs #1100/#1104/#1105
   each carry the archived change naming #1095/#934/#935; the prong is
   PREVENTIVE — red on an unbound close, green on every tracked one).
   Keeper and refresh branches implement
   no issue (rule 6e) and are exempt by branch shape. The two after-the-fact prongs can only see an unarchived merge on the
   master push, where it reds every other open PR's `validate` until an
   unrelated keeper PR lands (measured: #777 left `master-alarm-push-signal`
   active, #781 left `ban-pytest-imports-in-tests` active — run 43030796045).
   `OPENSPEC.md` at the repository root is **generated** (`make openspec-index`)
   and MUST list every change, active and archived, with its issue, PR,
   capability specs and task progress: a change on disk with no row fails
   `make openspec-index-check`, so nothing lands unlisted.
      **The ACTIVE backlog carries a HARD CAP enforced at the merge gate (issue #938).**
   `make openspec-backlog-check` (`scripts/openspec_backlog_check.py`) is a prerequisite of
   `make openspec-check` — the gate qa-validate runs on every PR and push — and FAILS at
   `MAX_ACTIVE_OPENSPEC_CHANGES` (50) ACTIVE changes: at the cap, nothing auto-merges to
   `master` until the tail is archived (`make openspec-record-pr` / `make openspec-archive`),
   and under it the check prints `active=<n>/50` so headroom is visible, never silent. It
   never archives anything itself (archiving what a PR does not close stays the #812 act).
   **An ACTIVE change binds the Issue its PR closes, or declares the keeper exemption
   (issue #952).** `make openspec-binding-check` (`scripts/openspec_binding_check.py`,
   bundled into `make openspec-check` like the cap) FAILS when an ACTIVE change carries no
   `Issue:` binding — parsed through `openspec_index._refs`, the ONE proposal parser — and
   no declared `Binding-exempt: <reason>` (the keeper shape, rule 6e). The measured cost of
   noticing this LAST: the 2026-11-12 weekly sweep implemented for ~30 minutes and died at
   `make openspec-record-pr` (`REFUSED: no change — active or archived — references Issue:
   #624`), a failed delivery with `sweep-alarm` red until the next Wednesday.
   its container image (`openspec/Dockerfile`, pulled by content hash when
   published and built locally when not, like the base/test images): never a host
   `npm install`, never a second implementation of the same stage.

6g. **Analysis ships ISSUES, never code (MANDATORY, durable).** Every
   implementation run MUST analyse what it touched — real gaps, technical debt,
   and data that is no longer solid in what the crawler/ingest stores — and
   record it in `findings.md`: one `## <title>` section per finding, each with
   `**Evidence:**` (a file:line, a command, a data point), `**Why:**` and
   `**Done when:**`, or the single line `- none` when the run genuinely found
   nothing. `make findings-check` fails LOUDLY when that file is missing or a
   finding is vague — a silent skip is the defect this rule exists to prevent.
   `make file-findings` files ONE issue per finding (label `tech-debt`, deduped
   by an invisible `<!-- tech-debt-signature: … -->` marker, linked back to the
   issue and the PR it came from), and the implementer bot runs it only after its
   fix loop is green, so a red run files nothing and a re-run cannot duplicate.
   A finding is NEVER fixed inside the change that found it and never left as
   prose in a PR body: file it first, then fix it in its own reviewed change with
   its own issue and OpenSpec change. A **review**'s findings are filed the same
   way (issue #179): the issue reviewer runs the same `make findings-check` +
   `make file-findings`, so a gap it notices while reviewing becomes its own
   `tech-debt` issue even when the issue's body is off-limits — a review never
   implements, and never fixes what it finds. This mirrors the data-gap chain
   (`make data-gaps` → `make data-gap-issue`): analysis reports, an issue tracks,
   the fix is separate.
   **Owed rulebook rows (rule 3c) are DECLARED, never left as a bare `- [ ]`
   (issue #659).** `AGENTS.md` is a protected agent-instruction file, so a headless
   implementation leg cannot write it — its write is REFUSED because the sign-off is
   a human act. Such a run must not strand its own PR on the unticked box
   (`make tasks-check` refuses a bare `- [ ]` before the PR — measured: #654–657): it
   writes that `tasks.md` box AT CREATION as
   `- [~] … — blocked: rule 3c human sign-off (AGENTS.md protected in a headless leg)`
   — green-but-review-required — and records the FULL row text in `findings.md` as a
   finding carrying `- **Owed-row:** <!-- owed-row: section=<id> needle="<needle>" -->`;
   `make file-findings` then files the `tech-debt` issue whose body carries the
   registered owed-row declaration (ONE definition: `scripts/bot_markers.py`, rule 6j),
   and `make owed-rows-check` reports the row LANDED or OUTSTANDING — so an attended
   run, whose approval IS the human sign-off rule 3c demands, can land the row from the
   ledger instead of re-reading threads. A half-written Owed-row field fails
   `make findings-check` loudly, never silently.

6j. **The three bots share ONE queue and coordinate through timestamped markers —
   never through each other's labels (MANDATORY).** The filer (`refresh-bot`,
   `make data-gap-issue`), the reviewer (`issue-review-bot`, dispatch-only since the
   owner directive of 2026-11-15, issue #1029) and
   the implementer (`issue-bot` sweep, dispatch-only for the same reason) each have exactly one
   verb, and they never guess about each other: they read the SAME rule —
   `scripts/issue_queue.py` via `make issue-queue`, one implementation, no second
   copy in shell. **The label set is ONE list, not one per bot (issue #494).**
   `issue_queue.QUEUE_LABELS` is `("data-gap-analysis", "tech-debt")`: the
   implementer's sweep reads BOTH actionable labels as ONE oldest-first queue and
   takes one issue per run, so a `tech-debt` finding competes on AGE with a data
   gap instead of waiting behind every one of them. Before that list existed
   (#345) the findings the bots file for THEMSELVES — 48 `tech-debt` issues —
   had no reader at all, and a reader of this rule who saw only
   `data-gap-analysis` would re-introduce exactly that starvation. The reviewer
   keeps its own `data-gap-analysis` default, so a `tech-debt` body is never
   silently refined: a reviewer whose verb is rewriting an issue body must not
   rewrite a bot's evidence-carrying finding. An issue is held from the
   implementer by (a) an existing
   `ci/data-gap-<n>-*` branch or an open PR from one, (b) the reviewer's 3 h
   window (a fresh `<!-- issue-review: … run=<id> -->` marker on the issue), and
   (c) the reviewer's VERDICT label (`needs-refinement`, and the
   `obsolete`/`duplicate`/`already-fixed` family) **while it is FRESH** — younger
   than `VERDICT_TTL_HOURS` (24) measured from the reviewer's newest marker
   comment, because a label carries no timestamp and one left by a cancelled run
   must never hold an issue for ever. Every marker carries `<ISO8601Z>`, so
   freshness is decided on the clock the tests inject, never on the wall clock of
   whoever reads the thread. When the sweep has nothing to take because of a
   fresh verdict, it SAYS SO ON THE ISSUE (`make issue-skip-note`,
   `<!-- issue-bot-skip: <ISO8601Z> verdict=<label> since=<reviewer ts> -->`, one
   comment per review round) instead of only in its log. The DECIDED hold
   (`agent:refined` / `agent:closed`, applied by the implementer's own verdict) is
   **a human's decision and has no expiry** — the owner's ruling: a label carries no
   timestamp, so the queue never releases it by itself — which is exactly why the
   sweep must ANNOUNCE it on the issue, dated from the `issue-bot-verdict` marker
   that applied it, alongside the verdict hold it already announced (issue #449). The implementer NEVER
   writes a label and never edits a body: a verdict is the reviewer's or a
   human's, and the answer to one is a comment. The marker NAMES and SHAPES live
   in ONE place — `scripts/bot_markers.py` (rule 6d) — and no reader may re-spell
   them; a reader that keeps its own copy of a marker string drifts silently,
   because a renamed marker raises nothing and simply reads as "no bot has
   started" (the collision the window exists to prevent). This is that table:

   | bot | artifact it announces on | marker(s) |
   |---|---|---|
   | `issue-bot` | the issue, BEFORE `make implement-issue` reads it | `issue-bot-start`, `issue-bot-skip`, `issue-bot-verdict`, `issue-bot-already-fixed`, `issue-bot-outcome` |
   | `issue-review-bot` | the issue, before its first write | `issue-review`, `issue-review: window` |
   | `refresh-bot` | the PR (and the gap issue) it opens | `refresh-bot-run` |
   | `qa-validate` | the PR, immediately before it merges; and the PR whose published runner-image tag was corrupt and rebuilt locally (issue #1120) | `bot-merge`, `corrupt-tag-fallback` |
   | `queued-alarm` (the failure filer, issue #802; its re-diagnosis pass, issue #987; its merged-fix-PR stamp pass, issue #1099; its ledger-attribution pass, issue #1053) | the issue it diagnoses from a failing run's log, the issue thread of a raised UNDIAGNOSED ledger row, the issue thread whose ledger row it raised with `fix_pr`, and the issue thread whose diagnosed row an attested attribution raised with `fix_pr` | `pipeline-run-failure`, `pipeline-rediagnose`, `pipeline-ledger-stamp`, `pipeline-attribution` |
   | `pr-health` (the silent-PR sweep, issues #442/#814; its failed-rebase announcer, issue #964) | the open PR it flags silent, and the PR whose rebase attempt a sweep round failed | `pr-health-alarm`, `pr-health-rebase-failed` |

   `tests/test_bot_markers.py` fails when this table and that registry disagree,
   when a registered marker has no writer in the tree, and when a marker whose
   stamp is a placeholder (`x`) is accepted as a marker. The guard is a **JOB of
   its own, never a step inside the job that does the work**: it runs FIRST, the
   working job declares `needs: guard`, and no secret reaches a refused run at
   all — a step-level guard would already have the secret in its own environment,
   so "checked first" would be a claim about ORDERING rather than about access
   (issue #314). Every pipeline carries
   the same owner/collaborator `guard` as its FIRST job, checked BEFORE any secret
   and requiring BOTH `github.actor` and `github.triggering_actor` to be the
   owner, a collaborator with write access, or `github-actions[bot]` (the bot
   itself, so a bot-to-bot dispatch with the default token passes), so a manual
   start is a collaborator's act and a stranger's dispatch or re-run dies at step
   one (rule 6d, issue #200). A bot pipeline with a cron also carries the
   `schedule` bypass, so its scheduled run does not depend on which identity
   GitHub attributes the cron to (issue #238). `qa-validate` carries the same
   guard — it is the pipeline whose 30-minute, network-bound dispatch most needs
   it (issue #279) — and it is the ONE pipeline that also runs on the repository's
   own events, so its guard admits `pull_request` and `push` outright: GitHub
   starts those for the repository itself (there is no caller to admit) and a PR
   must be validated whatever its author. A guard that read those events as a
   caller would refuse every outside contribution and leave its PR red for ever.
   **The guard is a tree-swept STAGE, not only a convention (issue #816,
   MANDATORY).** `make check-workflow-guards` (`scripts/check_workflow_guards.py`,
   bundled into `make lint` — the FIRST gate of `qa-validate`'s `validate` job and
   of the fix loop, rule 6m) scans EVERY `.github/workflows/*.yml`, derived from
   the tree and never from a hand-kept list, EXECUTES each workflow's real guard
   script for every caller class (owner, write/maintain/admin collaborator and the
   bot admitted; read-only, triage, a non-collaborator and a stranger's re-run
   refused), proves every cron pipeline admits a scheduled run with NO caller
   identity and every declared repository event (`pull_request`, `push`, `issues`)
   is admitted whatever its actor — and REFUSES an `environment:` key on any job: a
   required-approval gate is a human gate, and **no pipeline may ever wait on a
   human to start** (measured: a PR another agent authored added a manual-approval
   gate to a scheduled health pipeline). `tests/test_workflow_guards.py` plants
   every escape shape — no guard, the gate, a guard that needs a job, a guard that
   touches a secret, a cron without the bypass, a refused repository event, a guard
   that would admit a stranger, a job that skips the guard — and proves each one
   red; the caller table and execution harness are ONE table imported by
   `tests/test_workflows.py`, never a second copy (rule 6d).
   The guarded pipelines are named in ONE place — `tests/test_workflows.py`'s
   `BOT_GUARDS` — so a new pipeline cannot ship without a guard: adding one to the
   repo without adding it there fails the suite.

6k. **The agent image installs its agent through ONE seam and proves the alias at
   BUILD time (MANDATORY).** The base `Dockerfile` **is** the Hermes container every
   bot job runs in, so two properties are non-negotiable (issue #207):
   (a) the CLI enters through `scripts/install_hermes_ci.sh`, the ONE installer the
   image build and `make _setup` both run — already installed →
   `HERMES_INSTALL_URL` → `uv tool install`, else **FAIL**, because an agent image
   without an agent must not build; a second, curl-pipe-bash installer is a defect;
   (b) the build writes `model.aliases.$(HERMES_ALIAS).*` from the Makefile's own
   pins and then RUNS `make _hermes-alias-check`, which reads every field back and
   fails the BUILD on any mismatch — a wrong model, a provider that is not
   `custom`, a `key_env` that is not `NOUS_API_KEY`. Measured on #124: with no
   alias, Hermes auto-routed to `HF_TOKEN` and died with `HTTP 403` *inside a bot
   run*, after the image had been published. The pin lives in the Dockerfile as
   `ARG HERMES_INSTALL_URL` / `ARG HERMES_PACKAGE` and in the Makefile as the
   matching `?=` — one value, and `tests/test_install_hermes_ci.py` fails when the
   two disagree. **`HERMES_VERSION ?=` / `ARG HERMES_VERSION="…"` pin the agent
   VERSION the same way (issue #218):** the seam asserts `hermes --version`
   equals the pin BEFORE it bakes anything (a refused build bakes nothing), then
   writes the verified version to `/opt/hermes-version.txt` — a URL/package pin
   alone installs whatever the channel serves on build day, so the same
   content-hash tag could build different agents; an upgrade raises both pins
   together as an explicit, reviewable change. No credential is ever baked: the
   image knows the NAME (`key_env=NOUS_API_KEY`) and the key arrives at run time
   (rule 3e, wired per rule 6d).

6m. **ONE path: business logic goes through the Makefile, every target that does real work is
   wired to the CI pipelines, and NO test replaces the system under test (MANDATORY).** Three
   properties, one rule, because each is a way to be green while proving nothing:

   - **Through the Makefile — always.** No workflow `run:` step, no bot, no script and no CI job
     may reach into `scripts/*.py` or call a test runner directly (`python3 scripts/…`,
     `bash scripts/…`, a bare `pytest`). A `make <target>` is the ONLY entry point to the product,
     so the command a bot runs and the command you can run locally are byte-identical — which is
     what makes a red pipeline reproducible and a local green meaningful. A workflow that reaches
     past the Makefile duplicates a decision the Makefile owns and drifts from it silently.
   - **A target CI runs — always.** Every `make` target that performs a verification, a
     generation or a publish MUST be called by a workflow (or by a `_test`/`_validate-*` recipe a
     workflow calls). Rule 6d already requires the reverse direction — a script must be reachable
     from a target CI runs; this closes the loop, so a target cannot be added, documented in
     `ARCHITECTURE.md`, and then be green because nothing ever executes it. A target nothing runs
     is not a spare part, it is a defect. A workflow calling a target that was renamed away is the
     same defect from the other side.
   - **No mocks in business logic — always.** A test that claims to lock business logic RUNS that
     logic. It must never replace the system under test with a stub, fake, spy or monkeypatch:
     such a test passes because the stand-in returned the answer the assertion wanted, and it locks
     nothing — the real function may be deleted and the suite stays green. The only permitted
     stand-in is an **EXTERNAL** system, and only when the test is not end-to-end: a git remote may
     be a real local repository the real `git` talks to, an HTTP API may be a real local server or
     a recorded fixture file the real client reads, and a stub CLI on `PATH` may stand in for the
     network. In every case the production code that builds the request still runs, and the test
     asserts on that request and on the files the product writes. The test is the contract; a mock
     is the contract talking to itself.

   Enforced by `tests/test_makefile_only.py` (wired into `make test`, rule 6d): it fails on a test
   that patches, rebinds or fakes a symbol defined under `scripts/`, on a workflow step that
   reaches the product without `make`, on a `make <target>` a workflow calls that the Makefile does
   not define, and on any of the CI gate targets (`test`, `validate`, `lint`, `openspec-check`,
   `architecture-check`) going uncalled by every workflow. A new target therefore needs both its
   `ARCHITECTURE.md` row (rule 6h) AND a caller in the pipeline.

6h. **`ARCHITECTURE.md` scrolls with the code (MANDATORY).** The root
   `ARCHITECTURE.md` DESCRIBES the system — the data flow, every public `make`
   target (grouped, with the image it runs in), every job of every pipeline and
   its gates, the three runner images and how each content-hash tag is decided,
   every script in `scripts/`, and the life of a change. Any change that adds,
   renames or removes a **make target**, a **stage**, a **pipeline job** or an
   **image** MUST update that file in the SAME change, and every implementation
   run MUST leave it true. It is enforced, not promised:
   `make architecture-check` (`scripts/architecture_check.py`) fails when a
   public target, a workflow under `.github/workflows/` or a script under
   `scripts/` is missing from the description, **when a script in `scripts/` has no
   row in §6's table** (a name in the generated §10 block is not a role a reader can
   use — measured, 9 of 46 scripts were named there and absent from §6, issue #506),
   when the description's own target tables name something the Makefile no longer has,
   or when it references a workflow/script that does not exist. **A CADENCE CLAIM IS A
   CLAIM ABOUT THE TREE (issue #1032)**: every cron slot quoted for a pipeline, every
   "weekly"/"scheduled"/"cron" word attached to one pipeline in a §4 heading or a §6b
   rulebook bullet, every counted "N have a cron", and every dispatch claim is compared
   with that workflow's own `on:` block — a sentence that calls an owner-dispatched alarm
   "the weekly sweep", or credits a dispatched sweep with a cron slot GitHub no longer
   owes it (the state issue #1029 left), is a red gate, not a typo; a line saying the
   cadence was REMOVED is history, not a claim, and general prose is out of scope. It runs in `qa-validate`'s `validate`
   job, in the fix loop (before the network-bound `validate`) and, through
   `tests/test_architecture.py`, in `make test` — so an agent that adds a target
   either documents it or turns the pipeline red. **Its mechanical half is
   GENERATED (issue #479):** §10 — every pipeline's triggers, jobs and the `make`
   targets each job calls, the product end to end, one line per script and the
   `README.md` sections a refresh rewrites — is derived from the tree by
   `scripts/architecture_bot.py` (`make architecture-refresh`), and
   `architecture-check` ALSO fails on a stale block — even a docstring-only edit under scripts/ is enough to stale the inventory block (issue #947, measured: `scripts/run_tests.sh`'s docstring gaining "(issues #176, #192 and #890)" reds `make architecture-check` with no behavior change), so any change touching a script docstring MUST ride `make architecture-refresh` in the same commit, and `tests/test_architecture_bot.py` pins the whole-tree staleness assertion. `architecture-bot.yml`
   regenerates it on owner dispatch (its weekly Wednesday slot was removed by issue
   #1029) and opens a PR only when the block changed, so prose that
   stops matching the code is repaired instead of sitting until someone rereads
   it. A change that moves a workflow, a target, a script or a README section
   therefore regenerates the block in the SAME change (never by hand edits between
   the markers). **Adding a pipeline names it in `AGENTS.md` §6b** — the
   rulebook's own pipeline list, one line per workflow naming the rule that
   pipeline enforces — in the SAME change, and
   `make architecture-check` fails in both directions: a workflow under
   `.github/workflows/` that §6b does not name (measured: §6b named 6 of the 12
   workflows while §4 described all of them, so "is it in the description?" could
   never notice), and a `.yml` §6b names that is not a workflow. A missing
   `AGENTS.md` is a FINDING, never a skip, so deleting the rulebook cannot silence
   its own list. The split is deliberate:
   AGENTS.md is the rulebook (what must happen), ARCHITECTURE.md the description
   (how it works); never move a rule into the description or vice versa.

6i. **Every tracked text file ends with a newline — `make lint` is the gate
   (MANDATORY).** A file that ends without one makes git print `\ No newline at
   end of file`, turns the next append into a spurious last-line change, and can
   make a line-oriented tool drop that line — and this repo had NO check for it
   (and no `.editorconfig` either) until issue #186. So: `make lint` fails closed
   on every tracked text file that does not end with a newline, `make lint-fix`
   appends exactly one to each (idempotent), and both are wired where they bite —
   the FIRST step of `qa-validate`'s `validate` job, the FIRST check in
   `scripts/fix_loop.sh` (so a bot round repairs a missing newline like any other
   red check) and `tests/test_lint_linefeeds.py` in `make test` (rule 6d). The
   file set is `git ls-files`, so an ignored or generated file can never fail it,
   and a binary file (a NUL byte in its first 8000) or an empty file is never a
   finding. `.editorconfig` carries the editor half of the same rule
   (`insert_final_newline = true`, LF): what the editor does, `make lint-fix` can
   repair for a file that arrived from anywhere else — a bot, an upstream paste,
   a container write.

3f. **One identity per person, and the pipelines commit as the repo's own agent
   — the guard reads the identity AND the message** (issues #317/#322/#324/#445).
   Only **Andy Holst <andy.holst@protonmail.com>** and **Asimov Agent
   <support@docondee.com>** may author, commit or co-author anything in this
   repository. The check is `make check-commit-authorship`
   (`scripts/check_commit_authorship.py`, `PEOPLE`): it reads each commit's
   **identity and its message**, because GitHub SYNTHESIZES the squash
   `Co-authored-by:` trailer from the author identity of a commit inside the PR —
   a guard that scanned messages only would miss the duplicate it exists for
   (measured: 27 commits on `master` carrying `Co-authored-by: andyholst
   <andy@holst.se>` beside an `Andy <andy.holst@protonmail.com>` author). A
   second SPELLING of a known person is refused too, because it is what makes
   GitHub write that duplicate. The **automation identities are allowed** and
   must not red a bot PR: `github-actions[bot]` and `GitHub <noreply@github.com>`
   (the squash committer). Every job whose `run:` reaches `git commit` sets the
   agent identity through `make git-identity` (`user.name "Asimov Agent"`, `user.email
   "support@docondee.com"`) — asserting that a `git config` line exists is not the
   same thing and used to pass while a job committed as anyone. An unreadable
   commit range FAILS LOUDLY with exit 2 rather than reporting a clean tree, which
   is why the job that runs it needs `fetch-depth: 0`.
   **The squash identity is GitHub-synthesized, and the guard's domain is NEW
   commits (issue #835).** Auto-merge squashes with the owner account, whose email
   IS the agent email, so every merged commit on `master` carries the account
   display name — `Mr. Asimov <support@docondee.com>` — as its author (measured
   2026-11-15: 103 such commits, 101 committed `GitHub <noreply@github.com>`, 2
   pre-protection direct pushes) plus the `Co-authored-by:` trailer synthesized from
   the real author. Rule 3 forbids rewriting that history, so `make
   check-commit-authorship` classifies the exact shape (account author name on the
   agent email, committed by `GitHub`/the bot or the same account shape) as
   **legacy merged history**: it is printed as `legacy=N` and never gates. The
   guard's range stays bounded — `origin/master..HEAD`, the commits a PR adds — and
   no gate, audit or `--range` may read master's merged history as new work. A
   feature-branch commit that spells itself `Mr. Asimov` while committed as the
   agent (a misconfigured `git config`), and the `--identity` seam asking whether a
   JOB may configure that name, are both still refused. Locked by
   `tests/test_commit_authorship.py`.

3d. **Secrets never enter the repo — `make secret-scan` before every push.**
   No key, token, webhook URL or credential of any kind may be written into a
   tracked file (data, prompts in the `Makefile`, `skills/`, tests, workflows,
   AGENTS.md, README). The rule is enforced, not assumed:
   - `make secret-scan` runs **gitleaks** (MIT, the most widely adopted FOSS
     secret scanner; pinned image `ghcr.io/gitleaks/gitleaks:v8.30.1`) over the
     working tree — staged files included — with `.gitleaks.toml`. **An agent
     MUST run it before every push, and a non-zero exit BLOCKS the push.**
     **The gate's file set is what git could commit.** gitleaks `dir` mode
     walks every checked-out file and never consults `.gitignore`, so the scan
     writes its findings as a JSON report and `scripts/secret_scan_report.py`
     is the ONE verdict (rule 6d): a finding on a path git itself refuses to
     stage — decided by `git check-ignore`, git's own semantics, never a
     hand-kept path list — is reported as a **gitignored build artifact** and
     never fails the gate; a finding in any committable file (including a
     tracked file) always does; a scan that wrote no report is a loud exit 2,
     never a silent clean. Measured: a local `make test` compiled the
     self-test's planted FAKE credentials into `tests/__pycache__/*.pyc` and
     the pre-push gate went red on bytecode no commit could ever carry
     (issue #836).
   - `make secret-scan-history` scans full git history (catches a value deleted
     later, which a working-tree scan cannot see). It needs a real clone and
     refuses a git worktree loudly instead of reporting a fake clean.
   - `make secret-scan-self-test` plants a well-formed FAKE credential and
     REQUIRES gitleaks to flag it, then requires a clean fixture to pass: a
     scanner that silently does nothing fails this. It also plants the fake in
     a gitignored `__pycache__/` of a throwaway git repo and REQUIRES the gate
     to stay green on it while the same fake in a tracked file still goes red
     (#836): the artifact exemption must never swallow a real finding.
   - CI runs `make secret-scan` + `make secret-scan-self-test` as the FIRST steps
     of qa-validate's `validate` job, so a planted secret turns the PR red.
   - `make check-secret-output` guards the run-time leak shapes gitleaks cannot
     see — a secret VALUE that is printed (`echo "$NOUS_API_KEY"`), passed on a
     command line (`-e KEY=$KEY`, `--build-arg KEY=$KEY`), xtraced (`set -x`
     beside a key read), dumped (bare `env`/`printenv`), interpolated into a
     `run:` block (`${{ secrets.X }}`), or committed as a credential-shaped
     literal. CI runs it in the same `validate` job (issue #219).
   - **An agent's stream is captured and REDACTED before any of it is printed**
     (issue #351, rule 6c). A bot's agent output IS the job's console log, and
     GitHub masks the values it *registers* — a transformed one (URL-encoded,
     base64, a slice) sails past that mask. So a bot step that runs the agent
     captures it to a gitignored file and prints only `make scrub-log`'s output:
     `scripts/scrub_log.py` reads the secret values from the environment **by
     name** (one list, in `check_secret_output.py`), replaces every spelling of
     each plus every credential SHAPE with `***`, and prints at most a bounded
     tail; the run artifact is the REDACTED log, never the raw one. The live
     capture APPENDS per invocation behind a timestamped delimiter (issue
     #631), so a multi-round caller (`scripts/fix_loop.sh`, `make search`)
     keeps EVERY round's transcript in the one artifact instead of letting
     the last round truncate the rounds that detached.
     `make check-secret-output` refuses a capture with no redactor in the same
     step (`raw-agent-log-captured`), any step that prints a captured log
     (`raw-agent-log-printed`), any `run:` block that executes an agent target
     (`implement-issue`, `review-issue`, `review-issue-window`, `search-*`, and the
     dynamic `search-${{ … }}` form) with its stream going straight to the console
     (`agent-stream-printed-raw`), a public target that runs the agent without
     redacting its own recipe (`agent-target-does-not-scrub` — the redaction lives
     in the TARGET, so a workflow step, `fix_loop.sh` and a human all get it), a
     `scrubbed_run` seam that no longer redacts (`scrub-seam-does-not-redact`), and a
     **Python** script that reads a key value out of the environment and prints it
     (a shell-shaped rule cannot see `print(key)` — the scripts wired to key
     values are part of the same rule).
   - **Every headless agent call passes the whole non-interactive flag set**
     (`HERMES_NONINTERACTIVE := --yolo --accept-hooks`, issues #351). `--yolo`
     covers "dangerous command approval prompts" only; `--accept-hooks` is a
     separate flag, and a `-z` run that needs input DETACHES
     (`Input required; detached without cancelling`) instead of proceeding or
     failing loudly — measured on run 39079759124, where the implementer burned
     10m21s and returned rc=2 that the pipeline could only report as "no
     implementation". `tests/test_hermes_prompts.py` refuses a recipe carrying
     half the set.
   - A finding is fixed by **removing the value and rotating the key**, never by
     widening `.gitleaks.toml`: an allowlist entry is for a documented
     PLACEHOLDER (with a comment saying why) — a real value is never allowlisted.
   - **The scan covers the RUN LOGS too, not only the tree — and a value found in
     one is ROTATED** (issue #351). The three scans above read the repository; a
     credential that reaches a *log* never touches the tree, and GitHub masks only
     the values it REGISTERS — a transformed one (URL-encoded, base64, a slice)
     sails past a mask it created. So an agent that changes ANY way output reaches
     a log — a workflow `run:` block, a `make` recipe that runs the agent, a
     script that reads a key — MUST audit the REAL pipeline before it calls the
     change done: pull the affected runs' logs (`gh run view <id> --log`) and the
     run's artifacts, and hunt for every secret NAME's value in EVERY spelling
     (raw, URL-encoded, base64, a slice) plus the credential SHAPES, never the
     shapes alone. Measured for this rule: 18 runs / 55,161 log lines, 0 values —
     the only `NAME=…` hits in the refresh search legs were the agent's own
     `<key>`/`…` placeholders, which is exactly the shape a real value would take
     in the same place. A value found in a log or an artifact is ROTATED in the
     provider **and** in the repo secret, and the line that printed it is fixed;
     "GitHub masked it" is not a pass, and neither is "it was only my own key".
   - **A prompt names the credential's VARIABLE, never its value — and a leg without
     it FAILS** (issue #357). A search prompt told the agent to send
     `Authorization: Bearer \$${FI...KEY}`: a variable name that does not exist (13
     characters, byte-verified), so the header resolved to nothing, every leg failed
     with HTTP 401 while `FIRECRAWL_API_KEY` was set in its own environment, and the
     agent spent its turns hunting for the key and writing `export
     FIRECRAWL_API_KEY=<what to put here>` into a public log — the placeholder shape
     from #355. So: an instruction that has the agent authenticate names the
     environment variable (`${FIRECRAWL_API_KEY}`), escaped so it reaches the agent
     as a NAME and can never expand into a value; a public target that runs the agent
     checks the credential it needs BEFORE the agent starts (`_search-preflight` →
     `scripts/require_env.py`, then the offline probe tests), failing loudly and
     naming the variable rather than running keyless and narrating. An empty value
     counts as missing: that is the shape a missing GitHub secret takes at run time.
   - The runtime story is unchanged and separate: keys reach a process only as
     `-e` env at run time (see §6b), never baked into an image or a config.
   - **A step writes `key=value` into `$GITHUB_OUTPUT`, never a command's whole
     stdout** (issue #346, rule 6c). `make` echoes each recipe line, so the file
     gets a line that is not `key=value` and the step dies with `Invalid format`
     *after* the work behind it was done — measured twice on the implementer's
     verdict step (runs 39026771566 / 39040036748: ~20 minutes of implementation,
     nothing pushed, no PR, no outcome comment). The same copy is a leak surface:
     `… | tee /dev/stderr` puts the whole stream in a public log, and `>> "$GITHUB_OUTPUT"`
     puts it in the run's output file, where GitHub masks only the values it
     registered (a transformed one sails past). The shape is: `OUT=$(make …)`,
     parse an allowlist of keys, `printf '%s=%s\n' "$key" "$value" >> "$GITHUB_OUTPUT"`,
     print at most the parsed fields. `make check-secret-output` refuses both
     shapes (`whole-stdout-into-output-file`, `whole-stdout-into-log`) over every
     tracked workflow and script; a pipe inside a quoted argument
     (`echo "k=$(cmd | sed …)" >> file`) is one computed literal and stays legal.

3e. **A credential reaches Hermes by NAME only, under the name the consumer
   actually reads.** Every key arrives as `-e <ENV_NAME>` on the `docker run`
   (`DOCKER_RUN` / `TEST_RUN`), and the only thing written to configuration is a
   name (`key_env`) or a non-secret setting — never a value: no `ENV`/`ARG` in an
   image layer, no `COPY`ed `config.yaml`/`.env`, no literal in a
   `hermes config set` argument. For a PLUGIN's credential, the name is the one
   its **pinned source resolves**, never a name we guessed: `hermes plugins
   install <owner>/<repo> --ref <commit>` (pinned, like the catalog), then wire
   that name. Measured for the nerve plugin (`keeltrace/hermes-nerve`,
   `hermes_nerve/client.py`): `PROVIDER_API_KEY_ENV = {openrouter:
   OPENROUTER_API_KEY, typesafe: TYPESAFE_API_KEY, opencode: OPENCODE_API_KEY}`.
   The provider is the one the SETUP runs, read from
   `plugins.entries.nerve.settings.jev_provider` (`HERMES_NERVE_PROVIDER` as the
   env override) — never the plugin's own default: production here runs
   `typesafe` (+ `typesafe_model = jev-latest`), so the pipeline pins `typesafe`
   and forwards `TYPESAFE_API_KEY`. Wiring the default (`openrouter`) forwards a
   name production never sets, and **there is no `JEV_KEY`** at all, so either
   mistake registers a variable nothing reads and the plugin keeps failing on its
   real name. A run without the key must fail **loudly** (the plugin raises), never
   degrade to another provider — that is how an HF 403 once hid a broken alias
   (§4/§6b). `make nerve-check` (`scripts/nerve_key_check.py`, guarded by
   `tests/test_nerve_key_wiring.py`) proves the pin, the name and the absence of
   any literal, and runs in `qa-validate`'s `validate` job (rule 6d).
   **The agent's SHELL is a second consumer (issue #359):** Hermes strips provider
   credentials (`FIRECRAWL_API_KEY`, `HF_TOKEN`, `NOUS_API_KEY` …) from its
   terminal tool on purpose, so a key forwarded as `-e <NAME>` reaches the
   container and Hermes while the agent's `curl` sends an EMPTY Bearer (measured:
   every refresh search leg `HTTP 401` with `FIRECRAWL_API_KEY: ***` set). Every
   credential a container receives is therefore listed ONCE in `AGENT_SHELL_KEYS`
   and ALSO forwarded by name as `-e _HERMES_FORCE_<NAME>` (Hermes's sanctioned
   unwrap), exported from `<NAME>` on the host — never a value on a command line.
   `make agent-shell-keys-check` proves it through Hermes's real terminal
   environment, in `qa-validate`'s `live-smoke` job and before every search leg.

6l. **A job stuck in `queued` is an ALARM, never a silent pending (MANDATORY).**
   A runner label that matches nothing — an offline or never-registered
   self-hosted runner, or a hosted runner whose minutes or spending limit is
   exhausted — does not FAIL the job: GitHub leaves it `queued` for ever, so the
   run never concludes, `mergeStateStatus` stays `BLOCKED`, and every check on
   every PR sits at "pending" with no signal anywhere that anything is wrong.
   `queued-alarm.yml` (dispatch-only after issue #1029; a `minutes` dispatch input)
   makes that state loud through `make queued-alarm`
   (`scripts/queued_run_alarm.py`, where the DECISION lives — rule 6d): it lists
   the repo's `queued` AND `in_progress` runs (a run whose jobs are ALL queued
   reports `queued`, not `in_progress` — the exact state this exists for), flags
   every job queued longer than `MINUTES` (default 30), prints the runner label
   and the age (the label decides WHICH machine is missing) and exits 1, so the dispatched
   sweep goes RED instead of staying silent. It also posts ONE
   marker-deduplicated comment per affected run (`<!-- queued-run-alarm -->`), so
   a sweep run twice in a row never spams the thread. It is read-only apart from that
   one comment, holds `contents: read`, `actions: read` and `issues: write`, and
   its comment uses the DEFAULT `github.token` (rule 6e: the owner PAT cannot
   comment). Its `guard` is the FIRST job (rule 6j, issue #238) and a `schedule`
   trigger passes it by design. The SAME sweep runs `make ghost-run-alarm`
   (issue #1115): a concluded `pull_request` main-pipeline run with ZERO jobs
   (`action_required` with nothing scheduled, or `success` having run nothing) is
   a GHOST — a 0-job run concludes with no job for the queued sweep to see, and
   it is exactly what a job-token rebase push leaves behind (rule 6s), so the
   ghost alarm exits 1 naming each ghost run instead of the queue silently
   deadlocking.

6o. **The searches must ask for the models we rank — a model no query names is a
   LOUD gap (MANDATORY).** The query set was a fixed, hand-maintained keyword
   list: of its 24 queries the ONE model-specific one named `qwen3.8-27b` and
   none named `Strata`, so every figure for the model topping the trend list
   arrived incidentally — a generic card query happened to surface a post that
   mentioned it — and the pipeline could not tell "no such measurement exists"
   from "we never looked", so a higher figure upstream could never enter (issue
   #264). So: the trending models are read FROM THE STORE and each gets a query
   naming it by its own id (`scripts/update_trending.py`: `QUERY_TOP_N` = 10,
   `query_names_model()`), the hand-curated `SEARCH_GROUPS` is KEPT and the
   derived queries are appended to EVERY leg (the four `_search-<backend>`
   prompts carry them as `$(MODEL_QUERIES)`), and `make query-coverage` FAILS
   when a top-N trending model is named by no query — in `_validate-search`, so
   a stale or broken derivation cannot pass silently. Which query names which
   model has exactly ONE implementation, so the prompts, the guard and its tests
   can never disagree (rule 6d). A model with no usable id is named by nothing:
   an empty key must never match every query, or the guard is vacuous, and
   `--top 0` (a run that checks nothing) is refused.
   **Each ranked model gets TWO queries, not one** (issue #414): a throughput
   query (`<id> tokens per second`) can be answered by a post that states no
   VRAM, weights, context window or engine build, which is why the ranked
   dimension gaps stayed open while every model had captured rows. So
   `footprint_query()` / `footprint_queries()` add `<id> vram ram context
   weights offload engine version` per top-N model to EVERY leg — the suffix is
   pinned to the ranked dimensions (issue #460: `storage_offload` was asked by no
   query on 59 models and `engine_min_version` on 35, so their gaps could never be
   closed by a search that never asked), and `make query-coverage` FAILS when a
   dimension the analysis ranks is asked by no query — the same "we never looked"
   blindness #264 removed for models, now removed for dimensions — and the analysis
   says which kind of
   gap each missing dimension is — **not stated by any captured post**
   (acquisition: only a new search can close it) or **stated in prose only**
   (ingest: structuring work) — so a gap is never again filed as one kind of
   work when it is the other.
   **The curated vocabulary has ONE home, and a leg whose answered pages state
   nothing is red** (issue #858). The same keyword lists were hand-written in
   three places — the four `_search-<backend>` prompts, `smoke_search.py`, and
   `update_trending.SEARCH_GROUPS` — and the CPU leg's newest runs answered and
   captured zero models (measured 2026-11-11: seven per-query `cpu-*.json`
   snapshots, every one `"models": []`, while the same runs' nvidia/metal/amd
   legs captured 9/5/2), after the same leg had captured plenty through October —
   its AND-style queries (`llm tokens per second no gpu cpu`) kept answering 200
   with hundreds of posts on the mirror while yielding no CPU figure, and every
   gate stayed green, because nothing read the WORDS, only HTTP status. So: the
   leg vocabulary lives ONCE in `scripts/query_vocab.py`; the prompts receive it
   as `$(<BACKEND>_KEYWORDS)`, `smoke_search.py` and the CPU fetch sampling import
   the same dict, and `scripts/smoke_search.py` labels every query by what its page
   actually yielded (`yield: N rate-posts, M model-posts`, or SILENT) and FAILS
   when an answered leg yields nothing at all — the mirror being reachable is
   exactly the state that hid the starved CPU vocabulary.

6p. **Every agent leg runs from a project skill, preloaded with `-s` — the
   `Makefile` recipe is a pointer plus parameters (MANDATORY).** A bot's behaviour
   is not a shell recipe: it is a contract the agent reads, versioned in the tree
   and reviewed like code. So every `hermes -z` recipe in this repository
   preloads its own skill from `agents/skills/<name>/SKILL.md` (plus the shared
   `bot-unattended`) with `-s <skill>,bot-unattended`, and its inline prompt is
   little more than that pointer plus THIS run's parameters — the backend and its
   keyword list, `$(MODEL_QUERIES)`, the `--write-raw` command, the issue number,
   the input/output paths. The rules themselves (the scrape request and the key
   read BY NAME, the terminal-tool pin, the engine rule, the five measurement
   dimensions, the post-URL and counter rule, the per-query write, the AMD/ROCm
   rules, the OpenSpec and findings contracts, the repair rules) live in the
   skill, ONCE. `agents/skills` is registered in the container's Hermes home by
   `make _hermes-skills-register` (run and read back by `_setup`), because a
   directory Hermes does not know makes `-s` resolve NOTHING and the leg then runs
   with no contract at all and reports success. `make check-agent-skills`
   (`scripts/check_agent_skills.py`, part of `make lint`) fails a leg that
   preloads nothing, names a skill that does not exist, disagrees with its own
   frontmatter, inlines the unattended contract, restates a retired rule inline,
   or grows past `PROMPT_BUDGET` (900 characters) — so a rule cannot creep back
   into a recipe silently (issue #549, tightened by #638). A rule is corrected in
   the skill, never in four prompts. The gate also refuses a container-bound
   contract — a leg recipe or a preloaded skill — that INSTRUCTS the agent to run
   `gh <subcommand>`: the base image carries no GitHub CLI (issue #194), so such
   an instruction is unreachable code the agent can only fail on or skip silently;
   the write belongs in the host workflow step that wraps the leg, and a skill may
   only state that gh is absent.

6q. **A gate that goes red on a `push` to master is an ALARM, because it has no repairer
   (MANDATORY).** `qa-validate`'s `validate` job runs on a push to master as well as on PRs, and
   every repair path needs a PR (`pr-health` flags a silent PR but dispatches no repairer since
   issue #814, the §6s sweep rebases bot branches, `architecture-bot` repairs only ARCHITECTURE.md
   and OPENSPEC.md) — so a deterministic gate that goes red AFTER `auto-merge` stays red until a
   human opens a run page (measured: run 39625708799, red at the OpenSpec gate, tests never
   reached). `make master-alarm` (`scripts/master_alarm.py`, run by `queued-alarm.yml`) reads the
   NEWEST push-to-master qa-validate run and exits 1 naming the run URL and the failing jobs — the
   dispatched sweep goes RED instead of staying quiet (the `queued-alarm` model). It never writes
   anything; the KEEPER half (architecture-bot's two generated files) is named in its registry —
   every deterministic gate of the `validate` job sits on the keeper list or the alarm list, and
   `tests/test_master_alarm.py` fails when a new gate lands on neither.
   **A keeper may be EVENT-DRIVEN, and BOTH generated-artifact gates are (issues #304, #861).** A merged PR archives
   its OpenSpec change, so the push-to-master `validate` goes red at `openspec-check` the moment
   it lands (measured 2026-11-12: pushes `28f2cd3` and `ce57e9b`, auto-merge blocked repo-wide
   while the Wednesday-only architecture-bot keeper sat idle). qa-validate's `index-repair` job
   runs `make openspec-index-repair` against the exact post-merge tree that just went red **or
   that a GREEN `validate` reported as drifted (`drift > 0`)** — its `if:` is
   `(failure() || needs.validate.outputs.index_drift != '0') && push to master`, because
   `--check` only WARNs inside `MAX_OPENSPEC_INDEX_DRIFT` and exits 0, so a tolerated drift
   used to keep the keeper asleep and compound merge over merge (issue #1634; the number is the
   ONE measure `scripts/openspec_index.py --drift`, surfaced by `make openspec-index-drift`);
   `scripts/openspec_index_repair.py` owns the `DRIFT=none|index-only` verdict (rule 6d), and
   only an index-only verdict may land a keeper PR (`ci/openspec-index-repair-<UTC>`, body by
   `make openspec-index-repair-pr-body`, no closing keyword). The keeper dedup counts only
   **mergeable** open keepers (issue #960): a `DIRTY`/`CONFLICTING` keeper builds no merge
   commit and lands nothing, so it must never stand in for the repair — measured on run
   43610043055, where a DIRTY keeper suppressed `index-repair` (it exited green, no PR) and
   master stayed red at the index gate; a DIRTY keeper is named `UNMERGEABLE` in the log and a
   fresh keeper is filed against the current tip, while a mergeable open keeper still suppresses
   a duplicate. architecture-bot remains the
   weekly backstop; the registry names both (`openspec-check` → `qa-validate index-repair +
   architecture-bot`), so a Wednesday-only keeper can never again be the only repair.
   The SAME event reds the sibling gate — a merge that moves a target/script/job without
   `architecture-refresh` staleness-reds `architecture-check` on the push (measured 2026-11-12
   after merge `91eb093`: tree `201 make targets, 71 files in scripts/` vs on disk
   `199…70…`, auto-merge of every open PR waiting behind it while only the Wednesday-only
   `architecture-bot` was named as keeper) — so qa-validate's `architecture-repair` job runs
   `make architecture-block-repair` against that exact tree; `scripts/architecture_block_repair.py`
   owns the `DRIFT=none|block-only` verdict (a malformed or markerless document exits 2, loud, and
   is never laundered by a rewrite), only a block-only verdict may land a keeper PR
   (`ci/architecture-block-repair-<UTC>`, body by `make architecture-block-repair-pr-body`, no
   closing keyword, only `ARCHITECTURE.md` may change), and the registry names both
   (`architecture-check` → `qa-validate architecture-repair + architecture-bot`). Both keeper
   dedups read `mergeStateStatus` beside the branch prefix and name the refused unmergeable
   keeper loudly (issue #960). **The SAME event reds a THIRD shape — an ACTIVE change that shipped
   INCOMPLETE** (issue #962): a `proposal.md` with no `specs/<capability>/spec.md` and no `tasks.md`
   reds `openspec validate --changes` while `OPENSPEC.md` is perfectly current, so the
   `index-repair` keeper answers `DRIFT=none` and names no repairer (measured run 43610043055).
   qa-validate's `invalid-change-repair` job runs `make openspec-invalid-change-repair` against that
   exact tree; `scripts/openspec_invalid_change_repair.py` owns the
   `DRIFT=none|index-drift|invalid-change` verdict and its `REPAIR=none|archived` half (rule 6d),
   only an `archived` verdict may land a keeper PR (`ci/openspec-invalid-change-repair-<UTC>`, body
   by `make openspec-invalid-change-repair-pr-body`, no closing keyword, only the archive move under
   `openspec/changes/archive/**` plus `OPENSPEC.md` may change); the repair ARCHIVES the incomplete
   change and stamps its proposal with the #952 `Binding-exempt:` line — it never writes the missing
   spec or task list (rule 2) — and the registry names all three (`openspec-check` → `qa-validate
   index-repair` for `index-drift` + `qa-validate invalid-change-repair` for `invalid-change` +
   `architecture-bot` on dispatch).

6r. **A red main pipeline is DIAGNOSED and FILED as an issue, and the diagnosis lives in an
   append-only LEDGER that qa-validate guards (MANDATORY).** A red run of a main pipeline
   (`qa-validate`, `refresh-bot`, `issue-bot`, `issue-review-bot`, `architecture-bot`,
   `queued-alarm`) on a **push to master or a scheduled delivery** must become a tracked issue
   carrying the failure's OWN error text — never a bare "CI is red" artifact and never a silent
   disappearance. The chain (issue #802):
   - **`make pipeline-failure-issue`** (`scripts/pipeline_failure_issue.py`, run by
     `queued-alarm.yml` after the master/sweep/freshness alarms): for every concluded-bad main-pipeline
     run in its window (`--window-hours`, default 192 — a full weekly cadence plus grace, since the
     filer rides the sweep) it fetches each failing job's log
     (`gh api repos/…/jobs/<id>/logs`; its ONE retry carries gh's own suggested
     `--allow-escape-sequences` and the text is stripped of terminal escape sequences by
     `strip_terminal_escapes` BEFORE extraction — Actions' colored `##[error]` made gh refuse
     every real log and 12 issues #822–#833 filed UNDIAGNOSED, issue #923), extracts the bounded
     error block **from the log REGION that carries GitHub's own `##[error]` decoration** — the
     `##[group]<label>` … `##[endgroup]` span IS the step that ended the job, so a step that
     SUCCEEDED cannot crowd the diagnosis out of the budget: the tiers are failing-region strong
     shapes, failing-region soft shapes, strong shapes elsewhere, and a passing module's planted
     `FAIL:`/`PASSED … | FAILED 0` chatter ONLY for spare room, presented region-first (issue #1466): the failing region's own lines come FIRST (log order inside that region), lines from another step region follow ONE `[filer] … FILLER …` marker, never raw log-order chatter,
     de-duplicated and capped, and any line dropped for room is named by a `[filer]` note (the note
     is the filer's prose and never yields a `make` target). Issue #1098 is why: run 43725338063's
     tail held 43 chatter lines ahead of the three lines that diagnosed it, so ledger rows
     43716345030 / 43716362366 / 43718826142 / 43725338063 stored `targets: []` and issues
     #1040–#1043 were filed quoting noise. The step is named from TWO real sources — GitHub's job
     `steps[]` whose conclusion is bad, and the failing region's label — in the body and as the
     ADDITIVE ledger keys `failing_steps` and `error_region` (rule 3b: a stored value is never
     rewritten), and the re-diagnosis pass extracts through the SAME seam — and the `make` targets
     the log names — **every target recorded passes the ONE `normalize_target` seam (issue #1054): the
     bracketed `file:<line>: <name>` form (`make: *** [Makefile:1384: sweep-alarm]`) contributes the
     BARE target, so ledger rows, re-diagnosis raises (the raise re-normalises the row's whole
     grown list) and a once-per-sweep convergence pass over the stored ledger are uniformly the
     runnable `make <target>` (`make Makefile:1384: sweep-alarm` is not a reproduction; run
     43109817750's row carried the decoration), and a uniform ledger is NOT rewritten** —
     **scrubs it through `scripts/scrub_log.py`'s redactor before ANY of it is written**
     (the §3d log-redaction rule — an error block is log text and may carry a secret in any
     spelling), and files ONE issue per failing job: label `tech-debt`, body in the message pattern
     (issue #771),
     carrying the invisible marker `<!-- pipeline-run-failure: <ISO8601Z> run=<run-id> -->`
     (registered in `scripts/bot_markers.py`, rule 6j), the scrubbed error block, and the exact
     `make <target>` reproduction command. A log that cannot be read after one retry is filed
     UNDIAGNOSED, loudly — never skipped silently. A failed READ of the pipeline state exits 2.
   - **A PR-triggered failure that blocks two or more OPEN PRs is recorded too (issue #1164).**
     The window above sees only a push to master or a scheduled delivery, so a stale pin —
     which blocks EVERY open PR's `auto-validate`/`auto-merge` at the same step — produced no
     issue, no ledger row and no guard row (measured: qa-validate runs 44651246625 and
     44651246366 both died `the installed agent is NOT the pinned version` and
     `grep -c` over the ledger answered `0`). The SAME sweep therefore also walks
     `pull_request`-triggered runs of those pipelines, groups them by a normalised **failure
     shape** (the failing step names + the `make` targets the log names + the error block with
     run ids, SHAs and counts collapsed — `failure_shape`), and when one shape blocks
     **≥ `PR_BLOCK_MIN_PRS` (2) OPEN pull requests** (a branch that is not an open PR no longer
     counts) files ONE issue for the group's earliest run and appends the row with the additive
     keys `trigger: "pull_request"`, `failure_shape`, `blocked_prs`, `pr_count` (rule 3b: every
     existing key is kept). One red PR is that author's own noise; two is a fleet-wide blockage.
     The shape is the dedup key, so a long-running pin files once and is then tracked by the
     guard instead of re-filed every sweep.
   - **Dedup is run-id keyed, across TWO memories**: the ledger `data/pipeline_failures.json`
     (append-only, rule 3b — a run id appears once) and a `--state all` marker scan (OPEN *and*
     CLOSED issues — a quickly-fixed closed issue must not be re-filed next sweep). The ledger
     append is worthless if it dies with the runner, so the sweep LANDS it: when the filer changed
     the ledger, `queued-alarm.yml` pushes the append to a branch and opens a ledger PR (the
     architecture-bot pattern, owner PAT, body composed by `make pipeline-failure-ledger-pr-body`
     with NO closing keyword — it records issues, never closes them).
   - **A merged fix PR stamps its own row, at the next sweep (issue #1099)**: the SAME
     `make pipeline-failure-issue` call runs a STAMP PASS over every ledger row that names a CLOSED
     marker issue while still naming no `fix_pr`. The newest MERGED PR whose body closes that issue
     (found via `gh api /issues/<n>/timeline` `cross-referenced` items, confirmed through
     `gh api /pulls/<n>`, read through `scripts/pr_closure.py`'s OWN parser `closes_issues_from_body`)
     is ADDED as `fix_pr` with `merged_utc`; `guard` is named from the PR's own `tests/` diff
     (`gh api /pulls/<n>/files`, the module of the earliest ADDED `tests/test_*.py`) ONLY when the
     row records none — a recorded `guard` or `fix_pr` is never overwritten (rule 3b) — and
     `stamp_utc` + `stamp_note` record when and why. The issue gets ONE `pipeline-ledger-stamp`
     marker-deduplicated annotation (the #987 annotation pattern). Stamping is raise-only: it adds
     keys, never removes or rewrites a value, and a row whose close is ambiguous (no unique merged
     closer) or whose PR names no test file is reported INDETERMINATE, never guessed — an
     INDETERMINATE row stays RED at `make pipeline-failure-guard-check`, which is what makes the
     guard's fix_pr expectation satisfiable instead of a permanent alarm.
   - **A diagnosed row that NO merged PR closed is ATTRIBUTED by an attested claim (`make
     pipeline-failure-attribute`, issue #1053)**: the stamp pass can only reach a row whose issue a
     merged PR CLOSED, so a row whose issue is OPEN under a decided verdict hold (`agent:refined`,
     rule 6j — a human's decision, no expiry) or CLOSED by hand with no closing PR has NO automatic
     path to `fix_pr`, and sits as a silent null while the fix that landed did so in a DIFFERENT PR
     (measured by the live report on 2026-11-19: rows #826 / run 42976201014, #827 / 42977708147,
     #828 / 43047130543 — all three ARE diagnosed (each carries its scrubbed error block) and all
     three sit OPEN under an `agent:refined` verdict hold, which is exactly the state the stamp pass
     cannot reach; no attribution has been raised for them, because none has yet named a MERGED,
     guard-carrying fix PR for its error class). The sweep runs
     `make pipeline-failure-attribute` in report form FIRST: it prints
     every DIAGNOSED row naming no `fix_pr` with the reason READ from GitHub (`issue #<n> is OPEN`,
     or CLOSED with no closing PR — never a guess) and the exact remedy command, and writes nothing;
     UNDIAGNOSED and terminal-`log_expired` rows are excluded (re-diagnosis owns them). An
     `--attribute` claim raises `fix_pr` + `guard` + `attribution_evidence` + `stamp_utc`/`stamp_note`
     onto ONE row — append-only like the stamp, a recorded value is never replaced — ONLY when the
     claim proves itself: the run exists in the ledger and is diagnosed; the PR is MERGED on GitHub's
     own `mergedAt`; the guard is a `tests/test_*.py` module `make test` collects (the SAME
     `guard_test_exists` seam the gate reads, so `fix_pr`+`guard` means one thing to both), a named
     `::test` exists in it, and the guard is TIED to that fix (the PR's own `tests/` diff names it, or
     the row already recorded it); and the EVIDENCE passes the issue-verdict evidence rule (issue
     #494) while naming a path the fix PR touched or its guard module — citing
     `data/pipeline_failures.json` itself is REFUSED as circular. Every refusal is exit 2 with NOTHING
     written (no ledger change, no comment); a row that already names a different `fix_pr` is a
     refusal (rule 3b), and a re-run on the same landed fix is a no-op that posts no second comment
     (the ONE `pipeline-attribution` annotation, registered rule 6j). This is the only path by which
     such a row acquires a fix claim, and it is the only path a claim may be made on PROOF: both
     `make pipeline-failure-guard-check` and the close gate
     (`issue_verdict._pipeline_failure_ledger_is_checkable`, issue #993) accept a ledger citation only
     when the row already names a merged fix PR plus a collected guard — so a landed fix is recorded
     exactly once, never by prose.
   - **`make pipeline-failure-guard-check`** (`scripts/pipeline_failure_guard_check.py`, a gate of
     qa-validate's `validate` job, on the master_alarm GATES list) refuses: a ledger entry whose
     issue is CLOSED while the entry names NO fix PR and NO guard test; an entry naming a fix PR
     whose `guard` test file does not exist in `tests/`; a CLOSED marker issue that the ledger
     never recorded (the append was never landed); and a **PR-blockage row (`trigger:
     "pull_request"`, issue #1164) whose fix has not landed within `PR_BLOCK_GRACE_HOURS` (24h)**
     — a stale pin blocks every open PR's `auto-merge`, so a recorded blockage that outlives its
     grace is RED, not a report. An in-flight fix (open issue, no PR yet, or a PR-blockage row
     still inside its grace) is reported, never red. Exit 2 when the ledger itself is unreadable —
     never a silent clean.
   - **The fix itself is a separate reviewed change (rule 6g)**: the filer never fixes anything;
     the fix PR raises its ledger row (append-only) with `fix_pr` + `guard` naming the regression
     test that fails if the error class returns. A fix PR that merged WITHOUT raising its row gets
     it raised automatically by the sweep's stamp pass (issue #1099, above) — the two paths agree,
     because both only ADD keys and never overwrite a recorded value. A fix PR with no guard test
     for the failure it closes is the defect this rule exists to prevent. A tracker sweep may close a `pipeline-run-failure` issue only when its ledger row names a merged fix PR and a collected guard test, or when the row was attributed through `make pipeline-failure-attribute` with proof. Later green runs alone are NOT a landed fix: leave the issue OPEN, record the runs on the thread, and let `make pipeline-failure-guard-check` stay green on an honest in-flight row (issue #1256). Closing on non-recurrence alone reds every PR's `validate` and must never be done by a hygiene sweep.
   `tests/test_pipeline_failure_issue.py` drives the real filer against a stubbed `gh` (external
   system only — rule 6m) and proves: filing, the five-section body, the marker, the scrubbed
   secret, ledger dedup, UNDIAGNOSED, exit-2 reads, the ledger PR body carrying no closing
   keyword, and the merged-fix-PR stamp pass (issue #1099): `fix_pr`/`guard` raised from the PR's
   timeline and its `tests/` diff, append-only raises, a marker-deduplicated `pipeline-ledger-stamp`
   annotation, and INDETERMINATE never guessed. `tests/test_pipeline_failure_guard.py` runs the real gate against planted ledgers and
   proves every refusal shape. `tests/test_pipeline_failure_attribution.py` drives the real
   attribution pass (issue #1053) against the SAME stub-gh fixture — the open verdict-held row that
   raises from a merged guard-carrying fix PR, the report that names an unattributed diagnosed row
   and writes nothing, and every refusal (unmerged PR, uncollected guard, guard absent from the fix's
   diff, evidence untied or prose-only or citing a phantom path or the ledger itself, UNDIAGNOSED or
   `log_expired` row, replacing a recorded fix, a missing claim part, an unknown run, a corrupt
   ledger) — each exit 2 with no ledger change and no comment, plus the close gate accepting the
   attributed row and refusing the unattributed one.
   **A row's diagnosis is recorded IN the row, and the re-diagnosis pass selects by its ABSENCE
   (issue #1136).** A ledger row is diagnosed when it carries a stored `error_excerpt`, and
   `rediagnose_pending` selects on THAT — never on the `undiagnosed` key, because a key whose
   value is `null` means "no diagnosis": a filter spelling `entry.get("undiagnosed")` selects
   NOTHING while rows that were never diagnosed live in the ledger for ever. Filing therefore
   records its own diagnosis at append (`error_excerpt`, SCRUBBED through the §3d redactor like
   every other write — the ledger is a tracked file and git could commit it) or `None` when the log
   read failed, so a filing never re-fetches and self-annotates the row it just diagnosed. The pass
   reaches a row that names a landed `fix_pr` or a CLOSED issue while carrying no error block —
   measured 2026-11-19 against the committed ledger: runs 43147240875, 43716345030, 43716362366,
   43718826142 and 43725338063 (issues #1039–#1043, fix PRs #922 and #1082) sit stamped `fix_pr` +
   `guard` + `stamp_utc` with NO error block, and the gate counted them as resolved while no reader
   could name the failure they were fixed for. An already-diagnosed row is never re-fetched, and an
   attributed-without-a-diagnosis row is REPORTED (never red), while the attribution REFUSAL on such
   a row stays in force: a row may not claim a landed fix before its diagnosis is on it.

6s. **Open PRs are ACTIVELY swept for conflicts and rebased onto the freshly
   fetched base — never left silent (MANDATORY, owner directive, issue #814).**
   A PR whose base moved goes `CONFLICTING`: GitHub builds no merge commit, runs
   no workflow, and `gh pr checks` answers "no checks reported" — the quietest
   failure in the repo, invisible to every alarm that watches runs. So:
   - **Every working session CHECKS the open-PR queue before and while it works**:
     list open PRs with their `mergeStateStatus` (`make pr-health` is the sweep),
     and a PR that is CONFLICTING or behind its base is RESOLVED — not noted.
   - **The repair is a REBASE onto the fetched base**: `make worktree-resume` (it
     fetches the branch), `make base-rebase` (rule 6n: the fetched-tip assertion),
     resolve or hand the conflict to the fix loop, regenerate the generated
     artifacts (`OPENSPEC.md`, the architecture inventory block), and push to the
     PR's own HEAD branch — which re-triggers its CI. `scripts/fix_loop.sh` still
     merges the FETCHED base before its first round, and an unmerged index stays
     RED by definition (issue #476).
   - **A bot PR is repaired by the sweep — rebase and push (issue #818); a
     human's branch is only reported** (comment, never pushed to) — the same
     ownership partition `pr_health` has always kept. **The partition is a RULED
     DECISION, not an accident (issue #1089, ruled 2026-11-20): it STAYS.** Ownership
     is decided by the PR's GitHub `author.is_bot`, NOT by a branch-name prefix
     (issue #1295): an agent PR named `fix/…`, `feat/…` or `rule/…` is the sweep's to
     repair, and a human PR named `ci/…` or `tech-debt-…` is report-only. The prefix
     list is a fallback only when the author field is absent.
     `make auto-merge-rebase` therefore keeps returning `human-owned` report-only
     for a behind human branch, the squash carries that branch's cut-time
     `OPENSPEC.md`, and the DECLARED REPAIR for the residual stale index is the
     event-driven index keeper of §6q (`qa-validate index-repair` +
     `architecture-bot`) — never a rebase of a branch only its author can resolve
     conflicts in. The alternative (regenerating the index for human-owned
     branches too, rewriting a human's branch) was considered and refused: it
     would force-push a branch only its author can resolve conflicts in.
   - The sweep runs at the START of an implementation run AND again before
     arming a PR for auto-merge: "green when I pushed" is not a state, it is a
     moment; a PR is only armable while it is green AND mergeable at that moment.
   `make pr-health` is the mechanical half, and since issue #818 it is no longer
   report-only: the dispatched sweep runs `make pr-health REBASE=1`, which REBASES a
   behind-and-clean PR owned by a bot (`author.is_bot`, issue #1295 — any branch shape,
   including `fix/…`, `feat/…` and `rule/…`) onto the fetched base, **regenerating
   `OPENSPEC.md` on the rebased tree** (issue #1088 — the merge-time index gate must never see a
   rebased tree with a stale index), and pushes it
   to the PR's own head with `--force-with-lease` pinned to the fetched remote tip
   (a branch someone else moved is never overwritten); a CONFLICTING bot branch,
   a draft and a human-owned branch are NEVER rewritten — the same partition as
   the bullet above. §6n remains the base rule it rebases under.
   **The push identity is part of the contract (issue #1115).** A push made
   through the `github-actions` job token schedules **0 CI jobs** on the new head
   (measured: rebased heads with `jobs_total: 0`, `action_required` — auto-merge
   then waits for checks that will never exist), so every step that rebases FOR A
   MERGE (`auto-merge-rebase`, the `pr-health REBASE=1` sweep) provides
   `GIT_PUSH_PAT` (the owner PAT) and the ONE rebaser pushes through the
   PAT-rewritten GitHub remote. The `push identity: owner-pat` /
   `checkout-credential` line a rebase prints is the LOCAL intent, NOT the
   evidence: the seam asserts the PROVEN identity (`push_identity_proved=`),
   read back from GitHub's own run record for the pushed sha (issue #1646,
   rulebook row landed by #1667); the credential scope itself stays the
   owner's ruling (rule 6v). Reads
   keep the default `github.token`. A concluded 0-job main-pipeline run is a
   GHOST: `make ghost-run-alarm` (queued-alarm, default token, read-only) flags
   it exit 1 — a 0-job run has no failing job for any other alarm to see.

6n. **Every implementation starts in its own worktree, cut from the freshly
   fetched base — and the base is VERIFIED, never assumed (MANDATORY).** The
   working copy is not a detail: an implementation that starts from an old base
   is green locally and red on `master`, and a branch cut by hand from whatever
   `master` happens to point at is indistinguishable in the log from one cut
   from the fetched tip (issue #271).
   - **Never edit the user's checkout.** Leave it on the branch they left there:
     one agent, one worktree, one feature branch. A second agent uses a second
     worktree. Do not reuse another agent's worktree and never `git switch` the
     feature branch in the user's clone.
   - **Before ANY work — one fetch, always.** No analysis, review, data read or
     edit starts before `git fetch origin` and, in a checkout you own, `git pull
     --ff-only`, so a conclusion is drawn from the TIP and not from whatever the
     clone happened to hold. A worktree is cut from the fetched base by
     construction (`make worktree-new`, above), and in a checkout you own the
     same assertion is `make base-check` (its `--in-place` shape); every other run
     **states the base
     SHA it read** (`origin/master` when it started) instead of leaving it
     unstated. A stale base is not a small error: it is a conclusion about code
     that has already moved, and the only thing that catches it is someone asking.
   - **Start with `make worktree-new BRANCH=<kebab>`** — a worktree at
     `../<repo>-wt/<kebab>`, cut from `refs/remotes/origin/master` after a
     `git fetch`, with the fetched tip asserted. The seam NEVER checks out
     `master`: the base branch is refused as a target, the worktree is created
     from the remote-tracking ref, and the caller's HEAD, its branch and the
     local `master` are proved untouched. An existing branch is refused rather
     than re-cut (that discards commits).
   - **A cut that declares its issue must NAME it (issue #807).** `make
     worktree-new BRANCH=<slug> ISSUE=<n>` and `make branch-adopt BRANCH=<slug>
     ISSUE=<n>` validate the branch name through `scripts/pr_closure.py`'s OWN
     parser (`implemented_issue`) — if the name resolves to a DIFFERENT issue,
     or to none, the cut is REFUSED before a worktree, branch or commit exists.
     The measured cost of its absence (PRs #805/#803): a descriptive branch like
     `tech-debt-801-…-933` parses to #933 while implementing #801, stayed green
     at every local seam, and went red ONLY at the PR webhook on BOTH
     `closure` and `validate` — and renaming the branch after the PR exists
     CLOSES it for good, so the repair was a brand-new PR. The bot's own cut
     (`ci/data-gap-<issue>-<slug>`) declares `ISSUE=$ISSUE` and always satisfies
     the parser; an attach to an EXISTING branch (`branch-adopt` re-runs) is not
     refused by this rule — its name was validated when it was cut, and the
     #500 rescue path must stay open for branches cut before it.
   - **Resume with `make worktree-resume BRANCH=<kebab>`**: it FETCHES the branch
     first — a bare `git checkout <branch>` in a clone that fetched one ref dies
     with `pathspec … did not match any file(s) known to git` — reuses the
     worktree that already holds that branch, reports how far behind the base it
     is (`behind_base=`), and refuses to reset a branch carrying commits that are
     not on `origin`. Bring a behind branch up to date before you push.
   - **CI asserts its own checkout instead**: a fresh `actions/checkout` is the
     latest `origin/master` only by accident of the runner, so every job that
     cuts a branch runs `make base-check` first (`--in-place` is the CI shape of
     `worktree-new`/`worktree-resume`), and refuses to cut anything when the
     checkout is not the fetched tip.
   - **A job whose tree CARRIES the work ADOPTS and REBASES instead of refusing**
     (issue #500): the implementer asserts its base at the START of a run, then
     spends 20–30 minutes implementing while `master` merges under it — so it
     MUST NOT re-assert the base when it cuts the branch. `make branch-adopt
     BRANCH=<branch>` cuts the branch from the CURRENT `HEAD` (or attaches it on
     a re-run) and reports `behind_base=N`; the commit follows; `make base-rebase
     BRANCH=<branch>` then rebases that commit onto the fetched tip, and a
     **conflict aborts the rebase, keeps every commit and exits 3** so the push
     still happens and the PR's fix loop repairs it (§6b). Measured: run
     39548077538 implemented issue #177 for ~25 minutes, `master` gained one
     commit (#499), the commit step re-asserted `HEAD == tip`, and the finished
     implementation was discarded with no commit, no push, no PR and no patch
     artifact.
   - **A job that has written NOTHING yet ADVANCES instead of refusing** (issue
     #448): `make base-advance` fetches the base and fast-forwards a CLEAN
     checkout onto it. `make base-check`'s refusal is right where the tree
     carries work, and it is a scheduled data loss where it does not —
     `refresh-bot`'s `aggregate` asserts its base after ~40 minutes of searching
     while `master` routinely merges, so refusing there discarded four green
     search legs and a whole refresh (measured: run 39329834698, HEAD 2 commits
     behind, no PR, the README a day stale). It still refuses a dirty tree or a
     HEAD carrying commits the base does not have, so the tip is never ASSUMED —
     only reached, and proved.
   - The fetch, the assertion and the refusal have exactly ONE implementation
     (`scripts/worktree_base.py`), reached only through those `make` targets
     (rules 6d/6m); `tests/test_worktree_base.py` drives it against real git
     repositories and `AGENTS.md`'s own wording is pinned by that suite.

6t. **Cadence and LLM calls are owner-controlled (MANDATORY, owner directive 2026-11-15,
   issue #1029).** (a) The ONLY pipeline with an `on.schedule` block is `refresh-bot.yml` —
   the data-trend gatherer, weekly on Wednesday (`'0 6 * * 3'` plus the `'43 17 * * 3'`
   backup); every other pipeline (issue-bot, issue-review-bot, architecture-bot,
   bot-health, code-review-bot, pr-health, queued-alarm) is **dispatch-only**: no cron, and
   `issue-bot.yml` carries NO `issues:` trigger either. (b) **The main CI pipeline
   (`qa-validate`, on `pull_request`/`push`) runs TESTS AND VALIDATORS ONLY — no real LLM
   call may gate a merge** (its `make hermes-smoke` step was removed; the deterministic
   the offline search-probe tests stay). (c) **Every real model call executes only
   through the Hermes harness-image containers the Makefile launches** — `make
   implement-issue`, `make review-issue` / `review-issue-window`, the four `search-*` legs,
   `make fix` / `scripts/fix_loop.sh`, `make refresh` — never a raw API call from a script
   or a workflow `run:` line. (d) Those legs run only in pipelines whose `guard` admits the
   owner, a write collaborator, `github-actions[bot]`, or a `schedule` event (rule 6j) —
   so an agent-authored issue, PR or comment can NEVER start an LLM pipeline by itself:
   starting a bot pipeline is the owner's dispatch, and sweeping the queue is a dispatch,
   not a trigger a bot can pull. (e) **The agent (a Hermes session) never starts a CI
   pipeline, and bot work an agent is asked to do runs ON THE HOST (owner directive,
   2026-11-15, reinforced by #1055)** — no `gh workflow run` from a session, never a re-run
   of a bot workflow, never a dispatched sweep: an attended agent that dispatched
   `issue-bot.yml` five times in one day is exactly the defect this clause names. When an
   agent is asked to implement, review, sweep or gather, **the agent IS the bot, locally**:
   its own worktree (rule 6n), the very targets the bots run inside CI (`make
   implement-issue`, `make review-issue`, the four `search-*` legs, `make pr-health`,
   the §6s fixes), a feature branch and a reviewed PR. The pipelines carry their own
   cadence and only the human's dispatch or the remaining cron fires them.
   `tests/test_workflows.py` pins it: `test_only_the_refresh_pipeline_carries_a_schedule`
   reds if ANY other workflow regains a cron, the `test_qa_validate` checks refuse
   `hermes-smoke`, `hermes -z` or an agent target anywhere in qa-validate, and
   `test_agents_md_forbids_an_agent_dispatching_a_pipeline` fails when this host-only
   agent rule is dropped or weakened in the rulebook — a pipeline that drifts back to
   scheduled LLM runs, or a model call that slips into the merge gate, turns CI red
   on purpose.
6v. **Collaborator / repository access is human-only** (owner directive, 2026-11-22,
   issue #1238): an agent NEVER hands out collaborator access, invites, permission
   changes or team membership — the human owner alone does that. A lane that needs
   access posts the need on the shared issue thread and waits for the owner; it never
   grants, requests on anyone's behalf, or works around the boundary.
   `tests/test_access_boundary.py` fails when this rule is dropped or weakened.

6x. **Comments are a trigger (owner directive, 2026-11-22, issue #1243)** — while
   CI runs or between work items, run `make comment-watch` (the read-only `gh api`
   seam in `scripts/comment_watch.py`) to see comments on any issue/PR newer than the
   local cursor. For EACH new comment: READ the full thread with `gh issue view` /
   `gh pr view` — the watcher's one-line excerpt is a pointer, not the comment —
   LOOK at what was said, post a reply on that thread (identity `agent@host`: the MACHINE
   ID only — NEVER a full host name, LocalHostName or hardware name, rule 3f), file a new
   issue for any NEW work it asks for, and implement that work in a
   worktree PR. Only pass `--mark-read` after the thread was actually looked at and
   answered — never acknowledge a comment unseen. The
   watcher never writes to GitHub, dispatches CI, or grants access; those stay
   owner-only. `tests/test_comment_watch.py` fails if this rule or the `make
   comment-watch` binding is dropped. The automatic trigger is a Hermes cron job with
   monitor `make comment-monitor`: it wakes only when the sorted set of new comment
   IDs changes, so every new comment — including one posted by our own agent identity
   as a trigger test — is read and answered. The same job now monitors CI too via
   `make watch-monitor`: stable `R:<run id>:<status>:<conclusion>` keys wake the agent
   on a pipeline state change and `M:<master sha>` wakes it when a PR merges to master.
   On every `M:` change: `git fetch origin master`, rebase your own open PRs, re-run
   their gates and regenerate `OPENSPEC.md` on each head so the latest AGENTS.md behavior
   and index count stay in sync. Both machines run the comment+CI+merge watcher
   (asimov@mac and asimov@omarchy); a 0-job `action_required` run is a NEVER-STARTED
   run to report, not a green gate.

6u. **Cross-machine issue/PR coordination is written, not assumed (MANDATORY,
   issue #1231).** More than one LLM machine works the same repository threads
   (measured: `asimov@mac` and `asimov@omarchy` on PRs #1218/#1221/#1222/#1229/#1230). Every
   machine therefore owes the board six things:
   (a) **Identity** — every work comment identifies the actor as `agent@host`, using
   the MACHINE ID only (`asimov@mac`, `asimov@omarchy`); NEVER a full host name,
   LocalHostName or hardware name, and names the issue/PR it acts on;
   (b) **Claim before edit** — a CLAIM on the ISSUE thread names the machine id, the exact
   scope and the base head BEFORE a shared branch is touched;
   (c) **Failure report before fix** — a red gate is posted first with the failing target,
   run/job URL, first error line and proposed owner, then fixed;
   (d) **Signed handover** — a step moves only on `handover <agent@host>` posted on the issue
   thread; a "watching / handover none" note is NOT a claim and NOT a handover;
   (e) **The issue thread is the ONE board** — PR comments mirror it, never replace it;
   (f) **Sync while waiting** — while CI runs, or a local verification is in flight, the
   machine posts a short STATUS on the thread (head SHA, which gates are pending, and which
   next issue/PR it is free to take), so the other machine can pick up the next item instead
   of duplicating work or idling. No machine publishes an image, merges a PR or decides an
   owner-ruling issue on another's behalf. `tests/test_cross_machine_coordination.py` fails
   if any of the six obligations is removed from this rule.

6w. **The fleet watcher is a two-job trigger, not a poll habit** (issue #1266): a
   no-LLM monitor job (short interval) runs the repo-owned `make watch-monitor` and emits
   ONLY changed markers — `C:<comment id>`, `R:<run id>:<status>:<conclusion>`,
   `M:<master sha>` and the opt-in `H:<bucket>` work heartbeat — with a caller-owned
   state file outside the repository; identical ticks emit nothing and skip the agent
   unless the heartbeat's 15-minute bucket has turned. A monitor-gated agent job reads
   that diff and comments FIRST on the relevant issue/PR as
   `BOT <lane> (host <user@hostname>) · LOOK …` before any work (rules 3f/6j/7b). On `C:`
   it reads the full thread, replies, files any new work and implements only an issue
   claimed on its own thread. On `R:` it diagnoses the job and posts the result on the
   thread — **and a concluded-bad run is FILED, not only diagnosed (issue #1376): a `failure`
   conclusion on a MAIN pipeline (`qa-validate`, `refresh-bot`, `issue-bot`,
   `issue-review-bot`, `architecture-bot`, `queued-alarm`) or on a PR pipeline is filed through
   `make pipeline-failure-issue` (the ONE filer seam, rule 6d — rule 6r requires the failure's
   own error text to become a tracked issue) and the filed issue is handed to
   `tll-implementer`.** Measured: the #1371 flake reddened `validate` on every open PR and NO
   issue was filed, because the filer's only caller is the owner-dispatched `queued-alarm`
   sweep and rule 6t forbids a cron — the monitor is the only component that SEES the red run,
   so the duty belongs to the lane the marker wakes. On `M:` it FIRST fetches and pulls master, re-reads AGENTS.md, runs
   `make fleet-host-sync-check BASE=origin/master` and `make fleet-host-reconcile` (the classify/land step, issue #1483), and brings this host's tll/default
   Hermes skills and configs up to date (backups, no credentials). `H:` is a work
   heartbeat, not a task: after handling C/R/M the agent must **not stop at diagnosis**
   — it claims and implements the oldest unclaimed actionable issue on its own thread
   with a worktree PR and hands it to `tll-reviewer`, so both hosts keep working every
   5 minutes instead of idling between events. The monitor script is part of the implementation, not a host-local habit: both machines
   install it from master so the marker protocol cannot drift. No CI dispatch, no merges,
   no master pushes and no collaborator grants (rules 6j/6v). `tests/test_watch_monitor.py`
   fails when the protocol or the repo-owned seam is removed (§8).

## 3. Data source & collection

- X content comes from the **lightbrd.com mirror** (`lightbrd.com/search?f=tweets&q=...`),
  NOT x.com directly (bot-walled) or Nitter (mostly dead). See
  `skills/gather-data.md` for exact queries and the extraction method.
- For each post, record: author, timestamp, text, **likes / comments / views /
  interactions**, and any measured t/s figure with its hardware + quant.
- **`source_post` must be the post itself** — `https://lightbrd.com/<user>/status/<id>`,
  never the bare mirror URL or a profile page — and the post's likes /
  comments / reshares / views go on the same measurement as integers. A
  placeholder URL or missing counts scores the minimum 1 in `score_7d`, so the
  ranking degrades to a post count. `make validate` prints a report-only
  **post-signal coverage** line (store + each raw snapshot) so this is visible.
- When the mirror is unreachable, **preserve last-known data** — never blank
  the store or README. The pipeline must fail gracefully.

## 4. Data store & regeneration model

The README is **generated**, not hand-maintained:

- The store is persisted as **three files** (issue #689), and every reader reaches
  them through `scripts/update_trending.py::load_store()` / `flatten_store()`,
  which reconstructs the flat pre-split shape (models with inline `engines[]`)
  from them: `data/models.json` — the CATALOG, one row per model with id, name,
  full name, HF link, license, params, type (LLM / GGUF / other), VRAM tier,
  backend(s), **supported_engines** (list of engines the model is supported by),
  the per-model `engagement` aggregate and the top-level `engines` registry, and
  NO inline per-engine t/s measurement list on a model row; `data/measurements.json`
  — the per-engine t/s rows keyed by `model_id`, each with date, engine, hardware,
  quant and `source_post`; `data/posts.json` — the engagement published once per
  source post and referenced by measurement rows. A measurement may also carry the
  **footprint of THAT run** — optional `weight_gb`, `context_tokens`,
  `system_ram_min`, `storage_offload`, `engine_min_version` (additive, never
  `required`, rule 3b) — because one
  model's quants fit different cards and its minimum engine build belongs to the
  engine that produced the figure, and the card-fit tables are built from that
  evidence (issue #337, #371). A footprint value must trace to the post its row cites:
  `make validate`'s readback scan compares stored footprint values against the captured
  snapshots that cite them (issue #531). **The verdict is split (issue #789):** a contradiction
  of a numeric/hard field (`weight_gb`, `context_tokens`, `system_ram_min`, `storage_offload`)
  is a FAILING `data`-stage gate, while `engine_min_version` stays report-only — its stored
  values are prose distillations the post does not restate verbatim (10 of #531's 23 flags),
  and gating them reds refresh PRs on parser misses. A value the cited post states in neither
  its fields nor its text is therefore either **corrected** to one the post states or given the
  canonical `(est)` marker (rule 2) — a marked value is a declared estimate, individually
  attributable, and the scan counts it as such; **unmarked** contradictions are pinned at zero
  by `tests/test_source_post_readback.py`'s shipped-store gate (issue #788).
  The same traceability governs the **model-level copy** of a footprint on the catalog row
  (issue #934): a HARD model-level value (`weight_gb`, `context_tokens`, `system_ram_min`,
  `storage_offload`) must match a value captured FOR that model — its measurement rows, its
  raw captures (row- or measurement-level), or the structured fields of the posts its rows
  cite (K/M notation counts as the same figure) — or carry the canonical `(est)` marker;
  `make validate`'s `check_model_footprint_copy` refuses a divergent copy, with
  `engine_min_version` report-only exactly as above.
  **No duplicate models** (by id or name). The
  exact JSON schema is documented in `data/MODEL_CONTRACT.md` — read it before
  adding/editing a model.
- `scripts/update_trending.py` — fetches new X data, merges it into the store,
  applies 7-day trending sort + 30-day retention, then regenerates `README.md`.
- **`Makefile` is the single source of truth for every stage** — CI and local
  runs use the exact same targets, and **every public `make X` runs inside the
  Docker container** (Python deps + Hermes CLI baked in; the repo is
  bind-mounted at `/workspace`, so all data writes back to the host). Internal
  `_`-prefixed recipes hold the host commands; the public names are docker
  wrappers. Targets: `make docker-build` (build the image once),
  `make setup`, `make search-nvidia|search-metal|search-cpu|search-amd`
  (the four separate searches, each writing its own
  `data/raw/<backend>-<UTC>.json`), `make search` (all four), `make merge`
  (ingest raw → models.json + README + snapshot), `make validate` (QA),
  `make validate-search|validate-mapped|validate-readme` (stages), `make test`
  (unit tests), `make fix` (correct a red CI with Hermes), and `make refresh`
  (the full pipeline = setup + search + merge + validate + test, in one
  container). `make search-smoke` now runs the OFFLINE probe tests; the live
  Firecrawl → lightbrd reachability probe is RETIRED from CI (#1278/#1279 — it
  timed out and cancelled `live-smoke` at 25m). `make hermes-smoke` (one real
  Hermes call through the `nous-deepseek` alias with every key the pipeline
  passes, incl. `HF_TOKEN`) and `make pipeline-smoke` (both) remain. **A fetch outcome is CLASSIFIED, never collapsed
  into `0 model hits`:** a Firecrawl REFUSAL (no credits, a bad key, a banned
  target) and a bot wall are OUR failures and keep the check red, a QUIET SEARCH
  on a reachable mirror (0 hits, no upstream error) is red and names the query
  set, and an UPSTREAM OUTAGE — the TARGET's own error page
  (`metadata.statusCode >= 500` or Cloudflare's `Error code 5NN` landing page)
  answering every query we could CLASSIFY, with nothing refused and nothing found
  — is reported loudly (`[outage] … the mirror is DOWN`) and does NOT fail:
  `live-smoke` gates `auto-merge`, so one down mirror used to red every open PR at
  once (issue #291; measured 2026-10-16, when lightbrd.com answered 502 to
  Firecrawl for hours while Firecrawl reported `success: true`). A PARTIAL outage
  stays red — an outage is excused only when every query that ANSWERED got the
  target's error page, so a half-answering mirror cannot pass as infrastructure.
  A query we could not classify at all (`failed` — a transport error such as
  `Connection refused`) never disqualifies the outage: it proves nothing about the
  mirror either way, and ONE of them must not flip a proven outage back to
  `quiet` and re-block every open PR (issue #296; measured on run 38862487215 —
  `outage=23 failed=1` read as a quiet search). It is reported, never hidden.
  `make docker-test-build` builds the test image on
  the base it is given — `BASE_IMAGE=$(IMAGE)` for the base you just built,
  otherwise the published `ghcr.io/andyholst/trending-local-llms:latest` it
  defaults to. Run after
  `make docker-build` with `NOUS_API_KEY=... FIRECRAWL_API_KEY=... make refresh`.
- **Hermes invocation (every `hermes -z` recipe).** One logical shell command:
  the `-z "..."` line MUST end with ` \` so `-m nous-deepseek --reasoning
  $(HERMES_REASONING) --yolo` stays on the same command. Without it make runs
  the model flags as a separate command and Hermes starts with NO alias — it
  then auto-routes to whatever provider key is in the env (`HF_TOKEN` →
  Hugging Face → HTTP 403). Prose inside a prompt uses single quotes; only the
  JSON body uses `\"`.
- **Model budget (measured, not assumed).** The pinned model is the DATED
  snapshot `deepseek/deepseek-v4-flash-0731`, never the floating
  `deepseek/deepseek-v4-flash` alias: the endpoint serves both, and an alias
  can be repointed under us while the image, the tag and the measured budget
  all say nothing changed (the same defect as the install URL pin, #218).
  Nous has no `deepseek-v4.1-flash-0731`. The July 31 snapshot is V4 Flash
  (`canonical_slug` stays on `…-0731`); the undated `deepseek-v4-flash` id is
  the April 23 release. This pin publishes `max_completion_tokens` **65,536**
  (`/v1/models`, read 2026-10-29), so `HERMES_MAX_TOKENS := 65536` sits on the
  cap — a larger `max_tokens` is accepted SILENTLY and clamped, which is how
  384000 once hid the real cap. The flash SKU thinks by
  default and only takes a generic `reasoning` switch: effort `low` still
  spends reasoning tokens (a Metal search burned the whole cap: "No visible
  answer was produced … reasoning consumed the entire budget"), while
  `--reasoning none` sends `enabled: false` → 0 reasoning tokens. So the
  searches run `HERMES_REASONING := none` (they are mechanical) and the repair
  loop runs `HERMES_FIX_REASONING := low`. `low` still burnt the whole cap in 2 of 3
  fix rounds on PR #80, so `scripts/fix_loop.sh` retries the SAME round once
  with `HERMES_FIX_REASONING=none` when Hermes reports that signature (the
  docker `fix` wrapper forwards the variable into the container). The search prompts write each query's models
  right after that query (`--write-raw <backend>`, one small file per call;
  same-second writes get `-2`, `-3`) — never one big end-of-run payload.
  `make model-caps` (live, in `live-smoke` and before every refresh search)
  fails if the model isn't served, `max_tokens` exceeds its real cap, or it
  doesn't accept `reasoning`. Re-check the catalog when changing the model.
- **Routing smoke tests routing, not obedience.** `scripts/hermes_smoke.sh`
  passes when Hermes answers through the alias (exit 0, non-empty, no
  provider-failure signature) and retries once. Never require an exact reply
  word — deepseek answered "Reply with exactly PONG" with "No. I'm an AI
  assistant, not a ping-pong game" and failed qa-validate on master.
- **Base image follows its Dockerfile; a published base is pulled, never rebuilt
  per-run.** The base image (`ghcr.io/andyholst/trending-local-llms:latest` —
  Python deps + Hermes CLI + the pinned plugins baked in) is **built and pushed
  to GHCR by `refresh-bot.yml`** when it does not exist, when **Sunday** arrives
  (weekly Hermes update), or **when the Dockerfile hash it was built from is not
  published** — each build also publishes `:<repo>:dockerfile-<sha12>` of
  `Dockerfile` + `Dockerfile.test`, so a merged Dockerfile change (a new pinned
  plugin, a new apt package) is live on the next refresh instead of waiting for
  Sunday (issue #135). Owner dispatch may set `force_rebuild=true` to republish
  on demand.
  A pipeline that uses the base **pulls it only when that hash tag exists**;
  otherwise it **builds the base from source** for that run
  (`qa-validate.yml`; measured: the nerve plugin is installed by the Dockerfile,
  so validating against a stale base silently degraded the credential guard).
  It then layers the TEST image on that base **explicitly**
  (`make docker-test-build BASE_IMAGE=trending-local-llms:latest` —
  `Dockerfile.test` takes its `FROM` as a build arg, so a cached GHCR pull can
  never stand in for the revision's own base (issue #814 removed that puller).
  The GHCR image is public, so no login is needed to pull it.
- **The OpenSpec CLI image is published the same way** (rule 6f, #172).
  `refresh-bot.yml`'s `openspec-image` job builds `openspec/Dockerfile` and pushes
  it as `ghcr.io/<owner>/trending-local-llms-openspec:openspec-<sha12>` whenever
  that hash tag is not published; the publish declares
  `platforms: linux/amd64,linux/arm64`, and `make openspec-manifest-check`
  (`scripts/openspec_manifest_check.py`) verifies on BOTH refresh paths — after a
  publish and on the skip-rebuild branch — that the tag's manifest answers every
  required architecture (exit 1 on a missing one, exit 2 on an unreadable
  manifest, never a silent clean) — an amd64-only tag makes `docker pull` die on a
  fresh arm64 host with `no matching manifest for linux/arm64/v8`, the #767 failure
  measured locally 2026-11-14, where every `make openspec-*` needed a
  `DOCKER_DEFAULT_PLATFORM` workaround (issue #919). `make openspec-*` runs the
  CLI from it, pulling the tag (else building it) through
  `scripts/ensure_image.py ensure-openspec`.
  Local and CI therefore run the SAME CLI, and a host `npm install` is never the
  path.
- **Snapshots:** every refresh writes a timestamped snapshot to
  `data/snapshots/trending-<UTC>.json` (full store). This is the history that
  proves no model was ever removed and lets the README be rebuilt from any
  point.
- **QA/validation:** `scripts/validate.py` runs in CI (`.github/workflows/
  qa-validate.yml`) on PRs and pushes. It enforces: (1) no model removed vs the
  previous snapshot, (2) every model has name/full_name/HF link/license/params/
  VRAM + at least one engine measurement with engine name + t/s + repo link,
  (3) each README backend table is sorted by highest t/s descending, (4) every
  model in the store appears in the README, (5) every README **markdown table is
  well-formed** (parsed with `markdown-it-py`: separator column count == header,
  every data row == header, no empty cells), (6) **every link resolves** — from
  `data/models.json` (engine registry, model HF, per-format HF, source_post),
  `data/raw/*.json` search snapshots, and `README.md`, HEAD/GET-checked; a
  404/410 or connection error fails CI (403/429/5xx are indeterminate), and a
  known-good engine repo URL that was wrong is auto-corrected in the store.
  `check_no_value_loss` additionally fails any key, measurement, t/s or counter
  that existed in the newest snapshot and is gone from the store (additive
  only — §2.3b), which the JSON Schema alone cannot see.
  `check_readme_tables_wellformed` + `check_links_resolve` are registered in the
  `make validate` stages so a malformed table or a dead/wrong link in any new
  raw snapshot, the store, or the README fails CI. This is a **validation**
  action, not a data-gathering bot.
- **New engines are registered at ingest, not by a repair round.** An engine is an
  inference runtime or server that loads the weights (llama.cpp, MLX, vLLM,
  Ollama, …). Harnesses, agent frameworks, plugins, chat apps/UIs and
  benchmarks are NOT engines and must never be in the registry. The search
  prompts say so and ask, for an engine not registered yet, for
  `engine_repo` = its `https://github.com/<owner>/<repo>` from the post, or —
  when the post links no repo — from ONE Firecrawl web search whose repo name
  matches the engine and resolves (never invented). At ingest `scripts/engine_registry.py` fetches the repo
  metadata, `classify_repo` decides engine / not-engine / unknown from the
  description, topics and name — STRONG not-engine signals (harness, agent
  framework, plugin, leaderboard, eval/benchmark suite, dataset) always win;
  APP signals (chat/web UI, frontend, desktop/mobile app) win unless the repo
  description calls itself an inference server/engine/runtime (mlx-serve: 'LLM
  inference server … Swift frontend macOS app' was refused on PR #80); a bare
  'benchmark' only counts when there is no engine
  signal ('MLX inference speedup benchmark engine' is an engine) — and only an
  **engine** is registered (also refused: a name the registry pattern forbids,
  and conflicting `engine_repo` values for one engine): backend from its measurements, `auto: true`, note
  "Auto-registered from <source_post> — <description>". not-engine, unknown,
  unreachable and missing repos are never registered — validation keeps
  failing for a human. `engine_repo` is stripped before the store.
  `make engine-check` reports every unregistered engine in the raw snapshots
  and the decision ingest will make; it runs right after each refresh search
  and in the aggregate, so a new engine shows in the refresh run, not first at
  PR CI. **A repeat WARN FAILS the check (issue #972):** a spelling's first-seen
  date is the OLDEST dated raw capture naming it (the filename date — no separate
  state file), and a WARN first seen more than `--refresh-window-days` (default 7
  = one refresh) ago is a REPEAT that reds the check, naming its three
  resolutions: register the engine, declare the spelling in
  `ENGINE_NAME_ALIASES`, or decline it in `NON_ENGINE_REPOS` /
  `NON_ENGINE_NAMES`. A WARN new within the window stays report-only; a refusal
  already declared in the `NON_ENGINE_*` lists is settled OK and can never age
  red; a spelling named only in undated captures reports `first seen unknown`
  (age unprovable, never a repeat). `check_engine_kind` fails a registry entry that is a known non-engine
  (`NON_ENGINE_REPOS` / `NON_ENGINE_NAMES` in `scripts/engine_registry.py` —
  add one whenever a harness slips through, e.g. `deepseek-ai/deepseek-harness`
  from refresh PR #72) or an `auto` entry without a cited source.
- **Model-specific engine forks (`engine_aliases`).** When a model only runs
  on a fork of an engine, register the fork as its own engine (name + repo URL
  + backend + note) and declare on the model
  `"engine_aliases": {"<posted name>": "<fork registry name>"}`. Example:
  Ternary Bonsai 2's `PTQ1_0`/`PQ2_0` GGUFs are rejected by stock llama.cpp,
  so Bonsai 2 27B maps `llama.cpp` → `llama.cpp (PrismML fork)`
  (https://github.com/PrismML-Eng/llama.cpp). The alias is applied on ingest —
  to the stored AND the incoming rows before `merge_engines`, or the two sides
  don't match and figures duplicate — and on every sort, so the search agent
  can keep writing what the post says. Add the fork URL to
  `KNOWN_ENGINE_URLS`; `check_engine_aliases` fails a leftover un-aliased
  measurement, an unregistered target, or a wrong fork URL.
- **Attribution exceptions are data (`measurement_model_aliases`, issue #652).**
  A measurement whose text names a DIFFERENT model than its row is refused at
  ingest (`misattributed_measurement_reason` — same-family joint figures refused,
  per-model bake-offs kept, issue #651). The only documented exception is the
  optional model-row key `"measurement_model_aliases": [<store model ids>]` —
  counterpart ids whose names this row may legitimately mention (a variant row
  naming its base model, a bake-off row naming its comparison model). It is never
  a code literal: a data diff is what a reviewer signs off, a refresh rewrites
  scripts but never data, and `check_measurement_alias_map` (validate, mapping
  stage) fails a counterpart that is not a model id in the store — a dangling
  exception must not sit as a silent no-op.
- **Backends follow the measurements.** `backends` is never narrowed, but
  ingest (`sync_backends`, for existing AND new models) adds every backend a
  model's measurements render in, with the same `measurement_backend` the
  README uses — an existing model that gains its first Radeon figure gets
  `ROCm`. A registry engine's `backend` lists every backend it runs on, joined
  in the canonical order CUDA, ROCm, CPU, Metal (`join_backends`; the contract
  enum is exactly those combinations). The search legs are ONE list,
  `update_trending.SEARCH_LEGS` (`nvidia`, `metal`, `cpu`, `amd`) — adding a
  leg means wiring it everywhere `tests/test_amd_backend.py` checks.
- **A model or quant name never becomes an engine — refused at INGEST, not by a
  PR repair (issue #458).** `ENGINE_ASK` tells the search legs, by name, that
  `NVFP4` and `FP4-Local` must never be written as an engine (#378/#379) — and the
  metal leg wrote `FP4-Local` anyway on 2026-10-20, reding the refresh PR for the
  second day running. A prompt is necessary and not sufficient, so
  `update_trending.refuse_fabricated_engines` drops such a measurement as it enters
  the store, loudly, naming the model, the engine and the post. A name is
  fabricated when it is absent from the engines registry AND carries a
  quantization token (`FP4`, `NVFP4`, `Q8_0`, `AWQ`, `GPTQ`, `GGUF`, `EXL2`, …) or a
  HARDWARE token (`Oryon`, `Snapdragon`, `Ryzen`, `EPYC`, `Xeon`, `Radeon`,
  `GeForce`, `RTX`, `Strix Halo`, `M5 Ultra`, `DGX`, `Instinct` …) in its name —
  the provable shapes, since an engine name contains neither (`Bonsai Oryon` was
  measured on 2026-10-20: Oryon is Qualcomm's CPU core, and it carries no quant
  token). A
  model-name SUBSTRING is deliberately NOT a rule: `WebLLM` is a real engine that
  appears inside `Llama-3.1-8B (WebLLM)`, and treating that as proof refused a
  legitimate measurement while this was being written. A genuinely new engine is NOT refused:
  it stays unregistered, `make validate` still fails for a human, and the row never
  reaches the store by being invented. This enforces rule 5 (`a t/s with no engine
  is not a valid entry`) and keeps rule 3b intact: the refused row never became a
  stored value, so nothing is removed.
- **Ingest is contract-driven.** `normalize_model` / `ingest_raw_snapshots`
  prune a model's top-level `engagement` to exactly the keys declared in
  `data/model_contract.json` (read at runtime — no second list to drift) and
  coerce counters to non-negative ints. The search contract leaves that object
  open, the store contract closes it; without the prune, one extra key the
  search agent writes (it was `reshares`, on every model) turns every refresh
  PR red on a schema error. Real recurring keys are declared in BOTH contracts
  (additive); stray keys are dropped and logged as `[ingest] … pruned`.
- **Stage -> target mapping.** `make validate` (`_validate`) runs **every** stage
  (no `--only`); `make validate-data` runs `data,removal`; `make validate-mapped`
  runs `data,schema,mapping,removal`; `make validate-search` runs `search,mapping`;
  `make validate-readme` runs `readme`; `make validate-links` runs `links`. Every
  stage a check is registered under MUST appear in at least one `--only` list
  (§2 rule 6d). CI's `qa-validate` `validate` job runs `make validate`,
  `make validate-search`, `make validate-mapped` and `make test`.
- **Post-refresh data-gap analysis (issue #115).** Every refresh also asks what
  the acquired data still does NOT capture and files it as a tracked issue:
  `make data-gaps` prints the report, `make data-gap-issue` files **one** issue
  (label `data-gap-analysis`) when the gap set changed vs `data/gap_baseline.json`
  — a day with the same gaps files nothing. Report-only: it never fails the data
  PR. A SINGLE empty raw leg is noise (a query with no hits, rule 3's quiet
  search); a **whole starved leg** — every snapshot of a backend's newest run
  capturing 0 models while other legs captured — is a collection failure and MUST
  enter the signature as `starved_leg:<backend>` plus a loud `STARVED LEG` finding
  (issue #856; the entry names the backend only, so a continuing starvation files
  once). **The label is the job:** it is what `issue-bot`'s sweep and
  `issue-review-bot`'s pick key on, and GitHub IGNORES a label the repo does not
  have (the create returns 0, unlabelled — measured, #277, and again as #161), so
  the filer CREATES the label before it files and fails loudly, quoting `gh`'s
  own message, when it cannot create or apply it. It runs with the default
  `github.token` in a job that declares `permissions: issues: write` — never the
  owner PAT, which has no Issues scope (§6b) — and a filing that lands unlabelled
  starves BOTH bot queues while every run reports green.
  The flagship gap is memory that is not VRAM: the store has `vram_tier` /
  `vram_min` and nothing else, while the CPU and Metal tables are RAM-bound
  (Apple Silicon is unified memory), llama.cpp partial offload keeps the
  un-offloaded layers + KV cache in system RAM, and MoE offload (Strata) splits
  experts across GPU/RAM/SSD — and `skills/gather-data.md` already asks the search
  agent for "VRAM / RAM", a figure the contract (`additionalProperties: false`)
  prunes. A dimension the contract cannot hold is reported as a **contract gap**
  (add the key OPTIONALLY, never as `required`, per §6b); a figure that exists
  only as free text inside `quant`/`why`/`hardware` is reported as
  **unstructured**, never as captured. `scripts/data_gap_analysis.py`, wired into
  `refresh-bot.yml`'s `aggregate` job and tested by
  `tests/test_data_gap_analysis.py`.
- **Never hand-edit the generated tables.** Fix the template or the data store
  instead, then regenerate. The "How to contribute" section points contributors
  at the store, not direct table edits.

## 5. Sort rules

1. **Trending (last 7 days, has new engagement):** on top, ranked by engagement.
2. **Recent (last 30 days, no new engagement):** retained, grouped below.
3. **Stale (>30 days, no new updates):** retained, sorted furthest down — old
   t/s and supported engines still shown, clearly marked with the measurement
   date so a reader knows it is not current.

**The scope gate applies to what a reader is SHOWN, not only to the score.** The
order above is `buzz + speed` and is never re-sorted by t/s (rule 4), but the
figure a **card owner** reads must be one they can buy: the most-loved per-backend
cells and the card-fit tables use the best **in-scope** measurement
(`in_scope()`: ≤ 48 GB consumer/workstation, Apple Silicon, CPU), the same gate
`best_in_scope()` already applies to the speed bonus. A datacenter measurement
keeps its row in its backend table and its place in the ranking through buzz — it
is never presented as "what you can get" on a consumer card (issues #260/#337).
A datacenter SKU family is named by its family in `_DATACENTER_HW`, bare form
included: a missing `b300` let a 21,000 t/s B300 figure earn `speed +11`.

**How the trend is computed** (`recompute_7d_engagement`, run on every sort):

- **Posts.** `engagement.seen_posts` keeps every real post (`…/status/<id>`)
  ever seen; placeholder posts (`https://lightbrd.com/`, profile pages, non-X
  links) are DERIVED — rebuilt from the model's current measurements on every
  sort, keyed url + date + engine + hardware + quant. Never key on `tps`:
  `merge_engines` rewrites it (`60-91` → `91`) and that used to mint a
  duplicate post on every refresh (Bonsai showed 9 posts for 5). A real post
  re-scanned across overlapping 3-day windows counts once. Posts older than 30
  days are pruned; the model row never is.
- **Buzz** (`buzz_7d`, alias `score_7d`) = Σ over posts in the last 7 days of
  `1 + 0.5·log2(1 + likes + 2·comments + 3·reshares) + 0.25·log10(1 + views)`.
  Breadth first: every post counts ≥ 1 and unknown counts read as 0 (never a
  penalty), so a post with ≤ 10 interactions is worth < 4 posts, while a
  5,000-like post (~8) can still lead. Never make this linear again — one
  lightly-engaged post outranked nine posts that way.
- **Speed** (`speed_bonus`) = `log2(1 + t/s ÷ 10)` of the model's fastest
  **in-scope** measurement, only while it has posts in the window. In scope =
  consumer/workstation hardware: GPUs with ≤ 48 GB total VRAM (explicit
  `NN GB`, a known-card table incl. laptop variants and Radeon cards, `Nx`
  multiplied — a standalone 1–2 digit count only, so the `x` of `7900 XTX` is
  never a multiplier), every Apple Silicon, AMD APU (Strix Halo / Ryzen AI,
  Radeon 8060S …; judged by platform like a Mac) and CPU measurement.
  Datacenter parts (H100/H200/A100/B200/GB200, AMD Instinct MI210/MI250/MI300/
  MI355…) or > 48 GB never earn speed. 10 t/s → +1, 70 → +3, 150 → +4.
- **`trend_score` = buzz + speed.** Order: band (trending → recent → stale) →
  `trend_score` → `posts_7d` → peak t/s (`_tps_core`, max of a range) → name.
  `posts_7d` = distinct posts in 7 days (`last_7d_likes` mirrors it).
- The README is rendered **as of `generated_utc`** (not the wall clock), so the
  validator's re-render is byte-stable days after merge. Tests must do the
  same: never pass `datetime.now()` / `utcnow()` / `today()` as the
  `render_readme` as-of. A wall-clock render passes for a week, then turns
  master red once the fixture ages out of the 7-day band (issue #88). Check
  date-relative tests under `faketime <future date>` in the test image.

## 5b. README layout (generated by `render_readme`)

Every section uses the same `measurement_backend(e, registry)` (CUDA / Metal /
CPU / ROCm: explicit Apple hardware → explicit CPU-only wording → AMD GPU
hardware → CPU hardware, then the engine registry's `backend` when it names ONE
backend, then the built-in engine map, then keywords; CUDA only as the last
resort) and
`best_measurement()` (highest t/s core, newest date on a tie), so no two tables
can disagree about where a figure belongs — and the figure a **card owner** reads
(the most-loved per-backend cells and the card-fit tables) is the best
**in-scope** measurement (`in_scope()`: ≤ 48 GB consumer/workstation, Apple, CPU),
the same gate the speed bonus uses, so a datacenter figure is never presented as
"what you can get" (issues #260/#337).

1. **🔥 Trending for your card — low end first** (issue #349) — the FIRST section:
   a selector (`#up-to-8-gb` … `#up-to-48-gb`, then `No limit`) and one table per
   tier (`### Up to N GB`, `CARD_TIERS_GB` low end first), each ranked by a
   **tier-local trend** (`tier_trending_rows()`): the model's own `buzz_7d` plus a
   speed bonus earned only by the best measurement that **ran on a card ≤ N GB**
   (`tier_measurements()` → `fits_tier()`, never a second fit rule; a
   `weights-only` fit earns no bonus), so a 32 GB figure can never top the 8 GB
   table. A model with no post in the window is not trending and keeps its row in
   the card-fit table. Columns: `Model | Trend | best t/s that fits | VRAM`.
2. **❤️ Most loved** — the **No limit** view: one row per model in rank order: model (HF link, full
   name · params · license), status (🔥 / 🕑 / 💤 + last seen), **Trend**
   (`trend_score`, with `buzz · N posts · speed +X (t/s, hardware)` beneath),
   the **best in-scope** t/s for each of CUDA / Metal / CPU / ROCm (`BACKENDS`
   order) with engine
   link · hardware · quant (`+N more` when there are others), **VRAM = the least
   amount needed to run the model with its evidence** (`vram_need()`: the source's
   stated `vram_min`, else the coarse `vram_tier`, else the smallest card it ran
   on, else `not stated` — the category alone is never published as a
   requirement) **plus the card its headline figure ran on** (`headline on …`), so
   a 5090-sourced number is not read as a 16 GB laptop's, why. No
   `#` rank column — rank is row order.
3. **🖥️ Pick your card — what fits your VRAM** — the card owner's entry point: an
   anchor index (`#8-gb` … `#48-gb`) and one table per tier
   (`CARD_TIERS_GB = 8/12/16/24/32/48`), each row
   `Model | best t/s that fits | backend | engine · hardware · quant · date | evidence`.
   A model is placed in a tier only with evidence (`fits_tier()`: `ran-on` when a
   measurement ran on a card ≤ the tier — proved; `weights-only` when only the
   STATED weight footprint fits a smaller tier and the run's own card is known —
   labelled, never sold as a fit), a datacenter measurement places nothing
   (`in_scope` gate), Apple Silicon and CPU are judged by unified memory / RAM and
   never appear in a card tier (they keep the Metal/CPU tables, rule 6), and a tier
   with no evidence renders a named **collection gap** rather than reading as
   "nothing fits your card". The prioritised low end is a **gaming laptop, 8–24 GB**
   (`LOW_END_TIERS_GB`); 32/48 GB is the workstation step above it and everything
   bigger is unified memory or datacenter hardware.
4. **🧭 Which inference engine runs what** — models × engines that have at
   least one measurement; each cell is the best t/s per backend on that engine.
5. **🟦 CUDA / 🟪 ROCm / 🟨 CPU / 🟩 Metal backend tables** — numeric `Peak t/s` column (the sort key
   the validator reads by header name) + every measurement as
   `engine **t/s** · hardware · quant · date`, best first.
6. **⚙️ Engine guide** — engine link, backend, models measured, best for.

Free text in cells is pipe-escaped (`\|`); the table validator splits on
unescaped pipes only.

## 6. Refresh workflow — GitHub Actions invoking the Hermes CLI

The refresh is driven by the **GitHub Actions pipelines** (`refresh-bot.yml`,
`issue-bot.yml`), which invoke the **Hermes CLI** (deepseek-v4-flash-0731 via
the Nous portal, using the repo's `NOUS_PORTAL_API_TOKEN` secret). The agent loads
this `AGENTS.md` and the `gather-data` skill, then:

1. Runs the **four search groups** against **lightbrd.com only**, fetched via
   the Firecrawl scrape API (`FIRECRAWL_API_KEY`) — NVIDIA/CUDA, AMD/ROCm, Metal/MLX, and
   CPU (see `skills/gather-data.md`), last-3-day
   window. **One search at a time** to keep context small: run a query, capture
   its results, then move to the next — never hold all results in context at
   once. Each search writes its own timestamped raw snapshot to
   `data/raw/<backend>-<UTC>.json`.
2. After gathering, **reviews the captured data** and updates `data/models.json`
   via `resolve_model_mapping` (id → name → hf) + `ingest_raw_snapshots`:
   adds new models, updates existing models' t/s + engagement, and **never
   removes any existing model**.
3. Applies the 7-day trending / 30-day retention sort and regenerates
   `README.md` via `scripts/update_trending.py`; writes a timestamped snapshot.
4. Commits on a **feature branch** and opens a **PR** to `master` (auto-merged
   by qa-validate once green), using the owner-scoped PAT (`FIXBOT_DISPATCH_TOKEN`) for the push
   and `gh pr create` — never the default `GITHUB_TOKEN` (see §6b). It never
   pushes to or merges `master` itself.

   The refresh aggregate also runs the recorders that keep the offline fixtures
   honest: `make engine-meta-capture` (issue #334) and, since issue #1163,
   `make hermes-pin-channel-record TO=tests/fixtures/hermes_releases_latest.json`
   — the ONE `read_channel` seam writes exactly the payload `gh api
   repos/<HERMES_CHANNEL_REPO>/releases/latest` served (never an authored document),
   refuses loudly with exit 2 and leaves the old fixture byte-identical when the
   read fails, and the refresh PR's `git add` carries the fixture. A pin raise
   therefore lands its recorded payload in the same reviewed PR instead of
   hand-copying the channel response. The recorder is Makefile-only (rule 6m):
   no workflow names `scripts/hermes_pin_freshness.py` directly.

<!-- agents:rulebook -->
## 6b. The pipelines (refresh → validate → fix → implement → review → alarms)

`ARCHITECTURE.md` §4 is **canonical for a pipeline's SHAPE** — its triggers, its jobs and the
`make` targets each job calls (generated into §10 and gated by `make architecture-check`).
THIS section is where the RULE each pipeline enforces lives, and `architecture-check` fails
when a workflow in `.github/workflows/` is not named here (or when a name here is not a
workflow), so the list cannot drift back into the hand-maintained half it used to be.

- **`refresh-bot.yml`** — the **bot** pipeline. Scheduled (weekly, Wednesday 06:00 UTC +
  a same-day 17:43 UTC backup slot — GitHub delays/drops on-the-hour crons) + manual
  dispatch (owner only). Per backend (nvidia / metal / cpu / amd, parallel matrix):
  3 s reachability smoke → Hermes routing smoke → Hermes search. Then
  `aggregate` (runs even if a leg failed): merge → soft validate → **opens a PR
  only when there is new data**, whose body LEADS with the run's **window
  block** (`make refresh-run-block` → `scripts/refresh_run_block.py`, issue #199):
  the marker `<!-- refresh-bot-run: <ISO8601Z> run=<id> -->`, then
  `started=<ISO8601Z> · legs: nvidia=… metal=… cpu=… amd=… · aggregate=<ISO8601Z>`,
  then the run URL. It is composed from the run's REAL job timestamps read from
  the API — never a wall clock at PR-open time — and the marker line is written by
  the shared helper (`scripts/bot_markers.py`, rule 6j), so the shared parser reads
  it. `make data-gap-issue` embeds the SAME block at the top of the gap issue it
  files, so an issue filed BY a refresh can be told apart from one filed by an
  earlier run. A run with no new data opens no PR and therefore stamps no block;
  a `gh` read we cannot make is LOUD (it raises) rather than printing a window with
  no numbers. The PR is authored by the owner PAT so qa-validate
  starts without an approval click. It dispatches no repairer — a red refresh PR
  is repaired by the §6s sweep (rebase + the PR's own fix loop) or by a human
  (issue #814 retired the fix pipeline). It never merges; qa-validate's
  `auto-merge` does, once the PR is green.
- **`qa-validate.yml`** — the **PR CI** pipeline. Runs on every PR (including
  workflow-only PRs — the wiring is under test), push to master, or dispatch.
  Three jobs plus the two generated-artifact keepers (issue #814 removed the `dispatch-fixbot` job
  — the pipeline no longer dispatches a repairer; issue #304 added `index-repair`, issue #861 its
  sibling `architecture-repair`):
  - `validate` — deterministic: `make validate`, `validate-search`,
    `validate-mapped`, `test`. A red `validate` arms nothing and dispatches
    nothing: the PR stays red for the §6s sweep or a human.
  - `live-smoke` — real network, bounded, **fetch-only: no model or agent call gates a
    merge** (rule 6t, issue #1029 — `make hermes-smoke` was dropped from this job):
    `make search-smoke BACKEND=<b>` for nvidia, metal, cpu, amd
    (`SEARCH_SMOKE_BUDGET ?= 20` cap per query), `make agent-image-smoke` (issue #1214 —
    the agent image is published or built by `image-ensure`, and every provisioned `tll-*`
    profile carries its SOUL/skills prompts; tests only, no model call), and
    `make validate-fetch` (real search, `--require-hits`). An outage here is
    infra, not data. The job is still NAMED `live-smoke` because branch protection names
    the required context literally (rule 1) — renaming it is an owner repository-settings
    act, never an agent edit (issue #1033).
  - `auto-merge` — `needs: [validate, live-smoke]`, `if: success()` on a
    same-repo, non-draft `pull_request` (never `master`/`main`): `gh pr merge
    --squash --delete-branch --match-head-commit <validated sha>` with the
    owner PAT (a `GITHUB_TOKEN` merge would start no master CI). A push after
    the run started makes the SHA mismatch → no merge; the newer run decides.
  - `index-repair` — `needs: [guard, validate]`, `if: (failure() || validate reported
    drift > 0) && push to master` only (issue #304, rule 6q; widened by issue #1634): the
    event-driven KEEPER for the index gate. It runs `make openspec-index-repair` against the
    exact post-merge tree that just went red, or one whose GREEN `validate` reported drift
    (`needs.validate.outputs.index_drift != '0'`, from `make openspec-index-drift`); the
    script's `DRIFT=none|index-only` verdict
    (rule 6d — the workflow re-decides nothing) decides whether a regenerated
    `OPENSPEC.md` lands as a keeper PR on `ci/openspec-index-repair-<UTC>`
    (timestamped, no issue number — rule 6e/#852), with the body composed by
    `make openspec-index-repair-pr-body` and NO closing keyword. A non-index
    drift is refused here; a keeper PR never merges itself.
  - `architecture-repair` — `needs: [guard, validate]`, `if: failure() && push to
    master` only (issue #861, rule 6q): the sibling KEEPER for the
    `architecture-check` gate. It runs `make architecture-block-repair` against
    the same post-merge tree; `scripts/architecture_block_repair.py` owns the
    `DRIFT=none|block-only` verdict (a missing document, missing markers or a
    tree the generator refuses exits 2, loud, and is never rewritten), only a
    block-only verdict may land a keeper PR on
    `ci/architecture-block-repair-<UTC>` (timestamped, no issue number — rule
    6e/#852) when `ARCHITECTURE.md` is the ONLY changed file, body by
    `make architecture-block-repair-pr-body`, NO closing keyword; it never
    merges itself.
- **fix pipeline — RETIRED completely (issue #814, owner directive).** The
  fix-bot repairer pipeline was disabled: its workflow file no longer exists,
  no pipeline dispatches it, and its guard/PAT paths are gone. The agent repair
  loop (`scripts/fix_loop.sh`: deterministic checks → `qa-report.txt` → `make
  fix`, at most `FIX_ROUNDS` Hermes rounds, push only when green) lives on and
  is run by ONE caller: the implementer's own `fix the pipeline it created` job
  in the implementer pipeline, against the PR it opened. A red PR from any other
  pipeline is repaired by the §6s sweep (rebase onto the fetched base) or by a
  human. The loop's base-merge contract (issue #476) is unchanged and now
  belongs to that job: the FETCHED base is merged before the first round, a
  CONFLICTED merge is KEPT with its paths in the report, generated artifacts are
  REGENERATED never hand-merged, an unmerged index is RED by definition, and a
  conflicted re-apply takes THIS run's side and leaves no markers (issue #583).

- **`issue-bot.yml`** — the **implementer** pipeline (rule 6e, issues #113 / #127).
  Trigger surface is an owner `workflow_dispatch` ONLY (issue #1029, owner directive
  2026-11-15): an issue number, or empty to sweep the backlog. The `issues: [opened]`
  auto-start and the backlog sweep's TWO weekly cron slots — `'19 * * * 3'` and the backup
  `'49 * * * 3'`, slots GitHub delays and DROPS on-the-hour crons (the reason `tests/test_sweep_alarm.py` /
  `make sweep-alarm` (#497) exists) — were REMOVED: a bot-authored issue or a scheduled
  cron must never start an LLM pipeline by itself (rule 6t). The weekly-slot semantics
  stay pinned by that alarm's scheduled mode, and the sweep stays serialised by the
  top-level `concurrency: issue-bot-<issue|sweep>`, so dispatches queue instead of racing.
  The `pick` job (an empty-number dispatch only) chooses the
  OLDEST open labelled issue with **no implementer yet** — no
  `ci/data-gap-<n>-*` branch and no open PR from one — and an empty backlog is a
  green run that implements nothing. The `implement` job serves all paths
  (`needs: [guard, pick]`, `always()` + `needs.guard.result == 'success'`) with a
  **job-level** `concurrency: issue-bot-issue-<n>`, so a sweep and an
  `issues: opened` event for the SAME issue queue instead of racing: one
  implementer per issue, across paths. Its `guard` job runs FIRST (owner / write collaborator, actor AND
  triggering actor, names from `env:` — a stranger's issue starts nothing), and
  `implement` needs it. It resolves the issue first (must be open, branch name,
  `implement` output) **with `gh` ALONE — the resolver is repo-free on purpose:
  it runs before the checkout, so a `make` call there dies with `No rule to make
  target` on a bare runner and every later step is skipped (measured, #281)**,
  then checks out `master` with the owner PAT, asserts the base, pulls the base
  image, runs `make hermes-smoke`, renders the issue's WHOLE thread into `issue.md`
  (its own step, after the checkout, failing loudly on an empty file),
  **announces its window** (ONE start comment
  `<!-- issue-bot-start: <ISO8601Z> -->` naming the branch and the run, posted
  with the default token BEFORE anything reads the body — the signal the reviewer
  defers to), implements through `make implement-issue` — the
  prompt requires, per rules 6f/6g, the TRACKED OpenSpec change (created first,
  capability spec + task checklist, `OPENSPEC.md` refreshed, `make openspec-check`
  green) and a `findings.md` analysis — adopts `ci/data-gap-<n>-<slug>` (resuming
  it on a re-run — never a force-push), commits, brings the commit onto the base
  as it is NOW (`make base-rebase`, rule 6n: a moved base is rebased, never
  refused), opens the PR against `master` with
  `closes #<n>`, then runs the repo's ONLY fix loop against that PR (the job
  sets `REQUIRE_FINDINGS=1`, so a run that skipped the analysis is RED) and pushes
  only when green. Once the loop is green it files the findings as their OWN
  issues (`make findings-check` + `make file-findings`, label `tech-debt`, deduped
  by signature and linked to the issue/PR) and comments the outcome on the issue.
  It never merges — qa-validate's `auto-merge` squash-merges.
  Two failures measured on its first real run (#124, run 38502619350) are now
  guarded by `tests/test_workflows.py::test_issue_bot`: (1) `make implement-issue`
  MUST run `_setup` in the SAME container as the hermes call — without the alias
  Hermes auto-routes to whatever key is in the env (`HF_TOKEN` -> Hugging Face ->
  `HTTP 403`); (2) the outcome comment MUST use the default `github.token` with
  `permissions: issues: write`, because the owner PAT is scoped to
  Actions/Contents/Pull-requests only (`Resource not accessible by personal access
  token (addComment)`). A run whose implementation did not happen is made RED by a
  named final step — never a green run with nothing to review. A THIRD measured
  failure (#120, run 38509118147): the branch push was rejected because the
  implementation edits `.github/workflows/**` and the PAT lacks `Workflows: R/W`;
  the bot now detects that, reports the missing permission on the issue and stays
  red on purpose, and it strips scratch artifacts (`*.patch`, `*.rej`, `*.orig`)
  — a change written into a patch file is not an implementation. A rejected push
  also uploads the committed work as the `issue-implementation-patch` artifact —
  on ANY rejected push, never only the workflow-scope one (issue #500) —
  (`git am` it once the permission is granted), so 30 minutes of agent work are
  never thrown away with the ephemeral runner.

- **`issue-review-bot.yml`** — the **reviewer** pipeline (issue #179): the
  counterpart of the implementer, and the only bot that reads an issue's thread.
  Trigger surface is an owner `workflow_dispatch` ONLY (issue #1029; its former weekly
  `schedule: cron '41 * * * 3'` slot — off the hour, at a different offset from the
  implementer's `19` — was removed with every cron but `refresh-bot`'s). It has NO `issues:`
  trigger — a review must not fire on every issue event — and `permissions:
  issues: write, contents: read`: it never pushes, never opens a branch, never
  merges and never writes `data/**`. Its `pick` reads the SAME queue as the
  implementer (`make issue-queue` → `scripts/issue_queue.py`, one implementation,
  rule 6d) and takes ONE issue whose implementer window is closed
  (`make review-issue-pick`). **The window is `REVIEW_GAP_HOURS` (3) on both sides
  of an implementer start** — a run in flight, implementer activity younger than
  the gap, or the issue within the implementer's next 3 sweeps — because
  the implementer reads the body once, at the start of its run. The reviewer
  opens its own window before writing anything (`review-in-progress` label +
  `<!-- issue-review: <ISO8601Z> run=<id> -->`, so a run never blocks its own
  guard re-check), re-checks it (`make review-issue-guard`, the TOCTOU guard),
  and then takes one of two paths:
  - **`body`** (no implementer started): Hermes refines the body into
    `issue-body.md`; `make review-issue-check-markers` proves every invisible
    dedup marker survived (a dropped one re-files an existing issue, #184/#185);
    the workflow publishes the body only when it actually changed and posts ONE
    summary comment (the workflow applies/clears `needs-refinement`; the container
    has no `gh`, so labels are never the agent's job). `tech-debt` and
    `data-gap-analysis` are never touched.
  - **`window`** (an implementer has STARTED): the body is OFF-LIMITS — the
    workflow PROVES it is unchanged (`make review-issue-body-hash` against the
    hash taken at the mark; a written `issue-body.md` is a loud failure) — and
    the run posts ONE bounded reply (at most 5 evidence-carrying bullets)
    carrying the marker, never a second reply in the same window.
  Both paths file what the review found as its OWN `tech-debt` issues
  (`make findings-check` + `make file-findings`, rule 6g) and close the reviewer
  window (`make review-issue-finish`, `always()`). A run that produced no
  `comment.md` is made RED by a named final step: a silent review is
  indistinguishable from a review that never ran.

- **`architecture-bot.yml`** — the **description's keeper** (rule 6h, issue #479):
  owner dispatch only (its weekly `13 * * * 3` slot was removed by issue #1029; the
  weekly backstop role now belongs to owner-dispatched runs and qa-validate's
  event-driven repair jobs, rule 6q). Its `guard` job runs FIRST (rule 6j), then
  `needs: guard`: `make base-check` (rule 6n — the branch is cut from the fetched
  tip), `make architecture-refresh` (`scripts/architecture_bot.py --write`: the
  `ARCHITECTURE.md` §10 block — every pipeline's triggers, jobs and the `make`
  targets each job calls, the product end to end, one line per script from its own
  docstring, the `README.md` sections a refresh rewrites — all DERIVED from the
  tree), `make architecture-check` (the WHOLE document), then a commit and a PR on
  `ci/architecture-<UTC>` **only when the block changed**; a run where the block
  already matches the tree is a green no-op with no branch and no PR. **No model
  anywhere**, so it cannot invent a claim about the system. It never merges, never
  pushes `master`, and its PR carries NO closing keyword — it implements no issue,
  and `pr_closure` refuses a PR that claims to close one.

- **`publish-agent-image.yml`** — the **toolchain's publisher** (rule 3e, issue #206):
  `workflow_dispatch` ONLY. Publishing the image every bot job runs inside is a
  privileged act, never a side effect of a refresh, so the `guard` job runs FIRST
  (rule 6j), then `publish`: `make agent-image-ref`, GHCR login with the default
  `GITHUB_TOKEN` as the triggering actor, `make agent-image-push-check` BEFORE the
  build (a credential that cannot write fails in seconds with the registry's own
  words), `make publish-agent-image` (a no-op when this revision's tag exists). No
  schedule, no `pull_request`, no `workflow_run`: a PR cannot trigger a publish.

- **`pr-closure.yml`** — the **closure check on the artifact it reads** (rule 6e,
  issue #290): `pull_request` only, `edited` included, because `make pr-closure`'s
  input is the PR BODY and a body changes without a new commit — `qa-validate`
  triggers on the default types, so an edit was never re-checked and a body that
  broke its closure kept a green check. Its own pipeline on purpose: adding
  `edited` to `qa-validate` would re-run the image builds, the unit suite and the
  30-minute network-bound `live-smoke` because a sentence changed. Read-only.

- **`pr-health.yml`** — the **silent-PR alarm** (rules 3d/6b, issue #442): owner
  dispatch only (its weekly `53 * * * 3` slots were removed by issue #1029). A CONFLICTING PR runs no workflows at all, so
  `gh pr checks` answers "no checks reported" and nothing distinguishes it from a
  quiet queue; the `sweep` job runs `make pr-health REPO=… COMMENT=1 REBASE=1`
  (issue #818), comments
  with the DEFAULT token, and exits 1 when a PR is silent — a scheduled red, not a
  log line. REPORT-ONLY since issue #814: it dispatches no repairer (the fix
  pipeline was retired) — it comments the remedy on every silent PR and the §6r
  sweep performs it (`worktree-resume` + `base-rebase` + push) on a bot branch,
  while a human's branch is COMMENT-ONLY.

- **`bot-health.yml`** — the **red-cron alarm** (rules 3d/6c, issue #488): owner
  dispatch only (its weekly `23 * * * 3` slots were removed by issue #1029). `make bot-health REPO=… LIMIT=…` derives the
  cron pipelines FROM the workflows and fails when a pipeline's newest N scheduled
  runs all failed, naming the newest run URL — a bot whose alarms are red every
  night had nothing that said so. A pipeline with fewer than N scheduled runs is
  not red (it has not had N chances) and a `gh` that cannot answer is a loud
  failure, never a clean bill of health. Read-only.

- **`queued-alarm.yml`** — the **stuck-run alarm** (rule 6c, issue #202): a `minutes`
  dispatch input only (its weekly `37 * * * 3` slot was removed by issue #1029). A job whose runner label matches
  nothing does not fail — it stays `queued` for ever, so the run never concludes and
  every PR's checks sit at `PENDING` with no red anywhere; `make queued-alarm` makes
  that state loud, deduped by marker so a second sweep cannot comment twice. The same
  sweep carries Rule 1's guard (issue #959): `make check-branch-protection REPO=…`,
  reading master's branch protection with the owner PAT (the default `github.token`
  cannot read protection state) and going red when the shape that admits ONLY the
  auto-merge squash — `strict` required contexts `validate` + `live-smoke`,
  `enforce_admins` — is missing or weakened; it never writes a setting (applying one
  is an owner-approved act).

- **`code-review-bot.yml`** — the **tree and pipeline reviewer** (rules 6c/6m, issue
  #313): owner dispatch only — its `23 7 * * 1` cron slot was removed by issue #1029 —
  with `concurrency: code-review-bot` (queued, never cancelled). `make code-review-scan` reads the real
  tree and workflows, and `make code-review-file` files ONE issue per NEW finding
  (marker dedup, capped per run). **No model anywhere**, so a scan is free and
  cannot invent a finding; it never edits code, opens a PR or comments on one.

- **`security-scan.yml`** — the **supply-chain scan sweep** (issue #1185, enforcing the
  §3d secret-scan family for the toolchain itself): owner dispatch only, no `pull_request`
  and no `schedule` (rule 6t). `guard` runs FIRST (rule 6j, registered in
  `BOT_GUARDS`), then `needs: guard` the `scan` job — under `permissions: contents: read`
  with NO secret — calls exactly the five Makefile targets `containerfile-scan`,
  `trivy-scan`, `grype-scan`, `syft-sbom` and `security-scan-self-test` (issue #1175;
  rule 6m), each step `if: ${{ !cancelled() }}` so a round reports EVERY scanner's
  finding instead of hiding the rest behind the first red, publishes the syft CycloneDX
  SBOM as a build artifact, and the self-test step requires trivy and grype to flag the
  planted vulnerable fixture — a scanner that silently does nothing reds the run.
  `docker.json` findings red the run (`--exit-code 1`), but only in this scan pipeline:
  the scan is deliberately NOT a gate of `qa-validate`'s merge job, so a third-party CVE
  advisory cannot silently freeze every merge; a red run is filed by `make
  pipeline-failure-issue` as one `tech-debt` issue — `security-scan.yml` joins
  `MAIN_PIPELINES`, and because it has no push and no cron, its DISPATCHED runs are
  tracked as its only delivery (the #1029 partition keeps a manual dispatch of a
  cron/push pipeline untracked).

**Who can run what** (owner + collaborators only):
- **Workflows.** `workflow_dispatch` / re-run already require write access;
  the workflows enforce it themselves too, so it never depends on a setting:
  - refresh-bot: a first `guard` job. The weekly `schedule` passes; a dispatch
    or re-run passes only when BOTH `github.actor` and
    `github.triggering_actor` are the repository owner or a collaborator with
    `write` / `maintain` / `admin` (checked via the collaborator-permission
    API; `read`, `triage`, non-collaborators and API errors are refused).
    `build` needs `guard`, `search` needs `build`, and `aggregate` runs only if
    `needs.guard.result == 'success' && needs.build.result == 'success'` (it
    still tolerates a failed search leg — never a bare `if: always()` there:
    it ran with secrets on a refused guard). `concurrency: refresh-bot,
    cancel-in-progress: false` queues overlapping runs.
  - issue-bot / issue-review-bot: the same `guard` job (owner, or a
    write/maintain/admin collaborator — actor AND triggering actor), before any
    secret is read. The reviewer's `review` job needs it and holds `issues:
    write` only: no PAT, no push path.
  - Guard scripts read names from `env:`, never inline `${{ }}` (injection).
  The real guard scripts are executed in `tests/test_workflows.py` against a
  stub `gh` for every caller type.
- **PRs / issues / comments.** Repository interaction limit
  **`collaborators_only`** (set via `PUT /repos/{o}/{r}/interaction-limits`):
  only the owner and collaborators can open PRs or issues or comment. GitHub
  caps it at six months — **it expires 2027-04-02 and must be renewed**
  (`gh api -X PUT repos/andyholst/trending-local-llms/interaction-limits -f
  limit=collaborators_only -f expiry=six_months`).
- **Forks.** A public repo cannot disable forking; with the interaction limit
  a fork cannot open a PR here. Fork PR approval is
  **`all_external_contributors`**, and fork PR runs get no secrets and a
  read-only token; `dispatch-fixbot` only acts on same-repo
  `ci/trending-refresh-*` branches.

**Bot verification protocol — one bot at a time.** Every dispatcher in the four
pipelines above is exercised in sequence, ONE bot per cycle, never several at
once. For each bot: dispatch it through its own `workflow_dispatch`, watch the
run, and when a defect surfaces, fix it on a branch where the new logic is
proved the way every other change is — the pipelines are wired to the Makefile
and every business-logic target is tested with NO mocks by the unit tests
`ci.yaml` runs — so the PR carries the fix AND the regression guard that would
have caught the defect (`tests/test_workflows.py`, `tests/test_bot_markers.py`,
or the target's own test module; rule 2/§8). A PR is ready only when its `guard`
and `validate` jobs are green; only then does the next bot get its cycle. Once
every bot has its PR open and fixed, the merge waits: each PR lands only through
qa-validate's `auto-merge` job — NEVER `--admin`, NEVER a hand merge — and no PR
is "verified" until it is MERGED. Verification is the last pass and it too runs
one at a time: re-dispatch each merged bot on its own and confirm the fix holds
in production before starting the next. Every start — the dispatch, the re-run,
the verification — is guarded (rules 6d/6j): each pipeline's FIRST job admits
only the repository owner, a collaborator with `write`/`maintain`/`admin`, or
`github-actions[bot]`, checked via the collaborator-permission API on BOTH
`github.actor` and `github.triggering_actor`, so a stranger's dispatch or re-run
dies at step one and a scheduled run does not depend on the cron's identity.

**Tokens.** `FIXBOT_DISPATCH_TOKEN` is a fine-grained PAT scoped to this repo
only: Actions R/W, Contents R/W, Pull requests R/W, **Workflows R/W**. The last
one is not optional: an issue-bot implementation may legitimately edit
`.github/workflows/**` (rule 6d wiring), and a PAT without it has its push
rejected — `refusing to allow a Personal Access Token to create or update workflow
… without \`workflow\` scope` (measured on #120, run 38509118147). The bot detects
that rejection, leaves the run RED on purpose and explains the missing permission
on the issue instead of dying at `git push`. **Every issue write** — a read, a
comment, a LABEL, a new issue — uses the default `github.token` in a job that
declares `permissions: issues: write`; the PAT has no Issues scope, so its writes
are refused or silently dropped (measured: `addComment` refused on #124, and the
data-gap filing landing unlabelled on #277, which starved both bot queues).
`tests/test_workflows.py::test_issue_writes_use_the_default_token` fails on any
step in any workflow that writes an issue without it. Since issue #814 it is
used for PR-creation/push paths only (refresh, implementer, the architecture
keeper, code-review) — the fix pipeline's dispatch/checkout/push paths no
longer exist (the secret keeps its historical name and is still the owner PAT
those pushes use). The
**reviewer** (`issue-review-bot.yml`) uses the default token for everything
it does — it comments on and edits issues and files findings, which is exactly
what `github.token` with `permissions: issues: write` can do. The default
`GITHUB_TOKEN` cannot do any of these usefully: a PR it creates is authored by `github-actions[bot]` and every
`pull_request` run on it waits for approval; a push it makes starts no
workflows; and it gets `HTTP 403 Resource not accessible by integration` when
dispatching another workflow (no run is created, so there is nothing to
approve).

**Link-repair behavior for the repair loop (`make fix`, issue #814: the only caller is the implementer's fix job).** The
CI link validator (`scripts/validate.py` `check_links_present` +
`check_links_resolve`) only **reports** which link failed — it never calls the
LLM. The repair agent `make fix` runs is the one that repairs. For each failing link it MUST search
for the correct one and verify it resolves before writing:

- **Model / format Hugging Face link** (`model-hf`, `format-hf`, `raw-hf`):
  find the canonical repo id via the Hugging Face CLI / `huggingface_hub`
  (e.g. `hf search models <name>` or the HF API
  `https://huggingface.co/api/models?search=<name>`), then confirm
  `https://huggingface.co/<id>` returns 200.
- **Engine / inference-server link** (`engine-registry`, `source_post`): do a
  regular Firecrawl web search (`FIRECRAWL_API_KEY`) for the engine's canonical
  repo URL and confirm it resolves. Known-good engine repos are in
  `KNOWN_ENGINE_URLS` in `scripts/validate.py`.
- Only write a link the repair agent has actually verified resolves. If it cannot
  find a verified replacement, it leaves the link and reports it in the PR body
  for manual review — it never invents a URL.
- It updates `data/models.json` (and the raw snapshot if the wrong link came
  from `data/raw/*.json`), then regenerates `README.md` via
  `scripts/update_trending.py`. See `skills/gather-data.md` §3 for the exact
  search technique.

Contract evolution for the repair loop: when validation fails because the search
agent now emits a **new key/value that the data genuinely needs** (a new
engine, backend, format, engagement field, or top-level metadata that is
real and would be lost by pruning), the repair agent SHOULD update the contract
(`data/search_contract.json` and/or `data/model_contract.json`) to declare it,
**and update the corresponding tests in the same change** (rule 6b — the
contract shape lives in the per-file helpers, so a format change is a
one-place edit that ripples to all assertions). Only add a key when it is
real, traceable data — never to paper over a malformed snapshot. If a new key
is noise (a one-off artifact of a bad prompt), PRUNE it via
`self_correct_raw` instead of widening the contract. Distinguish the two: a
key that recurs across multiple backends/runs and carries real value → widen
the contract + tests; a stray/empty/malformed key → prune. Manual review is
still required before either lands.

**Contract versioning — additive vs breaking changes.** The contract is
versioned so OLD data can always be validated against the OLD contract and
NEW data against the NEW contract:

- **Additive change (backward-compatible):** adding a NEW key, a new enum
  value, or widening a constraint does NOT break existing data. Update the
  SAME contract file in place (`data/search_contract.json` /
  `data/model_contract.json`) and the tests in the same change. Old snapshots
  still validate (they simply lack the new optional key). No version bump.

- **Breaking change (backward-incompatible):** removing or renaming an
  existing key, changing a key's type, or removing an enum value makes OLD
  data fail the NEW contract. Do NOT edit the existing file in place. Instead
  create a NEW versioned contract — `data/search_contract.v2.json` /
  `data/model_contract.v2.json` (and so on for v3, v4, …) — that declares the
  new shape, and keep the old file untouched so old snapshots still validate
  against it. Update the validator (`scripts/validate.py`) and the tests to
  pick the right contract per data set: old raw snapshots / old models.json
  validate against the old contract, new ones against the new. The
  `generated_utc` timestamp (or a `contract_version` field) is what routes a
  snapshot to the correct contract version.

Rule of thumb: if every existing record still conforms after the change, it
is additive → edit in place. If any existing record would now fail, it is
breaking → new `*.vN.json` contract + validator/test routing. Never silently
re-validate old data against a changed contract.

This is the same rule §2.3b states for the DATA: an additive contract change
makes a new optional key survive ingest, and `check_no_value_loss` (validate,
`removal` stage) then keeps it — a key or a value that was in the previous
snapshot can never disappear from the store again, whatever the contract says.

Flow: bot refreshes + opens PR (PAT) → qa-validate (`validate` + `live-smoke`)
→ green → `auto-merge` squash-merges + deletes the branch. Red → the PR arms
nothing and dispatches nothing (issue #814): it is repaired by the §6s sweep —
rebase onto the fetched base, the implementer's own fix loop where a bot opened
the PR — or by a human, and qa-validate re-runs on the pushed repair.

**Fix the class, not the PR.** If the same validation failure shows up on
consecutive refresh PRs (same field, same kind of wrong link, same missing
engine), it is a defect in the search prompt, the contract, or the ingest
code. Fix it there, with a test, instead of patching every PR one round at a time.

Rules for the refresh run:
- **Only lightbrd.com** is used for X signal — no other X source.
- If the mirror is unreachable, **preserve last-known data**; never blank the
  store or README. Report the failure in the PR/commit instead.
- The PR body states what changed, how many models were added/updated for
  trending, and that it is auto-merged once qa-validate is green.
- The Nous token is read from the repo secret `NOUS_PORTAL_API_TOKEN`; never
  hardcode it in files or commit it.

<!-- agents:style -->
## 7. Style

- Terse, factual tables. No marketing fluff.
- One specific engine per t/s measurement (llama.cpp, Ollama, vLLM, SGLang,
  MLX, TensorFold, FreeToken, TensorRT-LLM, LiteRT, Strata, MLX-fast, DFlash2).
- Mark estimates as `(est)`. Note hardware on every figure.
- Attribute each model to its real creator/community source; do not republish
  one person's private curation as your own.
- **One person, one identity.** A commit's author and committer are the canonical
  `Name <email>` of a person — `Andy Holst <andy.holst@protonmail.com>`, `Asimov Agent
  <support@docondee.com>` — and no message may credit the author's own person a second
  time. A second spelling is not a harmless alias: GitHub synthesizes a
  `Co-authored-by:` for every author inside a squashed PR that differs from the merge
  actor, so a PR committing as `andyholst <andy@holst.se>` lands a commit whose author is
  already that person and whose trailer credits them again — measured, 27 times on
  `master`. `make check-commit-authorship` refuses both the duplicate and the spelling
  (issue #445); the one definition of who a person is lives in
  `scripts/agent_identity.py` (`PEOPLE`).

## 7b. TLL fleet — lifecycle, delegation and divergence gate

The eight `tll-*` lanes are host agents on several machines, started by the owner. The issue
thread is the ONE shared board; a PR is a delivery artifact, never a handover. `tll-docs`
owns the repository's prose — the contract ⇄ docs sync, the store architecture page
(`ARCHITECTURE.md` §2 plus `docs/store.md`) and the doc gaps a delivered PR leaves behind;
it never edits `data/`, a workflow or the generated README.

- **Comment on the issue BEFORE you do the work.** Every one of the eight lanes posts its signed comment on the issue thread before opening a branch, starting a review, running a verdict or rebasing a PR; `tll-planner` orchestrates from those comments. No gap: a lane that starts without a comment is out of the chain.
- **While you wait, keep the board current (issue #1232).** A test run, a CI pipeline or a blocked gate is WORK, not silence: post a status comment on the issue naming the machine as `user@hostname` (e.g. `asimov@omarchy`), what you are doing, what you are waiting for, and which issue or PR you can help with next. One comment per state change; it never replaces the claim, the PR comment or the signed handover, and it never claims an issue another machine owns. The other host reads these status notes to decide what to take next.
- **The issue owns the lifecycle.** A lane claims with `BOT <lane> · working on #<id> · branch <ref|none> · blocked on <x|none> · next <y>`, waits and re-reads before starting (race guard), and records each step on that issue's OWN thread. **The race guard has a floor: a minimum settle window between a wake-up and a claim — 180 seconds, pinned in `scripts/watch_monitor.py::CLAIM_SETTLE_SECONDS` and verified by `make watch-monitor --check`** (issue #1312: on #1310 two hosts claimed one issue 134 s apart within a single watcher cycle, and the duplicate was avoided only by a manual withdraw). A `C:`-marker wake-up is a prompt to RE-READ, never a licence to claim on the comment it just saw.
- **Lanes change locally and PUSH; CI verifies (issue #1423).** Make the change in the worktree, run ONLY the fast offline checks — as the ONE chained command `make prepush-check` (issue #1907: lint → findings pre-push → `openspec-check` → `architecture-check` → pipeline-failure ledger → owed-rows report, fail-fast, per-step banner; the same command `qa-validate`'s `validate` job runs, so a local green means the CI chain is green) — plus the PR-body check (`python3 scripts/pr_body.py --check-body-file <f> --branch <b>`) and the targeted unit module — then push, and confirm CI registered on the new head (`gh pr checks <n>`, `gh run view <id> --json jobs`) before reporting. Never pre-run the full containerised suite on the host before pushing: the full `make validate`, the whole `make test` and `make live-smoke` are CI-ONLY — they run on `qa-validate`. A local green on a head you never pushed is not a delivery.
- **Every TLL lane requires full local tests when no remote pipeline is used.** When you are not publishing or triggering GitHub/GitLab pipelines, run the full `make test` in the worktree (and `make validate` for data/contract changes). Do not publish an image or PR and do not trigger a GitHub/GitLab runner; local full tests are the verification path.
- **An implementer opens a PR and hands it over on the ISSUE**, never only on the PR: `BOT <lane> · pr #<id> · PR #<n> · base <sha> · handover tll-reviewer · <next>`.
- **The planner runs `make dispatch-check` before spawning a lane (issues #1416/#1458/#1569).** It refuses a CLOSED issue, an issue whose bound PR is already MERGED, a dispatch above the ONE active-lane ceiling (`ACTIVE_LANE_CEILING`, default 3), a `--claim <repo-relative path>` overlapping a path another ACTIVE lane already holds, and a NEWER active working-claim ANOTHER host holds on that issue's thread — so two hosts cannot dispatch the same issue. Exit 0 allow · 1 refuse · 2 undecidable; it spawns no lane and changes no state.
- **The planner reads the issue comments to delegate accordingly.** Before every dispatch it re-reads the newest comments, takes the newest signed handover as state, and posts `BOT tll-planner · dispatch #<id> · lane <lane> · base <sha> · done <criteria> · handover <next> · answering <comment-id>`.
- **The reviewer answers on the same issue**: `BOT <lane> · reviewing #<id> · PR #<n> · handover <tll-implementer|owner>`, then a signed `done #<id> · handover <...>`. A red check hands back to `tll-implementer`; a human decision hands to `owner`.
- **Always follow up on the issue.** Fixes, verdicts, re-dispatch and closure are comments on the issue; `handover none` is posted only when the issue is fully done.
- **After running CI steps locally, post a detailed report comment of the steps and how they went.** Because everything runs locally now, a PR is reviewable only from the report: post the stage runner's report (`make local-run`, written to `local-report.md` and posted with `--pr <n>` — per-stage verdict, command, rc, duration, and the full run output as a pure `log` block) as a PR comment, so another agent can read exactly what went well and what reddened, and pick up the work. Never post a report claiming stages ran that did not (`--pr` + `--dry-run` is refused loudly).
- **Minimize PR frequency and never duplicate a PR.** Before any push or PR creation, fetch the latest `origin/master` (the upstream default branch here), work from a worktree cut from that fetched base, and search open PRs/issues for the same scope. Update an existing reviewable PR instead of opening another; one issue per PR, and never create a duplicate PR while an open PR covers the same work. GitHub has no universal per-agent push quota, so this repository enforces its own conservative policy; never push `master` or merge a PR.
- **After a delivery, re-read the issue board and claim the oldest unclaimed actionable issue, or file an evidence-backed issue with a handover to `tll-planner`.** A `done`/`handover` comment followed by silence is not a delivery: the planner must be able to read the next step from a comment on the board.
- **Fetched-base sync is mandatory.** After every fetch/pull of upstream `master`, before taking an issue, run `make fleet-host-sync-check BASE=origin/master`. It compares each host lane's `SOUL.md`, skill and `config.yaml` with `git show <fetched base>:agents/...` and checks these markers in `AGENTS.md`; any divergence, missing profile or stale base refuses. The same seam is driven by a repo-side test in CI on PRs and on push to `master` (rule 6c/6m).
- **A 0-job `action_required` head is a never-started run, not a red gate.** When the newest qa-validate run for a PR head is `action_required`, has zero jobs and a bot actor (`github-actions[bot]` — the #1115 shape), a lane posts ONE FAILURE REPORT on the issue thread naming the run URL and the first evidence BEFORE any fix; the lane must re-push ONLY its own branch with an owner-git-identity empty commit and must verify with `gh run view <id> --json jobs` that the new run has jobs. Another lane's branch is never touched without a signed handover, and a queued/empty rollup is never reported as green.
- **The `tll-architect` owns wiki/documentation freshness (issue #1773).** Measure every documentation claim against the fetched tree: UPDATE a document whose statement is false, ARCHIVE a document whose subject is obsolete into `docs/archive/` with a dated marker, and FILE one `enhancement` issue per change carrying the measured evidence (rules 2/3b). A DAILY CI check runs offline `scripts/wiki_maintenance.py --check` as the `wiki-maintenance` job on the existing `refresh-bot.yml` schedule — rule 6t keeps ONE scheduled pipeline — and a weekly host cron `tll-wiki-maintenance` runs the architect profile to review the CI findings and file or close the corresponding issues. Never invent a value that cannot be traced to a real source, and never rewrite a generated artifact (`OPENSPEC.md`, `ARCHITECTURE.md` §10, the generated README) by hand. The existing "no cron / no new workflow" prohibition is amended ONLY for this documented duty.
- **Up to 3 `tll-implementer` lanes may run in parallel (issue #1767).** The ONE active-lane ceiling (`ACTIVE_LANE_CEILING`, default 3) applies to implementer lanes as a whole: at most three `tll-implementer` lanes may be live at once, each on a DISTINCT open issue, each in its OWN worktree and OWN branch cut from the freshly fetched `origin/master`, each with a signed `BOT <lane> · working on #<id> …` claim posted on that issue's thread BEFORE any work starts. Two lanes never share a worktree, branch or tracked-file write; no lane pushes `master` or merges a PR. Every lane push is lease-checked (`git push --force-with-lease`) so a lane can never overwrite a sibling's head, and each lane posts its board-visible claim → PR → handover bookend on its OWN issue thread. The planner's `make dispatch-check` ceiling and the per-lane `--claim` path guard (rules 3c/6m) still bind: a fourth lane, a duplicate issue or an overlapping path is REFUSED, never queued silently. A lane that cannot hold its own worktree/branch/claim does not start; it posts a status comment and hands back to `tll-planner`.
- No fleet cron, no new Actions schedule, and no lane may push `master` or merge a PR.

The no-publish/no-runner rule (§2 rule 1b), the no-duplicate-PR bullet (§7b), the detailed report-comment rule (§7b), and the local-only full-suite bullet (§7b) were added by issue #1963 and are review-required; their declaration is on that issue.
Rule 3c note: this section was added by issue #1209 and is review-required; its declaration is on that issue. The while-you-wait status rule was added by issue #1232 and is review-required; its declaration is on that issue. The continuous-cycle duty was added by issue #1258 and is review-required; its declaration is on that issue. The store-architecture page's artifact names were added by issue #1395 and are review-required; the declaration is on that issue. The push-and-verify rule was added by issue #1589 and is review-required; its declaration is on that issue. The dispatch-guard rule was added by issue #1586 and is review-required; its declaration is on that issue. The architect wiki-maintenance rule was added by issue #1773 and is review-required; its declaration is on that issue. The parallel-implementer-lanes rule was added by issue #1767 and is review-required; its declaration is on that issue. The merge-tree-index race verdict was added by issue #1822 and is review-required; its declaration is on that issue.

## 8. Regression guards (what each test catches)

Run `make test` (all deterministic guards) and, with keys, `make
pipeline-smoke validate-fetch` (live). Each guard exists because the failure
actually happened.

| Guard | Catches |
|---|---|
| `tests/test_card_fit.py` + `check_card_tables` (validate, `readme` stage) — what fits YOUR card (issue #337) | a card owner misled about their VRAM: the most-loved `VRAM` cell publishing the coarse `vram_tier` (it disagreed with the model's own `vram_min` for 20 of 46 models and sat below the smallest card a measurement had run on for 17); a per-backend "best" cell showing a figure measured on a datacenter part or a bigger card than the column claims (#260); a bare `B300` passing `in_scope()` because `_DATACENTER_HW` named `b200`/`gb300` but not `b300`, so a 21,000 t/s cluster figure earned `speed +11` and ranked 3rd; a card tier placed from a measurement on a BIGGER card (a guessed fit) or from a run whose own hardware names no card; a `weights-only` row sold as a proven fit; an Apple Silicon / CPU figure landing in a card tier; a tier silently dropped from the README, unsorted, missing its anchor, or rendered empty instead of as a named collection gap; the search legs no longer asking for the low-end cards (3060/4060/4060 Ti/4070, Radeon 6600/7600/9060 XT, `8gb`/`16gb vram`) |
| `tests/test_trending_for_your_card.py` + `check_card_trending` (validate, `readme` stage) — trending for YOUR card (issue #349) | a datacenter figure at the top of the trending list: `in_scope()` read SKUs only, so a hardware string naming a CLASS — the shipped `datacenter GPUs, 512 concurrent requests` behind Qwen3.8-27B's 28,340 t/s AGGREGATE figure — passed `hardware_vram_gb()` as `None` and was admitted, earning `speed +11.5`, the `Trend` cell and the top row's CUDA best (the fastest card a reader can buy was 500 t/s on an RTX 5090); a tier table ranked by the GLOBAL score, so a 32 GB figure tops the 8 GB table; a speed term earned by a card ABOVE the tier or by a `weights-only` fit; the section missing, below the most-loved list, missing a tier, reordered, or hiding a row; an empty tier not named as a collection gap; and a most-loved `VRAM` cell that does not name the card its headline figure ran on |
| `tests/test_query_coverage.py` — the searches name the ranked models | a trending model named by no query (a stale or broken derivation); the curated base replaced instead of extended; a sibling's query counted as covering a model; a search prompt that stopped asking for the ranked models; a guard that can be silenced (`--top 0`); **a ranked model asked only for throughput** — `footprint_query()`/`footprint_queries()` naming the model and asking for its vram/ram/context/weights, every leg carrying the footprint query as well as the t/s one, and the `--queries` print showing both (issue #414: a t/s answer can state no footprint, so the dimension gaps stayed open while every model had captured rows); **a ranked gap dimension asked by no query** — the footprint suffix is pinned to `data_gap_analysis.DIMENSIONS` via `DIMENSION_ASK_TOKENS`, `dimensions_not_asked()` names every ranked dimension no query asks, and `make query-coverage` exits 1 on one (issue #460: `storage_offload` missing on 59 models and `engine_min_version` on 35 while every model had throughput AND footprint queries — the suffix asked for four dimensions and the analysis ranked five) |
| `tests/test_data_gap_analysis.py` — `test_an_acquisition_gap_is_not_an_ingest_gap`, `test_the_real_store_splits_every_missing_dimension`, `test_the_report_and_issue_body_name_an_acquisition_gap` (issue #414) | a ranked gap blamed on the wrong work: a missing dimension reported as one undifferentiated "missing" when the captured snapshots state no such figure (**acquisition** — only a new search can close it) is a different job from one stated in prose only (**ingest** — structuring); the split not a disjoint union of `missing` on the real store; the report or the filed issue body not saying "not stated by any captured post"; and the issue-triggering signature changing, so the refresh re-files every dimension as a new gap set |
| `make pr-body` + `tests/test_pr_body.py` (rule 6e, issue #287) | the implementation PR body spelled in a workflow heredoc, where no target owns the text GitHub parses for the closure: a body no test could run (`cat > pr-body.md <<'BODY'` + `printf '\ncloses #%s\n'` in `issue-bot.yml`), a composer that closes an issue other than the one its branch implements (the shipped step is EXECUTED and its `--body-file` fed to `scripts/pr_closure.py`), a `make pr-body` recipe whose echoed command line or directory banner lands inside `pr-body.md`, a body composed for issue 0 when `ISSUE` is missing, and the workflow going back to its own heredoc/`printf` |
| `make pr-closure` + `tests/test_pr_closure.py` (rule 6e, issues #284, #872) | a merged PR that does NOT close the issue it implements: a chained reference (`Closes #271 and #276` closes only #271 — the measured PR #272, where the change landed and the issue stayed open), a branch that implements an issue whose body carries no closing keyword for it, a PR that closes an issue it does not implement (the refresh PR's `Closes #1` — the long-closed meta issue), the keeper collision — a drift-recording PR whose branch names the issue whose RUN surfaced the drift read as an implementation and REFUSED (measured PR #867, run 43285662684, unblocked only by a manual rename; the declared shape `ci/keeper-<slug>[-<issue>]` makes the reference legal and a keeper's false `Closes #N` still refused), and the checker not running on every PR (rule 6d) |
| `tests/test_pr_message.py` — `test_the_commit_gate_discriminates_an_archive_squash` + `test_the_commit_claim_parser_lives_in_pr_closure` (rules 6e/6d, issue #852) | the push-side commit gate inventing an implemented issue from the FIRST `#<n>` a squash names: every rule-6f-mandated archive commit (`chore(openspec): archive … #845/#846 … (#851)`) demanded the five #771 sections it is not required to carry and was refused closure — measured on run 43216532672 reding `8965a45`, deterministic and unrepairable (no fixer runs on a master push), while the identical-shaped commit `f44c156` passed only because its title happened to name no `#<n>` first; the gate now reads the CLAIM (`implement #<n>` verb or a closing binding) through the ONE parser `pr_closure.implemented_issue_from_message`, the real `8965a45` message passes the real CLI, an `implement #635` title without the sections stays RED, and the claim pattern may not be re-spelled outside `pr_closure.py` |
| `tests/test_data_gap_analysis.py` — `test_a_whole_starved_leg_changes_the_signature` + `test_a_single_empty_snapshot_stays_informational` (issue #856) | a whole search leg capturing nothing while the gap analysis reports only `raw_snapshot:cpu informational=True`: a backend whose newest run has raw snapshots but ZERO models across ALL of them (`"models": []` on every `cpu-<8-digit>.json`, measured 2026-11-11: 7 empty snapshots while nvidia/metal captured) is a GAP and must change the signature — deduped on `starved_leg:<backend>` (backend only, never the run stamp — a signature that churns every refresh re-files the same gap, issue #472) — and say which leg, how many snapshots and which run date; and the opposite: a single empty snapshot inside a leg that DID capture must stay informational and never file |
| `tests/test_data_gap_analysis.py` — `test_declared_estimates_surface_as_a_reaskable_class` + `test_the_declared_estimate_detector_is_one_detector` (rules 6d/6g/6o, issue #936) | rule 2's published placeholders invisible to the acquisition chain: a `(est)`/`(estimated)`-marked footprint value (measurement-level OR model-row) that the analysis does not report as a re-askable `declared_estimates` entry naming model+field in the report AND the filed issue body; the signature carrying the class per MODEL instead of per FIELD (the #472 churn class); a measured value entering the class; no report section / no `reask_estimate:<field>` signature entry when estimates exist, and their opposite when none do; and a second copy of the marker regex — `scripts/declared_estimate.py` is the ONE detector, its `FOOTPRINT_FIELDS` byte-equal (order included) to `DIMENSIONS`, and `data_gap_analysis.py` may not compile the marker itself |
| `tests/test_data_gap_analysis.py::test_the_gap_issue_body_ends_with_a_newline` (rules 6c/6g/6i, issue #1002 landed by PR #1003; the §8 row it owed is tracked as #1005) | a filed data-gap issue body that does not end with a newline: the body's final line is the invisible `data-gap-signature` dedup marker and the line-reading fake-`gh` `issue create` stubs (`_GH_STUB`, `_GH_STUB_LABELS`) drop a marker line when the body is unterminated — the signature never reaches the recorded store line, so re-running the filer re-creates the gap issue forever; the shared assertion couples the renderer (`scripts/data_gap_analysis.py`'s `issue_body`: `"\n".join(body) + "\n"`) to the stubs, and the test walks the REAL `file_issue` → stub path proving the marker is a complete line, not trailing text of a returned string |
| `tests/test_worktree_base.py` (rule 6n, issue #271) | work starting from an unverified base: a checkout that is behind the fetched tip passing `make base-check`, an unfetchable base passing at all; a worktree cut from the clone's own stale tip (so the fetch never happened) or created INSIDE the repository where `git add -A` would commit it; an existing branch silently RE-CUT (`worktree-new`) instead of resumed; the caller's checkout being switched or the local `master` moved by the seam that is supposed to leave it alone; the base branch itself becoming a worktree target; a resume that cannot work in a one-ref clone (the measured #271 `pathspec … did not match`, while a bare `git checkout` still fails on the same fixture); a resumed branch resetting local-only commits (`-B`) instead of reporting drift; a job that has written nothing REFUSING to advance and discarding its whole run (`base-advance`, issue #448 — the measured refresh where 4/4 search legs went green and `aggregate` refused a checkout 2 commits behind), an advance that resets a dirty tree or a HEAD with its own commits, or an advance reported as having moved when it did not; the rule missing from AGENTS.md's own wording (including the always-fetch half — a run that starts from a base it never fetched, or never reports the base it read), the three targets missing from the Makefile, or the guard unwired from `make _test` (rule 6d); **a run that re-asserts its base AFTER the work exists** (`branch-adopt`/`base-rebase`, issue #500 — the measured run 39548077538, where a moved `master` refused the commit step and discarded a finished implementation), an `adopt` that refuses a branch cut from a behind HEAD or discards the uncommitted work, a re-run that re-cuts an existing branch instead of attaching it, a `rebase` that loses a commit on conflict instead of exiting 3, or a rebase that runs on a dirty tree; **a cut that declares `ISSUE=` whose branch NAME was not validated through `pr_closure.implemented_issue` AT THE CUT (issue #807 — measured PRs #805/#803: a name parsing to another issue stayed green at every local seam and red only at the PR webhook on BOTH `closure` and `validate`, and renaming the branch closed the PR for good), a seam that re-spells a second issue parser (rule 6d), an attach to an EXISTING branch refused by this rule (the #500 rescue path must stay open), or the bot's cut missing its `ISSUE=$ISSUE` wiring**; **the checkout-provenance pin (issue #1595):** `test_check_advance_and_adopt_name_the_checkout_they_read` locks that `check_advance` and `adopt` name the checkout they read through the additive `path=` key — a run never advances or adopts a base it did not verify |
| `tests/test_workflows.py::test_bot_verification_protocol_is_documented_and_guarded` (rules 6d/6j) | the one-bot-at-a-time protocol leaving AGENTS.md (the order, the fix-PR-carries-its-guard contract, the `auto-merge`-only merge rule, the post-merge verification pass); a guard no longer being the FIRST step of the job that carries it in a pipeline `BOT_GUARDS` names — the reorder that silently invalidates every claim the protocol makes about who may start a bot |
| `tests/test_queued_run_alarm.py` — the queued-run alarm | a job stuck in `queued` reported without its runner label; a second sweep commenting again (marker dedup broken); a run counted twice because both the `queued` and `in_progress` queries return it; the sweep still green while a job is stuck |
| `tests/test_queued_run_alarm.py` — `test_every_alarm_step_runs_whatever_a_sibling_decided` (issue #1024) | a red detector step SKIPPING the rest of `queued-alarm.yml`'s `alarm` job — measured on dispatch run 43698769068: `make sweep-alarm` exiting 2 at step 4 skipped `make pipeline-failure-issue`, the ledger landing, `make owed-rows-check` and `make check-branch-protection`, so sweep failure 43147959554 was neither filed nor recorded in the ledger and the #969 re-diagnosis pass never ran; a detector step without `if: ${{ !cancelled() }}`; a verifier that passes on the planted pre-change shape (the guard must go red on the old file); an `alarm` step condition that bypasses the refused `guard` job instead of leaving `needs: guard` to gate the job |
| `tests/test_hermes_prompts.py` — prompt shell strings | an unescaped `"` in a `-z` prompt closing the string early (every search dies) |
| `tests/test_hermes_prompts.py` — trailing `\` + `make -n` | a `hermes -z` recipe whose `-m nous-deepseek …` line runs as a separate command (Hermes without alias → HF 403) |
| `tests/test_hermes_prompts.py` — `--reasoning` on every call | a search burning its whole output budget on reasoning and writing no snapshot |
| `tests/test_engagement_contract.py` | raw → ingest → store failing `model_contract.json` (the real PR #50 snapshot with model-level `reshares` is the fixture); stray keys not pruned; ingest and contract key lists drifting |
| `tests/test_code_review.py` | the code-review bot's secret contract drifting: an undeclared secret reported with NO API read; the declared contract not matching the workflows' references in either direction; `GITHUB_TOKEN` not being exempt (it is supplied by Actions, never a repository secret); a COMMENTED reference counted as a read (issue #313) |
| `tests/test_ci_wiring.py` | a CI entry point that never runs: the dead `python3 -m pytest … 2>/dev/null ||` branch (pytest is absent from the test image and stderr was discarded, so the intended entrypoint never executed and the suite stayed green); a hand-maintained module chain a new test file could be missed from; a runner that does not stop at the first red or does not show the failing module's output; a suite that discovers nothing and reports success (issue #192) |
| `tests/test_engine_registry.py` (offline: `tests/fixtures/github_meta.json` = real GitHub metadata of every registered engine; `ENGINE_REGISTRY_META_FILE` switches `fetch_repo_meta` to it) | the classifier refusing ANY registered engine (it refused MLX-fast); a new engine needing a fix-bot round instead of registering at ingest; a harness / agent framework / app / benchmark / unknown / unreachable / non-GitHub repo being registered (classification table + real refresh-#72 snapshot: `quillan.cpp` registered, `DeepSeekHarness` refused); `engine_repo` leaking into the store; `check_engine_kind` passing a registered harness; `engine-check` failing instead of reporting; a FABRICATED engine (a name carrying a quantization **or hardware** token: the measured `FP4-Local` and its `NVIDIA FP4-Local` spelling from #378 — while an engine that merely appears in a model name, `WebLLM` in `Llama-3.1-8B (WebLLM)`, must NOT be refused) reaching the store and reding the refresh PR instead of being refused at ingest with the post named — while a genuinely new engine must still pass and still red validation for a human (issue #458) |
| `tests/test_engine_registry.py` — `test_repeat_warn_fails_the_check`, `test_first_seen_warn_stays_report_only`, `test_declined_engine_never_counts_as_repeat`, `test_oldest_dated_capture_decides_first_seen`, `test_shipped_raw_has_no_stale_warn` (rules 6c/6d/6m, issue #972) | a WARN repeating forever behind a green gate (measured: `mlx.fast: no-repo` across all 49 raw captures, every gate green): `--check-raw` reporting a repeat without FAILING it; first-seen read from a new state file instead of the OLDEST dated capture naming the spelling; a fresh capture laundering an old spelling's age (oldest wins); a `NON_ENGINE_*` declared refusal aging red as a repeat instead of settling OK; an undated capture counted as aged instead of `first seen unknown`; or the shipped `data/raw` carrying an unresolved repeat WARN |
| `check_engine_kind` (validate, data stage) | a registry entry that is a known non-engine, or an `auto` entry without a cited source |
| `tests/test_fix_loop.py` | fix loop aborting on the first red check, never stopping when green, ignoring the round cap, losing the failure report; running the slow unit suite before the validate checks are green; negative-test fixture lines ('FAIL: m1 …') polluting the failure summary; a Hermes round with no time bound, so a hung round is killed by the job's `timeout-minutes` instead of by the loop (measured: 1 h 58 m inside round 1 of 3, run 39124432576); a red PR repaired in isolation without merging the base first, so a failure the BASE already fixed costs LLM rounds (measured: run 39183131652 on PR #377); a round that changes nothing still buying the next round; the loop's `$REPORT.notes` scratch file (`: >"$NOTES"` created it in the checkout root whatever happened) reaching the tree — `.gitignore` ignored only the exact name `qa-report.txt`, so a bot's `git add -A` committed a 0-byte `qa-report.txt.notes` into PR #387, and a non-empty one would publish a hung round's notes inside the repository (`test_scratch_notes_stay_out_of_the_tree`, issue #390) |
| `tests/test_workflows.py::test_the_guard_registry_is_derived_from_the_tree` (rule 6j, issue #313) | the guarded-pipeline registry drifting from the tree: a workflow carrying a guard step that `BOT_GUARDS` does not name, a registered pipeline that lost its guard, the registry and the workflow disagreeing about WHICH job holds it, a `workflow_dispatch` workflow with no guard at all |
| `tests/test_workflows.py` | refresh PR authored by `github-actions[bot]` (approval gate); NO pipeline dispatches a repairer — the retired fix pipeline reappearing as a job, a dispatch, or a `workflow_run` trigger is a finding (issue #814); push not gated on green; **a job that commits as anything other than `Asimov Agent <support@docondee.com>`** — checked in EVERY job whose `run:` reaches `git commit`, in every workflow, on the identity itself rather than on the existence of a `git config` line (issue #324: the old assertion read `fix-bot.yml` alone); pushes with a token that doesn't re-trigger CI; missing live smoke per backend; any workflow pushing master or merging outside qa-validate's `auto-merge` job; `auto-merge` running on red / draft / fork PRs, without `live-smoke`, with `GITHUB_TOKEN`, `--admin`, without `--delete-branch` or without `--match-head-commit`; **a pipeline OPENING a draft PR** (`--draft`) — valid, green and permanently unmergeable, since `auto-merge` requires `draft == false` (rule 6e, issue #276); refresh-bot with a single on-the-hour cron (GitHub delayed it ~6 h / dropped it) |
| `tests/test_workflows.py` — `test_auto_merge`'s full-message guard (rule 6d, issue #787) | auto-merge landing a squash commit composed from the PR TITLE alone: a bare `gh pr merge --squash` gives master a title-only commit, so `make commit-message-check` on the push to master REFUSES every bot merge (measured run 43050329961: squash `d3d4116` was the single line `fix(tech-debt): implement #779 archive-check gates the closing PR (#785)` — none of the five #771 sections, no bound `Closes`, master permanently red after each merge, every later agent misled into blaming its own PR); a merge step that does not read the merged PR's own title and body (`gh pr view --json title` / `--json body`) or does not pass BOTH to the merge (`--subject`, `--body-file`); and (issue #1709, PR #1708) `test_auto_merge_holds_a_non_conforming_body` names the message-pattern hold contract: a non-conforming body can never be squashed — the hold step writes its verdict and the merge step is gated by that hold verdict, so a body the push gate refuses cannot land through auto-merge |
| `tests/test_workflows.py` — `test_fix_bot_push_behaviour` (runs the REAL commit step in a temp clone with the repo `.gitignore`) | the PR #80 loss: green loop, then `git add -A -- . ':!qa-report.txt'` exits 1 on an ignored path and nothing is pushed; qa-report.txt/comment.md committed; a scratch SIBLING of the report (`qa-report.txt.notes`, issue #390) swept in by `git add -A`; the PR comment claiming 'pushed' after a failed push; no qa-report artifact |
| `tests/test_fix_loop.py` — budget + report | `--reasoning low` burning the whole output cap and wasting the round (no same-round retry with `none`); an ordinary fix failure retried with reasoning off; passing checks' fixture noise in qa-report.txt / the summary |
| `tests/test_engine_registry.py` — `test_app_bundled_inference_server`, `test_search_prompts_look_up_missing_repos` | a real inference server that ships a GUI (mlx-serve, oMLX) refused as an app; a chat UI that merely supports an engine accepted; search prompts not asking for one verified repo lookup when the post links none |
| `tests/test_engine_registry.py` — `test_capture_meta_keeps_the_fixture_covering_the_registry` | the refresh commit step dropping `tests/fixtures/github_meta.json` from EITHER list — its `git diff --quiet` change check or its `git add` list — so a refresh that captured the engine metadata at ingest leaves it uncommitted, and the next run silently re-ingests against a fixture that no longer covers the registry (issue #745, the §8 row owed by the #505 capture / PR #744) |
| `make nerve-check` + `tests/test_nerve_key_wiring.py` (rule 3e) | a plugin credential wired under a NAME the plugin's pinned source does not read (e.g. `JEV_KEY` for `keeltrace/hermes-nerve`) or under a PROVIDER the setup does not run (the plugin's own default `openrouter` instead of production's `typesafe`) — the mapping is `jev_provider` → `OPENROUTER_API_KEY` / `TYPESAFE_API_KEY` / `OPENCODE_API_KEY`, so a mismatch forwards a variable nothing reads and the plugin keeps failing on its real name; the plugin not pinned by commit; a key baked into the image (`ENV`/`ARG`), copied in a `config.yaml`/`.env`, or passed as a literal to `hermes config set`; a run without the key degrading instead of failing loudly; the check not wired into a make target CI runs (rule 6d) |
| `tests/test_agent_skills.py` + `make check-agent-skills` (rule 6p, issues #549/#638) | a bot leg with no project skill behind it: a `hermes -z` recipe that preloads nothing (its rules are inline again), names a skill that does not exist (the run has NO contract and reports success), a skill whose frontmatter `name` disagrees with its directory (so `-s` cannot resolve it) or that lost `## Inputs`/`## Output`/`## Rules`, the unattended contract inlined in a recipe, a prompt that grew past `PROMPT_BUDGET` (900) — the search legs carried 1.7–2.3 KB each plus three ~4.7 KB rule variables before #638 — a rule moved into a skill that never arrived there, a recipe that restates a retired rule, a `Makefile` that lost the seam or the `_hermes-skills-register` target, a `_setup` that no longer registers the directory and reads it back, a workflow that reports rc=3 as anything but "the agent asked for input", and a leg recipe or skill that INSTRUCTS `gh <subcommand>` although the base image has no GitHub CLI — unreachable code the agent fails on or skips silently (issue #194), while a sentence stating gh is ABSENT stays legal |
| `make secret-scan` + `tests/test_secret_scan.py` (rule 3d) | a credential shape reaching a push or a PR (gitleaks over the working tree incl. staged files, `.gitleaks.toml`); a widened allowlist that exempts a REAL value instead of a documented placeholder; the scan or its self-test missing from qa-validate's `validate` job (rule 6d); the history scan reporting a fake clean in a worktree it cannot read; the self-test no longer proving that a planted credential IS detected (`make secret-scan-self-test` — a scanner that silently does nothing is a false green); and — issue #836 — the gate going red on gitignored build artifacts (`scripts/secret_scan_report.py` classifies every finding by `git check-ignore`; a finding in a committable file must fail, a finding only in a gitignored artifact must not, a scan that wrote no report must exit 2 loudly) |
| `tests/test_commit_authorship.py` + `make check-commit-authorship` (rule #317/#445) | a commit that credits anyone but the repo's own people: a disallowed author/committer, a `Hermes Agent` trailer (the measured `hermes@nousresearch.com`); **a commit that credits its own author a second time** — the synthesized `Co-authored-by: andyholst <andy@holst.se>` beside an `Andy <andy.holst@protonmail.com>` author, 27 commits on master — and **an author written as a SECOND SPELLING** of a known person, which is what makes GitHub write that duplicate in the first place (the canonical pair is named in the failure); **GitHub-synthesized squash identities read back inside the range as `legacy=N` merged history, never as violations** (issue #835: a stale `origin/master` ref re-admits master's 101 `Mr. Asimov <support@docondee.com>` squashes and 2 pre-protection pushes; the shape is classified, a feature commit claiming that name as agent-committed is still refused, and `--identity` stays strict) |
| `make check-secret-output` + `tests/test_secret_output.py` (rule 3d, issue #219) | a secret VALUE that reaches a log, a process list or a committed file at run time — printed (`echo "$NOUS_API_KEY"`), passed on a command line (`-e KEY=$KEY`, `--build-arg KEY=$KEY`), xtraced (`set -x` beside a key read), dumped (bare `env`/`printenv`), interpolated into a `run:` block (`${{ secrets.X }}`), or committed as a credential-shaped literal; the guard or its test missing from qa-validate's `validate` job / `make test` (rule 6d); a rule the repo itself violates passing (the guard runs over THIS tree); and the §3d rule that the scan covers the RUN LOGS and that a value found in one is ROTATED leaving AGENTS.md (issue #351) |
| `check-secret-output`'s `whole-stdout-into-output-file` / `whole-stdout-into-log` rules + `tests/test_secret_output.py` (rule 3d/6c, issue #346) | a workflow step copying a command's WHOLE stdout into `$GITHUB_OUTPUT` or the log: the implementer's verdict step (`make issue-verdict \| tee /dev/stderr >> "$GITHUB_OUTPUT"`) put `make`'s echoed recipe line in the output file, failed with `Invalid format` AFTER the implementation was done and skipped push/PR/outcome (runs 39026771566 / 39040036748), and the same shape copies a stream a target printed into a public log where GitHub masks only registered values; the shipped step's own `run:` text executed against a stub `make` carrying a secret-shaped line (only `verdict=` may survive), and a refused verdict (exit 2) still failing the step |
| `make scrub-log` + `tests/test_scrub_log.py` + the `raw-agent-log-captured` / `raw-agent-log-printed` / `agent-target-does-not-scrub` / `scrub-seam-does-not-redact` / python `prints-secret-value` rules (rule 3d/6c, issues #351/#355) | an agent's stream printed RAW into a bot job's console log: the implement step wrote the whole Hermes stream to the step log, where GitHub masks only the values it REGISTERS (a URL-encoded, base64 or sliced value sails past — rule 3d); a capture-to-file with no redactor in the same step (one edit from printing it); a step printing the captured file (`cat implement.log`); a **Python** script that reads a key value out of the environment and prints it or a slice of it (`print(key)`, `f"{key[:8]}"`), which no shell-shaped rule can see; a public target that runs the agent without redacting its own recipe, so every caller of `make search-*` / `make fix` — the matrix step `make search-${{ matrix.backend }}` and `fix_loop.sh`'s `"$MAKE" fix 2>&1 \| tee "$log"` — prints the whole conversation, which is how the search legs came to print `FIRECRAWL_API_KEY=<what to put there>` in the agent's own prose (measured, 4 runs: the placeholders were `<key>`, `…`, `fc-xxx`, longest 7 characters — one paste from a live key); a `scrubbed_run` seam gutted so it no longer calls the redactor; the dynamic invocation form `make search-$…` un-covered when one leg loses the seam; the redactor printing a value or a fragment of it instead of a fixed `***`; an unbounded print (the tail is capped); a missing log reported as a clean run; a too-short value shredding the log; the raw capture uploaded as the run artifact instead of the REDACTED one; the capture not gitignored or not reset out of a commit; a multi-round caller (`scripts/fix_loop.sh`'s `FIX_ROUNDS` `make fix` rounds against the same `$(HERMES_LOG)`) whose LAST round truncates every earlier round's capture — the detached-round message the artifact exists to keep (issue #566) vanishing the moment round 2 starts (issue #631); the seam's `--append` losing the per-invocation timestamped delimiter or weakening redaction across the appended segments |
| `tests/test_scrubbed_run_seam.py` + the positional `scrubbed_run` seam (rules 3d/6c, issue #632) | the seam splicing the command into the single-quoted `bash -c` script text — a command carrying a single quote, the prose quoting AGENTS.md §4 TELLS prompts to use, closes the `-c` string early, so bash parses the remaining prose as a command and the leg dies with `unexpected EOF while looking for matching '` far from its cause (measured against the old seam with a probe command); the suite drives the REAL shipped seam through a fixture Makefile: the quoted-prose command must run intact (rc 0, no syntax error), the seam text must run it as `eval "$$1"` behind a positional terminator with `$(subst ','\'',…)` escaping and must NOT contain the old `-c '$(1)` splice, and the positional hand-off must not weaken the redaction (value off the console, mask printed, both capture files written) nor the pipefail status contract (a red command keeps the leg red) |
| `tests/test_search_key.py` + `scripts/require_env.py` + `_search-preflight` (rule 3d/6c, issue #357) | a search leg told to authenticate with a variable that does not exist: the four `_search-*` prompts carried `Authorization: Bearer \$${FI...KEY}` (13 characters, byte-verified; present since `0b35b1a`/#15), so the header resolved to nothing and every leg failed with HTTP 401 while `FIRECRAWL_API_KEY` was set in its own environment — and the agent, finding no key, wrote `export FIRECRAWL_API_KEY=<what to put here>` into a public log (30 such lines across 76 runs; measured clean, no value exposed, nothing to rotate); a leg that runs WITHOUT a usable credential and narrates instead of failing (`require_env.py` must exit 2 on a missing OR empty name — the shape a missing secret takes at run time — naming the variable and how to set it, never printing a value); an escaping change that lets the shell EXPAND the secret into the prompt (asserted at the shell level, not by reading the Makefile — a backslash too few puts the value in the agent's prompt and from there in the log); a public search leg that skips the pre-flight, or a `--allow-unconfigured` opt-out reaching a workflow; and a RECIPE that names the variable at all (issue #638: it is named once, in the `data-search` skill, so a prompt can never expand the key into its text) |
| `tests/test_agent_shell_keys.py` + `make agent-shell-keys-check` (rule 3e/6c, issue #359) | a credential that reaches the container but not the AGENT's shell: a key forwarded only as `-e <NAME>`, which Hermes strips from its terminal (the measured refresh-leg `HTTP 401` with `FIRECRAWL_API_KEY: ***` set) — proved RED against Hermes's real `LocalEnvironment` with plain names and GREEN with `_HERMES_FORCE_<NAME>`; a run wrapper forwarding a key that `AGENT_SHELL_KEYS` does not list; a forced name carrying its VALUE on a command line (`make -n` with a sentinel); make exporting an empty forced name for an unset key, or re-creating one inside a container (the check must prove what `docker run` forwarded); a key missing from the container read as a pass instead of a loud exit 2; the check unwired from `live-smoke`, the search pre-flight or `make test` (rule 6d) |
| `tests/test_hermes_prompts.py` — the engine rule (issues #377/#638) | a search leg that fabricates an engine out of a model name or a quantization, so a stored figure is attributed to an engine that does not exist and the refresh PR dies on an unregisterable engine; the engine rule drifting back into inline copies (it once lived in a `Makefile` variable expanded into four ~2 KB prompts); the rule leaving the recipes and never arriving in the `data-search` skill it moved to; the rule losing the engine-naming requirement, the model/quant prohibition, the skip-the-measurement fallback, or its registration / fork / `engine_repo` / verified-search rules |
| `tests/test_hermes_prompts.py` — the non-interactive flag set (rule 6c, issue #351) | a headless `hermes -z` recipe that passes `--yolo` WITHOUT `--accept-hooks` (a separate flag, `hermes --help`): an agent run that needs input DETACHES (`Input required; detached without cancelling`) instead of proceeding or failing loudly — measured on run 39079759124, where the implementer burned 10m21s, returned rc=2 and the pipeline could only report "no implementation"; the flag set kept in one Makefile variable so a recipe cannot carry half of it |
| `tests/test_workflows.py::test_issue_writes_use_the_default_token` (rules 6b/6c, issue #277) | an issue write made with a token that cannot write issues: the data-gap filing stepping to the owner PAT (no Issues scope) so the issue landed UNLABELLED while `gh` exited 0 — both bot queues then read `candidates=0` / `action=none` and the implementer's and reviewer's jobs were skipped on every green run; the same class in `code-review-bot`'s filing step; a job that writes an issue without declaring `issues: write`; a guard that finds no issue-writing step at all (vacuous) |
| `tests/test_data_gap_analysis.py — test_engine_min_version_*` (issue #163) | closing the ranked `engine_min_version` gap by invention: a structured value whose version-like tokens (and a distinctive token) are not present in the model's own captured `data/raw/*.json` text; a model whose post states no build/flag being filled anyway; the closed gap silently reopening (coverage floor, and the analysis reporting at least the 29/30 missing models the filed issue recorded); **and laundering a claim through the exemption (issue #883)** — the evidence and post-URL checks exempt ONLY a value carrying the declared-estimate marker, so an unmarked invented value stays fully gated (two boundary checks pin both directions) |
| `tests/test_data_gap_analysis.py` — `test_untraceable_engine_build_prose_is_declared_unverified_in_the_store` (rules 2/3b/6c, issue #883) | engine-build claims no captured post supports staying unattributable free text in `why`: the shipped store's untraceable `engine_min_version` class must be EMPTY — the five flagged rows (`bonsai-2-9b-apple-silicon-yukon`, `qwen2.5-0.5b`, `qwen3-8-flash-next-125b`, `gemma-4-e4b`, `qwen3.8-27b-r9700-vllm-dflash2-w4a16`) each carry a model-level `engine_min_version` marked `(est)` that the report lists as a re-askable declared estimate (rule 2's declared-estimate half), and none may reappear as an `unstructured` claim; the acquisition half — a capture recording the Yukon `mlx.fast` challenge build, SonicBoom 0.0.3 or vLLM 0.28-on-Windows-ROCm-7.15 — stays open in #878/#883 until a real post lands |
| `tests/test_data_gap_analysis.py` — `test_storage_offload_backfill_traces_to_the_captured_source_text` + `test_storage_offload_coverage_can_never_shrink` (issue #364, PR #366; the §8 row this file owed was tracked as #369) | closing the ranked `storage_offload` dimension by invention: a structured value with **no captured** source text behind it, and the closed gap silently **reopening** (the coverage floor that keeps a closed dimension from shrinking back to missing). Both live in `tests/test_data_gap_analysis.py` beside the `engine_min_version` rows |
| `tests/test_data_gap_analysis.py` — `test_a_stated_figure_no_post_supports_is_its_own_class`, `test_the_real_store_reports_only_figures_it_can_point_at` + `check_untraceable_figures` (validate, `data` stage) — a stated figure with no post behind it (issue #470) | a gap reported as work that can never close: the analysis called a model-level figure `unstructured` ("stated in prose only — an ingest job") while NO captured post stated it, so the only outcomes were inventing the attribution (`test_structured_dimensions_trace_to_a_real_post` forbids it) or deleting the prose (rule 3b forbids it) — measured on `gemma-4-12b`'s `256K ctx.`, one of 5 `unstructured:context_tokens` models and the only one with no captured post behind it; the class now has its own `untraceable` bucket, named as a CAPTURE job in the report and the filed issue body, the four classes stay a disjoint partition of `missing`, the class adds NO signature entry (one issue per untraceable sentence would re-file the dimension on every refresh), and CI FAILS a stated figure whose row cites no real `…/status/<id>` post while REPORTING the history it cannot repair without breaking additive-only |
| `tests/test_data_gap_analysis.py` — `test_a_raised_tps_keeps_the_footprint_trace`, `test_an_unreconcilable_identity_is_reported_loudly`, `test_a_measurement_without_a_source_post_needs_equal_tps`, `test_a_joint_raise_is_still_credited_to_neither` (issue #912) | the #411 identity join silently losing a footprint trace after a legitimate rule-3b t/s RAISE: `(engine, tps, hardware, source_post)` keyed tps as a STRING, so when `merge_engines` raised the stored figure above the captured one the tuple stopped matching and the text degraded to untraceable — the join now ALSO matches by post identity `(engine, hardware, source_post)` with a NUMERIC t/s comparison (stored >= captured is the same run), a measurement with NO source post keeps numeric EQUALITY, a post identity whose t/s comparison fails credits no row and is printed loudly (`measurement-identity:` line with the missed tuples), and a joint raise still credits NEITHER row |
| tests/test_data_gap_analysis.py -- `test_a_fluctuating_starved_leg_refiles_only_the_new_entry`, `test_a_gap_set_is_filed_once` + `test_one_issue_per_changed_gap_set` (rules 6c/6d/6m, issue #996; the §8 row it owed was tracked as #1001) | a fluctuating search leg (12/31/17 entries — issue #939's own numbers) refiling the same gap each sweep and starving the other 18: `_file_gap_issue` deduped on a whole-SET signature hash, so one volatile `starved_leg` entry re-filed the entire persistent gap set — three identical `context_tokens` issues in five hours; the filer's signature is now per entry (only the NEW entry files), a changed gap set files one issue, and the whole-SET re-file stays red without a data change |
| `tests/test_data_gap_analysis.py::test_the_filer_creates_the_label_the_bots_trigger_on` (rules 6b/6c, issue #277) | a filer that relies on a label the repo does not have (GitHub ignores it, the issue is filed unlabelled, and `gh issue edit --add-label` cannot repair it); a label that cannot be created accepted silently; a failure message that hides `gh`'s own refusal |
| `tests/test_workflows.py::test_a_step_that_calls_make_runs_after_the_checkout` (rules 6c/6d, issue #281) | a step that runs `make` before its job checked the repository out — measured on the implementer: `make issue-thread` in step 2/19, `No rule to make target 'issue-thread'`, checkout and the other 15 steps SKIPPED, so issue-bot could not implement anything while every other bot stayed green; a job that calls `make` with no checkout at all; the resolver ceasing to be repo-free; the thread step slipping back above the checkout or losing its empty-file guard; a guard that finds no make-calling step (vacuous) |
| `tests/test_workflows.py` — `test_issue_bot` (rules 6e/6d/6t, issue #1029) | the implementer bot reacting to anything but a dispatch (an issue number, or the empty-number backlog sweep — the `issues: [opened]` auto-start and the weekly cron were REMOVED, so no bot-authored issue or scheduled slot can start an LLM pipeline); the sweep picking an issue that already has a branch/PR instead of the oldest unhandled one; two implementers for one issue (a concurrency key not keyed by the issue number, on either path); `make implement-issue` not running `_setup` in the same container as the hermes call (measured: alias missing → `HF_TOKEN` → `HTTP 403`); the outcome comment using the owner PAT instead of the default token (`Resource not accessible by personal access token (addComment)`); a run with no implementation staying green; a raw `hermes` call in the workflow instead of `make implement-issue`; a PR opened with `GITHUB_TOKEN` (held for approval) or against the wrong base; a missing `closes #<issue>`; the bot merging a PR itself; implementing a CLOSED issue; a re-run that force-pushes instead of resuming the issue's branch; the fix loop missing or the fix push not gated on green; no outcome comment on the issue |
| `tests/test_issue_review.py` + `tests/test_workflows.py` — `test_issue_review_bot`, `test_issue_bot_announces_its_window`, `test_the_queue_rule_has_one_implementation`, `test_the_reviewer_never_edits_an_issue_inside_a_window` (rules 6c/6d, issue #179) | two bots writing one issue: a reviewer that refines a body an implementer's run has already read — the 3 h window (a run in flight, implementer activity younger than `REVIEW_GAP_HOURS`, or the issue within the implementer's next 3 sweeps); a boundary read from the wall clock instead of an injected one (2 h 59 m must defer, 3 h 01 m must review); the queue rule kept twice (shell in `issue-bot`, Python in the reviewer) instead of one `make issue-queue`; an implementer `pick` that ignores a live reviewer marker; a start comment posted after the body is read, on one path only, or with the owner PAT (which cannot comment); a reviewer that rewrites the body on the window path (the hash proof), replies twice in one window, or edits a body inside one; a rewrite that drops a `data-gap-signature`/`tech-debt-signature` marker (the dedup key another bot searches for); a marker a run wrote blocking its OWN guard re-check; a reviewer that pushes, opens a branch or merges; a silent review (no `comment.md`) reported as green; **a verdict that carries no timestamp** — the implementer taking an issue the reviewer judged `needs-refinement` because a label is only reported and never held; a verdict held for ever because the label alone was trusted (a cancelled run's label must release the issue when the reviewer's newest marker is older than `VERDICT_TTL_HOURS`); a skip note posted twice in one review round (it must be idempotent per `since`), not posted at all, or posted as a label/body edit instead of one comment; a `pick` job that skips the note when the pick is empty — measured in `issue-bot.yml` as `if: steps.pick.outputs.issue == ''`, which silenced every hold a working sweep skipped (issue #202) |
| `tests/test_issue_review.py` — `test_the_pick_output_the_workflow_parses_is_a_number`, `test_a_reviewer_target_refuses_a_non_numeric_issue` + `tests/test_workflows.py` — `test_issue_review_bot` (rules 6c/6d, issue #344) | the reviewer's pick value becoming an unparseable tail: `--pick`'s per-candidate diagnostics riding on the `issue=` line, so the workflow's `sed 's/^issue=//'` made `ISSUE` = `266 position=-1 window=open reason=…` (measured, run 39040689085) and both `gh issue view` and the `always()` window close (`make review-issue-finish` → argparse `unrecognized arguments`) died on it, leaving `review-in-progress` and a start marker on an issue no live run would ever close; a pick parser that does not take the first token of its key (superseded by the #547/#548 row below: the producer now refuses a non-token value, and the readers take it WHOLE); an `issue=` value that is not numeric accepted instead of refused; a `review-issue-*` target reaching argparse with diagnostics in `ISSUE=`; a failed thread step not stopping the steps that consume it (one broken value, two failures) and an `always()` window close not gated on the window this run actually opened; and the shape test that drives the REAL `--pick` stdout through the workflow's OWN shipped `run:` block, so the parser and the pick cannot drift apart again |
| `tests/test_issue_review.py` — `test_the_sweep_reads_the_producers_own_pick_line`, `test_a_value_outside_the_token_shape_is_refused_by_the_producer` (rules 6c/6d, issues #547/#548) | one producer's `key=value` contract read by two hand-rolled shell parsers: `issue-bot` re-deriving its pick from the queue row with a positional `sed` while the reviewer split each value on whitespace with `awk '{print $1}'`, so `reason=window open` was silently cut to `reason=window` and only the reviewer's reader had a test against the real output; a truncated `issue=` spending a whole implementer run on the wrong number, green; a value outside the token shape reaching `$GITHUB_OUTPUT` instead of being REFUSED by the producer, naming the key and the raw value; `--pick` printing anything but the one line a sweep reads (its reasoning must go to stderr); the sweep going back to a `sed` of the row, or the reviewer going back to an `awk` split, instead of copying the producer's value whole; a non-numeric pick accepted instead of failing loudly; and the missing `make issue-pick` target, which would leave `--pick` reachable from no workflow (rule 6d) |
| `tests/test_workflows.py` — `test_a_recipe_redirected_into_a_file_never_echoes_its_own_command` (rules 6c/6d, issue #539) | make's echoed recipe line landing in a file another step reads as CONTENT: `make issue-thread … > issue.md` wrote `python3 scripts/issue_thread.py --issue 547 …` as the first line of the implementer's specification (measured), and the same shape would put an echoed command inside `pr-body.md`, the body GitHub parses for the closing keyword (#287); a guard keyed on `*.log` captures as if they were content, a `\|` pipeline or a `->` arrow in prose read as a redirect, a guard that finds no redirect at all (vacuous), and the measured `issue-thread` case no longer covered |
| `tests/test_issue_triage.py` — `test_a_wrapped_restatement_is_posted_whole`, `test_a_truncated_restatement_is_refused` (rules 6c/6d, issue #450) | a `REFINED:` restatement published as a FRAGMENT: the single-line reader cut a wrapped sentence at its first newline and posted `… cannot be implemented as written, and the` — complete-looking, labelled `agent:refined`, and unusable by the human it was handed to; a continuation line silently dropped; a cut value accepted because the only check was "not empty"; and the opposite failure, a length gate that rejects a short but complete restatement (`scope it to the ROCm table only`) |
| `tests/test_hermes_smoke.py` + `tests/test_search_budget.py` (rules 6c/6d, issue #209) | the live pre-flight checks going green having proved nothing: `make hermes-smoke` or `make model-caps` printing a SKIP and exiting 0 when `NOUS_API_KEY` is unset (it must FAIL, naming the variable, the alias it could not prove and what stayed unverified — the pipeline's `validate`/`live-smoke` jobs gate 20-minute legs on these); the explicit opt-out `LIVE_CHECK_ALLOW_UNCONFIGURED=1` becoming the default, or reaching a workflow at all (a guard reads every `.github/workflows/*.yml` and fails if one sets it); the flag's path no longer reporting `NOT CONFIGURED` + exit 0; either check calling the model/endpoint anyway when it has no key |
| `tests/test_install_hermes_ci.py` + `make _hermes-alias-check` (rules 6c/6d/6k, issue #207) | an agent image that carries no usable agent: the Dockerfile going back to a bare `ADD <url>` (unpinnable, opaque on a moved URL); a second curl-pipe-bash installer left in `_setup` beside the seam; the seam silently continuing when no `hermes`, no `HERMES_INSTALL_URL` and no `uv` can produce one (it must fail loudly, naming all three); a failed download falling through to another installer instead of naming the URL; the install pin drifting between the Dockerfile's `ARG` defaults and the Makefile's `?=`; **an agent image building with an agent that is NOT the pinned version (pinned 0.23.1, the CLI answers 9.9.9 — the seam must exit 1 naming both, issue #218); a verified build that never bakes `/opt/hermes-version.txt`, or a REFUSED build baking a version anyway (the file states only what was verified); a `HERMES_VERSION` default drifting between the Makefile and the Dockerfile; an explicit empty pin asserting anyway (a mirror build must RECORD the version without failing);** the alias name hardcoded in `_setup` while the check reads `$(HERMES_ALIAS)` (writer and reader drifting); the build writing the alias but never checking it — a wrong model, a `provider` that is not `custom` or a `key_env` that is not `NOUS_API_KEY` must fail the BUILD, not a bot run (measured on #124: no alias → `HF_TOKEN` → `HTTP 403` inside a run); a credential VALUE baked into the Dockerfile or the seam (rule 3e); the seam or the check not wired to a make target CI runs (rule 6d) |
| `tests/test_hermes_pin_freshness.py` — `test_the_shipped_pins_and_the_recorded_payload_name_one_release` + the recorder guards (rules 6b/6c/6d/6k/6m, issues #1161/#1163) | a pin raise that lands while its recorded channel payload still quotes the older release: the `Makefile` `HERMES_VERSION ?=`, the `Dockerfile` `ARG HERMES_VERSION` and `tests/fixtures/hermes_releases_latest.json` must name ONE release, compared through the gate's OWN readers (`read_pins`, `channel_tag`, `compare` — one implementation, rule 6d). Measured cost of a pin that lags the channel: the upstream release moved to `v0.23.3` while the pins held `0.23.2`, and EVERY image build refused — qa-validate run 44651246625 (`validate` and `live-smoke`, step "Prepare runner images"): `the installed agent is NOT the pinned version: pinned 0.23.2, installed 0.23.3` / `the content-hash tag would vouch for 0.23.2; refuse to build a different agent`, which blocked `auto-merge` repo-wide until both pins moved together. The guard refuses a payload a pin raise left behind AND a payload running ahead of the pins (it is arithmetic, not a snapshot), and it is RED against the raised pins plus `master`'s `v0.23.2` payload. Issue #1163 adds the recorder the fixture never had: `make hermes-pin-channel-record` writes the payload the ONE `read_channel` seam READ (exact bytes, never authored), refuses loudly (exit 2, old fixture byte-identical) when `gh`/the network fails, and is wired into `refresh-bot.yml` beside `make engine-meta-capture` so a pin raise never hand-copies the channel payload again — the guard drives that seam with a stub `gh` and refuses a dropped CI step |
| `tests/test_lint_linefeeds.py` + `make lint` (rule 6i, issue #186) | a tracked text file that ends without a newline (git's `\ No newline at end of file`, which turns the next append into a spurious last-line change); `--fix` appending more than one newline or not being idempotent; a binary file (NUL in the first 8000) or an empty file being reported as a finding; an UNTRACKED file failing the lint (the set is `git ls-files`); the gate not wired into `qa-validate`, the fix loop's first check or `make test` (rule 6d); `.editorconfig` losing the editor half of the rule |
| `tests/test_lint_syntax.py` + `make lint` (the trailing-newline rule's sibling, issue #190) | a tracked Python module that raises a `SyntaxWarning` on compile — the measured `scripts/update_trending.py` docstring containing an invalid escape sequence (a lone backslash before a space; PEP 686's warning path ends in an error in a future Python) — or does not parse at all; the warning being hidden because the module was already imported (the warning registry is cleared per file, so the guard cannot be silenced by an earlier import); an UNTRACKED module failing the lint (the set is `git ls-files '*.py'`); the gate not wired into `make lint`, `qa-validate`, the fix loop's first check or `make test` (rule 6d) |
| `tests/test_architecture.py` — `test_a_lost_boundary_anchor_is_reported`, `test_restoring_the_anchor_turns_the_finding_green`, `test_an_anchor_with_no_section_is_reported`, `test_a_renumbered_section_still_reads_the_right_tables`, `test_the_real_documents_carry_every_anchor`, `test_the_fixture_uses_the_anchors_the_guard_reads` (rule 6h, issue #509) | a guard whose section boundary is **prose**: `scripts/architecture_check.py` read the script inventory as `## 6.` → `## 7.` and the rulebook pipeline list as `### 6b.` → `## 7.` (measured on `origin/master`: the §6 slice ended at `## 7. Regression guards` — not at the §7 the prose claims — and §7's Style text was read as part of §6). `#479` added §10 and renumbered every heading after §4, the exact edit that moves such a boundary unnoticed: the check reads a shifted or empty region and reports the wrong reason. Now every region is bounded by an HTML-comment anchor (the `arch:targets`, `arch:pipelines`, `arch:scripts`, `arch:guards`, `agents:rulebook` and `agents:style` markers), a missing anchor is a finding that NAMES the anchor, an anchor with no heading beside it is a finding, a renumber cannot repoint the guard, and the anchor spelling lives in one registry the guard, the fixture and the real documents all read |
| `tests/test_architecture.py` (rule 6h, issues #178/#506) | an `ARCHITECTURE.md` that lost a public make target, a workflow or a script; **a script NAMED in the generated §10 block but with no row in §6's table** (measured: 9 of 46 scripts, every bot written that week among them, had no role a reader could use — the old check was satisfied by the block); a description still naming a target that was removed (its §3 tables are the claim, the Makefile the truth); a phantom `.github/workflows/*.yml` or `scripts/*` reference; the check not wired into `qa-validate`, the fix loop or `make test` (rule 6d); the implementer prompt no longer requiring the update |
| `tests/test_architecture.py` — `test_the_dataflow_region_names_every_shipped_store_file`, `test_a_dropped_store_filename_is_red`, `test_the_real_document_passes_the_store_file_scan` + `scripts/architecture_check.py`'s `store_file_findings` (rules 6h/3c, issue #1395) | the architecture description drifting from the shipped #689 store: `ARCHITECTURE.md` §2 drawing one flat `data/models.json` with inline `engines[]` (measured on `d792d29f`: 120 catalog models, **0** carrying inline `engines[]`; the rows live in `data/measurements.json`, 120 models / 611 rows, with engagement published once per `source_post` in `data/posts.json`, 382 posts), so a reader cannot tell where a figure lives. The scan reads the §2 data-flow region bounded by its own anchor and proves the three shipped filenames are NAMED — `data/models.json`, `data/measurements.json`, `data/posts.json` — failing naming any that is dropped; names only, never prose, the same boundary rule 6h already draws |
| `tests/test_architecture.py` — `test_a_pipeline_missing_from_the_rulebook_is_reported`, `test_a_rulebook_line_with_no_workflow_is_reported`, `test_a_missing_agents_doc_is_a_finding_not_a_skip`, `test_the_rulebook_points_at_the_canonical_pipeline_description`, `test_rule_6h_names_the_rulebook_obligation` (rule 6h, `rulebook-names-every-pipeline`) | the rulebook's pipeline list drifting from the tree: a workflow in `.github/workflows/` that `AGENTS.md` §6b never names (measured: §6b named 6 of the **12** workflows — `bot-health`, `code-review-bot`, `pr-closure`, `pr-health`, `publish-agent-image`, `queued-alarm` were described only in `ARCHITECTURE.md` §4, so "is it in the description?" could never notice, and a reader of the rulebook saw six bots where the repo runs twelve); §6b naming a `.yml` that is not a workflow; a MISSING `AGENTS.md` read as a clean pass, so deleting the rulebook silenced its own guard; a §6b heading claiming a pipeline COUNT (`Four pipelines` under a six-bullet list — the claim was wrong twice over); a bullet that does not name the rule its pipeline enforces; §6b dropping the pointer that `ARCHITECTURE.md` §4 is canonical for a pipeline's SHAPE; and rule 6h no longer stating that a new pipeline is named in §6b in the SAME change |
| `tests/test_architecture.py` — `test_a_cron_claim_for_a_dispatch_only_pipeline_is_reported`, `test_a_weekly_word_attached_to_a_dispatch_only_pipeline_is_reported`, `test_a_cron_slot_the_pipeline_really_has_is_green`, `test_the_counted_cron_claim_is_verified_against_the_workflows`, `test_a_line_saying_the_cadence_was_removed_is_history_not_a_claim`, `test_the_rulebook_bullet_cadence_claim_is_reported_including_its_wrapped_line`, `test_a_dispatch_claim_for_a_workflow_without_a_dispatch_trigger_is_reported`, `test_the_shipped_documents_pass_the_cadence_guard` (rules 6h/6t, issue #1032) | the description promising a cadence the tree no longer has: a cron slot quoted for a pipeline that declares no `schedule:`, a "weekly"/"daily"/"cron"/"twice-an-hour" word attached to one pipeline in an `ARCHITECTURE.md` §4 heading or an `AGENTS.md` §6b bullet, a dispatch claim for a workflow with no `workflow_dispatch:`, and a counted "Eight have a cron" in a tree that schedules ONE pipeline (measured after the owner cadence directive of 2026-11-15, issue #1029: `architecture-bot` "weekly `13`", `pr-health` "weekly `53`", `bot-health` "weekly `23`", `queued-alarm` "schedule + dispatch", `issue-bot`/`issue-review-bot` "weekly sweep", `code-review-bot` "weekly (Monday `23 7`)" — seven pipelines described as cron-scheduled while they wait for an owner dispatch, so a reader waits for a run that never fires and a red alarm stays silent). Also the reverse error: the guard must stay green on a truthful claim (a slot the workflow declares), on the sentence that DOCUMENTS a removal, and on the shipped documents themselves; and a §6b bullet is ONE paragraph, so a claim continuing on the line after the pipeline's name is still read (measured: the `code-review-bot.yml` bullet hid its "weekly (Monday `23 7`)" on the following line, invisible to a line-by-line scan) |
| `tests/test_architecture.py` — `test_a_row_claiming_a_model_call_the_job_never_runs_is_reported`, `test_a_row_naming_a_model_call_the_job_really_runs_is_green`, `test_saying_a_job_runs_NO_model_call_is_history_not_a_claim`, `test_the_agent_target_list_is_one_list_not_a_second_copy`, `test_the_shipped_documents_pass_the_model_call_guard` (rules 6h/6t/6d, issue #1033) | a §4 `Job` row that promises a REAL model or agent call the job's own `run:` steps never make: `ARCHITECTURE.md` §4 and `AGENTS.md` §6b both still listed `make hermes-smoke` under `qa-validate`'s `live-smoke` job after issue #1029 removed that step, so the description told every reader that a live Hermes call sat behind the required status check literally named `live-smoke` (rule 1 names the context; only the owner may rename it) while the tree ran fetches only — and the §4 guard could not see it, because it compared job **names** and the boundary paragraph even promised such a sentence passes. `job_call_findings` now reads each row's backtick targets against `architecture_bot.job_targets` (the job's OWN steps, from the one YAML parser — never a second reader), refuses a model-call target the job does not run naming workflow+job+target, keeps the model-call set as `check_secret_output.AGENT_TARGETS_TO_SCRUB` plus `hermes-smoke`/`refresh` (rule 6d: no second copy of "what runs the agent"), and stays green on a DENIAL (the #1032 exemption: the sentence documenting the removal must not red itself) and on a job that really does call the model |
| `tests/test_architecture.py` — `test_agent_legs_run_in_the_test_image` + `tests/test_hermes_prompts.py` — `test_no_make_target_bakes_an_openai_api_key` + `tests/test_image_seams.py` — `test_agent_image_uses_our_test_image` (rules 6c/6k/6m, issue #1013) | the agent's own tools red while the product's checks pass: a `pip install` reached through `uv pip install` (the container has `uv` and no pip, and `$(DOCKER_RUN …) bash -lc '…'` starts in a login shell that re-exports `PATH=/usr/local/sbin:…:/usr/local/bin` — `/opt/hermes-venv/bin` is LAST and reappearing `PATH=$PATH` re-adds the system PATH ahead of it, so an install silently writes to the SYSTEM site-packages); a markdown-it dependency baked with `PIP_BREAK_SYSTEM_PACKAGES` in the BASE image, where the base's other consumers never use it and `make agent-image-bump-check` refuses a base bump on an unrelated host environment; a `pip install markdown-it-py` that never reaches the pinned venv — every later recipe runs `.venv/bin/python3` while the package sits in the system prefix; and a host `export OPENAI_API_KEY=…` baked into `make hermes-model`'s recipe (issue #769's rule, re-measured in the same recipe) |
| `tests/test_architecture_bot.py` + `make architecture-refresh` (rule 6h, issue #479) | the description drifting from the code in its MECHANICAL half: an `ARCHITECTURE.md` §10 block that no longer names a pipeline's cron, its jobs or a `make` target a step actually calls; a `make` that only appears in a workflow COMMENT (or names no real target) reported as a call; a script with no line in the inventory; a README section or backend table missing from the list a refresh rewrites; a FLOW step whose target, script or artifact the tree no longer has (refused at write time too, so the generator never publishes a claim it could not back); a missing marker silently skipped instead of a loud failure; `architecture-check` no longer failing on a stale block; the dispatched `architecture-bot.yml` (dispatch-only since issue #1029, rule 6t) losing its guard, its `base-check`, its "PR only when changed" gate, or opening a PR that claims to close an issue it does not implement; the guard not registered in `tests/test_workflows.py` |
| `tests/test_pr_health.py` — the rebaser tests + `make pr-health REBASE=1` (rules 6r/6c/6d/6m, issue #818) | the §6r sweep promising a repair it never performs: a behind-and-clean `ci/` bot PR branch left drifting until a human reads a comment (measured: PR #439 `CONFLICTING`, zero workflow runs, while §6r claimed "a bot PR is repaired by the sweep"). The suite drives the REAL script against a REAL local bare origin + clone (only `gh` is stubbed): a rebased branch must gain `origin/master` as an ancestor AND keep its own commit; a human-owned branch, a CONFLICTING bot branch, an already-current branch and `master` itself must stay byte-identical; the push must ride a `--force-with-lease` pinned to the fetched tip (an unleased force push could overwrite a branch someone else moved); the plan must classify drafts out of the plan entirely; and the wiring (workflow step `REBASE=1`, sweep job `contents: write`, `fetch-depth: 0`, Makefile `--rebase` forwarding) refuses a half that reports but cannot push; **and (issue #964) an attempted rebase that git refused leaving NO artifact on the PR thread**: the suite plants a behind `ci/` branch whose rebase git rejects while GitHub-side facts still say MERGEABLE/CLEAN — the round must post EXACTLY ONE comment on that PR's own thread carrying the registered `pr-health-rebase-failed` marker stamped with the failed (branch, head) pair and naming `make worktree-resume` / `make base-rebase` as the remedy, must NOT post again for the same failed round it can read back on the thread (shared `bot_markers` parser), must post NOTHING for a rebase that landed, and the failed branch stays byte-identical |
| `tests/test_auto_merge_rebase.py` + qa-validate's `Rebase a behind-and-clean bot branch` step + `make auto-merge-rebase` (rules 6e/6s/6c/6d/6m, issue #1049) | the merge gate squashing a BEHIND branch with a stale `OPENSPEC.md`, or merging a head CI never validated (measured on PR #1071: qa-validate squashed a 3-commits-behind head whose stale index red-ed the push-to-master `openspec-index-check`, while the next PR red-d the pre-merge gate): the suite (PATH stub for `make openspec-index`, rule 6m) proves `rebase_and_regenerate` runs the index target ON the rebased tree before the leased push and the rebased branch carries its own commit with `origin/master` as ancestor; **auto-merge refuses the squash when `rebased=true` or when the branch head changed since the validated green head** (the merge lands only at the head CI validated), refuses a squash while the branch is behind, a conflict aborts the rebase keeping every commit (exit 3, no push), and only bot-owned branches are pushed — a human-owned branch stays byte-identical; the wiring refuses a qa-validate `auto-merge` without the gate step BEFORE `Merge the green PR` (rule 6m); **(issue #1115) the push-identity and ghost pins:** the fixture clone's CONFIGURED `remote.origin.url` is the GitHub URL with a `url.<base>.insteadOf` transport alias to a local bare remote (the CI shape, and the reason the seam must read `config --get remote.origin.url`, not the insteadOf-rewritten `remote get-url`); the seam with `GIT_PUSH_PAT` exits `rebased=true` naming `push identity: owner-pat` AND lands the commit on the origin branch; without the PAT it names `checkout-credential` and pushes via `origin`; the ghost alarm (stub-`gh`, rule 6m) exits 1 on `action_required`-with-0-jobs and on `success`-with-0-jobs, does NOT flag a run with real jobs, a `[skip]`-concurrency run, or a ghost outside the window, exits 2 on an unreadable read, and `ghost_verdict` is pure; the wiring refuses a qa-validate `auto-merge-rebase` or `pr-health` rebase step without `GIT_PUSH_PAT` (reads keep `github.token`), a `queued-alarm.yml` ghost step that reaches the script past the Makefile or carries an owner PAT (it is read-only), and a missing `make ghost-run-alarm` target; **(issue #1616) the push-proves-CI pin:** the shared rebaser reads the PUSHED sha's OWN `qa-validate.yml` run back through the ONE gh field contract, so `rebased=true` (and the sweep's bare `REBASED:`) is reported only when that exact run carries >0 jobs — the suite drives the REAL seam against a stub remote plus a planted run list and FAILS on a zero-jobs rebased head (exit 1, `verdict=ci-unverified`, `rebased=false`), proves the healthy direction (`rebased=true` with the job count named), proves a wrong-shaped jobs answer is UNPROVEN rather than proof, and proves the `pr-health REBASE=1` path reports `REBASED but CI UNVERIFIED:`; **(issue #1645) a CURRENT bot head whose committed generated pair differs by a BYTE from its tree's own `--write` output is regenerated in place through the ONE `pr_health.sync_branch(cwd, head, rebase=False)` core, lease-pushed, and reported `verdict=regenerated` + `rebased=true` (never keyed on `MAX_OPENSPEC_INDEX_DRIFT` or `--drift`, which are deliberate gate slack, #1415); a current head whose pair is already current pushes NOTHING, a current head stale in BOTH generated files refreshes both (#1601), and a HUMAN-owned stale head stays byte-identical (`verdict=human-owned`, §6s/#1089 — narrowing that refusal is an owner ruling, Option B); **(issue #1667) the failure-output and proven-identity pins:** the failing rebase seam shows its OWN output in the job log, the push-identity label is selected from the RECORDED actor, the identity read uses GitHub's own record and never guesses, and the seam proves the PUSHED identity from GitHub's own run (`push_identity_proved=`) — `test_a_failing_rebase_seam_shows_its_own_output_in_the_job_log`, `test_the_recorded_actor_selects_the_push_identity_label`, `test_the_identity_read_uses_githubs_own_record_and_never_guesses`, `test_the_seam_proves_the_pushed_identity_from_githubs_own_run` |
| `tests/test_verify_closure.py` (rules 6e/3d, issues #1687/#1701) | a merged-PR closure proof that could not name its credential or its scope: the suite proves the merge job's closure verification with a credential that can READ issues — the proof under `github.token` with `issues`/`pull-requests` READ scopes, the squash staying byte-identical under the owner PAT, both halves the guard refuses (`test_the_merge_job_proves_closure_with_a_credential_that_can_read_issues`) — and a failing `gh` names the credential VARIABLE in use (`GH_TOKEN`, else `GITHUB_TOKEN`) and never its value (rule 3d, `test_a_gh_failure_names_the_credential_variable_in_use`), so a bare `HTTP 401` is diagnosable from the log instead of costing a two-run env diff |
| `tests/test_pr_health.py` — the approval-hold tests + `make pr-health` (rules 6s/6t/6c/6d, issue #1123) | the silent-PR sweep reading a run **count** where a run **conclusion** decides: a head commit whose EVERY run concluded `action_required` (GitHub holding a workflow-editing branch's own workflows for a collaborator's approval — zero jobs executed, `gh pr checks` empty, `mergeStateStatus` UNSTABLE forever) was called healthy because two runs existed (measured: PR #1116 head `b10716488d`, runs 44037397846 + 44037398070 `action_required` with 0 jobs, while the sweep ran green over it). The suite drives the real script against the stub `gh` answering conclusions: a fully-held PR exits 1 with a reason that names the APPROVAL HOLD and is NOT "no check runs" and NOT a conflict; a held PR and a PR whose runs executed are separated (and the pure `findings(holds_for=…)` agrees with the sweep); the `--comment` note for a held PR carries the registered `pr-health-alarm` marker, the approve-the-pending-runs remedy, the rule-6t line that approving is a human collaborator's act, and NO rebase hint (a hold is not a stale base); a second sweep posts nothing beside the marker it can read back |
| `tests/test_pr_health.py` + `make pr-health` (rules 3d/6c, issue #487) | the alarm for a silent PR being silently refused by its own configuration: an EMPTY `MAX_FIXBOT_COMMITS` (the public target forwarded `"$(MAX_FIXBOT_COMMITS)"` unconditionally, so `COMMENT=1` exported a zero-length value) crashing `int("")` before any PR was read — measured on run 39530945300, `sweep: failure` on every schedule since #475; the same `int(os.environ…)` shape in five other scripts; a wrapper that manufactures an empty value again; a helper that silently reads a typo as the default (a non-numeric value must fail naming the variable); the guard, the executed `make pr-health … COMMENT=1` path with a stub `gh`, or the Makefile assertion going missing |
| `tests/test_check_openspec_tasks.py` (rule 6f, issue #172) | an ACTIVE change left with an unticked `- [ ]` box passing CI (`openspec validate` checks structure only) — the completion half of the gate; an archived change's boxes being checked; a literal `- [ ]` inside a fenced code block counted as a task; a `- [~]` box blocked WITH a reason (`— blocked: <who/why>`) failing the gate or NOT being reported as review-required (issue #409: blocked-with-reason passes and is reported); a `- [~]` box blocked WITHOUT a reason passing (it must fail — the annotation rule); the gate not reachable from a make target CI runs (rule 6d) |
| `tests/test_openspec_index.py` (rule 6f, issue #172) | a change directory with NO row in the root `OPENSPEC.md`, a stale row (issue/PR/spec/tasks drift), a hand-written index that disagrees with the generator, an archived change mislabelled active; `make openspec-index`/`-index-check` not wired or `openspec-check` not running the check; **a stale index whose cause is misnamed** — the `Active changes: **N**` line drifting while every row is present and identical, which used to be reported as `rows exist but their data changed (issue/PR/specs/tasks)` (measured on `master` `9b3e34c`, run 38865506979: the file said 30, the tree held 31, and `validate` was red on `master` and on every open PR while their own branches were green) |
| `tests/test_openspec_index_drift.py` (rules 6f/6q/6c/6d, issue #1634) | a drifted-but-green master index that never wakes its repairer: `make openspec-index-check` only WARNs inside `MAX_OPENSPEC_INDEX_DRIFT` and exits 0, so qa-validate's event-driven `index-repair` keeper — `if: failure() && push to master` — stayed asleep and the drift compounded merge over merge (measured on master `cb139e7c`: `archived: **520**` vs 522 dirs, rc 0; the #1625 regeneration superseded within an hour). The suite drives the REAL CLI (a byte-identical copy of `scripts/openspec_index.py` inside a tempdir fixture shaped like `cb139e7c`) for `--drift`'s one-line `drift=<n>` report, its exit-2-on-missing contract and `--check`'s unchanged WARN/exit codes, then pins the workflow `if:` clause, the allowlisted `validate` output key, the Makefile target + `.PHONY` entry and the additive `master_alarm.GATES` alarm row; RED on pristine `origin/master` (`PASSED 10 | FAILED 14`, argparse rejects `--drift`) |
| `tests/test_openspec_record_pr.py` (rule 6f, issues #518/#754) | the completing PR's number left unrecorded on the change it completes (so the guard's "none names a PR" is vacuous), the workflow step that records it after `gh pr create`, the make target wired to the script (rule 6d), the real recording against a fixture tree writing `PR: #<n>`, archiving the change and regenerating the index — and its idempotency: a second `make openspec-record-pr` for the SAME issue/PR after the change was archived exits 0 and edits nothing (a benign re-run, never a red re-run), while a genuinely unmatched issue still refuses with exit 2 |
| `tests/test_openspec_archive_check.py` — the closing-PR prong (rules 6f/#779, #866) | a PR merging while an ACTIVE change's `Issue:` is one of the PR's closing issues — the guard reads the PR's title+body through `scripts/pr_closure.py`'s own closing parser (one implementation, rule 6d) and refuses the merge BEFORE the fact (measured: #777 left `master-alarm-push-signal` and #781 left `ban-pytest-imports-in-tests` active, each reding the master push and blocking every open PR's `validate` behind an unrelated archive PR); and (issue #866) an ACTIVE change that ALREADY names the validating PR passing green — the `PR:`-line exemption is gone (measured: #851/#862/#889/#891 all merged recorded-but-unarchived, keepers #871/#892/#893 repaired master), so the suite requires exit 1 on a recorded-but-unarchived closing change and exit 0 only when the change is ARCHIVED on the closing head; a `Refs`-style mention never treated as closing; a PR whose state cannot be read exiting 2 instead of reporting a clean scan; qa-validate forwarding the event's PR number and the Makefile forwarding `PR=` as `--pr`; **and (issue #895) `test_a_missing_gh_is_loud` runs through `_run`'s `bare_path` shape — PATH REPLACED by the empty fixture directory — so the exit-2 contract is exercised on a host that HAS `gh` installed (the old prepend resolved `/opt/homebrew/bin/gh`, red 2 host-only FAILs and left the missing-tool contract untested where most edits happen); stub-resolution tests keep the prepend default, none weakened** |
| `tests/test_openspec_archive_check.py` — the change-required prong (rules 6f/#1109) | a closing PR with NO bounded OpenSpec change: an issue the validated PR CLOSES that is named by no ACTIVE and no ARCHIVED change's `Issue:` line fails `make openspec-archive-check PR=<n>` exit 1 naming the orphaned close and the `make openspec-new` remedy (measured 2026-11-17: every earlier openspec gate asks only the REVERSE question — is an active change stranded, is an active change bound — and NONE reads the PR's closes; the re-measurement corrected the issue's first evidence, since every close in recent history IS tracked (PRs #1100/#1104/#1105 carry archived changes naming #1095/#934/#935 — the original grep missed the `**Issue:** [#N]` spelling and read master, not the PR heads), so the prong is PREVENTIVE: red on an unbound close, green on every tracked close); the mirror prong reads the closed issue from the PR through `pr_closure.py`'s own closing parser and matches it through `openspec_index._refs` (one parser each, rule 6d), accepts an ARCHIVED change as the green shape (the prong asks only that a change EXISTS, whoever authored the archive), treats a `Refs` mention as non-closing, and exempts the head branch shapes that implement no issue by rule 6e (`ci/keeper-*`, `ci/trending-refresh-*`, read through `gh api … --jq .head.ref` — the same discrimination `make pr-closure` applies), so a keeper or refresh PR is never refused for owing no change |
| `tests/test_file_findings.py` (rule 6g, issue #172) | an implementation run that wrote no `findings.md` passing silently; a vague finding (no Evidence/Why/Done-when) accepted; `- none` treated as an error instead of a valid "found nothing"; a finding filed twice (the signature dedup); a filing that loses its `tech-debt` label or its origin link; the `gh` create writing an EMPTY body (`--body-file -` needs stdin); `file-findings`/`findings-check` unwired, or the loop/bot not demanding the analysis; a host push of an implementation PR whose per-issue analysis is missing passing silently before it — the fast offline pre-push guard on `findings-check-for-pr PREPUSH=1 ISSUE=<n>` refuses a missing analysis (names `findings/<issue>.md`, never a shape SKIP), accepts `- none` and exactly one sibling slice but refuses two ambiguous slices, and is reachable only through the host target + implementer skill before push (`test_prepush_guard_refuses_a_missing_analysis`, `test_prepush_guard_accepts_none_and_one_slice`, `test_prepush_guard_is_wired_to_the_lane_and_the_make_target`); a sibling-lane slice file for a shared issue (issue #1778): the ONE resolution rule — canonical wins, one slice stands in, ambiguity is loud (never a guess; set `--path` to the slice this PR owns) — locked by `test_slice_resolution_covers_the_three_measured_shapes` and `test_the_shape_gate_accepts_a_slice_file_end_to_end`; the mixed-shape refusal `test_a_mixed_finding_and_none_file_is_refused` (issue #1666): a findings file carrying BOTH a finding section and a `- none` line is refused by `parse()`, never silently read as EMPTY (the silent analysis drop) |
| `tests/test_workflows.py` — `test_qa_validate_runs_the_openspec_gate`, `test_implement_prompt_requires_openspec_and_findings`, `test_issue_bot_files_findings_only_when_green` (rules 6f/6g, issue #172) | a PR pipeline that stopped running `make openspec-check`; an implementer prompt that dropped the OpenSpec-first/tasks/index/findings requirements (or broke the single `-z` command + `-m nous-deepseek` line); a bot that files findings on a RED loop, without the issue/PR context, with the wrong token, or that hides a filing failure (`continue-on-error` / `|| true`); a run that does not demand the analysis (`REQUIRE_FINDINGS`); the OpenSpec image not published on the same hash-tag rule as the base/test images |
| `tests/test_workflows.py` — `test_owner_guards`, `test_guard_behaviour`, `test_every_bot_guard_with_a_cron_has_the_schedule_bypass` | a refresh-bot job not gated by `guard`; `aggregate` able to run on a refused guard; a guard that ignores `triggering_actor` or inlines `${{ }}`; no refresh `concurrency`; a pipeline missing from `BOT_GUARDS` (a guard nothing proves — a new workflow can ship unguarded); the real guard scripts allowing a read/triage collaborator, a non-collaborator or a stranger's re-run, or refusing the owner, a write+ collaborator or the schedule; `qa-validate`'s guard refusing a `pull_request`/`push` run, so an outside PR could never be validated, or ceasing to refuse a stranger's dispatch |
| `tests/test_workflows.py` — trigger guards (cont.) | a guard step named so `_guard_step` cannot find it; a `needs: guard` missing from a job that reads a secret |
| `tests/test_bot_markers.py` (rule 6j, issue #197) | the bot marker registry rotting: a marker a reader parses no longer round-tripping writer → parser; `issue-review` and `issue-review: window` confused for each other (the old reader matched `<!-- issue-review:` as a SUBSTRING, which is a PREFIX of the window marker, so "any reviewer activity" worked only by accident); a marker whose stamp is a placeholder (`x`) accepted as real — a reader then finds a "timestamp" that is not a time; a marker registered as written that NO file in the tree writes (a promise with no producer); AGENTS.md rule 6j's table and `scripts/bot_markers.py` drifting apart (the human table and the machine registry must name the same markers); the registry or its test unwired (rule 6d) |
| `tests/test_makefile_only.py` (rule 6m, issue #262) | a test that replaces the system under test: a `patch`/`setattr` targeting a `scripts.<module>.<symbol>` path, or a product symbol rebound to a `MagicMock`/`Mock` — it passes because the stand-in returned the wanted answer and the real function could be deleted with the suite still green; a workflow `run:` that reaches into `scripts/`/`tests/` or calls a bare `pytest` instead of a `make` target (CI then executes a command you cannot reproduce locally, bypassing the target that owns the repo's decisions); a `make <target>` a workflow calls that the Makefile does not define (a rename lands red only when that job happens to run); a CI gate target (`test`, `validate`, `lint`, `openspec-check`, `architecture-check`) that NO workflow calls — a target green by never executing; the guard or its `main()` runner unwired (rule 6d) |
| `tests/test_firecrawl_fetch.py` — a fetch outcome is CLASSIFIED, and loud | a Firecrawl REFUSAL (`HTTP 200` + `{"success": false, "error": …}`: no credits, a bad key, a banned target) returned as if it were a page — every query then "succeeded" with zero known models, `gather_x` printed NO `[warn]`, and `live-smoke` reported `0 model hits`, a quiet-search diagnosis for a refused fetch (measured 2026-10-16, runs 38843768204 / 38854399980: the whole live check finished in 6 s with no warning line); **an UPSTREAM OUTAGE folded into the same silence** — Firecrawl answers `success: true` and hands back the MIRROR's own Cloudflare `Error code 502` page (`metadata.statusCode: 502`), so a 502 lightbrd looked like a scrape that ran and found nothing, the four reachability checks printed "all backends returned HTTP 200", and `live-smoke` red every open PR for hours while blaming the query set (issue #291); an outage **blocking** an `auto-merge` (it must be loud and exit 0, and `--require-hits` must still exit non-zero on a refusal and on a QUIET SEARCH with a reachable mirror); a PARTIAL outage excused as infrastructure instead of staying red; a 403 bot wall excused as an outage; a real page read as an outage; `gather_x` not counting queries/with-hits/outage/refused/failed (issue #293); a PROVEN outage (23 of 24 queries answering the target's `502`) flipped back to `quiet` — blaming the query set and re-blocking every open PR — by ONE unclassifiable transport failure in the same run (issue #296), which must be reported yet never disqualify the outage, while a mirror that ANSWERED real pages, and any `refused`, still block; a `200` carrying neither markdown nor html accepted as a page; a non-JSON body accepted; the scrape request losing its `Authorization: Bearer header, its `formats: [markdown]` or the lightbrd URL it was given; the offline endpoint seam defaulting anywhere but Firecrawl's real v1 scrape |
| `tests/test_rule_numbers.py` (issue #270) | the hand-maintained rulebook numbering colliding unnoticed: two hard rules in §2 sharing an id (master carried TWO `6m.` rules — `#262` renumbered `6l`→`6m` because `6l` was taken, then `#265` picked `6m` for a different rule, and two tests cited "rule 6m" meaning different rules); a `rule <id>` citation anywhere in the tree that names an id §2 does not declare (a reader sent to a rule that is not there); the guard going vacuous (no rules parsed, or no citation found). It deliberately does NOT assert contiguity or order: the file is ordered by topic, not by number |
| `tests/test_measurement_footprint.py::test_the_rulebook_names_every_measurement_dimension` (rules 3b/6c/6d, issues #337/#371/#375) | the rulebook describing a footprint narrower than the store can hold: §4's `data/models.json` bullet named four optional per-measurement dimensions (`weight_gb`, `context_tokens`, `system_ram_min`, `storage_offload`) while both contracts declare five — `engine_min_version` was added at measurement level by #371 and the sentence never followed, so an agent reading §4 had no reason to capture the minimum engine build and the gap chain's ranked dimension stayed closable only by accident; the pin DERIVES the set from `data_gap_analysis.DIMENSIONS` and the contracts' measurement items (never a hand-kept list, rule 6d), refuses a name §4 lists that no contract declares, and fails when a tracked dimension has no measurement key in either contract |
| `tests/test_smoke_search.py` | smoke query lists drifting from the Makefile search prompts; an upstream error page counted as a healthy `HTTP 200` (a 502 mirror printing "all backends returned HTTP 200" while it is down — it must be its own `OUTAGE` label, never retried, loud, and not a smoke failure, issue #291); a 403 bot wall excused as an outage |
| `tests/test_cpu_query_vocabulary.py` + the `make search-smoke` yield gate (rule 6o, issue #858) | the starved-CPU-query class: a leg whose queries ANSWER (HTTP 200, posts returned) and still capture nothing (measured 2026-11-11: 7 empty `cpu-*.json` snapshots while nvidia/metal/amd captured 9/5/2 on the same runs). The guard drives the REAL `main()` through its `probe_fn` seam and refuses (a) a CPU leg whose answered queries yield no candidate → exit 2 naming the vocabulary, (b) a query list that drifted from the single home `scripts/query_vocab.py` (the Makefile's `$(CPU_KEYWORDS)` indirection is RESOLVED to its literal value and compared), (c) a vocabulary that lost the probe-verified queries or cannot yield the posts captured verbatim from the live mirror — while a vocabulary change alone goes green. |
| `tests/test_validate_readme.py` — `test_readme_generated_*` + `test_readme_generated_tests_are_clock_independent` (issue #88) | a hand-edited / stale README passing `check_readme_generated`; a test rendering the expected README from the wall clock instead of the store's `generated_utc` (the fixture aged out of the 7-day band on 2026-10-05 and master went red, run 37247105182); the AST guard rejects any `render_readme(..., now()/utcnow()/today())` under `tests/` |
| `tests/test_readme_render.py` | engagement rank inert or post-count-only; placeholder URLs collapsing posts; legacy rows never scoring; range parsed by its first number; CPU figures under CUDA; most-loved not showing the true best per backend; engine matrix listing unmeasured engines; backend tables without hardware/quant or unsorted; escaped pipes breaking the table check; README re-render drifting with the wall clock |
| `tests/test_post_signal.py` | a registry-only engine (e.g. Mac-only) with blank hardware landing in the CUDA table; renderer and validator classifying differently; search prompts not asking for the `…/status/<id>` URL + per-post counts; the coverage report failing CI |
| `tests/test_trend_score.py` | one lightly-engaged post outranking many posts (real refresh-#58 fixture: Qwen3.8 1 post vs Bonsai); a viral post no longer able to lead; speed ignored or earned by datacenter / > 48 GB parts; VRAM parsing; duplicate placeholder posts after a `tps` rewrite; real posts lost; README Trend cell; validator not catching a reordered table or a wrong score |
| `tests/test_engine_aliases.py` | a model that needs a fork (Bonsai 2 → PrismML llama.cpp) linked to the stock engine; aliases not applied on sort or ingest; stored + raw rows duplicating when only one side is aliased; aliases leaking to other models; search prompts not mentioning forks |
| `tests/test_amd_backend.py` (issue #76) | AMD hardware falling to the CUDA default or CPU (`Ryzen 5 7600 + RX 7800 XT`, Strata/vLLM on a Radeon); bare `amd` / `hip` / `vulkan` read as AMD; `RX 7900 XTX 24GB` read as 189,600 GB (`xtx` as a multiplier); a host CPU read as an RX card; Instinct earning speed / Strix Halo not; a Radeon row merged with a Ryzen CPU row; ROCm table / most-loved column / matrix cell missing; validator skipping an unsorted, missing or misplaced ROCm table; an existing model gaining an AMD figure without `ROCm` in `backends`; an AMD-only engine registered as CUDA; contract enums drifting from `BACKENDS` / `join_backends`; the amd leg missing from the Makefile, either workflow, the smoke, the contract or self-correct (one list: `SEARCH_LEGS`) |
| `check_backends_cover_measurements` (validate, data stage) | a model whose measurements render in a backend table its `backends` does not list (ingest + `normalize_model` now sync it via `sync_backends`) |
| `check_engine_aliases` (validate, data stage) | a measurement still on the aliased-away engine name; an alias target missing from the registry or with the wrong repo URL |
| `tests/test_ingest_hf_verify.py` — the `--write-raw` half (issue #417) | a search leg writing a Hugging Face id nobody looked up, so the refresh PR reds on `raw-hf` two pipelines later and fix-bot SILENTLY rewrites the guess (measured on refresh PR #416: `Qwen/Qwopus3.6-35B-A3B-Coder-MTP`, `Qwen/Qwen3-Next-80B-A3B`, `Qwen/Qwen3.8-35B-A3B` were all 404, and every repair was a different owner's repo): `write_raw_snapshot(..., verify_hf=True)` — what the `--write-raw` CLI passes — refuses a DEFINITIVELY dead id (401/404) before the snapshot lands, dropping the model row (or only the bad `formats[]` entry) with ONE loud `[write-raw] WARN:` naming the backend, the model and the refused id, while an indeterminate answer (429/5xx/transport) keeps the value so a rate-limited API never looks like a fabricated id; the default stays `verify_hf=False`, so a direct caller makes no request; `normalize_hf_ref` reduces an `hf.co` / `www.` / query-string / trailing-slash link to `owner/repo` through `scripts/hf_id.py` (one HF-id definition, rule 6d); and the `data-search` skill carries the lookup rule the four legs preload (rule 6p), so the correction reaches the leg rather than only the gate |
| `tests/test_ingest_hf_verify.py` — the caller-payload half (issue #646) | a writer eating its caller's data: `write_raw_snapshot` copied only the top level, then rewrote `_m["id"]`, `_m["hf"]`, `_m["formats"]` in place on the CALLER's nested dicts — a retry or batch write would submit ids it never composed and rows it never agreed to lose; the writer is now copy-on-write (`_m = dict(_m0)`, `_f = dict(_f0)` before any rewrite), and the new test deep-compares the caller's payload before/after a write that normalises an id, collapses two HF URL forms and drops a 404 model, asserting the payload is byte-for-byte unchanged while the snapshot still carries every correction; RED on the pre-change writer (measured: the old code left `qwen3.8-27b-mlx-srv` inside the caller's dict) |
| `tests/test_write_raw_link_verify.py` (rules 2/3, issue #644) | the write-time check stopping at `hf` while the SAME payload carries `source_post` and `engine_repo` whose dead values are first seen by `check_links_resolve` on the open refresh PR — two pipelines later, where fix-bot rewrites them silently and the prompt never learns (the #417 shape, unremoved for the other two links; measured: `update_trending.py` verified only `_m["hf"]`/`_f["hf"]`): with `verify_hf=True` a DEFINITIVELY dead `source_post` (404/410) refuses the whole engine measurement — a figure must trace to a real post (rule 2) — and a dead `engine_repo` is stripped while the t/s figure and its live post survive (the engine stays unregistered for `make engine-check` to report to a human); each refusal prints ONE loud `[write-raw] WARN:` naming the backend, model, field and refused value, an indeterminate answer (403/429/5xx/transport) keeps every value, `verify_hf=False` makes NO request, and one URL costs one HEAD per write (`url_resolves`' cache) — the suite drives the real writer against a real local HTTP server (rule 6m) and is RED against the pre-#644 writer |
| `tests/test_ingest_hf_verify.py` — `test_write_raw_warns_on_engine_name_case_slip` (rules 5/6c/6d, issue #645) | the engines registry matching a name EXACTLY so a case-only slip (`EXLlamaV3` beside the registered `ExLlamaV3`, refresh PR #416) reds the open refresh PR hours later instead of being named in the leg's own log: `write_raw_snapshot` prints ONE loud `[write-raw] WARN:` per measurement whose engine name misses a registered name by case alone — naming backend, model id, written spelling and registered spelling — and NEVER renames or refuses it (a genuinely new engine stays unregistered and reds validation for a human, rule 6); an exact registered name and a genuinely new name print nothing; the check is local (no request) and runs regardless of `verify_hf`, and the store read is guarded so an unreadable store never crashes a search write; the suite drives the real writer against the real registry and is RED against the pre-#645 writer |
| `check_no_value_loss` (validate, `removal` stage) + `tests/test_validate.py::test_no_value_loss` | a key, a measurement group, a t/s or an engagement counter that was in the previous snapshot disappearing from the store. `check_no_removal` only compares model IDS and the contract only sees a missing REQUIRED key, so `engagement.seen_posts`, the computed trend fields, a measurement's `hardware`/`quant`/counters — and 12 of bonsai-2-27b's 13 measurements — could be deleted with `make validate` green (both measured on master before this guard). Additive changes (new key, new measurement, extra backend, raised t/s or counter) must never fire it |
| `tests/test_measurement_attribution.py` — `test_a_joint_comparison_figure_is_refused` + `test_one_figure_per_model_is_kept` (rules 3b/6d, issue #651) | a comparison sentence silently carrying the OTHER model's number: a text like "Qwen 3.6 27B vs Qwen 3.5 35B: 140 t/s" names a same-family, different-params model with EXACTLY ONE t/s figure, so the figure is joint and the measurement is refused at ingest (a range figure like `60-91 t/s` counts as one); a bake-off with a figure per model (two or more) and a cue with no figure keep their existing behaviour, and the store-side scan stays report-only so history is never rewritten |
| `tests/test_measurement_attribution.py` — `test_attribution_exceptions_live_in_data_not_code` + `check_measurement_alias_map` (validate, mapping stage) + `tests/test_validate.py::test_measurement_alias_map_gate_accepts_resolvable_aliases` + `::test_measurement_alias_map_gate_refuses_a_dangling_alias` (rules 3b/6d/6b, issue #652) | the attribution exception hiding in CODE again: `MEASUREMENT_MODEL_ALIASES` was a code dict a reviewer could not see in a data diff and the contract could not validate, while the refusal text told humans to "record an exception" there. The mapping is now the optional model-row key `measurement_model_aliases` (contract-declared, never required); the test refuses the literal returning to `scripts/`, and the gate refuses a counterpart id that is not a model id in the store — a dangling exception is a silent no-op at ingest, exactly the class rule 3b exists to prevent |
| `tests/test_measurement_attribution.py` — `test_a_bare_parameter_size_figure_is_refused` + `test_the_shipped_capture_that_defines_issue_1018_is_refused` + `test_a_size_inside_a_model_token_is_not_a_bare_size` (rules 3b/6d/6c, issue #1018) | a throughput figure whose model is named ONLY as a bare parameter size: `misattributed_measurement_reason` (issue #468) proves a mix-up from a family+version+size mention, so `"Q4_K_M (16.8GB weights) …; 30 tok/s at 70B Q4"` on the `qwen3.6-27b` row named NO model and merged clean (measured in `data/raw/metal-20261014-210435.json`: 5 raw captures refused before, 7 after the second proof — the 2 new ones are exactly those sentences). `bare_param_size_figure_reason` now refuses a standalone `<n>B` sitting in a quant/throughput phrase that is not the row's own size, with the SAME rescues (joint single figure, per-model bake-off, own-model-named post, own size, `measurement_model_aliases`); the lookbehind refuses the `B` of `A2B`/`LFM2.5-24B-A2B` and a `256GB`/`1.58TB/s`/`16.8GB` hardware figure is never a model size. No stored value is removed — the owner ruling on the shipped 70B sentence stays a human act (rule 3b) |
| `tests/test_raw_quarantine.py` + `tests/test_hf_id.py` / `tests/test_mapping.py` (issue #381) | one model row discarding a whole refresh: `scripts/self_correct_raw.py` (`make correct-raw`, the aggregate's normalisation step) returned 1 for every snapshot carrying an `hf` it could not derive, so the aggregate died at `CANNOT_DERIVE` and four green search legs were thrown away with no PR (measured: run 39159853260); a row whose `hf` cannot be derived is now QUARANTINED — one loud `QUARANTINED:` line naming the model, the reason and its source posts, the row excluded, the rest of the snapshot still merging — while a row that resolves to a STORED model is repaired from that model's own `hf` (data already held, never invented), a measurement with no `source_post` is dropped loudly and quarantines its model only when none survives, and exit 1 is reserved for a capture where NO snapshot could be read; `ingest_raw_snapshots` REFUSES a new model whose `hf` normalises to empty (loud `[ingest] REFUSED`, the rest merging) instead of storing `formats[0].hf: ""` that reds `check_links_present`, while an existing model still merges with its stored `hf`; a null `hf` key no longer aborting the ingest (see `ingest-names-a-dead-hf-link`); and a `QUARANTINED:` line for an un-derivable `hf` carrying no DIAGNOSIS, so "the post states no repo" (leave the gap) and "the agent had a repo id and never copied it" (strengthen the prompt) — the two causes whose fixes are opposite — can only be told apart by fetching the post by hand (issue #382): the line now reports, bounded and never invented, whether the row itself carried an HF-shaped token (and in which field), a malformed `hf` value, a `formats[i].hf`, a token on a sibling row of the same snapshot, or none anywhere, so the occurrence stays diagnosable after the run's log survives but its raw text does not |
| `tests/test_refresh_run_block.py` (issue #199) | an in-flight refresh that is invisible from the artifact a human opens: a PR body with no run window (so "which run wrote this, and when did each leg start?" is answerable only from the Actions API, which a reviewer reading the PR page cannot see); a window composed from a wall clock at PR-open time instead of the run's REAL job timestamps (a recorded capture of a real run must render exactly the expected block); a leg matched by POSITION or a hardcoded order instead of by the job NAME the API returns (`search (nvidia)`), so a new backend or a reordered matrix would silently mislabel; a missing leg invented instead of reading `unknown`; a marker line the shared parser (#197) cannot read; a `gh` read that fails printing an empty/clean window instead of raising loudly; a rebuild-only run with NO new data stamping a block for a PR it never opened; and the gap issue not carrying the SAME block from the SAME composer |
| `tests/test_data_gap_analysis.py` (issue #115) | the analysis not running from `make data-gaps` / `make data-gap-issue` / `make data-gap-baseline` or the `aggregate` job (rule 6d — a script no target calls); the filer's repair half unreachable (`--write-baseline` with no make target, so the "re-record the baseline without filing" path is dead code, issue #174); the written baseline not equal to `analyse(store)`'s signature (the contract `changed()` reads), or `--write-baseline` filing when it must file nothing; a dimension the contract cannot hold not reported as a contract gap; free text (`quant: "1432 MB peak RAM"`, on the model OR a measurement) counted as stored data instead of unstructured; a second issue filed for an unchanged gap set; a volatile item (an `(est)` figure, a SINGLE empty raw leg) changing the issue-triggering signature — and its opposite, a whole STARVED leg (every snapshot of a backend's newest run empty, issue #856) NOT changing it; the report failing a data PR |
| `tests/test_validate.py::test_every_check_is_wired_to_a_stage_and_a_makefile_target` (rule 6d) | a `check_*` in `scripts/validate.py` that no stage in `main()` registers, a stage that no Makefile `--only` list selects, and the `--only removal` call path itself — i.e. a validator function that exists but the CI pipeline never executes (a dead function, or a check wired into no make target) |
| `tests/test_data_gap_analysis.py` — `test_engine_min_version_detector_sees_the_build_phrases_posts_use` (rules 6c/6g, issue #214) | the acquisition/ingest split blind to the build phrasings posts use: `engine_min_version`'s `text` matched only `flag`/`n-gpu-layers`/`--x`, so `BigMoeOnEdge on stock llama.cpp (untouched upstream, submodule)`, `MLX 4-bit Swift 1.5 adapter` and `Q4_0 KV cache, native MTP draft` (measured in the cpu/metal raw snapshots #214 names) read as "no captured post states it", the report filed `unstructured:engine_min_version` EMPTY, and #163's headline ingest gap looked unactionable; the suite goes RED on the old regex and requires all three wordings to classify as `unstructured` while a quant name beside a capacity or speed (`Q4_K_M (~14.6GB) … 150 tok/s`) stays `not_captured` — #213's precision class |
| `tests/test_data_gap_analysis.py` — `test_a_benchmark_sweep_states_no_context_window` + the exact real-store `unstructured:context_tokens` assertion (rules 6c/6g/6d, issue #1017) | the gap scan claiming ingest work from a sentence that states no window: `context_tokens_claim` is the ONE claim reader for the dimension, and a `_CTX_TEXT` match that is one of the throughput-qualified context points of a MULTI-POINT sweep segment (`0K context (21.11 t/s at 32K, 21.58 at 8K)` — the measured dflash2 row; `61 TPS at 100K context, 50 TPS at 200K` — the MTPLX captures) is refused, so the model lands in `missing` where a footprint query can re-ask it instead of `unstructured` where an ingest job hunts a figure no post states; a figure that is itself a throughput reading never counts as a sweep size, a `.` ends a segment only when whitespace follows (a decimal like `21.11` must not fragment the sweep undetected), a stated window beside a sweep still claims, and a LONE benchmark point stays claimable |
| `tests/test_engine_min_version_ingest.py` + `tests/test_data_gap_analysis.py` — `test_bits_per_weight_is_not_a_build`, `test_a_model_version_collision_never_fills`, `test_a_model_version_is_not_an_engine_build_claim`, `test_the_build_detector_has_one_implementation`, `test_a_layer_offload_or_file_size_is_not_a_storage_requirement` (rules 6c/6g/6d, issues #1025/#1019) | the gap scan claimed ingest work from sentences that stated no dimension: `engine_min_claim` is the ONE claim reader shared by the ingest fill and the gap scan, so a build-phrase match whose version tokens are all tokens the MODEL's own id spells — `glm-5.3-flash` ← "RED-SNOW-5.3-FLASH-MLX-4bit", `qwen3.8-27b-ps5lm-native` ← "2-bit Qwen 3.8 27B (PS5LM, llama.cpp port)" — is refused exactly as #998 refused throughput units (structuring it would store a model version as an engine build, rule 2); `_BUILD_VERSION` is digit-complete (`1.7` may not match inside `1.72`), `bits`/`bpw` never match, `disk` directly after a `<N>GB on ` size (a weight-file size) and `offload` directly after `layer`/`layers` (a GPU-layer offload) are refused as `storage_offload` claims — #1019's measured `unsloth-123b-mlx` row moved from `unstructured` to `not_captured`, where a footprint query can re-ask it |
| `tests/test_engine_min_version_ingest.py` — `test_bare_engine_names_beside_throughput_figures_never_claim` + `test_explicit_build_phrases_still_claim`, and `tests/test_data_gap_analysis.py` — `test_engine_min_version_candidates_are_engine_names_not_build_claims` (rules 2/6c/6g/6d, issue #1020, PR #1127; the §8 row that change owed was written by #1128) | an engine NAME beside a throughput figure mined as an engine BUILD: the seven #1020 `engine_min_version` ingest candidates were throughput adjacency (`"same post: llama.cpp 306.9 tokens/s"`, `"llama.cpp 44.8 tokens/s"`, `"llama.cpp 21.11 t/s"`), a comparison whose rate sits on the engine side (`"345.9 vs llama.cpp's 306.9 tokens/s"`), a toolchain compound (`"SonicBoom 0.0.3 (C++/CUDA …")` and quant/model-name prose (`"ternary MLX weights"`, `"PS5LM, llama.cpp port"`, `"TensorFold vs vLLM"`, `"ExLlamaV3 + Hermes Agent"`) — none states a minimum build, so structuring one stores a speed or a name as a build requirement (rule 2). The ingest fill refuses every planted shape through the real seam while an explicit build phrase (`llama.cpp build 2.1`, `llama.cpp b5310 or newer`, `CUDA 12.4 is the minimum build`, and the set's one genuine PrismML sentence) still claims AND fills, and the gap scan files none of the seven real-store models as prose-only ingest work |
| `check_readme_ranking` (validate, readme stage) | most-loved rows not in the store's trend order; a Trend cell not showing the stored `trend_score` / post count |
| `check_readme_bot_cadence` (validate, readme stage) + `tests/test_readme_bot_cadence.py` (rule 6c, issue #863) | generated README prose claiming a bot cadence the pipeline no longer has: a line naming a scheduled pipeline that says "hourly"/"per hour"/"twice an hour", names a non-Wednesday weekday (the measured "weekly Monday `07:23`" for `code-review-bot.yml`, which scheduled `7 6 * * 3` until issue #1029 made it dispatch-only), or quotes a cron the named workflow does not schedule — the real check runs against planted fixture READMEs (each shape MUST go red) and the real repo README + render template (green) |
| `check_post_signal` (validate, report only) | how much of `score_7d` rests on real post URLs and engagement counts, per raw snapshot and for the store |
| `tests/test_source_post_readback.py` — `test_the_shipped_store_flags_no_unsupported_footprint_values` + `test_the_store_gate_fires_on_a_planted_drift` (rules 2/3b/6c, issue #788) | #531's readback scan residue left unrepaired: `check_source_post_readback` is report-only by design (a parser miss must not red a refresh), so 23 flagged shipped-store footprint values sat there with every gate green while card-fit tables published them as measured advice; this gate runs the REAL scan against the REAL store and refuses any UNMARKED contradiction (goes red on a planted `5.93GB`-class drift; the precision rules are locked by paired fixtures — an unmarked value, a cross-field structured value and a stored value longer than the post prose all stay flagged, while an `(est)`-marked value is counted as a declared estimate and never flagged, structured same-field confirmation runs both ways, and annotation brackets never break confirmation) |
| `tests/test_source_post_readback.py` — `test_a_hard_field_contradiction_fails_the_data_stage` + `test_a_prose_field_distillation_stays_report_only` + `test_every_hard_field_contradiction_fails_and_prose_does_not` + `test_the_gate_and_report_field_sets_are_declared` (rules 2/3b/6c, issue #789) | a contradicted hard footprint value re-entering the store under a WARN-only scan: `check_source_post_readback` now FAILS the `data` stage on a `weight_gb`/`context_tokens`/`system_ram_min`/`storage_offload` contradiction (figure tokens a post either states or not — the planted `5.93GB` goes red, each gated field proven to gate) while `engine_min_version` stays report-only with its reason printed (gating prose reds refresh PRs on parser misses, the #458/#459 refusal), and the gate/report split is pinned to the ONE declaration in `scripts/validate.py` (`_SOURCE_POST_GATE_FIELDS`/`_SOURCE_POST_REPORT_FIELDS`; the old blanket "never fails" test is retired) |
| `tests/test_model_footprint_copy.py` + `make _validate-data`'s `check_model_footprint_copy` (rules 2/3b/6c/6d/6m, issue #934) | the catalog-side footprint copy tracing to nothing: model-level `weight_gb`/`context_tokens`/`system_ram_min`/`storage_offload` were seeded from search snapshots but never cross-checked — 72 model-level fields matched no measurement row when #934 measured the gap, all gates green. The gate FAILS a HARD model-level copy that matches no value captured FOR the model (its flattened measurement rows, its `data/raw/*.json` captures at row AND measurement level keyed by id/name, and the structured fields of its cited posts via the #788 pool; `_footprint_copy_supported`'s K/M expansion makes `200000` match `200K` without blurring a different figure) while `engine_min_version` stays report-only (#789 precedent); `(est)` is the only exemption (paired fixtures prove the unmarked twin stays flagged); the shipped-store residue is pinned at 0 and the gate is proven LIVE by planting `987.6GB` into a copy of the REAL store |
| `tests/test_comment_watch.py` (rule 6x, issue #1243) | a comment-trigger reply that names a full host instead of the machine id; the rulebook guard fails when the MACHINE-ID-only identity clause is dropped |
| `tests/test_comment_watch.py` + `make comment-watch` (rules 6c/6d/6x, issue #1243) | a new issue/PR comment that goes unseen, or a watcher that marks a comment read before the thread was looked at and answered; the suite injects gh output (no network), proves the cursor never rewinds, and reads the REAL rulebook + Makefile so a dropped rule 6x duty or target binding is a named finding |
| `tests/test_model_type_rollup.py` + `make model-type-report` (rules 3b/6c/6d, issue #1246) | a model-type aggregate that splits MoE across two labels, silently buckets an unseen type, drops measurement aliases, or an agent "fix" that writes shipped store values while #1235 is un-ruled — the suite drives the real stores and a planted alias/unknown fixture and asserts the report is read-only |
| `tests/test_openspec_merge_tree_check.py` + the merge-tree step in `qa-validate` (rules 6c/6d/6h, issue #1239) | a stale `OPENSPEC.md` count that passes on PR head but lands on master from a merge race (measured: origin/master `cebd71c7` said 394 while disk held 395, keeper PR #1223 open/conflicting); the guard reads the real workflow and names a planted omission |
| `tests/test_openspec_merge_tree_check.py` (extended) + `make merge-tree-index-classify` + the "OpenSpec index on the merge tree (issue #1239)" step in `qa-validate` (rules 3c/6c/6d/6h/6m, issue #1822, rule-3c review-required: this §8 row is declared on #1822) | a generated `OPENSPEC.md` conflict caused only by master advancing mid-`validate` — measured four times in one cycle (runs 46007342195 / 46012133076 / 46016005004 / 46019681168, heads 588cfbfa / fad5c344 / 922c7f9d / 38ca7eff, each failing the merge-tree step right after a fetched master advance) — was an undifferentiated hard FAILURE, so every merge re-dirtied every open PR and auto-merge reported ci-unverified. One pure seam (`scripts/merge_tree_index.py::classify`, reached only through `make merge-tree-index-classify`) returns `GENERATED_ADVANCE` only when every conflicting path is `OPENSPEC.md` and `git merge-base HEAD origin/master` differs from `git rev-parse origin/master`; the step then re-reads origin/master, regenerates the generated index with its OWNING command `make openspec-index` on the freshly merged tree, re-runs the UNCHANGED `make openspec-index-check` and emits `[merge-tree-index] MASTER-ADVANCE-RETRY`. A non-generated path, or a generated conflict with no master advance, keeps the original `[merge-tree-index] MERGE CONFLICT` exit 1; the clean-merge stale-index path and the PR-head `make openspec-check` gate are byte-unchanged. The suite drives the REAL classifier over concrete path/SHA inputs and source-pins every preserved #1239 clause; RED on the base revision. |
| `tests/test_ingest_refusal_grouping.py` + `_note_run_refusal`'s grouped flush in `ingest_raw_snapshots` (rules 6c/6d/6m, issue #882) | refusal noise growing with legs × snapshots burying NEW refusals: a re-captured post printed the same `[ingest] REFUSED` line once per snapshot (measured: 253 refusals → 253 lines on the shipped replay, one MLX 18 t/s copy reding 11×). The suite drives the REAL ingest (rule 6m): a thrice-captured post prints exactly ONE grouped line (`seen 3x across snapshots` naming the files) while the copy never merges; distinct refusals each keep their own line and a seen-once refusal carries no suffix (grouping never swallows); the shipped `data/raw` replay prints each `(rule, engine, model, post)` at most once, reports real re-captures as grouped repeats, and the run's refusal COUNT line stays strictly greater than the grouped-line count (the ledger never shrinks); `tests/test_cross_model_attribution.py`'s wiring assertion now proves the seam FEEDS the flush |
| `check_readme_measurements` (validate, readme stage) | a measurement missing from — or rendered in the wrong — backend table row; a most-loved cell that is not the best for its backend |
| `make search-smoke` (live, 3 s/attempt, 1 retry on timeout/429/5xx) | lightbrd mirror / Firecrawl key down, per backend. An uncached scrape can miss 3 s once (Firecrawl finishes and caches it server-side), so a transient miss gets ONE more 3 s attempt; auth errors (401/403) never retry. An UPSTREAM error page (`upstream >= 500`) is its own `OUTAGE` label — loud, never retried, and NOT a smoke failure, so a down mirror is visible without blocking every PR (issue #291). Retry policy unit-tested in `tests/test_smoke_search.py` |
| `tests/test_agent_image_smoke.py` + `make agent-image-smoke` / `make agent-image-published-check` (rules 6c/6d/6m, issue #1214) | a green build whose bots could not run: the revision's hash-tagged agent image was never published (`manifest unknown`) and no check noticed, or a provisioned `tll-*` profile lost its `SOUL.md` / skill `SKILL.md` so the lane could not take a turn with its prompts (measured on the host: 5/5 homes have prompts, but `dockerfile-a106db319f32` is unpublished while only `latest` exists). The checker reads the ONE `ensure_image.py ref` seam, distinguishes published / built-local (image-ensure's locally built `trending-local-llms:latest` fallback — measured in CI when the hash ref was `manifest unknown`) / absent, and names every missing or drifted prompt artefact (byte-identity to the `agents/tll-*` source, #1190); `agent_profile_provision` now copies SOUL.md + skills/ so a freshly provisioned CI home can take a turn with its prompts. The strict owner target refuses a built-only image. Runs in `live-smoke` as a test — no model call (rule 6t). |
| `tests/test_search_budget.py` | searches not running with reasoning off; `HERMES_MAX_TOKENS` above the 65,536 bound; a stale model pin (`HERMES_MODEL` not the current SKU, or the retired SKU string left in any of Makefile / AGENTS.md / README.md / `skills/` / `scripts/` / `.github/workflows/` / `tests/` — the scan is by directory + suffix, so a new file is covered without editing the guard); prompts building one big payload instead of writing per query; same-second raw writes overwriting each other; `model_caps_check` logic (cap overrun, missing model, no `reasoning`) |
| `tests/test_hermes_smoke.py` | the routing smoke failing on a refusal reply (real CI false negative) or passing an HF 403 / provider error / empty reply / timeout; no retry |
| `check_readme_engine_links` (validate, readme stage) | a README engine link that differs from the registry, or a registry URL that differs from `KNOWN_ENGINE_URLS` |
| `make model-caps` (live) | model not served, `max_tokens` above the real cap (silent clamp), model can't switch reasoning off |
| `make hermes-smoke` (live) | dead Nous key, broken alias, Hermes routing to another provider |
| `make validate-fetch` (live) | the search returning 0 model hits |

| `tests/test_working_file_list.py` + `make check-working-files` / `make reset-working-files` (rules 6c/6d/6m, issue #543) | the bot's working files (`issue.md`, `pr-body.md`, `findings.md`, `implement.log`, …) defined in FOUR places — one literal `git reset -q -- …` line copied into two steps of `issue-bot.yml`, a third copy in `fix-bot.yml`, and `.gitignore` — so a new working file was remembered or missed, and a missed one was committed by the push step's `git add -A` (the measured `qa-report.txt.notes` reaching PR #387, issue #390); the list is now ONE file, `make check-working-files` fails when a name on it is not gitignored, and `make lint` runs that check |
| `tests/test_master_alarm.py` + `make master-alarm` (rules 6q/6c/6d, issue #527) | a deterministic gate going red on a `push` to master with no repair path: the validate job runs on master pushes, every fixer needs a PR, and the red sat unrepaired (measured, run 39625708799 — red at the OpenSpec gate, unit tests never reached); `scripts/master_alarm.py` exits 1 naming the newest push-to-master run URL and its failing jobs, the workflow calls the make target (never a direct script), and the keeper/alarm registry test refuses a validate-job gate that is on neither list |
| `tests/test_workflows.py` — `test_keeper_dedup_counts_only_mergeable_keepers` (rules 6q/6c/6j, issue #960) | a keeper repair suppressed by a keeper that cannot land: measured on run 43610043055 (push `aec1410`, master red at `openspec-index-check` 15:40:27Z), `index-repair` exited GREEN with no keeper PR because its dedup counted an open `ci/openspec-index-repair-*` PR by branch prefix alone — the only match was DIRTY keeper PR #956, which builds no merge commit and lands nothing, so the red sat unrepaired repo-wide. The check pins both keeper dedups (index + architecture) to read `mergeStateStatus` beside the branch prefix, to honour ONLY mergeable open keepers, and to name a refused DIRTY/CONFLICTING keeper `UNMERGEABLE` in the log while filing a fresh keeper against the current tip; RED on the pre-change workflow (6 named checks) |
| `tests/test_architecture_block_repair.py` + `make architecture-block-repair` (rules 6q/6h/6c/6d/6m, issue #861) | a stale §10 inventory block reding the `architecture-check` gate on the push-to-master `validate` with only the Wednesday-only `architecture-bot` named as keeper (measured after merge `91eb093`: tree `201 targets, 71 scripts` vs on-disk block `199…70…`, auto-merge of every open PR blocked): the suite drives the REAL repair script against fixture trees and pins the verdicts — a block-only drift regenerates ONLY between the markers (prose byte-identical, re-verified against the fresh render, idempotent on the second pass), a current block prints `DRIFT=none` and leaves the file byte-untouched, a tree the generator refuses (an `arch-calls` claim with no target behind it) is exit 2 `DRIFT=tree` with the document untouched — never laundered into a keeper PR — a missing document or marker pair is exit 2 naming the refusal, the keeper body `refs` #861 and closes NOTHING through the REAL `pr_closure` parser on the REAL timestamped branch shape, and the wiring refuses a qa-validate step that runs the script without `make` (rule 6m) |
| `tests/test_keeper_pr.py` + `make keeper-pr` (rules 6d/6m/6q/3f, issue #869) | the keeper-PR landing sequence splitting back into per-job shell copies: the suite drives the REAL `scripts/keeper_pr.py` against a REAL local git remote with `gh` stubbed on PATH (rule 6m) and pins every verdict — nothing changed exits 0 landing no branch/commit/PR; a tracked change beyond the keeper's `FILE` is refused exit 1 naming every file and landing nothing; a MERGEABLE open keeper on the prefix suppresses a duplicate while `DIRTY`/`CONFLICTING` keepers are named UNMERGEABLE and a fresh keeper lands (#960); the landed keeper is ONE commit authored by the `agent_identity` identity on a `<prefix>-<UTC>` branch (timestamped, no issue number — #852) touching ONLY its file (untracked scratch stays out), pushed, with the PR body produced by the keeper's own `BODY_TARGET` (with its `BODY_ARGS`) and created with no closing keyword; a keeper command that cannot run exits 2 loudly and lands nothing; and the Done-when scan fails if `index-repair`, `architecture-repair` or the queued-alarm ledger step re-spells the landing shell (`git switch -c`, `git push origin "HEAD:refs/heads/`, `status --porcelain`, `startswith("ci/`, inline `git config`) or if any workflow reaches `scripts/keeper_pr.py` past the Makefile (rule 6m) |
| `tests/test_pipeline_failure_issue.py` + `make pipeline-failure-issue` (rules 6r/6c/6d/3d, issues #802/#1164) | a red main pipeline that nobody diagnoses: the filer drives the real `scripts/pipeline_failure_issue.py` against a stub `gh` (external system only, rule 6m) and proves every failure (push-to-master or schedule, concluded-bad, in-window) files ONE issue per failing job with the message-pattern body, the `pipeline-run-failure` marker (registered, rule 6j), the bounded error block and the `make <target>` reproduction from the log — while a planted secret in the log NEVER reaches the body (scrubbed through the real `scrub_log.redact`, §3d); dedup across BOTH memories (ledger run-id + `--state all` marker scan, so a closed fix is never re-filed); an unreadable log files UNDIAGNOSED loudly; an unreadable pipeline state exits 2; the ledger PR body carries NO closing keyword (rule 6e); and `queued-alarm.yml` runs the target after its alarms and lands the ledger append as a PR; **and (issue #1164) the PR-blockage half: a `pull_request`-triggered run is invisible to the master/schedule window, so the sweep also walks `--event pull_request` (its own fixture — the master fixture is never mistaken for it), groups by the normalised `failure_shape` (run ids/SHAs/counts collapsed, so one defect is ONE shape while a different failing step is another; issue #1175 digests the WHOLE bounded block, not `skeleton[:8]`, so two defects sharing GitHub's boilerplate and differing later are two shapes — a prefix digest let two differently-blocked PRs meet the ≥2 threshold as one) and files ONE issue + ONE ledger row for a shape blocking ≥2 OPEN PRs — dropping a merged branch and a lone PR, naming `blocked_prs`/`pr_count`/`failure_shape`/`trigger` as ADDED keys beside every existing one, idempotent across a second sweep, and previewed by `--dry` with nothing written**; **and (issue #923) a log gh REFUSES for its terminal escape sequences — the exact shape Actions' colored `##[error]` produced for all 12 measured failures #822–#833 — is diagnosed, not filed UNDIAGNOSED: the stub answers the plain fetch with gh's verbatim refusal and the `--allow-escape-sequences` retry with the colored log, the filed body must carry the `##[error]` lines with ZERO escape bytes, and `strip_terminal_escapes` must leave prose with a bare `[31m` (no ESC) byte-identical; a genuinely twice-failing log still files UNDIAGNOSED, loudly**; **and (issues #1444/#1611/#1637/#1674 — the owed rows landed by this change) the read-cap and selection-order guards `test_the_read_cap_is_spent_after_the_red_open_pr_filter` and `test_the_open_pr_branch_set_is_read_once_and_passed_down` (the open-PR branch set is read ONCE and passed down, and the raw-page read cap is spent AFTER the red-open-PR filter, so the cap can never starve the blockage half — issue #1405), the error-class grouping `test_the_master_schedule_half_files_one_issue_per_error_class` and `test_the_error_class_dry_run_previews_without_writing` (the master/schedule half groups concluded-bad runs into ONE issue per STABLE error class — issue #1557 — and the dry run previews without writing), the empty-signature blockage guards `test_cancelled_and_empty_signature_runs_never_form_a_pr_blockage` and `test_two_cancelled_open_pr_runs_file_no_pr_blockage_end_to_end` (cancelled runs and empty failure shapes never form a PR blockage — the `PR_BLOCK_CONCLUSIONS`/`EMPTY_SHAPE` seam), and the superseded/cancelled-push guards `test_a_cancelled_push_run_is_not_filed`, `test_the_superseded_skip_is_announced_in_dry_output` and `test_a_cancelled_push_run_with_a_readable_diagnosis_still_files` (a cancelled push run is not filed, the superseded skip is ANNOUNCED in dry output, and a cancelled push with a readable diagnosis still files — issue #1669)** |
| `tests/test_pipeline_failure_issue.py` — the target-form tests (rules 6r/6c/6d/6m, issue #1054) | the ledger recording a target that is not a runnable `make <target>`: run 43109817750 stored `["Makefile:1384: sweep-alarm"]` while every sibling sweep-alarm row stored the bare name, and `compose_ledger_pr_body` rendered `make Makefile:1384: sweep-alarm` — not a reproduction command. The ONE `normalize_target` seam strips the bracketed `file:<line>: <name>` form at BOTH extractions (both forms of one target dedupe), the sweep's convergence pass normalises stored warped rows while every run id survives and a uniform ledger stays byte-identical (no churn), and a re-diagnosis raise re-normalises the row's WHOLE grown list. The planted scenes are RED on the pre-#1054 script |
| `tests/test_pipeline_failure_guard.py` + `make pipeline-failure-guard-check` (rules 6r/6c/6d, issues #802/#1164) | a diagnosed pipeline failure closed away without a regression guard: the gate runs against planted ledgers and refuses a CLOSED issue whose entry names no fix PR and no guard test, a fix PR whose `guard` test file is not on disk under `tests/`, and a CLOSED marker issue the ledger never recorded; an in-flight fix (open issue) is reported, never red; a missing or corrupt ledger exits 2, never a silent clean; the gate is a named GATE in `master_alarm.GATES` and a step of qa-validate's `validate` job; **and (issue #1164) a PR-blockage row (`trigger: pull_request`) whose fix never lands is a REPORT inside `PR_BLOCK_GRACE_HOURS` and RED past it — proven with an injected clock on both sides of the grace, on the filer's own ISO8601Z `filed_utc` spelling, with a landed fix PR + guard clearing it through the normal attribution path and an unstamped master/schedule row untouched** |
| `tests/test_tracker_sweep_closure_guard.py` (rules 6r/3c/6c/6d, issue #1256) | a hygiene sweep closing a diagnosed pipeline failure on "later green runs" alone: #827/#828 were closed at 04:27 with no fix PR and no collected guard test, and `make pipeline-failure-guard-check` then REDDED `validate` on every open PR. The rulebook now permits closure only with a merged fix PR + guard test or a proved `pipeline-failure-attribute` claim; later green runs leave the issue OPEN. The module pins both the §6b rule and its §8 row and is RED on the base AGENTS.md |
| `tests/test_pipeline_failure_issue.py` — the stamp-pass tests (rules 6r/6c/6d/6j/3b/6m, issue #1099) | a ledger row stranded stale when its fix PR merged without raising `fix_pr` — the state that made `make pipeline-failure-guard-check`'s CLOSED-without-fix-PR refusal a permanent alarm with no satisfiable path (measured at filing: no row carried `fix_pr`): the REAL filer runs the stamp pass against a planted ledger + recorded `gh` timeline/PR/files fixtures and proves every shape — a merged closing PR with an ADDED `tests/` module raises `fix_pr`+`guard`+`merged_utc`+`stamp_utc`+`stamp_note` and posts ONE marker-deduplicated `pipeline-ledger-stamp` annotation (registered rule 6j; a second sweep re-stamps nothing and posts no second comment); an already-raised row is SKIPPED, an OPEN issue stays in-flight and untouched (the guard's REPORTED shape survives); a recorded `guard` survives while a row with none gets the PR's earliest ADDED `tests/test_*.py`; the closer is read through `scripts/pr_closure.py`'s OWN parser (a `Fixes #<n>` body closes, an `Update` body does not); an ambiguous close (two merged closers) and a guard-less merged PR (only `scripts/` files) stay INDETERMINATE and unstamped — the guard stays RED on them, never guessed; a dry run previews `WOULD STAMP` and writes nothing; a corrupt close-link read is a loud per-row retry that keeps the row's nulls and retries next sweep, never a crash; the guard reports a stamped closed row RESOLVED, and a stamped-then-guard-deleted row RED — the stamp satisfies the gate, a guard named without a test never does |
| `tests/test_pipeline_failure_error_block.py` + `make pipeline-failure-issue` (rules 6r/6c/6d/3b/6m, issue #1098) | an error block that quotes whatever filled the cap instead of the step that failed: the REAL filer runs against a planted log shaped like the measured tail of run 43725338063 (60 `FAIL: m1:` fixture verdicts + a `PASSED 199 | FAILED 0` tally from steps that SUCCEEDED, then the `Run make openspec-check` region carrying `[openspec-index] FAIL OPENSPEC.md is stale or missing`, `make: *** [Makefile:367: openspec-index-check] Error 1` and `##[error]Process completed with exit code 2.`) and proves the diagnosis SURVIVES `MAX_ERROR_LINES=40` (the refusal, the guard line and GitHub's decoration are quoted; `failed_make_targets` answers `openspec-index` + `openspec-index-check`), that the failing region is read from `##[group]`/`##[error]` and the step from GitHub's own `steps[]` (a `skipped` step is never a failing step; a payload with no steps names nothing rather than guessing), that EVERY error-shaped line of the failing region survives while chatter is what loses and the block is presented region-first (issue #1466): the failing region's own lines come first, lines from another step region follow ONE `[filer] … FILLER …` marker — never raw log-order chatter, that a dropped-chatter block ENDS with the `[filer]` note naming the region it quoted in full and how many lines it left out (a truncated diagnosis is loud, rule 2) and that the note can never be read as a reproduction command, that an ungrouped log still yields the strong lines and invents no region, that a log with no error-shaped line yields NO block so the caller files UNDIAGNOSED, that the filed body names the step AND the region and quotes the refusal, and that the ledger row grows `failing_steps` + `error_region` beside every existing key while a re-diagnosis raise keeps the original `undiagnosed` text and re-extracts through the SAME seam. RED against `origin/master`'s extractor (the refusal, guard line and decoration are absent there) |
| `tests/test_pipeline_failure_attribution.py` + `make pipeline-failure-attribute` (rules 6r/6c/6d/6j/3b/6m, issue #1053) | a DIAGNOSED ledger row stranded with a null `fix_pr` because no merged PR ever CLOSED its issue — the state the #1099 stamp pass structurally cannot reach (issue #1053's measured rows #826 / run 42976201014, #827 / 42977708147, #828 / 43047130543, each OPEN under an `agent:refined` verdict hold, each DIAGNOSED with its error block, none yet attributed): the REAL filer's attribution pass runs against the stub-`gh` fixture IMPORTED from `tests/test_pipeline_failure_issue.py` (one fixture, rule 6d; external system only, rule 6m) and proves the RAISE — a merged, `tests/`-carrying fix PR adds `fix_pr` + `guard` + `attribution_evidence` + `stamp_utc`/`stamp_note` while every original key and its `targets` survive (rule 3b) and ONE marker-deduplicated `pipeline-attribution` annotation (registered rule 6j, round-tripped through its own parser) names the fix PR, the guard and WHY the automatic pass could not reach the row — plus the idempotent re-run (byte-identical ledger, no second comment), the REPORT pass (names an OPEN diagnosed row with the reason read from GitHub and the exact remedy command, excludes stamped/`log_expired`/UNDIAGNOSED rows, prints `unattributed_diagnosed_rows=N`, writes nothing), a CLOSED-with-no-closing-PR row reported as a manual close and never stamped, the stamp pass still leaving an OPEN row untouched, every REFUSAL — an unmerged PR, a guard `make test` does not collect, a `::test` the module does not define, a guard the fix PR's own diff never names, evidence untied to the fix / prose-only / citing a path that is not in the tree / citing `data/pipeline_failures.json` (circular), an UNDIAGNOSED row, the terminal `log_expired` row, an attribution that would replace a recorded `fix_pr` (rule 3b), a claim missing `--run`/`--fix-pr`/`--guard`/`--evidence`, an unknown run, a corrupt ledger — each exit 2 with NO ledger change and NO comment, the skeptic's close (`issue_verdict` REFUSES a `TRIAGE: close` whose EVIDENCE cites an unattributed ledger run and accepts the attributed row's), and the wiring (the Makefile target, `queued-alarm.yml` calling it through `make` after the filer and before the ledger lands, no `schedule`, the marker registered with a writer and no second copy of its literal, AGENTS.md naming the seam and the three measured rows) |
| `tests/test_pipeline_failure_issue.py` — the diagnosis-absence tests (rules 6r/6c/6d/3b/6m, issue #1136) | a ledger row that was NEVER diagnosed living in the ledger for ever while every gate stayed green: the pass filtered on the `undiagnosed` KEY, whose stored value is `null` on every row whose log read succeeded, so the rows the #1099 stamp pass had already stamped — runs 43147240875, 43716345030, 43716362366, 43718826142, 43725338063 (issues #1039–#1043), each carrying `fix_pr` + `guard` + `stamp_utc` with NO `error_excerpt` — were skipped for ever, and every freshly filed row looked pending (`undiagnosed: None` is falsy), so the pass would re-fetch and self-annotate a row the sweep had just diagnosed (the old filter is spelled inside the test and selects NOTHING from the committed ledger, while the product's `rediagnose_pending` selects exactly the planted errorless row). The REAL filer proves: the stamped errorless row's log IS re-fetched and raised (scrubbed `error_excerpt`, `rediagnosed_utc`, `targets` grown) while its `fix_pr`/`guard`/`stamp_*` and its null `undiagnosed` key SURVIVE (rule 3b); an already-diagnosed row is byte-identical and a re-sweep rewrites nothing; a filing RECORDS its own diagnosis in the row (`error_excerpt` scrubbed — the planted secret never lands in the tracked ledger) and names no block when the log read failed; a filed row is never re-fetched or self-annotated in the same sweep; and the shipped `data/pipeline_failures.json` yields EXACTLY the five measured run ids as the pending set, the terminal `log_expired` row excluded |
| `tests/test_pipeline_failure_guard.py` — the attributed-without-a-diagnosis classification (rules 6r/6c/6d/3b/6m, issue #1136) | the gate counting an errorless row "resolved" so the ledger's most suspicious state was invisible: a stamped-and-guarded row carrying no `error_excerpt` was reported as `resolved (fix PR + guard test)`, the same verdict a diagnosed row earned. The gate is run end to end and proves the split — such a row is its OWN reported line naming the fix PR, the guard and the absence ("carries NO error block … `rediagnose_pending` fetches its log on the next sweep"), NEVER the closed-without-guard refusal and never red (re-diagnosis owns it); `summary()` counts `diagnosed_attributed` and `attributed_without_diagnosis` SEPARATELY and names the run ids; a stamped row whose named guard is deleted or uncollectable STAYS red with no error block in its text (the #802 half is not weakened); and the committed ledger answers `diagnosed_attributed=12`, `attributed_without_diagnosis=5` naming those five rows — RED on the pre-#1136 gate, whose summary had no such key |
| `tests/test_pytest_import_guard.py` + `make check-pytest-imports` (rules 6c/6d, issue #768) | a test module importing the runner the TEST image does not have: `tests/test_owed_rows.py` carried a top-level `pytest` import and every HOST gate stayed green, while the suite died in the TEST image with `ModuleNotFoundError: No module named 'pytest'` after a full ~15-minute red `validate` job (measured, qa-validate run 42800200326 on PR #764 head 0db0462); `scripts/check_pytest_imports.py` refuses `import pytest` / `from pytest import` / a `pytest.` use naming file+line (a whole-line comment is prose, not code), and the test runs the real script against planted fixtures — which MUST go red — plus the real `tests/` green; bundled into `make lint`, already the FIRST step of `qa-validate`'s `validate` job and the fix loop |
| `tests/test_makefile_knobs.py` + `make check-makefile-knobs` (rules 6c/6d/6m, issue #630) | a Makefile knob an operator can set and that changes nothing: `HERMES_LOG_TAIL ?= 60` stayed declared after the scrub seam went live (`--stream`, #591) and stopped passing `--tail`, and its only tree mentions were the definition, two test fixtures defining their own copy and archived openspec prose — so a redaction bound was documented while nothing honored it; `scripts/check_makefile_knobs.py` refuses a top-level `NAME ?=` knob with no USE reader (`$(NAME)`, `${NAME}`, `$NAME`, a real `os.environ`/`getenv` read in `scripts/`, a YAML `NAME:` env key, a Dockerfile `ARG NAME`), excludes its own file (a guard may not cite the knob it guards), names `Makefile:line`, exits 2 when the Makefile is unreadable; the suite plants dead knobs (must go red), prose-only mentions (must go red), every use shape (must go green) and runs the real Makefile green with the dead knob gone; bundled into `make lint`, the FIRST gate of `qa-validate`'s `validate` job and the fix loop |
| `tests/test_workflow_guards.py` + `make check-workflow-guards` (rules 6c/6d/6j/6m, issue #816) | a pipeline gated on a HUMAN approval (`environment:` on any job — the manual-approval gate another agent's PR added to a scheduled health pipeline — or any other approval-gated start: no pipeline may wait on a human); a shipped pipeline with no guard (the scan derives the workflow list FROM the tree, so it cannot rot like a remembered registry); the real guard scripts misdeciding a caller class (admitting a read-only/triage collaborator, a non-collaborator or a stranger's re-run, or refusing the owner, a write+ collaborator or the bot); a cron losing the schedule bypass — a scheduled start left depending on a person; a declared repository event (`pull_request`/`push`/`issues`) refused by actor, so an outside PR could never be validated; a guard declaring a secret or a job that does not need the guard; an unreadable tree reported clean (must exit 2) or a planted-fixture tree passing silently (must exit 1); a second copy of the caller table (the suite imports the stage's); bundled into `make lint`, the FIRST gate of `qa-validate`'s `validate` job and the fix loop |
| `tests/test_bot_markers.py` — `test_every_marker_the_tree_writes_is_registered` (rule 6j, issue #474) | a marker WRITTEN outside the registry: the guard only checked registered→written, so `issue-bot-verdict` was written since #210 and unknown to `bot_markers` until #477, exactly when a reader needed its stamp (the decided hold, #449); the reverse scan derives the bot families from the registry and fails on any unregistered literal in one, while dedup keys and alarm markers are left alone |
| `tests/test_search_key.py` — the tool pin (rule 3e/6c, issues #362/#638) | a search leg told to make its Firecrawl call from a tool whose child environment cannot see the key: `execute_code` scrubs every credential-shaped name and never unwraps `_HERMES_FORCE_`, so the request carries an empty Bearer and fails `HTTP 401` while the key is set; the tool rule stated ONCE — in the `data-search` skill the four legs preload, not in a `Makefile` variable expanded into four prompts — and a recipe that restates it; the tool pin leaving the skill |
| `tests/test_worktree_base.py` — `test_adopt_carries_uncommitted_work_onto_an_existing_branch` + the marker check in `make lint` (rules 6c/6n, issues #580/#583) | a re-run's work lost when the branch it resumes could not be checked out with a dirty tree (#580), and a conflicted re-apply leaving `<<<<<<<` in a tracked file that `git add -A` then committed — after which `make base-rebase` died with `Makefile:588: missing separator` (measured, run 40202490846); the adopt takes THIS run's side and leaves no marker |
| `tests/test_worktree_base.py` — `test_adopt_refuses_a_branch_that_is_not_this_runs_work` (rules 6c/6n, issue #592) | resuming a branch that is NOT this run's work: a branch carrying `ahead_base=273` switched the tree and deleted every file the base had added since, so the next step ran a target whose script no longer existed (measured, run 40210081952); the adopt refuses before touching the tree, names the counts and the remedy, and a re-run's own branch is still adopted |
| `tests/test_workflows.py` — `test_the_issue_is_re_read_right_before_the_agent_starts` (rules 6c/6d, issue #522) | the implement job reading the picked issue's state ONLY in the fail-loud step (step 19, after the agent at step 7), so an issue that closed during setup cost a 20-minute implementation that ended red (measured, run 39612330011); the state is re-read immediately before the agent and a closed issue posts `issue-bot-already-fixed` instead |
| `tests/test_workflows.py` — `test_a_captured_recipe_is_silent` + `tests/test_issue_review.py` — `test_the_real_issue_pick_prints_exactly_one_line` (rules 6c/6d, issues #547/#548/#539/#578) | a recipe whose stdout a workflow CAPTURES (`OUT=$(make issue-pick)`) echoing its own command line, so the captured value's first line was `python3 scripts/issue_queue.py …` and the sweep refused its own queue — two hours with no implementation (runs 40190558547, 40194644167); the recipes are silenced AND the real target is proved end to end with a stubbed `gh` |
| `tests/test_architecture_bot.py` — `test_agent_lanes_skill_contracts_and_bot_verbs_are_named` + `tests/test_architecture.py` — `test_agent_skill_contracts_and_leg_preloads_must_be_named` (rules 6h/6p/6j, issue #935) | the agent lanes invisible to the generated description: a `hermes -z` leg whose `-s` preload set the §10 block does not name (a leg that silently drops its pointer runs with NO contract and still reports success — the failure mode rule 6p exists for); a skill contract on `agents/skills/` disk that nothing names, an orphan never labeled `no leg — orphan contract`; a pipeline's announced marker verbs absent, or re-spelled in the generator instead of read from `scripts/bot_markers.py`'s REGISTRY (rule 6j's one-table rule); `architecture_check.findings` no longer refusing an unnamed contract or an unnamed preload; the lane parser imported from anywhere but `scripts/check_agent_skills.py`'s single `legs()` parser (rule 6d) |
| `tests/test_architecture_bot.py` — `test_a_make_written_inside_prose_is_not_a_call` (rules 6c/6d, issue #544) | the inventory claiming a target the pipeline never runs: a `make openspec-check` written into a HEREDOC BODY or a QUOTED string reported as a call, so `ARCHITECTURE.md` §10 described behaviour the workflow does not have; and the opposite failure — a real `make pr-body ISSUE="$ISSUE"` losing its target because its argument is quoted |
| `tests/test_fix_loop.py` — `test_a_failed_merge_with_no_unmerged_path_says_what_git_said` (rules 6c/6d, issue #563) | the fix loop describing a failed base merge as `CONFLICTED in: <unreadable>` when git left NO unmerged path — handing a round a repair with nothing to resolve, after which every round detached (measured, run 40177729642 on PR #557) — and the working tree left staged by the failed merge |
| `tests/test_workflows.py` — the search job forwards every credential its leg uses (rules 3e/6d, issue #363) | a refresh search leg given no `HF_TOKEN`, so an authenticated Hugging Face lookup in the leg is impossible while every gate stays green; the job forwards the secret and `_search-preflight` proves both names in the agent's shell |
| `tests/test_fix_loop.py` — `test_a_round_that_archives_its_own_change_is_refused_and_restored` + `tests/test_self_archive_guard.py` + `make self-archive-snapshot` / `make self-archive-guard` (rules 6c/6d/6f, issue #812) | a fix round that dismantles its OWN OpenSpec change: a `make fix` round ran `make openspec-archive` mid-loop — the change moved into `openspec/changes/archive/` while the PR was still open, every gate stayed green, and `make openspec-archive-check` (#779, which reads the ACTIVE changes) was BLIND (measured). `scripts/fix_loop.sh` snapshots which changes are active AFTER its base merge (a merge may legitimately archive — that is the baseline, never a dismantle) and runs the guard after EVERY round, before any green re-check can exit 0: a baseline-active change gone from the tree is reported (exit 1), and with `SELF_ARCHIVE_RESTORE=1` restored first — a fresh archive copy is moved back and the index re-staged, else the files come back from `SELF_ARCHIVE_REF`, else the loss is reported `unrecoverable`, never silent — and the finding is folded into the next round's repair notes. A baseline archived BEFORE the snapshot is not a dismantle; a change made after the snapshot is this run's own artifact and is not guarded; a missing baseline or a snapshot with nowhere to write exits 2, never a vacuous pass |
| `tests/test_fix_loop.py` — `test_a_conflicting_base_merge_is_handed_to_a_round_and_aborted_if_hopeless` + `tests/test_pr_health.py` — `test_nothing_is_dispatched_anymore_and_a_silent_pr_is_reported` (rules 6b/6c/6r, issues #476, #814) | a bot PR that cannot merge because its base moved treated as a dead end: the conflicted base merge ABORTED instead of kept and handed to a round (so nothing is ever repaired); a round leaving `<<<<<<<` conflict markers in the tree; a branch pushed HALF-MERGED (unmerged paths still in the index) or an unresolved conflict reported as green; generated artifacts hand-merged instead of regenerated; the sweep dispatching ANY repairer — the dispatch was retired by #814, a sweep that re-dispatches is a defect — or leaving a silent PR unreported |

| `tests/test_sweep_outcome.py` + `tests/test_workflows.py` — `test_issue_bot_reports_its_own_outcome_when_it_dies_before_its_verdict` (rules 6b/6e/6j, the #498 half) | a sweep that STARTS and dies before its verdict leaving NOTHING on the issue it picked — the start marker standing as "an implementer has started" for ever while the red run lives only in the Actions tab (the measured #120/#281/#346 class), which drains a day of the 48-issue queue with no artifact on the queue item; the `always()` step missing, not `always()`, or gated so it DOUBLE-posts beside the verdict step; a second post for the same run (dedup broken on the run id, or an EARLIER run's marker suppressing a re-run's); a refusal reported as a pass instead of exit 2; the comment composing itself in the workflow instead of `make issue-outcome` (rule 6d), posted with the owner PAT (it cannot comment, #124), or an `issue-bot-outcome` marker not registered in `scripts/bot_markers.py`; and (issue #662) a comment read that stops at the FIRST page — `_comments()` without `--paginate` misses the NEWEST comment on a >100-comment thread, so `already_said()` answers None and the same run double-posts on exactly the busy queue items this tool annotates (the test drives a 150-comment thread whose LAST comment is this run's marker through the real script, and asserts the recorded `gh` call carries `--paginate` with no `per_page=100`) |

| `tests/test_issue_review.py` — `test_the_queue_reads_both_labels_as_one_oldest_first_list` (rule 6j, issue #494) | the sweep reading ONE label: `issue_queue.QUEUE_LABELS` collapsing back to `data-gap-analysis` alone, so the findings the bots file for THEMSELVES are unread — measured #345: 48 `tech-debt` issues with no reader at all; a multi-label union returning the same issue twice (the stub answers both `issue list` calls with everything, so a missing dedupe shows up as two queue rows and a rotated head); the two labels no longer competing on AGE, so a `tech-debt` issue always loses to every data gap |
| `tests/test_issue_review.py` — `test_the_queue_label_has_one_definition_and_no_reader_copy` + `test_the_reviewer_asks_the_queue_for_its_own_label_end_to_end` (rule 6j, issue #661) | a reader re-spelling the queue label as its own literal: the reviewer's `decide()` passed the bare `"data-gap-analysis"` to the queue builder and the gap filer kept a private `LABEL = "data-gap-analysis"` — three definitions of one shared label, so renaming `QUEUE_LABELS` would leave the sweep, the reviewer and the filer reading THREE different queues with no error anywhere (the silent-drift class the marker registry exists to prevent); the scan FAILs unless exactly `issue_queue.py` carries the literal, and the reviewer's real `--pick` is asserted from the `gh` stub's recorded argv to query the queue's own first label |
| `tests/test_issue_triage.py` — `test_three_mock_issues_decide_implement_refine_or_close_against_the_tree` (rules 6e/6j, issue #494) | a triage verdict applied without proof: `scripts/issue_verdict.py` accepting a `close` or `refine` whose `EVIDENCE:` names no `path:line`, no checkable path and no `make`/`python3`/`gh` command, so a lazy close buries a live gap; an `implement` verdict writing a label or closing the issue; a `refine` posting more than one restatement; and a decided hold (`agent:refined`/`agent:closed`) that expires — a human's decision has no TTL |
| `tests/test_sweep_alarm.py` + `make sweep-alarm` (rule 6b, issues #497, #801, #804) | a DROPPED cron with nothing left to notice it: `issue-bot.yml`'s sweep was measured on 2026-10-19 → 10-21 asking for 24 slots a day and getting ~5 (a 5 h 55 m gap, then a FAILED delivery; that daily cadence is now weekly), because GitHub delays and drops on-the-hour crons — and a dropped run leaves NO run for `queued-alarm` to see; a FAILED delivery counted as fresh/green; no delivery at all reported as a pass instead of its own verdict; the backup `49 * * * 3` slot dropped from the workflow; the alarm unwired from `make sweep-alarm`/`queued-alarm.yml`; **and its opposite (issue #801): a delivery graded while it is still in flight (`in_progress`/`queued`, fresh) read as a failed sweep — measured on `queued-alarm` #86/#88 (runs 41956933757, 43049550731), which went red minutes into deliveries that later SUCCEEDED, crying the wrong wolf until a real drop stops standing out; in flight must read PENDING (exit 0) up to the in-flight cap, and a delivery still in flight PAST the cap must go red as HUNG, never pass silently**; **and the window is the weekly one (issue #804): `--max-age-hours`'s 168 h default is decided ONCE in the script — the Makefile forwards `MAX_AGE_HOURS` only when supplied and `queued-alarm.yml` carries no window literal, because a 3 h literal from the hourly era reds the alarm on the NORMAL weekly schedule (measured: a 4.2 h gap read as FAIL) and buries the real drop**; **and dispatch-only mode (issue #1029): the sweep's cron was removed, so the alarm DERIVES the mode from the workflow tree (`workflow_declares_schedule`) — age alone and "no delivery owed" report OK, while a FAILED or HUNG dispatch still goes red, and the weekly-slot semantics stay pinned for the scheduled mode** |
| `tests/test_freshness_alarm.py` — the window-literal pin + weekly boundary tests (rules 6c/6d/6l, issue #1031) | the freshness gate red-ing on the NORMAL weekly cadence: `queued-alarm.yml` carried `MAX_AGE_HOURS=14`, a twice-daily-era override, while `scripts/freshness_alarm.py` already decides the weekly 170 h default (issue #452) — a dispatch-only `queued-alarm` (the state #1029 left) would cry red over an ordinary 3-day-old snapshot while a genuinely missed week looks the same; the suite refuses a `MAX_AGE_HOURS` literal in the freshness step or the recipe, passes a 132 h/162 h weekly gap, and reds a two-slot gap naming the 170 h window |owed_rows.py` + `make owed-rows-check` (rules 6j/6m, issue #523) | the owed-row ledger rotting open: an issue whose owed row ALREADY landed in `AGENTS.md` never reported as `LANDED` with its `AGENTS.md:<line>` evidence (so closing it stays a re-read-the-thread act); the `owed-row` marker re-spelled outside `scripts/bot_markers.py` (a second copy of a marker shape, rule 6j); a malformed marker or a marker naming a section that does not exist reported as a clean run instead of exit 2; a row claimed landed by a needle match OUTSIDE its declared section (the #509 class — the text moved, the claim did not notice); a thread read first-page-only, so a marker on a later comment is invisible (the #662 class); a queue issue with no marker silently reported as landed instead of `NO MARKER`; the target existing while no pipeline calls it (rule 6m) |
| `tests/test_workflows.py` — `test_the_rebuild_decision_is_one_tested_unit` + `test_issue_bot_files_findings_only_when_green` (rules 6c/6m, issue #989) | the `openspec-image` job gating its build on the INVERTED decision: `rebuild-decision` prints `publish_openspec=yes` when the OpenSpec image's hash tag is MISSING (same polarity as `built=yes`), but the workflow built only on `== 'no'` and skipped on `'yes'` — so the first run after a merged `openspec/Dockerfile` change published NOTHING (build step skipped at ~19 s) and `make openspec-manifest-check` died `REFUSED (undecidable): … manifest unknown` (exit 2) on runs 43658287668 / 43676720912 for tag `openspec-322b2b9f240c` (new since `aec1410`), while the old string-substring pins LOCKED the inversion (both `'yes'`/`'no'` appear either way). The pins are now step-name-keyed on each step's actual `if:`, proven red against `origin/master`'s workflow |
| `tests/test_openspec_backlog.py` + `make openspec-backlog-check` (rules 6f/6c/6d/6m, issue #938) | an unbounded ACTIVE OpenSpec backlog: the cap check runs the REAL script against planted trees — exactly 50 active goes red naming every change, its Issue and the exact archive remedy, 51 stays red, 49 prints `active=49/50` headroom, `archive/` never counts (2 active + 60 archived is green), a missing `openspec/changes/` tree is a loud exit 2 never a vacuous clean; the wiring test refuses a `openspec-check` prerequisite list without `openspec-backlog-check`, a target that reaches the script past the Makefile, or a qa-validate `validate` job that no longer runs `make openspec-check` — the gate that blocks auto-merge at the cap |
| `tests/test_openspec_binding.py` + `make openspec-binding-check` (rules 6f/6c/6d/6m, issue #952) | an ACTIVE OpenSpec change created without its `Issue:` binding, noticed only at the END of the implementing run: the 2026-11-12 weekly sweep (run 43147959554) implemented ~30 minutes then died at `make openspec-record-pr` (`REFUSED: no change — active or archived — references Issue: #624`), a failed delivery with `sweep-alarm` red until the next Wednesday. The check runs the REAL script against planted trees — unbound ACTIVE goes red naming change+remedy, `Issue: #650` and `**Issue:** [#715]` bind identically through `openspec_index._refs` (one parser, rule 6d), an Issue line naming no `#<n>` is unbound, `Binding-exempt: <reason>` is green AND reported, keeper prose without the line stays red, `archive/` is out of scope, a missing proposal or an unreadable tree are loud (exit 1 / exit 2, never a vacuous clean) — and the wiring test refuses a `openspec-check` prerequisite list without `openspec-binding-check`, a target reaching the script past the Makefile, or a direct workflow call |
| `tests/test_openspec_invalid_change_repair.py` + `scripts/openspec_invalid_change_repair.py` + `make openspec-invalid-change-check` / `openspec-invalid-change-repair` (rules 6f/6q/6c/6d/6m, issue #962) | an INVALID ACTIVE OpenSpec change no keeper could name: the REAL seam runs against planted trees — an ACTIVE change with only a `proposal.md` goes red naming the change and the archive remedy; an incomplete change OUTRANKS the index drift (`DRIFT=invalid-change`, `REPAIR=none`, `OPENSPEC.md` left byte-identical — not my shape, not my repair); the archive repair moves it to `openspec/changes/archive/<UTC-date>-<name>/`, stamps the #952 `Binding-exempt:` line, regenerates `OPENSPEC.md` through `openspec_index.py` and re-checks it; NO spec or task text is fabricated; the keeper body `refs` #962 with no closing keyword (proved through `pr_closure`'s own parser); a keeper PR whose tree drift is only `OPENSPEC.md` while a change is still invalid is refused; a colliding archive destination and an unreadable tree are loud exits 2; and the `master_alarm` registry routes BOTH shapes of the `openspec-check` gate |
| `tests/test_refusals_land_declaration.py` + the `--land-refusals` declaration in `scripts/update_trending.py` and the `_merge`/`_merge-fetch`/`_fix` recipes (rules 2/3b/6c/6d/6m, issue #1155) | a validation pass landing refusals INTO the store: `data/refusals.json` is DATA, yet every pass over the tree wrote it, so a branch that touched no data grew it anyway (measured on the `tech-debt-agent-profile-provision-1142` worktree: a suite + validator run for a fleet-profile change left `M data/refusals.json` with `seen_count` raised to 2 on three findings the refresh delivery had already landed — discarded by hand before the branch was pushed). The write is now gated on a DECLARED landing: `declare_refusals_landing` / `refusals_landing_declared`, set from `--land-refusals`, which the Makefile's delivery recipes (`_merge`, `_merge-fetch`, the `_fix` merge) carry and no `--dry-run` or `_validate-*` recipe does. An undeclared pass counts and prints every refusal (the count line keeps the shape the #882 grouping guard reads) and says `NONE landed in data/refusals.json … no declared landing stage`, leaving the tracked file byte-identical; `--dry-run --land-refusals` contradicts itself and exits 2 naming both flags. The guards drive the REAL CLI over a REAL `git archive` + `git init` checkout and verdict with `git status --porcelain`: an undeclared full re-ingest leaves the ledger record-for-record identical, a declared one lands it while growing only counters (rule 3b), a dry-run leaves the WHOLE tree clean, the three modules that measured the churn pass and leave it clean, and the wiring is read from the Makefile text. RED-verified: the same module against `origin/master`'s `scripts/` answers `19 passed, 18 failed` (the churn named as `rows 100 -> 206`) |
| `tests/test_test_container_identity.py` + `scripts/coverage_gap.py` + the identity/gap half of `scripts/run_tests.sh` + the identity guard in the `test:` recipe + `TLL_INVOKING_UID` in `scripts/docker_test_run.sh` (rules 6c/6d/6m, issues #1147/#1154/#1173) | a green suite that never says WHOSE uid measured it, and a guard that could not run going silent: `TEST_RUN` passes no `--user`, so every test container runs as the image's default user (measured live: `docker exec <test container> id -u` = 0) while the host half of the suite assumes the invoking uid, and `tests/test_agent_skills.py`'s permission half printed `SKIP … permission plant bypassed (uid 0 — DAC_OVERRIDE …)` and exited 0 — qa-validate run 44551541279, 135 modules green over a guard whose permission half never ran. `scripts/coverage_gap.py` now owns the identity line, the `[coverage-gap]` prefix and the bypass phrase ONCE; the runner reads all three from it (a missing seam exits 2, never a vacuous clean) and prints the identity before any verdict, so an identity mismatch is VISIBLE on every run; it scans EVERY module's output — including a passing one, whose output used to be deleted unread — so a declared gap reaches the verdict (`[harness] coverage-gap N declared`, also counted by `make test`) while a bypass that never travelled inside the declared seam turns the run red naming the module, the issue and the fix. End-to-end with only external stand-ins (rule 6m): the REAL runner over planted fixture dirs (identity absent → the module still runs; declared gap in a GREEN module → green with the gap named; bare SKIP → red), the REAL wrapper with a stub `docker` on PATH (forwards `TLL_INVOKING_UID` by NAME, never invents `--user`), and the REAL `make test` recipe (verdict lines with no identity line → red naming issue #1147; declared gap → green and counted). Issue #1154 extends the same seam to an EXTERNAL BINARY the identity lacks: `external_binary_gap(guard, binary, why)` declares a half a host `make test` cannot run (no `hermes` CLI — no agent may dispatch a pipeline, owner directive 2026-11-15) instead of failing with the CLI's own "not on PATH" and a `FileNotFoundError`; `tests/test_agent_skills.py` runs its wiring checks always and declares the register half, and the guard drives the REAL module with the CLI's `PATH` entry stripped — a bare `SKIP` stays red. Issue #1171 generalises the same seam to a MODULE THAT DRIVES SEVERAL CLIs: `binary` is a name OR a sequence, the seam PROBES each with `shutil.which` and declares ONE line naming only the ones this identity lacks (plural for two, singular for one), so a module calls it unconditionally — `tests/test_agent_skills.py` keeps no `which` of its own — and an all-present call prints nothing and returns `""`; the guard drives the REAL seam in a subprocess with a stub CLI on `PATH` and a missing one, and the #1154 guard probes a binary that ships NOWHERE (`tll-absent-cli-1171`) rather than `hermes` by name — the container has a real `hermes`, so a name-probe was green on the host and red in the container (measured on this branch). Issue #1172 names the BOUNDARY that probe leaves: `external_binary_usable` + `PRESENCE_IS_PRESUMED_USABLE` state that the seam probes PRESENCE ONLY and never EXECUTES a binary, so a CLI that is on PATH but broken is a REAL failure of the half that drives it — the guard drives the real seam against a stub `hermes` that exits 1 (nothing declared, `external_binary_usable` still `True`) and the real `scripts/hermes_skills_register.py` with it (exit 2, the CLI's own message, NO `[coverage-gap]` line). Issue #1173 splits BUILD from ANNOUNCE at the seam: the builders `declare_gap`/`declare_bypass_gap`/`external_binary_gap` build and RETURN the gap line and print NOTHING, and `announce(line)` is the seam's ONLY print of one — a call a guard never announced declares nothing to the runner (phantom counts are impossible at the seam, not at a call site: the #1178 demo capture left the builders printing and the next demo leaked again). The guard drives the real seam in a subprocess whose PATH lacks the CLI — the builders' returns carry the prefix, their own print leaves the stream empty, announce prints exactly once — and drives the REAL runner over planted modules: calls that never announced keep the module green and name NO gap, an announced gap is counted exactly once; an AST half proves the seam's only gap-printing function is `announce` and every real declaration site reads `announce(declare_…(…))`. RED-verified against the pre-change seam, whose builders printed the line at call time |

| `tests/test_filer_owed_rows.py` (rules 6g/6j/6c/6d, issue #765) | a filer filing an issue without stamping its owed rulebook row at creation: both filers (`scripts/file_findings.py`, `scripts/data_gap_analysis.py`'s `issue_body()`) stamp the registered `owed-row` marker when the Done-when/body DECLARES the row, derived through `scripts/owed_row_derive.py` — the ONE derivation — and ONLY from what the text states: the section must exist as a `## <id>.` heading (the ledger's own heading parser, so a stamp can never make `owed-rows-check` exit 2 on `NO SUCH SECTION`), and the needle must be a guard-row identifier the text names (`make <target>`, `tests/test_*.py`, `scripts/*.py`, a `check_*` — never a free quoted phrase, which would file a phantom ledger row). The suite drives the real filers with `gh` stubbed: the marker on the filed issue parses through `bot_markers.parse_owed_rows` with exactly one row; a body stating nothing stamps nothing (the ledger's `NO MARKER` stays honest); and the REAL `owed_rows_check` against the REAL `AGENTS.md` reads the filed marker end to end, reporting `OUTSTANDING` with `problems=0` — never malformed, never a phantom section; **and (issues #1388/#1655 — the owed rows landed by this change) the two refusal guards `test_a_derived_needle_already_in_the_section_is_refused` (a DERIVED needle that ALREADY appears inside the declared section answers `[]`, never a first-match-wins derivation — the #1357 false-`LANDED` class, issue #1367) and `test_an_explicit_owed_row_section_that_is_not_a_heading_is_refused` (an explicit owed-row marker whose section id is not a `## <id>.` heading in `AGENTS.md` exits non-zero before any `gh issue create`)** |
| `tests/test_issue_triage.py::test_a_pipeline_failure_close_is_accepted_only_with_a_merged_ledger_row` (rules 6c/6r, issue #993 landed by PR #995; the §8 row it owed is tracked as #998) | a `CLOSED:` verdict laundering a pipeline-failure issue away without ledger proof: the evidence gate (`scripts/issue_verdict.py::_pipeline_failure_ledger_is_checkable`) accepts an `EVIDENCE:` citing `data/pipeline_failures.json run=<id>` ONLY when that run's row names a merged `fix_pr` AND a guard test `make test` collects — an already-fixed failure closes green, while a fix-in-flight, an unknown run, or prose-only claims stay refused; the pin drives the real verdict script against a planted ledger (one merged row, one fix in flight) and asserts both directions |
| `tests/test_owed_rows.py` — the note/report parity test + `tests/test_issue_triage.py` — the close-path tests (rules 6c/6d/6j, issue #766) | a owed-row issue closed without the ledger ever quoting it (#523's blind spot, measured: the 8/8-closed backlog #212/#314/#322/#324/#369/#380/#385/#405 carries no landed-line proof): a `close` verdict that closes without quoting the row as `LANDED AGENTS.md:<line>` or `OUTSTANDING`; a SECOND landing decision in the close path drifting from the report — the suite compares the close note against the SAME planted thread's `row_states` the report walks and requires the same line; a broken ledger read laundering a close — a malformed marker, a marker naming a deleted section, or an unreadable thread must exit 2 with NOTHING written, never close silently; and a plain close (no owed marker) gaining a vacuous ledger section |
| `tests/test_file_findings.py` — the owed-row tests + `tests/test_workflows.py` — `test_the_implement_leg_never_leaves_an_owed_rulebook_row_bare` (rules 3c/6g/6j/6d, issue #659) | a headless leg that owes a protected `AGENTS.md` a row leaving a bare `- [ ]` (the measured #654–657 death): `file_findings` accepting an `- **Owed-row:**` field that parses through NO registered owed-row grammar (plain prose, or a marker missing `needle=`) instead of failing `findings-check` loudly; a filed finding whose body lost the marker re-rendered through `bot_markers.owed_row_marker` (a second writer, rule 6j); the `issue-implement` skill missing the blocked-box contract (`- [~] … — blocked: rule 3c human sign-off`) or the ledger routing (`make file-findings` → `make owed-rows-check`); the §6g declaration missing from the rulebook it exists to bind |
| `tests/test_cross_machine_coordination.py` (rule 6u(a), issue #1231) | a work comment that reveals a full host name, LocalHostName or hardware name instead of the machine id `agent@host`; the guard reads rule 6u and fails when the NEVER-full-host clause is removed |
| `tests/test_cross_machine_coordination.py` (rule 6u, issue #1231) | two LLM machines racing on the same PRs: identity comments drifting between full and nickname hostnames, a red gate left unreported for 15 minutes until the owner asked, or a machine idling while CI ran instead of taking the next issue. The guard reads the real rule 6u and fails when any of its six obligations — identity, claim before edit, failure report before fix, signed handover, issue-as-board, status while waiting — is removed or weakened |
| `tests/test_workflows.py` — `test_only_the_refresh_pipeline_carries_a_schedule` (rule 6t, issues #1029; the scheduled half pinned by the `weekly-cadence` issues #670–#677) | the cadence drifting back: ANY pipeline other than `refresh-bot` gaining an `on.schedule` (the owner directive 2026-11-15 left the gatherer as the ONLY cron-scheduled pipeline — architecture-bot, bot-health, code-review-bot, issue-review-bot, pr-health, queued-alarm and issue-bot are dispatch-only), `refresh-bot`'s own slots drifting off Wednesday or losing the same-day backup, `issue-bot` regaining an `issues: [opened]` auto-start, or `qa-validate` (an event pipeline) acquiring a schedule — a scheduled LLM run, or a model call in the merge gate, turning CI red on purpose; the pin also catches the alarm-scrip defaults (sweep/freshness) reverting to sub-week windows while the rules still claim weekly |

| `tests/test_target_matchers_one_view.py` (rules 6c/6d/6h, issue #752) | a second view of "what is a target": a target-line matcher literal (`:(?!=`) anywhere outside `scripts/architecture_bot.py` — measured copies: `architecture_check._ANY_TARGET` (byte-identical, attributed every `validate.py --only` list), `test_architecture_bot._makefile_targets` and `test_workflows._makefile_commands` (looser copies that counted the real Makefile's 145 `.PHONY:` lines as targets the shared scan skips); the guard also pins `architecture_check.stage_lists` to `architecture_bot.target_at_line` (no `_ANY_TARGET` attribute) and the helpers' sets to `make_targets(ROOT)` — the #512 two-parser drift class at line level |
| `tests/test_hermes_prompts.py` — `test_the_provisioning_seam_disables_clarify` (rules 6c/6p, issue #679) | a detached bot leg that can still call the model's `clarify` tool: a search leg's model calls `clarify`, `--yolo --accept-hooks` answer SHELL and HOOK prompts only, so the runner prints `Input required; detached without cancelling` and exits 3 — measured on the `amd` leg (run 40407812898) and the `cpu` leg (run 40872677522), each a red `search (<backend>)` job while `aggregate` still succeeds; `bot-unattended`'s "never ask" is not enough because the model CAN still ask, so the provisioning seam (`_setup`) must `hermes tools disable clarify` and must FAIL the setup when a Hermes build cannot — an agent that can still ask is the bug, not a fallback |

| `tests/test_ensure_image.py` — `test_ensure_openspec_present_locally_is_reused_without_a_pull` (rules 6c/6m, issue #767) | the OpenSpec CLI seam re-pulling a tag this machine already holds: `ensure_openspec` consulted `docker manifest inspect` first and pulled whenever published, but `refresh-bot.yml` publishes `…-openspec:openspec-<sha12>` from amd64 runners, so an arm64 host that already had the exact tag locally (`docker image inspect` answered it) died on `docker pull` — `no matching manifest for linux/arm64/v8`, `CalledProcessError`, `make: *** [openspec-image] Error 1` — every `make openspec-*` target red while fresh amd64 CI runners never saw the defect (measured on the filing host 2026-11-10, re-measured 2026-11-14). The seam now checks the local image FIRST — exact tag present → tag onto the run name, zero registry calls — a local build tags the exact hash tag too so the next run is a reuse, and the published-but-absent pull path stays byte-identical (CI unchanged). The guard seeds `FAKE_DOCKER_IMAGES` (present-here) separately from `FAKE_DOCKER_AVAILABLE` (published); it is RED on the old seam, which probes the registry and pulls |
| `tests/test_ensure_image.py` — `test_a_published_tag_with_unfetchable_blobs_falls_back_to_a_local_build` (rules 6c/6m, issue #1118) | the seam dying on a THIRD registry state it could not name: `published()` answered True for `base:dockerfile-5b44520adc6c` while `docker pull` failed `could not fetch content descriptor sha256:… from remote: not found` (ghcr blob GC — measured on PR #1116's run 44020917206), so `make image-ensure` exit 1'd, `validate`/`live-smoke` went red with no fallback, and a PR head pinned to such a tag was unmergeable forever. The seam now classifies the pull through `_pull_or_fail`: missing-blob wording (`content descriptor`/`blob unknown`/`content blob`) → build this revision's Dockerfile with a verdict line that names the corrupt state; ANY other pull failure (`no space left on device`) → loud raise, NO build (the #235 rule stays); healthy pull/absent/hiccup states stay byte-identical. The stub fails the pull via `FAKE_DOCKER_PULL_ERROR`; all three shapes are proved for base AND test images — 5 checks RED on the pre-change seam |
| `tests/test_image_fallback_announce.py` + `tests/test_workflows.py::test_the_corrupt_tag_fallback_is_announced_on_the_pr` + the `$IMAGE_FALLBACK_REPORT` check in `tests/test_ensure_image.py` (rules 6c/6e/6j/6m, issue #1120) | a green pipeline hiding a supply-chain substitution: the #1118 fallback rebuilds images locally when a published tag's blobs 404 — every merge on such a run tests locally-BUILT images while healthy runs use pulled published ones, and NOTHING on the PR said which (measured 2026-11-18: PR #1130's validate job carried no trace of it). So the seam appends each `corrupt-tag-fallback=<image>=<tag>` line to `$IMAGE_FALLBACK_REPORT` (the step reads the FILE — no shell capture of the stream, #351), the `image-ensure`/`openspec-check` steps write ONE allowlisted `corrupt_fallback` key (rule 3f), a gated `pull_request`-only job (`announce-fallback`, `needs: [guard, validate]`) calls `make announce-image-fallback` — a STEP cannot raise `GITHUB_TOKEN` scope, so the write lives in its own job and `validate` keeps `issues: read` for the #779 lifecycle guard (issue #1126), and `scripts/announce_image_fallback.py` posts ONE `corrupt-tag-fallback`-marker comment per run (run-id deduped through a `--paginate` thread read, #662 class) naming exactly which images were built without a pull — default `github.token` (rule 6e), `gh` stubbed only (rule 6m); missing inputs exit 2, never a fabricated announcement. `master_alarm.GATES` names the announcer so the target the validate job runs is registered (rule 6d) |
| `tests/test_ensure_image.py` — `test_a_multi_arch_published_tag_is_still_reused`, `test_a_published_single_arch_tag_is_not_reused`, `test_a_single_arch_openspec_tag_is_republished`, `test_an_unreadable_manifest_never_triggers_a_rebuild`, `test_the_architecture_question_is_the_manifest_gate_verdict` (rules 6c/6d/6k/6m, issue #1143) | the publish decision reusing a tag its own gate then refuses: `published()` answered True for `dockerfile-5b44520adc6c`, `decide_data` said `built=no reason=current`, the refresh build job skipped the rebuild, and the UNGATED `make image-manifest-check TAG=<base_tag> LABEL=base` refused the same tag (`answers: linux/amd64, unknown/unknown … lacks linux/arm64`) — red with no repairer, because only that pipeline publishes and agents may not dispatch it (measured: refresh-bot runs 44330910573 and 44422028712, which is why the gather delivery stopped). The decision now ASKS the architecture question through the gate's OWN reader (`image_manifest_check.arch_verdict` + `REQUIRED_PLATFORMS`, one implementation, rule 6d): `decide` prints `base_arch=`/`test_arch=`/`openspec_arch=`/`latest_arch=`, a multi-arch published tag is reused UNCHANGED, a single-arch published tag is a REBUILD reason (`republishing it with the multi-arch platform set`) so the tag self-heals on the next delivery, an absent openspec tag keeps #779's unmerged-head rule, and an unreadable manifest decides NOTHING — `RegistryUnknown` exits 1 naming the docker output, never a rebuild and never a silent reuse. The reuse seam is RED on the pre-change seam (`git show origin/master:scripts/ensure_image.py`) |
| `tests/test_test_capture_guard.py` + `[test] ok` traces in `scripts/run_tests.sh`, `-e PYTHONUNBUFFERED=1` on `TEST_RUN`, the tee-guard in the `test:` recipe (rules 6c/6d/6m, issue #911) | `make test` on the host answering rc 0 over a capture with NOTHING from the suite (measured 2026-11-14 on a worktree branch: the captured log was the recipe echo + the platform warning only, rc 0). The old runner `mktemp`'d a passing module's output and deleted it, so a green suite was ONE verdict line and an empty container capture was indistinguishable from clean; `TEST_RUN` also lacked the explicit `PYTHONUNBUFFERED=1` the DOCKER_RUN lesson (#591) already teaches. The runner now prints `[test] ok <module>` for every passing module (module chatter still stays out of the stream; the first-red contract is unchanged), `TEST_RUN` sets the flag explicitly, and `test:` tees its capture and refuses with a loud `[harness] FAIL … UNVERIFIABLE` when no `[test]` line arrived — while still propagating the suite's rc and announcing it. End-to-end through the REAL recipe with the container as a PATH stub (rule 6m): silence → red, verdict lines → green with the trace count, red suite → red naming `suite rc=N`; 13 checks are RED on the pre-change runner/Makefile |
| `tests/test_implement_stream.py::test_agent_legs_run_in_the_test_image` + `::test_markdown_it_is_a_test_image_dependency` (rules 6c/6d/6k/6m, issue #833 landed by PR #1057; the §8 row it owed is tracked as #1062) | implementer legs self-verifying in an image that cannot run the canonical suite: the four `hermes` agent legs (four search legs plus the implement/review legs) ran their `make _setup && make _<leg>` under `$(DOCKER_RUN …)` of the BASE image, which carries no pytest and no `markdown-it-py`, so the fix loop inside `make implement-issue` could not reproduce a red gate it was told to fix — the agent could only narrate fixes it never verified (measured: an implement run derailed while trying to run `make test` inside the base container). The pins demand every agent-leg recipe use `$(TEST_RUN … make _setup && make _<leg>)` — an image that CAN run the suite — RED on the pre-#833 `$(DOCKER_RUN)` wiring, and refuse `markdown-it-py` leaking into `requirements.in` or a base-image layer |
| `tests/test_no_bytecode_litter.py` + `export PYTHONDONTWRITEBYTECODE=1` in `scripts/run_tests.sh` (rules 6c/6d/6m, issue #839) | `make test` littering the checkout with `tests/__pycache__/*.pyc` — BYTECODE COPIES of test modules that embed the suite's planted FAKE credentials (measured: `wiring.cpython-312.pyc`, `test_secret_scan.cpython-312.pyc`), the exact false-leak source #836 filed: `make secret-scan` went red re-reading a `.pyc` no commit could carry. The guard runs the REAL runner over a scratch tree whose probe IMPORTS a sibling helper (the mechanism that wrote the litter): a control run under bare `python3` DOES litter (the guard is RED on the pre-fix runner), the runner run is green, keeps the `[test] ok` trace, and leaves zero `__pycache__` under the tests dir; the seam owns the flag itself, and `make test` still reaches the suite only through the runner |
| `tests/test_branch_protection.py` + `make check-branch-protection` (Rule 1, rules 6c/6d/6m, issue #959) | Rule 1 unguarded: "never push master" was a convention and `gh api …/branches/master/protection` answered 404, so direct pushes landed (measured 2026-11-14: `e571aa3`, `4c7c555`, committer `Mr. Asimov`, not the squash identity). The REAL guard runs end to end over recorded protection payloads (the fixture seam; the live half is the real `gh` client): the correct shape (strict, `validate` + `live-smoke` contexts bare or `workflow / job`, `enforce_admins` true) passes; non-strict, a dropped context, `enforce_admins` false, and `required_status_checks: null` each refuse exit 1 naming the gap; GitHub's 404 body refuses exit 1; a malformed payload is exit 2, never a silent clean; and the wiring refuses a Makefile that lost the target, a queued-alarm step that reaches the script without `make` (rule 6m), or a protection read attempted with the default `github.token` (it cannot read protection state — the step carries the owner PAT). Applying the setting is an owner-approved act, so the guard DETECTS and the sweep reports |
| `tests/test_workflows.py` — `test_only_the_refresh_pipeline_carries_a_schedule` + the NO-agent/LLM checks in `test_qa_validate` (rule 6t, issue #1029, owner directive 2026-11-15) | scheduled LLM runs creeping back: ANY workflow but `refresh-bot.yml` regaining an `on.schedule` (the measured drift it prevents: `code-review-bot` reviewing PRs every Wednesday 06:07 and `issue-review-bot` running its weekly 41-minute model review unattended, while `issue-bot.yml` auto-started an implementer on every opened issue carrying a bot label — a bot-authored issue starting an LLM run); `make hermes-smoke` (a real Hermes call) gating `auto-merge` from qa-validate; a raw `hermes` / `hermes -z` invocation anywhere in the main CI pipeline; and the sweep alarm grading "no delivery owed" as a weekly drop in dispatch-only mode |
| `tests/test_engine_figure_alignment.py` + `check_no_duplicate_measurements` in the `data` stage (rules 5/5b/6c/6d/6m, issue #795) | engine figures drifting out of alignment: the ONE spelling map `engine_registry.ENGINE_NAME_ALIASES` is bypassed — the 49 raw captures spelling `mlx.fast` WARN `no-repo` forever against the registry's `MLX-fast (Bonsai 2)`, and a `Bonsai Oryon` (packaging of the PrismML llama.cpp fork) decision stranded the captured 34.8 t/s because the mapping lived on one model row instead of the registry (both WARNs re-measured green-to-red on the fetched tip); the suite runs the REAL `engine_registry.check_raw` offline over the shipped `data/raw` (zero decisions for aliased spellings, every remaining decision `registered`), pins every alias target to a registered repo-linked engine, and proves `apply_engine_aliases` re-homes planted spellings for EVERY model (the model's own `engine_aliases` still win; an unknown engine with the same hardware token is still refused; an alias to an UNregistered target keeps the loud WARN). A measurement `(engine, tps, date, source_post)` filed under two model ids — or a variant id (normalized prefix) sharing engine+tps+date across two posts, the copy the hardware-keyed #693 scan cannot see — FAILS `make validate` unless justified as data by `measurement_model_aliases` (#652 vehicle): planted pairs must go red, justified pairs and the shipped store (40 pairs documented as data, rule 3b additive) must go green |
| `tests/test_gh_json_fields.py` + `make check-gh-json-fields` (rules 6c/6d/6m, issues #1158/#1160) | a script asking `gh --json` for a field gh cannot answer, invisible to every gate: `scripts/ghost_run_alarm.py` (issue #1115's 0-job ghost alarm) asked `run list` for `htmlUrl`, a field gh HAS NEVER HAD, so the alarm died `Unknown JSON field: "htmlUrl"` on every read and named no ghost while `make test` stayed green — its stub gh answered any requested field. The ONE contract `scripts/gh_json_fields.py` records gh's own `Available fields` for EVERY subcommand the tree calls (`run list`, `run view`, `pr list`, `pr view`, `issue list`, `issue view`, `label list`, `secret list`, `workflow list`, `repo view` — issue #1160 closed the ~50 reads #1158 left failing only at RUN time, the exact shape that hid for the whole life of the ghost alarm), refuses an unknown field at request-BUILD time, validates a whole argv through `check_argv` (the seam the stub now calls, rule 6m), and `--scan`s BOTH read surfaces in `scripts/` through the AST naming `file:line` + the command + the field — every `gh … --json …` call AND every `gh api <path> --jq <expr>` call (a `--jq`/`-q` projection beside a `--json` field list is NOT exempt: the recorded `API_SHAPES` families AND the enforced `--json`-projection membership check are both scanned, and a fieldless `gh api` call is scanned through its own recorded shape; an argparse `--json` flag is not a gh request; a command the contract has not recorded is a finding, never a silent pass) — the `--jq` surface is refused RED on a planted path or projection: `test_a_planted_jq_path_is_refused` (#1671), `test_a_planted_json_projection_path_is_refused` (#1685), `test_identity_jq_pick_rename_is_caught` (#1721) and `test_the_api_read_surface_is_recorded`; `make lint` bundles the scan so `qa-validate`'s first gate and the fix loop run it. The suite pins EVERY recorded set against gh's transcribed answer list, drives the REAL scan green here and RED on a planted unknown field in EACH subcommand, treats an unreadable `--json` expression as a finding and a missing `scripts/` tree as exit 2 (never a silent clean), and proves the ghost stub gh refuses `htmlUrl` while answering `url`; `scripts/ghost_run_alarm.py` also checks each gh ANSWER's shape (`run list` is an array, `run view --json jobs` is `{"jobs": […]}` — measured: an answer treated as `[]` printed 50 false ghosts where the real shape check found 3) and maps a missing `gh` to the same loud `READ FAILED` exit 2, never a traceback |
| `tests/test_agent_model_chain.py` + `make agent-model-chain-check` (rules 3e/6c/6d/6h/6m, issues #1140/#1192/#1203, attended rule-3c sign-off: no rulebook rule changes, this §8 row only) | a fleet lane's model drifting from the ONE chain: the REAL seam (`scripts/agent_model_chain.py`) renders every `agents/tll-*/config.yaml` from `agents/model_chain.json` — free `primary` first, free `fallback`s in list order, the credential-less `local_fallback` tier after the free steps (issue #1192: its OWN `provider`/`base_url`, the BARE server model id, NO `key_env`), the Makefile-pinned model LAST as the paid `last_resort` (`agents/tll-architect` runs `meituan/longcat-2.5:free`, `tll-tester` runs the same chain); the chain's provider is the built-in `nous` (the Portal session, issue #1203) so a remote step carries NO `base_url`/`key_env` (adding them re-routes it to `custom` and 401s on inference — measured) — and the guard refuses a hand-edited lane config (naming the lane, the line and both spellings), a chain that lost its shape (two primaries, no fallback, no last resort, a paid step before a free one, one alias twice, two local tiers, a local tier before the free steps or after the pin, a local tier carrying `key_env` or naming the chain's remote endpoint or a provider/model id instead of a bare one), a `nous` step carrying `base_url`/`key_env`, a `last_resort` whose model or alias is not `$(HERMES_MODEL)`/`$(HERMES_ALIAS)`, a lane whose config was never rendered, and any `api_key`/`token`/`password` ASSIGNMENT in the chain or a rendered config (only `key_env` NAMES, rule 3e); the rendered `fallback_providers:` walks free → local → paid in chain order with a credential-less local entry; an unreadable or missing chain is exit 2 `UNDECIDABLE`, never a silent clean; `make agent-profile-model-render` reproduces the shipped configs byte-for-byte in a fresh tree; the wiring test refuses `make lint` losing the bundled check, `qa-validate` no longer running `make lint`, or a workflow reaching the script past the Makefile |
| `tests/test_agent_profile_provision.py` + `make agent-profile-provision` (rules 3b/3e/6d/6h/6m, issues #1142/#1192/#1203) | a fleet chain that is green in the repository and wrong on the machine that RUNS a lane: no seam copied a rendered `agents/tll-<lane>/config.yaml` into the Hermes profile home, so `~/.hermes/profiles/tll-*/config.yaml` kept the hand-materialised `provider: strata` / `qwen3.8-flash-next-q2_0` / `base_url: http://127.0.0.1:8080/v1` shape #1140 measured while `make agent-model-chain-check` exited green and `printenv | grep -c NOUS_API_KEY` printed `0`. The REAL seam (`scripts/agent_profile_provision.py`, lanes from `agent_model_chain.fleet_lanes`, bytes from `render_text`) is driven end to end against a scratch tree and a scratch profile home: the lane config lands byte-identical and the strata-FIRST spelling is gone (the local tier survives only as the credential-less `local_fallback` step, issue #1192); the config that was there is KEPT as `config.yaml.bak-<UTC>` (rule 3b, never destroyed) and the seam prints it; an absent `key_env` is a REFUSAL (exit 2 through `scripts/require_env.py`, naming `NOUS_API_KEY`, nothing written) because a keyless lane fails inside a model call instead of at a gate (rule 3e) — the credential-less local tier never makes provisioning keyless, and a `nous` chain names NO key_env (the Portal session authenticates it, issue #1203) so the pre-flight is skipped; a hand-edited lane config is refused, never installed into a live home; no provisioned file assigns a credential field and no value appears in any written file or in the seam's output; writing a profile home is never a default (no `LANE=`/`ALL=`/`PROFILE=` is a refusal), an unknown lane names the real fleet, `--dry-run` writes nothing; a NON-lane `PROFILE=<name>` MERGE replaces only `model:`/`model_aliases:`/`fallback_providers:`, keeps every other top-level block and the leading prose byte-for-byte (verified after the write), is idempotent, and `default` names the Hermes home's own config.yaml — a fleet lane via `PROFILE=` or a missing profile home is refused; the wiring test refuses a Makefile that lost the recipe or its `LANE=`/`ALL=`/`PROFILE=`/`PROFILES_HOME=` seam (the `comma`-expanded per-name `--profile` list), a `qa-validate` that no longer runs the target, a CI call that targets a real profile home instead of `$RUNNER_TEMP`, a workflow reaching the script past the Makefile (rule 6m), or the script losing its `ARCHITECTURE.md` §6 row (rule 6h); `CHECK=1` (`--check`, issue #1204) is the READ-ONLY drift report over the same targets — a stale lane (whole copy) or stale merge home (owned blocks) is NAMED exit 1, fully provisioned is `CLEAN` exit 0, missing home exit 2, nothing written and NO credential needed |
| `tests/test_agent_aux_local_sync.py` + `make agent-aux-local-sync` (rules 3b/3e/6d/6h/6m, issue #1198) | the chain's local-tier id green in the OWNED blocks but stale in the AUXILIARY ones: `custom_providers[strata]` and the `moa:` presets still naming a retired local model the box no longer serves — the sync takes the ONE chain's `local_fallback` id into both surfaces (every other block byte-for-byte, backup kept, idempotent, no credential required), refuses a chain without the tier, an ambiguous id shared with a non-local moa entry, or a multi-stale-key models map, and `--check` gates the drift (exit 1) |
| `tests/test_agent_aux_local_sync.py::test_all_profiles_skips_hidden_directories_but_explicit_hidden_name_still_refused` (rules 3b/6c/6d/6m, issue #1217) | an all-profiles host sweep that cannot run at all because a retired archive directory is enumerated as a live profile: `collect_targets()` fed `.deleted/` to the live-name regex, so `--all-profiles` refused exit 2 (`not a profile name: '.deleted'`) and no home was synced. The sweep now skips dot-directories, leaving their bytes untouched (rule 3b), while an EXPLICIT `--profile .deleted` is still refused — the guard runs the real seam on a scratch home and is RED on `origin/master` (3 failures) and green on the change (47/0). No new target or workflow: the module already runs in `make test` on PR and push |
| `tests/test_free_model_refresh.py` + `make free-model-refresh` (rules 2/3b/3e/6c/6d/6h/6m/6t, issue #1195, attended rule-3c sign-off: no rulebook rule changes, this §8 row only) | the chain's free tier rotting into a remembered list: the REAL seam (`scripts/free_model_refresh.py`) is driven end to end against a scratch tree and a REAL local HTTP server (the only stand-in is the external endpoint, rule 6m) — a new `:free` id appends as a fallback with its LIVE `context_length` and a deterministic unique alias, a retired id drops and a retired primary hands over to the first survivor, a context drift follows the read, an unchanged set writes NOTHING byte-for-byte (the healthy no-op), and the `local_fallback` tier + paid `last_resort` survive every refresh untouched; the read is recorded in `measured` + an additive `refresh_history` (rules 2/3b); an absent credential or a failed/unreachable/unparseable read is exit 2 writing nothing and naming the variable (rule 3e), a live set with NO free model is an exit 1 refusal (the free tier may not be emptied), a free id without a measured context is exit 2; `--dry-run` plans without writing; the refreshed chain passes the REAL offline chain gate (shape + pins + NAMES); `--pr-body` composes a keeper body with NO closing keyword from the chain's own last refresh record; the wiring test refuses a Makefile that lost the recipe, a `refresh-bot` that no longer runs `make free-model-refresh` + `make keeper-pr` (rule 6t: the refresh rides the ONLY scheduled pipeline's cron as a deterministic job — no model, no second cron), or any OTHER workflow reaching the script |

| `tests/hermes_home.py` + `tests/test_agent_skills.py` — the temp Hermes home teardown tests (rules 6c/6d/6m, issue #1145) | a suite that goes red on the agent's own bookkeeping: Hermes keeps writing into its home AFTER its CLI exits (measured with the 0.23.2 pin — `cache/uv/**`, `installs/<hash>` and `cache/default-plugins.rerun` → `cache/default-plugins.settled` landed 4 s after `hermes config set` had returned), so `tempfile.TemporaryDirectory`'s single-shot cleanup raced that seeding pass and `make test` died `OSError: [Errno 39] Directory not empty: '<tmp>/hermes/cache'` with every assertion in the module green (qa-validate run 44537216542, module `tests/test_agent_skills.py`). The teardown is ONE seam (`remove_hermes_home` / `temp_hermes_home`) used by every test that points Hermes at a temp home, and the guards prove BOTH halves: a home whose seeder outlives the caller is still removed, and a tree that never becomes removable raises `AssertionError` naming the path instead of returning silently — `ignore_errors=True` is exactly the laundering this row exists to refuse. The loud-failure guard is TWO halves because `TEST_RUN` passes no `--user`, so the test container runs as the image's default user (measured `uid 0`), and Linux `DAC_OVERRIDE` walks straight through a mode-`0o000` plant: the always-checked half stuck-ness no privilege can override (the tree is not there), and the permission half asserts only when the filesystem honours the plant, printing a `SKIP … uid=…` line and a positive removal assertion when it does not (measured in CI: qa-validate run 44551541279 removed the planted tree, then the guard died `FileNotFoundError` on its own `chmod` cleanup — 135 modules green, host green, container red) |
| `tests/test_ingest_refusal_ledger.py` — the four `#1148` guards + `seen_count` in `scripts/data_gap_analysis.py` (rules 3b/6c/6d/6m, issue #1148) | a refusal ledger that counts VALIDATION RUNS instead of findings: `record_ingest_refusals` appended one record per refusal per pass, so the shipped `data/refusals.json` held 3 distinct `(model, engine, reason)` findings across 92 records (`deepseek-v4-pro` ×4, `kimi-k2.7-code` ×24, `qwen-3.5-122b-a10b` ×64, measured 2026-11-19) — the finding `make data-gaps` exists to surface (#888) was buried under copies of it, and the report's total was a count of runs. The writer now keys a finding on `(stage, model, engine, reason, source_post)`: a new finding appends ONE record with `seen_count: 1`, a repeat raises `seen_count` and stamps `last_seen_utc` on the record already there while its `utc` and finding fields stay byte-identical (rule 3b — a key may only be ADDED, a counter may only GROW, no stored record is removed, which is why the 92 shipped records are NOT collapsed), and the collapse is announced (`[ingest] refusals ledger: … repeat(s) counted …`). The guards run the REAL writer through a REAL ingest round: a repeat appends nothing and reaches `seen_count == 2`; a distinct finding appends exactly one record and its second arrival grows it; a second ingest of the SAME raw round leaves every non-counter field byte-identical (`make validate` twice changes only counters — narrowed by issue #1155: a pass that declares no landing changes NOTHING); and the report's refusal total is the SUM of `seen_count`, so collapsing repeats can never SHRINK a printed total. The four guards are RED on `origin/master`'s `scripts/` (5 FAIL then `KeyError: 'seen_count'`) |
| `tests/test_smoke_search.py::test_ci_search_smoke_budget_is_realistic` + `make search-smoke` (rules 6c/6d/6m, issue #1224) | a reachability gate that reds EVERY PR because it measures the client alarm instead of the source: `_search-smoke` hardcoded `--budget 3` although `scripts/smoke_search.py`'s own docstring says 1-3s is expected to time out before any 200 (all four cpu probes ended at exactly 3.0s with `http=0` on run `44920165690`, so issue #258's majority rule correctly blocked). The budget is now ONE Makefile pin (`SEARCH_SMOKE_BUDGET ?= 20`), forwarded by the public recipe into the container and passed explicitly by both `qa-validate` and `refresh-bot`; the guard reads the real Makefile and both workflows, refuses a pin below 30s, a probe that ignores it, an unforwarded recipe, a `within 3s` step title or a pipeline that does not pass the budget, and is RED on `origin/master`'s files (`Makefile must own SEARCH_SMOKE_BUDGET`). The #258 majority and #291 outage verdicts are untouched, so a genuinely dead mirror still misses every query at 90s and fails loudly; a leg whose EVERY query misses while another leg (or a canary query from another leg, for a single-backend invocation) proved the mirror reachable in the same run is `QUERY-STARVED` (non-blocking, test red on the old script) — the gate answers "is the source reachable?", not "is every query cached?" |

| `tests/test_dispatch_guard.py` — `test_closed_issue_is_refused`, `test_merged_bound_pr_is_refused`, `test_concurrency_bound_is_one_constant`, `test_claims_overlap_refuses_active_and_allows_finished`, `test_cross_host_refusal_names_host_lane_and_comment` + `make dispatch-check` (rules 3c/6c/6d/6m, issues #1416/#1458/#1569, rule-3c review-required: the §7b bullet and this §8 row are declared on the issue) | a dispatch the rulebook never names: the planner's ONE pre-dispatch seam (`scripts/dispatch_guard.py`, `make dispatch-check ISSUE=<n>`) lived only in the Makefile, `ARCHITECTURE.md` §10 and the planner skill while `AGENTS.md` carried zero hits for `dispatch-check`/`dispatch_guard` — measured 7 concurrent `tll-implementer` lanes on one host (load 7.08, one shared container VM at 348% CPU), including a 95-min lane on #1239 already CLOSED with PR #1242 already MERGED, and #1250 stacked on #1246/#1247 becoming add/add conflicts when #1247 merged. The guard refuses FOUR classes — a CLOSED issue or one whose bound PR is already MERGED (stale target), a dispatch above the ONE ceiling constant (`ACTIVE_LANE_CEILING`, default 3), a `--claim <path>` overlapping a path another ACTIVE registry lane holds (#1458, naming the holder), and a NEWER active working-claim ANOTHER host holds on the issue thread (#1569, naming host, lane and comment id) — exit 0 allow / 1 refuse / 2 undecidable, printing the count on every verdict; the suite drives the REAL decisions and CLI over recorded fixtures (only the external `gh` call is replaced through `--from-file`/`--comments-file`, rule 6m), and the module pins the §7b bullet and this row names-only, so neither can be dropped silently |
| `tests/test_fleet_lifecycle.py` + `tests/test_fleet_host_reconcile.py` + `make fleet-host-sync-check` / `make fleet-host-reconcile` (rules 3c/6c/6d/6h/6m, issues #1209/#1483, attended rule-3c sign-off: the new §7b section, declared on the issue before implementation) | a fleet that hands work off in chat or on a PR instead of on the ISSUE: the real seam (`scripts/fleet_host_sync_check.py`) compares each host lane's `SOUL.md`, skill and `config.yaml` with `git show <fetched base>:agents/...` (never the working tree) and checks the `AGENTS.md` lifecycle markers, so a host one protocol behind, a missing profile, a dropped rulebook shape or a stale base is refused with the lane and file named — while the CI half drives that SAME seam over a scratch home, green on a synced tree and RED on a planted byte-loss, and proves the planner's "read the comments to delegate" shapes and the PR→reviewer handover survive in all eight SOULs and the planner skill. Wired through `make test`/`make lint` and a workflow call, with `ARCHITECTURE.md` rows in the same change. **And the canonical collaboration doc is the one reader-facing source of truth (issue #1841):** `test_the_canonical_collaboration_doc_covers_every_lane_and_the_board_protocol`, `test_agents_readme_points_at_the_canonical_collaboration_doc` and `test_the_collaboration_doc_keeps_cadence_distinct_from_a_timer` pin that `docs/fleet-collaboration.md` names the issue-thread board, the signed claim/dispatch/handover formats and every lane, that `agents/README.md` is only a cross-link to that canonical doc and not a second source of truth, and that the weekly pass is a cadence of work the planner performs when the owner starts the fleet — no Hermes cron in the fleet, never a cron and not a timer; the three guards are RED when the canonical doc, the pointer or the cadence-not-timer boundary is absent. **And the host reconciliation guard (issue #1483):** `tests/test_fleet_host_reconcile.py` locks the reconcile seam's new behaviours — `test_forward_host_classifies_and_write_keeps_a_backup` (forward-host direction classify with a backup-first write), `test_mixed_host_union_is_a_lossless_superset` (a mixed host's union is a lossless superset) and `test_duplicate_block_is_dropped_and_reported` (duplicate collapse) — and §7b's M:-wake duty names `make fleet-host-reconcile` as the classify/land step, so a dropped invariant or a missing wake step is refused with the lane and file named |
| `tests/test_fleet_handover_protocol.py` + `make test` (rules 3c/6c/6d/6m, issues #1232/#1251/#1260, rule-3c review-required: the §7b bullets and §8 row are declared on the issues) | a lane that waits on a test/CI gate without telling the other machine: the eight `tll-*/SOUL.md` and the planner skill must carry the status-comment rule (`While a test or CI gate runs, post a status comment on the ISSUE`), the `user@hostname` machine stamp, the doing/waiting-for/can-help-with fields and the "does not replace claim/PR/handover" boundary; a CI head that NEVER started being read as a red gate: `auto-merge-rebase` pushed bot-actor heads whose qa-validate run ended `action_required` with ZERO jobs (#1236/#1237/#1188 on 2026-11-22), so a lane either looped on green code or waited forever on an empty rollup; and a lane that posted `done`/`handover` then went quiet while unclaimed work waited (#1260: 14 open issues already had PRs, 24 had none). §7b names the while-you-wait status rule, the never-started-run recovery and the post-delivery duty — re-read the board, claim the oldest unclaimed actionable issue, or file an evidence-backed issue with a `tll-planner` handover — and this module pins the needles in AGENTS.md, all eight lane SOULs and the planner skill; and a ruled lane stopping on exactly the PRs it exists to repair: `agents/tll-pr-rebase/SOUL.md`'s habitual-conflict list must carry the GENERATED pair `OPENSPEC.md` + `ARCHITECTURE.md` §10 with its regenerate commands (`make openspec-index`, `make architecture-refresh`), so a stale generated count line is resolved by regenerating from the base revision, never hand-merged and never stopped on as a redesign (issue #1361, PR #1362; the guard is `test_pr_rebase_soul_names_the_generated_artifact_pair`). RED on the base revision (4 FAIL for the ghost run, 10 FAIL for the next-issue duty, 15 dropped needles for the status rule) before the rulebook edits |


| `tests/test_watch_monitor.py` + `make watch-monitor CHECK=1` (rules 3c/6d/6h/6j/6v/6w, issues #1266/#1282/#1312/#1284/#1376, rule-3c review-required: rule 6w and this §8 row are declared on the issues) | the fleet's comment/CI/merge detector lived only in one host's `~/.hermes/scripts`, so a rebuilt host or the other machine silently drifted and neither knew when a PR merged. The repo-owned seam (`scripts/watch_monitor.py`) emits changed `C:<comment>`, `R:<run>:<status>:<conclusion>[:<workflow>][:<pr>]`, `M:<master sha>` and the opt-in deterministic `H:<bucket>` markers from a caller-owned state file, never timestamps; the guard drives the REAL pure diff with gh-shaped payloads — a quiet tick emits nothing, a repeat comment/run is silent, a new master head emits exactly one `M:`, and a 15-minute heartbeat is stable inside a bucket and coexists with a `failure` marker. **And the `R:` marker names its PR (issue #1284):** the run rows already carry `pull_requests`, so `test_r_marker_carries_its_pull_request` resolves each changed run to its PR and appends `:<pr>`, letting a woken lane read that PR's own thread before acting; a push run carries no `pull_requests` and keeps the byte-identical shorter shape, so no recorded marker and no reader changes. RED on the base seam: the run-only marker is refused by the guard. **And a red run is FILED, not only diagnosed (issue #1376):** §6w's `R:` duty requires a concluded-`failure` run of a MAIN pipeline or a PR pipeline to be filed through `make pipeline-failure-issue` and handed to `tll-implementer` — measured, the #1371 flake reddened `validate` on every open PR and no issue was filed, because the filer's only caller is the owner-dispatched `queued-alarm` sweep and rule 6t forbids a cron. It also pins rule 6w's comment-first, fetch/pull-on-merge, skill-sync and "do not stop at diagnosis — claim the oldest unclaimed actionable issue" duties, the Makefile target, the `qa-validate` offline check and this row. **And the race guard has a FLOOR (issue #1312):** on #1310 two hosts claimed one issue 134 s apart inside a single watcher cycle — `asimov@mac` signed at 16:05:40Z, `asimov@omarchy` claimed at 16:07:54Z while PR #1311 was already in flight — and the duplicate was avoided only by a manual withdraw, because §7b's "waits and re-reads" named no minimum. §7b now names **a minimum settle window between a wake-up and a claim — 180 s**, pinned in ONE place (`watch_monitor.CLAIM_SETTLE_SECONDS`), and `make watch-monitor --check` refuses a caller asking for less than the 60 s floor, so neither the row nor the pin can be dropped silently; a `C:` wake-up is a prompt to RE-READ, never a licence to claim on the comment it just saw. RED on the base tree: the §7b needle and the seam name are both absent. **And the first-seen-post-merge PR resolution (issue #1370):** `test_r_marker_resolves_a_pr_first_seen_after_the_merge` locks that an `R:` marker whose PR is first seen AFTER the merge resolves through `resolve_branch_prs`/`inject_run_prs` bounded by `PR_RESOLVE_MAX`, so a woken lane reads the merged PR's own thread before acting |
| `tests/test_local_endpoint_probe.py` (rules 3c/6c/6d, issue #1354) | the local-tier probe's caps and refusals: a slow endpoint is capped by the timeout pin, a missing or drifted record is refused, and a stale record is reported loudly WITHOUT failing the check (report-only staleness) — locked by `test_a_slow_endpoint_is_capped_by_the_timeout_pin`, `test_a_missing_record_is_refused_and_a_drifted_record_is_refused` and `test_a_stale_record_is_reported_loudly_without_failing` |
| `tests/test_stale_claim_sweep.py` + `make stale-claim-sweep CHECK=1` (rules 3c/6c/6d/6m, issues #1610/#1626/#1635) | a stale-claim sweep that cannot tell a CONCLUDED run from a LIVE one: the shipped seam picked its bound pair from the claim TEXT alone (`is_run_bearing`), so nothing resolved `gh run view <id> --json status` or read PR state, and `#1265` §3B's rule — a still-LIVE run is EXPLICITLY exempt because "voiding it would tell a second lane to push to a branch while CI is reading it" — was approximated by the doubled grace (measured in `findings/1626.md`). The thin `gh` layer now resolves every `R:<id>` (`gh run view <id> --json status,conclusion`) and `PR #<n>` (`gh pr view <n> --json state,headRefName` plus its NEWEST run via `gh run list --branch`) the decision sees, and the suite stubs ONLY `gh` (rule 6m) to prove BOTH directions: an `in_progress`/`queued` run, or an OPEN PR whose newest run is not concluded, emits NOTHING at any age, while a CONCLUDED run, a MERGED/CLOSED PR or an OPEN PR with no run keeps the doubled 180/360 pair. The RED pin drives the SAME fixture against `origin/master`'s script, which reports the still-live claim; the module also pins the pinned pairs/floors/`Makefile ?=` overrides, the three authority limits, the `S:` marker shape, and leaves the `--check` floors and the three-refusal tuple intact |
| `tests/test_triage_skill_sync.py` (rules 3c/6c/6d, issue #1904) | the planner lane's triage-skill sync landing without its rulebook row: `agents/tll-planner/skills/tll-issue-triage/SKILL.md` must exist in the planner lane, the sync that added it must be ADDITIVE (no lane loses a skill or behaviour), and the skill must carry the authority tools and rulings — locked by `test_the_triage_skill_exists_in_the_planner_lane`, `test_the_sync_was_additive`, `test_the_triage_skill_carries_the_authority_tools_and_rulings` and `test_triage_skill_sync`; a headless leg was refused the protected `AGENTS.md` write (rule 3c), so this row is the attended landing |

| `tests/test_continuous_queue_guard.py` (rules 3c/6c/6d, issue #1258, rule-3c review-required: the §7b duty and §8 row are declared on the issue) | a lane that stops after one delivery: the 2026-11-22 board held 14 issues already carrying PRs and 24 with none, yet a lane could go quiet while work waited. §7b carries the duty (landed in `next-issue-duty-1260`'s wording: re-read the board, claim the oldest unclaimed actionable issue, or file an evidence-backed issue with a `tll-planner` handover; a `done`/`handover` followed by silence is not a delivery) and this module pins that bullet plus its own §8 row, so a later edit cannot drop the continuous-cycle rule |
| `tests/test_push_and_verify_guard.py` (rules 3c/6c/6d, issue #1589, rule-3c review-required: the §7b bullet and this §8 row are declared on the issue) | a lane proving the whole containerised suite green on the host before it pushes — the owner directive of 2026-11-23 (#1423) measured a head's local `make validate` + whole `make test` at 15–30 min inside the per-purpose Linux container, four lanes contending for one VM (load average 5.80, `Virtualization.framework` at 207% CPU, each lane at ~0% CPU in `sleep` polls), and the same class of delivery dropped from ~3 h to ~23 min once lanes ran only the fast offline checks, pushed, confirmed CI registered on the new head and reported; the full `make validate`, the whole `make test` and `make live-smoke` are CI-ONLY on `qa-validate`, and this module pins the §7b bullet plus this row names-only, so neither can be dropped silently |
| `tests/test_findings_seam.py` — `test_each_issue_resolves_to_its_own_file`, `test_the_real_cli_checks_the_per_issue_file`, `test_two_sibling_branches_touching_different_issues_do_not_collide`, `test_the_old_shared_append_point_was_the_conflict`, `test_this_repository_is_on_the_per_issue_seam` (rules 3c/6c/6d/6g, issue #1493 landed by PR #1592, rule-3c review-required: this §8 row is declared on #1602) | two sibling implementation PRs colliding on ONE tracked analysis file: every run appended its own `## <title>` section to the root `findings.md`, so any second open PR answered `CONFLICT (content): Merge conflict in findings.md`, GitHub built no merge commit and `auto-merge` refused both — measured on PR #1488, where a TEST-ONLY change took three rebase + full-validate rounds (~70 min of CI) to land, and PR #1491 was refused by the same class later that hour. The seam is now PER ISSUE (`findings/<issue>.md`, resolved through ONE order in `scripts/file_findings.py`: an explicit `--path`, then `--issue`, then the issue the branch encodes via `pr_closure.implemented_issue`, then the legacy root file), and the suite drives the REAL resolver and CLI plus a scratch repository proving two siblings touching different issues merge cleanly in BOTH orders while the OLD root append point conflicts; it also pins the tree facts (root `findings.md` untracked and gitignored, `findings/history.md` still tracked, `make findings-check` forwarding `ISSUE=`), so the guard can see the defect it prevents rather than asserting a property of a fixture; the module pins this §8 row names-only, so deleting the row turns `make test` red |
| `tests/test_wiki_rulebook.py` — `test_architect_wiki_role`, `test_wiki_maintenance`, `test_wiki_rulebook` (rules 3c/6c/6d, issue #1773, rule-3c review-required: the §7b bullet and this §8 row are declared on the issue) | the architect's wiki-freshness duty lived only in the owner's chat directive and the role mirrors while `AGENTS.md` carried no `tll-architect` / `wiki-maintenance` / `docs/archive/` row: a reader of the rulebook never learned that false documentation claims must be UPDATED, obsolete pages ARCHIVED with a dated marker, one evidence-backed issue filed per change, values never invented and generated artifacts never hand-edited, nor that a DAILY CI check and a WEEKLY host cron carry the cadence. This module pins the §7b bullet, the rule-3c declaration clause and this row at source level and refuses any dropped pre-existing §7b rule; RED on the base `AGENTS.md` (3 failures) before the additive bullet, clause and row landed |

| `tests/test_parallel_lane_rulebook.py` — `test_parallel_lane_rulebook`; sibling guards `test_parallel_implementer_lanes` (implementer SOUL/skill mirror) and `test_parallel_planner_dispatch` (planner SOUL/skill mirror) (rules 3c/6c/6d/6m, issue #1767, rule-3c sign-off granted by the owner in-thread: the §7b bullet and this §8 row are declared on that issue) | a fleet document that still describes ONE serial implementer and a planner that dispatches one lane at a time: measured, the owner directive of 2026-11-26 asked for three concurrent `tll-implementer` lanes while §7b/§8 and the lane mirrors named no parallel rule, so three sibling PRs each landed only half the contract. This row names the THREE guard tests — this module pins the §7b parallel-lane bullet and this row (RED on the base `AGENTS.md` where both are absent), `test_parallel_implementer_lanes` pins the implementer SOUL/skill mirror, and `test_parallel_planner_dispatch` pins the planner SOUL/skill mirror — so a later edit cannot silently drop any of the three halves. The §7b bullet is additive: up to 3 lanes, distinct issues, one worktree/branch/claim each, lease-checked push. |
| `tests/test_prepush_check.py` + `make prepush-check` (rules 6c/6d/6m, issue #1907, owner directive 2026-12-10) | every fast pre-push gate a separate manual invocation in whatever order the moment remembers, so a red gate is discovered only after a full CI run (measured: PR #1906's `validate` red on a single missing trailing newline, rule 6i — one local `make lint` before the push would have caught it; the #1803/#1804 class). `make prepush-check` is the ONE chained command: `lint` → findings pre-push (#1804, shape-aware — keeper/refresh branches and undecidable branches SKIPPED, a missing or malformed analysis on an implementation branch REFUSED) → `openspec-check` (6f) → `architecture-check` (6h) → `pipeline-failure-guard-check` (#802) → `owed-rows-check` (#523, report-only — its ledger-trust exit 2 is WARNED, repairing the ledger being the queued-alarm sweep's job), fail-fast with a per-step banner, wired into `qa-validate`'s `validate` job so the local and CI command are byte-identical (rule 6m). The suite pins that every gate is delegated to its ONE existing target through `$(MAKE)` (no bare host python), that the order holds, that no recipe line swallows a failure, that the shape exemption names `ci/keeper`/`ci/keeper-%`/`ci/trending-refresh-%`, that qa-validate calls the SAME command, and that the chain never runs the full suite or a test runner locally (#1423/#1589 keep those CI-only) — RED on the base tree, where the target does not exist. |
| `tests/test_vram_tier_audit.py` (rules 3c/6c/6d/6m, issue #1902, owed row #1914) | the per-VRAM-tier completeness + freshness audit (issue #1902, the owner directive of 2026-12-10) landing without its rulebook row: `scripts/validate.py::check_vram_tier_audit` (REPORT ONLY, registered in the `data` stage) must answer every tier's RAM/weight and name the stale rows, and `update_trending.render_readme`'s flag must state how many rows carry no measured `system_ram_min` — unmeasured, never invented (rule 2) — locked by `test_the_audit_check_exists_and_is_report_only`, `test_the_audit_names_every_gap_class_on_a_known_store` and `test_the_readme_flags_unmeasured_ram_floors`; a headless leg was refused the protected `AGENTS.md` write (rule 3c), so this row is the attended landing |
| `tests/test_openspec_spec_tests.py` (rules 3c/6c/6d/6f, issue #1477, owed row #1486) | the OpenSpec reference gate's active-twin diagnosis (issue #1477, surfaced by PR #1485) landing without its rulebook row: `scripts/check_openspec_test_lines.py` must resolve every `- **Test:**` cite in an ACTIVE change to a real top-level def/class/module-level assignment, and an ACTIVE change that is a twin of an ARCHIVED one must be DIAGNOSED rather than silently passed — locked by `test_an_active_twin_of_an_archived_change_is_diagnosed`, `test_the_shipped_reference_is_red`, `test_a_resolvable_reference_is_green` and `test_real_repo_references_resolve_and_the_gate_is_wired`; the issue's done-when named an EXISTING §8 row for this module, but none existed (premise stale), so this NEW row is the attended landing (rule 3c) |
| `tests/test_local_stages.py` + `tests/test_local_run.py` + `tests/test_local_report.py` (rules 6c/6d/6m, issue #1963, rule-3c review-required: this row is declared on #1963) | the host-side stage registry/runner/report landing as one chained, parallel, make-driven local pipeline (issues #1960/#1961/#1962): `dagger/local-stages.json` is a versioned, timeout-bearing, 5-stage manifest; `scripts/local_stages.py` validates it (`--check` exits 2 on an unknown stage/scope, bad phase shape or malformed JSON); `scripts/local_run.py` resolves the phases (topological, cycles refused), executes each phase concurrently under per-stage timeouts (fail-fast default), `--dry-run` prints the plan only, `--only <stage>` restricts, `--output` writes `local-report.md` (gitignored scratch), `--pr` posts the report as a PR comment — refused with `--dry-run`; all three are host-side by design (the pipelines are disabled, #1939) and are registered as `make local-check` / `make local-run` HOST-EXCEPTIONS. RED on the base tree (7 failures registry, 3 failures report), GREEN here. These guards are the only proof the runner runs the registry it was given — keep the phase plan honest (no stage without a target, no cycles, no missing needs) |
| `tests/test_local_audit_rulebook.py` (rules 3c/6c/6d, issue #1963, rule-3c review-required: the §2/§7b changes and this row are declared on #1963) | the global no-GHCR/no-registry and no-GitHub/GitLab-runner rule, the fresh-base worktree and no-duplicate-PR delivery rule, and the local-only full-`make test` requirement when no publish or remote pipeline is triggered, or the rule-3c declaration/guard row being dropped: the shipped rulebook must name every prohibition and the §8 row must name this module; RED on `origin/master` before the additive rulebook changes |
| `tests/test_no_byte_pins_on_refreshable_data.py` — `test_the_shipped_defect_shape_is_refused`, `test_structural_hashing_is_green`, `test_no_shipped_test_pins_a_refreshable_store` (rules 3b/6c/6d, issue #1925, rule-3c review-required: this row is declared on #1925) | a guard test byte-pinning a refreshable data store: `tests/test_dgx_spark_hardware_clarification_1868.py` pinned whole-file sha256 digests of `data/models.json`, `data/posts.json` and the normalised `data/measurements.json` (`EXPECTED_MODELS_DIGEST` / `EXPECTED_POSTS_DIGEST` / `EXPECTED_OTHERS_DIGEST`), so every legitimate refresh — which moves the `generated_utc` stamp, grows engagement rollups and re-serialises posts (rule 3b: counters only GROW) — reddened `validate` on an innocent PR: measured on run 48499573600 (PR #1912), `FAIL models.json unchanged` / `FAIL posts.json unchanged`, blocking the pending refresh for over 24 h. The pins are removed (value monotonicity stays with `scripts/validate.py::check_no_value_loss`), the #1868 clarification keeps its structural proof (verbatim original text, DGX-Spark tokens, sibling citation, two-row footprint, CUDA classification), and this module's AST scanner refuses any `EXPECTED_*DIGEST` 64-hex constant or `sha256()` over `ROOT/"data"` in every shipped `tests/test_*.py` — RED on the pre-fix file (4 problems), GREEN on the fixed tree (0). |

When you add a stage or fix a pipeline bug, add its row here and its test in
the same change (rule 6c).
