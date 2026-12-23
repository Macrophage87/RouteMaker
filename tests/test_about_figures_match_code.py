"""The help pages' diagrams hold fixed numbers; each is tied here to the code it describes.

Each diagram's module keeps the numbers it draws in a small table beside it (the `*_DRAWN` and
like names in docs/generator). This checks each table against the code's own constants and
functions, and that the built page draws those numbers. A number that is wrong today is marked
xfail(strict=True), naming the page and diagram, so the test turns red once the page is fixed.

Illustrative numbers (a worked example's 4 mi and 5.5 mi, the example map's route lengths) are not
from the code and are not checked.
"""

from __future__ import annotations

import re
import sys
from dataclasses import replace
from decimal import Decimal
from functools import cache
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
ABOUT = ROOT / "frontend" / "public" / "about"
sys.path.insert(0, str(ROOT / "docs" / "generator"))

import mass_ride  # noqa: E402
import ride_types  # noqa: E402
import routing as routing_page  # noqa: E402
import stress as stress_page  # noqa: E402
from figures import how_it_works as how_fig  # noqa: E402
from figures import routing as routing_fig  # noqa: E402
from figures import stress as stress_fig  # noqa: E402
from figures import trails as trails_fig  # noqa: E402

from core import presets, refine  # noqa: E402
from core import routing as core_routing  # noqa: E402
from routemaker import (  # noqa: E402
    calm,
    flow,
    ice_spots,
    intersections,
    mass_route,
    winter_reports,
)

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


def xfail_rows(table: dict, wrong: dict[str, str]) -> list:
    return [
        pytest.param(row, marks=pytest.mark.xfail(strict=True, reason=wrong[row]))
        if row in wrong
        else row
        for row in table
    ]


# ---- what a mile of busy road costs (routing fig-costs, stress fig-ride-costs and its table) --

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


@cache
def calm_range(name: str, carrying: str | None) -> tuple[tuple[float, float], tuple[float, float]]:
    """Calm miles a mile of LTS 3 and of LTS 4 at the ride type's starting slider, (low, high)
    over the five roads: the router's own cost (`calm.edge_factor`, Valhalla's bicycle costing)
    over a quiet metre's (`refine.QUIET_COST_FACTOR`); at the top of the slider the worth rule's
    exchange (`refine.WORTH_DEFAULT`, `refine.WORTH_WEIGHTS`)."""
    stress = presets.stress_start(name, carrying)
    if presets.maxcalm_for(stress):
        w, k = refine.WORTH_WEIGHTS, refine.WORTH_DEFAULT
        return (1 + k * w.lts3,) * 2, (1 + k * w.lts4,) * 2
    u = presets.use_roads_for(stress)
    no_trail = presets.variant_for_ride(name, "now") == "no-trail"  # Mass Ride: nothing graded

    def miles(road: calm.Road, tier: int) -> float:
        rated = road if tier == 3 or no_trail else replace(road, lanes=calm.GRADED_LANES)
        added = calm.edge_factor(rated, 3 if no_trail else tier, u) - calm.edge_factor(road, 1, u)
        return 1 + added / refine.QUIET_COST_FACTOR

    out = []
    for tier in (3, 4):
        values = [miles(r, tier) for r in FIVE_ROADS]
        out.append((min(values), max(values)))
    return out[0], out[1]


def test_the_modeled_roads_are_the_ones_the_docs_tabulate():
    """At Default (use_roads 0.10) the five roads give DEVELOPMENT.md's 4.13-10.54 / 26.08-32.62."""
    u = presets.use_roads_for(presets.STRESS_DEFAULT_AT)
    lts3 = [calm.edge_factor(r, 3, u) - calm.edge_factor(r, 1, u) for r in FIVE_ROADS]
    lts4 = [
        calm.edge_factor(replace(r, lanes=calm.GRADED_LANES), 4, u) - calm.edge_factor(r, 1, u)
        for r in FIVE_ROADS
    ]
    assert (round(min(lts3), 2), round(max(lts3), 2)) == (4.13, 10.54)
    assert (round(min(lts4), 2), round(max(lts4), 2)) == (26.08, 32.62)


