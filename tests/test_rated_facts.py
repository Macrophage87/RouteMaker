"""Facts changed since rated (`pipeline.rated_facts`; backlog 2026-11-12 item 6, the owner's
call 2026-11-12: "Keep our level, queue it for you")."""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest
from rebuild_fixtures import REPO

from pipeline import rated_facts as rf

OVERRIDES = REPO / "fixtures" / "overrides"
OWN_PICKS = sorted(OVERRIDES.glob("2026-11-09-owner-*-own-picks.json"))

SENTENCE = (
    "Own-picks review 2026-11-09 (blind to agency levels), group G00042: secondary, urban, "
    "speed 35 posted, lanes 2, two way, 8,000-11,999, facility lane (lane,shoulder); "
    "reports/agency-roads-sweep."
)


def test_an_own_picks_sentence_reads_as_facts() -> None:
    assert rf.from_evidence(SENTENCE) == {
        "highway": "secondary",
        "urban": True,
        "speed_mph": 35,
        "speed_source": "posted",
        "lanes": 2,
        "oneway": False,
        "count_band": [8000, 11999],
        "facility": "lane",
    }


@pytest.mark.parametrize(
    ("text", "band"),
    [("no count", None), ("<500", [0, 499]), ("30,000+", [30000, None]), ("500-999", [500, 999])],
)
def test_count_bands(text, band) -> None:
    assert rf.count_band(text) == band


def test_no_speed_no_lanes_and_a_default_speed_read_as_none() -> None:
    facts = rf.from_evidence(
        "Own-picks review 2026-11-09, group G00007: residential:driveway, rural, "
        "speed 50 default, lanes None, one way, no count, facility none; reports"
    )
    assert facts["highway"] == "residential"
    assert facts["speed_mph"] is None and facts["lanes"] is None and facts["oneway"]
    assert facts["count_band"] is None and facts["facility"] == "none"


def test_a_hand_written_sentence_is_not_read() -> None:
    assert rf.from_evidence("Owner's report from the street, 2026-11-10") is None
    # Not even one quoting an own-picks sentence: it replaced that row, often for wrong facts.
    assert rf.from_evidence("The owner's report. Was: " + SENTENCE) is None


@pytest.mark.parametrize("path", OWN_PICKS, ids=lambda p: p.name)
def test_every_own_picks_group_states_its_facts(path) -> None:
    """Every group of the 2026-11-09 files (222,844 ways) is read, so none is left unwatched."""
    for group in json.loads(path.read_text())["groups"]:
        assert rf.from_evidence(group["evidence"]), group["evidence"][:120]


STORED = rf.from_evidence(SENTENCE)
SAME_NOW = {"highway": "secondary", "speed_mph": 35, "lanes": 2, "count": 9500, "facility": "lane"}


def test_nothing_changed() -> None:
    assert rf.changes(STORED, SAME_NOW) == []


@pytest.mark.parametrize(
    ("now", "said"),
    [
        ({"facility": "protected"}, "bike facility lane -> protected"),
        ({"speed_mph": 25}, "speed 35 -> 25 mph"),
        ({"speed_mph": None}, "speed 35 mph when rated, none read now"),
        ({"lanes": 4}, "lanes 2 -> 4"),
        ({"lanes": None}, "lanes 2 -> untagged"),
        ({"count": 16000}, "count 8,000-11,999 a day -> 16,000 a day"),
        ({"count": 5000}, "count 8,000-11,999 a day -> 5,000 a day"),
        ({"highway": "tertiary"}, "class secondary -> tertiary"),
    ],
)
def test_each_fact_that_moves_is_said(now, said) -> None:
    assert rf.changes(STORED, {**SAME_NOW, **now}) == [said]


@pytest.mark.parametrize(
    "now",
    [
        {"speed_mph": 38},  # under SPEED_STEP_MPH
        {"count": 13000},  # inside the band's margin (COUNT_MARGIN)
        {"count": None},  # a count lost is the match changing, not the road
        {"highway": "secondary_link"},  # a link of the same class
    ],
)
def test_small_moves_are_not_changes(now) -> None:
    assert rf.changes(STORED, {**SAME_NOW, **now}) == []


def test_a_count_or_speed_where_there_was_none() -> None:
    stored = {**STORED, "count_band": None, "speed_mph": None, "speed_source": None}
    assert rf.changes(stored, SAME_NOW) == [
        "speed now read: 35 mph (none when rated)",
        "count now 9,500 a day (none when rated)",
    ]


