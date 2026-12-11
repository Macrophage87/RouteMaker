"""Winding trails for Group Ride and Fast at plan time (`core.winding_round`, hunt 4 P4-1),
with the router, the route's reading and the segment table faked (and the table read once
against a scratch table).

Asked "Should Group Ride and Fast pay for winding trails the way Road Bike does?", the owner,
2026-11-09: "yes"; and of the round 4 fixes, "Ok. Make sure they are included."
"""

from __future__ import annotations

import pytest
from test_refine import BASE, context

from core import refine, route_cache, routing, winding_round
from routemaker import winding

# The way ids of the trips' pieces: a winding trail, a straight trail and a car-free parkway.
WINDING, STRAIGHT, PARKWAY = 11, 12, 13


def read_of(ways_tiers: list[tuple[int, str]], cost_s: float) -> refine.Analysis:
    """A route read: one 100 m piece per (way, tier), east along BASE's latitude."""
    pieces = [
        routing.Piece(way, BASE[0] + 0.01 + i * 1e-3, BASE[1], 100.0)
        for i, (way, _tier) in enumerate(ways_tiers)
    ]
    classes = [(tier, "path" if tier == "1" else "none") for _way, tier in ways_tiers]
    tiers = [tier for _way, tier in ways_tiers]
    stress = {"3": 1, "4": 2, "5": 3}
    return refine.Analysis(
        length_m=100.0 * len(tiers),
        cost_s=cost_s,
        exposure_m=sum(100.0 * stress.get(t, 0) for t in tiers),
        climb_m=0.0,
        pieces=pieces,
        classes=classes,
        events=[],
        lts4_m=100.0 * sum(t in "45" for t in tiers),
        lts3_m=100.0 * tiers.count("3"),
    )


# The hunt's weekend trip in small: 1.2 km of winding trail beside the car-free parkway the
# router would take for a little more cost.
ON_TRAIL = read_of([(STRAIGHT, "1")] * 4 + [(WINDING, "1")] * 12 + [(STRAIGHT, "1")] * 4, 2000.0)
ON_PARKWAY = read_of([(STRAIGHT, "1")] * 4 + [(PARKWAY, "1")] * 13 + [(STRAIGHT, "1")] * 4, 2060.0)
BUSY = read_of([(STRAIGHT, "1")] * 4 + [(PARKWAY, "4")] * 13 + [(STRAIGHT, "1")] * 4, 2010.0)


def trip(name: str) -> dict:
    return {"legs": [{"shape": name}], "summary": {"length": 2.0}}


class Fake:
    """The router (answers `answer` or raises it) and the readings (by the trip's shape)."""

    def __init__(
        self, monkeypatch, readings: dict, answer, winding_ways=frozenset({WINDING}), roads=None
    ):
        self.asked: list[dict] = []
        self.answer = answer
        # Group Ride's road route (`winding_round.ROADS_ASKED`), asked on the roads-only graph:
        # `roads` answers it, None has the router find none.
        self.roads = roads
        self.roads_asked: list[dict] = []
        monkeypatch.setattr(
            refine,
            "analyse",
            lambda trip, ctx, deadline, with_events=True: readings[trip["legs"][0]["shape"]],
        )
        monkeypatch.setattr(routing, "_call", self.call)
        monkeypatch.setattr(
            winding_round,
            "winding_ways",
            lambda schema, ways: {w for w in ways if w in winding_ways},
        )

    def call(self, variant, endpoint, payload, deadline):
        assert endpoint == "route"
        if variant == routing.Variant.NO_TRAIL.value:
            self.roads_asked.append(payload)
            if self.roads is None:
                raise routing.RouterRefused(400, 442, "no path could be found")
            return {"trip": self.roads}
        self.asked.append(payload)
        # A list answers each ask in turn.
        answer = self.answer.pop(0) if isinstance(self.answer, list) else self.answer
        if isinstance(answer, Exception):
            raise answer
        return {"trip": answer}


def ctx_for():
    ctx = context()
    ctx.points = [[BASE[0], BASE[1]], [BASE[0] + 0.05, BASE[1]]]
    return ctx


def test_it_runs_on_group_ride_fast_and_road_bike_only() -> None:
    assert winding_round.applies("group-ride") and winding_round.applies("fast")
    # Road Bike pays LTS 3 in its own graphs and the half step more here (review 01, 6).
    assert winding_round.applies("road-bike")
    # The rest share the standard graph without the price.
    for name in ("default", "trailmaxxing", "cargo", "mass-ride"):
        assert not winding_round.applies(name)


# Route-fitness review 01, finding 6 (2026-12-10): Road Bike rode Rock Creek Trail beside Beach
# Drive on a weekday, an LTS 3 street. Its graph already prices the winding trail at LTS 3, so
# the two tie; at plan time the trail reads strictly above the street.
ON_STREET = read_of([(STRAIGHT, "1")] * 4 + [(PARKWAY, "3")] * 13 + [(STRAIGHT, "1")] * 4, 2030.0)


def test_road_bike_reads_a_winding_trail_above_an_lts_3_street(monkeypatch) -> None:
    Fake(monkeypatch, {"trail": ON_TRAIL, "street": ON_STREET}, trip("street"))
    ctx = ctx_for()
    assert ON_TRAIL.score(ctx) < ON_STREET.score(ctx)
    answered, info = winding_round.settle(trip("trail"), ctx, road_bike=True)
    assert answered["legs"][0]["shape"] == "street" and info["taken"] is True
    # Group Ride and Fast keep the trail: for them the street is busier.
    Fake(monkeypatch, {"trail": ON_TRAIL, "street": ON_STREET}, trip("street"))
    answered, info = winding_round.settle(trip("trail"), ctx_for())
    assert answered["legs"][0]["shape"] == "trail" and info["taken"] is False


def test_road_bikes_charge_is_the_half_step_from_lts_3_to_lts_4() -> None:
    from routemaker import calm

    ctx = ctx_for()
    lts3, lts4 = calm.added_cost(refine.VALHALLA_DEFAULT_USE_ROADS)
    assert lts4 > lts3
    assert winding_round.charge_s(1000.0, ctx, road_bike=True) == pytest.approx(
        ctx.quiet_cost * 0.5 * (lts4 - lts3) / refine.QUIET_COST_FACTOR * 1000.0
    )


def test_road_bike_still_refuses_a_way_round_onto_lts_4(monkeypatch) -> None:
    Fake(monkeypatch, {"trail": ON_TRAIL, "busy": BUSY}, trip("busy"))
    answered, info = winding_round.settle(trip("trail"), ctx_for(), road_bike=True)
    assert answered["legs"][0]["shape"] == "trail" and info["taken"] is False


