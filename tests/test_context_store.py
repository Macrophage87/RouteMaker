"""What a save point of the in-memory context keeps, and what it refuses to
(`pipeline.context_store`). A whole context's round trip, from a real classification, is in
tests/test_rebuild_save_points.py."""

from __future__ import annotations

import dataclasses
import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from pipeline import context_store, extract
from pipeline.checkpoint import sha256_file
from pipeline.run import RebuildContext


def context_of(tmp_path: Path, ways=(), **more) -> RebuildContext:
    context = RebuildContext(
        source_pbf=tmp_path / "source.osm.pbf", work_dir=tmp_path, reference_dir=tmp_path
    )
    context.ways = list(ways)
    context.ways_by_id = {way.osm_id: way for way in context.ways}
    for name, value in more.items():
        setattr(context, name, value)
    return context


def way(osm_id: int, **more) -> extract.Way:
    fields = {
        "tags": {"highway": "residential"},
        "node_ids": [1, 2, 3],
        "coordinates": [(-77.0, 38.9), (-77.0, 38.91), (-77.0, 38.92)],
        "located": [0, 1, 2],
    }
    return extract.Way(osm_id=osm_id, **{**fields, **more})


def round_trip(context: RebuildContext, tmp_path: Path) -> RebuildContext:
    context_store.save(context, tmp_path / "context")
    loaded = context_of(tmp_path)
    context_store.load(loaded, tmp_path / "context")
    return loaded


def test_every_context_field_is_saved_or_listed_as_not_saved() -> None:
    """A field in neither would come back empty from a save point. Add a new one to SAVED if
    a stage up to INJECT_TAGS sets it and a later one reads it; else to NOT_SAVED, under
    the reason that fits."""
    names = {field.name for field in dataclasses.fields(RebuildContext)}
    saved = set(context_store.SAVED)
    assert len(saved) == len(context_store.SAVED)
    assert not saved & context_store.NOT_SAVED
    assert names - saved - context_store.NOT_SAVED == set(), "neither saved nor listed"
    assert (saved | context_store.NOT_SAVED) - names == set(), "no such field"


def test_a_context_with_a_field_nobody_listed_is_not_saved(tmp_path) -> None:
    @dataclasses.dataclass
    class Longer(RebuildContext):
        forgotten: int = 0

    context = Longer(
        source_pbf=tmp_path / "source.osm.pbf", work_dir=tmp_path, reference_dir=tmp_path
    )
    with pytest.raises(context_store.ContextNotSaved, match="forgotten"):
        context_store.save(context, tmp_path / "context")
    assert list(tmp_path.iterdir()) == []


def test_every_field_of_a_way_comes_back(tmp_path) -> None:
    """Compared field by field: `Way`'s own equality leaves out its source tags and time."""
    assert [field.name for field in dataclasses.fields(extract.Way)] == [
        "osm_id",
        "tags",
        "node_ids",
        "coordinates",
        "located",
        "source_tags",
        "edited",
    ], "a new field of Way: write it in _way_rows and read it in _WayBuilder"
    stamp = datetime(2026, 10, 1, 12, tzinfo=UTC)
    changed = way(2, edited=stamp)
    changed.tags["bicycle"] = "yes"
    reordered = way(3, tags={"highway": "service", "name": "Alley"})
    reordered.tags = {"name": "Alley", "highway": "service"}
    clipped = way(4, coordinates=[(-77.0, 38.9)], located=[2], node_ids=[7, 8, 9])
    ways = [way(1), changed, reordered, clipped, way(5, edited=stamp)]
    loaded = round_trip(context_of(tmp_path, ways), tmp_path)
    for was, now in zip(ways, loaded.ways, strict=True):
        for field in dataclasses.fields(extract.Way):
            before, after = getattr(was, field.name), getattr(now, field.name)
            assert before == after and type(before) is type(after), field.name
        assert list(was.tags) == list(now.tags) and list(was.source_tags) == list(now.source_tags)
    assert "bicycle" not in loaded.ways[1].source_tags
    first, last = loaded.ways[0], loaded.ways[4]
    assert first.source_tags is last.source_tags and first.located is last.located
    assert first.tags is not last.tags, "a way's working tags are its own"


