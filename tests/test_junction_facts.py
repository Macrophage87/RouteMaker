"""GET /api/junctions/facts: what a rated junction's rating rests on (the owner, 2026-12-09:
"The junction dots should have the known input data similar to how we show data on roadways
and should state where things are inferred").

Against a real live segment table and real `JunctionRater` rows; the router's `/locate` is
replaced at `core.segment_info.locate_edges`, as the road panel's tests do.
"""

from __future__ import annotations

import pytest
from django.contrib.gis.geos import Point
from test_segment_info_api import east, edge, fresh_client, insert, north, router  # noqa: F401

db = pytest.mark.django_db

FACTS = "/api/junctions/facts"
PANEL = "/api/segment-info"
# A junction near Dupont Circle, roughly.
NODE = (-77.0434, 38.9125)


def rater(junction="j1", node=1, at=NODE, control="signal", **levels):
    from core.models import JunctionRater

    return JunctionRater.objects.create(
        junction=junction,
        node=node,
        location=Point(*at, srid=4326),
        control=control,
        cross_stress=levels.get("cross", 3.0),
        left_stress=levels.get("left"),
        along_stress=levels.get("along", 1.0),
    )


def get(client, at=NODE):
    return client.get(FACTS, {"lon": at[0], "lat": at[1]}, **fresh_client())


@db
@pytest.mark.parametrize(
    "by_model, word", [(False, " Rated "), (True, " Estimated by our trained")]
)
def test_the_card_says_when_a_level_is_the_models_estimate(
    client, segment_schemas, by_model, word
) -> None:
    row = rater()
    row.by_model = by_model
    row.save()
    said = get(client).json()["assumed"]
    assert word in said
    # The model gives no waits.
    assert ("Waits are the raters' estimates." in said) is not by_model


def lines(road) -> list[str]:
    return [
        f"{f['label']}: {f['value']}" + (", estimated" if f["kind"] == "estimated" else "")
        for f in road["facts"]
    ]


@db
def test_a_signal_with_a_counted_main_road_and_an_uncounted_side_street(
    client,
    segment_schemas,
    router,  # noqa: F811
) -> None:
    live, _ = segment_schemas
    rater()
    # The main road, split at the junction: one line for both halves.
    insert(
        live,
        101,
        [east(NODE, -100), NODE],
        stress_tier=3,
        volume_source="ddot",
        volume_aadt=18400,
        volume_year=2024,
        road_speed_mph=30,
        road_lanes=2,
        attr_sources={"maxspeed": "dc-roadway-block", "lanes": "osm"},
    )
    insert(
        live,
        102,
        [NODE, east(NODE, 100)],
        stress_tier=3,
        volume_source="ddot",
        volume_aadt=18400,
        volume_year=2024,
        road_speed_mph=30,
        road_lanes=2,
        attr_sources={"maxspeed": "dc-roadway-block", "lanes": "osm"},
    )
    # The side street: nothing posted or counted.
    insert(
        live,
        103,
        [NODE, north(NODE, 100)],
        stress_tier=1,
        stress_rule="mixed traffic, 25 mph, single lane",
        stress_assumed=["maxspeed", "lanes"],
        road_default_speed_mph=25,
    )
    # A sidewalk beside it, which the raters were not given: left out.
    insert(live, 104, [NODE, north(NODE, -100)], stress_tier=4, map_class="hidden")
    # A road a block away: left out.
    insert(live, 105, [north(NODE, 60), east(north(NODE, 60), 100)], stress_tier=4)
    router.answers = {
        "bicycle": [
            edge(101, "Connecticut Avenue Northwest"),
            edge(102, "Connecticut Avenue Northwest"),
            edge(103, "R Street Northwest", classification="residential"),
        ]
    }
    response = get(client, east(NODE, 6))
    assert response.status_code == 200
    assert response["Cache-Control"] == "private, max-age=300"
    body = response.json()
    assert body["found"] is True
    assert body["control"]["value"] == "Traffic signal"
    assert body["control"]["kind"] == "record"
    assert [(r["name"], r["level"]) for r in body["roads"]] == [
        ("Connecticut Avenue Northwest", "LTS 3"),
        ("R Street Northwest", "LTS 1"),
    ]
    main, side = body["roads"]
    # The main road leaves west and east, the side street north.
    assert sorted(main["arms"]) == [90, 270]
    assert side["arms"] == [0]
    assert lines(main) == [
        "Speed limit: 30 mph (48 km/h), posted",
        "Traffic: 18,400 vehicles a day",
        "Through lanes: 2 each way",
    ]
    assert lines(side) == [
        "Speed limit: 25 mph (40 km/h), estimated",
        "Traffic: Not counted, estimated",
        "Through lanes: 1 each way, estimated",
    ]
    # Control and the six road inputs: four from records.
    assert body["evidence"]["words"] == "Some evidence: 4 of 7 from records"
    assert "signal timing" in body["assumed"]
    assert "the roads are as the map has them now" in body["assumed"]
    assert body["rated"]


