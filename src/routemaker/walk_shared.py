"""Park walks opened to bicycles by rule, ridden at a pace that fits the people on foot.

The walks of the Capitol grounds, the Washington Monument grounds and Constitution Gardens,
and DC's circle parks are footways the rebuild opens to bicycles (`routemaker.capitolgrounds`,
`routemaker.mallgrounds`, `routemaker.circleparks`; the owner: "a very good place to ride").
The router times a rider on one at the ride type's full pace, as on a trail, with no signals:
so a Fast ride (11.2 mph) or a Road Bike (15.5 mph) crossed the Capitol grounds in 17 pieces
of walk and the Mall's walks after them, timed quicker than the cycletrack beside them (the
route-fitness review of 2026-12-10, finding 5). A walk shared with people on foot is ridden
slower than that.

At plan time, with no rebuild: a traced piece on a footway, pedestrian way or path
(`WALK_USES`, never a cycleway) inside one of those grounds is timed at no more than
WALK_SHARED_KMH. The seconds that adds to the router's flat pace are added to the time shown
and counted when routes are ranked (`core.refine.analyse`), on every ride type; a ride type
no faster than the cap (Riding with kids, a classic share bike, Mass Ride) is unchanged. The
router's own choice among the ways it searches is not changed: that needs the walks' speed in
the graph, a rebuild.

The walks are told by the grounds they lie in, the same polygons the rebuild opens them by:
Valhalla's `use` alone would also slow a signed sidepath mapped as a sidewalk and a trail's
footway stretch, which are not walks (`lua/routemaker_remap.lua`, `M.priced_as_sidepath`).
"""

from __future__ import annotations

import logging
from collections.abc import Iterable
from functools import lru_cache

from . import capitolgrounds, circleparks, mallgrounds

log = logging.getLogger(__name__)

# The pace a rider keeps on a park walk shared with people on foot: about 8 mph. Our default,
# not measured (the review's figure; a jogger's pace, twice a walker's and a half more).
WALK_SHARED_KMH = 13.0
# Valhalla's uses of the ways the grounds' rules open (`circleparks.OPENED_HIGHWAY`: footway,
# path and pedestrian); a cycleway through the grounds is a bikeway, not a walk.
WALK_USES = frozenset({"footway", "pedestrian", "path"})


def on_opened_walk(use: str, lon: float | None, lat: float | None) -> bool:
    """Whether a traced piece of Valhalla use `use` at (`lon`, `lat`) is a park walk the
    rules open: a walk's use, inside the Capitol grounds, the Mall's grounds (their walk-only
    places left out, as the rule leaves them closed) or a circle park."""
    if use not in WALK_USES or lon is None or lat is None:
        return False
    point = (lon, lat)
    return any(module.contains(point, areas) for module, areas in _grounds())


@lru_cache(maxsize=1)
def _grounds() -> tuple:
    """Each grounds module with its polygons, read once. The files are fixtures the api image
    copies (docker/api.Dockerfile); where one cannot be read, that grounds' walks keep the
    router's own pace and the plan goes on (logged once), rather than every plan failing."""
    found = []
    for module in (capitolgrounds, mallgrounds, circleparks):
        try:
            found.append((module, module.polygons()))
        except OSError as error:
            log.warning(
                "walk_shared: %s polygons unreadable, its walks keep full pace: %s",
                module.__name__,
                error,
            )
    return tuple(found)


def metres(pieces: Iterable) -> float:
    """The metres of `pieces` (each with `use`, `lon`, `lat` and `metres`) on opened walks."""
    return sum(
        piece.metres
        for piece in pieces
        if on_opened_walk(
            getattr(piece, "use", ""), getattr(piece, "lon", None), getattr(piece, "lat", None)
        )
    )


def extra_s(walk_m: float, flat_kmh: float) -> float:
    """The seconds `walk_m` metres of opened walk add to a ride planned at `flat_kmh` on the
    flat: the walk at WALK_SHARED_KMH less the same metres at the ride's own pace; nothing
    for a ride no faster than the cap."""
    if walk_m <= 0 or flat_kmh <= WALK_SHARED_KMH:
        return 0.0
    return walk_m * 3.6 * (1.0 / WALK_SHARED_KMH - 1.0 / flat_kmh)
