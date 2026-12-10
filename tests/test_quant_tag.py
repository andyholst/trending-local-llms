#!/usr/bin/env python3
"""The canonical quant-tag derivation + coverage audit (issue #1901).

The owner directive of 2026-12-10 asks for models split into quant-level entries
with per-engine t/s/RAM/VRAM. The first honest step is making the quant
dimension canonical: the store's `quant` field is free-text prose (583 distinct
strings over 611 measurement rows — sentences, not tags), so a quant is invisible
to queries and two quants of one model cannot be joined, filtered or ranked.

This module pins the two artifacts that do it:

- `scripts/update_trending.py::canonical_quant_tag` — derives a canonical
  quant-family token from the LEADING known token of the post's own prose
  (``Q4_K_M``, ``IQ2_XXS``, ``2-bit``, ``ternary``, ``W4A16``, …). Ambiguous
  prose (a weight/context/model name leading, no known quant token first) yields
  ``None`` — an honest "unextracted", never a misattributed tag (rule 2: never
  invent). Deterministic: same prose → same tag.
- `scripts/validate.py::check_quant_tag_coverage` — REPORT ONLY, registered in
  the `data` stage, so every `make validate` re-runs it (rules 6d/6m wiring is
  proven by `tests/test_validate.py::test_every_check_is_wired_to_a_stage_and_a_makefile_target`).
  It derives the tag on the fly (never stores it — `split_store` rewrites
  measurements.json on every write, so a persisted derived field must ride the
  write path, a separate reviewed change) and reports coverage.

It is RED on the base revision (neither symbol exists there — the module fails
cleanly on the hasattr guards) and GREEN on this change. `scripts/run_tests.sh`
globs it into `make test`.
"""
from __future__ import annotations

import contextlib
import io
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import update_trending as UT  # noqa: E402
import validate as V  # noqa: E402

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


# (quant prose, expected canonical tag). The leading-token rule: a known quant
# token at the start canonicalizes; a weight/context/model name at the start is
# None (honest, never guessed). Every case traces to the store's own prose.
CASES = [
    ("Q4_K_M + Flash Attention + Q8_0 KV cache + MTP", "Q4_K_M"),
    ("Q8_0", "Q8_0"),
    ("IQ2_XXS 2.00 bpw", "IQ2_XXS"),
    ("UD-Q3_K_XL", "Q3_K_XL"),          # UD- grouped with the base token
    ("4-bit", "4-bit"),
    ("~2.4-bit (Mirai S)", "2.4-bit"),
    ("2-bit GGUF via PS5LM", "2-bit"),
    ("1-bit Bonsai 27B (3.9 GB, 1.125 effective bpw)", "1-bit"),
    ("ternary weights", "ternary"),
    ("W4A16", "W4A16"),
    ("FP16", "FP16"),
    ("BF16", "BF16"),
    ("EXL3 4.0 bpw", "EXL3"),
    # None cases — leading token is NOT a known quant (never misattributed):
    ("131K context", None),
    ("1432 MB peak RAM", None),
    ("0.43GB ternary (Qwen3.5 base, -1/0/+1 weights)", None),
    ("MiaAI_lab's one-click kit, EXL3 4.0 bpw with MTP", None),
    ("Qwen 3.5 35B served through LM Studio anthropic endpoint", None),
    ("125B MoE (about 6B active per token)", None),
    ("", None),
    (None, None),
]


def test_canonical_quant_tag_exists_and_is_conservative():
    check("canonical_quant_tag exists on update_trending", hasattr(UT, "canonical_quant_tag"),
          "missing on the base revision")
    if not hasattr(UT, "canonical_quant_tag"):
        return
    for prose, expected in CASES:
        got = UT.canonical_quant_tag(prose)
        check(f"tag({str(prose)[:34]!r}) == {expected!r}", got == expected, f"got {got!r}")
    # determinism: same prose → same tag, twice
    p = "Q4_K_M + Flash Attention"
    check("canonical_quant_tag is deterministic", UT.canonical_quant_tag(p) == UT.canonical_quant_tag(p))


def test_coverage_check_exists_and_is_report_only():
    check("check_quant_tag_coverage exists on validate", hasattr(V, "check_quant_tag_coverage"),
          "missing on the base revision")
    if not hasattr(V, "check_quant_tag_coverage"):
        return
    before = len(V.FAILURES)
    store = {"models": [{"id": "m", "engines": [{"quant": "Q4_K_M"}, {"quant": "131K context"}]}]}
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        V.check_quant_tag_coverage(store)
    check("coverage check is report-only — FAILURES untouched", len(V.FAILURES) == before)
    check("coverage check counts the tagged row", "1 of 2 measurement rows" in out.getvalue(),
          out.getvalue())


def test_coverage_check_matches_an_independent_count_on_the_real_store():
    """The audit's numbers equal the count computed by iterating the store
    directly with canonical_quant_tag (wiring proof, not a hardcoded figure)."""
    if not (hasattr(V, "check_quant_tag_coverage") and hasattr(UT, "canonical_quant_tag")):
        check("coverage check on the real store", False, "symbols missing on the base revision")
        return
    store = UT.load_store()
    rows = tagged = 0
    for m in store.get("models", []):
        for e in m.get("engines", []):
            rows += 1
            if UT.canonical_quant_tag(e.get("quant")):
                tagged += 1
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        V.check_quant_tag_coverage(store)
    txt = out.getvalue()
    check("coverage check reports the independent row count", f"{tagged} of {rows} measurement rows" in txt,
          f"expected {tagged} of {rows}; got: {txt[-160:]}")
    check("coverage check never fails the build", not any("quant-tag" in f for f in V.FAILURES),
          str(V.FAILURES))


def main() -> int:
    print("canonical quant-tag derivation + coverage audit (issue #1901)")
    test_canonical_quant_tag_exists_and_is_conservative()
    test_coverage_check_exists_and_is_report_only()
    test_coverage_check_matches_an_independent_count_on_the_real_store()
    print(f"\nPASSED {_PASS} | FAILED {_FAIL}")
    return 1 if _FAIL else 0


if __name__ == "__main__":
    raise SystemExit(main())
