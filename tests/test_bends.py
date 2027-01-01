"""Sharp bends (Stephen, 2027-01-01: "turning so sharply thst you can't go at speed"): the
geometry (`routemaker.bends`), the ranking (`core.refine`) and the round (`core.bend_round`).
Every line here is made up."""

from __future__ import annotations

import dataclasses
import math

import pytest
from test_refine import BASE, context
from test_winding_round import PARKWAY, STRAIGHT, WINDING, Fake, ctx_for, read_of, trip

from core import bend_round, fit_round, refine, route_cache, routing
from routemaker import bends

MPH = 0.44704


def lost(points, mph=16.0) -> float:
    kept = bends.simplify(points, 0, len(points) - 1)
    line = [points[i] for i in kept]
    return bends.lost_s(line, bends.corners(points, kept), mph * MPH)


def arc(radius: float, degrees: float = 90.0, step: float = 3.0) -> list[tuple[float, float]]:
    """150 m straight, a bend of `radius`, 150 m straight."""
    n = max(2, round(math.radians(degrees) * radius / step))
    angles = [math.radians(degrees) * i / n for i in range(n + 1)]
    line = [(-150.0, 0.0)] + [(radius * math.sin(a), radius * (1 - math.cos(a))) for a in angles]
    (x, y), a = line[-1], angles[-1]
    return [*line, (x + 150 * math.cos(a), y + 150 * math.sin(a))]


class TestTheLine:
    def test_a_straight_line_and_a_sweeping_curve_lose_nothing(self) -> None:
        assert lost([(0.0, 0.0), (100.0, 0.0), (400.0, 0.0)]) == 0.0
        assert lost(arc(60.0)) == 0.0

    def test_a_tight_bend_loses_more_the_tighter_it_is_and_the_faster_the_ride(self) -> None:
        assert 0.0 < lost(arc(12.0)) < lost(arc(6.0))
        assert lost(arc(12.0), 10.0) < lost(arc(12.0), 16.0) < lost(arc(12.0), 20.0)
        assert lost(arc(6.0), 5.0) == 0.0, "a climb's switchback is ridden at climbing speed"

    def test_a_wide_curve_drawn_with_few_points_is_no_corner(self) -> None:
        # The same 150 m curve from four points and from fifty.
        assert lost(arc(150.0, step=60.0)) == lost(arc(150.0, step=5.0)) == 0.0

    def test_a_corner_drawn_as_one_point_is_a_corner(self) -> None:
        assert lost([(-300.0, 0.0), (0.0, 0.0), (0.0, 300.0)]) > 0.5

    def test_a_wobble_of_the_drawing_is_not_a_bend(self) -> None:
        assert lost([(x * 5.0, 0.4 * (x % 2)) for x in range(60)]) == 0.0

    def test_bends_close_together_are_not_each_charged_a_full_pick_up(self) -> None:
        def zigzag(gap: float) -> list[tuple[float, float]]:
            return [(i * gap, gap * (i % 2)) for i in range(5)]

        close = [(-200.0, 0.0), *zigzag(15.0), (260.0, 0.0)]
        kept = bends.simplify(close, 0, len(close) - 1)
        corners = bends.corners(close, kept)
        speed = 16 * MPH
        alone = sum(bends.slowing_s(v, speed, speed) for v in corners.values())
        assert 0.0 < lost(close) < alone

    def test_one_bend_on_its_own_costs_what_slowing_for_it_does(self) -> None:
        line = [(-300.0, 0.0), (0.0, 0.0), (0.0, 300.0)]
        corner = bends.corner_ms(5.0)
        speed = 16 * MPH
        assert bends.lost_s(line, {1: corner}, speed) == pytest.approx(
            bends.slowing_s(corner, speed, speed)
        )

    def test_a_long_line_is_read(self) -> None:
        # Past Python's recursion limit if simplify called itself a level a point.
        line = [(float(i), 5.0 * math.sin(i / 7.0)) for i in range(5000)]
        assert lost(line) > 0.0


