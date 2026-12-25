"""Turn-by-turn on foot (Stephen, 2026-11-02: "turn by turn directions for walking"): a
walk's turns from the router's own maneuvers on Valhalla's pedestrian costing, each as its
movement, the street it turns onto and where. A way with no name is said by what it is
("path", "sidewalk", `_way_word`), None where that is not known.

The app says them in the rider's language with the words it says a ride's turns with
(frontend/src/lib/walkCues.ts, navigate.ts turnWords), so the API sends no sentences here.

A walk crossing a road at a crosswalk turns onto it and off it a few yards apart; those
unnamed jogs are not said (`JOG_M`): a turn with no street name is kept only where the walk
then goes on that way at least that far."""

from __future__ import annotations

import contextvars
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from itertools import pairwise

from routemaker import describe
from routemaker.geo import Point, haversine

from . import walk_pricing

# Valhalla's maneuver types that turn (valhalla/odin/maneuver.h): the movement each is said as.
MOVEMENTS = {
    9: "bear_right",  # slight right
    10: "right",
    11: "right",  # sharp right
    12: "uturn",  # U-turn right
    13: "uturn",  # U-turn left
    14: "left",  # sharp left
    15: "left",
    16: "bear_left",  # slight left
}
# An unnamed turn followed by less than this on that way is a crosswalk's jog, not said.
JOG_M = 30.0
# The most turns a walk carries: a walk is short (a station or a dock away).
MAX_TURNS = 40


# Avoid stairs (Stephen, 2026-11-02: "Add the option to avoid stairs for walking"): a walk
# onto a flight of steps costs this many seconds more (Valhalla's pedestrian `step_penalty`,
# 30 s by default), so a step-free way is taken wherever one is anywhere near; where there
# is none (a station's only entrance up a stair), the steps are still walked.
STEP_FREE_PENALTY_S = 1800
_avoid_stairs: contextvars.ContextVar[bool] = contextvars.ContextVar(
    "walk_turns_avoid_stairs", default=False
)


@contextmanager
def stairs_avoided(on: bool) -> Iterator[None]:
    """Within the block, the plan's walks avoid stairs where `on` (the rider's Avoid stairs)."""
    token = _avoid_stairs.set(bool(on))
    try:
        yield
    finally:
        _avoid_stairs.reset(token)


def avoiding_stairs() -> bool:
    return _avoid_stairs.get()


def step_free(pedestrian: dict) -> dict:
    """Valhalla pedestrian costing options that keep off stairs where a step-free way is near."""
    return {**pedestrian, "step_penalty": STEP_FREE_PENALTY_S}


def directions(payload: dict) -> dict:
    """The pedestrian request `payload` asking for the maneuvers too (no narrative) and the
    router's other ways (`walk_pricing.ALTERNATES`, for `walked`), kept off stairs where the
    rider asked (`stairs_avoided`)."""
    out = {**payload, "directions_type": "maneuvers", "alternates": walk_pricing.ALTERNATES}
    if walk_pricing.ice_weight() > 0:
        # A plan for ice: each way's elevation, for its steep descents (`walk_pricing.with_ice`).
        out["elevation_interval"] = walk_pricing.ELEVATION_INTERVAL_M
    if avoiding_stairs():
        options = dict(out.get("costing_options") or {})
        options["pedestrian"] = step_free(options.get("pedestrian") or {})
        out["costing_options"] = options
    return out


def walked(answer: dict, ask: walk_pricing.Ask, payload: dict) -> tuple[dict, list[dict]] | None:
    """The walk taken of the router's `answer` to a `directions` request (`walk_pricing.choose`:
    its crossings and the roads it walks without a sidewalk priced) and the crossings it says
    (`walk_pricing.crossing_turns`, for `turns_of`); None where the answer has no leg. `ask`
    asks the router (`walk_pricing.Ask`); `payload` is the request answered, whose costing
    options its traces walk by."""
    chosen = walk_pricing.choose(answer, ask, payload.get("costing_options"))
    if chosen is None:
        return None
    return chosen.leg, walk_pricing.crossing_turns(chosen.crossings, ask)


