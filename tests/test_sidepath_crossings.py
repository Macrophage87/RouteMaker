"""The price of the crossings along a side path or a sidewalk (`routemaker.sidepath_crossings`;
the owner, 2026-12-11: "Fix those crossings"), and where it is weighed: the refine score and the
second stress figure (`core.refine.Analysis`), Fast's direct rule (`presets.fast_direct_reading`)
and the piece classes' `roadside` (`core.routing.PieceClass`)."""

from __future__ import annotations

import dataclasses

import pytest

from core import presets, refine, routing
from routemaker import sidepath_crossings as sc
from routemaker import trace_junctions as t
from routemaker.intersections import Control, Event, Movement


def junction(
    m: float,
    others: tuple = (("road", False), ("road", False)),
    classes: tuple = ("residential", "residential"),
    in_use: str = "cycleway",
    out_use: str = "cycleway",
    signal: bool = False,
    in_traversability: str | None = "both",
) -> t.RawJunction:
    """A node at `m` metres along the route, the rider on `in_use` then `out_use`, arriving
    on an edge a bicycle may ride `in_traversability` (a two-way side path unless told)."""
    return t.RawJunction(
        m=m,
        lon=-81.8 + m * 1e-5,
        lat=26.2,
        in_edge_id=None,
        in_way=1,
        out_way=2,
        movement=Movement.STRAIGHT,
        in_use=in_use,
        out_use=out_use,
        others=others,
        in_class="service_other",
        out_class="service_other",
        other_classes=classes,
        signal=signal,
        in_traversability=in_traversability,
    )


DRIVEWAY = {"others": (("driveway", False),), "classes": ("service_other",)}
UNTAGGED_SERVICE = {"others": (("road", False),), "classes": ("service_other",)}
BUSY = {"others": (("road", False), ("road", False)), "classes": ("tertiary", "tertiary")}


def always(_m: float) -> bool:
    return True


def event(m: float, cost_ft: float, crossed_tier: int | None = None) -> Event:
    return Event(
        m=m,
        lon=-81.8,
        lat=26.2,
        kind="rated",
        movement=Movement.STRAIGHT,
        control=Control.NONE,
        cost_ft=cost_ft,
        severity=None,
        reason="",
        crossed_tier=crossed_tier,
        flagged=False,
    )


