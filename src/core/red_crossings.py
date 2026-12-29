"""A very high stress (red) crossing, and then a high stress (orange) one, still on the
answer where no crossing search ran on the whole route: the way round, asked for and taken
where it is better.

The owner, of a planned route that left the Mount Vernon
Trail at Belle Haven to cross the George Washington Parkway at grade at Tulane Dr, with no
signal: "That's been the chief complaint about my routing tool and I thought it was fixed.
It's taking people onto dangerous intersections." The crossing was priced and drawn red
(PR #1026), but nothing looked for a way round it:

- the crossing search (`core.refine.refine`) runs only on a plan whose points are within
  `refine.REFINE_MAX_SPAN_M` (30 km, 19 mi then; 60 km, 37 mi since v0.27.0) of straight
  line, leg by leg added up, so a long or many-stop plan on any ride type but Trailmaxxing
  answered the router's own line with its red crossings drawn and not avoided
  (`routing._refine_limit`, "span");
- Trailmaxxing's long plans (`refine.refine_long`) search only the legs with busy road on
  them, so a leg whose only fault was a red crossing kept it.

So after the search, on every plan where it did not run over the whole route with at
least one round (`searched` false), the answer is read (`refine.analyse`, which the answer
then reuses), and each red crossing is asked round, the worst first (`reds_of`), those
near its ends and stops too (routing hunt 4, J4-1). A red is
what the map draws red, and a trail crossing drawn orange only because no signal is mapped
whose cost is red-level (`refine.avoidance_severity`, the 2026-11-08 hunt, J1).

How each is asked round (the 2026-11-08 hunt, S1, P1 and R1/H4). The first version asked
once, from the plan's own request with every red excluded together. One red with no way
round (the approach to the only bridge) kept every red; and the plan's own request is not
the route answered: it has no climb the hill seek routed through (Mountain Goat), none of
Mountain Bike's exclusions of trails above the rider's level, none of the stops' fewer
repeats, and on a loop none of the way back `refine.make_loop` made (OWNER-DECISIONS 266:
a loop's way back is not merged into the way out), so the pass could not run on a loop at
all. Now:

1. Where the plan is plain (one leg, not a loop, no climb sought, no level exclusions), the
   whole plan is asked once with every red excluded, as before (`around_request`), with the
   request's own exclusions kept.
   A red near an end (`near_end`) is left out of this ask (routing hunt 4, J4-1 review):
   where it is a cul-de-sac's only exit the router would find no route for any of them.
2. Then each red still on the route, worst first, is asked round alone (those near an
   end after the clear ones, and by the narrow window only, `queue`): the stretch of the
   route from `WINDOWS_M` before it to as far after it (within its leg) is asked again with
   that red excluded (`window_request`, each end a break facing the way the route goes),
   and the answer spliced in its place (`splice_leg`). The rest of the route is untouched,
   so a loop keeps its way back, a seek its climb and the stops their legs. A wider window
   is tried where the narrow one finds no way round. A red with no way round is dropped
   and the next one tried.

Every ask excludes, besides the red, the request's own exclusions, Mountain Bike's level
exclusions (`refine.Context.level_excludes`) and the reds already ridden round. A way
round replaces the route where it has fewer red crossings, the search's own rule prefers
it (`refine.better`: the score, which prices each red at `RED_DETOUR_S` of quiet riding on
top of its cost, or the stress order at the top of the slider, with the worth-its-miles
rule), it is no busier by the Traffic-wins guard (each red counted at its cost,
`refine._busier`'s rule), at the top of the slider not past the ceiling where the route
was not, on a loop no more of the way back on the way out than the loop has
(`refine.loop_refused`), and on a climb seek not flatter (`CLIMB_KEPT`). Each red taken
round is added to `Context.red_excludes`, which the Avoid-junction pass asks with.

Orange crossings too, where no search ran (the owner, 2026-12-16, of DC to Richmond, 314 km,
57 crossings at stress 3 or more: "The line is very calm, but there's a lot of high stress
intersections. Make sure it's also considering that."; and "people don't want to have
horrible crossings just because they are riding far"). After the whole-plan ask the legs are
cut into stretches (`cut`), every red is asked round by its own window (step 2), then each
stretch with two or more busy crossings not yet asked is asked again once with all of them
excluded, the costliest first (`by_cost`), and each orange left by its own window. An orange's
way round is kept where it adds no red, lowers the busy crossings' cost (`busy_ft`) and passes
the same tests (`takes`). The legs are joined again and read once (`_joined`). The score
prices an orange at its cost; `RED_DETOUR_S` stays the reds'.

Bounded: at most `MAX_ASKS` router calls, inside the plan's clock keeping the answer's
reserve (`refine.late_deadline`); where no search ran, up to `asks_for` on a long route, those
past `MAX_ASKS` inside the pass's own time (`refine.red_reserve_s`), which on a long
Trailmaxxing plan the legs' searches leave it (S2). The answer says how many busy crossings
it read on the route (`busy`), asked round (`asked`) and left unasked (`unasked`); `limited`
is "asks" where its asks or its own time ran out, "time" where the plan's clock did,
"time_orange" where the plan's clock ran out with no red left unasked. Never on a Mass Ride
(its crossings are priced for the group and its route held to the direct roadway), a
followed line or Go's first route.
"""

from __future__ import annotations

import itertools
import logging
import math

from routemaker import intersections as model
from routemaker.geo import Point, bearing_lonlat, haversine, haversine_lonlat

from . import dedodge, novice_walks, parallel, refine, routing

logger = logging.getLogger(__name__)

