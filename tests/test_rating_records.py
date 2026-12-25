"""`manage.py rating_records` (`core.rating_records`): agency records beside the roads to rate,
each on its own street, for the raters and nobody else."""

from __future__ import annotations

import gzip
import json
from io import StringIO

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError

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
    def run(ways: list[dict], records: list[dict], out="out"):
        folder = tmp_path / "to-rate"
        folder.mkdir(exist_ok=True)
        groups = {}
        for w in ways:
            groups.setdefault(w["group"], {k: w[k] for k in ("group", "area", "facts", "tags")})
        write(folder / "ways-to-rate.jsonl.gz", ways)
        write(folder / "groups-to-rate.jsonl.gz", groups.values())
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
    "change, out, why",
    [({"line": None}, "out", "no lines"), ({}, "to-rate", "another folder")],
)
def test_it_refuses_and_leaves_nothing(rate, tmp_path, change, out, why):
    row = {k: v for k, v in (way(1, east(0)) | change).items() if v is not None}
    with pytest.raises(CommandError, match=why):
        rate([row], [{"source": "City", "line": east(0), "speed_mph": 25}], out)
    assert not list(tmp_path.glob("**/*.part")) and not list(tmp_path.glob("out/*"))
