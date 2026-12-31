"""The figures behind the (i) graphs on Plan's ride type card (core.ride_figures), held to the
prices a plan is ranked with (Stephen, 2026-12-31: "Make sure these update as logic updates")."""

import re
from pathlib import Path
from types import SimpleNamespace

import pytest

from core import presets, refine, ride_figures, routing
from routemaker import calm, hill_cost, intersections, junction_delay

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


def test_novice_reads_every_road_a_level_up_and_enters_avoid_at_lts_4():
    novice, calmest = of("novice"), of("trailmaxxing")
    for level in (2.0, 2.5, 3.0):
        assert novice["road"][AT[level]] >= calmest["road"][AT[level + 1]] - 0.01 or level == 2.5
    assert novice["road"][AT[2.0]] == calmest["road"][AT[3.0]]
    assert (novice["entry_from"], calmest["entry_from"]) == (4.0, 5.0)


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
    body = {"preset": "road-bike", "stress": 40, "hills": 0, "loop": True, "mtb_level": 2}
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
        "topLts3Weight": calm.WORTH_DEFAULT * calm.WORTH_WEIGHTS[3],
        "topLts4Weight": calm.WORTH_DEFAULT * calm.WORTH_WEIGHTS[4],
        "lts45Mi": calm.LTS45_EXTRA_M,
        "lts45DetourMi": refine.LTS45_DETOUR_FLOOR_M / MILE,
        "pushWeight": 1 + hill_cost.WALK_PENALTY,
        "jogFt": refine.JOG_M / 0.3048,
        "suburbanWeight": junction_delay.SUBURBAN_SIGNAL_WEIGHT,
        "mostWeight": junction_delay.MAX_STACKED_WEIGHT,
    }
    assert quoted.keys() == planner.keys()
    for name, own in planner.items():
        assert quoted[name] == pytest.approx(own, rel=0.02), name
    # "at most a quarter to the route", "The second ... counts double", "About 8 seconds at 11 mph".
    assert refine.LTS45_DETOUR_SHARE == 0.25
    assert refine.JOG_TURN_EXTRA == 1.0
    assert (junction_delay.STOP_DELAY_S, junction_delay.STOP_REFERENCE_KMH) == (8.0, 18.0)
