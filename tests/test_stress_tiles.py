"""GET /tiles/stress/{z}/{x}/{y}.pbf, per the SHARED API CONTRACT.

Against a real live segment table (the `segment_schemas` fixture), because the
tiles are PostGIS's ST_AsMVT and a stand-in would test nothing about them. The
tiles are decoded with `tests/mvt.py` and asserted on what they carry: the
layer, each feature's properties, where its lines fall, and which classes of
segment each zoom level keeps.
"""

from __future__ import annotations

import json
import math
from collections import Counter

import pytest
from django.conf import settings
from django.db import connection
from mvt import decode
from test_ratelimit import in_one_window

from core import ratelimit, stress_tiles
from pipeline.schema import (
    create_segment_schema,
    drop_segment_schema,
    trails_predicate,
)
from routemaker import flow, sidewalks
from routemaker.classes import (
    SIDEWALK_CLASS_HIGHWAY,
    TRAIL_CLASS_HIGHWAY,
    TRAIL_NETWORK_HIGHWAY,
    TrailKind,
    trail_kind,
)
from routemaker.stress import classify, trail_rule

db = pytest.mark.django_db(transaction=True)

FAR_AWAY = (-80.0, 40.44)  # Pittsburgh, outside the box


def tile_of(lon: float, lat: float, z: int) -> tuple[int, int, int]:
    n = 2**z
    x = int((lon + 180) / 360 * n)
    y = int((1 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2 * n)
    return z, x, y


def _centre_of_z16_tile(lon: float, lat: float) -> tuple[float, float]:
    west, south, east, north = stress_tiles.tile_bounds(*tile_of(lon, lat, 16))
    return (west + east) / 2, (south + north) / 2


# The middle of the z16 tile near the White House. Tiles nest, so every line
# drawn around it (inside about 0.0043 degrees of latitude and 0.0055 of
# longitude) is inside the tile containing it at every zoom from 10 to 16.
CENTRE = _centre_of_z16_tile(-77.0300, 38.8990)


def url(z: int, x: int, y: int) -> str:
    return f"/tiles/stress/{z}/{x}/{y}.pbf"


OPEN, SIDEPATH, CLOSED = TrailKind.OPEN, TrailKind.SIDEPATH, TrailKind.CLOSED

# (label, tier, rule, trail, unpaved): one of each class the levels treat
# differently. Each is a 170 m east-west line at its own latitude, 28 m apart.
# The plain trail texts are a table from before the rebuild recorded what a
# bicycle may do on a trail (`trail_kind`); the kinds follow. Unpaved differs
# between kinds the levels treat differently, so a level that kept one in
# place of the other would not draw the same classes.
CLASSES = [
    ("quiet street", 1, "mixed traffic, 20 mph or below, single lane", False, False),
    ("unpaved street", 1, "mixed traffic, 20 mph or below, single lane", False, True),
    ("unknown surface", 1, "mixed traffic, 20 mph or below, single lane", False, None),
    ("residential", 2, "mixed traffic, 25 mph, single lane", False, False),
    ("collector", 3, "mixed traffic, 30 mph, single lane", False, False),
    ("arterial", 4, "mixed traffic, 35 mph or above", False, False),
    *[(h, 1, trail_rule(h), True, h in TRAIL_NETWORK_HIGHWAY) for h in sorted(TRAIL_CLASS_HIGHWAY)],
    ("open path", 1, trail_rule("path", OPEN), True, True),
    ("footway open to bicycles", 1, trail_rule("footway", OPEN), True, True),
    ("sidepath", 1, trail_rule("footway", SIDEPATH), True, False),
    ("hiking trail, no bicycles", 1, trail_rule("path", CLOSED), True, False),
]


def props(tier, trail, unpaved) -> tuple:
    return (tier, trail, unpaved)


def insert(schema: str, rows) -> None:
    """The rows, each with the facility the rebuild writes for its rule (the
    stand-in's, FACILITY_OF, which a test holds to routemaker.facility)."""
    with connection.cursor() as cursor:
        for i, (_label, tier, rule, trail, unpaved) in enumerate(rows):
            lon, lat = CENTRE[0] - 0.001, CENTRE[1] - 0.0018 + i * 0.00025
            cursor.execute(
                f"INSERT INTO {schema}.segment (osm_way_id, ordinal, geometry, stress_tier, "
                "stress_rule, is_trail_class, is_unpaved, facility) VALUES "
                "(%s, 0, ST_MakeLine(ST_MakePoint(%s, %s), ST_MakePoint(%s, %s)), %s, %s, %s, %s, "
                "%s)",
                [
                    1000 + i, lon, lat, lon + 0.002, lat, tier, rule, trail, unpaved,
                    FACILITY_OF.get(rule, "none"),
                ],
            )  # fmt: skip


@pytest.fixture
def segment_schemas(segment_schemas):
    """The schemas as the other fixtures see them, with every way on a long route.

    The zoomed-out tiles keep only the long trails (OWNER-DECISIONS 375), by
    columns the rows of the tests below do not set; a way on a long route
    (`trail_route` 3) is kept at every zoom, so these tests are about the
    classes and not the rule. TestLongTrails sets the columns itself.
    """
    for name in segment_schemas[:2]:
        with connection.cursor() as cursor:
            cursor.execute(f"ALTER TABLE {name}.segment ALTER COLUMN trail_route SET DEFAULT 3")
            # And a table from before the ride layer's column (OWNER-DECISIONS 391), which draws
            # z12-13 as it did: the paths and the roads at LTS 3 and above. TestRideLayer adds it.
            cursor.execute(f"ALTER TABLE {name}.segment DROP COLUMN calm_run_m")
            # And from before the roadside column (403), which TestRoadside adds.
            cursor.execute(f"ALTER TABLE {name}.segment DROP COLUMN roadside")
            # And from before the mountain-bike level (456), which TestMtbLevel adds.
            cursor.execute(f"ALTER TABLE {name}.segment DROP COLUMN mtb_level")
            # And from before the mountain-bike trail's name (2026-10-10), which TestMtbName adds.
            cursor.execute(f"ALTER TABLE {name}.segment DROP COLUMN mtb_name")
    return segment_schemas


@pytest.fixture
def live(segment_schemas):
    live, _staging = segment_schemas
    insert(live, CLASSES)
    return live


def classes_in(body: bytes) -> Counter:
    """How many lines the tile draws of each class. Lines, not features: a
    merged tile draws a class as one feature, and a sidewalk and a cycleway
    carry the same properties, so only the count tells them apart."""
    layers = decode(body)
    assert set(layers) == {"stress"}
    drawn = Counter()
    for f in layers["stress"].features:
        key = props(
            f.properties.get("tier"), f.properties.get("trail"), f.properties.get("unpaved")
        )
        drawn[key] += len(f.lines)
    return drawn


def expected(keep) -> Counter:
    return Counter(
        props(tier, trail, unpaved)
        for _label, tier, rule, trail, unpaved in CLASSES
        if keep(tier, rule)
    )


# Written out rather than read from pipeline.schema, so the tests hold the
# schema's sets to the rule rather than to themselves.
SIDEWALK_RULES = {trail_rule(h) for h in ("footway", "pedestrian", "steps")}
BIKE_TRAILS = ("bridleway", "cycleway", "footway", "path", "pedestrian")
FACILITY_OF = {
    **{trail_rule(h, OPEN): "path" for h in BIKE_TRAILS},
    trail_rule("cycleway"): "path",
    **{trail_rule(h, SIDEPATH): "protected" for h in BIKE_TRAILS},
}
# What the zoomed-out tiles draw from a table without the facility column: the
# rules the stand-in calls a path (owner, 2026-09-28: "Zoomed out just show the
# trails.").
PATH_RULES = {rule for rule, facility in FACILITY_OF.items() if facility == "path"}
# And the roadside trails (owner, 2026-09-29: "Show roadside trails
# (Recommended)"): the protected ways that are trails of their own - every
# protected rule the stand-in has is a sidepath, a trail-class way.
TRAILS_RULES = PATH_RULES | {r for r, facility in FACILITY_OF.items() if facility == "protected"}


class TestClasses:
    def test_the_two_trail_kinds_partition_trail_class(self) -> None:
        assert TRAIL_NETWORK_HIGHWAY | SIDEWALK_CLASS_HIGHWAY == TRAIL_CLASS_HIGHWAY
        assert not TRAIL_NETWORK_HIGHWAY & SIDEWALK_CLASS_HIGHWAY
        assert {"cycleway", "path", "bridleway"} <= TRAIL_NETWORK_HIGHWAY
        assert "footway" in SIDEWALK_CLASS_HIGHWAY

    @pytest.mark.parametrize(
        ("tags", "kind"),
        [
            ({"highway": "cycleway"}, OPEN),
            ({"highway": "path"}, OPEN),
            ({"highway": "path", "bicycle": "no"}, CLOSED),
            ({"highway": "path", "bicycle": "dismount"}, CLOSED),
            ({"highway": "path", "bicycle": "private"}, CLOSED),
            ({"highway": "path", "access": "private"}, CLOSED),
            ({"highway": "path", "access": "private", "bicycle": "yes"}, OPEN),
            ({"highway": "bridleway"}, CLOSED),
            ({"highway": "bridleway", "bicycle": "permissive"}, OPEN),
            ({"highway": "footway"}, None),
            ({"highway": "footway", "bicycle": "no"}, None),
            ({"highway": "footway", "bicycle": "yes"}, OPEN),
            ({"highway": "footway", "bicycle": "designated"}, OPEN),
            ({"highway": "footway", "footway": "sidewalk", "bicycle": "designated"}, SIDEPATH),
            ({"highway": "footway", "footway": "sidewalk", "bicycle": "yes"}, None),
            ({"highway": "path", "is_sidepath": "yes"}, SIDEPATH),
            ({"highway": "cycleway", "separation": "kerb"}, SIDEPATH),
            ({"highway": "cycleway", "separation": "solid_line"}, OPEN),
            ({"highway": "pedestrian", "bicycle": "yes"}, OPEN),
            ({"highway": "steps", "bicycle": "yes"}, None),
            # A crossing, or its refuge, is not a path away from the road -
            # unless it is signed for bicycles or is a cycleway, when it
            # carries its trail across (routemaker.facility, the merged rule).
            ({"highway": "footway", "footway": "crossing", "bicycle": "yes"}, None),
            ({"highway": "footway", "footway": "crossing", "bicycle": "designated"}, OPEN),
            ({"highway": "footway", "footway": "traffic_island", "bicycle": "yes"}, None),
            ({"highway": "footway", "footway": "traffic_island", "bicycle": "designated"}, None),
            ({"highway": "path", "footway": "crossing"}, TrailKind.NO_FACILITY),
            ({"highway": "path", "path": "traffic_island"}, TrailKind.NO_FACILITY),
            ({"highway": "cycleway", "footway": "crossing"}, OPEN),
            ({"highway": "cycleway", "cycleway": "traffic_island"}, TrailKind.NO_FACILITY),
            ({"highway": "path", "footway": "crossing", "bicycle": "no"}, CLOSED),
            # A trail's own crossing of a road stays the trail's.
            ({"highway": "cycleway", "cycleway": "crossing"}, OPEN),
            # A sidewalk is one whichever key maps it (review cm2).
            ({"highway": "path", "path": "sidewalk", "bicycle": "designated"}, SIDEPATH),
            ({"highway": "cycleway", "cycleway": "sidewalk", "bicycle": "designated"}, SIDEPATH),
            ({"highway": "cycleway", "cycleway": "sidewalk"}, TrailKind.NO_FACILITY),
            ({"highway": "path", "path": "sidewalk", "bicycle": "yes"}, TrailKind.NO_FACILITY),
            # A separation is read one value at a time (review cm2).
            ({"highway": "cycleway", "separation:left": "kerb;flex_post"}, SIDEPATH),
            ({"highway": "cycleway", "separation": "solid_line;kerb"}, SIDEPATH),
            ({"highway": "cycleway", "separation": "solid_line;buffer"}, OPEN),
        ],
    )
    def test_what_a_bicycle_may_do_on_a_trail_is_recorded(self, tags, kind) -> None:
        """The routing lane's rule for trails (routemaker.facility on
        wip/dials), which the stopgap facility has to match."""
        assert trail_kind(tags) == kind
        result = classify(tags)
        assert result.tier == 1
        assert result.rule == trail_rule(tags["highway"], kind)

    @pytest.mark.parametrize(
        "tags",
        [
            {"highway": "path", "bicycle": "no", "name": "Appalachian Trail"},
            {"highway": "footway", "footway": "crossing", "bicycle": "yes"},
            {"highway": "path", "footway": "crossing"},
            {"highway": "cycleway", "cycleway": "sidewalk"},
        ],
    )
    def test_a_barred_trail_a_crossing_or_a_sidewalk_is_neither_network_nor_path(
        self, tags
    ) -> None:
        """Whatever the kind, the recorded rule of these is not one the zoomed-out
        map keeps nor one the stand-in facility calls a path - including the
        plain text a table from before the kinds holds for a cycleway or path."""
        rule = classify(tags).rule
        assert rule not in PATH_RULES
        assert rule not in FACILITY_OF

    @pytest.mark.parametrize(
        "tags",
        [
            {"highway": "cycleway"},
            {"highway": "path"},
            {"highway": "path", "bicycle": "no"},
            {"highway": "footway"},
            {"highway": "footway", "bicycle": "yes"},
            {"highway": "footway", "footway": "sidewalk", "bicycle": "designated"},
            {"highway": "footway", "footway": "sidewalk", "bicycle": "yes"},
            {"highway": "path", "is_sidepath": "yes"},
            {"highway": "cycleway", "separation": "kerb"},
            {"highway": "footway", "footway": "crossing", "bicycle": "designated"},
            {"highway": "footway", "footway": "crossing", "bicycle": "yes"},
            {"highway": "cycleway", "footway": "crossing"},
            {"highway": "path", "footway": "crossing"},
            {"highway": "cycleway", "cycleway": "traffic_island"},
            {"highway": "footway", "footway": "traffic_island", "bicycle": "designated"},
            {"highway": "bridleway", "bicycle": "permissive"},
            {"highway": "pedestrian", "bicycle": "yes"},
            {"highway": "steps", "bicycle": "yes"},
        ],
    )
    def test_the_overlay_draws_the_facility_routing_reads(self, tags) -> None:
        """The facility a table without the column is drawn with (derived from
        the recorded rule) is the one the rebuild writes to the column from
        `routemaker.facility` - the rule routing reads - for every trail-class
        way a path or a protected lane can be (PUBLIC-TILES merge)."""
        from routemaker import facility

        derived = FACILITY_OF.get(classify(tags).rule, "none")
        assert derived == facility.facility(tags).value

    def test_the_schema_holds_the_trail_rules_the_tests_do(self) -> None:
        from pipeline import schema

        assert schema.PATH_RULES == PATH_RULES
        for rule in SIDEWALK_RULES:
            assert rule not in schema.PATH_RULES

    def test_the_trail_network_keeps_its_bridleways(self) -> None:
        assert "bridleway" in TRAIL_NETWORK_HIGHWAY


@db
class TestContract:
    def test_a_street_zoom_tile_carries_every_segment_with_its_properties(
        self, client, live
    ) -> None:
        response = client.get(url(*tile_of(*CENTRE, 14)))
        assert response.status_code == 200
        assert response["Content-Type"] == stress_tiles.CONTENT_TYPE
        layer = decode(response.content)["stress"]
        assert len(layer.features) == len(CLASSES)
        assert classes_in(response.content) == expected(lambda tier, rule: True)
        for feature in layer.features:
            assert feature.type == 2  # LINESTRING
            assert set(feature.properties) <= {
                "tier", "trail", "unpaved", "facility", "car_free", "map_class", "separate_bikeway"
            }  # fmt: skip
            assert isinstance(feature.properties["trail"], bool)

    def test_an_unknown_surface_is_left_out_rather_than_called_paved(self, client, live) -> None:
        features = decode(client.get(url(*tile_of(*CENTRE, 14))).content)["stress"].features
        unknown = [f for f in features if "unpaved" not in f.properties]
        assert len(unknown) == 1
        assert unknown[0].properties == {"tier": 1, "trail": False, "facility": "none"}

    def test_lines_are_drawn_where_the_segments_are(self, client, live) -> None:
        z, x, y = tile_of(*CENTRE, 14)
        layer = decode(client.get(url(z, x, y)).content)["stress"]
        west, south, east, north = stress_tiles.tile_bounds(z, x, y)
        lon0 = CENTRE[0] - 0.001
        want_x = (lon0 - west) / (east - west) * layer.extent
        want_x_end = (lon0 + 0.002 - west) / (east - west) * layer.extent
        starts = sorted(line[0][0] for f in layer.features for line in f.lines)
        ends = sorted(line[-1][0] for f in layer.features for line in f.lines)
        assert all(abs(s - want_x) <= 2 for s in starts)
        assert all(abs(e - want_x_end) <= 2 for e in ends)

        def mercator(lat):
            return math.asinh(math.tan(math.radians(lat)))

        # Tile y runs north to south. Row 0 is the quiet street, row 5 the arterial.
        for row, tier in ((0, 1), (5, 4)):
            lat = CENTRE[1] - 0.0018 + row * 0.00025
            want_y = (mercator(north) - mercator(lat)) / (mercator(north) - mercator(south))
            (feature,) = [
                f
                for f in layer.features
                if f.properties
                == {"tier": tier, "trail": False, "unpaved": False, "facility": "none"}
            ]
            assert abs(feature.lines[0][0][1] - want_y * layer.extent) <= 2

    @pytest.mark.parametrize("z", [stress_tiles.MIN_ZOOM - 1, stress_tiles.MAX_ZOOM + 1, 3])
    def test_outside_the_zooms_served_the_tile_is_empty_not_missing(self, client, live, z) -> None:
        response = client.get(url(*tile_of(*CENTRE, z)))
        assert response.status_code == 200
        assert response.content == b""
        assert "public" in response["Cache-Control"]

    # Just past one side of the box and inside the other three.
    BEYOND = {
        "west": (-78.5, 39.0),
        "east": (-75.7, 39.0),
        "south": (-77.0, 37.85),
        "north": (-77.0, 40.05),
        "far away": FAR_AWAY,
    }

    @pytest.mark.parametrize("side", list(BEYOND))
    @pytest.mark.parametrize("z", [10, 14, 16])
    def test_outside_the_coverage_box_the_tile_is_empty(
        self, client, segment_schemas, side, z
    ) -> None:
        live, _ = segment_schemas
        lon, lat = self.BEYOND[side]
        west, south, east, north = stress_tiles.tile_bounds(*tile_of(lon, lat, z))
        c_west, c_south, c_east, c_north = settings.COVERAGE_BBOX
        beyond = {
            "west": east < c_west,
            "east": west > c_east,
            "south": north < c_south,
            "north": south > c_north,
        }
        if side != "far away":
            assert [k for k, v in beyond.items() if v] == [side]
        # A segment there would be drawn if the box were not consulted.
        with connection.cursor() as cursor:
            cursor.execute(
                f"INSERT INTO {live}.segment (osm_way_id, ordinal, geometry, stress_tier, "
                "stress_rule) VALUES (1, 0, ST_MakeLine(ST_MakePoint(%s, %s), "
                "ST_MakePoint(%s, %s)), 4, 'x')",
                [lon, lat, lon + 0.001, lat],
            )
        response = client.get(url(*tile_of(lon, lat, z)))
        assert response.status_code == 200
        assert response.content == b""

    def test_a_tile_on_the_coverage_edge_is_drawn(self, client, segment_schemas) -> None:
        """The box test is an overlap, not containment: a tile straddling the
        edge still has the segments inside it."""
        live, _ = segment_schemas
        west, south, _east, _north = settings.COVERAGE_BBOX
        lon, lat = west + 0.0005, south + 0.3
        with connection.cursor() as cursor:
            cursor.execute(
                f"INSERT INTO {live}.segment (osm_way_id, ordinal, geometry, stress_tier, "
                "stress_rule) VALUES (1, 0, ST_MakeLine(ST_MakePoint(%s, %s), "
                "ST_MakePoint(%s, %s)), 4, 'x')",
                [lon, lat, lon + 0.002, lat],
            )
        z, x, y = tile_of(lon, lat, 14)
        assert stress_tiles.tile_bounds(z, x, y)[0] < west
        assert classes_in(client.get(url(z, x, y)).content) == {(4, False, None): 1}

    @pytest.mark.parametrize("address", [(14, 2**14, 0), (14, 0, 2**14), (31, 0, 0)])
    def test_a_coordinate_that_is_not_a_tile_is_400(self, client, live, address) -> None:
        response = client.get(url(*address))
        assert response.status_code == 400
        assert response.json()["error"]

    def test_no_sign_in_and_only_get_or_head(self, client, live) -> None:
        path = url(*tile_of(*CENTRE, 14))
        assert client.get(path).status_code == 200
        assert client.head(path).status_code == 200
        assert client.post(path).status_code == 405

    def test_before_any_build_is_promoted_it_is_404(self, client, segment_schemas) -> None:
        """The front end hides the overlay while tiles 404."""
        live, _ = segment_schemas
        drop_segment_schema(live)
        response = client.get(url(*tile_of(*CENTRE, 14)))
        assert response.status_code == 404
        assert response.json()["error"]


@db
class TestLevels:
    """Which segments each level of detail keeps, by class."""

    @pytest.mark.parametrize("z", [14, 15, 16])
    def test_from_z14_every_class(self, client, live, z) -> None:
        assert classes_in(client.get(url(*tile_of(*CENTRE, z))).content) == expected(
            lambda tier, rule: True
        )

    @pytest.mark.parametrize("z", [12, 13])
    def test_from_z12_every_class(self, client, live, z) -> None:
        """The owner, 2026-10-17: "Show traffic stress a couple more zoom levels up", then,
        of the busy roads and every street, "Both from 12"."""
        got = classes_in(client.get(url(*tile_of(*CENTRE, z))).content)
        assert got == expected(lambda tier, rule: True)
        assert got[(1, False, False)] and got[(4, False, False)]

    @pytest.mark.parametrize("z", [7, 10, 11])
    def test_zoomed_out_only_the_paths_and_trails(self, client, live, z) -> None:
        """The owner, 2026-09-28: "Zoomed out just show the trails." - no
        road, however busy, and no trail a bicycle may not ride; and
        2026-09-29, "Show roadside trails (Recommended)" - the sidepath is
        kept."""
        got = classes_in(client.get(url(*tile_of(*CENTRE, z))).content)
        assert got == expected(lambda tier, rule: rule in TRAILS_RULES)
        assert expected(lambda tier, rule: rule in TRAILS_RULES and rule not in PATH_RULES)
        assert got

    @pytest.mark.parametrize("level", ["TRAILS", "TRAILS_NEAR"])
    def test_the_trails_levels_draw_at_a_z12_tiles_detail(self, level) -> None:
        """Round-1 mutant P13: 2048 units a side at z12 is a unit of 4.8 m, which
        merges the two carriageways of a trail beside a road into one line."""
        trails = getattr(stress_tiles, level)
        assert (trails.extent, trails.buffer) == (4096, 32)
        assert trails.merged
        assert trails.predicate is trails_predicate

    def test_the_roads_come_in_at_their_named_zooms(self) -> None:
        """ "Zoom less than 12, show just bike paths and the metro/MARC. 12 and
        13, show LTS 3+, 14+ show show the quiet streets." (OWNER-DECISIONS 73); from
        2026-10-05 12 and 13 were the ride layer (391); and from 2026-10-17 every street
        from 12: "Both from 12". Merged at z12-13, one feature a segment from z14."""
        assert (stress_tiles.QUIET_STREETS_MIN_ZOOM, stress_tiles.SEGMENTS_MIN_ZOOM) == (12, 14)
        assert stress_tiles.level_for(7) is stress_tiles.level_for(9) is stress_tiles.TRAILS
        assert stress_tiles.level_for(10) is stress_tiles.TRAILS
        assert stress_tiles.level_for(11) is stress_tiles.TRAILS_NEAR
        assert stress_tiles.level_for(12) is stress_tiles.level_for(13) is stress_tiles.STREETS
        assert stress_tiles.level_for(14) is stress_tiles.FULL
        streets = stress_tiles.STREETS
        assert (streets.merged, streets.predicate, streets.where, streets.long_trails) == (
            True,
            None,
            None,
            None,
        )
        assert (streets.extent, streets.buffer) == (4096, 32)
        assert not stress_tiles.FULL.merged

    @pytest.mark.parametrize(
        ("z", "rows", "want"),
        [
            (
                10,
                [("paved path", 1, trail_rule("cycleway", OPEN), True, False)] * 4
                + [("open path", 1, trail_rule("path", OPEN), True, True)] * 3,
                {(1, True, False): [4], (1, True, True): [3]},
            ),
            (
                13,
                [CLASSES[5]] * 4 + [CLASSES[4]] * 3,
                {(4, False, False): [4], (3, False, False): [3]},
            ),
        ],
    )
    def test_below_z14_one_feature_per_class(self, client, segment_schemas, z, rows, want):
        """What keeps the zoomed-out tiles small: a class's segments are one
        feature, not one each, and they keep that class's properties."""
        live, _ = segment_schemas
        insert(live, rows)
        layer = decode(client.get(url(*tile_of(*CENTRE, z))).content)["stress"]
        by_class = {}
        for f in layer.features:
            key = (f.properties["tier"], f.properties["trail"], f.properties["unpaved"])
            by_class.setdefault(key, []).append(len(f.lines))
        assert by_class == want

    def test_each_zoom_has_one_level(self) -> None:
        levels = [stress_tiles.level_for(z) for z in range(stress_tiles.MIN_ZOOM, 17)]
        assert levels[0] is stress_tiles.TRAILS
        assert levels[-1] is stress_tiles.FULL
        assert [lv.min_zoom for lv in dict.fromkeys(levels)] == sorted(
            lv.min_zoom for lv in stress_tiles.LEVELS
        )

    def test_the_legend_names_the_zooms_the_levels_start_at(self) -> None:
        """The front end's legend says what is drawn at which zoom, from
        STRESS_ZOOMS in mapStyle.ts, and its source asks for nothing past the
        deepest zoom drawn ahead; those have to be these."""
        import re
        from pathlib import Path

        from core import tile_cache

        source = (
            Path(__file__).resolve().parents[1] / "frontend" / "src" / "lib" / "mapStyle.ts"
        ).read_text()
        block = re.search(r"STRESS_ZOOMS\s*=\s*\{([^}]*)\}", source)
        assert block, "mapStyle.ts no longer declares STRESS_ZOOMS"
        zooms = {k: int(v) for k, v in re.findall(r"(\w+):\s*(\d+)", block.group(1))}
        assert zooms == {
            "min": stress_tiles.MIN_ZOOM,
            "quiet": stress_tiles.QUIET_STREETS_MIN_ZOOM,
            "max": tile_cache.PREDRAW_MAX_ZOOM,
        }

    def test_the_front_end_thins_its_lines_at_the_zooms_the_long_trail_levels_start_at(
        self,
    ) -> None:
        """The front end's zoomed-out widths step at z11, where TRAILS_NEAR starts
        (correctness review NIT 7 of ZOOMED-TRAILS), and its legend gives the
        paved run bars the levels use."""
        import re
        from pathlib import Path

        from pipeline import schema

        frontend = Path(__file__).resolve().parents[1] / "frontend" / "src"
        style = (frontend / "stressStyle.js").read_text()
        near = re.search(r"export const ZOOMED_OUT_NEAR_ZOOM = (\d+);", style)
        full = re.search(r"export const FULL_WIDTH_MIN_ZOOM = (\d+);", style)
        assert near and full, "stressStyle.js no longer declares the zoomed-out zooms"
        assert int(near.group(1)) == stress_tiles.TRAILS_NEAR_MIN_ZOOM
        assert int(full.group(1)) == stress_tiles.QUIET_STREETS_MIN_ZOOM
        assert stress_tiles.level_for(stress_tiles.TRAILS_NEAR_MIN_ZOOM - 1) is stress_tiles.TRAILS
        assert stress_tiles.level_for(stress_tiles.TRAILS_NEAR_MIN_ZOOM) is stress_tiles.TRAILS_NEAR
        legend = (frontend / "lib" / "stressLegend.ts").read_text()
        runs = re.search(r"PAVED_RUN_MI = \{ 11: ([\d.]+), 10: ([\d.]+) \}", legend)
        assert runs, "stressLegend.ts no longer declares PAVED_RUN_MI"
        assert float(runs.group(1)) == schema.Z11_PAVED_RUN_MI
        assert float(runs.group(2)) == schema.Z10_PAVED_RUN_MI

    @pytest.mark.parametrize("z", [10, 12, 14])
    def test_a_tier_the_tiles_have_not_met_is_carried_as_the_table_holds_it(
        self, client, segment_schemas, z
    ) -> None:
        """Nothing in the tiles enumerates the tiers, so a new one - a
        traffic-free path category, say - reaches the map unchanged, and a
        trail-network way keeps its place zoomed out whatever its tier."""
        live, _ = segment_schemas
        with connection.cursor() as cursor:
            cursor.execute(f"ALTER TABLE {live}.segment DROP CONSTRAINT segment_stress_tier_check")
        insert(live, [("traffic-free path", 0, trail_rule("cycleway"), True, False)])
        assert classes_in(client.get(url(*tile_of(*CENTRE, z))).content) == {(0, True, False): 1}

    def test_below_z14_detail_finer_than_the_tile_grid_is_not_drawn(
        self, client, segment_schemas
    ) -> None:
        """A 170 m line with forty vertices wobbling 1.7 m off straight - under
        one tile unit at z12 (2.4 m), nearly three at z14. Its two ends are all
        a zoomed-out tile needs, and all it gets; at z14 it keeps its vertices."""
        live, _ = segment_schemas
        lon0, lat = CENTRE[0] - 0.001, CENTRE[1]
        wkt = (
            "LINESTRING("
            + ", ".join(
                f"{lon0 + 0.002 * i / 40} {lat + (0.000015 if i % 2 else 0)}" for i in range(41)
            )
            + ")"
        )
        with connection.cursor() as cursor:
            cursor.execute(
                f"INSERT INTO {live}.segment (osm_way_id, ordinal, geometry, stress_tier, "
                "stress_rule, facility) VALUES (1, 0, ST_GeomFromText(%s, 4326), 4, 'x', 'path')",
                [wkt],
            )

        def points(z):
            (feature,) = decode(client.get(url(*tile_of(*CENTRE, z))).content)["stress"].features
            return sum(len(line) for line in feature.lines)

        assert points(10) == points(12) == 2
        assert points(14) > 10

    @pytest.mark.parametrize("z", [10, 12, 14])
    def test_a_line_just_past_the_edge_is_drawn_in_the_buffer(
        self, client, segment_schemas, z
    ) -> None:
        """So a line along a tile edge is not cut short at it, casing and all,
        at every level."""
        live, _ = segment_schemas
        level = stress_tiles.level_for(z)
        z, x, y = tile_of(*CENTRE, z)
        west, south, east, north = stress_tiles.tile_bounds(z, x, y)
        lon = east + level.buffer / 2 * (east - west) / level.extent
        with connection.cursor() as cursor:
            cursor.execute(
                f"INSERT INTO {live}.segment (osm_way_id, ordinal, geometry, stress_tier, "
                "stress_rule, facility) VALUES (1, 0, ST_MakeLine(ST_MakePoint(%s, %s), "
                "ST_MakePoint(%s, %s)), 4, 'x', 'path')",
                [lon, south + 0.3 * (north - south), lon, south + 0.7 * (north - south)],
            )
        layer = decode(client.get(url(z, x, y)).content)["stress"]
        (feature,) = layer.features
        xs = {px for line in feature.lines for px, _py in line}
        assert xs
        assert all(layer.extent < px <= layer.extent + level.buffer for px in xs)


def test_a_rule_that_is_not_plain_text_is_refused_not_pasted() -> None:
    """The level predicates are pasted into DDL and into a query run with
    parameters."""
    from pipeline.schema import _text_list

    for bad in ["it's", "50%", "a{b}", "back\\slash"]:
        with pytest.raises(ValueError):
            _text_list([bad])
    assert _text_list(["b", "a"]) == "'a', 'b'"


@db
class TestOverviewIndex:
    def test_the_rebuild_creates_it(self, segment_schemas) -> None:
        live, _ = segment_schemas
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT indexdef FROM pg_indexes WHERE schemaname = %s "
                "AND indexname = 'segment_overview_geom_idx'",
                [live],
            )
            (definition,) = cursor.fetchone()
        assert "USING gist (geometry)" in definition
        assert "WHERE" in definition

    def test_the_zoomed_out_query_can_use_it(self, live) -> None:
        """PostgreSQL uses a partial index only when it proves the query's
        condition implies the index's; the query and the index share one
        predicate so that it can."""
        assert "segment_overview_geom_idx" in trails_plan(frozenset({"facility"}))

    def test_it_is_built_on_the_predicate_the_tiles_then_use(self, segment_schemas) -> None:
        """Once the schema declares the facility column, the zoomed-out tiles
        select the paths by it, and the index must be built on that predicate
        or the planner cannot use it."""
        from pipeline import schema

        live, _ = segment_schemas
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT count(*) FROM information_schema.columns WHERE table_schema = %s "
                "AND table_name = 'segment' AND column_name = %s",
                [live, schema.FACILITY_COLUMN],
            )
            has_column = cursor.fetchone()[0] == 1
            cursor.execute(
                "SELECT indexdef FROM pg_indexes WHERE schemaname = %s "
                "AND indexname = 'segment_overview_geom_idx'",
                [live],
            )
            (definition,) = cursor.fetchone()
        assert has_column == schema.SEGMENT_HAS_FACILITY
        assert (schema.FACILITY_COLUMN in definition) == has_column

    def test_on_a_table_without_the_facility_its_own_query_can_use_it(self, live) -> None:
        """A live table promoted before the column: the index built on its
        own predicate (the deploy's hand-built one, docs/OPERATIONS.md) is one
        the query for such a table is proved to imply."""
        drop_facility(live)
        assert "segment_overview_geom_idx" in trails_plan(frozenset())