def test_the_winding_trail_is_read_at_lts_3_and_the_parkway_taken(monkeypatch) -> None:
    fake = Fake(monkeypatch, {"trail": ON_TRAIL, "parkway": ON_PARKWAY}, trip("parkway"))
    ctx = ctx_for()
    # Before the round the trail route scores better: the router's own choice.
    assert ON_TRAIL.score(ctx) < ON_PARKWAY.score(ctx)
    answered, info = winding_round.settle(trip("trail"), ctx)
    assert answered["legs"][0]["shape"] == "parkway"
    # Every route weighed is on the answer with the figures that decided (r8).
    (ask,) = info.pop("asks")
    assert ask == {
        "kind": "winding",
        "refused": None,
        "lts4_added_m": 0.0,
        "length_m": 2100.0,
        "kept_length_m": 2000.0,
        "removed_m": 1200.0,
        "real_lts4_added_m": 0.0,
        "lts4_allowed_m": 60.0,
        "lts3_added_m": 0.0,
    }
    assert info == {
        "winding_m": 0.0,
        "asked": True,
        "taken": True,
        "limited": None,
        "refused": None,
        "lts4_added_m": 0.0,
    }
    # The router was asked once, its own request with points on the winding trail excluded
    # and no alternatives.
    (payload,) = fake.asked
    assert "alternates" not in payload
    excluded = payload["exclude_locations"]
    assert excluded and all(
        BASE[0] + 0.01 + 4e-3 <= x["lon"] <= BASE[0] + 0.01 + 15e-3 for x in excluded
    )
    # And the later ways round keep off them too.
    assert ctx.level_excludes == excluded


def test_the_charge_is_what_lts_3_adds_in_the_routers_cost() -> None:
    ctx = ctx_for()
    assert winding_round.charge_s(1000.0, ctx) == pytest.approx(
        ctx.quiet_cost * refine.lts3_added_m(ctx) * 1000.0
    )
    assert winding_round.priced_score(ON_TRAIL, {WINDING}, ctx) == pytest.approx(
        ON_TRAIL.score(ctx) + winding_round.charge_s(1200.0, ctx)
    )


def test_a_little_winding_trail_asks_nothing(monkeypatch) -> None:
    short = read_of([(STRAIGHT, "1")] * 10 + [(WINDING, "1")] * 3, 2000.0)
    fake = Fake(monkeypatch, {"trail": short}, trip("parkway"))
    answered, info = winding_round.settle(trip("trail"), ctx_for())
    assert answered["legs"][0]["shape"] == "trail" and not fake.asked
    assert info["winding_m"] == 300.0 and info["asked"] is False


def test_a_way_round_onto_a_busy_road_is_refused(monkeypatch) -> None:
    Fake(monkeypatch, {"trail": ON_TRAIL, "busy": BUSY}, trip("busy"))
    answered, info = winding_round.settle(trip("trail"), ctx_for())
    assert answered["legs"][0]["shape"] == "trail"
    assert info["asked"] is True and info["taken"] is False
    # The answer says why (residual review 2026-12-10, C 4), and with what figures (r8):
    # 1,300 m of LTS 4 for 1,200 m of winding trail, which buys 60 m.
    assert info["refused"] == "lts4" and info["lts4_added_m"] == 1300.0
    (ask,) = info["asks"]
    assert ask["real_lts4_added_m"] == 1300.0 and ask["lts4_allowed_m"] == 60.0
    assert ask["removed_m"] == 1200.0 and ask["refused"] == "lts4"


# Route fitness review 2026-12-10 (06, findings 1 and 4): the round was asked and never taken.
# The way round that exists in the suburbs is an LTS 3 road beside the trail.
ON_ROAD = read_of([(STRAIGHT, "1")] * 4 + [(PARKWAY, "3")] * 12 + [(STRAIGHT, "1")] * 4, 1900.0)
ON_LONG_ROAD = read_of([(STRAIGHT, "1")] * 4 + [(PARKWAY, "3")] * 20, 1900.0)


def test_a_way_round_on_an_lts_3_road_is_no_busier_than_the_trail_read_at_lts_3(
    monkeypatch,
) -> None:
    """Why `winding.taken` was false on five trips: the score read the winding trail at LTS 3
    and the guard read it at LTS 1, so an LTS 3 road was always "busier" and refused."""
    Fake(monkeypatch, {"trail": ON_TRAIL, "road": ON_ROAD}, trip("road"))
    ctx = ctx_for()
    # The unpriced guard, as it was called before: refused.
    assert not refine.level_round_kept(ON_ROAD, ON_TRAIL, ctx)
    answered, info = winding_round.settle(trip("trail"), ctx)
    assert answered["legs"][0]["shape"] == "road" and info["taken"] is True


def test_more_lts_3_road_than_the_trail_it_replaces_is_still_busier(monkeypatch) -> None:
    # 2.0 km of LTS 3 for 1.2 km of winding trail.
    Fake(monkeypatch, {"trail": ON_TRAIL, "road": ON_LONG_ROAD}, trip("road"))
    answered, info = winding_round.settle(trip("trail"), ctx_for())
    assert answered["legs"][0]["shape"] == "trail" and info["taken"] is False


def test_lts_4_is_never_taken_for_a_trail(monkeypatch) -> None:
    # 500 m of LTS 4 weighs 1,000 m, under the 1,200 m the trail reads as: the hold refuses.
    short_busy = read_of(
        [(STRAIGHT, "1")] * 4 + [(PARKWAY, "4")] * 5 + [(STRAIGHT, "1")] * 11, 1900.0
    )
    Fake(monkeypatch, {"trail": ON_TRAIL, "busy": short_busy}, trip("busy"))
    answered, info = winding_round.settle(trip("trail"), ctx_for())
    assert answered["legs"][0]["shape"] == "trail" and info["taken"] is False


def test_lts_4_left_on_a_hill_does_not_buy_more_lts_4_on_the_flat(monkeypatch) -> None:
    """The hold reads the rated metres (`refine.rated_lts4_m`), not the hill-weighted
    `lts4_m`: 200 m of LTS 4 on a climb counted as 300 m does not let 300 m of LTS 4 in."""
    hilly = read_of([(PARKWAY, "4")] * 2 + [(STRAIGHT, "1")] * 6 + [(WINDING, "1")] * 12, 2000.0)
    hilly.lts4_m, hilly.exposure_m, hilly.flat_exposure_m = 300.0, 600.0, 400.0
    flat = read_of([(PARKWAY, "4")] * 3 + [(STRAIGHT, "1")] * 17, 1000.0)
    Fake(monkeypatch, {"trail": hilly, "busy": flat}, trip("busy"))
    answered, info = winding_round.settle(trip("trail"), ctx_for())
    assert answered["legs"][0]["shape"] == "trail" and info["taken"] is False


