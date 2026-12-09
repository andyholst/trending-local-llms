# Proposal: free-tier-refresh-free-ids-1895

Issue: #1895
PR: #1896

## Why

`scripts/free_model_refresh.py` re-reads the live Nous catalogue and rewrites the chain's free tier, but it never extends `measured.verified.free_ids`. The record is the proof that every CURRENT free step was read; a refresh that adds an id leaves it stale, and `tests/test_agent_model_chain.py::verification_problems` fails on `a current free step is absent from the dated verification record` — the three checks that made PR #1891 red at `17c9142b` and patched by hand at `14bb5958`.

## What Changes

- In `scripts/free_model_refresh.py::refresh_chain`, after `new_free` is computed, union the existing `measured.verified.free_ids` with every current free id before `measured` is written; set `free_count` to the union length; extend `verified.how` so it still names the reads the union covers. Leave `verified.at`, `models`, `endpoint` and `previous_read` untouched (the 2026-11-21 read is still what those describe). Retired ids stay — rule 3b.
- Add one behavioural test in `tests/test_agent_model_chain.py`: the real seam over a scratch tree against a local HTTP server whose `/models` carries one `:free` id absent from a planted `verified.free_ids`; asserts the record stays truthful (every current free step recorded, `free_count == len(free_ids)`, `at`/`models`/`endpoint`/`previous_read` unchanged, retired ids retained, exit 0). Red on the shipped seam, green with the block.

## Impact

No data format, contract or workflow change. `data` is not touched.

## Not covered

- Changing the free tier itself.
- The record's dated read (`at`/`models`/`endpoint`) is deliberately left at the 2026-11-21 read; only the recorded id set and count are extended.
