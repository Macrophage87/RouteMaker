"""Mass Ride routing by road capacity (`routemaker.mass_route`, `core.routing.choose_by_capacity`),
the answer's `mass_capacity` and the assistants' tool's reading of it.

Pure: no router, no database.
"""

from __future__ import annotations

import importlib.util
import math
import sys
from pathlib import Path

import pytest

from core import dedodge, routing
from routemaker import flow, mass_route

MILE = 1609.344
# The width of a road carrying `rpm` riders a minute on the level.
PER_M = flow.level_riders_per_min(1.0)


def width_for(rpm: float) -> float:
    return rpm / PER_M


def road(metres: float, rpm: float | None, note: str | None = None, name: str | None = None):
    return (metres, None if rpm is None else width_for(rpm), note, name)


# ---- The price ---------------------------------------------------------------------------------


def test_the_need_is_the_ride_size_over_a_five_minute_hold_as_the_chart_draws_it():
    assert mass_route.need_per_min(500) == 100
    assert mass_route.need_per_min(510) == 102
    assert mass_route.need_per_min(2000) == 400
    assert mass_route.fit_ride_size(None) == 500
    assert mass_route.fit_ride_size(50) == 100
    assert mass_route.fit_ride_size(9000) == 2000


def test_a_road_wide_enough_for_the_ride_costs_nothing():
    priced = mass_route.price([road(2000, 200)], 500)
    assert priced.total_s == 0
    assert priced.below_need_m == 0
    assert priced.narrowest_riders_per_min == pytest.approx(200)


def test_a_road_too_narrow_for_the_ride_costs_its_time_at_cruise_times_the_shortfall():
    priced = mass_route.price([road(1000, 50)], 500)  # need 100, carries 50: twice too narrow
    assert priced.narrow_s == pytest.approx(1000 / flow.CRUISE_PACE_MS * 1.0)
    assert priced.below_need_m == 1000
    # The same road is fine for 200 riders (need 40): "fine for 100 riders and a problem for
    # 1,500" (PLAN item 128).
    assert mass_route.price([road(1000, 50)], 200).narrow_s == 0
    # The shortfall is capped, and a stretch marked Avoid pays the cap.
    capped = mass_route.price([road(100, 1)], 500).narrow_s
    assert capped == pytest.approx(100 / flow.CRUISE_PACE_MS * mass_route.NARROW_RATIO_CAP)
    avoid = mass_route.price([(100, None, "avoid")], 500)
    assert avoid.narrow_s == pytest.approx(capped)
    assert avoid.narrowest_riders_per_min == 0
    # Not known (untraced, outside DC): no price either way.
    assert mass_route.price([(100, None, "untraced"), (100, None, "outside_dc")], 500).total_s == 0


def test_a_change_of_capacity_costs_the_square_of_its_size_and_stepping_down_more():
    down = mass_route.price([road(500, 200), road(500, 100)], 500)
    up = mass_route.price([road(500, 100), road(500, 200)], 500)
    assert down.transitions == up.transitions == 1
    assert down.transition_s == pytest.approx(mass_route.STEP_DOWN_S * 0.25)
    assert up.transition_s == pytest.approx(mass_route.STEP_UP_S * 0.25)
    # Halving costs four times what a quarter drop costs (item 123).
    quarter = mass_route.price([road(500, 200), road(500, 150)], 500)
    assert down.transition_s == pytest.approx(4 * quarter.transition_s)
    # A steady road and a small wobble cost nothing; a junction's few metres are not a change.
    assert mass_route.price([road(500, 200), road(500, 190)], 500).transitions == 0
    assert mass_route.price([road(500, 200), road(10, 100), road(500, 200)], 500).transitions == 0


def test_a_route_that_keeps_narrowing_and_widening_scores_worse_than_a_steady_one():
    steady = mass_route.price([road(300, 150)] * 4, 500)
    wobbly = mass_route.price([road(300, 150), road(300, 300)] * 2, 500)
    assert steady.narrowest_riders_per_min == wobbly.narrowest_riders_per_min
    assert wobbly.total_s > steady.total_s


def test_the_change_price_grows_with_the_ride_size_between_half_and_three_times():
    pair = [road(500, 400), road(500, 200)]
    small = mass_route.price(pair, 100).transition_s
    base = mass_route.price(pair, 500).transition_s
    big = mass_route.price(pair, 2000).transition_s
    assert small == pytest.approx(base * 0.5)
    assert big == pytest.approx(base * 3.0)


def test_the_narrow_stretches_merge_on_one_street_and_name_it():
    stretches = [
        road(300, 200, name="16th St NW"),
        road(200, 60, name="P St NW"),
        road(100, 40, name="P St NW"),
        road(300, 200, name="16th St NW"),
        (80, None, "avoid", "Bridge"),
    ]
    rows = mass_route.narrow_stretches(stretches, 100)
    assert rows == [
        {"from_m": 300, "to_m": 600, "street": "P St NW", "riders_per_min": 40, "avoid": False},
        {"from_m": 900, "to_m": 980, "street": "Bridge", "riders_per_min": 0, "avoid": True},
    ]


# ---- The corker load, held to the front end's (frontend/src/lib/corkerLoad.test.ts) ----------

PACE = 7 * 0.44704
LEVEL_22FT = 197.98
G = (500 / (LEVEL_22FT / 60)) * PACE


def junction(m, corkers=True, street=None, oneway=None, **extra):
    return {
        "m": m,
        "street": street or f"{round(m)} St",
        "control": "signal",
        "corkers_needed": corkers,
        "oneway": oneway,
        **extra,
    }


def profile_with(crossings, length=3 * MILE, **extra):
    n = round(length / 30) + 1
    m = [min(i * 30, length) for i in range(n)]
    body = {
        "m": m,
        "level_riders_per_min": [LEVEL_22FT] * n,
        "flow": {"cruise_pace_ms": PACE, "default_level_riders_per_min": LEVEL_22FT},
        "unchecked": [],
        "crossings": crossings,
        "crossings_complete": None if crossings is None else True,
    }
    body.update(extra)
    return body


def test_corkers_per_junction_as_the_front_end_counts_them():
    assert mass_route.corkers_for({"control": "signal"}) == 2
    assert mass_route.corkers_for({"control": "signal", "oneway": True}) == 1
    assert mass_route.corkers_for({"control": "signal", "oneway": True, "divided": True}) == 2
    assert mass_route.corkers_for({"control": "stop", "approach_lanes": 2}) == 4
    assert mass_route.corkers_for({"control": "stop", "oneway": True, "approach_lanes": 3}) == 3
    assert mass_route.corkers_for({"control": "stop", "approach_lanes": None}) == 2
    assert mass_route.corkers_for({"control": "signal", "approach_lanes": 3}) == 2


def test_the_headline_is_the_most_held_at_once_times_two():
    four = mass_route.corker_load(profile_with([junction(1000), junction(1400)]), 3 * MILE, 500)
    assert four["most_at_once"] == 4
    assert four["most_at_once_m"] == 1400
    assert four["headline"] == 8
    three = mass_route.corker_load(
        profile_with([junction(1000, oneway=True), junction(1200)]), 3 * MILE, 500
    )
    assert three["headline"] == 6
    apart = mass_route.corker_load(
        profile_with([junction(1000), junction(1000 + G + 5)]), 3 * MILE, 500
    )
    assert apart["headline"] == 4
    none = mass_route.corker_load(profile_with([]), 3 * MILE, 500)
    assert none["headline"] == 0
    assert none["most_at_once_m"] is None


def test_a_group_longer_than_the_route_holds_every_junction_at_its_end():
    total = 600
    profile = profile_with(
        [junction(100), junction(300), junction(500, street="One Way", oneway=True)], total
    )
    load = mass_route.corker_load(profile, total, 2000)
    assert load["most_at_once"] == 5
    assert load["headline"] == 10
    assert [j["corkers"] for j in load["junctions"]] == [2, 2, 1]


def test_a_partial_or_unchecked_list_is_at_least_and_not_checked_is_none():
    partial = profile_with([junction(1000)], crossings_complete=False)
    assert mass_route.corker_load(partial, 3 * MILE, 500)["at_least"] is True
    gap = profile_with([junction(1000)], unchecked=[{"from_m": 3000, "to_m": 3500}])
    assert mass_route.corker_load(gap, 3 * MILE, 500)["at_least"] is True
    assert (
        mass_route.corker_load(profile_with([junction(1000)]), 3 * MILE, 500)["at_least"] is False
    )
    assert mass_route.corker_load(profile_with(None), 3 * MILE, 500) is None
    older = profile_with([junction(1000)], flow={})
    assert mass_route.corker_load(older, 3 * MILE, 500) is None


