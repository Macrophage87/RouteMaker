"""INSERT_BORDER_NODES's batched state lookup gives what the per-vertex lookup gave.

The stage used to ask PostGIS for each vertex's state one query at a time, twice
per segment (`run._state_at`). It now resolves a chunk of vertices per query
(`run._states_at`, `borders.crossings_in_ways`). These tests run the old loop and
the new one against the same `jurisdiction` rows and the same ways, and require
the same border nodes (ids, places, states, order) and the same staged rows. The
variant extract is also written from both and compared byte for byte, but that is
only a smoke check: the writer is handed node lists already shown equal.
"""

from __future__ import annotations

import hashlib
import random

import osmium
import pytest
from django.contrib.gis.geos import MultiPolygon, Polygon

from core.models import Jurisdiction
from pipeline import borders, extract
from pipeline import run as run_module
from pipeline.rebuild import Stage
from pipeline.run import RebuildContext, build_handlers

db = pytest.mark.django_db

# West, east, south, north, as in `rebuild_fixtures.STATE_BOXES`: DC with
# Virginia to its east and Maryland to its north, sharing edges.
BOXES = {
    "DC": (-77.10, -77.00, 38.85, 38.95),
    "VA": (-77.00, -76.90, 38.85, 38.95),
    "MD": (-77.10, -76.90, 38.95, 39.05),
}


def box(west, east, south, north) -> MultiPolygon:
    ring = ((west, south), (east, south), (east, north), (west, north), (west, south))
    return MultiPolygon(Polygon(ring), srid=4326)


@pytest.fixture
def state_rows():
    for state, bounds in BOXES.items():
        Jurisdiction.objects.create(layer="state", name=state, state=state, geometry=box(*bounds))
    # A later state row over the DC-VA line: inside DC or VA the lower id wins;
    # on the line itself (in neither, ST_Contains being strict) it answers.
    Jurisdiction.objects.create(
        layer="state", name="overlap", state="ZZ", geometry=box(-77.05, -76.95, 38.88, 38.92)
    )
    # Rows neither lookup may answer from: another layer, and a state row with no state.
    Jurisdiction.objects.create(
        layer="police", name="police", state="PP", geometry=box(-77.2, -76.8, 38.7, 39.2)
    )
    Jurisdiction.objects.create(
        layer="state", name="unnamed", state=None, geometry=box(-77.2, -76.8, 39.05, 39.2)
    )


def make_ways(seed: int = 7) -> list[extract.Way]:
    """Ways across the three states and outside them, with every case the old
    loop distinguished: a boundary street, a vertex on a shared edge, a clipped
    way with a gap, a one-node way, and many random ways crossing lines."""
    rng = random.Random(seed)
    ways: list[extract.Way] = []
    next_node = 1

    def add(coordinates, name=None, located=None):
        nonlocal next_node
        located = list(range(len(coordinates))) if located is None else located
        count = (max(located) + 1) if located else 0
        node_ids = list(range(next_node, next_node + count))
        next_node += count
        tags = {"highway": "residential"} | ({"name": name} if name else {})
        ways.append(
            extract.Way(
                osm_id=1000 + len(ways),
                tags=tags,
                node_ids=node_ids,
                coordinates=list(coordinates),
                located=located,
            )
        )

    add([(-77.05, 38.90), (-76.95, 38.90)])  # DC into VA
    add([(-77.05, 38.90), (-77.05, 39.00), (-76.95, 39.00), (-76.95, 38.90)])  # DC, MD, MD, VA
    add([(-77.05, 38.90), (-76.95, 38.90)], name="Eastern Avenue")  # a boundary street
    add([(-77.00, 38.90), (-76.95, 38.90)])  # starts on the DC-VA edge
    add([(-77.05, 38.90), (-76.95, 38.90)], located=[0, 2])  # clipped: a gap
    add([(-77.05, 38.90)])  # one node
    add([(-76.50, 38.00), (-76.40, 38.00)])  # in no state
    add([(-77.05, 38.80), (-76.95, 38.80)])  # south of every state
    for _ in range(300):
        count = rng.randint(2, 6)
        add(
            [
                (round(rng.uniform(-77.15, -76.85), 7), round(rng.uniform(38.80, 39.10), 7))
                for _ in range(count)
            ]
        )
    return ways


def old_loop(ways) -> dict[int, list[borders.BorderNode]]:
    """INSERT_BORDER_NODES as it was: `find_state_crossings` per way, with one
    query per vertex through `run._state_at`."""
    allocator = borders.SyntheticNodeIds()
    found: dict[int, list[borders.BorderNode]] = {}
    for way in ways:
        nodes = list(
            borders.find_state_crossings(
                way.osm_id, way.located_points(), run_module._state_at, allocator, way.name
            )
        )
        if nodes:
            found[way.osm_id] = nodes
    return found


def new_loop(ways, chunk) -> dict[int, list[borders.BorderNode]]:
    return dict(
        borders.crossings_in_ways(
            ways, run_module._state_at, run_module._states_at, borders.SyntheticNodeIds(), chunk
        )
    )


@db
@pytest.mark.parametrize("chunk", [1, 7, 100, borders.LOOKUP_CHUNK])
def test_the_batched_lookup_gives_the_old_border_nodes(state_rows, chunk) -> None:
    ways = make_ways()
    old = old_loop(ways)
    new = new_loop(ways, chunk)
    assert len(old) > 50, "the fixture crosses state lines on many ways"
    assert list(new.items()) == list(old.items()), "same nodes, ids and order"
    states = {(n.state_a, n.state_b) for nodes in old.values() for n in nodes}
    assert {("DC", "VA"), ("DC", "MD"), ("MD", "VA")} <= states
    assert all("PP" not in pair for pair in states), "the police layer answers nothing"
    assert 1002 not in new, "the boundary street mints nothing"
    assert 1004 not in new, "nothing is placed across a clip's gap"


