"""A stop or the end by an alley is reached from the street its building fronts
(`core.street_front`; the owner's report of a route to a bar that ended in the alley behind
it). Pure: the router is a stand-in. The figures are a real block's from OpenStreetMap: the
place's point, the alley 17 m east of it, the sidewalk 18 m west and the street 27 m west."""

from __future__ import annotations

import math

import pytest
from django.db import OperationalError
from test_route_api import (
    VERTICES,
    good_body,
    post,
    segments,  # noqa: F401 - the live segment table, a fixture
    standard_router,
)

from core import routing, street_front, timing

# The real lookup, kept before the module's stand-in replaces it for every other test here.
REAL_ALLEY_WAYS = street_front.alley_ways

pytestmark = pytest.mark.street_fronts

# 18th Street NW's alley, and the way every other alley here stands for. The graph gives OSM's
# alleys a service road's use and puts its alley use on Avoid roads (lua/routemaker_remap.lua),
# so an alley is told by the live map's `map_class` (`street_front.alley_ways`), stood in for by
# ALLEYS.
ALLEY_WAY = 431750686
ALLEYS = frozenset({ALLEY_WAY})

PLACE = (-77.041615, 38.920491)
ALLEY_AT = (-77.04142, 38.92049)
STREET_AT = (-77.04193, 38.92049)


def edge(use, distance, at, names=(), way_id=1):
    return {
        "correlated_lon": at[0],
        "correlated_lat": at[1],
        "distance": distance,
        "edge": {"classification": {"classification": "x", "use": use}},
        "edge_info": {"way_id": way_id, "names": list(names)},
    }


def alley(distance, at, names=()):
    return edge("service_road", distance, at, names, way_id=ALLEY_WAY)


# A sidewalk ridden only as a last resort (the owner's report of a route ending on one), stood
# in for by LAST_RESORT (`street_front.last_resort_ways`).
SIDEWALK_WAY = 1000063844
SOUTH_SIDEWALK_WAY = 1058295642  # the sidewalk across E St, a last resort too
LAST_RESORT = frozenset({SIDEWALK_WAY, SOUTH_SIDEWALK_WAY})
REAL_PATH_WAYS = street_front.path_ways
E_ST_END = (-77.0017, 38.89622)
SIDEWALK_AT = (-77.0017, 38.89619)
E_ST_AT = (-77.0017, 38.89612)
E_ST = [
    edge("footway", 3.3, SIDEWALK_AT, way_id=SIDEWALK_WAY),
    edge("road", 11.1, E_ST_AT, names=["E Street Northeast"], way_id=6056078),
    edge("footway", 19.0, (-77.0017, 38.89605), way_id=SOUTH_SIDEWALK_WAY),
]


# A path the live map holds at LTS 4 or more (`street_front.path_ways`' second set): never a bike
# way a point goes to.
BUSY: set[int] = set()


@pytest.fixture(autouse=True)
def _alleys_by_map_class(monkeypatch):
    monkeypatch.setattr(street_front, "alley_ways", lambda ways: ALLEYS & set(ways))
    monkeypatch.setattr(
        street_front,
        "path_ways",
        lambda ways: (LAST_RESORT & set(ways), frozenset(BUSY & set(ways))),
    )


def metres(a, b):
    k = math.cos(math.radians(a[1]))
    return math.hypot((a[0] - b[0]) * 111_320 * k, (a[1] - b[1]) * 111_320)


EIGHTEENTH = [
    alley(17.0, ALLEY_AT),
    edge("sidewalk", 18.0, (-77.041821, 38.92049), way_id=1192129793),
    edge("road", 27.0, STREET_AT, names=["18th Street Northwest"], way_id=1042798281),
]


