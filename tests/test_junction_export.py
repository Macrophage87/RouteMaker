"""The junction raters' input from the live map (routemaker.junction_items, core.junction_export;
the owner, 2026-12-19: rate the new map areas' junctions through the API)."""

from __future__ import annotations

import gzip
import json

import pytest
from django.db import connection

from core import junction_export as je
from routemaker import junction_items as ji

db = pytest.mark.django_db(transaction=True)

# About 11 m a ten-thousandth of a degree of latitude; longitude at 39 N about 8.6 m.
LAT = 39.0
LON = -77.0


def at(east_m: float, north_m: float) -> tuple[float, float]:
    return (LON + east_m / 86_500, LAT + north_m / 110_540)


def way(wid, nodes, places, rideable=True, **tags):
    return ji.Way(wid, nodes, [at(*p) for p in places], tags, rideable)


def crossing(name_a="Big Rd", cls_a="primary", name_b="Elm St", cls_b="residential"):
    """Big Rd west to east through node 2, Elm St south to north through it."""
    return [
        way(1, [1, 2, 3], [(-100, 0), (0, 0), (100, 0)], highway=cls_a, name=name_a),
        way(2, [4, 2, 5], [(0, -100), (0, 0), (0, 100)], highway=cls_b, name=name_b),
    ]


def items(ways, tags=None):
    tags = tags or {}
    found = ji.junction_nodes(ways)
    return [ji.item_of(g, found, tags) for g in ji.group(found, tags, ways)]


def test_a_crossing_is_one_junction_of_four_legs():
    (item,) = items(crossing())
    assert item["id"] == "j2"
    assert sorted(leg["leg"] for leg in item["legs"]) == ["big rd", "big rd", "elm st", "elm st"]
    assert sorted(a["bearing"] for leg in item["legs"] for a in leg["arms"]) == [0, 90, 180, 270]
    assert item["flags"]["major_road"] and not item["flags"]["complex"]
    assert item["car_legs_count"] == 4


def test_a_bend_in_one_way_is_no_junction():
    assert items([way(1, [1, 2, 3], [(-50, 0), (0, 0), (0, 50)], highway="residential")]) == []


def test_a_divided_roads_carriageways_are_one_junction_with_divided_legs():
    ways = [
        way(10, [1, 2, 3], [(-100, 0), (0, 0), (100, 0)], highway="primary", name="Big Rd",
            oneway="yes"),
        way(11, [6, 5, 4], [(100, 20), (0, 20), (-100, 20)], highway="primary", name="Big Rd",
            oneway="yes"),
        way(12, [7, 2, 5, 8], [(0, -100), (0, 0), (0, 20), (0, 120)], highway="residential",
            name="Elm St"),
    ]  # fmt: skip
    (item,) = items(ways)
    assert item["osm_nodes"] == [2, 5]
    big = [leg for leg in item["legs"] if leg["leg"] == "big rd"]
    assert len(big) == 2 and all(leg["divided"] for leg in big)
    # The stretch of Elm St between the carriageways is inside the junction, no arm.
    assert len([a for leg in item["legs"] for a in leg["arms"] if a["osm_way"] == 12]) == 2


def test_driveways_never_chain_two_intersections_a_block_apart():
    ways = [
        way(1, [1, 2, 10, 11, 12, 3, 9], [(-100, 0), (0, 0), (25, 0), (50, 0), (75, 0), (100, 0),
            (200, 0)], highway="secondary", name="Main St"),
        way(2, [4, 2, 5], [(0, -100), (0, 0), (0, 100)], highway="residential", name="A St"),
        way(3, [6, 3, 7], [(100, -100), (100, 0), (100, 100)], highway="residential", name="B St"),
        way(20, [10, 20], [(25, 0), (25, 30)], highway="service", service="driveway"),
        way(21, [11, 21], [(50, 0), (50, 30)], highway="service", service="driveway"),
        way(22, [12, 22], [(75, 0), (75, 30)], highway="service", service="driveway"),
    ]  # fmt: skip
    found = items(ways)
    ids = [i["id"] for i in found]
    assert "j2" in ids and "j3" in ids
    assert not any({2, 3} <= set(i["osm_nodes"]) for i in found)


def test_a_ramp_meeting_a_surface_road_is_seen_though_no_bike_may_ride_it():
    ways = [
        way(1, [1, 2, 3], [(-100, 0), (0, 0), (100, 0)], highway="primary", name="Big Rd"),
        way(9, [2, 8], [(0, 0), (60, -60)], rideable=False, highway="motorway_link",
            oneway="yes"),
    ]  # fmt: skip
    (item,) = items(ways)
    assert item["flags"]["ramp_meets_surface"] and item["flags"]["complex"]
    ramp = next(a for leg in item["legs"] for a in leg["arms"] if a["osm_way"] == 9)
    assert ramp["open_to_bikes"] is False and ramp["direction"] == "out"


