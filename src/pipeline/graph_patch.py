"""Give some ways new stress levels in finished routing graphs, by changing only the bits of
their edges that hold a level (`manage.py spot_fix_routers`; docs/OPERATIONS.md, "Give the
routers a spot fix").

The Lua turns a level into four edge fields: speed, lane count, `use_sidepath` and whether the
speed was tagged (`LEVEL`). Their values are not worked out here. A small model graph is built
with the same Lua and binary from copies of the fixed ways, at their built and new levels, and
an edge is changed only where it equals the copy at its built level: in what must not change
(`SAME`) and in the level's own fields. Where the new level changes nothing, the way is left for
the next build, unless the Lua prices the two levels alike (`SAME_PRICE`). Avoid also changes an
edge's use, which moves shortcuts and so edge ids, so a way going into or out of it is refused.
Nothing else in a tile is written, access included, and `differences` reads both files whole to
prove it.

Shortcut edges name no way, so they keep the old values: only driving uses them, never a bicycle.
"""

from __future__ import annotations

import bisect
import json
import mmap
import os
import shutil
import struct
import tarfile
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path

import osmium

from . import extract, run, tiles, variants

# The Valhalla release whose tile layout this file reads (valhalla/baldr/graphtileheader.h,
# nodeinfo.h, directededge.h, edgeinfo.h). A new release: check them, set this, then run
# tests/test_tile_build_spot_fix.py with its binaries.
LAYOUT = "3.9.1"
HEADER, NODE, TRANSITION, EDGE = 272, 32, 8, 48  # bytes
EDGE_WORDS = EDGE // 8
FORWARD = 1 << 61  # word 0
EDGEINFO = (1 << 25) - 1  # word 1
BICYCLE = 1 << 2 | 1 << 14  # word 3: forward and reverse access
DISMOUNT = 1 << 41  # word 3
DESTINATION_ONLY = 1 << 62  # word 1
# {word: bits}. speed and lanecount; use_sidepath; speed_type.
LEVEL = {2: 0xFF | 0xF << 46, 3: 1 << 40, 5: 1 << 61}
# destination only; use, road class, surface and roundabout; every mode's access, cycle lane and
# dismount; link.
SAME = {
    1: DESTINATION_ONLY,
    2: 0x3F << 40 | 0x3F << 54 | 1 << 61,
    3: 0xFFFFFF | 0x3 << 37 | DISMOUNT,
    5: 1 << 63,
}
URBAN = 8  # speed_assigner.h, kMaxRuralDensity: an untagged speed is lower above it

# The levels lua/routemaker_remap.lua writes nothing different for.
SAME_PRICE = ({1, 1.5, 2}, {4, 4.5})
PCI_BANDS = (None, "fair", "poor")


class Refused(Exception):
    """Nothing was written; the message says why."""


@dataclass(frozen=True)
class Way:
    """A way to fix: the level its graphs were built with, its level now, and what the live table
    says of it that its graph tags hold."""

    way: int
    built: float
    step: float
    facility: str = "none"
    car_free: frozenset[str] = frozenset()
    hazard: bool = False
    surveyed: bool = False  # it has a pavement score


@dataclass(frozen=True)
class Edge:
    way: int
    at: int  # its first byte in the file
    words: tuple[int, ...]
    urban: bool


@dataclass
class Plan:
    """{variant: {byte offset: (word, the bits that may differ)}}. Every way asked for is in one
    of `changed`, `same` (nothing to write: its price does not depend on the change) and
    `left`."""

    writes: dict[variants.Variant, dict[int, tuple[int, int]]]
    left: dict[int, str] = field(default_factory=dict)
    changed: set[int] = field(default_factory=set)
    same: set[int] = field(default_factory=set)


# --- Reading tiles ---------------------------------------------------------------------