class TestFrontPoint:
    def test_a_place_nearer_its_alley_ends_on_the_street_it_fronts(self):
        got = street_front.front_point(*PLACE, EIGHTEENTH, ALLEYS)
        assert got is not None
        # Just off 18th Street, on the place's side: matched to the street, not the alley.
        assert metres(got, STREET_AT) == pytest.approx(street_front.SIDE_M, abs=0.5)
        assert metres(got, ALLEY_AT) > metres(got, STREET_AT) + 20
        assert got[0] > STREET_AT[0]  # still east of the street, the place's side

    def test_a_point_on_the_alley_stays(self):
        on = [alley(3.0, ALLEY_AT), *EIGHTEENTH[1:]]
        assert street_front.front_point(*PLACE, on, ALLEYS) is None

    def test_a_point_nearest_a_street_stays(self):
        assert street_front.front_point(*PLACE, [EIGHTEENTH[2]], ALLEYS) is None
        assert street_front.front_point(*PLACE, [EIGHTEENTH[1], EIGHTEENTH[0]], ALLEYS) is None

    def test_no_street_near_enough_keeps_the_alley(self):
        far = [EIGHTEENTH[0], edge("road", street_front.FRONT_M + 1, STREET_AT, ["Far St"])]
        assert street_front.front_point(*PLACE, far, ALLEYS) is None

    def test_a_sidewalk_driveway_or_unnamed_path_is_not_a_front(self):
        others = [
            EIGHTEENTH[0],
            edge("sidewalk", 18.0, STREET_AT),
            edge("driveway", 20.0, STREET_AT),
            edge("parking_aisle", 20.0, STREET_AT),
            edge("footway", 22.0, STREET_AT),
        ]
        assert street_front.front_point(*PLACE, others, ALLEYS) is None

    def test_a_named_pedestrian_street_is_a_front(self):
        mall = [EIGHTEENTH[0], edge("pedestrian", 25.0, STREET_AT, ["Market Mall"])]
        assert street_front.front_point(*PLACE, mall, ALLEYS) is not None

    def test_no_edges_or_bad_ones_stay(self):
        assert street_front.front_point(*PLACE, [], ALLEYS) is None
        assert street_front.front_point(*PLACE, [{"distance": None}, "x"], ALLEYS) is None


class TestKerbPoint:
    """A point nearest a last-resort sidewalk starts or ends on the street beside it."""

    def test_an_end_by_the_sidewalk_ends_on_the_street_line(self):
        # On the line: a point a few metres toward the sidewalk still ends on it (real tiles).
        assert street_front.kerb_point(*E_ST_END, E_ST, LAST_RESORT) == list(E_ST_AT)

    def test_a_point_nearest_the_street_or_a_link_stays(self):
        assert street_front.kerb_point(*E_ST_END, E_ST[1:2], LAST_RESORT) is None
        # A sidewalk the map prices as a link (no road beside it) is not a last resort.
        assert street_front.kerb_point(*E_ST_END, E_ST, frozenset()) is None

    def test_no_street_near_enough_keeps_the_sidewalk(self):
        far = [E_ST[0], edge("road", street_front.FRONT_M + 1, E_ST_AT, ["Far St"])]
        assert street_front.kerb_point(*E_ST_END, far, LAST_RESORT) is None

    def test_a_service_road_or_a_last_resort_sidewalk_never_takes_the_point(self):
        others = [
            E_ST[0],
            edge("service_road", 8.0, E_ST_AT),
            edge("footway", 9.0, E_ST_AT, way_id=SOUTH_SIDEWALK_WAY),
        ]
        assert street_front.kerb_point(*E_ST_END, others, LAST_RESORT) is None


