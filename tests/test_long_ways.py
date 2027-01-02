"""Very long trips' whole ways (`core.long_ways`, `routing.whole_way`) and the clock a waiting
search stops (`routing.pausable`). The router is the fake of tests/test_route_api.py."""

from __future__ import annotations

import dataclasses
import io
import json
import threading
import time

import pytest
from django.core.management import call_command
from django.db import connection
from django.test.utils import CaptureQueriesContext
from test_ferries import by_boat, by_land
from test_route_api import (
    FakeRouter,
    encode_polyline6,
    router,  # noqa: F401, F811 - a fixture, used by name
)

from core import ferries, geocode, legsplit, long_ways, router_memo, routing, workzones
from core.long_ways import MI, Cut, Found, NightRefused, Way
from routemaker.geo import haversine_lonlat as metres_between

db = pytest.mark.django_db(transaction=True)
DIALS = routing.Dials()
# About 134 straight miles.
START, END = (-77.0, 39.0), (-74.5, 39.0)
COSTING = {"bicycle": {"cycling_speed": 18.0}}


def straight(a, b, step=0.01) -> list:
    count = max(1, round(max(abs(b[0] - a[0]), abs(b[1] - a[1])) / step))
    return [
        (round(a[0] + (b[0] - a[0]) * i / count, 6), round(a[1] + (b[1] - a[1]) * i / count, 6))
        for i in range(count + 1)
    ]


def by(*places) -> list:
    """A line through `places`, a vertex about every kilometre."""
    line = [places[0]]
    for a, b in zip(places, places[1:], strict=False):
        line += straight(a, b)[1:]
    return line


def metres(line) -> float:
    return sum(metres_between(a, b) for a, b in zip(line, line[1:], strict=False))


def answer(line) -> dict:
    km = metres(line) / 1000
    leg = {
        "shape": encode_polyline6(line),
        "summary": {"length": km, "time": 200.0 * km, "cost": 200.0 * km},
        "elevation": [10.0] * (int(km * 1000 / 30) + 2),
        "elevation_interval": 30,
        "maneuvers": [],
    }
    return {"trip": {"legs": [leg], "summary": leg["summary"], "units": "kilometers"}}


def way(line, **fields) -> Way:
    return Way(
        **{
            "key": "own",
            "line": encode_polyline6(line),
            "distance_m": metres(line),
            "climb_m": 0.0,
            "stress_m": {},
            "ferries": 0,
            "ferry_m": 0.0,
            "total_m": metres(line),
            "busy": [],
            "boats": [],
            **fields,
        }
    )


def found(key, total, roads, line=None, trails=None, towns=()) -> Found:
    one = way(line or [START, END], key=key, total_m=total, towns=list(towns))
    return Found(one, (1.0,), 1.0, roads, trails or {})


@pytest.fixture
def no_closures(monkeypatch):
    monkeypatch.setattr(workzones, "snapshot", lambda now=None: workzones.Snapshot())


