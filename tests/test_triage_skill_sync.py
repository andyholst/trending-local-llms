#!/usr/bin/env python3
"""The issue-triage procedure lives in the repo as a planner lane skill (issue #1904).

The owner-directed tracker-hygiene sweep of 2026-12-10 produced a reusable triage
procedure that lived ONLY in the operator's agent skill store. Issue #1904 (tech-debt)
directs that it be synced ADDITIVELY (rule 3b) into the repo at the home the issue
proposes — `agents/tll-planner/skills/tll-issue-triage/SKILL.md` — because the planner
owns board hygiene, and a rebuilt host or a second machine must not silently lose it.

This module is the mirror guard in the `tests/test_parallel_lane_rulebook.py` shape:
it pins that the skill exists at that home with a matching frontmatter name, that the
sync stayed additive (the planner's own lane skill is untouched beside it), and that
the synced text still carries every needle issue #1904's Done-when names — the two
authority tool names (`scripts/owed_rows_check.py`,
`scripts/pipeline_failure_guard_check.py`), the #1256 closure ruling (`fix_pr: null`
and the `repo-wide RED gate` it produces), and the #1900 batch-attribution path
(`pipeline-failure-attribute` / `batch-attribution`).

It is RED on the base revision (the skill file does not exist there — measured with
`git show origin/master:agents/tll-planner/skills/tll-issue-triage/SKILL.md`, which
fails) and GREEN on this change. `scripts/run_tests.sh` globs it into `make test`;
the owed AGENTS.md §8 row for this guard is declared in `findings/1904.md` (rule 3c).
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKILL_REL = "agents/tll-planner/skills/tll-issue-triage/SKILL.md"
SKILL = ROOT / SKILL_REL
PLANNER_SKILL_REL = "agents/tll-planner/skills/tll-planner/SKILL.md"
PLANNER_SKILL = ROOT / PLANNER_SKILL_REL

#: The needles issue #1904's Done-when item 3 names: the two authority-tool names,
#: the #1256 closure ruling, the #1900 batch-attribution path.
SKILL_NEEDLES = (
    "scripts/owed_rows_check.py",
    "scripts/pipeline_failure_guard_check.py",
    "fix_pr: null",
    "repo-wide RED gate",
    "pipeline-failure-attribute",
    "batch-attribution",
)


def _skill_text() -> str:
    assert SKILL.is_file(), (
        f"{SKILL_REL} is missing — the issue-triage procedure left the repo "
        "(issue #1904): a tracker-hygiene sweep would be re-derived by hand again"
    )
    return SKILL.read_text(encoding="utf-8")


def test_the_triage_skill_exists_in_the_planner_lane() -> None:
    """The skill exists at the issue's proposed home with a matching frontmatter name."""
    text = _skill_text()
    assert text.startswith("---\n"), "the synced skill lost its frontmatter"
    front = text.split("---", 2)[1]
    assert "name: tll-issue-triage" in front, (
        "the synced skill's frontmatter name no longer matches tll-issue-triage"
    )


def test_the_sync_was_additive() -> None:
    """Rule 3b: the planner's own lane skill is untouched beside the new one."""
    assert PLANNER_SKILL.is_file(), (
        f"{PLANNER_SKILL_REL} disappeared — the sync was NOT additive (rule 3b)"
    )


def test_the_triage_skill_carries_the_authority_tools_and_rulings() -> None:
    """Every needle issue #1904's Done-when names occurs in the synced text."""
    text = _skill_text()
    for needle in SKILL_NEEDLES:
        assert needle in text, (
            f"the synced triage skill dropped {needle!r} — the procedure no longer "
            "carries the authority it was synced to preserve (issue #1904)"
        )


def test_triage_skill_sync() -> None:
    """The named guard: existence + additive sync + every Done-when needle carried."""
    test_the_triage_skill_exists_in_the_planner_lane()
    test_the_sync_was_additive()
    test_the_triage_skill_carries_the_authority_tools_and_rulings()


def main() -> int:
    failed = 0
    for fn in (
        test_triage_skill_sync,
        test_the_triage_skill_exists_in_the_planner_lane,
        test_the_sync_was_additive,
        test_the_triage_skill_carries_the_authority_tools_and_rulings,
    ):
        try:
            fn()
        except AssertionError as exc:
            print(f"FAIL {fn.__name__}: {exc}")
            failed += 1
        else:
            print(f"ok   {fn.__name__}")
    if failed:
        print(f"FAIL {failed}")
        return 1
    print("ok")
    return 0


if __name__ == "__main__":
    sys.exit(main())
