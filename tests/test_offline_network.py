"""The road network a phone searches with no signal (pipeline.offline_network, 2026-11-12)."""

from __future__ import annotations

import gzip
import json
import math

import pytest

from core import offline_network, offline_packs, ratelimit
from pipeline import offline_squares
from pipeline.offline_network import (
    AVOID_LEVEL2,
    EDGE_ONEWAY,
    EDGE_SIDEWALK,
    EDGE_UNPAVED,
    EDGE_WALK,
    OfflineWay,
    bicycle_direction,
    level2_of,
    offline_way,
    ridden_sidewalk,
    split_edges,
)
from pipeline.offline_turns import ENDS_MAX, EXTRAS, PRICES_FILE, NodePrices


def test_bicycle_direction_reads_oneway_contraflow_and_its_own_tag():
    assert bicycle_direction({}) == 0
    assert bicycle_direction({"oneway": "yes"}) == 1
    assert bicycle_direction({"oneway": "-1"}) == -1
    assert bicycle_direction({"oneway": "yes", "oneway:bicycle": "no"}) == 0
    assert bicycle_direction({"oneway": "yes", "cycleway": "opposite_lane"}) == 0
    assert bicycle_direction({"oneway": "yes", "cycleway:left": "opposite_track"}) == 0
    assert bicycle_direction({"junction": "roundabout"}) == 1
    assert bicycle_direction({"junction": "roundabout", "oneway": "no"}) == 0
    assert bicycle_direction({"oneway:bicycle": "-1"}) == -1


def test_levels_are_doubled_with_half_steps_and_avoid_at_ten():
    assert level2_of(1, False) == 2
    assert level2_of(3, True) == 7
    assert level2_of(4, True) == 9
    assert level2_of(5, False) == AVOID_LEVEL2
    assert level2_of(5, True) == AVOID_LEVEL2


def _way(**kw):
    base = dict(
        osm_id=1,
        tags={"highway": "residential", "name": "A Street"},
        node_ids=[10, 11, 12],
        located=[0, 1, 2],
        coordinates=[(-77.0, 38.9), (-77.001, 38.9), (-77.002, 38.9)],
        tier=2,
        half=False,
        access_reason=None,
        walk_bike=False,
        unpaved=False,
        mtb_only=False,
    )
    base.update(kw)
    return offline_way(
        base.pop("osm_id"),
        base.pop("tags"),
        base.pop("node_ids"),
        base.pop("located"),
        base.pop("coordinates"),
        **base,
    )


def test_closed_and_singletrack_ways_are_left_out():
    assert _way() is not None
    assert _way(access_reason="private") is None
    assert _way(access_reason="motorway") is None
    assert _way(access_reason="override_open") is not None
    assert _way(access_reason="bicycle_use_sidepath") is not None
    assert _way(mtb_only=True) is None
    assert _way(tags={"name": "No highway"}) is None
    assert _way(coordinates=[(-77.0, 38.9)], located=[0], node_ids=[10]) is None


@pytest.mark.parametrize(
    "tags",
    [
        {"highway": "construction", "construction": "motorway"},
        {"highway": "proposed", "bicycle": "yes"},
        {"highway": "raceway"},
        {"highway": "platform"},
        {"highway": "corridor", "indoor": "yes"},
        {"highway": "elevator"},
        {"highway": "via_ferrata", "bicycle": "yes"},
        {"highway": "busway"},
        {"highway": "motorway"},
        {"highway": "footway"},
        {"highway": "footway", "footway": "sidewalk"},
        {"highway": "footway", "cycleway": "no"},
        {"highway": "pedestrian"},
        {"highway": "bridleway"},
        {"highway": "path", "vehicle": "agricultural"},
        {"highway": "path", "vehicle": "psv"},
        {"highway": "busway", "vehicle": "private"},
        {"highway": "motorway", "vehicle": "yes"},
    ],
)
def test_a_way_the_router_keeps_closed_is_left_out(tags):
    assert _way(tags=tags) is None