def trails_plan(optional: frozenset[str]) -> str:
    z, x, y = tile_of(*CENTRE, 10)
    params = {"z": z, "x": x, "y": y, "extent": 4096, "buffer": 32, "margin": 0.01, "unit": 1.0}
    params["name_unit"] = 4.0
    with connection.cursor() as cursor:
        # A handful of rows is a sequential scan otherwise.
        cursor.execute("SET enable_seqscan = off")
        try:
            cursor.execute(
                f"EXPLAIN {stress_tiles.tile_sql(stress_tiles.TRAILS, optional)}", params
            )
            return "\n".join(row[0] for row in cursor.fetchall())
        finally:
            cursor.execute("RESET enable_seqscan")


def drop_facility(schema_name: str) -> None:
    """A live table from before the facility column: the stand-in the tiles
    derive, and the column added in place, are tested on one. Dropping the
    column drops the overview index built on it; the one from before is put
    back."""
    from pipeline import schema

    with connection.cursor() as cursor:
        cursor.execute(f"ALTER TABLE {schema_name}.segment DROP COLUMN {schema.FACILITY_COLUMN}")
        cursor.execute(f"DROP INDEX IF EXISTS {schema_name}.segment_overview_geom_idx")
        cursor.execute(
            f"CREATE INDEX segment_overview_geom_idx ON {schema_name}.segment "
            f"USING gist (geometry) WHERE {schema.overview_index_predicate(False)}"
        )


FACILITY_ROWS = [
    # (label, tier, rule, trail, unpaved, facility)
    ("protected lane", 1, "separated track alongside", False, False, "protected"),
    ("painted lane", 2, "bike lane, narrow at 25 mph or below", False, False, "lane"),
    ("sharrow street", 2, "mixed traffic, 25 mph, single lane", False, False, "none"),
    ("off-road path on a footway", 1, trail_rule("footway"), True, False, "path"),
    ("not classified", 1, "mixed traffic, 20 mph or below, single lane", False, False, None),
]


