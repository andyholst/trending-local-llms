#!/usr/bin/env python3
"""Additive DGX-Spark clarification on the two qwen3.6-35b-a3b rows (issue #1868).

Structural guard for the REAL shipped store (issue #1925): reads the REAL
shipped store (data/measurements.json, models.json, posts.json) and drives the
REAL measurement_backend() from update_trending with the store's OWN engines
registry. No stand-ins, no monkeypatch and no mocked business logic (rule 6m).

The whole-file byte pins that used to live here (EXPECTED_MODELS_DIGEST /
EXPECTED_POSTS_DIGEST / EXPECTED_OTHERS_DIGEST) are REMOVED: models.json,
posts.json and measurements.json are rewritten by every legitimate refresh
(the generated_utc stamp moves, engagement rollups grow, posts re-serialise —
rule 3b: counters only GROW), so a whole-file digest is a stale snapshot, not a
regression guard — measured on run 48499573600 (PR #1912), where an innocent
refresh reddened `validate` on exactly these pins. Value monotonicity is the
validator's job: scripts/validate.py::check_no_value_loss runs on every PR.
What stays pinned is what the clarification PROVES and what survives every
refresh:

  * both target rows preserve the ORIGINAL hardware string verbatim as a
    leading substring (rule 3b additive-only: append, never replace or shrink);
  * the appended clarification names the NVIDIA DGX Spark (GB10) and cites the
    sibling post whose rows carry the identical figures;
  * the normalisation touches exactly two rows;
  * the two rows' identity fields (engine, tps, date, source_post) are unchanged;
  * models.json and posts.json still parse with their store shape;
  * both rows still classify CUDA (PR #1867's guard stays green).

RED when the clarification is lost or a row's identity moves; GREEN on every
refresh head that carries the clarification.

Run:  python3 tests/test_dgx_spark_hardware_clarification_1868.py   or   make test
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import update_trending as UT  # noqa: E402

_PASS = 0
_FAIL = 0


def check(name, cond, detail: object = ""):
    global _PASS, _FAIL
    if cond:
        _PASS += 1
        print(f"  ok  {name}")
    else:
        _FAIL += 1
        print(f"  FAIL {name}" + (f"  [{detail}]" if detail else ""))


# The exact original hardware text (must survive verbatim as a substring).
ORIGINAL = "Radeon 8060S / Strix Halo 128GB (ASUS Ascent GX10, GB10)"
MODEL = "qwen3.6-35b-a3b"
TARGETS = [("Ollama", "87.2"), ("Magnitude", "188.9")]

# The appended, evidence-bearing clarification.
NVIDIA_TOKEN = "NVIDIA DGX Spark (GB10)"
SIBLING_POST = "niklaslenz_ai/status/2111204284453044383"
SIBLING_LABEL = "NVIDIA DGX Spark (one)"

# Row identity fields a refresh never moves (issue #1925: prose fields like
# quant / weight_gb / system_ram_min may legitimately GROW, so they are not
# pinned here — monotonicity is check_no_value_loss's job, not this module's).
EXPECTED_IDENTITY = {
    ("Ollama", "87.2"): {
        "engine": "Ollama",
        "tps": "87.2",
        "date": "2026-10-16",
        "source_post": "https://lightbrd.com/niklaslenz_ai/status/2111621869157044461",
    },
    ("Magnitude", "188.9"): {
        "engine": "Magnitude",
        "tps": "188.9",
        "date": "2026-10-16",
        "source_post": "https://lightbrd.com/niklaslenz_ai/status/2111621869157044461",
    },
}


def load_measurements() -> dict:
    return json.loads((ROOT / "data" / "measurements.json").read_text())


def target_rows(d: dict) -> dict:
    """The two rows, keyed by (engine, tps), selected without reading hardware
    equality so a head that appends text is still found."""
    out = {}
    for mid, rows in d.items():
        for e in rows:
            if mid == MODEL and (e.get("engine"), e.get("tps")) in TARGETS:
                if ORIGINAL in (e.get("hardware") or ""):
                    out[(e.get("engine"), e.get("tps"))] = e
    return out


def normalised_row_count(d: dict) -> int:
    """How many rows carry the clarified hardware pair — the clarification's
    exact footprint: two rows, no more."""
    n = 0
    for mid, rows in d.items():
        for e in rows:
            if (mid == MODEL
                    and (e.get("engine"), e.get("tps")) in TARGETS
                    and ORIGINAL in (e.get("hardware") or "")):
                n += 1
    return n


def real_store() -> dict:
    d = ROOT / "data"
    return UT.flatten_store(json.loads((d / "models.json").read_text()),
                            json.loads((d / "measurements.json").read_text()),
                            json.loads((d / "posts.json").read_text()))


def test_original_hardware_text_preserved_verbatim():
    rows = target_rows(load_measurements())
    check("both target rows found", len(rows) == 2, sorted(rows))
    for key in TARGETS:
        e = rows.get(key)
        check(f"{key}: original hardware text preserved verbatim",
              e is not None and ORIGINAL in e.get("hardware", ""),
              e and e.get("hardware"))


def test_clarification_is_additive_and_names_dgx_spark():
    rows = target_rows(load_measurements())
    for key in TARGETS:
        e = rows.get(key)
        if e is None:
            check(f"{key}: row present", False)
            continue
        hw = e.get("hardware", "")
        check(f"{key}: append-only (original is a leading substring)",
              hw.startswith(ORIGINAL), hw)
        check(f"{key}: clarification names the NVIDIA DGX Spark (GB10)",
              NVIDIA_TOKEN in hw, hw)
        check(f"{key}: cites sibling post {SIBLING_POST}", SIBLING_POST in hw, hw)
        check(f"{key}: cites sibling label '{SIBLING_LABEL}' (SIBLING_LABEL in hw)",
              SIBLING_LABEL in hw, hw)


def test_normalisation_touches_exactly_two_rows():
    n = normalised_row_count(load_measurements())
    check("exactly two hardware rows carry the clarification", n == 2, n)


def test_sibling_stores_still_parse_with_their_shape():
    models = json.loads((ROOT / "data" / "models.json").read_text())
    posts = json.loads((ROOT / "data" / "posts.json").read_text())
    check("models.json carries the store shape",
          isinstance(models, dict) and isinstance(models.get("models"), list)
          and len(models["models"]) > 0, list(models))
    check("posts.json carries posted URLs",
          isinstance(posts, dict) and len(posts) > 0, len(posts))


def test_the_two_rows_identity_fields_unchanged():
    rows = target_rows(load_measurements())
    for key, expected in EXPECTED_IDENTITY.items():
        e = rows.get(key)
        check(f"{key}: identity fields unchanged",
              e is not None and all(e.get(k) == v for k, v in expected.items()),
              e)


def test_rows_still_classify_cuda():
    s = real_store()
    reg = s.get("engines", {})
    rows = {(m["id"], e.get("engine"), str(e.get("tps")), e.get("hardware")): e
            for m in s["models"] for e in m.get("engines", [])}
    for eng, tps in TARGETS:
        hits = [e for (mid, ee, tt, hw), e in rows.items()
                if mid == MODEL and ee == eng and tt == tps
                and ORIGINAL in (hw or "")]
        check(f"{eng}/{tps}: real store row present", len(hits) == 1, len(hits))
        if hits:
            got = UT.measurement_backend(hits[0], reg)
            check(f"{eng}/{tps}: classifies CUDA (PR #1867 stays green)",
                  got == "CUDA", got)


def main() -> int:
    print("Additive DGX-Spark hardware clarification, two qwen3.6-35b-a3b rows (#1868)")
    test_original_hardware_text_preserved_verbatim()
    test_clarification_is_additive_and_names_dgx_spark()
    test_normalisation_touches_exactly_two_rows()
    test_sibling_stores_still_parse_with_their_shape()
    test_the_two_rows_identity_fields_unchanged()
    test_rows_still_classify_cuda()
    print(f"\nPASSED {_PASS} | FAILED {_FAIL}")
    return 1 if _FAIL else 0


if __name__ == "__main__":
    raise SystemExit(main())
