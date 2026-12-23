"""The help pages' diagrams hold fixed numbers; each is tied here to the code it describes.

The numbers each diagram draws are kept below, beside its test. Each test checks them against the
code's own constants and functions, and that the built page (frontend/public/about) shows them; the
page generator (docs/generator) is not read. A number the page shows wrongly today is marked
xfail(strict=True), naming the page and diagram, so the test turns red once the page is fixed.

Illustrative numbers (a worked example's 4 mi and 5.5 mi, the example map's route lengths) are not
from the code and are not checked.
"""

from __future__ import annotations

import re
from dataclasses import replace
from decimal import Decimal
from functools import cache
from pathlib import Path

import pytest

from core import presets, refine
from core import routing as core_routing
from routemaker import calm, flow, ice_spots, intersections, mass_route, winter_reports

ROOT = Path(__file__).resolve().parent.parent
ABOUT = ROOT / "frontend" / "public" / "about"

MILE_M = presets.METRES_PER_MILE
MILE_FT = intersections.FEET_PER_MILE
FOOT_M = 0.3048


@cache
def page(name: str) -> str:
    return (ABOUT / f"{name}.html").read_text(encoding="utf-8")


def figure(name: str, fid: str) -> str:
    found = re.search(rf'<figure id="{fid}".*?</figure>', page(name), re.S)
    assert found, f"{name}.html has no {fid}"
    return found.group(0)


def near(shown: float, code: float, tol: float | None = None) -> bool:
    """`code` rounds to `shown` at the places `shown` is written to (or within `tol`)."""
    if tol is None:
        places = -Decimal(str(shown)).normalize().as_tuple().exponent
        tol = 0.5 * 10 ** -max(places, 0)
    return abs(shown - code) <= tol + 1e-9


# ---- what a mile of busy road costs (routing fig-costs, stress fig-ride-costs and #routes) ----

# The added cost per meter of LTS 3 and LTS 4, as a multiple of its time, low and high over the
# five modeled roads, at each `use_roads` the model was read at (docs/stress/routing-costs.md
# section 1). The pages draw these; `calm.ADDED` (so `calm.added_cost`) holds each pair's middle.
MODELED = {
    1.0: ((0.0, 0.0), (0.82, 1.14)),
    0.871: ((0.47, 0.80), (2.44, 2.94)),
    0.486: ((2.05, 4.06), (9.63, 11.56)),
    0.10: ((4.13, 10.54), (26.08, 32.62)),
    0.0: ((4.75, 12.84), (32.14, 40.52)),
}

# The five modeled roads (docs/stress/routing-costs.md section 1, docs/DEVELOPMENT.md "Graded
# stress"): a 30 mph secondary, 1 lane each way; 35 and 40 mph (painted lane) primaries, 2
# lanes; a 45 mph trunk, 3 lanes; a 55 mph primary, 2 lanes.
URBAN = calm.MAX_RURAL_DENSITY + 1
FIVE_ROADS = tuple(
    calm.Road(road_class=c, lanes=n, speed_limit_kph=mph * 1.609344, cycle_lane=lane, density=URBAN)
    for c, n, mph, lane in (
        ("secondary", 1, 30, "none"),
        ("primary", 2, 35, "none"),
        ("primary", 2, 40, "dedicated"),
        ("trunk", 3, 45, "none"),
        ("primary", 2, 55, "none"),
    )
)

