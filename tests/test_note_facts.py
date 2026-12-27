"""A Why note's lanes and count against the way's facts (pipeline.note_facts; the 2026-12 look
at Calvert St NW, rated 3 on "2 lanes each way" where the map has 2 lanes one way and 1 the
other), and the export scan that lists them for a re-rate."""

from __future__ import annotations

import csv
import sqlite3

import pytest
from rebuild_fixtures import REPO

from pipeline import note_facts

SCRIPT = REPO / "scripts" / "analysis" / "note_fact_mismatches.py"


@pytest.mark.parametrize(
    ("note", "said"),
    [
        ("Bridge, 2 lanes each way, 25 mph", {"lanes_each_way": (2,)}),
        ("one lane each way, sharrows", {"lanes_each_way": (1,)}),
        ("Two lanes in each direction, posted 30", {"lanes_each_way": (2,)}),
        ("a lane each way plus a turn lane", {"lanes_each_way": (1,)}),
        ("2 to 3 lanes each way", {"lanes_each_way": (2, 3)}),
        ("Primary, 4 lanes, 35 mph", {"lanes_total": (4,)}),
        ("A two-lane road through the park", {"lanes_total": (2,)}),
        ("about 9,000 cars a day", {"count": (9000, 9000)}),
        ("12k vehicles/day", {"count": (12000, 12000)}),
        ("8,000 to 15,000 cars a day", {"count": (8000, 15000)}),
        ("8-15k cars a day", {"count": (8000, 15000)}),
        ("30,000+ a day", {"count": (30000, None)}),
        # Not the rater's own statement of the road, or not a count.
        ("map tags 4 lanes but the agency shows one", {}),
        ("a single lane, 25 mph, 2020 rebuild", {}),
    ],
)
def test_the_forms_raters_write_facts_in(note, said) -> None:
    assert note_facts.stated(note) == said


def test_lanes_each_way_on_a_road_whose_directions_differ_disagree() -> None:
    assert note_facts.disagreements("Bridge, 2 lanes each way", lanes=2, lanes_fewer=1) == [
        "says 2 lanes each way, the map has 2 one way, 1 the other"
    ]
    assert note_facts.disagreements("2 lanes each way", lanes=1) == [
        "says 2 lanes each way, the map has 1 each way"
    ]
    assert note_facts.disagreements("2 lanes each way", lanes=2) == []
    assert note_facts.disagreements("1 to 2 lanes each way", lanes=2, lanes_fewer=1) == []


def test_lanes_in_all_are_read_either_way_and_called_wrong_only_when_neither_fits() -> None:
    assert note_facts.disagreements("2 lanes", lanes=1) == []  # one each way
    assert note_facts.disagreements("2 lanes", lanes=2) == []  # two a direction
    assert note_facts.disagreements("3 lanes", lanes=2, lanes_fewer=1) == []
    assert note_facts.disagreements("4 lanes", lanes=3) == ["says 4 lanes, the map has 3 each way"]
    assert note_facts.disagreements("Two lanes one-way", lanes=1, oneway=True) == [
        "says 2 lanes, the map has 1 in this direction"
    ]


def test_a_divided_road_s_lanes_in_all_fit_one_carriageway_of_half() -> None:
    # One side of a divided road is a one-way way: its whole road has twice its lanes.
    assert note_facts.disagreements("a 4-lane divided road", lanes=2, oneway=True) == []
    assert note_facts.disagreements("4 lanes", lanes=1, oneway=True) == [
        "says 4 lanes, the map has 1 in this direction"
    ]
    # A note that calls the road one-way gives this direction's lanes only.
    assert note_facts.disagreements("4 lanes, a one-way street", lanes=2, oneway=True) == [
        "says 4 lanes, the map has 2 in this direction"
    ]


