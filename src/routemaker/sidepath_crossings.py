"""The price of the crossings along a side path or a sidewalk: one general rule, every ride type.

A side path beside a busy road, and a sidewalk ridden beside one, is broken at every driveway
and side street by a crossing where a driver turning in or out of the road beside it may not
look for a rider: the "hook" the owner named (2026-10-20, on sidewalks beside busy roads:
"discourage sidewalk riding unless the road is especially stressful, due to the increased
chances of hooks"). Until 2026-12-11 nothing priced those crossings when routes were weighed.
The router's own cost prices a junction at about a second whatever it is
(`routemaker.junction_delay`'s docstring); a driveway costs no wait at all
(`junction_delay.delay_at`: driveways, alleys, parking aisles and service roads never make
the rider give way); a side street crossed from a path costs the stop it takes, as time; and
the junction model rates only the junctions it asks about (`core.junctions.wanted`), mostly
the busy ones. So on Naples to Bonita Springs (the route-fitness review of 2026-12-11, Fast,
finding 2) the 5.4 km of side path beside Tamiami Trail North, broken by about 32 driveway and
side-street crossings, weighed as a calm path with a few stop signs on it: its 8 rated
junctions carried a price, the rest none. The owner, 2026-12-11: "Fix those crossings".

The rule (`crossings`), read from the route's own trace (`trace_junctions.RawJunction`), so
it needs no map rebuild: a crossing is a node where the rider stays on a path, sidewalk or
crosswalk through it (Valhalla's `use`, `PATH_OR_CROSSING_USES`, on both sides), something
other than a path meets it (a road, a driveway, a service road, a parking aisle), and the
path there runs beside a road (`beside`: the segment table's `roadside`, or a ridden
sidewalk, within BESIDE_REACH_M along the route of the node). A park trail crossing a road
in the open is not a side path and is left to the junction model and the waits.

Every ridden sidewalk is one, a rater's side path too (`core.routing._roadside_read`). Until
the route-fitness review of 2026-12-11 (r7, group D) a sidewalk an override row rates a side
path (`sidewalks.SIDEPATH`: priced as a path, traced as a footway) was read as neither: the
rebuild's `roadside` is decided for the trails the map draws only, and the route line's
"sidewalk" leaves out one with an override row. Those are most of Southwest Florida's side
paths (riding the sidewalk is legal there, so raters rate them), so Fort Myers and Naples
plans with 5 to 15 km of side path counted 0 crossings where Maryland counted 10 to 111.
The answer now says what each test dropped (`summary`'s `seen`).

Each crossing is priced by the busiest thing it crosses (`kind_of`), in seconds of quiet
riding:
- a driveway, an alley, a parking aisle or a service road (Valhalla's `service_other` class,
  or a service `use`): DRIVEWAY_S;
- a neighbourhood street (unclassified, residential, a living street): MINOR_S;
- a road of tertiary class or busier, or one the junction model read at LTS 3 or more
  (`Event.crossed_tier`, the crossed road's own rated level where it was asked): BUSY_S;
- at a signal (the router's flag at the node or on the rider's approach, or the junction
  model's), SIGNAL_SHARE of that: the signal stops the through traffic, not the drivers
  turning across the path on the same green.
All four numbers are our defaults, unmeasured. Their order is the owner's (a busy road's
crossing worse than a side street's, worse than a driveway's) and the literature's in kind:
riders on sidewalks and side paths are struck mostly at driveways and junctions, by drivers
turning (Wachtel and Lewiston, "Risk factors for bicycle-motor vehicle collisions at
intersections", ITE Journal, 1994), but no source gives seconds. At those numbers a mile of
side path with 20 driveway and 6 side-street crossings costs 190 s of quiet riding, about
half a mile, under what the router's own cost charges an LTS 4 mile even at Fast's position
(3.4 to 3.9 quiet miles, `presets.FAST_DIRECT_RUN_S_PER_MILE`'s note): a penalty that
moderates, not a rule (the owner: "avoid hard and fast rules and focus on moderating based on
penalties and reasonable numbers").

The price is the same at every slider position and on every ride type: a hook does not depend
on how much traffic the rider tolerates. It is not added where the junction model already
priced the junction (an event with a cost within RATED_REACH_M along the route: the busy
side streets and the arterial's own crossings), so no crossing pays twice; the stop or the
signal's wait (`junction_delay`) is time, which this is not, and is counted as before. Two
crossings within MERGE_M along the route (a divided driveway's way in and way out, a crosswalk
split at a refuge) are one, at the dearer price.

A side street crossed from a path that takes the road's priority there is not priced (the
owner, 2026-12-13, on Fast keeping him off the 14th St NW cycle tracks "for no reason"):
where the caller's `beside` (`core.routing.beside_ranks`, the test #1686 times a roadside
track's junctions by) gives the road the path runs beside, and every road crossed at the node
ranks below that road (`junction_delay.ROAD_RANK`), the rider crosses the side street on the
road's own right of way and light cycle, as a rider in the roadway does, who pays nothing for
it here. A side street as busy as the road beside or busier keeps its price, and so does every
crossing of a path whose road is not read (a park trail, a roadside path `/locate` did not
answer). Driveways, alleys, parking aisles and service roads keep theirs everywhere: they are
not side streets, and the hook at a driveway (#1638's Naples side path: about 32 crossings,
most of them driveways) does not depend on who has the right of way. So does every crossing
from a path a bicycle may ride both ways, or whose way of riding the router did not say
(`RawJunction.in_one_way`): a rider against the road's own traffic on a two-way side path
(Florida's, #1638's Naples path) is where a driver turning in does not look, a hook the
road's right of way does not spare. Only a one-way track (14th St NW's, `oneway=yes`) rides
with its road's traffic.

Who reads it: `core.refine.Analysis` (the score every candidate is ranked by below the top of
the slider, and the second stress figure the top of the slider and the direct guard rank by),
`core.presets.fast_direct_reading` (Fast's direct candidates, by the answers' own
`sidepath_crossings`), and the answer, which says the count and the price.
"""

