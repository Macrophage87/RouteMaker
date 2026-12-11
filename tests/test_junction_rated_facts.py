"""The facts each junction rating was made on (core.junction_rated_facts; the owner, 2026-12-10:
"Let's fill in all of the no fact ratings in a separate thread and fix the stale levels")."""

from __future__ import annotations

import gzip
import json

import pytest
from django.contrib.gis.geos import Point
from django.core.management import call_command
from test_stress_edits import make_segment

from core import junction_rated_facts as jrf
from core.models import JunctionRatedFacts, JunctionRater

db = pytest.mark.django_db(transaction=True)

BUSY, QUIET, PATH = 9101, 9102, 9103


def item(junction="j1", **arms) -> dict:
    """An item as the 2026-11-14 export gave it: legs, each with arms."""
    busy = {"osm_way": BUSY, "class": "primary", "name": "Big Rd", "level": 3.0, "lanes": 2}
    busy |= {"speed": 35, "aadt": 18000, "facility": "none"}
    quiet = {"osm_way": QUIET, "class": "residential", "level": 1.5, "lanes": 1, "speed": None}
    quiet |= {"aadt": None, "facility": "none"}
    busy |= arms
    return {
        "id": junction,
        "control": {"traffic_signals": False, "node_tags": {}},
        "legs": [{"arms": [busy]}, {"arms": [quiet]}],
    }


def test_each_runs_names_for_a_fact_are_read() -> None:
    dc = {"osm_way": 5, "level": "3.5", "lanes": 2, "speed": 30, "aadt": 9000, "facility": "lane"}
    fl = {
        "osm_way": 5,
        "stress": 3.5,
        "through_lanes_each_way": 2,
        "speed_mph": 30,
        "count_per_day": {"min": 8000, "max": 10000},
        "bike_facility": "lane (buffered)",
    }
    assert jrf.leg_of(dc) == jrf.leg_of(fl) == [5, 3.5, 2, 30, 9000, "lane"]
    assert jrf.leg_of({"name": "no way"}) is None


def test_the_facts_of_an_item() -> None:
    facts = jrf.facts_of(item())
    assert facts == {
        "control": "",
        "legs": [[BUSY, 3.0, 2, 35, 18000, "none"], [QUIET, 1.5, 1, None, None, "none"]],
    }
    signal = item() | {"control": {"traffic_signals": True}}
    assert jrf.facts_of(signal)["control"] == "signal"


@pytest.mark.parametrize(
    ("now", "said"),
    [
        ({"level": 4.0}, ["level LTS 3 -> LTS 4"]),
        ({"lanes_each_way": 3}, ["lanes each way 2 -> 3"]),
        ({"speed_mph": 45}, ["speed 35 -> 45 mph"]),
        ({"count": 30000}, ["count 18,000 -> 30,000 a day"]),
        ({"facility": "protected"}, ["bike facility none -> protected"]),
    ],
)
def test_each_fact_that_moves_is_said(now, said) -> None:
    leg = [BUSY, 3.0, 2, 35, 18000, "none"]
    base = {"level": 3.0, "lanes_each_way": 2, "speed_mph": 35, "count": 18000, "facility": "none"}
    assert jrf.changes(leg, base) == []
    assert jrf.changes(leg, base | now) == said


def test_a_half_step_or_a_paths_facility_is_not_a_change() -> None:
    leg = [PATH, 1.0, None, None, None, "path"]
    now = {"level": 1.5, "lanes_each_way": None, "speed_mph": None, "count": None}
    assert jrf.changes(leg, now | {"facility": None}) == []


@pytest.fixture
def rated(segment_schemas):
    """Big Rd at a rated junction, now with a protected lane and a level calmer by one."""
    schema, _ = segment_schemas
    make_segment(
        schema, BUSY, 2, road_speed_mph=35, road_lanes=2, volume_aadt=18000, facility="protected"
    )
    make_segment(schema, QUIET, 1, stress_half=True, road_lanes=1, facility="none")
    for node, junction in ((1, "j1"), (2, "j2")):
        JunctionRater.objects.create(
            junction=junction, node=node, location=Point(-77.0, 38.9), cross_stress=3.5
        )
    return schema


