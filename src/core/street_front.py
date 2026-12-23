"""A stop or the end set on a building is reached from the street it fronts, not the alley
behind it (the owner's report of a route to a bar: "It routed me into a back alley
instead of the entrance").

A place's point usually sits in the middle of its building. Where the building's back is nearer
the alley than its front is to the street (a deep row of shops with the alley close behind), the
router matched the point to the alley alone (`routing.STOP_RADIUS_M`), and the route ended in it.
Buildings front streets and alleys run behind them, so where the point's nearest way is an
unnamed alley (`service=alley` in OSM, the live map's `map_class` `alley`; a named one such
as Blagden Alley has front doors on it) the point is not on, and a street lies within FRONT_M on
the point's other side from the alley, the router is given a point just off that street on the
point's own side instead, so the route ends on the street and still says which side the place
is on. A point on the alley itself (a garage, a back door the
rider tapped) stays where it is. The point the rider put is unchanged in the answer; only what
the router is asked moves.

Not the start (a rider leaving from where they stand), not a via point (a via is not a
building), and nothing where the router does not answer in time.

The same holds for a sidewalk (the owner's report of a route that ended on a short stretch of
sidewalk: "It's still showing sidewalks as lts4 and routing onto them for seemingly no reason"). A
place's point, or a tap by the curb, is often nearest the sidewalk in front of the building. A
sidewalk with no bicycle grant, tagged as one (the router's "sidewalk") or not, is ridden only as a
last resort (LTS 4, `routemaker.sidewalks.LAST_RESORT_RULE`), so where a stop's, the end's, the
start's or a via point's nearest way is one and a street is within FRONT_M, the router is given a
point on that street's own line (`kerb_point`): the route arrives, passes or leaves on the street,
and the rider walks the last few steps. A sidewalk the map prices as a link (no road beside it, a
cut-through), or one drawn as the only link between two trails (`trail_link`), keeps the point.

A bike way comes before the street (the owner, 2026-12-14: "We should prefer the bike
infrastructure, but there needs to be a mechanism to force a point"): where a cycle track, a
trail, a pedestrian street or a footway that is not itself a last resort, nor at LTS 4 or more on
the live map (a sidewalk an override rated 4 is no bike way), is within FRONT_M of
such a point, the router is given a point on that way's line instead, the nearest of them, at
any distance up to FRONT_M, before any street (an end at Union Market by an untagged sidewalk 17
m off ends on Neal Place NE, a pedestrian street 29 m off, at LTS 1). The street is the fallback,
as before.

A via point is moved so too (the owner, 2026-12-14, in place of his 2026-11-27 rule that a via
rides exactly the way it sits on, sidewalk included: "Exact spot to pin, given that there's now an
override"). A via on a road, or on a bike way, stays on it (`routing.VIA_RADIUS_M`): only a
last-resort sidewalk moves it.

The mechanism to force a point is the request's `exact_points` (the connector's `exact_points`;
Plan's "Exact spot" box on a point's row): a point named there is asked exactly where the rider put
it, with no move to a street front, a kerb or a bike way. A point inside a closed site still goes to
its gate (`routing.move_restricted_points`), which the router could not reach otherwise.
"""

from __future__ import annotations

import logging
import math

from django.conf import settings

from pipeline.schema import validate_schema_name
from routemaker import sidewalks

logger = logging.getLogger(__name__)

# A street this far from the point (metres) still fronts the building the point is in: DC row
# lots run about 30 m deep between street and alley, and a deep shop more. Our default,
# unmeasured.
FRONT_M = 45.0
# A point this close to its alley (metres) is on the alley, and stays there: a tap on it, a
# garage or a back door. Our default, unmeasured.
ON_ALLEY_M = 6.0
# How far off the street's line the point the router is given sits, toward the rider's point
# (metres): past Valhalla's `street_side_tolerance` (5 m by default), so the destination keeps a
# side of the street, and near enough that the street is matched (`routing.STOP_RADIUS_M`).
SIDE_M = 6.0
# How long the one `/locate` for all the points may take (seconds), and never more than a quarter
# of what the plan has left. The route is planned as asked where it does not answer by then. Our
# default.
LOCATE_TIMEOUT_S = 2.0

