"""Road layers of the states from Pennsylvania to Maine, and of the Carolinas, read by one table
of fields.

`ROADS` has one entry per layer, by the name it was fetched under (`scripts/
fetch_agency_layer.py --slug`, so the file's own name): which agency it is, which field holds
the posted speed, the lanes and the daily count, and which records are not to be believed.
`scripts/install_reference_data.py --state-layer` reads the files through it. Signal lists are
in `pipeline.agency_signals.STATE_SIGNALS`. docs/SOURCES.md, "State road layers, Pennsylvania to
Maine" and "State road layers, North Carolina to Florida", says why each rule is here.

The rule throughout is that a missing value is better than a wrong one: a filled default is not
a posted limit, and a modeled or averaged figure is not a count, so both are left out.
"""

from __future__ import annotations

import gzip
import json
import math
import re
from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import dataclass, replace
from pathlib import Path

from . import hpms
from .agency_roads import (
    CTDOT_AGENCY,
    GDOT_AGENCY,
    HPMS_AGENCY,
    MAINEDOT_AGENCY,
    NCDOT_AGENCY,
    NYSDOT_AGENCY,
    PENNDOT_AGENCY,
    REPORTED,
    SCDOT_AGENCY,
    VTRANS_AGENCY,
    RoadFacts,
    _int,
    _posted,
    _through_lanes,
    parse_penndot,
    penndot_carriageway,
    penndot_count,
    penndot_layer,
)

Props = Mapping[str, object]


@dataclass(frozen=True)
class Layer:
    """How one layer is read. A field left None is one the layer does not have, or has and
    is not trusted for."""

    agency: str
    # The posted speed, mph, and whether a record's speed is a posted one.
    speed: str | None = None
    posted: Callable[[Props], bool] = lambda p: True
    # The lanes as `RoadFacts.lanes`.
    lanes: Callable[[Props], dict[str, int]] | None = None
    # The road's own id in the layer, kept as the block key.
    key: str | None = None
    # A record read whole by a parser of its own.
    parse: Callable[[Props], RoadFacts | None] | None = None
    # The daily count, the year it was counted, and whether a record is a real count.
    count: str | None = None
    year: str | None = None
    counted: Callable[[Props], bool] = lambda p: True
    # (route, direction) of a record that may count one side of a divided road; None for the
    # whole road's. Where the other side's record beside it is not found, `alone` says what the
    # figure is: 2, one side's, taken twice; 1, the whole road's; 0, unknown, left unread.
    side: Callable[[Props], tuple[str, str] | None] | None = None
    alone: Callable[[Props], int] = lambda p: 2
    # (the street, the record's road code): a street divided under two codes has a record a
    # side that nothing else marks, so one with the other beside it is left unread. The two
    # sides of a route are paired only on one street: on two, each is a one-way street.
    street: Callable[[Props], tuple[str, str] | None] = lambda p: None
    # The counter a figure is from. One on both sides of a road may be either side's half or
    # the whole road's repeated, so neither is read.
    station: str | None = None
    # (the road, where the record starts on it) in a layer that starts a new record wherever
    # anything about a road changes: neighbors that say the same are joined (`joined`).
    place: Callable[[Props], tuple[str, float]] | None = None
    # Terms the owner has not accepted: installed only with `--accept-terms`.
    terms: str | None = None


# The layer's own page states no terms.
UNSTATED = "the agency states no terms for it, and the owner has not confirmed its use"


def _text(value: object) -> str:
    return str(value or "").strip()


def two_way(count: int) -> dict[str, int]:
    """Lanes recorded for both directions together, as VDOT's undivided roads are."""
    return {"total": count + count % 2, "composite": count}


def one_side(count: int) -> dict[str, int]:
    """Lanes recorded for one carriageway or a one-way street, as PennDOT's are."""
    return {"total": count * 2}


# -- Pennsylvania

