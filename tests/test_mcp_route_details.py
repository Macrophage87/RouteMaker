"""What a plan's answer says the route rides (mcp/routemaker_mcp.py `route_details`; the owner,
2026-10-25: "The goal would be for a new user to be able to make routes like this."): its roads
with their stress and scenic designations, its busy stretches and junctions, its small
detours, and place names searched near the route's other points."""

from __future__ import annotations

import importlib.util
import itertools
import sys
from pathlib import Path

import pytest

if "routemaker_mcp" in sys.modules:
    mcp = sys.modules["routemaker_mcp"]
else:
    _spec = importlib.util.spec_from_file_location(
        "routemaker_mcp", Path(__file__).resolve().parents[1] / "mcp" / "routemaker_mcp.py"
    )
    mcp = importlib.util.module_from_spec(_spec)
    sys.modules["routemaker_mcp"] = mcp
    _spec.loader.exec_module(mcp)

MI = mcp.METRES_PER_MILE
# Peach Tree Road, near Barnesville: a degree of longitude is about 53.7 mi here.
ORIGIN = (-77.40, 39.17)
LON_MI = 1 / 53.7
LAT_MI = 1 / 69.0


def stretch(street, from_mi, to_mi, tier, facility=None):
    return {
        "kind": "stretch",
        "street": street,
        "from_mi": from_mi,
        "to_mi": to_mi,
        "from_m": round(from_mi * MI),
        "to_m": round(to_mi * MI),
        "tier": tier,
        "facility": facility,
    }


def answer_of(entries, **extra):
    distance = entries[-1]["to_mi"] * MI
    return {
        "distance_m": distance,
        "description": entries,
        "stress_spans": [{"from_m": 0, "to_m": round(distance)}],
        "intersections": [],
        **extra,
    }


def at(east_mi, north_mi=0.0):
    return [ORIGIN[0] + east_mi * LON_MI, ORIGIN[1] + north_mi * LAT_MI]


# --- The road list ---------------------------------------------------------------------------


def test_the_roads_are_listed_in_order_with_miles_stress_and_scenic_designation() -> None:
    answer = answer_of(
        [
            stretch("C&O Canal Towpath", 0.0, 20.0, 1, "path"),
            stretch("path", 20.0, 20.1, 1, "path"),
            stretch("Peach Tree Road", 20.1, 22.0, 4),
            stretch("Moore Road", 22.0, 23.0, 2),
            stretch("path", 23.0, 23.1, 1, "path"),  # a break in one road: no row
            stretch("Moore Road", 23.1, 24.5, 2),
            stretch("Bucklodge Road", 24.5, 26.0, 2),
            stretch("Bucklodge Road", 26.0, 26.3, 3),
        ],
        scenic_roads=[
            {
                "from_m": round(20.1 * MI),
                "to_m": round(24.5 * MI),
                "road": "Peach Tree Road",
                "designation": "Rustic Road (Montgomery County)",
            }
        ],
    )
    roads = mcp.road_list(answer)["roads"]
    assert [(r["road"], r["miles"], r["lts"]) for r in roads] == [
        ("C&O Canal Towpath", 20.0, 1),
        ("path", 0.1, 1),
        ("Peach Tree Road", 1.9, 4),
        ("Moore Road", 2.5, 2),
        ("Bucklodge Road", 1.8, 2),
    ]
    assert roads[0]["facility"] == "path"
    assert roads[2]["scenic"] == roads[3]["scenic"] == "Rustic Road (Montgomery County)"
    assert "scenic" not in roads[4]
    assert roads[4]["worst_lts"] == 3 and roads[4]["miles_lts_3_up"] == 0.3


def test_a_road_says_its_miles_on_bridges() -> None:
    # The owner, 2026-11-27: the path over Rock Creek on the P Street bridge, said only "path".
    over = {**stretch("path", 3.2, 3.4, 1, "path"), "bridge_m": round(0.1 * MI)}
    roads = mcp.road_list(
        answer_of(
            [stretch("P Street Northwest", 0.0, 3.2, 2), over, stretch("N Street", 3.4, 4.0, 1)]
        )
    )["roads"]
    assert roads[1]["road"] == "path" and roads[1]["bridge_mi"] == pytest.approx(0.1, abs=0.005)
    assert "bridge_mi" not in roads[0] and "bridge_mi" not in roads[2]


def test_a_known_no_facility_counts_as_street_with_the_unknown_pieces() -> None:
    # The site sends "none" for a known no-facility (round-2 D28) and None where it is not known:
    # both are plain street, so 40% lane, 30% none and 30% unknown is a street, not a lane road.
    answer = answer_of(
        [
            stretch("Rhode Island Avenue", 0.0, 0.4, 2, "lane"),
            stretch("Rhode Island Avenue", 0.4, 0.7, 3, "none"),
            stretch("Rhode Island Avenue", 0.7, 1.0, 3),
            stretch("Moore Road", 1.0, 2.0, 2, "none"),
        ]
    )
    roads = mcp.road_list(answer)["roads"]
    assert [r["road"] for r in roads] == ["Rhode Island Avenue", "Moore Road"]
    assert "facility" not in roads[0]
    assert "facility" not in roads[1]


def test_a_long_list_groups_each_run_of_short_links_into_one_row() -> None:
    entries, at_mi = [], 0.0
    for block in range(30):
        entries.append(stretch(f"Trail {block}", at_mi, at_mi + 1.0, 1, "path"))
        at_mi += 1.0
        for link in range(4):
            entries.append(stretch(f"Street {block}-{link}", at_mi, at_mi + 0.1, 2))
            at_mi += 0.1
    roads = mcp.road_list(answer_of(entries))["roads"]
    # 30 trails and 30 groups of links: past the aim, but a mile of trail keeps its row.
    assert len(roads) == 60
    assert roads[1]["road"].startswith("4 short links: Street 0-0, Street 0-1")
    # Nothing is lost: the rows cover the whole route.
    assert sum(r["miles"] for r in roads) == pytest.approx(at_mi, abs=1.0)


def test_no_description_no_road_list() -> None:
    assert mcp.road_list({"distance_m": 1000.0}) is None


# --- Busy stretches and junctions -------------------------------------------------------------


def test_busy_stretches_join_neighbours_and_keep_short_lts_4() -> None:
    answer = answer_of(
        [
            stretch("Quiet Lane", 0.0, 1.0, 1),
            stretch("Darnestown Road", 1.0, 1.3, 3),
            stretch("River Road", 1.3, 1.5, 4),
            stretch("Quiet Lane", 1.5, 2.0, 2),
            stretch("Short Busy Street", 2.0, 2.05, 3),  # LTS 3 under 0.1 mi: left out
            stretch("Quiet Lane", 2.05, 3.0, 1),
            stretch("Seneca Road", 3.0, 3.03, 4),  # LTS 4 is said however short
            stretch("Quiet Lane", 3.03, 4.0, 1),
        ]
    )
    busy = mcp.busy_stretches(answer)
    assert [(b["from_mi"], b["to_mi"], b["lts"], b["roads"]) for b in busy] == [
        (1.0, 1.5, 4, ["Darnestown Road", "River Road"]),
        (3.0, 3.0, 4, ["Seneca Road"]),
    ]


def _metro_ride():
    """Glenmont to Wheaton (the round 4 hunt, L4-8): a short LTS 4 bit at each station end, and
    a short LTS 4 crossing in the middle."""
    return answer_of(
        [
            stretch("path", 0.0, 0.07, 4),
            stretch("Georgia Avenue sidepath", 0.07, 1.5, 1, "path"),
            stretch("Randolph Road", 1.5, 1.53, 4),
            stretch("Quiet Lane", 1.53, 2.95, 1),
            stretch("unnamed road", 2.95, 2.99, 4),
            stretch("path", 2.99, 3.0, 4),
        ]
    )


def test_a_short_busy_bit_at_a_station_end_is_not_listed() -> None:
    answer = _metro_ride()
    assert [b["from_mi"] for b in mcp.busy_stretches(answer)] == [0.0, 1.5, 3.0]
    # Both ends at a station: only the crossing in the middle is said.
    busy = mcp.busy_stretches(answer, (True, True))
    assert [(b["from_mi"], b["roads"]) for b in busy] == [(1.5, ["Randolph Road"])]
    # One end at a station: the other end's bit is still said.
    assert [b["from_mi"] for b in mcp.busy_stretches(answer, (True, False))] == [1.5, 3.0]
    assert [b["from_mi"] for b in mcp.busy_stretches(answer, (False, True))] == [0.0, 1.5]


def test_a_long_busy_stretch_from_a_station_is_still_listed() -> None:
    answer = answer_of([stretch("Georgia Avenue", 0.0, 0.4, 4), stretch("Quiet Lane", 0.4, 2.0, 1)])
    assert [b["from_mi"] for b in mcp.busy_stretches(answer, (True, True))] == [0.0]


def test_a_busy_road_just_outside_a_station_end_is_still_listed() -> None:
    # Ends 0.08 mi before the station: its rounded end (3.0) is within 0.05 of 3.04, but the
    # stretch itself is not at the end.
    answer = answer_of(
        [
            stretch("Quiet Lane", 0.0, 2.9, 1),
            stretch("Randolph Road", 2.9, 2.96, 4),
            stretch("Quiet Lane", 2.96, 3.04, 1),
        ]
    )
    busy = mcp.busy_stretches(answer, (False, True))
    assert [b["roads"] for b in busy] == [["Randolph Road"]]