def encode(line: list[tuple[float, float]]) -> str:
    """Meters east and north of BASE as the router's shape (polyline6)."""
    per_lon = 111_320.0 * math.cos(math.radians(BASE[1]))
    out, last = "", (0, 0)
    for x, y in line:
        now = (round((BASE[1] + y / 110_540.0) * 1e6), round((BASE[0] + x / per_lon) * 1e6))
        for value in (now[0] - last[0], now[1] - last[1]):
            value = ~(value << 1) if value < 0 else value << 1
            while value >= 0x20:
                out += chr((0x20 | (value & 0x1F)) + 63)
                value >>= 5
            out += chr(value + 63)
        last = now
    return out


def routed(line, kinds=(8,), mph: float = 16.0) -> dict:
    """A trip along `line`, its stretches of equal points, one per maneuver type."""
    cuts = [round(i * (len(line) - 1) / len(kinds)) for i in range(len(kinds) + 1)]
    maneuvers = []
    for kind, a, b in zip(kinds, cuts, cuts[1:], strict=False):
        metres = sum(math.dist(p, q) for p, q in zip(line[a:b], line[a + 1 : b + 1], strict=True))
        maneuvers.append(
            {
                "type": kind,
                "length": metres / 1000.0,
                "time": metres / (mph * MPH),
                "begin_shape_index": a,
                "end_shape_index": b,
            }
        )
    return {"legs": [{"shape": encode(line), "maneuvers": maneuvers}]}


class TestTheTrip:
    SHARP = [(-300.0, 0.0), (-20.0, 0.0), (0.0, 0.0), (0.0, 20.0), (0.0, 300.0)]

    def test_the_bends_are_found_where_they_are(self) -> None:
        seconds, found = refine.weigh_bends(routed(self.SHARP), 5.0)
        assert seconds > 0.0
        (bend,) = found
        assert (bend.lon, bend.lat) == pytest.approx(BASE, abs=1e-5)

    def test_a_slow_stretch_reads_at_its_own_speed(self) -> None:
        fast = refine.weigh_bends(routed(self.SHARP, mph=20.0), 9.0)[0]
        climb = refine.weigh_bends(routed(self.SHARP, mph=5.0), 9.0)[0]
        assert climb == 0.0 < fast

    def test_a_turn_or_a_wait_there_prices_it_already(self) -> None:
        # The second stretch starts at the bend: a right turn, or only a new name.
        assert refine.weigh_bends(routed(self.SHARP, (8, 10)), 5.0)[0] == 0.0
        assert refine.weigh_bends(routed(self.SHARP, (8, 8)), 5.0)[0] > 0.0
        assert refine.weigh_bends(routed(self.SHARP), 5.0, [BASE])[0] == 0.0


def bendy(read: refine.Analysis, seconds: float) -> refine.Analysis:
    at = [refine.Bend(BASE[0] + 0.02 + i * 1e-4, BASE[1], 2.0) for i in range(3)]
    return dataclasses.replace(read, bend_lost_s=seconds, bends=at if seconds else [])


class TestTheRanking:
    def test_at_0_nothing_is_read_or_counted(self) -> None:
        ctx = context()
        straight = read_of([(STRAIGHT, "1")] * 10, 1000.0)
        bent = bendy(straight, 40.0)
        assert ctx.bend_weight == 0.0
        assert bent.score(ctx) == straight.score(ctx)
        assert refine.level3(bent, ctx) == refine.level3(straight, ctx)

    def test_bends_rank_equally_calm_routes_and_never_trade_against_traffic(self) -> None:
        ctx = dataclasses.replace(context(), bend_weight=3.0)
        straight = read_of([(STRAIGHT, "1")] * 10, 1000.0)
        bent = bendy(straight, 40.0)
        extra = refine.QUIET_COST_FACTOR * 3.0 * 40.0
        assert bent.score(ctx) == straight.score(ctx), "the score weighs traffic"
        assert refine.level3(bent, ctx) - refine.level3(straight, ctx) == pytest.approx(
            extra / ctx.quiet_cost
        )


TRAIL = bendy(read_of([(STRAIGHT, "1")] * 4 + [(WINDING, "1")] * 16, 2000.0), 60.0)


