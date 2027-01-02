"""The road and junction cards in Spanish (`core.cards_es`): no English word is left but a
rater's note, names and credits, and the English answer is untouched."""

from __future__ import annotations

import copy
import datetime
import itertools
import json
import re

import pytest
from django.http import HttpResponse

from core import api, cards_es, junction_facts, segment_info, stress_edits
from routemaker import (
    agency_lts,
    bike_space,
    ddot_rules,
    hazards,
    lang,
    mdot_sha_rules,
    ridetime,
    sidewalks,
    stress,
    trail_facts,
)
from routemaker.lang_es_plan import ES_PLAN

ROUTER = {"bicycle": True, "name": "Main Street", "use": "road", "classification": "primary"}


def road(**over) -> dict:
    """A live row of a counted, posted road."""
    row = {
        "osm_way_id": 1,
        "stress_tier": 3,
        "stress_half": False,
        "stress_rule": "mixed traffic, 30 mph, single lane",
        "stress_assumed": [],
        "volume_source": "vdot",
        "volume_aadt": 12_000,
        "volume_year": 2023,
        "is_trail_class": False,
        "is_unpaved": False,
        "is_rough": False,
        "distance_m": 3.2,
        "on_lon": -77.0,
        "on_lat": 38.9,
        "map_class": "road",
        "facility": "none",
        "road_lanes": 2,
        "road_speed_mph": 35.0,
        "road_oneway": False,
        "road_urban": True,
        "attr_sources": {"maxspeed": "vdot", "lanes": "osm"},
        "bike_access_reason": None,
        "bike_space": None,
        "trail_tags": None,
        "stress_adjustment_id": None,
    }
    return {**row, **over}


SETTING = {"setting_people": 2000, "setting_homes": 900, "setting_jobs": 700, "setting_sq_mi": 0.8}


def rules() -> list[str]:
    """The rules the classifier writes, and those joined after them."""
    mixed = ["35 mph or above", "30 mph, single lane", "30 mph, multilane", "25 mph, single lane"]
    mixed += ["20 mph or below, urban multilane"]
    after = [
        "low volume",
        "mid volume",
        "high volume",
        "rough surface",
        "arterial floor",
        "collector floor",
        "two-way floor",
        "wide one-way floor",
        "two-way busy",
        "wide one-way busy",
        "shoulder read as a lane",
        "painted lane on a busy street",
        stress.NARROW_ROAD_RULE,
        stress.RURAL_FLOOR_RULE,
        stress.SERVICE_ROAD_RULE,
        stress.BUSY_STREET_RULE,
        stress.VERY_BUSY_STREET_RULE,
        stress.BUSY_RURAL_HIGHWAY_RULE,
        stress.QUIET_RESIDENTIAL_RULE,
        stress.COUNTED_ARTERIAL_RULE,
        "busy street",
        agency_lts.PAINTED_LANE_REASON,
        *agency_lts.SUPERSEDED_WHERE_FACILITY.values(),
    ]
    out = [f"mixed traffic, {m}" for m in mixed]
    out += [f"mixed traffic, 30 mph, single lane, {a}" for a in after]
    for speed, parking, width, kind in itertools.product(
        (25, 30, 35, 40), (True, False), (None, 3.0), ("bike lane", "paved shoulder")
    ):
        out.append(stress._bike_lane_tier(speed, 1, width, parking, facility=kind)[1])
    out += [f"{k}, decent, 40 mph: a tier below mixed traffic" for k in ("bike lane",)]
    out += ["paved shoulder, decent, 40 mph: a tier below mixed traffic"]
    out += [
        "separated track alongside",
        "legal but avoid: expressway posted 55 mph (Furth: mixed traffic, 35 mph or above)",
        stress.USE_SIDEPATH_RULE,
        stress.MOTORWAY_AVOID_RULE,
        stress.USE_SIDEPATH_ON_ROAD_RULE,
        f"{stress.RURAL_EXPRESSWAY_PREFIX} 55 mph, often no way around",
        f"{stress.FAST_MULTILANE_PREFIX} 55 mph",
        "closed to motor traffic: an off-road path (was: x)",
        "mixed traffic; curated lane at x: LTS 4",
        "override: stress adjustment r-1",
        "override: stress adjustment moco-lts5-1",
        "named corridor: a, b",
        sidewalks.RULE,
        sidewalks.LAST_RESORT_RULE,
        "",
        "agency rating: MDOT SHA LTS 4, our LTS 4.5, rural road floor",
    ]
    out += [f"motor-only classification ({h})" for h in sorted(stress.MOTOR_ONLY)]
    for key, value in itertools.product(
        (*stress.MOTOR_RESTRICTION_KEYS, "access"),
        sorted(stress.MOTOR_CLOSED_VALUES | stress.MOTOR_LIMITED_VALUES),
    ):
        out.append(f"motor traffic restricted ({key}={value}), LTS 2 at most, posted 25 mph")
    for kind in (None, *segment_info._TRAIL_KINDS):
        out.append(stress.trail_rule("cycleway", kind))
    beside = f"{stress.BESIDE_BUSY_ROAD_RULE} (road at LTS 3), trail-class way (cycleway)"
    out += [
        beside,
        beside.replace("road at LTS 3", "road rated Avoid"),
        f"{beside}; crossings score 12 a mile; crosses a slip lane",
        f"{beside}; crossings score 12 a mile",
        f"{beside}, {stress.ESTIMATED_RULE}",
        f"{stress.trail_rule('cycleway', None)}, {stress.ESTIMATED_RULE}",
    ]
    return out


