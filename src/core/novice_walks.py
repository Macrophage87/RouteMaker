"""Novice and Nervous: walk the bike past a short busy stretch (v0.11.0).

The owner, 2026-10-21: "For the Novice or Nervous mode, walk a bike on sidewalk mode should
definitely be a consideration." He chose "Walk the bad stretch": where a Novice route still
rides a road of real LTS 4 or worse for a stretch of up to about half a mile, and a sidewalk
or path runs beside it, the rider walks the bike there instead, timed at walking pace.

No map rebuild: the walk is asked of the standard graph's pedestrian costing at plan time
(`routing.walk_leg`) and kept only where it stays beside the road (`DETOUR_RATIO`) and off
the main roads' carriageways (`routing.walk_roadside_m`, `ROADSIDE_SLACK_M`). The route's
line is unchanged, the sidewalk being beside it: the walk is drawn on the map, is a "walk"
entry of the directions (so the ride says it ahead), and the route's time takes the walk's
time in place of the ride's. A longer stretch is left to the transit offer
(`routing.novice_note`).

Route-fitness review 2026-12-10 (03 finding 4, Vienna to Tysons: 0.16 mi of International
Drive ridden at LTS 4 where no walk could be made, and the walk put on the sidewalk run after
it), two rules more:

- A busy run and the next one a short calm gap on (under MIN_M: not worth getting back on
  for) are asked as one walk from the first's start (`groups`); where that walk cannot be
  made, each is asked on its own as before.
- A run that cannot be walked is no better than Avoid for this rider: before the answer is
  made the plan's own request is asked once more with points on those runs excluded, and that
  route is taken where it rides at least MIN_M less of real LTS 4 after its own walks and is
  no worse otherwise (`settle`, as `core.winding_round` asks round a winding trail).
"""

from __future__ import annotations

import logging
from collections.abc import Callable

from routemaker.describe import point_words
from routemaker.geo import Point, haversine
from routemaker.lang import t

logger = logging.getLogger(__name__)

# Real LTS 4, 4.5 and Avoid (the stress keys "4" and "5"): what a Novice walks past. LTS 3
# is ridden, read one level up as it already is (`presets.EXPOSURE_NOVICE`).
WALK_TIERS = frozenset({"4", "5"})
# Shorter than this is a crossing of the road, not riding on it (`routing.NOVICE_BUSY_SLACK_M`),
# unless the run rides along the road itself (`rides_along`).
MIN_M = 80.0
# A run that rides along the busy road itself, on its own carriageway, is riding on it from
# this long, not crossing it: the r5 panel, 2026-12-11 (Novice finding 3), Glenmont (67 m of
# Georgia Avenue from the start), Sarasota (52 m of Siesta Drive), PG Plaza (61 m of Belcrest
# Road), each ridden with no walk and `unwalked_m` 0. About a side street's width and a car
# length; our default (unmeasured), from the reviewer's general fix.
ALONG_MIN_M = 25.0
# The Valhalla use of a road's own carriageway: a crosswalk, a sidewalk, a turn channel or a
# path is not riding along the road (the crossing pieces a stretch under MIN_M usually is).
ALONG_USES = frozenset({"road"})
# About half a mile (the decision card: "up to about 0.5 mi of walking per stretch"). The
# walk itself is capped at `routing.WALK_IN_MAX_M`, the same, which is tighter than
# DETOUR_RATIO for a stretch over about 530 m.
MAX_M = 800.0
# Two busy runs this close are one stretch: a side street's mouth does not end the walk.
JOIN_GAP_M = 25.0
# The most stretches one route asks walks for, and the time all of their calls may take
# together, so the plan's time is not spent on them.
MOST = 3
BUDGET_S = 3.0
# A walk longer than this many times the stretch (or than the stretch and DETOUR_SLACK_M)
# goes the long way round rather than along the sidewalk, and is not offered.
DETOUR_RATIO = 1.5
DETOUR_SLACK_M = 150.0
# A walk may cross main roads, and step along one for a few metres, but not follow one
# that has no sidewalk: past this the walk is on the carriageway, and is not offered.
ROADSIDE_SLACK_M = 80.0
# `settle`: the points one ask excludes and how far apart along a run that cannot be walked
# (metres), as `core.winding_round` samples a winding trail: our defaults, unmeasured.
ROUND_POINTS = 30
ROUND_SAMPLE_M = 40.0
METRES_PER_MILE = 1609.344
FEET_PER_METRE = 3.28084


