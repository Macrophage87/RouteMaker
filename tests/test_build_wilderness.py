"""scripts/build_wilderness.py: the shapes it writes, and its refusal to drop an area."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "build_wilderness.py"
SPEC = importlib.util.spec_from_file_location("build_wilderness", SCRIPT)
bw = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(bw)


def raw(wid, name, ring=None):
    ring = ring or [[-79.3, 38.3], [-79.2, 38.3], [-79.2, 38.4], [-79.3, 38.4], [-79.3, 38.3]]
    return {
        "type": "Feature",
        "properties": {"WID": wid, "NAME": name, "STATE": "VA", "Agency": "FS", "URL": "u"},
        "geometry": {"type": "Polygon", "coordinates": [ring]},
    }


def test_shaped_sorts_names_and_drops_points_within_the_tolerance():
    ring = [[-79.3, 38.3], [-79.25, 38.30001], [-79.2, 38.3], [-79.2, 38.4], [-79.3, 38.3]]
    found = bw.shaped([raw(2, "Zed  Wilderness"), raw(1, "Ace Wilderness", ring)], 0.00005)
    assert [f["properties"]["name"] for f in found] == ["Ace Wilderness", "Zed Wilderness"]
    assert found[0]["properties"] == {
        "id": "w1",
        "name": "Ace Wilderness",
        "agency": "FS",
        "url": "u",
    }
    assert len(found[0]["geometry"]["coordinates"][0]) == 4


def test_a_crossed_ring_leaves_polygons_only_and_a_line_is_refused():
    bow = [[-79.3, 38.3], [-79.2, 38.4], [-79.2, 38.3], [-79.3, 38.4], [-79.3, 38.3]]
    [found] = bw.shaped([raw(1, "Bow", bow)], 0.00005)
    assert found["geometry"]["type"] == "MultiPolygon"
    flat = [[-79.3, 38.3], [-79.2, 38.3], [-79.25, 38.3], [-79.3, 38.3]]
    with pytest.raises(ValueError, match="Flat"):
        bw.shaped([raw(1, "Flat", flat)], 0.00005)


def test_text_is_one_area_a_line_with_its_credit():
    written = bw.text(bw.shaped([raw(1, "Ace"), raw(2, "Bee")], 0.00005), "2026-12-24")
    doc = json.loads(written)
    assert doc["credit"] == bw.CREDIT and doc["fetched"] == "2026-12-24"
    assert len(doc["features"]) == 2 and len(written.splitlines()) == 4


@pytest.fixture
def files(tmp_path, monkeypatch):
    rule, drawn = tmp_path / "rule.geojson", tmp_path / "map.json"
    monkeypatch.setattr(bw, "REPO", tmp_path)
    monkeypatch.setattr(bw, "RULE_FILE", rule)
    monkeypatch.setattr(bw, "MAP_FILE", drawn)
    monkeypatch.setattr(bw, "every_box", lambda: [(0, 0, 1, 1)])
    rule.write_text(bw.text(bw.shaped([raw(1, "Ace"), raw(2, "Bee")], 0.00005), "2026-01-01"))
    return rule, drawn


def test_it_refuses_to_drop_an_area(files, monkeypatch, capsys):
    rule, drawn = files
    before = rule.read_text()
    monkeypatch.setattr(bw, "fetch", lambda box: [raw(1, "Ace")])
    assert bw.main([]) == 1
    assert "refused" in capsys.readouterr().err
    assert rule.read_text() == before and not drawn.exists()
    assert bw.main(["--allow-fewer"]) == 0
    assert bw.names(rule) == bw.names(drawn) == {"w1": "Ace"}
    # What the rule's file covers, for the rebuild's preflight; the map's file has no use for it.
    assert json.loads(rule.read_text())["boxes"] == [[0, 0, 1, 1]]
    assert "boxes" not in json.loads(drawn.read_text())


def test_check_writes_nothing(files, monkeypatch):
    rule, drawn = files
    before = rule.read_text()
    monkeypatch.setattr(bw, "fetch", lambda box: [raw(1, "Ace"), raw(2, "Bee"), raw(3, "Cee")])
    assert bw.main(["--check"]) == 0
    assert rule.read_text() == before and not drawn.exists()


def test_the_committed_file_covers_every_area_in_the_configuration():
    """An area added without running the script fails here, before any build."""
    from pipeline import preflight

    covered = json.loads(bw.RULE_FILE.read_text())["boxes"]
    assert preflight.boxes_not_covered(covered, [(str(b), [b]) for b in bw.every_box()]) == [], (
        "run scripts/build_wilderness.py"
    )
