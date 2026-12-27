"""The facts behind a road's level in the road panel (`core.segment_info.road_facts`; the owner,
2026-11-13: "redesign the panel of each road to adequately reflect the available raw data when
people look at a spot"). Pure: rows are the live segment table's columns as dicts."""

from __future__ import annotations

import json
from datetime import date

from core import segment_info as si
from routemaker import bike_space, pavement


def road(**columns) -> dict:
    return {
        "osm_way_id": 1,
        "stress_tier": 3,
        "stress_rule": "mixed traffic, 25 mph, 2 lanes each way",
        "stress_assumed": json.dumps([]),
        "volume_source": None,
        "volume_aadt": None,
        "volume_year": None,
        "is_trail_class": False,
        "facility": "none",
        "bike_space": None,
        **columns,
    }


def by_id(facts):
    return {f["id"]: f for f in facts}


CITY = road(
    road_speed_mph=25,
    road_lanes=2,
    road_oneway=False,
    road_urban=True,
    volume_source="ddot",
    volume_aadt=24_100,
    volume_year=2023,
    attr_sources=json.dumps(
        {
            "maxspeed": "dc-roadway-block",
            "lanes": "dc-roadway-block",
            "bike": "dc-roadway-block",
            "bike_none": "dc-roadway-block",
        }
    ),
    pavement_pci=78.4,
    pavement_surveyed=date(2026, 3, 2),
)

COUNTRY = road(
    stress_rule="rural, 55 mph, single lane",
    stress_assumed=json.dumps(["maxspeed", "lanes", "shoulder"]),
    road_default_speed_mph=55,
    road_urban=False,
)


def test_a_city_road_with_records_shows_each_with_its_source_and_date():
    facts = by_id(si.road_facts(CITY))
    assert list(facts) == ["speed", "traffic", "lanes", "facility", "setting", "pavement"]
    assert facts["speed"]["kind"] == si.RECORD
    assert facts["speed"]["value"] == "25 mph (40 km/h), posted"
    assert facts["speed"]["source"] == "DDOT street record"
    assert facts["traffic"]["value"] == "24,100 vehicles a day"
    assert (facts["traffic"]["source"], facts["traffic"]["date"]) == ("DDOT count", "2023")
    assert facts["lanes"]["value"] == "2 each way"
    assert facts["facility"]["value"] == "None"
    assert facts["facility"]["source"] == "DDOT street record"
    assert facts["setting"]["value"] == "Urban"
    # Pavement is shown, with its survey year, but is no input to the level.
    assert facts["pavement"]["value"] == "Good (78 of 100)"
    assert facts["pavement"]["date"] == "2026"
    assert facts["pavement"]["input"] is False
    assert "surveyed 2026-03-02" in facts["pavement"]["detail"]


def test_travel_speed_has_no_line_since_no_department_publishes_it():
    # The owner, 2026-11-13: "If no department of transportation has it, then don't include it".
    ids = {f["id"] for f in si.road_facts(CITY)} | {f["id"] for f in si.road_facts(COUNTRY)}
    assert "travel_speed" not in ids
    assert all(f["label"] != "Travel speed" for f in si.road_facts(CITY))


def test_a_country_road_with_little_data_looks_thin():
    facts = by_id(si.road_facts(COUNTRY))
    assert list(facts) == ["speed", "traffic", "lanes", "facility", "shoulder", "setting"]
    # No bike tags at all: not known, never "None", and not counted as evidence either way.
    assert (facts["facility"]["value"], facts["facility"]["input"]) == ("Not known", False)
    assert facts["speed"]["kind"] == si.ESTIMATED
    assert facts["speed"]["value"] == "55 mph (89 km/h)"
    assert facts["speed"]["source"] == "Nothing posted; the law's default here"
    assert facts["traffic"]["kind"] == si.ESTIMATED
    assert facts["lanes"] == {**facts["lanes"], "kind": si.ESTIMATED, "value": "1 each way"}
    assert facts["shoulder"]["value"] == "Under 4 ft"
    assert facts["setting"]["kind"] == si.RECORD
    evidence = si.evidence_of(list(facts.values()))
    assert evidence["strength"] == "thin"
    assert evidence["words"] == "Thin evidence: 1 of 5 from records"