@db
def test_each_point_is_answered_as_the_single_lookup_answers_it(state_rows) -> None:
    points = [
        (-77.05, 38.90),  # DC, under the overlap row too
        (-76.95, 38.90),  # VA, under the overlap row
        (-77.00, 38.90),  # on the DC-VA edge: in neither
        (-77.05, 39.00),  # MD
        (-77.05, 39.10),  # only the unnamed state row
        (-76.50, 38.00),  # nowhere
        (-77.05, 38.90),  # a repeat
    ]
    assert run_module._states_at(points) == [run_module._state_at(*p) for p in points]
    assert run_module._states_at([]) == []


@db
def test_no_state_rows_means_no_lookup_and_no_nodes(tmp_path, monkeypatch, caplog) -> None:
    """The jurisdiction table is empty on a fresh deployment: every old answer
    was None, so the stage minted nothing, and now asks nothing per vertex and
    warns, as TAG_JURISDICTIONS does."""
    assert not run_module._has_state_rows()
    context, written = stage_context(tmp_path, monkeypatch, make_ways())
    monkeypatch.setattr(run_module, "_states_at", lambda points: pytest.fail("looked up"))
    with caplog.at_level("WARNING", logger=run_module.logger.name):
        build_handlers(context)[Stage.INSERT_BORDER_NODES]()
    assert any(
        r.levelname == "WARNING" and "no state polygon" in r.getMessage() for r in caplog.records
    )
    assert context.border_nodes_by_way == {}
    assert written == [[]]
    assert old_loop(make_ways()) == {}


def stage_context(tmp_path, monkeypatch, ways):
    context = RebuildContext(
        source_pbf=tmp_path / "source.osm.pbf",
        work_dir=tmp_path / "work",
        reference_dir=tmp_path / "reference",
        tiles_dir=tmp_path / "tiles",
    )
    context.ways = ways
    context.ways_by_id = {w.osm_id: w for w in ways}
    written: list[list[borders.BorderNode]] = []
    monkeypatch.setattr(
        run_module.writers,
        "write_border_crossings",
        lambda schema, nodes: written.append(list(nodes)) or len(written[-1]),
    )
    return context, written


def write_source(path, ways) -> None:
    writer = osmium.SimpleWriter(str(path))
    try:
        for way in ways:
            for index, (lon, lat) in zip(way.located, way.coordinates, strict=True):
                writer.add_node(
                    osmium.osm.mutable.Node(
                        id=way.node_ids[index], location=(lon, lat), tags={}, version=1
                    )
                )
        for way in ways:
            writer.add_way(
                osmium.osm.mutable.Way(id=way.osm_id, nodes=way.node_ids, tags=way.tags, version=1)
            )
    finally:
        extract.close_writer(writer)


def variant_extract(source, destination, ways_by_id, nodes_by_way) -> str:
    """The variant writer's use of the border nodes (`run.inject_tags`)."""
    new_nodes = [n for nodes in nodes_by_way.values() for n in nodes]
    node_lists = {
        way_id: borders.insert_nodes_into_way(ways_by_id[way_id].node_ids, nodes)
        for way_id, nodes in nodes_by_way.items()
    }
    extract.write_extract(
        source,
        destination,
        {},
        [(n.node_id, n.lon, n.lat, n.tags) for n in new_nodes],
        node_lists,
    )
    return hashlib.sha256(destination.read_bytes()).hexdigest()


@db
def test_the_stage_writes_the_old_rows_and_the_old_variant_extract(
    state_rows, tmp_path, monkeypatch
) -> None:
    ways = make_ways(seed=11)
    old = old_loop(ways)
    context, written = stage_context(tmp_path, monkeypatch, ways)
    build_handlers(context)[Stage.INSERT_BORDER_NODES]()
    assert list(context.border_nodes_by_way.items()) == list(old.items())
    assert written == [[n for nodes in old.values() for n in nodes]]

    # Smoke check only: the writer gets node lists the asserts above already
    # showed equal, so this catches a crash or a stray difference in how the
    # stage's dict is handed on, not a lookup difference.
    write_source(context.source_pbf, ways)
    assert variant_extract(
        context.source_pbf, tmp_path / "old.osm.pbf", context.ways_by_id, old
    ) == variant_extract(
        context.source_pbf,
        tmp_path / "new.osm.pbf",
        context.ways_by_id,
        context.border_nodes_by_way,
    )


def test_an_injected_lookup_is_still_asked_point_by_point() -> None:
    """Tests and other callers pass a plain `state_at`; the stage gives the same
    nodes from it as the old loop did."""

    def toy(lon, lat):
        return None if lat < 38.0 else ("DC" if lon >= -77.0 else "VA")

    ways = make_ways(seed=3)
    old = {}
    allocator = borders.SyntheticNodeIds()
    for way in ways:
        nodes = list(
            borders.find_state_crossings(way.osm_id, way.located_points(), toy, allocator, way.name)
        )
        if nodes:
            old[way.osm_id] = nodes
    new = borders.crossings_in_ways(
        ways,
        toy,
        lambda points: [toy(lon, lat) for lon, lat in points],
        borders.SyntheticNodeIds(),
        chunk=5,
    )
    assert list(new) == list(old.items())
    assert old
