"""A map of more than one area (`routemaker.coverage`): the owner, 2026-11-23, a
Southwest Florida map beside DC to Baltimore. Each area is its own box; a point in
either is covered, the land between them is not, and no route spans the two."""

from __future__ import annotations

import json
import math

import pytest
from django.conf import settings
from pydantic import ValidationError

from core.api import RouteIn
from pipeline import run, source, states
from routemaker import coverage
from routemaker.state_law import FL_URBAN_DEFAULT_MPH
from routemaker.stress import statutory_default_mph

HOME = tuple(settings.COVERAGE_BBOX)
FLORIDA = tuple(settings.SOUTHWEST_FLORIDA_BBOX)
BOTH = {"dc-baltimore": HOME, "southwest-florida": FLORIDA}

WHITE_HOUSE = (-77.0365, 38.8977)
BONITA_SPRINGS = (-81.7787, 26.3398)
NAPLES = (-81.7948, 26.1420)
BETWEEN = (-81.6557, 30.3322)  # Jacksonville: inside the rectangle around both, in neither


@pytest.fixture
def two_areas(settings):
    settings.COVERAGE_AREAS = BOTH
    return settings


def test_the_default_map_is_the_home_area_alone() -> None:
    assert settings.COVERAGE_AREAS == {"dc-baltimore": HOME}
    assert coverage.boxes() == [HOME]


def test_the_areas_are_named_in_words(two_areas) -> None:
    assert coverage.area_names() == ["Washington, DC to Baltimore", "Southwest Florida"]
    two_areas.COVERAGE_AREAS = {"dc-baltimore": HOME}
    assert coverage.area_names() == ["Washington, DC to Baltimore"]


def test_the_open_data_readme_says_both_areas_when_both_are_served(two_areas) -> None:
    from routemaker import open_data, open_data_files

    text = open_data_files.readme("2026-12-01", {"roads": (open_data.ROAD_FIELDS, 3)})
    assert "areas: Washington, DC to Baltimore and Southwest Florida," in text


def test_southwest_florida_reaches_sarasota_and_shark_valley() -> None:
    for lon, lat in (
        BONITA_SPRINGS,
        NAPLES,
        (-81.8723, 26.6406),  # Fort Myers
        (-81.9495, 26.5629),  # Cape Coral
        (-82.0906, 26.9762),  # Port Charlotte
        (-81.4171, 26.4187),  # Immokalee
        (-81.7184, 25.9412),  # Marco Island
        (-82.5307, 27.3364),  # Sarasota
        (-82.5484, 27.2667),  # Siesta Key
        (-81.3851, 25.8573),  # Everglades City
        (-81.0828, 25.8960),  # Big Cypress, Oasis Visitor Center
        (-80.7670, 25.7578),  # Shark Valley visitor center
        (-80.7660, 25.6890),  # Shark Valley observation tower
    ):
        assert coverage.in_box(FLORIDA, lon, lat), (lon, lat)


def test_a_point_is_covered_in_either_area_and_not_between(two_areas) -> None:
    assert coverage.area_of(*WHITE_HOUSE) == "dc-baltimore"
    assert coverage.area_of(*BONITA_SPRINGS) == "southwest-florida"
    assert coverage.area_of(*BETWEEN) is None
    assert coverage.in_box(coverage.envelope(), *BETWEEN)


def test_one_area_refuses_points_in_two(two_areas) -> None:
    assert coverage.one_area([BONITA_SPRINGS, NAPLES]) == "southwest-florida"
    assert coverage.one_area([WHITE_HOUSE, BONITA_SPRINGS]) is None
    assert coverage.one_area([BETWEEN]) is None


def test_a_route_in_florida_is_taken_and_one_to_dc_refused(two_areas) -> None:
    RouteIn(points=[list(BONITA_SPRINGS), list(NAPLES)], preset="default")
    with pytest.raises(ValidationError):
        RouteIn(points=[list(BETWEEN), list(BETWEEN)], preset="default")
    with pytest.raises(ValidationError):
        RouteIn(points=[list(WHITE_HOUSE), list(BONITA_SPRINGS)], preset="default")


def test_a_florida_route_is_refused_while_the_map_has_only_home() -> None:
    with pytest.raises(ValidationError):
        RouteIn(points=[list(BONITA_SPRINGS), list(NAPLES)], preset="default")


