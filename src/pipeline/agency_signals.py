"""Agency traffic signal lists, carried to the router's signal flag.

OSM in the District misses signals: a junction with a signal on the street and
nothing on the map reads "no signal mapped" in the junction model
(`core.junctions`), is priced as an unsignalised crossing of the busier road and
gets the ride cue "no signal mapped (Higher stress junction)". DDOT publishes
every signal it runs (DDOT Traffic Signals, DC GIS; docs/SOURCES.md), and DC data
beats OSM for the same fact (the owner, 2026-10-11), so the rebuild reads the list
and marks the junction node at each signal OSM does not have. MDOT SHA (every
Maryland signal but Baltimore City's), VDOT (Virginia's, a 2023 snapshot: reported
but never marked, `REPORT_ONLY`), Arlington and Alexandria publish lists too
(`LICENCE_CONFIRMED` says which are read).

The installed file, `<reference>/signals.json`, is one row per signal,
`{"id", "source", "lon", "lat", "kind"}` (`kind` "signal", or "hawk" for a
pedestrian hybrid beacon), written by `scripts/install_reference_data.py
--dc-signals / --md-signals / --va-signals / --arlington-signals / --alexandria-signals /
--alexandria-hawks` from each layer as `scripts/fetch_agency_layer.py` stored it.
Optional: without it the map keeps OSM's signals only, and the load logs that it
is absent.

Matching, per signal:

- A signal OSM already has is left alone: an OSM node within `OSM_SIGNAL_M` that
  says signal (`highway=traffic_signals`, or a crossing node tagged with one).
  OSM often puts it on the stop lines 7-30 m before the junction node, which the
  junction model reads up each arm for the same distance (`APPROACH_M`). An OSM
  signal whose nearest junction is another junction, one the agency point does not
  reach, is that junction's (a diagonal avenue's junctions 20-30 m apart) and does
  not count.
- Otherwise the junction nodes within `JUNCTION_M` of the point that are of one
  junction by their roads' names are marked (`one_junction`): a node where three or
  more road arms meet (two ways crossing, or one ending on another), not counting
  alleys, parking aisles and driveways, so a junction that is only an alley mouth
  beside the signal is not taken for it. A divided road's junction is two to four
  nodes 10-15 m apart around the point, so all of them, whatever the cross street is
  called on the far side. On the junction's own carriageway a node where a road of
  another name joins (an unsignalised side street 17 m along the avenue), or a plain
  entrance, is another junction and keeps its own stop sign (hunt J3/D4, 2026-11-08:
  every junction node within the radius had been marked). The installed rows carry
  no road names, so the node with the most named roads stands for the agency's
  junction; a side street on the far carriageway of a divided road is still taken.
- A HAWK stands at a mid-block crosswalk, not a junction, so it marks the nearest
  node where a crossing way meets a road within `JUNCTION_M` instead.
- No node in reach: the signal is counted as unmatched (beyond the extract, or
  the street is mapped differently) and nothing is marked.

The mark is `NODE_TAG`, which the transform turns into `highway=traffic_signals`
(lua/routemaker_remap.lua, `derives_signal`) over what the node itself says, since
DC data beats OSM: an `uncontrolled` or `unmarked` crosswalk (a HAWK's, as OSM often
still tags it) and a stop or give-way sign mapped on the junction become the
signal. A crossing whose `bicycle=no` upstream reopens keeps its class.
"""

from __future__ import annotations

import json
import logging
import math
from collections import defaultdict
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from functools import partial
from pathlib import Path

from . import signals, stage_timing

logger = logging.getLogger(__name__)

FILE_NAME = "signals.json"
# The derived node tag, in the `rm:` namespace lua/graph.lua strips; its own, not
# `signals.NODE_TAG`, because the transform reads the two marks differently.
NODE_TAG = "rm:agency_signal"
KINDS = frozenset({"signal", "hawk"})
# Each source, and whether its licence is confirmed. A source whose licence is not
# confirmed may be installed but is not read: the load logs it and the map keeps
# OSM's signals there (as `routemaker.pavement.LICENCE_CONFIRMED` does for DC-PCI).
# docs/SOURCES.md has each one's terms.
LICENCE_CONFIRMED = {
    # DDOT Traffic Signals: CC BY 4.0 (the item's licence, 2026-10-19).
    "ddot": True,
    # City of Alexandria OpenData portal: CC0 (Alex311, 2026-10-16).
    "alexandria": True,
    # MDOT SHA Traffic Signals: Maryland iMAP's terms, as for MDOT SHA's other layers
    # (same publisher, the same empty licence field; the owner, 2026-10-19).
    "mdot-sha": True,
    # Arlington County: "Please review the Arlington County data disclaimer"; the
    # county's terms are pending (docs/SOURCES.md, Bike Comfort Index).
    "arlington": False,
    # VDOT HMMS Traffic Signals (2023 Snapshot), Virginia Roads: the portal's VDOT
    # disclaimer only, as VDOT's traffic volume already read (the owner sent it,
    # 2026-10-19).
    "vdot": True,
    # The owner to confirm each, then True (docs/SOURCES.md, "State road layers, Pennsylvania
    # to Maine"). Connecticut's data is "for informational purposes only", at the user's own
    # risk; no terms are stated for the other four.
    "ctdot": False,
    "penndot": False,
    "penndot-2021": False,
    "vtrans": False,
    "mainedot": False,
    # The New York State Terms of Use: a contract in which the user indemnifies the State.
    "nysdot": False,
    # The Carolinas (docs/SOURCES.md, "State road layers, North Carolina to Florida"): NCDOT
    # states only that it is not liable, SCDOT nothing on the layer.
    "ncdot": False,
    "scdot": False,
    # Georgia and Florida (docs/SOURCES.md, "Georgia and Florida road data"). Florida's are public
    # records, public domain as FDOT's other layers are (the owner, 2026-11-26).
    "fdot": True,
    "fl-miami-dade": True,
    "fl-palm-beach": True,
    "fl-orange": True,
    # The county's Terms of Use allow no copying without its written permission.
    "fl-broward": False,
    # No terms stated, or "for reference purposes only" (Columbus).
    "ga-atlanta": False,
    "ga-arc": False,
    "ga-dekalb": False,
    "ga-columbus": False,
    "ga-athens": False,
}
# Sources matched and reported but never marked: VDOT's list stops at October 2023,
# and OSM is likely the better record there (the owner, 2026-10-19: "Since it's
# stale, just report it for comparison. It's likely OSM is better."). Their rows
# read "would add" in the report and the log counts them apart.
# The same goes for the 2021 exports of Pennsylvania's signals, South Carolina's and
# metropolitan Atlanta's.
REPORT_ONLY = frozenset({"vdot", "penndot-2021", "scdot", "ga-arc"})
SOURCES = frozenset(LICENCE_CONFIRMED)

