"""Bans on bikes by day, hour and direction (core.transit_bans, systems.json `bike.bans`), and the
trip that parks the bike where one stands in the way (core.transit `_parked`).

The agencies' own rules are read from systems.json. Each is judged on a line of
a few stations whose times are arithmetic.
The plans run on test_transit.py's fixture.
"""

from __future__ import annotations

import importlib.util
import json
import sys
from dataclasses import replace
from datetime import date, datetime
from pathlib import Path

import pytest
from test_transit import (
    CAPITOL_HILL,
    DOWNTOWN,
    LINCOLN_PARK,
    NO_DOCKS,
    NOMA,
    SHARE,
    Straight,
    at,
    plan_bike,
    post_transit,
    schedule_from,
    transit_legs,
)
from test_transit import FIXTURES as API_FIXTURES
from test_transit import installed as installed

from core import gbfs, transit, transit_bans

router, segments = API_FIXTURES
REPO = Path(__file__).resolve().parents[1]
_SYSTEMS = json.loads((REPO / "src/core/transitdata/systems.json").read_text())["systems"]
RULES = {s["id"]: s["bike"] for s in _SYSTEMS if "bans" in s["bike"]}
AGENCIES = list(RULES)
# A Wednesday, a Saturday and a Sunday with nothing special about them.
WEDNESDAY, SATURDAY, SUNDAY = date(2027, 1, 13), date(2027, 1, 16), date(2027, 1, 17)


def bans_of(agency: str) -> tuple[transit_bans.Ban, ...]:
    return transit_bans.parse(RULES[agency]["bans"])


def barred(agency, day, stops: dict[str, str], board: str, off: str, route: str = "Any Line"):
    """Whether `agency` keeps a bike off the train of `day` that calls at `stops` (name: "7:43"),
    boarded at `board` and left at `off`."""
    names = [name.lower() for name in stops]
    minutes = [int(v.split(":")[0]) * 60 + int(v.split(":")[1]) for v in stops.values()]
    places = names.index(board.lower()), names.index(off.lower())
    return any(ban.bars(day, route, names, minutes.__getitem__, *places) for ban in bans_of(agency))


# --- The dates ------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("words", "year", "day"),
    [
        ("07-04", 2027, date(2027, 7, 4)),
        ("2027-10-01", 2027, date(2027, 10, 1)),
        ("2027-10-01", 2028, None),
        ("02-29", 2027, None),
        ("mlk-day", 2027, date(2027, 1, 18)),
        ("presidents-day", 2027, date(2027, 2, 15)),
        ("mothers-day", 2027, date(2027, 5, 9)),
        ("memorial-day", 2027, date(2027, 5, 31)),
        ("memorial-day", 2028, date(2028, 5, 29)),
        ("labor-day", 2027, date(2027, 9, 6)),
        ("columbus-day", 2027, date(2027, 10, 11)),
        ("thanksgiving", 2027, date(2027, 11, 25)),
        ("thanksgiving-1", 2027, date(2027, 11, 24)),
        ("thanksgiving+3", 2027, date(2027, 11, 28)),
        ("friday before memorial-day", 2027, date(2027, 5, 28)),
        ("friday before labor-day", 2027, date(2027, 9, 3)),
        # July 4 is a Sunday in 2027 and a Tuesday in 2028.
        ("friday before 07-04", 2027, date(2027, 7, 2)),
        ("friday before 07-04", 2028, date(2028, 6, 30)),
    ],
)
def test_a_date_that_moves_is_found_in_its_year(words, year, day) -> None:
    assert transit_bans.date_in(words, year) == day


@pytest.mark.parametrize(
    "row",
    [
        {"dates": ["easter"]},
        {"except": ["13-40"]},
        {"days": ["weekdays"]},
        {"from": "6 am"},
        {"from": "09:30", "to": "06:00"},
        {"arriving": ["A"], "leaving": ["A"]},
        {"trains": ["2736"]},
    ],
)
def test_a_ban_that_cannot_be_read_is_refused_never_dropped(row) -> None:
    with pytest.raises(ValueError):
        transit_bans.parse([row])


# --- The agencies' own rules ----------------------------------------------------------------


@pytest.mark.parametrize("agency", AGENCIES)
def test_each_agencys_rule_is_read_with_its_page_and_a_short_sentence(agency) -> None:
    rule = RULES[agency]
    assert bans_of(agency)
    assert rule["source"].startswith("https://")
    assert 0 < len(rule["rule"].split()) <= 13
    # A dated entry names its source: nobody can work it out from the year.
    for ban in rule["bans"]:
        if any(len(words) == 10 and words[4] == "-" for words in ban.get("dates", ())):
            assert ban["source"].startswith("https://") and ban["why"]


CITY = ("Gray 30th St Station", "Suburban Station", "Jefferson Station")


