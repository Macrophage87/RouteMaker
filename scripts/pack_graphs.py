#!/usr/bin/env python3
"""Pack a map's routing graphs into one shared store, and check it byte for byte.

    pack_graphs.py pack   --tiles DATA_ROOT/tiles [--build ID] [--keep-free GB] [--mapping-cost N]
    pack_graphs.py verify --tiles DATA_ROOT/tiles [--build ID]
    pack_graphs.py prune  --tiles DATA_ROOT/tiles [--dry-run]

The graphs of one map are mostly the same bytes, but each is a file of its own, so the server keeps
and caches most of them several times over. `pack` reads the finished `<variant>/<build>/tiles.tar`
files and writes `shared/<build>/`: the store, which holds each distinct stretch of pages once,
and a small map for each graph (valhalla/shared/serve.py has the format, and how a router
serves it). The tiles.tar files are only read; they stay, and are what a router goes back to.

pack    writes beside the final name, runs `verify`, and only then gives the folder its name, so a
        folder with its name is always whole. One pack or prune runs at a time. --build is
        standard's `current` unless given. It stops, and leaves nothing, when the disk would be left
        with less than --keep-free GB [10, our default], or when a graph needs more than
        MAX_MAPPINGS mappings.
verify  reads the whole store against its checksum, and, for every graph whose tiles.tar is there,
        compares every byte of every tile.
prune   removes the stores of builds no graph has any more. A build that any variant's folder still
        holds, or any link names, keeps its store. It also removes what a killed pack left.

It needs only Python 3.10 and no packages, so it runs on the server itself, or on the
machine that builds the map. docs/OPERATIONS.md, "One shared store for the routing graphs".
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import mmap
import os
import re
import shutil
import signal
import struct
import sys
import time
from contextlib import contextmanager
from pathlib import Path

_serve = Path(__file__).resolve().parents[1] / "valhalla" / "shared" / "serve.py"
_spec = importlib.util.spec_from_file_location("routemaker_shared_serve", _serve)
serve = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = serve
sys.dont_write_bytecode = True  # run with sudo, it must leave nothing of root's in the checkout
_spec.loader.exec_module(serve)
PAGE = serve.PAGE

# Each graph is compared with those before it, so the closest relatives come first. Any other
# variant goes last.
ORDER = ("standard", "weekend", "paved", "paved-weekend", "ebike", "offroad", "mtb", "no-trail")
# What one more mapping is worth, in pages of store: a stretch shorter than about this is stored
# again rather than pointed at. Our default: on the map of 2026-12-27 it made the store 5.3 GB
# and the most mappings 10,435; 2 gives 4.9 GB and 23,230, 32 gives 6.0 GB and 3,401 (measured).
MAPPING_COST = 8
# The kernel allows a process 65,530 unless told otherwise (vm.max_map_count), and a router
# needs a few hundred of its own. Our default: under half.
MAX_MAPPINGS = 30_000
ENTRY = struct.Struct("<QII")  # index.bin: where the tile starts in the file, its id, its size
BUILD = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")


class Failed(Exception):
    pass


def say(text: str) -> None:
    print(f"pack_graphs: {text}", flush=True)


@contextmanager
def only_one(shared: Path):
    """Held by pack and prune: a second pack of a build would empty the folder the first is about to
    give its final name. The kernel lets go of it however the process ends."""
    import fcntl

    handle = os.open(shared, os.O_RDONLY)
    try:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise Failed(f"another pack or prune is at work in {shared}") from None
        yield
    finally:
        os.close(handle)


class Graph:
    """A finished tiles.tar, by its index.bin, which Valhalla's own tools put first."""

    def __init__(self, path: Path) -> None:
        with open(path, "rb") as handle:
            self.mtime_ns = os.fstat(handle.fileno()).st_mtime_ns
            if os.fstat(handle.fileno()).st_size < 512:
                raise Failed(f"{path} is cut short")
            self.raw = mmap.mmap(handle.fileno(), 0, access=mmap.ACCESS_READ)
        self.header = self.raw[:512]
        if self.header[:10] != b"index.bin\0":
            raise Failed(f"{path} does not start with an index.bin")
        digits = self.header[124:136].strip(b"\0 ")
        size = int(digits, 8) if re.fullmatch(rb"[0-7]+", digits) else -1
        if size < 0 or size % ENTRY.size or 512 + size > len(self.raw):
            raise Failed(f"{path}: its index has an odd size, or is cut short")
        self.entries = list(ENTRY.iter_unpack(self.raw[512 : 512 + size]))
        self.tiles = {tile: (at, length) for at, tile, length in self.entries}
        if len(self.tiles) != len(self.entries) or not self.entries:
            raise Failed(f"{path}: its index is empty or names a tile twice")
        if any(at + length > len(self.raw) for at, length in self.tiles.values()):
            raise Failed(f"{path} is cut short")