# Metres. JUNCTION_M covers a divided road's junction nodes around DDOT's point (on
# the District's route centreline) without reaching the next junction on an
# ordinary block; OSM_SIGNAL_M is the junction model's approach walk
# (`routemaker.trace_junctions.APPROACH_M`), the reach in which it already reads an
# OSM signal as this junction's.
JUNCTION_M = 20.0
OSM_SIGNAL_M = 30.0

# Service roads that never make a signalised junction on their own. A signalised
# entrance (a plain `service` road) still counts.
MINOR_SERVICE = frozenset({"alley", "parking_aisle", "driveway", "drive-through"})

# DDOT's STATUS values (and the like in other agencies' lists) that say a signal is
# not running. Read as words, lower-cased; anything else is taken as in service.
NOT_IN_SERVICE = ("remov", "propos", "plan", "design", "construct", "abandon", "inactive",
                  "retired", "future")  # fmt: skip

EARTH_M = 6_371_000.0


class SignalListInvalid(ValueError):
    """The installed file has a row the rebuild cannot read."""


@dataclass(frozen=True)
class Signal:
    feature_id: str
    source: str
    lon: float
    lat: float
    kind: str = "signal"

    def to_json(self) -> dict:
        return {
            "id": self.feature_id,
            "source": self.source,
            "lon": round(self.lon, 7),
            "lat": round(self.lat, 7),
            "kind": self.kind,
        }


def in_service(status: object) -> bool:
    if status is None:
        return True
    text = str(status).strip().lower()
    return not any(word in text for word in NOT_IN_SERVICE)


def _yes(value: object) -> bool:
    return str(value or "").strip().lower() in {"yes", "y", "true", "1"}


def _rows(
    doc: Mapping,
    source: str,
    *,
    keep=lambda props: (True, ""),
    kind=lambda props: "signal",
    id_fields: Sequence[str] = ("GLOBALID", "OBJECTID"),
    id_prefix: str | None = None,
) -> tuple[list[dict], dict[str, int]]:
    """A layer (GeoJSON as fetched) as installed rows, and how many records each
    reason left out. `keep` says whether a record is a running signal (and why
    not); `kind` names a HAWK. Field names are read in upper case whatever case the
    layer gives them (a hosted layer's `objectid`, `GlobalID`). Each id is
    `<id_prefix>:<the first id field with a value>`, the prefix the source unless
    given (Alexandria's HAWKs are `alexandria-hawk:`)."""
    rows: list[dict] = []
    dropped: dict[str, int] = defaultdict(int)
    seen: set[str] = set()
    for feature in doc.get("features", []):
        props = {str(k).upper(): v for k, v in (feature.get("properties") or {}).items()}
        geometry = feature.get("geometry") or {}
        if geometry.get("type") != "Point" or not geometry.get("coordinates"):
            dropped["no point"] += 1
            continue
        kept, reason = keep(props)
        if not kept:
            dropped[reason] += 1
            continue
        key = next((props[f] for f in id_fields if props.get(f) not in (None, "")), None)
        feature_id = f"{id_prefix or source}:{key}"
        if key is None or feature_id in seen:
            dropped["no id or a repeated id"] += 1
            continue
        seen.add(feature_id)
        lon, lat = geometry["coordinates"][:2]
        rows.append(Signal(feature_id, source, float(lon), float(lat), kind(props)).to_json())
    return rows, dict(dropped)


def _status(props: Mapping, field_name: str) -> tuple[bool, str]:
    value = props.get(field_name)
    return (True, "") if in_service(value) else (False, f"{field_name} {value}")


def ddot_rows(doc: Mapping) -> tuple[list[dict], dict[str, int]]:
    """DDOT Traffic Signals: every record whose `STATUS` says it runs; `HAWK` yes is
    a HAWK."""
    return _rows(
        doc,
        "ddot",
        keep=lambda props: _status(props, "STATUS"),
        kind=lambda props: "hawk" if _yes(props.get("HAWK")) else "signal",
    )


# MDOT SHA's traffic control device type for a traffic control signal. The layer
# also lists beacons, pre-emption gear, detectors and signs, none of them a signal.
MDOT_SIGNAL_TYPE = "1"


def mdot_sha_rows(doc: Mapping) -> tuple[list[dict], dict[str, int]]:
    """MDOT SHA Traffic Signals: traffic control signals (`TCD_Type` 1) that are
    not `Proposed` (`OWNER_DESC`). It covers county and city signals as well as the
    state's, except Baltimore City's."""

    def keep(props: Mapping) -> tuple[bool, str]:
        device = str(props.get("TCD_TYPE") or "").strip()
        if device != MDOT_SIGNAL_TYPE:
            return False, f"device type {device or 'none'}"
        return _status(props, "OWNER_DESC")

    return _rows(doc, "mdot-sha", keep=keep, id_fields=("SIGNAL_ID", "OBJECTID"))


