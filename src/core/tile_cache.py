"""The stress tile cache: a drawn tile is kept, and every tile the map asks
for is drawn ahead.

Revision round 2 (ops review, blocker): with no cache, every tile request drew
from the segment table, a cold z10 draw took seconds, and one address inside its
600 tiles a minute held every gunicorn worker for 50 s - routing and /healthz
with them. The tiles change only when a promotion replaces the live table, so
a drawn tile is good until then.

- Where: the `stress_tile_cache` table (`core.models.StressTileCache`), keyed on
  the tile's ETag (the live table's oid, its optional columns and the tile
  format) and z/x/y. A table rather than files under DATA_ROOT, because the api
  already reaches the database from every worker, a lookup is one indexed
  read, and a new file tree would need its own writer, volume and Caddy route.
  It is excluded from the nightly dump and refills itself.
- What is kept for good: every z7-14 tile over the coverage box, drawn ahead
  by `predraw` after every promotion (the weekly rebuild calls it; so does
  `manage.py predraw_stress_tiles`), zoom by zoom over every area. What it leaves,
  and what an edit or a promotion takes away, `resume` draws in the worker, a short
  slice a minute (`config.procrastinate.draw_missing_tiles`). The map asks for nothing past z14 (it
  draws z15-16 from the z14 tile), so once the pre-draw has run no tile the
  map asks for is drawn on request. The owner, 2026-09-28: "It takes a very
  long time to load those roads.", and where: "Zoomed in (street level)"
  (OWNER-DECISIONS 63) - a cold z14 tile took 1.4 s to draw, through the
  api's one draw slot, and a street-level screen 20-30 s.
- What is kept while there is room: a z15-16 tile the api draws on request,
  up to `MAX_BYTES` of them; past that the oldest go first.
- After a road edit (`rekey_after_edit`) the tiles over the road are drawn again: from z12 on
  request, z7-11 in the background (`core.far_tiles`), the old one served until then.
- Stale rows (another table, another format) are deleted by `predraw` and by
  every eviction.
"""

from __future__ import annotations

import logging
import math
import random
import threading
import time
from collections.abc import Iterable, Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager, suppress
from datetime import UTC, datetime
from itertools import batched
from types import ModuleType
from typing import NamedTuple

import psycopg
from django.conf import settings
from django.db import DatabaseError, InterfaceError, connection, transaction

from routemaker import coverage

logger = logging.getLogger(__name__)

# The zooms drawn ahead and kept for good: every one the map asks for
# (`STRESS_ZOOMS.max` in the front end's mapStyle.ts, which a test holds equal).
PREDRAW_MAX_ZOOM = 14

# The byte budget for tiles drawn on request past PREDRAW_MAX_ZOOM, which the
# map does not ask for.
MAX_BYTES = 256 * 1024 * 1024

# One insert in this many runs the eviction, so its scan is not paid per tile.
EVICT_EVERY = 64


# The `created_at` of a zoomed-out tile drawn before a road edit (`rekey_after_edit`): served until
# `core.far_tiles` has drawn it again.
BEFORE_EDIT = datetime(1970, 1, 1, tzinfo=UTC)

# The `version` of a row that is no tile but a request: this one was asked for and could not be
# drawn in time, so the pre-draw takes it first (`ask_for`).
WANTED = "wanted"
# How many of those are taken at a time, the newest first.
WANTED_AT_ONCE = 50

# Tiles looked up at a time: which are missing, and which of those hold no way at all.
CHUNK = 256

# pg_try_advisory_lock's key: one pre-draw at a time, whoever asked.
LOCK_KEY = 7_311_208


def get(version: str, z: int, x: int, y: int) -> tuple[bytes, bool] | None:
    """The tile, and whether it is current (False: drawn before a road edit)."""
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT body, created_at > %s FROM stress_tile_cache "
            "WHERE version = %s AND z = %s AND x = %s AND y = %s",
            [BEFORE_EDIT, version, z, x, y],
        )
        row = cursor.fetchone()
    return None if row is None else (bytes(row[0]), row[1])


