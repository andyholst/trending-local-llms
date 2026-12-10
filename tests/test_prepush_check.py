#!/usr/bin/env python3
"""The ONE pre-push chain exists, names every fast gate, and CI runs it (issue #1907).

Owner directive 2026-12-10: "the standard make file command should run all these steps
locally through one chained command so you get notified in time being doing a pr push to
remote." Before it, every fast gate was a separate manual invocation in whatever order the
moment remembered — measured: PR #1906's validate went red in CI on a single missing
trailing newline (rule 6i) that one local `make lint` before the push would have caught.
`make prepush-check` is the chain: lint → findings pre-push (#1804) → openspec-check (6f)
→ architecture-check (6h) → pipeline-failure-guard-check (#802) → owed-rows-check (#523,
report-only), fail-fast with a per-step banner. The full suite + live smoke stay CI-only
(owner directive 2026-11-23, #1423/#1589), and the findings step mirrors the CI gate's
shape exemption for keeper/refresh branches (rule 6e).

These checks are structural — they parse the Makefile recipe and the workflow — so they
are RED on the base tree, where the target does not exist (rule 6c).

Run:  python3 tests/test_prepush_check.py   or   make test
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MAKEFILE = ROOT / "Makefile"
WORKFLOW = ROOT / ".github" / "workflows" / "qa-validate.yml"

GATES_IN_ORDER = [
    "lint",
    "findings-check-for-pr PREPUSH=1",
    "openspec-check",
    "architecture-check",
    "pipeline-failure-guard-check",
    "owed-rows-check",
]

_PASS = 0
_FAIL = 0


def check(name, cond, detail: object = ""):
    global _PASS, _FAIL
    if cond:
        _PASS += 1
        print(f"  ok   {name}")
    else:
        _FAIL += 1
        print(f"  FAIL {name}: {detail}")


def recipe_text() -> str:
    """The `prepush-check:` recipe block: recipe lines plus the interleaved makefile
    conditionals, stopping at the next target/comment/blank boundary."""
    lines = MAKEFILE.read_text(encoding="utf-8").splitlines()
    start = None
    for i, line in enumerate(lines):
        if line.startswith("prepush-check:"):
            start = i
            break
    if start is None:
        return ""
    block = [lines[start]]
    for line in lines[start + 1:]:
        if line.startswith("\t") or line.startswith("ifeq") or line == "else" or line == "endif":
            block.append(line)
        elif line.strip() == "":
            break
        else:
            break
    return "\n".join(block)


def test_the_chain_names_every_required_gate_in_order():
    """Scenario: a green chain on an implementation branch (spec req 1)."""
    recipe = recipe_text()
    check("the prepush-check target exists", recipe != "", "no `prepush-check:` target in the Makefile")
    positions = []
    for gate in GATES_IN_ORDER:
        needle = f"$(MAKE) --no-print-directory {gate}"
        positions.append(recipe.find(needle))
    check("every fast gate is delegated to its ONE existing target",
          all(p >= 0 for p in positions),
          f"missing delegation: {[g for g, p in zip(GATES_IN_ORDER, positions) if p < 0]}")
    ordered = [p for p in positions if p >= 0]
    check("the gates run in order (lint first, owed-rows report last)",
          ordered == sorted(ordered) and positions[0] >= 0 and positions[-1] >= 0,
          f"gate order broken: {positions}")


def test_the_chain_fails_fast_and_banners_every_step():
    """Scenario: a red gate stops the chain (spec req 1)."""
    recipe = recipe_text()
    banners = re.findall(r"\[prepush\] (\d)/6", recipe)
    check("every step carries its per-step banner", set(banners) == {"1", "2", "3", "4", "5", "6"},
          f"banners found: {banners}")
    recipe_lines = [l for l in recipe.splitlines() if l.startswith("\t")]
    check("no recipe line swallows a failure (`-` prefix)",
          all(not l.lstrip("\t").startswith("-") for l in recipe_lines),
          "a `-`-prefixed line would let make continue past a red gate")
    check("every gate is reached through $(MAKE), never a bare host python",
          all("$(MAKE)" in l or l.lstrip("\t").startswith(("@echo", "@rc=", "echo ", "if ", "elif ", "fi", "ifeq", "else", "endif"))
              for l in recipe.splitlines()[1:] if l.strip()),
          "a bare command in the recipe would diverge from the ONE target (rule 6m)")
    check("the owed-rows step WARNs on the ledger-trust exit 2 instead of gating the push",
          "6/6 owed-row ledger WARN" in recipe,
          "a pre-existing malformed ledger item (queued-alarm's repair job) would red every push")


def test_the_findings_step_is_shape_exempt_for_keeper_and_refresh_branches():
    """Scenario: a keeper or refresh branch skips the findings step (spec req 2)."""
    makefile = MAKEFILE.read_text(encoding="utf-8")
    check("the exemption filter names the keeper and refresh shapes",
          re.search(r"PREPUSH_EXEMPT := \$\(filter ci/keeper ci/keeper-% ci/trending-refresh-%", makefile)
          is not None,
          "PREPUSH_EXEMPT does not filter ci/keeper, ci/keeper-% and ci/trending-refresh-%")
    recipe = recipe_text()
    check("the findings step runs only when the branch is NOT exempt",
          "ifeq ($(PREPUSH_EXEMPT),)" in recipe and "SKIPPED" in recipe,
          "the findings step is not gated on the shape exemption")


def test_the_findings_step_resolves_its_issue_from_the_branch():
    """Scenario: an implementation branch resolves its issue from the branch (spec req 2)."""
    recipe = recipe_text()
    check("the findings step delegates to the #1804 pre-push seam",
          "findings-check-for-pr PREPUSH=1" in recipe,
          "the chain does not run the sanctioned PREPUSH=1 seam")
    check("the chain never hardcodes an ISSUE (resolution is #1804's job)",
          "ISSUE=" not in recipe,
          "a hardcoded ISSUE= would defeat the branch resolution")


def test_qa_validate_calls_the_same_command():
    """Scenario: qa-validate calls the chain (spec req 3, rule 6m)."""
    if not WORKFLOW.is_file():
        check("qa-validate.yml exists", False, str(WORKFLOW))
        return
    lines = WORKFLOW.read_text(encoding="utf-8").splitlines()
    start = None
    for i, line in enumerate(lines):
        if re.match(r"^  validate:\s*$", line):
            start = i
            break
    check("the validate job exists", start is not None, "no `validate:` job in qa-validate.yml")
    if start is None:
        return
    found = False
    for line in lines[start + 1:]:
        if re.match(r"^  [A-Za-z][\w-]*:\s*$", line):
            break  # the next job — the validate job's steps end here
        if "run: make prepush-check" in line:
            found = True
            break
    check("a validate-job step runs `make prepush-check`", found,
          "qa-validate does not call the chain — local and CI would diverge (rule 6m)")


def test_the_chain_never_runs_the_full_suite_locally():
    """Scenario: the chain never runs the full suite locally (spec req 4, #1423/#1589)."""
    recipe = recipe_text()
    bad = re.findall(r"\$\(MAKE\)[^\n]*\btest\b(?![-_a-z])", recipe)
    check("no full-suite or test-runner invocation in the recipe",
          not bad and "pytest" not in recipe and "run_tests.sh" not in recipe,
          f"found: {bad}")


def main() -> int:
    tests = [
        test_the_chain_names_every_required_gate_in_order,
        test_the_chain_fails_fast_and_banners_every_step,
        test_the_findings_step_is_shape_exempt_for_keeper_and_refresh_branches,
        test_the_findings_step_resolves_its_issue_from_the_branch,
        test_qa_validate_calls_the_same_command,
        test_the_chain_never_runs_the_full_suite_locally,
    ]
    for t in tests:
        print(f"[{t.__name__}]")
        t()
    print(f"\nPASSED {_PASS} | FAILED {_FAIL}")
    return 1 if _FAIL else 0


if __name__ == "__main__":
    raise SystemExit(main())
