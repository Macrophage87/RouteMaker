"""Winding trails for Group Ride and Fast, at plan time (hunt 4 P4-1).

Asked "Should Group Ride and Fast pay for winding trails the way Road Bike does?", the owner,
2026-11-09: "yes", and of the round 4 fixes: "Ok. Make sure they are included."

Road Bike pays through its own graphs: `rm:winding` (`routemaker.winding`) is written only on
`pipeline.variants.PAVED_GRAPHS`, where lua/routemaker_remap.lua prices a winding trail as the
LTS 3 stress penalty. Group Ride and Fast plan on the standard graph and its weekend twin, which
Default, Trailmaxxing, Cargo and the others share, so a price written there would charge them
all; and their calm rate is 0 (`presets.calm_rate_for`), so neither the calm search nor the
trail seek's `avoid_winding` runs for them. So the price is put on at plan time instead, with
no rebuild:

- the route the plan chose is read, and the trail-class ways on it that bend as a winding trail
  does (`routemaker.winding.is_winding` on the way's whole line, as `pipeline.run` decides
  `rm:winding`) are found in the segment table;
- where they come to WINDING_MIN_M or more, the plan's own request is asked again once with
  points along them excluded (`exclude_locations`, as Mountain Bike's level rounds steer off a
  harder trail);
- each route is scored as the search scores it (`refine.Analysis.score`) plus, for each metre of
  winding trail it rides, what a metre of LTS 3 adds in the router's own cost at this request's
  `use_roads` (`refine.lts3_added_m`), which is "read at LTS 3" as the road-bike graph reads it;
- the new route is taken where it scores better by more than `refine.IMPROVEMENT_EPS_S` and the
  level rounds' guard keeps it (`refine.level_round_kept`: no busier by the Traffic-wins rule,
  not past the ceiling, a loop's way back kept apart).

On the hunt's trip (Candy Cane City to Beach Drive at Kensington Estates, weekend) that is the
Rock Creek Trail's winding stretch read as an LTS 3 street against the car-free Beach Drive
beside it, which Road Bike already takes. WINDING_MIN_M, the one round and the point spacing are
Claude's defaults, not measured.

Group Ride's path rule (route fitness review 2026-12-10, 06 findings 1, 4 and 9). Group Ride
rode like Default: Bethesda to Poolesville took 14.4 mi of unpaved towpath and a narrow
sidepath where a paved road route was shorter, and Columbia to Ellicott City threaded lake
paths. A club riding two abreast "with traffic" (the ride type's own words) does not fit a
path shared with people on foot, and its road tires do not fit dirt. So on Group Ride
(`PATH_PRESETS`) the same round reads more than the winding trails at LTS 3: every trail-class
way (`segment.is_trail_class`: a shared-use path, sidepath or promenade; not a road closed to
cars at the weekend, which is a road's width) and every unpaved metre (`is_unpaved`; not where
the rider turned a dirt surface on, `settle`'s `unpaved`). It also counts the route's turns at
the ride's own turn charge (`refine.turn_m`), so the way round with fewer turns ranks first.
The map has no width for paths, so "narrow" is not read: every shared path is priced alike.

Why the round was asked and not taken on five trips of that review (`winding.taken` false with
2 to 4 km of winding trail): the score read the winding trail at LTS 3 but the guard
(`refine.level_round_kept`) read it at LTS 1, so a way round on any LTS 3 road was "busier" than
the trail by the Traffic-wins rule and refused, whatever it scored. The guard now reads the
priced metres at LTS 3 on both routes, as the score does, and holds LTS 4 and Avoid to what
the route had (`refine.LTS4_SLACK_M`): a pack may take an LTS 3 road for a path, never an LTS 4
one.

Road Bike (route-fitness review 01, finding 6, the same day) runs the round too, for the half
step above its graph's LTS 3 (ROAD_BIKE below): the same guard with the priced metres counted
at LTS 3.5, and the same LTS 4 and Avoid holds. It prices winding trails only, not every path.
"""

from __future__ import annotations

import logging
from collections.abc import Iterable

