"""Counts a road takes from another road (docs/stress/counts.md, "Counts taken from another
road"): a ramp's, a bigger road's on its side pocket, and one count for a run of streets."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from pipeline import conflation as C
from pipeline import count_checks
from routemaker import agency_roads

REPO = Path(__file__).resolve().parents[1]


def line(feature_id: str, coordinates, aadt: int, **more) -> C.AgencyFeature:
    return C.AgencyFeature(feature_id, coordinates, aadt, "state", agency="penndot", **more)


# -- a ramp's own count --------------------------------------------------------------

# About 86 m to 0.001 degrees east at 39 N, and 11 m to 0.0001 degrees north.
MAIN = [(-77.004, 39.0), (-77.0, 39.0)]
RAMP = [(-77.004, 39.0001), (-77.0, 39.0001)]


def test_a_ramps_count_goes_to_the_slip_road_not_the_road_beside_it() -> None:
    """US 11/15, Perry County: the road took 234 a day from the ramp beside it."""
    ways = [(1, MAIN), (2, RAMP)]
    result = C.conflate(ways, [line("ramp", RAMP, 234, ramp=True)], links={2})
    assert {w: m.aadt for w, m in result.matched.items()} == {2: 234}


def test_the_road_beside_a_ramp_still_takes_its_own_line_on_a_bend() -> None:
    """The road's own line turns further on, so end to end it points elsewhere; the ramp's was
    then the only candidate. With the ramp's set aside the road is read along its own line."""
    own = [(-77.004, 39.0), (-77.0, 39.0), (-77.0, 39.02)]
    lines = [line("own", own, 23814), line("ramp", RAMP, 234, ramp=True)]
    result = C.conflate([(1, MAIN), (2, RAMP)], lines, links={2})
    assert {w: m.aadt for w, m in result.matched.items()} == {1: 23814, 2: 234}


def test_a_ramp_drawn_as_a_street_keeps_its_count() -> None:
    result = C.conflate([(1, MAIN)], [line("ramp", MAIN, 900, ramp=True)], links=set())
    assert result.matched[1].aadt == 900


def test_a_main_road_never_takes_a_quiet_ramps_count() -> None:
    def main(aadt):
        lines = [line("ramp", MAIN, aadt, ramp=True)]
        return C.conflate([(1, MAIN)], lines, links=set(), main_roads={1}).matched

    assert not main(234)
    assert main(12_000)  # a busy one is likelier the road's own, or near it


def test_what_may_be_a_slip_road() -> None:
    assert C.slip_road({"highway": "trunk_link", "name": "Exit 5"})
    assert C.slip_road({"highway": "secondary"})
    assert not C.slip_road({"highway": "trunk", "ref": "US 11"})


@pytest.mark.parametrize(
    ("agency", "properties", "ramp"),
    [
        ("penndot", {"ST_RT_NO": "8037"}, True),
        ("penndot", {"ST_RT_NO": "0011"}, False),
        ("penndot", {"ST_RT_NO": "H001"}, False),
        ("vdot", {"ROUTE_COMMON_NAME": "I-395S Ramp 6B"}, True),
        ("vdot", {"ROUTE_COMMON_NAME": "SC-622E (Campbell County)"}, False),
        ("fdot", {}, False),
    ],
)
def test_the_installer_marks_a_ramps_count(tmp_path, agency, properties, ramp) -> None:
    assert agency_roads.ramp_count(agency, properties) is ramp
    spec = importlib.util.spec_from_file_location(
        "install_reference_data", REPO / "scripts" / "install_reference_data.py"
    )
    script = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(script)
    feature = {
        "type": "Feature",
        "properties": {"OBJECTID": 1, "CUR_AADT": 234, **properties},
        "geometry": {"type": "LineString", "coordinates": [[-77.0, 40.43], [-77.001, 40.43]]},
    }
    volume = tmp_path / "counts.geojson"
    volume.write_text(json.dumps({"type": "FeatureCollection", "features": [feature]}))
    (row,) = script.volume_rows(volume, agency, 2025, "CUR_AADT")
    assert row.get("ramp", False) is ramp


# -- a bigger road's count on its side pocket ----------------------------------------


def way(osm_id: int, highway: str, coordinates, nodes, **tags) -> SimpleNamespace:
    return SimpleNamespace(
        osm_id=osm_id,
        tags={"highway": highway, **tags},
        coordinates=coordinates,
        node_ids=nodes,
    )


