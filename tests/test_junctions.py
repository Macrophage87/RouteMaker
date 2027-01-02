"""What is at each junction of a route (`core.junctions`): the roads and the
right of way from the router's `/locate`, the stress of each road from the
segment table, and the events the model makes of them (OWNER-DECISIONS items
165 to 172, 185).

The `/locate` answers here are cut down from what the live standard router
returned on 2026-10-02 at the junctions the round-1 review named (Rockville
Pike past its turn channel, 16th St NW past an inbound-only merge, Blair Circle
with a signal on the merging approach), keeping the fields this module reads:
`edge_id`, `percent_along`, `heading`, `correlated_lon/lat`, and of `edge` its
`end_node`, `classification`, `access.car` and the stop, yield and signal
flags; of `edge_info` the `way_id` and `names`; and the node list.

The segment table is real, because the road query is a PostGIS one.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from django.db import connection

from core import junctions, segment_info
from routemaker import intersections as model
from routemaker.intersections import Control, Movement, Road
from routemaker.trace_junctions import PATH_USES, RawJunction

db = pytest.mark.django_db(transaction=True)

LON, LAT = -77.0, 38.9


def edge(
    edge_id,
    way,
    end_node,
    along,
    heading,
    *,
    car=True,
    bus=None,
    use="road",
    link=False,
    names=(),
    signal=False,
    stop=False,
    yld=False,
    at=(LON, LAT),
    distance=0.0,
    cycle_lane="none",
):
    """One `/locate` edge entry. `along` 1.0 is an edge arriving at the node
    (its end node is the node), 0.0 one leaving it."""
    return {
        "edge_id": {"value": edge_id},
        "percent_along": along,
        "heading": heading,
        "distance": distance,
        "correlated_lon": at[0],
        "correlated_lat": at[1],
        "edge": {
            "end_node": {"value": end_node},
            "classification": {"use": use, "link": link},
            "access": {"car": car, **({} if bus is None else {"bus": bus})},
            "traffic_signal": signal,
            "stop_sign": stop,
            "yield_sign": yld,
            "cycle_lane": cycle_lane,
        },
        "edge_info": {"way_id": way, "names": list(names)},
    }


def node(node_id, signal=False, at=(LON, LAT)):
    return {"node_id": {"value": node_id}, "traffic_signal": signal, "lon": at[0], "lat": at[1]}


def answer(edges, nodes=()):
    return {"edges": list(edges), "nodes": list(nodes)}


def encode6(points) -> str:
    """Valhalla's precision-6 polyline of [(lon, lat), ...]."""
    out, last = [], (0, 0)
    for lon, lat in points:
        here = (round(lat * 1e6), round(lon * 1e6))
        for value, before in zip(here, last, strict=True):
            delta = value - before
            delta = ~(delta << 1) if delta < 0 else delta << 1
            while delta >= 0x20:
                out.append(chr((0x20 | (delta & 0x1F)) + 63))
                delta >>= 5
            out.append(chr(delta + 63))
        last = here
    return "".join(out)


def shaped(entry, begin, end, forward=True):
    """An edge with its way's shape: from `begin` to `end` for the edge's own
    direction (stored the other way round when `forward` is false)."""
    points = [begin, end] if forward else [end, begin]
    entry["edge_info"]["shape"] = encode6(points)
    entry["edge"]["forward"] = forward
    return entry


def raw(**fields) -> RawJunction:
    base = {
        "m": 100.0,
        "lon": LON,
        "lat": LAT,
        "in_edge_id": 1,
        "in_way": 10,
        "out_way": 10,
        "movement": Movement.STRAIGHT,
        "in_use": "road",
        "out_use": "road",
        "others": (("road", False), ("road", False)),
        "in_class": "residential",
        "out_class": "residential",
        "other_classes": ("primary", "primary"),
        "out_edge_id": 2,
        "in_heading": 90.0,
        "out_heading": 90.0,
    }
    return RawJunction(**(base | fields))


# A quiet street (way 10) running west to east through the node N=100, and a
# two-way arterial (way 20) north to south through it.
N = 100


def crossroads(**flags):
    """The rider east along way 10 across way 20. `flags` puts stop or signal
    flags on the arriving edges: in=..., north=..., south=..."""
    f = {k: dict(v) for k, v in flags.items()}
    return answer(
        [
            edge(1, 10, N, 1.0, 90.0, **f.get("in", {})),  # arriving from the west
            edge(3, 10, 900, 0.0, 270.0),  # leaving west
            edge(2, 10, 901, 0.0, 90.0),  # leaving east (the route's way out)
            edge(4, 10, N, 1.0, 270.0, **f.get("east", {})),  # arriving from the east
            edge(5, 20, 902, 0.0, 0.0, names=["Main St"]),  # leaving north
            edge(6, 20, N, 1.0, 180.0, names=["Main St"], **f.get("north", {})),
            edge(7, 20, 903, 0.0, 180.0, names=["Main St"]),  # leaving south
            edge(8, 20, N, 1.0, 0.0, names=["Main St"], **f.get("south", {})),
        ],
        [node(N)],
    )


class TestTheNode:
    def test_the_arms_and_which_is_the_riders(self) -> None:
        found = junctions.node_from_locate(crossroads(), raw())
        assert found is not None
        assert {(a.way_id, a.heading) for a in found.arms} == {
            (10, 270.0),
            (10, 90.0),
            (20, 0.0),
            (20, 180.0),
        }
        assert (found.in_arm.way_id, found.in_arm.heading) == (10, 270.0)
        assert (found.out_arm.way_id, found.out_arm.heading) == (10, 90.0)
        assert all(a.into and a.out_of for a in found.arms), "every arm is two-way"

    def test_an_answer_without_the_riders_edge_is_another_node(self) -> None:
        """Review r1, B2a: then nothing in it is this junction's."""
        assert junctions.node_from_locate(crossroads(), raw(in_edge_id=77)) is None
        assert junctions.node_from_locate({}, raw()) is None
        assert junctions.node_from_locate(crossroads(), raw(in_edge_id=None)) is None

    def test_the_riders_edge_must_arrive_at_the_node(self) -> None:
        """Found leaving a node, the in-edge is at its other end: not this node."""
        leaving = answer([edge(1, 10, 900, 0.0, 90.0)], [node(N)])
        assert junctions.node_from_locate(leaving, raw()) is None

    def test_a_node_on_two_levels_of_the_hierarchy_is_one_node(self) -> None:
        """Measured on Rockville Pike at Dodge St: the primary road's edges end at
        the level 0 node and the tertiary cross street's at the level 1 node, at
        one point, both listed by /locate."""
        level0, level1 = 1361068448456, 340074540657
        found = junctions.node_from_locate(
            answer(
                [
                    edge(1, 10, level0, 1.0, 132.0),
                    edge(2, 11, 905, 0.0, 132.3),
                    edge(5, 20, 906, 0.0, 29.4, names=["Dodge Street"]),
                    edge(6, 20, level1, 1.0, 209.4, names=["Dodge Street"], signal=True),
                    edge(7, 21, 907, 0.0, 205.1, names=["Richard Montgomery Drive"]),
                    edge(8, 21, level1, 1.0, 25.1, names=["Richard Montgomery Drive"]),
                ],
                [node(level0, signal=True), node(level1, signal=True)],
            ),
            raw(in_heading=132.0, out_heading=132.3, out_way=11),
        )
        assert {a.way_id for a in found.others} == {20, 21}
        assert next(a for a in found.others if a.way_id == 20).signal

    def test_a_neighbouring_node_inside_the_radius_is_not_this_one(self) -> None:
        """Measured at Blair Circle: with a 1 m radius /locate also listed a node
        4.6 m away and its arriving edges, one with a signal. They are not here."""
        near = (LON + 0.00004, LAT + 0.00003)
        found = junctions.node_from_locate(
            answer(
                [
                    edge(1, 10, N, 1.0, 90.0),
                    edge(2, 10, 901, 0.0, 90.0),
                    edge(9, 30, 555, 1.0, 88.5, signal=True, at=near, distance=4.6),
                    edge(10, 31, 555, 1.0, 1.2, at=near, distance=4.6),
                    edge(11, 32, 556, 0.0, 200.0, at=near, distance=4.6),
                ],
                [node(N), node(555, at=near)],
            ),
            raw(),
        )
        assert {a.way_id for a in found.arms} == {10}
        assert junctions.control_of(found) is Control.NONE

    def test_a_one_way_arm_can_be_driven_one_way_only(self) -> None:
        found = junctions.node_from_locate(
            answer(
                [
                    edge(1, 10, N, 1.0, 0.0),
                    edge(2, 11, 901, 0.0, 13.3),
                    # Arriving only: a one-way merging in.
                    edge(9, 12, N, 1.0, 166.4),
                    # The reverse of the in-edge: two-way.
                    edge(3, 10, 900, 0.0, 180.0),
                ],
                [node(N)],
            ),
            raw(in_heading=0.0, out_heading=13.3, out_way=11),
        )
        merge = next(a for a in found.arms if a.way_id == 12)
        assert merge.into and not merge.out_of
        assert found.in_arm.into and found.in_arm.out_of

    def test_a_car_free_edge_drives_nothing(self) -> None:
        found = junctions.node_from_locate(
            answer(
                [
                    edge(1, 10, N, 1.0, 90.0),
                    edge(2, 10, 901, 0.0, 90.0),
                    edge(9, 40, 902, 0.0, 0.0, car=False, use="cycleway"),
                ],
                [node(N)],
            ),
            raw(),
        )
        path = next(a for a in found.arms if a.way_id == 40)
        assert not path.into and not path.out_of and not path.is_road
        # A road closed to cars (its use still "road") is not a road crossed.
        closed = junctions.node_from_locate(
            answer(
                [
                    edge(1, 10, N, 1.0, 90.0),
                    edge(2, 10, 901, 0.0, 90.0),
                    edge(9, 41, 902, 0.0, 0.0, car=False),
                    edge(8, 41, N, 1.0, 0.0, car=False),
                ],
                [node(N)],
            ),
            raw(),
        )
        assert not next(a for a in closed.arms if a.way_id == 41).is_road

    def test_a_bus_road_is_a_road_crossed(self) -> None:
        # FOLLOWUP-BUS-ROADS: closed to cars, open to buses (Exchange Ave and
        # Fayette St in Baltimore, Neabsco Stream Dr); buses are motor traffic.
        found = junctions.node_from_locate(
            answer(
                [
                    edge(1, 10, N, 1.0, 90.0),
                    edge(2, 10, 901, 0.0, 90.0),
                    edge(9, 42, 902, 0.0, 0.0, car=False, bus=True),
                    edge(8, 42, N, 1.0, 180.0, car=False, bus=True),
                ],
                [node(N)],
            ),
            raw(),
        )
        bus_road = next(a for a in found.arms if a.way_id == 42)
        assert bus_road.into and bus_road.out_of and bus_road.is_road
        # Bus access alone in one direction drives that direction only.
        one_way = junctions.node_from_locate(
            answer(
                [
                    edge(1, 10, N, 1.0, 90.0),
                    edge(2, 10, 901, 0.0, 90.0),
                    edge(9, 43, 902, 0.0, 0.0, car=False, bus=False),
                    edge(8, 43, N, 1.0, 180.0, car=False, bus=True),
                ],
                [node(N)],
            ),
            raw(),
        )
        arm = next(a for a in one_way.arms if a.way_id == 43)
        assert arm.into and not arm.out_of

    def test_the_way_out_by_its_way_and_heading_when_its_edge_is_missing(self) -> None:
        found = junctions.node_from_locate(
            crossroads(), raw(out_edge_id=None, out_way=20, out_heading=5.0)
        )
        assert (found.out_arm.way_id, found.out_arm.heading) == (20, 0.0)