def notes() -> list[str]:
    """The agencies' readings' notes (`mdot_sha_rules.words`, `ddot_rules.words`)."""
    out = [f"read as LTS 3: {w}" for w in mdot_sha_rules.RULE_WORDS.values()]
    out += [f"read as LTS 3.5: {w}" for w in ddot_rules.RULE_WORDS.values()]
    out += [
        "read as LTS 3: a two-lane street at 30 mph or less; SHA's record: urban; 1 lane;"
        " posted 30 mph; 1200 cars a day by SHA's count",
        "read as LTS 3: a two-lane street at 30 mph or less; SHA's record: rural; lanes unknown;"
        " assumed 30 mph; no count",
        "read as LTS 3: a two-lane street at 30 mph or less; SHA's record: rural; 4 lanes;"
        " no count",
        "read as LTS 4: a busy roadway DDOT rated with the path or lane beside it (DDOT 2020 LTS 1"
        " and formula LTS 3 on 45334 cars a day and 4 through lanes and a painted bike lane)",
        "read as LTS 4: a counted street too busy for LTS 1 (DDOT 2020 LTS 1 and formula LTS 3"
        " on 1 through lane)",
        "read as LTS 4: a counted street too busy for LTS 1 (DDOT 2020 LTS 1 and formula LTS 3)",
        "not read higher: the road is posted 30 mph where SHA's record says 40 mph",
    ]
    return out


def held(note: str, used: str = agency_lts.FORMULA_USED) -> dict:
    return {
        "agencies": [
            {"agency": "ddot", "name": "DDOT", "level": 1, "read_as": 3, "note": note},
            {"agency": "mdot-sha", "name": "MDOT SHA", "level": 5},
            {"agency": "moco", "name": "Montgomery County Planning", "level": 5},
            {"agency": "moco", "name": "Montgomery County Planning", "level": 3},
        ],
        "formula": 3,
        "formula_half": True,
        "formula_rule": "mixed traffic, 30 mph, single lane",
        "used": used,
        "override": {"source": agency_lts.OWNER, "level": 3.5, "name": "Owner"},
    }


CHECKS = "; ".join(
    [
        "3.3 times the 2020 count (10,030)",
        "2.5 times the older count (4,000)",
        "over 20,000 a day on 2 through lanes",
        "over 9,000 a day on 1 through lane",
        "4.0 times the street's counts nearby (3,000)",
        "one count for 5 streets in a row",
    ]
)

BUS = {
    "lanes": [
        {"direction": "westbound", "hours": "7 am - 9:30 am; 4 pm - 6:30 pm", "extents": None},
    ],
    "osm": "none",
}


