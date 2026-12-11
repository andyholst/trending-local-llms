#!/usr/bin/env python3
"""The ONE capability-spec aggregation (issues #1928 and #1933 — rule 6d).

Both archive paths must reach the readable `openspec/specs/` set:
- `openspec-record-pr` (the bot's archive path, issue #1928) — delegates here.
- `openspec-archive` (the CLI archive recipe, issue #1933) — runs `--name` here.

Aggregation is ADDITIVE (rule 3b): only a MISSING capability spec is created,
never an existing one; each created spec carries a real derived Purpose (the ONE
`openspec_purpose.derive_purpose`, issue #1492) and the delta's requirements
under `## Requirements`. A capability whose proposal cannot be derived stays
missing (the additive-safe state) — nothing is invented (rule 2).
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))

import openspec_purpose  # noqa: E402  (the ONE Purpose derivation — rule 6d)

#: A change spec delta opens with this section header; the aggregated spec puts its
#: requirements under `## Requirements`, so the delta header is stripped on aggregation.
_DELTA_HEADER = re.compile(r"^## ADDED Requirements\s*\n", re.MULTILINE)


def aggregate_change(root: Path, change_dir: Path, proposal_path: Path) -> list[str]:
    """Create the capability specs this change ADDED that are still MISSING from
    `openspec/specs/` — additive (rule 3b). Returns the capability names created.

    An EXISTING capability spec is skipped (never rewritten/shrunk); a proposal that
    cannot be derived leaves the capability missing (additive-safe, nothing invented).
    """
    created: list[str] = []
    for spec in sorted(change_dir.glob("specs/*/spec.md")):
        cap = spec.parent.name
        dest = root / "openspec" / "specs" / cap / "spec.md"
        if dest.exists():
            continue  # additive: never rewrite an existing capability spec
        try:
            purpose = openspec_purpose.derive_purpose(proposal_path)
        except Exception:
            continue  # undeterminable proposal — leave the capability missing
        body = _DELTA_HEADER.sub("", spec.read_text(encoding="utf-8"), count=1)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(
            f"# {cap} Specification\n\n## Purpose\n{purpose}\n\n## Requirements\n\n{body}",
            encoding="utf-8",
        )
        created.append(cap)
    return created


def aggregate_archived(root: Path, name: str) -> list[str]:
    """Aggregate the named ARCHIVED change (resolved through the date-prefixed
    archive dir). Returns the capability names created."""
    import openspec_archive_newline  # local import: the resolver, rule 6d

    change_dir = openspec_archive_newline.resolve_archive(root, name)
    if change_dir is None:
        raise ValueError(f"no archived change named {name!r}")
    return aggregate_change(root, change_dir, change_dir / "proposal.md")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--name", required=True, help="the archived change to aggregate")
    args = ap.parse_args(argv)
    created = aggregate_archived(ROOT, args.name)
    print(f"[openspec-aggregate] {args.name}: created {len(created)} capability spec(s)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