# Rows the pages draw: (ride types, LTS 3 and LTS 4 calm miles a mile at the start of the slider,
# low and high over the five roads).
ROUTING_COSTS = {  # routing.html fig-costs
    "Mass Ride": ((("mass-ride", None),), (1, 1), (1, 1)),
    "Fast": ((("fast", None),), (1.22, 1.36), (2.11, 2.34)),
    "Group Ride, Mountain Goat": (
        (("group-ride", None), ("mountain-goat", None)),
        (1.93, 2.85),
        (5.38, 6.25),
    ),
    "Road Bike": ((("road-bike", None),), (1.93, 2.85), (5.38, 6.25)),
    "Default, Gravel, E-bike, Cargo (cargo)": (
        (("default", None), ("gravel", None), ("ebike", None), ("cargo", "cargo")),
        (2.88, 5.79),
        (12.85, 15.83),
    ),
    "Cargo with passengers, Tandem": (
        (("cargo", "people"), ("tandem", None)),
        (3.16, 6.84),
        (15.61, 19.42),
    ),
    "Trailmaxxing (no target)": ((("trailmaxxing", None),), (6, 6), (11, 11)),
}
STRESS_BARS = {  # stress.html fig-ride-costs: the top of each range only
    "Fast": ((("fast", None),), 1.4, 2.3),
    "Group Ride, Mountain Goat": ((("group-ride", None), ("mountain-goat", None)), 2.9, 6.3),
    "Default, Gravel, E-bike, Cargo": (
        (("default", None), ("gravel", None), ("ebike", None), ("cargo", "cargo")),
        5.8,
        16,
    ),
    "Cargo with passengers, Tandem": ((("cargo", "people"), ("tandem", None)), 6.8, 19),
    "Trailmaxxing, Novice and Nervous": ((("trailmaxxing", None), ("novice", None)), 6, 11),
    "Mass Ride": ((("mass-ride", None),), 1, 1),
}
STRESS_TABLE = {  # stress.html #routes, the table "Calm miles per mile"
    "Fast": ((("fast", None),), (1.2, 1.4), (2.1, 2.3)),
    "Group Ride, Mountain Goat": (
        (("group-ride", None), ("mountain-goat", None)),
        (1.9, 2.9),
        (5.4, 6.3),
    ),
    "Default, Gravel, E-bike, Cargo Bike carrying cargo": (
        (("default", None), ("gravel", None), ("ebike", None), ("cargo", "cargo")),
        (2.9, 5.8),
        (13, 16),
    ),
    "Cargo Bike with passengers, Tandem": (
        (("cargo", "people"), ("tandem", None)),
        (3.2, 6.8),
        (16, 19),
    ),
    "Trailmaxxing, Novice and Nervous": (
        (("trailmaxxing", None), ("novice", None)),
        (6, 6),
        (11, 11),
    ),
    "Mass Ride": ((("mass-ride", None),), (1, 1), (1, 1)),
}
# how-it-works.html fig-calm-miles: Default's LTS 4 calm miles a mile, and an LTS 4 crossing from
# a stop sign.
CALM_MILES = {"default_lts4": (13, 16), "stop_lts4": 0.76}

# Rounded wrongly from the numbers above, today.
MISROUNDED = {
    "routing.html fig-costs: Fast LTS 3 low",  # 1.22; 1 + 0.47 / 2.2 is 1.214
    # 2.9; 1 + 4.06 / 2.2 is 2.845
    "stress.html fig-ride-costs: Group Ride, Mountain Goat LTS 3 high",
    "stress.html #routes: Group Ride, Mountain Goat LTS 3 high",  # the same
}


@cache
def calm_range(name: str, carrying: str | None) -> tuple[tuple[float, float], tuple[float, float]]:
    """Calm miles a mile of LTS 3 and of LTS 4 at the ride type's starting slider, (low, high):
    the modeled added cost over a quiet meter's (`refine.QUIET_COST_FACTOR`); at the top of the
    slider the worth rule's exchange (`refine.WORTH_DEFAULT`, `refine.WORTH_WEIGHTS`). Each pair's
    middle is the code's own `calm.added_cost`."""
    stress = presets.stress_start(name, carrying)
    if presets.maxcalm_for(stress):
        w, k = refine.WORTH_WEIGHTS, refine.WORTH_DEFAULT
        return (1 + k * w.lts3,) * 2, (1 + k * w.lts4,) * 2
    u = presets.use_roads_for(stress)
    lts3, lts4 = MODELED[u]
    for pair, added in zip((lts3, lts4), calm.added_cost(u), strict=True):
        assert sum(pair) / 2 == pytest.approx(added), name
    if presets.variant_for_ride(name, "now") == "no-trail":  # Mass Ride: nothing graded
        lts4 = lts3
    return tuple(tuple(1 + a / refine.QUIET_COST_FACTOR for a in pair) for pair in (lts3, lts4))


def test_calm_added_holds_the_modeled_ranges():
    assert {u for u, _, _ in calm.ADDED} == set(MODELED)
    for u, lts3, lts4 in calm.ADDED:
        assert lts3 == pytest.approx(sum(MODELED[u][0]) / 2), u
        assert lts4 == pytest.approx(sum(MODELED[u][1]) / 2), u
    assert calm.QUIET_FACTOR == refine.QUIET_COST_FACTOR


