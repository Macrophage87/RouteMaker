"""Place search from the map's own roads and trails: crossings ("14th and U"), a trail's mile
("C&O mile 14") and a trail at a town. Photon is the fake of tests/test_geocode_api.py; the roads
are rows in a real live schema."""

from __future__ import annotations

import logging

import pytest
from django.db import connection
from test_geocode_api import SEARCH, answer, feature, get, photon, router  # noqa: F401

from core import geocode, street_corners, trail_places

db = pytest.mark.django_db(transaction=True)

NOMA = {"lat": "38.91", "lon": "-77.0"}
U14 = (-77.032, 38.917)


def way(schema, number, name, *points, table="offline_way") -> None:
    line = ",".join(f"{lon} {lat}" for lon, lat in points)
    level, value = (", level2", ", 4") if table == "offline_way" else ("", "")
    with connection.cursor() as cursor:
        cursor.execute(
            f"INSERT INTO {schema}.{table} (osm_way_id, node_ids, geometry, name{level})"
            f" VALUES (%s, '{{1,2}}', ST_GeomFromText(%s, 4326), %s{value})",
            [number, f"LINESTRING({line})", name],
        )


def cross(schema, number, first, second, at, **kwargs) -> None:
    """Two ways that cross at `at`, one north and south, one east and west."""
    lon, lat = at
    way(schema, number, first, (lon, lat - 0.004), (lon, lat + 0.004), **kwargs)
    way(schema, number + 1, second, (lon - 0.004, lat), (lon + 0.004, lat))


@pytest.fixture
def roads(segment_schemas):
    live, _ = segment_schemas
    cross(live, 1, "14th Street Northwest", "U Street Northwest", U14)
    cross(live, 3, "7th Street Southeast", "Pennsylvania Avenue Southeast", (-76.996, 38.884))
    cross(live, 5, "7th Street Northwest", "Pennsylvania Avenue Northwest", (-77.022, 38.8935))
    cross(live, 7, "Capital Crescent Trail", "River Road", (-77.104, 38.962))
    # Closed to bicycles, so only in the other table.
    cross(live, 9, "Suitland Parkway", "4th Street", (-76.99, 38.86), table="offline_barred")
    return live


def names(client, q, near=NOMA, **more) -> list[str]:
    body = get(client, SEARCH, q=q, **near, **more).json()
    return [row["name"] for row in body["results"]]


NAILS = feature(-77.2, 38.8, name="Nail Shop", type="house", osm_key="shop", osm_value="beauty")


@db
@pytest.mark.parametrize(
    ("q", "first"),
    [
        ("14th and U", "14th Street Northwest & U Street Northwest"),
        ("14th St & U St NW", "14th Street Northwest & U Street Northwest"),
        ("u/14th", "U Street Northwest & 14th Street Northwest"),
        ("Fourteenth at U", "14th Street Northwest & U Street Northwest"),
        (
            "7th St & Pennsylvania Ave SE",
            "7th Street Southeast & Pennsylvania Avenue Southeast",
        ),
        # The nearer of the two pairs is Southeast's.
        (
            "7th and Pennsylvania NW",
            "7th Street Northwest & Pennsylvania Avenue Northwest",
        ),
        ("CCT and River Rd", "Capital Crescent Trail & River Road"),
        ("Suitland Pkwy and Fourth St", "Suitland Parkway & 4th Street"),
        ("14th and U, DC", "14th Street Northwest & U Street Northwest"),
    ],
)
def test_a_crossing_leads(client, photon, roads, q, first) -> None:  # noqa: F811
    town = feature(-77.03, 38.9, name="Washington", type="city", osm_key="place", osm_value="city")
    photon(answer(town, NAILS))
    body = get(client, SEARCH, q=q, **NOMA).json()["results"]
    assert body[0]["name"] == first
    assert (body[0]["osm_value"], body[0]["osm_id"]) == ("intersection", None)
    assert body[-1]["name"] == "Nail Shop"  # the name search's rows follow


