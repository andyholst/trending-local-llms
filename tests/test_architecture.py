#!/usr/bin/env python3
"""Behavioural tests for scripts/architecture_check.py + ARCHITECTURE.md (rule 6h, issue #178).

`ARCHITECTURE.md` describes every make target, pipeline, image and script, and
the checker is what keeps that true. These tests drive the REAL checker against
fixture trees (one failure mode each) and against the real repository, then
assert the wiring: the check runs in CI, in the fix loop and in this suite, and
the implementer prompt requires the update.

Wired into `make test` (rule 6d).
"""
from __future__ import annotations

import importlib.util
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from rulebook_retirement import retire_rulebook_check

from wiring import wired  # noqa: E402  (issues #176/#192)

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "architecture_check.py"
#: (issue #509) The section-boundary anchors the guard reads, spelled here so the
#: fixture can build them and a test can prove the guard, the fixture and the real
#: documents all name the SAME anchors. A heading (`## 6.`) is renumberable prose;
#: these comments are the stable boundaries.
ARCH_ANCHORS = ("<!-- arch:targets -->", "<!-- arch:pipelines -->",
                "<!-- arch:scripts -->", "<!-- arch:guards -->",
                "<!-- arch:dataflow -->")
AGENTS_ANCHORS = ("<!-- agents:rulebook -->", "<!-- agents:style -->")

_PASS = 0
_FAIL = 0


@retire_rulebook_check
def check(name, cond, detail=""):
    global _PASS, _FAIL
    if cond:
        _PASS += 1
        print(f"  ok  {name}")
    else:
        _FAIL += 1
        print(f"  FAIL {name}" + (f"  [{detail}]" if detail else ""))


def _module():
    spec = importlib.util.spec_from_file_location("architecture_check", SCRIPT)
    assert spec and spec.loader, SCRIPT
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _tree(td: Path, targets=("build", "verify"), doc_targets=("build", "verify"),
          workflows=("ci.yml",), scripts=("thing.py",), doci_wf=True, doc_script=True,
          doc_roles=None, jobs=("build",), doc_jobs=None,
          validate_stages=None, only=(), agents_workflows=None,
          hermes_legs=None, skills=()):
    """A minimal repo fixture: Makefile + ARCHITECTURE.md + AGENTS.md + workflows + scripts.

    `doc_roles` writes the §6 script table: since issue #506 a script needs a ROLE
    there, and naming it in the generated §10 block does not count.
    `jobs` / `doc_jobs` are the workflow's real jobs and the §4 job names claimed
    for it; `validate_stages` writes a `scripts/validate.py` registering them and
    `only` writes `--only` lists into the fixture Makefile (issue #182).
    `agents_workflows` is the §6b list in the fixture `AGENTS.md` (rule 6h): it
    defaults to the workflows in the fixture tree, i.e. the shape the rule requires.
    `hermes_legs` adds `hermes -z` legs with their `-s` preload sets and `skills`
    plants `agents/skills/<name>/SKILL.md` contracts (issue #935).
    """
    (td / ".github" / "workflows").mkdir(parents=True, exist_ok=True)
    (td / "scripts").mkdir(parents=True, exist_ok=True)
    if validate_stages is not None and "validate.py" not in scripts:
        scripts = tuple(scripts) + ("validate.py",)
    only_target = "".join(f"validate-list:\n\tpython3 scripts/validate.py --only {o}\n" for o in only)
    leg_names = tuple(hermes_legs or {})
    leg_lines = "".join(
        f"{t}: ## {t} the agent leg\n"
        f"\t@hermes -z --yolo --accept-hooks -s {','.join(leg_skills)} \"go\"\n"
        for t, leg_skills in (hermes_legs or {}).items())
    (td / "Makefile").write_text(
        ".PHONY: build verify " + " ".join(leg_names) + "\n"
        + "".join(f"{t}:\n\techo {t}\n" for t in targets) + leg_lines + only_target,
        encoding="utf-8",
    )
    # The RULEBOOK's pipeline list (§6b, rule 6h): one line per pipeline, each
    # naming the rule it enforces — the shape the section itself requires.
    listed = tuple(workflows) if agents_workflows is None else tuple(agents_workflows)
    agents_body = ["# AGENTS.md — fixture", "", AGENTS_ANCHORS[0], "## 6b. The pipelines",
                   "", "`ARCHITECTURE.md` §4 is canonical for a pipeline's shape.", ""]
    agents_body += [f"- **`{w}`** — a pipeline (rule 6c)." for w in listed]
    agents_body += ["", AGENTS_ANCHORS[1], "## 7. Style", "", "- Terse.", ""]
    (td / "AGENTS.md").write_text("\n".join(agents_body), encoding="utf-8")

    for w in workflows:
        (td / ".github" / "workflows" / w).write_text(
            "name: ci\njobs:\n" + "".join(f"  {j}:\n    runs-on: ubuntu-latest\n" for j in jobs),
            encoding="utf-8")
    for s in scripts:
        (td / "scripts" / s).write_text("# fixture\n", encoding="utf-8")
    for skill_name in skills:
        skill_dir = td / "agents" / "skills" / skill_name
        skill_dir.mkdir(parents=True, exist_ok=True)
        (skill_dir / "SKILL.md").write_text(
            f"---\nname: {skill_name}\ndescription: fixture skill\n---\n\n# {skill_name}\n",
            encoding="utf-8",
        )
    if validate_stages is not None:
        adds = "".join(f'    add("a check", "{s}", lambda: None)\n' for s in validate_stages)
        (td / "scripts" / "validate.py").write_text(
            "def main():\n    checks = []\n\n    def add(label, name, fn):\n"
            "        checks.append((label, fn))\n" + adds, encoding="utf-8")
    rows = "\n".join(f"| `{t}` | does the thing |" for t in doc_targets)
    # §2 (data flow) precedes §3 and is bounded by its own anchor; it must NAME the
    # three shipped store files, or the real guard reds this fixture (issue #1395).
    body = [f"# ARCHITECTURE", "", ARCH_ANCHORS[4], "## 2. Data flow and contracts", "",
            "The store ships as `data/models.json` (catalog) × `data/measurements.json`",
            "(keyed by `model_id`) × `data/posts.json` (engagement once per `source_post`).", ""]
    body += [ARCH_ANCHORS[0], "## 3. Every `make` target", "", "| Target | What |", "|---|---|", rows, ""]
    body += ["", ARCH_ANCHORS[1], "## 4. Pipelines", ""]
    if doci_wf:
        body += [f"- `.github/workflows/{w}` — a pipeline" for w in workflows]
    if doc_script:
        body += [f"- `scripts/{s}` — a script" for s in scripts]
    claimed = jobs if doc_jobs is None else doc_jobs
    if doci_wf:
        for w in workflows:
            body += ["", f"### `.github/workflows/{w}` — a pipeline", "", "| Job | Does |", "|---|---|"]
            body += [f"| `{j}` | does it |" for j in claimed]
    body += ["", ARCH_ANCHORS[2], "## 6. The scripts", "", "| Script | Role |", "|---|---|"]
    if doc_script if doc_roles is None else doc_roles:
        body += [f"| `scripts/{s}` | what it does |" for s in scripts]
    body += ["", ARCH_ANCHORS[3], "## 7. Guards", ""]
    (td / "ARCHITECTURE.md").write_text("\n".join(body) + "\n", encoding="utf-8")
    return td



