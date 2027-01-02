"""GET /api/segment-info: what is known about the road at a map spot (OWNER-DECISIONS 441a).

Against a real live segment table (the `segment_schemas` fixture); the router's `/locate`
is replaced at `core.segment_info.locate_edges`, the one function that asks it. The
limiter is the real one, on the real database.
"""

from __future__ import annotations

import itertools
import json
import logging

import pytest
from django.db import connection
from test_ratelimit import in_one_window

from core import ratelimit, segment_info
from routemaker import facility, flow

db = pytest.mark.django_db

INFO = "/api/segment-info"
# Connecticut Avenue NW at Dupont Circle's north side, roughly.
SPOT = (-77.0434, 38.9125)
_next = itertools.count(1)


def fresh_client() -> dict:
    return {"HTTP_X_FORWARDED_FOR": f"198.51.100.{next(_next) % 250 + 1}"}


def get(client, lat=SPOT[1], lon=SPOT[0], headers=None):
    return client.get(INFO, {"lat": lat, "lon": lon}, **(headers or fresh_client()))


def east(point, metres):
    return (point[0] + metres / 86_700, point[1])


def north(point, metres):
    return (point[0], point[1] + metres / 111_000)


def insert(schema, way, points, **columns) -> None:
    values = {
        "osm_way_id": way,
        "ordinal": 0,
        "stress_tier": 3,
        "stress_rule": "mixed traffic, 30 mph, single lane",
        "stress_assumed": json.dumps([]),
        "map_class": "road",
        **columns,
    }
    if "attr_sources" in values and not isinstance(values["attr_sources"], str):
        values["attr_sources"] = json.dumps(values["attr_sources"])
    if isinstance(values["stress_assumed"], list):
        values["stress_assumed"] = json.dumps(values["stress_assumed"])
    wkt = "LINESTRING(" + ", ".join(f"{lon} {lat}" for lon, lat in points) + ")"
    names = ", ".join(values)
    marks = ", ".join("%s" for _ in values)
    with connection.cursor() as cursor:
        cursor.execute(
            f"INSERT INTO {schema}.segment ({names}, geometry) "
            f"VALUES ({marks}, ST_GeomFromText(%s, 4326))",
            [*values.values(), wkt],
        )


def edge(way, name=None, use="road", classification="primary"):
    return {
        "edge_info": {"way_id": way, "names": [name] if name else []},
        "edge": {"classification": {"use": use, "classification": classification}},
        "distance": 1.0,
    }


@pytest.fixture
def router(monkeypatch):
    """The router's edges by costing; a costing missing from `answers` answers nothing,
    and `down` makes every call fail as a silent router does."""

    class Fake:
        answers: dict[str, list[dict]] = {}
        down = False
        calls: list[tuple] = []

    def fake(lat, lon, costing, timeout_s=None):
        Fake.calls.append((lat, lon, costing))
        if Fake.down:
            raise segment_info.RouterSilent("down")
        return Fake.answers.get(costing, [])

    def many(spots, costing, timeout_s=None):
        return [fake(lat, lon, costing) for lon, lat in spots]

    monkeypatch.setattr(segment_info, "locate_edges", fake)
    monkeypatch.setattr(segment_info, "locate_edges_many", many)
    segment_info.forget_columns()
    yield Fake
    segment_info.forget_columns()


def summary(body) -> list[str]:
    return [f"{r['label']}: {r['value']}" for r in body["summary"]]


def facts(body) -> list[str]:
    """The facts behind the level, as read: "Vehicles a day: 18,400", an estimate
    with ", estimated", then its source and date."""
    return [
        f"{f['label']}: {f['value']}"
        + (", estimated" if f["kind"] == "estimated" else "")
        + (f" ({', '.join(x for x in (f['source'], f['date']) if x)})" if f["source"] else "")
        for f in body["facts"]
    ]


def section(body, sid):
    found = [s for s in body["sections"] if s["id"] == sid]
    assert found, (sid, body)
    return {r["label"]: r for r in found[0]["rows"]}