def edge_factor_range(u: float) -> tuple[tuple[float, float], tuple[float, float]]:
    """The router's own cost (`calm.edge_factor`, Valhalla's bicycle costing) added over a quiet
    street's, low and high over the five roads, LTS 3 and LTS 4."""
    lts3 = [calm.edge_factor(r, 3, u) - calm.edge_factor(r, 1, u) for r in FIVE_ROADS]
    lts4 = [
        calm.edge_factor(replace(r, lanes=calm.GRADED_LANES), 4, u) - calm.edge_factor(r, 1, u)
        for r in FIVE_ROADS
    ]
    return (min(lts3), max(lts3)), (min(lts4), max(lts4))


def test_the_modeled_roads_are_the_ones_the_docs_tabulate():
    """At Default (use_roads 0.10) the five roads give DEVELOPMENT.md's 4.13-10.54 / 26.08-32.62."""
    u = presets.use_roads_for(presets.STRESS_DEFAULT_AT)
    assert all(map(near, sum(MODELED[u], ()), sum(edge_factor_range(u), ())))


@pytest.mark.xfail(
    strict=True,
    reason="the code's two cost tables disagree for the interpolated Fast (0.871) and Group "
    "(0.486) rows: calm.ADDED, which added_cost, refine and the pages use, vs calm.edge_factor "
    "(Fast LTS 3 0.47-0.80 vs 0.46-0.71). A code question, not a docs error",
)
def test_calm_added_matches_edge_factor():
    for u in MODELED:
        assert all(map(near, sum(MODELED[u], ()), sum(edge_factor_range(u), ()))), u


def cost_numbers() -> list[tuple[str, float, float]]:
    """(where, the number shown, the code's) for every cost the three cost diagrams show."""
    out = []

    def add(where: str, row: str, rides, shown3, shown4, high_only: bool = False) -> None:
        for ride in rides:
            for tier, shown, code in zip((3, 4), (shown3, shown4), calm_range(*ride), strict=True):
                if high_only:
                    out.append((f"{where}: {row} LTS {tier} high", shown, code[1]))
                    continue
                for end, s, c in zip(("low", "high"), shown, code, strict=True):
                    out.append((f"{where}: {row} LTS {tier} {end}", s, c))

    for row, (rides, lts3, lts4) in ROUTING_COSTS.items():
        add("routing.html fig-costs", row, rides, lts3, lts4)
    for row, (rides, lts3, lts4) in STRESS_BARS.items():
        add("stress.html fig-ride-costs", row, rides, lts3, lts4, high_only=True)
    for row, (rides, lts3, lts4) in STRESS_TABLE.items():
        add("stress.html #routes", row, rides, lts3, lts4)
    return out


def test_cost_diagrams_match_the_code():
    for where, shown, code in cost_numbers():
        if where not in MISROUNDED:
            assert near(shown, code), (where, shown, code)


@pytest.mark.xfail(
    strict=True,
    reason="routing.html fig-costs shows Fast's LTS 3 low as 1.22 (1.214); stress.html "
    "fig-ride-costs and #routes show Group Ride's LTS 3 high as 2.9 (2.845, so 2.8)",
)
def test_cost_diagrams_round_the_code_correctly():
    wrong = [(w, s, c) for w, s, c in cost_numbers() if w in MISROUNDED and not near(s, c)]
    assert not wrong


def test_calm_miles_figure_matches_the_code():
    lo, hi = CALM_MILES["default_lts4"]
    code = calm_range("default", None)[1]
    assert near(lo, code[0]) and near(hi, code[1])
    assert near(CALM_MILES["stop_lts4"], intersections.STOPPED_CROSSING_FT[4] / MILE_FT)


def fmt(lo: float, hi: float, two: bool = False) -> str:
    if lo == hi:
        return f"{lo:g}"
    return f"{lo:.2f} to {hi:.2f}" if two else f"{lo:g} to {hi:g}"


