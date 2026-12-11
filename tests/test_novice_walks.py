"""Novice and Nervous walk the bike past a short busy stretch on the sidewalk beside it
(v0.11.0; the owner, 2026-10-21: "For the Novice or Nervous mode, walk a bike on sidewalk
mode should definitely be a consideration", choosing "Walk the bad stretch")."""

from __future__ import annotations

import dataclasses
import math
import subprocess
import time
from xml.sax.saxutils import quoteattr

import pytest
import test_tile_build_access as tiles_test

from core import novice_walks, refine, routing, walk_turns
from core.dedodge import encode_polyline6


def piece(name: str | None, metres: float) -> routing.Piece:
    return routing.Piece(1, -77.0, 38.9, metres, names=(name,) if name else ())


def deadline() -> routing.Deadline:
    return routing.Deadline(routing.clock() + 30, 10)


# A straight line about 1,000 m long, west to east.
LINE = [[-77.0, 38.95], [-77.0 + 1000 / (111_320 * math.cos(math.radians(38.95))), 38.95]]


def leg(a, b, metres: float) -> dict:
    return {
        "geometry": {"type": "LineString", "coordinates": [a, b]},
        "distance_m": metres,
        "duration_s": round(metres / (4.8 / 3.6), 1),
    }


class TestStretches:
    def test_runs_of_lts_4_or_worse_with_their_road(self) -> None:
        pieces = [piece("Quiet St", 300), piece("Redland Rd", 150), piece("Redland Rd", 100)]
        pieces += [piece("Calm Ave", 200), piece(None, 120)]
        classes = [("1", "path"), ("4", "none"), ("5", "none"), ("2", "none"), ("4", "none")]
        found = routing_free(novice_walks.stretches([(0, 5)], pieces, classes))
        assert found == [
            {"from_m": 300.0, "to_m": 550.0, "road": "Redland Rd", "pieces": [1, 2], "leg": 0,
             "along_m": 0.0},
            {"from_m": 750.0, "to_m": 870.0, "road": None, "pieces": [4], "leg": 0,
             "along_m": 0.0},
        ]  # fmt: skip

    def test_a_short_run_along_the_road_itself_is_riding_on_it(self) -> None:
        """R5 panel 2026-12-11, Novice finding 3: 67 m of Georgia Avenue from Glenmont, 52 m
        of Siesta Drive, 61 m of Belcrest Road, each ridden with no walk."""
        road = routing.Piece(1, -77.0, 38.9, 60.0, names=("Belcrest Rd",), use="road")
        crosswalk = routing.Piece(2, -77.0, 38.9, 30.0, use="pedestrian_crossing")
        calm = piece("Quiet St", 300)
        along = novice_walks.stretches(
            [(0, 3)], [calm, road, calm], [("1", "none"), ("4", "none"), ("1", "none")]
        )
        (run,) = along
        assert run["along_m"] == 60.0 and novice_walks.rides_along(run)
        assert novice_walks.least_m(run) == novice_walks.ALONG_MIN_M
        crossing = novice_walks.stretches(
            [(0, 3)], [calm, crosswalk, calm], [("1", "none"), ("4", "none"), ("1", "none")]
        )
        (run,) = crossing
        assert not novice_walks.rides_along(run) and novice_walks.least_m(run) == novice_walks.MIN_M

    def test_lts_3_is_ridden(self) -> None:
        classes = [("3", "none")]
        assert novice_walks.stretches([(0, 1)], [piece("Georgia Ave", 400)], classes) == []

    def test_a_side_street_mouth_does_not_end_the_stretch(self) -> None:
        pieces = [piece("Big Rd", 200), piece("Big Rd", 10), piece("Big Rd", 200)]
        classes = [("4", "none"), ("3", "none"), ("4", "none")]
        found = novice_walks.stretches([(0, 3)], pieces, classes)
        assert [(f["from_m"], f["to_m"], f["pieces"]) for f in found] == [(0.0, 410.0, [0, 2])]

    def test_a_stop_ends_the_stretch(self) -> None:
        pieces = [piece("Big Rd", 200), piece("Big Rd", 200)]
        classes = [("4", "none"), ("4", "none")]
        found = novice_walks.stretches([(0, 1), (1, 2)], pieces, classes)
        assert [(f["from_m"], f["to_m"]) for f in found] == [(0.0, 200.0), (200.0, 400.0)]


def routing_free(found: list[dict]) -> list[dict]:
    return [{**f, "from_m": round(f["from_m"], 1), "to_m": round(f["to_m"], 1)} for f in found]


