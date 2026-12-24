"""Reading and writing the OSM extract.

These run against real PBF files rather than fixtures shaped like one. The bug
that motivated the first test survived a full unit suite because every test built
the parallel lists by hand, in step, which is the one case the code got right.
"""

from __future__ import annotations

import copy
import json
import os
import pickle
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

import osmium
import pytest

from pipeline.extract import Way, close_writer, read_ways, write_extract


def write_pbf(path: Path, nodes: list[tuple[int, float, float]], ways: list[tuple[int, list[int]]]):
    writer = osmium.SimpleWriter(str(path))
    try:
        for node_id, lon, lat in nodes:
            writer.add_node(
                osmium.osm.mutable.Node(id=node_id, location=(lon, lat), tags={}, version=1)
            )
        for way_id, refs in ways:
            writer.add_way(
                osmium.osm.mutable.Way(
                    id=way_id, nodes=refs, tags={"highway": "residential"}, version=1
                )
            )
    finally:
        close_writer(writer)


def test_a_way_whose_nodes_are_partly_outside_the_clip_keeps_its_node_indices(tmp_path) -> None:
    """The defect that put border nodes in the wrong place.

    A clipped extract carries no location for nodes outside it. The coordinate
    list is therefore shorter than the node list, and an index into one is wrong
    for the other - but only on ways at the edge of the clip, so a suite built on
    whole ways never sees it. Here node 3 has no location: the located nodes are
    at node-list indices 0, 1 and 3, not 0, 1 and 2.
    """
    source = tmp_path / "clipped.osm.pbf"
    write_pbf(
        source,
        nodes=[(1, -77.0, 38.9), (2, -77.01, 38.9), (4, -77.03, 38.9)],
        ways=[(100, [1, 2, 3, 4])],
    )

    (way,) = read_ways(source)
    assert way.node_ids == [1, 2, 3, 4]
    assert len(way.coordinates) == 3
    assert way.located == [0, 1, 3]
    assert [index for index, _, _ in way.located_points()] == [0, 1, 3]


def test_a_whole_way_indexes_straight_through(tmp_path) -> None:
    source = tmp_path / "whole.osm.pbf"
    write_pbf(
        source,
        nodes=[(1, -77.0, 38.9), (2, -77.01, 38.9), (3, -77.02, 38.9)],
        ways=[(100, [1, 2, 3])],
    )

    (way,) = read_ways(source)
    assert way.located == [0, 1, 2]


def test_the_ways_button_nodes_are_read_in_the_same_node_pass(tmp_path) -> None:
    """The beg buttons (the owner, 2026-11-08): a way's node tagged `button_operated=yes`
    is found by the node pass `read_ways` already makes; a node no kept way uses is not."""
    source = tmp_path / "buttons.osm.pbf"
    writer = osmium.SimpleWriter(str(source))
    try:
        for node_id, tags in (
            (1, {}),
            (2, {"button_operated": "yes"}),
            (3, {}),
            (9, {"button_operated": "yes"}),
        ):
            writer.add_node(
                osmium.osm.mutable.Node(
                    id=node_id, location=(-77.0 - node_id * 0.001, 38.9), tags=tags, version=1
                )
            )
        writer.add_way(
            osmium.osm.mutable.Way(id=100, nodes=[1, 2, 3], tags={"highway": "footway"}, version=1)
        )
    finally:
        close_writer(writer)
    # Without the set, as every caller but the rebuild reads it.
    (way,) = read_ways(source)
    assert way.located == [0, 1, 2]
    found: set[int] = set()
    read_ways(source, button_nodes=found)
    assert found == {2}


def test_located_points_refuses_lists_that_have_come_apart() -> None:
    """Built together by read_ways. A caller that sets one without the other is
    reintroducing the defect, and should hear about it here rather than in the
    geometry of a tile."""
    way = Way(osm_id=1, tags={}, node_ids=[1, 2, 3], coordinates=[(0.0, 0.0), (1.0, 1.0)])
    with pytest.raises(ValueError, match="must stay in step"):
        way.located_points()