class TestSides:
    def test_a_crossroads_has_the_cross_road_on_both_sides(self) -> None:
        found = junctions.node_from_locate(crossroads(), raw())
        left, right = junctions.sides(found, raw())
        assert [a.heading for a in left] == [0.0]
        assert [a.heading for a in right] == [180.0]
        one, other = junctions.crossing_sides(found, raw())
        assert {a.way_id for a in one + other} == {20}

    def test_a_side_road_on_one_side_is_not_crossed(self) -> None:
        """A T-junction: the rider on the through road crosses nothing."""
        tee = answer(
            [
                edge(1, 10, N, 1.0, 90.0),
                edge(2, 10, 901, 0.0, 90.0),
                edge(5, 20, 902, 0.0, 180.0),
                edge(8, 20, N, 1.0, 0.0),
            ],
            [node(N)],
        )
        found = junctions.node_from_locate(tee, raw())
        assert junctions.crossing_sides(found, raw()) is None

    def test_a_left_turn_crosses_what_is_on_its_right(self) -> None:
        found = junctions.node_from_locate(
            crossroads(), raw(movement=Movement.LEFT, out_edge_id=5, out_way=20, out_heading=0.0)
        )
        one, other = junctions.crossing_sides(
            found, raw(movement=Movement.LEFT, out_edge_id=5, out_way=20, out_heading=0.0)
        )
        # Ahead (way 10 east) and the far side (way 20 south).
        assert {(a.way_id, a.heading) for a in one} == {(10, 90.0), (20, 180.0)}
        assert other == []

    def test_a_right_turn_crosses_nothing(self) -> None:
        right = raw(movement=Movement.RIGHT, out_edge_id=7, out_way=20, out_heading=180.0)
        found = junctions.node_from_locate(crossroads(), right)
        assert junctions.crossing_sides(found, right) is None
        # Not even a road between the way out and the way in (south-west).
        five = crossroads()
        five["edges"] += [edge(12, 60, 905, 0.0, 225.0), edge(13, 60, N, 1.0, 45.0)]
        found = junctions.node_from_locate(five, right)
        left, beside = junctions.sides(found, right)
        assert [a.way_id for a in beside] == [60]
        assert junctions.crossing_sides(found, right) is None

    def test_turn_channels_and_ramps_are_never_crossed_roads(self) -> None:
        """Review r1, B1: Rockville Pike past its turn channel (measured)."""
        pike = answer(
            [
                edge(1, 10, N, 1.0, 112.3, use="turn_channel", link=True),
                edge(2, 11, 901, 0.0, 124.7, names=["Rockville Pike"]),
                edge(9, 11, N, 1.0, 130.7, names=["Rockville Pike"]),
                edge(12, 13, 909, 0.0, 300.0, use="ramp", link=True),
                edge(13, 13, N, 1.0, 290.0, use="ramp", link=True),
            ],
            [node(N)],
        )
        at = raw(in_heading=112.3, out_heading=124.7, out_way=11)
        found = junctions.node_from_locate(pike, at)
        assert all(not a.is_road for a in found.others if a.way_id == 13)
        assert any(a.is_link for a in found.others)


class TestControl:
    def test_a_signal_at_the_node(self) -> None:
        found = junctions.node_from_locate(
            answer(crossroads()["edges"], [node(N, signal=True)]), raw()
        )
        assert junctions.control_of(found) is Control.SIGNAL

    def test_a_signal_on_the_riders_approach(self) -> None:
        found = junctions.node_from_locate(crossroads(**{"in": {"signal": True}}), raw())
        assert junctions.control_of(found) is Control.SIGNAL

    def test_a_signal_on_a_cross_approach_is_a_signal(self) -> None:
        """Review r1, B2c: Blair Circle, the signal on the merging approach."""
        found = junctions.node_from_locate(crossroads(north={"signal": True}), raw())
        assert junctions.control_of(found) is Control.SIGNAL

    def test_a_stop_on_the_riders_approach(self) -> None:
        found = junctions.node_from_locate(crossroads(**{"in": {"stop": True}}), raw())
        assert junctions.control_of(found) is Control.STOP
        yielding = junctions.node_from_locate(crossroads(**{"in": {"yld": True}}), raw())
        assert junctions.control_of(yielding) is Control.STOP

    def test_a_stop_for_the_cross_traffic(self) -> None:
        found = junctions.node_from_locate(crossroads(north={"stop": True}), raw())
        assert junctions.control_of(found) is Control.CROSS_STOP

    def test_stops_on_both(self) -> None:
        found = junctions.node_from_locate(
            crossroads(**{"in": {"stop": True}, "south": {"yld": True}}), raw()
        )
        assert junctions.control_of(found) is Control.ALL_STOP

    def test_oncoming_traffic_on_the_riders_road_is_not_cross_traffic(self) -> None:
        found = junctions.node_from_locate(crossroads(east={"stop": True}), raw())
        assert junctions.control_of(found) is Control.NONE

    def test_a_turn_off_a_two_way_stop_is_not_an_all_way_stop(self) -> None:
        """The far arm of the rider's own road stays among the other arms on a
        turn; its stop sign is the oncoming traffic's on the same stopped road,
        not the cross traffic's."""
        left = raw(movement=Movement.LEFT, out_edge_id=5, out_way=20, out_heading=0.0)
        found = junctions.node_from_locate(
            crossroads(**{"in": {"stop": True}, "east": {"stop": True}}), left
        )
        assert junctions.control_of(found) is Control.STOP
        # The cross traffic stopping too still is.
        all_way = junctions.node_from_locate(
            crossroads(**{"in": {"stop": True}, "east": {"stop": True}, "south": {"stop": True}}),
            left,
        )
        assert junctions.control_of(all_way) is Control.ALL_STOP

    def test_a_leaving_edges_flags_are_its_far_ends(self) -> None:
        """Review r1, B2b: an outbound edge's stop flag is at the next node."""
        base = crossroads()
        for e in base["edges"]:
            if e["percent_along"] == 0.0:
                e["edge"]["stop_sign"] = True
                e["edge"]["traffic_signal"] = True
        found = junctions.node_from_locate(base, raw())
        assert junctions.control_of(found) is Control.NONE

    def test_no_node_no_control(self) -> None:
        assert junctions.control_of(None) is Control.NONE


# Points up the arms of the crossroads, metres from the node N: north along
# way 20, west along way 10 (the rider's approach).
def north(m: float) -> tuple[float, float]:
    return (LON, LAT + m / 111_195.0)


def west(m: float) -> tuple[float, float]:
    return (LON - m / (111_195.0 * 0.7782), LAT)


def approach_node(**flags):
    """The crossroads with the shapes of its arms: way 20's arms are 10 m long
    to the north and the south, way 10's 40 m to the west and east."""
    built = crossroads(**flags)
    south = (LON, LAT - 10 / 111_195.0)
    east = (LON + 40 / (111_195.0 * 0.7782), LAT)
    ends = {
        1: (west(40), (LON, LAT)),
        3: ((LON, LAT), west(40)),
        2: ((LON, LAT), east),
        4: (east, (LON, LAT)),
        5: ((LON, LAT), north(10)),
        6: (north(10), (LON, LAT)),
        7: ((LON, LAT), south),
        8: (south, (LON, LAT)),
    }
    for e in built["edges"]:
        shaped(e, *ends[e["edge_id"]["value"]])
    return built


def approach_raw(**fields):
    return raw(**fields)


def approach_around(
    *,
    north_at=10.0,
    flag="signal",
    names=("Main St",),
    way=20,
    use="road",
    back=False,
    back_flag="stop",
    signal_node_at=None,
):
    """The answer around the node: its own edges, the stop-line edge arriving
    `north_at` m up way 20 from 30 m beyond it with `flag`, and, with `back`,
    the rider's own edge before the in-edge arriving 16 m up way 10's west arm
    (the in-edge is 40 m long, so the rider's earlier edge is shortened to 16 m
    here) with `back_flag`."""
    built = approach_node()
    beyond = north(north_at + 30.0)
    line = edge(
        20, way, 920, 1.0, 180.0, names=list(names), use=use, **{flag: True} if flag else {}
    )
    built["edges"].append(shaped(line, beyond, north(north_at)))
    # The arm's own edges reach north_at.
    for e in built["edges"]:
        if e["edge_id"]["value"] == 5:
            shaped(e, (LON, LAT), north(north_at))
        if e["edge_id"]["value"] == 6:
            shaped(e, north(north_at), (LON, LAT))
    if back:
        mine = edge(30, 10, 930, 1.0, 90.0, **{back_flag: True})
        built["edges"].append(shaped(mine, west(60), west(16)))
        for e in built["edges"]:
            if e["edge_id"]["value"] == 1:
                shaped(e, west(16), (LON, LAT))
    if signal_node_at is not None:
        built["nodes"].append(node(921, signal=True, at=north(signal_node_at)))
    return built