def test_evidence_counts_only_the_level_inputs():
    evidence = si.evidence_of(si.road_facts(CITY))
    assert (evidence["records"], evidence["inputs"]) == (5, 5)
    assert evidence["words"] == "Strong evidence: 5 of 5 from records"


def test_an_estimated_speed_is_the_one_the_level_used():
    # The rule read a narrow rural road at 25 mph; the law's 50 is not what the level used.
    narrow = road(
        stress_rule="narrow rural road, 25 mph",
        stress_assumed=json.dumps(["maxspeed"]),
        road_default_speed_mph=50,
    )
    speed = by_id(si.road_facts(narrow))["speed"]
    assert speed["value"] == "25 mph (40 km/h)"
    assert speed["source"] == "Nothing posted; read from the road's type"


def test_a_speed_with_no_unit_is_an_estimate():
    row = road(road_speed_mph=30, stress_assumed=json.dumps(["maxspeed unit"]))
    speed = by_id(si.road_facts(row))["speed"]
    assert (speed["kind"], speed["source"]) == (si.ESTIMATED, "Unit not mapped; read as mph")


def bike_line(**columns):
    if isinstance(columns.get("attr_sources"), dict):
        columns["attr_sources"] = json.dumps(columns["attr_sources"])
    found = by_id(si.road_facts(road(**columns))).get("facility")
    return found and (found["value"], found["source"])


DDOT = "DDOT street record"


def test_none_only_where_a_source_says_none():
    """The owner, 2026-12-26: Three Oaks Parkway has bike lanes our sources lack."""
    unknown = ("Not known", None)
    assert bike_line() == unknown
    assert bike_line(attr_sources={"bike": "default", "lanes": "fdot-rci"}) == unknown
    # OSM says something of the sides, but neither a lane nor a none.
    assert bike_line(attr_sources={"bike": "osm"}) == unknown
    assert bike_line(bike_space="none") == ("None", "OpenStreetMap")
    # DDOT's record lists every lane; the overlay says where it has none on any block.
    ddot = {"bike": "default", "lanes": "dc-roadway-block"}
    assert bike_line(attr_sources=ddot) == unknown
    assert bike_line(attr_sources={**ddot, "bike_none": "dc-roadway-block"}) == ("None", DDOT)
    # Never beside a bikeway of its own.
    assert bike_line(bike_space="none", separate_bikeway=True)[0] == "Separate bikeway alongside"


def test_a_table_built_before_bike_space_never_guesses_none():
    row = road(attr_sources=json.dumps({"bike": "dc-roadway-block"}))
    del row["bike_space"]
    assert by_id(si.road_facts(row))["facility"]["value"] == "Not known"  # maybe a one-side lane


def test_what_a_road_has_for_bikes_is_named():
    for columns, words in (
        ({"facility": "protected"}, "Protected"),
        ({"facility": "lane"}, "Painted"),
        ({"facility": "lane", "bike_space": "buffered"}, "Painted, buffered"),
        ({"facility_shown": "lane"}, "Painted (against traffic only)"),
        ({"bike_space": "lane_one_side"}, "Painted, one side only"),
        ({"separate_bikeway": True}, "Separate bikeway alongside"),
        ({"bike_space": "sharrows"}, "Sharrows only"),
        ({"bike_space": "shoulder"}, "Shoulder only"),
    ):
        assert bike_line(**columns)[0] == words
        details = {r["label"]: r["value"] for r in si.riding_rows(road(**columns))}
        if columns.get("facility", "none") == "none" and "facility_shown" not in columns:
            assert details["Bike facility"] == words
    assert set(si.BIKE_SPACE_WORDS) | {"buffered"} == set(bike_space.CODES)


def test_details_credit_the_agency_that_recorded_the_lane():
    row = road(facility="lane", attr_sources=json.dumps({"bike": "fdot-rci"}))
    assert si.riding_rows(row)[0]["source"] == "FDOT Roadway Characteristics Inventory"