def edges(data, start: int, size: int, ways: frozenset[int] | set[int]) -> Iterator[Edge]:
    """The edges of `ways` in the tile at `start`."""
    version = bytes(data[start + 16 : start + 32]).split(b"\0")[0].decode("ascii", "replace")
    if version != LAYOUT:
        raise Refused(f"the graph is Valhalla {version}'s, and this reads {LAYOUT}'s tiles")
    (counts,) = struct.unpack_from("<Q", data, start + 40)
    (transitions,) = struct.unpack_from("<I", data, start + 48)
    (infos,) = struct.unpack_from("<I", data, start + 104)
    node_count, edge_count = counts & 0x1FFFFF, counts >> 21 & 0x1FFFFF
    nodes = start + HEADER
    first = nodes + NODE * node_count + TRANSITION * (transitions & 0x3FFFFF)
    if first + EDGE * edge_count > start + infos or infos > size:
        raise Refused("a graph tile is not laid out as this reads it")
    if not edge_count:
        return
    words = memoryview(data)[first : first + EDGE * edge_count].cast("Q")
    ids = memoryview(data)[start + infos : start + size - size % 4].cast("I")
    found = [i for i, w in enumerate(words[1::EDGE_WORDS]) if ids[(w & EDGEINFO) >> 2] in ways]
    starts: list[int] = []
    for index in found:
        edge = tuple(words[index * EDGE_WORDS : (index + 1) * EDGE_WORDS])
        if not starts:
            second = memoryview(data)[nodes : nodes + NODE * node_count].cast("Q")[1 :: NODE // 8]
            starts = [word & 0x1FFFFF for word in second]
        # The last node whose edges start at or before this one: nodes without edges share
        # the next one's first edge.
        node = bisect.bisect_right(starts, index) - 1
        density = second[node] >> 57 & 0xF
        way = ids[(edge[1] & EDGEINFO) >> 2]
        yield Edge(way, first + index * EDGE, edge, density > URBAN)


@contextmanager
def _mapped(path: Path):
    with open(path, "rb") as handle:
        data = mmap.mmap(handle.fileno(), 0, access=mmap.ACCESS_READ)
        try:
            yield data
        finally:
            try:
                data.close()
            except BufferError:  # a refusal's traceback still holds a view; freed with it
                pass


def tar_edges(path: Path, ways: set[int]) -> list[Edge]:
    """The edges of `ways` in a tiles.tar."""
    if any(way >= 1 << 32 for way in ways):
        raise Refused("a way id over 32 bits is kept in tile fields this does not read")
    with tarfile.open(path, "r:") as tar:
        members = [(m.offset_data, m.size) for m in tar if m.name.endswith(".gph")]
    if not members:
        raise Refused(f"{path} holds no graph tiles")
    with _mapped(path) as data:
        return [e for start, size in members for e in edges(data, start, size, ways)]


# --- The model graph -------------------------------------------------------------------


def model_tags(
    variant: variants.Variant, tags: Mapping[str, str], way: Way, step: float, pci: str | None
) -> dict[str, str] | None:
    """A way's tags in a variant's extract at a level, as `run.inject_tags` writes them, or None
    where the variant drops it. What the live table does not say (a closure, a reviewer's
    surface) is left out: the edge then differs from its copy, and the way is left alone."""
    injected = variants.inject(variant, dict(tags))
    if injected is None:
        return None
    derived: dict[str, object] = {
        "trail_class": variants.is_trail_class(tags),
        "stress_tier": int(step),
        "stress_half": step != int(step) or None,
        "pci": pci,
        "hazard": way.hazard or None,
    }
    derived |= run.facility_derived(
        variant, way.way, {way.way: way.facility}, {way.way: way.car_free}
    )
    if variant in variants.PAVED_GRAPHS and tags.get("surface") in (
        "gravel",
        "fine_gravel",
        "compacted",
    ):
        derived["rough_unpaved"] = True
    return {**injected, **extract.derived_tags(derived)}


class Model:
    """The copies' edges, by their tags: {(urban, forward): words}."""

    def __init__(self) -> None:
        self._index: dict[frozenset, int] = {}
        self._edges: dict[tuple[int, bool, bool], tuple[int, ...]] = {}

    def add(self, tags: Mapping[str, str]) -> None:
        self._index.setdefault(frozenset(tags.items()), len(self._index))

    def edge(self, tags: Mapping[str, str], like: Edge) -> tuple[int, ...] | None:
        copy = self._index[frozenset(tags.items())]
        return self._edges.get((copy, like.urban, bool(like.words[0] & FORWARD)))

    def build(self, work: Path, config_dir: Path, runner: Callable) -> None:
        """Build one copy of each tag set in open country and one in a dense grid of streets."""
        source = work / "model.osm.pbf"
        way_count = self._write(source)
        _path, config = tiles.build_config(config_dir, work, variants.Variant.STANDARD, "model")
        tile_dir = Path(config["mjolnir"]["tile_dir"])
        tile_dir.mkdir(parents=True)
        config["mjolnir"]["data_processing"]["use_admin_db"] = False
        config["mjolnir"]["concurrency"] = 1
        config_path = work / "model.json"
        config_path.write_text(json.dumps(config))
        runner(["valhalla_build_tiles", "-c", str(config_path), str(source)])
        ways = set(range(1, way_count + 1))
        for path in tile_dir.rglob("*.gph"):
            with _mapped(path) as data:
                for edge in edges(data, 0, len(data), ways):
                    copy, urban = divmod(edge.way - 1, 2)
                    if edge.urban != bool(urban):
                        raise Refused(
                            "the model graph's streets are not as dense as they should be"
                        )
                    forward = bool(edge.words[0] & FORWARD)
                    self._edges[copy, edge.urban, forward] = edge.words

    def _write(self, path: Path) -> int:
        """Copy n is way 2n+1 in open country and 2n+2 in town; the fillers follow. Every way
        is 200 m on its own, so none meets another. Degrees here are about 111 and 85 km."""
        copies = [dict(key) for key in self._index]
        writer = osmium.SimpleWriter(str(path), overwrite=True)
        node = way = 0
        ways = []

        def add(tags: dict, lon: float, lat: float) -> None:
            nonlocal node, way
            for end in (0, 0.0018):
                node += 1
                writer.add_node(osmium.osm.mutable.Node(id=node, location=(lon, lat + end)))
            way += 1
            ways.append(osmium.osm.mutable.Way(id=way, nodes=[node - 1, node], tags=tags))

        side = int(len(copies) ** 0.5) + 1
        for index, tags in enumerate(copies):
            row, column = divmod(index, side)
            add(tags, -100 + column * 0.006, 40 + row * 0.005)
            # Within 1 km of the middle of the 4 km of fillers.
            add(tags, -90 + 0.01 * column / side, 40 + 0.01 * row / side)
        copied = way
        for row in range(80):
            for column in range(80):
                add({"highway": "residential"}, -90.02 + column * 0.000625, 39.98 + row * 0.0005)
        for each in ways:
            writer.add_way(each)
        writer.close()
        return copied


# --- What to write ---------------------------------------------------------------------


def _agree(a: Sequence[int], b: Sequence[int], masks: Mapping[int, int]) -> bool:
    return all(not (a[word] ^ b[word]) & mask for word, mask in masks.items())


def _new_words(edge: Edge, copies: Callable, bands: Sequence[str | None], way: Way):
    """The edge's words at the way's new level, or why they cannot be known.
    `copies(step, band)` is the model's edge."""

    def fits(words) -> bool:
        return words and _agree(words, edge.words, SAME) and _agree(words, edge.words, LEVEL)

    wanted = {copies(way.step, band) for band in bands if fits(copies(way.built, band))}
    if not wanted or None in wanted:
        return "the routers hold something about it that its own tags and level do not explain"
    if any(not _agree(words, edge.words, SAME) for words in wanted):
        return "a change into or out of Avoid moves other edges of the graph"
    new = {
        tuple(w & ~LEVEL.get(i, 0) | words[i] & LEVEL.get(i, 0) for i, w in enumerate(edge.words))
        for words in wanted
    }
    return new.pop() if len(new) == 1 else "its pavement score could be read two ways"


def plan(
    graphs: Mapping[variants.Variant, Path],
    ways: Iterable[Way],
    source: Path,
    work: Path,
    config_dir: Path,
    runner: Callable,
) -> Plan:
    """What gives every way its level in every graph. A way is changed in all of them or in none.

    `graphs` are tiles.tar files; `source` is the extract they were built from; `work` is an
    empty folder for the model graph."""
    by_id = {way.way: way for way in ways}
    result = Plan({variant: {} for variant in graphs})
    found = osmium.FileProcessor(str(source), osmium.osm.WAY).with_filter(
        osmium.filter.IdFilter(by_id)
    )
    tags_of = {o.id: dict(o.tags) for o in found}
    for way in by_id.keys() - tags_of.keys():
        result.left[way] = "it is not in the extract the map was built from"
    roads = {}
    for way, tags in tags_of.items():
        if variants.is_trail_class(tags):
            # The Lua reads no trail's level, but the build picks the sidewalks it prices as
            # paths by theirs (`run.rated_sidepath_sidewalks`).
            if tags.get("footway") == "sidewalk":
                result.left[way] = "it is a sidewalk, which a build prices with the roads beside it"
            else:
                result.same.add(way)
        elif any({by_id[way].built, by_id[way].step} <= alike for alike in SAME_PRICE):
            result.same.add(way)
        else:
            roads[way] = tags
    if not roads:
        return result

    model = Model()

    def bands(way: int) -> tuple:
        return PCI_BANDS if by_id[way].surveyed else (None,)

    for way, tags in roads.items():
        for variant in graphs:
            for band in bands(way):
                for step in (by_id[way].built, by_id[way].step):
                    copy = model_tags(variant, tags, by_id[way], step, band)
                    if copy is not None:
                        model.add(copy)
    model.build(work, config_dir, runner)

    writes: dict[int, list] = {way: [] for way in roads}
    seen: set[int] = set()
    for variant, path in graphs.items():
        for edge in tar_edges(path, set(roads)):
            seen.add(edge.way)
            if edge.way in result.left or not edge.words[3] & BICYCLE:
                continue  # closed to bicycles there: no level to price
            way = by_id[edge.way]

            def copies(step, band, edge=edge, way=way, variant=variant):
                tags = model_tags(variant, roads[edge.way], way, step, band)
                return None if tags is None else model.edge(tags, edge)

            new = _new_words(edge, copies, bands(edge.way), way)
            if isinstance(new, str):
                result.left[edge.way] = new
                continue
            writes[edge.way] += [
                (variant, edge.at + 8 * i, new[i], LEVEL[i])
                for i in LEVEL
                if new[i] != edge.words[i]
            ]
    for way in roads.keys() - seen:
        result.left[way] = "it is in none of the graphs"
    for way, rows in writes.items():
        if way in result.left:
            continue
        if not rows:
            result.left[way] = "the routers would not price it at its new level (access or hazard)"
            continue
        result.changed.add(way)
        for variant, at, word, bits in rows:
            result.writes[variant][at] = (word, bits)
    return result


# --- Writing the new graphs ------------------------------------------------------------


def differences(old: Path, new: Path, allowed: Mapping[int, int]) -> int:
    """How many words of two files differ; Refused for any bit outside `allowed`, or another
    size. Both are read whole: this is what says that access and closures are as they were."""
    if old.stat().st_size != new.stat().st_size:
        raise Refused(f"{new} is not the size of {old}")
    count = at = 0
    with open(old, "rb") as a, open(new, "rb") as b:
        while one := a.read(1 << 20):
            two = b.read(1 << 20)
            if one != two:
                pad = -len(one) % 8
                pairs = zip(
                    memoryview(one + bytes(pad)).cast("Q"),
                    memoryview(two + bytes(pad)).cast("Q"),
                    strict=True,
                )
                for index, (x, y) in enumerate(pairs):
                    if x != y:
                        if (x ^ y) & ~allowed.get(at + 8 * index, 0):
                            raise Refused(f"{new} differs from {old} outside the levels' bits")
                        count += 1
            at += len(one)
    return count


def write_graph(old: Path, new: Path, writes: Mapping[int, tuple[int, int]], record: dict) -> None:
    """Make the graph directory `new`: `old`'s, with the words changed and `record` kept under
    `spot_fix` in its build-config.json (the one file of ours that ship-data.sh sends too)."""
    config = json.loads((old / "build-config.json").read_text())
    for section, key in tiles.TILE_PATH_KEYS:
        config[section][key] = config[section][key].replace(f"/{old.name}/", f"/{new.name}/")
    new.mkdir()
    for name in ("admin.sqlite", "tz_world.sqlite"):
        if (old / name).is_file():
            try:
                os.link(old / name, new / name)
            except OSError:  # another account's file, or another disk
                shutil.copyfile(old / name, new / name)
    # Before the tiles, so a graph left half made is known for one (`core.router_fix`).
    config["spot_fix"] = record
    (new / "build-config.json").write_text(json.dumps(config, indent=2, sort_keys=True) + "\n")
    shutil.copyfile(old / "tiles.tar", new / "tiles.tar")
    with open(new / "tiles.tar", "r+b") as handle:
        for at, (word, _bits) in writes.items():
            handle.seek(at)
            handle.write(struct.pack("<Q", word))
        handle.flush()
        os.fsync(handle.fileno())
    differences(old / "tiles.tar", new / "tiles.tar", {at: b for at, (_w, b) in writes.items()})
