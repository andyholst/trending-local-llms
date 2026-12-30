# AGENTS.md

## Purpose
Maintain the trending-local-llms index using real X engagement and measured tokens/second by engine, hardware, quant, and inference engine.

## Delivery and verification
- Before relevant work, always start from a work tree based on the latest `origin/master` upstream branch.
- Fetch the latest `origin/master` before relevant work.
- Run the full `make test` suite of trending-local-llms before creating a PR.
- Always create PRs for review.
- When the owner instructs PR creation, always create the PR when the task is done, even if GitHub runners, workflow files or workflows are disabled; do not wait for or trigger CI.
- Do not push directly to `master` or `main`.

## Proposed owner-instructed merging
- When the owner explicitly instructs a squash merge, the agent may perform that merge through the PR.
- Otherwise, stop at the reviewable PR and do not merge.
- This is a proposed behavior change, not current permission; it requires separate owner-approved review.

## Continuous improvement
- When the owner explicitly instructs, the agent may work on existing PRs through feature branches and the guarded PR process.
- Rebase bot-owned clean branches only through the guarded rebase target.
- Human-owned branches remain report-only unless the owner performs the work.
- Keep tests, OpenSpec tracking, findings, and generated architecture documents current.

## Review requirement
Any change to these rules requires a separately reviewed, owner-approved change. This draft is not applied to `AGENTS.md`.
