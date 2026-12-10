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
INSIDE = (PITTSBURGH, CUMBERLAND, FROSTBURG, OAKLAND_MD, HANCOCK_MD, OHIOPYLE, MEYERSDALE,
          MORGANTOWN, BUTLER)  # fmt: skip
# Left out by the pick: Johnstown and Bedford PA. In a box but outside the outline: Berkeley
# Springs WV (the strip's corner) and Kingwood WV (Preston County, beside Garrett's tip).
JOHNSTOWN = (-78.9220, 40.3267)
BEDFORD = (-78.5039, 40.0187)
BERKELEY_SPRINGS = (-78.2275, 39.6265)
KINGWOOD = (-79.6834, 39.4718)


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
    for place in (*INSIDE, WHITE_HOUSE, (-77.4360, 37.5407)):  # and Richmond, Virginia's
        assert clip.contains(Point(*place)), place
    for place in (JOHNSTOWN, BEDFORD, BERKELEY_SPRINGS, KINGWOOD):
        assert not clip.contains(Point(*place)), place


def test_every_box_is_needed_and_no_outline_overlaps_another() -> None:
    from shapely.geometry import Point, box

    found = json.loads(AREA_FILE.read_text())
    outline = outline_of(NAME)
    boxes = [box(*b) for b in found["boxes"]]
    assert all(b.intersection(outline).area > 0 for b in boxes)
    assert all(not box(*HOME).contains(b) for b in boxes)
    for place in INSIDE:
        assert outline.contains(Point(*place)), place
    for place in (JOHNSTOWN, BEDFORD, BERKELEY_SPRINGS, KINGWOOD):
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


def test_it_has_its_own_packs_beside_everything(with_area) -> None:
    from core import offline_packs

    ids = [r.id for r in offline_packs.regions()]
    assert ids[: len(offline_packs.REGIONS)] == [r.id for r in offline_packs.REGIONS]
    assert {"md-west", "pittsburgh"} <= set(ids)


def test_its_packs_cover_its_places() -> None:
    from shapely.geometry import Point, Polygon
    from shapely.ops import unary_union

    from core import offline_packs

    packs = unary_union([Polygon(r.outline) for r in offline_packs.JOINED_REGIONS[NAME]])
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


@pytest.mark.parametrize("script", ["scripts/import_photon.sh", "scripts/fetch_basemap.sh"])
def test_the_shell_scripts_read_every_joined_area_by_its_file(script) -> None:
    from pathlib import Path

    text = (Path(__file__).resolve().parents[1] / script).read_text()
    assert "areas/virginia.json" not in text
    assert "src/config/areas/$area.json" in text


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
        for highway in ("unclassified", "tertiary", "secondary", "primary"):
            assert PA_URBAN_DEFAULT_MPH[highway] == 35.0, highway

    def test_the_quiet_residential_rule_stays_off(self) -> None:
        assert STATE_LAW["PA"].quiet_residential is False

    def test_a_point_on_the_mason_dixon_line_goes_to_the_higher_town_default(self) -> None:
        assert sorted(["MD", "PA", "WV"], key=boundary_rank)[0] == "PA"
