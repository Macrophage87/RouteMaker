"""A closed bridge, boardwalk, underpass or ford at one place (v0.33.1, `osm_place.spot`): the
owner, 2026-12-03, on Fairfax's park alerts that name one place ("The bridge at Pimmit View Park
at the end of Storm Dr.") and so were never drawn. Saved map answers stand in for the network."""

from __future__ import annotations

import pytest

from routemaker import osm_place

# A place's search hit, and a trail running east from it with a two-piece footbridge 60 m on, a
# road bridge beside it, and a far footbridge 900 m on.
HIT = (-77.2, 38.91)
DEG_PER_M = 1 / 86_500  # east-west at this latitude, near enough


def east(metres: float) -> tuple[float, float]:
    return (HIT[0] + metres * DEG_PER_M, HIT[1])


def _elements(near_bridge_tags=None, second_near_at=None) -> list[dict]:
    points = {1: east(40), 2: east(60), 3: east(70), 4: east(80), 5: east(900), 6: east(910)}
    points.update({7: east(55), 8: east(75)})
    nodes = [{"type": "node", "id": i, "lon": p[0], "lat": p[1]} for i, p in points.items()]
    bridge = {"highway": "footway", "bridge": "yes", **(near_bridge_tags or {})}
    ways = [
        {"type": "way", "id": 10, "nodes": [1, 2], "tags": {"highway": "footway"}},
        {"type": "way", "id": 11, "nodes": [2, 3], "tags": bridge},
        {"type": "way", "id": 12, "nodes": [4, 3], "tags": bridge},  # the second piece, reversed
        {"type": "way", "id": 13, "nodes": [5, 6], "tags": {"highway": "path", "bridge": "yes"}},
        {
            "type": "way",
            "id": 14,
            "nodes": [7, 8],
            "tags": {"highway": "residential", "bridge": "yes"},
        },
    ]
    if second_near_at is not None:
        a, b = east(second_near_at), east(second_near_at + 5)
        nodes += [
            {"type": "node", "id": 20, "lon": a[0], "lat": a[1] + 0.0002},
            {"type": "node", "id": 21, "lon": b[0], "lat": b[1] + 0.0002},
        ]
        ways.append(
            {
                "type": "way",
                "id": 15,
                "nodes": [20, 21],
                "tags": {"highway": "path", "bridge": "yes"},
            }
        )
    return nodes + ways


def test_the_one_trail_bridge_near_the_place_is_drawn_whole() -> None:
    line = osm_place.structure_at(_elements(), "bridge", "Pimmit View Park", [HIT])
    expected = [[round(x, 7), round(y, 7)] for x, y in (east(60), east(70), east(80))]
    assert line in (expected, expected[::-1])  # its two pieces end to end; the road bridge not


def test_two_bridges_about_as_near_are_not_clear() -> None:
    assert osm_place.structure_at(_elements(second_near_at=90), "bridge", "", [HIT]) is None
    # One twice as far or more leaves the nearer clear.
    assert osm_place.structure_at(_elements(second_near_at=300), "bridge", "", [HIT])


def test_a_bridge_closed_to_bicycles_on_the_map_is_not_drawn_or_swapped() -> None:
    elements = _elements(near_bridge_tags={"bicycle": "no"})
    # Not drawn, and the far one is not taken in its place.
    assert osm_place.structure_at(elements, "bridge", "", [HIT]) is None


def test_none_within_reach_and_other_structures() -> None:
    assert osm_place.structure_at(_elements(), "boardwalk", "", [HIT]) is None
    elements = _elements(near_bridge_tags={"bridge": "boardwalk"})
    assert osm_place.structure_at(elements, "boardwalk", "", [HIT])
    assert osm_place.structure_at(elements, "bridge", "", [HIT]) is None


