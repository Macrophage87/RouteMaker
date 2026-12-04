"""The ways along a line and the bike ways beside it (core.corridor), for the connector's
corridor report (the advocacy toolkit, 2026-12-04): the contraflow lane and the protected lane
mapped as its own path that a hand-made map of Q and R Streets missed."""

from __future__ import annotations

import json

import pytest
from django.db import connection

from core import corridor

db = pytest.mark.django_db(transaction=True)

# A street running east along 38.9100, 400 m long; one degree of longitude here is ~86.6 km.
WEST, EAST, LAT = -77.0300, -77.0254, 38.9100
LINE = [[WEST, LAT], [EAST, LAT]]
NORTH_12M = 12 / 111_000


def add(live: str, way: int, line, stress_tier: int = 3, **columns) -> None:
    wkt = "LINESTRING(" + ", ".join(f"{lon} {lat}" for lon, lat in line) + ")"
    names = ["osm_way_id", "ordinal", "geometry", "stress_tier", "stress_rule", *columns]
    values = [way, 0, wkt, stress_tier, "test", *columns.values()]
    marks = ["%s", "%s", "ST_GeomFromText(%s, 4326)", "%s", "%s"] + ["%s"] * len(columns)
    with connection.cursor() as cursor:
        cursor.execute(
            f"INSERT INTO {live}.segment ({', '.join(names)}) VALUES ({', '.join(marks)})",
            values,
        )


@pytest.fixture
def street(segment_schemas):
    live, _staging = segment_schemas
    # The street itself: one-way east, with a lane against the traffic only (shown as a lane).
    add(live, 1, LINE, road_oneway=True, facility="none", facility_shown="lane")
    # A protected lane mapped as its own way 12 m north of it.
    add(
        live,
        2,
        [[WEST, LAT + NORTH_12M], [EAST, LAT + NORTH_12M]],
        stress_tier=1,
        facility="path",
        is_trail_class=True,
        sidepath_name="Q Street protected bike lane",
    )
    # A sidewalk-like way beside it that is no bike way, and a street crossing it.
    add(live, 3, [[WEST, LAT - NORTH_12M], [EAST, LAT - NORTH_12M]], map_class="hidden")
    add(live, 4, [[-77.0277, LAT - 0.001], [-77.0277, LAT + 0.001]])
    return live


@db
def test_the_street_and_the_bike_way_beside_it_not_the_cross_street(street) -> None:
    found = {w["way_id"]: w for w in corridor.along(LINE)}
    assert set(found) == {1, 2}
    assert found[1]["role"] == "on" and found[2]["role"] == "beside"
    assert found[2]["sidepath_name"] == "Q Street protected bike lane"
    assert 10 <= found[2]["off_m"] <= 14
    assert found[1]["from_m"] == 0 and 390 <= found[1]["to_m"] <= 410


@db
def test_a_contraflow_lane_counts_against_the_traffic_only(street) -> None:
    east = {w["way_id"]: w for w in corridor.along(LINE)}[1]
    west = {w["way_id"]: w for w in corridor.along(LINE[::-1])}[1]
    assert east["with_line"] and corridor.rider_facility(east) == "none"
    assert not west["with_line"] and corridor.rider_facility(west) == "lane"


@db
def test_through_the_api(client, street) -> None:
    got = client.post("/api/corridor", json.dumps({"line": LINE}), content_type="application/json")
    assert got.status_code == 200
    assert {w["way_id"] for w in got.json()["ways"]} == {1, 2}
    bad = client.post(
        "/api/corridor", json.dumps({"line": [LINE[0]]}), content_type="application/json"
    )
    assert bad.status_code in (400, 422)