def test_septa_judges_the_hour_in_center_city_and_not_where_the_rider_boards() -> None:
    def run(paoli, thirtieth, suburban, jefferson, temple):
        times = (paoli, thirtieth, suburban, jefferson, temple)
        return dict(zip(("Paoli", *CITY, "Temple University"), times, strict=True))

    def out(*times):
        return dict(zip(("Temple University", *CITY[::-1], "Paoli"), times, strict=True))

    in_at = lambda day, *times: barred("septa-regional-rail", day, run(*times), "Paoli", CITY[1])  # noqa: E731
    # Leaves Paoli before 6 and reaches Center City after: barred. The other way at the end.
    assert in_at(WEDNESDAY, "5:25", "6:05", "6:10", "6:15", "6:20")
    assert not in_at(WEDNESDAY, "5:10", "5:50", "5:55", "6:00", "6:05")
    assert in_at(WEDNESDAY, "8:45", "9:25", "9:30", "9:35", "9:40")
    assert not in_at(WEDNESDAY, "8:55", "9:35", "9:40", "9:45", "9:50")
    # The ride out of the city on the same morning, on a train that has run through it too.
    morning = {**run("7:00", "7:40", "7:45", "7:50", "7:55"), "Wayne Junction": "8:05"}
    assert not barred(
        "septa-regional-rail", WEDNESDAY, morning, "Temple University", "Wayne Junction"
    )
    # In the evening the other way round: out is barred, in is not, and a rider who stays on
    # through the city is on a train leaving it.
    evening = run("15:50", "16:30", "16:35", "16:40", "16:45")
    assert not barred("septa-regional-rail", WEDNESDAY, evening, "Paoli", CITY[2])
    assert not barred("septa-regional-rail", WEDNESDAY, evening, "Paoli", "Temple University")
    beyond = {**evening, "Wayne Junction": "16:55"}
    assert barred("septa-regional-rail", WEDNESDAY, beyond, "Paoli", "Wayne Junction")
    # It left the city at 6:25; the rider boards past it at 6:40, and is on that train.
    late = {**out("18:10", "18:15", "18:20", "18:25", "19:05"), "Exton": "19:15"}
    assert barred("septa-regional-rail", WEDNESDAY, late, "Paoli", "Exton")
    # Weekends and the six holidays: any time. New Year's Day 2027 is a Friday.
    for day in (SATURDAY, SUNDAY, date(2027, 1, 1), date(2027, 5, 31), date(2027, 11, 25)):
        assert not in_at(day, "7:00", "7:40", "7:45", "7:50", "7:55"), day
    # Columbus Day is no holiday of SEPTA's.
    assert in_at(date(2027, 10, 11), "7:00", "7:40", "7:45", "7:50", "7:55")


def test_the_l_and_path_bar_both_ways_for_any_part_of_the_ride() -> None:
    for agency, day, times, said in (
        ("septa-metro-l", WEDNESDAY, ("8:50", "9:05"), True),
        ("septa-metro-l", WEDNESDAY, ("9:00", "9:15"), False),
        ("septa-metro-l", WEDNESDAY, ("14:50", "15:10"), True),
        ("septa-metro-l", date(2027, 5, 31), ("8:00", "8:15"), False),
        ("path", WEDNESDAY, ("6:20", "6:45"), True),
        ("path", WEDNESDAY, ("6:00", "6:25"), False),
        ("path", WEDNESDAY, ("18:30", "18:55"), False),
        ("path", SATURDAY, ("8:00", "8:25"), False),
        # PATH's page gives no holiday exception.
        ("path", date(2027, 5, 31), ("8:00", "8:25"), True),
        ("mbta-subway", WEDNESDAY, ("9:45", "10:05"), True),
        ("mbta-subway", WEDNESDAY, ("10:00", "10:20"), False),
    ):
        there = dict(zip("AB", times, strict=True))
        back = dict(zip("BA", times, strict=True))
        line = "Red Line"  # the MBTA's rule is by line; the others' are not
        assert barred(agency, day, there, "A", "B", line) is said, (agency, day, times)
        assert barred(agency, day, back, "B", "A", line) is said, (agency, day, times)


@pytest.mark.parametrize(
    ("agency", "center", "inbound", "outbound"),
    [
        ("lirr", "Penn Station", ("6:00", "9:59"), ("15:00", "19:59")),
        ("metro-north", "Grand Central", ("6:00", "9:59"), ("16:00", "19:59")),
        ("staten-island-railway", "St George", ("6:00", "8:59"), ("16:00", "18:59")),
        ("mbta-subway", "Government Center", ("7:00", "8:59"), ("16:00", "17:59")),
        ("njt-rail", "NEW YORK PENN STATION", ("6:00", "9:59"), ("16:00", "18:59")),
    ],
)
def test_the_lines_into_a_center_are_barred_in_by_morning_and_out_by_evening(
    agency, center, inbound, outbound
) -> None:
    line = "Blue Line"  # the MBTA's rule is by line; the others' are not

    def into(time):
        return barred(agency, WEDNESDAY, {"Far": "5:00", center: time}, "Far", center, line)

    def out_of(time):
        return barred(agency, WEDNESDAY, {center: time, "Far": "23:00"}, center, "Far", line)

    def after(time):
        return f"{int(time[:-3]) + 1}:00"

    assert all(into(time) for time in inbound) and all(out_of(time) for time in outbound)
    assert not into("5:59") and not into(after(inbound[1])) and not out_of(after(outbound[1]))
    assert not any(out_of(time) for time in inbound) and not any(into(time) for time in outbound)
    assert not barred(agency, SUNDAY, {"Far": "7:00", center: "8:00"}, "Far", center, line)