from routemaker import calm, winding
from routemaker.geo import Point, haversine

from . import refine, routing, trailseek

logger = logging.getLogger(__name__)

# The ride types it runs on (the owner, 2026-11-09: "yes"). Road Bike pays in its own graphs,
# and since the route-fitness review of 2026-12-10 the half step more here (below).
PRESETS = frozenset({"group-ride", "fast"})
# Road Bike (review 01, finding 6: Rock Creek Trail ridden beside Beach Drive, 8 mi of the Mount
# Vernon Trail). Its graph prices a winding trail as an LTS 3 street and no more, so beside an
# LTS 3 road the two tie and the trail's path discount wins. Here the trail is read strictly
# above an LTS 3 street, at LTS 3.5: on top of the graph's LTS 3 it pays ROAD_BIKE_HALF_STEP of
# what LTS 4 adds over LTS 3 in the router's own cost (`calm.added_cost`), the midpoint a half
# step counts (OWNER-DECISIONS 461a), and the guard counts its metres at the midpoint of the
# exposure's LTS 3 and LTS 4 weights, on both routes, so the LTS 3 street beside it is not
# "busier" and an LTS 4 road still is. Our default (unmeasured).
ROAD_BIKE = "road-bike"
ROAD_BIKE_HALF_STEP = 0.5
# The ride types whose round prices every shared path and unpaved way too (the module's
# "Group Ride's path rule").
PATH_PRESETS = frozenset({"group-ride"})
# The least winding trail (metres) on a route that is worth asking the router round:
# Claude's default, not measured. A few hundred metres of bends cost a road bike seconds.
WINDING_MIN_M = 400.0
# The points one ask excludes, how far apart along a winding trail (metres), and the clearance
# kept round the plan's own points (the router must be able to leave and arrive), as Mountain
# Bike's level rounds (`core.mtb`): Claude's defaults, not measured.
POINTS_PER_ROUND = 60
SAMPLE_M = 40.0
CLEARANCE_M = 300.0


def applies(preset_name: str) -> bool:
    """Whether a plan of this ride type pays for winding trails at plan time."""
    return preset_name in PRESETS or preset_name == ROAD_BIKE


def paths_priced(preset_name: str) -> bool:
    """Whether a plan of this ride type prices every shared path and unpaved way."""
    return preset_name in PATH_PRESETS


def path_ways(schema: str, way_ids: Iterable[int]) -> set[int]:
    """The ways among `way_ids` that are trail class: paths shared with people on foot."""
    from django.db import connection

    ids = sorted({int(w) for w in way_ids if w})
    if not ids:
        return set()
    query = (
        f"SELECT DISTINCT s.osm_way_id FROM {schema}.segment AS s "
        "WHERE s.osm_way_id = ANY(%s::bigint[]) AND s.is_trail_class"
    )
    with connection.cursor() as cursor:
        cursor.execute(query, [ids])
        return {int(row[0]) for row in cursor.fetchall()}


def winding_ways(schema: str, way_ids: Iterable[int]) -> set[int]:
    """The ways among `way_ids` that are trail class and wind (`routemaker.winding`), each
    measured on its whole line: its segments joined in order (`segment.ordinal`)."""
    from django.db import connection

    ids = sorted({int(w) for w in way_ids if w})
    if not ids:
        return set()
    query = (
        "SELECT s.osm_way_id, ST_AsText(s.geometry) "
        f"FROM {schema}.segment AS s "
        "WHERE s.osm_way_id = ANY(%s::bigint[]) AND s.is_trail_class "
        "ORDER BY s.osm_way_id, s.ordinal"
    )
    with connection.cursor() as cursor:
        cursor.execute(query, [ids])
        rows = cursor.fetchall()
    lines: dict[int, list[tuple[float, float]]] = {}
    for way, text in rows:
        points = trailseek._parse_line(text)
        line = lines.setdefault(int(way), [])
        line.extend(points[1:] if line and points and line[-1] == points[0] else points)
    return {way for way, line in lines.items() if winding.is_winding(line)}