class TestBikeWayFirst:
    """The owner, 2026-12-14: "We should prefer the bike infrastructure". A point by a
    last-resort sidewalk goes to the nearest bike way within FRONT_M before any street. The
    figures are Union Market's end: the untagged sidewalk 17 m off, Neal Place NE (a pedestrian
    street, bicycle=yes) 29 m off."""

    END = (-76.99741, 38.90861)
    SIDEWALK = edge("footway", 17.0, (-76.99741, 38.90876), way_id=1355233718)
    NEAL_AT = (-76.99741, 38.90835)
    NEAL = edge("pedestrian", 29.0, NEAL_AT, names=["Neal Place Northeast"], way_id=296969028)
    STREET_AT = (-76.99761, 38.90861)
    STREET = edge("road", 20.0, STREET_AT, names=["4th Street Northeast"], way_id=5)
    LAST = frozenset({1355233718})

    def test_a_bike_way_nearer_than_the_street_takes_the_point_on_its_line(self):
        track = edge("cycleway", 7.0, (-77.0017, 38.89616), way_id=77)
        got = street_front.kerb_point(*E_ST_END, [*E_ST, track], LAST_RESORT)
        assert got == [-77.0017, 38.89616]

    def test_a_bike_way_farther_than_the_street_still_comes_first(self):
        edges = [self.SIDEWALK, self.STREET, self.NEAL]
        assert street_front.kerb_point(*self.END, edges, self.LAST) == list(self.NEAL_AT)

    def test_the_nearest_of_two_bike_ways(self):
        trail = edge("path", 40.0, (-76.99741, 38.90825), way_id=9)
        edges = [self.SIDEWALK, trail, self.NEAL]
        assert street_front.kerb_point(*self.END, edges, self.LAST) == list(self.NEAL_AT)

    def test_a_last_resort_path_is_never_chosen_the_street_is(self):
        other_sidewalk = edge("footway", 18.0, self.NEAL_AT, way_id=1355233719)
        edges = [self.SIDEWALK, other_sidewalk, self.STREET]
        last = self.LAST | {1355233719}
        assert street_front.kerb_point(*self.END, edges, last) == list(self.STREET_AT)

    def test_a_bike_way_beyond_front_m_is_not_reached_the_street_is(self):
        far = edge("cycleway", street_front.FRONT_M + 1, self.NEAL_AT, way_id=77)
        edges = [self.SIDEWALK, far, self.STREET]
        assert street_front.kerb_point(*self.END, edges, self.LAST) == list(self.STREET_AT)

    def test_a_bike_way_across_the_street_is_not_reached_the_street_is(self):
        """A cycle track on 4th Street's far side would have the ride cross the road first."""
        across = edge("cycleway", 30.0, (-76.99776, 38.90861), way_id=78)
        edges = [self.SIDEWALK, across, self.STREET]
        assert street_front.kerb_point(*self.END, edges, self.LAST) == list(self.STREET_AT)

    def test_a_footway_an_override_rated_4_nearer_than_the_street_is_no_bike_way(self):
        """A sidewalk re-rated by an override keeps its adjustment, so the last-resort read leaves
        it out; its live LTS 4 still keeps the point off it (the v0.41.0 review)."""
        # 18.5 m off, beyond the untagged sidewalk (17 m) and nearer than 4th Street (20 m).
        rated = edge("footway", 18.5, (-76.99741, 38.90878), way_id=1355233720)
        edges = [self.SIDEWALK, rated, self.STREET]
        assert street_front.kerb_point(*self.END, edges, self.LAST, {1355233720}) == list(
            self.STREET_AT
        )
        # The same footway at a calmer level is a bike way, and comes first.
        assert street_front.kerb_point(*self.END, edges, self.LAST) == [-76.99741, 38.90878]

    def test_an_override_rated_footway_is_read_as_busy_through_the_plan(self, monkeypatch):
        rated = edge("footway", 7.0, (-77.0017, 38.89616), way_id=1355233720)
        monkeypatch.setattr(
            routing, "_transport", lambda url, payload, t: [{"edges": [*E_ST, rated]}]
        )
        BUSY.add(1355233720)
        try:
            points, moved = street_front.to_street_fronts([list(E_ST_END)], [], [0])
        finally:
            BUSY.discard(1355233720)
        assert moved == [0] and points[0] == list(E_ST_AT)

    def test_a_tagged_sidewalk_ridden_as_a_last_resort_moves_the_point_too(self, monkeypatch):
        """highway=footway + footway=sidewalk is the router's "sidewalk", which the plan never
        read (the v0.41.0 review): a point by one stayed on it."""
        tagged = [{**E_ST[0], "edge": {"classification": {"use": "sidewalk"}}}, *E_ST[1:]]
        asked = []

        def ways(ids):
            asked.append(ids)
            return LAST_RESORT & set(ids), frozenset()

        monkeypatch.setattr(street_front, "path_ways", ways)
        monkeypatch.setattr(routing, "_transport", lambda url, payload, t: [{"edges": tagged}])
        points, moved = street_front.to_street_fronts([list(E_ST_END)], [], [0])
        assert moved == [0] and points[0] == list(E_ST_AT)
        assert SIDEWALK_WAY in asked[0]

    def test_a_tagged_sidewalk_is_never_the_bike_way_a_point_goes_to(self):
        tagged = edge("sidewalk", 7.0, (-77.0017, 38.89616), way_id=78)
        assert street_front.kerb_point(*E_ST_END, [*E_ST, tagged], LAST_RESORT) == list(E_ST_AT)

    def test_a_path_with_no_way_id_cannot_be_told_from_a_sidewalk(self):
        unknown = {**self.NEAL, "edge_info": {"names": []}}
        assert street_front.kerb_point(*self.END, [self.SIDEWALK, unknown], self.LAST) is None

    def test_no_bike_way_nor_street_keeps_the_point(self):
        assert street_front.kerb_point(*self.END, [self.SIDEWALK], self.LAST) is None
        assert street_front.kerb_point(*self.END, [], self.LAST) is None

    def test_a_point_nearest_a_bike_way_is_not_moved(self):
        edges = [{**self.NEAL, "distance": 2.0}, self.SIDEWALK]
        assert street_front.kerb_point(*self.END, edges, self.LAST) is None

    def test_one_map_lookup_reads_every_path_within_reach(self, monkeypatch):
        asked = []

        def ways(ids):
            asked.append(ids)
            return self.LAST & set(ids), frozenset()

        monkeypatch.setattr(street_front, "path_ways", ways)
        monkeypatch.setattr(
            routing,
            "_transport",
            lambda url, payload, t: [{"edges": [self.SIDEWALK, self.STREET, self.NEAL]}] * 2,
        )
        points, moved = street_front.to_street_fronts([list(self.END), list(self.END)], [1], [0])
        assert moved == [0, 1]
        assert points[1] == list(self.NEAL_AT)
        assert asked == [[296969028, 1355233718]]


