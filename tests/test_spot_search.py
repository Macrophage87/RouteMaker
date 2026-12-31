"""Place search from the map's own roads and trails: crossings ("14th and U"), a trail's mile
("C&O mile 14") and a trail at a town. Photon is the fake of tests/test_geocode_api.py; the roads
are rows in a real live schema."""

from __future__ import annotations

import io
import json
import logging
import random

import pytest
from django.core.management import call_command
from django.db import connection, transaction
from test_geocode_api import SEARCH, answer, feature, get, photon, router  # noqa: F401

from core import geocode, street_corners, trail_places
from pipeline.schema import CORNER_INDEXES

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
    mlk = "Martin Luther King Junior Avenue Southeast"
    cross(live, 11, mlk, "Howard Road Southeast", (-76.995, 38.864))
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
        # The nearer of the two pairs is Northwest's.
        (
            "7th and Pennsylvania NW",
            "7th Street Northwest & Pennsylvania Avenue Northwest",
        ),
        ("CCT and River Rd", "Capital Crescent Trail & River Road"),
        ("Suitland Pkwy and Fourth St", "Suitland Parkway & 4th Street"),
        ("14th and U, DC", "14th Street Northwest & U Street Northwest"),
        ("14th and U, Washington, DC 20009", "14th Street Northwest & U Street Northwest"),
        ("14th and U, 20009", "14th Street Northwest & U Street Northwest"),
        # Half typed, no place is found, and the crossing near the rider is meant.
        ("14th and U, Was", "14th Street Northwest & U Street Northwest"),
        ("7th and Pennsylvania, SE", "7th Street Southeast & Pennsylvania Avenue Southeast"),
        ("7th and Pennsylvania, SE, DC", "7th Street Southeast & Pennsylvania Avenue Southeast"),
        (
            "Martin Luther King Jr. Ave and Howard Rd",
            "Martin Luther King Junior Avenue Southeast & Howard Road Southeast",
        ),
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
    for q in ("14th and U, Washington", "14th and U, Washington, DC 20009"):
        assert names(client, q, near=far)[0].startswith("14th Street")


@db
@pytest.mark.parametrize(
    ("q", "named", "read"),
    [
        # A place is named so: no road is read.
        ("Busboys and Poets", "Busboys and Poets", []),
        ("Busboys and P", "Busboys and Poets", []),
        ("Science and Industry", "Museum of Science & Industry", []),
        ("AT&T", "AT&T", []),
        ("M&T Bank", "M&T Bank", []),
        # None is, and the words may be any name: the near roads alone.
        ("Smith and Jones", "Nail Shop", [6]),
        ("First Baptist Church and School", "Nail Shop", [6]),
        ("AT&T", "Nail Shop", [6]),
        ("M&T Bank", "Nail Shop", [6]),
        ("C&O m", "Nail Shop", [6]),
        # A street was typed.
        ("Wisconsin and M", "Nail Shop", [6, 12]),
        ("23rd and Q", "Nail Shop", [6, 12]),
        ("14th and U", "Nail Shop", [6]),
    ],
)
def test_the_roads_are_read_only_as_far_as_the_words_ask(
    client,
    photon,  # noqa: F811
    roads,
    monkeypatch,
    q,
    named,
    read,
) -> None:
    reaches = []
    real = street_corners._read

    def reading(corner, near, reach_km, ms):
        reaches.append(reach_km)
        return real(corner, near, reach_km, ms)

    monkeypatch.setattr(street_corners, "_read", reading)
    fake = photon(
        answer(feature(-77.01, 38.9, name=named, type="house", osm_key="shop", osm_value="a"))
    )
    assert names(client, q)[-1] == named
    assert reaches == read
    asks = [str(call) for call in fake.calls]
    assert len(asks) == len(set(asks))  # Photon is asked nothing twice