def test_minted_nodes_are_appended_after_every_source_node(tmp_path) -> None:
    """An OSM file is nodes, then ways, then relations, ascending by id within
    each block. valhalla_build_tiles rejects anything else outright."""
    from pipeline.borders import SYNTHETIC_NODE_ID_FLOOR

    source = tmp_path / "source.osm.pbf"
    destination = tmp_path / "written.osm.pbf"
    write_pbf(
        source,
        nodes=[(1, -77.0, 38.9), (2, -77.01, 38.9)],
        ways=[(100, [1, 2])],
    )
    minted = SYNTHETIC_NODE_ID_FLOOR
    write_extract(
        source,
        destination,
        way_tags={},
        new_nodes=[(minted, -77.005, 38.9, {"barrier": "border_control"})],
        way_node_ids={100: [1, minted, 2]},
    )

    seen: list[int] = []

    class Order(osmium.SimpleHandler):
        def node(self, n) -> None:  # noqa: N802
            seen.append(n.id)

    Order().apply_file(str(destination))
    assert seen == [1, 2, minted]


def test_a_minted_id_below_the_source_ids_is_refused(tmp_path) -> None:
    """Appending only keeps the block sorted while the reserved range stays above
    every id OSM has issued. If that stops being true the extract is silently
    unsorted and the tile build fails a stage later, with a message that says
    nothing about node ids."""
    source = tmp_path / "source.osm.pbf"
    write_pbf(source, nodes=[(500, -77.0, 38.9)], ways=[(100, [500])])

    with pytest.raises(ValueError, match="needs raising"):
        write_extract(
            source,
            tmp_path / "written.osm.pbf",
            way_tags={},
            new_nodes=[(499, -77.005, 38.9, {})],
            way_node_ids={},
        )


def test_the_segment_ordinal_is_a_function_of_position_and_nothing_else(tmp_path) -> None:
    """The segment key is (way id, ordinal), so an ordinal that moved would
    renumber segments week to week and orphan every anchor attached to them -
    comments, issues, closures, cue overrides, reviewer penalties.

    Stated by splitting the same way at two different widths and by clipping it:
    the ordinal of a piece depends on where it starts along the way, not on how
    many pieces there are or on what else the extract contains.
    """
    from pipeline.extract import Way, iter_segments

    coordinates = [(-77.0 + i * 0.001, 38.9) for i in range(10)]
    way = Way(osm_id=1, tags={"highway": "residential"}, node_ids=list(range(10)))
    way.coordinates = coordinates
    way.located = list(range(10))

    pieces = list(iter_segments(way, max_points=4))
    assert [ordinal for ordinal, _ in pieces] == [0, 1, 2]
    # Each piece starts where the previous one ended, so the geometry is covered
    # once and the ordinals are contiguous from zero.
    assert pieces[0][1][0] == coordinates[0]
    assert pieces[1][1][0] == pieces[0][1][-1]
    assert pieces[2][1][0] == pieces[1][1][-1]
    assert pieces[-1][1][-1] == coordinates[-1]


def test_the_ordinal_does_not_depend_on_the_rest_of_the_extract(tmp_path) -> None:
    """The same way, read from a file with more in it, numbers identically."""
    from pipeline.extract import iter_segments, read_ways

    lonely = tmp_path / "one.osm.pbf"
    crowded = tmp_path / "many.osm.pbf"
    target = [(1, [1, 2, 3])]
    nodes = [(1, -77.0, 38.9), (2, -77.001, 38.9), (3, -77.002, 38.9)]
    write_pbf(lonely, nodes=nodes, ways=target)
    write_pbf(
        crowded,
        nodes=[*nodes, (4, -76.9, 38.8), (5, -76.901, 38.8)],
        ways=[(50, [4, 5]), *target, (200, [4, 5])],
    )

    def ordinals(path):
        way = next(w for w in read_ways(path) if w.osm_id == 1)
        return [ordinal for ordinal, _ in iter_segments(way, max_points=2)]

    assert ordinals(lonely) == ordinals(crowded) == [0, 1]


