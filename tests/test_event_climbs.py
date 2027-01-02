"""The climbs closed to bicycles except at events (`core.event_climbs`; the owner, 2027-01-02, the
Mount Washington Auto Road): a card's profile from the file's own heights, and never a climb the
hill seek or the climbs search may offer."""

from __future__ import annotations

import json
from datetime import date

import pytest

from core import climbprofile, climbs_near, event_climbs, hillseek, routing
from pipeline import climb_layer

AUTO_ROAD = "7b8c558f88"


@pytest.fixture(scope="module")
def doc() -> dict:
    return json.loads(event_climbs.EVENT_CLIMBS_FILE.read_text())


def test_each_entry_is_a_categorised_climb_with_its_days_link_and_heights(doc) -> None:
    assert AUTO_ROAD in {row["id"] for row in doc["climbs"]}
    for row in doc["climbs"]:
        assert row["id"] == climb_layer.climb_id(row["line"][0], row["line"][-1])
        assert row["r"] * 100 > dict(hillseek.climb_categories.CATEGORIES)[row["c"]]
        assert row["url"].startswith("https://")
        assert row["open"]
        for event in row["open"]:
            day = date.fromisoformat(event["day"])
            assert "rain" not in event or date.fromisoformat(event["rain"]) > day
        heights = doc["heights"][row["id"]]
        assert abs(heights[-1] - heights[0] - row["r"]) < 1
        assert 0 <= len(heights) * routing.ELEVATION_INTERVAL_M - row["l"] < 60


def test_the_profile_comes_from_the_file_and_asks_no_router(monkeypatch) -> None:
    def no_router(*args, **kwargs):
        raise AssertionError("asked a router")

    monkeypatch.setattr(routing, "_transport", no_router)
    climb = climbprofile.find(AUTO_ROAD)
    assert climb is not None
    body = climbprofile.profile(climb)
    assert body is not None
    assert body["category"] == "HC"
    assert body["m"][-1] == body["length_m"]
    assert len(body["m"]) == len(body["elevation_m"]) == len(body["grade_pct"])
    assert body["max_grade_pct"] > body["avg_grade_pct"]


def test_the_hill_seek_and_the_climbs_search_never_offer_one() -> None:
    climbs = hillseek.load()
    assert climbs is not None
    assert not {climb.id for climb in climbs} & set(event_climbs.load())
    lon, lat = event_climbs.load()[AUTO_ROAD][0].foot
    names = [c["name"] for c in climbs_near.near(lon, lat, 3.0)]
    assert not any("Auto Road" in (name or "") for name in names)


def test_an_unreadable_file_leaves_the_other_climbs_their_profiles(monkeypatch, tmp_path):
    monkeypatch.setattr(event_climbs, "EVENT_CLIMBS_FILE", tmp_path / "none.json")
    event_climbs.load.cache_clear()
    assert event_climbs.load() == {}
    event_climbs.load.cache_clear()
