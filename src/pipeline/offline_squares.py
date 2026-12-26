"""Cuts the whole no-signal road network into squares of a quarter degree, one file each, so maps
that overlap share the squares they have in common and a phone downloads each once.

`cut_squares` reads the ways once, in the order given, and works from files in `work_dir`, so
memory does not grow with the ways, only with the junctions (8 bytes each):

1. Every way is copied to a file, and its node ids to sorted runs; the runs give the junctions
   (a node two ways share or one passes twice).
2. Every way is cut at them (`offline_network.way_edges`, the corridor's rule) and each stretch
   goes whole to the square of its first point as ridden. Nothing is cut at a square's edge or
   written twice.
3. A junction in two or more squares is a border node: every square holding it lists it, first in
   its `nodes`, and the phone joins squares on their coordinates. So two different border nodes on
   the same coordinates would be joined by mistake: all but the first are moved by a millionth of
   a degree, the same way in every square.

A square's file is what `core.offline_network.graph_of` answers, with its places and `border`, the
number of its border nodes. The same network gives the same bytes.

`turns` carries what the movements through its junctions cost (`pipeline.offline_junctions`), for
the nodes where any does: `at` holds, for each, how far on its place in `nodes` is and how many
movements it has; `moves` each movement's stretch ends in and out, as in * ENDS + out; `prices` each
one's STEP_FT steps * 4 + its extra. A node's stretch ends are numbered in the order `edges` has
them. A border node's are numbered over all its squares, which carry the same movements, and `own`
has a list for each border node in `turns`: the numbers of the ends in this square. A priced node
is a junction even where one way alone passes it (a trail over a road closed to bicycles).
"""

from __future__ import annotations

import hashlib
import json
import mmap
import struct
import tempfile
import zlib
from array import array
from bisect import bisect_left
from collections import defaultdict
from collections.abc import Callable, Container, Iterable, Iterator, Mapping
from itertools import chain, pairwise
from pathlib import Path

from core.offline_network import SCALE, VERSION
from core.offline_packs import SQUARE_DEG, square_file, square_id
from pipeline import offline_places
from pipeline.offline_junctions import ENDS_MAX, NodePrices
from pipeline.offline_network import OfflineWay, way_edges

_SQUARE = round(SQUARE_DEG * SCALE)
Square = tuple[int, int]

# How much is held before it goes to a file: node ids in a sorted run (about 40 bytes each while
# it is sorted), and bytes over all the squares. Our defaults.
RUN_IDS = 2_000_000
SAMPLE_EVERY = 1000
SPILL_BYTES = 32_000_000
# zlib's own default: the slowest level saves 0.4 percent on Washington's square for three times
# the time.
LEVEL = 6
# The low bits of a node id that a lookup tries first: most nodes are no junction, and one byte
# says so without searching the junctions.
_FILTER = (1 << 26) - 1

# How `turns` is written: squares cut with another, or none, are cut again.
TURNS_VERSION = 1
ENDS = ENDS_MAX

_WAY = struct.Struct("<qIbbbi")


def square_of(x: int, y: int) -> Square:
    """The square of a point in whole millionths of a degree."""
    return x // _SQUARE, y // _SQUARE


def _text(value) -> str:
    return json.dumps(value, separators=(",", ":"))


def _copy_ways(ways: Iterable[OfflineWay], path: Path, work: Path) -> tuple[list[Path], list[int]]:
    """Every way to `path`, and the ids of all their nodes to sorted runs; the runs and a sample of
    their ids."""
    runs: list[Path] = []
    sample: list[int] = []
    ids: list[int] = []

    def flush() -> None:
        if ids:
            ids.sort()
            runs.append(work / f"run-{len(runs)}")
            runs[-1].write_bytes(array("q", ids).tobytes())
            sample.extend(ids[::SAMPLE_EVERY])
            ids.clear()

    with path.open("wb") as out:
        for way in ways:
            name = b"" if way.name is None else way.name.encode()
            size = -1 if way.name is None else len(name)
            count = len(way.node_ids)
            out.write(_WAY.pack(way.osm_id, count, way.level2, way.flags, way.direction, size))
            out.write(name)
            out.write(array("q", way.node_ids).tobytes())
            out.write(array("d", chain.from_iterable(way.coordinates)).tobytes())
            ids.extend(way.node_ids)
            if len(ids) >= RUN_IDS:
                flush()
    flush()
    return runs, sample


def _read_ways(path: Path) -> Iterator[OfflineWay]:
    with path.open("rb") as file:
        while head := file.read(_WAY.size):
            osm_id, count, level2, flags, direction, size = _WAY.unpack(head)
            name = file.read(size).decode() if size >= 0 else None
            nodes = tuple(array("q", file.read(8 * count)))
            flat = array("d", file.read(16 * count))
            points = tuple(zip(flat[::2], flat[1::2], strict=True))
            yield OfflineWay(osm_id, nodes, points, level2, flags, direction, name)