def cached(version: str, z: int, x: int, y: int) -> bool:
    """Whether the tile is in the cache, without reading its body back (the pre-draw's
    check: a z7 tile over four areas is the largest there is)."""
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT EXISTS (SELECT 1 FROM stress_tile_cache "
            "WHERE version = %s AND z = %s AND x = %s AND y = %s)",
            [version, z, x, y],
        )
        return bool(cursor.fetchone()[0])


def ask_for(z: int, x: int, y: int) -> None:
    """Have the pre-draw draw this tile next: a request for it was turned away. The zoomed-out
    ones are `core.far_tiles`' and the ones past PREDRAW_MAX_ZOOM nobody's."""
    from .far_tiles import MAX_ZOOM as FAR_MAX_ZOOM

    if not FAR_MAX_ZOOM < z <= PREDRAW_MAX_ZOOM:
        return
    with connection.cursor() as cursor:
        cursor.execute(
            "INSERT INTO stress_tile_cache (version, z, x, y, body, created_at) "
            "VALUES (%s, %s, %s, %s, ''::bytea, clock_timestamp()) ON CONFLICT DO NOTHING",
            [WANTED, z, x, y],
        )


def take_wanted() -> list[tuple[int, int, int]]:
    """The newest tiles asked for (`ask_for`), which are then no longer on the list."""
    with connection.cursor() as cursor:
        cursor.execute(
            "DELETE FROM stress_tile_cache WHERE id IN (SELECT id FROM stress_tile_cache "
            "WHERE version = %s ORDER BY created_at DESC LIMIT %s) RETURNING z, x, y",
            [WANTED, WANTED_AT_ONCE],
        )
        return cursor.fetchall()


def fresh(version: str, max_zoom: int) -> set[tuple[int, int, int]]:
    """The cached tiles up to `max_zoom` drawn since the last edit that touched them."""
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT z, x, y FROM stress_tile_cache "
            "WHERE version = %s AND z <= %s AND created_at > %s",
            [version, max_zoom, BEFORE_EDIT],
        )
        return set(cursor.fetchall())


def put(
    version: str,
    z: int,
    x: int,
    y: int,
    body: bytes,
    also_keep: tuple[str, ...] = (),
    replace: bool = False,
) -> None:
    """Keep a drawn tile; `replace`, in place of the one kept."""
    clash = "UPDATE SET body = EXCLUDED.body, created_at = EXCLUDED.created_at"
    # The body goes as a binary parameter on a server-binding cursor of Django's own
    # connection (same transaction state). Django's psycopg cursor binds on the client: it
    # spelled the body into the INSERT's text as hex, so one put of a 20 MiB tile allocated
    # 90 MiB in Python alone (tracemalloc, 2026-12-20, local), and libpq's copy of the query
    # came on top; this way about the body's own size (the test holds it).
    connection.ensure_connection()
    with psycopg.Cursor(connection.connection) as cursor:
        cursor.execute(
            "INSERT INTO stress_tile_cache (version, z, x, y, body, created_at) "
            "VALUES (%s, %s, %s, %s, %b, clock_timestamp()) "
            f"ON CONFLICT (version, z, x, y) DO {clash if replace else 'NOTHING'}",
            [version, z, x, y, body],
        )
    if z > PREDRAW_MAX_ZOOM and random.randrange(EVICT_EVERY) == 0:  # noqa: S311
        evict(version, also_keep=also_keep)