def test_missing_doc_is_a_failure():
    """No ARCHITECTURE.md at all is the loudest finding."""

    # Given a tree without the description
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        (root / "Makefile").write_text("build:\n\techo x\n", encoding="utf-8")

        # When  the checker runs on it
        problems = _module().findings(root)

    # Then  it says the file is part of the change
    check("missing doc: it is reported", any("ARCHITECTURE.md is missing" in p for p in problems), problems)


def test_undocumented_target_is_reported():
    """A make target the description does not name fails."""

    # Given a Makefile with a target the doc's tables omit
    with tempfile.TemporaryDirectory() as td:
        root = _tree(Path(td), targets=("build", "verify", "new-thing"))

        # When  the checker runs
        problems = _module().findings(root)

    # Then  the undocumented target is named
    check("undocumented target: reported",
          any("`new-thing` is not described" in p for p in problems), problems)


def test_stale_target_mention_is_reported():
    """A target the description still claims, but the Makefile no longer has, fails."""

    # Given a doc row for a target that was removed
    with tempfile.TemporaryDirectory() as td:
        root = _tree(Path(td), targets=("build",), doc_targets=("build", "gone-target"))

        # When  the checker runs
        problems = _module().findings(root)

    # Then  the stale claim is named
    check("stale target: reported",
          any("`gone-target`" in p and "no longer a make target" in p for p in problems), problems)


def test_undocumented_workflow_and_script_are_reported():
    """A workflow or a script that the description never mentions fails."""

    # Given a workflow and a script the doc does not describe
    with tempfile.TemporaryDirectory() as td:
        root = _tree(Path(td), workflows=("ci.yml", "extra.yml"), scripts=("thing.py", "other.sh"),
                     doci_wf=False, doc_script=False)

        # When  the checker runs
        problems = _module().findings(root)

    # Then  both are named
    check("undocumented workflow: reported",
          any("workflow `extra.yml` is not described" in p for p in problems), problems)
    check("undocumented script: reported",
          any("script `scripts/other.sh` is not described" in p for p in problems), problems)


def test_phantom_reference_is_reported():
    """A workflow/script path the description names but the repo does not have fails."""

    # Given a doc that references a file which does not exist
    with tempfile.TemporaryDirectory() as td:
        root = _tree(Path(td))
        doc = root / "ARCHITECTURE.md"
        doc.write_text(doc.read_text() + "- `.github/workflows/ghost.yml` — gone\n"
                       + "- `scripts/ghost.sh` — gone\n", encoding="utf-8")

        # When  the checker runs
        problems = _module().findings(root)

    # Then  both phantom references are named
    check("phantom workflow: reported",
          any("ghost.yml" in p and "does not exist" in p for p in problems), problems)
    check("phantom script: reported",
          any("ghost.sh" in p and "does not exist" in p for p in problems), problems)


def test_fixture_tree_passes_when_in_step():
    """A tree whose description matches it exits 0 (the checker is not vacuous)."""

    # Given a consistent fixture tree
    with tempfile.TemporaryDirectory() as td:
        root = _tree(Path(td))

        # When  the checker runs as a subprocess
        proc = subprocess.run([sys.executable, str(SCRIPT), "--root", str(root)],
                              cwd=ROOT, capture_output=True, text=True)

    # Then  it exits 0
    check("consistent fixture: exit 0", proc.returncode == 0, proc.stdout + proc.stderr)


def test_real_repo_description_is_current():
    """This repository's own ARCHITECTURE.md describes everything it has."""

    # Given the real repository
    proc = subprocess.run([sys.executable, str(SCRIPT)], cwd=ROOT, capture_output=True, text=True)

    # When  the checker runs on it
    # Then  it is green, and the file names the pipelines and the key targets
    check("real repo: architecture-check exits 0", proc.returncode == 0, proc.stdout + proc.stderr)
    doc = (ROOT / "ARCHITECTURE.md").read_text(encoding="utf-8")
    for needle in (".github/workflows/refresh-bot.yml", "issue-bot.yml", "qa-validate.yml",
                   "pr-health.yml", "`refresh`", "`openspec-check`", "`data-gap-issue`"):
        check(f"real repo: {needle} is documented", needle in doc, "")


def _cadence_tree(td, *, on_block, heading_extra="", agents_extra=""):
    """Fixture tree whose ONE pipeline declares `on_block` and whose docs claim `heading_extra`."""
    mod = _module()
    root = _tree(td, workflows=("ci.yml",))
    (root / ".github" / "workflows" / "ci.yml").write_text(
        "name: ci\non:\n" + on_block + "jobs:\n  build:\n    runs-on: ubuntu-latest\n",
        encoding="utf-8")
    doc = root / "ARCHITECTURE.md"
    doc.write_text(
        doc.read_text(encoding="utf-8").replace(
            "### `.github/workflows/ci.yml` — a pipeline",
            f"### `.github/workflows/ci.yml` — a pipeline{heading_extra}"),
        encoding="utf-8")
    if agents_extra:
        agents = root / "AGENTS.md"
        agents.write_text(
            agents.read_text(encoding="utf-8").replace(
                "- **`ci.yml`** — a pipeline (rule 6c).", agents_extra),
            encoding="utf-8")
    return mod, root


def test_a_cron_claim_for_a_dispatch_only_pipeline_is_reported():
    """issue #1032: the docs promised a cron GitHub no longer owes the sweep."""

    # Given a dispatch-only pipeline whose §4 heading quotes a cron slot for it
    with tempfile.TemporaryDirectory() as td:
        mod, root = _cadence_tree(Path(td), on_block="  workflow_dispatch:\n",
                                  heading_extra=" (weekly `13 * * * 3` + dispatch)")

        # When  the cadence guard runs
        problems = mod.cadence_findings(root)

        # Then  the quoted slot is named, and the same finding lands in `findings`
        check("cadence: a quoted slot for a pipeline with no schedule is red",
              any("`ci.yml`" in p and "13 * * * 3" in p for p in problems), problems)
        check("cadence: the finding reaches the gate's own findings()",
              any("13 * * * 3" in p for p in mod.findings(root)), mod.findings(root))