from __future__ import annotations

from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass

from .junction_delay import road_rank
from .trace_junctions import PATH_USES, RawJunction

# Seconds of quiet riding a crossing along a side path costs, by what it crosses. Our
# defaults, unmeasured (see the docstring).
DRIVEWAY_S = 5.0
MINOR_S = 15.0
BUSY_S = 30.0
# The share of that price at a signal. Our default, unmeasured.
SIGNAL_SHARE = 0.5

DRIVEWAY = "driveway"
MINOR = "minor"
BUSY = "busy"
PRICE_S = {DRIVEWAY: DRIVEWAY_S, MINOR: MINOR_S, BUSY: BUSY_S}

# How far along the route from the node a piece beside a road still makes it a side path's
# crossing (metres): a crosswalk is rarely longer, and a mapped corner a few metres.
BESIDE_REACH_M = 30.0
# How near along the route a junction the junction model priced takes the crossing's price
# (metres): the crossing node and the event's node are the same junction, or a divided road's
# two carriageways a few metres apart.
RATED_REACH_M = 20.0
# Crossings this close along the route are one (metres). Our default.
MERGE_M = 12.0
# The level the junction model reads a crossed road at that makes its crossing a busy one.
BUSY_TIER = 3

# Valhalla's `use` of the ways a rider along a side path is on: a path, a trail, a sidewalk,
# or the crosswalk where it crosses.
PATH_OR_CROSSING_USES = PATH_USES | {"pedestrian_crossing"}
# What `crossings` tallies of the nodes it read, in the order of its tests (`summary`'s `seen`).
TALLY_KEYS = ("path_nodes", "crossed", "not_beside", "with_road", "rated", "merged")
# The other ways at a node that are never crossed traffic: paths, steps, the crosswalk itself.
NOT_CROSSED_USES = PATH_OR_CROSSING_USES | {
    "steps",
    "elevator",
    "escalator",
    "platform",
    "track",
    "rest_area",
    "service_area",
    "ferry",
    "rail-ferry",
    "transit_connection",
    "construction",
}
# The `use` of a driveway-like way, whatever its class.
SERVICE_USES = frozenset(
    {"driveway", "alley", "parking_aisle", "drive_through", "drive-through", "service_road"}
)
# Valhalla's road classes, busiest first, that make a crossing busy, and a minor one.
BUSY_CLASSES = frozenset({"motorway", "trunk", "primary", "secondary", "tertiary"})
MINOR_CLASSES = frozenset({"unclassified", "residential"})


