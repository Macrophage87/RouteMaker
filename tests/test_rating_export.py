"""`manage.py rating_export` (`core.rating_export`) against a real segment table and extract: the
roads to rate in a named area, with their facts and never a level, and none lost unsaid."""

from __future__ import annotations

import gzip
import json
import sys
from io import StringIO
from pathlib import Path

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connection

from config import settings as config_settings
from core.rating_records import decode

db = pytest.mark.django_db(transaction=True)

NEW = (-80.5, 39.0)  # in west-virginia
HOME = (-77.03, 38.9)  # in dc-baltimore


def segment(schema, way, at=NEW, ordinal=0, metres=100.0, **columns) -> None:
    lon, lat = at
    wkt = f"LINESTRING({lon} {lat}, {lon + metres / 86_700.0} {lat})"
    # 4.5 (4 and a half) and the words of a rule: what must never reach a rater.
    columns = {"stress_tier": 4, "stress_rule": "SECRET RULE", "stress_half": True} | columns
    names = ["osm_way_id", "ordinal", "geometry", *columns]
    values = ["%s", "%s", "ST_GeomFromText(%s, 4326)", *(["%s"] * len(columns))]
    with connection.cursor() as cursor:
        cursor.execute(
            f"INSERT INTO {schema}.segment ({', '.join(names)}) VALUES ({', '.join(values)})",
            [way, ordinal, wkt, *columns.values()],
        )


def extract(path, ways: dict[int, dict]):
    import osmium
    from osmium.osm.mutable import Node, Way

    writer = osmium.SimpleWriter(str(path))
    writer.add_node(Node(id=1, location=NEW))
    writer.add_node(Node(id=2, location=HOME))
    for way, tags in ways.items():
        writer.add_way(Way(id=way, nodes=[1, 2], tags=tags))
    writer.close()
    return path


def lines(path) -> list[dict]:
    with gzip.open(path, "rt") as file:
        return [json.loads(line) for line in file]


@pytest.fixture
def new_area(segment_schemas, settings, tmp_path):
    live, _ = segment_schemas
    settings.COVERAGE_JOINED = {
        n: config_settings._joined_area(n) for n in ("west-virginia", "maryland-delaware")
    }
    facts = {
        "road_speed_mph": 55, "road_default_speed_mph": 55, "road_lanes": 1, "road_urban": False,
        "setting_homes": 10, "setting_jobs": 5, "setting_sq_mi": 0.5,
    }  # fmt: skip
    # Two ways of one road, counted near alike; the first in two pieces, the longer one's facts.
    segment(live, 10, metres=20, volume_aadt=9, volume_source="wvdoh", **facts | {"road_lanes": 2})
    segment(live, 10, ordinal=1, volume_aadt=810, volume_source="wvdoh", **facts)
    segment(live, 11, volume_aadt=790, volume_source="wvdoh", **facts)
    # The same road with no count and an estimate, the same road far away, another road.
    segment(live, 12, volume_estimate=json.dumps({"aadt": 700, "source": "census"}), **facts)
    segment(live, 13, (NEW[0] + 1, NEW[1]), volume_aadt=800, volume_source="wvdoh", **facts)
    segment(live, 14, stress_ratings=json.dumps({"agencies": [{"agency": "SECRET", "tier": 4}]}))
    # Rated already, closed to bikes, in the old area, and not in the extract.
    segment(live, 20, stress_adjustment_id="mine", stress_adjustment_note="SECRET note")
    segment(live, 21, map_class="barred")
    segment(live, 30, HOME)
    road = {"highway": "secondary", "name": "Creek Road", "note": "SECRET tag"}
    pbf = extract(
        tmp_path / "source.osm.pbf",
        {5: {"building": "yes"}, 10: road, 11: road, 12: road, 13: road}
        | {way: {"highway": "service"} for way in (14, 20, 21, 30)},
    )
    return live, pbf


def run(live, pbf, out, areas="west-virginia") -> str:
    said = StringIO()
    call_command(
        "rating_export", "--areas", areas, "--schema", live, "--pbf", str(pbf), "--out", str(out),
        stdout=said,
    )  # fmt: skip
    return said.getvalue()


