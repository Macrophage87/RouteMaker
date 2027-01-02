"""Each place on its own clock (`routemaker.zones`): Eastern or Central, by 49 CFR 71.5's line."""

from __future__ import annotations

import importlib.util
import json
import sys
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest
from django.conf import settings
from test_transit_systems import NoWalks, _built, _feed, _one_bus, _write, build

from core import api, cards_es, reviewed_closures, transit
from routemaker import lang, ridetime, trail_hours, zones
from routemaker import workzones as wz

REPO = Path(__file__).resolve().parents[1]

if "routemaker_mcp" in sys.modules:
    mcp = sys.modules["routemaker_mcp"]
else:
    _spec = importlib.util.spec_from_file_location(
        "routemaker_mcp", REPO / "mcp" / "routemaker_mcp.py"
    )
    mcp = importlib.util.module_from_spec(_spec)
    sys.modules["routemaker_mcp"] = mcp
    _spec.loader.exec_module(mcp)

DC = (-77.0366, 38.8977)
TALLAHASSEE = (-84.2807, 30.4383)
PENSACOLA = (-87.2169, 30.4213)
NASHVILLE = (-86.7816, 36.1627)
KNOXVILLE = (-83.9207, 35.9606)

EASTERN = {
    "Washington": DC,
    "Tallahassee": TALLAHASSEE,
    "Apalachicola": (-84.9852, 29.7258),
    "Port St. Joe": (-85.3, 29.812),
    "Louisville": (-85.7585, 38.2527),
    "Elizabethtown": (-85.8591, 37.694),
    "Indianapolis": (-86.1581, 39.7684),
    "South Bend": (-86.252, 41.6764),
    "Jasper, Indiana": (-86.9311, 38.3914),
    "Knoxville": KNOXVILLE,
    "Chattanooga": (-85.3097, 35.0456),
    "Columbus, Georgia": (-84.9877, 32.461),
    "Detroit": (-83.0458, 42.3314),
}
CENTRAL = {
    "Pensacola": PENSACOLA,
    "Panama City": (-85.6602, 30.1588),
    "Marianna": (-85.2269, 30.7744),
    "Wewahitchka": (-85.2, 30.1127),
    "Bowling Green": (-86.4436, 36.9685),
    "Owensboro": (-87.1112, 37.7719),
    "Evansville": (-87.5711, 37.9716),
    "Gary": (-87.3464, 41.5934),
    "Tell City": (-86.7678, 37.9514),
    "Nashville": NASHVILLE,
    "Crossville": (-85.0269, 35.949),
    "Birmingham": (-86.8025, 33.5207),
    "Phenix City": (-85.0008, 32.471),
    "Chicago": (-87.6298, 41.8781),
    "St. Louis": (-90.1994, 38.627),
}


@pytest.mark.parametrize(
    ("place", "zone"),
    [*((p, zones.EASTERN) for p in EASTERN), *((p, zones.CENTRAL) for p in CENTRAL)],
)
def test_a_place_keeps_its_own_side_of_the_line(place, zone):
    at = (EASTERN | CENTRAL)[place]
    assert zones.zone_at(*at) is zone
    assert mcp.zone_at(*at) == zone.key


def test_the_server_the_page_and_the_connector_hold_the_same_line():
    line = json.loads(zones.LINE_FILE.read_text())["line"]
    page = json.loads((REPO / "frontend" / "src" / "lib" / "zoneLine.json").read_text())["line"]
    assert line == page == mcp.ZONE_LINE


def test_no_map_area_reaches_mountain_time():
    """The line has no Mountain side: an area west of it needs one first."""
    boxes = [*settings.KNOWN_COVERAGE_AREAS.values()]
    for name in settings.KNOWN_JOINED_AREAS:
        boxes += json.loads((settings.JOINED_AREAS_DIR / f"{name}.json").read_text())["boxes"]
    assert min(box[0] for box in boxes) > zones.MOUNTAIN_FROM_LON


