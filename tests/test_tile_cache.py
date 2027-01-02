"""The stress tile cache, the draw slots and the draw timeout (revision round 2).

The ops review of round 1 measured one address, inside its tile budget,
holding every gunicorn worker with cold draws: routes took 10-13 s and /healthz
9.7 s for 50 s. What stops that now is here: a tile drawn once is served from
`stress_tile_cache` without a draw, every tile the map asks for (z10-14) is
drawn ahead after a promotion, a draw takes one of a few slots or is refused at
once, and a draw is cut off well before the swap's lock timeout.

The pre-draw covers the whole coverage box, 11,068 tiles; here the box is
shrunk to one tile at each zoom around CENTRE (`one_tile_box`), so a pre-draw
draws five.
"""

from __future__ import annotations

import time
from types import SimpleNamespace

import pytest
from django.db import connection
from django.test import override_settings
from mvt import decode
from test_route_api import hold_slots, our_advisory_locks
from test_stress_tiles import CENTRE, CLASSES, insert, tile_of, url

from core import ratelimit, stress_tiles, tile_cache
from pipeline import swap

db = pytest.mark.django_db(transaction=True)

TILE = tile_of(*CENTRE, 14)


@pytest.fixture
def live(segment_schemas):
    live, _staging = segment_schemas
    insert(live, CLASSES)
    return live


# A coverage box inside one z16 tile around CENTRE: one tile at each zoom.
ONE_TILE_BOX = (CENTRE[0] - 0.0005, CENTRE[1] - 0.0005, CENTRE[0] + 0.0005, CENTRE[1] + 0.0005)
PREDRAWN_ZOOMS = [7, 8, 9, 10, 11, 12, 13, 14]


@pytest.fixture(autouse=True)
def one_tile_box():
    with override_settings(COVERAGE_BBOX=ONE_TILE_BOX):
        yield


@pytest.fixture(autouse=True)
def no_mass_tiles(monkeypatch):
    """The stress tiles' pre-draw alone: the Mass Ride tiles it also draws over the District
    (core.mass_tiles) are tests/test_mass_tiles.py's."""
    from core import mass_tiles

    monkeypatch.setattr(mass_tiles, "tiles_over_dc", lambda max_zoom=14: [])


@pytest.fixture
def street_level_only(monkeypatch):
    """The pre-draw's z12-14 tiles alone: core.far_tiles draws the others (test_far_tiles.py)."""
    from core import far_tiles

    monkeypatch.setattr(far_tiles, "redraw", lambda deadline: tile_cache.Predrawn(0, 0))


def rows(version: str | None = None) -> int:
    with connection.cursor() as cursor:
        if version is None:
            cursor.execute("SELECT count(*) FROM stress_tile_cache")
        else:
            cursor.execute("SELECT count(*) FROM stress_tile_cache WHERE version = %s", [version])
        return cursor.fetchone()[0]


def version() -> str:
    return stress_tiles.etag_for(*stress_tiles.live_table())


def deployment_slots():
    limit = ratelimit.TILES_IN_FLIGHT
    return [(ratelimit._LOCK_CLASS_TOTAL + limit.scope_id, s) for s in range(limit.total)]


def client_slots(address: str):
    limit = ratelimit.TILES_IN_FLIGHT
    key = ratelimit._client_lock_id(ratelimit.client_key(address))
    return [
        (ratelimit._LOCK_CLASS_CLIENT + limit.scope_id * 64 + slot, key)
        for slot in range(limit.per_client)
    ]


