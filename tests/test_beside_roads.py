"""The major road an unnamed service road, path or sidewalk runs beside (`core.beside_roads`;
the owner, 2026-10-20: "When going on a service road, especially next to a major road, say
so"): read from the router's `/locate` at plan time. Pure: the router is a stand-in."""

from __future__ import annotations

from dataclasses import replace

import pytest

from core import beside_roads, timing
from core.dedodge import encode_polyline6
from core.routing import Piece, RouterRefused, RouterTimedOut, RouterUnavailable
from routemaker import describe

# East-West Highway near Rock Creek Forest Elementary runs about north-east.
HIGHWAY = [(-77.0600, 38.9910), (-77.0560, 38.9940)]


def edge(way_id, names, cls="primary", shape=HIGHWAY, distance=18.0, link=False, at=None):
    lon, lat = at or ((shape[0][0] + shape[-1][0]) / 2, (shape[0][1] + shape[-1][1]) / 2)
    return {
        "correlated_lon": lon,
        "correlated_lat": lat,
        "distance": distance,
        "edge": {"classification": {"classification": cls, "link": link, "use": "road"}},
        "edge_info": {"way_id": way_id, "names": names, "shape": encode_polyline6(shape)},
    }


def service_pieces(way_id=77, use="service_road", n=6, metres=20.0, names=()):
    """A service road a little south-east of the highway, ridden north-east."""
    step = ((HIGHWAY[1][0] - HIGHWAY[0][0]) / n, (HIGHWAY[1][1] - HIGHWAY[0][1]) / n)
    return [
        Piece(
            way_id,
            HIGHWAY[0][0] + 0.0002 + step[0] * (i + 0.5),
            HIGHWAY[0][1] - 0.0001 + step[1] * (i + 0.5),
            metres,
            names=names,
            use=use,
            heading_in=45.0,
            heading_out=45.0,
        )
        for i in range(n)
    ]


@pytest.fixture(autouse=True)
def empty_cache():
    beside_roads._cache.clear()
    beside_roads._class_cache.clear()
    yield
    beside_roads._cache.clear()
    beside_roads._class_cache.clear()


class TestRoadBeside:
    def test_the_nearest_parallel_major_road_is_named(self):
        edges = [
            edge(77, [], cls="service_other", distance=0.0),
            edge(5, ["MD 410", "East-West Highway"], distance=22.0),
            edge(6, ["Grubb Road"], cls="tertiary", shape=[(-77.058, 38.990), (-77.058, 38.995)]),
        ]
        assert beside_roads.road_beside(edges, 77, 45.0) == "East-West Highway"
        # Ridden the other way it is still beside it.
        assert beside_roads.road_beside(edges, 77, 225.0) == "East-West Highway"

    def test_a_crossing_road_a_minor_road_a_ramp_or_one_too_far_is_not(self):
        north = [(-77.058, 38.990), (-77.058, 38.995)]
        ew = ["East-West Highway"]
        for edges in (
            [edge(6, ["Grubb Road"], cls="tertiary", shape=north)],
            [edge(5, ["Ellingson Drive"], cls="residential")],
            [edge(5, ew, link=True)],
            [edge(5, ew, distance=45.0)],
            [edge(5, [])],
        ):
            assert beside_roads.road_beside(edges, 77, 45.0) is None