class TestTheRule:
    def test_each_crossing_is_priced_by_what_it_crosses(self):
        found = sc.crossings(
            [junction(100, **DRIVEWAY), junction(200), junction(300, **BUSY)], always
        )
        assert [(c.kind, c.price_s) for c in found] == [
            (sc.DRIVEWAY, sc.DRIVEWAY_S),
            (sc.MINOR, sc.MINOR_S),
            (sc.BUSY, sc.BUSY_S),
        ]
        assert sc.DRIVEWAY_S < sc.MINOR_S < sc.BUSY_S

    def test_an_untagged_service_road_is_a_driveway(self):
        # Many shopping-centre entrances along a stroad are `highway=service` with no
        # `service=driveway`: Valhalla's `road` use in the service_other class.
        (found,) = sc.crossings([junction(100, **UNTAGGED_SERVICE)], always)
        assert found.kind == sc.DRIVEWAY

    def test_a_signal_takes_its_share(self):
        (found,) = sc.crossings([junction(100, signal=True, **BUSY)], always)
        assert found.price_s == pytest.approx(sc.BUSY_S * sc.SIGNAL_SHARE)
        node = junction(100, **BUSY)
        (read,) = sc.crossings([node], always, signals={(node.lon, node.lat)})
        assert read.signal

    def test_on_a_crosswalk_too(self):
        found = sc.crossings(
            [junction(100, in_use="pedestrian_crossing", out_use="pedestrian_crossing")], always
        )
        assert len(found) == 1

    def test_only_along_a_path(self):
        # Coming off the path onto the street, or riding the street, is no side path's crossing.
        assert not sc.crossings([junction(100, out_use="road")], always)
        assert not sc.crossings([junction(100, in_use="road", out_use="road")], always)
        # Only paths meet: a trail fork.
        assert not sc.crossings(
            [junction(100, others=(("footway", False),), classes=("service_other",))], always
        )

    def test_only_beside_a_road(self):
        # A park trail crossing a street in the open is the junction model's and the waits'.
        assert not sc.crossings([junction(100)], lambda _m: False)

    def test_a_rated_junction_is_not_priced_twice(self):
        assert not sc.crossings([junction(100, **BUSY)], always, [event(110.0, 2000.0)])
        # Too far along to be that junction: priced.
        assert sc.crossings([junction(100)], always, [event(160.0, 2000.0)])

    def test_the_junction_models_reading_of_the_crossed_road_counts(self):
        (found,) = sc.crossings([junction(100)], always, [event(100.0, 0.0, crossed_tier=3)])
        assert found.kind == sc.BUSY

    def test_close_nodes_are_one_crossing_at_the_dearer_price(self):
        found = sc.crossings([junction(100, **DRIVEWAY), junction(108)], always)
        assert [(c.kind, c.price_s) for c in found] == [(sc.MINOR, sc.MINOR_S)]

    def test_beside_reads_path_pieces_near_the_node(self):
        beside = sc.beside_reader(
            [
                (100.0, "cycleway", True),
                (20.0, "pedestrian_crossing", False),
                (500.0, "road", False),
            ]
        )
        assert beside(110.0)
        assert beside(125.0)
        assert not beside(300.0)
        # A crosswalk beside nothing does not make a side path.
        assert not sc.beside_reader([(20.0, "pedestrian_crossing", True)])(10.0)

    def test_summary(self):
        found = sc.crossings(
            [junction(100, **DRIVEWAY), junction(200), junction(300, signal=True, **BUSY)], always
        )
        assert sc.summary(found) == {
            "count": 3,
            "by_kind": {"driveway": 1, "minor": 1, "busy": 1},
            "signalled": 1,
            "price_s": sc.DRIVEWAY_S + sc.MINOR_S + sc.BUSY_S * sc.SIGNAL_SHARE,
        }


def ranked(*nodes: t.RawJunction, road: str = "primary") -> dict:
    """`beside_ranks`' answer: each node's path runs beside a road of class `road`."""
    from routemaker.junction_delay import ROAD_RANK

    return {(n.lon, n.lat): ROAD_RANK[road] for n in nodes}


SECONDARY = {"others": (("road", False), ("road", False)), "classes": ("secondary", "secondary")}
PRIMARY = {"others": (("road", False), ("road", False)), "classes": ("primary", "primary")}


def track(m: float, **kwargs) -> t.RawJunction:
    """A node of a one-way roadside track (14th St NW's, `oneway=yes`), ridden its way."""
    return junction(m, in_traversability="forward", **kwargs)


