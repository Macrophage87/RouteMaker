"""`manage.py rating_records` (`core.rating_records`): agency records beside the roads to rate,
each on its own street, for the raters and nobody else."""

from __future__ import annotations

import gzip
import json
from io import StringIO
from pathlib import Path

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError

REPO = Path(__file__).resolve().parents[1]
LON, LAT = -74.0, 40.7
STEP = 0.001  # about 84 m east


def encoded(points) -> str:
    """(lon, lat) as an encoded polyline, the way PostGIS writes one."""
    text, before = "", (0, 0)
    for lon, lat in points:
        now = (round(lat * 1e5), round(lon * 1e5))
        for value in (now[0] - before[0], now[1] - before[1]):
            value = ~(value << 1) if value < 0 else value << 1
            while value >= 32:
                text += chr((value & 31 | 32) + 63)
                value >>= 5
            text += chr(value + 63)
        before = now
    return text


def east(at: int, north: float = 0.0) -> list[list[float]]:
    return [[LON + at * STEP, LAT + north], [LON + (at + 1) * STEP, LAT + north]]


def way(number, line, group="G0000001", name="Main Street", highway="tertiary", **more) -> dict:
    return {
        "osm_way_id": number, "group": group, "area": "new-york-city", "lon": line[0][0],
        "lat": line[0][1], "length_m": 84.0, "pieces": 1,
        "tags": {"highway": highway, "name": name},
        "facts": {"path": False}, "line": encoded(line), **more,
    }  # fmt: skip


@pytest.fixture
def rate(tmp_path):
    def run(ways: list[dict], records: list[dict], out="out", others=()):
        folder = tmp_path / "to-rate"
        folder.mkdir(exist_ok=True)
        groups = {}
        for w in ways:
            groups.setdefault(w["group"], {k: w[k] for k in ("group", "area", "facts", "tags")})
        write(folder / "ways-to-rate.jsonl.gz", ways)
        write(folder / "groups-to-rate.jsonl.gz", groups.values())
        write(folder / "other-roads.jsonl.gz", others)
        write(tmp_path / "records.jsonl.gz", records)
        said = StringIO()
        call_command(
            "rating_records", "--to-rate", str(folder), "--records",
            str(tmp_path / "records.jsonl.gz"), "--out", str(tmp_path / out), stdout=said,
        )  # fmt: skip
        read = {n: lines(tmp_path / out / f"{n}-to-rate.jsonl.gz") for n in ("ways", "groups")}
        return {w["osm_way_id"]: w for w in read["ways"]}, read["groups"], said.getvalue()

    return run


def write(path, rows) -> None:
    with gzip.open(path, "wt") as file:
        file.writelines(json.dumps(r) + "\n" for r in rows)


def lines(path) -> list[dict]:
    with gzip.open(path, "rt") as file:
        return [json.loads(line) for line in file]


def test_a_street_reads_the_record_along_it_and_not_the_ones_beside_or_across(rate):
    ways, groups, said = rate(
        [way(1, east(0)), way(2, east(0, 0.00005), "G0000002", "Main Street path", "cycleway")],
        [
            {"source": "City", "line": east(0, 0.00005), "speed_mph": 25, "lanes": "2 one way"},
            {"source": "City", "line": east(0, 0.0004), "speed_mph": 45},  # the next street
            {
                "source": "City",
                "line": [[LON + STEP / 2, LAT - 0.01], [LON + STEP / 2, LAT + 0.01]],
                "speed_mph": 55,
            },
        ],
    )
    assert ways[1]["agency_records"] == [{"source": "City", "speed_mph": 25, "lanes": "2 one way"}]
    assert "agency_records" not in ways[2], "a path beside the street has no record of its own"
    assert groups[0]["agency_records"] == ways[1]["agency_records"]
    assert "1 of 2 ways" in said


