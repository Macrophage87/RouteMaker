"""Western Maryland and greater Pittsburgh, a joined area (Stephen, 2026-12-10: "After Virginia,
I'd like to do another section for Western Maryland and up to the greater Pittsburgh area"; his
card pick "Metro plus GAP corridor"): more of the home map, off until named, whose roads join the
home area's along the Mason-Dixon line west of Hancock."""

from __future__ import annotations

import json

import pytest
from django.conf import settings
from pydantic import ValidationError

from core.api import RouteIn
from pipeline import run, source, states
from routemaker import coverage
from routemaker.state_law import PA_URBAN_DEFAULT_MPH, STATE_LAW, boundary_rank
from routemaker.stress import statutory_default_mph

NAME = "western-md-pittsburgh"
AREA_FILE = settings.JOINED_AREAS_DIR / f"{NAME}.json"
HOME = tuple(settings.COVERAGE_BBOX)
WHITE_HOUSE = (-77.0365, 38.8977)

PITTSBURGH = (-79.9959, 40.4406)
CUMBERLAND = (-78.7625, 39.6529)
FROSTBURG = (-78.9281, 39.6581)
OAKLAND_MD = (-79.4064, 39.4079)
HANCOCK_MD = (-78.1797, 39.6990)
OHIOPYLE = (-79.4948, 39.8687)
MEYERSDALE = (-79.0247, 39.8137)
MORGANTOWN = (-79.9559, 39.6295)
BUTLER = (-79.8953, 40.8612)
# West Virginia between Maryland's western tip and the home box, south to 38.2 (the owner,
# 2026-12-17: "go to the western tip of Maryland and all the way down to the current box").
BERKELEY_SPRINGS = (-78.2275, 39.6265)
ROMNEY = (-78.7564, 39.3418)
KEYSER = (-78.9761, 39.4407)
MOOREFIELD = (-78.9692, 39.0626)
SENECA_ROCKS = (-79.3700, 38.8346)
INSIDE = (PITTSBURGH, CUMBERLAND, FROSTBURG, OAKLAND_MD, HANCOCK_MD, OHIOPYLE, MEYERSDALE,
          MORGANTOWN, BUTLER, BERKELEY_SPRINGS, ROMNEY, KEYSER, MOOREFIELD,
          SENECA_ROCKS)  # fmt: skip
# Left out by the pick: Johnstown and Bedford PA. In a box but outside the outline: Kingwood WV
# (Preston County, beside Garrett's tip), and Harrisonburg VA, which is Virginia's.
JOHNSTOWN = (-78.9220, 40.3267)
BEDFORD = (-78.5039, 40.0187)
KINGWOOD = (-79.6834, 39.4718)
HARRISONBURG = (-78.8689, 38.4496)
# West of Maryland's tip: Parsons WV (Tucker County) stays out.
PARSONS = (-79.6812, 39.0965)


def joined(*names: str) -> dict:
    from config import settings as config_settings

    return {n: config_settings._joined_area(n) for n in names}


@pytest.fixture
def with_area(settings):
    settings.COVERAGE_JOINED = joined(NAME)
    return settings


def outline_of(name: str):
    from shapely.geometry import shape

    found = json.loads((settings.JOINED_AREAS_DIR / f"{name}.json").read_text())
    return shape(json.loads((settings.JOINED_AREAS_DIR / found["outline"]).read_text())["geometry"])


def test_it_is_off_until_named() -> None:
    assert NAME not in settings.COVERAGE_JOINED
    assert coverage.area_of(*PITTSBURGH) is None
    with pytest.raises(ValidationError, match="outside the area"):
        RouteIn(points=[list(WHITE_HOUSE), list(CUMBERLAND)], preset="default")


def test_it_reaches_pittsburgh_cumberland_and_morgantown(with_area) -> None:
    for place in INSIDE:
        assert coverage.area_of(*place) == coverage.HOME, place
    assert coverage.area_of(-81.0, 40.4) is None  # Ohio, past the west edge


def test_a_route_from_dc_to_pittsburgh_is_one_area(with_area) -> None:
    assert coverage.one_area([WHITE_HOUSE, CUMBERLAND, PITTSBURGH]) == coverage.HOME
    # One request stays under the 200 km straight-line guard: DC to Cumberland, then on.
    RouteIn(points=[list(WHITE_HOUSE), list(CUMBERLAND)], preset="default")
    RouteIn(points=[list(CUMBERLAND), list(PITTSBURGH)], preset="default")


def test_it_is_named_after_the_home_area(with_area) -> None:
    assert coverage.area_names() == [
        "Washington, DC to Baltimore",
        "Western Maryland and Pittsburgh",
    ]


