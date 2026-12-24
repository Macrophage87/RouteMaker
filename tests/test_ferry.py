"""Ferries as scheduled transit (systems.json `mode` ferry): the build, the trips, the docks on the
map and at a card, on two invented feeds and a systems file of the tests' own (no ferry is in
systems.json yet).

One agency's zip holds a bus, a rail line and two ferry routes (`route_types` [4] keeps the
ferries): Harbor, Point to Island every 30 min, its Island dock two gates of one parent station; and
Beach, Island to Beach, summer only. Another operator shares the Point pier: Shuttle, Point to
Island every 10 min in the afternoon. The water between the docks is wider than a walk."""

from __future__ import annotations

import json
from dataclasses import replace
from datetime import date

import pytest
from test_transit import Straight, at, build, transit_legs
from test_transit_systems import _write

from core import gbfs, ride_places, transit
from routemaker import lang

DAILY = [1, 1, 1, 1, 1, 1, 1]
POINT = (-74.0720, 40.6440)
ISLAND = (-74.0126, 40.7013)
BEACH = (-73.9000, 40.6000)
START, END = [-74.0750, 40.6430], [-74.0100, 40.7030]
TUESDAY = at(2026, 12, 29, 10, 3)

STOPS = ["stop_id", "stop_name", "stop_lat", "stop_lon", "location_type", "parent_station"]
TIMES = ["trip_id", "arrival_time", "departure_time", "stop_id", "stop_sequence"]


def _clock(minute: int) -> str:
    return f"{minute // 60:02d}:{minute % 60:02d}:00"


def _feed(folder, routes, stops, trips, calendar):
    """`trips`: (route, service, first minute, the last start, every, run minutes, stop ids)."""
    folder.mkdir()
    _write(folder, "agency.txt", ["agency_id", "agency_name"], [["a", "Agency"]])
    names = ["route_id", "route_short_name", "route_long_name", "route_type", "route_color"]
    _write(folder, "routes.txt", names, routes)
    _write(folder, "stops.txt", STOPS, stops)
    week = "monday tuesday wednesday thursday friday saturday sunday".split()
    _write(folder, "calendar.txt", ["service_id", *week, "start_date", "end_date"], calendar)
    rows, times = [], []
    shape = []
    for route, service, first, last, every, run, called in trips:
        for start in range(first, last + 1, every):
            trip = f"{route}-{called[0]}-{start}"
            rows.append([route, service, trip, f"{route}-{called[0]}"])
            for i, stop in enumerate(called):
                clock = _clock(start + i * run)
                times.append([trip, clock, clock, stop, i + 1])
        place = {s[0]: (s[2], s[3]) for s in stops}
        (la, lo), (lb, lb2) = place[called[0]], place[called[-1]]
        bend = ((la + lb) / 2 + 0.004, (lo + lb2) / 2 - 0.004)
        for i, (lat, lon) in enumerate(((la, lo), bend, (lb, lb2))):
            shape.append([f"{route}-{called[0]}", lat, lon, i + 1])
    _write(folder, "trips.txt", ["route_id", "service_id", "trip_id", "shape_id"], rows)
    _write(folder, "stop_times.txt", TIMES, times)
    _write(
        folder, "shapes.txt", ["shape_id", "shape_pt_lat", "shape_pt_lon", "shape_pt_sequence"],
        shape,
    )  # fmt: skip
    return folder


