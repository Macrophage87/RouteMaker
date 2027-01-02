"""Sidewalks closed where the law bars riding there (`pipeline.business_districts`): a business
district's (Pennsylvania, 75 Pa.C.S. 3508(b) and 102), or every one (some cities, New Hampshire)."""

from __future__ import annotations

import math

import pytest

from pipeline import business_districts as bd
from pipeline import restricted_areas, run
from pipeline import trail_closures as tc
from pipeline.extract import Way
from routemaker import state_law
from routemaker.trailaccess import WayRoutes

SIDEWALK = {"highway": "footway", "footway": "sidewalk"}
LON, LAT = -80.0, 40.44
FT = 0.3048


def at(east_ft: float, north_ft: float) -> tuple[float, float]:
    """A point so many feet east and north of the middle of a street running east."""
    metre = 1 / 111_195
    return (
        LON + east_ft * FT * metre / math.cos(math.radians(LAT)),
        LAT + north_ft * FT * metre,
    )


def way(osm_id, tags, *points, nodes=None) -> Way:
    coords = [at(*p) for p in points]
    nodes = nodes or [osm_id * 100 + i for i in range(len(coords))]
    return Way(osm_id, dict(tags), nodes, coords, list(range(len(coords))))


# A sidewalk 200 ft long on the north side of the street.
def sidewalk(osm_id=1, tags=SIDEWALK, middle=0) -> Way:
    return way(osm_id, tags, (middle - 100, 25), (middle + 100, 25))


class Extract:
    """A small OSM file of outlines and points."""

    def __init__(self) -> None:
        self.nodes, self.ways, self.next = [], [], 1

    def _node(self, point, tags=None) -> int:
        lon, lat = at(*point)
        inner = "".join(f'<tag k="{k}" v="{v}"/>' for k, v in (tags or {}).items())
        self.nodes.append(
            f'<node id="{self.next}" version="1" lon="{lon:.7f}" lat="{lat:.7f}">{inner}</node>'
        )
        self.next += 1
        return self.next - 1

    def point(self, point, **tags) -> Extract:
        self._node(point, tags)
        return self

    def block(self, west, east, south, north, **tags) -> Extract:
        ids = [self._node(p) for p in ((west, south), (east, south), (east, north), (west, north))]
        refs = "".join(f'<nd ref="{i}"/>' for i in (*ids, ids[0]))
        inner = "".join(f'<tag k="{k}" v="{v}"/>' for k, v in tags.items())
        self.ways.append(f'<way id="{len(self.ways) + 1}" version="1">{refs}{inner}</way>')
        return self

    def closed(self, tmp_path, *sidewalks, state="PA", opened=()) -> set[int]:
        path = tmp_path / "extract.osm"
        path.write_text(f'<osm version="0.6">{"".join(self.nodes)}{"".join(self.ways)}</osm>')
        found = bd.Frontages(
            bd.barred_candidates(sidewalks, {w.osm_id: state for w in sidewalks}, opened)
        )
        restricted_areas.restricted_areas(path, found)
        return found.closed()


def shops(west=-160, east=160) -> Extract:
    return Extract().block(west, east, 35, 90, building="retail")


def test_a_sidewalk_past_300_ft_of_shops_is_closed(tmp_path) -> None:
    assert shops().closed(tmp_path, sidewalk()) == {1}


def test_less_than_300_ft_of_shops_leaves_it_open(tmp_path) -> None:
    assert shops(-120, 120).closed(tmp_path, sidewalk()) == set()


def test_both_sides_of_the_street_add_up(tmp_path) -> None:
    both = shops(-90, 90).block(-90, 90, -90, -35, building="commercial")
    assert both.closed(tmp_path, sidewalk()) == {1}


def test_buildings_behind_one_another_count_once(tmp_path) -> None:
    deep = shops(-90, 90).block(-90, 90, 92, 120, building="commercial")
    assert deep.closed(tmp_path, sidewalk()) == set()


def test_a_building_with_no_use_tagged_counts_by_the_business_inside_it(tmp_path) -> None:
    plain = Extract().block(-160, 160, 35, 90, building="yes")
    assert plain.closed(tmp_path, sidewalk()) == set()
    assert plain.point((0, 60), amenity="bank").closed(tmp_path, sidewalk()) == {1}


