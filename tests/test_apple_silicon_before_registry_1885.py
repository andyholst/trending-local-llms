#!/usr/bin/env python3
"""A bare Apple-silicon chip token beats a single-backend engine (issue #1885).

Real-file guard (rule 6m): drives the REAL measurement_backend() over the REAL
shipped store (models.json + measurements.json + posts.json, flattened exactly
as load_store() flattens them) with the store's OWN engines registry. No
stand-ins and no monkeypatch: the qwen3-0.6b "M4 Pro, 48GB unified memory" row
must classify Metal, the 21 other bare M1-M6 rows must stay Metal, both
"Bosgame M5" AMD-APU rows must stay ROCm, and every NVIDIA DGX/GB10 row must
stay CUDA.

Run:  python3 tests/test_apple_silicon_before_registry_1885.py   or   make test
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import update_trending as UT  # noqa: E402

_PASS = 0
_FAIL = 0

# Word-bounded on purpose: 'sxm4' / a part number must never read as a chip.
_BARE_CHIP = re.compile(r"\bm[1-6]\b", re.I)


def check(name, cond, detail: object = ""):
    global _PASS, _FAIL
    if cond:
        _PASS += 1
        print(f"  ok  {name}")
    else:
        _FAIL += 1
        print(f"  FAIL {name}" + (f"  [{detail}]" if detail else ""))


def real_store() -> dict:
    """The shipped store in the flat shape every reader uses (issue #697)."""
    d = ROOT / "data"
    return UT.flatten_store(json.loads((d / "models.json").read_text()),
                            json.loads((d / "measurements.json").read_text()),
                            json.loads((d / "posts.json").read_text()))


def bare_chip_rows(s: dict) -> list[tuple[str, dict]]:
    """Rows whose hardware names a bare M1-M6 chip and no literal Apple/Mac."""
    out = []
    for m in s["models"]:
        for e in m.get("engines", []):
            hw = (" " + (e.get("hardware") or "") + " ").lower()
            if "apple" in hw or "mac" in hw or not _BARE_CHIP.search(hw):
                continue
            out.append((m["id"], e))
    return out


def test_defect_row_is_metal():
    """The exact row named in #1885, with the precondition that makes it fail."""
    s = real_store()
    reg = s.get("engines", {})
    rows = [(m["id"], e) for m in s["models"] for e in m.get("engines", [])
            if m["id"] == "qwen3-0.6b"
            and (e.get("hardware") or "").startswith("M4 Pro")]
    check("real qwen3-0.6b M4 Pro row is present", len(rows) == 1, len(rows))
    if len(rows) != 1:
        return
    _, e = rows[0]
    # Precondition: SGLang is a single-backend CUDA engine, so the old code's
    # engine lookup wins before the _METAL_HW keyword fallback is reached.
    check("SGLang is a single-backend CUDA engine (the competing lookup)",
          (UT.registry_backend("SGLang", reg)
           or UT.ENGINE_BACKEND.get("SGLang")) == "CUDA")
    check("qwen3-0.6b M4 Pro row classifies Metal, not CUDA",
          UT.measurement_backend(e, reg) == "Metal",
          UT.measurement_backend(e, reg))


def test_every_bare_chip_row_keeps_its_backend():
    s = real_store()
    reg = s.get("engines", {})
    rows = bare_chip_rows(s)
    check("real store has the 24 bare-M1..M6 rows", len(rows) == 24, len(rows))
    wrong = [(mid, e.get("engine"), e.get("hardware"), UT.measurement_backend(e, reg))
             for mid, e in rows
             if UT.measurement_backend(e, reg) != ("ROCm" if UT.is_amd_gpu(
                 " " + (e.get("hardware") or "") + " ") else "Metal")]
    check("all bare-chip rows classify Metal, except AMD-guarded rows as ROCm",
          not wrong, wrong[:5])

    # The 21 previously-correct Metal rows stay Metal: they are every bare-chip
    # row except the one defect and the two AMD ones.
    metal = [(mid, e) for mid, e in rows
             if UT.measurement_backend(e, reg) == "Metal"]
    check("22 bare-chip rows classify Metal (21 originals + the defect)",
          len(metal) == 22, len(metal))

    bosgame = [(mid, e) for mid, e in rows
               if "bosgame m5" in (e.get("hardware") or "").lower()]
    check("both real Bosgame M5 rows are present", len(bosgame) == 2, len(bosgame))
    check("both Bosgame M5 rows stay ROCm (the AMD guard runs first)",
          all(UT.measurement_backend(e, reg) == "ROCm" for _, e in bosgame),
          [(mid, UT.measurement_backend(e, reg)) for mid, e in bosgame])


def test_nvidia_amd_and_apple_precedence_is_unchanged():
    s = real_store()
    reg = s.get("engines", {})
    dgx = [(m["id"], e) for m in s["models"] for e in m.get("engines", [])
           if any(k in ((e.get("hardware") or "") + " " + (e.get("quant") or "")).lower()
                  for k in ("dgx", "gb10"))]
    check("real store has NVIDIA DGX/GB10 rows", len(dgx) >= 1, len(dgx))
    wrong = [(mid, e.get("hardware"), UT.measurement_backend(e, reg))
             for mid, e in dgx if UT.measurement_backend(e, reg) != "CUDA"]
    check("all DGX/GB10 rows stay CUDA (NVIDIA guard runs before the chip rule)",
          not wrong, wrong[:5])

    # The NVIDIA and AMD guards still outrank the new bare-chip rule.
    check("a bare M4 chip plus an NVIDIA token stays CUDA",
          UT.measurement_backend({"engine": "TensorFold",
                                  "hardware": "M4 Pro + RTX 4090 24GB"}, reg) == "CUDA")
    check("a bare M5 chip on an AMD APU stays ROCm",
          UT.measurement_backend({"engine": "SGLang",
                                  "hardware": "Strix Halo 96GB (Bosgame M5)"}, reg) == "ROCm")
    # The literal-Apple and explicit-CPU-only guards keep their priority.
    check("a literal Mac row stays Metal",
          UT.measurement_backend({"engine": "TensorFold",
                                  "hardware": "M5 Pro Mac mini 64GB"}, reg) == "Metal")
    check("explicit CPU-only wording still wins",
          UT.measurement_backend({"engine": "SGLang",
                                  "hardware": "M4 Pro, CPU only"}, reg) == "CPU")


def main() -> int:
    print("Bare Apple-silicon chip beats a single-backend engine (issue #1885)")
    test_defect_row_is_metal()
    test_every_bare_chip_row_keeps_its_backend()
    test_nvidia_amd_and_apple_precedence_is_unchanged()
    print(f"\nPASSED {_PASS} | FAILED {_FAIL}")
    return 1 if _FAIL else 0


if __name__ == "__main__":
    raise SystemExit(main())