# Linear interpolation between DEVELOPMENT.md's columns (docs/stress/routing-costs.md) reads a
# little high at use_roads 0.871 (Fast) and 0.486 (Group Ride, Mountain Goat, Road Bike).
FAST_WRONG = "Fast's figures were interpolated, not the router's cost at use_roads 0.871"
GROUP_WRONG = "Group Ride's figures were interpolated, not the router's cost at use_roads 0.486"


@pytest.mark.parametrize(
    "row",
    xfail_rows(
        routing_page.COSTS_DRAWN,
        {
            "Fast": f"routing.html fig-costs: {FAST_WRONG} (1.21-1.32, 2.01-2.23)",
            "Group Ride, Mountain Goat": (
                f"routing.html fig-costs: {GROUP_WRONG} (1.93-2.83, 5.33-6.19)"
            ),
            "Road Bike": f"routing.html fig-costs: {GROUP_WRONG} (1.93-2.83, 5.33-6.19)",
        },
    ),
)
def test_routing_cost_bars_match_the_router(row):
    rides, lts3, lts4 = routing_page.COSTS_DRAWN[row]
    for ride in rides:
        code3, code4 = calm_range(*ride)
        assert all(map(near, lts3 + lts4, code3 + code4)), (ride, code3, code4)


@pytest.mark.parametrize(
    "row",
    xfail_rows(
        stress_fig.RIDE_COSTS_DRAWN,
        {
            "Fast": f"stress.html fig-ride-costs: {FAST_WRONG} (top 1.3 and 2.2)",
            "Group Ride, Mountain Goat": (
                f"stress.html fig-ride-costs: {GROUP_WRONG} (top 2.8 and 6.2)"
            ),
        },
    ),
)
def test_stress_cost_bars_match_the_router(row):
    rides, lts3, lts4 = stress_fig.RIDE_COSTS_DRAWN[row]
    for ride in rides:
        code3, code4 = calm_range(*ride)
        assert near(lts3, code3[1]) and near(lts4, code4[1]), (ride, code3, code4)


@pytest.mark.parametrize(
    "row",
    xfail_rows(
        stress_page.COST_TABLE,
        {
            "Fast": f"stress.html cost table: {FAST_WRONG} (1.2 to 1.3, 2.0 to 2.2)",
            "Group Ride, Mountain Goat": (
                f"stress.html cost table: {GROUP_WRONG} (1.9 to 2.8, 5.3 to 6.2)"
            ),
        },
    ),
)
def test_stress_cost_table_matches_the_router(row):
    rides, lts3, lts4 = stress_page.COST_TABLE[row]
    for ride in rides:
        code3, code4 = calm_range(*ride)
        assert all(map(near, lts3 + lts4, code3 + code4)), (ride, code3, code4)


def test_calm_miles_figure_matches_the_router():
    lo, hi = how_fig.CALM_MILES_DRAWN["default_lts4"]
    code = calm_range("default", None)[1]
    assert near(lo, code[0]) and near(hi, code[1])
    stop = intersections.STOPPED_CROSSING_FT[4] / MILE_FT
    assert near(how_fig.CALM_MILES_DRAWN["stop_lts4"], stop)


def fmt(lo: float, hi: float, two: bool = False) -> str:
    if lo == hi:
        return f"{lo:g}"
    return f"{lo:.2f} to {hi:.2f}" if two else f"{lo:g} to {hi:g}"


