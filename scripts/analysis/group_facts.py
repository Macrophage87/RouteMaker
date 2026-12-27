#!/usr/bin/env python3
"""Write the facts that override files' own groups state to one facts file (v0.53.0).

    python scripts/analysis/group_facts.py [--check]

The rebuild reads the facts a group was rated from in the override file itself (its `facts`), but
the server's nightly check (`core.rated_facts_live`) has only `fixtures/rated-facts/` in its
image, so it could not check those roads: the 33,336 ways re-rated on 2026-12-24 were compared
with nothing, or with another road's facts. This copies them there by adjustment id, for every
live or pending file of the override manifest. Run it after adding a file whose groups carry
`facts`; `--check` (tests/test_rated_facts_live.py) says whether the file is up to date.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "src"))

from pipeline import rated_facts  # noqa: E402
from routemaker import override_manifest  # noqa: E402

OVERRIDES = REPO / "fixtures" / "overrides"
OUT = REPO / "fixtures" / "rated-facts" / "override-groups.json"


def row_of(facts: dict) -> list:
    """`facts` in `SIDECAR_KEYS` order. A count of its own is its band; a fact the group leaves
    out is `UNSTATED`, so it is not compared."""
    facts = dict(facts)
    count = facts.get("count")
    if "count_band" not in facts and "count" in facts:
        facts["count_band"] = None if count is None else [count, count]
    return [facts.get(key, rated_facts.UNSTATED) for key in rated_facts.SIDECAR_KEYS]


def body() -> str:
    table: dict[str, int] = {}
    groups: dict[str, int] = {}
    for entry in override_manifest.read(OVERRIDES):
        if entry.state not in ("live", "pending"):
            continue
        document = json.loads((OVERRIDES / entry.file).read_text())
        for group in [*(document.get("groups") or []), *(document.get("rows") or [])]:
            facts = group.get("facts")
            if group.get("kind") != "stress" or not facts:
                continue
            row = json.dumps(row_of(facts), separators=(",", ":"))
            groups[group["value"]["adjustment_id"]] = table.setdefault(row, len(table))
    return (
        '{"version": 1, "keys": '
        + json.dumps(list(rated_facts.SIDECAR_KEYS))
        + ',\n"facts": [\n'
        + ",\n".join(table)
        + '\n],\n"groups": {\n'
        + ",\n".join(f'"{a}":{i}' for a, i in sorted(groups.items()))
        + "\n}}\n"
    )


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    text = body()
    if args.check:
        current = OUT.exists() and OUT.read_text() == text
        print("up to date" if current else f"out of date: run {Path(__file__).name}")
        return 0 if current else 1
    OUT.write_text(text)
    print(f"{OUT}: {OUT.stat().st_size // 1000} kB")
    return 0


if __name__ == "__main__":
    sys.exit(main())