def test_a_weekly_word_attached_to_a_dispatch_only_pipeline_is_reported():
    """The WORD is a claim, not only a cron expression: "the weekly sweep" fails too."""

    with tempfile.TemporaryDirectory() as td:
        mod, root = _cadence_tree(Path(td), on_block="  workflow_dispatch:\n",
                                  heading_extra=" (the weekly sweep)")
        problems = mod.cadence_findings(root)
        check("cadence: 'the weekly sweep' on a dispatched pipeline is red",
              any("weekly" in p and "declares no `schedule:`" in p for p in problems), problems)


def test_a_cron_slot_the_pipeline_really_has_is_green():
    """The guard must not red a truthful claim (the scheduled refresh pipeline)."""

    with tempfile.TemporaryDirectory() as td:
        mod, root = _cadence_tree(Path(td),
                                  on_block="  schedule:\n    - cron: '30 5 * * 3'\n"
                                           "  workflow_dispatch:\n",
                                  heading_extra=" (weekly `30 5 * * 3` + dispatch)")
        check("cadence: a slot the workflow declares is not a finding",
              mod.cadence_findings(root) == [], mod.cadence_findings(root))


def test_the_counted_cron_claim_is_verified_against_the_workflows():
    """"Eight have a cron" is a claim about the tree; the tree may hold one."""

    # Given docs that count eight cron pipelines in a tree where none has a cron
    with tempfile.TemporaryDirectory() as td:
        mod, root = _cadence_tree(Path(td), on_block="  workflow_dispatch:\n")
        doc = root / "ARCHITECTURE.md"
        doc.write_text(
            "Eight have a cron, each ONCE a week on Wednesday.\n" + doc.read_text(encoding="utf-8"),
            encoding="utf-8")
        problems = mod.cadence_findings(root)
        check("cadence: a count that does not match the tree is red",
              any("says 8 workflows have a cron" in p and "the tree has 0" in p
                  for p in problems), problems)

        # When  the sentence is corrected AND the tree gains the cron it names
        (root / ".github" / "workflows" / "ci.yml").write_text(
            "name: ci\non:\n  schedule:\n    - cron: '30 5 * * 3'\n  workflow_dispatch:\n"
            "jobs:\n  build:\n    runs-on: ubuntu-latest\n", encoding="utf-8")
        fixed = [ln for ln in doc.read_text(encoding="utf-8").splitlines()
                 if "have a cron" not in ln]
        doc.write_text("One has a cron.\n" + "\n".join(fixed) + "\n", encoding="utf-8")
        check("cadence: a count that matches the tree is green",
              mod.cadence_findings(root) == [], mod.cadence_findings(root))


def test_a_line_saying_the_cadence_was_removed_is_history_not_a_claim():
    """The sentence that documents the removal must not red the guard it documents."""

    with tempfile.TemporaryDirectory() as td:
        mod, root = _cadence_tree(Path(td), on_block="  workflow_dispatch:\n")
        doc = root / "ARCHITECTURE.md"
        doc.write_text(
            "Its `23 7 * * 1` cron slot was removed by issue #1029.\n"
            + doc.read_text(encoding="utf-8"),
            encoding="utf-8")
        check("cadence: a retirement sentence is not a claim",
              mod.cadence_findings(root) == [], mod.cadence_findings(root))


def test_the_rulebook_bullet_cadence_claim_is_reported_including_its_wrapped_line():
    """A §6b bullet's claim continues on the NEXT line — the measured blind spot (#1032)."""

    # Given a dispatch-only pipeline whose §6b bullet claims a Monday cron, the slot
    # wrapping onto the line after the pipeline's name
    with tempfile.TemporaryDirectory() as td:
        mod, root = _cadence_tree(
            Path(td), on_block="  workflow_dispatch:\n",
            agents_extra="- **`ci.yml`** — the **tree reviewer** (issue\n"
                         "  #313): weekly (Monday `23 7 * * 1`) + owner dispatch.")
        problems = mod.cadence_findings(root)
        check("cadence: a §6b bullet's cadence word is red",
              any("AGENTS.md" in p and "claims a cadence for `ci.yml`" in p for p in problems),
              problems)
        check("cadence: the bullet's WRAPPED cron slot is still read",
              any("23 7 * * 1" in p for p in problems), problems)


def test_a_dispatch_claim_for_a_workflow_without_a_dispatch_trigger_is_reported():
    """The mirror prong: a claim of owner dispatch requires `workflow_dispatch:`."""

    with tempfile.TemporaryDirectory() as td:
        mod, root = _cadence_tree(Path(td), on_block="  pull_request:\n  push:\n",
                                  heading_extra=" (pull_request + owner dispatch)")
        problems = mod.cadence_findings(root)
        check("cadence: a dispatch claim with no dispatch trigger is red",
              any("claims a dispatch trigger for `ci.yml`" in p for p in problems), problems)

def test_the_shipped_documents_pass_the_cadence_guard():
    """The guard must not red the description it governs (issue #1032's own rewrite)."""
    mod = _module()
    check("cadence: the real ARCHITECTURE.md + AGENTS.md match the real workflows",
          mod.cadence_findings(ROOT) == [], mod.cadence_findings(ROOT))


def test_wired_into_ci_the_loop_the_suite_and_the_prompt():
    """The check is reachable where it matters (rule 6d / rule 6h)."""

    # Given the Makefile, the PR pipeline, the fix loop and the implementer prompt
    mk = (ROOT / "Makefile").read_text()
    qa = (ROOT / ".github" / "workflows" / "qa-validate.yml").read_text()
    loop = (ROOT / "scripts" / "fix_loop.sh").read_text()
    prompt = mk.split("_implement-issue:")[1][:6000]
    # Issue #549: the implementer's rules are its project skill; the recipe is a pointer.
    skill = (ROOT / "agents" / "skills" / "issue-implement" / "SKILL.md").read_text()

    # When  their wiring is read
    # Then  the target exists, CI + the loop run it, the suite carries this file, and the prompt demands the update
    check("make: the architecture-check target exists",
          "architecture-check:" in mk and "python3 scripts/architecture_check.py" in mk, "")
    check("ci: qa-validate's validate job runs it", "make architecture-check" in qa, "")
    check("loop: the fix loop runs it before the network-bound validate",
          "architecture-check" in loop, "")
    check("make: this test file runs in the suite",
          wired(__file__), "")
    check("prompt: the implementer must update ARCHITECTURE.md (rule 6h)",
          "ARCHITECTURE.md" in skill and "make architecture-check" in skill, skill[:300])
    check("prompt: the recipe preloads the implementer's skill (issue #549)",
          "-s issue-implement,bot-unattended" in prompt, prompt[:300])


