# pipeline-failure Specification

## Purpose
`pr_triggered_failures` reads a log for every failed job of every blocked PR. `MAX_LOG_TAIL_BYTES` bounds one log's bytes but not the number of reads: 20 red PRs on one shared defect cost 20 log fetches on every sweep, and shape grouping needs them all before it can claim a shared shape.

## Requirements

### Requirement: The PR-blockage pass has a bounded log-read budget

`pr_triggered_failures` SHALL read logs only from at most `PR_BLOCK_MAX_LOG_READS` runs and SHALL report the number of runs skipped beyond that cap.

#### Scenario: More red runs than the budget

- **Given** 20 concluded-bad `pull_request` runs inside the window
- **When** the PR-blockage pass collects failures
- **Then** at most the capped number of runs is read and the skipped count is carried to the sweep report
- **Test:** tests/test_pipeline_failure_issue.py::test_pr_blockage_log_read_budget_is_bounded_and_announced

### Requirement: The budget is announced

`record_pr_blockages` SHALL append a sweep line naming the cap and skipped count.

#### Scenario: Runs were skipped

- **Given** skipped runs were recorded
- **When** the sweep reports its result
- **Then** the line names both the cap and the number skipped
- **Test:** tests/test_pipeline_failure_issue.py::test_pr_blockage_log_read_budget_is_bounded_and_announced
