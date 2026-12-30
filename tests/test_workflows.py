#!/usr/bin/env python3
"""Workflow wiring tests: refresh-bot -> qa-validate -> auto-merge.

(The fix-bot repair pipeline was retired by issue #814; its lessons below are
kept as history — `test_fix_pipeline_retired` is the guard that keeps it gone.)

Every one of these encodes a failure that actually happened in CI and that no
data test could see:

  - refresh PR authored by github-actions[bot] -> qa-validate held for a manual
    approval click (needs the owner PAT on checkout + `gh pr create`)
  - (retired, #814) a fix-bot repair pipeline dispatched before validation
    existed, without the failure report — the dispatch, the trigger suppression
    and the `bash -e` loop were all removed with the pipeline; the only agent
    repair loop left is the implementer's own (issue-bot.yml runs it)
  - nothing live-tested the search / Hermes path on a PR

Parses the REAL .github/workflows/*.yml with PyYAML.

Run:  python3 tests/test_workflows.py   or   make test
"""
from __future__ import annotations

import json
import os
import re
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
from rulebook_retirement import retire_rulebook_check, retire_rulebook_test
WF = ROOT / ".github" / "workflows"

try:
    import yaml
except ImportError:  # pragma: no cover
    print("SKIP: PyYAML not installed (it is in requirements-test.txt)")
    raise SystemExit(0)

sys.path.insert(0, str(ROOT / "scripts"))
import agent_identity as _AI  # the identity's ONE definition (issue #325)
from update_trending import SEARCH_LEGS  # noqa: E402  ('nvidia', 'metal', 'cpu', 'amd')
import pr_closure  # noqa: E402  the pipeline's OWN closure parser (issue #289)
import architecture_bot as arch_bot  # noqa: E402  the ONE Makefile target scan (issue #752)
import check_workflow_guards as scan_guards  # noqa: E402  §6j tree-wide guard scan — the ONE implementation (issue #816)

from wiring import wired  # noqa: E402  (issues #176/#192)

PAT = "secrets.FIXBOT_DISPATCH_TOKEN"
# The reviewer steps that consume the issue thread are gated on it (issue #344).
THREAD_GATE = "steps.iss.outputs.review == 'true' && steps.thread.outcome == 'success'"
_PASS = 0
_FAIL = 0


@retire_rulebook_check
def check(name, cond, detail: object = ""):
    global _PASS, _FAIL
    if cond:
        _PASS += 1
        print(f"  ok  {name}")
    else:
        _FAIL += 1
        print(f"  FAIL {name}" + (f"  [{detail}]" if detail else ""))


def load(name: str) -> dict:
    d = yaml.safe_load((WF / name).read_text())
    # PyYAML (YAML 1.1) parses the bare key `on` as boolean True
    if True in d and "on" not in d:
        d["on"] = d.pop(True)
    return d


def json5_to_json(text: str) -> str:
    """Reduce the JSON5 subset used by renovate.json5 to strict JSON text.

    Removes `//` and `/* */` comments and trailing commas while respecting
    string literals (including escaped quotes). The `.json5` extension is
    deliberate (#716): the file carries rule-6t / #1029 `//` comments that
    strict JSON forbids and that Renovate reads natively. The host has no
    `json5` module and no network install is allowed, so this scanner is the
    whole dependency; the guard parses the REAL file with `json.loads` on its
    output instead of substring-matching it (issue #1870).
    """
    out: list[str] = []
    i, n = 0, len(text)
    in_string = escaped = False
    while i < n:
        ch = text[i]
        if in_string:
            out.append(ch)
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                in_string = False
            i += 1
            continue
        if ch == '"':
            in_string = True
            out.append(ch)
            i += 1
            continue
        if ch == "/" and i + 1 < n and text[i + 1] == "/":
            i += 2
            while i < n and text[i] not in "\r\n":
                i += 1
            continue
        if ch == "/" and i + 1 < n and text[i + 1] == "*":
            i += 2
            while i + 1 < n and not (text[i] == "*" and text[i + 1] == "/"):
                i += 1
            i = min(i + 2, n)
            continue
        if ch == ",":
            j = i + 1
            while j < n and text[j] in " \t\r\n":
                j += 1
            if j < n and text[j] in "}]":
                i += 1
                continue
        out.append(ch)
        i += 1
    return "".join(out)


def steps(job: dict) -> list[dict]:
    return job.get("steps", [])


def step(job: dict, needle: str) -> dict:
    for s in steps(job):
        if needle.lower() in s.get("name", "").lower():
            return s
    return {}


def run_text(job: dict) -> str:
    return "\n".join(s.get("run", "") for s in steps(job))


def test_refresh_bot():
    wf = load("refresh-bot.yml")
    search = wf["jobs"]["search"]
    agg = wf["jobs"]["aggregate"]
    check("refresh: search matrix is exactly the search legs nvidia/metal/cpu/amd",
          search["strategy"]["matrix"]["backend"] == list(SEARCH_LEGS),
          search["strategy"]["matrix"])
    order = [s.get("run", "").strip() for s in steps(search) if s.get("run")]
    def idx(sub):
        return next((i for i, r in enumerate(order) if sub in r), -1)
    check("refresh: NO live lightbrd reachability probe (#1278/#1279)",
          "_search-smoke" not in order and "make search-smoke" not in order, order)
    check("refresh: hermes routing smoke runs before the search",
          0 <= idx("make hermes-smoke") < idx("make search-"), order)
    check("refresh: model-caps check runs before the search",
          0 <= idx("make model-caps") < idx("make search-"), order)
    check("refresh: engine-check reports unregistered engines right AFTER each search (#73)",
          0 <= idx("make search-") < idx("make engine-check"), order)
    agg_order = [s.get("run", "").strip() for s in steps(agg) if s.get("run")]
    ec = next((i for i, r in enumerate(agg_order) if "make engine-check" in r), -1)
    mg = next((i for i, r in enumerate(agg_order) if "make merge-fetch" in r), -1)
    check("refresh: aggregate runs engine-check before the merge (#73)", 0 <= ec < mg, agg_order)
    checkout = step(agg, "checkout")
    check("refresh: aggregate checkout uses the owner PAT (push as owner)",
          PAT in str(checkout.get("with", {}).get("token", "")), checkout)
    pr = step(agg, "open PR")
    check("refresh: PR is created with the owner PAT (no approval gate)",
          PAT in str(pr.get("env", {}).get("GH_TOKEN", "")), pr.get("env"))
    check("refresh: does NOT dispatch any repair pipeline (qa-validate dispatches none either, #814)",
          "gh workflow run" not in run_text(agg), "")
    check("refresh: aggregate runs even if a search leg failed", "always()" in str(agg.get("if", "")), agg.get("if"))
    crons = [c.get("cron", "") for c in (wf["on"].get("schedule") or [])]
    check("refresh: two weekly Wednesday schedule slots (GitHub delays/drops scheduled runs)", len(crons) >= 2, crons)
    check("refresh: a backup slot off the top of the hour (minute != 0)",
          any(c.split()[0] not in ("0", "00", "*") for c in crons if c), crons)


def test_the_refresh_search_job_forwards_every_credential_its_leg_uses():
    """Issue #363: the search job set NOUS/FIRECRAWL/TYPESAFE and NOT `HF_TOKEN`.

    The legs record a Hugging Face link for every model (rule 5b), and an
    unauthenticated `huggingface.co` API call is rate-limited, so a gated repo read as
    missing and the leg wrote the marketing name — the dead-link class #333 fixed at
    ingest, one level up where no ingest guard can see it. `AGENT_SHELL_KEYS` forwards a
    credential only when the JOB sets it, so the agent's shell never had the token.

    The set of credentials a leg uses is DECLARED ONCE, by the pre-flight that proves them
    (`_search-preflight` -> `AGENT_SHELL_CHECK_KEYS="FIRECRAWL_API_KEY HF_TOKEN"`). This
    test reads that list and requires the job that runs the leg to set each name from a
    repository secret: a credential dropped from the job env, and a pre-flight narrowed
    back to the Firecrawl key alone, both fail here.
    """
    make = (ROOT / "Makefile").read_text()
    # `#712 Slice 5 gave the pre-flight a `python-env-image` prerequisite, so tolerate a target
    # line that carries one before the recipe block.
    pre = re.search(r"\n_search-preflight:[^\n]*\n((?:\t.*\n)+)", make)
    declared = re.search(r'AGENT_SHELL_CHECK_KEYS="([A-Z_ ]+)"', pre.group(1)) if pre else None
    keys = declared.group(1).split() if declared else []
    check("refresh: the pre-flight declares the credentials the leg uses, and proves them",
          keys != [], pre.group(1) if pre else "")
    for k in ("FIRECRAWL_API_KEY", "HF_TOKEN"):
        check(f"refresh: the pre-flight proves {k} in the AGENT's shell before the agent starts",
              k in keys, keys)

    wf = load("refresh-bot.yml")
    search = wf["jobs"]["search"]
    check("refresh: the search job is the job that runs the leg",
          "make search-${{ matrix.backend }}" in run_text(search), run_text(search)[:200])
    env = search.get("env") or {}
    for k in keys:
        check(f"refresh: the search job env sets {k} by NAME from the repository secret",
              str(env.get(k, "")).strip() == f"${{{{ secrets.{k} }}}}", env)
    # The aggregate job runs the link-validating QA pass on the same data; it already
    # carried the token and must keep it (this fix must not MOVE the credential out).
    agg_env = wf["jobs"]["aggregate"].get("env") or {}
    check("refresh: the aggregate job still carries HF_TOKEN (the link-validating QA pass needs it)",
          str(agg_env.get("HF_TOKEN", "")).strip() == "${{ secrets.HF_TOKEN }}", agg_env)


def test_the_rebuild_decision_is_one_tested_unit():
    """Issue #208: `refresh-bot` reads the decision, it does not compute it.

    The rule ("Sunday, or a missing tag, or forced") used to be inline shell in
    TWO steps of this workflow, where no test could reach it — and the class has
    already cost this repo a silent stale toolchain (#135). It now comes from
    `make rebuild-decision` -> `scripts/ensure_image.py decide`, driven branch by
    branch in `tests/test_ensure_image.py`.
    """

    # Given the workflow and the script that owns the rule
    text = (WF / "refresh-bot.yml").read_text()
    script = (ROOT / "scripts" / "ensure_image.py").read_text()
    make = (ROOT / "Makefile").read_text()
    code_lines = [l for l in text.splitlines() if not l.lstrip().startswith("#")]

    # When  its decision steps are read
    wf_doc = load("refresh-bot.yml")
    all_steps = [s for j in wf_doc["jobs"].values() for s in j.get("steps", [])]
    decision_steps = [s for s in all_steps if "make rebuild-decision" in str(s.get("run", ""))]
    consumed = sorted(set(re.findall(r"steps\.decide\.outputs\.([a-z_]+)", text)))

    # Then  the decision is one target, with no probe left inline…
    check("refresh: both decision steps run `make rebuild-decision`",
          len(decision_steps) == 2, [s.get("name", "") for s in decision_steps])
    check("refresh: no inline `docker manifest inspect` remains",
          not any("docker manifest inspect" in l for l in code_lines),
          [l for l in code_lines if "docker manifest inspect" in l])
    check("refresh: no inline `date +%u` remains (the Makefile owns the clock)",
          not any("date +%u" in l for l in code_lines),
          [l for l in code_lines if "date +%u" in l])
    check("make: the target exists and calls the one script",
          re.search(r"^rebuild-decision:", make, re.M) is not None
          and "ensure_image.py decide" in make, "")
    make_code = [l for l in make.splitlines() if not l.lstrip().startswith("#")]
    # A failed decision must not be a GREEN step whose $GITHUB_OUTPUT is empty — every
    # build below is gated on those outputs, so the toolchain would silently stop
    # rebuilding. Two shapes satisfy that, and issue #346 retired the first:
    #   * `make … | tee … >> $GITHUB_OUTPUT` + `set -o pipefail` — the old shape; it also
    #     copied the whole stream (incl. make's echoed recipe) into the log and the
    #     output file, which is what killed the implementer's verdict step.
    #   * `OUT=$(make …)` + a bare assignment, then parsed `key=value` — the shape now.
    #     `bash -e` is the runner's default, so a non-zero command aborts the step.
    # The step must therefore CAPTURE and PARSE, and must not swallow the status.
    check("refresh: every decision step captures the output and writes parsed key=value",
          len(decision_steps) == 2
          and all("OUT=$(make rebuild-decision" in s.get("run", "")
                  and ">> \"$GITHUB_OUTPUT\"" in s.get("run", "")
                  and "| tee" not in s.get("run", "")
                  for s in decision_steps),
          [s.get("run", "")[:80] for s in decision_steps])

    check("make: the clock is read once, in the Makefile (never in a workflow)",
          sum("date +%u" in l for l in make_code) == 1,
          [l for l in make_code if "date +%u" in l])

    # …and every output the workflow CONSUMES is one the script PRINTS (this is the
    # cross-check that catches a renamed key: `tag` vs `openspec_tag`).
    printed = sorted(set(re.findall(r'^\s+"([a-z_]+)":', script, re.M)))
    missing = [o for o in consumed if o not in printed]
    check("refresh: every consumed decide output is printed by the script",
          missing == [], f"consumed={consumed} missing={missing}")

    # And the decision reaches the jobs that act on it.
    wf = load("refresh-bot.yml")
    check("refresh: the build job consumes built/test_built/base_tag/test_tag",
          {"built", "test_built", "base_tag", "test_tag"} <= set(consumed), consumed)
    check("refresh: the openspec job consumes publish_openspec and openspec_tag",
          {"publish_openspec", "openspec_tag"} <= set(consumed), consumed)
    check("refresh: the openspec build is gated on publish_openspec == 'yes' (missing tag builds; current tag skips) — same polarity as built (issue #989)",
          "publish_openspec == 'yes'" in step(wf["jobs"]["openspec-image"], "Build + push the OpenSpec image").get("if", "")
          and "publish_openspec == 'no'" in step(wf["jobs"]["openspec-image"], "already current").get("if", ""),
          [s.get("if", "") for s in steps(wf["jobs"]["openspec-image"])])
    check("refresh: the base build is gated on built",
          "steps.decide.outputs.built == 'yes'" in text, "")


def test_qa_validate():
    wf = load("qa-validate.yml")
    jobs = wf["jobs"]
    pr_paths = wf["on"]["pull_request"].get("paths", [])
    check("qa: workflow-only PRs are validated too (no !.github/** exclusion)",
          "!.github/**" not in pr_paths, pr_paths)
    v = run_text(jobs["validate"])
    for t in ("make validate", "make validate-search", "make validate-mapped", "make test"):
        check(f"qa: validate job runs `{t}`", t in v, "")
    check("qa: validate job has no network-dependent targets",
          "validate-fetch" not in v and "smoke" not in v, v)
    live = run_text(jobs.get("live-smoke", {}))
    # Owner directive (#1278/#1279): NO lightbrd reachability probe in CI at all —
    # it timed out and cancelled live-smoke at 25m. The probe survives offline.
    check("qa: live-smoke has NO search reachability probe (#1278/#1279)",
          "make search-smoke" not in live and "_search-smoke" not in live, live[-200:])
    # (owner directive 2026-11-15, issue #1029) the main CI pipeline runs TESTS ONLY:
    # `make hermes-smoke` was REMOVED from live-smoke — no real model call gates a merge.
    check("qa: NO hermes-smoke step (no LLM call in main CI, #1029)",
          "hermes-smoke" not in live, live[-160:])
    whole = "\n".join(run_text(j) for j in jobs.values())
    # The banned tokens are the agent/LLM entry points (rule 6p). The live
    # lightbrd reachability probe is also banned from CI (#1278/#1279).
    check("qa: the pipeline calls NO agent/LLM target anywhere",
          not any(t_ in whole for t_ in ("hermes-smoke", "implement-issue", "review-issue",
                                         "fix_loop", "make fix ", "make fix\n",
                                         "hermes -z", "make search-nvidia", "make search-metal",
                                         "make search-cpu", "make search-amd")), "")
    check("qa: live model-caps check", "make model-caps" in live, "")
    # Owner directive (2026-12-10, issue #1922): the live network fetch was
    # REPLACED by an OFFLINE data-store existence check. live-smoke must run
    # `make verify-store-exists` and NOT the network-bound live scrape, so a
    # mirror outage can never redden a PR again (issue #1919 class).
    check("qa: live-smoke runs the OFFLINE store-existence check, not the network fetch (#1922)",
          "make verify-store-exists" in live and "make validate-fetch" not in live, live[-200:])
    # Issue #814: the fix-bot repair pipeline was RETIRED. qa-validate dispatches
    # no repairer: a red validate stays red, and its qa-report artifact is the handoff.
    # (Its OWN `on: workflow_dispatch:` trigger — a human re-running validation — is
    # not a dispatch to anything; only dispatch CALLS inside job steps count.)
    calls = [f"{n}: {str(s.get('run', ''))[:80]}"
             for n, j in jobs.items() for s in (steps(j) or [])
             if "gh workflow run" in str(s.get("run", ""))
             or "actions/workflows/" in str(s.get("run", ""))]
    check("qa: qa-validate dispatches no pipeline (issue #814)", not calls, calls)
    check("qa: qa-validate names no fix-bot job or pipeline (the PAT secret name survives)",
          "fix-bot" not in str(wf), "a retired pipeline is still named")


def test_index_repair_job_is_the_event_driven_keeper_for_a_red_master_index_gate():
    """#304 (rule 6q/6f): a merged PR archives its OpenSpec change, so the
    push-to-master `validate` goes red at `openspec-check` with NO PR-side
    repairer, and auto-merge stays blocked repo-wide while a Wednesday-only
    keeper sits idle (measured 2026-11-12: pushes 28f2cd3, ce57e9b). qa-validate
    grows an `index-repair` job that runs ONLY after a red validate on a
    push-to-master run, asks the script for the verdict (rule 6d — the workflow
    re-decides nothing), and lands the regenerated index as a keeper PR only when
    the verdict is index-only and only when nothing but the index changed."""
    wf = load("qa-validate.yml")
    job = wf["jobs"].get("index-repair")
    check("qa: index-repair job exists", job is not None, sorted(wf["jobs"]))
    if not job:
        return
    needs = job["needs"] if isinstance(job["needs"], list) else [job["needs"]]
    check("qa: index-repair needs the guard AND validate (guard first, rule 6j)",
          needs == ["guard", "validate"], needs)
    text = run_text(job)
    check("qa: index-repair classifies through the make target (rule 6m)",
          "make openspec-index-repair" in text, "")
    check("qa: a refuse-to-classify exits 2 loudly",
          "exit 2" in text and "could not classify" in text, text[:400])
    gate = str(job.get("if", ""))
    check("qa: a keeper PR lands only on a FAILED push to master (event-driven, rule 6q)",
          "failure()" in gate and "github.event_name == 'push'" in gate
          and "refs/heads/master" in gate, gate)
    # Issue #1634: `--check` only WARNs inside MAX_OPENSPEC_INDEX_DRIFT and exits 0,
    # so a drifted-but-green push left this keeper asleep and the drift compounded.
    # The trigger now also fires on the drift REPORT the validate job publishes.
    check("qa: the keeper ALSO wakes on a green push whose validate reported drift (issue #1634)",
          "needs.validate.outputs.index_drift != '0'" in gate, gate)
    check("qa: validate publishes that drift key for the keeper to read",
          "index_drift" in str(wf["jobs"]["validate"].get("outputs", {})), "")
    check("qa: a keeper PR never lands on a PR event (no recursive repair of its own PR)",
          "pull_request" not in str(job), str(job)[:600])
    check("qa: the body is composed by the Makefile, not the workflow (rule 6d)",
          "BODY_TARGET=openspec-index-repair-pr-body" in text
          and 'BODY_ARGS="$BODY_ARGS"' in text
          and 'MASTER_SHA=$MASTER_SHA RUN_URL=$RUN_URL' in text, text[:700])
    # Issue #1651: the keeper must pass the cited run's REAL conclusion to the body
    # seam — a red `validate` or a GREEN one that only reported drift. The workflow
    # publishes both signals through the ONE `validate` output it already reads.
    step = next((s for s in job.get("steps") or []
                 if "openspec-index-repair-pr-body" in str(s.get("run") or "")), {})
    step_env = step.get("env") or {}
    check("qa: the keeper forwards the run conclusion to its body seam (#1651)",
          "RUN_GREEN" in step_env and "INDEX_DRIFT" in step_env
          and "needs.validate.result" in str(step_env.get("RUN_GREEN", ""))
          and "needs.validate.outputs.index_drift" in str(step_env.get("INDEX_DRIFT", ""))
          and "RUN_GREEN=$RUN_GREEN" in text, str(step_env)[:400])
    check("qa: the land step goes through the ONE keeper seam (rule 6d, issue #869; "
          "#1339: both generated files owned so the keeper is green on both gates)",
          "make keeper-pr" in text and 'FILE="OPENSPEC.md ARCHITECTURE.md"' in text
          and "BRANCH_PREFIX=ci/openspec-index-repair" in text, text[:700])
    check("qa: the branch shape carries no issue number (the #852 discriminator stays inert); "
          "the timestamp is stamped by the seam, not the shell (issue #869)",
          "BRANCH_PREFIX=ci/openspec-index-repair" in text and "$(date" not in text, text[:700])
    check("qa: it commits as the repo agent (rule 3f; the seam applies agent_identity, "
          "the step carries no inline identity)",
          "git config" not in text and "make git-identity" not in text, text[:700])
    check("qa: only the generated index may land (the seam refuses a wider drift — "
          "tests/test_keeper_pr.py pins the refusal)",
          "git switch -c" not in text and "git status --porcelain" not in text
          and "git diff --quiet" not in text, text[:700])
    check("qa: index-repair never merges and never pushes master (rules 1/6e)",
          "gh pr merge" not in text and "push origin master" not in text
          and "--admin" not in text, "")
    perms = job.get("permissions", {})
    check("qa: index-repair holds only what it writes",
          perms.get("contents") == "write" and perms.get("pull-requests") == "write",
          perms)


def test_keeper_dedup_counts_only_mergeable_keepers():
    """#960 (rule 6q): measured on run 43610043055 (push aec1410; master red at
    `openspec-index-check` 15:40:27Z), the `index-repair` keeper job ended green
    WITHOUT filing a keeper PR — its dedup counted an open keeper by branch
    prefix alone, and the only match was PR #956 with `mergeStateStatus=DIRTY`:
    a conflicting keeper builds no merge commit and lands nothing, yet it
    suppressed the very repair the red needed, repo-wide. Only a keeper that CAN
    land may suppress a new one; a MERGEABLE open keeper must still suppress,
    or every failed push would spam a fresh keeper beside a working one."""
    wf = load("qa-validate.yml")
    for name, prefix in (
        ("index-repair", "ci/openspec-index-repair"),
        ("architecture-repair", "ci/architecture-block-repair"),
    ):
        job = wf["jobs"].get(name)
        check(f"qa: {name} exists to hold its keeper dedup", job is not None,
              sorted(wf["jobs"]))
        if not job:
            continue
        text = run_text(job)
        check(f"qa: {name} delegates the dedupe to the ONE seam instead of re-spelling it (#869)",
              "DEDUPE=1" in text and f"BRANCH_PREFIX={prefix}" in text
              and "gh pr list" not in text and "mergeStateStatus" not in text, text[:800])
    invalid = wf["jobs"].get("invalid-change-repair")
    check("qa: invalid-change-repair exists to hold its keeper dedup (#962)",
          invalid is not None, sorted(wf["jobs"]))
    if invalid:
        invalid_text = run_text(invalid)
        check("qa: invalid-change-repair dedup reads mergeStateStatus beside the branch prefix (#960)",
              "--json headRefName,mergeStateStatus" in invalid_text
              and 'startswith("ci/openspec-invalid-change-repair-")' in invalid_text
              and '. != "DIRTY"' in invalid_text and '. != "CONFLICTING"' in invalid_text,
              invalid_text[:800])
        check("qa: invalid-change-repair names the UNMERGEABLE keeper it refused to honour (#960)",
              "UNMERGEABLE" in invalid_text, invalid_text[:800])
        check("qa: invalid-change-repair suppresses only beside a MERGEABLE open keeper (#960)",
              "A mergeable" in invalid_text and "already open" in invalid_text, invalid_text[:800])
    keeper_src = (ROOT / "scripts" / "keeper_pr.py").read_text()
    check("keeper seam reads mergeStateStatus beside the branch prefix (#960)",
          "number,headRefName,headRefOid,mergeStateStatus" in keeper_src
          and '"DIRTY", "CONFLICTING"' in keeper_src, "")
    check("keeper seam names the UNMERGEABLE keeper it refused to honour (#960)",
          "UNMERGEABLE" in keeper_src, "")
    check("keeper seam suppresses only beside a LIVE open keeper (#960, #1303)",
          "a live keeper pr" in keeper_src.lower() and "already open" in keeper_src, "")


def test_architecture_repair_job_is_the_sibling_keeper_for_a_red_master_architecture_gate():
    """#861 (rule 6q/6h): a merged PR that moved a target, script or job without
    `make architecture-refresh` staleness-reds the push-to-master `validate` at
    `architecture-check` with NO PR-side repairer, and auto-merge stays blocked
    repo-wide while the Wednesday-only keeper sits idle (measured after merge
    91eb093). qa-validate grows `architecture-repair`, the exact sibling of
    `index-repair`: it asks the script for the verdict (rule 6d — the workflow
    re-decides nothing), and lands a keeper PR only when the verdict is
    block-only and only when nothing but ARCHITECTURE.md changed."""
    wf = load("qa-validate.yml")
    job = wf["jobs"].get("architecture-repair")
    check("qa: architecture-repair job exists", job is not None, sorted(wf["jobs"]))
    if not job:
        return
    needs = job["needs"] if isinstance(job["needs"], list) else [job["needs"]]
    check("qa: architecture-repair needs the guard AND validate (guard first, rule 6j)",
          needs == ["guard", "validate"], needs)
    text = run_text(job)
    check("qa: architecture-repair classifies through the make target (rule 6m)",
          "make architecture-block-repair" in text, "")
    check("qa: a refuse-to-classify exits 2 loudly",
          "exit 2" in text and "could not classify" in text, text[:400])
    gate = str(job.get("if", ""))
    check("qa: a keeper PR lands only on a FAILED push to master (event-driven, rule 6q)",
          "failure()" in gate and "github.event_name == 'push'" in gate
          and "refs/heads/master" in gate, gate)
    check("qa: a keeper PR never lands on a PR event (no recursive repair of its own PR)",
          "pull_request" not in str(job), str(job)[:600])
    check("qa: the body is composed by the Makefile, not the workflow (rule 6d)",
          "BODY_TARGET=architecture-block-repair-pr-body" in text
          and 'BODY_ARGS="MASTER_SHA=$MASTER_SHA RUN_URL=$RUN_URL"' in text, text[:700])
    check("qa: the land step goes through the ONE keeper seam (rule 6d, issue #869; "
          "#1339: both generated files owned so the keeper is green on both gates)",
          "make keeper-pr" in text and 'FILE="OPENSPEC.md ARCHITECTURE.md"' in text
          and "BRANCH_PREFIX=ci/architecture-block-repair" in text, text[:700])
    check("qa: the branch shape carries no issue number (the #852 discriminator stays inert); "
          "the timestamp is stamped by the seam, not the shell (issue #869)",
          "BRANCH_PREFIX=ci/architecture-block-repair" in text and "$(date" not in text, text[:700])
    check("qa: it commits as the repo agent (rule 3f; the seam applies agent_identity, "
          "the step carries no inline identity)",
          "git config" not in text and "make git-identity" not in text, text[:700])
    check("qa: only the generated block may land (the seam refuses a wider drift — "
          "tests/test_keeper_pr.py pins the refusal)",
          "git switch -c" not in text and "git status --porcelain" not in text
          and "git diff --quiet" not in text, text[:700])
    check("qa: its dedupe goes through the seam with DEDUPE=1 and re-spells nothing in "
          "the shell (issue #869; the loud-failure exit 2 is pinned by tests/test_keeper_pr.py)",
          "set -euo pipefail" in text and "DEDUPE=1" in text
          and "gh pr list" not in text, text[:700])
    check("qa: architecture-repair never merges and never pushes master (rules 1/6e)",
          "gh pr merge" not in text and "push origin master" not in text
          and "--admin" not in text, "")
    perms = job.get("permissions", {})
    check("qa: architecture-repair holds only what it writes",
          perms.get("contents") == "write" and perms.get("pull-requests") == "write",
          perms)


