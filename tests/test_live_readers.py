"""Live arrivals beyond one GTFS-realtime address for a system (core.live_readers and
core.live_arrivals `kind`, `urls`; core.gtfs_rt's NYCT extension): SEPTA Regional Rail's station
answers, PATH's one file and the subway's several feeds. The answers in tests/data/live_arrivals are
real ones of 2026-12-24, trimmed to a few trains; the timetable is a small one written here in GTFS
with the agencies' own stop ids, line names and those trains' own times, and built by
scripts/build_transit_schedule.py. Of these, systems.json has SEPTA's alone so far."""

from __future__ import annotations

import json
from dataclasses import replace
from datetime import date, datetime
from pathlib import Path
from types import SimpleNamespace

import pytest
from test_live_arrivals import Clock
from test_transit import build

from core import gtfs_rt, live_arrivals, live_readers, transit

DATA = Path(__file__).parent / "data" / "live_arrivals"
SEPTA_URL = "https://rail.example.org/api/Arrivals/index.php"
PATH_URL = "https://path.example.org/ridepath.json"
SUBWAY = [f"https://subway.example.org/feeds/{name}" for name in ("one", "n", "l")]
MTA_CREDIT = "Data: MTA, may not be real time"
BIKE = {"vehicle": "all", "station": "station", "rule": "", "source": ""}


def system(id_: str, mode: str, live: dict, **more) -> dict:
    words = {"name": id_, "operator": id_, "words": "the {route}", "credit": id_}
    return {"id": id_, "mode": mode, "bike": BIKE, "live": live, **words, **more}


SYSTEMS = [
    system(
        "septa",
        "rail",
        {"kind": "septa-rail", "url": SEPTA_URL, "credit": "Data: SEPTA"},
        route_name="long",
    ),
    system(
        "path",
        "metro",
        {"kind": "path", "url": PATH_URL, "credit": "Data: PATH"},
        route_name="long",
    ),
    system("subway", "metro", {"url": SUBWAY[0], "urls": SUBWAY[1:], "credit": MTA_CREDIT}),
]
# stop id: (name, lat, lon, parent station)
STOPS = {
    "septa": {
        "90005": ("Suburban Station", 39.95389, -75.16778, ""),
        "90006": ("Jefferson Station", 39.9525, -75.15806, ""),
        "90007": ("Temple University", 39.98139, -75.14944, ""),
        "90205": ("Marcus Hook", 39.82167, -75.41944, ""),
        "90228": ("Norristown Elm Street", 40.12083, -75.345, ""),
        "90327": ("West Trenton", 40.25778, -74.81528, ""),
        "90406": ("Penn Medicine Station", 39.94806, -75.19028, ""),
        "90407": ("Fern Rock Transit Center", 40.04055, -75.13472, ""),
        "90417": ("Warminster", 40.19528, -75.08916, ""),
        "90538": ("Doylestown", 40.30639, -75.13028, ""),
        "90701": ("Trenton Transit Center", 40.21851, -74.75393, ""),
        "90711": ("North Philadelphia Amtrak", 39.99722, -75.155, ""),
        "90801": ("Chestnut Hill West", 40.07639, -75.20834, ""),
        "90810": ("North Philadelphia Septa", 39.99778, -75.15639, ""),
    },
    "path": {
        f"place_{code}": (name, lat, lon, "")
        for code, name, lat, lon in (
            ("NWK", "Newark", 40.7347, -74.1642),
            ("JSQ", "Journal Square", 40.7331, -74.0629),
            ("HOB", "Hoboken", 40.7359, -74.0292),
            ("33S", "33rd Street", 40.7489, -73.9881),
            ("WTC", "World Trade Center", 40.7126, -74.0099),
        )
    },
    "subway": {
        "101": ("Van Cortlandt Park-242 St", 40.8892, -73.8986, ""),
        "127": ("Times Sq-42 St", 40.7553, -73.9875, ""),
        "142": ("South Ferry", 40.7021, -74.0137, ""),
        "R01": ("Astoria-Ditmars Blvd", 40.775, -73.912, ""),
        "R16": ("Times Sq-42 St", 40.7547, -73.9868, ""),
    },
}
ROUTES = {
    "septa": {
        "CHW": "Chestnut Hill West Line",
        "LAN": "Lansdale/Doylestown Line",
        "MED": "Media/Wawa Line",
        "NOR": "Manayunk/Norristown Line",
        "TRE": "Trenton Line",
        "WAR": "Warminster Line",
        "WIL": "Wilmington/Newark Line",
        "WTR": "West Trenton Line",
    },
    "path": {
        "ATW": "Journal Square - 33rd Street via Hoboken",
        "BLU": "Hoboken - 33rd Street",
        "GRE": "Hoboken - World Trade Center",
        "RED": "Newark - World Trade Center",
        "YEL": "Journal Square - 33rd Street",
    },
    "subway": {"1": "", "N": "", "W": ""},
}
COLORS = {"ATW": "FF9900", "BLU": "4D92FB", "GRE": "65C100", "RED": "D93A30", "YEL": "FF9900"}
# (route, (stop id, time), ...): each SEPTA train's own times on 2026-12-24.
TRIPS = {
    "septa": [
        ("NOR", ("90005", "12:57"), ("90006", "13:02"), ("90228", "13:46")),  # 3218
        ("WAR", ("90006", "13:10"), ("90007", "13:15"), ("90407", "13:24"), ("90417", "13:58")),
        ("LAN", ("90005", "13:18"), ("90006", "13:23"), ("90538", "14:45")),  # 3532
        ("WTR", ("90006", "13:33"), ("90327", "14:40")),  # 6324
        ("WTR", ("90006", "14:03"), ("90327", "15:10")),
        ("NOR", ("90228", "12:20"), ("90006", "13:04"), ("90005", "13:09"), ("90406", "13:18")),
        # 3291: the timetable's trip ends in Center City; the train goes on to Marcus Hook.
        ("WTR", ("90327", "12:10"), ("90407", "12:57"), ("90006", "13:13"), ("90005", "13:18")),
        ("WIL", ("90005", "13:18"), ("90205", "14:01")),
        ("WIL", ("90006", "19:00"), ("90005", "19:05"), ("90205", "19:48")),
        ("CHW", ("90005", "13:01"), ("90810", "13:12"), ("90801", "13:35")),  # 829
        ("TRE", ("90701", "12:40"), ("90711", "13:20"), ("90005", "13:33")),
    ],
    "path": [
        ("ATW", ("place_JSQ", "23:20"), ("place_HOB", "23:35"), ("place_33S", "23:50")),
        ("YEL", ("place_JSQ", "13:00"), ("place_33S", "13:22")),
        ("RED", ("place_NWK", "12:40"), ("place_JSQ", "12:54"), ("place_WTC", "13:06")),
        ("RED", ("place_WTC", "12:40"), ("place_JSQ", "12:53"), ("place_NWK", "13:07")),
        ("BLU", ("place_HOB", "12:59"), ("place_33S", "13:13")),
        ("GRE", ("place_HOB", "13:04"), ("place_WTC", "13:15")),
    ],
    "subway": [
        ("1", ("101N", "12:20"), ("127N", "12:50"), ("142N", "13:05")),
        ("1", ("101S", "12:20"), ("127S", "12:50"), ("142S", "13:05")),
        ("1", ("142N", "12:20"), ("127N", "12:35"), ("101N", "13:05")),
        ("N", ("R16N", "12:20"), ("R01N", "12:45")),
        ("W", ("R16N", "12:25"), ("R01N", "12:50")),
    ],
}


