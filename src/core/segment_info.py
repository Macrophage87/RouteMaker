"""What is known about the road or path at a map spot: GET /api/segment-info.

OWNER-DECISIONS 441 and 441a: a right-click (a long press on a phone, or the
keyboard's way to the map's centre) opens a panel naming the nearest road or
path and what RouteMaker knows of it - its name and kind, its traffic stress
and why, lanes, speed limit, traffic volume, bike facility, surface, whether a
bicycle may use it and why, and on the Mass Ride map its usable width and riders
a minute - each with its source in words, US units first (OWNER-DECISIONS 85).

Read only. The way is the nearest row of the live segment table within
`SNAP_RADIUS_M` (a drawn road or path is preferred to a hidden sidewalk or
driveway a few metres nearer); its name and kind, and whether the graph lets a
bicycle on it, come from the standard router's `/locate` at the spot on the way,
as the route's own street names do. Every column newer than the oldest live
table is optional: an older table answers with what it has and says the rest is
"available after the next data update".

Privacy (OWNER-DECISIONS 395): the spot is in the query string, which neither
gunicorn's access log nor the beta's nginx records, and nothing here logs it.
"""

from __future__ import annotations

import json
import re
import threading
import time
from datetime import UTC, datetime

from django.conf import settings
from django.core.signals import request_finished, request_started
from django.db import connection

from pipeline import bus_lanes
from pipeline.schema import TRAIL_TAGS_COLUMN, validate_schema_name
from routemaker import (
    agency_lts,
    bike_space,
    coverage,
    flow,
    hazards,
    more_links,
    mtbmode,
    pavement,
    scenic,
    setting,
    sidewalks,
    singletrack,
    state_parkways,
    trail_facts,
    trail_hours,
)
from routemaker.facility import SHARED_PREFIXES
from routemaker.stress import (
    BESIDE_BUSY_ROAD_RULE,
    BUSY_RURAL_HIGHWAY_RULE,
    BUSY_STREET_RULE,
    ESTIMATED_RULE,
    FAST_MULTILANE_PREFIX,
    RURAL_EXPRESSWAY_PREFIX,
    SERVICE_ROAD_RULE,
    USE_SIDEPATH_ON_ROAD_RULE,
    USE_SIDEPATH_RULE,
    VERY_BUSY_STREET_RULE,
)
from routemaker.unnamed import unnamed_name

# How far from the spot a way may be and still be the one the rider meant: a
# right-click on a drawn road lands within a few metres of its centre line at
# street zoom; past about 100 ft it is as likely the next street.
SNAP_RADIUS_M = 30.0
# A drawn road or path this much further than a hidden way (a sidewalk mapped
# beside it, a driveway) or a mountain-bike trail (drawn only on its own layer,
# not for routes, and only while its map layer is on: OWNER-DECISIONS
# 452a, 454) is still the one meant: the rider
# clicked what the map shows as a way to ride.
DRAWN_PREFERENCE_M = 15.0
# Rows the nearest-neighbour scan reads before the distances are compared.
CANDIDATES = 24
# How far around the spot on the way `/locate` looks for its edges.
LOCATE_RADIUS_M = 8
LOCATE_TIMEOUT_S = 3.0
# The live table's columns are kept by its oid (review CH-1, speed-11): a swap or a
# rollback puts another table under the same name from another process (the `rebuild`
# container), and each check reads the name's oid first, so another table is seen at once,
# the older table's missing columns included, without an api restart. A column added in
# place keeps the oid: the columns are read again this often as well. Both answers are
# kept meanwhile: a column that is missing is not looked for on every reading. The
# promotion and the rollback also forget them in their own process (`pipeline.promotion`).
# Within one request the oid is read once: a request asks several times (routing, junctions,
# the road panel), and one answer for the whole request is the consistent one anyway.
COLUMN_RECHECK_S = 60.0

FEET_PER_METRE = 3.28084
KMH_PER_MPH = 1.609344

OSM = "OpenStreetMap"
CLASSIFIER = "RouteMaker classifier"
# A street no rater has read (`pipeline.street_estimates`).
TRAINED_MODEL = "RouteMaker's trained model"
OWNER = "Owner override"
# A stress level from a rater's row (`agency_lts.OWNER`): the raters' call, not the owner's own
# override (the owner, 2026-12-16: "We use inference considering a wide variety of data that
# includes community input"). Access, closures and surface penalties stay the owner's (OWNER).
RATERS = "RouteMaker's raters"
# Montgomery County's LTS 5 roads (fixtures/overrides/2026-10-01-owner-moco-lts5-avoid.json,
# OWNER-DECISIONS 181; docs/SOURCES.md; all retired since 2026-10-29, but a database may still
# hold them until the file is loaded again) were loaded as adjustments but are the county's
# data, not an owner's rating: their ids all start with this (`agency_lts.ADJUSTMENT_SOURCES`),
# and the panel names the county as the agency ratings do.
COUNTY_ADJUSTMENT_PREFIX = "moco-lts5-"
COUNTY = agency_lts.source_name("moco")
ROUTER = "OpenStreetMap, through RouteMaker's routing graph"
MDOT_ACCESS_SOURCE = f"{agency_lts.source_name('mdot-sha')}, Bicycle Level of Traffic Stress (2022)"
# The National Park Service's bicycle rule, federal law (`restricted_areas.nps_closures`).
NPS_ACCESS_SOURCE = (
    "36 CFR 4.30 (National Park Service: bicycles on park roads, parking areas and routes"
    " designated for bicycles), applied to OpenStreetMap, the parks' published bike rules and,"
    " in the National Capital Region, the National Park Service's road records, by the"
    " RouteMaker classifier"
)
# The Wilderness Act's bar on bicycles, federal law (`restricted_areas.wilderness_closures`).
WILDERNESS_ACCESS_SOURCE = (
    "Wilderness Act, 16 U.S.C. 1133(c), and the agencies' rules (36 CFR 261.18 in national"
    " forests, 36 CFR 4.30 in parks, 50 CFR 35.5 in refuges); boundaries from Wilderness Connect,"
    " University of Montana, applied to OpenStreetMap by the RouteMaker classifier"
)
# New York's own wilderness, in the Adirondack and Catskill Parks (the same rule's state part).
STATE_WILDERNESS_ACCESS_SOURCE = (
    "6 NYCRR 196.7 and the Adirondack Park and Catskill Park State Land Master Plans; boundaries"
    " from the U.S. Geological Survey's PAD-US, applied to OpenStreetMap by the RouteMaker"
    " classifier"
)
STATE_PARKWAY_ACCESS_SOURCE = (
    "9 NYCRR 415.5 (Long Island) and 397.3 (Niagara), applied to OpenStreetMap by the RouteMaker"
    " classifier"
)
# A state's bar on riding a sidewalk in a business district (`pipeline.business_districts`).
BUSINESS_SIDEWALK_SOURCE = (
    "75 Pa.C.S. 3508(b) and 102 (Pennsylvania); business buildings and land from OpenStreetMap"
)
# A state's or city's bar on riding any sidewalk (`pipeline.business_districts.banned`).
BANNED_SIDEWALK_SOURCE = (
    "Baltimore City Code, Art. 31, 18-8; Philadelphia Code 12-808, as the city's"
    " bicycle map states it; New York City, 34 RCNY 4-07(c)(3); New Hampshire, our reading of"
    " RSA 265:26-a and 265:143; Georgia, O.C.G.A. 40-6-144; Charleston, South Carolina, City Code"
    " 19-125"
)
NEXT_UPDATE = "Available after the next data update"

# The step words (OWNER-DECISIONS 441i-441l; 441j: "5 is just avoid").
TIER_WORDS = {
    1: "Comfortable for everyone",
    2: "Fine for adults",
    3: "For experienced cyclists",
    4: "High stress: busy, fast traffic",
    5: "Avoid",
}
# The half steps' words (441i, 441l), keyed by their lower level: 1.5 is 1 plus a half.
HALF_WORDS = {
    1: "Probably comfortable for older children",
    2: "Fine for most confident adults",
    3: "Stressful even for experienced cyclists",
    4: "A very high-stress road",
}
# Every step, 1 to 5 by halves, with its words: the editor's slider and the panel.
STEP_WORDS: dict[float, str] = dict(
    sorted(
        [(float(t), w) for t, w in TIER_WORDS.items()]
        + [(t + 0.5, w) for t, w in HALF_WORDS.items()]
    )
)


def step_value(tier: int, half: bool = False) -> float | int:
    """The level as a number: an int for a whole step (3), a float for a half (3.5)."""
    return int(tier) + 0.5 if half and int(tier) < 5 else int(tier)


def step_label(step: float) -> str:
    """'3' or '3.5'."""
    return f"{step:g}"


def words_for(tier: int, half: bool = False) -> str:
    """A step's words; a half step's own (441l)."""
    if half and int(tier) in HALF_WORDS:
        return HALF_WORDS[int(tier)]
    return TIER_WORDS.get(int(tier), "")


# Who published a traffic count (`segment.volume_source`), in the words
# docs/SOURCES.md credits them by.
VOLUME_SOURCES = {
    "ddot": "DDOT 2024 Traffic Volume, DC Open Data (CC BY 4.0, adapted)",
    "dc-roadway-block": "DC Roadway Block (DDOT / DC GIS), DC Open Data (CC BY 4.0, adapted)",
    "vdot": "VDOT",
    "mdot-sha": "State of Maryland (MDOT SHA)",
    "penndot": "PennDOT Roadway Management System traffic",
    "deldot": "DelDOT traffic counts",
    "wvdoh": "WVDOH traffic counts",
    "njdot": "NJDOT traffic counts",
    "nysdot": "NYSDOT traffic counts",
    "ctdot": "CTDOT traffic counts",
    "vtrans": "VTrans traffic counts",
    "nhdot": "NHDOT traffic counts",
    "mainedot": "MaineDOT traffic counts",
    "ncdot": "NCDOT traffic counts",
    "scdot": "SCDOT traffic counts",
    "gdot": "Georgia DOT traffic counts",
}

# Where a classifier input came from (`segment.attr_sources`).
ATTR_SOURCES = {
    "osm": OSM,
    "dc-roadway-block": "DC Roadway Block (DDOT / DC GIS), DC Open Data (CC BY 4.0, adapted)",
    "baltimore-centerline": "Open Baltimore street centerline",
    "alexandria-transport-streets": "City of Alexandria Transport Streets",
    "fdot-rci": "FDOT Roadway Characteristics Inventory",
    "fl-lee": "Lee County road centerlines",
    "fl-sarasota": "Sarasota County street file",
    "fl-hillsborough": "Hillsborough County posted speed limits",
    "fl-miami-dade": "Miami-Dade County street file",
    "fl-palm-beach": "Palm Beach County road centerlines",
    "fl-orlando": "City of Orlando street file",
    "fl-st-pete": "City of St. Petersburg street file",
    "vdot": "VDOT posted speed limits and lane inventory",
    "penndot": "PennDOT Roadway Management System",
    "penndot-local": "PennDOT local roads",
    "deldot": "DelDOT road inventory",
    "wvdoh": "WVDOH road inventory",
    "ctdot": "CTDOT speed limits",
    "mainedot": "MaineDOT public roads",
    "nysdot": "NYSDOT roadway inventory",
    "vtrans": "VTrans speed limits",
    "ncdot": "NCDOT road characteristics",
    "scdot": "SCDOT road inventory",
    "hpms": "State road records reported to FHWA (HPMS)",
    # Whether a park road is open to the public's cars, for 36 CFR 4.30 (`pipeline.nps_roads`).
    "nps-ncr-roads": "NCR Road Centerlines (National Park Service, National Capital Region)",
}
# The sources whose speed is the city's record for the street rather than a posted sign.
CITY_RECORDED = frozenset({"alexandria-transport-streets", "fl-orlando", "fl-st-pete"})
# And the county's.
COUNTY_RECORDED = frozenset(
    {"fl-lee", "fl-sarasota", "fl-hillsborough", "fl-miami-dade", "fl-palm-beach"}
)

FACILITY_WORDS = {
    "path": "Traffic-free path",
    "protected": "Protected bike lane",
    "lane": "Painted bike lane",
    "none": "None: shared with traffic",
}

# Valhalla's edge use, then its road classification, in plain words.
USE_WORDS = {
    "cycleway": "Bike path",
    "path": "Path",
    "footway": "Footpath",
    "pedestrian": "Pedestrian street or plaza",
    "bridleway": "Bridle path",
    "mountain_bike": "Mountain-bike trail",
    "track": "Track (farm or forest road)",
    "living_street": "Living street",
    "driveway": "Driveway",
    "parking_aisle": "Parking aisle",
    "service_road": "Service road",
    "ramp": "Ramp",
    "turn_channel": "Turn lane",
    "sidewalk": "Sidewalk",
    "steps": "Steps",
    "elevator": "Elevator",
    "pedestrian_crossing": "Crosswalk",
    "ferry": "Ferry",
}
PATH_USES = frozenset(
    {"cycleway", "path", "footway", "pedestrian", "bridleway", "mountain_bike", "sidewalk", "steps"}
)
CLASS_WORDS = {
    "motorway": "Freeway",
    "trunk": "Major highway",
    "primary": "Main road",
    "secondary": "Secondary road",
    "tertiary": "Through street",
    "unclassified": "Minor road",
    "residential": "Residential street",
    "service_other": "Service road",
}

