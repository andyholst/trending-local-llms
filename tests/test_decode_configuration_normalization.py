#!/usr/bin/env python3
"""Decode configuration normalization and quant-aware measurement identity."""
from __future__ import annotations

import json
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import update_trending as UT  # noqa: E402

_PASS = 0
_FAIL = 0


def check(name, cond, detail=""):
    global _PASS, _FAIL
    if cond:
        _PASS += 1
        print(f"  ok  {name}")
    else:
        _FAIL += 1
        print(f"  FAIL {name}" + (f"  [{detail}]" if detail else ""))


def row(tps, source, hardware="RTX 5090 32GB", quant="IQ2_XS"):
    return {"engine": "Strata", "tps": tps, "hardware": hardware,
            "quant": quant, "date": "2026-10-27", "source_post": source}


def test_dextune_configurations():
    post = "https://lightbrd.com/dextune/status/2115088131636842866"
    rows = [row(t, post, "Two RTX 5090 (48GB)", "Strata DualGPU")
            for t in ("29", "143", "161")]
    out = UT.normalize_measurement_rows(rows)
    check("dextune: three configurations preserved", len(out) == 3, len(out))
    check("dextune: all are explicit decode", all(UT.is_decode_measurement(r) for r in out))
    check("dextune: IQ2_XS is stated", all("IQ2_XS" in r["quant"] for r in out))


def test_aggregate_and_median_are_split():
    post = "https://lightbrd.com/Oluwaphilemon1/status/2119271363995201817"
    original = row("141.3", post, "NVIDIA RTX 5070 12GB", "IQ3_XXS; aggregate decode")
    out = UT.normalize_measurement_rows([original])
    check("aggregate post splits into two rows", len(out) == 2, len(out))
    aggregate = next((e for e in out if e["tps"] == "141.3"), None)
    median = next((e for e in out if e["tps"] == "118.7"), None)
    check("aggregate remains excluded", aggregate is not None and not UT.is_decode_measurement(aggregate))
    check("median short-chat decode is ranked", median is not None and UT.is_decode_measurement(median))


def test_reported_value_is_not_inflated():
    post = "https://lightbrd.com/UnrealRafael/status/2115587389665992903"
    out = UT.normalize_measurement_rows([row("140", post, "single RTX 5090 32GB", "IQ3_S")])
    check("UnrealRafael reported value stays 125", len(out) == 1 and out[0]["tps"] == "125", out[0].get("tps"))
    check("UnrealRafael decode is explicit", UT.is_decode_measurement(out[0]))


def test_brian_configurations_preserved():
    post = "https://lightbrd.com/BrianRoemmele/status/2107164411362484382"
    rows = [row("94", post, "RTX 5070 12GB", "Q2 (2-bit-class)"),
            row("124", post, "RTX 4090 24GB", "IQ2_XS"),
            row("60", post, "RX 9070 XT 16GB", "ROCm")]
    out = UT.merge_engines([], rows)
    check("Brian post keeps 94/124/60 configurations", len(out) == 3,
          [(r["tps"], r["hardware"]) for r in out])
    check("Brian decode rows are explicit", all(UT.is_decode_measurement(e) for e in out))


def test_different_quants_across_posts_stay_distinct():
    rows = [row("100", "https://lightbrd.com/a/status/1", quant="IQ2_XS"),
            row("94", "https://lightbrd.com/B/status/2", quant="IQ3_S")]
    out = UT.merge_engines([], rows)
    check("different quants across posts stay distinct", len(out) == 2, len(out))


def test_polystrata_source_capture():
    raw = json.loads((ROOT / "data/raw/mixed-20261230-polystrata.json").read_text())
    engines = raw["models"][0]["engines"]
    check("PolyStrata capture has four decode rows", len(engines) == 4, len(engines))
    rx = next((e for e in engines if e["tps"] == "85.6"), None)
    check("RX9070 report uses the verified docs/bench-results path",
          rx is not None and "/docs/bench-results/" in rx["source_post"])
    check("RX9070 row keeps median decode and UD-IQ4_XS",
          rx is not None and "85.6 tok/s median decode" in rx["quant"] and "UD-IQ4_XS" in rx["quant"])
    m5 = next((e for e in engines if e["tps"] == "157.6"), None)
    check("M5 157.6 is 64-token generation with q8_0 KV",
          m5 is not None and "64-token generation" in m5["quant"] and "--kv q8_0" in m5["quant"])


def main():
    test_dextune_configurations()
    test_aggregate_and_median_are_split()
    test_reported_value_is_not_inflated()
    test_brian_configurations_preserved()
    test_different_quants_across_posts_stay_distinct()
    test_polystrata_source_capture()
    print(f"\nPASSED {_PASS} | FAILED {_FAIL}")

    return 1 if _FAIL else 0


if __name__ == "__main__":
    raise SystemExit(main())
