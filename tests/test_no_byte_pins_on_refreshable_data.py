#!/usr/bin/env python3
"""No test may byte-pin a refreshable data store (issue #1925).

data/models.json, data/posts.json and data/measurements.json are rewritten by
every legitimate refresh: the generated_utc stamp moves, engagement rollups
grow, posts re-serialise (rule 3b: counters only GROW). A test that hashes the
WHOLE file — `hashlib.sha256((ROOT / "data" / <file>).read_bytes())` — or pins
an `EXPECTED_*DIGEST` 64-hex constant is a stale snapshot, not a regression
guard: measured on run 48499573600 (PR #1912), where an innocent refresh
reddened `validate` on exactly those pins and blocked auto-merge for a day.
Value monotonicity belongs to scripts/validate.py::check_no_value_loss, which
runs on every PR; this module refuses the byte-pin SHAPE inside tests/ so the
class cannot come back.

Scan is AST-based: a string constant holding the old defect text (the fixture
below) is NOT a call node, so this module never flags itself.

Run:  python3 tests/test_no_byte_pins_on_refreshable_data.py   or   make test
"""
from __future__ import annotations

import ast
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TESTS = ROOT / "tests"

REFRESHABLE = ("models.json", "posts.json", "measurements.json")
DIGEST_CONST = re.compile(r"^EXPECTED_[A-Z0-9_]*DIGEST$")
HEX64 = re.compile(r"^[0-9a-f]{64}$")

_PASS = 0
_FAIL = 0

# The exact defect shape measured on PR #1912 / run 48499573600 — held as a
# STRING fixture, never as live code (rule 6m: the real scan runs on real files).
BAD_SHAPE = '''
import hashlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EXPECTED_MODELS_DIGEST = "7da82a5ab704e8b9437b75fd3ff562ed95a4a05b32d7f75378db37f9ad8063ac"


def digest():
    return hashlib.sha256((ROOT / "data" / "models.json").read_bytes()).hexdigest()
'''

# A structural guard's shape: hashing an in-memory normalised clone is fine.
GOOD_SHAPE = '''
import hashlib
import json


def clone_digest(clone):
    blob = json.dumps(clone, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(blob).hexdigest()
'''


def check(name, cond, detail: object = ""):
    global _PASS, _FAIL
    if cond:
        _PASS += 1
        print(f"  ok  {name}")
    else:
        _FAIL += 1
        print(f"  FAIL {name}" + (f"  [{detail}]" if detail else ""))


def scan_source(text: str) -> list[str]:
    """Return one problem string per byte-pin shape found in `text`."""
    problems: list[str] = []
    tree = ast.parse(text)
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign):
            for t in node.targets:
                if isinstance(t, ast.Name) and DIGEST_CONST.match(t.id):
                    v = node.value
                    if (isinstance(v, ast.Constant) and isinstance(v.value, str)
                            and HEX64.match(v.value)):
                        problems.append(
                            f"line {node.lineno}: {t.id} pins a 64-hex digest "
                            f"constant of a refreshable store")
        if isinstance(node, ast.Call):
            fname = node.func.attr if isinstance(node.func, ast.Attribute) else None
            if fname == "sha256" and node.args:
                consts = [c.value for c in ast.walk(node.args[0])
                          if isinstance(c, ast.Constant) and isinstance(c.value, str)]
                if any(c == "data" or c in REFRESHABLE for c in consts):
                    problems.append(
                        f"line {node.lineno}: sha256() hashes bytes read from "
                        f"the data store (models.json/posts.json/measurements.json)")
    return problems


def scan_shipped_tests() -> list[tuple[str, list[str]]]:
    """Scan every shipped tests/test_*.py module; return (name, problems)."""
    out = []
    for p in sorted(TESTS.glob("test_*.py")):
        out.append((p.name, scan_source(p.read_text())))
    return out


def test_the_shipped_defect_shape_is_refused():
    problems = scan_source(BAD_SHAPE)
    check("the defect shape yields problems", len(problems) >= 2, problems)
    check("the digest constant is named",
          any("EXPECTED_MODELS_DIGEST" in p for p in problems), problems)
    check("the data-store hash is named",
          any("data store" in p for p in problems), problems)


def test_structural_hashing_is_green():
    problems = scan_source(GOOD_SHAPE)
    check("an in-memory clone digest is not a defect", problems == [], problems)


def test_no_shipped_test_pins_a_refreshable_store():
    scanned = scan_shipped_tests()
    check("every shipped test module scanned", len(scanned) > 0, len(scanned))
    check("the #1868 module is among them (scan is not vacuous)",
          any(name == "test_dgx_spark_hardware_clarification_1868.py"
              for name, _ in scanned), [n for n, _ in scanned])
    bad = [(name, ps) for name, ps in scanned if ps]
    check("no shipped test byte-pins models.json/posts.json/measurements.json",
          not bad, bad)


def main() -> int:
    print("No test byte-pins a refreshable data store (#1925)")
    test_the_shipped_defect_shape_is_refused()
    test_structural_hashing_is_green()
    test_no_shipped_test_pins_a_refreshable_store()
    print(f"\nPASSED {_PASS} | FAILED {_FAIL}")
    return 1 if _FAIL else 0


if __name__ == "__main__":
    raise SystemExit(main())
