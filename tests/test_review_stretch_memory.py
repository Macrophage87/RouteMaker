"""Review's stretches planned a batch at a time (core.stress_review._plan_stretches).

The owner's PC, 2026-12-25: grouping the 845,136 disagreement rows of the four-state map took
about 7.5 GB and three hours, because the plan read every row whole as a model instance and every
junction at once. Pinned here: the plan read from flat arrays and one batch of junctions at a
time makes the same stretches, leads, names and router names as the plan it replaced (kept below
as `old_plan`, verbatim but for its imports) on a grid of roads that exercises every branch, and
its Python memory is a small fraction of the old one's and a few hundred bytes a road.
"""

from __future__ import annotations

import random
import tracemalloc

import pytest
from django.contrib.gis.geos import Point
from django.db import connection, transaction

from core import segment_info, stress_review
from core.models import ReviewItem
from core.stress_review import (
    STRETCH_MAX_WAYS,
    _change_key,
    _joins_here,
    _meeting,
    road_names,
)

db = pytest.mark.django_db(transaction=True)

LON, LAT = -77.0300, 38.8990
STEP = 0.002  # a piece's length east to west
ROW = 0.004  # between two streets
QUEUE = "disagreement"
SOURCES = (
    [{"key": "formula", "level": 2}, {"key": "ddot", "level": 4}],
    [{"key": "formula", "level": 2}, {"key": "mcp", "level": 3, "pending": True}],
    [{"key": "formula", "level": 3}, {"key": "community", "level": 1}],
)
STREETS = ("Oak Street", "oak street", "Elm Avenue", "Pine Road", "")


# --- The plan as it was before (v0.51.0), for comparison --------------------------------------


def old_stretch_ends(schema, ways):
    with transaction.atomic(), connection.cursor() as cursor:
        cursor.execute("DROP TABLE IF EXISTS review_stretch_end")
        cursor.execute(
            f"""
            CREATE TEMP TABLE review_stretch_end ON COMMIT DROP AS
            SELECT * FROM (
                SELECT DISTINCT ON (osm_way_id) osm_way_id AS way, ST_StartPoint(geometry) AS p
                FROM {schema}.segment WHERE osm_way_id = ANY(%s) ORDER BY osm_way_id, ordinal
            ) first_piece
            UNION ALL
            SELECT * FROM (
                SELECT DISTINCT ON (osm_way_id) osm_way_id AS way, ST_EndPoint(geometry) AS p
                FROM {schema}.segment WHERE osm_way_id = ANY(%s)
                ORDER BY osm_way_id, ordinal DESC
            ) last_piece
            """,
            [ways, ways],
        )
        cursor.execute("CREATE INDEX ON review_stretch_end USING gist (p)")
        cursor.execute("ANALYZE review_stretch_end")
        cursor.execute(
            """
            SELECT x.way, y.way, ST_X(x.p), ST_Y(x.p)
            FROM review_stretch_end x JOIN review_stretch_end y
              ON x.way < y.way AND x.p && ST_Expand(y.p, 0.0001)
             AND ST_DWithin(x.p::geography, y.p::geography, %s)
            """,
            [road_names.TOUCH_M],
        )
        found = [(int(a), int(b), float(x), float(y)) for a, b, x, y in cursor.fetchall()]
        cursor.execute("DROP TABLE IF EXISTS review_stretch_end")
    return found


def old_plan(queue, schema, build_id, router, max_ways=STRETCH_MAX_WAYS):
    rows = {
        i.osm_way_id: i
        for i in ReviewItem.objects.filter(queue=queue, build_id=build_id).only(
            "osm_way_id",
            "queue",
            "name",
            "kind",
            "reason",
            "old_step",
            "new_step",
            "old_closed",
            "new_closed",
            "details",
            "length_m",
            "point",
            "computed_at",
        )
    }
    if not rows:
        return None
    computed = sorted((w, i.computed_at) for w, i in rows.items())
    pairs = [
        (a, b, (x, y))
        for a, b, x, y in old_stretch_ends(schema, sorted(rows))
        if _change_key(rows[a]) == _change_key(rows[b])
    ]
    points = sorted({p for _a, _b, p in pairs})
    meetings = dict(zip(points, _meeting(schema, points), strict=True))
    listed = {w: i.name for w, i in rows.items()}
    named: dict[int, str] = {}
    parent = {w: w for w in rows}
    size = dict.fromkeys(rows, 1)

    def root(way):
        while parent[way] != way:
            parent[way] = parent[parent[way]]
            way = parent[way]
        return way

    for a, b, point in sorted(pairs):
        ra, rb = root(a), root(b)
        if ra == rb or size[ra] + size[rb] > max_ways:
            continue
        meeting = meetings[point]
        facts = router.at(point, set(meeting) | {a, b})
        joined, road = _joins_here(a, b, meeting, facts, listed)
        if not joined:
            continue
        if road:
            named.setdefault(a, road)
            named.setdefault(b, road)
        parent[rb] = ra
        size[ra] += size[rb]
    groups: dict[int, list[int]] = {}
    for way in rows:
        groups.setdefault(root(way), []).append(way)
    renamed: dict[int, str] = {}
    stretches = []
    for ways in groups.values():
        lead = max(ways, key=lambda w: (rows[w].length_m, -w))
        name = rows[lead].name or named.get(lead, "")
        if not name:
            name = next((named[w] for w in sorted(ways) if w in named), "")
        if len(ways) >= 2:
            stretches.append((lead, sorted(ways), name))
            continue
        if not name and rows[lead].point is not None:
            x, y = rows[lead].point.coords
            name = (router.at((x, y), [lead]).get(lead) or {}).get("name") or ""
        if name and not rows[lead].name:
            renamed[lead] = name
    return computed, renamed, stretches


