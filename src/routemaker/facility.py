"""What kind of bicycle facility a way is, in the owner's four classes.

The owner, 2026-09-27: "Also, show and perfer protected bike lanes and off road
bike paths. They should get a bump for routing: Basically the preference goes
here: Off-road bike lanes > Protected Bike Lanes >> Marked Bike Lanes >
Ordinary Streets. Sharrows don't count as anything." And earlier the same day:
"We might also want a separate category for traffic free paths." And: "There
are a couple roads like beach drive in Montgomery County that are closed to car
traffic on the weekends. These should be considered off road paths then. (most
of beach drive in DC is closed to car traffic permanantly)"

So there are four classes, and "traffic-free path" is the first of them:

- `path`: a trail-class way a bicycle may ride that runs away from motor
  traffic, and a road closed to motor vehicles outright (the car-free parts of
  Beach Drive in DC, the Capitol grounds drives, Pyrite Mine Road). A road
  closed only at set times is the road it is otherwise, and counts as a path
  only for a ride inside the closure (`car_free_when`, read at request time).
- `protected`: a cycle track on the roadway (`cycleway*=track`), a painted
  lane with a physical separation tagged (`cycleway*:separation=flex_post`,
  `kerb`, ...), and a trail-class way that is the separately mapped facility
  beside a road: tagged as a sidewalk designated for bicycles, `is_sidepath`,
  a physical `separation*` from the road, or lying along a road that says (or is
  taken to say, `roads_with_own_track`) its facility is mapped `separate`
  (`beside_separate_road`, found by geometry at the rebuild) unless the way is a
  trail named for itself (Rock Creek Trail beside Rock Creek and Potomac
  Parkway). DC maps most of its protected lanes that last way.
- `lane`: a painted lane (`lane`, `opposite_lane`, `buffered_lane`); a
  painted buffer is still paint.
- `none`: everything else, sharrows (`shared_lane`) and bus lanes shared with
  buses included, sidewalks a bicycle may merely use, and any way a bicycle may
  not ride.

A road's cycleway is read the way the stress classifier reads it
(`tags.cycleway_provision`): the worst direction a rider may be made to use, so
a one-sided lane on a two-way street is no facility for the other direction and
the way is scored as the weaker.

This is the single source of truth: the rebuild writes it onto
`segment.facility`, which the route breakdown and the facility tiles read, and
hands it to the tag transform (`rm:facility`), which is where routing is made
to prefer it.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Collection, Iterable, Sequence
from enum import StrEnum
from typing import NamedTuple

from .classes import MOTOR_ONLY_HIGHWAY, TRAIL_CLASS_HIGHWAY
from .geo import area_projection
from .ridetime import closed_settings
from .tags import (
    CYCLEWAY_KEYS,
    PERMISSIVE_ACCESS,
    SIDES,
    _directions,
    cycleway_sides,
    is_oneway,
    narrow_access_lists,
    open_to_buses,
)


class Facility(StrEnum):
    PATH = "path"
    PROTECTED = "protected"
    LANE = "lane"
    NONE = "none"


FACILITIES = tuple(f.value for f in Facility)

# `bicycle` values that let a bicycle ride a way whose class does not by default.
BICYCLE_ALLOWED = frozenset({"yes", "designated", "permissive", "official"})

# The trail classes Valhalla's own transform opens to a bicycle with no bicycle
# tag (upstream graph.lua's highway table, `bike_forward = "true"`).
TRAIL_OPEN_BY_DEFAULT = frozenset({"cycleway", "path"})

# Values of the access keys that say no more than "the public may use it".
_PERMISSIVE_ACCESS = frozenset({"yes", "permissive", "designated", "official", "public"})

# Physical separation between a lane and the traffic beside it. Paint of any
# kind (`buffer`, `solid_line`, `dashed_line`) is not in it.
PHYSICAL_SEPARATION = frozenset(
    {
        "flex_post",
        "bollard",
        "kerb",
        "planter",
        "jersey_barrier",
        "concrete_barrier",
        "fence",
        "guard_rail",
        "parking_lane",
        "vertical_panel",
        "hedge",
        "tree_row",
        "yes",
    }
)
SEPARATION_KEYS = (
    "cycleway:left:separation",
    "cycleway:right:separation",
    "cycleway:both:separation",
    "cycleway:separation",
)
# The keys that speak for one side's separation, most specific first: the side's
# own key, then `:both`, then the bare key (the precedence `tags.CYCLEWAY_SIDE_KEYS`
# keeps for the lane itself).
SIDE_SEPARATION_KEYS = {
    side: (f"cycleway:{side}:separation", "cycleway:both:separation", "cycleway:separation")
    for side in SIDES
}
TRAIL_SEPARATION_KEYS = ("separation", "separation:left", "separation:right", "separation:both")

SIDEWALK = "sidewalk"
# Trail-class ways that cross a road rather than leave it: a marked crossing,
# or the refuge in the middle of one. They are part of the street they cross,
# not an off-road path (PUBLIC-TILES review, 2026-09-28: 3,328 footway=crossing
# and 233 footway=traffic_island ways in the region open to bicycles were
# counted as paths) - with one exception: a crossing signed for bicycles
# (`bicycle=designated`) carries a trail across the road, and stays the
# trail's, as `highway=cycleway` + `cycleway=crossing` does (correctness
# review, 2026-09-28). An island is never the trail's.
CROSSING_KEYS = ("footway", "path", "cycleway")
CROSSING = "crossing"
TRAFFIC_ISLAND = "traffic_island"

# The keys that close a road to motor traffic, outright or at set times.
MOTOR_KEYS = ("motor_vehicle", "motorcar")


def _physical(value: str | None) -> bool:
    return bool(value) and any(part.strip() in PHYSICAL_SEPARATION for part in value.split(";"))


def _unrestricted(tags: dict[str, str], keys: Sequence[str]) -> bool:
    return all(tags.get(key) is None or tags[key] in _PERMISSIVE_ACCESS for key in keys)


def physically_closed(tags: dict[str, str]) -> bool:
    """A way mapped as impassable, which the router closes to every vehicle
    (`impassable=yes`; `smoothness=impassable` from Valhalla 3.6.0) unless a
    bicycle tag reopens it (lua/routemaker_remap.lua, `physically_closed`)."""
    return tags.get("impassable") == "yes" or tags.get("smoothness") == "impassable"


def _public_vehicle_grant(tags: dict[str, str]) -> bool:
    vehicle = tags.get("vehicle")
    return vehicle is not None and all(
        part.strip() in PERMISSIVE_ACCESS for part in vehicle.split(";")
    )


# The `vehicle` values Valhalla 3.6.2 reads as a grant, and the `access` values
# whose closure such a grant does not lift for a bicycle (lua/routemaker_remap.lua,
# `VEHICLE_GRANTS` and `ACCESS_CLOSES`; `trailaccess.UPSTREAM_VEHICLE_ACCESS`).
VEHICLE_GRANTS = frozenset(
    {
        "yes", "private", "permissive", "delivery", "designated", "destination", "customers",
        "official", "public", "restricted", "allowed", "permit", "residents",
    }
)  # fmt: skip
ACCESS_CLOSES = frozenset({"no", "agricultural", "forestry", "discouraged", "emergency", "psv"})
# The `access` / `vehicle` values the remap closes itself, since upstream does not (its
# `CLOSED_TO_THE_PUBLIC`; held equal by tests/test_lua_remap.py).
CLOSED_BY_REMAP = frozenset({"military", "restricted"})


def _restricted_vehicle_grant_on_open_class(tags: dict[str, str]) -> bool:
    """A cycleway or path with a restricted `vehicle` grant (`vehicle=delivery`)
    and no closing `access`: upstream opens it, and the remap leaves it open
    because the class is open to bicycles anyway (`vehicle_reopens_for_bicycle`)."""
    vehicle = tags.get("vehicle")
    return (
        vehicle is not None
        and tags.get("highway") in TRAIL_OPEN_BY_DEFAULT
        and tags.get("access") not in ACCESS_CLOSES | CLOSED_BY_REMAP
        and vehicle not in CLOSED_BY_REMAP
        and any(part.strip() in VEHICLE_GRANTS for part in vehicle.split(";"))
    )


def trail_open_to_bicycle(tags: dict[str, str]) -> bool:
    """Whether a bicycle may ride a trail-class way, as Valhalla will read it:
    access lists narrowed as the transform narrows them, a bicycle tag first,
    then impassability, then a public `vehicle` grant (read for bicycles from
    Valhalla 3.6.2, valhalla/valhalla#5802), then the class default."""
    tags = narrow_access_lists(tags)
    bicycle = tags.get("bicycle")
    if bicycle is not None:
        return any(part.strip() in BICYCLE_ALLOWED for part in bicycle.split(";"))
    if physically_closed(tags):
        return False
    if _public_vehicle_grant(tags) or _restricted_vehicle_grant_on_open_class(tags):
        return True
    return tags.get("highway") in TRAIL_OPEN_BY_DEFAULT and _unrestricted(
        tags, ("access", "vehicle")
    )


def closed_to_motor_traffic(tags: dict[str, str]) -> bool:
    """A road whose tags close it to motor vehicles for good, and open it to bicycles.
    Never one open to buses (`tags.open_to_buses`, FOLLOWUP-BUS-ROADS): they are
    motor traffic."""
    if open_to_buses(tags):
        return False
    bicycle = tags.get("bicycle")
    explicitly_open = bicycle in BICYCLE_ALLOWED
    if bicycle is not None and not explicitly_open:
        return False
    if any(tags.get(key) == "no" for key in MOTOR_KEYS):
        # `motor_vehicle=no` says nothing about bicycles; the way must still be
        # open to them, by its own tag or by nothing barring it.
        return explicitly_open or _unrestricted(tags, ("access", "vehicle"))
    # `access=no` or `vehicle=no` bar bicycles too, unless the bicycle tag
    # reopens the way; then the way is closed to everything else.
    return explicitly_open and (tags.get("access") == "no" or tags.get("vehicle") == "no")


def car_free_when(tags: dict[str, str]) -> frozenset[str]:
    """The ride-time settings in which a road is closed to motor traffic by a condition."""
    highway = tags.get("highway")
    if highway in TRAIL_CLASS_HIGHWAY or highway in MOTOR_ONLY_HIGHWAY or highway is None:
        return frozenset()
    if tags.get("bicycle") is not None and tags["bicycle"] not in BICYCLE_ALLOWED:
        return frozenset()
    # Buses keep running through a closure to cars (FOLLOWUP-BUS-ROADS).
    if open_to_buses(tags):
        return frozenset()
    closed: frozenset[str] = frozenset()
    for key in MOTOR_KEYS:
        closed |= closed_settings(tags.get(f"{key}:conditional"))
    return closed


def facility(tags: dict[str, str], beside_separate_road: bool = False) -> Facility:
    """The way's facility class."""
    highway = tags.get("highway")
    if highway in TRAIL_CLASS_HIGHWAY:
        if highway == "steps" or not trail_open_to_bicycle(tags):
            return Facility.NONE
        kinds = {tags.get(key) for key in CROSSING_KEYS}
        if TRAFFIC_ISLAND in kinds:
            return Facility.NONE
        if CROSSING in kinds and highway != "cycleway" and tags.get("bicycle") != "designated":
            return Facility.NONE
        if SIDEWALK in (tags.get("footway"), tags.get("path"), tags.get("cycleway")):
            # A signed sidepath is the protected facility beside its road; a
            # sidewalk a bicycle may merely use is not a facility at all.
            return Facility.PROTECTED if tags.get("bicycle") == "designated" else Facility.NONE
        if (
            beside_separate_road
            or tags.get("is_sidepath") == "yes"
            or any(_physical(tags.get(key)) for key in TRAIL_SEPARATION_KEYS)
        ):
            return Facility.PROTECTED
        return Facility.PATH
    if highway is None or highway in MOTOR_ONLY_HIGHWAY:
        return Facility.NONE
    if closed_to_motor_traffic(tags):
        return Facility.PATH
    return _road_facility(tags, min)


def shown_facility(tags: dict[str, str], beside_separate_road: bool = False) -> Facility | None:
    """The class the map and the road panel show where it is not `facility`'s, else None
    (the review of 17f69082): the best direction's (`tags.best_direction_provision`), so
    a contraflow-only lane shows as a lane. Display only: the tier and the routing price
    (`rm:facility`, `lua/routemaker_remap.lua` `apply_facility`) stay on `facility`, the
    rider with the traffic. Only on a one-way road: on a two-way road the weaker side is a
    rider's own direction, not a contraflow, so a lane on one side shows nothing new."""
    scored = facility(tags, beside_separate_road)
    highway = tags.get("highway")
    if (
        not is_oneway(tags)
        or highway is None
        or highway in TRAIL_CLASS_HIGHWAY
        or highway in MOTOR_ONLY_HIGHWAY
        or closed_to_motor_traffic(tags)
    ):
        return None
    shown = _road_facility(tags, max)
    return shown if _RANK[shown] > _RANK[scored] else None


_RANK = {"none": 0, "lane": 1, "protected": 2, "path": 3}


def _side_separated(tags: dict[str, str], side: str) -> bool:
    """Whether one side's lane is physically separated: the most specific
    separation key that speaks for the side names a physical divider."""
    for key in SIDE_SEPARATION_KEYS[side]:
        value = tags.get(key)
        if value:
            return _physical(value)
    return False


def _road_facility(tags: dict[str, str], pick: Callable) -> Facility:
    """A road's class, direction by direction: each direction takes the best class
    among the sides that serve it (`tags._directions`), and the way takes the
    direction `pick` ranks first (min: the worst, as `tags.cycleway_provision`
    scores; max: the best, as `tags.best_direction_provision` draws, where a
    one-way's contraflow side counts too).

    A painted lane is protected only on a side whose own separation is physical.
    Before, a divider on either side made the whole way protected, so flex posts
    along the south lane of K St NE (6th to 8th) would have rated a two-way street
    whose north lane is paint as protected both ways (owner, 2026-12-10)."""
    sides = cycleway_sides(tags)
    directions = _directions(tags, sides)
    if pick is max and is_oneway(tags):
        directions.append([sides["left"], sides["right"]])

    def side_class(cycleway_side) -> Facility:
        if cycleway_side.rank >= 2:
            return Facility.PROTECTED
        if cycleway_side.rank == 1:
            name = next(n for n in SIDES if sides[n] is cycleway_side)
            return Facility.PROTECTED if _side_separated(tags, name) else Facility.LANE
        return Facility.NONE

    by_direction = [
        max((side_class(s) for s in serving), key=_RANK.__getitem__, default=Facility.NONE)
        for serving in directions
    ]
    return pick(by_direction, key=_RANK.__getitem__, default=Facility.NONE)


# --- Separately mapped protected lanes ----------------------------------------

# How close a trail-class way has to run to a road that says its facility is
# mapped `separate` to be that facility, and for how much of its length. DC's
# separately mapped lanes sit 3-12 m from the road's centreline; 20 m keeps a
# trail on the far side of a wide boulevard out.
BESIDE_M = 20.0
BESIDE_FRACTION = 0.6

_EARTH_M = 6_371_008.8


# What a trail's own tags say about lying beside a road (OWNER-DECISIONS 403: "Most trails
# near a road are paved."): a sidewalk (`footway`, `path` or `cycleway` = sidewalk, whatever
# the bicycle access), `is_sidepath=yes`, or any `is_sidepath:of*` naming the road.
SIDEPATH_OF_PREFIX = "is_sidepath:of"


def roadside_by_tags(tags: dict[str, str]) -> bool | None:
    """True where a trail's tags say it is a sidepath beside a road, False where they say
    it is not (`is_sidepath=no`, which the geometry does not overrule), None where they do
    not say (the rebuild then asks the geometry: `pipeline.trail_routes.derive_roadside`)."""
    sidepath = tags.get("is_sidepath")
    if sidepath == "no":
        return False
    if sidepath == "yes":
        return True
    if SIDEWALK in (tags.get("footway"), tags.get("path"), tags.get("cycleway")):
        return True
    if any(key.startswith(SIDEPATH_OF_PREFIX) for key in tags):
        return True
    return None


def roadside_start(tags: dict[str, str], facility_class: str, *, drawn_trail: bool) -> bool | None:
    """The `segment.roadside` the rebuild writes before the geometry is asked: False on a
    way that is not a trail the map draws, the tags' answer where they give one, True on a
    trail already classed the protected facility beside a road, and None (ask the
    geometry) otherwise."""
    if not drawn_trail:
        return False
    by_tags = roadside_by_tags(tags)
    if by_tags is not None:
        return by_tags
    if facility_class == Facility.PROTECTED.value:
        return True
    return None


def declares_separate(tags: dict[str, str]) -> bool:
    return any(tags.get(key) == "separate" for key in CYCLEWAY_KEYS)


class MapClass(StrEnum):
    """How the stress map draws a way, beside its tier (OWNER-DECISIONS 73, 80,
    82, 88, 89). Only a road is drawn; the other two are kept apart for what
    they mean, not for how they draw."""

    ROAD = "road"
    # A public road a bicycle may not use - a motorway, bicycle=no,
    # motorroad=yes: not drawn, the base map shows it as it is ("You can just
    # leave the public roads where bikes aren't allowed as unmarked, using the
    # base map", 89, superseding the white line of 73 and 80).
    BARRED = "barred"
    # No road or path a typical rider could use: a terminal hallway, a
    # sidewalk, a parking aisle, a private road, a road inside a military base
    # (80, 82, 88). Not drawn.
    HIDDEN = "hidden"
    # An alley (`service=alley`): drawn only close in, faint, as context. The
    # owner, 2026-09-29: "Alley cut throughs should only be used if the roads
    # are very problematic nearby. Cut down on showing them, and only use them
    # if nessicary. Because people don't think of these as intersections, alley
    # dodging is dangerous." (OWNER-DECISIONS 100). From the source tags: the
    # tier-5 roads the transform marks service=alley in Valhalla's extract are
    # not alleys here.
    ALLEY = "alley"


# Ways that are not roads or paths a bicycle could use, whatever their tags:
# an airport terminal's hallways (BWI, `highway=corridor` + `indoor=yes`,
# rated "mixed traffic, 30 mph" and drawn LTS 3 - the owner, 2026-09-29: "For
# some strange reason BWI has TLS 3 inside the terminal."; OWNER-DECISIONS
# 80), a lift, a platform, a road not built yet. Valhalla's transform does not
# route them either (lua/graph.lua: corridor is bike_forward = false).
NOT_A_WAY_HIGHWAY = frozenset(
    {
        "corridor",
        "elevator",
        "platform",
        "bus_stop",
        "proposed",
        "construction",
        "raceway",
        "escape",
        # A zip-line or ropes course (Go Ape at Lake Needwood, tagged `highway=via_ferrata`: the
        # owner, 2026-10-22, "All of those things are for zip lining", "all of those structures but
        # beach drive should be taken out"; it drew as LTS 3). Valhalla routes no bicycle on one.
        "via_ferrata",
    }
)

# A motorway and its ramps bar bicycles unless a bicycle tag opens them.
BARRED_HIGHWAY = frozenset({"motorway", "motorway_link"})

# A bicycle tag that keeps a bicycle off the roadway: barred or private.
BARRING_BICYCLE = frozenset({"no", "private"})

# `bicycle=use_sidepath`: riders are asked to use the side path, but the roadway
# is still legal (the owner, 2026-10-16: "It's very much not recommended, but I
# believe still legal"; review RL-1), as Valhalla's transform reads it too. It
# is drawn and routed; where a side path is mapped beside it (`use_sidepath_paths`)
# it is rated Avoid, and where none is it is rated on its own merits and listed
# for review as a likely tagging error.
USE_SIDEPATH = "use_sidepath"

# Access values that keep the public out, a bicycle included, unless the
# bicycle tag says otherwise: the road is no one's to ride, and is left off the
# map (the owner, 2026-09-29: "Don't show roads that most typical people can't
# ride on, such as within military bases, or the pentagon"; OWNER-DECISIONS
# 88). `permit` is taken as private-like: a gate and a pass.
NO_PUBLIC_ACCESS = frozenset({"no", "private", "military", "restricted", "permit"})

# And with the values the graph closes a way on (`access=emergency`, `agricultural`): a road
# no route will take is not drawn as one to ride. Over any of them `bicycle=use_sidepath`
# opens nothing (the remap's `USE_SIDEPATH_CLOSING_ACCESS`, held equal by
# tests/test_facility.py).
KEEPS_PUBLIC_OUT = NO_PUBLIC_ACCESS | ACCESS_CLOSES

# A way's own tags that open it to someone on foot or on a bicycle.
PUBLIC_WAY = frozenset({"yes", "designated", "permissive", "official", "public"})


# The service roads a map of where to ride has no use for (the owner,
# 2026-09-29: "There's a lot of side paths and parking lots that probably
# don't need to show up." - "Sidewalks + small paths"; OWNER-DECISIONS 82),
# except one its own tags open to bicycles (`bicycle_link_service`).
HIDDEN_SERVICE = frozenset({"parking_aisle", "driveway", "drive-through"})
# What a hidden service way's own tags must say to be a link in the bicycle
# network instead: the same reading as the remap's `bicycle_link_service`
# (lua/routemaker_remap.lua, PR #197), which routes such a way as the service
# road it is. Pennyfield Lock Road's last 300 m to C&O Canal Lock 22 (way
# 137401070, `service=driveway` + `bicycle=yes`) was left off the map while it
# is the only road to the lock (owner report, 2026-10-19).
BICYCLE_LINK_GRANTS = frozenset({"yes", "designated", "permissive"})


def bicycle_link_service(tags: dict[str, str]) -> bool:
    """A parking aisle, driveway or drive-through its own tags open to bicycles,
    with no `access` or `vehicle` that restricts it: drawn and routed as a road."""
    return (
        tags.get("highway") == "service"
        and tags.get("service") in HIDDEN_SERVICE
        and tags.get("bicycle") in BICYCLE_LINK_GRANTS
        and all(tags.get(key, "yes") in PERMISSIVE_ACCESS for key in ("access", "vehicle"))
    )


# How short an unnamed footway or path has to be for the map to leave it out
# (82), unless it joins two trails the map keeps (`short_paths_to_hide`).
SHORT_PATH_M = 150.0
# A short link may be mapped in this many pieces (a bridge or a tunnel splits it)
# and still be kept as one (`short_paths_to_hide`); more is a web of paths, not a link.
SHORT_LINK_PIECES = 3


def _sidewalk_or_crossing(tags: dict[str, str]) -> bool:
    """A sidewalk, or a crosswalk's line across a road, that is not a trail: a
    sidewalk designated for bicycles is a roadside trail (OWNER-DECISIONS 66),
    and a crossing signed for bicycles, or a cycleway's own, carries its trail
    across the road (the facility rule's CROSSING_KEYS)."""
    kinds = {tags.get(key) for key in CROSSING_KEYS}
    if tags.get("bicycle") == "designated":
        return False
    # A stretch of a named trail mapped as the sidewalk it runs along (the
    # Anacostia Riverwalk Trail's, footway=sidewalk + bicycle=yes) is the
    # trail's: a named trail stays on the map (OWNER-DECISIONS 82).
    if tags.get("name") and tags.get("bicycle") in BICYCLE_ALLOWED:
        return False
    # A sidewalk open to bicycles that carries a segregated tag is a shared-use
    # sidepath someone mapped with care, not a plain sidewalk: it stays (the
    # owner, 2026-09-30: "Keep tagged sidepaths"; OWNER-DECISIONS 115, after the
    # Veirs Mill Road sidepath was found hidden). 551 such ways in the source
    # extract of 2026-09-24.
    if tags.get("bicycle") in BICYCLE_ALLOWED and tags.get("segregated") is not None:
        return False
    if SIDEWALK in kinds:
        return True
    return bool(kinds & {CROSSING, TRAFFIC_ISLAND}) and tags.get("highway") != "cycleway"


def short_path_candidate(tags: dict[str, str]) -> bool:
    """An unnamed footway or path not designated for bicycles: left out of the
    map when it is short and joins no two kept trails (`short_paths_to_hide`)."""
    return (
        tags.get("highway") in ("footway", "path")
        and not tags.get("name")
        and tags.get("bicycle") != "designated"
    )


# `bicycle_road=yes` / `cyclestreet=yes`: a road signed for bicycles, which
# Valhalla's transform opens to them whatever the class (`pipeline.run`'s
# `_OPENS_OVER_BICYCLE_NO`). OWNER-DECISIONS 442: the car-free piece of Beach
# Drive (way 24976160, `highway=pedestrian`, `bicycle_road=yes`, no bicycle tag)
# stayed routable but dropped off the stress map.
BICYCLE_ROAD_KEYS = ("bicycle_road", "cyclestreet")


def is_bicycle_road(tags: dict[str, str]) -> bool:
    """A way signed as a bicycle road, with no bicycle tag that says otherwise.

    For the map only: what is drawn as open, never what routing opens.
    """
    if tags.get("bicycle") is not None:
        return False
    return any(tags.get(key) == "yes" for key in BICYCLE_ROAD_KEYS)


def map_class(tags: dict[str, str]) -> MapClass:
    """How the stress map draws a way, by its own tags; a road inside a
    military base is found by its place (`pipeline.military`). BARRED: a
    public road a bicycle may not use - a motorway, `bicycle=no` (the George
    Washington, Suitland and Clara Barton parkways), `motorroad=yes`.
    HIDDEN: a way no typical rider could use - no road
    or path at all (a terminal hallway, `indoor`), a sidewalk or crosswalk, a
    parking aisle or driveway (unless its own tags open it to bicycles,
    `bicycle_link_service`), and a road or path the public may not enter
    (`access` or `vehicle` in `KEEPS_PUBLIC_OUT`), a bicycle or foot tag
    reopening it. Neither is drawn (OWNER-DECISIONS 89).
    "Legal but avoid" (an urban expressway, `bicycle=use_sidepath`) is a road a bicycle may
    use, and keeps its tier."""
    highway = tags.get("highway")
    if highway in NOT_A_WAY_HIGHWAY or tags.get("indoor", "no") != "no":
        return MapClass.HIDDEN
    if (
        highway == "service"
        and tags.get("service") in HIDDEN_SERVICE
        and not bicycle_link_service(tags)
    ):
        return MapClass.HIDDEN
    closed = any(tags.get(key) in KEEPS_PUBLIC_OUT for key in ("access", "vehicle"))
    if highway in TRAIL_CLASS_HIGHWAY:
        if _sidewalk_or_crossing(tags):
            return MapClass.HIDDEN
        # A private path (inside the Pentagon's fence) is no one's; a public
        # one is a trail, whatever its facility.
        opened = tags.get("bicycle") in PUBLIC_WAY or tags.get("foot") in PUBLIC_WAY
        if closed and not opened:
            return MapClass.HIDDEN
        # A trail a bicycle may not ride (a footway with no bicycle tag, a path
        # tagged `bicycle=no`, steps) is not drawn as a bike path: it is left
        # to the base map like a road a bicycle may not use (OWNER-DECISIONS
        # 278, 290(b)). A short `bicycle=dismount` connector stays: routing
        # keeps it, and the route says to walk.
        if (
            tags.get("bicycle") != "dismount"
            and not trail_open_to_bicycle(tags)
            and not is_bicycle_road(tags)
        ):
            return MapClass.BARRED
        return MapClass.ROAD
    if highway is None:
        return MapClass.ROAD
    bicycle = tags.get("bicycle")
    alley = highway == "service" and tags.get("service") == "alley"
    if bicycle in BICYCLE_ALLOWED:
        # An alley open to bicycles is still an alley: routing prices it like
        # an LTS 3 street whatever its bicycle tag (lua/routemaker_remap.lua,
        # `is_real_alley`), so the map keeps it close in and faint as well.
        return MapClass.ALLEY if alley else MapClass.ROAD
    if closed or bicycle == "private":
        return MapClass.HIDDEN
    if (
        highway in BARRED_HIGHWAY
        or bicycle in BARRING_BICYCLE
        or tags.get("motorroad") == "yes"
        or (bicycle is None and physically_closed(tags))
    ):
        return MapClass.BARRED
    if alley:
        return MapClass.ALLEY
    return MapClass.ROAD


def bike_access_reason(
    tags: dict[str, str],
    *,
    no_bicycle: str | None = None,
    overridden: bool = False,
    side_path: bool = False,
) -> str | None:
    """Why a bicycle may not use a way, or why it was reopened, as one short code
    for the map's road panel (`segment.bike_access_reason`; OWNER-DECISIONS 441a;
    `core.segment_info.ACCESS_WORDS` words it). None on a way with nothing to say.

    `no_bicycle` is the way's `rm:no_bicycle` reason (military, secured, a trail
    rule, the CBD sidewalks; `pipeline.trail_closures`), `overridden` whether an
    approved access override wrote a bicycle key on it. An override is named
    first, closed or open by the tag it left, unless a closure rule still closed
    the way; then the rule's reason, then what the way's own tags say. Whether the
    graph lets a bicycle on the way is the router's to say: this is only the why.

    `side_path` says a side path is mapped beside a `bicycle=use_sidepath` road
    (`use_sidepath_paths`): the road is open, and the panel says riders are asked to
    use it. With none mapped the tag is read as a likely tagging error and says
    nothing here.
    """
    bicycle = tags.get("bicycle")
    if overridden and no_bicycle is None:
        if bicycle in BICYCLE_ALLOWED or bicycle == "dismount":
            return "override_open"
        if bicycle in BARRING_BICYCLE:
            return "override_closed"
    if no_bicycle is not None:
        return no_bicycle
    if bicycle in BICYCLE_ALLOWED:
        return None
    if bicycle == "no":
        return "bicycle_no"
    if bicycle == "private" or any(tags.get(k) in KEEPS_PUBLIC_OUT for k in ("access", "vehicle")):
        return "private"
    if bicycle is None and physically_closed(tags):
        return "impassable"
    if tags.get("highway") in BARRED_HIGHWAY:
        return "motorway"
    if tags.get("motorroad") == "yes":
        return "motorroad"
    # Last: `use_sidepath` never opens a way something above closes (review RL-1).
    if bicycle == USE_SIDEPATH and side_path and not painted_lane_on_road(tags):
        return "bicycle_use_sidepath"
    return None


def has_separate_bikeway(tags: dict[str, str]) -> bool:
    """Whether a road says its bike facility is mapped as a way of its own
    beside it (`cycleway*=separate`): 15th Street NW and Pennsylvania Avenue NW
    beside their cycle tracks. The stress map draws such a road faint and only
    from close in, so the facility beside it is the main line (the owner,
    2026-09-29: "there's several cases of a protected bike lane next to LTS3
    or 4. In that case, don't show the road, perhaps hide it until zoom 15-16.
    The bike lane should show up as the main." and "Keep it faint if it
    parallels a protected bike path."; OWNER-DECISIONS 73, 78). The tag alone:
    the map's `separate_bikeway` also needs the bike way to be mapped beside it
    (`roads_with_bikeway_beside`). A trail-class way is the facility, not the road."""
    return tags.get("highway") not in TRAIL_CLASS_HIGHWAY and declares_separate(tags)


def _xy(lon: float, lat: float, lat0: float) -> tuple[float, float]:
    return (
        math.radians(lon) * _EARTH_M * math.cos(math.radians(lat0)),
        math.radians(lat) * _EARTH_M,
    )


def _point_segment_m(p, a, b) -> float:
    (px, py), (ax, ay), (bx, by) = p, a, b
    dx, dy = bx - ax, by - ay
    length2 = dx * dx + dy * dy
    t = 0.0 if length2 == 0 else max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / length2))
    return math.hypot(px - (ax + t * dx), py - (ay + t * dy))


