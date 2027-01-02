"""The campsites build step (scripts/build_campsites.py): which places count, the kind each is,
what stays unknown, and how three sources' records of one campsite become one."""

from __future__ import annotations

import importlib.util
import json
import sys
import zipfile
from dataclasses import replace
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


def osm(tags: dict[str, str], osm_id: str = "n1", north: float = 0, park=False) -> Camp | None:
    return mod.from_osm(osm_id, {"tourism": "camp_site", **tags}, AT[0], AT[1] + north * STEP, park)


def element(osm_id: str, north: float = 0, **tags):
    tags = {k.replace("__", ":"): v for k, v in tags.items()}
    return mod.water.Element(osm_id, {"tourism": "camp_site", **tags}, AT[0], AT[1] + north * STEP)


def square(half: float, kind: str = "x"):
    x, y = AT
    ring = ((x - half, y - half), (x + half, y - half), (x + half, y + half), (x - half, y + half))
    return mod.water.SecuredArea(kind, (*ring, ring[0]), ())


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
        # Not the public's.
        {"name": "Hidden Pond", "nudism": "obligatory"},
        {"name": "Avalon", "nudism": "customary"},
        {"name": "Camp Wo-Me-To", "operator": "Harford County 4-H"},
        {"name": "Mountain View Bible Camp", "fee": "yes"},
        {"name": "River Valley Ranch", "website": "https://x.example/summer-camps"},
        {"name": "Campground", "operator": "Lake Monticello Owners’ Association"},
        {"name": "Mahoning Sportman's Association"},
        {"name": "Camp West Mar", "leisure": "summer_camp"},
        # Reached by boat.
        {"name": "Hells Bay Chickee"},
        {"name": "Lopez River", "description": "Paddle-in only"},
        # A whole park or forest, mapped as one campsite.
        {"name": "Green Ridge State Forest", "boundary": "protected_area"},
        {"name": "Pine Hill", "leisure": "nature_reserve"},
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
        {"name": "Pine Hill", "nudism": "no"},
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
    "tags, fee",
    [
        ({"operator": "US Forest Service"}, "n"),
        ({"website": "https://x.example/"}, "n"),
        # Nobody to check it with, or a permit with its own fee.
        ({}, None),
        ({"operator": "National Park Service", "access": "permit"}, None),
    ],
)
def test_openstreetmaps_free_needs_a_source_and_no_permit(tags, fee) -> None:
    assert osm({"name": "Lopez River", "fee": "no", **tags}).fee == fee


def test_a_permit_from_another_source_takes_openstreetmaps_free_away() -> None:
    mapped = camp("X", fee="n", by="o")
    assert mod.laid_over(camp("X", permit=True, by="r"), mapped).fee is None
    assert mod.laid_over(camp("X", by="r"), mapped).fee == "n"


def test_water_at_a_backcountry_site_is_to_be_treated_unless_an_agency_says_so() -> None:
    mapped = osm({"name": "Annapolis Rock", "drinking_water": "yes", "backcountry": "yes"})
    assert mapped.water == "t"
    by = {"operator": "National Park Service"}
    assert osm({"name": "Pine Hill", "drinking_water": "yes", **by}).water == "p"
    assert osm({"name": "Pine Hill", "drinking_water": "yes"}).water is None, "nobody to ask"
    assert mod.laid_over(camp("Annapolis Rock", water="p", by="a"), mapped).water == "p"


def test_required_beats_takes_reservations_and_nothing_else() -> None:
    required = camp("X", reservation="y", by="o")
    assert mod.laid_over(camp("X", reservation="a", by="r"), required).reservation == "y"
    assert mod.laid_over(camp("X", reservation="n", by="a"), required).reservation == "n"


def test_groups_only_does_not_cover_ordinary_tent_sites() -> None:
    mapped = camp("Pine Hill", group=True, by="o")
    (plain,) = ridb()[0]
    (groups,) = ridb(sites=[("GROUP TENT ONLY AREA NONELECTRIC", "Overnight")])[0]
    assert mod.laid_over(plain, mapped).group is False
    assert mod.laid_over(groups, camp("Pine Hill")).group is True
    (point,) = mod.document([mod.laid_over(plain, mapped)])["points"]
    assert "g" not in point