@pytest.mark.parametrize(
    "tags",
    [
        {"highway": "footway", "bicycle": "yes"},
        {"highway": "footway", "bicycle": "dismount"},
        {"highway": "footway", "bicycle": "destination"},
        {"highway": "footway", "bicycle:forward": "yes"},
        {"highway": "footway", "cycleway": "crossing"},
        {"highway": "footway", "vehicle": "yes"},
        {"highway": "pedestrian", "bicycle_road": "yes"},
        {"highway": "pedestrian", "cyclestreet": "yes"},
        {"highway": "elevator", "bicycle": "yes"},
        {"highway": "busway", "vehicle": "yes"},
        {"highway": "busway", "cycleway": "lane"},
        {"highway": "corridor", "bicycle_road": "yes"},
        {"highway": "motorway", "bicycle": "designated"},
        {"highway": "path"},
        {"highway": "cycleway"},
        {"highway": "steps"},
        {"highway": "track"},
        {"highway": "service", "access": "destination"},
        {"highway": "trunk_link"},
    ],
)
def test_a_way_the_router_rides_stays_in(tags):
    assert _way(tags=tags) is not None


def test_a_contraflow_lane_opens_a_footway_against_its_order_alone():
    for tags in ({"cycleway": "opposite_lane"}, {"cycleway:left": "opposite_track"}):
        for highway in ("footway", "busway"):
            assert _way(tags={"highway": highway, **tags}).direction == -1
    assert _way(tags={"highway": "path", "cycleway": "opposite_lane"}).direction == 0


def test_a_footway_the_rebuild_opens_stays_in():
    """A ridden sidewalk, a station's way in, a short link: no tag of their own says so."""
    sidewalk = {"highway": "footway", "footway": "sidewalk"}
    assert _way(tags=sidewalk) is None
    assert _way(tags=sidewalk, opened=True) is not None
    assert _way(tags=sidewalk, opened=True, access_reason="cbd_sidewalk") is None


def test_flags_and_located_nodes():
    way = _way(walk_bike=True, unpaved=True, node_ids=[9, 10, 11, 12], located=[1, 2, 3])
    assert way.flags == EDGE_WALK | EDGE_UNPAVED
    assert way.node_ids == (10, 11, 12)
    assert _way(tags={"highway": "steps"}).flags & EDGE_WALK


def test_a_ridden_sidewalk_is_flagged_as_the_route_line_marks_it():
    """The phone draws a sidewalk as grey concrete, as an online route does (2026-12-14: a
    ride's no-signal way back drew a signed sidewalk path red): flagged by the route line's own
    rule, and a way without it keeps its flags as before."""
    from routemaker import sidewalks
    from routemaker.facility import SHARED_SIDEWALK_PREFIX

    assert ridden_sidewalk(sidewalks.LAST_RESORT_RULE, False, None)
    # An override row's rating (a rater's side path) is no sidewalk on the route line.
    assert not ridden_sidewalk(sidewalks.LAST_RESORT_RULE, True, None)
    assert ridden_sidewalk("path", False, SHARED_SIDEWALK_PREFIX + "Little Falls Parkway")
    assert not ridden_sidewalk("path", False, "Little Falls Parkway")
    assert not ridden_sidewalk(None, False, None)
    sidewalk = _way(
        tags={"highway": "footway", "footway": "sidewalk"}, tier=1, sidewalk=True, opened=True
    )
    assert sidewalk.flags == EDGE_SIDEWALK
    assert sidewalk.level2 == 2
    assert _way().flags & EDGE_SIDEWALK == 0
    # Cut into edges, the flag rides along.
    assert all(edge.flags & EDGE_SIDEWALK for edge in split_edges([sidewalk]))


def _ow(osm_id, nodes, direction=0, name=None):
    return OfflineWay(
        osm_id=osm_id,
        node_ids=tuple(nodes),
        coordinates=tuple((-77.0 + n * 0.001, 38.9) for n in nodes),
        level2=2,
        flags=0,
        direction=direction,
        name=name,
    )


