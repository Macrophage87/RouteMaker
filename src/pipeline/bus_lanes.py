"""DDOT's bus lanes onto the District's streets, as facts for the road panel and the raters.

The owner, 2026-12-21: DDOT records its shared bus-bike lanes (H St NW, for one) in its bus
lanes data, not in the bike lane layers RouteMaker reads, so raters were told "DDOT records no
bike facility" on a street where DDOT has a bus lane bikes may use. His standing rule: where an
agency's data and OSM disagree, the rater gets both, each labeled by its source.

The layer is DDOT's "Bus Lanes" (`LAYER_URL`, item `ITEM_ID`, "Bus lanes in the District as of
Dec 30, 2025"), the one DDOT's bus priority page draws (`RULE_URL`). Its records are corridor
lines with three fields of their own: `Corridor` ("H St NW"), `Extents` ("Penn Ave NW to 13th
St NW") and `Hours` ("7 am - 7 pm; Mon - Saturday"). It records no side of the street, no
bike rule and no direction field: a direction is only in the free text, a segment of `Hours`
(or `Extents`) starting "Westbound only: ..." or "Southbound: ..." (`by_direction`). Such a
segment applies only to the ways that carry traffic that way (`_headings`: the way's geometry
and its `oneway`); a one-way way running the other way gets no DDOT lane, and where OSM maps
one there the record keeps OSM's reading alone (`lanes` empty, `elsewhere` naming DDOT's
direction), so the disagreement shows. Bikes are allowed by DDOT's own rule on the same page,
the hub page item `RULE_ITEM_ID`: "Authorized vehicles include the following: ... Bikes,
e-bikes, and scooters" (read 2026-12-21), so every record is stored with `bikes: "yes"`
(`BIKES_ALLOWED`), credited to that page.

`<reference>/ddot-bus-lanes.json` (`FILE_NAME`), one row a line, `{"id", "corridor",
"extents", "hours", "coordinates"}`, written by `scripts/install_reference_data.py
--ddot-bus-lanes` from the layer as `scripts/fetch_agency_layer.py` stored it. Optional:
without it no way carries the facts, and the load logs that it is absent.

A street way takes a record where the record's line runs along it (`conflation.conflate_blocks`,
the street blocks' geometry rules) and the way's name agrees with the record's corridor: a cross
street is never given the corridor's lane, nor a street of the same name in another quadrant
("M Street SE" is not "M Street NW"). Each way's record (`segment.ddot_bus_lane`) holds
DDOT's facts as published and what OSM maps there (`osm_bus_lane`), so the panel can show both.

Information only: nothing here changes a level, a price or the graph. OSM's own `busway` and
`cycleway=share_busway` tags are read as they always were (`routemaker.facility`).
"""

from __future__ import annotations

import json
import logging
import math
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from routemaker import agency_roads

from . import conflation

logger = logging.getLogger(__name__)

FILE_NAME = "ddot-bus-lanes.json"
AGENCY = "ddot-bus-lanes"
ITEM_ID = "d6fda75b60964b36b3363f3a5858d6d5"
LAYER_URL = (
    "https://services.arcgis.com/neT9SoYxizqTHZPH/arcgis/rest/services/Bus_Lanes/FeatureServer/0"
)
RULE_URL = "https://buspriority.ddot.dc.gov/pages/buslanes"
# The hub page `RULE_URL` renders, as JSON: its text holds the authorized vehicles.
RULE_ITEM_ID = "62d2488047b24affb11602cf0333f922"
# The label the panel and the raters see beside each fact.
SOURCE = "DDOT bus lanes"
OSM = "OpenStreetMap"
CREDIT = "DDOT Bus Lanes (DC GIS)"
# DDOT's rule for every bus lane in the District (`RULE_URL`): bikes, e-bikes and scooters
# are authorized vehicles. The layer has no field of its own for it.
BIKES_ALLOWED = "yes"

# What OSM maps on the way (`osm_bus_lane`).
OSM_SHARED, OSM_BUS, OSM_NONE = "shared", "bus", "none"

# Margin around the records' lines for the quick box test, in degrees (about 50 m).
BOX_MARGIN = 0.0005


class BusLanesInvalid(ValueError):
    """A row of the installed file is incomplete."""