def test_the_cost_tables_are_what_the_pages_draw():
    costs = figure("routing", "fig-costs")
    for row, (_, lts3, lts4) in routing_page.COSTS_DRAWN.items():
        assert f">{row}<" in costs.replace("&#x27;", "'")
        assert (
            f"LTS 3: {fmt(*lts3, two=True)}<" in costs
            and f"LTS 4: {fmt(*lts4, two=True)}<" in costs
        ), row
    bars = figure("stress", "fig-ride-costs")
    for row, (_, lts3, lts4) in stress_fig.RIDE_COSTS_DRAWN.items():
        assert f">{row}<" in bars and f"LTS 3: {lts3:g}<" in bars and f"LTS 4: {lts4:g}<" in bars, (
            row
        )
    table = re.search(r"<caption>Calm miles per mile.*?</table>", page("stress"), re.S).group(0)
    for row, (_, lts3, lts4) in stress_page.COST_TABLE.items():
        assert re.search(
            rf">{re.escape(row)}</th><td>{fmt(*lts3)}</td><td>{fmt(*lts4)}\b", table
        ), row
    calm_fig = figure("how-it-works", "fig-calm-miles")
    lo, hi = how_fig.CALM_MILES_DRAWN["default_lts4"]
    assert (
        f"{lo} to {hi} calm miles" in calm_fig
        and f"{how_fig.CALM_MILES_DRAWN['stop_lts4']} calm mile" in calm_fig
    )


# ---- the traffic slider (ride-types fig-starts, fig-notches, fig-weights; routing fig-slider) ----


def test_slider_starts_match_the_presets():
    for (name, carrying), drawn in ride_types.STARTS_DRAWN.items():
        assert presets.stress_start(name, carrying) == drawn, name
    starts = figure("ride-types", "fig-starts")
    for drawn in set(ride_types.STARTS_DRAWN.values()):
        assert f" {drawn}." in starts or f" {drawn}," in starts, drawn


def test_slider_notches_match_the_presets():
    assert tuple(v for v, _ in ride_types.NOTCHES) == presets.STRESS_NOTCHES
    notches = figure("ride-types", "fig-notches")
    for value, name in ride_types.NOTCHES:
        assert f"{name} at {value}" in notches


def test_slider_curve_matches_the_presets():
    for position, drawn in routing_page.SLIDER_USE_ROADS.items():
        assert near(drawn, presets.use_roads_for(position)), position
    for position, drawn in routing_page.SLIDER_CALM_RATE.items():
        assert near(drawn, presets.calm_rate_for(position)), position
    slider = figure("routing", "fig-slider")
    for position, drawn in routing_page.SLIDER_CALM_RATE.items():
        assert f"at {position} {drawn:g}" in slider or f"at {position} it is {drawn:g}" in slider, (
            position
        )
    assert "0.10 at 70" in slider and "0 at 80" in slider


def test_exposure_weights_match_the_presets():
    for label, (rides, weights) in ride_types.WEIGHTS_DRAWN.items():
        for name in rides:
            e = presets.exposure_for(name)
            assert (e.lts2, e.lts3, e.lts4, e.avoid) == weights, (label, name)
    drawn = figure("ride-types", "fig-weights")
    for label, (_, (l2, l3, l4, avoid)) in ride_types.WEIGHTS_DRAWN.items():
        assert label in drawn
        assert f"LTS 2 {l2:g}" in drawn or f"LTS 2 at {l2:g}" in drawn, label
        assert f"LTS 3 {l3:g}, LTS 4 {l4:g}, Avoid {avoid:g}" in drawn, label


# ---- Fast's minutes to save (ride-types fig-fast-busy) ----------------------------------------


def fast_needed_min(miles: float) -> float:
    """Minutes a more direct route must save to add one unbroken LTS 4 run
    (`presets.fast_direct_reading`)."""
    free_s = presets.FAST_DIRECT_RUN_S_PER_MILE[0] * presets.FAST_DIRECT_LTS4_M / MILE_M
    asked_s = presets._busy_run_s(miles * MILE_M)
    return (presets.FAST_DIRECT_SAVES_S + max(0.0, asked_s - free_s)) / 60