# `JURIS` 4 (local roads, all of class 7) is 25 mph on all 168,293 records, and 3 on
# 8,051 of 8,072: a filled default, not a posted limit.
PENNDOT_POSTED_JURISDICTIONS = frozenset({"1", "2", "5"})


def _penndot(properties: Props) -> RoadFacts | None:
    """`parse_penndot`, less the speeds PennDOT filled in for local roads."""
    if (
        penndot_layer(properties) == "admin"
        and _text(properties.get("JURIS")) not in PENNDOT_POSTED_JURISDICTIONS
    ):
        return None
    return parse_penndot(properties)


def _penndot_side(properties: Props) -> tuple[str, str] | None:
    direction = penndot_carriageway(properties)
    return (_text(properties.get("ST_RT_NO")), direction) if direction else None


# -- New York (NYSDOT)

NY_STATE_LIMIT = 55
NY_THROUGH_CLASSES = ("Interstate", "Expressway", "Principal")


def _ny_posted(properties: Props) -> bool:
    """New York's 55 is also what the law sets where nothing is posted, so in town, off the
    through roads, it is left out (as PennDOT's is, `agency_roads.PENNDOT_UNPOSTED_MPH`)."""
    road = _text(properties.get("Functional_Class"))
    if _text(properties.get("Roadway_Type")) not in ("Road", "Route"):
        return False
    return (
        _int(properties.get("Posted_Speed_Limit_MPH")) != NY_STATE_LIMIT
        or "Urban" not in road
        or any(word in road for word in NY_THROUGH_CLASSES)
    )


def _ny_lanes(properties: Props) -> dict[str, int]:
    """Side 1 of a divided road has only primary lanes, side 2 only reverse ones; an undivided
    road has both, or only primary ones where it is one-way."""
    if _text(properties.get("Roadway_Type")) not in ("Road", "Route"):
        return {}
    primary = _through_lanes(properties.get("Travel_Lanes_Pr_Dir"))
    reverse = _through_lanes(properties.get("Travel_Lanes_NonPr_Dir"))
    side = _text(properties.get("Direction"))[:1]
    if side == "1" or (side == "0" and _text(properties.get("One_Way")) == "T"):
        return one_side(primary) if primary else {}
    if side == "2":
        return one_side(reverse) if reverse else {}
    return two_way(primary + reverse) if side == "0" and primary and reverse else {}


# -- New Hampshire, Vermont and Maine: which side of a divided road a count is. With no other
# side beside it, only an interstate's is taken twice: on other roads a side alone is as often
# the whole road's figure (the Spaulding Turnpike) or a one-way street's (Union St, Rockland).


def _nh_side(properties: Props) -> tuple[str, str] | None:
    """A "Major DC" record counts its own side; a "Minor DC" one the whole road."""
    kind = _text(properties.get("dual_carriageway_descr"))
    if not kind.startswith("Major"):
        return None
    route = _text(properties.get("route_id"))[:-1]
    return route, "S" if "Non-Inventory" in kind else "N"


def _nh_alone(properties: Props) -> int:
    return 2 if _text(properties.get("street")).startswith("Interstate") else 0


def _vt_side(properties: Props) -> tuple[str, str] | None:
    """The limited-access layer's sides are `I089` and `I089-S`; a ramp is itself."""
    if _text(properties.get("RouteType")) == "RAMP":
        return None
    route, _dash, other = _text(properties.get("ETE_ID")).partition("-")
    return route, "S" if other else "N"


# A count station of one direction: `I089-NB-10-2`, `R084_EB`.
VT_ONE_WAY_STATION = re.compile(r"[-_][NSEW]B(-|$)")


def _vt_alone(properties: Props) -> int:
    """The layer also holds a few whole-road figures (US 7 at Clarendon), told by a station that
    names no direction."""
    route = _text(properties.get("ETE_ID"))
    if route.startswith("I"):
        return 2
    one_way = VT_ONE_WAY_STATION.search(_text(properties.get("ATRStation")))
    return 0 if one_way or "-" in route else 1