def rows_from_layer(collection: Mapping) -> list[dict]:
    """The installed file's rows from the layer's GeoJSON: one a line, a multi-line record's
    parts numbered after its id. Records with no line are left out."""
    rows = []
    for number, feature in enumerate(collection.get("features") or []):
        properties = feature.get("properties") or {}
        geometry = feature.get("geometry") or {}
        kind, coordinates = geometry.get("type"), geometry.get("coordinates") or []
        parts = {"LineString": [coordinates], "MultiLineString": coordinates}.get(kind, [])
        fid = properties.get("FID", properties.get("OBJECTID", number))
        for index, part in enumerate(p for p in parts if len(p) >= 2):
            rows.append(
                {
                    "id": f"bus-lane-{fid}" + (f"-{index}" if len(parts) > 1 else ""),
                    "corridor": _text(properties.get("Corridor")),
                    "extents": _text(properties.get("Extents")),
                    "hours": _text(properties.get("Hours")),
                    "coordinates": [[float(x), float(y)] for x, y, *_ in part],
                }
            )
    return rows


def _text(value) -> str | None:
    text = " ".join(str(value).split()) if value is not None else ""
    return text or None


def load(path: Path) -> tuple[conflation.RoadFeature, ...]:
    """The installed records as lines to match, or none (with a warning) where not installed."""
    if not path.exists():
        logger.warning(
            "%s is absent, so DDOT's bus lanes are not read: no road panel or rater is told of "
            "them. Install it with scripts/install_reference_data.py --ddot-bus-lanes",
            path,
        )
        return ()
    return tuple(feature(row) for row in json.loads(path.read_text()))


def feature(row: Mapping) -> conflation.RoadFeature:
    missing = [key for key in ("id", "corridor", "coordinates") if not row.get(key)]
    if missing:
        raise BusLanesInvalid(f"bus lane record {row.get('id')!r}: no {', '.join(missing)}")
    return BusLaneFeature(
        feature_id=row["id"],
        coordinates=[tuple(c) for c in row["coordinates"]],
        facts=agency_roads.RoadFacts(agency=AGENCY, name=row["corridor"]),
        extents=row.get("extents"),
        hours=row.get("hours"),
    )


@dataclass(frozen=True)
class BusLaneFeature(conflation.RoadFeature):
    """A bus lane record's line, with its extents and hours as DDOT words them."""

    extents: str | None = None
    hours: str | None = None


def osm_bus_lane(tags: Mapping[str, str]) -> str:
    """What OSM maps on a way: a bus lane bikes share (`cycleway*=share_busway`), a bus lane
    (`busway*=lane`, `lanes:bus`/`lanes:psv`, or `bus:lanes`/`psv:lanes` with a designated
    lane), or none."""
    if any(k.startswith("cycleway") and v == "share_busway" for k, v in tags.items()):
        return OSM_SHARED
    for key, value in tags.items():
        if key.startswith("busway") and value == "lane":
            return OSM_BUS
        if key.startswith(("lanes:bus", "lanes:psv")) and value not in ("", "0", "no"):
            return OSM_BUS
        if key.startswith(("bus:lanes", "psv:lanes")) and "designated" in value.split("|"):
            return OSM_BUS
    return OSM_NONE


def match(ways: Sequence, features: Sequence[conflation.RoadFeature]) -> dict[int, dict]:
    """Each street way a record runs along and agrees with by name, and its record: DDOT's
    facts (`lanes`: corridor, extents, hours and direction of each record on it that runs the
    way's way, most covering first; `bikes`), what OSM maps (`osm`), and, on a one-way way
    DDOT's lane runs against, `elsewhere`: the directions DDOT's lane does run (kept only where
    OSM maps a bus lane, the one case with something to show)."""
    if not features:
        return {}
    xs = [x for f in features for x, _ in f.coordinates]
    ys = [y for f in features for _, y in f.coordinates]
    west, east = min(xs) - BOX_MARGIN, max(xs) + BOX_MARGIN
    south, north = min(ys) - BOX_MARGIN, max(ys) + BOX_MARGIN
    corridors = {f.facts.name for f in features}

    def candidate(way) -> bool:
        if not way.coordinates or not any(
            west <= x <= east and south <= y <= north for x, y in way.coordinates
        ):
            return False
        if way.tags.get("highway") in agency_roads.NAME_REQUIRED_HIGHWAYS or _trail(way.tags):
            return False
        name = way.tags.get("name")
        return any(same_street(name, c) for c in corridors)

    chosen = [way for way in ways if candidate(way)]
    if not chosen:
        return {}
    entries = [(way.osm_id, way.coordinates, False) for way in chosen]
    names = {way.osm_id: way.tags.get("name") for way in chosen}
    result = conflation.conflate_blocks(
        entries, features, names, name_required=names.keys(), name_free=None
    )
    by_id = {f.feature_id: f for f in features}
    by_way = {way.osm_id: way for way in chosen}
    found: dict[int, dict] = {}
    for way_id, shares in result.matched.items():
        way = by_way[way_id]
        lanes: list[dict] = []
        elsewhere: list[str] = []
        for share in shares:
            record = by_id[share.feature_id]
            if share.names_agree is not True or not same_street(names[way_id], record.facts.name):
                continue
            headings = _headings(way, record, share.along)
            extents = dict(by_direction(record.extents))
            for direction, hours in by_direction(record.hours) or [(None, None)]:
                if (
                    direction is not None
                    and headings is not None
                    and not any(_runs(heading, direction) for heading in headings)
                ):
                    elsewhere.append(direction)
                    continue
                words = {
                    "corridor": record.facts.name,
                    "extents": extents.get(direction, extents.get(None, record.extents)),
                    "hours": hours,
                    "direction": direction,
                }
                if words not in lanes:
                    lanes.append(words)
        osm = osm_bus_lane(way.tags)
        if lanes:
            found[way_id] = {"lanes": lanes, "bikes": BIKES_ALLOWED, "osm": osm}
        elif elsewhere and osm != OSM_NONE:
            found[way_id] = {
                "lanes": [],
                "elsewhere": sorted(set(elsewhere)),
                "bikes": BIKES_ALLOWED,
                "osm": osm,
            }
    logger.info(
        "DDOT bus lanes: %d of %d records matched ways, %d ways reached (OSM maps a shared "
        "bus-bike lane on %d, a bus lane on %d, none on %d; %d one-way ways run against "
        "DDOT's lane where OSM maps one)",
        len(features) - len(result.unmatched_features),
        len(features),
        sum(bool(r["lanes"]) for r in found.values()),
        *(
            sum(r["osm"] == k for r in found.values() if r["lanes"])
            for k in (OSM_SHARED, OSM_BUS, OSM_NONE)
        ),
        sum(not r["lanes"] for r in found.values()),
    )
    return found