class TestExact:
    """The owner, 2026-12-14: "there needs to be a mechanism to force a point"."""

    def test_an_exact_point_is_never_moved(self, monkeypatch):
        monkeypatch.setattr(
            routing,
            "_transport",
            lambda url, payload, t: [{"edges": E_ST} for _ in payload["locations"]],
        )
        points = [list(E_ST_END), list(E_ST_END), list(E_ST_END)]
        got, moved = street_front.to_street_fronts(points, [1, 2], [0], exact=[0, 2])
        # Each one that would move is named, for Plan's Exact spot box; only the free one moves.
        assert moved == [0, 1, 2]
        assert got[0] == list(E_ST_END) and got[2] == list(E_ST_END)
        assert got[1] == list(E_ST_AT)

    def test_an_exact_alley_point_is_not_sent_to_the_front(self, monkeypatch):
        monkeypatch.setattr(routing, "_transport", lambda *a: [{"edges": EIGHTEENTH}])
        points = [[-77.0436, 38.9172], list(PLACE)]
        assert street_front.to_street_fronts(points, [1], exact=[1]) == (points, [1])

    def test_a_point_on_the_street_line_is_asked_there(self):
        on = [
            edge("footway", 1.0, SIDEWALK_AT, way_id=SIDEWALK_WAY),
            edge("road", 2.0, E_ST_AT, ["E Street Northeast"]),
        ]
        assert street_front.kerb_point(*E_ST_AT, on, LAST_RESORT) == list(E_ST_AT)

    def test_the_start_moves_for_a_sidewalk_alone(self, monkeypatch):
        monkeypatch.setattr(
            routing,
            "_transport",
            lambda url, payload, t: [{"edges": E_ST}, {"edges": EIGHTEENTH}],
        )
        points, moved = street_front.to_street_fronts([list(E_ST_END), list(PLACE)], [1], [0])
        assert moved == [0, 1]
        assert points[0] == list(E_ST_AT)
        # A start by an alley is where the rider stands: only a sidewalk moves it.
        monkeypatch.setattr(routing, "_transport", lambda url, payload, t: [{"edges": EIGHTEENTH}])
        assert street_front.to_street_fronts([list(PLACE)], [], [0])[1] == []

    def test_an_unread_map_keeps_the_sidewalk_points_and_the_alley_moves(self, monkeypatch):
        def broken(ways):
            raise RuntimeError("database gone")

        monkeypatch.setattr(street_front, "path_ways", broken)
        monkeypatch.setattr(
            routing,
            "_transport",
            lambda url, payload, t: [{"edges": E_ST}, {"edges": EIGHTEENTH}],
        )
        points, moved = street_front.to_street_fronts([list(E_ST_END), list(PLACE)], [1], [0])
        assert moved == [1]
        assert points[0] == list(E_ST_END)


class TestDestinations:
    def test_stops_and_the_end_not_the_start_nor_vias(self):
        assert street_front.destinations(4, (1,)) == [2, 3]
        assert street_front.destinations(2, ()) == [1]
        assert street_front.destinations(1, ()) == []

    def test_a_via_index_at_the_end_is_still_the_end(self):
        assert street_front.destinations(3, (2,)) == [1, 2]


