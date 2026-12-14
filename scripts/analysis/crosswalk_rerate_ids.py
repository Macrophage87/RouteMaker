#!/usr/bin/env python3
"""The junctions to re-rate under the lean brief's crosswalk bullet (2026-12-14, #1715).

    python3 scripts/analysis/crosswalk_rerate_ids.py \\
        [--ratings ~/routemaker-exports/junctions-run/junctions-stress-delay.csv.gz] \\
        [--export ~/routemaker-exports/junctions-run/junctions-all-20261114.jsonl.gz] \\
        [--out ~/routemaker-exports/junctions-run/crosswalk-rerate/] [--controls "crosswalk only"]

The 2026-11-19 run read a marked crosswalk as if it stopped traffic: Fairfax Rd x Wilson Ln,
Bethesda, came out cross 1.5 with Wilson Ln at LTS 3. The brief now says a crosswalk is not a
stop (docs/stress/briefs/JUNCTION-BRIEF-LEAN.md, "Things that fool raters"). This lists the rated
junctions it can move:

- `control_tagged` is "crosswalk only" (junctions-run-FILE-FORMAT.md: signal, stop, yield,
  crosswalk only, none; the tag, not a rater judgment);
- its `cross` or `left` stress is below `CALM` (a crossing already rated 2.5 or more was not
  read as a stop);
- the road crossed, the busiest road there (the brief's `cross`: "straight across the busiest
  road"), is at level `BUSY` or more: the highest arm `level` in the export, which the ratings
  CSV does not carry.

Stop, yield and none stay out by default: their raters were given no crosswalk as the control,
so the bullet does not change what they read (a stop or yield sign faces the rider, and none is
the plain gap search the brief already starts from). `--controls` widens the list when wanted.

Writes `ids.tsv` (`junction` first, for `manage.py junction_rerate_items --ids`, with the
control, names, the two stresses and the level crossed, for reading) and `ids.txt` (one id a
line, for `junction_rerate_input.py --ids`). Read only; stdlib only. Ends with a PASSED or
FAILED line.
"""

from __future__ import annotations

import argparse
import csv
import gzip
import json
import math
import sys
from pathlib import Path

RUN = Path("~/routemaker-exports/junctions-run").expanduser()
# A cross or left rated below this may have been read as a stopped crossing; 2.5 and up was not
# (the owner's selection, 2026-12-14).
CALM = 2.5
# The road crossed at this level or more: LTS 3 traffic does not stop for a crosswalk.
BUSY = 3.0
NEEDED = ("junction", "control_tagged", "names", "movement", "stress")


def number(value) -> float | None:
    """A level or stress as the run wrote it: a number, a string, "Avoid" (5) or blank."""
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, str):
        value = value.strip().split(" ")[0]
        if value.lower() == "avoid":
            return 5.0
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    return out if math.isfinite(out) else None


def opener(path: Path):
    return (
        gzip.open(path, "rt", encoding="utf-8", newline="")
        if path.suffix == ".gz"
        else open(path, encoding="utf-8", newline="")
    )


def candidates(ratings: Path, controls: set[str]) -> dict[str, dict]:
    """{junction: its control, names and cross/left stress} for those with a calm cross or left."""
    found: dict[str, dict] = {}
    with opener(ratings) as lines:
        reader = csv.DictReader(lines)
        missing = [c for c in NEEDED if c not in (reader.fieldnames or [])]
        if missing:
            raise ValueError(f"{ratings} has no column {', '.join(missing)}")
        for row in reader:
            if row["control_tagged"].strip() not in controls:
                continue
            if row["movement"] not in ("cross", "left"):
                continue
            stress = number(row["stress"])
            if stress is None:
                continue
            entry = found.setdefault(
                row["junction"],
                {"control": row["control_tagged"].strip(), "names": row["names"], "calm": False},
            )
            entry[row["movement"]] = stress
            entry["calm"] = entry["calm"] or stress < CALM
    return {j: e for j, e in found.items() if e["calm"]}


