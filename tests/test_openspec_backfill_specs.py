#!/usr/bin/env python3
"""The capability-spec retrofill + the ONE aggregation (issue #1933).

The 327 historical capability specs that sat only in `archive/` are retrofilled into
the readable `openspec/specs/` set, and the aggregation is factored into ONE helper
(`scripts/openspec_aggregate_specs.py`) used by BOTH archive paths — `openspec-record-pr`
(#1928) and the `openspec-archive` CLI recipe. This module locks the invariant: NO
archived change leaves a capability spec missing, aggregation is additive (rule 3b),
and the CLI recipe wires the helper. RED-first: on the pre-retrofill tree 327
capabilities were missing; after, zero. Wired into `make test` (rule 6d).
"""

from __future__ import annotations

import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import openspec_aggregate_specs as agg  # noqa: E402  (the REAL helper — rule 6m)
import openspec_record_pr as op  # noqa: E402

_PASS = 0
_FAIL = 0

_PROPOSAL = """# demo-change

## Why

The demo capability must reach the readable spec set so a reader can see what it owns.

## What Changes

- Add the demo capability.
"""

_DELTA = """## ADDED Requirements

### Requirement: The demo capability is readable

The demo capability SHALL appear in `openspec/specs/` with a real Purpose.
"""


def check(name: str, cond: bool, detail: str = "") -> None:
    global _PASS, _FAIL
    if cond:
        _PASS += 1
        print(f"  ok  {name}")
    else:
        _FAIL += 1
        print(f"  FAIL {name}" + (f"  [{detail}]" if detail else ""))


def _missing_capabilities(root: Path) -> int:
    """Count archived-change capability specs that are MISSING from openspec/specs/."""
    specs = {p.name for p in (root / "openspec" / "specs").iterdir() if p.is_dir()}
    arch = root / "openspec" / "changes" / "archive"
    missing = 0
    for d in sorted(arch.iterdir()):
        if not d.is_dir():
            continue
        spec_root = d / "specs"
        if not spec_root.is_dir():
            continue
        for capdir in spec_root.iterdir():
            if capdir.is_dir() and capdir.name not in specs:
                missing += 1
    return missing


def test_aggregate_change_creates_a_missing_spec() -> None:
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        ch = root / "openspec" / "changes" / "demo-change"
        ch.mkdir(parents=True)
        (ch / "proposal.md").write_text(_PROPOSAL, encoding="utf-8")
        sp = ch / "specs" / "demo-cap" / "spec.md"
        sp.parent.mkdir(parents=True)
        sp.write_text(_DELTA, encoding="utf-8")
        created = agg.aggregate_change(root, ch, ch / "proposal.md")
        dest = root / "openspec" / "specs" / "demo-cap" / "spec.md"
        check("aggregate_change creates a missing capability spec", created == ["demo-cap"] and dest.is_file())
        if dest.is_file():
            text = dest.read_text(encoding="utf-8")
            check("the created spec has a real Purpose, not the placeholder",
                  "## Purpose" in text and "TBD - created by archiving change" not in text)
            check("the created spec carries the requirements", "## Requirements" in text)


def test_aggregate_change_skips_an_existing_spec() -> None:
    existing = "# demo-cap Specification\n\n## Purpose\nAn existing purpose.\n"
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        ch = root / "openspec" / "changes" / "demo-change"
        ch.mkdir(parents=True)
        (ch / "proposal.md").write_text(_PROPOSAL, encoding="utf-8")
        sp = ch / "specs" / "demo-cap" / "spec.md"
        sp.parent.mkdir(parents=True)
        sp.write_text(_DELTA, encoding="utf-8")
        dest = root / "openspec" / "specs" / "demo-cap" / "spec.md"
        dest.parent.mkdir(parents=True)
        dest.write_text(existing, encoding="utf-8")
        created = agg.aggregate_change(root, ch, ch / "proposal.md")
        check("an existing capability spec is never rewritten (additive, rule 3b)",
              created == [] and dest.read_text(encoding="utf-8") == existing)


def test_the_real_tree_has_no_missing_archived_capability() -> None:
    missing = _missing_capabilities(ROOT)
    check("no archived change leaves a capability spec missing (the retrofill invariant)",
          missing == 0, f"still_missing={missing}")


def test_the_open_spec_archive_recipe_wires_the_helper() -> None:
    makefile = (ROOT / "Makefile").read_text(encoding="utf-8")
    check("the openspec-archive recipe runs openspec_aggregate_specs.py",
          "scripts/openspec_aggregate_specs.py" in makefile)


def test_record_pr_delegates_to_the_shared_helper() -> None:
    check("openspec_record_pr imports the ONE aggregation helper (rule 6d)",
          hasattr(op, "openspec_aggregate_specs"))


def test_the_cli_runs_on_a_real_archived_change() -> None:
    arch = ROOT / "openspec" / "changes" / "archive"
    names = sorted(d.name for d in arch.iterdir() if d.is_dir())
    if not names:
        check("the CLI resolves an archived change", False, "no archived changes")
        return
    try:
        created = agg.aggregate_archived(ROOT, names[0])
        check("aggregate_archived resolves and runs on a real archived change (idempotent)",
              isinstance(created, list))
    except Exception as exc:  # noqa: BLE001
        check("aggregate_archived resolves and runs on a real archived change", False, str(exc))


def main() -> int:
    test_aggregate_change_creates_a_missing_spec()
    test_aggregate_change_skips_an_existing_spec()
    test_the_real_tree_has_no_missing_archived_capability()
    test_the_open_spec_archive_recipe_wires_the_helper()
    test_record_pr_delegates_to_the_shared_helper()
    test_the_cli_runs_on_a_real_archived_change()
    print(f"PASSED {_PASS} | FAILED {_FAIL}")
    return 1 if _FAIL else 0


if __name__ == "__main__":
    raise SystemExit(main())