# MDOT SHA's device types for a beacon that flashes at a junction: a Warning Beacon
# (the device at Connecticut Ave and Baltimore St, Kensington, where the owner met a
# flashing red to the side street against free-flowing traffic, 2026-10-20) and an
# Intersection Control Beacon. An ICB may flash red to every approach, an all-way stop,
# which the list does not tell from a two-way one; the owner chose to read them all
# (2026-10-20, "Include"), and a junction is then read by its mapped signs, or where
# there are none by its roads' stress (`intersections.beacon_control`). A School
# Warning Beacon flashes only at school times and is left out.
MDOT_BEACON_TYPES = {"2": "Intersection Control Beacon", "3": "Warning Beacon"}
# The file `scripts/install_reference_data.py --md-signals` writes beside signals.json
# and `manage.py load_flashing_signals` loads (`core.flashing_signals`): the junction
# model prices a signal the map has within reach of one as no signal, at plan time.
BEACONS_FILE_NAME = "flashing-signals.json"


def _road_name(value: object) -> str:
    """ "CONNECTICUT AVE" as "Connecticut Ave"; MDOT's "(MB)" and the like kept as given."""
    words = str(value or "").split()
    return " ".join(w if w.startswith("(") else w.capitalize() for w in words)


def mdot_sha_beacons(doc: Mapping, signals: Sequence[Mapping] = ()) -> dict:
    """MDOT SHA's junction beacons (`MDOT_BEACON_TYPES`, not `Proposed`) as a
    `load_flashing_signals` file. A beacon within `OSM_SIGNAL_M` of a signal in
    `signals` (the installed rows) is left out: the junction has a signal too, and the
    signal is what stops traffic there."""
    rows: list[dict] = []
    dropped: dict[str, int] = defaultdict(int)
    near_signal = [(r["lon"], r["lat"]) for r in signals if r.get("kind") == "signal"]
    for feature in doc.get("features", []):
        props = {str(k).upper(): v for k, v in (feature.get("properties") or {}).items()}
        device = str(props.get("TCD_TYPE") or "").strip()
        if device not in MDOT_BEACON_TYPES:
            continue
        geometry = feature.get("geometry") or {}
        if geometry.get("type") != "Point" or not geometry.get("coordinates"):
            dropped["no point"] += 1
            continue
        if not in_service(props.get("OWNER_DESC")):
            dropped[f"OWNER_DESC {props.get('OWNER_DESC')}"] += 1
            continue
        key = next(
            (props[f] for f in ("SIGNAL_ID", "OBJECTID") if props.get(f) not in (None, "")), None
        )
        if key is None:
            dropped["no id"] += 1
            continue
        lon, lat = (float(v) for v in geometry["coordinates"][:2])
        if any(metres(lon, lat, x, y) <= OSM_SIGNAL_M for x, y in near_signal):
            dropped["a signal at the same junction"] += 1
            continue
        roads = [_road_name(props.get(f)) for f in ("MR_ROAD_NAME", "SR_ROAD_NAME")]
        rows.append(
            {
                "id": f"mdot-sha:{key}",
                "name": " and ".join(r for r in roads if r) or "An unnamed junction",
                "lon": round(lon, 7),
                "lat": round(lat, 7),
                "evidence": f"MDOT SHA Traffic Signals, TCD_Type {device} "
                f"({MDOT_BEACON_TYPES[device]}), SIGNAL_ID {key}",
            }
        )
    if len({r["id"] for r in rows}) != len(rows):
        raise SignalListInvalid("two MDOT SHA beacons share an id")
    return {"version": 1, "source": "mdot-sha", "rows": rows, "dropped": dict(dropped)}


def arlington_rows(doc: Mapping) -> tuple[list[dict], dict[str, int]]:
    """Arlington County's Intersection Points: `TrafficControlType` Signalized, not
    still in design or construction (`ActiveProjectStatus`), and not retired (any
    field named for retirement with a value)."""

    def keep(props: Mapping) -> tuple[bool, str]:
        control = str(props.get("TRAFFICCONTROLTYPE") or "")
        if control.strip().lower() != "signalized":
            return False, f"control {control or 'none'}"
        retired = [k for k, v in props.items() if "retire" in k.lower() and v not in (None, "")]
        if retired:
            return False, "retired"
        status = str(props.get("ACTIVEPROJECTSTATUS") or "").strip().lower()
        if status in {"design", "construction"}:
            return False, f"ActiveProjectStatus {props.get('ACTIVEPROJECTSTATUS')}"
        return True, ""

    return _rows(doc, "arlington", keep=keep)


def _alexandria_is_hawk(props: Mapping) -> bool | None:
    """Whether an Alexandria record's `SIGNAL_TYPE` is HAWK; None where the record
    has no such field."""
    if props.get("SIGNAL_TYPE") in (None, ""):
        return None
    return str(props["SIGNAL_TYPE"]).strip().upper() == "HAWK"


