#!/usr/bin/env python3
"""Issue #1984: all-model VRAM tables with up to five engine decode leaders."""
from __future__ import annotations

import copy
import re
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "tests"))

import update_trending as UT  # noqa: E402
import validate as V  # noqa: E402
import test_trending_for_your_card as T  # noqa: E402

_PASS = 0
_FAIL = 0


def check(name, condition, detail=""):
    global _PASS, _FAIL
    if condition:
        _PASS += 1
        print(f"  ok  {name}")
    else:
        _FAIL += 1
        print(f"  FAIL {name}" + (f"  [{detail}]" if detail else ""))


def comparison_store():
    s = T.store()
    s["engines"].update({
        "vLLM": {"backend": "CUDA", "url": "https://github.com/vllm-project/vllm"},
        "Strata": {"backend": "CUDA", "url": "https://github.com/Niko1221/Strata"},
        "DFlash2": {"backend": "CUDA", "url": "https://github.com/z-lab/dflash"},
        "Ollama": {"backend": "CUDA", "url": "https://github.com/ollama/ollama"},
    })
    six = T.model("six", "Six", [
        T.meas("llama.cpp", "10", "RTX 4090 24GB"),
        T.meas("llama.cpp", "20", "RTX 4090 24GB", post="https://lightbrd.com/a/status/11"),
        T.meas("SGLang", "30", "RTX 4090 24GB"),
        T.meas("SGLang", "999", "RTX 4090 24GB", quant="999 tok/s prefill"),
        T.meas("vLLM", "40", "RTX 4090 24GB"),
        T.meas("Strata", "50", "RTX 4090 24GB"),
        T.meas("DFlash2", "50", "RTX 4090 24GB"),
        T.meas("Ollama", "60", "RTX 4090 24GB"),
    ], weight_gb="8GB Q4_K_M")
    for e in six["engines"]:
        e["weight_gb"] = "8GB Q4_K_M"
    s["models"].append(six)
    s["models"] = UT.sort_models(s["models"], T.TODAY)
    return s


def test_engine_leaders():
    s = comparison_store()
    m = next(m for m in s["models"] if m["id"] == "six")
    all_leaders = UT.tier_engine_leaders(m, 24, s["engines"], limit=6)
    check("leaders: six distinct engines are available",
          len(all_leaders) == 6 and len({e["engine"] for e in all_leaders}) == 6, all_leaders)
    llama = next(e for e in all_leaders if e["engine"] == "llama.cpp")
    check("decode: the best row for an engine wins", llama["tps"] == "20", all_leaders)
    check("decode: prefill is never an engine leader", all(UT.is_decode_measurement(e) for e in all_leaders))
    leaders = UT.tier_engine_leaders(m, 24, s["engines"], limit=5)
    check("rank: the table is capped at five", len(leaders) == 5, leaders)
    values = [UT._tps_core(e["tps"]) for e in leaders]
    check("decode: leaders are distinct and descending",
          len({e["engine"] for e in leaders}) == 5 and values == sorted(values, reverse=True))
    check("decode: prefill t/s is absent", all(e["tps"] != "999" for e in leaders))
    check("decode: limit zero returns no entries",
          UT.tier_engine_leaders(m, 24, s["engines"], limit=0) == [])


def test_all_evidence_models_remain():
    s = comparison_store()
    reg = s["engines"]
    rows = UT.tier_comparison_rows(s["models"], 24, reg)
    expected_ids = {r[1]["id"] for r in UT.tier_rows(s["models"], 24, reg)}
    check("coverage: every model with 24 GB evidence is retained",
          {r[1]["id"] for r in rows} == expected_ids,
          ({r[1]["id"] for r in rows}, expected_ids))
    light = next(r for r in rows if r[1]["id"] == "light")
    check("coverage: weights-only model remains without a decode leader",
          light[2] is None and light[4] == [], light)
    values = [UT._tps_core(r[2].get("tps")) if r[2] else 0.0 for r in rows]
    check("order: models are ordered by best decode t/s descending",
          values == sorted(values, reverse=True), values)


def test_render_and_validate():
    s = comparison_store()
    text = T.rendered(s)
    block = T.tier_block(text, 24)
    six_line = next((ln for ln in block.split("\n") if "**Six**" in ln), "")
    check("render: Six has numbered engine entries", "1." in six_line and "5." in six_line, six_line[:300])
    check("decode: prefill is absent from the Six row", "999" not in six_line, six_line[:200])
    light_line = next((ln for ln in block.split("\n") if "**Light**" in ln), "")
    check("coverage: weights-only row is labelled",
          "weights-only" in light_line and "no decode ranking" in light_line, light_line[:300])
    real_readme = V.README
    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / "README.md"
        p.write_text(text)
        V.README = p
        try:
            V.FAILURES.clear()
            V.check_card_trending(s)
            check("validator: rendered comparison passes", V.FAILURES == [], V.FAILURES[:3])
        finally:
            V.README = real_readme
            V.FAILURES.clear()


def test_shipped_tree():
    store = UT.load_store()
    models = UT.sort_models(copy.deepcopy(store["models"]), UT.snapshot_as_of(store))
    V.FAILURES.clear()
    V.check_card_trending(store)
    check("real: shipped README passes the comparison validator", V.FAILURES == [], V.FAILURES[:3])
    V.FAILURES.clear()
    text = (ROOT / "README.md").read_text()
    sec = V._trending_card_section(text)
    for t in UT.CARD_TIERS_GB:
        expected = UT.tier_comparison_rows(models, t, store["engines"])
        block = sec.split(f"### Up to {t} GB", 1)[-1].split("### ", 1)[0]
        listed = re.findall(r"\[\*\*(.+?)\*\*\]", block)
        check(f"real: {t} GB contains exactly the derived models",
              listed == [r[1]["name"] for r in expected],
              (listed[:3], [r[1]["name"] for r in expected][:3]))


def main():
    test_engine_leaders()
    test_all_evidence_models_remain()
    test_render_and_validate()
    test_shipped_tree()
    print(f"\nPASSED {_PASS} | FAILED {_FAIL}")
    return 1 if _FAIL else 0


if __name__ == "__main__":
    raise SystemExit(main())
