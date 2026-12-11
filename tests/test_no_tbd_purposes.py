#!/usr/bin/env python3
"""No aggregated OpenSpec spec keeps a TBD Purpose (issue #1929).

The retrofill (this change) derived a real one-line Purpose for every aggregated
`openspec/specs/<capability>/spec.md` from its archived proposal, so the readable
capability set no longer carries the CLI's `TBD - created by archiving change
<name>. Update Purpose after archive.` placeholder. This module locks that state:
it scans the REAL specs directory and refuses ANY remaining placeholder, and it
proves the scan is non-vacuous by flagging a planted placeholder and by flagging
the measured defect shape. The placeholder grammar is pinned against the measured
CLI output (the same constant `tests/test_openspec_purpose.py` pins), so the
scanner can never silently stop matching the shape it exists to refuse. Wired
into `make test` (rule 6d).
"""

from __future__ import annotations

import re
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

#: The placeholder measured on this tree before the retrofill (issue #1929).
MEASURED_PLACEHOLDER = (
    "TBD - created by archiving change agent-leg-skills. Update Purpose after archive."
)

#: Independent grammar for the placeholder line; pinned by a round-trip check below.
RE_PLACEHOLDER = re.compile(
    r"TBD - created by archiving change (.+)\. Update Purpose after archive\."
)

#: The aggregated spec's Purpose region: the text between the `## Purpose` header and
#: the next section header (or end of file). The scanner checks THIS region only — a
#: spec whose requirement prose merely QUOTES the placeholder (the #1492/#1929 meta
#: deltas describe the seam they fill) is not a TBD Purpose and must not be flagged.
PURPOSE_REGION = re.compile(r"^## Purpose[ \t]*\n(.*?)(?=^##[ \t]|\Z)", re.DOTALL | re.MULTILINE)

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


def scan(root: Path) -> list[tuple[str, str]]:
    """Every aggregated spec whose PURPOSE is still the CLI's TBD placeholder.

    Only the `## Purpose` region is inspected, so a spec that merely quotes the
    placeholder in its requirement prose (a meta delta describing the seam) is not
    a false positive; a spec with no Purpose region falls back to the whole file.
    """
    problems: list[tuple[str, str]] = []
    for spec in sorted((root / "openspec" / "specs").glob("*/spec.md")):
        text = spec.read_text(encoding="utf-8")
        region = PURPOSE_REGION.search(text)
        m = RE_PLACEHOLDER.search(region.group(1) if region else text)
        if m:
            problems.append((str(spec.relative_to(root)), m.group(1)))
    return problems


def test_the_scan_is_green_on_the_retrofilled_tree() -> None:
    problems = scan(ROOT)
    check("no aggregated spec keeps a TBD Purpose on this tree", not problems,
          "; ".join(f"{p}<-{n}" for p, n in problems[:5]))


def test_the_scan_flags_a_planted_placeholder() -> None:
    """RED-first: the scanner refuses the defect shape, proving it is not vacuous."""
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        spec = root / "openspec" / "specs" / "demo-cap" / "spec.md"
        spec.parent.mkdir(parents=True)
        spec.write_text(
            "# demo-cap Specification\n\n## Purpose\n" + MEASURED_PLACEHOLDER + "\n\n## Requirements\n",
            encoding="utf-8",
        )
        problems = scan(root)
        check("a planted TBD placeholder is flagged", len(problems) == 1, str(problems))
        check("the flagged change name is extracted",
              bool(problems) and problems[0][1] == "agent-leg-skills",
              str(problems))


def test_the_scan_counts_every_planted_placeholder() -> None:
    """Non-vacuity: N planted specs yield N problems, so the scan reads the directory."""
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        for cap in ("cap-a", "cap-b", "cap-c"):
            spec = root / "openspec" / "specs" / cap / "spec.md"
            spec.parent.mkdir(parents=True)
            spec.write_text(
                f"# {cap} Specification\n\n## Purpose\n" + MEASURED_PLACEHOLDER + "\n\n## Requirements\n",
                encoding="utf-8",
            )
        check("three planted placeholders yield three problems", len(scan(root)) == 3,
              str(scan(root)))


def test_the_placeholder_grammar_round_trips() -> None:
    """The independent regex must recover the change name from the measured placeholder."""
    m = RE_PLACEHOLDER.search(MEASURED_PLACEHOLDER)
    check("the grammar matches the measured placeholder", m is not None)
    check("the grammar extracts the change name", m is not None and m.group(1) == "agent-leg-skills",
          m.group(1) if m else "no match")


def test_a_quoted_placeholder_in_requirements_is_not_flagged() -> None:
    """The refinement (issue #1933): a spec whose requirement prose merely QUOTES the
    placeholder (the #1492/#1929 meta deltas) has a real Purpose and is NOT a defect."""
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        spec = root / "openspec" / "specs" / "demo-cap" / "spec.md"
        spec.parent.mkdir(parents=True)
        spec.write_text(
            "# demo-cap Specification\n\n## Purpose\nA real derived purpose.\n\n## Requirements\n\n"
            "The seam replaces the `TBD - created by archiving change <name>. "
            "Update Purpose after archive.` line.\n",
            encoding="utf-8",
        )
        check("a quoted placeholder in the requirements is not a false positive",
              scan(root) == [], str(scan(root)))


def main() -> int:
    test_the_scan_is_green_on_the_retrofilled_tree()
    test_the_scan_flags_a_planted_placeholder()
    test_the_scan_counts_every_planted_placeholder()
    test_the_placeholder_grammar_round_trips()
    test_a_quoted_placeholder_in_requirements_is_not_flagged()
    print(f"PASSED {_PASS} | FAILED {_FAIL}")
    return 1 if _FAIL else 0


if __name__ == "__main__":
    raise SystemExit(main())