def alexandria_rows(doc: Mapping, kind: str = "signal") -> tuple[list[dict], dict[str, int]]:
    """City of Alexandria Smart Mobility Data, `kind` "signal" (layer 9) or "hawk"
    (layer 0 fetched with `signal_type = 'HAWK'`). Both layers serve the whole
    intersection table (257 records on 2026-10-20), so by `SIGNAL_TYPE` the signal
    list leaves out the HAWKs and the HAWK list everything else: a layer fetched
    without the filter counts no signal twice. A record without a `SIGNAL_TYPE` is
    a signal, so the HAWK list leaves it out."""

    def keep(props: Mapping) -> tuple[bool, str]:
        hawk = _alexandria_is_hawk(props)
        if kind == "hawk":
            if hawk:
                return True, ""
            return False, "no signal_type" if hawk is None else "not a HAWK"
        return (False, "a HAWK, read from --alexandria-hawks") if hawk else (True, "")

    return _rows(
        doc,
        "alexandria",
        keep=keep,
        kind=lambda props: kind,
        id_prefix="alexandria-hawk" if kind == "hawk" else None,
    )


def _vdot_kind(subtype: object) -> str | None:
    """VDOT's `ASSET_SUBTYPE` as a kind: a Pedestrian Hybrid Beacon is a HAWK, a
    Traffic Signal a signal, an Intersection Flasher neither. Read by its words, so
    the coded value's name ("1-Traffic Signal") and its description both read."""
    text = str(subtype or "").strip().lower()
    if "hybrid" in text or "beacon" in text:
        return "hawk"
    if "signal" in text and "flash" not in text:
        return "signal"
    return None


def vdot_rows(doc: Mapping) -> tuple[list[dict], dict[str, int]]:
    """VDOT HMMS Traffic Signals (2023 Snapshot): `ASSET_SUBTYPE` Traffic Signal
    or Pedestrian Hybrid Beacon (an Intersection Flasher is left out) whose
    `STATUS` is Active (code `Active`, name `3-Active`). Every Virginia signal VDOT
    kept in HMMS up to October 2023, Fairfax's and the other counties' included; the
    snapshot is not updated. A record whose subtype reads as neither is counted by
    its value, so a layer coded otherwise shows in the installer's output."""

    def keep(props: Mapping) -> tuple[bool, str]:
        if _vdot_kind(props.get("ASSET_SUBTYPE")) is None:
            return False, f"subtype {props.get('ASSET_SUBTYPE') or 'none'}"
        status = str(props.get("STATUS") or "").strip().lower()
        if "active" not in status:
            return False, f"STATUS {props.get('STATUS') or 'none'}"
        return True, ""

    return _rows(doc, "vdot", keep=keep, kind=lambda props: _vdot_kind(props["ASSET_SUBTYPE"]))


def _middle(geometry: Mapping) -> dict | None:
    """The point halfway along a line's longest part, for a layer that draws a junction as a
    short line; None for no line."""
    from shapely.geometry import shape

    if geometry.get("type") not in ("LineString", "MultiLineString"):
        return None
    drawn = shape(geometry)
    if drawn.is_empty:
        return None
    longest = max(getattr(drawn, "geoms", [drawn]), key=lambda part: part.length)
    point = longest.interpolate(0.5, normalized=True)
    return {"type": "Point", "coordinates": [point.x, point.y]}


# CTDOT's `INTS_TRAFFIC_CONTROL`: signalized with and without a pedestrian signal, and a
# pedestrian hybrid beacon.
CTDOT_SIGNALS = {"6": "signal", "7": "signal", "13": "hawk"}


def ctdot_rows(doc: Mapping) -> tuple[list[dict], dict[str, int]]:
    """CTDOT's intersections whose traffic control is a signal, each a short line along the
    route and read at its middle."""
    held = (
        {**f, "geometry": _middle(f.get("geometry") or {})}
        for f in doc["features"]
        if f["properties"].get("INTS_TRAFFIC_CONTROL") in CTDOT_SIGNALS
    )
    return _rows(
        {"features": held},
        "ctdot",
        kind=lambda props: CTDOT_SIGNALS[props["INTS_TRAFFIC_CONTROL"]],
        id_fields=("INTS_INTER_ID",),
    )


def _equal(field_name: str, wanted: str):
    def keep(props: Mapping) -> tuple[bool, str]:
        value = props.get(field_name)
        return value == wanted, f"{field_name} {value}"

    return keep


def nysdot_rows(doc: Mapping) -> tuple[list[dict], dict[str, int]]:
    """NYSDOT's three-color signals still in use; the layer lists street lights and beacons too."""

    def keep(props: Mapping) -> tuple[bool, str]:
        if props.get("RETIRED") not in (None, ""):
            return False, "retired"
        return _equal("SIGNALTYPE", "3-Color Signal")(props)

    return _rows(doc, "nysdot", keep=keep, id_fields=("OBJECTID",))


def ncdot_intersection_rows(doc: Mapping) -> tuple[list[dict], dict[str, int]]:
    """The signals NCDOT's intersection inventory adds to its own list: the cities', and those
    seen from the air."""

    def keep(props: Mapping) -> tuple[bool, str]:
        if props.get("TRAFFICCONTROLTYPE") != 5:
            return False, "not a signal"
        return props.get("TRAFFICCONTROLSOURCE") not in ("NCDOT", "Default"), "in ncdot-signals"

    return _rows(doc, "ncdot", keep=keep, id_fields=("KEYINTERSECTIONID",))


def scdot_rows(doc: Mapping) -> tuple[list[dict], dict[str, int]]:
    """SCDOT's signals, not its flashers; each record is a one-point MultiPoint."""
    held = (
        {**f, "geometry": {"type": "Point", "coordinates": f["geometry"]["coordinates"][0]}}
        for f in doc["features"]
        if f.get("geometry")
    )
    return _rows(
        {"features": held},
        "scdot",
        keep=lambda props: (props.get("HAS_SIGNAL") == "X", "no signal marked"),
        id_fields=("FID",),
    )


# -- Georgia and Florida


