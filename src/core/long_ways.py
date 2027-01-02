"""The ways a very long trip can take, and where the picked one is cut into stretches to plan.

A trip over the route API's limit (`core.api.MAX_SPAN_M`) is planned in two steps. First the
router finds a few whole ways (`find_ways`), each rated whole and none searched for calmer
streets, and the rider picks one. Then that way is cut (`cut`) into stretches the calm search can
work on. Choosing the way matters more than polishing it: on ten trips (2027-01-02) the ways
differed by 15 to 220% and the calm search improved one by 0 to 13%.

**The recipe** is what those ten trips chose: the rider's own settings; the traffic slider at 40;
a wall across the own way at a quarter and at three quarters, so the next answer goes round one
side or the other; and through the two long trails that fit best off the own way. It came within
1.1% of the best of 8 to 11 ways on average. The own line alone was up to 24% worse.

Ways are ranked by one total at the app's own prices (`total_m`): miles, climbing, stress and red
junctions. `find_ways` is the whole of the finding: what calls it takes `Way`s, in order, and does
not know how they were made, so ready-made ways may join or replace the searches.

Each search holds one to two gigabytes in the router, so they run one after another and none is
asked again on its own (`routing.whole_way`). Closures are left to the stretches.

Nothing here is written to a log with a point or a name in it."""

from __future__ import annotations

import bisect
import dataclasses
import itertools
import logging
import math
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass, field

import shapely
from django.conf import settings

from pipeline.schema import (
    CAR_FREE_COLUMN,
    FACILITY_COLUMN,
    SEEK_INDEX_PREDICATE,
    TRAIL_NAME_COLUMN,
    TRAIL_RUN_COLUMN,
    TRAIL_RUN_GAP_M,
    validate_schema_name,
)
from pipeline.trail_routes import NAME_KEY, RUN_PROJECTION_SRID
from pipeline.variants import Variant
from routemaker import ridetime
from routemaker.geo import haversine_lonlat as metres_between
from routemaker.workzones import CLOSED, active

from . import (
    ferries,
    geocode,
    junction_raters,
    legsplit,
    presets,
    refine,
    route_cache,
    routing,
    segment_info,
    workzones,
)
from .dedodge import encode_polyline6

logger = logging.getLogger(__name__)

MI = 1609.344
# A very long trip has no day, so it is planned for a weekday, off peak. The weekend graph's
# router has no memory for these searches.
WHEN = ridetime.WEEKDAY_OFFPEAK

# --- The recipe (see above) ---
OTHER_STRESS = 40
OTHER_KEY = f"dial {OTHER_STRESS}"
WALLS_AT = (0.25, 0.75)
# 15 miles across, and thin: under the router's 50 km of outline (`max_exclude_polygons_length`).
WALL_HALF_M = 12_000.0
WALL_THICK_M = 60.0
# The own way's direction at a wall is read between places this far before and after it.
WALL_AIM_M = 16_000.0
TRAILS = 2
TRAIL_MIN_M = 16_000.0
# A trail is looked for where going by it is at most this many times the straight line.
TRAIL_ELLIPSE = 1.35
TRAIL_OFF_LINE_M = 1_500.0
TRAIL_READ_S = 30.0

# A way sharing this much of its road with a better one is the same way to a rider.
SAME_SHARE = 0.70
# At most this many ways are offered.
SHOWN = 3
# How long one way may take to rate; DC to Boston took 7 to 15 s.
RATE_S = 180.0
# No road is read on a line shorter than this, metres (our default).
RATED_MIN_M = 10.0

# --- Names (our defaults) ---
# A trail ridden this far names a way, where the others ride under a tenth of that on it.
NAME_TRAIL_M = 5 * MI
# A town this far from every other way names it, where no trail does.
NAME_TOWN_M = 10 * MI

# --- Towns to stop at (our defaults) ---
DAY_MI = 60.0
TOWN_RADIUS_KM = 8.0
# Where a town is looked for about a day's end, as shares of a day, the first with one taken.
TOWN_LOOKS = (0.0, -0.1, 0.1, -0.2, 0.2)