def test_a_tunnel_is_a_structure() -> None:
    # "Big Savage Tunnel to Close for Winter" (the GAP, 2026-12-20).
    assert "tunnel" in osm_place.STRUCTURES
    elements = _elements(near_bridge_tags={"bridge": "no", "tunnel": "yes"})
    assert osm_place.structure_at(elements, "tunnel", "", [HIT])
    assert osm_place.structure_at(elements, "bridge", "", [HIT]) is None


def test_a_named_trail_takes_its_own_bridge_and_never_passes_a_nearer_one() -> None:
    elements = _elements(second_near_at=90)  # two about as near: not clear by place alone
    assert osm_place.structure_at(elements, "bridge", "", [HIT]) is None
    for way in elements:
        if way.get("id") in (11, 12):
            way["tags"]["name"] = "Chessie's Trail"
    line = osm_place.structure_at(elements, "bridge", "Chessie's Trail", [HIT])
    assert line and len(line) == 3
    # Named on the far one instead: an unnamed bridge is nearer, so which is meant is not clear.
    for way in elements:
        way.get("tags", {}).pop("name", None)
        if way.get("id") == 15:
            way["tags"]["name"] = "Chessie's Trail"
    assert osm_place.structure_at(elements, "bridge", "Chessie's Trail", [HIT]) is None


def test_spot_searches_the_place_and_reads_the_map_round_it() -> None:
    urls = []

    def get_json(url):
        urls.append(url)
        if url.startswith(osm_place.NOMINATIM):
            return [{"lon": str(HIT[0]), "lat": str(HIT[1])}]
        return {"elements": _elements()}

    line = osm_place.spot("bridge", "Pimmit View Park", "Storm Dr.", "Fairfax County", get_json)
    assert len(line) == 3
    assert "Storm+Dr.%2C+Fairfax+County" in urls[0]
    assert urls[1].startswith(osm_place.OSM_MAP)


def test_spot_with_no_hit_or_no_bridge_is_not_clear() -> None:
    with pytest.raises(osm_place.NotClear):
        osm_place.spot("bridge", "", "Nowhere Lane", "", lambda url: [])
    with pytest.raises(osm_place.NotClear):
        osm_place.spot("ramp", "", "Storm Dr.", "", lambda url: [])


def test_spot_with_no_bridge_on_the_map_or_two_places_of_that_name_is_not_clear() -> None:
    def get_json(hits, elements):
        def answer(url):
            if url.startswith(osm_place.NOMINATIM):
                return [{"lon": str(x), "lat": str(y)} for x, y in hits]
            return {"elements": elements}

        return answer

    with pytest.raises(osm_place.NotClear):
        osm_place.spot("boardwalk", "", "Storm Dr.", "", get_json([HIT], _elements()))
    # A second Storm Dr. across the county: which one is meant is not clear.
    with pytest.raises(osm_place.NotClear):
        osm_place.spot("bridge", "", "Storm Dr.", "", get_json([HIT, east(9000)], _elements()))


def test_a_named_trail_with_no_bridge_near_is_not_given_another() -> None:
    elements = _elements()
    for way in elements:
        if way.get("id") == 10:  # the trail by the place, with no bridge of its own named
            way["tags"]["name"] = "Cross County Trail"
    assert osm_place.structure_at(elements, "bridge", "Cross County Trail", [HIT]) is None


def test_a_bridge_closed_to_bicycles_still_makes_the_place_unclear() -> None:
    elements = _elements(second_near_at=90)
    for way in elements:
        if way.get("id") == 15:
            way["tags"]["bicycle"] = "no"
    assert osm_place.structure_at(elements, "bridge", "", [HIT]) is None


def test_a_parks_outline_of_that_name_is_not_taken_for_a_trail() -> None:
    elements = _elements() + [
        {
            "type": "way",
            "id": 30,
            "nodes": [1, 5],
            "tags": {"leisure": "park", "name": "Pimmit View Park"},
        }
    ]
    assert osm_place.structure_at(elements, "bridge", "Pimmit View Park", [HIT])