@db
class TestCache:
    def test_a_drawn_tile_is_served_again_without_a_draw(self, client, live, monkeypatch) -> None:
        first = client.get(url(*TILE))
        assert first.status_code == 200 and first.content
        assert rows(version()) == 1

        def no_draw(*args, **kwargs):
            raise AssertionError("a cached tile was drawn again")

        monkeypatch.setattr(stress_tiles, "render", no_draw)
        again = client.get(url(*TILE))
        assert again.status_code == 200
        assert decode(again.content) == decode(first.content)
        assert again["ETag"] == first["ETag"]
        assert "public" in again["Cache-Control"]

    def test_a_hit_takes_no_draw_slot(self, client, live) -> None:
        client.get(url(*TILE))
        other = hold_slots(deployment_slots())
        try:
            again = client.get(url(*TILE))
        finally:
            other.close()
        assert again.status_code == 200

    def test_a_new_table_is_not_served_the_old_tables_tiles(self, client, live) -> None:
        from pipeline.schema import create_segment_schema, drop_segment_schema

        before = client.get(url(*TILE))
        drop_segment_schema(live)
        create_segment_schema(live)
        after = client.get(url(*TILE))
        assert after.status_code == 200
        assert after.content == b"" and before.content != b""

    def test_a_large_tile_is_stored_without_spelling_it_into_the_query(self) -> None:
        # The beta's first pre-draw after the four-area map was OOM-killed in the worker's 512M
        # (2026-12-19). Django's client-side binding wrote a put's body into the INSERT as hex:
        # 90 MiB of Python allocations for a 20 MiB tile. Bound as binary, about the body's size.
        import tracemalloc

        body = bytes(range(256)) * (4 * 1024 * 4)  # 4 MiB
        tracemalloc.start()
        try:
            tile_cache.put("v", 7, 1, 2, body)
            _, peak = tracemalloc.get_traced_memory()
        finally:
            tracemalloc.stop()
        assert tile_cache.get("v", 7, 1, 2) == (body, True)
        assert peak < 2 * len(body), f"{peak / 2**20:.1f} MiB for a 4 MiB tile"
        # A second put of the same tile changes nothing (ON CONFLICT DO NOTHING).
        tile_cache.put("v", 7, 1, 2, b"other")
        assert tile_cache.get("v", 7, 1, 2) == (body, True)

    def test_cached_answers_without_the_body(self) -> None:
        tile_cache.put("v", 9, 3, 4, b"tile")
        assert tile_cache.cached("v", 9, 3, 4)
        assert not tile_cache.cached("v", 9, 3, 5) and not tile_cache.cached("w", 9, 3, 4)

    def test_the_eviction_drops_stale_rows_and_the_oldest_past_the_budget(
        self, monkeypatch
    ) -> None:
        # `put` evicts 1 in EVICT_EVERY at random: here the only eviction is the one asked for
        # (a random one inside the puts, under the default budget, failed about 1 run in 13).
        monkeypatch.setattr(tile_cache, "random", SimpleNamespace(randrange=lambda n: 1))
        for n in range(4):
            tile_cache.put("new", 15, n, 0, b"x" * 100)
            time.sleep(0.01)
        # The deepest pre-drawn zoom is kept whatever its size, even newest.
        tile_cache.put("new", tile_cache.PREDRAW_MAX_ZOOM, 0, 0, b"x" * 1000)
        tile_cache.put("old", 15, 9, 9, b"x")
        # Exactly the two newest z15 tiles fit.
        dropped = tile_cache.evict("new", max_bytes=200)
        assert dropped == 3  # the stale row, and the two oldest z15 tiles
        with connection.cursor() as cursor:
            cursor.execute("SELECT version, z, x FROM stress_tile_cache ORDER BY z, x")
            kept = cursor.fetchall()
        assert kept == [
            ("new", tile_cache.PREDRAW_MAX_ZOOM, 0),
            ("new", 15, 2),
            ("new", 15, 3),
        ]

    def test_predraw_draws_z7_to_14_once(self, live) -> None:
        result = tile_cache.predraw()
        assert result == (8, 0, 0, 0)  # one tile at each zoom in the box
        with connection.cursor() as cursor:
            cursor.execute("SELECT z FROM stress_tile_cache ORDER BY z")
            assert [z for (z,) in cursor.fetchall()] == PREDRAWN_ZOOMS
        assert tile_cache.predraw() == (0, 8, 0, 0)

    def test_the_predraw_reaches_every_zoom_the_map_asks_for(self) -> None:
        """The map asks for nothing past z14 (mapStyle.ts's source maxzoom,
        which test_stress_tiles holds equal to this), and z13-14 - street
        level, where it felt slow (OWNER-DECISIONS 63) - are drawn ahead."""
        assert tile_cache.PREDRAW_MAX_ZOOM == 14
        assert tile_cache.PREDRAW_MAX_ZOOM >= stress_tiles.FULL.min_zoom

    def test_every_tile_of_the_box_is_listed_not_only_those_holding_a_segment_end(self) -> None:
        """A long segment crosses tiles it has no vertex in; each of them is
        drawn ahead too, and one with nothing in it is drawn empty in a moment."""
        with override_settings(COVERAGE_BBOX=(-78.0, 38.2, -76.02, 39.72)):
            tiles = tile_cache.tiles_in_coverage(14)
        by_zoom = {z: sum(1 for t in tiles if t[0] == z) for z in PREDRAWN_ZOOMS}
        assert by_zoom == {7: 2, 8: 4, 9: 12, 10: 42, 11: 144, 12: 576, 13: 2116, 14: 8190}
        assert len(set(tiles)) == len(tiles) == 11086
        assert [t[0] for t in tiles] == sorted(t[0] for t in tiles), "zoom by zoom"
        west, south, east, north = -78.0, 38.2, -76.02, 39.72
        for z, x, y in tiles:
            t_west, t_south, t_east, t_north = stress_tiles.tile_bounds(z, x, y)
            assert t_east >= west and t_west <= east and t_north >= south and t_south <= north

    def test_an_empty_tile_is_kept_so_its_request_is_not_a_draw(self, segment_schemas) -> None:
        assert tile_cache.predraw() == (8, 0, 0, 0)
        with connection.cursor() as cursor:
            cursor.execute("SELECT count(*) FROM stress_tile_cache WHERE octet_length(body) = 0")
            assert cursor.fetchone()[0] == 8

    @pytest.mark.parametrize("workers", [2, 3])
    def test_several_workers_draw_the_same_tiles_each_on_its_own_connection(
        self, live, monkeypatch, workers
    ) -> None:
        import threading

        real = stress_tiles.render
        threads = set()

        def spy(*args, **kwargs):
            threads.add(threading.current_thread().name)
            return real(*args, **kwargs)

        monkeypatch.setattr(stress_tiles, "render", spy)
        assert tile_cache.predraw(workers=workers) == (8, 0, 0, 0)
        with connection.cursor() as cursor:
            cursor.execute("SELECT z FROM stress_tile_cache ORDER BY z")
            assert [z for (z,) in cursor.fetchall()] == PREDRAWN_ZOOMS
        # The zoomed-out tiles come first, one at a time (core.far_tiles).
        threads.discard(threading.current_thread().name)
        assert len(threads) > 1 and all(name.startswith("predraw") for name in threads)

    def test_the_workers_are_the_setting(self, live, monkeypatch) -> None:
        import threading

        from django.conf import settings

        assert settings.STRESS_PREDRAW_WORKERS == 2
        seen = set()
        real = stress_tiles.render

        def spy(*args, **kwargs):
            seen.add(threading.current_thread().name)
            return real(*args, **kwargs)

        monkeypatch.setattr(stress_tiles, "render", spy)
        with override_settings(STRESS_PREDRAW_WORKERS=1):
            tile_cache.predraw()
        assert seen == {threading.current_thread().name}, "one worker draws on the caller's thread"

    def test_each_worker_closes_its_own_connection(self, live) -> None:
        """A worker thread's connection is its own; left open, every pre-draw
        would leave its workers' backends behind in the worker process."""

        def backends() -> int:
            with connection.cursor() as cursor:
                cursor.execute(
                    "SELECT count(*) FROM pg_stat_activity WHERE datname = current_database() "
                    "AND pid <> pg_backend_pid()"
                )
                return cursor.fetchone()[0]

        before = backends()
        assert tile_cache.predraw(workers=3).drawn == 8
        for _ in range(50):
            if backends() <= before:
                break
            time.sleep(0.1)
        assert backends() <= before

    def test_the_budget_is_an_hour(self) -> None:
        """40 times the 89 s the whole box took with two workers, and inside
        what the rebuild's eight hours leave after its three and a half."""
        assert tile_cache.PREDRAW_BUDGET_S == 3600

    def test_the_predraw_takes_none_of_the_apis_draw_slots(self, live) -> None:
        """It runs in the worker, not gunicorn: every request-time draw slot
        held, it still draws, and holds none of them itself."""
        other = hold_slots(deployment_slots())
        try:
            assert tile_cache.predraw(workers=2).drawn == 8
        finally:
            other.close()

    def test_predraw_draws_nothing_before_any_build(self, segment_schemas) -> None:
        from pipeline.schema import drop_segment_schema

        drop_segment_schema(segment_schemas[0])
        assert tile_cache.predraw() == (0, 0, 0, 0)

    def test_the_predraw_goes_zoom_by_zoom_over_every_area(self, live, monkeypatch) -> None:
        """Area by area, the beta's first hour over the map to Maine left whole states with no
        tile at z12 (2027-01-02)."""
        far_off = (-81.8, 26.3, -81.7, 26.4)
        with override_settings(COVERAGE_AREAS={"southwest-florida": far_off}):
            todo = tile_cache._Draw(
                stress_tiles.live_state(),
                time.monotonic() + 60,
                tile_cache._zooms(stress_tiles.live_state(), 14),
            )
            monkeypatch.setattr(todo, "_to_draw", lambda zoom, tiles: iter(tiles))
            listed = list(todo._missing())
        assert [z for z, _, _ in listed] == sorted(z for z, _, _ in listed)
        assert len({x for z, x, _ in listed if z == 12}) > 1, "both areas"

    def test_a_tile_no_way_reaches_is_kept_empty_without_a_draw(self, live, monkeypatch) -> None:
        empty = (14, TILE[1] + 5, TILE[2])
        drawn, real = [], stress_tiles.render

        def spy(*args, **kwargs):
            drawn.append(args[:3])
            return real(*args, **kwargs)

        monkeypatch.setattr(stress_tiles, "render", spy)
        assert tile_cache.predraw(only=[TILE, empty]).drawn == 2
        assert drawn == [TILE]
        assert tile_cache.get(version(), *empty) == (b"", True)
        assert real(*empty, stress_tiles.live_state()[1])[1] == b""

    def test_predraw_clears_what_an_earlier_table_left(self, live) -> None:
        tile_cache.put('W/"stress-1-v1"', 10, 0, 0, b"old")
        tile_cache.predraw()
        assert rows('W/"stress-1-v1"') == 0

    def test_the_predraw_command_says_what_it_did(self, live) -> None:
        from io import StringIO

        from django.core.management import call_command

        out = StringIO()
        call_command("predraw_stress_tiles", stdout=out)
        assert "8 drawn" in out.getvalue()

    def test_the_predraw_command_draws_just_the_tiles_named(self, live, monkeypatch) -> None:
        """v0.46.0's deploy rolled back: its new tile format left the smoke test's z12 tile
        cold, and a cold draw ran past the api's timeout (503). `--tile` draws that one under
        the pre-draw's timeout, keeps the other rows, and fails unless it was drawn."""
        from io import StringIO

        from django.core.management import CommandError, call_command

        z, x, y = tile_of(*CENTRE, 12)
        tile_cache.put('W/"stress-1-v1"', 10, 0, 0, b"old")
        out = StringIO()
        call_command("predraw_stress_tiles", "--tile", f"{z}/{x}/{y}", stdout=out)
        assert "1 drawn" in out.getvalue()
        assert tile_cache.cached(version(), z, x, y) and rows(version()) == 1
        assert rows('W/"stress-1-v1"') == 1
        call_command("predraw_stress_tiles", "--tile", f"{z}/{x}/{y}", stdout=out)
        assert "1 already there" in out.getvalue()

        def times_out(*args, **kwargs):
            assert kwargs["timeout_ms"] == stress_tiles.PREDRAW_TIMEOUT_MS
            raise stress_tiles.DrawTimedOut("probe")

        monkeypatch.setattr(stress_tiles, "render", times_out)
        with connection.cursor() as cursor:
            cursor.execute("DELETE FROM stress_tile_cache")
        with pytest.raises(CommandError, match="not every tile"):
            call_command("predraw_stress_tiles", "--tile", f"{z}/{x}/{y}", stdout=out)
        with pytest.raises(CommandError, match="Z/X/Y"):
            call_command("predraw_stress_tiles", "--tile", "12/1171", stdout=out)

    def test_the_cache_is_left_out_of_the_nightly_dump(self) -> None:
        from config.procrastinate import BACKUP_EXCLUDED_TABLES
        from core.models import StressTileCache

        assert StressTileCache._meta.db_table in BACKUP_EXCLUDED_TABLES


