"""A long leg's trace asked in windows (`core.routing.trace_leg`, `routemaker.trace_windows`):
one bad spot costs its own window alone, and the windows put together are the trace the whole
walk gives."""

from __future__ import annotations

import math

import pytest
from test_route_api import encode_polyline6

from core import routing
from routemaker import trace_junctions, trace_windows
from routemaker.geo import haversine_lonlat

SPOT = (-76.0, 39.0)


def a_line(km: float, step_km: float = 1.0) -> list[tuple[float, float]]:
    """A bending line `km` long, a vertex about every `step_km`."""
    line = [SPOT]
    for k in range(round(km / step_km)):
        bend = 0.6 * math.sin(k / 7)
        x, y = line[-1]
        line.append(
            (
                round(x + step_km * math.cos(bend) / 86.4, 6),
                round(y + step_km * math.sin(bend) / 111.2, 6),
            )
        )
    return line


class Road:
    """A router whose graph is one road along `line`, an edge every `per` vertices: a walk of
    any part of it, its first and last edges cut where the part begins and ends, as the
    router's are. `refuses(match, line asked)` says which asks it refuses."""

    def __init__(self, monkeypatch, line, per=3, refuses=lambda match, line: False) -> None:
        self.line, self.per, self.refuses = line, per, refuses
        self.asked: list[tuple[str, dict | None, list]] = []
        self.deadlines: list = []
        monkeypatch.setattr(routing, "_call", self.call)

    def place(self, point) -> float:
        """Where `point` is on the line, in vertices."""
        for k, (a, b) in enumerate(zip(self.line, self.line[1:], strict=False)):
            if a[0] <= point[0] <= b[0]:
                return k + (point[0] - a[0]) / (b[0] - a[0])
        raise AssertionError(f"{point} is not on the road")

    def call(self, variant, endpoint, payload, deadline) -> dict:
        assert endpoint == "trace_attributes"
        line = routing.decode_polyline6(payload["encoded_polyline"])
        match = payload["shape_match"]
        self.asked.append((match, payload.get("trace_options"), line))
        self.deadlines.append(deadline)
        if self.refuses(match, line):
            raise routing.RouterRefused(400, 443, "no match")
        first, end = self.place(line[0]), self.place(line[-1])
        edges = []
        begin = 0
        for k in range(1, len(line)):
            at = self.place(line[k])
            number = math.ceil(at / self.per - 1e-9) - 1
            if k < len(line) - 1 and abs(at / self.per - round(at / self.per)) > 1e-9:
                continue
            stretch = line[begin : k + 1]
            edge = {
                "id": 1000 + number,
                "way_id": 10 + number // 4,
                "begin_shape_index": begin,
                "end_shape_index": k,
                "length": sum(
                    haversine_lonlat(a, b) for a, b in zip(stretch, stretch[1:], strict=False)
                )
                / 1000.0,
                "begin_heading": number % 360,
                "end_heading": (number + 30) % 360,
            }
            if first > number * self.per:
                edge["source_percent_along"] = 0.5
            if k < len(line) - 1:
                # Nothing of the other roads at the node a trace ends on.
                edge["end_node"] = {"intersecting_edges": [{"use": "road", "begin_heading": 7}]}
            edges.append(edge)
            begin = k
        assert end > first
        return {"units": "kilometers", "shape": payload["encoded_polyline"], "edges": edges}


def deadline() -> routing.Deadline:
    return routing.Deadline(routing.clock() + 60.0, 30.0)


def traced(line) -> dict | None:
    return routing.trace_leg("standard", {}, encode_polyline6(line), deadline())


def length(line) -> float:
    return sum(haversine_lonlat(a, b) for a, b in zip(line, line[1:], strict=False))


def near(point):
    """Refuses any ask whose line passes `point`."""
    return lambda match, line: line[0][0] < point[0] < line[-1][0]