def test_control_and_approach_tags_are_read_from_the_nodes():
    ways = [
        way(1, [1, 6, 2, 3], [(-100, 0), (-10, 0), (0, 0), (100, 0)], highway="primary",
            name="Big Rd"),
        way(2, [4, 2, 5], [(0, -100), (0, 0), (0, 100)], highway="residential", name="Elm St"),
    ]  # fmt: skip
    tags = {6: {"highway": "stop", "direction": "forward"}}
    (item,) = items(ways, tags)
    west = next(a for leg in item["legs"] for a in leg["arms"] if a["bearing"] == 270)
    assert west["approach_tags"] == {"highway": "stop", "direction": "forward"}
    assert ji.control_tagged(item) == "stop"
    (signal,) = items(crossing(), {2: {"highway": "traffic_signals"}})
    assert signal["control"]["traffic_signals"] and ji.control_tagged(signal) == "signal"


def approach(*, far=(100, 0), up=20, **light):
    """Elm St meeting Big Rd at node 2, and a light `up` metres up Big Rd's east approach."""
    ways = [
        way(1, [1, 2, 6, 3], [(-100, 0), (0, 0), (up, 0), far], highway="primary", name="Big Rd"),
        way(2, [4, 2, 5], [(0, -100), (0, 0), (0, 100)], highway="residential", name="Elm St"),
    ]
    return ways, {6: {"highway": "traffic_signals", **light}}


def signal_at(ways, tags, node=2):
    (item,) = [i for i in items(ways, tags) if node in i["osm_nodes"]]
    return item["control"]["traffic_signals"]


def test_a_signal_on_the_stop_line_is_the_junctions():
    # McKnight Rd, 2026-12-28: the lights are on the approaches, 9 to 24 m from the junction.
    assert signal_at(*approach())
    # Big Rd runs east through 2, then 6: traffic toward 2 goes against the way.
    assert signal_at(*approach(**{"traffic_signals:direction": "backward"}))
    assert not signal_at(*approach(**{"traffic_signals:direction": "forward"}))
    ways, tags = approach()
    ways[0].tags["oneway"] = "yes"  # leaving the junction there
    assert not signal_at(ways, tags)


def test_a_neighboring_junctions_signal_is_not_this_ones():
    def k_st(x):
        return way(3, [7, 3, 8], [(x, -100), (x, 0), (x, 100)], highway="residential", name="K St")

    # The light is 25 m from Elm St and 8 m from K St: K St's.
    ways, tags = approach(up=25, far=(33, 0))
    ways.append(k_st(33))
    assert not signal_at(ways, tags)
    assert signal_at(ways, tags, node=3)
    # 20 m from one and 22 m from the other, it could be either's: neither is read as having a
    # signal, unless OSM says which way it faces.
    ways, tags = approach(far=(42, 0))
    ways.append(k_st(42))
    assert not signal_at(ways, tags) and not signal_at(ways, tags, node=3)
    tags[6]["traffic_signals:direction"] = "backward"
    assert signal_at(ways, tags) and not signal_at(ways, tags, node=3)
    ways, tags = approach(far=(35, 0))
    ways.append(k_st(35))
    # The same where Big Rd runs on to K St as another way.
    ways[0] = way(1, [1, 2, 6], [(-100, 0), (0, 0), (20, 0)], highway="primary", name="Big Rd")
    ways.append(way(9, [6, 3], [(20, 0), (35, 0)], highway="primary", name="Big Rd"))
    assert not signal_at(ways, tags)
    # A signal past another road's junction is not read, however near.
    assert not signal_at(
        [
            way(1, [1, 2, 3, 6], [(-100, 0), (0, 0), (15, 0), (25, 0)], highway="primary",
                name="Big Rd"),
            way(2, [4, 2], [(0, -100), (0, 0)], highway="service"),
            way(3, [7, 3], [(15, -100), (15, 0)], highway="service"),
        ],
        tags,
    )  # fmt: skip


def test_an_alleys_mouth_takes_only_a_light_that_faces_it():
    def alley(**light):
        ways, tags = approach(**light)
        ways[1] = way(2, [4, 2], [(0, -100), (0, 0)], highway="service", service="alley")
        return signal_at(ways, tags)

    assert not alley()
    assert alley(**{"traffic_signals:direction": "backward"})