@db
class TestDrawSlots:
    def test_a_draw_with_the_pool_full_is_refused_at_once(self, client, live, monkeypatch) -> None:
        # "At once" as an outcome, not a stopwatch (tests-7): the slots are tried without
        # waiting (pg_try_advisory_lock), and nothing is drawn.
        drawn = []
        monkeypatch.setattr(stress_tiles, "render", lambda *a, **k: drawn.append(a))
        other = hold_slots(deployment_slots())
        try:
            refused = client.get(url(*TILE), HTTP_X_FORWARDED_FOR="198.51.100.70")
        finally:
            other.close()
        assert refused.status_code == 503
        assert refused["Retry-After"] == "1"
        assert "no-store" in refused["Cache-Control"]
        assert drawn == []
        assert rows(version()) == 0
        assert our_advisory_locks() == 0

    def test_a_client_with_its_slots_taken_is_429_and_others_are_drawn(self, client, live) -> None:
        other = hold_slots(client_slots("198.51.100.71"))
        try:
            refused = client.get(url(*TILE), HTTP_X_FORWARDED_FOR="198.51.100.71")
            drawn = client.get(url(*TILE), HTTP_X_FORWARDED_FOR="198.51.100.72")
        finally:
            other.close()
        assert refused.status_code == 429
        assert refused["Retry-After"] == "1"
        assert "no-store" in refused["Cache-Control"]
        assert drawn.status_code == 200
        assert our_advisory_locks() == 0, "the slot is given back after the draw"

    def test_routing_geocoding_and_tile_draws_leave_a_worker_free_within_a_second(
        self,
    ) -> None:
        """The owner's answer of 2026-09-28, "Free within ~1 s (Recommended)":
        routes, lookups and draws together leave a worker, and the one geocoding
        request allowed to wait (at most a second) is all that may take it."""
        from django.conf import settings

        from config.settings import routing_concurrency, tile_concurrency

        lookups = settings.GEOCODE_CONCURRENCY
        waiters = ratelimit.GEOCODE_IN_FLIGHT.max_waiters
        assert ratelimit.GEOCODE_IN_FLIGHT.wait_s <= 1.0
        for workers in range(1, 17):
            tiles, routes = tile_concurrency(str(workers)), routing_concurrency(str(workers))
            assert tiles >= 1
            if workers >= 5:
                assert routes + lookups + tiles <= workers - 1, workers
                assert routes + lookups + tiles + waiters <= workers, workers
        assert (routing_concurrency(None), lookups, waiters, tile_concurrency(None)) == (
            3,
            2,
            1,
            1,
        ), "compose's seven workers: 3 routes, 2 lookups, 1 waiter, 1 draw"

    def test_a_tile_draw_is_not_refused_while_routing_is_full(self, client, live) -> None:
        """The tiles' slots are their own: a full routing pool does not refuse a
        draw (review cm2)."""
        limit = ratelimit.ROUTING_IN_FLIGHT
        routing = hold_slots(
            [(ratelimit._LOCK_CLASS_TOTAL + limit.scope_id, s) for s in range(limit.total)]
        )
        try:
            drawn = client.get(url(*TILE), HTTP_X_FORWARDED_FOR="198.51.100.90")
        finally:
            routing.close()
        assert drawn.status_code == 200

    @override_settings(TILE_CONCURRENCY=1)
    def test_the_pool_size_is_the_setting(self, client, live) -> None:
        other = hold_slots([(ratelimit._LOCK_CLASS_TOTAL + ratelimit.TILES_IN_FLIGHT.scope_id, 0)])
        try:
            refused = client.get(url(*TILE))
        finally:
            other.close()
        assert refused.status_code == 503