class TestWholeWay:
    def test_one_search_with_no_alternates_and_coarse_heights(self, router) -> None:  # noqa: F811
        fake = router(FakeRouter({"route": answer([START, END])}))
        ring = [[-76.0, 38.9], [-76.0, 39.1], [-75.9, 39.1], [-76.0, 38.9]]
        got = routing.whole_way([START, (-76, 39.2), END], COSTING, walls=[ring])
        assert got.trip == answer([START, END])["trip"]
        assert len(got.searches) == 1 and fake.endpoints() == ["route"]
        url, sent = fake.calls[0]
        assert "standard" in url
        assert "alternates" not in sent
        assert sent["elevation_interval"] == 30
        assert sent["date_time"]["type"] == 3
        assert sent["exclude_polygons"] == [ring]
        assert [one["type"] for one in sent["locations"]] == [
            "break",
            routing.VIA_LOCATION_TYPE,
            "break",
        ]

    @pytest.mark.parametrize(
        ("error", "raised"),
        [
            (routing.RouterTimedOut("slow"), routing.RouterUnavailable),
            (routing.RouterUnavailable("gone"), routing.RouterUnavailable),
            (routing.RouterRefused(400, 442, "no path"), routing.NoRoute),
            (routing.RouterRefused(400, 154, "too far"), routing.TooLong),
        ],
    )
    def test_a_search_that_fails_is_not_asked_again(self, router, error, raised) -> None:  # noqa: F811
        fake = router(FakeRouter({"route": error}))
        with pytest.raises(raised):
            routing.whole_way([START, END], COSTING)
        assert len(fake.calls) == 1

    def test_its_time_is_the_long_searches_own(self, monkeypatch) -> None:
        seen = []

        def transport(url, payload, timeout):
            seen.append(timeout)
            return answer([START, END])

        monkeypatch.setattr(routing, "_transport", transport)
        routing.whole_way([START, END], COSTING)
        assert seen == [routing.WHOLE_WAY_TIMEOUT_S]

    def test_nothing_is_kept_in_the_memo(self, router, monkeypatch) -> None:  # noqa: F811
        router(FakeRouter({"route": answer([START, END])}))
        put = []
        monkeypatch.setattr(router_memo, "put_many", lambda answers, took=0.0: put.append(answers))
        token = router_memo._stamps.set({"standard": "a build"})
        try:
            routing.whole_way([START, END], COSTING)
            assert all(name is None for answers in put for name in answers)
            assert router_memo._stamps.get() == {"standard": "a build"}
        finally:
            router_memo._stamps.reset(token)

    def test_a_ferry_is_weighed_by_the_ferry_rule(self, router) -> None:  # noqa: F811
        def bay(payload):
            shut = payload["costing_options"]["bicycle"].get("exclude_ferries")
            return {"trip": by_land(70) if shut else by_boat(65)}

        router(FakeRouter({"route": bay}))
        ends = [(-77.1, 38.9), (-77.0, 38.9)]
        got = routing.whole_way(ends, COSTING)
        # It saves 5 minutes: not enough to board for.
        assert got.trip == by_land(70)
        assert len(got.searches) == 2
        assert ferries._rule.get() is None, "the rule ends with the search"

    def test_a_failure_while_a_ferry_is_weighed_fails_the_way(self, router) -> None:  # noqa: F811
        router(FakeRouter({"route": [{"trip": by_boat(5)}, routing.RouterTimedOut("slow")]}))
        with pytest.raises(routing.RouterUnavailable):
            routing.whole_way([(-77.1, 38.9), (-77.0, 38.9)], COSTING)

    def test_avoid_ferries_is_lifted_where_there_is_no_way_without_one(self, router) -> None:  # noqa: F811
        def island(payload):
            if payload["costing_options"]["bicycle"].get("exclude_ferries"):
                raise routing.RouterRefused(400, 442, "no path")
            return {"trip": by_boat(5)}

        router(FakeRouter({"route": island}))
        got = routing.whole_way([(-77.1, 38.9), (-77.0, 38.9)], COSTING, avoid_ferries=True)
        assert ferries.crossings(got.trip)