def test_a_loop_from_a_station_hides_both_ends() -> None:
    # The site adds the loop's closing leg, so the plan's points stop at the last stop; the
    # line comes back to the station.
    answer = _metro_ride()
    station = tuple(at(0.0))
    answer["geometry"] = {"coordinates": [list(station), at(1.5, 0.5), list(station)]}
    answer["loop"] = {"overlap_pct": 0}
    plan = mcp.Plan([station, tuple(at(1.5, 0.5))], [], "default", answer, None, {})
    glenmont = mcp.Station("Glenmont", "Red", -77.5, 39.5, entrance=station, ways_in=(station,))
    busy = mcp.route_details(plan, [glenmont])["busy_stretches"]
    assert [b["roads"] for b in busy] == [["Randolph Road"]]


def test_route_details_finds_the_station_ends_from_the_stations() -> None:
    answer = _metro_ride()
    start, end = tuple(at(0.0)), tuple(at(3.0))
    answer["geometry"] = {"coordinates": [list(start), list(end)]}
    plan = mcp.Plan([start, end], [], "default", answer, None, {})
    glenmont = mcp.Station("Glenmont", "Red", -77.5, 39.5, entrance=start, ways_in=(start,))
    assert len(mcp.route_details(plan)["busy_stretches"]) == 3
    busy = mcp.route_details(plan, [glenmont])["busy_stretches"]
    assert [b["from_mi"] for b in busy] == [1.5, 3.0]


def test_very_high_junctions_are_listed_and_higher_ones_counted() -> None:
    answer = answer_of(
        [stretch("Quiet Lane", 0.0, 1.0, 1), stretch("Darnestown Road", 1.0, 2.0, 3)],
        intersections=[
            {"m": round(1.5 * MI), "severity": "red", "reason": "Left across 4 lanes"},
            {"m": round(0.5 * MI), "severity": "orange", "reason": "Crossing"},
        ],
    )
    out = mcp.risky_junctions(answer)
    assert out["higher_count"] == 1
    assert [(j["at_mi"], j["road"], j["reason"]) for j in out["very_high"]] == [
        (1.5, "Darnestown Road", "Left across 4 lanes")
    ]


# --- Small detours ----------------------------------------------------------------------------


def _farm_lane_loop():
    """East along Peach Tree Road, a loop up a farm lane at 0.5 mi, back to the road at 0.52."""
    line = [at(x / 20) for x in range(11)]  # 0 to 0.5 mi east
    line += [at(0.5, 0.1), at(0.52, 0.1), at(0.52)]  # up the lane and back
    line += [at(0.52 + x / 20) for x in range(1, 11)]
    entries = [
        stretch("Peach Tree Road", 0.0, 0.5, 4),
        stretch("unnamed road", 0.5, 0.72, 2),
        stretch("Peach Tree Road", 0.72, 1.22, 4),
    ]
    return line, answer_of(entries)


def test_a_loop_off_a_road_and_back_onto_it_is_a_small_detour() -> None:
    line, answer = _farm_lane_loop()
    found = mcp.small_detours(line, (), mcp._street_finder(answer), 1.22)
    assert len(found) == 1
    detour = found[0]
    assert 0.4 <= detour["from_mi"] <= 0.5 and 0.7 <= detour["to_mi"] <= 0.8
    assert detour["extra_mi"] >= 0.15
    assert detour["farthest_point"][1] > ORIGIN[1] + 0.08 * LAT_MI


def test_a_hairpin_on_one_trail_is_not_a_detour() -> None:
    line, _ = _farm_lane_loop()
    answer = answer_of([stretch("Seneca Creek Trail", 0.0, 1.22, 1, "path")])
    assert mcp.small_detours(line, (), mcp._street_finder(answer), 1.22) == []


def test_a_detour_to_a_stop_is_the_point_of_the_trip() -> None:
    line, answer = _farm_lane_loop()
    stop = tuple(at(0.51, 0.1))
    assert mcp.small_detours(line, [stop], mcp._street_finder(answer), 1.22) == []


def test_a_straight_route_has_no_detours() -> None:
    line = [at(x / 10) for x in range(51)]
    assert mcp.small_detours(line) == []


def test_the_details_say_it_all_in_one_answer() -> None:
    line, answer = _farm_lane_loop()
    answer["geometry"] = {"coordinates": line}
    answer["scenic_roads"] = [
        {"from_m": 0, "to_m": round(0.5 * MI), "road": "Peach Tree Road", "designation": "Rustic"}
    ]
    plan = mcp.Plan([tuple(line[0]), tuple(line[-1])], [], "trailmaxxing", answer, None, {})
    out = mcp.route_details(plan)
    assert {"roads", "busy_stretches", "junctions", "scenic_roads", "small_detours"} <= set(out)
    assert out["scenic_roads"] == [
        {"road": "Peach Tree Road", "designation": "Rustic", "miles": 0.5}
    ]


def test_each_via_point_names_the_way_it_put_the_route_on() -> None:
    # A via dropped at a corner sat on the sidewalk, and the route rode it (R St NW at 17th St,
    # Stephen 2026-11-27): the planner is told which way each via rode, to move a wrong one.
    line = [at(x / 20) for x in range(21)]
    answer = answer_of(
        [
            stretch("Peach Tree Road", 0.0, 0.4, 2),
            stretch("path beside Peach Tree Road", 0.4, 0.6, 4),
            stretch("Peach Tree Road", 0.6, 1.0, 2),
        ],
        geometry={"coordinates": line},
        leg_ends=[4, 10, 20],
    )
    points = [tuple(line[0]), tuple(at(0.2, 0.001)), tuple(at(0.5, 0.001)), tuple(line[-1])]
    plan = mcp.Plan(points, [1, 2], "default", answer, None, {})
    out = mcp.route_details(plan)
    assert [(r["point"], r["on"], r["way"], r["lts"]) for r in out["via_points_on"]] == [
        (1, "Peach Tree Road", "road", 2),
        (2, "path beside Peach Tree Road", "path", 4),
    ]
    # Where it was set, where the route reaches it, and how far apart: ~0.001 mi north.
    first = out["via_points_on"][0]
    assert first["set_at"] == [round(c, 5) for c in at(0.2, 0.001)]
    assert first["rides_at"] == [round(c, 5) for c in line[4]]
    assert first["off_m"] == 2


def test_each_stop_says_where_it_sits_and_the_way_it_rides() -> None:
    # Stephen 2026-11-29, after vias: "Same with stops". A stop set 30 m off the road says how
    # far off it is and names the road the route reaches it on; the start and finish are listed.
    line = [at(x / 20) for x in range(21)]
    answer = answer_of(
        [
            stretch("Peach Tree Road", 0.0, 0.5, 2, "lane"),
            stretch("sidewalk beside Peach Tree Road", 0.5, 1.0, 4),
        ],
        geometry={"coordinates": line},
        leg_ends=[10, 20],
    )
    points = [tuple(line[0]), tuple(at(0.5, 30 / MI)), tuple(line[-1])]
    plan = mcp.Plan(points, [], "default", answer, None, {})
    out = mcp.route_details(plan)
    assert "via_points_on" not in out
    assert [(r["point"], r["on"], r["way"], r["off_m"]) for r in out["stops_on"]] == [
        (0, "Peach Tree Road", "road, bike lane", 0),
        (1, "Peach Tree Road", "road, bike lane", 30),
        (2, "sidewalk beside Peach Tree Road", "sidewalk", 0),
    ]


def test_a_stretch_mostly_on_sidewalks_reads_sidewalk() -> None:
    # An unnamed sidewalk beside a minor street is just "path" in the description; its
    # `sidewalk_m` tells it apart from a path (Stephen, 2026-11-29: "Can you fix that gap?").
    on_sidewalk = {**stretch("path", 0.0, 0.2, 1, "path"), "sidewalk_m": round(0.15 * MI)}
    assert mcp._way_kind(on_sidewalk) == "sidewalk"
    assert mcp._way_kind({**on_sidewalk, "sidewalk_m": round(0.05 * MI)}) == "path"
    assert mcp._way_kind(stretch("path", 0.0, 0.2, 1, "path")) == "path"


def test_a_loop_lists_its_points_and_a_transit_trip_leaves_out_its_finish() -> None:
    # A loop's line has a leg more, back to the start; a transit trip's line is its first ride,
    # which ends at the station, not the finish.
    line = [at(x / 20) for x in range(21)]
    entries = [
        stretch("Peach Tree Road", 0.0, 0.5, 2, "protected"),
        stretch("Peach Tree Trail", 0.5, 1.0, 1, "path"),
    ]
    loop = answer_of(entries, geometry={"coordinates": line}, leg_ends=[10, 20], loop=True)
    plan = mcp.Plan([tuple(line[0]), tuple(line[10])], [1], "default", loop, None, {})
    out = mcp.route_details(plan)
    assert [(r["point"], r["way"]) for r in out["via_points_on"]] == [
        (1, "road, protected bike lane")
    ]
    assert [r["point"] for r in out["stops_on"]] == [0]
    trip = answer_of(
        entries, geometry={"coordinates": line}, leg_ends=[20], transit={"summary": {}}
    )
    plan = mcp.Plan([tuple(line[0]), tuple(at(5.0))], [], "bike-transit", trip, None, {})
    assert [r["point"] for r in mcp.point_ways(plan)] == [0]
    trip["transit"] = None
    assert mcp.point_ways(plan)[-1]["way"] == "path"