def test_a_line_of_coordinates_comes_back_a_line(tmp_path) -> None:
    line = extract.Line([(-77.0, 38.9), (-77.0123456789, 38.91)])
    context = context_of(tmp_path, [way(1, coordinates=line, node_ids=[1, 2], located=[0, 1])])
    now = round_trip(context, tmp_path).ways[0].coordinates
    assert type(now) is extract.Line and list(now) == list(line)


@pytest.mark.parametrize("size", [1, 2, 100])
def test_large_fields_go_in_chunks_and_come_back_whole(tmp_path, monkeypatch, size) -> None:
    monkeypatch.setattr(context_store, "WAYS", size)
    monkeypatch.setattr(context_store, "ENTRIES", size)
    context = context_of(
        tmp_path,
        [way(i) for i in (9, 3, 5)],
        aadt_by_way={5: 100, 3: 200, 9: 300},
        cbd_sidewalks={3, 9},
        route_blazes={3: ("red",), 5: ("blue", "white")},
    )
    loaded = round_trip(context, tmp_path)
    for name in ("aadt_by_way", "cbd_sidewalks", "route_blazes"):
        assert getattr(loaded, name) == getattr(context, name)
    assert list(loaded.aadt_by_way) == [5, 3, 9]
    assert list(loaded.ways_by_id) == [9, 3, 5]
    assert all(loaded.ways_by_id[w.osm_id] is w for w in loaded.ways)


def test_a_way_held_by_another_field_is_the_way_itself(tmp_path) -> None:
    ways = [way(1), way(2)]
    context = context_of(tmp_path, ways, corridor_report={"way": ways[1]})
    loaded = round_trip(context, tmp_path)
    assert loaded.corridor_report["way"] is loaded.ways[1]
    context.corridor_report = {"way": way(2)}
    with pytest.raises(context_store.ContextNotSaved, match="outside"):
        context_store.save(context, tmp_path / "context")


def test_class_tags_that_are_the_ways_own_are_refused(tmp_path) -> None:
    """They would come back as a copy, and a later change to the way would miss them."""
    one = way(1)
    context = context_of(tmp_path, [one], class_tags_by_way={1: one.tags})
    with pytest.raises(context_store.ContextNotSaved, match="working tags"):
        context_store.save(context, tmp_path / "context")
    context.class_tags_by_way = {1: dict(one.tags)}
    assert round_trip(context, tmp_path).class_tags_by_way == {1: one.tags}


def test_the_file_is_described_as_it_is_and_an_error_leaves_none(tmp_path) -> None:
    context, path = context_of(tmp_path, [way(1)]), tmp_path / "context"
    facts = context_store.save(context, path)
    stat = path.stat()
    assert json.loads(json.dumps(facts)) == {
        "size": stat.st_size,
        "sha256": sha256_file(path),
        "mtime_ns": stat.st_mtime_ns,
    }
    path.unlink()

    def full() -> None:
        raise OSError(28, "No space left on device")

    with pytest.raises(OSError, match="No space"):
        context_store.save(context, path, full)
    assert list(tmp_path.iterdir()) == []


def test_a_file_that_ends_early_sets_nothing(tmp_path) -> None:
    path = tmp_path / "context"
    context_store.save(context_of(tmp_path, [way(i) for i in range(500)]), path)
    path.write_bytes(path.read_bytes()[:-40])
    loaded = context_of(tmp_path)
    with pytest.raises((EOFError, OSError)):
        context_store.load(loaded, path)
    assert loaded.ways == [] and loaded.ways_by_id == {}
