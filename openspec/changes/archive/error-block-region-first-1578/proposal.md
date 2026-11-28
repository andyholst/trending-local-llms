# Proposal: error-block-region-first-1578

Issue: #1578
PR: #1882

## Why

Rule 6r (`AGENTS.md:940`) and the §8 guard row (`AGENTS.md:2448`) both describe the bounded error block as "log order", but the filer has emitted region-first presentation since #1466: the failing region's own lines first, one `[filer] … FILLER …` marker, other-step chatter only after it. A reviewer reading either line would expect raw log-order output from a correct block.

## What Changes

- Replace exactly two lines of `AGENTS.md` with the byte-exact AFTER fences approved in design comment 7247445634 and reviewer PROCESS PASS 7247542858: rule 6r at line 940 and the §8 guard row at line 2448.
- Add `tests/test_rulebook_error_block_region_first_1578.py`: pin the two approved lines byte-for-byte and drive the REAL `extract_error_block` on the repo's planted log to assert diagnosis < FILLER marker < chatter.
- Add `findings/1578.md` recording the measured before/after and the byte invariants.

## Impact

Docs-only and non-breaking: no schema, contract, API, table-shape (the §8 row keeps four pipes) or data-shape change. No behaviour change to the filer, no workflow or schedule change, no label.

## Not covered

- No change to `extract_error_block`, the pipeline, CI wiring or any other rulebook line.
