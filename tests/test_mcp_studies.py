"""Studies to cite (the advocacy toolkit, 2026-12-04): every entry carries its citation, a DOI
or stable link, its design, its finding and its weak spot."""

from __future__ import annotations

import importlib.util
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


@pytest.fixture
def tools():
    return mcp.Server(lambda: None, stations=[], out_dir=None)


def test_every_study_says_its_weak_spot_and_links_its_source() -> None:
    shelf = mcp.load_studies()
    ids = [s["id"] for s in shelf["studies"]]
    assert len(ids) == len(set(ids)) >= 5
    for study in shelf["studies"]:
        for key in ("citation", "link", "design", "finding", "weak_spot", "topics"):
            assert study[key], (study["id"], key)
        assert study["link"].startswith("https://")


def test_a_topic_narrows_the_shelf(tools) -> None:
    out = tools.call("studies", {"topic": "intersections"})
    assert [s["id"] for s in out["studies"]] == ["madsen-lahrmann-2017"]
    everything = tools.call("studies", {})
    assert len(everything["studies"]) == len(mcp.load_studies()["studies"])
    assert "never crash records of a specific road" in everything["note"].lower()
    with pytest.raises(mcp.ToolError):
        tools.call("studies", {"topic": "astrology"})


def test_the_image_ships_the_shelf() -> None:
    dockerfile = (Path(__file__).resolve().parents[1] / "docker" / "api.Dockerfile").read_text()
    assert "mcp/studies.json ./mcp/studies.json" in dockerfile