def test_the_constants_match_the_front_ends():
    lib = Path(__file__).resolve().parents[1] / "frontend" / "src" / "lib"
    dials = (lib / "dials.ts").read_text()
    chart = (lib / "profileChart.ts").read_text()
    assert f"RIDE_SIZE_MIN = {mass_route.RIDE_SIZE_MIN};" in dials
    assert "RIDE_SIZE_MAX = 2_000;" in dials and mass_route.RIDE_SIZE_MAX == 2000
    assert f"RIDE_SIZE_DEFAULT = {mass_route.RIDE_SIZE_DEFAULT};" in dials
    assert f"RIDE_HOLD_MINUTES = {mass_route.HOLD_MINUTES};" in chart
    assert f"ROTATION_FACTOR = {mass_route.ROTATION_FACTOR};" in chart


# ---- The route choice ----------------------------------------------------------------------


def trip(cost: float, name: str) -> dict:
    return {"summary": {"cost": cost}, "legs": [{"shape": name}], "name": name}


@pytest.fixture
def stretches_of(monkeypatch):
    found: dict[str, list | None] = {}

    def fake(variant, costing, one, when, deadline, traces=None, names=False):
        value = found[one["name"]]
        if isinstance(value, Exception):
            raise value
        return value

    monkeypatch.setattr(routing, "capacity_stretches", fake)
    monkeypatch.setattr(routing, "prefetch_traces", lambda *a, **k: None)
    return found


def choose(trips, riders=500, hill=lambda t: 0.0):
    deadline = routing.Deadline(math.inf, 10)
    return routing.choose_by_capacity(trips, hill, riders, "no_trail", {}, "now", deadline, None)


def test_a_wider_alternative_wins_where_the_routers_own_is_too_narrow_for_the_ride(stretches_of):
    stretches_of["own"] = [road(2000, 60)]
    stretches_of["wide"] = [road(2200, 200)]
    chosen, info = choose([trip(1000, "own"), trip(1100, "wide")])
    assert chosen == 1
    assert info["chosen"] == 1
    assert [row["route"] for row in info["routes_weighed"]] == [0, 1]
    assert info["routes_weighed"][1]["capacity_s"] == 0


def test_a_stretch_outside_dc_is_measured_not_priced():
    assert mass_route.OUTSIDE_DC_NOTE == routing.STRETCH_OUTSIDE_DC
    out = mass_route.price([road(1000, None, routing.STRETCH_OUTSIDE_DC)], 500)
    assert out.outside_m == 1000 and out.total_s == 0
    assert mass_route.price([road(1000, None, routing.STRETCH_UNTRACED)], 500).outside_m == 0


def test_a_route_that_stays_in_dc_wins_whatever_its_price(stretches_of):
    # The owner, 2026-10-29: "Don't leave DC on a mass ride." The router's own route crosses into
    # Maryland; the alternative stays in DC on a street far too narrow for 1500 riders, and wins.
    stretches_of["out"] = [road(1500, 400), road(1500, None, routing.STRETCH_OUTSIDE_DC)]
    stretches_of["in"] = [road(3000, 60)]
    chosen, info = choose([trip(1000, "out"), trip(1400, "in")], riders=1500)
    assert chosen == 1
    assert [row["outside_dc_m"] for row in info["routes_weighed"]] == [1500, 0]


def test_a_few_metres_over_the_line_decide_nothing(stretches_of):
    stretches_of["own"] = [road(2000, 400), road(20, None, routing.STRETCH_OUTSIDE_DC)]
    stretches_of["narrow"] = [road(2000, 60)]
    assert choose([trip(1000, "own"), trip(1000, "narrow")], riders=1500)[0] == 0


def test_the_ride_size_decides_the_same_two_routes(stretches_of):
    stretches_of["own"] = [road(2000, 60)]
    stretches_of["wide"] = [road(2200, 200)]
    # 200 riders need 40 a minute: the narrow road carries them, and the router's own stays.
    assert choose([trip(1000, "own"), trip(1100, "wide")], riders=200)[0] == 0
    assert choose([trip(1000, "own"), trip(1100, "wide")], riders=1500)[0] == 1


def test_the_climbing_still_counts(stretches_of):
    stretches_of["own"] = [road(2000, 200)]
    stretches_of["hilly"] = [road(2000, 200)]
    hills = {"own": 0.0, "hilly": 500.0}
    chosen, _ = choose([trip(1000, "own"), trip(900, "hilly")], hill=lambda t: hills[t["name"]])
    assert chosen == 0


def test_an_unreadable_route(stretches_of):
    # The router's own unreadable: the caller chooses as before.
    stretches_of["own"] = None
    stretches_of["wide"] = [road(2000, 200)]
    assert choose([trip(1000, "own"), trip(900, "wide")]) == (0, None)
    # An alternative unreadable, or out of time: passed over.
    stretches_of["own"] = [road(2000, 60)]
    stretches_of["wide"] = routing.DeadlineExceeded()
    chosen, info = choose([trip(1000, "own"), trip(900, "wide")])
    assert chosen == 0
    assert [row["route"] for row in info["routes_weighed"]] == [0]


def test_the_answers_summary():
    stretches = [road(1000, 200, name="Pennsylvania Ave"), road(400, 60, name="C St SE")]
    body = routing._mass_capacity(
        stretches, profile_with([junction(500)], 1400), 1400, 500, {"chosen": 0}
    )
    assert body["need_riders_per_min"] == 100
    assert body["narrowest_riders_per_min"] == 60
    assert body["narrowest_m"] == 1000
    assert body["below_need_m"] == 400
    assert body["capacity_changes"] == 1
    assert body["narrow_stretches"][0]["street"] == "C St SE"
    assert body["corkers"]["headline"] == 4
    assert body["choice"] == {"chosen": 0}


def test_the_api_takes_the_ride_size_and_describes_the_summary():
    from core import api

    assert "ride_size" in api.RouteIn.model_fields
    assert "mass_capacity" in api.RouteOut.model_fields
    body = routing._mass_capacity(
        [road(400, 60)], profile_with([junction(100)], 400), 400, 500, None
    )
    api.MassCapacityOut.model_validate(body)


@pytest.mark.django_db
def test_the_api_chooses_each_leg_of_a_ride_with_a_stop_by_capacity(monkeypatch, segment_schemas):
    """The R7 panel, Mass Ride 2 and 7, through the planner: a ride with a stop had
    `choice: null` and the router's own route. The second leg has a wider alternative, which
    1,500 riders take and 200 do not; `hills_avoid` says the group's hill price, not a rider's."""
    from django.test import Client
    from test_avoid_junctions import DETOUR, trace_for
    from test_route_api import VERTICES, route_answer
    from test_route_api import post as plan

    first, second = VERTICES[:2], VERTICES[1:]
    way_round = DETOUR[1:]
    wide_shape = route_answer([(way_round, 1.9, [])])["trip"]["legs"][0]["shape"]

    def costed(answer: dict, cost: float) -> dict:
        answer["trip"]["summary"]["cost"] = cost
        for leg in answer["trip"]["legs"]:
            leg["summary"]["cost"] = cost / len(answer["trip"]["legs"])
        return answer

    asked: list[dict] = []

    def router(url, payload, timeout):
        endpoint = url.rsplit("/", 1)[1]
        if endpoint == "trace_attributes":
            return trace_for(payload)
        if endpoint == "locate":
            return []
        if endpoint != "route":
            return {}
        asked.append(payload)
        if len(payload["locations"]) == 3:
            return costed(route_answer([(first, 0.9, []), (second, 1.7, [])]), 600.0)
        if abs(payload["locations"][0]["lon"] - first[0][0]) < 1e-6:
            return costed(route_answer([(first, 0.9, [])]), 200.0)
        answer = costed(route_answer([(second, 1.7, [])]), 400.0)
        if "alternates" in payload:
            answer["alternates"] = [
                {"trip": costed(route_answer([(way_round, 1.9, [])]), 430.0)["trip"]}
            ]
        return answer

    def stretches(variant, costing, one, when, deadline, traces=None, names=False):
        wide = all(leg["shape"] == wide_shape for leg in one["legs"])
        return [road(_length_m(one), 400 if wide else 60)]

    def _length_m(one: dict) -> float:
        return 1000.0 * sum(float(leg["summary"]["length"]) for leg in one["legs"])

    monkeypatch.setattr(routing, "_transport", router)
    monkeypatch.setattr(routing, "capacity_stretches", stretches)
    points = [list(VERTICES[0]), list(VERTICES[1]), list(VERTICES[-1])]
    body = {"points": points, "preset": "mass-ride"}
    big = plan(Client(), {**body, "ride_size": 1500}).json()
    choice = big["mass_capacity"]["choice"]
    assert choice is not None, big["mass_capacity"]
    assert [(row["leg"], row["chosen"]) for row in choice["legs"]] == [(0, 0), (1, 1)]
    assert choice["chosen"] == 1
    assert big["distance_m"] == pytest.approx(2800.0, abs=1.0)
    assert big["hills_avoid"]["priced"] == "group"
    # Asked leg by leg, each between two of the plan's points, with alternates.
    by_leg = [one for one in asked if len(one["locations"]) == 2 and "alternates" in one]
    assert len(by_leg) == 2
    asked.clear()
    small = plan(Client(), {**body, "ride_size": 200}).json()
    assert small["mass_capacity"]["choice"]["chosen"] == 0
    assert small["distance_m"] == pytest.approx(2600.0, abs=1.0)


