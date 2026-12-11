#!/usr/bin/env python3
"""Write the facts each 2026-11-01 rating-review row was rated from.

    python scripts/analysis/review_facts.py --sweep <project files>/reports/region-sweep \\
        [--out fixtures/rated-facts/2026-11-01-rating-review.json]

The whole-region review of 2026-11-01 (`fixtures/overrides/2026-11-01-owner-*-rating-review.json`)
rated evidence profiles: every road way of the v0.16.0 map (rebuild 20261031T193248Z, OSM
extract-20261031) whose class, setting, speed and its source, lanes, one-way, count band, bike
facility, parking, levels and sources were the same went to the raters as one profile
(the sweep's `prep.py`), and each row's adjustment id names its profile
(`<state>-review-p<profile>-<n>`). Its rows carry the review's sentence, not the facts, so the
"Facts changed since rated" checks (`pipeline.rated_facts`, `core.rated_facts_live`) had
nothing to compare 16,047 ways still pinned by them with (the 2026-12-10 hunt for bugs like
K St NE's). The profiles are in the sweep's own units (`units/u*.jsonl`); this reads them.

The profile's `lanes` is the classifier's through lanes a direction, or, where the classifier
read none, the way's `lanes` tag (`prep.py`: `road_lanes or tags.lanes`). On a two-way road
whose profile lists a `lanes` tag of that same number the two cannot be told apart, so the
facts leave the lanes unstated there ("?"), and only the rest is compared.

Output as `scripts/analysis/rerate_facts.py`'s (`pipeline.rated_facts.read_sidecar`). Read only;
writes the one file.
"""

from __future__ import annotations

import argparse
import glob
import json
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "src"))

from pipeline import rated_facts  # noqa: E402

OVERRIDES = REPO / "fixtures" / "overrides"
FILES = "2026-11-01-owner-*-rating-review.json"
OUT = REPO / "fixtures" / "rated-facts" / "2026-11-01-rating-review.json"
ADJUSTMENT = re.compile(r"[a-z]{2}-review-p(?P<profile>\d+)-\d+")


def facts_of(profile: dict) -> dict:
    """A sweep profile in the stored form (`rated_facts.SIDECAR_KEYS`; "?" = unstated)."""
    speed_words = str(profile.get("speed") or "none")
    speed, source = None, None
    if speed_words != "none":
        number, _, how = speed_words.partition(" ")
        if how != "default":
            speed = int(round(float(number)))
            source = "posted" if how == "posted" else "agency"
    oneway = bool(profile.get("oneway"))
    lanes_words = str(profile.get("lanes"))
    tagged = {t.split("=", 1)[1] for t in profile.get("osm_tags") or () if t.startswith("lanes=")}
    if lanes_words == "None":
        lanes: int | None | str = None
    elif not oneway and lanes_words in tagged:
        lanes = rated_facts.UNSTATED
    else:
        lanes = int(lanes_words)
    return {
        "highway": str(profile["highway"]).split(":")[0],
        "urban": bool(profile.get("urban")),
        "speed_mph": speed,
        "speed_source": source,
        "lanes_each_way": lanes,
        "oneway": oneway,
        "count_band": rated_facts.count_band(str(profile.get("aadt_band") or "no count")),
        "facility": str(profile.get("facility") or "none").split(" ")[0],
    }


def profiles(sweep: Path) -> dict[str, dict]:
    found: dict[str, dict] = {}
    for name in sorted(glob.glob(str(sweep / "units" / "u*.jsonl"))):
        with open(name) as lines:
            for line in lines:
                profile = json.loads(line)
                found[profile["id"]] = profile
    return found


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--sweep", type=Path, required=True)
    parser.add_argument("--out", type=Path, default=OUT)
    args = parser.parse_args()
    by_id = profiles(args.sweep)
    keys = list(rated_facts.SIDECAR_KEYS)
    table: list[list] = []
    index: dict[str, int] = {}
    groups: dict[str, int] = {}
    wanted = missing = 0
    for path in sorted(OVERRIDES.glob(FILES)):
        for row in json.loads(path.read_text())["rows"]:
            adjustment = row["value"]["adjustment_id"]
            match = ADJUSTMENT.fullmatch(adjustment)
            wanted += 1
            profile = by_id.get(f"P{match['profile']}") if match else None
            if profile is None:
                missing += 1
                continue
            facts = facts_of(profile)
            problem = rated_facts.facts_problem(rated_facts.stated(facts))
            if problem:
                raise SystemExit(f"{adjustment}: {problem}")
            text = json.dumps([facts[k] for k in keys])
            if text not in index:
                index[text] = len(table)
                table.append([facts[k] for k in keys])
            groups[adjustment] = index[text]
    args.out.parent.mkdir(parents=True, exist_ok=True)
    body = (
        '{"version": 1, "rated": "2026-11-01", "keys": '
        + json.dumps(keys)
        + ',\n"facts": [\n'
        + ",\n".join(json.dumps(r, separators=(",", ":")) for r in table)
        + '\n],\n"groups": {\n'
        + ",\n".join(f'"{a}":{i}' for a, i in sorted(groups.items()))
        + "\n}}\n"
    )
    args.out.write_text(body)
    print(
        f"{len(groups)} adjustment ids from {wanted} rows ({missing} with no profile), "
        f"{len(table)} distinct "
        f"facts, {args.out.stat().st_size // 1000} kB: {args.out}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