def test_ways_are_cut_at_shared_nodes_only():
    # Way 1 runs 1-2-3-4; way 2 meets it at 3. Node 2 is no junction.
    edges = split_edges([_ow(1, [1, 2, 3, 4]), _ow(2, [3, 7])])
    pairs = sorted((e.a_node, e.b_node) for e in edges)
    assert pairs == [(1, 3), (3, 4), (3, 7)]
    first = next(e for e in edges if (e.a_node, e.b_node) == (1, 3))
    assert len(first.coordinates) == 3
    assert 150 < first.length_m < 200


def test_one_way_against_the_way_is_turned_round():
    (edge,) = split_edges([_ow(1, [1, 2], direction=-1)])
    assert (edge.a_node, edge.b_node) == (2, 1)
    assert edge.flags & EDGE_ONEWAY
    (both,) = split_edges([_ow(1, [1, 2])])
    assert not both.flags & EDGE_ONEWAY


def test_a_loop_way_keeps_its_ring():
    edges = split_edges([_ow(1, [1, 2, 3, 1])])
    assert len(edges) == 1
    assert edges[0].a_node == edges[0].b_node == 1


def test_level_factors_rise_with_stress_and_follow_the_ride_type(settings):
    from core.offline_network import level_factors

    calm = level_factors("novice")
    fast = level_factors("fast")
    assert len(calm) == 15
    assert calm[2] == 1.0
    assert calm[2] <= calm[6] < calm[8] < calm[10]
    assert calm[10] >= 2 * calm[8]
    # A calmer ride type prices LTS 3 higher than a fast one.
    assert calm[6] > fast[6]
    # The junctions' prices are the plan's own, and rise with the stress slider too.
    from core import refine, routing

    weight, red_s, avoid_s = level_factors("default", 70)[11:14]
    assert weight == refine.intersection_weight(70) == 1.0
    assert red_s == pytest.approx(refine.red_detour_s_for(70), abs=0.1)
    assert avoid_s == pytest.approx(1800 / refine.QUIET_COST_FACTOR, abs=0.1)
    assert level_factors("default", 0)[11] < weight and level_factors("default", 0)[12] < red_s
    # The metres a longer route may add for each of LTS 3 it saves, as the plan's worth rule has it.
    assert level_factors("default", 70)[14] == 1.0
    assert level_factors("default", 100)[14] == refine.WORTH_DEFAULT
    # Then the levels at each busier position of the plan's direct guard; none at the top.
    assert (70, *offline_network.GUARD_STRESS) == routing.FIT_STRESS_LADDER
    held = level_factors("default", 70)
    assert held[15:26] == level_factors("default", 40)[:11]
    assert held[26:] == level_factors("default", 0)[:11]
    assert len(level_factors("default", 40)) == 26
    assert len(level_factors("default", 0)) == len(level_factors("default", 100)) == 15
    # An unknown ride type is priced as Default.
    assert level_factors("no-such-type") == level_factors("default")


# --- POST /api/offline/network: a real route's line, and load protection ------------------------

api_db = pytest.mark.django_db(transaction=True)


def _line(points: int, east_m: float = 30_000) -> list[list[float]]:
    """`points` points running `east_m` east across DC, six decimals as the phone sends."""
    k = 111_195 * math.cos(math.radians(38.9))
    return [[round(-77.05 + (i * east_m / (points - 1)) / k, 6), 38.9] for i in range(points)]


def _post(client, line, **headers):
    return client.post(
        "/api/offline/network",
        data=json.dumps({"line": line, "preset": "default"}),
        content_type="application/json",
        **headers,
    )


@api_db
def test_a_real_routes_line_is_taken(client) -> None:
    """1,500 points, what the phone sends at most, is about 35 KB: over the 8 KB every other
    JSON endpoint takes, so it was refused (400) before the endpoint took a body of its own
    size and every rider went without a way back (the v0.26.0 release review)."""
    line = _line(1500)
    assert len(json.dumps({"line": line})) > 8 * 1024
    answer = _post(client, line, HTTP_X_FORWARDED_FOR="198.51.100.70")
    # No map built in the test database: not built, never refused for its size.
    assert answer.status_code in (200, 503), answer.content
    assert answer.status_code == 200 or answer.json()["error"] in ("not_built", "too_slow")


