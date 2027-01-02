"""The hill seek (`core.hillseek`): which categorised climbs near the line are worth
asking the router for, the points that ask for them uphill, which climbs a route
rides, and how they are said. OWNER-DECISIONS 205, FOLLOWUP-HILL-SEEK.

All pure: the climbs are made here, and the router is a stand-in (`ask`). The plan's
own use of it is in tests/test_route_dials.py (`TestHillSeek`).
"""

from __future__ import annotations

import json
import math

import pytest

from core import ferries, routing
from core import hillseek as hs

START = (-77.0, 38.9)
# 0.1 degrees east: about 8.7 km.
END = (-76.9, 38.9)
KX = 111_320.0 * math.cos(math.radians(38.9))
KY = 110_540.0
SPAN = 0.1 * KX


def east(metres: float) -> float:
    return metres / KX


def north(metres: float) -> float:
    return metres / KY


def climb(
    ident: str = "a",
    category: str = "4",
    gain: float = 90.0,
    at_m: float = 3000.0,
    north_m: float = 0.0,
    length_m: float = 1000.0,
    westward: bool = False,
    **kw,
) -> hs.Climb:
    """A straight climb along the parallel `north_m` north of the line, its foot
    `at_m` east of START (its summit `length_m` further east, or west)."""
    lat = START[1] + north(north_m)
    sign = -1 if westward else 1
    n = 10
    line = tuple((START[0] + east(at_m + sign * length_m * i / n), lat) for i in range(n + 1))
    return hs.Climb(
        id=ident,
        category=category,
        length_m=length_m,
        gain_m=gain,
        grade_pct=round(100 * gain / length_m, 1),
        line=line,
        **kw,
    )


def straight(*stops) -> list[tuple[float, float]]:
    """A route through `stops` (metres east, metres north of START), a vertex every
    50 m."""
    out: list[tuple[float, float]] = []
    for (x0, y0), (x1, y1) in zip(stops, stops[1:], strict=False):
        n = max(1, round(math.hypot(x1 - x0, y1 - y0) / 50))
        for i in range(n + (1 if (x1, y1) == stops[-1] else 0)):
            f = i / n
            out.append((START[0] + east(x0 + (x1 - x0) * f), START[1] + north(y0 + (y1 - y0) * f)))
    return out


def doc(*rows, version: int = 1) -> dict:
    return {"version": version, "climbs": list(rows)}


def raw(**kw) -> dict:
    base = {
        "id": "abc",
        "c": "4",
        "l": 1200,
        "r": 90,
        "g": 7.5,
        "x": -77.0,
        "y": 38.91,
        "line": [[-77.01, 38.9], [-77.0, 38.91]],
    }
    base.update(kw)
    return base


class TestTheFile:
    def test_an_entry_is_read_with_its_keys(self) -> None:
        (one,) = hs.parse(doc(raw(u=1, n="Capital Crescent Trail")))
        assert one.id == "abc"
        assert one.category == "4"
        assert one.length_m == 1200
        assert one.gain_m == 90
        assert one.grade_pct == 7.5
        assert one.foot == (-77.01, 38.9)
        assert one.summit == (-77.0, 38.91)
        assert one.unpaved
        assert one.name == "Capital Crescent Trail"

    def test_paved_and_unnamed_by_default(self) -> None:
        (one,) = hs.parse(doc(raw()))
        assert not one.unpaved
        assert one.name is None

    @pytest.mark.parametrize(
        "bad",
        [
            {"c": "U"},
            {"line": [[-77.0, 38.9]]},
            {"l": 0},
            {"l": "long"},
            {"line": None},
        ],
    )
    def test_an_entry_that_is_not_a_climb_is_left_out(self, bad) -> None:
        good = raw(id="good")
        assert [c.id for c in hs.parse(doc(raw(**bad), good))] == ["good"]

    def test_a_missing_key_is_left_out(self) -> None:
        broken = raw()
        del broken["r"]
        assert hs.parse(doc(broken)) == ()

    @pytest.mark.parametrize("value", [doc(raw(), version=2), {"climbs": []}, [], {"version": 1}])
    def test_another_format_is_not_read(self, value) -> None:
        assert hs.parse(value) is None

    def test_a_missing_file_is_none(self, tmp_path) -> None:
        assert hs.load(tmp_path / "nothing.json") is None

    def test_a_missing_file_is_logged_once(self, tmp_path, caplog) -> None:
        path = tmp_path / "nothing.json"
        with caplog.at_level("WARNING", logger="core.hillseek"):
            hs.load(path)
            hs.load(path)
        said = [r for r in caplog.records if "no climbs file" in r.getMessage()]
        assert len(said) == 1
        assert str(path) in said[0].getMessage()
        # Back, then gone again: said again.
        path.write_text(json.dumps(doc(raw())))
        assert hs.load(path) is not None
        path.unlink()
        caplog.clear()
        with caplog.at_level("WARNING", logger="core.hillseek"):
            assert hs.load(path) is None
        assert any("no climbs file" in r.getMessage() for r in caplog.records)

    def test_a_file_that_is_not_json_is_none(self, tmp_path) -> None:
        path = tmp_path / "climbs.json"
        path.write_text("{not json")
        assert hs.load(path) is None

    def test_read_again_when_it_changes(self, tmp_path) -> None:
        path = tmp_path / "climbs.json"
        path.write_text(json.dumps(doc(raw(id="one"))))
        assert [c.id for c in hs.load(path)] == ["one"]
        path.write_text(json.dumps(doc(raw(id="two"), raw(id="three"))))
        assert [c.id for c in hs.load(path)] == ["two", "three"]

    def test_the_committed_file_is_read(self) -> None:
        climbs = hs.load()
        assert climbs is not None and len(climbs) > 1000
        assert {c.category for c in climbs} <= set(hs.CATEGORY_RANK)

    def test_the_ranks_put_hc_first_and_cat_5_last(self) -> None:
        ranks = [hs.CATEGORY_RANK[c] for c in ("HC", "1", "2", "3", "4", "5")]
        assert ranks == sorted(ranks, reverse=True)
        assert len(set(ranks)) == 6


