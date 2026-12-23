"""`manage.py noteless_ratings` (`core.noteless_ratings`) against a real segment table and
override rows, as tests/test_build_climbs.py.

What is held here: only an approved, live, public stress row with its note approved and no public
note is listed, one line per adjustment with every way of it on the map; a way whose segment row
already carries a note, a hidden or proposed row, a superseded or unapproved one are not; the
facts are the panel's; the extract names the ways; the summary counts by area and level and says
how many noteless rows a note alone would not show.
"""

from __future__ import annotations

import gzip
import io
import json

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connection
from django.utils import timezone

from core.models import Override
from pipeline.extract import close_writer

db = pytest.mark.django_db(transaction=True)

# In dc-baltimore's box.
LON, LAT = -77.03, 38.9


def segment(schema, way, ordinal=0, metres=100.0, **columns) -> None:
    dx = metres / 86_700.0
    wkt = f"LINESTRING({LON} {LAT}, {LON + dx} {LAT})"
    names = ["osm_way_id", "ordinal", "geometry", "stress_tier", "stress_rule", *columns]
    values = ["%s", "%s", "ST_GeomFromText(%s, 4326)", "3", "%s", *(["%s"] * len(columns))]
    with connection.cursor() as cursor:
        cursor.execute(
            f"INSERT INTO {schema}.segment ({', '.join(names)}) VALUES ({', '.join(values)})",
            [way, ordinal, wkt, "override: stress adjustment x", *columns.values()],
        )


def row(way, adjustment, approved=True, **value) -> Override:
    return Override.objects.create(
        kind="stress",
        osm_way_id=way,
        value={
            "tier": 3,
            "adjustment_id": adjustment,
            "category": "speed",
            "visibility": "public",
            "annotation_status": "approved",
            "display": "route_only",
            **value,
        },
        reason="r",
        evidence="e",
        approved=approved,
        approved_at=timezone.now() if approved else None,
    )


def lines(folder) -> list[dict]:
    with gzip.open(folder / "noteless-ratings.jsonl.gz", "rt") as f:
        return [json.loads(line) for line in f]


@pytest.fixture
def rated(segment_schemas):
    live, _ = segment_schemas
    # Two ways of one stretch, the first in two pieces; facts on the longest piece.
    row(10, "river-rd", half=True)
    row(11, "river-rd", half=True)
    segment(
        live, 10, 0, 300.0, stress_adjustment_id="river-rd", stress_computed_tier=2,
        stress_adjustment_direction="up", road_speed_mph=45, road_lanes=1, road_urban=False,
        volume_aadt=1200, volume_year=2022, volume_source="vdot",
        setting_people=40, setting_homes=15, setting_jobs=3, setting_sq_mi=0.785,
    )  # fmt: skip
    segment(live, 10, 1, 50.0, stress_adjustment_id="river-rd", stress_computed_tier=2)
    segment(live, 11, 0, 100.0, stress_adjustment_id="river-rd", stress_computed_tier=2)
    # A stretch with its note already: not listed.
    row(20, "noted", public_note="Fast and narrow, no shoulder")
    segment(live, 20, stress_adjustment_id="noted", stress_adjustment_note="Fast and narrow")
    # Hidden, proposed, unapproved, superseded: not listed.
    row(30, "hidden", visibility="hidden")
    segment(live, 30, stress_adjustment_id="hidden")
    row(31, "proposed", annotation_status="proposed")
    segment(live, 31, stress_adjustment_id="proposed")
    row(32, "unapproved", approved=False)
    segment(live, 32, stress_adjustment_id="unapproved")
    old = row(33, "superseded")
    newer = row(34, "other-way")
    Override.objects.filter(pk=old.pk).update(superseded_by=newer)
    segment(live, 33, stress_adjustment_id="superseded")
    # A listed row whose way is not on the map: no line.
    row(40, "gone")
    return live


