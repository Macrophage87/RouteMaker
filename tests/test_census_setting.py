"""The Census setting file made inside the rebuild from the ways it built
(`pipeline.census_setting`): every area of the build, one entry a road, warning-only."""

from __future__ import annotations

import gzip
import json
import logging
import math
import zipfile
from pathlib import Path
from types import SimpleNamespace

import numpy as np
from test_setting import FIELDS, dbf

from pipeline import census_setting
from pipeline.chunks import STATE_FIPS
from routemaker import setting

# Half a mile, in degrees of latitude.
HALF_MILE_LAT = setting.RADIUS_M / 111_132.954


def way(osm_id, coordinates, highway="residential"):
    return SimpleNamespace(osm_id=osm_id, tags={"highway": highway}, coordinates=coordinates)


def write_state(directory: Path, state: str, blocks, jobs=()) -> None:
    """A state's blocks file (rows of geoid, lon, lat, people, homes) and its jobs file."""
    rows = [(g, f"{lat:+.7f}", f"{lon:+.7f}", p, h) for g, lon, lat, p, h in blocks]
    with zipfile.ZipFile(directory / setting.blocks_file_name(STATE_FIPS[state]), "w") as out:
        out.writestr("blocks.dbf", dbf(FIELDS, rows))
    with gzip.open(directory / setting.wac_file_name(state), "wt") as out:
        out.write("w_geocode,C000\n" + "".join(f"{g},{n}\n" for g, n in jobs))


def test_the_file_names_are_the_ones_the_box_downloads():
    assert setting.blocks_file_name(STATE_FIPS["DE"]) == "tl_2020_10_tabblock20.zip"
    assert setting.wac_file_name("DE") == "de_wac_S000_JT00_2023.csv.gz"


def test_a_band_takes_its_own_latitude_so_florida_is_measured_true():
    # Naples: a block 0.52 mi east of a north-south street. Projected about 39 N (the one
    # projection count_around takes) the east-west miles shrink by a seventh and it reads
    # inside half a mile; in its own band it is outside.
    lat = 26.15
    east = 0.52 * 1609.344 / (111_132.954 * math.cos(math.radians(lat)))
    street = [(1, [(-81.80, lat - 0.01), (-81.80, lat + 0.01)])]
    block = (-81.80 + east, lat, 100, 40, 0)
    assert setting.count_around(street, [block])[1][0] == 100
    banded = setting.count_by_band(street, [block[0]], [block[1]], [block[2:]])
    assert banded[1][0] == 0


def test_banded_counts_match_the_one_projection_near_its_latitude():
    ways = [(1, [(-77.02, 38.90), (-76.98, 38.90)]), (2, [(-77.05, 38.95), (-77.05, 38.97)])]
    blocks = [(-77.00, 38.901, 120, 60, 30), (-77.051, 38.96, 7, 3, 0), (-77.3, 38.9, 9, 9, 9)]
    one = setting.count_around(ways, blocks, reference_latitude=38.5)
    banded = setting.count_by_band(
        ways, [b[0] for b in blocks], [b[1] for b in blocks], [b[2:] for b in blocks]
    )
    assert one == banded
    assert banded[1][:3] == [120, 60, 30] and banded[2][:3] == [7, 3, 0]


def test_a_block_in_the_margin_of_the_next_band_still_counts():
    # The way is in the 39 band; the block just south of 39 N is in the 38 band's
    # latitudes, inside half a mile.
    ways = [(1, [(-77.0, 39.001), (-76.99, 39.001)])]
    banded = setting.count_by_band(ways, [-76.995], [39.001 - HALF_MILE_LAT / 2], [(5, 2, 1)])
    assert banded[1][:3] == [5, 2, 1]


def areas():
    from shapely.geometry import box

    return [
        ("dc-baltimore", box(-78.05, 38.2, -76.02, 39.72)),
        ("western-md-pittsburgh", box(-80.53, 39.72, -78.6, 41.18)),
        ("maryland-delaware", box(-76.02, 37.88, -75.03, 39.86)),
    ]