class TestNamesOf:
    def test_a_service_road_is_named_for_the_highway_beside_it(self, monkeypatch):
        asked = []

        def locate(spots, timeout_s):
            asked.append(spots)
            return [[edge(5, ["East-West Highway"])] for _ in spots]

        monkeypatch.setattr(beside_roads, "_locate", locate)
        pieces = service_pieces()
        assert beside_roads.names_of(pieces) == {77: "service road beside East-West Highway"}
        assert len(asked) == 1
        # Asked again (another route over it), the answer is remembered.
        assert beside_roads.names_of(pieces) == {77: "service road beside East-West Highway"}
        assert len(asked) == 1

    def test_a_sidewalk_and_a_path_are_named_so(self, monkeypatch):
        monkeypatch.setattr(
            beside_roads,
            "_locate",
            lambda spots, t: [[edge(5, ["East-West Highway"])] for _ in spots],
        )
        sidewalk = beside_roads.names_of(service_pieces(use="sidewalk"))
        assert sidewalk == {77: "sidewalk beside East-West Highway"}
        path = beside_roads.names_of(service_pieces(way_id=78, use="cycleway"))
        assert path == {78: "path beside East-West Highway"}

    def test_named_ways_short_runs_and_plain_roads_are_not_asked(self, monkeypatch):
        def locate(*args):
            raise AssertionError("not asked")

        monkeypatch.setattr(beside_roads, "_locate", locate)
        # (A named path is asked about since 2026-11-08, hunt finding X2:
        # `TestNamedPaths`.)
        assert beside_roads.names_of(service_pieces(n=1, metres=20.0)) == {}
        assert beside_roads.names_of(service_pieces(use="road")) == {}
        assert beside_roads.names_of(service_pieces(use="alley")) == {}
        # A path the rebuild named for its street keeps that name.
        named = {77: "X Street bike lane"}
        assert beside_roads.names_of(service_pieces(use="cycleway"), named) == {}

    def test_a_silent_router_leaves_it_a_service_road(self, monkeypatch):
        def locate(*args):
            raise OSError("down")

        monkeypatch.setattr(beside_roads, "_locate", locate)
        assert beside_roads.names_of(service_pieces()) == {}


class TestOneAsk:
    def test_every_way_is_asked_in_one_request_within_the_budget(self, monkeypatch):
        calls = []

        def locate(spots, timeout_s):
            calls.append((len(spots), timeout_s))
            return [[edge(5, ["East-West Highway"])], []]

        monkeypatch.setattr(beside_roads, "_locate", locate)
        pieces = service_pieces() + service_pieces(way_id=78, use="sidewalk")
        assert beside_roads.names_of(pieces) == {77: "service road beside East-West Highway"}
        assert calls == [(2, beside_roads.BUDGET_S)]

    def test_a_plan_short_of_time_does_not_ask(self, monkeypatch):
        from core import routing

        def locate(*args):
            raise AssertionError("not asked")

        monkeypatch.setattr(beside_roads, "_locate", locate)
        token = routing._plan_ends.set(routing.clock() + 0.1)
        try:
            assert beside_roads.names_of(service_pieces()) == {}
        finally:
            routing._plan_ends.reset(token)


class TestNamedServiceRoads:
    """The owner, 2026-10-20: the frontage road is mapped "East-West Highway" too, and the
    ride said "Turn left onto East-West Highway"."""

    def test_one_with_the_highways_name_is_the_service_road_beside_it(self, monkeypatch):
        monkeypatch.setattr(
            beside_roads,
            "_locate",
            lambda spots, t: [[edge(5, ["MD 410", "East-West Highway"])] for _ in spots],
        )
        found = beside_roads.names_of(service_pieces(names=("East-West Highway",)))
        assert found == {77: "service road beside East-West Highway"}
        assert isinstance(found[77], describe.BesideName)

    def test_one_with_a_name_of_its_own_keeps_it(self, monkeypatch):
        monkeypatch.setattr(
            beside_roads,
            "_locate",
            lambda spots, t: [[edge(5, ["East-West Highway"])] for _ in spots],
        )
        assert beside_roads.names_of(service_pieces(names=("Spencer Road",))) == {}

    def test_a_named_path_keeps_a_name_of_its_own(self, monkeypatch):
        # Until 2026-11-08 a named path was never asked about (this test was "a named path is
        # never asked"); it is now, so a sidepath mapped with its road's name is said as the
        # path beside it (`TestNamedPaths`), and one with a name of its own keeps it.
        monkeypatch.setattr(
            beside_roads,
            "_locate",
            lambda spots, t: [[edge(5, ["East-West Highway"])] for _ in spots],
        )
        assert (
            beside_roads.names_of(service_pieces(use="cycleway", names=("Rock Creek Trail",))) == {}
        )
        assert beside_roads.names_of(service_pieces(use="cycleway", names=("Spencer Road",))) == {}

    def test_the_description_says_the_beside_name_in_place_of_its_own(self):
        from core import routing

        piece = service_pieces(names=("East-West Highway",))[0]
        name = describe.BesideName("service road beside East-West Highway")
        assert routing._piece_names(piece, {77: name}) == (name,)
        # A street-side name never replaces a way's own name.
        assert routing._piece_names(piece, {77: "X bike lane"}) == ("East-West Highway",)

    def test_a_service_road_carrying_on_in_line_where_its_road_ends_is_not_beside_it(self):
        # Oak Street ends, and a service road also mapped "Oak Street" carries straight on.
        oak = [(-77.0600, 38.9900), (-77.0600, 38.9910)]
        edges = [edge(5, ["Oak Street"], cls="tertiary", shape=oak, distance=25.0, at=oak[1])]
        ahead = (-77.0600, 38.99122)  # 25 m past its end, on its line
        assert beside_roads.road_beside(edges, 77, 0.0, frozenset({"oak street"}), ahead) is None
        beside = (-77.0597, 38.9905)  # 25 m to its side
        assert (
            beside_roads.road_beside(edges, 77, 0.0, frozenset({"oak street"}), beside)
            == "Oak Street"
        )

    def test_the_road_of_its_own_name_wins_over_a_nearer_one(self):
        edges = [
            edge(4, ["Colesville Road"], distance=8.0),
            edge(5, ["East-West Highway"], distance=22.0),
        ]
        same = frozenset({"east-west highway"})
        assert beside_roads.road_beside(edges, 77, 45.0, same) == "East-West Highway"