def stretches(leg_runs: list, pieces: list, classes: list) -> list[dict]:
    """The runs of real LTS 4 or worse the route rides, in riding order, in metres along
    the traced pieces (`route_hazards.along`'s measure): {from_m, to_m, road, pieces}, the
    road being the name most of it is on (None where none), `pieces` the indices of the
    busy pieces, `leg` which of `leg_runs` it is on, `along_m` its metres on a named road's
    own carriageway (`rides_along`). Runs JOIN_GAP_M apart on one leg are one; a stop ends a
    run."""
    out: list[dict] = []
    at = 0.0
    for leg, run in enumerate(leg_runs):
        if not isinstance(run, tuple):
            at += float(run)
            continue
        open_: dict | None = None
        for i in range(run[0], run[1]):
            piece = pieces[i]
            start, at = at, at + piece.metres
            tier = classes[i][0] if i < len(classes) else "unknown"
            if tier not in WALK_TIERS:
                continue
            if open_ is None or start - open_["to_m"] > JOIN_GAP_M:
                open_ = {
                    "from_m": start,
                    "to_m": at,
                    "names": {},
                    "pieces": [],
                    "leg": leg,
                    "along_m": 0.0,
                }
                out.append(open_)
            open_["to_m"] = at
            open_["pieces"].append(i)
            names = getattr(piece, "names", None) or ()
            name = names[0] if names else None
            open_["names"][name] = open_["names"].get(name, 0.0) + piece.metres
            if names and getattr(piece, "use", "") in ALONG_USES:
                open_["along_m"] += piece.metres
    for found in out:
        named = {k: v for k, v in found.pop("names").items() if k}
        found["road"] = max(named, key=named.get) if named else None
    return out


def rides_along(stretch: dict) -> bool:
    """Whether a stretch rides along the busy road rather than crossing it: ALONG_MIN_M or
    more, and most of it, on a named road's own carriageway (`stretches`' `along_m`)."""
    along = stretch.get("along_m", 0.0)
    return along >= ALONG_MIN_M and along * 2 >= stretch["to_m"] - stretch["from_m"]


def least_m(stretch: dict) -> float:
    """The least a stretch is walked from (and counted as ridden on the road from): MIN_M, or
    ALONG_MIN_M where it rides along the road."""
    return ALONG_MIN_M if rides_along(stretch) else MIN_M


def _measure(line: list) -> list[float]:
    along = [0.0]
    for a, b in zip(line, line[1:], strict=False):
        along.append(along[-1] + haversine(Point(*a[:2]), Point(*b[:2])))
    return along


def point_at(line: list, along: list[float], metres: float) -> list[float]:
    """The point `metres` along `line` (its cumulative measure `along`), as [lon, lat]."""
    metres = max(0.0, min(metres, along[-1]))
    for i in range(1, len(along)):
        if along[i] >= metres:
            span = along[i] - along[i - 1]
            t = (metres - along[i - 1]) / span if span > 0 else 0.0
            a, b = line[i - 1], line[i]
            return [
                round(a[0] + (b[0] - a[0]) * t, 6),
                round(a[1] + (b[1] - a[1]) * t, 6),
            ]
    return [round(line[-1][0], 6), round(line[-1][1], 6)]


def groups(found: list[dict]) -> list[list[dict]]:
    """The stretches as the walks are asked: a stretch and the next on the same leg under
    MIN_M on (a calm gap that short is not worth getting back on the bike for) are one
    group, asked as one walk first."""
    out: list[list[dict]] = []
    for stretch in found:
        last = out[-1][-1] if out else None
        if (
            last is not None
            and last.get("leg") == stretch.get("leg")
            and stretch["from_m"] - last["to_m"] < MIN_M
        ):
            out[-1].append(stretch)
        else:
            out.append([stretch])
    return out


def _whole(group: list[dict]) -> dict:
    """A group as one stretch, from its first run's start to its last's end, named for the
    road most of its busy metres are on."""
    longest = max(group, key=lambda s: s["to_m"] - s["from_m"])
    return {
        "from_m": group[0]["from_m"],
        "to_m": group[-1]["to_m"],
        "road": longest["road"],
        "pieces": [i for stretch in group for i in stretch["pieces"]],
        "busy_m": sum(s["to_m"] - s["from_m"] for s in group),
        "along_m": sum(s.get("along_m", 0.0) for s in group),
    }