@pytest.mark.django_db
def test_coverage_serves_one_polygon_per_area(client, two_areas) -> None:
    body = client.get("/api/coverage").json()
    assert body["geometry"]["type"] == "MultiPolygon"
    rings = [polygon[0] for polygon in body["geometry"]["coordinates"]]
    assert [(r[0][0], r[0][1], r[2][0], r[2][1]) for r in rings] == [HOME, FLORIDA]


def test_the_polygon_file_holds_each_area() -> None:
    feature = json.loads(coverage.polygon_geojson([HOME, FLORIDA]))
    assert feature["geometry"]["type"] == "MultiPolygon"
    assert len(feature["geometry"]["coordinates"]) == 2


def test_the_clip_takes_a_polygon_file_for_two_areas(tmp_path) -> None:
    class Context:
        coverage_polygon = None
        coverage_bbox = HOME
        coverage_areas = (HOME,)

    assert run.clip_region(Context, tmp_path) == HOME
    Context.coverage_areas = (HOME, FLORIDA)
    path = run.clip_region(Context, tmp_path)
    assert path == tmp_path / run.AREAS_POLYGON_NAME
    assert json.loads(path.read_text())["geometry"]["type"] == "MultiPolygon"
    assert source.clip_command(tmp_path / "m.pbf", tmp_path / "c.pbf", path)[-5:-3] == [
        "--polygon",
        str(path),
    ]


def test_florida_is_downloaded_only_with_its_area() -> None:
    assert not any("florida" in url for url in source.geofabrik_extracts())
    both = source.geofabrik_extracts(("dc-baltimore", "southwest-florida"))
    assert both[:4] == source.GEOFABRIK_EXTRACTS
    assert both[4].endswith("/us/florida/florida-latest.osm.pbf")


def test_florida_is_a_required_state_with_its_area() -> None:
    assert "FL" not in states.required_states()
    assert states.required_states(("dc-baltimore", "southwest-florida"))[-1] == "FL"


class TestFloridaLaw:
    """Fla. Stat. 316.183(2): 30 mph in a business or residence district, 55 elsewhere."""

    def test_the_statutory_defaults(self) -> None:
        assert statutory_default_mph({}, "FL", urban=True, divided=False) == 30.0
        assert statutory_default_mph({}, "FL", urban=True, divided=True) == 30.0
        assert statutory_default_mph({}, "FL", urban=False, divided=False) == 55.0

    def test_urban_minor_roads_read_at_30(self) -> None:
        for highway in ("residential", "unclassified", "tertiary"):
            assert FL_URBAN_DEFAULT_MPH[highway] == 30.0


def test_a_hop_in_another_area_is_left_out(two_areas) -> None:
    body = RouteIn(
        points=[list(WHITE_HOUSE), [-77.03, 38.90]],
        preset="default",
        novice_hop=[list(BONITA_SPRINGS), list(NAPLES)],
    )
    assert body.novice_hop is None


def test_a_track_between_two_areas_is_refused(two_areas) -> None:
    from core import map_match

    with pytest.raises(map_match.TrackProblem):
        map_match.checked_points([list(WHITE_HOUSE), list(BONITA_SPRINGS)])


def test_a_florida_tile_is_clipped_to_floridas_box(two_areas) -> None:
    from core import stress_tiles
    from core.tile_cache import tile_index

    x, y = tile_index(*BONITA_SPRINGS, 10)
    assert not stress_tiles.outside_coverage(10, x, y)
    bounds = stress_tiles.tile_bounds(10, x, y)
    assert coverage.box_meeting(*bounds) == FLORIDA
    x, y = tile_index(*BETWEEN, 10)
    assert stress_tiles.outside_coverage(10, x, y)


def test_place_search_is_fenced_to_the_area_of_its_bias_point(two_areas) -> None:
    from core import geocode

    assert geocode._bbox_param(BONITA_SPRINGS) == ",".join(map(str, FLORIDA))
    assert geocode._bbox_param(WHITE_HOUSE) == ",".join(map(str, HOME))
    assert geocode._bbox_param(None) == ",".join(map(str, coverage.envelope()))


def test_elevation_is_fetched_for_each_area() -> None:
    from pipeline import elevation

    class Context:
        coverage_bbox = HOME
        other_areas = (FLORIDA,)
        coverage_areas = property(lambda self: (self.coverage_bbox, *self.other_areas))

    stems = {t.stem for box in Context().coverage_areas for t in elevation.tiles_covering(*box)}
    assert "N26W082" in stems and "N38W077" in stems