@db
def test_a_crossing_is_where_the_streets_meet(client, photon, roads) -> None:  # noqa: F811
    photon(answer())
    (row,) = get(client, SEARCH, q="14th and U", **NOMA).json()["results"]
    assert (row["lon"], row["lat"]) == pytest.approx(U14, abs=1e-5)


@db
@pytest.mark.parametrize(
    "q",
    [
        "Busboys and Poets",
        "Bed Bath & Beyond",
        "14th and Q",
        "H&M",
        "Smith & U & 14th",
        "Pho & Sushi Bar, Bethesda",
    ],
)
def test_no_crossing_is_exactly_the_name_search(client, photon, roads, q) -> None:  # noqa: F811
    fake = photon(answer(NAILS, feature(-77.01, 38.9, name=q, type="house", osm_key="shop")))
    after = get(client, SEARCH, q=q, **NOMA).json()
    calls = list(fake.calls)
    fake.calls.clear()
    lat, lon = float(NOMA["lat"]), float(NOMA["lon"])
    plain = geocode._search(q, lat=lat, lon=lon, limit=6, lang="en")
    assert [r["name"] for r in after["results"]] == [r["name"] for r in plain]
    assert fake.calls == calls  # and the same questions of Photon


@db
def test_a_place_really_named_so_is_its_name_search(client, photon, roads) -> None:  # noqa: F811
    cross(roads, 20, "Barnes Avenue", "Noble Street", (-77.01, 38.9))
    store = feature(
        -77.2, 38.9, name="Barnes & Noble Booksellers", type="house", osm_key="shop", osm_value="a"
    )
    photon(answer(store))
    assert names(client, "Barnes and Noble") == ["Barnes & Noble Booksellers"]
    # Said as streets, it is the corner.
    assert names(client, "Barnes Ave and Noble St")[0] == "Barnes Avenue & Noble Street"
    # "14th & U Nails" is at the corner, or not the whole name: the corner leads.
    photon(
        answer(feature(*U14, name="14th & U", type="house", osm_key="amenity", osm_value="cafe"))
    )
    assert names(client, "14th & U")[0] == "14th Street Northwest & U Street Northwest"


@db
def test_a_crossing_is_looked_for_near_the_point_or_the_town_typed(client, photon, roads) -> None:  # noqa: F811
    photon(answer(NAILS))
    far = {"lat": "39.4", "lon": "-77.8"}
    assert names(client, "14th and U", near=far) == ["Nail Shop"]
    assert names(client, "14th and U", near={}) == ["Nail Shop"]
    photon(
        answer(
            feature(-77.03, 38.9, name="Washington", type="city", osm_key="place", osm_value="city")
        )
    )
    assert names(client, "14th and U, Washington", near=far)[0].startswith("14th Street")


@db
@pytest.mark.parametrize("fault", ["slow", "no table"])
def test_roads_that_cannot_be_read_leave_the_name_search(
    client,
    photon,  # noqa: F811
    roads,
    monkeypatch,
    caplog,
    fault,
) -> None:
    photon(answer(NAILS))
    if fault == "slow":
        monkeypatch.setattr(street_corners, "TIMEOUT_MS", 50)
        monkeypatch.setattr(
            street_corners, "_QUERY", "SELECT pg_sleep(5), %(first)s, %(second)s, 1 -- {schema}"
        )
    else:
        with connection.cursor() as cursor:
            cursor.execute(f"DROP TABLE {roads}.offline_barred")
    with caplog.at_level(logging.INFO):
        assert names(client, "Zanzibar St and 14th") == ["Nail Shop"]
    assert "crossings could not be read" in caplog.text
    assert "anzibar" not in caplog.text and "38.91" not in caplog.text


@db
def test_a_crossing_is_answered_when_photon_is_down(client, photon, roads) -> None:  # noqa: F811
    photon(geocode.Unavailable("down"))
    assert names(client, "14th and U") == ["14th Street Northwest & U Street Northwest"]
    assert get(client, SEARCH, q="14th and Q", **NOMA).status_code == 502


