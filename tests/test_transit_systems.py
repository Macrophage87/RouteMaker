"""The transit systems list (src/core/transitdata/systems.json) and the rules that let one
agency's feed hold several systems: `route_types`, `bike.no_routes` and `bike.stations_named`
(scripts/build_transit_schedule.py, core.transit.parse). The feed here is a tiny invented one,
written by the test: a bus route, a commuter route with no bike, a light-rail line with one
high-platform station, and an incline."""

from __future__ import annotations

import csv
import importlib.util
import json
import re
import sys
from datetime import date, datetime
from pathlib import Path

from django.conf import settings
from test_transit import NoWalks

from core import transit

REPO = Path(__file__).resolve().parents[1]
SYSTEMS = REPO / "src" / "core" / "transitdata" / "systems.json"


def _module(name: str):
    spec = importlib.util.spec_from_file_location(name, REPO / "scripts" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


build = _module("build_transit_schedule")
fetch_gtfs = _module("fetch_transit_gtfs")


def _write(folder: Path, name: str, header: list[str], rows: list[list]) -> None:
    with open(folder / name, "w", newline="") as f:
        out = csv.writer(f, lineterminator="\n")
        out.writerow(header)
        out.writerows(rows)


def _feed(folder: Path) -> Path:
    folder.mkdir()
    _write(
        folder,
        "agency.txt",
        ["agency_id", "agency_name", "agency_url", "agency_timezone"],
        [["A", "Agency", "https://example.test", "America/New_York"]],
    )
    _write(
        folder,
        "calendar.txt",
        [
            "service_id",
            "monday",
            "tuesday",
            "wednesday",
            "thursday",
            "friday",
            "saturday",
            "sunday",
            "start_date",
            "end_date",
        ],
        [["WK", 1, 1, 1, 1, 1, 0, 0, "20260101", "20271231"]],
    )
    _write(
        folder,
        "routes.txt",
        # PRT's own feed's colours (route_color, 2026-12): its buses' too, which are left out.
        ["route_id", "route_short_name", "route_long_name", "route_type", "route_color"],
        [
            ["b1", "54", "Local", 3, "3300cc"],
            ["b2", "612", "Commuter Express", 3, ""],
            ["t1", "RED", "RED LINE", 1, "FB1303"],
            ["i1", "MI", "MONONGAHELA INCLINE", 7, ""],
        ],
    )
    stops = [
        ["s1", "MAIN ST AT 1ST", 40.440, -80.000],
        ["s2", "MAIN ST AT 9TH", 40.450, -80.000],
        ["r1", "STEEL PLAZA STATION", 40.440, -79.995],
        ["r2", "PALM GARDEN", 40.400, -80.030],
        ["i_low", "LOWER STATION", 40.431, -80.006],
        ["i_up", "UPPER STATION", 40.427, -80.008],
    ]
    _write(folder, "stops.txt", ["stop_id", "stop_name", "stop_lat", "stop_lon"], stops)
    trips, times = [], []
    for route, a, b in (
        ("b1", "s1", "s2"),
        ("b2", "s1", "s2"),
        ("t1", "r1", "r2"),
        ("i1", "i_low", "i_up"),
    ):
        for n in range(4):
            trip = f"{route}-{n}"
            trips.append([route, "WK", trip])
            start = 10 * 60 + 15 * n
            times.append(
                [
                    trip,
                    f"{start // 60:02d}:{start % 60:02d}:00",
                    f"{start // 60:02d}:{start % 60:02d}:00",
                    a,
                    1,
                ]
            )
            end = start + 10
            times.append(
                [
                    trip,
                    f"{end // 60:02d}:{end % 60:02d}:00",
                    f"{end // 60:02d}:{end % 60:02d}:00",
                    b,
                    2,
                ]
            )
    _write(folder, "trips.txt", ["route_id", "service_id", "trip_id"], trips)
    _write(
        folder,
        "stop_times.txt",
        ["trip_id", "arrival_time", "departure_time", "stop_id", "stop_sequence"],
        times,
    )
    return folder


def _systems(path: Path) -> Path:
    shared = {"file": "agency-gtfs.zip", "url": "https://example.test/gtfs.zip"}
    bike = {"vehicle": "all", "rule": "Use the rack.", "source": "https://example.test/bikes"}
    path.write_text(
        json.dumps(
            {
                "systems": [
                    {
                        "id": "ag-bus",
                        "name": "AG",
                        "operator": "Agency",
                        "mode": "bus",
                        "words": "AG {route}",
                        "credit": "c",
                        "feed": shared,
                        "route_types": [3],
                        "bike": {**bike, "station": "any", "no_routes": "[0-9]{3}"},
                    },
                    {
                        "id": "ag-rail",
                        "name": "the T",
                        "operator": "Agency",
                        "mode": "light-rail",
                        "words": "the T {route}",
                        "route_name": "long",
                        "credit": "c",
                        "feed": shared,
                        "route_types": [1],
                        "bike": {**bike, "station": "station", "stations_named": "STATION$"},
                    },
                    {
                        "id": "ag-incline",
                        "name": "Inclines",
                        "operator": "Agency",
                        "mode": "light-rail",
                        "words": "the {route}",
                        "route_name": "long",
                        "credit": "c",
                        "feed": shared,
                        "route_types": [7],
                        "bike": {**bike, "station": "station"},
                    },
                ]
            }
        )
    )
    return path


def _built(tmp_path: Path) -> dict:
    feed = _feed(tmp_path / "feed")
    systems = _systems(tmp_path / "systems.json")
    doc, _report = build.build(
        {"ag-bus": feed, "ag-rail": feed, "ag-incline": feed},
        date(2026, 12, 14),
        systems_path=systems,
    )
    return doc


def test_one_feed_splits_into_its_systems_by_route_type(tmp_path) -> None:
    doc = _built(tmp_path)

    routes = {doc["systems"][p["system"]]["id"]: set() for p in doc["patterns"]}
    for p in doc["patterns"]:
        routes[doc["systems"][p["system"]]["id"]].add(p["route"])
    assert routes == {
        "ag-bus": {"54", "612"},
        # Capitals said as a name has them.
        "ag-rail": {"Red Line"},
        "ag-incline": {"Monongahela Incline"},
    }


def test_a_route_the_agency_carries_no_bike_on_keeps_its_trips_without_one(tmp_path) -> None:
    doc = _built(tmp_path)

    bikes = {
        p["route"]: {d % 2 for deps in p["trips"].values() for d in deps} for p in doc["patterns"]
    }
    assert bikes["54"] == {1}
    assert bikes["612"] == {0}, "kept for walking, with no bike"


def test_a_bike_boards_only_at_the_stations_the_rule_names(tmp_path) -> None:
    doc = _built(tmp_path)
    schedule = transit.parse(doc)

    rail = {s.name: s.bike for s in schedule.stops if schedule.systems[s.system].id == "ag-rail"}
    # The feed's capitals said as a name is written (`transit.plain_case`).
    assert rail == {"Steel Plaza Station": True, "Palm Garden": False}
    incline = [s.bike for s in schedule.stops if schedule.systems[s.system].id == "ag-incline"]
    assert incline == [True, True]


def test_a_station_whose_sides_differ_by_station_is_one_with_the_high_platform_rule(
    tmp_path,
) -> None:
    # PRT names one side of a T stop "KILLARNEY", the other "KILLARNEY STATION" (made-up stops).
    folder = tmp_path / "feed"
    folder.mkdir()
    _write(
        folder,
        "stops.txt",
        ["stop_id", "stop_name", "stop_lat", "stop_lon"],
        [
            ["96", "KILLARNEY", 40.3739, -80.0078],
            ["97", "KILLARNEY STATION", 40.3736, -80.0082],
            ["98", "MEADOW", 40.3666, -80.0162],
            ["99", "MEADOW", 40.3665, -80.0167],
        ],
    )
    stops = build._Stops()
    key = build.station_stop_key(build.open_feed(folder), stops, 0, "STATION$")

    assert key("96") == key("97") and key("98") == key("99") and key("96") != key("98")
    assert [(r["name"], r.get("no_bike", False)) for r in stops.rows] == [
        ("KILLARNEY", False),
        ("MEADOW", True),
    ]


def test_a_feed_several_systems_share_is_fetched_once(tmp_path, monkeypatch) -> None:
    import io
    import zipfile

    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as archive:
        for name in sorted(fetch_gtfs.REQUIRED):
            archive.writestr(name, "x\n")
    asked = []
    monkeypatch.setattr(
        fetch_gtfs, "fetch", lambda url, headers: asked.append(url) or out.getvalue()
    )

    only = ["--only", "prt-bus", "--only", "prt-light-rail", "--only", "prt-inclines"]
    assert fetch_gtfs.main(["--out-dir", str(tmp_path), *only]) == 0

    assert len(asked) == 1
    assert (tmp_path / "README.md").read_text().count("`prt-gtfs.zip`") == 1


def test_every_system_names_its_bike_rule_and_the_agency_source() -> None:
    systems = json.loads(SYSTEMS.read_text())["systems"]

    assert len({s["id"] for s in systems}) == len(systems)
    urls: dict[str, str] = {}
    for s in systems:
        assert s["mode"] in transit.TRANSIT_MODES, s["id"]
        assert s["bike"]["source"].startswith("https://"), s["id"]
        # A short rule: the owner hates wordy text.
        assert 0 < len(s["bike"]["rule"].split()) <= 12, s["id"]
        assert s["bike"]["vehicle"] in ("all", "trip", "offpeak", "none"), s["id"]
        if "skip_routes" in s:
            re.compile(s["skip_routes"])
        for key in ("no_routes", "stations_named"):
            if key in s["bike"]:
                re.compile(s["bike"][key])
        # A colour stands in for a line the feed gives none, with the agency's own page, or
        # labelled ours where the agency publishes none.
        if "colors" in s:
            assert s["mode"] != "bus", s["id"]
            assert s["colors_source"].startswith(("https://", "our pick")), s["id"]
            assert all(re.fullmatch("#[0-9A-Fa-f]{6}", c) for c in s["colors"].values()), s["id"]
        # Systems sharing a zip share its address.
        # One saved by hand has none, so nothing can fetch it.
        assert ("url" in s["feed"]) != bool(s["feed"].get("by_hand")), s["id"]
        url = s["feed"].get("url", "by hand")
        assert urls.setdefault(s["feed"]["file"], url) == url, s["id"]
        assert s["mode"] != "bus" or s["bike"]["station"] == "any", s["id"]


def test_no_two_systems_share_a_name() -> None:
    # A trip finds a system's bike rule by its name: two "NJ TRANSIT"s gave the trains the buses'.
    names = [s["name"] for s in json.loads(SYSTEMS.read_text())["systems"]]
    assert len(names) == len(set(names))


def test_nj_transits_files_are_saved_by_hand_and_nothing_names_the_host_they_are_on() -> None:
    systems = {s["id"]: s for s in json.loads(SYSTEMS.read_text())["systems"]}
    njt = {sid: s for sid, s in systems.items() if s["operator"] == "NJ TRANSIT"}

    # Its rail feed has no light rail, so those stay on the timetable.
    north = {"njt-hudson-bergen-light-rail", "njt-newark-light-rail"}
    light_rail = {"njt-river-line", *north}
    assert set(njt) == {"njt-rail", "njt-atlantic-city-line", "njt-bus", *light_rail}
    for sid, s in njt.items():
        assert s["feed"]["by_hand"] is True, sid
        # Live with the owner's account.
        login = None if sid in light_rail else "njt-bus" if sid == "njt-bus" else "njt-rail"
        assert s.get("live", {}).get("login") == login, sid
        assert s["area"] == ("new-york-city" if sid in north else "pennsylvania-south-jersey"), sid
        # Its terms: obtained from it, never implied real time, accurate, licensed or served by it.
        assert s["credit"] == "Timetable obtained from NJ TRANSIT; may not be real time", sid
    # Its robots.txt asks every program to stay away (docs/SOURCES.md): no code has the address.
    code = [p for top in ("src", "scripts") for p in (REPO / top).rglob("*") if p.is_file()]
    host = b"content." + b"njtransit.com"
    assert not [p for p in code if "__pycache__" not in p.parts and host in p.read_bytes()]


def test_a_bus_agency_with_no_stated_rule_is_unclear_and_one_that_bars_bikes_is_none() -> None:
    # The owner, 2026-12-18: "It's very rare to have transit not include bikes" (no stated rule:
    # a bike on the rack, flagged), and Hagerstown "prohibits it" (in, for walk + transit).
    systems = {s["id"]: s for s in json.loads(SYSTEMS.read_text())["systems"]}
    for s in systems.values():
        if s["bike"].get("unclear"):
            assert s["mode"] == "bus" and s["bike"]["vehicle"] == "all", s["id"]
    assert systems["washington-county-transit"]["bike"]["vehicle"] == "none"
    assert systems["washington-county-transit"]["bike"]["source"].endswith("WCT-Schedule.pdf")
    assert systems["wintran"]["bike"].get("unclear") is True
    assert not systems["breeze"]["bike"].get("unclear")


def test_the_unclear_flag_reaches_the_schedule(tmp_path) -> None:
    feed = _feed(tmp_path / "feed")
    path = _systems(tmp_path / "systems.json")
    doc = json.loads(path.read_text())
    doc["systems"][0]["bike"]["unclear"] = True
    doc["systems"][2]["bike"]["vehicle"] = "none"
    path.write_text(json.dumps(doc))
    built, _report = build.build(
        {"ag-bus": feed, "ag-rail": feed, "ag-incline": feed}, date(2026, 12, 14), systems_path=path
    )
    schedule = transit.parse(built)

    assert [(s.id, s.unclear, s.vehicle) for s in schedule.systems] == [
        ("ag-bus", True, "all"),
        ("ag-rail", False, "all"),
        ("ag-incline", False, "none"),
    ]
    # A bike boards none of the inclines' trips; on foot they all stay.
    incline = next(p for p in built["patterns"] if p["route"] == "Monongahela Incline")
    assert {d % 2 for deps in incline["trips"].values() for d in deps} == {0}


def test_a_rail_lines_colour_is_the_feeds_and_reaches_the_map(tmp_path) -> None:
    # The owner, 2026-12-20: "Pittsburgh has colored lines on its light rail. Use those colors".
    doc = _built(tmp_path)

    colours = {s["id"]: s.get("colors") for s in doc["systems"]}
    # A bus's route colours are left out; an incline the feed gives none has none.
    assert colours == {"ag-bus": None, "ag-rail": {"Red Line": "#FB1303"}, "ag-incline": None}
    schedule = transit.parse(doc)
    rail = next(s for s in schedule.systems if s.id == "ag-rail")
    assert rail.color("Red Line") == "#FB1303" and rail.color("Blue Line") is None
    found, _ = transit.map_stops(schedule, (-81, 40, -79, 41), 16)
    assert {s.name: s.colors for s in found} == {
        "Steel Plaza Station": ("#FB1303",),
        "Palm Garden": ("#FB1303",),
        "Lower Station": (),
        "Upper Station": (),
        "Main St at 1st": (),
        "Main St at 9th": (),
    }


def test_systems_json_colours_stand_in_where_the_feed_gives_a_line_none(tmp_path) -> None:
    feed = _feed(tmp_path / "feed")
    path = _systems(tmp_path / "systems.json")
    doc = json.loads(path.read_text())
    doc["systems"][2]["colors"] = {"Monongahela Incline": "#7a5c3e", "Duquesne Incline": "#000000"}
    doc["systems"][1]["colors"] = {"Red Line": "#000000"}
    path.write_text(json.dumps(doc))
    built, _report = build.build(
        {"ag-bus": feed, "ag-rail": feed, "ag-incline": feed}, date(2026, 12, 14), systems_path=path
    )

    # Only the lines the system runs; the feed's own colour first.
    assert [s.get("colors") for s in built["systems"]] == [
        None,
        {"Red Line": "#FB1303"},
        {"Monongahela Incline": "#7A5C3E"},
    ]


# A snapshot of each rail system's lines as the build names them, and the route_color its own
# feed gave each (fetched 2026-12-20; "" = none): a feed that changes later is caught by the
# build's own warning (test_a_rail_line_left_without_a_colour_is_warned_of). Metro and MARC are
# drawn in the map's own colours.
SEPTA_RAIL = tuple(
    f"{name} Line"
    for name in (
        "Airport",
        "Chestnut Hill East",
        "Chestnut Hill West",
        "Cynwyd",
        "Fox Chase",
        "Lansdale/Doylestown",
        "Manayunk/Norristown",
        "Media/Wawa",
        "Paoli/Thorndale",
        "Trenton",
        "Warminster",
        "West Trenton",
        "Wilmington/Newark",
    )
)
FEED_LINES = {
    "mta-light-rail": {"LIGHT RAILLINK": "007499"},
    "mta-metro": {"METRO SUBWAYLINK": "008000"},
    "vre": {"Fredericksburg Line": "ff0000", "Manassas Line": "6496ff"},
    "prt-light-rail": {"Red Line": "FB1303", "Blue Line": "00E9FF", "Silver Line": "DBDBDB"},
    "prt-inclines": {"Monongahela Incline": "", "Duquesne Incline": ""},
    "septa-metro-l": {"L1": "0097D6"},
    "septa-metro-b": dict.fromkeys(("B1", "B2", "B3"), "F26100"),
    "septa-metro-m": {"M1": "5F249F"},
    "septa-trolley": {
        **dict.fromkeys(("T1", "T2", "T3", "T4", "T5"), "5A960A"),
        "G1": "FFD700",
        **dict.fromkeys(("D1", "D2"), "DC2E6B"),
    },
    # Its feed gives all 13 lines one slate.
    "septa-regional-rail": dict.fromkeys(SEPTA_RAIL, "4F758B"),
    "hrt-tide": {"Tide Light Rail": "CC66FF"},
    "patco": {"High Speed Line": "BC0035"},
    # The file the owner saved 2026-12-27.
    "njt-rail": {
        "Montclair-Boonton Line": "E66859",
        **dict.fromkeys(("Main/Bergen County Line", "Port Jervis Line"), "FFD411"),
        "Morris & Essex Line": "08A652",
        "Gladstone Branch": "A4C9AA",
        "Meadowlands Rail Line": "C1AA72",
        **dict.fromkeys(("Northeast Corridor", "Princeton Shuttle"), "DD3439"),
        "North Jersey Coast Line": "03A3DF",
        "Pascack Valley Line": "94219A",
        "Raritan Valley Line": "F2A537",
    },
    "njt-atlantic-city-line": {"Atlantic City Rail Line": "075AAA"},
    "njt-river-line": {"River LINE": "00008B"},
    # New York and New England, from their feeds (2026-12-31).
    "nyc-subway": {
        **dict.fromkeys(("1", "2", "3"), "D82233"),
        **dict.fromkeys(("4", "5", "6"), "009952"),
        "7": "9A38A1",
        **dict.fromkeys(("A", "C", "E"), "0062CF"),
        **dict.fromkeys(("B", "D", "F", "M"), "EB6800"),
        "G": "799534",
        **dict.fromkeys(("J", "Z"), "8E5C33"),
        **dict.fromkeys(("L", "S"), "7C858C"),
        **dict.fromkeys(("N", "Q", "R", "W"), "F6BC26"),
    },
    "path": {
        "Hoboken - 33rd Street": "4D92FB",
        "Hoboken - World Trade Center": "65C100",
        **dict.fromkeys(
            ("Journal Square - 33rd Street", "Journal Square - 33rd Street via Hoboken"), "FF9900"
        ),
        "Newark - World Trade Center": "D93A30",
    },
    "staten-island-railway": {"Staten Island Railway": "08179C"},
    "lirr": {
        "Babylon Branch": "00985F",
        "City Terminal Zone": "4D5357",
        "Far Rockaway Branch": "6E3219",
        **dict.fromkeys(("Greenport Service", "Ronkonkoma Branch"), "A626AA"),
        "Hempstead Branch": "CE8E00",
        "Long Beach Branch": "FF6319",
        "Montauk Branch": "00B2A9",
        "Oyster Bay Branch": "00AF3F",
        "Port Jefferson Branch": "006EC7",
        "Port Washington Branch": "C60C30",
        "West Hempstead Branch": "00A1DE",
    },
    "metro-north": {
        **dict.fromkeys(
            ("Danbury Branch", "New Canaan Branch", "New Haven Line", "Waterbury Branch"), "EE0034"
        ),
        "Harlem Line": "0039A6",
        "Hudson Line": "009B3A",
    },
    "njt-hudson-bergen-light-rail": {"Hudson-Bergen Light Rail": "008080"},
    "njt-newark-light-rail": {"Newark Light Rail": "009AD1"},
    "airtrain-jfk": {
        "Airport Terminals Loop": "F8E71C",
        "Howard Beach Train": "1BC313",
        "Jamaica Train": "D0021B",
    },
    "roosevelt-island-tram": {"Roosevelt Island Aerial Tramway": "4CD975"},
    "mbta-subway": {
        "Blue Line": "003DA5",
        "Orange Line": "ED8B00",
        "Red Line": "DA291C",
    },
    "mbta-commuter-rail": {
        **dict.fromkeys(
            (
                "Fairmount Line",
                "Fall River/New Bedford Line",
                "Fitchburg Line",
                "Framingham/Worcester Line",
                "Franklin/Foxboro Line",
                "Greenbush Line",
                "Haverhill Line",
                "Kingston Line",
                "Lowell Line",
                "Needham Line",
                "Newburyport/Rockport Line",
                "Providence/Stoughton Line",
            ),
            "80276C",
        ),
    },
    "hartford-line": {"Hartford Line": "FFFFFF"},
    "shore-line-east": {"Shore Line East": "CAE4F1"},
    "mbta-green-line": {
        **dict.fromkeys(("Green Line B", "Green Line C", "Green Line D", "Green Line E"), "00843D"),
        "Mattapan Line": "DA291C",
    },
    "nfta-metro-rail": {"Metro Rail": "005792"},
}


def test_every_rail_line_has_a_colour(monkeypatch) -> None:
    # The owner, 2026-12-20: "Each line should have a color". A rail system added later is
    # checked here too: its feed's lines go in FEED_LINES, with systems.json colours where none.
    systems = json.loads(SYSTEMS.read_text())["systems"]
    rail = [
        s for s in systems if s["mode"] not in ("bus", "ferry") and s["id"] not in build._MAP_DRAWN
    ]
    assert sorted(s["id"] for s in rail) == sorted(FEED_LINES)
    every: dict[str, str] = {}
    for config in rail:
        lines = FEED_LINES[config["id"]]
        rows = [{"route_id": name, "route_color": c} for name, c in lines.items()]
        monkeypatch.setattr(build, "_rows", lambda _feed, _name, rows=rows: rows)
        names = {name: name for name in lines}
        colours = build.route_colours(None, names, set(lines), config)
        assert sorted(colours) == sorted(lines), config["id"]
        every.update(colours)
    # The inclines (our pick) differ from each other and from the T's lines.
    pittsburgh = [every[n] for n in (*FEED_LINES["prt-light-rail"], *FEED_LINES["prt-inclines"])]
    assert len(set(pittsburgh)) == len(pittsburgh)
    # Thirteen of SEPTA's trains share its Center City stations: each has a color of its own.
    assert len({every[name] for name in SEPTA_RAIL}) == 13


def test_a_rail_line_left_without_a_colour_is_warned_of(tmp_path) -> None:
    # The owner, 2026-12-20: "Each line should have a color". The test feed's inclines have no
    # route_color; the T's Red Line has one; a bus is never warned of.
    feed = _feed(tmp_path / "feed")
    path = _systems(tmp_path / "systems.json")
    _built, report = build.build(
        {"ag-bus": feed, "ag-rail": feed, "ag-incline": feed}, date(2026, 12, 14), systems_path=path
    )
    warned = [line for line in report if "no colour for" in line]
    assert len(warned) == 1 and warned[0].startswith("ag-incline: no colour for "), warned

    # With systems.json colours for its lines, no warning.
    doc = json.loads(path.read_text())
    lines = warned[0].split("no colour for ", 1)[1].split(":", 1)[0].split(", ")
    doc["systems"][2]["colors"] = {name: "#00897B" for name in lines}
    doc["systems"][2]["colors_source"] = "our pick"
    path.write_text(json.dumps(doc))
    _built, report = build.build(
        {"ag-bus": feed, "ag-rail": feed, "ag-incline": feed}, date(2026, 12, 14), systems_path=path
    )
    assert not [line for line in report if "no colour for" in line]


def test_a_trip_rule_whose_feed_marks_no_trip_for_bikes_is_warned_of(tmp_path) -> None:
    feed = _feed(tmp_path / "feed")
    path = _systems(tmp_path / "systems.json")
    doc = json.loads(path.read_text())
    doc["systems"][2]["bike"]["vehicle"] = "trip"
    path.write_text(json.dumps(doc))
    built, report = build.build(
        {"ag-bus": feed, "ag-rail": feed, "ag-incline": feed}, date(2026, 12, 14), systems_path=path
    )

    # The test feed has no bikes_allowed column: the inclines' trips take no bike, and the build
    # says so.
    assert [line for line in report if "bikes_allowed" in line] == [
        "ag-incline: no trip says bikes_allowed 1, so a bike boards none of its trips: check the"
        " feed or set bike.vehicle in systems.json"
    ]


def test_commuter_coaches_take_no_bike_and_local_buses_keep_their_racks() -> None:
    # Route numbers from the Loudoun and OmniRide feeds (routes.txt, 2026-12).
    systems = {s["id"]: s for s in json.loads(SYSTEMS.read_text())["systems"]}

    def coach(system: str, route: str) -> bool:
        return re.fullmatch(systems[system]["bike"]["no_routes"], route) is not None

    # Loudoun: commuter (loudoun.gov/commuterbus, and the Frederick and Dale City pilots) and local.
    for route in ("181", "182", "281", "284", "488", "581", "582", "681", "886"):
        assert coach("loudoun", route), route
    for route in ("54", "57", "62", "82", "312", "321", "391", "STLCH"):
        assert not coach("loudoun", route), route
    # OmniRide: Express, the lot connectors and route 60; Local and East-West keep racks.
    for route in ("541", "611", "611-FR", "611FSTR", "612-WAR", "972-C", "60", "SLC"):
        assert coach("omniride", route), route
    for route in ("51", "65", "91", "95", "95-SS", "96"):
        assert not coach("omniride", route), route


def test_a_system_outside_the_first_areas_names_the_area_it_waits_for() -> None:
    systems = {s["id"]: s.get("area") for s in json.loads(SYSTEMS.read_text())["systems"]}

    # Norfolk's Tide, Roanoke, Blacksburg and Lynchburg came with the rest of Virginia.
    here = {"hrt-tide", "valley-metro-roanoke", "blacksburg-transit", "gltc", "dart-first-state"}
    assert {systems[sid] for sid in here} == {None}
    waiting = {"patco", "chescobus", "barta", "emta-erie"}
    assert {systems[sid] for sid in waiting} == {"pennsylvania-south-jersey"}
    later = {
        "lanta": "northern-pennsylvania",
        "lirr": "new-york-city",
        "mbta-subway": "new-england",
        "nfta-metro-rail": "upstate-new-york",
    }
    assert {sid: systems[sid] for sid in later} == later


def test_placeholder_and_map_drawn_colours_are_left_out(monkeypatch) -> None:
    # A feed that leaves route_color unset writes white or black (or one colour for every line);
    # Metro and MARC keep the map's own colours, so their cards agree with the map.
    rows = [
        {"route_id": "1", "route_color": "FFFFFF"},
        {"route_id": "2", "route_color": "000000"},
        {"route_id": "3", "route_color": "fb1303"},
    ]
    monkeypatch.setattr(build, "_rows", lambda feed, name: rows)
    names = {"1": "Blue Line", "2": "Silver Line", "3": "Red Line"}
    used = set(names.values())
    rail = {"id": "ag-rail", "mode": "light-rail"}
    assert build.route_colours(None, names, used, rail) == {"Red Line": "#FB1303"}
    assert build.route_colours(None, names, used, {"id": "marc", "mode": "rail"}) == {}
    same = [{"route_id": r, "route_color": "0039A6"} for r in ("1", "2", "3")]
    monkeypatch.setattr(build, "_rows", lambda feed, name: same)
    assert build.route_colours(None, names, used, rail) == {}


# --- Where a bus lets riders on, and off -------------------------------------------------------


def _one_bus(tmp_path: Path, trips: dict[str, list[tuple]], **system) -> tuple[dict, list[str]]:
    """The schedule of one bus system, its trips {(route's short name): [(stop, clock, pickup_type,
    drop_off_type)]}, its stops a mile apart in the order first named."""
    folder = _feed(tmp_path / "feed")
    order = list(dict.fromkeys(row[0] for rows in trips.values() for row in rows))
    _write(
        folder,
        "stops.txt",
        ["stop_id", "stop_name", "stop_lat", "stop_lon"],
        [[stop, stop, 39.2 + 0.015 * i, -76.8] for i, stop in enumerate(order)],
    )
    _write(
        folder,
        "routes.txt",
        ["route_id", "route_short_name", "route_long_name", "route_type"],
        [[f"id-{name}", name, "", 3] for name in trips],
    )
    _write(
        folder,
        "trips.txt",
        ["route_id", "service_id", "trip_id"],
        [[f"id-{name}", "WK", name] for name in trips],
    )
    _write(
        folder,
        "stop_times.txt",
        [
            "trip_id",
            "arrival_time",
            "departure_time",
            "stop_id",
            "stop_sequence",
            "pickup_type",
            "drop_off_type",
        ],
        [
            [name, f"{clock}:00", f"{clock}:00", stop, n, pickup, drop_off]
            for name, rows in trips.items()
            for n, (stop, clock, pickup, drop_off) in enumerate(rows)
        ],
    )
    path = _systems(tmp_path / "systems.json")
    config = json.loads(path.read_text())
    config["systems"] = [{**config["systems"][0], **system}]
    path.write_text(json.dumps(config))
    return build.build({"ag-bus": folder}, date(2026, 12, 14), systems_path=path)


# Into town in the morning: on at Mall and Lot, off at Pratt and Light, as GTFS says it at the
# ends (none off at the first stop, none on at the last); from the yard, where nobody rides.
COACH = [
    ("Yard", "07:00", 1, 1),
    ("Mall", "07:10", 0, 1),
    ("Lot", "07:20", "", 1),
    ("Pratt", "07:50", 1, 0),
    ("Light", "08:00", 1, 0),
]


def _day_at(schedule, hour: int, minute: int):
    when = datetime(2026, 12, 15, hour, minute, tzinfo=transit.ZONE)
    return when, transit._Day(schedule, transit.moment_of(when), bike=False)


def test_a_platform_for_employees_only_is_no_stop(tmp_path) -> None:
    # SEPTA's M calls at one between 69th Street and Parkview, and its feed lets riders on there.
    folder = _feed(tmp_path / "feed")
    rows = (folder / "stops.txt").read_text()
    (folder / "stops.txt").write_text(
        rows.replace("PALM GARDEN", "Employee Platform - Employees Only")
    )
    stops = build._Stops()
    key = build.station_stop_key(build.open_feed(folder), stops, 0)
    assert key("r2") is None
    assert stops.rows[key("r1")]["name"] == "STEEL PLAZA STATION"


def test_a_pattern_keeps_where_riders_get_on_and_off_and_no_stop_with_neither(tmp_path) -> None:
    doc, _report = _one_bus(
        tmp_path, {"320": COACH, "54": [(s, c, "", "") for s, c, *_ in COACH[1:]]}
    )

    assert {s["name"] for s in doc["stops"]} == {"Mall", "Lot", "Pratt", "Light"}, "no yard"
    coach, local = doc["patterns"]
    assert (coach["route"], coach["no_board"], coach["no_alight"]) == ("320", [2], [1])
    # Timed from the first stop riders use.
    assert coach["trips"] == {"0": [(7 * 60 + 10) * 2]}
    # Most buses take anyone anywhere: nothing is written for them.
    assert "no_board" not in local and "no_alight" not in local


def test_trips_that_all_start_before_3_am_of_their_day_still_have_run_times(tmp_path) -> None:
    # SEPTA's owl trips are at 00:30 of their own day, not 24:30 of the day before.
    built, _report = _one_bus(tmp_path, {"Owl": [("A", "00:30", 0, 0), ("B", "00:50", 0, 0)]})
    schedule = transit.parse(built)
    a, b = (next(s.index for s in schedule.stops if s.name == name) for name in "AB")
    _when, day = _day_at(schedule, 0, 20)
    assert day.reach(a, 20.0)[b].ride_s == 20 * 60


def test_a_trip_after_midnight_dated_the_new_day_is_planned_and_on_the_card(tmp_path) -> None:
    # SEPTA's 12:30 am bus is 00:30 of the new day. Tuesday is the 15th; the stops are a mile apart.
    built, _report = _one_bus(
        tmp_path,
        {
            "17": [("A", "00:30", 0, 0), ("B", "00:36", 0, 0)],
            "9": [("A", "06:00", 0, 0), ("B", "06:06", 0, 0)],
        },
    )
    schedule = transit.parse(built)
    a, b = ([-76.8, 39.2], [-76.8, 39.215])

    def said(hour: int, minute: int, day: int = 16):
        when = datetime(2026, 12, day, hour, minute, tzinfo=transit.ZONE)
        plan = transit.plan_walk_transit(schedule, a, b, when, NoWalks())
        rides = [
            transit.clock(leg.depart, leg.service_day)
            for o in plan.options
            for leg in o.legs
            if leg.transit
        ]
        card = {
            t.route: t.depart and transit.clock(t.depart, t.service_day or date(2026, 12, day - 1))
            for t in transit.station_times(schedule, a, when, bus=True)
            if t.toward == "B" or t.kind == "none"
        }
        return rides, card

    assert said(0, 20) == (["12:30 am"], {"17": "12:30 am", "9": "6:00 am"})
    # Gone: not said to be next.
    assert said(1, 0) == ([], {"17": None, "9": "6:00 am"})
    # And asked for just before midnight, the evening before.
    rides, _card = said(23, 50, 15)
    assert rides == ["12:30 am"]
    late = transit.station_times(
        schedule, a, datetime(2026, 12, 15, 23, 50, tzinfo=transit.ZONE), bus=True
    )
    assert transit.clock(next(t.depart for t in late if t.route == "17"), date(2026, 12, 15)) == (
        "12:30 am"
    )


def test_a_line_offered_after_midnight_is_not_said_to_have_no_service(tmp_path) -> None:
    # The 12:05 am trip is the new day's (Wednesday the 16th's), asked for either side of midnight.
    built, _report = _one_bus(tmp_path, {"17": [("A", "00:05", 0, 0), ("B", "00:11", 0, 0)]})
    built["systems"][0]["idle_notes"] = True
    schedule = transit.parse(built)
    a, b = ([-76.8, 39.2], [-76.8, 39.215])
    for when in (datetime(2026, 12, 15, 23, 50), datetime(2026, 12, 16, 0, 2)):
        plan = transit.plan_walk_transit(
            schedule, a, b, when.replace(tzinfo=transit.ZONE), NoWalks()
        )
        assert any(leg.transit for o in plan.options for leg in o.legs), when
        assert not [note for note in plan.notes if "no service" in note], when
    # Gone at 1 am: said.
    late = datetime(2026, 12, 16, 1, 0, tzinfo=transit.ZONE)
    notes = transit.plan_walk_transit(schedule, a, b, late, NoWalks()).notes
    assert any("no service at this time" in note for note in notes)


def test_every_area_a_system_waits_for_is_one_of_the_maps() -> None:
    # A misspelled one would hide its system for good.
    waiting = {s["area"] for s in json.loads(SYSTEMS.read_text())["systems"] if "area" in s}
    assert waiting <= {*settings.KNOWN_COVERAGE_AREAS, *settings.KNOWN_JOINED_AREAS}


def test_a_stops_name_leaves_out_septas_code_for_its_side_of_the_corner(tmp_path) -> None:
    names = ("Broad St & Snyder Av - MBNS", "Chester Rd & 5th St - 2 FS", "Dock 5 - North")
    built, _report = _one_bus(tmp_path, {"9": [(n, f"08:{i}0", 0, 0) for i, n in enumerate(names)]})
    said = [s.name for s in transit.parse(built).stops]
    assert [name.rsplit(" - ")[-1] for name in said] == [said[0], said[1], "North"]


def test_a_repeated_trip_is_timed_from_its_first_stop_though_that_is_left_out(tmp_path) -> None:
    _one_bus(tmp_path, {"320": COACH})
    folder = tmp_path / "feed"
    _write(
        folder,
        "frequencies.txt",
        ["trip_id", "start_time", "end_time", "headway_secs"],
        [["320", "08:00:00", "09:00:00", 1800]],
    )
    doc, _report = build.build(
        {"ag-bus": folder}, date(2026, 12, 14), systems_path=tmp_path / "systems.json"
    )
    # From the yard at 8:00 and 8:30, so from Mall ten minutes later.
    assert doc["patterns"][0]["trips"] == {"0": [(8 * 60 + 10) * 2, (8 * 60 + 40) * 2]}


def test_a_plan_boards_and_leaves_only_where_the_bus_lets_riders(tmp_path) -> None:
    doc, _report = _one_bus(tmp_path, {"320": COACH})
    schedule = transit.parse(doc)
    at = {s.name: s.index for s in schedule.stops}
    _when, day = _day_at(schedule, 7, 0)

    def rides(stop: str) -> set[str]:
        return {schedule.stops[to].name for to in day.reach(at[stop], 7 * 60)}

    assert rides("Mall") == {"Pratt", "Light"} and rides("Lot") == {"Pratt", "Light"}
    assert rides("Pratt") == set()
    # Beside a drop-off stop, the stop to walk to is one the bus takes riders at.
    pratt = schedule.stops[at["Pratt"]].point
    near, more = transit._candidates(schedule, pratt, False, 9000, 9000, boarding=True)
    assert {s.name for s in near + more} == {"Mall", "Lot"}
    near, more = transit._candidates(schedule, pratt, False, 9000, 9000, boarding=False)
    assert {s.name for s in near + more} == {"Pratt", "Light"}


def test_a_stops_card_says_no_bus_that_only_lets_riders_off(tmp_path) -> None:
    doc, _report = _one_bus(tmp_path, {"320": COACH})
    schedule = transit.parse(doc)
    points = {s.name: s.point for s in schedule.stops}
    when, _day = _day_at(schedule, 7, 0)

    assert transit.station_times(schedule, points["Pratt"], when, bus=True) == []
    lot = transit.station_times(schedule, points["Lot"], when, bus=True)
    assert [(t.route, t.depart, t.toward) for t in lot] == [("320", 7 * 60 + 20, "Light")]


def test_a_schedule_built_before_the_flags_boards_everywhere(tmp_path) -> None:
    doc, _report = _one_bus(tmp_path, {"320": COACH})
    for pattern in doc["patterns"]:
        pattern.pop("no_board", None)
        pattern.pop("no_alight", None)
    schedule = transit.parse(doc)
    at = {s.name: s.index for s in schedule.stops}
    _when, day = _day_at(schedule, 7, 0)
    assert {schedule.stops[to].name for to in day.reach(at["Mall"], 7 * 60)} == {
        "Lot",
        "Pratt",
        "Light",
    }


def test_a_route_the_systems_table_leaves_out_is_not_built(tmp_path) -> None:
    trips = {"9999A": [("Test", "09:00", "", ""), ("Test 2", "09:05", "", "")], "54": COACH[1:]}
    doc, _report = _one_bus(tmp_path, trips, skip_routes="9999[A-Z]?")

    assert {p["route"] for p in doc["patterns"]} == {"54"}
    assert not any(s["name"].startswith("Test") for s in doc["stops"])
    assert doc["systems"][0]["route_ids"] == {"id-54": "54"}


def test_a_bus_system_can_be_held_by_the_numbers_riders_see(tmp_path) -> None:
    # NJ TRANSIT's live bus feed names a stop by its public number and a line by its name, and those
    # numbers are other stops' ids in its timetable (the owner's check on beta, 2026-12-28).
    _one_bus(tmp_path, {"54": COACH})
    stops = tmp_path / "feed" / "stops.txt"
    with stops.open(newline="") as f:
        rows = list(csv.DictReader(f))
    for n, row in enumerate(rows):
        row["stop_code"] = str(10001 + n) if n else ""
    _write(tmp_path / "feed", "stops.txt", list(rows[0]), [list(r.values()) for r in rows])
    path = tmp_path / "systems.json"
    config = json.loads(path.read_text())
    config["systems"][0]["public_ids"] = True
    path.write_text(json.dumps(config))
    doc, _report = build.build({"ag-bus": tmp_path / "feed"}, date(2026, 12, 14), systems_path=path)
    assert doc["systems"][0]["route_ids"] == {"54": "54"}
    code = {r["stop_name"]: [r["stop_code"]] if r["stop_code"] else [] for r in rows}
    assert all(s["ids"] == code[s["name"]] for s in doc["stops"])
    assert transit.parse(doc).systems[0].public_ids


def test_fairfax_connectors_test_routes_are_left_out() -> None:
    systems = {s["id"]: s for s in json.loads(SYSTEMS.read_text())["systems"]}
    skipped = re.compile(systems["fairfax-connector"]["skip_routes"])
    assert all(skipped.fullmatch(route) for route in ("9999A", "9999B", "9999C"))
    assert not any(skipped.fullmatch(route) for route in ("101", "599", "950", "RIBS1"))