class TestNamedPaths:
    """Hunt finding X2 (2026-11-08): a sidepath or sidewalk OSM names after its road ("Georgia
    Avenue") was announced as the road, "Continue on Georgia Avenue", with no cue to leave the
    carriageway."""

    def locate(self, spots, timeout_s):
        return [[edge(5, ["MD 97", "Georgia Avenue"])] for _ in spots]

    def test_a_sidepath_with_its_roads_name_is_the_path_beside_it(self, monkeypatch):
        monkeypatch.setattr(beside_roads, "_locate", self.locate)
        found = beside_roads.names_of(service_pieces(use="cycleway", names=("Georgia Avenue",)))
        # Before: {} (never asked), so the cue said "Georgia Avenue".
        assert found == {77: "path beside Georgia Avenue"}
        assert isinstance(found[77], describe.BesideName)

    def test_a_sidewalk_with_its_roads_name_is_the_sidewalk_beside_it(self, monkeypatch):
        monkeypatch.setattr(beside_roads, "_locate", self.locate)
        found = beside_roads.names_of(service_pieces(use="sidewalk", names=("Georgia Avenue",)))
        assert found == {77: "sidewalk beside Georgia Avenue"}

    def test_the_cue_names_the_path_not_the_road(self, monkeypatch):
        from core import routing

        monkeypatch.setattr(beside_roads, "_locate", self.locate)
        pieces = service_pieces(use="cycleway", names=("Georgia Avenue",))
        names = beside_roads.names_of(pieces)
        assert routing._piece_names(pieces[0], names) == ("path beside Georgia Avenue",)


class TestRoadClassBeside:
    """The road a roadside path's junctions take their priority from (the owner, 2026-12-12:
    a cycle track "with the same light cycle" as the road beside it)."""

    def test_the_nearest_parallel_road_of_any_class(self):
        edges = [
            edge(77, [], cls="service_other", distance=0.0),
            edge(5, ["East-West Highway"], cls="primary", distance=12.0),
            edge(
                8,
                ["Side Street"],
                cls="residential",
                distance=4.0,
                shape=[(-77.058, 38.990), (-77.058, 38.995)],
            ),
        ]
        assert beside_roads.road_class_beside(edges, 77, 45.0) == "primary"

    def test_none_where_no_road_runs_along_it(self):
        cross = [(-77.058, 38.990), (-77.058, 38.995)]
        edges = [edge(8, ["Side Street"], cls="residential", distance=4.0, shape=cross)]
        assert beside_roads.road_class_beside(edges, 77, 45.0) is None


