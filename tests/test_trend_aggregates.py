#!/usr/bin/env python3
"""Regression tests for the six-month model-family and engine t/s leaders (issue #1973)."""
from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import jsonschema  # noqa: E402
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
            "vLLM": {"backend": "CUDA", "note": "", "url": "https://github.com/vllm-project/vllm"},
            "MLX": {"backend": "Metal", "note": "", "url": "https://github.com/ml-explore/mlx"},
            "Ollama": {"backend": "CUDA / CPU / Metal", "note": "", "url": "https://github.com/ollama/ollama"},
        },
        "models": [
            {
                "id": "moe-a", "name": "MoE A", "type": "LLM (MoE)",
                "engagement": {"buzz_7d": 10, "posts_7d": 1},
                "engines": [
                    {"engine": "llama.cpp", "tps": "40", "date": "2026-11-01", "hardware": "RTX 4090", "quant": "Q4; 40 tok/s decode", "source_post": "https://example.test/a", "likes": 5, "comments": 2, "views": 100},
                    {"engine": "vLLM", "tps": "60", "date": "2026-11-02", "hardware": "RTX 4090", "quant": "Q4; 60 tok/s decode", "source_post": "https://example.test/b", "likes": 5, "comments": 2, "views": 100},
                    {"engine": "vLLM", "tps": "80", "date": "2026-01-01", "hardware": "RTX 4090", "quant": "Q4; 80 tok/s decode", "source_post": "https://example.test/old", "likes": 50, "comments": 20, "views": 1000},
                ],
            },
            {
                "id": "moe-b", "name": "MoE B", "type": "MoE LLM",
                "engagement": {"buzz_7d": 30, "posts_7d": 2},
                "engines": [
                    {"engine": "llama.cpp", "tps": "50", "date": "2026-11-03", "hardware": "RTX 5090", "quant": "Q4; 50 tok/s decode", "source_post": "https://example.test/c", "likes": 8, "comments": 4, "views": 200},
                    {"engine": "vLLM", "tps": "60", "date": "2026-11-04", "hardware": "RTX 5090", "quant": "Q4; 60 tok/s decode", "source_post": "https://example.test/d", "likes": 8, "comments": 4, "views": 200},
                ],
            },
            {
                "id": "llm-a", "name": "LLM A", "type": "LLM",
                "engagement": {"buzz_7d": 5, "posts_7d": 1},
                "engines": [
                    {"engine": "MLX", "tps": "30", "date": "2026-11-05", "hardware": "M4 Max", "quant": "Q4; 30 tok/s decode", "source_post": "https://example.test/e", "likes": 2, "comments": 1, "views": 50},
                ],
            },
            {
                "id": "unknown-a", "name": "Unknown A", "type": "Brand New Type",
                "engagement": {"buzz_7d": 1, "posts_7d": 1},
                "engines": [
                    {"engine": "Ollama", "tps": "20", "date": "2026-11-05", "hardware": "CPU", "quant": "Q4; 20 tok/s decode", "source_post": "https://example.test/f", "likes": 1, "comments": 0, "views": 10},
                ],
            },
        ],
    }


