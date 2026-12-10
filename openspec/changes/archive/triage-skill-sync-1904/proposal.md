# Sync the issue-triage procedure into the planner lane

Issue: #1904
PR: #1908
**Capability:** `triage-skill` (new — the repo's mirror of the operator's issue-triage procedure)

## Why

The owner-directed tracker-hygiene sweep of 2026-12-10 (118 → 107 open issues, 15
closed, 103 commented, guard GREEN) produced a reusable triage procedure — the two
authority tools, the #1256 closure ruling, the batch-attribution path — that lived
ONLY in the operator's agent skill store. Measured at the fetched base
`f6a10eff5fff1358812d2ff5c57be86b2b232043`: 0 references to a triage procedure in
the `agents/` tree (33 files) or in AGENTS.md, so a rebuilt host or a second machine
silently loses the procedure and a sweep would be re-derived by hand again
(issue #1904, tech-debt).

## What Changes

- ADD `agents/tll-planner/skills/tll-issue-triage/SKILL.md` — the procedure synced
  verbatim from issue #1904 at the home the issue proposes (the planner owns board
  hygiene). ADDITIVE (rule 3b): nothing removed; the planner's own lane skill is
  untouched beside it.
- ADD `tests/test_triage_skill_sync.py` — the mirror guard in the
  `tests/test_parallel_lane_rulebook.py` shape: skill existence + frontmatter name,
  the additive half, and the Done-when needles (the two authority-tool names, the
  #1256 closure ruling, the #1900 batch-attribution path). RED on the base revision,
  GREEN on this change.
- ADD `findings/1904.md` — the owed AGENTS.md §8 row for the guard, declared with the
  registered owed-row marker (rule 3c: AGENTS.md is protected in a headless leg);
  `make file-findings ISSUE=1904` files the tracker issue once the fix loop is green
  (rule 6g).
- UPDATE `ARCHITECTURE.md` §7 — one quick-pointer line naming the new guard
  (rule 6h).

## Impact

- The planner lane gains a second skill directory. `scripts/agent_profile_provision.py`
  copies lane `skills/**` additively (`dirs_exist_ok=True`), so provisioning rides
  along; `scripts/fleet_host_sync_check.py` compares only `SOUL.md` +
  `skills/<lane>/SKILL.md` per lane, so host parity is unaffected.
- `scripts/check_agent_skills.py`'s marker scan covers `agents/*/skills/*/SKILL.md`;
  the synced skill carries no registered markers (measured: no `<!--` in the text),
  so the scan stays clean.
- The owed §8 row stays OUTSTANDING until a human signs off (rule 3c — the same shape
  as the rows blocked on #1591): declared via the marker + a `- [~]` blocked task box,
  never a bare `- [ ]` a task checker would refuse.

## Not covered

- Writing the AGENTS.md §8 row itself (rule 3c human sign-off — owed via the marker).
- Landing the #1900 batch attribution of the unattributed ledger rows (separate issue,
  separate lane).
- Any change to the host profile store (`~/.hermes/profiles`) — the in-tree `agents/`
  mirror is repo-authoritative.
- Any new make target, pipeline job, cron or schedule (rule 6t: none added; the guard
  rides the existing `scripts/run_tests.sh` glob into `make test`).