# --- a trail's mile ----------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("q", "name", "at"),
    [
        ("C&O mile 14", "Chesapeake and Ohio Canal T", (-77.248, 38.998)),
        ("C and O canal milepost 60", "Chesapeake and Ohio Canal T", (-77.73, 39.326)),
        ("mile 7 Capital Crescent Trail", "Capital Crescent Trail mile 7", (-77.09, 38.98)),
        ("CCT mile 3", "Capital Crescent Trail mile 3", (-77.104, 38.922)),
        ("W&OD mile 20", "Washington & Old Dominion Trail mile 20", (-77.36, 38.96)),
        ("MBT mile marker 2.5", "Metropolitan Branch Trail mile 2.5", (-77.0, 38.93)),
        ("mile 5 of the Mount Vernon Trail", "Mount Vernon Trail mile 5", (-77.05, 38.74)),
        ("great allegheny passage mp 100", "Great Allegheny Passage mile 100", (-79.72, 40.08)),
    ],
)
def test_a_trail_mile(q, name, at) -> None:
    row = trail_places.mile_rows(q, (-77.0, 38.91))[0]
    assert row["name"].startswith(name)
    assert row["osm_value"] == "trail_mile"
    assert (row["lon"], row["lat"]) == pytest.approx(at, abs=0.05)


@pytest.mark.parametrize(
    "q",
    [
        "Capital Crescent Trail mile 40",  # past its end
        "C&O mile 400",
        "Three Mile Run",
        "Seven Mile Rd",
        "trail mile 3",
        "E-Mile 5",
        "WB&A mile 1",  # two sections, both with a mile 1
    ],
)
def test_no_such_mile(q) -> None:
    rows = trail_places.mile_rows(q, (-77.0, 38.91))
    assert rows == []


@pytest.mark.parametrize(
    ("text", "name"),
    [
        ("C&O", "Chesapeake and Ohio Canal Trail"),
        ("C&O Canal", "Chesapeake and Ohio Canal Towpath"),
        ("W&OD Trail", "Washington & Old Dominion Trail"),
        ("wod", "Washington & Old Dominion Trail"),
        ("MVT", "Mount Vernon Trail"),
        ("B&A", "Baltimore & Annapolis Trail"),
    ],
)
def test_a_short_name_is_the_trails_own_initials(text, name) -> None:
    assert trail_places.is_short_for(text, name)
    assert not trail_places.is_short_for(text, "Rock Creek Trail")


@db
def test_a_mile_leads_the_search(client, photon) -> None:  # noqa: F811
    photon(answer(NAILS))
    assert names(client, "CCT mile 3") == ["Capital Crescent Trail mile 3", "Nail Shop"]
    assert names(client, "CCT mile 30") == ["Nail Shop"]


# --- a trail at a town -------------------------------------------------------------------------

BETHESDA = feature(
    -77.0947, 38.9847, name="Bethesda", type="city", osm_key="place", osm_value="town"
)


@db
def test_a_trail_at_a_town_is_its_nearest_point(client, photon, segment_schemas) -> None:  # noqa: F811
    live, _ = segment_schemas
    way(live, 1, "Capital Crescent Trail", (-77.1, 38.96), (-77.1, 39.0))
    way(live, 2, "Capital Crescent Trail Spur", (-77.0947, 38.96), (-77.0947, 39.0))
    # Bethesda Avenue crosses it, and the town still is what was asked for.
    way(live, 3, "Bethesda Avenue", (-77.11, 38.97), (-77.08, 38.97))
    photon(answer(BETHESDA))
    for q in ("Capital Crescent Trail at Bethesda", "CCT in Bethesda"):
        row = get(client, SEARCH, q=q, **NOMA).json()["results"][0]
        assert row["name"] == "Capital Crescent Trail at Bethesda"
        assert (row["kind"], row["osm_value"]) == ("trail", "trail_place")
        assert (row["lon"], row["lat"]) == pytest.approx((-77.1, 38.9847), abs=1e-4)
    # No such trail there.
    assert names(client, "Sligo Creek Trail at Bethesda") == ["Bethesda"]
