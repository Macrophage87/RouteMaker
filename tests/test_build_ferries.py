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