@db
class TestAnswer:
    def test_a_road_with_everything_known(self, client, segment_schemas, router) -> None:
        live, _ = segment_schemas
        insert(
            live,
            101,
            [SPOT, east(SPOT, 100)],
            stress_tier=3,
            stress_rule="mixed traffic, 30 mph, urban multilane",
            volume_source="ddot",
            volume_aadt=18400,
            volume_year=2024,
            road_speed_mph=30,
            road_lanes=2,
            attr_sources={"maxspeed": "dc-roadway-block", "lanes": "osm"},
            facility="lane",
            is_unpaved=False,
            mass_usable_width_m=6.7,
        )
        router.answers = {"bicycle": [edge(101, "Connecticut Avenue Northwest")]}
        response = get(client)
        assert response.status_code == 200
        assert response["Cache-Control"] == "private, max-age=300"
        body = response.json()
        assert body["found"] is True and body["title"] == "Connecticut Avenue Northwest"
        assert body["tier"] == 3 and body["open"] is True and body["osm_way_id"] == 101
        assert body["attribution"] == ["© OpenStreetMap contributors (ODbL)"]
        road = section(body, "road")
        assert road["Name"]["value"] == "Connecticut Avenue Northwest"
        assert road["Kind"]["value"] == "Main road"
        stress = section(body, "stress")
        assert stress["Level"]["value"] == "LTS 3: For experienced cyclists"
        assert stress["Level"]["source"] == "RouteMaker classifier"
        assert stress["Why"]["value"] == (
            "30 mph (48 km/h), mixed traffic, several lanes, city street"
        )
        traffic = section(body, "traffic")
        assert traffic["Lanes"]["value"] == "2 each way"
        assert traffic["Lanes"]["source"] == "OpenStreetMap"
        assert traffic["Speed limit"]["value"] == "30 mph (48 km/h), posted"
        assert "DC Roadway Block" in traffic["Speed limit"]["source"]
        assert traffic["Traffic volume"]["value"] == (
            "18,400 vehicles a day (annual average), 2024 count"
        )
        assert traffic["Traffic volume"]["source"].startswith("DDOT 2024 Traffic Volume")
        riding = section(body, "riding")
        assert riding["Bike facility"]["value"] == "Painted bike lane"
        assert riding["Surface"]["value"] == "Paved"
        assert section(body, "access")["Bike access"]["value"] == "Open to bicycles"
        mass = section(body, "mass")
        assert mass["Usable width"]["value"] == "22 ft (6.7 m)"
        riders = round(flow.level_riders_per_min(6.7))
        assert mass["Riders a minute"]["value"] == f"About {riders:,} on the level"
        # The compact summary: one short line a fact, the lanes not said twice, paved
        # left out on a road, the capacity (the panel shows it on the Mass Ride map only).
        assert body["kind"] == "Main road"
        # Speed, lanes, traffic and the bike lane are facts (`road_facts`), each with its
        # source; the evidence line says how sure in place of "measured".
        assert summary(body) == [
            "Traffic stress: LTS 3 · For experienced cyclists",
            "Why: 30 mph (48 km/h), mixed traffic",
            "Bikes: Allowed",
            f"Room for: About {riders:,} riders a minute",
        ]
        assert facts(body) == [
            "Speed limit: 30 mph (48 km/h) (DDOT street record)",
            "Vehicles a day: 18,400 (DDOT count, 2024)",
            "Lanes: 2 each way (OpenStreetMap)",
            "Bike lane: Painted (OpenStreetMap)",
        ]
        assert body["evidence"]["words"] == "Strong evidence: 4 of 4 from records"
        assert body["narrative"] == "Shared lane with cars."
        assert [r["id"] for r in body["summary"]][-1] == "mass"
        # Street View opens on the way itself (OWNER-DECISIONS 441o): the spot is on it here.
        assert body["on_way"] == [round(SPOT[0], 6), round(SPOT[1], 6)]
        # The router was asked at the spot on the way, with the bicycle costing only.
        assert [c[2] for c in router.calls] == ["bicycle"]

    def test_a_contraflow_only_lane_is_named_for_its_one_direction(
        self, client, segment_schemas, router
    ) -> None:
        """No facility with the traffic (`facility`, what routing prices) but a lane
        against it (`facility_shown`): the panel names the lane and its direction."""
        live, _ = segment_schemas
        insert(
            live,
            102,
            [SPOT, east(SPOT, 100)],
            stress_tier=2,
            facility="none",
            facility_shown="lane",
        )
        router.answers = {
            "bicycle": [edge(102, "11th Street Northwest", classification="residential")]
        }
        body = get(client).json()
        riding = section(body, "riding")
        assert riding["Bike facility"]["value"] == (
            "Painted bike lane, against the one-way traffic only"
        )
        assert "Bike lane: Painted (against traffic only) (OpenStreetMap)" in facts(body)

    def test_nothing_within_reach_is_no_road_here(self, client, segment_schemas, router) -> None:
        live, _ = segment_schemas
        insert(live, 102, [north(SPOT, 200), east(north(SPOT, 200), 50)])
        body = get(client).json()
        assert body == {
            "found": False,
            "title": "No road here",
            "tier": None,
            "step": None,
            "half_steps": None,
            "last_resort": False,
            "open": None,
            "osm_way_id": None,
            "distance_m": None,
            "on_way": None,
            "kind": None,
            "summary": [],
            "sections": [],
            "more": None,
            "mtb_trail": False,
            "trail_open": None,
            "trail_level": None,
            "facts": [],
            "evidence": None,
            "plain": None,
            "narrative": None,
            "attribution": ["© OpenStreetMap contributors (ODbL)"],
        }
        assert router.calls == []

    def test_a_drawn_road_wins_over_a_hidden_sidewalk_a_little_nearer(
        self, client, segment_schemas, router
    ) -> None:
        live, _ = segment_schemas
        insert(live, 103, [north(SPOT, 2), east(north(SPOT, 2), 80)], map_class="hidden")
        insert(live, 104, [north(SPOT, 9), east(north(SPOT, 9), 80)])
        router.answers = {"bicycle": [edge(104, "R Street Northwest")]}
        assert get(client).json()["osm_way_id"] == 104

    def test_an_unnamed_bike_lane_is_named_for_its_street(
        self, client, segment_schemas, router
    ) -> None:
        # v0.7.0 "Go riding fixes" item 4: the rebuild's name for an unnamed protected lane
        # beside a named street (`segment.sidepath_name`) is the panel's title.
        live, _ = segment_schemas
        insert(
            live,
            106,
            [SPOT, east(SPOT, 50)],
            stress_tier=1,
            stress_rule="trail-class way (cycleway, open to bicycles)",
            is_trail_class=True,
            facility="protected",
            sidepath_name="9th Street Northwest protected bike lane",
        )
        router.answers = {"bicycle": [edge(106, use="cycleway")]}
        body = get(client).json()
        assert body["title"] == "9th Street Northwest protected bike lane"
        assert section(body, "road")["Name"]["value"] == "9th Street Northwest protected bike lane"

    @pytest.mark.parametrize(
        ("use", "columns", "title"),
        [
            ("road", {}, "Unnamed Road"),
            ("driveway", {"is_unpaved": True}, "Unnamed Road"),
            ("track", {"is_unpaved": True}, "Unnamed Trail"),
            ("footway", {"is_trail_class": True, "is_unpaved": False}, "Unnamed Path"),
            ("path", {"is_trail_class": True, "is_unpaved": True}, "Unnamed Trail"),
            ("path", {"is_trail_class": True, "mtb_only": True}, "Unnamed Trail"),
            (
                "path",
                {"is_trail_class": True, "sidepath_name": "path beside Main Street"},
                "Path beside Main Street",
            ),
            ("path", {"is_trail_class": True, "trail_name": "Red Trail"}, "Red Trail"),
        ],
    )
    def test_a_way_with_no_name_is_titled_by_its_kind(
        self, client, segment_schemas, router, use, columns, title
    ) -> None:
        """Stephen, 2026-12-22: "If the trail is unnamed, then call it Unnamed Trail/Path/Road";
        a better name goes first."""
        live, _ = segment_schemas
        insert(live, 107, [SPOT, east(SPOT, 50)], **columns)
        router.answers = {"bicycle": [edge(107, use=use)]}
        assert get(client).json()["title"] == title

    def test_an_unnamed_path_says_so(self, client, segment_schemas, router) -> None:
        live, _ = segment_schemas
        insert(
            live,
            105,
            [SPOT, east(SPOT, 50)],
            stress_tier=1,
            stress_rule="trail-class way (cycleway, open to bicycles)",
            is_trail_class=True,
            facility="path",
            is_unpaved=None,
            roadside=True,
        )
        router.answers = {"bicycle": [edge(105, use="cycleway")]}
        body = get(client).json()
        assert body["title"] == "Unnamed Path"
        assert section(body, "road")["Name"]["value"] == "No name mapped"
        assert section(body, "road")["Kind"]["value"] == "Bike path"
        assert section(body, "stress")["Level"]["value"] == "LTS 1: Comfortable for everyone"
        assert section(body, "stress")["Why"]["value"] == "Path away from traffic, open to bicycles"
        riding = section(body, "riding")
        assert riding["Surface"]["value"] == (
            "Not mapped; probably paved (a side path beside a road)"
        )
        # A path has no lanes, speed or count to speak of.
        traffic = [s for s in body["sections"] if s["id"] == "traffic"]
        assert traffic == []
        # Nothing about a surface not mapped, no lanes or speed on a path.
        assert summary(body) == [
            "Traffic stress: LTS 1 · Comfortable for everyone",
            "Why: Path away from traffic, open to bicycles",
            "Bikes: Allowed",
        ]

    def test_a_judged_bridge_says_its_deck_and_how_the_map_draws_it(
        self, client, segment_schemas, router
    ) -> None:
        """The Seneca Aqueduct (owner, 2026-10-09): a paved deck inside the unpaved
        towpath, which the map now draws unpaved (`core.stress_tiles.BRIDGE_UNPAVED`)."""
        live, _ = segment_schemas
        insert(
            live,
            106,
            [SPOT, east(SPOT, 50)],
            stress_tier=1,
            stress_rule="trail-class way (path, open to bicycles)",
            is_trail_class=True,
            facility="path",
            is_unpaved=False,
            trail_bridge=2,
        )
        router.answers = {"bicycle": [edge(106, use="path")]}
        riding = section(get(client).json(), "riding")
        assert riding["Surface"]["value"] == (
            "Paved (a bridge deck; the map draws it as part of the unpaved trail)"
        )

    def test_street_view_point_is_snapped_onto_the_way(
        self, client, segment_schemas, router
    ) -> None:
        live, _ = segment_schemas
        # The way runs east-west 20 m north of the spot clicked: the link's point is on it.
        on = north(SPOT, 20)
        insert(live, 120, [east(on, -50), east(on, 50)])
        router.answers = {"bicycle": [edge(120, "R Street Northwest")]}
        body = get(client).json()
        assert body["found"] is True and 19 < body["distance_m"] < 21
        lon, lat = body["on_way"]
        assert abs(lon - SPOT[0]) < 1e-6 and abs(lat - on[1]) < 1e-6

    def test_lanes_on_a_one_way_street_are_in_this_direction(
        self, client, segment_schemas, router
    ) -> None:
        # road_lanes is one direction's count: "3 each way" was wrong on a one-way
        # street such as 9th Street NW (the correctness review's C-1).
        live, _ = segment_schemas
        insert(live, 121, [SPOT, east(SPOT, 80)], road_lanes=3, road_oneway=True)
        router.answers = {"bicycle": [edge(121, "9th Street Northwest")]}
        body = get(client).json()
        assert "Lanes: 3 in this direction (OpenStreetMap)" in facts(body)
        assert section(body, "traffic")["Lanes"]["value"] == (
            "3 in this direction (a one-way street, or one side of a divided road)"
        )

    def test_lanes_on_a_two_way_street_are_each_way(self, client, segment_schemas, router) -> None:
        live, _ = segment_schemas
        insert(live, 122, [SPOT, east(SPOT, 80)], road_lanes=2, road_oneway=False)
        router.answers = {"bicycle": [edge(122, "16th Street Northwest")]}
        body = get(client).json()
        assert "Lanes: 2 each way (OpenStreetMap)" in facts(body)
        assert section(body, "traffic")["Lanes"]["value"] == "2 each way"

    def test_assumed_lanes_on_a_one_way_street(self, client, segment_schemas, router) -> None:
        live, _ = segment_schemas
        insert(live, 123, [SPOT, east(SPOT, 80)], stress_assumed=["lanes"], road_oneway=True)
        router.answers = {"bicycle": [edge(123, "Corcoran Street Northwest")]}
        body = get(client).json()
        assert "Lanes: 1 in this direction, estimated (Not mapped)" in facts(body)
        assert (
            section(body, "traffic")["Lanes"]["value"] == "Not mapped; assumed 1 in this direction"
        )

    def test_assumed_speed_and_lanes_say_assumed(self, client, segment_schemas, router) -> None:
        live, _ = segment_schemas
        insert(
            live,
            106,
            [SPOT, east(SPOT, 50)],
            stress_tier=2,
            stress_rule="mixed traffic, 20 mph or below, single lane",
            stress_assumed=["maxspeed", "lanes", "parking"],
        )
        router.answers = {
            "bicycle": [edge(106, "Q Street Northwest", classification="residential")]
        }
        body = get(client).json()
        traffic = section(body, "traffic")
        assert traffic["Speed limit"]["value"] == "Not posted in the data; assumed 20 mph or below"
        assert traffic["Lanes"]["value"] == "Not mapped; assumed 1 each way"
        assert traffic["Traffic volume"]["value"] == "No count"
        assert section(body, "road")["Kind"]["value"] == "Residential street"
        # Assumed figures say so; no count is left out, not printed as "none".
        assert summary(body) == [
            "Traffic stress: LTS 2 · Fine for adults",
            "Why: 20 mph (32 km/h) or below, mixed traffic",
            "Bikes: Allowed",
        ]
        assert facts(body) == [
            "Speed limit: 20 mph (32 km/h), estimated (Nothing posted; read from the road's type)",
            "Vehicles a day: Not counted, estimated (Read from the road's type)",
            "Lanes: 1 each way, estimated (Not mapped)",
            "Bike lane: Not known, estimated",
        ]
        assert body["evidence"]["words"] == "Thin evidence: 0 of 3 from records"

    def test_a_closed_way_says_why(self, client, segment_schemas, router) -> None:
        live, _ = segment_schemas
        insert(live, 107, [SPOT, east(SPOT, 50)], bike_access_reason="military")
        # Not among the bicycle costing's edges: the graph keeps bicycles off.
        router.answers = {"bicycle": [], "pedestrian": [edge(107, "Patrol Road")]}
        body = get(client).json()
        assert body["open"] is False and body["title"] == "Patrol Road"
        access = section(body, "access")["Bike access"]
        assert access["value"].startswith("Closed: inside a military area")
        assert access["source"] == "RouteMaker classifier"
        assert summary(body)[-1] == "Bikes: Not allowed, military area"

    def test_a_mountain_bike_trail_says_not_used_for_routes(
        self, client, segment_schemas, router
    ) -> None:
        """OWNER-DECISIONS 452a: drawn in the not-for-routes look, and said so; honest that
        Gravel and Mountain Goat (the off-road graph) do use it."""
        live, _ = segment_schemas
        insert(
            live,
            120,
            [SPOT, east(SPOT, 50)],
            stress_tier=1,
            stress_rule="trail-class way (path, not open to bicycles)",
            is_trail_class=True,
            is_unpaved=True,
            bike_access_reason="mtb",
            mtb_only=True,
        )
        router.answers = {"bicycle": [], "pedestrian": [edge(120, "Wakefield Loop", use="path")]}
        body = get(client).json()
        assert body["open"] is False and body["osm_way_id"] == 120
        assert summary(body)[-2:] == [
            "Difficulty: Not rated",
            "Routes: Mountain Bike, Gravel, Mountain Goat only",
        ]
        access = section(body, "access")["Bike access"]
        assert access["value"] == (
            "Closed: a mountain-bike trail, not used for routes except by the Mountain Bike,"
            " Gravel and Mountain Goat ride types (shown with trail signs when the"
            " Mountain-bike trails layer is on)"
        )

    def test_the_mtb_property_alone_marks_one(self, client, segment_schemas, router) -> None:
        live, _ = segment_schemas
        insert(live, 121, [SPOT, east(SPOT, 50)], is_trail_class=True, mtb_only=True)
        # Closed on the standard graph, as the class is.
        router.answers = {"bicycle": [], "pedestrian": [edge(121, use="path")]}
        body = get(client).json()
        assert summary(body)[-2:] == [
            "Difficulty: Not rated",
            "Routes: Mountain Bike, Gravel, Mountain Goat only",
        ]

    @pytest.mark.parametrize(
        ("level", "words", "scale"),
        [
            (1, "level 1 (green)", "S1 or IMBA 1"),
            (2, "level 2 (blue)", "S2 or IMBA 2"),
            (3, "level 3 (black)", "S3 or IMBA 3"),
            (4, "level 4 (red)", "S4 or above, or IMBA 4 or above"),
        ],
    )
    def test_a_rated_trail_names_its_level_in_words(
        self, client, segment_schemas, router, level, words, scale
    ) -> None:
        """OWNER-DECISIONS 456: the panel names the level the layer draws it in, in words
        (never colour alone). Rated singletrack is closed on every graph, so the Bikes line
        does not say Gravel and Mountain Goat may use it."""
        live, _ = segment_schemas
        insert(
            live,
            124,
            [SPOT, east(SPOT, 50)],
            stress_tier=1,
            is_trail_class=True,
            is_unpaved=True,
            bike_access_reason="singletrack",
            mtb_only=True,
            mtb_level=level,
        )
        router.answers = {"bicycle": [], "pedestrian": [edge(124, "Lake Loop", use="path")]}
        body = get(client).json()
        # Green: Gravel and Mountain Goat ride it too (the owner's choice of 2026-10-19).
        who = "Mountain Bike, Gravel, Mountain Goat" if level == 1 else "Mountain Bike"
        assert summary(body)[-2:] == [
            f"Difficulty: {words[0].upper()}{words[1:]}",
            f"Routes: {who} only",
        ]
        difficulty = section(body, "riding")["Mountain-bike difficulty"]
        assert difficulty["value"] == (f"{words[0].upper()}{words[1:]}: {scale}")
        assert "mtb:" not in difficulty["value"], "no raw OSM key names"
        assert difficulty["source"] == segment_info.OSM
        access = section(body, "access")["Bike access"]
        assert access["value"] == (
            "Closed: mountain-bike singletrack, not used for routes except by the Mountain Bike"
            " ride type (and Gravel and Mountain Goat on a green trail) where nothing but its"
            " rating closes it"
        )

    @pytest.mark.parametrize(
        ("tags", "value"),
        [
            ({"mtb:scale": "2"}, "Level 2 (blue): S2"),
            ({"mtb:scale:imba": "2"}, "Level 2 (blue): IMBA 2"),
            (
                {"mtb:scale": "2", "mtb:scale:imba": "2"},
                "Level 2 (blue): S2 and IMBA 2 (rated on both scales)",
            ),
            (
                {"mtb:scale": "1", "mtb:scale:imba": "2"},
                "Level 2 (blue): IMBA 2 (also rated S1, easier)",
            ),
        ],
    )
    def test_a_rated_trail_says_which_scale_set_its_level(
        self, client, segment_schemas, router, tags, value
    ) -> None:
        """The owner, 2026-10-28: "say which rating type triggered the rating and if they are
        rated on both scales say that", from the scales the rebuild keeps (`trail_tags`)."""
        live, _ = segment_schemas
        insert(
            live,
            126,
            [SPOT, east(SPOT, 50)],
            stress_tier=1,
            is_trail_class=True,
            is_unpaved=True,
            bike_access_reason="singletrack",
            mtb_only=True,
            mtb_level=2,
            trail_tags=json.dumps(tags),
        )
        router.answers = {"bicycle": [], "pedestrian": [edge(126, "Lake Loop", use="path")]}
        difficulty = section(get(client).json(), "riding")["Mountain-bike difficulty"]
        assert difficulty["value"] == value
        assert difficulty["source"] == segment_info.OSM
        # The scales say nothing of their own: no line beside the trail's other facts.
        assert not any("scale" in label.lower() for label in section(get(client).json(), "riding"))

    def test_a_levelled_trail_never_says_the_off_road_graph_uses_it(
        self, client, segment_schemas, router
    ) -> None:
        """Review of slice 2: the rebuild writes a level on rated singletrack alone, which every
        graph closes; a row with a level and another reason (a table edited by hand, or one
        built before that rule) still does not promise Gravel and Mountain Goat use it."""
        live, _ = segment_schemas
        insert(
            live,
            125,
            [SPOT, east(SPOT, 50)],
            is_trail_class=True,
            bike_access_reason="mtb",
            mtb_only=True,
            mtb_level=2,
        )
        router.answers = {"bicycle": [], "pedestrian": [edge(125, use="path")]}
        assert summary(get(client).json())[-2:] == [
            "Difficulty: Level 2 (blue)",
            "Routes: Mountain Bike only",
        ]

    def test_a_hidden_way_never_names_a_colour(self, client, segment_schemas, router) -> None:
        live, _ = segment_schemas
        insert(
            live,
            128,
            [SPOT, east(SPOT, 50)],
            is_trail_class=True,
            bike_access_reason="singletrack",
            mtb_only=True,
            mtb_level=3,
            map_class="hidden",
        )
        router.answers = {"bicycle": [], "pedestrian": [edge(128, use="path")]}
        body = get(client).json()
        assert "Mountain-bike difficulty" not in section(body, "riding")
        assert "black" not in " ".join(summary(body))

    def test_a_named_trail_is_named_as_the_title(self, client, segment_schemas, router) -> None:
        """The owner, 2026-10-10: "Also, for mountain bikes, try to make sure trail names are
        added in if they are available." The name the router has not got is the table's."""
        live, _ = segment_schemas
        insert(
            live,
            127,
            [SPOT, east(SPOT, 50)],
            is_trail_class=True,
            bike_access_reason="singletrack",
            mtb_only=True,
            mtb_level=2,
            mtb_name="Rosaryville Trail",
        )
        router.answers = {"bicycle": [], "pedestrian": [edge(127, use="path")]}
        body = get(client).json()
        # The title says the name, so no line repeats it.
        assert summary(body)[-2:] == [
            "Difficulty: Level 2 (blue)",
            "Routes: Mountain Bike only",
        ]
        assert body["title"] == "Rosaryville Trail"
        # One MORE link for the trail's system (slice 6), a real link in the panel.
        assert body["more"] == {
            "label": "Rosaryville State Park on MORE: trailheads, trail info and conditions",
            "url": "https://more-mtb.org/products/rosaryville-state-park",
            "system": "Rosaryville State Park",
        }
        assert section(body, "road")["Name"]["value"] == "Rosaryville Trail"

    def test_the_more_link_is_for_mountain_bike_trails_only(self) -> None:
        """The owner's defaults of 2026-10-11: one MORE link per trail system where MORE has a
        page, else one general link; none on a road or an ordinary path."""
        unnamed = {"bike_access_reason": "mtb", "mtb_only": True}
        assert (
            segment_info.more_link(unnamed, {})["url"] == "https://more-mtb.org/collections/trails"
        )
        named = {**unnamed, "mtb_name": "Loop 3"}
        assert segment_info.more_link(named, {"name": "Wakefield Park trail"})["system"] == (
            "Wakefield Park"
        )
        assert segment_info.more_link({"is_trail_class": True}, {"name": "Wakefield"}) is None
        hidden = {"mtb_only": True, "bike_access_reason": "singletrack", "map_class": "hidden"}
        assert segment_info.more_link(hidden, {}) is None

    def test_a_named_unrated_trail(self) -> None:
        row = {"bike_access_reason": "mtb", "mtb_only": True, "mtb_name": "Loop 3"}
        lines = [
            ("difficulty", "Difficulty", "Not rated"),
            ("bikes", "Routes", "Mountain Bike, Gravel, Mountain Goat only"),
        ]
        assert segment_info.mtb_lines(row) == lines
        # Titled with another name, the trail's own has a line.
        named = segment_info.mtb_lines(row, "Wakefield Park trail")
        assert named == [lines[0], ("trail_name", "Trail", "Loop 3"), lines[1]]
        assert segment_info.mtb_lines({**row, "mtb_name": "  "}, "Wakefield Park trail") == lines

    def test_a_green_trail_on_a_table_built_before_v0_10_0(self) -> None:
        """A table without `trail_tags` was built (with its graphs) before the off-road graph
        rode green singletrack: the panel neither offers Gravel the trail nor says it may."""
        green = {
            "bike_access_reason": "singletrack",
            "mtb_only": True,
            "mtb_level": 1,
            "trail_tags": None,
        }
        assert segment_info.trail_routing(green)["trail_open"] == "offroad"
        assert "Gravel" in segment_info.mtb_lines(green)[-1][2]
        _, rows = segment_info.access_rows(green, False)
        assert "green trail" in rows[0]["value"]
        old = {k: v for k, v in green.items() if k != "trail_tags"}
        assert segment_info.trail_routing(old)["trail_open"] == "mtb"
        assert segment_info.mtb_lines(old) == [
            ("difficulty", "Difficulty", "Level 1 (green)"),
            ("bikes", "Routes", "Mountain Bike only"),
        ]
        _, rows = segment_info.access_rows(old, False)
        assert rows[0]["value"] == segment_info.SINGLETRACK_BEFORE_GREEN_WORDS

    def test_an_unrated_trail_says_it_is_not_rated(self, client, segment_schemas, router):
        """The owner, 2026-10-19: "Include the unrated trails too, just give a note that they
        aren't rated"."""
        live, _ = segment_schemas
        insert(live, 126, [SPOT, east(SPOT, 50)], is_trail_class=True, mtb_only=True)
        router.answers = {"bicycle": [], "pedestrian": [edge(126, use="path")]}
        body = get(client).json()
        difficulty = section(body, "riding")["Mountain-bike difficulty"]
        assert difficulty["value"] == segment_info.UNRATED_WORDS
        assert any("ot rated" in line for line in summary(body)), summary(body)

    def test_the_level_words_match_the_front_end(self) -> None:
        """frontend/src/stressStyle.js MTB_LEVELS holds the same colours by name."""
        from pathlib import Path

        source = (
            Path(__file__).resolve().parents[1] / "frontend" / "src" / "stressStyle.js"
        ).read_text()
        for level, colour in segment_info.MTB_LEVEL_COLOURS.items():
            assert f'level: {level}, name: "{colour}"' in source, (level, colour)
        assert segment_info.mtb_level_words(None) is None
        assert segment_info.mtb_level_words(5) is None

    def test_a_normal_way_a_little_further_wins_over_a_nearer_mountain_bike_trail(
        self, client, segment_schemas, router
    ) -> None:
        live, _ = segment_schemas
        insert(
            live,
            122,
            [north(SPOT, 2), east(north(SPOT, 2), 80)],
            is_trail_class=True,
            bike_access_reason="mtb",
            mtb_only=True,
        )
        insert(live, 123, [north(SPOT, 9), east(north(SPOT, 9), 80)])
        router.answers = {"bicycle": [edge(123, "R Street Northwest")]}
        assert get(client).json()["osm_way_id"] == 123

    def test_an_owner_reopened_way_says_so(self, client, segment_schemas, router) -> None:
        live, _ = segment_schemas
        insert(live, 108, [SPOT, east(SPOT, 50)], bike_access_reason="override_open")
        router.answers = {"bicycle": [edge(108, "Jeff Todd Way")]}
        access = section(get(client).json(), "access")["Bike access"]
        assert access["value"].startswith("Open: reopened by an owner override")
        assert access["source"] == "Owner override"

    def test_an_owner_rated_corridor(self, client, segment_schemas, router) -> None:
        live, _ = segment_schemas
        insert(
            live,
            109,
            [SPOT, east(SPOT, 50)],
            stress_tier=5,
            stress_rule="override: stress adjustment east-anacostia-suitland-parkway",
            stress_adjustment_id="east-anacostia-suitland-parkway",
            stress_computed_tier=3,
            stress_adjustment_direction="up",
            stress_adjustment_category="speed",
            stress_adjustment_note="Freeway-grade highway with fast through traffic.",
            stress_adjustment_display="route_only",
        )
        router.answers = {"bicycle": [edge(109, "Suitland Parkway")]}
        stress = section(get(client).json(), "stress")
        assert stress["Level"]["value"] == "Avoid"
        assert stress["Level"]["source"] == "RouteMaker's raters"
        # A route-only note is the Why line on a click too (the owner, 2026-12-09: "why not
        # provide the evidence"); before, it said "Rated from this road's own evidence".
        assert stress["Why"]["value"] == "Freeway-grade highway with fast through traffic."
        assert stress["Before the raters' rating"]["value"] == "LTS 3: For experienced cyclists"
        assert stress["Raters' reason"]["value"] == "Speed"
        assert "Note" not in stress

    def test_an_override_rows_map_note_is_its_why_line(
        self, client, segment_schemas, router
    ) -> None:
        # Before: Why said "Owner-rated corridor" and the reason sat in a separate Note row.
        live, _ = segment_schemas
        insert(
            live,
            110,
            [SPOT, east(SPOT, 50)],
            stress_tier=2,
            stress_rule="override: stress adjustment dc-review-2026-11-01-way-6054006",
            stress_adjustment_id="dc-review-2026-11-01-way-6054006",
            stress_computed_tier=4,
            stress_adjustment_direction="down",
            stress_adjustment_note=(
                "DDOT's 2020 layer says 4, but this is a 20 mph residential street, one lane "
                "each way, with no bike lane and nothing showing through traffic, so 2."
            ),
            stress_adjustment_display="map",
        )
        stress = section(get(client).json(), "stress")
        assert stress["Why"]["value"].startswith("DDOT's 2020 layer says 4")
        assert stress["Why"]["source"] == "RouteMaker's raters"
        assert "Note" not in stress

    def test_a_silent_router_still_answers_from_the_table(
        self, client, segment_schemas, router
    ) -> None:
        live, _ = segment_schemas
        insert(
            live, 111, [SPOT, east(SPOT, 50)], map_class="barred", bike_access_reason="bicycle_no"
        )
        router.down = True
        body = get(client).json()
        assert body["found"] is True and body["title"] == "Unnamed Road"
        assert body["open"] is False
        assert section(body, "access")["Bike access"]["value"].startswith("Closed: no bicycles")
        assert section(body, "road")["Kind"]["value"] == "Road"

    def test_an_old_table_answers_with_what_it_has(self, client, segment_schemas, router) -> None:
        """The live table today predates the capacity, trait and access columns."""
        live, _ = segment_schemas
        with connection.cursor() as cursor:
            for column in (
                "mass_usable_width_m",
                "bike_access_reason",
                "trail_name",
                "roadside",
                "walk_bike",
            ):
                cursor.execute(f"ALTER TABLE {live}.segment DROP COLUMN {column} CASCADE")
        insert(live, 112, [SPOT, east(SPOT, 50)])
        router.answers = {"pedestrian": [edge(112, "Private Drive")]}
        body = get(client).json()
        assert body["found"] is True and body["open"] is False
        mass = section(body, "mass")
        assert mass["Usable width"]["value"] == "Available after the next data update"
        assert mass["Riders a minute"]["value"] == "Available after the next data update"
        assert section(body, "access")["Bike access"]["value"] == (
            "Closed to bicycles; the reason is available after the next data update"
        )
        # Not allowed is always said, even with no reason yet; no capacity line.
        assert summary(body)[-1] == "Bikes: Not allowed"

    def test_the_spot_is_never_logged(self, client, segment_schemas, router, caplog) -> None:
        live, _ = segment_schemas
        insert(live, 113, [SPOT, east(SPOT, 50)])
        router.down = True
        with caplog.at_level(logging.DEBUG):
            assert get(client).status_code == 200
            assert get(client, lat=45.0, lon=-77.0).status_code == 400
        text = caplog.text
        assert "38.9125" not in text and "77.0434" not in text and "45.0" not in text