def test_a_derived_value_that_is_absent_is_written_as_no_tag_at_all() -> None:
    """`None` means "not known for this way", and the tag transform reads these
    as strings: written through, it becomes the literal string "None", which is
    a truthy value for every consumer downstream. A way with no measured volume
    would carry `rm:aadt = "None"` into the graph, and the Lua transform's
    `tonumber` would quietly get nil for a tag that is present.

    Booleans are the reason this is not simply a falsiness check: `False` is a
    known answer and has to survive as "no".
    """
    from pipeline.extract import DERIVED_PREFIX, derived_tags

    tags = derived_tags(
        {"aadt": None, "stress": 2, "lit": False, "urban": True, "authority": "NPS"}
    )

    assert tags == {
        f"{DERIVED_PREFIX}stress": "2",
        f"{DERIVED_PREFIX}lit": "no",
        f"{DERIVED_PREFIX}urban": "yes",
        f"{DERIVED_PREFIX}authority": "NPS",
    }
    assert "None" not in tags.values()
    assert f"{DERIVED_PREFIX}aadt" not in tags


def test_an_absent_derived_value_never_reaches_the_extract(tmp_path) -> None:
    """The same thing where it matters: in the file valhalla_build_tiles reads."""
    from pipeline.extract import derived_tags

    source = tmp_path / "source.osm.pbf"
    write_pbf(source, [(1, -77.0, 38.9), (2, -77.01, 38.91)], [(10, [1, 2])])
    destination = tmp_path / "out.osm.pbf"

    write_extract(
        source,
        destination,
        way_tags={10: derived_tags({"aadt": None, "stress": 1})},
        new_nodes=[],
        way_node_ids={10: [1, 2]},
    )

    written = read_ways(destination)[0].tags
    assert written["rm:stress"] == "1"
    assert "rm:aadt" not in written
    assert "None" not in written.values()


# --- the source-tag snapshot ----------------------------------------------------


def test_the_source_tag_snapshot_is_the_tags_the_way_was_built_with() -> None:
    """`Way.source_tags` is what the source PBF carried, and `Way.tags` is the
    working copy every later stage writes on.

    `run.inject_tags` diffs the variant's tags against the snapshot, so the
    snapshot being the source's tags is the whole of what carries an approved
    access correction into an extract: taken against an empty dict every key
    the way carries reads as a change, and taken against the working copy the
    correction cancels against itself, which is the defect this field exists to
    close. Both are stated here - the content, and that writing the working copy
    leaves the snapshot alone.
    """
    tags = {"highway": "residential", "bicycle": "no"}
    way = Way(osm_id=1, tags=tags, node_ids=[1, 2])

    assert way.source_tags == tags, "the snapshot is not what the source carried"
    assert way.source_tags is not way.tags, "the snapshot aliases the working copy"

    way.tags["bicycle"] = "yes"
    way.tags["_jurisdictions"] = "NPS"
    assert way.source_tags == {"highway": "residential", "bicycle": "no"}, (
        "a write to the working copy reached the snapshot; the override stage writes "
        "`tags`, and a snapshot that follows it diffs the correction away"
    )


def test_the_source_snapshot_is_not_part_of_a_ways_equality() -> None:
    """Two ways that now carry the same tags are the same way however each got
    there. The snapshot is provenance, not identity - it is set by
    `__post_init__` and never by a caller - and folding it into `__eq__` would
    make a way stop comparing equal to itself as soon as a stage corrected a
    tag on it.
    """
    corrected = Way(osm_id=1, tags={"highway": "residential", "bicycle": "no"}, node_ids=[1, 2])
    corrected.tags["bicycle"] = "yes"
    as_built = Way(osm_id=1, tags={"highway": "residential", "bicycle": "yes"}, node_ids=[1, 2])

    assert corrected.source_tags != as_built.source_tags, "the two arrived differently"
    assert corrected == as_built, (
        "the source snapshot is being compared; it is a record of where the way came "
        "from and two ways with the same tags are the same way"
    )