def test_an_eastern_trip_is_read_as_before_and_names_no_zone():
    at = datetime(2027, 7, 6, 12, tzinfo=UTC)
    with zones.for_trip([DC, (-77.1, 38.99)]):
        assert zones.here() is zones.EASTERN
        assert wz.clock_text(at) == "8 am"
        assert ridetime.when_at(at) == ridetime.WEEKDAY_RUSH


def test_a_trip_across_the_line_leaves_by_its_start_and_names_its_times():
    at = datetime(2027, 7, 6, 12, tzinfo=UTC)
    with zones.for_trip([PENSACOLA, TALLAHASSEE]):
        assert wz.clock_text(at) == "7 am CT"
        with zones.for_place([TALLAHASSEE]):
            assert wz.clock_text(at) == "8 am ET"
    with zones.for_trip([KNOXVILLE, NASHVILLE]):
        assert wz.clock_text(at) == "8 am ET"
    assert zones.here() is zones.EASTERN


def test_rush_hour_and_night_go_by_the_start():
    at = datetime(2027, 7, 6, 11, 30, tzinfo=UTC)  # Tuesday: 7:30 in Knoxville, 6:30 in Nashville
    with zones.for_trip([KNOXVILLE]):
        assert ridetime.when_at(at) == ridetime.WEEKDAY_RUSH
    with zones.for_trip([NASHVILLE]):
        assert ridetime.when_at(at) == ridetime.NIGHT
        rush = ridetime.soonest_instant(ridetime.WEEKDAY_RUSH, at)
        assert rush == datetime(2027, 7, 6, 13, tzinfo=UTC)  # 8:00 that morning in Nashville


@pytest.mark.parametrize(
    ("utc", "eastern", "central"),
    [
        # March: Washington changes an hour before Nashville does.
        (datetime(2027, 3, 14, 7, 30), "3:30 am", "1:30 am CT"),
        (datetime(2027, 3, 14, 8, 30), "4:30 am", "3:30 am CT"),
        # November: for one hour both read the same.
        (datetime(2027, 11, 7, 6, 30), "1:30 am", "1:30 am CT"),
        (datetime(2027, 11, 7, 7, 30), "2:30 am", "1:30 am CT"),
    ],
)
def test_both_daylight_saving_changes(utc, eastern, central):
    at = utc.replace(tzinfo=UTC)
    with zones.for_trip([DC]):
        assert wz.clock_text(at) == eastern
    with zones.for_trip([NASHVILLE]):
        assert wz.clock_text(at) == central
    for place, zone in ((DC, zones.EASTERN), (NASHVILLE, zones.CENTRAL)):
        told = mcp.local_clock(at, mcp.zone_at(*place))
        assert told == at.astimezone(zone).strftime("%Y-%m-%d %H:%M")


def _closure(at, **kwargs) -> wz.Zone:
    line = (at, (at[0] + 0.01, at[1]))
    base = {"start": None, "end": None, "road": "Oak Street", "description": None} | kwargs
    return wz.Zone("x", "md", wz.CLOSED, 0.0, line, **base)


def test_a_closures_daily_hours_are_its_own_places():
    nightly = {"daily": (22, 0, 5, 0)}
    at = datetime(2027, 7, 7, 2, 30, tzinfo=UTC)  # 10:30 pm in Knoxville, 9:30 pm in Nashville
    assert wz.active(_closure(KNOXVILLE, **nightly), at)
    assert not wz.active(_closure(NASHVILLE, **nightly), at)


def test_a_closures_words_name_central_time():
    start = datetime(2027, 7, 6, 14, tzinfo=UTC)
    hours = {"start": start, "end": start + timedelta(hours=8)}
    now = start - timedelta(hours=2)
    eastern, central = (wz.when_text(_closure(at, **hours), now, True) for at in (DC, NASHVILLE))
    assert eastern == "Closed today 10 am to 6 pm"
    assert central == "Closed today 9 am to 5 pm CT"