# The reason a way is closed to bicycles, or reopened (`segment.bike_access_reason`,
# written by the rebuild: `pipeline.run.bike_access_reason`), in plain words. No
# person is ever named: an owner override is "an owner override".
ACCESS_WORDS = {
    "override_open": (
        True,
        "Open: reopened by an owner override, with evidence that bikes are allowed",
    ),
    "override_closed": (
        False,
        "Closed: an owner override, with evidence that bikes are not allowed",
    ),
    "military": (
        False,
        "Closed: inside a military area (closed unless there is evidence bikes are allowed)",
    ),
    "secured": (
        False,
        "Closed: inside a secure government site"
        " (closed unless there is evidence bikes are allowed)",
    ),
    "works": (
        False,
        "Closed: inside a quarry, landfill or industrial site"
        " (closed unless there is evidence bikes are allowed)",
    ),
    "golf": (
        False,
        "Closed: a golf course's cart path or drive"
        " (closed unless there is evidence bikes are allowed)",
    ),
    "track": (
        False,
        "Closed: a farm or forest track, likely private"
        " (closed unless there is evidence bikes are allowed)",
    ),
    # `restricted_areas.atv_closures`: legal to ride, but shared with off-road vehicles, so
    # the Mountain Bike ride type's alone, with its "ATV trails" switch on (the owner's choice,
    # 2026-12-24: "Have a switch, by default off to add atv trails too").
    "atv": (
        False,
        "Closed: shared with ATVs and dirt bikes, so used for routes only by Mountain Bike"
        " with ATV trails on (the owner's choice). A trail permit may be required",
    ),
    # Federal law, 36 CFR 4.30 (`restricted_areas.nps_closures`).
    "nps_unpaved": (
        False,
        "Closed: unpaved, or a trail, in a National Park Service park and not designated for"
        " bikes. Federal law (36 CFR 4.30) allows bikes in national parks only on park roads,"
        " parking areas and routes designated for bikes",
    ),
    # Federal law, 16 U.S.C. 1133(c) (`restricted_areas.wilderness_closures`).
    "wilderness": (
        False,
        "Closed: in a federal wilderness, where bikes aren't allowed (Wilderness Act)",
    ),
    "state_wilderness": (
        False,
        "Closed: New York State bars bikes on trails here",
    ),
    state_parkways.NO_BICYCLE: (
        False,
        "Closed: New York State Parks bars bikes on this parkway",
    ),
    "gated": (
        False,
        "Closed: a private community's street or path, behind a gate or tagged private,"
        " for residents and their guests (closed unless there is evidence bikes are allowed)",
    ),
    "bicycle_no": (False, "Closed: no bicycles (a no-bike sign or rule, as mapped)"),
    # MDOT SHA's LTS 5, "Bicycle access is prohibited by managing roadway agency"
    # (`agency_lts.PROHIBITED_NO_BICYCLE`; the owner, 2026-10-19).
    agency_lts.PROHIBITED_NO_BICYCLE: (
        False,
        "Closed: the Maryland State Highway Administration (MDOT SHA) prohibits bicycles here",
    ),
    # Legal, rated Avoid, where a side path is mapped beside it (review RL-1; the owner,
    # 2026-10-16: "It's very much not recommended, but I believe still legal").
    "bicycle_use_sidepath": (True, "Open: legal, but riders are asked to use the side path"),
    "motorway": (False, "Closed: a freeway"),
    "motorroad": (False, "Closed: a motor-vehicle-only road"),
    "private": (False, "Closed: private, or no public access"),
    "impassable": (False, "Closed: mapped as impassable"),
    "cbd_sidewalk": (False, "Closed: a downtown sidewalk where riding is not allowed"),
    # Pennsylvania, 75 Pa.C.S. 3508(b) (`pipeline.business_districts`).
    "business_sidewalk": (
        False,
        "Closed: state law bars bikes on business-district sidewalks (75 Pa.C.S. 3508(b))",
    ),
    "banned_sidewalk": (False, "Closed: riding on sidewalks is against the law here"),
    "zoo": (False, "Closed: a National Zoo path closed to bicycles"),
    "escalator": (False, "Closed: an escalator; take a bicycle by the elevator"),
    "singletrack": (
        False,
        "Closed: mountain-bike singletrack, not used for routes except by the Mountain Bike"
        " ride type (and Gravel and Mountain Goat on a green trail) where nothing but its"
        " rating closes it",
    ),
    "mtb": (
        False,
        "Closed: a mountain-bike trail, not used for routes except by the Mountain Bike,"
        " Gravel and Mountain Goat ride types (shown with trail signs when the"
        " Mountain-bike trails layer is on)",
    ),
    "dismount": (False, "Closed: a long walk-your-bike stretch"),
    "sac_scale": (False, "Closed: a rough hiking trail"),
    "informal": (False, "Closed: an informal path"),
    "foot_designated": (False, "Closed: a footpath for walkers"),
    "trail_visibility": (False, "Closed: a faint trail"),
    "hiking_route": (False, "Closed: a hiking trail"),
    "natural_surface": (False, "Closed: a natural-surface footpath"),
    "snowmobile": (False, "Closed: a snowmobile trail"),
    "park_path": (False, "Closed: a park footpath not open to bicycles"),
    "err_closed": (False, "Closed: unclear whether bikes are allowed, so treated as closed"),
}

# Every column this endpoint reads that an older live table may lack.
OPTIONAL_COLUMNS = (
    "facility",
    "facility_shown",
    "bike_space",
    "separate_bikeway",
    "car_free_when",
    "map_class",
    "road_speed_mph",
    "road_lanes",
    "road_lanes_fewer",
    "volume_check",
    "road_oneway",
    "attr_sources",
    "stress_adjustment_id",
    "stress_computed_tier",
    "stress_computed_half",
    "stress_adjustment_direction",
    "stress_adjustment_category",
    "stress_adjustment_note",
    "stress_adjustment_display",
    "trail_name",
    "roadside",
    "walk_bike",
    "mass_usable_width_m",
    "bike_access_reason",
    "mtb_only",
    "trail_bridge",
    "stress_half",
    "mtb_level",
    "mtb_name",
    "stress_ratings",
    "sidepath_name",
    "scenic",
    "hazard",
    "trail_tags",
    "road_urban",
    "road_default_speed_mph",
    "setting_people",
    "setting_homes",
    "setting_jobs",
    "setting_sq_mi",
    "pavement_pci",
    "pavement_surveyed",
    "ddot_bus_lane",
    "trail_blaze",
    "volume_estimate",
)
REQUIRED_COLUMNS = (
    "osm_way_id",
    "stress_tier",
    "stress_rule",
    "stress_assumed",
    "volume_source",
    "volume_aadt",
    "volume_year",
    "is_trail_class",
    "is_unpaved",
    "is_rough",
)

# By schema: the table's oid when its columns were read, the columns, and when.
_columns: dict[str, tuple[int | None, frozenset[str], float]] = {}
# This thread's current request's answers by schema (None outside a request: every call checks).
_request = threading.local()


def _request_began(**_kwargs) -> None:
    _request.columns = {}


def _request_ended(**_kwargs) -> None:
    _request.columns = None


request_started.connect(_request_began, dispatch_uid="segment_info.columns.began")
request_finished.connect(_request_ended, dispatch_uid="segment_info.columns.ended")


def live_columns(schema: str) -> frozenset[str]:
    """The live segment table's columns, kept while the name is the same table (its
    oid) and read again every COLUMN_RECHECK_S. The one shared answer to "has the live
    table this column?" (`has_columns`). Within a request, the first answer stands."""
    this_request = getattr(_request, "columns", None)
    if this_request is not None and schema in this_request:
        return this_request[schema]
    known = _columns.get(schema)
    now = time.monotonic()
    with connection.cursor() as cursor:
        cursor.execute("SELECT to_regclass(%s)::oid", [f"{schema}.segment"])
        oid = cursor.fetchone()[0]
        if known and known[0] == oid and now - known[2] < COLUMN_RECHECK_S:
            if this_request is not None:
                this_request[schema] = known[1]
            return known[1]
        cursor.execute(
            "SELECT attname::text FROM pg_attribute "
            "WHERE attrelid = %s AND attnum > 0 AND NOT attisdropped",
            [oid],
        )
        found = frozenset(row[0] for row in cursor.fetchall()) if oid else frozenset()
    _columns[schema] = (oid, found, now)
    if this_request is not None:
        this_request[schema] = found
    return found


def has_columns(schema: str, *names: str) -> bool:
    """Whether the live segment table in `schema` has every one of `names`."""
    return set(names) <= live_columns(schema)


def forget_columns() -> None:
    """The next answer reads the table's columns afresh: after a swap, a rollback or a
    column added in place, and in tests."""
    _columns.clear()
    if getattr(_request, "columns", None) is not None:
        _request.columns = {}


# --- the nearest way -------------------------------------------------------------------


def nearest_row(lat: float, lon: float, trail: bool = False) -> dict | None:
    """The live segment row the spot is on, with `distance_m` and the spot on it
    (`on_lon`, `on_lat`); None when nothing is within SNAP_RADIUS_M. With `trail` (a
    tap on the mountain-bike trail layer), the nearest such trail first (`choose`)."""
    schema = validate_schema_name(settings.SEGMENT_SCHEMA_LIVE)
    have = live_columns(schema)
    wanted = [c for c in (*REQUIRED_COLUMNS, *OPTIONAL_COLUMNS) if c in have]
    select = ", ".join(f"s.{c}" for c in wanted)
    sql = f"""
        WITH spot AS (SELECT ST_SetSRID(ST_MakePoint(%s, %s), 4326) AS g)
        SELECT {select},
               ST_Distance(s.geometry::geography, spot.g::geography) AS distance_m,
               ST_X(ST_ClosestPoint(s.geometry, spot.g)) AS on_lon,
               ST_Y(ST_ClosestPoint(s.geometry, spot.g)) AS on_lat
        FROM spot, LATERAL (
            SELECT * FROM {schema}.segment AS c
            ORDER BY c.geometry <-> spot.g
            LIMIT {CANDIDATES}
        ) AS s
    """
    with connection.cursor() as cursor:
        cursor.execute(sql, [lon, lat])
        names = [d[0] for d in cursor.description]
        rows = [dict(zip(names, row, strict=True)) for row in cursor.fetchall()]
    return choose(rows, trail)


def is_mtb_trail(row: dict) -> bool:
    """A mountain-bike trail the map draws in its not-for-routes look (OWNER-DECISIONS
    452a, 456): closed as `mtb`, or `mtb_only` on a way the map draws, which since 456 is
    also rated singletrack that nothing but its rating closes (drawn in its level's colour on
    the opt-in layer). Rated singletrack the map hides (`map_class` hidden) is not one: it
    says so in its own words."""
    if row.get("bike_access_reason") == "mtb":
        return True
    return row.get("mtb_only") is True and row.get("map_class") != "hidden"


def _rank(row: dict) -> int:
    """0 a way the map draws as one to ride, 1 a mountain-bike trail or a barred way
    (neither drawn as one to ride; the nearer of them wins), 2 a hidden way."""
    if row.get("map_class") == "hidden":
        return 2
    return 1 if is_mtb_trail(row) or row.get("map_class") == "barred" else 0


def choose(rows: list[dict], trail: bool = False) -> dict | None:
    """The row meant: the nearest within SNAP_RADIUS_M, unless the nearest is hidden
    or a mountain-bike trail and a way the map draws as one to ride (or, past a hidden
    one, a mountain-bike trail) is within DRAWN_PREFERENCE_M of it. A mountain-bike
    trail alone near the spot is still described. With `trail` (the rider tapped a
    mountain-bike trail's line, the owner, 2026-10-19), the nearest such trail within
    SNAP_RADIUS_M is meant, ahead of a road beside it."""
    near = sorted(
        (r for r in rows if r.get("distance_m") is not None and r["distance_m"] <= SNAP_RADIUS_M),
        key=lambda r: r["distance_m"],
    )
    if not near:
        return None
    if trail:
        trails = [r for r in near if is_mtb_trail(r)]
        if trails:
            return trails[0]
    first = near[0]
    reach = first["distance_m"] + DRAWN_PREFERENCE_M
    better = [r for r in near if _rank(r) < _rank(first) and r["distance_m"] <= reach]
    if better:
        return min(better, key=lambda r: (_rank(r), r["distance_m"]))
    return first


# --- the router's edges ---------------------------------------------------------------


class RouterSilent(Exception):
    """The router did not answer; the panel says what the table alone knows."""


def locate_edges(
    lat: float, lon: float, costing: str, timeout_s: float = LOCATE_TIMEOUT_S
) -> list[dict]:
    """The router's edges around a spot for one costing (`/locate`, verbose), waiting at most
    `timeout_s` (a caller with a deadline of its own passes what is left of it)."""
    from . import routing

    payload = {
        "locations": [{"lat": lat, "lon": lon, "radius": LOCATE_RADIUS_M}],
        "costing": costing,
        "verbose": True,
    }
    url = f"{settings.VALHALLA_UPSTREAMS['standard'].rstrip('/')}/locate"
    try:
        answer = routing._transport(url, payload, min(LOCATE_TIMEOUT_S, timeout_s))
    except (routing.RouterUnavailable, routing.RouterRefused) as error:
        raise RouterSilent(str(error)) from error
    if not isinstance(answer, list):
        raise RouterSilent("the router's locate answer is not a list")
    edges = []
    for location in answer[:1]:
        for edge in (location or {}).get("edges") or []:
            if isinstance(edge, dict):
                edges.append(edge)
    return edges


# The most spots one `/locate` asks for (the service's `max_locations` is 50; as
# core.junctions.LOCATE_BATCH).
LOCATE_MANY = 50


def locate_edges_many(
    spots: list[tuple[float, float]], costing: str, timeout_s: float = LOCATE_TIMEOUT_S
) -> list[list[dict]]:
    """`locate_edges` for up to LOCATE_MANY spots (lon, lat) in one request: each spot's edges,
    in order. Raises `RouterSilent` where the router does not answer them all."""
    from . import routing

    if not spots:
        return []
    if len(spots) > LOCATE_MANY:
        raise ValueError(f"at most {LOCATE_MANY} spots a request")
    payload = {
        "locations": [{"lat": lat, "lon": lon, "radius": LOCATE_RADIUS_M} for lon, lat in spots],
        "costing": costing,
        "verbose": True,
    }
    url = f"{settings.VALHALLA_UPSTREAMS['standard'].rstrip('/')}/locate"
    try:
        answer = routing._transport(url, payload, timeout_s)
    except (routing.RouterUnavailable, routing.RouterRefused) as error:
        raise RouterSilent(str(error)) from error
    if not isinstance(answer, list) or len(answer) != len(spots):
        raise RouterSilent("the router's locate answer is not one a spot")
    return [
        [e for e in ((location or {}).get("edges") or []) if isinstance(e, dict)]
        for location in answer
    ]


def edge_facts(edges: list[dict], way_id: int) -> dict | None:
    """The name and kind of the way from the router's edges of it, or None."""
    from routemaker.describe import ROUTE_NUMBER

    for edge in edges:
        info = edge.get("edge_info") or {}
        if info.get("way_id") != way_id:
            continue
        names = [n.strip() for n in info.get("names") or [] if isinstance(n, str) and n.strip()]
        name = next((n for n in names if not ROUTE_NUMBER.match(n)), names[0]) if names else None
        classification = (edge.get("edge") or {}).get("classification") or {}
        return {
            "name": name,
            "use": str(classification.get("use") or ""),
            "classification": str(classification.get("classification") or ""),
        }
    return None


