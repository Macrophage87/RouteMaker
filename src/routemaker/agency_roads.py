"""Road facts from an agency's own block layer, and what they say to the classifier.

OpenStreetMap is a volunteer's tagging of what is on the ground; a city's street
database is the city's record of what it signed, striped and counted. Where both
describe one road the agency's record is the better witness for a short list of
things - the posted speed, the lanes each way, whether the street is one-way,
the bike lane's type and width, parking and the daily count - and the owner
decided as much (OWNER-DECISIONS 151, 159): a matched agency value takes
precedence over the OSM tag and over this project's defaults, which stay the
fallback where nothing matched. In the District the owner put it without
qualification (item 190, 2026-10-02): "DC data takes priority over OSM. It's
updated regularly." - a record of no bike facility included. What stays with
OSM there is what a block cannot describe, because a block is the whole road
and not each of its ways: a facility OSM draws as its own way (item 190's own
exception), a carriageway of a divided road, a slip road, and a reversible
parkway or a junction stub where one-way is the wrong reading (`overlay`).

Three steps, kept apart so each can be tested alone:

* **parse** one layer's properties into `RoadFacts` (`parse_dc_roadway_block`,
  `parse_baltimore_centerline`, `parse_alexandria_transport_streets`): units,
  codes and the layer's quirks settled once and recorded as plain numbers per
  direction;
* **aggregate** the blocks a way was matched to (`pipeline.conflation.conflate_blocks`
  decides which and how much of the way each covers) into one `WayFacts`. OSM ways
  and agency blocks do not break at the same places, so a way can lie along
  several blocks, and the facts that describe it are the most stressful of
  theirs - the highest speed, the most lanes, the weakest facility - never an
  average that no block has; but a state's whole-road lane count must
  cover a quarter of the way (`_typical_lanes`);
* **overlay** the result onto the way's tags as the classifier reads them
  (`overlay`), saying for each attribute where its value came from.

The overlay changes what the classifier reads, the same arrangement as
`speed_corrections`: it is a statement about the rider's stress, and what
Valhalla does with a car's speed is a separate matter. One thing is different:
the direction of traffic. Where the overlay decides a way's one-way (the
District's record, rows B and C4 and the one-ways it fills, with item 190's
exceptions, which item 217 approved), the routing graph takes the same decision
(OWNER-DECISIONS 216, "Enforce on all maps"): `Overlay.routing` is what is laid
over the way's OSM tags in every variant's extract (`pipeline.variants.
agency_routing_tags`), so the classifier's `oneway` and the graph's are one
decision and cannot disagree. Baltimore's centerline never sets a direction or
a lane count (items 222, 223): it fills a missing posted speed only, and its
one-way and lane records are reported where they differ from OSM's.

Layer quirks found on the data (retrieved 2026-10-01), because a parser that
trusts the field names reads them wrongly:

* DC's `SPEEDLIMITS_IB` is empty on all 13,833 blocks and `SPEEDLIMITS_OB` carries
  the block's limit. Each direction is kept as published and the way's speed is
  the highest present, so the day DDOT fills the inbound field it is read.
* DC's bike-lane, parking and travel-lane widths are totals over the block's
  lanes, in feet (two bike lanes of five feet are `10`); they are divided by the
  count here. The `BIKELANE_*` fields hold the direction the facility serves,
  `IB`, `OB` or `BD` - except on a one-way block whose `BIKELANE_CONTRAFLOW` is
  not set, where the label is not reliable (review r2: measured against OSM's
  with-flow lanes, DC labels such a lone lane against the traffic 200 times and
  with it 56; every OSM-mapped contraflow lane, 43 of 43, carries the flag). A
  lone lane on an unflagged one-way block is the with-flow lane, and only the
  flag makes a lane a contraflow lane (`_block_bike`).
* DC's outbound is the block's digitising direction and inbound is against it,
  as measured on the one-way blocks (review r1: `SUMMARYDIRECTION` `OB` runs
  with the line 1,023 times to 49, `IB` against it 888 to 33). The matcher says
  whether each OSM way runs with its block or against it (`BlockShare.along`),
  so a one-way carriageway of a divided road takes its own direction's lanes
  and bike lane, and a lane against a one-way's traffic is a contraflow lane.
* Baltimore's `fr_speed_limit` and `to_speed_limit` are filled on 19 of 48,522
  centerlines, all zero; its `speed` attribute is the number the city keeps on
  the line (25 on 26,722 of them, `1` on its alleys), and is read as the speed
  limit with that source named, so a reviewer sees that it is the city's field
  and not a posted-sign survey. It fills only where OSM has no `maxspeed`: OSM's
  posted speed wins (OWNER-DECISIONS 184, "Fill gaps only").

`functional_class` never reaches the classifier, deliberately. Item 151 lists
it among the Roadway Block's facts, but the Furth tables the classifier applies
take speed, lanes, volume and the facility, not a class. The road class the
classifier does read (for the speed defaults and the arterial floor) is OSM's
`highway`, which exists everywhere in the region, not only on the matched
streets. The one reader is the matcher: a freeway-class way may take a block
naming a different street only where the block is itself a freeway
(`FREEWAY_CLASSES`; review r2, Canal Road NW took M Street NW's block). The class
is also kept for the reports and as a feature for the decimal stress model
(FOLLOWUP-DECIMAL-STRESS, item 156).
"""

from __future__ import annotations

import functools
import gzip
import json
import re
from collections import defaultdict
from collections.abc import Collection, Iterable, Iterator, Mapping, Sequence
from dataclasses import asdict, dataclass, field, replace
from datetime import date
from pathlib import Path
from typing import NamedTuple

from .geo import Point, distance_to_line, haversine
from .override_manifest import live_paths
from .surfaces import is_paved_surface
from .tags import (
    ONEWAY_JUNCTIONS,
    cycleway_sides,
    has_shoulder,
    is_oneway,
    posted_maxspeed,
    side_buffered,
)
from .tags import lanes_per_direction as osm_lanes_per_direction

METRES_PER_FOOT = 0.3048

DC_AGENCY = "dc-roadway-block"
BALTIMORE_AGENCY = "baltimore-centerline"
ALEXANDRIA_AGENCY = "alexandria-transport-streets"
# Florida DOT's Roadway Characteristics Inventory, as its Transportation Data and Analytics
# office publishes it (the `Maximum_Speed_Limit_TDA`, `Number_Of_Lanes_TDA` and
# `Bike_Lane_TDA` layers): the state's own record of the state roads and the larger county
# ones, for the Southwest Florida area.
FDOT_AGENCY = "fdot-rci"
# Virginia DOT's posted speed limits (`VDOT_Posted_Speed_Limits`) and lane inventory
# (`NUMOFLANES`), for the Virginia joined area: the state's own record of the roads it
# keeps, and of the city and town streets it inventories.
VDOT_AGENCY = "vdot"
# PennDOT's Roadway Management System (`roadwaysegments`, `roadwayadmin`, `roadwayshoulder`
# on gis.penndot.gov `opendata`), for the Western Maryland and Pittsburgh area: the state's
# record of the roads it keeps; and its local roads layer (`pennsylvanialocalroads`), read
# for the surface only.
PENNDOT_AGENCY = "penndot"
PENNDOT_LOCAL_AGENCY = "penndot-local"
# Delaware DOT's road inventory on FirstMap (`DE_Roadways_Main` layers 15 "SPEED LIMIT" and
# 20 "ROADWAY LANE SHOULDER MEDIAN"), for the Maryland and Delaware area: the state's record
# of the roads it keeps, nearly all of Delaware's outside the towns.
DELDOT_AGENCY = "deldot"
# West Virginia DOH's linear referencing layers (`Publication_LRS` 63 speed limit, 74
# through lanes, 70 surface type), for the West Virginia area: every state and county route.
WVDOH_AGENCY = "wvdoh"
# The states from Pennsylvania to Maine, read through one table (`routemaker.state_layers`):
# each DOT's own layers, and what each state reports to the federal HPMS file.
CTDOT_AGENCY = "ctdot"
MAINEDOT_AGENCY = "mainedot"
NYSDOT_AGENCY = "nysdot"
VTRANS_AGENCY = "vtrans"
HPMS_AGENCY = "hpms"
# The Carolinas, through the same table.
NCDOT_AGENCY = "ncdot"
SCDOT_AGENCY = "scdot"
# Two Florida counties' street files, read for the speed limit only (`parse_fl_county`):
# Lee County's "Road Centerlines with Address Ranges" and Sarasota County's "Street".
LEE_AGENCY = "fl-lee"
SARASOTA_AGENCY = "fl-sarasota"
# Georgia DOT, and the Florida counties and cities whose street files fill speed gaps
# (`state_layers.FLORIDA_STREETS`).
GDOT_AGENCY = "gdot"
FL_STREET_AGENCIES = (
    "fl-hillsborough", "fl-miami-dade", "fl-palm-beach", "fl-orlando", "fl-st-pete",
)  # fmt: skip
# The speed label of a limit an agency reported and nobody says is posted (HPMS, the two
# Florida counties): read only
# where no agency layer gives the way a posted one, and only where OSM has none (`overlay`).
# HPMS lanes are held to the same (`WayFacts.lanes_reported`).
REPORTED = "reported"
# PennDOT records 55, the statutory default, on a segment with no posted limit, so a 55 on an
# in-town street that is not a through highway is no posted figure (South Main Street, Centre
# Avenue, Beech Street in Pittsburgh). It is left out there and OSM's `maxspeed` or the state's
# town default stands; a 55 on these classes, in town or not, stays.
PENNDOT_UNPOSTED_MPH = 55
PENNDOT_UNPOSTED_KEPT_HIGHWAYS = frozenset(
    {"motorway", "motorway_link", "trunk", "trunk_link", "primary", "primary_link"}
)


@dataclass(frozen=True)
class Adapter:
    """How the rebuild reads one agency's street layer: the one place an adapter is
    described, so a new state's layer is one entry here (and its law one entry in
    `routemaker.state_law`). Each flag is read through the set named beside it below."""

    agency: str
    # It records bike facilities on the street itself (`BIKE_AGENCIES`).
    bike_facilities: bool = False
    # Its bike lanes fill only where OSM has no cycleway tag (`BIKE_FILL_AGENCIES`).
    bike_fills: bool = False
    # It classes its roads, so the freeway check applies to its blocks (`CLASSED_AGENCIES`).
    classed: bool = False
    # It covers one city only (`CITY_ONLY_AGENCIES`).
    city_only: bool = False
    # It records the state roads only and names no street (`STATE_ROAD_AGENCIES`).
    state_roads_only: bool = False
    # Its one-way and lane records are not read (`DIRECTION_AND_LANES_IGNORED`).
    direction_and_lanes_ignored: bool = False
    # Its record overrides OSM's own tagging where they disagree (`RECORD_WINS`).
    record_wins: bool = False
    # A way takes its record only where the street names agree, or are the same street-type
    # words (`NAME_REQUIRED_AGENCIES`).
    name_required: bool = False


ADAPTERS: dict[str, Adapter] = {
    adapter.agency: adapter
    for adapter in (
        Adapter(DC_AGENCY, bike_facilities=True, classed=True, record_wins=True),
        Adapter(BALTIMORE_AGENCY, classed=True, direction_and_lanes_ignored=True),
        Adapter(ALEXANDRIA_AGENCY, classed=True, city_only=True),
        Adapter(FDOT_AGENCY, state_roads_only=True, bike_fills=True),
        Adapter(VDOT_AGENCY, state_roads_only=True),
        Adapter(PENNDOT_AGENCY, state_roads_only=True),
        # Both record subdivision and county streets too, but are held to the state road
        # classes as VDOT's are until a spot check against OSM says the streets match.
        Adapter(DELDOT_AGENCY, state_roads_only=True),
        Adapter(WVDOH_AGENCY, state_roads_only=True),
        Adapter(CTDOT_AGENCY, state_roads_only=True),
        Adapter(MAINEDOT_AGENCY, state_roads_only=True),
        Adapter(NYSDOT_AGENCY, state_roads_only=True),
        Adapter(VTRANS_AGENCY, state_roads_only=True),
        Adapter(HPMS_AGENCY, state_roads_only=True),
        Adapter(NCDOT_AGENCY, state_roads_only=True),
        Adapter(SCDOT_AGENCY, state_roads_only=True),
        # Named streets, never a freeway: `classed` keeps a motorway or trunk way from
        # taking a differently named local road's record, and an unnamed way takes none.
        Adapter(PENNDOT_LOCAL_AGENCY, classed=True, name_required=True),
        Adapter(LEE_AGENCY, classed=True, name_required=True),
        Adapter(SARASOTA_AGENCY, classed=True, name_required=True),
        *(Adapter(a, classed=True, name_required=True) for a in FL_STREET_AGENCIES),
    )
}


# The records that only fill what no other agency's record and no OSM tag says.
GAP_AGENCIES = frozenset({HPMS_AGENCY, LEE_AGENCY, SARASOTA_AGENCY, *FL_STREET_AGENCIES})


def _agencies(flag: str) -> frozenset[str]:
    return frozenset(a.agency for a in ADAPTERS.values() if getattr(a, flag))


# The layers that record bike facilities on the street itself.
BIKE_AGENCIES = _agencies("bike_facilities")
# The layers whose bike lanes only fill what OSM leaves unsaid (`_fill_bike`).
BIKE_FILL_AGENCIES = _agencies("bike_fills")
# How much of a way their lanes must cover to be written on it: a lane on half of a way is
# not a lane on all of it. Our default, unmeasured; as `CITY_MIN_COVERAGE`.
BIKE_FILL_MIN_COVERAGE = 0.9

# A posted limit below this is not a speed limit: DC has blocks at 0 and 5 mph,
# Baltimore's alleys are `1`. Read as "no value", so the way falls back to OSM
# and then to the default.
MIN_POSTED_MPH = 10
MAX_POSTED_MPH = 80

# What kind of bike facility a direction has, weakest first. The numbers are
# the rank `aggregate` takes a minimum over.
BIKE_NONE, BIKE_LANE, BIKE_BUFFERED, BIKE_PROTECTED = 0, 1, 2, 3

DIRECTIONS = ("ib", "ob")

# Reversible lanes (OWNER-DECISIONS 405, 408): the Roadway Block's
# TOTALTRAVELLANESREVERSIBLE is stale where the reversible operation ended
# ("Conneticut Avenue Reversible lanes were removed in 2020", DCist 2021-12-15), so a
# block's reversible lanes count only where a reviewed allowlist of BLOCKKEYs names it
# (empty until the owner has checked the other blocks against current conditions), and
# never on a street named here. The Mass Ride width (`routemaker.massflow.DcRules`, built
# from `settings.MASS_RIDE_DC_*`, whose values a test holds equal to these) reads that rule.
# Before the rebuild bundle the classifier counted them in the peak direction
# (OWNER-DECISIONS 179); 408 gave it the width's rule.
#
# OWNER-DECISIONS 425 then split the two readings: "Keep counting them, probably in each
# direction in most cases. These tend to be high stress commuter roads." So the classifier
# and the crossing stress count a block's reversible lanes in EACH direction (the
# conservative, stress-averse reading: 16th St NW, Canal Rd, Clara Barton Pkwy, Chain
# Bridge Rd, Independence Ave), except on a street named here (Connecticut Ave NW, whose
# lanes 412's override sets): `classifier_reversible`. The Mass Ride width keeps 405's
# zero-until-checked (`counted_reversible`), where zero is the narrow, safe reading.
VERIFIED_REVERSIBLE_BLOCKS: frozenset[str] = frozenset()
ENDED_REVERSIBLE_STREETS: frozenset[str] = frozenset({"CONNECTICUT AVE NW"})

# Roads that are not built yet take no block: OSM's `highway=proposed` is a
# line on a plan, and review r3 found 17th Street NE 1075230957 and I Street NE
# 1248940124 taking blocks.
UNBUILT_HIGHWAYS = frozenset({"proposed"})

# Ways of these classes take a street block only where the street name agrees: a
# service road or a track runs beside a street without being it.
NAME_REQUIRED_HIGHWAYS = frozenset({"service", "track"})

# Layers whose records reach a way of any class only where the street name agrees, or is the
# same street-type words (`same_street_types`).
NAME_REQUIRED_AGENCIES = _agencies("name_required")

# Ways of these classes are matched to a block whatever the two names say:
# agencies and OSM name freeways differently (OSM's "Anacostia Freeway" is DC's
# "INTERSTATE 295"), and there is no street beside one for it to be mistaken
# for. Every other class is vetoed by a block that names a different street
# (`conflate_blocks(name_free=...)`). Primary and secondary roads were in this
# set until review r1 found them taking a neighbour's or a cross street's block
# where no agreeing block was near (North Capitol Street took Clermont Drive's;
# Ohio Drive SW took East Basin Drive's 33,679 vehicles a day).
NAME_FREE_HIGHWAYS = frozenset({"motorway", "motorway_link", "trunk", "trunk_link"})

# The agency road classes that are freeways: DC's FHWA functional class 1
# (Interstate) and 2 (other freeway or expressway), Baltimore's `sha_class` INT
# and FWY. A name-free way takes a block naming a different street only where
# the block is one of these, so an interstate named differently by OSM and the
# agency still matches while a trunk road does not take the arterial it merges
# into (review r2: Canal Road NW took M Street NW's block, 35 to 20 mph, and the
# Whitehurst Freeway and the 3rd Street Tunnel took M Street's and Washington
# Avenue's).
FREEWAY_CLASSES = frozenset({"1", "2", "INT", "FWY"})
# The layers that class their roads; the freeway check applies to their blocks.
CLASSED_AGENCIES = _agencies("classed")

# OWNER-DECISIONS 190 makes a DC block's one-way record override OSM's explicit
# two-way tagging, but not on a way shorter than this: a junction stub of a few
# metres is the turn between two streets, and the block it lies along describes
# one of them (review r2: New Jersey Avenue NW at 17 m, 1st Street NE at 9 m).
# Inclusive, and to the whole metre the reports print (`is_junction_stub`):
# review r3 found New Jersey Avenue NW 1508260473, listed at 30 m (30.2 m
# measured), overridden as "not below" the threshold.
MIN_ONE_WAY_OVERRIDE_M = 30.0


def is_junction_stub(length_m: float | None) -> bool:
    """Whether a way is a junction stub that a block's direction record does not
    override (rows B and C4): at most MIN_ONE_WAY_OVERRIDE_M, measured to the
    whole metre. A way's length is a digitising artefact well beyond a metre, so
    the threshold is applied at the precision every report states it in."""
    return length_m is not None and round(length_m) <= MIN_ONE_WAY_OVERRIDE_M


# The road classes whose one-way OSM tagging a two-way block never undoes: a
# freeway's or a trunk road's one-way ways are its carriageways, and the block
# is the whole road (review r2, item 190 rows C1-C3).
CARRIAGEWAY_HIGHWAYS = frozenset({"motorway", "trunk"})

# The agencies whose posted speed only fills a gap in OSM's. Baltimore's `speed`
# field is the city's attribute, not a survey of signs, and the owner chose
# "Fill gaps only (Recommended)" (OWNER-DECISIONS 184). DC's posted limits take
# precedence over OSM's (item 151). Alexandria's recorded speed (PLAN.md item 183)
# fills a way OSM gives no `maxspeed` and, by the owner's choice below, replaces
# OSM's posted speed too.
#
# The owner chose (2026-10-16 16:51 UTC, "City wins") that the city's speed beats OSM's,
# as DC's does. This is the one switch: True moves Alexandria out of
# SPEED_FILLS_ONLY into the record-wins group for the speed (its one-way and lanes
# are never read either way).
ALEXANDRIA_SPEED_WINS = True
SPEED_FILLS_ONLY = frozenset(
    {BALTIMORE_AGENCY} | (set() if ALEXANDRIA_SPEED_WINS else {ALEXANDRIA_AGENCY})
)