class TestOnTheRoadsRightOfWay:
    """The owner, 2026-12-13, on Fast keeping him off the 14th St NW cycle tracks "for no
    reason": a side street crossed from a one-way track that takes its road's priority (#1686,
    `routing.beside_ranks`) costs no more than it costs a rider in that road, which is nothing
    here. A two-way side path keeps #1638's price."""

    def test_a_side_street_quieter_than_the_road_beside_is_not_priced(self):
        nodes = [track(100), track(200, **BUSY), track(300, signal=True, **SECONDARY)]
        tally: dict = {}
        assert not sc.crossings(nodes, always, tally=tally, beside_rank=ranked(*nodes))
        assert tally["with_road"] == 3
        # Without the road beside: priced as before.
        assert len(sc.crossings(nodes, always)) == 3

    def test_a_side_street_as_busy_as_the_road_beside_keeps_its_price(self):
        # U St NW (primary) across 14th St NW's track (beside a primary road).
        node = track(100, signal=True, **PRIMARY)
        (found,) = sc.crossings([node], always, beside_rank=ranked(node))
        assert found.price_s == pytest.approx(sc.BUSY_S * sc.SIGNAL_SHARE)
        # A tertiary crossing beside a residential street is busier than it: priced too.
        busy = track(200, **BUSY)
        assert sc.crossings([busy], always, beside_rank=ranked(busy, road="residential"))

    def test_a_driveway_keeps_its_price(self):
        node = track(100, **DRIVEWAY)
        (found,) = sc.crossings([node], always, beside_rank=ranked(node))
        assert found.kind == sc.DRIVEWAY

    def test_a_path_whose_road_is_not_read_keeps_its_price(self):
        node, other = track(100), track(200)
        found = sc.crossings([node, other], always, beside_rank=ranked(other))
        assert [c.m for c in found] == [100]

    def test_a_crosswalk_stub_keeps_its_price(self):
        # Only a rider arriving on the path itself takes its road's rank (`beside_ranks`).
        node = track(100, in_use="pedestrian_crossing", out_use="pedestrian_crossing")
        assert sc.crossings([node], always, beside_rank=ranked(node))

    def test_a_two_way_side_path_keeps_its_price(self):
        """A rider against the road's traffic on a two-way path is where a driver turning in
        does not look (#1638): the road's right of way does not spare that hook."""
        node = junction(100, **SECONDARY)
        assert node.in_traversability == "both"
        assert sc.crossings([node], always, beside_rank=ranked(node))

    def test_a_path_whose_way_of_riding_is_not_read_keeps_its_price(self):
        node = junction(100, in_traversability=None)
        assert sc.crossings([node], always, beside_rank=ranked(node))

    def test_a_one_way_track_ridden_backward_is_still_one_way(self):
        node = junction(100, in_traversability="backward")
        assert not sc.crossings([node], always, beside_rank=ranked(node))

    def test_the_route_passes_its_ranks_on(self):
        pieces = [routing.Piece(10, -81.8, 26.2, 400.0, use="cycleway")]
        classes = [routing.PieceClass("1", "path", roadside=True)]
        nodes = [track(100), track(200, **DRIVEWAY), track(300, **PRIMARY)]
        found = routing.sidepath_crossings_of(nodes, pieces, classes, [], beside=ranked(*nodes))
        assert [c.kind for c in found] == [sc.DRIVEWAY, sc.BUSY]

    def naples(self, node) -> list:
        pieces, classes, raws = [], [], []
        for i in range(40):
            pieces.append(routing.Piece(10, -81.8, 26.2, 100.0, use="cycleway"))
            classes.append(routing.PieceClass("2", "path", roadside=True))
            raws.append(node(100.0 * (i + 1), **({} if i % 4 == 3 else DRIVEWAY)))
        return routing.sidepath_crossings_of(raws, pieces, classes, [], beside=ranked(*raws))

    def test_naples_side_path_keeps_its_whole_price(self):
        """#1638's Naples side path is two-way: with its road read beside it, its 30
        driveways and its 10 side streets all keep their price."""
        found = self.naples(junction)
        assert len(found) == 40
        assert sum(c.price_s for c in found) == pytest.approx(30 * sc.DRIVEWAY_S + 10 * sc.MINOR_S)

    def test_a_one_way_track_beside_it_keeps_its_driveways(self):
        found = self.naples(track)
        assert sum(c.price_s for c in found) == pytest.approx(30 * sc.DRIVEWAY_S)