def test_avoid_is_never_taken_for_lts_4_and_a_trail(monkeypatch) -> None:
    # As many metres of Avoid as the route had of LTS 4: no more "LTS 4 and Avoid", but more
    # Avoid, which the trail's 1,200 m read at LTS 3 would otherwise pay for.
    with_lts4 = read_of(
        [(PARKWAY, "4")] * 3 + [(STRAIGHT, "1")] * 5 + [(WINDING, "1")] * 12, 2000.0
    )
    with_avoid = read_of([(PARKWAY, "5")] * 3 + [(STRAIGHT, "1")] * 17, 1000.0)
    Fake(monkeypatch, {"trail": with_lts4, "busy": with_avoid}, trip("busy"))
    answered, info = winding_round.settle(trip("trail"), ctx_for())
    assert answered["legs"][0]["shape"] == "trail" and info["taken"] is False
    assert info["refused"] == "avoid"


class TestGroupRidesPathRule:
    """Route fitness review 2026-12-10 (06, findings 1, 4, 9): Group Ride rode like Default,
    14.4 mi of unpaved towpath and lake paths. Its round reads every shared path and unpaved
    way at LTS 3, not only the winding ones."""

    def test_it_is_group_rides_alone(self) -> None:
        assert winding_round.paths_priced("group-ride")
        for name in ("fast", "road-bike", "default", "gravel", "mass-ride"):
            assert not winding_round.paths_priced(name)

    def fake(self, monkeypatch, readings, answer, roads=None) -> Fake:
        fake = Fake(monkeypatch, readings, answer, roads=roads)
        # The straight trail and the winding one are both paths; the parkway is a road.
        monkeypatch.setattr(
            winding_round,
            "path_ways",
            lambda schema, ways: {w for w in ways if w in (WINDING, STRAIGHT)},
        )
        return fake

    def test_a_straight_shared_path_is_priced_on_group_ride_and_not_on_fast(
        self, monkeypatch
    ) -> None:
        on_path = read_of([(STRAIGHT, "1")] * 20, 2000.0)
        on_road = read_of([(PARKWAY, "2")] * 20, 2060.0)
        fake = self.fake(monkeypatch, {"path": on_path, "road": on_road}, trip("road"))
        # Fast: no winding trail, nothing asked.
        answered, info = winding_round.settle(trip("path"), ctx_for())
        assert answered["legs"][0]["shape"] == "path" and not fake.asked
        # Group Ride: 2 km of shared path read at LTS 3, the quiet road taken.
        answered, info = winding_round.settle(trip("path"), ctx_for(), paths=True)
        assert answered["legs"][0]["shape"] == "road"
        assert info["asked"] is True and info["taken"] is True and info["winding_m"] == 0.0

    def test_an_unpaved_road_is_priced_unless_the_rider_asked_for_dirt(self, monkeypatch) -> None:
        gravel = read_of([(PARKWAY, "1")] * 20, 2000.0)
        gravel.classes = [routing.PieceClass("1", "none", unpaved=True) for _ in gravel.classes]
        paved = read_of([(PARKWAY + 1, "2")] * 20, 2060.0)
        fake = self.fake(monkeypatch, {"gravel": gravel, "paved": paved}, trip("paved"))
        answered, info = winding_round.settle(trip("gravel"), ctx_for(), paths=True)
        assert answered["legs"][0]["shape"] == "gravel" and not fake.asked
        answered, info = winding_round.settle(trip("gravel"), ctx_for(), paths=True, unpaved=True)
        assert answered["legs"][0]["shape"] == "paved" and info["taken"] is True

    def test_a_long_path_is_asked_round_along_its_whole_length(self) -> None:
        # 10 km of towpath: 60 points at 40 m would cover its first 2.4 km only.
        towpath = read_of([(STRAIGHT, "1")] * 100, 9000.0)
        points = winding_round.exclusion_points(towpath, {STRAIGHT}, [])
        assert 50 <= len(points) <= winding_round.POINTS_PER_ROUND
        assert points[-1][0] > BASE[0] + 0.01 + 90e-3

    def test_the_way_round_with_more_turns_is_charged_for_them(self, monkeypatch) -> None:
        on_path = read_of([(STRAIGHT, "1")] * 20, 2000.0)
        twisty = read_of([(PARKWAY, "2")] * 20, 2060.0)
        twisty.turns = 40
        self.fake(monkeypatch, {"path": on_path, "road": twisty}, trip("road"))
        ctx = ctx_for()
        assert winding_round.priced_score(twisty, set(), ctx, turns=True) > (
            winding_round.priced_score(twisty, set(), ctx)
        )
        answered, info = winding_round.settle(trip("path"), ctx, paths=True)
        assert answered["legs"][0]["shape"] == "path" and info["taken"] is False
        assert info["refused"] == "score"

    # Residual review 2026-12-10 (A 3, C 4): Bethesda to Poolesville kept 14.3 mi of unpaved
    # towpath. Its route had 21 m of LTS 4 and the round held the way round to that plus 1 m,
    # so no road route outside the city could be taken.
    ON_PATH = read_of([(STRAIGHT, "1")] * 20, 2000.0)

    def on_road(self, lts4: int, tier: str = "4") -> refine.Analysis:
        """A road route, `lts4` of its twenty 100 m pieces at LTS 4 (or `tier`)."""
        return read_of([(PARKWAY, tier)] * lts4 + [(PARKWAY, "2")] * (20 - lts4), 2060.0)

    def test_a_short_stretch_of_lts_4_is_traded_for_a_long_path(self, monkeypatch) -> None:
        # 2 km of path off the route allows 200 m of LTS 4 (1 m for each 10 m).
        assert winding_round.lts4_allowed_m(2000.0, paths=True) == 200.0
        self.fake(monkeypatch, {"path": self.ON_PATH, "road": self.on_road(2)}, trip("road"))
        answered, info = winding_round.settle(trip("path"), ctx_for(), paths=True)
        assert answered["legs"][0]["shape"] == "road"
        assert info["taken"] is True and info["refused"] is None
        assert info["lts4_added_m"] == 200.0

    def test_more_lts_4_than_the_trade_allows_is_refused_and_the_answer_says_so(
        self, monkeypatch
    ) -> None:
        self.fake(monkeypatch, {"path": self.ON_PATH, "road": self.on_road(3)}, trip("road"))
        answered, info = winding_round.settle(trip("path"), ctx_for(), paths=True)
        assert answered["legs"][0]["shape"] == "path" and info["taken"] is False
        assert info["refused"] == "lts4" and info["lts4_added_m"] == 300.0

    def test_the_trade_is_group_rides_and_never_buys_avoid(self, monkeypatch) -> None:
        # Fast and Road Bike trade at half the rate (r8), and never less than a trace's rounding.
        assert winding_round.lts4_allowed_m(2000.0, paths=False) == 100.0
        assert winding_round.lts4_allowed_m(0.0, paths=False) == refine.LTS4_SLACK_M
        self.fake(monkeypatch, {"path": self.ON_PATH, "road": self.on_road(1, "5")}, trip("road"))
        answered, info = winding_round.settle(trip("path"), ctx_for(), paths=True)
        assert answered["legs"][0]["shape"] == "path" and info["refused"] == "avoid"

    def test_a_route_that_still_rides_most_of_the_paths_is_asked_round_again(
        self, monkeypatch
    ) -> None:
        """Sixty points over 30 km leave gaps: the router's way round hops back onto the path
        between them. The second ask starts from that route and keeps the first's points."""
        hops = read_of([(PARKWAY, "2")] * 5 + [(STRAIGHT, "1")] * 15, 2010.0)
        road = self.on_road(0)
        fake = self.fake(
            monkeypatch,
            {"path": self.ON_PATH, "hops": hops, "road": road},
            [trip("hops"), trip("road")],
        )
        answered, info = winding_round.settle(trip("path"), ctx_for(), paths=True)
        assert answered["legs"][0]["shape"] == "road" and len(fake.asked) == 2
        assert info["taken"] is True and info["winding_m"] == 0.0
        first, second = (ask["exclude_locations"] for ask in fake.asked)
        assert second[: len(first)] == first and len(second) > len(first)

    def test_a_route_off_most_of_the_paths_is_not_asked_again(self, monkeypatch) -> None:
        mostly = read_of([(PARKWAY, "2")] * 12 + [(STRAIGHT, "1")] * 8, 2010.0)
        fake = self.fake(monkeypatch, {"path": self.ON_PATH, "mostly": mostly}, [trip("mostly")])
        answered, info = winding_round.settle(trip("path"), ctx_for(), paths=True)
        assert answered["legs"][0]["shape"] == "mostly" and len(fake.asked) == 1
        assert info["winding_m"] == 800.0

    def test_where_every_path_cannot_be_left_the_dirt_is_asked_round_alone(
        self, monkeypatch
    ) -> None:
        """One ask had to clear every path at once: a paved trail out of town, then the
        towpath. Refused, the pack still leaves the dirt."""
        both = read_of([(STRAIGHT, "1")] * 10 + [(PARKWAY, "1")] * 10, 2000.0)
        both.classes = [
            routing.PieceClass("1", "path", unpaved=index >= 10)
            for index in range(len(both.classes))
        ]
        paved = read_of([(STRAIGHT, "1")] * 10 + [(PARKWAY + 1, "2")] * 10, 2060.0)
        fake = self.fake(
            monkeypatch,
            {"both": both, "busy": self.on_road(6), "paved": paved},
            [trip("busy"), trip("paved")],
        )
        answered, info = winding_round.settle(trip("both"), ctx_for(), paths=True, unpaved=True)
        assert answered["legs"][0]["shape"] == "paved" and len(fake.asked) == 2
        assert info["taken"] is True and info["refused"] is None and info["winding_m"] == 1000.0
        # The second ask's points are on the dirt half only.
        assert all(x["lon"] >= BASE[0] + 0.01 + 10e-3 for x in fake.asked[1]["exclude_locations"])

    def test_fast_asks_once(self, monkeypatch) -> None:
        fake = Fake(monkeypatch, {"trail": ON_TRAIL, "busy": BUSY}, [trip("busy")])
        winding_round.settle(trip("trail"), ctx_for())
        assert len(fake.asked) == 1

    def test_a_second_ask_out_of_time_keeps_the_first_route(self, monkeypatch) -> None:
        hops = read_of([(PARKWAY, "2")] * 5 + [(STRAIGHT, "1")] * 15, 2010.0)
        self.fake(
            monkeypatch,
            {"path": self.ON_PATH, "hops": hops},
            [trip("hops"), routing.DeadlineExceeded("late")],
        )
        answered, info = winding_round.settle(trip("path"), ctx_for(), paths=True)
        assert answered["legs"][0]["shape"] == "hops"
        assert info["taken"] is True and info["limited"] == "time"