def walks(
    found: list[dict],
    line: list,
    measured_m: float,
    route_m: float,
    walk: Callable[[list[float], list[float]], dict | None],
    roadside_m: Callable[[list], float | None],
    reds: list[float] | None = None,
) -> list[dict]:
    """The walks to offer past the stretches `found` (`stretches`): each stretch between
    MIN_M and MAX_M long, up to MOST asked, whose walk on foot (`walk(a, b)`, as
    `routing.walk_leg`) stays beside the road and off main roads' carriageways
    (`roadside_m(coordinates)`). Stretches a short gap apart are asked as one walk first, then
    each on its own (`groups`). `measured_m` is the pieces' whole measure and `route_m`
    the route's length as the router states it, which the directions are in; `line` is
    the route's coordinates. Each walk: {from_m, to_m (the directions' metres), road,
    ride_m, geometry, distance_m, duration_s, pieces, red_m}.

    `reds` (round 10; the r9 panel of 2026-12-11, Novice 2): where the route's red junctions
    are, in the stretches' measure. Columbia to Ellicott City turned left across a 40 mph
    road with no signal, rated red, at 10,765 m, and its walk along that road began at
    10,767 m: the rider was told to ride the turn, then get off. A stretch that begins
    within JOIN_GAP_M after a red junction is walked from JOIN_GAP_M before the junction
    instead (`_before_red`), so the junction is crossed on foot and the directions say the
    walk ahead of the turn; `red_m` is that junction's place in the directions' metres
    (None on any other walk). Where that longer walk cannot be offered, the stretch is
    asked from its own start as before, so no walk is lost to this. No new number."""
    if len(line) < 2 or measured_m <= 0:
        return []
    along = _measure(line)
    to_line = along[-1] / measured_m
    to_route = route_m / measured_m if route_m > 0 else 1.0
    out: list[dict] = []
    asked = 0

    def offered(stretch: dict) -> dict | None:
        ride_m = (stretch["to_m"] - stretch["from_m"]) * to_route
        a = point_at(line, along, stretch["from_m"] * to_line)
        b = point_at(line, along, stretch["to_m"] * to_line)
        leg = walk(a, b)
        if leg is None:
            return None
        if leg["distance_m"] > max(ride_m * DETOUR_RATIO, ride_m + DETOUR_SLACK_M):
            return None
        roadside = roadside_m(leg["geometry"]["coordinates"])
        if roadside is None or roadside > ROADSIDE_SLACK_M:
            return None
        red_m = stretch.get("red_m")
        return {
            "from_m": round(stretch["from_m"] * to_route),
            "to_m": round(stretch["to_m"] * to_route),
            "road": stretch["road"],
            "ride_m": round(ride_m, 1),
            "geometry": leg["geometry"],
            "distance_m": leg["distance_m"],
            "duration_s": leg["duration_s"],
            "pieces": stretch["pieces"],
            "red_m": None if red_m is None else round(red_m * to_route),
        }

    def busiest_first(group: list[dict]) -> float:
        return -sum(s["to_m"] - s["from_m"] for s in group)

    # The busiest groups are asked first, so a short run ridden along a road never takes the
    # ask a long one needs (MOST); the walks are answered in route order.
    for group in sorted(groups(found), key=busiest_first):
        whole = _whole(group)
        # The group as one walk where it is more than one run, then each run on its own.
        tries = [whole, *group] if len(group) > 1 else group
        for stretch in tries:
            span_m = (stretch["to_m"] - stretch["from_m"]) * to_route
            busy_m = stretch.get("busy_m", stretch["to_m"] - stretch["from_m"]) * to_route
            least = ALONG_MIN_M if stretch is not whole and rides_along(stretch) else MIN_M
            if busy_m < least or span_m > MAX_M:
                continue
            if asked >= MOST:
                return sorted(out, key=lambda w: w["from_m"])
            asked += 1
            early = _before_red(stretch, reds)
            # From before the red junction first; the stretch's own start where that fails
            # (not counted against MOST: it is the same stretch, and the same budget's time).
            walked = (early and offered(early)) or offered(stretch)
            if walked is None:
                continue
            out.append(walked)
            if stretch is whole:
                break
    return sorted(out, key=lambda w: w["from_m"])


def _before_red(stretch: dict, reds: list[float] | None) -> dict | None:
    """`stretch` begun JOIN_GAP_M before the red junction it starts just after (within
    JOIN_GAP_M: the turn onto the busy road, or the crossing into it), with `red_m`, that
    junction's place; None where it starts after no red junction (`walks`)."""
    start = stretch["from_m"]
    near = [m for m in reds or () if 0.0 <= start - m <= JOIN_GAP_M]
    if not near:
        return None
    red_m = min(near)
    return {**stretch, "from_m": max(0.0, red_m - JOIN_GAP_M), "red_m": red_m}


def _distance_words(metres: float) -> str:
    """US units first, metric in brackets: "0.3 mi (480 m)", or feet under a tenth."""
    if metres < METRES_PER_MILE / 10:
        feet = metres * FEET_PER_METRE
        feet = int(round(feet, -1)) if feet >= 100 else int(round(feet))
        return f"{feet} ft ({round(metres)} m)"
    return f"{metres / METRES_PER_MILE:.1f} mi ({round(metres, -1):.0f} m)"


def line(found: dict) -> str:
    """The directions' line: "At 1.2 mi (1.9 km): walk your bike on the sidewalk along
    Redland Road for 0.3 mi (480 m), about 6 min. The road is too busy to ride." """
    road = found["road"] or t("the busy road")
    minutes = max(1, round(found["duration_s"] / 60))
    return t(
        "At {where}: walk your bike on the sidewalk along {road} for {distance}, about"
        " {minutes} min. The road is too busy to ride.",
        where=point_words(found["from_m"]),
        road=road,
        distance=_distance_words(found["distance_m"]),
        minutes=minutes,
    )


def _entry(found: dict) -> dict:
    """`routemaker.describe._entry`'s shape, kind "walk", which the ride says ahead."""
    return {
        "kind": "walk",
        "from_m": found["from_m"],
        "to_m": found["to_m"],
        "from_mi": round(found["from_m"] / METRES_PER_MILE, 2),
        "to_mi": round(found["to_m"] / METRES_PER_MILE, 2),
        "street": found["road"],
        "tier": None,
        "facility": None,
        "turn": None,
        "severity": None,
        "via": None,
        "group": None,
        "surface": None,
        "text": line(found),
        "text_lanes_hidden": None,
        "relation_name": False,
    }


def with_entries(description: list[dict] | None, found: list[dict]) -> list[dict] | None:
    """A description list with the walks' entries in route order (each before the entry
    that starts where it does); None stays None."""
    if description is None or not found:
        return description
    pending = sorted((_entry(walk) for walk in found), key=lambda e: e["from_m"])
    out: list[dict] = []
    for entry in description:
        while pending and pending[0]["from_m"] <= entry["from_m"]:
            out.append(pending.pop(0))
        out.append(entry)
    out.extend(pending)
    return out