def _write(folder: Path, name: str, header: str, rows) -> None:
    lines = [header, *(",".join(str(v) for v in row) for row in rows)]
    (folder / name).write_text("\n".join(lines) + "\n")


def _gtfs(folder: Path, id_: str) -> Path:
    folder.mkdir()
    stops = [(i, n, lat, lon, 0, p) for i, (n, lat, lon, p) in STOPS[id_].items()]
    if id_ == "subway":  # a station, and its platform each way
        stations = [(i, n, lat, lon, 1, "") for i, n, lat, lon, *_ in stops]
        stops = stations + [(f"{s[0]}{way}", *s[1:4], 0, s[0]) for s in stations for way in "NS"]
    header = "stop_id,stop_name,stop_lat,stop_lon,location_type,parent_station"
    _write(folder, "stops.txt", header, stops)
    header = "route_id,route_short_name,route_long_name,route_type,route_color"
    routes = [(r, r, long, 2, COLORS.get(r, "")) for r, long in ROUTES[id_].items()]
    _write(folder, "routes.txt", header, routes)
    days = "monday,tuesday,wednesday,thursday,friday,saturday,sunday"
    every_day = ["d", *[1] * 7, "20261201", "20270301"]
    _write(folder, "calendar.txt", f"service_id,{days},start_date,end_date", [every_day])
    trips = [(trip[0], "d", n) for n, trip in enumerate(TRIPS[id_])]
    _write(folder, "trips.txt", "route_id,service_id,trip_id", trips)
    times = [
        (n, at + ":00", at + ":00", stop, place)
        for n, (_route, *calls) in enumerate(TRIPS[id_])
        for place, (stop, at) in enumerate(calls)
    ]
    header = "trip_id,arrival_time,departure_time,stop_id,stop_sequence"
    _write(folder, "stop_times.txt", header, times)
    return folder


