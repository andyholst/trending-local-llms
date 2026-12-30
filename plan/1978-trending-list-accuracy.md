# 1978 - Trending list accuracy and decode-only local leaders
> status: in progress
> issue: https://github.com/andyholst/trending-local-llms/issues/1978
> summary: Render the trending README as of the newest stored data date and rank local decode measurements only, with the supporting inference engine named.

## Acceptance criteria
- [x] Rendering uses the newest stored measurement/post date for trending bands and ranking; `Last generated` remains the actual generation timestamp.
- [x] Explicit prefill/prompt-processing, aggregate/concurrent and vendor-ceiling measurements are excluded from decode ranking.
- [x] Trending speed bonuses, Most loved best cells and six-month family/engine leaders use decode-only, in-scope measurements and name the supporting engine.
- [x] Regression tests cover snapshot dating, decode classification, datacenter exclusion and engine naming.
- [x] Full `make test` is run before PR creation; pre-existing baseline failures are disclosed.