class TestTheClockAWaitStops:
    def test_a_minutes_wait_leaves_the_budget_whole(self, monkeypatch) -> None:
        now = [1000.0]
        monkeypatch.setattr(time, "monotonic", lambda: now[0])
        with routing.pausable() as pause:
            deadline = routing.Deadline(routing.clock() + 40, 35)
            now[0] += 10
            with pause.hold():
                now[0] += 30
                assert deadline.at - routing.clock() == 30
                with pause.hold():
                    now[0] += 30
            assert deadline.at - routing.clock() == 30
            assert pause.stopped_s == 60
        assert routing.clock() == now[0]

    def test_a_watch_that_waits_costs_the_call_nothing(self, monkeypatch) -> None:
        now = [1000.0]
        monkeypatch.setattr(time, "monotonic", lambda: now[0])
        timeouts = []
        monkeypatch.setattr(
            routing, "_transport", lambda url, payload, timeout: timeouts.append(timeout) or {}
        )

        class Waits:
            cancelled = False

            def check(self, poll=True):
                with pause.hold():
                    now[0] += 60

        with routing.pausable() as pause:
            token = routing.watch_cancel(Waits())
            try:
                deadline = routing.Deadline(routing.clock() + 20, 35)
                routing._call("standard", "locate", {}, deadline)
                routing._call("standard", "locate", {}, deadline)
            finally:
                routing.unwatch_cancel(token)
        assert timeouts == [20, 20]

    def test_the_pools_calls_read_the_same_clock(self, settings) -> None:
        from core import parallel

        settings.ROUTER_PARALLEL_CALLS = 2
        with routing.pausable() as pause, pause.hold():
            at = routing.clock()
            assert parallel.submit(routing.clock).result() == at
            other = []
            thread = threading.Thread(target=lambda: other.append(routing.clock()))
            thread.start()
            thread.join()
            assert other[0] >= at, "another rider's plan keeps the real one"


class TestTheWalls:
    def test_a_wall_is_a_thin_ring_across_the_line_inside_the_routers_limit(self) -> None:
        line = by(START, (-75.5, 39.4), END)
        ring = long_ways.wall(line, 0.25)
        assert ring[0] == ring[-1] and len(ring) == 5
        around = metres(ring)
        assert 2 * 2 * long_ways.WALL_HALF_M < around < 50_000
        middle = (sum(p[0] for p in ring[:4]) / 4, sum(p[1] for p in ring[:4]) / 4)
        along = long_ways._along(line)
        at_m, off_m = long_ways._nearest_m(line, along, middle)
        assert off_m < 100 and at_m == pytest.approx(along[-1] / 4, abs=1_500)
        for side in (ring[0], ring[2]):
            assert long_ways._nearest_m(line, along, side)[1] > 11_000


class TestTheChoice:
    def test_ranked_by_the_total_and_near_copies_of_a_better_way_dropped(self) -> None:
        ways = [
            found("own", 300.0, {1: 100.0, 2: 100.0}),
            found("wall 0.25", 200.0, {1: 100.0, 2: 90.0, 3: 20.0}),
            found("wall 0.75", 400.0, {4: 200.0}),
            found("trail 1", 250.0, {1: 60.0, 5: 140.0}),
            found("trail 2", 900.0, {6: 200.0}),
        ]
        assert [one.way.key for one in long_ways._best(ways)] == [
            "wall 0.25",
            "trail 1",
            "wall 0.75",
        ]

    def test_named_for_what_sets_each_apart(self) -> None:
        north = by(START, (-75.75, 39.5), END)
        south = by(START, (-75.75, 38.5), END)
        town = {"mile": 60.0, "point": [-75.75, 38.5], "name": "Southton"}
        shared = {"mile": 1.0, "point": list(START), "name": "Startville"}
        ways = [
            found("wall 0.25", 1.0, {1: 1.0}, north, {"Shared Trail": 90_000, "Long Trail": 9_000}),
            found("trail 1", 2.0, {2: 1.0}, south, {"Shared Trail": 80_000}, [shared, town]),
            found("own", 3.0, {3: 1.0}, by(START, END), {"Shared Trail": 80_000}, [shared]),
            found("dial 40", 4.0, {4: 1.0}, by(START, END), {"Short Trail": 2_000}),
        ]
        long_ways._name(ways)
        assert [(one.way.named_for, one.way.name) for one in ways] == [
            ("trail", "Long Trail"),
            ("town", "Southton"),
            ("own", None),
            ("number", None),
        ]

    def test_which_ride_types(self) -> None:
        for yes in ("default", "trailmaxxing", "fast", "group-ride", "tandem"):
            assert long_ways.rides(yes, DIALS), yes
        for no in ("gravel", "mountain-bike", "mass-ride", "bikeshare", "bike-transit", "run"):
            assert not long_ways.rides(no, DIALS), no
        assert not long_ways.rides("default", routing.Dials(trails_off=True))
        assert long_ways.rides("default", routing.Dials(when="weekend")), "always a weekday"