@pytest.mark.parametrize(
    "hours, season",
    [
        ("Mar 30-Nov 30", "Mar 30-Nov 30"),
        ("Apr - Oct", "Apr-Oct"),
        ("Apr-Oct 24/7", "Apr-Oct"),
        ("Apr 1-Oct 31 open; Nov-Mar off", "Apr 1-Oct 31"),
        # An office's clock hours, or more than a season: never cut short, left out whole.
        ("Mo-Su 08:00-16:30", None),
        ("Apr-Oct Mo-Su 08:00-20:00", None),
        ("Apr-Oct; Dec-Jan", None),
        ("Apr-Oct; Nov-Mar Sa,Su", None),
        ("24/7", None),
        (None, None),
    ],
)
def test_only_a_season_is_kept_of_opening_hours(hours, season) -> None:
    assert mod.season_of(hours) == season


@pytest.mark.parametrize(
    "tags, park, stands",
    [
        ({"operator": "US Forest Service"}, False, True),
        ({"operator:type": "public"}, False, True),
        ({"website": "https://dnr.maryland.gov/x"}, False, True),
        ({"name": "Pine Hill"}, True, True),
        ({"name": "Pine Hill", "fee": "yes"}, False, True),
        ({"name": "Pine Hill", "tents": "yes"}, False, True),
        ({"name": "Pine Hill Campground", "website": "https://x.example/"}, False, True),
        ({"name": "Potomac Trail Shelter"}, False, True),
        # Nobody answers for it.
        ({"name": "Pine Hill"}, False, False),
        ({"name": "Pine Hill", "website": "https://x.example/"}, False, False),
        ({}, True, False),
        ({"fee": "yes"}, False, False),
        ({"name": "Camp Fraser"}, True, False),
        ({"name": "Pine Hill Youth Group Area"}, True, False),
    ],
)
def test_a_campsite_only_openstreetmap_has_needs_somebody_to_answer_for_it(
    tags, park, stands
) -> None:
    c = osm(tags, park=park)
    assert c.stated is stands
    assert len(mod.together([], [], [c])[0]) == stands
    booked = camp("Pine Hill", id="rg1", by="r")
    assert len(mod.together([], [booked], [c])[0]) == 1, "another source's campsite needs none"


def test_a_campsite_on_or_by_a_members_camp_is_its_own() -> None:
    near = element("n1", name="Glen N", fee="yes")
    scouts = element("n2", 5, name="Broad Creek", scout="yes")
    assert mod.osm_camps([near, scouts], mod.Grounds()) == []
    assert [c.id for c in mod.osm_camps([near], mod.Grounds())] == ["n1"]
    assert mod.osm_camps([near], mod.Grounds(private=(square(0.01),))) == []
    # A public campground beside one, or in public land, stays.
    public = element("n1", name="Pine Hill", operator="Maryland Park Service")
    assert [c.id for c in mod.osm_camps([public, scouts], mod.Grounds())] == ["n1"]
    both = mod.Grounds(private=(square(0.01),), public=(square(0.02),))
    assert [c.id for c in mod.osm_camps([near, scouts], both)] == ["n1"]


@pytest.mark.parametrize(
    "tags, kind",
    [
        ({"leisure": "summer_camp"}, "private"),
        ({"landuse": "religious"}, "private"),
        (
            {"leisure": "park", "name": "Broad Creek", "operator": "Boy Scouts of America"},
            "private",
        ),
        ({"boundary": "protected_area", "name": "Savage River State Forest"}, "public"),
        ({"leisure": "park", "operator": "Fairfax County Park Authority"}, "public"),
        ({"leisure": "park", "name": "Oak Park"}, None),
        ({"boundary": "protected_area", "name": "X State Forest", "access": "private"}, None),
        ({"tourism": "camp_site", "leisure": "park", "operator": "National Park Service"}, None),
    ],
)
def test_whose_ground_an_area_is(tags, kind) -> None:
    assert mod.grounds_kind(tags) == kind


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


@pytest.mark.parametrize(
    "a, b",
    [
        ("Mathews Arm Campground", "Matthews Arm"),
        ("Mitchell Landing", "Mitchell's Landing"),
        ("Boggs Campsite, Montour Trail", "Montour Trail - Boggs Trailhead Campsite"),
        ("W.P. Franklin N", "W.P. Franklin Lock and Dam Campground"),
    ],
)
def test_a_name_spelled_a_little_apart_is_one_campsite_nearby(a, b) -> None:
    assert mod.same_place(camp(a), camp(b, 4)) is not None
    assert mod.same_place(camp(a), camp(b, 20)) is None
    assert mod.same_place(camp(a), camp(b, 4, group=True)) is None