class TestBesideRanks:
    def test_a_roadside_track_s_junctions_take_the_road_s_rank(self, monkeypatch):
        from core import routing
        from routemaker import junction_delay
        from routemaker.intersections import Movement
        from routemaker.trace_junctions import RawJunction

        pieces = service_pieces(use="cycleway")
        classes = [type("C", (), {"roadside": True, "sidewalk": False})()] * len(pieces)
        monkeypatch.setattr(beside_roads, "classes_of", lambda p, r, *a: {77: "primary"})
        track = RawJunction(
            m=50.0,
            lon=-77.059,
            lat=38.992,
            in_edge_id=None,
            in_way=77,
            out_way=77,
            movement=Movement.STRAIGHT,
            in_use="cycleway",
            out_use="cycleway",
        )
        trail = RawJunction(
            m=90.0,
            lon=-77.058,
            lat=38.993,
            in_edge_id=None,
            in_way=99,
            out_way=99,
            movement=Movement.STRAIGHT,
            in_use="cycleway",
            out_use="cycleway",
        )
        found = routing.beside_ranks([track, trail], pieces, classes)
        assert found == {(track.lon, track.lat): junction_delay.ROAD_RANK["primary"]}

    def test_no_roadside_path_asks_nothing(self, monkeypatch):
        from core import routing

        def never(*_a):
            raise AssertionError("asked")

        monkeypatch.setattr(beside_roads, "classes_of", never)
        pieces = service_pieces(use="cycleway")
        classes = [type("C", (), {"roadside": False, "sidewalk": False})()] * len(pieces)
        assert routing.beside_ranks([], pieces, classes) == {}


def raw(
    m,
    in_way,
    out_way,
    in_use="cycleway",
    out_use="cycleway",
    out_class=None,
    signal=False,
    in_heading=180.0,
    out_heading=180.0,
):
    """A node of 14th St NW's southbound track, the rider heading south unless told."""
    from routemaker.intersections import Movement
    from routemaker.trace_junctions import RawJunction

    return RawJunction(
        m=m,
        lon=-77.0320 + m * 1e-6,
        lat=38.9127 - m * 1e-5,
        in_edge_id=None,
        in_way=in_way,
        out_way=out_way,
        movement=Movement.STRAIGHT,
        in_use=in_use,
        out_use=out_use,
        out_class=out_class,
        signal=signal,
        in_heading=in_heading,
        out_heading=out_heading,
    )


