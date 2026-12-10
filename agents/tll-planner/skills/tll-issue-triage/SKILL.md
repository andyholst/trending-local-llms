---
name: tll-issue-triage
description: Use when triaging trending-local-llms open issues.
version: 1.0.0
author: Asimov Agent <support@docondee.com>
license: MIT
metadata:
  hermes:
    tags: [tll, trending-local-llms, issue-triage, tracker-hygiene, github-issues]
    related_skills: [github]
---

# TLL issue triage sweep

Owner-directed backlog sweep of the trending-local-llms tracker: write detailed measured evidence on every open issue, close only what the repo's own guards allow, file what is genuinely missing. Issue-side only unless the owner explicitly lifts the no-PR directive.

## When to use

- "Go over the open issues, refine/close/merge duplicates" for trending-local-llms.
- Any tracker-hygiene pass (the standing owner directive is the tracker-hygiene umbrella issue).

## Ground rules (measured, not assumed)

1. **Run the repo's own authority tools — never hand-roll their logic.**
   - `python3 scripts/owed_rows_check.py --repo <owner>/<repo>` — AUTHORITATIVE for owed rows (landed/outstanding/no-marker/problems). Hand-rolled regex matching produces FALSE verdicts (lazy-needle bugs, substring over-matching). A weak marker needle (e.g. a single common word) reports LANDED against any occurrence of that word — grep the REAL owed content before trusting a LANDED.
   - `python3 scripts/pipeline_failure_guard_check.py --repo <owner>/<repo>` — rc=0 GREEN is what matters; the diagnosed-count line drifts between runs, ignore it.
   - `make fleet-host-sync-check BASE=origin/master` — HOST-side only: fails on any host without the fleet profiles installed. Never read its failure as repo drift from a checkout.
2. **Code/store state comes from `git show origin/master:<path>`**, never the working tree.
3. **Ledger gotcha:** `data/pipeline_failures.json` rows carry `issue_number` as MIXED int and str — coerce `int()` before joining, or most rows silently "miss".
4. **A CLOSED pipeline-failure issue whose ledger row has `fix_pr: null` and no collected guard test is a repo-wide RED gate** (ruling recorded on the tracker-hygiene precedent issue, measured: closing two diagnosed run-failure issues reddened `validate` on twelve PRs within the hour). Therefore open `pipeline-run-failure` issues can NEVER be closed or merged until their rows are attributed (`make pipeline-failure-attribute` naming fix PR + guard) or drained (`log_expired`). Comment them, never close them. GitHub has no issue-merge; merging == closing.

## Procedure

1. **Gather** (batch in parallel):
   - `gh issue list --state open --limit 500 --json number,title,labels,createdAt,body,url` (all pages)
   - `gh pr list --state open` and `--state merged --limit 120 --json number,closingIssuesReferences` (0 open PRs means duplicate handling is unconstrained by in-flight PRs)
   - `git fetch origin master`; `git show origin/master:` for the ledger, `data/models.json`, `README.md`, relevant `scripts/*.py` and `AGENTS.md`
2. **Classify** the open set:
   - pipeline-failure issues (body carries the `pipeline-run-failure` marker) → ledger join → failure class by `targets` (index-drift / archive-check / image-build / search-smoke / live-smoke / guard-self / sweep-alarm / implement-verdict / unit-test / merge-stale-head).
   - owed-row issues (body carries the owed-row marker) → run `owed_rows_check.py`, take its verdict verbatim.
   - ruling items (Done-when says "a reviewer rules" / "owner rules") → read comments; if a ruling landed, close citing it (date + host).
   - superseded filings → close citing the later CLOSED/COMPLETED issues that replaced them.
   - host-forward notes → grep the clause in the `origin/master` agents tree; close if landed.
   - owner-pending items (data rulings, credential actions, removal rulings) → keep open, restate the decision crisply.
3. **Comment every issue** with a detailed measured block (templates below). Close = evidence comment FIRST, then `gh issue close <n> --reason completed|not-planned`.
4. **File missing issues** (search for duplicates before filing): batch attribution of unattributed ledger rows; quant-level store refactor; VRAM-tier freshness audit; wiki lane. Each carries a `tech-debt-signature` dedup marker.
5. **Verify after**: guard still rc=0; count the board before/after; owed-rows problems count unchanged (you closed no ledger issues).

## Comment templates

**Pipeline-failure issue:** failure class + run id + ledger state (`fix_pr: null`, `guard: false`) + why it stays OPEN (the closure ruling + the red-gate measurement) + class repairs landed since filing + legitimate close path (`pipeline-failure-attribute` or `log_expired`) + link to the batch-attribution issue.

**Owed-row issue (OUTSTANDING):** measured needle + section + `owed_rows_check` counts + the rule-3c blocker (AGENTS.md is protected; landing a §8 row is human sign-off) + batch context.

**Close (landed/superseded/ruled):** the measurement that voids the premise (tool output line, commit sha, ruling comment with date+host), cross-links, and the reason code.

## Pitfalls

- `owed_rows_check.py` takes ~90s; the PF guard ~25s. Run both before deciding closures.
- A malformed marker (a declared section that no longer exists) makes the whole ledger exit FAILED (problems=1) — flag it, never ignore it.
- Never close an issue to "merge" duplicates if it carries a ledger row — file the batch-attribution issue instead.
- The owner directive may forbid PR/code changes: issue comments, closes and new issues only.