# The least time (seconds) left before the answer's reserve to start: a route call and
# its reading.
MIN_START_S = 4.0
# And to ask round one more red.
MIN_ASK_S = 2.0
# The most red crossings excluded in one whole-plan ask (the first round): past this many
# the plan is a mess the one ask will not fix, and Valhalla's own limit on exclusions is 200.
MAX_REDS = 20
MAX_EXCLUDES = 200
# The most router calls the pass makes, all rounds together.
MAX_ASKS = 6
# Where no search ran, a longer route has more of them: one for every ASK_EVERY_M of route,
# never under MAX_ASKS nor over MAX_ASKS_LONG (`asks_for`; DC to Richmond, 314 km: 32, for its
# 12 stretches' asks, two each where the router finds no path facing the route, and the
# single crossings' asks after them). The asks past MAX_ASKS start only inside the pass's own
# time (`refine.red_reserve_s`). Both our default, unmeasured.
ASK_EVERY_M = 10_000.0
MAX_ASKS_LONG = 40
# Where no search ran, each leg is cut into stretches of about STRETCH_M (`cut`, a leg under
# twice it is one), each asked again with every busy crossing on it left out. Our default,
# unmeasured: a window route of a few minutes' riding, as long as a ride's detour around a
# town's crossings.
STRETCH_M = 25_000.0
# A cut is moved up to CUT_SLACK_M either way to a vertex clear of busy crossings (`cut`).
# Our default, unmeasured.
CUT_SLACK_M = 2_000.0
# The `info` keys only the pass reads, taken out before it answers.
INTERNAL = ("until", "max_asks", "asked_keys", "upcoming", "ahead")
# How many of the asks that follow, should no way round be taken, are made on the pool while
# one is read (`_ask_ahead`). Our default.
ASKS_AHEAD = 2
# How far before and after a red (metres along the route, within its leg) the stretch
# asked again around it runs: the narrow one first, the wide one where it found no way
# round. 2 km takes in a block or two of grid either side and the trail a crossing left
# (Belle Haven to the Tulane Dr crossing is under a kilometre); 5 km the next river or
# rail crossing over.
WINDOWS_M = (2000.0, 5000.0)
# The router must place the way round's ends this close to the stretch's (metres).
SNAP_M = 15.0
# On a climb seek a way round must keep at least this share of the route's climbing.
CLIMB_KEPT = 0.9


def reds_of(read: refine.Analysis) -> list:
    """The route's red crossings, the worst first: as the map draws them, and the capped
    trail crossings that cost as much (`refine.avoidance_severity`). One near the start, the
    end or a stop is asked round as any other (routing hunt 4, J4-1: within
    `refine.ENDPOINT_CLEARANCE_M` of them it was left, often the arterial crossing nearest
    the rider's home, even where the way round cost nothing); its exclusion takes out only
    the edges at its node, and one with no way round (the only exit from a cul-de-sac) is
    dropped when its ask finds no route."""
    found = [e for e in read.events or () if refine.avoidance_severity(e) == model.RED]
    return sorted(found, key=lambda e: -e.cost_ft)


def busy_of(read: refine.Analysis) -> list:
    """`reds_of`, then the orange crossings (`refine.avoidance_severity`: cost from
    `intersections.ORANGE_MIN_FT`, the LTS 3 crossing), the costliest first."""
    found = [e for e in read.events or () if refine.avoidance_severity(e) == model.ORANGE]
    return reds_of(read) + sorted(found, key=lambda e: -e.cost_ft)


def busy_ft(read: refine.Analysis) -> float:
    """The red and orange crossings' summed cost, feet."""
    return sum(e.cost_ft for e in busy_of(read))


def asks_for(length_m: float) -> int:
    """The pass's most router calls on a route of `length_m` where no search ran
    (`ASK_EVERY_M`)."""
    return min(MAX_ASKS_LONG, max(MAX_ASKS, math.ceil(length_m / ASK_EVERY_M)))


