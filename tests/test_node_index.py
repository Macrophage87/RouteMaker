"""The node index in a file beside the extract (`pipeline.node_index`; build memory,
2026-12-22) gives every reader that reads the extract with node locations the same answer
as the in-memory index it replaces: the one-pass read of the ways and its riders, the
restricted areas, the beaches and the street rails."""

from __future__ import annotations

import random
from contextlib import contextmanager

import osmium
import pytest

from pipeline import beaches, extract, hazard_layer, node_index, restricted_areas, source_read
from pipeline.extract import close_writer

M = osmium.osm.mutable
# Node ids past 13 billion, as OSM's are now, and scattered: a dense index of them would be
# 100 GB of address space.
FIRST_ID = 13_000_000_000
BOX = (-77.2, 38.8, -76.8, 39.2)


def write_extract(path) -> None:
    """Highways, rails, areas of every restricted kind (closed ways and a multipolygon), a
    beach and its coastline, a third of the nodes missing (the clip's edge)."""
    from rebuild_fixtures import extract_header

    rng = random.Random(22)
    ids = sorted(rng.sample(range(FIRST_ID, FIRST_ID + 50_000_000), 900))
    present = set(rng.sample(ids, 600))
    loc = {i: (-77.1 + rng.random() / 5, 38.9 + rng.random() / 5) for i in ids}
    node_tags = [{}, {}, {}, {"button_operated": "yes"}, {"barrier": "gate", "access": "no"}]
    node_tags += [{"name": "Cafe", "amenity": "cafe"}, {"railway": "subway_entrance"}]
    way_tags = [
        {"highway": "residential", "name": "Elm Street"},
        {"highway": "cycleway"},
        {"highway": "service", "railway": "tram", "embedded": "yes"},
        {"railway": "tram"},
        {"railway": "platform"},
        {"natural": "coastline"},
    ]
    area_tags = [
        {"landuse": "military", "name": "Fort"},
        {"landuse": "cemetery"},
        {"amenity": "parking"},
        {"leisure": "park", "name": "Green"},
        {"leisure": "golf_course"},
        {"landuse": "industrial"},
        {"amenity": "university"},
        {"natural": "beach", "name": "Sand"},
        {"building": "yes"},
    ]
    writer = osmium.SimpleWriter(str(path), header=extract_header())
    try:
        for node_id in ids:
            if node_id in present:
                tags = rng.choice(node_tags)
                writer.add_node(M.Node(id=node_id, location=loc[node_id], tags=tags, version=1))
        way_ids = sorted(rng.sample(range(1, 1_000_000), 320))
        rings = []
        for n, way_id in enumerate(way_ids):
            if n < 200:
                nodes = rng.sample(ids, rng.randint(2, 9))
                tags = rng.choice(way_tags)
            else:
                nodes = [i for i in rng.sample(ids, rng.randint(3, 7)) if i in present]
                if len(nodes) < 3:
                    continue
                nodes.append(nodes[0])
                tags = rng.choice(area_tags) if n < 300 else {}
                if not tags:
                    rings.append(way_id)
            writer.add_way(M.Way(id=way_id, nodes=nodes, tags=tags, version=1))
        for n, relation_id in enumerate((10, 11, 12)):
            members = [("w", rings[n], "outer")]
            tags = {"type": "multipolygon", **area_tags[n * 3]}
            writer.add_relation(M.Relation(id=relation_id, members=members, tags=tags, version=1))
    finally:
        close_writer(writer)


@pytest.fixture
def pbf(tmp_path):
    path = tmp_path / "source.osm.pbf"
    write_extract(path)
    return path


@pytest.fixture
def indexes(monkeypatch):
    """The index specs each read was given."""
    given: list[str] = []
    beside = node_index.beside

    @contextmanager
    def spy(path):
        with beside(path) as idx:
            given.append(idx)
            yield idx

    monkeypatch.setattr(node_index, "beside", spy)
    return given


