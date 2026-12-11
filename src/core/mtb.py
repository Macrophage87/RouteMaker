"""The Mountain Bike ride type at plan time (docs/MTB-TOPO-PLAN.md, slice 6).

The graph (`Variant.MTB`) opens every mountain-bike trail a bicycle may use, of every level.
What the rider chose, and what the owner's defaults of 2026-10-11 ask, is held here on the
router's own routes (`routemaker.mtbmode`):

- the rider's hardest level (1-4, default 2; an unrated mountain-bike trail counts as 2): a
  route on a harder trail is ranked below every route that is not, and where every route the
  router gave uses one, the harder trails are excluded (`exclude_locations`, as the calm
  search steers the router) and the router asked again, a few rounds;
- trail seeking: among the router's routes, the shortest with a trail mile at half a road mile;
- the rider's preferred level (the second pass, 1-4, default 2, never above the hardest): a
  trail mile at it counts less again, one a level away a little less (`mtbmode.trail_weight`),
  so among the router's routes the one nearest the preferred level wins; no graph change, no
  rebuild;
- connecting roads: a route with LTS 4 or Avoid below one without (beyond a little slack,
  `mtbmode.LTS4_SLACK_M`), and priced between two routes that both ride them
  (`mtbmode.lts4_decides`, `LTS4_EXTRA`); LTS 3 runs of 0.5 mi or more priced in the ranking
  (`mtbmode.LONG_LTS3_EXTRA`); either asked round once (`settle`'s road round);
- the time shown at about 6 mph (10 km/h) on singletrack.

Where the harder trails cannot be cleared (the start is on one, or nothing else joins up), the
route is answered with `over_level_m` set, and the front end says so in words: the rider sees
it rather than being refused a ride.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence

from django.conf import settings
from django.db import connection

from pipeline.schema import MTB_LEVEL_COLUMN, MTB_ONLY_COLUMN, validate_schema_name
from routemaker import mtbmode
from routemaker.geo import Point, haversine

from . import presets, segment_info

logger = logging.getLogger(__name__)

PRESET = presets.MOUNTAIN_BIKE
# Rounds of exclusion and re-routing for the level rule, the points one round excludes, and
# how far apart the points are along a too-hard trail (metres).
LEVEL_ROUNDS = 3
POINTS_PER_ROUND = 60
SAMPLE_M = 40.0
# Never excluded within this far of a start, a stop or the end (straight line, metres): the
# router must be able to leave and arrive.
CLEARANCE_M = 300.0
# The road round (`settle`; r7 panel 2026-12-11, Mountain Bike 2.7: Caloosahatchee to Alva kept
# 2,100 m of LTS 3 in one run and Loch Raven 1,682 m of LTS 4, each with one candidate, and
# nothing was asked): where the route kept has at least this much connecting road past the
# rule (`mtbmode.breach_flags`), the router is asked once more with that road excluded. 50 m:
# the ranking's old slack, so a crossing does not ask (our default, unmeasured).
ROAD_ROUND_MIN_M = 50.0


def _has_column(schema: str, column: str) -> bool:
    return segment_info.has_columns(schema, column)


def way_traits(way_ids: Sequence[int]) -> dict[int, tuple[bool, int | None, bool]]:
    """(mtb_only, mtb_level, trail) for each way: whether it is a mountain-bike-only way, its
    level (None where unrated, or before the live table has the column), and whether it is
    trail for the seeking (mountain-bike-only, or an unpaved trail-class way)."""
    ids = sorted({int(w) for w in way_ids if w})
    if not ids:
        return {}
    schema = validate_schema_name(settings.SEGMENT_SCHEMA_LIVE)
    only = f"bool_or(s.{MTB_ONLY_COLUMN})" if _has_column(schema, MTB_ONLY_COLUMN) else "false"
    level = f"max(s.{MTB_LEVEL_COLUMN})" if _has_column(schema, MTB_LEVEL_COLUMN) else "NULL"
    query = (
        f"SELECT s.osm_way_id, {only}, {level}, "
        "bool_or(s.is_trail_class AND s.is_unpaved IS TRUE) "
        f"FROM {schema}.segment AS s WHERE s.osm_way_id = ANY(%s::bigint[]) "
        "GROUP BY s.osm_way_id"
    )
    with connection.cursor() as cursor:
        cursor.execute(query, [ids])
        rows = cursor.fetchall()
    return {
        int(way): (
            bool(mtb_only),
            int(lvl) if lvl is not None else None,
            bool(trail) or bool(mtb_only),
        )
        for way, mtb_only, lvl, trail in rows
    }


def stretches_of(pieces: list, classes: list, traits: dict) -> list[mtbmode.Stretch]:
    out = []
    for piece, cls in zip(pieces, classes, strict=True):
        mtb_only, level, trail = traits.get(piece.way_id, (False, None, False))
        tier = int(cls[0]) if str(cls[0]).isdigit() else None
        out.append(
            mtbmode.Stretch(
                metres=piece.metres,
                tier=tier,
                trail=trail,
                singletrack=mtb_only,
                level=mtbmode.effective_level(mtb_only, level),
            )
        )
    return out


def _pieces(trip: dict, variant: str, costing: dict, deadline, traces) -> list | None:
    from . import routing

    pieces: list = []
    for leg in trip.get("legs") or []:
        trace = routing._trace(variant, costing, leg.get("shape", ""), deadline, traces)
        if trace is None:
            return None
        pieces.extend(routing.trace_reading(trace)[0])
    return pieces


def reading_of(
    trip: dict,
    variant: str,
    costing: dict,
    when: str,
    deadline,
    traces,
    max_level: int,
    preferred_level: int | None = None,
) -> tuple[mtbmode.Reading, list, list[mtbmode.Stretch]] | None:
    """A route's reading, its pieces and its stretches; None where a leg cannot be traced."""
    from . import routing

    pieces = _pieces(trip, variant, costing, deadline, traces)
    if pieces is None:
        return None
    classes = routing.classify(pieces, when)
    stretches = stretches_of(pieces, classes, way_traits([p.way_id for p in pieces]))
    return mtbmode.read(stretches, max_level, preferred_level), pieces, stretches


