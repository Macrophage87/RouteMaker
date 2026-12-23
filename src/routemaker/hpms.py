"""FHWA's Highway Performance Monitoring System (HPMS) traffic figures, read for estimates.

The states report every public road's sections to the Federal Highway Administration each year,
with a daily traffic figure on most. `scripts/fetch_hpms.py` stores the sections of one state;
`scripts/install_reference_data.py --hpms` parses them here and writes `FILE_NAME`, which
`pipeline.traffic_estimates` matches to roads no agency count reached.

A figure here is an estimate to RouteMaker, never a count: on small roads many states report one
number for every local street of a county (506 a day on 99% of Allegheny County's local roads).
Those are marked `average`: functional class 7 (local) or none, or one number, not a round ten,
on at least `AVERAGE_ROADS` separate roads of a county.
"""

from __future__ import annotations

import math
import re
from collections import defaultdict
from collections.abc import Iterable, Mapping

FILE_NAME = "hpms-traffic.jsonl.gz"
AGENCY = "hpms"
DATASET = "42um-tgh5"
YEAR = 2024
# The fields the fetch asks for (the dataset has 99).
FIELDS = (
    "stateid",
    "county_id",
    "route_id",
    "begin_point",
    "end_point",
    "routename",
    "route_number",
    "route_signing",
    "f_system",
    "facility_type",
    "aadt",
    "aadt_d",
    "line",
)
# HPMS facility types left out: ramps, non-mainlane roads, the non-inventory direction (whose
# road is already there as the inventory direction), and unbuilt roads.
FACILITY_TYPES_OUT = frozenset({"4", "5", "6", "7"})
# HPMS route signing to an OSM `ref` prefix.
SIGNING = {"2": "I", "3": "US"}
LOCAL = 7
# Our defaults, unmeasured: one figure on this many separate roads of a county is an
# average, but a multiple of ROUNDED repeats because states round, so it says nothing.
AVERAGE_ROADS = 5
ROUNDED = 10
# Two sections of a road join where their ends are this close, in degrees (about 10 m).
JOIN_DEG = 0.0001


def _whole(value) -> int | None:
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return None


def _name(value) -> str | None:
    """A route name that names a street: None for a bare number or code."""
    text = " ".join(str(value or "").split())
    return text if re.search(r"[A-Za-z]{3,}|\b\d+(ST|ND|RD|TH)\b", text, re.IGNORECASE) else None


def _parts(line) -> list[list]:
    kind, coordinates = (line or {}).get("type"), (line or {}).get("coordinates") or []
    parts = {"LineString": [coordinates], "MultiLineString": coordinates}.get(kind, [])
    return [
        [[round(float(x), 6), round(float(y), 6)] for x, y, *_ in part]
        for part in parts
        if len(part) >= 2
    ]


def rows(sections: Iterable[Mapping]) -> list[dict]:
    """The installed file's rows from the fetched sections: neighboring sections of one road
    with one figure joined, so a road is a few lines instead of one every tenth of a mile. Each
    `{"id", "state" (FIPS), "county", "aadt", "year" (counted), "class" (functional), "name", "ref",
    "average", "coordinates"}`. A section with no figure, a ramp or the other
    direction's copy is left out; one fetched twice (two boxes) counts once."""
    kept: dict[tuple, Mapping] = {}
    for section in sections:
        aadt = _whole(section.get("aadt"))
        if not aadt or aadt <= 0 or not section.get("line"):
            continue
        if str(section.get("facility_type") or "") in FACILITY_TYPES_OUT:
            continue
        key = tuple(section.get(k) for k in ("stateid", "route_id", "begin_point", "end_point"))
        kept.setdefault(key, section)

    roads_with: dict[tuple, set] = defaultdict(set)
    for section in kept.values():
        figure = (section.get("stateid"), section.get("county_id"), _whole(section["aadt"]))
        roads_with[figure].add(section.get("route_id"))

    ordered = sorted(
        kept.values(),
        key=lambda s: (
            str(s.get("stateid")),
            str(s.get("route_id")),
            float(s.get("begin_point") or 0.0),
        ),
    )
    out: list[dict] = []
    last_key = None
    for section in ordered:
        aadt = _whole(section["aadt"])
        state, county = _whole(section.get("stateid")), section.get("county_id")
        functional = _whole(section.get("f_system"))
        prefix = SIGNING.get(str(section.get("route_signing") or ""))
        number = _whole(section.get("route_number"))
        shared = len(roads_with[(section.get("stateid"), county, aadt)]) >= AVERAGE_ROADS
        row = {
            "state": state,
            "county": county,
            "aadt": aadt,
            "year": _whole(str(section.get("aadt_d") or "")[:4]),
            "class": functional,
            "name": _name(section.get("routename")),
            "ref": f"{prefix} {number}" if prefix and number else None,
            "average": functional in (None, LOCAL) or (shared and aadt % ROUNDED != 0),
        }
        key = (section.get("route_id"), *row.values())
        for part in _parts(section["line"]):
            end = out[-1]["coordinates"][-1] if key == last_key else None
            if end and math.dist(end, part[0]) < JOIN_DEG:
                out[-1]["coordinates"].extend(part[1:])
            else:
                out.append({"id": f"hpms-{len(out)}", **row, "coordinates": part})
            last_key = key
    return out