def time_change_s(found: list[dict], route_m: float, route_s: float) -> float:
    """What the walks add to the route's time: each walk's time less the time the route
    took to ride the stretch, its share of the router's time by length (an estimate; the
    junction delay along it is kept)."""
    if route_m <= 0:
        return 0.0
    per_m = route_s / route_m
    return sum(walk["duration_s"] - walk["ride_m"] * per_m for walk in found)


def public(found: list[dict]) -> list[dict]:
    """The walks as the answer carries them (`api.NoviceWalkOut`)."""
    return [
        {
            key: walk[key]
            for key in ("from_m", "to_m", "road", "ride_m", "geometry", "distance_m", "duration_s")
        }
        | {"text": line(walk), "red_m": walk.get("red_m")}
        for walk in found
    ]


# --- A run that cannot be walked: asked round, once -------------------------------------------


def _line_of(trip: dict) -> list:
    from . import routing

    return [p for leg in trip.get("legs") or [] for p in routing.decode_polyline6(leg["shape"])]


def ridden(read, line: list, walker) -> tuple[list[dict], float, float]:
    """`ridden_pieces` without the walked pieces: (left, busy, lts3)."""
    left, busy, lts3, _gone = ridden_pieces(read, line, walker)
    return left, busy, lts3


def unwalked_m(left: list[dict]) -> float:
    """The metres of the stretches left ridden (`ridden`'s `left`): `novice_round.unwalked_m`."""
    return sum(s["to_m"] - s["from_m"] for s in left)


def ridden_pieces(read, line: list, walker) -> tuple[list[dict], float, float, set[int]]:
    """A route read (`refine.Analysis`, its coordinates `line`) as a Novice rides it once its
    walks are made (`walker()` gives `walks` its two callables, `walk` and `roadside_m`, on a
    budget of their own): the stretches of MIN_M or more (ALONG_MIN_M where ridden along the
    road, `least_m`) left ridden, the metres of real LTS 4 or worse ridden (the walked pieces
    out), its metres of real LTS 3, and the indices of the pieces walked."""
    pieces, classes = read.pieces, read.rated_classes
    found = stretches([(0, len(pieces))], pieces, classes)
    measured = sum(p.metres for p in pieces)
    walk, roadside_m = walker()
    walked = walks(found, line, measured, read.length_m, walk, roadside_m)
    gone = {i for one in walked for i in one["pieces"]}
    left = [
        s for s in found if s["to_m"] - s["from_m"] >= least_m(s) and not set(s["pieces"]) <= gone
    ]
    busy = sum(
        p.metres
        for i, p in enumerate(pieces)
        if i not in gone and i < len(classes) and classes[i][0] in WALK_TIERS
    )
    lts3 = sum(p.metres for i, p in enumerate(pieces) if i < len(classes) and classes[i][0] == "3")
    return left, busy, lts3, gone


def exclusion_points(read, left: list[dict]) -> list[tuple[float, float]]:
    """Points on the stretches `left` ridden, about ROUND_SAMPLE_M apart, clear of the route's
    ends and stops (`refine._clear_of_ends`); at most ROUND_POINTS."""
    from . import refine

    on = {i for stretch in left for i in stretch["pieces"]}
    out: list[tuple[float, float]] = []
    at = 0.0
    since = ROUND_SAMPLE_M
    for i, piece in enumerate(read.pieces):
        at += piece.metres
        if i not in on:
            since = ROUND_SAMPLE_M
            continue
        since += piece.metres
        if since < ROUND_SAMPLE_M:
            continue
        if not refine._clear_of_ends(at - piece.metres / 2, read.length_m, read.via_m):
            continue
        out.append((piece.lon, piece.lat))
        since = 0.0
        if len(out) >= ROUND_POINTS:
            break
    return out