@pytest.fixture(scope="module")
def world(tmp_path_factory):
    """The timetable of the three systems, and their `live` entries as `feeds` reads them."""
    root = tmp_path_factory.mktemp("live")
    config = root / "systems.json"
    config.write_text(json.dumps({"systems": SYSTEMS}))
    zips = {id_: _gtfs(root / id_, id_) for id_ in STOPS}
    doc, _report = build.build(zips, date(2026, 12, 23), systems_path=config, days=20)
    live_arrivals.feeds.cache_clear()
    configs = live_arrivals.feeds(config)
    live_arrivals.feeds.cache_clear()
    return transit.parse(json.loads(json.dumps(doc))), configs


def when(clock: str, day: str = "2026-12-24") -> float:
    return datetime.fromisoformat(f"{day}T{clock}").replace(tzinfo=transit.ZONE).timestamp()


class Web:
    """Answers by the start of the address; keeps what was asked."""

    def __init__(self, answers: dict) -> None:
        self.answers = answers
        self.asked: list[str] = []
        self.headers: list[dict] = []

    def __call__(self, url, headers, timeout):
        self.asked.append(url)
        self.headers.append(headers)
        answer = next(body for start, body in self.answers.items() if url.startswith(start))
        if isinstance(answer, Exception):
            raise answer
        return answer


def card(world, web: Web, stop_id: str, now: float, clock=None, feeds=None):
    """What the card of one station shows: {(line, toward): [clock times]}."""
    schedule, configs = world
    stop = next(s for s in schedule.stops if stop_id in s.ids)
    feeds = feeds or live_arrivals.Feeds(web, clock or Clock(), lambda: configs, lambda: now)
    found = live_arrivals.arrivals(
        schedule, stop.point, now=now, feeds_client=feeds, configs=configs
    )
    return {(a.route, a.toward): [live_arrivals.clock(at) for at in a.at] for a in found}


# --- SEPTA Regional Rail ------------------------------------------------------------------------

JEFFERSON = (DATA / "septa-jefferson.json").read_bytes()
NORTH_PHILADELPHIA = (DATA / "septa-north-philadelphia.json").read_bytes()
SEPTA_NOW = when("12:54:41")


def septa_row(**changes) -> bytes:
    """Jefferson's answer with its Warminster train alone (due 1:10 pm, 3 min late), changed."""
    doc = json.loads(JEFFERSON)
    for ways in doc.values():
        for way in ways:
            for name, rows in way.items():
                way[name] = [{**r, **changes} for r in rows if r["train_id"] == "432"]
    return json.dumps(doc).encode()


WARMINSTER = ("Warminster Line", "Warminster")


def test_a_septa_train_is_its_timetable_departure_plus_its_minutes_late(world) -> None:
    web = Web({SEPTA_URL: JEFFERSON})
    assert card(world, web, "90006", SEPTA_NOW) == {
        ("Lansdale/Doylestown Line", "Doylestown"): ["1:24 pm"],  # "Media/Wawa", due 1:23, 1 min
        ("Manayunk/Norristown Line", "Norristown Elm Street"): ["1:03 pm"],  # due 1:02, 1 min
        ("Manayunk/Norristown Line", "Penn Medicine Station"): ["1:10 pm"],  # due 1:04, 6 min
        WARMINSTER: ["1:13 pm"],  # due 1:10, 3 min
        # On to Marcus Hook, but our timetable's trip, and its card's line, end at Suburban.
        ("West Trenton Line", "Suburban Station"): ["1:15 pm"],
        # Not the 1:33 pm to West Trenton, "On Time": no train has reported for it yet.
    }


def jefferson(*rows: dict) -> bytes:
    """Jefferson's answer with `rows` for its train 6324 (West Trenton, due 1:33 pm, on time, not
    reporting yet): each that train, changed."""
    doc = json.loads(JEFFERSON)
    north = next(iter(doc.values()))[0]["Northbound"]
    train = next(r for r in north if r["train_id"] == "6324")
    north.remove(train)
    north.extend({**train, **row} for row in rows)
    return json.dumps(doc).encode()