class TestApproaches:
    """Review r2, blocker: OSM puts the signal on the stop-line nodes 7-30 m
    before the junction, and the router flags the edge that ends there."""

    def control(self, around, junction=None):
        junction = junction or approach_raw()
        found = junctions.node_from_locate(around, junction, around)
        return junctions.control_of(found)

    def test_a_signal_on_a_cross_roads_stop_line_is_the_junctions(self) -> None:
        assert self.control(approach_around(north_at=10.0)) is Control.SIGNAL
        # Up to about 100 ft, and no farther.
        assert self.control(approach_around(north_at=29.0)) is Control.SIGNAL
        assert self.control(approach_around(north_at=31.0)) is Control.NONE

    def test_walked_along_the_road_past_a_node_on_the_way(self) -> None:
        """A crosswalk node at 8 m and the stop line at 22 m."""
        around = approach_around(north_at=8.0, flag=None)
        stop_line = edge(21, 20, 921, 1.0, 180.0, names=["Main St"], signal=True)
        around["edges"].append(shaped(stop_line, north(50.0), north(22.0)))
        # The 8 m node to the 22 m one: the edge arriving at 8 m from 38 m is
        # replaced by one from 22 m.
        for e in around["edges"]:
            if e["edge_id"]["value"] == 20:
                shaped(e, north(22.0), north(8.0))
        assert self.control(around) is Control.SIGNAL

    def test_a_signal_node_on_the_arm(self) -> None:
        """A stop-line signal node on the arm, with nothing else there, is the
        junction's. (This test used to stand for any signal node on the arm;
        since hunt J2 a crosswalk's signal is the junction's only where no
        other road's junction is nearer it: see the two tests below.)"""
        around = approach_around(north_at=12.0, flag=None, signal_node_at=12.0)
        assert self.control(around) is Control.SIGNAL
        # So is the junction's own signalised crosswalk there.
        crosswalk = approach_around(north_at=12.0, flag=None, signal_node_at=12.0)
        walk = edge(40, 99, 921, 1.0, 270.0, use="footway", car=False)
        crosswalk["edges"].append(shaped(walk, (LON + 0.0002, north(12.0)[1]), north(12.0)))
        assert self.control(crosswalk) is Control.SIGNAL

    @staticmethod
    def k_st_crosswalk(flag_edges: bool = False):
        """Hunt J2: K St's signalised junction 25 m up Main St (its own signal
        is K St's, review r3, B1) and K St's crosswalk across Main St at 17 m,
        `crossing=traffic_signals` as every crosswalk at a signal is, which the
        transform makes a signal node. With `flag_edges`, the router's flag on
        Main St's edge arriving there towards N, as it sets it at a signal
        node."""
        around = approach_around(north_at=25.0, names=("K St",), way=77)
        for e in around["edges"]:
            if e["edge_id"]["value"] == 5:
                shaped(e, (LON, LAT), north(17.0))
            if e["edge_id"]["value"] == 6:
                shaped(e, north(17.0), (LON, LAT))
        mid = edge(41, 20, 950, 1.0, 180.0, names=["Main St"], signal=flag_edges)
        around["edges"].append(shaped(mid, north(25.0), north(17.0)))
        around["nodes"].append(node(951, signal=True, at=north(17.0)))
        walk = edge(42, 98, 951, 1.0, 270.0, use="footway", car=False)
        around["edges"].append(shaped(walk, (LON + 0.0002, north(17.0)[1]), north(17.0)))
        return around

    @pytest.mark.parametrize("flag_edges", [False, True])
    def test_another_junctions_signalised_crosswalk_up_the_arm_is_its_own(self, flag_edges) -> None:
        """Hunt J2: before, the crosswalk node 8 m short of K St's node was
        read as this junction's signal, and the side street crossing Main St
        at N was priced as signalised (600 ft, not red)."""
        around = self.k_st_crosswalk(flag_edges)
        assert self.control(around) is Control.NONE
        # With K St farther off than N is from the crosswalk, it is N's.
        far = self.k_st_crosswalk(flag_edges)
        for e in far["edges"]:
            if e["edge_id"]["value"] == 20:
                shaped(e, north(70.0), north(40.0))
            if e["edge_id"]["value"] == 41:
                shaped(e, north(40.0), north(17.0))
        assert self.control(far) is Control.SIGNAL

    @pytest.mark.parametrize("use", sorted(PATH_USES | {"pedestrian_crossing"}))
    def test_the_crosswalk_is_its_own_whatever_kind_of_path_it_is_mapped_as(self, use) -> None:
        around = self.k_st_crosswalk()
        for e in around["edges"]:
            if e["edge_id"]["value"] == 42:
                e["edge"]["classification"]["use"] = use
        assert self.control(around) is Control.NONE

    @pytest.mark.parametrize("flag_edges", [False, True])
    def test_arriving_through_another_junction_its_crosswalk_stays_its_own(
        self, flag_edges
    ) -> None:
        """Hunt J2 from the far side: the rider comes down Main St through K St
        and turns left at N. The crosswalk is on the rider's own edge before
        N's, and is still K St's where K St is the nearer."""
        down_main = approach_raw(
            in_edge_id=6,
            in_way=20,
            in_heading=180.0,
            movement=Movement.LEFT,
            out_edge_id=2,
            out_way=10,
            out_heading=90.0,
            back_edge_ids=(41,),
        )
        around = self.k_st_crosswalk(flag_edges)
        assert self.control(around, down_main) is Control.NONE
        far = self.k_st_crosswalk(flag_edges)
        for e in far["edges"]:
            if e["edge_id"]["value"] == 20:
                shaped(e, north(70.0), north(40.0))
            if e["edge_id"]["value"] == 41:
                shaped(e, north(40.0), north(17.0))
        assert self.control(far, down_main) is Control.SIGNAL

    def test_another_junction_just_past_30_m_still_owns_its_crosswalk(self) -> None:
        """The crosswalk at 25 m, K St's node at 33 m: K St's node is past the
        walk's reach but in the answer, and nearer the crosswalk than N."""
        around = self.k_st_crosswalk()
        for e in around["edges"]:
            value = e["edge_id"]["value"]
            if value == 5:
                shaped(e, (LON, LAT), north(25.0))
            if value == 6:
                shaped(e, north(25.0), (LON, LAT))
            if value == 41:
                shaped(e, north(33.0), north(25.0))
            if value == 20:
                shaped(e, north(63.0), north(33.0))
            if value == 42:
                shaped(e, (LON + 0.0002, north(25.0)[1]), north(25.0))
        around["nodes"][-1]["lat"] = north(25.0)[1]
        assert self.control(around) is Control.NONE

    def test_a_signal_where_a_driveway_and_a_crosswalk_meet_is_not_a_crosswalks(self) -> None:
        """A signalised entrance (an unnamed road joining at the signal node)
        with its crosswalk is read as before: a signal of the arm's own, which
        K St's junction farther up does not take."""
        around = self.k_st_crosswalk()
        drive = edge(43, 79, 951, 1.0, 90.0, use="service_road")
        around["edges"].append(shaped(drive, (LON - 0.0003, north(17.0)[1]), north(17.0)))
        assert self.control(around) is Control.SIGNAL
        # Nor is a stop-line signal node with no crosswalk there.
        stop_line = self.k_st_crosswalk()
        stop_line["edges"] = [e for e in stop_line["edges"] if e["edge_id"]["value"] != 42]
        assert self.control(stop_line) is Control.SIGNAL

    def test_a_path_rider_still_takes_the_crosswalks_signal(self) -> None:
        """A rider arriving on a path walks past another road's junction, and
        crosses on its crosswalk's signal too."""
        around = self.k_st_crosswalk()
        for e in around["edges"]:
            if e["edge_id"]["value"] in (1, 3):
                e["edge"]["classification"]["use"] = "cycleway"
                e["edge"]["access"]["car"] = False
        assert self.control(around) is Control.SIGNAL

    def test_a_signalised_junction_of_another_road_up_the_arm_is_its_own(self) -> None:
        """Review r3, B1: K St's edge arriving flagged 8 m up Main St is K St's
        junction, not this one (a driveway beside a signalized junction)."""
        around = approach_around(north_at=8.0, names=("K St",), way=77)
        assert self.control(around) is Control.NONE
        # Nor the K St junction's own flag on its node.
        node_flag = approach_around(north_at=8.0, flag=None, names=("K St",), way=77)
        node_flag["nodes"].append(node(921, signal=True, at=north(8.0)))
        assert self.control(node_flag) is Control.NONE

    def test_a_path_crossing_beside_a_signalised_junction_takes_its_signal(self) -> None:
        """A trail crossing a few metres from a road junction is crossed on its
        signal: a rider arriving on a path walks past the other road's node."""
        around = approach_around(north_at=8.0, names=("K St",), way=77)
        for e in around["edges"]:
            if e["edge_id"]["value"] in (1, 3):
                e["edge"]["classification"]["use"] = "cycleway"
                e["edge"]["access"]["car"] = False
        assert self.control(around) is Control.SIGNAL

    @pytest.mark.parametrize(
        "use", ["footway", "path", "cycleway", "pedestrian_crossing", "steps", "track", "sidewalk"]
    )
    def test_each_path_use_walks_past_another_roads_junction(self, use) -> None:
        around = approach_around(north_at=8.0, names=("K St",), way=77)
        for e in around["edges"]:
            if e["edge_id"]["value"] in (1, 3):
                e["edge"]["classification"]["use"] = use
                e["edge"]["access"]["car"] = False
        assert self.control(around) is Control.SIGNAL

    @pytest.mark.parametrize("use", ["driveway", "parking_aisle", "drive_through"])
    def test_a_driveway_or_parking_aisle_beside_a_signalised_junction_does_not(self, use) -> None:
        """Gate 1, B1: a left out of a driveway or a parking aisle onto a road
        14-27 m from a signalized junction (Connecticut Ave NW at Davenport St,
        Randolph Rd at Parklawn Dr) is not crossed on that junction's signal.
        Only a path is let past another road's junction."""
        around = approach_around(north_at=8.0, names=("K St",), way=77)
        for e in around["edges"]:
            if e["edge_id"]["value"] in (1, 3):
                e["edge"]["classification"]["use"] = use
        assert self.control(around) is Control.NONE

    def test_a_signal_node_where_another_named_road_joins_is_its_own(self) -> None:
        """Review r3, B1: the signal on Colesville Rd's own node, 16 m from a
        driveway onto East-West Hwy. An unnamed road joining there (a
        driveway) does not make the node another junction."""
        around = approach_around(north_at=16.0, flag=None, signal_node_at=16.0)
        assert self.control(around) is Control.SIGNAL
        joined = approach_around(north_at=16.0, flag=None, signal_node_at=16.0)
        side = edge(28, 78, 928, 1.0, 270.0, names=["Colesville Rd"])
        joined["edges"].append(shaped(side, (LON + 0.0004, north(16.0)[1]), north(16.0)))
        assert self.control(joined) is Control.NONE
        # A one-way road leaving the node only joins it too.
        leaving = approach_around(north_at=16.0, flag=None, signal_node_at=16.0)
        out = edge(28, 78, 928, 0.0, 90.0, names=["Colesville Rd"], at=north(16.0))
        leaving["edges"].append(shaped(out, north(16.0), (LON + 0.0004, north(16.0)[1])))
        assert self.control(leaving) is Control.NONE
        unnamed = approach_around(north_at=16.0, flag=None, signal_node_at=16.0)
        drive = edge(28, 78, 928, 1.0, 270.0, use="service_road")
        unnamed["edges"].append(shaped(drive, (LON + 0.0004, north(16.0)[1]), north(16.0)))
        assert self.control(unnamed) is Control.SIGNAL
        # The same road under a route number it shares is not another road.
        same = approach_around(north_at=16.0, flag=None, signal_node_at=16.0)
        split = edge(28, 78, 928, 1.0, 270.0, names=["Main St", "MD 97"])
        same["edges"].append(shaped(split, (LON + 0.0004, north(16.0)[1]), north(16.0)))
        assert self.control(same) is Control.SIGNAL
        # Nor does a named trail crossing there: a path is not a road.
        trail = approach_around(north_at=16.0, flag=None, signal_node_at=16.0)
        path = edge(28, 78, 928, 1.0, 270.0, names=["Green Trail"], use="cycleway", car=False)
        trail["edges"].append(shaped(path, (LON + 0.0004, north(16.0)[1]), north(16.0)))
        assert self.control(trail) is Control.SIGNAL

    def test_a_signal_for_traffic_leaving_the_junction_is_the_next_ones(self) -> None:
        """Review r3, B1 (a driveway onto Mass Ave NW 8 m from 20th St): the
        edge from the node up the arm, flagged at its far end, carries the
        next junction's signal for traffic going away from this one."""
        around = approach_around(north_at=10.0, flag=None)
        for e in around["edges"]:
            if e["edge_id"]["value"] == 5:
                e["edge"]["traffic_signal"] = True
        assert self.control(around) is Control.NONE
        # With the node's own flag too: the direction says whose it is.
        around["nodes"].append(node(921, signal=True, at=north(10.0)))
        assert self.control(around) is Control.NONE
        # Flagged for traffic towards the node as well, it is the junction's.
        for e in around["edges"]:
            if e["edge_id"]["value"] == 20:
                e["edge"]["traffic_signal"] = True
        assert self.control(around) is Control.SIGNAL

    def test_a_footway_or_another_roads_edge_off_the_arm_is_not_walked(self) -> None:
        # A flagged footway arriving at the arm's end is no road's signal.
        around = approach_around(north_at=8.0, use="footway")
        assert self.control(around) is Control.NONE
        # Another road's unflagged edge there does not carry the walk on.
        onward = approach_around(north_at=8.0, flag=None, names=("K St",), way=77)
        further = edge(22, 77, 922, 1.0, 180.0, names=["K St"], signal=True)
        onward["edges"].append(shaped(further, north(45.0), north(25.0)))
        for e in onward["edges"]:
            if e["edge_id"]["value"] == 20:
                shaped(e, north(25.0), north(8.0))
        assert self.control(onward) is Control.NONE
        # Nor does an unnamed one (a driveway, not a junction of its own).
        drive = approach_around(north_at=8.0, flag=None, names=(), way=77, use="service_road")
        beyond = edge(22, 77, 922, 1.0, 180.0, use="service_road", signal=True)
        drive["edges"].append(shaped(beyond, north(45.0), north(25.0)))
        for e in drive["edges"]:
            if e["edge_id"]["value"] == 20:
                shaped(e, north(25.0), north(8.0))
        assert self.control(drive) is Control.NONE

    def test_the_walk_does_not_follow_an_edge_travelling_away_from_the_node(self) -> None:
        """Gate 1, mutant G14: the walk goes out along the arm's road only by
        edges arriving from farther away. Main St's other carriageway leaves a
        node 8 m off the junction and joins the arm 10 m up, travelling away
        from it; the signal at that node, on the far side of the stop line, is
        not the junction's."""
        around = approach_around(north_at=10.0, flag=None)
        side = (LON + 6 / (111_195.0 * 0.7782), LAT + 5 / 111_195.0)
        farther = (LON + 25 / (111_195.0 * 0.7782), LAT + 5 / 111_195.0)
        merge = edge(40, 41, 920, 1.0, 330.0, names=["Main St"])
        around["edges"].append(shaped(merge, side, north(10.0)))
        line = edge(41, 41, 941, 1.0, 270.0, names=["Main St"], signal=True)
        around["edges"].append(shaped(line, farther, side))
        assert self.control(around) is Control.NONE
        # The same edges arriving from beyond the arm's end are walked.
        towards = approach_around(north_at=10.0, flag=None)
        merge = edge(40, 41, 920, 1.0, 180.0, names=["Main St"])
        towards["edges"].append(shaped(merge, north(14.0), north(10.0)))
        line = edge(41, 41, 941, 1.0, 180.0, names=["Main St"], signal=True)
        towards["edges"].append(shaped(line, north(25.0), north(14.0)))
        assert self.control(towards) is Control.SIGNAL

    def test_an_edge_without_a_shape_is_not_walked(self) -> None:
        around = approach_around(north_at=10.0)
        for e in around["edges"]:
            if e["edge_id"]["value"] == 20:
                del e["edge_info"]["shape"]
        assert self.control(around) is Control.NONE

    def test_a_stop_sign_up_a_cross_road_is_not_read_as_the_cross_traffics(self) -> None:
        """It may be another junction's; read as the cross traffic's it would
        price the rider as having priority (25 ft)."""
        assert self.control(approach_around(north_at=10.0, flag="stop")) is Control.NONE

    def test_a_stop_sign_16_m_up_the_riders_own_approach_is_the_riders(self) -> None:
        """Review r2: Jonquil St's stop sign 16 m before 16th St NW."""
        around = approach_around(flag=None, back=True)
        junction = approach_raw(back_edge_ids=(30,))
        assert self.control(around, junction) is Control.STOP
        # Not the rider's edge: not the rider's stop.
        assert self.control(around, approach_raw()) is Control.NONE
        # A yield sign there too; and a signal there is the junction's.
        assert (
            self.control(approach_around(flag=None, back=True, back_flag="yld"), junction)
            is Control.STOP
        )
        signal = approach_around(flag=None, back=True, back_flag="signal")
        assert self.control(signal, junction) is Control.SIGNAL

    def test_a_signal_up_the_riders_own_road_is_the_junctions(self) -> None:
        around = approach_around(flag=None)
        line = edge(31, 10, 931, 1.0, 90.0, signal=True)
        around["edges"].append(shaped(line, west(50), west(20)))
        for e in around["edges"]:
            if e["edge_id"]["value"] == 1:
                shaped(e, west(20), (LON, LAT))
        assert self.control(around) is Control.SIGNAL

    def test_the_road_is_followed_by_its_name_across_a_way_split(self) -> None:
        """OSM splits a way at a crosswalk node: the next edge out is another
        way of the same name."""
        around = approach_around(north_at=8.0, flag=None)
        for e in around["edges"]:
            if e["edge_id"]["value"] == 20:
                e["edge_info"]["way_id"] = 23
                shaped(e, north(22.0), north(8.0))
        line = edge(21, 23, 921, 1.0, 180.0, names=["Main St"], signal=True)
        around["edges"].append(shaped(line, north(50.0), north(22.0)))
        assert self.control(around) is Control.SIGNAL
        # Another name there is another road, and the walk stops.
        for e in around["edges"]:
            if e["edge_id"]["value"] in (20, 21):
                e["edge_info"]["names"] = ["Other St"]
        assert self.control(around) is Control.NONE

    def test_an_edge_stored_against_its_way_is_read_the_right_way_round(self) -> None:
        """`edge.forward` false: the way's shape runs the other way."""
        around = approach_around(north_at=10.0)
        for e in around["edges"]:
            ends = junctions._edge_ends(e)
            shaped(e, *ends, forward=False)
        assert self.control(around) is Control.SIGNAL

    def test_an_arm_leaving_the_node_only_is_walked_from_its_far_end(self) -> None:
        """A one-way carriageway leaving the node: no edge of it arrives, and
        the cross street 10 m down it has a signal."""
        around = approach_around(north_at=10.0, flag=None)
        around["edges"] = [e for e in around["edges"] if e["edge_id"]["value"] != 8]
        cross = edge(24, 77, 924, 1.0, 270.0, names=["Main St"], signal=True)
        south = (LON, LAT - 10 / 111_195.0)
        around["edges"].append(shaped(cross, (LON + 0.0003, south[1]), south))
        assert self.control(around) is Control.SIGNAL
        # A cross street of another name there is a junction of its own.
        cross["edge_info"]["names"] = ["K St"]
        assert self.control(around) is Control.NONE

    def test_the_riders_own_path_is_walked_too(self) -> None:
        """The rider arrives on a cycletrack (not a road arm) whose far end, 12 m
        back, is a node a signalized road arrives at."""
        around = approach_around(flag=None)
        for e in around["edges"]:
            if e["edge_id"]["value"] in (1, 3):
                e["edge"]["classification"]["use"] = "cycleway"
                e["edge"]["access"]["car"] = False
            if e["edge_id"]["value"] == 1:
                shaped(e, west(12), (LON, LAT))
        road = edge(25, 78, 925, 1.0, 0.0, names=["L St"], signal=True)
        around["edges"].append(shaped(road, (west(12)[0], LAT - 0.0003), west(12)))
        assert self.control(around) is Control.SIGNAL

    def test_a_turn_channels_approach_is_not_walked(self) -> None:
        """A signal up a channel is the channel's, not the junction's: a free
        right turn bypasses the junction's signal."""
        around = approach_around(north_at=10.0, flag=None)
        channel = edge(26, 79, N, 1.0, 225.0, use="turn_channel", link=True)
        around["edges"].append(shaped(channel, (LON - 0.0001, LAT - 0.0001), (LON, LAT)))
        up = edge(27, 79, 927, 1.0, 225.0, use="turn_channel", link=True, signal=True)
        around["edges"].append(
            shaped(up, (LON - 0.0003, LAT - 0.0003), (LON - 0.0001, LAT - 0.0001))
        )
        assert self.control(around) is Control.NONE

    def test_the_riders_own_edges_stop_at_a_junction_already_passed(self) -> None:
        """Review r3, B1: a left off 17th St SW 18 m past the Constitution Ave
        signal. The rider's own edge arriving at a node another road joins is
        that junction's, with its signal or its stop sign, and so is every
        edge before it."""
        junction = approach_raw(back_edge_ids=(30,))
        for flag, alone in (("signal", Control.SIGNAL), ("stop", Control.STOP)):
            around = approach_around(flag=None, back=True, back_flag=flag)
            assert self.control(around, junction) is alone
            cross = edge(32, 80, 932, 1.0, 0.0, names=["Constitution Ave"])
            around["edges"].append(shaped(cross, (west(16)[0], LAT - 0.0003), west(16)))
            assert self.control(around, junction) is Control.NONE
        # Farther back than the junction passed: not read either.
        around = approach_around(flag=None, back=True, back_flag="stop")
        for e in around["edges"]:
            if e["edge_id"]["value"] == 30:
                e["edge"]["stop_sign"] = False
        cross = edge(32, 80, 932, 1.0, 0.0, names=["Constitution Ave"])
        around["edges"].append(shaped(cross, (west(16)[0], LAT - 0.0003), west(16)))
        earlier = edge(33, 10, 933, 1.0, 90.0, stop=True)
        around["edges"].append(shaped(earlier, west(80), west(60)))
        assert self.control(around, approach_raw(back_edge_ids=(33,))) is Control.STOP
        assert self.control(around, approach_raw(back_edge_ids=(30, 33))) is Control.NONE

    def test_a_signal_on_the_riders_own_path_before_the_junction(self) -> None:
        """The rider's edge before the in-edge, a cycletrack, with a signal: a
        signal of the junction's, read from the route's own edge."""
        around = approach_around(flag=None, back=True, back_flag="signal")
        for e in around["edges"]:
            if e["edge_id"]["value"] == 30:
                e["edge"]["classification"]["use"] = "cycleway"
                e["edge_info"]["way_id"] = 40
        assert self.control(around, approach_raw(back_edge_ids=(30,))) is Control.SIGNAL
        assert self.control(around, approach_raw()) is Control.NONE

    def test_a_signal_for_the_oncoming_traffic_on_the_way_out(self) -> None:
        found = junctions.node_from_locate(crossroads(east={"signal": True}), raw())
        assert junctions.control_of(found) is Control.SIGNAL

    def test_the_riders_bicycle_lane_is_read(self) -> None:
        found = junctions.node_from_locate(
            answer([edge(1, 10, N, 1.0, 90.0, cycle_lane="dedicated")], [node(N)]), raw()
        )
        assert found.in_cycle_lane == "dedicated"