def test_the_cost_numbers_are_what_the_pages_show():
    costs = figure("routing", "fig-costs")
    for row, (_, lts3, lts4) in ROUTING_COSTS.items():
        assert f">{row}<" in costs.replace("&#x27;", "'")
        assert (
            f"LTS 3: {fmt(*lts3, two=True)}<" in costs
            and f"LTS 4: {fmt(*lts4, two=True)}<" in costs
        ), row
    bars = figure("stress", "fig-ride-costs")
    for row, (_, lts3, lts4) in STRESS_BARS.items():
        assert f">{row}<" in bars and f"LTS 3: {lts3:g}<" in bars and f"LTS 4: {lts4:g}<" in bars, (
            row
        )
    table = re.search(r"<caption>Calm miles per mile.*?</table>", page("stress"), re.S).group(0)
    for row, (_, lts3, lts4) in STRESS_TABLE.items():
        assert re.search(
            rf">{re.escape(row)}</th><td>{fmt(*lts3)}</td><td>{fmt(*lts4)}\b", table
        ), row
    calm_fig = figure("how-it-works", "fig-calm-miles")
    lo, hi = CALM_MILES["default_lts4"]
    assert (
        f"{lo} to {hi} calm miles" in calm_fig
        and f"{CALM_MILES['stop_lts4']} calm mile" in calm_fig
    )


# ---- the traffic slider (ride-types fig-starts, fig-notches, fig-weights; routing fig-slider) ----

# fig-starts: each ride type's label on the page -> (ride type, carrying choice), and where it
# starts the slider.
STARTS = {
    "Mass Ride (locked)": (("mass-ride", None), 0),
    "Fast": (("fast", None), 10),
    "Group Ride": (("group-ride", None), 40),
    "Mountain Goat": (("mountain-goat", None), 40),
    "Road Bike": (("road-bike", None), 40),
    "Default": (("default", None), 70),
    "Gravel": (("gravel", None), 70),
    "E-bike": (("ebike", None), 70),
    "Own Bike + transit": (("bike-transit", None), 70),
    "Cargo Bike, cargo": (("cargo", "cargo"), 70),
    "Cargo Bike, passengers": (("cargo", "people"), 80),
    "Tandem": (("tandem", None), 80),
    "Bikeshare": (("bikeshare", None), 80),
    "Bikeshare + transit": (("bikeshare-transit", None), 80),
    "Rebalance Ride": (("rebalance", None), 80),
    "Mountain Bike": (("mountain-bike", None), 80),
    "Novice and Nervous": (("novice", None), 100),
    "Trailmaxxing": (("trailmaxxing", None), 100),
}
NOTCHES = (
    (10, "Traffic tolerant"),
    (25, "Direct"),
    (40, "Balanced"),
    (70, "Prefers quiet"),
    (80, "Low-stress"),
    (90, "Calm"),
    (100, "Calm at any cost"),
)
# routing fig-slider: position -> `use_roads`, and above 80 the calm rate.
SLIDER_USE_ROADS = {0: 1, 70: 0.10, 80: 0}
SLIDER_CALM_RATE = {85: 0.6, 90: 1.8, 95: 4.4, 100: 10}
# fig-weights: weight set -> (ride types drawn under it, LTS 2, LTS 3, LTS 4 and Avoid weights).
WEIGHTS = {
    "Standard": (("default", "fast", "group-ride"), (0.03, 1, 2, 3)),
    "Stress-averse": (
        ("bikeshare", "rebalance", "bikeshare-transit", "mountain-bike"),
        (0.03, 1, 8, 16),
    ),
    "Not in control": (("trailmaxxing", "tandem"), (0.25, 1, 8, 16)),
}


def test_slider_starts_match_the_presets():
    # The wide chart: a dot beside each label, slider 0 to 100 across x 220 to 780.
    svg = re.search(r"<svg.*?</svg>", figure("ride-types", "fig-starts"), re.S).group(0)
    dots = dict(re.findall(r'text-anchor="end">([^<]+)</text>\s*<circle cx="([\d.]+)"', svg))
    assert set(dots) == set(STARTS)
    for label, (ride, start) in STARTS.items():
        assert presets.stress_start(*ride) == start, label
        assert (float(dots[label]) - 220) / 5.6 == pytest.approx(start), label


def test_slider_notches_match_the_presets():
    assert tuple(v for v, _ in NOTCHES) == presets.STRESS_NOTCHES
    notches = figure("ride-types", "fig-notches")
    for value, name in NOTCHES:
        assert f"{name} at {value}" in notches


def test_slider_curve_matches_the_presets():
    for position, drawn in SLIDER_USE_ROADS.items():
        assert near(drawn, presets.use_roads_for(position)), position
    for position, drawn in SLIDER_CALM_RATE.items():
        assert near(drawn, presets.calm_rate_for(position)), position
    slider = figure("routing", "fig-slider")
    for position, drawn in SLIDER_CALM_RATE.items():
        assert f"at {position} {drawn:g}" in slider or f"at {position} it is {drawn:g}" in slider, (
            position
        )
    assert "0.10 at 70" in slider and "0 at 80" in slider


