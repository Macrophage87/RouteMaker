"""The segment rows load with COPY, streamed (`pipeline.writers.SegmentWriter`; build-speed
audit, 2026-12-10), and the table they make is the one the 1,000-row INSERTs made.

`legacy_write_segments` below is the writer as it stood before, kept here as the reference:
the same rows written both ways must give the same table, row for row and column for column,
ids included (`segment.id` is a bigserial, so the order the rows go in numbers them).
"""

from __future__ import annotations

import datetime
import math
import random

import pytest
from django.db import connection

from pipeline import writers
from pipeline.writers import segment_row, write_segments
from routemaker.agency_lts import AgencyRating
from routemaker.stress import Stress, StressAdjustment, StressResult

pytestmark = pytest.mark.django_db(transaction=True)

# The INSERT the writer used before COPY, with one placeholder for each column added since
# (`walkers`, `road_lanes_fewer`, `volume_check`, `ddot_bus_lane`, `trail_blaze`,
# `volume_estimate`, `bike_space`, `estimate_miss`, last).
LEGACY_TEMPLATE = (
    "(%s,%s,ST_GeomFromText(%s,4326),%s,%s,%s::jsonb,%s,%s,%s,%s,%s,%s,%s,%s,%s,"
    "%s::text[],%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb,%s,%s,%s,%s,"
    "%s,%s,%s,%s,%s,%s,%s,%s::jsonb,%s,%s,%s,%s,%s::jsonb,%s,%s,%s,%s,%s,%s,%s,%s::jsonb,%s,%s::jsonb,"
    "%s,%s)"
)


def legacy_write_segments(schema: str, rows: list[dict]) -> int:
    values = [writers._segment_values(row) for row in rows]
    written = 0
    with connection.cursor() as cursor:
        for start in range(0, len(values), 1_000):
            batch = values[start : start + 1_000]
            args = ",".join(
                cursor.mogrify(
                    LEGACY_TEMPLATE,
                    (*v[:5], writers._json_list(v[5]), *v[6:]),
                )
                for v in batch
            )
            cursor.execute(
                f"INSERT INTO {schema}.segment ({writers.SEGMENT_COLUMNS}) VALUES {args}"
            )
            written += len(batch)
    return written


# Text that COPY's own format and Postgres's array literal both have to escape.
AWKWARD = [
    "plain",
    "tab\there",
    "new\nline",
    "carriage\rreturn",
    "back\\slash",
    "\\N",
    "\\.",
    "quote'single",
    'quote"double',
    "comma,brace{}",
    "NULL",
    "",
    " spaced ",
    "Ünïcödé — ☃ 🚲",
]

ODD_DOUBLES = [0.1, 1 / 3, 1e-05, 1e-300, 5e-324, 123456789.123456789, -0.0, math.nan, math.inf]
ODD_REALS = [0.1, 1 / 3, 1e-05, 2.5, 59.99, 0.0, 16777217.0, 3.4e38, 1e-45]