class TestNodesAt:
    def test_batches_of_fifty_with_a_radius(self) -> None:
        raws = [raw(lon=LON + i * 0.001) for i in range(120)]
        asked = []

        def locate(payload: dict) -> list[dict]:
            asked.append(payload)
            return [crossroads() for _ in payload["locations"]]

        found = junctions.nodes_at(raws, locate)
        # Each batch is asked as a bicycle and as a car (`LOCATE_COSTINGS`), the same.
        cars = [p for p in asked if p["costing"] == "auto"]
        asked = [p for p in asked if p["costing"] == "bicycle"]
        same = sorted(str((p["locations"], p["verbose"])) for p in cars)
        assert same == sorted(str((p["locations"], p["verbose"])) for p in asked)
        # The node, and around each node with no signal for its approaches. The batches are
        # asked at once on the router pool (review speed-2), and the approaches may be asked
        # ahead, beside the first pass, so in any order: grouped by radius, then by place.
        assert sorted(p["locations"][0]["radius"] for p in asked) == [1, 1, 1, 30, 30, 30]
        asked = sorted(asked, key=lambda p: (p["locations"][0]["radius"], p["locations"][0]["lon"]))
        assert all(len({loc["radius"] for loc in p["locations"]}) == 1 for p in asked)
        assert [len(p["locations"]) for p in asked] == [50, 50, 20, 50, 50, 20]
        assert all(p["verbose"] and p["costing"] == "bicycle" for p in asked)
        # With no reachability walk (`LOCATE_REACHABILITY`): most of a lookup's time.
        assert asked[0]["locations"][1] == {
            "lon": raws[1].lon,
            "lat": raws[1].lat,
            "radius": 1,
            "minimum_reachability": 0,
        }
        assert asked[3]["locations"][1] == {
            "lon": raws[1].lon,
            "lat": raws[1].lat,
            "radius": 30,
            "minimum_reachability": 0,
        }
        # One metre: with none, /locate answers the single nearest edge pair,
        # which at a node can be a service road a fraction of a metre nearer.
        assert junctions.LOCATE_RADIUS_M == 1
        # About 100 ft up each approach (review r2).
        assert junctions.APPROACH_RADIUS_M == 30
        assert sorted(found) == list(range(120))

    def test_a_node_with_a_signal_is_not_asked_again(self, settings) -> None:
        # One at a time (the pool off): the second pass asks only the nodes the first left
        # unsure. With the pool on, those the trace does not show signalled are asked ahead,
        # beside the first pass (tests/test_speed_group1.py).
        settings.ROUTER_PARALLEL_CALLS = 1
        signalled = answer(crossroads()["edges"], [node(N, signal=True)])
        asked = []

        def locate(payload: dict) -> list[dict]:
            asked.append(payload)
            return [signalled if p["lon"] == LON else crossroads() for p in payload["locations"]]

        raws = [raw(), raw(lon=LON + 0.001)]
        junctions.nodes_at(raws, locate)
        asked = [a for a in asked if a["costing"] == "bicycle"]
        assert [[p["lon"] for p in a["locations"]] for a in asked] == [
            [LON, LON + 0.001],
            [LON + 0.001],
        ]

    def test_a_signal_up_an_arm_is_read_only_from_the_second_answer(self) -> None:
        """Review r3, B1: a 1 m answer cannot show which roads join a node up
        an arm, so a node with no signal of its own is asked again around it."""
        asked = []
        up_the_arm = approach_around(north_at=10.0)

        def locate(payload: dict) -> list[dict]:
            if payload["costing"] == "bicycle":
                asked.append(payload["locations"][0]["radius"])
            return [up_the_arm]

        found = junctions.nodes_at([approach_raw()], locate)
        assert asked == [junctions.LOCATE_RADIUS_M, junctions.APPROACH_RADIUS_M]
        assert junctions.control_of(found[0]) is Control.SIGNAL
        first = junctions.node_from_locate(up_the_arm, approach_raw(), approaches=False)
        assert junctions.control_of(first) is Control.NONE
        # Nor the route's own edges before the node, in that first reading.
        back = approach_around(flag=None, back=True, back_flag="signal")
        mine = approach_raw(back_edge_ids=(30,))
        assert junctions.control_of(junctions.node_from_locate(back, mine)) is Control.SIGNAL
        alone = junctions.node_from_locate(back, mine, approaches=False)
        assert junctions.control_of(alone) is Control.NONE

    def test_the_approaches_are_read_from_the_second_answer(self) -> None:
        """The stop sign 16 m up the rider's own approach is in the answer
        around the node, not in the one at it."""
        around = approach_around(flag=None, back=True)

        def locate(payload: dict) -> list[dict]:
            if payload["locations"][0]["radius"] == junctions.LOCATE_RADIUS_M:
                return [approach_node()]
            return [around]

        found = junctions.nodes_at([approach_raw(back_edge_ids=(30,))], locate)
        assert junctions.control_of(found[0]) is Control.STOP

    def test_without_the_second_answer_the_first_is_read(self) -> None:
        calls = []

        def locate(payload: dict):
            calls.append(1)
            if len(calls) == 2:
                raise RuntimeError("down")
            return [crossroads(**{"in": {"stop": True}}) for _ in payload["locations"]]

        found = junctions.nodes_at([raw()], locate)
        assert junctions.control_of(found[0]) is Control.STOP

    def test_a_batch_the_router_will_not_answer_leaves_its_junctions_unknown(self) -> None:
        def locate(payload: dict):
            # The first batch, by its size: the batches are asked at once on the router
            # pool (review speed-2), so in no set order.
            if len(payload["locations"]) == junctions.LOCATE_BATCH:
                raise RuntimeError("down")
            return [crossroads() for _ in payload["locations"]]

        raws = [raw()] * 60
        found = junctions.nodes_at(raws, locate)
        assert sorted(found) == list(range(50, 60)), "the next batch is still asked"

    def test_a_road_closed_to_bicycles_is_still_a_road_crossed(self) -> None:
        """The owner: a route left the Mount Vernon Trail to cross
        the George Washington Memorial Parkway (`bicycle=no`, 4 lanes at 45 mph) at Tulane
        Dr with no signal. `/locate` asked as a bicycle leaves the Parkway out, so the
        crossing had no road to price; asked as a car too, it has the Parkway's arms."""
        whole = crossroads()
        parkway = {20}

        def locate(payload: dict) -> list[dict]:
            if payload["costing"] == "bicycle":
                # The bicycle's answer: the rider's street, never the Parkway.
                edges = [e for e in whole["edges"] if e["edge_info"]["way_id"] not in parkway]
            else:
                # The car's: every road cars drive, the Parkway included.
                edges = whole["edges"]
            return [answer(edges, whole["nodes"]) for _ in payload["locations"]]

        found = junctions.nodes_at([raw()], locate)
        built = junctions.build_junctions([raw()], found, {(0, 20): Road(4, speed_mph=45.0)})
        assert [r.tier for r in built[0].crossed] == [4]
        assert junctions.crossing_sides(found[0], raw()) is not None

    def test_bicycle_answer_alone_when_the_car_batch_fails(self) -> None:
        def locate(payload: dict):
            if payload["costing"] == "auto":
                raise RuntimeError("down")
            return [crossroads() for _ in payload["locations"]]

        found = junctions.nodes_at([raw()], locate)
        assert {a.way_id for a in found[0].arms} == {10, 20}

    def test_merged_answers_keep_each_edge_once(self) -> None:
        bicycle = crossroads()
        merged = junctions._merged([bicycle, crossroads()])
        assert len(merged["edges"]) == len(bicycle["edges"])
        assert len(merged["nodes"]) == len(bicycle["nodes"])

    def test_no_junctions_no_call(self) -> None:
        def locate(payload: dict):
            raise AssertionError("asked")

        assert junctions.nodes_at([], locate) == {}