def _coded(field_name: str, kinds: Mapping[str, str], keep=lambda props: (True, "")):
    """`keep` and `kind` for a list whose `field_name` says what each device is: `kinds` names
    the signals and hybrid beacons among them, and every other device is left out."""

    def kept(props: Mapping) -> tuple[bool, str]:
        device = str(props.get(field_name) or "none").strip()
        return keep(props) if device in kinds else (False, f"{field_name} {device}")

    return {"keep": kept, "kind": lambda props: kinds[str(props[field_name]).strip()]}


# FDOT's RCI Handbook, chapter 7: 02 a traffic signal, 03 a mid-block pedestrian control, 05 a
# school intersection's. Left out: 01, a flashing beacon, and 04, a firehouse's.
FDOT_SIGNALS = {"02": "signal", "03": "hawk", "05": "signal"}
# Miami-Dade's `CNSTRSTAT`: 3 existing, 4 reconstructing; the rest future, new or removed.
MIAMI_DADE_RUNNING = ("3", "4")
PALM_BEACH_SIGNALS = {
    "FULL SIGNAL": "signal", "SCHOOL SIGNAL": "signal", "PEDESTRIAN SIGNAL": "hawk",
    "MID BLOCK PEDESTRIAN SIGNAL": "hawk",
}  # fmt: skip
PALM_BEACH_RUNNING = ("ACTIVE", "MAINTAINED BY OTHERS")
ORANGE_SIGNALS = dict.fromkeys(
    (
        "Non Orlando traffic signal",
        "Orlando traffic signal",
        "Orlando traffic signal controlled by OC",
        "OC signal timed by Orlando",
        "Isolated Intersection (no remote monitoring)",
    ),
    "signal",
)
# The Atlanta region's `SIGNAL`: 1 and 2 signals, 3 one for bikes or people on foot. The rest are
# ramp meters, roundabouts and the like.
ARC_SIGNALS = {"1": "signal", "2": "signal", "3": "hawk"}


def _any_of(field_name: str, wanted: Sequence[str]):
    def keep(props: Mapping) -> tuple[bool, str]:
        value = str(props.get(field_name) or "none").strip()
        return value in wanted, f"{field_name} {value}"

    return keep


def palm_beach_rows(doc: Mapping) -> tuple[list[dict], dict[str, int]]:
    """Palm Beach County's signals, each a multipoint of one point, its fields named for the
    tables they were joined from."""
    held = (
        {
            "properties": {k.rsplit(".", 1)[-1]: v for k, v in f["properties"].items()},
            "geometry": {"type": "Point", "coordinates": points[0]} if points else None,
        }
        for f in doc["features"]
        for points in [(f.get("geometry") or {}).get("coordinates")]
    )
    return _rows(
        {"features": held},
        "fl-palm-beach",
        **_coded("SIG_TYP_DESC", PALM_BEACH_SIGNALS, _any_of("SIGNAL_STATUS", PALM_BEACH_RUNNING)),
        id_fields=("INT_NO", "OBJECTID"),
    )


@dataclass(frozen=True)
class StateSignals:
    """One signal list of a state beyond the first map's: how its records are read, and
    terms the owner has not accepted (`--accept-terms`)."""

    rows: Callable[[Mapping], tuple[list[dict], dict[str, int]]]
    terms: str | None = None


_NO_TERMS = "its publisher states no terms, so the owner has to accept them (docs/SOURCES.md)"
GEORGIA_FLORIDA_SIGNALS = {
    "fdot-signals": StateSignals(
        partial(_rows, source="fdot", **_coded("VALUE_", FDOT_SIGNALS), id_fields=("FID",))
    ),
    "miami-dade-signals": StateSignals(
        partial(
            _rows,
            source="fl-miami-dade",
            **_coded("ASSETTYPE", {"1": "signal"}, _any_of("CNSTRSTAT", MIAMI_DADE_RUNNING)),
            id_fields=("ASSETID", "OBJECTID"),
        )
    ),
    "palm-beach-signals": StateSignals(palm_beach_rows),
    "orange-signals": StateSignals(
        partial(
            _rows,
            source="fl-orange",
            **_coded("TYPE", ORANGE_SIGNALS),
            id_fields=("FID",),
        )
    ),
    "broward-signals": StateSignals(
        partial(
            _rows,
            source="fl-broward",
            **_coded("DEVICE_TYP", {"SIGNALIZED_INT": "signal", "PEDESTRIAN": "hawk"}),
        ),
        terms="the county's Terms of Use allow no copying without its written permission",
    ),
    "atlanta-signals": StateSignals(
        partial(
            _rows,
            source="ga-atlanta",
            kind=lambda props: "hawk" if _yes(props.get("PHB")) else "signal",
        ),
        terms=_NO_TERMS,
    ),
    "dekalb-signals": StateSignals(partial(_rows, source="ga-dekalb"), terms=_NO_TERMS),
    "athens-signals": StateSignals(partial(_rows, source="ga-athens"), terms=_NO_TERMS),
    "columbus-signals": StateSignals(
        partial(_rows, source="ga-columbus"),
        terms='the city gives it "for reference purposes only"',
    ),
    "arc-signals-2021": StateSignals(
        partial(_rows, source="ga-arc", **_coded("SIGNAL", ARC_SIGNALS), id_fields=("FID",)),
        terms=_NO_TERMS,
    ),
}