def _me_side(properties: Props) -> tuple[str, str]:
    """A route's other side has a direction at the end of its code: `0202S` beside `0202X`,
    `025BE` beside `0025B`. Where both sides have one (`0195E`, `0195W`), east is the main."""
    code = _text(properties.get("prirtecode"))
    other = code[-1:] in ("N", "S", "E", "W") and _me_bound(properties) not in ("NB", "EB")
    return code.rstrip("NSEWX").lstrip("0"), "S" if other else "N"


def _me_bound(properties: Props) -> str:
    """The direction a route's name gives one side of it (`US 202 SB`), or ""."""
    last = _text(properties.get("prirtename"))[-3:]
    return last[1:] if last in (" NB", " SB", " EB", " WB") else ""


def _me_alone(properties: Props) -> int:
    """`ST RTE 22S` may be a one-way or a two-way street; a route in its main direction alone is
    a two-way road."""
    if _text(properties.get("prirtename")).startswith("INT "):
        return 2
    return 0 if _me_bound(properties) or _me_side(properties)[1] == "S" else 1


# What tells the sides of one street apart in its name: `N WASHINGTON ST`, `BROADWAY WB`.
ME_STREET_SIDE = re.compile(r"^[NSEW] | [NSEW]B$")


def _me_street(properties: Props) -> tuple[str, str] | None:
    street = ME_STREET_SIDE.sub("", _text(properties.get("strtname")))
    town = _text(properties.get("townname"))
    return (f"{street}, {town}", _text(properties.get("prirtecode"))) if street else None


# -- North Carolina and South Carolina

NC_UNBUILT, NC_REST_AREA = "9", "81"
# A speed's `SpeedLimitID` is the number of its traffic ordinance. The others are "Statutory" (no
# ordinance on file, so filled as 35 in a town and 55 outside) and "3rd Party (from photo)".
NC_ORDINANCE = re.compile(r"\d+")


def _nc_open(properties: Props) -> bool:
    return _text(properties.get("RouteClass")) not in (NC_UNBUILT, NC_REST_AREA)


def _nc_posted(properties: Props) -> bool:
    ordinance = NC_ORDINANCE.fullmatch(_text(properties.get("SpeedLimitID")))
    return bool(ordinance) and _nc_open(properties)


def _nc_lanes(properties: Props) -> dict[str, int]:
    """On a divided or one-way road the lanes are one direction's, on any other both together.
    Local streets off the state system are left out: of 228,000 two-way ones, 146,000 say 2 and
    the rest 1."""
    local = (_int(properties.get("FuncClass")) or hpms.LOCAL) >= hpms.LOCAL
    if not _nc_open(properties) or (local and properties.get("RouteMaintCode") != "System"):
        return {}
    count = _through_lanes(properties.get("ThruLaneCount"))
    if not count:
        return {}
    return one_side(count) if properties.get("TravelDirection") == "One-way" else two_way(count)


def _nc_counted(properties: Props) -> bool:
    """A divided road's count is on its inventory side and is the whole road's. The other side has
    one only where it is a street of its own (a `Couplet`); the few others may be either."""
    main = _text(properties.get("RouteInventory")) in ("0", "8")
    return _nc_open(properties) and (main or properties.get("FcltyType") == "Couplet")


# South Carolina's speeds under this are on a seventh of a mile each (school drives and zones).
SC_LOWEST_MPH = 25


def _sc_lanes(properties: Props) -> dict[str, int]:
    """The lanes left and right of the centerline; a one-way street has none on its left."""
    total = _through_lanes(properties.get("Total_Lane"))
    if not total:
        return {}
    return two_way(total) if _int(properties.get("Lanes_L")) else one_side(total)