@db
class TestFacility:
    """The bike-facility class, carried from a live table that has the column."""

    @pytest.fixture
    def with_facility(self, segment_schemas):
        live, _ = segment_schemas
        with connection.cursor() as cursor:
            # The schema's column is NOT NULL; a table whose column was added
            # by hand may hold a null, which the tiles leave out.
            cursor.execute(f"ALTER TABLE {live}.segment ALTER COLUMN facility DROP NOT NULL")
            for i, (_label, tier, rule, trail, unpaved, facility) in enumerate(FACILITY_ROWS):
                lon, lat = CENTRE[0] - 0.001, CENTRE[1] - 0.0018 + i * 0.0003
                cursor.execute(
                    f"INSERT INTO {live}.segment (osm_way_id, ordinal, geometry, stress_tier, "
                    "stress_rule, is_trail_class, is_unpaved, facility) VALUES (%s, 0, "
                    "ST_MakeLine(ST_MakePoint(%s, %s), ST_MakePoint(%s, %s)), %s, %s, %s, %s, %s)",
                    [2000 + i, lon, lat, lon + 0.002, lat, tier, rule, trail, unpaved, facility],
                )
        return live

    @staticmethod
    def facilities(client, z) -> Counter:
        features = decode(client.get(url(*tile_of(*CENTRE, z))).content)["stress"].features
        return Counter(
            f.properties.get("facility", "(absent)") for f in features for _line in f.lines
        )

    @pytest.mark.parametrize("z", [10, 13, 14])
    def test_without_the_column_the_facility_is_derived_by_the_routing_lanes_rule(
        self, client, live, z
    ) -> None:
        """The stand-in until the routing lane's column: a trail a bicycle may
        ride is a path, a sidepath protected, and nothing else - a hiking trail
        barred to bicycles, a street, a sidewalk - carries a facility."""
        drop_facility(live)
        features = decode(client.get(url(*tile_of(*CENTRE, z))).content)["stress"].features
        drawn = Counter()
        for f in features:
            drawn[f.properties.get("facility", "(absent)")] += len(f.lines)
        level = stress_tiles.level_for(z)
        kept = [
            rule
            for _l, tier, rule, _t, _u in CLASSES
            if level in (stress_tiles.FULL, stress_tiles.STREETS)
            or (level is stress_tiles.TRAILS and rule in TRAILS_RULES)
        ]
        want = Counter(FACILITY_OF.get(rule, "(absent)") for rule in kept)
        assert drawn == want
        assert drawn["path"] >= 3
        # The sidepath, a roadside trail, is kept at every level.
        assert drawn["protected"] == 1

    def test_the_column_added_in_place_changes_the_etag(self, client, live) -> None:
        """Added by hand to a live table, the column changes the tiles but not
        the table's oid; a client revalidating must not be told its old tile,
        without the facilities, is current."""
        drop_facility(live)
        path = url(*tile_of(*CENTRE, 14))
        before = client.get(path)["ETag"]
        with connection.cursor() as cursor:
            cursor.execute(f"ALTER TABLE {live}.segment ADD COLUMN facility text")
        after = client.get(path, HTTP_IF_NONE_MATCH=before)
        assert after.status_code == 200
        assert after["ETag"] != before

    def test_from_z14_every_segment_carries_its_class(self, client, with_facility) -> None:
        assert self.facilities(client, 14) == Counter(
            {"protected": 1, "lane": 1, "none": 1, "path": 1, "(absent)": 1}
        )

    def test_a_contraflow_only_lane_draws_as_a_lane_one_way(self, client, with_facility):
        """A one-way whose only lane runs against the traffic (11th Street NW) is
        priced as no facility for routing (`segment.facility`) and drawn as the
        lane it is (`segment.facility_shown`), marked `contraflow` so the map
        can say it serves one direction."""
        with connection.cursor() as cursor:
            cursor.execute(
                f"UPDATE {with_facility}.segment SET facility_shown = 'lane' "
                "WHERE osm_way_id = 2002"
            )
        features = decode(client.get(url(*tile_of(*CENTRE, 14))).content)["stress"].features
        drawn = Counter(
            (f.properties.get("facility"), f.properties.get("contraflow"))
            for f in features
            for _line in f.lines
        )
        assert drawn == Counter(
            {
                ("protected", None): 1,
                ("lane", None): 1,
                ("lane", True): 1,
                ("path", None): 1,
                (None, None): 1,
            }
        )

    @pytest.mark.parametrize("z", [7, 10, 11])
    def test_zoomed_out_only_the_paths_are_kept(self, client, with_facility, z):
        """The path on a footway is kept by its facility, whatever its kind of
        way; the protected lane tagged on its street is not (owner, 2026-09-28:
        "Zoomed out just show the trails.")."""
        assert self.facilities(client, z) == Counter({"path": 1})

    @pytest.mark.parametrize("z", [7, 10, 11])
    def test_zoomed_out_a_roadside_trail_is_kept_and_a_track_on_the_road_is_not(
        self, client, with_facility, z
    ):
        """The owner, 2026-09-29: "Show roadside trails (Recommended)". A
        protected way that is a way of its own - a cycleway beside a road, a
        sidewalk designated for bicycles - is a trail; the protected lane
        tagged on a quiet road way is not, and waits for z12 with its street."""
        with connection.cursor() as cursor:
            lon, lat = CENTRE[0] - 0.001, CENTRE[1] + 0.0015
            cursor.execute(
                f"INSERT INTO {with_facility}.segment (osm_way_id, ordinal, geometry, "
                "stress_tier, stress_rule, is_trail_class, is_unpaved, facility) VALUES "
                "(3000, 0, ST_MakeLine(ST_MakePoint(%s, %s), ST_MakePoint(%s, %s)), 1, %s, "
                "true, false, 'protected')",
                [lon, lat, lon + 0.002, lat, trail_rule("cycleway")],
            )
        assert self.facilities(client, z) == Counter({"path": 1, "protected": 1})
        assert self.facilities(client, 12)["protected"] == 2
        assert self.facilities(client, 14)["protected"] == 2

    def test_the_trails_predicate_names_the_roadside_trails(self) -> None:
        from pipeline import schema

        with_column = schema.trails_predicate(True)
        assert with_column == ("(facility = 'path' OR (facility = 'protected' AND is_trail_class))")
        without = schema.trails_predicate(False)
        for rule in TRAILS_RULES:
            assert f"'{rule}'" in without
        for rule in SIDEWALK_RULES:
            assert f"'{rule}'" not in without

    @pytest.mark.parametrize("z", [14])
    def test_at_street_zoom_a_path_on_a_footway_is_kept(self, client, with_facility, z):
        assert self.facilities(client, z) == Counter(
            {"protected": 1, "lane": 1, "none": 1, "path": 1, "(absent)": 1}
        )


@db
class TestCaching:
    def test_cacheable_with_an_etag(self, client, live) -> None:
        response = client.get(url(*tile_of(*CENTRE, 14)))
        assert "public" in response["Cache-Control"]
        assert "max-age=" in response["Cache-Control"]
        # Weak: two draws of one tile are the same features, not always the
        # same bytes.
        assert response["ETag"].startswith('W/"')

    @pytest.mark.parametrize("form", ["{tag}", "{bare}", '"other", {tag}', '{bare}, "other"', "*"])
    def test_a_client_holding_the_tile_gets_304_and_no_body(self, client, live, form) -> None:
        """The weak comparison: the tag as sent, or as an edge that rewrote it
        without the W/, in a list or alone."""
        path = url(*tile_of(*CENTRE, 14))
        etag = client.get(path)["ETag"]
        header = form.format(tag=etag, bare=etag.removeprefix("W/"))
        again = client.get(path, HTTP_IF_NONE_MATCH=header)
        assert again.status_code == 304
        assert again.content == b""
        assert again["ETag"] == etag

    def test_a_stale_etag_gets_the_tile(self, client, live) -> None:
        path = url(*tile_of(*CENTRE, 14))
        again = client.get(path, HTTP_IF_NONE_MATCH='"stress-1-v0"')
        assert again.status_code == 200
        assert again.content

    def test_a_newly_promoted_table_changes_the_etag(self, client, live) -> None:
        path = url(*tile_of(*CENTRE, 14))
        before = client.get(path)["ETag"]
        drop_segment_schema(live)
        create_segment_schema(live)
        insert(live, CLASSES)
        after = client.get(path, HTTP_IF_NONE_MATCH=before)
        assert after.status_code == 200
        assert after["ETag"] != before

    def test_every_zoom_carries_the_same_etag_for_the_same_table(self, client, live) -> None:
        tags = {client.get(url(*tile_of(*CENTRE, z)))["ETag"] for z in (10, 12, 14)}
        assert len(tags) == 1


@db
class TestRateLimit:
    def test_past_the_tile_budget_is_429_and_routing_is_untouched(self, client, live) -> None:
        limit = ratelimit.TILES
        # Tiles outside the box are the cheapest the endpoint answers, and
        # they are counted all the same.
        path = url(*tile_of(*FAR_AWAY, 14))

        def attempt(n):
            headers = {"HTTP_X_FORWARDED_FOR": f"198.51.100.{40 + 100 * n}"}
            statuses = {client.get(path, **headers).status_code for _ in range(limit.requests)}
            return statuses, client.get(path, **headers), headers

        statuses, refused, headers = in_one_window(limit.window_s, attempt)
        assert statuses == {200}
        assert refused.status_code == 429
        assert 1 <= int(refused["Retry-After"]) <= limit.window_s
        client_key = ratelimit.client_key(headers["HTTP_X_FORWARDED_FOR"])
        assert ratelimit.hit(ratelimit.ROUTING, client_key).allowed
        other = client.get(path, HTTP_X_FORWARDED_FOR="198.51.100.41")
        assert other.status_code == 200

    def test_the_tile_budget_is_its_own_and_larger_than_routings(self) -> None:
        assert ratelimit.TILES.scope != ratelimit.ROUTING.scope
        assert ratelimit.TILES.requests / ratelimit.TILES.window_s > (
            ratelimit.ROUTING.requests / ratelimit.ROUTING.window_s
        )


def _line(live: str, start: tuple[float, float], end: tuple[float, float], tier: int = 4) -> None:
    """A line every level draws: a path, which the zoomed-out one keeps too."""
    with connection.cursor() as cursor:
        cursor.execute(
            f"INSERT INTO {live}.segment (osm_way_id, ordinal, geometry, stress_tier, "
            "stress_rule, facility) VALUES (1, 0, ST_MakeLine(ST_MakePoint(%s, %s), "
            "ST_MakePoint(%s, %s)), %s, 'x', 'path')",
            [*start, *end, tier],
        )


@db
class TestCoverageClip:
    """Revision round 2 (correctness review SF1): a tile straddling the edge of
    the coverage box drew every segment in its envelope, so roads beyond the
    edge were coloured in the map's grey area."""

    EDGE_LAT = 39.0

    def east_edge_tile(self, z: int):
        return tile_of(settings.COVERAGE_BBOX[2] - 1e-6, self.EDGE_LAT, z)

    @pytest.mark.parametrize("z", [10, 12, 14])
    def test_a_line_across_the_edge_is_drawn_only_inside_it(self, client, segment_schemas, z):
        live, _ = segment_schemas
        east = settings.COVERAGE_BBOX[2]
        _line(live, (east - 0.004, self.EDGE_LAT), (east + 0.004, self.EDGE_LAT))
        z, x, y = self.east_edge_tile(z)
        layer = decode(client.get(url(z, x, y)).content)["stress"]
        west, _s, tile_east, _n = stress_tiles.tile_bounds(z, x, y)
        edge_x = (east - west) / (tile_east - west) * layer.extent
        xs = [px for f in layer.features for line in f.lines for px, _py in line]
        assert xs, "the part inside the box is drawn"
        assert max(xs) <= edge_x + 1
        assert min(xs) < edge_x - 1

    @pytest.mark.parametrize("z", [10, 12, 14])
    def test_a_line_wholly_beyond_the_edge_is_not_drawn(self, client, segment_schemas, z):
        live, _ = segment_schemas
        east = settings.COVERAGE_BBOX[2]
        # Inside the tile (or its buffer), outside the box.
        _line(live, (east + 0.0002, self.EDGE_LAT), (east + 0.0006, self.EDGE_LAT))
        response = client.get(url(*self.east_edge_tile(z)))
        assert response.status_code == 200
        layer = decode(response.content).get("stress")
        assert layer is None or not layer.features

    def test_a_tile_inside_the_box_is_not_clipped(self) -> None:
        for z in (10, 12, 14):
            level = stress_tiles.level_for(z)
            margin = level.buffer / level.extent
            assert not stress_tiles.straddles_coverage(*tile_of(*CENTRE, z), margin)
            assert stress_tiles.straddles_coverage(*self.east_edge_tile(z), margin)

    def test_an_edge_inside_the_buffer_alone_still_clips(self, client, segment_schemas) -> None:
        """A tile wholly inside the box whose buffer reaches past its edge: a
        line in that part of the buffer is past the edge, and not drawn. (No
        tile of the real box falls so; a box moved to make one does.)"""
        from django.test import override_settings

        live, _ = segment_schemas
        z, x, y = tile_of(*CENTRE, 14)
        level = stress_tiles.level_for(z)
        west, south, east, north = stress_tiles.tile_bounds(z, x, y)
        unit = (east - west) / level.extent
        edge = east + unit * level.buffer / 4
        _line(live, (edge + unit * 2, south + 0.3 * (north - south)),
              (edge + unit * 2, south + 0.7 * (north - south)))  # fmt: skip
        box = (
            settings.COVERAGE_BBOX[0],
            settings.COVERAGE_BBOX[1],
            edge,
            settings.COVERAGE_BBOX[3],
        )
        with override_settings(COVERAGE_BBOX=box):
            layer = decode(client.get(url(z, x, y)).content).get("stress")
        assert layer is None or not layer.features

    @pytest.mark.parametrize(
        ("lon", "lat"), [(-78.05, 39.0), (-76.02, 39.0), (-77.0, 38.2), (-77.0, 39.72)]
    )
    def test_every_edge_of_the_box_clips(self, lon, lat) -> None:
        level = stress_tiles.level_for(12)
        assert stress_tiles.straddles_coverage(*tile_of(lon, lat, 12), level.buffer / level.extent)


@db
class TestProbes:
    """The mutation review of round 1: each holds a property a surviving mutant
    broke (reports/TILES-review-r1-mutation.md, SF1-7)."""

    def test_a_tile_and_the_coverage_stay_fresh_long_enough(self, client, live) -> None:
        import re

        # The tiles are kept five minutes, the owner's answer of 2026-10-09 (OWNER-DECISIONS 460.6,
        # "5 min sounds good"): an admin's change in the road panel reaches other riders that soon.
        # Not shorter: a minute's freshness would send every pan back to the server.
        for path, least in ((url(*tile_of(*CENTRE, 14)), 300), ("/api/coverage", 600)):
            control = client.get(path)["Cache-Control"]
            assert int(re.search(r"max-age=(\d+)", control)[1]) >= least, path

    def test_the_trails_only_tiles_are_a_new_format(self) -> None:
        """The live table keeps its oid across the deploy that made the
        zoomed-out tiles the trails alone, so only the format version keeps its
        cached z10-12 tiles - roads and all - from being served, from the tile
        cache or as a browser's 304, for a week."""
        assert stress_tiles.FORMAT_VERSION >= 3

    def test_the_format_is_13(self) -> None:
        # A forgotten bump would serve the old z10-13 tiles as current (mutation
        # review NIT 7 of ZOOMED-TRAILS): 5 was the long trails (375); 6 was claimed by both
        # the ride layer (391) with the surface-unknown properties (376) and the Mass Ride
        # capacity (325-327), on branches that never shipped alone; 7 is the rebuild bundle;
        # 8 draws a judged trail bridge in its trail's surface (BRIDGE_UNPAVED); 9 carries the
        # mountain-bike trails at z12-13 (v0.7.0); 10 draws every street from z12 (the owner,
        # 2026-10-17: "Both from 12"); 11 carries a major trail's name (`trail_name`); 12 is
        # v0.10.2's `dense`; 13 carries `popular` and keeps the popular corridors and long calm
        # roads at z10-11, with the long trails' names; 14 names a major corridor's ways; 15
        # keeps every mountain-bike trail at z7-11 and carries a rated trail's two scales; 16
        # carries the trails' names in a layer of their own, a joined line per name; 17 carries a
        # sidewalk's `sidewalk` (SIDEWALK_RULE); 18 names a blazed way with no name; 19 keeps
        # `car_free_only` off a road the tile holds anyway; 20 marks a shared ATV trail (`atv`);
        # 21 keeps the country roads at z10-11.
        assert stress_tiles.FORMAT_VERSION == 21

    def test_a_format_bump_changes_the_etag(self, client, live, monkeypatch) -> None:
        path = url(*tile_of(*CENTRE, 14))
        before = client.get(path)["ETag"]
        monkeypatch.setattr(stress_tiles, "FORMAT_VERSION", stress_tiles.FORMAT_VERSION + 1)
        after = client.get(path, HTTP_IF_NONE_MATCH=before)
        assert after.status_code == 200
        assert after["ETag"] != before

    @pytest.mark.parametrize("z", [10, 12, 14])
    def test_a_line_in_the_outer_part_of_the_buffer_is_drawn(self, client, segment_schemas, z):
        live, _ = segment_schemas
        level = stress_tiles.level_for(z)
        z, x, y = tile_of(*CENTRE, z)
        west, south, east, north = stress_tiles.tile_bounds(z, x, y)
        lon = east + 0.9 * level.buffer * (east - west) / level.extent
        _line(live, (lon, south + 0.3 * (north - south)), (lon, south + 0.7 * (north - south)))
        (feature,) = decode(client.get(url(z, x, y)).content)["stress"].features
        assert feature.lines

    @pytest.mark.parametrize("z", [10, 12])
    def test_detail_a_grid_unit_and_a_half_off_straight_is_kept(self, client, segment_schemas, z):
        live, _ = segment_schemas
        level = stress_tiles.level_for(z)
        u = stress_tiles.WORLD_M / 2**z / level.extent
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT ST_X(g), ST_Y(g) FROM "
                "ST_Transform(ST_SetSRID(ST_MakePoint(%s, %s), 4326), 3857) AS g",
                list(CENTRE),
            )
            cx, cy = cursor.fetchone()
            points = [(cx - 60 * u, cy), (cx, cy + 1.5 * u), (cx + 60 * u, cy)]
            line = ", ".join(f"ST_MakePoint({px}, {py})" for px, py in points)
            cursor.execute(
                f"INSERT INTO {live}.segment (osm_way_id, ordinal, geometry, stress_tier, "
                "stress_rule, facility) VALUES (1, 0, ST_Transform(ST_SetSRID(ST_MakeLine(ARRAY["
                f"{line}]), 3857), 4326), 4, 'x', 'path')"
            )
        (feature,) = decode(client.get(url(*tile_of(*CENTRE, z))).content)["stress"].features
        assert sum(len(line) for line in feature.lines) >= 3

    @pytest.mark.parametrize("z", [12, 14])
    def test_a_long_line_is_clipped_to_the_tile_and_its_buffer(self, client, segment_schemas, z):
        live, _ = segment_schemas
        level = stress_tiles.level_for(z)
        _line(live, (CENTRE[0] - 0.5, CENTRE[1]), (CENTRE[0] + 0.5, CENTRE[1]))
        layer = decode(client.get(url(*tile_of(*CENTRE, z))).content)["stress"]
        xs = [px for f in layer.features for line in f.lines for px, _ in line]
        assert xs
        assert all(-level.buffer <= px <= layer.extent + level.buffer for px in xs)

    @pytest.mark.parametrize("name", ["TRAILS", "STREETS", "FULL"])
    @pytest.mark.parametrize("clip", [False, True])
    def test_every_level_filters_by_the_tile_box(self, segment_schemas, name, clip) -> None:
        level = getattr(stress_tiles, name)
        z, x, y = tile_of(*CENTRE, level.min_zoom)
        c_west, c_south, c_east, c_north = settings.COVERAGE_BBOX
        params = {
            "z": z, "x": x, "y": y, "extent": level.extent, "buffer": level.buffer,
            "margin": level.buffer / level.extent, "unit": 1.0,
            "c_west": c_west, "c_south": c_south, "c_east": c_east, "c_north": c_north,
        }  # fmt: skip
        with connection.cursor() as cursor:
            cursor.execute(f"EXPLAIN (VERBOSE) {stress_tiles.tile_sql(level, clip=clip)}", params)
            plan = "\n".join(row[0] for row in cursor.fetchall())
        assert "&&" in plan, plan
        assert ("st_clipbybox2d" in plan.lower()) == clip

    def test_before_any_build_the_404_is_not_cached(self, client, segment_schemas) -> None:
        drop_segment_schema(segment_schemas[0])
        response = client.get(url(*tile_of(*CENTRE, 14)))
        assert response.status_code == 404
        assert "no-store" in response["Cache-Control"]

    def test_a_non_tile_400_is_not_cached(self, client, segment_schemas) -> None:
        response = client.get(url(14, 2**14, 0))
        assert response.status_code == 400
        assert "no-store" in response["Cache-Control"]


