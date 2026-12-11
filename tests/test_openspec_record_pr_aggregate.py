#!/usr/bin/env python3
"""The record-pr archive path aggregates capability specs (issue #1928).

`scripts/openspec_record_pr.py` records the completing PR and archives a change,
but before this change it never copied the change's `specs/<capability>/spec.md`
into the readable `openspec/specs/` set — so a bot-implemented change's capability
sat only in `archive/` and the rulebook's capability descriptions silently diverged
from the changes that produced them (measured: 327 capabilities missing tree-wide).
This module drives the REAL `record()` against a scratch root and locks the
aggregation half: a MISSING capability spec is created additively with a real
derived Purpose, an EXISTING one is never touched, and the delta's requirements
land under `## Requirements`. RED-first: the aggregation is the behaviour this
change adds (the old path created nothing). Wired into `make test` (rule 6d).
"""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import openspec_record_pr as op  # noqa: E402  (the REAL seam under test — rule 6m)

_PASS = 0
_FAIL = 0

_PROPOSAL = """# demo-change

## Why

The demo capability must reach the readable spec set so a reader can see what it owns.

## What Changes

- Add the demo capability.

Issue: #4242
"""

_DELTA = """## ADDED Requirements

### Requirement: The demo capability is readable

The demo capability SHALL appear in `openspec/specs/` with a real Purpose.

#### Scenario: the capability is aggregated

- **Given** an archived change whose capability spec is missing
- **When** the record-pr path archives it
- **Then** the capability spec exists in `openspec/specs/`
- **Test:** tests/test_openspec_record_pr_aggregate.py::test_record_creates_a_missing_capability_spec
"""


def check(name: str, cond: bool, detail: str = "") -> None:
    global _PASS, _FAIL
    if cond:
        _PASS += 1
        print(f"  ok  {name}")
    else:
        _FAIL += 1
        print(f"  FAIL {name}" + (f"  [{detail}]" if detail else ""))


def _plant(root: Path, cap: str = "demo-cap", existing: str | None = None) -> None:
    change = root / "openspec" / "changes" / "demo-change"
    change.mkdir(parents=True)
    (change / "proposal.md").write_text(_PROPOSAL, encoding="utf-8")
    spec = change / "specs" / cap / "spec.md"
    spec.parent.mkdir(parents=True)
    spec.write_text(_DELTA, encoding="utf-8")
    if existing is not None:
        dest = root / "openspec" / "specs" / cap / "spec.md"
        dest.parent.mkdir(parents=True)
        dest.write_text(existing, encoding="utf-8")


def test_record_creates_a_missing_capability_spec() -> None:
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        _plant(root)
        op.record(4242, 99, root)
        dest = root / "openspec" / "specs" / "demo-cap" / "spec.md"
        check("a missing capability spec is created by the archive path", dest.is_file())
        if dest.is_file():
            text = dest.read_text(encoding="utf-8")
            check("the created spec names its capability", text.startswith("# demo-cap Specification"))
            check("the created spec carries a Purpose section", "## Purpose" in text)
            check("the created spec carries the requirements", "## Requirements" in text)
            check("the delta's requirement survived aggregation",
                  "### Requirement: The demo capability is readable" in text)
            check("the delta header was stripped", "## ADDED Requirements" not in text)


def test_the_aggregated_purpose_is_real_not_a_placeholder() -> None:
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        _plant(root)
        op.record(4242, 99, root)
        dest = root / "openspec" / "specs" / "demo-cap" / "spec.md"
        purpose_ok = dest.is_file() and "TBD - created by archiving change" not in dest.read_text(encoding="utf-8")
        check("the aggregated Purpose is a real derived line, not the TBD placeholder", purpose_ok)


def test_an_existing_capability_spec_is_never_touched() -> None:
    existing = "# demo-cap Specification\n\n## Purpose\nAn existing purpose.\n\n## Requirements\n"
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        _plant(root, existing=existing)
        op.record(4242, 99, root)
        dest = root / "openspec" / "specs" / "demo-cap" / "spec.md"
        check("an existing capability spec is left byte-identical (additive, rule 3b)",
              dest.is_file() and dest.read_text(encoding="utf-8") == existing)


def test_the_change_is_still_archived() -> None:
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        _plant(root)
        op.record(4242, 99, root)
        archived = (root / "openspec" / "changes" / "archive" / "demo-change").is_dir()
        active = (root / "openspec" / "changes" / "demo-change").is_dir()
        check("the change moved to archive/ (the recording still happens)", archived and not active)


def main() -> int:
    test_record_creates_a_missing_capability_spec()
    test_the_aggregated_purpose_is_real_not_a_placeholder()
    test_an_existing_capability_spec_is_never_touched()
    test_the_change_is_still_archived()
    print(f"PASSED {_PASS} | FAILED {_FAIL}")
    return 1 if _FAIL else 0


if __name__ == "__main__":
    raise SystemExit(main())