def test_an_empty_shop_is_no_business(tmp_path) -> None:
    empty = Extract().block(-160, 160, 35, 90, building="yes").point((0, 60), shop="vacant")
    assert empty.closed(tmp_path, sidewalk()) == set()


@pytest.mark.parametrize("landuse", ["retail", "commercial", "industrial"])
def test_business_land_counts_where_no_building_is_mapped(tmp_path, landuse) -> None:
    assert Extract().block(-160, 160, 30, 400, landuse=landuse).closed(tmp_path, sidewalk()) == {1}


def test_houses_and_the_block_past_the_last_shop_stay_open(tmp_path) -> None:
    street = shops().block(170, 900, 35, 90, building="house")
    assert street.closed(tmp_path, sidewalk(1), sidewalk(2, middle=600)) == {1}


def test_only_where_the_state_law_says_so(tmp_path) -> None:
    assert {c for c, law in state_law.STATE_LAW.items() if law.no_riding_business_sidewalks} == {
        "PA"
    }
    for state in ("MD", "WV", "OH", None):
        assert shops().closed(tmp_path, sidewalk(), state=state) == set()


@pytest.mark.parametrize(
    "tags",
    [
        {**SIDEWALK, "bicycle": "yes"},
        {**SIDEWALK, "bicycle": "designated"},
        {**SIDEWALK, "bicycle": "permissive"},
        {"highway": "footway", "footway": "crossing"},
        {"highway": "footway", "footway": "traffic_island"},
        {"highway": "cycleway", "footway": "sidewalk"},
        {"highway": "residential", "sidewalk": "both"},
    ],
)
def test_signed_sidewalks_crosswalks_and_streets_stay_open(tmp_path, tags) -> None:
    assert shops().closed(tmp_path, sidewalk(tags=tags)) == set()


def test_a_signed_bicycle_route_or_an_override_keeps_it_open(tmp_path) -> None:
    assert shops().closed(tmp_path, sidewalk(), opened={1}) == set()


# --- Every sidewalk, where a city or state bars riding on them all ---------------------


def test_the_places_that_bar_riding_on_every_sidewalk() -> None:
    laws = state_law.STATE_LAW | state_law.PLACE_LAW
    assert {c for c, law in laws.items() if law.no_riding_sidewalks} == {
        "GA",
        "NH",
        "NY-NYC",
        "PA-PHL",
        "MD-BAL",
        "SC-CHS",
    }


@pytest.mark.parametrize("place", ["NH", "NY-NYC", "PA-PHL", "MD-BAL", "GA", "SC-CHS"])
def test_every_untagged_sidewalk_there_is_banned_and_nowhere_else(place) -> None:
    street = way(2, {"highway": "residential", "sidewalk": "both"}, (0, 0), (100, 0))
    crosswalk = way(3, {"highway": "footway", "footway": "crossing"}, (0, 0), (0, 40))
    signed = sidewalk(4, {**SIDEWALK, "bicycle": "yes"})
    ways = [sidewalk(), street, crosswalk, signed, sidewalk(5), sidewalk(6)]
    law = {1: place, 2: place, 3: place, 4: place, 5: place, 6: "PA"}
    assert bd.banned(ways, law, opened={5}) == {1}


def test_a_banned_sidewalk_is_closed_and_walked_only_where_a_trail_needs_it() -> None:
    ways = street_and_trail(400)
    result = tc.closures(ways, {}, [], business={13}, banned={11, 13})
    assert result.reasons == {11: "banned_sidewalk", 13: "banned_sidewalk"}
    tc.add_sidewalk_rides(result, ways)
    run.walk_barred_sidewalks(result, ways)
    assert result.walk_links == {11} and result.reasons == {13: "banned_sidewalk"}
    assert not result.sidewalk_rides


@pytest.mark.parametrize("tags", [{"bicycle": "designated"}, {"bicycle": "yes"}, {}])
def test_a_side_path_mapped_as_a_sidewalk_is_walked_on_to_the_street_too(tags) -> None:
    """By its tag, or (with none) by the signed bicycle route it is on."""
    _trail, closed, street, _next = street_and_trail(400)
    side_path = way(10, {**SIDEWALK, **tags}, (-900, 25), (0, 25), nodes=[1, 2])
    ways = [side_path, closed, street]
    result = tc.closures(ways, {}, [], banned={11})
    tc.add_sidewalk_rides(result, ways)
    run.walk_barred_sidewalks(result, ways, opened={10})
    assert result.walk_links == {11} and not result.reasons


