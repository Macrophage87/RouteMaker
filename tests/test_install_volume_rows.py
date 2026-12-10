"""`install_reference_data.volume_rows`: what an agency's count layer installs."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]


def _script():
    spec = importlib.util.spec_from_file_location(
        "install_reference_data", REPO / "scripts" / "install_reference_data.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize("agency", ["ddot", "vdot", "fdot"])
def test_a_count_of_zero_or_less_is_no_count(tmp_path, agency) -> None:
    """A blank, zero or negative AADT is a section the agency did not count, not a
    road no car uses: installed as 0 it read as the quietest road there is."""
    features = [
        {
            "type": "Feature",
            "properties": {"OBJECTID": n, "AADT": value},
            "geometry": {"type": "LineString", "coordinates": [[-77.0, 38.9], [-77.001, 38.9]]},
        }
        for n, value in enumerate([0, "0", -5, "", None, 4200])
    ]
    volume = tmp_path / "counts.geojson"
    volume.write_text(json.dumps({"type": "FeatureCollection", "features": features}))
    rows = _script().volume_rows(volume, agency, 2024, "AADT")
    assert [row["aadt"] for row in rows] == [4200]