class TestTowns:
    LINE = by(START, END)

    def test_one_about_each_day_a_town_before_a_village(self, monkeypatch) -> None:
        asked = []

        def near(lat, lon, *, radius_km, lang="en"):
            asked.append(lon)
            kind = "village" if len(asked) == 1 else "town"
            return [{"name": f"T{len(asked)}", "lon": lon, "lat": lat, "osm_value": kind}]

        monkeypatch.setattr(geocode, "towns_near", near)
        towns = long_ways.towns_along(way(self.LINE), day_mi=45)
        assert [t["name"] for t in towns] == ["T2", "T3"]
        assert [t["mile"] for t in towns] == pytest.approx([40, 89.5], abs=3)

    def test_none_where_photon_is_away(self, monkeypatch) -> None:
        def away(*args, **kwargs):
            raise geocode.Unavailable("no")

        monkeypatch.setattr(geocode, "towns_near", away)
        assert long_ways.towns_along(way(self.LINE)) == []

    def test_photon_is_asked_for_its_towns(self, monkeypatch) -> None:
        def feature(name, value, lon):
            return {
                "geometry": {"type": "Point", "coordinates": [lon, 39.0]},
                "properties": {
                    "name": name, "osm_key": "place", "osm_value": value, "type": "city",
                    "osm_type": "N", "osm_id": 1,
                },
            }  # fmt: skip

        asked = []

        def get(path, params):
            asked.append((path, params))
            return {
                "features": [
                    feature("Near Village", "village", -77.001),
                    feature("Far Town", "town", -77.05),
                    feature("Town", "town", -77.02),
                ]
            }

        monkeypatch.setattr(geocode, "_get", get)
        rows = geocode.towns_near(39.0, -77.0, radius_km=8)
        assert [row["name"] for row in rows] == ["Town", "Far Town", "Near Village"]
        path, params = asked[0]
        assert path == "/reverse" and params["layer"] == "city" and params["radius"] == 8