def _compact_fixture(path: Path) -> None:
    """Five ways: three with the same tags (two of them in the same order), one
    with a name, and one whose last node has no location (the clip edge)."""
    stamp = datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC)
    sidewalk = {"highway": "footway", "footway": "sidewalk"}
    writer = osmium.SimpleWriter(str(path))
    try:
        for node_id in range(1, 9):
            writer.add_node(
                osmium.osm.mutable.Node(
                    id=10_000_000_000 + node_id,
                    location=(-77.0 - node_id * 0.001, 38.9),
                    version=1,
                    timestamp=stamp,
                )
            )
        for way_id, refs, tags in (
            (100, [1, 2], sidewalk),
            (101, [2, 3], sidewalk),
            (102, [3, 4], {"footway": "sidewalk", "highway": "footway"}),
            (103, [4, 5, 6], {"highway": "residential", "name": "Q Street Northwest"}),
            (104, [6, 7, 8, 9], {"highway": "service", "service": "driveway"}),
        ):
            writer.add_way(
                osmium.osm.mutable.Way(
                    id=way_id,
                    nodes=[10_000_000_000 + ref for ref in refs],
                    tags=tags,
                    version=1,
                    timestamp=stamp,
                )
            )
    finally:
        close_writer(writer)


def test_the_compact_read_holds_the_values_a_plain_read_of_the_file_gives(tmp_path) -> None:
    """`read_ways` stores equal tag strings, tag snapshots and edit times once
    (memory lens, 2026-12-10). Every value a stage reads must still be what the file
    holds: compared here, field by field, with a plain osmium read of the same file
    that shares nothing."""
    source = tmp_path / "compact.osm.pbf"
    _compact_fixture(source)

    class Plain(osmium.SimpleHandler):
        def __init__(self) -> None:
            super().__init__()
            self.ways: dict[int, tuple[dict[str, str], list[int], datetime]] = {}
            self.locations: dict[int, tuple[float, float]] = {}

        def node(self, n) -> None:  # noqa: N802
            self.locations[n.id] = (n.location.lon, n.location.lat)

        def way(self, w) -> None:  # noqa: N802
            self.ways[w.id] = (
                {t.k: t.v for t in w.tags},
                [n.ref for n in w.nodes],
                w.timestamp,
            )

    plain = Plain()
    plain.apply_file(str(source))
    ways = read_ways(source)

    assert [way.osm_id for way in ways] == list(plain.ways)
    for way in ways:
        tags, refs, stamp = plain.ways[way.osm_id]
        assert type(way.tags) is dict and way.tags == tags
        assert list(way.tags) == list(tags), "tag order changed"
        assert dict(way.source_tags) == tags and list(way.source_tags) == list(tags)
        assert type(way.node_ids) is list and way.node_ids == refs
        located = [i for i, ref in enumerate(refs) if ref in plain.locations]
        assert way.located == located
        assert list(way.coordinates) == [plain.locations[refs[i]] for i in located]
        assert way.edited == stamp and way.edited.isoformat() == stamp.isoformat()
    assert ways[4].located == [0, 1, 2], "the clip-edge way lost its node indices"


@pytest.mark.parametrize("at_start", [True, False])
def test_a_beach_join_changes_only_its_own_way(tmp_path, at_start) -> None:
    """Ways of one length share the list of which nodes have a location."""
    from pipeline import beaches

    source = tmp_path / "compact.osm.pbf"
    _compact_fixture(source)
    first, second, *_ = read_ways(source)
    assert first.located is second.located
    points = list(first.coordinates)
    join = beaches.rules.Join(100, at_start, 5, -77.5, 38.5)
    beaches.apply_joins({100: first}, [join])
    new = (-77.5, 38.5)
    assert list(first.coordinates) == ([new, *points] if at_start else [*points, new])
    assert [i for i, _lon, _lat in first.located_points()] == [0, 1, 2]
    assert second.located == [0, 1] and len(second.coordinates) == 2


