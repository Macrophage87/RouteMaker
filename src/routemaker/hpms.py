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
from array import array
from collections import defaultdict
from collections.abc import Iterable, Iterator, Mapping
from typing import NamedTuple

from .park_alerts import ORDINALS
from .state_law import US_STATE_CODES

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


# A route written out as a name ("STATE ROUTE 123", "US HWY 1 N"): the road's number, which says
# nothing against the street name OSM has for it.
_ROUTE_ONLY = re.compile(
    rf"(?:(?:INTERSTATE|STATE|COUNTY|US|U S|SR|CR|{'|'.join(sorted(US_STATE_CODES))}"
    r"|ROUTE|RTE?|HIGHWAY|HWY|ROAD|RD)"
    r"[\s.-]*)+\d+[A-Z]?(?:\s+(?:[NSEW]|NORTH|SOUTH|EAST|WEST|BUS(?:INESS)?|ALT|BYP(?:ASS)?))*",
    re.IGNORECASE,
)


def _name(value) -> str | None:
    """A route name that names a street: None for a bare number, a code or a route number."""
    text = " ".join(str(value or "").split())
    if _ROUTE_ONLY.fullmatch(text):
        return None
    if not re.search(r"[A-Za-z]{3,}|\b\d+(ST|ND|RD|TH)\b", text, re.IGNORECASE):
        return None
    return numbered(text)


def numbered(name: str | None) -> str | None:
    """A street name with its spelled-out number as a figure: "SEVENTH AV" is "7th AV"."""
    if not name:
        return name
    return " ".join(ORDINALS.get(word.lower(), word) for word in name.split())


class _Section(NamedTuple):
    """A section as `rows` holds it: a state has up to a million, so each line is packed."""

    route: str
    begin: float
    county: str | None
    aadt: int
    year: int | None
    functional: int | None
    name: str | None
    ref: str | None
    parts: tuple[bytes, ...]


def _packed(line) -> tuple[bytes, ...]:
    """A GeoJSON line's parts, each as 32-bit millionths of a degree: lon, lat, lon, lat, ..."""
    kind, coordinates = (line or {}).get("type"), (line or {}).get("coordinates") or []
    parts = {"LineString": [coordinates], "MultiLineString": coordinates}.get(kind, [])
    return tuple(
        array("i", [round(float(v) * 1e6) for x, y, *_ in part for v in (x, y)]).tobytes()
        for part in parts
        if len(part) >= 2
    )


def _unpacked(part: bytes) -> list[list[float]]:
    flat = array("i")
    flat.frombytes(part)
    return [[x / 1e6, y / 1e6] for x, y in zip(flat[::2], flat[1::2], strict=True)]


def _begin(section: Mapping) -> float:
    """Where the section starts on its route; 0 where the state wrote no number."""
    try:
        found = float(section.get("begin_point") or 0.0)
    except (TypeError, ValueError):
        return 0.0
    return found if math.isfinite(found) else 0.0


def rows(sections: Iterable[Mapping]) -> Iterator[dict]:
    """The installed file's rows from one state's fetched sections: neighboring sections of one
    road with one figure joined, so a road is a few lines instead of one every tenth of a mile.
    Each `{"id", "state" (FIPS), "county", "aadt", "year" (counted), "class" (functional), "name",
    "ref", "average", "coordinates"}`. A section with no figure, a ramp or the other direction's
    copy is left out; one fetched twice (two boxes) counts once."""
    kept: list[_Section] = []
    seen: set[tuple] = set()
    texts: dict = {}  # one copy of each repeated text
    state = None
    roads_with: dict[tuple, set] = defaultdict(set)
    for section in sections:
        aadt = _whole(section.get("aadt"))
        if not aadt or aadt <= 0 or not section.get("line"):
            continue
        if str(section.get("facility_type") or "") in FACILITY_TYPES_OUT:
            continue
        here = _whole(section.get("stateid"))
        if state is None:
            state = here
        elif here != state:
            raise ValueError(f"sections of two states ({state} and {here}) in one state's rows")
        route = str(section.get("route_id"))
        route = texts.setdefault(route, route)
        key = (route, section.get("begin_point"), section.get("end_point"))
        if key in seen:
            continue
        seen.add(key)
        prefix = SIGNING.get(str(section.get("route_signing") or ""))
        number = _whole(section.get("route_number"))
        name = _name(section.get("routename"))
        county = section.get("county_id")
        county = texts.setdefault(county, county)
        roads_with[(county, aadt)].add(route)
        kept.append(
            _Section(
                route=route,
                begin=_begin(section),
                county=county,
                aadt=aadt,
                year=_whole(str(section.get("aadt_d") or "")[:4]),
                functional=_whole(section.get("f_system")),
                name=texts.setdefault(name, name),
                ref=f"{prefix} {number}" if prefix and number else None,
                parts=_packed(section["line"]),
            )
        )
    del seen, texts
    averages = {key for key, routes in roads_with.items() if len(routes) >= AVERAGE_ROADS}
    del roads_with

    kept.sort(key=lambda s: (s.route, s.begin))
    made, last, last_key = 0, None, None
    for s in kept:
        shared = (s.county, s.aadt) in averages
        row = {
            "state": state,
            "county": s.county,
            "aadt": s.aadt,
            "year": s.year,
            "class": s.functional,
            "name": s.name,
            "ref": s.ref,
            "average": s.functional in (None, LOCAL) or (shared and s.aadt % ROUNDED != 0),
        }
        key = (s.route, *row.values())
        for part in map(_unpacked, s.parts):
            if last and key == last_key and math.dist(last["coordinates"][-1], part[0]) < JOIN_DEG:
                last["coordinates"].extend(part[1:])
                continue
            if last:
                yield last
            last, last_key = {"id": f"hpms-{state}-{made}", **row, "coordinates": part}, key
            made += 1
    if last:
        yield last