# --- A grid of roads --------------------------------------------------------------------------


class Grid:
    """Streets east to west, each in pieces that join end to end, crossed by side streets and
    major roads; their listed names, router names, classes and changes drawn at random."""

    def __init__(self, schema: str, streets: int, pieces: int, seed: int) -> None:
        rng = random.Random(seed)
        self.at: dict[tuple[float, float], set[int]] = {}
        self.names: dict[int, str] = {}
        self.classes: dict[int, str] = {}
        segments, items = [], []
        way = 100_000
        for r in range(streets):
            lat = LAT + r * ROW
            street = rng.choice(STREETS)
            sources = rng.choice(SOURCES)
            for i in range(pieces):
                way += 1
                west, east = LON + i * STEP, LON + (i + 1) * STEP
                # A loop back on itself now and then: its two ends at one point.
                if rng.random() < 0.02:
                    east = west
                if rng.random() < 0.15:
                    sources = rng.choice(SOURCES)
                listed = street if rng.random() < 0.8 else rng.choice(STREETS)
                self.names[way] = rng.choice((street, street, "", "Other Way"))
                self.classes[way] = rng.choice(("residential", "residential", "tertiary", ""))
                segments.append((way, 2, west, lat, east, lat + (0.0005 if west == east else 0)))
                for end in ((west, lat), (east, lat)):
                    self.at.setdefault(self.spot(end), set()).add(way)
                point = None if rng.random() < 0.1 else Point(west + STEP / 2, lat, srid=4326)
                if point is not None:
                    self.at.setdefault(self.spot(point.coords), set()).add(way)
                items.append(
                    ReviewItem(
                        queue=QUEUE,
                        osm_way_id=way,
                        name=listed,
                        new_step=float(sources[0]["level"]),
                        details={"sources": sources},
                        # Ties now and then, broken by the way.
                        length_m=float(rng.choice((150, 173, 173, 200))),
                        point=point,
                    )
                )
            for i in range(1, pieces, 3):
                way += 1
                lon = LON + i * STEP
                tier = rng.choice((2, 3))
                segments.append((way, tier, lon, lat - 0.001, lon, lat + 0.001))
                self.at.setdefault(self.spot((lon, lat)), set()).add(way)
                self.names[way] = rng.choice(("Side Street", "", street))
                self.classes[way] = rng.choice(("residential", "secondary", "primary", ""))
        with connection.cursor() as cursor:
            cursor.execute(
                f"""
                INSERT INTO {schema}.segment (osm_way_id, ordinal, stress_tier, stress_rule,
                                              map_class, geometry)
                SELECT w, 0, t, 'r', 'road',
                       ST_SetSRID(ST_MakeLine(ST_MakePoint(x0, y0), ST_MakePoint(x1, y1)), 4326)
                FROM unnest(%s::bigint[], %s::int[], %s::float8[], %s::float8[], %s::float8[],
                            %s::float8[]) AS s(w, t, x0, y0, x1, y1)
                """,
                [list(column) for column in zip(*segments, strict=True)],
            )
        ReviewItem.objects.bulk_create(items, batch_size=2000)
        self.count = len(items)

    @staticmethod
    def spot(point) -> tuple[float, float]:
        return (round(point[0], 6), round(point[1], 6))

    def locate_edges(self, lat, lon, costing, timeout_s=None):
        if self.down:
            raise segment_info.RouterSilent("down")
        return [
            {
                "edge_info": {"way_id": w, "names": [self.names[w]] if self.names[w] else []},
                "edge": {"classification": {"classification": self.classes[w]}},
            }
            for w in sorted(self.at.get(self.spot((lon, lat)), ()))
        ]

    down = False