# --- Cutting ---
STRETCH_M = 30 * MI
# The calm search stops at 37 mi of straight line (`refine.REFINE_MAX_SPAN_M`).
STRETCH_MAX_M = 34 * MI
# The most of the way one stretch rides, boats left out: round a bay, two places a short straight
# line apart can be 140 miles of road from one another (our default).
RIDDEN_MAX_M = 50 * MI
# How far a night stop may be from the picked way (our default).
NIGHT_OFF_M = 15 * MI
# Two nights this near each other are in one town, whichever the way passes first; this near, they
# are one place, with nothing to ride between them (our defaults).
SAME_TOWN_M = 5 * MI
SAME_PLACE_M = 100.0
# No cut of its own for a way's trail where a night stop or an end is this near.
THROUGH_ROOM_M = 5 * MI
# The room a cut keeps from a closure, metres.
CLOSURE_ROOM_M = 500.0

Place = tuple[float, float]


@dataclass
class Way:
    """One whole way, as plain values: `dataclasses.asdict` of it is JSON, and `Way(**that)` is it
    again. `busy` and `boats` are [from, to] metres along `line`."""

    # How it was found: "own", "dial 40", "wall 0.25", "trail 1"...
    key: str
    line: str  # polyline6
    distance_m: float
    climb_m: float
    # Metres at each stress level (`routing.STRESS_KEYS`).
    stress_m: dict[str, float]
    ferries: int
    ferry_m: float
    # What it was ranked by (`total_m`).
    total_m: float
    busy: list[list[float]]
    boats: list[list[float]]
    # The place on the trail it was sent through, always a cut: without it a stretch could leave
    # the trail for a shorter way.
    through: list[float] | None = None
    # What sets it apart, for the page to say in the rider's language: "trail" ("By the
    # {name}"), "town" ("By way of {name}"), "own" ("Your settings") or "number" ("Way {n}", its
    # place in the list).
    named_for: str = "number"
    name: str | None = None
    # [{"mile", "point", "name"}], about a day apart.
    towns: list[dict] = field(default_factory=list)


@dataclass
class Found:
    """A way as searched for and rated, with what ranking and naming it against the others need."""

    way: Way
    # Seconds of each search it took (`routing.WholeWay.searches`), and of its rating.
    searches: tuple[float, ...]
    rate_s: float
    # Metres ridden on each OSM way, and on each named path.
    road_m: dict[int, float]
    trail_m: dict[str, float]


@dataclass(frozen=True)
class Cut:
    """A stretch's end: metres along the way, its place, and the night it is (its place in
    `nights`), or None."""

    at_m: float
    point: Place
    night: int | None = None


@dataclass(frozen=True)
class Rating:
    """A stretch's road as one reading, whoever found it (`rate_line`): its total (`total_m`), and
    its metres of LTS 4 and over, and of LTS 3 and over."""

    total_m: float
    lts4_m: float
    busy_m: float


class NightRefused(ValueError):
    """A night stop too far from the picked way, or out of order along it: `index` says which."""

    def __init__(self, index: int) -> None:
        super().__init__(f"night {index} is not along the way")
        self.index = index


def rides(preset_name: str, dials: routing.Dials) -> bool:
    """Whether very long trips are planned for a ride type: a bike ride on the standard graph,
    the only one with the memory. So never an electric one, which has a graph of its own."""
    if (
        preset_name in presets.TRANSIT_PRESETS
        or preset_name in presets.ON_FOOT_PRESETS
        or preset_name in presets.BIKESHARE_PRESETS
        or preset_name == presets.RUN
    ):
        return False
    asked = dataclasses.replace(dials, when=WHEN)
    return routing.ride_variant(preset_name, asked) == Variant.STANDARD.value


def find_ways(
    points: Sequence[Sequence[float]],
    preset_name: str,
    dials: routing.Dials,
    *,
    day_mi: float = DAY_MI,
    searching: Callable[[str], None] | None = None,
    searched: Callable[[], None] | None = None,
) -> list[Way]:
    """Up to `SHOWN` ways from the first of `points` to the last, best first, named, with towns
    about `day_mi` apart. `searching(key)` is called before each search, which its caller may
    write down first, and may raise to end the work; `searched()` after each, found or not, before
    the way is rated.

    Raises what `routing.whole_way` does where the rider's own way cannot be found, and NoRoute
    where no way could be rated. Where a later search fails, its way is left out."""
    shown = _best(list(search(points, preset_name, dials, searching, searched)))
    if not shown:
        raise routing.NoRoute("no way between these points could be rated")
    for one in shown:
        one.way.towns = towns_along(one.way, day_mi)
    _name(shown)
    return [one.way for one in shown]