class TestGroupRidesRoadRoute:
    """Residual panel 2026-12-11, Group Ride 1, 3 and 4: the path rule was asked on 22 plans
    and taken on none. Its asks hopped to the next path; the road route was never weighed.
    Street cycletracks were priced as shared paths; dirt only tied an LTS 3 street."""

    ON_PATH = TestGroupRidesPathRule.ON_PATH

    def fake(self, monkeypatch, readings, answer, roads=None) -> Fake:
        return TestGroupRidesPathRule().fake(monkeypatch, readings, answer, roads=roads)

    def test_the_road_route_is_weighed_and_taken_where_the_hop_was_refused(
        self, monkeypatch
    ) -> None:
        # Rockville to Poolesville in small: the exclusion ask hops onto a busier road, the
        # roads-only graph's route is the club roads, calm and off the towpath.
        hop = read_of([(PARKWAY, "4")] * 6 + [(PARKWAY, "2")] * 14, 2060.0)
        clubs = read_of([(PARKWAY + 1, "2")] * 20, 2040.0)
        fake = self.fake(
            monkeypatch,
            {"path": self.ON_PATH, "hop": hop, "clubs": clubs},
            [trip("hop")],
            roads=trip("clubs"),
        )
        answered, info = winding_round.settle(trip("path"), ctx_for(), paths=True)
        assert answered["legs"][0]["shape"] == "clubs"
        assert info["taken"] is True and info["roads"] == "taken" and info["refused"] is None
        assert [ask["kind"] for ask in info["asks"]] == ["paths", "roads"]
        assert info["asks"][0]["refused"] == "lts4"
        # One road ask, of the plan's own request on the roads-only graph.
        assert len(fake.roads_asked) == 1
        assert not fake.roads_asked[0].get("exclude_locations")

    def test_without_the_road_route_the_path_rule_did_not_fire(self, monkeypatch) -> None:
        monkeypatch.setattr(winding_round, "ROADS_ASKED", False)
        hop = read_of([(PARKWAY, "4")] * 6 + [(PARKWAY, "2")] * 14, 2060.0)
        clubs = read_of([(PARKWAY + 1, "2")] * 20, 2040.0)
        fake = self.fake(
            monkeypatch,
            {"path": self.ON_PATH, "hop": hop, "clubs": clubs},
            [trip("hop")],
            roads=trip("clubs"),
        )
        answered, info = winding_round.settle(trip("path"), ctx_for(), paths=True)
        assert answered["legs"][0]["shape"] == "path" and not fake.roads_asked

    def test_a_busier_road_route_is_refused_by_the_same_tests(self, monkeypatch) -> None:
        busy = read_of([(PARKWAY, "4")] * 6 + [(PARKWAY, "2")] * 14, 2040.0)
        self.fake(
            monkeypatch,
            {"path": self.ON_PATH, "busy": busy},
            routing.RouterRefused(400, 442, "none"),
            roads=trip("busy"),
        )
        answered, info = winding_round.settle(trip("path"), ctx_for(), paths=True)
        assert answered["legs"][0]["shape"] == "path" and info["roads"] == "lts4"
        assert info["taken"] is False

    def test_fast_and_road_bike_ask_no_road_route(self, monkeypatch) -> None:
        fake = Fake(monkeypatch, {"trail": ON_TRAIL, "busy": BUSY}, [trip("busy")], roads=trip("x"))
        winding_round.settle(trip("trail"), ctx_for())
        winding_round.settle(trip("trail"), ctx_for(), road_bike=True)
        assert not fake.roads_asked

    def test_dirt_is_priced_above_an_lts_3_street(self) -> None:
        """A dirt towpath against an LTS 3 road of the same length and cost: read only at
        LTS 3 the two tied; now the dirt pays the half step, and rough dirt LTS 4's step."""
        ctx = ctx_for()
        towpath = read_of([(STRAIGHT, "1")] * 20, 2000.0)
        towpath.classes = [routing.PieceClass("1", "path", unpaved=True) for _ in range(20)]
        rough = read_of([(STRAIGHT, "1")] * 20, 2000.0)
        rough.classes = [
            routing.PieceClass("1", "path", unpaved=True, rough=True) for _ in range(20)
        ]
        road = read_of([(PARKWAY, "3")] * 20, 2000.0)
        tied = winding_round.charge_s(2000.0, ctx) + towpath.score(ctx)
        assert winding_round.priced_score(towpath, set(), ctx, True, True) > tied
        assert winding_round.priced_score(rough, set(), ctx, True, True) > (
            winding_round.priced_score(towpath, set(), ctx, True, True)
        )
        from routemaker import calm

        lts3, lts4 = calm.added_cost(refine.VALHALLA_DEFAULT_USE_ROADS)
        step = ctx.quiet_cost * (lts4 - lts3) / refine.QUIET_COST_FACTOR
        assert winding_round.surface_s(towpath, ctx) == pytest.approx(0.5 * step * 2000.0)
        assert winding_round.surface_s(rough, ctx) == pytest.approx(1.0 * step * 2000.0)
        assert winding_round.surface_s(road, ctx) == 0.0

    def test_a_street_cycletrack_is_not_a_shared_path(self) -> None:
        from routemaker.classes import TrailKind
        from routemaker.stress import trail_rule

        sql, params = winding_round.cycletrack_sql({"facility", "sidepath_name"})
        # Any cycleway rule text: the rebuild writes the rule from the tags alone and the
        # facility with the geometry (r8), so a DC cycletrack is "(cycleway, open)".
        assert params[:2] == [
            "protected",
            [
                trail_rule("cycleway", TrailKind.SIDEPATH),
                trail_rule("cycleway", TrailKind.OPEN),
                trail_rule("cycleway"),
            ],
        ]
        assert params[2] == ["path beside %", "sidewalk beside %"]
        assert "sidepath_name" in sql
        # A table without the facility column cannot tell: every trail is a path, as before.
        assert winding_round.cycletrack_sql(set()) == ("FALSE", [])


