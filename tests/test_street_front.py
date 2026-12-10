"""A stop or the end by an alley is reached from the street its building fronts
(`core.street_front`; Stephen, 2026-12-03, a Go ride to a bar on 18th Street NW that ended in
the alley behind it). Pure: the router is a stand-in. The figures are OpenStreetMap's around
2333 18th Street NW: the place's point, the alley 17 m east of it, the sidewalk 18 m west and
18th Street 27 m west."""

from __future__ import annotations

import math

import pytest
from test_route_api import (
    VERTICES,
    good_body,
    post,
    segments,  # noqa: F401 - the live segment table, a fixture
    standard_router,
)

from core import routing, street_front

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


@pytest.fixture(autouse=True)
def _alleys_by_map_class(monkeypatch):
    monkeypatch.setattr(street_front, "alley_ways", lambda ways: ALLEYS & set(ways))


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


def test_a_cancelled_plan_is_not_swallowed(monkeypatch):
    def cancelled(ids):
        raise routing.PlanCancelled("the rider left")

    monkeypatch.setattr(street_front, "alley_ways", cancelled)
    monkeypatch.setattr(routing, "_transport", lambda url, payload, t: [{"edges": EIGHTEENTH}])
    with pytest.raises(routing.PlanCancelled):
        street_front.to_street_fronts([list(PLACE)], [0])