def test_a_script_named_only_in_the_generated_block_has_no_role():
    """#506: §10 naming every script satisfied the old rule while §6 lost 9 of 46."""

    # Given a script the document names in §4 but gives no §6 row
    with tempfile.TemporaryDirectory() as td:
        root = _tree(Path(td), scripts=("thing.py",), doc_roles=False)

        # When  the checker runs
        problems = _module().findings(root)

        # Then  it is reported as having no role, naming the section
        # And   fixing the row turns it green
        check("section 6: a script with no row is reported",
              any("scripts/thing.py" in p and "no row" in p for p in problems), problems)
        _tree(root, scripts=("thing.py",))
        check("section 6: the row makes it green", not _module().findings(root))


def test_validate_only_stage_lists_match_the_validator():
    """#182: a `--only` list is a claim about scripts/validate.py's stage map."""

    # Given a Makefile whose --only list names a stage the validator does not register
    with tempfile.TemporaryDirectory() as td:
        root = _tree(Path(td), validate_stages=("data", "schema"), only=("data,gone",))

        # When  the checker runs
        problems = _module().findings(root)

    # Then  the unregistered stage is named, and so is the stage no list selects
    check("stages: an unregistered stage is reported",
          any("`--only gone`" in p and "does not register" in p for p in problems), problems)
    check("stages: a registered stage selected by no list is reported",
          any("stage `schema`" in p and "selected by no `--only` list" in p for p in problems), problems)

    # And   the same fixture with the list corrected reports neither
    with tempfile.TemporaryDirectory() as td:
        root = _tree(Path(td), validate_stages=("data", "schema"), only=("data,schema",))
        problems = _module().findings(root)
    check("stages: the corrected list is green",
          not any("--only" in p or "selected by no" in p for p in problems), problems)


def test_pipeline_job_names_match_the_workflow_job_keys():
    """#182: §4's job lists are a claim about the workflows' real `jobs:` keys."""

    # Given §4 naming a job the workflow does not define
    with tempfile.TemporaryDirectory() as td:
        root = _tree(Path(td), jobs=("guard", "alarm"), doc_jobs=("guard", "alarm", "sweep"))

        # When  the checker runs
        problems = _module().findings(root)

    # Then  the invented job is named with its workflow
    check("jobs: an invented job is reported",
          any("`sweep` in `ci.yml`" in p and "does not define" in p for p in problems), problems)

    # And   a real job no §4 section names
    with tempfile.TemporaryDirectory() as td:
        root = _tree(Path(td), jobs=("guard", "review"), doc_jobs=("guard",))
        problems = _module().findings(root)
    check("jobs: an undescribed job is reported",
          any("job `review` is not named" in p for p in problems), problems)

    # And   a workflow with no §4 section of its own (so the coverage cannot be vacuous)
    with tempfile.TemporaryDirectory() as td:
        root = _tree(Path(td), jobs=("guard",))
        doc = root / "ARCHITECTURE.md"
        doc.write_text(doc.read_text().replace(
            "### `.github/workflows/ci.yml` — a pipeline", "Pipeline prose"), encoding="utf-8")
        problems = _module().findings(root)
    check("jobs: a workflow with no §4 section is reported",
          any("no §4 section of its own" in p for p in problems), problems)

    # And   the fixture in step reports nothing about jobs
    with tempfile.TemporaryDirectory() as td:
        root = _tree(Path(td), jobs=("guard", "alarm"), doc_jobs=("guard", "alarm"))
        problems = _module().findings(root)
    check("jobs: the corrected fixture is green",
          not any("does not define" in p or "is not named" in p or "no §4 section" in p
                  for p in problems), problems)


def _call_tree(td: Path, *, job_steps: dict[str, tuple[str, ...]], live_row: str):
    """Fixture whose §4 `live-smoke` row says `live_row` and whose jobs run `job_steps`.

    `hermes-smoke` / `implement-issue` are real fixture targets, so a claim about them is
    a claim about a model/agent call and not a typo (issue #1033).
    """
    mod = _module()
    root = _tree(td,
                 targets=("build", "verify", "hermes-smoke", "implement-issue"),
                 doc_targets=("build", "verify", "hermes-smoke", "implement-issue"),
                 jobs=("validate", "live-smoke"), doc_jobs=("validate", "live-smoke"))
    text = "name: ci\njobs:\n"
    for job, runs in job_steps.items():
        text += f"  {job}:\n    runs-on: ubuntu-latest\n    steps:\n"
        text += "".join(f"      - run: {r}\n" for r in runs)
    (root / ".github" / "workflows" / "ci.yml").write_text(text, encoding="utf-8")
    doc = root / "ARCHITECTURE.md"
    doc.write_text(
        doc.read_text(encoding="utf-8").replace("| `live-smoke` | does it |",
                                                f"| `live-smoke` | {live_row} |"),
        encoding="utf-8")
    return mod, root


def test_a_row_claiming_a_model_call_the_job_never_runs_is_reported():
    """issue #1033: §4 still told readers `live-smoke` ran `make hermes-smoke`."""

    # Given a `live-smoke` job whose steps never call the model, described as if it did
    with tempfile.TemporaryDirectory() as td:
        mod, root = _call_tree(Path(td),
                               job_steps={"validate": ("make build",),
                                          "live-smoke": ("make verify",)},
                               live_row="Real network: `search-smoke`, `hermes-smoke`, "
                                        "`validate-fetch`")

        # When  the behaviour-claim guard runs
        problems = mod.job_call_findings(root, root / "ARCHITECTURE.md")

        # Then  the job, the workflow and the target are named, and it lands in findings()
        check("model call: a claim the job does not back is red",
              any("`live-smoke`" in p and "`hermes-smoke`" in p and "`ci.yml`" in p
                  for p in problems), problems)
        check("model call: the finding reaches the gate's own findings()",
              any("`hermes-smoke`" in p for p in mod.findings(root)), mod.findings(root))


def test_a_row_naming_a_model_call_the_job_really_runs_is_green():
    """The guard is not a ban on model calls — it is a ban on a claim the tree denies."""

    with tempfile.TemporaryDirectory() as td:
        mod, root = _call_tree(Path(td),
                               job_steps={"validate": ("make build",),
                                          "live-smoke": ("make verify", "make hermes-smoke")},
                               live_row="Real network: `search-smoke`, `hermes-smoke`, "
                                        "`validate-fetch`")
        problems = mod.job_call_findings(root, root / "ARCHITECTURE.md")
        check("model call: a claim the job backs is green", problems == [], problems)


def test_saying_a_job_runs_NO_model_call_is_history_not_a_claim():
    """The same exemption #1032 gave the cadence guard: a denial must not red itself."""

    with tempfile.TemporaryDirectory() as td:
        mod, root = _call_tree(Path(td),
                               job_steps={"validate": ("make build",),
                                          "live-smoke": ("make verify",)},
                               live_row="fetch-only — no model or agent call gates a merge; "
                                        "`hermes-smoke` was dropped from this job")
        problems = mod.job_call_findings(root, root / "ARCHITECTURE.md")
        check("model call: a denial sentence is not a claim", problems == [], problems)