@db
def test_a_longer_street_name_counts_only_after_streets_were_typed(
    client,
    photon,  # noqa: F811
    roads,
) -> None:
    photon(answer(NAILS))
    cross(roads, 20, "Black Oak Court", "White Oak Drive", (-77.01, 38.9))
    cross(roads, 22, "New Hampshire Avenue Northwest", "U Street Northwest", (-77.02, 38.917))
    for q in ("Black and White", "New and U", "New & U"):
        assert names(client, q) == ["Nail Shop"], q
    # "Q Bridge" is all there is near of Q; the street itself, further off, is better.
    cross(roads, 24, "14th Street Northwest", "Q Bridge", (-77.032, 38.93))
    assert names(client, "14th and Q")[0] == "14th Street Northwest & Q Bridge"
    cross(roads, 26, "14th Street Northwest", "Q Street Northwest", (-77.032, 38.99))
    exact = ["14th Street Northwest & Q Street Northwest", "Nail Shop"]
    assert names(client, "14th and Q") == exact
    # ...and alone, where both are near.
    cross(roads, 28, "14th Street Northwest", "Q Street Northwest", (-77.032, 38.9))
    assert names(client, "14th and Q") == exact


@db
def test_a_crossing_is_looked_for_twice_as_far_where_none_is_near(client, photon, roads) -> None:  # noqa: F811
    photon(answer(NAILS))
    lon, lat = U14
    for km, found in ((5, True), (10, True), (14, False)):
        rows = names(client, "14th and U", near={"lat": str(lat + km / 111.32), "lon": str(lon)})
        assert (rows[0] != "Nail Shop") is found, km


@db
def test_a_divided_road_crosses_once_and_four_crossings_are_listed(client, photon, roads) -> None:  # noqa: F811
    photon(answer(NAILS))
    both = "Elm Street & Oak Avenue"
    # Two sides 55 m apart, then one 330 m on.
    way(roads, 30, "Elm Street", (-77.0, 38.89), (-77.0, 38.95))
    for number, lat in ((31, 38.91), (32, 38.9105), (33, 38.9135)):
        way(roads, number, "Oak Avenue", (-77.004, lat), (-76.996, lat))
    assert names(client, "Elm St and Oak Ave", limit=10) == [both, both, "Nail Shop"]
    for number, lat in ((34, 38.92), (35, 38.925), (36, 38.93)):
        way(roads, number, "Oak Avenue", (-77.004, lat), (-76.996, lat))
    body = get(client, SEARCH, q="Elm St and Oak Ave", **NOMA, limit=10).json()["results"]
    assert [row["lat"] for row in body] == [38.91, 38.9135, 38.92, 38.925, 38.8]  # nearest first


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
            street_corners, "_QUERY", "SELECT pg_sleep(5), %(first)s, %(second)s, 1"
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


def test_one_trail_under_two_names_has_one_mile() -> None:
    """The C&O is the Canal Trail and the Canal Towpath, and mile 14 of either is one place."""
    assert len([n for n in trail_places._names() if trail_places.is_short_for("C&O", n)]) == 2
    assert len(trail_places.mile_rows("C&O mile 14", (-77.0, 38.91))) == 1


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


@db
def test_a_trail_at_any_place_but_a_street(client, photon, segment_schemas) -> None:  # noqa: F811
    live, _ = segment_schemas
    cross(live, 1, "Capital Crescent Trail", "River Road", (-77.104, 38.962))
    falls = feature(
        -77.1, 38.96, name="Little Falls", type="house", osm_key="waterway", osm_value="waterfall"
    )
    photon(answer(falls))
    assert names(client, "CCT at Little Falls")[0] == "Capital Crescent Trail at Little Falls"
    road = {"name": "River Road", "osm_key": "highway", "osm_value": "primary"}
    photon(answer(feature(-77.11, 38.97, type="street", **road)))
    assert names(client, "CCT at River Road")[0] == "Capital Crescent Trail & River Road"