def test_a_group_is_split_where_the_records_differ_and_keeps_its_ways_without_one(rate):
    ways, groups, said = rate(
        [way(n, east(n), count=900 + n) for n in range(5)],
        [
            {"source": "County", "line": east(n), "speed_mph": s}
            for n, s in ((0, 25), (1, 25), (3, 40))
        ],
    )
    assert [ways[n]["group"][-2:] for n in range(5)] == [".1", ".1", ".1", ".2", ".1"]
    calm, fast = groups
    assert calm["ways"] == 4 and fast["ways"] == 1
    assert calm["agency_records"] == [{"source": "County", "speed_mph": 25, "on_ways": 2}]
    assert fast["agency_records"] == [{"source": "County", "speed_mph": 40}]
    assert calm["count_per_day"] == {"min": 900, "median": 902, "max": 904}
    assert calm["tags"] == fast["tags"] and calm["miles"] == 0.21
    assert "1 groups are now 2" in said


def test_a_width_or_a_measured_speed_shows_as_a_range_and_splits_no_group(rate):
    _, groups, _ = rate(
        [way(n, east(n)) for n in range(3)],
        [
            *({"source": "City", "line": east(n), "speed_mph": 25} for n in (1, 2)),
            {"source": "City", "line": east(0), "width_ft": 26},
            {"source": "City", "line": east(1), "width_ft": 34},
            {"source": "City", "line": east(1), "speed_85th_mph": 31},
            {"source": "City", "point": [LON + STEP / 2, LAT], "calming": "speed hump"},
        ],
    )
    assert [g["agency_records"] for g in groups] == [
        [
            {"source": "City", "calming": "speed hump", "on_ways": 1},
            {"source": "City", "speed_mph": 25, "on_ways": 2},
            {"source": "City", "speed_85th_mph": 31, "on_ways": 1},
            {"source": "City", "width_ft": [26, 34], "on_ways": 2},
        ]
    ]


def test_speeds_that_differ_are_listed_with_who_gives_them_and_how_old_each_source_is(rate):
    known = {"path": False, "speed_mph": 30, "speed_source": "penndot", "count_source": "ddot"}
    law = {"path": False, "speed_mph": 25, "speed_source": "legal default"}
    tags = {"highway": "tertiary", "name": "Main Street", "maxspeed": "25 mph"}
    _, groups, _ = rate(
        [
            way(1, east(0), facts=known, tags=tags),
            way(2, east(5), "G0000002", facts=law),
            way(3, east(9), "G0000003", facts=known),
            way(4, east(13), "G0000004", facts=law, tags={**tags, "maxspeed": "50 km/h"}),
        ],
        [
            {"source": "City", "line": east(0), "speed_mph": 25},
            {"source": "City", "line": east(5), "speed_mph": 35},
            {"source": "City", "line": east(9), "speed_mph": 30},
            {"source": "City", "line": east(13), "speed_mph": 25},
            {"source": "City", "dated": "signs surveyed 2024"},
            {"source": "penndot", "dated": "2026"},
            {"source": "OpenStreetMap", "dated": "edited any time"},
            {"source": "Elsewhere", "dated": "2001"},
        ],
    )
    differ, default, agree, metric = groups
    assert metric["speeds_differ"] == {"25": ["City"], "31": ["OpenStreetMap"]}
    assert differ["speeds_differ"] == {"25": ["City", "OpenStreetMap"], "30": ["penndot"]}
    assert differ["dated"] == {
        "City": "signs surveyed 2024", "OpenStreetMap": "edited any time", "penndot": "2026"
    }  # fmt: skip
    assert "speeds_differ" not in default and default["dated"] == {"City": "signs surveyed 2024"}
    assert "speeds_differ" not in agree


def test_a_count_at_a_point_goes_to_its_own_street(rate):
    cross = [[LON, LAT - 0.0005], [LON, LAT + 0.0005]]
    corner = [LON + 0.0001, LAT + 0.0001]
    ways, _, _ = rate(
        [way(1, east(0), name="N 5th Street"), way(2, cross, "G0000002", "Oak Avenue")],
        [
            {"source": "A", "point": corner, "street": "5 ST", "count": 1200, "year": 2024},
            {"source": "B", "point": corner, "street": "OAK AV", "count": 300},
            {"source": "C", "point": corner, "count": 9000},  # either street's
            {"source": "D", "point": corner, "street": "ELM ST", "count": 9000},
            {"source": "E", "point": [LON + STEP * 0.8, LAT + 0.0001], "count": 1100},
        ],
    )
    assert [r["source"] for r in ways[1]["agency_records"]] == ["A", "E"]
    assert [r["source"] for r in ways[2]["agency_records"]] == ["B"]


