Issue: #1984
PR: #1985

## Why
The `Trending for your card` tables use `tier_trending_rows`, which excludes models without a 7-day trending score and shows at most one engine/configuration per model. The existing store contains 121 models and 624 measurements; the card-fit view has 22 models at 8GB and 35 at 16GB, so valid decode comparisons are hidden.

## What Changes
- Include every model with card evidence in each `Up to N GB` table.
- Order models by the best explicit decode t/s that ran on hardware fitting the tier, highest first.
- Show up to five distinct inference engines per model, numbered 1–5. Each entry is that engine's best eligible decode measurement, with hardware, quant and date.
- Keep models without an eligible decode run visible and labelled; never present prefill, prompt-processing, aggregate/concurrent, datacenter or weights-only figures as decode.
- Keep the tier-local Trend score as context, regenerate the README, and refresh the architecture inventory.

## Not covered
- No new X fetch or invented benchmark values.
- No changes to `AGENTS.md`.
- Non-decode evidence remains labelled and is not decode-ranked.
