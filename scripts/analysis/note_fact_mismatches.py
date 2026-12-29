#!/usr/bin/env python3
"""The rated roads whose Why note disagrees with their facts, from a data export, for a re-rate.

    python3 scripts/analysis/note_fact_mismatches.py <routemaker-data.gpkg> --out mismatches.tsv

The 2026-12 look at Calvert St NW: the bridge was rated 3 on a note that said "2 lanes each
way", where the map has 2 lanes one way and 1 the other. This reads the download's `roads`
layer (`routemaker.open_data.ROAD_FIELDS`: `osm_way_id`, `lts`, `why`, `lanes`, `lanes_fewer`
where the export has it, `oneway`, `aadt`, `trail`), takes each way's first piece with a Why
note, and compares the lanes and count the note states with the way's (`pipeline.note_facts`,
as the nightly check does). Writes one line a mismatched way: `osm_way_id`, `lts`, `lanes`,
`lanes_fewer`, `oneway`, `aadt`, `mismatch`, `why`. Read only; stdlib only (the GeoPackage is
SQLite). Ends with the count.
"""

from __future__ import annotations

import argparse
import csv
import sqlite3
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "src"))

from pipeline import note_facts  # noqa: E402

COLUMNS = ("osm_way_id", "lts", "lanes", "lanes_fewer", "oneway", "aadt", "mismatch", "why")


def mismatches(gpkg: Path) -> list[dict]:
    """One dict a way whose note disagrees with its facts (`COLUMNS`), by way id."""
    db = sqlite3.connect(f"file:{gpkg}?mode=ro", uri=True)
    have = {row[1] for row in db.execute("PRAGMA table_info(roads)")}
    other = "lanes_fewer" if "lanes_fewer" in have else "NULL"
    rows = db.execute(
        f"SELECT osm_way_id, lts, why, lanes, {other}, oneway, aadt, trail FROM roads "
        "WHERE why IS NOT NULL AND why != '' ORDER BY osm_way_id, ordinal"
    )
    out: list[dict] = []
    seen: set[int] = set()
    for way, lts, why, lanes, lanes_fewer, oneway, aadt, trail in rows:
        if way in seen:
            continue
        seen.add(way)
        if trail:
            continue
        found = note_facts.disagreements(
            why,
            lanes=lanes,
            lanes_fewer=lanes_fewer,
            oneway=bool(oneway),
            count=aadt,
        )
        if found:
            out.append(
                {
                    "osm_way_id": way,
                    "lts": lts,
                    "lanes": lanes,
                    "lanes_fewer": lanes_fewer,
                    "oneway": bool(oneway),
                    "aadt": aadt,
                    "mismatch": "; ".join(found),
                    "why": " ".join(str(why).split()),
                }
            )
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("gpkg", type=Path, help="a data export's GeoPackage with the roads")
    parser.add_argument("--out", type=Path, required=True, help="the TSV to write")
    args = parser.parse_args(argv)
    found = mismatches(args.gpkg)
    with args.out.open("w", newline="") as handle:
        writer = csv.DictWriter(handle, COLUMNS, delimiter="\t", lineterminator="\n")
        writer.writeheader()
        writer.writerows(found)
    print(f"{len(found)} ways whose Why note disagrees with their facts -> {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
