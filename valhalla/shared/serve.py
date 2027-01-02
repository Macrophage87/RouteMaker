#!/usr/bin/env python3
"""Start a router on the store the routing graphs share, or on its own tiles.tar.

The eight graphs are mostly the same bytes. `scripts/pack_graphs.py` keeps each distinct stretch of
them once, in DATA_ROOT/tiles/shared/<build>/:

    store.bin       a header page, then the pages themselves
    <variant>.map   which runs of those pages, end to end, make up that graph
    <variant>.rest  what else its tiles.tar held; only the packer reads it, to make the file again

and this runs in the router's container as its entrypoint (compose.beta.shared-graphs.yaml, only
with BETA_SHARED_GRAPHS=1 in .env), before `valhalla_service`:

* no store for the build the router is to serve: it starts on tiles.tar, as it always did, or
  exits where there is none;
* a store: it is checked first, through the library itself and in this container (the library
  loads, the kernel allows the mappings, the map file's checksum is right, map and store are from
  one packing, and SAMPLES pages of the graph are what was packed);
* a check fails: a WARNING, and tiles.tar again; with no tiles.tar either, it exits, and never
  serves a graph it could not check.

The full check, every byte, is the packer's, before the store gets its name.

    serve.py valhalla_service /conf/valhalla-standard.json 3

Python's own library only: it runs in the router image, which has Python 3.12, and the packer
imports the file format from here. A map may be shipped with the store and no tiles.tar.
docs/OPERATIONS.md, "One shared store for the routing graphs".
"""

from __future__ import annotations

import hashlib
import json
import mmap
import os
import shutil
import struct
import subprocess
import sys
from array import array
from dataclasses import dataclass
from pathlib import Path

PAGE = 4096
# A map file: magic, pages of the graph, runs, samples, pages of the store, the tiles.tar's mtime
# in ns, the store's id, the sha256 of the variant's name and this file with this field zero; then
# the runs (first page in the store, pages), then the samples' digests. sharedgraph.c reads the
# start of it too.
HEADER = struct.Struct("<8sQQQQQ32s32s")
MAP_MAGIC = b"RMGRAPH1"
# The store's first page: magic, its pages (this one too), its id: the sha256 of all the others.
STORE_HEADER = struct.Struct("<8sQ32s")
STORE_MAGIC = b"RMSTORE1"
# Pages of each graph looked at when a router starts, evenly spread (our default: 4 MB).
SAMPLES = 1024
DIGEST = 16
CHECK_TIMEOUT_S = 120

LIBRARY = Path(__file__).with_name("sharedgraph.so")
SHARED = Path("/data/all-tiles/shared")
# In the container: the empty stand-in the config names as tiles.tar, in a folder named for the
# build. scripts/beta/warm-routers.sh looks here to learn what a router serves.
RUN_DIR = Path("/tmp/routemaker-shared-graph")


class Unusable(Exception):
    """The store or a map cannot be served, and why."""


def page_digest(page) -> bytes:
    return hashlib.blake2b(page, digest_size=DIGEST).digest()