def test_no_unknown_line_where_no_lane_could_matter():
    assert bike_line(bike_access_reason="motorway") is None
    assert bike_line(map_class="alley") is None
    assert bike_line(bike_access_reason="override_open") == ("Not known", None)


def test_bike_space_reads_the_tags():
    street = {"highway": "secondary"}
    for tags, code in (
        ({}, None),
        ({"cycleway:both": "lane"}, None),
        ({"cycleway:both": "lane", "cycleway:both:buffer": "yes"}, "buffered"),
        ({"cycleway:right": "lane", "cycleway:left": "no"}, "lane_one_side"),
        ({"cycleway:right": "track"}, "protected_one_side"),
        ({"cycleway:right": "separate"}, "separate"),
        ({"cycleway:right": "separate", "cycleway:left": "lane"}, "one_side_and_separate"),
        ({"cycleway": "shared_lane"}, "sharrows"),
        ({"cycleway": "share_busway"}, "bus"),
        ({"cycleway:both": "no"}, "none"),
        # One side's no says nothing of the other.
        ({"cycleway:right": "no"}, None),
        ({"shoulder": "yes"}, "shoulder"),
        ({"shoulder:both:width": "0.5"}, None),
        ({"shoulder": "yes", "cycleway": "no"}, "shoulder"),
        ({"oneway": "yes", "cycleway:right": "lane"}, None),
    ):
        assert bike_space.bike_space({**street, **tags}) == code, tags
    assert bike_space.bike_space({"highway": "cycleway"}) is None


def test_no_evidence_line_where_a_rating_row_set_the_level():
    row = {**CITY, "stress_adjustment_id": "2026-11-12-owner-side-streets:1"}
    assert si.evidence_of(si.road_facts(row), row) is None
    assert si.evidence_of(si.road_facts(CITY), CITY) is not None


def test_evidence_breaks():
    def facts(records, estimates):
        return [{"input": True, "kind": si.RECORD}] * records + [
            {"input": True, "kind": si.ESTIMATED}
        ] * estimates

    assert si.evidence_of(facts(3, 1))["strength"] == "strong"
    assert si.evidence_of(facts(2, 2))["strength"] == "some"
    assert si.evidence_of(facts(1, 2))["strength"] == "thin"
    assert si.evidence_of([]) is None


def test_lane_width_and_parking_only_beside_a_painted_lane():
    assumed = json.dumps(["cycleway width", "parking"])
    plain = by_id(si.road_facts(road(stress_assumed=assumed)))
    lane = by_id(si.road_facts(road(stress_assumed=assumed, facility="lane")))
    assert "lane_width" not in plain and "parking" not in plain
    assert lane["lane_width"]["value"] == "Read as narrow"
    assert lane["parking"]["kind"] == si.ESTIMATED
    assert lane["facility"]["value"] == "Painted"


def test_paths_and_trails_have_no_facts():
    assert si.road_facts(road(is_trail_class=True)) == []


def test_the_card_words_each_fact_as_a_label_and_one_short_value():
    cards = by_id([si.card_fact(f) for f in si.road_facts(CITY)])
    assert {f["label"]: f["value"] for f in cards.values()} == {
        "Speed limit": "25 mph (40 km/h)",
        "Vehicles a day": "24,100",
        "Lanes": "2 each way",
        "Bike lane": "None",
        "Setting": "Urban",
        "Pavement": "Good (78 of 100)",
    }
    # An estimate keeps its kind, and one with a range says it in its note.
    row = road(volume_estimate=json.dumps({"aadt": 1200, "low": 400, "high": 3000}))
    traffic = si.card_fact(by_id(si.road_facts(row))["traffic"])
    assert (traffic["value"], traffic["kind"]) == ("Not counted; about 1,200", si.ESTIMATED)
    assert traffic["detail"].startswith("Usually 400 to 3,000. ")
    # A count that looks wrong still says so.
    odd = road(volume_source="ddot", volume_aadt=32_676, volume_check="3.3 times the 2020 count")
    assert si.card_fact(by_id(si.road_facts(odd))["traffic"])["value"] == (
        "32,676. Check: 3.3 times the 2020 count"
    )