@db
def test_lists_each_shown_noteless_stretch_once_with_its_ways_and_facts(rated, tmp_path) -> None:
    out = io.StringIO()
    call_command("noteless_ratings", "--schema", rated, "--out", str(tmp_path), stdout=out)

    items = lines(tmp_path)
    assert [i["adjustment_id"] for i in items] == ["river-rd"]
    item = items[0]
    assert item["level"] == "3.5" and item["half"] is True and item["tier"] == 3
    assert item["direction"] == "up" and item["computed_tier"] == 2
    assert item["area"] == "dc-baltimore"
    assert [w["osm_way_id"] for w in item["ways"]] == [10, 11]
    assert item["ways"][0]["pieces"] == 2
    assert 340 < item["ways"][0]["length_m"] < 360
    assert 440 < item["length_m"] < 460
    raw = item["ways"][0]["facts"]
    assert raw["speed_mph"] == 45 and raw["speed_posted"] is True
    assert raw["aadt"] == 1200 and raw["aadt_year"] == 2022 and raw["aadt_source"] == "vdot"
    assert raw["urban"] is False and raw["setting_people"] == 40 and raw["setting_band"]
    facts = {f["id"]: f for f in item["facts"]}
    assert facts["speed"]["kind"] == "record" and "45 mph" in facts["speed"]["value"]
    assert "1,200 vehicles a day" in facts["traffic"]["value"]
    assert "setting" in facts
    # No extract, so no class: the kind is the panel's own "Road" with no router answer.
    assert item["panel_says"] == (
        "Rural two-lane road, posted 45 mph (72 km/h), about 1,200 cars a day"
    )
    assert "1 stretches, 2 ways" in out.getvalue()
    assert [(r["osm_way_id"], r["source"], r["value"]["half"]) for r in item["override_rows"]] == [
        (10, "file", True),
        (11, "file", True),
    ]

    summary = json.loads((tmp_path / "noteless-ratings-summary.json").read_text())
    assert summary["stretches"] == 1 and summary["ways"] == 2 and summary["pieces"] == 3
    assert summary["by_area"]["dc-baltimore"]["stretches"] == 1
    assert summary["by_level"] == {"3.5": 1}
    assert summary["miles"] == 0.3
    assert summary["not_shown_noteless"] == {"hidden/approved": 1, "public/proposed": 1}
    assert summary["names_from_extract"] is False


@db
def test_only_a_stretchs_first_row_carries_its_override_rows(rated) -> None:
    """A stretch can span thousands of ways: all its rows on each made memory grow by the square."""
    from core import noteless_ratings

    row(12, "second")
    segment(rated, 12, stress_adjustment_id="second")
    rows = list(noteless_ratings._rows(rated))
    assert [len(r["override_rows"] or []) for r in rows] == [2, 0, 0, 1]
    assert [(r["osm_way_id"], r["ordinal"]) for r in rows] == [(10, 0), (10, 1), (11, 0), (12, 0)]


@db
def test_names_and_classes_come_from_the_extract(rated, tmp_path) -> None:
    import osmium
    from osmium.osm.mutable import Node, Way

    pbf = tmp_path / "source.osm.pbf"
    writer = osmium.SimpleWriter(str(pbf))
    try:
        writer.add_node(Node(id=1, location=(LON, LAT)))
        writer.add_node(Node(id=2, location=(LON + 0.001, LAT)))
        writer.add_way(Way(id=10, nodes=[1, 2], tags={"highway": "secondary", "name": "River Rd"}))
        writer.add_way(Way(id=11, nodes=[1, 2], tags={"highway": "tertiary", "ref": "VA 7"}))
        writer.add_way(Way(id=99, nodes=[1, 2], tags={"highway": "primary", "name": "Other"}))
    finally:
        close_writer(writer)

    call_command(
        "noteless_ratings", "--schema", rated, "--out", str(tmp_path / "o"), "--pbf", str(pbf),
        stdout=io.StringIO(),
    )  # fmt: skip

    item = lines(tmp_path / "o")[0]
    ways = item["ways"]
    # The kind the panel names, from the longest way's class.
    assert item["panel_says"].startswith("Rural two-lane secondary road, posted 45 mph")
    assert [(w["name"], w["highway"]) for w in ways] == [
        ("River Rd", "secondary"),
        ("VA 7", "tertiary"),
    ]