def lts4_after(stretches: Sequence[mtbmode.Stretch], cut_m: float) -> float:
    """The LTS 4 and Avoid connecting-road metres of a route past its first `cut_m` metres, as
    `mtbmode.read` counts them: what is ridden where the start's pass rule walks the rider
    past the route's beginning (`routing.pass_walk_start`). Round 10 (r9 panel 2026-12-11,
    Mountain Bike 1: Cabin John's routes were ranked with 97 m of LTS 4 in the 1,874 m the
    start pass then cut, so neither read as clear of it and the answer's `mtb.lts4_m` said
    339 m of a route that rides 242 m)."""
    along = total = 0.0
    for s in stretches:
        begin = along
        along += s.metres
        if s.tier is not None and s.tier >= 4 and not s.trail:
            total += max(0.0, along - max(begin, cut_m))
    return total


def exclusion_points(
    pieces: list,
    stretches: Sequence[mtbmode.Stretch],
    max_level: int,
    points: list,
    flags: Sequence[bool] | None = None,
) -> list[tuple[float, float]]:
    """Points on the too-hard trails, about SAMPLE_M apart along them, away from the plan's
    own points; at most POINTS_PER_ROUND. With `flags` (one a stretch), points on the
    stretches flagged instead (the road round's: `mtbmode.breach_flags`)."""
    out: list[tuple[float, float]] = []
    since = SAMPLE_M
    marked = (
        list(flags)
        if flags is not None
        else [s.level is not None and s.level > max_level for s in stretches]
    )
    for piece, mark in zip(pieces, marked, strict=True):
        if not mark:
            since = SAMPLE_M
            continue
        since += piece.metres
        if since < SAMPLE_M:
            continue
        here = Point(piece.lon, piece.lat)
        if any(haversine(here, Point(*p)) < CLEARANCE_M for p in points):
            continue
        out.append((piece.lon, piece.lat))
        since = 0.0
        if len(out) >= POINTS_PER_ROUND:
            break
    return out