def turns_of(
    leg: dict, shape, crossings: Sequence[dict] = (), max_turns: int = MAX_TURNS
) -> list[dict]:
    """A routed walk's turns: [{"movement", "street", "point": [lon, lat]}], in order. `leg`
    is the router's leg (its `maneuvers`, lengths in kilometres) and `shape` its decoded line.
    `crossings` are the crossings it says (`walk_pricing.crossing_turns`, movement "cross"),
    placed among the turns where they fall along the line. At most `max_turns` turns (a run's
    line is longer than a walk to a station)."""
    placed: list[tuple[float, dict]] = []
    points = list(shape)
    along = _along(points)
    ways = leg.get(walk_pricing.WAYS_KEY) or ()
    for maneuver in leg.get("maneuvers") or []:
        movement = MOVEMENTS.get(maneuver.get("type"))
        if movement is None:
            continue
        index = maneuver.get("begin_shape_index")
        if not isinstance(index, int) or not 0 <= index < len(points):
            continue
        street = _street(maneuver)
        length = float(maneuver.get("length") or 0.0) * 1000.0
        if street is None:
            street = _way_word(ways, along[index], length, along[-1])
            # A flight of stairs is said however short: it is what the walker looks for.
            if length < JOG_M and street != walk_pricing.STAIRS:
                continue
        point = points[index]
        placed.append(
            (
                along[index],
                {
                    "movement": movement,
                    "street": street,
                    "point": [round(float(point[0]), 6), round(float(point[1]), 6)],
                },
            )
        )
        if len(placed) >= max_turns:
            break
    # A way may pass one spot twice (a run's loop out and back by one stem): each turn is where
    # its own maneuver begins, and a crossing at its own metres (`m`), never at the first pass.
    for crossing in crossings:
        turn = {k: v for k, v in crossing.items() if k != "m"}
        placed.append((_crossing_at(crossing, points, along), turn))
    return [turn for _at, turn in sorted(placed, key=lambda p: p[0])]


def _street(maneuver: dict) -> str | None:
    """The street a maneuver turns onto: a name before a route number (`describe.street_label`).
    The router lists a trunk road's number first ("US 29", "K Street Northwest"), and a
    maneuver along streets that share only the number has the street's name in its
    `begin_street_names`."""
    names = [
        n
        for key in ("street_names", "begin_street_names")
        for n in maneuver.get(key) or []
        if isinstance(n, str) and n
    ]
    return describe.street_label(names)


def _way_word(ways: Sequence, start_m: float, length_m: float, total_m: float) -> str | None:
    """What the way of an unnamed maneuver is ("path", "sidewalk", "service road", "alley",
    "stairs", as a ride's description calls them): the kind most of it is by the trace (`Reading.ways`),
    crosswalks aside. None where not traced, or mostly a road with no name."""
    traced = sum(metres for metres, _word in ways)
    if traced <= 0 or total_m <= 0:
        return None
    scale = total_m / traced
    metres_of: dict[str | None, float] = {}
    at = 0.0
    for metres, word in ways:
        end = at + metres * scale
        shared = min(end, start_m + length_m) - max(at, start_m)
        at = end
        if shared > 0 and word != walk_pricing.CROSSING_USE:
            metres_of[word] = metres_of.get(word, 0.0) + shared
    return max(metres_of, key=lambda word: metres_of[word]) if metres_of else None


def _along(points: Sequence) -> list[float]:
    """Metres along the line to each of its points."""
    out = [0.0] if points else []
    for a, b in pairwise(points):
        out.append(out[-1] + haversine(Point(*map(float, a[:2])), Point(*map(float, b[:2]))))
    return out


# Vertices this near a crossing, more than the nearest is, are other passes of its spot.
SAME_SPOT_M = 2.0


def _crossing_at(crossing: dict, points: Sequence, along: Sequence[float]) -> float:
    """Metres along the line of a crossing: its nearest vertex, and where the line passes that
    spot more than once, the pass nearest its own `m` (the first without one)."""
    if not points:
        return 0.0
    at = Point(*map(float, crossing["point"]))
    away = [haversine(at, Point(float(p[0]), float(p[1]))) for p in points]
    nearest = min(away)
    passes = [along[i] for i, d in enumerate(away) if d <= nearest + SAME_SPOT_M]
    m = crossing.get("m")
    if m is None:
        return along[away.index(nearest)]
    return min(passes, key=lambda metres: abs(metres - m))