def test_njts_newark_riders_are_barred_to_new_york_as_everyone_further_out_is() -> None:
    newark, york = "NEWARK PENN STATION", "NEW YORK PENN STATION"
    into = {"Trenton": "7:00", newark: "7:45", york: "8:05"}
    assert barred("njt-rail", WEDNESDAY, into, "Trenton", newark)
    assert barred("njt-rail", WEDNESDAY, into, newark, york)
    # Out in the morning, and in during the evening: through Newark, but not into or out of it.
    out = {york: "7:45", newark: "8:05", "Trenton": "8:50"}
    assert not barred("njt-rail", WEDNESDAY, out, york, "Trenton")
    evening = {"Trenton": "16:30", newark: "17:15", york: "17:35"}
    assert not barred("njt-rail", WEDNESDAY, evening, "Trenton", york)
    assert barred("njt-rail", WEDNESDAY, {york: "17:00", newark: "17:20"}, york, newark)
    # Weekends: three lines, New York alone.
    late = {"Trenton": "9:20", newark: "10:05", york: "10:25"}
    assert barred("njt-rail", SATURDAY, late, "Trenton", york, "Northeast Corridor")
    assert not barred("njt-rail", SATURDAY, late, "Trenton", york, "Raritan Valley Line")


@pytest.mark.parametrize(
    ("agency", "day", "noon"),
    [
        ("lirr", date(2027, 5, 28), True),  # the Friday before Memorial Day
        ("lirr", date(2027, 9, 3), True),  # and before Labor Day
        ("lirr", date(2027, 11, 24), True),  # Thanksgiving Eve
        ("lirr", date(2027, 5, 9), True),  # Mother's Day
        ("lirr", date(2027, 10, 1), True),  # Rosh Hashanah Eve
        ("lirr", date(2027, 10, 10), True),  # Yom Kippur Eve
        ("lirr", date(2027, 10, 11), True),  # Columbus Day
        ("lirr", date(2027, 11, 28), False),  # the Sunday after Thanksgiving
        ("metro-north", date(2027, 5, 9), True),
        ("metro-north", date(2027, 5, 31), False),  # Memorial Day itself
        ("metro-north", date(2027, 11, 25), True),
        ("metro-north", date(2027, 11, 26), False),  # part of the day after: not at noon
        ("njt-rail", date(2027, 5, 31), True),
        ("njt-rail", date(2027, 11, 28), True),
        ("njt-rail", date(2027, 10, 10), True),
        ("njt-rail", date(2027, 5, 9), False),
        ("septa-regional-rail", date(2027, 5, 31), False),
    ],
)
def test_a_holiday_bars_all_day_only_where_the_agency_says(agency, day, noon) -> None:
    assert barred(agency, day, {"Far": "12:10", "Farther": "12:30"}, "Far", "Farther") is noon


def test_lirrs_trains_from_jamaica_and_its_summer_montauk_trains() -> None:
    def out(day, center, time, route):
        return barred("lirr", day, {center: time, "Far": "23:00"}, center, "Far", route)

    def into(day, center, time):
        train = {"Far": "5:00", center: time}
        return barred("lirr", day, train, "Far", center, "Montauk Branch")

    # A few diesels start and end at Jamaica, which is in New York City too.
    assert out(WEDNESDAY, "Jamaica", "18:31", "Montauk Branch")
    assert into(WEDNESDAY, "Jamaica", "8:00") and not into(WEDNESDAY, "Jamaica", "18:31")
    summer, spring = (date(2027, 7, 9), date(2027, 7, 11)), (date(2027, 5, 21), date(2027, 5, 23))
    for center in ("Penn Station", "Jamaica"):
        assert out(summer[0], center, "10:30", "Montauk Branch")
        assert not out(summer[0], center, "10:30", "Babylon Branch")
        assert not out(spring[0], center, "10:30", "Montauk Branch")
        assert into(summer[1], center, "16:30") and not into(spring[1], center, "16:30")
    # The last Sunday of it, in a summer of 14 weeks and in one of 15.
    assert into(date(2027, 9, 5), "Jamaica", "17:00") and into(date(2026, 9, 6), "Jamaica", "17:00")
    # A holiday that runs the weekend's trains takes the weekend's rule.
    assert not out(date(2027, 2, 15), "Penn Station", "17:00", "Babylon Branch")


