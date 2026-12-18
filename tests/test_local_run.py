#!/usr/bin/env python3
"""Behavioural tests for scripts/local_run.py (issue #1961).

The local chained+parallel runner (`make local-run`) runs every stage in
dagger/local-stages.json: independent stages concurrently, `needs` edges honoured,
fail-fast by default. These tests drive the REAL script (never a re-implementation)
against the REAL registry and against fixture registries — cheap and hermetic, no
real stage is executed except a deliberately-broken fixture that fails fast.

Wired into `make test` (rule 6d).
"""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

import wiring

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "local_run.py"
REGISTRY = ROOT / "dagger" / "local-stages.json"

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
    return subprocess.run(
        [sys.executable, str(SCRIPT)] + args,
        cwd=str(cwd or ROOT),
        capture_output=True,
        text=True,
        timeout=120,
    )


def test_the_script_exists():
    check("real: the script exists", SCRIPT.is_file(), "")


def test_dry_run_is_green():
    proc = _run(["--dry-run"])
    check("dry-run exits 0", proc.returncode == 0, proc.stdout + proc.stderr)
    check("dry-run prints the plan", "phase 0" in proc.stdout or "DRY RUN" in proc.stdout,
          proc.stdout[-600:])


def test_broken_registry_exits_2():
    proc = _run(["--registry", str(ROOT / "dagger" / "no-such-registry.json")])
    check("missing registry: exits 2", proc.returncode == 2, proc.stderr)


def test_unknown_only_stage_exits_2():
    proc = _run(["--dry-run", "--only", "ghost-stage"])
    check("unknown --only stage: exits 2", proc.returncode == 2, proc.stdout + proc.stderr)


def test_only_honours_transitive_needs():
    proc = _run(["--dry-run", "--only", "test"])
    check("--only test: exits 0", proc.returncode == 0, proc.stdout + proc.stderr)
    check("--only test: plan carries image-cache + test",
          "image-cache" in proc.stdout and "test" in proc.stdout, proc.stdout[-600:])


def test_only_lint_is_single_stage_plan():
    proc = _run(["--dry-run", "--only", "lint"])
    check("--only lint: exits 0", proc.returncode == 0, proc.stdout + proc.stderr)
    check("--only lint: plan carries lint only",
          "lint" in proc.stdout and "validate" not in proc.stdout and "test" not in proc.stdout,
          proc.stdout[-600:])


def test_broken_fixture_fails_fast():
    """A deliberately broken stage must red, and its dependent must report SKIP —
    fail-fast means the dependency is never attempted."""
    with tempfile.TemporaryDirectory() as d:
        fixture = Path(d) / "broken.json"
        fixture.write_text(json.dumps({
            "version": 1,
            "stages": [
                {"name": "lint-broken", "target": "no-such-target-exists",
                 "group": "parallel", "needs": [], "timeout_minutes": 5,
                 "write_class": "read-only"},
                {"name": "dependent", "target": "lint",
                 "group": "parallel", "needs": ["lint-broken"], "timeout_minutes": 5,
                 "write_class": "read-only"},
            ],
        }))
        proc = _run(["--registry", str(fixture)])
        check("broken stage: exits 1", proc.returncode == 1, proc.stdout + proc.stderr)
        check("broken stage: red reported", "lint-broken" in proc.stdout,
              proc.stdout[-800:])
        check("broken stage: dependent reported SKIP", "SKIP" in proc.stdout and "dependent" in proc.stdout,
              proc.stdout[-800:])


def test_the_wiring():
    mk = (ROOT / "Makefile").read_text()
    check("make: local-run runs the script",
          "local-run:" in mk and "scripts/local_run.py" in mk, "")
    check("the runner tests run in the suite", wiring.wired(__file__), "")


def main() -> int:
    print("Local chained+parallel runner (scripts/local_run.py)")
    test_the_script_exists()
    test_dry_run_is_green()
    test_broken_registry_exits_2()
    test_unknown_only_stage_exits_2()
    test_only_honours_transitive_needs()
    test_only_lint_is_single_stage_plan()
    test_broken_fixture_fails_fast()
    test_the_wiring()
    print(f"\nPASSED {_PASS} | FAILED {_FAIL}")
    return 1 if _FAIL else 0


if __name__ == "__main__":
    raise SystemExit(main())