def _row(stop_id, name, place, kind="0", parent=""):
    return [stop_id, name, place[1], place[0], kind, parent]


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    folder = tmp_path_factory.mktemp("ferries")
    near = lambda p, d: (p[0] + d, p[1])  # noqa: E731
    harbor = _feed(
        folder / "harbor",
        [
            ["b", "7", "", 3, ""],
            ["r", "", "Shore Line", 2, "00FF00"],
            ["h", "", "Harbor", 4, "FF6B00"],
            ["s", "", "Beach", 4, ""],
        ],
        [
            _row("point", "Point", POINT),
            _row("island", "Island Terminal", ISLAND, "1"),
            _row("gate-a", "Island Gate A", near(ISLAND, 0.0004), "0", "island"),
            _row("gate-b", "Island Gate B", near(ISLAND, -0.0004), "0", "island"),
            _row("beach", "Beach", BEACH),
            _row("train", "Dockside Station", near(POINT, 0.001)),
            _row("train2", "Inland Station", (-74.15, 40.63)),
            _row("bus", "Point", near(POINT, 0.002)),
            _row("bus2", "Hill St", (-74.10, 40.64)),
        ],
        [
            ("h", "ALL", 360, 1380, 30, 25, ("point", "gate-a")),
            ("h", "ALL", 360, 1380, 30, 25, ("gate-b", "point")),
            ("s", "SUMMER", 540, 1080, 60, 40, ("gate-b", "beach")),
            ("s", "SUMMER", 600, 1140, 60, 40, ("beach", "gate-b")),
            ("r", "ALL", 360, 1380, 20, 9, ("train", "train2")),
            ("b", "ALL", 360, 1380, 20, 9, ("bus", "bus2")),
        ],
        [
            ["ALL", *DAILY, "20261201", "20271231"],
            ["SUMMER", *DAILY, "20270515", "20270915"],
        ],
    )
    shuttle = _feed(
        folder / "shuttle",
        [["x", "", "Shuttle", 4, ""]],
        [_row("p", "Point Pier", POINT), _row("i", "Island Landing", near(ISLAND, 0.003))],
        [
            ("x", "ALL", 720, 1080, 10, 20, ("p", "i")),
            ("x", "ALL", 720, 1080, 10, 20, ("i", "p")),
        ],
        [["ALL", *DAILY, "20261201", "20271231"]],
    )

    def system(system_id, name, mode, words, types, rule=""):
        return {
            "id": system_id, "name": name, "operator": "Agency", "mode": mode, "words": words,
            "route_name": "long", "credit": f"{name} (scheduled times)", "route_types": types,
            "feed": {"file": f"{system_id}.zip", "url": "https://example.test/gtfs.zip"},
            "bike": {"vehicle": "all", "station": "station", "rule": rule,
                     "source": "https://example.test/bikes"},
        }  # fmt: skip

    systems = folder / "systems.json"
    systems.write_text(
        json.dumps(
            {
                "systems": [
                    system("bay", "Bay Ferry", "ferry", "the {route} ferry", [4],
                           "Walk your bike aboard."),
                    system("other", "Other Boats", "ferry", "the {route} ferry", [4]),
                    system("shore", "Shore Rail", "rail", "the {route}", [2]),
                    system("bay-bus", "Bay Bus", "bus", "bus {route}", [3]),
                ]
            }
        )
    )  # fmt: skip
    doc, report = build.build(
        {"bay": harbor, "other": shuttle, "shore": harbor, "bay-bus": harbor},
        date(2026, 12, 23),
        systems_path=systems,
    )
    return doc, report


@pytest.fixture(scope="module")
def schedule(built):
    return transit.parse(json.loads(json.dumps(built[0])))


class Asked(Straight):
    """The street router, keeping what it was asked."""

    def __init__(self) -> None:
        super().__init__()
        self.legs: list[tuple] = []

    def ride(self, a, b):
        self.legs.append((tuple(a), tuple(b)))
        return super().ride(a, b)

    def walk(self, a, b):
        self.legs.append((tuple(a), tuple(b)))
        return super().walk(a, b)


def on_the_ferry(schedule, plan):
    found = next(o for o in plan.options if [leg.mode for leg in transit_legs(o)] == ["ferry"])
    return transit.choose(plan, found.key, schedule)


# --- The build ------------------------------------------------------------------------------


def test_a_shared_feed_keeps_its_ferries_apart_and_gates_are_one_dock(built, schedule) -> None:
    doc, report = built
    assert {s["id"]: s["mode"] for s in doc["systems"]} == {
        "bay": "ferry", "other": "ferry", "shore": "rail", "bay-bus": "bus",
    }  # fmt: skip
    of = lambda system: {s.name for s in schedule.stops if s.system == system}  # noqa: E731
    assert of(0) == {"Point", "Island Terminal", "Beach"}
    assert of(1) == {"Point Pier", "Island Landing"}
    # Not moved to the bus pole of its name 0.1 mi [0.2 km] off in the same zip.
    assert next(s.point for s in schedule.stops if s.system == 0 and s.name == "Point") == POINT
    assert {p.route for p in schedule.patterns if p.system == 0} == {"Harbor", "Beach"}
    # A dock's mark is its own, so a ferry with no line colour is not warned of; a rail line is.
    assert not [line for line in report if "no colour" in line]
    assert doc["systems"][0]["colors"] == {"Harbor": "#FF6B00"}


# --- A trip ---------------------------------------------------------------------------------


