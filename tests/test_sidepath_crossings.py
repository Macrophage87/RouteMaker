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
) -> t.RawJunction:
    """A node at `m` metres along the route, the rider on `in_use` then `out_use`."""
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