class TestToStreetFronts:
    def test_moves_only_the_asked_alley_points_in_one_locate(self, monkeypatch):
        calls = []

        def fake(url, payload, timeout):
            calls.append(payload)
            return [{"edges": EIGHTEENTH} for _ in payload["locations"]]

        monkeypatch.setattr(routing, "_transport", fake)
        start = [-77.0436, 38.9172]
        points, moved = street_front.to_street_fronts([start, list(PLACE)], [1])
        assert moved == [1]
        assert points[0] == start
        assert points[1] != list(PLACE)
        assert len(calls) == 1 and len(calls[0]["locations"]) == 1
        assert calls[0]["costing"] == "bicycle"

    def test_an_unanswering_router_keeps_the_points(self, monkeypatch):
        def fake(url, payload, timeout):
            raise routing.RouterUnavailable("down")

        monkeypatch.setattr(routing, "_transport", fake)
        points = [[-77.0436, 38.9172], list(PLACE)]
        assert street_front.to_street_fronts(points, [1]) == (points, [])

    @pytest.mark.parametrize(
        ("error", "failures"),
        [
            (routing.RouterUnavailable("down"), 1),
            (routing.RouterTimedOut("slow"), 1),
            # The router's own answer for these points, the same next time.
            (routing.RouterRefused(400, 171, "no edges"), 0),
        ],
    )
    def test_points_not_read_keep_the_answer_out_of_the_cache(self, monkeypatch, error, failures):
        def fake(url, payload, timeout):
            raise error

        monkeypatch.setattr(routing, "_transport", fake)
        assert self.failures_of([1]) == failures

    def test_a_sidewalk_read_that_fails_keeps_the_answer_out_of_the_cache(self, monkeypatch):
        def down(ways):
            raise OperationalError("restarting")

        monkeypatch.setattr(
            routing, "_transport", lambda url, p, t: [{"edges": []} for _ in p["locations"]]
        )
        monkeypatch.setattr(street_front, "alley_ways", lambda ways: frozenset())
        monkeypatch.setattr(street_front, "path_ways", down)
        assert self.failures_of([1]) == 1

    def failures_of(self, indices):
        recorder = timing.Timings()
        token = timing.start(recorder)
        try:
            points = [[-77.0436, 38.9172], list(PLACE)]
            assert street_front.to_street_fronts(points, indices) == (points, [])
        finally:
            timing.stop(token)
        return recorder.failures

    def test_nothing_asked_asks_nothing(self, monkeypatch):
        monkeypatch.setattr(routing, "_transport", lambda *a: pytest.fail("asked"))
        points = [[-77.0436, 38.9172]]
        assert street_front.to_street_fronts(points, []) == (points, [])


