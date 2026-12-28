"""The average wait for a gap at a crossing with no signal, an input for the junction raters.

Furth et al. 2026, "Intersections as Barriers to Low-Stress Cycling" (xLTS), Adams' delay with
Poisson arrivals: a rider needing a gap of T seconds in q cars a second waits on average
(e^(qT) - 1 - qT) / q. A divided road is two crossings with a wait at the median
(docs/stress/intersections.md): each carriageway carries half the road's count. The raters weigh
it; they still set `delay_s` themselves (docs/stress/briefs/JUNCTION-BRIEF-LEAN.md).

Items are the raters' input as the 2026-11-14 export writes it (`legs`, each with its `arms`, or
a bare arm); lanes and count are read under its names or the Florida run's, in
`core.junction_rated_facts.ARM_KEYS` order, and parsed as its `_number` does (that module needs
Django, which the re-rate script runs without).
"""

from __future__ import annotations

import math
from collections.abc import Mapping

# Furth et al. 2026: the peak hour carries 8.3% of the day's traffic; Table 3, "most adults"
# (LTS 2): crossing at 11 ft/s, 3.4 s to start, 1.0 s post-encroachment.
PEAK_SHARE = 0.083
CROSS_FT_S = 11.0
START_S = 3.4
POST_ENCROACH_S = 1.0
# Our defaults, unmeasured: a lane's width; time to stop, look and start again; the most a wait
# is given as.
LANE_FT = 11.0
STOP_START_S = 3.0
CAP_S = 600.0

# As core.junction_rated_facts.ARM_KEYS: the first key an arm has wins, even if null (a count may
# be a {"min", "max"} range).
LANES = ("through_lanes_each_way", "lanes_each_way", "lanes")
COUNT = ("count_per_day", "aadt", "count", "traffic")
CAR_CLASSES = {"motorway", "trunk", "primary", "secondary", "tertiary", "unclassified"}
CAR_CLASSES |= {"residential", "living_street"} | {f"{c}_link" for c in CAR_CLASSES}


def _stage_s(count_per_day: float, lanes: int) -> float:
    q = count_per_day * PEAK_SHARE / 3600
    qt = q * (lanes * LANE_FT / CROSS_FT_S + START_S + POST_ENCROACH_S)
    return math.inf if qt > 50 else (math.exp(qt) - 1 - qt) / q  # e^qt overflows soon after


def gap_wait_s(count_per_day: float | None, lanes: int | tuple[int, int]) -> float | None:
    """Average seconds waiting for gaps, a few seconds to stop and start included, crossing a road
    that carries `count_per_day` cars both ways together: `lanes` through lanes in one go, or a
    divided road's two carriageways' lanes, each carrying half the count. None with no count."""
    if not count_per_day or count_per_day <= 0:
        return None
    stages = lanes if isinstance(lanes, tuple) else (lanes,)
    share = count_per_day / len(stages)
    return min(CAP_S, sum(_stage_s(share, n) for n in stages) + STOP_START_S)


def _number(value: object) -> float | None:
    """A number as the runs write it: 12000, "12,000", "12000 (est)" or a {"min", "max"} range
    (its middle); None for anything else."""
    if isinstance(value, dict):
        low, high = _number(value.get("min")), _number(value.get("max"))
        return None if low is None or high is None else (low + high) / 2
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, str):
        value = value.strip().split(" ")[0].replace(",", "")
    try:
        number = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _fact(arm: dict, keys: tuple[str, ...]) -> float | None:
    value = next((arm[k] for k in keys if k in arm), None)
    return _number(value) or None


def _arms(leg: object) -> list[dict]:
    """A leg's arms, as junction_rerate_items.refresh reads them: its `arms`, or the leg itself as
    one bare arm; anything not an object is skipped."""
    arms = leg["arms"] if isinstance(leg, dict) and "arms" in leg else [leg]
    return [a for a in arms or [] if isinstance(a, dict)]


def is_flashing(tags: Mapping | None) -> bool:
    """A light that only flashes (OSM's `traffic_signals=blinker`): it gives no one a green, so
    it is a beacon, not a signal, whatever `highway` or `crossing` beside it says."""
    return (tags or {}).get("traffic_signals") == "blinker"


def _is_signal(tags: dict | None) -> bool:
    tags = tags or {}
    if tags.get("stop") == "all":
        return True
    lit = "traffic_signals" in (tags.get("highway"), tags.get("crossing"))
    return lit and not is_flashing(tags)


def _stopped(item: dict, arms: list[dict]) -> bool:
    """A signal, or an all-way stop (tagged on the node, or a stop on every car approach): the
    crossed road's traffic stops, so no gap is needed."""
    control = item.get("control") or {}
    tags = [*(control.get("node_tags") or {}).values(), *(a.get("approach_tags") for a in arms)]
    if control.get("traffic_signals") or any(map(_is_signal, tags)):
        return True
    cars = [a for a in arms if a.get("class") in CAR_CLASSES and a.get("direction") != "out"]
    return bool(cars) and all((a.get("approach_tags") or {}).get("highway") == "stop" for a in cars)


def _leg_lanes(arms: list[dict]) -> int | tuple[int, int]:
    """What crossing one leg means: its in and out one-way carriageways' lanes (a divided road),
    else its two-way arms' lanes each way twice, else a one-way's lanes; a lane where none is
    read."""
    lanes = {"in": 0, "out": 0, "both": 0}
    for arm in arms:
        way = arm.get("direction") if arm.get("oneway") else "both"
        lanes[way] = max(lanes.get(way, 0), int(_fact(arm, LANES) or 1))
    if lanes["in"] and lanes["out"]:
        return lanes["in"], lanes["out"]
    return 2 * lanes["both"] or lanes["in"] or lanes["out"]


def item_gap_wait_s(item: dict) -> int | None:
    """`gap_wait_s` for a rater item: crossing its busiest road (by count) at its widest leg,
    where nothing stops that road's traffic; None at a signal or all-way stop, or with no count."""
    legs = [leg for leg in item.get("legs") or [] if isinstance(leg, dict)]
    if _stopped(item, [arm for leg in legs for arm in _arms(leg)]):
        return None
    roads: dict[str | None, list[list[dict]]] = {}
    for leg in legs:
        if arms := _arms(leg):
            roads.setdefault(leg.get("leg"), []).append(arms)
    if len(roads) < 2:
        return None  # nothing to cross from

    def count(road: list[list[dict]]) -> float:
        return max((_fact(a, COUNT) or 0 for arms in road for a in arms), default=0)

    busiest = max(roads.values(), key=count)
    waits = [gap_wait_s(count(busiest), _leg_lanes(arms)) for arms in busiest]
    return None if waits[0] is None else round(max(waits))