# What `_nc_counted` and `agency_roads.ramp_count` read of a count beside its figure and year.
COUNT_FIELDS = ("RouteClass", "RouteInventory", "FcltyType")

NC_TERMS = "NCDOT states no license, only that it is not liable for errors"
SC_TERMS = "SCDOT states no license for it, and its website's terms forbid reuse without permission"

CAROLINAS: dict[str, Layer] = {
    # North Carolina: one layer for all. Blank is not known.
    "ncdot-roads": Layer(
        NCDOT_AGENCY,
        speed="SpeedLimit",
        posted=_nc_posted,
        lanes=_nc_lanes,
        count="AADT",
        year="AadtDate",
        counted=_nc_counted,
        place=lambda p: (_text(p.get("RouteID")), float(p.get("BeginMp1") or 0)),
        terms=NC_TERMS,
    ),
    # South Carolina: lanes and counts are both directions together, on a divided road too.
    "scdot-speed": Layer(
        SCDOT_AGENCY,
        speed="Regulatory",
        posted=lambda p: (_int(p.get("Regulatory")) or 0) >= SC_LOWEST_MPH,
        key="RouteLRS",
        terms=SC_TERMS,
    ),
    "scdot-lanes": Layer(SCDOT_AGENCY, lanes=_sc_lanes, key="RouteLRS", terms=SC_TERMS),
    "scdot-aadt": Layer(SCDOT_AGENCY, count="FactoredAA", year="FactoredA1", terms=SC_TERMS),
    **{f"hpms-{state}": Layer(HPMS_AGENCY) for state in ("nc", "sc")},
}


# -- Georgia and Florida


def _ga_counted(properties: Props) -> bool:
    """Georgia's 2025 federal sections mark each figure A or B in `aadt_vt`, which no public page
    explains. Measured 2027-01-02: 74% of the B figures are last year's times 1.01, 1.00, 1.02 or
    1.03, and the A ones follow no factor, so A is the year's own count and B one grown from an
    older count. A ramp, and a road by class a local one, is left out."""
    return (
        properties.get("aadt_vt") == "A"
        and _text(properties.get("facility_type")) in (HPMS_ONE_WAY, HPMS_TWO_WAY)
        and (_int(properties.get("f_system")) or hpms.LOCAL) < hpms.LOCAL
    )


@dataclass(frozen=True)
class FloridaStreets:
    """A Florida county's or city's street file, read for the speed limit only, as Lee's and
    Sarasota's are (`agency_roads.parse_fl_county`): `REPORTED`, so it fills a street of its own
    name that neither FDOT nor OSM gives a limit. `kept` says whether a record's figure is one
    that agreed with OSM's and FDOT's limits on 70% or more of the miles matched, and not a
    default (docs/SOURCES.md, "Florida county and city street files")."""

    agency: str
    speed: str
    name: str
    road_class: str | None
    kept: Callable[[Props, int], bool]

    def parse(self, properties: Props) -> RoadFacts | None:
        speed = _posted(properties.get(self.speed))
        if speed is None or not self.kept(properties, speed):
            return None
        return RoadFacts(
            agency=self.agency,
            name=_text(properties.get(self.name)) or None,
            speed_mph={REPORTED: speed},
            functional_class=_text(properties.get(self.road_class)) or None,
        )


def _miami_dade(properties: Props, speed: int) -> bool:
    """30 is on nine in ten local streets (`CLASS` 5) with a figure: a default there. On the
    larger streets 30 and 40 agree, and 35 and 45 do not."""
    road = _text(properties.get("CLASS"))
    if _text(properties.get("MAINTCODE")) == "SR":
        return False  # FDOT's own layer has the state roads
    return speed in (30, 40) if road in ("2", "3", "4") else road == "5" and speed == 25


def _palm_beach(properties: Props, speed: int) -> bool:
    """25 is the towns' default, 35 the private roads' and the Indian Trail district's, and 35
    agrees on half the miles of the rest."""
    keeper = _text(properties.get("RESP_AUTH"))
    return speed in {"COUNTY": (30, 40, 45, 50), "MUN": (30, 40, 45)}.get(keeper, ())