@db
def test_no_control_mapped_is_said_as_an_estimate(
    client,
    segment_schemas,
    router,  # noqa: F811
) -> None:
    rater(control="none")
    router.down = True
    body = get(client).json()
    assert body["found"] is True
    assert body["control"]["value"] == "None mapped"
    assert body["control"]["kind"] == "estimated"
    assert "no signal or sign" in body["control"]["detail"]
    assert body["roads"] == []


@db
def test_a_divided_roads_nodes_read_the_strongest_control(
    client,
    segment_schemas,
    router,  # noqa: F811
) -> None:
    live, _ = segment_schemas
    rater(node=1, control="none")
    far = north(NODE, 20)
    rater(node=2, at=far, control="stop")
    insert(live, 201, [east(far, -50), far], stress_tier=4, road_lanes=3)
    # The router silent: the road keeps the table's own name for it.
    router.down = True
    body = get(client).json()
    assert body["control"]["value"] == "Stop sign"
    assert [r["name"] for r in body["roads"]] == ["Unnamed Road"]
    assert body["roads"][0]["arms"] == [270]


@db
def test_an_unnamed_way_is_called_what_the_road_panel_calls_it(
    client,
    segment_schemas,
    router,  # noqa: F811
) -> None:
    """The router's `use` tells a track and a footway from a road on both."""
    live, _ = segment_schemas
    rater(control="none")
    # (the way's `use`, the spot its far end is at, a spot on it, its name)
    ways = [
        ("track", north(NODE, 100), north(NODE, 60), "Unnamed Trail"),
        ("footway", east(NODE, 100), east(NODE, 60), "Unnamed Path"),
        ("driveway", north(NODE, -100), north(NODE, -60), "Unnamed Road"),
    ]
    for way, (use, end, _spot, _name) in enumerate(ways, 301):
        insert(live, way, [NODE, end], is_unpaved=use != "footway", facility="none")
    router.answers = {"bicycle": [edge(way, use=w[0]) for way, w in enumerate(ways, 301)]}
    card = get(client).json()
    assert sorted(r["name"] for r in card["roads"]) == sorted(w[3] for w in ways)
    for _use, _end, spot, name in ways:
        panel = client.get(PANEL, {"lon": spot[0], "lat": spot[1]}, **fresh_client()).json()
        assert panel["title"] == name


def arriving(way, heading, stop=True, at=NODE, use="road", car=True):
    """A router edge of `way` ending at the spot, heading `heading`, its stop sign or not."""
    return {
        "edge_info": {"way_id": way, "names": []},
        "edge": {"classification": {"use": use}, "stop_sign": stop, "access": {"car": car}},
        "correlated_lon": at[0],
        "correlated_lat": at[1],
        "percent_along": 1.0,
        "heading": heading,
    }


@db
def test_an_all_way_stop_is_told_from_a_stop_sign(
    client,
    segment_schemas,
    router,  # noqa: F811
) -> None:
    """The owner, 2026-12-11: "intersections should list if it's all way stop, signalled, give
    way, etc." The run tags a stop sign without its approaches: the router says which stop."""
    rater(control="stop")
    four = [arriving(1, 0), arriving(1, 180), arriving(2, 90), arriving(2, 270)]
    # A sidewalk arriving without a sign is not an approach; a road's other edge ending a few
    # metres short of the node is the same approach as its edge at the node.
    sidewalk = arriving(3, 45, stop=False, use="sidewalk", car=False)
    short = arriving(1, 2, stop=False, at=north(NODE, -5))
    router.answers = {"bicycle": [*four, sidewalk, short]}
    body = get(client).json()
    assert body["control"]["value"] == "All-way stop"
    assert body["control"]["kind"] == "record"
    assert body["control_key"] == "all_way_stop"
    # One approach without a sign: a stop sign on the others only.
    router.answers = {"bicycle": [*four[:3], arriving(2, 270, stop=False)]}
    body = get(client).json()
    assert body["control"]["value"] == "Stop sign"
    assert body["control_key"] == "stop"
    # Edges ending a block away are not this node's: two approaches here are too few.
    away = north(NODE, 50)
    router.answers = {"bicycle": [arriving(3, 0, at=away), *four[:2]]}
    assert get(client).json()["control_key"] == "stop"
    # A silent router: the stop sign the run tagged.
    router.down = True
    assert get(client).json()["control_key"] == "stop"


def leaving(way, heading, bicycle=True):
    """A router edge of `way` starting at the node, heading `heading`."""
    return {
        "edge_info": {"way_id": way, "names": []},
        "edge": {"classification": {"use": "road"}, "access": {"bicycle": bicycle, "car": True}},
        "correlated_lon": NODE[0],
        "correlated_lat": NODE[1],
        "percent_along": 0.0,
        "heading": heading,
    }


