"""The hand list of places' descriptions (scripts/place_descriptions.py): what it refuses, and how
it is laid over the places to see."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import place_descriptions as mod  # noqa: E402

GOOD = {"n": "High Falls", "d": "An 86-foot waterfall on Falls Run.", "s": "osm"}


@pytest.mark.parametrize(
    ("change", "why"),
    [
        ({"n": ""}, "name"),
        ({"s": "a friend"}, "one of"),
        ({"d": "No period"}, "period"),
        ({"d": "Two\nlines."}, "one line"),
        ({"d": "word " * 25 + "more."}, "25 words"),
        ({"d": "A <b>bold</b> fall."}, "markup"),
        ({"d": "See https://example.org."}, "address"),
        ({"d": "A hidden\u200b mark."}, "control"),
    ],
)
def test_a_wrong_entry_is_refused(change, why):
    assert mod.problem("n1", GOOD) is None
    assert why in mod.problem("n1", {**GOOD, **change})


def test_a_text_is_only_for_the_place_it_was_written_for():
    points = [
        {"id": "n1", "n": "High Falls"},
        {"id": "n2", "n": "Renamed", "d": "An old text."},
        {"id": "n3", "n": "Undescribed"},
    ]
    entries = {"n1": GOOD, "n2": GOOD, "n9": GOOD}
    laid, unused = mod.lay(points, entries)
    assert [p.get("d") for p in laid] == [GOOD["d"], None, None]
    assert unused == 2


def test_parts_join_the_list_and_the_places_file(tmp_path, capsys):
    listed, places, part = (tmp_path / n for n in ("list.json", "places.json", "part.json"))
    mod.write({"n1": GOOD}, listed)
    points = [{"id": "n1", "n": "High Falls"}, {"id": "w2", "n": "Fort Example"}]
    places.write_text(json.dumps({"source": "x", "points": points}))
    args = [str(part), "--list", str(listed), "--places", str(places)]

    part.write_text(json.dumps({"n404": {"d": "Gone.", "s": "osm"}, "w2": {"d": "No", "s": "osm"}}))
    before = listed.read_text(), places.read_text()
    assert mod.main(args) == 1
    said = capsys.readouterr().err
    assert "n404: needs n" in said and "w2: d must be" in said
    assert (listed.read_text(), places.read_text()) == before

    part.write_text(json.dumps({"w2": {"d": "A fort of 1861.", "s": "website"}}))
    assert mod.main(args) == 0
    assert mod.load(listed) == {
        "n1": GOOD,
        "w2": {"n": "Fort Example", "d": "A fort of 1861.", "s": "website"},
    }
    assert [p["d"] for p in json.loads(places.read_text())["points"]] == [
        GOOD["d"],
        "A fort of 1861.",
    ]


def test_the_committed_list_is_the_one_in_the_places_file():
    entries = mod.load()
    points = json.loads((mod.AMENITY / "places.json").read_text(encoding="utf-8"))["points"]
    laid, _ = mod.lay(points, entries)
    assert laid == points, "run python3 scripts/place_descriptions.py"