def test_a_highways_record_is_not_the_streets_beside_it(rate):
    highway = {"tags": {"highway": "motorway", "ref": "I 278"}, "line": encoded(east(0, 0.0001))}
    ways, _, _ = rate(
        [way(1, east(0), name="3rd Avenue"), way(2, east(3))],
        [
            {"source": "State", "line": east(0, 0.0001), "count": 150_000},
            {"source": "City", "point": [LON + STEP / 2, LAT + 0.0002], "count": 150_000},
            {"source": "State", "line": east(0, 0.00002), "count": 9000, "street": "3 AVE"},
        ],
        others=[highway],
    )
    assert ways[1]["agency_records"] == [{"source": "State", "count": 9000, "street": "3 AVE"}]


def test_on_ways_counts_ways_and_not_their_counts(rate):
    at = [[LON + STEP * x, LAT] for x in (0.3, 0.5, 0.7)]
    _, groups, _ = rate(
        [way(n, east(n)) for n in range(3)],
        [{"source": "C", "point": p, "count": 300 + n} for n, p in enumerate(at)],
    )
    assert groups[0]["agency_records"] == [
        {"source": "C", "count_per_day": [300, 302], "on_ways": 1}
    ]


def shoulder(ways: list[dict]) -> dict:
    return {n: w.get("agency_records") for n, w in ways.items()}


def test_a_country_roads_shoulder_is_the_narrower_side_or_a_one_ways_right(rate):
    survey = {"source": "State", "line": east(0), "year": 2022}
    sides = [{**survey, "shoulder_left_ft": 2}, {**survey, "shoulder_right_ft": 8}]
    back = encoded(east(0)[::-1])
    one_way = {"path": False, "oneway": True}
    reverse = {"highway": "tertiary", "oneway": "-1"}
    said = lambda ft: [{"source": "State", "shoulder_ft": ft, "year": 2022}]  # noqa: E731
    for more, ft in (
        ({}, 2),
        ({"facts": one_way}, 8),
        ({"facts": one_way, "line": back}, 2),  # drawn the other way: the line's left
        ({"facts": one_way, "tags": reverse}, 2),
    ):
        ways, _, _ = rate([way(1, east(0), count=2000) | more], sides)
        assert shoulder(ways) == {1: said(ft)}


def test_a_side_that_is_not_known_is_never_read_as_none(rate):
    survey = {"source": "State", "line": east(0), "shoulder_right_ft": 6, "shoulder_left_ft": None}
    known = {"source": "State", "shoulder_ft": 6, "shoulder_known": "one side only"}
    assert shoulder(rate([way(1, east(0), count=2000)], [survey])[0]) == {1: [known]}
    against = way(1, east(0)[::-1], count=2000, facts={"path": False, "oneway": True})
    assert shoulder(rate([against], [survey])[0]) == {1: None}


@pytest.mark.parametrize("order", [1, -1])
def test_the_next_stretchs_shoulder_does_not_replace_the_ways_own(rate, order):
    own = {"source": "S", "line": east(0), "speed_mph": 55}
    own |= {"shoulder_left_ft": 2, "shoulder_right_ft": 8, "year": 2022}
    middle = (east(0)[0][0] + east(0)[-1][0]) / 2 + 3 / 82_700
    onward = [[middle, east(0)[0][1]], [middle + 0.002, east(0)[0][1]]]
    beyond = {"source": "S", "line": onward, "speed_mph": 35, "shoulder_left_ft": 10, "year": 2004}
    ways, _, _ = rate([way(1, east(0), count=2000)], [own, beyond][::order])
    assert sorted(ways[1]["agency_records"], key=len) == [
        {"source": "S", "speed_mph": 55, "year": 2022},
        {"source": "S", "shoulder_ft": 2, "year": 2022},
    ]


