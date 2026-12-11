#!/usr/bin/env python3
"""The OpenSpec archive seam fills the TBD Purpose the CLI leaves behind.

Drives the REAL `scripts/openspec_purpose.py` against a planted archive dir and a
planted aggregated spec (no external system, no stand-in for the code under test)
and pins that the `openspec-archive` Makefile recipe calls it AFTER the CLI
archive (issue #1492). The placeholder grammar is pinned against the measured
placeholder the CLI actually writes on this tree, so the seam can never drift
into matching a shape the CLI never produces. Wired into `make test` (rule 6d).
"""

from __future__ import annotations

import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "openspec_purpose.py"
MAKEFILE = ROOT / "Makefile"

#: The placeholder measured on this tree (openspec/specs/agent-leg-skills/spec.md,
#: 2026-12-11) — the grammar the seam must match byte-for-byte. A retrofill of the
#: real specs never touches this constant, so the pin stays durable.
MEASURED_PLACEHOLDER = (
    "TBD - created by archiving change agent-leg-skills. Update Purpose after archive."
)

_PASS = 0
_FAIL = 0


def check(name: str, cond: bool, detail: str = "") -> None:
    global _PASS, _FAIL
    if cond:
        _PASS += 1
        print(f"  ok  {name}")
    else:
        _FAIL += 1
        print(f"  FAIL {name}" + (f"  [{detail}]" if detail else ""))


def _run(root: Path, name: str = "demo") -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SCRIPT), "--name", name, "--root", str(root)],
        capture_output=True,
        text=True,
    )


def _plant(root: Path, name: str = "demo", capability: str = "demo-cap",
           proposal: str | None = None, purpose_body: str | None = None) -> Path:
    """Plant an archived change dir, its proposal, and one aggregated spec."""
    archive = root / "openspec" / "changes" / "archive" / name
    archive.mkdir(parents=True, exist_ok=True)
    if proposal is not None:
        (archive / "proposal.md").write_text(proposal, encoding="utf-8")
    spec = root / "openspec" / "specs" / capability / "spec.md"
    spec.parent.mkdir(parents=True, exist_ok=True)
    if purpose_body is None:
        purpose_body = f"TBD - created by archiving change {name}. Update Purpose after archive."
    spec.write_text(
        f"# {capability} Specification\n\n## Purpose\n{purpose_body}\n\n## Requirements\n",
        encoding="utf-8",
    )
    return spec


PROPOSAL = (
    "# Proposal\n\nIssue: #1492\n\n"
    "## Why\nEvery archived capability spec keeps a TBD Purpose nothing fills.\n\n"
    "## What Changes\nDerive the Purpose from the proposal.\n"
)


def test_the_seam_derives_the_purpose_from_the_proposal_why() -> None:
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        spec = _plant(root, proposal=PROPOSAL)
        run = _run(root)
        check("seam exits 0 on a planted TBD archive", run.returncode == 0, run.stderr)
        text = spec.read_text(encoding="utf-8")
        check("the TBD line is replaced by the proposal's Why line",
              "Every archived capability spec keeps a TBD Purpose nothing fills." in text, text)
        check("the placeholder is gone", "TBD - created by archiving" not in text, text)
        check("the ## Purpose heading and Requirements stay",
              "## Purpose" in text and "## Requirements" in text, text)
        check("the derivation is announced", "demo-cap/spec.md" in run.stdout, run.stdout)


def test_falls_back_to_what_changes_when_why_is_empty() -> None:
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        proposal = "# Proposal\n\n## Why\n\n## What Changes\nDerived from the change list.\n"
        spec = _plant(root, proposal=proposal)
        run = _run(root)
        check("seam exits 0 with an empty Why", run.returncode == 0, run.stderr)
        check("the What Changes line is used",
              "Derived from the change list." in spec.read_text(encoding="utf-8"),
              spec.read_text(encoding="utf-8"))