def test_a_later_septa_train_is_not_said_live_ahead_of_one_not_reporting_yet(world) -> None:
    west_trenton = ("West Trenton Line", "West Trenton")
    later = {"train_id": "6326", "depart_time": "2026-12-24 14:03:00.000", "next_station": "Paoli"}
    before = card(world, Web({SEPTA_URL: JEFFERSON}), "90006", SEPTA_NOW)
    # The 1:33 pm is known, with nothing live to say: the timetable's row, which says it, stays,
    # and so do the live times of every other way (that line's other way among them).
    assert card(world, Web({SEPTA_URL: jefferson({}, later)}), "90006", SEPTA_NOW) == before
    assert west_trenton not in before and ("West Trenton Line", "Suburban Station") in before
    # Once the 1:33 has gone, or reports, the later one is said.
    found = card(world, Web({SEPTA_URL: jefferson({}, later)}), "90006", when("13:33:30"))
    assert found[west_trenton] == ["2:03 pm"]
    reporting = {"next_station": "Penn Medical Station"}
    found = card(world, Web({SEPTA_URL: jefferson(reporting, later)}), "90006", SEPTA_NOW)
    assert found[west_trenton] == ["1:33 pm", "2:03 pm"]


def test_a_late_septa_train_is_live_without_a_next_station(world) -> None:
    late = Web({SEPTA_URL: septa_row(next_station=None)})
    assert card(world, late, "90006", SEPTA_NOW) == {WARMINSTER: ["1:13 pm"]}
    on_time = Web({SEPTA_URL: septa_row(next_station=None, status="On Time")})
    assert card(world, on_time, "90006", SEPTA_NOW) == {}


@pytest.mark.parametrize(
    ("better", "worse"),
    [  # (line, later stops, minutes off); the train is the West Trenton Line's, to stop 9
        (("Z", (9, 10), 10), ("West Trenton Line", (5,), 0)),  # it goes there itself
        (("Z", (9,), 10), ("West Trenton Line", (9, 10), 0)),  # and ends there
        (("West Trenton Line", (9,), 10), ("Serves it", (9,), 0)),  # its own line
        (("Serves it", (9,), 10), ("Z", (9,), 0)),  # a line that serves its destination
        (("Z", (9,), 1), ("Z", (9,), 2)),  # the nearest in time
    ],
)
def test_the_timetables_departure_a_septa_train_is_in_order_of_preference(better, worse) -> None:
    here = [
        (SimpleNamespace(index=i, route=route, stops=(1, *later), off=off), 0)
        for i, (route, later, off) in enumerate((worse, better))
    ]
    departures = SimpleNamespace(
        here=here,
        before=lambda _end: ({5}, {"Serves it"}),
        off_min=lambda pattern, _pos, _moments: pattern.off,
    )
    train = live_readers.Train("", "West Trenton", "", int(SEPTA_NOW), int(SEPTA_NOW), None)
    for order in (here, here[::-1]):
        departures.here = order
        found = live_readers._septa_match(departures, train, SimpleNamespace(index=9))
        assert found is not None and found[1].route == better[0] and found[2] == better[2]


def test_only_an_agencys_own_json_is_asked_for_as_json(world) -> None:
    for url, body, stop_id, now in (
        (SEPTA_URL, JEFFERSON, "90006", SEPTA_NOW),
        (PATH_URL, RIDEPATH, "place_JSQ", PATH_NOW),
    ):
        web = Web({url: body})
        assert card(world, web, stop_id, now)
        assert web.headers == [{"Accept": "application/json"}]
    assert subway(world)[1].headers == [{}] * len(SUBWAY)


def test_only_the_open_station_is_asked_for_by_the_name_the_api_takes(world) -> None:
    web = Web({SEPTA_URL: septa_row()})
    clock = Clock()
    feeds = live_arrivals.Feeds(web, clock, lambda: world[1], lambda: SEPTA_NOW)
    card(world, web, "90407", SEPTA_NOW, feeds=feeds)
    card(world, web, "90006", SEPTA_NOW, feeds=feeds)
    # Each station's answer is kept for itself.
    card(world, web, "90407", SEPTA_NOW, feeds=feeds)
    results = live_readers.SEPTA_RESULTS
    assert web.asked == [
        f"{SEPTA_URL}?station=Fern%20Rock%20TC&results={results}",
        f"{SEPTA_URL}?station=Jefferson%20Station&results={results}",
    ]
    clock.now += live_arrivals.CACHE_TTL_S + 1
    card(world, web, "90407", SEPTA_NOW, feeds=feeds)
    assert len(web.asked) == 3