# By the name each was fetched under (`--state-layer`). Pennsylvania's three lists share the
# state's signal number, and the current ones come first, so 2021's adds only what they lack.
STATE_SIGNALS = {
    "penndot-signals-live": StateSignals(
        partial(
            _rows, source="penndot", keep=_equal("STATUS", "Operational"), id_fields=("TSAMS_ID",)
        )
    ),
    "penndot-signals-dvrpc": StateSignals(
        partial(
            _rows,
            source="penndot",
            keep=_equal("DEVICE_STA", "Operational"),
            id_fields=("TSAMS_SIGN",),
        )
    ),
    "penndot-signals-2021": StateSignals(
        partial(
            _rows,
            source="penndot-2021",
            id_prefix="penndot",
            keep=_equal("DEVICE_STA", "Operational"),
            id_fields=("TSAMS_SIGN",),
        )
    ),
    "ctdot-intersections": StateSignals(ctdot_rows),
    "vtrans-signals-state": StateSignals(
        partial(_rows, source="vtrans", id_fields=("SIGNALID", "GLOBALID"))
    ),
    "vtrans-signals-town": StateSignals(partial(_rows, source="vtrans")),
    "mainedot-signals": StateSignals(
        partial(
            _rows,
            source="mainedot",
            keep=_equal("SIGNAL_BEACON", "Signal"),
            id_fields=("ASSET_SYS_ID",),
        )
    ),
    "nysdot-signals": StateSignals(
        nysdot_rows,
        terms="the New York State Terms of Use are a contract, and the user indemnifies the State",
    ),
    # North Carolina and South Carolina.
    "ncdot-signals": StateSignals(
        partial(_rows, source="ncdot", keep=_equal("FLASHER", "Signal"), id_fields=("SIGNAL",)),
        terms="NCDOT states no license, only that it is not liable for errors",
    ),
    "ncdot-intersections": StateSignals(
        ncdot_intersection_rows,
        terms="NCDOT says it was made for safety analysis and states no license",
    ),
    "scdot-signals": StateSignals(
        scdot_rows, terms="SCDOT states no license, and its website's terms forbid reuse"
    ),
    **GEORGIA_FLORIDA_SIGNALS,
}


def load(path: Path) -> tuple[Signal, ...]:
    """The installed signals, or none (with a warning) where not installed."""
    if not path.exists():
        logger.warning(
            "%s is absent, so no agency signal list is read (DDOT, MDOT SHA, VDOT, "
            "Arlington, Alexandria): the map keeps OSM's signals only. Install it with "
            "scripts/install_reference_data.py --dc-signals (and the others' flags)",
            path,
        )
        return ()
    out = []
    unlicensed: dict[str, int] = defaultdict(int)
    for row in json.loads(path.read_text()):
        missing = [key for key in ("id", "source", "lon", "lat", "kind") if key not in row]
        if missing:
            raise SignalListInvalid(f"{path}: record {row.get('id')!r}: no {', '.join(missing)}")
        if row["source"] not in SOURCES:
            raise SignalListInvalid(f"{path}: record {row['id']}: unknown source {row['source']!r}")
        if row["kind"] not in KINDS:
            raise SignalListInvalid(f"{path}: record {row['id']}: unknown kind {row['kind']!r}")
        if not LICENCE_CONFIRMED[row["source"]]:
            unlicensed[row["source"]] += 1
            continue
        out.append(
            Signal(row["id"], row["source"], float(row["lon"]), float(row["lat"]), row["kind"])
        )
    for source, count in sorted(unlicensed.items()):
        logger.warning(
            "%s: %d %s signals installed but not read, their licence not yet confirmed "
            "(agency_signals.LICENCE_CONFIRMED; docs/SOURCES.md)",
            path,
            count,
            source,
        )
    return tuple(out)


def _counts_as_junction_arm(tags: Mapping[str, str]) -> bool:
    return signals.is_road(tags) and tags.get("service") not in MINOR_SERVICE


def near_nodes(ways: Iterable, agency: Sequence[Signal]) -> dict[int, tuple[float, float]]:
    """The located way nodes within about `JUNCTION_M` of an agency signal (by grid
    cell, so a little more), with their locations. Matching looks at these alone:
    the whole region's nodes would not fit in the rebuild's memory as a dict."""
    cell_deg = JUNCTION_M / 111_320.0

    def cell(lon: float, lat: float) -> tuple[int, int]:
        return (math.floor(lon / cell_deg), math.floor(lat / cell_deg))

    # A cell is JUNCTION_M north to south and about 0.78 of it east to west at the
    # region's latitude (38.5 to 39.5 N), so three cells each way reach past it.
    wanted: set[tuple[int, int]] = set()
    for signal in agency:
        cx, cy = cell(signal.lon, signal.lat)
        wanted.update((x, y) for x in range(cx - 3, cx + 4) for y in range(cy - 3, cy + 4))
    out: dict[int, tuple[float, float]] = {}
    for way in ways:
        for index, lon, lat in way.located_points():
            if cell(lon, lat) in wanted:
                out.setdefault(way.node_ids[index], (lon, lat))
    return out


def _arms(ways: Iterable, keep, only: Mapping[int, object]) -> dict[int, int]:
    """Each node in `only`'s number of arms on the ways `keep` takes: two where a way
    passes through it, one where a way ends there (a closed way's two ends, one node,
    make two)."""
    arms: dict[int, int] = defaultdict(int)
    for way in ways:
        if not keep(way.tags):
            continue
        nodes = way.node_ids
        last = len(nodes) - 1
        for index, node in enumerate(nodes):
            if node in only:
                arms[node] += 1 if index in (0, last) else 2
    return arms


def junction_nodes(
    ways: Sequence, located: Mapping[int, tuple[float, float]]
) -> dict[int, tuple[float, float]]:
    """Road junction nodes among `located`, with their locations: three or more
    road arms."""
    arms = _arms(ways, _counts_as_junction_arm, located)
    return {node: located[node] for node, count in arms.items() if count >= 3}


def _way_name(tags: Mapping[str, str]) -> str:
    return str(tags.get("name") or "").strip().lower()