class TestTheCorridor:
    def test_the_estimate_is_circuity_times_the_way_plus_the_climb(self) -> None:
        c = climb(at_m=3000.0, length_m=1000.0)
        way = hs._metres(START, c.foot) + hs._metres(c.summit, END)
        assert hs.estimate_m(START, END, (c,)) == pytest.approx(hs.CIRCUITY * way + 1000.0)

    def test_two_climbs_in_order_count_the_way_between(self) -> None:
        a = climb("a", at_m=1000.0, length_m=1000.0)
        b = climb("b", at_m=5000.0, length_m=1000.0)
        way = SPAN - 2000.0
        assert hs.estimate_m(START, END, (a, b)) == pytest.approx(
            hs.CIRCUITY * way + 2000.0, rel=1e-3
        )

    def test_no_climbs_is_the_straight_line_with_circuity(self) -> None:
        # The plane's metres and the sphere's differ by a few in ten thousand here.
        assert hs.estimate_m(START, END, ()) == pytest.approx(hs.CIRCUITY * SPAN, rel=2e-3)

    def test_the_budget_binds(self) -> None:
        on_line = climb("on", north_m=0.0)
        off_line = climb("off", north_m=3000.0)
        tight = hs.estimate_m(START, END, (on_line,)) + 1.0
        assert [c.id for c in hs.in_corridor([on_line, off_line], START, END, tight)] == ["on"]
        wide = hs.estimate_m(START, END, (off_line,)) + 1.0
        assert {c.id for c in hs.in_corridor([on_line, off_line], START, END, wide)} == {
            "on",
            "off",
        }

    def test_the_corridor_widens_with_the_budget(self) -> None:
        climbs = [climb(str(k), north_m=500.0 * k) for k in range(8)]
        counts = [
            len(hs.in_corridor(climbs, START, END, ratio * hs.CIRCUITY * SPAN))
            for ratio in (1.05, 1.25, 1.5)
        ]
        assert counts == sorted(counts)
        assert counts[0] < counts[-1]

    def test_avoiding_gravel_leaves_out_the_unpaved(self) -> None:
        dirt = climb("dirt", unpaved=True)
        road = climb("road", at_m=5000.0)
        budget = 2 * SPAN
        assert {c.id for c in hs.in_corridor([dirt, road], START, END, budget)} == {"dirt", "road"}
        assert [c.id for c in hs.in_corridor([dirt, road], START, END, budget, True)] == ["road"]

    def test_ranked_by_net_worth_then_onward_then_category(self) -> None:
        """Residual panel 2026-12-11, Mountain Goat 2: ranked by category first, the asks went
        to the biggest climbs at the corridor's edge. Now by the height gained less
        CLIMB_PER_EXTRA_M for each metre of extra riding the climb is estimated to cost."""
        climbs = [
            climb("cat5", category="5", gain=60.0),
            climb("cat4 far", category="4", gain=90.0, north_m=800.0),
            climb("cat4 near", category="4", gain=90.0),
            climb("cat4 more", category="4", gain=120.0, north_m=1500.0),
            # A bigger climb 6 km off the line: the most height, but it nets the least.
            climb("cat3", category="3", gain=170.0, north_m=6000.0),
        ]
        net = {c.id: hs.net_m(START, END, (c,)) for c in climbs}
        assert net["cat3"] < net["cat5"] < net["cat4 far"] < net["cat4 near"] < net["cat4 more"]
        near = hs.in_corridor(climbs, START, END, 3 * SPAN)
        assert [c.id for c in near] == ["cat4 more", "cat4 near", "cat4 far", "cat5", "cat3"]
        # On equal worth, the higher category first.
        tie = [climb("cat5 tie", category="5"), climb("cat4 tie", category="4", at_m=5000.0)]
        assert [c.id for c in hs.in_corridor(tie, START, END, 3 * SPAN)] == ["cat4 tie", "cat5 tie"]

    def test_a_climb_that_leads_on_ranks_before_one_that_turns_back(self) -> None:
        """Two climbs on the line netting the same: the one whose summit is nearer the end
        first (the other is ridden up and back down: the retrace drop)."""
        forward = climb("forward", at_m=3000.0)
        back = climb("back", at_m=4000.0, westward=True)
        assert hs.onward(forward, END) and not hs.onward(back, END)
        near = hs.in_corridor([back, forward], START, END, 3 * SPAN)
        assert [c.id for c in near] == ["forward", "back"]

    def test_a_climb_that_turns_back_is_charged_its_length_again(self) -> None:
        """r7 panel 2026-12-11, Mountain Goat 2.3: 46 of 82 asks came back doubling back; a
        climb ridden away from the end ranked level with one that leads on unless they tied
        to the metre. It is ridden back down: its length once more in what it nets."""
        forward = climb("forward", at_m=3000.0, gain=60.0)
        back = climb("back", at_m=4000.0, gain=70.0, westward=True)
        assert hs.net_m(START, END, (back,)) == pytest.approx(
            70.0
            - hs.CLIMB_PER_EXTRA_M
            * (hs.estimate_m(START, END, (back,)) - hs.estimate_m(START, END, ()) + 1000.0)
        )
        # The climb that leads on is asked first, though the other gains more.
        assert [c.id for c in hs.in_corridor([back, forward], START, END, 3 * SPAN)] == [
            "forward", "back",
        ]  # fmt: skip
        # A price, not a bar: a big climb that turns back is still proposed.
        big = climb("big", at_m=4000.0, gain=160.0, westward=True)
        assert (big,) in hs.propose([big], START, END, 3 * SPAN)