@db
class TestCarFree:
    """The owner, 2026-09-29: "One note: Car-free roads should be regarded the
    same as an off-road path on a map." (OWNER-DECISIONS 67). A road closed for
    good is a path in the table (the rebuild's car_free_tier_1); one closed at
    set times carries those ride times, and the map's style draws it as a path
    in them ("Path on weekends only")."""

    ROADS = [
        # (osm way, tier, rule, facility, car_free_when, is_trail_class)
        (
            4001,
            1,
            "mixed traffic, 20 mph or below, single lane",
            "path",
            [],
            False,
        ),  # Beach Drive NW
        (
            4002,
            3,
            "mixed traffic, 30 mph, single lane",
            "none",
            ["weekend"],
            False,
        ),  # Sligo Creek Pkwy
        (
            4003,
            2,
            "mixed traffic, 25 mph, single lane",
            "none",
            ["weekday_rush"],
            False,
        ),  # Clark Pl
        (4004, 1, trail_rule("cycleway", OPEN), "path", [], True),  # a trail
        (4005, 4, "mixed traffic, 35 mph or above", "none", [], False),  # a road
    ]

    @pytest.fixture
    def roads(self, segment_schemas):
        live, _ = segment_schemas
        with connection.cursor() as cursor:
            for i, (way, tier, rule, facility, when, trail) in enumerate(self.ROADS):
                lon, lat = CENTRE[0] - 0.001, CENTRE[1] - 0.0018 + i * 0.0003
                cursor.execute(
                    f"INSERT INTO {live}.segment (osm_way_id, ordinal, geometry, stress_tier, "
                    "stress_rule, is_trail_class, is_unpaved, facility, car_free_when) VALUES "
                    "(%s, 0, ST_MakeLine(ST_MakePoint(%s, %s), ST_MakePoint(%s, %s)), %s, %s, "
                    "%s, false, %s, %s)",
                    [way, lon, lat, lon + 0.002, lat, tier, rule, trail, facility, when],
                )
        return live

    @staticmethod
    def features(client, z):
        layer = decode(client.get(url(*tile_of(*CENTRE, z))).content)["stress"]
        return sorted(
            (
                f.properties.get("tier"),
                f.properties.get("facility"),
                f.properties.get("car_free"),
                f.properties.get("car_free_only"),
            )
            for f in layer.features
            for _line in f.lines
        )

    @pytest.mark.parametrize("z", [12, 13, 14])
    def test_street_level_carries_each_roads_ride_times(self, client, roads, z) -> None:
        assert self.features(client, z) == sorted(
            [
                (1, "path", None, None),  # Beach Drive: a path, whatever the time
                (3, "none", "weekend", None),
                (2, "none", "weekday_rush", None),
                (1, "path", None, None),
                (4, "none", None, None),
            ]
        )

    @pytest.mark.parametrize("z", [10, 11])
    def test_zoomed_out_the_timed_roads_come_for_their_times_only(self, client, roads, z):
        """The trails and Beach Drive are paths; the timed closures are there
        to be drawn in their ride times alone (`car_free_only`); a road is not."""
        assert self.features(client, z) == sorted(
            [
                (1, "path", None, None),
                (1, "path", None, None),
                (3, "none", None, "weekend"),
                (2, "none", None, "weekday_rush"),
            ]
        )

    def test_the_trails_predicate_and_its_index_take_the_timed_roads(self, roads) -> None:
        from pipeline import schema

        assert schema.trails_predicate(True, True) == (
            "((facility = 'path' OR (facility = 'protected' AND is_trail_class)) "
            "OR cardinality(car_free_when) > 0)"
        )
        assert schema.OVERVIEW_INDEX_PREDICATE == schema.busy_predicate(True, True)
        assert "segment_overview_geom_idx" in trails_plan(frozenset({"facility", "car_free_when"}))

    def test_the_etag_names_the_column(self, client, roads) -> None:
        etag = client.get(url(*tile_of(*CENTRE, 14)))["ETag"]
        assert "+pcfaqrMmwoxivsRuzhybjtlg-v" in etag

    def test_one_tile_serves_every_ride_time(self, client, roads) -> None:
        """No ride time in the address or the ETag: the pre-draw draws each
        tile once, and the style chooses."""
        path = url(*tile_of(*CENTRE, 11))
        first, again = client.get(path), client.get(path)
        assert first["ETag"] == again["ETag"] and first.content == again.content


@db
class TestMapClass:
    """Only a road is drawn. The owner, 2026-09-29: "You can just leave the
    public roads where bikes aren't allowed as unmarked, using the base map"
    (OWNER-DECISIONS 89, superseding 73's white line), "For some strange reason
    BWI has TLS 3 inside the terminal." (80) and "Don't show roads that most
    typical people can't ride on, such as within military bases, or the
    pentagon" (88); and "Keep it faint if it parallels a protected bike path."
    (78), which the map draws from `separate_bikeway`."""

    ROWS = [
        # (way, tier, rule, map_class, separate_bikeway)
        (5001, 4, "motor-only classification (motorway)", "barred", False),
        (5002, 4, "mixed traffic, 35 mph or above", "barred", False),  # a parkway, bicycle=no
        (5003, 3, "mixed traffic, 30 mph, single lane", "hidden", False),  # a terminal hallway
        (5004, 4, "mixed traffic, 35 mph or above", "road", True),  # beside its cycle track
        (5005, 5, "legal but avoid: expressway posted 55 mph", "road", False),  # US 340
    ]

    @pytest.fixture
    def ways(self, segment_schemas):
        live, _ = segment_schemas
        with connection.cursor() as cursor:
            for i, (way, tier, rule, map_class, beside) in enumerate(self.ROWS):
                lon, lat = CENTRE[0] - 0.001, CENTRE[1] - 0.0018 + i * 0.0003
                cursor.execute(
                    f"INSERT INTO {live}.segment (osm_way_id, ordinal, geometry, stress_tier, "
                    "stress_rule, map_class, separate_bikeway) VALUES (%s, 0, "
                    "ST_MakeLine(ST_MakePoint(%s, %s), ST_MakePoint(%s, %s)), %s, %s, %s, %s)",
                    [way, lon, lat, lon + 0.002, lat, tier, rule, map_class, beside],
                )
        return live

    @staticmethod
    def drawn(client, z):
        layer = decode(client.get(url(*tile_of(*CENTRE, z))).content)["stress"]
        assert all("map_class" not in f.properties for f in layer.features)
        return sorted(
            (f.properties.get("tier"), f.properties.get("separate_bikeway", False))
            for f in layer.features
            for _line in f.lines
        )  # fmt: skip

    @pytest.mark.parametrize("z", [12, 14])
    def test_only_the_roads_are_drawn(self, client, ways, z) -> None:
        assert self.drawn(client, z) == [(4, True), (5, False)]

    def test_an_alley_is_in_the_street_level_tiles_only_and_marked(self, client, ways) -> None:
        """ "Cut down on showing them, and only use them if nessicary." (OWNER-DECISIONS 100)"""
        with connection.cursor() as cursor:
            lon, lat = CENTRE[0] - 0.001, CENTRE[1] + 0.0012
            cursor.execute(
                f"INSERT INTO {ways}.segment (osm_way_id, ordinal, geometry, stress_tier, "
                "stress_rule, map_class) VALUES (5006, 0, ST_MakeLine(ST_MakePoint(%s, %s), "
                "ST_MakePoint(%s, %s)), 3, 'x', 'alley')",
                [lon, lat, lon + 0.002, lat],
            )
        assert self.drawn(client, 12) == [(4, True), (5, False)]
        layer = decode(client.get(url(*tile_of(*CENTRE, 14))).content)["stress"]
        alleys = [f for f in layer.features if f.properties.get("alley") is True]
        assert [f.properties["tier"] for f in alleys] == [3]
        assert all("alley" not in f.properties for f in layer.features if f not in alleys)

    def test_without_the_column_a_motorway_is_left_out_by_its_recorded_rule(self, client, ways):
        with connection.cursor() as cursor:
            cursor.execute(f"ALTER TABLE {ways}.segment DROP COLUMN map_class")
            cursor.execute(f"ALTER TABLE {ways}.segment DROP COLUMN separate_bikeway")
        assert self.drawn(client, 14) == [(3, False), (4, False), (4, False), (5, False)]

    def test_a_mountain_bike_trail_carries_mtb_and_rough_and_a_plain_one_neither(
        self, client, ways
    ) -> None:
        """NO-BIKE-PATHS (OWNER-DECISIONS 290, 291): the tiles carry `mtb` and
        `rough` for the map to draw faint (the front end does not read them
        yet); each property is true or left out."""
        with connection.cursor() as cursor:
            for way, lat_shift, mtb, rough in (
                (5101, 0.0021, True, True),
                (5102, 0.0024, False, False),
            ):
                lon, lat = CENTRE[0] - 0.001, CENTRE[1] + lat_shift
                cursor.execute(
                    f"INSERT INTO {ways}.segment (osm_way_id, ordinal, geometry, stress_tier, "
                    "stress_rule, is_trail_class, mtb_only, is_rough) VALUES (%s, 0, "
                    "ST_MakeLine(ST_MakePoint(%s, %s), ST_MakePoint(%s, %s)), 1, 'x', true, "
                    "%s, %s)",
                    [way, lon, lat, lon + 0.002, lat, mtb, rough],
                )
        layer = decode(client.get(url(*tile_of(*CENTRE, 14))).content)["stress"]
        trails = [f for f in layer.features if f.properties.get("trail") is True]
        flagged = [f for f in trails if f.properties.get("mtb")]
        assert len(flagged) == 1 and flagged[0].properties.get("rough") is True
        plain = [f for f in trails if not f.properties.get("mtb")]
        assert plain and all("rough" not in f.properties for f in plain)

    def test_the_columns_are_the_schemas(self) -> None:
        from pipeline import schema

        ddl = schema.SEGMENT_DDL
        assert "mtb_only        boolean     NOT NULL DEFAULT false" in ddl
        assert "walk_bike       boolean     NOT NULL DEFAULT false" in ddl
        assert "map_class       text        NOT NULL DEFAULT 'road'" in ddl
        assert "CHECK (map_class IN ('road', 'barred', 'hidden', 'alley'))" in ddl
        assert "separate_bikeway boolean    NOT NULL DEFAULT false" in ddl


MILE = 1609.344


def insert_trail(schema, unpaved, route=0, run_mi=None, car_free=None, bridge=0) -> None:
    """One open path in the middle of the tile, on route level `route` and in a
    named run of `run_mi` miles (none when it has no name)."""
    lon, lat = CENTRE[0] - 0.001, CENTRE[1]
    with connection.cursor() as cursor:
        cursor.execute(
            f"INSERT INTO {schema}.segment (osm_way_id, ordinal, geometry, stress_tier, "
            "stress_rule, is_trail_class, is_unpaved, facility, trail_name, trail_route, "
            "trail_run_m, car_free_when, trail_bridge) VALUES "
            "(7, 0, ST_MakeLine(ST_MakePoint(%s, %s), ST_MakePoint(%s, %s)), 1, %s, true, "
            "%s, 'path', %s, %s, %s, %s, %s)",
            [
                lon, lat, lon + 0.002, lat, trail_rule("path", OPEN), unpaved,
                None if run_mi is None else "A Trail", route,
                None if run_mi is None else round(run_mi * MILE), car_free or [], bridge,
            ],
        )  # fmt: skip


def lines_in(body: bytes) -> int:
    return sum(
        len(f.lines) for f in decode(body).get("stress", type("L", (), {"features": []})).features
    )


@db
class TestLongTrails:
    """The zoomed-out tiles keep the long trails (OWNER-DECISIONS 375, 2026-10-04:
    "Also zoomed out, can we stick to mostly the longer trails, it's getting
    messy."): a way on a route, or in a named run of trail long enough, with a
    higher bar for an unpaved way and a higher bar again at z10 than at z11.
    The miles are written out here, so the tests hold the schema's constants to
    them."""

    def test_the_bars_are_the_owners_decision(self) -> None:
        from pipeline import schema

        assert schema.PAVED_ROUTE_MIN == 2  # OWNER-DECISIONS 377: not a local route
        assert stress_tiles.TRAILS.long_trails == schema.LongTrails(5.0, 8.0, 3)
        assert stress_tiles.TRAILS_NEAR.long_trails == schema.LongTrails(2.5, 5.0, 3)
        assert stress_tiles.STREETS.long_trails is stress_tiles.FULL.long_trails is None

    @pytest.mark.parametrize(
        ("unpaved", "route", "run_mi", "at_z10", "at_z11"),
        [
            (False, 0, None, False, False),  # no name, no route: a connector
            (False, 1, None, False, False),  # a local route alone no longer does (377)
            (False, 2, None, True, True),  # and so does a long walking route
            (False, 3, None, True, True),
            (False, 0, 2.4, False, False),
            (False, 0, 2.5, False, True),  # z11's bar for a paved run (380: was 3 mi)
            (False, 0, 2.54, False, True),  # the Grist Mill Trail
            (False, 0, 4.9, False, True),
            (False, 0, 5.0, True, True),  # z10's
            (None, 0, 2.5, False, True),  # an unknown surface is read as paved
            (None, 1, None, False, False),
            (True, 0, None, False, False),
            (True, 1, None, False, False),  # a local route is not enough for a dirt trail
            (True, 2, None, False, False),  # a walking route: paved ways only (378)
            (True, 3, None, True, True),  # a long bicycle route: both
            (True, 0, 4.9, False, False),
            (True, 0, 5.0, False, True),  # z11's bar for an unpaved run
            (True, 0, 7.9, False, True),
            (True, 0, 8.0, True, True),  # z10's
        ],
    )
    def test_each_zoom_keeps_the_ways_that_clear_its_bar(
        self, client, segment_schemas, unpaved, route, run_mi, at_z10, at_z11
    ) -> None:
        live, _ = segment_schemas
        insert_trail(live, unpaved, route, run_mi)
        kept = {z: lines_in(client.get(url(*tile_of(*CENTRE, z))).content) for z in (10, 11)}
        assert kept == {10: int(at_z10), 11: int(at_z11)}

    @pytest.mark.parametrize("z", [12, 13, 14, 16])
    def test_from_z12_nothing_is_dropped_for_being_short(self, client, segment_schemas, z) -> None:
        live, _ = segment_schemas
        insert_trail(live, True, 0, None)
        assert lines_in(client.get(url(*tile_of(*CENTRE, z))).content) == 1

    @pytest.mark.parametrize("z", [10, 11])
    @pytest.mark.parametrize("on_path", [True, False])
    def test_a_road_closed_at_set_times_stays_whatever_its_length(
        self, client, segment_schemas, z, on_path
    ) -> None:
        """OWNER-DECISIONS 377: "Car free roads stay." A timed closure with
        no name, no route and a run of nothing is kept, styled as before:
        `car_free` where the road is a path, `car_free_only` where it is not."""
        live, _ = segment_schemas
        insert_trail(live, False, 0, None, car_free=["weekend"])
        if not on_path:
            with connection.cursor() as cursor:
                cursor.execute(
                    f"UPDATE {live}.segment SET facility = 'none', is_trail_class = false"
                )
        body = client.get(url(*tile_of(*CENTRE, z))).content
        assert lines_in(body) == 1
        (feature,) = decode(body)["stress"].features
        key = "car_free" if on_path else "car_free_only"
        assert feature.properties.get(key) == "weekend"

    @pytest.mark.parametrize("z", [10, 11])
    def test_a_road_closed_at_set_times_with_no_calm_run_measured_says_when(
        self, client, segment_schemas, z
    ) -> None:
        """An LTS 2.5 road has no `calm_run_m`: it is there for its car-free times alone."""
        live, _ = segment_schemas
        insert_trail(live, False, 0, None, car_free=["weekend"])
        with connection.cursor() as cursor:
            cursor.execute(f"ALTER TABLE {live}.segment ADD COLUMN calm_run_m integer")
            cursor.execute(
                f"UPDATE {live}.segment SET stress_tier = 2, facility = 'none', "
                "is_trail_class = false, calm_run_m = NULL"
            )
        (feature,) = decode(client.get(url(*tile_of(*CENTRE, z))).content)["stress"].features
        assert feature.properties.get("car_free_only") == "weekend"
        assert "car_free" not in feature.properties

    @pytest.mark.parametrize("z", [10, 11])
    @pytest.mark.parametrize("facility", ["none", "path"])
    @pytest.mark.parametrize("column", ["bike_popular = 3", "calm_run_m = 9000"])
    def test_a_road_drawn_at_all_times_is_not_held_to_its_car_free_times(
        self, client, segment_schemas, z, facility, column
    ) -> None:
        """A popular road or a long calm run is on the tile anyway: `car_free_only`, which the
        map draws in those times alone, is for a road that is there for nothing else."""
        live, _ = segment_schemas
        insert_trail(live, False, 0, None, car_free=["weekend"])
        with connection.cursor() as cursor:
            cursor.execute(f"ALTER TABLE {live}.segment ADD COLUMN calm_run_m integer")
            cursor.execute(
                f"UPDATE {live}.segment SET stress_tier = 2, facility = %s, "
                f"is_trail_class = %s, {column}",
                [facility, facility == "path"],
            )
        (feature,) = decode(client.get(url(*tile_of(*CENTRE, z))).content)["stress"].features
        assert feature.properties.get("car_free") == "weekend"
        assert "car_free_only" not in feature.properties

    def test_a_way_with_no_closure_is_still_judged_by_the_bar(
        self, client, segment_schemas
    ) -> None:
        live, _ = segment_schemas
        insert_trail(live, False, 0, 0.1)
        assert lines_in(client.get(url(*tile_of(*CENTRE, 11))).content) == 0

    @pytest.mark.parametrize(("route", "kept"), [(0, False), (3, True)])
    def test_a_road_closed_to_cars_for_good_is_judged_like_a_trail(
        self, client, segment_schemas, route, kept
    ) -> None:
        """OWNER-DECISIONS 381: "I think off is fine here. Nobody routes around
        the tiny roads." Only a timed closure is exempt; a road closed to cars
        for good is a path, kept at z10-11 by a route or a run, as any trail."""
        live, _ = segment_schemas
        insert_trail(live, False, route, 0.3)
        with connection.cursor() as cursor:
            cursor.execute(
                f"UPDATE {live}.segment SET is_trail_class = false, stress_rule = "
                "'closed to motor traffic: an off-road path'"
            )
        for z in (10, 11):
            assert lines_in(client.get(url(*tile_of(*CENTRE, z))).content) == int(kept), z
        assert lines_in(client.get(url(*tile_of(*CENTRE, 12))).content) == 1

    @pytest.mark.parametrize(
        ("bridge", "run_mi", "at_z10", "at_z11"),
        [
            (0, 2.54, False, False),  # a wooden bridge on its own deck is a hole
            (1, 2.54, False, True),  # in a paved trail it is judged as the trail is
            (2, 2.54, False, False),  # between unpaved ways, by the unpaved bar
            (2, 5.0, False, True),
            (1, 5.0, True, True),
            (1, 2.4, False, False),
        ],
    )
    def test_a_short_bridge_is_judged_by_its_trails_surface_not_its_decks(
        self, client, segment_schemas, bridge, run_mi, at_z10, at_z11
    ) -> None:
        live, _ = segment_schemas
        insert_trail(live, True, 0, run_mi, bridge=bridge)  # a wooden deck: unpaved
        kept = {z: lines_in(client.get(url(*tile_of(*CENTRE, z))).content) for z in (10, 11)}
        assert kept == {10: int(at_z10), 11: int(at_z11)}

    @pytest.mark.parametrize(
        ("bridge", "deck_unpaved", "drawn_unpaved"),
        [
            (2, False, True),  # a paved deck inside an unpaved trail: the Seneca Aqueduct
            (1, True, False),  # an unpaved deck between paved trail ways
            (1, False, False),
            (0, False, False),  # a bridge left to its own deck, and every other way
            (0, True, True),
            (0, None, None),  # an unknown surface stays left out
            (2, None, True),  # a judged bridge needs no surface of its own
        ],
    )
    @pytest.mark.parametrize("z", [11, 14])
    def test_a_judged_bridge_is_drawn_in_its_trails_surface(
        self, client, segment_schemas, z, bridge, deck_unpaved, drawn_unpaved
    ) -> None:
        """The owner, 2026-10-09: the towpath's paved aqueduct drew as a paved path in the
        middle of the unpaved towpath. The deck stays as it is in `is_unpaved` (routing and
        the road panel read it); only the tile's surface mark follows the trail."""
        live, _ = segment_schemas
        insert_trail(live, deck_unpaved, 3, 10.0, bridge=bridge)
        layer = decode(client.get(url(*tile_of(*CENTRE, z))).content)["stress"]
        assert [f.properties.get("unpaved") for f in layer.features] == [drawn_unpaved]

    @pytest.mark.parametrize(
        "drop",
        [
            ["trail_route", "trail_run_m", "trail_bridge"],
            ["trail_route"],
            ["trail_run_m"],
            ["trail_bridge"],
        ],
    )
    def test_a_table_without_the_columns_draws_every_trail_as_before(
        self, client, segment_schemas, drop
    ) -> None:
        """The columns arrive with a data rebuild; until then (and on a table
        with only one of them) nothing is dropped, and the ETag says which
        table the tiles were drawn from."""
        live, _ = segment_schemas
        insert_trail(live, True, 0, None)
        with connection.cursor() as cursor:
            for column in drop:
                cursor.execute(f"ALTER TABLE {live}.segment DROP COLUMN {column}")
        for z in (10, 11):
            response = client.get(url(*tile_of(*CENTRE, z)))
            assert lines_in(response.content) == 1
            assert "+cfaqrMmwoxivszhbtl-v" not in response["ETag"]

    def test_the_etag_names_the_columns(self, client, segment_schemas) -> None:
        live, _ = segment_schemas
        insert_trail(live, True, 3, None)
        assert "+pcfaqrMmwoxivsRuzhybjtlg-v" in client.get(url(*tile_of(*CENTRE, 10)))["ETag"]

    def test_the_overview_index_still_serves_the_long_trails_query(self, live) -> None:
        optional = frozenset({"facility", "car_free_when", *stress_tiles.LONG_TRAIL_COLUMNS})
        for level in (stress_tiles.TRAILS, stress_tiles.TRAILS_NEAR):
            z, x, y = tile_of(*CENTRE, level.min_zoom)
            params = {"z": z, "x": x, "y": y, "extent": 4096, "buffer": 32, "margin": 0.01}
            params["unit"] = params["name_unit"] = 1.0
            with connection.cursor() as cursor:
                cursor.execute("SET enable_seqscan = off")
                try:
                    cursor.execute(f"EXPLAIN {stress_tiles.tile_sql(level, optional)}", params)
                    plan = "\n".join(row[0] for row in cursor.fetchall())
                finally:
                    cursor.execute("RESET enable_seqscan")
            assert "segment_overview_geom_idx" in plan

    def test_the_rule_is_one_expression_in_the_schema(self) -> None:
        from pipeline.schema import LongTrails, long_trails_predicate

        sql = long_trails_predicate(LongTrails(5.0, 8.0, 3))
        assert "COALESCE(trail_run_m, 0) >= 4023" in long_trails_predicate(LongTrails(2.5, 5.0, 3))
        assert "trail_route >= 3 OR COALESCE(trail_run_m, 0) >= 12875" in sql
        assert "trail_route >= 2 OR COALESCE(trail_run_m, 0) >= 8047" in sql
        assert "cardinality(car_free_when) > 0" not in sql
        assert "cardinality(car_free_when) > 0" in long_trails_predicate(
            LongTrails(5.0, 8.0, 3), True
        )
        assert "trail_bridge = 1 THEN false WHEN trail_bridge = 2 THEN true" in sql