@dataclass(frozen=True)
class Crossing:
    """One crossing along a side path: where (metres along the route, lon, lat), what it
    crosses (DRIVEWAY, MINOR or BUSY), whether a signal holds it, and its price (seconds of
    quiet riding)."""

    m: float
    lon: float
    lat: float
    kind: str
    signal: bool
    price_s: float


def kind_of(junction: RawJunction) -> str | None:
    """The busiest thing crossed at `junction` (BUSY, MINOR or DRIVEWAY), of the ways meeting
    it that are not paths; None where only paths meet it."""
    found: str | None = None
    for (use, _one_way), cls in zip(junction.others, junction.other_classes, strict=False):
        if use in NOT_CROSSED_USES:
            continue
        if use in SERVICE_USES or cls not in BUSY_CLASSES | MINOR_CLASSES:
            kind = DRIVEWAY
        elif cls in BUSY_CLASSES:
            return BUSY
        else:
            kind = MINOR
        if found is None or (found == DRIVEWAY and kind == MINOR):
            found = kind
    return found


def crossed_rank(junction: RawJunction) -> int:
    """The rank (`junction_delay.ROAD_RANK`) of the busiest road crossed at `junction`, of the
    ways meeting it that are not paths; `junction_delay.NO_RANK` where none is ranked."""
    return min(
        (
            road_rank(cls)
            for (use, _one_way), cls in zip(junction.others, junction.other_classes, strict=False)
            if use not in NOT_CROSSED_USES
        ),
        default=road_rank(None),
    )


def with_road(
    junction: RawJunction, kind: str, beside: Mapping[tuple[float, float], int] | None
) -> bool:
    """Whether the rider crosses a side street here on the right of way of the road their path
    runs beside (see the docstring): a side street (not a driveway), the rider arriving on a
    one-way path whose road `beside` gives at this node, and every road crossed ranking below
    it. A two-way path, or one whose way of riding is not read, keeps the price."""
    if (
        not beside
        or kind == DRIVEWAY
        or junction.in_use not in PATH_USES
        or not junction.in_one_way
    ):
        return False
    rank = beside.get((junction.lon, junction.lat))
    return rank is not None and crossed_rank(junction) > rank


def along_path(junction: RawJunction) -> bool:
    """Whether the rider stays on a path, a sidewalk or a crosswalk through the node."""
    return junction.in_use in PATH_OR_CROSSING_USES and junction.out_use in PATH_OR_CROSSING_USES


def price_s(kind: str, signal: bool) -> float:
    """One crossing's price, seconds of quiet riding (see the docstring)."""
    return PRICE_S[kind] * (SIGNAL_SHARE if signal else 1.0)


