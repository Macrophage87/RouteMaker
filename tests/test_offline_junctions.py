"""What the no-signal squares charge for each movement through a junction
(`pipeline.offline_junctions`), priced by the server's own junction model. Synthetic roads only."""

from __future__ import annotations

import gzip
import json
import math
import time

import pytest

from pipeline import forked, offline_squares, schema, writers
from pipeline.offline_junctions import (
    AVOID,
    ORANGE,
    RED_HALVES,
    STEP_FT,
    Line,
    Piece,
    Ratings,
    Sign,
    node_prices,
    read_prices,
    sign_of,
)
from pipeline.offline_network import OfflineWay
from pipeline.offline_turns import (
    ENDS_MAX,
    EXTRAS,
    PRICES_FILE,
    NodePrices,
    read_prices_of,
    write_prices,
)
from pipeline.rebuild import RebuildTimedOut
from routemaker import intersections as model

NONE = Ratings({})
LON, LAT = -77.03, 38.9
K = 111_195


def at(east: float, north: float) -> tuple[float, float]:
    return LON + east / (K * math.cos(math.radians(LAT))), LAT + north / K


def line(way, nodes, points, tier=1, *, trail=False, ridden=True, direction=0, name=None, **road):
    piece = Piece(model.Road(tier, **{"oneway": bool(direction), **road}), trail, False, "none", ())
    places = tuple(at(*p) for p in points)
    return Line(way, tuple(nodes), places, name or f"Way {way}", ridden, direction, (piece,))


def corner(tier=4, **busy) -> list[Line]:
    """A quiet street north to south (nodes 1, 5, 2) across a busy road (3, 5, 4) at node 5."""
    return [
        line(10, [1, 5, 2], [(0, 200), (0, 0), (0, -200)]),
        line(20, [3, 5, 4], [(-200, 0), (0, 0), (200, 0)], tier, **{"speed_mph": 35, **busy}),
    ]


def priced(lines, signs=None, **ratings) -> dict[int, dict[tuple[int, int], tuple[int, int]]]:
    """By node, by (the node come from, the node gone to): feet and extra."""
    given = {"raters": {}, **ratings}
    return {
        found.node: {
            (found.ends[a][1], found.ends[b][1]): (steps * STEP_FT, extra)
            for a, b, steps, extra in found.moves
        }
        for found in node_prices(lines, signs or {}, Ratings(**given))
    }


def test_a_side_street_pays_to_cross_a_busy_road_by_the_movement():
    moves = priced(corner())[5]
    straight, red = moves[1, 2]
    assert straight >= model.RED_MIN_FT and red == RED_HALVES
    assert moves[2, 1] == moves[1, 2]
    # From the north, east is a left and west a right; along the busy road is next to free.
    assert moves[1, 4][0] == pytest.approx(1.5 * straight, abs=STEP_FT)
    assert moves[1, 3][0] == pytest.approx(0.1 * straight, abs=STEP_FT)
    assert (3, 4) not in moves and (4, 3) not in moves


def test_the_price_is_the_server_models_own():
    side, busy = model.Road(1), model.Road(4, speed_mph=35, oneway=False)
    own = model.assess(
        model.Junction(
            0.0, LON, LAT, model.Movement.STRAIGHT, side, side, (busy,), model.Control.NONE
        )
    )
    assert priced(corner())[5][1, 2][0] == round(own.cost_ft / STEP_FT) * STEP_FT


@pytest.mark.parametrize("where", ["at the node", "on a stop line up the busy road"])
def test_a_signal_makes_the_crossing_cheap(where):
    lines, signs = corner(), {5: Sign("signal")}
    if where != "at the node":
        lines[1] = line(20, [3, 9, 5, 4], [(-200, 0), (-18, 0), (0, 0), (200, 0)], 4, speed_mph=35)
        signs = {9: Sign("signal", 1)}
    assert priced(lines, signs)[5][1, 2] == (model.SIGNALISED_CROSSING_FT[4], 0)