# --- Finding ---------------------------------------------------------------------------------


def search(
    points: Sequence[Sequence[float]],
    preset_name: str,
    dials: routing.Dials,
    searching: Callable[[str], None] | None = None,
    searched: Callable[[], None] | None = None,
) -> Iterator[Found]:
    """The recipe's ways, each as it is found and rated (one that cannot be rated is left out)."""
    if not rides(preset_name, dials):
        raise ValueError(f"{preset_name} is not planned this far")
    dials = dataclasses.replace(dials, when=WHEN)
    start, end = _place(points[0]), _place(points[-1])
    stress, hills = _sliders(preset_name, dials)
    left_out: tuple = ()

    def ask(key: str, dial: int = stress, through: Sequence[Place] = (), walls: Sequence = ()):
        nonlocal left_out
        if searching is not None:
            searching(key)
        costing = routing.ride_costing(preset_name, dial, hills, False, dials)
        traces: dict = {}
        try:
            found = routing.whole_way(
                [start, *through, end],
                costing,
                avoid_ferries=dials.avoid_ferries,
                walls=walls,
                left_out=left_out,
                traces=traces,
            )
        finally:
            if searched is not None:
                searched()
        left_out = found.left_out
        began = routing.clock()
        read = _rated(found.trip, [start, end], preset_name, dials, stress, hills, costing, traces)
        if read is None:
            logger.warning("a whole way (%s) could not be rated", key)
        return found, read, routing.clock() - began

    found, read, rate_s = ask("own")
    line = routing.trip_line(found.trip)
    if read is not None:
        yield _found("own", found, *read, rate_s)
    del found, read
    others: list[tuple[str, dict]] = []
    if stress != OTHER_STRESS:
        others.append((OTHER_KEY, {"dial": OTHER_STRESS}))
    others += [(f"wall {at}", {"walls": [wall(line, at)]}) for at in WALLS_AT]
    others += [
        (f"trail {n}", {"through": [place]})
        for n, place in enumerate(long_trails(start, end, line)[:TRAILS], 1)
    ]
    for key, how in others:
        try:
            found, read, rate_s = ask(key, **how)
        except routing.PlanCancelled:
            raise
        except (routing.NoRoute, routing.TooLong) as error:
            logger.info("no whole way (%s): %s", key, type(error).__name__)
            continue
        except (routing.RouterUnavailable, routing.DeadlineExceeded) as error:
            # The router may be out of memory or restarting: no more is asked of it.
            logger.warning("whole ways stopped at %s: %s", key, type(error).__name__)
            return
        if read is not None:
            yield _found(key, found, *read, rate_s, how.get("through", ()))


def found_at(key: str, stress: int | None) -> int | None:
    """Where the traffic slider stood for the way called `key` (`Way.key`): `stress`, the rider's,
    but for the way at `OTHER_STRESS`."""
    return OTHER_STRESS if key == OTHER_KEY else stress


def _sliders(preset_name: str, dials: routing.Dials) -> tuple[int, int]:
    """Where the ride's two sliders stand: the rider's, else the ride type's."""
    stress, hills = dials.stress, dials.hills
    if stress is None:
        stress = presets.stress_start(preset_name, dials.carrying)
    return stress, presets.PRESETS[preset_name].hills if hills is None else hills