def test_two_stations_of_one_name_there_each_show_their_own_trains(world) -> None:
    web = Web({SEPTA_URL: NORTH_PHILADELPHIA})
    chestnut_hill = {("Chestnut Hill West Line", "Chestnut Hill West"): ["1:16 pm"]}
    schedule, configs = world
    system_ = next(s for s in schedule.systems if s.id == "septa")
    board = live_readers.septa_board(NORTH_PHILADELPHIA, SEPTA_NOW)
    here = {i: schedule.stop_by_id(system_.index, i) for i in ("90810", "90711")}
    shown = {
        i: live_arrivals.board_arrivals(schedule, system_, [s], board, SEPTA_NOW, "septa-rail")
        for i, s in here.items()
    }
    assert [(a.route, a.toward) for a in shown["90810"]] == list(chestnut_hill)
    # The Trenton Line's 1:20 pm there is near enough in time, but this train is the other's.
    assert shown["90711"] == []
    assert card(world, web, "90810", SEPTA_NOW) == chestnut_hill


def test_a_septa_card_never_reads_the_whole_timetable(world, monkeypatch) -> None:
    # Packed, a loop over every agency's stops or patterns makes each one: Trenton's card took 14 s
    # or more, and showed no times meanwhile (the try-out of v0.54.0).
    schedule, _configs = world

    class Kept(list):
        def __iter__(self):
            raise AssertionError("read whole")

    before = card(world, Web({SEPTA_URL: JEFFERSON}), "90006", SEPTA_NOW)
    point = next(s.point for s in schedule.stops if "90006" in s.ids)
    system_ = next(s for s in schedule.systems if s.id == "septa")
    stations = [s for s in schedule.stops if s.system == system_.index]
    platforms = [s for s in stations if s.point == point]
    board = live_readers.septa_board(JEFFERSON, SEPTA_NOW)
    whole = live_readers._septa_calls(schedule, system_, platforms, board)
    monkeypatch.setattr(schedule, "stops_of", lambda _system: stations, raising=False)
    monkeypatch.setattr(schedule, "stops", Kept(schedule.stops))
    monkeypatch.setattr(schedule, "patterns", Kept(schedule.patterns))
    assert live_readers._septa_calls(schedule, system_, platforms, board) == whole
    assert before and whole


@pytest.mark.parametrize("status", ["Suspended", "Cancelled", "999 min", "", None, "3 min early"])
def test_a_septa_status_that_is_no_number_of_minutes_is_no_prediction(world, status) -> None:
    assert card(world, Web({SEPTA_URL: septa_row()}), "90006", SEPTA_NOW) == {
        WARMINSTER: ["1:13 pm"]
    }
    assert card(world, Web({SEPTA_URL: septa_row(status=status)}), "90006", SEPTA_NOW) == {}


def test_a_septa_train_to_nowhere_we_know_or_not_in_our_timetable_is_left_out(world) -> None:
    for change in (
        {"destination": "Atlantis"},
        {"depart_time": "2026-12-24 13:40:00.000"},  # the timetable has none within 12 minutes
        {"destination": "Jefferson Station"},  # it ends here
    ):
        assert card(world, Web({SEPTA_URL: septa_row(**change)}), "90006", SEPTA_NOW) == {}


def test_septas_local_times_are_right_when_the_clocks_change() -> None:
    fall = "2026-11-01 01:30:00.000"  # twice that night
    first, second = 1_793_511_000, 1_793_514_600
    assert live_readers._philadelphia(fall, first - 600) == first
    assert live_readers._philadelphia(fall, second - 600) == second


@pytest.mark.parametrize(
    "body",
    [
        b"<html>down</html>",
        b"[]",
        b"{}x",
        b'{"error": "An invalid parameter"}',
        b'{"x": [{"N": [1]}]}',
    ],
)
def test_an_answer_that_is_no_septa_station_is_the_timetable(world, body, caplog) -> None:
    web, clock = Web({SEPTA_URL: body}), Clock()
    feeds = live_arrivals.Feeds(web, clock, lambda: world[1], lambda: SEPTA_NOW)
    assert card(world, web, "90006", SEPTA_NOW, feeds=feeds) == {}
    assert card(world, web, "90006", SEPTA_NOW, feeds=feeds) == {} and len(web.asked) == 1
    assert "live arrivals: septa: " in caplog.text and "Jefferson" not in caplog.text


def test_a_failing_station_is_never_named_in_the_log(world, monkeypatch, caplog) -> None:
    """Through the real `http_get`, whose errors carry the address's host and no more."""
    import urllib.error
    import urllib.request

    failures = [
        urllib.error.HTTPError(f"{SEPTA_URL}?station=Jefferson", 400, "Jefferson", {}, None),
        urllib.error.URLError("Jefferson"),
        ValueError("Jefferson"),
    ]

    def broken(_self, request, timeout=None):
        assert "Jefferson" in request.full_url
        raise failures.pop()

    monkeypatch.setattr(urllib.request.OpenerDirector, "open", broken)
    while failures:
        caplog.clear()
        assert card(world, None, "90006", SEPTA_NOW) == {}
        assert "live arrivals: septa: " in caplog.text and "Jefferson" not in caplog.text