def test_a_way_round_the_guard_refuses_is_not_taken(monkeypatch) -> None:
    Fake(monkeypatch, {"trail": ON_TRAIL, "parkway": ON_PARKWAY}, trip("parkway"))
    answered, info = winding_round.settle(trip("trail"), ctx_for(), keeps=lambda again: False)
    assert answered["legs"][0]["shape"] == "trail" and info["taken"] is False
    assert info["refused"] == "searched"


@pytest.mark.parametrize(
    ("failure", "limited"),
    [
        (routing.RouterRefused(400, 442, "no path"), "no_way_round"),
        (routing.DeadlineExceeded("late"), "time"),
    ],
)
def test_the_router_failing_keeps_the_route(monkeypatch, failure, limited) -> None:
    Fake(monkeypatch, {"trail": ON_TRAIL}, failure)
    answered, info = winding_round.settle(trip("trail"), ctx_for())
    assert answered["legs"][0]["shape"] == "trail" and info["limited"] == limited


def test_a_newer_plan_still_ends_the_plan(monkeypatch) -> None:
    Fake(monkeypatch, {"trail": ON_TRAIL}, routing.PlanCancelled("replaced"))
    with pytest.raises(routing.PlanCancelled):
        winding_round.settle(trip("trail"), ctx_for())


def test_a_round_cut_short_by_time_is_not_kept_in_the_cache() -> None:
    body = {"variant": "weekend", "winding": {"limited": "time"}}
    assert route_cache.keepable(body, "weekend", 0) is False
    assert route_cache.keepable({**body, "winding": {"limited": None}}, "weekend", 0) is True


def zigzag(lon0: float, lat0: float, n: int, step: float = 3e-4) -> list[tuple[float, float]]:
    """A line that turns back and forth at each vertex (a winding trail)."""
    return [(lon0 + i * step, lat0 + (step if i % 2 else 0.0)) for i in range(n)]


def wkt(points) -> str:
    return "LINESTRING(" + ", ".join(f"{x} {y}" for x, y in points) + ")"


@pytest.mark.django_db(transaction=True)
def test_the_table_is_read_by_the_ways_whole_line(segment_schemas) -> None:
    from django.db import connection

    live = segment_schemas[0]
    bends = zigzag(BASE[0], BASE[1], 9)
    straight = [(BASE[0] + i * 1e-3, BASE[1] + 0.01) for i in range(9)]
    assert winding.is_winding(bends) and not winding.is_winding(straight)
    rows = [
        # A winding trail in two segments, its own ordinals.
        (21, 0, bends[:5], True),
        (21, 1, bends[4:], True),
        (22, 0, straight, True),
        # A road that winds is no trail: Road Bike's graph does not price it either.
        (23, 0, [(x, y + 0.02) for x, y in bends], False),
    ]
    with connection.cursor() as cursor:
        for way, ordinal, points, trail in rows:
            cursor.execute(
                f"INSERT INTO {live}.segment (osm_way_id, ordinal, geometry, stress_tier, "
                "stress_rule, is_trail_class) VALUES (%s, %s, ST_GeomFromText(%s, 4326), 1, "
                "'x', %s)",
                [way, ordinal, wkt(points), trail],
            )
    assert winding_round.winding_ways(live, [21, 22, 23, 24, 0]) == {21}