@db
class TestRefusals:
    def test_outside_the_coverage_is_400(self, client, segment_schemas, router) -> None:
        response = get(client, lat=40.44, lon=-80.0)
        assert response.status_code == 400
        assert set(response.json()) == {"error"}

    def test_missing_coordinates_are_400(self, client, segment_schemas, router) -> None:
        response = client.get(INFO, {"lat": 38.9}, **fresh_client())
        assert response.status_code == 400

    def test_a_foreign_page_is_refused_uncounted(self, client, segment_schemas, router) -> None:
        response = get(client, headers={**fresh_client(), "HTTP_SEC_FETCH_SITE": "cross-site"})
        assert response.status_code == 403
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT count(*) FROM rate_limit_window WHERE scope LIKE 'segment-info%%'"
            )
            assert cursor.fetchone()[0] == 0

    def test_the_21st_in_ten_seconds_is_429(self, client, segment_schemas, router) -> None:
        def attempt(n):
            address = f"203.0.113.{90 + n}"
            key = ratelimit.client_key(address)
            for _ in range(ratelimit.SEGMENT_INFO_BURST.requests):
                ratelimit.hit(ratelimit.SEGMENT_INFO_BURST, key)
            return get(client, headers={"HTTP_X_FORWARDED_FOR": address})

        refused = in_one_window(ratelimit.SEGMENT_INFO_BURST.window_s, attempt)
        assert refused.status_code == 429
        assert 1 <= int(refused["Retry-After"]) <= ratelimit.SEGMENT_INFO_BURST.window_s

    def test_the_limits(self) -> None:
        assert (ratelimit.SEGMENT_INFO.requests, ratelimit.SEGMENT_INFO.window_s) == (60, 60)


