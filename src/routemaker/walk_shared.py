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
router's own choice among the ways it searches is not changed: Valhalla 3.9.1 times a bicycle at
its own speed on every edge, so no tag a rebuild writes slows it (`core.routing._sidewalks_router`).

A rater's walker load on a shared path (`WALKER_LOADS`, below) is a cap of the same kind,
timed and ranked here with the walks, each piece at the lower of the two caps. So the search
also asks for routes off it: once its rounds are done, the router is asked again with the kept
route's loaded runs made dearer by the ride's flat speed over their caps
(`core.refine._walkers_router`), on a ride faster than a cap only, and the answer is kept by
the ranking's own real time.

The walks are told by the grounds they lie in, the same polygons the rebuild opens them by:
Valhalla's `use` alone would also slow a signed sidepath mapped as a sidewalk and a trail's
footway stretch, which are not walks (`lua/routemaker_remap.lua`, `M.priced_as_sidepath`).
"""

from __future__ import annotations

import logging
from collections.abc import Iterable
from datetime import UTC, datetime
from functools import lru_cache

from . import capitolgrounds, circleparks, mallgrounds, ridetime, zones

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


# WALKER LOAD: how many people walk a shared path at ordinary times, as a rater records it on
# the way's stress row (`"walkers"`, the rater brief's "Shared paths that are a street's
# sidewalk, and busy promenades"; the owner, 2026-12-13, of the Jones Falls Trail along
# President Street and Baltimore's Inner Harbor promenade). Walkers are not traffic stress: the
# way keeps the level its traffic gives it, and the map's colours do not move. They slow a
# rider instead, so the load is a practical speed cap, timed here as the park walks are: a fast
# ride loses much more time behind walkers than a novice, who may lose none, with no rule by
# ride type. `few` sets no cap. The rebuild writes the load to the segment table
# (`pipeline.schema.WALKERS_COLUMN`); the route's pieces read it (`core.routing.walkers_read`).
WALKER_LOADS = ("few", "steady", "crowded")
# Our defaults, not measured: about 10 mph through steady foot traffic, 6 mph (a sidewalk's,
# `sidewalks.SIDEWALK_SPEED_KMH`) where walkers fill the path.
WALKER_CAP_KMH = {"steady": 10 * 1.609344, "crowded": 6 * 1.609344}
# A sidewalk's or crosswalk's pieces are timed at a sidewalk's own 6 mph already
# (`sidewalks.duration_s`, `core.refine.sidewalk_time_s`), so a walker load never adds to them.
SIDEWALK_TIMED_USES = frozenset({"sidewalk", "pedestrian_crossing"})

# TIME OF DAY: a rater tags the load seen in the daytime; outside it walkers don't count at
# all, every load reads as few (the owner, 2026-12-13: "Pedestrian traffic tiers might also
# want to be adjusted by time of day", then "Typically on overnight hours, pedestrian traffic is
# never a concern"; school-hour levels were dropped before as too fiddly). Daytime is 09:00 to
# 21:00 on a weekday and 11:00 to 21:00 on a Saturday or Sunday, by the clock where the ride starts
# (`zones.here`). Our defaults, not measured.
DAY_START_WEEKDAY_MIN = 9 * 60
DAY_START_WEEKEND_MIN = 11 * 60
DAY_END_MIN = 21 * 60


def is_daytime(moment: datetime) -> bool:
    """Whether `moment` is in a shared path's daytime (above), read where the ride starts."""
    local = moment.astimezone(zones.here())
    minute = local.hour * 60 + local.minute
    start = DAY_START_WEEKEND_MIN if local.weekday() >= 5 else DAY_START_WEEKDAY_MIN
    return start <= minute < DAY_END_MIN


def daytime_for(when: str | None, at: datetime | None, now: datetime | None = None) -> bool:
    """Whether a plan's ride is in the daytime: at its own start where it has one (`depart_at`,
    Plan's day and time); else now, where the ride-time dial is on the moment's setting (or
    none); else by the dial alone, as the setting's own instants fall (`ridetime.INSTANTS`):
    night is outside it, and weekend, weekday rush and off-peak are in it (a rush set ahead
    has no hour; its evening is daytime, and a morning ride gives its own start)."""
    if at is not None:
        return is_daytime(at)
    now = now or datetime.now(UTC)
    if when is None or ridetime.when_at(now) == when:
        return is_daytime(now)
    return when != ridetime.NIGHT


def load_at(load: str | None, daytime: bool) -> str | None:
    """A rater's walker `load` at the ride's time: as tagged in the daytime, `few` outside it
    (no cap, nothing for the router to price)."""
    if daytime or load not in WALKER_LOADS:
        return load
    return "few"


def loads_at(loads: dict[int, str] | None, daytime: bool) -> dict[int, str] | None:
    """{piece index: load} at the ride's time (`load_at`); None stays None."""
    if loads is None or daytime:
        return loads
    return {index: load_at(load, daytime) for index, load in loads.items()}


def cap_kmh(piece, load: str | None) -> float | None:
    """The lowest practical speed cap on a traced `piece` (with `use`, `lon`, `lat`): an opened
    park walk's WALK_SHARED_KMH, its walker `load`'s WALKER_CAP_KMH, whichever is lower; None
    where neither applies. A sidewalk's walker load is left to the sidewalk's own time."""
    use = getattr(piece, "use", "")
    caps = []
    if on_opened_walk(use, getattr(piece, "lon", None), getattr(piece, "lat", None)):
        caps.append(WALK_SHARED_KMH)
    if load in WALKER_CAP_KMH and use not in SIDEWALK_TIMED_USES:
        caps.append(WALKER_CAP_KMH[load])
    return min(caps) if caps else None


def shared_s(pieces: Iterable, loads: dict[int, str] | None, flat_kmh: float) -> float:
    """The seconds a route's shared ways add to a ride planned at `flat_kmh` on the flat: each
    piece under a cap (`cap_kmh`; `loads` is {piece index: walker load}, None where none was
    read) timed at its cap less the same metres at the ride's own pace; nothing where the ride
    is no faster than the cap. On the park walks alone this is `extra_s(metres(pieces), ...)`."""
    loads = loads or {}
    total = 0.0
    for index, piece in enumerate(pieces):
        cap = cap_kmh(piece, loads.get(index))
        if cap is not None and flat_kmh > cap and piece.metres > 0:
            total += piece.metres * 3.6 * (1.0 / cap - 1.0 / flat_kmh)
    return total
