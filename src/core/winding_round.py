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
the route had (`refine.LTS4_SLACK_M`); on Group Ride's path rule LTS 4 is traded instead
(`PATH_LTS4_PER_M`), and the rule asks a second time where the first ask left work
(`PATH_ROUNDS`). The answer says which test refused a route (`winding.refused`).

Road Bike (route-fitness review 01, finding 6, the same day) runs the round too, for the half
step above its graph's LTS 3 (ROAD_BIKE below): the same guard with the priced metres counted
at LTS 3.5, and the same LTS 4 and Avoid holds. It prices winding trails only, not every path.
"""

from __future__ import annotations

import dataclasses
import logging
from collections.abc import Iterable

from routemaker import calm, winding
from routemaker.geo import Point, haversine

from . import parallel, refine, routing, trailseek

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
# Group Ride's trade (residual review 2026-12-10, A 3 and C 4). The round held every ride to
# the LTS 4 its route had, to the metre (`refine.LTS4_SLACK_M`), so outside the city the path
# rule could not fire: Bethesda to Poolesville kept 14.3 mi of dirt towpath because its route
# had 21 m of LTS 4 and any road across upper Montgomery County has more. On the path rule
# (`PATH_PRESETS`) a way round may now add 1 m of rated LTS 4 for each 10 m of shared path and
# unpaved way it takes off the route: a ride "with traffic" takes a short stretch of main road
# to stay off miles of path, not a route of it. Never more Avoid. Our default (unmeasured);
# the review proposed 1 in 20 or 3% of the route, also unmeasured.
PATH_LTS4_PER_M = 0.1
# The trade counts real LTS 4 (r7 panel 2026-12-11, Group Ride 1). It was measured with
# `refine.rated_lts4_m`, which counts each LTS 3.5 metre as half a metre of LTS 4: Bethesda to
# Poolesville by the club roads adds 1,735 m of real LTS 4 (inside the 3,127 m its 31 km of
# path buys) but 4,630 m by that count, country roads being mostly LTS 3.5, so the right road
# route was refused. LTS 3.5 is already in the score and in the guard's exposure at its own
# weight; the trade is now in metres of LTS 4, 4.5 and Avoid as rated (`Analysis.real_lts4_m`).
#
# Road Bike's and Fast's trade (the same panel, Road Bike 2). They were held to the LTS 4
# their route had, to the metre: 34 m of main road kept 1.2 mi of Rock Creek Trail, and Laurel
# to College Park stayed 17.0 mi on trails against 10.6 mi direct for 568 m. A way round may
# now add 1 m of real LTS 4 for each 20 m of winding trail it takes off the route: half Group
# Ride's rate, since for them the trail is a slower way, not one they cannot use. Never more
# Avoid. Our default (unmeasured; the panel's proposal).
ROAD_LTS4_PER_M = 0.05
# Road Bike and Fast ask a second time where the first ask was refused (one more router call,
# inside the plan's late deadline): the first excludes every winding trail on the route at
# once, so one trail with no road beside it refused the way round another (the panel: "all
# four trails or none"). The second ask is for the longest winding run alone, where that is a
# different ask: the run is WINDING_MIN_M or more and leaves WINDING_MIN_M or more of winding
# trail outside it. A run is the priced pieces in a row, joined across gaps of RUN_GAP_M (a
# road crossing, a bridge). Our defaults (unmeasured).
ROAD_ROUNDS = 2
RUN_GAP_M = 100.0
# The path rule asks up to twice (one more router call, inside the plan's late deadline, and
# only where the first ask left work): again from the route it took where that still rides
# over AGAIN_SHARE of the priced metres (60 points over 30 km leave gaps a sidepath slips
# through), or, where the first route was refused, once for the unpaved ways alone, so a pack
# that cannot leave every path still leaves the dirt. Our defaults (unmeasured).
PATH_ROUNDS = 2
AGAIN_SHARE = 0.5
# Group Ride's road route (residual panel 2026-12-11, Group Ride 1 and 3: the path rule asked
# on 22 plans and was taken on none). Its asks are the plan's own request with points on the
# paths excluded, on the same graph, whose costing still prices a path metre at about 0.7 of a
# quiet street's, so the answer hopped to the next path or a worse road; Rockville to
# Poolesville by the club roads ("Keep to roads, not trails") is 3.3 mi shorter and 29 min
# faster than the towpath route kept. So the path rule asks once more, beside its first ask
# on the plan's pool: the same request on the roads-only graph (`Variant.NO_TRAIL`, the graph
# "Keep to roads" plans on), judged by the same `refusal` and `keeps` against the route the
# round ends with. One router call, inside the round's late deadline. ROADS_ASKED off undoes
# it in one line.
ROADS_ASKED = True
# The road route at the middle of the hills slider (round 10; the r9 panel of 2026-12-11,
# Group Ride r7 1: Bethesda to Poolesville kept 14.3 mi of dirt towpath, its road route
# refused for 6,412 m more real LTS 4 against 3,127 allowed, where the "Keep to roads" plan of
# the same trip has 1,756 m). Group Ride avoids hills (its hills slider starts below the
# detent), and at that costing the router's own road route is the flatter, busier one. Every
# plan checks its first route against the same trip at the detent and keeps the calmer
# ("Traffic wins", `routing.no_busier_than_middle`, OWNER-DECISIONS 61): the "Keep to roads"
# plan left that very 45.84 km route for one 1,280 m shorter so. The road route asked here was
# never given that check. Where it is refused for its busy road (ROADS_BUSY_REFUSALS) and the
# plan is routed at a hill-avoiding costing, it is asked once more at the detent's costing
# and judged by the same rule. One router call, only then, inside the round's late deadline.
# No new number.
ROADS_BUSY_REFUSALS = frozenset({"lts4", "avoid", "busier"})
# Unpaved on Group Ride's path rule is a surface misfit for road tires, priced above an LTS 3
# street: an unpaved metre pays, on top of the path rule's LTS 3, UNPAVED_STEP of what LTS 4
# adds over LTS 3 in the router's own cost (`calm.added_cost`), the half step Road Bike's
# winding trail pays (ROAD_BIKE_HALF_STEP); a rough one (`PieceClass.rough`: dirt, grass, ruts)
# ROUGH_STEP, LTS 4's own. Residual panel 2026-12-11, Group Ride 1: read only at LTS 3, a dirt
# towpath tied an ordinary LTS 3 road, which then lost on its climb and its signals. Our
# defaults (unmeasured); 0 for both undoes it.
UNPAVED_STEP = 0.5
ROUGH_STEP = 1.0


def applies(preset_name: str) -> bool:
    """Whether a plan of this ride type pays for winding trails at plan time."""
    return preset_name in PRESETS or preset_name == ROAD_BIKE


def paths_priced(preset_name: str) -> bool:
    """Whether a plan of this ride type prices every shared path and unpaved way."""
    return preset_name in PATH_PRESETS


def cycletrack_sql(columns: Iterable[str]) -> tuple[str, list]:
    """A condition (and its parameters) true on a street cycletrack: a cycleway mapped beside a
    road as a way of its own, the protected facility (`classes.TrailKind.SIDEPATH`), that
    people on foot do not share (`segment.sidepath_name` not "path beside" or "sidewalk
    beside", `facility.shared_with_walkers`). "FALSE" on a table without the facility column.

    Residual panel 2026-12-11, Group Ride 4: `winding_m` was path plus protected-lane metres
    (Anacostia to Dupont 10,377 m against 5,470 m of path and 4,657 m of protected lane), so
    20th Street NW's cycletrack was priced as the Riverwalk, and each 10 m of it taken off
    bought a metre of LTS 4 (PATH_LTS4_PER_M). A cycletrack keeps its own rating.

    The r7 panel (2026-12-11, Group Ride 5) found none exempted: `winding_m` was still path
    plus protected metres. Cause, read in the code: the condition joined on the one rule text
    "trail-class way (cycleway, sidepath)", but the rebuild writes the rule from the way's
    tags alone (`stress.classify`, `classes.trail_kind`) and the facility column with the
    geometry too (`pipeline.run`: `facility.facility(..., beside_separate_road=...)`). A
    cycletrack drawn as its own way beside a road tagged `cycleway=separate`, which is how
    DC's are mapped, is `protected` in the column and "(cycleway, open)" in the rule, so it
    never matched. The test is now the facility column on a trail-class way whose rule is any
    of the cycleway texts (`highway=cycleway`: the table keeps no other record of the
    highway), not shared with people on foot by its `sidepath_name`."""
    from pipeline.schema import FACILITY_COLUMN, ROADSIDE_TRAIL_FACILITY
    from routemaker.classes import TrailKind
    from routemaker.facility import SHARED_PREFIXES
    from routemaker.stress import trail_rule

    columns = set(columns)
    if FACILITY_COLUMN not in columns:
        return "FALSE", []
    sql = f"(s.{FACILITY_COLUMN} = %s AND s.stress_rule = ANY(%s)"
    params: list = [
        ROADSIDE_TRAIL_FACILITY,
        [
            trail_rule("cycleway", TrailKind.SIDEPATH),
            trail_rule("cycleway", TrailKind.OPEN),
            # The cycleway's text from before `kind` existed (`pipeline.schema.PATH_RULES`).
            trail_rule("cycleway"),
        ],
    ]
    if "sidepath_name" in columns:
        sql += " AND NOT coalesce(s.sidepath_name LIKE ANY(%s), false)"
        params.append([f"{prefix}%" for prefix in SHARED_PREFIXES])
    return sql + ")", params


def path_ways(schema: str, way_ids: Iterable[int]) -> set[int]:
    """The ways among `way_ids` that are trail class and shared with people on foot: not a
    street cycletrack (`cycletrack_sql`)."""
    from django.db import connection

    from . import segment_info

    ids = sorted({int(w) for w in way_ids if w})
    if not ids:
        return set()
    track, params = cycletrack_sql(segment_info.live_columns(schema))
    query = (
        f"SELECT DISTINCT s.osm_way_id FROM {schema}.segment AS s "
        f"WHERE s.osm_way_id = ANY(%s::bigint[]) AND s.is_trail_class AND NOT {track}"
    )
    with connection.cursor() as cursor:
        cursor.execute(query, [ids, *params])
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


def surface_s(read: refine.Analysis, ctx: refine.Context) -> float:
    """What Group Ride's path rule charges a route's unpaved metres above the LTS 3 they are
    read at (UNPAVED_STEP, ROUGH_STEP of what LTS 4 adds over LTS 3), in quiet metres at the
    request's quiet cost."""
    smooth = rough = 0.0
    for piece, cls in zip(read.pieces, read.classes, strict=False):
        if getattr(cls, "unpaved", None) is not True:
            continue
        if getattr(cls, "rough", None) is True:
            rough += piece.metres
        else:
            smooth += piece.metres
    if not (smooth or rough):
        return 0.0
    options = ctx.costing.get("bicycle") or {}
    lts3, lts4 = calm.added_cost(options.get("use_roads", refine.VALHALLA_DEFAULT_USE_ROADS))
    step = (lts4 - lts3) / refine.QUIET_COST_FACTOR
    return ctx.quiet_cost * step * (UNPAVED_STEP * smooth + ROUGH_STEP * rough)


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
    (`refine.turn_m`), and with `unpaved` on the path rule its unpaved metres above LTS 3
    (`surface_s`)."""
    score = read.score(ctx) + charge_s(winding_m(read, ways, unpaved), ctx, road_bike)
    if turns and unpaved:
        score += surface_s(read, ctx)
    return score + ctx.quiet_cost * refine.turn_m(read, ctx) if turns else score


def guard_weight(ctx: refine.Context, road_bike: bool = False) -> float | None:
    """What the guard (`refine.level_round_kept`) counts a priced metre as: LTS 3 exposure
    (None, its own default), and on Road Bike LTS 3.5, the midpoint of the ride's LTS 3 and
    LTS 4 weights, so the LTS 3 street beside a winding trail is not "busier" than it."""
    if not road_bike:
        return None
    return ctx.exposure.lts3 + ROAD_BIKE_HALF_STEP * (ctx.exposure.lts4 - ctx.exposure.lts3)


def runs(read: refine.Analysis, ways: set[int], unpaved: bool = False) -> list[list[int]]:
    """The route's priced runs, longest first: the indices of the priced pieces in a row,
    joined across unpriced gaps of RUN_GAP_M or less."""
    out: list[list[int]] = []
    gap = 0.0
    for index, (piece, on) in enumerate(
        zip(read.pieces, _priced(read, ways, unpaved), strict=False)
    ):
        if not on:
            gap += piece.metres
            continue
        if out and gap <= RUN_GAP_M:
            out[-1].append(index)
        else:
            out.append([index])
        gap = 0.0
    return sorted(out, key=lambda run: -sum(read.pieces[i].metres for i in run))


def exclusion_points(
    read: refine.Analysis,
    ways: set[int],
    points: list,
    unpaved: bool = False,
    only: set[int] | None = None,
) -> list[tuple[float, float]]:
    """Points on the priced ways, about SAMPLE_M apart along them (farther where there is
    more of them than POINTS_PER_ROUND points cover at that spacing, so a long towpath is
    asked round along its whole length, not its first 1.5 mi), clear of the plan's own
    points by CLEARANCE_M; at most POINTS_PER_ROUND. `only`: the pieces (indices) to put
    points on, of the priced ones (one run, `runs`)."""
    out: list[tuple[float, float]] = []
    priced = _priced(read, ways, unpaved)
    if only is not None:
        priced = [on and i in only for i, on in enumerate(priced)]
    covered = sum(p.metres for p, on in zip(read.pieces, priced, strict=False) if on)
    step = max(SAMPLE_M, covered / POINTS_PER_ROUND)
    since = step
    for piece, on in zip(read.pieces, priced, strict=False):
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


def lts4_allowed_m(removed_m: float, paths: bool) -> float:
    """The real LTS 4 a way round may add: a trace's rounding (`refine.LTS4_SLACK_M`) or, where
    more, its share of the priced metres it takes off the route: `PATH_LTS4_PER_M` on Group
    Ride's path rule, `ROAD_LTS4_PER_M` on Road Bike and Fast."""
    rate = PATH_LTS4_PER_M if paths else ROAD_LTS4_PER_M
    return max(refine.LTS4_SLACK_M, rate * removed_m)


def real_lts4_m(read: refine.Analysis) -> float:
    """The route's metres of LTS 4, 4.5 and Avoid as rated (`Analysis.real_lts4_m`): what the
    trade counts. Not `refine.rated_lts4_m`, which adds half of each LTS 3.5 metre."""
    return float(read.real_lts4_m)


def ask_figures(
    found: refine.Analysis,
    read: refine.Analysis,
    ways: set[int],
    unpaved: bool,
    paths: bool,
) -> dict:
    """What decided an ask, for the answer (`winding.asks`): the route asked for and the route
    kept, their lengths, the priced metres the way round takes off, the real LTS 4 it adds and
    what the trade allowed (`lts4_allowed_m`), and its LTS 3 against the kept route's."""
    removed = winding_m(read, ways, unpaved) - winding_m(found, ways, unpaved)
    return {
        "length_m": round(found.length_m, 1),
        "kept_length_m": round(read.length_m, 1),
        "removed_m": round(removed, 1),
        "real_lts4_added_m": round(real_lts4_m(found) - real_lts4_m(read), 1),
        "lts4_allowed_m": round(lts4_allowed_m(removed, paths), 1),
        "lts3_added_m": round(found.lts3_m - read.lts3_m, 1),
    }


def refusal(
    found: refine.Analysis,
    read: refine.Analysis,
    ways: set[int],
    ctx: refine.Context,
    unpaved: bool = False,
    paths: bool = False,
    road_bike: bool = False,
) -> str | None:
    """Why the route asked for (`found`) does not replace the plan's (`read`), None where it
    does: `score` (no better with the priced metres read at LTS 3), `lts4` (more real LTS 4
    than `lts4_allowed_m`), `avoid` (more Avoid), or the guard's own `busier`, `ceiling` or
    `loop` (`refine.level_round_refusal`).

    The guard reads the priced metres at LTS 3 (Road Bike: 3.5, `guard_weight`) on both
    routes, as the score does. LTS 4 and Avoid are the rated metres, not the hill-weighted
    `lts4_m` (LTS 4 left on a climb buys none on the flat), LTS 3.5 is not LTS 4 in the trade
    (`real_lts4_m`; it is in the score and the guard's exposure), and Avoid is held on its own
    (LTS 4 and a path never pay for Avoid)."""
    found_m, read_m = winding_m(found, ways, unpaved), winding_m(read, ways, unpaved)
    if (
        priced_score(found, ways, ctx, unpaved, paths, road_bike)
        >= priced_score(read, ways, ctx, unpaved, paths, road_bike) - refine.IMPROVEMENT_EPS_S
    ):
        return "score"
    if _avoid_m(found) > _avoid_m(read) + refine.LTS4_SLACK_M:
        return "avoid"
    if real_lts4_m(found) > real_lts4_m(read) + lts4_allowed_m(read_m - found_m, paths):
        return "lts4"
    return refine.level_round_refusal(
        found, read, ctx, found_m, read_m, as_weight=guard_weight(ctx, road_bike)
    )


def guard_sides(
    found: refine.Analysis,
    against: refine.Analysis,
    ways: set[int],
    ctx: refine.Context,
    unpaved: bool,
    road_bike: bool,
) -> dict:
    """The two sides of the guard's `busier` test between the route asked for and the route
    it would replace, for the answer (`winding.asks[].guard_m`): `asked` and `allowed`, in
    metres of exposure with the priced metres at the round's price on both routes
    (`refine.level_round_sides`). The route is busier where `asked` is more."""
    asked_m, allowed_m = refine.level_round_sides(
        found, against, ctx,
        winding_m(found, ways, unpaved), winding_m(against, ways, unpaved),
        guard_weight(ctx, road_bike),
    )  # fmt: skip
    return {"asked": round(asked_m, 1), "allowed": round(allowed_m, 1)}


def _searched(keeps, again, found, ways, ctx, unpaved, road_bike) -> tuple[str | None, dict | None]:
    """The plan's further test on a route the round would take (`keeps`,
    `refine.level_round_keeps`): ("searched", the guard's two sides) where the route is
    refused against the searched route, (None, None) where it is kept. Read as the round
    reads its own routes (`refine.searched_kept`): the priced metres (a winding trail; on
    Group Ride's path rule every shared path and unpaved way, a dry towpath included) at
    the round's price on both routes, not at the LTS 1 they are rated."""
    sides: dict = {}

    def priced(whole: refine.Analysis) -> bool:
        # The searched route's own priced ways are among `ways`: the round began from it.
        sides.update(guard_sides(found, whole, ways, ctx, unpaved, road_bike))
        return (
            refine.level_round_refusal(
                found, whole, ctx,
                winding_m(found, ways, unpaved), winding_m(whole, ways, unpaved),
                as_weight=guard_weight(ctx, road_bike),
            )
            is None
        )  # fmt: skip

    if refine.searched_kept(keeps, again, priced):
        return None, None
    return "searched", sides or None


def settle(
    trip: dict,
    ctx: refine.Context,
    keeps=None,
    paths: bool = False,
    unpaved: bool = False,
    road_bike: bool = False,
    roads_middle: dict | None = None,
) -> tuple[dict, dict]:
    """The route a Group Ride, Fast or Road Bike (`road_bike`) plan answers with its winding
    trails priced, and what was done (logged, and `winding` on the answer).

    `paths` (Group Ride, `paths_priced`): every shared path is priced, winding or not, turns
    are counted, LTS 4 is traded at `PATH_LTS4_PER_M` (Road Bike and Fast: `ROAD_LTS4_PER_M`)
    and the router may be asked a second time (`PATH_ROUNDS`: again from a taken route, for its
    dirt alone first where it still rides WINDING_MIN_M of it, or for the dirt alone after a
    refusal); `unpaved`: every unpaved metre is priced too (Group Ride, unless the rider turned
    a dirt surface on). Road Bike and Fast ask a second time only after a refusal, for the
    longest winding run alone (`ROAD_ROUNDS`).

    `keeps`: as for the level rounds (`refine.level_round_keeps`), where `trip` is not the
    plan's own request answered (a loop's way back, the calm search, the fewer repeats), a
    further test the round's route must pass to replace it.

    `info`: `refused` is why the last route asked for was not taken (`refusal`, or `searched`
    where `keeps` refused it, read at the round's own prices: `_searched`), None where it was;
    an ask refused `busier` or `searched` carries the guard's two sides (`guard_m`);
    `lts4_added_m` that route's rated LTS 4 and Avoid over the route's it was asked to
    replace. `asks` lists every route weighed: `kind`
    (winding, run, paths, dirt or roads), why it was refused, and the figures that decided
    (`ask_figures`); on the path rule `roads` is what came of the road route (ROADS_ASKED).

    The road route is asked with the rider's own request where the direct guard refitted the
    plan to a busier slider position (`Context.own_request`; the r7 panel, Group Ride 3: asked
    at the busier rung the roads graph answered with the arterial, +9,610 m of rated LTS 4
    where the "Keep to roads" plan of the same trip has +1,655 m, so it could never win on a
    refitted plan). Its router cost is then at the rider's own costing, which prices a busy
    road higher than the rung's does, so the score errs against the road route, never for.

    `roads_middle`: the plan's costing at the middle of the hills slider, where the plan is
    routed at a hill-avoiding one (None: it is not, or the middle's route is already the
    plan's). A road route refused for its busy road is asked once more with it
    (ROADS_BUSY_REFUSALS); `info["roads_middle"]` says what came of it, or why it was not
    asked (`_roads_round`)."""
    info: dict = {
        "winding_m": 0.0,
        "asked": False,
        "taken": False,
        "limited": None,
        "refused": None,
        "lts4_added_m": None,
    }
    deadline = refine.late_deadline(ctx)
    ways_of = path_ways if paths else winding_ways
    roads = None
    middle_request = None
    try:
        read = refine.analyse(trip, ctx, deadline)
        if read is None:
            info["limited"] = "untraced"
            return trip, info
        ways = ways_of(ctx.schema, (p.way_id for p in read.pieces))
        metres = winding_m(read, ways, unpaved)
        info["winding_m"] = round(metres, 1)
        if metres < WINDING_MIN_M:
            return trip, info
        base = {k: v for k, v in ctx.request.items() if k != "alternates"}
        # Group Ride's road route, asked beside the first ask (ROADS_ASKED).
        roads = None
        if paths and ROADS_ASKED and ctx.variant != routing.Variant.NO_TRAIL.value:
            own = getattr(ctx, "own_request", None) or ctx.request
            own = {k: v for k, v in own.items() if k != "alternates"}
            roads_request = {
                **own,
                "exclude_locations": [
                    *(own.get("exclude_locations") or []),
                    *(ctx.level_excludes or []),
                ],
            }
            roads = parallel.submit(
                routing._route, routing.Variant.NO_TRAIL.value, roads_request, deadline
            )
            if roads_middle is not None:
                middle_request = {**roads_request, "costing_options": roads_middle}
        dirt_only = False
        # Road Bike's and Fast's second ask: the pieces of the longest winding run alone.
        only: set[int] | None = None
        for _ask in range(PATH_ROUNDS if paths else ROAD_ROUNDS):
            more = exclusion_points(read, set() if dirt_only else ways, ctx.points, unpaved, only)
            if not more:
                info["limited"] = info["limited"] or "no_way_round"
                break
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
            if found is None:
                info["limited"] = info["limited"] or "untraced"
                break
            # The new route's own winding trail (it may ride another) is priced too.
            ways = ways | ways_of(ctx.schema, (p.way_id for p in found.pieces))
            why = refusal(found, read, ways, ctx, unpaved, paths, road_bike)
            guard = None
            if why is None and keeps is not None:
                why, guard = _searched(keeps, again, found, ways, ctx, unpaved, road_bike)
            elif why == "busier":
                guard = guard_sides(found, read, ways, ctx, unpaved, road_bike)
            info["refused"] = why
            info["lts4_added_m"] = round(refine.rated_lts4_m(found) - refine.rated_lts4_m(read), 1)
            kind = (
                "dirt" if dirt_only
                else "run" if only is not None
                else "paths" if paths
                else "winding"
            )  # fmt: skip
            info.setdefault("asks", []).append(
                {"kind": kind, "refused": why, "lts4_added_m": info["lts4_added_m"],
                 **ask_figures(found, read, ways, unpaved, paths),
                 **({"guard_m": guard} if guard else {})}
            )  # fmt: skip
            if why is None:
                trip, read = again, found
                info["taken"] = True
                left = winding_m(read, ways, unpaved)
                info["winding_m"] = round(left, 1)
                # The later ways round (the red pass, the Avoid-junction pass) and a second
                # ask keep off them too.
                ctx.level_excludes.extend({"lon": x, "lat": y} for x, y in more)
                if not paths:
                    break
                # The worst misfit first (the r7 panel, Group Ride 4: Georgetown to Great
                # Falls kept 3.2 mi of dirt towpath beside the paved Capital Crescent Trail;
                # after a taken ask the dirt was never asked round alone): where the route
                # taken still rides WINDING_MIN_M of unpaved way, the second ask is for that.
                dirt_m = winding_m(read, set(), True) if unpaved else 0.0
                if not dirt_only and dirt_m >= WINDING_MIN_M:
                    dirt_only = True
                    continue
                if left < max(WINDING_MIN_M, AGAIN_SHARE * metres):
                    break
                continue
            if not paths:
                # Refused: once more for the longest winding run alone, where that is a
                # different ask (ROAD_ROUNDS).
                found_runs = runs(read, ways, unpaved)
                longest = found_runs[0] if found_runs else []
                run_m = sum(read.pieces[i].metres for i in longest)
                if only is not None or not WINDING_MIN_M <= run_m <= metres - WINDING_MIN_M:
                    break
                only = set(longest)
                continue
            # Refused: once more for the unpaved ways alone, where that is a different ask.
            dirt_m = winding_m(read, set(), True) if unpaved else 0.0
            if dirt_only or info["taken"] or not WINDING_MIN_M <= dirt_m < metres:
                break
            dirt_only = True
        if roads is not None:
            # Read once: an error inside is not read again below.
            pending, roads = roads, None
            trip, read = _roads_round(
                pending, trip, read, ways, ctx, deadline, keeps, info, unpaved, ways_of,
                middle_request,
            )  # fmt: skip
    except routing.PlanCancelled:
        # A newer plan replaced this one (a DeadlineExceeded too): the plan ends here.
        raise
    except routing.RouterRefused:
        info["limited"] = info["limited"] or "no_way_round"
    except (routing.DeadlineExceeded, routing.RouterUnavailable):
        info["limited"] = "time"
    except Exception:  # noqa: BLE001 - a plan is answered without the round
        logger.warning("the winding-trail round could not run", exc_info=True)
        info["limited"] = "table"
    if roads is not None and read is not None:
        # The round ended early (an ask refused or out of time): the road route is still read.
        try:
            trip, _read = _roads_round(
                roads, trip, read, ways, ctx, deadline, keeps, info, unpaved, ways_of,
                middle_request,
            )  # fmt: skip
        except routing.PlanCancelled:
            raise
        except Exception:  # noqa: BLE001 - a plan is answered without the road route
            logger.warning("the road route could not be weighed", exc_info=True)
    return trip, info


def _roads_round(
    roads, trip, read, ways, ctx, deadline, keeps, info, unpaved, ways_of, middle_request=None
):
    """Group Ride's road route (ROADS_ASKED), its future `roads`: taken in place of `trip`
    (read as `read`) where `refusal` and `keeps` let it, as the path rule's own asks are.
    Says what came of it in `info["roads"]` (`taken`, a refusal, `same`, `refused` where the
    router had no route, `time`, `untraced`) and in `info["asks"]`. Returns (trip, read).

    Where it is refused for its busy road (ROADS_BUSY_REFUSALS) and the plan avoids hills
    (`middle_request`: the same ask at the middle of the hills slider), the road route at
    the middle is asked and judged the same way (`_roads_middle`). `info["roads_middle"]`
    says what came of that in the same words, or why it was not asked: `no_middle` (the plan
    is not routed at a hill-avoiding costing) or `not_busy` (the road route was taken, or
    refused for something other than its busy road, or not read)."""
    info["roads_middle"] = "no_middle" if middle_request is None else "not_busy"
    try:
        answer, _timed_out = routing.await_future(roads)
    except routing.RouterRefused:
        info["roads"] = "refused"
        return trip, read
    except (routing.DeadlineExceeded, routing.RouterUnavailable):
        info["roads"] = "time"
        return trip, read
    again = answer.get("trip") or {}
    if not again.get("legs") or read is None:
        info["roads"] = "refused" if read is not None else "untraced"
        return trip, read
    if _shapes(again) == _shapes(trip):
        info["roads"] = "same"
        return trip, read
    try:
        found = refine.analyse(again, ctx, deadline)
    except (routing.DeadlineExceeded, routing.RouterUnavailable):
        info["roads"] = "time"
        return trip, read
    if found is None:
        info["roads"] = "untraced"
        return trip, read
    why, ways = _road_weighed("roads", again, found, trip, read, ways, ctx, keeps, info, unpaved,
                              ways_of)  # fmt: skip
    info["roads"] = why or "taken"
    if why is None:
        return again, found
    if why in ROADS_BUSY_REFUSALS and middle_request is not None:
        return _roads_middle(
            middle_request, again, trip, read, ways, ctx, deadline, keeps, info, unpaved, ways_of
        )
    return trip, read


def _shapes(one: dict) -> list:
    return [leg.get("shape", "") for leg in one.get("legs") or []]


def _road_weighed(kind, again, found, trip, read, ways, ctx, keeps, info, unpaved, ways_of):
    """A road route (`again`, read as `found`) held to the path rule's own tests against
    `trip` (`refusal`, then `keeps`), listed in `info["asks"]` under `kind`; where it passes,
    `info` says it was taken. Returns (why it was refused or None, the ways priced)."""
    ways = ways | ways_of(ctx.schema, (p.way_id for p in found.pieces))
    why = refusal(found, read, ways, ctx, unpaved, True, False)
    guard = None
    if why is None and keeps is not None:
        why, guard = _searched(keeps, again, found, ways, ctx, unpaved, False)
    elif why == "busier":
        guard = guard_sides(found, read, ways, ctx, unpaved, False)
    added = round(refine.rated_lts4_m(found) - refine.rated_lts4_m(read), 1)
    info.setdefault("asks", []).append(
        {"kind": kind, "refused": why, "lts4_added_m": added,
         **ask_figures(found, read, ways, unpaved, True),
         **({"guard_m": guard} if guard else {})}
    )  # fmt: skip
    if why is None:
        info["taken"] = True
        info["refused"] = None
        info["lts4_added_m"] = added
        info["winding_m"] = round(winding_m(found, ways, unpaved), 1)
    return why, ways


def _roads_middle(
    middle_request, busy, trip, read, ways, ctx, deadline, keeps, info, unpaved, ways_of
):
    """The road route at the middle of the hills slider (ROADS_BUSY_REFUSALS' note), asked
    where the hill-avoiding one (`busy`) was refused for its busy road: one `/route` on the
    roads-only graph, inside the round's late deadline, read and judged as `_roads_round`
    judges the first (`_road_weighed`, kind `roads_middle`). `info["roads_middle"]`: `taken`,
    a refusal, `same` (the router answered with the hill-avoiding road route, or the plan's
    own, again), `refused` (no route), `time` or `untraced`. Returns (trip, read).

    It is read at the costing it was routed with: the score takes the router's own climbing
    charge off at the reading's `use_hills` (`refine.Analysis.router_climb_m`), so read at
    the plan's hill-avoiding one it would be credited a charge it never paid."""
    try:
        answer, _timed_out = routing._route(
            routing.Variant.NO_TRAIL.value, middle_request, deadline
        )
    except routing.RouterRefused:
        info["roads_middle"] = "refused"
        return trip, read
    except (routing.DeadlineExceeded, routing.RouterUnavailable):
        info["roads_middle"] = "time"
        return trip, read
    again = answer.get("trip") or {}
    if not again.get("legs"):
        info["roads_middle"] = "refused"
        return trip, read
    if _shapes(again) in (_shapes(busy), _shapes(trip)):
        info["roads_middle"] = "same"
        return trip, read
    costing = middle_request["costing_options"]
    at_middle = dataclasses.replace(
        ctx, costing=costing, quiet_cost=refine.quiet_cost_per_m(costing)
    )
    try:
        found = refine.analyse(again, at_middle, deadline)
    except (routing.DeadlineExceeded, routing.RouterUnavailable):
        info["roads_middle"] = "time"
        return trip, read
    if found is None:
        info["roads_middle"] = "untraced"
        return trip, read
    why, _ways = _road_weighed(
        "roads_middle", again, found, trip, read, ways, ctx, keeps, info, unpaved, ways_of
    )
    info["roads_middle"] = why or "taken"
    return (again, found) if why is None else (trip, read)
