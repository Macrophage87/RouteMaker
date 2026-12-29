"""The kinds of place a search can ask for (core.place_kinds), and our own restrooms."""

from __future__ import annotations

import json

import pytest

from core import place_kinds

CASES = json.loads(place_kinds.LIST_PATH.with_name("placeKindsCases.json").read_text())
NOMA = (38.91, -77.0)


@pytest.mark.parametrize("case", CASES, ids=lambda case: case[0])
def test_the_phrases_the_page_reads_too(case) -> None:
    """frontend/src/lib/placeKinds.test.ts reads the same."""
    typed, kind, place = (*case, None)[:3]
    asked = place_kinds.asked(typed)
    assert (asked and (asked.kind, asked.place)) == (kind and (kind, place))


def test_every_word_is_as_a_phrase_is_read_and_asks_for_one_kind() -> None:
    kinds = json.loads(place_kinds.LIST_PATH.read_text())["kinds"]
    words = [(w, kind) for kind, k in kinds.items() for w in (*k["en"], *k.get("es", ()))]
    assert len(words) == len({w for w, _ in words})
    for word, kind in words:
        assert place_kinds.asked(word) == (kind, word, None)
    for kind in kinds.values():
        assert kind["tags"] and all(tag.count("=") == 1 for tag in kind["tags"])


def test_our_own_restrooms_are_nearest_first_with_their_osm_element() -> None:
    rows = list(place_kinds.nearest_own("restroom", *NOMA, reach_km=5))
    assert len(rows) > 20
    away = [abs(r["lat"] - NOMA[0]) + abs(r["lon"] - NOMA[1]) for r in rows]
    assert away[0] < 0.01 and away[0] < away[-1]
    assert {(r["osm_key"], r["osm_value"]) for r in rows} == {("amenity", "toilets")}
    assert "Restroom" in {r["name"] for r in rows}
    assert all(r["osm_type"] in ("N", "W") and r["osm_id"] > 0 for r in rows if r["osm_type"])


def test_water_is_only_water_to_drink_and_repair_is_stands_and_shops() -> None:
    at = {(p["x"], p["y"]): p for p in json.loads(place_kinds.OWN_PATH.read_text())["points"]}
    water = list(place_kinds.nearest_own("water", 39.43, -77.804, reach_km=60))
    assert water and all(at[r["lon"], r["lat"]].get("w") == "p" for r in water)
    repair = place_kinds.nearest_own("bike_repair", *NOMA, reach_km=20)
    assert {r["osm_value"] for r in repair} == {"bicycle_repair_station", "bicycle"}


def test_other_kinds_are_photons_and_ours_are_none_without_the_file(monkeypatch, tmp_path) -> None:
    assert place_kinds.nearest_own("pharmacy", *NOMA, reach_km=60) is None
    monkeypatch.setattr(place_kinds, "OWN_PATH", tmp_path / "none.json")
    place_kinds.own_places.cache_clear()
    try:
        assert list(place_kinds.nearest_own("restroom", *NOMA, reach_km=60)) == []
    finally:
        place_kinds.own_places.cache_clear()