def test_a_point_in_both_areas_boxes_goes_by_the_outline(settings) -> None:
    # Virginia is listed first and its north box reaches western Maryland and West Virginia.
    settings.COVERAGE_JOINED = joined("virginia", NAME)
    for place in (FROSTBURG, OAKLAND_MD, BERKELEY_SPRINGS, ROMNEY):
        assert coverage.joined_area_of(*place) == NAME, place
    assert coverage.joined_area_of(-78.46, 38.66) == "virginia"  # Luray, in the Shenandoah
    assert coverage.joined_area_of(*HARRISONBURG) == "virginia"


def test_the_outline_test_needs_no_shapely(settings, monkeypatch) -> None:
    # The api image has GeoDjango's GEOS but not shapely (docker/requirements-api.txt).
    import sys

    for module in [m for m in sys.modules if m == "shapely" or m.startswith("shapely.")]:
        monkeypatch.delitem(sys.modules, module)
    monkeypatch.setitem(sys.modules, "shapely", None)
    settings.COVERAGE_JOINED = joined("virginia", NAME)
    assert coverage.joined_area_of(*ROMNEY) == NAME
    assert coverage.joined_area_of(*HARRISONBURG) == "virginia"


def test_in_both_boxes_and_neither_outline_the_first_listed_wins(settings, tmp_path) -> None:
    def square(name: str, west: float, east: float) -> str:
        ring = [[west, 39.0], [east, 39.0], [east, 39.2], [west, 39.2], [west, 39.0]]
        path = tmp_path / f"{name}.geojson"
        path.write_text(json.dumps({"type": "Polygon", "coordinates": [ring]}))
        return str(path)

    box = (-79.0, 39.0, -78.6, 39.2)  # beyond the home box, in both areas' boxes
    settings.COVERAGE_JOINED = {
        "first": {"boxes": [box], "outline": square("first", -79.0, -78.9)},
        "second": {"boxes": [box], "outline": square("second", -78.7, -78.6)},
    }
    assert coverage.joined_area_of(-78.95, 39.1) == "first"
    assert coverage.joined_area_of(-78.65, 39.1) == "second"
    assert coverage.joined_area_of(-78.8, 39.1) == "first"  # in neither outline


@pytest.mark.parametrize("names", [(NAME,), ("virginia", NAME)])
def test_the_home_area_is_one_ring(settings, names) -> None:
    from shapely.geometry import Polygon, box
    from shapely.ops import unary_union

    settings.COVERAGE_JOINED = joined(*names)
    rings = coverage.area_rings()
    assert len(rings) == 1
    union = unary_union([box(*b) for b in coverage.boxes()])
    assert list(union.interiors) == []
    assert Polygon(rings[0]).equals(union)


def test_the_clip_takes_the_outline_not_the_boxes(tmp_path, settings) -> None:
    from shapely.geometry import Point, shape

    settings.COVERAGE_JOINED = joined("virginia", NAME)
    context = run.RebuildContext.__new__(run.RebuildContext)
    context.coverage_polygon = None
    context.coverage_bbox = HOME
    context.other_areas = ()
    context.joined_areas = tuple(b for boxes in coverage.joined().values() for b in boxes)
    context.joined_outlines = tuple(a["outline"] for a in settings.COVERAGE_JOINED.values())
    clip = shape(json.loads(run.clip_region(context, tmp_path).read_text())["geometry"])
    # and Richmond and Harrisonburg, Virginia's
    for place in (*INSIDE, WHITE_HOUSE, (-77.4360, 37.5407), HARRISONBURG):
        assert clip.contains(Point(*place)), place
    for place in (JOHNSTOWN, BEDFORD, KINGWOOD, PARSONS):
        assert not clip.contains(Point(*place)), place


def test_every_box_is_needed_and_no_outline_overlaps_another() -> None:
    from shapely.geometry import Point, box

    found = json.loads(AREA_FILE.read_text())
    outline = outline_of(NAME)
    boxes = [box(*b) for b in found["boxes"]]
    assert all(b.intersection(outline).area > 0 for b in boxes)
    # Each box holds outline no other box (or the home box) does: none can be dropped.
    for i, b in enumerate(boxes):
        others = [box(*HOME), *(o for j, o in enumerate(boxes) if j != i)]
        rest = outline
        for o in others:
            rest = rest.difference(o)
        assert b.intersection(rest).area > 0, found["boxes"][i]
    assert all(not box(*HOME).contains(b) for b in boxes)
    for place in INSIDE:
        assert outline.contains(Point(*place)), place
    for place in (JOHNSTOWN, BEDFORD, KINGWOOD, HARRISONBURG, PARSONS):
        assert not outline.contains(Point(*place)), place
    # The clip is even-odd: no outline may overlap the home box or another joined area's.
    assert not outline.intersects(box(*HOME).buffer(-1e-9))
    assert outline.intersection(outline_of("virginia")).area == 0