def test_mid_line_riders_are_barred_too_on_the_railway_and_the_blue_line() -> None:
    island = {"Tottenville": "7:00", "New Dorp": "7:25", "St George": "7:42"}
    assert barred("staten-island-railway", WEDNESDAY, island, "Tottenville", "New Dorp")
    blue = {"Wonderland": "7:30", "Airport": "7:42", "Bowdoin": "7:53"}
    assert barred("mbta-subway", WEDNESDAY, blue, "Wonderland", "Airport", "Blue Line")
    back = dict(zip(("Bowdoin", "Airport", "Wonderland"), blue.values(), strict=True))
    assert not barred("mbta-subway", WEDNESDAY, back, "Airport", "Wonderland", "Blue Line")


def test_metro_norths_part_days_are_by_the_hour_and_the_way() -> None:
    center = "Grand Central"

    def out(day, time):
        return barred("metro-north", day, {center: time, "Far": "23:00"}, center, "Far")

    before_labor_day, after_thanksgiving = date(2027, 9, 3), date(2027, 11, 26)
    assert not out(before_labor_day, "11:55") and out(before_labor_day, "12:00")
    assert out(before_labor_day, "20:25") and not out(before_labor_day, "20:30")
    # "Arriving or departing Grand Central": a branch's own shuttle still takes bikes.
    for barred_then, time in ((True, "5:40"), (False, "12:05"), (True, "15:00")):
        train = {"Far": "5:00", center: time}
        assert barred("metro-north", after_thanksgiving, train, "Far", center) is barred_then
        assert out(after_thanksgiving, time) is barred_then
    assert not barred("metro-north", after_thanksgiving, {"A": "5:40", "B": "6:00"}, "A", "B")


def test_a_whole_day_ban_holds_past_midnight_on_either_date() -> None:
    # The last train of December 23 is on Christmas Eve by the clock; December 25's is still its.
    owl = {"Far": "24:20", "Farther": "24:40"}
    assert barred("lirr", date(2027, 12, 23), owl, "Far", "Farther")
    assert barred("lirr", date(2027, 12, 25), owl, "Far", "Farther")
    assert not barred("lirr", date(2027, 12, 26), owl, "Far", "Farther")
    assert not barred("lirr", date(2027, 12, 22), owl, "Far", "Farther")


# --- Through the schedule file --------------------------------------------------------------


def _script(name: str):
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, REPO / "scripts" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


MARC_BANS = [
    {"days": ["weekday"], "from": "06:00", "to": "10:00", "arriving": ["Union Station MARC"]},
    {"days": ["weekday"], "from": "16:00", "to": "20:00", "leaving": ["Union Station MARC"]},
]
MARC_RULE = "None weekdays to DC 6-10 am or from it 4-8 pm."


def test_the_bans_go_through_the_build_and_the_merge_and_an_old_file_still_loads(tmp_path) -> None:
    build, merge = _script("build_transit_schedule"), _script("merge_transit_schedule")
    marc = next(s for s in build.load_systems() if s["id"] == "marc")
    feeds = {"marc": Path(__file__).parent / "data" / "transit" / "marc"}

    def built(bans):
        path = tmp_path / "systems.json"
        path.write_text(
            json.dumps({"systems": [{**marc, "bike": {**marc["bike"], **bans}}]}), "utf-8"
        )
        return build.build(feeds, date(2026, 9, 28), systems_path=path)

    doc, report = built({"bans": MARC_BANS})
    assert not [line for line in report if "bike ban" in line]
    whole = tmp_path / "built.json"
    whole.write_text(json.dumps(doc), "utf-8")
    _head, parts = merge.spread(whole, tmp_path)
    pieces = [merge.numbered(merge.gathered(part)) for part in parts]
    merged = merge.joined(pieces, date(2026, 9, 28), datetime(2026, 9, 28, tzinfo=transit.ZONE))
    for each in (doc, merged):
        assert transit.parse(each).systems[0].bans == transit_bans.parse(MARC_BANS)
    # A file from before the bans were in it.
    old, _report = built({})
    assert transit.parse(old).systems[0].bans == ()
    # A station the feed does not have would bar nothing: the build says so.
    _doc, report = built({"bans": [{**MARC_BANS[0], "arriving": ["Union Sq"]}]})
    assert [line for line in report if "bike ban" in line] == [
        "marc: a bike ban names Union Sq, not in the feed: fix bike.bans in systems.json"
    ]


# --- The trip that parks the bike -----------------------------------------------------------


@pytest.fixture(scope="module")
def schedule():
    return schedule_from()


def ruled(schedule, system: str, **rule) -> transit.Schedule:
    """The schedule with `system`'s bike rule changed."""
    systems = [replace(s, **rule) if s.id == system else s for s in schedule.systems]
    return replace(schedule, systems=systems)


@pytest.fixture(scope="module")
def banned(schedule):
    return ruled(schedule, "marc", bans=transit_bans.parse(MARC_BANS), rule=MARC_RULE)


BALTIMORE_PENN = [-76.6170, 39.3080]
UNION = [-77.0040, 38.8990]
RUSH, NOON = at(2026, 9, 30, 6, 50), at(2026, 9, 30, 10, 30)


def parked_of(plan) -> list[transit.Option]:
    return [o for o in plan.options if o.parked_at]