class TestWalks:
    def stretch(self, from_m: float, to_m: float, road: str | None = "Redland Rd") -> dict:
        return {"from_m": from_m, "to_m": to_m, "road": road, "pieces": [0]}

    def test_a_short_stretch_with_a_sidewalk_is_walked(self) -> None:
        asked = []

        def walk(a, b):
            asked.append((a, b))
            return leg(a, b, 330.0)

        found = novice_walks.walks(
            [self.stretch(200, 500)], LINE, 1000.0, 1000.0, walk, lambda _line: 20.0
        )
        assert len(found) == 1
        walked = found[0]
        assert (walked["from_m"], walked["to_m"], walked["road"]) == (200, 500, "Redland Rd")
        assert walked["ride_m"] == 300.0
        assert walked["distance_m"] == 330.0
        # Asked from the stretch's start to its end on the route's line.
        (a, b) = asked[0]
        assert a[0] == pytest.approx(LINE[0][0] + (LINE[1][0] - LINE[0][0]) * 0.2, abs=1e-6)
        assert b[0] == pytest.approx(LINE[0][0] + (LINE[1][0] - LINE[0][0]) * 0.5, abs=1e-6)

    @pytest.mark.parametrize(("from_m", "to_m"), [(100, 150), (0, 900)])
    def test_a_crossing_or_a_long_stretch_is_not_walked(self, from_m, to_m) -> None:
        def walk(a, b):
            raise AssertionError("no walk is asked for")

        stretch = self.stretch(from_m, to_m)
        assert novice_walks.walks([stretch], LINE, 1000.0, 1000.0, walk, lambda _: 0.0) == []

    def test_a_short_run_ridden_along_the_road_is_walked(self) -> None:
        asked: list = []

        def walk(a, b):
            asked.append((a, b))
            return leg(a, b, 70.0)

        short = {**self.stretch(400.0, 460.0), "along_m": 60.0}
        walked = novice_walks.walks([short], LINE, 1000.0, 1000.0, walk, lambda line: 0.0)
        assert len(walked) == 1 and len(asked) == 1
        # The same 60 m as a crossing (a crosswalk, no road of its own) is not.
        crossing = {**short, "along_m": 0.0}
        assert novice_walks.walks([crossing], LINE, 1000.0, 1000.0, walk, lambda line: 0.0) == []

    def test_the_busiest_run_is_asked_first_and_walks_come_in_route_order(self) -> None:
        asked: list = []

        def walk(a, b):
            asked.append(a[0])
            return leg(a, b, (b[0] - a[0]) * 111_320 * math.cos(math.radians(38.95)))

        runs = [{**self.stretch(100.0 * i, 100.0 * i + 30.0), "along_m": 30.0} for i in range(3)]
        runs.append(self.stretch(600.0, 900.0))
        walked = novice_walks.walks(runs, LINE, 1000.0, 1000.0, walk, lambda line: 0.0)
        assert asked[0] == max(asked)  # the 300 m run first
        assert [w["from_m"] for w in walked] == sorted(w["from_m"] for w in walked)
        assert 600 in [w["from_m"] for w in walked]

    def test_a_walk_that_begins_just_past_a_red_junction_begins_before_it(self) -> None:
        """Round 10 (the r9 panel, Novice 2: Columbia to Ellicott City, a red unsignalled
        left at 10,765 m and the walk along that road from 10,767 m): the rider was told to
        ride the turn and then get off. The walk is asked from before the junction."""
        asked: list = []

        def walk(a, b):
            asked.append((a, b))
            return leg(a, b, 330.0)

        stretch = self.stretch(202, 500)
        (walked,) = novice_walks.walks(
            [stretch], LINE, 1000.0, 1000.0, walk, lambda _line: 20.0, reds=[200.0, 640.0]
        )
        back = 200 - novice_walks.JOIN_GAP_M
        assert (walked["from_m"], walked["to_m"], walked["red_m"]) == (back, 500, 200)
        assert walked["ride_m"] == 500 - back and walked["pieces"] == stretch["pieces"]
        assert asked[0][0][0] == pytest.approx(
            LINE[0][0] + (LINE[1][0] - LINE[0][0]) * back / 1000.0, abs=1e-6
        )
        # The directions say the walk from there, ahead of the turn.
        assert novice_walks.public([walked])[0]["red_m"] == 200
        assert novice_walks._entry(walked)["from_m"] == back
        # A red junction farther back, one inside the stretch, or none: the stretch's own start.
        for reds in ([150.0], [230.0], [], None):
            (plain,) = novice_walks.walks(
                [stretch], LINE, 1000.0, 1000.0, walk, lambda _line: 20.0, reds=reds
            )
            assert (plain["from_m"], plain["red_m"]) == (202, None), reds

    def test_a_walk_that_cannot_begin_before_the_red_junction_begins_at_its_stretch(self) -> None:
        # No way on foot across the junction: the walk the stretch had before is kept.
        asked: list = []

        def walk(a, b):
            asked.append(a)
            first = len(asked) == 1
            return None if first else leg(a, b, 330.0)

        (walked,) = novice_walks.walks(
            [self.stretch(202, 500)], LINE, 1000.0, 1000.0, walk, lambda _l: 20.0, reds=[200.0]
        )
        assert (walked["from_m"], walked["red_m"]) == (202, None) and len(asked) == 2

    def test_a_walk_on_the_carriageway_is_not_offered(self) -> None:
        found = novice_walks.walks(
            [self.stretch(200, 500)],
            LINE,
            1000.0,
            1000.0,
            lambda a, b: leg(a, b, 300.0),
            lambda _line: 300.0,
        )
        assert found == []

    def test_a_walk_the_long_way_round_is_not_offered(self) -> None:
        found = novice_walks.walks(
            [self.stretch(200, 500)],
            LINE,
            1000.0,
            1000.0,
            lambda a, b: leg(a, b, 700.0),
            lambda _line: 0.0,
        )
        assert found == []

    def test_no_walk_on_foot_or_no_trace_offers_nothing(self) -> None:
        stretch = [self.stretch(200, 500)]
        assert novice_walks.walks(stretch, LINE, 1000.0, 1000.0, lambda a, b: None, None) == []
        found = novice_walks.walks(
            stretch, LINE, 1000.0, 1000.0, lambda a, b: leg(a, b, 300.0), lambda _line: None
        )
        assert found == []

    def test_at_most_a_few_walks_are_asked_for(self) -> None:
        asked = []

        def walk(a, b):
            asked.append(a)
            return None

        many = [self.stretch(i * 200, i * 200 + 100) for i in range(5)]
        novice_walks.walks(many, LINE, 1000.0, 1000.0, walk, lambda _: 0.0)
        assert len(asked) == novice_walks.MOST

    def test_the_directions_measure_is_the_routers(self) -> None:
        # Pieces measuring 900 m on a route the router says is 1,000 m.
        found = novice_walks.walks(
            [self.stretch(180, 450)],
            LINE,
            900.0,
            1000.0,
            lambda a, b: leg(a, b, 300.0),
            lambda _: 0.0,
        )
        assert (found[0]["from_m"], found[0]["to_m"], found[0]["ride_m"]) == (200, 500, 300.0)


class TestJoinedRuns:
    """Route-fitness review 2026-12-10, 03 finding 4 (Vienna to Tysons): 0.16 mi of
    International Drive's carriageway was ridden and only the sidewalk run after it walked."""

    def runs(self, gap_m: float = 40.0) -> list[dict]:
        carriageway = {"from_m": 100.0, "to_m": 360.0, "road": "Big Dr", "pieces": [1], "leg": 0}
        sidewalk = {
            "from_m": 360.0 + gap_m,
            "to_m": 510.0 + gap_m,
            "road": None,
            "pieces": [3],
            "leg": 0,
        }
        return [carriageway, sidewalk]

    def test_a_busy_run_and_the_sidewalk_run_after_it_are_one_walk(self) -> None:
        asked = []

        def walk(a, b):
            asked.append((a, b))
            return leg(a, b, 470.0)

        found = novice_walks.walks(self.runs(), LINE, 1000.0, 1000.0, walk, lambda _line: 0.0)
        assert len(found) == 1 and len(asked) == 1
        walked = found[0]
        # From the carriageway run's start (the last calm point) to the sidewalk run's end.
        assert (walked["from_m"], walked["to_m"], walked["road"]) == (100, 550, "Big Dr")
        assert walked["pieces"] == [1, 3] and walked["ride_m"] == 450.0

    def test_where_the_one_walk_cannot_be_made_each_run_is_asked_on_its_own(self) -> None:
        def roadside(line):
            # Any walk that starts on the carriageway run follows the carriageway.
            start = LINE[0][0] + (LINE[1][0] - LINE[0][0]) * 0.1
            return 260.0 if abs(line[0][0] - start) < 1e-5 else 0.0

        found = novice_walks.walks(
            self.runs(), LINE, 1000.0, 1000.0, lambda a, b: leg(a, b, 160.0), roadside
        )
        assert [(w["from_m"], w["to_m"], w["pieces"]) for w in found] == [(400, 550, [3])]

    def test_runs_a_block_or_more_apart_or_on_two_legs_are_not_joined(self) -> None:
        apart = self.runs(gap_m=novice_walks.MIN_M)
        assert [len(g) for g in novice_walks.groups(apart)] == [1, 1]
        legs = self.runs()
        legs[1]["leg"] = 1
        assert [len(g) for g in novice_walks.groups(legs)] == [1, 1]
        assert [len(g) for g in novice_walks.groups(self.runs())] == [2]

    def test_two_crossings_close_together_are_still_crossings(self) -> None:
        def walk(a, b):
            raise AssertionError("no walk is asked for")

        crossings = [
            {"from_m": 100.0, "to_m": 130.0, "road": None, "pieces": [1], "leg": 0},
            {"from_m": 170.0, "to_m": 200.0, "road": None, "pieces": [3], "leg": 0},
        ]
        assert novice_walks.walks(crossings, LINE, 1000.0, 1000.0, walk, lambda _: 0.0) == []


