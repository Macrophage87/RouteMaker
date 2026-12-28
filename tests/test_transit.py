"""The transit ride types (core.transit) and the schedule they read
(scripts/build_transit_schedule.py), against the synthetic GTFS fixture.

tests/data/transit holds small feeds written by its make_fixture.py, one per system:
- WMATA Metro: Orange from Eastern Market to Metro Center (every 10 min in the weekday morning,
  12 after, 15 on Saturdays) and Red from Union Station to Metro Center by frequencies.txt; no
  Sunday service, Thanksgiving 2026 removed, the Saturday of 2026-10-17 a planned shutdown, and a
  platform that matches no station;
- Metrobus: B10, Lincoln Park to Union Station every 15 min on weekdays;
- MARC: the Penn Line (Washington to Baltimore, frequent toward Washington in the morning and
  away in the evening, every two hours at weekends, its weekend timetable on Thanksgiving) and the
  Camden Line (weekdays only, three trains each way in the peak direction); College Park's
  step-free access unknown (it takes a bike all the same);
- Light RailLink: every 15 min on weekdays, 20 at weekends; one stop not step-free (likewise).
- VRE (built only into `vre_schedule`, so the other tests' closures stay as they are): the
  Fredericksburg and Manassas Lines through Alexandria to Union Station, weekdays only, every
  40 min each toward Washington in the morning and away in the evening; short names are numbers.
The places are real; the times are invented. A fake router rides straight lines, so every figure
is arithmetic.
"""

from __future__ import annotations

import importlib.util
import json
import logging
import math
import os
import shutil
import subprocess
import sys
from dataclasses import replace
from datetime import date, datetime
from functools import lru_cache
from pathlib import Path

import pytest
from test_route_api import CONTRACT_KEYS, router, segments, standard_router

from core import api, bikeshare, gbfs, presets, routing, transit, transit_bans
from routemaker.ridetime import ZONE

# The API tests take these two of test_route_api's fixtures by name.
FIXTURES = (router, segments)
# The real router services, which `installed` replaces with straight lines.
ROUTING_SERVICES = transit.RoutingServices

REPO = Path(__file__).resolve().parents[1]
DATA = Path(__file__).parent / "data" / "transit"
FEEDS = {name: DATA / name for name in ("wmata-rail", "wmata-bus", "marc", "mta-light-rail")}


