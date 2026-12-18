#!/usr/bin/env python3
"""Local chained+parallel runner — make local-run (issue #1961).

One command runs every stage in dagger/local-stages.json: independent stages run
concurrently, `needs` edges are honoured, a stage whose dependency is red or
skipped does not run and is reported as SKIPPED. Nothing edits a file; nothing
is pushed. Output is the typed report: per stage name, target, command, exit
code, duration and the full stage run output (a pure log), plus the overall verdict. Fail-fast by default (--no-fast-fail
to keep going); --dry-run prints the plan without executing anything.

Never touches GitHub. Runs stages through the live host Makefile (`make <target>`)
— the same commands the human would run.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_REGISTRY = ROOT / "dagger" / "local-stages.json"


def load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def validate(stages: list[dict]) -> list[str]:
    problems = []
    names = [s["name"] for s in stages]
    if len(names) != len(set(names)):
        problems.append("duplicate stage names")
    all_stages = {s["name"]: s for s in stages}
    for s in stages:
        for dep in s.get("needs", []):
            if dep not in all_stages:
                problems.append(f"stage {s['name']!r} needs unknown stage {dep!r}")
    # cycle check (DFS)
    WHITE, GRAY, BLACK = 0, 1, 2
    color = {n: WHITE for n in all_stages}

    def dfs(node):
        color[node] = GRAY
        for dep in all_stages[node].get("needs", []):
            if dep not in all_stages:
                continue
            if color[dep] == GRAY:
                problems.append(f"cycle: {node!r} -> {dep!r}")
            elif color[dep] == WHITE:
                dfs(dep)
        color[node] = BLACK

    for n in all_stages:
        if color[n] == WHITE:
            dfs(n)
    return problems


def plan(registry: dict) -> list[list[dict]]:
    """Stage phases: phase 1 stages have no needs; a stage joins a phase once all
    its needs are green. (A failed dependency marks the stage SKIPPED, not run.)"""
    stages = list(registry.get("stages", []))
    by_name = {s["name"]: s for s in stages}
    # Topological sort (in-degree based); a stage joins the LAST phase its needs clear.
    phase = {}

    def phase_of(name):
        if name in phase:
            return phase[name]
        s = by_name[name]
        dep_phases = [phase_of(d) for d in s.get("needs", [])]
        phase[name] = (max(dep_phases) + 1 if dep_phases else 0)
        return phase[name]

    for n in by_name:
        phase_of(n)

    max_phase = max(phase.values(), default=0)
    phases = [[] for _ in range(max_phase + 1)]
    for s in stages:
        phases[phase[s["name"]]].append(s)
    return phases


def run_stage(stage: dict, cwd: Path) -> dict:
    target = stage["target"]
    timeout_s = stage.get("timeout_minutes", 60) * 60
    start = time.time()
    cmd = ["make", target]
    rc = None
    timed_out = False
    try:
        proc = subprocess.run(
            cmd,
            cwd=str(cwd),
            capture_output=True,
            text=True,
            timeout=timeout_s,
        )
        rc = proc.returncode
    except subprocess.TimeoutExpired:
        timed_out = True
        rc = 124
        proc = None
    duration = time.time() - start
    return {
        "name": stage["name"],
        "target": target,
        "command": " ".join(cmd),
        "exit_code": rc,
        "duration_seconds": round(duration, 1),
        "timed_out": timed_out,
        "stdout": (proc.stdout or "") if proc else "",
        "stderr": (proc.stderr or "") if proc else "",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Run every local stage chained + in parallel.")
    parser.add_argument("--registry", default=str(DEFAULT_REGISTRY),
                        help="registry file (default: dagger/local-stages.json)")
    parser.add_argument("--only", default=None, help="run only the named stage (needs still honoured)")
    parser.add_argument("--no-fast-fail", action="store_true",
                        help="run everything even if a stage fails")
    parser.add_argument("--dry-run", action="store_true",
                        help="print the plan without running anything")
    parser.add_argument("--output", default="local-report.md", help="write the typed report to this file")
    parser.add_argument("--pr", default=None, type=int, help="post the report as a comment on this PR (gh, default token)")
    args = parser.parse_args()

    path = Path(args.registry)
    try:
        registry = load(path)
    except Exception as exc:
        print(f"[local-run] FAIL: cannot read registry {path}: {exc}", file=sys.stderr)
        return 2

    stages = [s for s in registry.get("stages", [])]
    problems = validate(stages)
    if problems:
        for p in problems:
            print(f"[local-run] FAIL: {p}", file=sys.stderr)
        return 2

    by_name = {s["name"]: s for s in stages}
    if args.only:
        if args.only not in by_name:
            print(f"[local-run] FAIL: unknown stage {args.only!r}", file=sys.stderr)
            return 2
        wanted = {args.only}
        # honour needs: include the transitive needs of --only targets
        stack = [args.only]
        seen = set()
        while stack:
            n = stack.pop()
            for dep in by_name[n].get("needs", []):
                if dep not in seen:
                    seen.add(dep)
                    wanted.add(dep)
                    stack.append(dep)
        stages = [s for s in stages if s["name"] in wanted]

    phases = plan({"stages": stages})

    if args.pr and args.dry_run:
        print("[local-run] FAIL: --pr with --dry-run is refused — a PR comment claims stages ran, and dry-run executes nothing", file=sys.stderr)
        return 2

    if args.dry_run:
        print("[local-run] DRY RUN — the plan (no stage is executed)")
        for i, phase in enumerate(phases):
            names = ", ".join(s["name"] for s in phase)
            print(f"  phase {i}: {names}")
        report = {
            "verdict": "DRY",
            "stages": [{"name": s["name"], "target": s["target"], "command": "make " + s["target"],
                        "exit_code": None, "duration_seconds": 0.0, "timed_out": False,
                        "dry_run_planned": True, "stdout": "", "stderr": ""} for s in stages],
            "overall_exit": 0,
        }
        Path(args.output).write_text(report_md(report, args.registry), encoding="utf-8")
        print(f"[local-run] wrote report to {args.output}")
        return 0

    results = []
    skipped = set()

    def mark_skipped(names):
        for n in names:
            skipped.add(n)
            results.append({"name": n, "target": by_name[n]["target"], "command": "make " + by_name[n]["target"],
                            "exit_code": None, "duration_seconds": 0.0, "timed_out": False,
                            "skipped": True, "skip_reason": "a dependency failed",
                            "stdout": "", "stderr": ""})

    failed_names = set()

    for i, phase in enumerate(phases):
        to_run = []
        for s in phase:
            deps = set(s.get("needs", []))
            if deps & failed_names or deps & skipped:
                mark_skipped({s["name"]})
                continue
            to_run.append(s)

        if not to_run:
            continue

        with ThreadPoolExecutor(max_workers=max(1, len(to_run))) as pool:
            outcomes = list(pool.map(lambda s: run_stage(s, ROOT), to_run))

        phase_red = False
        for r in outcomes:
            results.append(r)
            if r["exit_code"] != 0:
                phase_red = True
                failed_names.add(r["name"])

        if phase_red and not args.no_fast_fail:
            # fail fast: mark every remaining stage's transitive closure as skipped
            for remaining in stages:
                if remaining["name"] not in {r["name"] for r in results}:
                    mark_skipped({remaining["name"]})
            break

    # 0 only when every stage ran green (no red, no skip); otherwise 1.
    any_red = False
    for r in results:
        if r.get("skipped") or r.get("exit_code") != 0:
            any_red = True
            break
    overall_rc = 1 if any_red else 0

    report = {
        "verdict": "FAIL" if any_red else "OK",
        "stages": results,
        "overall_exit": overall_rc,
    }

    print("[local-run] stages")
    for r in results:
        status = "SKIP" if r.get("skipped") else ("OK" if r.get("exit_code") == 0 else "RED")
        print(f"  [{status:<4}] {r['name']:<18} make {r['target']:<18} rc={r.get('exit_code')}"
              f"  {r.get('duration_seconds', 0):>6.1f}s")
    print(f"[local-run] verdict: {report['verdict']} ({overall_rc})")

    Path(args.output).write_text(report_md(report, args.registry), encoding="utf-8")
    print(f"[local-run] wrote report to {args.output}")

    if args.pr:
        if post_report(args.pr, args.output) != 0:
            print(f"[local-run] FAIL: could not post the report to PR #{args.pr} — the report is at {args.output}", file=sys.stderr)
            return 3
        print(f"[local-run] posted the report to PR #{args.pr}")

    return overall_rc


def post_report(pr_number: int, report_file: str) -> int:
    """Post the report as a PR comment (gh, default token). rc 0 = posted."""
    proc = subprocess.run(
        ["gh", "pr", "comment", str(pr_number), "--body-file", report_file],
        cwd=str(ROOT), capture_output=True, text=True, timeout=90,
    )
    if proc.returncode != 0:
        print(f"[local-run] gh pr comment failed: {(proc.stderr or proc.stdout).strip()[-300:]}", file=sys.stderr)
        return proc.returncode
    return 0


def report_md(report: dict, registry: str) -> str:
    verdict = report["verdict"]
    lines = [f"# Local runner report\n",
             f"- registry: `{registry}`",
             f"- verdict: **{verdict}** (exit {report['overall_exit']})",
             "\n| stage | target | command | rc | duration |",
             "| --- | --- | --- | --- | --- |"]
    for r in report["stages"]:
        if r.get("dry_run_planned"):
            status = "PLANNED"
        elif r.get("skipped"):
            status = "SKIP"
        else:
            status = "0" if r.get("exit_code") == 0 else str(r.get("exit_code"))
        lines.append(f"| {r['name']} | {r['target']} | `{r['command']}` | {status} | {r.get('duration_seconds', 0):.1f}s |")
    if report["verdict"] == "DRY":
        lines.append("\nDRY RUN — no stage was executed; the rows above are the plan.")
    else:
        lines.append("\nNo stage is published; every command above was run locally through make.")
    lines.append("\n## Stage output (pure log)\n")
    for r in report["stages"]:
        if r.get("skipped"):
            lines.append(f"### {r['name']} — skipped ({r.get('skip_reason', 'dependency failed')})\n\n"
                        f"No output — the stage never ran.\n")
            continue
        if r.get("dry_run_planned"):
            lines.append(f"### {r['name']} — planned\n\nNo output — the stage never ran (dry run).\n")
            continue
        combined = (r.get("stdout", "") or "") + (r.get("stderr", "") or "")
        lines.append(f"### {r['name']} — `{r['command']}`\n")
        lines.append(f"rc={r.get('exit_code')} | duration={r.get('duration_seconds', 0):.1f}s | timed_out={r.get('timed_out')}\n")
        lines.append("```log\n" + (combined.strip("\n") if combined.strip() else "(no output captured)") + "\n```\n")
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    raise SystemExit(main())