@pytest.mark.django_db
@pytest.mark.usefixtures("segments")
class TestAPlan:
    """Through POST /api/route: the router is asked to end on the street, and the answer keeps
    the rider's own point."""

    def install(self, monkeypatch, edges_for):
        fake = standard_router()

        def transport(url, payload, timeout):
            if url.endswith("/locate"):
                return [{"edges": edges_for(p)} for p in payload["locations"]]
            return fake(url, payload, timeout)

        monkeypatch.setattr(routing, "_transport", transport)
        return fake

    def end_asked(self, fake):
        routes = [p for url, p in fake.calls if url.endswith("/route")]
        return [routes[0]["locations"][-1]["lon"], routes[0]["locations"][-1]["lat"]]

    def test_an_end_by_an_alley_is_routed_to_the_street(self, client, monkeypatch):
        end = list(VERTICES[-1])
        street = (end[0] - 0.0003, end[1])  # about 26 m west

        def edges_for(p):
            return [
                alley(17.0, (end[0] + 0.0002, end[1])),
                edge("road", 26.0, street, names=["18th Street Northwest"]),
            ]

        fake = self.install(monkeypatch, edges_for)
        response = post(client, good_body())
        assert response.status_code == 200
        routed = self.end_asked(fake)
        assert metres(routed, street) == pytest.approx(street_front.SIDE_M, abs=0.5)
        # The start is not moved, and the rider is not told of a move.
        routes = [p for url, p in fake.calls if url.endswith("/route")]
        assert routes[0]["locations"][0]["lon"] == VERTICES[0][0]
        assert response.json()["moved_points"] == []

    def test_an_end_and_start_by_a_last_resort_sidewalk_are_routed_from_the_street(
        self, client, monkeypatch
    ):
        def edges_for(p):
            here = (p["lon"], p["lat"])
            street = (here[0], here[1] - 0.0001)  # about 11 m south
            return [
                edge("footway", 3.0, (here[0], here[1] - 0.00003), way_id=SIDEWALK_WAY),
                edge("road", 11.0, street, names=["E Street Northeast"], way_id=6056078),
            ]

        fake = self.install(monkeypatch, edges_for)
        response = post(client, good_body())
        assert response.status_code == 200
        routes = [p for url, p in fake.calls if url.endswith("/route")]
        first, last = routes[0]["locations"][0], routes[0]["locations"][-1]
        start, end = VERTICES[0], VERTICES[-1]
        assert metres((first["lon"], first["lat"]), (start[0], start[1] - 0.0001)) < 0.1
        assert metres((last["lon"], last["lat"]), (end[0], end[1] - 0.0001)) < 0.1
        assert response.json()["moved_points"] == []

    def by_the_sidewalk(self, p):
        here = (p["lon"], p["lat"])
        return [
            edge("footway", 3.0, (here[0], here[1] - 0.00003), way_id=SIDEWALK_WAY),
            edge("road", 11.0, (here[0], here[1] - 0.0001), names=["E St NE"], way_id=6056078),
        ]

    def test_exact_points_are_asked_where_the_rider_put_them(self, client, monkeypatch):
        fake = self.install(monkeypatch, self.by_the_sidewalk)
        response = post(client, {**good_body(), "exact_points": [0, 1]})
        assert response.status_code == 200
        routes = [p for url, p in fake.calls if url.endswith("/route")]
        first, last = routes[0]["locations"][0], routes[0]["locations"][-1]
        assert [first["lon"], first["lat"]] == list(VERTICES[0])
        assert [last["lon"], last["lat"]] == list(VERTICES[-1])

    def test_exact_points_out_of_range_or_twice_are_refused(self, client, monkeypatch):
        self.install(monkeypatch, self.by_the_sidewalk)
        assert post(client, {**good_body(), "exact_points": [2]}).status_code == 400
        assert post(client, {**good_body(), "exact_points": [1, 1]}).status_code == 400

    def via_asked(self, fake, body):
        routes = [p for url, p in fake.calls if url.endswith("/route")]
        middle = routes[0]["locations"][1]
        return [middle["lon"], middle["lat"]]

    def via_body(self, **extra):
        start, end = VERTICES[0], VERTICES[-1]
        via = [(start[0] + end[0]) / 2, (start[1] + end[1]) / 2]
        return via, {
            **good_body(),
            "points": [list(start), via, list(end)],
            "via_points": [1],
            **extra,
        }

    def test_a_via_on_a_last_resort_sidewalk_goes_to_the_bike_way(self, client, monkeypatch):
        """The owner, 2026-12-14: a via prefers bike infrastructure too, "Exact spot to pin,
        given that there's now an override"."""

        def edges_for(p):
            here = (p["lon"], p["lat"])
            return [
                edge("footway", 3.0, (here[0], here[1] - 0.00003), way_id=SIDEWALK_WAY),
                edge("cycleway", 9.0, (here[0], here[1] + 0.00008), way_id=777),
                edge("road", 11.0, (here[0], here[1] - 0.0001), names=["E St NE"], way_id=6056078),
            ]

        fake = self.install(monkeypatch, edges_for)
        via, body = self.via_body()
        response = post(client, body)
        assert response.status_code == 200
        asked = self.via_asked(fake, body)
        assert metres(asked, (via[0], via[1] + 0.00008)) < 0.1
        # The rider is told of no move, and the via is still a via.
        assert response.json()["moved_points"] == []
        routes = [p for url, p in fake.calls if url.endswith("/route")]
        assert routes[0]["locations"][1]["type"] == routing.VIA_LOCATION_TYPE

    def test_an_exact_via_stays_on_its_sidewalk(self, client, monkeypatch):
        fake = self.install(monkeypatch, self.by_the_sidewalk)
        via, body = self.via_body(exact_points=[1])
        response = post(client, body)
        assert response.status_code == 200
        assert self.via_asked(fake, body) == via
        # The answer names the points it moved, or would but for the pin, for Plan's Exact spot
        # box: the pinned via's row keeps its box, so the pin can be taken off.
        assert response.json()["fronted_points"] == [0, 1, 2]

    def test_a_via_by_an_alley_is_not_sent_to_the_front_but_the_end_is(self, client, monkeypatch):
        """The plan's own call keeps a via out of the street-front list: a via is no building."""

        def edges_for(p):
            here = (p["lon"], p["lat"])
            return [
                alley(17.0, (here[0] + 0.0002, here[1])),
                edge("road", 26.0, (here[0] - 0.0003, here[1]), names=["18th Street Northwest"]),
            ]

        fake = self.install(monkeypatch, edges_for)
        via, body = self.via_body()
        response = post(client, body)
        assert response.status_code == 200
        assert self.via_asked(fake, body) == via
        assert self.end_asked(fake) != list(VERTICES[-1])
        assert response.json()["fronted_points"] == [2]

    def test_a_loops_turnaround_via_on_a_last_resort_sidewalk_goes_to_the_street(
        self, client, monkeypatch
    ):
        fake = self.install(monkeypatch, self.by_the_sidewalk)
        start, turn = VERTICES[0], VERTICES[-1]
        body = {
            **good_body(),
            "points": [list(start), list(turn), list(start)],
            "via_points": [1],
            "loop": True,
        }
        response = post(client, body)
        assert response.status_code == 200
        routes = [p for url, p in fake.calls if url.endswith("/route")]
        middle = routes[0]["locations"][1]
        assert metres((middle["lon"], middle["lat"]), (turn[0], turn[1] - 0.0001)) < 0.1
        assert middle["type"] == routing.VIA_LOCATION_TYPE
        assert 1 in response.json()["fronted_points"]

    def test_a_via_on_a_road_stays_on_the_road(self, client, monkeypatch):
        """#1297: a via on a road beside a trail rides the road; only a last-resort sidewalk
        moves a via."""

        def edges_for(p):
            here = (p["lon"], p["lat"])
            return [
                edge("road", 2.0, (here[0], here[1] - 0.00002), names=["Road"], way_id=55),
                edge("cycleway", 9.0, (here[0], here[1] + 0.00008), way_id=777),
            ]

        fake = self.install(monkeypatch, edges_for)
        via, body = self.via_body()
        assert post(client, body).status_code == 200
        assert self.via_asked(fake, body) == via

    def test_a_via_is_never_sent_to_a_street_front(self, monkeypatch):
        """An alley's front move is for a building's door: a via is not one."""
        monkeypatch.setattr(
            routing, "_transport", lambda url, payload, timeout: [{"edges": EIGHTEENTH}]
        )
        points = [[-77.0436, 38.9172], list(PLACE), [-77.04, 38.93]]
        assert street_front.to_street_fronts(points, [], [1]) == (points, [])

    def test_an_end_nearest_its_street_is_asked_as_put(self, client, monkeypatch):
        end = list(VERTICES[-1])
        fake = self.install(monkeypatch, lambda p: [edge("road", 9.0, (end[0], end[1] + 0.0001))])
        assert post(client, good_body()).status_code == 200
        assert self.end_asked(fake) == end