def test_the_outline_is_a_valid_geometry_of_outer_rings_only() -> None:
    outline = outline_of(NAME)
    assert outline.is_valid
    assert all(not list(p.interiors) for p in getattr(outline, "geoms", [outline]))


def test_it_adds_pennsylvanias_download_only() -> None:
    extracts = source.geofabrik_extracts(("dc-baltimore", NAME))
    assert extracts[: len(source.GEOFABRIK_EXTRACTS)] == source.GEOFABRIK_EXTRACTS
    assert [e.rsplit("/", 1)[-1] for e in extracts[len(source.GEOFABRIK_EXTRACTS) :]] == [
        "pennsylvania-latest.osm.pbf"
    ]


def test_a_joined_areas_states_are_required(with_area) -> None:
    assert "PA" in states.required_states()
    assert "PA" not in states.required_states(("dc-baltimore",))


def test_its_ground_joins_the_frederick_pack_and_pittsburgh_is_its_own(with_area) -> None:
    from core import offline_packs

    found = {r.id: r for r in offline_packs.regions()}
    assert list(found) == ["dc-nova", "baltimore-somd", "frederick-cumberland", "pittsburgh"]
    assert found["frederick-cumberland"].name == "Frederick to Cumberland"
    assert len(found["frederick-cumberland"].parts) == 2


def test_its_packs_cover_its_places() -> None:
    from shapely.geometry import Point, Polygon
    from shapely.ops import unary_union

    from core import offline_packs

    packs = unary_union(
        [Polygon(p.outline) for r in offline_packs.REGIONS for p in r.parts if p.area == NAME]
    )
    for place in INSIDE:
        assert packs.contains(Point(*place)), place


