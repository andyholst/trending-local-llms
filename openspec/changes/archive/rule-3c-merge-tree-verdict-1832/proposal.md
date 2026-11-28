# Proposal: rule-3c-merge-tree-verdict-1832

Issue: #1832
PR: #1875

## Why

PR #1824 landed the merge-tree-index classifier and its generated-only retry
verdict, but the two rule-3c additions approved verbatim by the reviewer in
comment `7222102182` never reached `AGENTS.md`: on base
`715982377693f2c7717caba68a130b0a95eb199f` the needles `merge-tree-index-classify`
and `MASTER-ADVANCE-RETRY` each occurred 0 times. Rule 3c requires the provenance
clause on the shared note, and rule 6h requires the §8 regression row. The owner
authorized the protected write (`7245107219`), the planner dispatched
(`7245107448`) and the reviewer PASS (`7231120658`) confirmed the byte-ready
design.

## What Changes

- APPEND to the single `Rule 3c note:` paragraph at `AGENTS.md:2290` — one space
  plus the approved sentence from comment `7222102182`, on that same physical
  line, extending it in place with zero removals.
- INSERT one new §8 table line immediately after the single #1239 row naming
  `tests/test_openspec_merge_tree_check.py` at `AGENTS.md:2425`, byte-for-byte the
  approved row from comment `7222102182`.
- Add `findings/1832.md` carrying the evidence, authorization chain and done
  criteria for this landing.

## Impact

- `AGENTS.md` — one line extended in place and one line inserted; no other
  rulebook line changes, the file still ends with a newline, and both distinctive
  additions are reviewable by exact string.
- `findings/1832.md` — this landing's analysis record.
- No schema, data, workflow, schedule, skill or label change; no breaking change
  and no new capability beyond naming already-shipped work.

## Not covered

- Any other §8 row or rulebook section; the #1239 row itself is untouched.
- Any change to the classifier, its tests or the workflow step — those landed in
  #1822 and are only recorded here.
