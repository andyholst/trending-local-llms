Issue: #1885
PR: #1886

# Proposal: apple-silicon-before-registry-1885

Closes #1885.

## Why

`measurement_backend()` in `scripts/update_trending.py` promises that explicit Apple hardware keeps highest priority, but a bare Apple-silicon chip token ("M4 Pro, 48GB unified memory") was only recognised by the `_METAL_HW` keyword fallback at the END of the classifier. The single-backend engine lookup (the store's engines registry or the built-in map) runs earlier, so `qwen3-0.6b`'s SGLang measurement — explicitly described as "SGLang v0.5.22's standard PyTorch/MPS backend on Apple Silicon" — rendered in CUDA: SGLang maps to a CUDA backend and won before the M-series token was examined. A real-store scan found exactly one such defect among 24 bare M1–M6 rows: the other 21 classified Metal and the 2 AMD "Bosgame M5" rows correctly classified ROCm through `is_amd_gpu()`.

## What Changes

- Recognise a bare Apple-silicon chip token (M1–M6, word-bounded so a part number such as `sxm4` can never match) as high-priority hardware in `measurement_backend()`, AFTER the NVIDIA (`is_nvidia_gpu()`) and AMD (`is_amd_gpu()`) guards and BEFORE the single-backend registry/built-in-map lookup. The NVIDIA-before-registry behaviour of #1864 and the AMD guard of #1866/#1868 are unchanged.
- Add a real-file guard (`tests/test_apple_silicon_before_registry_1885.py`) that drives the REAL classifier over the REAL flattened store and its own engines registry (no stand-ins, no monkeypatch — rule 6m): the qwen3-0.6b M4 Pro row is Metal; the 21 other bare-chip rows stay Metal; both "Bosgame M5" rows stay ROCm; every DGX/GB10 row stays CUDA, plus synthetic precedence checks for the NVIDIA, AMD, literal-Apple and CPU-only guards. The guard is RED on the untouched base and GREEN on the fixed head.
- Regenerate `README.md` from the unchanged store: the 65.9 t/s qwen3-0.6b row moves out of the CUDA tables into the Metal tables. Two consecutive renders are byte-identical and there is no unrelated churn.

## Impact

Classifier-ordering correction only. No data value, schema, contract, API, table shape, Makefile target, pipeline job, image, `AGENTS.md`, lane profile or Cron/Actions schedule change. `data/models.json`, `data/measurements.json`, `data/posts.json` and the snapshot history are untouched; only the generated README changes as a consequence of the corrected classification. NVIDIA/AMD/literal-Apple/CPU-only precedence is preserved.

## Not covered

- Adding new hardware tokens to `_CUDA_HW` or `_METAL_HW` (bare product names such as `dgx`/`gb10` without a vendor token keep their existing classification — tracked by the finding on issue #1864).
- Reading an Apple chip token from the `quant` field when `hardware` is neutral (the new guard reads `hardware` only — recorded in `findings/1885.md`).
- Changing the engines registry entry for SGLang (it stays a single-backend CUDA engine; the fix is hardware precedence, not registry data).
- An `AGENTS.md` §8 rulebook row for the new guard: this dispatch is a NON-PROTECTED classifier fix and forbids a protected-file write, so no rule-3c sign-off is requested here.