class TestTheUnwalkableRound:
    """A run of real LTS 4 that cannot be walked is asked round once (`settle`)."""

    @staticmethod
    def read_of(tiers: list[str], shift_east: float = 0.0, events=None) -> refine.Analysis:
        """A route read: one 100 m piece per tier, east along 38.95, 600 m in from the start."""
        step = 100 / (111_320 * math.cos(math.radians(38.95)))
        pieces = [
            routing.Piece(i + 1, -77.0 + shift_east + (i + 0.5) * step, 38.95, 100.0)
            for i in range(len(tiers))
        ]
        return refine.Analysis(
            length_m=100.0 * len(tiers),
            cost_s=1000.0,
            exposure_m=0.0,
            climb_m=0.0,
            pieces=pieces,
            classes=[(tier, "none") for tier in tiers],
            events=events or [],
        )

    @staticmethod
    def trip(name: str, metres: float) -> dict:
        step = metres / (111_320 * math.cos(math.radians(38.95)))
        shape = encode_polyline6([(-77.0, 38.95), (-77.0 + step, 38.95)])
        return {"legs": [{"shape": shape}], "summary": {"length": metres / 1000}, "name": name}

    def world(self, monkeypatch, readings: dict, answer):
        asked: list[dict] = []
        monkeypatch.setattr(
            refine,
            "analyse",
            lambda trip, ctx, deadline, with_events=True: readings[trip["name"]],
        )

        def call(variant, endpoint, payload, deadline):
            asked.append(payload)
            if isinstance(answer, Exception):
                raise answer
            return {"trip": answer}

        monkeypatch.setattr(routing, "_call", call)
        return asked

    @staticmethod
    def walker(walkable=lambda a, b: False):
        """Walks along the line; `walkable(a, b)` says which have a sidewalk beside them."""

        def make():
            def walk(a, b):
                metres = abs(b[0] - a[0]) * 111_320 * math.cos(math.radians(38.95))
                found = leg(a, b, round(metres, 1))
                found["ok"] = walkable(a, b)
                walks_made.append(found)
                return found

            walks_made: list[dict] = []
            return walk, lambda line: 0.0 if walks_made[-1]["ok"] else 500.0

        return make

    def ctx(self):
        from test_refine import context

        ctx = context()
        ctx.points = [[-77.0, 38.95], [-77.0 + 0.04, 38.95]]
        return ctx

    # 600 m calm, 300 m of LTS 4 with no sidewalk, 1,100 m calm: its middle clear of the ends.
    BUSY = ["1"] * 6 + ["4"] * 3 + ["1"] * 11
    ROUND = ["1"] * 9 + ["2"] * 3 + ["1"] * 11

    def test_a_run_that_cannot_be_walked_is_asked_round_and_the_calm_way_taken(
        self, monkeypatch
    ) -> None:
        readings = {"busy": self.read_of(self.BUSY), "round": self.read_of(self.ROUND)}
        asked = self.world(monkeypatch, readings, self.trip("round", 2300.0))
        ctx = self.ctx()
        answered, info = novice_walks.settle(self.trip("busy", 2000.0), ctx, self.walker())
        assert answered["name"] == "round"
        # What decided is on the answer where the way round is taken too (round 9).
        figures = {"route": info.pop("route"), "taken_route": info.pop("taken_route")}
        assert info == {
            "unwalked_m": 300.0,
            "asked": True,
            "taken": True,
            "limited": None,
            "refused": None,
        }
        assert figures["route"]["unwalked_m"] == 300.0
        assert figures["taken_route"]["unwalked_m"] == 0.0
        assert figures["taken_route"]["junction_added_m"] == 0.0
        (payload,) = asked
        assert "alternates" not in payload
        excluded = payload["exclude_locations"]
        # Points on the busy run only, and the later ways round keep off them too.
        busy = readings["busy"].pieces[6:9]
        assert excluded and all(
            any(x["lon"] == p.lon and x["lat"] == p.lat for p in busy) for x in excluded
        )
        assert ctx.level_excludes == excluded

    def test_a_run_with_a_sidewalk_is_walked_and_nothing_is_asked(self, monkeypatch) -> None:
        asked = self.world(monkeypatch, {"busy": self.read_of(self.BUSY)}, self.trip("round", 1))
        answered, info = novice_walks.settle(
            self.trip("busy", 2000.0), self.ctx(), self.walker(lambda a, b: True)
        )
        assert answered["name"] == "busy" and not asked
        assert info["unwalked_m"] == 0.0 and info["asked"] is False

    def test_a_way_round_that_rides_as_much_lts_4_is_not_taken(self, monkeypatch) -> None:
        other = ["1"] * 3 + ["4"] * 3 + ["1"] * 17
        readings = {"busy": self.read_of(self.BUSY), "round": self.read_of(other)}
        self.world(monkeypatch, readings, self.trip("round", 2300.0))
        answered, info = novice_walks.settle(self.trip("busy", 2000.0), self.ctx(), self.walker())
        assert answered["name"] == "busy"
        assert info["asked"] is True and info["taken"] is False
        # The answer says which test the way round failed (residual review B, R4).
        assert info["refused"] == "gain" and info["limited"] is None

    def test_a_way_round_whose_lts_4_can_be_walked_is_taken(self, monkeypatch) -> None:
        # The way round has its own 300 m of LTS 4 (a ridden sidewalk), which can be walked:
        # after the walks it rides none, where the search's figures made the two equal.
        other = ["1"] * 12 + ["4"] * 3 + ["1"] * 8
        readings = {"busy": self.read_of(self.BUSY), "round": self.read_of(other)}
        self.world(monkeypatch, readings, self.trip("round", 2300.0))
        step = 100 / (111_320 * math.cos(math.radians(38.95)))
        walkable = lambda a, b: a[0] > -77.0 + 11.5 * step  # noqa: E731
        answered, info = novice_walks.settle(
            self.trip("busy", 2000.0), self.ctx(), self.walker(walkable)
        )
        assert answered["name"] == "round" and info["taken"] is True

    def test_a_way_round_on_much_more_lts_3_or_past_the_ceiling_is_not_taken(
        self, monkeypatch
    ) -> None:
        lts3 = ["1"] * 9 + ["3"] * 4 + ["1"] * 10
        readings = {"busy": self.read_of(self.BUSY), "round": self.read_of(lts3)}
        self.world(monkeypatch, readings, self.trip("round", 2300.0))
        answered, _info = novice_walks.settle(self.trip("busy", 2000.0), self.ctx(), self.walker())
        assert answered["name"] == "busy"
        readings["round"] = self.read_of(self.ROUND)
        ctx = self.ctx()
        ctx.ceiling_m = 2200.0
        answered, _info = novice_walks.settle(self.trip("busy", 2000.0), ctx, self.walker())
        assert answered["name"] == "busy"

    @staticmethod
    def crossing(m: float, cost_ft: float):
        from test_refine import event

        return event(m, cost_ft)

    def novice_ctx(self):
        from core import presets

        ctx = self.ctx()
        ctx.exposure = presets.EXPOSURE_NOVICE
        return ctx

    def test_an_orange_junction_read_red_is_weighed_not_a_veto(self, monkeypatch) -> None:
        """R5 panel 2026-12-11, Novice finding 2: Columbia to Ellicott City kept 520 m of
        unwalked LTS 4 when one ordinary crossing more (orange, read red on Novice) vetoed
        the way round (`refused: "junctions"`)."""
        orange = self.crossing(1500.0, 2000.0)  # 610 m of quiet riding
        busy = self.read_of(self.BUSY)
        busy.shift = 1
        round_ = self.read_of(self.ROUND, events=[orange])
        round_.shift = 1
        assert round_.red_m > busy.red_m and refine.red_count(round_) == 0
        self.world(monkeypatch, {"busy": busy, "round": round_}, self.trip("round", 2300.0))
        answered, info = novice_walks.settle(
            self.trip("busy", 2000.0), self.novice_ctx(), self.walker()
        )
        # 300 m of LTS 4 off at Avoid's 16 over LTS 4's 8 is worth 600 m, and the stretch no
        # longer entered Avoid's entry charge (1,800 s at 0.5 s a quiet metre: 3,600 m), as the
        # search prices the same run (the r7 panel, Novice 2.2: by the metres alone this
        # 610 m crossing refused it, and Columbia Road's 662 m stayed ridden).
        assert novice_walks.junction_allowance_m(300.0, self.novice_ctx(), 1) == 4200.0
        assert answered["name"] == "round" and info["taken"] is True
        assert "refused_route" not in info

    def test_junction_cost_past_the_avoid_price_is_refused_with_its_figures(
        self, monkeypatch
    ) -> None:
        """A price, not a veto either way: seven ordinary crossings more (read red on Novice,
        4,267 m of quiet riding) are more than the 4,200 m the stretch is worth, and the
        answer carries what decided."""
        dear = [self.crossing(900.0 + 100 * k, 2000.0) for k in range(7)]
        busy = self.read_of(self.BUSY)
        busy.shift = 1
        round_ = self.read_of(self.ROUND, events=dear)
        round_.shift = 1
        assert refine.red_count(round_) == 0 and round_.red_m == pytest.approx(4267.2, abs=0.1)
        self.world(monkeypatch, {"busy": busy, "round": round_}, self.trip("round", 2300.0))
        answered, info = novice_walks.settle(
            self.trip("busy", 2000.0), self.novice_ctx(), self.walker()
        )
        assert answered["name"] == "busy" and info["refused"] == "junctions"
        assert info["refused_route"] == {
            "length_m": 2300.0,
            "unwalked_m": 0.0,
            "lts4_ridden_m": 0.0,
            "lts3_m": 0.0,
            "junction_m": 4267.2,
            "reds": 0,
            "junction_allowed_m": 4200.0,
            "junction_added_m": 4267.2,
            # A red junction's price here: 600 s of quiet riding at 2.2 over 0.5 a metre.
            "red_price_m": 2640.0,
        }
        assert info["route"]["unwalked_m"] == 300.0 and info["route"]["junction_m"] == 0.0

    def calm_ctx(self):
        """Novice's own red price: 25 minutes of quiet riding (`refine.RED_DETOUR_CALM_S`),
        7,500 m at the fixture's 0.5 cost seconds a quiet metre."""
        ctx = self.novice_ctx()
        ctx.red_detour_s = refine.red_detour_s_for(100)
        assert ctx.red_detour_s == refine.RED_DETOUR_CALM_S
        assert novice_walks.red_price_m(ctx) == pytest.approx(6600.0)
        return ctx

    # Two runs of LTS 4 with no sidewalk (300 m and 400 m, a calm 300 m between them).
    TWO_RUNS = ["1"] * 6 + ["4"] * 3 + ["1"] * 3 + ["4"] * 4 + ["1"] * 7

    def test_one_real_red_junction_added_is_a_price_not_a_veto(self, monkeypatch) -> None:
        """The r8 panel of 2026-12-11, Novice 2: Columbia to Ellicott City kept 662 m of
        unwalked LTS 4 in two stretches where the way round (0 m of LTS 4) added one real red
        junction: refused on the first line, before the allowance was read. Two stretches no
        longer entered at Avoid's charge (30 minutes each) are worth more than one red at its
        price (25 minutes)."""
        red = self.crossing(1500.0, 3300.0)
        busy = self.read_of(self.TWO_RUNS)
        busy.shift = 1
        round_ = self.read_of(self.ROUND, events=[red])
        round_.shift = 1
        assert refine.red_count(round_) == 1 and refine.red_count(busy) == 0
        self.world(monkeypatch, {"busy": busy, "round": round_}, self.trip("round", 2300.0))
        ctx = self.calm_ctx()
        answered, info = novice_walks.settle(self.trip("busy", 2300.0), ctx, self.walker())
        assert answered["name"] == "round" and info["taken"] is True
        taken = info["taken_route"]
        # 700 m at Avoid's 16 over 8, and two entries of 3,600 m: 8,600 m allowed. The red
        # counts for its price (6,600 m), its own 1,006 m of junction cost inside that.
        assert taken["junction_allowed_m"] == 8600.0
        assert taken["junction_added_m"] == 6600.0 and taken["red_price_m"] == 6600.0
        assert taken["reds"] == 1 and info["route"]["reds"] == 0

    def test_a_red_junction_whose_price_is_more_than_the_lts4_taken_off_is_refused(
        self, monkeypatch
    ) -> None:
        """A price either way: one stretch of 300 m (4,200 m allowed) does not buy a real red
        junction at 6,600 m, and the answer says what decided."""
        red = self.crossing(1500.0, 3300.0)
        busy = self.read_of(self.BUSY)
        busy.shift = 1
        round_ = self.read_of(self.ROUND, events=[red])
        round_.shift = 1
        self.world(monkeypatch, {"busy": busy, "round": round_}, self.trip("round", 2300.0))
        answered, info = novice_walks.settle(
            self.trip("busy", 2000.0), self.calm_ctx(), self.walker()
        )
        assert answered["name"] == "busy" and info["refused"] == "junctions"
        refused = info["refused_route"]
        assert refused["junction_added_m"] == 6600.0 and refused["junction_allowed_m"] == 4200.0

    def test_an_avoid_rated_junction_added_is_weighed_at_its_penalty(self) -> None:
        busy = self.read_of(self.BUSY)
        round_ = self.read_of(self.ROUND)
        round_.avoid_junction_m = 3600.0  # one pass: 1,800 s at 0.5 a quiet metre
        ctx = self.calm_ctx()
        assert novice_walks.junction_added_m(busy, round_, ctx) == 3600.0
        # One stretch of 300 m buys it (4,200 m); 100 m in no stretch fewer does not (200 m).
        assert novice_walks.junctions_worth(busy, round_, 300.0, ctx, 1)
        assert not novice_walks.junctions_worth(busy, round_, 100.0, ctx, 0)

    def test_a_way_round_refused_before_its_junctions_is_not_read_for_them(
        self, monkeypatch
    ) -> None:
        """Planning time (round 9): the first two tests need no junction, so a way round they
        refuse is read from its trace alone (Bowie to Jug Bay, r8: 84 km refused on `gain`)."""
        other = ["1"] * 3 + ["4"] * 3 + ["1"] * 17
        readings = {"busy": self.read_of(self.BUSY), "round": self.read_of(other)}
        full: list[str] = []

        def analyse(trip, ctx, deadline, with_events=True):
            if with_events:
                full.append(trip["name"])
                return readings[trip["name"]]
            return dataclasses.replace(readings[trip["name"]], events=None)

        self.world(monkeypatch, readings, self.trip("round", 2300.0))
        monkeypatch.setattr(refine, "analyse", analyse)
        answered, info = novice_walks.settle(self.trip("busy", 2000.0), self.ctx(), self.walker())
        assert answered["name"] == "busy" and info["refused"] == "gain"
        assert full == ["busy"]
        assert "junction_m" not in info["refused_route"]
        assert info["refused_route"]["lts4_ridden_m"] == 300.0
        # One that passes them is read in full, once.
        readings["round"] = self.read_of(self.ROUND)
        full.clear()
        answered, info = novice_walks.settle(self.trip("busy", 2000.0), self.ctx(), self.walker())
        assert answered["name"] == "round" and full == ["busy", "round"]

    def test_no_way_round_keeps_the_route(self, monkeypatch) -> None:
        self.world(
            monkeypatch,
            {"busy": self.read_of(self.BUSY)},
            routing.RouterRefused(400, 442, "no route"),
        )
        answered, info = novice_walks.settle(self.trip("busy", 2000.0), self.ctx(), self.walker())
        assert answered["name"] == "busy" and info["limited"] == "no_way_round"


