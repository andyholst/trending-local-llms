#!/usr/bin/env python3
"""Offline data-store existence check (issue #1922).

The `live-smoke` job's former final step ran `make validate-fetch` — a REAL
Firecrawl->lightbrd network scrape (`--require-hits`) bound to an external
mirror. A mirror outage (issue #1919: HTTP 410 Gone on all 35 queries) reddened
every open PR and blocked `auto-merge` even though the change itself was green.

The owner directive (2026-12-10) replaced that step with an OFFLINE
file-existence check: no network call, no credential, no mirror, no
`--require-hits`. This script asserts the data-store artifacts the
refresh/fetch path ultimately validates are present and non-empty. It is pure
filesystem, so it can NEVER redden a PR because of an external service.

Exit 0 = every store file present and non-empty; exit 1 = one is missing or
empty (the step fails loudly, naming the file).
"""
from __future__ import annotations

import sys
from pathlib import Path

# The data store the refresh/fetch path validates. Issue #1922's recommended
# default (the directive said "the file" without naming it; the clarifying
# question timed out): the repo is a data index and these are its core
# artifacts — the models table, the per-engine measurements, the captured posts.
STORE_FILES = ("data/models.json", "data/measurements.json", "data/posts.json")


def main() -> int:
    root = Path(__file__).resolve().parent.parent
    missing: list[str] = []
    for rel in STORE_FILES:
        path = root / rel
        if not path.is_file():
            missing.append(f"{rel}: missing")
        elif path.stat().st_size == 0:
            missing.append(f"{rel}: empty")
    if missing:
        print("FAIL: data store incomplete", file=sys.stderr)
        for item in missing:
            print(f"  - {item}", file=sys.stderr)
        return 1
    print(f"ok: data store present ({len(STORE_FILES)} files, all non-empty)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