@db
def test_the_arms_a_bike_may_not_ride_in_or_out_by(
    client,
    segment_schemas,
    router,  # noqa: F811
) -> None:
    """A movement with no rating is impossible only where the way in or out cannot be ridden:
    the router's bicycle edges say which arm of a one-way is in only and which out only."""
    live, _ = segment_schemas
    rater()
    # A two-way street west to east, and a one-way running north away from the junction.
    insert(live, 101, [east(NODE, -100), NODE, east(NODE, 100)], stress_tier=3)
    insert(live, 103, [NODE, north(NODE, 100)], stress_tier=1, road_oneway=True)
    two_way = [arriving(101, 90), leaving(101, 270), arriving(101, 270), leaving(101, 90)]
    # Northbound out is open; the edge back in toward the junction is closed to bicycles.
    one_way = [leaving(103, 0), {**arriving(103, 180), "edge": {"access": {"bicycle": False}}}]
    router.answers = {"bicycle": [*two_way, *one_way]}
    main, side = get(client).json()["roads"]
    assert (main["no_entry"], main["no_exit"]) == ([], [])
    assert (side["arms"], side["no_entry"], side["no_exit"]) == ([0], [0], [])
    # A contraflow (`oneway:bicycle=no`): the router lets bicycles in, so nothing is blocked.
    router.answers = {"bicycle": [*two_way, leaving(103, 0), arriving(103, 180)]}
    assert get(client).json()["roads"][1]["no_entry"] == []
    # As Valhalla answers it: the closed direction's edge is simply not among the bicycle edges.
    router.answers = {"bicycle": [*two_way, leaving(103, 0)]}
    side = get(client).json()["roads"][1]
    assert (side["no_entry"], side["no_exit"]) == ([0], [])
    # A silent router says nothing, so the card claims nothing, and is asked only once.
    router.down = True
    router.calls.clear()
    assert get(client).json()["roads"][1]["no_entry"] == []
    assert len(router.calls) == 1


def named(edge, name, at):
    """`edge` named `name`, at the spot `at`."""
    return {
        **edge,
        "edge_info": {**edge["edge_info"], "names": [name]},
        "correlated_lon": at[0],
        "correlated_lat": at[1],
    }


@db
def test_a_divided_road_s_two_one_way_carriageways_do_not_close_each_other(
    client,
    segment_schemas,
    router,  # noqa: F811
) -> None:
    """The carriageways, alike in name but not in facts, are two roads: each one-way, together
    open both ways, so no arm of either is closed."""
    live, _ = segment_schemas
    far = east(NODE, 15)
    rater(node=1, control="none")
    rater(node=2, at=far, control="none")
    insert(live, 101, [east(NODE, -100), NODE, far, east(far, 100)], stress_tier=2)
    # The northbound carriageway through the first node, the southbound through the second.
    insert(live, 201, [north(NODE, -100), NODE, north(NODE, 100)], stress_tier=3, road_lanes=2)
    insert(live, 202, [north(far, 100), far, north(far, -100)], stress_tier=3, road_lanes=3)
    road = "Connecticut Avenue Northwest"
    router.answers = {
        "bicycle": [
            named(arriving(201, 0), road, NODE),
            named(leaving(201, 0), road, NODE),
            named(arriving(202, 180), road, far),
            named(leaving(202, 180), road, far),
        ]
    }
    roads = [r for r in get(client).json()["roads"] if r["name"] == road]
    assert len(roads) == 2
    for r in roads:
        assert (sorted(r["arms"]), r["no_entry"], r["no_exit"]) == ([0, 180], [], [])


@db
def test_a_junction_of_more_than_four_nodes_claims_no_closed_arm(
    client,
    segment_schemas,
    router,  # noqa: F811
) -> None:
    """Too many nodes to be sure of every carriageway's edges: nothing is said closed."""
    live, _ = segment_schemas
    for node in range(1, 6):
        rater(node=node, at=north(NODE, -10 * (node - 1)), control="none")
    insert(live, 101, [east(NODE, -100), NODE, east(NODE, 100)], stress_tier=3)
    insert(live, 103, [NODE, north(NODE, 100)], stress_tier=1)
    two_way = [arriving(101, 90), leaving(101, 270), arriving(101, 270), leaving(101, 90)]
    router.answers = {"bicycle": [*two_way, leaving(103, 0)]}
    side = get(client).json()["roads"][1]
    assert (side["arms"], side["no_entry"], side["no_exit"]) == ([0], [], [])


@db
def test_a_signal_s_key_and_none_mapped(client, segment_schemas, router) -> None:  # noqa: F811
    rater(control="signal")
    rater(junction="j2", node=2, at=east(NODE, 100), control="")
    assert get(client).json()["control_key"] == "signal"
    assert get(client, east(NODE, 100)).json()["control_key"] == "none"


@db
def test_nothing_rated_near_the_spot(client, segment_schemas, router) -> None:  # noqa: F811
    rater()
    body = get(client, east(NODE, 200)).json()
    assert body == {
        "found": False,
        "control": None,
        "control_key": None,
        "roads": [],
        "evidence": None,
        "assumed": "",
        "rated": None,
    }


@db
def test_a_spot_outside_the_map_is_refused(client) -> None:
    assert client.get(FACTS, {"lon": 10.0, "lat": 50.0}, **fresh_client()).status_code == 400