def test_a_barred_train_is_offered_with_the_bike_parked_and_flagged(schedule, banned) -> None:
    plan = plan_bike(banned, BALTIMORE_PENN, UNION, RUSH)
    (parked,) = parked_of(plan)
    assert [leg.mode for leg in parked.legs] == ["ride", "enter", "rail", "exit", "walk"]
    assert transit.parked_words(parked) == (
        "No bikes on this train: park yours at Baltimore Penn Station."
    )
    # After the station nothing goes with the bike, and the step that parks it says so.
    assert not any(leg.bike for leg in parked.legs)
    assert parked.legs[1].words() == "Park your bike and go in: about 4 min."
    assert parked.legs[2].words().startswith("Board the MARC Penn Line")
    # The same train takes the bike where the rule is only MARC's own today, and at noon.
    assert not parked_of(plan_bike(schedule, BALTIMORE_PENN, UNION, RUSH))
    noon = plan_bike(banned, BALTIMORE_PENN, UNION, NOON)
    assert not parked_of(noon)
    assert any(leg.system == "MARC" and leg.bike for o in noon.options for leg in transit_legs(o))


def test_the_answer_marks_the_parked_trip_and_its_steps(banned) -> None:
    plan = plan_bike(banned, BALTIMORE_PENN, UNION, RUSH)
    (parked,) = parked_of(plan)
    out = transit.block(transit.choose(plan, parked.key), banned)
    row = next(o for o in out["options"] if o["chosen"])
    assert row["parked_at"] == "Baltimore Penn Station"
    assert row["parked_note"] == "No bikes on this train: park yours at Baltimore Penn Station."
    assert [leg["mode"] for leg in row["legs"]] == ["ride", "walk", "rail", "walk"]
    # Parking and the way in are time on foot, not the ride's.
    into = next(s for s in out["steps"] if s["parks_bike"])
    assert row["legs"][1]["minutes"] == transit.minutes(into["seconds"])
    assert row["legs"][0]["minutes"] == transit.minutes(out["steps"][0]["seconds"])
    assert [s["mode"] for s in out["steps"] if s["parks_bike"]] == ["enter"]
    assert not any(s["with_bike"] for s in out["steps"])
    # The rule for carrying one aboard is not said of a trip that does not.
    assert not any(MARC_RULE[1:] in note for note in out["notes"])
    others = [o for o in out["options"] if not o["chosen"]]
    assert all(o["parked_at"] is None and o["parked_note"] is None for o in others)


def rule_said(plan, schedule) -> tuple[str, str]:
    out = transit.block(transit.choose(plan, taken_of(plan).key), schedule)
    said = [p for p in zip(out["notes"], out["note_kinds"], strict=True) if p[0][:5] == "MARC:"]
    assert len(said) == 1
    return said[0]


def taken_of(plan) -> transit.Option:
    return next(o for o in plan.options if any(leg.transit and leg.bike for leg in o.legs))


def test_ban_hours_and_walk_your_bike_on_are_warnings_of_a_trip_that_takes_the_bike(
    schedule, banned
) -> None:
    # The noon train takes the bike, but one after 3 may not: shown with the trip, not folded.
    noon = plan_bike(banned, BALTIMORE_PENN, UNION, NOON)
    assert rule_said(noon, banned) == (
        "MARC: no bikes weekdays to DC 6-10 am or from it 4-8 pm.",
        "warning",
    )
    # A day none of its bans is on, as a weekend: with the steps.
    dated = ruled(
        schedule, "marc", bans=transit_bans.parse([{"dates": ["2026-07-04"]}]), rule="No."
    )
    assert rule_said(plan_bike(dated, BALTIMORE_PENN, UNION, NOON), dated)[1] == "rule"
    # The Tide's.
    walked = ruled(schedule, "marc", rule="Walk your bike on; use the storage racks.")
    assert rule_said(plan_bike(walked, BALTIMORE_PENN, UNION, NOON), walked)[1] == "warning"
    # How to carry one aboard stays with the steps.
    assert rule_said(plan_bike(schedule, BALTIMORE_PENN, UNION, NOON), schedule)[1] == "rule"


def test_a_rule_that_starts_with_none_says_no_bikes_beside_the_trip(banned) -> None:
    river = ruled(banned, "marc", rule=RULES["njt-river-line"]["rule"])
    said, kind = rule_said(plan_bike(river, BALTIMORE_PENN, UNION, NOON), river)
    assert (said, kind) == (
        "MARC: no bikes weekdays 6-9:30 am or 4-7 pm, but on holidays.",
        "warning",
    )