def router_facts(lat: float, lon: float, way_id: int) -> dict:
    """{bicycle: bool|None, name, use, classification} from the router: whether
    a bicycle may use the way (its edges are among the bicycle costing's), and
    its name and kind from whichever costing reaches it. `bicycle` is None when
    the router did not answer."""
    try:
        found = edge_facts(locate_edges(lat, lon, "bicycle"), way_id)
    except RouterSilent:
        return {"bicycle": None, "name": None, "use": "", "classification": ""}
    if found is not None:
        return {"bicycle": True, **found}
    for costing in ("pedestrian", "auto"):
        try:
            found = edge_facts(locate_edges(lat, lon, costing), way_id)
        except RouterSilent:
            break
        if found is not None:
            return {"bicycle": False, **found}
    return {"bicycle": False, "name": None, "use": "", "classification": ""}


# --- words ----------------------------------------------------------------------------


def feet_and_metres(metres: float) -> str:
    return f"{round(metres * FEET_PER_METRE):,} ft ({metres:.1f} m)"


def mph_and_kmh(mph: float) -> str:
    return f"{mph:g} mph ({round(mph * KMH_PER_MPH)} km/h)"


def road_kind(router: dict, row: dict) -> tuple[str, str]:
    """The kind of way in words, and where that came from."""
    use = router.get("use") or ""
    # The graph marks every Avoid road `service=alley` for its entry charge and takes the
    # mark off OSM's own alleys (lua/routemaker_remap.lua, `M.AVOID_SERVICE`), so the router's
    # alley use is always that mark, never an alley: the road's class names it (the owner,
    # 2026-12-09: South Capitol St and New York Ave NE were "listed as an alley").
    if use == "alley":
        use = ""
    if use in USE_WORDS:
        return USE_WORDS[use], ROUTER
    classification = router.get("classification") or ""
    if classification in CLASS_WORDS:
        return CLASS_WORDS[classification], ROUTER
    if row.get("is_trail_class"):
        return "Path or trail", OSM
    return "Road", OSM


# Montgomery's 5 as the panel reads it (the owner, 2026-10-19: "MoCo's mean very high stress,
# what our 4.5 means"): beside the county's 5, wherever the map uses it.
COUNTY_FIVE_WORDS = "which means very high stress: LTS 4.5 here"

_MIXED_PARTS = {
    "single lane": "one lane each way",
    "urban multilane": "several lanes, city street",
    "multilane": "several lanes",
    "low volume": "light traffic",
    "mid volume": "moderate traffic",
    "high volume": "heavy traffic",
    "rough surface": "rough surface",
    "arterial floor": "a main road, so rated at least this",
    "collector floor": "a collector road, so rated at least this",
    "two-way floor": "a wide two-way road, so rated at least this",
    "wide one-way floor": "a wide one-way road, so rated at least this",
    "two-way busy": "a busy two-way road",
    "shoulder read as a lane": "the shoulder read as a bike lane",
    "narrow rural road": "a narrow or winding rural road",
    "rural road floor": "a rural road open to cars, so rated at least LTS 2",
    SERVICE_ROAD_RULE: "an alley or service road: delivery trucks and blind exits, so LTS 1.5",
    BUSY_STREET_RULE: "a busy city street, so half a level higher",
    VERY_BUSY_STREET_RULE: "a very busy city street, so a level higher",
    BUSY_RURAL_HIGHWAY_RULE: "a busy two-lane rural highway, so half a level higher",
    agency_lts.READ_AS_REASON: COUNTY_FIVE_WORDS,
}
_TRAIL_KINDS = {
    "open to bicycles": "open to bicycles",
    "not open to bicycles": "not open to bicycles",
    "sidepath for bicycles": "a side path beside a road",
    "no bicycle facility": "not marked for bicycles",
}
# `routemaker.agency_lts.apply`'s rule, and any reasons appended after it.
_AGENCY_RULE = re.compile(r"agency rating: (.+?) LTS (\d(?:\.5)?)(.*)")
_SPEED = re.compile(r"(\d+(?:\.\d+)?) mph(?: or (?:below|above))?")


def _parts(text: str, table: dict[str, str]) -> list[str]:
    return [table.get(p.strip(), p.strip()) for p in text.split(",") if p.strip()]


def rule_words(rule: str) -> str:
    """The classifier's rule (`segment.stress_rule`) in plain words, every speed in mph with
    km/h after it (spec-10: "30 mph (48 km/h)")."""
    return re.sub(
        r"(\d+(?:\.\d+)?) mph(?! \()",
        lambda m: mph_and_kmh(float(m.group(1))),
        _rule_words(rule),
    )


def _rule_words(rule: str) -> str:
    rule = (rule or "").strip()
    rule = re.sub(r"\s*\(Furth: [^)]*\)", "", rule)
    if rule in LAST_RESORT_WHY:
        return LAST_RESORT_WHY[rule]
    if rule.startswith(f"override: stress adjustment {COUNTY_ADJUSTMENT_PREFIX}"):
        # The county's 5 is very high stress, our 4.5 (`agency_lts.READ_AS`).
        return f"Montgomery County rates it LTS 5, {COUNTY_FIVE_WORDS}"
    if rule.startswith("override: stress adjustment") or rule.startswith("named corridor:"):
        return OWN_EVIDENCE_WORDS
    if "curated lane at" in rule:
        return "Owner-rated: a bike lane on a road this busy is LTS 4"
    if rule.startswith(BESIDE_BUSY_ROAD_RULE):
        # The owner, 2026-11-12: protected lanes along busy roads "might not be LTS 1".
        road = re.search(r"road at LTS (\d(?:\.5)?)", rule)
        level = (
            f" (LTS {road.group(1)})"
            if road
            else (" (Avoid)" if "road rated Avoid" in rule else "")
        )
        if ESTIMATED_RULE in rule:
            return f"Path beside a busy road{level}, estimated by our trained model"
        crossed = re.search(r"crossings score (\d+) a mile", rule)
        extra = ["many or busy street and driveway crossings"] if crossed else []
        if "crosses a slip lane" in rule:
            extra.append("crosses a slip lane")
        tail = ", ".join(extra) if extra else "driveways, turning cars and traffic beside it"
        return f"Path beside a busy road{level}: {tail}"
    if rule.startswith("trail-class way") and ESTIMATED_RULE in rule:
        return "Path beside a street, estimated by our trained model"
    if rule.startswith(USE_SIDEPATH_RULE):
        return "Avoid: riders are asked to use the side path"
    if rule.startswith(USE_SIDEPATH_ON_ROAD_RULE):
        # LTS 4.5 (the owner, round 3, 2026-11-08: "Make them LTS 4.5. They might be the only
        # way there.").
        return "High stress: riders are asked to use the side path, a sidewalk or one-way track"
    if rule.startswith(RURAL_EXPRESSWAY_PREFIX):
        # LTS 4.5, not Avoid (the owner, 2026-10-17: "there's often no way to avoid them").
        posted = _SPEED.search(rule)
        where = f", posted {posted.group(0)}" if posted else ""
        return f"Rural highway-like road{where}: high stress, but often no way around"
    if rule.startswith(FAST_MULTILANE_PREFIX):
        # LTS 4.5 (the owner's urban 55 mph rule, 2026-10-30).
        posted = _SPEED.search(rule)
        where = f", posted {posted.group(0)}" if posted else ""
        return f"Multilane highway{where}: high stress"
    if rule.startswith("legal but avoid"):
        posted = _SPEED.search(rule)
        return "Avoid: highway-like road" + (f", posted {posted.group(0)}" if posted else "")
    match = re.match(r"motor-only classification \((\w+)\)", rule)
    if match:
        return f"Highway-like road for motor traffic ({match.group(1).replace('_', ' ')})"
    if rule.startswith("closed to motor traffic"):
        return "Closed to motor traffic, so rated as a path"
    match = re.match(r"trail-class way \(([^,)]+)(?:, ([^)]+))?\)", rule)
    if match:
        kind = _TRAIL_KINDS.get(match.group(2) or "", match.group(2) or "")
        return "Path away from traffic" + (f", {kind}" if kind else "")
    match = _AGENCY_RULE.match(rule)
    if match:
        rest = _parts(match.group(3), _MIXED_PARTS)
        return ", ".join([f"Rated LTS {match.group(2)} by {match.group(1)}", *rest])
    if rule.startswith("separated track alongside"):
        return "Separated bike track beside the road"
    if rule.startswith("mixed traffic"):
        parts = _parts(rule[len("mixed traffic") :], _MIXED_PARTS)
        speed = [p for p in parts if _SPEED.fullmatch(p)]
        rest = [p for p in parts if not _SPEED.fullmatch(p)]
        return ", ".join([*speed, "mixed traffic", *rest])
    if rule.startswith("bike lane"):
        return "Bike lane, " + ", ".join(_parts(rule[len("bike lane") :], _MIXED_PARTS))
    match = re.match(
        r"motor traffic restricted \(([^)]*)\), LTS (\d) at most(?:, posted (.*))?", rule
    )
    if match:
        posted = f", posted {match.group(3)}" if match.group(3) else ""
        return f"Little motor traffic ({match.group(1)}), so LTS {match.group(2)} at most{posted}"
    return rule[:1].upper() + rule[1:] if rule else "No reason recorded"


ADJUSTMENT_CATEGORIES = {
    "speed": "speed",
    "road_conditions": "road conditions",
    "driver_behaviour": "driver behaviour",
    "intersection": "an intersection",
    "sightlines": "sightlines",
    "better_among_alternatives": "better than the alternatives nearby",
    "other": "other",
}


# A sidewalk or crosswalk ridden only as a last resort (`routemaker.sidewalks`): the level the
# rebuild writes on it (3 or 4) is how the router prices it, not a judgement of its stress, so
# the panel says "Last resort" in place of a level (the owner, 2026-11-14: "we should have a
# special last resort tag").
LAST_RESORT_LEVEL = "Last resort: sidewalk"
LAST_RESORT_SHORT = "Last resort"
LAST_RESORT_WHY = {
    sidewalks.RULE: (
        "Sidewalk or short footway with no bike marking. Used only to connect, or beside a "
        "road rated LTS 4.5 or Avoid"
    ),
    sidewalks.LAST_RESORT_RULE: (
        "Sidewalk with no bike marking. Used only where nothing else connects"
    ),
}


def is_last_resort(row: dict) -> bool:
    """Whether the row's level is the ridden-sidewalk rule's, not a rating of its own."""
    return (
        row.get("stress_adjustment_id") is None
        and str(row.get("stress_rule") or "").strip() in LAST_RESORT_WHY
    )


def tier_text(tier: int, half: bool = False) -> str:
    words = words_for(tier, half)
    return words if tier == 5 else f"LTS {step_label(step_value(tier, half))}: {words}"


def _row(label: str, value: str, source: str | None) -> dict:
    return {"label": label, "value": value, "source": source}


def override_note(row: dict) -> str | None:
    """An override row's own approved, public note, shown as the Why line in place of
    "Rated from this road's own evidence" (the owner, 2026-11-01: where we keep ours over an
    agency's, a short narration "available in the route lookup as to our justification"). It used to
    be a separate "Note" row. Only an approved, public row's note is ever written to the
    segment (`StressAdjustment.exposed`). A `route_only` note is shown on a click too: that
    display keeps a warning out of routes that do not ride the road (the owner, 2026-09-27),
    and a click on the road asks about that road (the owner, 2026-12-09, of the Frederick
    Douglass bridge roadway's card: "why not provide the evidence")."""
    note = row.get("stress_adjustment_note")
    if not note or row.get("stress_adjustment_display") not in ("map", "route_only"):
        return None
    if row.get("stress_adjustment_id") is None:
        return None
    if gives_group_count(str(note)):
        # Its own count or estimate stands beside this line, and a group's figure read as a
        # count that disagrees (the owner, 2026-12-26: "these vehicle counts disagree"): the
        # road's own facts say why instead.
        if row.get("volume_aadt") is not None or estimated_traffic(row):
            if own_evidence_words(row):
                return None
    return plain_group_note(str(note))


# A note written for a group of like roads gives the group's usual count, not this road's:
# "Country residential roads, typical counted member about 170 cars a day (VDOT)." Only where
# its first clause names several roads: one road's own usual count stays as written.
_SEVERAL_ROADS = re.compile(
    r"^[^;,.]*\b(?:roads|streets|lanes|routes|pieces|halves|ways)\b(?! each| per)", re.I
)
_GROUP_COUNT = re.compile(
    r"(?: and)?[,;:]?\s+(?:"
    r"(?:counts on half the miles give a |counted members )?(?:typical|typically|median)"
    r"(?: counted)?(?: member)?(?: of)?(?: about)? "
    r"(?P<a>\d[\d,]*(?:,? (?:at most|and up to) \d[\d,]*)?) cars a day(?: where counted)?"
    r"|about (?P<b>\d[\d,]*) cars a day (?:typical|where counted)"
    r")\b(?: on part\b)?"
)
# The raters' working words in those notes, in a rider's.
_GROUP_WORDS = (
    (re.compile(r", \d+% counted(?=\))"), ""),
    (re.compile(r"\ba few busier members up to (?=\d)"), "a few carry up to "),
    (re.compile(r"\b(a few|some) ((?:much )?busier) members\b"), r"\1 are \2"),
    (re.compile(r"\bcounted members\b"), "counted roads"),
    (
        re.compile(r"\b(?:quiet typical member|typical member quiet|ordinary members are quiet)\b"),
        "usually quiet",
    ),
    (
        re.compile(r"\b(?:typical|ordinary) member is a quiet (\w+ (?:road|street))\b"),
        r"mostly quiet \1s",
    ),
    (re.compile(r"\bthe typical member carries\b"), "most carry"),
    (re.compile(r"\bmost members\b"), "most"),
)


def gives_group_count(note: str) -> bool:
    return bool(_SEVERAL_ROADS.search(note) and _GROUP_COUNT.search(note))


def plain_group_note(note: str) -> str:
    """A rating note with its group's usual count said as other roads' ("similar counted roads
    carry about 170 cars a day") and without the raters' word "member"; any other note as is."""
    if gives_group_count(note):
        note = _GROUP_COUNT.sub(
            lambda m: f"; similar counted roads carry about {m['a'] or m['b']} cars a day", note, 1
        )
    for found, words in _GROUP_WORDS:
        note = found.sub(words, note)
    return note


OWN_EVIDENCE_WORDS = "Rated from this road's own evidence"
_LANE_COUNT_WORDS = {1: "one", 2: "two", 3: "three", 4: "four", 5: "five", 6: "six", 8: "eight"}