def test_current_facts_read_the_tags_and_the_classifier() -> None:
    result = SimpleNamespace(speed_mph=34.6, volume_aadt=1200, lanes=1)
    now = rf.current_facts({"highway": "tertiary", "lanes": "2;3"}, result, "lane")
    assert now == {
        "highway": "tertiary",
        "speed_mph": 35,
        "lanes": 2,
        "lanes_each_way": 1,
        "count": 1200,
        "facility": "lane",
    }


def _file(tmp_path, document) -> None:
    (tmp_path / "x.json").write_text(
        json.dumps({"version": 1, "decided": "2026-11-09", **document})
    )


def test_load_reads_groups_rows_and_a_facts_object_first(tmp_path) -> None:
    facts = {**STORED, "facility": "protected"}
    _file(
        tmp_path,
        {
            "rows": [
                {"kind": "stress", "osm_way_id": 1, "evidence": SENTENCE, "facts": facts},
                {"kind": "access", "osm_way_id": 2, "evidence": SENTENCE},
                {"kind": "stress", "osm_way_id": 3, "evidence": "by hand"},
            ],
            "groups": [{"kind": "stress", "evidence": SENTENCE, "ways": [4, 5]}],
        },
    )
    found = rf.load(tmp_path)
    assert sorted(found) == [1, 4, 5]
    assert found[1].facts["facility"] == "protected"
    assert found[4].facts == STORED and found[4].decided == "2026-11-09"


def test_a_rematched_row_carries_its_facts_to_the_new_ways() -> None:
    rated = {1: rf.Rated(STORED, "x.json", "2026-11-09")}
    entry = SimpleNamespace(kind="stress", old_way_id=1, new_way_ids=(7, 8))
    assert sorted(rf.follow_rematch(rated, [entry])) == [1, 7, 8]


def test_compare_lists_only_moved_ways_with_both_levels() -> None:
    rated = {
        1: rf.Rated(STORED, "x.json", "2026-11-09"),
        2: rf.Rated(STORED, "x.json", "2026-11-09"),
        3: rf.Rated(STORED, "x.json", "2026-11-09"),  # not in this extract
    }
    tags = {"highway": "secondary", "lanes": "2", "name": "Sample Road"}
    ways = {1: SimpleNamespace(tags=tags), 2: SimpleNamespace(tags={**tags, "lanes": "4"})}
    result = SimpleNamespace(speed_mph=35, volume_aadt=9000, tier=3)
    changed, checked, skipped = rf.compare(
        rated, ways, {1: result, 2: result}, {2: 2.5}, lambda w, t: "lane", lambda r: 3.0
    )
    assert (checked, skipped) == (2, 0)
    assert [(c.way_id, c.our_level, c.formula_level, c.what) for c in changed] == [
        (2, 2.5, 3.0, ["lanes 2 -> 4"])
    ]
    text = rf.report_csv(changed)
    assert "Facts changed since rated: lanes 2 -> 4" in text and text.startswith("way_id,")
    assert "Facts changed: 1" in rf.report_markdown(changed, checked)


@pytest.mark.parametrize(
    ("facts", "problem"),
    [
        ({"facility": "painted"}, "facility"),
        ({"speed_mph": "35"}, "speed_mph"),
        ({"count_band": [1]}, "count_band"),
        ({"colour": "red"}, "has no"),
        ({"highway": 5}, "highway"),
        ({"urban": "yes"}, "urban"),
    ],
)
def test_a_malformed_facts_object_is_refused(facts, problem) -> None:
    assert problem in rf.facts_problem(facts)


def test_a_good_facts_object_passes() -> None:
    assert rf.facts_problem(STORED) is None


def test_a_retired_row_no_longer_pins_its_facts(tmp_path) -> None:
    value = {"adjustment_id": "own-1"}
    group = {"kind": "stress", "value": value, "evidence": SENTENCE, "ways": [4, 5, 6]}
    (tmp_path / "a.json").write_text(json.dumps({"version": 1, "groups": [group]}))
    retire = [
        {"kind": "stress", "osm_way_id": 4, "value": value, "reason": "r"},
        {"kind": "stress", "osm_way_id": 5, "value": value, "reason": "r"},
        # Another row's retirement leaves our facts alone.
        {"kind": "stress", "osm_way_id": 6, "value": {"adjustment_id": "other"}, "reason": "r"},
    ]
    again = {"kind": "stress", "value": {"adjustment_id": "fix-1"}, "evidence": "rechecked"}
    document = {
        "version": 1,
        "decided": "2026-11-12",
        "retire": retire,
        "groups": [{**again, "ways": [5]}],
    }
    (tmp_path / "b.json").write_text(json.dumps(document))
    found = rf.load(tmp_path)
    # A row in its place that states no facts is not checked (it may exist because the
    # facts were wrong); another row's retirement leaves ours alone.
    assert sorted(found) == [6]
    assert found[6].adjustment_id == "own-1"


