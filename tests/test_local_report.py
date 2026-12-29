#!/usr/bin/env python3
"""Local runner report tests — issue #1962.

Real-script subprocess tests on fixture registries. Tests that would make a
network call (actually posting the comment to a live PR) are deliberately NOT
run here — the post path is exercised once by the final closing PR (#1963),
not by a test.
"""

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "local_run.py"


def _fixture(tmp_path, broken=False):
    name = "broken-stage" if broken else "ok-stage"
    stages = [
        {
            "name": "broken",
            "target": "some-nonexistent-target-%s" % name,
            "group": "read-only",
            "needs": [],
            "timeout_minutes": 1,
            "write_class": "read-only",
        },
        {
            "name": "dependent",
            "target": "some-nonexistent-target-%s" % name,
            "group": "read-only",
            "needs": ["broken"],
            "timeout_minutes": 1,
            "write_class": "read-only",
        },
    ]
    reg = tmp_path / "fixture.json"
    reg.write_text(json.dumps({"version": 1, "default_timeout_minutes": 60, "stages": stages}))
    return reg


def _run(args):
    return subprocess.run(
        [sys.executable, str(SCRIPT)] + args,
        cwd=str(ROOT), capture_output=True, text=True, timeout=120,
    )


def test_dry_run_writes_a_report_file():
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        out = Path(d) / "report.md"
        proc = _run(["--dry-run", "--output", str(out)])
        assert proc.returncode == 0, proc.stderr
        assert out.exists()
        text = out.read_text()
        assert "DRY" in text and "PLANNED" in text
        assert "no stage was executed" in text.lower() or "no stage is executed" in text.lower()
        assert "image-cache" in text and "validate" in text


def test_pr_with_dry_run_is_refused():
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        proc = _run(["--dry-run", "--output", str(Path(d) / "r.md"), "--pr", "1"])
        assert proc.returncode == 2
        assert "dry-run" in proc.stderr


def test_fixture_run_writes_a_report_and_returns_1():
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        fixture = _fixture(Path(d), broken=True)
        out = Path(d) / "report.md"
        proc = _run(["--registry", str(fixture), "--output", str(out)])
        assert proc.returncode == 1
        text = out.read_text()
        assert "FAIL" in text
        assert "broken" in text and "dependent" in text
        assert "SKIP" in text


def test_report_file_default_name_is_local_report_md():
    src = SCRIPT.read_text()
    assert 'default="local-report.md"' in src


def test_pr_path_exists_and_is_behind_the_flag():
    src = SCRIPT.read_text()
    assert "gh" in src and "pr comment" in src
    assert "--pr" in src


def test_report_file_is_gitignored():
    text = (ROOT / ".gitignore").read_text()
    assert "local-report.md" in text


def test_report_carries_the_pure_log():
    # The report must carry the stage's full run output as a pure log — the
    # details, not just rc/duration — so another agent can work on the result.
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        fixture = _fixture(Path(d), broken=True)
        out = Path(d) / "report.md"
        proc = _run(["--registry", str(fixture), "--output", str(out)])
        text = out.read_text()
        assert "## Stage output (pure log)" in text
        # the fixture's captured make error must appear verbatim in the log block
        assert "make" in text and "No rule to make target" in text
        assert "```log" in text


def main():
    tests = [
        test_dry_run_writes_a_report_file,
        test_pr_with_dry_run_is_refused,
        test_fixture_run_writes_a_report_and_returns_1,
        test_report_file_default_name_is_local_report_md,
        test_pr_path_exists_and_is_behind_the_flag,
        test_report_file_is_gitignored,
        test_report_carries_the_pure_log,
    ]
    failed = 0
    for fn in tests:
        name = fn.__name__
        try:
            fn()
            print(f"  PASS {name}")
        except Exception as exc:
            failed += 1
            print(f"  FAIL {name}: {exc}")
    print(f"{len(tests) - failed}/{len(tests)} passed, {failed} failed")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