def test_every_copy_of_the_florida_box_matches_the_setting() -> None:
    import importlib.util
    import sys
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]

    def load(path: str):
        name = f"florida_box_copy_{Path(path).stem}"
        spec = importlib.util.spec_from_file_location(name, root / path)
        module = importlib.util.module_from_spec(spec)
        sys.modules[name] = module
        try:
            spec.loader.exec_module(module)
        finally:
            sys.modules.pop(name, None)
        return module

    for path in ("scripts/install_reference_data.py", "scripts/build_bike_parking.py"):
        assert tuple(load(path).SOUTHWEST_FLORIDA_BBOX) == FLORIDA, path
    assert tuple(load("mcp/routemaker_mcp.py").COVERAGE_AREAS[1]) == FLORIDA


def test_miami_and_tampa_are_outside_florida(two_areas) -> None:
    assert coverage.area_of(-80.1918, 25.7617) is None  # Miami
    assert coverage.area_of(-82.4572, 27.9506) is None  # Tampa


class TestFloridaGeometry:
    """Review 2026-12-02, R6: flat distances are taken at each area's own latitude. One fixed
    38.9 N read east-west distances 13% short at 26.3 N."""

    @staticmethod
    def north_south(lon: float) -> list[tuple[float, float]]:
        return [(lon, 26.300), (lon, 26.302)]

    @staticmethod
    def east_of(lon: float, metres: float) -> float:
        import math

        return lon + math.degrees(metres / (6_371_008.8 * math.cos(math.radians(26.3))))

    def test_a_sidewalk_34_m_from_the_road_is_not_beside_it(self, two_areas) -> None:
        from routemaker import sidewalks

        road = [(1, self.north_south(-81.80))]
        far = [(2, self.north_south(self.east_of(-81.80, 34.0)))]
        near = [(3, self.north_south(self.east_of(-81.80, 20.0)))]
        assert sidewalks.beside(far, road) == set(), "34 m is past the 30 m test"
        assert sidewalks.beside(near, road) == {3}

    def test_the_projection_is_true_in_each_area(self, two_areas) -> None:
        import math

        from routemaker.geo import area_projection, haversine_lonlat

        xy = area_projection()
        for lat in (26.3, 39.0):
            a, b = xy(-80.0, lat), xy(-79.99, lat)
            true = haversine_lonlat((-80.0, lat), (-79.99, lat))
            assert math.dist(a, b) == pytest.approx(true, rel=0.01)


# Virginia, a joined area (Stephen, 2026-12-08: "restart the work on the rest of virginia"):
# more of the home map beyond the home box, off until named, whose roads join the home area's.
VIRGINIA_FILE = settings.JOINED_AREAS_DIR / "virginia.json"
RICHMOND = (-77.4360, 37.5407)
PETERSBURG = (-77.4019, 37.2279)
WILLIAMSBURG = (-76.7075, 37.2707)
CHARLOTTESVILLE = (-78.4767, 38.0293)
WINCHESTER = (-78.1633, 39.1857)
LURAY = (-78.4597, 38.6654)
# West to Maryland's western tip north of 38.2 (the owner, 2026-12-17).
HARRISONBURG = (-78.8689, 38.4496)
PASS_1 = (RICHMOND, PETERSBURG, WILLIAMSBURG, CHARLOTTESVILLE, WINCHESTER, LURAY, HARRISONBURG)
# Pass 2, not yet (the owner, 2026-12-08: "not the whole state just yet").
NORFOLK = (-76.2859, 36.8508)
STAUNTON = (-79.0717, 38.1496)  # south of 38.2 and west of -78.76


@pytest.fixture
def with_virginia(settings):
    settings.COVERAGE_JOINED = {"virginia": settings_module_joined("virginia")}
    return settings


def settings_module_joined(name: str) -> dict:
    from config import settings as config_settings

    return config_settings._joined_area(name)


def test_virginia_is_off_until_named() -> None:
    assert settings.COVERAGE_JOINED == {}
    assert coverage.area_of(*RICHMOND) is None
    with pytest.raises(ValidationError):
        RouteIn(points=[list(WHITE_HOUSE), list(RICHMOND)], preset="default")


def test_virginia_pass_1_reaches_richmond_williamsburg_and_charlottesville(with_virginia) -> None:
    for place in PASS_1:
        assert coverage.area_of(*place) == coverage.HOME, place
    for place in (NORFOLK, STAUNTON):
        assert coverage.area_of(*place) is None, place