# A named trail of its own is not the protected lane of the road it runs beside (the
# owner, 2026-10-12: "parts of rock creek trail are now marked as a protected bike
# lane rather than an off road trail, which it is"). Rock Creek Trail hugs Rock Creek
# and Potomac Parkway, which says `cycleway:left=separate` (OSM ways 435101942 and
# 1160956481), for most of its length between P Street and M Street NW, so the
# geometry alone made it the parkway's protected lane. A trail-class way keeps its
# path class when its own `name` is its own and not the road's: the road's facility is
# named for the road where it is named at all ("15th Street Northwest", "15th Street
# Cycletrack"), a trail is named for itself. Only the way's own name counts, never its
# route relation's: an unnamed DC cycle track on the East Coast Greenway or USBR 50
# (Pennsylvania Avenue's median lanes) is still the road's protected lane. A generic
# name ("Cycle Track", "Sidewalk", "Penn Ave Cycletrack") is never a trail's own. The
# road still counts as having its facility alongside (the arterial floor,
# OWNER-DECISIONS 141): the trail is that. A road's name is compared without a
# trailing quadrant or compass word and with street types spelled out, so a lane
# named "15th St NW" is still 15th Street Northwest's. Single letters are not
# stripped, so "Avenue N" stays itself.
_NAME_SUFFIXES = frozenset(
    {
        "northwest", "northeast", "southwest", "southeast", "nw", "ne", "sw", "se",
        "north", "south", "east", "west",
    }
)  # fmt: skip