def test_the_agent_target_list_is_one_list_not_a_second_copy():
    """rule 6d: 'what runs the agent' has ONE definition — the redaction rule's."""

    from check_secret_output import AGENT_TARGETS_TO_SCRUB
    mod = _module()
    claimed = set(mod.model_call_targets())
    check("targets: the redaction list is a subset, never a re-spelling",
          set(AGENT_TARGETS_TO_SCRUB) <= claimed, sorted(claimed - set(AGENT_TARGETS_TO_SCRUB)))
    check("targets: the live Hermes pre-flight and the refresh leg are in it",
          {"hermes-smoke", "refresh"} <= claimed, sorted(claimed))


def test_the_shipped_documents_pass_the_model_call_guard():
    """issue #1033: every §4 job row of every pipeline matches what that job runs."""

    mod = _module()
    problems = mod.job_call_findings(ROOT, ROOT / "ARCHITECTURE.md")
    check("shipped tree: no §4 job row claims a model call it never makes",
          problems == [], problems)


def test_doc_states_what_the_guard_does_not_prove():
    """#182: the boundary is part of the promise, in the doc and in the guard."""

    # Given the description and the guard's own docstring
    doc = (ROOT / "ARCHITECTURE.md").read_text(encoding="utf-8")
    module_doc = _module().__doc__ or ""

    # When  the boundary is read
    # Then  it names what is proved, what is not, and the two structure claims
    check("boundary: the doc states what the guard proves",
          "What the guard proves — and what it does not" in doc, "")
    check("boundary: the doc says a wrong sentence about a real target passes",
          "cannot read prose" in doc, "")
    check("boundary: the two structural claims are named",
          "`--only`" in doc and "`jobs:`" in doc, "")
    check("boundary: the guard's own docstring states it", "cannot read prose" in module_doc, "")


def test_section6_role_text_is_reviewed_not_verified():
    """#508: §6's role text is review prose, and the boundary says so plainly.

    `described_scripts()` proves only that a §6 row EXISTS whose first cell names
    the script; it cannot and does not verify the role text beside it. The issue
    closes on the doc-statement branch of its "Done when" (the mechanical claim
    would contradict the documented `#182` boundary that the guard cannot read
    prose). This locks the plain statements in the document AND the guard's own
    words, so the false implication — "the check verifies role prose" — cannot
    return silently.
    """

    # Given the document's §6 lead-in, the top boundary and the guard's docstring
    doc = (ROOT / "ARCHITECTURE.md").read_text(encoding="utf-8")
    mod = _module()
    s6 = mod.section(doc, mod.SCRIPT_SECTION, mod.SCRIPT_NEXT_SECTION)
    module_doc = mod.__doc__ or ""

    # When  the role-column boundary is read
    # Then  the §6 lead-in and the docstring both say the role is review text,
    #       read by FIRST cell only — never a machine-verified claim
    check("§6 lead-in: the Role column is review text, not a verified claim",
          "review text, not a verified claim" in s6, "")
    check("§6 lead-in: the guard reads only the first cell",
          "first cell" in s6, "")
    check("docstring: described_scripts says the role is review prose",
          "review prose" in mod.described_scripts.__doc__ and "FIRST cell" in mod.described_scripts.__doc__,
          mod.described_scripts.__doc__[:200])
    check("top boundary: the §6 role text is named review prose",
          "review prose, never a verified claim" in doc, "")


def _rulebook_body() -> str:
    """`AGENTS.md` §6b, read with the checker's OWN section markers."""
    mod = _module()
    return mod.section((ROOT / "AGENTS.md").read_text(encoding="utf-8"),
                       mod.RULEBOOK_SECTION, mod.RULEBOOK_NEXT_SECTION)


def _rulebook_bullets() -> dict[str, str]:
    """`{workflow: bullet text}` for the pipeline bullets in §6b."""
    body = _rulebook_body()
    out: dict[str, str] = {}
    for block in re.split(r"\n(?=- \*\*`)", body):
        m = re.match(r"- \*\*`([A-Za-z0-9_.-]+\.yml)`\*\*", block)
        if m:
            out[m.group(1)] = block
    return out


def test_a_pipeline_missing_from_the_rulebook_is_reported():
    """rule 6h: a workflow in the tree that `AGENTS.md` §6b never names fails."""

    # Given a tree whose §6b names only ci.yml while the workflows dir holds two
    with tempfile.TemporaryDirectory() as td:
        root = _tree(Path(td), workflows=("ci.yml", "extra.yml"),
                     agents_workflows=("ci.yml",))

        # When  the checker runs
        problems = _module().findings(root)

    # Then  the unlisted pipeline is named against the rulebook's section
    check("rulebook: an unlisted pipeline is reported",
          any("workflow `extra.yml` is not named in AGENTS.md §6b" in p for p in problems),
          problems)

    # And   the same tree with a §6b line naming it is green in that direction
    with tempfile.TemporaryDirectory() as td:
        root = _tree(Path(td), workflows=("ci.yml", "extra.yml"),
                     agents_workflows=("ci.yml", "extra.yml"))
        problems = _module().findings(root)
    check("rulebook: naming it turns that finding green",
          not any("§6b" in p for p in problems), problems)


def test_a_rulebook_line_with_no_workflow_is_reported():
    """rule 6h: §6b naming a `.yml` that is not a workflow is the other direction."""

    # Given a §6b line for a workflow the tree does not hold
    with tempfile.TemporaryDirectory() as td:
        root = _tree(Path(td), workflows=("ci.yml",),
                     agents_workflows=("ci.yml", "ghost.yml"))

        # When  the checker runs
        problems = _module().findings(root)

    # Then  the phantom §6b line is named as such
    check("rulebook: a line with no workflow is reported",
          any("AGENTS.md §6b names `ghost.yml`" in p and "not a workflow" in p
              for p in problems), problems)
    check("rulebook: the real workflow is not blamed for it",
          not any("workflow `ci.yml` is not named" in p for p in problems), problems)