def test_the_summary_leaves_the_facts_lines_to_the_facts():
    summary = [
        {
            "id": "stress",
            "label": "Traffic stress",
            "value": "LTS 3 · For experienced cyclists · measured",
        },
        {"id": "why", "label": "Why", "value": "mixed traffic"},
        {"id": "speed", "label": "Speed", "value": "25 mph"},
        {"id": "lanes", "label": "Lanes", "value": "2 each way"},
        {"id": "traffic", "label": "Traffic", "value": "24,100 a day"},
        {"id": "bikes", "label": "Bikes", "value": "Allowed"},
    ]
    kept = si.with_facts(summary, CITY, si.road_facts(CITY))
    assert [line["id"] for line in kept] == ["stress", "why", "bikes"]
    # The how-sure words go: the evidence line says it now.
    assert kept[0]["value"] == si.stress_short(3)
    # With no facts (a path), the summary is as it was.
    assert si.with_facts(summary, CITY, []) == summary


def test_a_rider_checked_level_keeps_its_word():
    row = {**CITY, "stress_adjustment_id": "edit-12"}
    summary = [{"id": "stress", "label": "Traffic stress", "value": "x"}]
    assert si.with_facts(summary, row, si.road_facts(row))[0]["value"].endswith("rider-checked")


def test_pavement_columns_only_where_the_survey_speaks_for_the_street():
    def reading(why):
        return pavement.Reading(1, 61.0, date(2026, 2, 27), ("a",), None, why)

    assert pavement.panel_columns(None) == {"pavement_pci": None, "pavement_surveyed": None}
    assert pavement.panel_columns(reading("not_street"))["pavement_pci"] is None
    assert pavement.panel_columns(reading("unpaved"))["pavement_pci"] is None
    # An approved correction says the survey is wrong or stale there: not shown.
    assert pavement.panel_columns(reading("override"))["pavement_pci"] is None
    for why in ("pci", "osm_newer"):
        assert pavement.panel_columns(reading(why)) == {
            "pavement_pci": 61.0,
            "pavement_surveyed": date(2026, 2, 27),
        }


def test_the_narrative_says_why_from_the_rule_and_the_facts():
    def said(row):
        facts = si.road_facts(row)
        return si.narrative(row, facts)

    # The fact lines say the numbers.
    assert said(CITY) == "Shared lane with cars."
    lane = road(
        stress_tier=2,
        stress_rule="bike lane, 30 mph",
        facility="lane",
        road_speed_mph=30,
        road_lanes=1,
        volume_source="vdot",
        volume_aadt=6000,
        volume_year=2024,
    )
    assert said(lane) == "Painted bike lane beside traffic."
    thin = road(
        stress_rule="mixed traffic, 55 mph", stress_assumed=json.dumps(["maxspeed", "lanes"])
    )
    # Estimates are not said as facts: the rule's words stand in.
    assert said(thin) == "55 mph (89 km/h), mixed traffic."
    # A path, and an owner's row with its own note.
    assert said(
        road(is_trail_class=True, stress_rule="trail-class way (cycleway, open to bicycles)")
    ).startswith("Path away from traffic: no cars")
    noted = {
        **CITY,
        "stress_adjustment_id": "2026-11-12-owner:1",
        "stress_adjustment_note": "Underpass with fast merging traffic",
        "stress_adjustment_display": "map",
    }
    assert said(noted) == "Underpass with fast merging traffic."


def test_the_narrative_on_side_paths_and_avoid():
    def said(row):
        facts = si.road_facts(row)
        return si.narrative(row, facts)

    side = road(
        is_trail_class=True,
        stress_rule="path beside a busy road, road at LTS 4, crossings score 30 a mile",
    )
    assert said(side).startswith("Path beside a busy road (LTS 4)")
    avoid = road(stress_tier=5, stress_rule="legal but avoid, 55 mph")
    assert said(avoid).startswith("Avoid: highway-like road")
    assert "Avoid: avoid" not in said(avoid)
    noted = road(
        stress_tier=5,
        stress_rule="override: stress adjustment 2026-11-01-owner:3",
        stress_adjustment_id="2026-11-01-owner:3",
        stress_adjustment_note="Blind curve with no shoulder",
        stress_adjustment_display="map",
    )
    assert said(noted) == "Blind curve with no shoulder."


