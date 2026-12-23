"""The campsites build step (scripts/build_campsites.py): which places count, the kind each is,
what stays unknown, and how three sources' records of one campsite become one."""

from __future__ import annotations

import importlib.util
import json
import sys
import zipfile
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location(
    "build_campsites", REPO / "scripts" / "build_campsites.py"
)
mod = importlib.util.module_from_spec(spec)
sys.modules["build_campsites"] = mod
spec.loader.exec_module(mod)
Camp = mod.Camp

AT = (-77.5, 39.2)
# About 0.001 degree of latitude is 111 m.
STEP = 0.001


def osm(tags: dict[str, str], osm_id: str = "n1", north: float = 0) -> Camp | None:
    return mod.from_osm(osm_id, {"tourism": "camp_site", **tags}, AT[0], AT[1] + north * STEP)


def camp(name: str | None, north: float = 0, **facts) -> Camp:
    return Camp(id=facts.pop("id", "n1"), name=name, lon=AT[0], lat=AT[1] + north * STEP, **facts)


@pytest.mark.parametrize(
    "facts, kind",
    [
        ({"hiker_biker": True, "fee": "n", "reservation": "n"}, "h"),
        ({"hiker_biker": True}, "h"),
        ({"hiker_biker": True, "reservation": "y"}, "r"),
        ({"fee": "n"}, "f"),
        ({"fee": "n", "reservation": "a"}, "f"),
        ({"fee": "n", "reservation": "y"}, "r"),
        ({"fee": "y", "reservation": "n"}, "p"),
        ({"reservation": "y"}, "r"),
        # Not enough said for any of them: never guessed.
        ({}, "u"),
        ({"fee": "y"}, "u"),
        ({"fee": "y", "reservation": "a"}, "u"),
        ({"reservation": "n"}, "u"),
        ({"reservation": "a"}, "u"),
    ],
)
def test_the_kind_says_only_what_the_facts_do(facts, kind) -> None:
    assert mod.kind_of(camp("X", **facts)) == kind


@pytest.mark.parametrize(
    "tags",
    [
        {"access": "private"},
        {"access": "no"},
        {"access": "members"},
        {"reservation": "members_only"},
        {"tents": "no"},
        {"camp_site": "camp_pitch"},
        {"tourism": "camp_pitch"},
        {"tourism": "caravan_site"},
        {"name": "Sunny RV Park"},
        {"name": "Camp Rock", "operator": "Boy Scouts of America"},
        {"name": "Staff Camping"},
        {"informal": "yes"},
        {"opening_hours": "closed"},
    ],
)
def test_a_place_a_rider_cannot_pitch_at_is_left_out(tags) -> None:
    assert osm(tags) is None


@pytest.mark.parametrize(
    "tags",
    [
        {},
        {"access": "yes"},
        {"access": "customers"},
        {"tourism": "caravan_site", "tents": "yes"},
        {"name": "Sunny RV Park", "tents": "yes"},
    ],
)
def test_a_place_a_rider_can_pitch_at_is_kept(tags) -> None:
    assert osm(tags) is not None


def test_openstreetmaps_facts_and_what_it_leaves_unsaid() -> None:
    bare = osm({"name": "Pine Hill"})
    unsaid = (bare.fee, bare.reservation, bare.water, bare.toilets, bare.showers, bare.website)
    assert unsaid == (None,) * 6
    full = osm(
        {
            "name": "Pine Hill",
            "fee": "yes",
            "reservation": "required",
            "drinking_water": "untreated",
            "toilets": "yes",
            "shower": "no",
            "access": "permit",
        }
    )
    assert (full.fee, full.reservation, full.water) == ("y", "y", "t")
    assert (full.toilets, full.showers, full.permit) == ("y", "n", True)
    # A value that is not a plain yes or no is no answer.
    assert osm({"fee": "sometimes", "toilets": "maybe"}).fee is None
    assert osm({"reservation": "recommended"}).reservation == "a"
    assert osm({"name": "w"}).name is None


@pytest.mark.parametrize(
    "a, b",
    [
        ("Fifteen Mile Creek Campsite", "Fifteenmile Creek Campground"),
        ("Horseshoe Bend", "Horseshoe Bend Hiker-Biker Campsite (HBO)"),
        ("Devil's Alley", "Devils Alley Campsite"),
    ],
)
def test_one_campsite_goes_by_several_names(a, b) -> None:
    assert mod.name_key(a) == mod.name_key(b)


def test_two_records_are_one_campsite_by_name_and_distance() -> None:
    assert mod.same_place(camp("Turtle Run"), camp("Turtle Run Campsite", 10)) is not None
    assert mod.same_place(camp("Turtle Run"), camp("Turtle Run", 40)) is None
    assert mod.same_place(camp("Turtle Run"), camp("Marble Quarry", 2)) is None
    assert mod.same_place(camp("Turtle Run"), camp(None, 2)) is not None
    assert mod.same_place(camp("Turtle Run"), camp(None, 4)) is None