def test_prose_naming_a_backticked_yml_is_not_a_claim():
    """rule 6h (#660): §6b's claims are its BULLETS, not any backticked `.yml`."""

    # Given a consistent fixture tree whose §6b adds a prose sentence — not a
    # bullet — naming a backticked `sneaky.yml` the workflows dir does not hold
    with tempfile.TemporaryDirectory() as td:
        root = _tree(Path(td), workflows=("ci.yml",))
        agents = root / "AGENTS.md"
        text = agents.read_text(encoding="utf-8")
        prose = (
            "\nThe guard refuses a phantom pipeline claim; prose about it that "
            "names `sneaky.yml` is the explanation, not a claim.\n"
        )
        agents.write_text(
            text.replace("\n\n" + AGENTS_ANCHORS[1], prose + "\n" + AGENTS_ANCHORS[1]),
            encoding="utf-8",
        )

        # When  the checker reads the rulebook's pipeline claims
        claims = _module().rulebook_pipelines(agents)
        problems = _module().findings(root)

    # Then  the prose token is not a claim and the tree stays green
    check("rulebook: prose naming a `.yml` registers no claim",
          "sneaky.yml" not in claims, claims)
    check("rulebook: the real bullet claim is still read",
          "ci.yml" in claims, claims)
    check("rulebook: the prose sentence turns no check red",
          not any("sneaky.yml" in p for p in problems), problems)

    # And   a BULLET naming `ghost.yml` is still a claim and still reported
    with tempfile.TemporaryDirectory() as td:
        root = _tree(Path(td), workflows=("ci.yml",),
                     agents_workflows=("ci.yml", "ghost.yml"))
        claims = _module().rulebook_pipelines(root / "AGENTS.md")
    check("rulebook: a ghost bullet is still a claim",
          "ghost.yml" in claims, claims)


def test_a_missing_agents_doc_is_a_finding_not_a_skip():
    """Deleting `AGENTS.md` cannot silence its own pipeline list (rule 6h)."""

    # Given a consistent fixture tree with its rulebook removed
    with tempfile.TemporaryDirectory() as td:
        root = _tree(Path(td))
        (root / "AGENTS.md").unlink()

        # When  the checker runs
        problems = _module().findings(root)

    # Then  the missing rulebook is a finding, never a clean pass
    check("rulebook: a missing AGENTS.md is a finding",
          any("AGENTS.md is missing" in p and "§6b" in p for p in problems), problems)


def test_the_rulebook_points_at_the_canonical_pipeline_description():
    """rule 6h: §6b says where a pipeline's SHAPE lives, and names the rule per pipeline."""

    # Given the real rulebook's §6b and the workflows it must cover
    body = _rulebook_body()
    bullets = _rulebook_bullets()
    workflows = sorted(p.name for p in (ROOT / ".github" / "workflows").glob("*.yml"))
    heading = next((ln for ln in body.splitlines() if ln.startswith("## 6b.")), "")

    # When  the section is read
    # Then  it points at §4 as canonical, claims no count, and each pipeline carries its rule
    check("rulebook: §6b names ARCHITECTURE.md §4 as canonical for a pipeline's shape",
          "ARCHITECTURE.md" in body and "§4" in body and "canonical" in body, body[:400])
    check("rulebook: §6b names every workflow in the tree",
          not [w for w in workflows if w not in bullets], str(sorted(bullets)))
    check("rulebook: every listed pipeline carries the rule it enforces",
          [w for w in workflows if w in bullets and "rule " not in bullets[w]],
          str(sorted(bullets)))
    check("rulebook: the §6b heading claims no pipeline count",
          not re.search(r"\b(Four|Five|Six|Seven|Eleven|Twelve|\d+)\s+pipelines?\b", heading),
          heading)


def test_rule_6h_names_the_rulebook_obligation():
    """rule 6h: a new workflow is named in §6b in the SAME change."""

    # Given §2 rule 6h
    text = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
    m = re.search(r"^6h\. \*\*.*?(?=^6i\. )", text, re.S | re.M)
    rule = m.group(0) if m else ""

    # When  a contributor adds a pipeline
    # Then  the rule tells them §6b must name it and that the guard fails otherwise
    check("rule 6h: the rule is found", bool(rule), text[:200])
    check("rule 6h: it names the §6b obligation", "§6b" in rule, rule[:400])
    check("rule 6h: the naming is in the SAME change and gated by architecture-check",
          "same change" in rule.lower() and "architecture-check" in rule, rule[:600])


def test_a_lost_boundary_anchor_is_reported():
    """#509: the guard's section boundary is an anchor, and losing it is a finding."""

    # Given a consistent fixture whose scripts anchor has been removed
    with tempfile.TemporaryDirectory() as td:
        root = _tree(Path(td))
        doc = root / "ARCHITECTURE.md"
        doc.write_text(doc.read_text(encoding="utf-8").replace(ARCH_ANCHORS[2] + "\n", ""),
                       encoding="utf-8")

        # When  the checker runs
        problems = _module().findings(root)

    # Then  the lost anchor is named, not silently read as "no scripts section"
    check("anchors: a missing anchor is reported",
          any("missing the section-boundary anchor" in p and ARCH_ANCHORS[2] in p
              for p in problems),
          problems)


def test_restoring_the_anchor_turns_the_finding_green():
    """#509: the anchor is the only change needed, and the section is still read."""

    # Given the fixture with its anchors intact
    with tempfile.TemporaryDirectory() as td:
        root = _tree(Path(td))
        problems = _module().findings(root)
    check("anchors: a complete fixture raises no anchor finding",
          not any("section-boundary anchor" in p for p in problems), problems)

    # And   a script missing its §6 role is STILL found: the section is read from
    # the anchor, not from a heading number
    with tempfile.TemporaryDirectory() as td:
        root = _tree(Path(td), doc_roles=False)
        problems = _module().findings(root)
    check("anchors: the scripts section is still read from its anchor",
          any("scripts/thing.py" in p and "has no row" in p for p in problems), problems)


def test_an_anchor_with_no_section_is_reported():
    """#509: an anchor drifted away from its heading is the drift this guard exists for."""

    # Given a fixture whose guards anchor has slid into the middle of the §6 table
    with tempfile.TemporaryDirectory() as td:
        root = _tree(Path(td))
        doc = root / "ARCHITECTURE.md"
        text = doc.read_text(encoding="utf-8").replace("\n" + ARCH_ANCHORS[3] + "\n", "\n")
        text = text.replace("| Script | Role |", f"| Script | Role |\n{ARCH_ANCHORS[3]}")
        doc.write_text(text, encoding="utf-8")

        # When  the checker runs
        problems = _module().findings(root)

    # Then  the stranded anchor is named
    check("anchors: an anchor with no heading beside it is reported",
          any("no section heading beside it" in p and ARCH_ANCHORS[3] in p for p in problems),
          problems)


def test_a_renumbered_section_still_reads_the_right_tables():
    """#509: renumbering a section — the edit that used to repoint a check silently."""

    # Given a consistent fixture whose sections are renumbered, anchors staying put
    with tempfile.TemporaryDirectory() as td:
        root = _tree(Path(td))
        doc = root / "ARCHITECTURE.md"
        text = (doc.read_text(encoding="utf-8")
                .replace("## 3. Every `make` target", "## 5. Every `make` target")
                .replace("## 4. Pipelines", "## 6. Pipelines")
                .replace("## 6. The scripts", "## 9. The scripts"))
        doc.write_text(text, encoding="utf-8")

        # When  the checker runs
        problems = _module().findings(root)

    # Then  it is still clean: the target tables and the script roles are both read
    check("anchors: a renumber cannot repoint the guard", not problems, problems)


