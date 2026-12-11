#!/usr/bin/env python3
"""Derive a real one-line Purpose for the capability specs an OpenSpec archive just wrote.

`openspec archive <name> -y` writes every aggregated `openspec/specs/<capability>/spec.md`
it creates with the literal placeholder

    TBD - created by archiving change <name>. Update Purpose after archive.

and nothing ever fills it: measured on this tree (2026-12-11) all 63 aggregated
specs carried the placeholder, so the "update after archive" instruction has no
owner and rots silently on every future archive (issue #1492).

The seam runs host-side immediately after the CLI archive, over the real
bind-mounted tree: for every aggregated spec carrying THAT change's placeholder,
the placeholder line is replaced with a one-line purpose derived from the
archived change's own proposal — the first line of its `## Why` section, falling
back to the first line of `## What Changes`. Only that one line is rewritten: the
`## Purpose` heading and every other byte stay. A spec whose Purpose is already
real is left byte-identical; an archive whose specs carry no placeholder is a
no-op OK. A missing archive dir, or a placeholder whose proposal yields no line,
is REFUSED loudly (exit 2) rather than reported as a vacuous clean.

Reached only through `make openspec-archive` (rules 6d/6m); exercised by
tests/test_openspec_purpose.py in `make test`.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

from openspec_archive_newline import MissingArchiveDir, resolve_archive

ROOT = Path(__file__).resolve().parent.parent
MAX_PURPOSE_CHARS = 300


class PurposeUnreadable(Exception):
    """The archived proposal yields no purpose line to derive."""


def placeholder_line(name: str) -> str:
    """The exact placeholder line the CLI writes for `name` (grammar pinned by the test)."""
    return f"TBD - created by archiving change {name}. Update Purpose after archive."


def _strip_markdown(line: str) -> str:
    s = line.strip()
    s = re.sub(r"^[-*]\s+", "", s)
    s = re.sub(r"\*\*(.*?)\*\*", r"\1", s)
    return s.strip()


def _first_line(section: str) -> str:
    for line in section.splitlines():
        s = _strip_markdown(line)
        if s:
            return s
    return ""


def _section(proposal: str, heading: str) -> str:
    m = re.search(rf"^##\s+{re.escape(heading)}\s*$", proposal, re.MULTILINE)
    if not m:
        return ""
    rest = proposal[m.end():]
    nxt = re.search(r"^##\s+", rest, re.MULTILINE)
    return rest[:nxt.start()] if nxt else rest


def derive_purpose(proposal_path: Path) -> str:
    """One-line purpose from the archived proposal's `## Why`, else `## What Changes`."""
    text = proposal_path.read_text(encoding="utf-8") if proposal_path.is_file() else ""
    if not text.strip():
        raise PurposeUnreadable(f"{proposal_path} is missing or empty")
    for heading in ("Why", "What Changes"):
        line = _first_line(_section(text, heading))
        if line:
            if len(line) > MAX_PURPOSE_CHARS:
                cut = line[:MAX_PURPOSE_CHARS]
                line = cut[:cut.rfind(" ")] + "…" if " " in cut else cut
            return line
    raise PurposeUnreadable(
        f"{proposal_path} has no `## Why` or `## What Changes` line to derive a Purpose from"
    )


def fill_purposes(root: Path, name: str) -> list[str]:
    """Replace this archive's TBD placeholder in every aggregated spec that carries it."""
    archive = resolve_archive(root, name)
    purpose = derive_purpose(archive / "proposal.md")
    placeholder = placeholder_line(name)
    filled: list[str] = []
    for spec in sorted((root / "openspec" / "specs").glob("*/spec.md")):
        text = spec.read_text(encoding="utf-8")
        if placeholder not in text:
            continue
        spec.write_text(text.replace(placeholder, purpose), encoding="utf-8")
        filled.append(str(spec.relative_to(root)))
    return filled


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--name", required=True, help="the archived change name")
    parser.add_argument("--root", default=str(ROOT), help="repo root (default: this repo)")
    args = parser.parse_args(argv)
    root = Path(args.root)
    try:
        filled = fill_purposes(root, args.name)
    except (MissingArchiveDir, PurposeUnreadable) as exc:
        print(f"[openspec-purpose] REFUSED: {exc}", file=sys.stderr)
        return 2
    if filled:
        print("[openspec-purpose] derived Purpose for: " + ", ".join(filled))
    else:
        print("[openspec-purpose] OK: no aggregated spec carries this archive's TBD placeholder")
    return 0


if __name__ == "__main__":
    sys.exit(main())
