"""The named places a phone searches with no signal (`pipeline.offline_places`; Go with no signal,
Stephen, 2026-12-03): which are kept, how they are read from the extract, and that each region pack
carries its own. Synthetic places only."""

from __future__ import annotations

import gzip
import json

import osmium
import pytest
from django.db import connection

from pipeline import extract
from pipeline import offline_packs as builder
from pipeline.offline_places import KINDS, OfflinePlace, deduplicated, place_kind
from pipeline.writers import write_offline_places


def test_a_named_place_a_rider_might_ride_to_is_kept_and_nothing_else() -> None:
    assert place_kind({"place": "town", "name": "Luray"}) == "town"
    assert place_kind({"highway": "trailhead", "name": "Old Rag Trailhead"}) == "trailhead"
    assert place_kind({"leisure": "park", "name": "Meridian Hill Park"}) == "park"
    assert place_kind({"railway": "station", "name": "Union Station"}) == "station"
    assert place_kind({"amenity": "cafe", "name": "Corner Cafe"}) == "food"
    assert place_kind({"shop": "bicycle", "name": "Spokes"}) == "bike", (
        "a bike shop before any shop"
    )
    assert place_kind({"shop": "convenience", "name": "Corner Store"}) == "shop"
    assert place_kind({"tourism": "viewpoint", "name": "Overlook"}) == "sight"
    assert place_kind({"natural": "peak", "name": "Hawksbill"}) == "peak"
    assert place_kind({"amenity": "library", "name": "Main Library"}) == "place"
    # A gas station is a branch, not a landmark (Stephen, 2026-12-29); one with a shop is a shop.
    assert place_kind({"amenity": "fuel", "name": "Corner Gas"}) == "fuel"
    assert place_kind({"amenity": "fuel", "shop": "convenience", "name": "Corner Gas"}) == "shop"
    assert KINDS[-1] == "fuel", "older maps' numbers stay as they are"
    # No name, a name that is a sentence, or nothing to ride to: not kept.
    assert place_kind({"amenity": "cafe"}) is None
    assert place_kind({"amenity": "cafe", "name": "x" * 81}) is None
    assert place_kind({"building": "yes", "name": "Some Building"}) is None
    assert place_kind({"highway": "residential", "name": "K Street"}) is None
    assert set(KINDS) >= {
        "town",
        "park",
        "trailhead",
        "station",
        "food",
        "shop",
        "bike",
        "sight",
        "place",
        "peak",
    }


def test_one_of_a_name_and_kind_in_a_cell_but_two_far_apart() -> None:
    places = [
        OfflinePlace("Meridian Hill Park", "park", -77.0358, 38.9213),
        OfflinePlace("meridian hill park", "park", -77.0359, 38.9214),
        OfflinePlace("Meridian Hill Park", "sight", -77.0358, 38.9213),
        OfflinePlace("Corner Cafe", "food", -77.0, 38.9),
        OfflinePlace("Corner Cafe", "food", -76.6, 39.3),
    ]
    kept = deduplicated(places)
    assert [(p.name, p.kind) for p in kept] == [
        ("Meridian Hill Park", "park"),
        ("Meridian Hill Park", "sight"),
        ("Corner Cafe", "food"),
        ("Corner Cafe", "food"),
    ]