# -- Direction: DDOT names it only in the free text ------------------------------------------

DIRECTIONS = {"northbound": 0.0, "eastbound": 90.0, "southbound": 180.0, "westbound": 270.0}
_DIRECTION_PREFIX = re.compile(
    r"^\s*(north|south|east|west)bound(?:\s+only)?\s*:?\s*(.*)$", re.IGNORECASE
)
_DAYS = re.compile(r"^\s*(mon|tue|wed|thu|fri|sat|sun)[a-z]*\b[^0-9]*$", re.IGNORECASE)
_ONEWAY_FORWARD = frozenset({"yes", "true", "1"})
_ONEWAY_REVERSE = frozenset({"-1", "reverse"})


def by_direction(text: str | None) -> list[tuple[str | None, str]]:
    """DDOT's free text split by the direction it names: [(None, text)] where it names none;
    else one (direction, text) a direction, from the "Westbound only:" or "Southbound:" that
    starts a `;` segment to the next such segment. Segments before the first direction, and
    days after the last direction's hours ("; Mon - Fri"), hold for every direction. Empty for
    no text."""
    if not text:
        return []
    segments = [part.strip() for part in text.split(";") if part.strip()]
    head: list[str] = []
    groups: list[tuple[str, list[str]]] = []
    for segment in segments:
        named = _DIRECTION_PREFIX.match(segment)
        if named:
            groups.append((f"{named[1].lower()}bound", [named[2]] if named[2] else []))
        elif groups:
            groups[-1][1].append(segment)
        else:
            head.append(segment)
    if not groups:
        return [(None, "; ".join(segments))]
    tail: list[str] = []
    last = groups[-1][1]
    if len(groups) > 1:
        while len(last) > 1 and _DAYS.match(last[-1]):
            tail.insert(0, last.pop())
    return [(direction, "; ".join([*head, *parts, *tail])) for direction, parts in groups]


def _bearing(coordinates) -> float | None:
    """The compass bearing from a line's first point to its last, in degrees; None where they
    coincide."""
    (x1, y1), (x2, y2) = coordinates[0][:2], coordinates[-1][:2]
    dx = (x2 - x1) * math.cos(math.radians((y1 + y2) / 2))
    dy = y2 - y1
    if dx == 0 and dy == 0:
        return None
    return math.degrees(math.atan2(dx, dy)) % 360


def _headings(way, record: conflation.RoadFeature, along: bool | None) -> tuple[float, ...] | None:
    """The bearings traffic travels on the way: one on a one-way way (reversed for
    `oneway=-1`), both on a two-way way; None where unknown. From the way's own line, or, where
    its ends meet, from the record's line and whether the way runs with it (`share.along`)."""
    bearing = _bearing(way.coordinates)
    if bearing is None and along is not None:
        bearing = _bearing(record.coordinates)
        if bearing is not None and not along:
            bearing = (bearing + 180) % 360
    if bearing is None:
        return None
    oneway = str(way.tags.get("oneway", "")).lower()
    if oneway in _ONEWAY_FORWARD:
        return (bearing,)
    if oneway in _ONEWAY_REVERSE:
        return ((bearing + 180) % 360,)
    return (bearing, (bearing + 180) % 360)