def test_exposure_weights_match_the_presets():
    for label, (rides, weights) in WEIGHTS.items():
        for name in rides:
            e = presets.exposure_for(name)
            assert (e.lts2, e.lts3, e.lts4, e.avoid) == weights, (label, name)
    drawn = figure("ride-types", "fig-weights")
    for label, (_, (l2, l3, l4, avoid)) in WEIGHTS.items():
        assert label in drawn
        assert f"LTS 2 {l2:g}" in drawn or f"LTS 2 at {l2:g}" in drawn, label
        assert f"LTS 3 {l3:g}, LTS 4 {l4:g}, Avoid {avoid:g}" in drawn, label


# ---- Fast's minutes to save (ride-types fig-fast-busy) ----------------------------------------

# Miles of one unbroken LTS 4 stretch -> minutes a more direct route must save to add it; the
# rate for each mile, min/mi.
FAST_BUSY = {0.25: 1, 0.5: 2, 1: 4, 2: 10, 3: 18}
FAST_BUSY_RATES = (4, 6, 8)


def fast_needed_min(miles: float) -> float:
    """Minutes a more direct route must save to add one unbroken LTS 4 run of `miles`."""
    direct = {"duration_s": 0, "stress_m": {"4": miles * MILE_M}}
    own = {"duration_s": 0, "stress_m": {}}
    return presets.fast_direct_reading(direct, own)["needed_s"] / 60


def test_fast_busy_table_matches_the_presets():
    for miles, minutes in FAST_BUSY.items():
        assert near(minutes, fast_needed_min(miles)), miles
    assert tuple(r / 60 for r in presets.FAST_DIRECT_RUN_S_PER_MILE) == FAST_BUSY_RATES
    assert (presets.FAST_DIRECT_HALF_WEIGHT, presets.FAST_DIRECT_AVOID_WEIGHT) == (1.25, 1.5)
    assert presets.FAST_DIRECT_LTS4_M == pytest.approx(MILE_M / 4)


def test_fast_busy_curve_is_drawn_from_the_presets():
    drawn = figure("ride-types", "fig-fast-busy")
    for rate in FAST_BUSY_RATES:
        assert f">{rate} min/mi<" in drawn
    # The wide chart: 0 to 3 mi across x 70 to 710, 0 to 20 minutes up y 200 to 30.
    path = re.search(r'<path class="ln" d="([^"]+)"', drawn).group(1)
    points = [tuple(map(float, p.split(","))) for p in re.findall(r"[\d.]+,[\d.]+", path)]
    assert len(points) > 20
    for x, y in points:
        miles, minutes = (x - 70) / 640 * 3, (200 - y) / 170 * 20
        assert minutes == pytest.approx(fast_needed_min(miles), abs=0.05), miles
    assert "LTS 4.5 counts a quarter more and Avoid half more" in drawn


# ---- junction costs (routing fig-junction, fig-junction-rated; stress fig-junction-costs) ------

JUNCTION_FT = {  # routing fig-junction: base cost, feet of quiet street
    "stop, LTS 4": 4000,
    "stop, LTS 3": 1600,
    "left, LTS 4": 4000,
    "left, LTS 3": 800,
    "signal, LTS 4": 600,
    "signal, LTS 3": 150,
    "all-way stop": 75,
}
RATED_MI = {  # routing fig-junction-rated: rated level -> calm miles
    "2, give way": 0.08,
    "2.5": 0.15,
    "3": 0.30,
    "3.5": 0.53,
    "4": 0.76,
    "4.5": 1.4,
    "5": 2.0,
}
JUNCTION_COSTS_MI = {  # stress fig-junction-costs: base cost in calm miles, and the markers
    "signal, LTS 3": 0.03,
    "signal, LTS 4": 0.11,
    "stop, LTS 3": 0.30,
    "stop, LTS 4": 0.76,
    "hardest": 2,
}
JUNCTION_MARKERS_MI = {"orange": 0.15, "red": 0.59}