def _rated(trip, ends, preset_name, dials, stress, hills, costing, traces):
    """(the way's reading, its total), at the rider's own prices whatever the costing that found
    it; None where it cannot be read."""
    deadline = routing.Deadline(routing.clock() + RATE_S, routing.LONG_ROUTER_TIMEOUT_S)
    schema = validate_schema_name(settings.SEGMENT_SCHEMA_LIVE)
    raters = junction_raters.loaded()
    ctx = refine.Context(
        variant=Variant.STANDARD.value,
        request={},
        costing=costing,
        when=WHEN,
        deadline=deadline,
        traces=traces,
        points=[list(p) for p in ends],
        roadway_only=False,
        with_facility=routing._has_facility_columns(schema),
        schema=schema,
        quiet_cost=refine.quiet_cost_per_m(costing),
        avoid=route_cache.avoid_list(),
        junction_ratings=route_cache.junction_ratings(),
        beacons=route_cache.beacons(),
        raters=junction_raters.near if raters else None,
        rater_medians=junction_raters.medians() if raters else {},
        **routing.ride_prices(preset_name, dials, stress, hills),
    )
    try:
        read = refine.analyse(trip, ctx, deadline)
    except routing.PlanCancelled:
        raise
    except (routing.DeadlineExceeded, routing.RouterRefused):
        return None
    return None if read is None else (read, total_m(read, ctx))


def rate_line(
    line: Sequence[Sequence[float]], preset_name: str, dials: routing.Dials
) -> Rating | None:
    """A line on the map rated whole, as `find_ways` rates a way: nothing is routed, so two
    versions of a stretch are read alike. None where it cannot be. Its heights are `/height`'s and
    its road is `/trace_attributes`': a `/trace_route` by edge walk with heights crashes Valhalla
    3.9.1 on a line under about 0.2 mi.

    Raises RouterUnavailable, or RouterTimedOut of it, where the router does not answer."""
    dials = dataclasses.replace(dials, when=WHEN)
    line = [_place(point) for point in line]
    along = _along(line)
    if along[-1] < RATED_MIN_M:
        return None
    stress, hills = _sliders(preset_name, dials)
    costing = routing.ride_costing(preset_name, stress, hills, False, dials)
    km, seconds = along[-1] / 1000.0, along[-1] / refine.flat_speed_ms(costing)
    summary = {"length": km, "time": seconds, "cost": seconds}
    leg = {"shape": encode_polyline6(line), "summary": summary}
    step_m = routing.ELEVATION_INTERVAL_M
    marks = [i * step_m for i in range(math.ceil(along[-1] / step_m))] + [along[-1]]
    asked = {"shape": [dict(zip(("lon", "lat"), _on(line, along, m), strict=True)) for m in marks]}
    deadline = routing.Deadline(routing.clock() + RATE_S, routing.LONG_ROUTER_TIMEOUT_S)
    try:
        heights = routing._call(Variant.STANDARD.value, "height", asked, deadline).get("height")
    except routing.PlanCancelled:
        raise
    except routing.DeadlineExceeded:
        return None
    except routing.RouterRefused:
        heights = None
    if heights:
        leg["elevation"] = [h if h is not None and h > -1000 else None for h in heights]
    trip = {"legs": [leg], "summary": summary}
    found = _rated(trip, [line[0], line[-1]], preset_name, dials, stress, hills, costing, {})
    if found is None:
        return None
    read, total = found
    metres = routing.totals(zip(read.pieces, read.rated_classes, strict=True))[0]
    lts4_m = metres["4"] + metres["5"]
    return Rating(total, lts4_m, metres["3"] + lts4_m)


def total_m(read: refine.Analysis, ctx: refine.Context) -> float:
    """A way's one figure: its miles and climbing (`refine.charged_m`), and its stress at what the
    slider says a mile of it is worth, each red junction at its price at least
    (`refine.red_price_saved_m`, which says the same of two routes)."""
    ratio = refine.worth_ratio(ctx)
    reds_m = refine.WORTH_WEIGHTS.lts4 * read.red_m
    price_m = (
        refine.red_count(read) * refine.red_price_s(ctx) * refine.QUIET_COST_FACTOR / ctx.quiet_cost
    )
    return (
        refine.charged_m(read, ctx)
        + ratio * (refine.stress_weight_m(read, ctx) - reds_m)
        + max(price_m, ratio * reds_m)
    )


