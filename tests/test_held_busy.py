"""Trailmaxxing's flag for a heavy-traffic road it could not get round (`core.held_busy`).

The r7 panel, 2026-12-11 (Trailmaxxing finding 1): Columbia to Ellicott City rode Long Gate
Parkway, 144 + 61 + 200 m of LTS 4 with 46 m of LTS 3 between, the search stopped at its
ceiling, and nothing in the answer said so.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from core import held_busy
from core.api import HeldBusyOut, RouteOut
from core.routing import PieceClass


def piece(metres: float, name: str | None, at: float) -> SimpleNamespace:
    return SimpleNamespace(
        metres=metres, names=(name,) if name else (), lon=-76.8 + at * 1e-5, lat=39.2
    )


def cls(tier: str, sidewalk: bool = False) -> PieceClass:
    return PieceClass(tier, "none", sidewalk=sidewalk)


def route(spec: list[tuple]) -> tuple[list, list]:
    pieces, classes, at = [], [], 0.0
    for metres, name, tier, *rest in spec:
        pieces.append(piece(metres, name, at))
        classes.append(cls(tier, *rest))
        at += metres
    return pieces, classes


LONG_GATE = [
    (5000.0, "Patapsco Trail", "1"),
    (144.0, "Long Gate Parkway", "4"),
    (61.0, "Long Gate Parkway", "4"),
    (46.0, "Long Gate Parkway", "3"),
    (200.0, "Long Gate Parkway", "4"),
    (3000.0, "Old Columbia Pike", "2"),
]


def test_only_trailmaxxing_is_flagged_here() -> None:
    assert held_busy.PRESETS == {"trailmaxxing"}
    assert held_busy.applies("trailmaxxing")
    for name in ("novice", "default", "cargo", "tandem", None, "no-such-ride"):
        assert not held_busy.applies(name), name


def test_the_heavy_traffic_road_kept_is_named_with_why_the_search_stopped() -> None:
    pieces, classes = route(LONG_GATE)
    note = held_busy.note(pieces, classes, {"limited": "ceiling", "ceiling_m": 23_696.04})
    assert note is not None
    assert note["lts4_m"] == pytest.approx(405.0)
    # The longest run on one road: the 144 + 61 m before the LTS 3 piece breaks it.
    assert note["busiest"]["name"] == "Long Gate Parkway"
    assert note["busiest"]["metres"] == pytest.approx(205.0)
    assert note["busiest"]["level"] == 4
    assert note["busiest"]["from"] == [round(pieces[1].lon, 6), 39.2]
    assert note["busiest"]["to"] == [round(pieces[2].lon, 6), 39.2]
    assert note["limited"] == "ceiling" and note["over_ceiling"] is True
    assert note["ceiling_m"] == pytest.approx(23_696.0)
    assert HeldBusyOut.model_validate(note).busiest.metres == pytest.approx(205.0)
    assert "held_busy" in RouteOut.model_fields


def test_a_search_that_ran_out_another_way_is_not_said_to_be_over_the_ceiling() -> None:
    pieces, classes = route(LONG_GATE)
    note = held_busy.note(pieces, classes, {"limited": None, "ceiling_m": None})
    assert note["over_ceiling"] is False and note["limited"] is None
    assert note["ceiling_m"] is None
    assert held_busy.note(pieces, classes, None)["over_ceiling"] is False


def test_a_short_link_a_sidewalk_and_busy_lts3_are_not_flagged() -> None:
    assert held_busy.FLAG_MIN_M == 100.0
    # A short link: 100 m of LTS 4 or less in all.
    short = route([(900.0, "Elm Street", "2"), (100.0, "Georgia Avenue", "4")])
    assert held_busy.note(*short, None) is None
    over = route([(900.0, "Elm Street", "2"), (101.0, "Georgia Avenue", "4")])
    assert held_busy.note(*over, None)["lts4_m"] == pytest.approx(101.0)
    # A sidewalk ridden beside an LTS 4 road is not the road.
    walk = route([(900.0, "Elm Street", "2"), (300.0, "Lynn Street", "4", True)])
    assert held_busy.note(*walk, None) is None
    # LTS 3 is Trailmaxxing's to ride (Novice and Nervous flags it; this flag does not).
    busy = route([(900.0, "Elm Street", "2"), (800.0, "Edgar Road", "3")])
    assert held_busy.note(*busy, None) is None


def test_avoid_counts_and_names_the_level_and_an_unnamed_road_has_no_name() -> None:
    pieces, classes = route(
        [(200.0, None, "5"), (50.0, "Elm Street", "1"), (150.0, "Route 29", "4")]
    )
    note = held_busy.note(pieces, classes, None)
    assert note["lts4_m"] == pytest.approx(350.0)
    assert note["busiest"] == {
        "name": None,
        "metres": 200.0,
        "level": 5,
        "from": [round(pieces[0].lon, 6), 39.2],
        "to": [round(pieces[0].lon, 6), 39.2],
    }