def test_the_connector_box_is_the_rectangle_around_its_boxes() -> None:
    import importlib.util
    import sys
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    spec = importlib.util.spec_from_file_location("mcp_wmd_copy", root / "mcp/routemaker_mcp.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules["mcp_wmd_copy"] = module
    try:
        spec.loader.exec_module(module)
    finally:
        sys.modules.pop("mcp_wmd_copy", None)
    found = json.loads(AREA_FILE.read_text())
    assert tuple(module.WESTERN_MD_PITTSBURGH_ENVELOPE) == coverage.envelope(
        [tuple(b) for b in found["boxes"]]
    )
    assert tuple(module.WESTERN_MD_PITTSBURGH_ENVELOPE) in module.COVERAGE_AREAS


@pytest.mark.parametrize(
    "areas",
    [
        "dc-baltimore",
        "dc-baltimore,virginia",
        f"dc-baltimore,{NAME}",
        f"dc-baltimore,virginia,{NAME}",
    ],
)
def test_the_base_map_is_fetched_over_every_joined_areas_boxes(tmp_path, areas) -> None:
    import os
    import subprocess
    from pathlib import Path

    script = Path(__file__).resolve().parents[1] / "scripts/fetch_basemap.sh"
    env = {**os.environ, "DATA_ROOT": str(tmp_path), "RM_COVERAGE_AREAS": areas}
    out = subprocess.run(
        ["sh", str(script), "--print-stamps"], capture_output=True, text=True, env=env, check=True
    ).stdout
    bbox = next(w for w in out.split() if w.startswith("bbox=")).removeprefix("bbox=")
    expected = [",".join(f"{v:g}" for v in HOME)]
    for name in areas.split(",")[1:]:
        found = json.loads((settings.JOINED_AREAS_DIR / f"{name}.json").read_text())
        expected += [",".join(f"{v:g}" for v in b) for b in found["boxes"]]
    assert bbox.split(";") == expected


def test_the_scripts_read_its_boxes_when_named(monkeypatch) -> None:
    import importlib.util
    import sys
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    boxes = len(json.loads(AREA_FILE.read_text())["boxes"])
    for path in (
        "scripts/install_reference_data.py",
        "scripts/build_water_restrooms.py",
        "scripts/build_bike_parking.py",
    ):
        name = f"wmd_copy_{Path(path).stem}"
        spec = importlib.util.spec_from_file_location(name, root / path)
        module = importlib.util.module_from_spec(spec)
        sys.modules[name] = module
        try:
            spec.loader.exec_module(module)
        finally:
            sys.modules.pop(name, None)
        monkeypatch.setenv("RM_COVERAGE_AREAS", f"dc-baltimore,{NAME}")
        if hasattr(module, "coverage_boxes"):
            assert len(module.coverage_boxes()) == 1 + boxes, path
        else:  # build_bike_parking keeps a point by `inside`
            assert module.inside(*PITTSBURGH) and module.inside(*OAKLAND_MD), path
            monkeypatch.setenv("RM_COVERAGE_AREAS", "dc-baltimore")
            assert not module.inside(*PITTSBURGH), path


def test_the_photon_import_reads_every_joined_area_by_its_file() -> None:
    from pathlib import Path

    text = (Path(__file__).resolve().parents[1] / "scripts/import_photon.sh").read_text()
    assert "areas/virginia.json" not in text
    assert "src/config/areas/$area.json" in text


def test_the_flat_projection_stays_within_two_percent_at_its_edge(settings) -> None:
    """One reference latitude per area (`geo.area_projection`): with this area and Virginia on,
    the home area spans 37.1 to 41.18 N, so east-west distance drifts about 2 to 3 percent at
    its north and south edges (plans/western-md-pittsburgh, section 6). This holds the figure
    for this area alone, the first build's case."""
    import math

    from routemaker import geo
    from routemaker.geo import haversine_lonlat

    settings.COVERAGE_JOINED = joined(NAME)
    xy = geo.area_projection()
    for lon, lat in (PITTSBURGH, BUTLER, WHITE_HOUSE):
        a, b = xy(lon, lat), xy(lon + 0.01, lat)
        true = haversine_lonlat((lon, lat), (lon + 0.01, lat))
        assert math.dist(a, b) == pytest.approx(true, rel=0.02), (lon, lat)


class TestPennsylvaniaLaw:
    """75 Pa.C.S. 3362(a): 35 in an urban district, 25 in a residence district on a local road,
    55 elsewhere. The 35 and 25 bind only where posted (3362(b)); an unposted town street is read
    at the figures the law sets for posting, not the open country's 55."""

    def test_the_statutory_defaults(self) -> None:
        assert statutory_default_mph({}, "PA", urban=True, divided=False) == 35.0
        assert statutory_default_mph({}, "PA", urban=True, divided=True) == 35.0
        assert statutory_default_mph({}, "PA", urban=False, divided=False) == 55.0

    def test_town_streets_read_at_25_and_other_town_roads_at_35(self) -> None:
        assert PA_URBAN_DEFAULT_MPH["residential"] == 25.0
        assert PA_URBAN_DEFAULT_MPH["unclassified"] == 25.0
        for highway in ("tertiary", "secondary", "primary"):
            assert PA_URBAN_DEFAULT_MPH[highway] == 35.0, highway

    def test_an_unposted_town_local_street_reads_as_virginias_does(self) -> None:
        from routemaker.stress import classify

        for highway in ("residential", "unclassified"):
            road = {"highway": highway}
            pa = classify(road, urban=True, jurisdiction="PA")
            va = classify(road, urban=True, jurisdiction="VA")
            assert pa.default_speed_mph == 25.0, highway
            assert pa.tier == va.tier, highway

    def test_a_town_collector_reads_at_the_urban_districts_35(self) -> None:
        from routemaker.stress import classify

        assert (
            classify({"highway": "tertiary"}, urban=True, jurisdiction="PA").default_speed_mph
            == 35.0
        )

    def test_a_residential_zone_tag_reads_at_25(self) -> None:
        from routemaker.stress import zone_law_mph

        tags = {"highway": "residential", "maxspeed": "US-PA:residential"}
        assert zone_law_mph(tags, "PA") == 25.0
        assert zone_law_mph({"highway": "secondary", "maxspeed": "US-PA:urban"}, "PA") == 35.0
        assert zone_law_mph({"highway": "secondary", "maxspeed": "US-PA:rural"}, "PA") == 55.0

    def test_the_junction_model_prices_an_unposted_local_street_at_25(self) -> None:
        from routemaker.stress import junction_default_mph

        price = junction_default_mph({"highway": "residential"}, "PA", True, False, 30.0)
        assert price == 25.0
        numbered = {"highway": "unclassified", "ref": "SR 3005"}
        assert junction_default_mph(numbered, "PA", True, False, 30.0) == 35.0
        assert junction_default_mph({"highway": "residential"}, "PA", False, False, 30.0) == 55.0

    def test_another_states_residential_streets_are_unchanged(self) -> None:
        for state, mph in (("MD", 30.0), ("VA", 25.0), ("FL", 30.0)):
            assert statutory_default_mph({"highway": "residential"}, state, True, False) == mph

    def test_the_quiet_residential_rule_stays_off(self) -> None:
        assert STATE_LAW["PA"].quiet_residential is False

    def test_a_point_on_the_mason_dixon_line_goes_to_the_higher_town_default(self) -> None:
        assert sorted(["MD", "PA", "WV"], key=boundary_rank)[0] == "PA"