class TestProposals:
    def test_nothing_near_asks_nothing(self) -> None:
        assert hs.propose([], START, END, 2 * SPAN) == []

    def test_the_best_two_alone_then_the_pair_then_the_next(self) -> None:
        """Residual panel 2026-12-11, Mountain Goat 2: the pair, asked first, was the likeliest
        to bust the budget. Singles first; the pair after the first two."""
        a = climb("a", category="3", at_m=5000.0)
        b = climb("b", category="4", at_m=1000.0)
        c = climb("c", category="5", at_m=7000.0, length_m=600.0)
        proposals = hs.propose([a, b, c], START, END, 2 * SPAN)
        # The pair is ridden in the shorter order: b (west) first.
        assert [[x.id for x in p] for p in proposals] == [["a"], ["b"], ["b", "a"], ["c"]]

    def test_the_limit_holds(self) -> None:
        climbs = [climb(str(k), at_m=500.0 + 1500.0 * k, length_m=600.0) for k in range(7)]
        assert len(hs.propose(climbs, START, END, 3 * SPAN)) == hs.MAX_ASKS
        assert len(hs.propose(climbs, START, END, 3 * SPAN, limit=1)) == 1
        assert hs.propose(climbs, START, END, 3 * SPAN, limit=0) == []

    def test_a_climb_is_asked_for_only_with_headroom(self) -> None:
        """Residual panel 2026-12-11, Mountain Goat 2: 17 of 33 routes came back over the
        budget; a climb whose estimate just fits is not asked for."""
        edge = climb("edge", north_m=2500.0)
        estimate = hs.estimate_m(START, END, (edge,))
        assert hs.propose([edge], START, END, estimate + 1.0) == []
        assert hs.unasked([edge], START, END, estimate + 1.0) == {"headroom": 1, "not_worth": 0}
        assert hs.propose([edge], START, END, estimate / hs.HEADROOM + 1.0) == [(edge,)]

    def test_a_climb_that_nets_nothing_is_not_asked_for(self) -> None:
        small = climb("small", gain=15.0, north_m=2500.0)
        assert hs.net_m(START, END, (small,)) < 0
        assert hs.propose([small], START, END, 5 * SPAN) == []
        assert hs.unasked([small], START, END, 5 * SPAN) == {"headroom": 0, "not_worth": 1}

    def test_no_pair_past_the_budget(self) -> None:
        a = climb("a", at_m=2000.0)
        b = climb("b", at_m=2000.0, north_m=2500.0)
        budget = max(hs.estimate_m(START, END, (x,)) for x in (a, b)) / hs.HEADROOM + 1.0
        assert hs.estimate_m(START, END, hs.ordered(START, END, a, b)) > budget
        assert [[x.id for x in p] for p in hs.propose([a, b], START, END, budget)] == [
            ["a"],
            ["b"],
        ]

    def test_two_sides_of_one_hill_are_not_a_pair_nor_both_asked(self) -> None:
        up_east = climb("east side", at_m=3000.0)
        # The other side: from 2 km further east, up westward to the same summit.
        up_west = climb("west side", at_m=5000.0, westward=True)
        assert up_east.summit == pytest.approx(up_west.summit)
        assert not hs.apart(up_east, up_west)
        other = climb("other", at_m=6000.0, north_m=400.0, length_m=600.0)
        proposals = hs.propose([up_east, up_west, other], START, END, 3 * SPAN)
        ids = [[x.id for x in p] for p in proposals]
        assert ["west side"] not in ids
        assert all("west side" not in p for p in ids)

    def test_apart_needs_both_ends_apart(self) -> None:
        a = climb("a", at_m=3000.0)
        same_foot = climb("b", at_m=3000.0, north_m=10.0, length_m=2000.0)
        assert not hs.apart(a, same_foot)
        assert hs.apart(a, climb("c", at_m=5000.0))


class TestViaPoints:
    def test_from_near_the_foot_to_near_the_summit_in_order(self) -> None:
        c = climb(at_m=3000.0, length_m=1000.0)
        vias = hs.via_points(c)
        xs = [(lon - START[0]) * KX for lon, _ in vias]
        assert xs == sorted(xs)
        assert xs[0] == pytest.approx(3000.0 + hs.VIA_INSET_M, abs=1.0)
        assert xs[-1] == pytest.approx(4000.0 - hs.VIA_INSET_M, abs=1.0)

    def test_westward_climbs_are_asked_for_westward(self) -> None:
        c = climb(at_m=5000.0, length_m=1000.0, westward=True)
        xs = [(lon - START[0]) * KX for lon, _ in hs.via_points(c)]
        assert xs == sorted(xs, reverse=True)
        assert xs[0] == pytest.approx(5000.0 - hs.VIA_INSET_M, abs=1.0)

    def test_a_short_climb_has_a_middle_point(self) -> None:
        assert len(hs.via_points(climb(length_m=500.0))) == 3

    def test_a_long_climb_has_more_up_to_the_cap(self) -> None:
        assert len(hs.via_points(climb(length_m=4000.0))) == 4
        assert len(hs.via_points(climb(at_m=0.0, length_m=20_000.0))) == hs.MAX_VIAS

    def test_the_points_lie_on_the_line(self) -> None:
        c = climb(north_m=700.0)
        assert all(lat == pytest.approx(c.foot[1]) for _, lat in hs.via_points(c))

    def test_the_points_of_a_pair_are_each_climbs_in_turn(self) -> None:
        a, b = climb("a", at_m=1000.0), climb("b", at_m=5000.0)
        assert hs.vias_of((a, b)) == hs.via_points(a) + hs.via_points(b)


