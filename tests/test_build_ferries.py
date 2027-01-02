"""scripts/build_ferries.py: which ferries it keeps and what it writes of them."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("build_ferries", ROOT / "scripts/build_ferries.py")
bf = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(bf)

BOX = [(-77.0, 37.0, -75.0, 39.0)]
LINE = [(-76.3, 37.8), (-76.0, 37.8)]


def built(line=LINE, **tags):
    return bf.build({1: ({"route": "ferry", **tags}, line)}, BOX)["features"]


def test_a_crossing_is_kept_with_its_name_and_the_zoom_its_length_shows_from() -> None:
    [found] = built(name="Tangier Ferry", bicycle="yes")
    del found["properties"]["cross"]
    assert found["properties"] == {"zoom": 7, "name": "Tangier Ferry"}
    assert found["geometry"]["coordinates"] == [[-76.3, 37.8], [-76.0, 37.8]]
    assert built([(-76.05, 37.8), (-76.0, 37.8)])[0]["properties"] == {"zoom": 9}
    assert built([(-76.01, 37.8), (-76.0, 37.8)])[0]["properties"] == {"zoom": 11}


def test_only_a_stated_no_is_no_bikes() -> None:
    assert built(bicycle="no")[0]["properties"]["no_bikes"] is True
    assert "no_bikes" not in built(bicycle="dismount")[0]["properties"]


@pytest.mark.parametrize(
    "tags",
    [
        {"access": "private"},
        {"foot": "no"},
        {"abandoned": "yes"},
        {"name": "Everglades Airboat Route"},
        {"name": "Beach Park Ferry (Private)"},
    ],
)
def test_a_ferry_no_passenger_may_take_is_left_out(tags) -> None:
    assert built(**tags) == []


def test_a_tour_and_a_ferry_outside_the_areas_are_left_out() -> None:
    assert built([(-76.3, 37.8), (-76.0, 37.8), (-76.3, 37.8)]) == []
    assert built([(-70.0, 41.0), (-70.3, 41.3)]) == []
    assert len(built([(-76.0, 37.8), (-70.0, 41.0)])) == 1, "one end in an area is enough"


def test_an_overpass_answer_cut_short_is_refused(tmp_path) -> None:
    answer = tmp_path / "a.json"
    answer.write_text(json.dumps({"remark": "runtime error: timed out", "elements": []}))
    with pytest.raises(ValueError, match="not whole"):
        bf.from_overpass([answer])


def test_a_ferry_has_what_its_card_says() -> None:
    [found] = built(
        name="Bay Ferry (Seasonal)",
        operator="Bay Boats",
        website="bayboats.com",
        **{"from": "North Dock", "to": "South Dock"},
    )
    assert found["properties"] == {
        "zoom": 7,
        "name": "Bay Ferry (Seasonal)",
        "by": "Bay Boats",
        "web": "https://bayboats.com",
        "ends": ["North Dock", "South Dock"],
        "seasonal": True,
    }
    [named] = built(name="North Dock - South Dock", **{"from": "North Dock", "to": "South Dock"})
    assert "ends" not in named["properties"], "its name says them"


def test_the_potomac_water_taxis_old_company_and_site_are_put_right() -> None:
    [found] = built(operator="Potomac Riverboat Company", website="https://gone.example.com")
    said = found["properties"]
    assert said["by"] == "Potomac Water Taxi"
    assert said["web"].startswith("https://citycruises.com/")
    assert said["seasonal"] is True


@pytest.mark.parametrize(
    ("tags", "rides"),
    [
        ({"bicycle": "yes"}, True),
        ({"bicycle": "dismount"}, True),
        ({"bicycle": "no", "motor_vehicle": "yes"}, False),
        ({}, False),
        ({"motor_vehicle": "no"}, False),
        ({"motor_vehicle": "yes"}, True),
        ({"ferry": "secondary"}, True),
    ],
)
def test_a_crossing_is_offered_only_where_routes_take_the_ferry(tags, rides) -> None:
    assert ("cross" in built(**tags)[0]["properties"]) is rides


def test_a_ferry_mapped_in_pieces_is_one_crossing() -> None:
    tags = {"route": "ferry", "name": "River Ferry", "bicycle": "yes"}
    lanes = [[(-76.3, 37.8), (-76.3, 37.801)], [(-76.3, 37.801), (-76.3, 37.83)]]
    found = bf.build({i: (tags, line) for i, line in enumerate(lanes)}, BOX)["features"]
    for piece in found:
        a, on, b = piece["properties"]["cross"]
        assert sorted([a, b]) == [[-76.3, 37.8], [-76.3, 37.83]]
        assert 37.801 < on[1] < 37.83


def test_a_lane_by_the_dock_is_its_ferrys() -> None:
    name = {"route": "ferry", "name": "Bay Ferry"}
    ways = {
        1: ({**name, "bicycle": "yes", "operator": "Bay Boats"}, [(-76.3, 37.8), (-76.2, 37.8)]),
        2: (name, [(-76.3, 37.802), (-76.298, 37.803)]),
        3: ({**name, "operator": "Others"}, [(-76.3, 37.802), (-76.298, 37.803)]),
    }
    whole, lane, other = (f["properties"] for f in bf.build(ways, BOX)["features"])
    assert lane["by"] == "Bay Boats"
    assert lane["cross"] == whole["cross"]
    assert other["by"] == "Others"
    assert "cross" not in other


def test_the_crossings_own_point_is_clear_of_a_ferry_beside_it() -> None:
    tags = {"route": "ferry", "bicycle": "yes"}
    ways = {
        1: ({**tags, "name": "A"}, [(-76.3, 37.8), (-76.2, 37.8), (-76.1, 37.85)]),
        2: ({**tags, "name": "B"}, [(-76.3, 37.8), (-76.2, 37.8), (-76.1, 37.75)]),
    }
    for piece in bf.build(ways, BOX)["features"]:
        assert piece["properties"]["cross"][1][0] > -76.2


@pytest.mark.parametrize(
    ("said", "season"),
    [
        ("May 01-Oct 31 10:30-17:00", ("05-01", "10-31")),
        ("Apr-Oct: Sa-Su 09:00-17:00", ("04-01", "10-31")),
        ("no @ (Nov - Apr)", ("05-01", "10-31")),
        ("Mo-Fr 06:00-24:00; Jan-Mar off", ("04-01", "12-31")),
        ("Mar 01-Oct 31 07:00-18:00; Nov 01-Feb 29 07:00-17:30", None),  # all year
        ("May Mo[-1]-Sep Mo[1] Mo-Fr 12:00-20:00", None),
        ("Mo-Su 06:00-20:00; Dec 25 closed", None),
        ("24/7", None),
    ],
)
def test_a_season_is_read_from_opening_hours(said, season) -> None:
    assert bf.season_in(said) == season


def test_a_ferry_is_seasonal_by_its_tags_its_name_or_its_operators_page() -> None:
    def said(**tags):
        found = built(**tags)[0]["properties"]
        return found.get("seasonal", False), found.get("season")

    assert said(name="Bay Ferry") == (False, None)
    assert said(seasonal="no") == (False, None)
    assert said(seasonal="summer") == (True, None)
    assert said(name="Bay Ferry (summer)") == (True, None)
    assert said(opening_hours="Jun-Oct") == (True, ["06-01", "10-31"])
    # Said nowhere in OpenStreetMap: the state's own page.
    assert said(name="Chester-Hadlyme Ferry") == (True, ["04-01", "11-30"])


def test_every_season_listed_is_two_days_and_a_page() -> None:
    for days, page in bf.SEASONS.values():
        assert page.startswith("http")
        assert days is None or all(len(day) == 5 and day[2] == "-" for day in days)