def _build_module():
    spec = importlib.util.spec_from_file_location(
        "build_transit_schedule", REPO / "scripts" / "build_transit_schedule.py"
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


build = _build_module()


@lru_cache(maxsize=4)
def built(start: date) -> tuple[str, tuple[str, ...]]:
    doc, report = build.build(FEEDS, start, days=45)
    return json.dumps(doc), tuple(report)


def doc_from(start: date = date(2026, 9, 28)) -> dict:
    return json.loads(built(start)[0])


@lru_cache(maxsize=4)
def schedule_from(start: date = date(2026, 9, 28)) -> transit.Schedule:
    return transit.parse(doc_from(start))


@pytest.fixture(scope="module")
def schedule():
    return schedule_from()


def at(*args) -> datetime:
    return datetime(*args, tzinfo=ZONE)


def stop_named(schedule, name: str) -> transit.Stop:
    return next(s for s in schedule.stops if s.name == name)


class Straight:
    """The router: straight lines at 18 km/h, the line as its two ends."""

    def __init__(self) -> None:
        self.calls = 0
        self.spent_s = 0.0

    def ride(self, a, b):
        self.calls += 1
        return transit.Ride(transit._distance(a, b) / (18 / 3.6), (tuple(a), tuple(b)))

    def walk(self, a, b):
        """On foot: the straight line at 3 mph (the planner's pace), its length given."""
        self.calls += 1
        metres = transit._distance(a, b)
        speed = transit.WALK_SPEED_KMH / 3.6
        return transit.Ride(metres / speed, (tuple(a), tuple(b)), metres)


class NoWalks(Straight):
    """A router that rides but walks nowhere: every walk is the straight line's estimate."""

    def walk(self, a, b):
        self.calls += 1
        return None


# Near Eastern Market (east, a short ride), and near Federal Triangle (west).
CAPITOL_HILL = [-76.9930, 38.8830]
DOWNTOWN = [-77.0300, 38.8960]
# Near Union Station (Red and MARC), and near Smithsonian (Orange).
NOMA = [-77.0040, 38.9010]
MALL = [-77.0300, 38.8870]
# Downtown Baltimore, by Lexington Market (Light RailLink), not far from Penn Station.
BALTIMORE = [-76.6200, 39.2900]
LINCOLN_PARK = [-76.9893, 38.8899]


def plan_bike(schedule, start, end, when):
    return transit.plan_bike(schedule, start, end, when, Straight(), 18.0)


def transit_legs(option) -> list[transit.Leg]:
    return [leg for leg in option.legs if leg.transit]


# --- The schedule ---------------------------------------------------------------------------


def test_the_build_restates_the_bands_core_transit_reads() -> None:
    assert build.BANDS == transit.BANDS
    assert build.SCHEMA == transit.SCHEMA


def test_every_system_is_kept_with_its_bike_rule_and_what_did_not_fit(schedule) -> None:
    assert [s.id for s in schedule.systems] == ["wmata-rail", "wmata-bus", "marc", "mta-light-rail"]
    assert [s.vehicle for s in schedule.systems] == ["all", "all", "all", "all"]
    report = built(date(2026, 9, 28))[1]
    assert any("PF_XX_1" in line for line in report)
    assert any(line.startswith("mta-metro: no feed given") for line in report)


def test_stations_and_whether_a_bike_may_board_there(schedule) -> None:
    eastern = stop_named(schedule, "Eastern Market")
    # The map's bike entrance: DC's elevator (rule 1), not the station point.
    assert eastern.bike and eastern.rail and eastern.bike_entrance != eastern.point
    # Every MARC and MTA station takes a bike, whatever GTFS says of step-free access (the
    # owner, 2026-10-12: ramps or elevators everywhere, and stairs in a pinch): Union Station's
    # platform says nothing, College Park's access is unknown, University Center's is not
    # step-free. A bus stop takes a bike at the curb.
    assert stop_named(schedule, "Union Station MARC").bike
    assert stop_named(schedule, "College Park").bike
    assert stop_named(schedule, "University Center/Baltimore St").bike
    lincoln = stop_named(schedule, "Lincoln Park")
    assert lincoln.bike and not lincoln.rail
    # Only the stops a pattern uses are kept.
    assert len(schedule.stops) == 25


def test_the_calendar_is_kept_day_by_day_with_holidays_and_closures() -> None:
    doc = doc_from()
    metro_saturday = next(
        s["days"] for s in doc["services"] if s["system"] == 0 and s["days"][5] == "1"
    )
    # 2026-10-10 (offset 12) runs; 2026-10-17 (offset 19) is the planned shutdown.
    assert metro_saturday[12] == "1" and metro_saturday[19] == "0"
    thanksgiving = schedule_from(date(2026, 11, 20))
    day = (date(2026, 11, 26) - thanksgiving.start).days
    marc_services = sorted(
        {s for p in thanksgiving.patterns if p.system == 2 for s in p.trips},
    )
    # MARC's weekday service is removed and its weekend one added: one runs that day.
    assert sorted(thanksgiving.services[i][day] for i in marc_services) == ["0", "1"]


def test_runs_and_departures_by_pattern(schedule) -> None:
    orange = next(
        p
        for p in schedule.patterns
        if p.route == "Orange Line" and schedule.stops[p.stops[0]].name == "Eastern Market"
    )
    assert tuple(orange.runs_at(8 * 60)[:3]) == (0, 120, 240)
    # Red is frequencies.txt, expanded into its trips: every 6 minutes from 06:00.
    red = next(p for p in schedule.patterns if p.route == "Red Line")
    weekday = max(red.trips.values(), key=len)  # the weekday's, every 6 minutes
    assert [d >> 1 for d in weekday[:3]] == [360, 366, 372]
    assert all(d & 1 for d in weekday)  # every Metro trip takes a bike


def test_a_file_of_another_schema_or_bands_is_refused(tmp_path) -> None:
    doc = doc_from()
    with pytest.raises(transit.Unavailable):
        transit.parse({**doc, "schema": 1})
    with pytest.raises(transit.Unavailable):
        transit.parse({**doc, "bands": doc["bands"][:-1]})
    (tmp_path / "broken.json").write_text("{")
    with pytest.raises(transit.Unavailable):
        transit.load(tmp_path / "broken.json")
    path = tmp_path / "schedule.json"
    path.write_text(json.dumps(doc))
    assert transit.load(path).systems[0].name == "Metro"


# --- The wait and the ride ----------------------------------------------------------------------


def test_a_frequent_service_waits_half_its_headway(schedule) -> None:
    day = transit._Day(schedule, transit.moment_of(at(2026, 9, 30, 8, 0)), bike=False)
    eastern = stop_named(schedule, "Eastern Market")
    triangle = stop_named(schedule, "Federal Triangle")
    hop = day.reach(eastern.index, 8 * 60)[triangle.index]
    assert (hop.wait_s, hop.ride_s, hop.routes, hop.frequent) == (300, 600, ("Orange Line",), True)
    assert len(hop.path) == 6 and hop.depart is None
    # Midday, every 12 minutes.
    assert day.reach(eastern.index, 12 * 60)[triangle.index].wait_s == 360
    # Not running before its first train, or on a Sunday (no Sunday service here).
    assert day.reach(eastern.index, 4 * 60) == {}
    sunday = transit._Day(schedule, transit.moment_of(at(2026, 10, 4, 12, 0)), bike=False)
    assert sunday.reach(eastern.index, 12 * 60) == {}


def test_before_a_frequent_services_first_departure_the_wait_is_until_it() -> None:
    """The planner agrees with the station card: a line every 12 min whose first bus is at 6:00
    is not "every 12 min" at 5:20."""
    buses = _two_bus_routes(("S2", 30, 6 * 60))

    def hop(minute: int) -> transit.Hop:
        day = transit._Day(buses, transit.moment_of(at(2026, 11, 4, 5, 0)), bike=False)
        return day.reach(0, minute)[1]

    early = hop(5 * 60 + 20)
    assert not early.frequent and (early.depart, early.wait_s) == (6 * 60, 40 * 60)
    assert early.later[:2] == (6 * 60 + 12, 6 * 60 + 24)
    leg = transit._transit_leg(buses, early, False, False, date(2026, 11, 4))
    assert leg.words().startswith("Board bus S2 at 6:00 am scheduled")
    # Once a bus has left, or one is within half an interval, a rider just turns up.
    for minute in (5 * 60 + 55, 6 * 60 + 1, 12 * 60):
        assert hop(minute).frequent and hop(minute).wait_s == 6 * 60, minute
    # A bit before the first, half an interval is a bus that does not run (Stephen's panel,
    # 2026-12-27: a 5:59 am train from a station whose first is 6:04).
    before = hop(5 * 60 + 50)
    assert not before.frequent and (before.depart, before.wait_s) == (6 * 60, 10 * 60)


def test_the_first_train_a_bike_may_board_after_a_ban_is_waited_for() -> None:
    """The trains before it run, but take no bike: half an interval was inside the ban."""
    line = _two_bus_routes(("L", 10, 6 * 60))
    ban = transit_bans.parse([{"days": ["weekday"], "from": "06:00", "to": "09:00"}])
    line = replace(line, systems=[replace(line.systems[0], bans=ban)])
    moment = transit.moment_of(datetime(2026, 11, 4, 8, 50, tzinfo=ZONE))
    bike = transit._Day(line, moment, bike=True).reach(0, 8 * 60 + 50)[1]
    foot = transit._Day(line, moment, bike=False).reach(0, 8 * 60 + 50)[1]
    assert not bike.frequent and (bike.depart, bike.wait_s) == (9 * 60, 10 * 60)
    assert foot.frequent and foot.wait_s == 6 * 60


def test_after_an_uneven_gap_the_next_is_not_the_days_first() -> None:
    line = _two_bus_routes(("L", 10, 6 * 60))
    times = {0: tuple(m * 2 + 1 for m in (700, 714, 718, 722, 726))}
    line = replace(line, patterns=[replace(line.patterns[0], trips=times)])
    moment = transit.moment_of(datetime(2026, 11, 4, 11, 50, tzinfo=ZONE))
    hop = transit._Day(line, moment, bike=False).reach(0, 710)[1]
    assert hop.frequent and hop.every == 4


def test_a_line_with_trains_at_its_other_stops_is_not_out_of_service() -> None:
    """SEPTA's Lansdale Line at 8 am, five trains in the hour: only its few longer runs, none due,
    called at the stop tried."""
    line = _two_bus_routes(("Lansdale", 10, 6 * 60))
    far = replace(line.stops[0], index=2, name="C", point=(-77.03, 39.0))
    long = replace(
        line.patterns[0],
        stops=(2, 1, 0),
        runs=tuple((0, 600, 1200) for _band in transit.BANDS),
        trips={0: (20 * 60 * 2 + 1,)},
    )
    short = replace(line.patterns[0], index=1)
    system = replace(line.systems[0], idle_notes=True)
    moment = transit.moment_of(datetime(2026, 11, 4, 8, 0, tzinfo=ZONE))

    def said(*patterns) -> list[str]:
        schedule = replace(line, systems=[system], stops=[*line.stops, far], patterns=patterns)
        return transit._idle(transit._Day(schedule, moment, bike=False), [moment], [far])

    assert said(long, short) == []
    assert len(said(long)) == 1 and said(long)[0].endswith("no service at this time.")


def test_metros_typical_first_train_is_waited_for_in_full() -> None:
    class P:
        index, route, system, stops = 0, "Orange Line", 0, (1, 2)

    entries = [([364.0, 378.0, 392.0, 406.0], 600.0, P(), 0, 1)]
    hop = transit._hop(352.0, entries, True, ran=lambda _entries, _since: False)
    assert (hop.wait_s, hop.first, hop.every) == (12 * 60, 364, 14)
    hop = transit._hop(352.0, entries, True)
    assert (hop.wait_s, hop.first) == (7 * 60, None)


def test_commuter_rail_is_met_by_its_timetable_however_many_lines_share_the_track() -> None:
    """SEPTA at Jefferson: four trains in 12 min are not "every 4 min; about 2 min wait"."""

    class P:
        index, route, system, stops = 0, "Paoli/Thorndale Line", 0, (1, 2)

    entries = [([487.0, 491.0, 495.0, 499.0], 600.0, P(), 0, 1)]
    assert transit._hop(483.0, entries).wait_s == 2 * 60
    hop = transit._hop(483.0, entries, timed=True)
    assert not hop.frequent and (hop.depart, hop.wait_s) == (487, 4 * 60)


def test_frequent_means_every_gap_short_over_three_or_four_departures() -> None:
    # Every 6 min: frequent, the mean gap.
    assert transit.headway([480, 486, 492, 498]) == 6
    # A near pair, then a long gap: not frequent (the wait is the actual next departure).
    assert transit.headway([480, 484, 540, 600]) == math.inf
    # Two patterns leaving the same minute count once: 480, 490, 500 is every 10 min.
    assert transit.headway([480, 480, 490, 490.2, 500]) == 10
    # Two departures only (the end of service): not enough to call it frequent.
    assert transit.headway([480, 485]) == math.inf
    # Uneven but all short: the mean gap.
    assert transit.headway([480, 484, 496, 500]) == pytest.approx(20 / 3)


def test_a_near_pair_before_a_long_gap_waits_for_the_actual_departure() -> None:
    class P:
        def __init__(self, index, route):
            self.index, self.route, self.system = index, route, 0
            self.stops = (1, 2)

    near = [([484.0, 488.0, 540.0], 600.0, P(0, "A"), 0, 1)]
    hop = transit._hop(480.0, near)
    assert not hop.frequent and hop.wait_s == 4 * 60 and hop.depart == 484 and hop.after == 488
    every = [([484.0, 490.0, 496.0, 502.0], 600.0, P(0, "A"), 0, 1)]
    assert transit._hop(480.0, every).frequent and transit._hop(480.0, every).wait_s == 180


def test_an_infrequent_service_waits_for_its_next_departure_and_names_the_one_after(
    schedule,
) -> None:
    day = transit._Day(schedule, transit.moment_of(at(2026, 9, 30, 6, 40)), bike=True)
    union = stop_named(schedule, "Union Station MARC")
    penn = stop_named(schedule, "Baltimore Penn Station")
    hop = day.reach(union.index, 6 * 60 + 40)[penn.index]
    # Hourly away from Washington in the morning: the 7:00, then the 8:00.
    assert not hop.frequent
    assert (hop.depart, hop.after, hop.wait_s) == (420, 480, 1200)
    leg = transit._transit_leg(schedule, hop, False, True)
    assert leg.words() == (
        "Board the MARC Penn Line at 7:00 am scheduled from Union Station MARC: you arrive"
        " 6:40 am, 20 min spare; next train after that: 8:00 am scheduled. Ride 45 min to"
        " Baltimore Penn Station."
    )


def test_go_is_told_the_departure_and_the_time_to_spare(schedule) -> None:
    plan = plan_bike(schedule, NOMA, BALTIMORE, at(2026, 9, 30, 6, 20))
    out = transit.block(plan, schedule)
    departure = out["departure"]
    marc = out["steps"][departure["step"]]
    assert marc["mode"] == "rail" and marc["departs"] == "7:00 am"
    assert departure["departs"] == "7:00 am" and departure["next"] == "8:00 am"
    assert departure["departs_at"] == "2026-09-30T07:00:00-04:00"
    assert departure["board_at"] == "Union Station MARC"
    spare = departure["spare_s"]
    assert departure["label"] == f"MARC 7:00 am scheduled · {round(spare / 60)} min spare"
    # Where the times are from, for the page's word (live times, v0.7, will say "live").
    assert departure["source"] == "scheduled" and marc["source"] == "scheduled"
    assert departure["close"] is (spare < transit.CLOSE_S)
    # A frequent service has no departure to time.
    metro = plan_bike(schedule, CAPITOL_HILL, DOWNTOWN, at(2026, 9, 30, 8, 0))
    key = next(o.key for o in metro.options if not o.direct)
    assert transit.block(transit.choose(metro, key), schedule)["departure"] is None


def test_a_slower_routed_ride_that_misses_the_train_takes_the_next(schedule) -> None:
    plan = plan_bike(schedule, NOMA, BALTIMORE, at(2026, 9, 30, 6, 20))
    on_time = transit.block(plan, schedule)["departure"]
    assert on_time["departs"] == "7:00 am"
    # The routed first ride takes 50 min more than the estimate: the 7:00 is missed.
    slower = transit.with_ride(plan, plan.legs[0].seconds + 3000)
    out = transit.block(slower, schedule)
    assert out["departure"]["departs"] == "8:00 am"
    assert any(
        n.startswith("You would miss the 7:00 am scheduled (the MARC Penn Line)")
        for n in out["notes"]
    )
    assert out["total_s"] > transit.block(plan, schedule)["total_s"]
    # The one after the new departure is recomputed, not dropped: the 9:00.
    assert out["departure"]["next"] == "9:00 am"


def test_a_trip_whose_every_departure_is_missed_is_left_out_not_totalled(schedule) -> None:
    plan = plan_bike(schedule, NOMA, BALTIMORE, at(2026, 9, 30, 6, 20))
    chosen = plan.option.key
    # Four hours late on the first ride: no departure seen can be caught.
    late = transit.with_ride(plan, plan.legs[0].seconds + 4 * 3600)
    assert chosen not in {o.key for o in late.options}
    assert late.option.key != chosen
    assert ["no later one leaves within the hour" in m.text for m in late.missed] == [True]


def test_the_service_day_runs_to_3_am_and_a_holiday_is_flagged() -> None:
    late = transit.moment_of(at(2026, 10, 3, 1, 30))  # a Saturday, 1:30 am
    assert (late.service_day, late.minute) == (date(2026, 10, 2), 25 * 60 + 30)
    assert late.date == date(2026, 10, 3) and late.day_type == "weekday"
    thanksgiving = transit.moment_of(at(2026, 11, 26, 9, 0))
    assert thanksgiving.holiday and not thanksgiving.rush(8 * 60)
    # New Year's Day 2028 (a Saturday) is observed on 2027-12-31, a year early (TB-11).
    assert transit.moment_of(at(2027, 12, 31, 9, 0)).holiday
    assert not transit.moment_of(at(2027, 12, 30, 9, 0)).holiday
    assert transit.moment_of(at(2026, 9, 30, 8, 0)).rush(8 * 60)
    assert transit.clock(25 * 60 + 30) == "1:30 am" and transit.clock(19 * 60 + 42) == "7:42 pm"


@pytest.mark.parametrize("service_day", [date(2026, 10, 31), date(2027, 3, 13)])
def test_typical_metro_departures_are_the_wall_clock_across_a_clock_change(service_day) -> None:
    """TB-10: Metro's typical timetable gives wall-clock minutes, which the schedule counts
    from the GTFS day zero (noon less 12 hours). The two agree on the nights the clocks change
    (2026-11-01, 2027-03-14) only while no train leaves at or after 2 am, the change itself:
    the file's latest closing is 26:00, so every departure is before it. A later closing hour
    would need the conversion through the local zone, and fails here first."""
    from datetime import time, timedelta

    doc = transit._typical_doc()
    day_type = transit.typical_day_type(service_day, doc)
    zero = transit.day_zero(service_day)
    for line in doc["lines"]:
        for minute in transit.typical_departures(doc, line, day_type):
            elapsed = (zero + timedelta(minutes=minute)).astimezone(transit.ZONE)
            day, left = divmod(minute, 24 * 60)
            wall = datetime.combine(
                service_day + timedelta(days=day), time(left // 60, left % 60), transit.ZONE
            )
            assert elapsed == wall and elapsed.replace(tzinfo=None) == wall.replace(tzinfo=None), (
                line,
                minute,
            )


def test_times_are_real_across_the_end_of_daylight_saving_on_2026_11_01() -> None:
    # 2026-11-01 has 25 hours (2 am EDT becomes 1 am EST). GTFS times count from noon less 12 h,
    # so its 08:00 is 8 am EST, and the page's clock carries the right offset.
    morning = transit.moment_of(at(2026, 11, 1, 8, 0))
    assert (morning.service_day, morning.minute) == (date(2026, 11, 1), 8 * 60)
    assert transit._local(morning, 8 * 60 + 42) == "2026-11-01T08:42:00-05:00"
    # 1:30 am the first time (EDT) is still Saturday's service day, 25:30.
    first = transit.moment_of(datetime(2026, 11, 1, 1, 30, tzinfo=ZONE, fold=0))
    assert (first.service_day, first.minute) == (date(2026, 10, 31), 25 * 60 + 30)
    # The second 1:30 am (EST) is an hour later in real time: 26:30 of Saturday's service day.
    second = transit.moment_of(datetime(2026, 11, 1, 1, 30, tzinfo=ZONE, fold=1))
    assert second.minute == 26 * 60 + 30
    assert transit._local(second, second.minute) == "2026-11-01T01:30:00-05:00"
    # The spring change too: 2027-03-14 at 9 am EDT is GTFS 09:00.
    assert transit.moment_of(at(2027, 3, 14, 9, 0)).minute == 9 * 60


def test_the_clock_says_the_wall_time_on_daylight_saving_nights() -> None:
    # 2026-11-01: GTFS zero is 1:00 am EDT. Its 00:30 is the first 1:30 am, its 08:00 is 8 am.
    fall = date(2026, 11, 1)
    assert transit.clock(30, fall) == "1:30 am" and transit.clock(8 * 60, fall) == "8:00 am"
    # Saturday's owl at 26:30 leaves at the second 1:30 am (EST), not "2:30 am".
    assert transit.clock(26 * 60 + 30, date(2026, 10, 31)) == "1:30 am"
    # 2027-03-14: GTFS zero is 11:00 pm EST the night before; its 08:00 is 8 am EDT.
    spring = date(2027, 3, 14)
    assert transit.clock(30, spring) == "11:30 pm" and transit.clock(8 * 60, spring) == "8:00 am"
    # Saturday 2027-03-13's 26:30 is 3:30 am EDT (2:30 am does not exist that night).
    assert transit.clock(26 * 60 + 30, date(2027, 3, 13)) == "3:30 am"
    # Without a service day, the minute read as a plain day (as before).
    assert transit.clock(26 * 60 + 30) == "2:30 am"


def test_around_3_am_both_service_days_are_searched_owl_trips_past_27_00_included() -> None:
    schedule = schedule_from(date(2026, 9, 28))
    when = at(2026, 10, 1, 3, 20)  # Thursday 3:20 am
    moments = transit.moments_of(when)
    assert [m.service_day for m in moments] == [date(2026, 10, 1), date(2026, 9, 30)]
    assert [m.minute for m in moments] == [200, 27 * 60 + 20]
    assert len(transit.moments_of(at(2026, 10, 1, 9, 0))) == 1
    # Wednesday's owl Light RailLink leaves Camden Yards at 27:30, 3:30 am Thursday. The walks
    # estimated from the straight line (a router that walks nowhere), so the stop boarded at is
    # the one this test is about.
    plan = transit.plan_bikeshare(
        schedule, [-76.6206, 39.2849], [-76.6159, 39.3071], when, NoWalks(), NO_DOCKS
    )
    owl = next(o for o in plan.options for leg in o.legs if leg.system == "Light RailLink")
    leg = next(leg for leg in owl.legs if leg.transit)
    # Boarded at Convention Center, a stop that is not a timepoint: 27:32, interpolated.
    assert leg.board_at == "Convention Center" and leg.depart == 27 * 60 + 32
    assert owl.moment.service_day == date(2026, 9, 30)
    out = transit.block(transit.choose(plan, owl.key), schedule)
    assert out["departure"]["departs_at"] == "2026-10-01T03:32:00-04:00"
    assert out["departure"]["departs"] == "3:32 am" and leg.service_day == date(2026, 9, 30)


def test_stops_that_are_not_timepoints_are_interpolated_not_dropped() -> None:
    rows = [(1, "A", 100, None), (2, "B", None, None), (3, "C", None, None), (4, "D", 400, None)]
    assert build.interpolated(rows) == [(1, "A", 100), (2, "B", 200), (3, "C", 300), (4, "D", 400)]
    by_distance = [(1, "A", 0, 0.0), (2, "B", None, 900.0), (3, "C", 100, 1000.0)]
    assert build.interpolated(by_distance)[1] == (2, "B", 90)
    # Untimed at either end: nothing to interpolate from, dropped.
    assert build.interpolated([(1, "A", None, None), (2, "B", 50, None)]) == [(2, "B", 50)]
    # The owl trip's blank middle stops keep it on the Light RailLink's one stop order.
    doc = doc_from()
    names = [s["name"] for s in doc["stops"]]
    light = [p for p in doc["patterns"] if names[p["stops"][0]] == "Camden Yards"]
    assert len(light) == 1 and len(light[0]["stops"]) == 5


def test_the_build_starts_yesterday_in_washington_whatever_the_hosts_zone() -> None:
    # 9 pm Eastern is already the next day in UTC: still yesterday's date in Washington.
    from datetime import UTC

    assert build.default_start(datetime(2026, 10, 30, 1, 0, tzinfo=UTC)) == date(2026, 10, 28)
    assert build.default_start(at(2026, 10, 29, 0, 30)) == date(2026, 10, 28)


def test_a_schedule_about_to_run_out_is_alerted(tmp_path) -> None:
    path = tmp_path / "transit-schedule.json"
    path.write_text(built(date(2026, 9, 28))[0])
    schedule = transit.load(path, date(2026, 10, 1))
    assert schedule.last_day == date(2026, 11, 11)
    assert transit.schedule_alert(path, date(2026, 10, 1)) is None
    assert "4 day(s) left" in transit.schedule_alert(path, date(2026, 11, 8))
    assert "ran out on 2026-11-11" in transit.schedule_alert(path, date(2026, 11, 20))
    assert transit.schedule_alert(tmp_path / "none.json") is None
    (tmp_path / "bad.json").write_text("{")
    assert transit.schedule_alert(tmp_path / "bad.json").startswith("transit: ")


def test_a_walk_of_a_few_yards_is_the_line_only_of_a_trip_with_no_ride() -> None:
    a, b = (-77.0, 38.9), (-77.00005, 38.9)  # about 4 m apart
    far = (-77.01, 38.9)
    legs = (
        transit.Leg(transit.WALK, 3.0, (a, b)),
        transit.Leg(transit.ENTER, 120.0),
        transit.Leg("metro", 600.0, (b, far)),
        transit.Leg(transit.EXIT, 120.0),
        transit.Leg(transit.WALK, 400.0, (far, (-77.02, 38.9))),
    )
    assert transit.line_m(legs[0]) < transit.MIN_LINE_M
    # A share bike after a few yards' walk: the line is the ride, which the router can route.
    dock = (-77.005, 38.9)
    shared = (legs[0], transit.Leg(transit.SHARE, 120.0, (b, dock)), *legs[1:])
    assert transit.Option("k", shared).ride == 1
    # A trip with no ride, started at the stop (Walk + 🚆🚌): its line is still its first walk,
    # however short, so the train after it is followed stop by stop and checked, and the last walk
    # is not the line (the release review's S1).
    assert transit.Option("k", legs).ride == 0
    tiny = (legs[0], legs[1], legs[2], legs[3], transit.Leg(transit.WALK, 3.0, (far, far)))
    assert transit.Option("k", tiny).ride == 0


def test_a_trip_with_stops_draws_its_line_in_its_first_trip_only() -> None:
    """Review of #907: a first leg walked a few yards and a later leg's share ride: the line is
    still the first leg's walk, never a ride after the stop."""
    a, b = (-77.0, 38.9), (-77.00005, 38.9)  # about 4 m
    far = (-77.01, 38.9)
    moment = transit.moments_of(datetime(2026, 11, 3, 12, 0, tzinfo=ZONE))[0]
    walked = transit.Plan(
        "bikeshare-transit",
        [transit.Option("w", (transit.Leg(transit.WALK, 3.0, (a, b)),), walk=True)],
        moment,
        [],
    )
    ridden = transit.Plan(
        "bikeshare-transit",
        [
            transit.Option(
                "r",
                (
                    transit.Leg(transit.TAKE, 60.0, (b, b)),
                    transit.Leg(transit.SHARE, 600.0, (b, far)),
                ),
            )
        ],
        moment,
        [],
    )
    joined = transit.joined([walked, ridden])
    assert joined.option.stops_at == (1,)
    assert joined.ride == 0
    assert joined.option.key == "w+r" and not joined.option.walk
    assert joined.legs[0].to == "stop 1"
    # Planned again from the first stop: the next is the plan's second.
    assert transit.joined([walked, ridden], 1).legs[0].to == "stop 2"


def test_the_blackout_list_has_july_4_every_year_and_dates_by_hand(tmp_path) -> None:
    assert transit.bike_blackout(date(2026, 7, 4))
    assert transit.bike_blackout(date(2031, 7, 4))
    assert transit.bike_blackout(date(2029, 1, 20))
    assert not transit.bike_blackout(date(2026, 7, 5))
    own = tmp_path / "blackouts.json"
    own.write_text(json.dumps({"dates": [{"date": "2027-03-28", "why": "peak bloom"}]}))
    assert transit.bike_blackout(date(2027, 3, 28), own)
    # An unreadable list flags nothing, rather than failing the plan.
    assert not transit.bike_blackout(date(2026, 7, 4), tmp_path / "missing.json")


# --- Own Bike + 🚆🚌 ---------------------------------------------------------------------------


def test_own_bike_lists_the_direct_ride_and_the_quickest_transit_trips(schedule) -> None:
    straight = Straight()
    plan = transit.plan_bike(
        schedule, CAPITOL_HILL, DOWNTOWN, at(2026, 9, 30, 8, 0), straight, 18.0
    )
    totals = [transit.minutes(o.total_s) for o in plan.options]
    assert totals == sorted(totals)
    assert sum(o.direct for o in plan.options) == 1
    assert len(plan.options) <= transit.TRANSIT_OPTIONS + 1
    assert straight.calls <= transit.MAX_ROUTER_CALLS
    metro = next(o for o in plan.options if not o.direct)
    assert [leg.mode for leg in metro.legs] == ["ride", "enter", "metro", "exit", "ride"]
    assert metro.legs[0].to == "Eastern Market" and metro.legs[2].to == "Federal Triangle"
    assert transit.label(metro, presets.BIKE_TRANSIT) == (
        "Ride, Metro to Federal Triangle (Orange Line), ride"
    )
    words = [leg.words(last=i == 4) for i, leg in enumerate(metro.legs)]
    assert words[1] == "About 4 min into the station by the elevator."
    assert words[2] == (
        "Board the Orange Line toward Metro Center (every 10 min, scheduled; about 5 min wait);"
        " ride 10 min to Federal Triangle."
    )
    assert words[4].endswith("min to your destination.")
    # Stop by stop (2026-11-02): every stop of the ride in order, boarding and alighting
    # included, timed from the first and ending at the ride's own time, and the way it runs.
    ride = metro.legs[2]
    names = [name for name, _point, _s in ride.stops]
    assert names[0] == "Eastern Market" and names[-1] == "Federal Triangle"
    assert len(names) >= 3
    times = [s for _name, _point, s in ride.stops]
    assert times[0] == 0 and times == sorted(times)
    assert abs(times[-1] - ride.seconds) < 1
    assert ride.toward == "Metro Center"
    assert [list(p) for _n, p, _s in ride.stops] == [list(p) for p in ride.coordinates]


def test_a_ride_to_the_last_stop_says_no_toward() -> None:
    leg = transit.Leg(
        transit.METRO,
        600.0,
        to="Metro Center",
        vehicle="the Orange Line",
        system="Metro",
        toward="Metro Center",
    )
    assert leg.words().startswith("Board the Orange Line (")


def _valhalla(seconds: float, a, b) -> dict:
    from test_route_api import encode_polyline6

    return {
        "trip": {
            "legs": [
                {"shape": encode_polyline6([tuple(a), tuple(b)]), "summary": {"time": seconds}}
            ]
        }
    }


def test_a_router_that_fails_after_the_first_call_still_gives_the_direct_ride(
    schedule, monkeypatch
) -> None:
    from core import routing

    calls = []

    def flaky(variant, endpoint, payload, deadline):
        calls.append(deadline)
        if len(calls) == 1:
            locs = payload["locations"]
            a, b = [locs[0]["lon"], locs[0]["lat"]], [locs[1]["lon"], locs[1]["lat"]]
            return _valhalla(777.0, a, b)
        raise (routing.RouterUnavailable if len(calls) % 2 else routing.DeadlineExceeded)("down")

    monkeypatch.setattr(routing, "_call", flaky)
    services = transit.RoutingServices(routing.clock() + 30, presets.BIKE_TRANSIT)
    plan = transit.plan_bike(
        schedule, CAPITOL_HILL, DOWNTOWN, at(2026, 9, 30, 8, 0), services, 18.0
    )
    # The direct ride was asked first, and has the router's own time.
    assert plan.direct is not None and plan.direct.total_s == 777.0
    # Every later call failed: the candidates were estimated, and transit is still offered.
    assert any(not o.direct for o in plan.options)
    assert 1 < len(calls) <= transit.MAX_ROUTER_CALLS
    # Each call was capped.
    assert all(d.per_call_s <= transit.CANDIDATE_CALL_S for d in calls)


def test_the_router_calls_stop_at_the_cap_and_the_budget(schedule, monkeypatch) -> None:
    from core import routing

    calls = []

    def slow(variant, endpoint, payload, deadline):
        calls.append(deadline)
        raise routing.RouterUnavailable("down")

    monkeypatch.setattr(routing, "_call", slow)
    capped = transit.RoutingServices(routing.clock() + 30, presets.BIKE_TRANSIT, max_calls=2)
    plan = transit.plan_bike(schedule, CAPITOL_HILL, DOWNTOWN, at(2026, 9, 30, 8, 0), capped, 18.0)
    assert len(calls) == 2 and capped.calls == 2
    # With no answer at all, the direct ride is estimated from the straight line, still offered.
    assert plan.direct is not None and plan.direct.legs[0].estimated
    calls.clear()
    spent = transit.RoutingServices(routing.clock() - 1, presets.BIKE_TRANSIT)
    transit.plan_bike(schedule, CAPITOL_HILL, DOWNTOWN, at(2026, 9, 30, 8, 0), spent, 18.0)
    assert calls == []


def test_own_bike_never_walks(schedule) -> None:
    for when in (at(2026, 9, 30, 8, 0), at(2026, 9, 30, 6, 20), at(2026, 10, 3, 10, 0)):
        for start, end in ((CAPITOL_HILL, DOWNTOWN), (NOMA, BALTIMORE), (LINCOLN_PARK, MALL)):
            plan = plan_bike(schedule, start, end, when)
            for option in plan.options:
                assert all(leg.mode not in (transit.WALK, transit.TAKE) for leg in option.legs)
                assert all(leg.bike for leg in transit_legs(option))
                assert len(transit_legs(option)) <= transit.MAX_LEGS


def _bus_rule(schedule, **rule) -> transit.Schedule:
    """The fixture's schedule with Metrobus under another bike rule."""
    systems = [replace(s, **rule) if s.id == "wmata-bus" else s for s in schedule.systems]
    return transit.Schedule(
        systems, schedule.stops, schedule.patterns, schedule.services, schedule.start, schedule.days
    )


def _systems_used(plan) -> list[list[str]]:
    return [[leg.system for leg in transit_legs(o)] for o in plan.options]


def test_a_bus_that_bars_bikes_is_walk_and_transits_and_never_a_bike_plans(schedule) -> None:
    # The owner, 2026-12-18: "there's options that don't require bikes, like walk plus transit";
    # Hagerstown's buses take no bike. Only a plan carrying a bike keeps to the bike rule.
    barred = _bus_rule(schedule, vehicle="none")
    when = at(2026, 9, 30, 8, 0)
    walked = transit.plan_walk_transit(barred, LINCOLN_PARK, DOWNTOWN, when, Straight())
    assert any("Metrobus" in used for used in _systems_used(walked))
    ridden = plan_bike(barred, LINCOLN_PARK, DOWNTOWN, when)
    assert ridden.options and not any("Metrobus" in used for used in _systems_used(ridden))
    # The same trip with the bus taking bikes rides it.
    assert any(
        "Metrobus" in used
        for used in _systems_used(plan_bike(schedule, LINCOLN_PARK, DOWNTOWN, when))
    )


def _ends(plan) -> set[str]:
    """Where a plan's transit legs board and alight, by stop name."""
    return {name for o in plan.options for leg in transit_legs(o) for name in _leg_ends(leg)}


def _leg_ends(leg) -> tuple[str, ...]:
    return (leg.stops[0][0], leg.stops[-1][0]) if leg.stops else ()


def _carried_ends(plan) -> set[str]:
    """The stops the trips that carry the bike use: one parked first may use any."""
    return _ends(replace(plan, options=[o for o in plan.options if not o.parked_at]))


def test_a_bike_plan_never_boards_or_alights_where_a_bike_may_not(schedule) -> None:
    # A stop a bike may not use (a low platform, a barred bus) is for walk + transit only: a plan
    # carrying the bike neither gets on nor off there, though its train may pass through.
    when = at(2026, 9, 30, 8, 0)
    tried = 0
    for start, end in ((LINCOLN_PARK, DOWNTOWN), (NOMA, MALL), (NOMA, BALTIMORE)):
        for name in sorted(_carried_ends(plan_bike(schedule, start, end, when))):
            barred = transit.Schedule(
                schedule.systems,
                [replace(s, bike=False) if s.name == name else s for s in schedule.stops],
                schedule.patterns,
                schedule.services,
                schedule.start,
                schedule.days,
            )
            assert name not in _carried_ends(plan_bike(barred, start, end, when)), name
            tried += 1
    assert tried >= 4


def test_walk_and_bikeshare_plans_still_board_where_a_bike_may_not(schedule) -> None:
    # The owner, 2026-12-20, of the T's low platforms (faded on the map, no bike): "They can be
    # routed with bikeshare or walk+transit though". Each stop these plans use, barred to bikes,
    # is still used; a plan carrying a bike leaves it (the test above).
    when = at(2026, 9, 30, 8, 0)
    tried = 0
    for start, end in ((LINCOLN_PARK, DOWNTOWN), (CAPITOL_HILL, DOWNTOWN)):
        for plan_of in (
            lambda s, a=start, b=end: transit.plan_walk_transit(s, a, b, when, Straight()),
            lambda s, a=start, b=end: transit.plan_bikeshare(s, a, b, when, Straight(), NO_DOCKS),
        ):
            used = _ends(plan_of(schedule))
            barred = transit.Schedule(
                schedule.systems,
                [replace(s, bike=False) if s.name in used else s for s in schedule.stops],
                schedule.patterns,
                schedule.services,
                schedule.start,
                schedule.days,
            )
            assert used and _ends(plan_of(barred)) == used
            tried += 1
    assert tried == 4


def test_a_bus_with_no_stated_rule_takes_a_bike_and_says_its_rule(schedule) -> None:
    # The owner, 2026-12-18: "It's very rare to have transit not include bikes".
    unclear = _bus_rule(schedule, unclear=True, rule="Ask the driver about bikes.")
    plan = plan_bike(unclear, LINCOLN_PARK, DOWNTOWN, at(2026, 9, 30, 8, 0))
    bused = next(o for o in plan.options if "Metrobus" in [leg.system for leg in transit_legs(o)])
    assert all(leg.bike for leg in transit_legs(bused))
    plan.chosen = plan.options.index(bused)
    assert "Metrobus: ask the driver about bikes." in transit.block(plan, unclear)["notes"]


def test_a_change_at_the_same_station(schedule) -> None:
    plan = plan_bike(schedule, NOMA, MALL, at(2026, 9, 30, 8, 0))
    changed = next(o for o in plan.options if len(transit_legs(o)) == 2)
    first, second = transit_legs(changed)
    assert (first.lines, first.to, second.lines, second.to, second.change) == (
        ("Red Line",),
        "Metro Center",
        ("Orange Line",),
        "Smithsonian",
        True,
    )
    assert second.words().startswith(
        "Change to the Orange Line toward Eastern Market (every 10 min, scheduled;"
    )


def test_dc_to_baltimore_takes_marc_with_the_bike(schedule) -> None:
    plan = plan_bike(schedule, NOMA, BALTIMORE, at(2026, 9, 30, 6, 20))
    best = plan.options[0]
    assert not best.direct
    assert [(leg.system, leg.lines) for leg in transit_legs(best)] == [("MARC", ("Penn Line",))]
    out = transit.block(plan, schedule)
    assert out["credits"] == ["MDOT MTA GTFS (scheduled times)"]
    assert any(
        n == "MARC: bring two bungee cords; ride in a car marked for bikes." for n in out["notes"]
    )
    assert transit.SCHEDULED_WORDS in out["notes"]
    # Each note's kind, so the app never reads a sentence to know what it is about.
    kinds = dict(zip(out["notes"], out["note_kinds"], strict=True))
    assert kinds["MARC: bring two bungee cords; ride in a car marked for bikes."] == "rule"
    assert kinds[transit.SCHEDULED_WORDS] == "times"
    # Each rule is said once, however many legs ride that system.
    assert len(out["notes"]) == len(set(out["notes"]))
    # Light RailLink takes a bike in the weekday rush too (the owner, 2026-10-12: "you can use
    # it unless it's too crowded to do so").
    assert "Light RailLink: no bikes on board at this time." not in out["notes"]


def test_a_spanish_plan_says_its_panel_in_spanish(schedule) -> None:
    """The 2026-10-29 review: the summary, the option rows and the comparison too, not only
    the steps. The notes the app says itself (SCHEDULED_WORDS) stay as the app looks for them."""
    from routemaker import lang

    with lang.speaking("es"):
        plan = plan_bike(schedule, NOMA, BALTIMORE, at(2026, 9, 30, 6, 20))
        out = transit.block(plan, schedule)
    assert out["summary"].startswith("Unos ") and "de puerta a puerta" in out["summary"]
    rows = [o["label"] for o in out["options"]]
    assert "En bicicleta todo el camino" in rows
    assert any("MARC hasta " in row for row in rows)
    assert out["comparison"] is None or "todo el camino" in out["comparison"]
    assert transit.SCHEDULED_WORDS in out["notes"]
    # English is as it was.
    english = transit.block(plan_bike(schedule, NOMA, BALTIMORE, at(2026, 9, 30, 6, 20)), schedule)
    assert "Ride the whole way" in [o["label"] for o in english["options"]]
    assert english["summary"].endswith("min door to door, scheduled.")


def test_the_light_rail_takes_a_bike_at_rush_hour_and_outside_it(schedule) -> None:
    light_rail = next(
        p for p in schedule.patterns if schedule.systems[p.system].name == "Light RailLink"
    )
    rush = transit._Day(schedule, transit.moment_of(at(2026, 9, 30, 7, 30)), True)
    assert rush.moment.rush(7 * 60 + 30) and rush.boards(light_rail, 7 * 60 + 30, 1)
    plan = plan_bike(schedule, NOMA, BALTIMORE, at(2026, 10, 3, 10, 0))
    assert any(
        [leg.system for leg in transit_legs(o)] == ["MARC", "Light RailLink"] for o in plan.options
    )


# --- VRE --------------------------------------------------------------------------------------

# Old Town Alexandria, by VRE's Alexandria station; the Metro of the fixture does not reach it.
OLD_TOWN = [-77.0590, 38.8060]


@pytest.fixture(scope="module")
def vre_schedule():
    doc, _report = build.build({**FEEDS, "vre": DATA / "vre"}, date(2026, 9, 28))
    return transit.parse(doc)


def test_vre_is_built_with_every_train_and_station_taking_a_bike(vre_schedule) -> None:
    vre = next(s for s in vre_schedule.systems if s.id == "vre")
    assert (vre.name, vre.mode, vre.vehicle) == ("VRE", "rail", "all")
    assert vre.source == "https://www.vre.org/about/onboard-policies/"
    stations = [s for s in vre_schedule.stops if vre_schedule.systems[s.system] is vre]
    assert "Union Station VRE" in {s.name for s in stations} and all(s.bike for s in stations)
    # Named by the long name, not the code (systems.json `route_name` long).
    routes = {p.route for p in vre_schedule.patterns if vre_schedule.systems[p.system] is vre}
    assert routes == {"Fredericksburg Line", "Manassas Line"}


def test_a_weekday_vre_trip_plans_with_the_bike_and_says_the_rule_once(
    vre_schedule, monkeypatch
) -> None:
    plan = plan_bike(vre_schedule, OLD_TOWN, NOMA, at(2026, 9, 30, 6, 0))
    best = plan.options[0]
    [train] = transit_legs(best)
    assert (train.system, train.taken) == ("VRE", "Manassas Line")
    # The next one is the other line's, on the same tracks: named, and both make the ride.
    assert train.lines == ("Manassas Line", "Fredericksburg Line")
    assert train.after_line == "Fredericksburg Line"
    out = transit.block(plan, vre_schedule)
    assert out["credits"] == ["VRE GTFS (scheduled times)"]
    # Its row's legs name VRE and the line, for the mark "🚆Manassas" (lib/transitMarks.ts).
    row = next(o for o in out["options"] if o["key"] == best.key)
    assert [(leg["mode"], leg["system"], leg["lines"]) for leg in row["legs"]][1] == (
        "rail",
        "VRE",
        ["Manassas Line"],
    )
    assert any(
        step["text"].startswith("Board the VRE Manassas Line at 6:10 am scheduled from Alexandria")
        for step in out["steps"]
    )
    rule = "VRE: board last; bungee it to a car's south-end bench."
    assert out["notes"].count(rule) == 1
    # A change of line that gets there 20 min later is no longer among the trips listed: each
    # change with the bike costs the ranking (`transit.CHANGE_PENALTY_S`, 2026-12-10).
    assert all([x.system for x in transit_legs(o)] != ["VRE", "VRE"] for o in plan.options)
    # Two VRE legs (a change of line) still say the rule once: planned without that charge.
    monkeypatch.setattr(transit, "CHANGE_PENALTY_S", 0.0)
    plan = plan_bike(vre_schedule, OLD_TOWN, NOMA, at(2026, 9, 30, 6, 0))
    twice = next(o for o in plan.options if [x.system for x in transit_legs(o)] == ["VRE", "VRE"])
    assert transit.block(transit.choose(plan, twice.key), vre_schedule)["notes"].count(rule) == 1


def test_vre_runs_weekdays_only_and_says_so_at_weekends(vre_schedule) -> None:
    saturday = plan_bike(vre_schedule, OLD_TOWN, NOMA, at(2026, 10, 3, 10, 0))
    assert "VRE Fredericksburg Line: no weekend service." in saturday.notes
    assert "VRE Manassas Line: no weekend service." in saturday.notes
    assert not any(leg.system == "VRE" for o in saturday.options for leg in o.legs)
    closed = transit.closed_stations(vre_schedule, transit.moment_of(at(2026, 10, 3, 12, 0)))
    vre = [c for c in closed if c.system.id == "vre"]
    assert "Alexandria" in {c.stop.name for c in vre}
    assert {c.reason for c in vre} == {"no VRE weekend service"}


def test_a_line_with_weekend_trains_only_elsewhere_is_not_said_to_have_none(vre_schedule) -> None:
    # NJ TRANSIT's Raritan Valley Line runs at weekends, but not to New York.
    when = at(2026, 10, 3, 10, 0)
    vre = next(s.index for s in vre_schedule.systems if s.id == "vre")
    patterns = vre_schedule.patterns
    manassas = next(p for p in patterns if (p.system, p.route) == (vre, "Manassas Line"))
    today = next(iter(transit.running_services(vre_schedule, transit.moment_of(when))))
    far = replace(
        manassas,
        index=len(patterns),
        stops=manassas.stops[:2],
        trips={today: next(iter(manassas.trips.values()))},
    )
    names = {vre_schedule.stops[i].name for i in far.stops}
    assert not names & {"Alexandria", "L'Enfant", "Union Station VRE"}
    schedule = replace(vre_schedule, patterns=[*patterns, far])

    notes = plan_bike(schedule, OLD_TOWN, NOMA, when).notes
    assert "VRE Fredericksburg Line: no weekend service." in notes
    assert not any("Manassas" in note for note in notes)


def test_a_vre_station_says_its_next_train_each_way_and_none_at_weekends(vre_schedule) -> None:
    alexandria = [-77.0618, 38.8064]
    weekday = [
        t
        for t in transit.station_times(vre_schedule, alexandria, at(2026, 9, 30, 6, 0))
        if t.system.id == "vre"
    ]
    assert {t.route for t in weekday} == {"Fredericksburg Line", "Manassas Line"}
    assert all(t.kind in ("next", "none") for t in weekday)
    assert any(t.kind == "next" and t.depart is not None and t.toward for t in weekday)
    saturday = [
        (t.route, t.kind, t.today)
        for t in transit.station_times(vre_schedule, alexandria, at(2026, 10, 3, 12, 0))
        if t.system.id == "vre"
    ]
    assert sorted(saturday) == [
        ("Fredericksburg Line", "none", False),
        ("Manassas Line", "none", False),
    ]


def test_a_line_that_does_not_run_at_weekends_drops_out_and_is_said_plainly(schedule) -> None:
    saturday = plan_bike(schedule, NOMA, BALTIMORE, at(2026, 10, 3, 10, 0))
    assert "MARC Camden Line: no weekend service." in saturday.notes
    assert transit.note_kind("MARC Camden Line: no weekend service.", saturday, {}) == "idle"
    # No bikes on a train that runs is a warning only on a trip that takes that line.
    no_bikes = "MARC Penn Line: no bikes on board at this time."
    penn = next(o for o in saturday.options if any("Penn Line" in g.lines for g in o.legs))
    assert transit.note_kind(no_bikes, transit.choose(saturday, penn.key), {}) == "warning"
    assert transit.note_kind(no_bikes, transit.choose(saturday, "direct"), {}) == "idle"
    camden = "MARC Camden Line: no bikes on board at this time."
    assert transit.note_kind(camden, transit.choose(saturday, penn.key), {}) == "idle"
    assert not any("Camden Line" in leg.lines for o in saturday.options for leg in o.legs)
    # On a weekday the Camden Line runs, but from Washington only in the evening.
    weekday = plan_bike(schedule, NOMA, BALTIMORE, at(2026, 9, 30, 12, 0))
    assert "MARC Camden Line: no service at this time." in weekday.notes


def test_a_holiday_runs_each_systems_holiday_timetable() -> None:
    schedule = schedule_from(date(2026, 11, 20))
    plan = plan_bike(schedule, NOMA, BALTIMORE, at(2026, 11, 26, 8, 30))
    assert "MARC Camden Line: no holiday service." in plan.notes
    # MARC's weekend timetable runs (the 9:00 from Washington); Metro has no service at all.
    marc = next(o for o in plan.options if not o.direct)
    assert [leg.depart for leg in transit_legs(marc)] == [9 * 60]
    assert not any(leg.system == "Metro" for o in plan.options for leg in o.legs)
    assert transit.HOLIDAY_WORDS in transit.block(plan, schedule)["notes"]


def test_a_planned_shutdown_closes_metro_for_the_day(schedule) -> None:
    plan = plan_bike(schedule, CAPITOL_HILL, DOWNTOWN, at(2026, 10, 17, 12, 0))
    assert [o.direct for o in plan.options] == [True]
    assert transit.NO_TRANSIT_WORDS in plan.notes
    closed = transit.closed_stations(schedule, transit.moment_of(at(2026, 10, 17, 12, 0)))
    metro = [c for c in closed if c.system.id == "wmata-rail"]
    assert {c.stop.name for c in metro} >= {"Eastern Market", "Union Station", "Metro Center"}
    assert {c.reason for c in metro} == {"no Metro weekend service"}


def test_a_station_closed_for_the_day_is_one_with_no_service_at_all_that_day(schedule) -> None:
    saturday = transit.closed_stations(schedule, transit.moment_of(at(2026, 10, 3, 12, 0)))
    assert [(c.stop.name, c.reason) for c in saturday] == [
        ("Camden Station", "no MARC weekend service"),
        ("College Park", "no MARC weekend service"),
    ]
    # Out of its hours on a day it runs is not closed: Camden Station on a weekday evening.
    assert transit.closed_stations(schedule, transit.moment_of(at(2026, 9, 30, 22, 30))) == []
    # Sunday: no Metro in this fixture at all.
    sunday = transit.closed_stations(schedule, transit.moment_of(at(2026, 10, 4, 12, 0)))
    assert "Eastern Market" in {c.stop.name for c in sunday}


def test_a_station_whose_trains_start_weeks_from_now_is_not_closed_today(schedule) -> None:
    """A timetable can list a new station long before it opens; one closed for some days is said."""
    noon = transit.moment_of(at(2026, 10, 7, 12, 0))
    offset = (noon.service_day - schedule.start).days
    camden = {s.index for s in schedule.stops if s.name == "Camden Station"}
    own = {i for p in schedule.patterns if camden & set(p.stops) for i in p.trips}

    def closed(first_offset: int) -> set[str]:
        services = [
            "".join(b if i not in own or n >= first_offset else "0" for n, b in enumerate(bits))
            for i, bits in enumerate(schedule.services)
        ]
        later = replace(schedule, services=services)
        return {c.stop.name for c in transit.closed_stations(later, noon)}

    assert "Camden Station" in closed(offset + 7)
    assert "Camden Station" not in closed(offset + transit.STATION_IN_USE_DAYS + 1)


def test_after_midnight_a_station_that_runs_on_the_new_date_is_not_closed(schedule) -> None:
    # 1 am Monday is still Sunday's service day, when MARC's Camden Line and (in this fixture)
    # Metro do not run; but both run on Monday, so no station is closed: its card gives
    # Monday's first train instead.
    night = transit.moment_of(at(2026, 10, 5, 1, 0))
    assert night.service_day == date(2026, 10, 4)
    assert transit.closed_stations(schedule, night) == []
    camden = next(s for s in schedule.stops if s.name == "Camden Station")
    first = [
        (t.kind, t.service_day)
        for t in transit.station_times(schedule, list(camden.point), at(2026, 10, 5, 1, 0))
        if t.route == "Camden Line"
    ]
    assert first == [("next", date(2026, 10, 5))]
    # Before midnight it is closed, and 1 am Sunday (Saturday's service day, no MARC on Sunday
    # either) it still is.
    sunday_night = transit.closed_stations(schedule, transit.moment_of(at(2026, 10, 4, 23, 30)))
    assert "Eastern Market" in {c.stop.name for c in sunday_night}
    saturday_night = transit.closed_stations(schedule, transit.moment_of(at(2026, 10, 4, 1, 0)))
    assert "Camden Station" in {c.stop.name for c in saturday_night}
    # A plan at 1 am still waits for the trains' actual times: nothing runs until the morning.
    plan = plan_bike(schedule, NOMA, BALTIMORE, at(2026, 10, 5, 1, 0))
    assert [o.direct for o in plan.options] == [True]
    # Its notes say the lines that run on Monday are out of their hours, not "no weekend
    # service"; at 1 am Sunday they still are "no weekend service".
    assert "MARC Camden Line: no service at this time." in plan.notes
    assert not any("weekend" in note for note in plan.notes)
    sunday = plan_bike(schedule, NOMA, BALTIMORE, at(2026, 10, 4, 1, 0))
    assert "MARC Camden Line: no weekend service." in sunday.notes


# --- A station's times, for its card on the map (the owner, 2026-10-12) ---------------------

UNION_STATION = [-77.0063, 38.8971]
PENN_STATION = [-76.6157, 39.3075]


def times_at(schedule, point, when) -> list[tuple]:
    return [
        (t.system.name, t.route, t.kind, t.every_min, t.toward, t.depart, t.today)
        for t in transit.station_times(schedule, point, when)
    ]


def test_a_station_says_each_frequent_lines_interval_and_each_commuter_lines_next_train_each_way(
    schedule,
) -> None:
    # Wednesday 8 am at Union Station: Red every 6 min (frequencies.txt), and MARC's next trains
    # leaving it (Union Station is the terminal: one way each). Only the nearest stop of each
    # system counts, so the bus bay beside it is not one.
    assert times_at(schedule, UNION_STATION, at(2026, 9, 30, 8, 0)) == [
        ("Metro", "Red Line", "every", 6, None, None, True),
        ("MARC", "Camden Line", "next", None, "Camden Station", 16 * 60 + 30, True),
        ("MARC", "Penn Line", "next", None, "Baltimore Penn Station", 8 * 60, True),
    ]
    # Baltimore Penn Station: the Penn Line toward Washington, and Light RailLink every 15 min.
    assert times_at(schedule, PENN_STATION, at(2026, 9, 30, 17, 30)) == [
        ("MARC", "Penn Line", "next", None, "Union Station MARC", 18 * 60, True),
        ("Light RailLink", "Light RailLink", "every", 15, None, None, True),
    ]


def _mta_style_marc(path: Path) -> Path:
    """A MARC feed written as MDOT MTA writes it: every route's short name "MARC" and its long
    name "PENN - WASHINGTON", each station once per way with no parent ("PENN STATION MARC sb"
    and "... nb", 6 m apart), and the Brunswick Line the longest. Saturday trains: the Penn Line
    from Baltimore to Washington at 18:00, on to Martin Airport at 22:34; Brunswick at 17:00."""

    def write(name: str, rows: list[str]) -> None:
        (path / name).write_text("\n".join(rows) + "\n")

    path.mkdir()
    write(
        "calendar.txt",
        [
            "service_id,monday,tuesday,wednesday,thursday,friday,saturday,sunday,start_date,end_date",
            "SA,0,0,0,0,0,1,0,20260901,20271231",
        ],
    )
    write("calendar_dates.txt", ["service_id,date,exception_type"])
    write(
        "routes.txt",
        [
            "route_id,route_short_name,route_long_name,route_type",
            "11704,MARC,BRUNSWICK - WASHINGTON,2",
            "11705,MARC,PENN - WASHINGTON,2",
        ],
    )
    write(
        "stops.txt",
        [
            "stop_id,stop_name,stop_lat,stop_lon,location_type,parent_station",
            "U,UNION STATION MARC Washington,38.899036,-77.006795,,",
            "PS,PENN STATION MARC sb,39.307198,-76.615715,,",
            "PN,PENN STATION MARC nb,39.307223,-76.615769,,",
            "MN,MARTIN AIRPORT MARC nb,39.338478,-76.419377,,",
            "RW,ROCKVILLE MARC wb,39.084,-77.146,,",
            "FW,FREDERICK MARC wb,39.411,-77.410,,",
            "MW,MARTINSBURG W VA MARC,39.458534,-77.960739,,",
        ],
    )
    write(
        "trips.txt",
        [
            "route_id,service_id,trip_id,direction_id",
            "11705,SA,S1,0",
            "11705,SA,N1,1",
            "11704,SA,B1,1",
        ],
    )
    write(
        "stop_times.txt",
        [
            "trip_id,arrival_time,departure_time,stop_id,stop_sequence",
            "S1,18:00:00,18:00:00,PS,1",
            "S1,19:00:00,19:00:00,U,2",
            "N1,22:34:00,22:34:00,PN,1",
            "N1,23:00:00,23:00:00,MN,2",
            "B1,17:00:00,17:00:00,U,1",
            "B1,17:40:00,17:40:00,RW,2",
            "B1,18:30:00,18:30:00,FW,3",
            "B1,19:40:00,19:40:00,MW,4",
        ],
    )
    return path


def test_a_marc_station_listed_once_per_way_says_its_next_train_each_way(
    tmp_path, monkeypatch
) -> None:
    """Stephen, 2026-10-24, Baltimore Penn Station on a Saturday at 5:39 pm: the card said only
    the train to Martin Airport. Both ways are said, named as a rider says them."""
    feed = _mta_style_marc(tmp_path / "marc")
    saturday = at(2026, 10, 24, 17, 39)
    expected = [
        ("MARC", "Penn Line", "next", None, "Martin Airport MARC", 22 * 60 + 34, True),
        ("MARC", "Penn Line", "next", None, "Union Station MARC", 18 * 60, True),
    ]
    built_doc, _report = build.build({"marc": feed}, date(2026, 10, 20))
    marc = transit.parse(built_doc)
    # One station for both platforms, named without its way; the line named from its long name.
    assert [s.name for s in marc.stops if "Penn" in s.name] == ["Penn Station MARC"]
    assert {p.route for p in marc.patterns} == {"Penn Line", "Brunswick Line"}
    for point in ([-76.615715, 39.307198], [-76.615769, 39.307223], PENN_STATION):
        assert times_at(marc, point, saturday) == expected

    # A file built before the platforms were joined (the one installed on 2026-10-24): the card
    # reads every platform of the station, and each line's ways against its own trains here.
    monkeypatch.setattr(build, "PLATFORM_M", 0.0)
    monkeypatch.setattr(
        build, "route_names", lambda feed, metro, **_kw: {"11704": "MARC", "11705": "MARC"}
    )
    old_doc, _report = build.build({"marc": feed}, date(2026, 10, 20))
    old = transit.parse(old_doc)
    assert len([s for s in old.stops if "Penn" in s.name]) == 2
    assert [
        (t.kind, t.toward, t.depart) for t in transit.station_times(old, PENN_STATION, saturday)
    ] == [(kind, toward, depart) for _s, _r, kind, _e, toward, depart, _t in expected]


def test_a_rail_stops_name_is_said_as_a_rider_says_it() -> None:
    assert transit.station_name("PENN STATION MARC nb", "MARC") == "Penn Station MARC"
    assert transit.station_name("UNION STATION MARC Washington", "MARC") == "Union Station MARC"
    assert transit.station_name("BWI RAIL STATION MARC sb", "MARC") == "BWI Rail Station MARC"
    assert transit.station_name("POINT OF ROCKS MARC eb", "MARC") == "Point of Rocks MARC"
    assert transit.station_name("HARPERS FERRY W VA MARC wb", "MARC") == "Harpers Ferry W VA MARC"
    assert transit.station_name("Baltimore Penn Station", "MARC") == "Baltimore Penn Station"
    assert transit.station_name("Union Station VRE", "VRE") == "Union Station VRE"
    assert transit.station_name("CROMWELL STATION/GLEN BURNIE", "Light RailLink") == (
        "CROMWELL STATION/GLEN BURNIE"
    )


def test_a_station_says_plainly_when_no_more_trains_run_today(schedule) -> None:
    late = times_at(schedule, UNION_STATION, at(2026, 9, 30, 23, 30))
    assert ("MARC", "Penn Line", "none", None, "Baltimore Penn Station", None, True) in late
    assert all(kind == "none" and today for _s, _r, kind, *_x, today in late)
    # A Saturday: the Camden Line does not run at all (one line for both ways), the Penn Line does.
    saturday = times_at(schedule, UNION_STATION, at(2026, 10, 3, 12, 0))
    assert ("MARC", "Camden Line", "none", None, None, None, False) in saturday
    assert ("MARC", "Penn Line", "next", None, "Baltimore Penn Station", 13 * 60, True) in saturday
    # Far from every station, and beyond the installed window: nothing.
    assert transit.station_times(schedule, [-77.5, 38.5], at(2026, 9, 30, 8, 0)) == []
    assert transit.station_times(schedule, UNION_STATION, at(2027, 9, 30, 8, 0)) == []


def test_typical_metro_at_a_station_is_its_interval_or_before_opening_its_first_trains() -> None:
    typical = without_metro_gtfs()
    morning = times_at(typical, UNION_STATION, at(2026, 9, 30, 8, 0))
    red = [t for t in morning if t[0] == "Metro"]
    assert len(red) == 1 and red[0][:3] == ("Metro", "Red Line", "every") and 3 <= red[0][3] <= 8
    # 3:30 am, before Metro opens: the first train each way, by its terminal.
    early = [t for t in times_at(typical, UNION_STATION, at(2026, 9, 30, 3, 30)) if t[0] == "Metro"]
    assert {t[4] for t in early} == {"Glenmont", "Shady Grove"}
    assert all(t[2] == "next" and 5 * 60 <= t[5] < 6 * 60 for t in early)


def test_an_interval_needs_three_trains_and_fewer_are_said_one_by_one() -> None:
    assert transit._every_min([600.0, 610.0]) is None
    assert transit._every_min([600.0, 610.0, 620.0]) == 10
    # Three, but the third more than an hour after the first: not an interval.
    assert transit._every_min([600.0, 610.0, 661.0]) is None


def test_after_midnight_a_finished_line_gives_the_new_days_first_train(schedule) -> None:
    # Thursday 1:30 am is Wednesday's service day, and nothing more runs on it: not "no more
    # trains today", but the first train of Thursday morning, on Thursday's service day.
    night = transit.station_times(schedule, UNION_STATION, at(2026, 10, 1, 1, 30))
    penn = next(t for t in night if t.route == "Penn Line")
    assert (penn.kind, penn.toward, penn.service_day) == (
        "next",
        "Baltimore Penn Station",
        date(2026, 10, 1),
    )
    assert transit.clock(penn.depart, penn.service_day) == "6:00 am"
    # At 11:30 pm, the same service day, it is still "no more trains today".
    late = transit.station_times(schedule, UNION_STATION, at(2026, 9, 30, 23, 30))
    assert all(t.kind == "none" and t.service_day is None for t in late)


def test_the_night_the_clocks_go_back_says_the_times_the_station_clock_shows() -> None:
    typical = without_metro_gtfs(date(2026, 10, 26))
    # 1:30 am EDT on Sunday 2026-11-01: Saturday's trains still run (to 26:00, 1 am EST).
    before = [
        t
        for t in transit.station_times(
            typical, UNION_STATION, datetime(2026, 11, 1, 1, 30, tzinfo=ZONE)
        )
        if t.system.name == "Metro"
    ]
    assert [t.kind for t in before] == ["every"]
    # 1:30 am EST, an hour later: closed, and Sunday's first trains at the time the clock says.
    after = [
        t
        for t in transit.station_times(
            typical, UNION_STATION, datetime(2026, 11, 1, 1, 30, fold=1, tzinfo=ZONE)
        )
        if t.system.name == "Metro"
    ]
    assert {t.kind for t in after} == {"next"} and {t.service_day for t in after} == {
        date(2026, 11, 1)
    }
    assert {transit.clock(t.depart, t.service_day) for t in after} == {"6:22 am", "6:38 am"}


def _branch_schedule(first: int = 13 * 60) -> transit.Schedule:
    """One commuter route along a line, A-B-C-D, with a short turn each way (B-C, C-A; its run
    times slower in the evening rush than in the midday), weekday service only; the first train
    toward Delta leaves Alpha at `first`, the second at 16:00."""
    system = transit.System(
        0, "test-rail", "MARC", transit.RAIL, "the MARC {route}", "", True, "all", "", ""
    )
    names = ["Alpha", "Bravo", "Charlie", "Delta"]
    stops = [
        transit.Stop(
            i,
            name,
            (-77.0 + 0.05 * i, 39.0),
            (-77.0 + 0.05 * i, 39.0),
            True,
            ((-77.0 + 0.05 * i, 39.0),),
            0,
            True,
        )
        for i, name in enumerate(names)
    ]
    midday = 2
    evening = 3

    def runs(cumulative, slow):
        return tuple(
            tuple(c * 2 for c in cumulative) if band == evening and slow else tuple(cumulative)
            for band in range(len(transit.BANDS))
        )

    def trips(*minutes):
        return {0: tuple(m * 2 + 1 for m in minutes)}

    assert transit.BANDS[midday][2] == "midday"
    patterns = [
        transit.Pattern(
            0,
            0,
            "Penn Line",
            (0, 1, 2, 3),
            runs((0, 600, 1200, 1800), True),
            trips(first, 16 * 60),
        ),
        transit.Pattern(1, 0, "Penn Line", (1, 2), runs((0, 600), False), trips(14 * 60 + 5)),
        transit.Pattern(
            2, 0, "Penn Line", (3, 2, 1, 0), runs((0, 600, 1200, 1800), False), trips(14 * 60 + 30)
        ),
        transit.Pattern(
            3, 0, "Penn Line", (2, 1, 0), runs((0, 600, 1200), False), trips(14 * 60 + 20)
        ),
    ]
    days = 14
    return transit.Schedule([system], stops, patterns, ["1" * days], date(2026, 9, 28), days)


def _two_bus_routes(*routes: tuple[str, float, int]) -> transit.Schedule:
    """Bus routes from stop A to stop B, each (route, ride minutes, first departure minute),
    every 12 minutes all day."""
    bus = transit.System(
        0, "wmata-bus", "Metrobus", transit.BUS, "bus {route}", "", False, "all", "", ""
    )
    a = transit.Stop(0, "A", (-77.03, 38.90), (-77.03, 38.90), True, ((-77.03, 38.90),), 0, False)
    b = transit.Stop(1, "B", (-77.03, 38.95), (-77.03, 38.95), True, ((-77.03, 38.95),), 0, False)
    patterns = [
        transit.Pattern(
            index,
            0,
            route,
            (0, 1),
            tuple((0, ride * 60) for _band in transit.BANDS),
            {0: tuple(m * 2 + 1 for m in range(first, 24 * 60, 12))},
        )
        for index, (route, ride, first) in enumerate(routes)
    ]
    return transit.Schedule([bus], [a, b], patterns, ["1" * 10], date(2026, 11, 1), 10)


def _hop_a_to_b(schedule: transit.Schedule) -> transit.Hop:
    moment = transit.moment_of(datetime(2026, 11, 4, 12, 0, tzinfo=ZONE))
    return transit._Day(schedule, moment, bike=False).reach(0, moment.minute)[1]


def test_a_frequent_stop_times_the_bus_a_rider_would_take_not_the_quickest_routes_ride():
    """Hunt M3: a local (S2, 30 min) and a limited (S9, 12 min) every 12 min each, 6 min apart,
    were merged into "every 6 min" with the S9's ride: 3 + 12 = 15 min, quicker than either bus.
    Waiting for the S9 is the quickest strategy (6 + 12 = 18 min); boarding whichever comes
    first is about 3 + 21."""
    both = _hop_a_to_b(_two_bus_routes(("S2", 30, 6 * 60), ("S9", 12, 6 * 60 + 6)))
    assert both.routes == ("S9",) and both.every == 12.0
    assert (both.wait_s / 60, both.ride_s / 60) == (6.0, 12.0)
    # Where the local is no slower, a rider boards the first to come: one service, every 6 min.
    alike = _hop_a_to_b(_two_bus_routes(("S2", 13, 6 * 60), ("S9", 12, 6 * 60 + 6)))
    assert alike.routes == ("S2", "S9") and alike.every == 6.0
    assert alike.wait_s / 60 == 3.0 and alike.ride_s / 60 == pytest.approx(12.5)
    # A route only a little quicker: boarding the first to come (3 + 14, the rides' mean) beats
    # waiting for the S9 (6 + 12).
    close = _hop_a_to_b(_two_bus_routes(("S2", 16, 6 * 60), ("S9", 12, 6 * 60 + 6)))
    assert close.routes == ("S2", "S9") and close.total_s / 60 == pytest.approx(3 + 14)


def test_a_short_turn_heads_the_way_its_route_does_and_each_departure_takes_its_own_run_times():
    branch = _branch_schedule()
    bravo = list(branch.stops[1].point)
    found = transit.station_times(branch, bravo, at(2026, 9, 30, 14, 0))
    # Two ways, not one per pattern: the short turn to Charlie is the next train toward Delta's
    # end (14:05), and toward Alpha the short turn from Charlie (it reaches Bravo at 14:30)
    # beats the 14:30 from Delta, which reaches Bravo at 14:50.
    assert [(t.kind, t.toward, t.depart) for t in found] == [
        ("next", "Charlie", 14 * 60 + 5),
        ("next", "Alpha", 14 * 60 + 30),
    ]
    # At 14:06 the next toward Delta is the 16:00, which reaches Bravo by the evening rush's
    # run times (20 min), not the midday's the request was made in (10 min).
    later = transit.station_times(branch, bravo, at(2026, 9, 30, 14, 6))
    assert (later[0].toward, later[0].depart) == ("Delta", 16 * 60 + 20)


def test_a_commuter_lines_timetable_is_the_rest_of_its_trains_today_each_way_by_last_stop():
    """The owner, 2026-12-19: "Add the timetables ... for the commuter rail stops"."""
    branch = _branch_schedule()
    bravo = list(branch.stops[1].point)
    found = transit.station_times(branch, bravo, at(2026, 9, 30, 14, 0), timetable=True)
    # Toward Delta: the short turn to Charlie, then the 16:00 (at Bravo 16:20 by the evening's
    # run times); toward Alpha: Charlie's short turn, then Delta's train. Each its own last stop.
    assert [t.departures for t in found] == [
        ((14 * 60 + 5, "Charlie"), (16 * 60 + 20, "Delta")),
        ((14 * 60 + 30, "Alpha"), (14 * 60 + 50, "Alpha")),
    ]
    # Later, only what is left.
    later = transit.station_times(branch, bravo, at(2026, 9, 30, 14, 40), timetable=True)
    assert [t.departures for t in later] == [
        ((16 * 60 + 20, "Delta"),),
        ((14 * 60 + 50, "Alpha"),),
    ]


def test_a_frequent_line_has_no_timetable_and_after_midnight_it_is_the_new_days(schedule):
    asked = at(2026, 9, 30, 8, 0)
    # Built only when asked for.
    assert all(t.departures == () for t in transit.station_times(schedule, UNION_STATION, asked))
    morning = transit.station_times(schedule, UNION_STATION, asked, timetable=True)
    red, camden, penn = morning
    assert red.kind == "every" and red.departures == ()
    assert [m for m, _t in camden.departures] == [16 * 60 + 30, 17 * 60 + 10, 17 * 60 + 50]
    assert penn.departures[0] == (8 * 60, "Baltimore Penn Station")
    assert [m for m, _t in penn.departures] == sorted({m for m, _t in penn.departures})
    # Before Metro opens its next trains are said, but its timetable is not a commuter line's.
    night = transit.station_times(schedule, UNION_STATION, at(2026, 10, 1, 1, 30), timetable=True)
    assert [(t.route, t.kind, bool(t.departures)) for t in night] == [
        ("Red Line", "next", False),
        ("Camden Line", "next", True),
        ("Penn Line", "next", True),
    ]
    assert night[2].service_day == date(2026, 10, 1) and night[2].departures[0][0] == 6 * 60


def test_the_planner_and_the_station_card_time_a_train_alike_across_a_band_edge() -> None:
    # The 2:50 pm from Alpha runs on midday times (10 min to Bravo): it leaves Bravo at 3:00,
    # though a request at 3:01 is in the evening rush (20 min). Neither the planner nor the card
    # offers it at 3:01; both offer the 4:00 pm (by the evening's times, at Bravo 4:20).
    branch = _branch_schedule(first=14 * 60 + 50)
    pattern = branch.patterns[0]
    card = sorted(transit._departures_at(branch.active(date(2026, 9, 30)), pattern, 1))
    assert card == [15 * 60, 16 * 60 + 20]
    for minute in range(14 * 60 + 45, 16 * 60 + 25):
        moment = transit.moment_of(at(2026, 9, 30, minute // 60, minute % 60))
        planner = transit._Day(branch, moment, bike=False).departures(pattern, 1, moment.minute)
        assert planner == [t for t in card if t >= moment.minute], minute
    bravo = list(branch.stops[1].point)
    found = transit.station_times(branch, bravo, at(2026, 9, 30, 15, 1))
    assert ("Delta", 16 * 60 + 20) in [(t.toward, t.depart) for t in found]
    # Down the line too: the planner's arrival at Charlie and Delta is when the card's timing
    # has that train there. The 2:50 pm boards Bravo at 3:00 (an evening-rush minute) yet rides
    # on midday times: at Charlie 3:10 and Delta 3:20, not 3:20 and 3:40.
    down = {
        later: sorted(transit._departures_at(branch.active(date(2026, 9, 30)), pattern, later))
        for later in (2, 3)
    }
    assert down == {2: [15 * 60 + 10, 16 * 60 + 40], 3: [15 * 60 + 20, 17 * 60]}
    for minute in [*range(14 * 60 + 45, 15 * 60 + 1), *range(15 * 60 + 21, 16 * 60 + 21)]:
        moment = transit.moment_of(at(2026, 9, 30, minute // 60, minute % 60))
        hops = transit._Day(branch, moment, bike=False).reach(1, moment.minute, {0})
        trip = 0 if minute <= 15 * 60 else 1
        for later, times in down.items():
            hop = hops[pattern.stops[later]]
            assert hop.depart + hop.ride_s / 60.0 == times[trip], (minute, later)


def _carried_on(plan, system: str) -> bool:
    return any(leg.system == system for o in plan.options for leg in o.legs if leg.bike)


def test_no_bike_on_metro_on_a_blackout_date_said_plainly_and_metro_on_foot_still_fine() -> None:
    schedule = schedule_from(date(2026, 7, 1))
    plan = plan_bike(schedule, CAPITOL_HILL, DOWNTOWN, at(2026, 7, 4, 10, 0))
    # Bikes are allowed on Metro "at all times except" these days: only a trip that parks the bike
    # at the station takes it.
    assert not _carried_on(plan, "Metro")
    assert [o.parked_at for o in plan.options if not o.direct] == ["Eastern Market"]
    assert plan.notes[0] == "Bikes aren't allowed on Metro today (July 4)."
    assert transit.note_kind(plan.notes[0], plan, {}) == "warning"
    out = transit.block(transit.choose(plan, "direct"), schedule)
    assert (
        out["notes"][0] == "Bikes aren't allowed on Metro today (July 4)." and out["bike_blackout"]
    )
    # Half past midnight is still July 4's service day (review TB-4).
    late = plan_bike(schedule, CAPITOL_HILL, DOWNTOWN, at(2026, 7, 5, 0, 30))
    assert not _carried_on(late, "Metro")
    assert late.notes[0] == "Bikes aren't allowed on Metro today (July 4)."
    assert transit.block(late, schedule)["bike_blackout"]
    # The day before, Metro takes the bike as usual.
    usual = plan_bike(schedule, CAPITOL_HILL, DOWNTOWN, at(2026, 7, 3, 10, 0))
    assert any(leg.system == "Metro" for o in usual.options for leg in o.legs if leg.transit)
    assert not transit.block(usual, schedule)["bike_blackout"]
    # Bikeshare + 🚶🚆🚌 walks onto Metro: the blackout does not touch it.
    share = transit.plan_bikeshare(
        schedule, CAPITOL_HILL, DOWNTOWN, at(2026, 7, 4, 10, 0), Straight(), NO_DOCKS
    )
    assert any(leg.system == "Metro" for o in share.options for leg in o.legs if leg.transit)
    assert not transit.block(share, schedule)["bike_blackout"]


def test_a_day_metro_bars_bikes_still_plans_the_other_trains(schedule, monkeypatch) -> None:
    when = at(2026, 9, 30, 7, 0)
    monkeypatch.setattr(transit, "bike_blackout", lambda day, *_path: day == when.date())
    plan = plan_bike(schedule, NOMA, BALTIMORE, when)
    assert _carried_on(plan, "MARC") and not _carried_on(plan, "Metro")
    assert plan.notes[0] == "Bikes aren't allowed on Metro today (September 30)."
    # A trip only Metro makes: the ride, the one that parks the bike, and no word that Metro is
    # not running.
    metro_only = plan_bike(schedule, CAPITOL_HILL, DOWNTOWN, when)
    assert not _carried_on(metro_only, "Metro")
    assert [bool(o.parked_at) for o in metro_only.options] == [False, True]
    assert not any("No Metro, train or bus" in note for note in metro_only.notes)


def test_beyond_the_installed_timetables_only_the_direct_ride_is_offered(schedule) -> None:
    plan = plan_bike(schedule, CAPITOL_HILL, DOWNTOWN, at(2027, 1, 15, 8, 0))
    assert [o.direct for o in plan.options] == [True]
    assert plan.notes[0].startswith("The timetables installed run September 28 to November 11")


# --- Choosing an option, and the answer's block ---------------------------------------------------


def test_an_option_is_chosen_by_its_key_and_a_stale_key_falls_back_to_the_quickest(schedule):
    plan = plan_bike(schedule, CAPITOL_HILL, DOWNTOWN, at(2026, 9, 30, 8, 0))
    metro = next(o for o in plan.options if not o.direct)
    chosen = transit.choose(plan, metro.key)
    assert chosen.option is metro
    out = transit.block(chosen, schedule)
    assert out["key"] == metro.key and not out["direct"]
    assert [o["chosen"] for o in out["options"]].count(True) == 1
    stale = transit.choose(plan, "a1>p99>e3")
    assert stale.chosen == 0 and stale.asked == "a1>p99>e3"
    assert transit.block(stale, schedule)["notes"][0].startswith("The trip chosen is no longer")


def test_the_block_says_about_and_scheduled_and_compares_with_riding(schedule) -> None:
    plan = plan_bike(schedule, CAPITOL_HILL, DOWNTOWN, at(2026, 9, 30, 8, 0))
    metro = next(o for o in plan.options if not o.direct)
    plan = transit.with_ride(transit.choose(plan, metro.key), 300.0)
    out = transit.block(plan, schedule)
    assert out["scheduled"] is True and out["credits"] == ["WMATA GTFS (scheduled times)"]
    assert out["summary"] == f"About {out['minutes']} min door to door, scheduled."
    assert out["steps"][0]["seconds"] == 300 and out["steps"][0]["route_line"]
    assert out["steps"][0]["coordinates"] == []
    assert out["steps"][2]["system"] == "Metro"
    assert (out["day_type"], out["band"]) == ("weekday", "morning rush")
    # Straight lines at 18 km/h beat it here: riding is quicker, and the answer says so.
    assert out["riding_quicker"] is True
    assert out["comparison"].startswith("Riding the whole way is quicker: about ")
    direct = transit.block(transit.choose(plan, "direct"), schedule)
    assert direct["direct"] and not direct["scheduled"]
    assert direct["summary"].endswith("riding the whole way.")
    assert direct["comparison"].startswith("Riding the whole way is quickest:")
    assert direct["steps"][0]["route_line"] and direct["credits"] == []


# --- Bikeshare + 🚶🚆🚌 ------------------------------------------------------------------------


def _dock(station_id, name, lon, lat, bikes, docks):
    return (
        gbfs.Station(station_id, name, lon, lat, bikes + docks),
        gbfs.StationStatus(station_id, bikes, 0, docks, True, True, True),
    )


def snapshot(*docks) -> gbfs.Snapshot:
    return gbfs.Snapshot(
        fetched_at=0.0,
        stations=[d[0] for d in docks],
        status={d[0].station_id: d[1] for d in docks},
    )


SHARE = snapshot(
    _dock("a", "8th & D St SE", -76.9945, 38.8836, 5, 5),
    _dock("b", "7th & Pennsylvania Ave SE", -76.9963, 38.8848, 0, 9),
    _dock("c", "12th & Pennsylvania Ave NW", -77.0279, 38.8941, 6, 3),
    _dock("d", "14th & F St NW", -77.0310, 38.8968, 0, 7),
)
NO_DOCKS = snapshot()


def test_bikeshare_walks_where_walking_is_quicker_and_names_the_docks_where_it_rides(schedule):
    plan = transit.plan_bikeshare(
        schedule, CAPITOL_HILL, DOWNTOWN, at(2026, 9, 30, 8, 0), Straight(), SHARE
    )
    direct = plan.direct
    assert direct is not None
    assert [leg.mode for leg in direct.legs] == ["take", "bikeshare", "walk"]
    assert direct.legs[0].words().startswith("Walk 3 min to the bikeshare dock at 8th & D St SE")
    assert direct.legs[1].words().endswith("and dock it at 14th & F St NW.")
    metro = next(o for o in plan.options if not o.direct)
    # Eastern Market is a short walk: walking beats taking a bike there and docking it.
    assert [leg.mode for leg in metro.legs][:3] == ["walk", "enter", "metro"]
    assert not any(leg.bike for leg in metro.legs)
    assert transit.label(metro, presets.BIKESHARE_TRANSIT).startswith("Walk, Metro to")


def test_taking_and_returning_a_share_bike_is_in_the_steps_and_the_time_to_spare(schedule):
    """The two actions at the docks are part of their steps, kept when the ride is timed as
    routed, and come off the time to spare before a train."""
    legs = transit._share_legs(
        CAPITOL_HILL,
        DOWNTOWN,
        bikeshare.Pick("dock", "A", -76.9945, 38.8836),
        bikeshare.Pick("dock", "B", -77.0310, 38.8968),
        None,
    )
    take, ride, walk = legs
    assert (take.dock_s, ride.dock_s, walk.dock_s) == (60.0, 30.0, 0.0)
    train = transit.Leg(
        transit.RAIL, 600.0, depart=600.0, later=(660.0,), system="MARC", vehicle="the MARC train"
    )
    start = 600.0 - transit._total(legs) / 60 - 2  # two minutes to spare, bike taken and docked
    again, _notes = transit._retimed(start, [*legs, train])
    assert again[-1].wait_s == pytest.approx(120, abs=1)
    option = transit.Option("x", tuple(legs), direct=True)
    plan = transit.Plan(
        presets.BIKESHARE_TRANSIT, [option], transit.moment_of(at(2026, 9, 30, 8)), []
    )
    timed = transit.with_rides(plan, {0: 100.0, 1: 700.0, 2: 50.0})
    assert timed.option.total_s == 100 + 60 + 700 + 30 + 50
    block = transit.block(timed)
    assert [s["seconds"] for s in block["steps"]] == [160, 730, 50]
    assert sum(s["seconds"] + s["wait_s"] for s in block["steps"]) == block["total_s"]
    assert "Ride the bikeshare bike 12 min and dock it" in block["steps"][1]["text"]
    assert [leg["minutes"] for leg in block["options"][0]["legs"]] == [3, 12, 1]


def test_the_minute_to_change_trains_is_counted_once_when_the_trip_is_timed_again(schedule):
    """Timing a trip again counted the change's minute in the wait and in the ride, so it got
    there a minute late, and took a train leaving 12 s after the last one came in."""

    def trip(departs: float, wait_s: float) -> list:
        first = transit.Leg(
            transit.RAIL, 600.0, depart=480.0, later=(), system="MARC", vehicle="the MARC train"
        )
        change = replace(
            first,
            seconds=600.0 + transit.TRANSFER_S,
            wait_s=wait_s,
            change=True,
            depart=departs,
            later=(departs, 520.0),
        )
        return [first, change]

    # In at 490.0, a minute to change, a minute to spare: there at 502.0, as searched.
    legs = trip(492.0, 60.0)
    again, notes = transit._retimed(480.0, legs)
    assert notes == [] and [leg.wait_s for leg in again] == [0.0, 60.0]
    assert transit._total(again) == transit._total(legs) == 22 * 60
    # 12 s is not enough to change: the next train.
    again, notes = transit._retimed(480.0, trip(490.2, 0.0))
    assert again[1].depart == 520.0 and [m.leg.depart for m in notes] == [490.2]
    # When the rider gets to the change is said alike by the step and the countdown.
    frequent = transit.Leg(transit.METRO, 600.0, system="Metro", vehicle="the Red Line")
    option = transit.Option("x", (frequent, legs[1]))
    moment = replace(transit.moment_of(at(2026, 9, 30, 8)), minute=480.0)
    leaves = transit.departure(transit.Plan(presets.BIKE_TRANSIT, [option], moment, []))
    assert leaves["spare_s"] == 60 and leaves["arrive_at"].endswith("T08:11:00-04:00")


def test_a_bike_taken_after_the_train_is_said_to_be_counted_now(schedule) -> None:
    """TB-9: the far end's dock is read at planning time; the rider gets there later."""
    plan = transit.plan_bikeshare(
        schedule, CAPITOL_HILL, DOWNTOWN, at(2026, 9, 30, 8, 0), Straight(), SHARE
    )
    near_end = transit.Leg(transit.TAKE, 60.0, to="8th & D St SE")
    far_end = transit.Leg(transit.TAKE, 60.0, to="14th & F St NW")
    train = transit.Leg(transit.METRO, 600.0)
    words = transit.far_dock_words("14th & F St NW")
    assert words == "Bikes at 14th & F St NW are counted now; check on arrival."
    for legs, said in (([near_end, train, far_end], True), ([near_end, train], False)):
        option = transit.Option("x", tuple(legs))
        chosen = transit.Plan(plan.mode, [option], plan.moment, [])
        notes = transit._notes(chosen, {})
        assert (words in notes) is said, notes
        assert transit.far_dock_words("8th & D St SE") not in notes


def test_a_trip_that_ends_on_a_bikeshare_bike_is_labelled_so() -> None:
    """Hunt 4, X4-5: a share ride after the train ends with the walk on from the dock, and the
    label named the ending from that walk ("..., walk")."""
    metro = transit.Leg(
        transit.METRO, 900.0, to="Silver Spring", lines=("Red Line",), system="Metro"
    )
    start = [transit.Leg(transit.WALK, 300.0), transit.Leg(transit.ENTER, 60.0), metro]
    out = transit.Leg(transit.EXIT, 60.0)
    ending = [
        transit.Leg(transit.TAKE, 60.0, to="Silver Spring Transit Center"),
        transit.Leg(transit.SHARE, 300.0, to="Fenton St"),
        transit.Leg(transit.WALK, 60.0),
    ]
    shared = transit.Option("s", tuple([*start, out, *ending]))
    assert transit.label(shared, presets.BIKESHARE_TRANSIT) == (
        "Walk, Metro to Silver Spring (Red Line), bikeshare"
    )
    # A share ride before the train alone does not make the ending a bikeshare one.
    walked = transit.Option(
        "w", tuple([*ending[:2], *start[1:], out, transit.Leg(transit.WALK, 60)])
    )
    assert transit.label(walked, presets.BIKESHARE_TRANSIT) == (
        "Bikeshare, Metro to Silver Spring (Red Line), walk"
    )


def test_bikeshare_needs_no_dock_to_walk_metro_and_walk(schedule) -> None:
    plan = transit.plan_bikeshare(
        schedule, CAPITOL_HILL, DOWNTOWN, at(2026, 9, 30, 8, 0), Straight(), NO_DOCKS
    )
    assert plan.direct is None
    modes = [leg.mode for leg in plan.options[0].legs]
    assert modes == ["walk", "enter", "metro", "exit", "walk"]


def test_bikeshare_with_nothing_in_reach_is_said_plainly(schedule) -> None:
    with pytest.raises(transit.NoTransit, match="classic bike"):
        transit.plan_bikeshare(
            schedule, CAPITOL_HILL, DOWNTOWN, at(2026, 10, 17, 12, 0), Straight(), NO_DOCKS
        )


# A few blocks from Capitol Hill, under 1 mi (1.6 km) in a straight line.
NEAR_CAPITOL_HILL = [-76.9990, 38.8850]


def test_a_short_trip_offers_walking_the_whole_way_among_the_options(schedule) -> None:
    # The owner, 2026-10-12 20:32: walking where it is reasonable; riding directly there stays.
    plan = transit.plan_bikeshare(
        schedule, CAPITOL_HILL, NEAR_CAPITOL_HILL, at(2026, 9, 30, 12, 0), Straight(), SHARE
    )
    walk = next(o for o in plan.options if o.walk)
    assert walk.key == transit.WALK_ONLY and [leg.mode for leg in walk.legs] == ["walk"]
    assert plan.direct is not None and not walk.direct
    # Quickest first, among the others; walked by the router (not estimated).
    totals = [transit.minutes(o.total_s) for o in plan.options]
    assert totals == sorted(totals) and not walk.legs[0].estimated
    assert transit.label(walk, presets.BIKESHARE_TRANSIT) == "Walk the whole way"
    out = transit.block(transit.choose(plan, transit.WALK_ONLY), schedule)
    assert out["summary"].endswith("door to door, walking.") and out["key"] == transit.WALK_ONLY
    assert not out["scheduled"] and out["comparison"] is None and out["departure"] is None
    assert transit.SCHEDULED_WORDS not in out["notes"]
    row = next(o for o in out["options"] if o["walk"])
    assert row["legs"] == [{"mode": "walk", "system": None, "lines": [], "minutes": row["minutes"]}]


def test_walk_transit_walks_both_ends_of_every_trip_and_never_takes_a_bike(schedule) -> None:
    # Stephen, 2026-11-02: "add a walk mode and a walk+transit mode".
    plan = transit.plan_walk_transit(
        schedule, CAPITOL_HILL, DOWNTOWN, at(2026, 9, 30, 8, 0), Straight()
    )
    assert plan.mode == presets.WALK_TRANSIT and plan.direct is None
    assert [leg.mode for leg in plan.options[0].legs] == ["walk", "enter", "metro", "exit", "walk"]
    for option in plan.options:
        assert not {leg.mode for leg in option.legs} & {"ride", "take", "bikeshare"}
    assert transit.label(plan.options[0], presets.WALK_TRANSIT).startswith("Walk, Metro to")


class Barrier(Straight):
    """A router whose walks to or from `cut` (a station's way in) go the long way round, a
    channel between: `factor` times the straight line, at 3 mph."""

    def __init__(self, cut, factor: float = 4.0) -> None:
        super().__init__()
        self.cut = tuple(cut)
        self.factor = factor

    def walk(self, a, b):
        found = super().walk(a, b)
        if transit._distance(self.cut, a) < 1 or transit._distance(self.cut, b) < 1:
            return replace(found, seconds=found.seconds * self.factor)
        return found


def test_walk_transit_ranks_stations_on_their_walks_as_walked(schedule) -> None:
    """Hunt 4, X4-1: the walks were timed by the straight line times DETOUR and never walked
    in the search, so a station across a channel (0.6 mi straight, 2.0 mi on foot) was chosen
    over a nearer one on foot, and the trip promised less time than its first walk."""
    when = at(2026, 9, 30, 8, 0)
    first = transit.plan_walk_transit(schedule, CAPITOL_HILL, DOWNTOWN, when, NoWalks())
    chosen = first.options[0]
    station = chosen.legs[0].coordinates[-1]
    board = next(leg for leg in chosen.legs if leg.transit).board_at
    across = Barrier(station)
    plan = transit.plan_walk_transit(schedule, CAPITOL_HILL, DOWNTOWN, when, across)
    for option in plan.options:
        walk = option.legs[0]
        # Each first walk to a nearest station is walked, and its time is the walked one.
        assert len(walk.coordinates) >= 2 and not walk.estimated
        assert option.total_s >= walk.seconds
    boards = [next(leg for leg in o.legs if leg.transit).board_at for o in plan.options]
    assert boards[0] != board, boards


def test_a_walk_drawn_for_the_map_is_timed_as_walked(schedule) -> None:
    """Hunt 4, X4-1: `drawn` walked a leg for the map and kept its estimated time."""
    plan = transit.plan_bikeshare(
        schedule, CAPITOL_HILL, DOWNTOWN, at(2026, 9, 30, 8, 0), NoWalks(), NO_DOCKS
    )
    metro = transit.choose(plan, next(o.key for o in plan.options if o.scheduled))
    last = metro.legs[-1]
    slow = Barrier(last.coordinates[-1], factor=3.0)
    drawn = transit.drawn(metro, slow)
    walked = transit._distance(last.coordinates[0], last.coordinates[-1])
    expected = 3.0 * walked / (transit.WALK_SPEED_KMH / 3.6)
    assert drawn.legs[-1].seconds == pytest.approx(expected)
    assert drawn.option.total_s == pytest.approx(metro.option.total_s - last.seconds + expected)


# A bus stop a few hundred yards from Capitol Hill, the stop it runs to, and a dock near each.
STOP_A = (-76.9960, 38.8830)
STOP_B = (-77.0250, 38.8955)
DOCK_HILL = (-76.99305, 38.88302)


def _missable(moment: transit.Moment, line: str, leaves: float = 6.0) -> transit.Option:
    """A trip whose first walk (300 s, estimated) reaches a bus leaving `leaves` min after
    `moment`, none after it: `line` "walk", its line that walk and a walk on to Downtown;
    "share", a bikeshare ride from the stop it gets off at as its line (`drawn` walks the first
    walk)."""
    walk = transit.Leg(transit.WALK, 300.0, (tuple(CAPITOL_HILL), STOP_A), "Stop A", estimated=True)
    bus = transit.Leg(
        transit.BUS,
        600.0,
        to="Stop B",
        system="Ride On",
        lines=("X9",),
        vehicle="bus X9",
        depart=moment.minute + leaves,
        later=(),
        wait_s=(leaves - 5.0) * 60.0,
        service_day=moment.service_day,
    )
    if line == "walk":
        end = transit.Leg(transit.WALK, 200.0, (STOP_B, tuple(DOWNTOWN)))
        return transit.Option(f"bus-walk-{leaves:g}", (walk, bus, end))
    share = transit.Leg(transit.SHARE, 200.0, (STOP_B, tuple(DOWNTOWN)), estimated=True)
    return transit.Option("bus-share", (walk, bus, share))


def _shared(seconds: float = 1800.0) -> transit.Option:
    """A bikeshare trip, its line the share ride, slower than `_missable`'s."""
    return transit.Option(
        "share",
        (
            transit.Leg(transit.WALK, 10.0, (tuple(CAPITOL_HILL), DOCK_HILL)),
            transit.Leg(transit.SHARE, seconds, (DOCK_HILL, tuple(DOWNTOWN)), estimated=True),
        ),
    )


class SlowWalks(Straight):
    """A router whose walks are all 900 s (15 min): past a bus leaving 6 min after the start."""

    def walk(self, a, b):
        self.calls += 1
        return transit.Ride(900.0, (tuple(a), (a[0], b[1]), tuple(b)), 1100.0)


def test_a_walk_drawn_that_misses_its_departure_drops_the_trip() -> None:
    """Hunt 4, X4-1 review: a walk drawn for the map, timed as walked (15 min), could no longer
    catch the 8:06 bus, and the trip kept the bus, its old wait and no word."""
    moment = transit.moments_of(at(2026, 9, 30, 8, 0))[0]
    missable = _missable(moment, "share")
    plan = transit.Plan(presets.BIKESHARE_TRANSIT, [missable, _shared()], moment, [])
    assert plan.option.key == "bus-share" and plan.ride == 2
    drawn = transit.drawn(plan, SlowWalks())
    # The trip goes, as `with_rides` drops one; the best left is chosen for the caller to plan.
    assert [o.key for o in drawn.options] == ["share"] and drawn.option.key == "share"
    notes = transit.block(drawn)["notes"]
    assert any("no later one leaves within the hour" in n for n in notes), notes


def test_a_walk_drawn_that_misses_the_only_trips_departure_says_so() -> None:
    """Hunt 4, X4-1 review: the only trip (a trip with stops, joined) cannot be dropped: it
    keeps its walk as walked, and says plainly that its departure may be missed."""
    moment = transit.moments_of(at(2026, 9, 30, 8, 0))[0]
    plan = transit.Plan(presets.BIKESHARE_TRANSIT, [_missable(moment, "share")], moment, [])
    drawn = transit.drawn(plan, SlowWalks())
    assert drawn.option.key == "bus-share"
    assert drawn.legs[0].seconds == 900.0
    assert transit.block(drawn)["notes"][0] == (
        f"As walked, you may miss the {transit.clock(moment.minute + 6, moment.service_day)}"
        " scheduled (bus X9), and no later one leaves within the hour: leave earlier, or plan"
        " another way."
    )


# --- A missed departure is said only where it is true of the trip shown (try-out of v0.50.0) ----


def _orange(key: str, first: str, reach_s: float, later: tuple[float, ...] = ()) -> transit.Option:
    """A trip to the Orange Line's 8:15 (more than an hour apart, so timed), its first leg
    (`first`: walked, ridden, or on a share bike) reaching it in `reach_s`."""
    line = transit.Leg(first, reach_s, (tuple(CAPITOL_HILL), STOP_A), "Eastern Market")
    train = transit.Leg(
        transit.METRO,
        600.0,
        to="Federal Triangle",
        system="Metro",
        lines=("Orange Line",),
        vehicle="the Orange Line",
        depart=495.0,
        later=later,
        wait_s=900.0 - reach_s,
        service_day=date(2026, 9, 30),
    )
    return transit.Option(key, (line, train))


MODES = [
    (presets.BIKE_TRANSIT, transit.RIDE),
    (presets.BIKESHARE_TRANSIT, transit.SHARE),
    (presets.WALK_TRANSIT, transit.WALK),
]
MISSED = "You would miss th"


def _said(plan: transit.Plan) -> list[str]:
    return [n for n in transit.block(plan)["notes"] if n.startswith(MISSED)]


def _picked(mode: str, *options: transit.Option) -> transit.Plan:
    """The options at 8:00, the first the rider's own pick."""
    moment = transit.moments_of(at(2026, 9, 30, 8, 0))[0]
    return transit.choose(transit.Plan(mode, list(options), moment, []), options[0].key)


@pytest.mark.parametrize(("mode", "first"), MODES)
def test_a_missed_departure_is_not_said_beside_a_trip_that_takes_it(mode, first) -> None:
    """The rider's pick would miss the 8:15 and goes; the trip shown is on that 8:15. "You would
    miss the 8:15 am ... that trip is left out" was said beside it."""
    plan = _picked(mode, _orange("slow", first, 300.0), _orange("quick", first, 400.0))
    timed = transit.with_ride(plan, 1000.0)
    out = transit.block(timed)
    assert out["key"] == "quick" and out["steps"][1]["departs"] == "8:15 am"
    # The pick is still answered for, and a ride checking its trip is told it is gone.
    assert _said(timed) == ["You would miss that trip: the best one left is shown."]
    assert not any("no longer scheduled" in n for n in out["notes"])
    assert out["asked_gone"] is True
    # A trip the rider never saw goes with no word: its train is on offer.
    unasked = transit.with_ride(replace(plan, picked=False), 1000.0)
    assert _said(unasked) == [] and transit.block(unasked)["asked_gone"] is False


@pytest.mark.parametrize(("mode", "first"), MODES)
def test_a_missed_departure_no_trip_offers_is_still_explained(mode, first) -> None:
    other = transit.Option("whole", (transit.Leg(first, 3000.0),))
    plan = _picked(mode, _orange("slow", first, 300.0), other)
    said = [
        "You would miss the 8:15 am scheduled (the Orange Line) and no later one leaves within"
        " the hour: that trip is left out."
    ]
    assert _said(transit.with_ride(plan, 1000.0)) == said
    assert _said(transit.with_ride(replace(plan, picked=False), 1000.0)) == said
    # Alone, it is why there is no plan.
    with pytest.raises(transit.NoTransit, match="no later one leaves within the hour"):
        transit.with_ride(replace(plan, options=plan.options[:1]), 1000.0)


@pytest.mark.parametrize(("mode", "first"), MODES)
def test_planned_on_the_next_is_said_only_of_the_trip_it_was_planned_for(mode, first) -> None:
    slow = _orange("slow", first, 300.0, later=(515.0, 535.0))
    plan = _picked(mode, slow, _orange("quick", first, 400.0))
    said = [
        "You would miss the 8:15 am scheduled (the Orange Line): planned on the 8:35 am"
        " scheduled instead."
    ]
    kept = transit.with_ride(plan, 1000.0)
    assert kept.option.key == "slow" and _said(kept) == said
    # The rider chose none: the trip on the 8:15 is now the best, and shown.
    best = transit.with_rides(plan, {0: 1000.0}, keep=False)
    assert best.option.key == "quick" and _said(best) == []
    # Missed again (its walk, drawn): only the departure it is on now is said.
    again = _said(transit.with_ride(kept, 2200.0))
    assert len(again) == 1 and "planned on the 8:55 am" in again[0]
    # As the first leg of a trip with stops, it is still that trip's.
    whole = transit.joined([kept, _picked(mode, transit.Option("w", (transit.Leg(first, 60.0),)))])
    assert _said(whole) == said


@pytest.mark.parametrize(("mode", "first"), MODES)
def test_a_trip_with_stops_says_what_each_leg_missed_as_that_leg_alone_does(mode, first) -> None:
    """The way back rides the Orange Line too: the way out's note was judged against it."""
    back = _picked(mode, _orange("back", first, 60.0))
    whole = transit.Option("whole", (transit.Leg(first, 3000.0),))
    pick = _picked(mode, _orange("slow", first, 300.0), whole)
    for plan in (pick, replace(pick, picked=False)):
        out = transit.with_ride(plan, 1000.0)
        assert len(_said(out)) == 1 and "that trip is left out" in _said(out)[0]
        trip = transit.block(transit.joined([out, back]))
        assert [n for n in trip["notes"] if n.startswith(MISSED)] == _said(out)
        assert trip["asked_gone"] is plan.picked
        # Missed on the way back, with the line on the way out: said too.
        trip = transit.block(transit.joined([back, out]))
        assert [n for n in trip["notes"] if n.startswith(MISSED)] == _said(out)
    # Another trip of the leg's own takes the 8:15: the pick is answered for, and gone.
    out = transit.with_ride(
        _picked(mode, _orange("slow", first, 300.0), _orange("quick", first, 400.0)), 1000.0
    )
    trip = transit.block(transit.joined([out, back]))
    assert [n for n in trip["notes"] if n.startswith(MISSED)] == _said(out)
    assert _said(out) == ["You would miss that trip: the best one left is shown."]
    assert trip["asked_gone"] is True
    # Nothing missed, the pick no longer scheduled: gone, and said, as on a trip with no stops.
    trip = transit.block(transit.joined([transit.choose(back, "other"), back]))
    assert trip["asked_gone"] is True and "no longer scheduled" in trip["notes"][0]


@pytest.mark.parametrize("stops", [False, True])
def test_planned_on_the_next_is_said_with_the_time_live_times_move_it_to(stops) -> None:
    """The next bus, planned at 8:35, is predicted at 8:37: the note went."""
    mode, first = presets.BIKE_TRANSIT, transit.RIDE
    slow = _orange("slow", first, 300.0, later=(515.0, 535.0))
    plan = transit.with_ride(_picked(mode, slow), 1000.0)
    if stops:
        # The way back's own train, later on the same line, is not the one planned instead.
        plan = transit.joined([plan, _picked(mode, _orange("back", first, 60.0))])

    def leaving(minute: float) -> list[str]:
        legs = list(plan.legs)
        legs[1] = replace(legs[1], depart=minute, live=True)
        return _said(replace(plan, options=[replace(plan.option, legs=tuple(legs))]))

    assert leaving(517.0) == [
        "You would miss the 8:15 am scheduled (the Orange Line): planned on the 8:37 am live"
        " instead."
    ]
    # The 8:15 itself, or one before it, is what it takes after all: nothing was missed.
    assert leaving(495.0) == [] and leaving(494.0) == []


def test_walk_transit_walks_a_short_trip_and_with_no_transit_walks_or_says_why(schedule) -> None:
    short = transit.plan_walk_transit(
        schedule, CAPITOL_HILL, NEAR_CAPITOL_HILL, at(2026, 9, 30, 12, 0), Straight()
    )
    assert any(o.walk for o in short.options)
    # At a time with no service (as the bikeshare test's), the walk is the answer where it is
    # under WALK_FALLBACK_M, and a plain refusal past it.
    quiet = at(2026, 10, 17, 12, 0)
    alone = transit.plan_walk_transit(schedule, CAPITOL_HILL, DOWNTOWN, quiet, Straight())
    assert [o.walk for o in alone.options] == [True]
    far = [CAPITOL_HILL[0] - 0.2, CAPITOL_HILL[1]]  # about 11 mi (17 km) west
    with pytest.raises(transit.NoTransit, match="too far to walk"):
        transit.plan_walk_transit(schedule, CAPITOL_HILL, far, quiet, Straight())


def test_walk_is_one_option_walked_the_whole_way(schedule) -> None:
    plan = transit.plan_walk(schedule, CAPITOL_HILL, DOWNTOWN, at(2026, 9, 30, 8, 0), Straight())
    assert plan.mode == presets.WALK and [o.key for o in plan.options] == [transit.WALK_ONLY]
    out = transit.block(plan, schedule)
    assert out["mode"] == "walk" and out["summary"].endswith("door to door, walking.")
    assert [s["mode"] for s in out["steps"]] == ["walk"] and out["credits"] == []


def test_walking_the_whole_way_is_offered_when_quickest_or_short_and_not_otherwise(
    schedule,
) -> None:
    far = transit.plan_bikeshare(
        schedule, CAPITOL_HILL, DOWNTOWN, at(2026, 9, 30, 8, 0), Straight(), SHARE
    )
    assert not any(o.walk for o in far.options)  # 2 mi (3 km): bikeshare and Metro are quicker
    quick = transit.Option("x", (transit.Leg(transit.RIDE, 600.0),))
    slow = transit.Option("y", (transit.Leg(transit.RIDE, 6000.0),))
    assert transit.walk_offered(CAPITOL_HILL, NEAR_CAPITOL_HILL, 9999.0, [quick])  # short
    assert transit.walk_offered(CAPITOL_HILL, DOWNTOWN, 3000.0, [slow])  # quickest
    assert not transit.walk_offered(CAPITOL_HILL, DOWNTOWN, 3000.0, [quick])
    # Nothing else to beat: a long walk alone is not offered (the plan says why instead).
    assert not transit.walk_offered(CAPITOL_HILL, DOWNTOWN, 3000.0, [])


def test_own_bike_never_offers_walking_the_whole_way(schedule) -> None:
    # Walking the whole way is Bikeshare + 🚶🚆🚌's: Own Bike + 🚆🚌 keeps the bike, even for
    # a few blocks.
    plan = plan_bike(schedule, CAPITOL_HILL, NEAR_CAPITOL_HILL, at(2026, 9, 30, 12, 0))
    assert plan.direct is not None
    assert not any(o.walk or o.key == transit.WALK_ONLY for o in plan.options)
    assert not any(leg.mode == transit.WALK for o in plan.options for leg in o.legs)


def test_the_walk_the_whole_way_is_routed_with_pedestrian_costing(monkeypatch) -> None:
    from core import routing

    asked = []

    def answer(graph, endpoint, payload, deadline):
        asked.append((graph, endpoint, payload))
        return {"trip": {"legs": [{"shape": "", "summary": {"time": 420.0, "length": 0.55}}]}}

    monkeypatch.setattr(routing, "_call", answer)
    monkeypatch.setattr(routing, "decode_polyline6", lambda _shape: [(-77.0, 38.9), (-77.01, 38.9)])
    services = transit.RoutingServices(routing.clock() + 30, presets.BIKESHARE_TRANSIT)
    walked = services.walk(CAPITOL_HILL, NEAR_CAPITOL_HILL)
    graph, endpoint, payload = asked[0]
    assert (graph, endpoint, payload["costing"]) == ("standard", "route", "pedestrian")
    assert payload["costing_options"] == {"pedestrian": {"walking_speed": transit.WALK_SPEED_KMH}}
    assert walked.seconds == 420.0 and walked.metres == 550.0
    # The option built from it is that walk, not an estimate.
    option = transit._walk_whole(CAPITOL_HILL, NEAR_CAPITOL_HILL, services)
    assert option.walk and option.legs[0].seconds == 420.0 and not option.legs[0].estimated


def test_a_walk_goes_round_closures_and_through_them_only_where_there_is_no_way_round(
    monkeypatch,
) -> None:
    """Walk and Walk + transit: each walk leaves the closures out (`exclude_polygons`); where
    the router has no way round them, it is walked again with only the rider's own marked
    roads left out."""
    from core import routing

    closure = [[-77.0, 38.9], [-77.0, 38.901], [-77.001, 38.901], [-77.0, 38.9]]
    marked = [[-77.01, 38.9], [-77.01, 38.901], [-77.011, 38.901], [-77.01, 38.9]]
    asked = []

    def answer(graph, endpoint, payload, deadline):
        asked.append(payload.get("exclude_polygons"))
        if len(payload.get("exclude_polygons") or []) == 2:
            raise routing.RouterRefused(400, 442, "No path could be found for input")
        return {"trip": {"legs": [{"shape": "", "summary": {"time": 420.0, "length": 0.55}}]}}

    monkeypatch.setattr(routing, "_call", answer)
    monkeypatch.setattr(routing, "decode_polyline6", lambda _shape: [(-77.0, 38.9), (-77.01, 38.9)])
    services = transit.RoutingServices(
        routing.clock() + 30, presets.WALK, walk_exclude=[closure, marked], walk_keep=[marked]
    )
    walked = services.walk(CAPITOL_HILL, NEAR_CAPITOL_HILL)
    assert walked is not None and walked.seconds == 420.0
    assert asked[0] == [closure, marked]
    assert asked[1] == [marked]
    # A ride is never asked round the walk's closures (it has its own, below).
    asked.clear()
    services.ride(CAPITOL_HILL, NEAR_CAPITOL_HILL)
    assert asked == [None]


def test_a_candidate_ride_takes_the_rides_graph_and_goes_round_its_closures(monkeypatch) -> None:
    """Hunt 2, C3: a trip's rides are asked on the ride's own graph (the weekend twin, the
    no-trail graph) and round the closures to bicycles, then with only the rider's marked roads
    left out where there is no way round; before, every ride went to the standard graph through
    every closure. Walks stay on the standard graph."""
    from core import routing

    closure = [[-77.0, 38.9], [-77.0, 38.901], [-77.001, 38.901], [-77.0, 38.9]]
    marked = [[-77.01, 38.9], [-77.01, 38.901], [-77.011, 38.901], [-77.01, 38.9]]
    asked = []

    def answer(graph, endpoint, payload, deadline):
        asked.append((graph, payload["costing"], payload.get("exclude_polygons")))
        if len(payload.get("exclude_polygons") or []) == 2:
            raise routing.RouterRefused(400, 442, "No path could be found for input")
        return {"trip": {"legs": [{"shape": "", "summary": {"time": 420.0, "length": 0.55}}]}}

    monkeypatch.setattr(routing, "_call", answer)
    monkeypatch.setattr(routing, "decode_polyline6", lambda _shape: [(-77.0, 38.9), (-77.01, 38.9)])
    services = transit.RoutingServices(
        routing.clock() + 30,
        presets.BIKE_TRANSIT,
        ride_variant="no-trail",
        ride_exclude=[closure, marked],
        ride_keep=[marked],
    )
    ridden = services.ride(CAPITOL_HILL, NEAR_CAPITOL_HILL)
    assert ridden is not None and ridden.seconds == 420.0
    assert asked == [
        ("no-trail", "bicycle", [closure, marked]),
        ("no-trail", "bicycle", [marked]),
    ]
    # A walk keeps to the standard graph and its own (here no) closures.
    asked.clear()
    services.walk(CAPITOL_HILL, NEAR_CAPITOL_HILL)
    assert asked[0] == ("standard", "pedestrian", None)
    # Left out, the ride is the standard graph's with nothing left out, as before.
    asked.clear()
    transit.RoutingServices(routing.clock() + 30, presets.BIKE_TRANSIT).ride(
        CAPITOL_HILL, NEAR_CAPITOL_HILL
    )
    assert asked == [("standard", "bicycle", None)]


class Bendy(Straight):
    """The router, its lines bent through a point off the straight one, and each call kept."""

    def __init__(self, answers: bool = True) -> None:
        super().__init__()
        self.asked: list[str] = []
        self.answers = answers

    def _bent(self, kind, found, a, b):
        self.asked.append(kind)
        if not self.answers:
            return None
        middle = ((a[0] + b[0]) / 2 + 0.001, (a[1] + b[1]) / 2)
        return replace(found, coordinates=(tuple(a), middle, tuple(b)))

    def ride(self, a, b):
        return self._bent("ride", super().ride(a, b), a, b)

    def walk(self, a, b):
        return self._bent("walk", super().walk(a, b), a, b)


def test_the_chosen_trips_other_walks_and_rides_are_routed_for_the_map(schedule) -> None:
    # The owner, 2026-10-15: "The bikeshare mode doesn't seem to properly route walking." Every
    # walk is walked (pedestrian costing) and every ride ridden for the map. A walk is timed as
    # walked (hunt 4, X4-1); a ride keeps its time.
    plan = transit.plan_bikeshare(
        schedule, CAPITOL_HILL, DOWNTOWN, at(2026, 9, 30, 8, 0), Straight(), SHARE
    )
    direct = transit.choose(plan, transit.DIRECT)
    assert [leg.mode for leg in direct.legs] == ["take", "bikeshare", "walk"]
    services = Bendy()
    drawn = transit.drawn(direct, services)
    # The route line (the bikeshare ride) is the answer's own; the two walks are walked.
    assert services.asked == ["walk", "walk"]
    assert [len(leg.coordinates) for leg in drawn.legs] == [3, 2, 3]
    on_foot = transit.WALK_SPEED_KMH / 3.6
    walked = [
        transit._distance(leg.coordinates[0], leg.coordinates[-1]) / on_foot
        for leg in direct.legs[::2]
    ]
    assert [leg.seconds for leg in drawn.legs] == pytest.approx(
        [walked[0], direct.legs[1].seconds, walked[1]]
    )
    # Walked, each is quicker than its straight line times DETOUR.
    assert drawn.option.total_s < direct.option.total_s
    for before, after in zip(direct.legs, drawn.legs, strict=True):
        assert after.coordinates[0] == before.coordinates[0]
        assert after.coordinates[-1] == before.coordinates[-1]
    # Walk, Metro, walk: the route line is the first walk, the last one is walked for the map.
    metro = transit.choose(plan, next(o.key for o in plan.options if o.scheduled))
    services = Bendy()
    drawn = transit.drawn(metro, services)
    walks = [i for i, leg in enumerate(drawn.legs) if leg.mode == transit.WALK]
    assert walks[0] == drawn.ride and services.asked == ["walk"]
    assert len(drawn.legs[walks[-1]].coordinates) == 3
    assert len(drawn.legs[walks[0]].coordinates) == 2
    # Own Bike + 🚆🚌: a ride estimated from the straight line is ridden for the map.
    own = plan_bike(schedule, CAPITOL_HILL, DOWNTOWN, at(2026, 9, 30, 12, 0))
    ridden = transit.choose(own, next(o.key for o in own.options if o.scheduled))
    services = Bendy()
    drawn = transit.drawn(ridden, services)
    assert services.asked == ["ride"] and len(drawn.legs[-1].coordinates) == 3
    # A later ride already routed for its stress colours (api._later_rides) is not asked again.
    services = Bendy()
    later = len(ridden.legs) - 1
    assert transit.drawn(ridden, services, skip={later}) is ridden and services.asked == []
    # A router that does not answer: the straight lines stay, the plan as it was.
    services = Bendy(answers=False)
    assert transit.drawn(direct, services) is direct and services.asked == ["walk", "walk"]


def test_drawing_the_map_never_holds_a_ready_answer_long(monkeypatch) -> None:
    """Drawing changes no times: its calls are few, short, and stop at their own budget."""
    from core import routing

    assert transit.MAX_DRAW_CALLS * transit.DRAW_CALL_S <= 10
    now = [100.0]
    monkeypatch.setattr(routing, "clock", lambda: now[0])
    services = transit.RoutingServices(
        now[0] + transit.DRAW_BUDGET_S, "default", max_calls=transit.MAX_DRAW_CALLS
    )
    now[0] += transit.DRAW_BUDGET_S + 0.1
    # Past the budget: no call is made and the leg stays straight.
    assert services.walk((-77.0, 38.9), (-77.01, 38.91)) is None
    assert services.calls == 0


def test_each_option_lists_its_legs_compactly_for_its_row(schedule) -> None:
    plan = transit.plan_bikeshare(
        schedule, CAPITOL_HILL, DOWNTOWN, at(2026, 9, 30, 8, 0), Straight(), SHARE
    )
    metro = next(o for o in plan.options if o.scheduled)
    legs = transit.option_legs(metro)
    # Walk (and into the station), Metro with its wait, out and walk: three legs, in order.
    assert [leg["mode"] for leg in legs] == ["walk", "metro", "walk"]
    assert legs[1]["system"] == "Metro" and legs[1]["lines"] == ["Orange Line"]
    assert abs(sum(leg["minutes"] for leg in legs) - transit.minutes(metro.total_s)) <= 2
    # Bikeshare directly there: the walk to the dock, the ride, the walk on.
    direct = transit.option_legs(plan.direct)
    assert [leg["mode"] for leg in direct] == ["walk", "bikeshare", "walk"]
    # Own bike: rides, the station's way in and out counted with them.
    own = plan_bike(schedule, CAPITOL_HILL, DOWNTOWN, at(2026, 9, 30, 12, 0))
    ridden = next(o for o in own.options if o.scheduled)
    assert [leg["mode"] for leg in transit.option_legs(ridden)] == ["ride", "metro", "ride"]


# --- Metro's typical timetable (no WMATA rail GTFS) ---------------------------------------------

TYPICAL = transit._typical_doc()
# Metro's average speed including stops, the run-time estimate's (docs/SOURCES.md).
TYPICAL_SPEED_MS = 33 * 1609.344 / 3600


@lru_cache(maxsize=2)
def without_metro_gtfs(start: date = date(2026, 9, 28)) -> transit.Schedule:
    """The fixture's schedule as a host builds it with no WMATA key: no Metro, no Metrobus."""
    feeds = {k: v for k, v in FEEDS.items() if not k.startswith("wmata-")}
    return transit.with_typical_metro(transit.parse(build.build(feeds, start)[0]))


def test_an_own_bike_leg_takes_the_elevator_on_its_riders_side() -> None:
    """Hunt M5: Herndon's street elevators stand either side of the Dulles Toll Road. Every bike
    leg used the one nearest the station's centre (the north one), so a rider from the south was
    routed round to the far side; a bike transfer left by any entrance, stairs included."""
    schedule = without_metro_gtfs()
    herndon = next(s for s in schedule.stops if s.name == "Herndon" and s.rail and s.elevator)
    north_side = herndon.bike_entrance
    south_side = min(herndon.bike_entrances, key=lambda e: e[1])
    assert north_side[1] > 38.953 > 38.952 > south_side[1]
    from_north, from_south = [-77.3850, 38.9600], [-77.3850, 38.9450]
    to_station = transit._ride_to(schedule, from_south, herndon, None, 15.0)
    assert to_station.legs[0].coordinates[-1] == south_side  # it was the north one
    assert (
        transit._ride_to(schedule, from_north, herndon, None, 15.0).legs[0].coordinates[-1]
        == north_side
    )
    home = transit._ride_from(schedule, from_south, herndon, None, 15.0)
    assert home.legs[-1].coordinates[0] == south_side
    # A station with one elevator known keeps the map's.
    one = next(s for s in schedule.stops if s.name == "Addison Road-Seat Pleasant" and s.rail)
    assert transit._bike_entrance(one, from_south) == one.bike_entrance


def test_the_typical_timetable_has_the_maps_stations_and_the_documented_run_times() -> None:
    # The map's 98 stations, each with the bike entrance the GTFS build would give it.
    assert TYPICAL["stations"] == build.metro_stations()
    names = {s["name"] for s in TYPICAL["stations"]}
    served = {name for service in TYPICAL["services"] for name in service["stations"]}
    assert served == names and len(names) == 98
    points = {s["name"]: s["point"] for s in TYPICAL["stations"]}
    for service in TYPICAL["services"]:
        stations = service["stations"]
        assert service["to"] == stations[-1] and len(service["run_s"]) == len(stations) - 1
        hops = zip(stations, stations[1:], strict=False)
        for (a, b), run in zip(hops, service["run_s"], strict=True):
            metres = build.distance_m(points[a], points[b])
            assert run == max(90, round(metres / TYPICAL_SPEED_MS / 10) * 10), (a, b)
    assert set(TYPICAL["lines"]) == {s["line"] for s in TYPICAL["services"]}
    for line, about in TYPICAL["lines"].items():
        assert about["info"] == f"https://www.wmata.com/ridertools/line/{line.lower()}/info"
    # Red, end to end: about an hour.
    red = next(s for s in TYPICAL["services"] if s["line"] == "Red")
    assert 55 <= sum(red["run_s"]) / 60 <= 70


def test_typical_trains_run_from_opening_to_closing_at_each_bands_interval() -> None:
    weekday = transit.typical_departures(TYPICAL, "Red", "monday-thursday")
    # Opens 5:00 am, every 6 min; every 4-5 min (4.5) from 7 am; the last before midnight.
    assert weekday[:3] == [300, 306, 312]
    rush = [t for t in weekday if 7 * 60 <= t < 9 * 60]
    assert len(rush) == 27 and weekday[-1] < 24 * 60
    friday = transit.typical_departures(TYPICAL, "Red", "friday")
    assert 25 * 60 < friday[-1] < 26 * 60  # Friday closes at 2 am
    sunday = transit.typical_departures(TYPICAL, "Orange", "sunday")
    assert sunday[0] == 6 * 60 and sunday[-1] - sunday[-2] == 10  # Orange, Sunday late night
    assert transit.typical_day_type(date(2026, 10, 16)) == "friday"
    assert transit.typical_day_type(date(2026, 11, 26)) == "sunday"  # Thanksgiving


def test_the_typical_wait_is_half_the_interval_or_the_time_to_the_first_or_last_train() -> None:
    assert transit.typical_wait_min(480, [483, 489, 495, 501]) == (3, 6)
    assert transit.typical_wait_min(270, [300, 306, 312]) == (30, 6)  # before opening
    assert transit.typical_wait_min(1430, [1435]) == (5, None)  # the last train
    assert transit.typical_first(270, [300, 306, 312]) == 300
    assert transit.typical_first(480, [483, 489, 495, 501]) is None
    assert transit.typical_first(1430, [1435]) is None


def test_before_metro_opens_the_step_names_the_first_train() -> None:
    # #111's review: at 4:50 am not "every 6 min, scheduled; about 30 min wait".
    typical = without_metro_gtfs()
    plan = plan_bike(typical, CAPITOL_HILL, DOWNTOWN, at(2026, 9, 30, 4, 50))
    metro = next(o for o in plan.options if o.scheduled)
    leg = transit_legs(metro)[0]
    words = leg.words()
    assert "(first train 5:" in words and " am scheduled; about " in words
    assert "every" not in words and leg.depart is None
    # Once Metro runs, the interval again.
    later = plan_bike(typical, CAPITOL_HILL, DOWNTOWN, at(2026, 9, 30, 12, 0))
    assert "every " in transit_legs(next(o for o in later.options if o.scheduled))[0].words()


def test_a_holiday_on_typical_metro_says_its_sunday_timetable() -> None:
    # #111's review: typical Metro has no holiday timetable; a holiday runs its Sunday one.
    typical = without_metro_gtfs(date(2026, 11, 20))
    plan = plan_bike(typical, CAPITOL_HILL, DOWNTOWN, at(2026, 11, 26, 12, 0))
    metro = next(o for o in plan.options if o.scheduled)
    assert {leg.system for leg in transit_legs(metro)} == {"Metro"}
    notes = transit.block(transit.choose(plan, metro.key), typical)["notes"]
    assert "Holiday: Metro on its Sunday timetable." in notes
    assert transit.HOLIDAY_WORDS not in notes


def test_with_no_wmata_gtfs_metro_runs_its_typical_timetable_and_the_gtfs_replaces_it(
    schedule,
) -> None:
    typical = without_metro_gtfs()
    ids = [s.id for s in typical.systems]
    # Metro is added on its typical timetable; Metrobus stays out.
    assert ids == ["marc", "mta-light-rail", "wmata-rail"] and typical.systems[-1].typical
    assert typical.start == date(2026, 9, 28) and len(typical.services[-1]) == typical.days
    # A schedule with WMATA's rail GTFS is left as it is.
    assert transit.with_typical_metro(schedule) is schedule


def test_a_metro_trip_on_the_typical_timetable_has_no_departure_and_says_scheduled() -> None:
    typical = without_metro_gtfs()
    plan = plan_bike(typical, CAPITOL_HILL, DOWNTOWN, at(2026, 9, 30, 12, 0))
    metro = next(o for o in plan.options if not o.direct)
    legs = transit_legs(metro)
    assert [leg.system for leg in legs] == ["Metro"]
    assert legs[0].depart is None and 0 < legs[0].wait_s <= 6 * 60
    # The same word as a timetable's, and the interval, never a departure.
    assert ", scheduled; about " in legs[0].words() and legs[0].every is not None
    out = transit.block(transit.choose(plan, metro.key), typical)
    assert out["departure"] is None
    step = next(s for s in out["steps"] if s["mode"] == "metro")
    assert step["source"] == "scheduled" and step["departs"] is None and step["every_min"]
    # Its credit names it typical service; no separate note says so.
    assert out["credits"] == ["WMATA, wmata.com (typical service)"]
    assert not any("typical" in note for note in out["notes"])
    # Nothing mentions Metrobus.
    direct = transit.block(transit.choose(plan, "direct"), typical)
    assert not any("bus" in note.lower() for note in out["notes"] + direct["notes"])


def test_typical_metro_is_out_of_service_after_closing_and_closes_no_station() -> None:
    typical = without_metro_gtfs()
    # Tuesday 2:30 am (Monday's service day closed at midnight).
    plan = plan_bike(typical, CAPITOL_HILL, DOWNTOWN, at(2026, 9, 29, 2, 30))
    assert not any(leg.system == "Metro" for o in plan.options for leg in o.legs)
    sunday = transit.closed_stations(typical, transit.moment_of(at(2026, 10, 4, 12, 0)))
    assert not [c for c in sunday if c.system.id == "wmata-rail"]


def test_with_no_schedule_installed_metro_alone_runs_on_its_typical_timetable(tmp_path) -> None:
    alone = transit.load(tmp_path / "none.json", date(2030, 3, 6))
    assert [s.id for s in alone.systems] == ["wmata-rail"] and alone.covers(date(2030, 3, 6))
    plan = transit.plan_bikeshare(
        alone, CAPITOL_HILL, DOWNTOWN, at(2030, 3, 6, 9, 0), Straight(), NO_DOCKS
    )
    assert any(leg.system == "Metro" for o in plan.options for leg in o.legs if leg.transit)
    # A schedule built without WMATA gets Metro's typical timetable when it is loaded.
    path = tmp_path / "schedule.json"
    feeds = {k: v for k, v in FEEDS.items() if not k.startswith("wmata-")}
    path.write_text(json.dumps(build.build(feeds, date(2026, 9, 28))[0]))
    assert [s.id for s in transit.load(path, date(2026, 10, 1)).systems] == [
        "marc",
        "mta-light-rail",
        "wmata-rail",
    ]
    assert [s.id for s in transit.load(path, date(2026, 10, 12)).systems] == [
        "marc",
        "mta-light-rail",
        "wmata-rail",
    ]


def test_an_expired_schedule_keeps_metro_on_its_typical_timetable(tmp_path) -> None:
    # #111's review: the typical timetable needs no refresh, so Metro stays when the file runs out.
    path = tmp_path / "transit-schedule.json"
    path.write_text(built(date(2026, 9, 28))[0])
    after_end = date(2026, 11, 20)  # the file ends 2026-11-11
    schedule = transit.load(path, after_end)
    assert [s.id for s in schedule.systems] == ["wmata-rail"] and schedule.covers(after_end)
    plan = plan_bike(schedule, CAPITOL_HILL, DOWNTOWN, at(2026, 11, 20, 12, 0))
    assert any(leg.system == "Metro" for o in plan.options for leg in transit_legs(o))
    assert plan.notes[-1] == (
        "Only Metro is planned: the other timetables installed cover September 28 to"
        " November 11, 2026."
    )
    # A date before the file's window says the same, and is as true.
    before = transit.load(path, date(2026, 9, 1))
    assert [s.id for s in before.systems] == ["wmata-rail"]
    assert "cover September 28 to November 11, 2026." in before.note
    # The note is worded when read: the same cached schedule says it in Spanish to a Spanish plan.
    from routemaker import lang

    with lang.speaking("es"):
        assert "cubren del 28 de septiembre al 11 de noviembre de 2026." in before.note
    # The operator is still told to rebuild it.
    assert "ran out on 2026-11-11" in transit.schedule_alert(path, after_end)
    # Within its window, the file itself.
    assert transit.load(path, date(2026, 10, 1)).systems[0].id == "wmata-rail"
    assert len(transit.load(path, date(2026, 10, 1)).systems) > 1


def _feeds_with_marc_ending(tmp_path, end: str) -> dict:
    """The fixture's feeds with MARC's timetable ending on `end` (YYYYMMDD).

    Its calendar_dates.txt is kept, Thanksgiving's `WE,20261126,1` (weekend service added on a
    date after the end) and all. This used to empty it, which hid that one late added date made
    the feed's last day 2026-11-26, so MARC was struck through as "no service today" from
    2026-10-21 with the operator's alert quiet (hunt M1)."""
    marc = tmp_path / "marc"
    shutil.copytree(DATA / "marc", marc)
    calendar = marc / "calendar.txt"
    calendar.write_text(calendar.read_text().replace("20271231", end))
    assert "WE,20261126,1" in (marc / "calendar_dates.txt").read_text()
    return {**FEEDS, "marc": marc}


def _feed_folder(tmp_path, name: str, calendar: list[str], dates: list[str], trips: list[str]):
    folder = tmp_path / name
    folder.mkdir()
    head = "service_id,monday,tuesday,wednesday,thursday,friday,saturday,sunday,start_date,end_date"
    (folder / "calendar.txt").write_text("\n".join([head, *calendar]) + "\n")
    (folder / "calendar_dates.txt").write_text(
        "\n".join(["service_id,date,exception_type", *dates]) + "\n"
    )
    (folder / "trips.txt").write_text("\n".join(["route_id,service_id,trip_id", *trips]) + "\n")
    return folder


def test_a_space_before_a_holidays_service_id_still_changes_that_day(tmp_path) -> None:
    """Ride On's calendar_dates.txt writes " 3,20261225,1": read with the space, Christmas ran the
    full weekday timetable."""
    folder = _feed_folder(
        tmp_path,
        "spaced",
        ["1,1,1,1,1,1,0,0,20261201,20261231", "3,0,0,0,0,0,0,1,20261201,20261231"],
        [" 1,20261225,2", " 3,20261225,1"],
        [f"R,1,wk{i}" for i in range(9)] + [f"R,3,su{i}" for i in range(4)],
    )
    with build.open_feed(folder) as feed:
        trips = build.daily_trips(feed)
    assert trips[date(2026, 12, 24)] == 9
    assert trips[date(2026, 12, 25)] == 4


def test_a_late_added_date_or_special_service_does_not_hide_the_end_of_regular_service(
    tmp_path,
) -> None:
    """Hunt M1: the last day was the max() of every end date and added date, so one late date
    hid an ended timetable. Now it is the end of regular service."""
    trips = [f"R,WK,wk{i}" for i in range(40)] + [f"R,WE,we{i}" for i in range(12)]
    # The regular services end 2026-10-20; Thanksgiving adds weekend service on 2026-11-26.
    holiday = _feed_folder(
        tmp_path,
        "holiday",
        ["WK,1,1,1,1,1,0,0,20260101,20261020", "WE,0,0,0,0,0,1,1,20260101,20261020"],
        ["WE,20261126,1"],
        trips,
    )
    with build.open_feed(holiday) as feed:
        assert build.last_service_day(feed) == date(2026, 10, 20)  # it was 2026-11-26
        assert build.stray_service_days(build.daily_trips(feed), date(2026, 10, 20)) == [
            date(2026, 11, 26)
        ]
    # One special service id with two trips and a far end date is not the timetable's end.
    special = _feed_folder(
        tmp_path,
        "special",
        ["WK,1,1,1,1,1,0,0,20260101,20261020", "EV,1,1,1,1,1,1,1,20260101,20270630"],
        [],
        [*trips[:40], "R,EV,ev0", "R,EV,ev1"],
    )
    with build.open_feed(special) as feed:
        assert build.last_service_day(feed) == date(2026, 10, 20)  # it was 2027-06-30
    # Back-to-back timetables, the next one published in the same feed: the end is the next's.
    next_one = _feed_folder(
        tmp_path,
        "next",
        ["WK,1,1,1,1,1,0,0,20260101,20261020", "WK2,1,1,1,1,1,0,0,20261021,20270331"],
        ["WK2,20261126,2"],
        [*trips[:40], *(f"R,WK2,n{i}" for i in range(30))],
    )
    with build.open_feed(next_one) as feed:
        assert build.last_service_day(feed) == date(2027, 3, 31)


def test_a_system_whose_feed_ends_inside_the_window_is_left_out_after_it_not_closed(
    tmp_path,
) -> None:
    """pipeline-1 + TB-1: MARC's feed ends 2026-10-20, inside the window to 2026-11-11. Past
    it MARC is not covered: no plan, no struck-through station, a note; the alert counts down
    to MARC's end, not the file's."""
    doc, report = build.build(
        _feeds_with_marc_ending(tmp_path, "20261020"), date(2026, 9, 28), days=45
    )
    marc = next(s for s in doc["systems"] if s["id"] == "marc")
    assert marc["last_day"] == "2026-10-20"
    ends = [line for line in report if line.startswith("marc: its timetable ends 2026-10-20")]
    # And the build still says what runs after the end, left out with it.
    assert len(ends) == 1 and "the last 2026-11-26" in ends[0]
    assert all(s["last_day"] == "2027-12-31" for s in doc["systems"] if s["id"] != "marc")
    path = tmp_path / "transit-schedule.json"
    path.write_text(json.dumps(doc))

    before = transit.load(path, date(2026, 10, 20))
    assert "marc" in [s.id for s in before.systems] and before.note == ""
    # 1:30 am on the 21st is still the 20th's service day: that night's trains stay planned.
    owl = transit.load(path, transit.moment_of(at(2026, 10, 21, 1, 30)).service_day)
    assert "marc" in [s.id for s in owl.systems] and owl.note == ""
    after = transit.load(path, date(2026, 10, 21))
    assert "marc" not in [s.id for s in after.systems]
    assert "wmata-rail" in [s.id for s in after.systems], "the others are still planned"
    assert after.note == (
        "MARC is not planned for this date: its installed timetable ends October 20, 2026."
    )
    weekday = transit.closed_stations(after, transit.moment_of(at(2026, 10, 21, 12, 0)))
    assert not [c for c in weekday if c.system.id == "marc"], "not covered is not closed"
    plan = plan_bike(after, NOMA, BALTIMORE, at(2026, 10, 21, 12, 0))
    assert not any(leg.system == "MARC" for o in plan.options for leg in transit_legs(o))
    assert after.note in plan.notes
    # Said of a trip near its stops alone.
    assert after.note_by(NOMA, [-80.0, 40.44]) == after.note
    assert after.note_by([-80.0, 40.44], [-79.95, 40.44]) == ""
    # A station is ridden to from further off than a bus stop is.
    ridden = [NOMA[0], NOMA[1] + 0.036]  # 2.5 mi [4 km] north
    assert after.note_by(ridden) == ""
    assert after.note_by(ridden, reach_m=transit.BIKE_TO_STATION_M) == after.note

    assert "MARC's timetable runs out on 2026-10-20, 3 day(s) left" in transit.schedule_alert(
        path, date(2026, 10, 18)
    )
    assert "MARC's timetable ran out on 2026-10-20" in transit.schedule_alert(
        path, date(2026, 10, 25)
    )
    # Three weeks ahead the alert starts; before that, nothing.
    assert "20 day(s) left" in transit.schedule_alert(path, date(2026, 10, 1))
    assert transit.schedule_alert(path, date(2026, 9, 30)) is None


def test_a_second_search_of_a_day_is_not_given_the_firsts_answers(schedule) -> None:
    """The answers were kept by the id of the stops wanted, which a new set can have once the
    first is let go: a plan past a busy stretch, which searches twice, then failed now and then."""
    moment = transit.moment_of(at(2026, 9, 30, 8, 0))
    everywhere = transit._Day(schedule, moment, bike=False).reach(0, moment.minute)
    one, other = list(everywhere)[:2]
    day = transit._Day(schedule, moment, bike=False)
    for stop in (one, one, other) * 50:
        # Let go at once, so the next has its place in memory, and its id, sooner or later.
        assert set(day.reach(0, moment.minute, None, frozenset({stop}))) == {stop}


def test_a_refreshed_schedule_lets_the_old_ones_copies_go(tmp_path) -> None:
    # Each trimmed copy and map-stop list holds a schedule: a refresh must not keep the old one.
    doc, _report = build.build(_feeds_with_marc_ending(tmp_path, "20261020"), date(2026, 9, 28))
    path = tmp_path / "transit-schedule.json"
    path.write_text(json.dumps(doc))
    old = transit.load(path, date(2026, 10, 21))
    assert any(v[1] is old for v in transit._trimmed.values())

    path.write_text(json.dumps(doc))
    os.utime(path, (1_900_000_000, 1_900_000_000))
    new = transit.load(path, date(2026, 10, 21))
    assert new is not old
    assert not any(v[1] is old for v in transit._trimmed.values())
    for day in range(21, 31):
        transit.load(path, date(2026, 10, day))
    assert len(transit._trimmed) <= transit.TRIMMED_KEPT
    for _ in range(transit.MAP_STOPS_KEPT + 1):
        transit.map_stops(transit.parse(doc), (-180, -90, 180, 90), 16)
    assert len(transit._map_stops) <= transit.MAP_STOPS_KEPT


def test_a_metro_gtfs_that_ends_early_gives_way_to_the_typical_timetable(tmp_path) -> None:
    rail = tmp_path / "wmata-rail"
    shutil.copytree(DATA / "wmata-rail", rail)
    calendar = rail / "calendar.txt"
    calendar.write_text(calendar.read_text().replace("20271231", "20261020"))
    (rail / "calendar_dates.txt").write_text("service_id,date,exception_type\n")
    path = tmp_path / "transit-schedule.json"
    path.write_text(json.dumps(build.build({**FEEDS, "wmata-rail": rail}, date(2026, 9, 28))[0]))

    after = transit.load(path, date(2026, 10, 21))
    metro = [s for s in after.systems if s.id == "wmata-rail"]
    assert len(metro) == 1 and metro[0].typical
    assert after.note.startswith("Metro is not planned for this date")


@pytest.mark.parametrize(
    ("depart_at", "when"),
    [
        ("2026-10-03T10:00:00-04:00", "weekend"),  # Saturday 10 am, asked on a Wednesday
        ("2026-10-06T08:00:00-04:00", "weekday_rush"),  # Tuesday 8 am
    ],
)
def test_depart_at_sets_the_bike_legs_ride_time_too(
    monkeypatch, settings, tmp_path, depart_at, when
) -> None:
    """Hunt M2: `depart_at` picked the timetable's day, but the candidates' junction waits and
    busy roads, the walks' closures and the answer's line were planned for now (a Wednesday
    noon here: weekday off-peak on the standard graph). They follow the departure now; a ride
    time the rider set still wins."""
    path = tmp_path / "transit-schedule.json"
    path.write_text(built(date(2026, 9, 28))[0])
    settings.TRANSIT_SCHEDULE_PATH = path
    pinned = datetime(2026, 9, 30, 12, 0, tzinfo=ZONE)  # Wednesday midday
    monkeypatch.setattr(routing.timezone, "now", lambda: pinned)
    seen: dict = {}

    def services(*_args, **kwargs):
        seen.setdefault("services", kwargs.get("when"))
        return Straight()

    monkeypatch.setattr(transit, "RoutingServices", services)

    def foot_zones(points, setting, **kwargs):
        seen["foot"] = (setting, kwargs.get("at"))
        return None, []

    monkeypatch.setattr(api.work_zones, "foot_zones", foot_zones)

    class Planned(Exception):
        pass

    def plan(points, preset, dials, *args, **kwargs):
        seen["dials"] = (dials.when, dials.zones_at)
        raise Planned

    monkeypatch.setattr(routing, "plan", plan)
    departs = datetime.fromisoformat(depart_at)
    for asked, expected in ((None, when), ("weekday_offpeak", "weekday_offpeak")):
        seen.clear()
        body = api.RouteIn(
            points=[CAPITOL_HILL, DOWNTOWN],
            preset=presets.BIKE_TRANSIT,
            depart_at=depart_at,
            **({"when": asked} if asked else {}),
        )
        try:
            api._transit_body(body, None)
        except Planned:
            pass
        # Before: weekday_offpeak (now's) for all three, and the line's closures at the dial's.
        assert seen["services"] == expected
        assert seen["foot"] == (expected, departs)
        assert seen["dials"] == (expected, departs)


# --- POST /api/route and GET /api/transit/closures ----------------------------------------------

db = pytest.mark.django_db


@pytest.fixture
def installed(tmp_path, settings, monkeypatch):
    """The schedule installed where the API reads it, and the bike legs' router straight lines."""
    path = tmp_path / "transit-schedule.json"
    path.write_text(built(date(2026, 9, 28))[0])
    settings.TRANSIT_SCHEDULE_PATH = path
    monkeypatch.setattr(transit, "RoutingServices", lambda *_args, **_kwargs: Straight())
    return path


def post_transit(client, points, preset=presets.BIKE_TRANSIT, **extra):
    body = {"points": points, "preset": preset, **extra}
    return client.post("/api/route", data=json.dumps(body), content_type="application/json")


@pytest.fixture
def fresh_zones():
    from core import workzones

    workzones.forget()
    yield
    workzones.forget()


def store_zones(zones) -> None:
    from datetime import UTC

    from core import workzones
    from core.models import BikeshareFeedCache

    BikeshareFeedCache.objects.create(
        key=workzones.KEY,
        payload={"feeds": {"md": {"read_at": datetime.now(UTC).isoformat(),
                                  "zones": [z.to_json() for z in zones]}}},
        fetched_at=datetime.now(UTC),
    )  # fmt: skip


def shut_on_foot(zone_id, zone_line):
    from datetime import UTC, timedelta

    from routemaker import workzones as wz

    until = datetime.now(UTC) + timedelta(days=30)
    return wz.Zone(zone_id, "md", wz.CLOSED, 0, tuple(zone_line), "Side Road", None, None, until,
                   on_foot=True)  # fmt: skip


@db
@pytest.mark.usefixtures("weekday_clock")
class TestApi:
    def test_the_answer_lists_the_options_and_routes_the_chosen_ones_first_ride(
        self, client, segments, router, installed
    ) -> None:
        fake = router(standard_router())
        response = post_transit(client, [CAPITOL_HILL, DOWNTOWN])
        assert response.status_code == 200, response.content
        body = response.json()
        assert set(body) == CONTRACT_KEYS
        trip = body["transit"]
        assert trip["mode"] == "bike-transit"
        assert [o["direct"] for o in trip["options"]].count(True) == 1
        assert trip["options"][0]["chosen"] and trip["key"] == trip["options"][0]["key"]
        assert "route" in fake.endpoints()
        metro = next(o for o in trip["options"] if not o["direct"])
        again = post_transit(client, [CAPITOL_HILL, DOWNTOWN], transit_option=metro["key"])
        chosen = again.json()["transit"]
        assert chosen["key"] == metro["key"] and chosen["scheduled"]
        assert [s["mode"] for s in chosen["steps"]] == ["ride", "enter", "metro", "exit", "ride"]
        assert chosen["steps"][0]["seconds"] == round(again.json()["duration_s"])
        # Midday (the pinned clock): Orange every 12 minutes, so a 6-minute wait.
        assert chosen["steps"][2]["wait_s"] == 360 and chosen["band"] == "midday"

    def test_a_trip_with_a_stop_is_each_legs_best_trip_one_after_another(
        self, client, segments, router, installed
    ) -> None:
        """Stephen, 2026-11-03 ("Each stop starts a new trip"): the rider gets off at the stop,
        and the leg on from it is planned as a trip of its own, leaving as the first arrives."""
        router(standard_router())
        first = post_transit(client, [CAPITOL_HILL, MALL]).json()["transit"]
        second = post_transit(client, [MALL, DOWNTOWN]).json()["transit"]
        response = post_transit(client, [CAPITOL_HILL, MALL, DOWNTOWN])
        assert response.status_code == 200, response.content
        assert set(response.json()) == CONTRACT_KEYS
        trip = response.json()["transit"]
        # One option, the two legs' best keys joined; never "riding the whole way".
        assert trip["key"] == f"{first['key']}{transit.STOPS_KEY_SEP}{second['key']}"
        assert len(trip["options"]) == 1 and trip["options"][0]["chosen"]
        assert not trip["direct"]
        modes = [s["mode"] for s in trip["steps"]]
        assert modes == [s["mode"] for s in first["steps"]] + [s["mode"] for s in second["steps"]]
        # The first leg ends at its stop, named so; only the first leg's line is the route's line.
        before = len(first["steps"])
        assert trip["stop_steps"] == [before] and first["stop_steps"] == []
        assert trip["steps"][before - 1]["to"] == "stop 1"
        assert [s["route_line"] for s in trip["steps"]].count(True) == 1
        # Again with the joined key (a link reopened): the same trip.
        again = post_transit(client, [CAPITOL_HILL, MALL, DOWNTOWN], transit_option=trip["key"])
        assert again.json()["transit"]["key"] == trip["key"]

    def test_a_walk_with_a_stop_walks_each_leg(self, client, segments, router, installed) -> None:
        router(standard_router())
        response = post_transit(client, [CAPITOL_HILL, MALL, DOWNTOWN], presets.WALK)
        assert response.status_code == 200, response.content
        trip = response.json()["transit"]
        assert [s["mode"] for s in trip["steps"]] == ["walk", "walk"]
        assert trip["steps"][0]["route_line"] and trip["steps"][0]["to"] == "stop 1"
        # The rest planned again from a stop of the plan's: the next keeps its number.
        rest = post_transit(client, [CAPITOL_HILL, MALL, DOWNTOWN], presets.WALK, stops_done=1)
        assert rest.json()["transit"]["steps"][0]["to"] == "stop 2"
        assert trip["steps"][1]["coordinates"]

    @pytest.mark.usefixtures("fresh_zones")
    def test_a_closure_on_a_later_walk_is_said_and_not_counted_as_routed_round(
        self, client, segments, router, installed
    ) -> None:
        """Audit 2026-11-05: only the answer's own line (the first walk) was checked; the walk
        on from the stop goes through a closure (the walks here are straight lines, as a walk
        with no way round falls back to), and the trip says so."""
        from routemaker import workzones as wz

        # On the walk from MALL up to DOWNTOWN, clear of both ends.
        on_second = [(-77.0300, 38.8895), (-77.0300, 38.8935)]
        store_zones([shut_on_foot("md-second", on_second)])
        router(standard_router())
        response = post_transit(client, [CAPITOL_HILL, MALL, DOWNTOWN], presets.WALK)
        assert response.status_code == 200, response.content
        body = response.json()
        assert [s["mode"] for s in body["transit"]["steps"]] == ["walk", "walk"]
        assert body["work_zones"]["routed_round"] == 0
        said = wz.heads_up(shut_on_foot("md-second", on_second))
        assert said in body["transit"]["notes"]
        row = next(r for r in body["work_zones"]["closures"] if r["id"] == "md-second")
        assert row["effect"] != wz.ROUTED_ROUND

    @pytest.mark.parametrize("preset", [presets.BIKE_TRANSIT, presets.BIKESHARE_TRANSIT])
    @pytest.mark.usefixtures("fresh_zones")
    def test_the_walks_of_a_bike_and_transit_trip_go_round_closures_shut_on_foot(
        self, client, segments, router, installed, monkeypatch, preset
    ) -> None:
        """Incomplete #967 (audit 2026-11-05): the walks to and from the bike or the docks were
        walked through a closed sidewalk and the roads the rider marked closed."""
        from routemaker import workzones as wz

        shut = [(-77.0100, 38.8900), (-77.0100, 38.8930)]
        marked = [[-77.02, 38.89], [-77.02, 38.892]]
        store_zones([shut_on_foot("md-shut", shut)])
        seen = []

        def services(until, leg_preset, **options):
            seen.append(options)
            return Straight()

        monkeypatch.setattr(transit, "RoutingServices", services)
        monkeypatch.setattr(gbfs.client, "snapshot", lambda: SHARE)
        router(standard_router())
        response = post_transit(client, [CAPITOL_HILL, DOWNTOWN], preset, blocked_lines=[marked])
        assert response.status_code == 200, response.content
        # The rider's road trimmed 20 m at each end as a closure is (hunt K4/Q2, 2026-11-08).
        ring = wz.polygon(shut_on_foot("md-shut", shut))
        blocked = wz.line_ring(marked, wz.TRIM_M)
        for options in seen:
            assert options["walk_exclude"] == [ring, blocked]
            assert options["walk_keep"] == [blocked]
            # Hunt 2, C3: the trip's rides go round the closure (shut to bicycles too) and the
            # marked road, as its line does; before, through both.
            assert options["ride_exclude"] == [ring, blocked]
            assert options["ride_keep"] == [blocked]

    def test_a_trip_asked_for_that_is_no_longer_running_is_said_gone(
        self, client, segments, router, installed
    ) -> None:
        """Review of v0.18.0 (S4): a ride checking its trip (frontend lib/tripCheck.ts) asks
        for it by key; where it is in none of the options (missed, cancelled), the best is
        chosen and the answer says the trip asked for is gone, so the rider is told "Your
        trip is no longer running as planned" rather than switched quietly."""
        router(standard_router())
        first = post_transit(client, [CAPITOL_HILL, DOWNTOWN]).json()["transit"]
        assert first["asked_gone"] is False
        metro = next(o for o in first["options"] if not o["direct"])
        kept = post_transit(client, [CAPITOL_HILL, DOWNTOWN], transit_option=metro["key"])
        assert kept.status_code == 200, kept.content
        assert kept.json()["transit"]["key"] == metro["key"]
        assert kept.json()["transit"]["asked_gone"] is False
        gone = post_transit(client, [CAPITOL_HILL, DOWNTOWN], transit_option="no-such-trip")
        assert gone.status_code == 200, gone.content
        trip = gone.json()["transit"]
        assert trip["asked_gone"] is True
        assert trip["key"] != "no-such-trip" and trip["key"] == first["key"]

    def test_a_novice_hop_is_planned_past_the_busy_stretch(
        self, client, segments, router, installed, monkeypatch
    ) -> None:
        """v0.11.0: the owner, 2026-10-21, "We might also want to offer transit to avoid
        particularly problematic sections". The busy stretch's ends (`novice.busiest`'s
        `from` and `to`) sent as `novice_hop`: the trip boarding near one and getting off
        near the other is offered and planned, marked `hop`."""
        monkeypatch.setattr(transit, "RoutingServices", lambda *a, **k: Straight())
        router(standard_router())
        response = post_transit(client, [EAST, WEST], novice_legs=True, novice_hop=HOP)
        assert response.status_code == 200, response.content
        trip = response.json()["transit"]
        hops = [o for o in trip["options"] if o["hop"]]
        assert len(hops) == 1 and hops[0]["chosen"] and trip["key"] == hops[0]["key"]
        # The trip's lines say no walks past busy stretches: the trip is how it gets past.
        assert not [e for e in response.json()["description"] or [] if e["kind"] == "walk"]
        # Another option, chosen, stays chosen.
        other = next(o["key"] for o in trip["options"] if not o["hop"])
        again = post_transit(
            client, [EAST, WEST], novice_legs=True, novice_hop=HOP, transit_option=other
        )
        assert again.json()["transit"]["key"] == other

    def test_a_novice_hop_goes_with_novice_legs(
        self, client, segments, router, installed, monkeypatch
    ) -> None:
        monkeypatch.setattr(transit, "RoutingServices", lambda *a, **k: Straight())
        fake = router(standard_router())
        response = post_transit(client, [EAST, WEST], novice_hop=HOP)
        assert response.status_code == 400
        assert fake.calls == []
        # A hop outside the area (an edited link) is left out, not refused.
        router(standard_router())
        outside = post_transit(client, [EAST, WEST], novice_legs=True, novice_hop=[[0, 0], HOP[1]])
        assert outside.status_code == 200, outside.content
        assert not any(o["hop"] for o in outside.json()["transit"]["options"])

    @pytest.mark.parametrize("preset", [presets.BIKE_TRANSIT, presets.BIKESHARE_TRANSIT])
    def test_novice_legs_price_the_bike_legs_as_novice_and_nervous(
        self, client, segments, router, installed, monkeypatch, preset
    ) -> None:
        """v0.7.0, Novice and Nervous item 4: the transit options offered beside its route
        plan their bike legs with the same one-level-up pricing; a share bike keeps its pace."""
        from core import gbfs

        seen = []

        def services(until, leg_preset, costing=None, **_options):
            seen.append((leg_preset, costing))
            return Straight()

        monkeypatch.setattr(transit, "RoutingServices", services)
        monkeypatch.setattr(gbfs.client, "snapshot", lambda: SHARE)
        fake = router(standard_router())
        response = post_transit(client, [CAPITOL_HILL, DOWNTOWN], preset, novice_legs=True)
        assert response.status_code == 200, response.content
        assert response.json()["preset"] == preset
        assert response.json()["novice"] is None
        bike = [p["costing_options"].get("bicycle") for _u, p in fake.calls]
        # Its lines ask no walks past busy stretches (those prefer sidewalks): the trip is
        # how it gets past them.
        on_foot = [p for _u, p in fake.calls if p["costing"] == "pedestrian"]
        assert not [p for p in on_foot if "sidewalk_factor" in p["costing_options"]["pedestrian"]]
        assert any(b and b["use_roads"] == 0.0 for b in bike)
        leg_preset, costing = seen[0]
        assert leg_preset == presets.NOVICE
        # The routed lines are priced as the candidates were, so the retiming is at the same
        # pace: a share bike's on Bikeshare + Transit, Novice's own on Bike + Transit.
        line_speeds = {b.get("cycling_speed") for b in bike if b}
        if preset == presets.BIKESHARE_TRANSIT:
            assert costing["bicycle"]["cycling_speed"] == presets.BIKESHARE_CLASSIC_SPEED_KMH
            assert line_speeds == {presets.BIKESHARE_CLASSIC_SPEED_KMH}
        else:
            # Novice's pricing at the rider's sliders (here its own start), as the line's is.
            stress = presets.stress_start(presets.NOVICE)
            assert costing == presets.costing(presets.NOVICE, stress, None)
            novice = presets.costing(presets.NOVICE)["bicycle"].get("cycling_speed")
            assert line_speeds == {novice}

    @pytest.mark.parametrize(
        ("preset", "sent"), [(presets.BIKE_TRANSIT, 70), (presets.BIKESHARE_TRANSIT, 80)]
    )
    def test_novice_legs_are_priced_at_novices_own_sliders_not_the_ones_sent(
        self, client, segments, router, installed, monkeypatch, preset, sent
    ) -> None:
        """Hunt 2, C1: the page (and the MCP tool) offers Novice's transit options with the
        transit ride type's starting dials (70 or 80, hills 0). The legs were priced at them:
        Bike + transit's candidates at use_roads 0.10 with no calm search and flat-indifferent
        hills, and Bikeshare + transit's line at 80 beside candidates at Novice's own. Now both
        are Novice's own (top of the slider, hills NOVICE_HILLS)."""
        from core import gbfs

        seen = []

        def services(until, leg_preset, costing=None, **_options):
            seen.append(costing)
            return Straight()

        monkeypatch.setattr(transit, "RoutingServices", services)
        monkeypatch.setattr(gbfs.client, "snapshot", lambda: SHARE)
        fake = router(standard_router())
        response = post_transit(
            client, [CAPITOL_HILL, DOWNTOWN], preset, novice_legs=True, stress=sent, hills=0
        )
        assert response.status_code == 200, response.content
        novice_hills = presets.use_hills_for(presets.NOVICE_HILLS)
        # Before: 0.10 and use_hills_for(0) on Bike + transit's candidates.
        assert seen[0]["bicycle"]["use_roads"] == 0.0
        assert seen[0]["bicycle"]["use_hills"] == novice_hills
        # Before: the line asked at hills 0 (and stress 80 on Bikeshare + transit). The line's
        # own first route request; the hill search's later asks are priced on their own.
        line = [
            p["costing_options"]["bicycle"]
            for _u, p in fake.calls
            if p["costing"] == "bicycle" and "elevation_interval" in p
        ]
        assert line and line[0]["use_hills"] == novice_hills

    def test_the_trips_other_rides_are_drawn_at_the_riders_sliders(
        self, client, segments, router, installed, monkeypatch
    ) -> None:
        """Hunt 2, C4: the rides drawn for the map (`transit.drawn`) are priced as the
        candidates were, at the rider's sliders, not at the ride type's own 70 and 0."""
        made = []

        def services(until, leg_preset, costing=None, max_calls=None, **options):
            made.append((max_calls, costing, options))
            return Straight()

        monkeypatch.setattr(transit, "RoutingServices", services)
        router(standard_router())
        response = post_transit(client, [CAPITOL_HILL, DOWNTOWN], stress=100, hills=-50)
        assert response.status_code == 200, response.content
        drawn = [c for m, c, _o in made if m == transit.MAX_DRAW_CALLS]
        # Before: None, the ride type's own costing (`presets.costing(BIKE_TRANSIT)`).
        assert drawn and drawn[0] is not None
        assert drawn[0]["bicycle"]["use_roads"] == presets.use_roads_for(100)
        assert drawn[0]["bicycle"]["use_hills"] == presets.use_hills_for(-50)

    @pytest.mark.parametrize(
        ("extra", "graph"),
        [
            ({"when": "weekend"}, "weekend"),
            ({"when": "weekend", "trails_off": True}, "no-trail"),
            ({"when": "weekday_offpeak"}, "standard"),
        ],
    )
    def test_the_candidate_rides_take_the_rides_own_graph(
        self, client, segments, router, installed, monkeypatch, extra, graph
    ) -> None:
        """Hunt 2, C3: the candidates (and the drawn rides) ride the graph the answer's line
        does (`presets.variant_for_ride`); before, always the standard graph."""
        made = []

        def services(until, leg_preset, **options):
            made.append(options)
            return Straight()

        monkeypatch.setattr(transit, "RoutingServices", services)
        router(standard_router())
        response = post_transit(client, [CAPITOL_HILL, DOWNTOWN], **extra)
        assert response.status_code == 200, response.content
        assert made and {o.get("ride_variant") for o in made} == {graph}

    def test_the_candidate_rides_fall_back_where_the_weekend_router_is_not_served(
        self, client, segments, router, installed, monkeypatch
    ) -> None:
        """Hunt 3, T3-3: with the weekend graph not promoted (or down), the candidates ride
        the graph the answer's line falls back to (`routing._served_variant`); before, each
        asked the weekend router, was refused and was timed from the straight line."""
        from core import routing

        made = []

        def services(until, leg_preset, **options):
            made.append(options)
            return Straight()

        monkeypatch.setattr(transit, "RoutingServices", services)
        monkeypatch.setattr(routing, "_is_promoted", lambda variant: variant != "weekend")
        router(standard_router())
        response = post_transit(client, [CAPITOL_HILL, DOWNTOWN], when="weekend")
        assert response.status_code == 200, response.content
        assert made and {o.get("ride_variant") for o in made} == {"standard"}

    def test_own_bike_and_transit_rides_at_the_riders_speed(
        self, client, segments, router, installed, monkeypatch
    ) -> None:
        """Settings' Riding speed (the owner, 2026-10-27): the candidates and the trip's lines
        are timed at the rider's own pace."""
        seen = []

        def services(until, leg_preset, costing=None, **_options):
            seen.append(costing)
            return Straight()

        monkeypatch.setattr(transit, "RoutingServices", services)
        fake = router(standard_router())
        response = post_transit(
            client, [CAPITOL_HILL, DOWNTOWN], presets.BIKE_TRANSIT, cycling_speed_kmh=30.6
        )
        assert response.status_code == 200, response.content
        assert seen[0]["bicycle"]["cycling_speed"] == 30.6
        bike = [p["costing_options"].get("bicycle") for _u, p in fake.calls]
        assert {b.get("cycling_speed") for b in bike if b} == {30.6}

    def test_a_router_too_slow_for_the_answers_line_draws_it_straight_and_says_so(
        self, client, segments, router, installed, monkeypatch, caplog
    ) -> None:
        from core import routing

        router(standard_router())

        def late(*_args, **_kwargs):
            raise routing.DeadlineExceeded("the router did not answer in time")

        monkeypatch.setattr(routing, "plan", late)
        with caplog.at_level(logging.INFO, logger="core.api"):
            response = post_transit(client, [CAPITOL_HILL, DOWNTOWN])
        assert response.status_code == 200, response.content
        body = response.json()
        trip = body["transit"]
        # Not refused: the line is the leg drawn straight, its time the plan's own estimate.
        assert len(body["geometry"]["coordinates"]) == 2 and body["intersections"] is None
        assert api.UNROUTED_NOTE in trip["notes"]
        assert trip["steps"][0]["seconds"] == round(body["duration_s"])
        metro = next(o for o in trip["options"] if not o["direct"])
        again = post_transit(client, [CAPITOL_HILL, DOWNTOWN], transit_option=metro["key"])
        assert again.status_code == 200 and api.UNROUTED_NOTE in again.json()["transit"]["notes"]
        # Each phase's time is logged.
        assert any("search" in r.getMessage() and "line" in r.getMessage() for r in caplog.records)

    def test_depart_at_plans_another_day(self, client, segments, router, installed) -> None:
        router(standard_router())
        response = post_transit(client, [NOMA, BALTIMORE], depart_at="2026-10-03T10:00:00-04:00")
        assert response.status_code == 200, response.content
        trip = response.json()["transit"]
        assert trip["day_type"] == "saturday"
        assert "MARC Camden Line: no weekend service." in trip["notes"]

    def test_an_unreadable_schedule_is_a_503_said_plainly(self, client, router, settings, tmp_path):
        settings.TRANSIT_SCHEDULE_PATH = tmp_path / "broken.json"
        settings.TRANSIT_SCHEDULE_PATH.write_text("{")
        response = post_transit(client, [CAPITOL_HILL, DOWNTOWN])
        assert response.status_code == 503
        assert response.json()["code"] == "transit_unavailable"
        assert response["Retry-After"]
        assert client.get("/api/transit/closures").status_code == 503

    def test_with_no_schedule_installed_metro_runs_on_its_typical_timetable(
        self, client, segments, router, settings, tmp_path, monkeypatch
    ) -> None:
        router(standard_router())
        settings.TRANSIT_SCHEDULE_PATH = tmp_path / "none.json"
        monkeypatch.setattr(transit, "RoutingServices", lambda *_args, **_kwargs: Straight())
        response = post_transit(client, [CAPITOL_HILL, DOWNTOWN])
        assert response.status_code == 200, response.content
        trip = response.json()["transit"]
        metro = next(o for o in trip["options"] if not o["direct"])
        again = post_transit(client, [CAPITOL_HILL, DOWNTOWN], transit_option=metro["key"])
        chosen = again.json()["transit"]
        assert chosen["departure"] is None and "typical service" in chosen["credits"][0]
        closures = client.get("/api/transit/closures", {"at": "2026-10-04T12:00:00"})
        assert closures.status_code == 200 and closures.json()["stations"] == []

    def test_a_share_bike_planned_for_later_says_its_docks_are_counted_now(
        self, client, segments, router, installed, monkeypatch
    ) -> None:
        router(standard_router())
        monkeypatch.setattr(gbfs.client, "snapshot", lambda: SHARE)
        said = transit.far_dock_words("8th & D St SE")
        for leaves, noted in (
            ({}, False),
            ({"depart_at": "2026-10-01T08:00:00-04:00"}, True),
        ):
            response = post_transit(
                client,
                [CAPITOL_HILL, DOWNTOWN],
                presets.BIKESHARE_TRANSIT,
                transit_option=transit.DIRECT,
                **leaves,
            )
            assert response.status_code == 200, response.content
            trip = response.json()["transit"]
            assert trip["steps"][0]["mode"] == "take" and trip["steps"][0]["to"] == "8th & D St SE"
            assert (said in trip["notes"]) is noted

    def test_walking_the_whole_way_is_the_walk_itself_on_the_map(
        self, client, segments, router, installed, monkeypatch
    ) -> None:
        fake = router(standard_router())
        monkeypatch.setattr(gbfs.client, "snapshot", lambda: SHARE)
        response = post_transit(
            client, [CAPITOL_HILL, NEAR_CAPITOL_HILL], presets.BIKESHARE_TRANSIT
        )
        assert response.status_code == 200, response.content
        options = response.json()["transit"]["options"]
        walk = next(o for o in options if o["walk"])
        assert all("legs" in o for o in options) and walk["legs"][0]["mode"] == "walk"
        calls = len(fake.calls)
        again = post_transit(
            client,
            [CAPITOL_HILL, NEAR_CAPITOL_HILL],
            presets.BIKESHARE_TRANSIT,
            transit_option=walk["key"],
        )
        assert again.status_code == 200, again.content
        body = again.json()
        assert body["transit"]["key"] == transit.WALK_ONLY
        assert body["transit"]["summary"].endswith("walking.")
        # The line is the walk (the pedestrian router's), timed at walking pace; no bike route.
        assert body["geometry"]["coordinates"] == [CAPITOL_HILL, NEAR_CAPITOL_HILL]
        assert body["duration_s"] == pytest.approx(body["transit"]["total_s"], abs=1)
        assert len(fake.calls) == calls

    def test_a_bikeshare_trips_walks_are_walked_not_ridden_on_the_map(
        self, client, segments, router, installed, monkeypatch
    ) -> None:
        # The route line of walk, Metro, walk is a walk: the pedestrian router's, never the
        # bike's, and the other walk is walked too, each timed as walked (hunt 4, X4-1).
        fake = router(standard_router())
        monkeypatch.setattr(gbfs.client, "snapshot", lambda: NO_DOCKS)
        services = Bendy()
        monkeypatch.setattr(transit, "RoutingServices", lambda *_args, **_kwargs: services)
        response = post_transit(client, [CAPITOL_HILL, DOWNTOWN], presets.BIKESHARE_TRANSIT)
        assert response.status_code == 200, response.content
        body = response.json()
        trip = body["transit"]
        assert [s["mode"] for s in trip["steps"]] == ["walk", "enter", "metro", "exit", "walk"]
        assert "route" not in fake.endpoints()
        first, last = trip["steps"][0], trip["steps"][-1]
        assert first["route_line"] and len(body["geometry"]["coordinates"]) == 3
        assert body["duration_s"] == pytest.approx(first["seconds"], abs=1)
        assert not last["route_line"] and len(last["coordinates"]) == 3
        # Each walk at the walked time (Straight's: the straight line at 3 mph).
        walked = transit._distance(CAPITOL_HILL, body["geometry"]["coordinates"][-1])
        assert first["seconds"] == pytest.approx(walked / (transit.WALK_SPEED_KMH / 3.6), abs=1)
        # The same trip drawn straight (the router not answering): its walks estimated from
        # the straight line times DETOUR, so slower than walked.
        monkeypatch.setattr(
            transit, "RoutingServices", lambda *_args, **_kwargs: Bendy(answers=False)
        )
        straight = post_transit(client, [CAPITOL_HILL, DOWNTOWN], presets.BIKESHARE_TRANSIT)
        again = straight.json()
        assert len(again["transit"]["steps"][-1]["coordinates"]) == 2
        assert len(again["geometry"]["coordinates"]) == 2
        assert again["transit"]["steps"][0]["seconds"] == pytest.approx(
            first["seconds"] * transit.DETOUR, abs=1
        )
        assert again["transit"]["total_s"] > trip["total_s"]

    def test_a_walk_transit_line_walked_after_the_search_is_timed_as_walked(
        self, client, segments, router, installed, monkeypatch
    ) -> None:
        # Hunt 4, X4-1: a walk the search could not walk (its router budget spent) was walked
        # for the line, 2.0 mi, and kept its 0.6 mi straight line's estimate: the trip was
        # promised in less time than its first walk alone.
        router(standard_router())

        class Slow(Straight):
            def walk(self, a, b):
                found = super().walk(a, b)
                return replace(found, seconds=found.seconds * 3.0)

        made = iter([NoWalks(), Slow(), Slow()])
        monkeypatch.setattr(transit, "RoutingServices", lambda *_args, **_kwargs: next(made))
        response = post_transit(client, [CAPITOL_HILL, DOWNTOWN], presets.WALK_TRANSIT)
        assert response.status_code == 200, response.content
        body = response.json()
        trip = body["transit"]
        first = trip["steps"][0]
        assert first["route_line"] and first["mode"] == "walk"
        line = body["geometry"]["coordinates"]
        walked = 3.0 * transit._distance(line[0], line[-1]) / (transit.WALK_SPEED_KMH / 3.6)
        assert first["seconds"] == pytest.approx(walked, abs=1)
        assert body["duration_s"] == pytest.approx(walked, abs=1)
        assert trip["total_s"] > first["seconds"]

    @pytest.mark.parametrize("line", ["walk", "share", "later"])
    def test_a_trip_whose_walk_misses_its_departure_is_replaced_by_the_best_left(
        self, client, segments, router, installed, monkeypatch, line
    ) -> None:
        # Hunt 4, X4-1 review: a walk estimated at 5 min and walked at 15 could no longer catch
        # the 8:06 bus. "walk": the walk is the line (`_walked_line`); the best left has a ride
        # for its line, and the dropped trip was kept, its bus uncatchable and the note thrown
        # away. "share": the walk is drawn for the map (`transit.drawn`), and the trip kept the
        # bus, its old wait and no word. Either way the bikeshare trip left is planned. "later":
        # the best left is a walk line too, to a bus 20 min on, walked and planned in turn.
        router(standard_router())
        monkeypatch.setattr(gbfs.client, "snapshot", lambda: NO_DOCKS)
        monkeypatch.setattr(transit, "RoutingServices", lambda *_args, **_kwargs: SlowWalks())

        def planned(_schedule, _a, _b, when, *_args, **_kwargs):
            moment = transit.moments_of(when)[0]
            first = _missable(moment, "walk" if line == "later" else line)
            options = [first, _missable(moment, "walk", 20.0)] if line == "later" else [first]
            options.append(_shared(4000.0 if line == "later" else 1800.0))
            return transit.Plan(presets.BIKESHARE_TRANSIT, options, moment, [])

        monkeypatch.setattr(transit, "plan_bikeshare", planned)
        response = post_transit(
            client,
            [CAPITOL_HILL, DOWNTOWN],
            presets.BIKESHARE_TRANSIT,
            depart_at="2026-09-30T08:00:00-04:00",
        )
        assert response.status_code == 200, response.content
        trip = response.json()["transit"]
        gone = any("no later one leaves within the hour" in n for n in trip["notes"])
        # "later": not said beside the same bus, 14 min on.
        assert gone is (line != "later")
        if line == "later":
            # The 8:20 bus, its walk as walked (15 min) and its wait from it (5 min).
            assert trip["key"] == "bus-walk-20"
            assert [o["key"] for o in trip["options"]] == ["bus-walk-20", "share"]
            walk, bus = trip["steps"][:2]
            assert walk["seconds"] == pytest.approx(900, abs=1) and bus["wait_s"] == 300
            assert trip["asked_gone"] is False
            # The rider's own pick, missed: answered for, and gone for a ride checking it.
            asked = post_transit(
                client,
                [CAPITOL_HILL, DOWNTOWN],
                presets.BIKESHARE_TRANSIT,
                depart_at="2026-09-30T08:00:00-04:00",
                transit_option="bus-walk-6",
            ).json()["transit"]
            assert asked["key"] == "bus-walk-20" and asked["asked_gone"] is True
            assert "You would miss that trip: the best one left is shown." in asked["notes"]
            return
        assert trip["key"] == "share"
        assert [s["mode"] for s in trip["steps"]] == ["walk", "bikeshare"]
        assert [o["key"] for o in trip["options"]] == ["share"]

    def test_bikeshare_feeds_down_walk_both_ends_with_a_note_not_a_503(
        self, client, segments, router, installed, monkeypatch
    ) -> None:
        """TB-2: the conftest's feeds always fail. The trip is planned on foot at both ends,
        and says why; and the candidates' clock starts after the feed read (TB-8)."""
        from core import gbfs

        router(standard_router())
        deadlines = []

        def services(until, *_args, **_kwargs):
            deadlines.append(until)
            return Straight()

        def slow_failure():
            clock[0] += 5
            raise gbfs.Unavailable("down")

        clock = [1000.0]
        monkeypatch.setattr(api.routing, "clock", lambda: clock[0])
        monkeypatch.setattr(gbfs.client, "snapshot", slow_failure)
        monkeypatch.setattr(transit, "RoutingServices", services)
        response = post_transit(client, [CAPITOL_HILL, DOWNTOWN], presets.BIKESHARE_TRANSIT)
        assert response.status_code == 200, response.content
        trip = response.json()["transit"]
        assert trip["notes"][0] == "Bikeshare docks can't be read right now: walking at both ends."
        assert trip["steps"][0]["mode"] == trip["steps"][-1]["mode"] == "walk"
        assert deadlines[0] == 1005.0 + api.TRANSIT_CANDIDATES_S

    def test_walk_answers_the_walk_with_its_turns_and_asks_no_bike_route(
        self, client, segments, router, installed, monkeypatch
    ) -> None:
        # Stephen, 2026-11-02: "add a walk mode and a walk+transit mode".
        fake = router(standard_router())
        turn = {"movement": "left", "street": "F St NE", "point": [-77.0, 38.89]}

        class Turning(Bendy):
            def walk(self, a, b):
                found = super().walk(a, b)
                return found and replace(found, turns=(turn,))

        monkeypatch.setattr(transit, "RoutingServices", lambda *_args, **_kwargs: Turning())
        response = post_transit(client, [CAPITOL_HILL, DOWNTOWN], presets.WALK)
        assert response.status_code == 200, response.content
        body = response.json()
        assert body["transit"]["mode"] == "walk" and "route" not in fake.endpoints()
        steps = body["transit"]["steps"]
        assert [s["mode"] for s in steps] == ["walk"] and steps[0]["route_line"]
        # A turn carries no crossing's fields (`walk_pricing`): null.
        plain = {**turn, "control": None, "busy": None, "slip": None}
        assert steps[0]["turns"] == [plain] and len(body["geometry"]["coordinates"]) == 3
        # Asked for ice (the owner, 2026-12-06: "Can runs and walks be done?"), the walk says it
        # was weighed for it; its spots are not listed.
        assert body["ice"] is None
        iced = post_transit(client, [CAPITOL_HILL, DOWNTOWN], presets.WALK, ice="possible")
        assert iced.json()["ice"] == {
            "level": "possible",
            "applied": True,
            "spots": None,
            "snow_m": None,
            "snow_scale": None,
        }
        # Walk + 🚆🚌's line is its first walk, walked with its turns; no bike anywhere.
        both = post_transit(client, [CAPITOL_HILL, DOWNTOWN], presets.WALK_TRANSIT)
        assert both.status_code == 200, both.content
        trip = both.json()["transit"]
        assert trip["mode"] == "walk-transit"
        assert [s["mode"] for s in trip["steps"]] == ["walk", "enter", "metro", "exit", "walk"]
        assert trip["steps"][0]["route_line"] and trip["steps"][0]["turns"] == [plain]
        assert "route" not in fake.endpoints()
        # Novice and Nervous's legs are for the ride types with a bike.
        assert (
            post_transit(
                client, [CAPITOL_HILL, DOWNTOWN], presets.WALK, novice_legs=True
            ).status_code
            == 400
        )

    @pytest.mark.parametrize("preset", [presets.WALK, presets.WALK_TRANSIT])
    def test_walk_asks_the_router_for_its_turns_and_avoids_stairs_where_asked(
        self, preset, client, segments, router, installed, monkeypatch
    ) -> None:
        """Review of v0.18.0 (S2): Walk's and Walk + 🚆🚌's walks ask the router itself for
        their maneuvers (turn by turn on foot, #886), and with Avoid stairs on (#887) for a
        step-free way (`walk_turns.STEP_FREE_PENALTY_S`); with it off, no step penalty."""
        from core import walk_turns

        monkeypatch.setattr(transit, "RoutingServices", ROUTING_SERVICES)
        for avoid in (True, False):
            fake = router(standard_router())
            response = post_transit(client, [CAPITOL_HILL, DOWNTOWN], preset, avoid_stairs=avoid)
            assert response.status_code == 200, response.content
            routed = [p for url, p in fake.calls if url.endswith("/route")]
            walks = [p for p in routed if p["costing"] == "pedestrian"]
            assert walks, (preset, avoid)
            assert all(p["directions_type"] == "maneuvers" for p in walks)
            steps = [p["costing_options"].get("pedestrian", {}).get("step_penalty") for p in walks]
            assert steps == [walk_turns.STEP_FREE_PENALTY_S if avoid else None] * len(walks)

    def test_a_transit_trip_takes_a_few_stops_no_vias_no_loop_and_options_only_on_transit(
        self, client, router, installed
    ) -> None:
        # Stops, never vias: each leg is planned from its own two points.
        vias = post_transit(client, [CAPITOL_HILL, MALL, DOWNTOWN], via_points=[1])
        assert vias.status_code == 400
        too_many = [CAPITOL_HILL] + [MALL] * (api.MAX_TRIP_STOPS + 1) + [DOWNTOWN]
        assert post_transit(client, too_many).status_code == 400
        assert post_transit(client, [CAPITOL_HILL, DOWNTOWN], loop=True).status_code == 400
        other = post_transit(client, [CAPITOL_HILL, DOWNTOWN], "default", transit_option="direct")
        assert other.status_code == 400

    def test_the_closures_list_the_stations_with_no_service_that_day(
        self, client, installed
    ) -> None:
        response = client.get("/api/transit/closures", {"at": "2026-10-03T12:00:00"})
        assert response.status_code == 200
        body = response.json()
        assert body["service_day"] == "2026-10-03"
        assert [(s["name"], s["system"], s["reason"]) for s in body["stations"]] == [
            ("Camden Station", "MARC", "no MARC weekend service"),
            ("College Park", "MARC", "no MARC weekend service"),
        ]
        weekday = client.get("/api/transit/closures", {"at": "2026-09-30T22:30:00"}).json()
        assert weekday["stations"] == []

    def test_a_time_more_than_a_year_away_is_refused(self, client, installed) -> None:
        """sec-app-4: `at` and `depart_at` within a year of now (the pinned clock), else 400."""
        for far in ("2028-01-01T12:00:00", "1999-01-01T12:00:00-05:00"):
            closures = client.get("/api/transit/closures", {"at": far})
            assert closures.status_code == 400, closures.content
            assert "within a year" in closures.content.decode()
            times = client.get("/api/transit/station-times", {"lon": -77.0, "lat": 38.9, "at": far})
            assert times.status_code == 400
            route = post_transit(client, [CAPITOL_HILL, DOWNTOWN], depart_at=far)
            assert route.status_code == 400
        assert client.get("/api/transit/closures", {"at": "2027-09-01T12:00:00"}).status_code == 200

    def test_a_stations_times_are_small_scheduled_and_cached_for_a_minute(
        self, client, installed
    ) -> None:
        lon, lat = UNION_STATION
        response = client.get(
            "/api/transit/station-times", {"lon": lon, "lat": lat, "at": "2026-09-30T08:00:00"}
        )
        assert response.status_code == 200, response.content
        assert response["Cache-Control"] == "public, max-age=60"
        body = response.json()
        assert body["service_day"] == "2026-09-30" and body["source"] == "scheduled"
        red, camden, penn = body["lines"]
        assert (red["system"], red["line"], red["kind"], red["every_min"]) == (
            "Metro",
            "Red Line",
            "every",
            6,
        )
        assert red["time"] is None and red["toward"] is None
        assert (penn["kind"], penn["toward"], penn["time"]) == (
            "next",
            "Baltimore Penn Station",
            "8:00 am",
        )
        assert penn["at"] == "2026-09-30T08:00:00-04:00" and penn["station"] == "Union Station MARC"
        assert camden["time"] == "4:30 pm"
        # Each line carries its system's credit, as a plan does (some agencies' terms ask for it).
        assert penn["credit"] == "MDOT MTA GTFS (scheduled times)", penn["credit"]
        # A point with no station near it: no lines; no point at all: refused.
        far = client.get("/api/transit/station-times", {"lon": -77.5, "lat": 38.5}).json()
        assert far["lines"] == []
        assert client.get("/api/transit/station-times").status_code in (400, 422)

    def test_a_stations_timetable_is_asked_for_and_only_a_commuter_lines(
        self, client, installed
    ) -> None:
        lon, lat = UNION_STATION
        asked = {"lon": lon, "lat": lat, "at": "2026-09-30T08:00:00"}
        plain = client.get("/api/transit/station-times", asked).json()
        assert all(line["departures"] is None for line in plain["lines"])
        body = client.get("/api/transit/station-times", {**asked, "all": 1}).json()
        red, camden, penn = body["lines"]
        assert red["departures"] is None
        assert [(d["time"], d["toward"]) for d in camden["departures"]] == [
            ("4:30 pm", "Camden Station"),
            ("5:10 pm", "Camden Station"),
            ("5:50 pm", "Camden Station"),
        ]
        assert penn["departures"][0] == {
            "time": "8:00 am",
            "at": "2026-09-30T08:00:00-04:00",
            "toward": "Baltimore Penn Station",
        }
        # The next train is unchanged, and a bus stop's card has no timetable.
        assert (penn["time"], penn["at"]) == ("8:00 am", "2026-09-30T08:00:00-04:00")
        bus = client.get("/api/transit/station-times", {**asked, "all": 1, "bus": 1}).json()
        assert all(line["departures"] is None for line in bus["lines"])
        # After midnight: the new day's trains, timed on that day.
        night = client.get(
            "/api/transit/station-times",
            {"lon": lon, "lat": lat, "at": "2026-10-01T01:30:00", "all": 1},
        ).json()
        penn = next(line for line in night["lines"] if line["line"] == "Penn Line")
        assert penn["departures"][0]["at"] == "2026-10-01T06:00:00-04:00"

    def test_a_stations_times_are_a_503_where_no_schedule_can_be_read(
        self, client, settings, tmp_path
    ) -> None:
        settings.TRANSIT_SCHEDULE_PATH = tmp_path / "broken.json"
        settings.TRANSIT_SCHEDULE_PATH.write_text("{")
        lon, lat = UNION_STATION
        response = client.get("/api/transit/station-times", {"lon": lon, "lat": lat})
        assert response.status_code == 503
        assert response.json()["code"] == "transit_unavailable"

    def test_a_stations_times_are_limited_per_address_apart_from_the_other_limits(
        self, client, installed
    ) -> None:
        from test_ratelimit import in_one_window

        from core import ratelimit

        limit = ratelimit.STATION_TIMES
        assert limit.scope not in {ratelimit.COVERAGE.scope, ratelimit.ROUTING.scope}
        far = {"lon": -77.5, "lat": 38.5}

        def attempt(n):
            headers = {"HTTP_X_FORWARDED_FOR": f"198.51.100.{70 + 100 * n}"}
            statuses = {
                client.get("/api/transit/station-times", far, **headers).status_code
                for _ in range(limit.requests)
            }
            return statuses, client.get("/api/transit/station-times", far, **headers)

        statuses, refused = in_one_window(limit.window_s, attempt)
        assert statuses == {200}
        assert refused.status_code == 429 and refused["Retry-After"]

    def test_after_midnight_the_next_train_is_timed_on_its_own_day(self, client, installed):
        lon, lat = UNION_STATION
        body = client.get(
            "/api/transit/station-times", {"lon": lon, "lat": lat, "at": "2026-10-01T01:30:00"}
        ).json()
        assert body["service_day"] == "2026-09-30"
        penn = next(line for line in body["lines"] if line["line"] == "Penn Line")
        assert (penn["kind"], penn["time"], penn["at"]) == (
            "next",
            "6:00 am",
            "2026-10-01T06:00:00-04:00",
        )


# --- Novice and Nervous's hop past a busy stretch (v0.11.0) -------------------------------------

# A busy stretch from by Eastern Market to by Federal Triangle, on a ride from east of the
# Capitol to west of downtown.
EAST = [-76.9700, 38.8830]
WEST = [-77.0450, 38.8990]
HOP = [[-76.9960, 38.8840], [-77.0280, 38.8950]]


def test_a_novice_hop_boards_near_the_busy_stretch_and_is_planned(schedule) -> None:
    when = at(2026, 9, 30, 8, 0)
    plain = plan_bike(schedule, EAST, WEST, when)
    assert not any(o.hop for o in plain.options)
    plan = transit.plan_bike(schedule, EAST, WEST, when, Straight(), 18.0, hop=HOP)
    hops = [o for o in plan.options if o.hop]
    assert len(hops) == 1
    (hop,) = hops
    assert hop.key.startswith("h") and ">h" in hop.key
    # It boards within a mile of where the stretch begins and gets off within a mile of where
    # it ends.
    first, last = transit_legs(hop)[0], transit_legs(hop)[-1]
    assert transit._distance(first.coordinates[0], HOP[0]) <= transit.HOP_NEAR_M
    assert transit._distance(last.coordinates[-1], HOP[1]) <= transit.HOP_NEAR_M
    # Planned unless the rider chose another; and said in the block.
    chosen = transit.choose(plan, None, hop=True)
    assert chosen.option.hop
    assert transit.choose(plan, None).chosen == 0
    other = next(o.key for o in plan.options if not o.hop)
    assert not transit.choose(plan, other, hop=True).option.hop
    # It boards before the stretch and gets off after it: nearer its start, then its end.
    assert transit._distance(first.coordinates[0], HOP[0]) < transit._distance(
        first.coordinates[0], HOP[1]
    )
    assert transit._distance(last.coordinates[-1], HOP[1]) < transit._distance(
        last.coordinates[-1], HOP[0]
    )
    out = transit.block(chosen, schedule)
    assert [o["hop"] for o in out["options"]].count(True) == 1
    assert len(plan.options) <= transit.TRANSIT_OPTIONS + 2  # with riding directly there


def test_a_much_slower_hop_is_listed_but_not_planned(schedule, monkeypatch) -> None:
    plan = transit.plan_bike(schedule, EAST, WEST, at(2026, 9, 30, 8, 0), Straight(), 18.0, hop=HOP)
    hop = next(o for o in plan.options if o.hop)
    # Another transit trip, as quick as the hop (the same legs, not a hop).
    plan = replace(plan, options=[*plan.options, replace(hop, key="other", hop=False)])
    quickest = hop.total_s
    # Within the slack, the hop is planned; past it, the quickest is, the hop still listed.
    monkeypatch.setattr(transit, "HOP_SLACK_S", hop.total_s - quickest + 1.0)
    assert transit.choose(plan, None, hop=True).option.hop
    monkeypatch.setattr(transit, "HOP_SLACK_S", hop.total_s - quickest - 1.0)
    assert transit.choose(plan, None, hop=True).chosen == 0
    assert any(o.hop for o in plan.options)


class _Turning(Straight):
    """Walks routed with one turn half way along (as Valhalla's maneuvers give it)."""

    def walk(self, a, b):
        routed = super().walk(a, b)
        middle = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
        turn = {"movement": "left", "street": "F St NE", "point": list(middle)}
        return transit.Ride(
            routed.seconds, (tuple(a), middle, tuple(b)), routed.metres, turns=(turn,)
        )


def test_the_answer_carries_each_walks_turns_and_each_rides_stops(schedule) -> None:
    """Turn by turn on foot and stop by stop on transit (Stephen, 2026-11-02): the steps carry
    a walk's turns where it was drawn, and a transit step's stops and the way it runs."""
    plan = transit.plan_bikeshare(
        schedule, CAPITOL_HILL, DOWNTOWN, at(2026, 9, 30, 8, 0), Straight(), SHARE
    )
    metro = next(o for o in plan.options if not o.direct)
    plan = transit.drawn(transit.choose(plan, metro.key), _Turning())
    steps = transit.block(plan, schedule)["steps"]
    walk = next(s for s in steps if s["mode"] == "walk" and not s["route_line"])
    assert walk["turns"] == [
        {"movement": "left", "street": "F St NE", "point": walk["turns"][0]["point"]}
    ]
    ride = next(s for s in steps if s["mode"] == "metro")
    assert ride["stops"][0]["name"] == "Eastern Market" and ride["stops"][0]["after_s"] == 0
    assert ride["stops"][-1]["after_s"] == ride["seconds"]
    assert ride["toward"]
    assert "toward" in ride["text"]
    # Off transit, no stops; a walk not drawn, no turns.
    assert all(s["stops"] is None for s in steps if s["mode"] not in transit.TRANSIT_MODES)


def test_the_route_answer_keeps_every_key_a_transit_step_carries(schedule) -> None:
    """The API's step schema drops what it does not name (django-ninja): each key block() gives
    a step comes back from /api/route's schema with its value (release review, 2026-11-03:
    `towards` and `every_min` were lost)."""
    from core.api import TransitStepOut

    plan = transit.plan_bikeshare(
        schedule, CAPITOL_HILL, DOWNTOWN, at(2026, 9, 30, 8, 0), Straight(), SHARE
    )
    metro = next(o for o in plan.options if not o.direct)
    plan = transit.drawn(transit.choose(plan, metro.key), _Turning())
    for step in transit.block(plan, schedule)["steps"]:
        out = TransitStepOut.model_validate(step).model_dump()
        assert _kept(step, out)


def _kept(given, out) -> bool:
    """Whether `out` holds everything in `given` (the schema may add its own defaults)."""
    if isinstance(given, dict):
        return isinstance(out, dict) and all(
            k in out and _kept(v, out[k]) for k, v in given.items()
        )
    if isinstance(given, (list, tuple)):
        return (
            isinstance(out, (list, tuple))
            and len(given) == len(out)
            and all(_kept(g, o) for g, o in zip(given, out, strict=True))
        )
    return given == out


def test_a_steps_trains_and_headway_survive_the_answers_schema() -> None:
    from core.api import LiveTrainOut, TransitStepOut

    step = {
        "mode": "metro",
        "text": "Take the Orange Line toward New Carrollton.",
        "seconds": 300,
        "wait_s": 120,
        "to": "Stadium-Armory",
        "lines": ["Orange Line", "Silver Line"],
        "with_bike": True,
        "route_line": False,
        "coordinates": [],
        "toward": "New Carrollton",
        "towards": [
            {"line": "Orange Line", "toward": "New Carrollton"},
            {"line": "Silver Line", "toward": "Downtown Largo"},
        ],
        "every_min": 8,
    }
    out = TransitStepOut.model_validate(step).model_dump()
    assert out["towards"] == step["towards"] and out["every_min"] == 8
    train = {"line": "Orange Line", "toward": "Vienna/Fairfax-GMU", "end": [-77.27, 38.88]}
    out = LiveTrainOut.model_validate({**train, "minutes": [3], "when": "3 min"}).model_dump()
    assert out["end"] == [-77.27, 38.88]
    # The platform track survives too (the owner: the card's way of telling a train's way).
    out = LiveTrainOut.model_validate(
        {**train, "track": "K04:2", "minutes": [3], "when": "3 min"}
    ).model_dump()
    assert out["track"] == "K04:2"


def test_vehicle_words_never_say_the_system_twice():
    # MDOT MTA's MARC GTFS names every line "MARC": the step said "Board the MARC MARC" (Stephen,
    # 2026-11-03: "fix the marc").
    marc = transit.System(
        0, "test-rail", "MARC", transit.RAIL, "the MARC {route}", "", True, "all", "", ""
    )
    assert marc.vehicle_words(("MARC",)) == "the MARC"
    assert marc.vehicle_words(("Penn Line",)) == "the MARC Penn Line"
    assert marc.vehicle_words(("MARC Penn Line",)) == "the MARC Penn Line"
    assert marc.vehicle_words(("MARC", "Penn Line")) == "the MARC Penn Line"
    assert marc.vehicle_words(("Penn Line", "Camden Line")) == "the MARC Penn Line or Camden Line"
    bus = transit.System(
        1, "test-bus", "Metrobus", transit.BUS, "bus {route}", "", True, "all", "", ""
    )
    assert bus.vehicle_words(("B10",)) == "bus B10"


def test_vehicle_words_keep_a_bus_systems_name():
    bus = transit.System(
        1, "test-bus", "Metrobus", transit.BUS, "bus {route}", "", True, "all", "", ""
    )
    assert bus.vehicle_words(("Metrobus",)) == "the Metrobus"


def test_a_hop_says_which_patterns_serve_it():
    """`Hop.serving` (the boarding card's trains): a frequent hop, every pattern that makes it; a
    timed one, only the train taken."""
    from types import SimpleNamespace

    def pattern(index, route):
        return SimpleNamespace(index=index, route=route, stops=(1, 2, 3), system=0)

    orange, silver = pattern(4, "Orange Line"), pattern(7, "Silver Line")
    frequent = [((600.0, 606.0, 612.0), 120.0, orange, 0, 2), ((603.0, 609.0), 130.0, silver, 0, 2)]
    hop = transit._hop(598.0, frequent)
    assert hop.frequent and hop.serving == (4, 7)
    # The train taken is the soonest there, not the first listed nor the lowest index.
    timed = [((700.0,), 120.0, orange, 0, 2), ((640.0,), 130.0, silver, 0, 2)]
    hop = transit._hop(598.0, timed)
    assert not hop.frequent and hop.serving == (7,)


def test_towards_lists_every_train_that_makes_the_ride_by_where_it_is_signed():
    # Stephen, 2026-11-03: "Put the acceptable destination options. you still need to know which
    # train to get on". Only the patterns serving the hop now (`Hop.serving`) count: a through
    # train to Delta and a short turn to Charlie both, each end once; with none named, the one
    # planned.
    schedule = _branch_schedule()
    route = schedule.patterns[0].route

    def hop(serving):
        return transit.Hop(
            wait_s=0,
            ride_s=60,
            routes=(route,),
            path=(1, 2),
            system=0,
            pattern=0,
            frequent=True,
            serving=serving,
        )

    assert transit._towards_of(schedule, hop((0, 1))) == ((route, "Charlie"), (route, "Delta"))
    assert transit._towards_of(schedule, hop(())) == ((route, "Delta"),)
    assert transit._towards_of(schedule, hop((0, 0))) == ((route, "Delta"),)


def test_several_lines_signed_to_different_ends_have_no_one_way_said(monkeypatch):
    # "54 or 76 or 91 or CityLink YELLOW toward Mondawmin", where only the 91 goes there.
    schedule = _branch_schedule()
    route = schedule.patterns[0].route
    hop = transit.Hop(
        wait_s=0, ride_s=60, routes=(route, "Blue"), path=(1, 2), system=0, pattern=0, frequent=True
    )
    ends = ((route, "Delta"), ("Blue", "Charlie"))
    for towards, said in (
        (ends, None),
        (((route, "Delta"), ("Blue", "Delta")), "Delta"),
        (((route, "Delta"), (route, "Charlie")), "Delta"),
    ):
        monkeypatch.setattr(transit, "_towards_of", lambda *_a, found=towards: found)
        leg = transit._transit_leg(schedule, hop, False, False)
        assert (leg.toward, leg.towards) == (said, towards)
    assert " toward " not in replace(leg, toward=None).words()


# Stephen, 2026-11-04: "Can't you find the shape files for the routes?" A rail pattern's track
# from shapes.txt, cut at its stops; a hop's line is the track between the stops it rides.
def test_shape_cuts_runs_the_track_through_each_stop() -> None:
    line = [(0.0, 0.0), (0.005, 0.002), (0.01, 0.0), (0.015, 0.002), (0.02, 0.0)]
    stops = [(0.0, 0.0), (0.01, 0.0), (0.02, 0.0)]
    points, cuts = build.shape_cuts(line, stops)
    assert cuts[0] == 0 and cuts[-1] == len(points) - 1
    assert [points[c] for c in cuts] == [[0.0, 0.0], [0.01, 0.0], [0.02, 0.0]]
    # The bends between the stops (over 200 m off the straight line) are kept.
    assert [0.005, 0.002] in points and [0.015, 0.002] in points
    # A stop far off the shape: not this pattern's track.
    assert build.shape_cuts(line, [(0.0, 0.0), (0.0, 0.05)]) is None
    # Too little to cut.
    assert build.shape_cuts([(0.0, 0.0)], stops) is None
    # A long straight with no vertex near a stop: placed on the segment all the same.
    points, cuts = build.shape_cuts([(0.0, 0.0), (0.03, 0.0)], stops)
    assert [points[c] for c in cuts] == [[0.0, 0.0], [0.01, 0.0], [0.02, 0.0]]
    # Out and back past the first stop: each stop is taken on its first pass, not the way back.
    there_and_back = [(0.0, 0.0), (0.03, 0.0), (0.03, 0.001), (0.0, 0.001)]
    points, cuts = build.shape_cuts(
        there_and_back, [(0.0, 0.0), (0.02, 0.0), (0.03, 0.001), (0.01, 0.001)]
    )
    assert cuts == sorted(cuts) and len(set(cuts)) == 4
    assert [0.03, 0.0] in points[cuts[1] : cuts[2] + 1]


def test_the_build_keeps_rail_tracks_and_a_marc_ride_follows_its_track(schedule) -> None:
    doc = doc_from()
    penn = [p for p in doc["patterns"] if p["route"] == "Penn Line"]
    drawn = [p for p in penn if p.get("shape")]
    assert drawn, "the Penn Line's patterns with a shape_id carry their track"
    for p in drawn:
        assert len(p["cuts"]) == len(p["stops"]) and p["cuts"][-1] == len(p["shape"]) - 1
    # A feed without shapes.txt, or a bus: no track (drawn stop to stop).
    assert not any(p.get("shape") for p in doc["patterns"] if p["route"] == "Camden Line")
    assert any("follow their track" in line for line in built(date(2026, 9, 28))[1])
    plan = plan_bike(schedule, NOMA, BALTIMORE, at(2026, 9, 30, 6, 20))
    (marc,) = transit_legs(plan.options[0])
    # More than its stops: the bends between them, from the track.
    assert len(marc.coordinates) > len(marc.stops)
    assert tuple(marc.coordinates[0]) == tuple(marc.stops[0][1])
    assert tuple(marc.coordinates[-1]) == tuple(marc.stops[-1][1])


def test_a_schedule_whose_track_does_not_fit_its_stops_draws_stop_to_stop(tmp_path) -> None:
    doc = doc_from()
    for p in doc["patterns"]:
        if p.get("shape"):
            p["cuts"] = p["cuts"][:-1]
    path = tmp_path / "schedule.json"
    path.write_text(json.dumps(doc))
    loaded = transit.load(path, date(2026, 9, 30))
    assert not any(p.cuts for p in loaded.patterns)


def test_regenerating_the_fixture_as_its_docstring_says_gives_the_committed_files(tmp_path) -> None:
    """make_fixture.py writes every file under tests/data/transit, the MARC track and its shape_id
    included, so running it again (to add a system or a station) never drops the track the tests
    above ride on."""
    fixture = REPO / "tests" / "data" / "transit"
    subprocess.run(
        [sys.executable, "-I", str(fixture / "make_fixture.py"), str(tmp_path)],
        check=True,
        capture_output=True,
        timeout=120,
    )
    committed = {p.relative_to(fixture): p.read_bytes() for p in fixture.rglob("*.txt")}
    made = {p.relative_to(tmp_path): p.read_bytes() for p in tmp_path.rglob("*.txt")}
    assert Path("marc/shapes.txt") in made
    assert sorted(made) == sorted(committed)
    assert [k for k in committed if made[k] != committed[k]] == []


def test_a_candidate_rides_busy_metres_read_closures_on_its_own_graph(monkeypatch) -> None:
    """Hunt 3, T3-4: a candidate ride's busy metres (`routing.busy_and_waits`) read the timed
    closures on the graph it was routed on (`routing.car_free_reading`), as a plan's do; before,
    outside a plan no graph was set, so a weekend ride on the no-trail graph counted Beach Drive
    and Sligo Creek as tier-1 paths."""
    from core import flashing_signals, routing

    graphs = []

    def classify(pieces, when, roadway_only=False):
        graphs.append(routing.car_free_reading(when, routing._routed_graph.get()))
        return []

    monkeypatch.setattr(routing, "trace_leg", lambda *a: {"edges": []})
    monkeypatch.setattr(routing, "pieces_of_trace", lambda trace: [])
    monkeypatch.setattr(routing, "classify", classify)
    monkeypatch.setattr(routing, "decode_polyline6", lambda shape: [])
    monkeypatch.setattr(routing.trace_junctions, "junctions_of_trace", lambda *a: [])
    monkeypatch.setattr(flashing_signals, "active", lambda: [])
    monkeypatch.setattr(routing, "junction_waits", lambda *a, **k: [])
    for graph in ("no-trail", "weekend"):
        assert routing.busy_and_waits(graph, {}, "", "weekend", routing.clock() + 5) == (0.0, 0.0)
    # Before: ["weekend", "weekend"].
    assert graphs == [routing.NO_CAR_FREE_TIME, "weekend"]
    assert routing._routed_graph.get() is None


# --- Long trips: the wait, the ride to a station, and a change with a bike ---------------------
# Route-fitness review 2026-12-10, 06 findings 2, 5 and 7.


def test_the_wait_cap_is_the_whole_rides_time_between_one_hour_and_three() -> None:
    assert transit.wait_cap_min(None) == transit.MAX_WAIT_MIN
    assert transit.wait_cap_min(20 * 60) == transit.MAX_WAIT_MIN
    assert transit.wait_cap_min(100 * 60) == 100
    # Never past the departures read (`_Day.trips_from`).
    assert transit.wait_cap_min(391 * 60) == transit.MAX_WAIT_MIN * 3


def test_a_long_ride_waits_past_the_hour_for_a_train_that_gets_there_first(schedule) -> None:
    # Saturday, trains every two hours: at 9:00 am the 9:00 is gone and the 11:00 is nearly two
    # hours off. Riding the whole way is three hours, so the train still gets there first.
    plan = plan_bike(schedule, NOMA, BALTIMORE, at(2026, 10, 3, 9, 0))
    best = plan.options[0]
    assert [(leg.system, leg.lines) for leg in transit_legs(best)] == [("MARC", ("Penn Line",))]
    assert transit_legs(best)[0].wait_s > transit.MAX_WAIT_MIN * 60
    direct = next(o for o in plan.options if o.direct)
    assert best.total_s < direct.total_s
    assert transit.no_transit_words() not in plan.notes
    assert transit.block(plan, schedule)["departure"]["departs"] == "11:00 am"


def test_a_short_trip_still_offers_no_departure_past_the_hour(schedule) -> None:
    day = transit._Day(schedule, transit.moment_of(at(2026, 10, 3, 9, 5)), bike=True)
    union = stop_named(schedule, "Union Station MARC")
    penn = stop_named(schedule, "Baltimore Penn Station")
    assert penn.index not in day.reach(union.index, 9 * 60 + 5)
    day = transit._Day(schedule, transit.moment_of(at(2026, 10, 3, 9, 5)), bike=True)
    day.max_wait_min = transit.wait_cap_min(3 * 3600)
    assert day.reach(union.index, 9 * 60 + 5)[penn.index].depart == 11 * 60


def test_a_long_wait_that_gets_there_no_sooner_than_riding_is_not_offered() -> None:
    wait = transit.Leg(transit.RAIL, 1800.0, wait_s=70 * 60.0)
    short = transit.Leg(transit.RAIL, 1800.0, wait_s=10 * 60.0)
    slow, quick, timely = (
        transit.Option(k, (leg,)) for k, leg in (("a", wait), ("b", wait), ("c", short))
    )
    assert transit._worth_the_wait([slow], 3600.0) == []
    assert transit._worth_the_wait([quick], 4 * 3600.0) == [quick]
    # Within the hour it is listed as before, quicker than riding or not.
    assert transit._worth_the_wait([timely], 600.0) == [timely]


def test_a_station_is_tried_further_from_the_ends_of_a_long_trip(schedule) -> None:
    assert transit.station_reach_m(None) == transit.BIKE_TO_STATION_M
    assert transit.station_reach_m(10_000.0) == transit.BIKE_TO_STATION_M
    assert transit.station_reach_m(48_600.0) == pytest.approx(16_200.0)
    # 20 mi south of Union Station, with no station within 5 mi: the train is still the trip.
    far_south = [-77.0063, 38.6000]
    plan = plan_bike(schedule, far_south, BALTIMORE, at(2026, 9, 30, 9, 0))
    assert not plan.options[0].direct
    assert [leg.system for leg in transit_legs(plan.options[0])] == ["MARC"]
    assert not any(n.startswith("No station that takes a bike") for n in plan.notes)


def test_a_change_with_a_bike_costs_the_ranking_five_minutes_not_the_time(schedule) -> None:
    plan = plan_bike(schedule, NOMA, MALL, at(2026, 9, 30, 8, 0))
    changed = next(o for o in plan.options if len(transit_legs(o)) == 2)
    first, second = transit_legs(changed)
    assert first.penalty_s == 0.0 and second.penalty_s == transit.CHANGE_PENALTY_S
    assert changed.score_s - changed.total_s >= transit.CHANGE_PENALTY_S
    # On foot too (Stephen, 2026-12-27: "expected us to take the bus a block").
    day = transit._Day(schedule, transit.moment_of(at(2026, 9, 30, 6, 40)), bike=True)
    union = stop_named(schedule, "Union Station MARC")
    penn = stop_named(schedule, "Baltimore Penn Station")
    hop = day.reach(union.index, 6 * 60 + 40)[penn.index]
    assert transit._transit_leg(schedule, hop, False, False, second=True).penalty_s == 300.0


def test_a_bus_hop_to_the_station_does_not_outrank_riding_to_it(schedule) -> None:
    # At 9:40 am a bus to Union Station and riding there catch the same 10:00 train: the same
    # time to the minute, and the bus is one more boarding with the bike.
    plan = plan_bike(schedule, NOMA, BALTIMORE, at(2026, 9, 30, 9, 40))
    best = plan.options[0]
    assert [leg.system for leg in transit_legs(best)] == ["MARC"]
    hopped = [
        o for o in plan.options if [leg.system for leg in transit_legs(o)][:1] == ["Metrobus"]
    ]
    assert all(o.score_s >= best.score_s + transit.CHANGE_PENALTY_S - 60 for o in hopped)


def test_a_through_train_outranks_a_change_that_saves_four_minutes() -> None:
    through = transit.Option("t", (transit.Leg(transit.RAIL, 88 * 60.0, bike=True),))
    changed = transit.Option(
        "c",
        (
            transit.Leg(transit.RAIL, 40 * 60.0, bike=True),
            transit.Leg(transit.METRO, 44 * 60.0, bike=True, penalty_s=transit.CHANGE_PENALTY_S),
        ),
    )
    assert changed.total_s < through.total_s
    assert sorted([changed, through], key=transit.rank_key) == [through, changed]