# Names that say what a facility is, not which one it is: never a trail's own.
GENERIC_FACILITY_NAMES = frozenset(
    {
        "sidewalk", "cycle track", "cycletrack", "bike path", "bike lane", "bike lanes",
        "shared use path", "shared-use path", "sidepath", "side path", "trail",
    }
)  # fmt: skip
# And the endings that name a road's facility after the road ("Eye Street Cycle Track").
GENERIC_FACILITY_ENDINGS = (
    "sidepath", "side path", "cycle track", "cycletrack", "bike lane", "bike lanes",
)  # fmt: skip


# And with the usual street-type abbreviations spelled out ("15th St NW").
_STREET_TYPES = {
    "st": "street", "ave": "avenue", "av": "avenue", "rd": "road", "blvd": "boulevard",
    "dr": "drive", "pkwy": "parkway", "pky": "parkway", "pl": "place", "ter": "terrace",
    "ct": "court", "ln": "lane", "hwy": "highway", "cir": "circle", "sq": "square",
}  # fmt: skip


def _name_key(name: str | None) -> str:
    words = [
        _STREET_TYPES.get(word, word) for word in (name or "").lower().replace(".", " ").split()
    ]
    while words and words[-1] in _NAME_SUFFIXES:
        words.pop()
    return " ".join(words)


