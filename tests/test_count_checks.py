"""Counts that look wrong, flagged as information only (pipeline.count_checks; the 2026-12 look
at Calvert St NW: 32,676 a day, up from 10,030 in 2020, on one lane each way)."""

from __future__ import annotations

from types import SimpleNamespace

from pipeline import aadt_smoothing, count_checks
from pipeline.conflation import Match


def test_calvert_street_west_of_connecticut_is_flagged_twice() -> None:
    found = count_checks.flags(32676, lanes=1, oneway=False, older=10030, older_year=2020)
    assert found == [
        "3.3 times the 2020 count (10,030)",
        "over 20,000 a day on 2 through lanes",
    ]
    assert count_checks.check_text(found) == "; ".join(found)


def test_a_count_far_below_the_older_one_is_flagged_too() -> None:
    assert count_checks.flags(4000, lanes=2, older=12000) == ["0.3 times the older count (12,000)"]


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
        "2.2 times the street's counts nearby (4,000)"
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
        "7.8 times the street's counts nearby (4,200)"
    )


# -- the rebuild's wiring (`pipeline.run.volume_check`, review of PR #1730) -------------------


def _context(match_source: str | None, block_aadt: int | None, medians=None) -> SimpleNamespace:
    facts = SimpleNamespace(aadt=block_aadt, aadt_year=2020)
    match = None if match_source is None else Match(1, "f1", 32676, match_source, 2024, 1.0)
    return SimpleNamespace(
        aadt_by_way={1: match} if match else {},
        road_facts_by_way={1: facts},
        smoothing_report=SimpleNamespace(medians=medians or {}),
    )


def test_the_rebuild_takes_the_block_s_count_as_the_older_one_beside_a_count_line() -> None:
    from pipeline import run

    stress = SimpleNamespace(volume_aadt=32676, lanes=1, lanes_fewer=None, oneway=False)
    # A count line's newer count beside the District block's 2020 one: compared.
    assert run.volume_check(1, stress, _context("ddot", 10030)) == (
        "3.3 times the 2020 count (10,030); over 20,000 a day on 2 through lanes"
    )
    # The count is the block's own (the inventory's): nothing older to compare with.
    assert run.volume_check(1, stress, _context("inventory", 10030)) == (
        "over 20,000 a day on 2 through lanes"
    )
    # No count line on the way, or a block with no count: likewise.
    assert run.volume_check(1, stress, _context(None, 10030)) == (
        "over 20,000 a day on 2 through lanes"
    )
    assert run.volume_check(1, stress, _context("ddot", None)) == (
        "over 20,000 a day on 2 through lanes"
    )
    # The street's median nearby, from the smoothing report.
    quiet = SimpleNamespace(volume_aadt=9000, lanes=1, lanes_fewer=None, oneway=False)
    assert run.volume_check(1, quiet, _context("ddot", 8000, {1: 4000})) == (
        "2.2 times the street's counts nearby (4,000)"
    )
    # A report from an older checkpoint has no medians; a way with no count is not checked.
    old = SimpleNamespace(aadt_by_way={}, road_facts_by_way={}, smoothing_report=None)
    assert run.volume_check(1, quiet, old) is None
    assert run.volume_check(1, SimpleNamespace(volume_aadt=None), old) is None


def test_the_check_is_written_to_its_column() -> None:
    from test_segment_copy import fixture_rows

    from pipeline import writers

    columns = [c.strip() for c in writers.SEGMENT_COLUMNS.split(",")]
    row = dict(next(iter(fixture_rows(1))), volume_check="3.3 times the 2020 count (10,030)")
    values = writers._segment_values(row)
    assert len(values) == len(columns)
    assert values[columns.index("volume_check")] == "3.3 times the 2020 count (10,030)"