FLORIDA_STREETS = {
    # "Posted Speed Limit": the county's list by name, of its larger roads, with no default.
    "hillsborough-posted-speed": FloridaStreets(
        "fl-hillsborough", "Speed_Limi", "STREET", None, lambda p, speed: speed >= 25
    ),
    "miami-dade-streets": FloridaStreets(
        "fl-miami-dade", "SPEEDLIMIT", "SNAME", "CLASS", _miami_dade
    ),
    "palm-beach-streets": FloridaStreets(
        "fl-palm-beach", "SPEED_LIM", "STREET", "FUNC_CLASS", _palm_beach
    ),
    # 25 is on 62% of the city's rows.
    "orlando-streets": FloridaStreets(
        "fl-orlando", "Speed", "FullStreetName", "RoadClass", lambda p, speed: 30 <= speed <= 50
    ),
    # 30 is Florida's own limit where no sign says another (Fla. Stat. 316.183(2)), so on a
    # residential street it may be no sign's.
    "st-pete-streets": FloridaStreets(
        "fl-st-pete",
        "SPEEDLIMIT",
        "FULLNAME",
        "ROADTYPE",
        lambda p, speed: 25 <= speed <= 45 and (speed, p.get("ROADTYPE")) != (30, "RESIDENTIAL"),
    ),
}

GEORGIA_FLORIDA = {
    # Georgia DOT's counts of 2025 in the federal file, both directions together.
    "gdot-hpms-counts-2025": Layer(
        GDOT_AGENCY, count="aadt", year="data_year", counted=_ga_counted
    ),
    # The same department's 2023 figures, as the Atlanta Regional Commission republished them:
    # whole state, both directions together. Its copy of the posted speeds is not read: the
    # federal file has the same ones.
    "gdot-aadt-2023": Layer(
        GDOT_AGENCY,
        count="AADT",
        year="YEAR",
        counted=lambda p: p.get("Statistics_Type") == "Actual" and p.get("LOC_ERROR") == "NO ERROR",
        terms=UNSTATED,
    ),
    # Georgia's 2024 report: the 2025 one has no count on local roads.
    "hpms-ga": Layer(HPMS_AGENCY),
    **{name: Layer(file.agency, parse=file.parse) for name, file in FLORIDA_STREETS.items()},
}