class TestWhereALineIsCut:
    def test_the_windows_are_the_line_end_to_end_about_fifty_miles_each(self) -> None:
        line = a_line(700)
        parts = trace_windows.windows(line)
        assert len(parts) == 9
        for part, after in zip(parts, parts[1:], strict=False):
            assert part[-1] == after[0]
            assert part[-1] not in line
        kept = parts[0][:-1] + [p for part in parts[1:-1] for p in part[1:-1]] + parts[-1][1:]
        assert kept == line
        for part in parts:
            assert routing._line_length_m(part) == pytest.approx(700_000 / 9, abs=2_500)

    def test_no_window_is_short(self) -> None:
        """The last one too: the line is cut in even shares, never WINDOW_M at a time. A very short
        trace may crash the router."""
        for km in (201, 239, 241, 319.9, 320.1, 1000.1):
            assert min(length(one) for one in trace_windows.windows(a_line(km))) > 60_000

    def test_a_cut_is_in_the_middle_of_the_longest_stretch_near(self) -> None:
        # Vertices every 10 m but for one straight 400 m, half way along.
        degree = 1000 / 86.4e3 / 100
        xs = [k * degree for k in range(8000)]
        line = [(x if k < 4000 else x + 0.0046, 39.0) for k, x in enumerate(xs)]
        total = routing._line_length_m(line)
        with pytest.MonkeyPatch.context() as patch:
            patch.setattr(trace_windows, "WINDOW_M", total / 2)
            first, _second = trace_windows.windows(line)
        assert len(first) == 4001
        assert first[-1][0] == pytest.approx((line[3999][0] + line[4000][0]) / 2, abs=2e-4)

    def test_one_stretch_longer_than_a_window_is_cut_in_it(self) -> None:
        ferry = [(-76.0, 39.0), (-72.0, 39.0)]  # about 346 km, one segment
        parts = trace_windows.windows(ferry)
        assert len(parts) == 4 and all(len(part) == 2 for part in parts)
        assert [p[0][0] for p in parts] == pytest.approx([-76.0, -75.0, -74.0, -73.0], abs=1e-3)


