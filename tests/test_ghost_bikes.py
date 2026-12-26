"""The hand list of ghost bikes (scripts/ghost_bikes.py): what it refuses, and how it is laid over
OpenStreetMap's."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "scripts"))
import build_places  # noqa: E402
import ghost_bikes as mod  # noqa: E402
import refresh_ghost_bikes as refresh  # noqa: E402

LINK = {"url": "https://example.org/a", "title": "A ride", "publisher": "The Example"}
SOURCE = {"url": "https://example.org/b", "read": "2026-12-26", "says": "A ghost bike is there."}
NEW = {
    "id": "ghost-alice-example",
    "name": "Alice Example",
    "status": "standing",
    "lat": 38.9,
    "lon": -77.0,
    "placement": "the corner",
    "about": "A teacher.",
    "links": [{**LINK, "date": "2024"}],
    "sources": [SOURCE],
    "notes": "ours",
}
# About 0.001 degree of latitude is 111 m.
STEP = 0.001


def without(key: str) -> dict:
    return {k: v for k, v in NEW.items() if k != key}


def on_map(north: float = 0, name: str | None = None, osm: str = "n1") -> dict:
    return {"id": osm, "x": -77.0, "y": 38.9 + north * STEP, **({"n": name} if name else {})}


def test_a_new_one_reaches_the_app_without_our_evidence():
    assert mod.merge([on_map(50)], [NEW]) == [
        on_map(50),
        {
            "id": "ghost-alice-example",
            "x": -77.0,
            "y": 38.9,
            "n": "Alice Example",
            "a": "A teacher.",
            "l": [{"u": LINK["url"], "t": "A ride", "p": "The Example", "d": "2024"}],
        },
    ]


@pytest.mark.parametrize("status, letter", [("unverified", "u"), ("removed", "r")])
def test_one_gone_or_not_confirmed_says_so(status, letter):
    """The owner, 2026-12-26: "Show them even if not standing, but maybe just an outline."""
    standing = mod.merge([], [NEW])[0]
    assert "g" not in standing
    assert mod.merge([], [{**NEW, "status": status}]) == [{**standing, "g": letter}]


def test_an_approximate_place_says_so_until_a_mapper_places_it():
    near = {**NEW, "approximate": True}
    assert mod.merge([], [near]) == [{**mod.merge([], [NEW])[0], "q": 1}]
    assert "q" not in mod.merge([on_map(1, "Alice Example")], [near])[0]


def test_one_with_no_known_place_is_not_drawn():
    assert mod.merge([on_map(50)], [{**NEW, "status": "unplaced"}]) == [on_map(50)]
    nowhere = {k: v for k, v in NEW.items() if k not in ("lat", "lon")}
    assert mod.merge([on_map(50)], [{**nowhere, "status": "removed"}]) == [on_map(50)]


def test_the_lists_name_wins_on_the_element_it_names_and_the_input_is_kept():
    points = [on_map(0, "Alise Example"), on_map(1, osm="n2")]
    entry = {"id": "ghost-a", "osm": "n1", "status": "standing", "name": "Alice Example"}
    assert mod.merge(points, [entry]) == [on_map(0, "Alice Example"), on_map(1, osm="n2")]
    assert points[0]["n"] == "Alise Example"


def test_an_element_gone_from_the_map_adds_nothing():
    entry = {"id": "ghost-a", "osm": "n9", "status": "standing", "name": "Alice Example"}
    assert mod.merge([on_map()], [entry]) == [on_map()]


@pytest.mark.parametrize(
    "mapped, joined",
    [
        (on_map(4, "alice example"), True),  # the same name, 1,500 ft from the corner we have
        (on_map(4, "Al Example Jr."), True),
        (on_map(5, "Alice Example"), False),
        (on_map(0.4), True),  # no name, 150 ft away
        (on_map(0.5), False),
        (on_map(0, "Alice Other"), False),  # another rider's, on the same corner
    ],
)
def test_one_a_mapper_adds_later_is_not_drawn_twice(mapped, joined):
    points = mod.merge([mapped], [NEW])
    assert len(points) == (1 if joined else 2)
    assert points[0]["id"] == "n1" and (points[0].get("a") == "A teacher.") is joined


def test_an_element_another_entry_names_is_not_taken():
    theirs = {"id": "ghost-b", "osm": "n1", "status": "standing", "about": "B.", "links": [LINK]}
    assert [p.get("a") for p in mod.merge([on_map()], [NEW, theirs])] == ["B.", "A teacher."]


@pytest.mark.parametrize(
    "entry, wrong",
    [
        ({**NEW, "id": "alice"}, "start ghost-"),
        ({**NEW, "status": "there"}, "status"),
        (without("lat"), "lat and lon"),
        (without("placement"), "placement"),
        (without("sources"), "source"),
        ({**NEW, "sources": [{"url": "https://example.org"}]}, "says"),
        ({**NEW, "about": "word " * 36}, "35 words"),
        (without("links"), "about needs a link"),
        ({**NEW, "links": [LINK] * 4}, "over 3"),
        ({**NEW, "links": [{**LINK, "url": "http://example.org"}]}, "https"),
        ({**NEW, "links": [{**LINK, "date": "May 2024"}]}, "date"),
        ({**NEW, "osm": "123"}, "osm"),
    ],
)
def test_a_wrong_entry_stops_the_build(tmp_path, entry, wrong):
    path = tmp_path / "found.json"
    path.write_text(json.dumps({"bikes": [entry]}))
    with pytest.raises(ValueError, match=wrong):
        mod.load(path)