class TestLaterPassesKeepLts4AsAvoid:
    """The r7 panel of 2026-12-11, Novice 2.1: Vienna to Tysons. The red pass, which runs
    after the novice round, took a way round two red junctions that rides 264 m of LTS 4.5
    with no sidewalk, where the route it replaced had its LTS 4 walked."""

    helper = TestTheUnwalkableRound()
    STEP = 100 / (111_320 * math.cos(math.radians(38.95)))
    # The route: 300 m of LTS 4 with a sidewalk (walked), and two red crossings.
    WALKED = ["1"] * 6 + ["4"] * 3 + ["1"] * 11
    # The way round: no red, and 300 m of LTS 4 further on with no sidewalk.
    UNWALKED = ["1"] * 12 + ["4"] * 3 + ["1"] * 5

    def pair(self):
        from test_refine import event

        whole = self.helper.read_of(self.WALKED, events=[event(300.0), event(400.0)])
        read = self.helper.read_of(self.UNWALKED)
        return read, whole, (self.helper.trip("round", 2000.0), self.helper.trip("kept", 2000.0))

    def ctx(self, novice=True, walkable_to=10.0):
        from test_refine import context

        from core import presets

        ctx = context(maxcalm=True)
        if novice:
            ctx.exposure = presets.EXPOSURE_NOVICE
        ctx.novice_walker = self.helper.walker(lambda a, b: a[0] < -77.0 + walkable_to * self.STEP)
        return ctx

    def test_the_red_pass_refuses_a_way_round_onto_unwalked_lts4(self) -> None:
        from core import red_crossings

        read, whole, trips = self.pair()
        ctx = self.ctx()
        assert novice_walks.adds_unwalked(read, trips[0], whole, trips[1], ctx)
        info: dict = {}
        assert not red_crossings.takes(read, whole, ctx, trips=trips, info=info)
        assert info == {"lts4_refused": 1}
        # The other tests took it: without the two routes the pass cannot read the walks.
        assert red_crossings.takes(read, whole, ctx)

    def test_a_way_round_whose_lts4_is_walked_too_is_taken(self) -> None:
        from core import red_crossings

        read, whole, trips = self.pair()
        ctx = self.ctx(walkable_to=30.0)
        assert not novice_walks.adds_unwalked(read, trips[0], whole, trips[1], ctx)
        assert red_crossings.takes(read, whole, ctx, trips=trips)

    def test_no_more_unwalked_than_the_route_kept_is_not_refused(self) -> None:
        """The route's own LTS 4 cannot be walked either: the way round adds none."""
        read, whole, trips = self.pair()
        ctx = self.ctx(walkable_to=0.0)
        assert not novice_walks.adds_unwalked(read, trips[0], whole, trips[1], ctx)

    def test_only_on_a_ride_that_prices_lts4_as_avoid(self) -> None:
        from core import red_crossings

        read, whole, trips = self.pair()
        ctx = self.ctx(novice=False)
        assert not novice_walks.adds_unwalked(read, trips[0], whole, trips[1], ctx)
        assert red_crossings.takes(read, whole, ctx, trips=trips)

    def test_with_no_walker_no_walk_is_assumed(self) -> None:
        read, whole, trips = self.pair()
        ctx = self.ctx()
        ctx.novice_walker = None
        assert not novice_walks.adds_unwalked(read, trips[0], whole, trips[1], ctx)
        calm = self.helper.read_of(["1"] * 20)
        assert novice_walks.adds_unwalked(read, trips[0], calm, trips[1], ctx)

    def test_the_whole_plan_is_not_asked_again_once_the_direct_route_is_kept(self) -> None:
        from core import red_crossings

        ctx = self.ctx()
        trip = self.helper.trip("kept", 2000.0)
        assert red_crossings.plain(trip, ctx, loop=False)
        ctx.novice_direct = True
        assert not red_crossings.plain(trip, ctx, loop=False)


