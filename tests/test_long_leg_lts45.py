"""A long trip's legs ride round LTS 4.5 as a short trip does (`refine._off_lts45`)."""

from __future__ import annotations

import dataclasses

from test_longcalm import LongWorld, cut_lons, long_context, whole_trip
from test_novice_avoid import HALF, read

from core import presets, refine

DEFAULT = presets.EXPOSURE_STANDARD


def test_a_legs_way_round_lts_4_5_is_ridden(monkeypatch) -> None:
    busy = read("1" * 60 + HALF * 20 + "1" * 53, DEFAULT)
    clear = read("1" * 140, DEFAULT)
    quiet = read("1" * 133, DEFAULT)
    firsts = {"L0": (13.3, quiet), "L1": (13.3, busy), "L2": (13.3, quiet)}
    world = LongWorld(monkeypatch, cut_lons(), firsts, {1: [("L1c", 14.0, clear)]})
    world.readings["whole"] = read("1" * 200 + HALF * 20 + "1" * 180, DEFAULT)
    ctx = dataclasses.replace(
        long_context(), rate=0.0, maxcalm=False, exposure=DEFAULT, ceiling_m=None
    )
    monkeypatch.setattr(
        refine, "long_legs", lambda whole, ctx: [{"user": 0, "a": a, "b": b} for a, b in _legs()]
    )
    trip, info = refine.refine_long(whole_trip(), ctx)
    assert any("exclude_locations" in r for r in world.requests)
    assert [leg["shape"] for leg in trip["legs"]] == ["L0", "L1c", "L2"], info["long"]


def _legs():
    from test_longcalm import BASE, EAST

    ends = [BASE[0], *cut_lons(), BASE[0] + EAST]
    at = [{"lon": x, "lat": BASE[1], "type": "break"} for x in ends]
    return list(zip(at, at[1:], strict=False))