# The router's uses (`/locate`, verbose) of a street a building fronts: a road, or a named
# path, a pedestrian street or a cycle track (a shop on a pedestrian mall). Never a sidewalk,
# which is beside the street, nor a service road, driveway or parking aisle.
STREET_USES = frozenset({"road", "living_street", "bike_road"})
PATH_USES = frozenset({"footway", "pedestrian", "path", "cycleway"})
# The router's use of a way tagged highway=footway with footway=sidewalk. Read with the paths, so a
# point by a tagged sidewalk ridden as a last resort moves as one by an untagged sidewalk does
# (v0.41.0 review); never a bike way a point goes to.
SIDEWALK_USES = frozenset({"sidewalk"})
# A path at this live tier or above is never a bike way a point goes to: a sidewalk an override
# rated (its adjustment keeps it out of the last-resort read), or any other busy way. LTS 4.
BUSY_TIER = 4
# An alley is told by its way's `map_class` on the live map (`routemaker.facility.map_class`), not
# by the router's use: the graph takes `service=alley` off OSM's alleys and puts it on every Avoid
# road for its entry charge (lua/routemaker_remap.lua, `M.AVOID_SERVICE`), so the router's
# "alley" is an Avoid road and a real alley reads as a service road (found 2026-12-09).
ALLEY_CLASS = "alley"
# A sidewalk ridden only as a last resort is told by its way's rule on the live map, where no
# adjustment rated it otherwise (as `core.stress_tiles.sidewalk_rule` tells it).
LAST_RESORT_RULE = sidewalks.LAST_RESORT_RULE


def _way(edge: dict) -> int | None:
    way = (edge.get("edge_info") or {}).get("way_id")
    return way if isinstance(way, int) else None


def _use(edge: dict) -> str:
    edge_ = edge.get("edge") or {}
    return str(edge_.get("use") or (edge_.get("classification") or {}).get("use") or "")


def _named(edge: dict) -> bool:
    names = (edge.get("edge_info") or {}).get("names") or []
    return any(isinstance(n, str) and n.strip() for n in names)


def _fronts(edge: dict) -> bool:
    use = _use(edge)
    return use in STREET_USES or (use in PATH_USES and _named(edge))


def _distance(edge: dict) -> float:
    try:
        return float(edge.get("distance"))
    except (TypeError, ValueError):
        return math.inf


def _offset(lon: float, lat: float, edge: dict) -> tuple[float, float] | None:
    """Metres east and north from (lon, lat) to where `edge` is nearest it, on a local flat
    plane; None where the edge says no point."""
    try:
        e_lon, e_lat = float(edge["correlated_lon"]), float(edge["correlated_lat"])
    except (KeyError, TypeError, ValueError):
        return None
    k = math.cos(math.radians(lat))
    return (e_lon - lon) * 111_320.0 * k, (e_lat - lat) * 111_320.0


def nearest_edge(edges: list[dict]) -> dict | None:
    """The nearest of a point's `/locate` edges, or None."""
    edges = [e for e in edges if isinstance(e, dict) and math.isfinite(_distance(e))]
    return min(edges, key=_distance) if edges else None


def front_point(
    lon: float, lat: float, edges: list[dict], alleys: frozenset[int] | set[int] = frozenset()
) -> list[float] | None:
    """Where the router is asked to end for a point at (lon, lat) whose `/locate` edges (within
    FRONT_M) are `edges`: SIDE_M off the nearest street the building fronts, toward the point.
    `alleys` are the OSM ways among them the live map holds as alleys (`alley_ways`). None where
    the point stays: its nearest way is not an alley, it is on the alley, or no street is near
    enough."""
    edges = [e for e in edges if isinstance(e, dict) and math.isfinite(_distance(e))]
    nearest = nearest_edge(edges)
    if nearest is None:
        return None
    if _way(nearest) not in alleys or _named(nearest) or _distance(nearest) <= ON_ALLEY_M:
        return None
    alley = _offset(lon, lat, nearest)
    if alley is None:
        return None
    # The street the building fronts is on the far side of the point from its alley: a street
    # beyond the alley is the next block's.
    fronts = [
        e
        for e in edges
        if _fronts(e)
        and _distance(e) <= FRONT_M
        and (off := _offset(lon, lat, e)) is not None
        and off[0] * alley[0] + off[1] * alley[1] < 0
    ]
    if not fronts:
        return None
    street = min(fronts, key=_distance)
    s_lon, s_lat = float(street["correlated_lon"]), float(street["correlated_lat"])
    dx, dy = _offset(lon, lat, street)
    dx, dy = -dx, -dy
    gap = math.hypot(dx, dy)
    if gap <= SIDE_M:
        return None
    share = SIDE_M / gap
    return [round(s_lon + (lon - s_lon) * share, 7), round(s_lat + (lat - s_lat) * share, 7)]