ROADS: dict[str, Layer] = {
    # Pennsylvania.
    "penndot-roadwaysegments": Layer(PENNDOT_AGENCY, parse=_penndot),
    "penndot-roadwayadmin": Layer(PENNDOT_AGENCY, parse=_penndot),
    "penndot-roadwayshoulder": Layer(PENNDOT_AGENCY, parse=_penndot),
    "penndot-pennsylvanialocalroads": Layer(PENNDOT_AGENCY, parse=_penndot),
    "penndot-roadwaytraffic": Layer(
        PENNDOT_AGENCY, count="CUR_AADT", year="BASE_ADT_YR", side=_penndot_side
    ),
    # New Jersey: 0 is not counted. Its centerline speeds are one figure per road class in two
    # counties, so they are not read.
    "njdot-aadt": Layer("njdot", count="CURRENT_AA", year="CURRENT_YE"),
    # New York. Both sides of a divided road repeat the whole road's count.
    "nysdot-roadway": Layer(
        NYSDOT_AGENCY,
        speed="Posted_Speed_Limit_MPH",
        posted=_ny_posted,
        lanes=_ny_lanes,
        key="Route_ID",
        count="AADT_Current_Estimate",
        year="AADT_Last_Actual_Count_Year",
        counted=lambda p: bool(_int(p.get("AADT_Last_Actual_Count_Year"))),
        terms="the New York State Terms of Use are a contract, and the user indemnifies the State",
    ),
    # Connecticut. COMB is both directions; LOG and REV repeat one side on the same line.
    "ctdot-speed": Layer(CTDOT_AGENCY, speed="SpeedLimit", key="RouteID"),
    "ctdot-aadt": Layer(
        CTDOT_AGENCY,
        count="AADT_AADT_VALUE",
        year="AADT_AADT_YEAR",
        counted=lambda p: p.get("AADT_IIT_X_SECT") == "COMB",
    ),
    # Vermont. A speed with no certificate is a filled default (each of the 3,012 equals
    # `SPEED_LIMIT_DEFAULT`), and a school or seasonal zone is not the everyday limit. Status A
    # is a count, E one grown from a count of the section in the last six years (its year not
    # given); the others are averages of neighbors or class defaults.
    "vtrans-speed": Layer(
        VTRANS_AGENCY,
        speed="SPEED_LIMIT",
        posted=lambda p: bool(_text(p.get("CERT_NO"))) and not _text(p.get("RECURRENT_SPEED_ZONE")),
        key="TWN_LR",
        terms=UNSTATED,
    ),
    "vtrans-aadt-other": Layer(
        VTRANS_AGENCY,
        count="AADT",
        counted=lambda p: p.get("Status") in ("A", "E"),
        terms=UNSTATED,
    ),
    "vtrans-aadt-limited": Layer(
        VTRANS_AGENCY,
        count="AADT",
        counted=lambda p: p.get("Status") in ("A", "E"),
        side=_vt_side,
        alone=_vt_alone,
        terms=UNSTATED,
    ),
    # New Hampshire: the estimates repeat (93 a day on 21,614 local segments). `aadt_curr_year`
    # is the year the figure was brought up to, not the year counted, so it is not read.
    "nhdot-roads": Layer(
        "nhdot",
        count="aadt",
        counted=lambda p: _text(p.get("aadt_source")).startswith("State or Local - Actual Count"),
        side=_nh_side,
        alone=_nh_alone,
        station="counter_id",
        terms=UNSTATED,
    ),
    # Maine: an unposted road has no speed; `aadt_type` E is an estimate.
    "mainedot-roads": Layer(
        MAINEDOT_AGENCY,
        speed="speed_lim",
        posted=lambda p: p.get("speedsrc") == "Posted",
        key="prirtecode",
        count="faadt",
        counted=lambda p: p.get("aadt_type") == "A",
        side=_me_side,
        alone=_me_alone,
        street=_me_street,
        terms=UNSTATED,
    ),
    # The states' own reports to the federal government: lanes on the main roads, and speeds.
    **{f"hpms-{state}": Layer(HPMS_AGENCY) for state in "nj ny ct ri ma vt nh me".split()},
    **CAROLINAS,
    **GEORGIA_FLORIDA,
}


def slug(path: str | Path) -> str:
    """The layer a file holds, by its name: `ctdot-speed.geojson.gz` is `ctdot-speed`."""
    return Path(path).name.split(".")[0]


def road_facts(name: str, properties: Props) -> RoadFacts | None:
    """One record of the road layer `name` as `RoadFacts`; None with nothing to read."""
    layer = ROADS[name]
    if layer.parse:
        return layer.parse(properties)
    speed = _posted(properties.get(layer.speed)) if layer.speed else None
    if speed and not layer.posted(properties):
        speed = None
    lanes = layer.lanes(properties) if layer.lanes else {}
    if speed is None and not lanes:
        return None
    return RoadFacts(
        agency=layer.agency,
        speed_mph={"posted": speed} if speed else {},
        lanes=lanes,
        block_key=_text(properties.get(layer.key)) or None,
    )


