## Requirement: Six-month window
Given measurements with ISO dates, when aggregates are built, then only rows from the six calendar months ending at the newest stored measurement date are included.
- **Test:** `tests/test_trend_aggregates.py::main` — window cutoff and boundary checks.

## Requirement: Model-family leaders
Given model rows with `type` labels and per-engine measurements, when aggregates are built, then each known family has one highest-t/s leader naming its model and inference engine; unknown labels remain separate rather than being bucketed together.
- **Test:** `tests/test_trend_aggregates.py::main` — family ranking and unknown-label checks.

## Requirement: Inference-engine leaders
Given measurements across models and engines, when aggregates are built, then each engine has one highest-t/s leader and the engine rows are ranked by t/s descending.
- **Test:** `tests/test_trend_aggregates.py::main` — engine ranking checks.

## Requirement: Engagement context
Given likes, comments, views and seven-day buzz on measurements and models, when leaders tie on t/s, then engagement is a deterministic tie-breaker and is displayed without inventing benchmark values.
- **Test:** `tests/test_trend_aggregates.py::main` — tie-breaking and context checks.

## Requirement: Additive contract
Given an existing catalog, when derived fields are written, then optional `type_trends` and `engine_trends` fields conform to `data/model_contract.json` and no existing value is removed or shrunk.
- **Test:** `tests/test_trend_aggregates.py::main` — schema and additive-write checks.

## Requirement: README leaderboards
Given the derived aggregates, when the README is rendered, then it contains model-family and inference-engine leaderboards reproducibly from the store.
- **Test:** `tests/test_trend_aggregates.py::main` — README rendering checks.