class TestALongLeg:
    def test_the_windows_give_the_whole_walks_trace(self, monkeypatch) -> None:
        """Every edge once, whole, with its headings and its node, on the same line."""
        line = a_line(300)
        road = Road(monkeypatch, line)
        whole = road.call(
            "",
            "trace_attributes",
            {"encoded_polyline": encode_polyline6(line), "shape_match": ""},
            0,
        )
        road.asked.clear()
        got = traced(line)
        assert [match for match, _options, _line in road.asked] == ["edge_walk"] * 4
        assert all(routing._line_length_m(part) < 90_000 for _m, _o, part in road.asked)
        assert got["shape"] == whole["shape"] and len(got["edges"]) == 100
        for edge, true in zip(got["edges"], whole["edges"], strict=True):
            assert edge.pop("length") == pytest.approx(true.pop("length"), abs=1e-3)
            assert edge == true
        assert "unrated_m" not in got
        # The junctions read from it too, those nearest the cuts with the rest.
        assert len(trace_junctions.junctions_of_trace(got, [])) == 99

    def test_only_a_refused_window_is_asked_again_by_the_close_snap(self, monkeypatch) -> None:
        line = a_line(300)
        bad = near(line[100])
        road = Road(monkeypatch, line, refuses=lambda m, part: m == "edge_walk" and bad(m, part))
        got = traced(line)
        assert [match for match, _options, _line in road.asked] == [
            "edge_walk",
            "edge_walk",
            "map_snap",
            "edge_walk",
            "edge_walk",
        ]
        assert road.asked[2][1]["search_radius"] == 10
        assert [edge["id"] for edge in got["edges"]] == list(range(1000, 1100))

    def test_a_spot_no_match_takes_leaves_its_window_alone_unrated(self, monkeypatch) -> None:
        line = a_line(300)
        road = Road(monkeypatch, line, refuses=near(line[100]))
        got = traced(line)
        (gap,) = [edge for edge in got["edges"] if edge["way_id"] == 0]
        assert got["unrated_m"] == pytest.approx(75_000, rel=0.05)
        assert gap["length"] == pytest.approx(got["unrated_m"] / 1000)
        pieces = routing.pieces_of_trace(got)
        assert sum(p.metres for p in pieces) == pytest.approx(routing._line_length_m(line), abs=1)
        # Never the plain snap, in a window either.
        assert {o["search_radius"] for m, o, _line in road.asked if m == "map_snap"} == {10}
        # The edges' places in the shape run on across the gap.
        for edge, after in zip(got["edges"], got["edges"][1:], strict=False):
            assert after["begin_shape_index"] == edge["end_shape_index"]

    def test_a_long_leg_with_an_unrated_stretch_is_not_weighed(self, monkeypatch) -> None:
        """Only the answer reads such a trace: a route weighed by it would look calmer."""
        line = a_line(300)
        Road(monkeypatch, line, refuses=near(line[100]))
        shape, traces = encode_polyline6(line), {}
        assert routing._trace("standard", {}, shape, deadline(), traces) is None
        kept = routing._trace("standard", {}, shape, deadline(), traces, partial=True)
        assert kept["unrated_m"] > 0 and len(traces) == 1

    def test_all_refused_is_no_trace(self, monkeypatch) -> None:
        Road(monkeypatch, a_line(300), refuses=lambda match, line: True)
        assert traced(a_line(300)) is None

    def test_a_leg_past_500_km_is_traced(self, monkeypatch) -> None:
        line = a_line(900)
        road = Road(monkeypatch, line)
        assert len(traced(line)["edges"]) == 300
        assert max(routing._line_length_m(part) for _m, _o, part in road.asked) < 200_000

    def test_a_snap_onto_another_way_at_a_cut_is_not_joined_to_the_walk(self) -> None:
        def trace(points, number):
            edge = {"id": number, "begin_shape_index": 0, "end_shape_index": 1, "length": 1.0}
            return {"shape": encode_polyline6(points), "edges": [edge]}

        a, b = [(-76.0, 39.0), (-75.99, 39.0)], [(-75.99, 39.0001), (-75.98, 39.0001)]
        shape, got = trace_windows.joined([(a, trace(a, 1)), (b, trace(b, 2))])
        assert shape == [*a, *b]
        assert [(e["id"], e["begin_shape_index"], e["end_shape_index"]) for e in got["edges"]] == [
            (1, 0, 1),
            (2, 2, 3),
        ]


class TestTheLimitsKept:
    def test_a_shorter_leg_is_asked_whole_as_before(self, monkeypatch) -> None:
        line = a_line(190)
        road = Road(monkeypatch, line, refuses=lambda match, part: True)
        assert traced(line) is None
        assert [match for match, _o, _line in road.asked] == ["edge_walk", "map_snap", "map_snap"]
        assert all(part == line for _m, _o, part in road.asked)
        assert "search_radius" not in road.asked[2][1]

    def test_the_budget_ends_it_between_windows(self, monkeypatch) -> None:
        line = a_line(300)
        now = [1000.0]
        calls = []
        monkeypatch.setattr(routing, "clock", lambda: now[0])

        def transport(url, payload, timeout):
            calls.append(timeout)
            now[0] += 6.0
            raise routing.RouterRefused(400, 443, "no match")

        monkeypatch.setattr(routing, "_transport", transport)
        ends = routing.Deadline(1010.0, 30.0)
        with pytest.raises(routing.DeadlineExceeded):
            routing.trace_leg("standard", {}, encode_polyline6(line), ends)
        assert calls == [10.0, 4.0]

    def test_a_cancelled_plan_asks_for_no_more_windows(self, monkeypatch) -> None:
        line = a_line(300)
        calls = []

        def transport(url, payload, timeout):
            calls.append(url)
            watch.cancelled = True
            raise routing.RouterRefused(400, 443, "no match")

        monkeypatch.setattr(routing, "_transport", transport)
        watch = routing._StopWatch(None)
        token = routing._cancel_watch.set(watch)
        try:
            with pytest.raises(routing.PlanCancelled):
                traced(line)
        finally:
            routing._cancel_watch.reset(token)
        assert len(calls) == 1
