"""New York's state parkways are closed to bicycles where OpenStreetMap leaves them open."""

from types import SimpleNamespace

import pytest

from core import segment_info
from routemaker import facility, state_parkways

JONES_BEACH = (-73.51, 40.60)
NIAGARA = (-79.04, 43.13)


def _way(name, highway="primary", at=JONES_BEACH, **tags):
    return SimpleNamespace(
        osm_id=1, tags={"highway": highway, "name": name, **tags}, coordinates=[at, at]
    )


@pytest.mark.parametrize(
    "way",
    [
        _way("Ocean Parkway"),
        _way("Bay Parkway", "secondary"),
        _way("Bethpage State Parkway", "trunk", (-73.47, 40.73)),
        _way("Niagara Scenic Parkway", "secondary", NIAGARA),
        _way("Niagara Scenic Parkway Spur", "tertiary", (-79.05, 43.26)),
        _way("South Parkway", "tertiary", (-78.96, 42.97)),
    ],
)
def test_a_state_parkway_is_closed(way):
    assert state_parkways.closed_ways([way]) == {1}
    assert state_parkways.closed_ways([way], reopened={1}) == set()


@pytest.mark.parametrize(
    "way",
    [
        _way("Ocean Parkway", at=(-73.97, 40.63)),  # Brooklyn's own
        _way("Bay Parkway", at=(-73.99, 40.61)),
        _way("Ocean Parkway", "residential", (-72.2, 40.99)),  # a street in East Hampton
        _way("Ocean Parkway Coastal Greenway", "cycleway"),
        _way("Ocean Parkway", "cycleway"),
        _way("Ocean Parkway", bicycle="yes"),
        _way("Montauk Point State Parkway", "trunk", (-71.9, 41.06)),  # State Bike Route 27
        _way("Lake Ontario State Parkway", at=(-78.19, 43.36)),
    ],
)
def test_what_stays_open(way):
    assert state_parkways.closed_ways([way]) == set()


def test_the_road_panel_names_the_rule():
    tags = {"highway": "primary"}
    reason = facility.bike_access_reason(tags, no_bicycle=state_parkways.NO_BICYCLE)
    assert reason == state_parkways.NO_BICYCLE
    is_open, words = segment_info.ACCESS_WORDS[reason]
    assert not is_open and "parkway" in words
    is_open, rows = segment_info.access_rows(
        {"bike_access_reason": reason, "map_class": "barred"}, False
    )
    assert is_open is False
    assert rows[0]["source"] == segment_info.STATE_PARKWAY_ACCESS_SOURCE


def test_the_rebuild_closes_a_parkway_in_every_graph(tmp_path):
    from rebuild_fixtures import write_reference_data
    from test_agency_prohibited import ROAD, _write_road_extract

    from pipeline.extract import read_ways
    from pipeline.rebuild import Stage
    from pipeline.run import RebuildContext, ReferenceData, build_handlers
    from pipeline.variants import Variant

    source_pbf = tmp_path / "source.osm.pbf"
    _write_road_extract(source_pbf, "Ocean Parkway", JONES_BEACH)
    reference_dir = write_reference_data(tmp_path)
    context = RebuildContext(
        source_pbf=source_pbf,
        work_dir=tmp_path / "work",
        reference_dir=reference_dir,
        tiles_dir=tmp_path / "tiles",
    )
    context.ways = read_ways(source_pbf)
    context.ways_by_id = {way.osm_id: way for way in context.ways}
    context.reference = ReferenceData.load(reference_dir, context.ways)
    handlers = build_handlers(context, load_overrides=lambda: [])
    handlers[Stage.APPLY_OVERRIDES]()
    handlers[Stage.INJECT_TAGS]()

    for variant in Variant:
        tags = {way.osm_id: way.tags for way in read_ways(context.variant_pbf(variant))}
        assert tags[ROAD].get("rm:no_bicycle") == state_parkways.NO_BICYCLE, variant