class TestRidden:
    def test_a_route_along_the_climb_rides_it(self) -> None:
        c = climb(at_m=3000.0, length_m=1000.0)
        route = straight((0, 0), (SPAN, 0))
        (found,) = hs.ridden(route, [c])
        assert found.climb is c
        # Where the route first comes within reach of the summit, and last of the foot
        # before it: within the reach of the true places, inside the climb.
        assert 3000.0 <= found.start_m <= 3000.0 + hs.ON_CLIMB_M + 1.0
        assert 4000.0 - hs.ON_CLIMB_M - 1.0 <= found.summit_m <= 4000.0

    def test_down_it_is_not_riding_it(self) -> None:
        c = climb(at_m=5000.0, length_m=1000.0, westward=True)
        assert hs.ridden(straight((0, 0), (SPAN, 0)), [c]) == []

    def test_passing_beside_it_is_not_riding_it(self) -> None:
        near = climb(north_m=hs.ON_CLIMB_M - 10.0)
        far = climb(north_m=hs.ON_CLIMB_M + 10.0)
        route = straight((0, 0), (SPAN, 0))
        assert [r.climb.id for r in hs.ridden(route, [near])] == ["a"]
        assert hs.ridden(route, [far]) == []

    def test_passing_beside_it_on_a_diagonal_is_not_riding_it(self) -> None:
        """A route at 45 degrees, its climb 60 m off it square: inside each segment's
        box, so the distance itself must turn it away."""
        off = 60.0 / math.sqrt(2)

        def diagonal(dx: float, dy: float) -> tuple:
            return tuple(
                (START[0] + east(1000 + dx + d), START[1] + north(1000 + dy + d))
                for d in range(0, 1001, 100)
            )

        on = hs.Climb("on", "4", 1414.0, 90.0, 6.4, diagonal(0, 0))
        beside = hs.Climb("beside", "4", 1414.0, 90.0, 6.4, diagonal(-off, off))
        route = straight((0, 0), (3000, 3000))
        assert [r.climb.id for r in hs.ridden(route, [on, beside])] == ["on"]

    def test_part_of_it_is_not_riding_it(self) -> None:
        c = climb(at_m=3000.0, length_m=1000.0)
        route = straight((0, 0), (3500, 0), (3500, 2000), (SPAN, 2000))
        assert hs.ridden(route, [c]) == []

    def test_leaving_it_and_coming_back_is_not_riding_it(self) -> None:
        c = climb(at_m=3000.0, length_m=1000.0)
        route = straight((0, 0), (3500, 0), (3500, 300), (3600, 300), (3600, 0), (SPAN, 0))
        assert hs.ridden(route, [c]) == []
        # A shorter loop off it, inside the 1.3 times allowed, is still riding it.
        nudge = straight((0, 0), (3500, 0), (3500, 40), (3600, 40), (3600, 0), (SPAN, 0))
        assert len(hs.ridden(nudge, [c])) == 1

    def test_down_it_then_back_up_starts_it_at_the_turn(self) -> None:
        c = climb(at_m=3000.0, length_m=1000.0)
        # From the east down the climb, and away north at its foot: not ridden.
        route = straight((4500, 0), (2800, 0), (2800, 500))
        assert hs.ridden(route, [c]) == []
        # Down it, past its foot, back up it, and away north at the summit: it starts
        # where the route last passed the foot, on the way up, not on the way down.
        route = straight((4500, 0), (2800, 0), (4000, 0), (4000, 500))
        (found,) = hs.ridden(route, [c])
        assert 1900.0 <= found.start_m <= 1900.0 + hs.ON_CLIMB_M + 1.0
        assert 2900.0 - hs.ON_CLIMB_M - 1.0 <= found.summit_m <= 2900.0

    def test_in_the_order_reached(self) -> None:
        a = climb("a", at_m=5000.0)
        b = climb("b", at_m=1000.0)
        route = straight((0, 0), (SPAN, 0))
        assert [r.climb.id for r in hs.ridden(route, [a, b])] == ["b", "a"]

    def test_a_route_of_one_point_rides_nothing(self) -> None:
        assert hs.ridden([START], [climb()]) == []

    def test_the_climbs_a_route_could_ride(self) -> None:
        on = climb("on")
        off = climb("off", north_m=3000.0)
        route_m = SPAN + 100.0
        assert [c.id for c in hs.candidates_for_naming([on, off], START, END, route_m)] == ["on"]
        assert len(hs.candidates_for_naming([on, off], START, END, 3 * SPAN)) == 2


class TestInWords:
    def test_category_length_grade_and_gain_us_first(self) -> None:
        c = hs.Climb("a", "4", 1300.0, 80.0, 6.2, ((0.0, 0.0), (0.01, 0.0)))
        assert hs.climb_words(c) == (
            "Category 4 climb, 0.8 miles (1.3 km) at 6.2%, 262 ft (80 m) gained"
        )

    def test_one_mile_is_a_mile(self) -> None:
        c = hs.Climb("a", "5", 1609.0, 45.0, 2.8, ((0.0, 0.0), (0.01, 0.0)))
        assert hs.climb_words(c).startswith("Category 5 climb, 1.0 mile (1.6 km) at 2.8%")

    def test_hc_is_said_in_full(self) -> None:
        c = hs.Climb("a", "HC", 18_700.0, 893.0, 4.8, ((0.0, 0.0), (0.1, 0.0)))
        assert hs.climb_words(c).startswith("Hors catégorie (HC) climb, 11.6 miles (18.7 km)")
        assert hs.climb_words(c).endswith("2,930 ft (893 m) gained")

    def test_the_sentence_says_where(self) -> None:
        c = climb(at_m=3000.0, length_m=1000.0, gain=90.0, name="Rock Creek Trail", unpaved=True)
        item = hs.Ridden(c, 1609.344, 2 * 1609.344)
        assert hs.sentence(item) == (
            "At 1.0 mi (1.6 km): Rock Creek Trail, Category 4 climb, 0.6 miles (1.0 km) at 9.0%,"
            " 295 ft (90 m) gained, to the summit at 2.0 mi (3.2 km). Mostly unpaved."
        )
        assert hs.sentence(item, scale=2.0).startswith("At 2.0 mi (3.2 km)")
        assert "to the summit at 4.0 mi (6.4 km)." in hs.sentence(item, scale=2.0)

    def test_the_entry_and_the_row(self) -> None:
        c = climb(at_m=3000.0, length_m=1000.0)
        item = hs.Ridden(c, 1000.0, 2000.0)
        entry = hs.entry(item, scale=1.5)
        assert entry["kind"] == "climb"
        assert (entry["from_m"], entry["to_m"]) == (1500, 3000)
        assert entry["from_mi"] == round(1500 / 1609.344, 2)
        assert entry["text"] == hs.sentence(item, 1.5)
        assert entry["surface"] is None
        row = hs.row(item, scale=1.5)
        assert row["category"] == "4"
        assert (row["from_m"], row["to_m"]) == (1500, 3000)
        assert row["length_m"] == 1000
        assert row["gain_m"] == 90
        assert row["text"] == hs.climb_words(c)

    def test_entries_go_in_route_order(self) -> None:
        description = [{"kind": "stretch", "from_m": m} for m in (0, 1000, 2000)]
        added = [{"kind": "climb", "from_m": 1500}, {"kind": "climb", "from_m": 1000}]
        merged = hs.with_entries(description, added)
        assert [(e["kind"], e["from_m"]) for e in merged] == [
            ("stretch", 0),
            ("climb", 1000),
            ("stretch", 1000),
            ("climb", 1500),
            ("stretch", 2000),
        ]
        late = hs.with_entries(description, [{"kind": "climb", "from_m": 5000}])
        assert late[-1]["kind"] == "climb"

    def test_no_description_stays_none_and_nothing_added_is_unchanged(self) -> None:
        assert hs.with_entries(None, [{"from_m": 0}]) is None
        description = [{"kind": "stretch", "from_m": 0}]
        assert hs.with_entries(description, []) is description


