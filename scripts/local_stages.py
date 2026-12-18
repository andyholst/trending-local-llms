#!/usr/bin/env python3
"""The local stage registry — parse, validate and report it (issue #1960).

The refined host runner (issue #1942) executes the repo's gates directly on the
HOST through `make`, chained and in parallel — no GitHub Actions. The registry —
dagger/local-stages.json — is the single source of truth for the stage set: each
stage carries its make target, its group, the stages it needs (dependencies), a
timeout and a write class.

This script answers the questions the runner asks at startup:

  parse  — load the registry (stdlib only; no PyYAML).
  validate — fail loudly (exit 2) on: a stage missing a target/group/write class,
            an unknown write class, a bad timeout, a stage whose make target does
            not exist in the live Makefile, a dangling needs edge, a duplicate
            stage name, a cycle, or an unknown schema version.
  report — print the stages as a typed summary.

Never edits a file. Never touches GitHub. Run under the host seam.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_REGISTRY = ROOT / "dagger" / "local-stages.json"
MAKEFILE = ROOT / "Makefile"

ALLOWED_WRITE_CLASSES = ("read-only", "local-build", "write-gated")


def makefile_targets() -> set[str]:
    """Target names declared in the live Makefile (not .PHONY lines)."""
    targets = set()
    for line in MAKEFILE.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        m = re.match(r"^([A-Za-z0-9_.-]+):(\s|$)", line)
        if m and m.group(1) != ".PHONY" and not line.startswith(".PHONY"):
            targets.add(m.group(1))
    return targets


def load_registry(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def validate(registry: dict, targets: set[str]) -> list[str]:
    problems: list[str] = []
    if registry.get("version") != 1:
        problems.append(f"unknown registry version {registry.get('version')!r}")
    stages = registry.get("stages")
    if not isinstance(stages, list) or not stages:
        problems.append("registry carries no stages")
        return problems

    names = [s.get("name") for s in stages]
    if len(names) != len(set(names)):
        problems.append("duplicate stage names")

    all_names = set(names)
    for s in stages:
        label = s.get("name") or "<unnamed>"
        if not isinstance(s, dict):
            problems.append(f"stage {label!r} is not a mapping")
            continue
        if not s.get("target"):
            problems.append(f"stage {label!r} has no target")
        elif s["target"] not in targets:
            problems.append(
                f"stage {label!r} targets '{s['target']}' — no such make target in the live Makefile")
        if not s.get("group"):
            problems.append(f"stage {label!r} has no group")
        if s.get("write_class") not in ALLOWED_WRITE_CLASSES:
            problems.append(f"stage {label!r} has unknown write_class {s.get('write_class')!r}")
        timeout = s.get("timeout_minutes")
        if not isinstance(timeout, int) or isinstance(timeout, bool) or timeout <= 0:
            problems.append(f"stage {label!r} has a bad timeout_minutes {timeout!r}")
        if not isinstance(s.get("needs", []), list):
            problems.append(f"stage {label!r} needs is not a list")
        for dep in s.get("needs", []) or []:
            if dep not in all_names:
                problems.append(f"stage {label!r} needs unknown stage {dep!r}")

    # Cycle check (DFS over needs)
    WHITE, GRAY, BLACK = 0, 1, 2
    color = {n: WHITE for n in all_names}

    def dfs(node: str) -> None:
        color[node] = GRAY
        for dep in next((s for s in stages if s.get("name") == node), {}).get("needs", []) or []:
            if dep not in all_names:
                continue  # dangling edges already reported
            if color.get(dep) == GRAY:
                problems.append(f"cycle: {node!r} -> {dep!r} -> ...")
                continue
            if color.get(dep) == WHITE:
                dfs(dep)
        color[node] = BLACK

    for n in all_names:
        if color[n] == WHITE:
            dfs(n)

    return problems


def report(registry: dict) -> list[str]:
    lines = ["Local stage registry (dagger/local-stages.json)"]
    lines.append("  stage            target            write-class   needs    timeout")
    for s in registry["stages"]:
        lines.append(
            f"  {s['name']:<16} {s['target']:<18} {s['write_class']:<13} "
            f"{','.join(s.get('needs', [])) or '-':<9} {s.get('timeout_minutes')}m")
    return lines


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate the local stage registry.")
    parser.add_argument("--registry", default=str(DEFAULT_REGISTRY),
                        help="registry file (default: dagger/local-stages.json)")
    parser.add_argument("--check", action="store_true", help="validate and exit 2 on any problem")
    parser.add_argument("--json", action="store_true", help="print the registry as JSON")
    args = parser.parse_args()

    path = Path(args.registry)
    if args.json:
        print(path.read_text(encoding="utf-8").strip())
        return 0

    try:
        registry = load_registry(path)
    except Exception as exc:
        print(f"[local-stages] FAIL: cannot read registry {path}: {exc}", file=sys.stderr)
        return 2

    if not args.check:
        print("\n".join(report(registry)))
        return 0

    problems = validate(registry, makefile_targets())
    if problems:
        for p in problems:
            print(f"[local-stages] FAIL: {p}", file=sys.stderr)
        return 2
    for line in report(registry):
        print(line)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
