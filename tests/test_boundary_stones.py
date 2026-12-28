"""DC's boundary stones in the place search (core.boundary_stones)."""

from __future__ import annotations

from pathlib import Path

import pytest

from core import boundary_stones, geocode

REPO = Path(__file__).resolve().parents[1]


def _ids(q: str) -> list[str] | None:
    found = boundary_stones.asked(q)
    return None if found is None else [s["id"] for s in found]


def test_the_search_has_the_maps_own_list():
    shown = REPO / "frontend" / "src" / "lib" / "boundary-stones.json"
    assert boundary_stones.PATH.read_bytes() == shown.read_bytes()
    assert len({s["id"] for s in boundary_stones.STONES}) == 40


@pytest.mark.parametrize("stone", boundary_stones.STONES, ids=lambda s: s["id"])
def test_every_stone_is_found_the_ways_people_name_it(stone):
    own = stone["id"]
    if own.lower() in boundary_stones.CORNERS:
        asks = [f"{own} corner boundary stone", f"{own.lower()} cornerstone"]
    else:
        side = {v: k for k, v in list(boundary_stones.QUADRANTS.items())[:4]}[own[:2]]
        asks = [
            f"{own} boundary stone",
            f"boundary stone {own[:2].lower()} {own[2:]}",
            f"Boundary stone, {own[:2]} {own[2:]}",
            f"dc boundary marker {own[:2]}-{own[2:]}",
            f"{own[0]}.{own[1]}. {own[2:]} boundary stone",
            f"{side[:5]} {side[5:]} No{own[2:]} boundary stone",
            boundary_stones.rows([stone], None)[0]["label"],
            f"{side.title()} No. {own[2:]} Boundary Marker of the Original District of Columbia",
        ]
    assert [_ids(q) for q in asks] == [[own]] * len(asks)


def test_a_side_or_all_of_them():
    assert _ids("southwest boundary stones") == [f"SW{n}" for n in range(1, 10)]
    assert len(_ids("dc boundary stones")) == len(_ids("boundary sto")) == 40
    assert len(_ids("DC's boundary stones near me")) == len(_ids("boundary stone northe")) == 40
    assert _ids("boundary stones chevy chase") == ["NW6", "NW7", "NW8", "NW9"]


def test_a_stone_that_is_not_there_says_so():
    labels = {s["id"]: boundary_stones.rows([s], None)[0]["label"] for s in boundary_stones.STONES}
    assert labels["SE7"] == "Boundary stone, SE 7, Oxon Hill, in storage"
    unseen = {s["id"] for s in boundary_stones.STONES if s.get("gone") or s.get("noRide")}
    assert unseen == set(boundary_stones.MISSING)


@pytest.mark.parametrize(
    "q",
    [
        "Boundary Street",
        "boundary st",
        "Boundary Stone pub",
        "boundary",
        "Stone Ave NE",
        "SW 4",
        "Cornerstone Church",
        "cornerstone",
        "cornerstone c",
        "Cornerstone Columbia",
        "northeast boundary",
    ],
)
def test_another_place_is_left_to_photon(q):
    assert _ids(q) is None


def _photon(name: str, lon: float, lat: float) -> dict:
    return {
        "type": "Feature",
        "geometry": {"type": "Point", "coordinates": [lon, lat]},
        "properties": {"name": name, "type": "house", "city": "Washington"},
    }


def test_one_row_a_stone_nearest_first_and_the_pub_by_its_own_name(monkeypatch):
    pub = _photon("Boundary Stone", -77.012737, 38.915273)
    osm = _photon("Northeast Number 7 Boundary Stone", -76.948661, 38.923822)
    monkeypatch.setattr(geocode, "_get", lambda path, params: {"features": [osm, pub]})

    def names(q: str, **near) -> list[str]:
        return [row["name"] for row in geocode.search(q, limit=3, lang="en", **near)]

    by_ne7 = {"lat": 38.924, "lon": -76.949}
    assert names("boundary stone", **by_ne7) == [
        "Boundary Stone",
        "Boundary stone, NE 7",
        "Boundary stone, NE 6",
    ]
    assert names("NE7 boundary stone") == ["Boundary stone, NE 7", "Boundary Stone"]


def test_a_stone_is_found_while_photon_is_down(monkeypatch):
    def down(path, params):
        raise geocode.Unavailable("no answer")

    monkeypatch.setattr(geocode, "_get", down)
    (row,) = geocode.search("SE8 boundary stone", limit=5, lang="en")
    assert (row["label"], row["lon"], row["lat"]) == (
        "Boundary stone, SE 8, Washington",
        -77.01425,
        38.81092,
    )