def test_junction_base_costs_match_the_model():
    code = {
        "stop, LTS 4": intersections.STOPPED_CROSSING_FT[4],
        "stop, LTS 3": intersections.STOPPED_CROSSING_FT[3],
        "left, LTS 4": intersections.LEFT_ACROSS_ONCOMING_FT[4],
        "left, LTS 3": intersections.LEFT_ACROSS_ONCOMING_FT[3],
        "signal, LTS 4": intersections.SIGNALISED_CROSSING_FT[4],
        "signal, LTS 3": intersections.SIGNALISED_CROSSING_FT[3],
        "all-way stop": intersections.ALL_WAY_STOP_FT,
    }
    assert JUNCTION_FT == code
    drawn = figure("routing", "fig-junction")
    for feet in code.values():
        assert f">{feet:,.0f} ft [" in drawn, feet


def test_rated_junction_costs_match_the_model():
    for level, drawn in RATED_MI.items():
        if level == "2, give way":
            feet = intersections.rater_cost_ft(2.0, give_way=True)
        else:
            feet = intersections.rater_cost_ft(float(level))
        assert near(drawn, feet / MILE_FT), level
    drawn = figure("routing", "fig-junction-rated")
    for miles in RATED_MI.values():
        assert f">{miles:g} calm mi [" in drawn, miles


def test_junction_cost_bars_match_the_model():
    code = {
        "signal, LTS 3": intersections.SIGNALISED_CROSSING_FT[3],
        "signal, LTS 4": intersections.SIGNALISED_CROSSING_FT[4],
        "stop, LTS 3": intersections.STOPPED_CROSSING_FT[3],
        "stop, LTS 4": intersections.STOPPED_CROSSING_FT[4],
        "hardest": intersections.MAX_CROSSING_FT,
    }
    for key, drawn in JUNCTION_COSTS_MI.items():
        assert near(drawn, code[key] / MILE_FT), key
    assert near(JUNCTION_MARKERS_MI["orange"], intersections.ORANGE_MIN_FT / MILE_FT)
    assert near(JUNCTION_MARKERS_MI["red"], intersections.RED_MIN_FT / MILE_FT)
    drawn = figure("stress", "fig-junction-costs")
    for miles in JUNCTION_COSTS_MI.values():
        assert f" {miles:.2f}," in drawn or f"up to {miles:g}." in drawn, miles
    for miles in JUNCTION_MARKERS_MI.values():
        assert f"from {miles:.2f}" in drawn, miles


# ---- ice (routing fig-ice) --------------------------------------------------------------------

ICE = {"slight": 0.25, "possible": 0.5, "likely": 1, "expected": 2}  # level -> weight
ICE_REPORT = {"minutes": 60, "halving_days": 1, "gone_days": 7}  # a level 5 report


def test_ice_weights_match_the_code():
    assert ICE == ice_spots.LEVELS
    assert ICE_REPORT == {
        "minutes": winter_reports.LEVEL_S[5] / 60,
        "halving_days": winter_reports.HALF_LIFE_DAYS,
        "gone_days": winter_reports.CURRENT_DAYS,
    }
    drawn = figure("routing", "fig-ice")
    for weight in ICE.values():
        assert f">× {weight:g}<" in drawn, weight
    assert f"{ICE_REPORT['minutes']} min, halving daily" in drawn
    assert f"day {ICE_REPORT['gone_days']}: gone" in drawn


# ---- Mass Ride (mass-ride fig-formula, fig-length, fig-hold, fig-need) -------------------------

# fig-formula: the flow formula's factors, one lane's width and riders a minute, and riders a
# minute a foot.
FORMULA = {
    "utilisation": 0.7,
    "density_per_m2": 0.37,
    "pace_ms": 1.9,
    "lane_ft": 11,
    "lane_rpm": 100,
    "rpm_per_ft": 9.0,
}
# fig-length: (riders, 11 ft lanes) -> group length, feet and meters at 500, miles at 2,000.
LENGTH_FT_M = {(500, 2): (1560, 475), (500, 1): (3110, 949)}
LENGTH_MI = {(2000, 2): 1.18, (2000, 1): 2.36}
# fig-hold: (riders, lanes) -> minutes one junction is held; the proposed longest hold.
HOLD_MIN = {(100, 2): 0.5, (500, 2): 2.5, (500, 1): 5.1, (2000, 2): 10.1}
HOLD_MAX_MIN = 5
# fig-need: ride size -> riders a minute needed; lanes -> (riders a minute, ride size past which
# it costs extra).
NEED = {100: 20, 2000: 400}
NEED_LANES = {1: (100, 500), 2: (200, 1000)}