@pytest.mark.usefixtures("no_closures")
class TestTheCuts:
    LINE = by((-77.0, 39.0), (-76.0, 39.6), (-74.0, 39.2), (-71.0, 42.3))

    def spans(self, cuts: list[Cut]) -> list[float]:
        return [metres_between(a.point, b.point) / MI for a, b in zip(cuts, cuts[1:], strict=False)]

    def test_stretches_of_about_thirty_miles_never_over_thirty_four(self) -> None:
        cuts = long_ways.cut(way(self.LINE))
        assert cuts[0].point == self.LINE[0] and cuts[-1].point == self.LINE[-1]
        assert max(self.spans(cuts)) <= 34
        assert len(cuts) - 1 <= 1.5 * metres(self.LINE) / MI / 30
        assert [c.at_m for c in cuts] == sorted(c.at_m for c in cuts)
        # Never on a vertex, where a junction may be.
        assert not {c.point for c in cuts[1:-1]} & set(self.LINE)

    def test_a_cut_keeps_off_a_boat_and_off_a_busy_stretch(self) -> None:
        plain = long_ways.cut(way(self.LINE))
        first = plain[1].at_m
        boat = [first - 15_000, first + 15_000]
        busy = [plain[2].at_m - 2_000, plain[2].at_m + 2_000]
        cuts = long_ways.cut(way(self.LINE, boats=[boat], busy=[busy]))
        assert max(self.spans(cuts)) <= 34
        for one in cuts:
            assert not boat[0] <= one.at_m <= boat[1]
            assert not busy[0] - legsplit.CLEAR_M < one.at_m < busy[1] + legsplit.CLEAR_M

    def test_a_cut_keeps_off_a_closure_in_force(self, monkeypatch) -> None:
        plain = long_ways.cut(way(self.LINE))
        at = plain[1].point
        zone = workzones.rules.Zone(
            "z", "md", workzones.rules.CLOSED, 0.0,
            ((at[0] - 0.02, at[1]), (at[0] + 0.02, at[1])), None, None, None, None,
        )  # fmt: skip
        snapshot = workzones.Snapshot(zones=(zone,))
        monkeypatch.setattr(workzones, "snapshot", lambda now=None: snapshot)
        cuts = long_ways.cut(way(self.LINE))
        assert max(self.spans(cuts)) <= 34
        shut = by(*zone.line)
        assert min(metres_between(c.point, p) for c in cuts for p in straight(*shut[::4], 0.0005)) \
            > 450  # fmt: skip

    def test_every_night_is_a_cut_in_order(self) -> None:
        nights = [(-76.2, 39.6), (-74.5, 39.35), (-72.5, 40.9)]
        cuts = long_ways.cut(way(self.LINE), nights)
        assert [(c.night, c.point) for c in cuts if c.night is not None] == list(enumerate(nights))
        assert max(self.spans(cuts)) <= 34

    def test_a_night_far_off_or_out_of_order_is_refused(self) -> None:
        with pytest.raises(NightRefused) as far:
            long_ways.cut(way(self.LINE), [(-76.2, 39.6), (-74.5, 40.0)])
        assert far.value.index == 1
        with pytest.raises(NightRefused):
            long_ways.cut(way(self.LINE), [(-74.5, 39.3), (-76.2, 39.55)])

    def test_two_nights_in_one_town_are_taken_without_an_empty_stretch(self) -> None:
        camp = (-76.2, 39.6)
        cuts = long_ways.cut(way(self.LINE), [camp, camp, (-74.5, 39.35)])
        assert [(c.night, c.point) for c in cuts if c.night is not None] == [
            (0, camp),
            (2, (-74.5, 39.35)),
        ]
        assert min(self.spans(cuts)) > 1
        # Another bed in that town, a little back along the way, is still ridden to.
        inn = (-76.23, 39.58)
        cuts = long_ways.cut(way(self.LINE), [camp, inn])
        assert [c.point for c in cuts if c.night is not None] == [camp, inn]
        # Ten miles back is not that town.
        with pytest.raises(NightRefused) as back:
            long_ways.cut(way(self.LINE), [camp, (-76.35, 39.5)])
        assert back.value.index == 1

    def test_a_way_round_a_bay_is_cut_by_its_ridden_miles(self) -> None:
        # Its ends are 22 straight miles apart, and the road between them about 140.
        bay = by((-76.4, 38.5), (-76.4, 39.4), (-76.0, 39.4), (-76.0, 38.5))
        cuts = long_ways.cut(way(bay))
        ridden = [b.at_m - a.at_m for a, b in zip(cuts, cuts[1:], strict=False)]
        assert len(ridden) >= 3 and max(ridden) <= 50 * MI
        # Miles on a boat are not ridden.
        boat = [10_000.0, metres(bay) - 10_000]
        assert len(long_ways.cut(way(bay, boats=[boat]))) == 2

    def test_the_trail_it_was_sent_through_is_a_cut(self) -> None:
        through = [-75.0, 39.4]
        cuts = long_ways.cut(way(self.LINE, through=through))
        assert tuple(through) in [c.point for c in cuts]

    def test_a_way_kept_as_json_cuts_the_same(self) -> None:
        one = way(self.LINE, boats=[[10_000.0, 12_000.0]])
        again = Way(**json.loads(json.dumps(dataclasses.asdict(one))))
        assert long_ways.cut(again) == long_ways.cut(one)