@db
class TestDrawTimeout:
    def test_a_draw_past_its_timeout_is_cut_off_and_asked_again(
        self, client, live, monkeypatch
    ) -> None:
        slow = "SELECT pg_sleep(5), NULL::oid, NULL::bytea"
        monkeypatch.setattr(stress_tiles, "tile_sql", lambda *a, **k: slow)
        monkeypatch.setattr(stress_tiles, "DRAW_TIMEOUT_MS", 200)
        started = time.monotonic()
        response = client.get(url(*TILE))
        assert time.monotonic() - started < 3
        assert response.status_code == 503
        assert response["Retry-After"] == "1"
        assert "no-store" in response["Cache-Control"]
        assert rows(version()) == 0
        assert our_advisory_locks() == 0

    def test_the_draw_timeout_is_inside_the_swaps_lock_timeout(self) -> None:
        from pipeline.swap import DEFAULT_LOCK_TIMEOUT_MS

        assert stress_tiles.DRAW_TIMEOUT_MS <= DEFAULT_LOCK_TIMEOUT_MS * 2 // 3

    def test_the_timeout_is_the_draws_own_and_does_not_outlive_it(self, live) -> None:
        stress_tiles.render(*TILE, timeout_ms=1234)
        with connection.cursor() as cursor:
            cursor.execute("SHOW statement_timeout")
            assert cursor.fetchone()[0] in {"0", "0ms"}


