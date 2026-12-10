"""The rebuild's shared reads of the extract give what each reader's own pass gives
(build-speed fix 10, 2026-12-10; `pipeline.source_read`, `extract.Riders`,
`states.boundary_lines`).

Each test builds one fixture extract with something for every reader - and things each
must not take - reads it in the shared pass, then reads it again with every reader's own
pass, and compares the answers whole."""

from __future__ import annotations

import osmium
import pytest

from pipeline import (
    extract,
    hazard_layer,
    route_relations,
    scenic_layer,
    source_read,
    states,
    station_links,
    trail_routes,
)
from pipeline.extract import close_writer

M = osmium.osm.mutable

# (id, lon, lat, tags). Ids out of order on purpose: osmium's node index must not care.
NODES = [
    (30, -77.030, 38.900, {}),
    (10, -77.010, 38.900, {"highway": "traffic_signals", "button_operated": "yes"}),
    (11, -77.011, 38.900, {}),
    (12, -77.012, 38.900, {"barrier": "gate", "access": "private"}),
    (13, -77.013, 38.901, {"name": "Elm Park", "leisure": "park"}),
    (14, -77.014, 38.901, {"barrier": "gate", "access": "private", "bicycle": "yes"}),
    # Tagged but on no kept way: the two-pass read never asks for them.
    (15, -77.015, 38.902, {"button_operated": "yes"}),
    (16, -77.016, 38.902, {"barrier": "gate", "access": "no"}),
    (20, -77.020, 38.900, {"railway": "station", "name": "Union Station"}),
    (21, -77.021, 38.9002, {"railway": "subway_entrance"}),
    (22, -77.022, 38.9004, {"highway": "elevator"}),
    (23, -77.023, 38.9006, {"railway": "station", "station": "bus", "name": "Bus Depot"}),
    (24, -77.024, 38.9008, {"railway": "train_station_entrance"}),
    (25, -77.025, 38.901, {"amenity": "cafe", "name": "Corner Cafe"}),
    (26, -77.026, 38.901, {"place": "town", "name": "Smallville"}),
    # The first node of a named place drawn as a closed way, and a closed gate.
    (40, -77.040, 38.910, {"barrier": "gate", "access": "private"}),
    (41, -77.041, 38.910, {}),
    (42, -77.041, 38.911, {}),
    (50, -77.050, 38.920, {}),
    (51, -77.051, 38.920, {}),
    (52, -77.052, 38.920, {}),
    (53, -77.053, 38.920, {}),
    (60, -77.060, 38.930, {}),
    (61, -77.061, 38.930, {}),
    (62, -77.062, 38.931, {}),
]
# (id, node ids, tags). Node 99 is not in the file: the clip's edge.
WAYS = [
    (100, [10, 11, 12, 99, 30], {"highway": "residential", "name": "Elm Street"}),
    (101, [30, 11, 14], {"highway": "cycleway", "bicycle": "designated"}),
    (102, [99, 13], {"highway": "footway"}),
    (103, [40, 41, 42, 40], {"leisure": "park", "name": "Oak Park"}),
    (104, [50, 51], {"railway": "tram"}),
    (105, [51, 52], {"railway": "rail"}),
    (106, [52, 53], {"railway": "platform", "public_transport": "platform"}),
    (107, [60, 61], {"railway": "platform"}),
    (108, [60, 62], {"highway": "primary", "railway": "tram", "embedded": "yes"}),
    (109, [61, 62], {"building": "yes"}),
    (110, [50, 53], {"highway": "path", "railway": "abandoned"}),
]
RELATIONS = [
    (
        200,
        [("w", 100, ""), ("w", 101, "")],
        {"type": "route", "route": "bicycle", "network": "ncn", "ref": "USBR 1", "name": "USBR 1"},
    ),
    (
        201,
        [("w", 101, ""), ("r", 200, "")],
        {
            "type": "route",
            "route": "bicycle",
            "network": "ncn",
            "cycle_network": "US",
            "name": "East Coast Greenway",
        },
    ),
    (202, [("w", 102, "")], {"type": "route", "route": "mtb", "name": "Ridge Loop"}),
    (
        203,
        [("w", 102, ""), ("w", 100, "")],
        {"type": "route", "route": "hiking", "network": "nwn", "name": "Long Trail"},
    ),
    (204, [("w", 108, "")], {"type": "route", "route": "bicycle", "network": "lcn"}),
    (205, [("w", 101, "")], {"type": "route", "route": "bus"}),
    (
        206,
        [("w", 999, "outer")],
        {"boundary": "administrative", "admin_level": "4", "ISO3166-2": "US-DC"},
    ),
]