class TestALongWayRoundIsReadAgainstTheDirectRoute:
    """The r7 panel of 2026-12-11, Novice 2.3: Sarasota Bayfront to Siesta Key answered 2.17
    times the direct route, 7.1 mi more to save about 220 m of LTS 3, to miss 52 m of LTS 4
    that this rider now walks. No cap: the direct route is taken only where its LTS 4 is all
    walked and the long route's saving does not pay for its miles."""

    helper = TestTheUnwalkableRound()
    STEP = TestLaterPassesKeepLts4AsAvoid.STEP
    # 2 km: 300 m of LTS 4 (600 to 900 m) and 400 m of LTS 3.
    DIRECT = ["1"] * 6 + ["4"] * 3 + ["1"] * 3 + ["3"] * 4 + ["1"] * 4

    def ctx(self):
        from test_refine import context

        from core import presets

        ctx = context(maxcalm=True)
        ctx.points = [[-77.0, 38.95], [-77.0 + 0.04, 38.95]]
        ctx.exposure = presets.EXPOSURE_NOVICE
        return ctx

    def weigh(self, monkeypatch, long_km=5.0, long_lts3=2, direct_lts3=4, sidewalk=True):
        direct = self.helper.read_of(
            ["1"] * 6 + ["4"] * 3 + ["1"] * 3 + ["3"] * direct_lts3 + ["1"] * (8 - direct_lts3)
        )
        direct.lts4_m, direct.lts3_m = 300.0, 100.0 * direct_lts3
        pieces = int(long_km * 10)
        long_ = self.helper.read_of(["3"] * long_lts3 + ["1"] * (pieces - long_lts3))
        long_.lts3_m = 100.0 * long_lts3
        self.helper.world(monkeypatch, {"long": long_, "direct": direct}, None)
        walker = self.helper.walker(lambda a, b: sidewalk)
        return novice_walks.direct_instead(
            self.helper.trip("long", long_km * 1000.0),
            self.helper.trip("direct", 2000.0),
            self.ctx(),
            walker,
        )

    def test_the_direct_route_is_taken_where_its_lts4_is_walked(self, monkeypatch) -> None:
        """3 km more to save 200 m of LTS 3 (600 m asked, at the top's 5 to 1): the direct
        route, its 300 m of LTS 4 walked. Read as ridden, that LTS 4 would have paid."""
        answered, info = self.weigh(monkeypatch)
        assert answered["name"] == "direct" and info["taken"] is True
        assert info["refused"] is None
        assert info["saved_m"] == 200.0 and info["charge_m"] == 600.0
        assert info["direct"]["unwalked_m"] == 0.0 and info["direct"]["lts3_m"] == 400.0
        assert info["route"]["length_m"] == 5000.0

    def test_lts4_that_cannot_be_walked_always_loses(self, monkeypatch) -> None:
        answered, info = self.weigh(monkeypatch, sidewalk=False)
        assert answered["name"] == "long" and info["refused"] == "unwalked"
        assert info["direct"]["unwalked_m"] == 300.0
        # At any length: no cap is put back.
        answered, info = self.weigh(monkeypatch, long_km=20.0, sidewalk=False)
        assert answered["name"] == "long" and info["refused"] == "unwalked"

    def test_a_long_route_that_saves_its_miles_worth_of_lts3_stays(self, monkeypatch) -> None:
        answered, info = self.weigh(monkeypatch, long_lts3=0, direct_lts3=8)
        assert answered["name"] == "long" and info["refused"] == "worth"
        assert info["saved_m"] == 800.0 and info["charge_m"] == 600.0

    def test_within_the_detour_warnings_line_nothing_is_read(self, monkeypatch) -> None:
        answered, info = self.weigh(monkeypatch, long_km=3.0)
        assert answered["name"] == "long" and info is None

    def test_a_real_red_junction_more_on_the_direct_route_keeps_the_long_one(
        self, monkeypatch
    ) -> None:
        from test_refine import event

        direct = self.helper.read_of(self.DIRECT, events=[event(1500.0, 3300.0)])
        long_ = self.helper.read_of(["1"] * 50)
        self.helper.world(monkeypatch, {"long": long_, "direct": direct}, None)
        answered, info = novice_walks.direct_instead(
            self.helper.trip("long", 5000.0),
            self.helper.trip("direct", 2000.0),
            self.ctx(),
            self.helper.walker(lambda a, b: True),
        )
        assert answered["name"] == "long" and info["refused"] == "junctions"