def rows() -> list[dict]:
    out = [road(stress_rule=r) for r in rules()]
    out += [road(stress_rule=r, is_trail_class=True, stress_tier=1) for r in rules()[-10:]]
    out += [road(stress_ratings=held(n)) for n in notes()]
    out += [
        road(stress_ratings=held("read as LTS 3: a four-lane road over 10000 cars a day", used))
        for used in segment_info._USED_WORDS
    ]
    out += [
        road(
            stress_ratings={
                "agencies": [{"agency": "mdot-sha", "name": "MDOT SHA", "level": 5}],
                "used": agency_lts.FORMULA_USED,
            }
        )  # fmt: skip
    ]
    out += [road(stress_tier=t, stress_half=h) for t in range(1, 6) for h in (False, True)]
    out += [
        road(bike_access_reason=r, map_class="barred") for r in (*segment_info.ACCESS_WORDS, None)
    ]
    out += [road(volume_source=s) for s in (*segment_info.VOLUME_SOURCES, None)]
    out += [
        road(attr_sources={k: s for k in ("maxspeed", "lanes", "bike", "shoulder", "bike_none")})
        for s in segment_info.ATTR_SOURCES
    ]
    out += [road(bike_space=s) for s in segment_info.BIKE_SPACE_WORDS]
    out += [road(facility=f, facility_shown=s) for f in segment_info.FACILITY_WORDS
            for s in (None, "lane")]  # fmt: skip
    out += [road(facility="lane", bike_space=bike_space.BUFFERED)]
    out += [road(hazard=k) for k in hazards.KINDS] + [road(hazard="cobbles,rails/list")]
    out += [road(ddot_bus_lane=BUS), road(ddot_bus_lane={"elsewhere": ["eastbound", "westbound"],
                                                        "osm": "bus"})]  # fmt: skip
    out += [road(ddot_bus_lane={"lanes": [{"hours": "7 am - 7 pm; Mon - Saturday",
                                           "extents": "Half St to 10th St SE"}],
                                "osm": "bus"})]  # fmt: skip
    out += [road(pavement_pci=p, pavement_surveyed="2025-03-01") for p in (90, 60, 20)]
    out += [road(volume_check=CHECKS, walk_bike=True)]
    out += [road(scenic="Covered bridge", car_free_when=[w])
            for w in (ridetime.WEEKEND, ridetime.WEEKDAY_RUSH,
                      ridetime.WEEKDAY_OFFPEAK, ridetime.NIGHT)]  # fmt: skip
    out += [road(is_unpaved=u, is_rough=r, trail_bridge=b, is_trail_class=t, roadside=t)
            for u in (None, True, False) for r in (True, False) for b in (None, 1, 2)
            for t in (True, False)]  # fmt: skip
    # Nothing posted, counted or mapped.
    assumed = ["maxspeed", "lanes", *(e[0] for e in segment_info.ESTIMATED_EXTRAS)]
    bare = road(
        road_speed_mph=None, road_lanes=None, volume_aadt=None, stress_assumed=assumed,
        facility="lane", **SETTING
    )  # fmt: skip
    out += [bare, {**bare, "road_oneway": True, "road_urban": None}, {**bare, "road_urban": False}]
    out += [{**bare, "road_default_speed_mph": 30.0}, {**bare, "stress_rule": "collector floor"}]
    out += [{**bare, "road_default_speed_mph": 25.0, "stress_rule": "collector floor"}]
    out += [
        {**bare, "volume_estimate": {"aadt": 900, "source": s, "year": 2024, **more}}
        for s in (*segment_info.ESTIMATE_SOURCES, "other")
        for more in ({}, {"low": 400, "high": 1200}, {"average": True})
    ]
    out += [road(stress_assumed=["maxspeed unit"], road_lanes_fewer=1)]
    out += [
        road(setting_people=p, setting_jobs=j, setting_homes=h, setting_sq_mi=s, road_urban=u)
        for p, j, h, s, u in [
            (2, 2, 2, 5.0, False),
            (2, 900, 2, 5.0, None),
            (900, 2, 300, 0.8, True),
            (90_000, 90_000, 9_000, 0.8, True),
        ]
    ]
    # A rater's row with no note: the road's own evidence.
    rated = {"stress_adjustment_id": "r-1", "stress_rule": "override: stress adjustment r-1",
             "stress_computed_tier": 2, "stress_adjustment_direction": "up"}  # fmt: skip
    for category in segment_info.ADJUSTMENT_CATEGORIES:
        out += [road(**rated, stress_adjustment_category=category, stress_pending=True)]
    for lanes, oneway, fewer in itertools.product((1, 2, 4, 5), (True, False), (None, 1)):
        out += [road(**rated, **SETTING, road_lanes=lanes, road_oneway=oneway,
                     road_lanes_fewer=fewer)]  # fmt: skip
    out += [{**bare, **rated}, {**bare, **rated, "road_speed_mph": 25.0}]
    out += [
        {**bare, **rated, "volume_aadt": 5},
        road(**{**rated, "stress_adjustment_id": "edit-1"}),
    ]
    out += [road(**{**rated, "stress_adjustment_id": f"{p}1"}) for p in ("moco-lts5-",)]
    # Without the newer columns.
    old = road()
    for column in ("facility", "road_speed_mph", "road_lanes", "bike_access_reason"):
        old.pop(column)
    out += [old, {**old, "is_trail_class": True}, road(mass_usable_width_m=7.5)]
    out += [road(mass_usable_width_m=None), road(mass_usable_width_m=None, stress_tier=5)]
    out += [road(reviewer_surface={"surface": None}),
            road(reviewer_surface={"surface": "rough"}),
            road(reviewer_surface={"surface": "gravel", "applied": True}),
            road(reviewer_surface={"surface": "gravel", "applied": True},
                 is_unpaved=True)]  # fmt: skip
    # Mountain-bike trails.
    tags = [
        *({"surface": s} for s in trail_facts.SURFACE_WORDS),
        *({"smoothness": s} for s in trail_facts.SMOOTHNESS_WORDS),
        *({"trail_visibility": s} for s in trail_facts.VISIBILITY_WORDS),
        *({"mtb:scale:uphill": str(s)} for s in trail_facts.UPHILL_WORDS),
        *({"sac_scale": s} for s in trail_facts.SAC_WORDS),
        {"surface": "dirt;rock", "width": "3 ft", "oneway": "yes"},
        {"mtb:scale": "2", "mtb:scale:imba": "2"},
        {"mtb:scale": "1", "mtb:scale:imba": "3"},
        {"mtb:scale": "3"},
    ]
    out += [
        road(is_trail_class=True, mtb_only=True, bike_access_reason="mtb", trail_tags=t,
             mtb_level=level, mtb_name="Rock Run", trail_name="Big Trail", facility="none")
        for t in tags for level in (None, 1, 4)
    ]  # fmt: skip
    return out