def test_the_readings_held_are_bounded_and_forgotten(world, monkeypatch) -> None:
    monkeypatch.setattr(live_arrivals, "KEPT", 2)
    web, clock = Web({SEPTA_URL: septa_row()}), Clock()
    feeds = live_arrivals.Feeds(web, clock, lambda: world[1], lambda: SEPTA_NOW)
    for stop_id in ("90005", "90006", "90007", "90407"):
        card(world, web, stop_id, SEPTA_NOW, feeds=feeds)
        clock.now += 1
    held = [url.split("station=")[1].split("&")[0] for url in feeds._good]
    assert held == ["Temple%20University", "Fern%20Rock%20TC"]
    assert set(feeds._tried) == set(feeds._locks) == set(feeds._good)
    clock.now += live_arrivals.STALE_S + 1
    card(world, web, "90006", SEPTA_NOW, feeds=feeds)
    assert len(feeds._good) == 1


def test_an_address_being_fetched_is_not_dropped(world, monkeypatch) -> None:
    """Its lock would go with it, and a second fetch of it begin beside the first."""
    monkeypatch.setattr(live_arrivals, "KEPT", 1)
    web, clock = Web({SEPTA_URL: septa_row()}), Clock()
    feeds = live_arrivals.Feeds(web, clock, lambda: world[1], lambda: SEPTA_NOW)
    card(world, web, "90005", SEPTA_NOW, feeds=feeds)
    (suburban,) = feeds._locks
    with feeds._locks[suburban]:
        for stop_id in ("90006", "90007"):
            clock.now += live_arrivals.STALE_S + 1
            card(world, web, stop_id, SEPTA_NOW, feeds=feeds)
        assert suburban in feeds._locks and suburban in feeds._good and len(feeds._good) == 2
    clock.now += 1
    card(world, web, "90407", SEPTA_NOW, feeds=feeds)
    assert suburban not in feeds._good and len(feeds._good) == 1


# --- PATH ---------------------------------------------------------------------------------------

RIDEPATH = (DATA / "path.json").read_bytes()
PATH_NOW = when("12:54:01")


def path_with(change) -> bytes:
    """PATH's answer, `change(station code, message)` made to each message."""
    doc = json.loads(RIDEPATH)
    for station in doc["results"]:
        for way in station["destinations"]:
            for message in way["messages"]:
                change(station["consideredStation"], message)
    return json.dumps(doc).encode()


def test_paths_trains_are_counted_from_their_own_time_by_line_and_way(world) -> None:
    web = Web({PATH_URL: RIDEPATH})
    assert card(world, web, "place_JSQ", PATH_NOW) == {
        ("Newark - World Trade Center", "Newark"): ["12:53 pm", "1:11 pm"],
        ("Newark - World Trade Center", "World Trade Center"): ["12:53 pm", "1:12 pm"],
        # 393 seconds after 12:53:26, not after the reading. The line of the same color by way of
        # Hoboken runs only at night in the timetable.
        ("Journal Square - 33rd Street", "33rd Street"): ["12:59 pm", "1:11 pm"],
    }
    assert set(card(world, web, "place_HOB", PATH_NOW)) == {
        ("Hoboken - 33rd Street", "33rd Street"),
        ("Hoboken - World Trade Center", "World Trade Center"),
    }


def test_a_path_train_signed_by_way_of_hoboken_is_that_line(world) -> None:
    def signed(_station, message):
        if message["target"] == "33S":
            message["headSign"] = "33rd Street via Hoboken"

    found = card(world, Web({PATH_URL: path_with(signed)}), "place_JSQ", PATH_NOW)
    assert ("Journal Square - 33rd Street via Hoboken", "33rd Street") in found
    assert ("Journal Square - 33rd Street", "33rd Street") not in found


def test_by_night_the_path_line_of_that_color_is_the_one_the_timetable_runs(world) -> None:
    def tonight(_station, message):
        message["lastUpdated"] = "2026-12-24T23:18:30-05:00"

    web = Web({PATH_URL: path_with(tonight)})
    found = card(world, web, "place_JSQ", when("23:19:00"))
    assert ("Journal Square - 33rd Street via Hoboken", "33rd Street") in found
    assert ("Journal Square - 33rd Street", "33rd Street") not in found