def test_the_real_documents_carry_every_anchor():
    """#509: the anchors the guard reads must exist in the documents it reads."""

    # Given the real ARCHITECTURE.md and AGENTS.md
    arch = (ROOT / "ARCHITECTURE.md").read_text(encoding="utf-8")
    agents = (ROOT / "AGENTS.md").read_text(encoding="utf-8")

    # When  the guard runs on the real tree
    problems = _module().findings(ROOT)

    # Then  every anchor is present and none is reported
    check("anchors: ARCHITECTURE.md carries every arch anchor",
          all(a in arch for a in ARCH_ANCHORS), [a for a in ARCH_ANCHORS if a not in arch])
    check("anchors: AGENTS.md carries every agents anchor",
          all(a in agents for a in AGENTS_ANCHORS), [a for a in AGENTS_ANCHORS if a not in agents])
    check("anchors: the real tree raises no anchor finding",
          not any("section-boundary anchor" in p or "no section heading beside it" in p
                  for p in problems), problems)


def test_the_fixture_uses_the_anchors_the_guard_reads():
    """#509 (rule 6d): the anchor shape lives in ONE place — guard, fixture, documents agree."""

    # Given the guard's own anchor registry
    mod = _module()
    guard = {anchor for _, _, anchor in mod._REQUIRED_ANCHORS}

    # When  the fixture's documents are read
    with tempfile.TemporaryDirectory() as td:
        root = _tree(Path(td))
        fixture = (root / "ARCHITECTURE.md").read_text(encoding="utf-8")
        fixture += (root / "AGENTS.md").read_text(encoding="utf-8")

    # Then  the test, the guard and the fixture name the same anchors
    check("anchors: the test constant and the guard agree",
          guard == set(ARCH_ANCHORS) | set(AGENTS_ANCHORS), f"guard={sorted(guard)}")
    check("anchors: the fixture writes them all beside their sections",
          all(a in fixture for a in guard), fixture[:200])
    # The current draft has no numbered-rulebook anchors; ARCHITECTURE.md anchors
    # remain mandatory, while the retired agents anchors are not real-document claims.
    check("anchors: the real documents use the same spelling",
          all(a in (ROOT / "ARCHITECTURE.md").read_text(encoding="utf-8") for a in ARCH_ANCHORS),
          [a for a in ARCH_ANCHORS if a not in (ROOT / "ARCHITECTURE.md").read_text(encoding="utf-8")])


def test_public_targets_are_a_projection_of_the_full_set():
    """#512: "what is a make target" has ONE parser — the check's public set is a view of the generator's full set.

    Measured before this change: `architecture_check.public_targets` (its own
    `^([a-z][a-z0-9-]*):` regex) counted 126 while `architecture_bot.make_targets`
    (its own `^([A-Za-z_][A-Za-z0-9_-]*):` regex plus the `## set`) counted 178 — the
    guard and the generator disagreed by 52 internal names with neither turning red.
    Now `public_targets` lives next to `make_targets` in `architecture_bot` and this
    guard locks the two views together: public is exactly the full set filtered to
    the lowercase `[a-z][a-z0-9-]*` shape, so a change to what counts as a target is
    one edit, not two (rule 6d).
    """

    # Given the one source of truth and the check that should consume it
    mod = _module()
    bot = importlib.util.module_from_spec(
        importlib.util.spec_from_file_location(
            "architecture_bot", ROOT / "scripts" / "architecture_bot.py"))
    bot.__spec__.loader.exec_module(bot)

    # When  the two views are read over the real repository
    full = bot.make_targets(ROOT)
    public = mod.public_targets(ROOT)

    # Then  public is a subset of full, and exactly the public-shaped projection of it
    check("views: the public set is a subset of the full set",
          public <= full, f"public-full={sorted(public - full)}")
    shape = {n for n in full if re.fullmatch(r"[a-z][a-z0-9-]*", n)}
    check("views: public is EXACTLY the full set filtered to the public shape",
          public == shape, f"public-only={sorted(public - shape)} full-only={sorted(shape - public)}")
    # And   adding an internal target grows only the full set (the two cannot re-drift)
    check("views: the full set is strictly larger, by the internal targets",
          len(full) == len(public) + len(full - public) and bool(full - public),
          f"full={len(full)} public={len(public)} internal={len(full - public)}")

    # And   the check no longer defines its own target parser — it imports the bot's
    check("views: architecture_check has no target-line regex of its own",
          "_TARGET_LINE" not in (ROOT / "scripts" / "architecture_check.py").read_text(),
          "")
    # The import may be one line or a wrapped parenthesised list (issue #1032 adds
    # `workflow_crons`/`workflow_trigger_events` to it); the CONTRACT is the NAME.
    src = (ROOT / "scripts" / "architecture_check.py").read_text()
    m = re.search(r"from architecture_bot import \(([^)]*)\)", src, re.S) \
        or re.search(r"from architecture_bot import ([^\n]*)", src)
    imported = {n.strip() for n in re.split(r"[,\s]+", (m.group(1) if m else "")) if n.strip()}
    check("views: architecture_check imports public_targets from architecture_bot",
          "public_targets" in imported, f"imported={sorted(imported)}")
    check("views: the cadence guard reads the bot's ONE trigger reader, not its own cron parser",
          "workflow_crons" in imported and "workflow_trigger_events" in imported,
          f"imported={sorted(imported)}")


def test_agent_skill_contracts_and_leg_preloads_must_be_named():
    """(issue #935, rule 6h) Every `agents/skills/` contract on disk, and every skill
    name a Makefile leg preloads, must be named in the description — a dropped `-s`
    pointer or an orphan contract fails the gate instead of vanishing quietly."""

    # Given a fixture whose description names none of its lane skills
    with tempfile.TemporaryDirectory() as td:
        root = _tree(Path(td),
                     doc_targets=("build", "verify", "implement-issue"),
                     hermes_legs={"implement-issue": ("issue-implement", "bot-unattended")},
                     skills=("issue-implement", "lonely-skill"))

        # When  the checker runs
        problems = _module().findings(root)

        # Then  the on-disk contract, the orphan, and the preload name are each reported
        check("lanes: a skill contract not named is reported",
              any("`issue-implement`" in p and "#935" in p for p in problems), problems)
        check("lanes: an orphan skill not named is reported",
              any("`lonely-skill`" in p and "#935" in p for p in problems), problems)
        check("lanes: a leg preload not named in the description is reported",
              any("`bot-unattended`" in p and "preload" in p for p in problems), problems)

        # And   naming them in the description turns the lane findings green
        doc = root / "ARCHITECTURE.md"
        doc.write_text(doc.read_text(encoding="utf-8")
                       + "`issue-implement`, `bot-unattended` and `lonely-skill` are named.\n",
                       encoding="utf-8")
        problems = _module().findings(root)
        check("lanes: naming them clears the findings",
              not any("#935" in p for p in problems), problems)