def _stress(rng: random.Random, i: int) -> StressResult:
    tier = rng.choice(list(Stress))
    kind = i % 5
    if kind == 0:
        return StressResult(tier, rng.choice(AWKWARD) or "rule", ())
    if kind == 1:
        return StressResult(
            tier,
            f"mixed traffic {rng.choice(AWKWARD)}",
            ("maxspeed", rng.choice(AWKWARD)),
            rng.choice(["vdot", "mdot-sha", "ddot", None]),
            rng.choice([None, 0, 9100, 2_000_000_000]),
            rng.choice([None, 2019, 2024]),
            attr_sources=(("speed", "ddot"), ("blocks", "a"), ("blocks", rng.choice(AWKWARD))),
            speed_mph=rng.choice([None, 25.0, 35.4]),
            lanes=rng.choice([None, 2]),
            graph_oneway=rng.choice([None, True, False]),
            unsmoothed_tier=rng.choice([None, Stress.LTS3]),
            half=tier < Stress.AVOID and rng.random() < 0.5,
            walkers=rng.choice([None, "few", "crowded"]),
            lanes_fewer=rng.choice([None, 1]),
        )
    if kind == 2:
        return StressResult(
            Stress.LTS3,
            "agency rating",
            agency_ratings=(
                AgencyRating("ddot", 3.0),
                AgencyRating("moco", 2.5, read_as=3.0, note=rng.choice(AWKWARD)),
            ),
            formula_tier=Stress.LTS2,
            formula_rule=rng.choice(AWKWARD),
            formula_half=True,
        )
    adjusted = Stress.LTS2 if kind == 3 else Stress.AVOID
    return StressResult(
        adjusted,
        "override: stress adjustment",
        adjustment=StressAdjustment(
            adjustment_id=f"adj-{i}",
            tier=adjusted,
            computed_tier=Stress.LTS4,
            category="sightlines",
            visibility="public" if kind == 3 else "hidden",
            annotation_status="approved",
            public_note=rng.choice(AWKWARD),
            display=rng.choice(["route_only", "map"]),
            half=kind == 3,
            computed_half=True,
            walkers=rng.choice([None, "steady"]),
        ),
    )


def fixture_rows(count: int = 300, seed: int = 20261210):
    """Rows like WRITE_SEGMENTS makes, with every column and its awkward values, as a
    generator; the same seed gives the same rows."""
    rng = random.Random(seed)
    way_id = 10_000_000_000
    for i in range(count):
        if i % 3 == 0:
            way_id += rng.randint(1, 1_000)
        ordinal = i % 3
        lon, lat = -77.0 - rng.random(), 38.9 + rng.random()
        piece = [(lon, lat), (lon + rng.uniform(-1e-3, 1e-3), lat + rng.uniform(-1e-3, 1e-3))]
        if i % 7 == 0:
            piece.append((lon + 1 / 3 * 1e-3, lat - 1e-9))
        maybe = rng.random
        yield segment_row(
            way_id,
            ordinal,
            piece,
            _stress(rng, i),
            sinuosity=rng.choice(ODD_DOUBLES + [None, rng.random()]),
            is_trail_class=maybe() < 0.5,
            is_unpaved=rng.choice([None, True, False]),
            is_rough=maybe() < 0.5,
            lit=rng.choice([None, True, False]),
            facility=rng.choice(["path", "protected", "lane", "none"]),
            facility_shown=rng.choice([None, "protected", "lane"]),
            bike_space=rng.choice([None, "buffered", "sharrows"]),
            car_free_when=rng.sample(AWKWARD, rng.randint(0, 3)),
            map_class=rng.choice(["road", "barred", "hidden", "alley"]),
            separate_bikeway=maybe() < 0.5,
            mtb_only=maybe() < 0.2,
            mtb_level=rng.choice([None, 1, 4]),
            mtb_name=rng.choice([None, *AWKWARD]),
            trail_tags=rng.choice([None, {}, {"surface": rng.choice(AWKWARD), "width": "1.5"}]),
            walk_bike=maybe() < 0.2,
            button_operated=maybe() < 0.2,
            pavement_pci=rng.choice([None, 0.0, 1 / 3, 72.5, 100.0]),
            pavement_surveyed=rng.choice([None, datetime.date(2024, 2, 29)]),
            road_speed_mph=rng.choice([None, 0, 25, 32767]),
            road_default_speed_mph=rng.choice([None, 30]),
            road_urban=rng.choice([None, True, False]),
            setting_people=rng.choice([None, 0, 2_147_483_647]),
            setting_homes=rng.choice([None, 12]),
            setting_jobs=rng.choice([None, 7]),
            setting_sq_mi=rng.choice([None, *ODD_REALS]),
            road_lanes=rng.choice([None, 1, 6]),
            mass_usable_width_m=rng.choice([None, 0.0, 3.35, round(rng.uniform(0, 60), 2)]),
            road_oneway=rng.choice([None, True, False]),
            trail_name=rng.choice([None, *AWKWARD]),
            calm_run_m=rng.choice([None, 0]),
            roadside=rng.choice([None, True, False]),
            trail_route=rng.randint(0, 3),
            trail_bridge=rng.choice([0, 3]),
            bike_access_reason=rng.choice([None, "military", *AWKWARD]),
            sidepath_name=rng.choice([None, *AWKWARD]),
            scenic=rng.choice([None, *AWKWARD]),
            hazard=rng.choice([None, "cobbles", "rails"]),
            volume_check=rng.choice([None, *AWKWARD]),
            ddot_bus_lane=rng.choice(
                [None, {"lanes": [{"hours": rng.choice(AWKWARD)}], "bikes": "yes", "osm": "none"}]
            ),
            trail_blaze=rng.choice([None, "red", "white"]),
            volume_estimate=rng.choice([None, {"aadt": 1200, "source": "census"}]),
        )