class TestTheChoicesGuards:
    """`retrace_m`, `chosen` and `rides_busy`, which `routing.choose_climb` reads (the owner,
    2026-11-08: "Skip busy climbs if there's a better calm one, yes, unless intentionally
    chosen"; hunts P3, V7)."""

    def test_a_route_that_rides_nothing_twice_retraces_nothing(self) -> None:
        assert hs.retrace_m([straight((0, 0), (5000, 0))]) == 0.0

    def test_an_out_and_back_up_a_climb_is_counted(self) -> None:
        # East 3 km, back west 1 km up the climb, then east again over it: 2 km again.
        got = hs.retrace_m([straight((0, 0), (3000, 0), (2000, 0), (5000, 0))])
        assert got == pytest.approx(2000.0, abs=80.0)

    def test_a_road_crossed_twice_is_no_retrace(self) -> None:
        # A loop that crosses its own way at right angles.
        line = straight((0, 0), (2000, 0), (2000, 500), (1000, 500), (1000, -500), (3000, -500))
        assert hs.retrace_m([line]) == 0.0

    def test_back_the_way_a_stop_was_reached_is_its_own_leg(self) -> None:
        out, back = straight((0, 0), (2000, 0)), straight((2000, 0), (0, 0))
        assert hs.retrace_m([out, back]) == 0.0
        assert hs.retrace_m([out + back[1:]]) > 1500.0

    def test_a_point_on_its_line_or_at_its_end_chose_the_climb(self) -> None:
        c = climb(at_m=3000.0, length_m=1000.0)
        on = (START[0] + east(3500.0), START[1] + north(20.0))
        assert hs.chosen(c, [START, on])
        assert hs.chosen(c, [START, c.summit])
        assert not hs.chosen(c, [START, END])
        assert not hs.chosen(c, [])

    def test_a_route_up_a_busy_climb_rides_busy_unless_it_was_chosen(self) -> None:
        busy = climb(busy=True)
        calm = climb(ident="b", busy=False)
        route = straight((0, 0), (5000, 0))
        assert hs.rides_busy(route, [busy], [START, END])
        assert not hs.rides_busy(route, [calm], [START, END])
        assert not hs.rides_busy(route, [busy], [START, busy.summit])
        # Not ridden: a busy climb elsewhere says nothing.
        assert not hs.rides_busy(straight((0, 0), (0, 3000)), [busy], [START, END])


@pytest.fixture
def in_turn(settings):
    """The asks made one after another on the caller's own thread (the pool off), so a
    stand-in that answers by the order it is called answers each proposal its own."""
    settings.ROUTER_PARALLEL_CALLS = 1


class Asker:
    """The router, stood in for: answers each call from `answers` (a trip, None for
    no route, or an exception), and records the points it was asked through."""

    def __init__(self, *answers) -> None:
        self.answers = list(answers)
        self.asked: list[list] = []

    def __call__(self, vias):
        self.asked.append(vias)
        answer = self.answers.pop(0) if self.answers else {"legs": [{}]}
        if isinstance(answer, Exception):
            raise answer
        return answer


def trip(name: str) -> dict:
    return {"legs": [{"shape": ""}], "name": name}