def junctions_worth(read, found, gain_m: float, ctx, stretches_off: int = 0) -> bool:
    """Whether the way round `found` is worth the junctions it adds over `read` for the LTS 4
    or worse it takes off (`gain_m`, ridden metres no longer ridden, in `stretches_off`
    stretches fewer left ridden): what it adds (`junction_added_m`) against what the LTS 4
    taken off allows (`junction_allowance_m`). Both sides are prices, and nothing refuses a
    way round outright.

    What it adds: the junction cost as this ride reads it (an orange read red,
    `Exposure.shift`; `Analysis.red_m`, metres of quiet riding weighed as LTS 4 metres are,
    OWNER-DECISIONS 259), each real red junction added (as the map draws it, never shifted:
    `refine.red_count`) counting for the plan's red price at least (`refine.red_price_s`, 25
    minutes of quiet riding at this ride's slider position, the owner's range 20-30 min,
    #1660), and each Avoid-rated junction added at its own penalty
    (`Analysis.avoid_junction_m`, 30 minutes, OWNER-DECISIONS 308).

    What is allowed: the LTS 4 taken off at the Avoid price, as the search itself prices it
    on this ride (`refine.avoid_figure_m`; Stephen, 2026-12-11: "treat LTS4+ like Avoid for
    Novice"): each metre at the ride's Avoid weight over its LTS 4 weight, and each stretch no
    longer entered at Avoid's entry charge in metres of quiet riding
    (`presets.AVOID_ENTRY_PENALTY_S`, 30 minutes, the router's own charge for entering an Avoid
    way). No number new.

    The r5 panel, 2026-12-11 (Novice finding 2): Columbia to Ellicott City kept 520 m of
    unwalked LTS 4 on Columbia Road when one ordinary crossing more, read red, vetoed the way
    round. The r7 panel (Novice 2.2): the weighing that replaced the veto counted the metres
    only (16 / 8 = 2 quiet metres each), a tenth of what the search charges for the same
    run, so 662 m ridden unwalked there was refused again on one or two ordinary crossings
    (1,600 to 4,000 ft each). The r8 panel (Novice 2): the veto left on a real red refused
    the same way round (0 m of LTS 4 ridden, one red against none) on its first line, before
    the allowance was read: two stretches entered at Avoid (30 minutes each) lost to one red
    (25 minutes). The weights are the ride type's own (item 250); weighing rather than a veto
    is the owner's rule (2026-12-10: "focus on moderating based on penalties and reasonable
    numbers")."""
    return junction_added_m(read, found, ctx) <= junction_allowance_m(gain_m, ctx, stretches_off)


def red_price_m(ctx) -> float:
    """A real red junction's price on this plan in metres of quiet riding: `refine.red_price_s`
    (seconds of quiet riding) at the plan's flat speed, as `refine.red_price_saved_m` turns it
    into metres. 0 on a context with no quiet cost."""
    from . import refine

    if ctx.quiet_cost <= 0:
        return 0.0
    return refine.red_price_s(ctx) * refine.QUIET_COST_FACTOR / ctx.quiet_cost


def junction_added_m(read, found, ctx) -> float:
    """The junction cost the way round `found` adds over `read`, in metres of quiet riding
    (`junctions_worth`): the junction cost as the ride reads it (`Analysis.red_m`), the real
    red junctions it adds counted for their price at least (`red_price_m` each, less what
    their own cost already counted, as `refine.red_price_saved_m` counts a red taken off),
    and the Avoid-rated junctions it adds or takes off at their penalty."""
    from . import refine

    cost = found.red_m - read.red_m
    reds = max(refine.red_count(found) - refine.red_count(read), 0)
    priced = max(reds * red_price_m(ctx) - max(cost, 0.0), 0.0)
    return cost + priced + (found.avoid_junction_m - read.avoid_junction_m)


def junction_allowance_m(gain_m: float, ctx, stretches_off: int = 0) -> float:
    """The junction cost (metres of quiet riding) a way round may add for the LTS 4 it takes
    off (`junctions_worth`)."""
    from . import presets

    weights = ctx.exposure
    per_m = weights.avoid / weights.lts4 if weights.lts4 > 0 else 1.0
    entry_m = presets.AVOID_ENTRY_PENALTY_S / ctx.quiet_cost if ctx.quiet_cost > 0 else 0.0
    return max(gain_m, 0.0) * per_m + max(stretches_off, 0) * entry_m


def figures(read, left: list[dict], busy_m: float, lts3_m: float) -> dict:
    """A route as the novice round weighed it, for the answer (`novice_round.refused_route`,
    `novice_round.direct`): its length, the LTS 4 left ridden after its walks (the stretches'
    metres and all of it, crossings too), its real LTS 3, its junction cost as this ride
    reads it, and its real red junctions."""
    from . import refine

    out = {
        "length_m": round(read.length_m, 1),
        "unwalked_m": round(unwalked_m(left), 1),
        "lts4_ridden_m": round(busy_m, 1),
        "lts3_m": round(lts3_m, 1),
    }
    if read.events is not None:
        # Left out for a route refused before its junctions were read (`settle`,
        # `direct_instead`: the tests that need none come first, and the reading is not made
        # for a route they have already refused).
        out |= {"junction_m": round(read.red_m, 1), "reds": refine.red_count(read)}
    return out


def never_walked(read) -> list[dict]:
    """The stretches of real LTS 4 or worse on a route read that no walk is ever asked for:
    longer than MAX_M (about half a mile), as `walks` measures a stretch (in the route's own
    metres), which skips them and any group they are in. Known from the trace alone, before
    any walk is asked of the router."""
    pieces = read.pieces
    measured = sum(p.metres for p in pieces)
    if measured <= 0:
        return []
    to_route = read.length_m / measured if read.length_m > 0 else 1.0
    return [
        s
        for s in stretches([(0, len(pieces))], pieces, read.rated_classes)
        if (s["to_m"] - s["from_m"]) * to_route > MAX_M
    ]