def own_evidence_words(row: dict, kind: str | None = None) -> str | None:
    """What a rating row with no public note rests on, from the road's own facts, in place of
    "Rated from this road's own evidence" (the owner, 2026-12-21, of a rural road: "There
    needs to be more, is this area sparse from census data, etc"), kept short (the owner: "We
    don't want a novel on a routing app"): its setting, lanes and kind, then the speed limit and
    count where they are records, and what is missing as missing ("Rural minor road; no traffic
    count or posted limit"). The people and jobs are the Setting line's. Speeds are mph with
    km/h after, which the panel turns round for metric riders (`unitsFirstDeep`). None where
    the rule is not such a row's (`_rule_words`); the old words on a path or trail, which has
    no traffic facts, and where nothing at all is known (no setting, no record, the kind only
    "Road")."""
    rule = re.sub(r"\s*\(Furth: [^)]*\)", "", str(row.get("stress_rule") or "").strip())
    if not rule.startswith(("override: stress adjustment", "named corridor:")):
        return None
    if _rule_words(rule) != OWN_EVIDENCE_WORDS:
        return None  # Montgomery County's 5 keeps its own words.
    if row.get("is_trail_class"):
        return OWN_EVIDENCE_WORDS
    recorded = {f["id"] for f in road_facts(row) if f["kind"] == RECORD}
    kind = kind or road_kind({}, row)[0]
    head = []
    sq_mi = row.get("setting_sq_mi")
    people, jobs = row.get("setting_people"), row.get("setting_jobs")
    band = (
        setting.band(people, jobs, float(sq_mi))
        if sq_mi and people is not None and jobs is not None
        else None
    )
    if band:
        head.append(setting.BAND_WORDS[band])
    elif row.get("road_urban") is not None:
        head.append("Urban" if row["road_urban"] else "Rural")
    if not head and kind == "Road" and not recorded & {"lanes", "speed", "traffic"}:
        return OWN_EVIDENCE_WORDS
    if "lanes" in recorded:
        lanes = int(row["road_lanes"])
        fewer = row.get("road_lanes_fewer")
        if row.get("road_oneway") is not True:
            lanes += int(fewer) if fewer is not None and int(fewer) < lanes else lanes
        count = _LANE_COUNT_WORDS.get(lanes, str(lanes))
        head.append(f"{count}-lane" + (" one-way" if row.get("road_oneway") is True else ""))
    head.append(kind.lower())
    head_words = " ".join(head)
    parts = [head_words[:1].upper() + head_words[1:]]
    if "speed" in recorded:
        how = "posted" if _speed_how(row) == "posted" else "limit"
        parts.append(f"{how} {mph_and_kmh(float(row['road_speed_mph']))}")
    if "traffic" in recorded:
        parts.append(f"{setting.about(float(row['volume_aadt']))} cars a day")
    missing = [
        words
        for id_, words in (("traffic", "traffic count"), ("speed", "posted limit"))
        if id_ not in recorded
    ]
    text = ", ".join(parts)
    if missing:
        text += "; no " + " or ".join(missing)
    return text


def why_words(row: dict, kind: str | None = None) -> str:
    """The Why line: the row's approved public note, else what a noteless rating row rests
    on (`own_evidence_words`), else the rule's words."""
    return (
        override_note(row)
        or own_evidence_words(row, kind)
        or rule_words(str(row.get("stress_rule") or ""))
    )


def stress_rows(row: dict, kind: str | None = None) -> list[dict]:
    tier = int(row["stress_tier"])
    half = row.get("stress_half") is True
    adjusted = row.get("stress_adjustment_id") is not None or str(
        row.get("stress_rule", "")
    ).startswith(("override:", "named corridor:"))
    unread = ESTIMATED_RULE in str(row.get("stress_rule") or "")
    source = override_source(row) if adjusted else TRAINED_MODEL if unread else CLASSIFIER
    whose = agency_lts.adjustment_source(row.get("stress_adjustment_id")) if adjusted else None
    county = whose == "moco"
    why = why_words(row, kind)
    rows = [
        _row("Level", LAST_RESORT_LEVEL if is_last_resort(row) else tier_text(tier, half), source),
        _row("Why", why, source),
    ]
    computed = row.get("stress_computed_tier")
    direction = row.get("stress_adjustment_direction")
    if computed is not None and direction in ("up", "down"):
        if county:
            before = "Before the county's rating"
        elif whose in agency_lts.AGENCIES:
            before = "Before the agency's rating"
        elif source == RATERS:
            before = "Before the raters' rating"
        elif source == COMMUNITY:
            before = "Before the community's rating"
        else:
            before = "Before the override"
        was_half = row.get("stress_computed_half") is True
        rows.append(_row(before, tier_text(int(computed), was_half), CLASSIFIER))
    category = row.get("stress_adjustment_category")
    if category in ADJUSTMENT_CATEGORIES and source in (RATERS, OWNER):
        label = "Raters' reason" if source == RATERS else "Owner's reason"
        rows.append(_row(label, ADJUSTMENT_CATEGORIES[category].capitalize(), source))
    grade = evidence_grade(row)
    if grade is not None:
        rows.append(_row("How sure", GRADE_DETAIL[grade], None))
    if row.get("stress_pending") is True:
        # A stress edit since the router's graph was built (`stress_edits.routing_pending`;
        # hunt finding X3, 2026-11-08): the map and the ranking have it now, the router's own
        # costs only from the next rebuild.
        rows.append(_row("Routing", ROUTING_PENDING, None))
    return rows + rating_rows(row)


# How sure a road's level is (backlog 2026-11-12 item 6), on the summary's first line and in
# the details' "How sure" row: from what the level rests on, never from who set it, except
# that a level the owner set from the road panel or a reviewed community rating is
# rider-checked. Most own-picks
# roads have neither a count nor a posted speed (70% no count, 72% no posted speed of 222,844
# ways), so their grade says so. None on a path or trail: no traffic to measure.
MEASURED = "measured"
PART_ASSUMED = "part_assumed"
INFERRED = "inferred"
RIDER_CHECKED = "rider_checked"
GRADE_WORDS = {
    MEASURED: "measured",
    PART_ASSUMED: "part assumed",
    INFERRED: "inferred from surroundings",
    RIDER_CHECKED: "rider-checked",
}
GRADE_DETAIL = {
    MEASURED: "Measured: a traffic count and a known speed limit",
    PART_ASSUMED: "Part assumed: a traffic count or a known speed limit, not both",
    INFERRED: "Inferred from surroundings: no traffic count and no known speed limit",
    RIDER_CHECKED: "Rider-checked: set by the owner on the road or a reviewed rider rating",
}
# A road-panel edit's adjustment id (`core.stress_edits`), and a Review ruling's.
PANEL_EDIT_PREFIX = "edit-"


def evidence_grade(row: dict) -> str | None:
    """How sure the way's level is (`GRADE_WORDS`), or None on a path or trail."""
    if row.get("is_trail_class"):
        return None
    adjustment = row.get("stress_adjustment_id")
    if adjustment is not None and (
        str(adjustment).startswith(PANEL_EDIT_PREFIX)
        or agency_lts.adjustment_source(adjustment) == agency_lts.COMMUNITY
    ):
        return RIDER_CHECKED
    counted = row.get("volume_aadt") is not None
    speed = row.get("road_speed_mph") is not None
    if counted and speed:
        return MEASURED
    if counted or speed:
        return PART_ASSUMED
    return INFERRED


# The panel's word while a stress edit waits for the next rebuild, as the editor says it
# (frontend/src/lib/stressEditor.ts `AFTER_REBUILD`: "routes fully use it after the next
# weekly data update").
ROUTING_PENDING = "Routes fully use this level after the next weekly data update"


def override_source(row: dict) -> str:
    """Whose rating an adjusted segment's tier is, as the panel names the source:
    a rater's row, the owner's own edit from the road panel, a reviewed community rating, or
    an agency's rating loaded as a row (Montgomery's LTS 5 of 2026-10-01, `moco-lts5-*`). The
    owner, 2026-10-14: "It's also listed as owner override when it was county data"."""
    adjustment = row.get("stress_adjustment_id")
    source = agency_lts.adjustment_source(adjustment)
    if source == agency_lts.OWNER:
        # The owner's own edit from the road panel stays his; every other row is a rater's.
        return OWNER if str(adjustment).startswith(PANEL_EDIT_PREFIX) else RATERS
    if source == agency_lts.COMMUNITY:
        return COMMUNITY
    return agency_lts.source_name(source)


COMMUNITY = "Community rating"

# A way no rater has rated yet: the classifier's tier, from the raters' starting tables.
UNRATED_ROAD_WORDS = "not yet rated; estimated from the LTS tables"

# Which rating set the tier, in words, by `segment.stress_ratings`' `used`.
_USED_WORDS = {
    agency_lts.OWNER: "the raters' rating is used (it comes first)",
    agency_lts.COMMUNITY: "the community's rating is used (it comes first)",
    "rural floor": "raised to LTS 2: rural roads open to cars are LTS 2 at least",
    "service road": "raised to LTS 1.5: alleys and service roads have delivery trucks and "
    "blind exits",
    # Every agency's level is comparison-only since 2026-11-13 (`agency_lts.COMPARISON_ONLY`). No
    # rater's row is loaded on the way (an override would be `used`), so the classifier's tier
    # stands: `routemaker.stress`, the published LTS tables (the owner, 2026-12-16: "we don't use
    # an LTS formula").
    agency_lts.FORMULA_USED: f"{UNRATED_ROAD_WORDS}. Agency ratings are for comparison only.",
    agency_lts.MODEL_USED: "not yet rated; estimated by our trained model. Agency ratings are "
    "for comparison only.",
    agency_lts.PAINTED_LANE_USED: "set to LTS 2.5: the agency's rating predates the painted "
    "lane mapped here, but a lane on a road it rated this busy may still be stressful",
}
# The classifier's tier where a ban was the way's only rating: a ban sets no level
# (`agency_lts.chosen`).
BAN_USED_WORDS = f"{UNRATED_ROAD_WORDS}. MDOT SHA's 5 means bikes are banned, not a stress level."


def _level_text(level: object) -> str:
    level = float(level)
    whole = int(level)
    return tier_text(whole, level != whole)


# An agency level that is a ban rather than a stress level (`agency_lts.PROHIBITING_LEVELS`).
PROHIBITED_LEVEL_WORDS = "Bicycles prohibited (MDOT SHA's 5)"


def rating_rows(row: dict) -> list[dict]:
    """Every rating held for the way (`segment.stress_ratings`), each with its
    source, and which one the map uses (the owner, 2026-10-13: "put all the
    relevant information in the tab when viewing the road"). Nothing where no
    agency rated the way: the Level and Why rows already say all there is.

    The order is the owner's precedence (2026-10-13): an override row first (the
    owner's or the community's), then the agencies, most local first, then the
    formula."""
    held = _json(row.get("stress_ratings"))
    if not isinstance(held, dict) or not held.get("agencies"):
        return []
    used = held.get("used")
    rows = []
    agencies = {rating.get("agency") for rating in held["agencies"]}
    override = held.get("override")
    # An agency's rating loaded as a row is listed once, as that agency's.
    if isinstance(override, dict) and override.get("source") not in agencies:
        source = override.get("source")
        # The owner's own road-panel edit stays his (override_source); other rows are a rater's.
        owner_edit = override_source(row) == OWNER
        label, named = {
            agency_lts.OWNER: ("Owner's rating", OWNER)
            if owner_edit
            else ("Raters' rating", RATERS),
            agency_lts.COMMUNITY: ("Community rating", COMMUNITY),
        }.get(source, (f"{override.get('name')} rates it", str(override.get("name"))))
        value = _level_text(override["level"])
        if source == used:
            value += " (used)"
        rows.append(_row(label, value, named))
    for rating in held["agencies"]:
        level = float(rating["level"])
        if agency_lts.PROHIBITING_LEVELS.get(rating.get("agency")) == level:
            value = PROHIBITED_LEVEL_WORDS
        elif rating.get("read_as") is not None:
            # The owner's rules over SHA's or DDOT's level (`routemaker.mdot_sha_rules`,
            # `routemaker.ddot_rules`): the agency's number, and the level the map uses, with why.
            note = rating.get("note") or f"read as LTS {float(rating['read_as']):g}"
            words = rule_words(note)
            value = f"LTS {level:g}, {words[:1].lower()}{words[1:]}"
        elif agency_lts.map_level(str(rating.get("agency")), level) != level:
            # Montgomery's 5: the county's number, and the level the map uses for it.
            value = f"LTS {level:g}, {COUNTY_FIVE_WORDS}"
        else:
            value = _level_text(level)
        if rating.get("agency") == used:
            value += " (used: the most local agency's rating)"
        rows.append(_row(f"{rating['name']} rates it", value, rating["name"]))
    formula = held.get("formula")
    if formula is not None:
        value = tier_text(int(formula), held.get("formula_half") is True)
        if held.get("formula_rule"):
            value += f" ({rule_words(str(held['formula_rule']))})"
        rows.append(_row("Starting estimate", value, CLASSIFIER))
    if used in _USED_WORDS:
        whose = {
            agency_lts.OWNER: OWNER if override_source(row) == OWNER else RATERS,
            agency_lts.COMMUNITY: COMMUNITY,
        }.get(used, CLASSIFIER)
        words = _USED_WORDS[used]
        if used == agency_lts.OWNER and whose == OWNER:
            words = "the owner's rating is used (it comes first)"
        if used == agency_lts.FORMULA_USED and all(
            agency_lts.PROHIBITING_LEVELS.get(r.get("agency")) == float(r["level"])
            for r in held["agencies"]
        ):
            words = BAN_USED_WORDS
        rows.append(_row("Used", words[:1].upper() + words[1:], whose))
    return rows


def _json(value):
    """A jsonb column as Python: the driver may hand it over as text."""
    if isinstance(value, str):
        try:
            return json.loads(value)
        except ValueError:
            return None
    return value


def _attr(row: dict, key: str) -> str | None:
    sources = _json(row.get("attr_sources"))
    if isinstance(sources, dict):
        value = sources.get(key)
        return value if isinstance(value, str) else None
    return None


def _speed_how(row: dict) -> str:
    """How a known speed is known: "posted", or "recorded by the city" (Alexandria, PLAN.md
    item 183) or "by the county" (Lee, Sarasota) where it is a street record, not a sign seen."""
    source = _attr(row, "maxspeed")
    if source in COUNTY_RECORDED:
        return "recorded by the county"
    return "recorded by the city" if source in CITY_RECORDED else "posted"


def lanes_words(row: dict) -> str:
    """A road's through lanes as read (`road_lanes`, the busier direction's): "2 each way",
    "2 one way, 1 the other" where the quieter direction has fewer (`road_lanes_fewer`), "2 in
    this direction" on a one-way street or one side of a divided road."""
    lanes = row.get("road_lanes")
    if row.get("road_oneway") is True:
        return f"{lanes} in this direction"
    fewer = row.get("road_lanes_fewer")
    if fewer is not None and lanes is not None and fewer < lanes:
        return f"{lanes} one way, {fewer} the other"
    return f"{lanes} each way"