def test_a_route_from_dc_to_richmond_is_one_area(with_virginia) -> None:
    assert coverage.one_area([WHITE_HOUSE, RICHMOND, WILLIAMSBURG]) == coverage.HOME
    RouteIn(points=[list(WHITE_HOUSE), list(RICHMOND)], preset="default")


def test_virginia_is_named_after_the_home_area(with_virginia) -> None:
    assert coverage.area_names() == ["Washington, DC to Baltimore", "Virginia"]


def test_the_home_area_is_one_rectangle_with_virginia_pass_1(with_virginia) -> None:
    assert coverage.areas()[coverage.HOME] == (-79.49, 37.1, -76.02, 39.72)


def test_the_map_is_drawn_to_virginias_outline(with_virginia) -> None:
    from shapely.geometry import Polygon, box, shape
    from shapely.ops import unary_union

    outline = shape(coverage.outline_geometry(with_virginia.COVERAGE_JOINED["virginia"]["outline"]))
    drawn = unary_union([Polygon(ring) for ring in coverage.area_rings()])
    assert drawn.symmetric_difference(unary_union([box(*HOME), outline])).area < 1e-9
    assert sum(Polygon(r).contains(box(*HOME).centroid) for r in coverage.area_rings()) == 1


def beyond():
    from shapely.geometry import MultiLineString, MultiPolygon

    found = coverage.land_beyond()
    land = MultiPolygon([(part[0], part[1:]) for part in found["land"]])
    return land, MultiLineString(found["edge"])


def test_the_land_outside_is_greyed_out_and_open_water_is_not(with_virginia) -> None:
    from shapely.geometry import Point

    land, edge = beyond()
    greyed = {
        "Harrisburg": (-76.88, 40.27),
        "Raleigh": (-78.64, 35.78),
        "Pittsburgh": (-79.99, 40.44),
    }
    for name, at in greyed.items():
        assert land.contains(Point(at)), name
    clear = {
        "the Atlantic": (-74.5, 37.5),
        "the lower bay": (-76.05, 37.4),
        "Delaware Bay": (-75.2, 39.05),
        "Richmond, on the map": (-77.43, 37.54),
        "the White House, on the map": WHITE_HOUSE,
    }
    for name, at in clear.items():
        assert not land.intersects(Point(at)), name
    # The home box's east side crosses land north of the bay; its south-east corner is in the bay.
    assert edge.distance(Point(-76.02, 39.68)) < 0.001
    assert edge.distance(Point(-76.02, 38.21)) > 0.02


def test_florida_has_its_own_land_and_sea(two_areas) -> None:
    from shapely.geometry import Point

    land, _ = beyond()
    for at in (BETWEEN, (-80.3, 25.8)):  # Jacksonville and Miami
        assert land.contains(Point(at))
    for at in (NAPLES, WHITE_HOUSE, (-83.5, 26.5), (-79.5, 26.5)):  # and the Gulf and the Atlantic
        assert not land.intersects(Point(at))


def test_the_land_is_drawn_for_every_known_area() -> None:
    """Else `python3 scripts/areas/build_land.py` and commit what it writes."""
    from config import settings as config_settings

    boxes = [HOME, FLORIDA]
    for name in config_settings.KNOWN_JOINED_AREAS:
        boxes += [tuple(b) for b in settings_module_joined(name)["boxes"]]
    west, south, east, north = coverage.envelope(boxes)
    pad = coverage.LAND_FAR
    w, s, e, n = json.loads(coverage.LAND.read_text())["properties"]["box"]
    assert w <= west - pad and s <= south - pad and e >= east + pad and n >= north + pad


@pytest.mark.django_db
def test_coverage_serves_the_land_beyond(client) -> None:
    beyond = client.get("/api/coverage").json()["properties"]["beyond"]
    assert beyond["land"] and beyond["edge"]


def test_a_tile_across_two_virginia_boxes_is_not_cut_at_their_seam(with_virginia) -> None:
    assert coverage.box_meeting(-78.5, 38.1, -78.4, 38.3) == coverage.areas()[coverage.HOME]