class TestWords:
    @pytest.mark.parametrize(
        ("rule", "words"),
        [
            ("mixed traffic, 35 mph or above", "35 mph (56 km/h) or above, mixed traffic"),
            (
                "mixed traffic, 25 mph, single lane, low volume",
                "25 mph (40 km/h), mixed traffic, one lane each way, light traffic",
            ),
            (
                "legal but avoid: expressway posted 55 mph (Furth: mixed traffic, 35 mph or above)",
                "Avoid: highway-like road, posted 55 mph (89 km/h)",
            ),
            (
                "rural expressway posted 55 mph, often no way around"
                " (Furth: mixed traffic, 35 mph or above)",
                "Rural highway-like road, posted 55 mph (89 km/h):"
                " high stress, but often no way around",
            ),
            (
                "motor-only classification (motorway_link)",
                "Highway-like road for motor traffic (motorway link)",
            ),
            (
                "override: stress adjustment moco-lts5-georgia-avenue",
                "Montgomery County rates it LTS 5, which means very high stress: LTS 4.5 here",
            ),
            ("named corridor: c1, e2", "Rated from this road's own evidence"),
            ("trail-class way (footway)", "Path away from traffic"),
            (
                "trail-class way (path, not open to bicycles)",
                "Path away from traffic, not open to bicycles",
            ),
            ("separated track alongside", "Separated bike track beside the road"),
            ("bike lane, 35 mph", "Bike lane, 35 mph (56 km/h)"),
            (
                "motor traffic restricted (access=private), LTS 2 at most",
                "Little motor traffic (access=private), so LTS 2 at most",
            ),
            (
                "closed to motor traffic: an off-road path"
                " (was: mixed traffic, 30 mph, single lane)",
                "Closed to motor traffic, so rated as a path",
            ),
        ],
    )
    def test_rules_in_plain_words(self, rule, words) -> None:
        assert segment_info.rule_words(rule) == words

    def test_every_tier_has_its_step_words(self) -> None:
        assert [segment_info.tier_text(t) for t in range(1, 6)] == [
            "LTS 1: Comfortable for everyone",
            "LTS 2: Fine for adults",
            "LTS 3: For experienced cyclists",
            "LTS 4: High stress: busy, fast traffic",
            "Avoid",
        ]

    def test_every_reason_the_rebuild_writes_has_words(self) -> None:
        from pipeline.business_districts import NO_BICYCLE as BUSINESS_NO_BICYCLE
        from pipeline.business_districts import NO_RIDING
        from pipeline.restricted_areas import MILITARY_NO_BICYCLE, SECURED_NO_BICYCLE
        from routemaker import (
            agency_lts,
            cbd,
            singletrack,
            state_parkways,
            station_links,
            trailaccess,
            zoo,
        )

        written = {
            state_parkways.NO_BICYCLE,
            *trailaccess.TAG_REASONS,
            MILITARY_NO_BICYCLE,
            SECURED_NO_BICYCLE,
            cbd.NO_BICYCLE,
            BUSINESS_NO_BICYCLE,
            NO_RIDING,
            singletrack.NO_BICYCLE,
            zoo.NO_BICYCLE,
            station_links.ESCALATOR,
            "override_open",
            "override_closed",
            "bicycle_no",
            "bicycle_use_sidepath",
            "private",
            "impassable",
            "motorway",
            "motorroad",
            agency_lts.PROHIBITED_NO_BICYCLE,
        }
        assert written <= set(segment_info.ACCESS_WORDS), written - set(segment_info.ACCESS_WORDS)
        for _open, words in segment_info.ACCESS_WORDS.values():
            assert words.startswith(("Open", "Closed")), words
        closed = {k for k, (open_, _w) in segment_info.ACCESS_WORDS.items() if not open_}
        assert closed == set(segment_info.ACCESS_SHORT), closed ^ set(segment_info.ACCESS_SHORT)

    def test_choose_prefers_a_way_to_ride_then_a_mountain_bike_trail_then_a_hidden_one(
        self,
    ) -> None:
        def way(i, d, **kw):
            return {"osm_way_id": i, "distance_m": d, "map_class": "road", **kw}

        mtb = {"bike_access_reason": "mtb", "mtb_only": True}
        hidden = {"map_class": "hidden"}
        choose = segment_info.choose
        # An MTB trail nearest, a normal way within DRAWN_PREFERENCE_M: the normal way.
        assert choose([way(1, 2, **mtb), way(2, 12)])["osm_way_id"] == 2
        # Past DRAWN_PREFERENCE_M the trail the rider clicked is described.
        assert choose([way(1, 2, **mtb), way(2, 20)])["osm_way_id"] == 1
        # The only thing near: still described.
        assert choose([way(1, 5, **mtb)])["osm_way_id"] == 1
        # A hidden sidewalk nearest: a normal way beats a nearer MTB trail; an MTB trail
        # beats the hidden way when it is all the map draws there.
        assert choose([way(1, 1, **hidden), way(2, 3, **mtb), way(3, 10)])["osm_way_id"] == 3
        assert choose([way(1, 1, **hidden), way(2, 3, **mtb)])["osm_way_id"] == 2
        # A normal way nearest is never passed over.
        assert choose([way(3, 2), way(4, 3, **mtb)])["osm_way_id"] == 3
        # A barred way (a closed hiking trail) is not drawn as one to ride either: it
        # ranks with the MTB trail, so the nearer of the two is described.
        assert choose([way(1, 2, **mtb), way(2, 10, map_class="barred")])["osm_way_id"] == 1
        assert choose([way(1, 2, map_class="barred"), way(2, 10, **mtb)])["osm_way_id"] == 1
        assert choose([way(1, 2, map_class="barred"), way(2, 10)])["osm_way_id"] == 2
        # Rated singletrack is `mtb_only` too, but hidden, and says so in its own words.
        assert not segment_info.is_mtb_trail(way(5, 1, map_class="hidden", mtb_only=True))
        assert segment_info.is_mtb_trail(way(6, 1, mtb_only=True))

    def test_the_summary_why_drops_what_lanes_says(self) -> None:
        assert segment_info.why_short("mixed traffic, 30 mph, urban multilane") == (
            "30 mph (48 km/h), mixed traffic"
        )
        assert segment_info.why_short("mixed traffic, 35 mph or above, multilane") == (
            "35 mph (56 km/h) or above, mixed traffic"
        )
        assert (
            segment_info.why_short("bike lane, 25 mph, single lane")
            == "Bike lane, 25 mph (40 km/h)"
        )
        assert segment_info.why_short("") is None

    def test_alexandria_s_speed_is_named_as_the_city_s_record(self) -> None:
        """PLAN.md item 183: the city's figure is its street record, not a sign seen."""
        row = {
            "stress_tier": 1,
            "stress_rule": "mixed traffic, 20 mph, single lane",
            "stress_assumed": "[]",
            "road_speed_mph": 20,
            "attr_sources": json.dumps({"maxspeed": "alexandria-transport-streets"}),
        }
        speed = {r["label"]: r for r in segment_info.traffic_rows(row)}["Speed limit"]
        assert speed["value"] == "20 mph (32 km/h), recorded by the city"
        assert speed["source"] == "City of Alexandria Transport Streets"
        short = {r["id"]: r for r in segment_info.summary_rows(row, {}, True)}["speed"]
        assert short["value"] == "20 mph (32 km/h), recorded by the city"
        osm = dict(row, attr_sources=json.dumps({"maxspeed": "osm"}))
        assert {r["label"]: r for r in segment_info.traffic_rows(osm)}["Speed limit"][
            "value"
        ] == "20 mph (32 km/h), posted"

    @pytest.mark.parametrize("county", sorted(segment_info.COUNTY_RECORDED))
    def test_a_florida_county_s_speed_is_named_as_its_record(self, county) -> None:
        row = {
            "stress_tier": 3,
            "stress_assumed": "[]",
            "road_speed_mph": 45,
            "attr_sources": json.dumps({"maxspeed": county}),
        }
        speed = {f["id"]: f for f in segment_info.road_facts(row)}["speed"]
        assert speed["value"] == "45 mph (72 km/h), recorded by the county"
        assert "County road record" in json.dumps(speed)