# Said after a count that looks wrong (`segment.volume_check`, `pipeline.count_checks`):
# information only, the count is used as it stands. A sentence of its own, not a bare middle
# dot, which a screen reader reads as "dot" or skips (review of PR #1730).
CHECK_MARK = ". Check: "


def count_check(row: dict) -> str:
    """ ". Check: 3.3 times the 2020 count (10,030)" after a flagged count; empty otherwise."""
    check = row.get("volume_check")
    return f"{CHECK_MARK}{check}" if check else ""


def traffic_rows(row: dict) -> list[dict]:
    rows = []
    path = bool(row.get("is_trail_class"))
    assumed = [str(a) for a in (_json(row.get("stress_assumed")) or [])]
    have_lane_column = "road_lanes" in row
    if not path:
        lanes = row.get("road_lanes")
        oneway = row.get("road_oneway") is True
        if lanes is not None:
            source = ATTR_SOURCES.get(_attr(row, "lanes") or "osm", OSM)
            value = (
                f"{lanes} in this direction (a one-way street, or one side of a divided road)"
                if oneway
                else lanes_words(row)
            )
            rows.append(_row("Lanes", value, source))
        elif "lanes" in assumed:
            value = "Not mapped; assumed 1 " + ("in this direction" if oneway else "each way")
            rows.append(_row("Lanes", value, CLASSIFIER))
        elif not have_lane_column:
            rows.append(_row("Lanes", NEXT_UPDATE, None))
        speed = row.get("road_speed_mph")
        if speed is not None:
            source = ATTR_SOURCES.get(_attr(row, "maxspeed") or "osm", OSM)
            rows.append(
                _row("Speed limit", f"{mph_and_kmh(float(speed))}, {_speed_how(row)}", source)
            )
        elif "maxspeed" in assumed:
            found = _SPEED.search(str(row.get("stress_rule") or ""))
            value = (
                f"Not posted in the data; assumed {found.group(0)}"
                if found
                else "Not posted in the data; assumed"
            )
            rows.append(_row("Speed limit", value, CLASSIFIER))
        elif "road_speed_mph" not in row:
            found = _SPEED.search(str(row.get("stress_rule") or ""))
            rows.append(
                _row(
                    "Speed limit",
                    f"Read as {found.group(0)}" if found else NEXT_UPDATE,
                    CLASSIFIER if found else None,
                )
            )
    aadt = row.get("volume_aadt")
    if aadt is not None:
        source = VOLUME_SOURCES.get(
            str(row.get("volume_source") or ""), str(row.get("volume_source") or "").upper() or None
        )
        year = row.get("volume_year")
        value = f"{int(aadt):,} vehicles a day (annual average)" + (
            f", {year} count" if year else ", year not known"
        )
        rows.append(_row("Traffic volume", value + count_check(row), source))
    elif not path:
        estimate = estimated_traffic(row)
        if estimate:
            rows.append(_row("Traffic volume", f"No count; estimated {estimate[0]}", estimate[1]))
        else:
            rows.append(_row("Traffic volume", "No count", None))
    return rows


# A lane against a one-way's traffic only (`segment.facility_shown`; the review of
# 17f69082): shown as the lane it is, and said to be for the other direction alone.
CONTRAFLOW_WORDS = ", against the one-way traffic only"


# A road's bike lane line where its class is `none`, by `segment.bike_space`
# (`routemaker.bike_space`), in a few words.
BIKE_SPACE_WORDS = {
    bike_space.PROTECTED_ONE_SIDE: "Protected, one side only",
    bike_space.LANE_ONE_SIDE: "Painted, one side only",
    bike_space.ONE_SIDE_AND_SEPARATE: "On one side, separate bikeway on the other",
    bike_space.SEPARATE: "Separate bikeway alongside",
    bike_space.BUS: "Shared with buses",
    bike_space.SHARROWS: "Sharrows only",
    bike_space.SHOULDER: "Shoulder only",
    bike_space.NONE: "None",
}
BIKE_LANE_UNKNOWN = "Not known"
_ONE_SIDE = (bike_space.PROTECTED_ONE_SIDE, bike_space.LANE_ONE_SIDE)


def no_lane_words(row: dict) -> tuple[str, str | None]:
    """What a road of class `none` has for bikes, as (words, source code): "None" only where a
    source says none, and BIKE_LANE_UNKNOWN with no source where nothing does (the owner,
    2026-12-26, on Three Oaks Parkway: a lane our sources lack must not read as none)."""
    space = row.get("bike_space")
    if row.get("separate_bikeway") and space in (None, bike_space.SHOULDER, bike_space.NONE):
        space = bike_space.SEPARATE
    recorded_none = _attr(row, "bike_none")
    if space in (None, bike_space.NONE) and recorded_none and "bike_space" in row:
        return BIKE_SPACE_WORDS[bike_space.NONE], recorded_none
    if space in BIKE_SPACE_WORDS:
        # The lanes an agency's record writes; sharrows and the like are OSM's, a shoulder either's.
        key = "shoulder" if space == bike_space.SHOULDER else "bike"
        written = space in (*_ONE_SIDE, bike_space.SHOULDER) and _attr(row, key)
        return BIKE_SPACE_WORDS[space], written if written and written != "default" else "osm"
    return BIKE_LANE_UNKNOWN, None


def riding_rows(row: dict) -> list[dict]:
    rows = []
    facility = row.get("facility")
    shown = row.get("facility_shown")
    if facility in FACILITY_WORDS:
        value = FACILITY_WORDS[facility]
        source = OSM if row.get("is_trail_class") else _attr_short(row, "bike")[1]
        if shown in FACILITY_WORDS:
            value = FACILITY_WORDS[shown] + CONTRAFLOW_WORDS
        if facility == "none" and row.get("is_trail_class"):
            # A path the classifier does not count as a bike facility: a footway, a
            # sidewalk, a path not open to bicycles. It is not "shared with traffic".
            value = "None: a path not marked for bicycles"
        elif value == FACILITY_WORDS["none"]:
            value, code = no_lane_words(row)
            source = ATTR_SOURCES.get(code) if code else None
        elif facility == "lane" and not shown and row.get("bike_space") == bike_space.BUFFERED:
            value = "Painted bike lane with a buffer"
        when = [w for w in row.get("car_free_when") or [] if isinstance(w, str)]
        if when:
            value += (
                f"; closed to cars at set times ({', '.join(w.replace('_', ' ') for w in when)})"
            )
        rows.append(_row("Bike facility", value, source))
    elif "facility" not in row:
        rows.append(
            _row(
                "Bike facility",
                "Path away from traffic" if row.get("is_trail_class") else NEXT_UPDATE,
                OSM if row.get("is_trail_class") else None,
            )
        )
    rows.extend(bus_lane_rows(row))
    rows.append(_row("Surface", surface_words(row), OSM))
    hazard = hazards.words(row.get("hazard"))
    if hazard:
        rows.append(_row("Watch for", hazard, hazards.credits(row.get("hazard"))))
    penalty = surface_penalty_words(row)
    if penalty:
        rows.append(_row("Surface penalty", penalty, OWNER))
    level = row.get("mtb_level")
    words = mtb_level_words(level)
    if words and is_mtb_trail(row):
        # OWNER-DECISIONS 456: the level the mountain-bike layer draws it in, in words; only
        # on a way the layer draws, so a hidden way never names a colour.
        # Which scale set it, and both where both are mapped (the owner, 2026-10-28); a table
        # built before the scales were kept says what the level means on either.
        scale = singletrack.mtb_scale_words(trail_tags_of(row)) or MTB_LEVEL_SCALES[level]
        rows.append(
            _row("Mountain-bike difficulty", f"{words[0].upper()}{words[1:]}: {scale}", OSM)
        )
    elif is_mtb_trail(row):
        # The owner, 2026-10-19: unrated trails stay open to Gravel and Mountain Goat, "just
        # give a note that they aren't rated".
        rows.append(_row("Mountain-bike difficulty", UNRATED_WORDS, OSM))
    if is_mtb_trail(row):
        # The trail's own surface, smoothness, width and the like (the owner, 2026-10-19).
        rows.extend(_row(label, words, OSM) for _id, label, words in trail_rows(row))
    if row.get("walk_bike"):
        rows.append(_row("Walk your bike", "Yes: a short stretch where riding is not allowed", OSM))
    return rows


ESTIMATE_SOURCES = {
    "hpms": "Federal highway data",
    "census": "Census data and similar roads",
    "roads": "Similar counted roads",
}
_ALIKE = "Typical of counted roads like this one; eight in ten fall in this range."
TRAFFIC_ESTIMATE_DETAIL = {
    "hpms": "Reported by the state to the Federal Highway Administration (HPMS 2024).",
    "census": _ALIKE,
    "roads": _ALIKE,
}


def estimated_traffic(row: dict) -> tuple[str, str] | None:
    """The traffic estimate of a road with no count (`segment.volume_estimate`;
    `pipeline.traffic_estimates`) as (words, source); None on a counted road, where none was
    made, and from an older table."""
    record = _json(row.get("volume_estimate"))
    if row.get("volume_aadt") is not None or not isinstance(record, dict):
        return None
    if not record.get("aadt"):
        return None
    words = f"about {int(record['aadt']):,} a day"
    if record.get("low") and record.get("high"):
        words += f" (usually {int(record['low']):,} to {int(record['high']):,})"
    elif record.get("average"):
        words += " (may be an area average)"
    source = ESTIMATE_SOURCES.get(str(record.get("source")), "Estimate")
    return words, f"{source}, {record['year']}" if record.get("year") else source


def traffic_estimate_detail(row: dict) -> str:
    record = _json(row.get("volume_estimate")) or {}
    words = [TRAFFIC_ESTIMATE_DETAIL.get(str(record.get("source")), "")]
    if record.get("average"):
        words.append("May be one average for many roads; this one could differ a lot.")
    words.append("It does not change the level.")
    return " ".join(w for w in words if w)


BUS_LANE_LABEL = "Bus lane"
BUS_LANE_DETAIL = (
    f"Source: DDOT's bus lanes layer ({bus_lanes.LAYER_URL}). Bikes, e-bikes and scooters may "
    f"use DC bus lanes ({bus_lanes.RULE_URL}). DDOT's bike lane record leaves bus lanes out, so "
    "Bike lane can say none. A one-direction lane shows only on ways going that way. "
    "Information only: the level is unchanged."
)


def bus_lane_rows(row: dict) -> list[dict]:
    """DDOT's bus lane on the way (`segment.ddot_bus_lane`; `pipeline.bus_lanes`), labeled by its
    source, and OSM's reading beside it where the two disagree (the owner's rule: the rater gets
    both). None off DDOT's bus lanes or from an older table."""
    record = _json(row.get("ddot_bus_lane"))
    ddot = bus_lanes.ddot_words(record if isinstance(record, dict) else None)
    if ddot is None:
        return []
    rows = [_row(BUS_LANE_LABEL, ddot, bus_lanes.SOURCE)]
    osm = bus_lanes.osm_words(record)
    if osm:
        rows.append(_row(BUS_LANE_LABEL, osm, OSM))
    return rows


def trail_rows(row: dict) -> list[tuple[str, str, str]]:
    """A mountain-bike trail's lines from its own tags (`segment.trail_tags`;
    `routemaker.trail_facts`): none on any other way or from an older table."""
    if not is_mtb_trail(row):
        return []
    return trail_facts.rows(trail_tags_of(row))


def trail_tags_of(row: dict) -> dict | None:
    """The row's kept trail tags (`segment.trail_tags`) as a dict, or None."""
    tags = row.get("trail_tags")
    if isinstance(tags, str):
        try:
            tags = json.loads(tags)
        except ValueError:
            return None
    return tags if isinstance(tags, dict) else None


def surface_penalty_words(row: dict) -> str | None:
    """A reviewer's surface penalty (v0.7.0; `stress_edits.surface_of`, kept on the row as
    `reviewer_surface`), in words: what it is, and whether routes price it yet. The graph has
    it only from the map rebuild after it was set."""
    penalty = row.get("reviewer_surface")
    if not isinstance(penalty, dict):
        return None
    if penalty.get("surface") is None:
        return "Taken off; routes stop pricing it at the next map rebuild"
    words = str(penalty.get("words") or "Rough surface")
    if not penalty.get("applied"):
        return f"{words}; applies at the next map rebuild"
    if penalty_reprices(row, penalty.get("surface")):
        return f"{words}; routes price it as rougher than mapped"
    return f"{words}; routes already price the mapped surface as this rough"


def penalty_reprices(row: dict, surface: object) -> bool:
    """Whether lua/routemaker_remap.lua `bounded_surface` gives the way a rougher class for
    the penalty, read from the row's surface facts (the row has no `surface` tag). It caps
    every penalty at `compacted` and never improves a way: an unpaved way is already that
    rough or rougher, and a rough paved one (cobblestone, brick) already has Rough pavement.
    Where the facts cannot say, this says no, so the panel never claims a change it did
    not make."""
    if row.get("is_unpaved") is True:
        return False
    return not (surface == "rough" and row.get("is_rough"))


def surface_words(row: dict) -> str:
    """The shared surface rule (`is_unpaved`, `is_rough`; OWNER-DECISIONS 302, 403, 440)."""
    unpaved = row.get("is_unpaved")
    rough = bool(row.get("is_rough"))
    if unpaved is None:
        if row.get("is_trail_class") and row.get("roadside"):
            return "Not mapped; probably paved (a side path beside a road)"
        return "Not mapped"
    words = (
        ("Unpaved, rough" if rough else "Unpaved")
        if unpaved
        else ("Paved, rough" if rough else "Paved")
    )
    # A short bridge the map draws in its trail's surface, not its deck's
    # (`core.stress_tiles.BRIDGE_UNPAVED`): the words say the deck, and why the line differs.
    bridge = row.get("trail_bridge")
    if bridge == 2 and not unpaved:
        return f"{words} (a bridge deck; the map draws it as part of the unpaved trail)"
    if bridge == 1 and unpaved:
        return f"{words} (a bridge deck; the map draws it as part of the paved trail)"
    return words


# A `bicycle=use_sidepath` road with a side path mapped beside it (review RL-1).
USE_SIDEPATH_REASON = "bicycle_use_sidepath"


def use_sidepath_words(row: dict) -> str:
    """The owner's words for a `bicycle=use_sidepath` road (2026-10-16), naming the side
    path where it has a name (`segment.sidepath_name` on a road)."""
    words = "Legal, but riders are asked to use the side path"
    name = row.get("sidepath_name") if not row.get("is_trail_class") else None
    return f"{words}: {name}" if name else words


