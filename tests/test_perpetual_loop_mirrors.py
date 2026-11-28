#!/usr/bin/env python3
"""The in-tree tll-planner mirrors carry the owner's 2026-11-28 perpetual-loop directive (issue #1876).

The owner directed that the loop is PERPETUAL: monitor CI at the exact head, route a
RED PR, merge a GREEN one through the qa-validate gate, then implement the next issue
through dispatch. The authoritative wording lives in the host `tll-planner` profile;
this guard reads the canonical in-tree mirrors and fails when the directive is absent:
`agents/tll-planner/SOUL.md` (all four points) and
`agents/tll-planner/skills/tll-planner/SKILL.md` (the operational rule).

Every assertion below reads the REAL files from the repository — no fixture, no copy,
no mock (rule 6m). Deleting the section or any of its clauses reds this module.
"""
from __future__ import annotations

import ast
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SOUL = ROOT / "agents" / "tll-planner" / "SOUL.md"
SKILL = ROOT / "agents" / "tll-planner" / "skills" / "tll-planner" / "SKILL.md"
RUNNER = ROOT / "scripts" / "run_tests.sh"

_PASS = 0
_FAIL = 0


def check(name: str, cond: bool, detail: object = "") -> None:
    global _PASS, _FAIL
    if cond:
        _PASS += 1
        print(f"  ok  {name}")
    else:
        _FAIL += 1
        print(f"  FAIL {name}" + (f"  [{detail}]" if detail else ""))


HEADING = "## Perpetual loop: monitor CI → route red → merge green → implement next (owner directive 2026-11-28)"

# SOUL.md — the four points of the owner directive, one needle per clause.
SOUL_CLAUSES = (
    ("Never stop the loop", "point 1: never stop"),
    ("LOOP_COMPLETE", "point 1: no LOOP_COMPLETE on a quiet board"),
    ("re-fetch `origin/master`", "point 1: fresh fetch every tick"),
    ("NOT a Hermes cron", "point 1: not a Hermes cron"),
    ("NOT a\n  GitHub Actions `schedule:`", "point 1: not a GitHub Actions schedule"),
    ("Monitor CI at the exact head", "point 2: exact-head monitor"),
    ("validate + live-smoke + closure + guard", "point 2: four gates at that head"),
    ("newest issue comments", "point 2: read newest comments for a live claim"),
    ("dispatch the right lane", "point 2: dispatch the right lane"),
    ("Never merge a red PR", "point 2: never merge red"),
    ("via the gate, never by hand", "point 3: green merges via the gate"),
    ("make pr-message-check PR=<n>` rc=0", "point 3: pr-message-check rc=0"),
    ("qa-validate` auto-merge", "point 3: let the gate auto-merge"),
    ("read-back", "point 3: verify merge + closure by read-back"),
    ("gate defect", "point 3: a non-auto-merge is a defect to file"),
    ("via dispatch, never by hand", "point 4: next issue via dispatch"),
    ("oldest unclaimed", "point 4: oldest unclaimed actionable enhancement"),
    ("`tll-implementer`", "point 4: implementer is the only writer"),
    ("reviewer → tester → gate", "point 4: the dispatch chain"),
    ("does not open a branch, push, or write the\n  tree", "point 4: planner never writes tree"),
    ("Rule-3c", "point 4: rule-3c protected writes owner-gated"),
    ("rule-3b", "point 4: rule-3b rulings owner-gated"),
)

# SKILL.md — the operational rule: RED route / GREEN gate-merge / next-issue dispatch / no cron.
SKILL_CLAUSES = (
    ("RED PR", "operational: RED route"),
    ("validate + live-smoke + closure + guard", "operational: four gates at the exact head"),
    ("newest issue comments", "operational: another planner's live claim"),
    ("dispatch the right lane", "operational: dispatch the right lane"),
    ("never merge red", "operational: never merge red"),
    ("make pr-message-check PR=<n>` rc=0", "operational: pr-message-check rc=0"),
    ("qa-validate` auto-merge", "operational: gate auto-merge"),
    ("read-back", "operational: verify merge + closure"),
    ("gate defect", "operational: non-auto-merge is a defect to file, not a hand-merge"),
    ("oldest unclaimed", "operational: next issue is the oldest unclaimed actionable one"),
    ("tll-implementer", "operational: dispatch implementer"),
    ("reviewer → tester → gate", "operational: dispatch chain"),
    ("never writes the tree", "operational: planner never writes the tree"),
    ("no cron", "operational: no cron"),
    ("schedule", "operational: no GitHub Actions schedule"),
)


def _section(path: Path) -> str:
    text = path.read_text(encoding="utf-8")
    if HEADING not in text:
        return ""
    return text.split(HEADING, 1)[1].split("\n## ", 1)[0]


def test_soul_carries_all_four_points() -> None:
    """The in-tree SOUL mirror carries the owner's directive verbatim in one section."""
    section = _section(SOUL)
    check("soul: perpetual-loop section exists", bool(section), HEADING)
    if not section:
        return
    for needle, why in SOUL_CLAUSES:
        check(f"soul: {why}", needle in section, needle)


def test_skill_carries_the_operational_rule() -> None:
    """The in-tree skill mirror carries RED route / GREEN gate-merge / next dispatch / no cron."""
    section = _section(SKILL)
    check("skill: perpetual-loop section exists", bool(section), HEADING)
    if not section:
        return
    for needle, why in SKILL_CLAUSES:
        check(f"skill: {why}", needle in section, needle)


def test_the_guard_is_discovered_by_the_one_runner() -> None:
    """The ONE runner lists this module, and main() calls every test (issues #176/#192/#890)."""
    proc = subprocess.run(
        ["bash", str(RUNNER), "--list"], cwd=ROOT, capture_output=True, text=True, check=False
    )
    listed = [Path(line).name for line in proc.stdout.splitlines() if line.strip()]
    check("runner: --list exits 0", proc.returncode == 0, proc.stderr[:300])
    check("runner: this module is listed", Path(__file__).name in listed,
          f"missing from {len(listed)} listed modules")
    tree = ast.parse(Path(__file__).read_text(encoding="utf-8"))
    defs = [n.name for n in tree.body
            if isinstance(n, ast.FunctionDef) and n.name.startswith("test_")]
    main = next((n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "main"), None)
    check("guard: the module has a main() runner", main is not None)
    if main is None:
        return
    used = {n.id for n in ast.walk(main) if isinstance(n, ast.Name)}
    uncalled = [d for d in defs if d not in used]
    check("guard: every test_* is called from main()", not uncalled, uncalled)
    check("guard: the module exits non-zero on failure",
          "sys.exit(main())" in Path(__file__).read_text(encoding="utf-8"), "")


def main() -> int:
    print("perpetual-loop in-tree mirrors (issue #1876)")
    for fn in (
        test_soul_carries_all_four_points,
        test_skill_carries_the_operational_rule,
        test_the_guard_is_discovered_by_the_one_runner,
    ):
        print(f"-- {fn.__name__}")
        fn()
    print(f"\n{_PASS} passed, {_FAIL} failed")
    return 1 if _FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
