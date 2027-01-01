"""The figures behind the (i) graphs on Plan's ride type card (core.ride_figures), held to the
prices a plan is ranked with (Stephen, 2026-12-31: "Make sure these update as logic updates")."""

import math
import re
from pathlib import Path
from types import SimpleNamespace

import pytest

from core import hillseek, presets, refine, ride_figures, routing
from routemaker import bends, calm, hill_cost, intersections, junction_delay

MILE = ride_figures.METRES_PER_MILE
AT = {level: i for i, level in enumerate(ride_figures.LEVELS)}


def of(preset="default", **dials):
    return ride_figures.figures(preset, routing.Dials(**dials))


def test_everydays_figures_are_the_ones_the_card_was_approved_with():
    got = of()
    assert got["road"] == [1.0, 1.05, 1.1, 2.72, 4.33, 9.34, 14.34, 20.0, 20.0]
    assert got["junction"][:6] == [0, 0, 0, 0.15, 0.3, 0.53]
    assert got["avoid_entry"] == pytest.approx(2.5, abs=0.05)
    assert got["surface"] == [1.0, 1.29, 1.98, 7.0]
    assert got["turn"] == [15, 30, 30, 46]
    assert got["wait"] == [8, 29, 90]


@pytest.mark.parametrize("stress", [0, 25, 40, 70, 80])
@pytest.mark.parametrize("level", [2.5, 3.0, 3.5, 4.0, 4.5, 5.0])
def test_a_junction_costs_what_the_ranking_adds_for_it(stress, level):
    """`refine.Analysis.score` with one junction rated `level`, less the same route without it."""
    costing = presets.costing("default", stress)
    quiet = refine.quiet_cost_per_m(costing)
    cost_ft = intersections.rater_cost_ft(level)
    marked = level >= intersections.RATER_MARK_FROM
    event = SimpleNamespace(
        cost_ft=cost_ft,
        severity=intersections.severity_of(cost_ft) if marked else None,
        max_severity=None,
        by_hour=False,
    )
    ctx = SimpleNamespace(
        rate=0.0, weight=refine.intersection_weight(stress), quiet_cost=quiet, wait_weight=1.0,
        bend_weight=0.0,
        red_detour_s=refine.red_detour_s_for(stress), maxcalm=False, costing=costing,
        exposure=presets.EXPOSURE_STANDARD, ice=0, lts45_first=None,
    )  # fmt: skip
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(intersections, "red_by_the_hour", lambda _event: False)
        patch.setattr(refine, "priced_ice_m", lambda _read, _ctx: 0.0)

        def score(events):
            read = refine.Analysis(1000.0, 500.0, 0.0, 0.0, [], [], events)
            return read.score(ctx)

        added = (score([event]) - score([])) / quiet / MILE
    assert of(stress=stress)["junction"][AT[level]] == pytest.approx(added, abs=0.01)


def test_a_price_changed_in_the_planner_changes_the_graph(monkeypatch):
    before = of()
    monkeypatch.setattr(refine, "TURN_RANK_S", 25.0)
    monkeypatch.setitem(intersections.RATER_COST_FT, 3.0, 5280.0 / 2)
    monkeypatch.setattr(junction_delay, "SUBURBAN_BIG_SIGNAL_S", 60.0)
    after = of()
    assert after["turn"][0] == before["turn"][0] + 10
    assert after["junction"][AT[3.0]] == 0.5
    assert after["wait"][2] == 120


def test_the_riders_own_settings_are_the_ones_shown():
    assert of(stress=20)["road"][AT[4.0]] < of()["road"][AT[4.0]]
    assert of(hills=-80)["climb"][8] > of(hills=60)["climb"][8]
    assert of(paved=True)["surface"][3] > of()["surface"][3]
    assert of(fewer_turns=True)["turn"][0] == presets.FEWER_TURNS_PENALTY_S
    assert of(wait_weight=3)["wait"][0] == 24
    assert of(sharp_turn_weight=4)["turn"][3] > of()["turn"][3]
    assert of(cycling_speed_kmh=32.2)["mph"] == 20.0