def test_a_stale_path_message_is_left_out_and_the_fresh_ones_stay(world) -> None:
    def aged(_station, message):
        if message["target"] == "NWK":
            message["lastUpdated"] = "2026-12-24T12:50:00.5-05:00"  # 4 minutes ago
            message["secondsToArrival"] = "600"

    ways = {
        toward
        for _l, toward in card(world, Web({PATH_URL: path_with(aged)}), "place_JSQ", PATH_NOW)
    }
    assert ways == {"World Trade Center", "33rd Street"}
    # And all of them once the file stops being made, however lately it was read.
    late = PATH_NOW + live_arrivals.STALE_S + 60
    assert card(world, Web({PATH_URL: RIDEPATH}), "place_JSQ", late) == {}


@pytest.mark.parametrize(
    "body", [b"", b"[]", b'{"results": 3}', path_with(lambda _s, m: m.clear())]
)
def test_an_answer_that_is_not_paths_is_the_timetable(world, body, caplog) -> None:
    assert card(world, Web({PATH_URL: body}), "place_JSQ", PATH_NOW) == {}
    assert "live arrivals: path: " in caplog.text


# --- Several addresses, and trips with no train ---------------------------------------------------

ONE = (DATA / "nyct-1.pb").read_bytes()  # two trips with a train, one north with none
N = (DATA / "nyct-n.pb").read_bytes()  # an N with a train, a W with none
SUBWAY_NOW = 1_798_135_269.0
OTHER = gtfs_rt.encode(gtfs_rt.Feed(int(SUBWAY_NOW), ()))
SOUTH = {("1", "South Ferry"): ["1:04 pm"]}
NORTHBOUND = ("1", "Van Cortlandt Park-242 St")
NORTH = {NORTHBOUND: ["1:13 pm"]}
ASTORIA = {("N", "Astoria-Ditmars Blvd"): ["1:12 pm"]}


def subway(world, one=ONE, n=N, now=SUBWAY_NOW):
    web = Web(dict(zip(SUBWAY, (one, n, OTHER), strict=True)))
    return card(world, web, "127", now), web


def test_nycts_extension_says_which_trips_have_a_train() -> None:
    assert [
        (t.route_id, t.assigned) for t in gtfs_rt.parse(ONE).trips + gtfs_rt.parse(N).trips
    ] == [
        ("1", True),  # southbound: the extension's field 3 (the direction) is 3
        ("1", True),  # northbound: it is left out
        ("1", False),
        ("N", True),
        ("W", False),
    ]
    # Another agency's feed has no such extension: every trip is as it was.
    plain = gtfs_rt.encode(gtfs_rt.Feed(1, (gtfs_rt.TripUpdate("t", "r", None, False, ()),)))
    assert [t.assigned for t in gtfs_rt.parse(plain).trips] == [True]


def test_a_systems_addresses_are_read_together_and_joined(world) -> None:
    found, web = subway(world)
    # The 1 and the N are of two feeds; the 1 and the W with no train yet are the timetable's.
    assert found == {**SOUTH, **NORTH, **ASTORIA}
    assert sorted(web.asked) == sorted(SUBWAY)


def with_trains(body: bytes, *assigned: bool | None, made: float = SUBWAY_NOW) -> bytes:
    """A feed with each trip's `assigned` as given, and without those given None."""
    feed = gtfs_rt.parse(body)
    trips = zip(feed.trips, assigned, strict=True)
    kept = tuple(replace(trip, assigned=a) for trip, a in trips if a is not None)
    return gtfs_rt.encode(gtfs_rt.Feed(int(made), kept))


def test_a_subway_train_is_not_said_live_ahead_of_an_earlier_one_with_no_train_yet(world) -> None:
    # Northbound the 1:13 pm has no train, and the 1:31 has one. A subway line's timetable row can
    # be one for the whole line ("every 8 min"), so the southbound's live time goes too.
    assert subway(world, one=with_trains(ONE, True, False, True))[0] == ASTORIA
    # The earlier one in another of the system's addresses is no different.
    south_and_later = with_trains(ONE, True, None, True)
    assert subway(world, one=south_and_later)[0][NORTHBOUND] == ["1:31 pm"]
    first = with_trains(ONE, None, False, None)
    assert subway(world, one=south_and_later, n=first)[0] == {}
    # One already past hides nothing.
    past = when("13:14:30")
    later = with_trains(ONE, True, False, True, made=past)
    found = subway(world, one=later, n=OTHER, now=past)[0]
    assert found == {NORTHBOUND: ["1:31 pm"]}