# The singletrack line for a table built before v0.10.0 (`offroad_rides_green`).
SINGLETRACK_BEFORE_GREEN_WORDS = (
    "Closed: mountain-bike singletrack, not used for routes except by the Mountain Bike"
    " ride type where nothing but its rating closes it"
)


def access_rows(row: dict, bicycle: bool | None) -> tuple[bool | None, list[dict]]:
    """Whether a bicycle may use the way, and the rows saying so and why."""
    have_reason = "bike_access_reason" in row
    reason = row.get("bike_access_reason")
    known = ACCESS_WORDS.get(reason) if isinstance(reason, str) else None
    map_class = row.get("map_class")
    if bicycle is None:
        # The router did not answer: the table's own reading.
        if known is not None:
            bicycle = known[0]
        elif map_class == "barred":
            bicycle = False
        elif map_class is not None:
            bicycle = True
    if bicycle is None:
        return None, [_row("Bike access", "Not known right now (the router did not answer)", None)]
    if bicycle:
        if reason == USE_SIDEPATH_REASON:
            return True, [_row("Bike access", use_sidepath_words(row), OSM)]
        if known is not None and known[0]:
            return True, [
                _row("Bike access", known[1], OWNER if reason.startswith("override") else OSM)
            ]
        return True, [_row("Bike access", "Open to bicycles", ROUTER)]
    if known is not None and not known[0]:
        source = (
            OWNER
            if reason.startswith("override")
            else MDOT_ACCESS_SOURCE
            if reason == agency_lts.PROHIBITED_NO_BICYCLE
            else NPS_ACCESS_SOURCE
            if reason == "nps_unpaved"
            else WILDERNESS_ACCESS_SOURCE
            if reason == "wilderness"
            else STATE_WILDERNESS_ACCESS_SOURCE
            if reason == "state_wilderness"
            else STATE_PARKWAY_ACCESS_SOURCE
            if reason == state_parkways.NO_BICYCLE
            else BUSINESS_SIDEWALK_SOURCE
            if reason == "business_sidewalk"
            else BANNED_SIDEWALK_SOURCE
            if reason == "banned_sidewalk"
            else (
                CLASSIFIER
                if reason
                in ("military", "secured", "works", "golf", "track", "atv", "gated", "err_closed")
                else OSM
            )
        )
        words = known[1]
        if reason == singletrack.NO_BICYCLE and not offroad_rides_green(row):
            # A table built before v0.10.0: its graphs keep green singletrack closed to Gravel.
            words = SINGLETRACK_BEFORE_GREEN_WORDS
        return False, [_row("Bike access", words, source)]
    why = "Closed to bicycles" + (
        "" if have_reason else "; the reason is available after the next data update"
    )
    return False, [_row("Bike access", why, ROUTER)]


def mass_rows(row: dict) -> list[dict]:
    if "mass_usable_width_m" not in row:
        return [
            _row("Usable width", NEXT_UPDATE, None),
            _row("Riders a minute", NEXT_UPDATE, None),
        ]
    width = row.get("mass_usable_width_m")
    if width is None:
        value = "Not used by a mass ride" if int(row["stress_tier"]) == 5 else "Not known"
        return [_row("Usable width", value, None)]
    riders = flow.level_riders_per_min(float(width))
    return [
        _row(
            "Usable width",
            feet_and_metres(float(width)),
            "RouteMaker Mass Ride model, from OpenStreetMap and DC Roadway Block"
            " (DC Open Data, CC BY 4.0, adapted)",
        ),
        _row(
            "Riders a minute", f"About {round(riders):,} on the level", "RouteMaker Mass Ride model"
        ),
    ]


# --- the compact summary ----------------------------------------------------------------
#
# The panel's first screen (owner feedback on 441a: "a bit wordy and I have to scroll"):
# one short line a fact, no source under each, and a row left out rather than "none" or
# "not known" - except bike access, which is always said. Every figure, with its source,
# stays in the sections, which the panel keeps behind "Details and sources".

# Who published a traffic count, short, for the summary line "22,000 a day (DDOT 2024)".
VOLUME_SHORT = {
    "ddot": "DDOT",
    "dc-roadway-block": "DDOT",
    "vdot": "VDOT",
    "mdot-sha": "MDOT SHA",
    "penndot": "PennDOT",
    "deldot": "DelDOT",
    "wvdoh": "WVDOH",
    "njdot": "NJDOT",
    "nysdot": "NYSDOT",
    "ctdot": "CTDOT",
    "vtrans": "VTrans",
    "nhdot": "NHDOT",
    "mainedot": "MaineDOT",
    "ncdot": "NCDOT",
    "scdot": "SCDOT",
    "gdot": "Georgia DOT",
}

# Why a way is closed to bicycles, in a few words: "Not allowed, military area".
ACCESS_SHORT = {
    "override_closed": "owner override",
    "military": "military area",
    "secured": "secure government site",
    "works": "quarry, landfill or industrial site",
    "golf": "golf course",
    "track": "private farm track",
    "atv": "shared with ATVs and dirt bikes",
    "nps_unpaved": "national park trail or unpaved way (36 CFR 4.30)",
    "wilderness": "federal wilderness trail (Wilderness Act)",
    "state_wilderness": "New York State wilderness trail",
    state_parkways.NO_BICYCLE: "New York state parkway",
    "gated": "gated community",
    "bicycle_no": "no-bike rule",
    agency_lts.PROHIBITED_NO_BICYCLE: "prohibited by MDOT SHA",
    "motorway": "freeway",
    "motorroad": "motor vehicles only",
    "private": "private",
    "impassable": "mapped as impassable",
    "cbd_sidewalk": "downtown sidewalk",
    "business_sidewalk": "business-district sidewalk (state law)",
    "banned_sidewalk": "sidewalk (city or state law)",
    "zoo": "National Zoo path",
    "escalator": "escalator",
    "singletrack": "mountain-bike singletrack",
    "mtb": "mountain-bike trail",
    "dismount": "walk-your-bike stretch",
    "sac_scale": "rough hiking trail",
    "informal": "informal path",
    "foot_designated": "footpath for walkers",
    "trail_visibility": "faint trail",
    "hiking_route": "hiking trail",
    "natural_surface": "natural-surface footpath",
    "snowmobile": "snowmobile trail",
    "park_path": "park footpath",
    "err_closed": "unclear, so treated as closed",
}

# The mountain-bike difficulty levels (`segment.mtb_level`; OWNER-DECISIONS 456, 456a-c),
# named with their map colour, so the level is in words and never in colour alone. The
# front end's copy is `MTB_LEVELS` in frontend/src/stressStyle.js (a test holds them equal).
MTB_LEVEL_COLOURS = {1: "green", 2: "blue", 3: "black", 4: "red"}
# What each level is on the two OSM scales, for the panel's details.
MTB_LEVEL_SCALES = {
    1: "S1 or IMBA 1",
    2: "S2 or IMBA 2",
    3: "S3 or IMBA 3",
    4: "S4 or above, or IMBA 4 or above",
}


# A mountain-bike trail with no difficulty mapped (the owner, 2026-10-19), in the details.
UNRATED_WORDS = "Not rated: no difficulty is mapped for this trail"


def mtb_level_words(level: object) -> str | None:
    """'level 2 (blue)', or None for no level."""
    if not isinstance(level, int) or level not in MTB_LEVEL_COLOURS:
        return None
    return f"level {level} ({MTB_LEVEL_COLOURS[level]})"


def offroad_rides_green(row: dict) -> bool:
    """Whether the live map's off-road graph (Gravel, Mountain Goat) rides green
    singletrack: a build from v0.10.0 on (`pipeline.trail_closures.offroad_graph_keeps`).
    Read from the row having the `trail_tags` column, which came with the same release: a
    table built before it (the graphs built with it) keeps all singletrack the Mountain
    Bike graph's, so the panel must not offer Gravel a trail its routes would skip."""
    return TRAIL_TAGS_COLUMN in row


def mtb_lines(row: dict, name: str | None = None) -> list[tuple[str, str, str]]:
    """A mountain-bike trail's summary lines (OWNER-DECISIONS 452a, 456), as (id, label, value):
    its difficulty, "Level 2 (blue)" or "Not rated" (the owner, 2026-10-19: "just give a note
    that they aren't rated"), its own mapped name where the panel is titled with another
    (`name`; the owner, 2026-10-10), and which ride types' routes use it: Mountain Bike every
    trail the layer draws (up to the rider's chosen level), Gravel and Mountain Goat (the
    off-road graph) the unrated mountain-bike class and singletrack up to green
    (`singletrack.OFFROAD_MAX_LEVEL`, the owner's choices of 2026-10-19)."""
    rated = row.get("mtb_level")
    level = mtb_level_words(rated)
    harder = bool(level) and (rated > singletrack.OFFROAD_MAX_LEVEL or not offroad_rides_green(row))
    mtb_alone = harder or (row.get("bike_access_reason") == singletrack.NO_BICYCLE and not level)
    lines = [("difficulty", "Difficulty", level[:1].upper() + level[1:] if level else "Not rated")]
    own = (row.get("mtb_name") or "").strip()
    if own and name and own != name:
        lines.append(("trail_name", "Trail", own))
    who = "Mountain Bike only" if mtb_alone else "Mountain Bike, Gravel, Mountain Goat only"
    lines.append(("bikes", "Routes", who))
    return lines


def more_link(row: dict, router: dict) -> dict | None:
    """A mountain-bike trail's one link (`routemaker.more_links`): in the home area MORE's
    page for its system, or MORE's trail guide where its names place it in none (the owner's
    defaults of 2026-10-11); in another area its land manager's page (the owner, 2026-12-09),
    or none. None on any other way."""
    if not is_mtb_trail(row):
        return None
    area = point = None
    if row.get("on_lon") is not None and row.get("on_lat") is not None:
        point = (float(row["on_lon"]), float(row["on_lat"]))
        # A joined area (Virginia, Western Maryland and Pittsburgh) is part of the home map,
        # but MORE's guide stops short of it: its trails link to their land managers, as
        # another area's do, or to nothing. The owner, 2026-12-20: "The new areas still point
        # to MORE, which isn't correct."
        area = coverage.joined_area_of(*point) or coverage.area_of(*point)
    return more_links.link_for(
        row.get("mtb_name"), row.get("trail_name"), router.get("name"), area=area, point=point
    )


# Which trail lines the compact summary shows; the rest are in the details.
SUMMARY_TRAIL_ROWS = frozenset({"trail_surface", "smoothness", "width", "visibility", "oneway"})


# The parts of the classifier's rule the Lanes line already says.
_LANE_PARTS = frozenset({"single lane", "urban multilane", "multilane"})


def stress_short(tier: int, half: bool = False) -> str:
    """'LTS 3 · For experienced cyclists', or 'Avoid'."""
    words = words_for(tier, half)
    return words if tier == 5 else f"LTS {step_label(step_value(tier, half))} · {words}"


def why_short(rule: str) -> str | None:
    """The rule in a few words, without what the Lanes line says; None when it adds nothing."""
    rule = re.sub(r"\s*\(Furth: [^)]*\)", "", (rule or "").strip())
    for head in ("mixed traffic", "bike lane"):
        if rule.startswith(head):
            parts = [p.strip() for p in rule[len(head) :].split(",") if p.strip()]
            kept = ", ".join(p for p in parts if p not in _LANE_PARTS)
            rule = f"{head}, {kept}" if kept else head
            break
    words = rule_words(rule)
    return None if words == "No reason recorded" else words


def summary_rows(row: dict, router: dict, open_: bool | None) -> list[dict]:
    """The compact summary: [{id, label, value}], in reading order. A mountain-bike
    trail's has no traffic lines (TRAFFIC_LINES): it has no traffic to rate."""
    if is_mtb_trail(row):
        return [r for r in _summary_rows(row, router, open_) if r["id"] not in TRAFFIC_LINES]
    return _summary_rows(row, router, open_)


# The summary lines a mountain-bike trail leaves out (the owner, 2026-10-19: "traffic
# ratings and all that probably don't need to be here. If a mountain bike trail is LTS3,
# there are problems.").
TRAFFIC_LINES = frozenset({"stress", "why", "speed", "lanes", "traffic", "bike_lane", "car_free"})
# And the details' sections it leaves out.
TRAFFIC_SECTIONS = frozenset({"stress", "traffic"})


