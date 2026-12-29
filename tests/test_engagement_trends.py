#!/usr/bin/env python3
"""Regression checks for the additive six-month engagement leaderboard (issue #1976)."""
from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import update_trending as ut  # noqa: E402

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


def main() -> int:
    planted = {
        "models": [
            {
                "id": "alpha",
                "name": "Alpha",
                "type": "LLM (dense)",
                "engagement": {"buzz_7d": 5},
                "engines": [
                    {"engine": "llama.cpp", "tps": "50", "date": "2026-11-01",
                     "likes": 10, "comments": 2, "views": 100},
                    {"engine": "vLLM", "tps": "90", "date": "2026-05-01",
                     "likes": 1000, "comments": 100, "views": 10000},
                ],
            },
            {
                "id": "beta",
                "name": "Beta",
                "type": "LLM (ternary)",
                "engagement": {"buzz_7d": 9},
                "engines": [
                    {"engine": "llama.cpp", "tps": "80", "date": "2026-11-10",
                     "likes": 5, "comments": 1, "views": 50},
                    {"engine": "vLLM", "tps": "60", "date": "2026-11-05",
                     "likes": 20, "comments": 5, "views": 200},
                ],
            },
        ]
    }
    today = datetime(2026, 11, 17, tzinfo=timezone.utc)
    aggregates = ut.build_trend_aggregates(planted, today)
    check("window ends at newest stored measurement", aggregates["window_end"] == "2026-11-10")
    check("window starts six calendar months earlier", aggregates["window_start"] == "2026-05-10")
    engagement = aggregates["engagement_trends"]
    check("one engagement leader per family", len(engagement) == 2)
    check("engagement ranks are sequential", [r["rank"] for r in engagement] == [1, 2])
    check("higher buzz family ranks first", engagement[0]["model_id"] == "beta")
    check("likes break the buzz tie", engagement[0]["date"] == "2026-11-05")
    check("lower-engagement family ranks second", engagement[1]["model_id"] == "alpha")
    beta_tps = next(r for r in aggregates["type_trends"] if r["model_id"] == "beta")
    check("t/s leader still ranks by measured t/s", beta_tps["date"] == "2026-11-10")
    check("out-of-window engagement cannot win", all(r["date"] >= aggregates["window_start"] for r in engagement))

    empty = ut.build_trend_aggregates({"models": []}, today)
    check("empty store has an empty engagement leaderboard", empty["engagement_trends"] == [])

    catalog = ut.load_store()
    as_of = datetime.strptime(catalog["generated_utc"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    real = ut.build_trend_aggregates(catalog, as_of)
    check("real catalog has engagement leaders", bool(real["engagement_trends"]))
    check("real engagement ranks are sequential",
          [r["rank"] for r in real["engagement_trends"]] == list(range(1, len(real["engagement_trends"]) + 1)))
    schema = json.loads((ROOT / "data" / "model_contract.json").read_text(encoding="utf-8"))
    check("schema allows engagement_trends", "engagement_trends" in schema["properties"])

    readme = ut.render_readme(catalog, as_of)
    check("README has the engagement section", "### Community-engagement leaders" in readme)
    check("README engagement table has the expected columns",
          "| Family | Model | Best engine | Likes | Comments | Buzz 7d | Best t/s | Date |" in readme)

    print(f"{'FAILED' if _FAIL else 'PASSED'} {_PASS} | FAILED {_FAIL}")
    return 1 if _FAIL else 0


if __name__ == "__main__":
    raise SystemExit(main())