@pytest.mark.django_db(transaction=True)
def test_path_ways_leaves_out_a_street_cycletrack(segment_schemas) -> None:
    """Residual panel 2026-12-11, Group Ride 4: 20th Street NW's cycletrack was priced as the
    Riverwalk. A cycleway beside a road (the protected facility) is a street cycletrack and
    keeps its rating; a shared path beside a road and an off-road path are still priced."""
    from django.db import connection

    from core import segment_info
    from routemaker.classes import TrailKind
    from routemaker.stress import trail_rule

    live = segment_schemas[0]
    segment_info.forget_columns()
    line = [(BASE[0], BASE[1]), (BASE[0] + 1e-3, BASE[1])]
    track = trail_rule("cycleway", TrailKind.SIDEPATH)
    rows = [
        # 20th Street NW: a cycleway beside the road, named for it.
        (31, "protected", track, "20th Street Northwest protected bike lane"),
        # The same, with a name of its own.
        (32, "protected", track, None),
        # A shared sidepath beside a road (a footway signed for bicycles).
        (33, "protected", trail_rule("footway", TrailKind.SIDEPATH), "path beside Kemp Mill Road"),
        # A cycleway beside a road that people on foot share.
        (34, "protected", track, "path beside Maryland Avenue Northeast"),
        # The Riverwalk: an off-road path.
        (35, "path", trail_rule("cycleway", TrailKind.OPEN), None),
        # r7 panel, Group Ride 5: a DC cycletrack with a name of its own, protected by the
        # road beside it (`cycleway=separate`), not by its own tags: the rule says "open".
        (36, "protected", trail_rule("cycleway", TrailKind.OPEN), None),
        # A footway a bicycle may ride beside such a road is still shared with people on foot.
        (37, "protected", trail_rule("footway", TrailKind.OPEN), None),
    ]
    with connection.cursor() as cursor:
        for way, facility, rule, side in rows:
            cursor.execute(
                f"INSERT INTO {live}.segment (osm_way_id, ordinal, geometry, stress_tier, "
                "stress_rule, is_trail_class, facility, sidepath_name) "
                "VALUES (%s, 0, ST_GeomFromText(%s, 4326), 1, %s, true, %s, %s)",
                [way, wkt(line), rule, facility, side],
            )
    assert winding_round.path_ways(live, [31, 32, 33, 34, 35, 36, 37]) == {33, 34, 35, 37}


class TestTheTradeAtRoundEight:
    """The r7 panel (2026-12-11), group E: the winding round's LTS 4 hold was all or nothing
    for Road Bike and Fast, Group Ride's trade counted LTS 3.5 as half of LTS 4, the dirt was
    never asked round after a taken ask, and the road route was asked at the busier rung."""

    # 2 km of winding trail, as Kensington's Rock Creek Trail (kept for 34 m of main road).
    TRAIL = read_of([(WINDING, "1")] * 20, 2000.0)

    def street(self, lts4: int) -> refine.Analysis:
        return read_of([(PARKWAY, "4")] * lts4 + [(PARKWAY, "3")] * (20 - lts4), 1900.0)

    def test_road_bike_trades_a_short_stretch_of_lts_4_for_a_long_winding_trail(
        self, monkeypatch
    ) -> None:
        # 100 m of main road for 2 km of winding trail: 1 m in 20.
        Fake(monkeypatch, {"trail": self.TRAIL, "street": self.street(1)}, trip("street"))
        answered, info = winding_round.settle(trip("trail"), ctx_for(), road_bike=True)
        assert answered["legs"][0]["shape"] == "street" and info["taken"] is True
        assert info["asks"][0]["real_lts4_added_m"] == 100.0
        assert info["asks"][0]["lts4_allowed_m"] == 100.0

    def test_more_than_the_trade_is_still_refused_with_its_figures(self, monkeypatch) -> None:
        Fake(monkeypatch, {"trail": self.TRAIL, "street": self.street(2)}, trip("street"))
        answered, info = winding_round.settle(trip("trail"), ctx_for(), road_bike=True)
        assert answered["legs"][0]["shape"] == "trail" and info["refused"] == "lts4"
        (ask,) = info["asks"]
        assert (ask["real_lts4_added_m"], ask["lts4_allowed_m"]) == (200.0, 100.0)
        assert (ask["length_m"], ask["kept_length_m"]) == (2000.0, 2000.0)

    def test_road_bike_asks_round_the_longest_run_alone_after_a_refusal(self, monkeypatch) -> None:
        """Two winding trails on one ride: the way round both is a main road, the way round
        the longer alone is an LTS 3 street. One ask for both was all or nothing."""
        two = read_of(
            [(WINDING, "1")] * 10 + [(STRAIGHT, "1")] * 5 + [(WINDING + 100, "1")] * 6, 2100.0
        )
        both_off = read_of([(PARKWAY, "4")] * 10 + [(PARKWAY, "3")] * 11, 2000.0)
        long_off = read_of(
            [(PARKWAY, "3")] * 10 + [(STRAIGHT, "1")] * 5 + [(WINDING + 100, "1")] * 6, 2050.0
        )
        fake = Fake(
            monkeypatch,
            {"two": two, "both": both_off, "long": long_off},
            [trip("both"), trip("long")],
            winding_ways=frozenset({WINDING, WINDING + 100}),
        )
        answered, info = winding_round.settle(trip("two"), ctx_for(), road_bike=True)
        assert answered["legs"][0]["shape"] == "long" and info["taken"] is True
        assert [(a["kind"], a["refused"]) for a in info["asks"]] == [
            ("winding", "lts4"),
            ("run", None),
        ]
        assert info["winding_m"] == 600.0
        first, second = (ask["exclude_locations"] for ask in fake.asked)
        # The second ask's points are on the longer trail only (the first ten pieces).
        assert len(second) < len(first)
        assert all(x["lon"] < BASE[0] + 0.01 + 10e-3 for x in second)

    def test_one_run_is_not_asked_twice(self, monkeypatch) -> None:
        fake = Fake(monkeypatch, {"trail": self.TRAIL, "street": self.street(2)}, [trip("street")])
        winding_round.settle(trip("trail"), ctx_for(), road_bike=True)
        assert len(fake.asked) == 1

    def test_runs_join_across_a_road_crossing_and_come_longest_first(self) -> None:
        read = read_of(
            [(WINDING, "1")] * 3 + [(PARKWAY, "2")] * 5 + [(WINDING, "1")] * 4
            + [(PARKWAY, "2")] + [(WINDING, "1")] * 2,
            0.0,
        )  # fmt: skip
        assert winding_round.runs(read, {WINDING}) == [[8, 9, 10, 11, 13, 14], [0, 1, 2]]

    def test_group_rides_trade_counts_real_lts_4_not_lts_3_5_at_half(self, monkeypatch) -> None:
        """Bethesda to Poolesville by the club roads: country roads rated LTS 3.5. Counted at
        half a metre of LTS 4 each, 1 km of them was 500 m against the 200 m that 2 km of path
        buys, and the road route was refused "lts4"."""
        clubs = read_of([(PARKWAY, "3")] * 10 + [(PARKWAY, "2")] * 10, 1900.0)
        clubs.classes = [
            routing.PieceClass("3", "none", half=True) if index < 10 else cls
            for index, cls in enumerate(clubs.classes)
        ]
        assert refine.rated_lts4_m(clubs) == 500.0 and winding_round.real_lts4_m(clubs) == 0.0
        on_path = TestGroupRidesPathRule.ON_PATH
        TestGroupRidesPathRule().fake(monkeypatch, {"path": on_path, "clubs": clubs}, trip("clubs"))
        answered, info = winding_round.settle(trip("path"), ctx_for(), paths=True)
        assert answered["legs"][0]["shape"] == "clubs" and info["refused"] is None
        assert info["lts4_added_m"] == 500.0 and info["asks"][0]["real_lts4_added_m"] == 0.0

    def test_the_dirt_is_asked_round_alone_after_a_taken_ask(self, monkeypatch) -> None:
        """Georgetown to Great Falls: the first ask was taken (+12 m) and still rode the dirt
        towpath beside the paved trail; the second ask was for every path again."""
        both = read_of([(STRAIGHT, "1")] * 12 + [(PARKWAY, "1")] * 8, 2000.0)
        both.classes = [
            routing.PieceClass("1", "path", unpaved=index >= 12)
            for index in range(len(both.classes))
        ]
        # Off most of the paved path, still on the dirt.
        partly = read_of([(PARKWAY + 1, "2")] * 12 + [(PARKWAY, "1")] * 8, 1990.0)
        partly.classes = [
            routing.PieceClass("1", "path", unpaved=True) if index >= 12 else cls
            for index, cls in enumerate(partly.classes)
        ]
        paved = read_of([(PARKWAY + 1, "2")] * 20, 2000.0)
        fake = TestGroupRidesPathRule().fake(
            monkeypatch,
            {"both": both, "partly": partly, "paved": paved},
            [trip("partly"), trip("paved")],
        )
        answered, info = winding_round.settle(trip("both"), ctx_for(), paths=True, unpaved=True)
        # 800 m of 2,000 m left: under AGAIN_SHARE, so the round used to stop here.
        assert answered["legs"][0]["shape"] == "paved" and len(fake.asked) == 2
        assert [a["kind"] for a in info["asks"]] == ["paths", "dirt"]
        added = fake.asked[1]["exclude_locations"][len(fake.asked[0]["exclude_locations"]) :]
        assert added and all(x["lon"] >= BASE[0] + 0.01 + 12e-3 for x in added)

    def test_the_road_route_is_asked_with_the_riders_own_request(self, monkeypatch) -> None:
        """Rockville to Poolesville: the direct guard refitted the plan to a busier slider
        position, and the roads graph asked at that position answered with the arterial."""
        clubs = read_of([(PARKWAY + 1, "2")] * 20, 2040.0)
        fake = TestGroupRidesPathRule().fake(
            monkeypatch,
            {"path": TestGroupRidesPathRule.ON_PATH, "clubs": clubs},
            routing.RouterRefused(400, 442, "none"),
            roads=trip("clubs"),
        )
        ctx = ctx_for()
        ctx.request = {**ctx.request, "costing_options": {"bicycle": {"use_roads": 0.9}}}
        ctx.own_request = {
            **ctx.request, "costing_options": {"bicycle": {"use_roads": 0.4}}, "alternates": 2
        }  # fmt: skip
        answered, info = winding_round.settle(trip("path"), ctx, paths=True)
        assert answered["legs"][0]["shape"] == "clubs" and info["roads"] == "taken"
        (asked,) = fake.roads_asked
        assert asked["costing_options"] == {"bicycle": {"use_roads": 0.4}}
        assert "alternates" not in asked
        # The path asks are still the plan's request (the route being replaced is its answer).
        assert all(a["costing_options"] == {"bicycle": {"use_roads": 0.9}} for a in fake.asked)