NORTH = by(START, (-76.6, 39.35), (-74.9, 39.35), END)
SOUTH_TRAIL = ((-76.2, 38.8), (-75.3, 38.8))
SOUTH = by(START, *SOUTH_TRAIL, END)
# Which way, tier and facility each corridor is: the own line is busy, the others calm.
OWN_WAY, NORTH_WAY, TRAIL_WAY = 11, 22, 33


@pytest.fixture
def corridors(segment_schemas):
    live, _staging = segment_schemas
    with connection.cursor() as cursor:
        for osm, tier, facility, trail, name, line in (
            (OWN_WAY, 3, "none", False, None, by(START, END)),
            (NORTH_WAY, 2, "none", False, None, NORTH),
            (TRAIL_WAY, 1, "path", True, "South Trail", by(*SOUTH_TRAIL)),
        ):
            wkt = "LINESTRING(" + ", ".join(f"{x} {y}" for x, y in line) + ")"
            cursor.execute(
                f"INSERT INTO {live}.segment (osm_way_id, ordinal, geometry, stress_tier, "
                "stress_rule, facility, is_trail_class, trail_name, trail_run_m) "
                "VALUES (%s, 0, ST_GeomFromText(%s, 4326), %s, 'test', %s, %s, %s, %s)",
                [osm, wkt, tier, facility, trail, name, 77_000 if trail else None],
            )
    return live


def lay(schema, osm, name, *places) -> None:
    """A calm trail through `places`, in the table as the rebuild writes one."""
    line = by(*places)
    wkt = "LINESTRING(" + ", ".join(f"{x} {y}" for x, y in line) + ")"
    with connection.cursor() as cursor:
        cursor.execute(
            f"INSERT INTO {schema}.segment (osm_way_id, ordinal, geometry, stress_tier, "
            "stress_rule, facility, is_trail_class, trail_name, trail_run_m) "
            "VALUES (%s, 0, ST_GeomFromText(%s, 4326), 1, 'test', 'path', true, %s, %s)",
            [osm, wkt, name, round(metres(line))],
        )


@db
class TestTheLongTrails:
    @pytest.fixture
    def live(self, segment_schemas):
        return segment_schemas[0]

    def test_a_name_far_apart_is_two_trails(self, live) -> None:
        lay(live, 1, "Rail Trail", (-76.8, 39.2), (-76.6, 39.2))
        lay(live, 2, "Rail Trail", (-74.9, 39.2), (-74.7, 39.2))
        # One trail in two ways, a road between them.
        lay(live, 3, "Long Trail", (-76.1, 38.8), (-75.8, 38.8))
        lay(live, 4, "long trail", (-75.797, 38.8), (-75.4, 38.8))
        places = long_ways.long_trails(START, END, by(START, END))
        assert len(places) == 3
        assert places[0][1] == pytest.approx(38.8), "the longest first, not the far-flung name"
        assert sorted(x for x, y in places if y > 39) == pytest.approx([-76.7, -74.8], abs=0.01)

    def test_trails_are_looked_for_to_the_ellipses_edge(self, live) -> None:
        # 0.41 of the straight line to one side: 1.3 times as far by way of it.
        lay(live, 1, "North Trail", (-75.9, 39.8), (-75.6, 39.8))
        assert len(long_ways.long_trails(START, END, by(START, END))) == 1
        south, north = (-77.0, 38.0), (-77.0, 40.0)
        lay(live, 2, "East Trail", (-75.945, 38.9), (-75.945, 39.1))
        assert [
            x for x, _ in long_ways.long_trails(south, north, by(south, north)) if x > -76
        ] == pytest.approx([-75.945])

    def test_they_are_read_through_the_seek_index(self, live) -> None:
        with CaptureQueriesContext(connection) as ran:
            long_ways.long_trails(START, END, by(START, END))
        (sql,) = [
            q["sql"] for q in ran if "ST_ClusterDBSCAN" in q["sql"] or "ST_Expand" in q["sql"]
        ]
        with connection.cursor() as cursor:
            cursor.execute("SET enable_seqscan = off")
            try:
                cursor.execute("EXPLAIN " + sql)
                plan = "\n".join(row[0] for row in cursor.fetchall())
            finally:
                cursor.execute("RESET enable_seqscan")
        assert "segment_seek_geom_idx" in plan


