"""core.mtb.settle: the Mountain Bike ride type's choice among the router's routes and its
rounds of excluding harder trails (docs/MTB-TOPO-PLAN.md, slice 6), with the router and the
traces faked."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from core import mtb, routing
from routemaker import mtbmode
from routemaker.mtbmode import Stretch


def road(metres, tier=2):
    return Stretch(metres=metres, tier=tier, trail=False, singletrack=False, level=None)


def single(metres, level=2):
    return Stretch(metres=metres, tier=1, trail=True, singletrack=True, level=level)


def piece(lon, lat, metres=100.0):
    return SimpleNamespace(lon=lon, lat=lat, metres=metres, way_id=1)


@pytest.fixture
def readings(monkeypatch):
    """Each trip carries its own stretches and pieces; reading_of reads them."""

    def reading_of(trip, variant, costing, when, deadline, traces, max_level, preferred_level=None):
        if trip.get("untraced"):
            return None
        stretches = trip["stretches"]
        pieces = trip.get("pieces") or [
            piece(-77.0 + i * 0.01, 38.9) for i in range(len(stretches))
        ]
        return mtbmode.read(stretches, max_level, preferred_level), pieces, stretches

    monkeypatch.setattr(mtb, "reading_of", reading_of)


def trip(name, stretches, **extra):
    return {"name": name, "legs": [{"shape": ""}], "stretches": stretches, **extra}


FAR_POINTS = [(-80.0, 30.0), (-80.1, 30.0)]


def settle(trips, max_level=2, points=FAR_POINTS, preferred=None):
    return mtb.settle(
        trips,
        trips[0],
        {"locations": []},
        "mtb",
        {},
        "weekend",
        None,
        {},
        max_level,
        points,
        preferred_level=preferred,
    )


def test_the_trail_rich_route_wins_at_half_weight(readings) -> None:
    roads = trip("roads", [road(1609)])
    trails = trip("trails", [single(2800)])
    chosen, info = settle([roads, trails])
    assert chosen["name"] == "trails"
    assert info["candidates"] == 2 and info["rounds"] == 0 and info["limited"] is None
    assert info["singletrack_m"] == 2800.0 and info["over_level_m"] == 0.0


def test_a_harder_trail_ranks_below_any_route_without_one(readings) -> None:
    hard = trip("hard", [single(500, level=3)])
    long_easy = trip("easy", [road(4000), single(1000)])
    chosen, info = settle([hard, long_easy])
    assert chosen["name"] == "easy" and info["rounds"] == 0


def test_rounds_exclude_the_harder_trail_and_ask_again(readings, monkeypatch) -> None:
    hard = trip("hard", [road(200), single(800, level=4), road(200)])
    asked = []

    def route(variant, request, deadline):
        asked.append(request)
        return {"trip": trip("round", [road(1500), single(400)])}, False

    monkeypatch.setattr(routing, "_route", route)
    chosen, info = settle([hard])
    assert chosen["name"] == "round"
    assert info["rounds"] == 1 and info["limited"] is None and info["over_level_m"] == 0.0
    excluded = asked[0]["exclude_locations"]
    assert excluded and all(set(p) == {"lon", "lat"} for p in excluded)
    assert "alternates" not in asked[0]


def test_nothing_to_exclude_near_the_points_is_no_way_round(readings, monkeypatch) -> None:
    """A harder trail at the start: it cannot be excluded (the router must leave from it),
    so the route is answered and says how much."""
    hard = trip("hard", [single(800, level=4)], pieces=[piece(-80.0, 30.0)])
    monkeypatch.setattr(routing, "_route", lambda *a: pytest.fail("nothing to exclude"))
    chosen, info = settle([hard])
    assert chosen is hard
    assert info["limited"] == "no_way_round" and info["over_level_m"] == 800.0


def test_a_refused_round_keeps_the_best_so_far(readings, monkeypatch) -> None:
    hard = trip("hard", [road(100), single(800, level=3)])

    def refuse(*args):
        raise routing.RouterRefused(400, 442, "no path")

    monkeypatch.setattr(routing, "_route", refuse)
    chosen, info = settle([hard])
    assert chosen is hard and info["limited"] == "no_way_round" and info["rounds"] == 1


def test_rounds_stop_at_the_limit(readings, monkeypatch) -> None:
    hard = trip("hard", [road(100), single(800, level=4)])
    monkeypatch.setattr(
        routing,
        "_route",
        lambda *a: ({"trip": trip("still", [road(100), single(700, level=4)])}, False),
    )
    chosen, info = settle([hard])
    assert info["rounds"] == mtb.LEVEL_ROUNDS
    assert chosen["name"] == "still" and info["over_level_m"] == 700.0


def test_an_untraced_route_is_said(readings) -> None:
    chosen, info = settle([trip("x", [], untraced=True)])
    assert info["limited"] == "untraced" and info["candidates"] == 0


def test_the_level_is_clamped_and_defaults_to_2(readings) -> None:
    assert settle([trip("a", [road(10)])], max_level=None)[1]["max_level"] == 2
    assert settle([trip("a", [road(10)])], max_level=9)[1]["max_level"] == 4


# --- the second pass: the preferred level ranks the router's routes ---------------------------


def test_the_route_nearest_the_preferred_level_wins(readings) -> None:
    greens = trip("greens", [single(2000, level=1)])
    blacks = trip("blacks", [single(2000, level=3)])
    chosen, info = settle([greens, blacks], max_level=4, preferred=3)
    assert chosen["name"] == "blacks"
    assert info["preferred_level"] == 3 and info["max_level"] == 4
    assert info["easier_m"] == 0.0 and info["harder_m"] == 0.0
    chosen, info = settle([greens, blacks], max_level=4, preferred=1)
    assert chosen["name"] == "greens"


def test_easier_and_harder_than_preferred_are_said(readings) -> None:
    mixed = trip("mixed", [single(700, level=1), single(500, level=2), single(300, level=3)])
    _chosen, info = settle([mixed], max_level=3, preferred=2)
    assert info["easier_m"] == 700.0 and info["harder_m"] == 300.0
    assert info["over_level_m"] == 0.0 and info["level_step"] == mtbmode.LEVEL_STEP


def test_the_preferred_level_is_held_to_the_hardest(readings) -> None:
    _chosen, info = settle([trip("a", [road(10)])], max_level=2, preferred=4)
    assert info["preferred_level"] == 2
    # An old request with only the level: preferred min(2, it).
    assert settle([trip("a", [road(10)])], max_level=1)[1]["preferred_level"] == 1
    assert settle([trip("a", [road(10)])], max_level=4)[1]["preferred_level"] == 2


def test_reread_carries_the_preference(readings) -> None:
    mixed = trip("mixed", [single(400, level=1), single(600, level=3)])
    info = mtb.reread(mixed, "mtb", {}, "weekend", None, {}, 3, 3)
    assert info["preferred_level"] == 3 and info["easier_m"] == 400.0 and info["harder_m"] == 0.0


def test_the_answers_level_exclusions_are_handed_to_the_passes_after(readings, monkeypatch):
    # Before (the 2026-11-08 hunt, P1): the exclusions that steered the route off a trail
    # above the rider's level stayed inside `settle`, and the red pass's and the Avoid
    # pass's ways round were asked without them. After: they are handed on.
    hard = trip("hard", [road(200), single(800, level=4), road(200)])
    asked = []

    def route(variant, request, deadline):
        asked.append(request)
        return {"trip": trip("round", [road(1500), single(400)])}, False

    monkeypatch.setattr(routing, "_route", route)
    handed: list = []
    chosen, _info = mtb.settle(
        [hard], hard, {"locations": []}, "mtb", {}, "weekend", None, {}, 2, FAR_POINTS,
        level_excludes=handed,
    )  # fmt: skip
    assert chosen["name"] == "round"
    assert handed and handed == asked[0]["exclude_locations"]


def test_no_level_exclusions_are_handed_on_where_no_round_was_taken(readings) -> None:
    handed: list = []
    easy = trip("easy", [single(1000)])
    mtb.settle(
        [easy], easy, {"locations": []}, "mtb", {}, "weekend", None, {}, 2, FAR_POINTS,
        level_excludes=handed,
    )  # fmt: skip
    assert handed == []


def test_a_searched_route_chosen_is_held_to_the_guard(readings, monkeypatch) -> None:
    # The third routing hunt, C3-1: where the route chosen is the calm search's (a loop's
    # way back, a via detour), a level round, which re-asks the plan's own request, replaces
    # it only where `keeps` says so.
    searched = trip("searched", [road(200), single(800, level=4), road(200)])
    monkeypatch.setattr(
        routing, "_route", lambda *a: ({"trip": trip("round", [road(1500)])}, False)
    )
    chosen, info = mtb.settle(
        [searched], searched, {"locations": []}, "mtb", {}, "weekend", None, {}, 2, FAR_POINTS,
        keeps=lambda t: False,
    )  # fmt: skip
    assert chosen is searched and info["over_level_m"] == 800.0
    chosen, _info = mtb.settle(
        [searched], searched, {"locations": []}, "mtb", {}, "weekend", None, {}, 2, FAR_POINTS,
        keeps=lambda t: True,
    )  # fmt: skip
    assert chosen["name"] == "round"


def test_a_router_alternative_chosen_is_not_held_to_the_guard(readings, monkeypatch) -> None:
    # The router's alternative is the plan's own request answered: its rounds are as before.
    searched = trip("searched", [road(200), single(800, level=4), road(200)])
    alternative = trip("alternative", [road(200), single(300, level=3), road(200)])
    monkeypatch.setattr(
        routing, "_route", lambda *a: ({"trip": trip("round", [road(1500)])}, False)
    )
    chosen, _info = mtb.settle(
        [searched, alternative], searched, {"locations": []}, "mtb", {}, "weekend", None, {}, 2,
        FAR_POINTS, keeps=lambda t: pytest.fail("not asked"),
    )  # fmt: skip
    assert chosen["name"] == "round"


# --- The road round (r7 panel 2026-12-11, Mountain Bike 2.7) ---------------------------------


def settle_in_time(trips, keeps=None, left_s=100.0):
    return mtb.settle(
        trips, trips[0], {"locations": []}, "mtb", {}, "weekend",
        routing.Deadline(routing.clock() + left_s, 35), {}, 2, FAR_POINTS, keeps=keeps,
    )  # fmt: skip


def test_a_long_busy_run_is_asked_round_once_and_the_way_round_taken(readings, monkeypatch):
    """Caloosahatchee to Alva kept 2,100 m of LTS 3 in one run with one candidate, and Loch
    Raven 1,682 m of LTS 4: a breach only ranked what the router gave, and nothing was asked."""
    busy = trip("busy", [road(300), road(2100, tier=3), road(300)])
    asked = []

    def route(variant, request, deadline):
        asked.append(request)
        return {"trip": trip("round", [road(3600)], legs=[{"shape": "round"}])}, False

    monkeypatch.setattr(routing, "_route", route)
    chosen, info = settle_in_time([busy])
    assert chosen["name"] == "round" and len(asked) == 1
    assert asked[0]["exclude_locations"] and "alternates" not in asked[0]
    assert info["long_lts3_m"] == 0.0 and info["rounds"] == 0
    assert info["road_round"] == {
        "asked": True, "taken": True, "refused": None, "breach_m": 2100.0, "lts4_m": 0.0,
        "length_m": 2700.0,
        "found": {
            "length_m": 3600.0, "breach_m": 0.0, "lts4_m": 0.0, "trail_m": 0.0,
            "over_level_m": 0.0,
            "ranked_m": 3600.0, "kept_ranked_m": 2700.0 + mtbmode.LONG_LTS3_EXTRA * 2100.0,
            "decided_by": "price",
        },
    }  # fmt: skip


def test_a_way_round_that_costs_more_than_the_road_is_refused_with_its_figures(
    readings, monkeypatch
):
    busy = trip("busy", [road(300), road(1000, tier=3), road(300)])
    # 1,000 m of long LTS 3 is priced 3,000 m: a way round 3.5 km longer is not better.
    monkeypatch.setattr(
        routing,
        "_route",
        lambda *a: ({"trip": trip("round", [road(5100)], legs=[{"shape": "round"}])}, False),
    )
    chosen, info = settle_in_time([busy])
    assert chosen is busy and info["long_lts3_m"] == 1000.0
    said = info["road_round"]
    assert (said["asked"], said["taken"], said["refused"]) == (True, False, "not_better")
    assert said["found"]["ranked_m"] == 5100.0 and said["found"]["kept_ranked_m"] == 4600.0


def test_the_road_round_says_when_there_is_no_way_round(readings, monkeypatch):
    def refuse(*args):
        raise routing.RouterRefused(400, 442, "no path")

    busy = trip("busy", [road(300), road(1700, tier=4), road(300)])
    monkeypatch.setattr(routing, "_route", refuse)
    chosen, info = settle_in_time([busy])
    assert chosen is busy
    assert info["road_round"]["refused"] == "no_way_round" and info["road_round"]["asked"]
    # A busy road at the plan's own points cannot be excluded: not asked at all.
    monkeypatch.setattr(routing, "_route", lambda *a: pytest.fail("nothing to exclude"))
    at_start = trip("at start", [road(1700, tier=4)], pieces=[piece(-80.0, 30.0)])
    _chosen, info = settle_in_time([at_start])
    assert info["road_round"] == {
        "asked": False, "taken": False, "refused": "no_way_round", "breach_m": 1700.0,
        "lts4_m": 1700.0, "length_m": 1700.0,
    }  # fmt: skip


def test_the_road_round_is_not_asked_without_a_rounds_time_nor_for_a_crossing(
    readings, monkeypatch
):
    monkeypatch.setattr(routing, "_route", lambda *a: pytest.fail("not asked"))
    busy = trip("busy", [road(300), road(2100, tier=3), road(300)])
    _chosen, info = settle_in_time([busy], left_s=3.0)
    assert info["road_round"]["refused"] == "time" and not info["road_round"]["asked"]
    # 40 m of LTS 4 at a crossing, and a short LTS 3 gap: no round, nothing said.
    crossing = trip("crossing", [road(300), road(40, tier=4), road(300), road(500, tier=3)])
    _chosen, info = settle_in_time([crossing])
    assert "road_round" not in info


def test_a_searched_route_is_held_to_the_guard_in_the_road_round(readings, monkeypatch):
    searched = trip("searched", [road(300), road(2100, tier=3), road(300)])
    monkeypatch.setattr(
        routing,
        "_route",
        lambda *a: ({"trip": trip("round", [road(3600)], legs=[{"shape": "round"}])}, False),
    )
    chosen, info = settle_in_time([searched], keeps=lambda t: False)
    assert chosen is searched and info["road_round"]["refused"] == "held"


def test_the_route_itself_answered_again_is_said_apart(readings, monkeypatch):
    busy = trip("busy", [road(300), road(2100, tier=3), road(300)])
    monkeypatch.setattr(routing, "_route", lambda *a: ({"trip": dict(busy)}, False))
    chosen, info = settle_in_time([busy])
    assert chosen is busy and info["road_round"]["refused"] == "same_route"


def test_a_way_round_clear_of_lts4_is_taken_whatever_its_length(readings, monkeypatch):
    """The owner's criteria of 2026-10-11: LTS 4 and Avoid "only where no route without them
    exists". Loch Raven kept 1,682 m of LTS 4: at a price (7 road metres a metre) a way round
    more than 11.8 km longer was refused; the rule is a rank before length."""
    busy = trip("busy", [road(300), road(1700, tier=4), road(300)])
    monkeypatch.setattr(
        routing,
        "_route",
        lambda *a: ({"trip": trip("round", [road(20_000)], legs=[{"shape": "round"}])}, False),
    )
    chosen, info = settle_in_time([busy])
    assert chosen["name"] == "round" and info["lts4_m"] == 0.0
    said = info["road_round"]
    assert (said["taken"], said["lts4_m"], said["found"]["lts4_m"]) == (True, 1700.0, 0.0)
    # The ranked lengths alone would have kept the road: the figure that decided is beside them.
    assert said["found"]["ranked_m"] > said["found"]["kept_ranked_m"]
    assert said["found"]["decided_by"] == "lts4"
    assert info["lts4_slack_m"] == mtbmode.LTS4_SLACK_M


def test_a_way_round_that_still_rides_lts4_is_weighed_by_the_price(readings, monkeypatch):
    """r8 panel 2026-12-11, Mountain Bike 1: Loch Raven's road round took 24,354 m for
    8,335 m, 1,630 m of LTS 4 for 1,682 m: 52 m less ranked it first at any length. Not a
    route without: the price decides, and the answer says which decided."""
    busy = trip("busy", [road(4946), road(1707, tier=3), road(1682, tier=4)])
    monkeypatch.setattr(
        routing,
        "_route",
        lambda *a: (
            {
                "trip": trip(
                    "round",
                    [road(18_973), road(3751, tier=3), road(1630, tier=4)],
                    legs=[{"shape": "round"}],
                )
            },
            False,
        ),
    )
    chosen, info = settle_in_time([busy])
    assert chosen is busy and info["lts4_m"] == 1682.0
    said = info["road_round"]
    assert (said["asked"], said["taken"], said["refused"]) == (True, False, "not_better")
    assert said["found"]["decided_by"] == "price"
    assert said["found"]["ranked_m"] > said["found"]["kept_ranked_m"]