def test_a_record_that_links_the_booking_page_is_that_campground() -> None:
    booked = camp("Oak Ridge", id="rg7", reservation="a", by="r")
    page = {
        "website": "https://www.recreation.gov/camping/campgrounds/7",
        "reservation": "required",
    }
    mapped = osm({"name": "Chopawamsic", **page}, "w9", 40)
    (one,), _ = mod.together([], [booked], [mapped])
    assert (one.id, one.reservation) == ("w9", "y")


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
    pitches = [camp(n, i, id=f"n{i + 10}") for i, n in enumerate(("Site 2", "Site G1", "12B"))]
    lone = camp(None, 90, id="n99")
    camps, _ = mod.together([], [], [named, twice, *pitches, lone])
    assert sorted(c.id for c in camps) == ["n1", "n99"]
    assert next(c for c in camps if c.id == "n1").toilets == "y"


def test_a_single_pitch_is_no_campground_even_alone() -> None:
    names = ("Site G1", "Site 12", "Tent Pad 3", "#4", "Group Site")
    alone = [camp(n, 30 * i, id=f"n{i}") for i, n in enumerate(names)]
    assert mod.without_pitches(alone) == []


def test_a_campgrounds_loops_and_group_area_are_one_pin() -> None:
    loops = [
        camp("Newport News Park - Pine Loop", id="n1", fee="y"),
        camp("Newport News Park - Oak Loop", 2, id="n2"),
        camp("Youth Group Area", 3, id="n3", group=True),
    ]
    (one,) = mod.one_campground([replace(c, by="o") for c in loops])
    assert (one.id, one.name, one.fee) == ("n1", "Newport News Park", "y")
    far = camp("Bear Creek Group Camp", 90, id="n4", group=True)
    assert len(mod.one_campground([loops[0], far])) == 2


def test_electric_and_non_electric_loops_are_one_campground() -> None:
    # Tuckahoe State Park's two loops are 867 m apart (2026-12-26).
    electric = camp("Tuckahoe State Park Electric Loop", id="w1")
    plain = replace(
        camp("Tuckahoe State Park Non-Electric Loop", id="w2"), lat=electric.lat + 0.0078
    )
    (one,) = mod.one_campground([electric, plain])
    assert one.name == "Tuckahoe State Park"
    # Another campground of the same park, that far off, keeps its own pin.
    other = replace(plain, name="Red Oak Campground", website="https://example.org/park")
    assert len(mod.one_campground([replace(electric, website=other.website), other])) == 2
    # Two with no name share none (two by a West Virginia lake, 1 km apart).
    nameless = [replace(electric, name=None), replace(plain, name=None)]
    assert [c.name for c in mod.one_campground(nameless)] == [None, None]
    close = [
        replace(electric, name=None),
        replace(electric, name=None, id="w3", lat=electric.lat + 0.004),
    ]
    assert len(mod.one_campground(close)) == 2


def test_what_an_agency_rules_out_takes_openstreetmaps_pins_with_it() -> None:
    closed = camp("Rohrbach", id="rg5", by="r")
    pins = [camp("Rohrbach Campground", 1, id="w1"), camp(None, 0.2, id="w2")]
    assert mod.together([], [], pins, [closed])[0] == []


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


def ridb_kept(*args, **kwargs) -> list[Camp]:
    return ridb(*args, **kwargs)[0]


@pytest.mark.parametrize(
    "words, water",
    [
        ("There is no water at this campground.", "n"),
        ("No potable water is available on site.", "n"),
        ("The campground has vault toilets, picnic tables, but no electricity or water.", "n"),
        ("Drinking water is not available.", "n"),
        ("Visitors must bring your own water.", "n"),
        # Of a season, another place, hookups or a sport: not of the campground's water.
        ("There is no water from November to April.", "p"),
        ("Water is not available in winter.", "p"),
        ("There is no water at the Signal Knob trailhead.", "p"),
        ("There are no water or electric hookups.", "p"),
        ("No water skiing on the lake.", "p"),
        ("The group campground has no water.", "p"),
        ("Drinking water is available.", "p"),
    ],
)
def test_its_prose_saying_no_water_beats_a_listed_amenity(words, water) -> None:
    (c,) = ridb_kept({"FacilityDescription": words}, amenities=["DRINKING WATER"])
    assert c.water == water
    mapped = camp("Pine Hill", water="p", water_season="s", by="o")
    assert mod.laid_over(c, mapped).water == water, "and OpenStreetMap"