def test_an_element_or_an_id_listed_twice_stops_the_build(tmp_path):
    path = tmp_path / "found.json"
    one = {"id": "ghost-a", "osm": "n1", "status": "standing"}
    for pair in ([NEW, NEW], [one, {**one, "id": "ghost-b"}]):
        path.write_text(json.dumps({"bikes": pair}))
        with pytest.raises(ValueError):
            mod.load(path)


def test_a_mapped_one_marked_removed_says_so():
    entry = {"id": "ghost-a", "osm": "n1", "status": "removed"}
    assert mod.merge([on_map(0, "Alice Example")], [entry]) == [
        {**on_map(0, "Alice Example"), "g": "r"}
    ]


@pytest.mark.parametrize("status", ["unverified", "removed"])
def test_one_a_mapper_adds_since_is_standing_again(status):
    entry = {**without("about"), "status": status, "links": []}
    assert mod.merge([on_map()], [entry]) == [on_map(0, "Alice Example")]


def test_the_apps_file_holds_the_list():
    """A failure here: ghost-bikes-found.json was changed without running the builder."""
    app = json.loads((build_places.OUT.with_name(build_places.GHOST_BIKES_NAME)).read_text())
    points = {p["id"]: p for p in app["points"]}
    found = mod.load()
    new = {p["id"]: p for p in mod.merge([], found)}
    assert {i for i in points if i.startswith("ghost-")} <= set(new)
    by_id = {e["id"]: e for e in found}
    mapped = [p for i, p in points.items() if not i.startswith("ghost-")]
    for i, p in new.items():
        assert points.get(i) == p or (i not in points and mod._mapped_as(by_id[i], mapped)), i
    for e in found:
        if e.get("osm") in points:
            shown = points[e["osm"]]
            assert shown.get("g") == mod.OUTLINE.get(e["status"])
            assert mod._details(e) == {k: shown[k] for k in mod._details(e)}
            assert ("a" in shown, "l" in shown) == ("about" in e, bool(e.get("links")))


def test_every_map_area_has_been_searched(monkeypatch):
    """The owner, 2026-12-26: "make sure these are added as we expand the map". A failure here: an
    area is no longer only planned (docs/generator/coverage.py) and nobody has looked for its ghost
    bikes (docs/OPERATIONS.md, "Ghost bikes: a new area, and the monthly check")."""
    monkeypatch.syspath_prepend(str(REPO / "docs" / "generator"))
    import coverage as where_it_works

    areas = {a["key"] for a in where_it_works.AREAS if not a.get("planned")}
    assert areas
    assert areas <= set(mod.searched())


def answer(i: int, **tags) -> dict:
    tags = {"memorial": "ghost_bike", **tags}
    return {"type": "node", "id": i, "lat": 38.9 + i * STEP, "lon": -77.0, "tags": tags}


@pytest.fixture
def files(tmp_path, monkeypatch):
    points = [on_map(1), on_map(2, osm="n2")]
    monkeypatch.setenv("RM_COVERAGE_AREAS", "")
    monkeypatch.setattr(mod, "load", lambda: [NEW])
    for name, text in {
        "OUT": json.dumps({"points": points}),
        "AS_OF": '{"food": "2026-01-02", "ghost-bikes": "2026-01-02"}',
        "README": "| food.json | 1 |\n| ghost-bikes.json (old) | 2 |\n",
    }.items():
        (tmp_path / name).write_text(text)
        monkeypatch.setattr(refresh, name, tmp_path / name)
    return tmp_path


def test_the_refresh_says_what_came_and_went_and_writes_only_when_asked(files, capsys):
    before = {p.name: p.read_text() for p in files.iterdir()}
    asked = []

    def ask(query):
        asked.append(query)
        return [answer(1, name="Bo Other"), answer(3), answer(4, memorial="plaque")]

    assert refresh.main([], ask) == 0
    said = capsys.readouterr().out
    assert "new: n3 (no name)" in said and "gone: n2" in said and "changed: n1 Bo Other" in said
    assert "new: ghost-alice-example Alice Example" in said
    assert {p.name: p.read_text() for p in files.iterdir()} == before
    assert '"memorial"="ghost_bike"' in asked[0]

    assert refresh.main(["--write"], ask) == 0
    points = json.loads((files / "OUT").read_text())["points"]
    assert [p["id"] for p in points] == ["n1", "n3", "ghost-alice-example"]
    as_of = json.loads((files / "AS_OF").read_text())
    assert as_of["food"] == "2026-01-02" < as_of["ghost-bikes"]
    assert "Overpass) | 3 |" in (files / "README").read_text()


def test_the_refresh_refuses_a_cut_off_answer(files, capsys):
    before = (files / "OUT").read_text()
    assert refresh.main(["--write"], lambda query: [answer(1)]) == 1
    assert "REFUSED" in capsys.readouterr().out
    assert (files / "OUT").read_text() == before