def test_fast_busy_table_matches_the_presets():
    for miles, minutes in ride_types.FAST_BUSY_DRAWN.items():
        assert near(minutes, fast_needed_min(miles)), miles
    assert tuple(r / 60 for r in presets.FAST_DIRECT_RUN_S_PER_MILE) == ride_types.FAST_BUSY_RATES
    assert ride_types.FAST_BUSY_WEIGHTS == {
        "LTS 4.5": presets.FAST_DIRECT_HALF_WEIGHT,
        "Avoid": presets.FAST_DIRECT_AVOID_WEIGHT,
    }
    assert presets.FAST_DIRECT_LTS4_M == pytest.approx(MILE_M / 4)


def test_fast_busy_curve_is_drawn_from_the_presets():
    drawn = figure("ride-types", "fig-fast-busy")
    for rate in ride_types.FAST_BUSY_RATES:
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
    assert routing_fig.JUNCTION_FT == code
    drawn = figure("routing", "fig-junction")
    for feet in code.values():
        assert f">{feet:,.0f} ft [" in drawn, feet


def test_rated_junction_costs_match_the_model():
    for level, drawn in routing_page.RATED_DRAWN.items():
        if level == "2, give way":
            feet = intersections.rater_cost_ft(2.0, give_way=True)
        else:
            feet = intersections.rater_cost_ft(float(level))
        assert near(drawn, feet / MILE_FT), level
    drawn = figure("routing", "fig-junction-rated")
    for miles in routing_page.RATED_DRAWN.values():
        assert f">{miles:g} calm mi [" in drawn, miles


def test_junction_cost_bars_match_the_model():
    code = {
        "signal, LTS 3": intersections.SIGNALISED_CROSSING_FT[3],
        "signal, LTS 4": intersections.SIGNALISED_CROSSING_FT[4],
        "stop, LTS 3": intersections.STOPPED_CROSSING_FT[3],
        "stop, LTS 4": intersections.STOPPED_CROSSING_FT[4],
        "hardest": intersections.MAX_CROSSING_FT,
    }
    for key, drawn in stress_page.JUNCTION_COSTS_MI.items():
        assert near(drawn, code[key] / MILE_FT), key
    assert near(stress_page.JUNCTION_MARKERS_MI["orange"], intersections.ORANGE_MIN_FT / MILE_FT)
    assert near(stress_page.JUNCTION_MARKERS_MI["red"], intersections.RED_MIN_FT / MILE_FT)
    drawn = figure("stress", "fig-junction-costs")
    for miles in stress_page.JUNCTION_COSTS_MI.values():
        assert f" {miles:.2f}," in drawn or f"up to {miles:g}." in drawn, miles
    for miles in stress_page.JUNCTION_MARKERS_MI.values():
        assert f"from {miles:.2f}" in drawn, miles


# ---- ice (routing fig-ice) --------------------------------------------------------------------


def test_ice_weights_match_the_code():
    assert routing_page.ICE_DRAWN == ice_spots.LEVELS
    assert routing_page.ICE_REPORT == {
        "minutes": winter_reports.LEVEL_S[5] / 60,
        "halving_days": winter_reports.HALF_LIFE_DAYS,
        "gone_days": winter_reports.CURRENT_DAYS,
    }
    drawn = figure("routing", "fig-ice")
    for weight in routing_page.ICE_DRAWN.values():
        assert f">× {weight:g}<" in drawn, weight
    assert f"{routing_page.ICE_REPORT['minutes']} min, halving daily" in drawn
    assert f"day {routing_page.ICE_REPORT['gone_days']}: gone" in drawn


# ---- Mass Ride (mass-ride fig-formula, fig-length, fig-hold, fig-need) -------------------------