def test_a_round_trip_typed_as_one_lists_its_points() -> None:
    # Its last point is its first, so the site adds no leg back, though it answers a loop.
    line = [at(x / 20) for x in range(11)]
    line += line[-2::-1]
    entries = [stretch("Peach Tree Road", 0.0, 1.0, 2)]
    answer = answer_of(
        entries, geometry={"coordinates": line}, leg_ends=[10, 20], loop={"overlap_pct": 100.0}
    )
    points = [tuple(line[0]), tuple(line[10]), tuple(line[0])]
    plan = mcp.Plan(points, [], "default", answer, None, {})
    assert [r["point"] for r in mcp.point_ways(plan)] == [0, 1, 2]
    assert [i for i, _ in mcp._points_along(plan)] == [1]
    # Without the last point typed, the same line is a loop with the leg back added.
    plan = mcp.Plan(points[:2], [], "default", answer, None, {})
    assert [r["point"] for r in mcp.point_ways(plan)] == [0, 1]
    assert [i for i, _ in mcp._points_along(plan)] == [1]


def test_a_via_on_the_way_back_names_the_pass_that_reaches_it() -> None:
    # Out along the road and back on its side path: the via is reached on the way back,
    # though its nearest vertex is on the way out.
    out = [at(x / 20) for x in range(11)]
    line = out + out[-2::-1]
    answer = answer_of(
        [stretch("Peach Tree Road", 0.0, 0.5, 2), stretch("Peach Tree Path", 0.5, 1.0, 1)],
        geometry={"coordinates": line},
        leg_ends=[15, 20],
    )
    points = [tuple(line[0]), tuple(at(0.25)), tuple(line[-1])]
    plan = mcp.Plan(points, [1], "default", answer, None, {})
    assert [(r["point"], r["on"]) for r in mcp.route_details(plan)["via_points_on"]] == [
        (1, "Peach Tree Path")
    ]


def test_a_route_without_via_points_names_none() -> None:
    line, answer = _farm_lane_loop()
    answer["geometry"] = {"coordinates": line}
    plan = mcp.Plan([tuple(line[0]), tuple(line[-1])], [], "default", answer, None, {})
    assert "via_points_on" not in mcp.route_details(plan)


# --- Place names near the route ---------------------------------------------------------------

BOYDS = {"name": "Moore Road", "label": "Moore Road, Boyds, MD", "lon": -77.3703, "lat": 39.1785}
CENTREVILLE = {
    "name": "Moore Road",
    "label": "Moore Road, Centreville, VA",
    "lon": -77.45,
    "lat": 38.84,
}
LEWIS_ORCHARDS = (-77.38755, 39.168773)


def test_a_name_in_two_places_takes_the_one_near_the_route_and_says_the_other() -> None:
    chosen, others = mcp.pick_place("Moore Road", [CENTREVILLE, BOYDS], [LEWIS_ORCHARDS])
    assert chosen is BOYDS and others == [CENTREVILLE]


def test_a_name_in_two_places_far_from_the_route_is_asked_back() -> None:
    with pytest.raises(mcp.ToolError, match="Ask the rider") as asked:
        mcp.pick_place("Moore Road", [CENTREVILLE, BOYDS], [(-76.6, 39.3)])
    assert "Centreville" in str(asked.value) and "Boyds" in str(asked.value)
    # With nothing to go by, the search's first match, and the other said.
    assert mcp.pick_place("Moore Road", [CENTREVILLE, BOYDS], []) == (CENTREVILLE, [BOYDS])


def test_one_place_is_taken_however_far_from_the_route() -> None:
    penn = {
        "name": "Penn Station",
        "label": "Penn Station, Baltimore",
        "lon": -76.6155,
        "lat": 39.307,
    }
    assert mcp.pick_place("Penn Station", [penn], [(-77.0074, 38.8978)]) == (penn, [])
    with pytest.raises(mcp.ToolError, match="no place found"):
        mcp.pick_place("Nowhere", [], [])


ASHBURN_METRO = (-77.491763, 39.004422)
LEESBURG_CLINIC = {
    "name": "Leesburg Sterling Family Medicine",
    "label": "Leesburg Sterling Family Medicine, Broadlands Marketplace, Ashburn",
    "lon": -77.50435,
    "lat": 39.00852,
    "kind": "house",
    "osm_key": "amenity",
}
LEESBURG_PIKE = {
    "name": "Leesburg Pike",
    "label": "Leesburg Pike, Sterling",
    "lon": -77.43,
    "lat": 38.99,
    "kind": "street",
    "osm_key": "highway",
}
LEESBURG = {
    "name": "Leesburg",
    "label": "Leesburg, Loudoun County, Virginia",
    "lon": -77.56456,
    "lat": 39.11545,
    "kind": "city",
    "osm_key": "place",
}


def test_a_town_named_as_typed_comes_before_nearer_streets_and_shops() -> None:
    """Routing hunt 4, G4-1: "Leesburg, VA" from Ashburn Metro was taken as a clinic 0.7 mi
    from the station, and "Urbana, MD" from Baker Park as Urbana Pike."""
    found = [LEESBURG_CLINIC, LEESBURG_PIKE, LEESBURG]
    chosen, _ = mcp.pick_place("Leesburg, VA", found, [ASHBURN_METRO])
    assert chosen is LEESBURG
    pike = {**LEESBURG_PIKE, "name": "Urbana Pike", "label": "Urbana Pike, Ballenger Creek"}
    pike.update(lon=-77.408, lat=39.39769)
    urbana = {**LEESBURG, "name": "Urbana", "label": "Urbana, Frederick County, Maryland"}
    urbana.update(lon=-77.3505, lat=39.3262)
    chosen, _ = mcp.pick_place("Urbana, MD", [pike, urbana], [(-77.42646, 39.41954)])
    assert chosen is urbana


def test_a_match_in_the_town_typed_after_the_comma_comes_first() -> None:
    """Routing hunt 4, G4-1: "Old Town Fairfax, Fairfax VA" from Reston Town Center was taken
    as the former Wiehle Town Hall in Reston; Old Town Hall, Fairfax was only listed."""
    wiehle = {
        "name": "Former Wiehle Town Hall",
        "label": "Former Wiehle Town Hall, Sunset Hills, Reston",
        "lon": -77.35138,
        "lat": 38.95674,
        "kind": "house",
    }
    old_town = {
        "name": "Old Town Hall",
        "label": "Old Town Hall, Fairfax, Virginia",
        "lon": -77.304977,
        "lat": 38.846085,
        "kind": "house",
    }
    chosen, others = mcp.pick_place(
        "Old Town Fairfax, Fairfax VA", [wiehle, old_town], [(-77.36088, 38.95226)]
    )
    assert chosen is old_town and others == [wiehle]


def _found(name: str, label: str, lon: float, lat: float, kind: str = "house") -> dict:
    return {"name": name, "label": label, "lon": lon, "lat": lat, "kind": kind}


HADDONFIELD = (-75.037671, 39.891502)


def test_a_town_typed_with_its_state_is_taken_however_far() -> None:
    """The place search's own answers (2026-12-27): "Absecon, NJ" from Haddonfield was taken as a
    street in East Greenwich Township, and "Haddonfield, NJ" from Absecon was asked back."""
    town = _found("Absecon", "Absecon, Atlantic, New Jersey", -74.495708, 39.42845, "city")
    office = _found("Absecon", "Absecon, Atlantic, New Jersey", -74.501592, 39.423972)
    court = _found(
        "Absecon Court",
        "Absecon Court, East Greenwich Township, Gloucester",
        -75.230663,
        39.814515,
        "street",
    )
    for text in ("Absecon, NJ", "Absecon NJ", "absecon, new jersey"):
        chosen, others = mcp.pick_place(text, [town, office, court], [HADDONFIELD])
        assert chosen is town and others == [court], text
    # With no state, or another's, it may be the street near the route.
    for text in ("Absecon", "Absecon, PA"):
        assert mcp.pick_place(text, [town, office, court], [HADDONFIELD])[0] is court, text
    home = _found("Haddonfield", "Haddonfield, Camden, New Jersey", *HADDONFIELD, "city")
    road = _found(
        "Haddonfield Berlin Road",
        "Haddonfield Berlin Road, Voorhees Township, Camden",
        -74.946298,
        39.815916,
        "street",
    )
    assert mcp.pick_place("Haddonfield, NJ", [home, road], [(-74.5016, 39.424)])[0] is home
    # West Virginia is not Virginia.
    there = _found("Union", "Union, Monroe, West Virginia", -80.54, 37.59, "city")
    assert mcp.named_town("Union, WV", [there]) == [there]
    assert mcp.named_town("Union, VA", [there]) == []


def test_the_place_named_every_word_typed_comes_before_a_nearer_one_named_some() -> None:
    """ "Fredericksburg Amtrak Station" on a trip to Crystal City was the Amtrak Police in DC."""
    station = _found(
        "Fredericksburg Amtrak",
        "Fredericksburg Amtrak, Battlefield Industrial Park, Darbytown",
        -77.456933,
        38.298433,
    )
    police = _found("Amtrak Police", "Amtrak Police, Near Northeast, NoMa", -77.006575, 38.898252)
    crystal_city = [(-77.0502, 38.8462)]
    chosen, others = mcp.pick_place(
        "Fredericksburg Amtrak Station", [station, police], crystal_city
    )
    assert chosen is station and others == [police]
    assert mcp.pick_place("Amtrak Station", [station, police], crystal_city)[0] is police


def test_a_station_asked_for_is_taken_ahead_of_the_town_named_the_same() -> None:
    tag = {"osm_key": "railway", "osm_value": "station"}
    town = _found("Exton", "Exton, West Whiteland Township, Chester", -75.6208, 40.029, "district")
    station = {**_found("Exton", "Exton, Chester, Pennsylvania", -75.6217, 40.0193), **tag}
    place = _found("Station Place", "Station Place, Exton", -75.6039, 40.0114, "street")
    for text in ("Exton, PA station", "Exton train station", "Exton SEPTA"):
        chosen, _ = mcp.pick_place(text, [town, place, station], [(-75.6, 40.0)])
        assert chosen is station, text
    assert mcp.pick_place("Exton, PA", [town, station], [(-75.6, 40.0)])[0] is town
    for text in (
        "Exton Police Station",
        "Exton Station Road",
        "Exton Metro Bakery",
        "Cafe, Exton Station",
        "Exton, NJ station",
    ):
        assert mcp.asked_stations(text, [station]) == [], text
    # From far off too, where only a street with some of the words is near.
    road = _found("Station Road", "Station Road, Laurel", -76.85, 39.1, "street")
    assert mcp.pick_place("Exton station", [road, station], [(-76.85, 39.1)])[0] is station


