"""Counts that look wrong, flagged as information only (pipeline.count_checks; the 2026-12 look
at Calvert St NW: 32,676 a day, up from 10,030 in 2020, on one lane each way)."""

from __future__ import annotations

from types import SimpleNamespace

from pipeline import aadt_smoothing, count_checks
from pipeline.conflation import Match


def test_calvert_street_west_of_connecticut_is_flagged_twice() -> None:
    found = count_checks.flags(32676, lanes=1, oneway=False, older=10030, older_year=2020)
    assert found == [
        "3.3x the 2020 count (10,030)",
        "over 20,000 a day on 2 through lanes",
    ]
    assert count_checks.check_text(found) == "; ".join(found)


def test_a_count_far_below_the_older_one_is_flagged_too() -> None:
    assert count_checks.flags(4000, lanes=2, older=12000) == ["0.3x the older count (12,000)"]


def test_counts_that_look_right_are_not_flagged() -> None:
    assert count_checks.flags(15000, lanes=1, older=10000, older_year=2020) == []
    assert count_checks.flags(None, lanes=1) == []
    assert count_checks.check_text([]) is None
    # Two lanes each way carries more than one does; a divided road's carriageway (oneway
    # False) is the whole road's count, not one direction's.
    assert count_checks.flags(30000, lanes=2, oneway=False) == []
    # A road past the table is never flagged on its lanes.
    assert count_checks.flags(200000, lanes=4, oneway=False) == []


def test_the_through_lanes_of_both_directions_set_what_is_plausible() -> None:
    assert count_checks.through_lanes(2, 1, False) == 3
    assert count_checks.through_lanes(2, None, False) == 4
    assert count_checks.through_lanes(2, None, True) == 2
    assert count_checks.flags(25000, lanes=2, lanes_fewer=1) == []
    assert count_checks.flags(13000, lanes=1, oneway=True) == [
        "over 12,000 a day on 1 through lane"
    ]


def test_a_count_far_above_its_streets_counts_nearby_is_flagged() -> None:
    assert count_checks.flags(9000, lanes=1, street_median=4000) == [
        "2.2x the street's counts nearby (4,000)"
    ]
    assert count_checks.flags(7000, lanes=1, street_median=4000) == []


def _way(osm_id: int, x0: float) -> SimpleNamespace:
    # Ways of about 90 m along one street, end to end.
    return SimpleNamespace(
        osm_id=osm_id,
        tags={"highway": "residential", "name": "Calvert Street Northwest"},
        coordinates=[(-77.05 + x0, 38.92), (-77.05 + x0 + 0.001, 38.92)],
    )


def test_smoothing_reports_each_ways_street_median() -> None:
    ways = [_way(i, i * 0.001) for i in range(1, 6)]
    counts = {1: 4000, 2: 4200, 3: 32676, 4: 4100, 5: 4300}
    matches = {w: Match(w, f"f{w}", aadt, "ddot", 2024, 1.0) for w, aadt in counts.items()}
    _out, report = aadt_smoothing.smooth(ways, matches, {w: "DC" for w in counts})
    assert report.medians[3] == 4200
    assert count_checks.flags(32676, lanes=1, street_median=report.medians[3])[-1] == (
        "7.8x the street's counts nearby (4,200)"
    )
