"""The 2026-12-22 extent: the rest of Virginia, the rest of West Virginia and the whole Delmarva
(the owner: "the rest of Virginia, including the parts of the map that would share a square with
West Virginia and the Delmarva peninsula", "All of the delmarva peninsula", and of all of West
Virginia "Let's do that then")."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest
from shapely.geometry import Point, box, shape

from pipeline import source
from routemaker import coverage, state_law

ROOT = Path(__file__).resolve().parents[1]
AREAS = ROOT / "src/config/areas"
HOME = (-78.05, 38.2, -76.02, 39.72)
JOINED = (
    "virginia",
    "western-md-pittsburgh",
    "virginia-rest",
    "west-virginia",
    "maryland-delaware",
)
# Served today (beta, 2026-12-22): none of the new ground may be served until its map is built.
SERVED_TODAY = ("virginia", "western-md-pittsburgh")

INSIDE = {
    "virginia-rest": {
        "Norfolk": (-76.2859, 36.8508),
        "Virginia Beach": (-75.978, 36.853),
        "Roanoke": (-79.9414, 37.2710),
        "Blacksburg": (-80.4139, 37.2296),
        "Bristol": (-82.1885, 36.5960),
        "Danville": (-79.3950, 36.5860),
        "Monterey": (-79.5807, 38.4126),
        "Cape Charles": (-76.0163, 37.2635),
        "Chincoteague": (-75.3810, 37.9332),
    },
    "west-virginia": {
        "Charleston": (-81.6326, 38.3498),
        "Huntington": (-82.4452, 38.4192),
        "Wheeling": (-80.7209, 40.0640),
        "Parkersburg": (-81.5615, 39.2667),
        "Beckley": (-81.1882, 37.7782),
        "Elkins": (-79.8467, 38.9262),
        "Spruce Knob": (-79.5328, 38.7001),
        "Kingwood": (-79.6834, 39.4718),
    },
    "maryland-delaware": {
        "Wilmington": (-75.5466, 39.7391),
        "Dover": (-75.5244, 39.1582),
        "Rehoboth Beach": (-75.0760, 38.7209),
        "Salisbury": (-75.5994, 38.3607),
        "Ocean City": (-75.0849, 38.3365),
        "Crisfield": (-75.8530, 37.9835),
        "Point Lookout": (-76.3238, 38.0590),
    },
}
OUTSIDE = {
    "Greensboro NC": (-79.7920, 36.0726),
    "Kingsport TN": (-82.5618, 36.5484),
    "Ashland KY": (-82.6380, 38.4784),
    "St. Clairsville OH": (-80.9001, 40.0806),
    "Cape May NJ": (-74.9060, 38.9351),
}


def outline_of(name: str):
    return shape(json.loads((AREAS / f"{name}-outline.geojson").read_text())["geometry"])


def area_file(name: str) -> dict:
    return json.loads((AREAS / f"{name}.json").read_text())


def test_each_place_is_in_its_areas_outline_alone() -> None:
    outlines = {name: outline_of(name) for name in JOINED}
    for name, places in INSIDE.items():
        for label, place in places.items():
            holding = [n for n, o in outlines.items() if o.contains(Point(*place))]
            assert holding == [name], label
    for label, place in OUTSIDE.items():
        assert not any(o.contains(Point(*place)) for o in outlines.values()), label


def test_no_outline_overlaps_another_or_the_home_box() -> None:
    """The clip is even-odd: two outlines over the same ground would cancel."""
    outlines = [outline_of(name) for name in JOINED]
    for i, a in enumerate(outlines):
        assert a.is_valid
        assert not a.intersects(box(*HOME).buffer(-1e-9))
        for b in outlines[i + 1 :]:
            # Shared edges are rounded to 6 decimals, so allow rounding dust (1e-7 sq deg is
            # about 1,000 m2 summed along hundreds of km of edge).
            assert a.intersection(b).area < 1e-7


@pytest.mark.parametrize(
    "name,neighbour",
    [
        ("virginia-rest", "virginia"),
        ("west-virginia", "western-md-pittsburgh"),
        ("west-virginia", "virginia-rest"),
        ("maryland-delaware", "virginia-rest"),
    ],
)
def test_each_new_outline_shares_its_edge_with_its_neighbour(name, neighbour) -> None:
    """No sliver between neighbours: a node in a gap would be clipped out of both."""
    shared = outline_of(name).boundary.intersection(outline_of(neighbour).boundary)
    assert shared.length > 0.1, (name, neighbour, shared.length)


@pytest.mark.parametrize("name", ["virginia-rest", "west-virginia", "maryland-delaware"])
def test_every_box_holds_outline(name) -> None:
    outline = outline_of(name)
    for b in area_file(name)["boxes"]:
        assert box(*b).intersection(outline).area > 0, b


def test_the_connector_boxes_are_the_rectangles_around_the_areas_boxes() -> None:
    spec = importlib.util.spec_from_file_location("mcp_vwd_copy", ROOT / "mcp/routemaker_mcp.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules["mcp_vwd_copy"] = module
    try:
        spec.loader.exec_module(module)
    finally:
        sys.modules.pop("mcp_vwd_copy", None)
    for name, attr in (
        ("virginia", "VIRGINIA_ENVELOPE"),
        ("virginia-rest", "VIRGINIA_REST_ENVELOPE"),
        ("west-virginia", "WEST_VIRGINIA_ENVELOPE"),
        ("maryland-delaware", "MARYLAND_DELAWARE_ENVELOPE"),
    ):
        envelope = coverage.envelope([tuple(b) for b in area_file(name)["boxes"]])
        assert tuple(getattr(module, attr)) == envelope, name
        assert envelope in module.COVERAGE_AREAS


def test_delaware_adds_its_extract_and_its_law() -> None:
    assert source.AREA_STATES["maryland-delaware"] == ("MD", "DE")
    assert source.geofabrik_extracts(("dc-baltimore", "maryland-delaware"))[-1].endswith(
        "/delaware/delaware-latest.osm.pbf"
    )
    law = state_law.law("DE")
    assert law is not None
    assert law.statutory_urban_mph == (25.0, 25.0)
    assert law.statutory_other_mph == (50.0, 55.0)


def _joined(settings, names):
    from config import settings as config_settings

    settings.COVERAGE_JOINED = {name: config_settings._joined_area(name) for name in names}
    return settings


@pytest.fixture
def with_all(settings):
    return _joined(settings, JOINED)


def test_today_s_areas_serve_none_of_the_new_ground(settings) -> None:
    """Virginia is served already: the new ground waits for a map built from it."""
    _joined(settings, SERVED_TODAY)
    for places in INSIDE.values():
        for label, place in places.items():
            # Inside a served area's box already (its outline keeps their roads out): Preston
            # County WV in western-md-pittsburgh's, St. Mary's tip in Virginia's.
            if label not in ("Kingwood", "Point Lookout"):
                assert coverage.area_of(*place) is None, label


def test_with_the_new_areas_every_new_place_is_served(with_all) -> None:
    for places in INSIDE.values():
        for label, place in places.items():
            assert coverage.area_of(*place) == coverage.HOME, label


def _covering(lon: float, lat: float) -> list[str]:
    from django.contrib.gis.geos import Point as GeosPoint

    from core import offline_packs

    return [
        r.id
        for r in offline_packs.regions()
        if offline_packs.region_shape(r).covers(GeosPoint(lon, lat))
    ]


def test_each_new_place_is_in_one_pack(with_all) -> None:
    expect = {
        "Roanoke": "va-southwest",
        "Bristol": "va-southwest",
        "Monterey": "va-southwest",
        "Norfolk": "hampton-roads",
        "Danville": "hampton-roads",
        "Chincoteague": "delmarva",
        "Cape Charles": "delmarva",
        "Charleston": "west-virginia",
        "Wheeling": "west-virginia",
        # Preston County: West Virginia's area, in the Pittsburgh pack that holds Morgantown.
        "Kingwood": "pittsburgh",
        "Dover": "delmarva",
        "Salisbury": "delmarva",
        "Point Lookout": "baltimore-somd",
    }
    places = {k: v for d in INSIDE.values() for k, v in d.items()}
    for label, pack in expect.items():
        assert _covering(*places[label]) == [pack], label


def test_without_the_new_areas_their_packs_are_not_built(settings) -> None:
    from core import offline_packs

    _joined(settings, ("virginia",))
    found = {r.id: r for r in offline_packs.regions()}
    for pack in ("west-virginia", "va-southwest", "delmarva", "hampton-roads"):
        assert pack not in found, pack
    # St. Mary's tip is not in Baltimore's pack until Maryland and Delaware's area is served.
    assert len(found["baltimore-somd"].parts) == 1