def settle(
    trips: list[dict],
    trip: dict,
    request: dict,
    variant: str,
    costing: dict,
    when: str,
    deadline,
    traces: dict,
    max_level: int | None,
    points: list,
    preferred_level: int | None = None,
    level_excludes: list | None = None,
    keeps=None,
) -> tuple[dict, dict]:
    """The route a Mountain Bike plan answers, and what the answer says of it (`mtb`).

    `level_excludes`: where given, the `exclude_locations` the answered route was asked
    with (the trails above the rider's level its rounds steered off) are added to it, so
    the passes after this one ask any way round of theirs with them (the red pass, the
    Avoid-junction pass: `refine.Context.level_excludes`) and do not put the rider back on
    a trail above their level (the 2026-11-08 hunt, P1).

    `keeps`: where given (`refine.level_round_keeps`, `trip` being the calm search's route,
    a loop's way back or the target fit, not the plan's own request answered), whether a
    level round's route may replace `trip` where `trip` was chosen; the rounds re-ask the
    plan's request (the third routing hunt, C3-1). A router alternative chosen is the
    plan's request answered, so its rounds are not held to it."""
    from . import routing

    level = mtbmode.clamp_level(max_level)
    preferred = mtbmode.preferred_level(preferred_level, level)
    info: dict = {
        "max_level": level,
        "preferred_level": preferred,
        "candidates": 0,
        "rounds": 0,
        "limited": None,
    }
    candidates = [trip] + [t for t in trips[1:] if t is not trip and t.get("legs")]
    readings: list = []
    kept: list[dict] = []
    try:
        for candidate in candidates:
            found = reading_of(
                candidate,
                variant,
                costing,
                when,
                deadline,
                traces,
                level,
                preferred_level=preferred,
            )
            if found is not None:
                readings.append(found)
                kept.append(candidate)
    except (routing.DeadlineExceeded, routing.RouterUnavailable):
        info["limited"] = "time"
    if not readings:
        info["limited"] = info["limited"] or "untraced"
        return trip, info
    info["candidates"] = len(readings)
    chosen = mtbmode.best([r[0] for r in readings])
    best_trip, best = kept[chosen], readings[chosen]
    guard = keeps if best_trip is trip else None
    excludes: list[tuple[float, float]] = []
    base = {k: v for k, v in request.items() if k not in ("alternates", "exclude_locations")}
    # The route the next round's points come from: the last one the router gave, so each
    # round clears what the one before it found (the exclusions accumulate).
    current = best
    best_excludes: list[tuple[float, float]] = []
    while current[0].over_level_m > 1.0 and info["rounds"] < LEVEL_ROUNDS:
        more = exclusion_points(current[1], current[2], level, points)
        if not more:
            info["limited"] = "no_way_round"
            break
        excludes = (excludes + more)[-150:]
        info["rounds"] += 1
        try:
            answer, _timed_out = routing._route(
                variant,
                {**base, "exclude_locations": [{"lon": x, "lat": y} for x, y in excludes]},
                deadline,
            )
            again = answer.get("trip") or {}
            found = reading_of(
                again, variant, costing, when, deadline, traces, level, preferred_level=preferred
            )
        except routing.RouterRefused:
            info["limited"] = "no_way_round"
            break
        except (routing.DeadlineExceeded, routing.RouterUnavailable):
            info["limited"] = "time"
            break
        if found is None:
            break
        current = found
        if mtbmode.better(found[0], best[0]) and (guard is None or guard(again)):
            best_trip, best = again, found
            best_excludes = list(excludes)
    # The road round: the connecting road past the rule asked round once, as the level rounds
    # ask round a harder trail, and kept by the same ranking (`mtbmode.better`: a route clear
    # of LTS 4 and Avoid before length, else their price and a long LTS 3 run's; r8 panel
    # 2026-12-11, Mountain Bike 1: Loch Raven took a way round of 24.4 km for 8.3 km that
    # still rode 1,630 m of LTS 4, for 52 m less of it) and the same guard. One router call
    # and its reading, inside the late deadline (`refine.late_deadline`'s); not asked with
    # under a round's time left.
    if best[0].over_level_m <= 1.0 and best[0].breach_m >= ROAD_ROUND_MIN_M:
        from . import refine

        late = routing.Deadline(deadline.at - refine.REFINE_TRACE_RESERVE_S, deadline.per_call_s)
        road: dict = {
            "asked": False,
            "taken": False,
            "refused": None,
            "breach_m": round(best[0].breach_m, 1),
            "lts4_m": round(best[0].lts4_m, 1),
            "length_m": round(best[0].length_m, 1),
        }
        info["road_round"] = road
        more = exclusion_points(best[1], best[2], level, points, mtbmode.breach_flags(best[2]))
        if not more:
            road["refused"] = "no_way_round"
        elif late.at - routing.clock() < refine.REFINE_ROUND_MIN_S:
            road["refused"] = "time"
        else:
            road["asked"] = True
            asked_with = (best_excludes + more)[-150:]
            try:
                answer, _timed_out = routing._route(
                    variant,
                    {**base, "exclude_locations": [{"lon": x, "lat": y} for x, y in asked_with]},
                    late,
                )
                again = answer.get("trip") or {}
                found = reading_of(
                    again, variant, costing, when, late, traces, level, preferred_level=preferred
                )
            except routing.RouterRefused:
                found, road["refused"] = None, "no_way_round"
            except (routing.DeadlineExceeded, routing.RouterUnavailable):
                found, road["refused"] = None, "time"
            if found is not None:
                # The way round's own figures, taken or not, so the answer says what decided.
                road["found"] = {
                    "length_m": round(found[0].length_m, 1),
                    "breach_m": round(found[0].breach_m, 1),
                    "lts4_m": round(found[0].lts4_m, 1),
                    "trail_m": round(found[0].trail_m, 1),
                    "over_level_m": round(found[0].over_level_m, 1),
                    "ranked_m": round(found[0].ranked_m, 1),
                    "kept_ranked_m": round(best[0].ranked_m, 1),
                    # What the two were ranked by (`mtbmode.decided_by`): `lts4` only where
                    # one of them is clear of LTS 4 and Avoid road, else the price.
                    "decided_by": mtbmode.decided_by(found[0], best[0]),
                }
                if [leg.get("shape") for leg in again.get("legs") or []] == [
                    leg.get("shape") for leg in best_trip.get("legs") or []
                ]:
                    # The router's answer with the road excluded is the route itself (the
                    # points fell clear of the way it rides): said apart from `not_better`.
                    road["refused"] = "same_route"
                elif not mtbmode.better(found[0], best[0]):
                    road["refused"] = "not_better"
                elif guard is not None and not guard(again):
                    road["refused"] = "held"
                else:
                    best_trip, best = again, found
                    best_excludes = asked_with
                    road["taken"] = True
            elif road["refused"] is None:
                road["refused"] = "untraced"
    if level_excludes is not None:
        level_excludes.extend({"lon": x, "lat": y} for x, y in best_excludes)
    reading = best[0]
    info.update(figures(reading))
    if reading.over_level_m <= 1.0 and info["limited"] == "no_way_round":
        info["limited"] = None
    return best_trip, info


