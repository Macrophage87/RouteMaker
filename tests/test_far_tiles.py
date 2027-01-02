"""The zoomed-out stress tiles drawn in the background (core.far_tiles)."""

from __future__ import annotations

import time

import pytest
from django.db import connection
from django.test import override_settings
from mvt import decode
from test_stress_tiles import CENTRE, CLASSES, insert, insert_trail, tile_of, url

from core import far_tiles, stress_tiles, tile_cache

db = pytest.mark.django_db(transaction=True)
BOX = (CENTRE[0] - 0.0005, CENTRE[1] - 0.0005, CENTRE[0] + 0.0005, CENTRE[1] + 0.0005)
FAR = [tile_of(*CENTRE, z) for z in range(stress_tiles.MIN_ZOOM, far_tiles.MAX_ZOOM + 1)]


@pytest.fixture(autouse=True)
def one_tile_box():
    with override_settings(COVERAGE_BBOX=BOX):
        yield


@pytest.fixture(autouse=True)
def no_quiet_wait(monkeypatch):
    monkeypatch.setattr(far_tiles, "QUIET_S", 0)


@pytest.fixture
def live(segment_schemas):
    live, _staging = segment_schemas
    with connection.cursor() as cursor:
        # On a long route, which every zoomed-out tile keeps.
        cursor.execute(
            f"ALTER TABLE {live}.segment ALTER COLUMN trail_route SET DEFAULT 3, "
            "ALTER COLUMN scenic SET DEFAULT 'USBR 1'"
        )
    insert(live, CLASSES)
    return live


def tag(generation: int = 0) -> str:
    oid, optional, _ = stress_tiles.live_state()
    return stress_tiles.etag_for(oid, optional, generation)


def redraw() -> tile_cache.Predrawn:
    return far_tiles.redraw(time.monotonic() + 60)


def features(body: bytes):
    """What a tile holds, in no order: ST_AsMVT's follows the rows'."""
    return {
        name: sorted(repr(feature) for feature in layer.features)
        for name, layer in decode(body).items()
    }


@db
def test_a_tile_drawn_from_the_copy_holds_what_the_live_table_draws(live, monkeypatch) -> None:
    # A page at a time, so the copy is put together from several reads.
    monkeypatch.setattr(far_tiles, "PAGES", 1)
    assert redraw() == (len(FAR), 0, 0, 0)
    drawn = 0
    for tile in FAR:
        body, current = tile_cache.get(tag(), *tile)
        _oid, direct = stress_tiles.render(*tile, stress_tiles.live_state()[1])
        assert current and features(body) == features(direct)
        drawn += bool(direct)
    # The widest few may hold none: the ways are shorter than one tile unit there.
    assert drawn >= len([z for z, _x, _y in FAR if z >= stress_tiles.TRAILS_MIN_ZOOM])
    assert redraw() == (0, len(FAR), 0, 0), "nothing is due"


@db
def test_the_copy_holds_the_trails_only_the_closer_zooms_keep(segment_schemas) -> None:
    live, _staging = segment_schemas
    insert_trail(live, unpaved=False, run_mi=3)  # long enough for z11, not for z7-10
    redraw()
    bodies = [tile_cache.get(tag(), *tile)[0] for tile in FAR]
    assert [tile[0] for tile, body in zip(FAR, bodies, strict=True) if body] == [11]


@db
def test_the_copy_holds_the_country_roads(segment_schemas) -> None:
    live, _staging = segment_schemas
    lon, lat = CENTRE[0] - 0.001, CENTRE[1]
    with connection.cursor() as cursor:
        cursor.execute(f"ALTER TABLE {live}.segment ADD COLUMN IF NOT EXISTS calm_run_m int")
        cursor.execute(
            f"INSERT INTO {live}.segment (osm_way_id, ordinal, geometry, stress_tier, stress_rule, "
            "is_unpaved, road_urban, setting_people, setting_jobs, setting_sq_mi, calm_run_m) "
            "VALUES (9, 0, ST_MakeLine(ST_MakePoint(%s, %s), ST_MakePoint(%s, %s)), 1, 'x', "
            "true, false, 8, 2, 1, 3300)",
            [lon, lat, lon + 0.002, lat],
        )
    redraw()
    drawn = [tile[0] for tile in FAR if tile_cache.get(tag(), *tile)[0]]
    assert drawn == [10, 11]


@db
def test_the_redraw_lets_go_of_its_lock(live) -> None:
    import psycopg

    redraw()
    other = psycopg.connect(**connection.get_connection_params() | {"cursor_factory": None})
    try:
        row = other.execute("SELECT pg_try_advisory_lock(%s)", [far_tiles.LOCK_KEY]).fetchone()
        assert row[0]
    finally:
        other.close()


def edit(live) -> None:
    """As a road-panel edit bumps the map (`stress_edits.bump_generation`)."""
    from django.db import transaction

    from core.stress_edits import bump_generation

    with transaction.atomic(), connection.cursor() as cursor:
        cursor.execute(f"SELECT osm_way_id FROM {live}.segment LIMIT 1")
        bump_generation(live, [cursor.fetchone()[0]])


@db
def test_an_edit_leaves_the_zoomed_out_tiles_up_until_they_are_drawn_again(client, live) -> None:
    redraw()
    far, near = tile_of(*CENTRE, 9), tile_of(*CENTRE, 12)
    before = client.get(url(*far))
    client.get(url(*near))
    edit(live)
    assert tile_cache.get(tag(1), *near) is None, "a street-level tile is drawn on request"

    old = client.get(url(*far))
    assert old.status_code == 200 and old.content == before.content
    assert "ETag" not in old, "a browser must ask again for the redrawn one"

    assert redraw().drawn == len(FAR)
    new = client.get(url(*far))
    assert new["ETag"] == tag(1)
    assert client.get(url(*far), HTTP_IF_NONE_MATCH=new["ETag"]).status_code == 304