def evict(version: str, max_bytes: int = MAX_BYTES, also_keep: tuple[str, ...] = ()) -> int:
    """Delete stale rows, and the oldest on-request tiles past `max_bytes`.

    "Stale" is every version but `version` and `also_keep` (the Mass Ride tiles' tag for
    the same table, core.mass_tiles, which shares this cache), which is right only while one
    version is being served. Two races make it wrong for a moment, and both
    only cost draws, never a wrong tile (a row is only ever read back under
    its own version): a request that drew from the old table just before a
    promotion and evicts in its `put` just after it deletes the new table's
    fresh rows (a 1-in-EVICT_EVERY chance per such request); and two api
    images with different FORMAT_VERSIONs serving side by side - a rolling
    deploy - delete each other's rows until the old one is gone. The next
    pre-draw, or first requests, fill them again.
    """
    with connection.cursor() as cursor:
        cursor.execute(
            "DELETE FROM stress_tile_cache WHERE NOT version = ANY(%s)",
            [[version, WANTED, *also_keep]],
        )
        stale = cursor.rowcount
        cursor.execute(
            """
            DELETE FROM stress_tile_cache WHERE id IN (
                SELECT id FROM (
                    SELECT id, sum(octet_length(body)) OVER (ORDER BY created_at DESC, id DESC)
                        AS kept
                    FROM stress_tile_cache WHERE version = %s AND z > %s
                ) AS t WHERE t.kept > %s
            )
            """,
            [version, PREDRAW_MAX_ZOOM, max_bytes],
        )
        return stale + cursor.rowcount


def covering_tiles(
    bbox: tuple[float, float, float, float], margin: int = 1
) -> list[tuple[int, int, int]]:
    """The (z, x, y) of every tile from MIN_ZOOM to MAX_ZOOM that a box reaches, with
    `margin` tiles more on every side: a feature near a tile's edge is drawn in the
    neighbour's buffer too."""
    from .stress_tiles import MAX_ZOOM, MIN_ZOOM

    west, south, east, north = bbox
    tiles = []
    for z in range(MIN_ZOOM, MAX_ZOOM + 1):
        x0, y0 = tile_index(west, north, z)
        x1, y1 = tile_index(east, south, z)
        last = 2**z - 1
        tiles.extend(
            (z, x, y)
            for x in range(max(0, x0 - margin), min(last, x1 + margin) + 1)
            for y in range(max(0, y0 - margin), min(last, y1 + margin) + 1)
        )
    return tiles


def rekey_after_edit(
    boxes: list[tuple[float, float, float, float]],
    versions: dict[str, str],
    keep_far: str | None = None,
) -> int:
    """After a road-panel edit: delete the cached tiles that cover `boxes` (one a way) under each
    old version, and re-key every other cached tile of it to the new one, so the cache stays
    warm and only the tiles the edit can have changed are drawn again. `versions` maps an
    old tag to its new tag (the stress tiles' and the Mass Ride tiles'). Returns how many
    tiles were deleted.

    The zoomed-out tiles (z7-11) of the old tag `keep_far` are marked BEFORE_EDIT instead: over a
    city a request's 2 s cannot draw them, so deleted they stayed missing (the beta, 2026-12-24:
    every one over DC, 148 edits after the pre-draw)."""
    from .stress_tiles import QUIET_STREETS_MIN_ZOOM

    covering = list({tile for box in boxes for tile in covering_tiles(box)})
    zs = [t[0] for t in covering]
    xs = [t[1] for t in covering]
    ys = [t[2] for t in covering]
    deleted = 0
    with connection.cursor() as cursor:
        for old, new in versions.items():
            # Nothing should be under the new tag yet; whatever is would be a stale draw.
            cursor.execute("DELETE FROM stress_tile_cache WHERE version = %s", [new])
            # Marked and re-keyed in one statement: a tile drawn from before the edit and kept
            # between two would pass for current.
            cursor.execute(
                "WITH over_road AS "
                "(SELECT * FROM unnest(%s::smallint[], %s::int[], %s::int[]) AS t(z, x, y)) "
                "UPDATE stress_tile_cache SET version = %s, created_at = CASE "
                "WHEN (z, x, y) IN (SELECT * FROM over_road) THEN %s ELSE created_at END "
                "WHERE version = %s AND (z < %s OR (z, x, y) NOT IN (SELECT * FROM over_road))",
                [zs, xs, ys, new, BEFORE_EDIT, old]
                + [QUIET_STREETS_MIN_ZOOM if old == keep_far else 0],
            )
            cursor.execute("DELETE FROM stress_tile_cache WHERE version = %s", [old])
            deleted += cursor.rowcount
    return deleted