def test_own_bike_takes_the_ferry_with_the_systems_rule_and_no_station_words(schedule) -> None:
    router = Asked()
    plan = transit.plan_bike(schedule, START, END, TUESDAY, router, 18.0)
    body = transit.block(on_the_ferry(schedule, plan), schedule)
    assert [s["mode"] for s in body["steps"]] == ["ride", "enter", "ferry", "exit", "ride"]
    texts = [s["text"] for s in body["steps"]]
    assert texts[1] == "Allow 2 min to board."
    assert texts[2].startswith("Take the Harbor ferry at 10:30 am scheduled from Point: ")
    assert texts[2].endswith(
        "next ferry after that: 11:00 am scheduled. Ride 25 min to Island Terminal."
    )
    assert texts[3] == "Allow 2 min to get off."
    said = " ".join([*texts, *body["notes"]]).lower()
    assert not [w for w in ("elevator", "into the station", "train", "platform") if w in said]
    assert "Bay Ferry: walk your bike aboard." in body["notes"]
    chosen = next(o for o in body["options"] if o["chosen"])
    assert chosen["label"] == "Ride, Bay Ferry to Island Terminal (Harbor), ride"
    assert [leg["mode"] for leg in chosen["legs"]] == ["ride", "ferry", "ride"]
    assert not chosen["elevator_out"]


def test_the_bike_is_said_only_by_a_rule_and_the_dock_time_is_the_docks(schedule) -> None:
    # The other operator's pier: no rule in its entry, so nothing is said about the bike.
    plan = transit.plan_bike(schedule, START, END, at(2026, 12, 29, 13, 3), Asked(), 18.0)
    option = next(
        o for o in plan.options if [leg.system for leg in transit_legs(o)] == ["Other Boats"]
    )
    body = transit.block(transit.choose(plan, option.key, schedule), schedule)
    assert not [note for note in body["notes"] if "aboard" in note]
    assert body["steps"][2]["text"].startswith("Take the Shuttle ferry (every 10 min, scheduled;")
    docks = [leg for leg in option.legs if leg.mode in (transit.ENTER, transit.EXIT)]
    assert [leg.seconds for leg in docks] == [transit.ACCESS_DOCK_S] * 2
    assert all(leg.dock and not leg.elevator for leg in docks)
    # A rail station keeps its own times and words.
    station = next(s for s in schedule.stops if s.name == "Dockside Station")
    into = transit._access_leg(schedule, transit.ENTER, station, True)
    assert (into.seconds, into.words()) == (
        transit.ACCESS_BIKE_S,
        "About 4 min into the station by the elevator.",
    )
    on_foot = transit._access_leg(schedule, transit.EXIT, station, False)
    assert (on_foot.seconds, on_foot.dock) == (transit.ACCESS_WALK_S, False)


def test_on_foot_and_the_crossing_is_never_the_street_routers(schedule) -> None:
    router = Asked()
    plan = transit.plan_walk_transit(schedule, START, END, TUESDAY, router)
    plan = transit.drawn(plan, router)
    body = transit.block(plan, schedule)
    assert [s["mode"] for s in body["steps"]] == ["walk", "enter", "ferry", "exit", "walk"]
    assert not [n for n in body["notes"] if "aboard" in n]
    docks = {s.point for s in schedule.stops}
    assert router.legs
    assert not [leg for leg in router.legs if leg[0] in docks and leg[1] in docks]
    # The leg is drawn on the trip as other transit legs are, by the feed's own line.
    crossing = body["steps"][2]["coordinates"]
    assert crossing[0] == list(POINT) and len(crossing) == 3


@pytest.mark.parametrize("code", [c for c in lang.LANGUAGES if c != "en"])
def test_a_ferry_trip_is_worded_in_every_language(schedule, code) -> None:
    english = transit.plan_walk_transit(schedule, START, END, TUESDAY, Straight())
    before = [s["text"] for s in transit.block(english, schedule)["steps"]]
    with lang.speaking(code):
        plan = transit.plan_walk_transit(schedule, START, END, TUESDAY, Straight())
        texts = [s["text"] for s in transit.block(plan, schedule)["steps"]]
    assert all(a != b for a, b in zip(before, texts, strict=True))
    if code == "es":
        assert texts[1] == "Calcule 2 min para embarcar."
        assert texts[2].startswith("Tome el ferry Harbor, sale 10:30 am")


