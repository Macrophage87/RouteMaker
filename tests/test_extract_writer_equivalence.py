"""The variant extract writer writes the same bytes it always did.

`write_extract` used to pass every node, way and relation of the source through a
Python callback, eight times a rebuild (once per graph variant). It now lets
pyosmium hand the untouched nodes straight to the writer and passes unchanged ways'
own tag and node lists through, and the eight writes can run in separate processes
(`ExtractWriters`). None of that may change a variant extract: the classification
checkpoint records each one's SHA-256, and a graph is built from it.

So the writer as it was is kept here, verbatim, as the reference, and the two are run
on the same source and inputs: the files must hash the same. The source carries full
metadata (timestamps, changesets, users) because that is where a shortcut would show:
the old writer kept a node's metadata and rebuilt every way with its version alone.
"""

from __future__ import annotations

import hashlib
import importlib.util
import os
import pickle
import random
import shutil
import time
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path

import osmium
import pytest

from pipeline import extract as extract_module
from pipeline.extract import (
    SYNTHETIC_RELATION_ID_FLOOR,
    ExtractWriters,
    SharedTags,
    TagSets,
    WayTagTable,
    close_writer,
    highest_node_id,
    write_extract,
)
from pipeline.rebuild import RebuildTimedOut

MINTED_FLOOR = 2**42


def reference_write_extract(
    source: str | Path,
    destination: str | Path,
    way_tags: dict[int, dict[str, str]],
    new_nodes: list[tuple[int, float, float, dict[str, str]]],
    way_node_ids: dict[int, list[int]],
    drop_ways: set[int] | None = None,
    node_tags: dict[int, dict[str, str]] | None = None,
    new_relations: Sequence[tuple[int, list[tuple[str, int, str]], dict[str, str]]] = (),
) -> None:
    """`pipeline.extract.write_extract` as of v0.37.0, before the C++ pass-through."""
    drop_ways = drop_ways or set()
    node_tags = node_tags or {}
    Path(destination).unlink(missing_ok=True)
    writer = osmium.SimpleWriter(str(destination))
    try:

        class Copier(osmium.SimpleHandler):
            def __init__(self) -> None:
                super().__init__()
                self.flushed = False
                self.highest_source_node_id = 0
                self.highest_source_relation_id = 0

            def flush_new_nodes(self) -> None:
                if self.flushed:
                    return
                self.flushed = True
                for node_id, lon, lat, tags in sorted(new_nodes):
                    if node_id <= self.highest_source_node_id:
                        raise ValueError(
                            f"minted node {node_id} is not above the highest source node id "
                            f"{self.highest_source_node_id}; the reserved range has been "
                            "overtaken and borders.SYNTHETIC_NODE_ID_FLOOR needs raising"
                        )
                    writer.add_node(
                        osmium.osm.mutable.Node(
                            id=node_id, location=(lon, lat), tags=tags, version=1
                        )
                    )

            def node(self, n) -> None:  # noqa: N802
                self.highest_source_node_id = max(self.highest_source_node_id, n.id)
                extra = node_tags.get(n.id)
                if extra:
                    tags = {tag.k: tag.v for tag in n.tags}
                    tags.update(extra)
                    writer.add_node(n.replace(tags=tags))
                else:
                    writer.add_node(n)

            def way(self, w) -> None:  # noqa: N802
                self.flush_new_nodes()
                if w.id in drop_ways:
                    return
                tags = {tag.k: tag.v for tag in w.tags}
                tags.update(way_tags.get(w.id, {}))
                nodes = way_node_ids.get(w.id) or [n.ref for n in w.nodes]
                writer.add_way(
                    osmium.osm.mutable.Way(id=w.id, nodes=nodes, tags=tags, version=w.version)
                )

            def relation(self, r) -> None:  # noqa: N802
                self.flush_new_nodes()
                self.highest_source_relation_id = max(self.highest_source_relation_id, r.id)
                writer.add_relation(r)

        copier = Copier()
        copier.apply_file(str(source))
        copier.flush_new_nodes()
        for relation_id, members, tags in sorted(new_relations):
            if relation_id <= copier.highest_source_relation_id:
                raise ValueError(
                    f"minted relation {relation_id} is not above the highest source relation "
                    f"id {copier.highest_source_relation_id}; SYNTHETIC_RELATION_ID_FLOOR "
                    "needs raising"
                )
            writer.add_relation(
                osmium.osm.mutable.Relation(id=relation_id, members=members, tags=tags, version=1)
            )
    finally:
        close_writer(writer)


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def meta(rng: random.Random) -> dict:
    """An object's metadata, as a Geofabrik-style extract carries it."""
    return {
        "version": rng.randint(1, 30),
        "changeset": rng.randint(1, 10**8),
        "uid": rng.randint(1, 10**7),
        "user": f"mapper{rng.randint(1, 500)}",
        "timestamp": datetime(2020, 1, 1, tzinfo=UTC).replace(
            day=rng.randint(1, 28), month=rng.randint(1, 12)
        ),
    }