def test_a_reviewed_closure_runs_through_its_own_places_days():
    day = "2027-07-06"
    start, end = reviewed_closures.window(day, day, zone=zones.CENTRAL)
    assert (start, end) == (
        datetime(2027, 7, 6, 5, tzinfo=UTC),
        datetime(2027, 7, 7, 5, tzinfo=UTC),
    )
    start, _ = reviewed_closures.window(day, day)
    assert start == datetime(2027, 7, 6, 4, tzinfo=UTC)


def test_a_trails_hours_are_worded_in_spanish_with_their_zone():
    assert cards_es._hours("Open 7 am to 5 pm") is not None
    with lang.speaking("es"):
        said = cards_es._hours("Open 7 am CT to noon CT")
    assert said.count(" CT") == 2 and "mediodía" in said


def test_a_trails_hours_are_its_own_places():
    season = {"first": "01-01", "last": "12-31", "opens": "07:00", "closes": "17:00"}
    row = {"id": "t", "road": "Trail", "page": "https://example.test", "reason": "Shut at night"}
    lines = [[NASHVILLE, (-86.77, 36.17)]]
    (trail,), _ = trail_hours.parse(
        {"trails": [{**row, "seasons": [season], "ways": [1], "lines": lines}]}
    )
    found = trail_hours.real_zones(datetime(2027, 7, 6, 12, tzinfo=UTC), [trail])
    at = datetime(2027, 7, 6, 22, 30, tzinfo=UTC)  # 5:30 pm in Nashville
    assert any(wz.active(z, at) for z in found)
    assert not any(wz.active(z, at - timedelta(hours=1)) for z in found)