# The city layers whose blocks are held to the city's own streets
# (`pipeline.conflation.road_facts_by_way`): never on a freeway, a trunk road or
# their slip roads, whatever the names say (review: an unnamed "PRIMARY ROAD"
# block gave the Capital Beltway 25 mph), and only on a way the city's blocks
# cover almost wholly, so a way crossing the city line is left to OSM and the
# defaults. The coverage stands in for the city boundary, which the rebuild does
# not load: Transport Streets is the city's centerlines and ends at its line.
CITY_ONLY_AGENCIES = _agencies("city_only")
CITY_BARRED_HIGHWAYS = frozenset({"motorway", "motorway_link", "trunk", "trunk_link"})
CITY_MIN_COVERAGE = 0.9

# The state DOT layers that record the state roads only and name no street (FDOT's RCI is
# keyed by a roadway number): their blocks are held to the road classes a state road is
# mapped as, so a side street or a service road beside a state road never takes its record
# (`pipeline.conflation.road_facts_by_way`). Our default, unmeasured.
STATE_ROAD_AGENCIES = _agencies("state_roads_only")
STATE_ROAD_HIGHWAYS = frozenset(
    {
        "motorway",
        "motorway_link",
        "trunk",
        "trunk_link",
        "primary",
        "primary_link",
        "secondary",
        "secondary_link",
        "tertiary",
        "tertiary_link",
    }
)

# The agencies whose one-way and lane records are never used, for the classifier
# or for routing: Baltimore's centerline (OWNER-DECISIONS 222, "Ignore it; keep
# OSM (Recommended)"; 223, "Baltimore's data doesn't seem nearly as complete as
# DC"). The overlay reports where they differ from OSM's (`overlay`), and the
# way keeps OSM's own one-way and lanes.
DIRECTION_AND_LANES_IGNORED = _agencies("direction_and_lanes_ignored")

# The owner's corrections to a District block's record (OWNER-DECISIONS 197),
# read by the matcher from the image's `fixtures/overrides/`, the directory the
# owner's other decided corrections are checked in to: a file's `agency_blocks`
# (fixtures/overrides/README.md). Each names a block by the layer's own key for
# it (DC's `BLOCKKEY`, `RoadFacts.block_key`) and its street (`ROUTENAME`), and
# the facts of it that are withheld, so OSM's value stands; only the posted
# speed may be withheld. An entry may instead (or as well) correct the block's
# direction (`direction`, DC's SUMMARYDIRECTION labels, OWNER_DIRECTIONS): a
# street whose one-way DC has not yet recorded (owner 2026-10-26, Sheridan St
# NW). Not by the installed block id: that is
# `dc-<OBJECTID>-<part>`, and OBJECTID is the ArcGIS row number, which DC's
# republishing may reassign (gate review, should-fix 1).
OVERRIDES_DIR = Path(__file__).resolve().parents[2] / "fixtures" / "overrides"
WITHHOLDABLE = frozenset({"speed"})
# The directions an owner's block correction may give, in DC's own labels against
# the block's line: `OB` one-way in the direction the block's line is drawn (for
# DC, FROMSTREET toward TOSTREET; check the line), `IB` the other way, `BD` both.
OWNER_DIRECTIONS = frozenset({"OB", "IB", "BD"})
# How the report names a value the owner withheld (dc-osm-discrepancies).
OWNER_OVERRIDE = "owner override"
# The reason and evidence a suggested override leaves for the owner to fill
# (`pipeline.dc_osm_newer`). Every loader of an override refuses them as written,
# so a suggestion copied in unfilled is caught before it is in force: this one
# (`withheld_blocks`), `manage.py load_access_overrides`, and the kept list.
REASON_PLACEHOLDER = "<the owner's words>"
EVIDENCE_PLACEHOLDER = "<what was seen on the spot>"
PLACEHOLDERS = frozenset({REASON_PLACEHOLDER, EVIDENCE_PLACEHOLDER})


def placeholder_problem(field: str, text: object) -> str | None:
    """Why `text` is still a suggestion's placeholder for `field`, or None."""
    if isinstance(text, str) and text.strip() in PLACEHOLDERS:
        return (
            f"{field} is still the suggested placeholder {text.strip()!r}: write the owner's "
            "own words (reason) and what was seen on the spot (evidence) before loading it"
        )
    return None


class WithheldBlockRefused(ValueError):
    """An `agency_blocks` entry is malformed, or names a fact that cannot be withheld."""


class WithheldBlock(NamedTuple):
    """One block the owner has corrected (`withheld_blocks`)."""

    # The block's street as the layer names it (DC's ROUTENAME), checked
    # against the installed block's: a key that came to name another street
    # withholds nothing (`resolve_withheld`).
    routename: str
    facts: frozenset[str]
    # The owner's direction for the block (OWNER_DIRECTIONS), None to keep DC's.
    direction: str | None = None


def _street_key(name: str | None) -> str:
    return " ".join((name or "").upper().split())


def withheld_blocks(directory: str | Path | None = None) -> dict[str, WithheldBlock]:
    """{block key: the block's street, the facts withheld and the owner's
    direction} from every live override file's `agency_blocks` in `directory`
    (OVERRIDES_DIR; `routemaker.override_manifest`). A file without the key has none. Each entry is
    `{"blockkey": <the layer's key, DC's BLOCKKEY>, "routename": <its ROUTENAME>,
    "withhold": [...], "direction": <OWNER_DIRECTIONS>, "reason": ...,
    "evidence": ...}`, with `withhold`, `direction` or both."""
    held: dict[str, set[str]] = defaultdict(set)
    names: dict[str, str] = {}
    directions: dict[str, str] = {}
    # Only the live files (`fixtures/overrides-manifest.json`): a draft's blocks wait for
    # the owner's go, as its rows do.
    for path in live_paths(directory or OVERRIDES_DIR):
        document = json.loads(path.read_text())
        entries = document.get("agency_blocks", []) if isinstance(document, dict) else None
        if not isinstance(entries, list):
            raise WithheldBlockRefused(f"{path.name}: agency_blocks must be a list")
        for index, entry in enumerate(entries):
            where = f"{path.name} agency_blocks[{index}]"
            key = entry.get("blockkey") if isinstance(entry, dict) else None
            if not isinstance(key, str) or not key.strip():
                raise WithheldBlockRefused(
                    f"{where}: blockkey must be the layer's key for the block (DC's BLOCKKEY)"
                )
            routename = entry.get("routename")
            if not isinstance(routename, str) or not routename.strip():
                raise WithheldBlockRefused(f"{where}: routename is required")
            if key in names and _street_key(names[key]) != _street_key(routename):
                raise WithheldBlockRefused(
                    f"{where}: block {key} is named {routename!r} here and {names[key]!r} before"
                )
            facts = entry.get("withhold", [] if "direction" in entry else None)
            if not isinstance(facts, list) or not set(facts) <= WITHHOLDABLE:
                raise WithheldBlockRefused(
                    f"{where}: withhold must list facts from {sorted(WITHHOLDABLE)}"
                )
            direction = entry.get("direction")
            if not facts and direction is None:
                raise WithheldBlockRefused(
                    f"{where}: withhold must list facts from {sorted(WITHHOLDABLE)}"
                )
            if direction is not None and direction not in OWNER_DIRECTIONS:
                raise WithheldBlockRefused(
                    f"{where}: direction must be one of {sorted(OWNER_DIRECTIONS)}"
                )
            if direction is not None and directions.get(key, direction) != direction:
                raise WithheldBlockRefused(
                    f"{where}: block {key} is given direction {direction} here and "
                    f"{directions[key]} before"
                )
            for name in ("reason", "evidence"):
                if not isinstance(entry.get(name), str) or not entry[name].strip():
                    raise WithheldBlockRefused(f"{where}: {name} is required")
                problem = placeholder_problem(name, entry[name])
                if problem:
                    raise WithheldBlockRefused(f"{where}: {problem}")
            names[key] = routename
            held[key].update(facts)
            if direction is not None:
                directions[key] = direction
    return {
        key: WithheldBlock(names[key], frozenset(held[key]), directions.get(key)) for key in names
    }


class WithheldResolution(NamedTuple):
    """The owner's withheld blocks against the installed ones (`resolve_withheld`)."""

    # {installed block id: the facts withheld}, as `aggregate` takes them.
    by_block: dict[str, frozenset[str]]
    # The withheld blocks no installed block carries the key of, and those whose
    # installed street is another: each a sentence for the rebuild's log.
    unmatched: tuple[str, ...]
    # {installed block id: the owner's direction}, as `aggregate` takes them.
    directions: dict[str, str] = {}


def resolve_withheld(
    withheld: Mapping[str, WithheldBlock], blocks: Iterable[tuple[str, RoadFacts]]
) -> WithheldResolution:
    """Which installed blocks (block id, facts) the owner's withheld blocks are.

    A withheld block not among them - the layer reinstalled without the key, the
    block gone from DC's layer, a key mistyped - and one whose installed street
    is not the one the owner named withhold nothing, and are named in
    `unmatched` for the rebuild to warn about: the agency's value is then what
    the classifier reads, against the owner's decision."""
    by_block: dict[str, frozenset[str]] = {}
    directions: dict[str, str] = {}
    found: dict[str, list[str]] = defaultdict(list)
    for block_id, facts in blocks:
        entry = withheld.get(facts.block_key) if facts.block_key else None
        if entry is None:
            continue
        found[facts.block_key].append(facts.name or "")
        if _street_key(facts.name) == _street_key(entry.routename):
            by_block[block_id] = entry.facts
            if entry.direction is not None:
                directions[block_id] = entry.direction
    unmatched = []
    for key, entry in sorted(withheld.items()):
        streets = found.get(key)
        if not streets:
            unmatched.append(
                f"block {key} ({entry.routename}) is not among the installed agency street blocks"
            )
        elif not any(_street_key(s) == _street_key(entry.routename) for s in streets):
            unmatched.append(
                f"block {key} is {', '.join(sorted(set(streets)))!s} in the installed blocks, "
                f"not {entry.routename}"
            )
    return WithheldResolution(by_block, tuple(unmatched), directions)


# The directory the internal-comparison layers are kept in. Arlington's Bike
# Comfort Index is for internal comparison only (OWNER-DECISIONS 152, 155) and is
# never a source: nothing that feeds the rebuild, a fixture or a published report
# reads from it (`refuse_internal_only`). Alexandria's Transport Streets left it on
# 2026-10-16, when the city confirmed its OpenData portal is CC0 (Alex311 request
# 26-00041150); its raw file moves out to
# `<DATA_ROOT>/reference/inputs/alexandria-transport-streets/`.
INTERNAL_ONLY_DIR = "internal-only"


class InternalOnlySource(ValueError):
    """An internal-comparison layer offered where a published input is read."""


def refuse_internal_only(path: str | Path) -> Path:
    """`path`, or `InternalOnlySource` when it lies under an `internal-only`
    directory."""
    if INTERNAL_ONLY_DIR in Path(path).parts or INTERNAL_ONLY_DIR in Path(path).resolve().parts:
        raise InternalOnlySource(
            f"{path} is under {INTERNAL_ONLY_DIR}/: internal comparison only "
            "(OWNER-DECISIONS 155), never a source for the rebuild or published output"
        )
    return Path(path)


def is_link(tags: Mapping[str, str]) -> bool:
    """A slip road (`*_link`). It keeps its own lanes and is given no block's
    count: review r1 found unnamed ramps taking the main road's block, and a
    one-lane ramp read as two to four lanes."""
    return str(tags.get("highway", "")).endswith("_link")


@dataclass(frozen=True)
class RoadFacts:
    """What one agency block says about its stretch of road.

    Per-direction values keep the layer's own labels as dict keys (`ib`/`ob` for
    DC); which of them runs which way along an OSM way is the matcher's to say
    (`aggregate`'s `along`), because a way can be digitised either way along its
    block. Everything is optional; an agency that does not publish a field
    simply leaves it out and the way keeps OSM's value.
    """

    agency: str
    name: str | None = None
    # Posted speed by direction label, mph.
    speed_mph: dict[str, int] = field(default_factory=dict)
    # Through lanes by direction label, plus the shared centre lane if any.
    lanes: dict[str, int] = field(default_factory=dict)
    # "one" or "both"; None where the layer does not say.
    way: str | None = None
    # On a one-way block, whether its traffic runs with the line's digitising
    # direction (DC `OB`, Baltimore `FT`) or against it (`IB`, `TF`).
    oneway_with: bool | None = None
    # Bike facility rank by direction label (BIKE_LANE, BIKE_BUFFERED, BIKE_PROTECTED).
    bike: dict[str, int] = field(default_factory=dict)
    contraflow: bool = False
    bike_width_ft: float | None = None
    # The direction labels whose bike lane runs beside a parking lane (DC's
    # `BIKELANE_PARKINGLANE_ADJACENT`): where Furth measures the lane's reach.
    bike_beside_parking: tuple[str, ...] = ()
    parking_lanes: int | None = None
    parking_width_ft: float | None = None
    lane_width_ft: float | None = None
    aadt: int | None = None
    aadt_year: int | None = None
    pci_score: int | None = None
    functional_class: str | None = None
    alley: bool = False
    # The layer's own key for the block (DC's `BLOCKKEY`), which the owner's
    # corrections name it by (`withheld_blocks`); the installed block id is
    # built from the ArcGIS row number.
    block_key: str | None = None
    # Travel lanes a direction that are part-time parking (a lane override,
    # OWNER-DECISIONS 412): counted for the classifier, left out of the Mass Ride width.
    part_time_parking_lanes: int | None = None
    # The paved shoulder's width, feet, by the side of the line it is on (`left`,
    # `right`; PennDOT's `roadwayshoulder`); 0 for none. Fills OSM's silence only (`overlay`).
    shoulder_ft: dict[str, float] = field(default_factory=dict)
    # The road's surface as an OSM `surface` value; fills OSM's silence only (`overlay`).
    surface: str | None = None

    def to_json(self) -> dict:
        """Only what is present, so a block with little to say costs little."""
        out = {}
        for key, value in asdict(self).items():
            # Identity, not equality: `0 == False` is true, and a block with
            # no parking lanes is saying so.
            if (value is None or value is False or value in ({}, (), "")) and (key != "agency"):
                continue
            out[key] = list(value) if isinstance(value, tuple) else value
        return out

    @classmethod
    def from_json(cls, row: Mapping) -> RoadFacts:
        known = cls.__dataclass_fields__
        values = {key: value for key, value in row.items() if key in known}
        if "bike_beside_parking" in values:
            values["bike_beside_parking"] = tuple(values["bike_beside_parking"])
        return cls(**values)


# -- parsing ----------------------------------------------------------------------


def _int(value) -> int | None:
    if value is None or value == "" or isinstance(value, bool):
        return None
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return None


def _float(value) -> float | None:
    if value is None or value == "" or isinstance(value, bool):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _posted(value) -> int | None:
    number = _int(value)
    if number is None or not MIN_POSTED_MPH <= number <= MAX_POSTED_MPH:
        return None
    return number


def _per_lane(total, count) -> float | None:
    total, count = _float(total), _int(count)
    if total is None or not count or total <= 0:
        return None
    return round(total / count, 2)


DC_BIKE_FLAGS = (
    ("BIKELANE_PROTECTED", BIKE_PROTECTED),
    ("BIKELANE_DUAL_PROTECTED", BIKE_PROTECTED),
    ("BIKELANE_BUFFERED", BIKE_BUFFERED),
    ("BIKELANE_DUAL_BUFFERED", BIKE_BUFFERED),
    ("BIKELANE_CONVENTIONAL", BIKE_LANE),
)


def _dc_bike(properties: Mapping) -> dict[str, int]:
    """Bike facility rank in each direction, from the `BIKELANE_*` flags.

    A flag's value is the direction it serves. A dual (two-way) facility serves
    both whichever side the flag names. The best rank in each direction wins:
    a block with a conventional lane both ways and a protected one inbound has
    a protected facility inbound and a lane outbound.
    """
    ranks = {direction: BIKE_NONE for direction in DIRECTIONS}
    for flag, rank in DC_BIKE_FLAGS:
        value = properties.get(flag)
        if not value:
            continue
        value = str(value).strip().upper()
        if flag.startswith("BIKELANE_DUAL") or value == "BD":
            served = DIRECTIONS
        elif value == "IB":
            served = ("ib",)
        elif value == "OB":
            served = ("ob",)
        else:
            continue
        for direction in served:
            ranks[direction] = max(ranks[direction], rank)
    return {direction: rank for direction, rank in ranks.items() if rank}


def dc_street_name(properties: Mapping) -> str | None:
    return properties.get("ROUTENAME") or None


def parse_dc_roadway_block(properties: Mapping) -> RoadFacts:
    """One DC "Roadway Block" record (DDOT, MapServer layer 163) as `RoadFacts`."""
    speeds = {}
    for label, field_name in (("ib", "SPEEDLIMITS_IB"), ("ob", "SPEEDLIMITS_OB")):
        if (speed := _posted(properties.get(field_name))) is not None:
            speeds[label] = speed

    lanes = {}
    for label, field_name in (
        ("ib", "TOTALTRAVELLANESINBOUND"),
        ("ob", "TOTALTRAVELLANESOUTBOUND"),
        ("bidirectional", "TOTALTRAVELLANESBIDIRECTIONAL"),
        ("reversible", "TOTALTRAVELLANESREVERSIBLE"),
    ):
        if (count := _int(properties.get(field_name))) is not None:
            lanes[label] = count
    counted = sum(lanes.get(label, 0) for label in ("ib", "ob", "bidirectional", "reversible"))
    if counted == 0:
        # A block whose directions are all zero is one whose lanes are not
        # recorded (599 two-way blocks read 0 and 0), not a road with none. Where
        # the total is there without a direction (nine blocks) it is kept as the
        # whole street's, as Baltimore's `lane_count` is.
        total = _int(properties.get("TOTALTRAVELLANES"))
        lanes = {"total": total} if total and total > 0 else {}
    # Lanes are only kept where something is non-zero, so a block with a
    # reversible lane and nothing else still has them.
    lanes = {label: count for label, count in lanes.items() if count or label in ("ib", "ob")}

    summary = (properties.get("SUMMARYDIRECTION") or "").strip().upper()
    way = {"BD": "both", "IB": "one", "OB": "one"}.get(summary)

    bike = _dc_bike(properties)
    parking = _int(properties.get("TOTALPARKINGLANES"))
    adjacent = (properties.get("BIKELANE_PARKINGLANE_ADJACENT") or "").strip().upper()
    beside_parking = {"BD": DIRECTIONS, "IB": ("ib",), "OB": ("ob",)}.get(adjacent, ())
    return RoadFacts(
        agency=DC_AGENCY,
        name=dc_street_name(properties),
        speed_mph=speeds,
        lanes=lanes,
        way=way,
        oneway_with={"OB": True, "IB": False}.get(summary),
        bike=bike,
        bike_beside_parking=tuple(d for d in beside_parking if d in bike),
        contraflow=bool(properties.get("BIKELANE_CONTRAFLOW")),
        bike_width_ft=(
            _per_lane(properties.get("TOTALBIKELANEWIDTH"), properties.get("TOTALBIKELANES"))
            if bike
            else None
        ),
        parking_lanes=parking,
        parking_width_ft=_per_lane(properties.get("TOTALPARKINGLANEWIDTH"), parking),
        lane_width_ft=_per_lane(
            properties.get("TOTALTRAVELLANEWIDTH"), properties.get("TOTALTRAVELLANES")
        ),
        aadt=_int(properties.get("AADT")) or None,
        aadt_year=_int(properties.get("AADT_YEAR")),
        pci_score=_int(properties.get("PCI_SCORE")),
        functional_class=(
            str(properties["FHWAFUNCTIONALCLASS"])
            if properties.get("FHWAFUNCTIONALCLASS") is not None
            else None
        ),
        block_key=str(properties["BLOCKKEY"]).strip() or None
        if properties.get("BLOCKKEY")
        else None,
    )


