# pipeline-failure-filing Specification

## Purpose
Rule 6r (`AGENTS.md:940`) and the §8 guard row (`AGENTS.md:2448`) both describe the bounded error block as "log order", but the filer has emitted region-first presentation since #1466: the failing region's own lines first, one `[filer] … FILLER …` marker, other-step chatter only after it. A…

## Requirements

### Requirement: Rule 6r and the §8 guard row name region-first error-block presentation

The rulebook SHALL describe the bounded error block as region-first: the failing region's own lines come first, lines from another step region follow ONE `[filer] … FILLER …` marker, and raw log-order chatter is never presented. Neither line SHALL claim the block "keeps log order". This documentation change SHALL leave every other `AGENTS.md` byte, the §8 row's four-pipe shape and the file's trailing newline untouched.

#### Scenario: The §6r line at anchor 940

- **Given** `AGENTS.md` at base sha `9514ff8418607b490c8bd87584f729e815a88f59`
- **When** a reviewer reads rule 6r at line 940
- **Then** it names region-first presentation with the one FILLER marker and "never raw log-order chatter", and the old needle `always presented in log order` is gone
- **Test:** tests/test_rulebook_error_block_region_first_1578.py::test_rulebook_names_region_first_at_both_approved_anchors

#### Scenario: The §8 guard row at anchor 2448

- **Given** the §8 row for `tests/test_pipeline_failure_error_block.py` at line 2448
- **When** a reviewer reads the row
- **Then** it names the same region-first presentation, keeps its four pipes and its verified test/make/rule tags, and the old needle `the block keeps log order` is gone
- **Test:** tests/test_rulebook_error_block_region_first_1578.py::test_rulebook_names_region_first_at_both_approved_anchors

### Requirement: The documented order is the real filer's order

The filer's bounded block SHALL emit the failing region's own lines first, exactly ONE `[filer] … FILLER …` marker, and other-step chatter only after the marker; log order survives only within a region.

#### Scenario: A passing step's chatter above a thin failing region

- **Given** the repo's real planted log with passing-step `FAIL: m1:` / `PASSED 199 | FAILED 0` chatter above the failing `Run make openspec-check` region
- **When** `extract_error_block` builds the bounded block
- **Then** every diagnosis line precedes the single FILLER marker and every chatter line follows it
- **Test:** tests/test_rulebook_error_block_region_first_1578.py::test_real_filer_puts_the_failing_region_before_one_filler_marker