def test_a_near_place_in_the_town_typed_is_not_left_for_one_far_off() -> None:
    laurel, olney = [(-76.8483, 39.0993)], [(-77.0669, 39.1532)]
    near = _found("Safeway", "Safeway, Laurel, Prince George's", -76.86, 39.09)
    far = _found("Safeway Laurel Fuel Station", "Safeway Laurel Fuel Station, Seaford", -75.6, 38.6)
    assert mcp.pick_place("Safeway, Laurel, MD", [near, far], laurel)[0] is near
    # A neighborhood's label often stops at its county.
    here = _found("Greenwood", "Greenwood, Olney, Montgomery", -77.07, 39.16, "district")
    there = _found("Greenwood", "Greenwood, Baltimore, Maryland", -76.4, 39.4, "district")
    assert mcp.pick_place("Greenwood, MD", [here, there], olney)[0] is here
    # Named in full, but in another state than typed.
    away = _found("Oak Hill Market", "Oak Hill Market, Fayette, West Virginia", -81.1, 37.9)
    assert mcp.named_in_full("Oak Hill Market, VA", [away]) == []


def test_a_town_that_is_found_nearest_is_still_taken() -> None:
    """The control: "Laurel, MD" from Columbia Mall, the town first in the search."""
    laurel = {**LEESBURG, "name": "Laurel", "label": "Laurel, Prince George's County, Maryland"}
    laurel.update(lon=-76.8483, lat=39.0993)
    mall = {**LEESBURG_CLINIC, "name": "Laurel Mall", "label": "Laurel Mall, Laurel"}
    mall.update(lon=-76.83, lat=39.09)
    road = {**LEESBURG_PIKE, "name": "Laurel Fort Meade Road", "label": "Laurel Fort Meade Road"}
    road.update(lon=-76.78, lat=39.11)
    chosen, _ = mcp.pick_place("Laurel, MD", [laurel, mall, road], [(-76.8614, 39.2156)])
    assert chosen is laurel


class _Places:
    """A site whose place search knows two Moore Roads and records where it searched."""

    base = "http://stand-in"

    def __init__(self):
        self.near = []
        self.routes = []

    def geocode(self, query, near=None):
        self.near.append(near)
        return [CENTREVILLE, BOYDS]

    def route(self, body):
        self.routes.append(body)
        line = [list(p) for p in body["points"]]
        return {"geometry": {"coordinates": line}, "distance_m": 1000.0 * len(self.routes)}

    def share(self, body):
        raise mcp.ToolError("not kept")


def test_plan_route_searches_a_name_near_the_points_given_as_coordinates() -> None:
    places = _Places()
    server = mcp.Server(lambda: places, mcp.load_stations(), out_dir=Path("."))
    out = server.call(
        "plan_route",
        {"points": [list(LEWIS_ORCHARDS), "Moore Road", "Shady Grove Metro"], "via_points": [1]},
    )
    # Searched around the point before it; Shady Grove Metro is a station, never searched. (Said
    # as a station: since the 2026-11-08 hunt, G2, a bare "Shady Grove" is searched first.)
    assert places.near == [LEWIS_ORCHARDS]
    taken = out["points_taken_as"]
    moore = next(t for t in taken if t["asked"] == "Moore Road")
    assert moore["taken_as"] == "Moore Road, Boyds, MD"
    assert moore["also_matches"][0]["label"] == "Moore Road, Centreville, VA"
    assert places.routes[0]["points"][1] == [-77.3703, 39.1785]


def test_a_via_reached_by_an_out_and_back_is_moved_and_planned_again(monkeypatch) -> None:
    places = _Places()
    server = mcp.Server(lambda: places, [], out_dir=Path("."))
    moved = {"done": False}

    def once(plan):
        if moved["done"]:
            return None
        moved["done"] = True
        return [plan.points[0], (-77.3, 39.1), plan.points[-1]], [1], 1

    monkeypatch.setattr(mcp, "without_spurs", once)
    out = server.call(
        "plan_route", {"points": [[-77.4, 39.1], [-77.3, 39.2], [-77.2, 39.1]], "via_points": [1]}
    )
    # The second plan is longer in this stand-in, so the first is kept and nothing is said.
    assert len(places.routes) == 2
    assert not any("out-and-back" in note for note in out.get("notes", []))
    places.routes.clear()
    moved["done"] = False
    places.route = lambda body: {
        "geometry": {"coordinates": [list(p) for p in body["points"]]},
        "distance_m": 2000.0 if body["points"][1] == [-77.3, 39.2] else 1500.0,
    }
    out = server.call(
        "plan_route", {"points": [[-77.4, 39.1], [-77.3, 39.2], [-77.2, 39.1]], "via_points": [1]}
    )
    assert out["points"][1] == [-77.3, 39.1]
    assert any("out-and-back" in note for note in out["notes"])
    moved["done"] = False
    out = server.call(
        "plan_route",
        {
            "points": [[-77.4, 39.1], [-77.3, 39.2], [-77.2, 39.1]],
            "via_points": [1],
            "trim_spurs": False,
        },
    )
    assert out["points"][1] == [-77.3, 39.2]


def test_a_draft_planned_without_trimming_is_revised_without_it(monkeypatch) -> None:
    places = _Places()
    places.route = lambda body: {
        "geometry": {"coordinates": [list(p) for p in body["points"]]},
        "distance_m": 2000.0 if body["points"][1] == [-77.3, 39.2] else 1500.0,
    }
    server = mcp.Server(lambda: places, [], out_dir=Path("."))
    monkeypatch.setattr(
        mcp,
        "without_spurs",
        lambda plan: ([plan.points[0], (-77.3, 39.1), plan.points[-1]], [1], 1),
    )
    first = server.call(
        "plan_route",
        {
            "points": [[-77.4, 39.1], [-77.3, 39.2], [-77.2, 39.1]],
            "via_points": [1],
            "trim_spurs": False,
        },
    )
    revised = server.call("revise_route", {"draft_id": first["draft_id"], "stress": 90})
    assert revised["points"][1] == [-77.3, 39.2]
    trimmed = server.call("revise_route", {"draft_id": first["draft_id"], "trim_spurs": True})
    assert trimmed["points"][1] == [-77.3, 39.1]
    assert any("point 1 from [-77.3, 39.2] to [-77.3, 39.1]" in n for n in trimmed["notes"])


def test_when_every_point_is_a_name_the_first_is_searched_again_near_the_others() -> None:
    places = _Places()
    server = mcp.Server(lambda: places, [], out_dir=Path("."))
    lewis = {"name": "Lewis Orchards", "label": "Lewis Orchards, Dickerson, MD"}
    lewis.update(lon=LEWIS_ORCHARDS[0], lat=LEWIS_ORCHARDS[1])
    places.geocode = lambda query, near=None: (
        [CENTREVILLE, BOYDS] if query == "Moore Road" else [lewis]
    )
    out = server.call("plan_route", {"points": ["Moore Road", "Lewis Orchards"]})
    moore = next(t for t in out["points_taken_as"] if t["asked"] == "Moore Road")
    assert moore["taken_as"] == "Moore Road, Boyds, MD"
    assert moore["why"] == "the match nearest the route's other points"
    assert len(out["points_taken_as"]) == 2


def test_scenic_roads_near_asks_the_site_within_its_reach() -> None:
    places = _Places()
    asked = []

    def scenic_roads(near, miles, designation=""):
        asked.append((near, miles, designation))
        return [
            {"road": "Moore Road", "designation": "Exceptional Rustic Road (Montgomery County)"}
        ]

    places.scenic_roads = scenic_roads
    server = mcp.Server(lambda: places, [], out_dir=Path("."))
    out = server.call(
        "scenic_roads_near",
        {"near": list(LEWIS_ORCHARDS), "within_miles": 40, "designation": "rustic"},
    )
    assert asked == [(LEWIS_ORCHARDS, 15.0, "rustic")]
    assert [r["road"] for r in out["roads"]] == ["Moore Road"]


def test_scenic_roads_near_keeps_mostly_calm_roads_with_max_lts() -> None:
    places = _Places()
    places.scenic_roads = lambda near, miles, designation="": [
        {"road": "Calm Road", "lts_miles": {"LTS 2": 3.0, "LTS 3": 1.0}},
        {"road": "Half Road", "lts_miles": {"LTS 2": 1.0, "LTS 4": 1.0}},
        {"road": "Busy Road", "lts_miles": {"LTS 2": 0.5, "LTS 4": 2.0, "Avoid": 0.5}},
        {"road": "No Levels", "lts_miles": {}},
    ]
    server = mcp.Server(lambda: places, [], out_dir=Path("."))
    out = server.call("scenic_roads_near", {"near": list(LEWIS_ORCHARDS), "max_lts": 2})
    assert [r["road"] for r in out["roads"]] == ["Calm Road", "Half Road"]
    every = server.call("scenic_roads_near", {"near": list(LEWIS_ORCHARDS)})
    assert len(every["roads"]) == 4


# --- Interval training ------------------------------------------------------------------------