def test_make_counts_every_area_of_the_build_from_its_own_ways(tmp_path, caplog):
    census = tmp_path / "census"
    census.mkdir()
    write_state(census, "DC", [("110010001001000", -77.0, 38.901, 120, 60)])
    write_state(census, "MD", [("240010001001000", -76.5, 39.3, 0, 0)], [("240010001001000", 40)])
    # Triumph Rd, Greene County PA: the area the PC's old extract never had.
    write_state(census, "PA", [("420590001001000", -80.2, 39.9, 35, 15)])
    write_state(census, "DE", [("100010001001000", -75.5, 39.16, 0, 0)])
    ways = [
        way(100, [(-77.02, 38.90), (-76.98, 38.90)]),
        way(101, [(-76.51, 39.29), (-76.49, 39.31)]),
        way(200, [(-77.04, 38.91), (-77.03, 38.91)], "cycleway"),
        way(300, [(-80.21, 39.89), (-80.19, 39.91)]),
        way(400, [(-75.51, 39.15), (-75.49, 39.17)]),
    ]
    out = tmp_path / "work" / "setting.json"

    with caplog.at_level(logging.INFO, logger="pipeline.census_setting"):
        counts = census_setting.make(ways, census, ("DC", "MD", "PA", "DE"), out, areas())

    assert counts[100][:3] == [120, 60, 0]
    assert counts[101][:3] == [0, 0, 40]
    assert counts[300][:3] == [35, 15, 0]
    assert counts[400][:3] == [0, 0, 0]
    assert 200 not in counts, "a cycleway has no Setting line"
    assert json.loads(out.read_text()) == {str(k): v for k, v in counts.items()}
    text = caplog.text
    assert "dc-baltimore: 2 of 2 roads counted, 2 with people, homes or jobs near" in text
    assert "western-md-pittsburgh: 1 of 1 roads counted, 1 with people" in text
    # Delaware's file holds a block with no one and no job: the area is named in a warning.
    warnings = [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]
    assert any("maryland-delaware got no one and no job near any road" in w for w in warnings)
    assert not any("dc-baltimore got" in w for w in warnings)


def test_a_road_in_two_areas_boxes_is_reported_once():
    from shapely.geometry import box

    overlapping = [("one", box(0, 0, 2, 2)), ("two", box(1, 1, 3, 3))]
    roads = [(1, [(1.5, 1.5), (1.6, 1.6)]), (2, [(2.5, 2.5), (2.6, 2.6)]), (3, [(9, 9), (9, 8)])]
    report = census_setting.area_report(roads, {1: [1, 0, 0, 1.0]}, overlapping)
    assert report["one"] == (1, 1, 1)
    assert report["two"] == (1, 0, 0)
    assert report["outside the areas"] == (1, 0, 0)
    assert sum(row[0] for row in report.values()) == len(roads)


def test_a_missing_state_file_makes_nothing_and_warns(tmp_path, caplog):
    write_state(tmp_path, "DC", [("110010001001000", -77.0, 38.901, 120, 60)])
    out = tmp_path / "setting.json"

    with caplog.at_level(logging.WARNING, logger="pipeline.census_setting"):
        found = census_setting.make(
            [way(100, [(-77.02, 38.90), (-76.98, 38.90)])], tmp_path, ("DC", "DE"), out
        )

    assert found is None and not out.exists()
    assert "tl_2020_10_tabblock20.zip, de_wac_S000_JT00_2023.csv.gz missing" in caplog.text


def test_a_failing_area_report_keeps_the_counts_and_the_file(tmp_path, caplog, monkeypatch):
    """The per-area report is a diagnostic: its error is a warning, never lost counts."""
    write_state(tmp_path, "DC", [("110010001001000", -77.0, 38.901, 120, 60)])
    out = tmp_path / "work" / "setting.json"

    def broken(*args, **kwargs):
        raise ValueError("a bad outline")

    monkeypatch.setattr(census_setting, "area_report", broken)
    with caplog.at_level(logging.WARNING, logger="pipeline.census_setting"):
        counts = census_setting.make(
            [way(100, [(-77.02, 38.90), (-76.98, 38.90)])], tmp_path, ("DC",), out, areas()
        )

    assert counts[100][:3] == [120, 60, 0]
    assert json.loads(out.read_text()) == {"100": counts[100]}
    assert "no per-area report" in caplog.text


def test_the_joined_areas_are_placed_by_their_outlines(tmp_path):
    outline = tmp_path / "x-outline.geojson"
    outline.write_text(
        json.dumps({"type": "Polygon", "coordinates": [[[0, 0], [1, 0], [1, 1], [0, 1], [0, 0]]]})
    )
    shapes = census_setting.area_shapes(
        (10, 10, 11, 11),
        {"x": {"boxes": ((0, 0, 5, 5),), "outline": outline}},
        {"dc-baltimore": (10, 10, 11, 11), "southwest-florida": (20, 20, 21, 21)},
    )
    assert [name for name, _ in shapes] == ["dc-baltimore", "x", "southwest-florida"]
    assert shapes[1][1].bounds == (0, 0, 1, 1), "the outline, not the box"


def test_memory_a_band_holds_only_its_blocks(monkeypatch):
    # count_by_band indexes one band's nearby blocks at a time.
    seen = []
    real = setting._count

    def spy(ways, xs, ys, values, project):
        seen.append(len(xs))
        return real(ways, xs, ys, values, project)

    monkeypatch.setattr(setting, "_count", spy)
    lats = np.array([26.1, 26.2, 39.0, 39.1, 40.5])
    lons = np.array([-81.8, -81.8, -77.0, -77.0, -80.0])
    values = np.ones((5, 3), dtype=np.int64)
    ways = [(1, [(-81.8, 26.1), (-81.8, 26.2)]), (2, [(-77.0, 39.0), (-77.0, 39.1)])]
    setting.count_by_band(ways, lons, lats, values)
    assert sorted(seen) == [2, 2]