LIVE = json.loads((Path(__file__).parent / "data" / "locate_r3_side_streets.json").read_text())


def _live_raw(fields: dict) -> RawJunction:
    fields = dict(fields)
    fields["movement"] = Movement(fields["movement"])
    for key in ("back_edge_ids", "other_classes"):
        fields[key] = tuple(fields[key])
    fields["others"] = tuple(tuple(o) for o in fields["others"])
    if fields.get("approach") is not None:
        fields["approach"] = tuple(fields["approach"])
    return RawJunction(**fields)


class TestLiveSideStreets:
    """Review r3, B1, on the live router's answers (2026-10-02): a side street
    or driveway within 30 m of another junction's signal does not take it."""

    @pytest.mark.parametrize("case", LIVE["cases"], ids=[c["name"] for c in LIVE["cases"]])
    def test_another_junctions_signal_is_not_this_ones(self, case) -> None:
        junction = _live_raw(case["raw"])
        # There is a signal within 30 m of the node: at a node, or on an edge.
        walk = junctions._Approaches(case["around"], (junction.lon, junction.lat))
        near = [
            ends[1]
            for e in case["around"]["edges"]
            if junctions._flag(e, "traffic_signal") and (ends := walk.ends(e))
        ] + walk.signal_nodes
        assert any(walk._metres(at) <= junctions.APPROACH_M for at in near)
        found = junctions.node_from_locate(case["at"], junction, case["around"])
        assert found is not None
        assert junctions.control_of(found) is not Control.SIGNAL
        # And the node's own answer alone has none either.
        alone = junctions.node_from_locate(case["at"], junction, approaches=False)
        assert junctions.control_of(alone) is not Control.SIGNAL

    @pytest.mark.parametrize(
        "case", LIVE["path_cases"], ids=[c["name"] for c in LIVE["path_cases"]]
    )
    def test_a_trail_crossing_beside_a_signalised_junction_keeps_its_signal(self, case) -> None:
        """Gate 1, B1: the path exception kept for real paths. The cycleway
        crossings of US 1 at MD 212 and of MD 2 at West St are crossed on the
        neighbouring junction's signal, 11-17 m away."""
        junction = _live_raw(case["raw"])
        assert junction.in_use == "cycleway"
        found = junctions.node_from_locate(case["at"], junction, case["around"])
        assert junctions.control_of(found) is Control.SIGNAL
        alone = junctions.node_from_locate(case["at"], junction, approaches=False)
        assert junctions.control_of(alone) is not Control.SIGNAL


def _as_the_router_sends_it(answer: dict) -> dict:
    """A cut-down fixture answer made whole again, as a verbose `/locate` sends it: fields
    the junctions never read at each level, and each shape with a point in its middle."""
    from core.dedodge import encode_polyline6
    from core.routing import decode_polyline6

    full = json.loads(json.dumps(answer))
    full.update({"input_lon": -77.0, "input_lat": 38.9, "radius": 30})
    for entry in full.get("edges") or []:
        entry.update({"distance": 4.2, "side_of_street": "left", "outbound_reach": 50})
        entry["edge"].update({"speed": 40, "surface": "paved_smooth", "lane_count": 2})
        info = entry["edge_info"]
        info.update({"bike_network": {"national": False}, "speed_limit": 25, "mean_elevation": 9})
        (ax, ay), (bx, by) = decode_polyline6(info["shape"])
        info["shape"] = encode_polyline6([(ax, ay), ((ax + bx) / 2, (ay + by) / 2), (bx, by)])
    for node in full.get("nodes") or []:
        node.update({"type": "street_intersection", "elevation": 12.0, "admin_index": 0})
    return full


class TestSlimLocate:
    """Audit S21: a plan keeps every `/locate` answer it asked for (`refine.locator`, the
    plan's `Context.located`), so each is cut to the fields the junction model reads."""

    ANSWERS = [c[k] for c in LIVE["cases"] + LIVE["path_cases"] for k in ("at", "around")]

    def test_the_field_list(self) -> None:
        # Pinned: a field added here is a field every plan keeps for its whole life.
        assert junctions.LOCATE_EDGE_FIELDS == {
            "edge_id",
            "percent_along",
            "heading",
            "correlated_lon",
            "correlated_lat",
            "edge",
            "edge_info",
        }
        assert junctions.LOCATE_EDGE_EDGE_FIELDS == {
            "access",
            "classification",
            "cycle_lane",
            "end_node",
            "forward",
            "stop_sign",
            "traffic_signal",
            "yield_sign",
        }
        assert junctions.LOCATE_EDGE_INFO_FIELDS == {"names", "shape", "way_id"}
        assert junctions.LOCATE_NODE_FIELDS == {"node_id", "lon", "lat", "traffic_signal"}

    def test_every_field_the_junctions_read_is_kept(self) -> None:
        import re

        source = Path(junctions.__file__).read_text()
        read = set(re.findall(r'get\("([a-z_]+)"', source))
        read |= set(re.findall(r'_flag\([a-z]+, "([a-z_]+)"', source))
        kept = (
            {"edges", "nodes"}
            | junctions.LOCATE_EDGE_FIELDS
            | junctions.LOCATE_EDGE_EDGE_FIELDS
            | junctions.LOCATE_EDGE_INFO_FIELDS
            | junctions.LOCATE_NODE_FIELDS
        )
        # Read inside a field kept whole: edge_id's and end_node's value, the access's car
        # and bus, the classification's use and link.
        inside_kept = {"value", "car", "bus", "use", "link"}
        assert read - kept - inside_kept == set()

    def test_the_slim_answer_is_the_fixtures_cut(self) -> None:
        # The fixture was cut by hand to what the junctions read, shapes to their two ends.
        for answer in self.ANSWERS:
            assert junctions.slim_locate(_as_the_router_sends_it(answer)) == answer

    @pytest.mark.parametrize("case", LIVE["cases"] + LIVE["path_cases"], ids=lambda c: c["name"])
    def test_the_junctions_read_the_same_from_the_slim_answer(self, case) -> None:
        junction = _live_raw(case["raw"])
        at, around = (_as_the_router_sends_it(case[k]) for k in ("at", "around"))
        slim_at, slim_around = junctions.slim_locate(at), junctions.slim_locate(around)
        whole = junctions.node_from_locate(at, junction, around)
        slim = junctions.node_from_locate(slim_at, junction, slim_around)
        assert slim == whole
        assert junctions.control_of(slim) is junctions.control_of(whole)
        alone = junctions.node_from_locate(slim_at, junction, approaches=False)
        assert alone == junctions.node_from_locate(at, junction, approaches=False)

    def test_odd_answers_come_through_as_they_came(self) -> None:
        assert junctions.slim_locate(None) is None
        assert junctions.slim_locate({}) == {}
        assert junctions.slim_locate({"edges": None, "x": 1}) == {"edges": None}
        bad = {"edges": [{"edge_info": {"shape": "?", "way_id": 1}}]}
        assert junctions.slim_locate(bad) == bad

    @pytest.mark.parametrize("cached", [False, True])
    def test_the_plans_locator_keeps_the_slim_answer(self, monkeypatch, cached) -> None:
        from core import refine, routing

        full = _as_the_router_sends_it(LIVE["cases"][0]["at"])
        monkeypatch.setattr(routing, "_call", lambda variant, endpoint, payload, d: [full])
        located: dict | None = {} if cached else None
        locate = refine.locator("standard", routing.Deadline(1e12, 10), located)
        got = locate({"locations": [{"lon": -77.0, "lat": 38.9, "radius": 1}]})
        assert got == [LIVE["cases"][0]["at"]]
        if cached:
            assert list(located.values()) == got


def line(*points) -> str:
    return "LINESTRING(" + ", ".join(f"{lon} {lat}" for lon, lat in points) + ")"


@pytest.fixture
def grid(segment_schemas):
    live, _staging = segment_schemas
    rows = [
        # way, ordinal, tier, geometry, speed, lanes, oneway, aadt
        (10, 0, 2, line((LON - 0.002, LAT), (LON, LAT)), 25, 1, False, None),
        (10, 1, 2, line((LON, LAT), (LON + 0.002, LAT)), 25, 1, False, None),
        (20, 0, 4, line((LON, LAT - 0.002), (LON, LAT)), 40, 2, False, 22000),
        (20, 1, 4, line((LON, LAT), (LON, LAT + 0.002)), 40, 2, False, 22000),
        # A sidepath three metres from the arterial: no edge at the node.
        (
            30,
            0,
            1,
            line((LON + 0.00003, LAT - 0.002), (LON + 0.00003, LAT + 0.002)),
            None,
            None,
            None,
            None,
        ),
        # A road passing under the node on a different level, 1 m away.
        (
            50,
            0,
            4,
            line((LON - 0.002, LAT + 0.00001), (LON + 0.002, LAT + 0.00001)),
            55,
            3,
            False,
            60000,
        ),
    ]
    with connection.cursor() as cursor:
        for way, ordinal, tier, wkt, speed, lanes, oneway, aadt in rows:
            cursor.execute(
                f"INSERT INTO {live}.segment (osm_way_id, ordinal, geometry, stress_tier, "
                "stress_rule, road_speed_mph, road_lanes, road_oneway, volume_aadt) "
                "VALUES (%s, %s, ST_GeomFromText(%s, 4326), %s, 'test', %s, %s, %s, %s)",
                [way, ordinal, wkt, tier, speed, lanes, oneway, aadt],
            )
    segment_info.forget_columns()
    return live