def _priced(read: refine.Analysis, ways: set[int], unpaved: bool) -> list[bool]:
    """Whether each piece of the route is read at LTS 3: on one of `ways`, or, with `unpaved`,
    on an unpaved surface (`routing.PieceClass.unpaved`)."""
    return [
        piece.way_id in ways or (unpaved and getattr(cls, "unpaved", None) is True)
        for piece, cls in zip(read.pieces, read.classes, strict=False)
    ]


def winding_m(read: refine.Analysis, ways: set[int], unpaved: bool = False) -> float:
    """Metres of the route read at LTS 3: on the trails `ways` (the winding ones; on Group
    Ride every shared path) and, with `unpaved`, on unpaved ways."""
    return sum(
        p.metres for p, on in zip(read.pieces, _priced(read, ways, unpaved), strict=False) if on
    )


def _avoid_m(read: refine.Analysis) -> float:
    """The route's rated metres of Avoid, not hill-weighted (as `refine.rated_lts4_m`)."""
    return sum(p.metres for p, cls in zip(read.pieces, read.classes, strict=False) if cls[0] == "5")


def charge_s(metres: float, ctx: refine.Context, road_bike: bool = False) -> float:
    """The cost of `metres` of winding trail read at LTS 3: what a metre of LTS 3 adds in the
    router's own cost at this request's `use_roads` (`refine.lts3_added_m`), in quiet metres at
    the request's quiet cost. On Road Bike (`road_bike`), whose graph has charged that already,
    the half step above it (ROAD_BIKE_HALF_STEP)."""
    if road_bike:
        options = ctx.costing.get("bicycle") or {}
        lts3, lts4 = calm.added_cost(options.get("use_roads", refine.VALHALLA_DEFAULT_USE_ROADS))
        added = ROAD_BIKE_HALF_STEP * (lts4 - lts3) / refine.QUIET_COST_FACTOR
        return ctx.quiet_cost * added * metres
    return ctx.quiet_cost * refine.lts3_added_m(ctx) * metres


def priced_score(
    read: refine.Analysis,
    ways: set[int],
    ctx: refine.Context,
    unpaved: bool = False,
    turns: bool = False,
    road_bike: bool = False,
) -> float:
    """The search's score with the winding trail on the route read at LTS 3 (Road Bike: 3.5);
    with `turns` (Group Ride's path rule) its turns too, as the ranking prices them
    (`refine.turn_m`)."""
    score = read.score(ctx) + charge_s(winding_m(read, ways, unpaved), ctx, road_bike)
    return score + ctx.quiet_cost * refine.turn_m(read, ctx) if turns else score


def guard_weight(ctx: refine.Context, road_bike: bool = False) -> float | None:
    """What the guard (`refine.level_round_kept`) counts a priced metre as: LTS 3 exposure
    (None, its own default), and on Road Bike LTS 3.5, the midpoint of the ride's LTS 3 and
    LTS 4 weights, so the LTS 3 street beside a winding trail is not "busier" than it."""
    if not road_bike:
        return None
    return ctx.exposure.lts3 + ROAD_BIKE_HALF_STEP * (ctx.exposure.lts4 - ctx.exposure.lts3)


def exclusion_points(
    read: refine.Analysis, ways: set[int], points: list, unpaved: bool = False
) -> list[tuple[float, float]]:
    """Points on the priced ways, about SAMPLE_M apart along them (farther where there is
    more of them than POINTS_PER_ROUND points cover at that spacing, so a long towpath is
    asked round along its whole length, not its first 1.5 mi), clear of the plan's own
    points by CLEARANCE_M; at most POINTS_PER_ROUND."""
    out: list[tuple[float, float]] = []
    step = max(SAMPLE_M, winding_m(read, ways, unpaved) / POINTS_PER_ROUND)
    since = step
    for piece, on in zip(read.pieces, _priced(read, ways, unpaved), strict=False):
        if not on:
            since = step
            continue
        since += piece.metres
        if since < step:
            continue
        here = Point(piece.lon, piece.lat)
        if any(haversine(here, Point(p[0], p[1])) < CLEARANCE_M for p in points):
            continue
        out.append((piece.lon, piece.lat))
        since = 0.0
        if len(out) >= POINTS_PER_ROUND:
            break
    return out


