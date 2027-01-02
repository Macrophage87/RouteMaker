"""The zoomed-out stress tiles (z7-11) drawn in the background, from a small copy of their ways.

The live table is read once, a piece at a time, into a temporary table of only the ways and columns
these tiles draw, and every tile is drawn from that with the same query (`stress_tiles.tile_sql`).
Why: docs/OPERATIONS.md, "The zoomed-out tiles".

`redraw` draws the tiles missing from the cache and the ones an edit left behind
(`tile_cache.rekey_after_edit`): first in every pre-draw, and once an hour in the worker
(`config.procrastinate.redraw_far_tiles`), which reads nothing when none is due.
"""

from __future__ import annotations

import logging
import re
import time
from contextlib import suppress

from django.db import (
    DatabaseError,
    InterfaceError,
    OperationalError,
    ProgrammingError,
    connection,
    transaction,
)

from . import stress_tiles, tile_cache

logger = logging.getLogger(__name__)

MAX_ZOOM = stress_tiles.QUIET_STREETS_MIN_ZOOM - 1
TABLE = "pg_temp.far_way"
# The live table's pages read in one transaction (32 MB), so a swap waiting for its lock gets it
# within a try even on a slow disk. Our default, unmeasured on the beta.
PAGES = 4_096
# An edit while the ways are read or drawn means starting again, once there has been none for
# QUIET_S: this often, then the next hour. Our defaults, unmeasured.
TRIES = 3
QUIET_S = 60
# A tile's own limit. Its ways are in the copy, so no swap waits behind it: longer than the
# pre-draw's 30 s, which z7 over New York ran past (the beta, 2027-01-02). One given up on is due
# again every hour, the whole live table read for it each time. Our default, unmeasured.
DRAW_TIMEOUT_MS = 180_000
# pg_try_advisory_lock's key: one redraw at a time, whoever asked.
LOCK_KEY = 7_311_207

State = tuple[int | None, frozenset[str], int]
Tile = tuple[int, int, int]


class Changed(Exception):
    """The live table was edited or replaced under the redraw."""


class NotDrawn(Exception):
    """The redraw could not run; `due` tiles are missing or older than an edit."""

    def __init__(self, why: str, due: int) -> None:
        super().__init__(f"{due} zoomed-out stress tiles not drawn: {why}")
        self.due = due


def _levels() -> list[stress_tiles.Level]:
    return [level for level in stress_tiles.LEVELS if level.min_zoom <= MAX_ZOOM]


def copy_ways(state: State) -> None:
    """Fill TABLE with every way a z7-11 tile of the live table can draw."""
    _oid, optional, _generation = state
    started = time.monotonic()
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
    logger.info("zoomed-out ways read: %d pages in %.0f s", pages, time.monotonic() - started)


def redraw(deadline: float) -> tile_cache.Predrawn:
    """Draw every z7-11 tile over the coverage that is missing or older than an edit, until
    `deadline` (time.monotonic). Raises NotDrawn when none could be."""
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_try_advisory_lock(%s)", [LOCK_KEY])
        if not cursor.fetchone()[0]:
            _cached, due = _due(stress_tiles.live_state(), set())
            if due:
                raise NotDrawn("another redraw is running", len(due))
            return tile_cache.Predrawn(0, 0)
    try:
        return _redraw(deadline)
    finally:
        # On a lost connection the server has freed both, and its error is the one to raise.
        with suppress(DatabaseError, InterfaceError), connection.cursor() as cursor:
            cursor.execute("SELECT pg_advisory_unlock(%s)", [LOCK_KEY])
            cursor.execute(f"DROP TABLE IF EXISTS {TABLE}")


def _due(state: State, slow: set[Tile]) -> tuple[int, list[Tile]]:
    """How many tiles are current, and the ones to draw (not the `slow`)."""
    if state[0] is None:
        return 0, []
    fresh = tile_cache.fresh(stress_tiles.etag_for(*state), MAX_ZOOM)
    tiles = tile_cache.tiles_in_coverage(MAX_ZOOM)
    due = [tile for tile in tiles if tile not in fresh]
    return len(tiles) - len(due), [tile for tile in due if tile not in slow]


def _redraw(deadline: float) -> tile_cache.Predrawn:
    drawn, slow = 0, set()
    cached, due = _due(stress_tiles.live_state(), slow)
    for attempt in range(TRIES):
        if attempt:
            _wait_for_quiet(deadline)
        state = stress_tiles.live_state()
        _, due = _due(state, slow)
        if not due or time.monotonic() > deadline:
            break
        try:
            copy_ways(state)
            while due and time.monotonic() <= deadline:
                if _draw(due[0], state):
                    drawn += 1
                else:
                    slow.add(due[0])
                due.pop(0)
        except Changed:
            continue
        except OperationalError as error:
            raise NotDrawn(f"their ways were not read ({error})", len(due)) from error
        except ProgrammingError:
            # A table put in its place without a column it had.
            if stress_tiles.live_state() == state:
                raise
            continue
        break
    return tile_cache.Predrawn(drawn, cached, len(slow), len(due))


def _draw(tile: Tile, state: State) -> bool:
    """Draw and keep one tile; False when it timed out."""
    version = stress_tiles.etag_for(*state)
    try:
        _oid, body = stress_tiles.render(*tile, state[1], timeout_ms=DRAW_TIMEOUT_MS, table=TABLE)
    except stress_tiles.DrawTimedOut:
        logger.warning("%s tile %d/%d/%d timed out in the redraw", version, *tile)
        return False
    if stress_tiles.live_state() != state:
        raise Changed
    tile_cache.put(version, *tile, body, replace=True)
    return True


def _wait_for_quiet(deadline: float) -> None:
    """Until the live table has gone QUIET_S without an edit, or `deadline`."""
    before = None
    while (state := stress_tiles.live_state()) != before and time.monotonic() < deadline:
        before = state
        time.sleep(QUIET_S)