def whole_pages(size: int) -> int:
    return -(-size // PAGE)


def equal_stretches(a: list[bytes], b: list[bytes], start: int, end: int):
    """Where a[start:end] and b[start:end] hold the same pages."""
    at = start
    while at < end:
        if a[at] != b[at]:
            at += 1
            continue
        first = at
        while at < end and a[at] == b[at]:
            at += 1
        yield first, at


def choose(
    pages: list[bytes],
    earlier: list[tuple[list[bytes], list[tuple[int, int, int]]]],
    mapping_cost: int = MAPPING_COST,
):
    """Where each page of one tile comes from: [(first page, last + 1, store page - page)], the
    last None for a stretch to be stored anew.

    `earlier` holds, for each graph before this one, the same tile's page digests and its own answer
    from here. A page may come from any earlier graph that has the same page at the same place
    in the tile. The cheapest way through the tile, a stored page costing 1 and each new stretch
    mapping_cost, by dynamic programming over the points where the possible sources change. A
    source is named by store page minus page: along one of those the store is read straight on.
    """
    count = len(pages)
    sources: dict[int, list[tuple[int, int]]] = {}
    for digests, runs in earlier:
        for start, end, shift in runs:
            for stretch in equal_stretches(pages, digests, start, min(end, count)):
                sources.setdefault(shift, []).append(stretch)
    points = {0, count}
    opens: dict[int, set[int]] = {}
    closes: dict[int, set[int]] = {}
    for shift, stretches in sources.items():
        merged: list[list[int]] = []
        for start, end in sorted(stretches):
            if merged and start <= merged[-1][1]:
                merged[-1][1] = max(merged[-1][1], end)
            else:
                merged.append([start, end])
        for start, end in merged:
            points.update((start, end))
            opens.setdefault(start, set()).add(shift)
            closes.setdefault(end, set()).add(shift)
    edges = sorted(points)
    active: set[int] = set()
    costs: dict[int | None, int] = {}
    best, best_source = 0, None
    steps = []
    for start, end in zip(edges, edges[1:], strict=False):
        active -= closes.get(start, set())
        # A source that ends here and begins again is not read straight on from before.
        fresh = opens.get(start, set())
        active |= fresh
        step: dict[int | None, tuple[int, int | None]] = {}
        for source in (None, *sorted(active)):
            cost, before = best + mapping_cost, best_source
            if source in costs and source not in fresh and costs[source] <= cost:
                cost, before = costs[source], source
            step[source] = (cost + (end - start if source is None else 0), before)
        steps.append((start, end, step))
        costs = {source: cost for source, (cost, _) in step.items()}
        best_source = min(costs, key=costs.__getitem__)
        best = costs[best_source]
    answer: list[tuple[int, int, int | None]] = []
    source = best_source
    for start, end, step in reversed(steps):
        if answer and answer[-1][2] == source and answer[-1][0] == end:
            answer[-1] = (start, answer[-1][1], source)
        else:
            answer.append((start, end, source))
        source = step[source][1]
    return answer[::-1]


class Store:
    """store.bin being written: new pages go on the end."""

    def __init__(self, path: Path, keep_free: int) -> None:
        self.path, self.keep_free = path, keep_free
        self.file = open(path, "xb")  # noqa: SIM115 - closed by finish, or with the process
        self.file.write(bytes(PAGE))
        self.pages = 1
        self.sum = hashlib.sha256()

    def add(self, data) -> int:
        """Store these bytes, filled out to whole pages; the first page they got."""
        first, short = self.pages, -len(data) % PAGE
        for piece in (data, bytes(short)):
            self.file.write(piece)
            self.sum.update(piece)
        self.pages += whole_pages(len(data))
        return first

    def check_room(self) -> None:
        room = os.statvfs(self.path)
        if room.f_bavail * room.f_frsize < self.keep_free:
            raise Failed(f"the disk would be left with less than {self.keep_free / 1e9:.0f} GB")

    def finish(self) -> bytes:
        self.file.seek(0)
        store_id = self.sum.digest()
        self.file.write(serve.STORE_HEADER.pack(serve.STORE_MAGIC, self.pages, store_id))
        self.file.flush()
        os.fsync(self.file.fileno())
        self.file.close()
        return store_id


def write_store(graphs: dict[str, Graph], out: Path, keep_free: int, mapping_cost: int) -> None:
    store = Store(out / "store.bin", keep_free)
    runs: dict[str, list[list[int]]] = {name: [] for name in graphs}
    samples: dict[str, dict[int, bytes]] = {}
    size: dict[str, int] = {}

    def lay(name: str, at: int, pages: int) -> None:
        mine = runs[name]
        if mine and sum(mine[-1]) == at:
            mine[-1][1] += pages
        else:
            mine.append([at, pages])

    # Every tile begins a page of its graph's new file, in the same order in all of them.
    order = list(dict.fromkeys(tile for g in graphs.values() for tile in sorted(g.tiles)))
    places: dict[str, dict[int, int]] = {}
    for name, graph in graphs.items():
        at = whole_pages(512 + ENTRY.size * len(graph.entries))
        places[name] = {}
        for tile in order:
            if tile in graph.tiles:
                places[name][tile] = at
                at += whole_pages(graph.tiles[tile][1])
        size[name] = at
        # The index in its own order, which decides the order Valhalla keeps the tiles in.
        head = graph.header + b"".join(
            ENTRY.pack(places[name][tile] * PAGE, tile, length) for _, tile, length in graph.entries
        )
        lay(name, store.add(head), whole_pages(len(head)))
        samples[name] = dict.fromkeys(serve.sampled(at))
        for page in samples[name]:
            if page * PAGE < len(head):
                part = head[page * PAGE : (page + 1) * PAGE]
                samples[name][page] = serve.page_digest(part.ljust(PAGE, b"\0"))

    for tile in order:
        store.check_room()
        earlier = []
        for name, graph in graphs.items():
            if tile not in graph.tiles:
                continue
            at, length = graph.tiles[tile]
            data = memoryview(graph.raw)[at : at + length]
            digests = [serve.page_digest(data[i : i + PAGE]) for i in range(0, length, PAGE)]
            if length % PAGE:
                digests[-1] = serve.page_digest(
                    bytes(data[length - length % PAGE :]).ljust(PAGE, b"\0")
                )
            chosen = []
            for start, end, shift in choose(digests, earlier, mapping_cost):
                if shift is None:
                    shift = store.add(data[start * PAGE : end * PAGE]) - start
                chosen.append((start, end, shift))
                lay(name, start + shift, end - start)
            earlier.append((digests, chosen))
            place, wanted = places[name][tile], samples[name]
            for i, digest in enumerate(digests, place):
                if i in wanted:
                    wanted[i] = digest
            data.release()
    for name in graphs:
        if len(runs[name]) > MAX_MAPPINGS:
            raise Failed(
                f"{name} needs {len(runs[name])} mappings, over the {MAX_MAPPINGS} we allow: try "
                f"--mapping-cost {mapping_cost * 2} (a larger store, fewer mappings)"
            )
    store_id = store.finish()
    for name, graph in graphs.items():
        made = serve.GraphMap(
            size[name],
            store.pages,
            graph.mtime_ns,
            store_id,
            [(at, pages) for at, pages in runs[name]],
            [samples[name][page] for page in serve.sampled(size[name])],
        )
        with open(out / f"{name}.map", "xb") as handle:
            handle.write(made.to_bytes(name))
            handle.flush()
            os.fsync(handle.fileno())
        say(f"{name}: {size[name] * PAGE / 1e6:.0f} MB in {len(runs[name])} mappings")


def stretches(graph, store, at: int, length: int, starts: list[int]):
    """The pieces of the store that are bytes at..at+length of a packed graph."""
    from bisect import bisect_right

    run = bisect_right(starts, at // PAGE) - 1
    end = at + length
    while at < end:
        first, pages = graph.runs[run]
        stop = min(end, (starts[run] + pages) * PAGE)
        from_ = first * PAGE + at - starts[run] * PAGE
        yield store[from_ : from_ + stop - at]
        at, run = stop, run + 1


def verify_folder(folder: Path, tiles: Path, build: str) -> None:
    """Raises Failed unless the store is whole and every graph here has all its tiles' bytes."""
    names = sorted(path.stem for path in folder.glob("*.map"))
    if not names:
        raise Failed(f"{folder} holds no graph")
    maps = {name: serve.read_map(folder, name) for name in names}
    with open(folder / "store.bin", "rb") as handle:
        raw = mmap.mmap(handle.fileno(), 0, access=mmap.ACCESS_READ)
    store = memoryview(raw)
    found = hashlib.sha256()
    for at in range(PAGE, len(store), 1 << 24):
        found.update(store[at : at + (1 << 24)])
    if found.digest() != maps[names[0]].store_id:
        raise Failed(f"{folder}/store.bin is damaged: its checksum is not its own")
    compared = 0
    for name, graph in maps.items():
        starts, at = [], 0
        for first, pages in graph.runs:
            if first < 1 or pages < 1 or first + pages > graph.store_pages:
                raise Failed(f"{name}.map points outside the store")
            starts.append(at)
            at += pages
        if at != graph.pages:
            raise Failed(f"{name}.map does not make up its whole graph")

        def read(at: int, length: int, graph=graph, starts=starts) -> bytes:
            return b"".join(stretches(graph, store, at, length, starts))

        for page, want in zip(serve.sampled(graph.pages), graph.samples, strict=True):
            if serve.page_digest(read(page * PAGE, PAGE)) != want:
                raise Failed(f"{name}.map: its sample of page {page} is wrong")
        path = tiles / name / build / "tiles.tar"
        if not path.is_file():
            say(f"{name}: no {path} to compare with; the store's checksum is right")
            continue
        plain = Graph(path)
        if read(0, 512) != plain.header:
            raise Failed(f"{name}: the index's header differs")
        packed = list(ENTRY.iter_unpack(read(512, ENTRY.size * len(plain.entries))))
        if [e[1:] for e in packed] != [e[1:] for e in plain.entries]:
            raise Failed(f"{name}: the index lists other tiles")
        for (at, tile, length), (plain_at, _, _) in zip(packed, plain.entries, strict=True):
            done = 0
            for piece in stretches(graph, store, at, length, starts):
                # In steps, so that a tile never sits in memory twice over.
                for i in range(0, len(piece), 1 << 20):
                    part = bytes(piece[i : i + (1 << 20)])
                    if part != plain.raw[plain_at + done : plain_at + done + len(part)]:
                        raise Failed(f"{name}: tile {tile} differs from its tiles.tar")
                    done += len(part)
            if done != length:
                raise Failed(f"{name}: tile {tile} is cut short")
        compared += 1
        say(f"{name}: all {len(packed)} tiles equal its tiles.tar, byte for byte")
    say(f"{folder}: whole, {compared} of {len(names)} graphs compared with their tiles.tar")


def prune(tiles: Path, dry_run: bool = False) -> list[str]:
    """Remove the stores of builds that no variant has and no link names; their names."""
    root = tiles / "shared"
    if not root.is_dir():
        return []
    with only_one(root):
        used = set()
        for variant in tiles.iterdir():
            if variant.name == "shared" or variant.is_symlink() or not variant.is_dir():
                continue
            for entry in variant.iterdir():
                used.add(os.path.basename(os.readlink(entry)) if entry.is_symlink() else entry.name)
        gone = sorted(
            e.name
            for e in root.iterdir()
            if e.is_dir() and e.name not in used and BUILD.fullmatch(e.name)
        )
        # The lock is ours, so a folder with a pack's working name was left by a killed one.
        gone += sorted(e.name for e in root.glob(".*.part") if e.is_dir())
        for name in gone:
            say(f"{'would remove' if dry_run else 'removing'} {root / name}: no graph uses it")
            if not dry_run:
                shutil.rmtree(root / name)
    return gone


def pack(tiles: Path, build: str, keep_free: int, mapping_cost: int = MAPPING_COST) -> None:
    paths = {path.parent.parent.name: path for path in tiles.glob(f"*/{build}/tiles.tar")}
    names = [n for n in ORDER if n in paths] + sorted(set(paths) - set(ORDER))
    if len(names) < 2:
        raise Failed(f"fewer than two graphs of build {build} under {tiles}")
    final = tiles / "shared" / build
    if final.exists():
        raise Failed(f"{final} is there already; `verify` checks it")
    total = sum(paths[n].stat().st_size for n in names)
    # Half of them: the two maps measured come to about a third.
    room = shutil.disk_usage(tiles).free - total // 2
    if room < keep_free:
        raise Failed(
            f"too little room: {total / 2e9:.0f} GB for the store (at most, we expect) and "
            f"{keep_free / 1e9:.0f} GB to spare"
        )
    if not final.parent.is_dir():
        final.parent.mkdir(exist_ok=True)
        final.parent.chmod(0o755)  # whatever the umask: a router's reader may be another user
    with only_one(final.parent):
        if final.exists():  # another pack finished since the look above
            raise Failed(f"{final} is there already; `verify` checks it")
        part = final.with_name(f".{build}.part")
        for left in final.parent.glob(".*.part"):  # of a run that was killed outright
            shutil.rmtree(left)
        shutil.rmtree(part, ignore_errors=True)
        part.mkdir(mode=0o755)
        began = time.monotonic()
        try:
            write_store({name: Graph(paths[name]) for name in names}, part, keep_free, mapping_cost)
            say(f"packed in {time.monotonic() - began:.0f} s; checking it")
            verify_folder(part, tiles, build)
            for path in part.iterdir():
                path.chmod(0o644)
            part.chmod(0o755)
            os.rename(part, final)
        except BaseException:
            shutil.rmtree(part, ignore_errors=True)
            raise
    size = sum(path.stat().st_size for path in final.iterdir())
    say(
        f"{final}: {len(names)} graphs, {total / 1e9:.1f} GB in {size / 1e9:.1f} GB, "
        f"{time.monotonic() - began:.0f} s"
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    parser.add_argument("command", choices=("pack", "verify", "prune"))
    parser.add_argument("--tiles", type=Path, required=True, help="DATA_ROOT/tiles")
    parser.add_argument("--build", help="the map's build id [standard's current]")
    parser.add_argument("--keep-free", type=float, default=10, help="GB to leave on the disk [10]")
    parser.add_argument(
        "--mapping-cost",
        type=int,
        default=MAPPING_COST,
        help=f"more: fewer mappings, a larger store [{MAPPING_COST}]",
    )
    parser.add_argument("--dry-run", action="store_true", help="prune: only say what would go")
    args = parser.parse_args(argv)
    for name in (signal.SIGHUP, signal.SIGTERM):  # a dropped connection leaves nothing half packed
        signal.signal(name, lambda number, _frame: sys.exit(128 + number))
    try:
        if args.command == "prune":
            prune(args.tiles, args.dry_run)
            return 0
        build = args.build
        if build is None:
            build = os.path.basename(os.readlink(args.tiles / "standard" / "current"))
        if not BUILD.fullmatch(build):
            raise Failed(f"odd build id {build!r}")
        if args.command == "pack":
            pack(args.tiles, build, int(args.keep_free * 1e9), args.mapping_cost)
        else:
            verify_folder(args.tiles / "shared" / build, args.tiles, build)
    except (Failed, serve.Unusable, OSError) as error:
        print(f"pack_graphs: FAILED: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
