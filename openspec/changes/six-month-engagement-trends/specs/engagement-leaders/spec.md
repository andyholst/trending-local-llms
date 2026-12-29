## Requirement: Six-month engagement leaders
Given measurements in the six-calendar-month window ending at the newest stored measurement date, when aggregates are written, then one highest-engagement measurement per model-type family is stored in optional top-level `engagement_trends`.
- **Test:** `tests/test_engagement_trends.py::main` — window, ranking and schema checks.

## Requirement: Deterministic engagement ranking
Given the stored engagement measurements, when the leaderboard is ranked, then seven-day buzz is primary, with likes, comments, views and measured t/s as deterministic tie-breakers.
- **Test:** `tests/test_engagement_trends.py::main` — deterministic ranking checks.

## Requirement: README rendering
Given `engagement_trends`, when the README is rendered, then an engagement leaderboard shows family, model, engine, likes, comments, buzz and t/s.
- **Test:** `tests/test_engagement_trends.py::main` — rendering checks.
