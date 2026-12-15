"""Lanes said per direction where a road's two directions differ, and a count that looks wrong
said beside it (the 2026-12 look at Calvert St NW: the panel, the download and the raters read
"2 each way" on a bridge of 2 lanes westbound and 1 eastbound). Pure: rows are the live segment
table's columns as dicts."""

from __future__ import annotations

import json

import pytest
from test_open_data import ACCESS, seg
from test_road_facts import by_id, road

from core import rerate_agent
from core import segment_info as si
from routemaker import open_data
from routemaker.stress import classify
from routemaker.tags import lanes_fewer_direction, lanes_per_direction

BRIDGE_TAGS = {
    "highway": "secondary",
    "name": "Calvert Street Northwest",
    "lanes": "3",
    "lanes:forward": "2",
    "lanes:backward": "1",
    "maxspeed": "25 mph",
}


@pytest.mark.parametrize(
    ("tags", "fewer"),
    [
        (BRIDGE_TAGS, 1),
        ({"lanes": "4", "lanes:forward": "1"}, 1),  # the other direction is the rest (RL-8)
        ({"lanes": "4", "lanes:forward": "2", "lanes:backward": "2"}, None),
        ({"lanes": "2"}, None),
        ({"lanes": "3", "lanes:forward": "2", "oneway": "yes"}, None),
        # A turn bay OSM marks is not a through lane, either way.
        ({"lanes:forward": "2", "lanes:backward": "1", "turn:lanes:forward": "left|through"}, None),
    ],
)
def test_the_quieter_directions_lanes_where_fewer(tags, fewer) -> None:
    assert lanes_fewer_direction(tags) == fewer


def test_the_classifier_reads_the_busier_direction_and_keeps_the_other_beside_it() -> None:
    result = classify(BRIDGE_TAGS, aadt=20000)
    assert (result.lanes, result.lanes_fewer) == (2, 1) == (lanes_per_direction(BRIDGE_TAGS), 1)
    assert classify({"highway": "residential", "lanes": "2"}).lanes_fewer is None


BRIDGE = road(
    road_speed_mph=25,
    road_lanes=2,
    road_lanes_fewer=1,
    road_oneway=False,
    volume_source="ddot",
    volume_aadt=32_676,
    volume_year=2024,
    volume_check="3.3 times the 2020 count (10,030); over 20,000 a day on 3 through lanes",
)


def test_the_panel_says_lanes_by_direction_and_the_counts_check() -> None:
    facts = by_id(si.road_facts(BRIDGE))
    assert facts["lanes"]["value"] == "2 one way, 1 the other"
    assert facts["traffic"]["value"] == (
        "32,676 vehicles a day. Check: 3.3 times the 2020 count (10,030); over 20,000 a day on 3 "
        "through lanes"
    )
    sentence = si.plain_sentence(list(facts.values()))
    assert sentence.startswith("Two lanes one way, one the other at 25 mph, about 32,676")
    assert "check" not in sentence
    rows = {r["label"]: r["value"] for r in si.traffic_rows(BRIDGE)}
    assert rows["Lanes"] == "2 one way, 1 the other"
    assert "Check: 3.3 times the 2020 count" in rows["Traffic volume"]
    summary = {r["id"]: r["value"] for r in si.summary_rows(BRIDGE, {}, None)}
    assert summary["lanes"] == "2 one way, 1 the other"
    assert summary["traffic"].endswith(
        ". Check: 3.3 times the 2020 count (10,030); over 20,000 a day on 3 through lanes"
    )


def test_a_road_the_same_each_way_and_a_one_way_read_as_before() -> None:
    same = road(road_lanes=2, road_oneway=False, road_lanes_fewer=None)
    assert by_id(si.road_facts(same))["lanes"]["value"] == "2 each way"
    one_way = road(road_lanes=2, road_oneway=True)
    assert by_id(si.road_facts(one_way))["lanes"]["value"] == "2 in this direction"
    # A table built before the column: as before.
    assert si.lanes_words({"road_lanes": 1}) == "1 each way"
    assert si.count_check({"volume_aadt": 900}) == ""