def _runs(heading: float, direction: str) -> bool:
    """Whether traffic on `heading` goes `direction` (within a right angle of it)."""
    difference = abs(heading - DIRECTIONS[direction]) % 360
    return min(difference, 360 - difference) < 90


# -- Names: the quadrant counts where both give one ------------------------------------------

_QUADRANTS = {
    "nw": "nw",
    "northwest": "nw",
    "ne": "ne",
    "northeast": "ne",
    "se": "se",
    "southeast": "se",
    "sw": "sw",
    "southwest": "sw",
}


def quadrant(name: str | None) -> str | None:
    """The District quadrant a street name ends with ("H St NW", "M Street Southeast")."""
    words = re.findall(r"[a-z]+", (name or "").lower())
    return _QUADRANTS.get(words[-1]) if words else None


def same_street(name: str | None, corridor: str | None) -> bool:
    """`agency_roads.names_agree`, and the same quadrant where both names give one."""
    if agency_roads.names_agree(name, corridor) is not True:
        return False
    mine, theirs = quadrant(name), quadrant(corridor)
    return mine is None or theirs is None or mine == theirs


_TRAIL_HIGHWAYS = frozenset({"footway", "cycleway", "path", "pedestrian", "steps", "bridleway"})


def _trail(tags: Mapping[str, str]) -> bool:
    return tags.get("highway") in _TRAIL_HIGHWAYS


# -- The words the road panel and the raters read (`core.segment_info`) ----------------------


def ddot_words(record: Mapping | None) -> str | None:
    """DDOT's facts in a line, for the "Bus lane" label: "Bikes allowed, westbound only,
    7–9:30 am and 4–6:30 pm, Half St to 10th St SE"; on a one-way way DDOT's lane runs
    against, that it has none this way; None where the way has no record."""
    if not record:
        return None
    lanes = record.get("lanes") or []
    if not lanes:
        elsewhere = record.get("elsewhere") or []
        if not elsewhere:
            return None
        return f"None this way; DDOT's lane on this street runs {' and '.join(elsewhere)} only"
    directions = {lane.get("direction") for lane in lanes if lane.get("direction")}
    parts = []
    for lane in lanes:
        words = []
        if lane.get("direction"):
            only = " only" if len(directions) == 1 else ""
            words.append(f"{lane['direction']}{only}")
        words.append(pretty_hours(lane.get("hours")) or "hours not given")
        if lane.get("extents"):
            words.append(" and ".join(p.strip() for p in lane["extents"].split(";")))
        parts.append(", ".join(words))
    return "Bikes allowed" + (", " if len(parts) == 1 else "; ") + "; ".join(parts)


_TIME_RANGE = re.compile(
    r"^(\d{1,2}(?::\d\d)?)\s*(am|pm)\s*-\s*(\d{1,2}(?::\d\d)?)\s*(am|pm)$", re.IGNORECASE
)


def pretty_hours(hours: str | None) -> str | None:
    """DDOT's hours made plain: "7 am - 9:30 am; 4 pm - 6:30 pm" is "7–9:30 am and 4–6:30
    pm", "7 am - 7 pm; Mon - Saturday" is "7 am–7 pm, Mon–Saturday". Text it does not
    recognize is kept as DDOT wrote it."""
    if not hours:
        return None
    times, rest = [], []
    for part in (p.strip() for p in hours.split(";") if p.strip()):
        found = _TIME_RANGE.match(part)
        if found:
            start, first, stop, second = found[1], found[2].lower(), found[3], found[4].lower()
            if first == second:
                times.append(f"{start}–{stop} {first}")
            else:
                times.append(f"{start} {first}–{stop} {second}")
        elif _DAYS.match(part):
            rest.append(re.sub(r"\s*-\s*", "–", part))
        else:
            rest.append(part)
    return ", ".join(p for p in (" and ".join(times), *rest) if p)


OSM_WORDS = {
    OSM_SHARED: "Shared with bikes",
    OSM_BUS: "Not marked as shared with bikes",
    OSM_NONE: "None mapped",
}


def osm_words(record: Mapping | None) -> str | None:
    """What OSM maps, where it disagrees with DDOT's record; None where the two agree (a bus
    lane bikes may use, or, against DDOT's direction, none) or the way has no record."""
    if not record:
        return None
    osm = str(record.get("osm"))
    if record.get("lanes"):
        return None if osm == OSM_SHARED else OSM_WORDS.get(osm)
    if record.get("elsewhere") and osm != OSM_NONE:
        return OSM_WORDS.get(osm)
    return None