class TestOnTheRoute:
    def test_naples_like_side_path_is_priced(self):
        """A side path with a driveway every 100 m and a street every 400 m, as beside Tamiami
        Trail North: every crossing counts, where before none did."""
        pieces, classes, raws = [], [], []
        for i in range(40):
            pieces.append(routing.Piece(10, -81.8, 26.2, 100.0, use="cycleway"))
            classes.append(routing.PieceClass("2", "path", roadside=True))
            raws.append(junction(100.0 * (i + 1), **({} if i % 4 == 3 else DRIVEWAY)))
        found = routing.sidepath_crossings_of(raws, pieces, classes, [])
        assert len(found) == 40
        assert sum(c.price_s for c in found) == pytest.approx(30 * sc.DRIVEWAY_S + 10 * sc.MINOR_S)
        # The same path not beside a road (a park trail): nothing.
        calm = [routing.PieceClass("2", "path") for _ in classes]
        assert not routing.sidepath_crossings_of(raws, pieces, calm, [])

    def test_a_ridden_sidewalk_is_beside_a_road(self):
        pieces = [routing.Piece(10, -81.8, 26.2, 100.0, use="sidewalk")]
        classes = [routing.PieceClass("4", "none", sidewalk=True)]
        assert routing.sidepath_crossings_of(
            [junction(50, in_use="sidewalk", out_use="sidewalk")], pieces, classes, None
        )

    def test_a_zero_says_which_test_dropped_the_nodes(self):
        """r7, group D: Fort Myers and Naples counted 0 and nothing said why. The answer's
        `seen` tells a path not read as beside a road from one with no crossing nodes."""
        pieces = [routing.Piece(10, -81.8, 26.2, 100.0, use="footway") for _ in range(10)]
        raws = [junction(100.0 * (i + 1), in_use="footway", out_use="footway") for i in range(9)]
        tally: dict = {}
        calm = [routing.PieceClass("2", "none") for _ in pieces]
        found = routing.sidepath_crossings_of(raws, pieces, calm, [], tally)
        assert sc.summary(found, tally) == {
            "count": 0,
            "by_kind": {"driveway": 0, "minor": 0, "busy": 0},
            "signalled": 0,
            "price_s": 0,
            "seen": {
                "path_nodes": 9,
                "crossed": 9,
                "not_beside": 9,
                "with_road": 0,
                "rated": 0,
                "merged": 0,
                "beside_m": 0,
            },
        }
        beside = [routing.PieceClass("2", "none", roadside=True) for _ in pieces]
        rated = [event(300.0, 1000.0)]
        tally = {}
        found = routing.sidepath_crossings_of(raws, pieces, beside, rated, tally)
        seen = sc.summary(found, tally)["seen"]
        assert len(found) == 8
        assert seen == {
            "path_nodes": 9,
            "crossed": 9,
            "not_beside": 0,
            "with_road": 0,
            "rated": 1,
            "merged": 0,
            "beside_m": 1000,
        }
        # Without a tally the summary is as it was.
        assert "seen" not in sc.summary(found)

    def test_piece_class_keeps_roadside_through_a_copy(self):
        import copy
        import pickle

        cls = routing.PieceClass("2", "path", roadside=True)
        assert pickle.loads(pickle.dumps(cls)).roadside
        assert copy.deepcopy(cls).roadside
        assert not routing.PieceClass("2", "path").roadside


class TestWeighed:
    def read(self, crossing_s: float = 0.0) -> refine.Analysis:
        return refine.Analysis(
            length_m=5000.0,
            cost_s=1000.0,
            exposure_m=0.0,
            climb_m=0.0,
            pieces=[],
            classes=[],
            events=[],
            sidepath_crossing_s=crossing_s,
            sidepath_crossing_m=crossing_s * 5.0,
        )

    def ctx(self, weight: float) -> refine.Context:
        return refine.Context(
            variant="standard",
            request={},
            costing={"bicycle": {"cycling_speed": 18.0}},
            when="weekday_offpeak",
            deadline=routing.Deadline(1e12, 10.0),
            traces={},
            points=[],
            roadway_only=False,
            with_facility=True,
            group=False,
            rate=0.0,
            weight=weight,
            quiet_cost=0.44,
        )

    @pytest.mark.parametrize("weight", [refine.intersection_weight(0), 1.0])
    def test_the_score_counts_it_at_every_slider_position(self, weight):
        ctx = self.ctx(weight)
        added = self.read(100.0).score(ctx) - self.read().score(ctx)
        assert added == pytest.approx(refine.QUIET_COST_FACTOR * 100.0)

    def test_the_second_figure_counts_it(self):
        assert self.read(100.0).second_m - self.read().second_m == pytest.approx(500.0)
        ctx = dataclasses.replace(self.ctx(1.0), maxcalm=True)
        assert refine.calmer(self.read(), self.read(100.0), ctx)