def test_the_download_carries_the_other_directions_lanes() -> None:
    out = open_data.road_row(seg(road_lanes=2, road_lanes_fewer=1), ACCESS)
    assert (out["lanes"], out["lanes_fewer"]) == (2, 1)
    assert ("lanes_fewer", "INTEGER") in open_data.ROAD_FIELDS
    assert "busier direction" in open_data.FIELD_NOTES["lanes"]
    assert open_data.road_row(seg(road_lanes=2), ACCESS)["lanes_fewer"] is None


def _road(facts: list[dict], changed: str = "") -> rerate_agent.Road:
    return rerate_agent.Road(
        key="f:1:x",
        source="facts_changed",
        way=1,
        ways=[1],
        name="Calvert Street NW",
        old_step=3.0,
        old_why="Bridge, 2 lanes each way.",
        changed=changed,
        facts=facts,
    )


def test_the_skeptic_is_told_which_risky_facts_to_check() -> None:
    facts = si.stress_rows(BRIDGE) + si.traffic_rows(BRIDGE) + si.riding_rows(BRIDGE)
    road_ = _road(facts, changed="note disagrees with facts (says 2 lanes each way)")
    risks = rerate_agent.fact_risks(road_)
    assert risks == [
        "the lanes differ by direction (2 one way, 1 the other)",
        "the count may be wrong (3.3 times the 2020 count (10,030); over 20,000 a day on 3 through "
        "lanes)",
        "the earlier Why note disagrees with the facts",
    ]
    # A road with none of them: nothing named.
    plain = road(road_lanes=1, road_oneway=False, volume_aadt=900, volume_source="ddot")
    assert rerate_agent.fact_risks(_road(si.traffic_rows(plain))) == []


def test_the_skeptics_ask_names_the_risks(monkeypatch) -> None:
    asked: list[str] = []
    answers = iter(
        [
            {"level": "3.5", "confidence": "medium", "why": "Two lanes one way, one the other."},
            {"agree": True, "level": "3.5", "why": "fits"},
        ]
    )

    def ask(client, task, schema, content, effort, spend):
        asked.append(content)
        return next(answers), 0.0

    monkeypatch.setattr(rerate_agent, "_ask", ask)
    monkeypatch.setattr(rerate_agent, "note_problem", lambda level, why: None)
    road_ = _road(si.traffic_rows(BRIDGE))
    rerate_agent.rate(road_, None, rerate_agent.Spend())
    assert "in particular" not in asked[0]
    assert "the lanes differ by direction" in asked[1]
    assert "the count may be wrong" in asked[1]
    assert json.loads(asked[1].split("<rating>\n")[1].split("\n</rating>")[0])["level"] == "3.5"


def test_ways_rated_as_one_have_like_counts_and_the_rater_sees_each() -> None:
    """A batch re-rate's group of busy and quiet blocks, rated on one range: not again."""
    counts = {1: 10030, 2: 11000, 3: 32676, 4: None}
    assert rerate_agent.like_counts(1, [1, 2, 3, 4], counts) == [1, 2]
    assert rerate_agent.like_counts(4, [1, 4, 5], {1: 900, 4: None, 5: None}) == [4, 5]
    road_ = _road([])
    road_.ways, road_.way_counts = [1, 2], {1: 10030, 2: None}
    assert "Each way's own count: way 1: 10,030 a day; way 2: no count." in road_.text()


def test_a_one_way_drawn_against_its_traffic_reads_as_a_one_way() -> None:
    """Review of PR #1730: `oneway=-1` (traffic against the way's drawing) is a one-way: no
    quieter direction, and the panel says "in this direction", never "one way, ... the other"."""
    against = {
        "highway": "secondary",
        "oneway": "-1",
        "lanes": "2",
        "lanes:backward": "2",
        "maxspeed": "25 mph",
    }
    assert lanes_fewer_direction(against) is None
    assert lanes_fewer_direction({**against, "lanes:forward": "1", "lanes": "3"}) is None
    assert lanes_per_direction(against) == 2
    result = classify(against, aadt=9000)
    assert (result.lanes, result.lanes_fewer) == (2, None)
    row = road(road_lanes=2, road_lanes_fewer=None, road_oneway=True)
    assert by_id(si.road_facts(row))["lanes"]["value"] == "2 in this direction"
    # Even a stale quieter-direction count on a one-way row is not said.
    assert si.lanes_words({**row, "road_lanes_fewer": 1}) == "2 in this direction"
    assert {r["label"]: r["value"] for r in si.traffic_rows(row)}["Lanes"].startswith(
        "2 in this direction"
    )