def test_lanes_in_both_directions_are_read_in_all_or_each_way() -> None:
    assert note_facts.stated("4 lanes in both directions") == {"lanes_total": (4,)}
    assert note_facts.disagreements("4 lanes in both directions", lanes=2) == []
    assert note_facts.disagreements("4 lanes in both directions", lanes=4) == []
    assert note_facts.disagreements("4 lanes in both directions", lanes=1) == [
        "says 4 lanes, the map has 1 each way"
    ]


def test_a_decimal_count_is_read_not_an_error() -> None:
    assert note_facts.stated("2.5 to 3k cars a day") == {"count": (2500, 3000)}
    assert note_facts.stated("about 2500.5 cars a day") == {"count": (2500, 2500)}


def test_a_count_more_than_a_fifth_off_disagrees() -> None:
    assert note_facts.disagreements("about 10,000 cars a day", lanes=1, count=32676) == [
        "says 10,000 a day, the count is 32,676"
    ]
    assert note_facts.disagreements("about 10,000 cars a day", lanes=1, count=11900) == []
    assert note_facts.disagreements("8,000 to 15,000 cars a day", lanes=1, count=17000) == []
    assert note_facts.disagreements("30,000+ a day", lanes=2, count=90000) == []
    # No count on the way, or none in the note: not compared.
    assert note_facts.disagreements("about 10,000 cars a day", lanes=1) == []
    assert note_facts.disagreements("busy", lanes=1, count=32676) == []


@pytest.mark.parametrize(
    ("note", "said"),
    [
        ("One lane eastbound and two westbound, 25 mph", {"lanes_split": (2, 1)}),
        ("two westbound lanes and one eastbound lane", {"lanes_split": (2, 1)}),
        ("2 lanes one way, 1 the other", {"lanes_split": (2, 1)}),
        ("one lane in one direction and two in the other", {"lanes_split": (2, 1)}),
        ("one lane northbound and one southbound", {"lanes_each_way": (1,)}),
        # Lanes tied to one direction alone: not read, never as "each way".
        ("one lane eastbound, sharrows", {}),
        # The road's own one-wayness is not a direction.
        ("Two lanes one-way", {"lanes_total": (2,)}),
    ],
)
def test_lanes_by_direction_read_as_uneven_or_not_at_all(note, said) -> None:
    assert note_facts.stated(note) == said


def test_uneven_lanes_in_the_note_are_compared_as_uneven() -> None:
    note = "One lane eastbound and two westbound"
    assert note_facts.disagreements(note, lanes=2, lanes_fewer=1) == []
    assert note_facts.disagreements(note, lanes=1) == [
        "says 2 lanes one way, 1 the other, the map has 1 each way"
    ]


@pytest.mark.parametrize(
    ("note", "said"),
    [
        # Another road's count is not this road's.
        ("The highway above carries 40,000 a day; this street 3,000", {}),
        (
            "Quiet street, about 3,000 a day; the freeway carries 40,000 a day",
            {"count": (3000, 3000)},
        ),
        # Several counts: the one nearest "this street", else none.
        (
            "This street carries 3,000 cars a day, the avenue 9,000 cars a day",
            {"count": (3000, 3000)},
        ),
        ("about 4,000 a day here, 9,000 cars a day at the far end", {"count": (4000, 4000)}),
        ("4,000 cars a day at one end and 9,000 cars a day at the other", {}),
        # The same count twice is one count.
        ("about 9,000 cars a day (9,000 cars a day in 2019)", {"count": (9000, 9000)}),
    ],
)
def test_a_count_is_read_only_as_this_road_s(note, said) -> None:
    assert note_facts.stated(note) == said


def test_a_count_must_be_both_a_fifth_and_a_thousand_off() -> None:
    # 390 against 203 is half off, but fewer than a thousand cars: not called wrong.
    assert note_facts.disagreements("about 390 a day", lanes=1, count=203) == []
    assert note_facts.disagreements("about 2,100 cars a day", lanes=1, count=2892) == []
    assert note_facts.disagreements("about 2,100 cars a day", lanes=1, count=3200) == [
        "says 2,100 a day, the count is 3,200"
    ]