def adds_unwalked(read, trip: dict, whole, whole_trip: dict, ctx) -> bool:
    """Whether a way round (`read`, its `trip`) a pass after the novice round found leaves
    more real LTS 4 or worse ridden than the route it would replace (`whole`), each after its
    own walks (`ridden`, by `Context.novice_walker`): more by the top figure's tie step
    (`refine.MAXCALM_STEPS`) in the stretches left ridden (`unwalked_m`). Only on a ride that
    prices real LTS 4 as Avoid (Novice and Nervous); with no walker no walk is assumed on
    either route.

    The r7 panel of 2026-12-11 (Novice 2.1): Vienna to Tysons, the red pass took a way round
    two red junctions that rides 264 m of Chain Bridge Road at LTS 4.5 with no sidewalk,
    where the route it replaced had every such stretch walked. Nothing after the novice round
    read LTS 4 as Avoid, so the pass undid it. The walks of the route kept are the plan's own,
    found once (`routing`'s `walks_found`); the way round's are asked on the walks' own small
    budget (BUDGET_S), and only for a way round that has such a stretch at all."""
    from . import refine

    if not refine.lts4_as_avoid(ctx):
        return False
    step = refine.MAXCALM_STEPS[0]
    stretches_of = lambda r: [  # noqa: E731
        s
        for s in stretches([(0, len(r.pieces))], r.pieces, r.rated_classes)
        if s["to_m"] - s["from_m"] >= least_m(s)
    ]
    raw = unwalked_m(stretches_of(read))
    if raw <= step:
        return False
    walker = getattr(ctx, "novice_walker", None)
    if walker is None:
        return raw > unwalked_m(stretches_of(whole)) + step
    left, _busy, _lts3 = ridden(read, _line_of(trip), walker)
    if unwalked_m(left) <= step:
        return False
    kept, _busy, _lts3 = ridden(whole, _line_of(whole_trip), walker)
    return unwalked_m(left) > unwalked_m(kept) + step


def as_walked(read, gone: set[int]):
    """A reading with its walked pieces (`ridden_pieces`' `gone`) out of the top figure: their
    metres leave `lts4_m`, and `avoid_m` or `lts45_m` where they were counted there, as the
    search's classes read them (shifted on Novice, hill-weighted, `Analysis.hill`). What the
    worth rule then weighs is the route as this rider rides it."""
    import dataclasses

    lts4 = avoid = lts45 = 0.0
    for i in gone:
        if i >= len(read.classes) or i >= len(read.pieces):
            continue
        cls = read.classes[i]
        if cls[0] not in WALK_TIERS:
            continue
        metres = float(read.pieces[i].metres) * (read.hill[i] if i < len(read.hill) else 1.0)
        lts4 += metres
        if cls[0] == "5":
            avoid += metres
        elif getattr(cls, "half", False):
            lts45 += metres
    if not lts4:
        return read
    return dataclasses.replace(
        read,
        lts4_m=max(0.0, read.lts4_m - lts4),
        avoid_m=max(0.0, read.avoid_m - avoid),
        lts45_m=max(0.0, read.lts45_m - lts45),
    )


