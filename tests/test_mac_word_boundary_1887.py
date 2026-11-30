#!/usr/bin/env python3
"""Word-bounded Apple/Mac hardware keeps CPU-only machines in the CPU table (issue #1887).

Real-file guard (rule 6m): drives the REAL measurement_backend() over the REAL
shipped store (models.json + measurements.json + posts.json, flattened exactly
as load_store() flattens them) with the store's OWN engines registry. No
stand-ins and no monkeypatch: the two qwen3.6-35b-a3b rows whose hardware is
"CPU-only machine (no GPU)" must classify CPU, while all 164 genuine
Apple/Mac/MacBook rows stay Metal and the #1864/#1866/#1885 NVIDIA/AMD/chip
guards keep their priority.

Run:  python3 tests/test_mac_word_boundary_1887.py   or   make test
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

# Genuine literal-Apple hardware: word-bounded so "machine" cannot match.
_APPLE_RE = re.compile(r"\bapple\b|\bmac(?:book|os)?\b", re.I)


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


def hardware_of(e: dict) -> str:
    return " " + (e.get("hardware") or "") + " "


def test_cpu_only_machine_rows_are_cpu():
    """The two exact rows named in #1887, with their real engines."""
    s = real_store()
    reg = s.get("engines", {})
    rows = [(m["id"], e) for m in s["models"] for e in m.get("engines", [])
            if m["id"] == "qwen3.6-35b-a3b"
            and (e.get("hardware") or "") == "CPU-only machine (no GPU)"]
    check("real store has both qwen3.6-35b-a3b CPU-only-machine rows", len(rows) == 2, len(rows))
    check("their engines are llama.cpp and Ollama",
          sorted(e.get("engine") for _, e in rows) == ["Ollama", "llama.cpp"],
          [e.get("engine") for _, e in rows])
    wrong = [(mid, e.get("engine"), UT.measurement_backend(e, reg))
             for mid, e in rows if UT.measurement_backend(e, reg) != "CPU"]
    check('"CPU-only machine (no GPU)" rows classify CPU, not Metal', not wrong, wrong)


def test_genuine_apple_rows_stay_metal():
    """The word-bounded Apple/Mac vocabulary still catches every real Apple row."""
    s = real_store()
    reg = s.get("engines", {})
    # The old guard matched 166 rows on the raw "mac" substring; exactly 164
    # are genuine Apple/Mac/MacBook hardware and 2 are "machine" false hits.
    rows = [(m["id"], e) for m in s["models"] for e in m.get("engines", [])
            if "mac" in hardware_of(e).lower()]
    apple = [(mid, e) for mid, e in rows if _APPLE_RE.search(hardware_of(e))]
    check("all 164 genuine Apple/Mac rows still match the word-bounded check",
          len(apple) == 164, len(apple))
    wrong = [(mid, e.get("hardware"), UT.measurement_backend(e, reg))
             for mid, e in apple if UT.measurement_backend(e, reg) != "Metal"]
    check("every genuine Apple/Mac row classifies Metal", not wrong, wrong[:5])


def test_nvidia_amd_and_chip_precedence_is_unchanged():
    """The #1864/#1866/#1885 guards keep their existing priority."""
    s = real_store()
    reg = s.get("engines", {})
    dgx = [(m["id"], e) for m in s["models"] for e in m.get("engines", [])
           if any(k in hardware_of(e).lower() for k in ("dgx", "gb10"))]
    check("real store has NVIDIA DGX/GB10 rows", len(dgx) >= 1, len(dgx))
    wrong = [(mid, e.get("hardware"), UT.measurement_backend(e, reg))
             for mid, e in dgx if UT.measurement_backend(e, reg) != "CUDA"]
    check("all DGX/GB10 rows stay CUDA", not wrong, wrong[:5])

    check("a bare M4 chip plus an NVIDIA token stays CUDA",
          UT.measurement_backend({"engine": "TensorFold",
                                  "hardware": "M4 Pro + RTX 4090 24GB"}, reg) == "CUDA")
    check("a bare M5 chip on an AMD APU stays ROCm",
          UT.measurement_backend({"engine": "SGLang",
                                  "hardware": "Strix Halo 96GB (Bosgame M5)"}, reg) == "ROCm")
    check("a bare M4 chip on a Mac still wins over a single-backend engine",
          UT.measurement_backend({"engine": "SGLang",
                                  "hardware": "M4 Pro, 48GB unified memory (Mac)"}, reg) == "Metal")
    check("explicit CPU-only wording still wins over a chip and GPU tokens",
          UT.measurement_backend({"engine": "SGLang",
                                  "hardware": "M4 Pro, CPU only"}, reg) == "CPU")
    check("the ordinary word 'machine' alone never implies Apple hardware",
          not _APPLE_RE.search(" CPU-only machine (no GPU) "))


def main() -> int:
    print("Word-bounded Apple/Mac guard keeps CPU-only machines in CPU (issue #1887)")
    test_cpu_only_machine_rows_are_cpu()
    test_genuine_apple_rows_stay_metal()
    test_nvidia_amd_and_chip_precedence_is_unchanged()
    print(f"\nPASSED {_PASS} | FAILED {_FAIL}")
    return 1 if _FAIL else 0


if __name__ == "__main__":
    raise SystemExit(main())