def test_a_flashing_light_is_a_beacon_not_a_signal():
    # White Chapel Rd at Mary Ball Rd, 2026-12-28 (node 215770751).
    blinker = {"highway": "traffic_signals", "traffic_signals": "blinker"}
    ways = crossing()
    ways[0].live = {2: {"level": 3.5, "lanes_each_way": 1, "speed_mph": 45, "count": 6000}}
    (item,) = items(ways, {2: blinker})
    assert item["control"]["traffic_signals"] is False
    assert item["control"]["flashing_beacon_within_30m"] is True
    assert ji.control_tagged(item) != "signal"
    assert item["gap_wait_s"]  # a rider still waits for a gap
    (plain,) = items(crossing(), {2: {**blinker, "traffic_signals": "signal"}})
    assert plain["control"]["traffic_signals"] is True
    assert plain["control"]["flashing_beacon_within_30m"] is False


def interchange(**bridge):
    """US 30 east to west over Edna Rd, and a ramp in two short ways from one to the other."""
    return [
        way(1, [1, 2, 3], [(-200, 0), (50, 0), (100, 0)], highway="trunk", name="US 30"),
        way(2, [3, 4], [(100, 0), (300, 0)], highway="trunk", name="US 30"),
        way(3, [5, 6, 7], [(0, -200), (0, -40), (0, 200)], highway="tertiary", name="Edna Rd"),
        way(4, [2, 8], [(50, 0), (20, -30)], highway="trunk_link", oneway="yes"),
        way(5, [8, 6], [(20, -30), (0, -40)], highway="trunk_link"),
        way(6, [8, 9], [(20, -30), (60, -80)], highway="trunk_link", oneway="yes"),
    ]


def test_roads_at_different_levels_are_not_one_junction():
    # Edna Rd under US 30, 2026-12-28: joined by the ramps between them, end to end.
    ways = interchange()
    ways[0].tags |= {"bridge": "yes", "layer": "1"}
    found = items(ways)
    for item in found:
        names = {leg["leg"] for leg in item["legs"]}
        assert not {"us 30", "edna rd"} <= names
    # The ramps' meeting goes with the nearer road.
    assert [6, 8] in [i["osm_nodes"] for i in found]


def test_a_bridge_way_of_its_own_still_carries_the_road():
    ways = interchange()
    ways[0] = way(1, [1, 10], [(-200, 0), (-20, 0)], highway="trunk", name="US 30")
    ways += [
        way(7, [10, 11], [(-20, 0), (20, 0)], highway="trunk", name="Smith Bridge", bridge="yes"),
        way(8, [11, 2, 3], [(20, 0), (50, 0), (100, 0)], highway="trunk", name="US 30"),
    ]
    assert not any({2, 6} <= set(i["osm_nodes"]) for i in items(ways))


def test_a_link_straight_from_one_road_to_the_other_still_joins_them():
    ways = interchange()[:3]
    ways[0].tags |= {"bridge": "yes"}
    ways.append(way(4, [2, 6], [(30, 0), (0, -40)], highway="trunk_link", oneway="yes"))
    ways[0].coords[1] = at(30, 0)
    assert any({2, 6} <= set(i["osm_nodes"]) for i in items(ways))


def test_live_facts_reach_the_arm_and_the_gap_wait():
    ways = crossing()
    ways[0].live = {
        2: {
            "level": 3.5,
            "lanes_each_way": 2,
            "speed_mph": 40,
            "count": 20000,
            "count_source": "vdot",
            "facility": "none",
            "speed_source": "posted",
        }
    }
    ways[1].live = {2: {"level": 1.5, "facility": "none"}}  # fmt: skip
    (item,) = items(ways, {4: {"highway": "stop"}, 5: {"highway": "stop"}})
    big = next(a for leg in item["legs"] for a in leg["arms"] if a["osm_way"] == 1)
    assert (big["level"], big["through_lanes_each_way"], big["aadt"]) == (3.5, 2, 20000)
    assert item["gap_wait_s"] and item["gap_wait_s"] > 10
    assert "aadt_estimate" not in big


def test_an_estimate_is_its_own_field_never_the_count_nor_the_gap_wait():
    def arm(live):
        ways = crossing()
        ways[0].live = {2: {"level": 3.5, "lanes_each_way": 1, "speed_mph": 35, **live}}
        (item,) = items(ways, {4: {"highway": "stop"}, 5: {"highway": "stop"}})
        found = next(a for leg in item["legs"] for a in leg["arms"] if a["osm_way"] == 1)
        return item["gap_wait_s"], found

    estimate = {"aadt": 9000, "low": 4000, "high": 15000, "source": "census", "maryland": True}
    wait, big = arm({"count_estimate": estimate})
    assert big["aadt"] is None and big["aadt_source"] is None
    assert big["aadt_estimate"] == {"aadt": 9000, "low": 4000, "high": 15000, "source": "census"}
    assert wait == arm({})[0]
    assert "aadt_estimate" not in arm({"count": 500, "count_estimate": estimate})[1]