def _interval_answer(miles, events=(), grades=None, entries=None, loop=False):
    """A straight east route `miles` long, with junction events and a profile every 0.1 mi."""
    samples = [round(k * 0.1 * MI) for k in range(int(miles * 10) + 1)]
    grades = grades or (lambda mile: 0.0)
    heights, height = [], 100.0
    for k, m in enumerate(samples):
        if k:
            height += grades(m / MI) / 100 * 0.1 * MI
        heights.append(height)
    answer = answer_of(entries or [stretch("Beach Drive", 0.0, miles, 1)])
    answer["junctions_debug"] = [
        {"m": round(mile * MI), "control": control, "crossed_tier": tier}
        for mile, control, tier in events
    ]
    answer["profile"] = {
        "m": samples,
        "grade_pct": [grades(m / MI) for m in samples],
        "elevation_m": heights,
    }
    line = [at(0.0), at(miles / 3), at(miles / 6, miles / 3), at(0.0)]  # round a triangle
    answer["geometry"] = {"coordinates": line if loop else [at(0.0), at(miles / 2), at(miles)]}
    return answer


def test_efforts_go_where_nothing_breaks_them() -> None:
    # 6 mi: a stop sign at 1.0, a signal at 4.0. At 18 mph an effort is 1.5 mi.
    answer = _interval_answer(6.0, [(1.0, "stop", 2), (4.0, "signal", 3), (2.0, "cross_stop", 2)])
    ask = {"on_minutes": 5, "off_minutes": 3, "sets": 5}
    out = mcp.interval_check(answer, ask, mcp._roads_between(answer))
    assert out["breaks"] == {"stop sign": 1, "signal": 1}
    efforts = [(e["from_mi"], e["to_mi"]) for e in out["efforts"]]
    # The cross street's stop sign is theirs, not the rider's: the effort runs through it.
    # Started late enough, the first effort's rest ends just past the signal for a second.
    assert efforts[0][1] <= 3.95 and efforts[1][0] == pytest.approx(4.05, abs=0.01)
    assert out["sets_in_one_session"] == 2 and "lap" not in out["efforts"][0]
    assert out["efforts"][1]["rest_min"] <= 3 * mcp.REST_SLACK
    assert out["longest_clear"][0]["roads"] == ["Beach Drive"]


def test_a_loop_is_ridden_again_until_the_sets_fit() -> None:
    answer = _interval_answer(3.3, loop=True)  # Hains Point: one long clear loop
    out = mcp.interval_check(answer, {"on_minutes": 5, "off_minutes": 3, "sets": 5})
    assert out["sets_in_one_session"] == 5
    assert out["efforts"][-1]["lap"] >= 3
    # Ridden out and back, the turn at the start breaks an effort that would run through it.
    assert all(e["rest_min"] == pytest.approx(3.0, abs=0.1) for e in out["efforts"][1:])
    through = [e for e in out["efforts"] if e.get("through_start")]
    assert through and all(e["to_mi"] < e["from_mi"] for e in through)
    assert all(0 <= e["from_mi"] < 3.3 and 0 < e["to_mi"] <= 3.3 for e in out["efforts"])
    # The same with a point every 10 m, as a real line has: still a loop.
    dense = []
    for p, q in itertools.pairwise(answer["geometry"]["coordinates"]):
        dense += [
            [p[0] + (q[0] - p[0]) * k / 180, p[1] + (q[1] - p[1]) * k / 180] for k in range(180)
        ]
    answer["geometry"]["coordinates"] = dense + [answer["geometry"]["coordinates"][-1]]
    assert mcp.interval_check(answer, {"sets": 5})["sets_in_one_session"] == 5
    assert (
        mcp.interval_check({"distance_m": 5000, "loop": True}, {"sets": 3})["sets_in_one_session"]
        == 3
    )


def test_an_out_and_back_s_turn_breaks_an_effort_and_each_lap_starts_at_its_start() -> None:
    answer = _interval_answer(2.15)
    answer["geometry"]["coordinates"] = [at(0.0), at(1.075), at(0.0)]
    out = mcp.interval_check(answer, {"sets": 5})
    assert out["sets_in_one_session"] == 5
    for e in out["efforts"]:
        assert 0 <= e["from_mi"] < e["to_mi"] <= 2.15 and "through_start" not in e


def test_descents_sharp_turns_and_lts_4_break_an_effort() -> None:
    entries = [
        stretch("Klingle Valley Trail", 0.0, 1.0, 1, "path"),
        {**stretch("Porter Street", 1.0, 1.5, 4), "turn": {"movement": "left"}},
        stretch("Quiet Street", 1.5, 3.0, 2),
    ]
    answer = _interval_answer(3.0, grades=lambda mile: -4.0 if mile > 2.0 else 0.0, entries=entries)
    out = mcp.interval_check(answer, {"on_minutes": 5})
    assert {"LTS 4 road", "sharp turn", "descent"} <= set(out["breaks"])
    assert out["sets_in_one_session"] == 0


def test_a_climb_is_a_repeat_ridden_up_for_the_effort_and_down_to_recover() -> None:
    # A 5% climb is slower: 5 minutes covers less than a mile, so a short hill holds it.
    answer = _interval_answer(1.2, grades=lambda mile: 5.0)
    out = mcp.interval_check(answer, {"on_minutes": 5, "off_minutes": 3, "sets": 5})
    repeat = out["repeats"][0]
    assert repeat["to_mi"] - repeat["from_mi"] < 1.0
    assert repeat["avg_grade_pct"] == pytest.approx(5.0, abs=0.5) and repeat["climb_ft"] > 200
    flat = mcp.interval_check(_interval_answer(1.2), {"on_minutes": 5})
    assert flat["repeats"] == []


def test_plan_route_reads_every_junction_for_intervals_and_a_revise_keeps_them() -> None:
    places = _Places()
    server = mcp.Server(lambda: places, [], out_dir=Path("."))
    out = server.call(
        "plan_route",
        {"points": [[-77.4, 39.1], [-77.3, 39.1]], "intervals": {"on_minutes": 5, "sets": 5}},
    )
    assert places.routes[-1]["debug_junctions"] is True
    assert out["intervals"]["asked"].startswith("5 x 5 min on")
    revised = server.call("revise_route", {"draft_id": out["draft_id"], "stress": 90})
    assert places.routes[-1]["debug_junctions"] is True and "intervals" in revised
    plain = server.call("revise_route", {"draft_id": out["draft_id"], "intervals": None})
    assert "debug_junctions" not in places.routes[-1] and "intervals" not in plain
    with pytest.raises(mcp.ToolError, match="intervals.sets"):
        server.call(
            "plan_route", {"points": [[-77.4, 39.1], [-77.3, 39.1]], "intervals": {"sets": 99}}
        )


def test_sets_far_apart_are_not_one_session() -> None:
    # Clear 2 mi stretches 8 mi apart, signals every half mile between: an effort fits in
    # each, but the rest between them would be half an hour.
    events = [(k / 2, "signal", 3) for k in range(60) if (k / 2) % 8 > 2.0]
    out = mcp.interval_check(_interval_answer(30.0, events), {"sets": 5})
    assert out["sets_in_one_session"] == 1
    assert out["longest_clear"][0]["effort_minutes"] > 5


def test_a_repeat_is_the_climbiest_window_and_needs_a_real_grade() -> None:
    # Flat for a mile, then 6% for a mile: the repeat starts on the climb, not the flat.
    answer = _interval_answer(2.0, grades=lambda mile: 6.0 if mile > 1.0 else 0.0)
    repeat = mcp.interval_check(answer, {"on_minutes": 5})["repeats"][0]
    assert repeat["from_mi"] >= 0.9 and repeat["avg_grade_pct"] > 4.5
    gentle = _interval_answer(2.0, grades=lambda mile: 1.0)
    assert mcp.interval_check(gentle, {"on_minutes": 5})["repeats"] == []


def test_a_trail_going_on_under_its_name_is_no_turn_and_a_bend_is_none() -> None:
    entries = [
        stretch("Metropolitan Branch Trail", 0.0, 1.0, 1, "path"),
        {
            **stretch("Metropolitan Branch Trail", 1.0, 2.0, 1, "path"),
            "turn": {"movement": "left"},
        },
        {**stretch("Fort Totten Trail", 2.0, 3.0, 1, "path"), "turn": {"shape": {"out": 30}}},
    ]
    out = mcp.interval_check(_interval_answer(3.0, entries=entries), {"on_minutes": 5})
    assert "sharp turn" not in out["breaks"]


def test_a_descent_is_read_from_the_heights_not_a_thinned_sample_grade() -> None:
    answer = _interval_answer(3.0)
    # A thinned profile keeps a window's steepest grade: one -8% sample on level ground.
    answer["profile"]["grade_pct"] = [-8.0] * len(answer["profile"]["m"])
    assert "descent" not in mcp.interval_check(answer, {"on_minutes": 5})["breaks"]


def test_intervals_asked_takes_defaults_and_refuses_words() -> None:
    assert mcp._intervals_asked({}) is not None
    assert mcp._intervals_asked(None) is None
    with pytest.raises(mcp.ToolError, match="intervals.sets"):
        mcp._intervals_asked({"sets": "five"})


def test_a_sharp_angle_on_one_trail_is_a_turn_and_starts_line_up_with_the_rests() -> None:
    entries = [
        stretch("Paint Branch Trail", 0.0, 1.5, 1, "path"),
        {
            **stretch("Paint Branch Trail", 1.5, 3.0, 1, "path"),
            "turn": {"movement": "left", "shape": {"out": -96}},
        },
    ]
    out = mcp.interval_check(_interval_answer(3.0, entries=entries), {"on_minutes": 5})
    assert out["breaks"] == {"sharp turn": 1}
    # Starting late in the first stretch lines the second effort up after a 3-minute rest.
    signals = [(m, "signal", 3) for m in (3.1, 3.3, 3.5, 3.7)]
    two = mcp.interval_check(_interval_answer(6.0, signals), {"sets": 2})
    assert two["sets_in_one_session"] == 2