def _run_part(run: Path, start: int, limit: int | None) -> list[int]:
    """The ids of a sorted run from place `start` to the first at `limit` or over. Mapped only for
    this read, so the runs' pages do not add up."""
    with (
        run.open("rb") as file,
        mmap.mmap(file.fileno(), 0, access=mmap.ACCESS_READ) as mapped,
        memoryview(mapped) as raw,
        raw.cast("q") as ids,
    ):
        end = len(ids) if limit is None else bisect_left(ids, limit, start)
        with ids[start:end] as part:
            return part.tolist()


def _junctions(runs: list[Path], sample: list[int]) -> array:
    """The ids that are in the runs more than once, in order: a range of about RUN_IDS of them at
    a time (`sample`: every SAMPLE_EVERY-th of each run)."""
    found = array("q")
    limits = sorted(set(sorted(sample)[:: max(1, RUN_IDS // SAMPLE_EVERY)]))
    at = [0] * len(runs)
    for limit in [*limits, None]:
        ids: list[int] = []
        for i, run in enumerate(runs):
            part = _run_part(run, at[i], limit)
            at[i] += len(part)
            ids.extend(part)
        ids.sort()
        found.extend(dict.fromkeys(a for a, b in pairwise(ids) if a == b))
    return found


def _lookup(junctions: array) -> Callable[[int], bool]:
    maybe = bytearray(_FILTER + 1)
    for node in junctions:
        maybe[node & _FILTER] = 1
    count = len(junctions)

    def is_junction(node: int) -> bool:
        if not maybe[node & _FILTER]:
            return False
        i = bisect_left(junctions, node)
        return i < count and junctions[i] == node

    return is_junction


class _Spill:
    """Bytes added to one of many files, held until there are SPILL_BYTES of them; no file stays
    open."""

    def __init__(self, work: Path) -> None:
        self.work = work
        self.held: defaultdict[str, bytearray] = defaultdict(bytearray)
        self.size = 0

    def add(self, name: str, data: bytes) -> None:
        self.held[name] += data
        self.size += len(data)
        if self.size >= SPILL_BYTES:
            self.flush()

    def flush(self) -> None:
        for name, data in self.held.items():
            with (self.work / name).open("ab") as file:
                file.write(data)
        self.held.clear()
        self.size = 0

    def read(self, name: str) -> bytes:
        path = self.work / name
        return path.read_bytes() if path.exists() else b""


def _cut(
    path: Path, is_junction: Callable[[int], bool], priced: Container[int], spill: _Spill
) -> tuple[set[Square], dict[int, tuple[int, int]]]:
    """Every stretch to its square's files (`ids` its two nodes, `at` their coordinates, `rows` the
    rest as the text the square carries, `ends` its ends at `priced` nodes); the squares, and the
    nodes, with their coordinates, that a stretch from another square ends at."""
    squares: set[Square] = set()
    reached: dict[int, tuple[int, int]] = {}
    for way in _read_ways(path):
        name = _text(way.name) if way.name else ""
        for edge in way_edges(way, lambda node: node in priced or is_junction(node)):
            flat = [round(v * SCALE) for v in chain.from_iterable(edge.coordinates)]
            square = square_of(flat[0], flat[1])
            end = (flat[-2], flat[-1])
            squares.add(square)
            if square_of(*end) != square:
                reached.setdefault(edge.b_node, end)
            shape = f"[{','.join(map(str, flat[2:-2]))}]" if len(flat) > 4 else "0"
            key = square_id(*square)
            spill.add(f"{key}.ids", struct.pack("<qq", edge.a_node, edge.b_node))
            spill.add(f"{key}.at", struct.pack("<iiii", flat[0], flat[1], *end))
            row = f"{round(edge.length_m, 1)},{edge.level2},{edge.flags}\t{shape}\t{name}\n"
            spill.add(f"{key}.rows", row.encode())
            for node, after in ((edge.a_node, edge.a_next), (edge.b_node, edge.b_next)):
                if node in priced:
                    spill.add(f"{key}.ends", struct.pack("<qqq", node, way.osm_id, after))
    spill.flush()
    return squares, reached


def _borders(
    squares: Iterable[Square], reached: dict[int, tuple[int, int]], spill: _Spill
) -> dict[int, tuple[int, int]]:
    """The nodes in two or more squares, each with the coordinates every square gives it: its own,
    unless a border node with a lower id has them."""
    candidates = set(reached)
    seen: set[int] = set()
    border: set[int] = set()
    for square in squares:
        here = candidates.intersection(array("q", spill.read(f"{square_id(*square)}.ids")))
        border |= here & seen
        seen |= here
    taken = {reached[node] for node in border}
    given: set[tuple[int, int]] = set()
    at = {}
    for node in sorted(border):
        x, y = reached[node]
        if (x, y) in given:
            while (x, y) in taken:
                x += 1
            taken.add((x, y))
        given.add((x, y))
        at[node] = (x, y)
    return at


def _places(places: Iterable[tuple[str, str, float, float]], spill: _Spill) -> None:
    kinds = {kind: i for i, kind in enumerate(offline_places.KINDS)}
    for name, kind, lon, lat in places:
        if kind in kinds:
            x, y = round(lon * SCALE), round(lat * SCALE)
            row = _text([name, kinds[kind], x, y]) + "\n"
            spill.add(f"{square_id(*square_of(x, y))}.places", row.encode())
    spill.flush()


def _turns(
    key: str,
    index: dict[int, int],
    border: Container[int],
    prices: Mapping[int, bytes],
    spill: _Spill,
) -> dict[str, list]:
    """The square's `turns` (the module's docstring); `index`: each node's place in it."""
    ends: defaultdict[int, list[tuple[int, int]]] = defaultdict(list)
    for node, way, after in struct.iter_unpack("<qqq", spill.read(f"{key}.ends")):
        ends[node].append((way, after))
    found: dict[str, list] = {"at": [], "moves": [], "prices": [], "own": []}
    last = 0
    for node in sorted(ends, key=index.__getitem__):
        priced = NodePrices.unpack(node, prices[node])
        here = ends[node]
        shared = node in border
        order = list(priced.ends) if shared else here
        place = {end: i for i, end in enumerate(order)}
        moves = [
            (place[priced.ends[a]] * ENDS + place[priced.ends[b]], steps * 4 + extra)
            for a, b, steps, extra in priced.moves
            if priced.ends[a] in place and priced.ends[b] in place
        ]
        if not moves or len(order) > ENDS:
            continue
        if shared:
            found["own"].append([place.get(end, -1) for end in here])
        found["at"] += [index[node] - last, len(moves)]
        last = index[node]
        for move, price in sorted(moves):
            found["moves"].append(move)
            found["prices"].append(price)
    return found


def _square_json(
    key: str, border: dict[int, tuple[int, int]], prices: Mapping[int, bytes], spill: _Spill
) -> bytes:
    ids = array("q", spill.read(f"{key}.ids")).tolist()
    flat = array("i", spill.read(f"{key}.at"))
    at = dict(zip(ids, zip(flat[::2], flat[1::2], strict=True), strict=True))
    shared = [node for node in at if node in border]
    order = shared + [node for node in at if node not in border]
    for node in shared:
        at[node] = border[node]
    nodes = ",".join(f"{x},{y}" for x, y in (at[node] for node in order))
    index = {node: i for i, node in enumerate(order)}
    del at, order, flat
    names: dict[str, int] = {}
    edges, shapes = [], []
    rows = spill.read(f"{key}.rows").decode().splitlines()
    for a, b, row in zip(ids[::2], ids[1::2], rows, strict=True):
        middle, shape, name = row.split("\t")
        named = names.setdefault(name, len(names)) if name else -1
        edges.append(f"{index[a]},{index[b]},{middle},{named}")
        shapes.append(shape)
    del rows, ids
    tail = f',"turns":{_text(_turns(key, index, border, prices, spill))}' if prices else ""
    del index
    # In the order and spacing the phone's reader needs (frontend lib/packReader.ts).
    places = sorted(json.loads(r) for r in set(spill.read(f"{key}.places").splitlines()))
    return (
        f'{{"v":{VERSION},"nodes":[{nodes}],"edges":[{",".join(edges)}]'
        f',"shapes":[{",".join(shapes)}],"names":[{",".join(names)}]'
        f',"places":{_text(places)},"place_kinds":{_text(offline_places.KINDS)}'
        f',"border":{len(shared)}{tail}}}'
    ).encode()


def cut_squares(
    ways: Iterable[OfflineWay],
    places: Iterable[tuple[str, str, float, float]],
    out_dir: Path,
    work_dir: Path,
    prices: Iterable[NodePrices] = (),
) -> dict[str, dict]:
    """Write every square with a road in it to `out_dir`; by square id, its bytes and checksum.
    `places` are (name, kind, lon, lat); one in a square with no road is left out. `prices`: the
    junctions' (`offline_junctions`), held packed in memory; with none the squares have no `turns`.
    `work_dir`
    takes about 24 bytes for each point of the ways, and what the squares hold uncompressed."""
    with tempfile.TemporaryDirectory(dir=work_dir) as folder:
        work = Path(folder)
        copy = work / "ways"
        runs, sample = _copy_ways(ways, copy, work)
        is_junction = _lookup(_junctions(runs, sample))
        for run in runs:
            run.unlink()
        spill = _Spill(work)
        priced = {found.node: found.pack() for found in prices}
        squares, reached = _cut(copy, is_junction, priced, spill)
        copy.unlink()
        del is_junction
        border = _borders(squares, reached, spill)
        _places(places, spill)
        found = {}
        for square in sorted(squares):
            key = square_id(*square)
            # The header has no time or file name: the checksum says whether the square changed.
            packed = zlib.compress(_square_json(key, border, priced, spill), LEVEL, wbits=31)
            (out_dir / square_file(key)).write_bytes(packed)
            found[key] = {"bytes": len(packed), "sha256": hashlib.sha256(packed).hexdigest()}
        return found