# Names and credits: what an answer may keep in English, taken out before the check.
CREDITS = sorted(
    {
        *segment_info.VOLUME_SOURCES.values(),
        *segment_info.ATTR_SOURCES.values(),
        *(name for name, _rank in agency_lts.AGENCIES.values()),
        "National Park Service",
        "Main Street",
        "Bicycle Level of Traffic Stress",
        "Wilderness Act",
        "University of Montana",
        "Rock Run",
        "Big Trail",
        "Half St",
        "Baltimore City",
        "City of Alexandria",
        "City of Orlando",
        "City of St. Petersburg",
        "Lee County",
        "Sarasota County",
    },
    key=len,
    reverse=True,
)
_ENGLISH = re.compile(
    r"\b(?:the|and|of|or|with|for|this|not|no road|road|street|lane|bike|bikes|traffic|closed|used"
    r"|rated|posted|counted|mapped|path|trail|from|level|limit|about|each|way|day)\b",
    re.IGNORECASE,
)


def english_in(value) -> list[str]:
    """The texts of an answer with an English word in them, names and credits aside."""
    if isinstance(value, dict):
        return [
            f"{key}: {text}" if isinstance(part, str) else text
            for key, part in value.items()
            if key not in ("id", "title", "kind_id", "url", "strength", "control_key", "name")
            and not (key == "kind" and part in ("record", "estimated"))
            for text in english_in(part)
        ]
    if isinstance(value, list):
        return [text for part in value for text in english_in(part)]
    if not isinstance(value, str):
        return []
    bare = re.sub(r"https?://\S+", "", value)
    for name in CREDITS:
        bare = bare.replace(name, "")
    return [value] if _ENGLISH.search(bare) else []


