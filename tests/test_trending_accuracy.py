#!/usr/bin/env python3
"""Regression tests for snapshot-correct, decode-only trending leaders (issue #1978)."""
from __future__ import annotations

import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import update_trending as U  # noqa: E402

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


def planted_store():
    return {
        "generated_utc": "2026-12-09T12:00:00Z",
        "engines": {
            "llama.cpp": {"backend": "CUDA", "note": "", "url": "https://github.com/ggml-org/llama.cpp"},
            "DFlash2": {"backend": "CUDA", "note": "", "url": "https://github.com/z-lab/dflash"},
            "SGLang": {"backend": "CUDA", "note": "", "url": "https://github.com/sgl-project/sglang"},
        },
        "models": [
            {
                "id": "model-a", "name": "Model A", "type": "LLM",
                "last_seen": "2026-11-17",
                "engagement": {"seen_posts": [{"url": "https://example.test/a/status/1", "date": "2026-11-17", "likes": 10}]},
                "engines": [
                    {"engine": "SGLang", "tps": "10000", "date": "2026-11-17", "hardware": "8x H100 80GB", "quant": "aggregate across 512 concurrent requests; decode mentioned", "source_post": "https://example.test/raw"},
                    {"engine": "llama.cpp", "tps": "5000", "date": "2026-11-16", "hardware": "RTX 4090 24GB", "quant": "COLD PREFILL prompt processing; decode improved 2%", "source_post": "https://example.test/prefill"},
                    {"engine": "llama.cpp", "tps": "100", "date": "2026-11-15", "hardware": "RTX 4090 24GB", "quant": "100 tok/s decode", "source_post": "https://example.test/decode"},
                    {"engine": "DFlash2", "tps": "200", "date": "2026-11-14", "hardware": "RTX 4090 24GB", "quant": "DFlash2 speculative decoding; 200 tok/s decode", "source_post": "https://example.test/spec"},
                ],
            },
            {
                "id": "model-b", "name": "Model B", "type": "LLM",
                "last_seen": "2026-11-17",
                "engagement": {"seen_posts": [{"url": "https://example.test/b/status/1", "date": "2026-11-17", "likes": 10}]},
                "engines": [
                    {"engine": "llama.cpp", "tps": "250", "date": "2026-11-13", "hardware": "RTX 4090 24GB", "quant": "250 tok/s decode", "source_post": "https://example.test/b-decode"},
                ],
            },
        ],
    }


def main() -> int:
    print("snapshot-correct decode-only trending leaders (issue #1978):")
    store = planted_store()
    check("decode classifier accepts an explicit decode number",
          U.is_decode_measurement(store["models"][0]["engines"][2]))
    check("decode classifier accepts speculative decoding",
          U.is_decode_measurement(store["models"][0]["engines"][3]))
    check("decode classifier rejects prefill even when decode is mentioned",
          not U.is_decode_measurement(store["models"][0]["engines"][1]))
    check("decode classifier rejects aggregate/concurrent and datacenter figures",
          not U.is_decode_measurement(store["models"][0]["engines"][0]))
    check("decode classifier rejects negated speculative decoding",
          not U.is_decode_measurement({"tps": "106", "hardware": "RTX 5080", "quant": "batch 1, no speculative decoding"}))
    check("decode classifier rejects a decode mention without a matching decode number",
          not U.is_decode_measurement({"tps": "124", "hardware": "M5 Pro", "quant": "prompt/decode recipe"}))
    check("decode classifier accepts an explicit t/s decode range",
          U.is_decode_measurement({"tps": "35.5-43.7", "hardware": "RTX 3060",
                                   "quant": "35.5-43.7 t/s decode; prompt processing 1150"}))
    check("decode classifier accepts slash-separated workload decode figures",
          U.is_decode_measurement({"tps": "104/83.9/82.9", "hardware": "RTX 4090", "quant": "104/83.9/82.9 t/s decode"}))

    snapshot = U.snapshot_as_of(store)
    check("ranking snapshot uses newest stored data date, not generated_utc",
          snapshot.date().isoformat() == "2026-11-17", str(snapshot))

    agg = U.build_trend_aggregates(store, datetime(2026, 12, 9, tzinfo=timezone.utc))
    rows = agg["type_trends"] + agg["engine_trends"]
    check("aggregate leaders exclude prefill and datacenter/aggregate rows",
          rows and all(r["tps_core"] not in (5000, 10000) for r in rows), str(rows))
    check("aggregate leaders name the supporting decode engine",
          any(r["engine"] == "DFlash2" and r["tps_core"] == 200 for r in rows), str(rows))

    # Keep the sort fixture's engagement identical: measurement source posts are
    # cleared so the local-decode tie-breaker is the thing being tested.
    for m in store["models"]:
        for e in m["engines"]:
            e["source_post"] = ""
    ordered = U.sort_models(store["models"], snapshot)
    check("sorting uses local decode t/s rather than raw datacenter peak",
          ordered[0]["name"] == "Model B", [m["name"] for m in ordered])
    check("trend cell displays the decode measurement, not raw prefill",
          "250 t/s" in U.trend_cell(ordered[0]), U.trend_cell(ordered[0]))

    readme = U.render_readme(store, datetime(2026, 12, 9, tzinfo=timezone.utc))
    check("README labels the ranking snapshot date",
          "Ranking snapshot: 2026-11-17" in readme)
    check("README contains the local decode leaderboard section",
          "6-month local decode t/s leaders by model family and engine" in readme)

    live = U.load_store()
    live_snapshot = U.snapshot_as_of(live)
    check("shipped store snapshot is 2026-12-30 after the PolyStrata capture",
          live_snapshot.date().isoformat() == "2026-12-30", str(live_snapshot))
    live_agg = U.build_trend_aggregates(live, live_snapshot)
    live_rows = live_agg["type_trends"] + live_agg["engine_trends"]
    check("shipped leaders exclude the 28340 aggregate and 21000 vendor-ceiling rows",
          live_rows and all(r["tps_core"] not in (28340, 21000) for r in live_rows), str(live_rows[:5]))
    check("shipped engine leaders include MLX-fast Bonsai 2 at 959.6 decode t/s",
          any(r["engine"] == "MLX-fast (Bonsai 2)" and r["tps_core"] == 959.6 for r in live_rows),
          str(live_agg["engine_trends"][:3]))

    print(f"{'FAILED' if _FAIL else 'PASSED'} {_PASS} | FAILED {_FAIL}")
    return 1 if _FAIL else 0


if __name__ == "__main__":
    raise SystemExit(main())