def _summary_rows(row: dict, router: dict, open_: bool | None) -> list[dict]:
    tier = int(row["stress_tier"])
    path = bool(row.get("is_trail_class"))
    assumed = [str(a) for a in (_json(row.get("stress_assumed")) or [])]
    half = row.get("stress_half") is True
    # How sure the level is, a few words after it (the owner, 2026-11-12: "Yes, a few words
    # after the level"; `evidence_grade`).
    grade = evidence_grade(row)
    level = stress_short(tier, half) + (f" · {GRADE_WORDS[grade]}" if grade else "")
    if is_last_resort(row):
        level = LAST_RESORT_SHORT
    rows = [{"id": "stress", "label": "Traffic stress", "value": level}]

    def add(id_: str, label: str, value: str) -> None:
        rows.append({"id": id_, "label": label, "value": value})

    why = (
        override_note(row)
        or own_evidence_words(row, road_kind(router, row)[0])
        or why_short(str(row.get("stress_rule") or ""))
    )
    if why:
        add("why", "Why", why)
    if not path:
        speed = row.get("road_speed_mph")
        if speed is not None:
            add("speed", "Speed", f"{mph_and_kmh(float(speed))}, {_speed_how(row)}")
        elif "maxspeed" in assumed:
            found = _SPEED.search(str(row.get("stress_rule") or ""))
            if found:
                mph = float(found.group(1))
                add("speed", "Speed", f"{mph_and_kmh(mph)}, assumed")
        # road_lanes counts one direction's through lanes: on a one-way street (or one
        # carriageway of a divided road) there is no "each way" (the review's C-1).
        lanes = row.get("road_lanes")
        way = "in this direction" if row.get("road_oneway") is True else "each way"
        if lanes is not None:
            add("lanes", "Lanes", lanes_words(row))
        elif "lanes" in assumed:
            add("lanes", "Lanes", f"1 {way}, assumed")
    aadt = row.get("volume_aadt")
    if aadt is not None:
        who = VOLUME_SHORT.get(str(row.get("volume_source") or ""), "")
        year = row.get("volume_year")
        credit = " ".join(str(x) for x in (who, year) if x)
        add(
            "traffic",
            "Traffic",
            f"{int(aadt):,} a day" + (f" ({credit})" if credit else "") + count_check(row),
        )
    facility = row.get("facility")
    against = " (against traffic only)" if row.get("facility_shown") else ""
    facility = row.get("facility_shown") or facility
    # A sidewalk or shared path named for its street ("Sidewalk beside Kemp Mill Road";
    # `facility.sidepath_name`) is not called a bike lane (the owner, 2026-11-03: "Kemp
    # Mill road doesn't have a bike lane"), whatever class its signs give it.
    beside = path and str(row.get("sidepath_name") or "").startswith(SHARED_PREFIXES)
    if facility == "protected" and not beside:
        add("bike_lane", "Bike lane", "Protected" + against)
    elif facility == "lane":
        add("bike_lane", "Bike lane", "Painted" + against)
    elif facility == "path" and not path:
        add("bike_lane", "Bike lane", "Traffic-free path")
    when = [w.replace("_", " ") for w in row.get("car_free_when") or [] if isinstance(w, str)]
    if when:
        add("car_free", "Car-free", ", ".join(when))
    # v0.8.0's Scenic layer: the designations in words, so the map's casing is never the
    # only cue ("Rustic Road (Montgomery County)", "East Coast Greenway · USBR 50").
    designations = scenic_text(row)
    if designations:
        add("scenic", "Scenic", designations)
    # v0.10.0's hazard symbols, in words, so the map's symbol is never the only cue.
    hazard = hazards.words(row.get("hazard"))
    if hazard:
        add("hazard", "Watch for", hazard)
    unpaved = row.get("is_unpaved")
    rough = bool(row.get("is_rough"))
    # A mountain-bike trail says its surface as mapped ("Dirt", "Rock"), and how smooth,
    # wide and easy to follow it is, in place of the shared paved-or-unpaved line (the
    # owner, 2026-10-19: "information related to surface and the like").
    trail = trail_rows(row)
    if not any(id_ == "trail_surface" for id_, _label, _words in trail) and (
        unpaved is not None and (unpaved or rough or path)
    ):
        add("surface", "Surface", surface_words(row))
    for id_, label, words in trail:
        if id_ in SUMMARY_TRAIL_ROWS:
            add(id_, label, words)
    penalty = surface_penalty_words(row)
    if penalty:
        add("surface_penalty", "Surface penalty", penalty)
    if row.get("walk_bike"):
        add("walk", "Walk your bike", "A short stretch")
    hours = trail_hours.hours_words(row.get("osm_way_id"), datetime.now(UTC))
    if hours:
        add("hours", "Hours", hours)
    reason = row.get("bike_access_reason")
    if open_ is not True and is_mtb_trail(row):
        for line in mtb_lines(row, router.get("name") or row.get("trail_name")):
            add(*line)
    elif open_ is True and reason == USE_SIDEPATH_REASON:
        add("bikes", "Bikes", use_sidepath_words(row))
    elif open_ is True:
        add("bikes", "Bikes", "Allowed")
    elif open_ is False:
        short = ACCESS_SHORT.get(reason) if isinstance(reason, str) else None
        add("bikes", "Bikes", f"Not allowed, {short}" if short else "Not allowed")
    else:
        add("bikes", "Bikes", "Not known right now")
    width = row.get("mass_usable_width_m")
    if width is not None:
        riders = flow.level_riders_per_min(float(width))
        add("mass", "Room for", f"About {round(riders):,} riders a minute")
    return rows


def scenic_text(row: dict) -> str | None:
    """The way's scenic designations (`segment.scenic`, v0.8.0), or None."""
    return (row.get("scenic") or "").strip() or None


def scenic_rows(row: dict) -> list[dict]:
    """The Road or path section's Scenic row, with who designates it (`routemaker.scenic`):
    a fact about the road, not a stress input, so it is said beside its name."""
    text = scenic_text(row)
    return [_row("Scenic", text, scenic.credits(text))] if text else []


# --- The facts behind the level (the owner, 2026-11-13) -------------------------------
#
# "Redesign the panel of each road to adequately reflect the available raw data when people
# look at a spot": the level first, one plain sentence, how much of the level rests on records,
# then one line per fact with its source and date, each with a longer note behind (i). A road
# with little data shows hollow marks and "estimated", so it looks thin. Only facts a
# transportation department publishes get a line (the owner, 2026-11-13: "A value that's never
# going to exist doesn't matter. If no department of transportation has it, then don't include
# it"), so travel speed has none: no agency publishes it, and the speed line says the limit.
#
# Each fact: {id, label, value, kind, source, date, detail, input}. `kind` is RECORD (posted,
# counted, mapped or surveyed) or ESTIMATED (the classifier's stated default where the road
# has no record); `input` whether the level reads it (pavement does not: it is shown because
# riders care). The facts come from what the segment row holds (`stress_assumed` names what
# the classifier estimated), so a road shows only what its own rating used.
RECORD = "record"
ESTIMATED = "estimated"

# Who published a fact, in a few words for the line under it; the long names stay in the
# details' sources (ATTR_SOURCES, VOLUME_SOURCES).
ATTR_SHORT = {
    "osm": "OpenStreetMap",
    "dc-roadway-block": "DDOT street record",
    "baltimore-centerline": "Baltimore City street record",
    "alexandria-transport-streets": "City of Alexandria street record",
    "fdot-rci": "FDOT road record",
    "fl-lee": "Lee County road record",
    "fl-sarasota": "Sarasota County road record",
    "fl-hillsborough": "Hillsborough County road record",
    "fl-miami-dade": "Miami-Dade County road record",
    "fl-palm-beach": "Palm Beach County road record",
    "fl-orlando": "City of Orlando street record",
    "fl-st-pete": "City of St. Petersburg street record",
    "vdot": "VDOT road record",
    "penndot": "PennDOT road record",
    "penndot-local": "PennDOT road record",
    "deldot": "DelDOT road record",
    "wvdoh": "WVDOH road record",
    "ctdot": "CTDOT road record",
    "mainedot": "MaineDOT road record",
    "nysdot": "NYSDOT road record",
    "vtrans": "VTrans road record",
    "ncdot": "NCDOT road record",
    "scdot": "SCDOT road record",
    "hpms": "State record in the federal HPMS file",
    "nps-ncr-roads": "National Park Service road record",
}
CENSUS_URBAN = "U.S. Census urban areas (2020)"
CENSUS_PEOPLE_JOBS = f"U.S. Census Bureau ({setting.BLOCKS_YEAR} people, {setting.LODES_YEAR} jobs)"
SETTING_DETAIL = (
    "Counts are for an average half-mile circle (0.8 square miles) along this road. People and "
    "jobs a square mile: remote under 50, rural under 500, suburban under 4,000, urban above "
    "that; dense core, 25,000 jobs or more. Water counts as empty land."
)
PCI_SOURCE = "DDOT pavement survey"
PCI_SOURCE_LONG = "DDOT Pavement Condition Index (DC GIS), FY-25 survey"

# How each fact is used, said once behind its (i).
FACT_USE = {
    "speed": "The limit, not measured speed. Read with the traffic and the lanes.",
    "traffic": "Vehicles a day, averaged over the year. Busier roads rate higher.",
    "lanes": "Through lanes in one direction, without turn lanes. More lanes rate higher.",
    "facility": "A painted lane rates calmer than mixed traffic. A protected lane or a path is "
    "rated on its own.",
    "sharrows": "Bike symbols in the traffic lane. No effect on the level.",
    "shoulder": "On a country road a wide shoulder lowers the level.",
    "lane_width": "A narrow painted lane rates higher than a wide one.",
    "parking": "Parked cars beside a painted lane add door and pull-out risk.",
    "setting": "Inside a Census urban area the city tables apply; outside it, the rural table.",
    "pavement": "It does not change the stress level.",
}
# What a source-less estimate rests on, said behind its (i).
ESTIMATE_DETAIL = "Estimated: no record here, so the rating uses a stated default."

# How much of the level rests on records: the share of the level's inputs that are records.
# The breaks (three quarters, one half) are our default, unmeasured.
STRONG_SHARE = 0.75
SOME_SHARE = 0.5
EVIDENCE_WORDS = {"strong": "Strong evidence", "some": "Some evidence", "thin": "Thin evidence"}


def fact(
    id_: str,
    label: str,
    value: str,
    kind: str,
    source: str | None,
    date_: str | None = None,
    detail: str | None = None,
    input_: bool = True,
) -> dict:
    return {
        "id": id_,
        "label": label,
        "value": value,
        "kind": kind,
        "source": source,
        "date": date_,
        "detail": detail,
        "input": input_,
    }


def _attr_short(row: dict, key: str) -> tuple[str, str]:
    """Who a classifier input came from: (short, long)."""
    code = _attr(row, key) or "osm"
    return ATTR_SHORT.get(code, OSM), ATTR_SOURCES.get(code, OSM)


def _assumed_speed(row: dict) -> tuple[float | None, str]:
    """The speed the classifier rated at where nothing is posted, and what it rests on: the
    speed the rule names (what the level used: a road-type default, a narrow rural road's 25
    mph), said as the law's default where it is that (`road_default_speed_mph`)."""
    found = _SPEED.search(str(row.get("stress_rule") or ""))
    default = row.get("road_default_speed_mph")
    law = "Nothing posted; the law's default here"
    if found:
        mph = float(found.group(1))
        same = default is not None and float(default) == mph
        return mph, law if same else "Nothing posted; read from the road's type"
    if default is not None:
        return float(default), law
    return None, "Nothing posted"


def may_have_lane(row: dict) -> bool:
    """Whether an unknown bike lane is worth a line: not on a road closed to bikes, nor on an
    alley, driveway or parking aisle."""
    open_ = ACCESS_WORDS.get(row.get("bike_access_reason") or "", (True, ""))[0]
    return open_ and row.get("map_class") in (None, "road")


def _setting_fact(row: dict) -> dict | None:
    """Every road's setting (the owner, 2026-11-13: "We can include setting as something
    for everything", "Setting can have in it people and jobs within a half mile"): the
    band with the people and jobs behind it where counted, and always the Census urban
    area the level reads."""
    urban = row.get("road_urban")
    level_reads = {
        True: "These bands never change the level, which counts this road as urban: inside a "
        "Census urban area.",
        False: "These bands never change the level, which counts this road as rural: outside a "
        "Census urban area.",
    }.get(urban, "These bands never change the level.")
    sq_mi = row.get("setting_sq_mi")
    people, jobs = row.get("setting_people"), row.get("setting_jobs")
    if sq_mi and people is not None and jobs is not None:
        band = setting.band(people, jobs, float(sq_mi))
        if band:
            near_people = setting.about(setting.per_circle(people, float(sq_mi)))
            near_jobs = setting.about(setting.per_circle(jobs, float(sq_mi)))
            homes = row.get("setting_homes")
            homes_words = (
                f" Homes nearby: {setting.about(setting.per_circle(homes, float(sq_mi)))}."
                if homes is not None
                else ""
            )
            return fact(
                "setting",
                "Setting",
                f"{setting.BAND_WORDS[band]}: {near_people} people and {near_jobs} jobs "
                "within half a mile of a spot here",
                RECORD,
                CENSUS_PEOPLE_JOBS,  # names both years itself, so no date
                detail=f"{SETTING_DETAIL}{homes_words} {level_reads}",
                input_=urban is not None,
            )
    if urban is None:
        return None
    return fact(
        "setting",
        "Setting",
        "Urban" if urban else "Rural",
        RECORD,
        CENSUS_URBAN,
        detail=f"Source: U.S. Census Bureau, TIGER/Line Urban Areas. {FACT_USE['setting']}",
    )


def road_facts(row: dict) -> list[dict]:
    """The facts behind a road's level, in reading order; none on a path or trail (no traffic
    to rate) or a way closed to bicycles' traffic rating (a mountain-bike trail)."""
    if row.get("is_trail_class") or is_mtb_trail(row):
        return []
    assumed = [str(a) for a in (_json(row.get("stress_assumed")) or [])]
    facts = []
    speed = row.get("road_speed_mph")
    if speed is not None and "maxspeed unit" in assumed:
        # A number posted with no unit mapped: read as mph, an estimate of the unit.
        facts.append(
            fact(
                "speed",
                "Speed limit",
                mph_and_kmh(float(speed)),
                ESTIMATED,
                "Unit not mapped; read as mph",
                detail=f"{ESTIMATE_DETAIL} {FACT_USE['speed']}",
            )
        )
    elif speed is not None:
        short, long = _attr_short(row, "maxspeed")
        facts.append(
            fact(
                "speed",
                "Speed limit",
                f"{mph_and_kmh(float(speed))}, {_speed_how(row)}",
                RECORD,
                short,
                detail=f"Source: {long}. {FACT_USE['speed']}",
            )
        )
    elif "maxspeed" in assumed:
        mph, why = _assumed_speed(row)
        facts.append(
            fact(
                "speed",
                "Speed limit",
                mph_and_kmh(mph) if mph is not None else "Not posted",
                ESTIMATED,
                why,
                detail=f"{ESTIMATE_DETAIL} {FACT_USE['speed']}",
            )
        )
    aadt = row.get("volume_aadt")
    if aadt is not None:
        code = str(row.get("volume_source") or "")
        who = VOLUME_SHORT.get(code) or code.upper() or None
        long = VOLUME_SOURCES.get(code) or who
        year = row.get("volume_year")
        facts.append(
            fact(
                "traffic",
                "Traffic",
                f"{int(aadt):,} vehicles a day" + count_check(row),
                RECORD,
                f"{who} count" if who else "Traffic count",
                str(year) if year else None,
                f"Source: {long}" + (f", {year} count" if year else ", year not known") + ". "
                f"{FACT_USE['traffic']}",
            )
        )
    else:
        estimate = estimated_traffic(row)
        facts.append(
            fact(
                "traffic",
                "Traffic",
                f"Not counted; {estimate[0]}" if estimate else "Not counted",
                ESTIMATED,
                estimate[1] if estimate else "Read from the road's type",
                detail=(
                    traffic_estimate_detail(row)
                    if estimate
                    else f"{ESTIMATE_DETAIL} {FACT_USE['traffic']}"
                ),
            )
        )
    lanes = row.get("road_lanes")
    way = "in this direction" if row.get("road_oneway") is True else "each way"
    if lanes is not None:
        short, long = _attr_short(row, "lanes")
        facts.append(
            fact(
                "lanes",
                "Through lanes",
                lanes_words(row),
                RECORD,
                short,
                detail=f"Source: {long}. {FACT_USE['lanes']}",
            )
        )
    elif "lanes" in assumed:
        facts.append(
            fact(
                "lanes",
                "Through lanes",
                f"1 {way}",
                ESTIMATED,
                "Not mapped",
                detail=f"{ESTIMATE_DETAIL} {FACT_USE['lanes']}",
            )
        )
    facility = row.get("facility_shown") or row.get("facility")
    if facility in FACILITY_SHORT:
        short, long = _attr_short(row, "bike")
        value = FACILITY_SHORT[facility]
        if facility == "lane" and row.get("bike_space") == bike_space.BUFFERED:
            value = "Painted, buffered"
        against = " (against traffic only)" if row.get("facility_shown") else ""
        facts.append(
            fact(
                "facility",
                "Bike lane",
                value + against,
                RECORD,
                short,
                detail=f"Source: {long}. {FACT_USE['facility']}",
            )
        )
    elif facility == "none":
        value, code = no_lane_words(row)
        use = FACT_USE["sharrows" if row.get("bike_space") == bike_space.SHARROWS else "facility"]
        if code:
            facts.append(
                fact(
                    "facility",
                    "Bike lane",
                    value,
                    RECORD,
                    ATTR_SHORT.get(code, OSM),
                    detail=f"Source: {ATTR_SOURCES.get(code, OSM)}. {use}",
                    # As before 0.53: a none nobody wrote down on the way is no record of the
                    # level's, so the evidence line does not count it.
                    input_=(_attr(row, "bike") or "default") != "default",
                )
            )
        elif may_have_lane(row):
            facts.append(
                fact(
                    "facility",
                    "Bike lane",
                    BIKE_LANE_UNKNOWN,
                    ESTIMATED,
                    None,
                    detail="Our sources don't say.",
                    input_=False,
                )
            )
    for line in bus_lane_rows(row):
        facts.append(
            fact(
                "bus_lane" if line["source"] == bus_lanes.SOURCE else "bus_lane_osm",
                line["label"],
                line["value"],
                RECORD,
                line["source"],
                detail=BUS_LANE_DETAIL if line["source"] == bus_lanes.SOURCE else None,
                input_=False,
            )
        )
    for name, id_, label, value in ESTIMATED_EXTRAS:
        if name in assumed and (id_ not in ("lane_width", "parking") or facility == "lane"):
            facts.append(
                fact(
                    id_,
                    label,
                    value,
                    ESTIMATED,
                    "Not mapped",
                    detail=f"{ESTIMATE_DETAIL} {FACT_USE[id_]}",
                )
            )
    setting_fact = _setting_fact(row)
    if setting_fact:
        facts.append(setting_fact)
    pci = row.get("pavement_pci")
    if pci is not None:
        surveyed = row.get("pavement_surveyed")
        when = surveyed.isoformat() if hasattr(surveyed, "isoformat") else surveyed
        words = PCI_WORDS[pavement.band(float(pci))]
        facts.append(
            fact(
                "pavement",
                "Pavement",
                f"{words} ({float(pci):.0f} of 100)",
                RECORD,
                PCI_SOURCE,
                str(when)[:4] if when else None,
                f"Source: {PCI_SOURCE_LONG}"
                + (f", surveyed {when}" if when else "")
                + f". 70 and over is good, 55 to 69 fair, under 55 poor. {FACT_USE['pavement']}",
                input_=False,
            )
        )
    return facts