def test_the_parked_trip_counts_ten_minutes_more_in_the_order_and_never_in_its_time(banned) -> None:
    plan = plan_bike(banned, BALTIMORE_PENN, UNION, RUSH)
    (parked,) = parked_of(plan)
    assert parked.score_s - parked.total_s == pytest.approx(transit.PARK_PENALTY_S)
    saved = transit.PARK_PENALTY_S

    def taking(seconds, penalty=0.0):
        # Two transit legs with the bike, the change counted against it in the order only.
        legs = (
            transit.Leg(transit.METRO, seconds - 60.0, bike=True),
            transit.Leg(transit.METRO, 60.0, bike=True, penalty_s=penalty),
        )
        return transit.Option(f"bike{seconds}", legs)

    def first(*options):
        return transit._ranked(None, list(options), parked=parked)[0]

    for penalty in (0.0, transit.CHANGE_PENALTY_S, 1800.0):
        under, over = (taking(parked.total_s + saved + s, penalty) for s in (-60.0, 60.0))
        assert first(under) is under
        assert first(over) is parked
        # Just short of 10 min saved, the bike goes along, and the parked trip is next.
        even = taking(parked.total_s + saved - 1.0, penalty)
        assert transit._ranked(None, [even], parked=parked) == [even, parked]
        # The best that takes it is the one compared with, not the quickest.
        assert first(under, taking(parked.total_s + saved + 60.0, penalty + 60.0)) is under
    # Ranked again (a live time, the line as routed), it is compared again.
    plan = replace(plan, options=[parked, taking(parked.total_s + 300.0, 300.0)], chosen=0)
    again = transit.resorted(plan)
    assert again.options[1] is parked and again.option is parked


def test_july_4_parks_the_bike_and_rides_metro_on_foot() -> None:
    schedule = schedule_from(date(2026, 7, 1))
    plan = plan_bike(schedule, CAPITOL_HILL, DOWNTOWN, at(2026, 7, 4, 10, 0))
    (parked,) = parked_of(plan)
    assert [leg.system for leg in transit_legs(parked)] == ["Metro"]
    assert transit.parked_words(parked) == "No bikes on this train: park yours at Eastern Market."
    # Riding there is as quick, so it stays first; and no word that no transit runs.
    assert plan.options[0].direct
    assert plan.notes[0] == "Bikes aren't allowed on Metro today (July 4)."
    # Chosen, it says so once, with where the bike is left; the ban's own note stays with the rest.
    chosen = transit.block(transit.choose(plan, parked.key), schedule)
    (row,) = [o for o in chosen["options"] if o["parked_at"]]
    assert row["parked_note"] == "No bikes on Metro today (July 4): park at Eastern Market."
    assert chosen["bike_blackout"] and not any("Metro today" in n for n in chosen["notes"])
    assert len(chosen["notes"]) == len(chosen["note_kinds"])
    riding = transit.block(transit.choose(plan, "direct"), schedule)
    assert riding["notes"][0] == plan.notes[0] and riding["note_kinds"][0] == "warning"
    assert not any("No Metro, train or bus" in note for note in plan.notes)


def test_a_bus_that_takes_no_bike_is_offered_with_it_left_by_the_stop(schedule) -> None:
    # Hagerstown's rule (`vehicle` none), and OmniRide's Express (`no_routes`: trips with no bike).
    none = ruled(schedule, "wmata-bus", vehicle="none")
    bus = next(s.index for s in schedule.systems if s.id == "wmata-bus")
    express = replace(
        schedule,
        patterns=[
            replace(p, trips={k: tuple(d & ~1 for d in v) for k, v in p.trips.items()})
            if p.system == bus
            else p
            for p in schedule.patterns
        ],
    )
    for barring in (none, express):
        only_bus = ruled(barring, "wmata-rail", vehicle="all")
        plan = plan_bike(only_bus, LINCOLN_PARK, UNION, at(2026, 9, 30, 8, 0))
        (parked,) = parked_of(plan)
        assert transit.parked_words(parked) == (
            "No bikes on this bus: park yours at the stop at Lincoln Park."
        )
        assert parked.legs[1].words() == "Park your bike: about 2 min."
        assert "rack" not in " ".join(leg.words() for leg in parked.legs)


def test_a_station_that_takes_no_bike_is_one_to_park_at(schedule) -> None:
    stops = [replace(s, bike=False) for s in schedule.stops]
    plan = plan_bike(replace(schedule, stops=stops), CAPITOL_HILL, DOWNTOWN, at(2026, 9, 30, 8, 0))
    (parked,) = parked_of(plan)
    assert transit.parked_words(parked) == "No bikes on this train: park yours at Eastern Market."
    assert all(o.direct or o.parked_at for o in plan.options)


def test_only_a_later_train_barred_is_said_of_part_of_the_trip(schedule) -> None:
    # Red takes the bike; Orange, after the change, takes none.
    metro = next(s.index for s in schedule.systems if s.id == "wmata-rail")
    patterns = [
        replace(p, trips={k: tuple(d & ~1 for d in v) for k, v in p.trips.items()})
        if p.system == metro and p.route == "Orange Line"
        else p
        for p in schedule.patterns
    ]
    mall = [-77.0300, 38.8870]
    plan = plan_bike(replace(schedule, patterns=patterns), NOMA, mall, at(2026, 9, 30, 8, 0))
    (parked,) = parked_of(plan)
    assert ["Orange" in leg.words() for leg in transit_legs(parked)] == [False, True]
    assert transit.parked_words(parked) == (
        "No bikes on part of this trip: park yours at Union Station."
    )