def settle(
    trip: dict,
    ctx: refine.Context,
    keeps=None,
    paths: bool = False,
    unpaved: bool = False,
    road_bike: bool = False,
) -> tuple[dict, dict]:
    """The route a Group Ride, Fast or Road Bike (`road_bike`) plan answers with its winding
    trails priced, and what was done (logged, and `winding` on the answer).

    `paths` (Group Ride, `paths_priced`): every shared path is priced, winding or not, and
    turns are counted; `unpaved`: every unpaved metre is priced too (Group Ride, unless the
    rider turned a dirt surface on).

    `keeps`: as for the level rounds (`refine.level_round_keeps`), where `trip` is not the
    plan's own request answered (a loop's way back, the calm search, the fewer repeats), a
    further test the round's route must pass to replace it."""
    info: dict = {"winding_m": 0.0, "asked": False, "taken": False, "limited": None}
    deadline = refine.late_deadline(ctx)
    try:
        read = refine.analyse(trip, ctx, deadline)
        if read is None:
            info["limited"] = "untraced"
            return trip, info
        ways_of = path_ways if paths else winding_ways
        ways = ways_of(ctx.schema, (p.way_id for p in read.pieces))
        metres = winding_m(read, ways, unpaved)
        info["winding_m"] = round(metres, 1)
        if metres < WINDING_MIN_M:
            return trip, info
        more = exclusion_points(read, ways, ctx.points, unpaved)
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
        found = refine.analyse(again, ctx, deadline) if again.get("legs") else None
    except routing.PlanCancelled:
        # A newer plan replaced this one (a DeadlineExceeded too): the plan ends here.
        raise
    except routing.RouterRefused:
        info["limited"] = "no_way_round"
        return trip, info
    except (routing.DeadlineExceeded, routing.RouterUnavailable):
        info["limited"] = "time"
        return trip, info
    except Exception:  # noqa: BLE001 - a plan is answered without the round
        logger.warning("the winding-trail round could not run", exc_info=True)
        info["limited"] = "table"
        return trip, info
    if found is None:
        info["limited"] = info["limited"] or "untraced"
        return trip, info
    # The new route's own winding trail (it may ride another) is priced too.
    try:
        found_ways = ways | ways_of(ctx.schema, (p.way_id for p in found.pieces))
    except Exception:  # noqa: BLE001 - as above
        logger.warning("the winding-trail round could not run", exc_info=True)
        info["limited"] = "table"
        return trip, info
    # The guard reads the priced metres at LTS 3 (Road Bike: 3.5, `guard_weight`) on both
    # routes, as the score does (the module's "Why the round was asked and not taken"), and
    # holds LTS 4 and Avoid on every ride type: the
    # rated metres, not the hill-weighted `lts4_m` (LTS 4 left on a climb buys none on the
    # flat), and Avoid on its own (LTS 4 and a path never pay for Avoid).
    found_m = winding_m(found, found_ways, unpaved)
    if (
        priced_score(found, found_ways, ctx, unpaved, paths, road_bike)
        < priced_score(read, found_ways, ctx, unpaved, paths, road_bike) - refine.IMPROVEMENT_EPS_S
        and refine.rated_lts4_m(found) <= refine.rated_lts4_m(read) + refine.LTS4_SLACK_M
        and _avoid_m(found) <= _avoid_m(read) + refine.LTS4_SLACK_M
        and refine.level_round_kept(
            found,
            read,
            ctx,
            found_m,
            winding_m(read, found_ways, unpaved),
            as_weight=guard_weight(ctx, road_bike),
        )
        and (keeps is None or keeps(again))
    ):
        info["taken"] = True
        info["winding_m"] = round(found_m, 1)
        # The later ways round (the red pass, the Avoid-junction pass) keep off them too.
        ctx.level_excludes.extend({"lon": x, "lat": y} for x, y in more)
        return again, info
    return trip, info
