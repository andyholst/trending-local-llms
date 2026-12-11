# Tasks: refresh-safe-data-guard

- [x] Reproduce the failure: qa-validate run 48499573600 (PR #1912) fails exactly `tests/test_dgx_spark_hardware_clarification_1868.py` on the models.json/posts.json whole-file digests; reproduced locally via `git show origin/master:data/models.json | sha256sum` vs `git show a8a6eeb:...`
- [x] File issue #1925 with the evidence, why and done-when; post the rule-3c declaration comment naming the §8 row
- [x] Remove EXPECTED_MODELS_DIGEST / EXPECTED_POSTS_DIGEST / EXPECTED_OTHERS_DIGEST from `tests/test_dgx_spark_hardware_clarification_1868.py`; keep all structural assertions; narrow EXPECTED_FIELDS to identity fields (engine/tps/date/source_post)
- [x] Add `tests/test_no_byte_pins_on_refreshable_data.py` — AST scanner refusing EXPECTED_*DIGEST constants and sha256-over-ROOT/"data" calls; red-first fixture of the measured defect shape; live scan of every shipped test module
- [x] Verify both modules green locally (`python3 tests/test_dgx_spark_hardware_clarification_1868.py`, `python3 tests/test_no_byte_pins_on_refreshable_data.py`) and the scanner red on the OLD digest shape
- [x] Add the §8 row for the new guard to `AGENTS.md` (rule-3c review-required: the declaration is posted on #1925 and the AGENTS.md diff needs a human reviewer's sign-off before merge)
- [x] Write `findings/1925.md` (the byte-pin finding with evidence/why/done-when)
- [x] Run `make lint` and the focused guards; push the branch and open the PR closing #1925
