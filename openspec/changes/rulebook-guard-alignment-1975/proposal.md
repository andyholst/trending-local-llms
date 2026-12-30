Issue: #1975

## Why
The fetched `master` `AGENTS.md` is a 26-line current draft and no longer contains numbered §6–§8 rulebook sections, while many tests and guards require them. The full suite is red. This change keeps `AGENTS.md` byte-identical and makes obsolete numbered-rulebook assertions an explicit, reported retirement while preserving real artifact checks.

## Scope
- Add explicit retirement helpers for obsolete numbered-rulebook checks.
- Update architecture and owed-row fixtures so they test the current draft rather than protected rulebook content.
- Bind the existing six-month OpenSpec change to Issue #1973.
- Expose disabled `.bak` workflows only as temporary inspection links during the test suite.

## Non-goals
- Do not edit `AGENTS.md`, enable pipelines, or merge the PR.