class TestTheRound:
    def settle(self, monkeypatch, way_round, weight=3.0, answer=None, keeps=None):
        fake = Fake(monkeypatch, {"trail": TRAIL, "round": way_round}, answer or trip("round"))
        ctx = dataclasses.replace(ctx_for(), bend_weight=weight)
        answered, info = bend_round.settle(trip("trail"), ctx, keeps)
        return answered["legs"][0]["shape"], info, fake, ctx

    def test_a_straighter_route_as_calm_is_taken(self, monkeypatch) -> None:
        calm = read_of([(STRAIGHT, "1")] * 4 + [(PARKWAY, "1")] * 17, 2100.0)
        shape, info, fake, ctx = self.settle(monkeypatch, calm)
        assert shape == "round" and info["taken"] is True and info["lost_s"] == 0.0
        assert len(fake.asked) == 1 and len(fake.asked[0]["exclude_locations"]) == 3
        assert len(ctx.level_excludes) == 3, "the passes after keep off them"

    @pytest.mark.parametrize("tier, why", [("3", "busier"), ("4", "lts4")])
    def test_traffic_comes_first(self, monkeypatch, tier, why) -> None:
        busy = read_of([(STRAIGHT, "1")] * 4 + [(PARKWAY, tier)] * 16, 1500.0)
        shape, info, _fake, _ctx = self.settle(monkeypatch, busy, weight=5.0)
        assert shape == "trail" and info["refused"] == why

    def test_a_little_more_lts3_is_still_busier(self, monkeypatch) -> None:
        # Inside the level rounds' own allowance (50 m and 2%), which a bend does not get.
        trail = bendy(read_of([(STRAIGHT, "3")] * 20, 2000.0), 60.0)
        busier = read_of([(STRAIGHT, "3")] * 21, 2100.0)
        ctx = dataclasses.replace(ctx_for(), bend_weight=5.0)
        gone = dataclasses.replace(busier, lts3_m=trail.lts3_m + 40.0, exposure_m=trail.exposure_m)
        assert bend_round.refusal(gone, trail, ctx) == "busier"

    def test_the_calmest_setting_keeps_its_own_order(self, monkeypatch) -> None:
        calm = read_of([(STRAIGHT, "1")] * 20, 2000.0)
        ctx = dataclasses.replace(ctx_for(), bend_weight=5.0, maxcalm=True)
        assert bend_round.refusal(calm, TRAIL, ctx) is None
        monkeypatch.setattr(refine, "calmer", lambda read, best, ctx: read is TRAIL)
        assert bend_round.refusal(calm, TRAIL, ctx) == "busier"

    def test_no_private_drive_is_put_back(self, monkeypatch) -> None:
        calm = read_of([(STRAIGHT, "1")] * 20, 2000.0)
        monkeypatch.setattr(fit_round, "adds_through", lambda new, old, ctx: True)
        ctx = dataclasses.replace(ctx_for(), bend_weight=3.0, drives_closed=True)
        assert bend_round.refusal(calm, TRAIL, ctx) == "through"

    def test_a_far_longer_way_round_is_refused(self, monkeypatch) -> None:
        far = read_of([(STRAIGHT, "1")] * 40, 4000.0)
        assert self.settle(monkeypatch, far)[1]["refused"] == "score"

    def test_the_searched_routes_guard_holds(self, monkeypatch) -> None:
        calm = read_of([(STRAIGHT, "1")] * 20, 2000.0)
        shape, info, _fake, _ctx = self.settle(monkeypatch, calm, keeps=lambda again: False)
        assert shape == "trail" and info["refused"] == "searched"

    def test_few_seconds_ask_nothing(self, monkeypatch) -> None:
        shape, info, fake, _ctx = self.settle(monkeypatch, TRAIL, weight=0.1)
        assert shape == "trail" and info["asked"] is False and fake.asked == []

    @pytest.mark.parametrize(
        "failure, limited",
        [
            (routing.RouterRefused(400, 442, "no path"), "no_way_round"),
            (routing.RouterUnavailable("down"), "time"),
        ],
    )
    def test_the_router_failing_keeps_the_route(self, monkeypatch, failure, limited) -> None:
        shape, info, _fake, _ctx = self.settle(monkeypatch, TRAIL, answer=failure)
        assert shape == "trail" and info["limited"] == limited

    def test_bends_by_the_riders_own_points_are_not_excluded(self) -> None:
        bend = refine.Bend(BASE[0], BASE[1], 3.0)
        assert bend_round.exclusion_points([bend], [list(BASE)]) == []

    def test_a_round_cut_short_by_time_is_not_cached(self) -> None:
        assert not route_cache.keepable({"bends": {"limited": "time"}}, "standard", 0)
