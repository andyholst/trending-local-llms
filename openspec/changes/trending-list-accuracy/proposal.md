Issue: #1978

## Why
The README currently renders as of a later wall-clock date with no new posts, leaving the trending tables empty, and raw t/s fields mix decode with prefill and aggregate figures.

## What Changes
- Render ranking as of the newest stored measurement/post date while keeping the actual generation timestamp separate.
- Classify measurements as decode-only using explicit decode evidence; exclude prefill, prompt processing, aggregate/concurrent and vendor-ceiling figures.
- Use decode-only, in-scope measurements for trending speed bonuses, Most loved best cells and six-month family/engine leaders.
- Keep raw measurements in backend tables with labels, but do not let them drive decode trend ranking.
- Remove the separate community-engagement leaderboard approach; update the existing trending list instead.

## Not Covered
- No new X fetch or invented benchmark values.
- No changes to the current `AGENTS.md`.
- Datacenter and non-decode measurements remain visible only as labelled raw evidence.