def _found(
    key: str, found: routing.WholeWay, read, total: float, rate_s: float, through=()
) -> Found:
    """The plain values kept of a way: a reading of 600 miles is tens of megabytes."""
    line = routing.trip_line(found.trip)
    along = _along(line)
    boats = [[along[c.begin], along[c.end]] for c in ferries.crossings(found.trip)]
    # The traced edges' metres onto the line's own.
    traced = sum(piece.metres for piece in read.pieces)
    scale = along[-1] / traced if traced else 1.0
    runs = legsplit.busy_runs([p.metres for p in read.pieces], refine._busy_flags(read))
    classified = list(zip(read.pieces, read.rated_classes, strict=True))
    road_m: dict[int, float] = {}
    trail_m: dict[str, float] = {}
    unnamed = routing.sidepath_names_of([p for p, cls in classified if cls[1] == "path"])
    for piece, cls in classified:
        if piece.way_id:
            road_m[piece.way_id] = road_m.get(piece.way_id, 0.0) + piece.metres
        if cls[1] == "path":
            name = piece.names[0] if piece.names else unnamed.get(piece.way_id)
            if name:
                trail_m[str(name)] = trail_m.get(str(name), 0.0) + piece.metres
    way = Way(
        key=key,
        line=encode_polyline6(line),
        distance_m=routing._trip_length_m(found.trip),
        climb_m=read.climb_m,
        stress_m=routing.totals(classified)[0],
        ferries=len(boats),
        ferry_m=sum(b - a for a, b in boats),
        total_m=total,
        busy=[[a * scale, b * scale] for a, b in runs],
        boats=boats,
        through=list(through[0]) if through else None,
    )
    return Found(way, found.searches, rate_s, road_m, trail_m)


def wall(line: Sequence[Place], share: float) -> list[list[float]]:
    """A thin closed ring across `line` at `share` of its length, `WALL_HALF_M` to each side."""
    along = _along(line)
    middle_m = share * along[-1]
    middle = _at(line, along, middle_m)
    before = _at(line, along, middle_m - WALL_AIM_M)
    after = _at(line, along, middle_m + WALL_AIM_M)
    shrink = _shrink(middle)
    dx, dy = (after[0] - before[0]) * shrink, after[1] - before[1]
    size = math.hypot(dx, dy) or 1.0
    ux, uy = dx / size, dy / size
    ring = []
    for side, face in ((1, 1), (1, -1), (-1, -1), (-1, 1)):
        x = -uy * side * WALL_HALF_M + ux * face * WALL_THICK_M / 2
        y = ux * side * WALL_HALF_M + uy * face * WALL_THICK_M / 2
        ring.append([middle[0] + x / DEGREE_M / shrink, middle[1] + y / DEGREE_M])
    return [*ring, ring[0]]