@db
class TestRoadsByWay:
    def test_each_way_at_its_junction_with_what_the_classifier_read(self, grid) -> None:
        found = junctions.roads_by_way(
            [(0, 20, LON, LAT), (0, 10, LON, LAT)], "weekend", with_facility=False
        )
        assert found[(0, 20)] == Road(tier=4, speed_mph=40.0, lanes=2, oneway=False, aadt=22000)
        assert found[(0, 10)] == Road(tier=2, speed_mph=25.0, lanes=1, oneway=False)

    def test_a_way_the_table_does_not_have_has_no_entry(self, grid) -> None:
        assert junctions.roads_by_way([(3, 999, LON, LAT)], "weekend", False) == {}

    def test_nothing_asked_no_query(self, grid) -> None:
        assert junctions.roads_by_way([], "weekend", False) == {}

    def test_the_segment_nearest_the_junction(self, segment_schemas) -> None:
        live, _staging = segment_schemas
        with connection.cursor() as cursor:
            for ordinal, tier, points in (
                (0, 3, ((LON, LAT), (LON + 0.001, LAT))),
                (1, 4, ((LON + 0.001, LAT), (LON + 0.01, LAT))),
            ):
                cursor.execute(
                    f"INSERT INTO {live}.segment (osm_way_id, ordinal, geometry, stress_tier, "
                    "stress_rule) VALUES (20, %s, ST_GeomFromText(%s, 4326), %s, 'test')",
                    [ordinal, line(*points), tier],
                )
        segment_info.forget_columns()
        assert junctions.roads_by_way([(0, 20, LON, LAT)], "weekend", False)[(0, 20)].tier == 3
        far = (LON + 0.009, LAT)
        assert junctions.roads_by_way([(0, 20, *far)], "weekend", False)[(0, 20)].tier == 4

    def test_a_table_before_the_traits_names_the_tier_alone(self, segment_schemas) -> None:
        live, _staging = segment_schemas
        with connection.cursor() as cursor:
            for column in ("road_speed_mph", "road_lanes", "road_oneway"):
                cursor.execute(f"ALTER TABLE {live}.segment DROP COLUMN {column}")
            cursor.execute(
                f"INSERT INTO {live}.segment (osm_way_id, ordinal, geometry, stress_tier, "
                "stress_rule) VALUES (20, 0, ST_GeomFromText(%s, 4326), 4, 'test')",
                [line((LON, LAT - 0.002), (LON, LAT))],
            )
        segment_info.forget_columns()
        assert not junctions.has_trait_columns(live)
        assert junctions.roads_by_way([(0, 20, LON, LAT)], "weekend", False)[(0, 20)] == Road(4)

    def test_the_statutory_default_and_the_urban_flag_are_read(self, segment_schemas) -> None:
        """OWNER-DECISIONS 469, 469d-e: an unposted road's default speed and whether
        it lies in an urban area reach the junction model."""
        live, _staging = segment_schemas
        with connection.cursor() as cursor:
            cursor.execute(
                f"INSERT INTO {live}.segment (osm_way_id, ordinal, geometry, stress_tier, "
                "stress_rule, road_default_speed_mph, road_urban) "
                "VALUES (20, 0, ST_GeomFromText(%s, 4326), 4, 'test', 55, false)",
                [line((LON, LAT - 0.002), (LON, LAT))],
            )
        segment_info.forget_columns()
        road = junctions.roads_by_way([(0, 20, LON, LAT)], "weekend", False)[(0, 20)]
        assert (road.speed_mph, road.default_speed_mph, road.urban) == (None, 55.0, False)

    def test_one_missing_cost_column_is_enough_to_fall_back(self, segment_schemas) -> None:
        live, _staging = segment_schemas
        with connection.cursor() as cursor:
            cursor.execute(f"ALTER TABLE {live}.segment DROP COLUMN road_urban")
        segment_info.forget_columns()
        assert not junctions.has_cost_columns(live)
        segment_info.forget_columns()

    def test_a_table_before_the_cost_columns_reads_none(self, segment_schemas) -> None:
        live, _staging = segment_schemas
        with connection.cursor() as cursor:
            for column in ("road_default_speed_mph", "road_urban"):
                cursor.execute(f"ALTER TABLE {live}.segment DROP COLUMN {column}")
            cursor.execute(
                f"INSERT INTO {live}.segment (osm_way_id, ordinal, geometry, stress_tier, "
                "stress_rule) VALUES (20, 0, ST_GeomFromText(%s, 4326), 4, 'test')",
                [line((LON, LAT - 0.002), (LON, LAT))],
            )
        segment_info.forget_columns()
        assert not junctions.has_cost_columns(live)
        road = junctions.roads_by_way([(0, 20, LON, LAT)], "weekend", False)[(0, 20)]
        assert (road.default_speed_mph, road.urban) == (None, None)
        segment_info.forget_columns()

    def test_a_smoothed_link_is_crossed_at_its_raw_count_and_tier(self, segment_schemas) -> None:
        """1st St NW at Q St (OWNER-DECISIONS 285, 303; ARTERIAL review r0, SF1): the
        link is LTS 2 on the street's median, the crossing is LTS 3 on DDOT's 10,665,
        so the count bunched at the intersection is charged there."""
        live, _staging = segment_schemas
        with connection.cursor() as cursor:
            cursor.execute(
                f"INSERT INTO {live}.segment (osm_way_id, ordinal, geometry, stress_tier, "
                "stress_rule, volume_aadt, stress_unsmoothed_tier) "
                "VALUES (483241819, 0, ST_GeomFromText(%s, 4326), 2, 'test', 10665, 3)",
                [line((LON, LAT - 0.002), (LON, LAT))],
            )
        segment_info.forget_columns()
        asked = [(0, 483241819, LON, LAT)]
        road = junctions.roads_by_way(asked, "weekend", False)[(0, 483241819)]
        assert (road.tier, road.aadt) == (3, 10665) and road.busy
        # With the ride-time closure read too: not closed, so still the raw tier.
        assert (
            junctions.roads_by_way(asked, "weekend", with_facility=True)[(0, 483241819)].tier == 3
        )

    def test_a_table_before_the_unsmoothed_tier_reads_the_tier(self, segment_schemas) -> None:
        live, _staging = segment_schemas
        with connection.cursor() as cursor:
            cursor.execute(f"ALTER TABLE {live}.segment DROP COLUMN stress_unsmoothed_tier")
            cursor.execute(
                f"INSERT INTO {live}.segment (osm_way_id, ordinal, geometry, stress_tier, "
                "stress_rule) VALUES (20, 0, ST_GeomFromText(%s, 4326), 2, 'test')",
                [line((LON, LAT - 0.002), (LON, LAT))],
            )
        segment_info.forget_columns()
        assert not junctions.has_unsmoothed_tier(live)
        assert junctions.roads_by_way([(0, 20, LON, LAT)], "weekend", False)[(0, 20)].tier == 2
        segment_info.forget_columns()

    def test_a_road_closed_to_cars_at_the_ride_time_is_tier_one(self, segment_schemas) -> None:
        live, _staging = segment_schemas
        with connection.cursor() as cursor:
            cursor.execute(
                f"INSERT INTO {live}.segment (osm_way_id, ordinal, geometry, stress_tier, "
                "stress_rule, car_free_when) VALUES (20, 0, ST_GeomFromText(%s, 4326), 4, 'test', "
                "ARRAY['weekend'])",
                [line((LON, LAT - 0.002), (LON, LAT))],
            )
        segment_info.forget_columns()
        asked = [(0, 20, LON, LAT)]
        assert junctions.roads_by_way(asked, "weekend", with_facility=True)[(0, 20)].tier == 1
        assert junctions.roads_by_way(asked, "weekday_rush", with_facility=True)[(0, 20)].tier == 4
        # And says so, so the junction does not read it by its lanes (`by_traffic`).
        assert junctions.roads_by_way(asked, "weekend", with_facility=True)[(0, 20)].car_free
        assert not junctions.roads_by_way(asked, "weekday_rush", True)[(0, 20)].car_free
        assert not junctions.roads_by_way(asked, "weekend", False)[(0, 20)].car_free