@pytest.fixture
def grid(segment_schemas, monkeypatch):
    _live, staging = segment_schemas
    segment_info.forget_columns()
    made = Grid(staging, streets=12, pieces=40, seed=20261225)
    monkeypatch.setattr(segment_info, "locate_edges", made.locate_edges)
    yield staging, made
    segment_info.forget_columns()


def plans(staging, monkeypatch, max_ways):
    old = old_plan(QUEUE, staging, "", stress_review._Router(), max_ways=max_ways)
    monkeypatch.setattr(stress_review, "STRETCH_MAX_WAYS", max_ways)
    new = stress_review._plan_stretches(QUEUE, staging, "", stress_review._Router())
    return old, new


@db
@pytest.mark.parametrize("max_ways", [STRETCH_MAX_WAYS, 3])
@pytest.mark.parametrize("chunk", [stress_review.CHUNK, 7])
def test_the_plan_is_the_old_plans(grid, monkeypatch, max_ways, chunk) -> None:
    staging, _made = grid
    monkeypatch.setattr(stress_review, "CHUNK", chunk)
    (_computed, old_renamed, old_stretches), (digest, renamed, stretches) = plans(
        staging, monkeypatch, max_ways
    )
    # The grid makes every kind: stretches, roads alone named by the router, and both kept.
    assert len(old_stretches) > 20 and len(old_renamed) > 5
    if max_ways == 3:
        # The cap reached, so the order the pairs are joined in matters.
        assert any(len(ways) == max_ways for _lead, ways, _name in old_stretches)
    assert sorted(list(stretches)) == sorted(old_stretches)
    assert renamed == old_renamed
    with transaction.atomic():
        assert digest == stress_review._rows_now(QUEUE, "")


@db
def test_with_the_router_silent_too(grid, monkeypatch) -> None:
    staging, made = grid
    made.down = True
    (_computed, old_renamed, old_stretches), (_digest, renamed, stretches) = plans(
        staging, monkeypatch, STRETCH_MAX_WAYS
    )
    assert old_stretches and sorted(stretches) == sorted(old_stretches)
    assert renamed == old_renamed == {}


@db
def test_a_list_computed_again_meanwhile_is_not_grouped(grid, monkeypatch) -> None:
    staging, _made = grid
    plan = stress_review._plan_stretches(QUEUE, staging, "", stress_review._Router())
    ReviewItem.objects.filter(queue=QUEUE).order_by("osm_way_id").first().delete()
    monkeypatch.setattr(stress_review, "_plan_stretches", lambda *args: plan)
    assert stress_review.group_stretches(QUEUE, staging) == 0
    assert not ReviewItem.objects.filter(stretch__isnull=False).exists()


@db
def test_grouped_rows_as_before(grid) -> None:
    staging, _made = grid
    made = stress_review.group_stretches(QUEUE, staging)
    leads = ReviewItem.objects.filter(stretch__isnull=False).values_list("stretch").distinct()
    assert made == len(leads) > 20


def peak(plan) -> int:
    tracemalloc.start()
    try:
        plan()
        return tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()


@db
@pytest.mark.parametrize("streets", [10, 40])
def test_the_plan_holds_no_row_whole(segment_schemas, monkeypatch, streets) -> None:
    """Python's own memory for the plan (the database's and the driver's buffers aside), read
    100 rows a batch: the old plan's grew with the rows as model instances and every junction at
    once; the new one's is flat arrays, a few dozen bytes a road over one batch's rows."""
    _live, staging = segment_schemas
    made = Grid(staging, streets=streets, pieces=60, seed=1)
    made.down = True  # the router's answers are bounded by its deadline, not by the rows
    monkeypatch.setattr(segment_info, "locate_edges", made.locate_edges)
    monkeypatch.setattr(stress_review, "CHUNK", 100)
    old = peak(lambda: old_plan(QUEUE, staging, "", stress_review._Router()))
    new = peak(lambda: stress_review._plan_stretches(QUEUE, staging, "", stress_review._Router()))
    print(f"{made.count} roads: old {old / made.count:.0f} B a road, new {new / made.count:.0f}")
    assert new * 3 < old
    # psycopg's cache of recent statements is most of it at this size; it stops at 100.
    assert new / made.count < 600


@db
def test_the_list_written_is_let_go_before_grouping(segment_schemas, monkeypatch) -> None:
    """`_replace` empties the caller's list once the rows are written, so the queue's rows are
    not all held as instances while its stretches are grouped."""
    _live, staging = segment_schemas
    seen = []
    monkeypatch.setattr(
        stress_review, "group_stretches", lambda queue, schema, **kw: seen.append(len(items))
    )
    items = [ReviewItem(queue=QUEUE, osm_way_id=w, new_step=2.0) for w in (1, 2, 3)]
    assert stress_review._replace(QUEUE, items, staging) == 3
    assert seen == [0] and ReviewItem.objects.filter(queue=QUEUE).count() == 3