def test_flow_formula_matches_the_code():
    f = mass_ride.FORMULA_DRAWN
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
    for (riders, lanes), (feet, metres) in mass_ride.LENGTH_FT_M.items():
        length = flow.group_length_m(riders, lanes * flow.LANE_WIDTH_M)
        assert near(feet, length / FOOT_M, tol=5) and near(metres, length), (riders, lanes)
    for (riders, lanes), miles in mass_ride.LENGTH_MI.items():
        assert near(miles, flow.group_length_m(riders, lanes * flow.LANE_WIDTH_M) / MILE_M), (
            riders,
            lanes,
        )
    drawn = figure("mass-ride", "fig-length")
    for (riders, _), (feet, metres) in mass_ride.LENGTH_FT_M.items():
        assert f"{riders}: {feet:,} ft [{metres} m]" in drawn
    for (riders, _), miles in mass_ride.LENGTH_MI.items():
        assert f"{miles} mi at {riders:,}" in drawn


def test_junction_hold_matches_the_code():
    for (riders, lanes), minutes in mass_ride.HOLD_DRAWN.items():
        length = flow.group_length_m(riders, lanes * flow.LANE_WIDTH_M)
        assert near(minutes, length / flow.CRUISE_PACE_MS / 60), (riders, lanes)
    assert mass_ride.HOLD_MAX_MIN == mass_route.HOLD_MINUTES
    drawn = figure("mass-ride", "fig-hold")
    for minutes in mass_ride.HOLD_DRAWN.values():
        assert f">{minutes} min<" in drawn
    assert f">{mass_ride.HOLD_MAX_MIN} min (proposed)<" in drawn


def test_ride_need_matches_the_code():
    for riders, need in mass_ride.NEED_DRAWN.items():
        assert mass_route.need_per_min(riders) == need
    assert (mass_route.RIDE_SIZE_MIN, mass_route.RIDE_SIZE_MAX) == tuple(mass_ride.NEED_DRAWN)
    for lanes, (carries, past) in mass_ride.NEED_LANES.items():
        code = flow.level_riders_per_min(lanes * flow.LANE_WIDTH_M)
        assert near(carries, code, tol=2 * lanes), lanes
        assert past == carries * mass_route.HOLD_MINUTES
    drawn = figure("mass-ride", "fig-need")
    assert f"riders ÷ {mass_route.HOLD_MINUTES}" in drawn
    assert "One 11 ft lane carries 100" in drawn and "Two lanes carry 200" in drawn
    for riders, need in mass_ride.NEED_DRAWN.items():
        assert (
            f"{need} a minute for {riders:,} riders" in drawn or f"{need} for {riders:,}" in drawn
        )


# ---- Mountain Goat's climb budget (trails fig-goat-budget) ------------------------------------


def test_goat_budget_matches_the_code():
    g = trails_fig.GOAT_BUDGET_DRAWN
    per_mile_ft = core_routing.CLIMB_PER_EXTRA_M * MILE_M / FOOT_M
    assert near(g["ft_per_mi"], per_mile_ft)
    ratio = presets.seek_distance_ratio(presets.PRESETS["mountain-goat"].hills)
    assert g["ratio"] == ratio and g["longest_mi"] == g["direct_mi"] * ratio
    drawn = figure("trails", "fig-goat-budget")
    assert (
        f"at least {g['climb_ft']} ft" in drawn
        and f"{g['ft_per_mi']} ft for each extra mile" in drawn
    )


@pytest.mark.xfail(
    strict=True,
    reason="trails.html fig-goat-budget: 3 extra miles must add 237.6 ft "
    "(core.routing.CLIMB_PER_EXTRA_M), shown as 237",
)
def test_goat_budget_total_climb_matches_the_code():
    g = trails_fig.GOAT_BUDGET_DRAWN
    need_ft = core_routing.CLIMB_PER_EXTRA_M * (g["detour_mi"] - g["direct_mi"]) * MILE_M / FOOT_M
    assert near(g["climb_ft"], need_ft)