# --- Setting bands (the owner, 2026-11-13: "Setting can have in it people and jobs within a
# half mile"). Counts are over the way's half-mile corridor; the panel says them for a
# typical half-mile circle on it.


def counted(people, jobs, sq_mi=si.setting.CIRCLE_SQ_MI, homes=0, **columns):
    columns.setdefault("road_urban", True)
    return road(
        setting_people=people,
        setting_homes=homes,
        setting_jobs=jobs,
        setting_sq_mi=sq_mi,
        **columns,
    )


def test_the_setting_line_names_the_band_and_the_people_and_jobs_behind_it():
    # 0.785 sq mi (one circle): 2,600 people and 650 jobs is about 4,140 a square mile, urban.
    fact = by_id(si.road_facts(counted(2_600, 650)))["setting"]
    assert (
        fact["value"]
        == "Urban: about 2,600 people and about 650 jobs within half a mile of a spot here"
    )
    assert fact["source"] == "U.S. Census Bureau (2020 people, 2023 jobs)"
    # The source names both years, so no date follows it on the card.
    assert fact["date"] is None
    assert fact["detail"] == (
        "Counts are for an average half-mile circle (0.8 square miles) along this road. People "
        "and jobs a square mile: remote under 50, rural under 500, suburban under 4,000, urban "
        "above that; dense core, 25,000 jobs or more. Water counts as empty land. Homes nearby: "
        "under 10. These bands never change the level, which counts this road as urban: inside a "
        "Census urban area."
    )
    # Still an input: the urban/rural switch the level reads is part of the line.
    assert fact["input"] is True


def test_each_band_from_people_and_jobs_a_square_mile():
    circle = si.setting.CIRCLE_SQ_MI

    def band_of(people, jobs):
        return by_id(si.road_facts(counted(people * circle, jobs * circle)))["setting"]["value"]

    assert band_of(30, 10).startswith("Remote:")
    assert band_of(300, 100).startswith("Rural:")
    assert band_of(2_000, 1_000).startswith("Suburban:")
    assert band_of(8_000, 3_000).startswith("Urban:")
    assert band_of(10_000, 30_000).startswith("Dense core:")


def test_a_long_road_is_said_per_half_mile_circle_not_for_its_whole_corridor():
    # Ten circles' worth of area: the counts are said for one typical circle.
    fact = by_id(si.road_facts(counted(15_700, 3_925, sq_mi=10 * si.setting.CIRCLE_SQ_MI)))
    assert fact["setting"]["value"] == (
        "Suburban: about 1,600 people and about 390 jobs within half a mile of a spot here"
    )


def test_an_empty_place_says_under_ten_and_reads_remote():
    fact = by_id(si.road_facts(counted(0, 3, road_urban=False)))["setting"]
    assert (
        fact["value"]
        == "Remote: under 10 people and under 10 jobs within half a mile of a spot here"
    )
    assert "outside a Census urban area" in fact["detail"]


def test_the_card_says_the_people_and_jobs_in_fewer_words():
    def said(people, jobs):
        return si.card_fact(by_id(si.road_facts(counted(people, jobs)))["setting"])["value"]

    assert said(2_600, 650) == "Urban: about 2,600 people, 650 jobs within half a mile"
    assert said(0, 3) == "Remote: under 10 people and under 10 jobs within half a mile"
    # "under" is never read as covering a counted number.
    assert said(0, 20).startswith("Remote: under 10 people and about ")


def test_without_counts_the_line_says_urban_or_rural_as_before():
    assert by_id(si.road_facts(CITY))["setting"]["value"] == "Urban"
    assert by_id(si.road_facts(COUNTRY))["setting"]["value"] == "Rural"


def test_counts_without_the_urban_flag_are_shown_but_not_an_input():
    row = counted(2_600, 650)
    row.pop("road_urban")
    fact = by_id(si.road_facts(row))["setting"]
    assert fact["value"].startswith("Urban:")
    assert fact["input"] is False
    assert fact["detail"].endswith("These bands never change the level.")