def test_one_bad_entry_is_skipped_not_the_report() -> None:
    rated = {1: rf.Rated({"highway": 5}, "x.json", "d"), 2: rf.Rated(STORED, "x.json", "d")}
    ways = {w: SimpleNamespace(tags={"highway": "secondary", "lanes": "4"}) for w in (1, 2)}
    result = SimpleNamespace(speed_mph=35, volume_aadt=9000, tier=3)
    changed, checked, skipped = rf.compare(
        rated, ways, {1: result, 2: result}, {}, lambda w, t: "lane", lambda r: 3.0
    )
    assert [c.way_id for c in changed] == [2]
    # The way whose facts could not be compared is not counted as checked, and is said.
    assert (checked, skipped) == (1, 1)
    text = rf.report_markdown(changed, checked, 2, skipped=skipped)
    assert "stored facts could not be compared (not checked): 1" in text
    assert "no stored facts (not checked): 0" in text


def test_a_side_path_reads_the_maps_facility_not_the_tags_alone() -> None:
    """The stored facility is the map's (a trail beside a road that says its bikeway is
    mapped separately is protected), so the rebuild reads the current one the same way."""
    road = SimpleNamespace(
        osm_id=1,
        tags={"highway": "primary", "cycleway:right": "separate"},
        coordinates=[(-77.03 + i * 0.0002, 38.90) for i in range(6)],
    )
    side = SimpleNamespace(
        osm_id=2,
        tags={"highway": "cycleway"},
        coordinates=[(-77.03 + i * 0.0002, 38.9001) for i in range(6)],
    )
    trail = SimpleNamespace(
        osm_id=3,
        tags={"highway": "cycleway"},
        coordinates=[(-77.03 + i * 0.0002, 38.91) for i in range(6)],
    )
    facility_of = rf.map_facility([road, side, trail], {})
    assert facility_of(2, side.tags) == "protected"
    assert facility_of(3, trail.tags) == "path"
    assert facility_of(1, road.tags) == "none"


def test_the_own_picks_files_pin_every_way_but_the_retired(tmp_path) -> None:
    """The own-picks files alone (a folder without a manifest is read whole): every way but
    those a later own-picks-era file re-rated."""
    for path in OWN_PICKS:
        (tmp_path / path.name).symlink_to(path)
    found = rf.load(tmp_path)
    own = sum(len(g["ways"]) for p in OWN_PICKS for g in json.loads(p.read_text())["groups"])
    assert len(found) == own
    assert {r.file for r in found.values()} == {p.name for p in OWN_PICKS}


def _live_stress_ways() -> dict[int, str]:
    """{way: adjustment id} of the stress row each way's last live file gives it."""
    from pipeline.overrides import file_rows
    from routemaker import override_manifest

    ways: dict[int, str] = {}
    for path in override_manifest.live_paths(OVERRIDES):
        document = json.loads(path.read_text())
        for entry in document.get("retire") or []:
            if entry["kind"] == "stress" and ways.get(entry["osm_way_id"]) == entry["value"].get(
                "adjustment_id"
            ):
                del ways[entry["osm_way_id"]]
        for row in file_rows(document) if document.get("groups") else document.get("rows", []):
            if row["kind"] == "stress":
                ways[row["osm_way_id"]] = row["value"]["adjustment_id"]
    return ways