@pytest.mark.usefixtures("in_turn")
class TestSeek:
    def run(self, climbs, ask, left=lambda: 10.0, already=(), **kw):
        return hs.seek(climbs, START, END, 2 * SPAN, already, ask, left, **kw)

    def test_no_climbs_file_asks_nothing_and_says_so(self) -> None:
        ask = Asker()
        out = self.run(None, ask)
        assert ask.asked == []
        assert out.limited == "no_climbs"
        assert out.trips == []
        assert out.info() == {"near": 0, "asked": 0, "found": 0, "limited": "no_climbs"}

    def test_each_proposal_is_asked_for_through_its_climbs(self) -> None:
        a = climb("a", category="3", at_m=5000.0)
        b = climb("b", category="4", at_m=1000.0)
        c = climb("c", category="5", at_m=7000.0, length_m=600.0)
        ask = Asker(trip("a"), trip("b"), trip("pair"))
        out = self.run([a, b, c], ask)
        # MAX_CANDIDATES at once, all of use: the fourth proposal is not asked.
        assert ask.asked == [hs.via_points(a), hs.via_points(b), hs.vias_of((b, a))]
        assert [t["name"] for t in out.trips] == ["a", "b", "pair"]
        assert [[x.id for x in p] for p in out.asked_for] == [["a"], ["b"], ["b", "a"]]
        assert out.info() == {"near": 3, "asked": 3, "found": 3, "limited": None}

    def test_a_route_of_no_use_is_replaced_by_the_next_climb(self) -> None:
        """Residual panel 2026-12-11, Mountain Goat 2: the seek stopped at three asks, and 31
        of 33 routes were then thrown away. A route over the budget or doubling back
        (`usable`) is replaced by the next proposal, up to MAX_ASKS."""
        a = climb("a", category="3", at_m=5000.0)
        b = climb("b", category="4", at_m=1000.0)
        c = climb("c", category="5", at_m=7000.0, length_m=600.0)
        ask = Asker(trip("a long"), trip("b back"), trip("pair"), trip("c"))
        why = {"a long": "over_budget", "b back": "retrace"}
        out = self.run([a, b, c], ask, usable=lambda one, _asked: why.get(one["name"]))
        assert ask.asked == [
            hs.via_points(a), hs.via_points(b), hs.vias_of((b, a)), hs.via_points(c),
        ]  # fmt: skip
        assert [t["name"] for t in out.trips] == ["pair", "c"]
        assert [[x.id for x in p] for p in out.asked_for] == [["b", "a"], ["c"]]
        assert out.info() == {
            "near": 3, "asked": 4, "found": 2, "limited": None,
            "dropped": {"over_budget": 1, "retrace": 1},
        }  # fmt: skip
        # Never past MAX_ASKS, however many are of no use.
        many = [climb(str(k), at_m=300.0 + 1000.0 * k, length_m=500.0) for k in range(8)]
        ask = Asker()
        out = self.run(many, ask, usable=lambda one, _asked: "over_budget")
        assert len(ask.asked) == 9 and out.trips == []
        # It asks on past six calls (r7 panel 2026-12-11, Mountain Goat 2.3), to its own cap.
        assert hs.HILL_MAX_ASKS == 12
        lots = [climb(str(k), at_m=300.0 + 400.0 * k, length_m=200.0) for k in range(20)]
        ask = Asker()
        out = self.run(lots, ask, usable=lambda one, _asked: "over_budget")
        assert len(ask.asked) == hs.HILL_MAX_ASKS and out.trips == []

    def test_a_retry_takes_a_proposals_place_not_one_more(self) -> None:
        """Review of PR #1641: a retry (the dirt seek's run cut back) was asked on top of the
        proposals, so a seek of six could make twelve calls, past the MAX_ASKS it says."""
        ask = Asker()
        proposals = [(k,) for k in range(hs.MAX_ASKS)]
        out = hs.ask_each(
            hs.Seek(), proposals, ask, lambda: 10.0, lambda p: [p],
            usable=lambda _trip, _p: "over_budget", want=hs.MAX_CANDIDATES,
            retry=lambda p, _trip, _why: None if p[0] == "again" else ("again", p[0]),
        )  # fmt: skip
        assert len(ask.asked) == hs.MAX_ASKS
        assert out.info()["dropped"] == {"over_budget": hs.MAX_ASKS}

    def test_the_corridor_is_sized_at_the_plans_own_circuity(self) -> None:
        """Round 4 (all-types retest of 2026-12-10): at 1.2 beside calm routes 1.4 to 1.7
        times the straight line, 11 of the 25 routes the seek found on eight Mountain Goat
        trips came back over the budget. A climb 3 km off the line fits a budget of 1.5
        times a route 1.2 times the straight line at 1.2, and not at the plan's 1.7."""
        far = climb("far", at_m=4000.0, north_m=3000.0)
        budget = 1.5 * 1.2 * SPAN
        assert hs.estimate_m(START, END, (far,)) < budget < hs.estimate_m(START, END, (far,), 1.7)
        ask = Asker(trip("far"))
        assert hs.seek([far], START, END, budget, (), ask, lambda: 10.0).asked == 1
        ask = Asker(trip("far"))
        out = hs.seek([far], START, END, budget, (), ask, lambda: 10.0, circuity=1.7)
        assert ask.asked == [] and out.info()["near"] == 0

    def test_asked_together_the_routes_keep_their_proposals_order(self, settings) -> None:
        """Round 3 review 2026-12-10, C 5: the asks run on the pool at once, and each route
        is still read against the proposal it answers."""
        import threading

        settings.ROUTER_PARALLEL_CALLS = 3
        a = climb("a", category="3", at_m=5000.0)
        b = climb("b", category="4", at_m=1000.0)
        c = climb("c", category="5", at_m=7000.0, length_m=600.0)
        names = {
            str(hs.vias_of((b, a))): "pair",
            str(hs.via_points(a)): "a",
            str(hs.via_points(b)): "b",
        }
        together = threading.Barrier(3, timeout=5.0)

        def ask(vias):
            # Passes only where all three asks are running at once.
            together.wait()
            return trip(names[str(vias)])

        out = self.run([a, b, c], ask)
        assert [t["name"] for t in out.trips] == ["a", "b", "pair"]
        assert [[x.id for x in p] for p in out.asked_for] == [["a"], ["b"], ["b", "a"]]
        assert out.info() == {"near": 3, "asked": 3, "found": 3, "limited": None}

    def test_a_route_the_router_has_none_for_is_counted_as_refused(self) -> None:
        a = climb("a", category="3", at_m=5000.0)
        c = climb("c", category="5", at_m=7000.0, length_m=600.0)
        out = self.run([a, c], Asker(None, trip("c")))
        assert out.info() == {
            "near": 2, "asked": 3, "found": 2, "limited": None, "dropped": {"refused": 1},
        }  # fmt: skip

    def test_the_estimate_takes_the_plans_own_circuity(self) -> None:
        """Round 3 review, C 1: a way there estimated at 1.2 times its straight line is short
        of a plan whose routes run 1.8 times theirs."""
        c = climb("a", at_m=3000.0, length_m=1000.0, north_m=500.0)
        at_grid = hs.estimate_m(START, END, (c,))
        at_plan = hs.estimate_m(START, END, (c,), 1.8)
        assert at_plan - c.length_m == pytest.approx((at_grid - c.length_m) * 1.8 / hs.CIRCUITY)

    def test_no_route_is_skipped(self) -> None:
        a = climb("a", category="3", at_m=5000.0)
        b = climb("b", category="4", at_m=1000.0)
        c = climb("c", category="5", at_m=7000.0, length_m=600.0)
        out = self.run([a, b, c], Asker(None, {"legs": []}, trip("pair"), trip("c")))
        assert [t["name"] for t in out.trips] == ["pair", "c"]
        assert [[x.id for x in p] for p in out.asked_for] == [["b", "a"], ["c"]]
        assert out.asked == 4

    def test_out_of_time_ends_it(self) -> None:
        a = climb("a", category="3", at_m=5000.0)
        b = climb("b", category="4", at_m=1000.0)
        c = climb("c", category="5", at_m=7000.0, length_m=600.0)
        ask = Asker(trip("a"), hs.OutOfTime("no"), trip("c"))
        out = self.run([a, b, c], ask)
        assert len(ask.asked) == 2
        assert [t["name"] for t in out.trips] == ["a"]
        assert out.limited == "time"

    def test_too_little_time_left_asks_no_more(self) -> None:
        a = climb("a", category="3", at_m=5000.0)
        b = climb("b", category="4", at_m=1000.0)
        times = iter([10.0] + [hs.ROUND_MIN_S - 0.1] * 5)
        ask = Asker()
        out = self.run([a, b], ask, left=lambda: next(times))
        assert len(ask.asked) == 1
        assert out.limited == "time"
        assert out.asked == 1

    def test_a_climb_the_router_already_rides_is_not_asked_for(self) -> None:
        a = climb("a", category="3", at_m=5000.0)
        b = climb("b", category="4", at_m=1000.0, north_m=600.0)
        own = straight((0, 0), (SPAN, 0))
        ask = Asker()
        out = self.run([a, b], ask, already=[own])
        assert ask.asked == [hs.via_points(b)]
        assert [c.id for c in out.near] == ["a", "b"]

    def test_nothing_in_the_corridor_asks_nothing(self) -> None:
        ask = Asker()
        out = hs.seek([climb(north_m=20_000.0)], START, END, SPAN, (), ask, lambda: 10.0)
        assert ask.asked == []
        assert out.limited is None
        assert out.info()["near"] == 0

    def test_gravel_avoided_is_passed_on(self) -> None:
        ask = Asker()
        self.run([climb(unpaved=True)], ask, avoid_gravel=True)
        assert ask.asked == []