def long_trails(start: Place, end: Place, line: Sequence[Place]) -> list[Place]:
    """A place in the middle of each long calm trail near the trip that `line` does not ride, best
    first: the most progress towards the end and the most trail for the least way round."""
    span_m = metres_between(start, end)
    schema = validate_schema_name(settings.SEGMENT_SCHEMA_LIVE)
    if not segment_info.has_columns(
        schema, TRAIL_NAME_COLUMN, TRAIL_RUN_COLUMN, FACILITY_COLUMN, CAR_FREE_COLUMN
    ):
        return []
    # The ellipse at its widest, 0.454 of the straight line, in degrees of each.
    reach = math.sqrt(TRAIL_ELLIPSE**2 - 1) / 2 * span_m / DEGREE_M
    lons, lats = sorted((start[0], end[0])), sorted((start[1], end[1]))
    reach_lon = reach / min(_shrink((0.0, lats[0] - reach)), _shrink((0.0, lats[1] + reach)))
    key = NAME_KEY.format(name=TRAIL_NAME_COLUMN)
    try:
        with routing.plan_cursor(TRAIL_READ_S) as cursor:
            # A name is not a trail ("Rail Trail" is many a town's): its ways are one where they
            # chain, as the rebuild chains them for `trail_run_m`. The seek index's predicate is
            # there word for word, for the planner to use that index.
            cursor.execute(
                f"SELECT {key}, ST_ClusterDBSCAN(ST_Transform(geometry, {RUN_PROJECTION_SRID}), "
                f"eps := {TRAIL_RUN_GAP_M}, minpoints := 1) OVER (PARTITION BY {key}), "
                "ST_X(ST_LineInterpolatePoint(geometry, 0.5)), "
                "ST_Y(ST_LineInterpolatePoint(geometry, 0.5)), "
                f"ST_Length(geometry::geography) FROM {schema}.segment "
                f"WHERE ({SEEK_INDEX_PREDICATE}) "
                f"AND {TRAIL_RUN_COLUMN} >= %s AND {TRAIL_NAME_COLUMN} IS NOT NULL "
                "AND is_trail_class AND stress_tier <= 2 "
                "AND geometry && ST_Expand(ST_MakeEnvelope(%s, %s, %s, %s, 4326), %s, %s)",
                [TRAIL_MIN_M, lons[0], lats[0], lons[1], lats[1], reach_lon, reach],
            )
            rows = cursor.fetchall()
    except routing.PlanCancelled:
        raise
    except routing.DeadlineExceeded:
        logger.warning("the long trails could not be read in %.0f s", TRAIL_READ_S)
        return []
    trails: dict[tuple[str, int], list[tuple[float, Place, float]]] = {}
    shrink = _shrink(start)
    ux, uy = (end[0] - start[0]) * shrink, end[1] - start[1]
    for name, run, lon, lat, metres in rows:
        place = (lon, lat)
        if metres_between(start, place) + metres_between(place, end) > TRAIL_ELLIPSE * span_m:
            continue
        # How far along the straight line it is, from 0 at the start to 1 at the end.
        share = ((lon - start[0]) * shrink * ux + (lat - start[1]) * uy) / (ux * ux + uy * uy)
        trails.setdefault((name, run), []).append((share, place, metres))
    own = _flat(line, shrink)
    ranked = []
    for parts in trails.values():
        whole_m = sum(metres for _share, _place, metres in parts)
        if whole_m < TRAIL_MIN_M:
            continue
        parts.sort()
        ridden = itertools.accumulate(metres for _share, _place, metres in parts)
        half = next(i for i, metres in enumerate(ridden) if metres >= whole_m / 2)
        middle = parts[half][1]
        if _off_m(own, middle, shrink) < TRAIL_OFF_LINE_M:
            continue
        progress_m = (parts[-1][0] - parts[0][0]) * span_m
        round_m = metres_between(start, middle) + metres_between(middle, end) - span_m
        ranked.append((progress_m + whole_m / 2 - round_m, middle))
    return [place for _worth, place in sorted(ranked, reverse=True)]


# --- Choosing and naming -----------------------------------------------------------------------


def _best(found: list[Found]) -> list[Found]:
    """The best few by the one total, none a near-copy of a better one."""
    kept: list[Found] = []
    for one in sorted(found, key=lambda f: f.way.total_m):
        if len(kept) < SHOWN and all(_shared(one, other) < SAME_SHARE for other in kept):
            kept.append(one)
    return kept


def _shared(a: Found, b: Found) -> float:
    """The share of the shorter way's road the other rides too."""
    if sum(b.road_m.values()) < sum(a.road_m.values()):
        a, b = b, a
    whole = sum(a.road_m.values())
    return sum(m for way, m in a.road_m.items() if way in b.road_m) / whole if whole else 1.0


def _name(shown: list[Found]) -> None:
    """Names each way for its longest trail the others do not ride, else for the town on it
    furthest from the others, else for the rider's own settings, else for its place."""
    lines = [routing.decode_polyline6(one.way.line) for one in shown]
    for index, one in enumerate(shown):
        others = shown[:index] + shown[index + 1 :]
        trail = max(
            (
                (metres, name)
                for name, metres in one.trail_m.items()
                if metres >= NAME_TRAIL_M
                and all(other.trail_m.get(name, 0.0) < metres / 10 for other in others)
            ),
            default=None,
        )
        town = None
        if trail is None and others:
            shrink = _shrink(lines[index][0])
            rest = [_flat(line, shrink) for i, line in enumerate(lines) if i != index]
            town = max(
                (
                    (off_m, stop["name"])
                    for stop in one.way.towns
                    if (off_m := min(_off_m(line, stop["point"], shrink) for line in rest))
                    >= NAME_TOWN_M
                ),
                default=None,
            )
        if trail is not None:
            one.way.named_for, one.way.name = "trail", trail[1]
        elif town is not None:
            one.way.named_for, one.way.name = "town", town[1]
        else:
            one.way.named_for = "own" if one.way.key == "own" else "number"