@db
def test_a_trail_too_far_from_the_town_is_not_at_it(client, photon, segment_schemas) -> None:  # noqa: F811
    live, _ = segment_schemas
    photon(answer(BETHESDA))
    # 4.5 km north and 4.5 km west: 6.4 km off, in the corner of the box read.
    lon, lat = -77.0947 - 0.052, 38.9847 + 0.0404
    way(live, 1, "Capital Crescent Trail", (lon, lat), (lon - 0.01, lat + 0.01))
    assert names(client, "CCT at Bethesda") == ["Bethesda"]
    way(live, 2, "Capital Crescent Trail", (-77.0947, lat), (-77.0947, lat + 0.01))
    assert names(client, "CCT at Bethesda")[0] == "Capital Crescent Trail at Bethesda"


HERE = (-77.0, 38.91)


def drop_corner_indexes(schema) -> None:
    with connection.cursor() as cursor:
        for name in CORNER_INDEXES:
            cursor.execute(f"DROP INDEX {schema}.{name}")


@pytest.fixture
def town(segment_schemas):
    """Some 6,000 roads within and around the box, named every way a crossing's words must tell
    apart, few of them alike: a rider's search reads its own two streets."""
    live, _ = segment_schemas
    pick = random.Random(14)
    starts = [
        *(
            "14th",
            "Fourteenth",
            "North 14th",
            "north  14TH",
            "West-14th",
            "14th-U",
            "140th",
            "(14th",
        ),
        *("U", "u", "Upper", "South U", "Union", "U-Turn", "North", "Northern", "NORTH Capitol"),
        *("North-Capitol", "Capitol", "O'Brien", "O\u2019Brien", "O", "\u00c9cole", "\u00e9cole"),
    ]
    ends = ["Street Northwest", "Street", "Avenue", "", "Road North", "U Street"]
    rows = []
    for number in range(6000):
        lon, lat = HERE[0] + pick.uniform(-0.2, 0.2), HERE[1] + pick.uniform(-0.15, 0.15)
        # A tenth are long: some reach into the box from well outside it.
        long = 0.1 if number % 10 == 0 else 0.01
        dx, dy = pick.uniform(-long, long), pick.uniform(-long, long)
        name = [f"{pick.choice(starts)} {pick.choice(ends)}".strip(), f"Elm{number} Street", None][
            min(number % 4, 2)
        ]
        line = f"LINESTRING({lon} {lat},{lon + dx} {lat + dy})"
        rows.append((number, line, name))
    with connection.cursor() as cursor:
        for table, level, value in (
            ("offline_way", ", level2", ", 4"),
            ("offline_barred", "", ""),
        ):
            cursor.executemany(
                f"INSERT INTO {live}.{table} (osm_way_id, node_ids, geometry, name{level})"
                f" VALUES (%s, '{{1,2}}', ST_GeomFromText(%s, 4326), %s{value})",
                rows if table == "offline_way" else rows[::7],
            )
            cursor.execute(f"ANALYZE {live}.{table}")
    return live


def by_name_and_box(schema, corner, reach_km) -> list[tuple]:
    """The crossings by the names' patterns and the box alone, with no index's words."""
    _, params = street_corners._sql(corner, HERE, reach_km)
    ways = " UNION ALL ".join(
        f"SELECT name, geometry FROM {schema}.{table} WHERE name ~* %({{0}})s AND geometry &&"
        " ST_MakeEnvelope(%(west)s, %(south)s, %(east)s, %(north)s, 4326)"
        for table in ("offline_way", "offline_barred")
    )
    query = street_corners._QUERY.format(first=ways.format("first"), second=ways.format("second"))
    with connection.cursor() as cursor:
        cursor.execute(query, params)
        return sorted(cursor.fetchall())


SEARCHES = [
    *("14th and U", "Fourteenth St at U St", "North and 14th St", "North Capitol St & 14th"),
    *("South U and Capitol", "O'Brien Rd and U", "\u00c9cole and 14th", "North 14th and U NW"),
]