def generic_facility_name(name: str | None) -> bool:
    """A name that only says what kind of facility a way is (`GENERIC_FACILITY_NAMES`,
    `GENERIC_FACILITY_ENDINGS`)."""
    plain = " ".join((name or "").lower().replace(".", " ").split())
    return plain in GENERIC_FACILITY_NAMES or plain.endswith(GENERIC_FACILITY_ENDINGS)


def named_for_itself(trail_name: str | None, road_names: Iterable[str | None]) -> bool:
    """Whether a trail's name is its own rather than the road's beside it: it has a
    name, the name is not a generic one (`generic_facility_name`), and it does not
    begin with the name of any of those roads (each without a trailing quadrant). A
    road with no name never claims a named trail."""
    trail = _name_key(trail_name)
    if not trail or generic_facility_name(trail_name):
        return False
    for road_name in road_names:
        road = _name_key(road_name)
        if road and (trail == road or trail.startswith(road + " ")):
            return False
    return True


def beside_separate_roads(
    ways: Iterable[tuple[int, dict[str, str], Sequence[tuple[float, float]]]],
    *,
    implied: tuple[set[int], set[int]] | None = None,
) -> set[int]:
    """The trail-class ways lying along a road that declares `cycleway*=separate`, or
    that has its own bike track beside it and so is taken to (`roads_with_own_track`).

    `ways` is (osm id, tags, [(lon, lat), ...]). A trail-class way is beside
    such a road when at least `BESIDE_FRACTION` of its vertices are within
    `BESIDE_M` of one. Only the ways that would otherwise be a `path` are asked,
    and a trail whose own name is its own (`named_for_itself`) is never one.
    """
    return separate_pairs(ways, implied=implied)[0]