def junction_names(ways: Sequence, junctions: Mapping[int, object]) -> dict[int, frozenset[str]]:
    """The names (`name`, lower-cased) of the road ways through each node in
    `junctions`, as `_counts_as_junction_arm` counts its arms; an unnamed way adds
    none."""
    names: dict[int, set[str]] = defaultdict(set)
    for way in ways:
        if not _counts_as_junction_arm(way.tags):
            continue
        name = _way_name(way.tags)
        if not name:
            continue
        for node in way.node_ids:
            if node in junctions:
                names[node].add(name)
    return {node: frozenset(names.get(node, ())) for node in junctions}


def named_links(ways: Sequence, located: Mapping[int, object]) -> dict[int, list[tuple[str, int]]]:
    """Each located node's neighbours along a named road way, with the way's name:
    for walking one carriageway of a road (`one_junction`). A divided road's two
    carriageways meet only by the cross streets between them, so walking a name
    from a node stays on its own carriageway."""
    links: dict[int, list[tuple[str, int]]] = defaultdict(list)
    for way in ways:
        if not _counts_as_junction_arm(way.tags):
            continue
        name = _way_name(way.tags)
        if not name:
            continue
        nodes = way.node_ids
        for a, b in zip(nodes, nodes[1:], strict=False):
            if a in located and b in located:
                links[a].append((name, b))
                links[b].append((name, a))
    return links


def _along(start: int, name: str, links: Mapping[int, list[tuple[str, int]]]) -> set[int]:
    """The nodes reached from `start` along ways named `name`."""
    seen = {start}
    frontier = [start]
    while frontier:
        node = frontier.pop()
        for link_name, other in links.get(node, ()):
            if link_name == name and other not in seen:
                seen.add(other)
                frontier.append(other)
    return seen


def one_junction(
    near: Sequence[tuple[float, int]],
    names: Mapping[int, frozenset[str]],
    links: Mapping[int, list[tuple[str, int]]] | None = None,
) -> list[tuple[float, int]]:
    """Of the junction nodes near an agency point (nearest first), those of the
    agency's junction. It is anchored on the node with the most named roads (the
    nearer of equals): a plain entrance a few metres nearer the point than the real
    junction is not taken for it. A node on the anchor's own carriageway (reached
    along a way of one of its names, `links`) is another junction where a road of a
    new name meets it (a side street along the avenue) or no other road of the
    anchor's does (an entrance); it is the same junction where it has the anchor's
    cross street (that street's other carriageway). A node off the anchor's
    carriageways (across a median) is the same junction where it shares a name with
    the anchor: the avenue's other carriageway, whatever the cross street is called
    there or where the crossover is unnamed. Where the anchor has no named road,
    nothing tells them apart and every node is kept."""
    if not near:
        return []
    anchor = max(near, key=lambda item: (len(names.get(item[1], ())), -item[0]))[1]
    mine = names.get(anchor, frozenset())
    if not mine:
        return list(near)
    links = links or {}
    along = {name: _along(anchor, name, links) for name in mine}
    kept = []
    for distance, node in near:
        here = names.get(node, frozenset())
        if node != anchor:
            carriageway = [name for name in mine if node in along[name]]
            if carriageway:
                others = mine - set(carriageway)
                if here - mine or not here & others:
                    continue
            elif not here & mine:
                continue
        kept.append((distance, node))
    return kept


def crossing_nodes(
    ways: Sequence, located: Mapping[int, tuple[float, float]]
) -> dict[int, tuple[float, float]]:
    """Nodes among `located` where a crossing way meets a road, with their locations."""
    crossing = {
        node
        for way in ways
        if signals.is_crossing_way(way.tags)
        for node in way.node_ids
        if node in located
    }
    road = {
        node
        for way in ways
        if signals.is_road(way.tags)
        for node in way.node_ids
        if node in crossing
    }
    return {node: located[node] for node in road}


class _Grid:
    """Points bucketed by a cell of about `cell_m`, for "what is within r metres"."""

    def __init__(self, points: Mapping[int, tuple[float, float]], cell_m: float) -> None:
        self.cell_deg = cell_m / 111_320.0
        self.points = points
        self.cells: dict[tuple[int, int], list[int]] = defaultdict(list)
        for key, (lon, lat) in points.items():
            self.cells[self._cell(lon, lat)].append(key)

    def _cell(self, lon: float, lat: float) -> tuple[int, int]:
        return (math.floor(lon / self.cell_deg), math.floor(lat / self.cell_deg))

    def within(self, lon: float, lat: float, radius_m: float) -> list[tuple[float, int]]:
        """(distance, key) of every point within `radius_m`, nearest first."""
        cos_lat = math.cos(math.radians(lat))
        reach = math.ceil(radius_m / 111_320.0 / max(cos_lat, 0.1) / self.cell_deg)
        cx, cy = self._cell(lon, lat)
        found = []
        for x in range(cx - reach, cx + reach + 1):
            for y in range(cy - reach, cy + reach + 1):
                for key in self.cells.get((x, y), ()):
                    plon, plat = self.points[key]
                    distance = metres(lon, lat, plon, plat)
                    if distance <= radius_m:
                        found.append((distance, key))
        return sorted(found)


def metres(lon1: float, lat1: float, lon2: float, lat2: float) -> float:
    """Equirectangular distance; within a few hundred metres it is exact enough."""
    x = math.radians(lon2 - lon1) * math.cos(math.radians((lat1 + lat2) / 2))
    y = math.radians(lat2 - lat1)
    return EARTH_M * math.hypot(x, y)


