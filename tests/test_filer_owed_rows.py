#!/usr/bin/env python3
"""Filers stamp the owed-row marker at FILING time (issue #765).

`scripts/bot_markers.py` renders/parses the owed-row marker and
`scripts/owed_rows_check.py` reads the ledger, but until #765 the marker was
written only when findings.md carried an explicit `- **Owed-row:**` field — so
23 open issues named their owed AGENTS.md row only in prose and the ledger
answered `NO MARKER`. These tests drive the REAL filers:

  * `scripts/owed_row_derive.py` derives a declaration ONLY from what the text
    states — a section that exists as an AGENTS.md heading AND a guard-row
    identifier the text names; anything else derives nothing;
  * `scripts/file_findings.py` stamps the derived marker on the issue it files
    (gh stubbed on PATH, the real product runs);
  * `scripts/data_gap_analysis.py` stamps it on the gap issue it composes;
  * a filed, derived marker is then read end-to-end by the REAL
    `scripts/owed_rows_check.py` against the REAL AGENTS.md: it parses and the
    row reports OUTSTANDING with problems=0 — never malformed, never a phantom
    section.

Wired into `make test` (rule 6d).
"""
from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from rulebook_retirement import fixture_agents
from wiring import wired  # noqa: E402  (issues #176/#192)

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import bot_markers  # noqa: E402  (the ONE marker definition — imported, not restated)

FF_SCRIPT = ROOT / "scripts" / "file_findings.py"
LEDGER_SCRIPT = ROOT / "scripts" / "owed_rows_check.py"
REPO = "andyholst/trending-local-llms"

_AGENTS_FIXTURE = """# Fixture rulebook

## 2. Hard rules

## 6b. The pipelines

## 8. Regression guards
| tests/test_refresh_base.py | the refresh base assertion; make owed-rows-check |

## 9. Style
"""

_FF_GH_STUB = '''#!/usr/bin/env python3
import json
import os
import sys

args = sys.argv[1:]
with open(os.environ["FAKE_GH_LOG"], "a", encoding="utf-8") as fh:
    fh.write(" ".join(args) + "\\n")


def read(path, default):
    return open(path, encoding="utf-8").read() if os.path.exists(path) else default


if args[:2] == ["issue", "list"]:
    sys.stdout.write(read(os.environ["FAKE_GH_VISIBLE"], "[]"))
elif args[:2] == ["issue", "create"]:
    body = sys.stdin.read()
    with open(os.environ["FAKE_GH_BODY"], "w", encoding="utf-8") as fh:
        fh.write(body)
    items = json.loads(read(os.environ["FAKE_GH_VISIBLE"], "[]") or "[]")
    items.append({"number": 999, "url": "https://github.com/o/r/issues/999", "body": body})
    with open(os.environ["FAKE_GH_VISIBLE"], "w", encoding="utf-8") as fh:
        json.dump(items, fh)
    sys.stdout.write("https://github.com/o/r/issues/999\\n")
elif args[:2] == ["label", "list"]:
    sys.stdout.write(read(os.environ["FAKE_GH_LABELS"], ""))
elif args[:2] == ["issue", "view"]:
    sys.stdout.write("{\\"labels\\": [{\\"name\\": \\"tech-debt\\"}]}")
'''