def separate_pairs(
    ways: Iterable[tuple[int, dict[str, str], Sequence[tuple[float, float]]]],
    *,
    kinds: Collection[Facility] = (Facility.PATH,),
    step_m: float | None = None,
    implied: tuple[set[int], set[int]] | None = None,
) -> tuple[set[int], set[int]]:
    """(the trails `beside_separate_roads` finds, the roads they lie beside).

    The second set is what the arterial floor (OWNER-DECISIONS 141) reads as
    "bike infrastructure": a road that says its facility is mapped separately
    (or is taken to, `roads_with_own_track`) and has such a trail along it. A named
    trail along it counts there too, though it stays a path in the first set.

    `kinds`: the classes a trail-class way may have by its own tags to be asked
    (a path by default). `step_m`: when given, each trail is looked at every that
    many metres along it rather than at its vertices only, so a long straight
    trail of two points still meets every road block it runs beside. `implied`:
    `roads_with_own_track` over the same ways, worked out here when not given; a road
    it names counts only for its own tracks.
    """
    ways = list(ways)
    if not ways:
        return set(), set()
    implied_roads, own_tracks = implied if implied is not None else roads_with_own_track(ways)
    xy = area_projection()
    cell = BESIDE_M
    grid: dict[tuple[int, int], list[tuple[tuple[float, float], tuple[float, float], int]]] = {}
    for road_id, tags, coords in ways:
        if tags.get("highway") in TRAIL_CLASS_HIGHWAY or not (
            declares_separate(tags) or road_id in implied_roads
        ):
            continue
        points = [xy(lon, lat) for lon, lat in coords]
        for a, b in zip(points, points[1:], strict=False):
            x0, x1 = sorted((a[0], b[0]))
            y0, y1 = sorted((a[1], b[1]))
            for gx in range(int(x0 // cell) - 1, int(x1 // cell) + 2):
                for gy in range(int(y0 // cell) - 1, int(y1 // cell) + 2):
                    grid.setdefault((gx, gy), []).append((a, b, road_id))
    if not grid:
        return set(), set()
    road_names = {
        road_id: tags.get("name")
        for road_id, tags, _coords in ways
        if tags.get("highway") not in TRAIL_CLASS_HIGHWAY
        and (declares_separate(tags) or road_id in implied_roads)
    }
    found: set[int] = set()
    roads: set[int] = set()
    for osm_id, tags, coords in ways:
        if tags.get("highway") not in TRAIL_CLASS_HIGHWAY or len(coords) < 2:
            continue
        if facility(tags) not in kinds:
            continue
        # A road taken to say `separate` speaks only for its own tracks.
        skip = implied_roads if osm_id not in own_tracks else set()
        points = [xy(lon, lat) for lon, lat in coords]
        if step_m is not None:
            points = [p for p, _bearing, _metres in _samples(points, step_m)]
        near = 0
        beside: set[int] = set()
        for p in points:
            candidates = grid.get((int(p[0] // cell), int(p[1] // cell)), ())
            hits = {
                road
                for a, b, road in candidates
                if road not in skip and _point_segment_m(p, a, b) <= BESIDE_M
            }
            if hits:
                near += 1
                beside |= hits
        if near >= BESIDE_FRACTION * len(points):
            roads |= beside
            if not named_for_itself(tags.get("name"), (road_names.get(road) for road in beside)):
                found.add(osm_id)
    return found, roads


def roads_with_bikeway_beside(
    ways: Iterable[tuple[int, dict[str, str], Sequence[tuple[float, float]]]],
    *,
    implied: tuple[set[int], set[int]] | None = None,
) -> set[int]:
    """The roads the stress map draws faint and late as beside their own bike way
    (`segment.separate_bikeway`; OWNER-DECISIONS 73, 78): a road that says
    `cycleway*=separate` (`has_separate_bikeway`) AND has a bike way mapped along it,
    a path or a protected track by its own tags, looked at every SIDE_STREET_STEP_M.
    The tag alone is not enough: Connecticut Avenue NW from Davenport to Everett
    Street (OSM way 130908011) says it with only sidewalks beside it, and faded out
    with nothing to show in its place."""
    return separate_pairs(
        ways, kinds=(Facility.PATH, Facility.PROTECTED), step_m=SIDE_STREET_STEP_M, implied=implied
    )[1]


# --- An unnamed bike lane beside a named street (v0.7.0, "Go riding fixes" item 4) ------------

# The owner, 2026-10-15: "A protected bike lane was listed as an "unnamed path" near 9th
# and R NW." A cycleway or path with no name of its own that runs alongside a named street
# - within SIDE_STREET_M, roughly parallel (SIDE_STREET_ANGLE), for most of its length
# (SIDE_STREET_FRACTION) - is that street's bike lane: "9th Street Northwest bike lane",
# or "9th Street Northwest protected bike lane" where its tags say it is separated from
# the road (`separation*` physical) or segregated (`segregated=yes`), or, where people on
# foot share it, the path or the sidewalk beside that street ("sidewalk beside Kemp Mill
# Road"). The rebuild writes
# the name onto `segment.sidepath_name`; the route description and the road panel say it
# where the way has no name.
SIDE_STREET_M = 20.0
SIDE_STREET_ANGLE = 30.0
SIDE_STREET_FRACTION = 0.6
# The trail is looked at every this many metres along it.
SIDE_STREET_STEP_M = 5.0
# The streets a bike lane is named after: roads a rider would know by name. Not a
# service road (a parking aisle, an alley), a track or a motorway.
SIDE_STREET_HIGHWAY = frozenset(
    {
        "trunk", "trunk_link", "primary", "primary_link", "secondary", "secondary_link",
        "tertiary", "tertiary_link", "residential", "unclassified", "living_street",
    }
)  # fmt: skip
BIKE_LANE_WORDS = "bike lane"
PROTECTED_BIKE_LANE_WORDS = "protected bike lane"
# A path shared with people on foot beside a street is not a bike lane (the owner,
# 2026-11-03, of the sidewalk path beside Kemp Mill Road, OSM way 886775743, tagged
# `footway=sidewalk` + `bicycle=designated`: "Kemp Mill road doesn't have a bike lane").
# It is named as the route description names an unnamed path beside a major road at
# plan time (`describe.beside_words`): "path beside Kemp Mill Road".
SHARED_PATH_PREFIX = "path beside "
# A sidewalk signed for bicycles is still a sidewalk (the owner, 2026-11-03, of the same
# Kemp Mill Road way: "There's a narrow sidewalk which I wouldn't call a "path""):
# "sidewalk beside Kemp Mill Road", as `describe.beside_words` says it.
SHARED_SIDEWALK_PREFIX = "sidewalk beside "
# Every shared-way prefix, for reading a name back (`sidepath_street`).
SHARED_PREFIXES = (SHARED_PATH_PREFIX, SHARED_SIDEWALK_PREFIX)
# The `foot` values that say people on foot share the way.
SHARED_FOOT = frozenset({"yes", "designated", "permissive"})


def _is_sidewalk(tags: dict[str, str]) -> bool:
    return SIDEWALK in (tags.get("footway"), tags.get("path"), tags.get("cycleway"))


def shared_with_walkers(tags: dict[str, str]) -> bool:
    """True for a trail-class way people on foot share with bicycles, unsplit: a footway,
    path or sidewalk a bicycle may ride, or a cycleway open to foot, that is neither
    `segregated=yes` nor `foot=no`. A bare `highway=cycleway` says nothing of walkers,
    so is not."""
    if tags.get("segregated") == "yes" or tags.get("foot") == "no":
        return False
    if _is_sidewalk(tags):
        return True
    return tags.get("highway") != "cycleway" or tags.get("foot") in SHARED_FOOT


def sidepath_name(street: str, tags: dict[str, str]) -> str:
    """ "sidewalk beside <street>" for a sidewalk a bicycle may ride, even behind a kerb
    (`separation=kerb`); "<street> protected bike lane" where the way is tagged
    separated from the road or segregated (`segregated=yes` makes a sidewalk one too);
    else "path beside <street>" where people on foot share it (`shared_with_walkers`);
    else "<street> bike lane"."""
    segregated = tags.get("segregated") == "yes"
    if _is_sidewalk(tags) and shared_with_walkers(tags):
        return f"{SHARED_SIDEWALK_PREFIX}{street}"
    if segregated or any(_physical(tags.get(key)) for key in TRAIL_SEPARATION_KEYS):
        return f"{street} {PROTECTED_BIKE_LANE_WORDS}"
    if shared_with_walkers(tags):
        return f"{SHARED_PATH_PREFIX}{street}"
    return f"{street} {BIKE_LANE_WORDS}"


def sidepath_street(name: str | None) -> str | None:
    """The street a side-street name (`sidepath_name`) is named for ("K Street Northwest
    protected bike lane" -> "K Street Northwest", "path beside Kemp Mill Road" -> "Kemp
    Mill Road"), or None for any other name."""
    if not name:
        return None
    for prefix in SHARED_PREFIXES:
        if name.startswith(prefix):
            return name[len(prefix) :] or None
    for words in (PROTECTED_BIKE_LANE_WORDS, BIKE_LANE_WORDS):
        if name.endswith(" " + words):
            return name[: -len(words) - 1] or None
    return None


def _bearing(a: tuple[float, float], b: tuple[float, float]) -> float:
    """The undirected bearing of a to b in the plane, degrees in [0, 180)."""
    return math.degrees(math.atan2(b[0] - a[0], b[1] - a[1])) % 180.0


def _angle_between(x: float, y: float) -> float:
    """The angle between two undirected bearings, 0-90."""
    d = abs(x - y) % 180.0
    return min(d, 180.0 - d)


def _samples(points: Sequence[tuple[float, float]], step: float):
    """(point, the bearing there, the metres it stands for) every `step` along a line."""
    for a, b in zip(points, points[1:], strict=False):
        length = math.dist(a, b)
        if length <= 0:
            continue
        bearing = _bearing(a, b)
        count = max(1, math.ceil(length / step))
        for k in range(count):
            t = (k + 0.5) / count
            yield (a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1])), bearing, length / count


def side_street_names(
    ways: Sequence[tuple[int, dict[str, str], Sequence[tuple[float, float]]]]
    | Iterable[tuple[int, dict[str, str], Sequence[tuple[float, float]]]],
) -> dict[int, str]:
    """Each unnamed bike way's name from the named street it runs alongside
    (`sidepath_name`), by osm id; ways with none are left out (`side_streets`)."""
    return {osm_id: found.name for osm_id, found in side_streets(ways).items()}


class SideStreet(NamedTuple):
    """The named street an unnamed bike way runs alongside (`side_streets`): the way's
    name from it (`sidepath_name`), and the metres of the bike way found beside each of
    the street's ways, by osm id (the share of the street's level a way carries, for
    `stress.beside_busy_road_step`)."""

    name: str
    metres_by_way: dict[int, float]


def side_streets(
    ways: Sequence[tuple[int, dict[str, str], Sequence[tuple[float, float]]]]
    | Iterable[tuple[int, dict[str, str], Sequence[tuple[float, float]]]],
) -> dict[int, SideStreet]:
    """Each unnamed bike way's named street alongside, by osm id; ways with none are left
    out.

    `ways` is (osm id, tags, [(lon, lat), ...]). A way is asked when it is trail
    class, has no `name`, and a bicycle may ride it as a path or a protected lane
    (`facility`). It takes a street's name when at least SIDE_STREET_FRACTION of its
    length lies within SIDE_STREET_M of that street's centreline and within
    SIDE_STREET_ANGLE of parallel to it there. A street is a SIDE_STREET_HIGHWAY way
    with a `name`; two ways of one name count as one street."""
    xy = area_projection()
    cell = SIDE_STREET_M
    # The candidates first, so only the streets near one are held (the region's named
    # roads are millions of segments; the unnamed bike ways a few thousand).
    ways = ways if isinstance(ways, Sequence) else list(ways)
    candidates: list[tuple[int, dict[str, str], list[tuple[float, float]]]] = []
    for osm_id, tags, coords in ways:
        if (
            len(coords) >= 2
            and tags.get("highway") in TRAIL_CLASS_HIGHWAY
            and not (tags.get("name") or "").strip()
            and facility(tags) in (Facility.PATH, Facility.PROTECTED)
        ):
            candidates.append((osm_id, tags, [xy(lon, lat) for lon, lat in coords]))
    if not candidates:
        return {}
    wanted: set[tuple[int, int]] = set()
    for _osm_id, _tags, points in candidates:
        for p, _bearing_at, _metres in _samples(points, SIDE_STREET_STEP_M):
            wanted.add((int(p[0] // cell), int(p[1] // cell)))
    grid: dict[
        tuple[int, int], list[tuple[tuple[float, float], tuple[float, float], str, int]]
    ] = {}
    for street_id, tags, coords in ways:
        name = (tags.get("name") or "").strip()
        if not name or tags.get("highway") not in SIDE_STREET_HIGHWAY or len(coords) < 2:
            continue
        points = [xy(lon, lat) for lon, lat in coords]
        for a, b in zip(points, points[1:], strict=False):
            x0, x1 = sorted((a[0], b[0]))
            y0, y1 = sorted((a[1], b[1]))
            for gx in range(int(x0 // cell) - 1, int(x1 // cell) + 2):
                for gy in range(int(y0 // cell) - 1, int(y1 // cell) + 2):
                    if (gx, gy) in wanted:
                        grid.setdefault((gx, gy), []).append((a, b, name, street_id))
    found: dict[int, SideStreet] = {}
    for osm_id, tags, points in candidates:
        total = 0.0
        beside: dict[str, float] = {}
        by_way: dict[str, dict[int, float]] = {}
        for p, bearing, metres in _samples(points, SIDE_STREET_STEP_M):
            total += metres
            near: tuple[str, int] | None = None
            nearest = SIDE_STREET_M
            for a, b, name, street_id in grid.get((int(p[0] // cell), int(p[1] // cell)), ()):
                d = _point_segment_m(p, a, b)
                if d <= nearest and _angle_between(bearing, _bearing(a, b)) <= SIDE_STREET_ANGLE:
                    near, nearest = (name, street_id), d
            if near is not None:
                beside[near[0]] = beside.get(near[0], 0.0) + metres
                along = by_way.setdefault(near[0], {})
                along[near[1]] = along.get(near[1], 0.0) + metres
        if total <= 0 or not beside:
            continue
        street, metres = max(beside.items(), key=lambda item: (item[1], item[0]))
        if metres >= SIDE_STREET_FRACTION * total:
            found[osm_id] = SideStreet(sidepath_name(street, tags), by_way[street])
    return found


# --- A road whose bike track is mapped beside it without saying so (the owner, 2026-12-20) --

# The owner, 2026-12-20 (New Jersey Ave NW, P to Q): a road whose own unnamed bike track
# (cycleway or bicycle=designated, foot=no or physically separated, not a sidewalk) runs
# beside it for at least SIDE_STREET_FRACTION of its length is read as `cycleway*=separate`,
# so the track is its protected lane and the agency's lane is not written onto it too.


def _own_track(tags: dict[str, str]) -> bool:
    """A bike track of its own, not a shared path or a sidewalk (the comment above).
    `is_sidepath=yes` counts as the track's own say-so (review of #1812)."""
    return (
        not _is_sidewalk(tags)
        and tags.get("foot") not in SHARED_FOOT
        and (tags.get("highway") == "cycleway" or tags.get("bicycle") == "designated")
        and (
            tags.get("foot") == "no"
            or tags.get("is_sidepath") == "yes"
            or any(_physical(tags.get(key)) for key in TRAIL_SEPARATION_KEYS)
        )
    )


def roads_with_own_track(
    ways: Sequence[tuple[int, dict[str, str], Sequence[tuple[float, float]]]],
    found: dict[int, SideStreet] | None = None,
) -> tuple[set[int], set[int]]:
    """(the road ways taken to say `cycleway*=separate`, the tracks that make them so),
    by osm id (the comment above). A road that says `separate` already, or carries a
    painted lane of its own, is not one. `found`: a `side_streets` result over the same
    ways, to reuse."""
    tags_by_id = {osm_id: tags for osm_id, tags, _coords in ways}
    if found is None:
        found = side_streets(ways)
    # The longest single track beside each road way, and the tracks beside it.
    best: dict[int, float] = {}
    tracks_by_road: dict[int, set[int]] = {}
    for osm_id, street in found.items():
        if osm_id not in tags_by_id or not _own_track(tags_by_id[osm_id]):
            continue
        for road_id, metres in street.metres_by_way.items():
            best[road_id] = max(best.get(road_id, 0.0), metres)
            tracks_by_road.setdefault(road_id, set()).add(osm_id)
    if not best:
        return set(), set()
    xy = area_projection()
    roads: set[int] = set()
    tracks: set[int] = set()
    for road_id, tags, coords in ways:
        if (
            road_id not in best
            or declares_separate(tags)
            or any(side.rank == 1 for side in cycleway_sides(tags).values())
        ):
            continue
        points = [xy(lon, lat) for lon, lat in coords]
        length = sum(math.dist(a, b) for a, b in zip(points, points[1:], strict=False))
        if length > 0 and best[road_id] >= SIDE_STREET_FRACTION * length:
            roads.add(road_id)
            tracks |= tracks_by_road[road_id]
    return roads, tracks


# --- What a side path beside a busy road crosses (the owner, 2026-11-12) --------------------

# The owner, 2026-11-12: "Bike paths besides busy roads should get a bump. If there are lots of
# intersections, especially sliplanes it could get an even larger bump", and "it's not always
# number of crossings, but also how bad they are." A crossing is a node a side path shares
# with a way cars use: a street, a driveway, a service road, a slip lane (a `*_link`). Each
# counts by how bad it is: the crossed way's own level (`level_of`, the rebuild's tier for it;
# a class default where it has none), and SLIP_LANE_WEIGHT more for a slip lane. The weights
# are summed over the run of side path along one street (its ways joined end to end), so a
# path split at every driveway is read as one, and read as a score a mile. A run under
# CROSSING_RUN_MIN_M is too short to read a rate from. Our defaults, not measured.
CROSSING_WEIGHT_BY_CLASS = {
    "service": 1.5,
    "residential": 2.0, "unclassified": 2.0, "living_street": 2.0,
    "tertiary": 2.5, "tertiary_link": 2.5,
    "secondary": 3.0, "secondary_link": 3.0,
    "primary": 4.0, "primary_link": 4.0, "trunk": 4.0, "trunk_link": 4.0,
}  # fmt: skip
SLIP_LANE_HIGHWAY = frozenset({"trunk_link", "primary_link", "secondary_link", "tertiary_link"})
SLIP_LANE_WEIGHT = 2.0
CROSSING_RUN_MIN_M = 160.0
_MILE_M = 1609.344


class SidePathCrossings(NamedTuple):
    """What a side path crosses (`side_path_crossings`): its run's crossing score a mile (None
    where the run is too short to read a rate from) and whether the way itself crosses a slip
    lane."""

    score_per_mile: float | None
    slip_lane: bool


def _length_m(coordinates: Sequence[tuple[float, float]]) -> float:
    lat0 = coordinates[0][1] if coordinates else 38.9
    points = [_xy(lon, lat, lat0) for lon, lat in coordinates]
    return sum(math.dist(a, b) for a, b in zip(points, points[1:], strict=False))


def _crossing_way(tags: dict[str, str]) -> bool:
    """A crossing mapped as its own way: a footway, cycleway or path tagged as the crossing
    (`footway=crossing`, `cycleway=crossing`, `path=crossing`), as DC, Arlington and
    Montgomery County map most crossings of a main road or a slip lane."""
    return tags.get("highway") in TRAIL_CLASS_HIGHWAY and "crossing" in (
        tags.get("footway"),
        tags.get("cycleway"),
        tags.get("path"),
    )


def side_path_crossings(
    ways: Sequence[tuple[int, dict[str, str], Sequence[int], Sequence[tuple[float, float]]]],
    side: dict[int, SideStreet],
    level_of: Callable[[int], float | None] | None = None,
) -> dict[int, SidePathCrossings]:
    """For each side path in `side` (`side_streets`), what it crosses, by osm id.

    `ways` is (osm id, tags, node ids, [(lon, lat), ...]) for every way; `level_of` gives a
    crossed way's level by osm id (None where it has none). A road the path shares a node with
    is a crossing; so is a crossing mapped as its own way (`_crossing_way`) that touches the
    path, scored by the worst road it touches. A run is the side paths along one street name
    joined at shared end nodes or through such a crossing. Only the road nodes near a side
    path are held, so the region's road network is read, not kept."""
    paths: dict[int, tuple[Sequence[int], float]] = {}
    for osm_id, _tags, nodes, coords in ways:
        if osm_id in side:
            paths[osm_id] = (nodes, _length_m(coords))
    path_nodes = {node for nodes, _length in paths.values() for node in nodes}
    crossers: dict[int, Sequence[int]] = {}
    for osm_id, tags, nodes, _coords in ways:
        if osm_id not in side and _crossing_way(tags) and path_nodes.intersection(nodes):
            crossers[osm_id] = nodes
    wanted = path_nodes.union(*crossers.values()) if crossers else path_nodes
    road_nodes: dict[int, tuple[float, bool]] = {}
    for osm_id, tags, nodes, _coords in ways:
        highway = tags.get("highway", "")
        if osm_id in side or highway not in CROSSING_WEIGHT_BY_CLASS:
            continue
        near = [node for node in nodes if node in wanted]
        if not near:
            continue
        level = level_of(osm_id) if level_of is not None else None
        slip = highway in SLIP_LANE_HIGHWAY
        weight = (level if level is not None else CROSSING_WEIGHT_BY_CLASS[highway]) + (
            SLIP_LANE_WEIGHT if slip else 0.0
        )
        for node in near:
            held = road_nodes.get(node)
            road_nodes[node] = (
                (weight, slip) if held is None else (max(held[0], weight), held[1] or slip)
            )
    # Each crossing as (key, weight, slip), by the path nodes it touches.
    at_node: dict[int, list[tuple[tuple[str, int], float, bool]]] = {}
    for node in path_nodes:
        if node in road_nodes:
            weight, slip = road_nodes[node]
            at_node.setdefault(node, []).append((("node", node), weight, slip))
    crosser_paths: dict[int, set[int]] = {}
    for osm_id, nodes in crossers.items():
        hits = [road_nodes[n] for n in nodes if n in road_nodes and n not in path_nodes]
        if not hits:
            continue
        weight, slip = max(h[0] for h in hits), any(h[1] for h in hits)
        for node in nodes:
            if node in path_nodes:
                at_node.setdefault(node, []).append((("way", osm_id), weight, slip))
    for path_id, (nodes, _length) in paths.items():
        for node in nodes:
            for key, _weight, _slip in at_node.get(node, ()):
                if key[0] == "way":
                    crosser_paths.setdefault(key[1], set()).add(path_id)
    # Runs: union the paths of one street name that share an end node or a crossing way.
    parent = {osm_id: osm_id for osm_id in paths}

    def root(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    ends: dict[tuple[str, int], int] = {}
    for osm_id, (nodes, _length) in paths.items():
        if not nodes:
            continue
        for node in (nodes[0], nodes[-1]):
            key = (side[osm_id].name, node)
            if key in ends:
                parent[root(osm_id)] = root(ends[key])
            else:
                ends[key] = osm_id
    for members in crosser_paths.values():
        by_name: dict[str, int] = {}
        for osm_id in sorted(members):
            first = by_name.setdefault(side[osm_id].name, osm_id)
            parent[root(osm_id)] = root(first)
    run_crossings: dict[int, dict[tuple[str, int], float]] = {}
    run_length: dict[int, float] = {}
    for osm_id, (nodes, length) in paths.items():
        r = root(osm_id)
        held = run_crossings.setdefault(r, {})
        for node in nodes:
            for key, weight, _slip in at_node.get(node, ()):
                held[key] = max(held.get(key, 0.0), weight)
        run_length[r] = run_length.get(r, 0.0) + length
    found: dict[int, SidePathCrossings] = {}
    for osm_id, (nodes, _length) in paths.items():
        r = root(osm_id)
        length = run_length[r]
        score = sum(run_crossings[r].values())
        rate = score / (length / _MILE_M) if length >= CROSSING_RUN_MIN_M else None
        slip = any(s for node in nodes for _key, _weight, s in at_node.get(node, ()))
        found[osm_id] = SidePathCrossings(rate, slip)
    return found


# --- The side path a `bicycle=use_sidepath` road asks riders to use (review RL-1) -----------

# The owner, 2026-10-16: "For the use-sidepath roads, make sure there's a sidepath
# marked." A road tagged `bicycle=use_sidepath` is rated Avoid only where a side path is
# mapped beside it: a trail-class way a bicycle may ride (a cycleway, a path, a footway or
# sidewalk open to bicycles; `trail_open_to_bicycle`) within USE_SIDEPATH_M of the road's
# centreline and within SIDE_STREET_ANGLE of parallel to it, along at least
# SIDE_STREET_FRACTION of the road's length. 30 m reaches a side path across a wide
# verge or a slip lane; the angle keeps a crosswalk or a path that only crosses out.
USE_SIDEPATH_M = 30.0


# The painted lanes that make a `bicycle=use_sidepath` road a mapping error (the owner,
# round 3, 2026-11-08: "If it has a painted lane and requires a sidepath then it's an OSM
# error" and "Bikes would be explicitly allowed"). Claude's default reading, not the owner's:
# a lane or buffered lane on either side. A contraflow-only lane (`opposite_lane`) is left
# out, since on a one-way road riders going with traffic have no lane there.
USE_SIDEPATH_ERROR_LANES = frozenset({"lane", "buffered_lane"})


def painted_lane_on_road(tags: dict[str, str]) -> bool:
    """Whether either side of the road carries a painted bike lane that makes its
    `bicycle=use_sidepath` a mapping error (`USE_SIDEPATH_ERROR_LANES`). Such a road is
    rated as its lane (`stress`), not listed as asking riders onto a side path
    (`use_sidepath_paths`) and not said to in the road panel (`bike_access_reason`)."""
    return any(side.value in USE_SIDEPATH_ERROR_LANES for side in cycleway_sides(tags).values())


def is_use_sidepath_road(tags: dict[str, str]) -> bool:
    """A road (not a trail-class way) tagged `bicycle=use_sidepath` that nothing else
    closes: not a motorway or `motorroad=yes`, and no `access` or `vehicle` keeping the
    public out (`map_class` hides or bars those, and the remap closes them)."""
    highway = tags.get("highway")
    return (
        tags.get("bicycle") == USE_SIDEPATH
        and highway is not None
        and highway not in TRAIL_CLASS_HIGHWAY
        and highway not in BARRED_HIGHWAY
        and tags.get("motorroad") != "yes"
        and not any(tags.get(key) in KEEPS_PUBLIC_OUT for key in ("access", "vehicle"))
    )


# The keys that put a side path on the road's own way: a cycle track
# (`cycleway*=track`), or a sidewalk open to bicycles (`sidewalk:*:bicycle`).
ON_ROAD_TRACK_KEYS = ("cycleway", "cycleway:left", "cycleway:right", "cycleway:both")
ON_ROAD_SIDEWALK_KEYS = (
    "sidewalk:bicycle",
    "sidewalk:left:bicycle",
    "sidewalk:right:bicycle",
    "sidewalk:both:bicycle",
)


def has_side_path_on_the_road(tags: dict[str, str]) -> bool:
    """Whether the road's own tags map its side path on it: a cycle track, or a
    sidewalk open to bicycles (`yes` or `designated`)."""
    return any(tags.get(key) == "track" for key in ON_ROAD_TRACK_KEYS) or any(
        tags.get(key) in ("yes", "designated") for key in ON_ROAD_SIDEWALK_KEYS
    )


def _is_crossing(tags: dict[str, str]) -> bool:
    return bool({tags.get(key) for key in CROSSING_KEYS} & {CROSSING, TRAFFIC_ISLAND})


def use_sidepath_paths(
    ways: Sequence[tuple[int, dict[str, str], Sequence[tuple[float, float]]]]
    | Iterable[tuple[int, dict[str, str], Sequence[tuple[float, float]]]],
) -> tuple[dict[int, str | None], set[int]]:
    """(each `bicycle=use_sidepath` road with a side path mapped beside it, by osm id, to
    that path's name or None where it has none; the roads with no side path found).

    `ways` is (osm id, tags, [(lon, lat), ...]). A road the tag does not leave open
    (`is_use_sidepath_road`), or with no length, is in neither. A side path on the
    road's own way (`has_side_path_on_the_road`) counts. Otherwise the road is looked
    at every SIDE_STREET_STEP_M; a step is covered where a bikeable trail-class way that
    is not a crossing lies within USE_SIDEPATH_M and within SIDE_STREET_ANGLE of
    parallel. The name is that of the named path covering the most of the road, where
    any does, and never the road's own name.

    Per way, not per segment: the graph carries one tier per way (the remap reads the
    way's tier), so a way split into Avoid and not-Avoid pieces would show the map one
    thing and route another."""
    xy = area_projection()
    cell = USE_SIDEPATH_M
    ways = ways if isinstance(ways, Sequence) else list(ways)
    found: dict[int, str | None] = {}
    roads: list[tuple[int, str, list[tuple[float, float]]]] = []
    for osm_id, tags, coords in ways:
        if not is_use_sidepath_road(tags) or painted_lane_on_road(tags) or len(coords) < 2:
            continue
        points = [xy(lon, lat) for lon, lat in coords]
        if sum(math.dist(a, b) for a, b in zip(points, points[1:], strict=False)) <= 0:
            continue
        if has_side_path_on_the_road(tags):
            found[osm_id] = None
            continue
        roads.append((osm_id, (tags.get("name") or "").strip().casefold(), points))
    if not roads:
        return found, set()
    wanted: set[tuple[int, int]] = set()
    for _osm_id, _name, points in roads:
        for p, _bearing_at, _metres in _samples(points, SIDE_STREET_STEP_M):
            wanted.add((int(p[0] // cell), int(p[1] // cell)))
    xs = [x for _i, _n, points in roads for x, _y in points]
    ys = [y for _i, _n, points in roads for _x, y in points]
    box = (min(xs) - cell, min(ys) - cell, max(xs) + cell, max(ys) + cell)
    grid: dict[tuple[int, int], list[tuple[tuple[float, float], tuple[float, float], str]]] = {}
    for _osm_id, tags, coords in ways:
        if (
            tags.get("highway") not in TRAIL_CLASS_HIGHWAY
            or tags.get("highway") == "steps"
            or len(coords) < 2
        ):
            continue
        points = [xy(lon, lat) for lon, lat in coords]
        if (
            max(x for x, _y in points) < box[0]
            or min(x for x, _y in points) > box[2]
            or max(y for _x, y in points) < box[1]
            or min(y for _x, y in points) > box[3]
        ):
            continue
        cells: list[tuple[tuple[int, int], tuple[float, float], tuple[float, float]]] = []
        for a, b in zip(points, points[1:], strict=False):
            x0, x1 = sorted((a[0], b[0]))
            y0, y1 = sorted((a[1], b[1]))
            for gx in range(int(x0 // cell) - 1, int(x1 // cell) + 2):
                for gy in range(int(y0 // cell) - 1, int(y1 // cell) + 2):
                    if (gx, gy) in wanted:
                        cells.append(((gx, gy), a, b))
        if not cells or _is_crossing(tags) or not trail_open_to_bicycle(tags):
            continue
        name = (tags.get("name") or "").strip()
        for key, a, b in cells:
            grid.setdefault(key, []).append((a, b, name))
    missing: set[int] = set()
    for osm_id, road_name, points in roads:
        total = covered = 0.0
        named: dict[str, float] = {}
        for p, bearing, metres in _samples(points, SIDE_STREET_STEP_M):
            total += metres
            near: str | None = None
            nearest = USE_SIDEPATH_M
            for a, b, name in grid.get((int(p[0] // cell), int(p[1] // cell)), ()):
                d = _point_segment_m(p, a, b)
                if d <= nearest and _angle_between(bearing, _bearing(a, b)) <= SIDE_STREET_ANGLE:
                    near, nearest = name, d
            if near is not None:
                covered += metres
                if near and near.casefold() != road_name:
                    named[near] = named.get(near, 0.0) + metres
        if covered >= SIDE_STREET_FRACTION * total:
            found[osm_id] = (
                max(named.items(), key=lambda item: (item[1], item[0]))[0] if named else None
            )
        else:
            missing.add(osm_id)
    return found, missing


def use_sidepath_report_csv(rows: Iterable[tuple[int, str, str, str]]) -> str:
    """`use-sidepath-no-path.csv`: the `bicycle=use_sidepath` roads with no side path
    mapped beside them, rated on their own merits, for review as likely tagging errors.
    `rows` is (way id, name, county, state)."""

    def cell(text: str) -> str:
        return '"' + text.replace('"', '""') + '"' if any(c in text for c in ',"\n') else text

    lines = ["way_id,name,county,state"]
    for way_id, name, county, state in sorted(rows):
        lines.append(",".join([str(way_id), cell(name), cell(county), cell(state)]))
    return "\n".join(lines) + "\n"


def _length_m(coords: Sequence[tuple[float, float]]) -> float:
    if len(coords) < 2:
        return 0.0
    lat0 = coords[0][1]
    points = [_xy(lon, lat, lat0) for lon, lat in coords]
    return sum(math.dist(a, b) for a, b in zip(points, points[1:], strict=False))


def short_paths_to_hide(
    ways: Iterable[tuple[int, dict[str, str], Sequence[int], Sequence[tuple[float, float]]]],
    max_m: float = SHORT_PATH_M,
) -> set[int]:
    """The short unnamed footways and paths the map leaves out (OWNER-DECISIONS
    82): a `short_path_candidate` shorter than `max_m`, unless both its ends
    touch a trail-class way the map keeps - a short link between two trails
    stays, so the trails do not look broken where it joins them.

    A link mapped in pieces counts as one (the owner, 2026-10-28, of a link from
    Percheron Trail under Airpark Road to Tree Farm Trail, split at its tunnel,
    both pieces hidden: "see why this trail isn't marked, and others like it"):
    short pieces joined where no kept trail meets them form a group. The group's
    dead ends are trimmed first (a spur to a bench, a loop hanging off the link:
    hidden, as each would be alone); what is left, up to SHORT_LINK_PIECES
    pieces, stays when it touches kept trails at two or more different nodes,
    on one trail or two, as a single way does.

    A path is short by the run it belongs to, not by how OpenStreetMap splits it
    (the owner, 2026-11-22, of the Washington Monument grounds, a web of walks split
    at every junction, all hidden: "There are missing paths near the washington
    monument"). So a group whose pieces, less its true dead ends (an end no other
    way of any kind meets: a spur to a bench), still run `max_m` or more in all is
    a network of paths, not a short one, and is drawn whatever its piece count when
    it meets the rest of the map (a trail, a road, a sidewalk, a crossing) at two or
    more places: a walk ending at a street's sidewalk is not a dead end. The bench
    spurs off it stay hidden, and so does a loop that meets nothing.

    `ways` is (osm id, tags, node ids, [(lon, lat), ...]). A kept trail is a
    trail-class way that is not a candidate and that `map_class` draws (a named
    trail, a long path, a shared-use path, a roadside trail).
    """
    ways = list(ways)
    short: dict[int, tuple[int, int]] = {}
    nodes_of: dict[int, frozenset[int]] = {}
    length: dict[int, float] = {}
    kept_nodes: set[int] = set()
    for osm_id, tags, node_ids, coords in ways:
        if tags.get("highway") not in TRAIL_CLASS_HIGHWAY or not node_ids:
            continue
        if map_class(tags) is not MapClass.ROAD:
            continue
        metres = _length_m(coords)
        if short_path_candidate(tags) and metres < max_m:
            short[osm_id] = (node_ids[0], node_ids[-1])
            nodes_of[osm_id] = frozenset(node_ids)
            length[osm_id] = metres
        else:
            kept_nodes.update(node_ids)
    # How many ways of any kind (a road, a sidewalk, a crossing, a path) meet each
    # short piece's nodes, to tell a true dead end from an end that joins something.
    meets: dict[int, int] = dict.fromkeys(set().union(*nodes_of.values()), 0)
    for _, _, node_ids, _ in ways:
        for node in set(node_ids):
            if node in meets:
                meets[node] += 1
    hidden: set[int] = set()
    # Networks first: the pieces joined at any node, a kept trail's included.
    networked: set[int] = set()
    for group in _groups(nodes_of):
        core, joins = _network_core(group, short, nodes_of, meets)
        # Drawn when it runs `max_m` in all and meets the rest of the map at two or
        # more places: a loop round a lawn that meets nothing stays hidden.
        if len(joins) >= 2 and sum(length[osm_id] for osm_id in core) >= max_m:
            # A network of paths, drawn; only its true dead ends go.
            hidden |= group - core
            networked |= group
    for osm_id in networked:
        del short[osm_id]
    # The short pieces joined end to end, at a node no kept trail has.
    by_end: dict[int, list[int]] = {}
    for osm_id, ends in short.items():
        for node in set(ends):
            if node not in kept_nodes:
                by_end.setdefault(node, []).append(osm_id)
    seen: set[int] = set()
    for start in short:
        if start in seen:
            continue
        chain, stack = set(), [start]
        while stack:
            osm_id = stack.pop()
            if osm_id in chain:
                continue
            chain.add(osm_id)
            for node in short[osm_id]:
                stack.extend(by_end.get(node, ()))
        seen |= chain
        if len(chain) == 1:
            first, last = short[start]
            if not (first in kept_nodes and last in kept_nodes):
                hidden.add(start)
            continue
        link = _trim_dead_ends(chain, short, kept_nodes)
        hidden |= chain - link
        touching = {node for osm_id in link for node in short[osm_id] if node in kept_nodes}
        if len(link) > SHORT_LINK_PIECES or len(touching) < 2:
            hidden |= link
    return hidden


# How long a run of sidewalks open to bicycles may be and still be drawn as the link
# between two pieces of the trail network (`trail_link_sidewalks`). Our default
# (unmeasured), about a mile: the Saint Elizabeths Rd SE side path that joins the I-295 / Malcolm X
# path to the Anacostia Riverwalk Trail runs about 0.7 mi (1,150 m).
TRAIL_LINK_SIDEWALK_M = 1600.0


def trail_link_sidewalks(
    ways: Iterable[tuple[int, dict[str, str], Sequence[int], Sequence[tuple[float, float]]]],
    hidden: Collection[int] = (),
    max_m: float = TRAIL_LINK_SIDEWALK_M,
) -> set[int]:
    """The sidewalks and crosswalks open to bicycles that the map draws after all,
    because they are the only way the drawn trails meet: the shortest run of them,
    up to `max_m`, between two pieces of the trail network that no drawn trail
    joins. A sidewalk is otherwise left off the map (`map_class`), and a trail that
    carries on along one looked as if it stopped dead (the owner, 2026-11-15, of
    the side path along Saint Elizabeths Rd SE between the I-295 / Malcolm X path
    and the Anacostia Riverwalk Trail: "a connector and it isn't shown anymore").
    The purpose is the short link rule's (`short_paths_to_hide`): trails should not
    look broken where they join.

    `ways` is (osm id, tags, node ids, [(lon, lat), ...]); `hidden` the ways the map
    leaves out or routing closes, which neither anchor nor carry a link. Only the
    ways along each shortest run are kept, shortest first and only where the two
    pieces are not yet joined, so a web of sidewalks draws one line per gap.
    """
    import heapq

    kept: list[tuple[int, Sequence[int]]] = []
    edges: dict[int, list[tuple[int, float, int]]] = {}
    for osm_id, tags, node_ids, coords in ways:
        if osm_id in hidden or tags.get("highway") not in TRAIL_CLASS_HIGHWAY or not node_ids:
            continue
        if map_class(tags) is MapClass.ROAD:
            kept.append((osm_id, node_ids))
        elif (
            _sidewalk_or_crossing(tags)
            and tags.get("bicycle") in BICYCLE_ALLOWED
            and tags.get("indoor", "no") == "no"
            and len(node_ids) == len(coords)
        ):
            for (a, pa), (b, pb) in zip(
                zip(node_ids, coords, strict=False),
                zip(node_ids[1:], coords[1:], strict=False),
                strict=False,
            ):
                step = _length_m([pa, pb])
                edges.setdefault(a, []).append((b, step, osm_id))
                edges.setdefault(b, []).append((a, step, osm_id))
    if not edges or not kept:
        return set()
    # The drawn trail network's pieces, by shared nodes.
    parent: dict[int, int] = {}

    def find(node: int) -> int:
        root = node
        while parent.get(root, root) != root:
            root = parent[root]
        while parent.get(node, node) != root:
            parent[node], node = root, parent[node]
        return root

    for _, node_ids in kept:
        first = find(node_ids[0])
        for node in node_ids[1:]:
            other = find(node)
            if other != first:
                parent[other] = first
    piece = {node: find(node) for _, node_ids in kept for node in node_ids}
    sources: dict[int, list[int]] = {}
    for node in edges:
        if node in piece:
            sources.setdefault(piece[node], []).append(node)
    best: dict[frozenset[int], tuple[float, set[int]]] = {}
    for start_piece, starts in sources.items():
        dist = dict.fromkeys(starts, 0.0)
        came: dict[int, tuple[int, int]] = {}
        heap = [(0.0, node) for node in starts]
        heapq.heapify(heap)
        while heap:
            d, node = heapq.heappop(heap)
            if d > dist.get(node, math.inf):
                continue
            other_piece = piece.get(node, start_piece)
            if other_piece != start_piece:
                pair = frozenset((start_piece, other_piece))
                if d < best.get(pair, (math.inf, set()))[0]:
                    run, at = set(), node
                    while at in came:
                        at, osm_id = came[at]
                        run.add(osm_id)
                    best[pair] = (d, run)
                continue
            for nxt, step, osm_id in edges.get(node, ()):
                total = d + step
                if total <= max_m and total < dist.get(nxt, math.inf):
                    dist[nxt] = total
                    came[nxt] = (node, osm_id)
                    heapq.heappush(heap, (total, nxt))
    # Shortest first, each only where its two pieces are not yet joined: one line per gap.
    drawn: set[int] = set()
    for pair, (_, run) in sorted(best.items(), key=lambda item: item[1][0]):
        first, other = (find(p) for p in pair)
        if first != other:
            parent[other] = first
            drawn |= run
    return drawn


def _groups(nodes_of: dict[int, frozenset[int]]) -> list[set[int]]:
    """The short pieces joined at any node, an end or a middle one: each group as a
    set of way ids."""
    at: dict[int, list[int]] = {}
    for osm_id, nodes in nodes_of.items():
        for node in nodes:
            at.setdefault(node, []).append(osm_id)
    groups, seen = [], set()
    for start in nodes_of:
        if start in seen:
            continue
        group, stack = set(), [start]
        while stack:
            osm_id = stack.pop()
            if osm_id in group:
                continue
            group.add(osm_id)
            for node in nodes_of[osm_id]:
                stack.extend(at[node])
        seen |= group
        groups.append(group)
    return groups


def _network_core(
    group: set[int],
    short: dict[int, tuple[int, int]],
    nodes_of: dict[int, frozenset[int]],
    meets: dict[int, int],
) -> tuple[set[int], set[int]]:
    """`group` less, over and over, each piece with a true dead end: an end no
    other piece left and no way outside the group meets (a spur to a bench); and
    the nodes where what is left meets a way outside the group. A closed piece (a
    ring round a fountain) stays while its closing node joins something."""
    pieces_at: dict[int, int] = {}
    for osm_id in group:
        for node in nodes_of[osm_id]:
            pieces_at[node] = pieces_at.get(node, 0) + 1
    # The nodes something outside the group meets: a road, a sidewalk, a trail.
    outside = {node for node, count in pieces_at.items() if meets.get(node, 0) > count}
    core = set(group)
    while True:
        at: dict[int, int] = {}
        for osm_id in core:
            for node in nodes_of[osm_id]:
                at[node] = at.get(node, 0) + 1
        dead = {
            osm_id
            for osm_id in core
            if any(node not in outside and at[node] < 2 for node in set(short[osm_id]))
        }
        if not dead:
            return core, {node for osm_id in core for node in nodes_of[osm_id] if node in outside}
        core -= dead


def _trim_dead_ends(
    chain: set[int], short: dict[int, tuple[int, int]], kept_nodes: set[int]
) -> set[int]:
    """`chain` less, over and over, each piece with an end that no kept trail and
    no other piece left has, and each closed piece: what is left runs between
    kept trails."""
    link = set(chain)
    while True:
        ends: dict[int, int] = {}
        for osm_id in link:
            for node in short[osm_id]:
                ends[node] = ends.get(node, 0) + 1
        dead = {
            osm_id
            for osm_id in link
            if short[osm_id][0] == short[osm_id][1]
            or any(node not in kept_nodes and ends[node] < 2 for node in short[osm_id])
        }
        if not dead:
            return link
        link -= dead