def table_contents(schema: str) -> list[tuple]:
    """Every row, every column (the defaults the writer leaves too), as Postgres prints it:
    geometry as its hex EWKB, floats to the last bit, ordered by id with the id in it."""
    with connection.cursor() as cursor:
        cursor.execute(f"SELECT s.id, s::text FROM {schema}.segment s ORDER BY s.id")
        return cursor.fetchall()


def reset(schema: str) -> None:
    from pipeline.schema import create_segment_schema, drop_segment_schema

    drop_segment_schema(schema)
    create_segment_schema(schema)


def test_copy_writes_the_table_the_inserts_wrote(segment_schemas, monkeypatch) -> None:
    _live, staging = segment_schemas
    count = 300
    assert legacy_write_segments(staging, list(fixture_rows(count))) == count
    before = table_contents(staging)

    reset(staging)
    # Many small COPYs, so batch edges are crossed and the ids must carry on across them.
    monkeypatch.setattr(writers.SegmentWriter, "BATCH", 7)
    assert write_segments(staging, fixture_rows(count)) == count
    after = table_contents(staging)

    assert [row_id for row_id, _ in after] == list(range(1, count + 1))
    assert after == before
    # The fixture reached what it is for: text COPY must escape, and the null marker.
    joined = "\n".join(text for _, text in after)
    assert "\\\\N" in joined and "NaN" in joined and "Infinity" in joined


def test_rows_are_written_as_they_come_and_never_held(segment_schemas, monkeypatch) -> None:
    """A generator is read one row at a time: no more than a batch waits in memory, and
    the batches before it are in the table already."""
    _live, staging = segment_schemas
    monkeypatch.setattr(writers.SegmentWriter, "BATCH", 10)
    writer = writers.SegmentWriter(staging)
    for made, row in enumerate(fixture_rows(45), start=1):
        writer.add(row)
        assert writer.last is row
        assert len(writer.pending) < 10
        assert writer.written == made - len(writer.pending)
    assert writer.close() == 45
    assert len(table_contents(staging)) == 45


def test_another_table_is_written_between_rows(segment_schemas, monkeypatch) -> None:
    """WRITE_SEGMENTS streams the offline road network on the same connection while the
    segment rows are made; a COPY is never open while it does."""
    from pipeline.offline_network import OfflineWay

    _live, staging = segment_schemas
    monkeypatch.setattr(writers.SegmentWriter, "BATCH", 4)
    monkeypatch.setattr(writers.OfflineWayWriter, "BATCH", 3)
    segments = writers.SegmentWriter(staging)
    offline = writers.OfflineWayWriter(staging)
    for row in fixture_rows(20):
        segments.add(row)
        offline.add(
            OfflineWay(
                osm_id=row["osm_way_id"] * 10 + row["ordinal"],
                node_ids=(1, 2),
                coordinates=((-77.0, 38.9), (-77.01, 38.91)),
                level2=4,
                flags=0,
                direction=0,
                name=None,
            )
        )
    assert segments.close() == 20
    assert offline.close() == 20