def test_a_real_purpose_spec_is_left_byte_identical() -> None:
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        spec = _plant(root, proposal=PROPOSAL,
                      purpose_body="The capability owns leg preloading.")
        before = spec.read_bytes()
        run = _run(root)
        check("seam exits 0 on a spec with a real Purpose", run.returncode == 0, run.stderr)
        check("the spec is byte-identical (no-op)", spec.read_bytes() == before)
        check("the no-op is announced, never a vacuous fill",
              "OK" in run.stdout and "derived Purpose" not in run.stdout, run.stdout)


def test_a_missing_archive_dir_is_refused() -> None:
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        run = _run(root, name="absent")
        check("missing archive dir exits non-zero", run.returncode != 0, str(run.returncode))
        check("refusal names the missing change",
              "REFUSED" in run.stderr and "absent" in run.stderr, run.stderr)


def test_a_placeholder_without_a_usable_proposal_is_refused() -> None:
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        _plant(root, proposal=None)  # archive dir without proposal.md
        run = _run(root)
        check("unreadable proposal exits 2", run.returncode == 2, str(run.returncode))
        check("refusal names the proposal",
              "REFUSED" in run.stderr and "proposal.md" in run.stderr, run.stderr)


def test_the_derivation_is_single_line_and_markdown_free() -> None:
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        proposal = "# Proposal\n\n## Why\n- **Bold** lead with a `code` token.\nsecond line\n"
        spec = _plant(root, proposal=proposal)
        run = _run(root)
        check("seam exits 0", run.returncode == 0, run.stderr)
        body = spec.read_text(encoding="utf-8").split("## Purpose\n")[1].split("\n\n")[0]
        check("the derived Purpose is one line", "\n" not in body, repr(body))
        check("bold markers are stripped", "**" not in body, repr(body))
        check("backticked tokens survive as text", "`code`" in body, repr(body))


def test_the_placeholder_grammar_matches_the_measured_cli_output() -> None:
    """RED-first pin: the seam's grammar must equal the placeholder measured on this tree."""
    sys.path.insert(0, str(ROOT / "scripts"))
    import openspec_purpose  # noqa: E402
    check("placeholder_line reproduces the measured CLI placeholder byte-for-byte",
          openspec_purpose.placeholder_line("agent-leg-skills") == MEASURED_PLACEHOLDER,
          openspec_purpose.placeholder_line("agent-leg-skills"))


def test_the_archive_recipe_wires_the_purpose_seam() -> None:
    src = MAKEFILE.read_text(encoding="utf-8")
    lines = src.splitlines()
    start = next((i for i, line in enumerate(lines) if line.startswith("openspec-archive:")), None)
    check("openspec-archive recipe exists", start is not None)
    if start is None:
        return
    block: list[str] = []
    for line in lines[start + 1:]:
        if line and not line.startswith(("\t", " ")):
            break
        block.append(line)
    body = "\n".join(block)
    check("recipe invokes the purpose seam", "scripts/openspec_purpose.py" in body, body)
    check("CLI archive is called before the seam",
          "openspec archive $(NAME) -y" in body
          and body.index("openspec archive $(NAME) -y") < body.index("scripts/openspec_purpose.py"),
          body)


def main() -> int:
    test_the_seam_derives_the_purpose_from_the_proposal_why()
    test_falls_back_to_what_changes_when_why_is_empty()
    test_a_real_purpose_spec_is_left_byte_identical()
    test_a_missing_archive_dir_is_refused()
    test_a_placeholder_without_a_usable_proposal_is_refused()
    test_the_derivation_is_single_line_and_markdown_free()
    test_the_placeholder_grammar_matches_the_measured_cli_output()
    test_the_archive_recipe_wires_the_purpose_seam()
    print(f"PASSED {_PASS} | FAILED {_FAIL}")
    return 1 if _FAIL else 0


if __name__ == "__main__":
    raise SystemExit(main())
