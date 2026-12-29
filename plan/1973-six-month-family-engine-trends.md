# 1973 - Six-month model-family and engine t/s trend leaders
> status: in progress
> issue: https://github.com/andyholst/trending-local-llms/issues/1973
> summary: Add an additive six-month model-type and inference-engine t/s leaderboard to the model contract and README.

## Acceptance criteria
- [ ] Six-calendar-month window anchored to the newest stored measurement date.
- [ ] One highest-t/s leader per model-type family, naming its inference engine.
- [ ] One highest-t/s leader per inference engine, ranked across the window.
- [ ] Likes, comments, views and buzz remain engagement context and deterministic tie-breakers.
- [ ] Optional `type_trends` and `engine_trends` fields are added to `data/models.json` without value loss.
- [ ] README.md renders both leaderboards reproducibly from the store.
- [ ] Regression tests cover boundaries, ranking, unknown labels, engagement, schema and rendering.

## Implementation seam
`scripts/update_trending.py`, `data/model_contract.json`, `data/MODEL_CONTRACT.md`, `README.md`, and `tests/test_trend_aggregates.py`.