def marked(value) -> list[str]:
    """The values marked as left in English."""
    if isinstance(value, dict):
        own = [str(value.get("value"))] if value.get("lang") == "en" else []
        return own + [text for part in value.values() for text in marked(part)]
    if isinstance(value, list):
        return [text for part in value for text in marked(part)]
    return []


def spanish(row: dict, router: dict = ROUTER) -> dict:
    with lang.speaking("es"):
        return cards_es.road_card(segment_info.describe(row, router))


def every_card() -> list[dict]:
    found = []
    for row in rows():
        for bicycle in (True, False, None):
            found.append((row, {**ROUTER, "bicycle": bicycle}))
    for use in segment_info.USE_WORDS:
        found.append((road(), {**ROUTER, "use": use, "name": None}))
    for kind in (*segment_info.CLASS_WORDS, ""):
        found.append((road(), {**ROUTER, "use": "", "classification": kind}))
    return found


def test_no_english_is_left_on_any_road_card():
    left = set()
    for row, router in every_card():
        card = spanish(row, router)
        left |= set(english_in(card)) | {f"marked: {text}" for text in marked(card)}
    assert sorted(left) == []


NOTE = "Riders say drivers pass close here, near the bridge."


def noted_row() -> dict:
    return road(
        stress_adjustment_id="edit-1",
        stress_adjustment_note=NOTE,
        stress_adjustment_display="map",
        stress_adjustment_reason=None,
    )


def answer_at(monkeypatch, row: dict | None, language: str) -> dict:
    """The endpoint's answer: `segment_info` with the reads of the database and router replaced."""
    monkeypatch.setattr(
        segment_info, "nearest_row", lambda *_: row and {**row, "distance_m": 3, **SPOT}
    )
    monkeypatch.setattr(segment_info, "router_facts", lambda *_: ROUTER)
    monkeypatch.setattr(stress_edits, "surface_of", lambda _way: None)
    monkeypatch.setattr(stress_edits, "routing_pending", lambda _way: False)
    asked = api.SegmentInfoIn(lat=38.9, lon=-77.0, lang=language)
    with lang.speaking(asked.lang):
        found = segment_info.segment_info(38.9, -77.0)
    return api.SegmentInfoOut(**found, attribution=[]).model_dump()


SPOT = {"on_lat": 38.9, "on_lon": -77.0}


def test_a_spanish_card_in_whole_sentences(monkeypatch):
    card = answer_at(monkeypatch, road(volume_aadt=None), "es")
    lines = {line["label"]: line["value"] for line in card["summary"]}
    assert card["lang"] == card["narrative_lang"] == "es"
    assert card["title"] == "Main Street"
    assert lines["Bicis"] == "Permitidas"
    speed = next(f for f in card["facts"] if f["id"] == "speed")
    assert speed["label"] == "Límite de velocidad"
    assert speed["detail"].endswith(
        "Es el límite, no la velocidad medida. Se considera junto con el tráfico y los carriles."
    )
    assert english_in(card) == [] and marked(card) == []


def test_a_raters_note_stays_in_english_and_says_so(monkeypatch):
    card = answer_at(monkeypatch, noted_row(), "es")
    assert (card["narrative"], card["narrative_lang"]) == (NOTE, "en")
    whys = [line for line in card["summary"] if line["label"] == "Por qué"]
    assert whys == [{"id": "why", "label": "Por qué", "value": NOTE, "lang": "en"}]
    assert set(marked(card)) == {NOTE}


@pytest.mark.parametrize("language", ["en", "fr", "xx"])
def test_every_other_language_gets_todays_answer(monkeypatch, language):
    for row in (road(), noted_row(), None):
        card = answer_at(monkeypatch, row, language)
        assert '"lang"' not in json.dumps(card) and "narrative_lang" not in card
        if row:
            plain = segment_info.describe({**row, "distance_m": 3, **SPOT}, ROUTER)
            assert card["summary"] == plain["summary"] and card["facts"] == plain["facts"]