def test_ways_with_the_same_tags_share_strings_and_one_read_only_snapshot(tmp_path) -> None:
    """What the compact read shares, and that sharing cannot leak a write from one
    way to another: `tags` stays each way's own dict, and the shared `source_tags`
    refuses writes rather than rewriting the source of every way that shares it."""
    source = tmp_path / "compact.osm.pbf"
    _compact_fixture(source)
    first, second, reordered, named, _ = read_ways(source)

    assert first.source_tags is second.source_tags, "equal tag sets are snapshotted twice"
    assert reordered.source_tags is not first.source_tags, "a different tag order was merged"
    assert first.tags is not second.tags, "the working copies are shared"
    assert first.tags["highway"] is reordered.tags["highway"], "equal tag values are not shared"
    assert next(iter(first.tags)) is next(iter(named.tags)), "equal tag keys are not shared"
    assert first.edited is second.edited

    first.tags["bicycle"] = "no"
    assert "bicycle" not in second.tags
    assert "bicycle" not in first.source_tags and "bicycle" not in second.source_tags

    for write in (
        lambda tags: tags.__setitem__("bicycle", "no"),
        lambda tags: tags.update(bicycle="no"),
        lambda tags: tags.pop("highway"),
        lambda tags: tags.setdefault("bicycle", "no"),
        lambda tags: tags.clear(),
    ):
        with pytest.raises(TypeError):
            write(second.source_tags)
    assert second.source_tags == {"highway": "footway", "footway": "sidewalk"}

    # A snapshot still reads, serialises and copies as the dict it was.
    assert json.dumps(second.source_tags) == json.dumps(dict(second.source_tags))
    assert pickle.loads(pickle.dumps(second.source_tags)) == second.source_tags
    assert copy.deepcopy(named).source_tags == named.source_tags
    assert not hasattr(named, "__dict__"), "Way is no longer slotted"


def test_node_tags_are_merged_onto_source_nodes_and_nothing_else_moves(tmp_path) -> None:
    """`node_tags` (FOLLOWUP-SIGNAL-DERIVE's `rm:crossing_signal`) adds a derived
    tag to a source node by id, keeping its own tags, id and location, and leaves
    every other node exactly as it was."""
    source = tmp_path / "source.osm.pbf"
    destination = tmp_path / "written.osm.pbf"
    writer = osmium.SimpleWriter(str(source))
    try:
        writer.add_node(
            osmium.osm.mutable.Node(
                id=1, location=(-77.0, 38.9), tags={"highway": "crossing"}, version=3
            )
        )
        writer.add_node(osmium.osm.mutable.Node(id=2, location=(-77.01, 38.9), tags={}, version=1))
        writer.add_way(
            osmium.osm.mutable.Way(id=100, nodes=[1, 2], tags={"highway": "primary"}, version=1)
        )
    finally:
        close_writer(writer)

    write_extract(
        source,
        destination,
        way_tags={},
        new_nodes=[],
        way_node_ids={},
        node_tags={1: {"rm:crossing_signal": "yes"}},
    )

    seen: dict[int, tuple] = {}

    class Nodes(osmium.SimpleHandler):
        def node(self, n) -> None:  # noqa: N802
            seen[n.id] = (
                {tag.k: tag.v for tag in n.tags},
                round(n.location.lon, 6),
                round(n.location.lat, 6),
            )

    Nodes().apply_file(str(destination))
    assert seen == {
        1: ({"highway": "crossing", "rm:crossing_signal": "yes"}, -77.0, 38.9),
        2: ({}, -77.01, 38.9),
    }