# --- What the closure does to the ridden network ---------------------------------------


def decide(ways, business) -> tc.TrailClosures:
    result = tc.closures(ways, {}, [], business=business)
    tc.add_sidewalk_rides(result, ways)
    run.walk_barred_sidewalks(result, ways)
    return result


def test_the_closed_sidewalk_is_not_ridden_and_its_crosswalk_is() -> None:
    crosswalk = way(2, {"highway": "footway", "footway": "crossing"}, (100, 25), (100, -25))
    result = decide([sidewalk(), crosswalk], {1})
    assert result.reasons == {1: "business_sidewalk"}
    assert result.sidewalk_rides == {2}
    assert not result.walk_bike


def test_another_rules_reason_stands() -> None:
    private = sidewalk(tags={**SIDEWALK, "access": "private"})
    result = decide([private], {1})
    assert 1 not in result.sidewalk_rides | result.walk_bike


def street_and_trail(length_ft: float) -> list[Way]:
    """A trail ending on a sidewalk `length_ft` from the street the sidewalk leads to."""
    return [
        way(10, {"highway": "cycleway"}, (0, 500), (0, 25), nodes=[1, 2]),
        way(11, SIDEWALK, (0, 25), (length_ft, 25), nodes=[2, 3]),
        way(12, {"highway": "residential"}, (length_ft, 25), (length_ft, -500), nodes=[3, 4]),
        # The next block's sidewalk, which the trail does not need.
        way(13, SIDEWALK, (length_ft, 25), (length_ft + 300, 25), nodes=[3, 5]),
    ]


@pytest.mark.parametrize("length_ft", [100, 400])
def test_a_trail_ending_on_a_closed_sidewalk_is_walked_to_the_street(length_ft) -> None:
    result = decide(street_and_trail(length_ft), {11, 13})
    assert result.walk_links == {11} and result.walk_bike == {11}
    assert not result.sidewalk_rides, "walked, never ridden"
    assert result.reasons == {13: "business_sidewalk"}


def test_a_trail_reached_over_an_open_sidewalk_is_walked_on_to_the_street() -> None:
    """The trail meets a sidewalk outside the district, and only the closed one goes on."""
    trail, closed, street, _next = street_and_trail(400)
    lead = way(14, SIDEWALK, (0, 25), (-300, 25), nodes=[2, 6])
    trail = way(10, {"highway": "cycleway"}, (-300, 500), (-300, 25), nodes=[1, 6])
    result = decide([trail, lead, closed, street], {11})
    assert result.walk_links == {11}
    assert 14 in result.sidewalk_rides


def test_an_open_sidewalk_with_its_own_way_to_a_street_needs_no_closed_one() -> None:
    lead = way(14, SIDEWALK, (0, 25), (-300, 25), nodes=[2, 6])
    trail = way(10, {"highway": "cycleway"}, (-300, 500), (-300, 25), nodes=[1, 6])
    side_street = way(15, {"highway": "residential"}, (-300, 25), (-300, -500), nodes=[6, 7])
    result = decide([trail, lead, *street_and_trail(400)[1:], side_street], {11, 13})
    assert result.reasons == {11: "business_sidewalk", 13: "business_sidewalk"}


def test_a_sidewalk_mapped_as_a_path_is_walked_too() -> None:
    trail, _closed, street, _next = street_and_trail(400)
    path = way(11, {"highway": "path", "footway": "sidewalk"}, (0, 25), (400, 25), nodes=[2, 3])
    assert decide([trail, path, street], {11}).walk_links == {11}


def test_a_walk_into_a_station_may_use_a_closed_sidewalk() -> None:
    ways = [
        way(20, SIDEWALK, (0, 0), (100, 0), nodes=[1, 2]),
        way(21, {"highway": "residential"}, (100, 0), (100, -300), nodes=[2, 3]),
    ]
    result = decide(ways, {20})
    assert result.reasons == {20: "business_sidewalk"}
    tc.add_station_links(result, ways, [at(0, 0)], [])
    assert result.walk_bike == {20} and not result.reasons


def test_a_bicycle_route_relation_reads_as_signed() -> None:
    """The rebuild opens the ways `WayRoutes.bicycle_route` names."""
    assert WayRoutes(bicycle_networks=frozenset({"lcn"})).bicycle_route
    assert not WayRoutes(hiking=True).bicycle_route
