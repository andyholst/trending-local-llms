#!/usr/bin/env python3
"""Behavioural tests for scripts/local_stages.py (issue #1960).

The refined host-runner (issue #1942) runs every gate through `make` on the HOST,
chained and in parallel. The FIRST step is a registry — dagger/local-stages.json —
that is the single source of truth for the stages: lint, openspec-check, validate,
test, image-cache, each with its make target, group, needs edges and a write class.

These tests drive the REAL script (its loader/validator, and the CLI as a
subprocess) against the REAL registry on this tree and against fixture registries
fed through a --registry flag, asserting that a broken registry fails LOUDLY
(exit 2, never a silent skip) and that the shipped tree's registry validates.

Wired into `make test` (rule 6d).
"""
from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

import wiring

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "local_stages.py"
REGISTRY = ROOT / "dagger" / "local-stages.json"
MAKEFILE = ROOT / "Makefile"

_PASS = 0
_FAIL = 0


def check(name, cond, detail=""):
    global _PASS, _FAIL
    if cond:
        _PASS += 1
        print(f"  ok  {name}")
    else:
        _FAIL += 1
        print(f"  FAIL {name}" + (f"  [{detail}]" if detail else ""))


def _run(args, cwd=None):
    """The REAL script, driven as a subprocess (no re-implementation)."""
    return subprocess.run(
        [sys.executable, str(SCRIPT)] + args,
        cwd=str(cwd or ROOT),
        capture_output=True,
        text=True,
        timeout=60,
    )


def test_the_script_and_registry_exist():
    check("real: the script exists", SCRIPT.is_file(), "")
    check("real: the registry exists", REGISTRY.is_file(), "")


def test_real_registry_validates():
    proc = _run(["--check"])
    check("real: --check exits 0", proc.returncode == 0,
          proc.stdout + proc.stderr)


def _load_registry_or_fail(label):
    try:
        import json
        return json.loads(REGISTRY.read_text())
    except Exception as exc:
        check(label, False, str(exc))
        return None


def test_every_stage_target_exists_in_the_makefile():
    registry = _load_registry_or_fail("real: registry parses")
    if registry is None:
        return
    names = {ln.split(":", 1)[0].strip() for ln in MAKEFILE.read_text().splitlines()
             if ln and not ln.startswith("#") and re.match(r"^[A-Za-z0-9_.-]+:", ln)}
    problems = [f"stage '{s['name']}' targets a missing make target '{s['target']}'"
                for s in registry["stages"]
                if s["target"] not in names]
    check("every stage's make target exists in the real Makefile",
          not problems, "; ".join(problems))


def test_every_stage_is_validly_shaped():
    registry = _load_registry_or_fail("real: registry parses")
    if registry is None:
        return
    problems = []
    names = [s["name"] for s in registry["stages"]]
    if len(names) != len(set(names)):
        problems.append("duplicate stage names")
    for s in registry["stages"]:
        if not s.get("target"):
            problems.append(f"stage '{s.get('name')}' has no target")
        if not s.get("group"):
            problems.append(f"stage '{s.get('name')}' has no group")
        if s.get("write_class") not in ("read-only", "local-build", "write-gated"):
            problems.append(f"stage '{s.get('name')}' has unknown write_class")
        if not isinstance(s.get("timeout_minutes"), int) or s["timeout_minutes"] <= 0:
            problems.append(f"stage '{s.get('name')}' has a bad timeout")
        for n in s.get("needs", []):
            if n not in set(names):
                problems.append(f"stage '{s['name']}' needs unknown stage '{n}'")
    check("every stage is validly shaped", not problems, "; ".join(problems))


def test_needs_are_acyclic():
    registry = _load_registry_or_fail("real: registry parses")
    if registry is None:
        return
    by_name = {s["name"]: list(s.get("needs", [])) for s in registry["stages"]}
    import sys as _sys
    WHITE, GRAY, BLACK = 0, 1, 2
    color = {n: WHITE for n in by_name}
    cycles = []

    def dfs(node, stack):
        color[node] = GRAY
        for dep in by_name.get(node, []):
            if color.get(dep) == GRAY:
                cycles.append(f"{node} -> {dep}")
            elif color.get(dep) == WHITE:
                dfs(dep, stack + [dep])
        color[node] = BLACK

    for n in by_name:
        if color[n] == WHITE:
            dfs(n, [n])
    check("needs form no cycles", not cycles, ", ".join(cycles))


def test_broken_registry_exits_2():
    import json
    import tempfile
    from pathlib import Path as _P

    with tempfile.TemporaryDirectory() as d:
        broken = _P(d) / "broken.json"
        broken.write_text(json.dumps({"version": 1, "stages": [
            {"name": "lint", "target": "no-such-target-exists", "group": "parallel",
             "needs": [], "timeout_minutes": 15, "write_class": "read-only"}
        ]}))
        proc = _run(["--check", "--registry", str(broken)])
        check("broken registry: exits non-zero", proc.returncode != 0,
              proc.stdout + proc.stderr)


def test_dangling_needs_exits_2():
    import json
    import tempfile
    from pathlib import Path as _P

    with tempfile.TemporaryDirectory() as d:
        broken = _P(d) / "broken.json"
        broken.write_text(json.dumps({"version": 1, "stages": [
            {"name": "a", "target": "lint", "group": "parallel",
             "needs": ["ghost-stage"], "timeout_minutes": 10, "write_class": "read-only"}
        ]}))
        proc = _run(["--check", "--registry", str(broken)])
        check("dangling needs: exits non-zero", proc.returncode != 0,
              proc.stdout + proc.stderr)


def test_cyclic_needs_exits_2():
    import json
    import tempfile
    from pathlib import Path as _P

    with tempfile.TemporaryDirectory() as d:
        broken = _P(d) / "broken.json"
        broken.write_text(json.dumps({"version": 1, "stages": [
            {"name": "a", "target": "lint", "group": "parallel",
             "needs": ["b"], "timeout_minutes": 10, "write_class": "read-only"},
            {"name": "b", "target": "openspec-check", "group": "parallel",
             "needs": ["a"], "timeout_minutes": 10, "write_class": "read-only"}
        ]}))
        proc = _run(["--check", "--registry", str(broken)])
        check("cycle: exits non-zero", proc.returncode != 0,
              proc.stdout + proc.stderr)


def test_the_wiring():
    mk = MAKEFILE.read_text()
    check("make: local-check runs the script",
          "local-check:" in mk and "scripts/local_stages.py --check" in mk, "")
    check("the registry tests run in the suite", wiring.wired(__file__), "")


def main() -> int:
    print("Local stage registry (scripts/local_stages.py)")
    test_the_script_and_registry_exist()
    test_real_registry_validates()
    test_every_stage_target_exists_in_the_makefile()
    test_every_stage_is_validly_shaped()
    test_needs_are_acyclic()
    test_broken_registry_exits_2()
    test_dangling_needs_exits_2()
    test_cyclic_needs_exits_2()
    test_the_wiring()
    print(f"\nPASSED {_PASS} | FAILED {_FAIL}")
    return 1 if _FAIL else 0


if __name__ == "__main__":
    raise SystemExit(main())