# ---- THE RIDE LAYER (OWNER-DECISIONS 391) ------------------------------------------------------


def insert_ride(
    schema, *, tier=1, trail=True, facility="path", run_mi=None, car_free=None, lat_shift=0.0
) -> None:
    """One way in the middle of the tile with a `calm_run_m` of `run_mi` miles (null when
    it has none: a way that is not a candidate, a mountain-bike trail)."""
    lon, lat = CENTRE[0] - 0.001, CENTRE[1] + lat_shift
    with connection.cursor() as cursor:
        cursor.execute(
            f"INSERT INTO {schema}.segment (osm_way_id, ordinal, geometry, stress_tier, "
            "stress_rule, is_trail_class, is_unpaved, facility, calm_run_m, car_free_when) "
            "VALUES (8, 0, ST_MakeLine(ST_MakePoint(%s, %s), ST_MakePoint(%s, %s)), %s, 'x', %s, "
            "false, %s, %s, %s)",
            [
                lon, lat, lon + 0.002, lat, tier, trail, facility,
                None if run_mi is None else round(run_mi * MILE), car_free or [],
            ],
        )  # fmt: skip


@db
class TestEveryStreetFromZ12:
    """z12-13 was "where to ride" (OWNER-DECISIONS 391: "I'm more concerned with the places
    to ride than the places not to."), on a table with `calm_run_m`, until the owner,
    2026-10-17: "Show traffic stress a couple more zoom levels up", then, of the busy roads
    and every street, "Both from 12". Every way z14 draws is drawn there, merged, whatever
    its run and whether or not the table has the column. The rebuild still writes the
    column and its index (`pipeline.schema` is unchanged); the tiles no longer read them."""

    @pytest.fixture
    def ride(self, segment_schemas):
        from pipeline import schema

        live, _ = segment_schemas
        with connection.cursor() as cursor:
            cursor.execute(f"ALTER TABLE {live}.segment ADD COLUMN calm_run_m integer")
            cursor.execute(
                f"CREATE INDEX segment_ride_geom_idx ON {live}.segment USING gist (geometry) "
                f"WHERE {schema.RIDE_INDEX_PREDICATE}"
            )
        return live

    def test_the_levels(self) -> None:
        for optional in (frozenset(), frozenset({"calm_run_m"}), frozenset({"facility"})):
            for z in (12, 13):
                assert stress_tiles.level_for(z, optional) is stress_tiles.STREETS
            assert stress_tiles.level_for(14, optional) is stress_tiles.FULL
            assert stress_tiles.level_for(11, optional) is stress_tiles.TRAILS_NEAR
            assert stress_tiles.level_for(10, optional) is stress_tiles.TRAILS
        assert not hasattr(stress_tiles, "RIDE_LAYER") and not hasattr(stress_tiles, "BUSY")

    @pytest.mark.parametrize("z", [12, 13])
    @pytest.mark.parametrize(
        ("tier", "trail", "facility", "run_mi"),
        [
            (1, True, "path", 5.0),  # a long connected path
            (1, True, "path", 0.24),  # a short isolated stub, which waited for z14
            (1, True, "path", None),
            (1, False, "none", 2.0),  # a calm road in a long run
            (1, False, "none", 0.5),  # a quiet street, which waited for z14
            (1, False, "none", None),
            (2, False, "none", 1.5),
            (3, False, "none", 5.0),  # the busy roads, which waited for z14
            (4, False, "none", None),
            (5, False, "none", 5.0),
            (3, False, "protected", 5.0),
        ],
    )
    def test_each_way_is_drawn(self, client, ride, z, tier, trail, facility, run_mi):
        insert_ride(ride, tier=tier, trail=trail, facility=facility, run_mi=run_mi)
        assert lines_in(client.get(url(*tile_of(*CENTRE, z))).content) == 1

    @pytest.mark.parametrize("z", [12, 13])
    def test_one_feature_a_class_of_however_many_segments(self, client, ride, z) -> None:
        """What keeps a z12 tile of every street small (the module's docstring: 1.33 MB
        one feature a segment over a dense grid, 482 KB merged)."""
        for i, tier in enumerate([2, 2, 2, 2, 2, 4]):
            insert_ride(ride, tier=tier, trail=False, facility="none", lat_shift=i * 0.0002)
            with connection.cursor() as cursor:  # insert_ride's one way, renumbered
                cursor.execute(
                    f"UPDATE {ride}.segment SET osm_way_id = %s WHERE osm_way_id = 8", [100 + i]
                )
        layer = decode(client.get(url(*tile_of(*CENTRE, z))).content)["stress"]
        assert sorted(f.properties["tier"] for f in layer.features) == [2, 4]
        assert lines_in(client.get(url(*tile_of(*CENTRE, 14))).content) == 6

    @pytest.mark.parametrize("z", [12, 13])
    def test_a_road_closed_to_cars_at_set_times_carries_its_times(self, client, ride, z) -> None:
        insert_ride(ride, tier=3, trail=False, facility="none", run_mi=None, car_free=["weekend"])
        layer = decode(client.get(url(*tile_of(*CENTRE, z))).content)["stress"]
        (feature,) = layer.features
        assert feature.properties.get("car_free") == "weekend"
        assert "car_free_only" not in feature.properties

    @pytest.mark.parametrize("z", [12, 13])
    def test_a_mountain_bike_trail_is_drawn_from_z12(self, client, ride, z) -> None:
        """v0.7.0, the plan: "MTB trails from zoom 12-13", kept with every street."""
        with connection.cursor() as cursor:
            cursor.execute(
                f"ALTER TABLE {ride}.segment "
                "ADD COLUMN IF NOT EXISTS mtb_only boolean NOT NULL DEFAULT false"
            )
        insert_ride(ride, tier=1, trail=True, facility="path", run_mi=None)
        with connection.cursor() as cursor:
            cursor.execute(f"UPDATE {ride}.segment SET mtb_only = true")
        (feature,) = decode(client.get(url(*tile_of(*CENTRE, z))).content)["stress"].features
        assert feature.properties.get("mtb") is True

    @pytest.mark.parametrize("z", [12, 13])
    def test_a_table_without_the_column_draws_the_same(self, client, segment_schemas, z) -> None:
        live, _ = segment_schemas
        with connection.cursor() as cursor:
            cursor.execute(
                f"INSERT INTO {live}.segment (osm_way_id, ordinal, geometry, stress_tier, "
                "stress_rule, is_trail_class, facility) VALUES (9, 0, ST_MakeLine("
                "ST_MakePoint(%s, %s), ST_MakePoint(%s, %s)), 1, 'x', false, 'none')",
                [CENTRE[0] - 0.001, CENTRE[1], CENTRE[0] + 0.001, CENTRE[1]],
            )
        response = client.get(url(*tile_of(*CENTRE, z)))
        assert lines_in(response.content) == 1
        assert "+k" not in response["ETag"]

    def test_the_etag_names_the_column_and_the_format_is_bumped(self, client, ride) -> None:
        insert_ride(ride, run_mi=1.0)
        etag = client.get(url(*tile_of(*CENTRE, 12)))["ETag"]
        assert "+pkcfaqrMmwoxivsRuzhybjtlg-v21" in etag, etag
        assert stress_tiles.ETAG_LETTERS[stress_tiles.CALM_RUN_COLUMN] == "k"
        assert len(set(stress_tiles.ETAG_LETTERS.values())) == len(stress_tiles.ETAG_LETTERS)
        assert len(etag) < 64

    def test_the_rebuild_still_creates_the_index_and_the_column(self, segment_schemas) -> None:
        from pipeline import schema

        assert "calm_run_m      integer" in schema.SEGMENT_DDL
        assert schema.MTB_ONLY_COLUMN in schema.RIDE_INDEX_PREDICATE
        # The DDL as the rebuild runs it, in a schema of its own, before the fixture changed it.
        name = "ridecheck"
        drop_segment_schema(name)
        try:
            create_segment_schema(name)
            with connection.cursor() as cursor:
                cursor.execute(
                    "SELECT indexdef FROM pg_indexes WHERE schemaname = %s "
                    "AND indexname = 'segment_ride_geom_idx'",
                    [name],
                )
                (definition,) = cursor.fetchone()
        finally:
            drop_segment_schema(name)
        assert "USING gist (geometry)" in definition and "calm_run_m" in definition


# ---- TRAILS BESIDE A ROAD (OWNER-DECISIONS 403) ------------------------------------------------


@db
class TestRoadside:
    """A trail beside a road carries `roadside` (true or left out), which the map reads to draw
    one with no surface mapped as a paved path (403); only on a table with the column."""

    @pytest.fixture
    def beside(self, segment_schemas):
        live, _ = segment_schemas
        with connection.cursor() as cursor:
            cursor.execute(f"ALTER TABLE {live}.segment ADD COLUMN roadside boolean")
        return live

    def put(self, schema, roadside, lat_shift=0.0) -> None:
        lon, lat = CENTRE[0] - 0.001, CENTRE[1] + lat_shift
        with connection.cursor() as cursor:
            cursor.execute(
                f"INSERT INTO {schema}.segment (osm_way_id, ordinal, geometry, stress_tier, "
                "stress_rule, is_trail_class, is_unpaved, facility, roadside) VALUES (%s, 0, "
                "ST_MakeLine(ST_MakePoint(%s, %s), ST_MakePoint(%s, %s)), 1, 'x', true, null, "
                "'path', %s)",
                [11 if roadside else 12, lon, lat, lon + 0.002, lat, roadside],
            )

    @pytest.mark.parametrize("z", [10, 12, 14])
    def test_the_property_is_true_or_left_out(self, client, beside, z) -> None:
        self.put(beside, True)
        self.put(beside, False, lat_shift=0.0005)
        layer = decode(client.get(url(*tile_of(*CENTRE, z))).content)["stress"]
        marks = sorted(str(f.properties.get("roadside")) for f in layer.features)
        assert marks == ["None", "True"], marks
        assert all("unpaved" not in f.properties for f in layer.features), "surface unknown"

    def test_the_etag_names_the_column(self, client, beside) -> None:
        self.put(beside, True)
        etag = client.get(url(*tile_of(*CENTRE, 14)))["ETag"]
        assert "+pcfaqrMmwoxievsRuzhybjtlg-v21" in etag, etag
        assert stress_tiles.ETAG_LETTERS[stress_tiles.ROADSIDE_COLUMN] == "e"
        assert len(set(stress_tiles.ETAG_LETTERS.values())) == len(stress_tiles.ETAG_LETTERS)

    def test_a_table_without_the_column_carries_nothing(self, client, segment_schemas) -> None:
        live, _ = segment_schemas
        lon, lat = CENTRE[0] - 0.001, CENTRE[1]
        with connection.cursor() as cursor:
            cursor.execute(
                f"INSERT INTO {live}.segment (osm_way_id, ordinal, geometry, stress_tier, "
                "stress_rule, is_trail_class, facility) VALUES (13, 0, ST_MakeLine("
                "ST_MakePoint(%s, %s), ST_MakePoint(%s, %s)), 1, 'x', true, 'path')",
                [lon, lat, lon + 0.002, lat],
            )
        layer = decode(client.get(url(*tile_of(*CENTRE, 14))).content)["stress"]
        assert all("roadside" not in f.properties for f in layer.features)


# ---- SIDEWALKS (the owner, 2026-11-30: grey from LTS 3 up) ----------------------------------


@db
class TestSidewalk:
    """A sidewalk a bicycle may ride carries `sidewalk` (true or left out): one priced as a last
    resort (with no override row; not a link the sidewalk rule priced), or one named for the
    street it runs beside where the table has `sidepath_name`. The map leaves it to the route
    (stressStyle.js, hiddenSidewalk)."""

    def put(
        self, schema, way, rule="x", adjustment=None, sidepath=None, lat_shift=0.0, tier=3
    ) -> None:
        lon, lat = CENTRE[0] - 0.001, CENTRE[1] + lat_shift
        columns, values = "", []
        if sidepath is not None:
            columns, values = ", sidepath_name", [sidepath]
        with connection.cursor() as cursor:
            cursor.execute(
                f"INSERT INTO {schema}.segment (osm_way_id, ordinal, geometry, stress_tier, "
                f"stress_rule, stress_adjustment_id, is_trail_class, facility{columns}) "
                "VALUES (%s, 0, ST_MakeLine(ST_MakePoint(%s, %s), ST_MakePoint(%s, %s)), "
                "%s, %s, %s, true, 'path'"
                f"{', %s' if sidepath is not None else ''})",
                [way, lon, lat, lon + 0.002, lat, tier, rule, adjustment, *values],
            )

    def marks(self, client) -> dict:
        layer = decode(client.get(url(*tile_of(*CENTRE, 14))).content)["stress"]
        return {
            len(layer.features): sorted(str(f.properties.get("sidewalk")) for f in layer.features)
        }

    def test_a_last_resort_sidewalk_is_marked_and_an_override_a_link_or_another_way_is_not(
        self, client, segment_schemas
    ) -> None:
        live, _ = segment_schemas
        self.put(live, 21, rule=sidewalks.LAST_RESORT_RULE, tier=4)
        self.put(live, 22, rule=sidewalks.LAST_RESORT_RULE, lat_shift=0.0005)
        self.put(live, 23, rule=sidewalks.LAST_RESORT_RULE, adjustment="rater-1", lat_shift=0.001)
        # A link the sidewalk rule priced (a walk joining two streets) is drawn as the link it is.
        self.put(live, 24, rule=sidewalks.RULE, lat_shift=0.0015)
        self.put(live, 25, lat_shift=0.002)
        assert self.marks(client) == {5: ["None", "None", "None", "True", "True"]}

    def test_a_sidewalk_beside_a_street_is_marked_and_a_trail_link_is_not(
        self, client, segment_schemas
    ) -> None:
        live, _ = segment_schemas
        self.put(live, 25, sidepath="sidewalk beside Kemp Mill Road")
        self.put(live, 26, sidepath="path beside Kemp Mill Road", lat_shift=0.0005)
        # The only link between two drawn trails (the St. Elizabeths side path) keeps its line.
        self.put(live, 27, sidepath="sidewalk beside Saint Elizabeths Road", lat_shift=0.001)
        self.put(live, 28, rule=sidewalks.LAST_RESORT_RULE, lat_shift=0.0015)
        with connection.cursor() as cursor:
            cursor.execute(
                f"UPDATE {live}.segment SET trail_link = true WHERE osm_way_id IN (27, 28)"
            )
        assert self.marks(client) == {4: ["None", "None", "None", "True"]}
        etag = client.get(url(*tile_of(*CENTRE, 14)))["ETag"]
        assert stress_tiles.ETAG_LETTERS[stress_tiles.TRAIL_LINK_COLUMN] == "j"
        assert "j" in etag.split("+")[1].split("-")[0], etag

    def test_before_the_rebuild_marks_trail_links_only_last_resort_sidewalks_are(
        self, client, segment_schemas
    ) -> None:
        live, _ = segment_schemas
        with connection.cursor() as cursor:
            cursor.execute(f"ALTER TABLE {live}.segment DROP COLUMN trail_link")
        self.put(live, 29, sidepath="sidewalk beside Saint Elizabeths Road")
        self.put(live, 30, rule=sidewalks.LAST_RESORT_RULE, lat_shift=0.0005)
        assert self.marks(client) == {2: ["None", "True"]}