class TestAMiddleRouteIsReadWhereTheDirectOneIsRefused:
    """The r8 panel of 2026-12-11, Novice 3: Sarasota Bayfront to Siesta Key stayed 2.17 times
    the direct route, whose 1,634 m of LTS 4 has no sidewalk; the 7.33 mi route between the
    two, its one short LTS 4 run walkable, was never read."""

    helper = TestTheUnwalkableRound()
    STEP = TestLaterPassesKeepLts4AsAvoid.STEP
    # 2 km with 1 km of LTS 4 in one run: too long ever to be walked (MAX_M).
    DIRECT = ["1"] * 5 + ["4"] * 10 + ["1"] * 5
    # 2.5 km: 300 m of LTS 4 (600 to 900 m, a sidewalk beside it) and 400 m of LTS 3.
    MIDDLE = ["1"] * 6 + ["4"] * 3 + ["1"] * 3 + ["3"] * 4 + ["1"] * 9

    ctx = TestALongWayRoundIsReadAgainstTheDirectRoute.ctx

    def weigh(self, monkeypatch, middle_tiers=None, sidewalk=True, events=None):
        direct = self.helper.read_of(self.DIRECT)
        middle = self.helper.read_of(middle_tiers or self.MIDDLE, events=events)
        middle.lts4_m, middle.lts3_m = 300.0, 400.0
        long_ = self.helper.read_of(["3"] * 2 + ["1"] * 48)
        long_.lts3_m = 200.0
        readings = {"long": long_, "direct": direct, "middle": middle}
        self.full: list[str] = []
        self.walks_asked = 0

        def analyse(trip, ctx, deadline, with_events=True):
            if with_events:
                self.full.append(trip["name"])
                return readings[trip["name"]]
            return dataclasses.replace(readings[trip["name"]], events=None)

        monkeypatch.setattr(refine, "analyse", analyse)
        made = self.helper.walker(lambda a, b: sidewalk)

        def walker():
            walk, roadside = made()

            def counted(a, b):
                self.walks_asked += 1
                return walk(a, b)

            return counted, roadside

        self.middle_asked = 0

        def between():
            self.middle_asked += 1
            return self.helper.trip("middle", 2500.0), 66

        return novice_walks.direct_instead(
            self.helper.trip("long", 5000.0),
            self.helper.trip("direct", 2000.0),
            self.ctx(),
            walker,
            between,
        )

    def test_the_middle_route_is_taken_where_its_lts4_is_walked(self, monkeypatch) -> None:
        answered, info = self.weigh(monkeypatch)
        assert answered["name"] == "middle"
        assert info["taken"] is True and info["taken_route"] == "middle"
        # The direct route's verdict stays on the answer beside the middle one's.
        assert info["refused"] == "unwalked"
        said = info["middle"]
        assert said["at"] == 66 and said["refused"] is None
        assert said["length_m"] == 2500.0 and said["unwalked_m"] == 0.0
        # 2.5 km more to save 200 m of LTS 3: not worth its miles.
        assert said["saved_m"] == 200.0 and said["charge_m"] == 500.0

    def test_a_direct_route_no_walk_could_cover_is_refused_from_its_trace(
        self, monkeypatch
    ) -> None:
        """Planning time (round 9): 1 km of LTS 4 in one run is past what is ever walked, so
        the direct route's junctions are not read and no walk is asked for it."""
        self.weigh(monkeypatch, sidewalk=False)
        assert "direct" not in self.full
        answered, info = self.weigh(monkeypatch, middle_tiers=self.DIRECT)
        assert answered["name"] == "long" and self.walks_asked == 0
        assert info["direct"] == {
            "length_m": 2000.0,
            "unwalked_m": 1000.0,
            "lts4_ridden_m": 1000.0,
            "lts3_m": 0,
            "walks_asked": False,
        }
        assert info["middle"]["refused"] == "unwalked" and info["taken"] is False

    def test_a_middle_route_with_lts4_that_cannot_be_walked_loses(self, monkeypatch) -> None:
        answered, info = self.weigh(monkeypatch, sidewalk=False)
        assert answered["name"] == "long" and info["taken"] is False
        assert info["middle"]["refused"] == "unwalked" and info["middle"]["unwalked_m"] == 300.0

    def test_a_long_route_worth_its_miles_over_the_middle_one_stays(self, monkeypatch) -> None:
        # 2.5 km with 1,200 m of LTS 3: the long route saves all of it for 500 m asked.
        busy = ["1"] * 6 + ["4"] * 3 + ["1"] * 3 + ["3"] * 12 + ["1"]
        middle = self.helper.read_of(busy)
        middle.lts4_m, middle.lts3_m = 300.0, 1200.0
        long_ = self.helper.read_of(["1"] * 50)
        readings = {"long": long_, "direct": self.helper.read_of(self.DIRECT), "middle": middle}
        monkeypatch.setattr(
            refine, "analyse", lambda trip, ctx, deadline, with_events=True: readings[trip["name"]]
        )
        answered, info = novice_walks.direct_instead(
            self.helper.trip("long", 5000.0),
            self.helper.trip("direct", 2000.0),
            self.ctx(),
            self.helper.walker(lambda a, b: True),
            lambda: (self.helper.trip("middle", 2500.0), 40),
        )
        assert answered["name"] == "long" and info["middle"]["refused"] == "worth"
        assert info["middle"]["saved_m"] == 1200.0 and info["middle"]["charge_m"] == 500.0

    def test_no_middle_route_is_asked_where_the_direct_one_is_taken(self, monkeypatch) -> None:
        readings = {
            "long": self.helper.read_of(["3"] * 2 + ["1"] * 48),
            "direct": self.helper.read_of(self.MIDDLE[:20]),
        }
        readings["long"].lts3_m = 200.0
        readings["direct"].lts4_m, readings["direct"].lts3_m = 300.0, 400.0
        monkeypatch.setattr(
            refine, "analyse", lambda trip, ctx, deadline, with_events=True: readings[trip["name"]]
        )

        def never():
            raise AssertionError("no middle route is asked for")

        answered, info = novice_walks.direct_instead(
            self.helper.trip("long", 5000.0),
            self.helper.trip("direct", 2000.0),
            self.ctx(),
            self.helper.walker(lambda a, b: True),
            never,
        )
        assert answered["name"] == "direct" and info["taken_route"] == "direct"
        assert "middle" not in info

    def test_a_middle_route_that_is_the_direct_one_again_is_not_read(self, monkeypatch) -> None:
        readings = {
            "long": self.helper.read_of(["1"] * 50),
            "direct": self.helper.read_of(self.DIRECT),
        }
        monkeypatch.setattr(
            refine, "analyse", lambda trip, ctx, deadline, with_events=True: readings[trip["name"]]
        )
        direct = self.helper.trip("direct", 2000.0)
        answered, info = novice_walks.direct_instead(
            self.helper.trip("long", 5000.0),
            direct,
            self.ctx(),
            self.helper.walker(),
            lambda: (dict(direct), 0),
        )
        # Not read, and the answer says why (round 10: no silent return).
        assert answered["name"] == "long"
        assert info["middle"] == {"at": 0, "limited": None, "why": "same_route"}
        # And with none found (no time, or no rung fits) the plan's route stays.
        answered, info = novice_walks.direct_instead(
            self.helper.trip("long", 5000.0), direct, self.ctx(), self.helper.walker(), lambda: None
        )
        assert answered["name"] == "long" and "middle" not in info