def stretch_count(length_m: float) -> int:
    """How many stretches `cut` makes of a leg of `length_m`: one for each whole STRETCH_M."""
    return max(1, int(length_m // STRETCH_M))


def _piece(leg: dict, shape: list, along: list, a: int, b: int) -> dict:
    """Vertices `a` to `b` of the leg as a leg: its share of the length, time and cost, its
    heights (as `splice_leg` shares them), and its maneuvers."""
    share = (along[b] - along[a]) / along[-1] if along[-1] > 0 else 0.0
    before = leg.get("summary") or {}
    summary = {
        **before,
        **{k: before[k] * share for k in ("length", "time", "cost") if k in before},
    }
    piece = {"shape": dedodge.encode_polyline6(shape[a : b + 1]), "summary": summary}
    heights = leg.get("elevation")
    if heights:
        interval = routing.ELEVATION_INTERVAL_M
        piece["elevation"] = heights[round(along[a] / interval) : round(along[b] / interval) + 1]
    if leg.get("maneuvers"):
        piece["maneuvers"] = dedodge.moves_between(leg["maneuvers"], along, a, b)
    return piece


def cut(trip: dict, read: refine.Analysis) -> tuple[dict, list[int], list[dict]]:
    """The trip with each leg cut into `stretch_count` stretches, each a leg of its own, so a
    way round one is read with only it traced again (`refine.analyse` keeps each leg's trace);
    the leg each came from; and the legs as cut, for `join`. Each cut is the vertex within
    CUT_SLACK_M of an even share nearest it at least twice `refine.ENDPOINT_CLEARANCE_M` from
    any busy crossing (else the farthest), so few crossings are near a cut (`near_end`). The
    trip itself where no leg is cut."""
    spots = [(e.lon, e.lat) for e in busy_of(read)]
    clear_m = 2 * refine.ENDPOINT_CLEARANCE_M
    legs: list[dict] = []
    owners: list[int] = []
    for number, leg in enumerate(trip.get("legs") or []):
        shape = routing.decode_polyline6(leg.get("shape", ""))
        steps = (haversine_lonlat(a, b) for a, b in zip(shape, shape[1:], strict=False))
        along = list(itertools.accumulate(steps, initial=0.0))
        n = stretch_count(along[-1]) if len(shape) > 2 else 1
        cuts = [0]
        for k in range(1, n):
            target = along[-1] * k / n
            band = [
                c
                for c in range(cuts[-1] + 1, len(shape) - 1)
                if abs(along[c] - target) <= CUT_SLACK_M
            ]
            if not band:
                continue
            mid = shape[band[len(band) // 2]]
            near = [p for p in spots if haversine_lonlat(mid, p) <= 2 * CUT_SLACK_M]
            best = None
            for c in band:
                gap = min((haversine_lonlat(shape[c], p) for p in near), default=clear_m)
                rank = (min(gap, clear_m), -abs(along[c] - target))
                if best is None or rank > best[0]:
                    best = (rank, c)
            cuts.append(best[1])
        cuts.append(len(shape) - 1)
        if len(cuts) == 2:
            legs.append(leg)
            owners.append(number)
            continue
        for a, b in zip(cuts, cuts[1:], strict=False):
            legs.append(_piece(leg, shape, along, a, b))
            owners.append(number)
    if len(legs) == len(trip.get("legs") or []):
        return trip, owners, legs
    return {**trip, "legs": legs}, owners, legs


def join(trip: dict, owners: list[int], before: dict, pieces: list[dict]) -> dict:
    """`cut` undone: each leg of `before` (the trip cut into `pieces`) one leg again, its own
    where none of its stretches changed; `before` itself where none did."""
    legs = []
    for number, leg in enumerate(before.get("legs") or []):
        now = [p for p, o in zip(trip["legs"], owners, strict=True) if o == number]
        was = [p for p, o in zip(pieces, owners, strict=True) if o == number]
        if all(p is q for p, q in zip(now, was, strict=True)):
            legs.append(leg)
            continue
        if len(now) == 1:
            legs.append(now[0])
            continue
        points: list = []
        heights: list = []
        moves: list = []
        for k, part in enumerate(now):
            shape = routing.decode_polyline6(part.get("shape", ""))
            for move in dedodge.shifted(part.get("maneuvers") or [], max(0, len(points) - 1)):
                if (
                    moves
                    and move["type"] == dedodge.CONTINUE
                    and move.get("street_names") == moves[-1].get("street_names")
                ):
                    # The maneuver the cut ran across: one again.
                    moves[-1]["end_shape_index"] = move["end_shape_index"]
                    for key in ("length", "time"):
                        moves[-1][key] = (moves[-1].get(key) or 0.0) + (move.get(key) or 0.0)
                else:
                    moves.append(move)
            points += shape[1:] if k else shape
            own = part.get("elevation") or []
            heights += own[1:] if k else own
        summary = dict(leg.get("summary") or {})
        for key in ("length", "time", "cost"):
            if all(key in (p.get("summary") or {}) for p in now):
                summary[key] = sum(p["summary"][key] for p in now)
        joined = {**leg, "shape": dedodge.encode_polyline6(points), "summary": summary}
        if leg.get("elevation"):
            joined["elevation"] = heights
        if leg.get("maneuvers"):
            joined["maneuvers"] = moves
        legs.append(joined)
    if all(a is b for a, b in zip(legs, before.get("legs") or [], strict=True)):
        return before
    return {**trip, "legs": legs}


def by_cost(read: refine.Analysis, legs: int, skip=frozenset()) -> list[tuple[int, list]]:
    """Each leg (a stretch, once `cut`) with two or more busy crossings clear of its ends and
    the route's (`near_end`) and not in `skip` (asked already), and those (the worst first, at
    most MAX_EXCLUDES), the leg whose crossings cost the most first. A crossing alone on its
    stretch, or near an end, is left to its own window (`_round`), which strays less far from
    the route."""
    found: dict[int, list] = {}
    for e in busy_of(read):
        if not near_end(read, e) and _key(e) not in skip:
            found.setdefault(_leg_at(read, e.m), []).append(e)
    out = [(n, es[:MAX_EXCLUDES]) for n, es in found.items() if len(es) >= 2 and n < legs]
    return sorted(out, key=lambda item: -sum(e.cost_ft for e in item[1]))


def near_end(read: refine.Analysis, red) -> bool:
    """Whether `red` is within `refine.ENDPOINT_CLEARANCE_M` of the route's start, end or a
    leg boundary: possibly the only way out of a cul-de-sac, with no way round."""
    return not refine._clear_of_ends(red.m, read.length_m, read.via_m)


def queue(read: refine.Analysis, oranges: bool = False) -> list:
    """`reds_of`, the reds clear of the ends first (worst first), then those near an end
    (worst first). A red near an end may have no way round (the cul-de-sac), and its asks
    are not to spend the pass's `MAX_ASKS` before the clear ones are asked (routing hunt 4,
    J4-1 review). With `oranges`, the orange crossings after every red, the same way."""
    out = []
    for group in (reds_of(read), busy_of(read)[len(reds_of(read)) :] if oranges else []):
        out += [e for e in group if not near_end(read, e)]
        out += [e for e in group if near_end(read, e)]
    return out


def exclusion(red) -> dict:
    """One red crossing as `exclude_locations` has it: every edge at its node
    (`refine.CROSSING_EXCLUDE_RADIUS_M`), never the sidepath or bridge a few metres off."""
    return {"lon": red.lon, "lat": red.lat, "radius": refine.CROSSING_EXCLUDE_RADIUS_M}


def exclude_both(
    read: refine.Analysis, than: refine.Analysis, reds: bool = True, descents: bool = True
) -> list[dict]:
    """What a way round (`read`) is asked again without, so that it misses a red junction
    and a very steep stretch both (the one helper for it; the r7 panel of 2026-12-11,
    Cargo 2): the red crossings it rides that `than` does not, each as `exclusion` has it
    (at most MAX_REDS), and its very steep descents' points (`refine.very_steep_points`,
    read on a plan for ice). The red pass asks so where a way round a red was not taken
    and adds 8% descent on a plan for ice (`held_steep`); the steep round where a way round
    a very steep stretch lost on the score or as busier (`steep_round.settle`, which
    excludes its own stretches and passes `descents` False)."""
    out: list[dict] = []
    if reds:
        have = {_key(e) for e in reds_of(than)}
        out += [exclusion(e) for e in reds_of(read) if _key(e) not in have][:MAX_REDS]
    if descents:
        out += [{"lon": lon, "lat": lat} for lon, lat in refine.very_steep_points(read)]
    return out


def kept_out(request: dict, ctx: refine.Context) -> list[dict]:
    """What every ask keeps out besides the reds it asks round: the request's own
    exclusions, Mountain Bike's level exclusions and the busy crossings already ridden
    round."""
    return [
        *(request.get("exclude_locations") or []),
        *(ctx.level_excludes or []),
        *(ctx.red_excludes or []),
        *(ctx.busy_excludes or []),
    ]


def went_round(ctx: refine.Context, crossings) -> None:
    """Each of `crossings`, ridden round, kept out of every ask after it: a red in
    `Context.red_excludes` (which the Avoid-junction pass asks with too), an orange in
    `Context.busy_excludes` (the dodge pass's)."""
    for e in crossings:
        red = refine.avoidance_severity(e) == model.RED
        (ctx.red_excludes if red else ctx.busy_excludes).append(exclusion(e))


def _excludes(kept: list[dict], reds: list[dict]) -> list[dict]:
    """`kept` and `reds`, the reds always in, within the router's limit."""
    return kept[: max(0, MAX_EXCLUDES - len(reds))] + reds


def around_request(request: dict, reds: list, ctx: refine.Context | None = None) -> dict:
    """The plan's request with every edge at each of `reds` excluded, and what it and the
    passes before kept out (`kept_out`)."""
    asked = {k: v for k, v in request.items() if k not in ("alternates", "exclude_locations")}
    kept = (
        kept_out(request, ctx) if ctx is not None else list(request.get("exclude_locations") or [])
    )
    asked["exclude_locations"] = _excludes(kept, [exclusion(e) for e in reds[:MAX_REDS]])
    return asked


def plain(trip: dict, ctx: refine.Context, loop: bool) -> bool:
    """Whether the plan's own request is the route answered (the whole-plan ask may be
    made): one leg, not a loop, no climb sought, no level exclusions."""
    return (
        len(trip.get("legs") or []) == 1
        and not loop
        and not ctx.seek_climb
        and not ctx.level_excludes
        # Nor where Novice kept the direct route in place of its long way round
        # (`novice_walks.direct_instead`): the whole plan asked again is that way round.
        and not ctx.novice_direct
    )


def _leg_at(read: refine.Analysis, m: float) -> int:
    """The leg `m` metres along the route is on."""
    number = 0
    for via in read.via_m:
        if m >= via:
            number += 1
    return number


def stretch(shape: list, red, window_m: float) -> tuple[int, int] | None:
    """The shape's vertices `window_m` before and after the one nearest the red (or the
    leg's ends, where nearer), or None where the leg has no vertex either side of it."""
    if len(shape) < 3:
        return None
    here = (red.lon, red.lat)
    k = min(range(len(shape)), key=lambda i: haversine_lonlat(shape[i], here))
    i, back = k, 0.0
    while i > 0 and back < window_m:
        back += haversine_lonlat(shape[i - 1], shape[i])
        i -= 1
    j, ahead = k, 0.0
    while j < len(shape) - 1 and ahead < window_m:
        ahead += haversine_lonlat(shape[j], shape[j + 1])
        j += 1
    if i >= k or j <= k:
        return None
    return i, j


def window_request(
    ctx: refine.Context, shape: list, i: int, j: int, excludes: list, headings: bool = True
) -> dict:
    """The plan's own request (its costing and options) for the route from vertex `i` of
    the leg's shape to vertex `j`, each end a break facing the way the route goes, with
    `excludes` excluded."""
    request = {
        k: v
        for k, v in ctx.request.items()
        if k not in ("alternates", "exclude_locations", "locations")
    }
    here = {"lon": shape[i][0], "lat": shape[i][1], "type": "break"}
    there = {"lon": shape[j][0], "lat": shape[j][1], "type": "break"}
    if headings:
        here["heading"] = int(round(bearing_lonlat(shape[i], shape[i + 1]))) % 360
        there["heading"] = int(round(bearing_lonlat(shape[j - 1], shape[j]))) % 360
    request["locations"] = [here, there]
    request["exclude_locations"] = excludes
    return request


def splice_leg(leg: dict, shape: list, i: int, j: int, sub: dict, interval_m: float) -> dict | None:
    """The leg with its shape from vertex `i` to vertex `j` replaced by `sub` (the router's
    leg between those two points); None where the router's ends are not those. Its length,
    time and cost less the stretch's share of them plus the replacement's, its elevation
    likewise by `interval_m`, its maneuvers with the replacement's (as `dedodge.splice_leg`)."""
    sub_shape = routing.decode_polyline6(sub.get("shape", ""))
    if len(sub_shape) < 2:
        return None
    if (
        haversine(Point(*sub_shape[0]), Point(*shape[i])) > SNAP_M
        or haversine(Point(*sub_shape[-1]), Point(*shape[j])) > SNAP_M
    ):
        return None
    steps = [haversine_lonlat(a, b) for a, b in zip(shape, shape[1:], strict=False)]
    whole_m = sum(steps)
    start_m, cut_m = sum(steps[:i]), sum(steps[i:j])
    points = [*shape[:i], *sub_shape, *shape[j + 1 :]]
    before, after = leg.get("summary") or {}, sub.get("summary") or {}
    share = cut_m / whole_m if whole_m > 0 else 0.0
    summary = dict(before)
    if "length" in before and "length" in after:
        summary["length"] = before["length"] * (1.0 - share) + after["length"]
    for key in ("time", "cost"):
        if key in before and key in after:
            summary[key] = before[key] * (1.0 - share) + after[key]
    new = {**leg, "shape": dedodge.encode_polyline6(points), "summary": summary}
    if leg.get("maneuvers"):
        new["maneuvers"] = dedodge.spliced_moves(leg, shape, i, j, sub, sub_shape)
    heights, sub_heights = leg.get("elevation"), sub.get("elevation")
    if heights:
        k_out = round(start_m / interval_m)
        k_in = round((start_m + cut_m) / interval_m)
        if not sub_heights:
            sub_heights = dedodge._between(heights, k_out, k_in, after.get("length"), interval_m)
        new["elevation"] = [*heights[:k_out], *sub_heights, *heights[k_in + 1 :]]
    return new


def takes(
    read: refine.Analysis,
    whole: refine.Analysis,
    ctx: refine.Context,
    loop: bool = False,
    trips: tuple[dict, dict] | None = None,
    info: dict | None = None,
    orange: bool = False,
) -> bool:
    """Whether the way round (`read`) is to replace the route (`whole`): with fewer reds,
    or, asked round an `orange` crossing, no more reds and less busy-crossing cost
    (`busy_ft`); then by the same rules either way. `trips`: the two
    routes' trips, the way round's first, with which a ride that prices real LTS 4 as Avoid
    (Novice and Nervous) refuses a way round that leaves more of it ridden after its walks
    (`novice_walks.adds_unwalked`; counted in `info["lts4_refused"]`): the r7 panel of
    2026-12-11, Novice 2.1, Vienna to Tysons, two reds traded for 264 m of LTS 4.5 nobody
    walks. Asked last, of a way round every other test takes, so no walk is asked for one
    that is refused anyway."""
    if orange:
        if refine.red_count(read) > refine.red_count(whole) or busy_ft(read) >= busy_ft(whole):
            return False
    elif refine.red_count(read) >= refine.red_count(whole):
        return False
    busier = (
        read.rated_exposure_m + read.avoid_junction_m + read.red_m
        > refine._allowance(whole.rated_exposure_m) + whole.avoid_junction_m + whole.red_m
    )
    if busier:
        return False
    # Past the ceiling the search's own rounds refuse, at every rate (`Context.ceiling_m`).
    if refine.too_long(read.length_m, ctx, read) and not refine.too_long(
        whole.length_m, ctx, whole
    ):
        return False
    # A loop's way back is not merged into its way out (OWNER-DECISIONS 266).
    if loop and refine.loop_refused(read, ctx):
        return False
    # A climb the rider sought is not traded for a flatter way round (P1).
    if ctx.seek_climb and read.climb_m < CLIMB_KEPT * whole.climb_m:
        return False
    if not refine.better(read, whole, ctx):
        return False
    # No private drive put back on the route (R12_D, `fit_round.brings_drive`).
    from . import fit_round

    if fit_round.brings_drive(read, whole, ctx):
        return False
    if trips is not None and novice_walks.adds_unwalked(read, trips[0], whole, trips[1], ctx):
        if info is not None:
            info["lts4_refused"] = info.get("lts4_refused", 0) + 1
        return False
    return True


def restate(refined: dict | None, read: refine.Analysis, whole: refine.Analysis) -> None:
    """The search's figures (`calm_search`) as the route now answered has them, as
    `dedodge.settle` restates them after a dodge is taken out."""
    if refined is None:
        return
    if refined.get("extra_distance_m") is not None:
        refined["extra_distance_m"] = round(
            refined["extra_distance_m"] + read.length_m - whole.length_m, 1
        )
    for name, value in (
        ("exposure_after_m", read.exposure_m),
        ("lts4_m_after", read.lts4_m),
        ("lts3_m_after", read.lts3_m),
        ("lts4_after_m", refine.rated_lts4_m(read)),
        ("top_m_after", read.top_m),
    ):
        if name in refined:
            refined[name] = round(value, 1)


def _key(red) -> tuple:
    return (round(red.lon, 5), round(red.lat, 5))


def _upcoming(trip, whole, ctx: refine.Context, tried, with_oranges: bool, stretches=()):
    """Each ask the pass makes from here while no way round is taken, in its order: the
    `stretches` left (step 3), then each crossing's windows (step 4), as (the leg's number,
    its shape, the vertices, the request)."""
    shapes: dict[int, list] = {}

    def shape_of(number: int) -> list:
        if number not in shapes:
            shapes[number] = routing.decode_polyline6(trip["legs"][number].get("shape", ""))
        return shapes[number]

    def ask(number, bounds, crossings):
        excludes = _excludes(kept_out(ctx.request, ctx), [exclusion(e) for e in crossings])
        shape = shape_of(number)
        return number, shape, bounds, window_request(ctx, shape, *bounds, excludes)

    for number, crossings in stretches:
        if len(shape_of(number)) >= 3:
            yield ask(number, (0, len(shape_of(number)) - 1), crossings)
    for red in queue(whole, with_oranges):
        number = _leg_at(whole, red.m)
        if _key(red) in tried or number >= len(trip["legs"]):
            continue
        seen = set()
        for window_m in WINDOWS_M[:1] if near_end(whole, red) else WINDOWS_M:
            bounds = stretch(shape_of(number), red, window_m)
            if bounds is not None and bounds not in seen:
                seen.add(bounds)
                yield ask(number, bounds, [red])


def _route_ahead(trip, number, shape, bounds, request, ctx: refine.Context, deadline) -> dict:
    """On the pool: an ask's answer, and the trace of the leg it makes, which its reading
    then finds in the plan's traces."""
    answer = routing._call(ctx.variant, "route", request, deadline)
    try:
        sub = answer.get("trip") or {}
        if len(sub.get("legs") or []) == 1:
            made = splice_leg(
                trip["legs"][number], shape, *bounds,
                {**sub["legs"][0], "summary": sub["legs"][0].get("summary") or sub["summary"]},
                routing.ELEVATION_INTERVAL_M,
            )  # fmt: skip
            if made is not None:
                routing._trace(ctx.variant, ctx.costing, made["shape"], deadline, ctx.traces)
    except Exception:  # noqa: BLE001 - its reading traces it, and says what failed
        logger.debug("a way round's trace was not made ahead", exc_info=True)
    return answer


def _ask_ahead(trip, whole, ctx, tried, deadline, info, with_oranges, stretches=()) -> None:
    """From here the asks that follow, should no way round be taken, are made on the pool
    beside the reading of the one before (`_ask` reads each where it is the very request
    asked). Those a way round taken made moot are dropped."""
    for _asked, future in info.pop("ahead", ()):
        future.cancel()
    if not parallel.enabled():
        return
    info["ahead"] = []
    info["upcoming"] = (
        (request, (trip, number, shape, bounds, request, ctx, deadline))
        for number, shape, bounds, request in _upcoming(
            trip, whole, ctx, set(tried), with_oranges, stretches
        )
    )


def _answered(ctx: refine.Context, request: dict, deadline, info: dict) -> dict:
    """The router's answer to `request`: the one asked ahead where it is (`_ask_ahead`)."""
    ahead = info.get("ahead")
    if ahead is None:
        return routing._call(ctx.variant, "route", request, deadline)
    found = None
    # This ask, and those after it the pass may still make.
    more = min(ASKS_AHEAD, info.get("max_asks", MAX_ASKS) - info["asks"])
    while True:
        if found is None and any(asked == request for asked, _future in ahead):
            while found is None:
                asked, future = ahead.pop(0)
                if asked == request:
                    found = future
                else:
                    future.cancel()
        if len(ahead) >= more + (found is None):
            break
        following = next(info["upcoming"], None)
        if following is None:
            break
        ahead.append((following[0], parallel.submit(_route_ahead, *following[1])))
    if found is None or found.cancelled():
        return routing._call(ctx.variant, "route", request, deadline)
    return routing.await_future(found)


class _Out(Exception):
    """The pass's asks or time are spent."""


def _ask(ctx: refine.Context, request: dict, deadline, info: dict, keys=()) -> dict | None:
    """One /route answer's trip within the pass's bounds, or None where the router finds
    no route (`no_route` counted). Past `MAX_ASKS`, only up to the pass's own time
    (`info["until"]`, `refine.red_reserve_s`). `keys`: the crossings it asks round, counted
    asked once the router has answered (`info["asked_keys"]`)."""
    if info["asks"] >= info.get("max_asks", MAX_ASKS):
        info["limited"] = info["limited"] or "asks"
        raise _Out
    if deadline.at - routing.clock() < MIN_ASK_S:
        info["limited"] = "time"
        raise _Out
    if info["asks"] >= MAX_ASKS and info.get("until", math.inf) - routing.clock() < MIN_ASK_S:
        # The pass's own time, not the plan's: said as its asks spent, an answer the cache
        # keeps (`route_cache.RED_CUT_SHORT`), not as the plan cut short.
        info["limited"] = info["limited"] or "asks"
        raise _Out
    info["asks"] += 1
    try:
        answer = _answered(ctx, request, deadline, info)
    except routing.RouterRefused:
        info.setdefault("asked_keys", set()).update(keys)
        info["no_route"] += 1
        return None
    info.setdefault("asked_keys", set()).update(keys)
    trip = answer.get("trip") or {}
    if not trip.get("legs"):
        info["no_route"] += 1
        return None
    return trip


def _read(trip: dict, ctx: refine.Context, deadline, info: dict) -> refine.Analysis | None:
    read = refine.analyse(trip, ctx, deadline)
    if read is None or read.events is None:
        info["unread"] += 1
        return None
    return read


def _try(trip, number, shape, bounds, excludes, ctx, whole, deadline, info, loop, orange, keys):
    """The trip with vertices `bounds` of leg `number` (whose `shape` it is) asked again
    with `excludes` left out, and its reading, where `takes` takes it; else (None, None).
    Asked facing the way the route goes, then without where the router finds no path so;
    once more without the way round's very steep descents where only they held it
    (`held_steep`)."""
    i, j = bounds
    leg = trip["legs"][number]
    sub = None
    for headings in (True, False):
        sub = _ask(ctx, window_request(ctx, shape, i, j, excludes, headings), deadline, info, keys)
        if sub is not None:
            break
    for again in (False, True):
        if sub is None or len(sub.get("legs") or []) != 1:
            return None, None
        sub_leg = {
            **sub["legs"][0],
            "summary": sub["legs"][0].get("summary") or sub.get("summary") or {},
        }
        new_leg = splice_leg(leg, shape, i, j, sub_leg, routing.ELEVATION_INTERVAL_M)
        if new_leg is None:
            return None, None
        candidate = refine._splice(trip, number, {"legs": [new_leg], "summary": new_leg["summary"]})
        read = _read(candidate, ctx, deadline, info)
        if read is not None and takes(read, whole, ctx, loop, (candidate, trip), info, orange):
            if again:
                info["ice_steep_round"] = "taken"
            return candidate, read
        steep = [] if again else held_steep(read, whole, ctx, info)
        if not steep:
            return None, None
        # Once more with the way round's very steep descents left out too (`held_steep`).
        sub = _ask(ctx, window_request(ctx, shape, i, j, excludes + steep), deadline, info, keys)
    return None, None


def _round(
    trip,
    red,
    ctx: refine.Context,
    whole,
    deadline,
    info: dict,
    loop: bool = False,
    narrow_only: bool = False,
    orange: bool = False,
):
    """The trip with `red` ridden round by a window of its leg, and its reading, or
    (None, None) where no window finds a way round. `narrow_only`: the narrow window only
    (a red near an end, which may have no way round at all). `orange`: an orange crossing
    (`takes`)."""
    number = _leg_at(whole, red.m)
    legs = trip.get("legs") or []
    if number >= len(legs):
        return None, None
    shape = routing.decode_polyline6(legs[number].get("shape", ""))
    excludes = _excludes(kept_out(ctx.request, ctx), [exclusion(red)])
    tried: set = set()
    for window_m in WINDOWS_M[:1] if narrow_only else WINDOWS_M:
        bounds = stretch(shape, red, window_m)
        if bounds is None or bounds in tried:
            continue
        tried.add(bounds)
        found = _try(
            trip, number, shape, bounds, excludes, ctx, whole, deadline, info, loop, orange,
            (_key(red),),
        )  # fmt: skip
        if found[0] is not None:
            return found
    return None, None


def held_steep(read, whole, ctx: refine.Context, info: dict) -> list[dict]:
    """Where a way round (`read`) rides fewer red crossings than the route (`whole`), was not
    taken, and adds very steep descent on a plan for ice (`refine.ice_steeper`: priced, since
    round 8, not refused for it): its very steep descents' points and any red it brought
    (`exclude_both`) as exclusions, to ask once more with the red and them left out; else
    []. The residual panel of 2026-12-11 (r5
    Cargo 2): Wheaton to Rockville with passengers and ice "likely" kept an unsignalled
    crossing of 35 mph Randolph Road, because the only way round it had an 11% descent, and
    nothing asked for a route that missed both. `info["ice_steep_round"]` says it was asked
    ("asked"), and "taken" where the second way round was taken; the route the plan has is
    kept otherwise, as the hold keeps it."""
    if read is None or not refine.ice_steeper(read, whole, ctx):
        return []
    if refine.red_count(read) >= refine.red_count(whole):
        return []
    if not refine.very_steep_points(read):
        return []
    info["ice_steep_round"] = info.get("ice_steep_round") or "asked"
    return exclude_both(read, whole)


def _joined(trip, cut_read, cut_from, ctx: refine.Context, deadline, info: dict, loop: bool):
    """The cut trip joined again (`join`), its reading and whether the stretches' ways round
    were undone. Where the joined route, read once, is not taken against the route before
    the cut (`takes`), or cannot be read, the route before the cut, and the crossings ridden
    round since then no longer kept out. Where the clock or the router stops the reading, the
    joined route all the same, read as cut (`cut_read`): the same line, each of its ways round
    taken by `takes` already."""
    before, before_read, owners, pieces, reds_n, busy_n, avoided, _seen = cut_from
    read = None
    joined = before
    try:
        joined = join(trip, owners, before, pieces)
        if joined is before:
            return before, before_read, False
        read = _read(joined, ctx, deadline, info)
    except (routing.DeadlineExceeded, routing.RouterUnavailable) as failure:
        info["limited"] = info["limited"] or "time"
        info["down"] = isinstance(failure, routing.RouterUnavailable)
        return (before, before_read, False) if joined is before else (joined, cut_read, False)
    except routing.RouterRefused:
        info["limited"] = info["limited"] or "unread"
    except Exception:  # noqa: BLE001 - the route before the cut is answered
        logger.warning("joining the red crossing pass's stretches failed", exc_info=True)
        info["limited"] = info["limited"] or "error"
    # As any way round: fewer reds, or no more and less busy-crossing cost.
    orange = read is not None and refine.red_count(read) >= refine.red_count(before_read)
    try:
        taken = read is not None and takes(
            read, before_read, ctx, loop, (joined, before), info, orange
        )
    except (routing.DeadlineExceeded, routing.RouterUnavailable) as failure:
        # Out of time weighing it (Novice's walk check): every way round already passed.
        info["limited"] = info["limited"] or "time"
        info["down"] = isinstance(failure, routing.RouterUnavailable)
        return joined, cut_read, False
    if taken:
        return joined, read, False
    logger.info(
        "red crossings: the stretches' ways round undone (%s)",
        "unread" if read is None else "refused",
    )
    del ctx.red_excludes[reds_n:]
    del ctx.busy_excludes[busy_n:]
    info["avoided"] = avoided
    return before, before_read, True


def settle(
    trip: dict,
    ctx: refine.Context,
    searched: bool,
    refined: dict | None = None,
    loop: bool = False,
) -> tuple[dict, dict | None]:
    """The answer's trip, and what was done (None: nothing to do); on a swap the search's
    figures in `refined` are restated (`restate`). `loop`: the plan is a loop, whose way
    back is kept (each red is ridden round by its own stretch). It does not raise for the
    router or the clock; an unexpected failure leaves the trip as the rounds left it. Run
    before the dodge pass, so a weave the way round takes on is taken out as any other
    (OWNER-DECISIONS 272, 273)."""
    # On a plan for ice with the 8% hold the pass runs after a search too, where a red is still
    # on the route (the residual panel of 2026-12-11, r5 Cargo 2): the search's way round a
    # red may have been held for its very steep descent (`refine.ice_steeper`), and nothing
    # after it asked for one that misses both (`held_steep`). Bounded as ever (`MAX_ASKS`,
    # the late deadline).
    if (searched and not (ctx.ice and ctx.ice_hold_steep)) or ctx.group:
        return trip, None
    info: dict = {
        "reds": None,
        "busy": None,
        "asked": 0,
        "unasked": None,
        "decision": "kept",
        "avoided": 0,
        "no_way_round": 0,
        "asks": 0,
        "no_route": 0,
        "unread": 0,
        "limited": None,
        "reds_after": None,
    }
    deadline = refine.late_deadline(ctx)
    if deadline.at - routing.clock() < MIN_START_S:
        if searched:
            # After a search the pass runs only for ice (above), and a search often leaves
            # no time for it: the answer stays as it was before that pass existed, not
            # marked cut short (`route_cache.RED_CUT_SHORT` would stop it being kept).
            return trip, None
        info["limited"] = "time"
        return trip, info
    first = None
    whole = None
    # Where no search ran, the oranges too, with asks and time for the route's length
    # (`asks_for`, `refine.red_reserve_s`); after a search (ice only) the reds alone.
    oranges = not searched
    tried: set = set()
    # Every busy crossing on a route the pass read and kept: `busy`, of which it asked some
    # (`asked`) and left some on the answer unasked (`unasked`).
    seen: set = set()
    unavailable = False
    cut_from = None
    try:
        first = whole = refine.analyse(trip, ctx, deadline)
        if whole is None or whole.events is None:
            info["limited"] = "unread"
            return trip, info
        reds = reds_of(whole)
        info["reds"] = len(reds)
        seen.update(_key(e) for e in queue(whole, oranges))
        if not seen:
            info["busy"] = info["unasked"] = 0
            return trip, info
        if oranges:
            info["max_asks"] = asks_for(whole.length_m)
            info["until"] = routing.clock() + refine.red_reserve_s(whole.length_m)
        # 1. The whole plan, every red clear of the ends excluded, where its request is the
        # route answered. A red near an end is left out of it: where it is a cul-de-sac's
        # only exit the router finds no route, and the one ask that clears the others
        # together is lost (routing hunt 4, J4-1 review).
        clear = [e for e in reds if not near_end(whole, e)]
        if clear and plain(trip, ctx, loop):
            keys = [_key(e) for e in clear[:MAX_REDS]]
            request = around_request(ctx.request, clear, ctx)
            around = _ask(ctx, request, deadline, info, keys)
            read = _read(around, ctx, deadline, info) if around is not None else None
            refused = read is not None and not takes(read, whole, ctx, trips=(around, trip))
            steep = held_steep(read, whole, ctx, info) if refused else []
            if steep:
                # Once more with its very steep descents left out too (`held_steep`).
                request = {**request, "exclude_locations": request["exclude_locations"] + steep}
                around = _ask(ctx, request, deadline, info, keys)
                read = _read(around, ctx, deadline, info) if around is not None else None
                if read is not None and takes(read, whole, ctx, trips=(around, trip)):
                    info["ice_steep_round"] = "taken"
            if read is not None and takes(read, whole, ctx, trips=(around, trip), info=info):
                ctx.red_excludes.extend(exclusion(e) for e in clear[:MAX_REDS])
                trip, whole = around, read
                seen.update(_key(e) for e in queue(whole, oranges))
                info["avoided"] = max(1, refine.red_count(first) - refine.red_count(read))
        # Where no search ran, each leg cut into stretches (`cut`), read once.
        if oranges:
            cut_trip, owners, pieces = cut(trip, whole)
            if cut_trip is not trip:
                read = _read(cut_trip, ctx, deadline, info)
                if read is not None:
                    seen.update(_key(e) for e in queue(read, oranges))
                    cut_from = (
                        trip, whole, owners, pieces,
                        len(ctx.red_excludes), len(ctx.busy_excludes), info["avoided"], set(seen),
                    )  # fmt: skip
                    trip, whole = cut_trip, read
        # 2. Each red still on it by its own window, before any orange-only ask spends the
        # asks; then (3) the stretches and (4) each orange by its own window.
        for with_oranges in (False, True) if oranges else (False,):
            # 3. Each stretch with two or more busy crossings clear of its ends and not asked
            # yet asked again with every one of them left out, the costliest first
            # (`by_cost`). Where it is not taken they are left to their own windows (4).
            stretches = by_cost(whole, len(trip["legs"]), tried) if with_oranges else []
            _ask_ahead(trip, whole, ctx, tried, deadline, info, with_oranges, stretches)
            for at, (number, crossings) in enumerate(stretches, 1):
                shape = routing.decode_polyline6(trip["legs"][number].get("shape", ""))
                if len(shape) < 3:
                    continue
                keys = [_key(e) for e in crossings]
                excludes = _excludes(kept_out(ctx.request, ctx), [exclusion(e) for e in crossings])
                new_trip, read = _try(
                    trip, number, shape, (0, len(shape) - 1), excludes, ctx, whole, deadline,
                    info, loop, True, keys,
                )  # fmt: skip
                if new_trip is None:
                    continue
                tried.update(keys)
                went_round(ctx, crossings)
                left = {_key(e) for e in busy_of(read)}
                info["avoided"] += max(1, sum(1 for k in keys if k not in left))
                trip, whole = new_trip, read
                seen.update(_key(e) for e in queue(whole, oranges))
                _ask_ahead(trip, whole, ctx, tried, deadline, info, True, stretches[at:])
            # Each crossing not yet asked by its own window, the worst first, those near an
            # end after the clear ones and by the narrow window only (`queue`); one with no
            # way round is dropped and the next tried.
            while True:
                left = [e for e in queue(whole, with_oranges) if _key(e) not in tried]
                if not left:
                    break
                red = left[0]
                orange = refine.avoidance_severity(red) != model.RED
                tried.add(_key(red))
                new_trip, read = _round(
                    trip,
                    red,
                    ctx,
                    whole,
                    deadline,
                    info,
                    loop,
                    narrow_only=near_end(whole, red),
                    orange=orange,
                )
                if new_trip is None:
                    info["no_way_round"] += 1
                    continue
                if orange:
                    info["avoided"] += max(1, len(busy_of(whole)) - len(busy_of(read)))
                else:
                    info["avoided"] += max(1, refine.red_count(whole) - refine.red_count(read))
                went_round(ctx, [red])
                trip, whole = new_trip, read
                seen.update(_key(e) for e in queue(whole, oranges))
                _ask_ahead(trip, whole, ctx, tried, deadline, info, with_oranges)
    except _Out:
        pass
    except (routing.DeadlineExceeded, routing.RouterUnavailable) as failure:
        info["limited"] = "time"
        unavailable = isinstance(failure, routing.RouterUnavailable)
    except routing.RouterRefused:
        info["limited"] = "unread"
    except Exception:  # noqa: BLE001 - the route is answered as the rounds left it
        logger.warning("the red crossing pass failed", exc_info=True)
        info["limited"] = "error"
    for _asked, future in info.get("ahead") or ():
        future.cancel()
    undone = False
    if cut_from is not None:
        trip, whole, undone = _joined(trip, whole, cut_from, ctx, deadline, info, loop)
        unavailable = unavailable or info.pop("down", False)
        if undone:
            # Only the crossings on the routes answered: those up to the cut.
            seen = cut_from[-1]
        seen.update(_key(e) for e in queue(whole, oranges))
    if searched and info["limited"] == "time" and (whole is None or whole is first):
        # Out of time after a search with nothing changed: the search's route, as answered
        # before the pass ran after a search (the start check above, and why).
        return trip, None
    if whole is not None and first is not None and whole is not first:
        info["decision"] = "avoided"
        restate(refined, whole, first)
    asked = info.get("asked_keys") or set()
    if whole is not None and whole.events is not None:
        info["reds_after"] = refine.red_count(whole)
        info["unasked"] = sum(1 for e in queue(whole, oranges) if _key(e) not in asked)
    info["busy"] = len(seen) if seen else info["busy"]
    info["asked"] = len(asked & seen)
    for key in INTERNAL:
        info.pop(key, None)
    if (
        info["limited"] == "time"
        and oranges
        and not unavailable
        and not undone
        and whole is not None
        and whole.events is not None
        and all(_key(e) in asked for e in reds_of(whole))
    ):
        # The plan's clock ran out with every red on the answer asked round (one a way round
        # brought in too): only oranges left, which no pass asked before, so the answer is no
        # less than it was and may be kept (`route_cache.RED_CUT_SHORT`). Not where the
        # router was down, nor where the stretches' ways round were undone.
        info["limited"] = "time_orange"
    if info["limited"] is None and not info["avoided"] and info["asks"]:
        if info["no_route"] == info["asks"]:
            # Every ask found no route at all.
            info["limited"] = "no_route"
    return trip, info