FACILITY_SHORT = {
    "path": "Traffic-free path",
    "protected": "Protected",
    "lane": "Painted",
}
PCI_WORDS = {pavement.GOOD: "Good", pavement.FAIR: "Fair", pavement.POOR: "Poor"}
# The classifier's estimates with no record of their own to show (`stress.QUANTITY_OF_ASSUMED`
# says the same in its words): the `stress_assumed` name, the fact's id, label and value.
ESTIMATED_EXTRAS = (
    ("shoulder", "shoulder", "Shoulder", "Under 4 ft"),
    ("shoulder width", "shoulder", "Shoulder", "Width not mapped"),
    ("cycleway width", "lane_width", "Bike lane width", "Read as narrow"),
    ("parking", "parking", "Parking beside the lane", "Read as present"),
)


def evidence_of(facts: list[dict], row: dict | None = None) -> dict | None:
    """How much of the level rests on records: {records, inputs, strength, words}; None with
    no inputs (a path), and None where a rating row set the level (an owner's, a community's or
    an agency's): the facts did not decide it, so scoring them would mislead (the review of
    e054a670). The Why line then says whose rating it is."""
    if row is not None and row.get("stress_adjustment_id") is not None:
        return None
    inputs = [f for f in facts if f["input"]]
    if not inputs:
        return None
    records = sum(1 for f in inputs if f["kind"] == RECORD)
    share = records / len(inputs)
    strength = "strong" if share >= STRONG_SHARE else "some" if share >= SOME_SHARE else "thin"
    return {
        "records": records,
        "inputs": len(inputs),
        "strength": strength,
        "words": f"{EVIDENCE_WORDS[strength]}: {records} of {len(inputs)} from records",
    }


# The summary lines a fact line says instead (`with_facts`).
FACT_LINES = frozenset({"speed", "lanes", "traffic", "bike_lane"})


def with_facts(summary: list[dict], row: dict, facts: list[dict]) -> list[dict]:
    """The summary beside the facts: the lines they say are left out, and the level's line
    drops its how-sure words, which the evidence line now says (a rider-checked level keeps
    its word: no fact says that)."""
    if not facts:
        return summary
    kept = []
    for line in summary:
        if line["id"] in FACT_LINES:
            continue
        if line["id"] == "stress":
            tier, half = int(row["stress_tier"]), row.get("stress_half") is True
            value = stress_short(tier, half)
            if evidence_grade(row) == RIDER_CHECKED:
                value += f" · {GRADE_WORDS[RIDER_CHECKED]}"
            line = {**line, "value": value}
        kept.append(line)
    return kept


# A fact as the road card words it: one short value beside its label. The raters' facts and the
# junction card keep `road_facts`' own words.
_CARD_LABELS = {"traffic": "Vehicles a day", "lanes": "Lanes"}
_ESTIMATED_TRAFFIC = re.compile(r"(Not counted; about [\d,]+) a day(?: \((.+)\))?")


def card_fact(found: dict) -> dict:
    """{"Traffic": "24,100 vehicles a day"} as {"Vehicles a day": "24,100"}, and so on; what is
    left out of the value stays in its (i) note or its source."""
    id_, value, detail = found["id"], found["value"], found["detail"]
    if id_ == "speed":
        value = value.split(", ")[0]
    elif id_ == "traffic":
        value = value.replace(" vehicles a day", "", 1)
        estimate = _ESTIMATED_TRAFFIC.fullmatch(value)
        if estimate:
            value, usual = estimate.groups()
            if usual:
                detail = f"{usual[:1].upper()}{usual[1:]}. {detail}"
    elif id_ == "setting":
        value = value.replace(" of a spot here", "")
        # "under 10 people and about 20 jobs" keeps its "about": "under" is not said of both.
        value = re.sub(r"(about [\d,]+ people) and about ", r"\1, ", value)
    label = _CARD_LABELS.get(id_, found["label"])
    return {**found, "label": label, "value": value, "detail": detail}


# The level's narrative (the owner, 2026-11-13: "Add the big LTS with a color and narrative
# justification of the rating"): a short plain sentence saying why the road has its level, from
# a rating row's note or the rule that set it. The fact lines beside it say the numbers, and the
# evidence line how much is estimated, so it repeats neither (the owner, 2026-12-24).
def narrative(row: dict, facts: list[dict], kind: str | None = None) -> str | None:
    """Why the road has its level, in plain words; None on a mountain-bike trail."""
    if is_mtb_trail(row):
        return None
    tier = int(row["stress_tier"])
    rule = str(row.get("stress_rule") or "")
    note = override_note(row)
    recorded = any(f["kind"] == RECORD and f["id"] in ("speed", "traffic", "lanes") for f in facts)
    if note:
        # A rating row's own public note, on any level, Avoid included (the review of 24a31628).
        reason = note.rstrip(".")
    elif tier == 5:
        words = why_words(row, kind)
        reason = words if words.lower().startswith("avoid") else f"Avoid: {words}"
    elif row.get("stress_adjustment_id") is not None:
        reason = why_words(row, kind)
    elif rule.startswith("trail-class way") and ESTIMATED_RULE not in rule:
        reason = "Path away from traffic: no cars"
    elif rule.startswith("mixed traffic") and recorded:
        reason = "Shared lane with cars"
    elif rule.startswith("bike lane") and recorded:
        reason = "Painted bike lane beside traffic"
    else:
        # Every other rule, and a road whose facts are too thin to say more: the rule's words.
        reason = why_words(row, kind)
    return reason[:1].upper() + reason[1:] + "."


def describe(row: dict, router: dict) -> dict:
    """The panel's answer for one row and the router's facts about its way."""
    path = bool(row.get("is_trail_class"))
    # A mountain-bike trail's own name (`mtb_name`: name, ref or mtb:name) where the router
    # and the long-trail name have none (the owner, 2026-10-10).
    # And an unnamed bike way beside a named street, that street's bike lane ("9th Street
    # Northwest protected bike lane"; v0.7.0 "Go riding fixes" item 4), as the route
    # description names it.
    # On a road, `sidepath_name` is the side path it asks riders to use (review RL-1),
    # never the road's own name.
    name = (
        router.get("name")
        or row.get("trail_name")
        or row.get("mtb_name")
        or (row.get("sidepath_name") if path else None)
    )
    # "path beside Kemp Mill Road" (`facility.sidepath_name`) heads the panel as a title.
    if name and name.startswith(SHARED_PREFIXES):
        name = name[0].upper() + name[1:]
    name_source = ROUTER if router.get("name") else (OSM if name else None)
    kind, kind_source = road_kind(router, row)
    # "Unnamed Trail", "Unnamed Path" or "Unnamed Road" (Stephen, 2026-12-22). The front end reads
    # the same titles as no name (roadInfo.ts UNNAMED_TITLES; tests/test_segment_info_api.py).
    title = name or unnamed_name(row, router.get("use"), router.get("use") in PATH_USES)
    open_, access = access_rows(row, router.get("bicycle"))
    facts = road_facts(row)
    evidence = evidence_of(facts, row)
    sections = [
        {
            "id": "road",
            "heading": "Road or path",
            "rows": [
                _row("Name", name or "No name mapped", name_source),
                _row("Kind", kind, kind_source),
                *scenic_rows(row),
            ],
        },
        {"id": "stress", "heading": "Traffic stress", "rows": stress_rows(row, kind)},
        {"id": "traffic", "heading": "Traffic", "rows": traffic_rows(row)},
        {"id": "riding", "heading": "Riding", "rows": riding_rows(row)},
        {"id": "access", "heading": "Bike access", "rows": access},
        {"id": "mass", "heading": "Mass Ride capacity", "rows": mass_rows(row)},
    ]
    sections = [
        s for s in sections if s["rows"] and not (s["id"] in TRAFFIC_SECTIONS and is_mtb_trail(row))
    ]
    return {
        "found": True,
        "title": title,
        "tier": int(row["stress_tier"]),
        # The exact step (441k: "The panel always shows the exact step and its words"): the
        # tier, or the tier and a half. `tier` stays the whole level the map colours by.
        "step": step_value(int(row["stress_tier"]), row.get("stress_half") is True),
        # Whether the live table can hold a half step yet: the suggestion form offers whole
        # steps only until it can.
        "half_steps": "stress_half" in row,
        # A ridden sidewalk: the panel says "Last resort" in place of the level (`is_last_resort`).
        "last_resort": is_last_resort(row),
        "open": open_,
        "osm_way_id": int(row["osm_way_id"]),
        "distance_m": round(float(row["distance_m"]), 1),
        # The nearest point on the way itself, [lon, lat]: the panel's Street View link
        # opens there, on the road it describes (OWNER-DECISIONS 441o).
        "on_way": [round(float(row["on_lon"]), 6), round(float(row["on_lat"]), 6)],
        "kind": kind,
        "summary": with_facts(summary_rows(row, router, open_), row, facts),
        # The facts behind the level and how much rests on records (`road_facts`).
        "facts": [card_fact(f) for f in facts],
        "evidence": evidence,
        "narrative": narrative(row, facts, kind),
        "sections": sections,
        "more": more_link(row, router),
        # A mountain-bike trail the layer draws: the panel asks for its elevation profile
        # (`core.trailprofile`) and offers no traffic-stress suggestion (the owner, 2026-10-19).
        "mtb_trail": is_mtb_trail(row),
        **trail_routing(row),
    }


def trail_routing(row: dict) -> dict:
    """Which graphs ride a mountain-bike trail the layer draws, for the panel's Route
    through this trail (`pipeline.trail_closures`): "offroad" the mountain-bike class and
    the drawn rated singletrack up to `singletrack.OFFROAD_MAX_LEVEL`, which the off-road
    graph (Gravel, Mountain Goat) and the Mountain Bike graph keep open (the owner's choice
    of 2026-10-19); "mtb" harder drawn singletrack, the Mountain Bike graph's alone; "atv" a
    trail shared with ATVs, Mountain Bike's with its "ATV trails" switch on (2026-12-24); None
    any other way, closed to every ride type.
    `trail_level` is the level the Mountain Bike ride type's hardest-level choice reads it at
    (`routemaker.mtbmode`)."""
    if not is_mtb_trail(row):
        return {"trail_open": None, "trail_level": None}
    reason = row.get("bike_access_reason")
    rated = row.get("mtb_level")
    opened = None
    if reason == "mtb":
        opened = "offroad"
    elif reason == "atv":
        # Shared with ATVs and dirt bikes: Mountain Bike's, with "ATV trails" on (2026-12-24).
        opened = "atv"
    elif reason == singletrack.NO_BICYCLE:
        low = (
            isinstance(rated, int)
            and rated <= singletrack.OFFROAD_MAX_LEVEL
            and offroad_rides_green(row)
        )
        opened = "offroad" if low else "mtb"
    level = mtbmode.effective_level(row.get("mtb_only") is True, row.get("mtb_level"))
    return {"trail_open": opened, "trail_level": level}


def segment_info(lat: float, lon: float, trail: bool = False) -> dict:
    """What is known of the way at the spot, or `{"found": false}`; with `trail`, of the
    mountain-bike trail tapped (`choose`)."""
    row = nearest_row(lat, lon, trail)
    if row is None:
        return {"found": False, "title": "No road here", "summary": [], "sections": []}
    from . import cards_es, stress_edits

    row["reviewer_surface"] = stress_edits.surface_of(int(row["osm_way_id"]))
    row["stress_pending"] = stress_edits.routing_pending(int(row["osm_way_id"]))
    router = router_facts(float(row["on_lat"]), float(row["on_lon"]), int(row["osm_way_id"]))
    # Made in English, then worded for a Spanish reader (`cards_es`); a rater's note stays.
    return cards_es.road_card(describe(row, router), noted=override_note(row) is not None)