@db
def test_an_edit_during_the_redraw_starts_it_again(live, monkeypatch) -> None:
    render, edits = stress_tiles.render, []

    def edited_once(*args, **kwargs):
        if not edits:
            edits.append(1)
            edit(live)
        return render(*args, **kwargs)

    monkeypatch.setattr(stress_tiles, "render", edited_once)
    result = redraw()
    assert result.left == 0
    assert tile_cache.fresh(tag(1), far_tiles.MAX_ZOOM) == set(FAR)


@db
def test_an_edit_during_the_pre_draw_loses_no_later_tile(live, monkeypatch) -> None:
    render, edits = stress_tiles.render, []

    def edited_at_street_level(z, *args, **kwargs):
        if z == 13 and not edits:
            edits.append(1)
            edit(live)
        return render(z, *args, **kwargs)

    monkeypatch.setattr(stress_tiles, "render", edited_at_street_level)
    monkeypatch.setattr("core.mass_tiles.tiles_over_dc", lambda max_zoom=14: [])
    tile_cache.predraw(workers=1)
    assert tile_cache.get(tag(1), *tile_of(*CENTRE, 14)) is not None


@db
def test_one_redraw_at_a_time(live) -> None:
    import psycopg

    other = psycopg.connect(**connection.get_connection_params() | {"cursor_factory": None})
    try:
        other.execute("SELECT pg_advisory_lock(%s)", [far_tiles.LOCK_KEY])
        with pytest.raises(far_tiles.NotDrawn, match="another redraw"):
            redraw()
    finally:
        other.close()


@db
def test_a_read_that_times_out_leaves_the_tiles_and_the_pre_draw_goes_on(live, monkeypatch) -> None:
    from django.db import OperationalError

    def slow(state):
        raise OperationalError("canceling statement due to statement timeout")

    monkeypatch.setattr(far_tiles, "copy_ways", slow)
    with pytest.raises(far_tiles.NotDrawn, match="statement timeout"):
        redraw()
    monkeypatch.setattr("core.mass_tiles.tiles_over_dc", lambda max_zoom=14: [])
    assert tile_cache.predraw(workers=1) == (3, 0, 0, len(FAR))


@db
def test_the_hourly_run_says_what_it_drew_and_fails_when_it_drew_none(live, monkeypatch) -> None:
    from config.procrastinate import redraw_far_tiles
    from core.models import ScheduledRun

    redraw_far_tiles(0)
    run = ScheduledRun.objects.latest("started_at")
    assert run.succeeded and f"{len(FAR)} drawn, 0 already there" in run.detail

    edit(live)

    def times_out(*args, **kwargs):
        raise stress_tiles.DrawTimedOut("probe")

    monkeypatch.setattr(stress_tiles, "render", times_out)
    redraw_far_tiles(0)  # no failed job, which would alert at once
    run = ScheduledRun.objects.latest("started_at")
    assert run.succeeded is False and f"{len(FAR)} timed out" in run.detail


@db
def test_a_table_put_in_place_without_a_column_starts_the_redraw_again(live, monkeypatch) -> None:
    copy, swaps = far_tiles.copy_ways, []

    def dropped_once(state):
        if not swaps:
            swaps.append(1)
            with connection.cursor() as cursor:
                cursor.execute(f"ALTER TABLE {live}.segment DROP COLUMN trail_bridge CASCADE")
        copy(state)

    monkeypatch.setattr(far_tiles, "copy_ways", dropped_once)
    assert redraw() == (len(FAR), 0, 0, 0)


@db
@override_settings(
    COVERAGE_BBOX=(-77.1, 38.8, -76.9, 39.0),
    COVERAGE_AREAS={"florida": (-82.0, 26.0, -81.0, 27.0)},
)
def test_the_widest_zooms_draw_the_national_routes_as_one_line_in_every_area(
    segment_schemas,
) -> None:
    """Stephen, 2027-01-02: "the spines of the Nationwide routes at the highest level"."""
    live, _staging = segment_schemas
    ways = [  # the way's scenic words, its level, and where it starts
        ("East Coast Greenway", 1, -77.0, 38.9),
        ("Rustic Road (Montgomery County) · USBR 50", 4, -76.96, 38.9),
        ("Mount Vernon Scenic Byway", 1, -77.0, 38.85),
        (None, 1, -77.0, 38.95),
        ("East Coast Greenway", 2, -81.5, 26.5),
    ]
    with connection.cursor() as cursor:
        for i, (scenic, tier, lon, lat) in enumerate(ways):
            cursor.execute(
                f"INSERT INTO {live}.segment (osm_way_id, ordinal, geometry, stress_tier, "
                "stress_rule, scenic) VALUES (%s, 0, ST_MakeLine(ST_MakePoint(%s, %s), "
                "ST_MakePoint(%s, %s)), %s, 'x', %s)",
                [i + 1, lon, lat, lon + 0.04, lat, tier, scenic],
            )
    optional = stress_tiles.live_state()[1]
    for z in range(stress_tiles.MIN_ZOOM, stress_tiles.TRAILS_MIN_ZOOM):
        lines = []
        for tile in {tile_of(-77.0, 38.9, z), tile_of(-81.5, 26.5, z)}:
            layers = decode(stress_tiles.render(*tile, optional)[1])
            assert set(layers) == {"spines"}
            lines += [line for f in layers["spines"].features for line in f.lines]
        # The two that touch are one line, whatever their levels; Florida's is its own.
        assert len(lines) == 2, z
