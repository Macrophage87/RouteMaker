"""The average wait for a gap at a crossing with no signal, an input for the junction raters.

Furth et al. 2026, "Intersections as Barriers to Low-Stress Cycling" (xLTS), Adams' delay with
Poisson arrivals: a rider needing a gap of T seconds in q cars a second waits on average
(e^(qT) - 1 - qT) / q. The raters weigh it; they still set `delay_s` themselves
(docs/stress/briefs/JUNCTION-BRIEF-LEAN.md).
"""

from __future__ import annotations

import math

# Furth et al. 2026: the peak hour carries 8.3% of the day's traffic; Table 3, "most adults"
# (LTS 2): crossing at 11 ft/s, 3.4 s to start, 1.0 s post-encroachment.
PEAK_SHARE = 0.083
CROSS_FT_S = 11.0
START_S = 3.4
POST_ENCROACH_S = 1.0
# Our defaults, unmeasured: a lane's width where none is known; time to stop, look and start
# again; the most a wait is given as.
LANE_FT = 11.0
STOP_START_S = 3.0
CAP_S = 600.0

# The names the runs give an arm's facts (as core.junction_rated_facts.ARM_KEYS, which needs
# Django): through lanes (a two-way road's busier direction, a one-way's all) and daily count.
LANE_KEYS = ("through_lanes_each_way", "lanes_each_way", "lanes")
COUNT_KEYS = ("count_per_day", "aadt", "count", "traffic")


def gap_wait_s(count_per_day: float | None, lanes: int, width_ft: float | None = None):
    """Average seconds waiting for a gap across `lanes` through lanes carrying `count_per_day`
    cars both ways together, a few seconds to stop and start included; None with no count."""
    if not count_per_day or count_per_day <= 0:
        return None
    q = count_per_day * PEAK_SHARE / 3600
    needed = (width_ft or lanes * LANE_FT) / CROSS_FT_S + START_S + POST_ENCROACH_S
    qt = q * needed
    if qt > 50:  # far past the cap; e^qt would overflow soon after
        return CAP_S
    return min(CAP_S, (math.exp(qt) - 1 - qt) / q + STOP_START_S)


def _first(arm: dict, keys):
    for key in keys:
        if key in arm:
            return arm[key]
    return None


def _number(value) -> float | None:
    if isinstance(value, dict):  # a range: its middle
        low, high = _number(value.get("min")), _number(value.get("max"))
        return None if low is None or high is None else (low + high) / 2
    if isinstance(value, bool) or value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _signal(tags) -> bool:
    return isinstance(tags, dict) and (
        tags.get("highway") == "traffic_signals"
        or tags.get("crossing") == "traffic_signals"
        or tags.get("stop") == "all"
    )


def _stopped(item: dict) -> bool:
    """A signal, or an all-way stop: the crossed road's traffic stops, so no gap is needed."""
    control = item.get("control")
    if isinstance(control, dict):
        if control.get("traffic_signals"):
            return True
        if any(_signal(t) for t in (control.get("node_tags") or {}).values()):
            return True
    elif control == "signal":
        return True
    if item.get("control_tagged") == "signal":
        return True
    return any(_signal(arm.get("approach_tags")) for _, arm in _arms(item))


def _arms(item: dict):
    for number, leg in enumerate(item.get("legs") or []):
        if not isinstance(leg, dict):
            continue
        for arm in leg.get("arms") if "arms" in leg else [leg]:
            if isinstance(arm, dict):
                yield number, arm


def _road(leg: dict, arm: dict):
    return leg.get("leg") or arm.get("name") or arm.get("ref") or arm.get("osm_way")


def _lanes_crossed(arms: list[dict]) -> int:
    """Through lanes across one leg: a two-way arm's lanes each way twice; one-way arms (a
    one-way street, or a divided road's carriageways, one each way) added up. A lane each way
    where none is read."""
    two_way, one_way = 0, {}
    for arm in arms:
        lanes = int(_number(_first(arm, LANE_KEYS)) or 0)
        way = arm.get("direction")
        if arm.get("oneway") is True or way in ("in", "out"):
            key = way if way in ("in", "out") else arm.get("osm_way")
            one_way[key] = max(one_way.get(key, 0), lanes or 1)
        else:
            two_way = max(two_way, 2 * (lanes or 1))
    return max(two_way, sum(one_way.values()))


def item_gap_wait_s(item: dict) -> int | None:
    """`gap_wait_s` for a rater item: crossing its busiest road with a count from the other legs,
    where nothing stops that road's traffic; None at a signal or all-way stop, or with no count."""
    if _stopped(item):
        return None
    legs = item.get("legs") or []
    roads: dict = {}  # road -> (busiest count, {leg number: arms})
    for number, arm in _arms(item):
        road = _road(legs[number], arm)
        count, by_leg = roads.get(road, (0.0, {}))
        by_leg.setdefault(number, []).append(arm)
        roads[road] = (max(count, _number(_first(arm, COUNT_KEYS)) or 0.0), by_leg)
    if len(roads) < 2:
        return None  # nothing to cross from
    count, by_leg = max(roads.values(), key=lambda r: r[0])
    lanes = max(_lanes_crossed(arms) for arms in by_leg.values())
    wait = gap_wait_s(count, lanes)
    return None if wait is None else round(wait)
