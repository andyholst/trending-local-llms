# agents-rule-3c-merge-tree-verdict Specification

## Purpose
PR #1824 landed the merge-tree-index classifier and its generated-only retry

## Requirements

### Requirement: The rulebook records the merge-tree-index race verdict

`AGENTS.md` SHALL record the merge-tree-index race verdict approved in reviewer
comment `7222102182` by extending the single `Rule 3c note:` paragraph in place
with the approved clause and by inserting one approved §8 row immediately after
the existing #1239 `tests/test_openspec_merge_tree_check.py` row. No other
`AGENTS.md` line SHALL change, `Rule 3c note:` SHALL still occur exactly once,
exactly two §8 rows SHALL name that module, and the file SHALL still end with a
newline. The #1239 row itself, the classifier seam, its tests and the workflow
step SHALL remain byte-unchanged.

#### Scenario: The approved clause is appended to the shared note

- **Given** `AGENTS.md` at base `715982377693f2c7717caba68a130b0a95eb199f` with exactly one `Rule 3c note:` line ending `its declaration is on that issue.`
- **When** the owner-authorized landing applies addition 1 from comment `7222102182`
- **Then** that one line gains one space and the approved sentence `The merge-tree-index race verdict was added by issue #1822 and is review-required; its declaration is on that issue.`, while every earlier provenance clause stays in place and the relaxed predecessor-order pin still passes
- **Test:** tests/test_agents_store_rows.py::test_relaxed_note_accepts_both_landing_orders

#### Scenario: The approved §8 row is inserted after the #1239 row

- **Given** exactly one §8 row naming `tests/test_openspec_merge_tree_check.py` with issue #1239 at `AGENTS.md:2425`
- **When** the landing applies addition 2 from comment `7222102182`
- **Then** one new table line is inserted immediately after it, `GENERATED_ADVANCE`, `MASTER-ADVANCE-RETRY`, `make merge-tree-index-classify` and `rule-3c review-required: this §8 row is declared on #1822` each occur exactly once, and the #1239 row's own clauses survive unchanged
- **Test:** tests/test_openspec_merge_tree_check.py::test_all_1239_clauses_survive

#### Scenario: The named verdict is the one the real classifier emits

- **Given** the shipped `scripts/merge_tree_index.py::classify` and the #1239 workflow step
- **When** a generated-only `OPENSPEC.md` conflict with a master advance is classified
- **Then** the real classifier returns `GENERATED_ADVANCE` while a non-generated path or a generated conflict without a master advance keeps the original `MERGE CONFLICT` failure, matching the recorded row
- **Test:** tests/test_openspec_merge_tree_check.py::test_generated_advance_conflict_gets_a_distinct_retryable_verdict

#### Scenario: The landing is additive and byte-checkable

- **Given** the base file and the landed file as raw bytes
- **When** the two approved edits are removed
- **Then** the base bytes are reconstructed exactly, the final byte is `0a`, no other rulebook line differs, and the wiki rulebook guard still finds the earlier #1773 declaration
- **Test:** tests/test_wiki_rulebook.py::test_wiki_rulebook