def test_nearly_every_pinned_way_has_the_facts_it_was_rated_on() -> None:
    """Review 2026-12-02, R2: the 2026-11-13 re-rate pinned about 282,000 ways and stated
    the facts of none, so the check covered 112. With the run's facts file every re-rate
    way is checked, and the live files as a whole stay above the rebuild's warning line."""
    pinned = _live_stress_ways()
    found = rf.load(OVERRIDES)
    covered = sum(1 for w, adj in pinned.items() if w in found and found[w].adjustment_id == adj)
    # The 2026-12-10 sidewalk re-rate (`rerate-sidewalks-…`) and the 2026-12-12 bridge-sidewalk
    # re-rate (`rerate-bridge-sidewalks-…`) were rated on sidewalk facts (width, railing,
    # driveways, the road beside) that `FACT_KEYS` cannot hold, so they state none; so was
    # South President Street's separately mapped lane in the 2026-12-13 Baltimore re-rate
    # (a highway=cycleway way rated on the facts of the road beside it). Their ways count only
    # against the warning line below. The rest of that Baltimore re-rate states its facts
    # (`rated-facts/2026-12-13-baltimore-separated-lane.json`).
    unstated = (
        "rerate-sidewalks-",
        "rerate-bridge-sidewalks-",
        "rerate-balt-separated-20261213-pres-cycleway-",
    )
    rerate = [
        w for w, adj in pinned.items() if adj.startswith("rerate-") and not adj.startswith(unstated)
    ]
    assert len(rerate) > 280_000
    assert all(w in found and found[w].adjustment_id == pinned[w] for w in rerate)
    assert covered >= (1 - rf.MISSING_WARN_SHARE) * len(pinned)


def test_the_baltimore_separated_lane_rerate_keeps_the_facts_it_was_rated_on() -> None:
    """The 2026-12-13 Baltimore separated-lane re-rate read the city's record
    differently on the same road facts the 2026-11-13 re-rate gave its rater, so each of its
    road rows carries the facts of the row it retires, and the nightly check keeps watching
    those roads."""
    found = rf.load(OVERRIDES)
    covington = found[452789362]
    assert covington.adjustment_id == "rerate-balt-separated-20261213-b0000"
    assert covington.facts["highway"] == "residential" and covington.facts["speed_mph"] == 25
    assert covington.facts["oneway"] and covington.facts["lanes_each_way"] == 1
    assert 1387874780 not in found  # South President Street's own lane states none


def test_every_way_the_rating_review_still_pins_has_its_facts() -> None:
    """The 2026-12-10 hunt for bugs like K St NE's: some 16,000 ways the 2026-11-01 rating
    review still pins stated no facts, so nothing noticed when theirs moved. The review rated
    the sweep's profiles, and its facts file holds each profile's facts."""
    pinned = _live_stress_ways()
    found = rf.load(OVERRIDES)
    review = [w for w, adj in pinned.items() if "-review-p" in adj]
    assert len(review) > 15_000
    assert all(w in found and found[w].adjustment_id == pinned[w] for w in review)
    # An alley in the sweep's profile P000050: service, urban, no speed, lanes or count.
    assert found[621467677].facts == {
        "highway": "service",
        "urban": True,
        "speed_mph": None,
        "speed_source": None,
        "lanes_each_way": None,
        "oneway": False,
        "count_band": None,
        "facility": "none",
    }


def test_a_fact_a_facts_file_leaves_unstated_is_not_compared(tmp_path) -> None:
    """The review's lanes on a two-way road that lists a lanes tag of the same number may be
    the tag's total, not the lanes a direction: "?" there, and only the rest is compared."""
    keys = list(rf.SIDECAR_KEYS)
    row = ["residential", True, 25, "posted", rf.UNSTATED, False, None, "none"]
    path = tmp_path / "facts.json"
    path.write_text(json.dumps({"keys": keys, "facts": [row], "groups": {"a": 0}}))
    facts = rf.read_sidecar(path)["a"]
    assert "lanes_each_way" not in facts
    assert rf.facts_problem(facts) is None
    now = {"highway": "residential", "speed_mph": 25, "lanes_each_way": 2, "facility": "none"}
    assert rf.changes(facts, now) == []


def test_a_rerate_group_reads_the_facts_its_rater_was_given() -> None:
    """The first DC group: "Residential street, posted 25 mph, one lane, no count" (DC's
    record gives the 25, so it reads as an agency speed)."""
    found = rf.load(OVERRIDES)
    rated = found[131240439]
    assert rated.adjustment_id == "rerate-dc-r00000-0"
    assert rated.facts == {
        "highway": "residential",
        "urban": True,
        "speed_mph": 25,
        "speed_source": "agency",
        "lanes_each_way": 1,
        "oneway": False,
        "count_band": None,
        "facility": "none",
    }
    # A new painted lane or a second lane each way on it is a change; the lanes tag alone
    # (2, two way, the same one lane each way) is not compared for these facts.
    now = {"highway": "residential", "speed_mph": 25, "lanes": 2, "lanes_each_way": 1}
    assert rf.changes(rated.facts, {**now, "facility": "none"}) == []
    assert rf.changes(rated.facts, {**now, "facility": "lane"}) == ["bike facility none -> lane"]
    assert rf.changes(rated.facts, {**now, "lanes_each_way": 2, "facility": "none"}) == [
        "lanes each way 1 -> 2"
    ]