@db
def test_a_crossing_is_the_same_with_the_names_index_and_without(town) -> None:
    corners = [street_corners.asked(q) for q in SEARCHES]
    truth = [[by_name_and_box(town, c, km) for km in street_corners.REACH_KM] for c in corners]
    assert all(far and near != far for near, far in truth)

    def read() -> list:
        return [
            [sorted(street_corners._read(c, HERE, km, 60_000)) for km in street_corners.REACH_KM]
            for c in corners
        ]

    assert read() == truth
    drop_corner_indexes(town)
    assert read() == truth


@db
def test_a_crossing_search_fetches_no_other_road_of_the_box(town, monkeypatch) -> None:
    corner = street_corners.asked("14th and U")
    sql = street_corners._sql
    monkeypatch.setattr(
        street_corners,
        "_sql",
        lambda *a: (f"EXPLAIN (ANALYZE, FORMAT JSON) {sql(*a)[0]}", sql(*a)[1]),
    )
    ((plan,),) = street_corners._read(corner, HERE, 6, 60_000)
    plan = json.loads(plan) if isinstance(plan, str) else plan

    def nodes(node):
        yield node
        for child in node.get("Plans", ()):
            yield from nodes(child)

    scans = [n for n in nodes(plan[0]["Plan"]) if n.get("Relation Name", "").startswith("offline_")]
    assert len(scans) == 4
    assert {n["Index Name"] for n in scans} == set(CORNER_INDEXES)
    fetched = sum(n["Actual Rows"] + n.get("Rows Removed by Filter", 0) for n in scans)
    with connection.cursor() as cursor:
        cursor.execute(
            f"SELECT count(*), count(*) FILTER (WHERE name ~* %(first)s OR name ~* %(second)s)"
            f" FROM {town}.offline_way WHERE geometry &&"
            " ST_MakeEnvelope(%(west)s, %(south)s, %(east)s, %(north)s, 4326)",
            sql(corner, HERE, 6)[1],
        )
        in_box, named = cursor.fetchone()
    # Those so named, and a few more just outside it or that only start alike ("U-Turn").
    assert named < fetched < 2.5 * named < in_box / 3


def corner_indexes(schema) -> dict[str, bool]:
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT c.relname, i.indisvalid FROM pg_index i JOIN pg_class c ON c.oid = i.indexrelid"
            " WHERE c.relnamespace = %s::regnamespace AND c.relname = ANY(%s)",
            [schema, list(CORNER_INDEXES)],
        )
        return dict(cursor.fetchall())


@db
def test_a_live_map_from_before_the_names_index_is_given_it(segment_schemas) -> None:
    live, _ = segment_schemas
    whole = dict.fromkeys(CORNER_INDEXES, True)
    assert corner_indexes(live) == whole
    drop_corner_indexes(live)
    call_command("ensure_live_indexes", stdout=io.StringIO())
    assert corner_indexes(live) == whole
    # One whose build was cut short is built again; the other is left alone.
    broken, fine = CORNER_INDEXES
    with connection.cursor() as cursor:
        cursor.execute(
            "UPDATE pg_index SET indisvalid = false WHERE indexrelid = %s::regclass",
            [f"{live}.{broken}"],
        )
    call_command("ensure_live_indexes", stdout=(out := io.StringIO()))
    assert corner_indexes(live) == whole
    assert (
        f"built {live}.{broken}" in out.getvalue() and f"{live}.{fine} is there" in out.getvalue()
    )


@db
def test_the_names_index_waits_for_a_live_map(segment_schemas) -> None:
    live, _ = segment_schemas
    with transaction.atomic(), connection.cursor() as cursor:
        cursor.execute(f"DROP SCHEMA {live} CASCADE")
    call_command("ensure_live_indexes", stdout=(out := io.StringIO()))
    assert out.getvalue().count("is not there yet") == 2