def test_the_clip_takes_virginias_outline_not_its_boxes(tmp_path, with_virginia) -> None:
    from shapely.geometry import Point, shape

    context = run.RebuildContext.__new__(run.RebuildContext)
    context.coverage_polygon = None
    context.coverage_bbox = HOME
    context.other_areas = ()
    context.joined_areas = coverage.joined()["virginia"]
    context.joined_outlines = (settings.COVERAGE_JOINED["virginia"]["outline"],)
    path = run.clip_region(context, tmp_path)
    clip = shape(json.loads(path.read_text())["geometry"])
    assert clip.contains(Point(*RICHMOND)) and clip.contains(Point(*WHITE_HOUSE))
    assert not clip.contains(Point(-78.5, 39.35))  # Capon Bridge, West Virginia, in a Virginia box
    assert not clip.contains(Point(-76.35, 38.05))  # Point Lookout, Maryland, in a Virginia box


def test_every_virginia_box_is_needed_and_every_corner_is_covered() -> None:
    from shapely.geometry import Point, box, shape

    found = json.loads(VIRGINIA_FILE.read_text())
    outline = shape(
        json.loads((settings.JOINED_AREAS_DIR / found["outline"]).read_text())["geometry"]
    )
    boxes = [box(*b) for b in found["boxes"]]
    assert all(b.intersects(outline) for b in boxes)
    assert all(not box(*HOME).contains(b) for b in boxes)
    for place in PASS_1:
        assert outline.contains(Point(*place)), place
    assert not outline.intersects(box(*HOME).buffer(-1e-9))  # no overlap: the clip is even-odd


def test_virginia_adds_no_download() -> None:
    assert source.geofabrik_extracts(("dc-baltimore", "virginia")) == source.GEOFABRIK_EXTRACTS


def test_virginia_has_its_pack(with_virginia) -> None:
    from core import offline_packs

    found = {r.id: r for r in offline_packs.regions()}
    assert list(found) == ["dc-nova", "baltimore-somd", "frederick-cumberland", "va-central-valley"]
    assert found["va-central-valley"].name == "Central Virginia and Shenandoah Valley"
    # Western Maryland is not served: the northwest exurbs are their pack alone, so named.
    assert len(found["frederick-cumberland"].parts) == 1
    assert found["frederick-cumberland"].name == "Northwest exurbs"


def test_the_connector_box_for_virginia_is_the_rectangle_around_its_boxes() -> None:
    import importlib.util
    import sys
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    spec = importlib.util.spec_from_file_location(
        "mcp_virginia_copy", root / "mcp/routemaker_mcp.py"
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules["mcp_virginia_copy"] = module
    try:
        spec.loader.exec_module(module)
    finally:
        sys.modules.pop("mcp_virginia_copy", None)
    found = json.loads(VIRGINIA_FILE.read_text())
    assert tuple(module.VIRGINIA_ENVELOPE) == coverage.envelope([tuple(b) for b in found["boxes"]])


def test_the_scripts_read_virginias_boxes_when_named(monkeypatch) -> None:
    import importlib.util
    import sys
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    for path in (
        "scripts/install_reference_data.py",
        "scripts/build_water_restrooms.py",
    ):
        name = f"virginia_copy_{Path(path).stem}"
        spec = importlib.util.spec_from_file_location(name, root / path)
        module = importlib.util.module_from_spec(spec)
        sys.modules[name] = module
        try:
            spec.loader.exec_module(module)
        finally:
            sys.modules.pop(name, None)
        monkeypatch.setenv("RM_COVERAGE_AREAS", "dc-baltimore")
        assert len(module.coverage_boxes()) == 1, path
        monkeypatch.setenv("RM_COVERAGE_AREAS", "dc-baltimore,virginia")
        assert len(module.coverage_boxes()) == 1 + len(
            json.loads(VIRGINIA_FILE.read_text())["boxes"]
        )


def test_the_virginia_outline_is_a_valid_geometry_of_outer_rings_only() -> None:
    from shapely.geometry import shape

    found = json.loads(VIRGINIA_FILE.read_text())
    outline = shape(
        json.loads((settings.JOINED_AREAS_DIR / found["outline"]).read_text())["geometry"]
    )
    assert outline.is_valid
    assert all(not list(p.interiors) for p in getattr(outline, "geoms", [outline]))


def test_the_flat_projection_does_not_jump_where_virginia_meets_the_home_box(with_virginia) -> None:
    from routemaker import geo

    xy = geo.area_projection()
    (x1, y1), (x2, y2) = xy(-77.46, 38.201), xy(-77.46, 38.199)
    assert abs(x1 - x2) < 1
    assert 200 < math.hypot(x1 - x2, y1 - y2) < 245