@dataclass
class Match:
    """What the list did to the map: the nodes to mark and a count of each outcome
    per source, for the log and the rebuild's report."""

    nodes: set[int] = field(default_factory=set)
    already_in_osm: dict[str, int] = field(default_factory=lambda: defaultdict(int))
    added: dict[str, int] = field(default_factory=lambda: defaultdict(int))
    # A report-only source's signals OSM lacks: counted, never marked.
    would_add: dict[str, int] = field(default_factory=lambda: defaultdict(int))
    unmatched: dict[str, int] = field(default_factory=lambda: defaultdict(int))
    # (signal id, lon, lat, outcome, marked node ids) per signal, for the report.
    rows: list[tuple[str, float, float, str, tuple[int, ...]]] = field(default_factory=list)


@stage_timing.step
def match(
    agency: Sequence[Signal],
    ways: Sequence,
    osm_signals: Mapping[int, tuple[float, float]],
) -> Match:
    """Which junction nodes the agency signals mark (the module docstring's rules)."""
    result = Match()
    if not agency:
        return result
    located = near_nodes(ways, agency)
    junction_points = junction_nodes(ways, located)
    junctions = _Grid(junction_points, JUNCTION_M)
    names = junction_names(ways, junction_points)
    links = named_links(ways, located)
    crossings = _Grid(crossing_nodes(ways, located), JUNCTION_M)
    osm = _Grid(osm_signals, OSM_SIGNAL_M)
    for signal in agency:
        if signal.kind == "hawk":
            near = crossings.within(signal.lon, signal.lat, JUNCTION_M)[:1]
        else:
            near = one_junction(junctions.within(signal.lon, signal.lat, JUNCTION_M), names, links)
        marked = tuple(node for _distance, node in near)
        if any(
            _osm_signal_is_ours(osm.points[key], marked, junctions)
            for _distance, key in osm.within(signal.lon, signal.lat, OSM_SIGNAL_M)
        ):
            result.already_in_osm[signal.source] += 1
            result.rows.append((signal.feature_id, signal.lon, signal.lat, "in OSM", ()))
            continue
        if not marked:
            result.unmatched[signal.source] += 1
            result.rows.append((signal.feature_id, signal.lon, signal.lat, "unmatched", ()))
            continue
        if signal.source in REPORT_ONLY:
            result.would_add[signal.source] += 1
            result.rows.append((signal.feature_id, signal.lon, signal.lat, "would add", marked))
            continue
        result.added[signal.source] += 1
        result.nodes.update(marked)
        result.rows.append((signal.feature_id, signal.lon, signal.lat, "added", marked))
    return result


def _osm_signal_is_ours(point: tuple[float, float], ours: tuple[int, ...], junctions) -> bool:
    """Whether an OSM signal near an agency point is that point's: its nearest
    junction node is one the point marks, or none is in the approach's reach of it
    (a stop line out on an arm), or the point marks none."""
    if not ours:
        return True
    nearest = junctions.within(point[0], point[1], OSM_SIGNAL_M)[:1]
    return not nearest or nearest[0][1] in ours


def node_tags(nodes: Iterable[int]) -> dict[int, dict[str, str]]:
    """The extract's node tags for the nodes `match` marks."""
    return {node: {NODE_TAG: "yes"} for node in nodes}


def is_osm_signal(tags: Mapping[str, str]) -> bool:
    """A node OSM already maps as a signal: `highway=traffic_signals`, or a crossing
    node tagged with one (`pipeline.signals.is_signalised`)."""
    if tags.get("highway") == "traffic_signals":
        return True
    return tags.get("highway") == "crossing" and signals.is_signalised(tags)


def bounds(agency: Sequence[Signal], margin_m: float = OSM_SIGNAL_M) -> tuple[float, ...]:
    """(west, south, east, north) around every agency signal, with a margin."""
    lons = [s.lon for s in agency]
    lats = [s.lat for s in agency]
    pad = margin_m / 111_320.0 * 2
    return (min(lons) - pad, min(lats) - pad, max(lons) + pad, max(lats) + pad)


@stage_timing.step
def read_osm_signals(pbf: Path | str, box: tuple[float, ...]) -> dict[int, tuple[float, float]]:
    """The extract's signal nodes inside `box`, with their locations: one pass over
    the nodes that carry a `highway` tag."""
    import osmium

    west, south, east, north = box
    found: dict[int, tuple[float, float]] = {}
    processor = osmium.FileProcessor(str(pbf), osmium.osm.NODE).with_filter(
        osmium.filter.KeyFilter("highway")
    )
    for node in processor:
        lon, lat = node.location.lon, node.location.lat
        if not (west <= lon <= east and south <= lat <= north):
            continue
        if is_osm_signal({tag.k: tag.v for tag in node.tags}):
            found[node.id] = (lon, lat)
    return found


def summary(result: Match) -> str:
    sources = sorted(
        set(result.already_in_osm) | set(result.added) | set(result.would_add)
        | set(result.unmatched)
    )  # fmt: skip

    def line(source: str) -> str:
        if source in REPORT_ONLY:
            head = f"{source} (report only): {result.would_add.get(source, 0)} OSM lacks"
        else:
            head = f"{source}: {result.added.get(source, 0)} added"
        return (
            f"{head}, {result.already_in_osm.get(source, 0)} already in OSM, "
            f"{result.unmatched.get(source, 0)} with no junction in reach"
        )

    return "; ".join(line(source) for source in sources) or "no agency signals"


def report_csv(result: Match) -> str:
    """One CSV row per agency signal: what the rebuild did with it."""
    import csv
    import io

    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(["signal_id", "lon", "lat", "outcome", "junction_osm_nodes"])
    for feature_id, lon, lat, outcome, nodes in result.rows:
        writer.writerow([feature_id, lon, lat, outcome, " ".join(str(n) for n in nodes)])
    return out.getvalue()