# --- From the live map ------------------------------------------------------------------------


def _offline(schema, wid, nodes, places, name=None):
    line = "LINESTRING(" + ",".join(f"{x} {y}" for x, y in (at(*p) for p in places)) + ")"
    with connection.cursor() as cursor:
        cursor.execute(
            f"INSERT INTO {schema}.offline_way (osm_way_id, node_ids, geometry, level2, name) "
            "VALUES (%s, %s, ST_GeomFromText(%s, 4326), 4, %s)",
            [wid, nodes, line, name],
        )


def _segment(schema, wid, places, tier, **columns):
    names = ["osm_way_id", "ordinal", "stress_tier", "stress_rule", *columns]
    line = "LINESTRING(" + ",".join(f"{x} {y}" for x, y in (at(*p) for p in places)) + ")"
    with connection.cursor() as cursor:
        cursor.execute(
            f"INSERT INTO {schema}.segment ({', '.join(names)}, geometry) VALUES "
            f"({', '.join(['%s'] * len(names))}, ST_GeomFromText(%s, 4326))",
            [wid, 0, tier, "test", *columns.values(), line],
        )


@db
def test_the_live_map_export_writes_items_and_nodes(segment_schemas, tmp_path):
    schema, _ = segment_schemas
    _offline(schema, 1, [1, 2, 3], [(-100, 0), (0, 0), (100, 0)], "Big Rd")
    _offline(schema, 2, [4, 2, 5], [(0, -100), (0, 0), (0, 100)], "Elm St")
    _segment(schema, 1, [(-100, 0), (100, 0)], 3, road_lanes=2, volume_aadt=15000,
             road_speed_mph=35)  # fmt: skip
    _segment(schema, 2, [(0, -100), (0, 100)], 1, stress_half=True)
    je.temp_tables()
    with connection.cursor() as cursor:
        cursor.execute(
            "INSERT INTO je_way VALUES (1, %s), (2, %s)",
            [json.dumps({"highway": "primary", "name": "Big Rd", "maxspeed": "35 mph"}),
             json.dumps({"highway": "residential", "name": "Elm St"})],
        )  # fmt: skip
        cursor.execute("INSERT INTO je_node VALUES (4, %s)", [json.dumps({"highway": "stop"})])
    box = (LON - 0.01, LAT - 0.01, LON + 0.01, LAT + 0.01)
    counts = je.export(tmp_path, [box], je.Placer(), say=lambda _: None)
    assert counts["junctions"] == 1
    with gzip.open(tmp_path / "items.jsonl.gz", "rt") as lines:
        (item,) = [json.loads(line) for line in lines]
    big = next(a for leg in item["legs"] for a in leg["arms"] if a["osm_way"] == 1)
    elm = next(a for leg in item["legs"] for a in leg["arms"] if a["osm_way"] == 2)
    assert (big["class"], big["level"], big["through_lanes_each_way"], big["aadt"]) == (
        "primary", 3.0, 2, 15000,
    )  # fmt: skip
    assert big["speed_mph"] == 35 and big["speed_source"] == "posted"
    assert elm["level"] == 1.5
    assert "node_places" not in item
    nodes = (tmp_path / "junction-nodes.tsv").read_text().splitlines()
    assert nodes[0] == "junction\tnode\tlon\tlat" and nodes[1].startswith("j2\t2\t")


@db
def test_the_rated_export_is_the_raters_own_junctions_with_their_levels(
    segment_schemas, tmp_path, monkeypatch
):
    """What the rating model learns from: never its own estimates, nor a rating whose road facts
    have changed since."""
    from django.contrib.gis.geos import Point

    from core.models import JunctionRatedFacts, JunctionRater

    monkeypatch.setattr(je, "RATED_ONE_IN", 1)
    schema, _ = segment_schemas
    _offline(schema, 1, [1, 2, 3], [(-100, 0), (0, 0), (100, 0)], "Big Rd")
    _offline(schema, 2, [4, 2, 5], [(0, -100), (0, 0), (0, 100)], "Elm St")
    je.temp_tables()
    box = (LON - 0.01, LAT - 0.01, LON + 0.01, LAT + 0.01)

    def found() -> list[dict]:
        out = tmp_path / "rated-junctions.jsonl.gz"
        out.unlink(missing_ok=True)
        if not je.export_rated(tmp_path, [box], say=lambda _: None):
            assert not out.exists()
            return []
        with gzip.open(out, "rt") as lines:
            return [json.loads(line) for line in lines]

    def unrated() -> int:
        return je.export(tmp_path, [box], je.Placer(), True, say=lambda _: None)["junctions"]

    row = JunctionRater.objects.create(
        junction="j2", node=2, location=Point(LON, LAT, srid=4326), cross_stress=3.5, by_model=True
    )
    assert found() == [] and unrated() == 1
    row.by_model = False
    row.save()
    (item,) = found()
    assert item["id"] == "j2" and item["answer"] == {"cross": 3.5, "left": None}
    assert "node_places" not in item and unrated() == 0
    JunctionRatedFacts.objects.create(junction="j2", facts={}, changed="speed 25 to 35")
    assert found() == [] and unrated() == 0


