"""DC's no-parking zones for shared e-bikes (core.no_parking, scripts/build_no_parking_zones.py)."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

from core import no_parking

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location(
    "build_no_parking_zones", ROOT / "scripts" / "build_no_parking_zones.py"
)
builder = importlib.util.module_from_spec(spec)
spec.loader.exec_module(builder)

SQUARE = [[-77.0, 38.9], [-76.99, 38.9], [-76.99, 38.91], [-77.0, 38.91], [-77.0, 38.9]]
HOLE = [[-76.997, 38.903], [-76.997, 38.906], [-76.993, 38.906], [-76.993, 38.903]]


def feature(*rings) -> dict:
    return {"type": "Feature", "geometry": {"type": "Polygon", "coordinates": list(rings)}}


def test_the_zones_are_dcs_circles_parks_and_monument_grounds() -> None:
    for name, at in {
        "Dupont Circle": (-77.0434, 38.9097),
        "Logan Circle": (-77.0296, 38.9096),
        "the White House": (-77.0365, 38.8977),
        "the Lincoln Memorial": (-77.0502, 38.8893),
    }.items():
        assert no_parking.in_zone(*at), name
    for name, at in {
        "17th and Q": (-77.0386, 38.9110),
        "Clarendon, Virginia": (-77.0950, 38.8870),
        "Silver Spring, Maryland": (-77.0280, 38.9940),
    }.items():
        assert not no_parking.in_zone(*at), name


def test_a_build_keeps_holes_drops_needless_points_and_names_its_source(tmp_path) -> None:
    line = [SQUARE[0], [-76.995, 38.9], *SQUARE[1:]]  # a point on a straight side
    source, out = tmp_path / "zones.geojson", tmp_path / "out.json"
    source.write_text(json.dumps({"features": [feature(line, [*HOLE, HOLE[0]])]}))
    assert builder.main(["--source", str(source), "--out", str(out)]) == 0
    doc = json.loads(out.read_text())
    assert doc["zones"] == 1 and len(doc["polygons"]) == 1
    outer, hole = doc["polygons"][0]
    assert len(outer) == 5 and len(hole) == 5
    assert "CC BY 4.0" in doc["source"] and "District Department of Transportation" in doc["source"]


def test_a_short_or_broken_answer_leaves_the_file_as_it_is(tmp_path, capsys) -> None:
    out = tmp_path / "out.json"
    before = json.dumps({"source": "x", "zones": 10, "polygons": []})
    out.write_text(before)
    assert builder.main(["--out", str(out)], get=lambda: {"features": [feature(SQUARE)]}) == 0
    assert out.read_text() == before and "CHECK" in capsys.readouterr().out
    for bad in ({"error": {"code": 500}}, {"features": [], "exceededTransferLimit": True}):
        with pytest.raises(ValueError):
            builder.main(["--out", str(out)], get=lambda bad=bad: bad)
    assert out.read_text() == before