def write_fixture(path) -> None:
    writer = osmium.SimpleWriter(str(path))
    try:
        for node_id, lon, lat, tags in NODES:
            writer.add_node(M.Node(id=node_id, location=(lon, lat), tags=tags, version=1))
        for way_id, nodes, tags in WAYS:
            writer.add_way(M.Way(id=way_id, nodes=nodes, tags=tags, version=1))
        for relation_id, members, tags in RELATIONS:
            writer.add_relation(M.Relation(id=relation_id, members=members, tags=tags, version=1))
    finally:
        close_writer(writer)


@pytest.fixture
def fixture_pbf(tmp_path):
    path = tmp_path / "source.osm.pbf"
    write_fixture(path)
    return path


def way_record(way: extract.Way) -> tuple:
    return (
        way.osm_id,
        way.tags,
        dict(way.source_tags),
        way.node_ids,
        way.coordinates,
        way.located,
        way.edited,
    )


def test_every_reader_of_the_shared_pass_finds_what_its_own_pass_finds(fixture_pbf) -> None:
    buttons, gates, places = set(), set(), []
    shared = source_read.read_source(
        fixture_pbf, button_nodes=buttons, closed_gates=gates, places=places
    )
    own_buttons, own_gates, own_places = set(), set(), []
    own_ways = extract.read_ways(
        fixture_pbf, button_nodes=own_buttons, closed_gates=own_gates, places=own_places
    )

    assert [way_record(w) for w in shared.ways] == [way_record(w) for w in own_ways]
    assert (buttons, gates, places) == (own_buttons, own_gates, own_places)
    assert shared.trail_routes == trail_routes.read_routes(fixture_pbf)
    assert shared.scenic_routes == scenic_layer.read_routes(fixture_pbf)
    assert shared.street_rails == hazard_layer.read_rails(fixture_pbf)
    assert shared.station_ways_in == station_links.read_ways_in(fixture_pbf)
    assert shared.platform_nodes == station_links.read_platform_nodes(fixture_pbf)
    assert shared.way_routes == route_relations.read_routes(fixture_pbf)


def test_the_fixture_gives_every_reader_something_to_find(fixture_pbf) -> None:
    """So the comparison above is not of empty answers."""
    buttons, gates, places = set(), set(), []
    shared = source_read.read_source(
        fixture_pbf, button_nodes=buttons, closed_gates=gates, places=places
    )
    assert [w.osm_id for w in shared.ways] == [100, 101, 102, 108, 110]
    elm = shared.ways[0]
    assert elm.located == [0, 1, 2, 4]  # node 99 is outside the clip
    # One tuple per node, shared by the ways through it, as the two-pass read shares it.
    assert elm.coordinates[3] is shared.ways[1].coordinates[0]
    assert buttons == {10} and gates == {12, 40}
    assert {p.name for p in places} == {
        "Elm Park",
        "Union Station",
        "Bus Depot",
        "Corner Cafe",
        "Smallville",
        "Oak Park",
    }
    assert shared.trail_routes.levels and shared.trail_routes.mountain_bike == {102}
    assert shared.trail_routes.names and shared.trail_routes.national
    assert shared.scenic_routes[101] == {"East Coast Greenway", "USBR 1"}
    assert [way_id for way_id, _ in shared.street_rails] == [104, 108]
    assert shared.station_ways_in
    assert shared.platform_nodes == {52, 53}
    assert set(shared.way_routes) == {100, 101, 102, 108}


def test_without_places_or_tagged_nodes_asked_for(fixture_pbf) -> None:
    shared = source_read.read_source(fixture_pbf)
    assert [way_record(w) for w in shared.ways] == [
        way_record(w) for w in extract.read_ways(fixture_pbf)
    ]