def kerb_point(
    lon: float,
    lat: float,
    edges: list[dict],
    last_resort: frozenset[int] | set[int] = frozenset(),
    busy: frozenset[int] | set[int] = frozenset(),
) -> list[float] | None:
    """Where the router is asked to start, pass or end for a point at (lon, lat) whose `/locate`
    edges are `edges`, when its nearest way is a sidewalk ridden only as a last resort
    (`last_resort`, `last_resort_ways`, which must hold every path way among `edges` that is one):
    on the line of the nearest bike way within FRONT_M that is not a last resort itself nor `busy`
    (at BUSY_TIER or above on the live map: a sidewalk an override rated 4, say), such as a cycle
    track, a trail, a pedestrian street or a footway the map rides otherwise, else of the nearest
    street within FRONT_M, either side (a sidewalk runs beside its street). On the line itself,
    because the router still takes the sidewalk for a point a few metres off the street toward it
    (tried on real tiles, E St NE 2026-12-10), and a point beside a bike way toward the sidewalk
    would be matched to the sidewalk the same way. None where the point stays."""
    edges = [e for e in edges if isinstance(e, dict) and math.isfinite(_distance(e))]
    nearest = nearest_edge(edges)
    if nearest is None or _way(nearest) not in last_resort:
        return None
    near = [e for e in edges if _distance(e) <= FRONT_M and _offset(lon, lat, e) is not None]
    # A way whose id the router does not give cannot be told from a last-resort sidewalk.
    bike_ways = [
        e
        for e in near
        if _use(e) in PATH_USES
        and (way := _way(e)) is not None
        and way not in last_resort
        and way not in busy
    ]
    streets = [e for e in near if _use(e) in STREET_USES]
    # Never a bike way beyond a street, across it from the point: reaching it would cross the
    # road (a busy one, as often as not) to start or end the ride.
    bike_ways = [e for e in bike_ways if not any(_beyond(lon, lat, e, st) for st in streets)]
    if bike_ways:
        to = min(bike_ways, key=_distance)
    elif streets:
        to = min(streets, key=_distance)
    else:
        return None
    return [round(float(to["correlated_lon"]), 7), round(float(to["correlated_lat"]), 7)]


def _beyond(lon: float, lat: float, far: dict, street: dict) -> bool:
    """Whether `far` lies across `street` from the point: its nearest spot, seen from the point,
    is at least as far along the line to the street as the street is."""
    f, s = _offset(lon, lat, far), _offset(lon, lat, street)
    if f is None or s is None:
        return False
    gap = math.hypot(*s)
    if gap <= 0:
        return False
    return (f[0] * s[0] + f[1] * s[1]) / gap >= gap


def destinations(count: int, vias, loop: bool = False) -> list[int]:
    """The indices of `count` points that are destinations: the stops and the end, not the start
    nor a via point. On a loop the last point asked is a turnaround the route rides on through,
    a via point there too where the rider made it one."""
    vias = set(vias or ())
    return [i for i in range(1, count) if not ((loop or i < count - 1) and i in vias)]


def alley_ways(ways: list[int]) -> frozenset[int]:
    """Which of `ways` (OSM way ids) the live map holds as alleys (`map_class`), read under the
    plan's own statement timeout, never more than LOCATE_TIMEOUT_S (`routing.plan_cursor`)."""
    from .routing import plan_cursor

    if not ways:
        return frozenset()
    schema = validate_schema_name(settings.SEGMENT_SCHEMA_LIVE)
    with plan_cursor(LOCATE_TIMEOUT_S) as cursor:
        cursor.execute(
            f"SELECT DISTINCT osm_way_id FROM {schema}.segment "
            "WHERE osm_way_id = ANY(%s::bigint[]) AND map_class = %s",
            [list(ways), ALLEY_CLASS],
        )
        return frozenset(int(row[0]) for row in cursor.fetchall())


def path_ways(ways: list[int]) -> tuple[frozenset[int], frozenset[int]]:
    """Of `ways`, in one read as `alley_ways` is: those the live map rides only as a last resort
    (LAST_RESORT_RULE, no adjustment), leaving out a run drawn as the only link between two trails
    (`trail_link`, read through the row so a table built before that column still answers); and
    those with a piece at BUSY_TIER or above."""
    from .routing import plan_cursor

    if not ways:
        return frozenset(), frozenset()
    schema = validate_schema_name(settings.SEGMENT_SCHEMA_LIVE)
    with plan_cursor(LOCATE_TIMEOUT_S) as cursor:
        cursor.execute(
            "SELECT osm_way_id,"
            " bool_or(stress_rule = %s AND stress_adjustment_id IS NULL"
            " AND NOT COALESCE((to_jsonb(segment) ->> 'trail_link')::boolean, false)),"
            " max(stress_tier) >= %s"
            f" FROM {schema}.segment WHERE osm_way_id = ANY(%s::bigint[]) GROUP BY osm_way_id",
            [LAST_RESORT_RULE, BUSY_TIER, list(ways)],
        )
        rows = cursor.fetchall()
    last_resort = frozenset(int(way) for way, last, _ in rows if last)
    return last_resort, frozenset(int(way) for way, _, busy in rows if busy)