class TestWhichStreet:
    def test_a_street_beyond_the_alley_is_the_next_blocks(self):
        beyond = [EIGHTEENTH[0], edge("road", 35.0, (-77.0412, 38.92049), ["Champlain Street"])]
        assert street_front.front_point(*PLACE, beyond, ALLEYS) is None

    def test_the_front_street_wins_over_a_nearer_one_beyond_the_alley(self):
        both = [
            EIGHTEENTH[0],
            edge("road", 24.0, (-77.04134, 38.92049), ["Champlain Street"]),
            EIGHTEENTH[2],
        ]
        got = street_front.front_point(*PLACE, both, ALLEYS)
        assert metres(got, STREET_AT) == pytest.approx(street_front.SIDE_M, abs=0.5)

    def test_a_named_alley_with_front_doors_keeps_its_point(self):
        named = [alley(17.0, ALLEY_AT, names=["Blagden Alley"]), *EIGHTEENTH[1:]]
        assert street_front.front_point(*PLACE, named, ALLEYS) is None


class TestLoops:
    def test_a_loops_turnaround_via_rides_as_a_via(self):
        assert street_front.destinations(3, (2,), loop=True) == [1]

    @pytest.mark.django_db
    @pytest.mark.usefixtures("segments")
    def test_the_move_never_makes_a_ride_a_loop(self, client, monkeypatch):
        """An end 60 m from the start is not a round trip, and stays one way when its street
        lies nearer the start."""
        start = list(VERTICES[0])
        end = [start[0] + 0.0007, start[1]]  # about 60 m east
        street = (start[0] + 0.0004, start[1])  # about 35 m east of the start, west of the end
        fake = standard_router()

        def transport(url, payload, timeout):
            if url.endswith("/locate"):
                return [
                    {
                        "edges": [
                            alley(12.0, (end[0] + 0.00014, end[1])),
                            edge("road", 26.0, street, ["Some Street"]),
                        ]
                    }
                    for _ in payload["locations"]
                ]
            return fake(url, payload, timeout)

        monkeypatch.setattr(routing, "_transport", transport)
        assert post(client, {"points": [start, end], "preset": "default"}).status_code == 200
        routes = [p for url, p in fake.calls if url.endswith("/route")]
        assert len(routes[0]["locations"]) == 2, "planned one way, not as a loop"