def test_parking_is_not_offered_where_a_trip_with_the_bike_is_as_quick(banned) -> None:
    plan = plan_bike(banned, BALTIMORE_PENN, UNION, RUSH)
    (parked,) = parked_of(plan)
    day = transit._Day(banned, plan.moment, bike=True)
    moments = [plan.moment]
    stops = tuple(
        transit._candidates(banned, point, False, 8047.0, 1609.0, boarding=boarding)
        for point, boarding in ((BALTIMORE_PENN, True), (UNION, False))
    )

    def again(quickest_s):
        return transit._parked(
            day, moments, BALTIMORE_PENN, UNION, stops, [], 18.0, Straight(), None, quickest_s
        )

    assert again(float("inf")) is not None
    assert again(parked.total_s + 600.0) is not None
    assert again(parked.total_s - 600.0) is None


def test_the_far_end_takes_a_bikeshare_bike_where_that_is_quicker() -> None:
    schedule = schedule_from(date(2026, 7, 1))
    when = at(2026, 7, 4, 10, 0)
    # Past the dock at 14th & F, a long walk from the last station.
    end = [-77.0310, 38.8995]
    asked = []

    def docks(found):
        return lambda: asked.append(1) or found

    def last_modes(found):
        plan = transit.plan_bike(
            schedule, CAPITOL_HILL, end, when, Straight(), 18.0, docks=docks(found)
        )
        (parked,) = parked_of(plan)
        after = max(i for i, leg in enumerate(parked.legs) if leg.transit)
        return [leg.mode for leg in parked.legs[after + 1 :]], transit.option_legs(parked)[-1]

    assert last_modes(NO_DOCKS)[0] == ["exit", "walk"]
    assert last_modes(None)[0] == ["exit", "walk"]
    assert len(asked) == 2
    # The docks are not asked for on a day nothing is barred.
    transit.plan_bike(
        schedule, CAPITOL_HILL, end, at(2026, 7, 3, 10, 0), Straight(), 18.0, docks=docks(SHARE)
    )
    assert len(asked) == 2


def test_the_docks_are_asked_for_only_once_a_barred_trip_is_found(schedule, banned) -> None:
    asked = []

    def ask(plans, when):
        asked.clear()
        docks = lambda: asked.append(1)  # noqa: E731
        return transit.plan_bike(plans, BALTIMORE_PENN, UNION, when, Straight(), 18.0, docks=docks)

    # MARC may bar a bike today, but the trains now do not: planned without the feed.
    assert not parked_of(ask(banned, NOON)) and not asked
    assert parked_of(ask(banned, RUSH)) and asked == [1]


def test_the_far_end_is_planned_as_bikeshare_and_transit_plans_its_own(schedule) -> None:
    triangle = next(s for s in schedule.stops if s.name == "Federal Triangle")
    far = [-77.0440, 38.9040]
    dock = SHARE.stations[2]
    near = replace(dock, station_id="n", name="Near", lon=triangle.point[0], lat=triangle.point[1])
    there = replace(dock, station_id="t", name="There", lon=far[0], lat=far[1])
    status = SHARE.status[dock.station_id]
    docks = gbfs.Snapshot(fetched_at=0.0, stations=[near, there], status={"n": status, "t": status})
    ends = transit._foot_ends(schedule, far, [triangle], [], None, docks)
    assert [leg.mode for leg in ends[triangle.index].legs] == ["exit", "take", "bikeshare", "walk"]


def test_a_bikeshare_bike_after_parking_keeps_its_docks_and_the_time_at_them() -> None:
    schedule = schedule_from(date(2026, 7, 1))
    home = CAPITOL_HILL
    metro_center = next(s for s in schedule.stops if s.name == "Metro Center")
    place = metro_center.point
    end = [place[0], place[1] + 0.012]
    first = SHARE.stations[0]
    near = replace(first, station_id="n", name="Near", lon=place[0], lat=place[1])
    there = replace(first, station_id="t", name="There", lon=end[0], lat=end[1])
    status = next(s for s in SHARE.status.values() if s.bikes > 1)
    found = gbfs.Snapshot(fetched_at=0.0, stations=[near, there], status={"n": status, "t": status})
    plan = transit.plan_bike(
        schedule, home, end, at(2026, 7, 4, 10, 0), Straight(), 18.0, docks=lambda: found
    )
    (parked,) = parked_of(plan)
    assert [leg.mode for leg in parked.legs][-4:] == ["exit", "take", "bikeshare", "walk"]
    out = transit.block(transit.choose(plan, parked.key), schedule)
    into, *_, exits, take, ride, _walk = out["steps"][1:]
    assert into["parks_bike"] and into["seconds"] == transit.PARK_S + transit.ACCESS_WALK_S
    assert exits["seconds"] == transit.ACCESS_WALK_S and exits["elevator"] is False
    assert (take["to"], take["bike"], take["counted_now"]) == ("Near", "classic", True)
    assert (parked.legs[-3].dock_s, parked.legs[-2].dock_s) == (60.0, 30.0)
    assert take["seconds"] == round(parked.legs[-3].seconds + 60.0)
    assert (ride["to"], ride["seconds"]) == ("There", round(parked.legs[-2].seconds + 30.0))
    # The option's legs add up to its time, parking and the way in among the time on foot.
    row = next(o for o in out["options"] if o["chosen"])
    assert [leg["mode"] for leg in row["legs"]][:2] == ["ride", "walk"]
    assert abs(sum(leg["minutes"] for leg in row["legs"]) - row["minutes"]) <= len(row["legs"])