def test_rolling_ground_is_no_hill_repeat() -> None:
    answer = _interval_answer(3.0)
    answer["profile"]["elevation_m"] = [
        100.0 + 4.0 * (k % 2) for k in range(len(answer["profile"]["m"]))
    ]
    assert mcp.interval_check(answer, {"on_minutes": 5})["repeats"] == []


# --- Climbs near a point -----------------------------------------------------------------------


def _climb(name, miles, grade, **extra):
    return {
        "id": name[:4],
        "name": name,
        "category": "5",
        "miles": miles,
        "gain_ft": round(miles * grade / 100 * 5280),
        "grade_pct": grade,
        "foot": at(0.0),
        "summit": at(miles),
        "through": [at(miles / 2)],
        "surface": "road",
        "busy": False,
        "away_mi": 0.5,
        **extra,
    }


def test_climbs_near_lists_the_steep_ones_long_enough_and_checks_them() -> None:
    places = _Places()
    asked = []

    def climbs_near(near, miles, **filters):
        asked.append(filters)
        return [
            _climb("Gentle Road", 2.0, 2.0),
            _climb("Short Street", 0.2, 9.0),
            _climb("Steep Hill", 0.9, 7.0),
        ]

    places.climbs_near = climbs_near
    # Up Steep Hill: a stop sign 0.2 mi up leaves 0.65 mi clear, under 5 minutes at 7%.
    up = _interval_answer(0.9, [(0.2, "stop", 2)], grades=lambda mile: 7.0)
    places.route = lambda body: (places.routes.append(body), up)[1]
    server = mcp.Server(lambda: places, [], out_dir=Path("."))
    out = server.call("climbs_near", {"near": [-77.05, 38.94], "on_minutes": 5})
    # The site is asked for paved, quiet climbs long enough, steepest first, before its cut.
    assert asked[0]["paved_only"] and asked[0]["quiet_only"] and asked[0]["steepest"]
    assert asked[0]["on_minutes"] == 5 and asked[0]["pace_mph"] == 18
    # The short one cannot hold 5 minutes; steepest first.
    assert [c["name"] for c in out["climbs"]] == ["Steep Hill", "Gentle Road"]
    assert out["climbs"][0]["effort_minutes"] > 5 and out["checked"] == 2
    body = places.routes[0]
    assert body["points"][0] == at(0.0) and body["via_points"] == [1]
    assert body["debug_junctions"] is True and "stress" not in body
    steep = out["climbs"][0]["clear"]
    assert steep["checked"] and not steep["effort_fits"] and steep["breaks"] == {"stop sign": 1}
    assert steep["longest_clear_minutes"] < 5
    # Gentle Road's plan (0.9 mi) is not its 2 mi: off the climb, said so.
    assert out["climbs"][1]["clear"]["checked"] is False
    listed = server.call("climbs_near", {"near": [-77.05, 38.94], "include_busy": True})
    assert asked[-1]["quiet_only"] is False and listed["checked"] == 0
    with pytest.raises(mcp.ToolError, match="pace_mph"):
        server.call("climbs_near", {"near": [-77.05, 38.94], "pace_mph": -10})


def test_intervals_near_lists_quiet_paved_stretches_long_enough() -> None:
    places = _Places()
    asked = []

    def intervals_near(near, miles, **filters):
        asked.append(filters)
        flat = {"miles": 2.0, "grade_pct": 0.1, "both_ways": True}
        up = {"miles": 1.0, "grade_pct": 4.0, "both_ways": False, "bollards": 2}
        short = {"miles": 1.0, "grade_pct": 0.0, "both_ways": True}
        return [{"name": n, **row} for n, row in (("Flat", flat), ("Up", up), ("Short", short))]

    places.intervals_near = intervals_near
    server = mcp.Server(lambda: places, [], out_dir=Path("."))
    out = server.call("intervals_near", {"near": [-77.05, 38.94], "on_minutes": 4})
    assert asked[0] == {"paved_only": True, "quiet_only": True, "longest": True}
    # 1 mi flat at 18 mph is 3.3 minutes; 1 mi up 4% is slower, so it holds 4 minutes.
    assert [s["name"] for s in out["intervals"]] == ["Flat", "Up"]
    assert out["intervals"][0]["effort_minutes"] == pytest.approx(6.7, abs=0.1)
    server.call("intervals_near", {"near": [-77.05, 38.94], "include_busy": True})
    assert asked[-1]["quiet_only"] is False and "longest" not in asked[-1]
    # Bollards are returned, and left out only where asked (the owner, 2026-11-18: "so people
    # can choose. It's really situationally dependent").
    assert out["intervals"][1]["bollards"] == 2
    quick = server.call("intervals_near", {"near": [-77.05, 38.94], "no_bollards": True})
    assert "Up" not in [s["name"] for s in quick["intervals"]]
    # Asked of the site, so its cut of 25 keeps clear stretches a little further away.
    assert asked[-1]["no_bollards"] is True
    with pytest.raises(mcp.ToolError, match="on_minutes"):
        server.call("intervals_near", {"near": [-77.05, 38.94], "on_minutes": 90})


def test_survey_spots_near_lists_spots_with_points_for_a_plan() -> None:
    places = _Places()
    asked = []

    def survey_spots_near(near, miles):
        asked.append((near, miles))
        return [{"id": "s101", "road": "Ohio Drive Southwest", "lon": -77.03, "lat": 38.87}]

    places.survey_spots_near = survey_spots_near
    server = mcp.Server(lambda: places, [], out_dir=Path("."))
    out = server.call("survey_spots_near", {"near": [-77.05, 38.94], "within_miles": 40})
    assert asked == [((-77.05, 38.94), 15.0)], "the search is capped at 15 mi"
    assert out["spots"] == [
        {"id": "s101", "road": "Ohio Drive Southwest", "point": [-77.03, 38.87]}
    ]


def test_climb_minutes_slow_with_the_grade() -> None:
    assert mcp.climb_minutes(1.5, 0.0, 18) == pytest.approx(5.0)
    assert mcp.climb_minutes(0.75, 5.0, 18) == pytest.approx(4.0, abs=0.1)


# --- Checkpoint order ----------------------------------------------------------------------------


def test_the_best_order_is_the_shortest_round_the_checkpoints() -> None:
    import random

    rng = random.Random(7)
    points = [at(rng.uniform(0, 5), rng.uniform(0, 5)) for _ in range(9)]
    best = mcp.best_orders(points, tries=1)[0]
    middle = range(1, len(points) - 1)
    shortest = min(
        ([0, *p, len(points) - 1] for p in itertools.permutations(middle)),
        key=lambda order: mcp._round_mi(points, order),
    )
    assert mcp._round_mi(points, best) == pytest.approx(mcp._round_mi(points, shortest))
    orders = mcp.best_orders(points)
    assert len(orders) == 3 and len({tuple(o) for o in orders}) == 3
    assert all(o[0] == 0 and o[-1] == len(points) - 1 for o in orders)
    assert all(sorted(o) == list(range(len(points))) for o in orders)
    # Past the exact search: nearest neighbour and 2-opt, still every checkpoint once.
    many = [at(rng.uniform(0, 5), rng.uniform(0, 5)) for _ in range(20)]
    (order,) = mcp.best_orders(many, tries=1)
    assert sorted(order) == list(range(20)) and order[0] == 0 and order[-1] == 19


def test_best_order_takes_at_most_the_sites_stop_order_points() -> None:
    """The site's Best order ceiling (core/api.py STOP_ORDER_MAX_POINTS): 200 points took 30 s
    of CPU in the 2-opt (the v0.28.0 release review). Refused at once, before any plan."""
    from core import api

    assert mcp.STOP_ORDER_MAX_POINTS == api.STOP_ORDER_MAX_POINTS
    places = _Places()
    server = mcp.Server(lambda: places, [], out_dir=Path("."))
    points = [at(i * 0.1) for i in range(mcp.STOP_ORDER_MAX_POINTS + 1)]
    with pytest.raises(mcp.ToolError, match="at most 25 points"):
        server.call("plan_route", {"points": points, "best_order": True})
    assert places.routes == []
    assert len(mcp.best_orders(points[:-1], tries=1)[0]) == mcp.STOP_ORDER_MAX_POINTS


def test_plan_route_rides_the_checkpoints_in_the_quickest_order() -> None:
    places = _Places()
    # A row east: the start at 0, the finish at 4, checkpoints given 3, 1, 2.
    points = [at(0.0), at(3.0), at(1.0), at(2.0), at(4.0)]
    timed = []

    def route(body):
        places.routes.append(body)
        line = [list(p) for p in body["points"]]
        # The straight-line best (1, 2, 3) is slow (a river, say); the next is quicker.
        slow = line == [at(0.0), at(1.0), at(2.0), at(3.0), at(4.0)]
        timed.append(slow)
        return {
            "geometry": {"coordinates": line},
            "distance_m": 6000.0,
            "duration_s": 3000.0 if slow else 1500.0,
        }

    places.route = route
    server = mcp.Server(lambda: places, [], out_dir=Path("."))
    out = server.call("plan_route", {"points": points, "best_order": True, "trim_spurs": False})
    assert timed[0] is True and len(timed) == 3  # three orders tried, the quickest kept as is
    kept = places.routes[-1]["points"]
    assert kept[0] == at(0.0) and kept[-1] == at(4.0) and kept != places.routes[0]["points"]
    assert [row["point_given"] for row in out["checkpoint_order"]][0] == 0
    with pytest.raises(mcp.ToolError, match="via_points"):
        server.call("plan_route", {"points": points, "best_order": True, "via_points": [1]})
    with pytest.raises(mcp.ToolError, match="start again as the last point"):
        server.call("plan_route", {"points": points, "best_order": True, "loop": True})