class TestFastDirect:
    def answer(self, duration_s: float, crossing_s: float | None) -> dict:
        body = {
            "duration_s": duration_s,
            "stress_spans": [{"from_m": 0, "to_m": 5000, "tier": 2}],
        }
        if crossing_s is not None:
            body["sidepath_crossings"] = {"count": 10, "price_s": crossing_s}
        return body

    def test_a_road_route_saves_the_side_paths_crossings(self):
        own = self.answer(1000.0, 150.0)
        direct = self.answer(980.0, 0.0)
        read = presets.fast_direct_reading(direct, own)
        # 20 s quicker alone does not save the minute; with the crossings left it does.
        assert read["crossings_s"] == 150.0
        assert read["saved_s"] == pytest.approx(170.0)
        assert read["wins"]
        assert not presets.fast_direct_reading(self.answer(980.0, None), self.answer(1000.0, None))[
            "wins"
        ]


@pytest.fixture
def florida_sidewalk(segment_schemas):
    """Three ways along one parallel: a road with a rater's row, a sidewalk a rater's row rates
    a side path (`sidewalks.SIDEPATH`: trail class, not drawn, so `roadside` false, and no
    "sidewalk" of the route line's), and a drawn park trail not beside a road."""
    from django.db import connection

    live, _staging = segment_schemas
    rows = [
        (101, 3, False, "road", "r0", [(-81.80, 26.2), (-81.79, 26.2)]),
        (202, 2, True, "hidden", "r1", [(-81.79, 26.2), (-81.78, 26.2)]),
        (303, 1, True, "road", None, [(-81.78, 26.2), (-81.77, 26.2)]),
    ]
    with connection.cursor() as cursor:
        for way, tier, trail, map_class, row, line in rows:
            wkt = "LINESTRING(" + ", ".join(f"{lon} {lat}" for lon, lat in line) + ")"
            cursor.execute(
                f"INSERT INTO {live}.segment (osm_way_id, ordinal, geometry, stress_tier, "
                "stress_rule, is_trail_class, map_class, stress_adjustment_id, roadside) "
                "VALUES (%s, 0, ST_GeomFromText(%s, 4326), %s, 'test', %s, %s, %s, false)",
                [way, wkt, tier, trail, map_class, row],
            )
    return live


@pytest.mark.django_db
class TestARatedSidewalkIsBesideARoad:
    """r7, group D (Fast, Trailmaxxing, Cargo, Tandem): 5 to 15 km of side path around Fort
    Myers and Naples counted 0 crossings. They are sidewalks a rater's row rates side paths."""

    def pieces(self):
        return [
            routing.Piece(101, -81.795, 26.2, 1000.0, use="road"),
            routing.Piece(202, -81.785, 26.2, 1000.0, use="footway"),
            routing.Piece(303, -81.775, 26.2, 1000.0, use="cycleway"),
        ]

    def test_the_class_says_so(self, florida_sidewalk):
        classes = routing.classify(self.pieces(), "weekday_offpeak")
        assert [c.roadside for c in classes] == [False, True, False]
        # It is still not drawn as concrete: a rater's side path is a path.
        assert [c.sidewalk for c in classes] == [False, False, False]

    def test_its_crossings_are_counted_and_priced(self, florida_sidewalk):
        pieces = self.pieces()
        classes = routing.classify(pieces, "weekday_offpeak")
        footway = {"in_use": "footway", "out_use": "footway"}
        crosswalk = {"in_use": "pedestrian_crossing", "out_use": "pedestrian_crossing"}
        raws = [
            # On the road: never a side path's crossing.
            junction(500.0, in_use="road", out_use="road"),
            # Along the sidewalk: two driveways sharing a node with it, and a side street
            # crossed on a crosswalk stub (the node is on the stub).
            junction(1200.0, **DRIVEWAY, **footway),
            junction(1500.0, **crosswalk),
            junction(1800.0, **DRIVEWAY, **footway),
            # The park trail crossing a street in the open: left to the junction model.
            junction(2500.0),
        ]
        tally: dict = {}
        found = routing.sidepath_crossings_of(raws, pieces, classes, [], tally)
        assert [(c.m, c.kind) for c in found] == [
            (1200.0, sc.DRIVEWAY),
            (1500.0, sc.MINOR),
            (1800.0, sc.DRIVEWAY),
        ]
        assert sum(c.price_s for c in found) == pytest.approx(2 * sc.DRIVEWAY_S + sc.MINOR_S)
        assert tally["not_beside"] == 1 and tally["beside_m"] == pytest.approx(1000.0)