def test_an_all_way_stop_is_next_to_free_and_a_stop_for_the_rider_alone_is_not():
    assert (1, 2) not in priced(corner(), {5: Sign("stop")})[5]
    own = {5: Sign("stop", minor=True)}
    assert priced(corner(), own)[5][1, 2] == priced(corner())[5][1, 2]


def test_a_trail_pays_to_cross_a_road_closed_to_bicycles():
    lines = [
        line(10, [1, 5, 2], [(0, 200), (0, 0), (0, -200)], trail=True),
        line(20, [3, 5, 4], [(-200, 0), (0, 0), (200, 0)], 4, ridden=False, speed_mph=45),
    ]
    moves = priced(lines)[5]
    assert set(moves) == {(1, 2), (2, 1)}
    assert moves[1, 2][0] >= model.ORANGE_MIN_FT


def test_a_divided_road_is_paid_for_once():
    def road(way, nodes, north, direction):
        points = [(-200, north), (0, north), (200, north)]
        return line(way, nodes, points, 4, direction=direction, name="Route 1", speed_mph=45)

    lines = [
        line(10, [1, 5, 6, 2], [(0, 200), (0, 0), (0, -15), (0, -200)]),
        road(20, [3, 5, 4], 0, -1),
        road(21, [7, 6, 8], -15, 1),
    ]
    found = priced(lines)
    near, far = found[5][1, 6], found[6][5, 2]
    alone = priced([lines[0], lines[1]])[5][1, 6]
    assert near[0] + far[0] == pytest.approx(model.MEDIAN_REFUGE_FACTOR * alone[0], abs=2 * STEP_FT)
    assert near[1] + far[1] == RED_HALVES
    # A signal mapped at one carriageway only holds the traffic at both.
    signed = priced(lines, {5: Sign("signal")})
    assert signed[6][5, 2][0] < model.ORANGE_MIN_FT


def test_the_raters_rating_sets_the_price():
    def rated(cross):
        where = at(0, 0)
        rater = model.RaterRating(*where, (cross, None, None), (None,) * 3)
        return priced(corner(), raters={5: rater})[5]

    assert rated(5.0)[1, 2] == (round(model.RATER_COST_FT[5.0] / STEP_FT) * STEP_FT, RED_HALVES)
    assert (1, 2) not in rated(1.5)


def test_an_orange_junction_is_told_from_one_that_is_not_flagged():
    """Only a flagged junction's feet can make a longer route worth its miles."""
    orange = priced(corner(3, speed_mph=30))[5]
    feet = {move: found for move, found in orange.items() if found[1] != RED_HALVES}
    assert {extra for _, extra in feet.values()} == {0, ORANGE}
    for ft, extra in feet.values():
        if extra == ORANGE:
            assert ft >= model.ORANGE_MIN_FT - STEP_FT
        else:
            assert ft <= model.ORANGE_MIN_FT


def test_an_avoid_rated_junction_is_marked_on_every_movement():
    moves = priced(corner(), avoid=(at(5, 0),))[5]
    assert len(moves) == 12 and {extra for _, extra in moves.values()} == {AVOID}


def test_a_movement_the_wrong_way_down_a_one_way_street_has_no_price():
    lines = corner()
    lines[0] = line(10, [1, 5, 2], [(0, 200), (0, 0), (0, -200)], direction=1)
    moves = priced(lines)[5]
    assert (1, 2) in moves and all(came != 2 and to != 1 for came, to in moves)


def test_quiet_streets_have_no_prices():
    assert priced(corner(tier=1, speed_mph=20)) == {}


def test_the_packed_form_is_read_back():
    found = NodePrices(5, ((10, 1), (10, 2)), ((0, 1, 200, 2),))
    assert NodePrices.unpack(5, found.pack()) == found