@pytest.mark.parametrize(
    "words",
    [
        "THIS IS NOT A PUBLIC CAMPGROUND.",
        "Tents are not permitted inside the shelters.",
        "Each dormitory sleeps 30.",
    ],
)
def test_what_its_own_words_rule_out_is_set_aside(words) -> None:
    camps, left_out = ridb({"FacilityDescription": words})
    assert camps == [] and [c.id for c in left_out] == ["rg42"]


def test_a_campground_with_a_permit_says_so() -> None:
    (c,) = ridb_kept({"FacilityName": "Pine Hill Permits"})
    assert (c.name, c.permit) == ("Pine Hill", True)


def test_a_bookable_campground() -> None:
    (c,) = ridb_kept(amenities=["DRINKING WATER", "FLUSH TOILETS", "SHOWERS"])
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
    assert ridb(facility, sites) == ([], [])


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
    (c,) = ridb_kept({"FacilityDescription": words})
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
    (c,) = ridb_kept({"Reservable": "false"}, links=["http://old.example/", "https://ok.example/"])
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
    assert mod.read_ridb(path) == ([], [], "2026-12-21")
    monkeypatch.setattr(mod, "MAX_ZIP_MEMBER", 5)
    with pytest.raises(ValueError, match="more than expected"):
        mod.read_ridb(path)


def test_a_cut_far_smaller_than_the_last_is_refused(tmp_path) -> None:
    out = tmp_path / "cut.json"
    camps = [camp(f"Camp {i}", id=f"rg{i}", by="r") for i in range(10)]
    mod.write_ridb(camps, [camp("Rohrbach", id="rg99", by="r")], "2026-12-21", out)
    kept, left_out = mod.load_ridb(out)
    assert (kept, [c.name for c in left_out]) == (camps, ["Rohrbach"])
    before = out.read_text()
    with pytest.raises(ValueError, match="7 campgrounds where the last cut had 10"):
        mod.write_ridb(camps[:7], [], "2027-04-01", out)
    assert out.read_text() == before
    mod.write_ridb(camps[:8], [], "2027-04-01", out)
    assert len(mod.load_ridb(out)[0]) == 8


# --- The Appalachian Trail, closed to bikes ---


@pytest.mark.parametrize(
    "tags, rides",
    [
        ({"highway": "residential"}, True),
        ({"highway": "service", "access": "private"}, False),
        ({"highway": "secondary", "bicycle": "no"}, False),
        ({"highway": "motorway"}, False),
        ({"highway": "path"}, False),
        ({"highway": "path", "bicycle": "designated"}, True),
        ({"highway": "track"}, False),
        ({"highway": "cycleway"}, True),
    ],
)
def test_which_ways_a_bike_may_reach_a_campsite_by(tags, rides) -> None:
    assert mod.open_to_bikes(tags) is rides


def test_a_shelter_only_the_appalachian_trail_reaches_is_left_out(tmp_path) -> None:
    osmium = pytest.importorskip("osmium")

    path = tmp_path / "x.osm.pbf"
    x, y = AT
    with osmium.SimpleWriter(str(path)) as w:
        new = osmium.osm.mutable
        ends = [(x, y - 0.02), (x, y + 0.05), (x + 0.003, y + 0.03), (x + 0.02, y + 0.03)]
        for i, at in enumerate(ends, 1):
            w.add_node(new.Node(id=i, location=at))
        # Nameless, as much of the trail is mapped: its route says what it is.
        w.add_way(new.Way(id=1, nodes=[1, 2], tags={"highway": "path", "bicycle": "no"}))
        w.add_way(new.Way(id=2, nodes=[3, 4], tags={"highway": "tertiary"}))
        route = {"type": "route", "route": "hiking", "name": "Appalachian Trail"}
        w.add_relation(new.Relation(id=1, members=[("w", 1, "")], tags=route))
    shelter = camp("Ridge Shelter", by="o")
    by_a_road = camp("Gap Camping Area", 30, by="o")
    by_a_road = replace(by_a_road, lon=x + 0.002)
    elsewhere = replace(shelter, lon=x + 0.012)
    trail, rideable = mod.read_ways(path, [shelter, by_a_road, elsewhere])
    assert (len(trail), len(rideable)) == (1, 1)
    assert mod.by_the_trail_only(shelter, trail, rideable)
    assert not mod.by_the_trail_only(by_a_road, trail, rideable), "a road reaches it"
    assert not mod.by_the_trail_only(elsewhere, trail, rideable), "not on the trail"
    assert not mod.by_the_trail_only(replace(shelter, by="ro"), trail, rideable), "an agency's"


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


