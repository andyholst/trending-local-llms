# 1982 - Strata and PolyStrata decode configuration accuracy
> status: in progress
> issue: https://github.com/andyholst/trending-local-llms/issues/1982
> summary: Preserve distinct Strata quant/configuration decode rows, separate aggregate from median decode, and add PolyStrata as a separate engine.

## Acceptance criteria
- [x] Normalize the 141.3/118.7 report into an excluded aggregate row and a ranked median-decode row.
- [x] Preserve the dextune 161/143/29 and Brian 94/124/60 configurations with their stated quant/hardware.
- [x] Add PolyStrata and Qwen4-35B-A3B with the four documented decode measurements.
- [x] Regenerate the measurement store and README without unrelated model additions.
- [x] Run focused tests and lint.
- [x] Verify PolyStrata source paths and decode wording against authoritative documentation.
- [x] Run full `make test` rc=2 (168 passed, 45 failed); remaining failures are pre-existing baseline failures, and all correction-specific tests pass.