# ---- MOUNTAIN-BIKE LEVELS (OWNER-DECISIONS 456, 456a-c) ---------------------------------------


@db
class TestMtbLevel:
    """A mountain-bike trail carries its difficulty level, `mtb_level` (1-4, left out when
    null), which the map's mountain-bike layer draws in its level's colour; only from a
    table with the column, which the ETag names (`d`)."""

    @pytest.fixture
    def levelled(self, segment_schemas):
        live, _ = segment_schemas
        with connection.cursor() as cursor:
            cursor.execute(
                f"ALTER TABLE {live}.segment ADD COLUMN mtb_level smallint "
                "CHECK (mtb_level BETWEEN 1 AND 4)"
            )
        return live

    @staticmethod
    def put(schema, way, level, i, mtb=True) -> None:
        lon, lat = CENTRE[0] - 0.001, CENTRE[1] - 0.0015 + i * 0.0003
        columns = "mtb_level, " if level is not None or mtb else ""
        with connection.cursor() as cursor:
            cursor.execute(
                f"INSERT INTO {schema}.segment (osm_way_id, ordinal, geometry, stress_tier, "
                f"stress_rule, is_trail_class, is_unpaved, mtb_only, {columns}facility) VALUES "
                "(%s, 0, ST_MakeLine(ST_MakePoint(%s, %s), ST_MakePoint(%s, %s)), 1, 'x', true, "
                f"true, %s, {'%s, ' if columns else ''}'none')",
                [way, lon, lat, lon + 0.002, lat, mtb, *([level] if columns else [])],
            )

    def test_each_level_is_carried_and_a_null_is_left_out(self, client, levelled) -> None:
        for i, level in enumerate([1, 2, 3, 4, None]):
            self.put(levelled, 3100 + i, level, i)
        self.put(levelled, 3200, None, 6, mtb=False)
        layer = decode(client.get(url(*tile_of(*CENTRE, 14))).content)["stress"]
        found = sorted(
            (f.properties.get("mtb_level", 0), bool(f.properties.get("mtb")))
            for f in layer.features
        )
        assert found == [(0, False), (0, True), (1, True), (2, True), (3, True), (4, True)]
        assert all(f.properties.get("mtb_level") != 0 for f in layer.features)

    def test_the_column_holds_only_levels_1_to_4(self, levelled) -> None:
        from django.db import IntegrityError, transaction

        for bad in (0, 5):
            with pytest.raises(IntegrityError), transaction.atomic():
                self.put(levelled, 3300 + bad, bad, 0)

    def test_the_etag_names_the_column(self, client, levelled) -> None:
        self.put(levelled, 3400, 2, 0)
        etag = client.get(url(*tile_of(*CENTRE, 14)))["ETag"]
        assert "+pcfaqrMmwdoxivsRuzhybjtlg-v21" in etag, etag
        assert stress_tiles.ETAG_LETTERS[stress_tiles.MTB_LEVEL_COLUMN] == "d"
        assert len(set(stress_tiles.ETAG_LETTERS.values())) == len(stress_tiles.ETAG_LETTERS)
        assert stress_tiles.OPTIONAL_PROPERTIES["mtb_level"] == "mtb_level"

    def test_a_table_without_the_column_carries_nothing(self, client, segment_schemas) -> None:
        live, _ = segment_schemas
        lon, lat = CENTRE[0] - 0.001, CENTRE[1]
        with connection.cursor() as cursor:
            cursor.execute(
                f"INSERT INTO {live}.segment (osm_way_id, ordinal, geometry, stress_tier, "
                "stress_rule, is_trail_class, mtb_only, facility) VALUES (3500, 0, ST_MakeLine("
                "ST_MakePoint(%s, %s), ST_MakePoint(%s, %s)), 1, 'x', true, true, 'none')",
                [lon, lat, lon + 0.002, lat],
            )
        response = client.get(url(*tile_of(*CENTRE, 14)))
        layer = decode(response.content)["stress"]
        assert layer.features and all("mtb_level" not in f.properties for f in layer.features)
        assert "d" not in response["ETag"].split("+")[1].split("-")[0]

    def test_the_longest_etag_fits_the_cache_key(self) -> None:
        every = frozenset(stress_tiles.ETAG_LETTERS)
        assert len(stress_tiles.etag_for(4_294_967_295, every, 999_999)) <= 64


@db
class TestMtbName:
    """A mountain-bike trail carries its name as `name` (the owner, 2026-10-10: "Also, for
    mountain bikes, try to make sure trail names are added in if they are available."),
    left out where none is mapped, only from a table with the column, which the ETag names
    (`n`). The name's fallbacks (`mtb:name`, `ref`) are the rebuild's (tests/test_mtb_level.py)."""

    @pytest.fixture
    def named(self, segment_schemas):
        live, _ = segment_schemas
        with connection.cursor() as cursor:
            cursor.execute(f"ALTER TABLE {live}.segment ADD COLUMN mtb_name text")
        return live

    @staticmethod
    def put(schema, way, name, i, mtb=True) -> None:
        lon, lat = CENTRE[0] - 0.001, CENTRE[1] - 0.0015 + i * 0.0003
        with connection.cursor() as cursor:
            cursor.execute(
                f"INSERT INTO {schema}.segment (osm_way_id, ordinal, geometry, stress_tier, "
                "stress_rule, is_trail_class, is_unpaved, mtb_only, mtb_name, facility) VALUES "
                "(%s, 0, ST_MakeLine(ST_MakePoint(%s, %s), ST_MakePoint(%s, %s)), 1, 'x', true, "
                "true, %s, %s, 'none')",
                [way, lon, lat, lon + 0.002, lat, mtb, name],
            )

    def test_the_name_is_carried_and_a_null_is_left_out(self, client, named) -> None:
        self.put(named, 3600, "Rosaryville Trail", 0)
        self.put(named, 3601, None, 1)
        layer = decode(client.get(url(*tile_of(*CENTRE, 14))).content)["stress"]
        names = sorted(str(f.properties.get("name")) for f in layer.features)
        assert names == ["None", "Rosaryville Trail"], names

    def test_a_named_trail_carries_its_blaze_and_an_unnamed_one_is_named(
        self, client, named
    ) -> None:
        """Stephen, 2026-12-22: "If the trail is unnamed, then call it Unnamed Trail/Path/Road".
        One with no blaze keeps no name."""
        self.put(named, 3604, "Rosaryville Trail", 0)
        self.put(named, 3605, None, 1)
        self.put(named, 3606, None, 2)
        with connection.cursor() as cursor:
            cursor.execute(
                f"UPDATE {named}.segment SET trail_blaze = 'yellow' WHERE osm_way_id < 3606"
            )
        layer = decode(client.get(url(*tile_of(*CENTRE, 14))).content)["stress"]
        blazes = sorted(
            (str(f.properties.get("name")), str(f.properties.get("blaze"))) for f in layer.features
        )
        assert blazes == [
            ("None", "None"),
            ("Rosaryville Trail", "yellow"),
            ("Unnamed Trail", "yellow"),
        ], blazes

    def test_the_etag_names_the_column(self, client, named) -> None:
        self.put(named, 3602, "Fairland Loop", 0)
        etag = client.get(url(*tile_of(*CENTRE, 14)))["ETag"]
        assert "+pcfaqrMmwnoxivsRuzhybjtlg-v21" in etag, etag
        assert stress_tiles.ETAG_LETTERS[stress_tiles.MTB_NAME_COLUMN] == "n"
        assert len(set(stress_tiles.ETAG_LETTERS.values())) == len(stress_tiles.ETAG_LETTERS)
        assert stress_tiles.OPTIONAL_PROPERTIES["name"] == "mtb_name"

    def test_a_table_without_the_column_carries_no_name(self, client, segment_schemas) -> None:
        live, _ = segment_schemas
        lon, lat = CENTRE[0] - 0.001, CENTRE[1]
        with connection.cursor() as cursor:
            cursor.execute(
                f"INSERT INTO {live}.segment (osm_way_id, ordinal, geometry, stress_tier, "
                "stress_rule, is_trail_class, mtb_only, facility) VALUES (3603, 0, ST_MakeLine("
                "ST_MakePoint(%s, %s), ST_MakePoint(%s, %s)), 1, 'x', true, true, 'none')",
                [lon, lat, lon + 0.002, lat],
            )
        layer = decode(client.get(url(*tile_of(*CENTRE, 14))).content)["stress"]
        assert layer.features and all("name" not in f.properties for f in layer.features)


@db
class TestMtbEveryZoom:
    """Every mountain-bike trail at every zoom (the owner, 2026-10-28: "When on Mountain bike
    mode, you should generally show the mountain bike trails at any zoom so people can see
    them."): the z7-11 tiles keep a short one the long-trails rule would leave out, and still
    leave out a short ordinary path; the front end draws them that far out in the Mountain
    Bike ride type alone. And a rated trail carries its two scales as mapped."""

    @pytest.fixture
    def live(self, segment_schemas):
        live, _ = segment_schemas
        with connection.cursor() as cursor:
            cursor.execute(
                f"ALTER TABLE {live}.segment ADD COLUMN IF NOT EXISTS mtb_level smallint"
            )
            cursor.execute(f"ALTER TABLE {live}.segment ADD COLUMN IF NOT EXISTS trail_tags jsonb")
        return live

    @staticmethod
    def put(schema, way, i, mtb, level=None, tags=None, facility="none") -> None:
        lon, lat = CENTRE[0] - 0.001, CENTRE[1] - 0.0015 + i * 0.0003
        with connection.cursor() as cursor:
            cursor.execute(
                f"INSERT INTO {schema}.segment (osm_way_id, ordinal, geometry, stress_tier, "
                "stress_rule, is_trail_class, is_unpaved, mtb_only, mtb_level, trail_tags, "
                "facility, trail_route, trail_run_m) VALUES (%s, 0, ST_MakeLine(ST_MakePoint(%s, "
                "%s), ST_MakePoint(%s, %s)), 1, 'x', true, true, %s, %s, %s, %s, 0, 0)",
                [
                    way,
                    lon,
                    lat,
                    lon + 0.002,
                    lat,
                    mtb,
                    level,
                    json.dumps(tags) if tags else None,
                    facility,
                ],
            )

    @pytest.mark.parametrize("z", [7, 9, 10, 11])
    def test_a_short_mountain_bike_trail_is_kept_zoomed_out(self, client, live, z) -> None:
        self.put(live, 3700, 0, True, 2)
        # A short ordinary path on no route, which the long-trails rule still leaves out.
        self.put(live, 3701, 1, False, facility="path")
        layer = decode(client.get(url(*tile_of(*CENTRE, z))).content).get("stress")
        assert layer is not None
        assert [f.properties.get("mtb") for f in layer.features] == [True]

    def test_the_scales_are_carried_on_a_rated_trail(self, client, live) -> None:
        self.put(
            live, 3702, 0, True, 3, {"mtb:scale": "2", "mtb:scale:imba": "3", "surface": "dirt"}
        )
        self.put(live, 3703, 1, True, None, {"mtb:scale": "0"})
        layer = decode(client.get(url(*tile_of(*CENTRE, 14))).content)["stress"]
        rated = [f.properties for f in layer.features if f.properties.get("mtb_level") == 3]
        assert [(p.get("mtb_scale"), p.get("mtb_imba")) for p in rated] == [("2", "3")]
        # An unrated trail carries neither: the card says it is not rated.
        unrated = [f.properties for f in layer.features if "mtb_level" not in f.properties]
        assert unrated and all("mtb_scale" not in p and "mtb_imba" not in p for p in unrated)

    def test_the_etag_names_the_kept_tags(self) -> None:
        assert stress_tiles.ETAG_LETTERS[stress_tiles.TRAIL_TAGS_COLUMN] == "g"
        assert len(set(stress_tiles.ETAG_LETTERS.values())) == len(stress_tiles.ETAG_LETTERS)