def crossed_level(item: dict) -> float | None:
    """The highest level of any road arm at the junction: the road the `cross` goes over."""
    levels = []
    for leg in item.get("legs") or []:
        arms = leg.get("arms") if isinstance(leg, dict) and "arms" in leg else [leg]
        for arm in arms or []:
            if isinstance(arm, dict):
                level = number(arm.get("level", arm.get("road_level")))
                if level is not None:
                    levels.append(level)
    return max(levels) if levels else None


def levels(export: Path, wanted: set[str]) -> dict[str, float | None]:
    out: dict[str, float | None] = {}
    with opener(export) as lines:
        for line in lines:
            if not line.strip():
                continue
            item = json.loads(line)
            junction = str(item.get("id") or item.get("junction") or "")
            if junction in wanted and junction not in out:
                out[junction] = crossed_level(item)
    return out


def select(ratings: Path, export: Path, controls: set[str]) -> tuple[list[tuple], int, int]:
    """The selected rows, sorted by id, how many calm candidates the export lacked, and how
    many it holds with no numeric road level."""
    calm = candidates(ratings, controls)
    level = levels(export, set(calm))
    rows = []
    for junction, entry in calm.items():
        crossed = level.get(junction)
        if crossed is not None and crossed >= BUSY:
            rows.append((junction, entry, crossed))
    rows.sort(key=lambda r: r[0])
    no_level = sum(1 for j in calm if j in level and level[j] is None)
    return rows, len(set(calm) - set(level)), no_level


def fmt(value: float | None) -> str:
    return "" if value is None else f"{value:g}"


def write(rows: list[tuple], out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    with open(out / "ids.tsv", "w", encoding="utf-8") as tsv:
        tsv.write("junction\tcontrol_tagged\tcross_stress\tleft_stress\tlevel_crossed\tnames\n")
        for junction, e, crossed in rows:
            names = e["names"].replace("\t", " ")
            tsv.write(
                f"{junction}\t{e['control']}\t{fmt(e.get('cross'))}\t{fmt(e.get('left'))}\t"
                f"{fmt(crossed)}\t{names}\n"
            )
    (out / "ids.txt").write_text("".join(f"{r[0]}\n" for r in rows), encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--ratings", type=Path, default=RUN / "junctions-stress-delay.csv.gz")
    parser.add_argument("--export", type=Path, default=RUN / "junctions-all-20261114.jsonl.gz")
    parser.add_argument("--out", type=Path, default=RUN / "crosswalk-rerate")
    parser.add_argument(
        "--controls",
        default="crosswalk only",
        help='control_tagged values to select, comma-separated (default: "crosswalk only")',
    )
    args = parser.parse_args(argv)
    controls = {c.strip() for c in args.controls.split(",") if c.strip()}
    ratings, export = args.ratings.expanduser(), args.export.expanduser()
    for path in (ratings, export):
        if not path.is_file():
            print(f"FAILED: {path} not found")
            return 1
    if not controls:
        print("FAILED: --controls is empty")
        return 1
    try:
        rows, unmatched, no_level = select(ratings, export, controls)
    except (ValueError, OSError, EOFError, json.JSONDecodeError, csv.Error) as error:
        print(f"FAILED: {error}")
        return 1
    if unmatched:
        print(f"FAILED: {unmatched} rated junctions are not in {export}; is it the run's export?")
        return 1
    if no_level:
        print(f"FAILED: {no_level} rated junctions have no numeric road level in {export}")
        return 1
    if not rows:
        print("FAILED: no junctions selected; check the inputs")
        return 1
    out = args.out.expanduser()
    try:
        write(rows, out)
    except OSError as error:
        print(f"FAILED: could not write {out}: {error}")
        return 1
    print(f"PASSED: {len(rows)} junctions selected, written to {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