def test_a_side_not_known_does_not_split_a_group_and_is_said(rate):
    one = {"source": "S", "line": east(0), "shoulder_right_ft": 0}
    both = {"source": "S", "line": east(1), "shoulder_left_ft": 2, "shoulder_right_ft": 2}
    _, groups, _ = rate([way(n, east(n), count=2000) for n in range(2)], [one, both])
    assert [g["agency_records"] for g in groups] == [
        [
            {"source": "S", "shoulder_ft": 0, "shoulder_known": "one side only", "on_ways": 1},
            {"source": "S", "shoulder_ft": 2, "on_ways": 1},
        ]
    ]


@pytest.mark.parametrize(
    "more, given",
    [
        ({"count": 401}, True),
        ({"count": 400}, False),
        ({"count_estimate": {"aadt": 90, "source": "census"}}, False),
        ({}, True),  # traffic unknown
        ({"count": 5000, "facts": {"path": False, "town": True}}, False),
    ],
)
def test_a_shoulder_is_given_only_where_it_can_move_a_level(rate, more, given):
    record = {"source": "S", "line": east(0), "speed_mph": 55}
    record |= {"shoulder_left_ft": 6, "shoulder_right_ft": 6}
    ways, _, _ = rate([way(1, east(0), **more)], [record])
    assert ways[1]["agency_records"][0] == {"source": "S", "speed_mph": 55}
    assert [r["shoulder_ft"] for r in ways[1]["agency_records"][1:]] == [6] * given


def test_a_real_shoulder_splits_a_group_and_a_foot_more_does_not(rate):
    _, groups, _ = rate(
        [way(n, east(n), count=2000) for n in range(4)],
        [
            {"source": "S", "line": east(n), "shoulder_left_ft": ft, "shoulder_right_ft": ft}
            for n, ft in enumerate((0, 3, 4, 8))
        ],
    )
    assert [g["agency_records"] for g in groups] == [
        [{"source": "S", "shoulder_ft": [0, 3]}],
        [{"source": "S", "shoulder_ft": [4, 8]}],
    ]


@pytest.mark.parametrize(
    "ours, theirs",
    [("14th Street Northwest", "14TH ST NW"), ("Mount Vernon Avenue", "MT VERNON AV")],
)
def test_a_street_is_known_by_its_agencys_spelling(rate, ours, theirs):
    record = {"source": "City", "point": east(0)[0], "street": theirs, "count": 500}
    ways, _, _ = rate([way(1, east(0), name=ours)], [record])
    assert ways[1]["agency_records"]


def test_a_road_of_two_numbers_is_known_by_either(rate):
    row = way(1, east(0))
    row["tags"]["ref"] = "US 1;US 9"
    record = {"source": "City", "point": east(0)[0], "street": "US 9", "count": 500}
    assert rate([row], [record])[0][1]["agency_records"]


def test_counts_near_alike_are_one_statement_with_their_range(rate):
    _, groups, _ = rate(
        [way(1, east(0)), way(2, east(1))],
        [
            {"source": "State", "line": east(0), "count": 1010, "year": 2019},
            {"source": "State", "line": east(1), "count": 1030, "year": 2024},
        ],
    )
    assert len(groups) == 1
    assert groups[0]["agency_records"] == [
        {"source": "State", "count_per_day": [1010, 1030], "years": [2019, 2024]}
    ]


@pytest.mark.parametrize(
    "line, out, why",
    [
        (east(0), "to-rate", "another folder"),
        (east(0), REPO / "rated", "which is public"),
        (east(0)[:1], "out", "line 1: no source, or no line"),
    ],
)
def test_it_refuses_and_leaves_nothing(rate, tmp_path, line, out, why):
    with pytest.raises(CommandError, match=why):
        rate([way(1, east(0))], [{"source": "City", "line": line, "speed_mph": 25}], out)
    assert not (REPO / "rated").exists()
    assert not list(tmp_path.glob("**/*.part")) and not list(tmp_path.glob("out/*"))