class TestAConnectorAtATracksEnd:
    """14th St NW southbound (the owner, 2026-12-13): the track (here way 77) ends in a 30 m
    `cycleway=crossing` (way 88) across R St that bends about 39 degrees into the roadway,
    past `beside_roads.BESIDE_ANGLE`: its road was read neither way, so its junctions were
    timed as a path coming out onto a primary road."""

    def ranks(self, monkeypatch, raws):
        from core import routing

        pieces = service_pieces(use="cycleway")
        classes = [type("C", (), {"roadside": True, "sidewalk": False})()] * len(pieces)
        monkeypatch.setattr(beside_roads, "classes_of", lambda p, r, *a: {77: "primary"})
        return routing.beside_ranks(raws, pieces, classes)

    def test_it_takes_the_tracks_road_into_that_road(self, monkeypatch):
        from routemaker.junction_delay import ROAD_RANK

        before = raw(0.0, 77, 77)
        entry = raw(20.0, 77, 88)
        r_street = raw(27.5, 88, 88, signal=True)
        end = raw(50.0, 88, 5, out_use="road", out_class="primary")
        found = self.ranks(monkeypatch, [before, entry, r_street, end])
        primary = ROAD_RANK["primary"]
        assert {(j.lon, j.lat) for j in (r_street, end)} <= set(found)
        assert found[(r_street.lon, r_street.lat)] == primary
        assert found[(end.lon, end.lat)] == primary

    def test_a_crossing_between_two_stretches_of_track_takes_it_too(self, monkeypatch):
        entry = raw(20.0, 77, 88)
        across = raw(32.0, 88, 77)
        found = self.ranks(monkeypatch, [entry, across])
        assert (across.lon, across.lat) in found

    def test_a_long_way_is_no_connector(self, monkeypatch):
        from core import routing

        entry = raw(20.0, 77, 88)
        far = raw(20.0 + routing.CONNECTOR_MAX_M + 5.0, 88, 5, out_use="road", out_class="primary")
        found = self.ranks(monkeypatch, [entry, far])
        assert (far.lon, far.lat) not in found

    def test_one_coming_out_onto_another_road_is_left_as_it_was(self, monkeypatch):
        entry = raw(20.0, 77, 88)
        end = raw(40.0, 88, 6, out_use="road", out_class="residential")
        found = self.ranks(monkeypatch, [entry, end])
        assert (end.lon, end.lat) not in found

    def test_one_turning_onto_a_cross_road_of_the_same_rank_takes_nothing(self, monkeypatch):
        """A short link off the southbound track onto U St NW (primary, as 14th St is): it
        leaves heading west, across the road, so it takes none of 14th St's priority."""
        entry = raw(20.0, 77, 88)
        corner = raw(27.5, 88, 88, signal=True, out_heading=225.0)
        end = raw(
            40.0, 88, 6, out_use="road", out_class="primary", in_heading=250.0, out_heading=270.0
        )
        found = self.ranks(monkeypatch, [entry, corner, end])
        assert (corner.lon, corner.lat) not in found
        assert (end.lon, end.lat) not in found

    def test_one_onto_a_cross_streets_side_path_takes_nothing(self, monkeypatch):
        """A short link off the track onto the side path along a cross street (way 66, read as
        roadside too): it turns east, off 14th St, and takes none of its priority."""
        from core import routing

        pieces = service_pieces(use="cycleway") + service_pieces(way_id=66, use="cycleway")
        classes = [type("C", (), {"roadside": True, "sidewalk": False})()] * len(pieces)
        monkeypatch.setattr(
            beside_roads, "classes_of", lambda p, r, *a: {77: "primary", 66: "secondary"}
        )
        entry = raw(20.0, 77, 88)
        end = raw(35.0, 88, 66, in_heading=120.0, out_heading=90.0)
        found = routing.beside_ranks([entry, end], pieces, classes)
        assert (end.lon, end.lat) not in found
        # The same link onto a stretch of the track itself, ahead, does take it.
        ahead = raw(35.0, 88, 77, in_heading=150.0, out_heading=180.0)
        found = routing.beside_ranks([entry, ahead], pieces, classes)
        assert (ahead.lon, ahead.lat) in found

    def test_a_park_trail_entered_from_no_track_is_left_as_it_was(self, monkeypatch):
        entry = raw(20.0, 99, 88)
        end = raw(40.0, 88, 5, out_use="road", out_class="primary")
        found = self.ranks(monkeypatch, [entry, end])
        assert (end.lon, end.lat) not in found

    def test_its_side_street_signal_waits_the_roads_green(self, monkeypatch):
        """The wait at R St: with the track's road, the rider waits 14th St's green (the
        along wait), not R St's as a path crossing it."""
        from dataclasses import replace

        from routemaker import junction_delay

        entry = raw(20.0, 77, 88)
        r_street = replace(
            raw(27.5, 88, 88, signal=True),
            others=(("road", False), ("road", False)),
            other_classes=("secondary", "secondary"),
        )
        end = raw(50.0, 88, 5, out_use="road", out_class="primary")
        found = self.ranks(monkeypatch, [entry, r_street, end])
        rank = junction_delay.beside_of(r_street, found)
        assert rank == junction_delay.ROAD_RANK["primary"]
        along = junction_delay.signal_wait(r_street, beside=rank)
        alone = junction_delay.signal_wait(r_street)
        assert along.seconds < alone.seconds


def roadside(pieces):
    return [True] * len(pieces)


def primary_beside(spots, timeout_s):
    return [[edge(5, ["East-West Highway"], cls="primary")] for _ in spots]


