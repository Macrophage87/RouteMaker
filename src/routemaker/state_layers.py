"""Road layers of the states from Pennsylvania to Maine, read by one table of fields.

`ROADS` has one entry per layer, by the name it was fetched under (`scripts/
fetch_agency_layer.py --slug`, so the file's own name): which agency it is, which field holds
the posted speed, the lanes and the daily count, and which records are not to be believed.
`scripts/install_reference_data.py --state-layer` reads the files through it. Signal lists are
in `pipeline.agency_signals.STATE_SIGNALS`. docs/SOURCES.md, "State road layers, Pennsylvania to
Maine", says why each rule is here.

The rule throughout is that a missing value is better than a wrong one: a filled default is not
a posted limit, and a modeled or averaged figure is not a count, so both are left out.
"""

from __future__ import annotations

import gzip
import json
import math
import re
from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import dataclass
from pathlib import Path

from . import hpms
from .agency_roads import (
    CTDOT_AGENCY,
    HPMS_AGENCY,
    MAINEDOT_AGENCY,
    NYSDOT_AGENCY,
    PENNDOT_AGENCY,
    REPORTED,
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
    # Terms the owner has not accepted: installed only with `--accept-terms`.
    terms: str | None = None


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


# -- New Hampshire, Vermont and Maine: which side of a divided road a count is


def _nh_side(properties: Props) -> tuple[str, str] | None:
    """A "Major DC" record counts its own side; a "Minor DC" one the whole road."""
    kind = _text(properties.get("dual_carriageway_descr"))
    if not kind.startswith("Major"):
        return None
    route = _text(properties.get("route_id"))[:-1]
    return route, "S" if "Non-Inventory" in kind else "N"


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
    one_way = VT_ONE_WAY_STATION.search(_text(properties.get("ATRStation")))
    return 2 if one_way or "-" in _text(properties.get("ETE_ID")) else 1


def _me_other_side(properties: Props) -> bool:
    """Whether a route code is the southbound or westbound side's: `0202S`, `0495W`."""
    return _text(properties.get("prirtecode"))[-1:] in ("S", "W")


def _me_alone(properties: Props) -> int:
    """`US 202 SB` is one side of a divided road; `ST RTE 22S` may be a one-way or a two-way
    street; and a route in its main direction alone is a two-way road."""
    if not _me_other_side(properties):
        return 1
    return 2 if _text(properties.get("prirtename"))[-3:] in (" SB", " WB") else 0


def _me_side(properties: Props) -> tuple[str, str] | None:
    code = _text(properties.get("prirtecode"))
    if code.isdigit():  # a town road's number: never divided
        return None
    route = (code[:-1] if code[-1:] in ("S", "W", "N", "E", "X") else code).lstrip("0")
    return route, "S" if _me_other_side(properties) else "N"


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
    # Vermont. A school or seasonal zone is not the everyday limit. Status A is a count, E one
    # grown from a count of the section in the last six years (its year not given); the others
    # are averages of neighbors or class defaults.
    "vtrans-speed": Layer(
        VTRANS_AGENCY,
        speed="SPEED_LIMIT",
        posted=lambda p: not _text(p.get("RECURRENT_SPEED_ZONE")),
        key="TWN_LR",
    ),
    "vtrans-aadt-other": Layer(
        VTRANS_AGENCY, count="AADT", counted=lambda p: p.get("Status") in ("A", "E")
    ),
    "vtrans-aadt-limited": Layer(
        VTRANS_AGENCY,
        count="AADT",
        counted=lambda p: p.get("Status") in ("A", "E"),
        side=_vt_side,
        alone=_vt_alone,
    ),
    # New Hampshire: the estimates repeat (93 a day on 21,614 local segments). `aadt_curr_year`
    # is the year the figure was brought up to, not the year counted, so it is not read.
    "nhdot-roads": Layer(
        "nhdot",
        count="aadt",
        counted=lambda p: _text(p.get("aadt_source")).startswith("State or Local - Actual Count"),
        side=_nh_side,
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
    ),
    # The states' own reports to the federal government: lanes on the main roads, and speeds.
    **{f"hpms-{state}": Layer(HPMS_AGENCY) for state in "nj ny ct ri ma vt nh me".split()},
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


def _hpms_speed(state: str, section: Props) -> int | None:
    speed = _posted(section.get("speed_limit"))
    if speed is None or speed % 5 or state in HPMS_NO_SPEED:
        return None
    # Rhode Island's town roads are 25 on nine miles in ten, rural ones too, where the law's
    # own default is higher: a filled default.
    if state == "ri" and speed == 25 and _text(section.get("ownership")) != STATE_OWNED:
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
    lanes and speeds are figures filled in for a whole class. A speed is `REPORTED`: it fills
    a gap in OSM's and never replaces a posted one."""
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
    kept.sort(key=lambda s: s[:3])
    made = 0
    key = line = None

    def row() -> dict:
        return {
            "id": f"{name}-{made}",
            "coordinates": line,
            "facts": json.loads(key[1]),
            "layer": "state-hpms",
        }

    for route, _begin, said, parts in kept:
        for part in map(hpms._unpacked, parts):
            if line and key == (route, said) and math.dist(line[-1], part[0]) < hpms.JOIN_DEG:
                line.extend(part[1:])
                continue
            if line:
                yield row()
                made += 1
            key, line = (route, said), part
    if line:
        yield row()


def hpms_sections(path: str | Path) -> Iterator[dict]:
    """The sections `scripts/fetch_hpms.py` stored, one at a time."""
    with gzip.open(path, "rt", encoding="utf-8") as lines:
        yield from map(json.loads, lines)