@db
def test_the_roads_to_rate_are_grouped_with_their_facts_and_the_rest_counted(new_area, tmp_path):
    said = run(*new_area, tmp_path / "out")

    ways = {w["osm_way_id"]: w for w in lines(tmp_path / "out" / "ways-to-rate.jsonl.gz")}
    groups = {g["group"]: g for g in lines(tmp_path / "out" / "groups-to-rate.jsonl.gz")}
    assert sorted(ways) == [10, 11, 12, 13, 14]
    others = lines(tmp_path / "out" / "other-roads.jsonl.gz")
    assert [o["tags"] for o in others] == [{"highway": "service"}] * 2, (
        "the ways left out, 20 and 21"
    )
    assert ways[10]["group"] == ways[11]["group"], "one road, alike, near each other"
    assert len({w["group"] for w in ways.values()}) == 4 == len(groups)
    assert ways[10]["pieces"] == 2 and 118 < ways[10]["length_m"] < 122
    ends = decode(ways[10]["line"])
    assert ends == [pytest.approx(p, abs=1e-5) for p in (NEW, (NEW[0] + 100 / 86_700, NEW[1]))]
    group = groups[ways[10]["group"]]
    assert group["ways"] == 2 and group["longest_way_id"] == 10
    assert group["count_per_day"] == {"min": 790, "median": 800, "max": 810}
    assert group["homes_per_sq_mi"] == 20 and group["jobs_per_sq_mi"] == 10
    assert group["tags"] == {"highway": "secondary", "name": "Creek Road"}
    assert group["facts"] == {
        "path": False, "map_class": "road", "speed_mph": 55, "speed_source": "legal default",
        "default_speed_mph": 55, "lanes": 1, "town": False, "bike_facility": "none",
        "count_source": "wvdoh",
    }  # fmt: skip
    assert groups[ways[12]["group"]]["count_estimate"]["aadt"] == 700
    assert "count_per_day" not in groups[ways[12]["group"]]
    summary = json.loads((tmp_path / "out" / "to-rate-summary.json").read_text())
    assert summary["areas"]["west-virginia"] == {
        "on_map": 7, "to_rate": 5, "groups": 4, "already_rated": 1, "closed_to_bikes": 1,
        "miles": 0.3,
    }  # fmt: skip
    assert "5 of 7 ways to rate in 4 groups" in said


@db
def test_a_rater_is_never_told_a_level_or_a_rating(new_area, tmp_path):
    run(*new_area, tmp_path / "out")

    for name in ("ways-to-rate.jsonl.gz", "other-roads.jsonl.gz", "groups-to-rate.jsonl.gz"):
        text = gzip.open(tmp_path / "out" / name, "rt").read()
        assert "SECRET" not in text
        for word in ("stress", "tier", "level", "rating", "adjustment"):
            assert word not in text, word


@db
def test_the_streets_our_raters_rated_are_listed_with_their_level_and_nobody_elses(
    segment_schemas, tmp_path
):
    live, _ = segment_schemas
    by_rater = {"stress_adjustment_id": "rerate-facts-20261224-7", "road_speed_mph": 30}
    segment(live, 1, HOME, stress_tier=2, stress_half=True, **by_rater)
    segment(live, 2, HOME, stress_tier=2, stress_half=True, **by_rater)
    segment(live, 3, HOME, stress_tier=3, stress_half=False, **by_rater)
    # The owner's level, the formula's, a driveway, and one road whose pieces differ by a level.
    segment(live, 4, HOME, stress_adjustment_id="md-own-g1")
    segment(live, 5, HOME)
    segment(live, 6, HOME, **by_rater)
    segment(live, 7, HOME, stress_tier=1, stress_half=False, **by_rater)
    segment(live, 7, HOME, ordinal=1, stress_tier=2, stress_half=False, **by_rater)
    road = {"highway": "tertiary", "name": "Elm Street"}
    pbf = extract(
        tmp_path / "source.osm.pbf",
        {way: road for way in (1, 2, 3, 4, 5, 7)} | {6: {"highway": "service"}},
    )
    call_command(
        "rating_export", "--rated", "--areas", "dc-baltimore", "--schema", live,
        "--pbf", str(pbf), "--out", str(tmp_path / "out"), stdout=StringIO(),
    )  # fmt: skip

    assert [p.name for p in (tmp_path / "out").iterdir()] == ["rated-roads.jsonl.gz"]
    found = lines(tmp_path / "out" / "rated-roads.jsonl.gz")
    assert sorted((g["level"], g["ways"]) for g in found) == [(2.5, 2), (3, 1)]
    # The model reads them as they are.
    folder = str(Path(__file__).resolve().parents[1] / "scripts" / "rating_model")
    sys.path.insert(0, folder)
    import features

    unit = features.from_map(found[0])
    assert (unit["name"], unit["highway"], unit["id"][0]) == ("Elm Street", "tertiary", "D")
    assert len(features.street(unit)) == 45


@db
@pytest.mark.parametrize(
    "areas, why",
    [
        ("west-virgina", "not an area of this map: west-virgina"),
        ("", "none named"),
        ("west-virginia,maryland-delaware", "no road in maryland-delaware"),
    ],
)
def test_an_area_that_is_not_there_writes_nothing(new_area, tmp_path, areas, why):
    with pytest.raises(CommandError, match=why):
        run(*new_area, tmp_path / "out", areas)
    assert not list(tmp_path.glob("out/*"))


@db
def test_another_maps_extract_is_refused(new_area, tmp_path):
    live, _ = new_area
    other = extract(tmp_path / "other.osm.pbf", {99: {"highway": "service"}})
    with pytest.raises(CommandError, match="not the map's own extract"):
        run(live, other, tmp_path / "out")
    assert not list(tmp_path.glob("out/*"))