class TestWhatIsAnAlley:
    """Found 2026-12-09: the rule keyed on the router's "alley" use, which the graph puts on every
    Avoid road and takes off OSM's own alleys, so it never moved an end by a real alley."""

    def test_a_real_alley_reads_as_a_service_road_and_still_moves_the_end(self):
        assert EIGHTEENTH[0]["edge"]["classification"]["use"] == "service_road"
        assert street_front.front_point(*PLACE, EIGHTEENTH, ALLEYS) is not None

    def test_an_avoid_roads_alley_mark_is_not_an_alley(self):
        avoid = [edge("alley", 17.0, ALLEY_AT, way_id=910656490), *EIGHTEENTH[1:]]
        assert street_front.front_point(*PLACE, avoid, ALLEYS) is None

    def test_without_the_maps_word_nothing_moves(self):
        assert street_front.front_point(*PLACE, EIGHTEENTH) is None

    def test_one_map_lookup_for_the_nearest_ways(self, monkeypatch):
        asked = []

        def ways(ids):
            asked.append(ids)
            return ALLEYS & set(ids)

        monkeypatch.setattr(street_front, "alley_ways", ways)
        monkeypatch.setattr(
            routing, "_transport", lambda url, payload, t: [{"edges": EIGHTEENTH}] * 2
        )
        points, moved = street_front.to_street_fronts([list(PLACE), list(PLACE)], [0, 1])
        assert moved == [0, 1]
        assert asked == [[ALLEY_WAY]]


@pytest.mark.django_db
def test_alley_ways_reads_the_live_maps_class(segment_schemas, monkeypatch):
    from test_segment_info_api import insert

    monkeypatch.setattr(street_front, "alley_ways", REAL_ALLEY_WAYS)
    live, _ = segment_schemas
    insert(live, ALLEY_WAY, [ALLEY_AT, (ALLEY_AT[0], ALLEY_AT[1] + 0.0005)], map_class="alley")
    insert(live, 910656490, [STREET_AT, (STREET_AT[0], STREET_AT[1] + 0.0005)], stress_tier=5)
    assert street_front.alley_ways([ALLEY_WAY, 910656490, 5]) == frozenset({ALLEY_WAY})
    assert street_front.alley_ways([]) == frozenset()


@pytest.mark.django_db
def test_last_resort_ways_reads_the_live_maps_rule(segment_schemas, monkeypatch):
    from test_segment_info_api import insert

    from routemaker import sidewalks

    monkeypatch.setattr(street_front, "path_ways", REAL_PATH_WAYS)
    live, _ = segment_schemas
    line = [SIDEWALK_AT, (SIDEWALK_AT[0] + 0.0005, SIDEWALK_AT[1])]
    insert(live, SIDEWALK_WAY, line, stress_tier=4, stress_rule=sidewalks.LAST_RESORT_RULE)
    insert(live, 6056078, [E_ST_AT, (E_ST_AT[0] + 0.0005, E_ST_AT[1])], stress_tier=1)
    # The only link between two trails (St. Elizabeths) is drawn as trail and keeps its point.
    link = [SIDEWALK_AT, (SIDEWALK_AT[0] - 0.0005, SIDEWALK_AT[1])]
    insert(live, 42, link, stress_tier=4, stress_rule=sidewalks.LAST_RESORT_RULE, trail_link=True)
    assert street_front.last_resort_ways([SIDEWALK_WAY, 6056078, 42]) == frozenset({SIDEWALK_WAY})
    assert street_front.last_resort_ways([]) == frozenset()
    # A footway an override rated 4 is no last resort, but is busy: never a bike way to go to.
    insert(live, 77, line, stress_tier=4, stress_rule="override", stress_adjustment_id="rerate-1")
    assert street_front.path_ways([SIDEWALK_WAY, 6056078, 42, 77]) == (
        frozenset({SIDEWALK_WAY}),
        frozenset({SIDEWALK_WAY, 42, 77}),
    )
    assert street_front.path_ways([]) == (frozenset(), frozenset())


def test_a_cancelled_plan_is_not_swallowed(monkeypatch):
    def cancelled(ids):
        raise routing.PlanCancelled("the rider left")

    monkeypatch.setattr(street_front, "alley_ways", cancelled)
    monkeypatch.setattr(routing, "_transport", lambda url, payload, t: [{"edges": EIGHTEENTH}])
    with pytest.raises(routing.PlanCancelled):
        street_front.to_street_fronts([list(PLACE)], [0])
