#!/usr/bin/env python3
"""Pin the owner-directed delivery rules added by issue #1963 (PR #1967).

The tests read the real AGENTS.md. They fail on the pre-change base because the
no-registry/no-remote-runner rule, the fresh-base/no-duplicate-PR bullet, and
the matching §8 row/declaration are absent there.
"""
from __future__ import annotations

import sys
from pathlib import Path
from rulebook_retirement import retire_rulebook_module

ROOT = Path(__file__).resolve().parent.parent
AGENTS = ROOT / "AGENTS.md"
MODULE = "tests/test_local_audit_rulebook.py"
SECTION_7B = "## 7b. TLL fleet"
SECTION_8 = "## 8. Regression guards"


def _region(text: str, start: str, end: str | None = None) -> str:
    begin = text.index(start)
    return text[begin:text.index(end, begin)] if end else text[begin:]


def test_rulebook_bans_registry_publication_and_remote_runners() -> None:
    text = AGENTS.read_text(encoding="utf-8")
    rule = _region(text, "1b.", "\n2. **Never fabricate")
    needles = (
        "Never publish any GHCR artifact",
        "any registry",
        "GitHub or GitLab CI runners",
        "never run or enable",
        "workflow files",
        "AGENTS.md",
        "never executable runners",
    )
    for needle in needles:
        assert needle in rule, f"AGENTS.md §2 rule 1b dropped: {needle!r}"


def test_rulebook_requires_fresh_base_and_pr_dedup() -> None:
    text = AGENTS.read_text(encoding="utf-8")
    region = _region(text, SECTION_7B, SECTION_8)
    needles = (
        "Minimize PR frequency",
        "latest `origin/master`",
        "worktree",
        "existing reviewable PR",
        "duplicate PR",
        "one issue per PR",
        "never push `master`",
    )
    for needle in needles:
        assert needle in region, f"AGENTS.md §7b dropped: {needle!r}"


def test_rulebook_requires_full_local_suite_without_remote_pipelines() -> None:
    text = AGENTS.read_text(encoding="utf-8")
    region = _region(text, SECTION_7B, SECTION_8)
    needles = (
        "Every TLL lane requires full local tests",
        "not publishing or triggering GitHub/GitLab pipelines",
        "full `make test`",
        "Do not publish an image or PR",
        "local full tests are the verification path",
    )
    for needle in needles:
        assert needle in region, f"AGENTS.md §7b dropped the local-only full-suite rule: {needle!r}"
    declaration = next(
        (line for line in region.splitlines()
         if "local-only full-suite" in line and "#1963" in line),
        "",
    )
    assert declaration, "AGENTS.md §7b dropped the #1963 local-only full-suite declaration"
    row = next((line for line in _region(text, SECTION_8).splitlines() if MODULE in line), "")
    assert row, "AGENTS.md §8 dropped the local-audit rulebook guard row"
    for needle in ("local-only full", "`make test`"):
        assert needle in row, f"the §8 guard row dropped the local-only full-suite requirement: {needle!r}"


def test_rulebook_guard_row_and_declaration() -> None:
    text = AGENTS.read_text(encoding="utf-8")
    section8 = _region(text, SECTION_8)
    row = next((line for line in section8.splitlines() if MODULE in line), "")
    assert row, "AGENTS.md §8 dropped the local-audit rulebook guard row"
    for needle in (MODULE, "#1963", "rule-3c review-required"):
        assert needle in row, f"the §8 guard row dropped: {needle!r}"
    declaration = next(
        (line for line in _region(text, SECTION_7B, SECTION_8).splitlines()
         if "no-publish/no-runner" in line and "#1963" in line),
        "",
    )
    assert declaration, "AGENTS.md §7b dropped the #1963 rule-3c declaration"
    assert "review-required" in declaration


def main() -> int:
    if retire_rulebook_module(__file__):
        return 0
    failed = 0
    for fn in (
        test_rulebook_bans_registry_publication_and_remote_runners,
        test_rulebook_requires_fresh_base_and_pr_dedup,
        test_rulebook_requires_full_local_suite_without_remote_pipelines,
        test_rulebook_guard_row_and_declaration,
    ):
        try:
            fn()
        except (AssertionError, ValueError) as exc:
            print(f"FAIL {fn.__name__}: {exc}")
            failed += 1
        else:
            print(f"ok   {fn.__name__}")
    print(f"PASSED {4 - failed} | FAILED {failed}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