def test_the_english_answer_is_not_changed_by_a_spanish_one():
    made = segment_info.describe(road(), ROUTER)
    before = copy.deepcopy(made)
    with lang.speaking("es"):
        cards_es.road_card(made)
    assert made == before


def junction(monkeypatch, controls: list[str], by_model: bool) -> dict:
    when = datetime.date(2026, 11, 20)
    found = ([(-77.0, 38.9)], controls, when, "j1", by_model)
    monkeypatch.setattr(junction_facts, "_junction", lambda *_: found)
    monkeypatch.setattr(junction_facts, "_locate", lambda *_: None)
    monkeypatch.setattr(junction_facts, "_blocked", lambda *_: None)
    monkeypatch.setattr(junction_facts, "_names", lambda *_: {})
    monkeypatch.setattr(junction_facts, "_road_name", lambda row, _named: "Main Street")
    monkeypatch.setattr(junction_facts, "_all_way_at", lambda *_: by_model)
    ways = [{**row, "osm_way_id": i} for i, row in enumerate(rows())]
    monkeypatch.setattr(junction_facts, "_roads_at", lambda _nodes: ways)
    monkeypatch.setattr(junction_facts, "MOST_ROADS", len(ways))
    with lang.speaking("es"):
        card = junction_facts.junction_facts(-77.0, 38.9)
    return api.JunctionFactsOut(**card).model_dump()


@pytest.mark.parametrize("control", ["signal", "stop", "yield", "crosswalk only", "none"])
@pytest.mark.parametrize("by_model", [True, False])
def test_no_english_is_left_on_a_junction_card(monkeypatch, control, by_model):
    card = junction(monkeypatch, [control], by_model)
    # Said by the app itself, never shown: a key.
    card.pop("rated")
    assert card["lang"] == "es" and len(card["roads"]) > 20
    assert english_in(card) == [] and marked(card) == []


def test_a_junction_card_in_whole_sentences(monkeypatch):
    card = junction(monkeypatch, ["none"], False)
    assert card["control"]["value"] == "Ninguno en el mapa"
    assert card["evidence"]["words"].startswith(("Evidencia", "Alguna", "Poca"))
    assert card["assumed"].endswith(
        "Las esperas son estimaciones de los evaluadores. Calificada en noviembre de 2026;"
        " las calles están como las tiene el mapa ahora."
    )


def test_the_apps_spanish_literals_are_these():
    """roadInfo.ts and junctionFacts.ts read a few of these words back."""
    assert ES_PLAN["Not counted"] == "Sin conteo"
    assert ES_PLAN["Not known"] == "No se sabe"
    assert ES_PLAN["Allowed"] == "Permitidas"
    assert ES_PLAN["Source: {who}"].startswith("Fuente: ")
    assert ES_PLAN[" (rated LTS {level})"] == " (calificado LTS {level})"


def test_the_endpoints_take_the_language(monkeypatch):
    seen = []

    def road_answer(*_):
        seen.append(lang.language())
        return cards_es.road_card(segment_info.describe(road(), ROUTER))

    monkeypatch.setattr(segment_info, "segment_info", road_answer)
    monkeypatch.setattr(
        junction_facts,
        "junction_facts",
        lambda *_: seen.append(lang.language()) or {"found": False, "roads": []},
    )
    for asked, view in (
        (api.SegmentInfoIn, api.road_info),
        (api.JunctionFactsIn, api.junction_facts),
    ):
        for language in ("es", "xx", None):
            given = {"lang": language} if language else {}
            # The view inside its rate limits, which need the database.
            view(None, asked(lat=38.9, lon=-77.0, **given), HttpResponse())
    assert seen == ["es", "en", "en"] * 2


def test_a_detail_with_no_spanish_is_marked_english():
    fact = {"label": "Speed limit", "value": "Not posted", "source": None}
    with lang.speaking("es"):
        kept = cards_es._line({**fact, "detail": "Words nobody has put in Spanish."})
        said = cards_es._line({**fact, "detail": "Not posted"})
    assert (kept["detail"], kept["detail_lang"]) == ("Words nobody has put in Spanish.", "en")
    assert "detail_lang" not in said