def test_a_target_distance_doubles_what_stress_is_worth_at_the_top():
    plain, target = of("trailmaxxing"), of("trailmaxxing", target_distance_m=60000)
    assert (plain["road"][AT[3.0]], target["road"][AT[3.0]]) == (6.0, 11.0)
    assert (plain["junction_times"], target["junction_times"]) == ([5.0, 10.0], [10.0, 20.0])
    assert of(target_distance_m=60000) == of()


def test_road_bike_off_trails_rides_a_map_that_keeps_packed_gravel():
    own, off = of("road-bike"), of("road-bike", trails_off=True)
    assert own["loose_gravel"] and not off["loose_gravel"]
    assert off["surface"][1] < own["surface"][1] / 3


@pytest.mark.parametrize("fewer", [False, True])
@pytest.mark.parametrize(
    "at, load, sharp", [(0, 1, 0), (2, 1, refine.SHARP_TURN_EXTRA), (3, 1, refine.U_TURN_EXTRA)]
)
def test_a_turn_costs_what_the_ranking_adds_for_it(fewer, at, load, sharp):
    got = of(fewer_turns=fewer)
    ms = got["mph"] * 1.609344 / 3.6
    lost = refine.turn_lost_s((10, 10, 11, 12)[at], ms, ms)
    read = SimpleNamespace(ranked_turns=load, turn_sharp=sharp, turn_lost_s=lost)
    ctx = SimpleNamespace(
        quiet_cost=refine.QUIET_COST_FACTOR, fewer_turns=fewer, maxcalm=False, rate=0.0,
        costing=presets.costing("default", 70),
        sharp_weight=presets.sharp_turn_weight_for("default", None), turn_cost_s=None,
    )  # fmt: skip
    assert got["turn"][at] == pytest.approx(refine.turn_m(read, ctx), abs=0.6)


def test_novice_reads_every_road_a_level_up_and_enters_avoid_at_lts_4():
    novice, calmest = of("novice"), of("trailmaxxing")
    for level in (2.0, 2.5, 3.0):
        assert novice["road"][AT[level]] >= calmest["road"][AT[level + 1]] - 0.01 or level == 2.5
    assert novice["road"][AT[2.0]] == calmest["road"][AT[3.0]]
    assert (novice["entry_from"], calmest["entry_from"]) == (4.0, 5.0)
    assert novice["junction_times"] == [10.0, 10.0]


@pytest.mark.parametrize("preset", sorted(presets.PRESETS))
def test_every_ride_type_has_figures_that_never_fall_as_the_road_gets_worse(preset):
    got = of(preset)
    for name in ("road", "junction", "climb"):
        assert got[name] == sorted(got[name]), name
    assert all(
        shown <= counted for shown, counted in zip(got["wait_shown"], got["wait"], strict=True)
    )


@pytest.mark.django_db
def test_the_endpoint_takes_the_pages_own_dials(client):
    body = {"preset": "road-bike", "stress": 40, "hills": 0, "loop": True, "mtb_level": 2,
            "target_distance_m": 40000}  # fmt: skip
    answer = client.post("/api/ride-figures", body, content_type="application/json")
    assert answer.status_code == 200
    assert answer.json() == of("road-bike", stress=40, hills=0)


@pytest.mark.parametrize("body", [{}, {"preset": "tank"}, {"preset": "fast", "stress": 101}])
@pytest.mark.django_db
def test_the_endpoint_refuses_what_is_not_a_ride_type_or_a_setting(client, body):
    assert client.post("/api/ride-figures", body, content_type="application/json").status_code in (
        400, 422,
    )  # fmt: skip