def contest(name: str, properties: Props, facts: RoadFacts) -> str:
    """The layer a record's blocks are matched in (`conflation.road_facts_by_way`). PennDOT's
    are named as `--penndot` names them. The other states' share one, and the federal sections
    another (`hpms_blocks`), so a build matches two layers more, not one per file."""
    if name.startswith("penndot-"):
        return "-".join(["penndot", penndot_layer(properties) or "", *sorted(facts.shoulder_ft)])
    if name in FLORIDA_STREETS:
        return facts.agency  # drawn on the state's roads too, as Lee's and Sarasota's are
    return "state-roads"


def count_of(name: str, properties: Props) -> int | None:
    """The record's own daily figure, whether or not it is a real count; None for zero."""
    count = _int(properties.get(ROADS[name].count))
    return count if count and count > 0 else None


def both_ways(
    name: str, properties: Props, opposite: float | None = None, near_other: bool = False
) -> tuple[int, int | None] | None:
    """A record's daily count both directions together and its year; None where it is not a
    real count, or where it cannot be told which it is.

    `opposite` is the count of the other side's record beside this one, where there is one: one
    side's count has it added, or is read by `Layer.alone` without it. `near_other` is whether
    the other side's line runs near but not beside, which leaves a figure otherwise read as
    the whole road's unread rather than guessed."""
    layer = ROADS[name]
    count = count_of(name, properties)
    if count is None or not layer.counted(properties):
        return None
    if name == "penndot-roadwaytraffic":
        return penndot_count(properties, opposite)
    if layer.side and layer.side(properties):
        sides = layer.alone(properties)
        if opposite is not None:
            count += round(opposite)
        elif sides == 0 or (sides == 1 and near_other):
            return None
        else:
            count *= sides
    return count, (_int(properties.get(layer.year)) or None) if layer.year else None


# -- the federal sections (HPMS)

# Maine reports a speed on its unposted roads too (25 on 118 miles, 45 on 86), so its speeds
# come from MaineDOT's own layer, which says which are posted.
HPMS_NO_SPEED = frozenset({"me"})
HPMS_ONE_WAY, HPMS_TWO_WAY = "1", "2"
STATE_OWNED = "1"
RURAL = ("", "99999")
# Three in four of North Carolina's reported 35s and 84% of its 55s have no ordinance behind them
# (`_nc_posted`), and the file doesn't say which.
NC_FILLED = frozenset({35, 55})


def _hpms_speed(state: str, section: Props) -> int | None:
    speed = _posted(section.get("speed_limit"))
    if speed is None or speed % 5 or state in HPMS_NO_SPEED:
        return None
    # Rhode Island's town roads are 25 on nine miles in ten, rural ones too, where the law's
    # own default is higher: a filled default.
    if state == "ri" and speed == 25 and _text(section.get("ownership")) != STATE_OWNED:
        return None
    if state == "nc" and speed in NC_FILLED:
        return None
    if (
        state == "ny"
        and speed == NY_STATE_LIMIT
        and _text(section.get("urban_id")) not in RURAL
        and (_int(section.get("f_system")) or hpms.LOCAL) > 3
    ):
        return None  # see `_ny_posted`
    return speed


def hpms_facts(state: str, section: Props) -> RoadFacts | None:
    """One federal section as `RoadFacts`, or None. Local roads (class 7) are left out: their
    lanes and speeds are figures filled in for a whole class. Both only fill a gap: a speed is
    `REPORTED`, and `agency_roads.aggregate` marks lanes that only these sections give."""
    kind = _text(section.get("facility_type"))
    if kind in hpms.FACILITY_TYPES_OUT:
        return None
    if (_int(section.get("f_system")) or hpms.LOCAL) >= hpms.LOCAL:
        return None
    speed = _hpms_speed(state, section)
    # `through_lanes` is both directions together, on a divided road too.
    count = _through_lanes(section.get("through_lanes"))
    lanes: dict[str, int] = {}
    if count and kind in (HPMS_ONE_WAY, HPMS_TWO_WAY):
        lanes = one_side(count) if kind == HPMS_ONE_WAY else two_way(count)
    if speed is None and not lanes:
        return None
    return RoadFacts(agency=HPMS_AGENCY, speed_mph={REPORTED: speed} if speed else {}, lanes=lanes)