def test_a_round_trip_s_start_is_stop_0_in_the_checkpoint_order() -> None:
    """The round 4 hunt, L4-7: with the start given again as the finish, both rows were numbered
    by the last point at that place, so the start read as the last stop."""
    places = _Places()
    points = [at(0.0), at(3.0), at(1.0), at(2.0), at(0.0)]

    def route(body):
        places.routes.append(body)
        line = [list(p) for p in body["points"]]
        return {"geometry": {"coordinates": line}, "distance_m": 6000.0, "duration_s": 1500.0}

    places.route = route
    server = mcp.Server(lambda: places, [], out_dir=Path("."))
    out = server.call("plan_route", {"points": points, "best_order": True, "trim_spurs": False})
    order = out["checkpoint_order"]
    assert order[0]["stop"] == 0 and order[-1]["stop"] == 4
    assert [row["stop"] for row in order] == [0, 1, 2, 3, 4]


def test_a_failed_later_try_keeps_the_orders_already_planned() -> None:
    places = _Places()
    points = [at(0.0), at(3.0), at(1.0), at(2.0), at(4.0)]
    calls = []

    def route(body):
        calls.append(body)
        if len(calls) == 2:
            raise mcp.ToolError("the site is busy")
        line = [list(p) for p in body["points"]]
        return {"geometry": {"coordinates": line}, "distance_m": 6000.0, "duration_s": 1500.0}

    places.route = route
    server = mcp.Server(lambda: places, [], out_dir=Path("."))
    out = server.call("plan_route", {"points": points, "best_order": True, "trim_spurs": False})
    assert len(calls) == 2 and out["draft_id"]
    assert any("a later try failed" in note for note in out.get("notes", []))


def test_no_more_orders_are_tried_than_time_allows(monkeypatch) -> None:
    places = _Places()
    points = [at(0.0), at(3.0), at(1.0), at(2.0), at(4.0)]
    clock = {"now": 0.0}
    monkeypatch.setattr(mcp.time, "monotonic", lambda: clock["now"])

    def route(body):
        clock["now"] += 30.0  # each plan takes 30 s
        places.routes.append(body)
        line = [list(p) for p in body["points"]]
        return {"geometry": {"coordinates": line}, "distance_m": 6000.0, "duration_s": 1500.0}

    places.route = route
    server = mcp.Server(lambda: places, [], out_dir=Path("."))
    call = mcp.Call(deadline=55.0)
    plan, ordered = server._best_order(call, points, [], "default", {}, None, [])
    assert len(places.routes) == 1 and "no time to try more" in ordered["note"]
    assert plan.answer["duration_s"] == 1500.0


# --- Closures --------------------------------------------------------------------------------
#
# The owner, 2026-10-25 (Lake Frank): "make sure that the MCP server has access to the closure
# list". A connector route ran along the closed Lakeside Trail to reach a via point only that
# trail goes past; the site's answer said so, the summary did not.

LAKE_FRANK = "https://montgomeryparks.org/lake-frank"


def closure(
    part, effect, from_mi=None, to_mi=None, title="Lakeside Trail: closed", line=None, pk=4
):
    return {
        "id": f"reviewer-{pk}-{part}",
        "source": "reviewer",
        "source_name": "Confirmed by a RouteMaker reviewer",
        "url": LAKE_FRANK,
        "kind": "closed",
        "title": title,
        "when_text": "Closed through Dec 20",
        "effect": effect,
        "effect_text": "On your route" if effect == "on_route" else "No effect on your route",
        "delay_s": None,
        "from_m": None if from_mi is None else round(from_mi * MI),
        "to_m": None if to_mi is None else round(to_mi * MI),
        "point": at(0.0),
        "line": line or [at(0.0), at(0.1)],
    }


def _closure_plan(rows, via_mi):
    line = [at(x / 10) for x in range(31)]
    answer = {
        "distance_m": 3.0 * MI,
        "geometry": {"coordinates": line},
        "leg_ends": [round(via_mi * 10), 30],
        "work_zones": {"closures": rows},
    }
    return mcp.Plan(
        [tuple(line[0]), tuple(at(via_mi, 0.1)), tuple(line[-1])], [1], "default", answer, None, {}
    )


def test_closures_on_the_route_are_said_one_row_each() -> None:
    rows = [
        closure(0, "on_route", 1.0, 1.4),
        closure(1, "on_route", 1.4, 1.8),
        closure(2, "none"),
        closure(0, "routed_round", title="Connector: closed", pk=3),
    ]
    out = mcp.route_details(_closure_plan(rows, via_mi=1.5))
    # The two ways of one closure are one row, from its first mile to its last.
    on, round_ = out["closures"]
    assert on["what"] == "Lakeside Trail: closed" and on["effect"] == "on_route"
    assert (on["from_mi"], on["to_mi"]) == (1.0, 1.8) and on["url"] == LAKE_FRANK
    assert round_["effect"] == "routed_round"
    # The via point is reached on the closed stretch: named, so it can be moved.
    assert "point 1 (Lakeside Trail: closed, Closed through Dec 20)" in out["closure_warning"]


def test_a_closure_ridden_in_two_stretches_names_a_point_on_the_second() -> None:
    """The site's closure row carries the first stretch only; its `on_route` rows carry each."""
    row = closure(0, "on_route", 0.2, 0.4)
    plan = _closure_plan([row], via_mi=2.5)
    plan.answer["work_zones"]["on_route"] = [
        {"id": row["id"], "from_m": round(a * MI), "to_m": round(b * MI)}
        for a, b in ((0.2, 0.4), (2.4, 2.6))
    ]
    out = mcp.route_closures(plan)
    (said,) = out["closures"]
    assert (said["from_mi"], said["to_mi"]) == (0.2, 2.6)
    # The open road between them is not said to be closed.
    assert said["stretches_mi"] == [[0.2, 0.4], [2.4, 2.6]]
    assert "point 1 (Lakeside Trail: closed" in out["closure_warning"]
    between = _closure_plan([row], via_mi=1.5)
    between.answer["work_zones"]["on_route"] = plan.answer["work_zones"]["on_route"]
    assert "point 1" not in mcp.route_closures(between)["closure_warning"]


def test_a_route_through_a_closure_with_no_point_on_it_still_warns() -> None:
    out = mcp.route_closures(_closure_plan([closure(0, "on_route", 2.0, 2.5)], via_mi=1.0))
    assert "no way round" in out["closure_warning"] and "point 1" not in out["closure_warning"]


def test_a_run_through_a_closure_silent_on_foot_is_not_said_to_have_no_way_round() -> None:
    # Routing hunt 4, C4-1: a run or walk is not routed round a closure whose source does not
    # say people on foot are kept out, so the router never looked for a way round.
    row = closure(0, "on_route", 2.0, 2.5)
    row["effect_text"] = (
        "On your route: closed to traffic; the source does not say whether people on foot can pass."
    )
    words = mcp.route_closures(_closure_plan([row], via_mi=1.0))["closure_warning"]
    assert "no way round" not in words
    assert "people on foot may pass Lakeside Trail: closed" in words
    assert "not routed round it" in words
    # Beside a closure the router did try to avoid, both are said.
    rows = [row, closure(1, "on_route", 2.6, 2.8, title="Connector: closed", pk=3)]
    words = mcp.route_closures(_closure_plan(rows, via_mi=1.0))["closure_warning"]
    assert "no way round" in words and "not routed round it" in words


def test_no_closures_said_when_none_touch_the_route() -> None:
    assert mcp.route_closures(_closure_plan([closure(0, "none")], via_mi=1.0)) == {}
    plan = _closure_plan([], via_mi=1.0)
    plan.answer.pop("work_zones")
    assert mcp.route_closures(plan) == {}


def test_a_park_notice_on_the_route_is_said_with_no_closure() -> None:
    # A deer-management closure at the ride's time (v0.12.3): a notice, never routed round.
    plan = _closure_plan([], via_mi=1.0)
    plan.answer["work_zones"]["notices"] = [
        {
            "id": "deer-rocr-deer-2026-12-01",
            "source": "nps_deer",
            "source_name": "NPS, Rock Creek Park deer management",
            "title": "Beach Dr, Bingham Dr and Sherrill Dr may close to bikes at night",
            "text": "Deer management: these car-free roads may be closed to bikes and walkers.",
            "url": "https://www.nps.gov/rocr/",
            "area": "rocr-deer",
            "area_name": "Rock Creek Park",
            "point": at(0.5),
            "category": "Deer management",
            "when_text": "today 6:45 pm to tomorrow 4 am",
        }
    ]
    out = mcp.route_closures(plan)
    [said] = out["check_before_you_go"]
    assert said["where"] == "Rock Creek Park" and said["when"] == "today 6:45 pm to tomorrow 4 am"
    assert said["url"] == "https://www.nps.gov/rocr/"
    assert out["closures"] == [] and "closure_warning" not in out