@db
class TestTrailName:
    """A major trail carries its name as `trail_name` (the owner, 2026-10-21: "Major off road
    bike trails like the Metropolitan Branch Trail should be named on the map."): a path the
    z11 map keeps as a long trail, from z12, and no other way."""

    @staticmethod
    def names(client, z) -> list:
        layers = decode(client.get(url(*tile_of(*CENTRE, z))).content)
        return [f.properties.get("trail_name") for f in layers["stress"].features] if layers else []

    @pytest.mark.parametrize(
        ("unpaved", "route", "run_mi", "named"),
        [
            (False, 3, 0.2, True),  # on a regional bicycle route
            (False, 2, 0.2, True),  # on a long walking route
            (False, 1, 0.2, False),  # a local route is not enough
            (False, 0, 2.5, True),  # a long enough named run
            (False, 0, 2.4, False),
            (True, 0, 4.9, False),  # an unpaved run needs 5 mi
            (True, 0, 5.0, True),
            (True, 2, 0.2, False),  # and a walking route keeps only a paved way
            (True, 3, 0.2, True),  # the C&O towpath's USBR 50
        ],
    )
    @pytest.mark.parametrize("z", [12, 13, 14])
    def test_a_major_trail_is_named(
        self, client, segment_schemas, z, unpaved, route, run_mi, named
    ) -> None:
        live, _ = segment_schemas
        insert_trail(live, unpaved, route, run_mi)
        with connection.cursor() as cursor:
            cursor.execute(f"UPDATE {live}.segment SET trail_name = 'Metropolitan Branch Trail'")
        assert self.names(client, z) == (["Metropolitan Branch Trail"] if named else [None])

    @pytest.mark.parametrize("z", [10, 11])
    def test_zoomed_out_tiles_name_the_long_trails(self, client, segment_schemas, z) -> None:
        """The owner, 2026-10-21: "And futher out obviously label the long ones" ... "Basically
        anything long". A z10-11 tile's trails are the long ones, so each carries its name."""
        live, _ = segment_schemas
        insert_trail(live, False, 3, 10.0)
        with connection.cursor() as cursor:
            cursor.execute(f"UPDATE {live}.segment SET trail_name = 'Capital Crescent Trail'")
        assert self.names(client, z) == ["Capital Crescent Trail"]

    @staticmethod
    def insert_split_trail(live, name="Sligo Creek Trail", tiers=(1, 1, 1, 1), mtb=False) -> None:
        """A named trail of four segments, as the rebuild stores one cut at its junctions, every
        other one drawn the other way round (as OSM's ways often are), each of its own tier."""
        lon, lat, step = CENTRE[0] - 0.002, CENTRE[1], 0.001
        with connection.cursor() as cursor:
            for i, tier in enumerate(tiers):
                a, b = (lon + i * step, lon + (i + 1) * step)
                a, b = (b, a) if i % 2 else (a, b)
                cursor.execute(
                    f"INSERT INTO {live}.segment (osm_way_id, ordinal, geometry, stress_tier, "
                    "stress_rule, is_trail_class, is_unpaved, facility, trail_name, trail_route, "
                    "trail_run_m) VALUES (%s, 0, ST_MakeLine(ST_MakePoint(%s, %s), "
                    "ST_MakePoint(%s, %s)), %s, %s, true, false, 'path', %s, 3, %s)",
                    [
                        70 + i, a, lat, b, lat, tier, trail_rule("path", OPEN), name,
                        round(10 * MILE),
                    ],
                )  # fmt: skip

    @pytest.mark.parametrize("z", [10, 11, 12, 13, 14])
    def test_a_trails_name_has_one_line_to_sit_on(self, client, segment_schemas, z) -> None:
        """The owner, 2026-11-04: "If anything more labeling on the longer distance trails". A
        trail is cut into a segment per junction and a feature per class, each too short for its
        name; the names' own layer joins them, one line per name, whichever way each was drawn."""
        live, _ = segment_schemas
        self.insert_split_trail(live, tiers=(1, 2, 1, 2))
        layers = decode(client.get(url(*tile_of(*CENTRE, z))).content)
        names = layers[stress_tiles.TRAIL_NAME_LAYER].features
        assert [f.properties for f in names] == [{"trail_name": "Sligo Creek Trail"}]
        assert len(names[0].lines) == 1, names[0].lines
        # The lines are drawn from the stress layer as before, a feature per class.
        assert len([f for f in layers["stress"].features if f.properties.get("trail_name")]) >= 2

    @pytest.mark.parametrize("z", [10, 11, 12, 13, 14])
    def test_a_names_car_free_times_are_its_lines(self, client, segment_schemas, z) -> None:
        """A way a zoomed-out tile holds only for its car-free times (`car_free_only`) is named
        in those times alone, as its line is drawn: the names' layer carries the same times."""
        live, _ = segment_schemas
        insert_trail(live, False, 3, 10.0, car_free=["weekend"])
        with connection.cursor() as cursor:
            cursor.execute(
                f"UPDATE {live}.segment SET facility = 'none', is_trail_class = false, "
                "trail_name = 'Beach Drive', bike_popular = 3"
            )
        layers = decode(client.get(url(*tile_of(*CENTRE, z))).content)
        lines = [f for f in layers["stress"].features if f.properties.get("trail_name")]
        names = layers.get(stress_tiles.TRAIL_NAME_LAYER)
        if not lines:
            assert names is None
            return
        assert [f.properties.get("car_free_only") for f in names.features] == [
            f.properties.get("car_free_only") for f in lines
        ]

    def test_a_name_carries_its_blaze(self, client, segment_schemas) -> None:
        """Stephen, 2026-12-21: "make the text of the trail in the blaze color". The blaze rides
        beside the name in the names' layer, and not on the stress layer's lines."""
        live, _ = segment_schemas
        self.insert_split_trail(live, tiers=(1, 2))
        with connection.cursor() as cursor:
            cursor.execute(f"UPDATE {live}.segment SET trail_blaze = 'red'")
        layers = decode(client.get(url(*tile_of(*CENTRE, 12))).content)
        names = layers[stress_tiles.TRAIL_NAME_LAYER].features
        assert [f.properties for f in names] == [
            {"trail_name": "Sligo Creek Trail", "blaze": "red"}
        ]
        assert all("blaze" not in f.properties for f in layers["stress"].features)
        assert stress_tiles.ETAG_LETTERS[stress_tiles.TRAIL_BLAZE_COLUMN] == "y"

    @staticmethod
    def put_unnamed(live, way, i, columns: dict) -> None:
        """A way with no name as the rebuild writes it: 170 m long, `i` lines up."""
        row = {
            "stress_tier": 1,
            "stress_rule": trail_rule("path", OPEN),
            "is_trail_class": True,
            "is_unpaved": None,
            "facility": "path",
            **columns,
        }
        lon, lat = CENTRE[0] - 0.001, CENTRE[1] - 0.0015 + i * 0.0003
        with connection.cursor() as cursor:
            cursor.execute(
                f"INSERT INTO {live}.segment (osm_way_id, ordinal, geometry, {', '.join(row)}) "
                "VALUES (%s, 0, ST_MakeLine(ST_MakePoint(%s, %s), ST_MakePoint(%s, %s)), "
                f"{', '.join(['%s'] * len(row))})",
                [way, lon, lat, lon + 0.002, lat, *row.values()],
            )

    def names_layer(self, client, z) -> list[tuple]:
        layers = decode(client.get(url(*tile_of(*CENTRE, z))).content)
        layer = layers.get(stress_tiles.TRAIL_NAME_LAYER)
        return sorted(
            (f.properties["trail_name"], f.properties.get("blaze"))
            for f in (layer.features if layer else [])
        )

    def test_a_blazed_way_with_no_name_is_labeled_by_its_kind(
        self, client, segment_schemas
    ) -> None:
        """Stephen, 2026-12-22: "If the trail is unnamed, then call it Unnamed Trail/Path/Road".
        The blue-blazed track at CREW Flint Pen Strand (way 1564717460: no name, no bicycle tag,
        so no path facility and no trail class), a paved path, a dirt one and a service road; two
        colors are two labels. The same ways with no blaze are not labeled."""
        live, _ = segment_schemas
        with connection.cursor() as cursor:
            cursor.execute(f"ALTER TABLE {live}.segment ADD COLUMN IF NOT EXISTS mtb_name text")
        road = {"is_trail_class": False, "facility": "none", "stress_rule": "mixed traffic"}
        ways = [
            {**road, "is_unpaved": True, "trail_blaze": "blue"},
            {"is_unpaved": True, "trail_blaze": "red"},
            {"is_unpaved": False, "trail_blaze": "blue"},
            {**road, "trail_blaze": "white"},
            {"sidepath_name": "path beside Bonita Beach Road", "trail_blaze": "green"},
            {"sidepath_name": "sidewalk beside Bonita Beach Road", "trail_blaze": "pink"},
            {**road, "is_unpaved": True},
            {"is_unpaved": True},
            dict(road),
        ]
        for i, columns in enumerate(ways):
            self.put_unnamed(live, 80 + i, i, columns)
        for z in (14, 16):
            assert self.names_layer(client, z) == [
                ("Path beside Bonita Beach Road", "green"),
                ("Unnamed Path", "blue"),
                ("Unnamed Road", "white"),
                ("Unnamed Trail", "blue"),
                ("Unnamed Trail", "red"),
            ]
        assert self.names_layer(client, 13) == []

    def test_a_blazed_mountain_bike_shortcut_is_labeled_on_the_mountain_bike_layer(
        self, client, segment_schemas
    ) -> None:
        """The other Flint Pen shortcuts (highway=path, bicycle=yes, no surface, in a preserve):
        the mountain-bike class, drawn and labeled on that layer by `name`, not in the names'."""
        live, _ = segment_schemas
        with connection.cursor() as cursor:
            cursor.execute(f"ALTER TABLE {live}.segment ADD COLUMN IF NOT EXISTS mtb_name text")
        self.put_unnamed(live, 90, 0, {"mtb_only": True, "trail_blaze": "blue"})
        self.put_unnamed(live, 91, 1, {"mtb_only": True})
        layer = decode(client.get(url(*tile_of(*CENTRE, 15))).content)["stress"]
        assert sorted(
            (f.properties["mtb"], str(f.properties.get("name")), str(f.properties.get("blaze")))
            for f in layer.features
        ) == [(True, "None", "None"), (True, "Unnamed Trail", "blue")]
        assert self.names_layer(client, 15) == []
        # Zoomed out too, as those trails' names are (MTB_NAME_RULE); the map draws none there.
        layer = decode(client.get(url(*tile_of(*CENTRE, 11))).content)["stress"]
        assert "Unnamed Trail" in {f.properties.get("name") for f in layer.features}

    def test_a_mountain_bike_trail_is_not_in_the_names_layer(self, client, segment_schemas) -> None:
        live, _ = segment_schemas
        insert_trail(live, False, 3, 10.0)
        with connection.cursor() as cursor:
            cursor.execute(f"ALTER TABLE {live}.segment ADD COLUMN IF NOT EXISTS mtb_only boolean")
            cursor.execute(f"UPDATE {live}.segment SET mtb_only = true")
        layers = decode(client.get(url(*tile_of(*CENTRE, 12))).content)
        assert stress_tiles.TRAIL_NAME_LAYER not in layers

    def test_no_names_layer_without_a_name(self, client, segment_schemas) -> None:
        live, _ = segment_schemas
        insert_trail(live, False, 3)
        layers = decode(client.get(url(*tile_of(*CENTRE, 12))).content)
        assert stress_tiles.TRAIL_NAME_LAYER not in layers
        assert layers["stress"].features

    def test_a_road_is_not_named_as_a_trail(self, client, segment_schemas) -> None:
        """A calm road carries `trail_name` for its calm run; a road closed to cars at set
        times keeps its street name. Neither is a trail name."""
        live, _ = segment_schemas
        insert_trail(live, False, 3, 10.0, car_free=["weekend"])
        with connection.cursor() as cursor:
            cursor.execute(
                f"UPDATE {live}.segment SET facility = 'none', is_trail_class = false, "
                "trail_name = 'Beach Drive'"
            )
        assert self.names(client, 14) == [None]

    @pytest.mark.parametrize(("popular", "named"), [(3, True), (2, False), (None, False)])
    @pytest.mark.parametrize("z", [10, 11, 12, 14])
    def test_a_major_corridor_is_named(self, client, segment_schemas, z, popular, named) -> None:
        """The owner, 2026-10-23: "the trails should be lableled at this zoom" ... "and the
        major corridors". A street of the top popular class carries its name at z10-11; from
        z12 the base map names it."""
        named = named and z < 12
        live, _ = segment_schemas
        insert_trail(live, False, 3, 10.0)
        with connection.cursor() as cursor:
            cursor.execute(
                f"UPDATE {live}.segment SET facility = 'none', is_trail_class = false, "
                "trail_name = 'Q Street Northwest', bike_popular = %s",
                [popular or 0],
            )
        names = self.names(client, z)
        assert names == (["Q Street Northwest"] if named else [None] if names else [])

    def test_a_table_without_the_long_trail_columns_names_nothing(
        self, client, segment_schemas
    ) -> None:
        live, _ = segment_schemas
        insert_trail(live, False, 3, 10.0)
        with connection.cursor() as cursor:
            cursor.execute(f"ALTER TABLE {live}.segment DROP COLUMN trail_run_m")
        assert self.names(client, 14) == [None]


@db
class TestMassCapacity:
    """The Mass Ride map's per-segment capacity, `rpm` (OWNER-DECISIONS 325-327, 387),
    carried exactly as the other optional columns are: only from a table that has
    the column, rounded so the zoomed-out levels still merge, and named in the ETag."""

    @staticmethod
    def insert_roads(schema, capacities) -> None:
        with connection.cursor() as cursor:
            for i, rpm in enumerate(capacities):
                lon, lat = CENTRE[0] - 0.001, CENTRE[1] - 0.0018 + i * 0.00025
                cursor.execute(
                    f"INSERT INTO {schema}.segment (osm_way_id, ordinal, geometry, stress_tier, "
                    "stress_rule, mass_usable_width_m) VALUES (%s, 0, ST_MakeLine("
                    "ST_MakePoint(%s, %s), ST_MakePoint(%s, %s)), 3, 'x', %s)",
                    [2000 + i, lon, lat, lon + 0.002, lat, rpm / flow.level_riders_per_min(1.0)],
                )

    @staticmethod
    def rpms(client, z) -> list:
        layer = decode(client.get(url(*tile_of(*CENTRE, z))).content)["stress"]
        return sorted(f.properties.get("rpm", -1) for f in layer.features)

    def test_the_tile_carries_the_capacity_rounded_down_to_ten(self, client, segment_schemas):
        live, _ = segment_schemas
        self.insert_roads(live, [44, 99, 119, 120, 198, 199, 200, 593])
        assert self.rpms(client, 14) == [40, 90, 110, 120, 190, 190, 200, 590]

    def test_a_band_edge_never_moves_band_in_the_tile(self) -> None:
        """The bands are 60, 120 and 200 (OWNER-DECISIONS 327): multiples of the step."""
        assert all(edge % stress_tiles.RPM_STEP == 0 for edge in (60, 120, 200))

    def test_the_busy_level_merges_by_the_rounded_figure(self, client, segment_schemas):
        live, _ = segment_schemas
        self.insert_roads(live, [191, 195, 199, 205])
        assert self.rpms(client, 12) == [190, 200]

    def test_a_table_without_the_column_carries_nothing_and_says_so(
        self, client, segment_schemas
    ) -> None:
        """Until a rebuild writes the column the tiles are as they were, and the
        Mass Ride map keeps its current styling (the front end sees no `rpm`)."""
        live, _ = segment_schemas
        self.insert_roads(live, [99])
        before = client.get(url(*tile_of(*CENTRE, 14)))
        assert "+pcfaqrMmwoxivsRuzhybjtlg-v" in before["ETag"]
        with connection.cursor() as cursor:
            cursor.execute(f"ALTER TABLE {live}.segment DROP COLUMN mass_usable_width_m")
        after = client.get(url(*tile_of(*CENTRE, 14)))
        assert self.rpms(client, 14) == [-1]
        assert "+pcfaqrMmoxivsRuzhybjtlg-v" in after["ETag"]

    def test_the_etag_letter_and_the_property_come_from_the_column(self) -> None:
        # `w` for width: `r` is the rough surface's (`is_rough`), one letter a column.
        assert stress_tiles.ETAG_LETTERS["mass_usable_width_m"] == "w"
        assert stress_tiles.ETAG_LETTERS["is_rough"] == "r"
        assert len(set(stress_tiles.ETAG_LETTERS.values())) == len(stress_tiles.ETAG_LETTERS)
        assert stress_tiles.OPTIONAL_PROPERTIES["rpm"] == "mass_usable_width_m"


@db
class TestAtv:
    """A mountain-bike trail shared with ATVs and dirt bikes carries `atv` (true or left out),
    which the map draws on a yellow edge (the owner, 2026-12-26: "have that white be a caution
    yellow"); only a mountain-bike trail, and only from a table with the hazards."""

    @pytest.mark.parametrize("z", [10, 12, 14])
    def test_only_a_shared_mountain_bike_trail_carries_it(self, client, segment_schemas, z) -> None:
        live, _ = segment_schemas
        rows = [  # way, mtb_only, hazard
            (3700, True, "atv"),
            (3701, True, "cobbles,atv/list"),
            (3702, True, "cobbles,atv"),
            (3703, True, None),
            (3704, False, "atv"),
        ]
        lon = CENTRE[0] - 0.001
        with connection.cursor() as cursor:
            for i, (way, mtb, hazard) in enumerate(rows):
                lat = CENTRE[1] - 0.0015 + i * 0.0005
                cursor.execute(
                    f"INSERT INTO {live}.segment (osm_way_id, ordinal, geometry, stress_tier, "
                    "stress_rule, is_trail_class, is_unpaved, mtb_only, hazard, facility) VALUES "
                    "(%s, 0, ST_MakeLine(ST_MakePoint(%s, %s), ST_MakePoint(%s, %s)), 1, 'x', "
                    "true, true, %s, %s, 'path')",
                    [way, lon, lat, lon + 0.002, lat, mtb, hazard],
                )
        response = client.get(url(*tile_of(*CENTRE, z)))
        found = {
            (f.properties.get("mtb"), f.properties.get("atv"))
            for f in decode(response.content)["stress"].features
        }
        assert found == {(True, True), (True, None), (None, None)}
        assert "q" in response["ETag"].split("+")[1].split("-")[0]
        assert len(set(stress_tiles.ETAG_LETTERS.values())) == len(stress_tiles.ETAG_LETTERS)

    def test_a_table_without_the_hazards_carries_nothing(self, client, segment_schemas) -> None:
        live, _ = segment_schemas
        with connection.cursor() as cursor:
            cursor.execute(f"ALTER TABLE {live}.segment DROP COLUMN IF EXISTS hazard")
            cursor.execute(
                f"INSERT INTO {live}.segment (osm_way_id, ordinal, geometry, stress_tier, "
                "stress_rule, is_trail_class, mtb_only, facility) VALUES (3710, 0, ST_MakeLine("
                "ST_MakePoint(%s, %s), ST_MakePoint(%s, %s)), 1, 'x', true, true, 'none')",
                [CENTRE[0] - 0.001, CENTRE[1], CENTRE[0] + 0.001, CENTRE[1]],
            )
        response = client.get(url(*tile_of(*CENTRE, 14)))
        (feature,) = decode(response.content)["stress"].features
        assert feature.properties.get("mtb") is True and "atv" not in feature.properties


# The riders-a-minute figure each format pair was drawn with. A tuned flow constant
# (FOLLOWUP-FLOW-CALIBRATION) changes `rpm` in every tile without changing either tile
# tag, so it has to come with a bump of both FORMAT_VERSIONs and a row here.
RPM_PER_METRE_BY_FORMAT = {
    (7, 2): "29.526",
    (8, 2): "29.526",
    (9, 2): "29.526",
    (10, 2): "29.526",
    (11, 2): "29.526",
    (13, 2): "29.526",
    (14, 2): "29.526",
    (15, 2): "29.526",
    (16, 2): "29.526",
    (17, 2): "29.526",
    (18, 2): "29.526",
    (19, 2): "29.526",
    (20, 2): "29.526",
    (21, 2): "29.526",
}


def test_a_tuned_flow_constant_bumps_both_tile_formats() -> None:
    """REBUILD-BUNDLE correctness review, nit 3: neither ETag carries the constant."""
    from core import mass_tiles, stress_tiles

    formats = (stress_tiles.FORMAT_VERSION, mass_tiles.FORMAT_VERSION)
    assert formats in RPM_PER_METRE_BY_FORMAT, (
        f"tile formats {formats} have no recorded riders-a-minute figure: add the row"
    )
    assert stress_tiles.RPM_PER_METRE_SQL == RPM_PER_METRE_BY_FORMAT[formats], (
        f"RPM_PER_METRE_SQL is {stress_tiles.RPM_PER_METRE_SQL}, but formats {formats} were "
        f"drawn at {RPM_PER_METRE_BY_FORMAT[formats]}: bump both FORMAT_VERSIONs "
        "(stress_tiles and mass_tiles) so the cache and the browsers drop the old rpm"
    )


# ---- THE CITY GRID (the owner, 2026-10-21: "City only, via a server flag") ---------------------

R_3857 = 6378137
WORLD_M = 2 * math.pi * R_3857


def _cell_centre(lon: float, lat: float) -> tuple[float, float]:
    """The middle of the DENSE_CELL_M square holding (lon, lat), in EPSG:3857 metres."""
    cell = stress_tiles.DENSE_CELL_M
    x = R_3857 * math.radians(lon)
    y = R_3857 * math.log(math.tan(math.pi / 4 + math.radians(lat) / 2))
    return (math.floor(x / cell) + 0.5) * cell, (math.floor(y / cell) + 0.5) * cell


def _lonlat(x: float, y: float) -> tuple[float, float]:
    return math.degrees(x / R_3857), math.degrees(2 * math.atan(math.exp(y / R_3857)) - math.pi / 2)


def insert_streets(schema, count: int, *, length_m=500.0, first_way=1000) -> tuple[float, float]:
    """`count` plain streets of `length_m` (EPSG:3857 metres) east-west across the middle
    of the square holding CENTRE, 30 m apart; the square's middle, in degrees."""
    cx, cy = _cell_centre(*CENTRE)
    with connection.cursor() as cursor:
        for i in range(count):
            y = cy - 450 + i * 30
            (w, s), (e, n) = _lonlat(cx - length_m / 2, y), _lonlat(cx + length_m / 2, y)
            cursor.execute(
                f"INSERT INTO {schema}.segment (osm_way_id, ordinal, geometry, stress_tier, "
                "stress_rule, is_trail_class, is_unpaved, facility) VALUES (%s, 0, ST_MakeLine("
                "ST_MakePoint(%s, %s), ST_MakePoint(%s, %s)), 2, 'x', false, false, 'none')",
                [first_way + i, w, s, e, n],
            )
    return _lonlat(cx, cy)


