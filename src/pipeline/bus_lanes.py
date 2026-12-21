"""DDOT's bus lanes onto the District's streets, as facts for the road panel and the raters.

The owner, 2026-12-21: DDOT records its shared bus-bike lanes (H St NW, for one) in its bus
lanes data, not in the bike lane layers RouteMaker reads, so raters were told "DDOT records no
bike facility" on a street where DDOT has a bus lane bikes may use. His standing rule: where an
agency's data and OSM disagree, the rater gets both, each labeled by its source.

The layer is DDOT's "Bus Lanes" (`LAYER_URL`, item `ITEM_ID`, "Bus lanes in the District as of
Dec 30, 2025"), the one DDOT's bus priority page draws (`RULE_URL`). Its records are corridor
lines with three fields of their own: `Corridor` ("H St NW"), `Extents` ("Penn Ave NW to 13th
St NW") and `Hours` ("7 am - 7 pm; Mon - Saturday"; some name a direction, "Southbound: ...").
It records no side of the street and no bike rule. Bikes are allowed by DDOT's own rule on the
same page: "Authorized vehicles include ... Bikes, e-bikes, and scooters" (read 2026-12-21),
so every record is stored with `bikes: "yes"` (`BIKES_ALLOWED`), credited to that page.

`<reference>/ddot-bus-lanes.json` (`FILE_NAME`), one row a line, `{"id", "corridor",
"extents", "hours", "coordinates"}`, written by `scripts/install_reference_data.py
--ddot-bus-lanes` from the layer as `scripts/fetch_agency_layer.py` stored it. Optional:
without it no way carries the facts, and the load logs that it is absent.

A street way takes a record where the record's line runs along it (`conflation.conflate_blocks`,
the street blocks' geometry rules) and the way's name agrees with the record's corridor: a cross
street is never given the corridor's lane. Each way's record (`segment.ddot_bus_lane`) holds
DDOT's facts as published and what OSM maps there (`osm_bus_lane`), so the panel can show both.

Information only: nothing here changes a level, a price or the graph. OSM's own `busway` and
`cycleway=share_busway` tags are read as they always were (`routemaker.facility`).
"""

from __future__ import annotations

import json
import logging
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
    facts (`lanes`: corridor, extents and hours of each record on it, most covering first;
    `bikes`) and what OSM maps (`osm`)."""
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
        return any(agency_roads.names_agree(name, c) is True for c in corridors)

    chosen = [way for way in ways if candidate(way)]
    if not chosen:
        return {}
    entries = [(way.osm_id, way.coordinates, False) for way in chosen]
    names = {way.osm_id: way.tags.get("name") for way in chosen}
    result = conflation.conflate_blocks(
        entries, features, names, name_required=names.keys(), name_free=None
    )
    by_id = {f.feature_id: f for f in features}
    tags = {way.osm_id: way.tags for way in chosen}
    found: dict[int, dict] = {}
    for way_id, shares in result.matched.items():
        lanes = []
        for share in shares:
            record = by_id[share.feature_id]
            if share.names_agree is not True:
                continue
            words = {
                "corridor": record.facts.name,
                "extents": record.extents,
                "hours": record.hours,
            }
            if words not in lanes:
                lanes.append(words)
        if lanes:
            found[way_id] = {
                "lanes": lanes,
                "bikes": BIKES_ALLOWED,
                "osm": osm_bus_lane(tags[way_id]),
            }
    logger.info(
        "DDOT bus lanes: %d of %d records matched ways, %d ways reached (OSM maps a shared "
        "bus-bike lane on %d, a bus lane on %d, none on %d)",
        len(features) - len(result.unmatched_features),
        len(features),
        len(found),
        *(sum(r["osm"] == k for r in found.values()) for k in (OSM_SHARED, OSM_BUS, OSM_NONE)),
    )
    return found


_TRAIL_HIGHWAYS = frozenset({"footway", "cycleway", "path", "pedestrian", "steps", "bridleway"})


def _trail(tags: Mapping[str, str]) -> bool:
    return tags.get("highway") in _TRAIL_HIGHWAYS


# -- The words the road panel and the raters read (`core.segment_info`) ----------------------


def ddot_words(record: Mapping | None) -> str | None:
    """DDOT's facts in a line: "Bus lane, bikes allowed: 7 am - 7 pm; Mon - Saturday (Penn Ave
    NW to 13th St NW)"; None where the way has no record."""
    if not record or not record.get("lanes"):
        return None
    bikes = {"yes": "bikes allowed", "no": "no bikes"}.get(str(record.get("bikes")), "")
    head = "Bus lane" + (f", {bikes}" if bikes else "")
    parts = []
    for lane in record["lanes"]:
        hours = lane.get("hours") or "hours not given"
        parts.append(hours + (f" ({lane['extents']})" if lane.get("extents") else ""))
    return f"{head}: {' / '.join(parts)}"


OSM_WORDS = {
    OSM_SHARED: "Bus lane shared with bikes",
    OSM_BUS: "Bus lane, not marked as shared with bikes",
    OSM_NONE: "No bus lane mapped",
}


def osm_words(record: Mapping | None) -> str | None:
    """What OSM maps, where it disagrees with DDOT's record; None where the two agree (a bus
    lane bikes may use) or the way has no record."""
    if not record or not record.get("lanes"):
        return None
    osm = record.get("osm")
    agrees = osm == OSM_SHARED if record.get("bikes") == BIKES_ALLOWED else osm == OSM_BUS
    return None if agrees else OSM_WORDS.get(str(osm))