@api_db
def test_a_line_too_long_or_too_many_points_is_refused(client) -> None:
    too_far = _line(50, east_m=offline_network.MAX_LINE_M + 10_000)
    assert _post(client, too_far, HTTP_X_FORWARDED_FOR="198.51.100.71").status_code == 400
    too_many = _line(offline_network.MAX_LINE_POINTS + 1)
    assert _post(client, too_many, HTTP_X_FORWARDED_FOR="198.51.100.72").status_code == 400


@api_db
def test_one_fetch_at_a_time_per_client_from_the_tile_pool(client) -> None:
    """Load protection: one fetch per client and no more at once than the tile pool's slots,
    so a burst never holds more workers than the pools already allow. Before, a client's
    burst inside the per-minute limit ran every fetch at once."""
    from test_route_api import hold_slots

    limit = ratelimit.OFFLINE_NETWORK_IN_FLIGHT
    assert limit.total_class == ratelimit.TILES_IN_FLIGHT.total_class
    key = ratelimit._client_lock_id(ratelimit.client_key("198.51.100.73"))
    mine = hold_slots([(ratelimit._LOCK_CLASS_CLIENT + limit.scope_id * 64, key)])
    try:
        refused = _post(client, _line(10), HTTP_X_FORWARDED_FOR="198.51.100.73")
        other = _post(client, _line(10), HTTP_X_FORWARDED_FOR="198.51.100.74")
    finally:
        mine.close()
    assert refused.status_code == 429 and int(refused["Retry-After"]) >= 1
    assert other.status_code != 429
    pool = hold_slots([(limit.total_class, s) for s in range(limit.total)])
    try:
        full = _post(client, _line(10), HTTP_X_FORWARDED_FOR="198.51.100.75")
    finally:
        pool.close()
    assert full.status_code == 503 and int(full["Retry-After"]) >= 1


@api_db
def test_not_built_and_too_slow_are_said_as_such(client, monkeypatch) -> None:
    """Only a slow read is worth asking again: the next one finds more of the area in memory."""
    for error, said, again in (
        (offline_network.NotBuilt, "not_built", None),
        (offline_network.TooSlow, "too_slow", "3"),
    ):

        def refuse(line, width_m=offline_network.CORRIDOR_M, error=error):
            raise error

        monkeypatch.setattr(offline_network, "corridor_graph", refuse)
        answer = _post(client, _line(10), HTTP_X_FORWARDED_FOR="198.51.100.76")
        assert answer.status_code == 503
        assert answer.json() == {"error": said}
        assert answer.get("Retry-After") == again


@api_db
def test_the_line_is_never_logged(client, monkeypatch, caplog) -> None:
    """Map data for an area: the route's line is not kept or logged, answered or refused."""
    import logging

    caplog.set_level(logging.DEBUG)
    line = _line(20)
    _post(client, line, HTTP_X_FORWARDED_FOR="198.51.100.77")

    def fail(line, width_m=offline_network.CORRIDOR_M):
        raise RuntimeError("boom")

    monkeypatch.setattr(offline_network, "corridor_graph", fail)
    _post(client, line, HTTP_X_FORWARDED_FOR="198.51.100.78")
    logged = caplog.text
    assert "boom" in logged or caplog.records, "the failure itself is logged"
    assert not any(f"{lon:.5f}" in logged for lon, _ in line), "a point of the line was logged"


@api_db
def test_twelve_a_minute_then_refused(client, monkeypatch) -> None:
    from test_ratelimit import in_one_window

    def refuse(line, width_m=offline_network.CORRIDOR_M):
        raise offline_network.NotBuilt

    monkeypatch.setattr(offline_network, "corridor_graph", refuse)
    limit = ratelimit.OFFLINE_NETWORK

    def attempt(n):
        address = f"198.51.100.{90 + n}"
        statuses = [
            _post(client, _line(5), HTTP_X_FORWARDED_FOR=address).status_code
            for _ in range(limit.requests)
        ]
        return statuses, _post(client, _line(5), HTTP_X_FORWARDED_FOR=address)

    statuses, refused = in_one_window(limit.window_s, attempt)
    assert limit.requests == 12
    assert set(statuses) == {503}
    assert refused.status_code == 429 and refused["Retry-After"]