def test_the_hand_list_says_why_a_place_is_left_out_and_where_a_link_went(tmp_path) -> None:
    islands = mod.load_leave_out(mod.AGENCY)
    lopez, trail = (Camp(id="n1", lon=x, lat=y) for x, y in ((-81.29, 25.79), (-81.03, 25.76)))
    assert any(p.holds(lopez) for p in islands), "Everglades' backcountry, reached by boat"
    assert not any(p.holds(trail) for p in islands)
    assert mod.load_links(mod.AGENCY)
    doc = json.loads(mod.AGENCY.read_text())
    doc["leave_out"][0].pop("why")
    doc["links"]["https://x.example/"] = "http://y.example/"
    path = tmp_path / "a.json"
    path.write_text(json.dumps(doc))
    with pytest.raises(ValueError, match="reason"):
        mod.load_leave_out(path)
    with pytest.raises(ValueError, match="https"):
        mod.load_links(path)


def _near(points, lon, lat, by=0.012):
    return [p for p in points if abs(p["x"] - lon) < by and abs(p["y"] - lat) < by]


def test_the_committed_file_keeps_to_the_rules() -> None:
    points = json.loads(mod.OUT.read_text())["points"]
    named = {p["n"]: p for p in points if "n" in p}
    assert not [p["n"] for p in points if p.get("pm") and p.get("fee") == "n"]
    for dry in ("Camp Roosevelt", "Jess Judy", "Poplar Grove", "Burns Lake"):
        assert [p["w"] for n, p in named.items() if n.startswith(dry)] == ["n"], dry
    for booked in ("Greenbelt", "Owens Creek"):
        (p,) = [p for n, p in named.items() if n.startswith(booked)]
        assert (p["k"], p.get("g")) == ("r", None), booked
    gone = ("Rohrbach", "Camp Round Meadow", "Patriots Path", "Adirondack", "Lopez River")
    assert not [n for n in named if n.startswith(gone)]
    # On foot by the Appalachian Trail; the one a road reaches stays. Boggs is one campsite.
    on_foot = ("Annapolis Rock", "Ed Garvey", "Rocky Run", "Crampton Gap", "Pogo", "Raven Rock")
    assert not [n for n in named if n.startswith(on_foot)]
    assert any(n.startswith("Dahlgren") for n in named)
    assert len([p for p in points if "Boggs" in p.get("n", "")]) == 1
    for lon, lat in ((-76.19, 39.69), (-77.86, 37.67), (-80.01, 41.05)):
        assert _near(points, lon, lat) == []
    assert not [n for n in named if mod.A_PITCH.match(n)]
    # A loop joins its campground; these two are all OSM names at theirs (PA and upstate New York).
    assert {n for n in named if n.endswith(" Loop")} == {"Big Loop", "Dragonfly Loop"}
    # The forest is a pin at its headquarters, with its permit.
    green_ridge = [p for n, p in named.items() if n.startswith("Green Ridge")]
    (forest,) = [p for p in green_ridge if p["x"] < -78]  # Michaux in Pennsylvania has one too
    assert forest["pm"] == 1 and _near([forest], -78.4431, 39.66508, 0.001)


def test_the_committed_file_is_whole() -> None:
    points = json.loads(mod.OUT.read_text())["points"]
    assert len({p["id"] for p in points}) == len(points)
    assert {p["k"] for p in points} <= set(mod.KINDS)
    assert all(p.get("web", "https://").startswith("https://") for p in points)
    canal = [p for p in points if p.get("hb") and p["web"].endswith("primitive-campsites.htm")]
    assert len(canal) == 31, "every hiker-biker campsite of the C&O Canal is placed"