def test_the_numbers_the_cards_sentences_state_are_the_planners():
    """`QUOTED` in frontend/src/lib/rideFigures.ts, the figures its sentences state themselves,
    and the ones written out in them. One that fails here needs its sentence read again."""
    source = (Path(__file__).parent.parent / "frontend/src/lib/rideFigures.ts").read_text()
    block = re.search(r"QUOTED = \{(.*?)\};", source, re.S).group(1)
    quoted = {name: float(n) for name, n in re.findall(r"(\w+): ([\d.]+)", block)}
    planner = {
        "lts3JunctionMi": intersections.RATER_COST_FT[3.0] / 5280,
        "lts4JunctionMi": intersections.RATER_COST_FT[4.0] / 5280,
        "avoidJunctionMi": intersections.RATER_COST_FT[5.0] / 5280,
        "lts45Mi": calm.LTS45_EXTRA_M,
        "lts45DetourMi": refine.LTS45_DETOUR_FLOOR_M / MILE,
        "pushWeight": 1 + hill_cost.WALK_PENALTY,
        "jogFt": refine.JOG_M / 0.3048,
        "suburbanWeight": junction_delay.SUBURBAN_SIGNAL_WEIGHT,
        "mostWeight": junction_delay.MAX_STACKED_WEIGHT,
        "climbFtPerMile": hillseek.CLIMB_PER_EXTRA_M * 5280,
        "slowestKmh": hill_cost.V_MIN_MS * 3.6,
        "leanDeg": math.degrees(math.atan(bends.LEAN_TAN)),
    }
    assert quoted.keys() == planner.keys()
    for name, own in planner.items():
        assert quoted[name] == pytest.approx(own, rel=0.02), name
    # Mountain Goat's extra distance (ridePriorities.ts SEEK_PER_PCT, RideTypeGraph.tsx).
    assert [presets.seek_distance_ratio(hills) for hills in (0, 20, 100)] == [1, 1.1, 1.5]
    # "at most 25%", "The second ... counts double", "About 8 seconds at 11 mph".
    assert refine.LTS45_DETOUR_SHARE == 0.25
    assert refine.JOG_TURN_EXTRA == 1.0
    assert (junction_delay.STOP_DELAY_S, junction_delay.STOP_REFERENCE_KMH) == (8.0, 18.0)


def test_each_study_a_panel_cites_links_where_the_help_pages_do():
    root = Path(__file__).parent.parent
    block = re.search(
        r"const CITED = \{(.*?)\n\} satisfies",
        (root / "frontend/src/lib/rideFigures.ts").read_text(),
        re.S,
    ).group(1)
    cited = re.findall(r'(\w+): \{ name: "[^"]*?(\d{4})", url: "([^"]+)"', block)
    registry = (root / "docs/generator/sources.py").read_text()
    assert len(cited) == 8
    for key, year, url in cited:
        entry = re.search(rf'"{key}": Source\((.*?)\n    "', registry, re.S).group(1)
        assert f'url="{url}"' in entry and f'year="{year}"' in entry, key


@pytest.mark.parametrize("preset", ["default", "road-bike", "cargo"])
def test_the_riders_turns_scale_every_turn_in_step(preset):
    own = of(preset)["turn"]
    at_own = of(preset, turn_cost_s=presets.own_turn_s(preset))["turn"]
    assert at_own == pytest.approx(own, abs=1)
    assert of(preset, turn_cost_s=0)["turn"] == [0, 0, 0, 0]
    double = of(preset, turn_cost_s=2 * presets.own_turn_s(preset))["turn"]
    assert double == pytest.approx([2 * n for n in own], abs=1.5)
    # In place of Fewer turns, and never above it unasked.
    assert of(preset, turn_cost_s=5, fewer_turns=True)["turn"][0] == pytest.approx(5, abs=1)


def test_a_bend_costs_what_the_ranking_adds_for_it_and_nothing_until_it_is_weighed():
    assert of()["bend"] == [0, 0, 0, 0]
    got = of("road-bike", bend_weight=3.0)
    assert got["bend_shown"] == sorted(got["bend_shown"], reverse=True) and got["bend_shown"][0] > 0
    for shown, counted in zip(got["bend_shown"], got["bend"], strict=True):
        ctx = SimpleNamespace(bend_weight=3.0)
        assert counted == pytest.approx(
            refine.bend_s(SimpleNamespace(bend_lost_s=shown), ctx), abs=0.2
        )


def test_the_page_draws_the_planners_bends():
    source = (Path(__file__).parents[1] / "frontend/src/lib/rideFigures.ts").read_text()
    drawn = re.search(r"BEND_FT = \[(.*?)\]", source).group(1)
    assert tuple(int(n) for n in drawn.split(",")) == ride_figures.BEND_FT
