#!/usr/bin/env python3
"""Hermetic checks for the red-master alarm (issue #527).

A deterministic gate in qa-validate's `validate` job runs on a `push` to master as well as on
PRs, and every repair path in this repo needs a PR — `dispatch-fixbot` (refresh/data-gap branches
only), `fix-bot` (refuses non-PR), `pr-health` (sweeps open PRs), `architecture-bot` (repairs only
ARCHITECTURE.md + OPENSPEC.md). So a gate that reds master AFTER `auto-merge` has no repairer and
stays silent until a human notices (measured: run 39625708799). This locks the ALARM's decision
(scripts/master_alarm.py) with a fake `gh` on PATH (the product's own code runs), plus the
KEEPER/ALARM table that the issue's "Done when" demands — `make test` FAILS when a gate in the
validate job is on neither list:

  1. a red newest push-to-master run is reported (exit 1) naming the run URL;
  2. a green / pending / absent run is not an alarm;
  3. EVERY `make <target>` the validate job runs is on the keeper OR the alarm list — a NEW gate
     added to the validate job without landing on one of the two lists reds this suite;
  4. the workflow guards first and calls `make master-alarm`;
  5. the make target is real and passes REPO/LIMIT through;
  6. AGENTS.md carries the alarm's rule and its section-8 guard row.

Run standalone: python3 tests/test_master_alarm.py   or   make test
"""
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
from rulebook_retirement import retire_rulebook_check
sys.path.insert(0, str(ROOT / "scripts"))
import master_alarm as a  # noqa: E402

WF = ROOT / ".github" / "workflows"
_PASS = 0
_FAIL = 0


@retire_rulebook_check
def check(name: str, cond: bool, detail: str = ""):
    global _PASS, _FAIL
    if cond:
        _PASS += 1
        print(f"  ok  {name}")
    else:
        _FAIL += 1
        print(f"  FAIL {name} {detail}")


def _wf_text() -> str:
    text = (WF / "qa-validate.yml").read_text()
    return text.split("  validate:\n")[1].split("  live-smoke:\n")[0]


def _run_list_payload(runs):
    return json.dumps(runs)


def _fake_gh(runs, jobs=None):
    """A `gh` on PATH answering exactly the calls the alarm builds."""
    td = Path(tempfile.mkdtemp())
    gh = td / "gh"
    runs_json = _run_list_payload(runs)
    jobs_json = json.dumps({"jobs": jobs or []})
    gh.write_text(f"""#!/usr/bin/env bash
echo "$@" >> "{td}/calls"
args="$*"
case "$1 $2" in
  "run list") cat "{td}/runs"; exit 0 ;;
  "run view") id=$(echo "$args" | grep -oE '[0-9]+' | head -1); cat "{td}/jobsid$id"; exit 0 ;;
esac
exit 0
""")
    gh.chmod(0o755)
    (td / "runs").write_text(runs_json)
    # per-run jobs files so run view picks the right one
    for i, rj in enumerate(jobs or []):
        rid = (runs[i].get("databaseId") or 1) if i < len(runs) else 1
        (td / f"jobsid{rid}").write_text(json.dumps({"jobs": rj}))
    (td / "calls").write_text("")
    return td


def _set_path(td: Path):
    os.environ["PATH"] = f"{td}{os.pathsep}{os.environ['PATH']}"


def _green_run(rid=99):
    return {"databaseId": rid, "createdAt": "2026-11-11T00:00:00Z", "conclusion": "success",
            "status": "completed", "url": f"https://github.com/o/r/actions/runs/{rid}",
            "headBranch": "master", "displayTitle": "Merge pull request"}


def _red_run(rid=98):
    r = _green_run(rid)
    r["conclusion"] = "failure"
    return r


def test_a_red_run_is_reported():
    td = _fake_gh([_red_run()], [[{"name": "validate", "conclusion": "failure"}]])
    _set_path(td)
    rc, msg = a.verdict("o/r")
    check("alarm: a red newest push-to-master run exits 1", rc == 1, rc)
    check("alarm: the message names the run URL", "actions/runs/98" in msg, msg)
    check("alarm: the message names the failing job", "validate" in msg, msg)