# ---- The assistants' tool ------------------------------------------------------------------


def _mcp():
    if "routemaker_mcp" in sys.modules:
        return sys.modules["routemaker_mcp"]
    path = Path(__file__).resolve().parents[1] / "mcp" / "routemaker_mcp.py"
    spec = importlib.util.spec_from_file_location("routemaker_mcp", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules["routemaker_mcp"] = module
    spec.loader.exec_module(module)
    return module


def test_the_tool_says_the_capacity_and_corkers_in_miles():
    mcp = _mcp()
    body = routing._mass_capacity(
        [road(1609.344, 200, name="A St"), road(1609.344, 60, name="B St")],
        profile_with([junction(500)], 2 * MILE),
        2 * MILE,
        500,
        None,
    )
    said = mcp.mass_capacity({"mass_capacity": body})
    assert said["needs_riders_per_min"] == 100
    assert said["miles_below_need"] == 1.0
    assert said["narrow_stretches"][0] == {
        "from_mi": 1.0,
        "to_mi": 2.0,
        "street": "B St",
        "riders_per_min": 60,
    }
    assert said["corkers"]["about"] == 4
    assert said["corkers"]["junctions"][0]["street"] == "500 St"
    assert mcp.mass_capacity({"mass_capacity": None}) is None
    assert "ride_size" in mcp.PASSED_OPTIONS


def test_the_tools_link_carries_the_ride_size_on_a_mass_ride_only():
    mcp = _mcp()
    dials = {"stress": 0, "hills": -95}
    link = mcp.plan_fragment(
        [(-77.0, 38.9), (-77.01, 38.91)], [], "mass-ride", dials, {"ride_size": 1200}
    )
    assert "riders=1200" in link
    other = mcp.plan_fragment(
        [(-77.0, 38.9), (-77.01, 38.91)], [], "default", dials, {"ride_size": 1200}
    )
    assert "riders=" not in other


# ---- The answer, through the API -------------------------------------------------------------


@pytest.mark.django_db
class TestTheAnswer:
    @pytest.fixture
    def planned(self, monkeypatch, segment_schemas):
        from django.test import Client
        from test_avoid_junctions import PlanRouter, body_for
        from test_route_api import post as plan

        monkeypatch.setattr(routing, "_transport", PlanRouter(detour_cost=600.0))
        return lambda preset, **extra: plan(Client(), {**body_for(preset), **extra}).json()

    def test_the_api_chooses_the_wider_alternative_for_a_big_ride_only(
        self, monkeypatch, segment_schemas
    ):
        """Through the planner, not the choice alone: the router offers its own route (too
        narrow for 1500 riders) and a wider alternative; the plan rides the wider one for 1500
        and keeps the router's own for 200 (the v0.15.0 end review: nothing tested the plan)."""
        from django.test import Client
        from test_avoid_junctions import DETOUR, body_for, trace_for
        from test_route_api import VERTICES, route_answer
        from test_route_api import post as plan

        own_shape = route_answer([(VERTICES, 2.2, [])])["trip"]["legs"][0]["shape"]

        def router(url, payload, timeout):
            endpoint = url.rsplit("/", 1)[1]
            if endpoint == "trace_attributes":
                return trace_for(payload)
            if endpoint == "locate":
                return []
            answer = route_answer([(VERTICES, 2.2, [])])
            answer["trip"]["summary"]["cost"] = 500.0
            if "alternates" in payload:
                wide = route_answer([(DETOUR, 2.4, [])])["trip"]
                wide["summary"]["cost"] = 560.0
                answer["alternates"] = [{"trip": wide}]
            return answer

        def stretches(variant, costing, one, when, deadline, traces=None, names=False):
            narrow = one["legs"][0]["shape"] == own_shape
            return [road(2200, 60 if narrow else 400)]

        monkeypatch.setattr(routing, "_transport", router)
        monkeypatch.setattr(routing, "capacity_stretches", stretches)
        big = plan(Client(), {**body_for("mass-ride"), "ride_size": 1500}).json()
        small = plan(Client(), {**body_for("mass-ride"), "ride_size": 200}).json()
        assert big["mass_capacity"]["choice"]["chosen"] == 1, big["mass_capacity"]
        assert small["mass_capacity"]["choice"]["chosen"] == 0, small["mass_capacity"]
        assert big["geometry"] != small["geometry"]

    def test_a_mass_ride_with_a_point_outside_dc_is_refused_and_says_why(self, planned):
        # The owner, 2026-10-29: "Don't leave DC on a mass ride", then: refuse points outside DC.
        from test_avoid_junctions import body_for

        inside = body_for("mass-ride")["points"]
        arlington = [-77.0910, 38.8800]
        refused = planned("mass-ride", points=[inside[0], arlington])
        assert refused.get("code") == "mass_ride_outside_dc", refused
        assert refused["error"] == routing.MASS_RIDE_OUTSIDE_DC
        assert (
            planned("default", points=[inside[0], arlington]).get("code") != "mass_ride_outside_dc"
        )
        assert "mass_capacity" in planned("mass-ride")

    def test_a_ride_replan_just_over_the_line_still_routes_back(self, planned):
        # The v0.15.0 review: a re-plan starts at the rider, who may be a few metres into
        # Maryland; refusing it would leave the ride no way back into DC.
        from test_avoid_junctions import body_for

        inside = body_for("mass-ride")["points"]
        over = planned("mass-ride", points=[[-77.0910, 38.8800], inside[-1]], ride_replan=True)
        assert over.get("code") != "mass_ride_outside_dc", over

    def test_a_mass_ride_says_its_capacity_for_the_ride_size_and_no_other_does(self, planned):
        body = planned("mass-ride")["mass_capacity"]
        assert body["riders"] == 500 and body["need_riders_per_min"] == 100
        assert planned("mass-ride", ride_size=1200)["mass_capacity"]["need_riders_per_min"] == 240
        assert planned("default")["mass_capacity"] is None
        assert planned("default", ride_size=1200)["mass_capacity"] is None


def test_each_junction_says_when_its_hold_ends_so_an_assistant_can_count_again():
    """The owner, 2026-11-10: "allow a triage of roads for corking, Basically ask to not cork
    some lower stress roads"; the assistants' tool adds the holds up again without the junctions
    left out (mcp `corker_plan`)."""
    mcp = _mcp()
    crossings = [
        junction(1000, crossed_tier=4),
        junction(1400, crossed_tier=3, crossed_half=True),
        junction(3000, crossed_tier=3, street="Quiet St"),
    ]
    load = mass_route.corker_load(profile_with(crossings), 3 * MILE, 500)
    first = load["junctions"][0]
    assert first["exit_m"] == pytest.approx(1000 + G, abs=1) and first["lts"] == 4
    assert load["junctions"][1]["lts"] == 3.5
    # Every junction corked: the same figures as the site's.
    every = mcp.corker_plan(load, None, 3 * MILE)
    assert (every["about"], every["most"]) == (load["headline"], load["most_at_once"])
    assert every["held"][0][0] == 0 and every["held"][-1][1] == 3 * MILE
    # LTS 4 and up only: the two LTS 3 roads are left out, with the reason.
    calmer = mcp.corker_plan(load, {"from_lts": 4}, 3 * MILE)
    assert [j["m"] for j in calmer["kept"]] == [1000]
    assert {j["why"] for j in calmer["skipped"]} == {"below LTS 4"}
    assert calmer["about"] == 4 and calmer["most"] == 2
    # By name (any part, any case) and by mile; a skip that matches nothing is said.
    named = mcp.corker_plan(load, {"skip": ["quiet", 1000 / MILE, "Nowhere Rd"]}, 3 * MILE)
    assert [j["m"] for j in named["kept"]] == [1400]
    assert named["unmatched"] == ["Nowhere Rd"]
    # The tool's answer keeps the site's count beside the triaged one.
    body = {"corkers": load}
    said = mcp.mass_capacity({"mass_capacity": body, "distance_m": 3 * MILE}, {"from_lts": 4})
    corkers = said["corkers"]
    assert corkers["about"] == 4 and corkers["about_corking_every_junction"] == load["headline"]
    assert [j["why"] for j in corkers["not_corked"]] == ["below LTS 4", "below LTS 4"]
    assert "twice the group's pace" in corkers["how"]


def test_a_junction_near_the_end_is_counted_again_as_the_site_counts_it():
    mcp = _mcp()
    total = 3 * MILE
    load = mass_route.corker_load(profile_with([junction(total - 0.2)], total), total, 500)
    assert load["junctions"][0]["exit_m"] > total
    again = mcp.corker_plan(load, None, total)
    assert (again["about"], again["most"]) == (load["headline"], load["most_at_once"]) == (4, 2)
    # Holds that overlap by less than a metre still overlap.
    close = mass_route.corker_load(
        profile_with([junction(1000), junction(1000 + G - 0.3)]), total, 500
    )
    assert mcp.corker_plan(close, None, total)["most"] == close["most_at_once"] == 4


def test_a_skip_by_name_takes_whole_words_only():
    mcp = _mcp()
    load = {
        "junctions": [
            {"m": 100, "at_m": 100, "exit_m": 400, "street": "Park Street", "corkers": 2},
            {"m": 900, "at_m": 900, "exit_m": 1200, "street": "K Street", "corkers": 2},
        ],
        "rotation_factor": 2,
    }
    plan = mcp.corker_plan(load, {"skip": ["k street"]}, 2000)
    assert [j["street"] for j in plan["kept"]] == ["Park Street"]


# ---- The r5 residual panel of 2026-12-11, Mass Ride 1 and 2 ---------------------------------


def climb_profile(grade: float, rise_m: float, flat: int = 20) -> list[tuple[float, float]]:
    """A flat run, a steady climb of `rise_m` at `grade`, a flat run; samples every 30 m."""
    heights = [0.0] * flat
    for _ in range(round(rise_m / (grade * 30))):
        heights.append(heights[-1] + grade * 30)
    heights += [heights[-1]] * flat
    return [(i * 30.0, h) for i, h in enumerate(heights)]


def test_the_groups_hill_price_tells_a_pitch_from_a_steady_grade() -> None:
    """The rider's hill price at -95 cost 120 m of rise the same at 4% and at 8%; the ride's
    own flow model, with the steep-grade price, costs the 8% pitch far more."""
    from routemaker import steep_grades

    def group(grade: float, width: float | None) -> float:
        profile = climb_profile(grade, 120.0)
        cost = mass_route.hill_s(profile, [(profile[-1][0], width, None)], 500)
        return cost + steep_grades.penalty_s(profile)

    for width in (None, width_for(120), width_for(400)):
        assert group(0.081, width) > 3 * group(0.04, width), width
    # A steady 3.1% and 3.5% cost nearly the same, as the flow model says they carry.
    near = [mass_route.hill_s(climb_profile(g, 37.0), [], 500) for g in (0.031, 0.035)]
    assert abs(near[0] - near[1]) < 0.2 * near[0]
    # A road the grade takes below what the ride needs costs more than a wide one.
    profile = climb_profile(0.06, 60.0)
    narrow = mass_route.hill_s(profile, [(profile[-1][0], width_for(110), None)], 500)
    wide = mass_route.hill_s(profile, [(profile[-1][0], width_for(400), None)], 500)
    assert narrow > wide > 0
    # Flat costs nothing.
    assert mass_route.hill_s([(i * 30.0, 5.0) for i in range(40)], [], 500) == 0.0


def graded_trip(name: str, grade: float, samples: int = 60) -> dict:
    from core.dedodge import encode_polyline6

    heights = [0.0]
    for _ in range(samples):
        heights.append(heights[-1] + grade * routing.ELEVATION_INTERVAL_M)
    length_km = samples * routing.ELEVATION_INTERVAL_M / 1000.0
    shape = [(-77.06 + 0.0005 * i, 38.90) for i in range(samples + 1)]
    return {
        "name": name,
        "legs": [
            {
                "shape": encode_polyline6(shape),
                "elevation": heights,
                "summary": {"length": length_km, "time": 600.0, "cost": 600.0},
            }
        ],
        "summary": {"length": length_km, "time": 600.0, "cost": 600.0},
    }


def test_a_mass_ride_asks_once_round_the_steep_grades_every_route_has(monkeypatch) -> None:
    asked: list[dict] = []
    around = graded_trip("around", 0.01)

    def route(variant, request, deadline):
        asked.append(request)
        return {"trip": around}, False

    monkeypatch.setattr(routing, "_route", route)
    deadline = routing.Deadline(routing.clock() + 60, 10)
    request = {"locations": [], "alternates": 2, "exclude_locations": [{"lon": 0, "lat": 0}]}
    steep = [graded_trip("a", 0.07), graded_trip("b", 0.065)]
    assert routing.steep_candidate(steep, request, "standard", deadline) is around
    (payload,) = asked
    assert "alternates" not in payload
    excluded = payload["exclude_locations"]
    assert excluded[0] == {"lon": 0, "lat": 0} and len(excluded) > 5
    # Nothing asked where one route the router gave has no steep grade, or no time is left.
    asked.clear()
    flat = [graded_trip("a", 0.07), graded_trip("c", 0.01)]
    assert routing.steep_candidate(flat, request, "standard", deadline) is None
    late = routing.Deadline(routing.clock() + 1, 10)
    assert routing.steep_candidate(steep, request, "standard", late) is None
    assert asked == []


def test_the_capacity_choice_takes_the_route_round_a_pitch(stretches_of) -> None:
    """Trip C (Georgetown to Tenleytown): with the group's own hill price the longer route
    with no steep stretch wins over the shorter one up an 8% pitch."""
    pitch, steady = graded_trip("pitch", 0.085, 20), graded_trip("steady", 0.02, 85)
    pitch["summary"]["cost"] = 600.0
    steady["summary"]["cost"] = 900.0
    stretches_of["pitch"] = [road(600, 150)]
    stretches_of["steady"] = [road(2550, 150)]
    price = routing.HillPrice(mass_kg=90.0, flat_ms=2.7, hills=-95, use_hills=0.0, steep=True)
    deadline = routing.Deadline(math.inf, 10)

    def hill(one):
        return routing.mass_hill_s(
            one, price, 1.0, 500, lambda t: routing.capacity_stretches("", {}, t, "", deadline)
        )

    chosen, _info = choose([pitch, steady], hill=hill)
    assert chosen == 1


# ---- The R5 residual panel (2026-12-11): the price's unit, and a service way ridden through ----


def test_the_capacity_price_counts_in_router_cost_as_the_rest_of_the_score(stretches_of):
    # Mass Ride finding 5: the capacity price is seconds at cruise, the router's cost about
    # QUIET_COST_FACTOR times riding time. A wider route that saves more capacity seconds
    # than it adds riding time, scaled, wins; as plain seconds it lost.
    from core import refine

    stretches_of["own"] = [road(2000, 60)]
    stretches_of["wide"] = [road(2000, 200)]
    saved_s = mass_route.price(stretches_of["own"], 500).total_s
    assert saved_s > 0
    dearer = 1.5 * saved_s  # more than the plain seconds, less than the scaled ones
    assert saved_s < dearer < refine.QUIET_COST_FACTOR * saved_s
    chosen, info = choose([trip(1000, "own"), trip(1000 + dearer, "wide")])
    assert chosen == 1


def piece(metres: float, use: str = "road") -> routing.Piece:
    return routing.Piece(1, -77.0, 38.9, metres, use=use)


def test_a_service_way_ridden_through_is_found_and_one_at_an_end_is_not() -> None:
    # Mass Ride finding 4: Mount Vernon Square to Benning Rd, 93 m of service road between
    # New York Ave and K St, 200 m in.
    through = [piece(200.0), piece(50.0, "service_road"), piece(43.0, "service_road"), piece(900.0)]
    assert routing._mid_service(through, [4]) == [1, 2]
    # A drive-through ridden through, as the router's trace spells its use.
    drive = [piece(300.0), piece(40.0, "drive_through"), piece(300.0)]
    assert routing._mid_service(drive, [3]) == [1]
    # A station car park at the start, a park road at the end, a parking aisle at a stop.
    ends = [piece(80.0, "parking_aisle"), piece(900.0), piece(300.0, "service_road")]
    assert routing._mid_service(ends, [3]) == []
    legs = [piece(900.0), piece(60.0, "parking_aisle"), piece(60.0, "parking_aisle"), piece(900.0)]
    assert routing._mid_service(legs, [2, 2]) == []
    # The router's own "alley" is an Avoid road, priced as one already; a sidewalk is no
    # service way.
    assert routing._mid_service([piece(500.0), piece(90.0, "alley"), piece(500.0)], [3]) == []


def test_the_choice_reads_a_service_way_ridden_through_as_avoid(monkeypatch) -> None:
    pieces = [piece(200.0), piece(93.0, "service_road"), piece(900.0)]
    monkeypatch.setattr(routing, "_trace", lambda *a, **k: {"edges": []})
    monkeypatch.setattr(routing, "trace_reading", lambda trace: (pieces,))
    monkeypatch.setattr(routing, "classify", lambda p, when, roadway_only: [("2", "none")] * len(p))
    monkeypatch.setattr(routing, "_has_capacity_column", lambda schema: False)
    monkeypatch.setattr(routing, "_outside_dc", lambda p: False)
    deadline = routing.Deadline(math.inf, 10)
    found = routing.capacity_stretches("no_trail", {}, {"legs": [{"shape": "x"}]}, "now", deadline)
    assert [s[2] for s in found] == [None, routing.STRETCH_AVOID, None]
    assert found[1][1] is None and found[0][1] is not None
    # Priced as a stretch that carries nothing.
    assert mass_route.price(found, 500).below_need_m >= 93.0


# ---- The R7 panel (2026-12-11): stops and loops, the ride's own tail, what the answer says ----


def placed(metres: float, rpm: float, way: int, lon: float, lat: float = 38.9, name=None):
    return (metres, width_for(rpm), None, name, (way, lon, lat))


def lap() -> list[tuple]:
    """Mass Ride 1, in small: down a block of 11th St, round the park and down it again."""
    return [
        placed(120, 117, 1, -76.9920, name="11th St"),
        placed(160, 117, 2, -76.9900),
        placed(300, 117, 3, -76.9880, 38.901),
        placed(335, 117, 4, -76.9900, 38.902),
        placed(120, 117, 1, -76.9920, name="11th St"),
        placed(400, 117, 5, -76.9950),
    ]


def test_a_ride_that_comes_back_onto_its_own_tail_is_measured() -> None:
    group_m = flow.group_length_m(1000, width_for(117))
    assert group_m > 1500  # the report's "about 1.6 km long"
    found = mass_route.self_overlap(lap(), 1000)
    assert found["m"] == 120
    (run,) = found["runs"]
    assert (run["from_m"], run["to_m"], run["street"]) == (915, 1035, "11th St")
    assert run["gap_m"] == 915 and run["group_m"] == round(group_m)
    assert found["wait_s"] == pytest.approx((round(group_m) - 915) / flow.CRUISE_PACE_MS, abs=0.1)
    # A group of 100 on the same streets is 160 m long: its tail is long gone.
    assert mass_route.self_overlap(lap(), 100) == {"m": 0, "wait_s": 0, "runs": []}
    # Riding on along one street is no second pass, however short its pieces.
    along = [placed(3, 117, 1, -76.99200 - 0.00003 * i) for i in range(6)]
    assert mass_route.self_overlap(along, 1000)["m"] == 0
    # Stretches with no place (an older reading, an untraced leg) measure nothing.
    assert mass_route.self_overlap([road(500, 117), road(500, 117)], 1000)["m"] == 0


def test_the_groups_length_is_read_along_the_streets_it_has_just_ridden() -> None:
    # The r8 panel, Mass Ride 1: Lincoln Park, 1,000 riders. The lap is on streets that
    # carry about 115 a minute, and the block of 11th St ridden twice is four lanes: read
    # at that block's own width the group was about 470 m long, the 796 m gap passed, and
    # the measure said 0 with the head back on its own tail.
    wide = 400  # riders a minute on the four-lane block
    ridden = [
        placed(125, wide, 1, -76.9920, name="11th St"),
        placed(160, 115, 2, -76.9900),
        placed(300, 115, 3, -76.9880, 38.901),
        placed(211, 115, 4, -76.9900, 38.902),
        placed(125, wide, 1, -76.9920, name="11th St"),
        placed(400, 115, 5, -76.9950),
    ]
    at_block = flow.group_length_m(1000, width_for(wide))
    assert at_block < 796 < flow.group_length_m(1000, width_for(115))
    found = mass_route.self_overlap(ridden, 1000)
    assert found["m"] == 125
    (run,) = found["runs"]
    assert run["street"] == "11th St" and run["gap_m"] == 796
    # 796 m back holds under half the riders: the tail is still short of the first pass.
    assert run["group_m"] > 900 and found["wait_s"] > 40
    # The same lap with the whole of it four lanes wide: the group is through.
    all_wide = [(s[0], width_for(wide), *s[2:]) for s in ridden]
    assert mass_route.self_overlap(all_wide, 1000)["m"] == 0
    # A narrow block ridden twice after wide streets is not long for its own width alone:
    # the group is where the wide streets hold it.
    narrow_block = [
        placed(125, 115, 1, -76.9920),
        placed(671, wide, 2, -76.9900),
        placed(125, 115, 1, -76.9920),
    ]
    assert mass_route.self_overlap(narrow_block, 1000)["m"] == 0


def test_a_leg_is_scored_joined_to_the_legs_before_it(stretches_of) -> None:
    from core import refine

    # Leg 1 rode the block; of leg 2's routes one comes back down it, one does not.
    before = lap()[:1]
    stretches_of["back"] = lap()[1:]
    stretches_of["away"] = [s for i, s in enumerate(lap()) if i not in (0, 4)]
    deadline = routing.Deadline(math.inf, 10)
    trips = [trip(1000, "back"), trip(1100, "away")]

    def pick(ahead):
        return routing.choose_by_capacity(
            trips, lambda t: 0.0, 1000, "no_trail", {}, "now", deadline, None, ahead
        )

    # By itself the leg has no second pass, and the router's own stays.
    chosen, info = pick(())
    assert chosen == 0 and info["routes_weighed"][0]["self_overlap_s"] == 0
    # Joined to the leg before it, it meets the tail: the wait is its own, and it loses.
    chosen, info = pick(before)
    wait_s = mass_route.self_overlap(lap(), 1000)["wait_s"]
    assert refine.QUIET_COST_FACTOR * wait_s > 100
    assert chosen == 1
    assert info["routes_weighed"][0]["self_overlap_s"] == wait_s
    assert info["routes_weighed"][0]["self_overlap_m"] == 120
    assert info["routes_weighed"][1]["self_overlap_s"] == 0
    # A lap the legs before already made is not charged to this leg again.
    stretches_of["on"] = [placed(400, 117, 9, -76.9990)]
    trips[1] = trip(1100, "on")
    chosen, info = pick(lap())
    assert info["routes_weighed"][1]["self_overlap_s"] == 0


def test_the_choice_prices_the_wait_for_its_own_tail(stretches_of) -> None:
    from core import refine

    once = [s for i, s in enumerate(lap()) if i != 4]
    stretches_of["lap"] = lap()
    stretches_of["once"] = once
    wait_s = mass_route.self_overlap(lap(), 1000)["wait_s"]
    assert wait_s > 60
    # The lap is cheaper by the router by less than its wait, scaled as the capacity price is.
    dearer = 0.5 * refine.QUIET_COST_FACTOR * wait_s
    chosen, info = choose([trip(1000, "lap"), trip(1000 + dearer, "once")], riders=1000)
    assert chosen == 1
    assert info["routes_weighed"][0]["self_overlap_s"] == wait_s
    assert info["routes_weighed"][0]["self_overlap_m"] == 120
    assert info["routes_weighed"][1]["self_overlap_s"] == 0
    # A hundred riders: no wait, the router's own stays.
    assert choose([trip(1000, "lap"), trip(1000 + dearer, "once")], riders=100)[0] == 0


class TestLegByLeg:
    """Mass Ride 2: a plan with a stop, or a loop, had `choice: null` and the router's own."""

    REQUEST = {
        "costing": "bicycle",
        "locations": [{"lon": -77.0, "lat": 38.90}, {"lon": -77.0, "lat": 38.91}]
        + [{"lon": -77.0, "lat": 38.92}],
        "exclude_polygons": ["rails"],
    }

    def whole(self) -> dict:
        legs = [
            {"shape": "own0", "summary": {"cost": 1000.0, "time": 400.0, "length": 1.2}},
            {"shape": "own1", "summary": {"cost": 1000.0, "time": 400.0, "length": 1.2}},
        ]
        return {"legs": legs, "summary": {"cost": 2000.0, "time": 800.0, "length": 2.4}}

    def leg(self, name: str, cost: float) -> dict:
        summary = {"cost": cost, "time": cost / 2.5, "length": 1.3}
        return {"legs": [{"shape": name, "summary": dict(summary)}], "summary": summary}

    @pytest.fixture
    def router(self, monkeypatch):
        asked: list[dict] = []
        answers: dict[float, dict] = {}

        def route(variant, request, deadline):
            asked.append(request)
            return answers[request["locations"][0]["lat"]], False

        def stretches(variant, costing, one, when, deadline, traces=None, names=False):
            return [road(1200, 200 if one["legs"][0]["shape"].startswith("wide") else 60)]

        monkeypatch.setattr(routing, "_route", route)
        monkeypatch.setattr(routing, "capacity_stretches", stretches)
        monkeypatch.setattr(routing, "prefetch_traces", lambda *a, **k: None)
        return asked, answers

    def choose(self, whole, deadline=None, request=None):
        return routing.mass_legs_by_capacity(
            whole,
            request or self.REQUEST,
            lambda one: 0.0,
            500,
            "no_trail",
            {},
            "now",
            deadline or routing.Deadline(routing.clock() + 60, 10),
            None,
        )

    def test_each_leg_is_asked_with_alternates_and_the_wider_one_taken(self, router) -> None:
        asked, answers = router
        # Leg 0 has a wider alternative; leg 1's alternative is as narrow and dearer.
        answers[38.90] = {
            "trip": self.leg("narrow0", 1000.0),
            "alternates": [{"trip": self.leg("wide0", 1100.0)}],
        }
        answers[38.91] = {
            "trip": self.leg("narrow1", 1000.0),
            "alternates": [{"trip": self.leg("narrower1", 1100.0)}],
        }
        whole = self.whole()
        trip_out, choice = self.choose(whole)
        assert [leg["shape"] for leg in trip_out["legs"]] == ["wide0", "own1"]
        assert trip_out["summary"]["cost"] == 2100.0
        assert trip_out["summary"]["length"] == pytest.approx(2.5)
        assert choice["chosen"] == 1 and choice["limited"] is None
        assert [(row["leg"], row["candidates"], row["chosen"]) for row in choice["legs"]] == [
            (0, 2, 1),
            (1, 2, 0),
        ]
        assert [(row["leg"], row["route"]) for row in choice["routes_weighed"]] == [
            (0, 0),
            (0, 1),
            (1, 0),
            (1, 1),
        ]
        # One ask a leg: the plan's own request (its closures kept) between the leg's two
        # points, with alternates.
        assert len(asked) == 2
        assert [len(one["locations"]) for one in asked] == [2, 2]
        assert all(one["alternates"] == routing.SEEK_ALTERNATES for one in asked)
        assert all(one["exclude_polygons"] == ["rails"] for one in asked)

    def test_the_routers_own_is_kept_as_it_was_where_no_leg_does_better(self, router) -> None:
        _asked, answers = router
        for lat in (38.90, 38.91):
            answers[lat] = {
                "trip": self.leg("narrow", 1000.0),
                "alternates": [{"trip": self.leg("narrower", 1200.0)}],
            }
        whole = self.whole()
        trip_out, choice = self.choose(whole)
        assert trip_out is whole
        assert choice["chosen"] == 0 and len(choice["routes_weighed"]) == 4

    def test_no_time_left_asks_nothing_and_says_so(self, router) -> None:
        asked, _answers = router
        whole = self.whole()
        late = routing.Deadline(routing.clock() + routing.MIDDLE_TRACE_RESERVE_S + 1, 10)
        trip_out, choice = self.choose(whole, late)
        assert trip_out is whole and choice is None and asked == []

    def test_a_plan_with_a_via_point_or_two_points_is_left_alone(self, router) -> None:
        asked, _answers = router
        whole = self.whole()
        via = {**self.REQUEST, "locations": [dict(p) for p in self.REQUEST["locations"]]}
        via["locations"][1]["type"] = routing.VIA_LOCATION_TYPE
        assert self.choose(whole, request=via) == (whole, None)
        two = {**self.REQUEST, "locations": self.REQUEST["locations"][:2]}
        assert self.choose(whole, request=two) == (whole, None)
        assert asked == []

    def test_a_leg_the_router_has_no_other_route_for_keeps_its_own(self, router) -> None:
        asked, answers = router
        answers[38.90] = {"trip": self.leg("narrow0", 1000.0)}
        answers[38.91] = {
            "trip": self.leg("narrow1", 1000.0),
            "alternates": [{"trip": self.leg("wide1", 1050.0)}],
        }
        trip_out, choice = self.choose(self.whole())
        assert [leg["shape"] for leg in trip_out["legs"]] == ["own0", "wide1"]
        assert [row["candidates"] for row in choice["legs"]] == [1, 2]

    def test_a_lap_that_spans_a_stop_is_in_the_legs_choice(self, monkeypatch) -> None:
        # The r8 panel, Mass Ride 1: the first pass of 11th St on leg 1, the second on leg
        # 2. Each leg by itself had no lap, so the choice never saw it.
        by_shape = {
            "own0": lap()[:1],
            "own1": lap()[1:],
            "back1": lap()[1:],
            "away1": [s for i, s in enumerate(lap()) if i not in (0, 4)],
        }
        asked: list[dict] = []

        def route(variant, request, deadline):
            asked.append(request)
            if request["locations"][0]["lat"] == 38.90:
                return {"trip": self.leg("own0", 1000.0)}, False
            return {
                "trip": self.leg("back1", 1000.0),
                "alternates": [{"trip": self.leg("away1", 1100.0)}],
            }, False

        monkeypatch.setattr(routing, "_route", route)
        monkeypatch.setattr(
            routing,
            "capacity_stretches",
            lambda variant, costing, one, when, deadline, traces=None, names=False: by_shape[
                one["legs"][0]["shape"]
            ],
        )
        monkeypatch.setattr(routing, "prefetch_traces", lambda *a, **k: None)
        trip_out, choice = routing.mass_legs_by_capacity(
            self.whole(),
            self.REQUEST,
            lambda one: 0.0,
            1000,
            "no_trail",
            {},
            "now",
            routing.Deadline(routing.clock() + 60, 10),
            None,
        )
        assert [leg["shape"] for leg in trip_out["legs"]] == ["own0", "away1"]
        back, away = choice["routes_weighed"]
        assert back["self_overlap_m"] == 120 and back["self_overlap_s"] > 60
        assert away["self_overlap_m"] == 0
        # The ride as joined is read once more, and said.
        assert choice["joined"] == {"self_overlap_m": 0, "self_overlap_s": 0}
        # No router call was added: one ask a leg.
        assert len(asked) == 2

    def test_the_joined_ride_says_a_lap_no_leg_could_avoid(self, router) -> None:
        _asked, answers = router
        for lat in (38.90, 38.91):
            answers[lat] = {
                "trip": self.leg("narrow", 1000.0),
                "alternates": [{"trip": self.leg("narrower", 1200.0)}],
            }
        _trip_out, choice = self.choose(self.whole())
        # The faked stretches carry no place: nothing to meet.
        assert choice["joined"] == {"self_overlap_m": 0, "self_overlap_s": 0}


def test_a_mass_rides_hill_price_is_said_in_its_two_parts(monkeypatch) -> None:
    # The r8 panel, Mass Ride, small: `grade_cost_s` read -243.5 on a climb with three
    # steep pitches. It is the group's price less the router's own climbing charge.
    monkeypatch.setattr(routing, "grade_profile", lambda one: [(0.0, 10.0), (300.0, 34.0)])
    monkeypatch.setattr(routing.mass_route, "hill_s", lambda profile, found, riders: 40.0)
    monkeypatch.setattr(routing.steep_grades, "penalty_s", lambda profile: 10.0)
    monkeypatch.setattr(routing.climbs, "router_climb_m", lambda profile, use_hills: 500.0)
    price = routing.HillPrice(mass_kg=90.0, flat_ms=4.0, hills=-95, use_hills=0.0)
    priced_s, charge_s = routing.mass_hill_parts({}, price, 0.5, 500, lambda one: [])
    assert (priced_s, charge_s) == (100.0, 250.0)
    assert routing.mass_hill_s({}, price, 0.5, 500, lambda one: []) == -150.0
    from core import api

    fields = api.HillsAvoidOut.model_fields
    assert "group_price_s" in fields and "router_climb_s" in fields


def test_the_answer_marks_a_service_way_ridden_through_as_the_choice_priced_it() -> None:
    # Mass Ride 4: 137 m of service road mid-route was listed at 99 a minute, `avoid: false`.
    pieces = [piece(400.0), piece(137.0, "service_road"), piece(900.0), piece(97.0, "driveway")]
    stretches = [road(p.metres, 150, name="Davis St") for p in pieces]
    marked, metres = routing._service_marked(stretches, [(0, 4)], pieces)
    assert metres == 137.0
    assert marked[1][:3] == (137.0, None, routing.STRETCH_AVOID) and marked[1][3] == "Davis St"
    # The last 97 m at the destination is the way in, not a way through.
    assert marked[3] == stretches[3] and marked[0] == stretches[0]
    body = routing._mass_capacity(marked, None, 1534, 500, None, metres)
    assert body["service_through_m"] == 137
    assert body["narrow_stretches"] == [
        {"from_m": 400, "to_m": 537, "street": "Davis St", "riders_per_min": 0, "avoid": True}
    ]
    # An untraced leg before it shifts nothing: one stretch a leg, one a piece.
    with_gap = [(250.0, None, routing.STRETCH_UNTRACED, None), *stretches]
    marked, metres = routing._service_marked(with_gap, [250.0, (0, 4)], pieces)
    assert metres == 137.0 and marked[2][2] == routing.STRETCH_AVOID and marked[0] == with_gap[0]


def test_the_answer_says_where_the_ride_meets_its_own_tail() -> None:
    from core import api

    body = routing._mass_capacity(lap(), None, 1435, 1000, None)
    assert body["self_overlap"]["m"] == 120
    assert body["self_overlap"]["runs"][0]["street"] == "11th St"
    api.MassCapacityOut.model_validate(body)
    pieces = [routing.Piece(7, -77.0, 38.9, 100.0), routing.Piece(8, -77.001, 38.9, 50.0)]
    placed_now = routing._placed([road(100, 150), road(50, 150)], [(0, 2)], pieces)
    assert [s[4] for s in placed_now] == [(7, -77.0, 38.9), (8, -77.001, 38.9)]


# ---- Round 10 (the r7, r8 and r9 panels, Mass Ride: the Dupont loop's stop) -----------------


# A stop on the far roadway: the ride passes 60 m from it at PASS, rides 1.3 km on round and
# comes back to it; then on east.
STOP = (-77.0350, 38.90054)
PASS = (-77.0350, 38.9000)
ROUND_IN = [(-77.0450, 38.9000), PASS, (-77.0300, 38.9000), (-77.0300, 38.90054), STOP]
OUT = [STOP, (-77.0400, 38.90054), (-77.0400, 38.9020), (-77.0200, 38.9020)]
DIRECT_IN = [(-77.0450, 38.9000), PASS]
FROM_PASS = [PASS, (-77.0300, 38.9000), (-77.0300, 38.9020), (-77.0200, 38.9020)]


def lined(points: list, cost: float) -> dict:
    """A leg along `points`, its length the line's own."""
    from routemaker.geo import Point, haversine

    metres = sum(haversine(Point(*a), Point(*b)) for a, b in zip(points, points[1:], strict=False))
    summary = {"length": metres / 1000.0, "time": cost / 2.5, "cost": cost}
    return {"shape": dedodge.encode_polyline6(points), "summary": summary}


def joined_trip(*legs: dict) -> dict:
    summary = {key: sum(leg["summary"][key] for leg in legs) for key in ("length", "time", "cost")}
    return {"legs": list(legs), "summary": summary}


class TestAStopTheRidePasses:
    LOCATIONS = [
        {"lon": -77.0450, "lat": 38.9000, "type": "break", "radius": 15},
        {"lon": STOP[0], "lat": STOP[1], "type": "break", "radius": 15},
        {"lon": -77.0200, "lat": 38.9020, "type": "break", "radius": 15},
    ]
    REQUEST = {"costing": "bicycle", "locations": LOCATIONS, "alternates": 2}

    def whole(self) -> dict:
        return joined_trip(lined(ROUND_IN, 1400.0), lined(OUT, 1500.0))

    def moved(self, cost: float = 1700.0) -> dict:
        return joined_trip(lined(DIRECT_IN, 500.0), lined(FROM_PASS, cost - 500.0))

    @pytest.fixture
    def router(self, monkeypatch):
        asked: list[dict] = []
        answers: list = []

        def route(variant, request, deadline):
            asked.append(request)
            answer = answers.pop(0)
            if isinstance(answer, Exception):
                raise answer
            return {"trip": answer}, False

        monkeypatch.setattr(routing, "_route", route)
        monkeypatch.setattr(
            routing,
            "capacity_stretches",
            lambda variant, costing, one, when, deadline, traces=None, names=False: [
                road(1000.0 * one["summary"]["length"], 150)
            ],
        )
        monkeypatch.setattr(routing, "prefetch_traces", lambda *a, **k: None)
        return asked, answers

    def rematch(self, whole, deadline=None, skip=()):
        return routing.mass_stop_rematch(
            whole,
            self.REQUEST,
            lambda one: 0.0,
            500,
            "no_trail",
            {},
            "now",
            deadline or routing.Deadline(routing.clock() + 60, 10),
            None,
            skip,
        )

    def test_the_pass_is_found_on_the_leg_in(self) -> None:
        (found,) = routing.mass_stop_passes(self.whole(), self.LOCATIONS)
        assert found["index"] == 1 and found["leg"] == "in" and found["at"] == PASS
        assert found["gap_m"] == 60 and found["cut_m"] > 900
        # Not a stop the planner already moved, nor a ride that comes straight to its stop.
        assert routing.mass_stop_passes(self.whole(), self.LOCATIONS, skip={1}) == []
        direct = joined_trip(lined([ROUND_IN[0], STOP], 500.0), lined(OUT, 1500.0))
        assert routing.mass_stop_passes(direct, self.LOCATIONS) == []

    def test_the_stop_is_moved_to_the_pass_where_the_ride_is_better_for_it(self, router):
        asked, answers = router
        moved = self.moved()
        answers.append(moved)
        trip_out, said, stops = self.rematch(self.whole())
        assert trip_out is moved and said["taken"] and said["why"] is None
        assert stops == [{"index": 1, "routed": list(PASS)}]
        # Asked once: the plan's own request, the stop at the pass, no alternates.
        (payload,) = asked
        assert "alternates" not in payload
        assert [(p["lon"], p["lat"]) for p in payload["locations"]][1] == PASS
        assert payload["locations"][1]["radius"] == 15
        # The figures that decided are on the answer.
        assert said["stops"] == [{"index": 1, "leg": "in", "gap_m": 60, "cut_m": 925}]
        assert said["kept"]["length_m"] > said["moved"]["length_m"] + 900

    def test_a_ride_no_better_for_it_keeps_its_stop_and_says_so(self, router) -> None:
        _asked, answers = router
        answers.append(self.moved(cost=4000.0))
        whole = self.whole()
        trip_out, said, stops = self.rematch(whole)
        assert trip_out is whole and stops == [] and said["why"] == "not_better"
        assert not said["taken"] and "kept" in said and "moved" in said

    def test_nothing_is_asked_without_a_pass_or_the_time(self, router) -> None:
        asked, answers = router
        direct = joined_trip(lined([ROUND_IN[0], STOP], 500.0), lined(OUT, 1500.0))
        assert self.rematch(direct) == (direct, {"stops": [], "taken": False, "why": "no_pass"}, [])
        whole = self.whole()
        late = routing.Deadline(routing.clock() + routing.MIDDLE_TRACE_RESERVE_S + 1, 10)
        assert self.rematch(whole, late)[1]["why"] == "time"
        assert self.rematch(whole, skip={1})[1]["why"] == "no_pass"
        assert asked == []
        answers.append(routing.RouterRefused(400, 442, "no route"))
        trip_out, said, _stops = self.rematch(whole)
        assert trip_out is whole and said["why"] == "no_route"


@pytest.mark.django_db
def test_the_api_moves_a_stop_the_ride_passes_and_says_so(monkeypatch, segment_schemas):
    """The Dupont loop through the planner: the stop is on the far roadway, the router's own
    route passes it at 60 m and rides 1.3 km round to it. The plan asks once more with the
    stop at the pass, takes that ride, and tells the organiser the stop moved."""
    from django.test import Client
    from test_avoid_junctions import trace_for
    from test_route_api import post as plan

    asked: list[dict] = []

    def router(url, payload, timeout):
        endpoint = url.rsplit("/", 1)[1]
        if endpoint == "trace_attributes":
            return trace_for(payload)
        if endpoint == "locate":
            return []
        if endpoint != "route":
            return {}
        places = [(p["lon"], p["lat"]) for p in payload["locations"]]
        asked.append({**payload, "locations": [dict(p) for p in payload["locations"]]})
        at_pass = any(
            abs(lat - PASS[1]) < 1e-6 and abs(lon - PASS[0]) < 1e-6 for lon, lat in places
        )
        if len(places) == 3:
            legs = (
                (lined(DIRECT_IN, 500.0), lined(FROM_PASS, 1200.0))
                if at_pass
                else (lined(ROUND_IN, 1400.0), lined(OUT, 1500.0))
            )
            return {"trip": joined_trip(*legs)}
        first = abs(places[0][0] - ROUND_IN[0][0]) < 1e-6
        if at_pass:
            return {"trip": joined_trip(lined(DIRECT_IN if first else FROM_PASS, 500.0))}
        return {"trip": joined_trip(lined(ROUND_IN if first else OUT, 1400.0))}

    monkeypatch.setattr(routing, "_transport", router)
    monkeypatch.setattr(
        routing,
        "capacity_stretches",
        lambda variant, costing, one, when, deadline, traces=None, names=False: [
            road(1000.0 * sum(float(leg["summary"]["length"]) for leg in one["legs"]), 150)
        ],
    )
    points = [list(ROUND_IN[0]), list(STOP), list(OUT[-1])]
    answer = plan(Client(), {"points": points, "preset": "mass-ride", "ride_size": 500})
    assert answer.status_code == 200, answer.content
    body = answer.json()
    (moved,) = body["moved_points"]
    assert moved["index"] == 1 and moved["reason"] == "ride_passes"
    assert moved["asked"] == list(STOP) and moved["routed"] == list(PASS)
    assert moved["note"] == routing.MASS_STOP_MOVED_NOTE
    # The ride no longer goes round: the two legs from the pass, not the 1.3 km more.
    assert body["distance_m"] < 2500.0
    choice = body["mass_capacity"]["choice"]
    assert choice is None or choice["stop_rematch"]["taken"]
    # The plan's own ask has the stop where it was put; every ask after it, the one for the
    # re-match first, has it at the pass, and the legs are asked from the pass.
    whole_asks = [one["locations"][1]["lat"] for one in asked if len(one["locations"]) == 3]
    assert whole_asks[0] == STOP[1] and len(whole_asks) >= 2
    assert all(lat == PASS[1] for lat in whole_asks[1:])
    assert all(
        abs(one["locations"][0]["lat"] - STOP[1]) > 1e-6
        for one in asked
        if len(one["locations"]) == 2 and "alternates" in one
    )


# ---- Round 10: why no route round a steep stretch was weighed; the alley asked round --------


def test_the_steep_candidate_says_why_it_weighed_no_extra_route(monkeypatch) -> None:
    around = graded_trip("around", 0.01)
    answers: list = [around]

    def route(variant, request, deadline):
        answer = answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return {"trip": answer}, False

    monkeypatch.setattr(routing, "_route", route)
    deadline = routing.Deadline(routing.clock() + 60, 10)
    request = {"locations": []}
    steep = [graded_trip("a", 0.07), graded_trip("b", 0.065)]
    said: dict = {}
    assert routing.steep_candidate(steep, request, "standard", deadline, said) is around
    assert said["asked"] and said["why"] is None and said["points"] > 5
    assert len(said["steep_m"]) == 2 and min(said["steep_m"]) > 100
    assert said["_excluded"] and len(said["_excluded"]) == said["points"]
    # A route already weighed misses the steep stretches: the choice has its way round.
    said = {}
    flat = [graded_trip("a", 0.07), graded_trip("c", 0.01)]
    assert routing.steep_candidate(flat, request, "standard", deadline, said) is None
    assert said["why"] == "an_alternate_has_none" and said["steep_m"][1] == 0
    assert not said["asked"]
    said = {}
    assert routing.steep_candidate(flat[::-1], request, "standard", deadline, said) is None
    assert said["why"] == "none_steep"
    said = {}
    late = routing.Deadline(routing.clock() + 1, 10)
    assert routing.steep_candidate(steep, request, "standard", late, said) is None
    assert said["why"] == "time"
    said = {}
    answers.append(routing.RouterRefused(400, 442, "no route"))
    assert routing.steep_candidate(steep, request, "standard", deadline, said) is None
    assert said["asked"] and said["why"] == "no_route" and "_excluded" not in said


class TestTheAlleyAskedRound:
    """The r7 to r9 panels: the route round the steep descent cut through 137 m of service
    road, priced as carrying nothing and still chosen, with no route asked without it."""

    def pieces(self) -> list[routing.Piece]:
        return [
            routing.Piece(1, -77.00, 38.90, 400.0),
            routing.Piece(2, -77.01, 38.90, 80.0, use="service_road"),
            routing.Piece(2, -77.011, 38.90, 57.0, use="service_road"),
            routing.Piece(3, -77.02, 38.90, 900.0),
        ]

    def ask(self, monkeypatch, pieces, answers, deadline=None, also=()):
        asked: list[dict] = []

        def route(variant, request, by):
            asked.append(request)
            answer = answers.pop(0)
            if isinstance(answer, Exception):
                raise answer
            return {"trip": answer}, False

        monkeypatch.setattr(routing, "_route", route)
        monkeypatch.setattr(routing, "_trace", lambda *a, **k: {"edges": []})
        monkeypatch.setattr(routing, "trace_reading", lambda trace: (pieces,))
        said: dict = {}
        got = routing.service_candidate(
            {"legs": [{"shape": "x"}]},
            {"locations": [], "alternates": 2, "exclude_locations": [{"lon": 1, "lat": 1}]},
            "no_trail",
            {},
            deadline or routing.Deadline(routing.clock() + 60, 10),
            None,
            also,
            said,
        )
        return got, said, asked

    def test_the_route_is_asked_once_more_without_the_alley(self, monkeypatch) -> None:
        streets = trip(900.0, "streets")
        steep_points = [{"lon": 2, "lat": 2}]
        got, said, asked = self.ask(monkeypatch, self.pieces(), [streets], also=steep_points)
        assert got is streets and said == {"service_m": 137, "asked": True, "why": None}
        (payload,) = asked
        assert "alternates" not in payload
        # The plan's own, the points the route chosen was asked without, a point a piece.
        assert payload["exclude_locations"] == [
            {"lon": 1, "lat": 1},
            {"lon": 2, "lat": 2},
            {"lon": -77.01, "lat": 38.90},
            {"lon": -77.011, "lat": 38.90},
        ]

    def test_nothing_is_asked_where_no_alley_is_ridden_through_or_no_time(self, monkeypatch):
        streets = [routing.Piece(1, -77.0, 38.9, 400.0), routing.Piece(3, -77.02, 38.9, 900.0)]
        got, said, asked = self.ask(monkeypatch, streets, [])
        assert got is None and asked == [] and said["why"] == "none"
        late = routing.Deadline(routing.clock() + routing.MIDDLE_TRACE_RESERVE_S + 1, 10)
        got, said, asked = self.ask(monkeypatch, self.pieces(), [], late)
        assert got is None and asked == [] and said["why"] == "time" and said["service_m"] == 137
        refused = [routing.RouterRefused(400, 442, "no route")]
        got, said, asked = self.ask(monkeypatch, self.pieces(), refused)
        assert got is None and len(asked) == 1 and said["why"] == "no_route"


@pytest.mark.django_db
def test_the_api_weighs_a_route_without_the_alley_and_takes_it(monkeypatch, segment_schemas):
    """Through the planner: the router's own route cuts through 100 m of service road. The
    plan asks once more without it, and the street route, a little dearer, is taken, since
    the alley is priced as carrying nothing; the answer says both."""
    from django.test import Client
    from test_avoid_junctions import DETOUR
    from test_route_api import VERTICES, route_answer
    from test_route_api import post as plan

    alley_shape = route_answer([(VERTICES, 2.6, [])])["trip"]["legs"][0]["shape"]
    asked: list[dict] = []

    def router(url, payload, timeout):
        endpoint = url.rsplit("/", 1)[1]
        if endpoint == "trace_attributes":
            shape = routing.decode_polyline6(payload["encoded_polyline"])
            through = payload["encoded_polyline"] == alley_shape
            return {
                "units": "kilometers",
                "shape": payload["encoded_polyline"],
                "edges": [
                    {
                        "way_id": 101 + i,
                        "begin_shape_index": i,
                        "end_shape_index": i + 1,
                        "length": 0.1 if through and i == 2 else 0.8,
                        "use": "service_road" if through and i == 2 else "road",
                    }
                    for i in range(len(shape) - 1)
                ],
            }
        if endpoint == "locate":
            return []
        if endpoint != "route":
            return {}
        asked.append(payload)
        streets = bool(payload.get("exclude_locations"))
        answer = route_answer([(DETOUR if streets else VERTICES, 2.9 if streets else 2.6, [])])
        answer["trip"]["summary"]["cost"] = 640.0 if streets else 600.0
        if "alternates" in payload and not streets:
            other = route_answer([(VERTICES[:2] + VERTICES[2:], 2.6, [])])
            other["trip"]["summary"]["cost"] = 600.0
            answer["alternates"] = [other]
        return answer

    monkeypatch.setattr(routing, "_transport", router)
    monkeypatch.setattr(routing, "_has_capacity_column", lambda schema: False)
    monkeypatch.setattr(routing, "_outside_dc", lambda p: False)
    points = [list(VERTICES[0]), list(VERTICES[-1])]
    answer = plan(Client(), {"points": points, "preset": "mass-ride", "ride_size": 500})
    assert answer.status_code == 200, answer.content
    body = answer.json()
    choice = body["mass_capacity"]["choice"]
    assert choice is not None, body["mass_capacity"]
    assert choice["service_extra"] == {"service_m": 100, "asked": True, "why": None, "taken": True}
    assert choice["chosen"] == len(choice["routes_weighed"]) - 1
    assert body["mass_capacity"]["service_through_m"] == 0
    assert body["distance_m"] == pytest.approx(2900.0, abs=1.0)
    assert choice["steep_extra"]["why"] == "none_steep"
    # One ask more, without a point on the alley.
    without = [one for one in asked if one.get("exclude_locations")]
    assert len(without) == 1 and "alternates" not in without[0]