def test_a_ferry_that_takes_no_bike_is_kept_with_the_bike_parked_at_the_dock(schedule) -> None:
    barred = replace(schedule, systems=[replace(s, vehicle="none") for s in schedule.systems])
    plan = transit.plan_bike(barred, START, END, TUESDAY, Asked(), 18.0)
    parked = next(o for o in plan.options if o.parked_at)
    assert transit.parked_words(parked) == "No bikes on this ferry: park yours at Point."
    into = next(leg for leg in parked.legs if leg.parks)
    assert into.seconds == transit.PARK_S + transit.ACCESS_DOCK_S
    assert into.words() == "Park your bike: about 4 min."
    body = transit.block(transit.choose(plan, parked.key, barred), barred)
    assert [s["mode"] for s in body["steps"]] == ["ride", "enter", "ferry", "exit", "walk"]
    with lang.speaking("es"):
        assert transit.parked_words(parked).startswith("No se permiten bicicletas en este ferry")


def test_a_bikeshare_ride_to_and_from_a_ferry_has_the_docks_time_not_a_stations(schedule) -> None:
    def stand(key, at_point, bikes):
        return (
            gbfs.Station(key, key, at_point[0], at_point[1], 20),
            gbfs.StationStatus(key, bikes, 0, 20 - bikes, True, True, True),
        )

    far = lambda p, d: (p[0], p[1] + d)  # noqa: E731
    start, end = list(far(POINT, -0.015)), list(far(ISLAND, 0.015))
    stands = [
        stand("Home", start, 9), stand("Pier", POINT, 9), stand("Landing", ISLAND, 9),
        stand("Work", end, 9),
    ]  # fmt: skip
    docks = gbfs.Snapshot(
        fetched_at=0.0,
        stations=[s for s, _ in stands],
        status={s.station_id: status for s, status in stands},
    )
    plan = transit.plan_bikeshare(schedule, start, end, TUESDAY, Straight(), docks)
    option = on_the_ferry(schedule, plan).option
    assert [leg.mode for leg in option.legs] == [
        "take", "bikeshare", "walk", "enter", "ferry", "exit", "take", "bikeshare", "walk",
    ]  # fmt: skip
    piers = [leg for leg in option.legs if leg.mode in (transit.ENTER, transit.EXIT)]
    assert all(leg.dock and leg.seconds == transit.ACCESS_DOCK_S for leg in piers)
    assert [leg.dock_s for leg in option.legs if leg.dock_s] == [60.0, 30.0, 60.0, 30.0]
    assert piers[0].words() == "Allow 2 min to board."


# --- Seasons --------------------------------------------------------------------------------


def test_a_summer_route_runs_in_its_season_only(schedule) -> None:
    to_beach = [-73.9010, 40.6010]
    summer = transit.plan_bike(
        schedule, [-74.0130, 40.7020], to_beach, at(2027, 7, 6, 10, 0), Asked(), 18.0
    )
    assert "Bay Ferry" in {leg.system for o in summer.options for leg in transit_legs(o)}
    winter = transit.plan_bike(schedule, [-74.0130, 40.7020], to_beach, TUESDAY, Asked(), 18.0)
    assert not [o for o in winter.options if transit_legs(o)]
    times = transit.station_times(schedule, BEACH, TUESDAY, ferry=True)
    assert [(t.route, t.kind, t.today) for t in times] == [("Beach", "none", False)]
    # A dock out of season is not one "closed today" (`STATION_IN_USE_DAYS`).
    assert transit.closed_stations(schedule, transit.moment_of(TUESDAY)) == []


# --- The map and a dock's card --------------------------------------------------------------


def test_docks_show_from_the_stations_zooms_marked_as_docks(schedule) -> None:
    box = (-74.2, 40.55, -73.85, 40.75)
    assert transit.map_stops(schedule, box, 9.9) == ([], False)
    far = {s.name: s for s in transit.map_stops(schedule, box, transit.MAP_RAIL_MIN_ZOOM)[0]}
    assert {name for name, s in far.items() if s.ferry} == {
        "Point", "Island Terminal", "Beach", "Point Pier", "Island Landing",
    }  # fmt: skip
    assert {name for name, s in far.items() if not s.ferry} == {
        "Dockside Station",
        "Inland Station",
    }
    assert not [s for s in far.values() if s.bus or s.commuter]
    assert far["Point"].bike == transit.BIKE_YES


