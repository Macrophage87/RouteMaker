"""How the junction prices (`pipeline.offline_junctions`) are kept: packed by node, as the `turns`
of a network a phone reads (`pipeline.offline_squares` describes them), and in one file beside a
build's squares, which the corridor along a route is priced from (`core.offline_network`).

The file has the count of nodes, their ids in order, where each one's prices start, and the prices
packed (`NodePrices.pack`), so a reader maps it and looks up only the nodes it needs.
"""

from __future__ import annotations

import logging
import mmap
import struct
from array import array
from bisect import bisect_left
from collections import defaultdict
from collections.abc import Container, Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO

logger = logging.getLogger(__name__)

# The stretch ends a network can number at a node; the most at any in the region is 9.
ENDS_MAX = 32
# A price is its steps of feet times this, plus its extra (`offline_junctions`).
EXTRAS = 8
# The prices' file in a build's folder.
PRICES_FILE = "junction-prices.bin"
_MAGIC = b"RMJP\x00\x00\x00\x01"

# An end of a stretch at a node: its way, and the way's next node from there.
End = tuple[int, int]


@dataclass(frozen=True)
class NodePrices:
    """The priced movements at a node: `ends` in order, and (from end, to end, steps, extra) by
    their places in it."""

    node: int
    ends: tuple[End, ...]
    moves: tuple[tuple[int, int, int, int], ...]

    def pack(self) -> bytes:
        out = struct.pack("<BH", len(self.ends), len(self.moves))
        out += b"".join(struct.pack("<qq", *end) for end in self.ends)
        return out + b"".join(struct.pack("<BBBB", *move) for move in self.moves)

    @classmethod
    def unpack(cls, node: int, data: bytes) -> NodePrices:
        ends, moves = struct.unpack_from("<BH", data)
        at = 3 + 16 * ends
        return cls(
            node,
            tuple(struct.iter_unpack("<qq", data[3:at])),
            tuple(struct.iter_unpack("<BBBB", data[at : at + 4 * moves])),
        )


def turns_of(
    stretch_ends: Iterable[tuple[int, int, int]],
    index: Mapping[int, int],
    prices: Mapping[int, bytes],
    border: Container[int] = (),
) -> dict[str, list]:
    """A network's `turns`. `stretch_ends`: the ends at priced nodes, (node, way, the way's next
    node), in the order its `edges` have them; `index`: each node's place in it."""
    ends: defaultdict[int, list[End]] = defaultdict(list)
    for node, way, after in stretch_ends:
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
            (place[priced.ends[a]] * ENDS_MAX + place[priced.ends[b]], steps * EXTRAS + extra)
            for a, b, steps, extra in priced.moves
            if priced.ends[a] in place and priced.ends[b] in place
        ]
        if not moves or len(order) > ENDS_MAX:
            continue
        if shared:
            found["own"].append([place.get(end, -1) for end in here])
        found["at"] += [index[node] - last, len(moves)]
        last = index[node]
        for move, price in sorted(moves):
            found["moves"].append(move)
            found["prices"].append(price)
    return found


def write_prices(path: Path, prices: Mapping[int, bytes]) -> None:
    nodes = sorted(prices)
    starts = array("Q", [0])
    for node in nodes:
        starts.append(starts[-1] + len(prices[node]))
    with path.open("wb") as file:
        file.write(_MAGIC + struct.pack("<Q", len(nodes)))
        file.write(array("q", nodes).tobytes())
        file.write(starts.tobytes())
        for node in nodes:
            file.write(prices[node])


def _whole(file: BinaryIO) -> bool:
    """Whether an open prices file has every byte its own head and list of starts say it has."""
    size = file.seek(0, 2)
    file.seek(0)
    head = file.read(16)
    if len(head) < 16 or not head.startswith(_MAGIC):
        return False
    # The last start is where the prices end; the prices follow it.
    data = 16 + 16 * struct.unpack_from("<Q", head, 8)[0] + 8
    if size < data:
        return False
    file.seek(data - 8)
    return size == data + struct.unpack("<Q", file.read(8))[0]


def read_prices_of(path: Path, nodes: Iterable[int]) -> dict[int, bytes]:
    """The packed prices of those of `nodes` that have any; none where there is no such file, nor
    (logged) where it is not whole: the roads are answered without prices rather than not at all."""
    found: dict[int, bytes] = {}
    try:
        file = path.open("rb")
    except OSError:
        return found
    with file:
        if not _whole(file):
            logger.error("junction prices not read, so none are answered: %s is not whole", path)
            return found
        with (
            mmap.mmap(file.fileno(), 0, access=mmap.ACCESS_READ) as mapped,
            memoryview(mapped) as raw,
        ):
            (count,) = struct.unpack_from("<Q", raw, 8)
            first = 16 + 8 * count
            data = first + 8 * (count + 1)
            with raw[16:first].cast("q") as ids, raw[first:data].cast("Q") as starts:
                at = 0
                # In order, so each search starts where the last one ended.
                for node in sorted(set(nodes)):
                    at = bisect_left(ids, node, at)
                    if at == count:
                        break
                    if ids[at] == node:
                        found[node] = bytes(raw[data + starts[at] : data + starts[at + 1]])
    return found