@db
class TestCityGrid:
    """A z12-13 feature carries `dense` where its ways lie in a square of at least
    DENSE_ROAD_M of road; elsewhere (a rural road, a suburb's loops) it carries nothing, and
    the map draws the street at every zoom (the city ladder waits only on a dense one)."""

    @pytest.mark.parametrize("z", [12, 13])
    def test_a_city_grid_is_dense(self, client, segment_schemas, z) -> None:
        live, _ = segment_schemas
        count = math.ceil(stress_tiles.DENSE_ROAD_M / 500) + 1
        middle = insert_streets(live, count)
        (feature,) = decode(client.get(url(*tile_of(*middle, z))).content)["stress"].features
        assert feature.properties.get("dense") is True
        assert len(feature.lines) == count

    @pytest.mark.parametrize("z", [12, 13])
    @pytest.mark.parametrize("streets", [1, math.floor(stress_tiles.DENSE_ROAD_M / 500) - 1])
    def test_a_rural_road_or_a_square_under_the_bar_is_not(
        self, client, segment_schemas, z, streets
    ) -> None:
        live, _ = segment_schemas
        middle = insert_streets(live, streets)
        (feature,) = decode(client.get(url(*tile_of(*middle, z))).content)["stress"].features
        assert "dense" not in feature.properties

    def test_the_grid_splits_only_its_square(self, client, segment_schemas) -> None:
        """A road in the next square along keeps full width, drawn in the same tile."""
        live, _ = segment_schemas
        middle = insert_streets(live, math.ceil(stress_tiles.DENSE_ROAD_M / 500) + 1)
        cx, cy = _cell_centre(*CENTRE)
        (w, s), (e, n) = (_lonlat(cx + stress_tiles.DENSE_CELL_M + d, cy) for d in (-200, 200))
        with connection.cursor() as cursor:
            cursor.execute(
                f"INSERT INTO {live}.segment (osm_way_id, ordinal, geometry, stress_tier, "
                "stress_rule, is_trail_class, is_unpaved, facility) VALUES (9, 0, ST_MakeLine("
                "ST_MakePoint(%s, %s), ST_MakePoint(%s, %s)), 2, 'x', false, false, 'none')",
                [w, s, e, n],
            )
        features = decode(client.get(url(*tile_of(*middle, 12))).content)["stress"].features
        assert sorted(f.properties.get("dense", False) for f in features) == [False, True]

    def test_a_square_across_a_tile_edge_reads_the_same_from_both_tiles(
        self, client, segment_schemas
    ) -> None:
        """Ways the tile does not draw, starting in a square it touches, count: one short
        street just inside a tile's east edge is dense because of the grid just outside it,
        and the grid is dense from its own tile."""
        live, _ = segment_schemas
        cell = stress_tiles.DENSE_CELL_M
        for z in (12, 13):
            for dx in range(-3, 4):
                _, tx, ty = tile_of(*CENTRE, z)
                tx += dx
                edge = (tx + 1) * WORLD_M / 2**z - WORLD_M / 2  # the tile's east edge, x
                west, east = edge - math.floor(edge / cell) * cell, cell - edge % cell
                if west > 300 and east > 400 and east < cell:
                    break
            else:
                continue
            break
        cy = _cell_centre(*CENTRE)[1]
        count = math.ceil(stress_tiles.DENSE_ROAD_M / 200) + 1
        with connection.cursor() as cursor:
            # Past the west tile's buffer (76 m at z12), so it draws only its own street.
            rows = [(edge + 100, edge + 300, cy - 450 + i * 900 / count) for i in range(count)]
            rows.append((edge - 250, edge - 50, cy))
            for way, (x0, x1, y) in enumerate(rows):
                (w, s), (e, n) = _lonlat(x0, y), _lonlat(x1, y)
                cursor.execute(
                    f"INSERT INTO {live}.segment (osm_way_id, ordinal, geometry, stress_tier, "
                    "stress_rule, is_trail_class, is_unpaved, facility) VALUES (%s, 0, "
                    "ST_MakeLine(ST_MakePoint(%s, %s), ST_MakePoint(%s, %s)), 2, 'x', false, "
                    "false, 'none')",
                    [2000 + way, w, s, e, n],
                )
        ty = tile_of(*_lonlat(edge - 150, cy), z)[2]
        for tile_x in (tx, tx + 1):
            features = decode(client.get(url(z, tile_x, ty)).content)["stress"].features
            assert features and all(f.properties.get("dense") is True for f in features)
        (inside,) = decode(client.get(url(z, tx, ty)).content)["stress"].features
        assert len(inside.lines) == 1  # the one street the west tile draws: the grid is past it

    def test_a_stray_bit_at_zoom_9_is_drawn_from_10(self, client, segment_schemas) -> None:
        live, _ = segment_schemas
        middle = insert_streets(live, 1)
        with connection.cursor() as cursor:
            cursor.execute(f"UPDATE {live}.segment SET stray_zoom = 9, bike_popular = 3")
        drawn = [
            bool(decode(client.get(url(*tile_of(*middle, z))).content).get("stress"))
            for z in (7, 9, 10, 11)
        ]
        assert drawn == [False, False, True, True]

    def test_a_stray_bit_is_an_orphan_up_to_its_zoom(self, client, segment_schemas) -> None:
        """`stray_zoom` 12: left out at z12 (`overview` 2, which the map does not draw), and as
        it was at z13 (`pipeline.bike_network.mark_street_strays`)."""
        live, _ = segment_schemas
        middle = insert_streets(live, 1)
        with connection.cursor() as cursor:
            cursor.execute(f"UPDATE {live}.segment SET stray_zoom = 12, overview = 1")
        for z, overview in ((12, 2), (13, 1), (14, 1)):
            (feature,) = decode(client.get(url(*tile_of(*middle, z))).content)["stress"].features
            assert feature.properties.get("overview") == overview

    def test_the_street_zoom_reads_it_and_no_other(self) -> None:
        assert "AS dense" in stress_tiles.tile_sql(stress_tiles.STREETS)
        for level in (stress_tiles.FULL, stress_tiles.TRAILS, stress_tiles.TRAILS_NEAR):
            assert "dense" not in stress_tiles.tile_sql(level)

    def test_a_tile_reads_the_table_once(self, client, segment_schemas) -> None:
        """The city grid and the trails' names come from the rows already read."""
        live, _ = segment_schemas
        insert_streets(live, 1)
        _, optional, _ = stress_tiles.live_state()
        for level in stress_tiles.LEVELS:
            assert stress_tiles.tile_sql(level, optional).count(f"FROM {live}.segment") == 1


@db
class TestRoadLink:
    """A slip road (`road_link`; the owner, 2026-10-23: "the various onramps and offramps
    aren't needed at this level") carries `link`, which the map waits on until z14."""

    @pytest.mark.parametrize("z", [12, 14])
    @pytest.mark.parametrize("link", [False, True])
    def test_a_ramp_carries_link(self, client, segment_schemas, z, link) -> None:
        live, _ = segment_schemas
        lon, lat = CENTRE[0] - 0.001, CENTRE[1]
        with connection.cursor() as cursor:
            cursor.execute(
                f"INSERT INTO {live}.segment (osm_way_id, ordinal, geometry, stress_tier, "
                "stress_rule, road_link) VALUES "
                "(9, 0, ST_MakeLine(ST_MakePoint(%s, %s), ST_MakePoint(%s, %s)), 4, 'x', %s)",
                [lon, lat, lon + 0.002, lat, link],
            )
        layers = decode(client.get(url(*tile_of(*CENTRE, z))).content)
        assert [f.properties.get("link") for f in layers["stress"].features] == [link or None]


@db
class TestPopularCorridors:
    """The popular bike corridors (the owner, 2026-10-21: "make those streets show more
    pronounced than other roads"; `bike_popular`): every tile carries the class as `popular`,
    and z10-11 keep the most popular beside the long trails, with the long calm roads ("Where
    it's out further, we can mostly focus on the longer low-stress routes too.")."""

    @staticmethod
    def put(schema, *, popular=0, tier=3, run_mi=None) -> None:
        lon, lat = CENTRE[0] - 0.001, CENTRE[1]
        with connection.cursor() as cursor:
            cursor.execute(
                f"INSERT INTO {schema}.segment (osm_way_id, ordinal, geometry, stress_tier, "
                "stress_rule, facility, bike_popular) VALUES "
                "(9, 0, ST_MakeLine(ST_MakePoint(%s, %s), ST_MakePoint(%s, %s)), %s, 'x', "
                "'lane', %s)",
                [lon, lat, lon + 0.002, lat, tier, popular],
            )
            if run_mi is not None:
                cursor.execute(
                    f"UPDATE {schema}.segment SET calm_run_m = %s", [round(run_mi * MILE)]
                )

    @staticmethod
    def popular(client, z) -> list:
        layers = decode(client.get(url(*tile_of(*CENTRE, z))).content)
        return [f.properties.get("popular") for f in layers["stress"].features] if layers else []

    @pytest.mark.parametrize("z", [12, 14])
    @pytest.mark.parametrize("popular", [0, 1, 2, 3])
    def test_every_street_carries_its_class(self, client, segment_schemas, z, popular) -> None:
        live, _ = segment_schemas
        self.put(live, popular=popular)
        assert self.popular(client, z) == [popular or None]

    @pytest.mark.parametrize(
        ("z", "popular", "kept"),
        [(10, 3, True), (10, 2, False), (11, 2, True), (11, 1, False), (11, 0, False)],
    )
    def test_zoomed_out_keeps_the_most_popular(
        self, client, segment_schemas, z, popular, kept
    ) -> None:
        live, _ = segment_schemas
        self.put(live, popular=popular)
        assert self.popular(client, z) == ([popular] if kept else [])

    @pytest.mark.parametrize(
        ("z", "tier", "run_mi", "kept"),
        [
            (11, 1, 2.5, True),
            (11, 2, 2.5, True),
            (11, 1, 2.4, False),
            (11, 3, 9.0, False),  # a busy road is no calm road, however long
            (10, 2, 5.0, True),
            (10, 2, 4.9, False),
        ],
    )
    def test_zoomed_out_keeps_the_long_calm_roads(
        self, client, segment_schemas, z, tier, run_mi, kept
    ) -> None:
        live, _ = segment_schemas
        with connection.cursor() as cursor:
            cursor.execute(f"ALTER TABLE {live}.segment ADD COLUMN calm_run_m integer")
        self.put(live, tier=tier, run_mi=run_mi)
        assert lines_in(client.get(url(*tile_of(*CENTRE, z))).content) == (1 if kept else 0)

    def test_a_table_without_the_column_draws_as_before(self, client, segment_schemas) -> None:
        live, _ = segment_schemas
        self.put(live, popular=3)
        with connection.cursor() as cursor:
            cursor.execute(f"ALTER TABLE {live}.segment DROP COLUMN bike_popular")
        assert self.popular(client, 10) == []
        assert self.popular(client, 14) == [None]
        assert "p" not in client.get(url(*tile_of(*CENTRE, 14)))["ETag"].split("+")[1]

    def test_the_etag_names_the_column(self, client, segment_schemas) -> None:
        live, _ = segment_schemas
        self.put(live, popular=1)
        etag = client.get(url(*tile_of(*CENTRE, 14)))["ETag"]
        assert "+pcfaqrMmwoxivsRuzhybjtlg-v21" in etag, etag
        assert len(etag) < 64

    @pytest.mark.parametrize("calm", [False, True])
    def test_the_zoomed_out_query_can_read_the_partial_indexes(self, segment_schemas, calm):
        """As the long trails' query can (`test_the_overview_index_still_serves_the_long_trails
        _query`): every term of the z10 query is one a partial index holds, so the planner can
        reach the rows through them rather than the whole geometry index."""
        from pipeline import schema

        live, _ = segment_schemas
        with connection.cursor() as cursor:
            # The table as the rebuild builds it: the fixture drops `calm_run_m`, and the
            # zoomed-out index on it with it.
            cursor.execute(f"ALTER TABLE {live}.segment ADD COLUMN calm_run_m integer")
            cursor.execute(
                f"CREATE INDEX segment_zoomed_out_geom_idx ON {live}.segment USING gist "
                f"(geometry) WHERE {schema.ZOOMED_OUT_INDEX_PREDICATE}"
            )
            # A grid of streets over the tile: one in seven busy, a few paths, a few popular
            # corridors and long calm roads.
            cursor.execute(
                f"INSERT INTO {live}.segment (osm_way_id, ordinal, geometry, stress_tier, "
                "stress_rule, facility, is_trail_class, bike_popular, calm_run_m) "
                "SELECT g, 0, ST_MakeLine(ST_MakePoint(%s + (g %% 300) * 0.0004, "
                "%s + (g / 300) * 0.0004), ST_MakePoint(%s + (g %% 300) * 0.0004 + 0.0003, "
                "%s + (g / 300) * 0.0004)), CASE WHEN g %% 7 = 0 THEN 3 ELSE 1 + g %% 2 END, "
                "'x', CASE WHEN g %% 97 = 0 THEN 'path' ELSE 'none' END, g %% 97 = 0, "
                "CASE WHEN g %% 89 = 0 THEN 3 ELSE 0 END, "
                "CASE WHEN g %% 83 = 0 THEN 9000 ELSE 100 END "
                "FROM generate_series(1, 60000) AS g",
                [CENTRE[0] - 0.06, CENTRE[1] - 0.04] * 2,
            )
            cursor.execute(f"ANALYZE {live}.segment")
        optional = {"facility", "car_free_when", "bike_popular", *stress_tiles.LONG_TRAIL_COLUMNS}
        plan = trails_plan(frozenset(optional | ({"calm_run_m"} if calm else set())))
        assert "segment_zoomed_out_geom_idx" in plan, plan
        assert "segment_overview_geom_idx" in plan, plan
        assert "segment_geom_idx" not in plan, plan

    def test_an_older_table_keeps_its_zoomed_out_tiles(self) -> None:
        """A live table from before `bike_popular` has `calm_run_m` but not the index the
        calm-road term reads through, so its z10-11 tiles stay the long trails."""
        assert stress_tiles.popular_and_calm(stress_tiles.TRAILS, frozenset({"calm_run_m"})) == []


@db
class TestCountryRoads:
    """The country roads (`stress_tiles.rural_roads`; Stephen, 2026-12-31: "In rural areas with
    sparse roads, the roads aren't shown until zoomed further in"): z11 keeps every road where few
    people live, fire roads included, and z10 the calm ones in a run of 2 miles."""

    FIRE_ROAD = {
        "stress_tier": 1, "is_unpaved": True, "road_urban": False,
        "setting_people": 8, "setting_jobs": 2, "setting_sq_mi": 1, "calm_run_m": 3300,
    }  # fmt: skip

    def zooms(self, client, schema, **changes) -> list[int]:
        """The zooms from 7 to 12 whose tile draws a way of the fire road's facts and `changes`."""
        facts = {**self.FIRE_ROAD, **changes}
        lon, lat = CENTRE[0] - 0.001, CENTRE[1]
        with connection.cursor() as cursor:
            cursor.execute(f"ALTER TABLE {schema}.segment ADD COLUMN IF NOT EXISTS calm_run_m int")
            cursor.execute(
                f"INSERT INTO {schema}.segment (osm_way_id, ordinal, geometry, stress_rule, "
                f"{', '.join(facts)}) VALUES (9, 0, ST_MakeLine(ST_MakePoint(%s, %s), "
                f"ST_MakePoint(%s, %s)), 'x', {', '.join(['%s'] * len(facts))})",
                [lon, lat, lon + 0.002, lat, *facts.values()],
            )
        return [z for z in range(7, 13) if lines_in(client.get(url(*tile_of(*CENTRE, z))).content)]

    @pytest.mark.parametrize(
        ("changes", "drawn"),
        [
            ({}, [10, 11, 12]),
            ({"stress_tier": 2, "is_unpaved": False}, [10, 11, 12]),
            ({"stress_tier": 3}, [11, 12]),
            ({"calm_run_m": 3218}, [11, 12]),  # 2 miles is 3,219 m
            ({"calm_run_m": None}, [11, 12]),
            ({"stress_tier": 5}, [11, 12]),
            # 500 people and jobs a square mile, and just under.
            ({"setting_people": 300, "setting_jobs": 200}, [12]),
            ({"setting_people": 300, "setting_jobs": 199}, [10, 11, 12]),
            ({"setting_people": None, "setting_jobs": None, "setting_sq_mi": None}, [10, 11, 12]),
            ({"road_urban": True}, [12]),
            ({"road_urban": None}, [12]),
            ({"is_trail_class": True}, [12]),
            ({"road_link": True}, [12]),
            ({"overview": 2}, [12]),
            ({"overview": 3}, [12]),
            # A scrap at z12 is one further out; one at z10 only joins up at z11.
            ({"stray_zoom": 12}, [12]),
            ({"stray_zoom": 10}, [11, 12]),
            ({"map_class": "hidden"}, []),
        ],
    )
    def test_the_zooms_it_is_drawn_at(self, client, segment_schemas, changes, drawn) -> None:
        live, _ = segment_schemas
        assert self.zooms(client, live, **changes) == drawn

    def test_one_with_car_free_times_is_drawn_at_every_time(self, client, segment_schemas) -> None:
        live, _ = segment_schemas
        assert 11 in self.zooms(client, live, car_free_when=["weekend"])
        layers = decode(client.get(url(*tile_of(*CENTRE, 11))).content)
        facts = layers["stress"].features[0].properties
        assert facts["car_free"] == "weekend" and "car_free_only" not in facts

    def test_a_table_without_the_setting_draws_as_before(self, client, segment_schemas) -> None:
        live, _ = segment_schemas
        self.zooms(client, live)
        with connection.cursor() as cursor:
            cursor.execute(f"ALTER TABLE {live}.segment DROP COLUMN setting_sq_mi")
        response = client.get(url(*tile_of(*CENTRE, 11)))
        assert lines_in(response.content) == 0
        assert "R" not in response["ETag"]


@db
class TestMainWays:
    """The main ways of the trail network (`main_zoom`, `pipeline.bike_network.mark_main`; the
    owner, 2026-12-27: "this keeps looking like a jumbled mess"): the zoomed-out tiles hold a
    connector only where it is main there, and every tile says which ways are main at its zoom."""

    @staticmethod
    def put(schema, *, overview=4, main_zoom=0, popular=0) -> None:
        lon, lat = CENTRE[0] - 0.001, CENTRE[1]
        with connection.cursor() as cursor:
            cursor.execute(
                f"INSERT INTO {schema}.segment (osm_way_id, ordinal, geometry, stress_tier, "
                "stress_rule, facility, is_trail_class, overview, main_zoom, bike_popular) VALUES "
                "(9, 0, ST_MakeLine(ST_MakePoint(%s, %s), ST_MakePoint(%s, %s)), 1, 'x', 'none', "
                "false, %s, %s, %s)",
                [lon, lat, lon + 0.002, lat, overview, main_zoom, popular],
            )

    @staticmethod
    def main(client, z) -> list:
        layers = decode(client.get(url(*tile_of(*CENTRE, z))).content)
        return [f.properties.get("main") for f in layers["stress"].features] if layers else []

    @pytest.mark.parametrize(
        ("main_zoom", "drawn"),
        [
            (11, {7: [True], 10: [True], 11: [True], 12: [True], 13: [True], 14: [True]}),
            (12, {7: [], 10: [], 11: [], 12: [True], 13: [True], 14: [True]}),
            (13, {7: [], 10: [], 11: [], 12: [None], 13: [True], 14: [True]}),
            (0, {7: [], 10: [], 11: [], 12: [None], 13: [None], 14: [None]}),
        ],
    )
    def test_a_connector_by_the_zoom_it_is_main_from(
        self, client, segment_schemas, main_zoom, drawn
    ) -> None:
        live, _ = segment_schemas
        self.put(live, main_zoom=main_zoom)
        assert {z: self.main(client, z) for z in drawn} == drawn

    def test_a_popular_way_stays_zoomed_out_whatever_its_mark(
        self, client, segment_schemas
    ) -> None:
        live, _ = segment_schemas
        self.put(live, main_zoom=0, popular=3)
        assert self.main(client, 11) == [None]

    def test_a_table_without_the_column_draws_as_before(self, client, segment_schemas) -> None:
        live, _ = segment_schemas
        self.put(live)
        with connection.cursor() as cursor:
            cursor.execute(f"ALTER TABLE {live}.segment DROP COLUMN main_zoom")
        assert {z: self.main(client, z) for z in (7, 11, 12, 14)} == {
            7: [None], 11: [None], 12: [None], 14: [None],
        }  # fmt: skip
        tag = client.get(url(*tile_of(*CENTRE, 14)))["ETag"]
        assert "M" not in tag
        optional = frozenset(stress_tiles.ETAG_LETTERS) - {"main_zoom"}
        for level in stress_tiles.LEVELS:
            assert "main_zoom" not in stress_tiles.tile_sql(level, optional)