def test_the_managing_agency_wins_and_openstreetmap_places_it() -> None:
    page = camp("Turtle Run", id="choh-34.4", fee="n", water="t", water_season="c", by="a")
    booked = camp("TURTLE RUN", 1, id="rg7", fee="y", toilets="y", approx=True, by="r")
    mapped = camp(
        "Turtle Run Campsite", 2, id="w9", fee="y", water="p", water_season="s", showers="n", by="o"
    )
    (one,), unplaced = mod.together([(page, "7")], [booked], [mapped])
    assert unplaced == []
    assert (one.fee, one.water, one.water_season) == ("n", "t", "c")
    assert (one.toilets, one.showers) == ("y", "n"), "what the page leaves out is filled in"
    assert (one.id, one.lat, one.approx) == ("w9", mapped.lat, None)
    assert (one.name, one.by) == ("Turtle Run", "aro")


def test_a_water_season_is_never_put_on_another_sources_water() -> None:
    one = mod.laid_over(camp("X", water="p", by="a"), camp("X", water="t", water_season="s"))
    assert (one.water, one.water_season) == ("p", None)


def test_a_listed_site_no_source_places_is_left_off_and_named() -> None:
    page = Camp(id="gap-1", name="High Bridge Biking Campsites", by="a")
    camps, unplaced = mod.together([(page, None)], [], [camp("Elsewhere")])
    assert [c.name for c in camps] == ["Elsewhere"]
    assert unplaced == ["High Bridge Biking Campsites"]


def test_pitches_inside_a_campsite_and_one_mapped_twice_are_one() -> None:
    named = camp("Pine Hill Campground", fee="y")
    twice = camp("Pine Hill", 1, id="w2", toilets="y")
    pitches = [camp(f"Site {i}", i, id=f"n{i + 10}") for i in range(3)]
    lone = camp(None, 90, id="n99")
    camps, _ = mod.together([], [], [named, twice, *pitches, lone])
    assert sorted(c.id for c in camps) == ["n1", "n99"]
    assert next(c for c in camps if c.id == "n1").toilets == "y"


# --- Recreation.gov ---


def ridb(facility=None, sites=(("STANDARD NONELECTRIC", "Overnight"),), amenities=(), links=()):
    row = {
        "FacilityID": "42",
        "FacilityName": "PINE HILL CAMPGROUND",
        "FacilityTypeDescription": "Campground",
        "Enabled": "true",
        "Reservable": "true",
        "FacilityLongitude": "-77.51234",
        "FacilityLatitude": "39.23456",
        "FacilityDescription": "",
        "FacilityUseFeeDescription": "",
        "FacilityReservationURL": "",
        **(facility or {}),
    }
    tables = {
        "Facilities": [row],
        "Campsites": [
            {"CampsiteID": str(i), "FacilityID": "42", "CampsiteType": t, "TypeOfUse": use}
            for i, (t, use) in enumerate(sites)
        ],
        "CampsiteAttributes": [
            {"EntityID": "0", "AttributeName": n, "AttributeValue": n.title()} for n in amenities
        ],
        "Links": [{"EntityID": "42", "LinkType": "Official Web Site", "URL": url} for url in links],
    }
    return mod.ridb_camps(tables, [(-78, 39, -77, 40)])


def test_a_bookable_campground() -> None:
    (c,) = ridb(amenities=["DRINKING WATER", "FLUSH TOILETS", "SHOWERS"])
    assert (c.id, c.name, c.reservation) == ("rg42", "Pine Hill Campground", "a")
    assert (c.water, c.toilets, c.showers) == ("p", "y", "y")
    assert c.fee is None, "Recreation.gov did not say, so neither do we"
    assert c.website == "https://www.recreation.gov/camping/campgrounds/42"
    assert mod.kind_of(c) == "u"


@pytest.mark.parametrize(
    "facility, sites",
    [
        ({"FacilityName": "Pine Hill Pavilion"}, [("PICNIC", "Day")]),
        ({"FacilityName": "Pine Hill Picnic Shelter"}, []),
        ({}, [("STANDARD NONELECTRIC", "Day")]),
        ({}, [("CABIN ELECTRIC", "Overnight")]),
        ({}, [("RV ELECTRIC", "Overnight")]),
        ({}, [("BOAT IN", "Overnight")]),
        ({}, [("MANAGEMENT", "Overnight")]),
        ({"FacilityTypeDescription": "Facility"}, [("STANDARD NONELECTRIC", "Overnight")]),
        ({"Enabled": "false"}, [("STANDARD NONELECTRIC", "Overnight")]),
        ({"FacilityLongitude": "-70"}, [("STANDARD NONELECTRIC", "Overnight")]),
        ({"FacilityLongitude": ""}, [("STANDARD NONELECTRIC", "Overnight")]),
    ],
)
def test_what_is_no_campground_for_a_tent_is_left_out(facility, sites) -> None:
    assert ridb(facility, sites) == []