def towns_along(way: Way, day_mi: float = DAY_MI) -> list[dict]:
    """Towns about a day's ride apart along a way: {"mile", "point", "name"}, in order. A city or
    town near a day's end comes before a village. Empty where Photon does not answer."""
    line = routing.decode_polyline6(way.line)
    along = _along(line)
    day_m = max(day_mi, 1.0) * MI
    days = round(along[-1] / day_m)
    out: list[dict] = []
    try:
        for night in range(1, days):
            stop = None
            for look in TOWN_LOOKS:
                lon, lat = _at(line, along, along[-1] * night / days + look * day_m)
                rows = geocode.towns_near(lat, lon, radius_km=TOWN_RADIUS_KM)
                if rows and (stop is None or rows[0]["osm_value"] in ("city", "town")):
                    stop = rows[0]
                if stop is not None and stop["osm_value"] in ("city", "town"):
                    break
            if stop is not None:
                point = (stop["lon"], stop["lat"])
                mile = round(_nearest_m(line, along, point)[0] / MI, 1)
                if not out or mile > out[-1]["mile"]:
                    out.append({"mile": mile, "point": list(point), "name": stop["name"]})
    except geocode.Unavailable:
        logger.warning("the towns along a whole way could not be read")
        return []
    return out


# --- Cutting ----------------------------------------------------------------------------------


def cut(way: Way, nights: Sequence[Sequence[float]] = ()) -> list[Cut]:
    """The ends of the stretches the picked way is planned in, the trip's start and end included:
    each about `STRETCH_M` of straight line, none over `STRETCH_MAX_M` or over `RIDDEN_MAX_M` of
    the way, unless a boat alone is. Every night stop, in order, is one, but for a second night at
    the very same place, which the first one's cut stands for. The rest are on the way's own line,
    off its ferries and the closures in force, and off busy stretches where there is room
    (`legsplit`).

    Raises NightRefused for a night over `NIGHT_OFF_M` from the way, or before the one before
    it along the way, unless both are in one town."""
    line = routing.decode_polyline6(way.line)
    along = _along(line)
    ends = [Cut(0.0, line[0])]
    for index, point in enumerate(nights):
        at_m, off_m = _nearest_m(line, along, point, after_m=ends[-1].at_m)
        if off_m > NIGHT_OFF_M or not 0.0 < at_m < along[-1]:
            raise NightRefused(index)
        if at_m == ends[-1].at_m:
            apart_m = metres_between(ends[-1].point, _place(point))
            if apart_m > SAME_TOWN_M:
                raise NightRefused(index)
            if apart_m < SAME_PLACE_M:
                continue
        ends.append(Cut(at_m, _place(point), index))
    ends.append(Cut(along[-1], line[-1]))
    if way.through is not None:
        at_m = _nearest_m(line, along, way.through)[0]
        if all(abs(end.at_m - at_m) > THROUGH_ROOM_M for end in ends):
            ends = sorted([*ends, Cut(at_m, _place(way.through))], key=lambda end: end.at_m)
    # The middles of the line's straight parts: a junction is always one of its vertices.
    ashore = [
        ((a + b) / 2, (p[0] + q[0]) / 2, (p[1] + q[1]) / 2, b - a)
        for p, q, a, b in zip(line, line[1:], along, along[1:], strict=False)
        if b - a >= legsplit.MIN_EDGE_M and not any(lo <= (a + b) / 2 <= hi for lo, hi in way.boats)
    ]
    open_ = _off_closures(ashore)
    busy = [(a, b) for a, b in way.busy]
    out = ends[:1]
    for end in ends[1:]:
        out += [*_between(out[-1], end, open_, ashore, busy, way.boats), end]
    return out


