"""Map chunks (`pipeline.chunks`): the table, each chunk's minted-id range, and floors.

Today's rebuild is one chunk, the whole map. The tests here hold it to the ids and the
floors it had before chunks existed, so this groundwork changes no output.
"""

from __future__ import annotations

import pytest

from pipeline import borders, chunks, extract, source


def test_dc_and_maryland_are_one_chunk_and_virginia_and_florida_are_alone() -> None:
    assert chunks.chunk_of("DC") == chunks.chunk_of("MD")
    assert chunks.chunk_of("DC").states == ("DC", "MD")
    assert chunks.chunk_of("VA").states == ("VA",)
    assert chunks.chunk_of("FL").states == ("FL",)
    # A state no merge names is a chunk of its own, keyed by its code.
    assert chunks.chunk_of("wv") == chunks.Chunk("wv", ("WV",), 54)
    assert chunks.chunk_of("PA").key == "pa"


def test_every_state_of_every_area_has_a_chunk() -> None:
    """The chunks follow the states, not the areas: every state an area downloads has one."""
    states = {s for area in source.AREA_STATES.values() for s in area}
    assert {c.key for c in chunks.chunks_of(states)} == {
        *("ct", "de", "dc-md", "fl", "ga", "ma", "me", "nc", "nh", "nj", "ny", "pa", "ri", "sc"),
        *("va", "vt", "wv"),
    }
    slots = [c.slot for c in chunks.chunks_of(states)]
    assert slots == [9, 10, 11, 12, 13, 23, 25, 33, 34, 36, 37, 42, 44, 45, 50, 51, 54]


def test_western_maryland_and_pittsburgh_spans_three_chunks() -> None:
    """The joined area crosses the Mason-Dixon line, a land border, and the PA/WV line: its
    Maryland part is prepared with DC, Pennsylvania and West Virginia each alone."""
    area = chunks.chunks_of(source.AREA_STATES["western-md-pittsburgh"])
    assert [c.key for c in area] == ["dc-md", "pa", "wv"]


def test_an_unknown_state_is_refused() -> None:
    with pytest.raises(ValueError, match="not a state code"):
        chunks.chunk_of("XX")


def test_every_chunk_has_its_own_slot_and_none_takes_the_whole_maps() -> None:
    every = chunks.chunks_of(chunks.STATE_FIPS)
    slots = [c.slot for c in every]
    assert len(slots) == len(set(slots))
    assert all(0 < s < chunks.SPLIT_CHUNK_SLOTS.start for s in slots)
    # The slots above the FIPS codes are kept for states split into several chunks.
    assert chunks.SPLIT_CHUNK_SLOTS == range(73, 256)
    assert chunks.whole_map(["DC", "FL"]).slot == chunks.WHOLE_MAP_SLOT == 0


def test_the_slots_fill_the_reserved_node_range_and_never_overlap() -> None:
    floor = borders.SYNTHETIC_NODE_ID_FLOOR
    ranges = [chunks.id_range(s, floor) for s in range(chunks.ID_SLOTS)]
    assert ranges[0].start == floor
    assert ranges[-1][-1] == borders.SYNTHETIC_NODE_ID_CEILING
    for lower, upper in zip(ranges, ranges[1:], strict=False):
        assert lower[-1] + 1 == upper.start
    with pytest.raises(ValueError):
        chunks.id_range(chunks.ID_SLOTS, floor)


def test_the_whole_map_mints_the_node_ids_the_single_counter_did() -> None:
    before = borders.SyntheticNodeIds()
    now = borders.SyntheticNodeIds.for_chunk(chunks.WHOLE_MAP_SLOT)
    assert [now.allocate() for _ in range(1000)] == [before.allocate() for _ in range(1000)]
    assert borders.SyntheticNodeIds.for_chunk(0).allocate() == borders.SYNTHETIC_NODE_ID_FLOOR