class TestClassesOf:
    """The road beside a roadside path is remembered by way id alone, and a failed ask is
    not remembered (the review of #1686)."""

    def test_a_way_is_asked_once_whatever_stretch_of_it_a_candidate_rides(self, monkeypatch):
        asked = []

        def locate(spots, timeout_s):
            asked.append(spots)
            return primary_beside(spots, timeout_s)

        monkeypatch.setattr(beside_roads, "_locate", locate)
        whole = service_pieces(use="cycleway")
        assert beside_roads.classes_of(whole, roadside(whole)) == {77: "primary"}
        # Another candidate rides only its first half: the run's middle moves, the way not.
        half = whole[:3]
        assert beside_roads.classes_of(half, roadside(half)) == {77: "primary"}
        assert len(asked) == 1

    def test_no_road_beside_is_remembered_too(self, monkeypatch):
        asked = []

        def locate(spots, timeout_s):
            asked.append(spots)
            return [[] for _ in spots]

        monkeypatch.setattr(beside_roads, "_locate", locate)
        pieces = service_pieces(use="cycleway")
        assert beside_roads.classes_of(pieces, roadside(pieces)) == {}
        assert beside_roads.classes_of(pieces, roadside(pieces)) == {}
        assert len(asked) == 1

    def test_a_failed_ask_is_not_remembered(self, monkeypatch):
        pieces = service_pieces(use="cycleway")

        def down(spots, timeout_s):
            raise OSError("down")

        monkeypatch.setattr(beside_roads, "_locate", down)
        assert beside_roads.classes_of(pieces, roadside(pieces)) == {}
        assert 77 not in beside_roads._class_cache
        monkeypatch.setattr(beside_roads, "_locate", primary_beside)
        assert beside_roads.classes_of(pieces, roadside(pieces)) == {77: "primary"}

    @pytest.mark.parametrize(
        ("error", "failures"),
        [
            (RouterUnavailable("down"), 1),
            # Slow, or a spot it will not take: the plan is kept with the plain words.
            (RouterTimedOut("slow"), 0),
            (RouterRefused(400, 171, "no edges"), 0),
        ],
    )
    @pytest.mark.parametrize("read", ["names", "classes"])
    def test_only_a_router_that_is_down_keeps_the_answer_out_of_the_cache(
        self, monkeypatch, error, failures, read
    ):
        def fail(spots, timeout_s):
            raise error

        monkeypatch.setattr(beside_roads, "_locate", fail)
        recorder = timing.Timings()
        token = timing.start(recorder)
        try:
            if read == "names":
                assert beside_roads.names_of(service_pieces()) == {}
            else:
                pieces = service_pieces(use="cycleway")
                assert beside_roads.classes_of(pieces, roadside(pieces)) == {}
        finally:
            timing.stop(token)
        assert recorder.failures == failures

    def test_an_error_answer_or_an_unanswered_spot_is_not_remembered(self, monkeypatch):
        from core import routing

        pieces = service_pieces(use="cycleway")
        # The router answers an error object, not a list of locations.
        monkeypatch.setattr(routing, "_transport", lambda url, payload, t: {"error": "busy"})
        assert beside_roads.classes_of(pieces, roadside(pieces)) == {}
        # A list too short for the spots asked: that spot is unknown, not "no road".
        monkeypatch.setattr(routing, "_transport", lambda url, payload, t: [])
        assert beside_roads.classes_of(pieces, roadside(pieces)) == {}
        assert 77 not in beside_roads._class_cache
        monkeypatch.setattr(beside_roads, "_locate", primary_beside)
        assert beside_roads.classes_of(pieces, roadside(pieces)) == {77: "primary"}

    def test_the_cache_holds_its_bound(self, monkeypatch):
        monkeypatch.setattr(beside_roads, "CLASS_CACHE_MAX", 2)
        monkeypatch.setattr(beside_roads, "_locate", primary_beside)
        for way in (1, 2, 3):
            pieces = service_pieces(way_id=way, use="cycleway")
            beside_roads.classes_of(pieces, roadside(pieces))
        assert list(beside_roads._class_cache) == [2, 3]

    def test_without_ask_only_what_is_remembered_is_answered(self, monkeypatch):
        def never(*_a):
            raise AssertionError("asked")

        monkeypatch.setattr(beside_roads, "_locate", never)
        pieces = service_pieces(use="cycleway")
        assert beside_roads.classes_of(pieces, roadside(pieces), ask=False) == {}
        beside_roads._keep_class(77, "secondary")
        assert beside_roads.classes_of(pieces, roadside(pieces), ask=False) == {77: "secondary"}