def sampled(pages: int) -> list[int]:
    """The pages of a graph that a start looks at: the first, the last and evenly between."""
    count = min(pages, SAMPLES)
    return [i * (pages - 1) // max(count - 1, 1) for i in range(count)]


@dataclass
class GraphMap:
    pages: int
    store_pages: int
    mtime_ns: int
    store_id: bytes
    runs: list[tuple[int, int]]
    samples: list[bytes]

    def to_bytes(self, variant: str) -> bytes:
        body = array("Q", [n for run in self.runs for n in run])
        if sys.byteorder != "little":
            body.byteswap()
        rest = body.tobytes() + b"".join(self.samples)

        def header(total: bytes) -> bytes:
            return HEADER.pack(
                MAP_MAGIC,
                self.pages,
                len(self.runs),
                len(self.samples),
                self.store_pages,
                self.mtime_ns,
                self.store_id,
                total,
            )

        total = hashlib.sha256(variant.encode() + header(bytes(32)) + rest).digest()
        return header(total) + rest

    @classmethod
    def from_bytes(cls, raw: bytes, variant: str) -> GraphMap:
        if len(raw) < HEADER.size:
            raise Unusable("the map file is cut short")
        magic, pages, runs, samples, store_pages, mtime_ns, store_id, total = HEADER.unpack_from(
            raw
        )
        if magic != MAP_MAGIC:
            raise Unusable("the map file is not one of ours, or of another version")
        blank = raw[: HEADER.size - 32] + bytes(32) + raw[HEADER.size :]
        if hashlib.sha256(variant.encode() + blank).digest() != total:
            raise Unusable("the map file is damaged, or another graph's")
        end = HEADER.size + 16 * runs
        body = array("Q")
        body.frombytes(raw[HEADER.size : end])
        if sys.byteorder != "little":
            body.byteswap()
        return cls(
            pages,
            store_pages,
            mtime_ns,
            store_id,
            list(zip(body[::2], body[1::2], strict=True)),
            [raw[end + i * DIGEST : end + (i + 1) * DIGEST] for i in range(samples)],
        )


def read_map(folder: Path, variant: str) -> GraphMap:
    """A graph's map, checked against itself and against the store beside it."""
    try:
        graph = GraphMap.from_bytes((folder / f"{variant}.map").read_bytes(), variant)
        with open(folder / "store.bin", "rb") as store:
            head = store.read(STORE_HEADER.size)
            size = os.fstat(store.fileno()).st_size
    except OSError as error:
        raise Unusable(str(error)) from error
    if len(head) < STORE_HEADER.size:
        raise Unusable("the store is cut short")
    magic, pages, store_id = STORE_HEADER.unpack(head)
    if magic != STORE_MAGIC:
        raise Unusable("the store is not one of ours, or of another version")
    if store_id != graph.store_id or pages != graph.store_pages:
        raise Unusable("the map and the store are not from one packing")
    if size != pages * PAGE:
        raise Unusable(f"the store holds {size} bytes, not {pages * PAGE}")
    return graph


def check_mapped() -> None:
    """Runs with the library preloaded: map the stand-in as the router will, look at the samples."""
    folder, variant = Path(os.environ["RM_GRAPH_MAP"]).parent, Path(os.environ["RM_GRAPH_MAP"]).stem
    graph = read_map(folder, variant)
    with open(os.environ["RM_GRAPH_FILE"], "rb") as standin:
        view = mmap.mmap(standin.fileno(), 0, mmap.MAP_SHARED, mmap.PROT_READ)
    view.madvise(mmap.MADV_RANDOM)
    for at, want in zip(sampled(graph.pages), graph.samples, strict=True):
        # Also what a library that did not load fails: the stand-in itself is all zeros.
        if page_digest(view[at * PAGE : (at + 1) * PAGE]) != want:
            raise Unusable(f"page {at} of the graph is not what was packed")


def prepare(config: Path, tiles: Path) -> tuple[Path, dict[str, str]] | None:
    """The config and environment that serve this router's build from the shared store, checked;
    None when there is no store for that build. Raises Unusable when there is and it fails."""
    variant = tiles.parent.parent.name
    try:
        build = os.readlink(tiles.parent).rstrip("/").rpartition("/")[2]
    except OSError:
        build = tiles.parent.name
    folder = SHARED / build
    if not folder.is_dir():
        return None
    graph = read_map(folder, variant)
    run = RUN_DIR / build
    run.mkdir(parents=True)
    standin = run / "tiles.tar"
    with open(standin, "wb") as handle:
        handle.truncate(graph.pages * PAGE)
    # The router reports its tiles.tar's time as its map's (/status), and check_operations compares
    # it with the plain file's.
    mtime = tiles.stat().st_mtime_ns if tiles.is_file() else graph.mtime_ns
    os.utime(standin, ns=(mtime, mtime))
    environment = {
        "LD_PRELOAD": str(LIBRARY),
        "RM_GRAPH_FILE": str(standin),
        "RM_GRAPH_MAP": str(folder / f"{variant}.map"),
        "RM_GRAPH_STORE": str(folder / "store.bin"),
    }
    try:
        done = subprocess.run(
            [sys.executable, "-I", __file__, "--check"],
            env={**os.environ, **environment},
            capture_output=True,
            text=True,
            errors="replace",
            timeout=CHECK_TIMEOUT_S,
            check=False,
        )
    except subprocess.TimeoutExpired:
        raise Unusable(f"the check did not finish in {CHECK_TIMEOUT_S} s") from None
    if done.returncode != 0:
        raise Unusable((done.stderr.strip() or f"the check ended with {done.returncode}")[-500:])
    settings = json.loads(config.read_text())
    settings["mjolnir"]["tile_extract"] = str(standin)
    own = run / config.name
    own.write_text(json.dumps(settings))
    say(f"{variant}: build {build}, from the shared store ({len(graph.runs)} mappings)")
    return own, environment


def say(text: str) -> None:
    print(f"serve: {text}", file=sys.stderr, flush=True)


def main(argv: list[str]) -> int:
    if argv == ["--check"]:
        try:
            check_mapped()
        except (Unusable, OSError, ValueError) as error:
            print(error, file=sys.stderr)
            return 1
        return 0
    command, config, *rest = argv
    tiles = Path(json.loads(Path(config).read_text())["mjolnir"]["tile_extract"])
    shutil.rmtree(RUN_DIR, ignore_errors=True)  # a restarted container keeps its /tmp
    environment: dict[str, str] = {}
    try:
        ready = prepare(Path(config), tiles)
        if ready is None and not tiles.is_file():
            say(f"{tiles} is not there, and there is no shared store for its build; not starting")
            return 1
        if ready is None:
            say(f"{tiles}: no shared store for this build; serving the file itself")
        else:
            config, environment = str(ready[0]), ready[1]
    except (Unusable, OSError) as error:
        shutil.rmtree(RUN_DIR, ignore_errors=True)
        say(f"WARNING: {tiles}: the shared store cannot be used: {error}")
        if not tiles.is_file():
            say(f"{tiles} is not there either; not starting")
            return 1
        say("serving the file itself")
    os.execvpe(command, [command, config, *rest], {**os.environ, **environment})


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