def write_source(path: Path, nodes: int = 30_000, ways: int = 4_000) -> tuple[list[int], list]:
    """A sorted extract big enough to fill several PBF blocks: untagged and tagged
    nodes, roads and buildings, and route relations, all with metadata."""
    rng = random.Random(20261210)
    node_ids = sorted(rng.sample(range(1, 10**9), nodes))
    written: list[tuple[int, list]] = []
    writer = osmium.SimpleWriter(str(path))
    try:
        for node_id in node_ids:
            tags = {}
            if rng.random() < 0.05:
                tags = {"highway": rng.choice(["traffic_signals", "crossing", "stop"])}
            writer.add_node(
                osmium.osm.mutable.Node(
                    id=node_id,
                    location=(-77.2 + rng.random() * 0.4, 38.8 + rng.random() * 0.3),
                    tags=tags,
                    **meta(rng),
                )
            )
        for way_id in sorted(rng.sample(range(1, 10**8), ways)):
            refs = rng.sample(node_ids, rng.randint(2, 12))
            if rng.random() < 0.4:
                tags = {"highway": rng.choice(["residential", "primary", "cycleway", "footway"])}
                if rng.random() < 0.5:
                    tags["name"] = f"Street {way_id % 997}"
                if rng.random() < 0.3:
                    tags["maxspeed"] = "25"
            else:
                tags = {"building": "yes", "addr:housenumber": str(way_id % 400)}
            writer.add_way(osmium.osm.mutable.Way(id=way_id, nodes=refs, tags=tags, **meta(rng)))
            written.append((way_id, refs, tags))
        for relation_id in range(10, 60):
            members = [("w", written[rng.randrange(len(written))][0], "") for _ in range(3)]
            writer.add_relation(
                osmium.osm.mutable.Relation(
                    id=relation_id,
                    members=members,
                    tags={"type": "route", "route": "bicycle"},
                    **meta(rng),
                )
            )
    finally:
        close_writer(writer)
    return node_ids, written


