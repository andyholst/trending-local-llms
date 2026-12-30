Issue: #1973

## Why
The README ranks models by seven-day buzz plus speed and shows per-backend best t/s, but it does not identify the highest measured t/s by model-type family or inference engine over a longer window.

## What Changes
- Derive optional top-level `type_trends` and `engine_trends` fields in `data/models.json`.
- Use the existing `type` labels and type-group mapping as model families.
- Anchor a six-calendar-month window to the newest stored measurement date.
- Rank primarily by measured t/s; use likes, comments, views and buzz only as tie-breakers and displayed context.
- Render model-family and inference-engine leaderboards in `README.md`.

## Not Covered
- No live X fetch and no new benchmark measurements.
- No changes to shipped model values or the existing seven-day trend score.
- No owner ruling on reassigning shipped measurements.