class TestBuild:
    roads = {(0, 10): Road(2), (0, 20): Road(4, 40, 2)}

    def built(self, locate_answer, junction=None, roads=None):
        junction = junction or raw()
        found = junctions.node_from_locate(locate_answer, junction)
        nodes = {0: found} if found is not None else {}
        (made,) = junctions.build_junctions(
            [junction], nodes, self.roads if roads is None else roads
        )
        return made

    def test_the_busiest_road_at_the_node_is_carried(self) -> None:
        """The raters' left and crossing are about it (`intersections.rater_move`)."""
        assert self.built(crossroads()).meets_top is True
        assert self.built(crossroads(), roads={(0, 20): Road(4)}).meets_top is None

    @pytest.mark.parametrize("names", [((), ()), (["Main St"], ["Elm St"])])
    def test_a_crossing_meets_the_busiest_road_whichever_side_is_quieter(self, names) -> None:
        """The crossed road is the quieter side's (way 21, LTS 3); the busiest (way 20,
        LTS 4) is on the other side, unnamed or under another name (review, #1476)."""
        north, south = names
        node_answer = answer(
            [
                edge(1, 10, N, 1.0, 90.0),
                edge(3, 10, 900, 0.0, 270.0),
                edge(2, 10, 901, 0.0, 90.0),
                edge(4, 10, N, 1.0, 270.0),
                edge(5, 20, 902, 0.0, 0.0, names=north),
                edge(6, 20, N, 1.0, 180.0, names=north),
                edge(7, 21, 903, 0.0, 180.0, names=south),
                edge(8, 21, N, 1.0, 0.0, names=south),
            ],
            [node(N)],
        )
        roads = {(0, 10): Road(2), (0, 20): Road(4, 40, 2), (0, 21): Road(3, 30, 1)}
        made = self.built(node_answer, roads=roads)
        assert [r.tier for r in made.crossed] == [3]
        assert made.meets_top is True

    @staticmethod
    def _path_at_the_arterial():
        """Pacific Blvd x Dresden St's south carriageway node, by bearings: the one-way
        carriageway (way 20, LTS 4) runs west to east, Dresden St (way 30, LTS 3) leaves
        north and south, and the side path (way 10) joins from the east-south-east."""
        return answer(
            [
                edge(1, 10, N, 1.0, 280.0, use="cycleway"),  # path arriving, heading west
                edge(2, 30, 901, 0.0, 180.0),  # Dresden St leaving south (the way out)
                edge(3, 30, N, 1.0, 0.0),
                edge(4, 31, 902, 0.0, 0.0),  # Dresden St leaving north
                edge(5, 31, N, 1.0, 180.0),
                edge(6, 20, N, 1.0, 90.0, names=["Pacific Blvd"]),  # arriving from the west
                edge(7, 20, 903, 0.0, 90.0, names=["Pacific Blvd"]),  # leaving east
            ],
            [node(N)],
        )

    def test_a_left_off_a_path_onto_a_side_street_misses_the_arterial(self) -> None:
        """The owner, 2026-11-28: the left read Pacific Blvd's rated left, 4.5."""
        roads = {
            (0, 10): Road(2),
            (0, 20): Road(4, 45, 2, oneway=True),
            (0, 30): Road(3, 35, 2),
            (0, 31): Road(3, 35, 2),
        }
        left = raw(in_way=10, out_way=30, movement=Movement.LEFT, in_use="cycleway", out_edge_id=2)
        made = self.built(self._path_at_the_arterial(), left, roads=roads)
        assert made.meets_top is False
        # A last-resort sidewalk rated above the arterial is still not the arterial (review).
        harsh = {**roads, (0, 10): Road(4.5)}
        assert self.built(self._path_at_the_arterial(), left, roads=harsh).meets_top is False
        # From Dresden St, a left onto the carriageway turns onto the arterial.
        onto = answer(
            [
                edge(3, 30, N, 1.0, 0.0),  # Dresden St arriving from the south, heading north
                edge(7, 20, 903, 0.0, 270.0, names=["Pacific Blvd"]),  # leaving west
                edge(4, 31, 902, 0.0, 0.0),
                edge(6, 20, N, 1.0, 90.0, names=["Pacific Blvd"]),
            ],
            [node(N)],
        )
        turn = raw(in_edge_id=3, in_way=30, out_way=20, movement=Movement.LEFT, out_edge_id=7)
        assert self.built(onto, turn, roads=roads).meets_top is True

    def test_the_busiest_road_the_movement_meets_is_carried(self) -> None:
        """R5 panel 2026-12-11, Novice finding 1: a rating read at an outlying node of its
        junction is weighed against the roads the movement meets (`met_level`), the rider's
        own path left out."""
        roads = {
            (0, 10): Road(4),  # a sidewalk borrowing its road's LTS 4
            (0, 20): Road(4, 45, 2, oneway=True),
            (0, 30): Road(1),
            (0, 31): Road(1),
        }
        left = raw(in_way=10, out_way=30, movement=Movement.LEFT, in_use="cycleway", out_edge_id=2)
        made = self.built(self._path_at_the_arterial(), left, roads=roads)
        assert made.met_level == 1.0
        assert self.built(crossroads()).met_level == 4.0
        assert self.built(crossroads(), roads={(0, 20): Road(4)}).met_level is None

    @staticmethod
    def _aisles(use="parking_aisle", side="driveway", **side_edge):
        """Way 10 comes in heading east and meets way 30, north and south."""
        return answer(
            [
                edge(1, 10, N, 1.0, 90.0, use=use),
                edge(3, 10, 900, 0.0, 270.0, use=use),
                edge(2, 30, 901, 0.0, 0.0, use=side, **side_edge),
                edge(4, 30, N, 1.0, 180.0, use=side, **side_edge),
                edge(5, 30, 902, 0.0, 180.0, use=side, **side_edge),
                edge(6, 30, N, 1.0, 0.0, use=side, **side_edge),
            ],
            [node(N)],
        )

    def _rated_left(self, located, roads, level=4.5):
        """The left there, and what it costs under a big road's rating."""
        left = raw(in_way=10, out_way=30, movement=Movement.LEFT, out_edge_id=2)
        made = self.built(located, left, roads=roads)
        rating = model.RaterRating(LON, LAT, (level, level, 1.0), (30.0, 30.0, 0.0))
        return made, model.assess(model.with_raters([made], [rating])[0])

    @pytest.mark.parametrize("use", ["parking_aisle", "driveway", "footway"])
    @pytest.mark.parametrize("roads", [{}, {(0, 10): Road(1), (0, 30): Road(2)}])
    def test_a_left_where_no_road_meets_takes_no_rating(self, use, roads) -> None:
        """A parking lot's left was charged the big road's rating and drawn red."""
        made, event = self._rated_left(self._aisles(use), roads)
        assert made.meets_top is False
        assert event is None

    def test_a_left_off_a_driveway_onto_a_big_road_keeps_its_rating(self) -> None:
        roads = {(0, 10): Road(1), (0, 30): Road(4, 45, 2)}
        made, event = self._rated_left(self._aisles("driveway", "road"), roads)
        assert made.meets_top is True
        assert event.rater_level == 4.5 and event.severity == model.RED
        # The driveway's own level not known: the rating stands.
        made, event = self._rated_left(self._aisles("driveway", "road"), {(0, 30): Road(4)})
        assert made.meets_top is None and event.rater_level == 4.5

    def test_a_left_onto_a_ramp_or_a_car_free_street_keeps_its_rating(self) -> None:
        roads = {(0, 10): Road(1), (0, 30): Road(2)}
        for located in (
            self._aisles("driveway", "ramp", link=True),
            self._aisles("driveway", "road", car=False),
        ):
            made, event = self._rated_left(located, roads)
            assert made.meets_top is None and event.rater_level == 4.5

    def test_a_busy_sidewalks_free_left_is_not_charged_by_the_model(self) -> None:
        """A sidewalk takes its road's level, which the model charges as the road's own."""
        roads = {(0, 10): Road(4, 45, 2), (0, 30): Road(1)}
        assert self._rated_left(self._aisles("footway"), roads, level=1.5)[1] is None
        # Nor a wide mall entrance, calm on the map and busy by its lanes and speed.
        roads = {(0, 10): Road(1), (0, 30): Road(1, default_speed_mph=30.0, lanes=2, half=True)}
        assert self._rated_left(self._aisles(), roads, level=1.5)[1] is None

    def test_straight_on_where_no_road_meets_is_read_as_before(self) -> None:
        """Its `along` can be rated harder than its `cross`."""
        on = raw(in_way=10, out_way=30, out_edge_id=2)
        made = self.built(self._aisles(), on, roads={(0, 10): Road(1), (0, 30): Road(2)})
        rating = model.RaterRating(LON, LAT, (1.5, None, 3.0), (30.0, None, 30.0))
        assert model.assess(model.with_raters([made], [rating])[0]) is None

    def test_the_movement_round_a_roundabout_is_carried(self) -> None:
        """Hunt J4: the trace's reading of a ride round a ring reaches the model."""
        made = self.built(crossroads(), raw(ring_movement=Movement.LEFT))
        assert made.ring_movement is Movement.LEFT
        assert self.built(crossroads()).ring_movement is None

    def test_the_cross_road_with_its_names_and_both_ways(self) -> None:
        made = self.built(crossroads(**{"in": {"stop": True}}))
        assert made.incoming.tier == made.outgoing.tier == 2
        assert len(made.crossed) == 1
        crossed = made.crossed[0]
        assert (crossed.tier, crossed.speed_mph, crossed.lanes) == (4, 40, 2)
        assert crossed.names == frozenset({"main st"})
        assert crossed.oneway is False
        assert made.control is Control.STOP and made.located

    @pytest.mark.parametrize("mapped", ["MacArthur Boulevard", "I-395", "US 29"])
    def test_names_are_kept_as_mapped_beside_their_matching_keys(self, mapped) -> None:
        """Item 230: `names` are lower-case keys for matching; `display` is for saying."""
        renamed = crossroads()
        for e in renamed["edges"]:
            if e["edge_info"]["way_id"] == 20:
                e["edge_info"]["names"] = [mapped]
        made = self.built(renamed)
        crossed = made.crossed[0]
        assert crossed.names == frozenset({mapped.lower()})
        assert crossed.display == (mapped,)

    def test_a_road_with_two_names_keeps_both_in_the_routers_order(self) -> None:
        renamed = crossroads()
        for e in renamed["edges"]:
            if e["edge_info"]["way_id"] == 20:
                e["edge_info"]["names"] = ["MD 355", "Rockville Pike"]
        crossed = self.built(renamed).crossed[0]
        assert crossed.display == ("MD 355", "Rockville Pike")
        assert crossed.names == frozenset({"md 355", "rockville pike"})

    def test_a_one_way_pair_crossed_is_one_way(self) -> None:
        pair = answer(
            [
                edge(1, 10, N, 1.0, 90.0),
                edge(2, 10, 901, 0.0, 90.0),
                edge(6, 20, N, 1.0, 180.0, names=["Main St"]),  # arriving from the north
                edge(7, 20, 903, 0.0, 180.0, names=["Main St"]),  # leaving south
            ],
            [node(N)],
        )
        roads = {(0, 10): Road(2), (0, 20): Road(4)}
        made = self.built(pair, roads=roads)
        assert made.crossed[0].oneway is True

    def test_the_quieter_side_is_the_crossing(self) -> None:
        """A road that becomes a residential street across the junction."""
        roads = {(0, 10): Road(2), (0, 20): Road(4), (0, 21): Road(2)}
        mixed = crossroads()
        for e in mixed["edges"]:
            if e["edge_id"]["value"] in (7, 8):  # the south arm
                e["edge_info"]["way_id"] = 21
                e["edge_info"]["names"] = ["Side St"]
        made = self.built(mixed, roads=roads)
        assert made.crossed[0].tier == 2
        assert model.assess(made) is None

    def test_no_node_nothing_crossed_and_no_control(self) -> None:
        made = self.built({}, roads=self.roads)
        assert made.crossed == () and made.control is Control.NONE and not made.located
        assert made.incoming.tier == 2

    def test_unknown_ways_are_unknown_tiers(self) -> None:
        made = self.built(crossroads(), roads={})
        assert made.incoming.tier is None and not made.incoming.busy
        assert made.crossed[0].tier is None

    def test_riding_straight_past_a_slip_lane_along_the_road_is_nothing(self) -> None:
        """Item 195, "Flag only when you cross it": Rockville Pike past its turn
        channel, in the traffic lane, crosses no channel."""
        made = self.built(
            self.pike(), junction=self.along_pike(), roads={(0, 11): Road(4), (0, 13): Road(4)}
        )
        assert not made.slip_lane and made.links == () and made.crossed == ()
        assert model.assess(made) is None

    def pike(self, cycle_lane="none", channel_out=True):
        """Rockville Pike south-east through the node, a turn channel leaving
        it on the rider's right (heading 200) or joining from there."""
        return answer(
            [
                edge(1, 11, N, 1.0, 130.0, names=["Rockville Pike"], cycle_lane=cycle_lane),
                edge(2, 11, 901, 0.0, 130.0, names=["Rockville Pike"]),
                edge(9, 13, 909, 0.0, 200.0, use="turn_channel", link=True)
                if channel_out
                else edge(9, 13, N, 1.0, 20.0, use="turn_channel", link=True),
            ],
            [node(N)],
        )

    def along_pike(self):
        """The trace says a turn channel meets the node, as it does here."""
        return raw(
            in_way=11,
            out_way=11,
            in_heading=130.0,
            out_heading=130.0,
            others=(("turn_channel", True),),
        )

    def test_in_a_bike_lane_a_channel_leaving_on_the_right_is_crossed(self) -> None:
        """The right hook: cars turning into the channel cross the rider's lane."""
        for lane in ("dedicated", "separated"):
            made = self.built(
                self.pike(cycle_lane=lane),
                junction=self.along_pike(),
                roads={(0, 11): Road(4), (0, 13): Road(4)},
            )
            assert made.slip_lane
            assert made.links == (
                Road(4, oneway=True, names=frozenset({"way 13"}), ways=frozenset({13})),
            )
            event = model.assess(made)
            assert event.kind == "slip_lane" and event.severity == model.ORANGE
        # A shared lane is the traffic lane; a channel merging in is not crossed.
        for answered in (self.pike(cycle_lane="shared"), self.pike("dedicated", channel_out=False)):
            made = self.built(answered, junction=self.along_pike(), roads={(0, 11): Road(4)})
            assert not made.slip_lane

    def test_a_crossing_through_a_channel_crosses_it(self) -> None:
        """A crosswalk across a slip lane: the channel on both sides."""
        cross = answer(
            [
                edge(1, 40, N, 1.0, 90.0, use="footway", car=False),
                edge(2, 40, 901, 0.0, 90.0, use="footway", car=False),
                edge(5, 13, 902, 0.0, 0.0, use="turn_channel", link=True),
                edge(6, 13, N, 1.0, 0.0, use="turn_channel", link=True),
            ],
            [node(N)],
        )
        made = self.built(
            cross, junction=raw(in_way=40, out_way=40), roads={(0, 13): Road(3), (0, 40): Road(1)}
        )
        assert made.slip_lane and made.links[0].tier == 3

    def test_a_left_turn_crosses_a_channel_on_its_right(self) -> None:
        left = raw(movement=Movement.LEFT, out_edge_id=5, out_way=20, out_heading=0.0)
        five = crossroads()
        five["edges"] += [edge(12, 13, 905, 0.0, 135.0, use="turn_channel", link=True)]
        made = self.built(
            five, junction=left, roads={(0, 10): Road(2), (0, 20): Road(2), (0, 13): Road(3)}
        )
        assert made.slip_lane
        right = raw(movement=Movement.RIGHT, out_edge_id=7, out_way=20, out_heading=180.0)
        assert not self.built(five, junction=right).slip_lane

    def test_straight_on_along_one_road_continues_it(self) -> None:
        """Review r2, SHOULD_FIX 1: the same way, or a name in common."""
        assert self.built(crossroads()).continues
        renamed = crossroads()
        for e in renamed["edges"]:
            if e["edge_id"]["value"] == 2:
                e["edge_info"]["way_id"] = 11
        made = self.built(
            renamed,
            junction=raw(out_way=11),
            roads={(0, 10): Road(2), (0, 11): Road(4), (0, 20): Road(4)},
        )
        assert not made.continues
        assert model.assess(made).kind == "straight_onto"
        named = crossroads()
        for e in named["edges"]:
            if e["edge_id"]["value"] in (1, 2):
                e["edge_info"]["names"] = ["Nebel St"]
            if e["edge_id"]["value"] == 2:
                e["edge_info"]["way_id"] = 11
        made = self.built(
            named,
            junction=raw(out_way=11),
            roads={(0, 10): Road(2), (0, 11): Road(4), (0, 20): Road(4)},
        )
        assert made.continues
        # The crossing of the arterial there is still priced.
        assert model.assess(made).kind == "crossing"
        turning = self.built(
            crossroads(),
            junction=raw(movement=Movement.LEFT, out_edge_id=5, out_way=20, out_heading=0.0),
        )
        assert not turning.continues

    def test_a_turn_between_ways_of_a_shared_route_number_does_not_continue(self) -> None:
        """Review r3, mutant R16: a left from a way of MD 355 onto another way
        of MD 355 is a turn onto it, and pays the onto cost."""
        numbered = crossroads()
        for e in numbered["edges"]:
            way = e["edge_info"]["way_id"]
            e["edge_info"]["names"] = ["MD 355"] + (["Main St"] if way == 20 else [])
        left = raw(movement=Movement.LEFT, out_edge_id=5, out_way=20, out_heading=0.0)
        made = self.built(numbered, junction=left)
        assert made.incoming.names & made.outgoing.names
        assert not made.continues
        event = model.assess(made)
        assert event.kind == "left_onto" and event.flagged

    def test_a_marked_crossing_carries_through(self) -> None:
        made = self.built(crossroads(), junction=raw(in_use="pedestrian_crossing"))
        assert made.marked_crossing and not made.path_crossing

    def test_a_cycletrack_crossing_carries_through(self) -> None:
        made = self.built(crossroads(), junction=raw(in_use="cycleway", out_use="cycleway"))
        assert made.path_crossing and not made.marked_crossing

    def test_one_road_by_name_across_the_junction(self) -> None:
        """Main St one-way on one side (way 21) and two-way on the other (way
        20): one road, by its name, and not one-way where it is crossed."""
        named = answer(
            [
                edge(1, 10, N, 1.0, 90.0),
                edge(2, 10, 901, 0.0, 90.0),
                edge(6, 21, N, 1.0, 180.0, names=["Main St"]),
                edge(7, 20, 903, 0.0, 180.0, names=["Main St"]),
                edge(8, 20, N, 1.0, 0.0, names=["Main St"]),
            ],
            [node(N)],
        )
        roads = {(0, 10): Road(2), (0, 20): Road(4), (0, 21): Road(4)}
        made = self.built(named, roads=roads)
        assert made.crossed[0].oneway is False
        assert made.crossed[0].names == frozenset({"main st"})


class TestWanted:
    def test_a_junction_of_residential_streets_is_not_wanted(self) -> None:
        assert not junctions.wanted(raw(other_classes=("service_other", "residential")))

    def test_a_busy_class_road_is_wanted(self) -> None:
        assert junctions.wanted(raw())


class TestReadByTier:
    """The 2026-11-08 hunt, H5: a residential street the agencies' data rates LTS 3 or worse
    is a busy road to cross, but the class gate never read its crossings."""

    QUIET = {"other_classes": ("residential", "residential")}

    def test_a_residential_junction_is_a_candidate_for_its_tier(self) -> None:
        assert junctions.tier_candidate(raw(**self.QUIET))
        # A busy class is read already; a node where nothing is decided is not a junction.
        assert not junctions.tier_candidate(raw())
        assert not junctions.tier_candidate(raw(others=(), other_classes=()))
        assert not junctions.tier_candidate(
            raw(in_class="service_other", out_class="service_other", other_classes=("track",))
        )

    def test_one_the_table_rates_busy_is_read(self, monkeypatch) -> None:
        # Before: never asked of /locate, so it cost nothing and was never red. After: read.
        asked: list = []
        monkeypatch.setattr(junctions, "busy_by_tier", lambda points: {p[0] for p in points})
        monkeypatch.setattr(junctions, "roads_by_way", lambda *a, **k: {})

        def locate(payload: dict) -> list[dict]:
            asked.extend(payload["locations"])
            return [crossroads() for _ in payload["locations"]]

        junctions.events_of([raw(**self.QUIET)], "weekend", False, locate)
        assert asked, "the residential junction the table rates busy is read"

    def test_one_the_table_rates_quiet_asks_nothing(self, monkeypatch) -> None:
        seen: list = []

        def busy_by_tier(points):
            seen.extend(points)
            return set()

        monkeypatch.setattr(junctions, "busy_by_tier", busy_by_tier)
        monkeypatch.setattr(junctions, "roads_by_way", lambda *a, **k: {})

        def locate(payload: dict):
            raise AssertionError("a quiet residential junction does not ask")

        assert junctions.events_of([raw(**self.QUIET)], "weekend", False, locate) == []
        assert seen == [(0, LON, LAT)]

    def test_nothing_to_read_runs_no_query(self) -> None:
        assert junctions.busy_by_tier([]) == set()

    @db
    def test_the_table_says_which_nodes_a_busy_residential_street_runs_through(
        self, segment_schemas
    ) -> None:
        live, _staging = segment_schemas
        with connection.cursor() as cursor:
            for way, tier, trail, points in (
                (70, 3, False, ((LON - 0.001, LAT), (LON + 0.001, LAT))),
                (71, 2, False, ((LON - 0.001, LAT + 0.01), (LON + 0.001, LAT + 0.01))),
                (72, 4, True, ((LON - 0.001, LAT + 0.02), (LON + 0.001, LAT + 0.02))),
            ):
                cursor.execute(
                    f"INSERT INTO {live}.segment (osm_way_id, ordinal, geometry, stress_tier, "
                    "stress_rule, is_trail_class) "
                    "VALUES (%s, 0, ST_GeomFromText(%s, 4326), %s, 'test', %s)",
                    [way, line(*points), tier, trail],
                )
        segment_info.forget_columns()
        points = [(0, LON, LAT), (1, LON, LAT + 0.01), (2, LON, LAT + 0.02), (3, LON, LAT + 0.5)]
        assert junctions.busy_by_tier(points) == {0}