class TestClassesOfTime:
    def test_the_ask_keeps_within_the_candidates_own_deadline(self, monkeypatch):
        from core import routing

        limits = []

        def locate(spots, timeout_s):
            limits.append(timeout_s)
            return primary_beside(spots, timeout_s)

        monkeypatch.setattr(beside_roads, "_locate", locate)
        pieces = service_pieces(use="cycleway")
        # The plan has long left; the candidate 0.8 s, so a quarter of it, about 0.2 s.
        token = routing._plan_ends.set(routing.clock() + 60.0)
        try:
            deadline = routing.Deadline(routing.clock() + 0.8, 5.0)
            assert beside_roads.classes_of(pieces, roadside(pieces), deadline) == {77: "primary"}
        finally:
            routing._plan_ends.reset(token)
        assert len(limits) == 1 and 0.05 < limits[0] <= 0.2

    def test_the_most_one_call_may_take_bounds_it_too(self, monkeypatch):
        from core import routing

        limits = []

        def locate(spots, timeout_s):
            limits.append(timeout_s)
            return primary_beside(spots, timeout_s)

        monkeypatch.setattr(beside_roads, "_locate", locate)
        pieces = service_pieces(use="cycleway")
        beside_roads.classes_of(
            pieces, roadside(pieces), routing.Deadline(routing.clock() + 30, 0.3)
        )
        assert limits == [0.3]

    def test_a_candidate_out_of_time_does_not_ask(self, monkeypatch):
        from core import routing

        def never(*_a):
            raise AssertionError("asked")

        monkeypatch.setattr(beside_roads, "_locate", never)
        pieces = service_pieces(use="cycleway")
        deadline = routing.Deadline(routing.clock() + 0.1, 5.0)
        assert beside_roads.classes_of(pieces, roadside(pieces), deadline) == {}

    def test_a_router_timing_out_leaves_the_path_timed_as_before(self, monkeypatch):
        from core import routing

        def slow(url, payload, timeout):
            raise routing.RouterTimedOut("timed out")

        monkeypatch.setattr(routing, "_transport", slow)
        pieces = service_pieces(use="cycleway")
        assert beside_roads.classes_of(pieces, roadside(pieces)) == {}
        assert 77 not in beside_roads._class_cache


# The ride simulation (2026-12-24): "Cross the road", with the road's name in the router.
class TestCrossedNames:
    @staticmethod
    def pieces(heading=135.0):
        lon, lat = -77.0580, 38.9925
        return [
            Piece(1, lon - 0.0002, lat + 0.0002, 30.0, use="cycleway", heading_in=heading),
            Piece(2, lon, lat, 12.0, use="pedestrian_crossing", heading_in=heading),
            Piece(3, lon + 0.0002, lat - 0.0002, 30.0, use="cycleway", heading_in=heading),
        ]

    def test_a_crosswalk_is_named_for_the_road_across_it(self, monkeypatch):
        along = [(-77.0600, 38.9945), (-77.0560, 38.9905)]
        edges = [
            edge(8, ["Spencer Road"], cls="residential", shape=along, distance=1.0),
            edge(5, ["MD 410", "East-West Highway"], distance=3.0),
            edge(9, [], distance=0.0),
        ]
        asked = []
        monkeypatch.setattr(
            beside_roads, "_locate", lambda spots, t: asked.append(spots) or [edges]
        )
        assert beside_roads.crossed_names(self.pieces()) == {1: "East-West Highway"}
        assert asked == [[(-77.0580, 38.9925)]]

    def test_a_long_crosswalk_reaches_a_wide_roads_far_carriageway(self, monkeypatch):
        wide = [edge(5, ["East-West Highway"], distance=22.0)]
        monkeypatch.setattr(beside_roads, "_locate", lambda spots, t: [wide])
        pieces = self.pieces()
        pieces[1] = replace(pieces[1], metres=39.0)
        assert beside_roads.crossed_names(pieces) == {1: "East-West Highway"}

    def test_every_crosswalk_of_a_side_path_is_asked_about_at_once(self, monkeypatch):
        calls = []

        def locate(spots, _timeout):
            calls.append(len(spots))
            return [[edge(5, ["East-West Highway"], distance=3.0)]] * len(spots)

        monkeypatch.setattr(beside_roads, "_locate", locate)
        assert len(beside_roads.crossed_names(self.pieces() * 20)) == 20
        assert calls == [20]

    def test_none_near_or_no_answer_or_no_crosswalk_names_nothing(self, monkeypatch):
        far = [edge(5, ["East-West Highway"], distance=22.0)]
        monkeypatch.setattr(beside_roads, "_locate", lambda spots, t: [far])
        assert beside_roads.crossed_names(self.pieces()) == {}
        monkeypatch.setattr(beside_roads, "_locate", lambda spots, t: [None])
        assert beside_roads.crossed_names(self.pieces()) == {}

        def down(*_args):
            raise RouterTimedOut("slow")

        monkeypatch.setattr(beside_roads, "_locate", down)
        assert beside_roads.crossed_names(self.pieces()) == {}
        assert beside_roads.crossed_names(self.pieces()[:1]) == {}