def test_flow_formula_matches_the_code():
    f = FORMULA
    assert (f["utilisation"], f["density_per_m2"], f["pace_ms"]) == (
        flow.UTILISATION,
        flow.DENSITY_PER_M2,
        flow.PACE_MS,
    )
    assert near(f["lane_ft"], flow.LANE_WIDTH_M / FOOT_M)
    assert near(f["lane_rpm"], flow.level_riders_per_min(flow.LANE_WIDTH_M), tol=2)
    assert near(f["rpm_per_ft"], flow.level_riders_per_min(FOOT_M))
    drawn = figure("mass-ride", "fig-formula")
    assert f"× {f['utilisation']:g} × {f['density_per_m2']:g} × {f['pace_ms']:g} × 60" in drawn


def test_group_length_matches_the_code():
    for (riders, lanes), (feet, meters) in LENGTH_FT_M.items():
        length = flow.group_length_m(riders, lanes * flow.LANE_WIDTH_M)
        assert near(feet, length / FOOT_M, tol=5) and near(meters, length), (riders, lanes)
    for (riders, lanes), miles in LENGTH_MI.items():
        assert near(miles, flow.group_length_m(riders, lanes * flow.LANE_WIDTH_M) / MILE_M), (
            riders,
            lanes,
        )
    drawn = figure("mass-ride", "fig-length")
    for (riders, _), (feet, meters) in LENGTH_FT_M.items():
        assert f"{riders}: {feet:,} ft [{meters} m]" in drawn
    for (riders, _), miles in LENGTH_MI.items():
        assert f"{miles} mi at {riders:,}" in drawn


def test_junction_hold_matches_the_code():
    for (riders, lanes), minutes in HOLD_MIN.items():
        length = flow.group_length_m(riders, lanes * flow.LANE_WIDTH_M)
        assert near(minutes, length / flow.CRUISE_PACE_MS / 60), (riders, lanes)
    assert HOLD_MAX_MIN == mass_route.HOLD_MINUTES
    drawn = figure("mass-ride", "fig-hold")
    for minutes in HOLD_MIN.values():
        assert f">{minutes} min<" in drawn
    assert f">{HOLD_MAX_MIN} min (proposed)<" in drawn


def test_ride_need_matches_the_code():
    for riders, need in NEED.items():
        assert mass_route.need_per_min(riders) == need
    assert (mass_route.RIDE_SIZE_MIN, mass_route.RIDE_SIZE_MAX) == tuple(NEED)
    for lanes, (carries, past) in NEED_LANES.items():
        code = flow.level_riders_per_min(lanes * flow.LANE_WIDTH_M)
        assert near(carries, code, tol=2 * lanes), lanes
        assert past == carries * mass_route.HOLD_MINUTES
    drawn = figure("mass-ride", "fig-need")
    assert f"riders ÷ {mass_route.HOLD_MINUTES}" in drawn
    assert "One 11 ft lane carries 100" in drawn and "Two lanes carry 200" in drawn
    for riders, need in NEED.items():
        assert (
            f"{need} a minute for {riders:,} riders" in drawn or f"{need} for {riders:,}" in drawn
        )


# ---- Mountain Goat's climb budget (trails fig-goat-budget) ------------------------------------

# A 10 mi direct route and a 13 mi detour: the climbing the 3 extra miles must add (3 x 79 ft),
# the feet a mile, and the longest route as a share of the direct one.
GOAT_BUDGET = {
    "direct_mi": 10,
    "detour_mi": 13,
    "climb_ft": 237,
    "ft_per_mi": 79,
    "ratio": 1.5,
    "longest_mi": 15,
}


def test_goat_budget_matches_the_code():
    g = GOAT_BUDGET
    per_mile_ft = core_routing.CLIMB_PER_EXTRA_M * MILE_M / FOOT_M
    assert near(g["ft_per_mi"], per_mile_ft)
    assert g["climb_ft"] == g["ft_per_mi"] * (g["detour_mi"] - g["direct_mi"])
    ratio = presets.seek_distance_ratio(presets.PRESETS["mountain-goat"].hills)
    assert g["ratio"] == ratio and g["longest_mi"] == g["direct_mi"] * ratio
    drawn = figure("trails", "fig-goat-budget")
    assert (
        f"at least {g['climb_ft']} ft" in drawn
        and f"{g['ft_per_mi']} ft for each extra mile" in drawn
    )