def hpms_blocks(name: str, sections: Iterable[Props]) -> Iterator[dict]:
    """`roadway.json` rows from one state's federal sections, neighbors of one road that say
    the same joined, so a road is a few lines and not one every tenth of a mile."""
    state = name.removeprefix("hpms-")
    kept = []
    texts: dict[str, str] = {}
    for section in sections:
        facts = hpms_facts(state, section)
        if facts is None or not section.get("line"):
            continue
        said = json.dumps(facts.to_json(), separators=(",", ":"))
        route = _text(section.get("route_id"))
        kept.append(
            (
                texts.setdefault(route, route),
                hpms._begin(section),
                texts.setdefault(said, said),
                hpms._packed(section["line"]),
            )
        )
    for made, (said, line) in enumerate(_lines(kept)):
        yield {
            "id": f"{name}-{made}",
            "coordinates": line,
            "facts": json.loads(said),
            "layer": "state-hpms",
        }


def _lines(kept: list[tuple]) -> Iterator[tuple[str, list]]:
    """(what it says, its line) for `kept`'s (road, start, what it says, packed line parts), with
    neighbors of one road that say the same joined."""
    kept.sort(key=lambda s: s[:3])
    key = line = None
    for road, _begin, said, parts in kept:
        for part in map(hpms._unpacked, parts):
            if line and key == (road, said) and math.dist(line[-1], part[0]) < hpms.JOIN_DEG:
                line.extend(part[1:])
                continue
            if line:
                yield key[1], line
            key, line = (road, said), part
    if line:
        yield key[1], line


def joined(
    name: str, features: Iterable[Props], says: Callable[[Props], dict | None]
) -> Iterator[tuple[dict, list]]:
    """(what it says, its line) for a layer with a `Layer.place`; `says` gives None for a record
    with nothing to read."""
    kept = []
    texts: dict[str, str] = {}
    for feature in features:
        properties = feature.get("properties") or {}
        found = says(properties)
        if found is None or not feature.get("geometry"):
            continue
        said = json.dumps(found, separators=(",", ":"))
        road, begin = ROADS[name].place(properties)
        line = hpms._packed(feature["geometry"])
        kept.append((texts.setdefault(road, road), begin, texts.setdefault(said, said), line))
    for said, line in _lines(kept):
        yield json.loads(said), line


def joined_blocks(name: str, features: Iterable[Props]) -> Iterator[dict]:
    """`roadway.json` rows from a layer with a `Layer.place`."""

    def says(properties: Props) -> dict | None:
        facts = road_facts(name, properties)
        return replace(facts, block_key=None).to_json() if facts else None

    for made, (facts, line) in enumerate(joined(name, features, says)):
        yield {
            "id": f"{name}-{made}",
            "coordinates": line,
            "facts": facts,
            "layer": "state-roads",
        }


def joined_counts(name: str, features: Iterable[Props]) -> Iterator[dict]:
    """Its real counts as the layer's own records, joined, with only the fields a count needs."""
    layer = ROADS[name]
    fields = (layer.count, layer.year, *COUNT_FIELDS)

    def says(properties: Props) -> dict | None:
        if count_of(name, properties) is None or not layer.counted(properties):
            return None
        return {field: properties[field] for field in fields if field in properties}

    for made, (properties, line) in enumerate(joined(name, features, says)):
        yield {
            "properties": {"OBJECTID": made, **properties},
            "geometry": {"type": "LineString", "coordinates": line},
        }


def hpms_sections(path: str | Path) -> Iterator[dict]:
    """The sections `scripts/fetch_hpms.py` stored, one at a time."""
    with gzip.open(path, "rt", encoding="utf-8") as lines:
        yield from map(json.loads, lines)
