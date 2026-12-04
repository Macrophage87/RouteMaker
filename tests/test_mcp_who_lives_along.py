"""Who lives along it (the advocacy toolkit, 2026-12-04): the Census Bureau's ACS for the tracts
along a line, against their county, state and the US, with what the figures cannot show."""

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

HEADER = [*mcp.ACS_VARIABLES.values()]
LINE = [[-77.045, 38.911], [-77.003, 38.912]]


def acs(people, workers, drive, bike, households, no_car, income, **geo):
    values = {"people": people, "workers": workers, "drive": drive, "transit": 0, "bike": bike,
              "walk": 0, "home": 0, "households": households, "no_car_owner": 0,
              "no_car_renter": no_car, "median_income": income}  # fmt: skip
    return [str(values[k]) for k in mcp.ACS_VARIABLES], geo


@pytest.fixture
def census(monkeypatch):
    asked: list[tuple[str, dict]] = []

    def get(url, params, timeout=None):
        asked.append((url, params))
        if url == mcp.ACS_TRACTS_URL:
            return {"features": [{"attributes": {"STATE": "11", "COUNTY": "001", "TRACT": t}}
                                 for t in ("004801", "004402")]}  # fmt: skip
        where = params["for"]
        if where == "tract:*":
            rows = [
                acs(1000, 600, 60, 60, 500, 250, 150000, state="11", county="001", tract="004801"),
                acs(
                    3000, 1400, 240, 40, 1500, 750, 100000, state="11", county="001", tract="004402"
                ),
                acs(9, 9, 9, 9, 9, 9, 9, state="11", county="001", tract="999999"),
            ]
            keys = ["state", "county", "tract"]
        elif where.startswith("county"):
            rows, keys = (
                [
                    acs(
                        700000,
                        400000,
                        124000,
                        12000,
                        320000,
                        115000,
                        110000,
                        state="11",
                        county="001",
                    )
                ],
                ["state", "county"],
            )
        elif where.startswith("state"):
            rows, keys = (
                [acs(700000, 400000, 124000, 12000, 320000, 115000, 110000, state="11")],
                ["state"],
            )
        else:
            rows, keys = [acs(330e6, 160e6, 123e6, 0.6e6, 127e6, 10e6, 81000, us="1")], ["us"]
        return [HEADER + keys] + [values + [geo[k] for k in keys] for values, geo in rows]

    monkeypatch.setattr(mcp, "_census_get", get)
    monkeypatch.setattr(mcp, "_ACS_KEPT", {})
    monkeypatch.setenv("CENSUS_API_KEY", "test-key")
    return asked


@pytest.fixture
def tools():
    return mcp.Server(lambda: None, stations=[], out_dir=None)


def test_the_tracts_along_the_line_against_their_county_state_and_the_us(tools, census) -> None:
    out = tools.call("who_lives_along", {"along": LINE})
    along = out["along"]
    assert out["tracts"] == 2  # the county's other tracts are left out
    assert along["people"] == 4000 and along["workers"] == 2000
    assert along["commute_pct"]["drive"] == 15.0 and along["commute_pct"]["bike"] == 5.0
    assert along["no_car_households_pct"] == 50.0
    # Tract medians averaged by households: (150k x 500 + 100k x 1500) / 2000.
    assert along["median_household_income"] == 112500
    assert set(out["compare"]) == {"county 11001", "state 11", "US"}
    assert out["compare"]["county 11001"]["commute_pct"]["drive"] == 31.0
    assert "not a true median" in " ".join(out["the_other_side"])
    assert all(p.get("key") == "test-key" for url, p in census if url == mcp.ACS_API_URL)
    tracts_ask = next(p for url, p in census if url == mcp.ACS_TRACTS_URL)
    assert tracts_ask["distance"] == round(0.25 * mcp.METRES_PER_MILE)


def test_no_key_says_so(tools, census, monkeypatch) -> None:
    monkeypatch.delenv("CENSUS_API_KEY")
    with pytest.raises(mcp.ToolError, match="CENSUS_API_KEY"):
        tools.call("who_lives_along", {"along": LINE})
    assert census == []


def test_the_acs_no_estimate_codes_are_not_counted() -> None:
    row = mcp.acs_shares([{**{k: 0.0 for k in mcp.ACS_VARIABLES}, "median_income": None,
                           "households": 10.0}])  # fmt: skip
    assert row["median_household_income"] is None


def test_the_whole_call_keeps_to_its_deadline_and_keeps_the_comparisons(census, tools) -> None:
    """The review, 2026-12-04: a dozen Census requests in a row must not outrun the site's
    deadline; counties, states and the US are kept a day."""
    import time

    late = mcp.Call(deadline=time.monotonic() + 1)
    with pytest.raises(mcp.CensusUnavailable, match="too slowly"):
        tools.who_lives_along({"along": [[-77.03, 38.9], [-77.02, 38.9]]}, late)
    tools.call("who_lives_along", {"along": [[-77.03, 38.9], [-77.02, 38.9]]})
    first = len(census)
    tools.call("who_lives_along", {"along": [[-77.03, 38.9], [-77.02, 38.9]]})
    # The second ask reads only the tract map and the tracts again.
    assert len(census) - first == 2


def test_a_cut_short_tract_list_is_refused(monkeypatch) -> None:
    monkeypatch.setattr(
        mcp,
        "_census_get",
        lambda url, params, timeout=None: {"features": [], "exceededTransferLimit": True},
    )
    with pytest.raises(mcp.CensusUnavailable, match="too many"):
        mcp.tracts_along([(-77.0, 38.9), (-76.9, 38.9)], 0.25)
