# Proposal: perpetual-loop-mirrors-1876

Issue: #1876
PR: #1878

## Why

On 2026-11-28 the owner set a standing directive for `tll-planner`: keep the monitor loop running for ever — watch main and every open PR, route a RED one, merge a GREEN one through the gate, then implement the next issue. The authoritative text was written into the host `tll-planner` profile (`SOUL.md` and `references/pr-triage-pitfalls.md`), but the canonical in-tree mirrors under `agents/tll-planner/` still lack it, so `fleet-host-sync-check` sees the host ahead and the fleet does not inherit the directive.

## What Changes

- Add the "Perpetual loop: monitor CI → route red → merge green → implement next (owner directive 2026-11-28)" section to `agents/tll-planner/SOUL.md` with all four points (never stop / exact-head CI route / gate-merge green / dispatch the next issue), mirroring the host source.
- Add the operational rule (RED route / GREEN gate-merge / next-issue dispatch / no cron or Actions schedule) to `agents/tll-planner/skills/tll-planner/SKILL.md` with the same section heading.
- Add `tests/test_perpetual_loop_mirrors.py`, a real-file RED-first guard reading both mirrors, discovered by the ONE runner.
- Regenerate `OPENSPEC.md`.

## Impact

Documentation/mirror change only: no data, contract, workflow, image, make target or generated README change. No cron and no GitHub Actions `schedule:` is introduced; the loop stays an owner-started session monitor. The SOUL.md half is a rule-3c protected write: if the harness refuses the headless write, that task is marked `- [~] … blocked: rule 3c human sign-off` and handed to the owner with the exact diff — the mirror is never forced green by another path.

## Not covered

- No host-profile write, no llgenie fleet change, no hand-merge, no master push, no CI dispatch.