def figures(reading: mtbmode.Reading) -> dict:
    """What the answer's `mtb` says of one route's reading."""
    return {
        "trail_m": round(reading.trail_m, 1),
        "singletrack_m": round(reading.singletrack_m, 1),
        "over_level_m": round(reading.over_level_m, 1),
        "long_lts3_m": round(reading.long_lts3_m, 1),
        "lts4_m": round(reading.lts4_m, 1),
        "easier_m": round(reading.easier_m, 1),
        "harder_m": round(reading.harder_m, 1),
        "trail_weight": mtbmode.TRAIL_WEIGHT,
        "path_trail_weight": mtbmode.PATH_TRAIL_WEIGHT,
        "long_lts3_extra": mtbmode.LONG_LTS3_EXTRA,
        "lts4_extra": mtbmode.LTS4_EXTRA,
        "lts4_slack_m": mtbmode.LTS4_SLACK_M,
        "level_step": mtbmode.LEVEL_STEP,
        "level_reach": mtbmode.LEVEL_REACH,
        "singletrack_speed_kmh": mtbmode.SINGLETRACK_SPEED_KMH,
    }


def reread(
    trip: dict,
    variant: str,
    costing: dict,
    when: str,
    deadline,
    traces,
    max_level: int | None,
    preferred_level: int | None = None,
) -> dict | None:
    """One route's own reading, for a route answered beside or after `settle`'s: the way
    round an Avoid-rated junction, a candidate the rider may pick, or the answer once the
    later passes have changed it. Every route a Mountain Bike plan offers says in words how
    much of it is above the rider's level, so a harder trail is never shown without its
    warning. None where a leg cannot be traced or the budget is gone (its traces are
    usually remembered from the passes that made it)."""
    from . import routing

    level = mtbmode.clamp_level(max_level)
    preferred = mtbmode.preferred_level(preferred_level, level)
    try:
        found = reading_of(
            trip, variant, costing, when, deadline, traces, level, preferred_level=preferred
        )
    except (routing.DeadlineExceeded, routing.RouterUnavailable):
        return None
    if found is None:
        return None
    return {
        "max_level": level,
        "preferred_level": preferred,
        "limited": None,
        **figures(found[0]),
    }