def test_invalid_change_repair_job_is_the_sibling_keeper_for_an_incomplete_active_change():
    """#962 (rule 6q/6h): an ACTIVE change that reached master incomplete (a proposal, no
    capability spec, no task checklist) reds the push-to-master `validate` at
    `openspec-check` while `OPENSPEC.md` is current, so `index-repair` answers `DRIFT=none`
    and the red has a named cause with no named repairer (measured on run 43610043055).
    qa-validate grows `invalid-change-repair`, the sibling keeper for that shape: it asks the
    script for the verdict (rule 6d — the workflow re-decides nothing), and lands a keeper PR
    only when the verdict is `REPAIR=archived` and only when the archive move plus the
    regenerated index is all that changed — a keeper archives an incomplete change, it never
    writes the spec or the task list it is missing (rule 2)."""
    wf = load("qa-validate.yml")
    job = wf["jobs"].get("invalid-change-repair")
    check("qa: invalid-change-repair job exists", job is not None, sorted(wf["jobs"]))
    if not job:
        return
    needs = job["needs"] if isinstance(job["needs"], list) else [job["needs"]]
    check("qa: invalid-change-repair needs the guard AND validate (guard first, rule 6j)",
          needs == ["guard", "validate"], needs)
    text = run_text(job)
    check("qa: invalid-change-repair classifies through the make target (rule 6m)",
          "make openspec-invalid-change-repair" in text, "")
    check("qa: a refuse-to-classify exits 2 loudly",
          "exit 2" in text and "could not classify" in text, text[:400])
    check("qa: the index-only shape is left to the index keeper (one verdict seam)",
          "REPAIR=none" in text and "index-repair owns" in text, text[:600])
    gate = str(job.get("if", ""))
    check("qa: a keeper PR lands only on a FAILED push to master (event-driven, rule 6q)",
          "failure()" in gate and "github.event_name == 'push'" in gate
          and "refs/heads/master" in gate, gate)
    check("qa: a keeper PR never lands on a PR event (no recursive repair of its own PR)",
          "pull_request" not in str(job), str(job)[:600])
    check("qa: the body is composed by the Makefile, not the workflow (rule 6d)",
          "make openspec-invalid-change-repair-pr-body MASTER_SHA=" in text, "")
    check("qa: the branch shape carries no issue number (the #852 discriminator stays inert)",
          "ci/openspec-invalid-change-repair-$(date -u +%Y%m%dT%H%M%SZ)" in text, "")
    check("qa: it commits as the repo agent (rule 3f)", "make git-identity" in text, "")
    check("qa: only the archive move + regenerated index may land (a wider drift is refused)",
          "refusing to land" in text and "git diff --quiet -- OPENSPEC.md" in text
          and "openspec/changes" in text, "")
    check("qa: its dedupe read shares the keeper step's loud-failure shell and keys on the "
          "exact branch prefix",
          "set -euo pipefail" in text
          and 'startswith("ci/openspec-invalid-change-repair-")' in text, "")
    check("qa: invalid-change-repair never merges and never pushes master (rules 1/6e)",
          "gh pr merge" not in text and "push origin master" not in text
          and "--admin" not in text, "")
    perms = job.get("permissions", {})
    check("qa: invalid-change-repair holds only what it writes",
          perms.get("contents") == "write" and perms.get("pull-requests") == "write", perms)


def test_qa_validate_header_points_at_pinned_action_howto():
    """#739 (#714 Slice 3): the qa-validate header comment points operators at
    the README 'Bumping a pinned GitHub Action' section (the guard runs in this
    workflow), so the guard is both enforcement AND a documented workflow."""
    text = (WF / "qa-validate.yml").read_text()
    check("qa: header notes refs are pinned to immutable SHAs",
          "pinned to an immutable 40-hex" in text, "")
    check("qa: header points at the README bump section",
          '"Bumping a pinned GitHub Action" in README.md' in text, "")


def _run_issue_pr_step(issue: str = "376") -> tuple[int, str, str, str]:
    """Execute the REAL issue-bot "Open the PR" step with a stub `gh`.

    Returns (rc, output, the argv gh was called with, the body file it was given).
    The body is what GitHub parses, so it — not the workflow text — is the claim.

    The step now COMPOSES its body through `make pr-body` (issue #287), so it is executed
    in the checkout — the real Makefile recipe and the real composer run — with only `gh`
    (an external system) stubbed. `pr-body.md` is gitignored and removed afterwards.
    """
    import os
    import shutil
    import subprocess
    import tempfile
    pr = step(load("issue-bot.yml")["jobs"]["implement"], "Open the PR")
    td = Path(tempfile.mkdtemp())
    try:
        bin_ = td / "bin"
        bin_.mkdir()
        gh = bin_ / "gh"
        gh.write_text(
            "#!/bin/sh\n"
            'printf "%s\\n" "$*" >> "$TD/gh.log"\n'
            'prev=""\n'
            'for a in "$@"; do\n'
            '  [ "$prev" = "--body-file" ] && cp "$a" "$TD/body.md"\n'
            '  prev="$a"\n'
            "done\n"
            'echo "https://example.invalid/pull/1"\n')
        gh.chmod(0o755)
        env = dict(os.environ, PATH=f"{bin_}{os.pathsep}{os.environ['PATH']}", TD=str(td),
                   ISSUE=issue, BRANCH=f"ci/data-gap-{issue}-slug", REPO="o/r",
                   GH_TOKEN="x", GITHUB_OUTPUT=str(td / "out"))
        # The step's own literal env (e.g. MAKEFLAGS, which keeps make's directory banner
        # out of the body) applies exactly as it does in the job.
        env.update({k: str(v) for k, v in (pr.get("env") or {}).items() if "${{" not in str(v)})
        p = subprocess.run(["bash", "-e", "-c", pr["run"]], cwd=ROOT, env=env,
                           capture_output=True, text=True)
        log = (td / "gh.log").read_text() if (td / "gh.log").exists() else ""
        body = (td / "body.md").read_text() if (td / "body.md").exists() else ""
        return p.returncode, p.stdout + p.stderr, log, body
    finally:
        (ROOT / "pr-body.md").unlink(missing_ok=True)
        shutil.rmtree(td, ignore_errors=True)


def test_fix_pipeline_retired():
    """Issue #814: the fix-bot repair pipeline is RETIRED, and it stays retired.

    The owner's directive: the .yml is deleted, no pipeline dispatches it, no make
    target runs it, and no secret wiring to it survives. The repo's ONLY agent
    repair loop is the implementer's own (issue-bot.yml runs scripts/fix_loop.sh).
    A re-introduced fix-bot.yml, a dispatch to it, a dispatch-capped step or a
    second pipeline running the loop all turn this red.
    """
    print("\nretired repair pipeline (issue #814)")
    check("retired: fix-bot.yml is gone from the tree",
          not (WF / "fix-bot.yml").exists(), sorted(p.name for p in WF.glob("*.yml")))

    named = [p.name for p in sorted(WF.glob("*.yml"))
             if "fix-bot.yml" in p.read_text() or "dispatch-fixbot" in p.read_text()]
    check("retired: no workflow names or dispatches the retired pipeline", not named, named)

    capped = [p.name for p in sorted(WF.glob("*.yml")) if "MAX_FIXBOT_COMMITS" in p.read_text()]
    check("retired: no workflow carries the repair dispatch cap", not capped, capped)

    mk = (ROOT / "Makefile").read_text()
    recipe_lines = [ln for ln in mk.splitlines()
                    if not ln.lstrip().startswith("#") and "fix-bot" in ln]
    check("retired: no make recipe reaches the retired pipeline", not recipe_lines, recipe_lines)

    loop_runners = [p.name for p in sorted(WF.glob("*.yml"))
                    if any("scripts/fix_loop.sh" in str(s.get("run", ""))
                           for j in (yaml.safe_load(p.read_text()) or {}).get("jobs", {}).values()
                           if isinstance(j, dict)
                           for s in (j.get("steps") or []))]
    check("retired: exactly one pipeline runs the agent fix loop — the implementer's",
          loop_runners == ["issue-bot.yml"], loop_runners)


def test_issue_bot_pr_body_actually_closes_the_issue():
    """Issue #289: the assertion was `"closes #" in pr_run` — the marker word, not
    the claim. #272's body said `Closes #271 and #276`, closed #271 and left #276
    open, and that check stayed green. The step is now RUN and its body handed to
    the same parser the pipeline uses (scripts/pr_closure.py)."""

    # Given the issue-bot PR step, executed with a stub `gh`
    rc, out, log, body = _run_issue_pr_step("376")

    # Then  it opens the PR with a body FILE (what GitHub reads)
    check("issue-bot: the PR is created with --body-file", rc == 0 and "--body-file" in log, out[-300:] or log)
    check("issue-bot: it hands gh a non-empty body", bool(body.strip()), body[:200])

    # And   that body closes EXACTLY the issue the branch implements
    problems = pr_closure.check(body, "ci/data-gap-376-slug")
    check("issue-bot: the body closes the issue it implements (no chained reference)",
          problems == [], problems)
    binds = pr_closure.closing_bindings(pr_closure.visible_text(body))
    check("issue-bot: exactly one closing keyword, binding one reference",
          binds == [(376, [376])], binds)

    # And   the assertion is not vacuous: the two shapes that broke the pipeline
    #       in reality are still refused by the same parser.
    for bad, why in (("closes #271 and #276", "a chained reference"),
                     ("closes #999", "the wrong issue")):
        check(f"issue-bot: the check would refuse {why}",
              pr_closure.check(bad, "ci/data-gap-376-slug") != [], bad)


# The remote-side rejection mirroring GitHub's own rule: a token without
# `workflow` scope may not create or update .github/workflows/**. The text is the
# real message measured on #120 (run 38509118147).
GH_WORKFLOW_HOOK = """#!/bin/sh
refusing() {
  echo "refusing to allow a Personal Access Token to create or update workflow" >&2
  echo "\\`.github/workflows/x.yml\\` without \\`workflow\\` scope" >&2
  exit 1
}
while read -r old new ref; do
  if git ls-tree -r --name-only "$new" 2>/dev/null | grep -q '^\\.github/workflows/'; then
    refusing
  fi
done
exit 0
"""

OTHER_REJECT_HOOK = """#!/bin/sh
echo "error: failed to push some refs to 'origin'" >&2
exit 1
"""