class TestTheSearchedTestReadsThePricedWays:
    """Round 9 (the r8 panel of 2026-12-11, Road Bike 3, Group Ride new 1). The plan's further
    test (`refine.level_round_keeps`) read a winding trail, a shared path and a dry dirt
    towpath at the LTS 1 they are rated, so the road route the round's own guard had passed
    was refused "searched" as busier: Road Bike, Laurel to College Park (8,668 m of winding
    trail off, 1.07 mi shorter); Group Ride, Rockville to Poolesville (the club roads, 2.9 mi
    shorter, against 16.0 km of dirt)."""

    def test_road_bike_takes_the_street_off_a_searched_winding_trail(self, monkeypatch) -> None:
        Fake(monkeypatch, {"trail": ON_TRAIL, "street": ON_STREET}, trip("street"))
        ctx = ctx_for()
        searched = trip("trail")
        keeps = refine.level_round_keeps(searched, ctx)
        # Read at their ratings the street is busier than the trail, which is what refused it.
        assert keeps(trip("street")) is False
        answered, info = winding_round.settle(searched, ctx, keeps=keeps, road_bike=True)
        assert answered["legs"][0]["shape"] == "street" and info["taken"] is True
        assert info["refused"] is None and "guard_m" not in info["asks"][0]

    def test_group_ride_takes_the_road_off_a_searched_dry_towpath(self, monkeypatch) -> None:
        dirt = routing.PieceClass("1", "path", True, rough=True)
        towpath = read_of([(STRAIGHT, "1")] * 4 + [(77, "1")] * 30 + [(STRAIGHT, "1")] * 4, 3800.0)
        towpath.classes[4:34] = [dirt] * 30
        ends = [(STRAIGHT, "1")] * 4
        road = read_of(ends + [(PARKWAY, "3")] * 24 + ends, 3900.0)
        Fake(monkeypatch, {"towpath": towpath, "road": road}, trip("road"), winding_ways=set())
        monkeypatch.setattr(winding_round, "path_ways", lambda schema, ways: set())
        monkeypatch.setattr(winding_round, "ROADS_ASKED", False)
        ctx = ctx_for()
        searched = trip("towpath")
        keeps = refine.level_round_keeps(searched, ctx)
        assert keeps(trip("road")) is False
        answered, info = winding_round.settle(searched, ctx, keeps=keeps, paths=True, unpaved=True)
        assert answered["legs"][0]["shape"] == "road" and info["taken"] is True

    def test_a_route_busier_than_the_searched_one_is_still_refused_and_says_its_sides(
        self, monkeypatch
    ) -> None:
        Fake(monkeypatch, {"trail": ON_TRAIL, "busy": BUSY}, trip("busy"))
        ctx = ctx_for()
        keeps = refine.level_round_keeps(trip("trail"), ctx)
        why, sides = winding_round._searched(keeps, trip("busy"), BUSY, {WINDING}, ctx, False, True)
        assert why == "searched" and sides["asked"] > sides["allowed"] > 0

    def test_a_test_of_the_plans_own_is_asked_as_it_is(self, monkeypatch) -> None:
        Fake(monkeypatch, {"trail": ON_TRAIL, "street": ON_STREET}, trip("street"))
        answered, info = winding_round.settle(
            trip("trail"), ctx_for(), keeps=lambda again: False, road_bike=True
        )
        assert answered["legs"][0]["shape"] == "trail" and info["refused"] == "searched"


# ---- Round 10 (the r9 panel of 2026-12-11, Group Ride r7 1): the road route at the middle ----

# The plan's hill-avoiding costing, and the same at the middle of the hills slider.
AVOIDING = {"bicycle": {"use_hills": 0.4}}
MIDDLE = {"bicycle": {"use_hills": 1.0}}