@pytest.mark.parametrize(
    ("tags", "marks", "sign"),
    [
        ({"highway": "traffic_signals"}, {}, Sign("signal")),
        (
            {"highway": "traffic_signals", "traffic_signals:direction": "backward"},
            {},
            Sign("signal", -1),
        ),
        ({"highway": "stop", "direction": "forward"}, {}, Sign("stop", 1)),
        ({"highway": "stop", "stop": "minor"}, {}, Sign("stop", 0, True)),
        ({"highway": "give_way"}, {}, Sign("yield")),
        ({"highway": "crossing", "crossing": "traffic_signals"}, {}, Sign("signal")),
        ({"highway": "crossing", "crossing": "uncontrolled"}, {"marked": True}, None),
        ({"highway": "crossing"}, {"marked": True}, Sign("signal")),
        ({"highway": "crossing", "crossing": "unmarked"}, {"agency": True}, Sign("signal")),
        ({"highway": "stop"}, {"agency": True}, Sign("signal")),
        ({"highway": "crossing", "bicycle": "no"}, {"agency": True}, None),
        ({"highway": "motorway_junction"}, {"marked": True}, None),
    ],
)
def test_signs_are_read_as_the_routers_transform_reads_them(tags, marks, sign):
    assert sign_of(tags, **marks) == sign


# --- In the squares ---


def _way(found: Line, level2=2) -> OfflineWay:
    return OfflineWay(
        found.way_id, found.node_ids, found.points, level2, 0, found.direction, found.name
    )


def _cut(tmp_path, ways, prices=()):
    out = tmp_path / f"out-{len(list(tmp_path.iterdir()))}"
    out.mkdir()
    found = offline_squares.cut_squares(ways, (), out, tmp_path, prices)
    return {
        key: json.loads(gzip.decompress((out / f"sq-{key}.json.gz").read_bytes())) for key in found
    }