@pytest.mark.parametrize(
    "words, fee, reservation",
    [
        ("Sites are $20 per night.", "y", "a"),
        ("Camping is available on a first-come, first-served basis only. $10/night", "y", "n"),
        ("Reservations are required.", None, "y"),
        ("There is no fee to camp here.", "n", "a"),
        ("<p>Some sites are first-come, first-served.</p>", None, "a"),
    ],
)
def test_only_plain_statements_are_read_from_its_prose(words, fee, reservation) -> None:
    (c,) = ridb({"FacilityDescription": words})
    assert (c.fee, c.reservation) == (fee, reservation)


@pytest.mark.parametrize(
    "url, kept",
    [
        ("https://www.fs.usda.gov/x", True),
        ("http://www.fs.usda.gov/x", False),
        ("javascript:alert(1)", False),
        ("https://a@evil.example/", False),
        ('https://x.example/"><script>', False),
        ("https://x.example/" + "a" * 5000, False),
        ("", False),
        (None, False),
    ],
)
def test_only_plain_https_links_are_kept(url, kept) -> None:
    assert (mod.https_only(url) is not None) is kept


def test_a_campground_not_booked_there_links_its_own_page_and_not_a_missing_one() -> None:
    (c,) = ridb({"Reservable": "false"}, links=["http://old.example/", "https://ok.example/"])
    assert (c.website, c.reservation) == ("https://ok.example/", None)


def test_its_names_are_plain_text() -> None:
    assert mod.tidy_name("<b>SENECA</b> SHADOWS (WV)") == "Seneca Shadows"


def test_the_export_is_read_from_its_zip_an_oversized_one_not(tmp_path, monkeypatch) -> None:
    path = tmp_path / "r.zip"
    heads = {
        "Facilities": "FacilityID,FacilityTypeDescription,Enabled",
        "Campsites": "CampsiteID,FacilityID,CampsiteType,TypeOfUse",
        "CampsiteAttributes": "EntityID,AttributeName,AttributeValue",
        "Links": "EntityID,LinkType,URL",
    }
    with zipfile.ZipFile(path, "w") as z:
        for table, head in heads.items():
            z.writestr(zipfile.ZipInfo(f"{table}_API_v1.csv", (2026, 12, 21, 0, 0, 0)), head)
    assert mod.read_ridb(path) == ([], "2026-12-21")
    monkeypatch.setattr(mod, "MAX_ZIP_MEMBER", 5)
    with pytest.raises(ValueError, match="more than expected"):
        mod.read_ridb(path)


# --- Saved Overpass answers, the files ---


def test_a_timed_out_overpass_answer_stops_the_build(tmp_path) -> None:
    good = tmp_path / "good.json"
    good.write_text(
        json.dumps(
            {
                "elements": [
                    {"type": "node", "id": 5, "lon": 1, "lat": 2, "tags": {"tourism": "camp_site"}},
                    {"type": "way", "id": 6, "center": {"lon": 1, "lat": 2}, "tags": {"a": "b"}},
                    {"type": "node", "id": 7, "lon": 1, "lat": 2},
                ]
            }
        )
    )
    assert [e.osm for e in mod.from_overpass([good, good])] == ["n5", "w6"]
    cut = tmp_path / "cut.json"
    cut.write_text(json.dumps({"elements": [], "remark": "runtime error: Query timed out"}))
    with pytest.raises(ValueError, match="not whole"):
        mod.from_overpass([good, cut])


def test_the_written_file_leaves_unknown_facts_out(tmp_path) -> None:
    out = tmp_path / "campsites.json"
    mod.write_document(mod.document([camp("Pine Hill", by="o")]), out)
    doc = json.loads(out.read_text())
    assert doc["points"] == [
        {"id": "n1", "x": AT[0], "y": AT[1], "k": "u", "n": "Pine Hill", "by": "o"}
    ]
    assert "Recreation.gov" in doc["also"]


def test_the_agency_list_has_the_canals_31_hiker_biker_sites() -> None:
    listed = [c for c, _ in mod.load_agency(mod.AGENCY)]
    canal = [c for c in listed if c.id.startswith("choh-") and c.hiker_biker]
    assert len(canal) == 31
    assert all((c.fee, c.reservation, c.nights) == ("n", "n", 1) for c in canal)
    assert all(c.water_season == "c" for c in canal)
    assert [c.name for c in canal if c.water == "p"] == ["Swains Lock"]


def test_a_hand_list_with_an_answer_it_does_not_use_is_refused(tmp_path) -> None:
    doc = json.loads(mod.AGENCY.read_text())
    doc["sites"][0]["fee"] = "maybe"
    path = tmp_path / "a.json"
    path.write_text(json.dumps(doc))
    with pytest.raises(ValueError, match="maybe"):
        mod.load_agency(path)


def test_the_committed_file_is_whole() -> None:
    points = json.loads(mod.OUT.read_text())["points"]
    assert len({p["id"] for p in points}) == len(points)
    assert {p["k"] for p in points} <= set(mod.KINDS)
    assert all(p.get("web", "https://").startswith(("https://", "http://")) for p in points)
    canal = [p for p in points if p.get("hb") and p["web"].endswith("primitive-campsites.htm")]
    assert len(canal) == 31, "every hiker-biker campsite of the C&O Canal is placed"