def variant_inputs(node_ids: list[int], ways: list[tuple[int, list, dict]], seed: int) -> dict:
    """What `inject_tags` hands the writer for one variant: derived and changed tags on
    the roads, some roads dropped, border nodes minted into a few, signal tags on nodes
    and U-turn restrictions."""
    rng = random.Random(seed)
    roads = [(way_id, refs, tags) for way_id, refs, tags in ways if "highway" in tags]
    drop = {way_id for way_id, _, _ in roads if rng.random() < 0.1}
    way_tags: dict[int, dict[str, str]] = {}
    for way_id, _, tags in roads:
        if way_id in drop:
            continue
        changes: dict[str, str] = {}
        if tags.get("maxspeed") == "25":
            changes["maxspeed"] = "25 mph"
        if rng.random() < 0.1:
            changes["bicycle"] = "no"
        way_tags[way_id] = {
            **changes,
            "rm:trail_class": "yes" if tags["highway"] in ("cycleway", "footway") else "no",
            "rm:stress_tier": str(rng.randint(1, 4)),
        }
    # A road with an empty diff, as `per_way_tags` can hold.
    kept = [way for way in roads if way[0] not in drop]
    way_tags[kept[0][0]] = {}
    new_nodes = []
    node_lists = {}
    for index, (way_id, refs, _) in enumerate(kept[:40]):
        minted = MINTED_FLOOR + seed * 1000 + index
        new_nodes.append((minted, -77.0 + index * 1e-4, 38.9, {"rm:border": "yes"}))
        node_lists[way_id] = [refs[0], minted, *refs[1:]]
    # The beach paths' copies of their own lists.
    for way_id, refs, _ in kept[40:45]:
        node_lists[way_id] = list(refs)
    node_tags = {node: {"rm:crossing_signal": "yes"} for node in rng.sample(node_ids, 60)}
    node_tags[node_ids[7]] = {}  # a node with nothing to add
    restrictions = [
        (
            SYNTHETIC_RELATION_ID_FLOOR + index,
            [
                ("w", kept[index][0], "from"),
                ("n", kept[index][1][0], "via"),
                ("w", kept[index][0], "to"),
            ],
            {"type": "restriction", "restriction": "no_u_turn"},
        )
        for index in range(1, 6)
    ]
    return {
        "way_tags": way_tags,
        "new_nodes": new_nodes,
        "way_node_ids": node_lists,
        "drop_ways": drop,
        "node_tags": node_tags,
        "new_relations": restrictions,
    }


@pytest.fixture(scope="module")
def source(tmp_path_factory) -> tuple[Path, list[int], list]:
    path = tmp_path_factory.mktemp("source") / "source.osm.pbf"
    node_ids, ways = write_source(path)
    return path, node_ids, ways


@pytest.mark.parametrize("seed", [1, 2, 3])
def test_the_new_writer_writes_the_same_bytes_as_the_old(source, tmp_path, seed) -> None:
    path, node_ids, ways = source
    inputs = variant_inputs(node_ids, ways, seed)
    old, new = tmp_path / "old.osm.pbf", tmp_path / "new.osm.pbf"
    reference_write_extract(path, old, **inputs)
    write_extract(path, new, **inputs)
    assert sha256(new) == sha256(old)
    # And with the highest source node id read once and handed in, as `inject_tags` does.
    given = tmp_path / "given.osm.pbf"
    write_extract(path, given, **inputs, highest_source_node_id=highest_node_id(path))
    assert sha256(given) == sha256(old)


def test_a_source_untouched_is_copied_as_the_old_writer_copied_it(source, tmp_path) -> None:
    path, _, _ = source
    old, new = tmp_path / "old.osm.pbf", tmp_path / "new.osm.pbf"
    reference_write_extract(path, old, {}, [], {})
    write_extract(path, new, {}, [], {})
    assert sha256(new) == sha256(old)


def test_writes_in_separate_processes_are_the_same_files(source, tmp_path) -> None:
    """`ExtractWriters` with two workers, as the cloud box sets REBUILD_EXTRACT_WRITERS,
    against the old writer in this process: the same file for every variant."""
    path, node_ids, ways = source
    seeds = (1, 2, 3)
    with ExtractWriters(2) as writes:
        for seed in seeds:
            writes.submit(
                path, tmp_path / f"new-{seed}.osm.pbf", **variant_inputs(node_ids, ways, seed)
            )
    for seed in seeds:
        old = tmp_path / f"old-{seed}.osm.pbf"
        reference_write_extract(path, old, **variant_inputs(node_ids, ways, seed))
        assert sha256(tmp_path / f"new-{seed}.osm.pbf") == sha256(old), seed


def shared_inputs(inputs: dict, sets: TagSets) -> dict:
    """The same inputs as `inject_tags` now hands them over: each way's changes one
    shared dict per distinct set (`TagSets`), packed as a `WayTagTable`."""
    shared = {way_id: sets(tags) for way_id, tags in inputs["way_tags"].items()}
    return {**inputs, "way_tags": WayTagTable(shared)}