def _run_issue_push(hook: str, touch_workflow: bool) -> tuple[int, str, list[str]]:
    """Execute the REAL issue-bot commit+push script against a REAL bare remote
    whose pre-receive hook rejects like GitHub does. Returns (rc, output, files
    in the pushed commit)."""
    import os
    import shutil
    import subprocess
    import tempfile
    push = step(load("issue-bot.yml")["jobs"]["implement"], "Commit + push")
    td = Path(tempfile.mkdtemp())
    try:
        def g(*a, cwd=None):
            return subprocess.run(["git", *a], cwd=cwd, capture_output=True, text=True)
        g("init", "-q", "--bare", str(td / "remote.git"))
        hooks = td / "remote.git" / "hooks"
        hooks.mkdir(parents=True, exist_ok=True)
        (hooks / "pre-receive").write_text(hook)
        (hooks / "pre-receive").chmod(0o755)
        g("clone", "-q", str(td / "remote.git"), str(td / "wc"))
        wc = td / "wc"
        shutil.copy(ROOT / ".gitignore", wc / ".gitignore")
        # `make reset-working-files` reads the ONE list (issue #543); a clone without it
        # cannot run the real commit step.
        (wc / "scripts").mkdir(exist_ok=True)
        shutil.copy(ROOT / "scripts" / "issue_bot_working_files.txt",
                    wc / "scripts" / "issue_bot_working_files.txt")
        (wc / "data.json").write_text("{}\n")
        g("add", "-A", cwd=wc)
        g("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "base", cwd=wc)
        g("push", "-q", "origin", "HEAD:refs/heads/master", cwd=wc)
        if touch_workflow:
            (wc / ".github" / "workflows").mkdir(parents=True, exist_ok=True)
            (wc / ".github" / "workflows" / "x.yml").write_text("name: x\n")
        else:
            (wc / "data.json").write_text('{"impl": true}\n')
        # a scratch artifact the agent left behind (measured on #120)
        (wc / "AGENTS_issue-120.patch").write_text("--- a\n+++ b\n")
        bin_ = td / "bin"
        bin_.mkdir()
        (bin_ / "sudo").write_text('#!/bin/sh\nexec "$@"\n')
        (bin_ / "sudo").chmod(0o755)
        # The step's ONE make call is the branch seam (rule 6n, issue #271). Run the REAL
        # implementation from the repo rather than a stand-in for it: the temp clone is a
        # real clone of a real remote, so `new --in-place` really cuts the branch there.
        (bin_ / "make").write_text(
            "#!/bin/sh\n"
            "# stub `make`: only the branch seam, mapping the target to the real script.\n"
            'case "$1" in\n'
            '  worktree-new|worktree-resume)\n'
            f'    exec python3 "{ROOT / "scripts" / "worktree_base.py"}" "${{1#worktree-}}"'
            ' --branch "$BRANCH" --in-place ;;\n'
            # Issue #500: the commit step adopts the branch and rebases it at COMMIT time.
            '  branch-adopt)\n'
            f'    exec python3 "{ROOT / "scripts" / "worktree_base.py"}" adopt'
            ' --branch "$BRANCH" ;;\n'
            '  base-rebase)\n'
            f'    exec python3 "{ROOT / "scripts" / "worktree_base.py"}" rebase'
            ' --branch "$BRANCH" ;;\n'
            # The identity seam (issue #325): the push step sets the repo-local committer
            # identity through `make git-identity`, which is a plain git config.
            '  git-identity)\n'
            '    git config user.name "Asimov Agent" && git config user.email "support@docondee.com" ;;\n'
            '  check-conflict-markers)\n'
            f'    exec python3 "{ROOT / "scripts" / "check_conflict_markers.py"}" ;;\n'
            '  reset-working-files)\n'
            f'    exec python3 "{ROOT / "scripts" / "reset_working_files.py"}" ;;\n'
            '  *)\n'
            '    echo "stub make: the push step called an unexpected target: $1" >&2; exit 2 ;;\n'
            "esac\n")
        (bin_ / "make").chmod(0o755)
        env = dict(os.environ, PATH=f"{bin_}:{os.environ['PATH']}", BRANCH="ci/data-gap-120-x",
                   ISSUE="120", GITHUB_OUTPUT=str(td / "out"), HOME=str(td))
        p = subprocess.run(["bash", "-e", "-c", push["run"]], cwd=wc, env=env,
                           capture_output=True, text=True)
        gh_out = (td / "out").read_text() if (td / "out").exists() else ""
        pushed = g("rev-parse", "--verify", "ci/data-gap-120-x", cwd=td / "remote.git")
        files = (g("show", "--name-only", "--format=", pushed.stdout.strip(), cwd=td / "remote.git").stdout.split()
                 if pushed.returncode == 0 else [])
        patch = wc / "issue-implementation.patch"
        if patch.exists():
            files.append(f"PATCH:{patch.read_text().count('diff --git')}")
        return p.returncode, p.stdout + p.stderr + gh_out, files
    finally:
        shutil.rmtree(td, ignore_errors=True)


def test_issue_bot_push_scope_rejection():
    """#120 (run 38509118147): the implementation touched .github/workflows/** and
    the push was rejected for the missing `workflow` scope — the run died at
    `git push` with no explanation on the issue. The REAL step must instead: not
    fail on that rejection, report it (scope_error), strip scratch artifacts, and
    still fail on any OTHER push error."""
    rc, out, files = _run_issue_push(GH_WORKFLOW_HOOK, touch_workflow=True)
    check("issue-push: a workflow-scope rejection does NOT fail the step", rc == 0, out[-300:])
    check("issue-push: it reports scope_error=true and pushed=false",
          "scope_error=true" in out and "pushed=false" in out, out[-300:])
    check("issue-push: nothing reached the remote",
          not [f for f in files if not f.startswith("PATCH:")], files)
    check("issue-push: the unpushed implementation is preserved as a patch artifact",
          any(f.startswith("PATCH:") and int(f.split(":")[1]) >= 1 for f in files), files)

    rc, out, files = _run_issue_push(GH_WORKFLOW_HOOK, touch_workflow=False)
    check("issue-push: a normal push still succeeds", rc == 0 and "pushed=true" in out, out[-200:])
    check("issue-push: the pushed commit carries the implementation", "data.json" in files, files)
    check("issue-push: the scratch *.patch is NOT pushed",
          not any(f.endswith(".patch") for f in files), files)

    rc, out, files = _run_issue_push(OTHER_REJECT_HOOK, touch_workflow=False)
    check("issue-push: any OTHER push failure still fails the step", rc != 0, f"rc={rc} {out[-200:]}")


def _deps(jobs: dict, name: str) -> set:
    """All jobs `name` depends on, transitively."""
    out, todo = set(), [name]
    while todo:
        n = jobs[todo.pop()].get("needs", [])
        for d in ([n] if isinstance(n, str) else n):
            if d not in out:
                out.add(d)
                todo.append(d)
    return out


def _guard_ok(run: str) -> bool:
    # Issue #816: the shape decision lives in the scanner, not in a second copy here.
    return scan_guards.guard_ok(run)


def _guard_step(wf_name: str, job: str) -> dict:
    jobs = load(wf_name)["jobs"]
    return next(st for st in steps(jobs[job]) if "guard" in st.get("name", "").lower())


def _run_guard(step: dict, event: str, actor: str, trigger: str, perms: dict) -> tuple[int, str]:
    """Execute the REAL guard script from the workflow YAML with a stub `gh`
    that answers the collaborator-permission API from `perms` (404 -> exit 1).

    Issue #816: the harness lives in scripts/check_workflow_guards.py — the CI
    stage and these tests drive the SAME code, so they can never disagree."""
    return scan_guards.run_guard_script(step["run"], event, actor, trigger, perms)


AGENT_NAME = _AI.AGENT_NAME
AGENT_EMAIL = _AI.AGENT_EMAIL


def test_every_committing_bot_job_commits_as_the_agent():
    """Issue #323: EVERY job that commits carries the repo's own agent identity.

    `github-actions[bot]` is GitHub's generic automation account, not this repo's
    agent. The repo states its only identities are Andy Holst and Asimov Agent —
    the authorship guard (`scripts/check_commit_authorship.py`, issue #317) reads
    exactly that — yet every committing bot job contradicted it. The old assertion
    named `fix-bot.yml` ALONE and only checked that some `git config` line existed,
    so a job could commit as anyone and stay green.
    """
    # Given every workflow, every job and every step that actually commits
    committing: list[tuple[str, str, str, str]] = []
    for wf in sorted(WF.glob("*.yml")):
        doc = yaml.safe_load(wf.read_text()) or {}
        if True in doc and "on" not in doc:
            doc["on"] = doc.pop(True)
        for job_name, job in (doc.get("jobs") or {}).items():
            for st in steps(job):
                run = st.get("run", "") or ""
                if "git commit" in run:
                    committing.append((wf.name, job_name, st.get("name", ""), run))

    # Then the set is non-empty (a guard that finds nothing proves nothing)…
    check("identity: the committing bot jobs are found", bool(committing), len(committing))

    # …and each one sets the agent identity, and never the generic bot account.
    for wf_name, job_name, step_name, run in committing:
        where = f"{wf_name} {job_name} / {step_name}"
        # Issue #325: the identity is consumed through ONE seam (`make git-identity`), so a new
        # committing job inherits it and a change to the address is a one-line edit — instead of
        # the same two `git config` lines hand-kept in four workflows.
        check(f"identity: {where} sets the identity through the one seam",
              "make git-identity" in run, run[:220])
        check(f"identity: {where} does not carry the identity as a literal",
              f'git config user.email "{AGENT_EMAIL}"' not in run, run[:220])
        check(f"identity: {where} does not commit as github-actions[bot]",
              "github-actions" not in run, run[:220])



def test_the_agent_identity_has_one_definition():
    """Issue #325: the identity was five hand-kept copies of one fact — the same two `git
    config` lines in four workflows plus the authorship guard's own allowed set. Nothing
    derived one from the other, so a new committing workflow copies whatever it finds."""
    check("identity: the agent email is in the allowed set",
          AGENT_EMAIL in _AI.ALLOWED_EMAILS, _AI.ALLOWED_EMAILS)
    check("identity: the agent name is in the allowed set",
          AGENT_NAME.lower() in _AI.ALLOWED_NAMES, _AI.ALLOWED_NAMES)
    # …and the guard reads the SAME definition rather than keeping its own copy.
    import check_commit_authorship as CCA
    check("identity: the authorship guard's emails ARE the one definition",
          tuple(CCA.ALLOWED_EMAILS) == tuple(_AI.ALLOWED_EMAILS), CCA.ALLOWED_EMAILS)
    check("identity: the authorship guard's names ARE the one definition",
          tuple(CCA.ALLOWED_NAMES) == tuple(_AI.ALLOWED_NAMES), CCA.ALLOWED_NAMES)
    # The workflows never spell it out.
    offenders = [f.name for f in sorted(WF.glob("*.yml"))
                 if AGENT_EMAIL in f.read_text() or f'user.name "{AGENT_NAME}"' in f.read_text()]
    check("identity: no workflow carries the identity literally", not offenders, offenders)
    # …and the seam itself exists and calls the script.
    mk = (ROOT / "Makefile").read_text()
    check("identity: `make git-identity` runs the one definition",
          "python3 scripts/agent_identity.py --git-config" in mk, "")
    check("identity: the seam is a host target (git config is host-side)",
          "git-identity:\n\t$(MAKE) _git-identity" in mk, "")


def test_owner_guards():
    """#67: every refresh-bot job is gated by a guard that allows ONLY the
    owner or a collaborator with write/maintain/admin (for the actor AND the
    triggering actor, so re-runs are covered); aggregate can't run on a
    refused guard; every guard in the tree (fix-bot's left with it, #814) is checked by the BOT_GUARDS tests."""
    wf = load("refresh-bot.yml")
    jobs = wf["jobs"]
    g = jobs.get("guard", {})
    gstep = (steps(g) or [{}])[0]
    genv = gstep.get("env", {})
    check("access: refresh-bot has a 'guard' job", bool(g), list(jobs))
    check("access: guard checks actor AND triggering_actor: owner or write+ collaborator",
          "github.actor" in str(genv.get("ACTOR")) and "github.triggering_actor" in str(genv.get("TRIGGER"))
          and "repository_owner" in str(genv.get("OWNER")) and _guard_ok(gstep.get("run", "")), genv)
    check("access: guard lets the daily schedule through", '"schedule"' in gstep.get("run", ""))
    check("access: guard uses env, not inline ${{ }} in the script (no injection)",
          "${{" not in gstep.get("run", ""))
    for name in jobs:
        if name != "guard":
            check(f"access: refresh-bot job '{name}' depends on guard", "guard" in _deps(jobs, name), _deps(jobs, name))
    cond = str(jobs["aggregate"].get("if", ""))
    check("access: aggregate requires guard success (not bare always())",
          "needs.guard.result == 'success'" in cond, cond)
    check("access: aggregate requires build success", "needs.build.result == 'success'" in cond, cond)
    conc = wf.get("concurrency", {})
    check("concurrency: refresh-bot runs queue (group set, no cancel)",
          bool(conc.get("group")) and conc.get("cancel-in-progress") is False, conc)

    # (issue #814: fix-bot's guard assertions left with the pipeline; every guard
    # still in the tree is exercised through BOT_GUARDS and the registry tests.)

#: Every bot pipeline's guard, and the job whose guard step it is (issue #238).
#: `qa-validate` is here too (issue #279): its guard admits `pull_request`/`push`
#: — repository events GitHub starts for the repo itself — and guards only the
#: 30-minute, network-bound dispatch.
BOT_GUARDS = (
    ("refresh-bot.yml", "guard"),
    ("issue-bot.yml", "guard"),
    ("issue-review-bot.yml", "guard"),
    ("publish-agent-image.yml", "guard"),
    ("qa-validate.yml", "guard"),
    ("code-review-bot.yml", "guard"),
    ("queued-alarm.yml", "guard"),
    ("pr-health.yml", "guard"),
    ("pr-closure.yml", "guard"),
    ("architecture-bot.yml", "guard"),
    ("bot-health.yml", "guard"),
    ("security-scan.yml", "guard"),  # issue #1185: the supply-chain scan sweep
)

#: Events a guard must admit WITHOUT asking who called, because GitHub starts
#: them for the repository itself (there is no caller to admit).
#: Issue #816 (rule 6d): the caller table, its permission stubs and the repository
#: events are ONE table — the CI stage's own — imported, never copied here.
REPO_EVENTS = scan_guards.REPO_EVENTS
GUARD_CALLERS = scan_guards.GUARD_CALLERS
GUARD_PERMS = scan_guards.GUARD_PERMS


def _guard_step_index(wf_name: str) -> tuple[str, int] | None:
    """(job, index) of this workflow's trigger guard, derived from the TREE.

    The shape is the one `_guard_step` already detects — a step whose NAME
    carries `guard` — but found by scanning, so a guard nobody registered is
    still FOUND instead of being invisible (issue #313).
    """
    for job_name, body in (load(wf_name).get("jobs") or {}).items():
        if not isinstance(body, dict):
            continue
        for i, st in enumerate(steps(body)):
            if "guard" in str(st.get("name", "")).lower():
                return job_name, i
    return None


def discovered_guards() -> dict[str, str]:
    """Every workflow in the tree that carries a guard step -> the job it is in."""
    found: dict[str, str] = {}
    for f in sorted(WF.glob("*.yml")):
        hit = _guard_step_index(f.name)
        if hit:
            found[f.name] = hit[0]
    return found


def _dispatchable(wf_name: str) -> bool:
    """Whether the workflow can be started by hand (`workflow_dispatch`)."""
    on = load(wf_name).get("on") or {}
    return isinstance(on, dict) and "workflow_dispatch" in on


def _has_cron(wf_name: str) -> bool:
    """Whether the workflow declares an `on.schedule` cron."""
    return re.search(r"^\s{2}schedule:\s*$", (WF / wf_name).read_text(), re.M) is not None


def test_guard_behaviour():
    """Run the REAL guard scripts of EVERY bot pipeline for every caller class
    (issue #238): the owner, a write+ collaborator AND github-actions[bot] (the bot
    itself) are allowed; a read/triage collaborator, a non-collaborator and a
    stranger re-running an owner run are refused."""
    for wf_name, job in BOT_GUARDS:
        step = _guard_step(wf_name, job)
        for event, actor, trigger, want, label in GUARD_CALLERS:
            rc, out = _run_guard(step, event, actor, trigger, GUARD_PERMS)
            verdict = "allowed" if want == 0 else "refused"
            check(f"guard {wf_name}: {label} -> {verdict}", (rc == 0) == (want == 0),
                  f"rc={rc} {out.strip()[-120:]}")


def test_guard_is_before_any_secret():
    """#259: the guard must sit before ANY secret, and the only checkable form of that is a guard
    JOB that declares no secret at all — because a job-level `env:` holding `secrets.*` is
    materialised when the JOB starts. A guard that is merely the first STEP of the
    secret-carrying job satisfies no step-level assertion and can drift further with no red
    (the original fix-bot shape: four secrets at job level, the guard a step under them)."""
    for wf_name, job in BOT_GUARDS:
        jobs = load(wf_name)["jobs"]
        g = jobs.get(job, {})
        check(f"guard {wf_name}: the guard is its own job named '{job}'", job in jobs, list(jobs))
        check(f"guard {wf_name}: the guard job declares no secret at job level",
              "secrets." not in str(g.get("env", {})), g.get("env"))
        secret_steps = [i for i, st in enumerate(steps(g)) if "secrets." in str(st)]
        check(f"guard {wf_name}: no guard step touches a secret", not secret_steps, secret_steps)
        gdeps = _deps(jobs, job) if job in jobs else {job}
        check(f"guard {wf_name}: the guard job needs nothing", not gdeps, gdeps)
        for name in jobs:
            if name != job:
                check(f"guard {wf_name}: job '{name}' runs only after the guard",
                      job in _deps(jobs, name), f"needs={jobs[name].get('needs')}")


def test_only_the_refresh_pipeline_carries_a_schedule():
    """Cadence directive (owner 2026-11-15, issue #1029): the ONLY scheduled pipeline
    is the data-trend gatherer — refresh-bot, weekly on Wednesday (`0 6 * * 3` plus the
    `43 17 * * 3` backup slot). Every other pipeline is dispatch-only: no `on.schedule`
    block at all. A pipeline that regains a cron turns this red on purpose, so the fleet
    cannot silently rot back into scheduled LLM runs — an agent-authored issue or event
    must never start a model pipeline by itself.
    """
    wf_dir = ROOT / ".github" / "workflows"
    for wf_name in sorted(p.name for p in wf_dir.glob("*.yml")):
        crons = [c.get("cron", "") for c in (load(wf_name)["on"].get("schedule") or [])]
        if wf_name == "refresh-bot.yml":
            check("cadence: refresh-bot runs twice on Wednesday (06:00 + 17:43 backup)",
                  crons == ["0 6 * * 3", "43 17 * * 3"], crons)
        else:
            check(f"cadence: {wf_name} carries NO schedule (dispatch-only, #1029)",
                  not crons, crons)


def test_renovate_json5_helper_strips_comments_and_trailing_commas_without_touching_strings():
    """The stripper is the parse guard's only dependency (issue #1870): it must
    remove both comment forms and trailing commas outside strings, but never
    eat `//` in a URL, `/*` in a value, a comma/brace inside a quoted string,
    or an escaped quote.
    """
    src = (
        '{\n'
        '  // line comment\n'
        '  "url": "https://example.com/a/*b", // trailing line comment\n'
        '  /* block comment */\n'
        '  "quoted": "a,}] // still here",\n'
        '  "esc": "say \\"hi\\" // ok",\n'
        '  "list": ["a", "b", ],\n'
        '  "obj": { "k": 1, },\n'
        '}\n'
    )
    flat = json5_to_json(src)
    check("renovate json5 helper: // and /* inside a string survive",
          "https://example.com/a/*b" in flat and "a,}] // still here" in flat, flat[:120])
    check("renovate json5 helper: line and block comments removed",
          "line comment" not in flat and "block comment" not in flat, flat[:160])
    check("renovate json5 helper: trailing commas removed outside strings",
          '"b" ]' in flat and '"k": 1 }' in flat, flat[:220])
    try:
        obj = json.loads(flat)
    except ValueError as exc:
        check("renovate json5 helper: stripped text is strict JSON", False, str(exc)[:120])
        return
    check("renovate json5 helper: stripped text is strict JSON", True)
    check("renovate json5 helper: parsed values are intact",
          obj["url"] == "https://example.com/a/*b"
          and obj["quoted"] == "a,}] // still here"
          and obj["esc"] == 'say "hi" // ok'
          and obj["list"] == ["a", "b"]
          and obj["obj"] == {"k": 1}, obj)


def test_renovate_app_config_carries_the_weekly_cadence_without_a_workflow_cron(cfg_path=None):
    """Owner ruling on #716 (path (a), answering the CONFLICT-CONFIRMED verdict):
    Renovate runs as the GitHub App, so the weekly auto-bump cadence and the
    Action-SHA / Dockerfile-version bumps live in `renovate.json5` (app-side),
    NOT in a repository workflow's `on.schedule`. Rule 6t / #1029 leaves
    refresh-bot as the ONLY workflow with a cron; a Renovate workflow carrying
    a schedule is refused. The config must PARSE as JSON5 and carry the values
    below (#1870): a syntactically broken config (stray comma, dropped brace)
    is refused even if its text still contains every expected substring.
    """
    path = Path(cfg_path) if cfg_path is not None else ROOT / "renovate.json5"
    check("renovate: app config exists at the repo root", path.is_file(), str(path))
    cfg = path.read_text(encoding="utf-8") if path.is_file() else ""
    check("renovate: app config is non-empty", bool(cfg.strip()), len(cfg))

    parsed: dict = {}
    if cfg.strip():
        try:
            candidate = json.loads(json5_to_json(cfg))
            check("renovate: app config PARSES as JSON5 (comments + trailing commas stripped)",
                  isinstance(candidate, dict), type(candidate).__name__)
            if isinstance(candidate, dict):
                parsed = candidate
        except ValueError as exc:
            check("renovate: app config PARSES as JSON5 (comments + trailing commas stripped)",
                  False, f"{type(exc).__name__}: {str(exc)[:120]}")
    else:
        check("renovate: app config PARSES as JSON5 (comments + trailing commas stripped)",
              False, "empty config")

    sched = parsed.get("schedule")
    weekly = ("every monday", "every week", "weekly", "every weekend")
    check("renovate: config declares an app-side WEEKLY schedule",
          isinstance(sched, list) and any(
              isinstance(s, str) and any(t in s.lower() for t in weekly) for s in sched), sched)
    tz = parsed.get("timezone")
    check("renovate: cadence names an explicit timezone",
          isinstance(tz, str) and bool(tz.strip()), tz)
    managers = parsed.get("enabledManagers")
    check("renovate: GitHub Actions SHA bumps are enabled",
          isinstance(managers, list) and "github-actions" in managers, managers)
    check("renovate: Dockerfile base-image bumps are enabled",
          isinstance(managers, list) and "dockerfile" in managers, managers)
    check("renovate: majors are separated and the dashboard is on",
          parsed.get("separateMultipleMajor") is True and parsed.get("dependencyDashboard") is True,
          (parsed.get("separateMultipleMajor"), parsed.get("dependencyDashboard")))

    for wf_name in sorted(p.name for p in WF.glob("*.yml")):
        raw = (WF / wf_name).read_text(encoding="utf-8")
        parsed = load(wf_name)
        crons = [c.get("cron", "") for c in (parsed["on"].get("schedule") or [])]
        renovate_wf = "renovate" in wf_name.lower() or "renovatebot/renovate" in raw
        check(f"renovate: {wf_name} carries no Renovate on.schedule (cadence is app-side)",
              not (renovate_wf and crons), crons if renovate_wf else "")


@retire_rulebook_test
def test_agents_md_forbids_an_agent_dispatching_a_pipeline():
    """Rule 6t(e) pinned at the WORDING (issue #1055, owner directive 2026-11-15): a
    Hermes/agent session never starts a CI pipeline — no `gh workflow run`, no re-run,
    no dispatched sweep — and the bot work an agent is asked to do runs ON THE HOST,
    by the agent itself (own worktree, same make targets, reviewed PR). The measured
    drift this guard exists for: an attended sweep dispatched `issue-bot.yml` five
    times in one day while the rulebook already forbade it — a rule with no test is a
    convention. Dropping or weakening any half of the clause turns this red."""
    agents = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
    clause = agents[agents.index("6t. **Cadence and LLM calls are owner-controlled"):]
    check("6t(e): the agent never starts a CI pipeline (no gh workflow run from a session)",
          "no `gh workflow run` from a session" in clause, clause[:120])
    check("6t(e): agent bot work runs ON THE HOST by the agent itself",
          "runs ON THE HOST" in clause and "the agent IS the bot, locally" in clause,
          clause[:160])
    check("6t(e): the host path names the bot targets, not a substitute ritual",
          all(name in clause for name in ("implement-issue", "review-issue",
                                          "search-*", "pr-health")),
          clause[:200])
    check("6t(e): only the human dispatch or the remaining cron fires the pipelines",
          "only the human's dispatch or the remaining cron fires them" in clause,
          clause[:200])
    check("6t(e): the pin names this very test (a rulebook pointing at a dead test is a defect)",
          "test_agents_md_forbids_an_agent_dispatching_a_pipeline" in clause)


def test_every_bot_guard_with_a_cron_has_the_schedule_bypass():
    """A cron bot's scheduled run must not depend on which identity GitHub
    attributes it to (issue #238): its guard carries the schedule bypass, and a
    scheduled run attributed to github-actions[bot] is allowed."""
    for wf_name, job in BOT_GUARDS:
        if not _has_cron(wf_name):
            continue
        step = _guard_step(wf_name, job)
        check(f"guard {wf_name}: a cron bot carries the schedule bypass",
              '"schedule"' in step["run"], step["run"][:80])
        rc, out = _run_guard(step, "schedule", "github-actions[bot]", "github-actions[bot]", GUARD_PERMS)
        check(f"guard {wf_name}: a scheduled run is allowed", rc == 0, out.strip()[-120:])


def test_the_guard_registry_is_derived_from_the_tree():
    """Issue #313: `BOT_GUARDS` must be the RECORD of the guard decision, never
    the INPUT to the tests that exercise it. A literal tuple is remembered, and
    what is remembered gets forgotten — measured: `code-review-bot.yml` and
    `queued-alarm.yml` carried guards that `ARCHITECTURE.md` described and no
    test ever ran, and `fix-bot.yml`'s entry named the `fix` job while the guard
    lived elsewhere. The suite was green through all of it, because a pipeline
    that is missing from the registry is simply not in the "N passed".

    So the tree is the input and the registry is checked against it, in BOTH
    directions: a guard nobody registered fails, and a registered pipeline that
    lost its guard fails.
    """
    discovered = discovered_guards()
    registered = dict(BOT_GUARDS)

    check("guards: the tree yields guarded pipelines (the guard is not vacuous)",
          bool(discovered), discovered)

    # Direction 1: a guarded workflow that is not registered — the guard would
    # never be exercised by any caller-class test.
    unregistered = sorted(set(discovered) - set(registered))
    check("guards: every workflow carrying a guard step is in BOT_GUARDS",
          not unregistered, unregistered)

    # Direction 2: a registered pipeline whose guard is gone.
    vanished = sorted(set(registered) - set(discovered))
    check("guards: every registered pipeline still carries its guard step",
          not vanished, vanished)

    # …and they must agree about WHICH job the guard is in (fix-bot's measured
    # drift: the registry named `fix`, the guard was not the first step of it).
    mismatched = {n: (registered[n], discovered[n])
                  for n in sorted(set(registered) & set(discovered)) if registered[n] != discovered[n]}
    check("guards: BOT_GUARDS names the job each guard is actually in",
          not mismatched, mismatched)

    # The direction that protects the keys: a workflow that can be DISPATCHED
    # must be guarded, or someone's manual start is the unguarded one.
    undefended = [f.name for f in sorted(WF.glob("*.yml"))
                  if _dispatchable(f.name) and f.name not in discovered]
    check("guards: every dispatchable workflow carries a guard", not undefended, undefended)


def _declares_repo_events(wf_name: str) -> list[str]:
    """Which repository events this workflow declares in its `on:` block."""
    on = load(wf_name).get("on") or {}
    if not isinstance(on, dict):
        return []
    return [e for e in REPO_EVENTS if e in on]


def test_a_repo_event_run_is_admitted_by_its_guard():
    """A `pull_request`/`push` run is started by GitHub for the repository
    itself — there is no caller to admit — so a pipeline that declares one must
    admit it whatever the actor (issue #279). The only such pipeline today is
    `qa-validate`, whose PRs must be validated whatever their author: a guard
    that refused them would leave every outside PR red for ever."""
    found = 0
    for wf_name, job in BOT_GUARDS:
        events = _declares_repo_events(wf_name)
        if not events:
            continue
        step = _guard_step(wf_name, job)
        for ev in events:
            found += 1
            rc, out = _run_guard(step, ev, "stranger", "stranger", {})
            check(f"guard {wf_name}: a {ev} run by a stranger is admitted", rc == 0,
                  out.strip()[-120:])
    check("a repo-event guard was found (non-vacuous)", found > 0, found)


def test_a_guarded_pipeline_gates_the_jobs_that_read_secrets():
    """The guard runs BEFORE anything reads a secret, and the jobs that carry a
    secret need it (issue #279): a guard in a parallel job — or after the first
    secret — guards nothing."""
    for wf_name, job in BOT_GUARDS:
        jobs = load(wf_name)["jobs"]
        steps_ = steps(jobs[job])
        guard_at = [i for i, s in enumerate(steps_)
                    if "guard" in str(s.get("name", "")).lower()]
        check(f"{wf_name}: the guard is the FIRST step of {job}",
              guard_at == [0], guard_at)
        if "guard" in jobs and job != "guard":
            check(f"{wf_name}: the guard job needs nothing (it runs first)",
                  not (jobs["guard"].get("needs") or []), jobs["guard"].get("needs"))
            needs = {n for n, j in jobs.items() if "guard" in (j.get("needs") or [])}
            check(f"{wf_name}: at least one job needs the guard", needs, list(jobs))
@retire_rulebook_test
def test_bot_verification_protocol_is_documented_and_guarded():
    """The one-bot-at-a-time verification protocol is a RULE, not prose
    (AGENTS.md is the rulebook, rule 2/§8): the document carries it, and the
    guard it mandates is exactly the one `BOT_GUARDS` proves for every pipeline.
    A protocol nothing can check rots the moment someone reorders a job."""
    agents = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
    # The protocol itself: one bot per cycle, and one bot at a time on the way back
    check("AGENTS.md: carries the bot verification protocol",
          "**Bot verification protocol" in agents, "")
    check("AGENTS.md: ONE bot per cycle, never several at once",
          "ONE bot per cycle, never several at" in agents, "")
    check("AGENTS.md: the fix PR carries the regression guard that catches the defect",
          "the regression guard that would" in agents, "")
    check("AGENTS.md: no PR is verified before it is MERGED",
          "until it is MERGED" in agents, "")
    check("AGENTS.md: a PR lands only through auto-merge, never --admin",
          "NEVER `--admin`" in agents, "")
    check("AGENTS.md: verification re-dispatches each bot on its own",
          "one at a time: re-dispatch each merged bot" in agents, "")
    # The guard the protocol mandates: FIRST job, actor AND triggering actor
    check("AGENTS.md: the guard is the FIRST job on BOTH actor and triggering_actor",
          "FIRST job admits" in agents and "`github.actor` and `github.triggering_actor`" in agents,
          "")
    check("AGENTS.md: the guard identity set is owner / write+ / the bot",
          "`write`/`maintain`/`admin`" in agents and "`github-actions[bot]`" in agents, "")
    # …and the machinery matches the promise: the guard is the first step of the
    # job that carries it, in EVERY pipeline the protocol names.
    for wf_name, job_name in BOT_GUARDS:
        job_steps = steps(load(wf_name)["jobs"][job_name])
        at = [i for i, s in enumerate(job_steps) if "guard" in str(s.get("name", "")).lower()]
        check(f"protocol: {wf_name}'s guard is the FIRST step of `{job_name}`", at == [0], at)


def test_nothing_pushes_master():
    for f in sorted(WF.glob("*.yml")):
        t = f.read_text()
        bad = [l.strip() for l in t.splitlines()
               if "git push" in l and ("master" in l or "main" in l)]
        check(f"no-master: {f.name} never pushes master/main", not bad, bad)
        jobs = load(f.name).get("jobs", {})
        mergers = sorted(n for n, j in jobs.items() if "gh pr merge" in run_text(j))
        allowed = ["auto-merge"] if f.name == "qa-validate.yml" else []
        check(f"no-master: {f.name} merges a PR only from qa-validate's auto-merge job",
              mergers == allowed, mergers)


def test_auto_merge():
    """Green PR -> squash-merge + delete branch. Must never merge a red, stale,
    draft or fork PR, and must merge as the owner (PAT) so master CI runs."""
    jobs = load("qa-validate.yml")["jobs"]
    am = jobs.get("auto-merge", {})
    needs = am.get("needs", [])
    needs = [needs] if isinstance(needs, str) else needs
    check("auto-merge: needs validate AND live-smoke", {"validate", "live-smoke"} <= set(needs), needs)
    cond = str(am.get("if", ""))
    check("auto-merge: only when every needed job succeeded", "success()" in cond
          and "always()" not in cond and "failure()" not in cond, cond)
    check("auto-merge: only on pull_request events", "github.event_name == 'pull_request'" in cond, cond)
    check("auto-merge: never a draft PR", "draft == false" in cond, cond)
    check("auto-merge: only same-repo PRs (no forks)", "head.repo.full_name == github.repository" in cond, cond)
    check("auto-merge: never from master/main", "'master'" in cond and "'main'" in cond, cond)
    # The merge step is the one that actually CALLS `gh pr merge` — the hold step's
    # name also carries the substring "merge" (issue #722), so find by behaviour.
    st = next(s for s in steps(am) if "gh pr merge" in s.get("run", ""))
    run = st.get("run", "")
    check("auto-merge: uses the owner PAT (GITHUB_TOKEN merge starts no master CI)",
          PAT in str(st.get("env", {}).get("GH_TOKEN", "")), st.get("env"))
    check("auto-merge: squash-merges", "gh pr merge" in run and "--squash" in run, run)
    check("auto-merge: deletes the feature branch", "--delete-branch" in run, run)
    check("auto-merge: merges only the validated head commit",
          "--match-head-commit" in run and "pull_request.head.sha" in str(st.get("env", {})), run)
    check("auto-merge: never --admin (bypasses checks)", "--admin" not in run, run)
    check("auto-merge: one merge attempt per PR at a time", bool(am.get("concurrency")), am.get("concurrency"))
    # Issue #787: a bare `--squash` composes the landed commit from the PR TITLE
    # ONLY, so master's `make commit-message-check` (pr-closure.yml push gate)
    # refused EVERY bot merge (measured run 43050329961: squash d3d4116 was the
    # title line alone, #779's `Closes` lost in transit, master permanently red).
    # The merge step must READ the merged PR's own title+body and pass BOTH to
    # `gh pr merge` (--subject / --body-file), so the squash commit carries the
    # five sections and the bound closing keyword the pattern (#771) requires.
    check("auto-merge: the merge step reads the merged PR's title and body first",
          "--json title" in run and "--json body" in run, run[:200])
    check("auto-merge: the squash commit carries the PR title (--subject)",
          "--subject" in run, run[:200])
    check("auto-merge: the squash commit carries the PR body (--body-file, never interpolated)",
          "--body-file" in run, run[:200])
    # Issue #722: a do-not-merge-labeled PR must NEVER auto-merge, however green.
    hold = step(am, "do-not-merge")
    names = [s.get("name", "") for s in steps(am)]
    hold_at = next((i for i, n in enumerate(names) if "do-not-merge" in n), -1)
    merge_at = next((i for i, n in enumerate(names) if "Squash-merge" in n), -1)
    check("auto-merge: a do-not-merge hold step exists", bool(hold), names)
    check("auto-merge: the hold runs BEFORE the squash-merge (mid-run label is still caught via if)",
          0 <= hold_at < merge_at, (hold_at, merge_at))
    hrun = hold.get("run", "")
    check("auto-merge: the hold reads the PR labels", "repos/$REPO/issues/$PR_NUM/labels" in hrun, hrun[:120])
    check("auto-merge: a labeled PR is HOLDING, not merged (clean exit, no merge call)",
          "do-not-merge" in hrun and "gh pr merge" not in hrun and "not auto-merge" in hrun.lower(), hrun[:160])
    check("auto-merge: the merge step is skipped while the hold fires (label can appear mid-run)",
          "steps.dnm-check.outputs.hold != 'true'" in str(st.get("if", "")), st.get("if"))
    # Issue #1049: auto-merge must land a merge-time-CURRENT OPENSPEC.md. A PR head
    # whose index predates the merge wave squashes a stale index that reds
    # `openspec-index-check` on the master push (keepers #1038/#1045/#1046/#1047).
    # The job's rebase seam (`make auto-merge-rebase` -> scripts/auto_merge_rebase.py)
    # must run BEFORE the squash, and the squash's `if:` must refuse the merge when
    # the seam rebased the head — the merge ref is now stale for the branch just
    # pushed, and --match-head-commit would refuse the merge anyway.
    rebase_st = step(am, "Rebase a behind-and-clean bot branch")
    rebase_at = next((i for i, n in enumerate(names)
                      if "Rebase a behind-and-clean bot branch" in n), -1)
    check("auto-merge: the rebase seam runs BEFORE the squash-merge",
          0 <= rebase_at < merge_at, (rebase_at, merge_at))
    rrun = rebase_st.get("run", "")
    check("auto-merge: the rebase seam reaches the product through make (rule 6m)",
          "make auto-merge-rebase" in rrun, rrun[:200])
    check("auto-merge: the rebase seam publishes the allowlisted rebased= key (rule 3d)",
          "rebased=" in rrun and '>> "$GITHUB_OUTPUT"' in rrun, rrun[:240])
    check("auto-merge: the rebase step sets the agent identity (it commits the index — rule 3f)",
          "make git-identity" in rrun, rrun[:120])
    check("auto-merge: the squash-merge SKIPS when the seam rebased the head (stale merge ref is never merged)",
          "steps.auto-merge-rebase.outputs.rebased != 'true'" in str(st.get("if", "")), st.get("if"))


def _run_dnm_hold(labels: list[str]) -> tuple[int, str, str]:
    """Execute the REAL auto-merge hold step's shell with a stub `gh`.

    Returns (rc, output, the GITHUB_OUTPUT value). `gh` answers the
    `/issues/<n>/labels` API from `labels` so the label-present/absent paths are
    exercised against the actual workflow step (issue #722), not a replica.
    """
    import os
    import shutil
    import subprocess
    import tempfile
    hold = step(load("qa-validate.yml")["jobs"]["auto-merge"], "do-not-merge")
    td = Path(tempfile.mkdtemp())
    try:
        if labels:
            joined = ",".join(labels)
            script = "#!/usr/bin/env bash\n" + "echo '" + joined + "'\nexit 0\n"
        else:
            script = "#!/usr/bin/env bash\necho ''\nexit 0\n"
        gh = td / "gh"
        gh.write_text(script)
        gh.chmod(0o755)
        out = td / "out"
        env = dict(os.environ, PATH=f"{td}:{os.environ['PATH']}", GH_TOKEN="x",
                   REPO="andyholst/trending-local-llms", PR_NUM="722", GITHUB_OUTPUT=str(out))
        p = subprocess.run(["bash", "-e", "-c", hold["run"]], env=env, capture_output=True, text=True)
        ghout = out.read_text() if out.exists() else ""
        return p.returncode, p.stdout + p.stderr, ghout.split("=", 1)[1].strip() if "=" in ghout else ghout.strip()
    finally:
        shutil.rmtree(td, ignore_errors=True)


def test_auto_merge_holds_a_do_not_merge_labeled_pr():
    """Issue #722: the REAL hold step holds a labeled PR and allows an unlabeled one.

    The two live incidents (#713, #719) auto-merged after advisory holds because
    the gate had no mechanical label check. This runs the exact `run:` block the
    workflow carries, against a stub `gh`, for both label states."""
    rc, out, holdval = _run_dnm_hold(["enhancement", "do-not-merge"])
    check("auto-merge-hold: a labeled PR exits 0 (a hold, not a failure)", rc == 0, f"rc={rc} {out[-200:]}")
    check("auto-merge-hold: the labeled PR reports hold=true", holdval == "true", holdval)
    check("auto-merge-hold: the labeled PR is described as holding (no merge)",
          "do-not-merge label present" in out and "not auto-merge" in out.lower(), out[-200:])
    rc, out, holdval = _run_dnm_hold(["enhancement"])
    check("auto-merge-hold: an unlabeled PR exits 0", rc == 0, f"rc={rc} {out[-200:]}")
    check("auto-merge-hold: the unlabeled PR reports hold=false (merge allowed)", holdval == "false", holdval)
    check("auto-merge-hold: the unlabeled PR is allowed to merge",
          "auto-merge allowed" in out, out[-200:])


def _run_message_hold(make_rc: int) -> tuple[int, str, str]:
    """Execute the REAL message-hold step's shell with a stub `make` on PATH.

    The stub stands in for the product call (`make pr-message-check`) and answers with the
    refusal text the seam prints, so both hold paths run against the workflow's OWN `run:`
    block (issue #1704), never a replica (rule 6m — an external stand-in only).
    """
    import os
    import shutil
    import subprocess
    import tempfile
    hold = step(load("qa-validate.yml")["jobs"]["auto-merge"], "message pattern (#1704)")
    td = Path(tempfile.mkdtemp())
    try:
        make = td / "make"
        make.write_text(
            "#!/usr/bin/env bash\n"
            "cat <<'EOF'\n"
            "[pr-message-check] REFUSED: missing required section(s): ## Why, ## What, ## How\n"
            "EOF\n"
            f"exit {make_rc}\n")
        make.chmod(0o755)
        out = td / "out"
        env = dict(os.environ, PATH=f"{td}:{os.environ['PATH']}", GH_TOKEN="x",
                   REPO="andyholst/trending-local-llms", PR_NUM="1704",
                   PR_EVENT=str(td / "event.json"), GITHUB_OUTPUT=str(out))
        p = subprocess.run(["bash", "-e", "-c", hold.get("run", "")], env=env,
                           capture_output=True, text=True)
        ghout = out.read_text() if out.exists() else ""
        return (p.returncode, p.stdout + p.stderr,
                ghout.split("=", 1)[1].strip() if "=" in ghout else ghout.strip())
    finally:
        shutil.rmtree(td, ignore_errors=True)


def test_auto_merge_holds_a_non_conforming_body():
    """Issue #1704: a body that fails `make pr-message-check` must NOT be squashed.

    Measured: run 45539207073 (push head 8184e59d / PR #1696) — the squash copied a body with
    no five sections onto master, and the push-to-master `closure` job then refused the landed
    commit, because `closure` is not a required check (rule 1 names validate + live-smoke). The
    hold runs the real gate against this run's event payload and SKIPS the merge instead of
    failing it."""
    am = load("qa-validate.yml")["jobs"]["auto-merge"]
    names = [s.get("name", "") for s in steps(am)]
    hold_at = next((i for i, n in enumerate(names) if "message pattern (#1704)" in n), -1)
    merge_at = next((i for i, n in enumerate(names) if "Squash-merge" in n), -1)
    check("auto-merge-message: a message-pattern hold step exists", hold_at >= 0, names)
    check("auto-merge-message: the hold runs BEFORE the squash-merge (a mid-run edit is caught by if)",
          0 <= hold_at < merge_at, (hold_at, merge_at))
    hold = step(am, "message pattern (#1704)")
    hrun = hold.get("run", "")
    check("auto-merge-message: the hold reaches the product through make (rule 6m)",
          "make pr-message-check" in hrun, hrun[:200])
    check("auto-merge-message: the hold reads THIS run's PR event payload",
          hold.get("env", {}).get("PR_EVENT") == "${{ github.event_path }}"
          and 'PR_EVENT="$PR_EVENT"' in hrun, hrun[:200])
    check("auto-merge-message: only the allowlisted hold= key reaches $GITHUB_OUTPUT (rule 3f)",
          hrun.count('>> "$GITHUB_OUTPUT"') == 2 and "OUT=$(make" in hrun, hrun[:300])
    st = next(s for s in steps(am) if "gh pr merge" in s.get("run", ""))
    check("auto-merge-message: the merge step is skipped while the hold fires",
          "steps.message-check.outputs.hold != 'true'" in str(st.get("if", "")), st.get("if"))
    check("auto-merge-message: every other merge-path step is gated too",
          all("steps.message-check.outputs.hold != 'true'" in str(s.get("if", ""))
              for s in steps(am) if s.get("id") in {"auto-merge-rebase", "head-check"}),
          [(s.get("id"), s.get("if")) for s in steps(am)])
    rc, out, holdval = _run_message_hold(1)
    check("auto-merge-message: a non-conforming body exits 0 (a hold, not a failure)",
          rc == 0, f"rc={rc} {out[-200:]}")
    check("auto-merge-message: the non-conforming body reports hold=true", holdval == "true", holdval)
    check("auto-merge-message: the seam's refusal text reaches the log",
          "missing required section(s)" in out, out[-200:])
    check("auto-merge-message: the holding step makes no merge call",
          "gh pr merge" not in hrun, hrun[:200])
    rc, out, holdval = _run_message_hold(0)
    check("auto-merge-message: a conforming body exits 0", rc == 0, f"rc={rc} {out[-200:]}")
    check("auto-merge-message: a conforming body reports hold=false (merge allowed)",
          holdval == "false", holdval)


def test_issue_bot_scrubs_the_agent_stream_before_it_reaches_the_log():
    """#351 → #629: the implement step's agent stream IS the step's console log, and it is
    redacted LIVE by the target itself (`implement-issue` pipes the whole stream through
    `scripts/scrub_log.py --stream` via `scrubbed_run`), so every line reaches the job log masked
    AS IT IS PRODUCED. The old shape captured `> implement.log` and scrubbed only after the agent
    ended — a post-mortem that printed nothing while the agent ran and left the raw log in the
    workspace the whole time. The refusal contract — a non-zero rc from `make implement-issue`
    fails the run — is unchanged, and the artifact is still the REDACTED log."""
    wf = load("issue-bot.yml")
    impl_steps = steps(wf["jobs"]["implement"])
    step = next((s for s in impl_steps if s.get("id") == "impl"), None)
    check("issue-bot: the implement step exists", step is not None,
          [s.get("name") for s in impl_steps])
    run = str((step or {}).get("run", ""))
    check("issue-bot: the step runs `make implement-issue` UNCAPTURED — no post-mortem redirect",
          "make implement-issue" in run and "> implement.log" not in run, run[:200])
    check("issue-bot: the step performs no after-the-fact scrub (the target scrubs live)",
          "make scrub-log" not in run, run[:200])
    check("issue-bot: the TARGET owns the redaction (`implement-issue` calls the live seam)",
          '$(call scrubbed_run,$(TEST_RUN) sh -c "make _setup && make _implement-issue")'
          in (ROOT / "Makefile").read_text(), "")
    check("issue-bot: the refusal contract is unchanged (rc captured, false → red)",
          'echo "rc=$rc" >> "$GITHUB_OUTPUT"' in run and "implemented=false" in run, run[:400])

    arts = [s for s in impl_steps if "upload-artifact" in str(s.get("uses", ""))]
    paths = " ".join(str(s.get("with", {}).get("path", "")) for s in arts)
    check("issue-bot: the REDACTED log is the artifact", "implement.scrubbed.log" in paths, paths)
    check("issue-bot: the RAW log is never uploaded",
          "implement.log" not in paths.replace("implement.scrubbed.log", ""), paths)

    # Issue #543: the reset used to be one long literal line, copied into two steps here and a
    # third in fix-bot.yml — adding a working file meant editing four places. ONE target now
    # reads ONE list, and the list must still name the capture.
    resets = [str(s.get("run", "")) for s in impl_steps if "make reset-working-files" in str(s.get("run", ""))]
    check("issue-bot: every commit step unstages through the ONE target",
          bool(resets) and not any("git reset -q --" in str(s.get("run", "")) for s in impl_steps),
          len(resets))
    listed = (ROOT / "scripts" / "issue_bot_working_files.txt").read_text()
    check("issue-bot: the capture is on the working-file LIST",
          "implement.log" in listed, listed[:200])
    check("issue-bot: the capture is gitignored", "implement.log" in (ROOT / ".gitignore").read_text(), "")


def test_issue_bot():
    """#113: the implementer bot reacts ONLY to a newly-created data-gap issue,
    ONE implementer per issue, and it owns its own PR's pipeline: implement ->
    push -> PR (closes the issue) -> fix loop -> push when green. It never merges
    and never pushes master (the pipeline that created the PR must go green)."""
    wf = load("issue-bot.yml")
    trig = wf.get("on") or wf.get(True) or {}
    jobs = wf["jobs"]

    # (owner directive 2026-11-15, issue #1029) issue-bot is DISPATCH-ONLY: an
    # agent-authored issue must never auto-start an LLM pipeline, and no cron sweeps it.
    check("issue-bot: NO issues:[opened] auto-start (dispatch-only, #1029)",
          "issues" not in trig, list(trig))
    # The surface is owner dispatch (an issue number, or empty = sweep the backlog) —
    # never a PR, a comment, a push or a workflow_run (workflow_run double-fired
    # and was suppressed before, and a PR/comment is not an issue to implement).
    check("issue-bot: no PR/comment/push/workflow_run trigger",
          not ({"pull_request", "pull_request_target", "issue_comment", "workflow_run", "push"} & set(trig)),
          list(trig))
    check("issue-bot: its ONLY trigger is workflow_dispatch (no cron, no issues event)",
          set(trig) == {"workflow_dispatch"}, list(trig))
    check("issue-bot: owner dispatch takes an issue number",
          "issue_number" in str(trig.get("workflow_dispatch", {})), trig.get("workflow_dispatch"))

    g = jobs.get("guard", {})
    gstep = (steps(g) or [{}])[0]
    check("issue-bot: has a guard job whose FIRST step is the trigger guard",
          bool(g) and "guard" in gstep.get("name", "").lower(), gstep.get("name"))
    check("issue-bot: guard checks actor AND triggering_actor: owner or write+ collaborator",
          "github.actor" in str(gstep.get("env", {}).get("ACTOR"))
          and "github.triggering_actor" in str(gstep.get("env", {}).get("TRIGGER"))
          and _guard_ok(gstep.get("run", "")), gstep.get("env"))
    check("issue-bot: guard uses env, not inline ${{ }} (no injection)",
          "${" + "{" not in gstep.get("run", ""))
    check("issue-bot: implement depends on guard", "guard" in _deps(jobs, "implement"), _deps(jobs, "implement"))

    impl = jobs["implement"]
    cond = str(impl.get("if", ""))
    # (issue #1029) the issues:[opened] entry path is GONE: no condition may reference an
    # issue event — the implement job runs only for a dispatch (an issue number, or a sweep).
    check("issue-bot: NO condition references an issues event (dispatch-only, #1029)",
          "action == 'opened'" not in cond and "labels" not in cond, cond)
    check("issue-bot: the owner may dispatch it", "workflow_dispatch" in cond, cond)
    secret_steps = [i for i, st in enumerate(steps(impl)) if "secrets." in str(st)]
    check("issue-bot: every secret-using step is AFTER the guard job (guard is a separate job)",
          bool(g) and all("secrets." not in str(st) for st in steps(g)), secret_steps)

    conc = wf.get("concurrency", {})
    check("issue-bot: one implementer per issue (concurrency keyed by the issue number)",
          "issue.number" in str(conc.get("group")) and conc.get("cancel-in-progress") is False, conc)

    body = run_text(impl)
    check("issue-bot: implements through make (never a raw hermes invocation in the workflow)",
          "make implement-issue" in body and "hermes -z" not in body, "")
    check("issue-bot: checks the issue is still OPEN before implementing", ".state" in body, "")
    check("issue-bot: one branch per issue (ci/data-gap-<n>-<slug>)", "ci/data-gap-" in body, "")
    # Issue #500: attaching an existing branch moved INTO `branch-adopt` (the script fetches the
    # remote branch and checks it out), so the step no longer spells `ls-remote` itself — the
    # contract here is that it goes through that seam and never force-pushes.
    check("issue-bot: a re-run attaches the issue's branch through the seam, never a force-push",
          "make branch-adopt" in body and "--force" not in body, "")
    check("issue-bot: the branch goes through the Makefile seam, never a bare checkout",
          "make branch-adopt" in body and "make base-rebase" in body
          and 'git checkout "$BRANCH"' not in body and 'git checkout -b "$BRANCH"' not in body, "")
    check("issue-bot: commits + pushes the implementation", "git commit" in body and "git push -u origin" in body, "")

    pr = step(impl, "Open the PR")
    pr_run = pr.get("run", "")
    check("issue-bot: opens the PR against master", "--base master" in pr_run, pr_run[:200])
    # The old check here was `"closes #" in pr_run` — a marker word, which is
    # exactly what hid #272 (`Closes #271 and #276` closed only #271). The body
    # the step really hands to `gh` is now checked with the pipeline's own
    # parser; see test_issue_bot_pr_body_actually_closes_the_issue (#289).
    check("issue-bot: opens the PR with the owner PAT (a GITHUB_TOKEN PR is held for approval)",
          PAT in str(pr.get("env", {}).get("GH_TOKEN", "")), pr.get("env"))
    check("issue-bot: never merges a PR itself", "gh pr merge" not in body, "")

    loop = step(impl, "Fix loop")
    check("issue-bot: monitors the pipeline it created (the real fix loop)",
          "scripts/fix_loop.sh" in loop.get("run", ""), loop.get("run", "")[:200])
    push = step(impl, "Push the fixes")
    check("issue-bot: pushing the fixes is gated on the loop being green",
          "green == 'true'" in str(push.get("if", "")), push.get("if"))
    check("issue-bot: reports the outcome on the issue (branch, PR, green)",
          "issue comment" in run_text(impl), "")

    check("issue-bot: guard job runs before any secret-bearing job",
          "guard" in _deps(jobs, "implement"), _deps(jobs, "implement"))

    # The first REAL run (#124, run 38502619350) failed twice, and both failures
    # are guardable:
    #  1. `make implement-issue` ran hermes WITHOUT `_setup` in the same
    #     container, so the `nous-deepseek` alias did not exist and Hermes
    #     auto-routed to HF_TOKEN -> `HTTP 403 ... Inference Providers`;
    #  2. the outcome comment used the owner PAT, which has no Issues write ->
    #     `GraphQL: Resource not accessible by personal access token (addComment)`.
    mk = (ROOT / "Makefile").read_text()
    recipe = re.search(r"\nimplement-issue:\n((?:\t[^\n]*\n)+)", mk)
    body = recipe.group(1) if recipe else ""
    check("issue-bot: `make implement-issue` runs `_setup` in the SAME container as the hermes call",
          "_setup" in body and "_implement-issue" in body, body[:200])
    # Structural, not a character window: the flag must be in the `_implement-issue`
    # RECIPE itself. The old check sliced 4000 chars after the first mention of
    # `_implement-issue:` (which also appears in `implement-issue`'s comment), so a
    # longer prompt pushed the flag out of the window and went red with the alias
    # perfectly intact — a guard that measured the file's LENGTH, not the alias.
    import re as _re
    hermes_recipe = _re.search(r"\n_implement-issue:\n((?:\t[^\n]*\n)+)", mk)
    hermes_body = hermes_recipe.group(1) if hermes_recipe else ""
    # The alias is the Makefile's ONE definition (issue #221): the recipe uses
    # `$(HERMES_ALIAS)`, so the check reads the variable the image config is built from.
    check("issue-bot: the `_implement-issue` recipe is the alias-using one",
          "-m $(HERMES_ALIAS)" in hermes_body, hermes_body[:300])
    comment = step(impl, "Report the outcome")
    check("issue-bot: the outcome comment uses the default token (the PAT has no Issues write)",
          comment.get("env", {}).get("GH_TOKEN") == "${{ github.token }}", comment.get("env"))
    resolve = step(impl, "Resolve the issue")
    check("issue-bot: issue reads use the default token too",
          resolve.get("env", {}).get("GH_TOKEN") == "${{ github.token }}", resolve.get("env"))
    check("issue-bot: the PR step still uses the owner PAT (a GITHUB_TOKEN PR is held for approval)",
          PAT in str(step(impl, "Open the PR").get("env", {}).get("GH_TOKEN", "")))
    # Sweep the existing backlog (#127, dispatch-only form after #1029): the owner
    # dispatches with an EMPTY issue number and the picker implements ONE open labelled
    # issue no implementer has touched yet. The weekly cron was removed by the owner
    # directive — a bot-authored issue must never start an LLM pipeline by itself.
    check("issue-bot: no schedule trigger (dispatch-only sweep, #1029)",
          "schedule" not in trig, list(trig))
    pick = jobs.get("pick", {})
    check("issue-bot: the picker needs the guard", "guard" in _deps(jobs, "pick"), _deps(jobs, "pick"))
    pick_if = str(pick.get("if", ""))
    check("issue-bot: the picker runs for a dispatch with no issue number",
          "workflow_dispatch" in pick_if and "inputs.issue_number == ''" in pick_if, pick_if)
    sweep_branches = [p for p in cond.split("||") if "issue_number == ''" in p]
    check("issue-bot: the sweep branch (cron or empty dispatch) requires a picked issue",
          bool(sweep_branches) and all("needs.pick.outputs.issue != ''" in p for p in sweep_branches),
          sweep_branches)
    pick_run = run_text(pick)
    # The RULE (oldest open labelled issue, no implementer, no live reviewer
    # window) has ONE home now — scripts/issue_queue.py, read by both bots — so
    # this test asserts the WIRING and tests/test_issue_review.py asserts the rule
    # itself (rule 6d: a second copy is the defect, not a second assertion).
    check("issue-bot: the picker reads the producer's OWN pick line, not a sed of its row",
          "make issue-pick" in pick_run and "issue list" not in pick_run
          and "matching-refs" not in pick_run and "sed -n 's/^issue=" not in pick_run,
          pick_run[:300])
    check("issue-bot: the queue's own test file runs in the suite",
          wired(ROOT / "tests" / "test_issue_review.py"), "")
    check("issue-bot: an empty backlog is a green run that implements nothing",
          'issue=' in pick_run and "backlog empty" in pick_run, "")
    # The reviewer's verdict is a HOLD, and the sweep says so on the issue
    # (issue #200): it runs `make issue-skip-note` with the default token (the owner
    # PAT cannot comment) and edits no label — the verdict belongs to the reviewer.
    # Issue #202: the note runs on EVERY sweep, never only when the pick came back
    # empty — a sweep that takes one issue still skipped every other held one, and a
    # gate on the pick made those holds silent for ever.
    verdict_step = step(pick, "Note a fresh reviewer verdict")
    check("issue-bot: a fresh verdict is noted on the issue (make issue-skip-note)",
          "make issue-skip-note" in verdict_step.get("run", ""), verdict_step)
    check("issue-bot: the note runs on EVERY sweep, not only when the pick found nothing",
          "outputs.issue" not in str(verdict_step.get("if", "")), verdict_step.get("if"))
    check("issue-bot: the note uses the default token (the PAT cannot comment)",
          verdict_step.get("env", {}).get("GH_TOKEN") == "${{ github.token }}", verdict_step.get("env"))
    check("issue-bot: the note never edits a label",
          not re.search(r"gh (issue )?edit|\blabel\b", verdict_step.get("run", "")), verdict_step.get("run"))
    check("issue-bot: the verdict step is part of the ONE pick job",
          verdict_step in steps(pick), "")
    check("issue-bot: the picker exposes the chosen issue number",
          "issue" in pick.get("outputs", {}), pick.get("outputs"))
    check("issue-bot: implement needs the picker and honours a skipped pick",
          "pick" in _deps(jobs, "implement") and "always()" in cond, cond)
    check("issue-bot: the dispatch sweep path also requires a picked issue",
          "needs.pick.outputs.issue != ''" in cond, cond)
    job_conc = impl.get("concurrency", {})
    check("issue-bot: ONE implementer per issue across paths (job-level group keyed by the issue)",
          "issue-bot-issue-" in str(job_conc.get("group"))
          and "needs.pick.outputs.issue" in str(job_conc.get("group"))
          and job_conc.get("cancel-in-progress") is False, job_conc)
    check("issue-bot: the sweep reuses the ONE implement job (no second implementation path)",
          sum(1 for j in jobs.values() if "make implement-issue" in run_text(j)) == 1, "")

    # Measured on #120 (run 38509118147): the implementation touched
    # .github/workflows/** and the push was rejected —
    # "refusing to allow a Personal Access Token to create or update workflow …
    # without `workflow` scope". That is a TOKEN problem: it must be detected,
    # explained on the issue, and made red ON PURPOSE (not die at `git push`).
    push_step = step(impl, "Commit + push")
    push_run = push_step.get("run", "")
    check("issue-bot: the push detects the workflow-scope rejection",
          "refusing to allow a Personal Access Token" in push_run and "scope_error=true" in push_run, "")
    check("issue-bot: a scope rejection does not die at git push (it is reported)",
          "exit 0" in push_run.split("scope_error=true")[1][:200], push_run[-200:])
    check("issue-bot: any OTHER push failure still fails the step",
          "::error::git push failed" in push_run, "")
    check("issue-bot: scratch artifacts (*.patch/*.rej/*.orig) are never committed",
          "*.patch" in push_run and "git rm -q --cached" in push_run, "")
    # …and when the push IS rejected, the committed work is attached so it is not
    # thrown away with the ephemeral runner (the file itself is proven to be
    # produced by test_issue_bot_push_scope_rejection).
    upload = step(impl, "Upload the unpushed implementation")
    check("issue-bot: ANY rejected push uploads the implementation as an artifact",
          "issue-implementation.patch" in str(upload.get("with", {}).get("path", ""))
          and "pushed != 'true'" in str(upload.get("if", "")), upload)
    comment_run = run_text(impl)
    check("issue-bot: the issue comment explains the token scope and the fix",
          "Workflows: Read and write" in comment_run and "workflow" in comment_run, "")
    check("issue-bot: the prompt forbids scratch artifacts (no *.patch 'implementation')",
          "No `*.patch`" in (ROOT / "agents" / "skills" / "issue-implement" / "SKILL.md").read_text(),
          "")

    fail_step = step(impl, "Fail loudly")
    check("issue-bot: a missing implementation makes the RUN red at a named step",
          "implemented != 'true'" in str(fail_step.get("if", ""))
          and "exit 1" in fail_step.get("run", ""), fail_step.get("if"))
    # Measured on run 38517245659: the message read "the push of the # branch"
    # because this step lost the issue number.
    check("issue-bot: the fail-loud message knows WHICH issue it failed for",
          "steps.iss.outputs.issue" in str(fail_step.get("env", {}).get("ISSUE", "")), fail_step.get("env"))


def test_unit_tests_really_run():
    """The unit tests are plain scripts (pytest is not in the test image), so a
    test only counts if CI actually executes it: the validate job must reach
    the link-validator tests, every `def test_*` must be called from its file's
    main(), and every file must exit non-zero when a check fails. A test that
    is defined but never called passes CI silently."""
    import ast
    mk = (ROOT / "Makefile").read_text()

    def recipe(target):
        m = re.search(rf"\n{re.escape(target)}:\n((?:\t[^\n]*\n)+)", mk)
        return m.group(1) if m else ""
    v = run_text(load("qa-validate.yml")["jobs"]["validate"])
    for target, public in (("_validate-search", "make validate-search"),
                           ("_validate-mapped", "make validate-mapped")):
        check(f"ci: validate job runs `{public}`", public in v, "")
        check(f"ci: {target} runs the link-validator unit tests",
              "tests/test_validate_links.py" in recipe(target), recipe(target)[:200])
    # `_test` discovers its modules (issues #176/#192), so the wiring question is
    # "does the runner list it", not "is the filename in the recipe".
    check("ci: validate job runs `make test`", "make test" in v, "")
    check("ci: `make test` runs the link-validator unit tests (through the runner)",
          wired(ROOT / "tests" / "test_validate_links.py"), "")
    for f in sorted((ROOT / "tests").glob("test_*.py")):
        tree = ast.parse(f.read_text())
        defs = [n.name for n in tree.body if isinstance(n, ast.FunctionDef) and n.name.startswith("test_")]
        main = next((n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "main"), None)
        if not defs:
            continue
        check(f"ci: {f.name} has a main() runner", main is not None)
        if main is None:
            continue
        used = {n.id for n in ast.walk(main) if isinstance(n, ast.Name)}
        uncalled = [d for d in defs if d not in used]
        check(f"ci: every test_* in {f.name} is called from main()", not uncalled, uncalled)
        src = f.read_text()
        check(f"ci: {f.name} exits non-zero on failure",
              "raise SystemExit(main())" in src or "sys.exit(main())" in src, "")


def test_images_follow_their_inputs():
    """Issues #135 and #141: a merged Dockerfile/Dockerfile.test change must not
    stay inert until Sunday, the test image is published like the base image,
    and ONE path prepares the images for every job."""
    rb = (WF / "refresh-bot.yml").read_text()
    decide = rb.split("- name: Decide whether to rebuild the images", 1)[1].split("\n      - name:", 1)[0]
    tags = (ROOT / "scripts" / "ensure_image.py").read_text()

    # Given ONE definition of "built from this revision" (the tags the publisher
    # and the consumers both read)
    # Then  the decision takes the tags from that script, never inline hashing
    # The decision DELEGATES (issue #208): the step runs the one tested target, and
    # the rule itself is driven branch by branch in tests/test_ensure_image.py.
    check("images: the tags come from scripts/ensure_image.py",
          "ensure_image.py" in tags and "sha256" in tags
          and 'eval "$(python3 scripts/ensure_image.py tags)"' not in decide
          and "make rebuild-decision" in decide, decide[:200])
    check("images: the definition covers base AND test inputs",
          'BASE_FILES = ("Dockerfile", "Dockerfile.test")' in tags
          and 'TEST_FILES = ("Dockerfile.test", "requirements-test.txt")' in tags
          and "base={base_hash()}" in tags, tags[:200])
    # Then  an unpublished tag forces a rebuild of that image
    check("refresh-bot: an unpublished base tag rebuilds the base",
          "make rebuild-decision" in decide
          and "steps.decide.outputs.built == 'yes'" in rb, decide)
    check("refresh-bot: an unpublished test tag rebuilds the test image",
          "make rebuild-decision" in decide
          and "needs.build.outputs.test_built == 'yes'" in rb, decide)
    # Then  each build publishes the tag naming those inputs
    check("refresh-bot: the base build publishes its tag",
          "${{ steps.decide.outputs.base_tag }}" in rb, "")
    check("refresh-bot: the test build publishes its tag",
          "${{ needs.build.outputs.test_tag }}" in rb
          and "file: Dockerfile.test" in rb, "")
    # Then  the owner can republish both images without waiting for Sunday
    # The force value is handed to the decision (which parses it STRICTLY: FORCE=0
    # is OFF — see tests/test_ensure_image.py::test_force_is_parsed_strictly_so_zero_means_off).
    check("refresh-bot: `force_rebuild` reaches the decision",
          'FORCE="${{ inputs.force_rebuild }}"' in decide
          and "[ \"$FORCE\" = \"true\" ]" not in decide, decide)
    check("refresh-bot: the dispatch input exists",
          "force_rebuild:" in rb and "type: boolean" in rb, "")

    # Given every job that needs the images
    # Then  ONE make target prepares them (no inline pull/build left)
    mk = (ROOT / "Makefile").read_text()
    check("make: `image-ensure` exists and calls the script",
          "image-ensure:\n\tpython3 scripts/ensure_image.py ensure" in mk, "")
    check("make: `image-ensure-base` exists for image-only jobs",
          "image-ensure-base:\n\tpython3 scripts/ensure_image.py ensure-base" in mk, "")
    for name in ("qa-validate.yml", "issue-bot.yml"):
        text = (WF / name).read_text()
        check(f"{name}: prepares the images through `make image-ensure`",
              text.count("make image-ensure") >= 1 and "docker build -f Dockerfile.test" not in text,
              text.count("make image-ensure"))
    # Only the search jobs run the base image alone; the aggregate job runs
    # test-image targets too (`make data-gaps`, `make test`) and prepares both
    # (issue #145).
    check("refresh-bot: the search jobs use `make image-ensure-base`",
          rb.count("run: make image-ensure-base") == 1, rb.count("run: make image-ensure-base"))
    check("no workflow pulls or tags the image inline any more",
          not any("docker pull ghcr.io" in (WF / n).read_text() or "docker tag" in (WF / n).read_text()
                  for n in ("qa-validate.yml", "issue-bot.yml", "refresh-bot.yml")), "")
    check("dockerfile.test: its FROM is a build arg",
          "FROM ${BASE_IMAGE}" in (ROOT / "Dockerfile.test").read_text(), "")

    # Then  the guard may not report PASSED while its plugin assertion degraded
    guard = (ROOT / "scripts" / "nerve_key_check.py").read_text()
    check("nerve guard: a missing plugin is a finding, never a SKIP note",
          "SKIP:" not in guard and "may not degrade to a note" in guard, "")


def test_every_job_prepares_the_images_it_uses():
    """Issue #145: a job ran a TEST_RUN target while preparing only the BASE
    image, so `make data-gaps` died with "Unable to find image
    'trending-local-llms-test:latest'" (run 38542951338, job aggregate). The
    images a job runs are derived from the Makefile, not from memory."""
    mk = (ROOT / "Makefile").read_text()
    lines = mk.splitlines()

    # Given the public targets whose recipe executes in the TEST image
    test_targets = set()
    for i, line in enumerate(lines):
        m = re.match(r"^([a-z0-9][a-z0-9_-]*):$", line)
        if not m:
            continue
        j = i + 1
        while j < len(lines) and (lines[j].startswith("\t") or not lines[j].strip()):
            if "$(TEST_RUN)" in lines[j]:
                test_targets.add(m.group(1))
                break
            j += 1
    check("make: the TEST_RUN targets are discoverable",
          {"data-gaps", "test"} <= test_targets, sorted(test_targets))

    # When  each workflow job is read
    problems = []
    for wf in sorted(WF.glob("*.yml")):
        doc = yaml.safe_load(wf.read_text()) or {}
        for job, body in (doc.get("jobs") or {}).items():
            if not isinstance(body, dict):
                continue
            runs = [s.get("run", "") for s in (body.get("steps") or []) if isinstance(s, dict)]
            # A target token ends at ANY non-target character — including the hyphen.
            # `review-issue\b` matches inside `make review-issue-guard` (word boundary
            # before the hyphen), which falsely charged the host-side `pick` job for
            # running the TEST_RUN `review-issue` (issue #833's move to TEST_RUN made
            # this visible). The measured #145 shape (`make data-gaps` bare) still matches.
            def make_call(target: str) -> "re.Pattern[str]":
                return re.compile(rf"(?m)(^|\s)make\s+{re.escape(target)}(?![a-z0-9_-])")
            used = {t for r in runs for t in test_targets if make_call(t).search(r)}
            if not used:
                continue
            prep = "\n".join(runs)

            # Then  the job prepares that image — `make image-ensure` (both) or
            # `make image-ensure-test`. NOT `image-ensure-base`, which only looks
            # like it matches (this is the mistake the guard exists for).
            if not re.search(r"make image-ensure(?![-a-z])", prep) \
                    and not re.search(r"make image-ensure-test\b", prep):
                problems.append(f"{wf.name}:{job} runs {sorted(used)} without preparing the test image")
    check("ci: every job prepares the test image it uses", not problems, problems)

    # The hyphen collision itself is pinned (the #833 false positive): a hyphen-suffixed
    # target is NOT a call to the base target, and the measured #145 shape still is.
    probe = re.compile(r"(?m)(^|\s)make\s+review-issue(?![a-z0-9_-])")
    check("matcher: `make review-issue-guard` is not a call to `review-issue`",
          probe.search("run: make review-issue-guard ISSUE=1 PATH=body") is None, "")
    check("matcher: `make review-issue` bare IS a call (the #145 shape survives)",
          probe.search("run: |2\n    make review-issue\n    next") is not None, "")

    # …and the refresh aggregate job (the measured failure) prepares both
    rb = (WF / "refresh-bot.yml").read_text()
    aggregate = rb.split("\n  aggregate:", 1)[1]
    check("refresh-bot: aggregate prepares both images",
          "run: make image-ensure\n" in aggregate, aggregate[:200])
    check("refresh-bot: its data-gap step is the TEST_RUN one it needs",
          "make data-gaps" in aggregate, "")


def test_qa_validate_runs_the_openspec_gate():
    """A PR runs the OpenSpec gate, so a spec-less or stale change cannot merge.

    Issue #172: every change is a TRACKED change — its capability spec validates,
    every `tasks.md` box is ticked and the root OPENSPEC.md index is current.
    Without this step the whole mechanism is advisory prose.
    """
    wf = load("qa-validate.yml")
    validate = wf["jobs"]["validate"]

    # Given the PR pipeline's validate job
    # When  its steps are read
    # Then  one of them runs the whole OpenSpec gate
    check("qa-validate: the validate job runs `make openspec-check`",
          "make openspec-check" in run_text(validate), run_text(validate)[:400])


def test_secret_output_guard_wired_into_qa_validate():
    """A PR runs the no-secret-VALUE guard, wired so a regression cannot merge.

    Issue #219: `make secret-scan` (gitleaks) only catches a committed
    credential VALUE. This guard catches the run-time leak shapes llgenie's
    #283 guards — a printed value, a `-e KEY=$KEY`, a `${{ secrets.X }}` in a
    `run:` block, an xtrace, an env dump, a committed credential-shaped literal.
    A guard the PR pipeline does not run is advisory prose (rule 6d).
    """
    wf = load("qa-validate.yml")
    validate = wf["jobs"]["validate"]
    v = run_text(validate)

    # Given the PR pipeline's validate job and the Makefile's gates
    # When  they are read
    # Then  the value-leak guard runs on every PR, beside the committed-value scan
    check("qa-validate: the validate job runs `make check-secret-output`",
          "make check-secret-output" in v, v[:400])
    check("qa-validate: the value guard runs in the same job as the committed-value scan",
          "make secret-scan" in v and "make check-secret-output" in v, v[:400])

    mk = (ROOT / "Makefile").read_text()
    check("make: `check-secret-output` and `secret-output-report` targets exist",
          "check-secret-output:" in mk and "secret-output-report:" in mk, "")
    check("make: the guard script is a `make` target (rule 6d)",
          "check_secret_output.py check" in mk, "")
    check("make: the guard's test is wired into `make test`'s `_test` chain",
          wired(ROOT / "tests" / "test_secret_output.py"), "")

    # And the guard genuinely passes on THIS repo (a rule the repo violates is not a rule)
    import subprocess, sys
    r = subprocess.run([sys.executable, str(ROOT / "scripts/check_secret_output.py"), "check"],
                       capture_output=True, text=True)
    check("guard: passes on this repository", r.returncode == 0, (r.stdout + r.stderr)[:400])


def test_action_pin_guard_wired_into_qa_validate():
    """A PR runs the immutable-SHA pin guard (workflow uses: + tool-image seam).

    Issue #735 (#714 Slice 1, folding #717): every third-party workflow `uses:`
    ref must be a 40-hex SHA or on the allow-ref list, and every third-party tool
    image must be pinned (digest or fleet `<sha12>` tag) or allowlisted. A guard
    the PR pipeline does not run is advisory prose (rule 6d).
    """
    wf = load("qa-validate.yml")
    validate = wf["jobs"]["validate"]
    v = run_text(validate)

    check("qa-validate: the validate job runs `make action-pin-check`",
          "make action-pin-check" in v, v[:400])
    check("qa-validate: the pin guard runs after the image is prepared",
          v.index("make action-pin-check") > v.index("make image-ensure")
          if "make action-pin-check" in v and "make image-ensure" in v else False,
          "action-pin-check must run after image-ensure (it routes through PYTHON_RUN)")

    mk = (ROOT / "Makefile").read_text()
    check("make: `action-pin-check` target exists",
          "action-pin-check:" in mk, "")
    check("make: the guard script is a `make` target (rule 6d)",
          "action_pin_check.py" in mk, "")
    check("make: the guard's test is wired into `make test`'s `_test` chain",
          wired(ROOT / "tests" / "test_action_pin.py"), "")

    # And the guard genuinely passes on THIS repo (the current mutable refs are
    # on the documented allowlist, so master-as-is is green).
    import subprocess, sys
    r = subprocess.run([sys.executable, str(ROOT / "scripts/action_pin_check.py")],
                       capture_output=True, text=True)
    check("guard: passes on this repository", r.returncode == 0, (r.stdout + r.stderr)[:400])


def test_weekly_security_scan_slice1_targets():
    """#741 (#715 Slice 1): the four per-scanner images + targets are up and
    every scanner image ref is digest-pinned, so the guard serves them without
    an allowlist (the #715 allow-till deadline is satisfied on master-as-is)."""
    mk = (ROOT / "Makefile").read_text()
    # Four make targets, each running its own scanner image mounted at /workspace.
    targets = [t for t in ("trivy-scan", "containerfile-scan", "grype-scan", "syft-sbom")
               if f"\n{t}:" in mk or mk.startswith(f"{t}:")]
    check("make: all four scanner targets exist",
          targets == ["trivy-scan", "containerfile-scan", "grype-scan", "syft-sbom"],
          f"missing: {[t for t in ('trivy-scan','containerfile-scan','grype-scan','syft-sbom') if t not in targets]}")
    # Each scanner consumes its own image via a pinned @sha256: digest ref.
    for name in ("TRIVY_IMAGE", "CONTAINERFILE_IMAGE", "GRYPE_IMAGE", "SYFT_IMAGE"):
        check(f"make: `{name}` is set and @sha256:-pinned",
              f"{name} :=" in mk and f"{name} := " in mk and "@sha256:" in
              mk.split(f"{name} :=")[1].splitlines()[0], "")
    # A scanner that silently does nothing is caught by a self-test target
    # (host-side like secret-scan-self-test: trivy/grype fetch a vuln DB, so it
    # MUST NOT be part of the no-network validate job).
    check("make: `security-scan-self-test` target exists",
          "security-scan-self-test:" in mk and "security_scan_self_test.py" in mk, "")

    # And the guard passes on THIS repo now that every scanner image is pinned.
    import subprocess, sys
    r = subprocess.run([sys.executable, str(ROOT / "scripts/action_pin_check.py")],
                       capture_output=True, text=True)
    check("guard: the 4 scanner refs are pinned, guard GREEN on this repo",
          r.returncode == 0, (r.stdout + r.stderr)[:300])


def test_implement_prompt_requires_openspec_and_findings():
    """The implementer prompt demands the tracked change and the findings analysis.

    Issue #172: an implementation run must (a) create the OpenSpec change BEFORE
    the code, tick its tasks, refresh the root index and pass the gate, and
    (b) record what it noticed in `findings.md` — filed as its own issues, never
    fixed inside the change. The prompt is the only place that binds the agent.
    """
    mk = (ROOT / "Makefile").read_text()
    recipe = re.search(r"\n_implement-issue:\n((?:\t[^\n]*\n)+)", mk)
    prompt = recipe.group(1) if recipe else ""
    # Issue #549: the RULES are the implementer's project skill now — the recipe is a pointer plus
    # that run's parameters. The contract is asserted where it lives, at the same strength.
    skill = (ROOT / "agents" / "skills" / "issue-implement" / "SKILL.md").read_text()

    # Given the implementer's contract (its skill) and the recipe that preloads it
    # When  both are read
    # Then  the OpenSpec-first rules and the findings rules are all in the skill
    check("skill: requires the tracked change before the code",
          "make openspec-new" in skill and "before any code" in skill.lower(), skill[:400])
    check("skill: requires the tasks checklist and the gate",
          "tasks.md" in skill and "make openspec-check" in skill, skill[:400])
    check("skill: requires the root index refresh",
          "make openspec-index" in skill, skill[:400])
    check("skill: requires findings.md and its check",
          "findings.md" in skill and "make findings-check" in skill, skill[:400])
    check("skill: forbids fixing a finding inside the change",
          "never fix a finding here" in skill.lower() or "Never fix a finding" in skill, skill[:400])
    check("prompt: the recipe preloads that skill and the unattended contract",
          "-s issue-implement,bot-unattended" in prompt, prompt[-200:])
    # And the prompt is still ONE shell command (the alias must stay on the
    # continued line, or hermes auto-routes to whatever provider key is in env).
    # The flag set is one variable (issue #351): `--yolo` alone is not enough,
    # `--accept-hooks` is a separate flag, and a `-z` run that needs input detaches.
    check("prompt: the recipe keeps the `-z` line and the model flags on one command",
          prompt.count('-z "') == 1 and "-m $(HERMES_ALIAS)" in prompt
          and "$(HERMES_NONINTERACTIVE)" in prompt,
          prompt[-200:])


@retire_rulebook_test
def test_the_implement_leg_never_leaves_an_owed_rulebook_row_bare():
    """Issue #659: a headless leg that owes an AGENTS.md row ends blocked-and-declared,
    never with a bare `- [ ]`.

    The measured failure (#654–657): AGENTS.md is a protected agent-instruction file,
    so the detached leg's write is REFUSED (no approver — that refusal IS rule 3c), and
    the change died on the unticked box the refusal left behind, PR after PR. The fix
    is a contract the leg cannot miss: the box is written at creation as
    `- [~] … — blocked: rule 3c human sign-off …`, and the FULL row text is handed to
    the owed-row ledger through a `findings.md` Owed-row finding, which
    `make file-findings` files carrying the registered `owed-row` marker.
    """
    mk = (ROOT / "Makefile").read_text()
    recipe = re.search(r"\n_implement-issue:\n((?:\t[^\n]*\n)+)", mk)
    prompt = recipe.group(1) if recipe else ""
    skill = (ROOT / "agents" / "skills" / "issue-implement" / "SKILL.md").read_text()
    rule = (ROOT / "AGENTS.md").read_text()
    script = (ROOT / "scripts" / "file_findings.py").read_text()

    # Given the implementer's contract (its preloaded skill), the rulebook and the seam
    # When  all three are read
    # Then  the skill forbids the bare box and teaches the blocked shape
    check("skill: owes the rulebook a declared blocked box, never a bare `- [ ]`",
          "Owed rulebook rows never leave a bare" in skill
          and "- [~]" in skill and "blocked: rule 3c human sign-off" in skill,
          skill[:400])
    check("skill: routes the row text through the Owed-row finding into the ledger",
          "Owed-row:" in skill and "make file-findings" in skill
          and "make owed-rows-check" in skill, skill[:400])
    check("prompt: the recipe still preloads that skill",
          "-s issue-implement,bot-unattended" in prompt, prompt[-200:])
    # And   the rulebook states the same contract (§6g), with ONE marker definition
    check("rulebook: §6g declares owed rows blocked-and-ledgered",
          "Owed rulebook rows (rule 3c) are DECLARED" in rule
          and "green-but-review-required" in rule, "")
    # And   the seam validates AND writes through bot_markers — no second grammar (6j)
    check("seam: file_findings validates through parse_owed_rows and renders through owed_row_marker",
          "parse_owed_rows" in script and "owed_row_marker" in script
          and "import bot_markers" in script, "")


def test_issue_bot_files_findings_only_when_green():
    """The bot files the findings — and only after its loop went green.

    Issue #172: a red run files nothing (the work is not landed, so its analysis
    is not a verdict yet), a re-run cannot duplicate (the filing is idempotent),
    and an implementation run DEMANDS the analysis file, so "green" cannot mean
    "implemented and forgot to analyse".
    """
    wf = load("issue-bot.yml")
    impl = wf["jobs"]["implement"]
    findings_step = step(impl, "File the gaps the implementation surfaced")

    # Given the implementer job
    # When  the findings step and its gates are read
    # Then  it files with the issue/PR context, only on a green loop, with the default token
    check("findings: the bot files them through make", "make file-findings" in findings_step.get("run", ""),
          findings_step)
    check("findings: the analysis is checked first (a missing one fails loudly)",
          "make findings-check" in findings_step.get("run", ""), findings_step)
    check("findings: filing is gated on the GREEN fix loop",
          "steps.loop.outputs.green == 'true'" in str(findings_step.get("if", "")),
          findings_step.get("if"))
    check("findings: it passes the issue and PR numbers",
          findings_step.get("env", {}).get("ISSUE") == "${{ steps.iss.outputs.issue }}"
          and "steps.pr.outputs.pr_url" in str(findings_step.get("env", {}).get("PR_URL", "")),
          findings_step.get("env"))
    check("findings: it files with the default token (issues: write)",
          findings_step.get("env", {}).get("GH_TOKEN") == "${{ github.token }}", findings_step.get("env"))
    check("findings: an implementation run demands the analysis (REQUIRE_FINDINGS)",
          str(impl.get("env", {}).get("REQUIRE_FINDINGS")) == "1", impl.get("env"))
    # A gap that cannot become an issue must be LOUD: the step may not swallow a
    # failure (no continue-on-error, no `|| true`), or a run would report the work
    # as done while the finding evaporated as prose (the defect rule 6e names).
    check("findings: the filing step is not allowed to fail silently",
          findings_step.get("continue-on-error") in (None, False)
          and "|| true" not in findings_step.get("run", ""), findings_step)
    # And the CLI image `make openspec-check` runs in is published like the others.
    refresh = load("refresh-bot.yml")
    ospec = refresh["jobs"].get("openspec-image", {})
    check("openspec image: refresh-bot publishes it on the same hash-tag rule",
          "make openspec-check" in (ROOT / ".github" / "workflows" / "qa-validate.yml").read_text()
          and "OPENSPEC_IMAGE" in str(refresh.get("env", {})), refresh.get("env"))
    check("openspec image: the build uses openspec/Dockerfile and pushes the hash tag",
          str(ospec.get("steps", "")) .find("openspec/Dockerfile") >= 0
          and "decide.outputs.openspec_tag" in str(ospec.get("steps", "")), ospec.get("steps"))
    check("openspec image: its decision is the same one tested unit (issue #208), and a MISSING tag triggers build+push, a current tag skips (issue #989)",
          "make rebuild-decision" in str(ospec.get("steps", ""))
          and "publish_openspec == 'yes'" in step(ospec, "Build + push the OpenSpec image").get("if", "")
          and "publish_openspec == 'no'" in step(ospec, "already current").get("if", ""),
          [s.get("name") for s in steps(ospec)])


def test_issue_bot_announces_its_window():
    """The implementer posts the start comment the reviewer defers to (#179)."""

    # Given the implementer pipeline and its steps, in order
    wf = load("issue-bot.yml")
    impl = wf["jobs"]["implement"]
    names = [s.get("name", "") for s in steps(impl)]
    announce = next((s for s in steps(impl) if "Announce the window" in s.get("name", "")), {})
    announce_at = next((i for i, n in enumerate(names) if "Announce the window" in n), None)
    implement_at = next((i for i, n in enumerate(names) if n.startswith("Implement the issue")), None)

    # Then  it exists, is posted BEFORE the implementation, and carries the marker
    check("issue-bot: a start comment announces the implementer window", bool(announce), names)
    check("issue-bot: the window opens BEFORE the body is implemented",
          announce_at is not None and implement_at is not None and announce_at < implement_at,
          f"announce={announce_at} implement={implement_at}")
    body = announce.get("run", "")
    check("issue-bot: the marker is the one the reviewer reads",
          "<!-- issue-bot-start:" in body, body[:200])
    check("issue-bot: the start comment names the branch and the run",
          "BRANCH" in body and "GITHUB_RUN_ID" in body, body[:200])
    # Comments need `issues: write` on the DEFAULT token: the owner PAT is scoped
    # to Actions/Contents/Pull-requests and cannot comment (#124, measured).
    check("issue-bot: the announcement uses the default token, not the PAT",
          announce.get("env", {}).get("GH_TOKEN") == "${{ github.token }}", announce.get("env"))
    # Both entry paths (an opened issue and the weekly sweep) announce a window.
    check("issue-bot: the announcement is not gated to one trigger path",
          announce.get("if") == "steps.iss.outputs.implement == 'true'", announce.get("if"))
    # The window must not be announced before the issue resolved, and must be a
    # working file rather than a commit: the scratch reset names it.
    check("issue-bot: the start comment file can never be committed",
          "start.md" in (ROOT / ".gitignore").read_text(), "")


def test_issue_bot_reports_its_own_outcome_when_it_dies_before_its_verdict():
    """The second half of #498: a sweep that STARTED and died before its verdict says so ON the
    issue.

    The `implement` job used to speak only from a step that OWNS a comment (the verdict step for
    `refine`/`close`, `Report the outcome on the issue` for `implement`), so a run that failed at
    the resolver, the base assertion, the image/smoke step or inside the agent (no `triage.md`, so
    `make issue-verdict` exits 2) left the issue showing "an implementer has started" for ever.
    One final `always()` step calls `make issue-outcome`; the DECISION and the body live in
    `scripts/sweep_outcome.py` (rule 6d), and it must stay narrow enough that no path double-posts.
    """

    # Given the implement job and its steps, in order
    wf = load("issue-bot.yml")
    impl = wf["jobs"]["implement"]
    names = [s.get("name", "") for s in steps(impl)]
    st = next((s for s in steps(impl)
               if "sweep" in s.get("name", "").lower() and "outcome" in s.get("name", "").lower()), {})
    cond = str(st.get("if", ""))

    # Then  the step exists, is `always()`, and cannot double-post
    check("issue-bot: a step reports the sweep's OWN outcome when it died before its verdict",
          bool(st), names)
    check("issue-bot: the sweep-outcome step runs on EVERY path (always())", "always()" in cond, cond)
    check("issue-bot: …only for a run that resolved an open issue",
          "steps.iss.outputs.implement == 'true'" in cond, cond)
    check("issue-bot: …not when the issue was closed in flight (the already-fixed notice owns it)",
          "steps.recheck.outputs.closed != 'true'" in cond, cond)
    check("issue-bot: …and only when NO verdict was produced",
          "steps.verdict.outputs.verdict == ''" in cond, cond)
    check("issue-bot: …never beside a verdict step that already commented",
          "verdict == 'implement'" not in cond and "verdict == 'refine'" not in cond
          and "verdict == 'close'" not in cond, cond)

    # And  the write goes through the target with the DEFAULT token (the PAT cannot comment, #124)
    body = st.get("run", "")
    check("issue-bot: the sweep-outcome step calls `make issue-outcome`",
          "make issue-outcome" in body, body[:200])
    check("issue-bot: …and does not compose a second comment of its own",
          "gh issue comment" not in body, body[:200])
    check("issue-bot: it names the issue, the run, the branch and the per-stage outcomes",
          all(k in body for k in ("ISSUE=", "RUN_ID=", "RUN_URL=", "BRANCH=", "STAGES=")),
          body[:400])
    check("issue-bot: the comment uses the default token, not the PAT",
          st.get("env", {}).get("GH_TOKEN") == "${{ github.token }}"
          and "secrets." not in str(st.get("env", {})), st.get("env"))
    check("issue-bot: the job that posts it declares `issues: write` on that token",
          _job_can_write_issues(wf, impl), impl.get("permissions") or wf.get("permissions"))

    # Then  it runs AFTER the checkout and after the steps that already own the other paths
    at = names.index(st.get("name")) if st else None

    def pos(prefix: str) -> int | None:
        return next((i for i, n in enumerate(names) if n.startswith(prefix)), None)

    owners = ["Checkout master", "Implement the issue", "Apply the implementer's verdict",
              "Report the outcome on the issue", "Fail loudly when the implementation did not happen"]
    owner_at = {p: pos(p) for p in owners}
    check("issue-bot: the sweep-outcome step runs after the checkout and every step that owns a "
          "comment (a dead run is the only state left)",
          at is not None and all(v is not None and at > v for v in owner_at.values()),
          f"sweep_outcome={at} owners={owner_at}")


def test_the_queue_rule_has_one_implementation():
    """Both bots read `make issue-queue`; neither pastes the rule again (#179)."""

    # Given the two pipelines and the Makefile
    bot = load("issue-bot.yml")
    review = load("issue-review-bot.yml")
    makefile = (ROOT / "Makefile").read_text()
    pick_run = run_text(bot["jobs"]["pick"])

    # Then  the implementer picks through the shared target
    check("queue: issue-bot's pick runs `make issue-pick` (the producer's own line)",
          "make issue-pick" in pick_run, pick_run[:400])
    check("queue: issue-bot's pick no longer pastes the branch/PR rule inline",
          "matching-refs" not in pick_run and "gh pr list" not in pick_run, pick_run[:400])
    check("queue: the reviewer picks through the shared target",
          "make review-issue-pick" in run_text(review["jobs"]["pick"]), "")
    check("queue: the pick job checks out the repo it runs its own target from",
          any("actions/checkout" in str(s.get("uses", "")) for s in steps(bot["jobs"]["pick"])), "")
    check("queue: the gap is ONE variable in the Makefile",
          "REVIEW_GAP_HOURS := 3" in makefile, "")


def test_issue_review_bot():
    """The reviewer's wiring (issue #179): one issue, two paths, no code, no merge."""

    # Given the reviewer pipeline
    wf = load("issue-review-bot.yml")
    triggers = wf["on"]
    guard = wf["jobs"]["guard"]
    pick = wf["jobs"]["pick"]
    review = wf["jobs"]["review"]
    all_run = "\n".join(run_text(j) for j in wf["jobs"].values())

    # Then  it reacts to the weekly (Wednesday) cron and an owner dispatch ONLY — a review
    # must not fire on every issue event (an edit or a comment is not a review).
    check("review: trigger surface is workflow_dispatch ONLY (no cron, #1029)",
          set(triggers) == {"workflow_dispatch"}, list(triggers))
    check("review: a re-run is owner-gated before any secret",
          "guard" in review.get("needs", []) and bool(steps(guard)), review.get("needs"))
    check("review: the guard refuses anyone but the owner / a write collaborator",
          "collaborators/$u/permission" in run_text(guard), "")

    # The picker decides the run: one issue, and every candidate inside a window
    # is a green no-op instead of a body rewrite.
    check("review: the review job is skipped when nothing is reviewable",
          "needs.pick.outputs.action != 'none'" in str(review.get("if", "")), review.get("if"))
    check("review: one reviewer per issue (per-issue concurrency)",
          "issue-review-issue-" in str(review.get("concurrency", {}).get("group", "")),
          review.get("concurrency"))
    check("review: runs only when the picked issue is not empty",
          "needs.pick.outputs.issue != ''" in str(review.get("if", "")), review.get("if"))

    # The window is re-checked BEFORE anything is written (the implementer may
    # have started while the run prepared), and the body's rewrite is verified.
    check("review: the TOCTOU guard re-checks the window before writing",
          "review-issue-guard ISSUE=\"$ISSUE\" PATH=body" in all_run, "")
    check("review: the refined body must keep every invisible marker",
          "review-issue-check-markers" in all_run, "")
    check("review: the window path PROVES the body was not edited",
          "review-issue-body-hash" in all_run and "the window path wrote issue-body.md" in all_run, "")
    check("review: one reply per window (guarded, not hoped for)",
          "review-issue-guard ISSUE=\"$ISSUE\" PATH=window" in all_run, "")
    check("review: it replies on the issue, never by editing it in the window path",
          "gh issue edit" not in str(step(review, "Reply once").get("run", "")), "")
    check("review: the window reply carries the marker the next run reads",
          "<!-- issue-review: window" in all_run and "GITHUB_RUN_ID" in all_run, "")

    # Analysis ships issues: the filing is the implementer's OWN path (dedup,
    # label verification, origin link) and is never allowed to fail silently.
    findings = step(review, "File the gaps")
    check("review: findings are filed through the shared filing path",
          "make findings-check" in findings.get("run", "") and "make file-findings" in findings.get("run", ""),
          findings.get("run", "")[:200])
    check("review: a filing failure is loud (no continue-on-error, no `|| true`)",
          findings.get("continue-on-error") in (None, False) and "|| true" not in findings.get("run", ""), findings)

    # The reviewer refines issues; it never ships code — no push, no branch, no
    # merge, and no write permission beyond issues.
    check("review: no push, branch or merge anywhere",
          all(k not in all_run for k in ("git push", "git checkout -b", "gh pr create",
                                         "gh pr merge", "--admin")), "")
    check("review: permissions are issues: write + contents: read only",
          wf["permissions"] == {"contents": "read", "issues": "write"}, wf["permissions"])
    check("review: the owner PAT is never used (it cannot comment, #124)",
          PAT not in all_run and "secrets.FIXBOT_DISPATCH_TOKEN" not in str(wf), "")

    # Every repo-logic command is a make target; only gh/git orchestration is inline.
    check("review: no raw script invocation in the workflow",
          "python3 scripts/" not in all_run and "scripts/issue_" not in all_run, "")
    check("review: the reviewer's own steps go through make",
          all(target in all_run for target in ("make review-issue-pick", "make review-issue-mark",
                                               "make review-issue-finish", "make review-issue")), "")

    # Issue #344: the pick's diagnostics never become ISSUE. Issue #548: the step takes
    # each value WHOLE and refuses one carrying whitespace (the producer refuses it too),
    # and the resolve step names the defect instead of turning it into a 404.
    pick_run = run_text(pick)
    check("review: the pick takes each value WHOLE — a whitespace split is what truncated it",
          "awk '{print $1}'" not in pick_run and "*[[:space:]]*" in pick_run, pick_run[:600])
    check("review: the pick refuses a non-numeric issue= loudly",
          "*[!0-9]*" in pick_run and "not an issue number" in pick_run, pick_run[:600])
    resolve_run = str(step(review, "Resolve the issue").get("run", ""))
    check("review: the resolve step refuses a non-numeric ISSUE before any gh read",
          "*[!0-9]*" in resolve_run and "not an issue number" in resolve_run
          and resolve_run.index("not an issue number") < resolve_run.index("gh api"), resolve_run[:400])

    # A failing thread step stops the steps that consume its value, and the window
    # close is gated on the window THIS run opened: one broken value, one failure.
    thread = step(review, "Write the issue and its comments")
    check("review: the thread step has an id its consumers can gate on",
          thread.get("id") == "thread", thread.get("id"))
    for name in ("Open the reviewer window", "Route (re-check", "Refine the issue",
                 "Every invisible marker", "Publish the refined body",
                 "Review as a reply", "Prove the window path", "Reply once",
                 "File the gaps"):
        consumed = step(review, name)
        check(f"review: `{name}` is gated on the thread step",
              "steps.thread.outcome == 'success'" in str(consumed.get("if", "")),
              consumed.get("if"))
    close_if = str(step(review, "Close the reviewer window").get("if", ""))
    check("review: the window close is gated on the mark (only a window we opened)",
          "always()" in close_if and "steps.mark.outcome == 'success'" in close_if, close_if)

    # A run that produced nothing to read is a defect, not a green no-op.
    loud = step(review, "Fail loudly")
    check("review: a silent review is a loud failure",
          "produced no comment.md" in loud.get("run", "") and loud.get("continue-on-error") in (None, False), loud)
    check("review: the reviewer window is closed even when a step failed",
          "always()" in str(step(review, "Close the reviewer window").get("if", "")), "")


def test_the_reviewer_never_edits_an_issue_inside_a_window():
    """The two paths are wired to the exact way they touch an issue (#179)."""

    # Given the reviewer pipeline and the two prompt recipes it calls
    wf = load("issue-review-bot.yml")
    review = wf["jobs"]["review"]
    makefile = (ROOT / "Makefile").read_text()
    all_run = "\n".join(run_text(j) for j in wf["jobs"].values())

    # Then  the body path publishes only through the guarded route, and the
    # window path has no body write at all.
    publish = step(review, "Publish the refined body")
    check("paths: the body is published only on the `body` route",
          publish.get("if") == f"{THREAD_GATE} && steps.route.outputs.path == 'body'",
          publish.get("if"))
    refine = step(review, "Refine the issue")
    check("paths: the refinement runs only on the `body` route",
          refine.get("if") == f"{THREAD_GATE} && steps.route.outputs.path == 'body'", refine.get("if"))
    reply = step(review, "Review as a reply")
    check("paths: the reply runs only on the `window` route",
          reply.get("if") == f"{THREAD_GATE} && steps.route.outputs.path == 'window'", reply.get("if"))

    # The two prompts state the hard rule of their path. Issue #549: the RULES live in the
    # reviewer's project skill (the recipes are pointers that preload it), so they are asserted
    # where they live — at the same strength — and the recipes are asserted to preload it.
    body_prompt = makefile.split("_review-issue:")[1].split(".PHONY: review-issue")[0]
    window_prompt = makefile.split("_review-issue-window:")[1].split(".PHONY: review-issue-window")[0]
    review_skill = (ROOT / "agents" / "skills" / "issue-review" / "SKILL.md").read_text()
    check("skill: it must never implement the issue",
          "Never implement" in review_skill, review_skill[:200])
    check("skill: the markers are byte-identical or the run is wrong",
          "byte-identical" in review_skill, "")
    check("skill(window): the body is declared off-limits",
          "off-limits" in review_skill.lower() and "issue-body.md" in review_skill, "")
    check("skill(window): the reply is bounded and must carry evidence",
          "at most 5 bullets" in review_skill and "evidence" in review_skill, "")
    check("skill: the container has no gh, so it forbids running it",
          "no `gh`" in review_skill.lower(), "")
    check("skill: both paths ship their findings as issues",
          "findings.md" in review_skill, "")
    check("prompt(body): the recipe preloads the reviewer's skill",
          "-s issue-review,bot-unattended" in body_prompt, body_prompt[:200])
    check("prompt(window): the recipe preloads the reviewer's skill",
          "-s issue-review,bot-unattended" in window_prompt, window_prompt[:200])
    check("prompt(window): the recipe names its own path",
          "WINDOW path" in window_prompt, window_prompt[:200])
    check("review: the refinement clears `needs-refinement` from the workflow, not the agent",
          "remove-label needs-refinement" in all_run, "")


def test_no_pipeline_opens_a_draft_pr() -> None:
    """Issue #276 / AGENTS.md rule 6e: a run opens a REVIEWABLE PR, never a draft.

    `auto-merge` requires `github.event.pull_request.draft == false`, so a draft is valid,
    green and permanently unmergeable — the run reports success while the only mechanism
    that could land the change is disabled by a flag. The merge side is asserted
    (`auto-merge: never a draft PR`); this is the other half: nothing may OPEN one.
    """
    print("\nissue #276 — a pipeline opens a reviewable PR, never a draft")
    offenders = []
    for path in sorted(WF.glob("*.yml")):
        for run in re.findall(r"gh pr create[^\n]*", path.read_text(encoding="utf-8")):
            if "--draft" in run:
                offenders.append(f"{path.name}: {run.strip()[:80]}")
    check("no `gh pr create` anywhere passes --draft", not offenders, offenders)

    agg = step(load("refresh-bot.yml")["jobs"]["aggregate"], "Commit + open PR if changed")
    check("refresh-bot: its data PR is created ready for review",
          "gh pr create" in agg.get("run", "") and "--draft" not in agg.get("run", ""), agg.get("run", "")[:120])
    impl = load("issue-bot.yml")["jobs"]["implement"]
    pr = step(impl, "Open the PR")
    check("issue-bot: its implementation PR is created ready for review",
          "gh pr create" in pr.get("run", "") and "--draft" not in pr.get("run", ""), pr.get("run", "")[:120])
    cond = str(load("qa-validate.yml")["jobs"]["auto-merge"].get("if", ""))
    check("qa-validate: the merge gate still refuses a draft (the reason for the rule)",
          "draft == false" in cond, cond)


def test_the_fail_loudly_step_asks_whether_the_issue_still_needs_doing():
    """Issue #520: a run whose issue was closed mid-flight is a finished outcome, not a failure.

    Measured on run 39612330011: #183 picked at 14:37, PR #517 merged and closed it at 14:38, and
    the run ended RED at 14:41 over work that had been done. The step must ask the ONE seam
    (`make issue-state`) FIRST, treat 4 (closed) as GREEN with a comment on the thread, and leave
    every other outcome exactly as red as it was.
    """
    # Given the implementer pipeline's final failure step
    wf = load("issue-bot.yml")
    failing = step(wf["jobs"]["implement"], "Fail loudly when the implementation did not happen")
    body = failing.get("run", "")

    # Then  the state read comes first, and cannot abort the step before it branches
    check("issue-bot: the failure step asks the issue's state FIRST (issue #520)",
          "make issue-state" in body
          and body.index("make issue-state") < body.index('SCOPE_ERROR:-'),
          body[:200])
    check("issue-bot: the state read runs under `set +e` so the step can branch on it",
          "set +e" in body and "STATE_RC=$?" in body, "")

    # And  a CLOSED issue ends the run GREEN, with ONE marker-deduplicated comment
    check("issue-bot: a CLOSED issue (exit 4) ends the run GREEN",
          'if [ "$STATE_RC" = "4" ]' in body, body[:300])
    closed_branch = body.split('if [ "$STATE_RC" = "4" ]')[1].split("\n          fi")[0]
    check("issue-bot: …and says so on the issue thread with the default token",
          "gh issue comment" in closed_branch and "issue-bot-already-fixed" in closed_branch
          and str(failing.get("env", {}).get("GH_TOKEN")) == "${{ github.token }}",
          failing.get("env"))
    check("issue-bot: an unreadable state (exit 2) is NOT excused as closed", '= "2"' not in closed_branch,
          closed_branch[:200])

    # And  the red paths are untouched: a still-open issue with no work, and the token scope
    check("issue-bot: a still-open issue keeps BOTH red paths",
          "produced no implementation" in body and "SCOPE_ERROR" in body
          and body.rstrip().endswith("exit 1"), body[-160:])


def test_issue_bot_asserts_the_base_it_cuts_from() -> None:
    """Issue #271 / AGENTS.md rule 6n: a branch is cut from the FETCHED base, asserted.

    The old resume path was `git checkout "$BRANCH"` in a clone holding ONE ref
    (`actions/checkout` + `ref: master`), so it died with `pathspec ... did not match any
    file(s) known to git` — and the marker-word assertion on it stayed green. The base a
    fresh runner clone starts from is only `origin/master` by accident, so it is asserted
    before anything is implemented, and both branch paths go through the one Makefile seam.
    """
    print("\nissue #271 — the base is fetched and asserted before a branch is cut")
    ib = load("issue-bot.yml")
    impl = ib["jobs"]["implement"]
    impl_steps = steps(impl)
    names = [str(st.get("name", "")) for st in impl_steps]
    base = next((st for st in impl_steps if "make base-check" in str(st.get("run", ""))), None)
    check("issue-bot: asserts the base it cuts from (make base-check)", base is not None, names)
    check("issue-bot: the assertion is a step of the implement job, run only when implementing",
          base is not None and "implement == 'true'" in str(base.get("if", "")), base and base.get("if"))
    check("issue-bot: it runs BEFORE anything is implemented",
          base is not None
          and names.index(str(base.get("name"))) < names.index("Implement the issue (Hermes, through make)"),
          names)
    body = run_text(impl)
    check("issue-bot: the branch is adopted at commit time, never a bare checkout (issue #500)",
          "make branch-adopt" in body and "git switch -c" not in body, "")
    check("issue-bot: the commit is rebased onto the fetched tip before the push (issue #500)",
          0 <= body.find("make base-rebase") < body.find("git push"), "")
    rb = load("refresh-bot.yml")
    # `aggregate` cuts `ci/trending-refresh-<UTC>` after ~40 min of searching, so its
    # checkout is behind by construction and the STRICT refusal would discard the run
    # (issue #448, measured: run 39329834698, 4/4 legs green, nothing merged). It must
    # ADVANCE onto the fetched base instead — and must NOT carry `base-check`, which
    # would fail the job again the moment master moves.
    agg = [st for st in steps(rb["jobs"]["aggregate"]) if "make base-advance" in str(st.get("run", ""))]
    check("refresh-bot: the job that cuts ci/trending-refresh-* advances onto the fetched base",
          bool(agg) and "origin/master" in str(agg[0].get("name", "")), "")
    check("refresh-bot: the aggregate does NOT run the strict base-check (it has written nothing yet)",
          not [st for st in steps(rb["jobs"]["aggregate"]) if "make base-check" in str(st.get("run", ""))],
          [st.get("name") for st in steps(rb["jobs"]["aggregate"])])


#: Steps whose `run` WRITES an issue — creates one, or labels / comments on one.
#: AGENTS.md §6b states the rule for exactly this class of write: "issue reads and
#: comments use the default `github.token` with `permissions: issues: write` (the
#: PAT has no Issues scope)". Measured twice now: the PAT was refused a comment
#: (#124) and the data-gap filing lost its label while `gh` returned 0 (#277).
_ISSUE_WRITE = re.compile(
    r"gh\s+issue\s+(?:create|edit|comment|close|reopen)"
    r"|make\s+(?:data-gap-issue|file-findings|issue-skip-note|issue-verdict|issue-outcome"
    r"|code-review-file|queued-alarm)\b")


def _job_can_write_issues(wf: dict, job: dict) -> bool:
    """`issues: write` for the token a step of this job uses.

    A JOB-level `permissions:` block REPLACES the workflow-level one, so the job's
    own block is the answer when it has one.
    """
    job_perm = job.get("permissions")
    if isinstance(job_perm, str):
        return job_perm == "write-all"
    if isinstance(job_perm, dict):
        return str(job_perm.get("issues", "")).lower() == "write"
    wf_perm = wf.get("permissions")
    if isinstance(wf_perm, str):
        return wf_perm == "write-all"
    if isinstance(wf_perm, dict):
        return str(wf_perm.get("issues", "")).lower() == "write"
    return True  # absent `permissions:` means the default token's default scopes


def test_issue_writes_use_the_default_token():
    """Issue #277: an issue write made with the owner PAT is refused or silently
    dropped — the PAT declares Actions/Contents/Pull-requests/Workflows and NO
    Issues scope. The measured failure is not a 403: `gh issue create --label
    data-gap-analysis` returned 0 having applied NO label, `gh issue edit
    --add-label` then could not repair it, the step was `continue-on-error`, and
    BOTH bot queues stayed empty (`make issue-queue` -> `candidates=0`,
    `make review-issue-pick` -> `action=none`) while every run reported green.
    This is the class rule, not the site: EVERY step that writes an issue must use
    the token that can write one.
    """
    problems: list[str] = []
    checked = 0
    for f in sorted(WF.glob("*.yml")):
        wf = load(f.name)
        for job_name, job in (wf.get("jobs") or {}).items():
            if not isinstance(job, dict):
                continue
            for st in steps(job):
                run = str(st.get("run", "") or "")
                if not _ISSUE_WRITE.search(run):
                    continue
                checked += 1
                token = str((st.get("env") or {}).get("GH_TOKEN", ""))
                where = f"{f.name}:{job_name}:{st.get('name')}"
                if "github.token" not in token:
                    problems.append(f"{where} writes an issue without the default token ({token or 'no GH_TOKEN'})")
                elif not _job_can_write_issues(wf, job):
                    problems.append(f"{where} writes an issue but its job does not declare `issues: write`")
    check("ci: issue-writing steps are discovered (the guard is not vacuous)", checked >= 5, checked)
    check("ci: every issue write uses the token that can write issues", not problems, problems)

    # …and the measured case, named so the fix cannot be reverted quietly
    agg = load("refresh-bot.yml")["jobs"]["aggregate"]
    filer = next((s for s in steps(agg) if "make data-gap-issue" in str(s.get("run", ""))), {})
    check("refresh-bot: the data-gap filer uses the default token",
          "github.token" in str((filer.get("env") or {}).get("GH_TOKEN", "")), filer.get("env"))
    check("refresh-bot: the aggregate job asks for `issues: write`",
          str((agg.get("permissions") or {}).get("issues", "")).lower() == "write", agg.get("permissions"))


#: Any step that calls a repo target. `make <target>` only exists where the
#: Makefile is, and the Makefile only exists where the job checked the repo out.
_MAKE_CALL = re.compile(r"(?m)(?:^|\s)make\s+[a-z][a-z0-9-]*")


def test_a_step_that_calls_make_runs_after_the_checkout():
    """Issue #281: issue-bot's `implement` job ran `make issue-thread` in step 2,
    before `actions/checkout` in step 3 — so the sweep died with

        make: *** No rule to make target 'issue-thread'.  Stop.

    and steps 3-18 (checkout, base-check, images, smoke, announce, implement, push,
    PR, fix loop) were ALL skipped: the implementer could not implement anything
    while every other bot kept running. A bare runner has no Makefile, so this is
    the invariant: a `make` call needs the checkout to have happened first.
    """
    problems: list[str] = []
    checked = 0
    for f in sorted(WF.glob("*.yml")):
        wf = load(f.name)
        for job_name, job in (wf.get("jobs") or {}).items():
            if not isinstance(job, dict):
                continue
            job_steps = steps(job)
            checkout_at = next((i for i, s in enumerate(job_steps)
                                if str(s.get("uses", "")).startswith("actions/checkout")), None)
            for i, s in enumerate(job_steps):
                if not _MAKE_CALL.search(str(s.get("run", "") or "")):
                    continue
                checked += 1
                where = f"{f.name}:{job_name}:{s.get('name')}"
                if checkout_at is None:
                    problems.append(f"{where} calls make in a job that never checks the repo out")
                elif i < checkout_at:
                    problems.append(f"{where} calls make at step {i + 1}, BEFORE the checkout at {checkout_at + 1}")
    check("ci: make-calling steps are discovered (the guard is not vacuous)", checked >= 10, checked)
    check("ci: every `make` call happens after its job's checkout", not problems, problems)

    # …and the measured case, named: the implementer's resolver must need NO repo,
    # while the thread it reads is rendered after the checkout.
    impl = load("issue-bot.yml")["jobs"]["implement"]
    names = [str(s.get("name", "")) for s in steps(impl)]
    resolver = next((s for s in steps(impl) if str(s.get("name", "")).startswith("Resolve the issue")), {})
    check("issue-bot: the resolver calls no repo target", not _MAKE_CALL.search(str(resolver.get("run", ""))),
          str(resolver.get("run", ""))[:200])
    thread = next((s for s in steps(impl) if "issue-thread" in str(s.get("run", ""))), None)
    check("issue-bot: the thread is rendered by a step of the implement job", thread is not None, names)
    check("issue-bot: …after the checkout",
          thread is not None
          and names.index(str(thread.get("name")))
          > names.index("Checkout master (PAT, so its push re-triggers CI)"), names)
    check("issue-bot: an empty thread is a loud failure",
          thread is not None and "test -s issue.md" in str(thread.get("run", "")), "")


#: A `gh` subcommand whose owner/repo is resolved IMPLICITLY — from the git
#: remote — and so needs either a checkout or `GH_REPO` in the environment.
#: `gh api repos/$REPO/...` carries its own path and is never matched.
_GH_IMPLICIT = re.compile(r"\bgh\s+(?:pr|issue|run|release|workflow|label|search)\b([^\n|;&]*)")


def test_gh_before_the_checkout_names_the_repo():
    """`gh` resolves owner/repo from a git remote. A job that writes to the PR
    BEFORE it checks anything out dies with `fatal: not a git repository` — and
    because the announce step is what fails, the checkout and the whole fix loop
    are SKIPPED. Measured on PR #330 (run 39027053298): the refresh PR stayed red
    on one dead Hugging Face link and nothing was there to repair it, while every
    run still reported the defect as "fix-bot was dispatched"."""
    offenders = []
    for path in sorted(WF.glob("*.yml")):
        doc = yaml.safe_load(path.read_text()) or {}
        for job_name, job in (doc.get("jobs") or {}).items():
            steps = job.get("steps") or []
            checkout = next((i for i, s in enumerate(steps)
                             if "actions/checkout" in str(s.get("uses", ""))), None)
            job_env = job.get("env") or {}
            for i, step in enumerate(steps):
                if checkout is not None and i >= checkout:
                    continue  # after the checkout, `gh` has the remote
                run = step.get("run") or ""
                for m in _GH_IMPLICIT.finditer(run):
                    if "--repo" in m.group(1) or re.search(r"\s-R\s", m.group(1)):
                        continue  # names the repo itself
                    if "GH_REPO" in job_env or "GH_REPO" in (step.get("env") or {}):
                        continue
                    offenders.append(f"{path.name}:{job_name}:{step.get('name', '?')}")
    check("gh before a checkout: no job calls gh implicitly without GH_REPO",
          not offenders, offenders)

    # (The measured case was fix-bot's `fix` job, PR #330; it left the tree with
    # the pipeline (issue #814). The scan above still covers every remaining job.)



def test_the_validate_job_checks_out_the_pr_tree_not_the_merge_result():
    """Issue #432: `pull_request` checks out the MERGE COMMIT by default, so `make
    openspec-check` compared the index with a tree carrying every OTHER open change and
    reported it stale on branches whose index was current — a PR could not go green while a
    sibling merged first. The gate is about the contributor's own tree."""
    doc = load("qa-validate.yml")
    steps = doc["jobs"]["validate"]["steps"]
    checkout = next(s for s in steps if "actions/checkout" in str(s.get("uses", "")))
    ref = str((checkout.get("with") or {}).get("ref", ""))
    check("qa-validate: the validate job checks out the PR head",
          "github.event.pull_request.head.sha" in ref, ref)
    check("qa-validate: … and falls back to github.sha on a push to master",
          "github.sha" in ref, ref)
    check("qa-validate: full history is still fetched (authorship guard, #317)",
          str((checkout.get("with") or {}).get("fetch-depth")) == "0", checkout.get("with"))

#: Pipelines no PR runs at all: `schedule` / `workflow_dispatch` only, so a broken edit to one
#: is invisible to the PR that makes it — qa-validate never executes it (issue #231). Each MUST
#: name the test module that exercises its logic inside `make test`, and the map is itself
#: checked in both directions so it cannot lie or go stale.
DISPATCH_ONLY_COVERAGE = {
    "code-review-bot.yml": "tests/test_workflows.py",     # guard, issue writes, step order
    "issue-bot.yml": "tests/test_issue_review.py",        # the queue, the windows, the pick
    "issue-review-bot.yml": "tests/test_issue_review.py",
    "bot-health.yml": "tests/test_bot_health.py",          # the decision it makes (issue #488)
    "queued-alarm.yml": "tests/test_queued_run_alarm.py",  # the decision it makes
    "pr-health.yml": "tests/test_pr_health.py",  # the silent-PR decision it makes
    "publish-agent-image.yml": "tests/test_workflows.py",  # disabled publish workflow: inspection only
    "refresh-bot.yml": "tests/test_refresh_run_block.py",  # the window block it composes
    "architecture-bot.yml": "tests/test_architecture_bot.py",  # the block it regenerates, its guard
    "security-scan.yml": "tests/test_workflows.py",  # issue #1185: guard, the five make targets, dispatch-only
}

#: Events that mean "a pull request runs this pipeline".
PR_EXERCISE_EVENTS = ("pull_request", "pull_request_target", "push")


def workflow_triggers(doc: dict) -> set:
    """The event names a workflow declares in `on:` (PyYAML turns bare `on` into True)."""
    on = doc.get("on", doc.get(True))
    if isinstance(on, str):
        return {on}
    if isinstance(on, list):
        return {str(x) for x in on}
    if isinstance(on, dict):
        return {str(k) for k in on}
    return set()


def coverage_problems(triggers: dict, coverage: dict) -> list:
    """Every pipeline PR-exercised, or named with the test that covers it (issue #231)."""
    problems = []
    for name, events in sorted(triggers.items()):
        runs_on_pr = bool(set(events) & set(PR_EXERCISE_EVENTS))
        cov = coverage.get(name)
        if runs_on_pr and cov:
            problems.append(f"{name}: a PR already runs it "
                            f"({sorted(set(events) & set(PR_EXERCISE_EVENTS))}) — drop it from "
                            f"DISPATCH_ONLY_COVERAGE so the map cannot claim otherwise")
        elif not runs_on_pr and not cov:
            problems.append(f"{name}: runs only on {sorted(events) or ['nothing']} — no PR "
                            f"exercises it and no coverage is named (issue #231)")
        elif cov and not (ROOT / cov).is_file():
            problems.append(f"{name}: coverage module {cov} does not exist")
    return problems


def test_every_pipeline_is_exercised_on_a_pr_or_names_its_coverage():
    """A dispatch-only pipeline ships broken (issue #231): nothing on a PR runs it, so a bad
    step, a bad `needs:` or a renamed target is discovered by the first real run — with
    secrets and side effects — instead of by the PR that made it."""
    triggers = {}
    for path in sorted(WF.glob("*.yml")):
        triggers[path.name] = workflow_triggers(yaml.safe_load(path.read_text()) or {})
    problems = coverage_problems(triggers, DISPATCH_ONLY_COVERAGE)
    check("pipelines: every workflow is PR-exercised or names the test that covers it",
          not problems, problems)
    check("pipelines: the coverage map is not empty (a vacuous guard)", bool(DISPATCH_ONLY_COVERAGE),
          "")
    # A guard that cannot fail proves nothing: an unclassified dispatch-only pipeline is REFUSED.
    fake = coverage_problems({"new-bot.yml": {"workflow_dispatch"}}, {})
    check("pipelines: an unclassified dispatch-only workflow FAILS the guard", bool(fake), fake)
    # …and a stale entry (PR-triggered, yet listed as dispatch-only) is refused too.
    stale = coverage_problems({"qa-validate.yml": {"pull_request", "push"}},
                              {"qa-validate.yml": "tests/test_workflows.py"})
    check("pipelines: a stale coverage entry is refused", bool(stale), stale)
    # Every named module must be discovered by the one test runner (scripts/run_tests.sh runs
    # tests/test_*.py), so "covered" means "executed by make test".
    undiscovered = [m for m in DISPATCH_ONLY_COVERAGE.values()
                    if not (m.startswith("tests/test_") and m.endswith(".py"))]
    check("pipelines: every coverage module is one the test runner discovers",
          not undiscovered, undiscovered)



def test_the_closure_check_reruns_when_the_pr_body_is_edited():
    """Issue #290: the check's input is the PR BODY, and a body changes without a commit.
    `qa-validate` triggers on the default `pull_request` types (no `edited`), so a body that
    broke its closure kept a green check until an unrelated push."""
    doc = load("pr-closure.yml")
    triggers = doc.get("on") or doc.get(True) or {}
    types = set((triggers.get("pull_request") or {}).get("types") or [])
    check("pr-closure: it triggers on a BODY EDIT", "edited" in types, sorted(types))
    check("pr-closure: … and on the ordinary PR events",
          {"opened", "synchronize", "reopened"} <= types, sorted(types))
    steps = doc["jobs"]["closure"]["steps"]
    check("pr-closure: the closure job checks the repository out",
          any("actions/checkout" in str(s.get("uses", "")) for s in steps), [s.get("name") for s in steps])
    check("pr-closure: it runs the check through the Makefile (rule 6m)",
          any(s.get("run", "").strip() == "make pr-closure" for s in steps),
          [s.get("run") for s in steps])
    check("pr-closure: it needs the guard (rule 6j)",
          doc["jobs"]["closure"].get("needs") == "guard", doc["jobs"]["closure"].get("needs"))
    # …and the pipeline stays READ-ONLY: it never pushes, comments or merges.
    body = json.dumps(doc)
    offenders = [w for w in ("git push", "gh pr merge", "gh pr comment", "--admin") if w in body]
    check("pr-closure: read-only (no push, no comment, no merge)", not offenders, offenders)
    # qa-validate keeps its own closure gate: this pipeline ADDS a trigger, it does not move it.
    qa = load("qa-validate.yml")
    qa_steps = [s.get("run", "").strip() for s in qa["jobs"]["validate"]["steps"]]
    check("pr-closure: qa-validate still runs the closure check itself",
          "make pr-closure" in qa_steps, qa_steps[-6:])


def test_a_job_that_runs_the_suite_checks_out_the_whole_history() -> None:
    """issue #552: `make test` reads `git log`, so a shallow checkout reds it by construction.

    `actions/checkout` defaults to `fetch-depth: 1`. The refresh `aggregate` job runs the QA pass
    (`make qa-report` → `validate` + `test`) on that default, and `make test` includes
    `check-commit-authorship`, which reads `git log origin/master..HEAD` — measured on run
    40126898852: `[qa-report] make test reported findings (rc=2)`, `is-shallow-repository=true`.
    Because the aggregate treats its QA pass as advisory ("data still lands for review"), that
    permanent red made a REAL defect indistinguishable from standing noise, and the run stayed
    green. Every job that runs the suite must therefore ask for the full history.
    """
    print("\nissue #552 — a job that runs `make test` checks out the whole history")
    callers: list[str] = []
    for path in sorted(WF.glob("*.yml")):
        doc = load(path.name)
        for name, job in (doc.get("jobs") or {}).items():
            runs = [re.sub(r"(?m)^\s*#.*$", "", s.get("run") or "") for s in steps(job)]
            if not any(re.search(r"make\s+(test|qa-report|check-commit-authorship)\b", r)
                       for r in runs):
                continue
            callers.append(f"{path.name}:{name}")
            full = [s for s in steps(job)
                    if str((s.get("uses") or "")).startswith("actions/checkout")
                    and str((s.get("with") or {}).get("fetch-depth")) == "0"]
            check(f"{path.name} {name}: the checkout is the full history (fetch-depth: 0)",
                  bool(full), [s.get("uses") for s in steps(job)])
    check("the guard found the jobs that run the suite (not vacuous)", len(callers) >= 2, callers)
    refresh = load("refresh-bot.yml")["jobs"]["aggregate"]
    check("refresh-bot aggregate: it really is the QA runner",
          any("make qa-report" in (s.get("run") or "") for s in steps(refresh)), "")


def test_issue_bot_salvages_a_detached_runs_work() -> None:
    """issue #554: rc=3 AFTER implementing must not throw the change away.

    The unattended contract is preloaded, but a model can still call `clarify` once — measured on
    run 40168796244, ~30 minutes in, after implementing: Hermes detached (rc=3) and the job's
    "any non-zero rc means no implementation" discarded a finished change (no commit, no push, no
    PR). The tree is the evidence, so the shipped step reads it and the push/fail conditions
    follow. This runs the REAL step text against a real git repo, in both shapes.
    """
    print("\nissue #554 — a detached run's work is salvaged, not discarded")
    impl = load("issue-bot.yml")["jobs"]["implement"]
    salvage = step(impl, "Did the agent leave work behind")
    push = step(impl, "Commit + push the branch")
    fail = step(impl, "Fail loudly")

    check("salvage: the step exists and is not gated on the exit code",
          bool(salvage) and "steps.impl.outputs.rc" not in (salvage.get("if") or ""), salvage.get("if"))
    check("salvage: it reads the tree", "git status --porcelain" in (salvage.get("run") or ""), "")
    check("push: it runs when the tree is dirty, whatever the rc was",
          "steps.salvage.outputs.dirty == 'true'" in (push.get("if") or ""), push.get("if"))
    check("fail: a salvaged run is not reported as a failed implementation",
          "steps.salvage.outputs.dirty != 'true'" in (fail.get("if") or ""), fail.get("if"))

    # And the shipped step really behaves: clean tree -> dirty=false, changed tree -> dirty=true.
    import subprocess
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        repo = Path(td) / "repo"
        repo.mkdir()
        subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
        (repo / "README.md").write_text("x\n")
        subprocess.run(["git", "add", "-A"], cwd=repo, check=True)
        subprocess.run(["git", "-c", "user.email=a@b", "-c", "user.name=a", "commit", "-qm", "x"],
                       cwd=repo, check=True)
        script = (salvage.get("run") or "").replace("${{ steps.impl.outputs.rc }}", "3")
        for shape, mutate, want in (("clean", False, "false"), ("dirty", True, "true")):
            if mutate:
                (repo / "changed.txt").write_text("work\n")
            out = Path(td) / "gh_output"
            out.write_text("")
            subprocess.run(["bash", "-c", script], cwd=repo, check=True,
                           env=dict(os.environ, GITHUB_OUTPUT=str(out)))
            check(f"salvage: a {shape} tree reports dirty={want}",
                  f"dirty={want}" in out.read_text(), out.read_text())
            subprocess.run(["git", "checkout", "-q", "--", "."], cwd=repo, check=True)
            subprocess.run(["git", "clean", "-qfd"], cwd=repo, check=True)


def test_a_red_fix_loop_reds_the_run() -> None:
    """issue #558: a red implementation must not report success, and must be repairable.

    Measured on run 40174402542 / PR #557: the loop printed `[fix-loop] still RED after N round(s)`
    and the job still said `Fix loop against the PR branch: completed/success`, because the loop's
    exit code was captured into `green=false` and nothing acted on it. And `dispatch-fixbot` fired
    only for `ci/trending-refresh-*`, so an implementer's PR (`ci/data-gap-<n>-…`) had no repairer at
    all — the PR sat red and unmergeable until a human looked.
    """
    print("\nissue #558 — a red loop reds the run (issue #814: its repairer is the loop's own job now)")
    impl = load("issue-bot.yml")["jobs"]["implement"]
    names = [s.get("name") for s in steps(impl)]
    loop_at = next((i for i, n in enumerate(names) if n and "Fix loop" in n), None)
    red = step(impl, "Fail when the implementation is not green")
    check("issue-bot: the red-run step exists", bool(red), names[-6:])
    check("issue-bot: it fires exactly when the loop was not green",
          "steps.loop.outputs.green == 'false'" in (red.get("if") or ""), red.get("if"))
    check("issue-bot: it really fails the step", "exit 1" in (red.get("run") or ""), "")
    check("issue-bot: it runs AFTER the fix loop",
          loop_at is not None and (red.get("name") in names)
          and names.index(red.get("name")) > loop_at, (loop_at, red.get("name")))

    qa = load("qa-validate.yml")["jobs"]
    check("qa-validate: a red validate dispatches no repairer (issue #814 retired fix-bot)",
          "dispatch-fixbot" not in qa, list(qa))
    check("qa-validate: the loop's own job is where the repair lives",
          bool(red), "the red-run step is the repair boundary")


def test_a_detached_fix_round_leaves_its_transcript_behind() -> None:
    """issue #566: rc=3 must not be a dead end — the REDACTED transcript is the artifact.

    fix-bot run 40180788039 died three times with `Input required; detached without cancelling`
    and the artifact held only `qa-report.txt`, so the question the model asked was unrecoverable
    and the next reader could only guess (which is what happened). The scrubbed agent log travels
    with the report; the RAW capture must never be the uploaded one (rule 3d).
    """
    print("\nissue #566 — a detached fix round leaves its (redacted) transcript behind")
    job = load("issue-bot.yml")["jobs"]["implement"]
    uploads = [s for s in steps(job)
               if "upload-artifact" in str(s.get("uses", ""))
               and "qa-report" in str(s.get("with", {}))]
    check("implementer: the QA artifact exists", bool(uploads), [s.get("name") for s in steps(job)])
    paths = " ".join(str(u.get("with", {}).get("path", "")) for u in uploads)
    check("implementer: it carries the scrubbed agent log", "implement.scrubbed.log" in paths, paths)
    check("implementer: it never uploads the RAW capture", "implement.log" not in paths.replace(
        "implement.scrubbed.log", ""), paths)


def test_the_issue_is_re_read_right_before_the_agent_starts():
    """Issue #522: the pick is a SNAPSHOT, so the state is re-read before the spend.

    The pick reads the issue once; the run then checks out, ensures images, smokes the model
    and reads the thread. `auto-merge` lands PRs continuously, so an issue picked at T can be
    closed at T+8m — measured on #520's class (run 39612330011) and on #183, where a run
    implemented for 20 minutes on an issue that no longer existed.
    """
    wf = load("issue-bot.yml")
    job = wf["jobs"]["implement"]
    ss = steps(job)
    runs = [str(s.get("run", "")) for s in ss]

    recheck = next((i for i, r in enumerate(runs) if "make issue-state" in r), None)
    impl = next((i for i, r in enumerate(runs) if "make implement-issue" in r), None)
    checkout = next((i for i, s in enumerate(ss) if "actions/checkout" in str(s.get("uses", ""))), None)

    check("recheck: a step re-reads the issue's state before implementing",
          recheck is not None, [s.get("name") for s in ss])
    check("recheck: it runs BEFORE the agent starts",
          recheck is not None and impl is not None and recheck < impl, (recheck, impl))
    check("recheck: it runs AFTER the checkout (a `make` target needs the repo, rule 6d)",
          recheck is not None and checkout is not None and checkout < recheck, (checkout, recheck))
    check("recheck: it is the step right before the agent",
          recheck is not None and impl is not None and impl - recheck == 1, (recheck, impl))

    step_run = runs[recheck] if recheck is not None else ""
    check("recheck: rc=4 (closed) is a GREEN no-op that comments on the issue",
          '"$RC" = "4"' in step_run and "gh issue comment" in step_run, step_run[:400])
    check("recheck: rc=2 (unreadable) fails LOUDLY, never a pass",
          '"$RC" = "2"' in step_run and "::error" in step_run, step_run[:600])
    check("recheck: it publishes closed= so the spend steps can skip",
          "closed=true" in step_run and "closed=false" in step_run, step_run[:600])

    for needle in ("Implement the issue", "Apply the implementer's verdict",
                   "Did the agent leave work behind?"):
        st = step(job, needle)
        check(f"recheck: `{needle}` is gated on the re-read",
              "steps.recheck.outputs.closed != 'true'" in str(st.get("if", "")), st.get("if"))

    fail_loud = next((s for s in ss if "Fail loudly when the implementation did not happen"
                      in str(s.get("name", ""))), None)
    check("recheck: the fail-loud step is gated too, so a closed issue is not reported RED",
          fail_loud is not None
          and "steps.recheck.outputs.closed != 'true'" in str(fail_loud.get("if", "")),
          fail_loud and fail_loud.get("if"))


def _makefile_commands() -> dict[str, list[str]]:
    """Every target's recipe COMMAND lines, comments and blanks skipped."""
    commands: dict[str, list[str]] = {}
    target = None
    for line in (ROOT / "Makefile").read_text().splitlines():
        if line.startswith("\t"):
            body = line.strip()
            if target and body and not body.startswith("#"):
                commands.setdefault(target, []).append(body)
            continue
        # issue #752: the generator scan's own line view, not a private matcher
        # (the copy here counted `.PHONY:` lines as targets the scan skips).
        target = arch_bot.target_at_line(line)
    return commands


def _makefile_prerequisites() -> dict[str, list[str]]:
    """{target: its DIRECT prerequisite names} from the Makefile's `target: prereq…` lines.

    The description comment after the prerequisites is stripped and variable tokens are
    not prerequisites. Target detection is the ONE scan (`arch_bot.target_at_line`),
    never a second matcher (issue #752).
    """
    prereqs: dict[str, list[str]] = {}
    for line in (ROOT / "Makefile").read_text().splitlines():
        target = arch_bot.target_at_line(line)
        if target is None:
            continue
        rest = line.split(":", 1)[1].split("##", 1)[0]
        prereqs[target] = [tok for tok in rest.split() if "$" not in tok and "=" not in tok]
    return prereqs


def _recipe_block_commands() -> dict[str, list[str]]:
    """{target: its recipe COMMAND lines}, the CONDITIONAL branches INCLUDED.

    `_makefile_commands` drops its owner on `ifeq`/`else`/`endif` because
    `target_at_line` deliberately returns None for those directives, so a recipe inside a
    conditional looked like it belonged to NO target — the redirect guard could not see
    the `python-env-image` host branch (issue #1457). This view keeps the last target
    across conditional directives so a prerequisite's whole recipe block is inspectable.
    """
    recipes: dict[str, list[str]] = {}
    target = None
    for line in (ROOT / "Makefile").read_text().splitlines():
        if line.startswith("\t"):
            body = line.strip()
            if target and body and not body.startswith("#"):
                recipes.setdefault(target, []).append(body)
            continue
        found = arch_bot.target_at_line(line)
        if found:
            target = found
    return recipes


#: A shell redirection that moves STDOUT off fd 1 (the file another step reads).
_STDOUT_OFF_FD1 = re.compile(r">\s*/dev/null|>&2|>&-|&>\s*/dev/null")
#: Recipes that cannot write anything at all — the seam's documented escapes.
_SILENT_NOOPS = ("@:", "@true", "@exit 0")


def _silent_recipe(cmd: str) -> bool:
    """A recipe that cannot reach fd 1: `@`-prefixed AND its stdout moved off it.

    `@` alone is NOT silence: a prefixed recipe still lets the command's OWN stdout
    through (measured, issue #1457 — `ensure_image.py` prints its verdict), which is why
    the guard requires the redirection too.
    """
    if not cmd.startswith("@"):
        return False
    if _STDOUT_OFF_FD1.search(cmd):
        return True
    return cmd.strip() in _SILENT_NOOPS


def _prerequisite_closure(target: str, prereqs: dict[str, list[str]]) -> set[str]:
    """Every prerequisite of `target`, transitively (a prerequisite may pull another)."""
    seen: set[str] = set()
    stack = [target]
    while stack:
        for pre in prereqs.get(stack.pop(), []):
            if pre not in seen:
                seen.add(pre)
                stack.append(pre)
    return seen


def test_a_recipe_redirected_into_a_file_never_echoes_its_own_command():
    """Issue #539: `make` echoes each recipe line, and one workflow redirects a target
    straight into a file another step READS as content.

    Measured: `make issue-thread REPO=… ISSUE=… > issue.md` writes
    `python3 scripts/issue_thread.py --issue 547 --repo andyholst/trending-local-llms` as
    the FIRST line of `issue.md` — the file the implementer reads as its specification.
    The same shape would put an echoed command inside `pr-body.md`, the body GitHub parses
    for the closing keyword. A redirect into `*.log` is deliberately exempt: a log is
    captured output, and the echoed command is noise that gets scrubbed anyway.
    """

    # Given every `make <target> … > <file>` a workflow performs
    redirected: dict[str, str] = {}
    for wf in sorted((ROOT / ".github" / "workflows").glob("*.yml")):
        for i, line in enumerate(wf.read_text().splitlines(), 1):
            if line.lstrip().startswith("#"):
                continue  # a comment describing a command is not a redirect
            # `->` in prose and `|` pipelines are not redirects into a file
            m = re.search(r"\bmake\s+([a-z][a-z0-9-]*)[^|>]*?(?<![-\d])>>?\s*([^\s`&;]+)", line)
            if not m or "GITHUB_OUTPUT" in line:
                continue
            if m.group(2).endswith(".log"):
                continue
            redirected.setdefault(m.group(1), f"{wf.name}:{i}")

    check("make echo: a workflow redirects a make target into a file (non-vacuous)",
          bool(redirected), redirected)

    # Then  each such recipe is SILENT, so the file holds only the product's own output
    commands = _makefile_commands()
    noisy = {t: [c for c in commands.get(t, []) if not c.startswith("@")]
             for t, _where in redirected.items()}
    noisy = {t: cmds for t, cmds in noisy.items() if cmds}
    check("make echo: every redirected recipe is silenced (@), so no echoed command lands in the file",
          not noisy, noisy)

    # And  a PREREQUISITE of a redirected target reaches the SAME stdout, so its recipe
    #      must be silent too (issue #1457: `pr-body` -> `python-env-image`, whose host
    #      ensure line sat inside an `ifeq` and was invisible to the own-recipe view).
    prereqs = _makefile_prerequisites()
    recipes = _recipe_block_commands()
    noisy_pre: dict[str, list[str]] = {}
    for t, _where in redirected.items():
        for pre in _prerequisite_closure(t, prereqs):
            bad = [c for c in recipes.get(pre, []) if not _silent_recipe(c)]
            if bad:
                noisy_pre[pre] = bad
    check("make echo: every PREREQUISITE recipe of a redirected target is silent (@ + stdout off fd 1)",
          not noisy_pre, noisy_pre)
    check("make echo: `make pr-body > pr-body.md` reaches its python-env-image prerequisite",
          "python-env-image" in _prerequisite_closure("pr-body", prereqs),
          sorted(_prerequisite_closure("pr-body", prereqs)))

    # And   the file the implementer reads is one of them (the measured case, issue #539)
    check("make echo: `make issue-thread > issue.md` is covered by the guard",
          "issue-thread" in redirected, redirected)


def test_a_step_setting_lives_in_env_or_on_the_command_line_never_both():
    """Issue #489: a setting declared twice, where the dead copy reads as authoritative.

    `pr-health.yml` set `MAX_FIXBOT_COMMITS: "2"` in the step's `env:` while the same step ran
    `make pr-health … MAX_FIXBOT_COMMITS=2`, so the env entry changed nothing — and the NEXT step
    (`COMMENT=1`) had no such entry, which is why it received an empty value and crashed
    (run 39530945300). Reading the YAML, the two steps looked configured the same way.
    """
    problems: list[str] = []
    for wf in sorted((ROOT / ".github" / "workflows").glob("*.yml")):
        doc = yaml.safe_load(wf.read_text(encoding="utf-8")) or {}
        for job_name, job in (doc.get("jobs") or {}).items():
            for step in (job or {}).get("steps") or []:
                env = step.get("env") or {}
                run = str(step.get("run") or "")
                for key in env:
                    # An assignment on the command line OVERRIDES the env entry — but passing the
                    # env value through (`REPO="$REPO"`, the idiomatic shape) is not an override:
                    # the step still has ONE source. Only a different value is dead configuration.
                    for m in re.finditer(rf"(?<![\w.-]){re.escape(key)}=(['\"]?)([^\s'\"]*)\1",
                                         run):
                        value = m.group(2)
                        if value.strip() in (f"${key}", f"${{{key}}}"):
                            continue      # the env value, handed on: one source
                        problems.append(f"{wf.name}:{job_name}: {step.get('name')!r} sets {key} "
                                        f"in env: AND overrides it on its command line "
                                        f"({key}={value or '<empty>'})")
    check("step settings: no step declares the same setting twice (issue #489)",
          not problems, problems)

    # And  the measured case: the dispatch cap left the tree with the repairer
    # (issue #814). A pipeline re-introducing MAX_FIXBOT_COMMITS re-introduces this red.
    caps = [p.name for p in (ROOT / ".github" / "workflows").glob("*.yml")
            if "MAX_FIXBOT_COMMITS" in p.read_text()]
    check("step settings: no pipeline caps a repair dispatch any more (issue #814)",
          not caps, caps)


def test_a_captured_recipe_is_silent():
    """Issue #562's follow-up: `OUT=$(make <target>)` captures make's ECHO too.

    Measured in production, twice (runs 40190558547, 40194644167): the sweep's
    `OUT=$(make issue-pick)` captured `python3 scripts/issue_queue.py --pick …` as its
    first line, so `PICK="${OUT#issue=}"` became that command plus the value, the step
    refused it as "not a number", and the pick job failed — the sweep implemented nothing
    for two hours. A stub `make` in a test cannot see this; the REAL recipe's echo is the
    defect, so a captured target must have a silenced recipe for the same reason a
    redirected one must.
    """
    captured: dict[str, str] = {}
    for wf in sorted((ROOT / ".github" / "workflows").glob("*.yml")):
        for i, line in enumerate(wf.read_text().splitlines(), 1):
            if line.lstrip().startswith("#"):
                continue
            for m in re.finditer(r"\$\(\s*make\s+([a-z][a-z0-9-]*)|\b([a-z][a-z0-9-]*)\s*=\s*\$\(\s*make\s+([a-z][a-z0-9-]*)", line):
                target = m.group(1) or m.group(3)
                if target:
                    captured.setdefault(target, f"{wf.name}:{i}")

    check("captured make: a workflow captures a make target's stdout (non-vacuous)",
          bool(captured), captured)

    commands = _makefile_commands()
    noisy = {t: [c for c in commands.get(t, []) if not c.startswith("@")]
             for t in captured}
    noisy = {t: cmds for t, cmds in noisy.items() if cmds}
    check("captured make: every captured recipe is silenced (@), so the value is the FIRST line",
          not noisy, noisy)

    # And the measured case is one of them, so the guard cannot pass by looking elsewhere
    check("captured make: `OUT=$(make issue-pick)` is covered by the guard",
          "issue-pick" in captured, captured)


def test_a_new_change_with_an_unticked_box_never_opens_a_pr():
    """Issue #658: the tasks gate runs BEFORE commit/push/open, so the PR never opens.

    Measured on PRs #654-#657: four bot PRs red on `FAIL <change>: unchecked task
    checkbox(es)`, each diff the change directory ONLY. The gate existed but only
    inside qa-validate — after 19+ minutes of CI and a dispatch-fixbot round had
    already been spent on bookkeeping. Here it runs in the implement job itself.
    """
    wf = load("issue-bot.yml")
    job = wf["jobs"]["implement"]
    ss = steps(job)
    runs = [str(s.get("run", "")) for s in ss]
    names = [str(s.get("name", "")) for s in ss]

    gate = next((i for i, r in enumerate(runs) if "make openspec-tasks-check" in r), None)
    impl = next((i for i, r in enumerate(runs) if "make implement-issue" in r), None)
    commit = next((i for i, r in enumerate(runs) if "make branch-adopt" in r), None)
    open_pr = next((i for i, r in enumerate(runs) if "gh pr create" in r), None)
    outcome = next((i for i, n in enumerate(names) if "outcome on the issue" in n), None)

    check("gate: the implement job runs make openspec-tasks-check", gate is not None, names)
    check("gate: it runs AFTER the agent implements",
          gate is not None and impl is not None and impl < gate, (impl, gate))
    check("gate: it runs BEFORE commit + push",
          gate is not None and commit is not None and gate < commit, (gate, commit))
    check("gate: it runs BEFORE the PR opens",
          gate is not None and open_pr is not None and gate < open_pr, (gate, open_pr))

    gate_step = ss[gate] if gate is not None else {}
    gate_run = runs[gate] if gate is not None else ""
    check("gate: reached through make, never straight into the script (rule 6m)",
          "make openspec-tasks-check" in gate_run
          and "python3 scripts/check_openspec_tasks.py" not in gate_run, gate_run[:300])
    check("gate: a plain failing step — never always(), so commit/push are skipped",
          "always()" not in str(gate_step.get("if", "")), gate_step.get("if"))
    check("gate: commit/push/open-PR steps are NOT always() either",
          all("always()" not in str(ss[i].get("if", "")) for i in (commit, open_pr) if i is not None),
          "")
    check("gate: a refusal still reports on the issue (always() outcome step exists)",
          outcome is not None and "always()" in str(ss[outcome].get("if", "")),
          ss[outcome].get("if") if outcome is not None else None)


def test_the_tasks_gate_runs_only_for_implement_verdicts():
    """Issue #658: refine/close runs add no change and open no PR — they skip the gate."""
    wf = load("issue-bot.yml")
    ss = steps(wf["jobs"]["implement"])

    def _gate():
        for s in ss:
            if "make openspec-tasks-check" in str(s.get("run", "")):
                return s
        return None

    def _push():
        for s in ss:
            if "make branch-adopt" in str(s.get("run", "")):
                return s
        return None

    gate, push = _gate(), _push()
    check("verdict: the gate step exists", gate is not None, "")
    check("verdict: the gate carries the push step's implement gating",
          gate is not None and push is not None
          and " ".join(str(gate.get("if", "")).split())
          == " ".join(str(push.get("if", "")).split()),
          gate.get("if") if gate else None)
    check("verdict: a refine/close verdict skips the gate",
          gate is not None and "steps.verdict.outputs.verdict == 'implement'"
          in str(gate.get("if", "")), gate.get("if") if gate else None)


def test_python_env_seam_routes_migrated_recipes_through_the_container():
    """Slice 1 of #712: the python-env seam. A recipe routed through PYTHON_RUN
    stays a pure `python3 scripts/…` call; the container harness lives in the
    ONE seam, so a host with Docker but not the pinned Python/deps runs it.
    This encodes a real gap: before Slice 1, `make openspec-index` and
    `make architecture-check` called `python3` directly on the HOST (the
    runner's OS/toolchain leaked into the pipeline, defeating the fleet's
    container-first rule)."""
    make = (ROOT / "Makefile").read_text(encoding="utf-8")

    # The seam exists once, with the docker harness in it, not per-recipe.
    check("seam: PYTHON_RUN is defined once in the Makefile",
          make.count("PYTHON_RUN :=") == 1
          and "-v \"$$PWD\":/workspace" in make
          and "-w /workspace" in make
          and "PYTHONUNBUFFERED=1" in make
          and "--user $$(id -u):$$(id -g)" in make,
          "PYTHON_RUN := count: " + str(make.count("PYTHON_RUN :=")))

    # openspec-index routes through the seam, keeping the pure command.
    idx = make.index("openspec-index:")
    idx_block = make[idx:make.index("\n\n", idx)]
    check("seam: openspec-index runs through $(PYTHON_RUN) as a pure command",
          "$(PYTHON_RUN) python3 scripts/openspec_index.py --write" in idx_block
          and "$(PYTHON_RUN)" in idx_block.split(":")[1],
          idx_block.replace("\n", " | "))

    # architecture-check routes BOTH guard steps through the seam.
    arch = make.index("architecture-check:")
    arch_block = make[arch:make.index("\n\n", arch)]
    check("seam: architecture-check runs both steps through $(PYTHON_RUN)",
          "$(PYTHON_RUN) python3 scripts/architecture_check.py" in arch_block
          and "$(PYTHON_RUN) python3 scripts/architecture_bot.py --check" in arch_block,
          arch_block.replace("\n", " | "))

    # python-env-image ensure target exists and is a prerequisite of both.
    check("seam: python-env-image target exists",
          re.search(r"^python-env-image:\s*##", make, re.M) is not None
          and "ensure_image.py ensure-python" in make)
    check("seam: python-env-image is ensured before both migrated targets",
          "openspec-index: python-env-image" in make
          and "architecture-check: python-env-image" in make)

    # Slice 2 of #712: the guard/validator batch routes through the seam, each
    # still a pure `python3 scripts/…` command (no per-recipe docker harness).
    seeded = {
        "openspec-tasks-check: python-env-image": "python3 scripts/check_openspec_tasks.py $(NAME)",
        "openspec-index-check: python-env-image": "python3 scripts/openspec_index.py --check",
        "findings-check: python-env-image": "python3 scripts/file_findings.py --check",
        "check-secret-output: python-env-image": "python3 scripts/check_secret_output.py check",
        "query-coverage: python-env-image": "python3 scripts/query_coverage.py $(if $(TOP),--top $(TOP),)",
        "action-pin-check: python-env-image": "python3 scripts/action_pin_check.py",
    }
    for target_line, cmd in seeded.items():
        check(f"seam (Slice 2): {target_line.split(':')[0]} routes through $(PYTHON_RUN)",
              target_line in make
              and f"$(PYTHON_RUN) {cmd}" in make,
              f"{target_line.split(':')[0]}: want prefix + pure command but got neither/partial")
    # Slice 3 of #712: the composer batch (#1411) and the keeper PR-body batch
    # (#1399) route through the SAME seam, each still a pure `python3 scripts/…`
    # command. `refresh-pr-body` and `pipeline-failure-ledger-pr-body` are
    # deliberately NOT in this set (they stay host-only — see below).
    slice3 = {
        "pr-title: python-env-image": "python3 scripts/pr_body.py --issue \"$(ISSUE)\" --title --kind \"$(if $(KIND),$(KIND),data-gap)\"",
        "pr-body: python-env-image": "python3 scripts/pr_body.py --issue \"$(ISSUE)\" $(if $(BRANCH),--branch \"$(BRANCH)\",)",
        "architecture-pr-body: python-env-image": "python3 scripts/pr_body.py --for architecture --run-url \"$(RUN_URL)\"",
        "openspec-index-repair-pr-body: python-env-image":
            "python3 scripts/openspec_index_repair.py --print-pr-body --master-sha \"$(MASTER_SHA)\" --run-url \"$(RUN_URL)\"",
        "openspec-invalid-change-repair-pr-body: python-env-image":
            "python3 scripts/openspec_invalid_change_repair.py --print-pr-body --master-sha \"$(MASTER_SHA)\" --run-url \"$(RUN_URL)\" $(if $(RUN_ID),--run-id \"$(RUN_ID)\",)",
        "architecture-block-repair-pr-body: python-env-image":
            "python3 scripts/architecture_block_repair.py --print-pr-body --master-sha \"$(MASTER_SHA)\" --run-url \"$(RUN_URL)\"",
    }
    for target_line, cmd in slice3.items():
        check(f"seam (Slice 3): {target_line.split(':')[0]} routes through $(PYTHON_RUN)",
              target_line in make
              and f"$(PYTHON_RUN) {cmd}" in make,
              f"{target_line.split(':')[0]}: want prefix + pure command but got neither/partial")
    # Slice 4 of #712 (#1494): the remaining PURE utility batch routes through the
    # SAME seam, each still a pure `python3 scripts/…` command (no per-recipe
    # docker harness). The two `self-archive-*` targets need the git-common-dir
    # mount and are covered by the Slice 4b block below (#712 Slice 4b / #1495).
    slice4 = {
        "architecture-refresh: python-env-image": "python3 scripts/architecture_bot.py --write",
        "openspec-record-pr: python-env-image":
            "python3 scripts/openspec_record_pr.py --issue \"$(ISSUE)\" --pr \"$(PR)\"",
        "check-agent-skills: python-env-image": "python3 scripts/check_agent_skills.py check",
        "agent-skills-report: python-env-image": "python3 scripts/check_agent_skills.py report",
        "cron-install-check: python-env-image": "python3 scripts/cron_install_check.py",
        "vetted-performance: python-env-image": "python3 scripts/vetted_performance.py $(ARGS)",
        "secret-output-report: python-env-image": "python3 scripts/check_secret_output.py report",
        "scrub-log: python-env-image":
            "python3 scripts/scrub_log.py --in \"$(FILE)\" $(if $(LOG_OUT),--out \"$(LOG_OUT)\",) --tail $(or $(TAIL),40)",
    }
    for target_line, cmd in slice4.items():
        check(f"seam (Slice 4): {target_line.split(':')[0]} routes through $(PYTHON_RUN)",
              target_line in make
              and f"$(PYTHON_RUN) {cmd}" in make,
              f"{target_line.split(':')[0]}: want prefix + pure command but got neither/partial")

    # Slice 4b of #712 (#1495): the two self-archive targets read the repo's git
    # common dir AND a host-side baseline file, so PYTHON_RUN gains the SAME
    # GIT_COMMON_DIR mount TEST_RUN has plus conditional forwarding of the
    # SELF_ARCHIVE_* env/path. Both recipes stay PURE `python3 scripts/…` commands.
    seam = make[make.index("PYTHON_RUN :="):].split("\n\n", 1)[0]
    check("seam (Slice 4b): PYTHON_RUN mounts the git common dir",
          "-v \"$(GIT_COMMON_DIR):$(GIT_COMMON_DIR)\"" in seam, seam)
    check("seam (Slice 4b): PYTHON_RUN forwards the host baseline path and env",
          "-v \"$(dir $(SELF_ARCHIVE_BASELINE)):$(dir $(SELF_ARCHIVE_BASELINE))\"" in seam
          and "-e SELF_ARCHIVE_BASELINE" in seam
          and "-e SELF_ARCHIVE_REF" in seam
          and "-e SELF_ARCHIVE_RESTORE" in seam, seam)
    slice4b = {
        "self-archive-snapshot: python-env-image": "python3 scripts/self_archive_guard.py snapshot",
        "self-archive-guard: python-env-image": "python3 scripts/self_archive_guard.py check",
    }
    for target_line, cmd in slice4b.items():
        check(f"seam (Slice 4b): {target_line.split(':')[0]} routes through $(PYTHON_RUN)",
              target_line in make
              and f"$(PYTHON_RUN) {cmd}" in make,
              f"{target_line.split(':')[0]}: want prefix + pure command but got neither/partial")

    # The gh-bound and pre-image-ensure targets stay HOST-side (documented
    # exceptions) — they must NOT gain a PYTHON_RUN prefix in this slice. The
    # pr-closure.yml message gates join them in Slice 3: that workflow runs them
    # before any image-ensure, so routing them would force a python-env build at
    # the top of a webhook gate. `refresh-pr-body` (its window comes from `gh api`
    # and a host WINDOW_FILE) and `pipeline-failure-ledger-pr-body` (its RUN_URL is
    # read from the env PYTHON_RUN does not forward, and LEDGER is a host path)
    # join them too.
    for host_only in ("openspec-archive-check", "check-commit-authorship",
                      "file-findings", "verify-closure",
                      "pr-message-check", "issue-message-check", "commit-message-check",
                      "refresh-pr-body", "pipeline-failure-ledger-pr-body"):
        block = make[make.index(host_only + ":"):]
        block = block[: block.index("\n\n")] if "\n\n" in block else block
        check(f"seam (Slice 3): {host_only} stays host-only (no PYTHON_RUN)",
              "$(PYTHON_RUN)" not in block,
              f"{host_only} was routed into the container when it must stay host-side")



def test_arm64_smoke_declares_qemu_handler_before_it():
    """Issue #1739: the arm64 smoke needs a pinned QEMU handler on the amd64 runner."""
    job = load("refresh-bot.yml")["jobs"]["build"]
    names = [s.get("name", "") for s in steps(job)]
    smoke_i = next((i for i, n in enumerate(names) if "Prove the arm64 base runs" in n), None)
    check("ci: the arm64 base QEMU smoke step exists", smoke_i is not None, names)
    qemu = [s for s in steps(job) if "setup-qemu-action" in s.get("uses", "")]
    check("ci: build declares exactly one setup-qemu-action", len(qemu) == 1,
          [s.get("uses") for s in qemu])
    if qemu and smoke_i is not None:
        qi = names.index(qemu[0].get("name", ""))
        check("ci: the QEMU step runs before the arm64 smoke", qi < smoke_i,
              f"qemu@{qi} smoke@{smoke_i}")
        ref = qemu[0]["uses"].split("@")[-1]
        check("ci: the QEMU action ref is a 40-hex SHA",
              bool(re.fullmatch(r"[0-9a-f]{40}", ref)), ref)
        check("ci: QEMU platforms is exactly linux/arm64",
              qemu[0].get("with", {}).get("platforms") == "linux/arm64", qemu[0].get("with"))
        selectors = [s.get("run", "") for s in steps(job)
                     if "uname" in s.get("run", "") or "platform.machine" in s.get("run", "")]
        check("ci: no uname/arch selector in the build job", not selectors, selectors)


def test_arm64_smoke_keeps_one_platform_verdict():
    """Issue #1739: registering emulation adds no second publish-platform contract."""
    job = load("refresh-bot.yml")["jobs"]["build"]
    qemu = [s for s in steps(job) if "setup-qemu-action" in s.get("uses", "")]
    check("ci: QEMU emulation is registered once (no second platform list)",
          len(qemu) == 1, len(qemu))
    if qemu:
        sys.path.insert(0, str(ROOT / "scripts"))
        import image_manifest_check as imc
        required = {f"{os}/{arch}" for os, arch in imc.REQUIRED_PLATFORMS}
        declared = set(qemu[0].get("with", {}).get("platforms", "").split(","))
        check("ci: emulated platform is within REQUIRED_PLATFORMS",
              declared <= required, f"declared={declared} required={required}")
        check("ci: QEMU registers no amd64 emulation", "linux/amd64" not in declared, declared)
    src = (ROOT / "scripts" / "ensure_image.py").read_text()
    check("ci: publisher still derives --platform from REQUIRED_PLATFORMS",
          "REQUIRED_PLATFORMS" in src and "--platform" in src, "")


def test_arm64_smoke_execs_aarch64_child():
    """Issue #1739: the smoke execs the arm64 child and reads its version file."""
    smoke = next((s for s in steps(load("refresh-bot.yml")["jobs"]["build"])
                  if "Prove the arm64 base runs" in s.get("name", "")), {})
    run = smoke.get("run", "")
    check("ci: smoke execs arm64 hermes --version",
          "docker run --rm --platform linux/arm64" in run and "hermes --version" in run, run)
    check("ci: smoke reads the arm64 version file", "cat /opt/hermes-version.txt" in run, run)
    check("ci: smoke selects no arch via uname/platform.machine",
          "uname" not in run and "platform.machine" not in run, run)


def test_test_image_arm64_smoke_declares_qemu_handler() -> None:
    """Issue #1747: the test-image job's arm64 smoke needs its OWN QEMU handler.

    #1739 registered one in `build` only; run 45657191852 died at
    `make test-image-smoke` with `exec /usr/local/bin/python3: exec format error`.
    """
    job = load("refresh-bot.yml")["jobs"]["test-image"]
    names = [s.get("name", "") for s in steps(job)]
    smoke_i = next((i for i, n in enumerate(names) if "Prove the arm64 test image runs" in n), None)
    check("ci: the arm64 test-image QEMU smoke step exists", smoke_i is not None, names)
    qemu = [s for s in steps(job) if "setup-qemu-action" in s.get("uses", "")]
    check("ci: test-image declares exactly one setup-qemu-action", len(qemu) == 1,
          [s.get("uses") for s in qemu])
    if qemu and smoke_i is not None:
        qi = names.index(qemu[0].get("name", ""))
        check("ci: test-image QEMU step runs before the arm64 smoke", qi < smoke_i,
              f"qemu@{qi} smoke@{smoke_i}")
        ref = qemu[0]["uses"].split("@")[-1]
        check("ci: test-image QEMU action ref is the pinned 40-hex SHA",
              ref == "99012661954931238ded8c8b007157a8430204e1", ref)
        check("ci: test-image QEMU platforms is exactly linux/arm64",
              qemu[0].get("with", {}).get("platforms") == "linux/arm64", qemu[0].get("with"))


def main() -> int:
    print("workflow wiring: refresh-bot -> qa-validate -> auto-merge (fix-bot retired, #814)")
    test_every_pipeline_is_exercised_on_a_pr_or_names_its_coverage()
    test_refresh_bot()
    test_arm64_smoke_declares_qemu_handler_before_it()
    test_arm64_smoke_keeps_one_platform_verdict()
    test_arm64_smoke_execs_aarch64_child()
    test_test_image_arm64_smoke_declares_qemu_handler()
    test_the_refresh_search_job_forwards_every_credential_its_leg_uses()
    test_the_rebuild_decision_is_one_tested_unit()
    test_the_validate_job_checks_out_the_pr_tree_not_the_merge_result()
    test_the_closure_check_reruns_when_the_pr_body_is_edited()
    test_every_workflow_declares_an_explicit_scoped_concurrency_group()
    test_qa_validate()
    test_index_repair_job_is_the_event_driven_keeper_for_a_red_master_index_gate()
    test_architecture_repair_job_is_the_sibling_keeper_for_a_red_master_architecture_gate()
    test_invalid_change_repair_job_is_the_sibling_keeper_for_an_incomplete_active_change()
    test_keeper_dedup_counts_only_mergeable_keepers()
    test_qa_validate_header_points_at_pinned_action_howto()
    test_fix_pipeline_retired()
    test_issue_bot_pr_body_actually_closes_the_issue()
    test_every_committing_bot_job_commits_as_the_agent()
    test_the_agent_identity_has_one_definition()
    test_owner_guards()
    test_guard_behaviour()
    test_guard_is_before_any_secret()
    test_every_bot_guard_with_a_cron_has_the_schedule_bypass()
    test_only_the_refresh_pipeline_carries_a_schedule()
    test_renovate_json5_helper_strips_comments_and_trailing_commas_without_touching_strings()
    test_renovate_app_config_carries_the_weekly_cadence_without_a_workflow_cron()
    test_agents_md_forbids_an_agent_dispatching_a_pipeline()
    test_the_guard_registry_is_derived_from_the_tree()
    test_a_repo_event_run_is_admitted_by_its_guard()
    test_a_guarded_pipeline_gates_the_jobs_that_read_secrets()
    test_bot_verification_protocol_is_documented_and_guarded()
    test_nothing_pushes_master()
    test_auto_merge()
    test_auto_merge_holds_a_do_not_merge_labeled_pr()
    test_auto_merge_holds_a_non_conforming_body()
    test_images_follow_their_inputs()
    test_every_job_prepares_the_images_it_uses()
    test_issue_bot_push_scope_rejection()
    test_issue_bot_scrubs_the_agent_stream_before_it_reaches_the_log()
    test_issue_bot()
    test_issue_bot_asserts_the_base_it_cuts_from()
    test_no_pipeline_opens_a_draft_pr()
    test_qa_validate_runs_the_openspec_gate()
    test_secret_output_guard_wired_into_qa_validate()
    test_action_pin_guard_wired_into_qa_validate()
    test_weekly_security_scan_slice1_targets()
    test_security_scan_pipeline_is_guarded_dispatch_only_and_runs_the_five_targets()
    test_security_scan_is_dispatch_only_with_named_coverage()
    test_the_failure_filer_watches_the_security_scan_pipeline()
    test_the_failure_filer_watches_the_bot_health_pipeline()
    test_implement_prompt_requires_openspec_and_findings()
    test_the_implement_leg_never_leaves_an_owed_rulebook_row_bare()
    test_issue_bot_files_findings_only_when_green()
    test_issue_bot_announces_its_window()
    test_issue_bot_reports_its_own_outcome_when_it_dies_before_its_verdict()
    test_the_fail_loudly_step_asks_whether_the_issue_still_needs_doing()
    test_the_queue_rule_has_one_implementation()
    test_issue_review_bot()
    test_the_reviewer_never_edits_an_issue_inside_a_window()
    test_issue_writes_use_the_default_token()
    test_a_step_that_calls_make_runs_after_the_checkout()
    test_gh_before_the_checkout_names_the_repo()
    test_unit_tests_really_run()
    test_a_job_that_runs_the_suite_checks_out_the_whole_history()
    test_issue_bot_salvages_a_detached_runs_work()
    test_a_red_fix_loop_reds_the_run()
    test_a_detached_fix_round_leaves_its_transcript_behind()
    test_a_recipe_redirected_into_a_file_never_echoes_its_own_command()
    test_a_step_setting_lives_in_env_or_on_the_command_line_never_both()
    test_a_captured_recipe_is_silent()
    test_the_issue_is_re_read_right_before_the_agent_starts()
    test_python_env_seam_routes_migrated_recipes_through_the_container()
    test_a_new_change_with_an_unticked_box_never_opens_a_pr()
    test_the_tasks_gate_runs_only_for_implement_verdicts()
    test_the_corrupt_tag_fallback_is_announced_on_the_pr()
    test_the_attribution_step_runs_before_the_ledger_landing_step()
    test_a_workflow_that_drops_the_attribution_step_is_red()
    print(f"\nPASSED {_PASS} | FAILED {_FAIL}")
    return 1 if _FAIL else 0


def test_the_corrupt_tag_fallback_is_announced_on_the_pr():
    """(Issue #1120) the validate job captures ONLY the allowlisted fallback key
    and a gated, default-token step calls `make announce-image-fallback`.

    The seam (scripts/ensure_image.py) prints one `corrupt-tag-fallback=<image>=<tag>`
    line per rebuilt image AND appends it to `$IMAGE_FALLBACK_REPORT` when that env
    is set — so the step never captures the command's stream through a shell log
    (check_secret_output refuses a captured log without a redactor, issue #351);
    it reads the report file into ONE allowlisted `corrupt_fallback` key (rule 3f,
    never whole stdout) and a `pull_request`-only step announces it.
    """
    wf = load("qa-validate.yml")
    steps = wf["jobs"]["validate"]["steps"]
    by_id = {s.get("id"): s for s in steps if s.get("id")}
    for sid in ("image-ensure", "openspec-check"):
        step = by_id[sid]
        check(f"qa: {sid} names the report file its seam writes",
              "IMAGE_FALLBACK_REPORT" in (step.get("env") or {}), str(step.get("env")))
        body = step["run"]
        check(f"qa: {sid} runs the bare gate (no shell capture of its stream)",
              f"make {sid.replace('-check', '-check') if sid == 'openspec-check' else 'image-ensure'}\n" in body
              and "tee" not in body and "grep" not in body, body[-300:])
        check(f"qa: {sid} writes only the allowlisted key into GITHUB_OUTPUT (rule 3f)",
              "corrupt_fallback" in body
              and body.count("GITHUB_OUTPUT") == 1
              and "printf '%s=%s\\n' corrupt_fallback" in body, body[-300:])
    check("qa: validate keeps `issues: read` (the #779 lifecycle guard) and exports the fallback",
          wf["jobs"]["validate"]["permissions"].get("issues") == "read"
          and wf["jobs"]["validate"].get("outputs", {}).get("corrupt_fallback")
          == "${{ steps.collect-fallback.outputs.corrupt_fallback }}",
          str(wf["jobs"]["validate"].get("permissions")))
    collect = by_id.get("collect-fallback")
    check("qa: ONE step combines the report keys into the job output (rule 3f: allowlisted key only)",
          collect is not None and "corrupt_fallback" in collect["run"]
          and collect["run"].count("GITHUB_OUTPUT") == 1
          and "printf '%s=%s\\n' corrupt_fallback" in collect["run"],
          (collect or {}).get("run", "missing"))
    # A STEP cannot raise GITHUB_TOKEN scope, so the write must live in its own job.
    announce_steps = [(jname, s) for jname, job in wf["jobs"].items()
                      for s in job.get("steps", [])
                      if "announce-image-fallback" in s.get("run", "")]
    check("qa: exactly one step in the pipeline calls make announce-image-fallback",
          len(announce_steps) == 1, str([j for j, _ in announce_steps]))
    jname, step = announce_steps[0]
    job = wf["jobs"][jname]
    check("qa: the announcer is its OWN job, so `validate` never gains a write scope",
          jname != "validate" and job["permissions"].get("issues") == "write"
          and job["permissions"].get("contents") == "read", str(job["permissions"]))
    check("qa: the announce job is gated on a captured fallback and pull_request only",
          "github.event_name == 'pull_request'" in job["if"]
          and "needs.validate.outputs.corrupt_fallback" in job["if"], job.get("if", ""))
    check("qa: the announce job runs after validate (the only producer of its input)",
          "validate" in (job.get("needs") or []), str(job.get("needs")))
    check("qa: the announce step runs exactly the Makefile target",
          step["run"].strip() == "make announce-image-fallback", step.get("run", ""))
    check("qa: the announcement uses the DEFAULT github.token (rule 6e: the owner PAT cannot comment)",
          (step.get("env") or {}).get("GH_TOKEN") == "${{ github.token }}", str(step.get("env")))
    check("qa: the announcer's IMAGES come from the job output, never a captured stream",
          (step.get("env") or {}).get("IMAGES") == "${{ needs.validate.outputs.corrupt_fallback }}",
          str(step.get("env")))
    makefile = (ROOT / "Makefile").read_text()
    check("makefile: announce-image-fallback is a target running the ONE script (rules 6d/6m)",
          re.search(r"^announce-image-fallback:", makefile, re.M) is not None
          and "python3 scripts/announce_image_fallback.py" in makefile, "target missing")


ATTRIBUTION_TARGET = "pipeline-failure-attribute"
ATTRIBUTION_STEP_HINT = "Report unattributed diagnosed rows"
FILER_TARGET = "make pipeline-failure-issue"
LEDGER_LANDING_HINT = "BODY_TARGET=pipeline-failure-ledger-pr-body"


def _attribution_wiring_problems(doc: dict) -> list[str]:
    """ONE view of `queued-alarm`'s attribution wiring (issue #1053, rules 6d/6m/6r).

    Exactly ONE step calls `make pipeline-failure-attribute`; it runs AFTER the filer (so a
    fresh diagnosis is attributed the same sweep it lands) and BEFORE the ledger-PR landing
    (so a stamped row rides the same reviewed PR); its stamp mode is driven ONLY by the
    owner's dispatch inputs, with the default `github.token` (rule 6e: the owner PAT cannot
    comment) and a report-mode default when no attestation is supplied; and no step reaches
    the ledger script past the Makefile (rule 6m).
    """
    problems: list[str] = []
    steps = doc["jobs"]["alarm"]["steps"]
    runs = [str(s.get("run", "")) for s in steps]
    # The Makefile-only scan (rule 6m) runs FIRST: a step that reaches the ledger script directly is
    # the defect even when it also means the `make` step has vanished — naming only the missing
    # target would hide the bypass.
    for j, r in enumerate(runs):
        if "python3 scripts/pipeline_failure_issue.py" in r:
            problems.append(f"step {j} reaches the ledger script without make (rule 6m)")
    attr = [i for i, r in enumerate(runs) if f"make {ATTRIBUTION_TARGET}" in r]
    if len(attr) != 1:
        problems.append(f"expected exactly one step calling `make {ATTRIBUTION_TARGET}`, "
                        f"found {len(attr)} at {attr}")
        return problems
    i = attr[0]
    step = steps[i]
    filer = [j for j, r in enumerate(runs) if FILER_TARGET in r]
    if not filer:
        problems.append(f"no step calls {FILER_TARGET} — attribution has no diagnosis to work on")
    elif filer[0] > i:
        problems.append("the attribution step runs BEFORE the filer step: a row diagnosed this "
                        "sweep would not be reported until the next one")
    landing = [j for j, r in enumerate(runs) if LEDGER_LANDING_HINT in r]
    if not landing:
        problems.append("no ledger-PR landing step exists — a stamped row would die with the runner")
    elif landing[0] < i:
        problems.append("the attribution step runs AFTER the ledger-PR landing step: the stamped "
                        "row would never reach a reviewed PR")
    env = step.get("env") or {}
    if env.get("GH_TOKEN") != "${{ github.token }}":
        problems.append("the attribution step must annotate with the DEFAULT github.token "
                        "(rule 6e: the owner PAT cannot comment)")
    for key in ("attribute_run", "attribute_fix_pr", "attribute_guard", "attribute_evidence"):
        if key not in str(env):
            problems.append(f"the step does not read the owner's dispatch input `{key}` — "
                            "a stamp would arrive with no attestation to check")
    body = str(step.get("run", ""))
    if "else" not in body or f"make {ATTRIBUTION_TARGET}" not in body.split("else")[-1]:
        problems.append("the step has no report-mode default: with no attestation it must still "
                        "run the target so the unattributed tail is loud")
    if "gh_pat" in body or "gh_pat" in str(env):
        problems.append("the attribution step uses an owner PAT — it writes a comment, which the "
                        "default token is for (rule 6e)")
    return problems


def test_the_attribution_step_runs_before_the_ledger_landing_step():
    """(Issue #1053, rule 6r) `make pipeline-failure-attribute` is wired into the sweep that
    can LAND a ledger change, in the order that makes a stamped row mergeable: after the filer,
    before the ledger PR."""
    doc = load("queued-alarm.yml")
    problems = _attribution_wiring_problems(doc)
    check("queued-alarm: the attribution wiring is in place (one step, filer → attribute → land)",
          not problems, problems)
    makefile = (ROOT / "Makefile").read_text()
    check("makefile: pipeline-failure-attribute is a target (rules 6d/6m)",
          re.search(rf"^{'pipeline-failure-attribute'}:", makefile, re.M) is not None
          and ".PHONY: pipeline-failure-attribute" in makefile, "target missing")


def test_a_workflow_that_drops_the_attribution_step_is_red():
    """(Issue #1053, rule 6c) the wiring guard can fail: the pre-change workflow — `origin/master`
    before this change carried NO attribution step — and a step moved AFTER the landing must both
    go RED, naming what is missing."""
    doc = load("queued-alarm.yml")
    steps = doc["jobs"]["alarm"]["steps"]
    runs = [str(s.get("run", "")) for s in steps]
    i = next(k for k, r in enumerate(runs) if f"make {ATTRIBUTION_TARGET}" in r)
    landed = next(k for k, r in enumerate(runs) if LEDGER_LANDING_HINT in r)

    dropped = dict(doc)
    dropped["jobs"] = {"alarm": dict(doc["jobs"]["alarm"],
                                     steps=steps[:i] + steps[i + 1:])}
    red = _attribution_wiring_problems(dropped)
    check("a workflow with the attribution step removed is RED (the origin/master shape)",
          bool(red) and any(ATTRIBUTION_TARGET in p for p in red), str(red))

    after = dict(doc)
    kept = steps[i]
    rest = steps[:i] + steps[i + 1:]
    rest_runs = [str(s.get("run", "")) for s in rest]
    at_landing = next(k for k, r in enumerate(rest_runs) if LEDGER_LANDING_HINT in r)
    after["jobs"] = {"alarm": dict(doc["jobs"]["alarm"],
                                   steps=rest[:at_landing + 1] + [kept] + rest[at_landing + 1:])}
    moved = _attribution_wiring_problems(after)
    check("the same step moved AFTER the ledger landing is RED",
          bool(moved) and any("AFTER the ledger-PR landing" in p for p in moved), str(moved))

    silent = dict(doc)
    bad_step = dict(steps[i])
    bad_step["run"] = "python3 scripts/pipeline_failure_issue.py --attribute-report\n"
    silent["jobs"] = {"alarm": dict(doc["jobs"]["alarm"],
                                    steps=steps[:i] + [bad_step] + steps[i + 1:])}
    bypassed = _attribution_wiring_problems(silent)
    check("a step that reaches the script past the Makefile is RED (rule 6m)",
          any("without make" in p for p in bypassed), str(bypassed))


# ---------------------------------------------------------------------------
# security-scan pipeline (issue #1185): the five pinned scan targets (issue #1175)
# get their dispatch-only pipeline, and the failure filer (rule 6r) watches it.
# ---------------------------------------------------------------------------

SECURITY_SCAN_WF = "security-scan.yml"
SECURITY_SCAN_TARGETS = (
    "containerfile-scan",
    "trivy-scan",
    "grype-scan",
    "syft-sbom",
    "security-scan-self-test",
)


def _security_scan_problems(doc: dict) -> list:
    """The wiring contract of the security-scan pipeline, ONE function so the
    mutation proofs below reuse it (rule 6m: the workflow reaches the scans only
    through `make <target>`; rule 6j: the guard is its own first job)."""
    problems: list = []
    jobs = doc.get("jobs") or {}
    if "guard" not in jobs:
        problems.append("no guard job (rule 6j)")
        return problems
    gsteps = steps(jobs["guard"])
    if not any("guard" in str(st.get("name", "")).lower() for st in gsteps):
        problems.append("the guard job carries no guard step")
    if "secrets." in str(jobs["guard"].get("env", {})) + str(gsteps):
        problems.append("the guard job touches a secret")
    on = doc.get("on") or doc.get(True) or {}
    if not isinstance(on, dict) or "workflow_dispatch" not in on:
        problems.append("pipeline is not workflow_dispatch")
    if "schedule" in on:
        problems.append("security-scan carries a schedule (rule 6t, #1029)")
    if "pull_request" in on or "push" in on:
        problems.append("security-scan must not trigger on pull_request/push (issue #1185)")
    perms = doc.get("permissions") or {}
    if str(perms.get("contents")) != "read":
        problems.append(f"pipeline permissions are {perms!r}, not contents: read")
    scan = jobs.get("scan")
    if not scan:
        problems.append("no scan job")
        return problems
    if "guard" not in _deps(jobs, "scan"):
        problems.append("the scan job does not need the guard")
    if "secrets." in str(scan.get("env", {})) + str(steps(scan)):
        problems.append("the scan job touches a secret (the scans need none)")
    run_lines = [str(st.get("run", "")) for st in steps(scan)]
    called: set = set()
    for line in run_lines:
        if "scripts/" in line:
            problems.append(f"scan step reaches a script without make: {line.strip()[:80]}")
        # A scanner name may appear ONLY inside its own `make <target>` span. Strip every
        # legitimate target span FIRST, so a step that spells the scanner BINARY
        # (`trivy fs .`, `grype <image>`, `syft dir:`) is what trips this — the #1185 shape
        # the check exists for. Measured defect: the first version searched the raw line and
        # flagged `make trivy-scan` itself, i.e. the contract its own workflow satisfies.
        bare = line.replace("scan_dir", "")
        for target in SECURITY_SCAN_TARGETS:
            bare = re.sub(r"make\s+" + re.escape(target) + r"\b", "", bare)
        if re.search(r"\b(trivy|grype|syft|hadolint)\b", bare):
            problems.append(f"scan step spells a scanner instead of its make target: {line.strip()[:80]}")
        for m in re.finditer(r"\bmake (_?[a-z][a-z0-9-]*)", line):
            called.add(m.group(1))
    missing = sorted(t for t in SECURITY_SCAN_TARGETS if t not in called)
    if missing:
        problems.append(f"targets the scan job never calls: {missing}")
    stray = sorted(t for t in called if t not in SECURITY_SCAN_TARGETS)
    if stray:
        problems.append(f"targets outside the five scan targets: {stray}")
    if not run_lines or not all(f"make {t}" in " ".join(run_lines) for t in SECURITY_SCAN_TARGETS):
        problems.append("a scan target is not run through make")
    # Every scan gate step runs even after a sibling went red (`if: ${{ !cancelled() }}`):
    # a round must REPORT every scanner's finding, not hide the rest behind the first.
    gate_steps = [st for st in steps(scan)
                  if any(f"make {t}" in str(st.get("run", "")) for t in SECURITY_SCAN_TARGETS)]
    unguarded = [str(st.get("name", "")) for st in gate_steps if "cancelled" not in str(st.get("if", ""))]
    if unguarded:
        problems.append(f"scan steps that hide later findings when an earlier one goes red: {unguarded}")
    # The SBOM is an artifact: it must be uploaded, and actions must be SHA-pinned.
    # Only steps that USE an action are pin-able: a `run:` step has no `uses` key at all, and a
    # blank string is not an unpinned action (the first version listed every run step as
    # `unhashed`, which made a fully-pinned workflow look red).
    uses = [str(st.get("uses", "")) for st in steps(scan) if st.get("uses")]
    if not any(st.startswith("actions/upload-artifact@") for st in uses):
        problems.append("the syft SBOM is never uploaded as an artifact")
    unhashed = [u for u in uses if "@" not in u.split("/")[-1] or not re.search(r"@[0-9a-f]{7,40}$", u)]
    if unhashed:
        problems.append(f"actions not pinned to a commit SHA: {unhashed}")
    return problems


def test_security_scan_pipeline_is_guarded_dispatch_only_and_runs_the_five_targets():
    """Issue #1185: `make containerfile-scan`, `trivy-scan`, `grype-scan`, `syft-sbom` and
    `security-scan-self-test` (shipped by issue #1175) are called by a dispatch-only pipeline —
    guard as its own first job, `permissions: contents: read`, NO schedule (rule 6t) and no
    pull_request/push trigger, every target reached only through `make` (rule 6m), every scan
    gate step `if: ${{ !cancelled() }}`, and the SBOM uploaded. Mutation-proves the contract by
    dropping a target and by moving a scanner call past the Makefile."""
    doc = load(SECURITY_SCAN_WF)
    problems = _security_scan_problems(doc)
    check("security-scan: guard + dispatch-only + the five targets through make",
          not problems, problems)

    drop = {"jobs": {"guard": doc["jobs"]["guard"],
                     "scan": dict(doc["jobs"]["scan"],
                                  steps=[st for st in steps(doc["jobs"]["scan"])
                                         if "make security-scan-self-test" not in str(st.get("run", ""))])}}
    red = _security_scan_problems(drop)
    check("a pipeline missing the self-test step is RED (the #1061 shape it exists to prevent)",
          any("security-scan-self-test" in p for p in red), str(red))

    bypassed = {"jobs": {"guard": doc["jobs"]["guard"],
                         "scan": dict(doc["jobs"]["scan"],
                                      steps=[dict(steps(doc["jobs"]["scan"])[0],
                                                  run="python3 scripts/security_scan_self_test.py\n")]
                                      + steps(doc["jobs"]["scan"])[1:])}}
    red2 = _security_scan_problems(bypassed)
    check("a scan step that reaches the script past the Makefile is RED (rule 6m)",
          any("without make" in p for p in red2), str(red2))

    # The scanner-spelling rule must catch the shape it exists for: a step that runs the
    # BINARY instead of its target. A step that spells `make trivy-scan` is the GREEN shape,
    # so the two proofs together pin which spelling the guard accepts (the first version of
    # the guard could not tell them apart and flagged the workflow it was written for).
    def _scan_step_override(index: int, **override) -> dict:
        st = list(steps(doc["jobs"]["scan"]))
        st[index] = dict(st[index], **override)
        return {"jobs": {"guard": doc["jobs"]["guard"], "scan": dict(doc["jobs"]["scan"], steps=st)}}

    trivy_i = next(i for i, st in enumerate(steps(doc["jobs"]["scan"]))
                   if "make trivy-scan" in str(st.get("run", "")))
    binary = _security_scan_problems(
        _scan_step_override(trivy_i, run='trivy fs "${{ github.workspace }}"\n'))
    check("a step that spells the scanner BINARY instead of its make target is RED (the #1185 shape)",
          any("instead of its make target" in p for p in binary), str(binary))
    check("the shipped `make trivy-scan` step is the GREEN shape (the guard does not flag its own target)",
          not any("instead of its make target" in p for p in problems), str(problems))

    # A mutable action tag is the same defect class as a mutable tool image (issue #1175's
    # pin rule): the workflow's SHA-pinned checkout swapped for `@v4` must go RED.
    red3 = _security_scan_problems(_scan_step_override(0, uses="actions/checkout@v4"))
    check("an action pinned to a mutable TAG instead of a commit SHA is RED (the #1175 pin rule)",
          any("not pinned to a commit SHA" in p for p in red3), str(red3))
    check("the shipped SHA-pinned actions are the GREEN shape (run steps are not unpinned actions)",
          not any("not pinned to a commit SHA" in p for p in problems), str(problems))


def test_security_scan_is_dispatch_only_with_named_coverage():
    """Rule 6t (issue #1029): the gatherer is the ONLY cron-scheduled pipeline; security-scan is
    `workflow_dispatch` only, so it must name its test coverage (issue #231) — and a pipeline that
    regains a cron goes RED through the cadence test that walks the whole tree."""
    doc = load(SECURITY_SCAN_WF)
    events = workflow_triggers(doc)
    check("security-scan triggers on workflow_dispatch only", events == {"workflow_dispatch"}, events)
    check("security-scan names its coverage module in DISPATCH_ONLY_COVERAGE",
          DISPATCH_ONLY_COVERAGE.get(SECURITY_SCAN_WF) == "tests/test_workflows.py",
          DISPATCH_ONLY_COVERAGE.get(SECURITY_SCAN_WF))
    problems = coverage_problems({SECURITY_SCAN_WF: events}, {})
    check("security-scan without a coverage entry FAILS the coverage guard", bool(problems), problems)


def test_the_failure_filer_watches_the_security_scan_pipeline():
    """Rule 6r: a red security-scan run must become a tracked issue carrying its own scrubbed
    error block. security-scan joins MAIN_PIPELINES, and — because it has no push and no schedule —
    its DISPATCH-ONLY dispatched runs are its only delivery, so they are tracked (the #1029
    partition keeps a manual dispatch of a cron/push pipeline untracked).

    This drives the filer's REAL selection seam, `pipeline_failure_issue.main_pipeline_failures
    (repo, window_hours, now)`, against a stub `gh` on PATH — the EXTERNAL system only (rule 6m),
    never a stand-in for the selection logic itself. A first version of this test called the seam
    with the fixture as its first argument and died `TypeError: missing 2 required positional
    arguments`, i.e. it never executed the rule it claims to lock."""
    import datetime as dt
    import pipeline_failure_issue as pfi

    check("security-scan.yml is a MAIN pipeline (the filer walks it)",
          SECURITY_SCAN_WF in pfi.MAIN_PIPELINES, pfi.MAIN_PIPELINES)
    check("security-scan.yml is declared dispatch-only in the filer",
          SECURITY_SCAN_WF in pfi.DISPATCH_ONLY_PIPELINES, pfi.DISPATCH_ONLY_PIPELINES)

    NOW = dt.datetime(2026, 11, 21, 12, 0, 0, tzinfo=dt.timezone.utc)
    WINDOW_HOURS = 24

    def canned(run_id, wf, event, branch, conclusion, created="2026-11-21T03:00:00Z") -> dict:
        return {"databaseId": run_id, "workflowName": wf, "name": "scan", "headBranch": branch,
                "headSha": "f" * 40, "event": event, "createdAt": created,
                "conclusion": conclusion, "status": "completed",
                "url": f"https://github.com/octo/repo/actions/runs/{run_id}"}

    FIXTURE = {
        SECURITY_SCAN_WF: [
            canned(1, SECURITY_SCAN_WF, "workflow_dispatch", "master", "failure"),
            canned(2, SECURITY_SCAN_WF, "workflow_dispatch", "ci/keeper", "success"),
            canned(4, SECURITY_SCAN_WF, "workflow_dispatch", "master", "cancelled"),
            # OUT of the window: the filer owes a bounded window, not the whole history.
            canned(3, SECURITY_SCAN_WF, "workflow_dispatch", "master", "failure",
                   created="2026-11-01T03:00:00Z"),
        ],
        # queued-alarm HAS its own alarms and is not dispatch-only, so its dispatch stays untracked.
        "queued-alarm.yml": [canned(10, "queued-alarm.yml", "workflow_dispatch", "master", "failure")],
    }

    with tempfile.TemporaryDirectory() as td_name:
        td = Path(td_name)
        bin_ = td / "bin"
        bin_.mkdir()
        (bin_ / "gh").write_text(
            "#!/usr/bin/env python3\n"
            "# Stub `gh`: answers `run list --workflow <wf>` from a canned file, and the\n"
            "# paginated REST `actions/runs` window feed (issue #1467) in the REAL snake_case\n"
            "# shape the feed serves — an EXTERNAL stand-in only (rule 6m).\n"
            "import json, os, sys\n"
            "from pathlib import Path\n"
            "args = sys.argv[1:]\n"
            "d = Path(os.environ['PIPESTUB_RUNS'])\n"
            "if args[:1] == ['api'] and 'actions/runs?' in args[1]:\n"
            "    q = args[1].split('?', 1)[1]\n"
            "    wf = next((p.split('=', 1)[1] for p in q.split('&') if p.startswith('workflow_id=')), '')\n"
            "    f = d / f\"{wf.replace('.', '_')}.json\"\n"
            "    rows = json.loads(f.read_text()) if f.exists() else []\n"
            "    rest = (('id', 'databaseId'), ('workflow_name', 'workflowName'), ('name', 'name'),\n"
            "            ('head_branch', 'headBranch'), ('head_sha', 'headSha'), ('event', 'event'),\n"
            "            ('created_at', 'createdAt'), ('conclusion', 'conclusion'),\n"
            "            ('status', 'status'), ('html_url', 'url'))\n"
            "    print(json.dumps({'workflow_runs': [{s: r.get(c) for s, c in rest} for r in rows]}))\n"
            "    sys.exit(0)\n"
            "wf = args[args.index('--workflow') + 1] if '--workflow' in args else ''\n"
            "f = d / f\"{wf.replace('.', '_')}.json\"\n"
            "print(json.dumps(json.loads(f.read_text()) if f.exists() else []))\n")
        (bin_ / "gh").chmod(0o755)
        for wf, rows in FIXTURE.items():
            (td / f"{wf.replace('.', '_')}.json").write_text(json.dumps(rows))

        saved = dict(os.environ)
        os.environ["PATH"] = f"{bin_}{os.pathsep}{saved['PATH']}"
        os.environ["PIPESTUB_RUNS"] = str(td)
        try:
            picked = {r["databaseId"] for r in
                      pfi.main_pipeline_failures("octo/repo", WINDOW_HOURS, NOW)}
            original = pfi.MAIN_PIPELINES
            pfi.MAIN_PIPELINES = tuple(w for w in original if w != SECURITY_SCAN_WF)
            try:
                without = {r["databaseId"] for r in
                           pfi.main_pipeline_failures("octo/repo", WINDOW_HOURS, NOW)}
            finally:
                pfi.MAIN_PIPELINES = original
                assert pfi.MAIN_PIPELINES == original, "the mutation restored the real tuple"
        finally:
            os.environ.clear()
            os.environ.update(saved)

    check("a red dispatched security-scan run is SELECTED for filing", 1 in picked, picked)
    check("a CANCELLED dispatched security-scan run is selected too (BAD_CONCLUSIONS)",
          4 in picked, picked)
    check("a green dispatched security-scan run is never selected", 2 not in picked, picked)
    check("a scan run OUTSIDE the window is not selected (window_hours is a real argument)",
          3 not in picked, picked)
    check("a red dispatched run of a pipeline that has its own alarms stays untracked (the #1029 partition)",
          10 not in picked, picked)
    check("removing security-scan from MAIN_PIPELINES makes the filer miss a red scan run (RED on the pre-#1185 script)",
          1 not in without and 4 not in without, without)


def test_the_failure_filer_watches_the_bot_health_pipeline():
    """Rule 6r / issue #1186: a red bot-health dispatch must be tracked, not silent."""
    import pipeline_failure_issue as pfi

    check("bot-health.yml is a MAIN pipeline (the filer walks it)",
          "bot-health.yml" in pfi.MAIN_PIPELINES, pfi.MAIN_PIPELINES)
    check("bot-health.yml is declared dispatch-only in the filer",
          "bot-health.yml" in pfi.DISPATCH_ONLY_PIPELINES, pfi.DISPATCH_ONLY_PIPELINES)


# ---------------------------------------------------------------------------
# Issue #1560 — every workflow declares an explicit, scoped concurrency group
# ---------------------------------------------------------------------------

#: The two PR pipelines: a re-push CANCELS that PR's superseded run. Every other
#: pipeline SERIALISES (queues) its own runs — dropping one would lose its work.
PR_PIPELINES = ("qa-validate.yml", "pr-closure.yml")


def _comment_above_concurrency(path: Path) -> str:
    """The `#` comment block attached directly above a workflow's `concurrency:` key."""
    lines = path.read_text().splitlines()
    for i, line in enumerate(lines):
        if line.startswith("concurrency:"):
            out: list[str] = []
            j = i - 1
            while j >= 0 and (not lines[j].strip() or lines[j].lstrip().startswith("#")):
                if lines[j].lstrip().startswith("#"):
                    out.append(lines[j])
                j -= 1
            return "\n".join(reversed(out))
    return ""


_GROUP_TOKEN = re.compile(r"\$\{\{\s*(.*?)\s*\}\}")


def _eval_group(template: str, ctx: dict) -> str:
    """Resolve the flat `${{ a }}-${{ b }}-${{ c || d }}` group shape #1560 documents.

    Only the shapes this repo writes are supported: a bare dotted path, or
    `<path> || <path>` (the pull_request-number / github.ref fallback). An
    unsupported expression is left unresolved on purpose, so a drifted template
    FAILS the test instead of quietly testing a stale string.
    """

    def one(expr: str):
        cur = ctx
        for part in expr.split("."):
            cur = cur.get(part) if isinstance(cur, dict) else None
            if cur is None:
                return None
        return str(cur)

    def sub(m: "re.Match[str]") -> str:
        expr = m.group(1).strip()
        if "||" in expr:
            left, right = (x.strip() for x in expr.split("||", 1))
            val = one(left) or one(right)
        else:
            val = one(expr)
        return val if val is not None else ""

    return _GROUP_TOKEN.sub(sub, template)


def _group_ctx(workflow: str, event: str, *, pr: int | None = None,
               ref: str = "refs/heads/master") -> dict:
    """A minimal `github` context for the ONE group expression shape."""
    ev: dict = {}
    if pr is not None:
        ev["pull_request"] = {"number": pr}
    return {"github": {"workflow": workflow, "event_name": event, "event": ev, "ref": ref}}


def test_every_workflow_declares_an_explicit_scoped_concurrency_group():
    """Issue #1560 — the owner directive that a new push stops the previous CI run.

    Every `.github/workflows/*.yml` must carry a top-level `concurrency:` block
    with an explicit group and a real boolean `cancel-in-progress`, and that group
    must be DOCUMENTED (a comment attached directly above it naming its scope and
    its cancel choice). `qa-validate`/`pr-closure` are keyed per PR with
    `cancel-in-progress: true`; the other ten serialise their own runs with false,
    and no group reaches into another pipeline's or another purpose's runs.
    """
    files = sorted(WF.glob("*.yml"))
    check("workflows: all 12 pipelines are scanned", len(files) == 12, [f.name for f in files])

    groups: dict[str, str] = {}
    for f in files:
        wf = load(f.name)
        conc = wf.get("concurrency")
        check(f"{f.name}: carries a top-level concurrency block", isinstance(conc, dict), wf.get("concurrency"))
        group = str((conc or {}).get("group", "")).strip()
        check(f"{f.name}: group is explicit and non-empty", bool(group), group)
        check(f"{f.name}: cancel-in-progress is a boolean, not a string",
              isinstance((conc or {}).get("cancel-in-progress"), bool), conc)
        doc = _comment_above_concurrency(f)
        check(f"{f.name}: the group is documented where it is declared",
              "cancel-in-progress" in doc and any(w in doc for w in ("group", "key", "scope")),
              doc[-120:])
        groups[f.name] = group

    # --- the two PR pipelines: cancel a superseded run, per PR -----------------
    for name in PR_PIPELINES:
        wf = load(name)
        g = groups[name]
        check(f"{name}: the group is keyed by this workflow", "github.workflow" in g, g)
        check(f"{name}: a pull_request is keyed by its PR number",
              "github.event.pull_request.number" in g, g)
        check(f"{name}: a non-PR event falls back to github.ref", "github.ref" in g and "||" in g, g)
        check(f"{name}: a re-push cancels the superseded run",
              wf["concurrency"]["cancel-in-progress"] is True, wf["concurrency"])

    # --- the other ten: serialise, and never reach another purpose -------------
    for f in files:
        if f.name in PR_PIPELINES:
            continue
        wf = load(f.name)
        check(f"{f.name}: cancel-in-progress stays FALSE (serialise, never drop a run)",
              wf["concurrency"]["cancel-in-progress"] is False, wf["concurrency"])
        g = groups[f.name]
        if f.name == "issue-bot.yml":
            check("issue-bot: the group is keyed per issue, with a sweep fallback",
                  "github.event.issue.number" in g and "inputs.issue_number" in g and "'sweep'" in g, g)
        else:
            label = str(wf.get("name", ""))
            check(f"{f.name}: the group is this workflow alone (never another pipeline's)",
                  g == label, (g, label))

    # Static groups are unique across the tree: no two purposes share one.
    static = {f.name: groups[f.name] for f in files if "${{" not in groups[f.name]}
    seen: dict[str, str] = {}
    for name, g in static.items():
        check(f"{name}: its static group is not shared with another workflow", g not in seen, (g, seen.get(g)))
        seen[g] = name

    # --- the property itself, resolved from the REAL templates -----------------
    qa, pc = groups["qa-validate.yml"], groups["pr-closure.yml"]
    r1560 = _eval_group(qa, _group_ctx("qa-validate", "pull_request", pr=1560, ref="refs/pull/1560/merge"))
    r1561 = _eval_group(qa, _group_ctx("qa-validate", "pull_request", pr=1561, ref="refs/pull/1561/merge"))
    push = _eval_group(qa, _group_ctx("qa-validate", "push"))
    disp = _eval_group(qa, _group_ctx("qa-validate", "workflow_dispatch"))
    other_pr = _eval_group(pc, _group_ctx("pr-closure", "pull_request", pr=1560, ref="refs/pull/1560/merge"))
    resolved = r1560 + r1561 + push + disp + other_pr
    check("qa-validate: a PR run resolves to a group named for that PR",
          r1560.endswith("-pull_request-1560"), r1560)
    check("no group expression is left unresolved", "${{" not in resolved, resolved)
    check("a re-push cancels ONLY its own PR: another PR's group differs", r1560 != r1561, (r1560, r1561))
    check("another purpose is never cancelled: push != dispatch", push != disp, (push, disp))
    check("another pipeline is never cancelled: pr-closure != qa-validate", other_pr != r1560, (other_pr, r1560))


if __name__ == "__main__":
    raise SystemExit(main())