def direct_instead(
    trip: dict, direct: dict, ctx, walker, middle: Callable[[], dict | None] | None = None
) -> tuple[dict, dict | None]:
    """The route a Novice plan answers where its calm route is a long way round: past the
    detour warning's line (`routemaker.detour.NOTE_MAX_RATIO`, 1.5 times the most direct
    route, the literature's limit as the warning uses it; no new number) the direct route
    `direct` is read too, with its walks made (`ridden`), and taken where

    - it leaves no stretch of real LTS 4 or worse ridden (`unwalked`), and no more of it in
      crossings than the plan's route rides by a crossing's length (MIN_M; `lts4`);
    - it adds no real red or Avoid-rated junction (`junctions`);
    - and the plan's longer route is not calmer and worth its miles over it by the search's
      own rule, each read as walked (`as_walked`; `refine.calmer`, `refine.stress_saved_m`
      against `refine.distance_charge_m`: `worth`).

    No cap is put back (Stephen, 2026-12-11: "No cap"): a direct route with LTS 4 that cannot
    be walked always loses, at any length, and a long way round that saves its miles' worth of
    LTS 3 stays. The r7 panel (Novice 2.3): Sarasota Bayfront to Siesta Key answered 14.56 mi,
    2.17 times the direct route, 7.1 mi more to save about 220 m of LTS 3, to miss 52 m of
    LTS 4 on Siesta Drive that this rider now walks. The Avoid entry charge is in the router's
    own costing, which cannot know a run has a sidewalk, so the search never saw the short
    route; with the direct guard gone for Novice nothing read it again.

    A middle route (round 9; the r8 panel of 2026-12-11, Novice 3): the same trip stayed 2.17
    times the direct route because the fully direct one (6.71 mi, 1,634 m of LTS 4 with no
    sidewalk) was the only shorter route read, and was refused, rightly; the 7.33 mi route
    between the two, the one Default and Tandem are fitted to there, was never read. So where
    the direct route is refused, `middle()` is asked for one more route (`routing`'s: the
    calmest of the ride's own routes at busier slider positions that is within that same 1.5
    times the direct route, by the direct guard's ladder of positions,
    `routing._novice_middle_route`), and it is weighed by the same four tests, against the plan's
    route. Nothing is asked where the direct route is taken; the ladder is five router calls
    at most, inside the late deadline and a budget of its own (BUDGET_S).

    The second value is what was weighed (`novice_round.direct`: both routes' figures,
    `taken`, and `refused`, the first test the direct route failed; `middle`, the same for
    the middle route where one was read: its figures, `at` the slider position it was found
    at, `refused`, `saved_m`, `charge_m`; `why` "same_route" where it is the direct route or
    the plan's own again and so not read; `taken_route`, "direct" or "middle"), None where
    the route is within that line. The direct route itself is the one the detour warning
    asks for; each reading and its walks are inside the late deadline and the walks' own
    budget.

    Planning time (round 9): a shorter route with a stretch of LTS 4 too long ever to be
    walked (`never_walked`, past MAX_M) is refused `unwalked` from its trace alone: its
    junctions are not read and no walk is asked of the router for it (its figures then carry
    no `junction_m` or `reds`, and `walks_asked` false; `unwalked_m` is those stretches'
    metres). The verdict is the one the full reading gave."""
    from routemaker import detour as detour_rules

    from . import refine, routing

    direct_m = routing._trip_length_m(direct)
    route_m = routing._trip_length_m(trip)
    if direct_m <= 0 or route_m <= detour_rules.NOTE_MAX_RATIO * direct_m:
        return trip, None
    info: dict = {"taken": False, "refused": None, "limited": None}
    deadline = refine.late_deadline(ctx)
    try:
        read = refine.analyse(trip, ctx, deadline)
        if read is None or read.events is None or not direct.get("legs"):
            info["limited"] = "untraced"
            return trip, info
        ours = ridden_pieces(read, _line_of(trip), walker)
        info["route"] = figures(read, ours[0], ours[1], ours[2])
        weighed = _weigh_shorter(read, ours, direct, ctx, walker, deadline)
        if weighed is None:
            info["limited"] = "untraced"
            return trip, info
        info.update(weighed)
        info["direct"] = info.pop("figures")
        if info["refused"] is None:
            info["taken"], info["taken_route"] = True, "direct"
            return direct, info
        between = middle() if middle is not None else None
    except routing.PlanCancelled:
        raise
    except (routing.DeadlineExceeded, routing.RouterUnavailable, routing.RouterRefused):
        info["limited"] = "time"
        return trip, info
    except Exception:  # noqa: BLE001 - a plan is answered without the check
        logger.warning("the direct route could not be weighed", exc_info=True)
        info["limited"] = "error"
        return trip, info
    if between is None:
        return trip, info
    middle_trip, at = between
    if not middle_trip.get("legs") or _shapes(middle_trip) in (_shapes(direct), _shapes(trip)):
        # Nothing new to read, and the answer says so (round 10: no silent return).
        info["middle"] = {"at": at, "limited": None, "why": "same_route"}
        return trip, info
    said: dict = {"at": at, "limited": None}
    info["middle"] = said
    try:
        weighed = _weigh_shorter(read, ours, middle_trip, ctx, walker, deadline)
    except routing.PlanCancelled:
        raise
    except (routing.DeadlineExceeded, routing.RouterUnavailable, routing.RouterRefused):
        said["limited"] = "time"
        return trip, info
    except Exception:  # noqa: BLE001 - a plan is answered without the check
        logger.warning("the middle route could not be weighed", exc_info=True)
        said["limited"] = "error"
        return trip, info
    if weighed is None:
        said["limited"] = "untraced"
        return trip, info
    said.update(weighed.pop("figures"))
    said.update(weighed)
    if said["refused"] is None:
        info["taken"], info["taken_route"] = True, "middle"
        return middle_trip, info
    return trip, info


def _shapes(trip: dict) -> tuple:
    return tuple(leg.get("shape", "") for leg in trip.get("legs") or [])


def _weigh_shorter(read, ours: tuple, shorter: dict, ctx, walker, deadline) -> dict | None:
    """A shorter route weighed against the plan's long one (`direct_instead`: `read`, and
    `ours`, its `ridden_pieces`): {figures, refused (the first test it failed, None where it
    passes all four), saved_m, charge_m (where the worth rule was read)}; None where it cannot
    be traced."""
    from . import refine

    _left, busy, _lts3, gone = ours
    # The trace alone first: a stretch no walk is ever asked for settles `unwalked`.
    traced = refine.analyse(shorter, ctx, deadline, with_events=False)
    if traced is None:
        return None
    hopeless = never_walked(traced)
    if hopeless:
        raw = ridden_pieces(traced, [], lambda: (lambda a, b: None, lambda line: None))
        return {
            "figures": figures(traced, hopeless, raw[1], raw[2]) | {"walks_asked": False},
            "refused": "unwalked",
        }
    found = refine.analyse(shorter, ctx, deadline)
    if found is None or found.events is None:
        return None
    d_left, d_busy, d_lts3, d_gone = ridden_pieces(found, _line_of(shorter), walker)
    mine, theirs = as_walked(read, gone), as_walked(found, d_gone)
    saved = refine.stress_saved_m(theirs, mine, ctx)
    charge = refine.distance_charge_m(
        found.length_m,
        read.length_m,
        ctx,
        refine.charged_m(read, ctx) - refine.charged_m(found, ctx),
    )
    tests = (
        ("unwalked", not d_left),
        ("lts4", d_busy - busy <= MIN_M),
        (
            "junctions",
            refine.red_count(found) <= refine.red_count(read)
            and found.avoid_junction_m <= read.avoid_junction_m + 1.0,
        ),
        ("worth", not (refine.calmer(mine, theirs, ctx) and saved >= charge)),
    )
    return {
        "figures": figures(found, d_left, d_busy, d_lts3),
        "refused": next((name for name, passed in tests if not passed), None),
        "saved_m": round(saved, 1),
        "charge_m": round(charge, 1),
    }