def test_live_times_stop_at_one_with_no_train_yet(world) -> None:
    feed = gtfs_rt.parse(ONE)
    last = replace(feed.trips[2], assigned=True)
    later = tuple(
        replace(s, **{k: t + 600 for k in ("arrival", "departure") if (t := getattr(s, k))})
        for s in last.stops
    )
    body = gtfs_rt.encode(
        gtfs_rt.Feed(feed.timestamp, (*feed.trips, replace(last, trip_id="x", stops=later)))
    )
    # 1:13 live, 1:31 with no train, 1:41 live: not "1:13, 1:41" as if nothing came between.
    assert subway(world, one=body)[0] == {**SOUTH, **NORTH, **ASTORIA}


def test_only_the_shared_one_of_a_systems_addresses_is_read_as_shared(world) -> None:
    """In an address of its own a trip of no route we know is named by its stops; in one shared with
    another system it is that system's."""
    schedule, configs = world
    other = live_arrivals.FeedConfig("other", SUBWAY[1], "")
    feed = gtfs_rt.parse(ONE)
    body = gtfs_rt.encode(
        gtfs_rt.Feed(feed.timestamp, (replace(feed.trips[0], route_id="another"),))
    )
    both = schedule, {**configs, "other": other}
    assert subway(both, one=body, n=OTHER)[0] == SOUTH
    assert subway(both, one=OTHER, n=body)[0] == {}


@pytest.mark.parametrize("bad", [live_arrivals.Unavailable("x: HTTP 500"), b"<html>", ValueError()])
def test_one_failed_address_leaves_the_others(world, bad) -> None:
    assert subway(world, one=bad)[0] == ASTORIA
    assert subway(world, n=bad)[0] == {**SOUTH, **NORTH}


def test_one_stale_address_is_not_shown_as_fresh_beside_the_others(world) -> None:
    made = int(SUBWAY_NOW) - live_arrivals.STALE_S - 5
    feed = gtfs_rt.parse(ONE)
    old = gtfs_rt.encode(gtfs_rt.Feed(made, feed.trips[:2]))
    assert subway(world, one=old)[0] == ASTORIA
    fresh = gtfs_rt.encode(gtfs_rt.Feed(made + 60, feed.trips[:2]))
    assert subway(world, one=fresh)[0] == {**SOUTH, **NORTH, **ASTORIA}


def test_the_same_line_in_two_addresses_is_one_line_soonest_first(world) -> None:
    def stops(at):
        first, last = int(SUBWAY_NOW) + at, int(SUBWAY_NOW) + at + 900
        return tuple(
            gtfs_rt.StopTime(stop, None, None, t) for stop, t in (("127S", first), ("142S", last))
        )

    def feed(*ats):
        trips = (gtfs_rt.TripUpdate(str(at), "1", None, False, stops(at)) for at in ats)
        return gtfs_rt.encode(gtfs_rt.Feed(int(SUBWAY_NOW), tuple(trips)))

    found, _web = subway(world, one=feed(300, 900), n=feed(120, 600, 900))
    assert found == {("1", "South Ferry"): ["1:03 pm", "1:06 pm", "1:11 pm"]}


def test_each_address_is_cached_and_paused_on_its_own(world) -> None:
    web, clock = Web(dict(zip(SUBWAY, (OSError(), N, OTHER), strict=True))), Clock()
    feeds = live_arrivals.Feeds(web, clock, lambda: world[1], lambda: SUBWAY_NOW)
    for _ in range(2):
        assert card(world, web, "127", SUBWAY_NOW, feeds=feeds) == ASTORIA
    assert sorted(web.asked) == sorted(SUBWAY)
    web.answers[SUBWAY[0]] = ONE
    clock.now += live_arrivals.CACHE_TTL_S + 1
    assert set(card(world, web, "127", SUBWAY_NOW, feeds=feeds)) == {*SOUTH, *NORTH, *ASTORIA}


def test_every_address_of_a_system_is_an_allowed_host_and_no_other() -> None:
    config = live_arrivals.FeedConfig("x", "https://a.example/1", "", urls=("https://b.example/2",))
    assert live_arrivals.allowed_hosts({"x": config}) == {"a.example:443", "b.example:443"}


# --- systems.json ---------------------------------------------------------------------------------


def test_every_configured_kind_has_a_reader_and_every_address_is_documented() -> None:
    sources = (Path(__file__).resolve().parents[1] / "docs" / "SOURCES.md").read_text()
    for config in live_arrivals.feeds().values():
        assert config.kind in {live_arrivals.GTFS_RT, *live_readers.READERS}, config.system
        for url in config.addresses:
            assert url.startswith("https://") and url in sources, config.system