def test_a_way_reader_needs_the_keys_it_reads_behind(fixture_pbf) -> None:
    with pytest.raises(ValueError, match="keys"):
        extract.read_ways(fixture_pbf, riders=extract.Riders(way_handlers=(hazard_layer.Rails(),)))


def test_the_two_pass_state_boundaries_are_the_three_pass_ones(tmp_path) -> None:
    from rebuild_fixtures import add_state_boundaries

    merged = tmp_path / "merged.osm.pbf"
    write_fixture(merged)
    add_state_boundaries(merged, merged)
    boundaries, at = states.boundary_lines(merged)
    own = states.read_boundaries(merged)
    assert boundaries == own
    assert at == states.read_nodes(
        merged, {n for rows in own.values() for _, ids in rows for n in ids}
    )
    # The fixture's own DC relation names a way the file lacks (a relation the merge cut).
    assert set(boundaries) == {"DC", "VA", "MD"} and at
    # The node index's file is gone.
    assert sorted(p.name for p in tmp_path.iterdir()) == ["merged.osm.pbf"]


def test_no_state_relation_reads_no_nodes(tmp_path) -> None:
    path = tmp_path / "none.osm.pbf"
    writer = osmium.SimpleWriter(str(path))
    try:
        writer.add_node(M.Node(id=1, location=(-77.0, 38.9), tags={}, version=1))
    finally:
        close_writer(writer)
    assert states.boundary_lines(path) == ({}, {})


def test_a_random_extract_reads_the_same_in_one_pass_as_in_two(tmp_path) -> None:
    """Many ways sharing nodes, ids in no order, a third of the nodes missing (the clip),
    and tags drawn from every reader's keys."""
    import random

    rng = random.Random(10)
    path = tmp_path / "random.osm.pbf"
    node_tags = [
        {},
        {},
        {},
        {"button_operated": "yes"},
        {"barrier": "gate", "access": "private"},
        {"barrier": "bollard"},
        {"railway": "station", "name": "Stop"},
        {"railway": "subway_entrance"},
        {"highway": "elevator"},
        {"highway": "crossing"},
        {"name": "Cafe", "amenity": "cafe"},
        {"name": "Nameless thing"},
    ]
    way_tags = [
        {"highway": "residential"},
        {"highway": "cycleway", "name": "Trail"},
        {"railway": "tram"},
        {"railway": "platform", "train": "yes"},
        {"railway": "rail"},
        {"building": "yes"},
        {"leisure": "park", "name": "Green"},
        {"highway": "service", "railway": "tram"},
    ]
    ids = rng.sample(range(1, 5_000), 600)
    present = ids[:400]
    writer = osmium.SimpleWriter(str(path))
    try:
        for node_id in present:
            writer.add_node(
                M.Node(
                    id=node_id,
                    location=(-77 + rng.random() / 10, 38.9 + rng.random() / 10),
                    tags=rng.choice(node_tags),
                    version=1,
                )
            )
        for way_id in rng.sample(range(1, 10_000), 300):
            nodes = rng.sample(ids, rng.randint(2, 8))
            if rng.random() < 0.2:
                nodes.append(nodes[0])
            writer.add_way(M.Way(id=way_id, nodes=nodes, tags=rng.choice(way_tags), version=1))
    finally:
        close_writer(writer)

    buttons, gates, places = set(), set(), []
    shared = source_read.read_source(path, button_nodes=buttons, closed_gates=gates, places=places)
    own_buttons, own_gates, own_places = set(), set(), []
    own = extract.read_ways(
        path, button_nodes=own_buttons, closed_gates=own_gates, places=own_places
    )
    assert [way_record(w) for w in shared.ways] == [way_record(w) for w in own]
    assert (buttons, gates, places) == (own_buttons, own_gates, own_places)
    assert shared.street_rails == hazard_layer.read_rails(path)
    assert shared.station_ways_in == station_links.read_ways_in(path)
    assert shared.platform_nodes == station_links.read_platform_nodes(path)
    assert buttons and gates and places and shared.street_rails and shared.platform_nodes