class TestTheRoadRouteAtTheMiddleOfTheHills:
    """Bethesda to Poolesville kept 14.3 mi of dirt towpath: its road route was refused for
    6,412 m more real LTS 4 against 3,127 allowed, where the "Keep to roads" plan has 1,756 m.
    That plan started from the same 45.84 km route and left it for the route at the middle of
    the hills slider, 1,280 m shorter (`routing.no_busier_than_middle`, "Traffic wins"). The
    road route asked here never had that check; refused for its busy road, it is now asked
    once more at the middle's costing and judged by the same tests."""

    ON_PATH = TestGroupRidesPathRule.ON_PATH
    # The hill-avoiding road route: the flat arterial. The middle's: the club roads.
    ARTERIAL = read_of([(PARKWAY, "4")] * 6 + [(PARKWAY, "2")] * 14, 2040.0)
    CLUBS = read_of([(PARKWAY + 1, "2")] * 20, 2040.0)

    def fake(self, monkeypatch, by_hills: dict, readings: dict | None = None):
        """The roads-only graph answers by the ask's `use_hills`; the plan's own graph finds
        no way round. Returns the road asks made and each reading's (shape, costing)."""
        readings = readings or {"path": self.ON_PATH, "arterial": self.ARTERIAL,
                                "clubs": self.CLUBS}  # fmt: skip
        fake = TestGroupRidesPathRule().fake(
            monkeypatch, readings, routing.RouterRefused(400, 442, "none")
        )
        read_at: list = []

        def analyse(one, ctx, deadline, with_events=True):
            read_at.append((one["legs"][0]["shape"], ctx.costing))
            return readings[one["legs"][0]["shape"]]

        def call(variant, endpoint, payload, deadline):
            if variant != routing.Variant.NO_TRAIL.value:
                return fake.call(variant, endpoint, payload, deadline)
            fake.roads_asked.append(payload)
            answer = by_hills[payload["costing_options"]["bicycle"]["use_hills"]]
            if isinstance(answer, Exception):
                raise answer
            return {"trip": answer}

        monkeypatch.setattr(refine, "analyse", analyse)
        monkeypatch.setattr(routing, "_call", call)
        return fake, read_at

    def ctx(self):
        ctx = ctx_for()
        ctx.request = {**ctx.request, "costing_options": AVOIDING}
        ctx.costing = AVOIDING
        return ctx

    def settle(self, ctx, middle=MIDDLE):
        return winding_round.settle(trip("path"), ctx, paths=True, roads_middle=middle)

    def test_a_road_route_refused_for_lts4_is_asked_again_at_the_middle_and_taken(
        self, monkeypatch
    ) -> None:
        fake, read_at = self.fake(monkeypatch, {0.4: trip("arterial"), 1.0: trip("clubs")})
        answered, info = self.settle(self.ctx())
        assert answered["legs"][0]["shape"] == "clubs"
        assert info["roads"] == "lts4" and info["roads_middle"] == "taken"
        assert info["taken"] is True and info["refused"] is None
        kinds = [(ask["kind"], ask["refused"]) for ask in info["asks"]]
        assert kinds == [("roads", "lts4"), ("roads_middle", None)]
        # Two asks of the roads-only graph: the plan's own request, then the same at the
        # middle's costing and nothing else changed.
        first, second = fake.roads_asked
        assert first["costing_options"] == AVOIDING and second["costing_options"] == MIDDLE
        assert {k: v for k, v in second.items() if k != "costing_options"} == {
            k: v for k, v in first.items() if k != "costing_options"
        }
        # And it is read at the costing it was routed with, the others at the plan's own.
        assert ("clubs", MIDDLE) in read_at and ("arterial", AVOIDING) in read_at

    def test_without_the_ask_the_towpath_stayed(self, monkeypatch) -> None:
        # A plan not routed at a hill-avoiding costing (or already at the middle's): one ask.
        fake, _read_at = self.fake(monkeypatch, {0.4: trip("arterial"), 1.0: trip("clubs")})
        answered, info = self.settle(self.ctx(), middle=None)
        assert answered["legs"][0]["shape"] == "path"
        assert info["roads"] == "lts4" and info["roads_middle"] == "no_middle"
        assert len(fake.roads_asked) == 1

    def test_a_road_route_refused_on_the_score_is_not_asked_again(self, monkeypatch) -> None:
        slow = read_of([(PARKWAY + 1, "2")] * 20, 9000.0)
        fake, _read_at = self.fake(
            monkeypatch,
            {0.4: trip("slow"), 1.0: trip("clubs")},
            {"path": self.ON_PATH, "slow": slow, "clubs": self.CLUBS},
        )
        answered, info = self.settle(self.ctx())
        assert answered["legs"][0]["shape"] == "path"
        assert info["roads"] == "score" and info["roads_middle"] == "not_busy"
        assert len(fake.roads_asked) == 1

    def test_a_road_route_taken_is_not_asked_again(self, monkeypatch) -> None:
        fake, _read_at = self.fake(monkeypatch, {0.4: trip("clubs"), 1.0: trip("arterial")})
        answered, info = self.settle(self.ctx())
        assert answered["legs"][0]["shape"] == "clubs"
        assert info["roads"] == "taken" and info["roads_middle"] == "not_busy"
        assert len(fake.roads_asked) == 1

    def test_the_middles_route_is_held_to_the_same_tests(self, monkeypatch) -> None:
        # As busy as the first: refused for the same LTS 4, and the answer lists both.
        also = read_of([(PARKWAY + 2, "4")] * 6 + [(PARKWAY, "2")] * 14, 2040.0)
        _fake, _read_at = self.fake(
            monkeypatch,
            {0.4: trip("arterial"), 1.0: trip("also")},
            {"path": self.ON_PATH, "arterial": self.ARTERIAL, "also": also},
        )
        answered, info = self.settle(self.ctx())
        assert answered["legs"][0]["shape"] == "path" and info["taken"] is False
        assert info["roads"] == "lts4" and info["roads_middle"] == "lts4"
        assert [ask["kind"] for ask in info["asks"]] == ["roads", "roads_middle"]
        assert info["asks"][1]["real_lts4_added_m"] == 600.0

    @pytest.mark.parametrize(
        ("answer", "said"),
        [
            (trip("arterial"), "same"),
            (trip("path"), "same"),
            (routing.RouterRefused(400, 442, "none"), "refused"),
            (routing.DeadlineExceeded("late"), "time"),
            (routing.RouterUnavailable("down"), "time"),
            ({}, "refused"),
        ],
    )
    def test_every_way_out_of_the_middle_ask_says_why(self, monkeypatch, answer, said) -> None:
        self.fake(monkeypatch, {0.4: trip("arterial"), 1.0: answer})
        answered, info = self.settle(self.ctx())
        assert answered["legs"][0]["shape"] == "path"
        assert info["roads"] == "lts4" and info["roads_middle"] == said

    def test_one_that_cannot_be_traced_says_so(self, monkeypatch) -> None:
        self.fake(
            monkeypatch,
            {0.4: trip("arterial"), 1.0: trip("clubs")},
            {"path": self.ON_PATH, "arterial": self.ARTERIAL, "clubs": None},
        )
        answered, info = self.settle(self.ctx())
        assert answered["legs"][0]["shape"] == "path" and info["roads_middle"] == "untraced"