def test_a_green_or_pending_or_absent_run_is_not_an_alarm():
    td = _fake_gh([_green_run()], [[{"name": "validate", "conclusion": "success"}]])
    _set_path(td)
    rc, msg = a.verdict("o/r")
    check("alarm: a green run exits 0", rc == 0, msg)

    pending = _green_run(97)
    pending["conclusion"] = None
    pending["status"] = "in_progress"
    td = _fake_gh([pending], [[{"name": "validate", "conclusion": None}]])
    _set_path(td)
    rc, msg = a.verdict("o/r")
    check("alarm: a pending run is not an alarm", rc == 0, msg)

    td = _fake_gh([])
    _set_path(td)
    rc, msg = a.verdict("o/r")
    check("alarm: no push-to-master run is not an alarm", rc == 0, msg)


def test_every_validate_gate_is_on_a_list():
    """The issue's core 'Done when': `make test` fails if a gate in validate is on neither list.

    Every `make <target>` the validate job runs must be a key of the master_alarm.GATES
    registry (a keeper or an alarm). A NEW gate added to the validate job without a registry
    entry reds this suite, so a gate can never again go red on master with no keeper and no
    alarm.
    """
    wf_text = _wf_text()
    unchecked = a.unchecked_gates(wf_text)
    check("gates: every validate-job `make` gate is on the keeper OR alarm list",
          not unchecked, f"uncovered={unchecked}")
    # Issue #1454: membership alone is not enough. The shape-aware findings gate
    # regenerates nothing, so it must be an ALARM — pin the classification too, or
    # re-registering it as a keeper with no real repairer would pass the check above
    # while leaving a red push-to-master with nobody to repair it.
    check("gates: findings-check-for-pr is alarm-backed, not a keeper (issue #1454)",
          "findings-check-for-pr" in a.ALARMED
          and "findings-check-for-pr" not in a.KEEPERS
          and a.GATES["findings-check-for-pr"][1] == "master-alarm",
          a.GATES.get("findings-check-for-pr"))
    # issue #1281 — the extractor reads a SHELL terminator and ignores PROSE. Both
    # halves were measured on PR #1242's head: the echo literal manufactured a
    # phantom `openspec-index` while the REAL `make openspec-index-check;` on the
    # same step was invisible, so a new gate could ship unregistered.
    planted = wf_text + "\n      - name: planted\n        run: make brand-new-gate;\n"
    planted_gates = a.validate_gates_from_trees(planted)
    check("gates: a `make X;` gate is extracted (issue #1281)",
          "brand-new-gate" in planted_gates, planted_gates)
    check("gates: a planted `make X;` is uncovered until GATES names it (issue #1281)",
          "brand-new-gate" in a.unchecked_gates(planted), a.unchecked_gates(planted))
    prose = ("\n      - name: prose\n        run: |\n"
             "          echo \"[merge-tree-index] Run 'make openspec-index' and rebase "
             "on current master.\"\n"
             "          # `make openspec-check` is named here only in a comment\n")
    prose_gates = a.validate_gates_from_trees(prose)
    check("gates: an echo argument manufactures no gate (issue #1281)",
          "openspec-index" not in prose_gates, prose_gates)
    check("gates: a comment manufactures no gate (issue #1281)",
          prose_gates == [], prose_gates)
    # keepers must actually name the bot that repairs the artifact (issue #479/#526),
    # and the mapping is pinned per gate: a NEW keeper gate that names some other
    # pathway reds this suite until the pathway is added deliberately (fail closed).
    # issue #304: the OPENSPEC.md keeper is EVENT-DRIVEN — qa-validate's own
    # `index-repair` job runs on the push-to-master run whose validate went red
    # (scripts/openspec_index_repair.py classifies, a keeper PR lands minutes after
    # the merge when the drift is index-only); architecture-bot's weekly sweep is
    # the backstop. A Wednesday-only keeper left auto-merge red for days.
    # issue #861: the same event-driven keeper now exists for `architecture-check`
    # — qa-validate's `architecture-repair` job runs `make architecture-block-repair`
    # on the exact post-merge tree (measured after merge 91eb093: a stale §10 block
    # reded every open PR's auto-merge with only the weekly keeper named).
    expected_keepers = {
        "architecture-check": "qa-validate architecture-repair + architecture-bot",
        "openspec-check": "qa-validate index-repair + architecture-bot",
        "openspec-index-check": "qa-validate index-repair + architecture-bot",
    }
    for gate in a.KEEPERS:
        keeper = a.GATES[gate][1]
        check(f"gates: keeper {gate!r} names a real repair pathway",
              keeper == expected_keepers.get(gate), f"{gate}->{keeper}")
    # the two lists are jointly exhaustive and disjoint over the registry.
    check("gates: keeper and alarm lists partition the registry",
          a.KEEPERS | a.ALARMED == set(a.GATES) and a.KEEPERS & a.ALARMED == set(),
          f"keep={a.KEEPERS} alarm={a.ALARMED}")