def test_the_kind_is_the_panels_for_the_ways_class() -> None:
    from core import noteless_ratings

    assert noteless_ratings.road_kind({}, "unclassified") == "Minor road"
    assert noteless_ratings.road_kind({}, "service") == "Service road"
    assert noteless_ratings.road_kind({}, "primary_link") == "Ramp"
    assert noteless_ratings.road_kind({}, None) == "Road"


@db
def test_an_empty_list_is_written_and_a_missing_extract_refused(segment_schemas, tmp_path):
    live, _ = segment_schemas
    call_command("noteless_ratings", "--schema", live, "--out", str(tmp_path), stdout=io.StringIO())
    assert lines(tmp_path) == []
    assert json.loads((tmp_path / "noteless-ratings-summary.json").read_text())["stretches"] == 0
    with pytest.raises(CommandError, match="no such extract"):
        call_command(
            "noteless_ratings", "--schema", live, "--out", str(tmp_path),
            "--pbf", str(tmp_path / "none.pbf"),
        )  # fmt: skip


@db
def test_notes_a_rider_cannot_read_are_listed_by_adjustment_and_area_and_left_alone(
    segment_schemas, tmp_path
) -> None:
    live, _ = segment_schemas
    note = "Fast, no shoulder"
    # Hidden with a note, two ways, one on the map.
    row(50, "sweep-hidden", visibility="hidden", public_note=note)
    row(51, "sweep-hidden", visibility="hidden", public_note=note)
    segment(live, 50, stress_adjustment_id="sweep-hidden")
    # Proposed with a note, not on the map.
    row(60, "sweep-proposed", annotation_status="proposed", public_note=note, display="always")
    # Shown, unapproved, superseded, or with no note: none of them.
    row(70, "shown", public_note=note)
    row(71, "unapproved", visibility="hidden", public_note=note, approved=False)
    old = row(72, "superseded", visibility="hidden", public_note=note)
    Override.objects.filter(pk=old.pk).update(superseded_by=row(73, "newer"))
    row(74, "hidden-noteless", visibility="hidden")

    out = io.StringIO()
    call_command("noteless_ratings", "--schema", live, "--out", str(tmp_path), stdout=out)

    with gzip.open(tmp_path / "unshown-notes.jsonl.gz", "rt") as f:
        found = {line["adjustment_id"]: line for line in map(json.loads, f)}
    assert set(found) == {"sweep-hidden", "sweep-proposed"}
    hidden = found["sweep-hidden"]
    assert hidden["why"] == ["hidden/approved"] and hidden["notes"] == [note]
    assert hidden["ways"] == [50, 51] and len(hidden["override_rows"]) == 2
    assert hidden["area"] == "dc-baltimore" and hidden["on_map"] is True
    proposed = found["sweep-proposed"]
    assert proposed["why"] == ["public/proposed"] and proposed["on_map"] is False
    summary = json.loads((tmp_path / "noteless-ratings-summary.json").read_text())
    assert summary["unshown_notes"] == {
        "stretches": 2,
        "by_why": {"hidden/approved": 1, "public/proposed": 1},
        "by_area": {
            "dc-baltimore": {"hidden/approved": 1},
            "not on the map": {"public/proposed": 1},
        },
    }
    assert "notes a rider cannot read: 2 stretches" in out.getvalue()
    # Nothing changed: each row is as it was.
    assert Override.objects.get(osm_way_id=50).value["visibility"] == "hidden"
    assert Override.objects.get(osm_way_id=60).value["annotation_status"] == "proposed"