def last_resort_ways(ways: list[int]) -> frozenset[int]:
    """Which of `ways` the live map rides only as a last resort (`path_ways`)."""
    return path_ways(ways)[0]


def _locate(points: list[list[float]]) -> list[list[dict]]:
    """The router's edges within FRONT_M of each point, in one `/locate` (bicycle costing, so
    only ways a bicycle may use), in order."""
    from . import routing

    payload = {
        "locations": [{"lon": p[0], "lat": p[1], "radius": FRONT_M} for p in points],
        "costing": "bicycle",
        "verbose": True,
    }
    url = f"{settings.VALHALLA_UPSTREAMS['standard'].rstrip('/')}/locate"
    ends = routing._plan_ends.get()
    timeout = LOCATE_TIMEOUT_S
    if ends is not None:
        timeout = min(timeout, (ends - routing.clock()) / 4)
    if timeout <= 0.05:
        return [[] for _ in points]
    answer = routing._transport(url, payload, timeout)
    if not isinstance(answer, list):
        return [[] for _ in points]
    out = []
    for k in range(len(points)):
        item = answer[k] if k < len(answer) and isinstance(answer[k], dict) else {}
        out.append([e for e in item.get("edges") or [] if isinstance(e, dict)])
    return out


def to_street_fronts(
    points: list[list[float]],
    indices: list[int],
    kerb_only: list[int] | tuple[int, ...] = (),
    exact: list[int] | tuple[int, ...] = (),
) -> tuple[list[list[float]], list[int]]:
    """`points` with each of `indices` whose nearest way is an alley moved to the street its
    building fronts (`front_point`), or whose nearest way is a last-resort sidewalk moved to the
    bike way or the street beside it (`kerb_point`); each of `kerb_only` (the start and the via
    points) for the sidewalk alone. Never one of `exact`, the points the rider asked for exactly
    as put. The indices moved, or that would be but for `exact` (Plan's Exact spot box shows on
    those rows, so a pin can be taken off), in order. `points` as given where the router does not
    answer."""
    from . import routing

    kept = set(exact or ())
    alley_asked = {i for i in indices if 0 <= i < len(points)}
    asked = sorted(alley_asked | {i for i in kerb_only if 0 <= i < len(points)})
    if not asked:
        return points, []
    try:
        found = _locate([points[i] for i in asked])
        nearest = [nearest_edge(edges) for edges in found]
        ways = sorted({w for e in nearest if e is not None and (w := _way(e)) is not None})
        alleys = alley_ways(ways) if alley_asked else frozenset()
    except routing.PlanCancelled:
        raise
    except Exception as error:  # noqa: BLE001 - the route is planned to the points as asked
        logger.warning("the street fronts of the stops could not be read", exc_info=True)
        # A refusal is the router's answer for these points, and would come again.
        if not isinstance(error, routing.RouterRefused):
            routing._skipped_for_time()
        return points, []
    # Every path way within reach, not the nearest alone: a bike way the point may go to is told
    # from a last-resort sidewalk by the same one read.
    # A tagged sidewalk too (the router's "sidewalk"), so one ridden as a last resort moves a point.
    path_uses = PATH_USES | SIDEWALK_USES
    paths = sorted(
        {w for edges in found for e in edges if _use(e) in path_uses and (w := _way(e)) is not None}
    )
    try:
        last_resort, busy = path_ways(paths)
    except routing.PlanCancelled:
        raise
    except Exception:  # noqa: BLE001 - the alley moves stand; no sidewalk point moves
        logger.warning("the last-resort sidewalks by the stops could not be read", exc_info=True)
        routing._skipped_for_time()
        last_resort, busy = frozenset(), frozenset()
    out = [list(p) for p in points]
    moved = []
    for i, edges in zip(asked, found, strict=True):
        lon, lat = points[i][0], points[i][1]
        front = front_point(lon, lat, edges, alleys) if i in alley_asked else None
        if front is None:
            front = kerb_point(lon, lat, edges, last_resort, busy)
        if front is not None:
            if i not in kept:
                out[i] = [*front, *points[i][2:]]
            moved.append(i)
    return out, moved