def test_the_architecture_gate_names_the_event_driven_keeper():
    """Issue #861's 'Done when': the registry names qa-validate's `architecture-repair`
    AND the pipeline really carries that job — a registry claim with no job behind it
    is the #187/#304 class of half-done keeper wiring."""
    check("registry: architecture-check names the event-driven keeper first",
          a.GATES["architecture-check"][1] == "qa-validate architecture-repair + architecture-bot",
          a.GATES["architecture-check"][1])
    wf_text = (WF / "qa-validate.yml").read_text()
    check("qa-validate: the architecture-repair job exists",
          "\n  architecture-repair:\n" in wf_text, "")
    check("qa-validate: it classifies only through make architecture-block-repair (rule 6m)",
          "make architecture-block-repair" in wf_text
          and "python3 scripts/architecture_block_repair.py" not in wf_text, "")


def test_every_validate_step_target_is_a_gate_of_the_validate_job():
    """The registry must not be silently empty: the real validate job names real gates."""
    wf_text = _wf_text()
    gates = a.validate_gates_from_trees(wf_text)
    check("gates: the validate job yields at least the known gates",
          {"architecture-check", "validate", "openspec-check", "test"} <= set(gates),
          gates)


def test_the_workflow_guards_first_and_calls_the_make_target():
    text = (WF / "queued-alarm.yml").read_text()
    jobs = re.search(r"^jobs:\n(.*)", text, re.S | re.M).group(1)
    first_job = next(l for l in jobs.splitlines()
                     if l.strip() and not l.lstrip().startswith("#"))
    check("wf: guard is the first job", first_job.lstrip().startswith("guard:"), first_job[:40])
    check("wf: the guard admits the bot itself", 'github-actions[bot]' in text)
    check("wf: the guard lets a scheduled run through", '"schedule"' in text)
    check("wf: it calls make master-alarm", "make master-alarm REPO=" in text)
    check("wf: it never runs a repo script directly",
          not re.search(r"^\s*python3 scripts/", text, re.M))
    check("wf: it has its own concurrency group", "group: queued-alarm" in text)
    check("wf: master-alarm itself uses github.token, not the owner PAT",
          # (issue #802 widened this from whole-file to step-scoped: the ledger-landing step
          # legitimately carries the owner PAT to push + open the ledger PR, the architecture-bot
          # pattern; what must NEVER carry it is the read-only master-alarm step itself)
          all("secrets.FIXBOT_DISPATCH_TOKEN" not in step
              for step in re.findall(r"- name: Fail loudly when the newest push-to-master.*?(?=\n      - name:|\n  [a-z]+:\n)", text, re.S))
          and "GH_TOKEN: ${{ github.token }}" in text,
          "the master-alarm step must not reach the owner PAT")


def test_the_make_target_passes_its_variables_through():
    r = subprocess.run(["make", "-n", "master-alarm", "REPO=o/r", "LIMIT=5"],
                       cwd=ROOT, capture_output=True, text=True, timeout=60)
    out = r.stdout + r.stderr
    check("make: master-alarm runs the script with REPO",
          "scripts/master_alarm.py --repo" in out and '"o/r"' in out, out[-200:])
    check("make: master-alarm honours LIMIT", "--limit" in out, out[-200:])