# A road moved south of its old course: the count line follows the old course in the middle.
WEST, EAST = [(-77.03, 39.0), (-77.004, 39.0)], [(-77.0, 39.0), (-76.97, 39.0)]
MOVED = [(-77.004, 39.0), (-77.003, 38.9992), (-77.001, 38.9992), (-77.0, 39.0)]
OLD = [(-77.004, 39.0), (-77.0, 39.0)]
WHOLE = [(-77.03, 39.0), (-76.97, 39.0)]


def moved_road(*, old_name="Old Mill Road", extra=(), highway="residential"):
    ways = [
        way(1, "secondary", WEST, [1, 2], name="Mill Road", ref="SR 622"),
        way(2, "secondary", MOVED, [2, 21, 22, 3], name="Mill Road", ref="SR 622"),
        way(3, "secondary", EAST, [3, 4], name="Mill Road", ref="SR 622"),
        way(4, highway, OLD, [2, 3], name=old_name, ref="SR 622"),
        *extra,
    ]
    return ways


def dropped(ways, aadt=4400) -> set[int]:
    lines = [line("622", WHOLE, aadt)]
    result = C.conflate([(w.osm_id, w.coordinates) for w in ways], lines)
    assert result.matched[4].aadt == aadt
    kept, gone = C.drop_side_pockets(result, ways, lines)
    assert {m.osm_way_id for m in gone}.isdisjoint(kept.matched)
    return {m.osm_way_id for m in gone}


def test_a_roads_old_course_does_not_keep_its_count() -> None:
    """Old Lynbrook Road, Campbell County: SR 622 was moved and VDOT's line was not."""
    assert dropped(moved_road()) == {4}


def test_the_only_link_between_two_ends_of_a_road_keeps_its_count() -> None:
    """The road through a village can be mapped as a smaller street with its own name."""
    ways = [w for w in moved_road(old_name="Church Street") if w.osm_id != 2]
    assert dropped(ways) == set()


def test_a_street_with_another_way_out_keeps_the_count() -> None:
    cross = way(5, "tertiary", [(-77.002, 39.0), (-77.002, 39.02)], [50, 51], name="Elm Street")
    ways = moved_road(extra=[cross])
    ways[3].coordinates = [(-77.004, 39.0), (-77.002, 39.0), (-77.0, 39.0)]
    ways[3].node_ids = [2, 50, 3]
    assert dropped(ways) == set()


def test_a_long_network_of_streets_can_make_its_own_traffic() -> None:
    homes = way(5, "residential", [(-77.0025, 39.0), (-77.0025, 39.03)], [50, 51], name="Oak")
    ways = moved_road(extra=[homes])
    ways[3].node_ids = [2, 50, 3]
    ways[3].coordinates = [(-77.004, 39.0), (-77.0025, 39.0), (-77.0, 39.0)]
    assert dropped(ways) == set()


def test_the_same_road_under_a_smaller_class_keeps_its_count() -> None:
    assert dropped(moved_road(old_name="Mill Road")) == set()


def test_a_quiet_count_and_a_through_class_are_left_alone() -> None:
    assert dropped(moved_road(), aadt=900) == set()
    assert dropped(moved_road(highway="tertiary")) == set()


# -- one count for a run of streets ---------------------------------------------------


def run_of_streets(names, last="tertiary"):
    ways = [
        way(n, "residential", [(-77.0 + n * 0.002, 39.0), (-76.998 + n * 0.002, 39.0)], [n, n + 1],
            name=name)
        for n, name in enumerate(names)
    ]  # fmt: skip
    ways[-1].tags["highway"] = last
    match = SimpleNamespace(feature_id="17000065", aadt=10_400, source="state")
    return count_checks.shared_lines({w.osm_id: match for w in ways}, ways, C._length_m)


def test_one_count_for_a_run_of_streets_is_flagged_on_the_small_ones() -> None:
    """FDOT's 10,400 a day, counted on South Biscayne Drive, is Antonio Street's too."""
    names = ["Toledo Road", "Hernando Road", "Antonio Street", "South Biscayne Drive"]
    assert run_of_streets(names) == {0: 4, 1: 4, 2: 4}
    assert count_checks.flags(10_400, line_streets=4) == ["one count for 4 streets in a row"]


def test_a_shorter_run_or_one_with_no_bigger_road_is_not_flagged() -> None:
    assert run_of_streets(["Toledo Road", "Hernando Road", "South Biscayne Drive"]) == {}
    names = ["Toledo Road", "Hernando Road", "Antonio Street", "Ortiz Boulevard"]
    assert run_of_streets(names, last="residential") == {}