class TestAccessReason:
    @pytest.mark.parametrize(
        ("tags", "kwargs", "reason"),
        [
            ({"highway": "residential"}, {}, None),
            ({"highway": "primary", "bicycle": "no"}, {}, "bicycle_no"),
            # Only where a side path is mapped beside it (review RL-1).
            ({"highway": "primary", "bicycle": "use_sidepath"}, {}, None),
            (
                {"highway": "primary", "bicycle": "use_sidepath"},
                {"side_path": True},
                "bicycle_use_sidepath",
            ),
            ({"highway": "motorway"}, {}, "motorway"),
            ({"highway": "trunk", "motorroad": "yes"}, {}, "motorroad"),
            ({"highway": "service", "access": "private"}, {}, "private"),
            ({"highway": "service", "access": "private", "bicycle": "yes"}, {}, None),
            ({"highway": "service"}, {"no_bicycle": "military"}, "military"),
            ({"highway": "path", "bicycle": "yes"}, {"overridden": True}, "override_open"),
            ({"highway": "path", "bicycle": "no"}, {"overridden": True}, "override_closed"),
            # A closure rule that still closed an overridden way keeps its own reason.
            (
                {"highway": "path", "bicycle": "yes"},
                {"overridden": True, "no_bicycle": "secured"},
                "secured",
            ),
        ],
    )
    def test_reasons(self, tags, kwargs, reason) -> None:
        assert facility.bike_access_reason(tags, **kwargs) == reason


@pytest.mark.parametrize(
    ("row", "words"),
    [
        (
            {"is_unpaved": False, "trail_bridge": 2},
            "Paved (a bridge deck; the map draws it as part of the unpaved trail)",
        ),
        (
            {"is_unpaved": True, "trail_bridge": 1},
            "Unpaved (a bridge deck; the map draws it as part of the paved trail)",
        ),
        # The deck agrees with its trail, or the way is no judged bridge: the plain words.
        ({"is_unpaved": True, "trail_bridge": 2}, "Unpaved"),
        ({"is_unpaved": False, "trail_bridge": 1}, "Paved"),
        ({"is_unpaved": False, "trail_bridge": 0}, "Paved"),
        ({"is_unpaved": False}, "Paved"),
        ({"is_unpaved": None, "trail_bridge": 2}, "Not mapped"),
    ],
)
def test_the_surface_words_name_a_bridge_drawn_in_its_trails_surface(row, words) -> None:
    from core.segment_info import surface_words

    assert surface_words(row) == words


def test_the_unnamed_titles_are_the_front_ends() -> None:
    """The same titles in roadInfo.ts (the editor offers no named stretch on them)."""
    from pathlib import Path

    from routemaker import unnamed

    ts = (Path(__file__).parents[1] / "frontend/src/lib/roadInfo.ts").read_text(encoding="utf-8")
    titles = ts.split("UNNAMED_TITLES: readonly string[] = [")[1].split("]")[0]
    assert all(f'"{name}"' in titles for name in unnamed.NAMES)