def test_agents_md_carries_the_rule_and_the_guard_row():
    text = (ROOT / "AGENTS.md").read_text()
    check("agents: the rule documents a red master as an alarm",
          "A deterministic gate that goes red on a push to master" in text
          or "red on a `push` to master" in text)
    check("agents: the rule names the make target the workflow calls",
          "make master-alarm" in text)
    check("agents: the rule names the alarm script",
          "scripts/master_alarm.py" in text)
    check("agents: the section-8 row names this test",
          "tests/test_master_alarm.py" in text)


def test_an_invalid_change_red_run_names_its_repairer():
    """Issue #962's 'Done when': a red push-to-master run names the repairer for the SHAPE
    that reded it, not only the run.

    The measured gap (run 43610043055): an ACTIVE change that shipped incomplete (a
    proposal, no capability spec, no task checklist) reds `openspec validate --changes`
    while `OPENSPEC.md` is perfectly current, so the index keeper answers `DRIFT=none` and
    names nothing — the alarm notified and no repairer owned the red. The registry routes
    each shape to its repairer, the routing is derived from the pipeline (one map, rule 6d),
    and the alarm text prints it (routing, not only notifying).
    """
    shapes = dict(a.SHAPES["openspec-check"])
    check("registry: the invalid-change shape names its repairer",
          shapes.get("invalid-change") == "qa-validate invalid-change-repair", shapes)
    check("registry: the index-drift shape keeps its own repairer",
          shapes.get("index-drift") == "qa-validate index-repair + architecture-bot", shapes)
    by_job = a.job_gate_map()
    check("routing: each job's registry gates are read from the pipeline itself",
          "openspec-check" in by_job.get("validate", []), str(by_job.get("validate")))
    check("routing: a gate name is never guessed from a job name",
          all(gate in a.GATES for gates in by_job.values() for gate in gates), str(by_job))
    td = _fake_gh([_red_run(962)], [[{"name": "validate", "conclusion": "failure"},
                                     {"name": "live-smoke", "conclusion": "skipped"}]])
    _set_path(td)
    rc, msg = a.verdict("o/r")
    check("alarm: a red validate job still exits 1", rc == 1, rc)
    check("alarm: the red run names the gate that reded it", "openspec-check" in msg, msg)
    check("alarm: the red run names the invalid-change repairer (#962)",
          "invalid-change -> qa-validate invalid-change-repair" in msg, msg)
    check("alarm: the red run names the index-drift repairer for the other shape",
          "index-drift -> qa-validate index-repair + architecture-bot" in msg, msg)
    wf_text = (WF / "qa-validate.yml").read_text()
    check("pipeline: qa-validate carries the invalid-change-repair job (no registry claim "
          "without a job behind it)", "\n  invalid-change-repair:\n" in wf_text, "")
    check("pipeline: it repairs only through make (rule 6m)",
          "make openspec-invalid-change-repair" in wf_text
          and "python3 scripts/openspec_invalid_change_repair.py" not in wf_text, "")
    check("pipeline: the Makefile defines the target the job calls",
          bool(re.search(r"^openspec-invalid-change-repair:", (ROOT / "Makefile").read_text(),
                         re.M)), "")


def main() -> int:
    test_a_red_run_is_reported()
    test_a_green_or_pending_or_absent_run_is_not_an_alarm()
    test_every_validate_gate_is_on_a_list()
    test_the_architecture_gate_names_the_event_driven_keeper()
    test_an_invalid_change_red_run_names_its_repairer()
    test_every_validate_step_target_is_a_gate_of_the_validate_job()
    test_the_workflow_guards_first_and_calls_the_make_target()
    test_the_make_target_passes_its_variables_through()
    test_agents_md_carries_the_rule_and_the_guard_row()
    print(f"\nPASSED {_PASS} | FAILED {_FAIL}")
    return 1 if _FAIL else 0


if __name__ == "__main__":
    raise SystemExit(main())
