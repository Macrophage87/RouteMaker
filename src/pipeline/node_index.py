"""The node index of the rebuild's reads of the clipped extract with node locations, in a
file beside the extract rather than in memory (build memory, 2026-12-22).

osmium hands a way its nodes' locations from a node index it fills as it reads the nodes.
pyosmium's default (`flex_mem`) keeps it in memory: for an extract's few tens of millions
of nodes, scattered over ids up to 13 billion, that is its sparse array, 16 bytes a node,
and up to twice that while the array grows. On the 12-18 build (~60M nodes, a guess from
the 617 MB file) that is ~1-1.5 GB of the worker's own memory, held for the length of each
read and on top of everything the worker holds then: the one-pass read of the ways
(`extract.read_ways` with riders), the beaches (`beaches.read`), and the restricted areas
(`restricted_areas.restricted_areas`, in `classify_facilities`, in the inject_tags stage,
the build's peak).

libosmium's `sparse_file_array` is the same sparse array in a file it maps: the same ids,
the same stored locations, so every way gets the same coordinates
(tests/test_node_index.py), and its pages are file cache, which the kernel writes back and
drops under pressure, not memory the worker owns. Never `dense_*`: node ids pass 13 billion,
so a dense index is 100 GB of address space. The state boundaries' read
(`states.boundary_lines`) has used the same file index since 2026-12-10.

The file is written in a temporary folder beside the extract and removed when the read
ends; folders a killed rebuild left are removed before the next read. Where the disk beside
the extract has less than DISK_FACTOR times the file's size free, or the folder cannot be
written, the index stays in memory (`IN_MEMORY`), as before, with a warning.
"""

from __future__ import annotations

import logging
import shutil
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

logger = logging.getLogger(__name__)

ON_DISK = "sparse_file_array"
# pyosmium's own default, the index these reads used before.
IN_MEMORY = "flex_mem"
SCRATCH_PREFIX = "node-index-"
# The index is 16 bytes a node, which on OSM's PBFs is up to about twice the file (a node
# is 8 to 10 bytes of PBF); `states.DISK_FACTOR`'s margin.
DISK_FACTOR = 2.5


def _remove_stale(folder: Path) -> None:
    for stale in folder.glob(f"{SCRATCH_PREFIX}*"):
        if stale.is_dir():
            logger.warning("removing %s, a node index a stopped rebuild left", stale)
            shutil.rmtree(stale, ignore_errors=True)


def _room(pbf: Path) -> bool:
    needed = DISK_FACTOR * pbf.stat().st_size
    free = shutil.disk_usage(pbf.parent).free
    if free >= needed:
        return True
    logger.warning(
        "%.1f GB free beside %s, short of the %.1f GB (%.1f times the file) a node index "
        "on disk may take; keeping it in memory",
        free / 1e9,
        pbf,
        needed / 1e9,
        DISK_FACTOR,
    )
    return False


@contextmanager
def beside(pbf: str | Path) -> Iterator[str]:
    """The node index to read `pbf` with, as osmium spells it (`apply_file(idx=...)`,
    `osmium.index.create_map`): a `sparse_file_array` in a temporary folder beside `pbf`,
    removed on leaving, or `IN_MEMORY` where the disk is short. The index must not be used
    after the block ends."""
    pbf = Path(pbf)
    _remove_stale(pbf.parent)
    if not _room(pbf):
        yield IN_MEMORY
        return
    try:
        scratch = tempfile.mkdtemp(dir=pbf.parent, prefix=SCRATCH_PREFIX)
    except OSError as error:
        # A folder this user cannot write (a script reading another user's extract).
        logger.warning("no node index beside %s (%s); keeping it in memory", pbf, error)
        yield IN_MEMORY
        return
    try:
        yield f"{ON_DISK},{Path(scratch) / 'nodes.idx'}"
    finally:
        shutil.rmtree(scratch, ignore_errors=True)