@db
class TestEveryRatingHeld:
    """The owner, 2026-10-13: "put all the relevant information in the tab when
    viewing the road" - every agency rating, the formula's, and which is used."""

    RATINGS = {
        "formula": 4,
        "formula_rule": "mixed traffic, 35 mph or above",
        "agencies": [
            {"agency": "moco", "name": "Montgomery County Planning", "level": 2.5},
            {"agency": "mdot-sha", "name": "MDOT SHA", "level": 3},
        ],
        "used": "moco",
    }

    def test_each_rating_is_listed_with_the_one_used(self, client, segment_schemas, router):
        live, _ = segment_schemas
        insert(
            live,
            601,
            [SPOT, east(SPOT, 100)],
            stress_tier=2,
            stress_half=True,
            stress_rule="agency rating: Montgomery County Planning LTS 2.5",
            stress_ratings=json.dumps(self.RATINGS),
        )
        router.answers = {"bicycle": [edge(601, "Davis Mill Road")]}
        rows = section(get(client).json(), "stress")
        assert rows["Why"]["value"] == "Rated LTS 2.5 by Montgomery County Planning"
        county = rows["Montgomery County Planning rates it"]
        assert county["value"].startswith("LTS 2.5") and "(used" in county["value"]
        assert county["source"] == "Montgomery County Planning"
        state = rows["MDOT SHA rates it"]
        assert state["value"].startswith("LTS 3") and "used" not in state["value"]
        formula = rows["Starting estimate"]
        assert formula["value"].startswith("LTS 4") and "35 mph" in formula["value"]

    def test_the_rural_floor_is_named_when_it_set_the_tier(self, client, segment_schemas, router):
        live, _ = segment_schemas
        held = {
            **self.RATINGS,
            "agencies": [{"agency": "moco", "name": "Montgomery County Planning", "level": 1}],
            "used": "rural floor",
        }
        insert(
            live,
            602,
            [SPOT, east(SPOT, 100)],
            stress_tier=2,
            stress_rule="agency rating: Montgomery County Planning LTS 1, rural road floor",
            stress_ratings=json.dumps(held),
        )
        router.answers = {"bicycle": [edge(602, "Davis Mill Road")]}
        rows = section(get(client).json(), "stress")
        assert "rural road open to cars" in rows["Why"]["value"]
        assert "rural roads open to cars" in rows["Used"]["value"]

    def test_a_county_row_reads_as_the_county_not_the_owner(self, client, segment_schemas, router):
        """The owner, 2026-10-14: "It's also listed as owner override when it was
        county data". Montgomery's LTS 5 rows (`moco-lts5-*`) name the county."""
        live, _ = segment_schemas
        insert(
            live,
            603,
            [SPOT, east(SPOT, 100)],
            stress_tier=5,
            stress_rule="override: stress adjustment moco-lts5-airpark-road",
            stress_adjustment_id="moco-lts5-airpark-road",
            stress_computed_tier=3,
            stress_adjustment_direction="up",
            stress_adjustment_category="other",
            stress_adjustment_display="route_only",
        )
        router.answers = {"bicycle": [edge(603, "Airpark Road")]}
        rows = section(get(client).json(), "stress")
        assert rows["Level"]["value"] == "Avoid"
        assert rows["Level"]["source"] == "Montgomery County Planning"
        assert rows["Why"]["source"] == "Montgomery County Planning"
        assert "Raters' reason" not in rows

    def test_an_owner_row_reads_as_the_owner(self, client, segment_schemas, router):
        live, _ = segment_schemas
        insert(
            live,
            604,
            [SPOT, east(SPOT, 100)],
            stress_tier=4,
            stress_rule="override: stress adjustment darnestown-road-lts4",
            stress_adjustment_id="darnestown-road-lts4",
            stress_computed_tier=4,
            stress_adjustment_direction="same",
            stress_adjustment_category="other",
            stress_adjustment_display="route_only",
        )
        router.answers = {"bicycle": [edge(604, "Darnestown Road")]}
        rows = section(get(client).json(), "stress")
        assert rows["Level"]["source"] == "RouteMaker's raters"
        assert rows["Raters' reason"]["value"] == "Other"

    def test_the_owners_rating_is_listed_above_the_countys_avoid(
        self, client, segment_schemas, router
    ):
        """Darnestown Rd (the owner, 2026-10-14, "LTS 4"): the map uses his LTS 4,
        and the panel lists the county's LTS 5 (our 4.5) and the formula beneath it."""
        live, _ = segment_schemas
        held = {
            "formula": 4,
            "formula_rule": "mixed traffic, 35 mph or above",
            "agencies": [{"agency": "moco", "name": "Montgomery County Planning", "level": 5}],
            "used": "owner",
            "override": {"source": "owner", "name": "Owner", "level": 4},
        }
        insert(
            live,
            605,
            [SPOT, east(SPOT, 100)],
            stress_tier=4,
            stress_rule="override: stress adjustment darnestown-road-lts4",
            stress_adjustment_id="darnestown-road-lts4",
            stress_ratings=json.dumps(held),
        )
        router.answers = {"bicycle": [edge(605, "Darnestown Road")]}
        answer = get(client).json()
        rows = section(answer, "stress")
        assert rows["Level"]["value"].startswith("LTS 4")
        owner = rows["Raters' rating"]
        assert owner["value"].startswith("LTS 4") and owner["value"].endswith(" (used)")
        assert owner["source"] == "RouteMaker's raters"
        county = rows["Montgomery County Planning rates it"]
        assert county["value"] == "LTS 5, which means very high stress: LTS 4.5 here"
        assert county["source"] == "Montgomery County Planning"
        assert rows["Starting estimate"]["value"].startswith("LTS 4")
        assert rows["Used"]["value"] == "The raters' rating is used (it comes first)"
        assert rows["Used"]["source"] == "RouteMaker's raters"
        # In the owner's order: his rating, then the county's, then the formula.
        labels = [
            row["label"] for s in answer["sections"] if s["id"] == "stress" for row in s["rows"]
        ]
        assert (
            labels.index("Raters' rating")
            < labels.index("Montgomery County Planning rates it")
            < labels.index("Starting estimate")
        )

    def test_nothing_extra_without_an_agency(self, client, segment_schemas, router):
        live, _ = segment_schemas
        insert(live, 603, [SPOT, east(SPOT, 100)])
        router.answers = {"bicycle": [edge(603, "Some Road")]}
        rows = section(get(client).json(), "stress")
        assert "Starting estimate" not in rows


def _adjusted_row(adjustment_id: str, tier: int = 5, half: bool = False) -> dict:
    return {
        "stress_tier": tier,
        "stress_half": half,
        "stress_rule": f"override: stress adjustment {adjustment_id}",
        "stress_adjustment_id": adjustment_id,
        "stress_computed_tier": 3,
        "stress_adjustment_direction": "up",
        "stress_adjustment_category": "other",
        "stress_adjustment_note": None,
        "stress_adjustment_display": "route_only",
    }


def test_a_montgomery_county_lts5_row_reads_as_county_data() -> None:
    """The owner: "It's also listed as owner override when it was county data"."""
    # The row's 5 is loaded as our 4.5 (`agency_lts.READ_AS`): LTS 4 and a half.
    row = _adjusted_row("moco-lts5-airpark-road", tier=4, half=True)
    rows = {r["label"]: r for r in segment_info.stress_rows(row)}
    assert rows["Level"]["value"] == "LTS 4.5: A very high-stress road"
    assert rows["Level"]["source"] == segment_info.COUNTY
    assert rows["Why"]["value"] == (
        "Montgomery County rates it LTS 5, which means very high stress: LTS 4.5 here"
    )
    assert rows["Why"]["source"] == segment_info.COUNTY
    assert rows["Before the county's rating"]["source"] == segment_info.CLASSIFIER
    assert "Raters' reason" not in rows
    assert "Before the raters' rating" not in rows
    assert all(r["source"] != segment_info.RATERS for r in rows.values())


def test_an_override_rows_public_note_is_its_why_line() -> None:
    """The owner, 2026-11-01: where we keep ours over an agency's, a short narration shown in
    the road lookup. Before, Why said "Owner-rated corridor" and the note sat apart."""
    row = _adjusted_row("dc-review-2026-11-01-way-6054006", tier=2)
    row["stress_adjustment_note"] = "DDOT's 2020 layer says 4, but this is a quiet street, so 2."
    row["stress_adjustment_display"] = "map"
    rows = {r["label"]: r for r in segment_info.stress_rows(row)}
    assert rows["Why"]["value"] == "DDOT's 2020 layer says 4, but this is a quiet street, so 2."
    assert rows["Why"]["source"] == segment_info.RATERS
    assert "Note" not in rows


def test_the_summarys_why_line_is_the_override_rows_note_too() -> None:
    # Before: the compact panel said "Owner-rated corridor" while the details said the note.
    row = _adjusted_row("dc-review-2026-11-01-way-6054006", tier=2)
    row["stress_adjustment_note"] = "DDOT's 2020 layer says 4, but this is a quiet street, so 2."
    row["stress_adjustment_display"] = "map"
    assert segment_info.override_note(row) == row["stress_adjustment_note"]
    summary = {r["id"]: r for r in segment_info._summary_rows(row, {}, None)}
    assert summary["why"]["value"] == row["stress_adjustment_note"]
    row["stress_adjustment_display"] = "route_only"
    assert segment_info.override_note(row) == row["stress_adjustment_note"]


def test_a_route_only_note_is_the_road_panels_why_line_and_narrative() -> None:
    """The owner, 2026-12-09, of the Frederick Douglass bridge roadway's card ("Avoid: Rated
    from this road's own evidence."): "why not provide the evidence". Its row's approved
    public note is `route_only`, which before was never shown on a click."""
    row = _adjusted_row("frederick-douglass-bridge-roadway")
    row["stress_adjustment_note"] = (
        "Fast multi-lane bridge roadway; the Anacostia Riverwalk Trail on the bridge is the way"
        " across."
    )
    rows = {r["label"]: r for r in segment_info.stress_rows(row)}
    assert rows["Why"]["value"] == row["stress_adjustment_note"]
    assert "Note" not in rows
    assert segment_info.narrative(row, []) == row["stress_adjustment_note"]


def test_a_row_with_no_note_or_no_display_says_what_the_rating_rests_on() -> None:
    # Only a public, approved row's note and display are written to the segment (a hidden row
    # has neither); with none, what the rating rests on (`own_evidence_words`).
    row = _adjusted_row("east-anacostia-suitland-parkway")
    rows = {r["label"]: r for r in segment_info.stress_rows(row)}
    # Nothing known about it (no setting, no record, the kind only "Road"): the old words.
    assert rows["Why"]["value"] == segment_info.OWN_EVIDENCE_WORDS
    assert rows["Why"]["value"] == "Rated from this road's own evidence"
    row["stress_adjustment_note"] = "Freeway-grade highway with fast through traffic."
    row["stress_adjustment_display"] = None
    assert segment_info.override_note(row) is None


def _noteless_rural_row(**columns) -> dict:
    """Triumph Road's shape (the owner, 2026-12-21): a raters' LTS 2 on a rural road with no
    count, no posted speed and no lanes mapped, and no public note."""
    return {
        **_adjusted_row("wider-map-sweep-way", tier=2),
        "stress_adjustment_direction": "down",
        "stress_assumed": json.dumps(["maxspeed", "lanes"]),
        "road_urban": False,
        **columns,
    }


def test_a_noteless_rural_row_says_rural_and_what_is_missing() -> None:
    """The owner, 2026-12-21: "Some rural parts just have 'rated from this road's own
    evidence'. There needs to be more, is this area sparse from census data, etc"."""
    row = _noteless_rural_row()
    words = "Rural minor road; no traffic count or posted limit"
    rows = {r["label"]: r for r in segment_info.stress_rows(row, "Minor road")}
    assert rows["Why"]["value"] == words
    router = {"classification": "unclassified"}
    summary = {r["id"]: r for r in segment_info._summary_rows(row, router, None)}
    assert summary["why"]["value"] == words
    assert segment_info.narrative(row, [], "Minor road") == words + "."