@db
def test_a_failed_predraw_is_reported_and_does_not_fail_the_rebuild(monkeypatch) -> None:
    from config import procrastinate

    def broken(**kwargs):
        raise RuntimeError("no")

    monkeypatch.setattr(tile_cache, "predraw", broken)
    note = procrastinate._predraw_stress_tiles()
    assert "predraw_stress_tiles" in note


@db
class TestPredrawProbes:
    """Review cm2's probes of the pre-draw, each against a surviving mutant."""

    def test_the_predraw_uses_its_own_longer_timeout(self, live, monkeypatch) -> None:
        seen = []
        real = stress_tiles.render

        def spy(*args, **kwargs):
            seen.append(kwargs.get("timeout_ms"))
            return real(*args, **kwargs)

        monkeypatch.setattr(stress_tiles, "render", spy)
        tile_cache.predraw()
        assert seen and all(t is not None and t >= 3 * stress_tiles.DRAW_TIMEOUT_MS for t in seen)
        assert stress_tiles.PREDRAW_TIMEOUT_MS >= 3 * stress_tiles.DRAW_TIMEOUT_MS

    def test_a_predrawn_tile_ends_inside_a_swaps_tries(self) -> None:
        tries = swap.DEFAULT_ATTEMPTS
        waits_s = swap.DEFAULT_BACKOFF_S * sum(range(1, tries))
        assert (
            stress_tiles.PREDRAW_TIMEOUT_MS < tries * swap.DEFAULT_LOCK_TIMEOUT_MS + waits_s * 1000
        )

    def test_a_timed_out_tile_is_counted_and_the_rest_are_drawn(self, live, monkeypatch) -> None:
        real = stress_tiles.render
        calls = []

        def first_times_out(*args, **kwargs):
            calls.append(args)
            if len(calls) == 1:
                raise stress_tiles.DrawTimedOut("probe")
            return real(*args, **kwargs)

        monkeypatch.setattr(stress_tiles, "render", first_times_out)
        result = tile_cache.predraw(workers=1)
        assert (result.drawn, result.timed_out, result.left) == (7, 1, 0)
        assert "1 timed out" in result.summary()

    def test_a_promotion_mid_predraw_stores_nothing_under_the_old_version(
        self, live, monkeypatch, street_level_only
    ) -> None:
        oid, _ = stress_tiles.live_table()
        monkeypatch.setattr(stress_tiles, "render", lambda *a, **k: (oid + 1, b"new-table"))
        result = tile_cache.predraw()
        assert result.drawn == 0 and result.left == 3
        assert rows() == 0

    @pytest.mark.parametrize("workers", [2, 3])
    def test_every_worker_stops_at_a_promotion(
        self, live, monkeypatch, street_level_only, workers
    ) -> None:
        """Round-1 mutants P04 and P08: after a promotion one worker stopped and
        the others drew the rest of the box for a table no longer served."""
        import threading

        oid, _ = stress_tiles.live_table()
        calls = []
        lock = threading.Lock()
        # Each worker holds a tile when the promotion shows: none returns until all have one
        # (a barrier, not a sleep; tests-7). A worker that drew a second tile breaks it.
        holding = threading.Barrier(workers, timeout=10)

        def promoted(*args, **kwargs):
            with lock:
                calls.append(args)
            holding.wait()
            return oid + 1, b"new-table"

        monkeypatch.setattr(stress_tiles, "render", promoted)
        result = tile_cache.predraw(workers=workers)
        assert len(calls) <= workers, calls
        assert result.drawn == 0 and result.left == 3
        assert rows() == 0

    def test_a_spent_budget_draws_nothing_and_says_how_much_is_left(self, live) -> None:
        result = tile_cache.predraw(budget_s=-1)
        assert result == (0, 0, 0, 8)
        assert rows() == 0
        assert "stopped at its time budget with 8 left" in result.summary()

    def test_the_rebuild_row_says_when_the_predraw_is_incomplete(self, live, monkeypatch) -> None:
        from config import procrastinate

        monkeypatch.setattr(
            tile_cache, "predraw", lambda **k: tile_cache.Predrawn(10, 2, timed_out=1, left=7)
        )
        note = procrastinate._predraw_stress_tiles()
        assert "10 drawn" in note and "1 timed out" in note and "7 left" in note
        assert "predraw_stress_tiles" in note

    @pytest.mark.parametrize(
        ("result", "hand_run"),
        [((5, 0, 1, 0), True), ((5, 0, 0, 3), True), ((5, 2, 0, 0), False)],
    )
    def test_the_row_asks_for_a_hand_run_when_anything_was_not_drawn(
        self, monkeypatch, result, hand_run
    ) -> None:
        from config import procrastinate

        monkeypatch.setattr(tile_cache, "predraw", lambda **k: tile_cache.Predrawn(*result))
        assert ("predraw_stress_tiles" in procrastinate._predraw_stress_tiles()) == hand_run

    def test_the_rebuild_gives_the_predraw_only_what_is_left_of_its_own_budget(
        self, live, monkeypatch
    ) -> None:
        from config import procrastinate

        budgets = []
        monkeypatch.setattr(
            tile_cache,
            "predraw",
            lambda budget_s: budgets.append(budget_s) or tile_cache.Predrawn(0, 0),
        )
        procrastinate._predraw_stress_tiles(time.monotonic() + 60)
        procrastinate._predraw_stress_tiles(time.monotonic() - 5)
        procrastinate._predraw_stress_tiles(time.monotonic() + 10 * tile_cache.PREDRAW_BUDGET_S)
        assert 55 <= budgets[0] <= 60
        assert budgets[1] == 0
        assert budgets[2] == tile_cache.PREDRAW_BUDGET_S

    def test_a_tile_drawn_from_a_newer_table_carries_its_etag(self, client, live, monkeypatch):
        oid, _ = stress_tiles.live_table()
        monkeypatch.setattr(stress_tiles, "render", lambda *a, **k: (oid + 1, b""))
        response = client.get(url(*TILE))
        assert str(oid + 1) in response["ETag"]
        assert rows() == 0