def in_memory(monkeypatch) -> None:
    monkeypatch.setattr(node_index, "_room", lambda _pbf: False)


def way_record(way: extract.Way) -> tuple:
    return (way.osm_id, way.tags, way.node_ids, way.coordinates, way.located, way.edited)


def everything(pbf) -> tuple:
    buttons, gates, places = set(), set(), []
    read = source_read.read_source(pbf, button_nodes=buttons, closed_gates=gates, places=places)
    found = beaches.read(pbf, [BOX], read.ways)
    return (
        [way_record(w) for w in read.ways],
        buttons,
        gates,
        places,
        read.street_rails,
        read.station_ways_in,
        read.platform_nodes,
        read.ferry_docks,
        restricted_areas.restricted_areas(pbf),
        [(b.osm, b.name, b.shape.wkb, b.closed) for b in found.beaches],
        [way_record(w) for w in found.paths],
        found.joins,
        hazard_layer.read_rails(pbf),
    )


def test_every_reader_finds_the_same_with_the_index_on_disk(pbf, indexes, monkeypatch) -> None:
    on_disk = everything(pbf)
    assert len(indexes) == 4 and all(i.startswith("sparse_file_array,") for i in indexes)
    assert sorted(p.name for p in pbf.parent.iterdir()) == ["source.osm.pbf"]

    in_memory(monkeypatch)
    indexes.clear()
    assert everything(pbf) == on_disk
    assert indexes == [node_index.IN_MEMORY] * 4

    ways, buttons, gates, places, rails, _, _, _, areas, found, paths, _, _ = on_disk
    # The fixture gives every reader something to find.
    assert any(len(w[3]) < len(w[2]) for w in ways)  # a way at the clip's edge
    assert buttons and gates and places and rails and found and paths
    kinds = (restricted_areas.MILITARY, restricted_areas.CEMETERY, restricted_areas.PARK)
    assert all(areas[kind] for kind in kinds)
    assert any(area.osm.startswith("r") for kind in kinds for area in areas[kind])


def test_the_one_pass_read_without_its_header_takes_the_two_pass_read(tmp_path) -> None:
    from test_shared_read import way_record as record
    from test_shared_read import write_fixture

    unsorted, sorted_ = tmp_path / "unsorted.osm.pbf", tmp_path / "sorted.osm.pbf"
    write_fixture(unsorted, header=False)
    write_fixture(sorted_)
    assert [record(w) for w in source_read.read_source(unsorted).ways] == [
        record(w) for w in source_read.read_source(sorted_).ways
    ]
    assert sorted(p.name for p in tmp_path.iterdir()) == ["sorted.osm.pbf", "unsorted.osm.pbf"]


def test_short_of_disk_the_index_stays_in_memory(pbf, monkeypatch, caplog) -> None:
    monkeypatch.setattr(node_index, "DISK_FACTOR", 1e12)
    with node_index.beside(pbf) as idx:
        assert idx == node_index.IN_MEMORY
    assert "keeping it in memory" in caplog.text


def test_a_killed_rebuilds_node_index_is_removed(pbf) -> None:
    stale = pbf.parent / f"{node_index.SCRATCH_PREFIX}abc"
    stale.mkdir()
    (stale / "nodes.idx").write_bytes(b"\0" * 64)
    restricted_areas.restricted_areas(pbf)
    assert sorted(p.name for p in pbf.parent.iterdir()) == ["source.osm.pbf"]


def test_a_folder_it_cannot_write_keeps_the_index_in_memory(pbf, monkeypatch, caplog) -> None:
    def refuse(**_kwargs):
        raise PermissionError("read-only")

    monkeypatch.setattr(node_index.tempfile, "mkdtemp", refuse)
    with node_index.beside(pbf) as idx:
        assert idx == node_index.IN_MEMORY
    assert "keeping it in memory" in caplog.text
    assert restricted_areas.restricted_areas(pbf)[restricted_areas.MILITARY]