def baltimore_street_name(properties: Mapping) -> str | None:
    parts = [
        properties.get("dirpre"),
        properties.get("feanme"),
        properties.get("featype"),
        properties.get("dirsuf"),
    ]
    name = " ".join(str(part).strip() for part in parts if part and str(part).strip())
    return name or None


def parse_baltimore_centerline(properties: Mapping) -> RoadFacts | None:
    """One Baltimore "Street Centerline (Native)" record as `RoadFacts`.

    None for a record that is not a street a bicycle rides on the road: a line
    that is not active (`feat_status` other than `A`), and the layer's
    non-drivable features (`drivable` of `N`: footpaths, stairs and similar). An
    alley that is drivable keeps its facts and is flagged `alley`, and is given
    no speed.
    """
    if (properties.get("feat_status") or "A").strip() != "A":
        return None
    if properties.get("drivable") == "N":
        return None
    alley = properties.get("subtype") == "STRALY"

    speeds = {}
    for label, field_name in (("from", "fr_speed_limit"), ("to", "to_speed_limit")):
        if (speed := _posted(properties.get(field_name))) is not None:
            speeds[label] = speed
    if not speeds and not alley and (speed := _posted(properties.get("speed"))) is not None:
        # The city's `speed` attribute, not a surveyed sign; the label says so.
        speeds["centerline"] = speed

    direction = (properties.get("oneway") or "").strip().upper()
    lanes = {}
    if (count := _int(properties.get("lane_count"))) and count > 0:
        # `lane_count` is the whole street's; direction is not split.
        lanes["total"] = count
    return RoadFacts(
        agency=BALTIMORE_AGENCY,
        name=baltimore_street_name(properties),
        speed_mph=speeds,
        lanes=lanes,
        way="one" if direction in ("FT", "TF") else None,
        oneway_with={"FT": True, "TF": False}.get(direction),
        aadt=_int(properties.get("traffic_count_aadt")) or None,
        aadt_year=_int(properties.get("traffic_count_year")),
        functional_class=(properties.get("sha_class") or "").strip() or None,
        alley=alley,
    )


# Alexandria's Transport Streets records that are not a street a bicycle rides
# (`MTFCC`): parking aisles, alleys, walkways and private service roads, and the
# interstates and their ramps (bicycles are barred from them, and the layer
# classes the George Washington Memorial Parkway, the National Park Service's
# road, with them). A driveway (`SEG_TYPE`) is left out as well.
ALEXANDRIA_SKIPPED_MTFCC = frozenset(
    {
        "PARKING LOT ROAD",
        "ALLEY",
        "WALKWAY/PEDESTRIAN TRAIL",
        "PRIVATE ROAD FOR SERVICE VEHICLES",
        "INTERSTATE HIGHWAY",
        "RAMP",
    }
)


def parse_alexandria_transport_streets(properties: Mapping) -> RoadFacts | None:
    """One City of Alexandria "Transport Streets" record as `RoadFacts`.

    Only the posted speed (`SPEED_LIMIT`), as a default for a way OSM gives none
    (`SPEED_FILLS_ONLY`; PLAN.md item 183). The city records 20 mph on 1,591 of
    its 3,733 local-street segments and 25 on 1,938 (queried 2026-10-16), so
    there is no one citywide figure: the city's number for the street is the
    sourced default. `LANES` is empty on every record and the layer carries no
    LTS. `ONEWAY` is not read: no owner decision yet says whether the city's
    record may set a way's direction, as DC's does (OWNER-DECISIONS 216).

    None for a record that is not a street a bicycle rides
    (`ALEXANDRIA_SKIPPED_MTFCC`, a driveway, a segment not built).
    """
    if (properties.get("MTFCC") or "").strip() in ALEXANDRIA_SKIPPED_MTFCC:
        return None
    if (properties.get("SEG_TYPE") or "").strip() == "DRIVEWAY":
        return None
    if (properties.get("SEG_EXIST") or "Y").strip() != "Y":
        return None
    speed = _posted(properties.get("SPEED_LIMIT"))
    return RoadFacts(
        agency=ALEXANDRIA_AGENCY,
        name=(properties.get("FULL_NAME") or "").strip() or None,
        speed_mph={"posted": speed} if speed is not None else {},
        # Never a freeway class (the interstates are skipped), so a differently
        # named record never reaches a motorway or trunk way (`_freeway_block`).
        functional_class=(properties.get("MTFCC") or "").strip() or None,
    )


# `Bike_Lane_TDA`'s `DESCR` as the layer spells it. Not lanes: SHARROW, BUS-BIKE,
# UNDESIGNATED. Separated is read as buffered: the record does not say what separates it.
FDOT_BIKE_RANKS = {
    "DESIGNATED": BIKE_LANE,
    "COLORED": BIKE_LANE,
    "BUFFERED": BIKE_BUFFERED,
    "BOTH 2 AND 3": BIKE_BUFFERED,
    "SEPERATED": BIKE_BUFFERED,
}
# The direction a side's lane serves: the RCI's lines run with the mileposts, and `R` is the
# right-hand side going that way (DC's labels: `ob` with the line, `ib` against it).
FDOT_BIKE_SIDES = {"R": ("ob",), "L": ("ib",), "C": DIRECTIONS}


def fdot_layer(properties: Mapping) -> str:
    """The contest a record is matched in (`pipeline.conflation.road_facts_by_way`):
    `speed`, `lanes`, or `bike-` and its side. All are drawn on one centerline."""
    if "SPEED" in properties:
        return "speed"
    if "LANE_CNT" in properties:
        return "lanes"
    return f"bike-{_fdot_side(properties).lower()}"


def _fdot_side(properties: Mapping) -> str:
    return (properties.get("ROAD_SIDE") or "C").strip().upper()


def _fdot_bike(properties: Mapping) -> dict[str, int]:
    rank = FDOT_BIKE_RANKS.get((properties.get("DESCR") or "").strip().upper())
    if rank is None:
        return {}
    return dict.fromkeys(FDOT_BIKE_SIDES.get(_fdot_side(properties), ()), rank)


def parse_fdot_rci(properties: Mapping) -> RoadFacts | None:
    """One record of FDOT's speed, lane or bike lane layer as `RoadFacts`.

    `Maximum_Speed_Limit_TDA` carries the posted limit (`SPEED`) and
    `Number_Of_Lanes_TDA` the through lanes (`LANE_CNT`); each record is one side of the
    road (`ROAD_SIDE`): `C`, composite, for an undivided road, whose count is both
    directions together, and `L` or `R` for one carriageway of a divided road, whose count
    is that carriageway's. A carriageway's lanes are recorded as a total of twice its own,
    so `lanes_per_direction` reads its count back and the block never says one-way. The
    speed is the state's posted limit and is read as DC's and Alexandria's are, over OSM's;
    the lanes are the state's record too and win over OSM's. An odd composite count (a
    centre turn lane, or an extra lane one way) is read up to the next even total, so the
    busier direction's lanes count; the count as recorded is kept as `composite`, the
    lanes of a way OSM maps one-way with no opposite carriageway (`composite_lanes`).
    `Bike_Lane_TDA` carries one side's bike lane (`DESCR`, `FDOT_BIKE_RANKS`), which fills
    only OSM's silence (`BIKE_FILL_AGENCIES`).
    No layer names the street or its class.
    None for a record with none of these facts.
    """
    speed = _posted(properties.get("SPEED"))
    count = _int(properties.get("LANE_CNT"))
    side = _fdot_side(properties)
    bike = _fdot_bike(properties)
    lanes: dict[str, int] = {}
    if count and count > 0:
        lanes["total"] = (count + count % 2) if side == "C" else count * 2
        if side == "C":
            lanes["composite"] = count
    if speed is None and not lanes and not bike:
        return None
    return RoadFacts(
        agency=FDOT_AGENCY,
        speed_mph={"posted": speed} if speed is not None else {},
        lanes=lanes,
        bike=bike,
        block_key=(properties.get("ROADWAY") or "").strip() or None,
    )


# The figure each county's file holds on most of its streets, which is a default and not a
# sign: 25 on 71% of Lee's rows, 30 (Florida's unposted limit in town) on 68% of Sarasota's.
# Where OSM maps a limit, the default agrees on 22% of those miles in each county, against 76%
# (Lee) and 87% (Sarasota) at the figures kept, so it is left out and the way stays an
# estimate (measured 2026-12-26; docs/SOURCES.md, "Lee and Sarasota county street files").
FL_COUNTY_DEFAULT_MPH = {LEE_AGENCY: 25, SARASOTA_AGENCY: 30}
# The City of Venice's streets have a default of their own in Sarasota's file: 25 on 72% of them,
# where OSM agrees on about a third of the few miles it maps. 25 elsewhere in the file agrees.
VENICE_DEFAULT_MPH = 25
# Below this too few miles have a mapped limit to check the files by, and a wrong low figure
# would rate a road calmer than it is. Our default, unmeasured.
FL_COUNTY_MIN_MPH = 25


def parse_fl_county(properties: Mapping) -> RoadFacts | None:
    """One record of Lee or Sarasota County's street file as `RoadFacts`.

    Only the speed limit (Lee's `SpeedLimit`, not its `SPEED_DISPATCH`; Sarasota's
    `speedlimit`), as `REPORTED`: neither county says its figures are posted, so one fills a
    way that neither the state's record nor OSM gives a limit. None for the county's default
    (`FL_COUNTY_DEFAULT_MPH`) or Venice's (`VENICE_DEFAULT_MPH`), a figure under
    `FL_COUNTY_MIN_MPH`, Sarasota's 99 ("Unknown"), or a street not built yet (Sarasota's
    `lifecyclestatus` 1, preliminary).
    """
    if "SPEED_DISPATCH" in properties:
        agency, speed = LEE_AGENCY, _posted(properties.get("SpeedLimit"))
        name, road_class = properties.get("Full_St_Name"), properties.get("RoadClass")
    else:
        agency, speed = SARASOTA_AGENCY, _posted(properties.get("speedlimit"))
        name, road_class = properties.get("full_name"), properties.get("class")
        if properties.get("lifecyclestatus") == 1:
            return None
        if properties.get("maintenanceentity") == "CV" and speed == VENICE_DEFAULT_MPH:
            return None
    if speed is None or speed < FL_COUNTY_MIN_MPH or speed == FL_COUNTY_DEFAULT_MPH[agency]:
        return None
    return RoadFacts(
        agency=agency,
        name=(name or "").strip() or None,
        speed_mph={REPORTED: speed},
        functional_class=(road_class or "").strip() or None,
    )


# VDOT speed zones that are not the road's everyday posted limit: school zones and other
# variable zones post a lower limit only at certain hours.
VDOT_VARIABLE_ZONE = "VARIABLE"


def parse_vdot_speed(properties: Mapping) -> RoadFacts | None:
    """One record of VDOT's `VDOT_Posted_Speed_Limits` layer as `RoadFacts`.

    `CAR_SPEED_LIMIT` is the posted limit; a zone whose `SPEEDZONE_TYPE_DSC` is variable
    (a school zone, posted only at certain hours) is not the road's everyday limit and is
    left out. The route (`ROUTE_COMMON_NAME`, a route number such as `VA-35N`) is kept as
    the block key, not as a street name. None for a record with no usable limit.
    """
    zone = (properties.get("SPEEDZONE_TYPE_DSC") or "").strip().upper()
    if zone.startswith(VDOT_VARIABLE_ZONE):
        return None
    speed = _posted(properties.get("CAR_SPEED_LIMIT"))
    if speed is None:
        return None
    return RoadFacts(
        agency=VDOT_AGENCY,
        speed_mph={"posted": speed},
        block_key=(properties.get("ROUTE_COMMON_NAME") or "").strip() or None,
    )


# `NUMOFLANES`'s `FACILITY` codes (no metadata is published; read from the layer
# 2026-12-08): 3 a two-way undivided road, 4 one of a divided road. 1 (one-way, mostly
# ramps), 2 and 5 (reversible) are left to OSM's own lanes.
VDOT_UNDIVIDED = 3
VDOT_DIVIDED = 4
# A route record's name: route type and number, direction, then any suffix (a business
# route, a ramp), as in `R-VA   IS00095NB` or `R-VA   US00029NBBUS001`.
VDOT_ROUTE = re.compile(r"^(R-VA\s+[A-Z]{2}\d{5})(NB|SB|EB|WB)(.*)$")
VDOT_OPPOSITE = {"NB": "SB", "SB": "NB", "EB": "WB", "WB": "EB"}
# How far the other carriageway of a divided road may be for its lanes to count as
# recorded there: wider than most medians. Our default, unmeasured.
VDOT_OTHER_CARRIAGEWAY_M = 200.0


def vdot_route_direction(route_name: str | None) -> tuple[str, str] | None:
    """(route, direction) of a `NUMOFLANES` route name, or None for a street record."""
    match = VDOT_ROUTE.match((route_name or "").strip())
    if match is None:
        return None
    return f"{match[1]}|{match[3].strip()}", match[2]


def vdot_lane_count(properties: Mapping) -> int | None:
    count = _int(properties.get("NUMBEROFLANE"))
    return count if count and count > 0 else None