class TestThePlansCall:
    """`routing.hill_seek`: what the router is asked, and what it does with what it
    answers. The router is a stand-in for `_transport`."""

    @pytest.fixture
    def climbs_file(self, tmp_path, monkeypatch):
        c = climb("a", at_m=3000.0, length_m=1000.0, north_m=500.0)
        path = tmp_path / "climbs.json"
        path.write_text(
            json.dumps(
                doc(
                    raw(
                        id="a",
                        c=c.category,
                        l=c.length_m,
                        r=c.gain_m,
                        g=c.grade_pct,
                        line=[list(p) for p in c.line],
                    )
                )
            )
        )
        monkeypatch.setattr(hs, "CLIMBS_FILE", path)
        return c

    def plan_parts(self):
        request = {
            "locations": [
                {"lon": START[0], "lat": START[1], "type": "break"},
                {"lon": END[0], "lat": END[1], "type": "break"},
            ],
            "costing": "bicycle",
            "alternates": 3,
        }
        own = {"summary": {"length": SPAN * 1.1 / 1000}, "legs": []}
        deadline = routing.Deadline(routing.clock() + 30.0, 10.0)
        return request, own, deadline

    def test_through_the_climb_without_alternates(self, climbs_file, monkeypatch) -> None:
        calls = []

        def transport(url, payload, timeout):
            calls.append((url, payload, timeout))
            return {"trip": trip("through")}

        monkeypatch.setattr(routing, "_transport", transport)
        request, own, deadline = self.plan_parts()
        out = routing.hill_seek([own], [list(START), list(END)], request, "standard", deadline, 1.5)
        calls = [call for call in calls if len(call[1]["locations"]) > 2]
        assert len(calls) == 1
        url, payload, timeout = calls[0]
        assert url.endswith("/route")
        assert "alternates" not in payload
        assert payload["locations"][0] == request["locations"][0]
        assert payload["locations"][-1] == request["locations"][-1]
        middle = payload["locations"][1:-1]
        assert [(p["lon"], p["lat"]) for p in middle] == hs.via_points(climbs_file)
        assert {p["type"] for p in middle} == {"through"}
        assert timeout <= routing.ALTERNATES_TIMEOUT_S
        assert [t["name"] for t in out.trips] == ["through"]
        # The plan's own request is left as it was.
        assert request["alternates"] == 3 and len(request["locations"]) == 2

    def test_the_climbs_are_looked_for_at_the_plans_own_circuity(
        self, climbs_file, monkeypatch
    ) -> None:
        """Round 4: the climb 500 m off the line is inside 1.05 times a route 1.2 times the
        straight line at 1.2; where the plan's own route runs 1.7 times the straight line
        the way to it and from it is estimated at that."""
        seen = {}
        real = hs.seek_legs

        def seek_legs(climbs, legs, *args, **kw):
            (leg,) = legs
            seen["circuity"] = leg.circuity
            return real(climbs, legs, *args, **kw)

        monkeypatch.setattr(hs, "seek_legs", seek_legs)
        monkeypatch.setattr(routing, "_transport", lambda *a: {"trip": trip("through")})
        request, _own, deadline = self.plan_parts()
        own = {"summary": {"length": SPAN * 1.7 / 1000}, "legs": []}
        routing.hill_seek([own], [list(START), list(END)], request, "standard", deadline, 1.05)
        assert seen["circuity"] == pytest.approx(1.7, rel=0.01)
        # A route near the straight line: never under the street grid's figure.
        own = {"summary": {"length": SPAN * 1.05 / 1000}, "legs": []}
        routing.hill_seek([own], [list(START), list(END)], request, "standard", deadline, 1.05)
        assert seen["circuity"] == hs.CIRCUITY

    def test_a_refusal_is_no_route_and_a_dead_router_is_out_of_time(
        self, climbs_file, monkeypatch
    ) -> None:
        request, own, deadline = self.plan_parts()

        def refuse(url, payload, timeout):
            raise routing.RouterRefused(400, 442, "no path")

        monkeypatch.setattr(routing, "_transport", refuse)
        out = routing.hill_seek([own], [list(START), list(END)], request, "standard", deadline, 1.5)
        assert out.trips == [] and out.asked == 1 and out.limited is None
        assert out.dropped == {"refused": 1} and out.road_said == "refused"

        def dead(url, payload, timeout):
            raise routing.RouterUnavailable("down")

        monkeypatch.setattr(routing, "_transport", dead)
        out = routing.hill_seek([own], [list(START), list(END)], request, "standard", deadline, 1.5)
        assert out.trips == [] and out.limited == "time" and out.road is None

    def test_the_plain_road_route_is_one_more_candidate(self, climbs_file, monkeypatch) -> None:
        """Round 3 review 2026-12-10, C 4: the plan's own request at Road Bike's costing,
        through no climb, beside the routes through the climbs; not one of them."""
        from core import presets

        calls = []

        from core.dedodge import encode_polyline6

        road_shape = encode_polyline6([START, (START[0] + east(500.0), START[1]), END])

        def transport(url, payload, timeout):
            calls.append(payload)
            road = len(payload["locations"]) == 2
            return {"trip": {"legs": [{"shape": road_shape if road else ""}]}}

        monkeypatch.setattr(routing, "_transport", transport)
        request, own, deadline = self.plan_parts()
        request["costing_options"] = presets.costing("mountain-goat")
        request["costing_options"]["bicycle"]["cycling_speed"] = 21.0
        out = routing.hill_seek([own], [list(START), list(END)], request, "standard", deadline, 1.5)
        (road,) = [c for c in calls if len(c["locations"]) == 2]
        assert "alternates" not in road and road["locations"] == request["locations"]
        expected = presets.costing(presets.ROAD_BIKE)
        expected["bicycle"]["cycling_speed"] = 21.0
        assert road["costing_options"] == {
            "bicycle": {"ferry_cost": ferries.WAIT_S, **expected["bicycle"]}
        }
        assert out.road == {"legs": [{"shape": road_shape}]} and out.road not in out.trips
        assert out.info() == {"near": 1, "asked": 1, "found": 1, "limited": None, "road": "found"}

    def test_a_road_route_the_plan_already_has_is_not_a_candidate(
        self, climbs_file, monkeypatch
    ) -> None:
        monkeypatch.setattr(routing, "_transport", lambda *a: {"trip": {"legs": [{"shape": ""}]}})
        request, _own, deadline = self.plan_parts()
        own = {"summary": {"length": SPAN * 1.1 / 1000}, "legs": [{"shape": ""}]}
        out = routing.hill_seek([own], [list(START), list(END)], request, "standard", deadline, 1.5)
        assert out.road is None and out.road_said == "same"

    def test_a_plan_at_road_bikes_costing_asks_for_no_road_route(
        self, climbs_file, monkeypatch
    ) -> None:
        from core import presets

        calls = []
        monkeypatch.setattr(
            routing, "_transport", lambda url, payload, t: calls.append(payload) or {"trip": {}}
        )
        request, own, deadline = self.plan_parts()
        request["costing_options"] = presets.costing(presets.ROAD_BIKE)
        out = routing.hill_seek([own], [list(START), list(END)], request, "standard", deadline, 1.5)
        assert all(len(c["locations"]) > 2 for c in calls) and out.road_said is None

    def test_the_budget_is_the_ratio_of_the_routers_own(self, climbs_file, monkeypatch) -> None:
        monkeypatch.setattr(routing, "_transport", lambda *a: {"trip": trip("x")})
        request, own, deadline = self.plan_parts()
        # At 1.0 nothing past the straight line fits; at 1.5 the climb does.
        out = routing.hill_seek([own], [list(START), list(END)], request, "standard", deadline, 1.0)
        assert out.asked == 0
        out = routing.hill_seek([own], [list(START), list(END)], request, "standard", deadline, 1.5)
        assert out.asked == 1

    def test_no_time_left_in_the_plan_asks_nothing(self, climbs_file, monkeypatch) -> None:
        monkeypatch.setattr(routing, "_transport", lambda *a: {"trip": trip("x")})
        request, own, _ = self.plan_parts()
        deadline = routing.Deadline(routing.clock() + hs.TRACE_RESERVE_S + 1.0, 10.0)
        out = routing.hill_seek([own], [list(START), list(END)], request, "standard", deadline, 1.5)
        assert out.asked == 0 and out.limited == "time" and out.road_said is None

    def test_no_climbs_file_asks_nothing(self, tmp_path, monkeypatch) -> None:
        monkeypatch.setattr(hs, "CLIMBS_FILE", tmp_path / "none.json")
        called = []
        monkeypatch.setattr(routing, "_transport", lambda *a: called.append(a) or {"trip": {}})
        request, own, deadline = self.plan_parts()
        out = routing.hill_seek([own], [list(START), list(END)], request, "standard", deadline, 1.5)
        # Nothing through a climb; the plain road route needs no climbs file.
        assert [len(c[1]["locations"]) for c in called] == [2] and out.limited == "no_climbs"


