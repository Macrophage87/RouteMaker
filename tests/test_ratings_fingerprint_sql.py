"""scripts/cloud/ratings-fingerprint.sql against the head schema.

send-inputs.sh writes its line at launch and import-result.sh --approve-beta compares it with
one made at the owner's go. v0.46.0's version joined every override row into one string before
hashing, which passed PostgreSQL's 1 GB limit at 1.6 million rows and left the launch with no
fingerprint. These run the file itself: it must give the same line for the same ratings, a new
one for any change it covers, and never build one string from every row.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from django.contrib.gis.geos import Point
from django.db import connection
from django.utils import timezone

from core.models import AvoidJunction, JunctionOverride, Override

REPO = Path(__file__).resolve().parents[1]
SQL = (REPO / "scripts" / "cloud" / "ratings-fingerprint.sql").read_text()

db = pytest.mark.django_db
LINE = re.compile(
    r"^fp=2 override=(\d+):(\w+|-) junction_override=(\d+):(\w+|-)"
    r" avoid_junction=(\d+):(\w+|-) newest=(\d{8}T\d{6}Z|none)$"
)


def fingerprint() -> re.Match:
    with connection.cursor() as cursor:
        cursor.execute(SQL)
        (line,) = cursor.fetchone()
    match = LINE.match(line)
    assert match, line
    return match


def override(**fields) -> Override:
    defaults = {"kind": "stress", "osm_way_id": 1, "value": {"tier": 3}, "reason": "r"}
    defaults |= {"evidence": "e", "approved": True, "approved_at": timezone.now()}
    return Override.objects.create(**(defaults | fields))


@db
def test_empty_tables_give_dashes_and_no_newest() -> None:
    assert fingerprint().groups() == ("0", "-", "0", "-", "0", "-", "none")


@db
def test_the_line_is_stable_and_follows_every_rating_it_covers() -> None:
    at = Point(-77.0, 38.9, srid=4326)
    rows = [override(osm_way_id=way) for way in range(1, 4)]
    junction = JunctionOverride.objects.create(name="x", location=at, level=4)
    avoid = AvoidJunction.objects.create(
        name="x", location=at, reason="r", approved=True, approved_at=timezone.now()
    )
    first = fingerprint()
    assert first.group(1, 3, 5) == ("3", "1", "1")
    assert fingerprint().group(0) == first.group(0)

    # Left out: unapproved rows, Review's access reopenings, Avoid's plan counters.
    override(approved=False, approved_at=None)
    override(kind="access", source="review", value={"access": "yes"})
    AvoidJunction.objects.filter(pk=avoid.pk).update(plans_through=7)
    assert fingerprint().group(0) == first.group(0)

    Override.objects.filter(pk=rows[1].pk).update(value={"tier": 2})
    changed = fingerprint()
    assert changed.group(2) != first.group(2) and changed.group(4, 6) == first.group(4, 6)

    JunctionOverride.objects.filter(pk=junction.pk).update(active=False)
    assert fingerprint().group(3, 4) == ("0", "-")

    AvoidJunction.objects.filter(pk=avoid.pk).update(reason="other")
    assert fingerprint().group(6) != changed.group(6)


@db
def test_rows_in_different_blocks_hash_by_id_not_by_storage() -> None:
    # Ids across a block boundary (10,000 ids a block), written out of order, then rewritten
    # so their physical order changes: the hash follows the ids alone.
    for pk in (25_001, 3, 10_000, 9_999):
        override(id=pk, osm_way_id=pk)
    before = fingerprint().group(0)
    for pk in (3, 25_001):
        Override.objects.filter(pk=pk).update(reason="x")
        Override.objects.filter(pk=pk).update(reason="r")
    assert fingerprint().group(0) == before


def test_no_string_holds_every_row() -> None:
    # Every string_agg of row hashes is grouped by an id block, and each table's rows are
    # hashed one at a time before any join: the v0.46.0 failure was string_agg(r::text, ...).
    assert "string_agg(r::text" not in SQL and "string_agg((r." not in SQL
    assert SQL.count("GROUP BY 1") == 3 and SQL.count("r.id / 10000") == 3