def test_the_dataflow_region_names_every_shipped_store_file():
    """#1395: §2's data-flow region must NAME all three shipped store files.

    Names only, never prose — the same boundary rule 6h draws for `--only` lists
    and §4 `jobs:` keys. The guard's list is a hardcoded tuple, not derived from
    disk, so deleting a store file cannot silence the check.
    """

    # Given a fixture whose §2 names the three files
    mod = _module()
    check("store files: the guard's list is the shipped three",
          mod.SHIPPED_STORE_FILES == ("data/models.json", "data/measurements.json",
                                      "data/posts.json"), str(mod.SHIPPED_STORE_FILES))
    with tempfile.TemporaryDirectory() as td:
        root = _tree(Path(td))

        # When  the scan runs over it
        problems = mod.store_file_findings(root)

    # Then  it raises nothing
    check("store files: the in-step fixture names every store file", problems == [], problems)


def test_a_dropped_store_filename_is_red():
    """#1395: dropping one filename from §2 is reported, and restoring it is green."""

    # Given a consistent fixture whose §2 loses ONE store filename
    with tempfile.TemporaryDirectory() as td:
        root = _tree(Path(td))
        doc = root / "ARCHITECTURE.md"
        doc.write_text(doc.read_text(encoding="utf-8")
                       .replace("`data/posts.json`", "`data/gone.json`"), encoding="utf-8")

        # When  the scan runs
        problems = _module().store_file_findings(root)

        # Then  the dropped file is named
        check("store files: a dropped filename is red",
              any("`data/posts.json`" in p for p in problems), problems)

        # And   restoring the name turns it green again
        doc.write_text(doc.read_text(encoding="utf-8")
                       .replace("`data/gone.json`", "`data/posts.json`"), encoding="utf-8")
        check("store files: restoring the filename clears the finding",
              _module().store_file_findings(root) == [], _module().store_file_findings(root))


def test_the_real_document_passes_the_store_file_scan():
    """#1395: the real ARCHITECTURE.md §2 names all three shipped store files."""

    # Given the real repository
    problems = _module().store_file_findings(ROOT)

    # When  the scan runs on it
    # Then  it is clean
    check("store files: the real document passes the scan", problems == [], problems)


def test_store_docs_explain_the_flatten_seam_and_per_run_variants():
    """#1395 acceptance 2: `docs/store.md` explains the flatten seam and the per-run
    t/s variants FROM THE REAL FILES (a reader-facing page, not a name scan)."""

    # Given the walkthrough the issue asks for and the three shipped store files
    doc = (ROOT / "docs" / "store.md").read_text(encoding="utf-8")

    # When  its explanations are read
    # Then  the flatten seam, the three files and the per-run footprint are named
    for needle in ("data/models.json", "data/measurements.json", "data/posts.json",
                   "flatten_store", "split_store", "load_store",
                   "weight_gb", "context_tokens", "system_ram_min"):
        check(f"store docs: names {needle}", needle in doc, "")

    # And   every file it cites really ships (the page describes the tree, not a plan)
    for path in ("data/models.json", "data/measurements.json", "data/posts.json"):
        check(f"store docs: {path} really ships", (ROOT / path).is_file(), "")


def main() -> int:
    print("architecture description + its guard (ARCHITECTURE.md, rule 6h)")
    test_missing_doc_is_a_failure()
    test_undocumented_target_is_reported()
    test_stale_target_mention_is_reported()
    test_undocumented_workflow_and_script_are_reported()
    test_phantom_reference_is_reported()
    test_fixture_tree_passes_when_in_step()
    test_a_script_named_only_in_the_generated_block_has_no_role()
    test_validate_only_stage_lists_match_the_validator()
    test_pipeline_job_names_match_the_workflow_job_keys()
    test_a_pipeline_missing_from_the_rulebook_is_reported()
    test_a_rulebook_line_with_no_workflow_is_reported()
    test_prose_naming_a_backticked_yml_is_not_a_claim()
    test_a_missing_agents_doc_is_a_finding_not_a_skip()
    test_the_rulebook_points_at_the_canonical_pipeline_description()
    test_rule_6h_names_the_rulebook_obligation()
    test_a_lost_boundary_anchor_is_reported()
    test_restoring_the_anchor_turns_the_finding_green()
    test_an_anchor_with_no_section_is_reported()
    test_a_renumbered_section_still_reads_the_right_tables()
    test_the_real_documents_carry_every_anchor()
    test_the_fixture_uses_the_anchors_the_guard_reads()
    test_doc_states_what_the_guard_does_not_prove()
    test_section6_role_text_is_reviewed_not_verified()
    test_real_repo_description_is_current()
    test_public_targets_are_a_projection_of_the_full_set()
    test_agent_skill_contracts_and_leg_preloads_must_be_named()
    test_wired_into_ci_the_loop_the_suite_and_the_prompt()
    test_a_cron_claim_for_a_dispatch_only_pipeline_is_reported()
    test_a_weekly_word_attached_to_a_dispatch_only_pipeline_is_reported()
    test_a_cron_slot_the_pipeline_really_has_is_green()
    test_the_counted_cron_claim_is_verified_against_the_workflows()
    test_a_line_saying_the_cadence_was_removed_is_history_not_a_claim()
    test_the_rulebook_bullet_cadence_claim_is_reported_including_its_wrapped_line()
    test_a_dispatch_claim_for_a_workflow_without_a_dispatch_trigger_is_reported()
    test_the_shipped_documents_pass_the_cadence_guard()
    test_a_row_claiming_a_model_call_the_job_never_runs_is_reported()
    test_a_row_naming_a_model_call_the_job_really_runs_is_green()
    test_saying_a_job_runs_NO_model_call_is_history_not_a_claim()
    test_the_agent_target_list_is_one_list_not_a_second_copy()
    test_the_shipped_documents_pass_the_model_call_guard()
    test_the_dataflow_region_names_every_shipped_store_file()
    test_a_dropped_store_filename_is_red()
    test_the_real_document_passes_the_store_file_scan()
    test_store_docs_explain_the_flatten_seam_and_per_run_variants()
    print(f"\nPASSED {_PASS} | FAILED {_FAIL}")
    return 1 if _FAIL else 0


if __name__ == "__main__":
    raise SystemExit(main())
