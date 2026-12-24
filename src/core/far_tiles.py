"""The zoomed-out stress tiles (z7-11) drawn in the background, from a small copy of their ways.

A z7-10 tile draws a few percent of the ways it covers, and finding them in the live table reads
most of its pages: over DC on the beta (four areas, a 1 GiB database) that took over 20 s a tile, so
the pre-draw skipped 14 of them (2026-12-23). Here the live table is read once, a piece at a time,
into a temporary table of only the ways and columns these tiles draw, and every tile is drawn
from that with the same query (`stress_tiles.tile_sql`).

`redraw` draws the tiles missing from the cache and the ones an edit left behind
(`tile_cache.rekey_after_edit`): first in every pre-draw, and once an hour in the worker
(`config.procrastinate.redraw_far_tiles`), which reads nothing when none is due.
"""

from __future__ import annotations

import re
import time

from django.db import OperationalError, connection, transaction

from . import stress_tiles, tile_cache

MAX_ZOOM = stress_tiles.QUIET_STREETS_MIN_ZOOM - 1
TABLE = "pg_temp.far_way"
# The live table's pages read in one transaction (128 MB), each under PREDRAW_TIMEOUT_MS, so a swap
# waiting for its lock gets it within its tries. Our default, unmeasured on the beta.
PAGES = 16_384
# An edit while the ways are read or drawn means starting again: this often, then the next hour.
TRIES = 3
# pg_try_advisory_lock's key: one redraw at a time, whoever asked.
LOCK_KEY = 7_311_207

State = tuple[int | None, frozenset[str], int]


class Changed(Exception):
    """The live table was edited or replaced under the redraw."""


def _levels() -> list[stress_tiles.Level]:
    return [level for level in stress_tiles.LEVELS if level.min_zoom <= MAX_ZOOM]


def copy_ways(state: State) -> None:
    """Fill TABLE with every way a z7-11 tile of the live table can draw."""
    _oid, optional, _generation = state
    wheres = [stress_tiles.drawn_where(level, optional) for level in _levels()]
    queries = " ".join(stress_tiles.tile_sql(level, optional, clip=True) for level in _levels())
    words = sorted(set(re.findall(r"[a-z_0-9]+", queries)))
    live = stress_tiles._table()
    with connection.cursor() as cursor:
        # The live table's columns the queries name.
        cursor.execute(
            "SELECT string_agg(quote_ident(attname), ', ' ORDER BY attnum) FROM pg_attribute "
            "WHERE attrelid = %s::regclass AND attnum > 0 AND NOT attisdropped "
            "AND attname = ANY(%s)",
            [live, words],
        )
        columns = cursor.fetchone()[0]
        cursor.execute(f"DROP TABLE IF EXISTS {TABLE}")
        cursor.execute(f"CREATE TEMP TABLE far_way AS SELECT {columns} FROM {live} WHERE false")
        cursor.execute(
            "SELECT pg_relation_size(%s::regclass) / current_setting('block_size')::int", [live]
        )
        pages = cursor.fetchone()[0]
    for first in range(0, pages, PAGES):
        with transaction.atomic(), connection.cursor() as cursor:
            cursor.execute(
                "SELECT set_config('statement_timeout', %s, true), set_config('jit', 'off', true)",
                [str(stress_tiles.PREDRAW_TIMEOUT_MS)],
            )
            cursor.execute(
                f"INSERT INTO {TABLE} SELECT {columns} FROM {live} AS s "
                f"WHERE s.ctid >= '({first},0)'::tid AND s.ctid < '({first + PAGES},0)'::tid "
                f"AND (({') OR ('.join(wheres)}))"
            )
        if stress_tiles.live_state() != state:
            raise Changed
    with connection.cursor() as cursor:
        cursor.execute(f"CREATE INDEX ON {TABLE} USING gist (geometry)")
        cursor.execute(f"ANALYZE {TABLE}")


def redraw(deadline: float) -> tile_cache.Predrawn:
    """Draw every z7-11 tile over the coverage that is missing or older than an edit, until
    `deadline` (time.monotonic)."""
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_try_advisory_lock(%s)", [LOCK_KEY])
        if not cursor.fetchone()[0]:
            return tile_cache.Predrawn(0, 0)
    try:
        return _redraw(deadline)
    finally:
        with connection.cursor() as cursor:
            cursor.execute(f"DROP TABLE IF EXISTS {TABLE}")
            cursor.execute("SELECT pg_advisory_unlock(%s)", [LOCK_KEY])


def _redraw(deadline: float) -> tile_cache.Predrawn:
    tiles = tile_cache.tiles_in_coverage(MAX_ZOOM)
    drawn, cached, slow = 0, None, set()
    due: list[tuple[int, int, int]] = []
    for _ in range(TRIES):
        state = stress_tiles.live_state()
        if state[0] is None:
            return tile_cache.Predrawn(0, 0)
        version = stress_tiles.etag_for(*state)
        fresh = tile_cache.fresh(version, MAX_ZOOM)
        due = [tile for tile in tiles if tile not in fresh and tile not in slow]
        if cached is None:
            cached = len(tiles) - len(due)
        if not due or time.monotonic() > deadline:
            break
        try:
            copy_ways(state)
            while due and time.monotonic() <= deadline:
                z, x, y = due[0]
                try:
                    _oid, body = stress_tiles.render(
                        z,
                        x,
                        y,
                        state[1],
                        timeout_ms=stress_tiles.PREDRAW_TIMEOUT_MS,
                        table=TABLE,
                    )
                except stress_tiles.DrawTimedOut:
                    tile_cache.logger.warning(
                        "%s tile %d/%d/%d timed out in the pre-draw", version, z, x, y
                    )
                    slow.add((z, x, y))
                else:
                    if stress_tiles.live_state() != state:
                        raise Changed
                    tile_cache.put(version, z, x, y, body, replace=True)
                    drawn += 1
                due.pop(0)
        except Changed:
            continue
        except OperationalError:
            # Left for the next hour: the pre-draw goes on to the street-level tiles.
            tile_cache.logger.warning("the zoomed-out tiles' ways were not read", exc_info=True)
        break
    return tile_cache.Predrawn(drawn, cached or 0, len(slow), len(due))