def test_minted_relations_follow_every_source_relation(tmp_path) -> None:
    """The no-U-turn restrictions at medians' ends (`divided.median_uturns`) are
    written after the source's own relations, ascending, with their members and
    tags; an id that is not above the source's is refused."""
    from pipeline.extract import SYNTHETIC_RELATION_ID_FLOOR

    source = tmp_path / "source.osm.pbf"
    writer = osmium.SimpleWriter(str(source))
    try:
        for node_id in (1, 2, 3):
            writer.add_node(
                osmium.osm.mutable.Node(id=node_id, location=(-77.0 + node_id / 1000, 38.9))
            )
        writer.add_way(osmium.osm.mutable.Way(id=100, nodes=[1, 2], tags={"highway": "primary"}))
        writer.add_way(osmium.osm.mutable.Way(id=101, nodes=[2, 3], tags={"highway": "primary"}))
        writer.add_relation(
            osmium.osm.mutable.Relation(
                id=7, members=[("w", 100, "")], tags={"type": "route", "route": "bicycle"}
            )
        )
    finally:
        close_writer(writer)

    restriction = {"type": "restriction", "restriction": "no_u_turn"}
    members = [("w", 100, "from"), ("n", 2, "via"), ("w", 101, "to")]
    destination = tmp_path / "written.osm.pbf"
    write_extract(
        source,
        destination,
        way_tags={},
        new_nodes=[],
        way_node_ids={},
        new_relations=[
            (SYNTHETIC_RELATION_ID_FLOOR + 1, members, restriction),
            (SYNTHETIC_RELATION_ID_FLOOR, members, restriction),
        ],
    )

    seen: list[tuple] = []

    class Relations(osmium.SimpleHandler):
        def relation(self, r) -> None:  # noqa: N802
            seen.append(
                (
                    r.id,
                    [(m.type, m.ref, m.role) for m in r.members],
                    {tag.k: tag.v for tag in r.tags},
                )
            )

    Relations().apply_file(str(destination))
    assert [entry[0] for entry in seen] == [
        7,
        SYNTHETIC_RELATION_ID_FLOOR,
        SYNTHETIC_RELATION_ID_FLOOR + 1,
    ]
    assert seen[1][1:] == (members, restriction)

    with pytest.raises(ValueError, match="needs raising"):
        write_extract(
            source,
            tmp_path / "refused.osm.pbf",
            way_tags={},
            new_nodes=[],
            way_node_ids={},
            new_relations=[(7, members, restriction)],
        )


def test_a_writer_whose_close_fails_cannot_end_the_process_later(tmp_path) -> None:
    """A write that fails (here /dev/full) makes pyosmium's writer throw again when it is
    freed, from a C++ destructor, which aborts the interpreter (exit 134) wherever the
    collector happens to be. close_writer raises the error where it happened and keeps the
    writer from ever being freed, so the process carries on and exits cleanly."""
    if not Path("/dev/full").exists():
        pytest.skip("needs /dev/full")
    script = tmp_path / "full.py"
    script.write_text(
        "import gc, osmium\n"
        "from pipeline.extract import close_writer\n"
        "w = osmium.SimpleWriter(osmium.io.File('/dev/full', 'opl'), overwrite=True)\n"
        "try:\n"
        "    for i in range(1, 2_000_000):\n"
        "        w.add_node(osmium.osm.mutable.Node(id=i, location=(1, 1),"
        " tags={'a': 'b' * 500}, version=1))\n"
        "except Exception:\n"
        "    pass\n"
        "try:\n"
        "    close_writer(w)\n"
        "except Exception:\n"
        "    print('close raised')\n"
        "del w\n"
        "gc.collect()\n"
        "print('carried on')\n"
    )
    src = Path(__file__).resolve().parents[1] / "src"
    done = subprocess.run(
        [sys.executable, str(script)],
        capture_output=True,
        text=True,
        env={
            **os.environ,
            "PYTHONPATH": os.pathsep.join(filter(None, [str(src), os.environ.get("PYTHONPATH")])),
        },
        check=False,
        timeout=120,
    )
    assert done.returncode == 0, done.stderr[-2000:]
    assert done.stdout.split() == ["close", "raised", "carried", "on"], done.stdout