@pytest.mark.parametrize("writers", [1, 2])
def test_shared_tag_sets_write_the_same_extracts(source, tmp_path, writers) -> None:
    """The variant extracts written from shared, packed tag sets hash the same as those
    written from a fresh dict for every way, in this process and in writer processes;
    one `TagSets` serves all the variants, as in `inject_tags`."""
    path, node_ids, ways = source
    seeds = (1, 2, 3)
    sets = TagSets()
    with ExtractWriters(writers) as writes:
        for seed in seeds:
            writes.submit(
                path,
                tmp_path / f"shared-{seed}.osm.pbf",
                **shared_inputs(variant_inputs(node_ids, ways, seed), sets),
            )
    # Far fewer sets than ways: what the memory saving rests on.
    assert len(sets) < len(variant_inputs(node_ids, ways, 1)["way_tags"]) / 4
    for seed in seeds:
        before = tmp_path / f"before-{seed}.osm.pbf"
        write_extract(path, before, **variant_inputs(node_ids, ways, seed))
        assert sha256(tmp_path / f"shared-{seed}.osm.pbf") == sha256(before), seed


def test_a_tag_set_keeps_its_order_and_cannot_be_written() -> None:
    sets = TagSets()
    first = sets({"maxspeed": "25 mph", "rm:stress_tier": "2"})
    assert sets({"maxspeed": "25 mph", "rm:stress_tier": "2"}) is first
    # Order is part of the set: the writer adds new keys in this order.
    flipped = sets({"rm:stress_tier": "2", "maxspeed": "25 mph"})
    assert flipped is not first and list(flipped) == ["rm:stress_tier", "maxspeed"]
    assert first["rm:stress_tier"] is flipped["rm:stress_tier"]  # one string for both
    with pytest.raises(TypeError):
        first["bicycle"] = "no"
    with pytest.raises(TypeError):
        first.update(bicycle="no")


def test_a_packed_table_answers_as_the_dict_and_shares_after_pickling() -> None:
    sets = TagSets()
    mapping = {9: sets({"a": "1"}), 3: sets({}), 2**40: sets({"a": "1"}), 5: sets({"b": "2"})}
    table = pickle.loads(pickle.dumps(WayTagTable(mapping), protocol=pickle.HIGHEST_PROTOCOL))
    assert len(table) == 4
    for way_id, tags in mapping.items():
        assert table.get(way_id) == tags and type(table.get(way_id)) is SharedTags
    assert table.get(4) is None and table.get(2**41) is None and table.get(0, "x") == "x"
    assert table.get(9) is table.get(2**40)


def test_a_failed_write_in_a_worker_fails_the_stage(source, tmp_path) -> None:
    """A minted node id under the source's is refused in a worker as it is in process."""
    path, node_ids, _ = source
    below = [(node_ids[-1] - 1, -77.0, 38.9, {})]
    with pytest.raises(ValueError, match="needs raising"):
        with ExtractWriters(2) as writes:
            writes.submit(path, tmp_path / "refused.osm.pbf", {}, below, {})


def test_the_highest_node_id_is_the_sources(source) -> None:
    path, node_ids, _ = source
    assert highest_node_id(path) == node_ids[-1]


def test_a_minted_node_at_the_highest_id_is_refused_whichever_way_it_is_read(
    source, tmp_path
) -> None:
    path, node_ids, _ = source
    at = [(node_ids[-1], -77.0, 38.9, {})]
    for given in (None, node_ids[-1]):
        with pytest.raises(ValueError, match=f"minted node {node_ids[-1]} is not above"):
            write_extract(path, tmp_path / "x.osm.pbf", {}, at, {}, highest_source_node_id=given)


def test_one_writer_writes_in_this_process() -> None:
    with ExtractWriters(1) as writes:
        assert writes._pool is None
    with pytest.raises(ValueError):
        ExtractWriters(0)