def moves_of(square: dict) -> dict[tuple[int, int, int], int]:
    """(node place, end in, end out): price."""
    turns, node, i, found = square["turns"], 0, 0, {}
    for gap, count in zip(turns["at"][::2], turns["at"][1::2], strict=True):
        node += gap
        for move, price in zip(turns["moves"][i:i + count], turns["prices"][i:i + count],
                               strict=True):  # fmt: skip
            found[node, move // ENDS_MAX, move % ENDS_MAX] = price
        i += count
    return found


def test_a_square_carries_its_junctions_prices_by_its_own_stretch_ends(tmp_path):
    lines = corner()
    prices = list(node_prices(lines, {}, Ratings({})))
    (square,) = _cut(tmp_path, map(_way, lines), prices).values()
    edges = [square["edges"][i:i + 6] for i in range(0, len(square["edges"]), 6)]  # fmt: skip
    assert len(edges) == 4
    moves = moves_of(square)
    centre = next(iter(moves))[0]
    ends = [(e, side) for e, edge in enumerate(edges) for side in (0, 1) if edge[side] == centre]
    # The crossing of the busy road is between the two stretches of the quiet street (way 10).
    quiet = [k for k, (e, _) in enumerate(ends) if square["names"][edges[e][5]] == "Way 10"]
    assert moves[centre, quiet[0], quiet[1]] % EXTRAS == RED_HALVES
    assert square["turns"]["own"] == []


def test_a_square_with_no_prices_is_as_it_was(tmp_path):
    (square,) = _cut(tmp_path, map(_way, corner())).values()
    assert "turns" not in square


def test_a_trail_is_cut_where_it_crosses_a_road_that_is_not_in_the_network(tmp_path):
    lines = [
        line(10, [1, 5, 2], [(0, 200), (0, 0), (0, -200)], trail=True),
        line(20, [3, 5, 4], [(-200, 0), (0, 0), (200, 0)], 4, ridden=False),
    ]
    prices = list(node_prices(lines, {}, Ratings({})))
    (square,) = _cut(tmp_path, [_way(lines[0])], prices).values()
    assert len(square["edges"]) == 12 and len(moves_of(square)) == 2


def test_a_border_junction_has_the_same_movements_in_each_square(tmp_path):
    """The quiet street's south end and the busy road's west end start in other squares."""
    west = -77.0
    shift = (west - LON) * K * math.cos(math.radians(LAT))

    def move(points):
        return [(x + shift, y) for x, y in points]

    lines = [
        line(10, [1, 5, 2], move([(0, 200), (0, 0), (0, -200)])),
        line(20, [3, 5, 4], move([(-200, 0), (0, 0), (200, 0)]), 4, speed_mph=35),
    ]
    prices = list(node_prices(lines, {}, Ratings({})))
    squares = _cut(tmp_path, map(_way, lines), prices)
    assert len(squares) == 2
    turns = [square["turns"] for square in squares.values()]
    assert turns[0]["moves"] == turns[1]["moves"] and turns[0]["prices"] == turns[1]["prices"]
    own = [n for t in turns for n in t["own"][0]]
    assert sorted(own) == [0, 1, 2, 3], "each stretch end is one square's"


def test_the_prices_are_kept_beside_the_squares_for_the_corridor(tmp_path):
    lines = corner()
    prices = list(node_prices(lines, {}, Ratings({})))
    _cut(tmp_path, map(_way, lines), prices)
    (path,) = tmp_path.glob(f"*/{PRICES_FILE}")
    assert read_prices_of(path, [1, 2, 5, 99]) == {5: prices[0].pack()}


def test_the_prices_file_gives_the_nodes_asked_for_alone(tmp_path):
    kept = {n: NodePrices(n, ((n, 1), (n, 2)), ((0, 1, n % 200, 0),)).pack() for n in (7, 30, 900)}
    path = tmp_path / PRICES_FILE
    write_prices(path, kept)
    assert read_prices_of(path, [900, 7, 8, 1000, 7]) == {7: kept[7], 900: kept[900]}
    assert read_prices_of(tmp_path / "none", [7]) == {}


@pytest.mark.parametrize("left", [0, 5, 12, 40, 70, -1])
def test_a_prices_file_cut_short_answers_no_prices_and_says_so(tmp_path, caplog, left):
    kept = {n: NodePrices(n, ((n, 1), (n, 2)), ((0, 1, 9, 0),)).pack() for n in (7, 30, 900)}
    path = tmp_path / PRICES_FILE
    write_prices(path, kept)
    path.write_bytes(path.read_bytes()[:left])
    assert read_prices_of(path, kept) == {}
    assert "junction prices not read" in caplog.text


def test_a_corridor_is_answered_without_prices_where_their_file_is_cut_short(
    tmp_path, settings, monkeypatch
):
    from core import offline_network

    settings.TILES_DIR = tmp_path
    folder = tmp_path / "offline-packs" / "packs-20261226T030000Z"
    folder.mkdir(parents=True)
    write_prices(folder / PRICES_FILE, {p.node: p.pack() for p in node_prices(corner(), {}, NONE)})
    manifest = {"v": 2, "dir": folder.name, "build_id": "20261226T030000Z", "squares": {}}
    (folder.parent / "manifest.json").write_text(json.dumps(manifest))
    ways = [_way(found) for found in corner()]
    monkeypatch.setattr(offline_network, "corridor_ways", lambda line, width_m: ways)
    route = [at(0, 200), at(0, -200)]
    whole = offline_network.corridor_graph(route)
    assert whole.pop("turns")["at"]
    prices = folder / PRICES_FILE
    prices.write_bytes(prices.read_bytes()[:-10])
    assert offline_network.corridor_graph(route) == whole


# --- From the maps tables ---

SCHEMA = "junctions_test"


@pytest.mark.django_db(transaction=True)
def test_the_prices_are_read_from_the_maps_tables(monkeypatch):
    from django.db import connection

    schema.reset_segment_schema(SCHEMA)
    try:
        trail, road = corner()
        ways = writers.OfflineWayWriter(SCHEMA)
        ways.add(_way(trail))
        ways.close()
        with connection.cursor() as cursor:
            for found, tier in ((trail, 1), (road, 4)):
                text = "LINESTRING(" + ",".join(f"{x} {y}" for x, y in found.points) + ")"
                cursor.execute(
                    f"INSERT INTO {SCHEMA}.segment (osm_way_id, ordinal, geometry, stress_tier,"
                    " stress_rule, road_speed_mph)"
                    " VALUES (%s, 0, ST_GeomFromText(%s, 4326), %s, 'x', 35)",
                    [found.way_id, text, tier],
                )
        barred = [(road.way_id, road.node_ids, road.points, road.name)]
        assert writers.write_offline_junctions(SCHEMA, barred, []) == (1, 0)
        (open_road,) = read_prices(SCHEMA)
        assert open_road.node == 5
        with connection.cursor() as cursor:
            cursor.execute(f"TRUNCATE {SCHEMA}.offline_barred")
        writers.write_offline_junctions(SCHEMA, barred, [(5, *at(0, 0), Sign("signal"))])
        (signalled,) = read_prices(SCHEMA)
        assert max(m[2] for m in signalled.moves) < max(m[2] for m in open_road.moves)
        # Out of time: it stops, in this process as in the forked ones.
        with pytest.raises(RebuildTimedOut, match="junction pricing"):
            list(read_prices(SCHEMA, workers=1, deadline=time.monotonic() - 1))
        monkeypatch.setattr("pipeline.offline_junctions.PRICING_MAX_S", -1)
        with pytest.raises(RebuildTimedOut, match="junction pricing"):
            list(read_prices(SCHEMA, workers=1))
        monkeypatch.undo()
        # A map built before the tables still has its squares, with no prices.
        with connection.cursor() as cursor:
            cursor.execute(f"DROP TABLE {SCHEMA}.offline_sign")
        assert list(read_prices(SCHEMA)) == []
    finally:
        schema.drop_segment_schema(SCHEMA)


@pytest.mark.skipif(not forked.can_fork(), reason="needs fork")
@pytest.mark.django_db(transaction=True)
def test_forked_processes_give_what_one_gives(monkeypatch):
    """The same prices in the same order, each child on a connection of its own."""
    from django.db import connection

    schema.reset_segment_schema(SCHEMA)
    try:
        ways, barred = writers.OfflineWayWriter(SCHEMA), []
        with connection.cursor() as cursor:
            for i in range(40):
                east, first = 700 * (i % 8), 10 * i
                north = 700 * (i // 8)
                quiet = line(first + 1, [first + 1, first + 5, first + 2],
                             [(east, north + 200), (east, north), (east, north - 200)])  # fmt: skip
                busy = line(first + 2, [first + 3, first + 5, first + 4],
                            [(east - 200, north), (east, north), (east + 200, north)])  # fmt: skip
                ways.add(_way(quiet))
                barred.append((busy.way_id, busy.node_ids, busy.points, busy.name))
                for found, tier in ((quiet, 1), (busy, 3 + i % 2)):
                    text = "LINESTRING(" + ",".join(f"{x} {y}" for x, y in found.points) + ")"
                    cursor.execute(
                        f"INSERT INTO {SCHEMA}.segment (osm_way_id, ordinal, geometry, stress_tier,"
                        " stress_rule, road_speed_mph)"
                        " VALUES (%s, 0, ST_GeomFromText(%s, 4326), %s, 'x', 35)",
                        [found.way_id, text, tier],
                    )
        ways.close()
        writers.write_offline_junctions(SCHEMA, barred, [])
        alone = [(p.node, p.pack()) for p in read_prices(SCHEMA, workers=1)]
        forks = []
        run = forked.map_slices

        def counted(*args, **kwargs):
            forks.append(args[2])
            return run(*args, **kwargs)

        monkeypatch.setattr(forked, "map_slices", counted)
        monkeypatch.setattr(forked, "available_cores", lambda: 3)
        together = [(p.node, p.pack()) for p in read_prices(SCHEMA, workers=3)]
        assert forks == [3]
        assert len(alone) == 40 and together == alone
        # Past its deadline the forked pricing is killed.
        with pytest.raises(RebuildTimedOut):
            list(read_prices(SCHEMA, workers=3, deadline=time.monotonic()))
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            assert cursor.fetchone() == (1,), "this process's own connection still works"
    finally:
        schema.drop_segment_schema(SCHEMA)