class Carriageways:
    """Where a state's lane layer records lanes for each direction of a route.

    A state inventories a divided road either in both directions, each record counting its
    own carriageway's lanes, or in one direction only, the record counting both ways. So a
    divided record's count is read as one direction's only where the other direction has a
    divided record with lanes beside it (`other_recorded`). A subclass says how a record
    names its route and direction (`route_direction`) and which records are a divided
    road's with lanes (`divided_with_lanes`)."""

    CELL_DEGREES = 0.01
    # How far the other carriageway of a divided road may be for its lanes to count as
    # recorded there: wider than most medians. Our default, unmeasured.
    OTHER_CARRIAGEWAY_M = VDOT_OTHER_CARRIAGEWAY_M
    OPPOSITE: Mapping[str, str] = {}

    def route_direction(self, properties: Mapping) -> tuple[str, str] | None:
        raise NotImplementedError

    def divided_with_lanes(self, properties: Mapping) -> bool:
        raise NotImplementedError

    def __init__(self, features: Iterable[Mapping]) -> None:
        self._cells: dict[tuple[str, str, int, int], list[list[Point]]] = defaultdict(list)
        for feature in features:
            properties = feature.get("properties") or {}
            route = self.route_direction(properties)
            if route is None or not self.divided_with_lanes(properties):
                continue
            for line in _feature_lines(feature.get("geometry")):
                points = [Point(lat=y, lon=x) for x, y, *_ in line]
                # Every cell under each segment, not only its ends' cells: a straight
                # rural stretch can run for kilometres between two vertices.
                cells: set[tuple[int, int]] = set()
                for a, b in zip(points, points[1:], strict=False):
                    (x0, y0), (x1, y1) = self._cell(a), self._cell(b)
                    for column in range(min(x0, x1), max(x0, x1) + 1):
                        for row in range(min(y0, y1), max(y0, y1) + 1):
                            cells.add((column, row))
                for cell in cells:
                    self._cells[(*route, *cell)].append(points)

    def _cell(self, point: Point) -> tuple[int, int]:
        return int(point.lon // self.CELL_DEGREES), int(point.lat // self.CELL_DEGREES)

    def other_recorded(self, properties: Mapping, geometry: Mapping | None) -> bool:
        """Whether the other direction of this record's route has lanes recorded within
        `OTHER_CARRIAGEWAY_M` of the record's middle."""
        route = self.route_direction(properties)
        lines = list(_feature_lines(geometry))
        if route is None or not lines or len(lines[0]) < 2:
            return False
        line = lines[0]
        x, y, *_ = line[len(line) // 2]
        middle = Point(lat=y, lon=x)
        key, direction = route[0], self.OPPOSITE[route[1]]
        column, row = self._cell(middle)
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for other in self._cells.get((key, direction, column + dx, row + dy), ()):
                    if distance_to_line(middle, other)[0] <= self.OTHER_CARRIAGEWAY_M:
                        return True
        return False


class VdotCarriageways(Carriageways):
    """`Carriageways` of VDOT's `NUMOFLANES`: I-95's NB and SB records count two or three
    lanes each, while US 29 NB's divided records count four to six lanes and US 29 SB
    carries none."""

    OPPOSITE = VDOT_OPPOSITE

    def route_direction(self, properties: Mapping) -> tuple[str, str] | None:
        return vdot_route_direction(properties.get("RTE_NM"))

    def divided_with_lanes(self, properties: Mapping) -> bool:
        return (
            vdot_lane_count(properties) is not None
            and _int(properties.get("FACILITY")) == VDOT_DIVIDED
        )


def parse_vdot_lanes(properties: Mapping, other_recorded: bool = False) -> RoadFacts | None:
    """One record of VDOT's `NUMOFLANES` layer as `RoadFacts`: the through lanes.

    An undivided road's count (`FACILITY` 3) is both directions together. A divided
    road's (`FACILITY` 4) is one carriageway's where the other direction is recorded
    beside it (`other_recorded`, from `VdotCarriageways`), and both ways otherwise. A
    carriageway's lanes are recorded as a total of twice its own, as FDOT's are, and an
    odd two-way count is read up to the next even total, so the busier direction's lanes
    count, the count as recorded kept as `composite` (`composite_lanes`). The speed
    column is not read: the posted speed layer is the state's record of the limit. None
    for a record with no lanes, or one of another kind.
    """
    count = vdot_lane_count(properties)
    facility = _int(properties.get("FACILITY"))
    if count is None or facility not in (VDOT_UNDIVIDED, VDOT_DIVIDED):
        return None
    one_side = facility == VDOT_DIVIDED and other_recorded
    lanes = {"total": count * 2} if one_side else {"total": count + count % 2, "composite": count}
    return RoadFacts(
        agency=VDOT_AGENCY,
        lanes=lanes,
        block_key=(properties.get("RTE_NM") or "").strip() or None,
    )


# -- PennDOT (Western Maryland and Pittsburgh) -------------------------------------
#
# Codes from PennDOT's RMS data dictionaries (RMSSEG, RMSADMIN, RMSTRAFFIC on PASDA,
# read 2026-12-17); the layers carry no domains of their own.

# `SURF_TYPE` as an OSM surface; 98 (bridge deck) and 99 (undefined) say nothing.
PENNDOT_SURFACES = {
    "20": "dirt",  # earth, unimproved
    "30": "dirt",  # earth, graded and drained
    "40": "gravel",  # stabilized soil, gravel or stone
    "51": "chipseal",  # bituminous surface treatment
    "52": "asphalt",
    "53": "asphalt",
    "61": "asphalt",
    "62": "asphalt",
    **{code: "concrete" for code in ("71", "72", "73", "74", "75", "76")},
    "80": "bricks",  # brick or block
}
# `pennsylvanialocalroads` gives its surface as miles of each kind: the most miles wins.
PENNDOT_LOCAL_SURFACE_MILES = (
    ("UNIMPROVED_MILES", "dirt"),
    ("GRAVEL_MILES", "gravel"),
    ("SEAL_COATED_MILES", "chipseal"),
    ("BITUMINOUS_MILES", "asphalt"),
    ("BRICK_MILES", "bricks"),
    ("CONCRETE_MILES", "concrete"),
)
# `FAC_TYPE` 1 is a one-way record: one carriageway of a divided road (`DIR_IND` N, S, E
# or W) or a one-way street (`O`); 2 is a two-way road, its `LANE_CNT` both directions.
PENNDOT_ONE_WAY = "1"
# `DIR_IND` of a one-way record in a direction: one carriageway of a divided road, whose
# traffic count is that direction's, unless it is a ramp, a route numbered 8000 to 8999.
PENNDOT_CARRIAGEWAY = frozenset({"N", "S", "E", "W"})
PENNDOT_RAMP_ROUTES = range(8000, 9000)
# `SHLD_SIDE_IND`: the side of the line a shoulder record is on.
PENNDOT_SHOULDER_SIDES = {"L": "left", "R": "right"}


def penndot_layer(properties: Mapping) -> str | None:
    """Which PennDOT road layer a record is from, by its fields: `segments`, `admin`,
    `shoulder` or `local`; None for another (the traffic layer installs as a count)."""
    if "LR_NAME" in properties:
        return "local"
    if "SHLD_SIDE_IND" in properties:
        return "shoulder"
    if "FAC_TYPE" in properties:
        return "segments"
    if "SPEED_LIMIT" in properties:
        return "admin"
    return None


def _penndot_local_surface(properties: Mapping) -> str | None:
    miles = [
        (_float(properties.get(key)) or 0.0, surface)
        for key, surface in PENNDOT_LOCAL_SURFACE_MILES
    ]
    most, surface = max(miles, key=lambda item: item[0])
    return surface if most > 0 else None


def parse_penndot(properties: Mapping) -> RoadFacts | None:
    """One record of a PennDOT road layer as `RoadFacts`.

    * `roadwaysegments`: the through lanes (`LANE_CNT`, turning and passing lanes left out
      by PennDOT), read as FDOT's are: a one-way record's (`FAC_TYPE` 1) count is its own
      direction's, a two-way record's both together; and the surface (`SURF_TYPE`).
    * `roadwayadmin`: the posted speed (`SPEED_LIMIT`, the daytime limit) and the FHWA
      functional class (`FHWA_FUNC_CLS`).
    * `roadwayshoulder`: one side's paved shoulder width (`SHLD_PAVE_WIDTH`, feet), on the
      left or right of the line (`SHLD_SIDE_IND`); each side is kept (`aggregate`).
    * `pennsylvanialocalroads`: the surface only, under `PENNDOT_LOCAL_AGENCY` and the
      street's name; its speed and lanes are almost all empty.

    None for a record with nothing the classifier reads.
    """
    layer = penndot_layer(properties)
    if layer == "local":
        surface = _penndot_local_surface(properties)
        if surface is None:
            return None
        name = " ".join(
            part
            for part in (
                (properties.get("LR_NAME") or "").strip(),
                (properties.get("LR_TYPE") or "").strip(),
            )
            if part
        )
        return RoadFacts(agency=PENNDOT_LOCAL_AGENCY, name=name or None, surface=surface)
    key = (properties.get("ST_RT_NO") or "").strip() or None
    if layer == "segments":
        count = _int(properties.get("LANE_CNT"))
        lanes: dict[str, int] = {}
        if count and count > 0:
            if (properties.get("FAC_TYPE") or "").strip() == PENNDOT_ONE_WAY:
                lanes["total"] = count * 2
            else:
                lanes = {"total": count + count % 2, "composite": count}
        surface = PENNDOT_SURFACES.get((properties.get("SURF_TYPE") or "").strip())
        if not lanes and surface is None:
            return None
        return RoadFacts(agency=PENNDOT_AGENCY, lanes=lanes, surface=surface, block_key=key)
    if layer == "admin":
        speed = _posted(properties.get("SPEED_LIMIT"))
        if speed is None:
            return None
        return RoadFacts(
            agency=PENNDOT_AGENCY,
            speed_mph={"posted": speed},
            functional_class=(properties.get("FHWA_FUNC_CLS") or "").strip() or None,
            block_key=key,
        )
    if layer == "shoulder":
        width = _float(properties.get("SHLD_PAVE_WIDTH"))
        side = PENNDOT_SHOULDER_SIDES.get((properties.get("SHLD_SIDE_IND") or "").strip())
        if width is None or width < 0 or side is None:
            return None
        return RoadFacts(agency=PENNDOT_AGENCY, shoulder_ft={side: width}, block_key=key)
    return None


def penndot_carriageway(properties: Mapping) -> str | None:
    """The direction (`DIR_IND` N, S, E or W) of a `roadwaytraffic` record that is one
    carriageway of a divided road; None for a two-way record, a one-way street (`O`) or a
    ramp (route 8000 to 8999), whose count is the whole road's."""
    direction = (properties.get("DIR_IND") or "").strip()
    if direction not in PENNDOT_CARRIAGEWAY:
        return None
    return None if _int(properties.get("ST_RT_NO")) in PENNDOT_RAMP_ROUTES else direction


NCDOT_RAMP_CLASSES = frozenset({"80", "82"})


def ramp_count(agency: str, properties: Mapping) -> bool:
    """Whether a count record is a ramp's own: PennDOT's routes 8000 to 8999, VDOT's named for one
    ("I-395S Ramp 6B"), and NCDOT's route classes 80 and 82."""
    if agency == PENNDOT_AGENCY:
        return _int(properties.get("ST_RT_NO")) in PENNDOT_RAMP_ROUTES
    if agency == VDOT_AGENCY:
        return " Ramp " in (properties.get("ROUTE_COMMON_NAME") or "")
    if agency == NCDOT_AGENCY:
        return properties.get("RouteClass") in NCDOT_RAMP_CLASSES
    return False


def penndot_count(
    properties: Mapping, opposite: float | None = None
) -> tuple[int, int | None] | None:
    """A `roadwaytraffic` record's daily count both ways and the year of the count it is
    factored from (`CUR_AADT`, `BASE_ADT_YR`). One carriageway's record
    (`penndot_carriageway`) counts its own direction: added to `opposite`, the other
    carriageway's count over the same stretch, or taken twice where there is none. Added,
    not each taken twice, because PennDOT does not always split a station's count evenly:
    PA 228 east of Mars Crider Road carries the station's whole 16,162 a day on its
    eastbound record and 302 on the westbound, so each taken twice gave 32,324 and 604.
    None without a count."""
    count = _int(properties.get("CUR_AADT"))
    if not count or count <= 0:
        return None
    if penndot_carriageway(properties):
        count += round(opposite) if opposite is not None else count
    return count, _int(properties.get("BASE_ADT_YR"))


# -- DelDOT (Delaware) ---------------------------------------------------------------
#
# Values as the FirstMap layers hold them (read 2026-12-22); the layers carry no domains.

# The speed layer's `VALUE_TEXT` says where each limit comes from. "Delaware Code" rows are
# the statutory default and "Unknown" ones unsourced: only a posted or resolved limit is the
# road's own record, so the law's default never wins over OSM.
DELDOT_POSTED_SOURCES = frozenset({"POSTED SIGNAGE", "RESOLUTION"})
DELDOT_DIVIDED = "DIVIDED"
DELDOT_TWO_WAY = "BI-DIRECTIONAL"
# `SURFACE_TYPE` as an OSM surface. Composite is asphalt over concrete.
DELDOT_SURFACES = {
    "ASPHALT": "asphalt",
    "COMPOSITE": "asphalt",
    "CONCRETE": "concrete",
    "CRCP": "concrete",
    "BRICK": "bricks",
    "SURFACE TREATED": "chipseal",
}
# A handful of records count 11 to 20 through lanes, a ramp junction's or a toll plaza's:
# more than this is read as no count. Our default, unmeasured.
STATE_MAX_THROUGH_LANES = 8
# `ROAD` is the road's inventory id and its direction: `NC-00001-F` forward, `-R` reverse.
DELDOT_ROAD = re.compile(r"^(.+)-([FR])$")


def deldot_layer(properties: Mapping) -> str | None:
    """Which DelDOT layer a record is from, by its fields: `speed` or `lanes`."""
    if "VALUE_TEXT" in properties and "SPEED_LIMIT" in properties:
        return "speed"
    if "THRU_LANES" in properties:
        return "lanes"
    return None


def _through_lanes(value: object) -> int | None:
    count = _int(value)
    return count if count and 0 < count <= STATE_MAX_THROUGH_LANES else None


def deldot_route_direction(road: str | None) -> tuple[str, str] | None:
    match = DELDOT_ROAD.match((road or "").strip())
    return (match[1], match[2]) if match else None


class DeldotCarriageways(Carriageways):
    """`Carriageways` of DelDOT's lane layer: most divided roads are recorded forward and
    reverse (US 13's `NC-00001-F` and `-R`, two lanes each), a few forward only."""

    OPPOSITE = {"F": "R", "R": "F"}

    def route_direction(self, properties: Mapping) -> tuple[str, str] | None:
        return deldot_route_direction(properties.get("ROAD"))

    def divided_with_lanes(self, properties: Mapping) -> bool:
        status = (properties.get("DIVIDED_STATUS") or "").strip().upper()
        return status == DELDOT_DIVIDED and _through_lanes(properties.get("THRU_LANES")) is not None


def parse_deldot(properties: Mapping, other_recorded: bool = False) -> RoadFacts | None:
    """One record of a DelDOT FirstMap road layer as `RoadFacts`.

    * Speed (`DE_Roadways_Main` 15): `SPEED_LIMIT` where `VALUE_TEXT` says it is posted or
      set by resolution (`DELDOT_POSTED_SOURCES`), on an active road.
    * Lanes (`DE_Roadways_Main` 20): `THRU_LANES`, read as VDOT's are: a two-way record's
      count is both directions together; a divided record's is one carriageway's where the
      other direction is recorded beside it (`DeldotCarriageways`), both ways otherwise; a
      one-way record's is left to OSM. And the surface (`SURFACE_TYPE`).

    The block key is the road's inventory id. None for a record with nothing the
    classifier reads.
    """
    layer = deldot_layer(properties)
    if layer == "speed":
        source = (properties.get("VALUE_TEXT") or "").strip().upper()
        status = (properties.get("ROAD_STATUS") or "Active").strip().upper()
        if source not in DELDOT_POSTED_SOURCES or not status.startswith("ACTIVE"):
            return None
        speed = _posted(properties.get("SPEED_LIMIT"))
        if speed is None:
            return None
        return RoadFacts(
            agency=DELDOT_AGENCY,
            speed_mph={"posted": speed},
            block_key=(properties.get("MAINT_RD") or "").strip() or None,
        )
    if layer == "lanes":
        count = _through_lanes(properties.get("THRU_LANES"))
        status = (properties.get("DIVIDED_STATUS") or "").strip().upper()
        lanes: dict[str, int] = {}
        if count is not None and status in (DELDOT_DIVIDED, DELDOT_TWO_WAY):
            if status == DELDOT_DIVIDED and other_recorded:
                lanes = {"total": count * 2}
            else:
                lanes = {"total": count + count % 2, "composite": count}
        surface = DELDOT_SURFACES.get((properties.get("SURFACE_TYPE") or "").strip().upper())
        if not lanes and surface is None:
            return None
        return RoadFacts(
            agency=DELDOT_AGENCY,
            lanes=lanes,
            surface=surface,
            block_key=(properties.get("ROAD") or "").strip() or None,
        )
    return None


def deldot_count(properties: Mapping) -> tuple[int, int | None] | None:
    """A DelDOT traffic count record's daily count both ways (`CURRENT_AADT`: "For a
    Divided Section, AADT represents the total for both directions combined") and the year
    of the count it is grown from (`YEAR_LAST_COUNTED`, else `CURRENT_YEAR`). None without
    a count."""
    count = _int(properties.get("CURRENT_AADT"))
    if not count or count <= 0:
        return None
    year = _int(properties.get("YEAR_LAST_COUNTED")) or _int(properties.get("CURRENT_YEAR"))
    return count, year


# -- WVDOH (West Virginia) -------------------------------------------------------------
#
# The `Publication_LRS` layers keep each event's history: a record with `RH_TO_DATE` set
# has been replaced, and one whose `LocError` is not "NO ERROR" could not be placed.

# `SURFACE_TYPE` codes (the layer's own domain) as an OSM surface; 11 (other) says nothing.
WVDOH_SURFACES = {
    1.1: "dirt",  # unimproved
    1.2: "dirt",
    1.3: "gravel",
    2.1: "asphalt",
    2.2: "chipseal",
    3.0: "concrete",
    4.0: "concrete",
    5.0: "concrete",
    6.0: "asphalt",
    7.0: "asphalt",
    8.0: "asphalt",
    9.0: "concrete",
    10.0: "concrete",
    99.0: "dirt",  # primitive
}
# A `ROUTE_ID` ending in a direction is one carriageway of a divided road or one street of
# a one-way pair; one ending in `00` is the whole road. Both directions' records repeat the
# road's own figures: the lanes are the road's total (every interstate's NB and SB records
# say 4 where I-79 is two lanes each way, 6 through Charleston), and the counts are the
# road's both ways (I-64's EB and WB records near Charleston carry 93,500 and 75,900, the
# 2025 and 2020 counts of the one road), so neither is doubled.
WVDOH_CARRIAGEWAY = re.compile(r"^(.{11})(NB|SB|EB|WB)$")


def wvdoh_current(properties: Mapping) -> bool:
    """Whether a WVDOH record is in force and placed: no `RH_TO_DATE`, no `LocError`."""
    if properties.get("RH_TO_DATE") not in (None, ""):
        return False
    error = (properties.get("LocError") or "NO ERROR").strip().upper()
    return error == "NO ERROR"


def wvdoh_carriageway(properties: Mapping) -> tuple[str, str] | None:
    """(route, direction N/S/E/W) of a WVDOH record that is one carriageway; None for a
    record of the whole road."""
    match = WVDOH_CARRIAGEWAY.match((properties.get("ROUTE_ID") or "").strip())
    return (match[1], match[2][0]) if match else None


def wvdoh_layer(properties: Mapping) -> str | None:
    """Which WVDOH layer a record is from, by its fields: `speed`, `lanes` or `surface`."""
    if "SPEED_LIMIT_MPH" in properties:
        return "speed"
    if "NUM_THROUGH_LANES" in properties:
        return "lanes"
    if "SURFACE_TYPE" in properties:
        return "surface"
    return None


def parse_wvdoh(properties: Mapping) -> RoadFacts | None:
    """One record of a WVDOH `Publication_LRS` layer as `RoadFacts`.

    * Speed limit (63): `SPEED_LIMIT_MPH`.
    * Through lanes (74): `NUM_THROUGH_LANES`, both directions together, on a carriageway's
      record (`wvdoh_carriageway`) as on the whole road's: each direction's record repeats
      the road's total. An odd total reads up to the next even one, the count as recorded
      kept as `composite`, as VDOT's undivided roads are.
    * Surface type (70): `SURFACE_TYPE` (`WVDOH_SURFACES`).

    A replaced or unplaced record (`wvdoh_current`) is left out. The block key is the
    route id. None for a record with nothing the classifier reads.
    """
    if not wvdoh_current(properties):
        return None
    layer = wvdoh_layer(properties)
    key = (properties.get("ROUTE_ID") or "").strip() or None
    if layer == "speed":
        speed = _posted(properties.get("SPEED_LIMIT_MPH"))
        if speed is None:
            return None
        return RoadFacts(agency=WVDOH_AGENCY, speed_mph={"posted": speed}, block_key=key)
    if layer == "lanes":
        count = _through_lanes(properties.get("NUM_THROUGH_LANES"))
        if count is None:
            return None
        lanes = {"total": count + count % 2, "composite": count}
        return RoadFacts(agency=WVDOH_AGENCY, lanes=lanes, block_key=key)
    if layer == "surface":
        surface = WVDOH_SURFACES.get(_float(properties.get("SURFACE_TYPE")))
        if surface is None:
            return None
        return RoadFacts(agency=WVDOH_AGENCY, surface=surface, block_key=key)
    return None


def wvdoh_placeholder_count(properties: Mapping) -> bool:
    """Whether a WVDOH AADT record is a county's stand-in rather than a count: dated 2021,
    `REAL_ESTIMATE` an empty string (null on the counted records) and no `PREVIOUS_AADT`.
    1,765 such records in the 2026-12-22 fetch, nearly all county routes, carry one figure
    per county (all 92 in Harrison say 2,600, all 88 in Kanawha 4,200, all 161 in Preston
    550) or 10 and 20, whatever the road."""
    return (
        str(properties.get("AADT_YEAR") or "").strip() == "2021"
        and properties.get("REAL_ESTIMATE") == ""
        and properties.get("PREVIOUS_AADT") in (None, "")
    )


def wvdoh_count(
    properties: Mapping, opposite: tuple[int, int | None] | None = None
) -> tuple[int, int | None] | None:
    """A WVDOH AADT record's daily count both ways and its year (`AADT`, `AADT_YEAR`). A
    carriageway's record (`wvdoh_carriageway`) holds the road's count both ways, as the
    whole road's does: US 119's NB and SB records over one stretch carry 1,600 (2025) and
    1,000 (2020). `opposite` is the other direction's record beside it (its count and
    year); where that is newer, this one is an older count of the same road and takes the
    newer count and year, its own line kept: Logan County's US 119 SB record of 98,000
    (2020, a slip for about 9,800) lies under NB's 9,600 to 10,600 of 2025. None without a
    count, for a county's stand-in (`wvdoh_placeholder_count`), or for a replaced or
    unplaced record."""
    if not wvdoh_current(properties) or wvdoh_placeholder_count(properties):
        return None
    count = _int(properties.get("AADT"))
    if not count or count <= 0:
        return None
    year = _int(properties.get("AADT_YEAR"))
    if (
        opposite is not None
        and opposite[1] is not None
        and wvdoh_carriageway(properties)
        and (year is None or opposite[1] > year)
    ):
        return int(opposite[0]), int(opposite[1])
    return count, year


def _feature_lines(geometry: Mapping | None) -> Iterator[list]:
    if not geometry:
        return
    if geometry.get("type") == "LineString":
        yield geometry["coordinates"]
    elif geometry.get("type") == "MultiLineString":
        yield from geometry["coordinates"]


def iter_features(path: str | Path, chunk_bytes: int = 1 << 22) -> Iterator[dict]:
    """The features of a GeoJSON FeatureCollection one at a time.

    The Baltimore centerline is 152 MB of mostly-empty attribute columns, and
    `json.load` of it costs more memory than the build host has to spare, so
    this decodes one feature at a time from a sliding buffer.
    """
    decoder = json.JSONDecoder()
    buffer = ""
    started = False
    opener = gzip.open if Path(path).suffix == ".gz" else open
    with opener(path, "rt", encoding="utf-8") as handle:
        while True:
            data = handle.read(chunk_bytes)
            buffer += data
            if not started:
                at = buffer.find('"features"')
                at = buffer.find("[", at) if at >= 0 else -1
                if at < 0:
                    if not data:
                        return
                    continue
                buffer = buffer[at + 1 :]
                started = True
            at = 0
            while True:
                while at < len(buffer) and buffer[at] in " \n\r\t,":
                    at += 1
                try:
                    feature, at = decoder.raw_decode(buffer, at)
                except ValueError:
                    break  # the feature continues in the next chunk
                yield feature
            buffer = buffer[at:]
            if not data:
                return


# -- names -------------------------------------------------------------------------

_SUFFIXES = {
    "st": "street",
    "ave": "avenue",
    "av": "avenue",
    "rd": "road",
    "blvd": "boulevard",
    "dr": "drive",
    "pl": "place",
    "ct": "court",
    "ln": "lane",
    "pkwy": "parkway",
    "hwy": "highway",
    "ter": "terrace",
    "terr": "terrace",
    # MDOT SHA's "ST AGNES LA".
    "la": "lane",
    "cir": "circle",
    "fwy": "freeway",
    "sq": "square",
    "pk": "pike",
    "tpke": "turnpike",
    "xing": "crossing",
    # DC's "FRANCIS SCOTT KEY BRG NW" is OSM's "Francis Scott Key Bridge".
    "brg": "bridge",
    # Not street types, but the same kind of abbreviation: Martin Luther King Jr
    # Avenue is "Junior" to OSM.
    "jr": "junior",
    "sr": "senior",
}
# Other words agencies shorten. Not street types, so kept out of `_SUFFIXES`, whose keys
# also decide when a compass word is a street's own name. MDOT SHA writes "MT AETNA RD",
# "BALTO ANNAPOLIS BLVD" and "GOV RITCHIE HWY" where OSM writes the words out.
_ABBREVIATED_WORDS = {
    "mt": "mount",
    "ft": "fort",
    "balto": "baltimore",
    "gov": "governor",
}
_DIRECTION_WORDS = {
    "n": "north",
    "s": "south",
    "e": "east",
    "w": "west",
    "nw": "northwest",
    "ne": "northeast",
    "sw": "southwest",
    "se": "southeast",
}
_GENERIC = (
    frozenset(_SUFFIXES.values())
    | frozenset(_DIRECTION_WORDS.values())
    | {"way", "bend", "pike", "turnpike"}
)
# The words that end a street name as its type ("Street", "AVE"). A compass word
# just before one is the street's own name, not a quadrant: "E Street", "N ST
# NW", "W Place", Baltimore's "North Avenue".
_STREET_TYPES = (frozenset(_SUFFIXES) | frozenset(_SUFFIXES.values()) | {"way", "bend"}) - {
    "jr",
    "sr",
    "junior",
    "senior",
}


def _singular(word: str) -> str:
    """A plural street word made singular, so "East Meadow Court" and "EAST
    MEADOWS CT" are one street (review r1). Both names pass through it, so a
    name that only looks plural ("Adams") changes the same way on both sides."""
    if len(word) > 3 and word.endswith("s") and not word.endswith("ss"):
        return word[:-1]
    return word


@functools.lru_cache(maxsize=65536)
def name_tokens(name: str | None) -> frozenset[str]:
    """The words of a street name that identify it: abbreviations expanded,
    punctuation dropped, plurals made singular, and the street type and the
    quadrant left out, because OSM writes "4th Street Northeast" where the
    agency writes "4TH ST NE" and either may omit the quadrant.

    A compass word directly followed by the street type is the street's name and
    is kept, so "E Street" and "N Street" are different streets (review r1: they
    had no identifying word at all, so neither agreed nor disagreed)."""
    return frozenset(_name_words(name))


@functools.lru_cache(maxsize=65536)
def _name_words(name: str | None) -> tuple[str, ...]:
    """`name_tokens`' words in the order the name gives them."""
    if not name:
        return ()
    words = re.findall(r"[a-z0-9]+", name.lower().replace("&", " and "))
    kept = []
    for number, word in enumerate(words):
        word = _ABBREVIATED_WORDS.get(word, word)
        expanded = _SUFFIXES.get(word, _DIRECTION_WORDS.get(word, word))
        following = words[number + 1] if number + 1 < len(words) else None
        if word in _DIRECTION_WORDS or word in _DIRECTION_WORDS.values():
            if following in _STREET_TYPES:
                kept.append(expanded)
            continue
        if expanded not in _GENERIC:
            kept.append(_singular(expanded))
    return tuple(kept)


def names_agree(a: str | None, b: str | None) -> bool | None:
    """Whether two street names are the same street; None when either has no name.

    The identifying words of one are all in the other, so "Connecticut Avenue
    Northwest" agrees with "CONNECTICUT AVE NW" and with "Connecticut Avenue",
    and "K Street" does not agree with "L Street".
    """
    left, right = name_tokens(a), name_tokens(b)
    if not left or not right:
        return None
    if left <= right or right <= left:
        return True
    # One street written with its words run together or split: OSM's "Highfalcon Road"
    # is MDOT SHA's "HIGH FALCON RD", "Spring Hill-Newtown Road" its "SPRINGHILL NEWTOWN RD".
    return "".join(_name_words(a)) == "".join(_name_words(b))


def same_street_types(a: str | None, b: str | None) -> bool:
    """Whether two names with no identifying word (`name_tokens`), so that `names_agree`
    cannot tell, are the same words: OSM's "Street Road" and PennDOT's "STREET RD"."""
    if name_tokens(a) or name_tokens(b):
        return False

    def words(name: str | None) -> list[str]:
        found = re.findall(r"[a-z0-9]+", (name or "").lower())
        return [_SUFFIXES.get(word, _DIRECTION_WORDS.get(word, word)) for word in found]

    return bool(words(a)) and words(a) == words(b)


# -- aggregating the blocks a way lies along ---------------------------------------


@dataclass(frozen=True)
class WayFacts:
    """What the blocks along one OSM way say, taken together.

    Always the more stressful reading where blocks differ: the one tier a way
    carries is scored on its worst stretch, so the highest speed, the most lanes
    and the weakest facility describe it, and the value is never one no block
    has. A state's whole-road lane counts are the exception (`_typical_lanes`).
    """

    agency: str
    blocks: tuple[str, ...]
    # Whether the way runs with each block's line (`BlockShare.along`), in the
    # order of `blocks`; None where unknown.
    alongs: tuple[bool | None, ...] = ()
    speed_mph: int | None = None
    # The posted speed of the blocks whose speed the owner withholds
    # (`withheld_blocks`, OWNER-DECISIONS 197), for the report; never applied.
    speed_withheld_mph: int | None = None
    speed_by_direction: dict[str, int] = field(default_factory=dict)
    # Who reported the speed, where it is only reported (`REPORTED`).
    speed_reported_by: str | None = None
    # The busiest direction's through lanes on any block, direction unknown.
    lanes_per_direction: int | None = None
    lanes_by_direction: dict[str, int] = field(default_factory=dict)
    # The lanes are the federal file's only (HPMS), so they fill a gap in OSM's.
    lanes_reported: bool = False
    # Through lanes in the way's own digitising direction and against it, where
    # the matcher knows which way the way runs along each block; None where it
    # does not or a block records no lanes for that direction.
    lanes_forward: int | None = None
    lanes_backward: int | None = None
    # True when every block that says so is one-way, False when any is two-way.
    one_way: bool | None = None
    # True when every block that says so is two-way (and one does): a way that
    # runs on from a two-way block onto a one-way one is not "two-way" enough to
    # undo OSM's one-way tag (OWNER-DECISIONS 190, row C4).
    two_way_throughout: bool = False
    # On an agency one-way, whether its traffic runs the way's digitising
    # direction (True) or against it (False); None where unknown or mixed.
    oneway_forward: bool | None = None
    # Whether the owner gave the direction of every one of the way's blocks
    # (`withheld_blocks`' `direction`), which then also overrides an OSM one-way
    # running the other way (`overlay`).
    owner_direction: bool = False
    bike: dict[str, int] = field(default_factory=dict)
    # The weakest facility rank in the way's own direction and against it, and
    # whether those are known (every block's direction along the way is).
    bike_forward: int = BIKE_NONE
    bike_backward: int = BIKE_NONE
    # The strongest in each, where any block records one: a direction whose
    # weakest is none and strongest is not is one some block records a lane in
    # and another does not, and OSM's lane there is kept (`overlay`).
    bike_forward_most: int = BIKE_NONE
    bike_backward_most: int = BIKE_NONE
    direction_known: bool = False
    # Whether any block along the way records a bike facility in any direction.
    # The District's record of no facility overrides an OSM lane (OWNER-DECISIONS
    # 190) only where none of the way's blocks records one: a lane one block has
    # and the next lacks is not erased by the worst-block reading (review r2).
    bike_recorded: bool = False
    contraflow: bool = False
    bike_width_ft: float | None = None
    parking_lanes: int | None = None
    parking_width_ft: float | None = None
    # Whether every painted lane on the way runs beside a parking lane by the
    # agency's own record (DC's `BIKELANE_PARKINGLANE_ADJACENT`).
    lane_beside_parking: bool = False
    # The count most of the way carries (`_typical_block`), not the busiest block's.
    aadt: int | None = None
    aadt_year: int | None = None
    # The narrowest paved shoulder on any block on each side of the way (its own left and
    # right), feet, and the least paved surface: the worst stretch, as for the speed and
    # lanes. Each fills only what OSM leaves unsaid.
    shoulder_left_ft: float | None = None
    shoulder_right_ft: float | None = None
    surface: str | None = None
    names_agree: bool | None = None
    # The bike lane a layer that only fills OSM's silence records (`BIKE_FILL_AGENCIES`),
    # in the way's own direction and against it.
    bike_fill_forward: int = BIKE_NONE
    bike_fill_backward: int = BIKE_NONE
    # Each block's own record, in the order of `blocks`: the Mass Ride width reads
    # the blocks one by one (`massflow.usable_width_m`, OWNER-DECISIONS 404), not
    # this aggregate. Not part of the facts' identity.
    block_facts: tuple[RoadFacts, ...] = field(default=(), compare=False, repr=False)

    @property
    def parking_reach_m(self) -> float | None:
        """The parking lane's width, in metres, to add to a painted lane's for
        Furth's reach beside parking: only where the agency records the lane as
        beside a parking lane and gives the parking lane's width. None
        otherwise, and the lane is measured on its own, the narrower reading."""
        if not self.lane_beside_parking or not self.parking_width_ft:
            return None
        return self.parking_width_ft * METRES_PER_FOOT


def counted_reversible(
    facts: RoadFacts,
    verified: frozenset[str] | None = None,
    ended: frozenset[str] | None = None,
) -> int:
    """The block's reversible lanes that count (OWNER-DECISIONS 405, 408): zero unless
    its BLOCKKEY is in `verified`, and zero on a street in `ended` even then (by
    default the module's `VERIFIED_REVERSIBLE_BLOCKS` and `ENDED_REVERSIBLE_STREETS`)."""
    verified = VERIFIED_REVERSIBLE_BLOCKS if verified is None else verified
    ended = ENDED_REVERSIBLE_STREETS if ended is None else ended
    count = facts.lanes.get("reversible", 0)
    if not count or (facts.name or "").strip().upper() in ended:
        return 0
    return count if facts.block_key in verified else 0


def classifier_reversible(facts: RoadFacts, ended: frozenset[str] | None = None) -> int:
    """The reversible lanes the LTS classifier and the crossing stress count, in each
    direction (OWNER-DECISIONS 425): all of them, except on a street in `ended` (by
    default `ENDED_REVERSIBLE_STREETS`: Connecticut Ave NW, which follows 412). Not the
    Mass Ride width's rule, which is `counted_reversible`."""
    ended = ENDED_REVERSIBLE_STREETS if ended is None else ended
    count = facts.lanes.get("reversible", 0)
    if not count or (facts.name or "").strip().upper() in ended:
        return 0
    return count


# A turn bay counted as a through lane (the owner, 2026-11-13, of K Street NE 6th-8th: "It's one
# lane each way with the occasional turning lane"). DC's Roadway Block leaves its turn-lane fields
# blank on every block, so a block approaching a junction with a turn bay records it as a second
# lane that way: one lane one way and two the other on a two-way block (K Street NE's 700 block,
# where OSM maps the second lane as `turn:lanes:forward=left|through;right`). Such a block reads
# one lane each way - but only where the OSM way it is read for maps a turn-only lane in the
# direction of the block's two (`osm_turn_directions`), or a short way of its name OSM split off
# at either end does (`split_bay_directions`): the evidence that the extra lane is a bay. A centre
# turn lane (`turn:lanes:both_ways`) is not one. Without it the block's one and
# two stand: the 2026-12 look at Calvert St NW found the rule reading 469 DC blocks as one lane
# each way, the mid-span Calvert bridge among them (2 lanes westbound, 1 eastbound in DDOT's
# record and OSM's). A two-way block of two lanes or more each way, or one with reversible
# lanes, is read as it stands. Our reading of his words, not measured.
TURN_ONLY = frozenset(
    {"left", "right", "slight_left", "slight_right", "sharp_left", "sharp_right", "reverse"}
)


# The OSM ways a turn bay may be split off as (`osm_turn_directions`' `joined`): a way of the same
# name joined end to end with the matched way and no longer than this. Our default, not measured.
SPLIT_BAY_MAX_M = 150.0


def _turn_only(value: str) -> bool:
    """Whether a `turn:lanes*` value marks any lane for turning alone (`left`,
    `right;slight_right`; not `through;left`, `none` or blank)."""
    for lane in str(value).split("|"):
        parts = {part.strip() for part in lane.split(";")} - {""}
        if parts and parts <= TURN_ONLY:
            return True
    return False


def osm_turn_directions(tags: Mapping[str, str]) -> frozenset[str]:
    """The directions of the way, "forward" and "backward" (its digitising direction and
    against it), in which OSM maps a turn-only lane (`_turn_only`).

    `turn:lanes:forward` and `turn:lanes:backward` say which. `turn:lanes:both_ways` is the
    shared centre turn lane, no bay in either direction, and is not read. A plain `turn:lanes`
    is the direction of travel on a one-way (`oneway=-1`: backward); on a way OSM has two-way
    the lane-tagging conventions give it no direction (they ask for `:forward` and
    `:backward` there), so it is not read either: no direction is assumed (the PR #1730
    review)."""
    found: set[str] = set()
    for key, value in tags.items():
        if key in ("turn:lanes:forward", "turn:lanes:backward"):
            if _turn_only(value):
                found.add(key.rsplit(":", 1)[1])
        elif key == "turn:lanes":
            forward = osm_forward(tags)
            if forward is not None and _turn_only(value):
                found.add("forward" if forward else "backward")
    return frozenset(found)


def osm_turn_lane(tags: Mapping[str, str]) -> bool:
    """Whether OSM maps a turn-only lane on the way in either direction
    (`osm_turn_directions`)."""
    return bool(osm_turn_directions(tags))


def split_bay_directions(
    node_ids: Sequence[int],
    name: str | None,
    joined: Iterable[tuple[Mapping[str, str], Sequence[int], float]],
) -> frozenset[str]:
    """The directions of a way, as `osm_turn_directions` gives them, in which a way OSM split
    off it maps a turn-only lane: a way of the same `name` no longer than `SPLIT_BAY_MAX_M`
    that starts or ends at either end of `node_ids`. `joined` is the candidate ways' (tags,
    node ids, length in metres). A joined way that runs on in the same direction (it starts
    where this way ends, or ends where it starts) keeps its forward; one that meets it head
    to head or tail to tail has it reversed. A way with no name takes none."""
    if not name or len(node_ids) < 2:
        return frozenset()
    first, last = node_ids[0], node_ids[-1]
    found: set[str] = set()
    for tags, nodes, length_m in joined:
        if len(nodes) < 2 or tags.get("name") != name or length_m > SPLIT_BAY_MAX_M:
            continue
        if (nodes[0], nodes[-1]) in ((first, last), (last, first)):
            continue
        if nodes[0] == last or nodes[-1] == first:
            same = True
        elif nodes[0] == first or nodes[-1] == last:
            same = False
        else:
            continue
        for direction in osm_turn_directions(tags):
            if same:
                found.add(direction)
            else:
                found.add("backward" if direction == "forward" else "forward")
    return frozenset(found)


def turn_bay_block(
    facts: RoadFacts, turn_directions: Collection[str] = (), along: bool | None = None
) -> bool:
    """A two-way block whose lanes are one one way and two the other, where OSM maps a
    turn-only lane in the direction of the two (the note above). `turn_directions` is the
    way's (`osm_turn_directions`) and `along` whether the way runs with the block's
    digitising direction (`_labels`); with it unknown no bay is read."""
    lanes = facts.lanes
    labels = _labels(along)
    if not turn_directions or labels is None or facts.way == "one" or lanes.get("reversible"):
        return False
    if sorted((lanes.get("ib", 0), lanes.get("ob", 0))) != [1, 2]:
        return False
    wider = "ib" if lanes.get("ib", 0) == 2 else "ob"
    direction = "forward" if wider == labels[0] else "backward"
    return direction in turn_directions


def lanes_per_direction(facts: RoadFacts, turn_bay: bool = False) -> int | None:
    """The through lanes a rider meets in one direction on a block, at the
    busiest time: the more of its two directions' lanes, plus the lanes that
    reverse (`classifier_reversible`, OWNER-DECISIONS 425: counted in each
    direction, so one each way and two reversible is three; Connecticut Avenue's
    count as none, 405, 408, its lanes set by 412's override). The shared
    centre turn lane is not a through lane. A block that gives only a total is
    half of it on a two-way street and all of it on a one-way. `turn_bay` is
    `turn_bay_block`'s reading of the block: one lane each way."""
    lanes = facts.lanes
    if not lanes:
        return None
    if turn_bay:
        return 1
    directional = [count for label, count in lanes.items() if label in ("ib", "ob", "from", "to")]
    if directional and max(directional) > 0:
        return max(directional) + classifier_reversible(facts)
    if classifier_reversible(facts):
        return classifier_reversible(facts)
    total = lanes.get("total")
    if not total:
        return None
    return total if facts.way == "one" else max(1, total // 2)


def composite_lanes(facts: WayFacts) -> int | None:
    """The through lanes of the whole road where every block of the way records
    only a count of both directions together (FDOT's `C`, VDOT's undivided record:
    `composite`), as recorded; None where any block records lanes by direction or by
    carriageway. A block with no lanes (a speed layer's) does not count. On a way OSM
    maps one-way with no opposite carriageway beside it, the way is the whole road and
    this is its lanes."""
    counts = [
        f.lanes.get("composite")
        for f in facts.block_facts
        if f.lanes and (f.agency == HPMS_AGENCY) == facts.lanes_reported
    ]
    if not counts or not all(counts):
        return None
    return max(counts)


def _labels(along: bool | None) -> tuple[str, str] | None:
    """The block's direction labels for the way's (forward, backward): DC's `OB`
    is the line's digitising direction, so a way running with the line goes
    outbound."""
    if along is None:
        return None
    return ("ob", "ib") if along else ("ib", "ob")


def _directional_lanes(facts: RoadFacts, label: str, turn_bay: bool = False) -> int | None:
    """Through lanes one direction of a block has at its busiest: its own lanes
    plus the reversible ones, counted in each direction (`classifier_reversible`,
    OWNER-DECISIONS 425). None where the block records none that way."""
    count = facts.lanes.get(label)
    if not count:
        return None
    if turn_bay:
        return 1
    return count + classifier_reversible(facts)


def _block_bike(
    facts: RoadFacts, along: bool | None, osm_forward: bool | None = None
) -> tuple[int, int] | None:
    """One block's facility rank in the way's (forward, backward) directions, or
    None where the way's direction along the block is unknown.

    On a one-way block without DC's contraflow flag the direction label is not
    trusted (review r2, the module docstring): its lane - whichever label it
    carries - is the lane running with the block's traffic, and nothing runs
    against it. Only a flagged block keeps a lane against its traffic, which is
    then a contraflow lane (`_facility_tags`).

    A flagged one-way block whose traffic direction DC does not record
    (`oneway_with` None) has nothing to read its lone lane's label against, and
    the flag says the lane runs against the traffic: it is put against the
    way's own OSM one-way direction (`osm_forward`, True where OSM's traffic
    runs the way's digitising direction). Review r3: on Argonne Place,
    Champlain Street, T Street and 8th Street NW the label put it with the
    traffic, and OSM's contraflow lane became a with-flow lane that is not
    there."""
    labels = _labels(along)
    if labels is None:
        return None
    ahead = facts.bike.get(labels[0], BIKE_NONE)
    behind = facts.bike.get(labels[1], BIKE_NONE)
    if facts.way == "one" and facts.oneway_with is not None and not facts.contraflow:
        traffic_forward = facts.oneway_with == along
        with_flow, against = (ahead, behind) if traffic_forward else (behind, ahead)
        rank = with_flow or against
        return (rank, BIKE_NONE) if traffic_forward else (BIKE_NONE, rank)
    if (
        facts.way == "one"
        and facts.contraflow
        and facts.oneway_with is None
        and osm_forward is not None
        and (ahead == BIKE_NONE) != (behind == BIKE_NONE)
    ):
        rank = ahead or behind
        return (BIKE_NONE, rank) if osm_forward else (rank, BIKE_NONE)
    return ahead, behind


def _bike_fill(
    facts: Sequence[RoadFacts], alongs: Sequence[bool | None], shares: Sequence[float]
) -> tuple[int, int]:
    """(forward, backward): the weakest lane the filling layers record, in a direction where
    their lanes cover nearly all of the way (`BIKE_FILL_MIN_COVERAGE`). Blocks with no lane
    are skipped: speeds and lane counts come as blocks of their own."""
    found: tuple[list, list] = ([], [])
    for f, along, share in zip(facts, alongs, shares, strict=True):
        labels = _labels(along)
        if f.agency not in BIKE_FILL_AGENCIES or labels is None:
            continue
        for label, lanes in zip(labels, found, strict=True):
            if rank := f.bike.get(label, BIKE_NONE):
                lanes.append((rank, share))
    ahead, behind = (
        min(rank for rank, _share in lanes)
        if sum(share for _rank, share in lanes) >= BIKE_FILL_MIN_COVERAGE
        else BIKE_NONE
        for lanes in found
    )
    return ahead, behind


def _owner_direction(facts: RoadFacts, direction: str | None) -> RoadFacts:
    """The block's facts with the owner's direction (OWNER_DIRECTIONS) in place of
    the agency's; unchanged where the owner gives none."""
    if direction is None:
        return facts
    lanes = dict(facts.lanes)
    if direction != "BD" and ("ib" in lanes or "ob" in lanes):
        # A two-way record's lane each way is one lane the traffic now has, not
        # two (the Mass Ride's width adds a one-way block's `ib` and `ob`).
        own, other = ("ob", "ib") if direction == "OB" else ("ib", "ob")
        lanes[own] = max(lanes.get(own, 0), lanes.pop(other, 0))
    return replace(
        facts,
        way="both" if direction == "BD" else "one",
        oneway_with={"OB": True, "IB": False}.get(direction),
        lanes=lanes,
    )


def _typical_block(counted: list[tuple[RoadFacts, float]]) -> RoadFacts | None:
    """Of the counted blocks a way lies along, the one whose count is the median weighted by
    how much of the way each covers, the lower one at a tie: the count most of the way
    carries, as the count-line pass takes it (`pipeline.conflation._typical_count`). The
    busiest block's count was taken until the 2026-12 look at the District's counts, which
    lent a junction block's count to the whole way."""
    if not counted:
        return None
    ranked = sorted(counted, key=lambda item: item[0].aadt)
    total = sum(max(weight, 0.0) for _f, weight in ranked)
    running = 0.0
    for block, weight in ranked:
        running += max(weight, 0.0)
        if 2 * running >= total:
            return block
    return ranked[-1][0]


# How much of a way must have a whole-road lane count, or a wider one, for it to describe the way.
# Our default, unmeasured: low, so a real four-lane stretch is not read as two lanes.
LANES_SHARE = 0.25


def _typical_lanes(
    facts: list[RoadFacts], shares: Sequence[float], osm_lanes: int | None = None
) -> list[RoadFacts]:
    """The blocks with the lanes left out of each whole-road count (`composite`) that less than
    LANES_SHARE of the way is as wide as, unless OSM's own `lanes` are as many. A state cuts its
    road where the lanes change and OSM often does not, so one short block of a passing lane lent
    its lanes to miles of two-lane road (PA 66, 2026-12-28: 3,056 ft [931 m] of three lanes in
    7.8 mi [12.5 km]). Counts by direction
    or by carriageway are left as they are."""
    counted = sorted(
        ((f.lanes["composite"], w) for f, w in zip(facts, shares, strict=True)
         if f.lanes.get("composite")),
        reverse=True,
    )  # fmt: skip
    total = sum(max(w, 0.0) for _count, w in counted)
    running, typical = 0.0, None
    for count, weight in counted:
        running += max(weight, 0.0)
        if running >= LANES_SHARE * total:
            typical = max(count, osm_lanes or 0)
            break
    if typical is None:
        return facts
    return [replace(f, lanes={}) if f.lanes.get("composite", 0) > typical else f for f in facts]


def aggregate(
    blocks: list[tuple[str, RoadFacts]] | list[tuple[str, RoadFacts, bool | None]],
    names: bool | None = None,
    *,
    osm_forward: bool | None = None,
    withheld: Mapping[str, Collection[str]] | None = None,
    directions: Mapping[str, str] | None = None,
    turn_directions: Collection[str] = (),
    shares: Sequence[float] | None = None,
    osm_lanes: int | None = None,
) -> WayFacts:
    """`WayFacts` for a way from the (block id, facts[, along]) lying along it.

    `along` is whether the way runs with the block's digitising direction
    (`pipeline.conflation.BlockShare.along`); without it the directions are
    unknown and the way takes the busier one in both. `osm_forward` is the
    way's OSM one-way direction (`_block_bike`), None where OSM has it two-way.
    `withheld` is the facts the owner withholds per block (`withheld_blocks`):
    a withheld speed is left out of `speed_mph` and kept as
    `speed_withheld_mph`, for the report. `directions` is the owner's direction
    per block (`resolve_withheld`), read in place of the block's own.
    `turn_directions` is the directions of the way OSM maps a turn-only lane in
    (`osm_turn_directions`, `split_bay_directions`), read by `turn_bay_block`.
    `shares` is how much of the way each block covers (`BlockShare.share`), the weights of
    the blocks' count (`_typical_block`) and of a state's whole-road lanes (`_typical_lanes`);
    equal where not given, but with none given the most lanes stand. `osm_lanes` is OSM's `lanes`.
    """
    if not blocks:
        raise ValueError("a way with no blocks has no facts")
    corrected = directions or {}
    facts = [_owner_direction(entry[1], corrected.get(entry[0])) for entry in blocks]
    alongs = [entry[2] if len(entry) > 2 else None for entry in blocks]
    direction_known = all(along is not None for along in alongs)

    held = withheld or {}
    speeds: dict[str, int] = {}
    withheld_speeds: list[int] = []
    for entry, f in zip(blocks, facts, strict=True):
        if "speed" in held.get(entry[0], ()):
            withheld_speeds.extend(f.speed_mph.values())
            continue
        for label, mph in f.speed_mph.items():
            speeds[label] = max(speeds.get(label, 0), mph)

    # A reported speed speaks only where nothing posted does.
    posted = {label: mph for label, mph in speeds.items() if label != REPORTED} or speeds

    # So do the federal file's lanes, only where no agency's own record has any.
    reported = [f for f in facts if f.agency == HPMS_AGENCY]
    lanes_reported = bool(reported) and not any(f.lanes for f in facts if f not in reported)
    if reported and not lanes_reported:
        facts = [replace(f, lanes={}) if f.agency == HPMS_AGENCY else f for f in facts]
    if shares is not None:
        facts = _typical_lanes(facts, shares, osm_lanes)

    lanes: dict[str, int] = {}
    for f in facts:
        for label, count in f.lanes.items():
            lanes[label] = max(lanes.get(label, 0), count)
    bays = [
        turn_bay_block(f, turn_directions, along) for f, along in zip(facts, alongs, strict=True)
    ]
    per_block = [lanes_per_direction(f, bay) for f, bay in zip(facts, bays, strict=True)]
    known = [count for count in per_block if count]
    per_direction = max(known) if known else None

    # Each direction of the way: the block's own count that way where the way's
    # direction along the block is known and the block splits its lanes by
    # direction. A direction the block records no lanes for has none from it -
    # the busier direction is not copied into it (review r2: New Jersey Avenue
    # NW, two-way in OSM on a one-way block, read four lanes each way). A block
    # that records only a total gives its per-direction reading both ways.
    forward: list[int] = []
    backward: list[int] = []
    for f, along, fallback, bay in zip(facts, alongs, per_block, bays, strict=True):
        labels = _labels(along)
        ahead = _directional_lanes(f, labels[0], bay) if labels else None
        behind = _directional_lanes(f, labels[1], bay) if labels else None
        if ahead or behind:
            if ahead:
                forward.append(ahead)
            if behind:
                backward.append(behind)
        elif fallback:
            forward.append(fallback)
            backward.append(fallback)

    ways = {f.way for f in facts if f.way}
    one_way = None if not ways else ways == {"one"}
    flows = {
        f.oneway_with == along
        for f, along in zip(facts, alongs, strict=True)
        if f.way == "one" and f.oneway_with is not None and along is not None
    }
    oneway_forward = next(iter(flows)) if one_way and len(flows) == 1 else None

    # The weakest facility in each direction across the blocks; a block with no
    # facility in a direction counts as none there.
    bike = {}
    for direction in DIRECTIONS:
        ranks = [f.bike.get(direction, BIKE_NONE) for f in facts]
        if min(ranks) > BIKE_NONE:
            bike[direction] = min(ranks)
    bike_forward = bike_backward = bike_forward_most = bike_backward_most = BIKE_NONE
    if direction_known:
        per_block_bike = [
            _block_bike(f, along, osm_forward) for f, along in zip(facts, alongs, strict=True)
        ]
        bike_forward = min(ranks[0] for ranks in per_block_bike if ranks is not None)
        bike_backward = min(ranks[1] for ranks in per_block_bike if ranks is not None)
        bike_forward_most = max(ranks[0] for ranks in per_block_bike if ranks is not None)
        bike_backward_most = max(ranks[1] for ranks in per_block_bike if ranks is not None)
    fill_forward, fill_backward = _bike_fill(facts, alongs, shares or [1.0] * len(facts))
    widths = [f.bike_width_ft for f in facts if f.bike_width_ft]
    parking = [f.parking_lanes for f in facts if f.parking_lanes is not None]
    # The narrowest parking lane, as the narrowest bike lane: the reach a rider
    # has on the way is the worst block's (review r1: the widest let one 9 ft
    # block lift a way whose other four blocks were 8 ft).
    parking_widths = [f.parking_width_ft for f in facts if f.parking_width_ft]
    painted = (BIKE_LANE, BIKE_BUFFERED)
    lane_beside_parking = any(rank in painted for f in facts for rank in f.bike.values()) and all(
        set(f.bike_beside_parking) >= {d for d, rank in f.bike.items() if rank in painted}
        for f in facts
    )

    weights = list(shares) if shares is not None else [1.0] * len(facts)
    counted = [(f, w) for f, w in zip(facts, weights, strict=True) if f.aadt and f.aadt > 0]
    typical = _typical_block(counted)
    # A block's sides are the way's where the way runs with its line, swapped where it
    # runs against it, and count on both where that is not known.
    shoulders: dict[str, list[float]] = {"left": [], "right": []}
    for f, along in zip(facts, alongs, strict=True):
        for side, width in f.shoulder_ft.items():
            if along is None:
                shoulders["left"].append(width)
                shoulders["right"].append(width)
            else:
                other = "right" if side == "left" else "left"
                shoulders[side if along else other].append(width)
    surfaces = sorted(
        {f.surface for f in facts if f.surface}, key=lambda s: (is_paved_surface(s), s)
    )

    return WayFacts(
        # One that only fills gaps names the way only where no other record lies along it.
        agency=next((f.agency for f in facts if f.agency not in GAP_AGENCIES), facts[0].agency),
        blocks=tuple(entry[0] for entry in blocks),
        alongs=tuple(alongs),
        speed_mph=max(posted.values()) if posted else None,
        speed_withheld_mph=max(withheld_speeds) if withheld_speeds else None,
        speed_by_direction=posted,
        speed_reported_by=next((f.agency for f in facts if REPORTED in f.speed_mph), None)
        if set(posted) == {REPORTED}
        else None,
        lanes_per_direction=per_direction,
        lanes_by_direction=lanes,
        lanes_reported=lanes_reported,
        lanes_forward=max(forward) if direction_known and forward else None,
        lanes_backward=max(backward) if direction_known and backward else None,
        one_way=one_way,
        two_way_throughout=ways == {"both"},
        oneway_forward=oneway_forward,
        owner_direction=all(entry[0] in corrected for entry in blocks),
        bike=bike,
        bike_forward=bike_forward,
        bike_backward=bike_backward,
        bike_forward_most=bike_forward_most,
        bike_backward_most=bike_backward_most,
        direction_known=direction_known,
        bike_recorded=any(f.bike or f.contraflow for f in facts),
        contraflow=all(f.contraflow for f in facts),
        bike_width_ft=min(widths) if widths else None,
        parking_lanes=max(parking) if parking else None,
        parking_width_ft=min(parking_widths) if parking_widths else None,
        lane_beside_parking=lane_beside_parking,
        aadt=typical.aadt if typical else None,
        aadt_year=typical.aadt_year if typical else None,
        shoulder_left_ft=min(shoulders["left"]) if shoulders["left"] else None,
        shoulder_right_ft=min(shoulders["right"]) if shoulders["right"] else None,
        surface=surfaces[0] if surfaces else None,
        names_agree=names,
        bike_fill_forward=fill_forward,
        bike_fill_backward=fill_backward,
        block_facts=tuple(facts),
    )


# -- the overlay -------------------------------------------------------------------

SOURCE_OSM = "osm"
SOURCE_DEFAULT = "default"

_CYCLEWAY_PREFIX = "cycleway"
_PARKING_PREFIXES = ("parking:lane", "parking:left", "parking:right", "parking:both")
_FACILITY_VALUES = ("lane", "track", "opposite_lane", "opposite_track", "buffered_lane")
# The painted lanes a District record of no facility removes (OWNER-DECISIONS
# 190, row A). A track OSM maps on the road is kept, and reported.
_PAINTED_VALUES = frozenset({"lane", "opposite_lane", "buffered_lane"})
_SIDES = frozenset({"left", "right", "both"})
_TRACK_VALUES = frozenset({"track", "opposite_track"})

# The agencies whose record overrides OSM's own tagging where the two disagree
# (OWNER-DECISIONS 190: "DC data takes priority over OSM. It's updated
# regularly."). Baltimore's centerline fills gaps only (item 184).
RECORD_WINS = _agencies("record_wins")

# The newest the installed Roadway Block record can be: the day it was retrieved
# (docs/SOURCES.md, the Roadway Block entry; `tests/test_agency_roads.py` holds the
# two equal, so a reinstall updates both). The layer dates none of its blocks' lanes,
# speeds or bike lanes (only its pavement fields are dated). The record still wins
# (item 190) however new an OSM edit is: OSM's edit date is the whole way's last
# edit, not the tag's, so a newer way is not a newer speed, lane count or bike lane
# (hunt D6; a fix that let it win was held). Instead, a District way OSM last edited
# after this date whose posted speed, lanes or bike tags disagree with what the
# record applied is listed beside the rebuild's discrepancy report for the owner
# to decide (`pipeline.dc_osm_newer`). The owner, 2026-11-08: "We should
# build a flag in. If there's a newer OSM rating, then on a rebuild it should flag
# it and I can make the call."
DC_RECORD_AS_OF = date(2026, 10, 1)

# The rows of OWNER-DECISIONS 190 (review r2's table) where the District's record
# now overrides an OSM tag the round-1 rules kept; `Overlay.precedence` names them.
ROW_NO_FACILITY = "A"  # no facility recorded: OSM's painted lane removed
ROW_ONE_WAY = "B"  # one-way recorded: OSM's explicit two-way overridden
ROW_TWO_WAY = "C4"  # two-way on the owner's BD rows: OSM's one-way on a plain street overridden
ROWS_190 = frozenset({ROW_NO_FACILITY, ROW_ONE_WAY, ROW_TWO_WAY})
# Why row C4 leaves OSM's one-way on a plain street the record alone calls
# two-way (owner 2026-11-01); only an owner's `BD` block row overrides it.
OSM_ONE_WAY_KEPT = "record only, owner rows decide"


def _fill_bike(
    tags: Mapping[str, str], facts: WayFacts, one_way: bool, travel_forward: bool
) -> dict[str, str]:
    """The `cycleway*` tags for a filling layer's lane; empty where OSM says anything of a
    lane, bars bicycles, or maps a slip road. A path beside the road does not stop it."""
    if (
        not (facts.bike_fill_forward or facts.bike_fill_backward)
        or any(key.startswith(_CYCLEWAY_PREFIX) for key in tags)
        or osm_refuses_track(tags)
        or is_link(tags)
    ):
        return {}
    lanes = replace(
        facts,
        bike_forward=facts.bike_fill_forward,
        bike_backward=facts.bike_fill_backward,
        direction_known=True,
        contraflow=False,
        bike_width_ft=None,
    )
    return _facility_tags(lanes, one_way, travel_forward)


@dataclass(frozen=True)
class Overlay:
    tags: dict[str, str]
    # Attribute -> where the value the classifier reads came from: the agency
    # where it took precedence, `osm` where the way's own tag stood, `default`
    # where neither said and the classifier assumes.
    sources: dict[str, str]
    # Where the agency and the way disagree and the way was left alone.
    disagreements: tuple[str, ...] = ()
    # Where the way's own tags already say what the agency does, in a form the
    # overlay must not rewrite (a bike facility OSM maps as its own way).
    agreements: tuple[str, ...] = ()
    # The OWNER-DECISIONS 190 rows (ROW_*) that overrode one of the way's tags.
    precedence: tuple[str, ...] = ()
    # The routing keys the overlay decided (OWNER-DECISIONS 216): `oneway` where
    # the agency's record set the way's direction (row B, row C4, or a one-way
    # OSM does not tag), and on a one-way with the agency's contraflow lane,
    # `oneway:bicycle` and the lane. Empty where the overlay left OSM's direction
    # alone. Only rewritten values, never a removal: the extract writer lays a
    # way's changes over its source tags (`pipeline.extract.write_extract`).
    routing: dict[str, str] = field(default_factory=dict)


def _oneway_tag(tags: Mapping[str, str]) -> bool:
    return tags.get("oneway") in ("yes", "1", "-1", "true")


# The junctions OSM's one-way is implied on (`routemaker.tags.ONEWAY_JUNCTIONS`).
# OSM's one-way, said or implied, is `routemaker.tags.is_oneway`: a `oneway`
# tag, or a roundabout not tagged `oneway=no` (gate review: primary roundabouts
# 589905413 and 695842750 were read as two-way main carriageways, and the
# overlay wrote two lanes each way onto 589905413). The classifier reads the
# same helper (OWNER-DECISIONS 228); `_oneway_tag` is the tag alone.
ROUNDABOUT_JUNCTIONS = ONEWAY_JUNCTIONS


def osm_forward(tags: Mapping[str, str]) -> bool | None:
    """On an OSM one-way, whether its traffic runs the way's digitising
    direction (`oneway=-1` runs against it); None on a way OSM has two-way."""
    if not _oneway_tag(tags):
        return None
    return tags.get("oneway") != "-1"


def _osm_two_way(tags: Mapping[str, str]) -> bool:
    """OSM saying in so many words that the way carries traffic both ways:
    `oneway=no`, or lanes counted in each direction."""
    return tags.get("oneway") == "no" or ("lanes:forward" in tags and "lanes:backward" in tags)


def _osm_separate(tags: Mapping[str, str]) -> bool:
    """The way's bike facility is mapped as its own way (`cycleway*=separate`)."""
    return any(
        value == "separate" for key, value in tags.items() if key.startswith(_CYCLEWAY_PREFIX)
    )


def _cycleway_side(key: str) -> tuple[str, tuple[str, ...]] | None:
    """A `cycleway*` key as (side, the rest): `cycleway` is ("", ()),
    `cycleway:right:width` is ("right", ("width",)), `cycleway:buffer` is ("",
    ("buffer",)); None for any other key."""
    parts = key.split(":")
    if parts[0] != _CYCLEWAY_PREFIX:
        return None
    if len(parts) > 1 and parts[1] in _SIDES:
        return parts[1], tuple(parts[2:])
    return "", tuple(parts[1:])


def _cycleway_values(tags: Mapping[str, str]) -> set[str]:
    """The values of the way's `cycleway`, `cycleway:<side>` keys (not their
    widths, buffers or other attributes)."""
    values = set()
    for key, value in tags.items():
        parsed = _cycleway_side(key)
        if parsed is not None and not parsed[1]:
            values.add(value)
    return values


def osm_refuses_track(tags: Mapping[str, str]) -> bool:
    """OSM saying the road itself carries no protected lane: `bicycle=no` or
    `bicycle=use_sidepath` (the facility is a way of its own beside it), or a
    `cycleway*=no`. A District protected lane is never written onto such a way
    (review r2: Irving Street's motor carriageway, `bicycle=no`, and Arizona
    Avenue NW, `cycleway:both=no`, were rated LTS 1 on a track)."""
    return tags.get("bicycle") in ("no", "use_sidepath") or "no" in _cycleway_values(tags)


def _osm_contraflow_dropped(
    tags: Mapping[str, str], facts: WayFacts, one_way: bool, written: Mapping[str, str]
) -> bool:
    """Whether writing the agency's facility would replace OSM's own contraflow
    lane with a with-flow lane OSM does not map (hunt 2, S4, 2026-11-08).

    On a one-way block DC does not flag `BIKELANE_CONTRAFLOW`, its one lane is read
    as the with-flow lane, whatever its label (`_block_bike`; review r2, where OSM
    mapped a with-flow lane). But where OSM maps a contraflow facility in so many
    words (`cycleway:left=lane` + `cycleway:left:oneway=-1`, or an `opposite*`
    value: `CyclewaySide.contraflow`) and the record has no flag to say which it
    is, the record's lane is as likely that one: written, the with-flow rider was
    scored on a painted lane OSM says is not on their side (LTS 2 where mixed
    traffic is LTS 3 at 30 mph), and the map lost the contraflow lane. Not
    measured against DC's data; the review r3 mirror case. OSM is kept and the
    report says so."""
    if not one_way or facts.contraflow or not written:
        return False
    if "oneway:bicycle" in written or any(v.startswith("opposite") for v in written.values()):
        return False
    return any(side.contraflow and side.rank > 0 for side in cycleway_sides(dict(tags)).values())


def osm_side_ranks(tags: Mapping[str, str]) -> dict[str, int]:
    """The facility rank OSM maps on each side of the way (`left`, `right`), each
    side read by the classifier's precedence (`tags.cycleway_sides`): read key by
    key, `cycleway=lane` + `cycleway:right=no` was a lane on both sides (hunt 3,
    stress 4), though the right side says it has none."""
    ranks: dict[str, int] = {}
    plain = dict(tags)
    for side, found in cycleway_sides(plain).items():
        if found.value in _TRACK_VALUES:
            ranks[side] = BIKE_PROTECTED
        elif found.value in _PAINTED_VALUES:
            ranks[side] = BIKE_BUFFERED if side_buffered(plain, side) else BIKE_LANE
    return ranks


def _keep_osm_where_blocks_differ(
    tags: Mapping[str, str], facts: WayFacts, one_way: bool, travel_forward: bool
) -> WayFacts:
    """`facts` with a direction some block records a lane in and another does
    not raised to OSM's lane on that side, where OSM maps one: the weakest-block
    reading would otherwise erase a lane the District itself records (review
    r2). On a two-way way the way's own direction is its right-hand side; on a
    one-way the traffic's direction is."""
    if not facts.direction_known:
        return facts
    osm = osm_side_ranks(tags)
    forward_side = "right" if (travel_forward or not one_way) else "left"
    backward_side = "left" if forward_side == "right" else "right"
    forward, backward = facts.bike_forward, facts.bike_backward
    if forward == BIKE_NONE < facts.bike_forward_most:
        forward = osm.get(forward_side, BIKE_NONE)
    if backward == BIKE_NONE < facts.bike_backward_most:
        backward = osm.get(backward_side, BIKE_NONE)
    if (forward, backward) == (facts.bike_forward, facts.bike_backward):
        return facts
    return replace(facts, bike_forward=forward, bike_backward=backward)


def _drop_painted(out: dict[str, str]) -> bool:
    """Remove the way's painted lanes, each side with its attributes (width,
    buffer); whether there was one to remove."""
    sides = {
        parsed[0]
        for key, value in out.items()
        if (parsed := _cycleway_side(key)) is not None
        and not parsed[1]
        and value in _PAINTED_VALUES
    }
    for key in list(out):
        parsed = _cycleway_side(key)
        if parsed is not None and parsed[0] in sides:
            del out[key]
    return bool(sides)


def _write_facility(out: dict[str, str], side: str, rank: int, width_m: float | None) -> None:
    out[f"cycleway:{side}"] = "track" if rank == BIKE_PROTECTED else "lane"
    if rank == BIKE_BUFFERED:
        out[f"cycleway:{side}:buffer"] = "yes"
    if width_m and rank != BIKE_PROTECTED:
        out[f"cycleway:{side}:width"] = str(width_m)


def _facility_tags(facts: WayFacts, one_way: bool, travel_forward: bool) -> dict[str, str]:
    """The `cycleway*` tags the agency's facility reads as on this way; empty where
    it records none the way's riders can use.

    On a one-way the facility running with the traffic is the rider's, on the
    traffic's right: the way's left on `oneway=-1`, as `_keep_osm_where_blocks_differ`
    reads it. One running against it is a contraflow lane only where the agency
    flags it as one (DC's `BIKELANE_CONTRAFLOW`): it lets bicycles ride the other
    way and is no facility for the rider going with the traffic. Without the
    flag, a lane the block labels against a one-way's traffic is the with-flow
    lane (`_block_bike`; review r2), and where the agency's block is two-way, the
    other direction's lane is the other carriageway's (a divided road's two
    one-way ways share one block), and this way takes nothing from it.
    """
    out: dict[str, str] = {}
    # To the millimetre, not the centimetre (review SF2): a 5 ft lane is 1.524 m,
    # and 1.52 put it beside a 10 ft parking lane at 4.568 m, under Furth's 15 ft
    # [4.572 m] reach. The classifier compares with a tolerance as well
    # (`stress.WIDTH_TOLERANCE_M`).
    width_m = round(facts.bike_width_ft * METRES_PER_FOOT, 3) if facts.bike_width_ft else None
    traffic_right = "right" if (travel_forward or not one_way) else "left"
    traffic_left = "left" if traffic_right == "right" else "right"
    if facts.direction_known:
        ahead, behind = facts.bike_forward, facts.bike_backward
        if one_way:
            with_flow, against = (ahead, behind) if travel_forward else (behind, ahead)
            if with_flow:
                _write_facility(out, traffic_right, with_flow, width_m)
            if against and facts.contraflow:
                out[f"cycleway:{traffic_left}"] = (
                    "opposite_track" if against == BIKE_PROTECTED else "opposite_lane"
                )
                out["oneway:bicycle"] = "no"
        elif ahead and ahead == behind:
            _write_facility(out, "both", ahead, width_m)
        else:
            # Two-way: the way's own direction runs on its right-hand side.
            if ahead:
                _write_facility(out, "right", ahead, width_m)
            if behind:
                _write_facility(out, "left", behind, width_m)
        return out
    if len(facts.bike) == len(DIRECTIONS):
        rank, side = min(facts.bike.values()), "both"
    elif facts.bike:
        rank, side = next(iter(facts.bike.values())), traffic_right
    else:
        rank, side = None, None
    if rank:
        _write_facility(out, side, rank, width_m)
    if facts.contraflow and side != "both":
        out[f"cycleway:{traffic_left}"] = "opposite_lane"
    return out


def _keep_osm_two_way(facts: WayFacts, length_m: float | None) -> str | None:
    """Why a District one-way record does not override OSM's explicit two-way
    tagging on this way (OWNER-DECISIONS 190, row B), or None where it does."""
    if facts.lanes_by_direction.get("reversible"):
        # Clara Barton Parkway (review r2): one-way at the peak, two-way outside it.
        return "reversible lanes"
    if is_junction_stub(length_m):
        return "junction stub"
    if facts.oneway_forward is None:
        return "direction unknown"
    return None


def _keep_osm_one_way(
    tags: Mapping[str, str],
    facts: WayFacts,
    divided: bool,
    paired: bool,
    length_m: float | None,
    side_lane: bool = False,
) -> str | None:
    """Why a District two-way record does not override OSM's one-way tag on this
    way (OWNER-DECISIONS 190, rows C1-C3, and since owner 2026-11-01 any record
    without the owner's `BD` rows), or None where it does (row C4). The
    block is the whole road: a two-way record cannot make one carriageway of it
    two-way, nor a one-way side lane beside its two-way main carriageway
    (`side_lane`, `block_context`)."""
    if divided:
        return "divided carriageway"
    if is_link(tags) or tags.get("highway") in CARRIAGEWAY_HIGHWAYS:
        return "slip road or freeway"
    if paired:
        return "carriageway pair"
    if side_lane:
        return "side lane beside a two-way carriageway"
    if tags.get("junction") in ROUNDABOUT_JUNCTIONS:
        return "roundabout"
    if not facts.two_way_throughout:
        return "one-way blocks along it"
    if is_junction_stub(length_m):
        # A turn channel or a stub at a junction, not the street.
        return "junction stub"
    if facts.names_agree is not True:
        # An unnamed one-way beside a named street's block is a turn channel or
        # a service lane more often than the street itself.
        return "unnamed"
    if not facts.owner_direction:
        # The record alone never opens a one-way's other direction (owner
        # 2026-11-01, M St NE 17th-19th: DC two-way, one-way on the street).
        # Riding against a one-way is the worse error, so OSM's one-way stands
        # and the disagreement is reported; an owner `BD` row makes it two-way.
        return OSM_ONE_WAY_KEPT
    return None


def overlay(
    tags: Mapping[str, str],
    facts: WayFacts,
    separate_road: bool = False,
    *,
    divided: bool = False,
    paired: bool = False,
    side_lane: bool = False,
    length_m: float | None = None,
    rows: Collection[str] = ROWS_190,
    project_lane: bool = False,
    urban: bool = False,
) -> Overlay:
    """The way's tags as the classifier should read them, given its blocks' facts.

    A layer that publishes no bike facility (the Baltimore centerline) has
    nothing to say about one, and the way's own tags stand. So do they where OSM
    maps the way's bike facility as a way of its own, beside it: a
    `cycleway*=separate` tag, or `separate_road` - `routemaker.facility.
    separate_pairs` found the facility's own way alongside, or another way on
    one of this way's blocks is so mapped (`block_context`; review r2: Irving
    Street's motor carriageway shares a block with the carriageway OSM marks
    separate). The agency's protected lane there is that separate way, and
    writing it onto the road would rate the motor lanes as a track (review r1:
    15th Street NW went from LTS 3 to 1); it is counted as agreement. Nor is a
    protected lane written where OSM says the road has none for bicycles
    (`osm_refuses_track`).

    In the District the record takes priority over OSM (OWNER-DECISIONS 190),
    beyond that, in three places the round-1 rules had left to OSM, each named
    in `Overlay.precedence`:

    * A, no facility recorded on any block of the way: OSM's painted lane is
      removed (a track OSM maps on the road is kept and reported) - except on a
      way inside a completed DDOT bikeway project (`project_lane`,
      `routemaker.ddot_projects`; the owner, 2026-11-13: "When there's a
      mismatch in data, we search for the project's own data"), where the
      project says the lane was built and OSM's lane stands;
    * B, one-way recorded where OSM says two-way in so many words: the way is
      one-way - except on a block with reversible lanes, on a junction stub
      of MIN_ONE_WAY_OVERRIDE_M or less (`length_m`, `is_junction_stub`), or
      where the direction is not known;
    * C4, two-way recorded on every block where OSM says one-way: since owner
      2026-11-01 (M St NE) only where the owner's block rows say `BD`; the
      record alone leaves OSM's one-way and is reported. Even then the way is
      two-way - except a carriageway of a divided road (`divided`, from
      `routemaker.divided`), one of a pair of opposite one-way ways sharing the
      block (`paired`, `block_context`), a one-way side lane on a block whose
      main carriageway OSM maps as a two-way way (`side_lane`, `block_context`;
      review r3: K Street NW's service lane beside its two-way centre), a slip
      road, a freeway or trunk road, a roundabout, a junction stub, and a way
      whose name does not agree with its blocks' (an unnamed turn channel).

    A one-way the record gives where OSM tags none is applied with row B's
    exceptions too. What the one-way rows and that fill decide is also the
    routing direction (`Overlay.routing`, OWNER-DECISIONS 216). Baltimore's
    one-way and lanes are never read (DIRECTION_AND_LANES_IGNORED, items 222
    and 223), only reported where they differ.

    A posted speed the owner has withheld for a block (`withheld_blocks`,
    OWNER-DECISIONS 197) is not applied: OSM's stands, and the disagreement is
    reported as an owner override.

    `urban` is whether the way is in town; PennDOT's 55 there on a way below primary is
    its unposted default and is not read as a speed (`PENNDOT_UNPOSTED_MPH`).

    `rows` is the rows applied, all of them unless a report measures what one
    of them does by leaving it out (`scripts/analysis/data_before_after.py`).
    """
    allow_bike = facts.agency in BIKE_AGENCIES
    record_wins = facts.agency in RECORD_WINS
    out = dict(tags)
    sources: dict[str, str] = {}
    disagreements: list[str] = []
    agreements: list[str] = []
    precedence: list[str] = []
    routing: dict[str, str] = {}
    agency = facts.agency

    osm_oneway = is_oneway(tags)
    osm_two_way = _osm_two_way(tags)
    if agency in DIRECTION_AND_LANES_IGNORED:
        # Baltimore (OWNER-DECISIONS 222, 223): its one-way and lane records are
        # reported where they differ from OSM's and never read.
        disagreements.extend(_ignored_direction_and_lanes(tags, facts, osm_oneway))
        facts = replace(
            facts,
            one_way=None,
            two_way_throughout=False,
            oneway_forward=None,
            lanes_per_direction=None,
            lanes_by_direction={},
            lanes_forward=None,
            lanes_backward=None,
        )

    # -- one-way: an agency that says one-way where OSM says nothing is believed,
    # in the direction the agency's traffic runs. Where OSM says the opposite in
    # so many words, the District's record wins with the exceptions above, and
    # another agency's does not (a mapper looked; review r1: Key Highway, mapped
    # 3 and 2 lanes). What is left alone is counted. Whatever is decided here is
    # also the routing graph's direction (`routing`, OWNER-DECISIONS 216), so a
    # one-way is never written in a direction the record does not give: row B's
    # exceptions (reversible lanes, a junction stub, a direction not known) hold
    # on a way OSM leaves untagged as well.
    if osm_oneway and not _oneway_tag(tags):
        # A roundabout's one-way, implied by OSM, said in the tags as well: the
        # lane rows below read `oneway` itself, and a block's lane count written
        # as one direction's must not be halved as a two-way road's.
        out["oneway"] = "yes"
    if facts.one_way is True and not osm_oneway:
        if not osm_two_way:
            keep = _keep_osm_two_way(facts, length_m)
        elif not record_wins or ROW_ONE_WAY not in rows:
            keep = "explicit two-way"
        else:
            keep = _keep_osm_two_way(facts, length_m)
        if keep is None:
            out["oneway"] = "-1" if facts.oneway_forward is False else "yes"
            routing["oneway"] = out["oneway"]
            sources["oneway"] = agency
            if osm_two_way:
                precedence.append(ROW_ONE_WAY)
                if not facts.lanes_per_direction or is_link(tags):
                    # The lanes OSM counts in the direction the traffic now runs.
                    own = tags.get("lanes:backward" if out["oneway"] == "-1" else "lanes:forward")
                    out.pop("lanes:forward", None)
                    out.pop("lanes:backward", None)
                    if own:
                        out["lanes"] = own
        else:
            sources["oneway"] = SOURCE_OSM if osm_two_way else SOURCE_DEFAULT
            disagreements.append(
                "oneway: agency one-way, OSM two-way"
                + ("" if keep == "explicit two-way" else f", kept ({keep})")
            )
    elif facts.one_way is False and osm_oneway:
        keep = (
            _keep_osm_one_way(tags, facts, divided, paired, length_m, side_lane)
            if record_wins and ROW_TWO_WAY in rows
            else "agency"
        )
        if keep is None:
            out["oneway"] = "no"
            # `no`, not the key removed: the graph's tags are laid over the
            # source's, where OSM's `oneway=yes` would come back.
            routing["oneway"] = "no"
            sources["oneway"] = agency
            precedence.append(ROW_TWO_WAY)
        else:
            sources["oneway"] = SOURCE_OSM
            disagreements.append(
                "oneway: agency two-way, OSM one-way"
                + ("" if keep == "agency" else f", kept ({keep})")
            )
    elif (
        facts.owner_direction
        and facts.one_way is True
        and osm_oneway
        and facts.oneway_forward is not None
        and facts.oneway_forward != (tags.get("oneway") != "-1")
        and not is_junction_stub(length_m)
    ):
        # The owner's direction against OSM's one-way the other way: a street
        # whose direction was reversed before either source caught up (owner
        # 2026-10-26, Sheridan St NW). Only the owner's direction does this; an
        # agency's own record running against OSM's one-way is left to OSM.
        out["oneway"] = "yes" if facts.oneway_forward else "-1"
        routing["oneway"] = out["oneway"]
        sources["oneway"] = OWNER_OVERRIDE
    else:
        sources["oneway"] = (
            SOURCE_OSM if "oneway" in tags or osm_two_way or osm_oneway else SOURCE_DEFAULT
        )
    # A roundabout's implied one-way is said in `out` by now.
    one_way = _oneway_tag(out)
    # Which of the way's directions its traffic runs in, on a one-way.
    travel_forward = out.get("oneway") != "-1"

    # -- posted speed (by direction or as a list too, as the classifier reads it)
    osm_speed = posted_maxspeed(tags)
    agency_speed = facts.speed_mph
    if (
        agency == PENNDOT_AGENCY
        and urban
        and agency_speed == PENNDOT_UNPOSTED_MPH
        and tags.get("highway") not in PENNDOT_UNPOSTED_KEPT_HIGHWAYS
    ):
        agency_speed = None
        disagreements.append("maxspeed: PennDOT 55 read as its unposted default")
    reported = facts.speed_reported_by is not None
    fills_only = agency in SPEED_FILLS_ONLY or reported
    if agency_speed is not None and not (fills_only and osm_speed):
        out["maxspeed"] = f"{agency_speed} mph"
        sources["maxspeed"] = facts.speed_reported_by or agency
    else:
        sources["maxspeed"] = SOURCE_OSM if osm_speed else SOURCE_DEFAULT
        if agency_speed is not None and osm_speed != f"{agency_speed} mph":
            disagreements.append("maxspeed: agency and OSM differ, OSM's posted speed kept")
        elif agency_speed is None and facts.speed_withheld_mph is not None:
            disagreements.append(
                f"maxspeed: agency {facts.speed_withheld_mph} mph withheld by the owner, "
                f"OSM kept ({OWNER_OVERRIDE})"
            )

    # -- lanes in each direction. The classifier reads the larger of
    # `lanes:forward` and `lanes:backward` where either is present, and `lanes`
    # (halved on a two-way road) otherwise. A slip road keeps its own. A two-way
    # way whose blocks record lanes in one of its directions only (a one-way
    # block, where the way stays two-way) keeps OSM's: the busier direction's
    # count is not copied into the other (review r2). So does a one-way side
    # lane beside a two-way main carriageway (`side_lane`): the block's lanes are
    # the main road's (review r3, K Street NW).
    one_direction_only = (
        not one_way
        and facts.direction_known
        and (facts.lanes_forward is None) != (facts.lanes_backward is None)
    )
    # A side lane is an OSM one-way that C4 leaves one-way.
    side = side_lane
    # The federal file's lanes fill a gap only, as its speeds do.
    osm_lanes = facts.lanes_reported and any(
        key in out for key in ("lanes", "lanes:forward", "lanes:backward")
    )
    if (
        facts.lanes_per_direction
        and not is_link(tags)
        and not one_direction_only
        and not side
        and not osm_lanes
    ):
        per = facts.lanes_per_direction
        for key in ("lanes", "lanes:forward", "lanes:backward"):
            out.pop(key, None)
        if one_way:
            own = facts.lanes_forward if travel_forward else facts.lanes_backward
            # A composite count on a lone one-way is all the way's own; on one
            # carriageway of a road OSM divides it is both together, halved.
            whole = None if divided or paired else composite_lanes(facts)
            out["lanes"] = str(whole or own or per)
        else:
            out["lanes:forward"] = str(facts.lanes_forward or per)
            out["lanes:backward"] = str(facts.lanes_backward or per)
        sources["lanes"] = HPMS_AGENCY if facts.lanes_reported else agency
    else:
        has_lanes = any(key in out for key in ("lanes", "lanes:forward", "lanes:backward"))
        sources["lanes"] = SOURCE_OSM if has_lanes else SOURCE_DEFAULT
        if one_direction_only and facts.lanes_per_direction and not is_link(tags):
            disagreements.append("lanes: agency records one direction of a two-way way, OSM kept")
        elif side and facts.lanes_per_direction and not is_link(tags):
            disagreements.append("lanes: a side lane beside a two-way carriageway, OSM kept")

    # -- bike facility. Where the agency records one, it is written in place of
    # OSM's (unless OSM maps it as its own way, or says the road has none for a
    # protected lane to be). Where the District records none on any block of the
    # way, OSM's painted lane is removed (OWNER-DECISIONS 190, row A); another
    # agency's silence, or a block that records a lane beside one that does not,
    # leaves OSM's lane, and the report says so.
    if facts.direction_known:
        offered = bool(facts.bike_forward or facts.bike_backward)
    else:
        offered = bool(facts.bike)
    has_facility = offered or facts.contraflow
    separate = separate_road or _osm_separate(tags)
    written: dict[str, str] = {}
    refused = False
    if allow_bike and has_facility and not separate:
        written = _facility_tags(
            _keep_osm_where_blocks_differ(tags, facts, one_way, travel_forward),
            one_way,
            travel_forward,
        )
        if _TRACK_VALUES & set(written.values()) and osm_refuses_track(tags):
            written, refused = {}, True
    contraflow_kept = _osm_contraflow_dropped(tags, facts, one_way, written)
    if contraflow_kept:
        written = {}
    has_osm_facility = bool(set(_FACILITY_VALUES) & _cycleway_values(tags))
    if allow_bike and has_facility and separate:
        sources["bike"] = SOURCE_OSM
        agreements.append("bike facility: OSM maps it as a separate way")
    elif refused:
        has_osm = any(k.startswith(_CYCLEWAY_PREFIX) for k in tags)
        sources["bike"] = SOURCE_OSM if has_osm else SOURCE_DEFAULT
        disagreements.append(
            "bike facility: agency protected lane, OSM says none on the road (bicycle or "
            "cycleway no, or use_sidepath); OSM kept"
        )
    elif contraflow_kept:
        sources["bike"] = SOURCE_OSM
        disagreements.append(
            "bike facility: OSM maps a contraflow lane, the agency an unflagged lane read "
            "as with-flow; OSM kept"
        )
    elif written:
        for key in [k for k in out if k.startswith(_CYCLEWAY_PREFIX)]:
            del out[key]
        out.update(written)
        sources["bike"] = agency
        if routing.get("oneway") in ("yes", "-1") and written.get("oneway:bicycle") == "no":
            # The agency's contraflow lane on a one-way it made one-way: the
            # graph's reverse direction is the lane's (OSM's `oneway:bicycle=no`
            # with an `opposite*` lane, which the standard graph rides and the
            # no-trail graph closes, items 192 and 219).
            routing["oneway:bicycle"] = "no"
            for key, value in written.items():
                if value.startswith("opposite"):
                    routing[key] = value
    elif allow_bike:
        has_osm = any(k.startswith(_CYCLEWAY_PREFIX) for k in tags)
        sources["bike"] = SOURCE_OSM if has_osm else SOURCE_DEFAULT
        if (
            has_osm_facility
            and record_wins
            and ROW_NO_FACILITY in rows
            and not separate
            and not facts.bike_recorded
            and not project_lane
            and _drop_painted(out)
        ):
            sources["bike"] = agency
            precedence.append(ROW_NO_FACILITY)
            if set(_FACILITY_VALUES) & _cycleway_values(out):
                disagreements.append("bike facility: OSM has a track, the agency records none")
        elif has_osm_facility and project_lane and not facts.bike_recorded:
            disagreements.append(
                "bike facility: OSM has one where the agency records none"
                " and a completed DDOT project keeps it"
            )
        elif has_osm_facility:
            disagreements.append("bike facility: OSM has one, the agency records none")
    if filled := _fill_bike(tags, facts, one_way, travel_forward):
        out.update(filled)
        sources["bike"] = agency
    if (
        allow_bike
        and record_wins
        and ROW_NO_FACILITY in rows
        and not (facts.bike_recorded or project_lane or separate)
    ):
        # The record lists every lane and has none on any block here: the road card's "None"
        # (`core.segment_info.no_lane_words`). Display only.
        sources["bike_none"] = agency

    # -- parking. The block's count is the whole road's: on one of two opposite
    # one-way carriageways sharing it (`paired`) it does not say which kerb has
    # the parking, so a count above none is not written and OSM's stands.
    parking_unplaced = bool(facts.parking_lanes) and paired and one_way
    if facts.parking_lanes is not None and not parking_unplaced:
        for key in [k for k in out if k.startswith(_PARKING_PREFIXES)]:
            del out[key]
        if facts.parking_lanes == 0:
            out["parking:both"] = "no"
        elif facts.parking_lanes == 1:
            # On the lane's side only where the record puts the lane beside the
            # parking (DC's `BIKELANE_PARKINGLANE_ADJACENT`), otherwise on the side
            # without a lane (hunt 3, stress 2). Always on the right, it was beside
            # the with-flow lane the overlay writes there, and the classifier, which
            # reads the parking on the lane's own side, rated a door-zone lane DC's
            # own field says is not one: LTS 3 at 30 mph where OSM's tags give LTS 2.
            # A way with a painted lane on both sides, or none (a track, whose
            # rider is not in the door zone), keeps the right.
            laned = {
                s for s, rank in osm_side_ranks(out).items() if rank in (BIKE_LANE, BIKE_BUFFERED)
            }
            parked = "right"
            if facts.lane_beside_parking and laned == {"left"}:
                parked = "left"
            elif not facts.lane_beside_parking and laned == {"right"}:
                parked = "left"
            out[f"parking:{parked}"] = "parallel"
            out["parking:right" if parked == "left" else "parking:left"] = "no"
        else:
            out["parking:both"] = "parallel"
        sources["parking"] = agency
    else:
        has_parking = any(k.startswith(_PARKING_PREFIXES) for k in tags)
        sources["parking"] = SOURCE_OSM if has_parking else SOURCE_DEFAULT
        if parking_unplaced:
            disagreements.append("parking: the block's count is both carriageways', OSM kept")

    # -- shoulder and surface (PennDOT): filled only where OSM's tags say nothing of them.
    # Each side on its own: `tags.shoulder_width_m` takes the wider on a one-way, the
    # narrower on a two-way road.
    shoulders = {"left": facts.shoulder_left_ft, "right": facts.shoulder_right_ft}
    if any(w is not None for w in shoulders.values()) and has_shoulder(dict(tags)) is None:
        for side, width in shoulders.items():
            if width is None:
                continue
            if width > 0:
                out[f"shoulder:{side}"] = "yes"
                out[f"shoulder:{side}:width"] = f"{width * METRES_PER_FOOT:.1f}"
            else:
                out[f"shoulder:{side}"] = "no"
        sources["shoulder"] = agency
    if facts.surface and not tags.get("surface"):
        out["surface"] = facts.surface
        sources["surface"] = agency

    # The count's source is not the overlay's to say: a block's count is used
    # only where no count layer reached the way, so the caller records the
    # count it actually used (`aadt_source`).
    return Overlay(
        out, sources, tuple(disagreements), tuple(agreements), tuple(precedence), routing
    )


def _ignored_direction_and_lanes(
    tags: Mapping[str, str], facts: WayFacts, osm_oneway: bool
) -> list[str]:
    """Where an agency whose one-way and lanes are never used
    (DIRECTION_AND_LANES_IGNORED) records them differently from OSM, for the
    report (OWNER-DECISIONS 222: "differences go into a report")."""
    found = []
    if facts.one_way is True and not osm_oneway:
        found.append(f"oneway: agency one-way, OSM two-way; not used ({IGNORED})")
    elif facts.one_way is True and facts.oneway_forward is not None:
        if osm_forward(tags) is not None and osm_forward(tags) != facts.oneway_forward:
            found.append(f"oneway: agency one-way the other way from OSM's; not used ({IGNORED})")
    agency_lanes = facts.lanes_per_direction
    if agency_lanes:
        osm_lanes = osm_lanes_per_direction(dict(tags))
        if osm_lanes != agency_lanes:
            found.append(
                f"lanes: agency {agency_lanes} a direction, OSM "
                f"{osm_lanes if osm_lanes is not None else 'none'}; not used ({IGNORED})"
            )
    return found


# The reason a report gives for a Baltimore record that is never read.
IGNORED = "OWNER-DECISIONS 222"


class BlockContext(NamedTuple):
    """What the ways sharing a block say about each other (`block_context`)."""

    separate: frozenset[int]
    paired: frozenset[int]
    side_lane: frozenset[int]


# OSM's road classes, busiest first: a side lane is a one-way way of a lower
# class than the two-way main carriageway on its block (`block_context`).
HIGHWAY_RANK = {
    highway: rank
    for rank, classes in enumerate(
        (
            ("motorway",),
            ("trunk",),
            ("primary",),
            ("secondary",),
            ("tertiary",),
            ("unclassified", "residential"),
            ("living_street",),
            ("service",),
            ("track",),
        )
    )
    for highway in classes
}


def _main_rank(tags: Mapping[str, str]) -> int | None:
    """The class rank of a way OSM maps as a block's two-way main carriageway,
    or None for a one-way (a roundabout included, `is_oneway`) or a class not
    ranked (a slip road). A service way or a track ranks below every street, so
    a driveway or an aisle along the block makes no street beside it a side
    lane."""
    if is_oneway(tags):
        return None
    return HIGHWAY_RANK.get(tags.get("highway", ""))


# How much of a one-way way that ends where a busier two-way way on its block
# ends must run beside it for the way to be a side lane rather than the road
# carrying on: about 66 ft [20 m] within MAX_SIDE_LANE_OFFSET_M of the main
# road, short of its ends (`_beside_m`). Measured (gate review): Lincoln
# Memorial Circle's two service ways run 27 m and 59 m beside the circle; the
# end-on ways (Cedar Avenue, Water Street SW, Southern Avenue NE) run none.
MIN_SIDE_LANE_BESIDE_M = 20.0
# About 66 ft [20 m]: as far from the main road as a side lane is measured
# beside it, the block matcher's own separation (`conflation.MAX_SEPARATION_M`).
MAX_SIDE_LANE_OFFSET_M = 20.0
# The spacing the side lane is sampled at, about 7 ft [2 m].
_SIDE_LANE_STEP_M = 2.0


def _beside_m(line: Sequence, main: Sequence) -> float:
    """How much of `line` (lon, lat pairs) runs beside `main`: the length whose
    nearest point on `main` lies within MAX_SIDE_LANE_OFFSET_M and short of its
    two ends. A way carrying on from `main`'s end lies past it, all of it
    nearest that end."""
    points = [Point(c[0], c[1]) for c in line]
    target = [Point(c[0], c[1]) for c in main]
    if len(points) < 2 or len(target) < 2:
        return 0.0
    beside = 0.0
    for a, b in zip(points, points[1:], strict=False):
        length = haversine(a, b)
        steps = max(1, int(length / _SIDE_LANE_STEP_M))
        for step in range(steps):
            t = (step + 0.5) / steps
            probe = Point(a.lon + (b.lon - a.lon) * t, a.lat + (b.lat - a.lat) * t)
            distance, fraction = distance_to_line(probe, target)
            if distance <= MAX_SIDE_LANE_OFFSET_M and 0.0 < fraction < 1.0:
                beside += length / steps
    return beside


def _ends(line: Sequence) -> set[tuple[float, float]]:
    return {(line[0][0], line[0][1]), (line[-1][0], line[-1][1])} if line else set()


def block_context(
    facts_by_way: Mapping[int, WayFacts],
    tags_by_way: Mapping[int, Mapping[str, str]],
    separate_roads: Collection[int] = (),
    coordinates_by_way: Mapping[int, Sequence] | None = None,
) -> BlockContext:
    """(separate, paired, side_lane): what the ways sharing a block say about
    each other.

    `separate` is the ways one of whose blocks is matched to a way whose bike
    facility OSM maps as its own way (`cycleway*=separate`, or in
    `separate_roads`): the block's protected lane is that way, so none of the
    block's ways takes it (review r2: Irving Street's motor carriageway, beside
    the carriageway OSM marks separate, was rated a track at LTS 1).

    `paired` is the OSM one-way ways sharing a block with an OSM one-way way that
    runs the other way along it: the two carriageways of one road, which
    `routemaker.divided` did not pair (review r2, item 190 row C2).

    `side_lane` is the OSM one-way ways sharing a block with a way OSM maps as
    the road's two-way main carriageway, of a busier class than theirs
    (`_main_rank`): a service lane beside the through lanes, which the block's
    record describes as part of the one road (review r3: K Street NW
    924793627, a tertiary one-way service lane 12 m from the two-way trunk
    centre, was made two-way with two lanes each way, LTS 1 to 3; it has no
    opposite service lane on its block, so it is not `paired`). A one-way way
    of the main road's own class is not one: where a road divides partway
    along a block, its one-way carriageways and its two-way stretch share the
    block (measured: 808 of the 855 ways a class-blind reading caught). Nor is
    one that carries the main road on from its end (`coordinates_by_way`, the
    ways' (lon, lat) lines): a way sharing an end node with a busier main road
    of its block is a side lane only where at least MIN_SIDE_LANE_BESIDE_M of
    it runs beside one (`_beside_m`; gate review: Cedar Avenue 555136043, a
    26 m one-way from Cedar Street NW's end into Maryland, and Water Street
    SW 533041031, the street changing class, were taken for side lanes, the
    first LTS 2 to 3). Without the lines no way is taken for end-on.

    All three are read by `overlay` as the rebuild and the analysis scripts call it,
    so the two cannot drift apart.
    """
    separate_blocks: set[str] = set()
    main_rank: dict[str, int] = {}
    mains: dict[str, list[tuple[int, int]]] = defaultdict(list)
    directions: dict[str, set[bool]] = defaultdict(set)
    for way_id, facts in facts_by_way.items():
        tags = tags_by_way[way_id]
        if way_id in separate_roads or _osm_separate(tags):
            separate_blocks.update(facts.blocks)
        rank = _main_rank(tags)
        if rank is not None:
            for block in facts.blocks:
                main_rank[block] = min(rank, main_rank.get(block, rank))
                mains[block].append((rank, way_id))
        if _oneway_tag(tags):
            reverse = tags.get("oneway") == "-1"
            for block, along in zip(facts.blocks, facts.alongs, strict=False):
                if along is not None:
                    directions[block].add(along != reverse)
    paired_blocks = {block for block, seen in directions.items() if len(seen) == 2}
    separate = frozenset(
        way_id
        for way_id, facts in facts_by_way.items()
        if any(block in separate_blocks for block in facts.blocks)
    )
    paired = frozenset(
        way_id
        for way_id, facts in facts_by_way.items()
        if _oneway_tag(tags_by_way[way_id])
        and any(block in paired_blocks for block in facts.blocks)
    )
    side_lane = set()
    for way_id, facts in facts_by_way.items():
        tags = tags_by_way[way_id]
        rank = HIGHWAY_RANK.get(tags.get("highway", ""))
        if not _oneway_tag(tags) or rank is None:
            continue
        if not any(rank > main_rank.get(block, rank) for block in facts.blocks):
            continue
        if coordinates_by_way is not None and way_id in coordinates_by_way:
            line = coordinates_by_way[way_id]
            busier = {
                main
                for block in facts.blocks
                for main_class, main in mains[block]
                if main_class < rank and main in coordinates_by_way
            }
            ends = _ends(line)
            end_on = any(ends & _ends(coordinates_by_way[main]) for main in busier)
            if end_on and not any(
                _beside_m(line, coordinates_by_way[main]) >= MIN_SIDE_LANE_BESIDE_M
                for main in busier
            ):
                continue
        side_lane.add(way_id)
    return BlockContext(separate, paired, frozenset(side_lane))


def block_count_applies(tags: Mapping[str, str], side_lane: bool = False) -> bool:
    """Whether a block's daily count may stand for the way: not on a slip road,
    which carries a fraction of its parent's traffic (review r1), nor on a side
    lane beside the block's two-way main carriageway (`block_context`), whose
    count, like its lanes, is the main road's."""
    return not is_link(tags) and not side_lane


def aadt_source(match) -> str:
    """What `attr_sources` says supplied the count the classifier read: the
    agency of the count actually used (`pipeline.conflation.Match`), or `none`.
    Review r1: the overlay said the block's agency wherever the block had a
    count, while the classifier used DDOT's on 44% of matched DC ways."""
    if match is None:
        return "none"
    return getattr(match, "agency", None) or getattr(match, "source", None) or "none"