def atlas() -> FakeRouter:
    """The own line, the north road where a wall is up, the south trail where it is asked for."""

    def route(payload):
        if "exclude_polygons" in payload:
            return answer(NORTH)
        return answer(SOUTH if len(payload["locations"]) == 3 else by(START, END))

    def trace(payload):
        line = routing.decode_polyline6(payload["encoded_polyline"])
        edges = []
        for i, (a, b) in enumerate(zip(line, line[1:], strict=False)):
            y = (a[1] + b[1]) / 2
            osm = OWN_WAY if y == 39.0 else NORTH_WAY if y > 39.0 else TRAIL_WAY
            edges.append(
                {
                    "way_id": osm,
                    "names": ["South Trail"] if osm == TRAIL_WAY else [],
                    "begin_shape_index": i,
                    "end_shape_index": i + 1,
                    "length": metres_between(a, b) / 1000,
                }
            )
        return {
            "units": "kilometers",
            "shape": payload["encoded_polyline"],
            "edges": edges,
        }

    return FakeRouter(
        {
            "route": route,
            "trace_attributes": trace,
            "locate": lambda payload: [{"edges": [], "nodes": []} for _ in payload["locations"]],
            "height": lambda payload: {"height": [10.0] * len(payload["shape"])},
        }
    )


@db
@pytest.mark.usefixtures("corridors", "no_closures")
class TestRatingALine:
    def test_it_is_rated_as_a_way_is_and_routes_nothing(self, router, monkeypatch) -> None:  # noqa: F811
        monkeypatch.setattr(geocode, "towns_near", lambda *args, **kwargs: [])
        fake = router(atlas())
        ways = long_ways.find_ways([START, END], "default", DIALS)
        fake.calls.clear()
        for one in ways:
            read = long_ways.rate_line(routing.decode_polyline6(one.line), "default", DIALS)
            busy_m = sum(one.stress_m[tier] for tier in ("3", "4", "5"))
            assert read.total_m == pytest.approx(one.total_m, rel=0.001)
            assert read.busy_m == pytest.approx(busy_m, rel=0.001)
        assert set(fake.endpoints()) <= {"height", "trace_attributes", "locate"}

    def test_its_climbs_count(self, router) -> None:  # noqa: F811
        fake = router(atlas())
        flat = long_ways.rate_line(NORTH, "default", DIALS).total_m
        fake.answers["height"] = lambda payload: {
            "height": [float(i % 200) for i in range(len(payload["shape"]))]
        }
        assert long_ways.rate_line(NORTH, "default", DIALS).total_m > flat + 1_000

    def test_a_short_line_is_never_sent_with_heights_by_edge_walk(self, router) -> None:  # noqa: F811
        """Valhalla 3.9.1 crashes on that: a `/trace_route` under about 0.2 mi."""
        fake = router(atlas())
        for degrees in (0.0, 0.00001, 0.0005, 0.002, 0.005):
            read = long_ways.rate_line([START, (START[0] + degrees, 39.0)], "default", DIALS)
            assert (read is None) == (degrees < 0.0002)
        traces = [payload for url, payload in fake.calls if "trace" in url]
        assert traces and "trace_route" not in fake.endpoints()
        assert not any("elevation_interval" in payload for payload in traces)

    def test_a_line_that_cannot_be_read_has_no_rating_and_a_router_away_says_so(
        self,
        router,  # noqa: F811
    ) -> None:
        fake = router(atlas())
        fake.answers["trace_attributes"] = routing.RouterRefused(400, 443, "no match")
        assert long_ways.rate_line(NORTH, "default", DIALS) is None
        fake.answers["height"] = routing.RouterUnavailable("gone")
        with pytest.raises(routing.RouterUnavailable):
            long_ways.rate_line(NORTH, "default", DIALS)

    def test_part_of_a_line(self) -> None:
        line = [(-77.0, 39.0), (-76.9, 39.0), (-76.8, 39.0)]
        along = long_ways._along(line)
        middle = long_ways.part(line, along, along[1] / 2, along[1] * 1.5)
        assert [p[0] for p in middle] == pytest.approx([-76.95, -76.9, -76.85])
        assert long_ways.part(line, along, 0.0, along[-1]) == line


