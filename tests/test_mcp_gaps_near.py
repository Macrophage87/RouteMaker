"""gaps_near (the advocacy toolkit, 2026-12-04): the site's gaps in miles, each with its fix's
line to hand to what_if, and the other side."""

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


class FakeApi:
    base = "https://example.test"

    def __init__(self, gaps):
        self.asked = []
        self._gaps = gaps

    def gaps(self, body):
        self.asked.append(body)
        return {"gaps": self._gaps, "radius_mi": body["radius_mi"]}


GAP = {
    "kind": "link",
    "names": ["Busy Ave"],
    "busy_level": 4,
    "rated_cross": None,
    "fix_m": 160.9,
    "joins_m": 3218.7,
    "sides_m": [8046.7, 3218.7],
    "homes": 1200,
    "jobs": 300,
    "line": [[-77.0, 38.9], [-77.0, 38.901]],
    "score": 20.0,
    "words": "A calm link along 0.1 mi of Busy Ave (LTS 4) would join 2 mi of calm streets.",
}


def test_gaps_in_miles_with_the_fix_line_and_the_other_side() -> None:
    api = FakeApi([GAP])
    tools = mcp.Server(lambda: api, stations=[], out_dir=None)
    out = tools.call("gaps_near", {"near": [-77.0, 38.9], "radius_mi": 9})
    assert api.asked == [{"point": [-77.0, 38.9], "radius_mi": 5.0, "limit": 10}]
    (gap,) = out["gaps"]
    assert gap["fix_mi"] == 0.1 and gap["joins_calm_mi"] == 2.0 and gap["islands_mi"] == [5.0, 2.0]
    assert gap["roads"] == ["Busy Ave"] and gap["homes_within_half_mi"] == 1200
    assert gap["line"] == GAP["line"]
    assert any("what_if" in line for line in out["the_other_side"])
    assert "our defaults, unmeasured" in out["how"]


def test_none_found_says_so() -> None:
    tools = mcp.Server(lambda: FakeApi([]), stations=[], out_dir=None)
    out = tools.call("gaps_near", {"near": [-77.0, 38.9]})
    assert out["gaps"] == [] and out["notes"]
    with pytest.raises(mcp.ToolError):
        tools.call("gaps_near", {"near": [-77.0, 38.9], "radius_mi": "far"})