def test_the_later_trains_a_rider_may_miss_for_are_ones_that_take_the_bike(banned) -> None:
    # Boarded at Baltimore: due in Union Station by 10 am, no bike; the ones after take it.
    day = transit._Day(banned, transit.moment_of(at(2026, 9, 30, 8, 30)), bike=True)
    day.max_wait_min = 180.0
    names = {s.name: s.index for s in banned.stops}
    start, end = names["Baltimore Penn Station"], names["Union Station MARC"]
    hop = day.reach(start, 510.0)[end]
    foot = transit._Day(banned, day.moment, bike=False).reach(start, 510.0)[end]
    leaves = [hop.depart or 510.0 + hop.wait_s / 60.0, *hop.later]
    assert all(t + hop.ride_s / 60.0 >= 600.0 for t in leaves)
    assert foot.wait_s < hop.wait_s
    # The short ride to a stop before Washington is on the same barred train.
    assert day.banned(banned.patterns[hop.pattern], 480, 0, 1)


def test_the_map_says_a_banned_systems_rule_and_still_says_a_bike_boards(schedule, banned) -> None:
    stops = {s.name: s for s in transit._all_map_stops(banned)}
    marc = stops["Union Station MARC"]
    assert (marc.bike, marc.rule) == (transit.BIKE_YES, MARC_RULE)
    assert all(not s.rule for s in transit._all_map_stops(schedule))


# --- Through the API ------------------------------------------------------------------------


@pytest.mark.django_db
class TestApi:
    @pytest.fixture(autouse=True)
    def _july(self, installed, monkeypatch):
        monkeypatch.setattr(transit, "bike_blackout", lambda day, *_path: day == date(2026, 9, 30))
        monkeypatch.setattr(gbfs.client, "snapshot", lambda: NO_DOCKS)

    def test_a_parked_trip_is_planned_by_its_key(self, client, router, segments) -> None:
        when = "2026-09-30T08:00:00-04:00"
        body = post_transit(client, [CAPITOL_HILL, DOWNTOWN], depart_at=when).json()
        trip = body["transit"]
        assert trip["bike_blackout"]
        (parked,) = [o for o in trip["options"] if o["parked_at"]]
        assert (
            parked["parked_note"]
            == "No bikes on Metro today (September 30): park at Eastern Market."
        )
        again = post_transit(
            client, [CAPITOL_HILL, DOWNTOWN], depart_at=when, transit_option=parked["key"]
        )
        assert again.status_code == 200, again.content
        trip = again.json()["transit"]
        assert trip["key"] == parked["key"] and not trip["asked_gone"]
        assert [s["mode"] for s in trip["steps"]] == ["ride", "enter", "metro", "exit", "walk"]
        assert trip["steps"][0]["route_line"] and trip["steps"][1]["parks_bike"]
        spanish = post_transit(client, [CAPITOL_HILL, DOWNTOWN], depart_at=when, lang="es").json()
        note = next(o["parked_note"] for o in spanish["transit"]["options"] if o["parked_at"])
        assert note != parked["parked_note"] and "Eastern Market" in note

    def test_docks_that_cannot_be_read_leave_the_walk(
        self, client, router, segments, monkeypatch
    ) -> None:
        def down():
            raise gbfs.Unavailable("down")

        monkeypatch.setattr(gbfs.client, "snapshot", down)
        when = "2026-09-30T08:00:00-04:00"
        answer = post_transit(client, [CAPITOL_HILL, DOWNTOWN], depart_at=when)
        assert answer.status_code == 200
        assert any(o["parked_at"] for o in answer.json()["transit"]["options"])

    def test_a_ride_with_stops_never_parks_the_bike(
        self, client, router, segments, monkeypatch
    ) -> None:
        when = "2026-09-30T08:00:00-04:00"

        def parks(points, **more):
            answer = post_transit(client, points, depart_at=when, **more)
            assert answer.status_code == 200, answer.content
            trip = answer.json()["transit"]
            return [o for o in trip["options"] if o["parked_at"]] or [
                s for s in trip["steps"] if s["parks_bike"]
            ]

        assert parks([CAPITOL_HILL, DOWNTOWN])
        # A round trip would end at home without the bike.
        assert not parks([CAPITOL_HILL, DOWNTOWN, CAPITOL_HILL])
        assert not parks([UNION, CAPITOL_HILL, DOWNTOWN])
        assert not parks([CAPITOL_HILL, CAPITOL_HILL])
        # Its last leg, planned alone from the stop.
        assert not parks([CAPITOL_HILL, DOWNTOWN], keep_bike=True)