def main() -> int:
    print("six-month model-family and engine t/s leaders (issue #1973):")
    check("the aggregation seam exists", hasattr(U, "build_trend_aggregates"))
    if not hasattr(U, "build_trend_aggregates"):
        print(f"FAILED {_PASS} | FAILED {_FAIL + 1}")
        return 1

    check("six calendar months subtract across month boundaries",
          U.six_month_cutoff("2026-11-05") == "2026-05-05" and
          U.six_month_cutoff("2024-02-29") == "2023-08-29")

    store = planted_store()
    agg = U.build_trend_aggregates(store, datetime(2026, 12, 9, tzinfo=timezone.utc))
    check("window is anchored to the newest measurement date",
          agg["window_end"] == "2026-11-05" and agg["window_start"] == "2026-05-05", str(agg))
    families = {r["family"]: r for r in agg["type_trends"]}
    check("the MoE family leader is the highest in-window t/s, not the old 80 t/s row",
          families.get("moe", {}).get("model_id") == "moe-b" and families["moe"]["tps_core"] == 60, str(families.get("moe")))
    check("equal t/s uses buzz as the deterministic tie-breaker",
          families["moe"]["model"] == "MoE B" and families["moe"]["buzz_7d"] == 30, str(families.get("moe")))
    check("an unknown type label remains its own family",
          families.get("Brand New Type", {}).get("model_id") == "unknown-a", str(families))
    check("family rows are ranked by t/s descending with sequential ranks",
          [r["rank"] for r in agg["type_trends"]] == list(range(1, len(agg["type_trends"]) + 1)) and
          all(agg["type_trends"][i]["tps_core"] >= agg["type_trends"][i + 1]["tps_core"]
              for i in range(len(agg["type_trends"]) - 1)), str(agg["type_trends"]))

    engines = {r["engine"]: r for r in agg["engine_trends"]}
    check("the vLLM engine leader is MoE B at 60 t/s",
          engines.get("vLLM", {}).get("model_id") == "moe-b" and engines["vLLM"]["tps_core"] == 60, str(engines.get("vLLM")))
    check("engine rows are ranked by t/s descending",
          [r["tps_core"] for r in agg["engine_trends"]] == sorted((r["tps_core"] for r in agg["engine_trends"]), reverse=True), str(agg["engine_trends"]))
    check("out-of-window and future rows are excluded",
          all(agg["window_start"] <= r["date"] <= agg["window_end"]
              for r in agg["type_trends"] + agg["engine_trends"]), str(agg))
    check("leaders preserve likes, comments, views and source evidence",
          all((r["likes"], r["comments"], r["views"], r["source_post"]) for r in agg["type_trends"] + agg["engine_trends"]), str(agg))

    catalog = json.loads((ROOT / "data/models.json").read_text(encoding="utf-8"))
    measurements = json.loads((ROOT / "data/measurements.json").read_text(encoding="utf-8"))
    posts = json.loads((ROOT / "data/posts.json").read_text(encoding="utf-8"))
    flat = U.flatten_store(catalog, measurements, posts)
    as_of = U.parse_utc_stamp(catalog["generated_utc"])
    live = U.build_trend_aggregates(flat, as_of)
    check("the shipped store yields both leaderboards", live["type_trends"] and live["engine_trends"])
    check("live leader dates stay inside the window",
          all(live["window_start"] <= r["date"] <= live["window_end"]
              for r in live["type_trends"] + live["engine_trends"]), str(live))
    catalog["type_trends"] = live["type_trends"]
    catalog["engine_trends"] = live["engine_trends"]
    try:
        jsonschema.validate(catalog, json.loads((ROOT / "data/model_contract.json").read_text(encoding="utf-8")))
        schema_ok = True
    except Exception as exc:  # noqa: BLE001
        schema_ok = False
        print(f"  schema detail: {exc}")
    check("the augmented catalog conforms to the model contract", schema_ok)

    readme = U.render_readme(flat, as_of)
    check("README contains the six-month local decode leaderboard section",
          "6-month local decode t/s leaders by model family and engine" in readme and
          "Model-family leaders" in readme and "Inference-engine leaders" in readme)

    makefile = (ROOT / "Makefile").read_text(encoding="utf-8")
    check("the aggregate writer is exposed as a make target", "trend-aggregates:" in makefile)
    check("the render-only path does not require a store write", "--render-only" in (ROOT / "scripts/update_trending.py").read_text(encoding="utf-8"))

    print(f"{'FAILED' if _FAIL else 'PASSED'} {_PASS} | FAILED {_FAIL}")
    return 1 if _FAIL else 0


if __name__ == "__main__":
    raise SystemExit(main())
