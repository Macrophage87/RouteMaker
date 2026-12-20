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
from datetime import date
from pathlib import Path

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
        assert urls.setdefault(s["feed"]["file"], s["feed"]["url"]) == s["feed"]["url"], s["id"]
        assert s["mode"] != "bus" or s["bike"]["station"] == "any", s["id"]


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
FEED_LINES = {
    "mta-light-rail": {"LIGHT RAILLINK": "007499"},
    "mta-metro": {"METRO SUBWAYLINK": "008000"},
    "vre": {"Fredericksburg Line": "ff0000", "Manassas Line": "6496ff"},
    "prt-light-rail": {"Red Line": "FB1303", "Blue Line": "00E9FF", "Silver Line": "DBDBDB"},
    "prt-inclines": {"Monongahela Incline": "", "Duquesne Incline": ""},
}


def test_every_rail_line_has_a_colour(monkeypatch) -> None:
    # The owner, 2026-12-20: "Each line should have a color". A rail system added later is
    # checked here too: its feed's lines go in FEED_LINES, with systems.json colours where none.
    systems = json.loads(SYSTEMS.read_text())["systems"]
    rail = [s for s in systems if s["mode"] != "bus" and s["id"] not in build._MAP_DRAWN]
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


def test_no_system_lies_wholly_outside_the_map() -> None:
    ids = {s["id"] for s in json.loads(SYSTEMS.read_text())["systems"]}

    # Norfolk's Tide, Roanoke, Blacksburg and Lynchburg have no stop in any area.
    assert not ids & {"hrt-tide", "valley-metro", "blacksburg-transit", "gltc"}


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