def test_places_are_read_in_the_ways_node_pass_nodes_and_closed_ways(tmp_path) -> None:
    source = tmp_path / "places.osm.pbf"
    writer = osmium.SimpleWriter(str(source))
    try:
        node = osmium.osm.mutable.Node
        writer.add_node(node(id=1, location=(-77.03, 38.90), tags={}, version=1))
        writer.add_node(node(id=2, location=(-77.02, 38.90), tags={}, version=1))
        writer.add_node(
            node(
                id=3,
                location=(-77.025, 38.91),
                tags={"amenity": "cafe", "name": "Corner Cafe"},
                version=1,
            )
        )
        writer.add_node(
            node(id=4, location=(-77.025, 38.905), tags={"amenity": "bench"}, version=1)
        )
        for i, (lon, lat) in enumerate(
            [(-77.04, 38.92), (-77.03, 38.92), (-77.03, 38.93), (-77.04, 38.93)], start=10
        ):
            writer.add_node(node(id=i, location=(lon, lat), tags={}, version=1))
        way = osmium.osm.mutable.Way
        writer.add_way(
            way(
                id=100, nodes=[1, 2], tags={"highway": "residential", "name": "K Street"}, version=1
            )
        )
        writer.add_way(
            way(
                id=101,
                nodes=[10, 11, 12, 13, 10],
                tags={"leisure": "park", "name": "Square Park"},
                version=1,
            )
        )
        writer.add_way(
            way(
                id=102,
                nodes=[10, 11, 12, 13, 10],
                tags={"building": "yes", "name": "Hall"},
                version=1,
            )
        )
    finally:
        writer.close()
    places: list[OfflinePlace] = []
    ways = extract.read_ways(source, places=places)
    assert [w.osm_id for w in ways] == [100], "only highways are ways"
    assert sorted((p.name, p.kind) for p in places) == [
        ("Corner Cafe", "food"),
        ("Square Park", "park"),
    ]
    park = next(p for p in places if p.name == "Square Park")
    assert (round(park.lon, 4), round(park.lat, 4)) == (-77.04, 38.92), "at its first node"
    # Not asked for: none read, and the ways the same.
    assert [w.osm_id for w in extract.read_ways(source)] == [100]


SCHEMA = "offline_place_test"


@pytest.mark.django_db(transaction=True)
def test_each_square_carries_its_own_places_and_an_older_map_none(tmp_path) -> None:
    from pipeline.schema import SEGMENT_DDL

    with connection.cursor() as cursor:
        cursor.execute(f"DROP SCHEMA IF EXISTS {SCHEMA} CASCADE")
        cursor.execute(f"CREATE SCHEMA {SCHEMA}")
        # The rebuild's own DDL for the two tables the squares are cut from.
        ddl = SEGMENT_DDL.format(schema=SCHEMA, overview="true")
        for statement in ddl.split(";"):
            if "offline_way (" in statement or "offline_place (" in statement:
                cursor.execute(statement[statement.index("CREATE TABLE") :])
    try:
        assert (
            write_offline_places(
                SCHEMA,
                [
                    OfflinePlace("Corner Cafe", "food", -77.03, 38.90),
                    OfflinePlace("Inner Harbor", "sight", -76.61, 39.28),
                ],
            )
            == 2
        )
        # A place is carried only beside a road.
        with connection.cursor() as cursor:
            cursor.execute(
                f"INSERT INTO {SCHEMA}.offline_way (osm_way_id, node_ids, geometry, level2) VALUES"
                " (1, '{1,2}', ST_GeomFromText('LINESTRING(-77.03 38.9, -77.02 38.9)', 4326), 2),"
                " (2, '{3,4}', ST_GeomFromText('LINESTRING(-76.6 39.3, -76.61 39.3)', 4326), 2)"
            )

        def places(build: str) -> dict[str, list]:
            found = builder.build_packs(SCHEMA, tmp_path / "offline-packs", build)
            carried = {}
            for square in found["squares"]:
                file = tmp_path / "offline-packs" / found["dir"] / f"sq-{square}.json.gz"
                graph = json.loads(gzip.decompress(file.read_bytes()))
                assert graph["place_kinds"] == list(KINDS)
                carried[square] = [(p[0], KINDS[p[1]]) for p in graph["places"]]
            return carried

        assert places("20261203T000000Z") == {
            "-309_155": [("Corner Cafe", "food")],
            "-307_157": [("Inner Harbor", "sight")],
        }
        # A map built before the table: squares carry no places, and are still cut.
        with connection.cursor() as cursor:
            cursor.execute(f"DROP TABLE {SCHEMA}.offline_place")
        assert places("20261203T010000Z") == {"-309_155": [], "-307_157": []}
    finally:
        with connection.cursor() as cursor:
            cursor.execute(f"DROP SCHEMA IF EXISTS {SCHEMA} CASCADE")