@db
@pytest.mark.usefixtures("corridors", "no_closures")
class TestFindingThem:
    @pytest.fixture(autouse=True)
    def towns(self, monkeypatch):
        monkeypatch.setattr(geocode, "towns_near", lambda *args, **kwargs: [])

    def test_the_recipe_its_rating_and_its_choice(self, router) -> None:  # noqa: F811
        fake = router(atlas())
        asked: list[str] = []
        ways = long_ways.find_ways([START, END], "default", DIALS, searching=asked.append)
        assert asked == ["own", "dial 40", "wall 0.25", "wall 0.75", "trail 1"]
        assert fake.endpoints().count("route") == 5, "each search once"
        # The calm ones before the busy own line, one of each road.
        assert ways[-1].key == "own" and len(ways) == 3
        assert {w.key for w in ways[:2]} == {"wall 0.25", "trail 1"}
        by_key = {w.key: w for w in ways}
        trail = by_key["trail 1"]
        assert (trail.named_for, trail.name) == ("trail", "South Trail")
        assert trail.through[1] == pytest.approx(38.8)
        assert by_key["own"].named_for == "own"
        assert by_key["own"].stress_m["3"] == pytest.approx(metres(by(START, END)), rel=0.01)
        assert by_key["own"].busy[0] == pytest.approx([0.0, metres(by(START, END))], rel=0.01)
        assert by_key["wall 0.25"].busy == []
        # The rider's own line is asked at their dial, the second at 40.
        routes = [p for url, p in fake.calls if url.endswith("/route")]
        speeds = [p["costing_options"]["bicycle"]["use_roads"] for p in routes]
        assert speeds[1] > speeds[0] == speeds[2]

    def test_a_later_search_that_fails_ends_them_with_what_there_is(self, router) -> None:  # noqa: F811
        fake = atlas()
        whole = fake.answers["route"]

        def route(payload):
            if "exclude_polygons" in payload:
                raise routing.RouterTimedOut("out of memory")
            return whole(payload)

        fake.answers["route"] = route
        router(fake)
        ways = long_ways.find_ways([START, END], "default", DIALS)
        assert [w.key for w in ways] in (["own"], ["dial 40"])
        assert fake.endpoints().count("route") == 3, "nothing asked after the router went away"

    def test_the_own_way_failing_fails_the_trip(self, router) -> None:  # noqa: F811
        router(FakeRouter({"route": routing.RouterRefused(400, 442, "no path")}))
        with pytest.raises(routing.NoRoute):
            long_ways.find_ways([START, END], "default", DIALS)

    def test_the_probe_prints_no_place(self, router, monkeypatch) -> None:  # noqa: F811
        from core.management.commands import long_trip_probe

        router(atlas())
        monkeypatch.setattr(long_trip_probe, "TRIPS", ((START, END),))
        out = io.StringIO()
        call_command("long_trip_probe", "--trip", "1", stdout=out)
        said = out.getvalue()
        assert "trip 1: 134 straight mi" in said and "5 ways asked for" in said
        # The router's own memory: the container's `memory.peak` counts the map's pages too.
        assert "anon" in said and "memory.peak" not in said
        for secret in ("77.0", "39.0", "74.5", "South"):
            assert secret not in said