class TestEvents:
    """Review r1's examples, end to end through the router's answer."""

    def locate_with(self, built):
        def locate(payload: dict) -> list[dict]:
            return [built for _ in payload["locations"]]

        return locate

    @db
    def test_a_crossing_of_the_arterial_from_the_quiet_street(self, grid) -> None:
        (event,) = junctions.events_of(
            [raw()], "weekend", False, self.locate_with(crossroads(**{"in": {"stop": True}}))
        )
        assert event.kind == "crossing"
        assert event.control is Control.STOP
        assert event.severity == model.RED
        assert event.crossed_tier == 4
        assert event.reason == "Crossing a 4-lane 40 mph (64 km/h) road, stop sign on your side"

    @db
    def test_the_event_carries_the_crossed_roads_mapped_name(self, grid) -> None:
        renamed = crossroads(**{"in": {"stop": True}})
        for e in renamed["edges"]:
            if e["edge_info"]["way_id"] == 20:
                e["edge_info"]["names"] = ["MacArthur Boulevard"]
        (event,) = junctions.events_of([raw()], "weekend", False, self.locate_with(renamed))
        assert event.road_names == frozenset({"macarthur boulevard"})
        assert event.road_display == ("MacArthur Boulevard",)

    @db
    def test_the_road_under_a_bridge_deck_is_not_crossed(self, grid) -> None:
        """Way 50 passes a metre from the node on another level; the router has
        no edge of it at the node, so it is not met."""
        (event,) = junctions.events_of([raw()], "weekend", False, self.locate_with(crossroads()))
        assert event.crossed_tier == 4 and "40 mph" in event.reason

    @db
    def test_a_signalled_crossing_is_cheap_and_not_flagged(self, grid) -> None:
        signalled = answer(crossroads()["edges"], [node(N, signal=True)])
        (event,) = junctions.events_of([raw()], "weekend", False, self.locate_with(signalled))
        assert event.control is Control.SIGNAL
        # "weekend": 468a's x0.85 on the 600 ft signalised crossing.
        assert not event.flagged
        assert event.cost_ft == model.SIGNALISED_CROSSING_FT[4] * model.time_factor("weekend")

    @db
    def test_the_ride_time_prices_the_junction_when_closures_are_read_without_it(
        self, grid
    ) -> None:
        """Hunt 3 follow-up: a plan off the weekend graphs reads closures in no ride time
        (`routing.car_free_reading`), and that one value also timed the junction costs, so
        rush hour (x1.25) and night (x0.5) were lost on every such plan."""
        signalled = answer(crossroads()["edges"], [node(N, signal=True)])
        (event,) = junctions.events_of(
            [raw()], "weekday_rush", False, self.locate_with(signalled), closure_when=""
        )
        assert event.time_factor == model.time_factor("weekday_rush") == 1.25
        assert event.cost_ft == model.SIGNALISED_CROSSING_FT[4] * 1.25

    @db
    def test_closures_are_read_in_the_closure_time_not_the_ride_time(
        self, grid, monkeypatch
    ) -> None:
        """Hunt X1 kept: a weekend ride on the standard graph reads no closure (its router
        prices the closed road with cars), while the ride time still prices the junction."""
        read = []
        real = junctions.roads_by_way

        def spy(wanted, when, with_facility):
            read.append(when)
            return real(wanted, when, with_facility)

        monkeypatch.setattr(junctions, "roads_by_way", spy)
        signalled = answer(crossroads()["edges"], [node(N, signal=True)])
        (event,) = junctions.events_of(
            [raw()], "weekend", False, self.locate_with(signalled), closure_when=""
        )
        assert read == [""]
        assert event.time_factor == model.time_factor("weekend")

    @db
    def test_riding_along_the_arterial_past_a_merge_is_not_a_crossing(self, grid) -> None:
        """Review r1, B1: 16th St NW past an inbound-only merge (measured)."""
        merge = answer(
            [
                edge(1, 20, N, 1.0, 0.0),
                edge(2, 20, 901, 0.0, 13.3),
                edge(3, 20, 900, 0.0, 180.0),
                edge(9, 10, N, 1.0, 166.4),
            ],
            [node(N)],
        )
        along = raw(in_way=20, out_way=20, in_heading=0.0, out_heading=13.3)
        assert junctions.events_of([along], "weekend", False, self.locate_with(merge)) == []

    @db
    def test_a_route_through_quiet_streets_asks_the_router_nothing(self, segment_schemas) -> None:
        def locate(payload: dict):
            raise AssertionError("a neighbourhood junction does not ask")

        quiet = raw(other_classes=("residential",))
        assert junctions.events_of([quiet], "weekend", False, locate) == []

    @db
    def test_the_mass_ride_reading_colours_by_tier(self, grid) -> None:
        signalled = answer(crossroads()["edges"], [node(N, signal=True)])
        (event,) = junctions.events_of(
            [raw()], "weekend", False, self.locate_with(signalled), group=True
        )
        assert event.severity == model.RED and event.flagged


class TestTheSegmentTablesDirectionWins:
    """Mutation re-check TG2: `_with_graph` keeps the segment table's
    `road_oneway` over what the router's car arms say, in both directions. The
    table's is the graph's own direction (`StressResult.graph_oneway`,
    correctness re-check B1); the arms are a car's, and differ on a car-barred
    two-way road or a roundabout tagged `oneway=no`. Only where the table has
    nothing (NULL, the live table before its rebuild) do the arms decide."""

    @staticmethod
    def arm(way: int, into: bool, out_of: bool) -> junctions.Arm:
        return junctions.Arm(
            way, 0.0, into, out_of, None, False, frozenset({"test street"}), frozenset({way})
        )

    def test_two_way_in_the_table_stays_two_way_over_one_way_arms(self) -> None:
        arms = [self.arm(7, True, False), self.arm(7, False, True)]
        road = junctions._with_graph(Road(3, oneway=False), arms)
        assert road.oneway is False

    def test_one_way_in_the_table_stays_one_way_over_two_way_arms(self) -> None:
        arms = [self.arm(7, True, True), self.arm(7, True, True)]
        road = junctions._with_graph(Road(3, oneway=True), arms)
        assert road.oneway is True

    def test_with_nothing_in_the_table_the_arms_decide(self) -> None:
        one_way = [self.arm(7, True, False), self.arm(7, False, True)]
        assert junctions._with_graph(Road(3), one_way).oneway is True
        two_way = [self.arm(7, True, True)]
        assert junctions._with_graph(Road(3), two_way).oneway is False


class TestAReadingTheClockCutsShort:
    """Combined correctness review, S3: a `/locate` batch the plan's clock cut off is not
    a batch the router would not answer. `junctions._ask` reports it
    (`ReadingCutShort`), and the planner's reading made of the junctions read so far is
    discarded, never remembered for the answer."""

    @staticmethod
    def raws(n):
        from types import SimpleNamespace

        return [SimpleNamespace(lon=-77.0 + i * 1e-4, lat=38.9) for i in range(n)]

    def test_a_batch_cut_off_by_the_clock_is_reported(self) -> None:
        from core import junctions, routing

        def locate(payload):
            # The second batch, by its size (the batches are asked in no set order).
            if len(payload["locations"]) == 3:
                raise routing.DeadlineExceeded("no time left for locate")
            return [{} for _ in payload["locations"]]

        raws = self.raws(junctions.LOCATE_BATCH + 3)
        with pytest.raises(junctions.ReadingCutShort):
            junctions._ask(raws, range(len(raws)), 10, locate, (routing.DeadlineExceeded,))

    def test_a_batch_cut_off_by_the_clock_cancels_the_batches_not_read(self, monkeypatch) -> None:
        # Audit R4: the batches after it, still queued on the pool, are not asked.
        from concurrent.futures import Future

        from core import junctions, parallel, routing

        futures: list[Future] = []

        def submit(fn, payload):
            future: Future = Future()
            # Each batch is asked as a bicycle and as a car: the first batch answers both,
            # the second batch's bicycle ask is cut off, the rest are still queued.
            if len(futures) < 2:
                future.set_result([{} for _ in payload["locations"]])
            elif len(futures) == 2:
                future.set_exception(routing.DeadlineExceeded("no time left for locate"))
            futures.append(future)
            return future

        monkeypatch.setattr(parallel, "submit", submit)
        raws = self.raws(junctions.LOCATE_BATCH * 2 + 3)
        with pytest.raises(junctions.ReadingCutShort):
            junctions._ask(raws, range(len(raws)), 10, lambda p: [], (routing.DeadlineExceeded,))
        assert len(futures) == 6 and all(f.cancelled() for f in futures[3:])

    def test_a_batch_the_router_will_not_answer_is_left_out_as_before(self) -> None:
        from core import junctions, routing

        def locate(payload):
            raise routing.RouterUnavailable("down")

        raws = self.raws(3)
        got = junctions._ask(raws, range(3), 10, locate, (routing.DeadlineExceeded,))
        assert got == {}

    def test_without_cut_short_errors_the_clock_is_swallowed(self) -> None:
        from core import junctions, routing

        def locate(payload):
            raise routing.DeadlineExceeded("late")

        assert junctions._ask(self.raws(3), range(3), 10, locate) == {}

    def test_on_the_pool_the_batches_are_asked_at_once_and_read_in_order(self, settings) -> None:
        """Review speed-2: the batches go to the router together, not one after another,
        and each answer still lands at its own junction."""
        import threading

        from core import junctions, routing

        settings.ROUTER_PARALLEL_CALLS = 2
        both_in = threading.Barrier(2, timeout=5)
        calls = []

        def locate(payload):
            calls.append(payload)
            if len(calls) <= 2:
                both_in.wait()  # a batch asked only after the last one answered breaks this
            return [{"lon": loc["lon"]} for loc in payload["locations"]]

        raws = self.raws(junctions.LOCATE_BATCH * 2 + 3)
        got = junctions._ask(raws, range(len(raws)), 10, locate, (routing.DeadlineExceeded,))
        assert len(calls) == 3 * len(junctions.LOCATE_COSTINGS)
        assert sorted(got) == list(range(len(raws)))
        assert all(got[i]["lon"] == raws[i].lon for i in got)

    def test_the_planners_reading_raises_and_is_not_remembered(self, monkeypatch) -> None:
        from core import junctions, refine, routing

        def cut(*a, **k):
            raise junctions.ReadingCutShort("2 of 60 junctions read")

        monkeypatch.setattr(junctions, "events_of", cut)
        ctx = refine.Context(
            variant="standard", request={}, costing={}, when="weekday_offpeak",
            deadline=routing.Deadline(routing.clock() + 40, 35), traces={}, points=[],
            roadway_only=False, with_facility=False, group=False, rate=10.0, weight=1.0,
            quiet_cost=1.0,
        )  # fmt: skip
        with pytest.raises(routing.DeadlineExceeded):
            refine.events_of_raws([], ctx, ctx.deadline)

    def test_the_planner_asks_for_the_clock_to_cut_its_readings_short(self, monkeypatch) -> None:
        from core import junctions, refine, routing

        seen = {}

        def spy(*args, **kwargs):
            seen.update(kwargs)
            return []

        monkeypatch.setattr(junctions, "events_of", spy)
        ctx = refine.Context(
            variant="standard", request={}, costing={}, when="weekday_offpeak",
            deadline=routing.Deadline(routing.clock() + 40, 35), traces={}, points=[],
            roadway_only=False, with_facility=False, group=False, rate=10.0, weight=1.0,
            quiet_cost=1.0,
        )  # fmt: skip
        assert refine.events_of_raws([], ctx, ctx.deadline) == []
        assert seen["cut_short"] == (routing.DeadlineExceeded,)


@pytest.mark.parametrize("kind", ["car", "bus", "truck", "taxi"])
def test_an_edge_any_motor_traffic_drives_is_a_road_crossed(kind) -> None:
    # US 219 Truck at Ridgway PA: closed to cars, open to trucks.
    assert junctions._car({"edge": {"access": {"car": False, "bus": False, kind: True}}})
    assert not junctions._car({"edge": {"access": {"car": False, "bicycle": True}}})
