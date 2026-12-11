# triage-skill Specification

## Purpose
The owner-directed tracker-hygiene sweep of 2026-12-10 (118 → 107 open issues, 15

## Requirements

# triage-skill

### Requirement: The issue-triage procedure lives in the repo as a planner lane skill

The repo SHALL carry the owner-directed issue-triage procedure as a lane skill at
`agents/tll-planner/skills/tll-issue-triage/SKILL.md`, synced ADDITIVELY (rule 3b)
from the operator skill store, and a mirror guard SHALL pin its existence and its
Done-when needles so a later edit cannot drop the procedure silently.

#### Scenario: The synced skill exists with a matching frontmatter name

- **Given** the repository at any head that has landed issue #1904
- **When** `agents/tll-planner/skills/tll-issue-triage/SKILL.md` is read
- **Then** the file exists and its frontmatter carries `name: tll-issue-triage`
- **Test:** `tests/test_triage_skill_sync.py::test_the_triage_skill_exists_in_the_planner_lane`

#### Scenario: The sync was additive — the planner's own skill is untouched

- **Given** the planner lane gained a second skill directory
- **When** `agents/tll-planner/skills/tll-planner/SKILL.md` is read
- **Then** it still exists — nothing was removed or replaced by the sync (rule 3b)
- **Test:** `tests/test_triage_skill_sync.py::test_the_sync_was_additive`

#### Scenario: The skill carries the authority tools and the closure ruling

- **Given** the synced skill text
- **When** it is scanned for the needles issue #1904's Done-when names — the two
  authority-tool names (`scripts/owed_rows_check.py`,
  `scripts/pipeline_failure_guard_check.py`), the #1256 closure ruling
  (`fix_pr: null`, `repo-wide RED gate`) and the #1900 batch-attribution path
  (`pipeline-failure-attribute`, `batch-attribution`)
- **Then** every needle occurs in the text
- **Test:** `tests/test_triage_skill_sync.py::test_triage_skill_sync`