def test_a_noteless_row_says_its_census_band_not_its_people_and_jobs() -> None:
    # The people and jobs are the Setting line's; the Why line keeps the band's word.
    row = _noteless_rural_row(setting_sq_mi=0.785, setting_people=20, setting_jobs=5)
    assert segment_info.why_words(row, "Minor road") == (
        "Remote minor road; no traffic count or posted limit"
    )
    row = _noteless_rural_row(setting_sq_mi=0.785, setting_people=900, setting_jobs=400)
    assert segment_info.why_words(row, "Minor road").startswith("Suburban minor road; ")


def test_a_noteless_row_says_its_recorded_speed_count_and_lanes() -> None:
    row = _noteless_rural_row(
        stress_assumed=json.dumps([]),
        road_speed_mph=45,
        volume_aadt=3712,
        volume_source="penndot",
        road_lanes=1,
    )
    assert segment_info.why_words(row, "Secondary road") == (
        "Rural two-lane secondary road, posted 45 mph (72 km/h), about 3,700 cars a day"
    )
    # One of the two missing: just that one.
    row = _noteless_rural_row(stress_assumed=json.dumps(["lanes"]), road_speed_mph=35)
    assert segment_info.why_words(row, "Minor road") == (
        "Rural minor road, posted 35 mph (56 km/h); no traffic count"
    )


def test_a_noteless_rows_lanes_add_the_fewer_way_and_say_one_way() -> None:
    row = _noteless_rural_row(
        stress_assumed=json.dumps(["maxspeed"]), road_lanes=2, road_lanes_fewer=1
    )
    assert segment_info.why_words(row, "Main road") == (
        "Rural three-lane main road; no traffic count or posted limit"
    )
    row = _noteless_rural_row(
        stress_assumed=json.dumps(["maxspeed"]), road_lanes=2, road_oneway=True
    )
    assert segment_info.why_words(row, "Main road") == (
        "Rural two-lane one-way main road; no traffic count or posted limit"
    )


def test_a_noteless_row_in_km_h_order_for_a_metric_rider_is_the_panels_turn() -> None:
    # The server says mph with km/h after, as every speed in the panel; the panel turns the pair
    # round for a metric rider (frontend lib/format.ts, unitsFirstDeep).
    row = _noteless_rural_row(stress_assumed=json.dumps(["lanes"]), road_speed_mph=35)
    assert "35 mph (56 km/h)" in segment_info.why_words(row, "Minor road")


def test_a_public_note_still_wins_over_the_roads_facts() -> None:
    row = _noteless_rural_row(
        stress_adjustment_note="Quiet farm road with long sightlines.",
        stress_adjustment_display="map",
    )
    rows = {r["label"]: r for r in segment_info.stress_rows(row, "Minor road")}
    assert rows["Why"]["value"] == "Quiet farm road with long sightlines."
    summary = {r["id"]: r for r in segment_info._summary_rows(row, {}, None)}
    assert summary["why"]["value"] == "Quiet farm road with long sightlines."
    assert segment_info.narrative(row, []) == "Quiet farm road with long sightlines."


GROUP_NOTE = "Country residential roads, typical counted member about 170 cars a day (VDOT)."


def _why_lines(row: dict, kind: str) -> set[str]:
    """The Why of the details, the summary and the card, which must agree."""
    details = {r["label"]: r for r in segment_info.stress_rows(row, kind)}["Why"]["value"]
    router = {"classification": "residential"}
    summary = {r["id"]: r for r in segment_info._summary_rows(row, router, None)}["why"]["value"]
    return {w.rstrip(".") for w in (details, summary, segment_info.narrative(row, [], kind))}


def test_a_groups_count_never_sits_beside_the_roads_own() -> None:
    """Old Bethel Church Road (the owner, 2026-12-26: "these vehicle counts disagree"): the card
    said 230 vehicles a day and its Why line 170, the usual count of the roads rated with it."""
    row = _noteless_rural_row(
        stress_adjustment_note=GROUP_NOTE,
        stress_adjustment_display="map",
        volume_aadt=230,
        volume_source="vdot",
    )
    kind = segment_info.road_kind({"classification": "residential"}, row)[0]
    assert _why_lines(row, kind) == {
        "Rural residential street, about 230 cars a day; no posted limit"
    }


def test_a_groups_count_never_sits_beside_an_estimate() -> None:
    """The estimate is also "typical of counted roads like this one", so 170 beside it would be
    two figures for the same thing."""
    row = _noteless_rural_row(
        stress_adjustment_note=GROUP_NOTE,
        stress_adjustment_display="map",
        volume_estimate=json.dumps({"aadt": 230, "low": 60, "high": 700, "source": "roads"}),
    )
    kind = segment_info.road_kind({"classification": "residential"}, row)[0]
    assert _why_lines(row, kind) == {"Rural residential street; no traffic count or posted limit"}


def test_a_groups_count_on_an_uncounted_road_is_said_as_other_roads() -> None:
    row = _noteless_rural_row(stress_adjustment_note=GROUP_NOTE, stress_adjustment_display="map")
    assert _why_lines(row, "Residential street") == {
        "Country residential roads; similar counted roads carry about 170 cars a day (VDOT)"
    }


@pytest.mark.parametrize(
    ("note", "plain"),
    [
        (
            "Town streets, median 200 cars a day where counted (VDOT); a few busier members.",
            "Town streets; similar counted roads carry about 200 cars a day (VDOT); "
            "a few are busier.",
        ),
        (
            "Minor roads; counts on half the miles give a median of 270 cars a day.",
            "Minor roads; similar counted roads carry about 270 cars a day.",
        ),
        (
            "Gravel country roads, about 1,070 cars a day typical (VDOT).",
            "Gravel country roads; similar counted roads carry about 1,070 cars a day (VDOT).",
        ),
        (
            "Streets such as Amy Drive, 25 mph default; ordinary members are quiet.",
            "Streets such as Amy Drive, 25 mph default; usually quiet.",
        ),
        (
            "Country state routes (SR 621), median 160, at most 580 cars a day (VDOT): quiet.",
            "Country state routes (SR 621); similar counted roads carry about 160, "
            "at most 580 cars a day (VDOT): quiet.",
        ),
        (
            "Country residential roads, no counts; ordinary member is a quiet back road.",
            "Country residential roads, no counts; mostly quiet back roads.",
        ),
        # This road's own range and count: as written.
        *[
            (own, own)
            for own in (
                "Herndon Parkway, 8,100 to 13,000 cars a day (median 10,000), no bike lane.",
                "Two-lane collector, about 6,200 cars a day (state count), no bike lane.",
                "Two-lane road with a grass median, 6,200 cars a day.",
                "Kerill Road, 1.4 miles in town, median about 850 cars a day.",
                "MD 24 expressway, two lanes each way, about 41,700 cars a day where counted.",
            )
        ],
    ],
)
def test_a_group_note_in_plain_words(note: str, plain: str) -> None:
    assert segment_info.plain_group_note(note) == plain


def test_a_roads_own_figures_stay_beside_its_count() -> None:
    note = "Two-lane collector, about 6,200 cars a day (state count), no bike lane."
    row = _noteless_rural_row(
        stress_adjustment_note=note, stress_adjustment_display="map", volume_aadt=6200
    )
    assert segment_info.override_note(row) == note


def test_montgomery_countys_five_keeps_its_own_words() -> None:
    row = _noteless_rural_row(stress_rule="override: stress adjustment moco-lts5-airpark-road")
    assert segment_info.own_evidence_words(row) is None


def test_an_avoid_roads_alley_mark_is_not_its_kind() -> None:
    """The graph marks every Avoid road `service=alley` for its entry charge; the owner,
    2026-12-09, of South Capitol St SE and New York Ave NE: "Also listed as an alley"."""
    road = {"use": "alley", "classification": "primary"}
    assert segment_info.road_kind(road, {}) == ("Main road", segment_info.ROUTER)
    trunk = {"use": "alley", "classification": "trunk"}
    assert segment_info.road_kind(trunk, {})[0] == "Major highway"
    # OSM's own alleys lose the mark in the graph and read as the service roads they are.
    assert segment_info.road_kind({"use": "service_road"}, {})[0] == "Service road"


def test_a_raters_row_reads_as_the_raters_not_an_owner_override() -> None:
    rows = {
        r["label"]: r
        for r in segment_info.stress_rows(_adjusted_row("east-anacostia-suitland-parkway"))
    }
    assert rows["Level"]["source"] == segment_info.RATERS == "RouteMaker's raters"
    assert rows["Why"]["value"] == "Rated from this road's own evidence"
    assert rows["Raters' reason"]["value"] == "Other"
    assert "Before the raters' rating" in rows


class TestTrailFacts:
    """The owner, 2026-10-19: a tapped mountain-bike trail says its surface and the like
    (`segment.trail_tags`, `routemaker.trail_facts`)."""

    TRAIL = {
        "bike_access_reason": "mtb",
        "mtb_only": True,
        "is_trail_class": True,
        "stress_tier": 1,
        "stress_rule": "path",
    }

    def test_a_trail_says_its_surface_as_mapped_in_place_of_unpaved(self) -> None:
        row = {
            **self.TRAIL,
            "is_unpaved": True,
            "trail_tags": {"surface": "dirt", "width": "0.6", "mtb:scale:uphill": "2"},
        }
        lines = {r["id"]: r["value"] for r in segment_info.summary_rows(row, {}, False)}
        assert lines["trail_surface"] == "Dirt"
        assert lines["width"] == "2 ft (0.6 m)"
        assert "surface" not in lines
        # Climbing is in the details only, with the rest.
        assert "uphill" not in lines
        riding = {r["label"]: r["value"] for r in segment_info.riding_rows(row)}
        assert riding["Climbing"] == "Hard in places (2 of 5)"
        assert riding["Trail surface"] == "Dirt"

    def test_a_trail_with_no_surface_mapped_keeps_the_shared_line(self) -> None:
        row = {**self.TRAIL, "is_unpaved": True, "trail_tags": '{"smoothness": "bad"}'}
        lines = {r["id"]: r["value"] for r in segment_info.summary_rows(row, {}, False)}
        assert lines["surface"] == "Unpaved"
        assert lines["smoothness"] == "Bumpy (wide tyres)"

    def test_another_way_never_says_trail_lines(self) -> None:
        row = {"is_trail_class": True, "is_unpaved": True, "trail_tags": {"surface": "dirt"}}
        assert segment_info.trail_rows(row) == []

    def test_a_tap_on_the_trail_layer_means_the_trail(self) -> None:
        def way(i, d, **kw):
            return {"osm_way_id": i, "distance_m": d, "map_class": "road", **kw}

        rows = [way(1, 2), way(2, 6, **self.TRAIL), way(3, 4, **self.TRAIL)]
        assert segment_info.choose(rows)["osm_way_id"] == 1
        assert segment_info.choose(rows, trail=True)["osm_way_id"] == 3
        # No trail near: the usual way.
        assert segment_info.choose([way(1, 2)], trail=True)["osm_way_id"] == 1


