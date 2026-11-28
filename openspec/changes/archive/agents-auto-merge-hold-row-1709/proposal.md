# Proposal: agents-auto-merge-hold-row-1709

Issue: #1709
PR: #1879

## Why

Issue #1709 declared a §8 owed row for `test_auto_merge_holds_a_non_conforming_body`, a guard already shipped in `tests/test_workflows.py`, but the rulebook never named it. At base `3b7d6acd0f7068452817477c7d4ca04ba219baaa` the needle occurs 0 times in `AGENTS.md`, so `make owed-rows-check REPO=andyholst/trending-local-llms` still reported the row OUTSTANDING. Rule 6h requires a regression guard to have a rulebook row naming the behaviour it locks. Owner comment authorized the protected write for this session (harness gate off, timestamped backups on #1841), planner dispatch `7246162410` scoped it on the fetched base, architect design supplied the byte-exact BEFORE/AFTER, and reviewer PROCESS PASS `issuecomment-7246147832` confirmed the exact landing shape and the corrected verification command.

## What Changes

- Extend the EXISTING `tests/test_workflows.py` / `test_auto_merge` / issue #787 §8 row at `AGENTS.md:2326` IN PLACE — one physical line, never a duplicate row — with the verbatim 308-character clause naming `test_auto_merge_holds_a_non_conforming_body` and the message-pattern hold contract: a non-conforming body can never be squashed, because the hold step writes its verdict and the merge step is gated by that hold verdict.
- Add `findings/1709.md` recording the missing row, the authorization chain and the done evidence.

## Impact

- `AGENTS.md` §8 — one row extended in place; the owed-row ledger then reports the #1709 needle as LANDED with `AGENTS.md:2326` evidence.
- `findings/1709.md` — this landing's analysis record.
- No schema, data, workflow, workflow schedule, README, skill, test or label change; no breaking change and no new capability beyond naming an already-shipped guard.

## Not covered

- Any other §8 row or rulebook section; no new row is added.
- Any change to the hold step or merge step themselves, to the guard's implementation, or to CI wiring — this is a docs-only naming delivery.
