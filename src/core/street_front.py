"""A stop or the end set on a building is reached from the street it fronts, not the alley
behind it (Stephen, 2026-12-03, a Go ride to a bar on 18th Street NW in Adams Morgan: "It routed
me into a back alley instead of the entrance").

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

Not the start (a rider leaving from where they stand), not a via point (which rides exactly the
way it sits on, #1460), and nothing where the router does not answer in time.
"""

from __future__ import annotations

import logging
import math

from django.conf import settings

from pipeline.schema import validate_schema_name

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
# An alley is told by its way's `map_class` on the live map (`routemaker.facility.map_class`), not
# by the router's use: the graph takes `service=alley` off OSM's alleys and puts it on every Avoid
# road for its entry charge (lua/routemaker_remap.lua, `M.AVOID_SERVICE`), so the router's
# "alley" is an Avoid road and a real alley reads as a service road (found 2026-12-09).
ALLEY_CLASS = "alley"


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
    points: list[list[float]], indices: list[int]
) -> tuple[list[list[float]], list[int]]:
    """`points` with each of `indices` whose nearest way is an alley moved to the street its
    building fronts (`front_point`), and the indices moved. `points` as given where the router
    does not answer."""
    from . import routing

    asked = [i for i in indices if 0 <= i < len(points)]
    if not asked:
        return points, []
    try:
        found = _locate([points[i] for i in asked])
        nearest = [nearest_edge(edges) for edges in found]
        alleys = alley_ways(
            sorted({w for e in nearest if e is not None and (w := _way(e)) is not None})
        )
    except routing.PlanCancelled:
        raise
    except Exception:  # noqa: BLE001 - the route is planned to the points as asked
        logger.warning("the street fronts of the stops could not be read", exc_info=True)
        return points, []
    out = [list(p) for p in points]
    moved = []
    for i, edges in zip(asked, found, strict=True):
        front = front_point(points[i][0], points[i][1], edges, alleys)
        if front is not None:
            out[i] = [*front, *points[i][2:]]
            moved.append(i)
    return out, moved
