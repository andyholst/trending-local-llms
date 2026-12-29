# 1976 - Six-month engagement trends
> status: in progress
> issue: https://github.com/andyholst/trending-local-llms/issues/1976
> summary: Add an additive six-month engagement leaderboard to the README and model contract, alongside the merged t/s leaderboards.

## Acceptance criteria
- [ ] `engagement_trends` is written only by `make trend-aggregates`.
- [ ] The same six-month window and model-type family mapping are used.
- [ ] Ranking is deterministic and engagement fields are preserved.
- [ ] The README renders the engagement leaderboard.
- [ ] Regression tests cover windowing, ranking and rendering.
- [ ] Full `make test` is run before PR creation; pre-existing failures are disclosed.