def test_a_shared_piers_card_lists_every_operator_and_no_train(schedule) -> None:
    afternoon = at(2026, 12, 29, 13, 3)
    pier = transit.station_times(schedule, POINT, afternoon, timetable=True, ferry=True)
    # Each boat by its next departure, never "every 10 min", with the day's rest for Timetable.
    assert [(t.system.name, t.kind, t.toward) for t in pier] == [
        ("Bay Ferry", "next", "Island Terminal"),
        ("Other Boats", "next", "Island Landing"),
    ]
    assert len(pier[1].departures) > 10
    station = next(s for s in schedule.stops if s.name == "Dockside Station")
    trains = transit.station_times(schedule, station.point, afternoon)
    assert {t.system.name for t in trains} == {"Shore Rail"}
    buses = transit.station_times(schedule, (POINT[0] + 0.002, POINT[1]), afternoon, bus=True)
    assert {t.system.name for t in buses} == {"Bay Bus"}


def test_a_card_speaks_for_the_kind_tapped_not_the_nearest_stop(schedule) -> None:
    station = next(s for s in schedule.stops if s.name == "Dockside Station").point

    def systems(point, **kind):
        cards = transit.card_stops(schedule, point, **kind)
        return {schedule.systems[i].name for i in cards}

    # Along the 84 m from the station to the pier and at each end, whichever is the nearer.
    for part in (0.0, 0.4, 0.6, 1.0):
        point = [a + (b - a) * part for a, b in zip(station, POINT, strict=True)]
        assert systems(point) == {"Shore Rail"}
        assert systems(point, ferry=True) == {"Bay Ferry", "Other Boats"}
    bus = (POINT[0] + 0.002, POINT[1])
    assert systems(bus, bus=True) == systems(bus, bus=True, ferry=True) == {"Bay Bus"}


def test_a_dock_offers_the_transit_ride_types_as_a_station_does(built, tmp_path) -> None:
    path = tmp_path / "schedule.json"
    path.write_text(json.dumps(built[0]))
    rows = ride_places._transit(path, date(2026, 12, 29))
    x, y = ride_places.cell(BEACH)

    def near(kind):
        runs = rows[kind].get(str(y), [])
        return any(a <= x < a + n for a, n in zip(runs[::2], runs[1::2], strict=True))

    assert near("rail") and near("walk") and not near("bus")


@pytest.mark.django_db
def test_the_api_says_a_dock_and_a_ferry_leg(client, settings, monkeypatch, built, tmp_path):
    path = tmp_path / "transit-schedule.json"
    path.write_text(json.dumps(built[0]))
    settings.TRANSIT_SCHEDULE_PATH = path
    from core import api

    monkeypatch.setattr(api.timezone, "now", lambda: TUESDAY)
    box = {"w": -74.2, "s": 40.55, "e": -73.85, "n": 40.75, "zoom": 12}
    stops = client.get("/api/transit/stops", box).json()["stops"]
    assert {s["name"] for s in stops if s.get("ferry")} >= {"Point", "Beach"}
    # Every other stop's answer is as it was: no new key.
    assert all("ferry" not in s for s in stops if s["name"].endswith("Station"))
    asked = {"lon": POINT[0], "lat": POINT[1], "at": "2026-12-29T10:03:00"}
    # A request without `ferry` is a train station's, as before there were docks.
    trains = client.get("/api/transit/station-times", asked).json()["lines"]
    assert {line["mode"] for line in trains} == {"rail"}
    asked["ferry"] = 1
    lines = client.get("/api/transit/station-times", asked).json()["lines"]
    assert [(line["mode"], line["time"]) for line in lines][0] == ("ferry", "10:30 am")
    # The live arrivals are asked for the same kind.
    kinds = []
    monkeypatch.setattr(
        api.live_arrivals, "arrivals", lambda *a, ferry=False, **k: kinds.append(ferry) or []
    )
    now = {"lon": POINT[0], "lat": POINT[1]}
    client.get("/api/transit/station-times", now)
    client.get("/api/transit/station-times", {**now, "ferry": 1})
    assert kinds == [False, True]
    schedule = transit.parse(built[0])
    plan = transit.plan_bike(schedule, START, END, TUESDAY, Straight(), 18.0)
    body = transit.block(on_the_ferry(schedule, plan), schedule)
    for step in body["steps"]:
        api.TransitStepOut.model_validate(step)
    for option in body["options"]:
        api.TransitOptionOut.model_validate(option)