class TestLegByLeg:
    """Residual panel 2026-12-11, Mountain Goat 1: a loop or a plan with a stop got no climb
    search (`limited: loop`); Rosslyn to East Falls Church and back climbed less than the
    one-way. The seek runs leg by leg (`seek_legs`, `routing.seek_legs_of`)."""

    OUT = climb("out", at_m=3000.0, length_m=1000.0, north_m=500.0)
    # On the way back (west), a climb up westward, south of the line.
    BACK = climb("back", at_m=5000.0, length_m=1000.0, north_m=-500.0, westward=True)

    @pytest.fixture
    def climbs_file(self, tmp_path, monkeypatch):
        rows = [
            raw(id=c.id, c=c.category, l=c.length_m, r=c.gain_m, g=c.grade_pct,
                line=[list(p) for p in c.line])
            for c in (self.OUT, self.BACK)
        ]  # fmt: skip
        path = tmp_path / "climbs.json"
        path.write_text(json.dumps(doc(*rows)))
        monkeypatch.setattr(hs, "CLIMBS_FILE", path)

    def loop(self):
        leg_km = SPAN * 1.3 / 1000
        request = {
            "locations": [
                {"lon": START[0], "lat": START[1], "type": "break"},
                {"lon": END[0], "lat": END[1], "type": "break"},
                {"lon": START[0], "lat": START[1], "type": "break"},
            ],
            "costing": "bicycle",
        }
        own = {
            "summary": {"length": 2 * leg_km},
            "legs": [{"summary": {"length": leg_km}, "shape": ""} for _ in range(2)],
        }
        return request, own, routing.Deadline(routing.clock() + 30.0, 10.0)

    @pytest.mark.usefixtures("in_turn", "climbs_file")
    def test_each_leg_is_sought_and_the_best_of_each_asked_together(self, monkeypatch) -> None:
        calls = []

        def transport(url, payload, timeout):
            calls.append(payload["locations"])
            return {"trip": trip("x")}

        monkeypatch.setattr(routing, "_transport", transport)
        request, own, deadline = self.loop()
        points = [list(START), list(END), list(START)]
        out = routing.hill_seek([own], points, request, "standard", deadline, 1.5)
        through = [c for c in calls if any(p["type"] == "through" for p in c)]

        def legs_of(locations) -> dict[int, list]:
            """The through points after each of the plan's own points."""
            out, leg = {}, -1
            for p in locations:
                if p["type"] == "break":
                    leg += 1
                else:
                    out.setdefault(leg, []).append((p["lon"], p["lat"]))
            return out

        asked = [legs_of(c) for c in through]
        # Best first, the legs in turn: the way out's climb on leg 0, the way back's on leg 1;
        # last, the best of each leg together.
        assert asked[:2] == [{0: hs.via_points(self.OUT)}, {1: hs.via_points(self.BACK)}]
        assert asked[-1] == {0: hs.via_points(self.OUT), 1: hs.via_points(self.BACK)}
        assert len(asked) == hs.MAX_CANDIDATES + 1
        assert out.legs[:2] == [(0,), (1,)] and out.legs[-1] == (0, 1)
        assert [c.id for c in out.asked_for[-1]] == ["out", "back"]
        assert {c.id for c in out.near} == {"out", "back"}

    def test_a_loop_is_sought_where_every_leg_is_inside_the_span(self) -> None:
        a, b = [START[0], START[1]], [END[0], END[1]]
        assert routing.legs_seekable([a, b, a], long_ride=False)
        assert not routing.legs_seekable([a, b, a], long_ride=True)
        far = [START[0] + 1.0, START[1]]
        assert not routing.legs_seekable([a, far, a], long_ride=False)
        # Every leg on one place: nothing to seek along.
        assert not routing.legs_seekable([a, a, a], long_ride=False)
