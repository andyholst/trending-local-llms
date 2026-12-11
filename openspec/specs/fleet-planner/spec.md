# fleet-planner Specification

## Purpose
On 2026-11-28 the owner set a standing directive for `tll-planner`: keep the monitor loop running for ever — watch main and every open PR, route a RED one, merge a GREEN one through the gate, then implement the next issue. The authoritative text was written into the host `tll-planner` profile…

## Requirements

# Capability spec: fleet-planner

### Requirement: the in-tree planner mirrors carry the perpetual-loop directive

The canonical in-tree mirrors of `tll-planner` SHALL carry the owner's 2026-11-28 standing directive: the loop is perpetual (only the owner stops it, never `LOOP_COMPLETE` on a quiet board), a RED PR is routed by verifying `validate` + `live-smoke` + closure + guard at the exact head and checking for another planner's live claim, a GREEN PR is merged only through the `qa-validate` gate after `make pr-message-check PR=<n>` rc=0, and the next issue is implemented by dispatching `tll-implementer` → reviewer → tester → gate. Neither mirror may introduce a Hermes cron or a GitHub Actions `schedule:`.

#### Scenario: the SOUL mirror carries all four points

- **Given** the untouched base `3b7d6acd0f7068452817477c7d4ca04ba219baaa`, where `agents/tll-planner/SOUL.md` has no perpetual-loop section
- **When** `tests/test_perpetual_loop_mirrors.py` reads the real SOUL mirror
- **Then** it fails on the missing section, and after the rule-3c-authorized edit it passes with "Never stop the loop", "merge green", "implement next", and "NOT a Hermes cron"
- **Test:** tests/test_perpetual_loop_mirrors.py::test_soul_carries_all_four_points

#### Scenario: the skill mirror carries the operational rule

- **Given** the in-tree `agents/tll-planner/skills/tll-planner/SKILL.md`
- **When** the real-file guard reads it
- **Then** it carries the RED gate set, the live-claim check, `qa-validate` auto-merge with read-back, the oldest-unclaimed next-issue dispatch, and an explicit no-cron/no-schedule boundary
- **Test:** tests/test_perpetual_loop_mirrors.py::test_skill_carries_the_operational_rule

#### Scenario: the guard runs in the one test runner

- **Given** `scripts/run_tests.sh` discovers `tests/test_*.py`
- **When** the guard's runner-discovery check executes
- **Then** the module is listed, its `main()` calls every test, and it exits non-zero on failure
- **Test:** tests/test_perpetual_loop_mirrors.py::test_the_guard_is_discovered_by_the_one_runner