def a_walk(from_m=1609, to_m=1909, road="Redland Road", distance_m=320.0, duration_s=240.0):
    return {
        "from_m": from_m,
        "to_m": to_m,
        "road": road,
        "ride_m": float(to_m - from_m),
        "geometry": {"type": "LineString", "coordinates": [[0, 0], [1, 1]]},
        "distance_m": distance_m,
        "duration_s": duration_s,
        "pieces": [3],
    }


class TestWords:
    def test_the_directions_line(self) -> None:
        assert novice_walks.line(a_walk()) == (
            "At 1.0 mi (1.6 km): walk your bike on the sidewalk along Redland Road for"
            " 0.2 mi (320 m), about 4 min. The road is too busy to ride."
        )

    def test_a_short_walk_in_feet_and_an_unnamed_road(self) -> None:
        text = novice_walks.line(a_walk(road=None, distance_m=120.0, duration_s=20))
        assert "along the busy road for 390 ft (120 m), about 1 min." in text

    def test_the_walk_is_a_walk_entry_in_route_order(self) -> None:
        description = [
            {"kind": "stretch", "from_m": 0, "text": "a"},
            {"kind": "stretch", "from_m": 1609, "text": "b"},
            {"kind": "stretch", "from_m": 2500, "text": "c"},
        ]
        out = novice_walks.with_entries(description, [a_walk()])
        assert [e["kind"] for e in out] == ["stretch", "walk", "stretch", "stretch"]
        walk = out[1]
        assert (walk["from_m"], walk["to_m"], walk["street"]) == (1609, 1909, "Redland Road")
        assert walk["text"].startswith("At 1.0 mi (1.6 km): walk your bike on the sidewalk")
        assert novice_walks.with_entries(None, [a_walk()]) is None
        assert novice_walks.with_entries(description, []) is description

    def test_the_walk_replaces_the_rides_time(self) -> None:
        # A 300 m stretch ridden at 5 m/s (60 s) walked in 240 s: 180 s more.
        change = novice_walks.time_change_s([a_walk()], 10_000.0, 2_000.0)
        assert change == pytest.approx(180.0)

    def test_the_answers_walk_has_no_piece_indices(self) -> None:
        (out,) = novice_walks.public([a_walk()])
        assert "pieces" not in out
        assert out["text"] == novice_walks.line(a_walk())


class TestNoviceNote:
    def test_walked_metres_are_not_ridden(self) -> None:
        note = routing.novice_note({"1": 3000.0, "4": 300.0}, {}, None, 300.0, [{"a": 1}])
        assert note["busy_m"] == 0.0
        assert note["walked_m"] == 300.0
        assert note["walks"] == [{"a": 1}]
        assert note["transit"] is False

    def test_a_route_with_nothing_walked_says_so(self) -> None:
        note = routing.novice_note({"1": 3000.0, "4": 300.0}, {}, None)
        assert (note["busy_m"], note["walked_m"], note["walks"]) == (300.0, 0.0, [])
        assert note["transit"] is True