@pytest.mark.skipif(shutil.which("osmium") is None, reason="osmium-tool is not installed")
def test_osmium_tool_and_the_python_pass_find_the_same_highest_node(source, tmp_path) -> None:
    """`highest_node_id` reads `osmium fileinfo -e` where osmium-tool is installed (the
    pipeline image) and falls back to a Python pass: the same number either way, and 0
    for an extract with no nodes."""
    path, node_ids, _ = source
    assert extract_module._highest_node_id_in_python(path) == node_ids[-1]
    assert highest_node_id(path) == node_ids[-1]
    empty = tmp_path / "ways-only.osm.pbf"
    writer = osmium.SimpleWriter(str(empty))
    try:
        writer.add_way(osmium.osm.mutable.Way(id=5, nodes=[1, 2], tags={}))
    finally:
        close_writer(writer)
    assert highest_node_id(empty) == extract_module._highest_node_id_in_python(empty) == 0


def test_without_osmium_tool_the_highest_node_is_read_in_python(source, monkeypatch) -> None:
    path, node_ids, _ = source
    monkeypatch.setattr(extract_module.shutil, "which", lambda name: None)
    assert highest_node_id(path) == node_ids[-1]


def _die(blob: bytes) -> None:
    """A writer killed from outside, as the out-of-memory killer would."""
    os._exit(137)


def test_a_writer_that_dies_says_to_use_one_writer(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(extract_module, "_write_pickled", _die)
    with pytest.raises(RuntimeError, match="set REBUILD_EXTRACT_WRITERS=1"):
        with ExtractWriters(2) as writes:
            writes.submit(tmp_path / "x.osm.pbf", tmp_path / "y.osm.pbf", {}, [], {})


def _sleep(blob: bytes) -> None:
    time.sleep(60)


def test_the_wait_for_writers_ends_at_the_rebuilds_deadline(monkeypatch, tmp_path) -> None:
    """The parent waits no longer than the attempt's remaining budget, and the
    writers still running are stopped."""
    monkeypatch.setattr(extract_module, "_write_pickled", _sleep)
    started = time.monotonic()
    with pytest.raises(RebuildTimedOut):
        with ExtractWriters(2, deadline=started + 3) as writes:
            for name in ("a", "b", "c"):
                writes.submit(tmp_path / "x.osm.pbf", tmp_path / f"{name}.osm.pbf", {}, [], {})
    assert time.monotonic() - started < 30


def _load_settings(module_name: str):
    """`config/settings.py` executed again under another name (test_tile_build_retry)."""
    import config.settings as live

    spec = importlib.util.spec_from_file_location(module_name, live.__file__)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize(("value", "writers"), [(None, 1), ("", 1), (" ", 1), ("2", 2)])
def test_the_setting_defaults_to_one_writer(monkeypatch, value, writers) -> None:
    """Unset or empty (what compose hands the rebuild with nothing in .env) is 1, the
    serial path, our default (unmeasured); the cloud box sets 2."""
    if value is None:
        monkeypatch.delenv("REBUILD_EXTRACT_WRITERS", raising=False)
    else:
        monkeypatch.setenv("REBUILD_EXTRACT_WRITERS", value)
    module = _load_settings("config_settings_extract_writers")
    assert module.REBUILD_EXTRACT_WRITERS == writers
    assert type(module.REBUILD_EXTRACT_WRITERS) is int


@pytest.mark.parametrize("value", ["0", "-1", "x", "2.5", "1e1", "²"])
def test_the_setting_refuses_anything_but_a_whole_number_of_at_least_one(
    monkeypatch, value
) -> None:
    from django.core.exceptions import ImproperlyConfigured

    monkeypatch.setenv("REBUILD_EXTRACT_WRITERS", value)
    with pytest.raises(ImproperlyConfigured, match="REBUILD_EXTRACT_WRITERS must be a whole"):
        _load_settings("config_settings_bad_extract_writers")