class TestTransit:
    """A timetable is kept on New York's clock and told on the stop's own."""

    def test_a_central_agencys_times_are_moved_an_hour(self, tmp_path):
        eastern = _built(tmp_path)
        (tmp_path / "central").mkdir()
        folder = _feed(tmp_path / "central" / "feed")
        agency = folder / "agency.txt"
        agency.write_text(agency.read_text().replace("America/New_York", "America/Chicago"))
        central, _ = build.build(
            {"ag-bus": folder, "ag-rail": folder, "ag-incline": folder},
            date(2026, 12, 14),
            systems_path=tmp_path / "systems.json",
        )
        assert all("shift_min" not in s for s in eastern["systems"])
        assert [s["shift_min"] for s in central["systems"]] == [60, 60, 60]

        def first(doc):
            # A departure is its minute and its bike in one number (`trips`).
            at = {
                p["route"]: min(d for t in p["trips"].values() for d in t) for p in doc["patterns"]
            }
            return {route: minute // 2 for route, minute in at.items()}

        assert first(eastern) and first(central) == {r: m + 60 for r, m in first(eastern).items()}
        assert transit.parse(central).systems[0].shift_min == 60

    @pytest.mark.parametrize("day", [(2027, 1, 5), (2027, 3, 14), (2027, 7, 6), (2027, 11, 7)])
    def test_the_hour_is_the_same_all_year(self, tmp_path, day):
        folder = _feed(tmp_path / "feed")
        agency = folder / "agency.txt"
        assert build.zone_shift_min(build.open_feed(folder), date(*day)) == 0
        agency.write_text(agency.read_text().replace("America/New_York", "America/Chicago"))
        assert build.zone_shift_min(build.open_feed(folder), date(*day)) == 60

    def test_a_trip_across_the_line_is_not_off_by_an_hour(self, tmp_path):
        """A Central agency's bus over the Chattahoochee: 8:00 and 8:20 by its own timetable."""
        ends = [(-85.06, 32.47), (-84.93, 32.47)]  # Phenix City, Columbus
        _one_bus(tmp_path, {"1": [("A", "08:00", 0, 0), ("B", "08:20", 0, 0)]})
        folder = tmp_path / "feed"
        rows = [[stop, stop, lat, lon] for stop, (lon, lat) in zip("AB", ends, strict=True)]
        _write(folder, "stops.txt", ["stop_id", "stop_name", "stop_lat", "stop_lon"], rows)
        agency = folder / "agency.txt"
        agency.write_text(agency.read_text().replace("America/New_York", "America/Chicago"))
        built, _ = build.build(
            {"ag-bus": folder}, date(2026, 12, 14), systems_path=tmp_path / "systems.json"
        )
        schedule = transit.parse(built)
        leaves = datetime(2026, 12, 15, 14, tzinfo=UTC)  # 8:00 in Phenix City, 9:00 in Columbus
        with zones.for_trip(ends):
            plan = transit.plan_walk_transit(
                schedule, *map(list, ends), leaves - timedelta(minutes=10), NoWalks()
            )
            told = transit.departure(plan)
        assert told["departs"] == "8:00 am"
        assert told["departs_at"] == "2026-12-15T08:00:00-06:00"
        assert told["planned_at"] == "2026-12-15T07:50:00-06:00"
        (ride,) = (leg for leg in plan.legs if leg.transit)
        assert round(ride.seconds / 60) == 20
        with zones.for_trip(ends):  # the line is crossed, so each time says whose it is
            words = ride.words()
            assert "at 8:00 am CT scheduled" in words and "you arrive 7:50 am CT" in words
            first = replace(ride, depart=None, first=ride.depart, every=10.0).words()
            assert "first train 8:00 am CT scheduled" in first
        with zones.for_trip(ends[:1]):
            assert "at 8:00 am CT scheduled" in ride.words()
            # Missed (reached an hour late), with and without another trip to take.
            for kept, lead in (
                (False, "You would miss the "),
                (True, "As walked, you may miss the "),
            ):
                late = transit._retimed(ride.depart + 60, [replace(ride, later=())], kept=kept)
                assert late[1][0].text.startswith(f"{lead}8:00 am CT scheduled")

    def test_a_time_reads_on_the_stops_clock(self):
        day = date(2027, 7, 6)
        assert transit.clock(8 * 60, day) == "8:00 am"
        assert transit.clock(8 * 60, day, zones.CENTRAL) == "7:00 am"


def test_a_start_time_with_its_offset_is_the_same_moment_everywhere():
    """What the app sends now ("...-05:00") and what it sent before, a bare wall clock."""
    day = (datetime.now(UTC) + timedelta(days=30)).astimezone(zones.CENTRAL).date()
    at = datetime.combine(day, datetime.min.time(), zones.CENTRAL).replace(hour=8)
    sent = [f"{day}T08:00", at.isoformat(timespec="minutes")]
    line = [[-86.7816, 36.1627], [-86.77, 36.17]]
    with zones.for_trip(line):
        whens = []
        for text in sent:
            body = SimpleNamespace(depart_at=api.near_now(datetime.fromisoformat(text)), when=None)
            whens.append(api._start_time(body))
    assert whens[0] == whens[1] and whens[0][1] == at


@pytest.mark.parametrize("body", ["points", "start"])
def test_a_request_is_read_by_its_starts_clock(body):

    view = api.on_trip_clock(lambda request, body: zones.here())
    points = [NASHVILLE, KNOXVILLE] if body == "points" else NASHVILLE
    assert view(None, SimpleNamespace(**{body: points})) is zones.CENTRAL


def test_the_connector_reads_a_time_by_the_starts_clock():
    nashville = mcp.parse_depart("2027-07-06T08:00", zone=mcp.zone_at(*NASHVILLE))
    assert nashville == datetime(2027, 7, 6, 13, tzinfo=UTC)
    assert mcp.parse_depart("2027-07-06T08:00") == datetime(2027, 7, 6, 12, tzinfo=UTC)
    light = mcp.light_at(nashville, *NASHVILLE, True)
    assert light["at"] == "2027-07-06 08:00 CT" and light["light"] == "light"
    assert light["dusk"].endswith(" CT") and light["dusk"] > "20"
    assert mcp.light_at(nashville, *DC)["at"] == "2027-07-06 09:00"