def test_one_lane_is_singular_in_the_mismatch() -> None:
    assert note_facts.disagreements("one lane, 25 mph", lanes=2, oneway=True) == [
        "says 1 lane, the map has 2 in this direction"
    ]
    assert note_facts.disagreements("1 lane each way", lanes=2) == [
        "says 1 lane each way, the map has 2 each way"
    ]


def _export(path) -> None:
    """A data export's `roads` layer, as much of it as the scan reads (`open_data.ROAD_FIELDS`)."""
    db = sqlite3.connect(path)
    db.execute(
        "CREATE TABLE roads (osm_way_id INTEGER, ordinal INTEGER, lts REAL, why TEXT, "
        "lanes INTEGER, lanes_fewer INTEGER, oneway BOOLEAN, aadt INTEGER, trail BOOLEAN)"
    )
    db.executemany(
        "INSERT INTO roads VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        [
            (1, 0, 3, "Bridge, 2 lanes each way, about 20,000 cars a day.", 2, 1, 0, 20000, 0),
            (1, 1, 3, "Bridge, 2 lanes each way, about 20,000 cars a day.", 2, 1, 0, 20000, 0),
            (2, 0, 2, "One lane each way, about 9,000 cars a day.", 1, None, 0, 9100, 0),
            (3, 0, 2.5, "One lane each way, 10,030 cars a day.", 1, None, 0, 32676, 0),
            (4, 0, 1, "Two lanes, a path.", 2, None, 0, None, 1),
            (5, 0, 2, None, 3, None, 0, None, 0),
        ],
    )
    db.commit()
    db.close()


def test_the_scan_lists_each_mismatched_way_once(tmp_path) -> None:
    import importlib.util

    spec = importlib.util.spec_from_file_location("note_fact_mismatches", SCRIPT)
    scan = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(scan)
    gpkg, out = tmp_path / "roads.gpkg", tmp_path / "mismatches.tsv"
    _export(gpkg)
    assert scan.main([str(gpkg), "--out", str(out)]) == 0
    rows = list(csv.DictReader(out.open(), delimiter="\t"))
    assert [(r["osm_way_id"], r["mismatch"]) for r in rows] == [
        ("1", "says 2 lanes each way, the map has 2 one way, 1 the other"),
        ("3", "says 10,030 a day, the count is 32,676"),
    ]


@pytest.mark.parametrize(
    ("note", "facts", "disagrees"),
    [
        ("At least two lanes this way at 35 mph.", {"lanes": 4, "oneway": True}, False),
        ("At least two lanes this way at 35 mph.", {"lanes": 1, "oneway": True}, False),
        ("Three or more lanes, one-way road, 40 mph.", {"lanes": 1, "oneway": True}, True),
        ("At least two lanes each way at 35 mph.", {"lanes": 3}, False),
        ("At least two lanes each way at 35 mph.", {"lanes": 1}, True),
        ("One lane in at least one direction at 35 mph.", {"lanes": 2}, False),
        ("Secondary road, 2 to 4 lanes.", {"lanes": 3, "oneway": True}, False),
        ("2 lanes each way plus a turn lane, posted 30.", {"lanes": 3}, False),
        ("2 lanes each way plus a turn lane, posted 30.", {"lanes": 1}, True),
        ("Two lanes each way, posted 30.", {"lanes": 3}, True),
        ("No more than two lanes each way.", {"lanes": 4}, True),
        ("One lane each way with no turn lane.", {"lanes": 3}, True),
        ("Quiet road, no more than 2,000 cars a day.", {"count": 20000}, True),
        ("Divided road, over 20,000 cars a day.", {"count": 31000}, False),
        ("Divided road, over 20,000 cars a day.", {"count": 9000}, True),
    ],
)
def test_a_figure_given_as_a_floor_or_a_range_is_not_a_disagreement(note, facts, disagrees):
    """The 2026-12-24 raters' words, listed as wrong on the beta (2026-12-27)."""
    found = note_facts.disagreements(note, **{"lanes": None, **facts})
    assert bool(found) == disagrees, found
