## Why
The merged six-month t/s leaderboards display likes, comments and buzz as context, but do not provide a separate community-response ranking.

## What Changes
- Add optional top-level `engagement_trends` to `data/models.json`.
- Derive one highest-engagement measurement per model-type family in the same six-calendar-month window.
- Rank by seven-day buzz, likes, comments, views and measured t/s as deterministic tie-breakers.
- Render a README engagement leaderboard with family, model, engine, likes, comments, buzz and t/s.
- Extend `make trend-aggregates` and regression tests.

## Not Covered
- No new X fetch or benchmark measurements.
- No changes to shipped model values or the current `AGENTS.md`.
