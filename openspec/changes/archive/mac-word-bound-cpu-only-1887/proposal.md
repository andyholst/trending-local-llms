Issue: #1887
PR: #1888

# Proposal: mac-word-bound-cpu-only-1887

Closes #1887.

## Why

`measurement_backend()` in `scripts/update_trending.py` decides which backend table a measurement renders in. Its highest-priority branch matched Apple hardware with unbounded substrings (`"apple" in hw or "mac" in hw`). The token `"mac"` also occurs inside the ordinary English word `"machine"`, so two real shipped rows for `qwen3.6-35b-a3b` whose hardware reads `"CPU-only machine (no GPU)"` returned `Metal` before the function's own explicit CPU-only rule could run. A reader scanning the Metal table saw CPU-only figures, and the CPU table silently lost them. The same class of classifier defect was fixed for NVIDIA in #1864, AMD in #1866/#1868 and bare Apple chips in #1885.

## What Changes

- Replace the unbounded literal Apple/Mac substring check in `measurement_backend()` with a word-bounded `_APPLE_HW_RE` (`\bapple\b|\bmac(?:book|os)?\b`), so `"machine"` no longer implies Metal while genuine `Apple`, `Mac`, `MacBook` and `macOS` hardware still does. The bare M1–M6 chip fallback and the NVIDIA/AMD guards keep their current priority; this is the only classifier behaviour change.
- Add a real-file guard (`tests/test_mac_word_boundary_1887.py`) driving the REAL classifier over the REAL flattened store and its own engines registry (no stand-ins, no monkeypatch — rule 6m): both `"CPU-only machine (no GPU)"` rows classify `CPU`, all 164 genuine Apple/Mac rows stay `Metal`, and the #1864/#1866/#1885 precedence rows keep their backends. The guard is RED on the untouched base (11 ok / 1 FAIL) and GREEN on the fixed head (12 ok / 0 FAIL).
- Regenerate `README.md` from the unchanged store so both figures move from the Metal tables/best cell into the CPU ones; two consecutive renders are byte-identical and no data file changes.

## Impact

Classifier word-boundary correction only. No data key or value is added, removed or renamed in `data/models.json`, `data/measurements.json`, `data/posts.json` or any snapshot; no schema, contract, API, table shape, Makefile target, pipeline job, image or schedule changes. The generated README is the only rendered consequence. Explicit CPU-only wording keeps its documented priority over Apple hardware, NVIDIA/AMD hardware and engine-derived backends.

## Not covered

- The late `_METAL_HW` keyword fallback still uses the unbounded `"mac"` substring, so a neutral hardware string such as `"some machine with 64GB RAM"` with no explicit CPU-only wording can still render Metal. That latent case is documented in `findings/1887.md` and is deliberately NOT changed here: this dispatch permits one classifier behaviour change only.
- Adding new hardware vocabulary to `_CUDA_HW`, `_METAL_HW` or the engines registry.
- A protected `AGENTS.md` §8 rulebook row: this dispatch is a non-protected classifier fix and forbids a protected-file write, so no rule-3c sign-off is requested.
