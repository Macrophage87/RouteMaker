#!/usr/bin/env python3
"""Write the facts each 2026-11-13 re-rate group was rated from (review 2026-12-02, R2).

    python scripts/analysis/rerate_facts.py --run <project files>/reports/rerate-2026-11-13 \\
        [--out fixtures/rated-facts/2026-11-13-rerate.json]

The re-rate's rows carry a rater's sentence, not the facts, so the rebuild's "Facts changed
since rated" check (`pipeline.rated_facts`) had nothing to compare them with. The run's own
inputs do: each segment, small-street group, Baltimore street and agency-rated way was given
to the rater as facts (`roads.json.gz`, `facts.json.gz`, `baltimore-facilities/in.json`,
`agency-rowless/rated/in*.json`). This reads them, keyed by the adjustment id the run gave
each group (its `gen.py`: `rerate-<state>-<segment id>`, `rerate-md-<Baltimore id>`,
`rerate-<state>-<agency group id>`), and keeps only the ids the live re-rate files carry.

Output: `{"version": 1, "rated": "2026-11-13", "keys": [...], "facts": [[...], ...],
"groups": {adjustment id: index into facts}}`, the distinct facts once each, in `keys` order
(`pipeline.rated_facts.SIDECAR_KEYS`). Read only; writes the one file.
"""

from __future__ import annotations

import argparse
import glob
import gzip
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "src"))

from pipeline import rated_facts  # noqa: E402
from pipeline.overrides import file_rows  # noqa: E402
from routemaker import override_manifest  # noqa: E402

OVERRIDES = REPO / "fixtures" / "overrides"
OUT = REPO / "fixtures" / "rated-facts" / "2026-11-13-rerate.json"


def facts_of(item: dict) -> dict:
    """The rater's input, in the stored form (`rated_facts.FACT_KEYS`)."""
    source = item.get("speed_source")
    speed = item.get("speed_mph")
    read = speed is not None and source not in (None, "default")
    count = item.get("count_per_day")
    if isinstance(count, dict):
        band = [int(count["min"]), int(count["max"])]
    elif isinstance(count, (int, float)):
        band = [int(count), int(count)]
    else:
        band = None
    facility = item.get("bike_facility") or item.get("bike_facility_map_tag") or "none"
    lanes = item.get("lanes")
    return {
        "highway": str(item["highway"]).split(":")[0],
        "urban": bool(item.get("setting_urban_area")),
        "speed_mph": int(round(speed)) if read else None,
        "speed_source": ("posted" if source == "posted" else "agency") if read else None,
        "lanes_each_way": int(lanes) if lanes is not None else None,
        "oneway": bool(item.get("oneway")),
        "count_band": band,
        "facility": facility.split(" ")[0],
    }


def run_inputs(run: Path) -> dict[str, dict]:
    """{adjustment id: facts} for every group the run's inputs describe, per state."""
    found: dict[str, dict] = {}
    roads = json.load(gzip.open(run / "roads.json.gz"))
    for road in roads:
        for seg in road["segments"]:
            sid = seg["id"].lower().replace(".", "-")
            found[f"rerate-{road['state'].lower()}-{sid}"] = facts_of(seg)
    for group in json.load(gzip.open(run / "facts.json.gz")):
        sid = group["id"].lower().replace(".", "-")
        found[f"rerate-{group['state'].lower()}-{sid}"] = facts_of(group)
    for street in json.load(open(run / "baltimore-facilities" / "in.json")):
        found[f"rerate-md-{street['id'].lower()}"] = facts_of(street)
    for name in sorted(glob.glob(str(run / "agency-rowless" / "rated" / "in*.json"))):
        for group in json.load(open(name)):
            # As the run's gen.py placed a way with no state.
            state = group["state"] or ("DC" if "District" in (group["county"] or "") else "MD")
            found[f"rerate-{state.lower()}-{group['id'].lower()}"] = facts_of(group)
    return found


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--run", type=Path, required=True)
    parser.add_argument("--out", type=Path, default=OUT)
    args = parser.parse_args()
    inputs = run_inputs(args.run)
    wanted: set[str] = set()
    for entry in override_manifest.live(OVERRIDES):
        if entry.facts is None:
            continue
        document = json.loads((OVERRIDES / entry.file).read_text())
        wanted.update(row["value"]["adjustment_id"] for row in file_rows(document))
    keys = list(rated_facts.SIDECAR_KEYS)
    table: list[list] = []
    index: dict[str, int] = {}
    groups: dict[str, int] = {}
    for adjustment in sorted(wanted):
        facts = inputs.get(adjustment)
        if facts is None:
            continue
        problem = rated_facts.facts_problem(facts)
        if problem:
            raise SystemExit(f"{adjustment}: {problem}")
        row = [facts[k] for k in keys]
        text = json.dumps(row)
        if text not in index:
            index[text] = len(table)
            table.append(row)
        groups[adjustment] = index[text]
    args.out.parent.mkdir(parents=True, exist_ok=True)
    body = (
        '{"version": 1, "rated": "2026-11-13", "keys": '
        + json.dumps(keys)
        + ',\n"facts": [\n'
        + ",\n".join(json.dumps(r, separators=(",", ":")) for r in table)
        + '\n],\n"groups": {\n'
        + ",\n".join(f'"{a}":{i}' for a, i in groups.items())
        + "\n}}\n"
    )
    args.out.write_text(body)
    print(
        f"{len(groups)} of {len(wanted)} groups, {len(table)} distinct facts, "
        f"{args.out.stat().st_size // 1000} kB: {args.out}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