@api_db
def test_a_foreign_page_is_refused(client) -> None:
    answer = _post(
        client, _line(5), HTTP_X_FORWARDED_FOR="198.51.100.79", HTTP_SEC_FETCH_SITE="cross-site"
    )
    assert answer.status_code == 403
    same = _post(
        client, _line(5), HTTP_X_FORWARDED_FOR="198.51.100.80", HTTP_SEC_FETCH_SITE="same-origin"
    )
    assert same.status_code != 403


def test_the_flags_match_the_phones_reader() -> None:
    """The edge flags and the Avoid level are written here and read by frontend
    lib/offlineRouter.ts: kept in step by this test, not by hand."""
    import re
    from pathlib import Path

    from pipeline import offline_network as pipeline_network

    reader = (
        Path(__file__).resolve().parents[1] / "frontend" / "src" / "lib" / "offlineRouter.ts"
    ).read_text()

    def ts(name: str) -> int:
        found = re.search(rf"export const {name} = (\d+);", reader)
        assert found, f"{name} not in offlineRouter.ts"
        return int(found.group(1))

    assert ts("EDGE_ONEWAY") == pipeline_network.EDGE_ONEWAY
    assert ts("EDGE_WALK") == pipeline_network.EDGE_WALK
    assert ts("EDGE_UNPAVED") == pipeline_network.EDGE_UNPAVED
    assert ts("EDGE_SIDEWALK") == pipeline_network.EDGE_SIDEWALK
    assert ts("EDGE_FIELDS") == 6
    assert ts("CORRIDOR_GRAPH_VERSION") == offline_network.VERSION


@api_db
def test_a_refused_request_takes_no_slot(client, monkeypatch) -> None:
    """The slot is taken last, as /api/route's is: a request refused for its body, its site or
    its count never holds the tile pool's slot (the release review). A line outside the map is
    refused by the schema inside the view, as /api/route's points are, in microseconds."""
    taken = []
    real = ratelimit.acquire

    def counting(request, limit, **kwargs):
        if limit is ratelimit.OFFLINE_NETWORK_IN_FLIGHT:
            taken.append(limit)
        return real(request, limit, **kwargs)

    monkeypatch.setattr(ratelimit, "acquire", counting)
    headers = {"HTTP_X_FORWARDED_FOR": "198.51.100.81"}
    assert client.post(
        "/api/offline/network", data="x", content_type="text/plain", **headers
    ).status_code in (400, 415)
    assert _post(client, _line(5), HTTP_SEC_FETCH_SITE="cross-site", **headers).status_code == 403
    assert taken == []