def tile_index(lon: float, lat: float, z: int) -> tuple[int, int]:
    """The (x, y) of the z tile holding a point (Web Mercator, as the map)."""
    n = 2**z
    x = int((lon + 180) / 360 * n)
    y = int((1 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2 * n)
    return min(max(x, 0), n - 1), min(max(y, 0), n - 1)


def tiles_at(z: int) -> Iterator[tuple[int, int, int]]:
    """Every tile of one zoom that the coverage boxes reach, each once, the home box's first."""
    ranges: list[tuple[int, int, int, int]] = []
    for west, south, east, north in coverage.boxes():
        x0, y0 = tile_index(west, north, z)
        x1, y1 = tile_index(east, south, z)
        for x in range(x0, x1 + 1):
            # The rows an earlier box has in this column.
            had = [(b, d) for a, b, c, d in ranges if a <= x <= c]
            for y in range(y0, y1 + 1):
                if not any(b <= y <= d for b, d in had):
                    yield z, x, y
        ranges.append((x0, y0, x1, y1))


def tiles_in_coverage(max_zoom: int) -> list[tuple[int, int, int]]:
    """Every tile from z7 (`stress_tiles.MIN_ZOOM`) to `max_zoom` that the coverage box reaches, in
    zoom order.

    Every one, not only those holding a segment's end: a long segment crosses
    tiles where it has no vertex, and a tile with nothing in it is kept empty
    and then served from the cache rather than drawn on request.
    """
    from .stress_tiles import MIN_ZOOM

    return [tile for z in range(MIN_ZOOM, max_zoom + 1) for tile in tiles_at(z)]


class Predrawn(NamedTuple):
    drawn: int
    cached: int
    # Tiles that ran past PREDRAW_TIMEOUT_MS and were skipped.
    timed_out: int = 0
    # Tiles not reached because the budget was spent.
    left: int = 0

    def summary(self) -> str:
        """For a run row: what was drawn, and what was not."""
        text = f"{self.drawn} drawn, {self.cached} already there"
        if self.timed_out:
            text += f", {self.timed_out} timed out"
        if self.left:
            text += f"; stopped at its time budget with {self.left} left"
        return text


# The pre-draw's default time budget, an hour: far past what the whole box
# takes. Its 11,068 tiles, z10-14, took 89 s with two workers (155 s with one,
# 89 s with three, 97 s with four) on a copy of the promoted build at load 4-6
# (2026-09-28); z10-13 alone took 135-216 s on a host at load 10-27 before the
# zoomed-out tiles were cut to the trails. The rebuild cuts it further to what
# its own 8 h limit leaves (config.procrastinate), and the rebuild itself takes
# about 3.5 h of those.
PREDRAW_BUDGET_S = 3600.0


class _Zoom(NamedTuple):
    """One zoom of one tile set (`core.stress_tiles` or `core.mass_tiles`), to be drawn whole."""

    module: ModuleType
    z: int
    tiles: list[tuple[int, int, int]] | None = None  # None: every one over the coverage

    def each(self) -> Iterable[tuple[int, int, int]]:
        return tiles_at(self.z) if self.tiles is None else self.tiles


def _zooms(state: tuple, max_zoom: int) -> list[_Zoom]:
    """What is drawn past `core.far_tiles`' zooms, in order: zoom by zoom, each one's Mass Ride
    tiles (only from a table with their column) after its stress tiles."""
    from pipeline.schema import MASS_WIDTH_COLUMN

    from . import far_tiles, mass_tiles, stress_tiles

    mass: dict[int, list] = {}
    if MASS_WIDTH_COLUMN in state[1]:
        for tile in mass_tiles.tiles_over_dc(min(max_zoom, mass_tiles.MAX_ZOOM)):
            mass.setdefault(tile[0], []).append(tile)
    zooms = []
    for z in range(max_zoom + 1):
        if z > far_tiles.MAX_ZOOM:
            zooms.append(_Zoom(stress_tiles, z))
        if z in mass:
            zooms.append(_Zoom(mass_tiles, z, mass[z]))
    return zooms


class _Draw:
    """One run over `zooms`, drawing what is not cached until `deadline`.

    The live table's state is read again each second. An edit re-keys the cache, so a tile kept
    meanwhile under the tag of before it is lost, never served as current, and the run goes over
    the zooms again for it. A promotion ends the run."""

    def __init__(self, state: tuple, deadline: float, zooms: list[_Zoom], **how) -> None:
        self.state, self.deadline, self.zooms = state, deadline, zooms
        # Take the tiles riders asked for first (`ask_for`).
        self.wanted: bool = how.get("wanted", False)
        # Stand aside while a route is being planned.
        self.polite: bool = how.get("polite", False)
        # The tiles that ran past their timeout: (tile set, z, x, y). Not tried again.
        self.slow: set[tuple] = how.get("slow", set())
        self.counts = [sum(1 for _ in zoom.each()) for zoom in zooms]
        self.drawn = 0
        self.stopped = False
        self.looked = 0.0
        self.lock = threading.Lock()

    def run(self, workers: int) -> Predrawn:
        from . import stress_tiles

        while True:
            before, todo = self.state, self._missing()
            if workers == 1:
                self._work(todo)
            else:
                with ThreadPoolExecutor(workers, thread_name_prefix="predraw") as pool:
                    for future in [pool.submit(self._work_apart, todo) for _ in range(workers)]:
                        future.result()
            if self.stopped or (now := stress_tiles.live_state()) == before:
                break
            self.stopped = now[0] != before[0]
            self.state = now
        have = sum(self._have(zoom) for zoom in self.zooms)
        mine = {(zoom.module, zoom.z) for zoom in self.zooms}
        slow = sum(tile[:2] in mine for tile in self.slow)
        left = max(0, sum(self.counts) - have - slow)
        return Predrawn(self.drawn, max(0, have - self.drawn), slow, left)

    def _have(self, zoom: _Zoom) -> int:
        """How many of a zoom's tiles are cached."""
        listed = "" if zoom.tiles is None else " AND (x, y) IN (SELECT * FROM unnest(%s, %s))"
        where = [[t[1] for t in zoom.tiles], [t[2] for t in zoom.tiles]] if listed else []
        with connection.cursor() as cursor:
            cursor.execute(
                f"SELECT count(*) FROM stress_tile_cache WHERE version = %s AND z = %s{listed}",
                [zoom.module.etag_for(*self.state), zoom.z, *where],
            )
            return cursor.fetchone()[0]

    def _go_on(self) -> bool:
        """Whether to go on, having looked around if it has been a second."""
        from . import ratelimit, stress_tiles

        while not self.stopped and time.monotonic() <= self.deadline:
            if time.monotonic() - self.looked < 1:
                return True
            routing = ratelimit.ROUTING_IN_FLIGHT
            if self.polite and ratelimit.deployment_free(routing) < routing.total:
                time.sleep(0.5)
                continue
            now = stress_tiles.live_state()
            self.stopped = now[0] != self.state[0]
            if not self.stopped:
                self.state = now
            self.looked = time.monotonic()
        self.stopped = True
        return False

    def _missing(self) -> Iterator[tuple]:
        """(tile set, z, x, y) of each tile to draw: those asked for, then zoom by zoom."""
        from . import stress_tiles

        for zoom, count in zip(self.zooms, self.counts, strict=True):
            if self._have(zoom) == count:
                continue
            for chunk in batched(zoom.each(), CHUNK):
                if not self._go_on():
                    return
                if self.wanted:
                    asked = take_wanted()
                    for z in {tile[0] for tile in asked}:
                        these = [tile for tile in asked if tile[0] == z]
                        yield from self._to_draw(_Zoom(stress_tiles, z), these)
                yield from self._to_draw(zoom, chunk)

    def _to_draw(self, zoom: _Zoom, tiles: Iterable[tuple[int, int, int]]) -> Iterator[tuple]:
        """Those of `tiles` (one zoom's) not cached. A stress tile no way reaches, by the test the
        draw itself makes (`stress_tiles.tile_sql`), is kept empty here: no draw of its own."""
        from . import stress_tiles

        oid, optional, _ = self.state
        tag = zoom.module.etag_for(*self.state)
        reached = "true"
        if zoom.module is stress_tiles:
            level = stress_tiles.level_for(zoom.z, optional)
            reached = (
                f"EXISTS (SELECT 1 FROM {stress_tiles._table()} AS s "
                "WHERE s.geometry && ST_Transform(ST_TileEnvelope(%(z)s, t.x, t.y, "
                f"margin => {level.buffer / level.extent!r}), 4326))"
            )
        with transaction.atomic(), connection.cursor() as cursor:
            # By the indexes: to the planner a scan of the whole table would find a way at once,
            # and for an empty tile it reads it all.
            cursor.execute(
                "SELECT set_config('statement_timeout', %s, true), set_config('jit', 'off', true), "
                "set_config('enable_seqscan', 'off', true)",
                [str(stress_tiles.PREDRAW_TIMEOUT_MS)],
            )
            cursor.execute(
                f"SELECT t.x, t.y, {reached}, to_regclass(%(table)s)::oid "
                "FROM unnest(%(xs)s::int[], %(ys)s::int[]) AS t(x, y) "
                "WHERE NOT EXISTS (SELECT 1 FROM stress_tile_cache AS c WHERE c.version = %(tag)s "
                "AND c.z = %(z)s AND c.x = t.x AND c.y = t.y)",
                {
                    "table": stress_tiles._table(),
                    "tag": tag,
                    "z": zoom.z,
                    "xs": [x for _, x, _ in tiles],
                    "ys": [y for _, _, y in tiles],
                },
            )
            missing = cursor.fetchall()
            empty = [(x, y) for x, y, ways, its_oid in missing if not ways and its_oid == oid]
            if empty:
                cursor.execute(
                    "INSERT INTO stress_tile_cache (version, z, x, y, body, created_at) "
                    "SELECT %s, %s, t.x, t.y, ''::bytea, clock_timestamp() "
                    "FROM unnest(%s::int[], %s::int[]) AS t(x, y) ON CONFLICT DO NOTHING",
                    [tag, zoom.z, [x for x, _ in empty], [y for _, y in empty]],
                )
                self.drawn += cursor.rowcount
        for x, y, ways, _ in missing:
            if ways and (zoom.module, zoom.z, x, y) not in self.slow:
                yield zoom.module, zoom.z, x, y

    def _work(self, todo: Iterator[tuple]) -> None:
        from . import stress_tiles

        while True:
            with self.lock:
                tile = next(todo, None) if self._go_on() else None
                state = self.state
            if tile is None:
                return
            module, *zxy = tile
            tag = module.etag_for(*state)
            try:
                drawn_oid, body = module.render(
                    *zxy, state[1], timeout_ms=stress_tiles.PREDRAW_TIMEOUT_MS
                )
            except stress_tiles.DrawTimedOut:
                logger.warning("%s tile %d/%d/%d timed out in the pre-draw", tag, *zxy)
                with self.lock:
                    self.slow.add(tile)
                continue
            if drawn_oid != state[0]:
                # A promotion landed mid-way: the next pre-draw is for that table.
                self.stopped = True
                return
            put(tag, *zxy, body)
            with self.lock:
                self.drawn += 1

    def _work_apart(self, todo: Iterator[tuple]) -> None:
        """`_work` in a thread, on a database connection of its own."""
        try:
            self._work(todo)
        finally:
            connection.close()


@contextmanager
def _alone(deadline: float) -> Iterator[bool]:
    """Hold the pre-draw's lock, waiting for it until `deadline`; False if it was not had."""

    def had() -> bool:
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_try_advisory_lock(%s)", [LOCK_KEY])
            return cursor.fetchone()[0]

    while not (mine := had()) and time.monotonic() < deadline:
        time.sleep(1)
    try:
        yield mine
    finally:
        if mine:
            # On a lost connection the server has freed it, and its error is the one to raise.
            with suppress(DatabaseError, InterfaceError), connection.cursor() as cursor:
                cursor.execute("SELECT pg_advisory_unlock(%s)", [LOCK_KEY])


def _evict_stale(state: tuple) -> None:
    from . import mass_tiles, stress_tiles

    evict(stress_tiles.etag_for(*state), also_keep=(mass_tiles.etag_for(*state),))


def predraw(
    max_zoom: int = PREDRAW_MAX_ZOOM,
    budget_s: float = PREDRAW_BUDGET_S,
    workers: int | None = None,
    only: list[tuple[int, int, int]] | None = None,
) -> Predrawn:
    """Draw every z7-`max_zoom` tile over the coverage box not yet cached, and
    every Mass Ride tile over the District's box (core.mass_tiles, OWNER-DECISIONS 415):
    187 more at 2026-10-03's counts (z10 4, z11 6, z12 12, z13 35, z14 130), drawn only
    from a table with the capacity column. Zoom by zoom, each over every area, so one cut
    short leaves the closest zooms missing and no area without the others.

    Stops when `budget_s` is spent, counting what it did not reach, which `resume` draws
    after it. Each draw runs under
    `stress_tiles.PREDRAW_TIMEOUT_MS`; one that runs past it is skipped and
    counted, and the pre-draw goes on.

    `workers` tiles are drawn at once (settings.STRESS_PREDRAW_WORKERS if none
    is given), each on a database connection of its own. The pre-draw runs in
    the worker or a management command, never in gunicorn, so it holds none of
    the api's draw slots (`ratelimit.TILES_IN_FLIGHT`), which stay the owner's
    arithmetic for draws on request; what it takes is a database core per draw,
    which is what the setting bounds.

    `only` draws just those stress tiles (z, x, y), and evicts nothing: the deploy's smoke
    test warms its one tile this way after a FORMAT_VERSION change.
    """
    from . import far_tiles, stress_tiles

    if workers is None:
        workers = settings.STRESS_PREDRAW_WORKERS
    state = stress_tiles.live_state()
    if state[0] is None:
        return Predrawn(0, 0)
    deadline = time.monotonic() + budget_s
    if only is not None:
        zooms = [
            _Zoom(stress_tiles, z, [t for t in only if t[0] == z]) for z in {t[0] for t in only}
        ]
        return _Draw(state, deadline, zooms).run(1)
    with _alone(deadline):
        _evict_stale(state)
        # The zoomed-out ones first, from a small copy of their ways (core.far_tiles).
        try:
            far = far_tiles.redraw(deadline)
        except far_tiles.NotDrawn as error:
            logger.warning("%s", error)
            far = Predrawn(0, 0, left=error.due)
        near = _Draw(state, deadline, _zooms(state, max_zoom), wanted=True).run(max(1, workers))
    if near.left:
        logger.warning(
            "stress tile pre-draw stopped with %d drawn and %d left (budget %ss)",
            near.drawn,
            near.left,
            budget_s,
        )
    return Predrawn(*(a + b for a, b in zip(far, near, strict=True)))


# What `resume` remembers between its slices, in the worker's own memory: the state it last
# evicted for, the one with nothing left and when that was seen, and the tiles that timed out, by
# table. Forgotten with the process, which costs one look over the tiles.
_evicted: tuple | None = None
_complete: tuple[tuple, float] | None = None
_slow: dict[int, set[tuple]] = {}
# Look again after this long even so: the cache can be emptied by hand. Our default, unmeasured.
LOOK_AGAIN_S = 3600.0


def resume(budget_s: float) -> Predrawn | None:
    """Draw for `budget_s` of what `predraw` left, one tile at a time, standing aside while a
    route is being planned. None, at the cost of one query, when all of it is there, and when
    another pre-draw is running."""
    global _evicted, _complete, _slow
    from . import stress_tiles

    state = stress_tiles.live_state()
    if state[0] is None:
        return None
    if _complete and _complete[0] == state and time.monotonic() - _complete[1] < LOOK_AGAIN_S:
        return None
    deadline = time.monotonic() + budget_s
    with _alone(0) as mine:
        if not mine:
            return None
        if _evicted != state:
            _evict_stale(state)
            _evicted = state
        _slow = {state[0]: _slow.get(state[0], set())}
        draw = _Draw(
            state,
            deadline,
            _zooms(state, PREDRAW_MAX_ZOOM),
            wanted=True,
            polite=True,
            slow=_slow[state[0]],
        )
        result = draw.run(1)
        if not result.left and not draw.stopped:
            _complete = draw.state, time.monotonic()
        return result