def settle(trip: dict, ctx, walker) -> tuple[dict, dict]:
    """The route a Novice plan answers where a busy stretch cannot be walked: the plan's own
    request asked once more with points on those stretches excluded, and its route taken where,
    after its own walks, it rides at least MIN_M less of real LTS 4 or worse, adds no more
    LTS 3 than the LTS 4 it takes off, adds no more junction cost than the LTS 4 it takes off
    is worth (`junctions_worth`: a real red junction added at its price, an Avoid-rated one at
    its penalty, neither a veto), is not past the ceiling where `trip` is not, and keeps a
    loop's way back apart. What was done is logged and is `novice_round` on the answer;
    `refused` names the first of those tests a way round asked for failed (`gain`, `lts3`,
    `junctions`, `ceiling`, `loop`), with that route's figures and the plan's (`refused_route`
    or, where it was taken, `taken_route`; `route`: `figures`). `walker`: as `ridden`."""
    from . import refine, routing

    info: dict = {
        "unwalked_m": 0.0,
        "asked": False,
        "taken": False,
        "limited": None,
        "refused": None,
    }
    deadline = refine.late_deadline(ctx)
    try:
        read = refine.analyse(trip, ctx, deadline)
        if read is None:
            info["limited"] = "untraced"
            return trip, info
        left, busy, lts3 = ridden(read, _line_of(trip), walker)
        info["unwalked_m"] = round(unwalked_m(left), 1)
        if not left:
            return trip, info
        more = exclusion_points(read, left)
        if not more:
            info["limited"] = "no_way_round"
            return trip, info
        base = {k: v for k, v in ctx.request.items() if k != "alternates"}
        excludes = [
            *(base.get("exclude_locations") or []),
            *(ctx.level_excludes or []),
            *({"lon": x, "lat": y} for x, y in more),
        ]
        info["asked"] = True
        answer, _timed_out = routing._route(
            ctx.variant, {**base, "exclude_locations": excludes}, deadline
        )
        again = answer.get("trip") or {}
        # The trace alone first (round 9, planning time): the first two tests need no
        # junction, so a way round they refuse is not read for its junctions (Bowie to Jug
        # Bay, r8: an 84 km way round refused on `gain` was read in full).
        found = (
            refine.analyse(again, ctx, deadline, with_events=False) if again.get("legs") else None
        )
        if found is None:
            info["limited"] = "untraced"
            return trip, info
        found_left, found_busy, found_lts3 = ridden(found, _line_of(again), walker)
        gain = busy - found_busy
        early = (
            ("gain", gain >= min(MIN_M, info["unwalked_m"])),
            ("lts3", found_lts3 - lts3 <= gain),
        )
        if all(passed for _name, passed in early):
            found = refine.analyse(again, ctx, deadline)
            if found is None or found.events is None:
                info["limited"] = "untraced"
                return trip, info
    except routing.PlanCancelled:
        raise
    except routing.RouterRefused:
        info["limited"] = "no_way_round"
        return trip, info
    except (routing.DeadlineExceeded, routing.RouterUnavailable):
        info["limited"] = "time"
        return trip, info
    except Exception:  # noqa: BLE001 - a plan is answered without the round
        logger.warning("the unwalkable-stretch round could not run", exc_info=True)
        info["limited"] = "error"
        return trip, info
    off = len(left) - len(found_left)
    info["refused"] = next((name for name, passed in early if not passed), None)
    if info["refused"] is None:
        # Each read only where the ones before it pass: these three need the junctions.
        tests = (
            ("junctions", lambda: junctions_worth(read, found, gain, ctx, off)),
            (
                "ceiling",
                lambda: (
                    not (
                        refine.too_long(found.length_m, ctx, found)
                        and not refine.too_long(read.length_m, ctx, read)
                    )
                ),
            ),
            ("loop", lambda: not refine.loop_refused(found, ctx)),
        )
        info["refused"] = next((name for name, passed in tests if not passed()), None)
    # What decided, on the answer, taken or refused (the r7 panel: a refusal could not be
    # read; round 9: nor could a way round taken): the two routes' figures, the junction cost
    # the LTS 4 taken off allowed and, where the junctions were read, what the way round adds
    # against it (`junction_added_m`: a real red junction at its price, `red_price_m`).
    weighed = figures(found, found_left, found_busy, found_lts3) | {
        "junction_allowed_m": round(junction_allowance_m(gain, ctx, off), 1)
    }
    if found.events is not None and read.events is not None:
        weighed["junction_added_m"] = round(junction_added_m(read, found, ctx), 1)
        weighed["red_price_m"] = round(red_price_m(ctx), 1)
    info["refused_route" if info["refused"] is not None else "taken_route"] = weighed
    info["route"] = figures(read, left, busy, lts3)
    if info["refused"] is None:
        info["taken"] = True
        # The later ways round (the red pass, the Avoid-junction pass) keep off them too.
        ctx.level_excludes.extend({"lon": x, "lat": y} for x, y in more)
        return again, info
    return trip, info