def test_the_corridor_carries_the_junction_prices_the_squares_were_cut_with(tmp_path, monkeypatch):
    """It had none, so with no signal the way back crossed any road (2026-12-26)."""
    ways = [
        OfflineWay(10, (1, 5, 2), ((-77.1, 38.902), (-77.1, 38.9), (-77.1, 38.898)), 2, 0, 0, "A"),
        OfflineWay(20, (3, 5, 4), ((-77.102, 38.9), (-77.1, 38.9), (-77.098, 38.9)), 8, 0, 0, "B"),
    ]
    north, south, west, east = (10, 1), (10, 2), (20, 3), (20, 4)
    prices = [NodePrices(5, (north, south, west, east), ((0, 1, 80, 2), (0, 3, 40, 4)))]
    out = tmp_path / "packs-x"
    out.mkdir()
    ((square, _),) = offline_squares.cut_squares(ways, (), out, tmp_path, prices).items()
    monkeypatch.setattr(offline_network, "corridor_ways", lambda line, width: ways)
    monkeypatch.setattr(offline_packs, "packs_dir", lambda: tmp_path)
    monkeypatch.setattr(offline_packs, "manifest", lambda: {"dir": "packs-x"})
    graph = offline_network.corridor_graph([(-77.1, 38.9)])
    cut = json.loads(gzip.decompress((out / f"sq-{square}.json.gz").read_bytes()))

    def moves(net):
        """By the priced node: (the way ridden in, its other node, and out): price."""
        turns, edges, at, found = net["turns"], net["edges"], 0, {}
        node, count = turns["at"]
        place = lambda n: tuple(net["nodes"][2 * n : 2 * n + 2])  # noqa: E731
        ends = [
            place(edges[i + 1 - side])
            for i in range(0, len(edges), 6)
            for side in (0, 1)
            if edges[i + side] == node
        ]
        for move, price in zip(turns["moves"], turns["prices"], strict=True):
            found[ends[move // ENDS_MAX], ends[move % ENDS_MAX]] = price
            at += 1
        assert at == count == 2
        return found

    assert sorted(moves(graph).values()) == [40 * EXTRAS + 4, 80 * EXTRAS + 2]
    assert moves(graph) == moves(cut)
    # A build from before the file, and no build at all: a network with no prices, as before.
    (out / PRICES_FILE).unlink()
    assert "turns" not in offline_network.corridor_graph([(-77.1, 38.9)])
    monkeypatch.setattr(offline_packs, "manifest", lambda: None)
    assert "turns" not in offline_network.corridor_graph([(-77.1, 38.9)])


# --- The corridor read ---------------------------------------------------------------------------


@api_db
def test_the_corridor_read_touches_the_ways_near_the_line_alone(settings) -> None:
    """The read looked up its ways by joining back to the whole table, so on the beta's four-area
    map even a 200 m line ran past TIMEOUT_MS and no ride got a way back (2026-12-23)."""
    from django.db import connection, transaction

    schema, far, near = "corridor_read_test", 40_000, 30
    settings.SEGMENT_SCHEMA_LIVE = schema

    def rows_read(cursor) -> int:
        cursor.execute(
            "SELECT seq_tup_read + idx_tup_fetch FROM pg_stat_xact_user_tables"
            " WHERE schemaname = %s AND relname = 'offline_way'",
            [schema],
        )
        return cursor.fetchone()[0]

    lines = f"""
        INSERT INTO {schema}.offline_way
        SELECT %s + i, ARRAY[i, i + 1], ST_SetSRID(ST_MakeLine(
                   ST_MakePoint(%s, %s + i * %s), ST_MakePoint(%s, %s + i * %s)), 4326),
               4, 0, 0, NULL
        FROM generate_series(1, %s) AS i
    """
    with connection.cursor() as cursor:
        cursor.execute(f"DROP SCHEMA IF EXISTS {schema} CASCADE")
        cursor.execute(f"CREATE SCHEMA {schema}")
        try:
            cursor.execute(
                f"CREATE TABLE {schema}.offline_way (osm_way_id bigint PRIMARY KEY,"
                " node_ids bigint[] NOT NULL, geometry geometry(LineString, 4326) NOT NULL,"
                " level2 smallint NOT NULL, flags smallint NOT NULL, direction smallint NOT NULL,"
                " name text)"
            )
            # In Virginia, then near the line, each a little farther north than the last.
            cursor.execute(lines, [0, -80.0, 37.0, 1e-5, -79.999, 37.0, 1e-5, far])
            cursor.execute(lines, [100_000, -77.036, 38.9, 2e-4, -77.035, 38.9, 2e-4, near])
            cursor.execute(f"CREATE INDEX ON {schema}.offline_way USING gist (geometry)")
            cursor.execute(f"ANALYZE {schema}.offline_way")
            with transaction.atomic():
                before = rows_read(cursor)
                found = offline_network.corridor_ways([(-77.037, 38.9), (-77.034, 38.9)])
                read = rows_read(cursor) - before
        finally:
            cursor.execute(f"DROP SCHEMA {schema} CASCADE")
    assert [way.osm_id for way in found] == [100_000 + i for i in range(1, near + 1)]
    assert read < 10 * near, f"read {read} rows for {near} ways"