def test_tiles_cover_each_cell_once():
    tiles = je.tiles([(-77.06, 38.9, -77.0, 38.96), (-77.04, 38.9, -77.0, 38.94)])
    assert len(tiles) == len(set(tiles)) == 4


OSM = """<?xml version='1.0' encoding='UTF-8'?>
<osm version="0.6">
  <node id="1" lat="39.0" lon="-77.001"/>
  <node id="2" lat="39.0" lon="-77.0"><tag k="highway" v="traffic_signals"/></node>
  <node id="3" lat="39.0" lon="-76.999"/>
  <node id="8" lat="38.9995" lon="-76.9995"/>
  <way id="1"><nd ref="1"/><nd ref="2"/><nd ref="3"/>
    <tag k="highway" v="primary"/><tag k="name" v="Big Rd"/><tag k="surface" v="asphalt"/></way>
  <way id="9"><nd ref="2"/><nd ref="8"/><tag k="highway" v="motorway_link"/></way>
  <way id="7"><nd ref="1"/><nd ref="3"/><tag k="building" v="yes"/></way>
  <relation id="5"><member type="way" ref="1" role="from"/><member type="node" ref="2" role="via"/>
    <member type="way" ref="9" role="to"/>
    <tag k="type" v="restriction"/><tag k="restriction" v="no_right_turn"/></relation>
</osm>
"""


@db
def test_the_extract_is_read_into_the_runs_tables(tmp_path):
    path = tmp_path / "tiny.osm"
    path.write_text(OSM)
    counts = je.load_extract(path)
    assert counts == {"ways": 2, "nodes": 1, "turn restrictions": 1, "car-only ways": 1}
    with connection.cursor() as cursor:
        cursor.execute("SELECT way, tags FROM je_way ORDER BY way")
        ways = {w: je._json(t) for w, t in cursor.fetchall()}
        cursor.execute("SELECT node, tags FROM je_node")
        nodes = {n: je._json(t) for n, t in cursor.fetchall()}
        cursor.execute("SELECT way, node_ids, ST_NPoints(geometry) FROM je_car")
        car = cursor.fetchall()
        cursor.execute("SELECT from_way, to_way FROM je_turn")
        turns = cursor.fetchall()
    # Only the tags the raters read are kept.
    assert ways[1] == {"highway": "primary", "name": "Big Rd"}
    assert nodes == {2: {"highway": "traffic_signals"}}
    assert car == [(9, [2, 8], 2)]
    assert turns == [(1, 9)]


@db
def test_a_whole_number_coordinate_is_read_like_any_other(segment_schemas):
    # The 2026-12-20 run stopped on a node at a whole-number longitude or latitude: an int
    # beside floats made a mixed list the database driver refuses.
    schema, _ = segment_schemas
    _segment(schema, 1, [(-100, 0), (100, 0)], 3)
    way = ji.Way(id=1, nodes=[2], coords=[(-77, 39)], tags={"highway": "primary"})
    other = ji.Way(id=1, nodes=[3], coords=[(LON, LAT)], tags={"highway": "primary"})
    je.live_pieces(schema, [(2, way, (-77, 39)), (3, other, (LON, LAT))])
    assert way.live[2]["level"] == 3.0


def test_the_command_takes_several_areas_and_names_the_one_it_lacks(settings, tmp_path):
    from django.core.management import call_command
    from django.core.management.base import CommandError

    pbf = tmp_path / "x.osm.pbf"
    pbf.touch()
    with pytest.raises(CommandError, match="no map area 'nowhere'"):
        call_command(
            "junction_export", "--pbf", str(pbf), "--out", str(tmp_path / "o"),
            "--area", "dc-baltimore,nowhere",
        )  # fmt: skip