class TestRouterCalls:
    def test_the_walk_prefers_sidewalks_only_when_asked(self, monkeypatch) -> None:
        payloads = []

        def fake_call(variant, action, payload, _deadline):
            payloads.append(payload)
            shape = [(p["lon"], p["lat"]) for p in payload["locations"]]
            summary = {"length": 0.3, "time": 225.0}
            return {"trip": {"legs": [{"shape": encode_polyline6(shape), "summary": summary}]}}

        monkeypatch.setattr(routing, "_call", fake_call)
        routing.walk_leg(LINE[0], LINE[1], deadline())
        routing.walk_leg(LINE[0], LINE[1], deadline(), prefer_walkways=True)
        plain, preferring = (p["costing_options"]["pedestrian"] for p in payloads)
        assert "sidewalk_factor" not in plain
        assert preferring["sidewalk_factor"] == routing.WALKWAY_PREFERENCE
        assert preferring["walkway_factor"] == routing.WALKWAY_PREFERENCE
        # Beside a bike, never up a flight of steps where a step-free way is near.
        assert plain["step_penalty"] == preferring["step_penalty"] == walk_turns.STEP_FREE_PENALTY_S

    def test_the_roadside_metres_count_main_roads_without_a_sidewalk(self, monkeypatch) -> None:
        edges = [
            {"use": "road", "road_class": "secondary", "sidewalk": "none", "length": 0.02},
            {"use": "pedestrian_crossing", "road_class": "service_other", "length": 0.01},
            {"use": "footway", "road_class": "service_other", "length": 0.3},
            {"use": "road", "road_class": "primary", "sidewalk": "both", "length": 0.1},
            {"use": "road", "road_class": "residential", "length": 0.1},
            {"use": "road", "road_class": "tertiary", "length": 0.03},
        ]
        monkeypatch.setattr(routing, "_call", lambda *args: {"edges": edges})
        assert routing.walk_roadside_m(LINE, deadline()) == 50.0

    def test_a_refused_trace_is_none(self, monkeypatch) -> None:
        def refuse(*args):
            raise routing.RouterUnavailable("down")

        monkeypatch.setattr(routing, "_call", refuse)
        assert routing.walk_roadside_m(LINE, deadline()) is None

    def test_a_refused_edge_walk_is_read_by_a_close_map_snap(self, monkeypatch) -> None:
        # Audit round 3, R6: as trace_leg, where the edge walk is refused the walk is read by
        # map snap, held to 10 m and to the walk check's own deadline, not a fresh one.
        edges = [{"use": "road", "road_class": "secondary", "sidewalk": "none", "length": 0.04}]
        asked = []

        def fake_call(variant, action, payload, call_deadline):
            asked.append((payload["shape_match"], payload.get("trace_options"), call_deadline))
            if payload["shape_match"] == "edge_walk":
                raise routing.RouterRefused(400, 443, "no edge walk")
            return {"edges": edges}

        monkeypatch.setattr(routing, "_call", fake_call)
        walk_deadline = deadline()
        assert routing.walk_roadside_m(LINE, walk_deadline) == 40.0
        assert [(match, options) for match, options, _ in asked] == [
            ("edge_walk", None),
            ("map_snap", {"search_radius": 10}),
        ]
        assert all(d.at == walk_deadline.at for _, _, d in asked)
        assert all(d.per_call_s <= routing.WALK_IN_CALL_S for _, _, d in asked)

    def test_both_refused_is_none(self, monkeypatch) -> None:
        calls = []

        def refuse(variant, action, payload, _deadline):
            calls.append(payload["shape_match"])
            raise routing.RouterRefused(400, 443, "no match")

        monkeypatch.setattr(routing, "_call", refuse)
        assert routing.walk_roadside_m(LINE, deadline()) is None
        assert calls == ["edge_walk", "map_snap"]

    def test_an_edge_walk_that_answers_asks_no_more(self, monkeypatch) -> None:
        calls = []

        def answer(variant, action, payload, _deadline):
            calls.append(payload["shape_match"])
            return {"edges": []}

        monkeypatch.setattr(routing, "_call", answer)
        assert routing.walk_roadside_m(LINE, deadline()) is None
        assert calls == ["edge_walk"]


# On real tiles (as tests/test_tile_build_access.py builds them): an LTS 4 road with its
# sidewalk mapped as a way of its own, one with none, and one tagged sidewalk=both.
LAT0, LON0 = 38.95, -77.0
ROAD = {
    "highway": "secondary",
    "maxspeed": "45 mph",
    "lanes": "4",
    "rm:stress_tier": "4",
    "name": "Busy Road",
}
KINDS = ("separate", "none", "tagged")


def _at(east: float, north: float) -> tuple[float, float]:
    return LON0 + east / (111_320 * math.cos(math.radians(LAT0))), LAT0 + north / 110_570


def _osm() -> str:
    nodes: dict[int, tuple[float, float]] = {}
    ways: list[tuple[int, list[int], dict]] = []

    def node(east, north):
        nodes[len(nodes) + 10] = _at(east, north)
        return len(nodes) + 9

    def way(refs, tags):
        ways.append((len(ways) + 10, refs, tags))

    for row, kind in enumerate(KINDS):
        north = row * 600.0
        xs = range(0, 501, 100)
        road = [node(x, north) for x in xs]
        way(road, {**ROAD, **({"sidewalk": "both"} if kind == "tagged" else {})})
        if kind == "separate":
            side = [node(x, north + 8) for x in xs]
            way(side, {"highway": "footway", "footway": "sidewalk"})
            way([road[0], side[0]], {"highway": "footway", "footway": "crossing"})
            way([side[-1], road[-1]], {"highway": "footway", "footway": "crossing"})
    lines = ['<?xml version="1.0" encoding="UTF-8"?>', '<osm version="0.6" generator="t">']
    for n, (lon, lat) in sorted(nodes.items()):
        lines.append(f'<node id="{n}" version="1" lat="{lat:.7f}" lon="{lon:.7f}"/>')
    for w, refs, tags in ways:
        lines.append(f'<way id="{w}" version="1">')
        lines += [f'<nd ref="{r}"/>' for r in refs]
        lines += [f"<tag k={quoteattr(k)} v={quoteattr(str(v))}/>" for k, v in tags.items()]
        lines.append("</way>")
    lines.append("</osm>")
    return "\n".join(lines) + "\n"


def test_on_real_tiles_only_a_road_with_a_sidewalk_is_walked(tmp_path, monkeypatch) -> None:
    missing = tiles_test.missing_binaries()
    if missing:
        tiles_test._skip_or_fail(missing)
    lua = tiles_test.REPO / "lua"
    (tmp_path / "tiles").mkdir()
    (tmp_path / "f.osm").write_text(_osm())
    port = tiles_test._free_port()
    config = tiles_test._config(tmp_path, lua, port)
    env = {**tiles_test.os.environ, "ROUTEMAKER_LUA_DIR": str(lua)}
    pbf = str(tmp_path / "f.osm.pbf")
    subprocess.run(["osmium", "cat", "-O", str(tmp_path / "f.osm"), "-o", pbf], check=True)
    built = subprocess.run(
        ["valhalla_build_tiles", "-c", str(config), pbf],
        capture_output=True,
        text=True,
        env=env,
        timeout=tiles_test.BUILD_TIMEOUT_S,
    )
    assert built.returncode == 0, built.stderr[-2000:]
    service = subprocess.Popen(
        ["valhalla_service", str(config), "1"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        env=env,
    )
    try:
        for _ in range(150):
            try:
                tiles_test._post(port, "status", {})
                break
            except OSError:
                time.sleep(0.2)
        monkeypatch.setattr(
            routing,
            "_call",
            lambda _v, action, payload, _d: tiles_test._post(port, action, payload),
        )
        walked = {}
        for row, kind in enumerate(KINDS):
            line = [list(_at(0, row * 600.0)), list(_at(500, row * 600.0))]
            stretch = {"from_m": 20.0, "to_m": 480.0, "road": "Busy Road", "pieces": [0]}
            found = novice_walks.walks(
                [stretch],
                line,
                500.0,
                500.0,
                lambda a, b: routing.walk_leg(a, b, deadline(), prefer_walkways=True),
                lambda shape: routing.walk_roadside_m(shape, deadline()),
            )
            walked[kind] = bool(found)
            if kind == "separate" and found:
                # On the sidewalk, 8 m north of the road, not on the road itself.
                north = max(lat for _lon, lat in found[0]["geometry"]["coordinates"])
                assert north > line[0][1] + 5 / 110_570
        assert walked == {"separate": True, "none": False, "tagged": True}
    finally:
        service.kill()