def crossings(
    junctions: Iterable[RawJunction],
    beside: Callable[[float], bool],
    events: Sequence | None = None,
    signals: Collection[tuple[float, float]] = (),
    tally: dict | None = None,
    beside_rank: Mapping[tuple[float, float], int] | None = None,
) -> list[Crossing]:
    """The route's crossings along a side path, each priced (see the docstring).
    `beside(m)`: whether the path at `m` metres along the route runs beside a road
    (`beside_reader`); `events`: the junction model's events of the route
    (`intersections.Event`: `m`, `cost_ft`, `crossed_tier`), None where they were not read;
    `signals`: the points the junction model reads a signal at
    (`intersections.signal_points`). `tally`, where given, is filled with what each test
    dropped, so a count of none explains itself (`summary`'s `seen`): the nodes the rider
    stays on a path through (`path_nodes`), those of them where something other than a path
    meets it (`crossed`), those of them not beside a road (`not_beside`), those the junction
    model priced (`rated`), and those merged into a neighbour (`merged`). `beside_rank`: by
    junction point, the rank of the road the rider's path runs beside there
    (`core.routing.beside_ranks`); a side street crossed below it is not priced (`with_road`,
    tallied as `with_road`). None: every crossing is priced, as before."""
    priced = [e for e in events or () if (getattr(e, "cost_ft", 0) or 0) > 0]
    tiers = [e for e in events or () if getattr(e, "crossed_tier", None) is not None]
    seen = {name: 0 for name in TALLY_KEYS}
    out: list[Crossing] = []
    for junction in junctions:
        if not along_path(junction):
            continue
        seen["path_nodes"] += 1
        kind = kind_of(junction)
        if kind is None:
            continue
        seen["crossed"] += 1
        if not beside(junction.m):
            seen["not_beside"] += 1
            continue
        if with_road(junction, kind, beside_rank):
            # Crossed on the road's own right of way, as from the roadway: no price.
            seen["with_road"] += 1
            continue
        if any(abs(e.m - junction.m) <= RATED_REACH_M for e in priced):
            # The junction model priced this junction: it does not pay twice.
            seen["rated"] += 1
            continue
        if kind != BUSY and any(
            abs(e.m - junction.m) <= RATED_REACH_M and e.crossed_tier >= BUSY_TIER for e in tiers
        ):
            kind = BUSY
        signal = bool(junction.signal) or (junction.lon, junction.lat) in signals
        here = Crossing(junction.m, junction.lon, junction.lat, kind, signal, price_s(kind, signal))
        if out and here.m - out[-1].m <= MERGE_M:
            if here.price_s > out[-1].price_s:
                out[-1] = Crossing(out[-1].m, out[-1].lon, out[-1].lat, kind, signal, here.price_s)
            seen["merged"] += 1
            continue
        out.append(here)
    if tally is not None:
        tally.update(seen)
    return out


def beside_reader(
    stretches: Sequence[tuple[float, str, bool]], reach_m: float = BESIDE_REACH_M
) -> Callable[[float], bool]:
    """`crossings`' `beside` over the route's pieces in order: each (its metres, Valhalla's
    `use`, whether it is a path beside a road: the segment table's `roadside` or a ridden
    sidewalk). A node is beside a road where a path piece (not the crosswalk) within
    `reach_m` along the route either way is."""
    marks: list[tuple[float, float]] = []
    at = 0.0
    for metres, use, roadside in stretches:
        start, at = at, at + metres
        if roadside and use in PATH_USES:
            if marks and start - marks[-1][1] <= 0.5:
                marks[-1] = (marks[-1][0], at)
            else:
                marks.append((start, at))

    def beside(m: float) -> bool:
        return any(start - reach_m <= m <= end + reach_m for start, end in marks)

    return beside


def summary(found: Sequence[Crossing], tally: dict | None = None) -> dict:
    """The answer's `sidepath_crossings`: how many, by kind, how many at a signal, and their
    price in seconds of quiet riding; with `tally` (`crossings`', and the route's metres of
    path read as beside a road, `beside_m`), `seen`: what each test dropped, so a count of
    none on miles of side path says which test said so (the route-fitness review of
    2026-12-11, r7: five testers could not tell why Fort Myers and Naples counted 0)."""
    by_kind = {DRIVEWAY: 0, MINOR: 0, BUSY: 0}
    for crossing in found:
        by_kind[crossing.kind] += 1
    out = {
        "count": len(found),
        "by_kind": by_kind,
        "signalled": sum(1 for c in found if c.signal),
        "price_s": round(sum(c.price_s for c in found), 1),
    }
    if tally:
        out["seen"] = {
            name: round(tally[name]) for name in (*TALLY_KEYS, "beside_m") if name in tally
        }
    return out