@db
class TestTappedTrail:
    """The owner, 2026-10-19: a tapped mountain-bike trail is described ahead of a road
    beside it, with no traffic lines, its own tags in words, and an elevation profile."""

    def test_the_tap_describes_the_trail_without_traffic_lines(
        self, client, segment_schemas, router
    ) -> None:
        live, _ = segment_schemas
        insert(live, 501, [SPOT, east(SPOT, 50)])
        trail = north(SPOT, 8)
        insert(
            live,
            502,
            [trail, east(trail, 50)],
            is_trail_class=True,
            is_unpaved=True,
            bike_access_reason="mtb",
            mtb_only=True,
            mtb_name="Loop 3",
            trail_tags=json.dumps({"surface": "dirt", "trail_visibility": "good"}),
        )
        router.answers = {"bicycle": [edge(501)], "pedestrian": [edge(502, use="path")]}
        assert get(client).json()["osm_way_id"] == 501
        body = client.get(
            INFO, {"lat": SPOT[1], "lon": SPOT[0], "trail": "true"}, **fresh_client()
        ).json()
        assert body["osm_way_id"] == 502 and body["mtb_trail"] is True
        # The mountain-bike class: Gravel, Mountain Goat and Mountain Bike route through it,
        # unrated, so at Mountain Bike's unrated level.
        assert body["trail_open"] == "offroad" and body["trail_level"] == 2
        lines = summary(body)
        assert "Trail surface: Dirt" in lines and "Trail visibility: Easy to follow" in lines
        assert not any(line.startswith("Traffic stress") for line in lines)
        assert {s["id"] for s in body["sections"]}.isdisjoint({"stress", "traffic"})

    def test_a_table_built_before_v0_10_0_answers_a_green_trail(
        self, client, segment_schemas, router
    ) -> None:
        """The live table and graphs of an older build (no `hazard`, no `trail_tags`): the
        tap answers, with no hazard or trail lines, and green singletrack stays the Mountain
        Bike ride type's, as those graphs route it."""
        live, _ = segment_schemas
        with connection.cursor() as cursor:
            for column in ("hazard", "trail_tags"):
                cursor.execute(f"ALTER TABLE {live}.segment DROP COLUMN {column} CASCADE")
        segment_info.forget_columns()
        trail = north(SPOT, 8)
        insert(
            live,
            506,
            [trail, east(trail, 50)],
            is_trail_class=True,
            bike_access_reason="singletrack",
            mtb_only=True,
            mtb_level=1,
        )
        router.answers = {"pedestrian": [edge(506, use="path")]}
        body = client.get(
            INFO, {"lat": trail[1], "lon": trail[0], "trail": "true"}, **fresh_client()
        ).json()
        assert body["osm_way_id"] == 506 and body["mtb_trail"] is True
        assert body["trail_open"] == "mtb"
        assert not any("Gravel" in line for line in summary(body))
        assert not any(line.startswith("Watch for") for line in summary(body))

    def test_the_profile_is_the_routers_heights_along_the_trail(
        self, client, segment_schemas, router, monkeypatch
    ) -> None:
        from core import routing, trailprofile

        live, _ = segment_schemas
        trail = north(SPOT, 8)
        insert(live, 503, [trail, north(trail, 100)], bike_access_reason="mtb", mtb_only=True)
        insert(live, 504, [SPOT, east(SPOT, 50)])

        def fake(variant, endpoint, payload, deadline):
            assert endpoint == "height"
            return {"height": [20.0 + i for i in range(len(payload["shape"]))]}

        monkeypatch.setattr(routing, "_call", fake)
        trailprofile._kept.clear()
        body = client.get("/api/trails/503/profile", **fresh_client()).json()
        assert body["way"] == 503 and body["length_m"] == 100
        assert body["gain_m"] > 0 and body["loss_m"] == 0
        # Its two ends, so the chart can say which way it runs (south to north here).
        assert body["start"] == [round(trail[0], 6), round(trail[1], 6)]
        assert body["end"][1] > body["start"][1]
        # And its line, which the map lights up from end to end.
        assert body["line"][0] == body["start"] and body["line"][-1] == body["end"]
        # Ridden both ways: no oneway, so the chart may run it north to south.
        assert "oneway" not in body or body["oneway"] is None
        # A road is not a trail: no profile is drawn for it.
        assert client.get("/api/trails/504/profile", **fresh_client()).status_code == 404
        assert client.get("/api/trails/999999/profile", **fresh_client()).status_code == 404

    def test_a_one_way_trail_says_which_way_it_is_ridden(
        self, client, segment_schemas, router, monkeypatch
    ) -> None:
        """The owner, 2026-11-03: "One way should keep it's one way" (the chart keeps the
        way it is ridden) and "Make that clear when clicking on it too" (the panel says so)."""
        from core import routing, trailprofile

        live, _ = segment_schemas
        trail = north(SPOT, 8)
        insert(
            live,
            507,
            [trail, north(trail, 100)],
            bike_access_reason="mtb",
            mtb_only=True,
            trail_tags=json.dumps({"oneway": "-1", "surface": "dirt"}),
        )
        monkeypatch.setattr(
            routing,
            "_call",
            lambda variant, endpoint, payload, deadline: {"height": [20.0] * len(payload["shape"])},
        )
        trailprofile._kept.clear()
        body = client.get("/api/trails/507/profile", **fresh_client()).json()
        assert body["oneway"] == "backward"
        info = client.get(
            INFO, {"lat": trail[1], "lon": trail[0], "trail": "true"}, **fresh_client()
        ).json()
        assert any(line.startswith("One way") for line in summary(info))

    def test_a_router_down_is_503_and_a_refusal_is_not_kept(
        self, client, segment_schemas, router, monkeypatch
    ) -> None:
        from core import routing, trailprofile

        live, _ = segment_schemas
        trail = north(SPOT, 8)
        insert(
            live,
            505,
            [trail, north(trail, 100)],
            bike_access_reason="singletrack",
            mtb_only=True,
            mtb_level=3,
        )
        info = client.get(
            INFO, {"lat": trail[1], "lon": trail[0], "trail": "true"}, **fresh_client()
        ).json()
        # Rated singletrack above Gravel's cap (green, the owner's choice of 2026-10-19):
        # Mountain Bike alone, at its level.
        assert info["trail_open"] == "mtb" and info["trail_level"] == 3
        trailprofile._kept.clear()
        answers = iter([routing.RouterUnavailable("down"), routing.RouterRefused(400, None, "no")])

        def fake(variant, endpoint, payload, deadline):
            answer = next(answers, None)
            if isinstance(answer, Exception):
                raise answer
            return {"height": [20.0] * len(payload["shape"])}

        monkeypatch.setattr(routing, "_call", fake)
        assert client.get("/api/trails/505/profile", **fresh_client()).status_code == 503
        assert client.get("/api/trails/505/profile", **fresh_client()).status_code == 404
        # The refusal was not kept: the next ask is answered.
        assert client.get("/api/trails/505/profile", **fresh_client()).status_code == 200


@pytest.mark.parametrize(
    ("row", "grade"),
    [
        ({"volume_aadt": 6400, "road_speed_mph": 50}, "measured"),
        ({"volume_aadt": 6400, "road_speed_mph": None}, "part_assumed"),
        ({"volume_aadt": None, "road_speed_mph": 30}, "part_assumed"),
        ({}, "inferred"),
        # An own-picks row rests on its facts like any other level...
        ({"stress_adjustment_id": "md-own-g00007-1"}, "inferred"),
        # ...but the owner's own edit in the road panel is checked by a rider.
        ({"stress_adjustment_id": "edit-12"}, "rider_checked"),
        ({"is_trail_class": True}, None),
    ],
)
def test_how_sure_a_level_is(row, grade) -> None:
    """The evidence grade (backlog 2026-11-12 item 6): what the level rests on."""
    assert segment_info.evidence_grade(row) == grade


def test_the_details_say_how_sure_the_level_is() -> None:
    row = {"stress_tier": 2, "stress_rule": "mixed traffic", "volume_aadt": None}
    rows = {r["label"]: r for r in segment_info.stress_rows(row)}
    assert rows["How sure"]["value"] == (
        "Inferred from surroundings: no traffic count and no known speed limit"
    )


def test_a_last_resort_sidewalk_says_so_in_place_of_a_level() -> None:
    """The owner, 2026-11-14: "we should have a special last resort tag". The 3 or 4 on a
    ridden sidewalk is how the router prices it, not a rating of its stress."""
    from routemaker import sidewalks

    for rule in (sidewalks.RULE, sidewalks.LAST_RESORT_RULE):
        row = {"stress_tier": 4, "stress_half": False, "stress_rule": rule}
        assert segment_info.is_last_resort(row)
        rows = {r["label"]: r for r in segment_info.stress_rows(row)}
        assert rows["Level"]["value"] == "Last resort: sidewalk"
        assert "LTS 4:" not in rows["Level"]["value"]
        assert rows["Why"]["value"].startswith("Sidewalk")
    # A rated way, and a sidewalk a rating row covers, keep their level.
    road = {"stress_tier": 4, "stress_half": False, "stress_rule": "mixed traffic, 35 mph"}
    assert not segment_info.is_last_resort(road)
    assert segment_info.stress_rows(road)[0]["value"].startswith("LTS 4")
    assert not segment_info.is_last_resort(_adjusted_row("rerate-x", tier=2))