@db
def test_stored_from_the_raters_input_and_marked_when_a_road_moved(rated, tmp_path) -> None:
    path = tmp_path / "export.jsonl.gz"
    with gzip.open(path, "wt") as out:
        out.write(json.dumps(item()) + "\n")
        out.write(json.dumps(item("j9")) + "\n")  # not rated: not stored
    call_command("store_junction_facts", str(path), "--rated", "2026-11-14")
    assert not JunctionRatedFacts.objects.exists(), "dry without --confirm"
    call_command("store_junction_facts", str(path), "--rated", "2026-11-14", "--confirm")
    row = JunctionRatedFacts.objects.get()
    assert (row.junction, row.rated, row.source) == ("j1", "2026-11-14", "export.jsonl.gz")

    line = jrf.check(rated)
    row.refresh_from_db()
    assert row.changed == f"way {BUSY}: level LTS 3 -> LTS 2, bike facility none -> protected"
    assert line.startswith("1 rated junctions checked against the live map: 1 with a road")

    # A re-rate's facts, the roads as they are now, replace the run's: nothing has moved.
    fresh = item(level=2.0, facility="protected")
    (tmp_path / "rerate.jsonl").write_text(json.dumps(fresh) + "\n")
    call_command(
        "store_junction_facts",
        str(path),
        str(tmp_path / "rerate.jsonl"),
        "--rated",
        "2026-12-10",
        "--confirm",
    )
    jrf.check(rated)
    row = JunctionRatedFacts.objects.get()
    assert (row.rated, row.changed) == ("2026-12-10", "")


@db
def test_a_junction_with_none_of_its_roads_on_the_map_is_not_checked(rated) -> None:
    gone = {"id": "j2", "legs": [{"arms": [{"osm_way": 1, "level": 3}]}]}
    JunctionRatedFacts.objects.create(junction="j2", facts=jrf.facts_of(gone))
    assert "0 rated junctions checked" in jrf.check(rated)
    assert "1 not checked" in jrf.check(rated)


@db
def test_the_list_and_the_rerate_items_carry_todays_roads(rated, tmp_path, capsys) -> None:
    export = tmp_path / "export.jsonl"
    export.write_text(json.dumps(item()) + "\n")
    call_command("store_junction_facts", str(export), "--rated", "2026-11-14", "--confirm")
    listed = tmp_path / "changed.tsv"
    call_command("junction_facts_changed", "--check", "--out", str(listed))
    lines = listed.read_text().splitlines()
    assert lines[0] == "junction\tchanged" and lines[1].startswith("j1\tway ")

    out = tmp_path / "items.jsonl"
    call_command("junction_rerate_items", str(export), "--ids", str(listed), "--out", str(out))
    (again,) = [json.loads(line) for line in out.read_text().splitlines()]
    busy = again["legs"][0]["arms"][0]
    # Today's facts under the keys the raters read; names and classes as they were.
    assert (busy["level"], busy["facility"], busy["name"]) == (2.0, "protected", "Big Rd")
    assert again["changed"].startswith(f"way {BUSY}: level LTS 3 -> LTS 2")
    assert jrf.facts_of(again)["legs"][0] == [BUSY, 2.0, 2, 35, 18000, "protected"]


def test_a_road_moved_only_where_no_piece_of_it_still_matches() -> None:
    leg = [BUSY, 3.0, 2, 35, 18000, "none"]
    same = {"level": 3.0, "lanes_each_way": 2, "speed_mph": 35, "count": 18000, "facility": "none"}
    other = same | {"level": 4.5}
    assert jrf.junction_changes({"legs": [leg]}, {BUSY: [other, same]}) == ([], True)
    what, _ = jrf.junction_changes({"legs": [leg]}, {BUSY: [other]})
    assert what == [f"way {BUSY}: level LTS 3 -> LTS 4.5"]


def test_a_null_is_the_runs_own_not_read() -> None:
    """Review of #1611: a null under the run's own name is not a cue to read another name."""
    arm = {"osm_way": 5, "through_lanes_each_way": None, "lanes": 4, "speed_mph": None, "speed": 25}
    assert jrf.leg_of(arm)[2:4] == [None, None]


def test_the_rerate_item_keeps_each_fields_shape() -> None:
    from core.management.commands.junction_rerate_items import refresh

    arm = {"osm_way": 5, "count_per_day": {"min": 1, "max": 2}, "bike_facility": "lane (buffered)"}
    now = {"level": 2.0, "lanes_each_way": 1, "speed_mph": 25, "count": 4000, "facility": "lane"}
    refresh({"legs": [{"arms": [arm]}]}, {5: [now]})
    assert arm["count_per_day"] == {"min": 4000, "max": 4000}
    assert arm["bike_facility"] == "lane (buffered)"