def _load(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _stub_ff_env(tmp_path: Path) -> tuple[dict, Path, Path]:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    gh = bin_dir / "gh"
    gh.write_text(_FF_GH_STUB, encoding="utf-8")
    gh.chmod(0o755)
    log = tmp_path / "gh.log"
    log.write_text("", encoding="utf-8")
    body = tmp_path / "body.md"
    env = dict(os.environ,
               PATH=f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
               FAKE_GH_LOG=str(log), FAKE_GH_BODY=str(body),
               FAKE_GH_LABELS=str(tmp_path / "labels"),
               FAKE_GH_VISIBLE=str(tmp_path / "visible"))
    (tmp_path / "labels").write_text("", encoding="utf-8")
    (tmp_path / "visible").write_text("[]", encoding="utf-8")
    agents = tmp_path / "AGENTS.md"
    agents.write_text(_AGENTS_FIXTURE, encoding="utf-8")
    env["TLL_AGENTS_FILE"] = str(agents)
    return env, log, body


def _finding(done_when: str) -> str:
    return (
        "# Findings\n\n"
        "## Derivation probe finding\n\n"
        "- **Signature:** derivation-probe\n"
        "- **Evidence:** scripts/owed_row_derive.py derives nothing today\n"
        "- **Why:** filed issues answer NO MARKER in the owed-row ledger\n"
        f"- **Done when:** {done_when}\n"
    )


def test_the_derivation_states_only_what_the_text_names():
    d = _load("owed_row_derive")

    # A Done-when that names a real section AND an identifier -> one declaration
    rows = d.derive_rows(
        "add the AGENTS.md §8 guard row for tests/test_derived_probe.py",
        _AGENTS_FIXTURE)
    assert rows == [{"section": "8", "needle": "tests/test_derived_probe.py",
                     "derived": True}], rows

    # `rule <id>` cross-references count when the id IS a heading
    rows = d.derive_rows("document it in the rulebook (rule 6b) beside make owed-rows-check",
                         _AGENTS_FIXTURE)
    assert rows == [{"section": "6b", "needle": "owed-rows-check", "derived": True}], rows

    # No section stated -> nothing derived (no marker invented)
    assert d.derive_rows("land the fix in scripts/anything.py", _AGENTS_FIXTURE) == []

    # A section that does NOT exist as a heading -> nothing derived: a filer may
    # never stamp a marker the ledger would refuse as NO SUCH SECTION (exit 2).
    assert d.derive_rows("add the §99z guard row for make derived-probe",
                         _AGENTS_FIXTURE) == []

    # A section stated but no guard-row identifier named -> nothing derived.
    assert d.derive_rows("add the AGENTS.md §8 guard row (needle left unspoken)",
                         _AGENTS_FIXTURE) == []


def test_a_derived_needle_already_in_the_section_is_refused():
    """Issue #1367: a DERIVED needle the declared section ALREADY carries is a false green.

    Measured on #1357: `derive_rows` picked `tests/test_watch_monitor.py` out of the Done-when,
    that module was already named in §8, and `make owed-rows-check` answered
    `LANDED AGENTS.md:2439` while the `run_prs` map the Done-when required was nowhere in the
    rulebook. The derivation now REFUSES such a needle, so an EXTENSION row must be stated
    explicitly with the new symbol (the `- **Owed-row:**` field), never invented here.
    """
    d = _load("owed_row_derive")
    sentence = ("extend the AGENTS.md §8 row for tests/test_watch_monitor.py "
                "to name run_prs")

    # The measured shape: §8 already names the module, the new symbol is nowhere.
    stale = _AGENTS_FIXTURE.replace(
        "| tests/test_refresh_base.py | the refresh base assertion; make owed-rows-check |",
        "| tests/test_watch_monitor.py | the watch-monitor protocol |",
    )
    assert "tests/test_watch_monitor.py" in stale
    assert d.derive_rows(sentence, stale) == []

    # The REAL rulebook answers the same for #1357's own shape (module in §8, `run_prs` nowhere).
    real = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
    assert d.derive_rows(sentence, real) == []

    # Not vacuous: the SAME sentence against a section that does NOT already name the module
    # still derives, so the refusal is about the already-present needle and nothing else.
    assert d.derive_rows(sentence, _AGENTS_FIXTURE) == [
        {"section": "8", "needle": "tests/test_watch_monitor.py", "derived": True}]


def test_file_findings_stamps_a_derived_row_on_the_filed_issue():
    """A finding with NO explicit Owed-row field but a Done-when that names the
    owed row files an issue carrying the registered marker (gh stubbed; the real
    script runs against the real AGENTS.md, where §8 exists)."""
    text = _finding("add the AGENTS.md §8 guard row for tests/test_foo_derive.py")
    with tempfile.TemporaryDirectory() as td:
        tdp = Path(td)
        path = tdp / "findings.md"
        path.write_text(text, encoding="utf-8")
        env, log, body = _stub_ff_env(tdp)
        proc = subprocess.run([sys.executable, str(FF_SCRIPT), "--file", "--path", str(path)],
                              cwd=ROOT, capture_output=True, text=True, env=env)
        filed = body.read_text(encoding="utf-8") if body.exists() else ""
        calls = log.read_text(encoding="utf-8") if log.exists() else ""
    assert proc.returncode == 0 and calls.count("issue create") == 1, proc.stdout + proc.stderr
    assert "<!-- owed-row: section=8 needle=tests/test_foo_derive.py -->" in filed, filed[:800]
    parsed = bot_markers.parse_owed_rows(filed)
    assert parsed["rows"] == [{"section": "8", "needle": "tests/test_foo_derive.py"}] \
        and not parsed["malformed"], parsed
    # The explicit-field path is unchanged: no second marker appears.
    assert filed.count("owed-row:") == 1, filed[:800]


def test_file_findings_stamps_nothing_when_the_done_when_names_nothing():
    text = _finding("merge the fix and keep the suite green")
    with tempfile.TemporaryDirectory() as td:
        tdp = Path(td)
        path = tdp / "findings.md"
        path.write_text(text, encoding="utf-8")
        env, log, body = _stub_ff_env(tdp)
        proc = subprocess.run([sys.executable, str(FF_SCRIPT), "--file", "--path", str(path)],
                              cwd=ROOT, capture_output=True, text=True, env=env)
        filed = body.read_text(encoding="utf-8") if body.exists() else ""
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "owed-row:" not in filed, filed[:800]


def test_an_explicit_owed_row_section_that_is_not_a_heading_is_refused():
    """Issue #1642: an EXPLICIT `- **Owed-row:**` field bypassed the heading filter.

    `derive_rows` drops ids that are not AGENTS.md headings, but that guard runs for DERIVED
    rows only — a hand-written field went straight through `parse_owed_rows` (grammar) and onto
    the filed issue. Measured on #1581 (`section=6r`, a numbered RULE inside §2): the ledger
    answered `NO SUCH SECTION` and `make owed-rows-check` exited 2 repo-wide. The filer now
    refuses such a field BEFORE any `gh issue create`.
    """
    def _run(text: str):
        with tempfile.TemporaryDirectory() as td:
            tdp = Path(td)
            path = tdp / "findings.md"
            path.write_text(text, encoding="utf-8")
            env, log, body = _stub_ff_env(tdp)
            proc = subprocess.run([sys.executable, str(FF_SCRIPT), "--file", "--path", str(path)],
                                  cwd=ROOT, capture_output=True, text=True, env=env)
            calls = log.read_text(encoding="utf-8") if log.exists() else ""
            filed = body.read_text(encoding="utf-8") if body.exists() else ""
        return proc, calls, filed

    def _finding_with_row(section: str, needle: str) -> str:
        return (
            "# Findings\n\n"
            "## Explicit section probe\n\n"
            "- **Signature:** explicit-section-probe\n"
            "- **Evidence:** scripts/file_findings.py checked only the marker grammar\n"
            "- **Why:** the ledger answers NO SUCH SECTION and exits 2\n"
            "- **Done when:** the filer refuses the field and files nothing\n"
            f"- **Owed-row:** {bot_markers.owed_row_marker(section, needle)}\n"
        )

    # The measured shape: `6r` is a rule number, not a `## <id>.` heading.
    proc, calls, filed = _run(_finding_with_row("6r", "make pipeline-failure-issue"))
    out = proc.stdout + proc.stderr
    assert proc.returncode != 0, out
    assert "NOT an AGENTS.md" in out and "6r" in out, out
    assert "issue create" not in calls, calls
    assert filed == "", filed[:400]

    # Not vacuous: the SAME field naming a REAL heading still files exactly one issue.
    proc2, calls2, filed2 = _run(_finding_with_row("8", "tests/test_explicit_section_probe.py"))
    assert proc2.returncode == 0 and calls2.count("issue create") == 1, proc2.stdout + proc2.stderr
    assert "<!-- owed-row: section=8 needle=tests/test_explicit_section_probe.py -->" in filed2, \
        filed2[:800]


def test_the_data_gap_filer_stamps_its_own_body():
    """`issue_body()` derives from the body it composes: a contract-gap sentence
    naming a real section and a make target lands a parseable marker, and an
    ordinary body lands none. Issue #1367: a target the section ALREADY names is
    refused, so an EXTENSION sentence must name the new symbol."""
    g = _load("data_gap_analysis")
    report = {
        "as_of": "2026-11-14T00:00:00Z",
        "baseline_as_of": "2026-11-13T00:00:00Z",
        "models": 1,
        "dimensions": {"context_tokens": {"label": "context_tokens", "why": "probe"}},
        "missing": {"context_tokens": ["model-a"]},
        "unstructured": {"context_tokens": []},
        "not_captured": {"context_tokens": ["model-a"]},
        "captured_prose": {"context_tokens": []},
        "not_applicable": {"context_tokens": []},
        "untraceable": {"context_tokens": []},
        "maintenance": {"stale": {}, "thin_measurements": {}, "estimated": {},
                        "empty_raw_legs": [], "starved_legs": []},
        "findings": [],
        "informational": [],
        "contract_gaps": {
            "model": "the contract prunes context_tokens; the fix owes the "
                     "AGENTS.md §8 guard row beside make owed-rows-check-probe-1367",
        },
        "signature": ["probe-sig"],
    }
    with fixture_agents(_AGENTS_FIXTURE):
        body, _title = g.issue_body(report, None)
    parsed = bot_markers.parse_owed_rows(body)
    assert parsed["rows"] == [{"section": "8", "needle": "owed-rows-check-probe-1367"}], parsed
    assert not parsed["malformed"], parsed
    assert "## Owed rulebook rows" in body, body[:600]

    # Issue #1367: the SAME sentence naming a target §8 ALREADY carries lands NOTHING — the
    # derivation cannot prove the row was extended, which is the #1357 false-`LANDED` shape.
    stale = dict(report, contract_gaps={
        "model": "the contract prunes context_tokens; the fix owes the "
                 "AGENTS.md §8 guard row beside make owed-rows-check"})
    with fixture_agents(_AGENTS_FIXTURE):
        body3, _ = g.issue_body(stale, None)
    assert "owed-row:" not in body3, body3[:600]

    plain = dict(report, contract_gaps={})
    body2, _ = g.issue_body(plain, None)
    assert "owed-row:" not in body2, body2[:600]


def test_a_filed_derived_marker_reads_in_the_ledger():
    """End-to-end (rule 6m): the marker a filer stamps is read by the ledger
    against a fixture AGENTS.md — it parses, the row reports OUTSTANDING (the
    needle is not in §8 yet), and the run reports no problems."""
    marker = bot_markers.owed_row_marker("8", "tests/test_foo_derive.py")
    fixtures = {
        "issues": [{"number": 765, "title": "owed-row markers are never stamped at creation",
                    "labels": [{"name": "tech-debt"}],
                    "createdAt": "2026-11-13T00:00:00Z"}],
        "issue:765": {"number": 765,
                      "body": "## Finding\n\nThe filers stamp at filing.\n\n" + marker},
        "comments:765": [],
    }
    with tempfile.TemporaryDirectory() as td:
        tdp = Path(td)
        fixture_file = tdp / "fixtures.json"
        fixture_file.write_text(json.dumps(fixtures), encoding="utf-8")
        bin_dir = tdp / "bin"
        bin_dir.mkdir()
        stub = bin_dir / "gh"
        stub.write_text(
            "#!/usr/bin/env python3\n"
            "import json, os, sys\n"
            "fx = json.load(open(os.environ['OWED_ROWS_FIXTURES']))\n"
            "args = sys.argv[1:]\n"
            "if args[:2] == ['issue', 'list']:\n"
            "    print(json.dumps(fx['issues']))\n"
            "elif args[:1] == ['api']:\n"
            "    path = args[1]\n"
            "    num = path.split('/issues/')[1].split('/')[0]\n"
            "    key = 'comments' if path.endswith('/comments') else 'issue'\n"
            "    value = fx[f'{key}:{num}']\n"
            "    if key == 'comments':\n"
            "        for c in value:\n"
            "            print(json.dumps(c))\n"
            "    else:\n"
            "        print(json.dumps(value))\n"
            "else:\n"
            "    sys.exit(2)\n",
            encoding="utf-8")
        stub.chmod(0o755)
        env = dict(os.environ, PATH=f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
                   OWED_ROWS_FIXTURES=str(fixture_file))
        agents_path = tdp / "AGENTS.md"
        agents_path.write_text(_AGENTS_FIXTURE, encoding="utf-8")
        proc = subprocess.run(
            [sys.executable, str(LEDGER_SCRIPT), "--repo", REPO,
             "--agents-file", str(agents_path)],
            capture_output=True, text=True, env=env, cwd=tdp)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "section=8 needle='tests/test_foo_derive.py' OUTSTANDING" in proc.stdout, proc.stdout
    assert "problems=0" in proc.stdout, proc.stdout


def test_wired_into_make_test():
    assert wired(__file__), "runner/Makefile wiring"


def main() -> int:
    tests = [
        test_the_derivation_states_only_what_the_text_names,
        test_a_derived_needle_already_in_the_section_is_refused,
        test_file_findings_stamps_a_derived_row_on_the_filed_issue,
        test_file_findings_stamps_nothing_when_the_done_when_names_nothing,
        test_an_explicit_owed_row_section_that_is_not_a_heading_is_refused,
        test_the_data_gap_filer_stamps_its_own_body,
        test_a_filed_derived_marker_reads_in_the_ledger,
        test_wired_into_make_test,
    ]
    failed = 0
    for t in tests:
        try:
            t()
            print(f"PASS {t.__name__}")
        except AssertionError as exc:
            failed += 1
            print(f"FAIL {t.__name__}: {exc}")
    print(f"\nPASSED {len(tests) - failed} | FAILED {failed}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