def test_a_facts_file_named_in_the_manifest_is_read_for_groups_without_facts(tmp_path) -> None:
    folder = tmp_path / "overrides"
    folder.mkdir()
    group = {
        "kind": "stress",
        "value": {"tier": 2, "adjustment_id": "run-a"},
        "reason": "r",
        "evidence": "a rater's sentence",
        "ways": [10, 11],
    }
    (folder / "f.json").write_text(json.dumps({"version": 1, "groups": [group]}))
    (folder / "draft.json").write_text(
        json.dumps({"version": 1, "groups": [{**group, "ways": [12]}]})
    )
    facts = ["residential", True, None, None, 1, False, None, "none"]
    (tmp_path / "facts.json").write_text(
        json.dumps({"keys": list(rf.SIDECAR_KEYS), "facts": [facts], "groups": {"run-a": 0}})
    )
    (tmp_path / "overrides-manifest.json").write_text(
        json.dumps(
            {
                "version": 1,
                "files": [
                    {"file": "f.json", "state": "live", "note": "n", "facts": "facts.json"},
                    {"file": "draft.json", "state": "draft", "note": "n"},
                ],
            }
        )
    )
    found = rf.load(folder)
    assert set(found) == {10, 11}, "a draft file pins nothing"
    assert found[10].facts == dict(zip(rf.SIDECAR_KEYS, facts, strict=True))


def test_the_report_says_how_many_pinned_roads_are_not_checked() -> None:
    text = rf.report_markdown([], 112, 282_000)
    assert "no stored facts (not checked): 281888" in text


# -- a way's own count before its group's band (the 2026-12 look at Calvert St NW) ----------


def test_a_ways_own_count_is_compared_before_the_band() -> None:
    """A group's band of 9,000 to 30,000 hid one way's 10,030 going to 32,676."""
    stored = {"count_band": [9000, 30000], "count": 10030}
    assert rf.changes(stored, {"count": 32676}) == ["count 10,030 -> 32,676 a day"]
    assert rf.changes(stored, {"count": 11500}) == []
    # Only the band where no count of the way's own is stored.
    assert rf.changes({"count_band": [9000, 30000]}, {"count": 32676}) == []
    assert rf.facts_problem({"count": 10030}) is None
    assert rf.facts_problem({"count": "10,030"}) == "facts.count is a whole number or null"


def test_a_facts_files_way_counts_are_each_ways_own(tmp_path) -> None:
    folder = tmp_path / "overrides"
    folder.mkdir()
    group = {
        "kind": "stress",
        "value": {"tier": 3, "adjustment_id": "run-a"},
        "reason": "r",
        "evidence": "a rater's sentence",
        "ways": [10, 11],
    }
    (folder / "f.json").write_text(json.dumps({"version": 1, "groups": [group]}))
    facts = ["secondary", True, 25, "posted", 1, False, [9000, 30000], "none"]
    (tmp_path / "facts.json").write_text(
        json.dumps(
            {
                "keys": list(rf.SIDECAR_KEYS),
                "facts": [facts],
                "groups": {"run-a": 0},
                "way_counts": {"10": 29000, "11": 9500},
            }
        )
    )
    (tmp_path / "overrides-manifest.json").write_text(
        json.dumps(
            {
                "version": 1,
                "files": [{"file": "f.json", "state": "live", "note": "n", "facts": "facts.json"}],
            }
        )
    )
    assert rf.read_way_counts(tmp_path / "facts.json") == {10: 29000, 11: 9500}
    found = rf.load(folder)
    assert (found[10].facts["count"], found[11].facts["count"]) == (29000, 9500)
    now = {"speed_mph": 25, "lanes_each_way": 1, "facility": "none", "count": 29000}
    assert rf.changes(found[10].facts, now) == []
    assert rf.changes(found[11].facts, now) == ["count 9,500 -> 29,000 a day"]