def test_permits_and_planned_work_along_the_route_are_said_with_their_source() -> None:
    """The owner, 2026-11-02: "let it also return the link or citation to where the closures
    would or could be". A permit is never routed round, so it is said, not avoided. The site
    lists them as on its map round the route, with no miles: they are placed by their lines."""

    def possible(pk, source, line=None, point=None, kind="closed", title="work"):
        return {
            **closure(0, "possible", title=title, line=line or [], pk=pk),
            "id": f"{source}-{pk}",
            "source": source,
            "source_name": f"{source} source",
            "url": f"https://{source}.example/{pk}",
            "kind": kind,
            "point": point or (line or [None])[0],
            "line": line or [],
            "from_m": None,
            "to_m": None,
        }

    permit = possible(
        123, "dc", line=[at(2.0), at(2.2)], kind="lane", title="15th St NW: bike lane occupied"
    )
    one_block_off = possible(456, "dc", line=[at(1.0, 0.1), at(1.2, 0.1)])  # ~160 m north
    planned = possible(7, "dcwater", point=at(0.4, 0.005), title="DC Water main work")
    out = mcp.route_closures(_closure_plan([permit, one_block_off, planned], via_mi=1.0))
    first, second = out["potential_closures"]
    assert (first["what"], first["from_mi"], first["to_mi"]) == ("DC Water main work", 0.4, 0.4)
    assert first["closes"] == "road" and first["url"] == "https://dcwater.example/7"
    assert first["source"] == "dcwater source"
    assert (second["from_mi"], second["to_mi"], second["closes"]) == (2.0, 2.2, "bike lane")
    assert second["url"] == "https://dc.example/123" and "effect" not in second
    assert "not planned round" in out["potential_closures_note"]
    # A permit is never a closure the route rides through: no warning, and no closures row.
    assert out["closures"] == [] and "closure_warning" not in out


def test_potential_closures_off_the_route_are_not_said() -> None:
    row = {
        **closure(0, "possible", line=[at(1.0, 0.2), at(1.5, 0.2)], pk=3),
        "id": "protrack-3",
        "source": "protrack",
    }
    assert mcp.route_closures(_closure_plan([row], via_mi=1.0)) == {}


def test_closures_near_lists_each_closure_once_nearest_first() -> None:
    asked = []

    class Site:
        base = "http://stand-in"

        def closures_map(self, box, permits):
            asked.append((box, permits))
            return [
                closure(0, "none", line=[at(0.5), at(0.6)]),
                closure(1, "none", line=[at(0.6), at(0.8)]),
                closure(
                    0, "none", title="Connector: closed", line=[at(0.0, 0.2), at(0.0, 0.3)], pk=3
                ),
                closure(0, "none", title="Far away: closed", line=[at(5.0), at(5.1)], pk=5),
            ]

    server = mcp.Server(lambda: Site(), [], out_dir=Path("."))
    out = server.call("closures_near", {"near": at(0.0), "within_miles": 1})
    (west, south, east, north), permits = asked[0]
    assert west < ORIGIN[0] < east and south < ORIGIN[1] < north and permits is False
    assert [c["what"] for c in out["closures"]] == ["Connector: closed", "Lakeside Trail: closed"]
    lakeside = out["closures"][1]
    assert lakeside["away_mi"] == 0.5 and lakeside["miles"] == pytest.approx(0.3, abs=0.05)
    assert lakeside["url"] == LAKE_FRANK and "effect" not in lakeside
    server.call("closures_near", {"near": at(0.0), "include_permits": True})
    assert asked[-1][1] is True


def test_a_blocked_bike_lane_is_listed_but_not_warned_about() -> None:
    lane = {**closure(0, "on_route", 1.0, 1.2), "kind": "lane", "title": "Bike lane blocked"}
    out = mcp.route_closures(_closure_plan([lane], via_mi=1.1))
    assert out["closures"][0]["what"] == "Bike lane blocked" and "closure_warning" not in out


def test_closures_near_asks_for_a_view_the_site_takes() -> None:
    boxes = []

    class Site:
        base = "http://stand-in"

        def closures_map(self, box, permits):
            boxes.append(box)
            return []

    server = mcp.Server(lambda: Site(), [], out_dir=Path("."))
    for lat in (38.2, 39.72):
        server.call("closures_near", {"near": [-77.0, lat], "within_miles": 50})
    for west, south, east, north in boxes:
        assert east - west <= 0.4 and north - south <= 0.3


# --- A transit trip's later rides (routing hunt 4, X4-2) -----------------------------------------


def _transit_answer(later_spans):
    """A Bike + transit answer: a 0.1 mi ride to the station (the route line), Metro, and a
    1.2 mi ride from the exit station with `later_spans` (None: not routed)."""
    ride_m = 0.1 * MI
    later = {"mode": "ride", "to": None, "seconds": 480, "route_line": False}
    if later_spans is not None:
        later["stress_spans"] = later_spans
        later["distance_m"] = 1.2 * MI
    return {
        "distance_m": ride_m,
        "duration_s": 40,
        "stress_m": {"1": ride_m},
        "facility_m": {"path": ride_m},
        "transit": {
            "summary": "About 61 min door to door.",
            "steps": [
                {"mode": "ride", "to": "Silver Spring", "seconds": 40, "route_line": True},
                {"mode": "enter", "to": None, "seconds": 120, "route_line": False},
                {"mode": "metro", "to": "Naylor Road", "seconds": 2400, "route_line": False},
                {"mode": "exit", "to": None, "seconds": 120, "route_line": False},
                later,
            ],
        },
    }


def test_a_transit_trips_ride_from_the_exit_station_is_described() -> None:
    # Hunt 4, X4-2: the summary said 0.1 mi and no busy stretches, the ride of over a mile
    # from Naylor Road, LTS 4 on a third of it, nowhere.
    spans = [
        {"from_m": 0, "to_m": 1000, "tier": 2},
        {"from_m": 1000, "to_m": 1700, "tier": 4},
        {"from_m": 1700, "to_m": 2000, "tier": 1},
    ]
    out = mcp.summary(_transit_answer(spans))["transit"]
    (ride,) = out["later_rides"]
    assert ride["from"] == "Naylor Road" and ride["to"] == "the destination"
    assert ride["routed"] is True and ride["miles"] == pytest.approx(1.2)
    assert ride["traffic_stress"]["LTS 4"].startswith("35%")
    (busy,) = ride["busy_stretches"]
    assert busy["lts"] == 4 and busy["from_mi"] == pytest.approx(0.6)
    assert busy["miles"] == pytest.approx(0.42)
    assert out["ridden_mi"] == pytest.approx(1.3)
    assert out["figures_cover"] == mcp.LATER_RIDES_NOTE


def test_an_unrouted_later_ride_is_still_named_and_one_ride_says_nothing_more() -> None:
    out = mcp.summary(_transit_answer(None))["transit"]
    (ride,) = out["later_rides"]
    assert ride == {
        "mode": "ride",
        "from": "Naylor Road",
        "to": "the destination",
        "minutes": 8,
        "routed": False,
    }
    assert "ridden_mi" not in out
    answer = _transit_answer(None)
    answer["transit"]["steps"][-1]["mode"] = "walk"
    out = mcp.summary(answer)["transit"]
    assert "later_rides" not in out and "figures_cover" not in out


def test_a_trip_that_parks_the_bike_is_flagged_among_the_options() -> None:
    # The owner, 2026-12-24: a train that bars bikes "should be flagged", its trip still offered.
    answer = _transit_answer(None)
    note = "No bikes on this train: park yours at Paoli."
    answer["transit"]["options"] = [
        {"key": "ka1", "label": "Ride, SEPTA, walk", "minutes": 60, "parked_note": note},
        {"key": "direct", "label": "Ride the whole way", "minutes": 90, "parked_note": None},
    ]
    parked, direct = mcp.summary(answer)["transit"]["options"]
    assert parked["parked_note"] == note and "parked_note" not in direct


def test_blazed_ways_with_no_name_are_nameless_and_two_colors_are_two_trails() -> None:
    from routemaker import unnamed

    assert mcp.SHOWN_UNNAMED == unnamed.NAMES and set(unnamed.NAMES) <= set(mcp.NAMELESS)

    def blazed(a, b, color, name="Unnamed Trail"):
        return {**stretch(name, a, b, 1), "blaze": color}

    def rows(*entries):
        found = mcp.road_list(answer_of(list(entries)))["roads"]
        return [(r["road"], r["miles"]) for r in found]

    trail = "Unnamed Trail"
    assert rows(blazed(0, 1, "blue"), blazed(1, 2, "red")) == [(trail, 1.0), (trail, 1.0)]
    assert rows(blazed(0, 1, "blue"), blazed(1, 2, "blue")) == [(trail, 2.0)]
    # Nor joined over a short break; a named trail is one, whatever its blazes.
    gap = stretch("path", 1, 1.1, 1, "path")
    assert len(rows(blazed(0, 1, "blue"), gap, blazed(1.1, 2, "red"))) == 3
    assert rows(blazed(0, 1, "blue"), gap, blazed(1.1, 2, "blue")) == [(trail, 2.0)]
    named = [blazed(0, 1, "blue", "Red Trail"), blazed(1, 2, None, "Red Trail")]
    assert rows(*named) == [("Red Trail", 2.0)]
    at = mcp._street_finder(answer_of([blazed(0, 1, "blue"), blazed(1, 2, "red")]))
    assert at(0.5) != at(1.5)


@pytest.mark.parametrize(
    ("name", "kind"),
    [("Unnamed Trail", "path"), ("Unnamed Path", "path"), ("Unnamed Road", "road")],
)
def test_a_blazed_way_with_no_name_is_its_kind_and_its_turns_are_sharp(name, kind) -> None:
    assert mcp._way_kind(stretch(name, 0.0, 0.2, 1)) == kind
    before, after = stretch(name, 0.0, 1.0, 1), stretch(name, 1.0, 2.0, 1)
    after["turn"] = {"movement": "left", "onto": name}
    assert mcp._breaks(answer_of([before, after]))[1] == {"sharp turn": 1}