def _between(a: Cut, b: Cut, open_: list, ashore: list, busy: list, boats: list) -> list[Cut]:
    """The cuts between two ends, until no stretch is over `STRETCH_MAX_M` or `RIDDEN_MAX_M`."""
    span_m = metres_between(a.point, b.point)
    afloat_m = sum(max(0.0, min(hi, b.at_m) - max(lo, a.at_m)) for lo, hi in boats)
    ridden_m = b.at_m - a.at_m - afloat_m
    if span_m <= STRETCH_MAX_M and ridden_m <= RIDDEN_MAX_M:
        return []
    count = max(
        2, legsplit.leg_count(span_m, STRETCH_M), legsplit.leg_count(ridden_m, RIDDEN_MAX_M)
    )
    cuts = [
        Cut(at, (lon, lat))
        for at, lon, lat in legsplit.split_points(open_, busy, a.at_m, b.at_m, count)
    ]
    if not cuts:
        # No place with room near the even split: the nearest the middle, closed or not at worst.
        middle = (a.at_m + b.at_m) / 2
        for marks in (open_, ashore):
            inside = [m for m in marks if a.at_m < m[0] < b.at_m]
            if inside:
                at, lon, lat, _ = min(inside, key=lambda m: abs(m[0] - middle))
                cuts = [Cut(at, (lon, lat))]
                break
        else:
            return []
    out: list[Cut] = []
    before = a
    for end in [*cuts, b]:
        out += _between(before, end, open_, ashore, busy, boats)
        if end is not b:
            out.append(end)
        before = end
    return out


def _off_closures(marks: list) -> list:
    """The marks with room from every closure in force (all of them where none can be read)."""
    at = workzones.ride_moment(WHEN)
    shut = [
        zone
        for zone in workzones.snapshot().zones
        if zone.kind == CLOSED and len(zone.line) > 1 and active(zone, at)
    ]
    if not shut or not marks:
        return marks
    shrink = _shrink((marks[0][1], marks[0][2]))
    tree = shapely.STRtree(
        [
            shapely.Polygon(flat) if zone.area else flat
            for zone in shut
            for flat in [_flat(zone.line, shrink)]
        ]
    )
    spots = shapely.points([(lon * shrink, lat) for _, lon, lat, _ in marks])
    near = set(tree.query(spots, predicate="dwithin", distance=CLOSURE_ROOM_M / DEGREE_M)[0])
    return [mark for i, mark in enumerate(marks) if i not in near]


# --- Along a line -----------------------------------------------------------------------------

DEGREE_M = 111_195.0


def _place(point: Sequence[float]) -> Place:
    return (float(point[0]), float(point[1]))


def _shrink(place: Sequence[float]) -> float:
    """What a degree of longitude is to one of latitude there: near enough for the distances
    above, which are ours to choose."""
    return math.cos(math.radians(place[1]))


def _flat(line: Sequence[Sequence[float]], shrink: float) -> shapely.LineString:
    return shapely.LineString([(p[0] * shrink, p[1]) for p in line])


def _off_m(flat: shapely.LineString, place: Sequence[float], shrink: float) -> float:
    return flat.distance(shapely.Point(place[0] * shrink, place[1])) * DEGREE_M


def _along(line: Sequence[Place]) -> list[float]:
    """The metres from the start to each vertex."""
    along = [0.0]
    for a, b in zip(line, line[1:], strict=False):
        along.append(along[-1] + metres_between(a, b))
    return along


def _at(line: Sequence[Place], along: list[float], metres: float) -> Place:
    """The first vertex at least `metres` along, else the last."""
    return line[min(bisect.bisect_left(along, metres), len(line) - 1)]


def _on(line: Sequence[Place], along: list[float], metres: float) -> Place:
    """The place on the line itself `metres` along."""
    i = min(bisect.bisect_left(along, metres), len(line) - 1)
    if i == 0 or along[i] <= metres:
        return line[i]
    share = (metres - along[i - 1]) / (along[i] - along[i - 1])
    (x, y), (x2, y2) = line[i - 1], line[i]
    return (x + (x2 - x) * share, y + (y2 - y) * share)


def part(line: Sequence[Place], along: list[float], from_m: float, to_m: float) -> list[Place]:
    """The line between two places on it."""
    inside = line[bisect.bisect_right(along, from_m) : bisect.bisect_left(along, to_m)]
    return [_on(line, along, from_m), *inside, _on(line, along, to_m)]


def _nearest_m(
    line: Sequence[Place], along: list[float], place: Sequence[float], after_m: float = 0.0
) -> tuple[float, float]:
    """(metres along, metres off) of the vertex past `after_m` nearest a place."""
    place = _place(place)
    return min(
        ((m, metres_between(p, place)) for p, m in zip(line, along, strict=True) if m >= after_m),
        key=lambda found: found[1],
    )