@pytest.mark.parametrize("result", [(4, 0), (0, 4), (3, 1, 0, 0)])
def test_a_complete_predraw_mentions_no_stop_and_nothing_left(result) -> None:
    summary = tile_cache.Predrawn(*result).summary()
    assert "stopped" not in summary and "left" not in summary and "timed out" not in summary


NEAR = [tile_of(*CENTRE, z) for z in (12, 13, 14)]


@pytest.fixture
def renders(monkeypatch):
    """The stress tiles drawn, in order."""
    seen, real = [], stress_tiles.render

    def spy(*args, **kwargs):
        seen.append(args[:3])
        return real(*args, **kwargs)

    monkeypatch.setattr(stress_tiles, "render", spy)
    return seen


@db
class TestResume:
    """What the pre-draw left, drawn in the worker a slice at a time (`tile_cache.resume`)."""

    def test_it_draws_what_a_cut_short_predraw_left_then_costs_one_query(
        self, live, django_assert_num_queries
    ) -> None:
        tile_cache.put(version(), *NEAR[0], b"kept")
        assert tile_cache.resume(60) == (2, 1, 0, 0)
        assert tile_cache.get(version(), *NEAR[0]) == (b"kept", True)
        with django_assert_num_queries(1):
            assert tile_cache.resume(60) is None

    def test_it_draws_again_what_an_edit_took_away(self, live, renders) -> None:
        from test_far_tiles import edit

        tile_cache.resume(60)
        renders.clear()
        edit(live)
        assert tile_cache.resume(60).drawn == 3
        assert renders == NEAR
        state = stress_tiles.live_state()
        assert rows() == rows(stress_tiles.etag_for(*state)) == 3, "the old tag's are gone"

    def test_a_slice_out_of_time_goes_on_in_the_next(self, live) -> None:
        assert tile_cache.resume(-1) == (0, 0, 0, 3)
        assert tile_cache.resume(60) == (3, 0, 0, 0)

    def test_it_never_runs_beside_another_predraw(self, live) -> None:
        import psycopg

        other = psycopg.connect(**connection.get_connection_params() | {"cursor_factory": None})
        try:
            other.execute("SELECT pg_advisory_lock(%s)", [tile_cache.LOCK_KEY])
            assert tile_cache.resume(60) is None and rows() == 0
            # A pre-draw waits for a slice to end, as long as its own budget.
            assert tile_cache.predraw(budget_s=0.1).left == len(PREDRAWN_ZOOMS)
        finally:
            other.close()
        assert tile_cache.resume(60).drawn == 3
        assert our_advisory_locks() == 0

    def test_it_stands_aside_while_a_route_is_planned(self, live) -> None:
        limit = ratelimit.ROUTING_IN_FLIGHT
        planning = hold_slots([(ratelimit._LOCK_CLASS_TOTAL + limit.scope_id, 0)])
        try:
            assert tile_cache.resume(0.2) == (0, 0, 0, 3)
        finally:
            planning.close()
        assert tile_cache.resume(60).drawn == 3

    def test_a_tile_a_rider_was_refused_is_drawn_first(self, client, live, monkeypatch) -> None:
        other = hold_slots(deployment_slots())
        try:
            assert client.get(url(*TILE)).status_code == 503
            assert client.get(url(*TILE)).status_code == 503
        finally:
            other.close()

        def times_out(*args, **kwargs):
            raise stress_tiles.DrawTimedOut("probe")

        real = stress_tiles.render
        monkeypatch.setattr(stress_tiles, "render", times_out)
        assert client.get(url(*NEAR[1])).status_code == 503
        assert rows(tile_cache.WANTED) == 2
        seen = []
        monkeypatch.setattr(
            stress_tiles, "render", lambda *a, **k: seen.append(a[:3]) or real(*a, **k)
        )
        tile_cache.resume(60)
        assert set(seen[:2]) == {TILE, NEAR[1]} and seen[2] == NEAR[0]
        assert rows(tile_cache.WANTED) == 0
        assert client.get(url(*TILE)).content

    def test_what_was_asked_for_keeps_its_place_when_the_time_is_up(
        self, live, monkeypatch
    ) -> None:
        for tile in NEAR[:3]:
            tile_cache.ask_for(*tile)
        real = tile_cache._Draw._go_on

        def one_tile_only(draw) -> bool:
            draw.stopped = draw.stopped or draw.drawn >= 1
            return real(draw)

        monkeypatch.setattr(tile_cache._Draw, "_go_on", one_tile_only)
        tile_cache.resume(60)
        assert rows(tile_cache.WANTED) == 2

    def test_the_eviction_keeps_what_was_asked_for(self) -> None:
        tile_cache.ask_for(*TILE)
        tile_cache.evict("new")
        assert rows(tile_cache.WANTED) == 1

    def test_only_what_it_would_draw_is_asked_of_it(self) -> None:
        for z in (7, 11, 15, 16):
            tile_cache.ask_for(z, 1, 1)
        assert rows() == 0

    def test_a_tile_past_its_timeout_is_not_tried_every_slice(self, live, monkeypatch) -> None:
        tries = []

        def times_out(*args, **kwargs):
            tries.append(args[:3])
            raise stress_tiles.DrawTimedOut("probe")

        monkeypatch.setattr(stress_tiles, "render", times_out)
        assert tile_cache.resume(60) == (0, 0, 3, 0)
        monkeypatch.setattr(tile_cache, "_complete", None)
        assert tile_cache.resume(60) == (0, 0, 3, 0)
        assert tries == NEAR

    def test_the_task_says_what_it_drew(self, live) -> None:
        from config.procrastinate import draw_missing_tiles
        from core.models import ScheduledRun

        draw_missing_tiles(0)
        assert "3 drawn" in ScheduledRun.objects.latest("started_at").detail
        draw_missing_tiles(0)
        last = ScheduledRun.objects.latest("started_at")
        assert last.succeeded and last.detail == "No stress tile to draw."

    def test_the_task_gives_way_to_a_heavy_one_that_is_alive(self, live) -> None:
        from config.procrastinate import DRAW_MISSING_GIVES_WAY_TO, app, draw_missing_tiles
        from core.models import ScheduledRun

        assert set(DRAW_MISSING_GIVES_WAY_TO) <= set(app.tasks)
        with connection.cursor() as cursor:
            cursor.execute(
                "INSERT INTO procrastinate_workers (last_heartbeat) VALUES (now()) RETURNING id"
            )
            worker = cursor.fetchone()[0]
            cursor.execute(
                "INSERT INTO procrastinate_jobs (queue_name, task_name, status, worker_id) "
                "VALUES ('maintenance', 'nightly_backup', 'doing', %s)",
                [worker],
            )
            draw_missing_tiles(0)
            waiting = ScheduledRun.objects.latest("started_at")
            assert waiting.detail == "Waiting for nightly_backup." and rows() == 0
            cursor.execute(
                "UPDATE procrastinate_workers SET last_heartbeat = now() - interval '1 hour'"
            )
        draw_missing_tiles(0)
        assert rows(version()) == 3

    def test_a_slice_ends_inside_the_workers_stop_grace(self) -> None:
        from pathlib import Path

        import yaml

        from config.procrastinate import DRAW_MISSING_BUDGET_S

        compose = yaml.safe_load((Path(__file__).parents[1] / "compose.yaml").read_text())
        grace = compose["services"]["worker"]["stop_grace_period"]
        assert int(grace.removesuffix("s")) > DRAW_MISSING_BUDGET_S + 10