def test_the_whole_map_finds_the_same_border_nodes() -> None:
    """The border pass, end to end over a way that crosses the line three times."""

    def state_at(lon: float, lat: float) -> str:
        return "DC" if lon >= -77.0 else "VA"

    way = [(i, lon, 38.9) for i, lon in enumerate((-76.99, -77.01, -76.99, -77.01))]
    before = list(borders.find_state_crossings(42, way, state_at, borders.SyntheticNodeIds()))
    now = list(
        borders.find_state_crossings(
            42, way, state_at, borders.SyntheticNodeIds.for_chunk(chunks.WHOLE_MAP_SLOT)
        )
    )
    assert now == before
    assert [n.node_id for n in now] == [borders.SYNTHETIC_NODE_ID_FLOOR + i for i in range(3)]


def test_a_chunk_mints_only_inside_its_own_slot() -> None:
    va = chunks.chunk_of("VA")
    ids = chunks.id_range(va.slot, borders.SYNTHETIC_NODE_ID_FLOOR)
    allocator = borders.SyntheticNodeIds.for_chunk(va.slot)
    assert allocator.allocate() == ids.start
    assert borders.SyntheticNodeIds.is_synthetic(ids.start)
    last = borders.SyntheticNodeIds(ids[-1], ids[-1])
    assert last.allocate() == ids[-1]
    with pytest.raises(borders.NodeIdExhausted):
        last.allocate()


def test_the_whole_map_mints_the_relation_ids_it_did(monkeypatch) -> None:
    """`run.median_restrictions` numbered its relations SYNTHETIC_RELATION_ID_FLOOR + i;
    the whole map's slot gives the same, and another chunk's slot its own."""
    from pipeline import run
    from routemaker import divided

    uturns = [(100 + i, 200 + i, 300 + i) for i in range(50)]
    monkeypatch.setattr(divided, "median_uturns", lambda ways, two_way=None: uturns)
    old = [extract.SYNTHETIC_RELATION_ID_FLOOR + i for i in range(len(uturns))]
    assert [r[0] for r in run.median_restrictions([])] == old
    assert [r[0] for r in run.median_restrictions([], chunks.WHOLE_MAP_SLOT)] == old
    fl = chunks.chunk_of("FL").slot
    fl_ids = [r[0] for r in run.median_restrictions([], fl)]
    assert fl_ids[0] == extract.SYNTHETIC_RELATION_ID_FLOOR + fl * chunks.ID_SLOT_WIDTH
    assert not set(fl_ids) & set(old)


def test_the_whole_maps_floors_are_the_settings_own() -> None:
    """Today's thresholds, read through the chunk lookup, are unchanged."""
    from django.conf import settings

    from config import settings as production

    for name in ("REBUILD_CALM_RUN_FLOORS", "REBUILD_LONG_TRAIL_FLOORS"):
        value = getattr(production, name)
        assert chunks.floors_for(value) == tuple(value)
        assert chunks.floors_for(value, chunks.WHOLE_MAP_KEY) == tuple(value)
        assert chunks.floors_for(getattr(settings, name)) == tuple(getattr(settings, name))


def test_floors_per_chunk() -> None:
    per_chunk = {chunks.WHOLE_MAP_KEY: (15000, 1200), "dc-md": (8000, 700), "fl": (900, 40)}
    assert chunks.floors_for(per_chunk, "fl") == (900, 40)
    assert chunks.floors_for(per_chunk) == (15000, 1200)
    with pytest.raises(KeyError, match="measure the chunk"):
        chunks.floors_for(per_chunk, "va")
    # The whole map's floors are never applied to one state's share of it.
    with pytest.raises(KeyError, match="whole map's floors only"):
        chunks.floors_for((15000, 1200), "fl")


def test_the_chunk_module_imports_only_the_standard_library() -> None:
    """Like `pipeline.source`: anything may import it, settings included."""
    from pathlib import Path

    from tests.test_source_is_stdlib_only import non_stdlib_imports

    text = (Path(chunks.__file__)).read_text()
    assert non_stdlib_imports(text) == []
