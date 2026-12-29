"""A code-review bot for this repo: read the TREE and the PIPELINES, file ONE issue per finding
(issue #253, mirrors asimov-agent/llgenie's code-review-bot / its issue #269).

Analysis, NEVER implementation: it never edits a file, never opens a PR, never merges, never
comments on anyone's PR — its entire output is issues, each carrying the evidence the finding came
from. Every check is DETERMINISTIC (no model anywhere), so a scan is free and cannot invent a
finding.

Two halves:
  * `scan` — the checks read the real tree + the real workflows and print the findings as evidence;
  * `file` — ONE issue per NEW finding, capped per run, deduplicated by the
    `<!-- code-review:<key> -->` marker in the body, so a re-run on an unchanged tree files nothing.

The checks that read the GitHub API (undefined secrets, a workflow that never ran) degrade loudly
when the token cannot answer them, instead of turning a refusal into a silent clean run.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
WORKFLOWS = ".github/workflows"
MARKER = "<!-- code-review:{key} -->"

SECRET_REF = re.compile(r"secrets\.([A-Za-z0-9_]+)")

#: The repo's secret CONTRACT: the names the pipelines legitimately read. This is the
#: authoritative set for `check_secrets_not_defined`, deliberately kept HERE rather than
#: fetched with `gh secret list` — that endpoint needs a token with admin on the repo, so the
#: bot's default `contents: read` token can never answer it and the check was SKIPPED on every
#: production run while the scan still reported "no findings" (issue #278, measured: run
#: 38868116656, `HTTP 403 Resource not accessible by personal access token`).
#:
#: A contract in the tree is also the honest shape: the check exists to catch a workflow naming a
#: secret the repo does not have, and what the repo HAS is config the repository can state.
#: `test_the_declared_secret_contract_matches_what_the_workflows_read` (tests/test_code_review.py)
#: fails when this tuple and the workflows' `secrets.` references disagree in EITHER direction, so
#: it cannot decay into the kind of hand-maintained allowlist #223 complains about: adding a
#: reference forces a declaration, and declaring a name nothing reads fails.
#:
#: `GITHUB_TOKEN` is not listed: GitHub injects it for every run, so `check_secrets_not_defined`
#: exempts it explicitly.
DECLARED_SECRETS = (
    "FIRECRAWL_API_KEY",
    "FIXBOT_DISPATCH_TOKEN",
    "HF_TOKEN",
    "NOUS_PORTAL_API_TOKEN",
    "TYPESAFE_API_KEY",
)
# A `run:` block that reaches into the repo directly: the standing rule is one make target per step.
INLINE_SCRIPT = re.compile(r"(?:^|[^\w./-])((?:python3?\s+)?(?:\./)?(?:scripts/[\w./-]+|tools/[\w./-]+\.sh))\b")
MAKE_CALL = re.compile(r"\bmake\s+[\w-]+")
#: `run:` blocks allowed to be shell: the guard/orchestration steps the rule exempts.
GUARD_ALLOWED = ("gh api", "gh pr", "gh issue", "gh run", "gh search", "gh workflow")


def _read(path: Path) -> str:
    return path.read_text() if path.exists() else ""


def _workflow_files(root: Path) -> list[Path]:
    files = sorted((root / WORKFLOWS).glob("*.yml"))
    if not files:
        files = sorted((root / WORKFLOWS).glob("*.bak"))
    return files


def _steps(text: str) -> list[tuple[str, str]]:
    """(step name, its run block) for every step of a workflow file, comments stripped."""
    out: list[tuple[str, str]] = []
    name = ""
    block: list[str] | None = None
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("#"):
            continue
        if re.match(r"^-\s+name:", stripped):
            name = stripped.split(":", 1)[1].strip().strip("'\"")
        if re.match(r"^-\s+run:", stripped) or re.match(r"^run:", stripped):
            block = []
            tail = stripped.split("run:", 1)[1].strip()
            if tail and tail not in ("|", ">"):
                block.append(tail)
            continue
        if block is not None:
            if line and not line.startswith((" ", "\t")):
                out.append((name, "\n".join(block)))
                block = None
            elif stripped:
                block.append(stripped)
    if block is not None:
        out.append((name, "\n".join(block)))
    return out


def _cron_slots(text: str) -> list[str]:
    return re.findall(r'cron:\s*"([^"]+)"', text)


def _triggers(text: str) -> set[str]:
    """The top-level keys under `on:` — the events that can start this workflow on its own."""
    lines = text.splitlines()
    start = next((n for n, l in enumerate(lines) if l.startswith("on:")), None)
    if start is None:
        return set()
    tail = lines[start].split("on:", 1)[1].strip()
    if tail:
        return {t.strip() for t in tail.strip("[]").split(",") if t.strip()}
    out: set[str] = set()
    for line in lines[start + 1:]:
        if not line.strip() or line.strip().startswith("#"):
            continue
        if not line.startswith(" "):
            break
        if len(line) - len(line.lstrip()) == 2 and ":" in line:
            out.add(line.strip().split(":", 1)[0].strip())
    return out


def _reusable_only(text: str) -> bool:
    """A `workflow_call`-only file is a reusable pipeline: a CALLER starts it, not an event."""
    return _triggers(text) == {"workflow_call"}


def _days_overlap(a: str, b: str) -> bool:
    """Do two crontab day-of-week fields (5th field) overlap? `*` overlaps everything."""
    a, b = (a or "*"), (b or "*")
    if a == "*" or b == "*":
        return True
    seta = {d.strip() for d in a.split(",") if d.strip()}
    setb = {d.strip() for d in b.split(",") if d.strip()}
    return bool(seta & setb)


# --------------------------------------------------------------------------- the checks
def check_workflow_inline_scripts(root: Path) -> list[dict]:
    """A workflow step that runs a repo script directly: the rule is one `make <target>` per step."""
    out = []
    for wf in _workflow_files(root):
        for name, block in _steps(_read(wf)):
            if MAKE_CALL.search(block) or any(a in block for a in GUARD_ALLOWED):
                continue
            for hit in INLINE_SCRIPT.findall(block):
                out.append({
                    "key": f"workflow-inline-scripts/{wf.name}",
                    "title": f"ci: {wf.name} runs a repo script directly instead of a make target",
                    "evidence": (
                        f"`{wf.name}` step \"{name or '(unnamed)'}\" invokes `{hit}` in its `run:` "
                        f"block, while the standing rule is that a workflow's `run:` calls a `make` "
                        f"target and nothing else (AGENTS.md). Only gh/git orchestration that "
                        f"carries no repo logic may stay inline."
                    ),
                    "where": f"{WORKFLOWS}/{wf.name}",
                })
    return out


def _without_comments(text: str) -> str:
    """Drop `#`-comments so a documentation example is not read as a real `secrets.` reference.

    Measured: `.github/workflows/qa-validate.yml` documents the guard with a literal
    ``${{ secrets.X }}`` in a comment. Scanning raw text turns that comment into a finding
    ("the workflows read secrets.X"), so the scan would file an issue about its own prose.
    Splitting on the first `#` can only ever REMOVE a reference, never invent one, so it is
    conservative in the right direction.
    """
    return "\n".join(line.split("#", 1)[0] for line in text.splitlines())


def referenced_secrets(root: Path) -> dict[str, set[str]]:
    """`{secret name: the workflow files that read it}`, comments excluded."""
    used: dict[str, set[str]] = {}
    for wf in _workflow_files(root):
        for name in SECRET_REF.findall(_without_comments(_read(wf))):
            used.setdefault(name, set()).add(wf.name)
    return used


def check_secrets_not_defined(root: Path, defined: set[str]) -> list[dict]:
    """A workflow reads `secrets.X` and X is not in the repo's secret contract: the job env is empty.

    `defined` is the contract (`DECLARED_SECRETS`, optionally unioned with a live
    `gh secret list` read when a token with admin is available). This check is STATIC and
    always runs — it must never be gated on a credential, or a scan reports "no findings"
    while this one silently did not run (issue #278).
    """
    used = referenced_secrets(root)
    out = []
    for name in sorted(used):
        if name in defined or name in ("GITHUB_TOKEN",):
            continue
        files = ", ".join(sorted(used[name]))
        out.append({
            "key": f"secrets-not-defined/{name}",
            "title": f"ci: the workflows read secrets.{name}, which the repo does not define",
            "evidence": (
                f"{files} reference `secrets.{name}`, and that name is not in the repo's secret "
                f"contract (`DECLARED_SECRETS` in scripts/code_review.py). GitHub substitutes an "
                f"EMPTY string for a secret that does not exist, so the job does not fail at "
                f"startup — it fails later, wherever that value is used. Either the secret is "
                f"missing, or the workflow names the wrong one."
            ),
            "where": files,
        })
    return out


def check_workflow_never_ran(root: Path, runs: dict[str, int]) -> list[dict]:
    """A workflow that runs on its own events and has never run: pipeline code nobody exercises.

    A `workflow_call`-only file is NOT judged here: GitHub starts it inside a caller and does not
    count its runs under its own workflow, so "0 runs" there is an artefact, not neglect
    (`reusable-orphan` is the check for those).
    """
    out = []
    for wf in _workflow_files(root):
        text = _read(wf)
        if _reusable_only(text):
            continue
        if runs.get(wf.name, -1) != 0:
            continue
        events = ", ".join(sorted(_triggers(text))) or "none"
        out.append({
            "key": f"workflow-never-ran/{wf.name}",
            "title": f"ci: {wf.name} has never run — no run has ever exercised it",
            "evidence": (
                f"The Actions API reports **0 runs** for `{wf.name}` (startable by: {events}) since "
                f"it was added. A workflow that has never executed is unverified: its guard, its "
                f"permissions, its tags and its make targets have only been reviewed, never run. "
                f"Run it once deliberately, or delete it."
            ),
            "where": f"{WORKFLOWS}/{wf.name}",
        })
    return out


def check_reusable_orphan(root: Path) -> list[dict]:
    """A `workflow_call` pipeline that no other workflow calls: a pipeline that cannot run."""
    files = _workflow_files(root)
    corpus = {wf.name: _read(wf) for wf in files}
    out = []
    for wf in files:
        text = corpus[wf.name]
        if not _reusable_only(text):
            continue
        callers = [n for n, body in corpus.items()
                   if n != wf.name and f"workflows/{wf.name}" in body]
        if callers:
            continue
        out.append({
            "key": f"reusable-orphan/{wf.name}",
            "title": f"ci: {wf.name} is a reusable pipeline that nothing calls",
            "evidence": (
                f"`{wf.name}` declares `workflow_call` as its only trigger, so only another "
                f"workflow can start it — and no workflow in `{WORKFLOWS}/` references "
                f"`workflows/{wf.name}`. Nothing runs it."
            ),
            "where": f"{WORKFLOWS}/{wf.name}",
        })
    return out


def check_cron_collisions(root: Path) -> list[dict]:
    """Two workflows scheduled at the same minute+hour on overlapping days."""
    slots: list[tuple[str, str, str]] = []       # (workflow, "hour:minute", day-of-week)
    for wf in _workflow_files(root):
        for cron in _cron_slots(_read(wf)):
            parts = cron.split()
            if len(parts) < 5 or not parts[0].isdigit() or not parts[1].isdigit():
                continue  # `*`/step crons fire repeatedly; the collision check is for fixed slots
            slots.append((wf.name, f"{parts[1]}:{parts[0].zfill(2)}", parts[4]))
    out = []
    for i, (a, slot_a, days_a) in enumerate(slots):
        for b, slot_b, days_b in slots[i + 1:]:
            if slot_a != slot_b or not _days_overlap(days_a, days_b):
                continue
            out.append({
                "key": f"cron-collisions/{slot_a}-{a}-{b}",
                "title": f"ci: {a} and {b} are both scheduled at {slot_a} UTC",
                "evidence": (
                    f"`{a}` ({days_a}) and `{b}` ({days_b}) share the same minute+hour slot "
                    f"({slot_a} UTC) on overlapping days, so on those days both start together — "
                    f"they contend for the same runner minutes, and for any shared resource they "
                    f"race. Stagger one of them."
                ),
                "where": f"{WORKFLOWS}/{a}, {WORKFLOWS}/{b}",
            })
    return out


# --------------------------------------------------------------------------- gh (read-only: scan + dedup)
def _gh(gh: str, args: list[str]) -> str:
    r = subprocess.run([gh, *args], capture_output=True, text=True)
    if r.returncode != 0:
        raise SystemExit(f"[code-review] {gh} {' '.join(args)} failed ({r.returncode}): {r.stderr.strip()}")
    return r.stdout


def _gh_soft(gh: str, args: list[str], *, skips: str | None = "that check") -> str | None:
    """`gh` output, or None when the call is refused — a refusal degrades LOUDLY.

    `skips` names what the refusal costs, and is `None` when it costs no check at all. The
    distinction is not cosmetic: after #278 the secrets read is refused on EVERY production run
    (it needs admin) while the secrets check still runs, off the repo's declared contract — so
    the old blanket "— that check is SKIPPED this run" was printed one line above an INFO
    saying the opposite. A message that names a consequence it did not have is the same defect
    class as a red check that blames the mirror (#292/#293) and #278 itself.
    """
    r = subprocess.run([gh, *args], capture_output=True, text=True)
    if r.returncode != 0:
        cost = f" — {skips} IS SKIPPED this run" if skips else " — no check is skipped by this refusal"
        print(f"[code-review] WARNING: 'gh {' '.join(args)}' was refused ({r.returncode}): "
              f"{r.stderr.strip().splitlines()[:1]}{cost}",
              file=sys.stderr)
        return None
    return r.stdout


def defined_secrets(gh: str, repo: str) -> set[str] | None:
    """The repo's LIVE secret names, or None when the token cannot read them (needs admin).

    A refusal here costs NO check: the secrets check runs off `DECLARED_SECRETS` regardless,
    and this read only unions in extra names (issue #278).
    """
    out = _gh_soft(gh, ["secret", "list", "--repo", repo, "--json", "name"], skips=None)
    if out is None:
        return None
    return {s.get("name") for s in (json.loads(out or "[]") or []) if s.get("name")}


def workflow_run_counts(gh: str, repo: str) -> dict[str, int] | None:
    """{workflow FILE name: total runs ever}, or None when the token cannot read the runs.

    The runs endpoint addresses a workflow by its FILE name, not its display name.
    """
    out = _gh_soft(gh, ["workflow", "list", "--repo", repo, "--json", "name,path"])
    if out is None:
        return None
    counts: dict[str, int] = {}
    for row in json.loads(out or "[]") or []:
        path = (row.get("path") or "").split("/")[-1]
        if not path:
            continue
        got = _gh_soft(gh, ["api", f"repos/{repo}/actions/workflows/{path}/runs?per_page=1",
                            "--jq", ".total_count"])
        if got is None:
            continue
        try:
            counts[path] = int((got or "0").strip() or 0)
        except ValueError:
            counts[path] = 0
    return counts


def findings(root: Path = REPO_ROOT, gh: str | None = None, repo: str = "",
             secrets: set[str] | None = None, runs: dict[str, int] | None = None) -> list[dict]:
    """Every finding, deterministic: the static checks always run, the live ones when data is given.

    The secrets check is STATIC and is always run, against the repo's declared contract
    (`DECLARED_SECRETS`) unioned with any live read — never gated on a credential, or a scan
    reports "no findings" while a third of its checks silently did not run (issue #278).
    """
    out = (check_workflow_inline_scripts(root) + check_cron_collisions(root)
           + check_reusable_orphan(root)
           + check_secrets_not_defined(root, set(DECLARED_SECRETS) | (secrets or set())))
    if runs is not None:
        out += check_workflow_never_ran(root, runs)
    return out


# --------------------------------------------------------------------------- filing: ONE issue per NEW finding
def issue_body(f: dict) -> str:
    return "\n".join([
        f.get("evidence", "").strip(),
        "",
        f"- found by: the code-review bot (`scripts/code_review.py`, check `{f['key'].split('/')[0]}`)",
        f"- where: `{f.get('where', '')}`",
        "",
        "This is an analysis finding, not a fix: it is filed for a human to accept, refine or "
        "decline. Nothing was changed by the run that filed it.",
        "",
        MARKER.format(key=f["key"]),
    ])


def filed(gh: str, repo: str, key: str) -> bool:
    """Has this finding been filed already? The marker is the memory, so runs stay idempotent."""
    out = _gh(gh, ["issue", "list", "--repo", repo, "--state", "all", "--search",
                   f"\"{MARKER.format(key=key)}\"", "--limit", "5", "--json", "number"])
    return bool(json.loads(out or "[]") or [])


def file_findings(gh: str, repo: str, items: list[dict], cap: int = 3, dry: bool = False) -> list[dict]:
    """Create one issue per NEW finding, up to `cap` per run. Never edits a file, never merges."""
    created = []
    for f in items:
        if len(created) >= cap:
            print(f"[code-review] cap reached: {len(created)}/{cap} issues filed this run")
            break
        if filed(gh, repo, f["key"]):
            print(f"[code-review] already filed: {f['key']}")
            continue
        if dry:
            print(f"[code-review] would file: {f['title']} (key {f['key']})")
            created.append({**f, "dry": True})
            continue
        out = _gh(gh, ["issue", "create", "--repo", repo, "--title", f["title"],
                       "--body", issue_body(f)])
        print(f"[code-review] filed: {out.strip()}")
        created.append({**f, "url": out.strip()})
    return created


def render(items: list[dict]) -> str:
    if not items:
        return "[code-review] no findings: the checks found nothing to file"
    lines = [f"[code-review] {len(items)} finding(s)"]
    for f in items:
        lines += ["", f"- {f['title']}", f"  key: {f['key']}", f"  where: {f.get('where', '')}"]
    return "\n".join(lines)


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="code_review", description=__doc__)
    sub = p.add_subparsers(dest="cmd")
    for name in ("scan", "file"):
        c = sub.add_parser(name)
        c.add_argument("--repo", required=True, help="owner/repo the pipelines belong to")
        c.add_argument("--gh", default="gh")
        c.add_argument("--root", default=str(REPO_ROOT))
        c.add_argument("--json", action="store_true")
        c.add_argument("--static-only", action="store_true",
                       help="skip the checks that read the GitHub API (secrets, run counts)")
        if name == "file":
            c.add_argument("--cap", type=int, default=3)
            c.add_argument("--dry", action="store_true")

    args = p.parse_args(argv)
    if not args.cmd:
        p.error("need a command: scan | file")
    root = Path(args.root)
    secrets = runs = None
    unchecked: list[str] = []
    if not args.static_only:
        secrets = defined_secrets(args.gh, args.repo)
        runs = workflow_run_counts(args.gh, args.repo)
        if secrets is None:
            # NOT a skipped check: the secrets check now runs off the repo's declared contract
            # (DECLARED_SECRETS). The live read only ADDS names, so a refusal narrows the check
            # rather than disabling it (issue #278).
            print("[code-review] INFO: the live `gh secret list` read was unavailable (it needs a "
                  "token with admin on the repo); the secrets check ran against the repo's "
                  "declared contract instead, so it did not go unchecked.", file=sys.stderr)
        if runs is None:
            # This one DOES cost a check: `check_workflow_never_ran` cannot run without the
            # counts, so it is recorded as a coverage gap and the scan fails (issue #309).
            unchecked.append("dead-workflow (the workflow list / run counts could not be read)")
    items = findings(root, args.gh, args.repo, secrets, runs)

    if args.cmd == "scan":
        print(json.dumps(items, indent=2) if args.json else render(items))
    else:
        created = file_findings(args.gh, args.repo, items, args.cap, args.dry)
        print(f"[code-review] {len(created)} issue(s) {'would be ' if args.dry else ''}filed")

    if unchecked:
        # "Checked and clean" and "could not check" must never look alike: a stderr NOTE beside a
        # success is exactly how a reader takes `no findings` for a clean bill of health. So the
        # scan names the gap in its own output AND exits non-zero — a check that could not run is
        # never reported as a clean scan (issue #309). `--static-only` is exempt by DESIGN: it
        # does not ask for the API checks at all, which is a different thing from asking and
        # being refused.
        print(f"[code-review] UNCHECKED: {len(unchecked)} check(s) did NOT run this scan — "
              f"{'; '.join(unchecked)}. `no findings` above is NOT a clean bill of health for "
              f"them; fix the credential or run with --static-only to say so on purpose.",
              file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
