"""A broken feed never reads as all clear.

Every outside reader gets the same bad answers, and must say it does not know (or keep its last
good copy), end no closure and keep nothing bad as good. A feed that is truly empty must still
read as clear, so always saying "unknown" does not pass.

The network is replaced below every reader's own fetch (`OpenerDirector.open`), with replies built
by `http.client`: this hides DNS, TLS and redirects. Claude, the placing of closures on the map,
the bus calls' budget and the clock are stand-ins too.
"""

from __future__ import annotations

import ast
import http.client
import io
import json
import re
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from functools import partial
from pathlib import Path
from types import SimpleNamespace

import pytest
from django.utils import timezone
from test_closure_agent import LINE as ON_MAP
from test_closure_agent import MPD_MARKET, MPD_SEARCH, TREE, Claude, ran
from test_dc_closures_feed import ADVISORY, Placer
from test_live_arrivals import stop, trip
from test_park_alerts import AA_PAGE, CHOH_PAGE, NOVA_ALERT, NOVA_HOME
from test_planned_work import protrack

from core import (
    closure_agent,
    closure_sources,
    dc311,
    gbfs,
    gtfs_rt,
    live_arrivals,
    plowed_streets,
    ride_weather,
    tides,
    weather,
    wmata_bus,
    wmata_live,
    wmata_trains,
    workzones,
)
from core.models import BikeshareFeedCache, ReviewedClosure

SRC = Path(__file__).resolve().parents[1] / "src"
DATA = Path(__file__).resolve().parent / "data"
AT = datetime(2026, 10, 15, 19, 0, tzinfo=UTC).timestamp()
NEWS, CLEAR, OLD, UNKNOWN = "news", "clear", "old", "unknown"
# A reader whose callers cannot tell "none" from "not known", and claim nothing on it.
SILENT = "silent"

PARTIAL = "a page cut off on the way is read as the whole page, so what it lost is over"
NO_LIST = "an answer without its list is read as an empty list"
NO_ITEMS = "an error page, or one cut off, is read as nothing closed"
# reader -> (the faults it does not stand yet, what is wrong). Each must fail: a row whose fault
# is fixed fails the test until it is taken out.
KNOWN: dict[str, tuple[str, str]] = {
    "C&O Canal page": ("html blank cut error", NO_ITEMS),
    "NOVA Parks page": ("html blank cut error", NO_ITEMS),
    "Anne Arundel page": ("html blank cut error", NO_ITEMS),
    "a page read by Claude": ("blank", "a blank page is read as no closures"),
    "MPD advisories page": ("cut", PARTIAL),
    "alertdc": ("cut", PARTIAL),
    "mpd": ("html blank cut error", "a newsroom page with no releases is read as no advisories"),
    "md": ("renamed list", f"{NO_LIST}, or stops the refresh of every feed"),
    "dc": ("list", "an answer that is a list stops the refresh of every source"),
    "nps": ("list", "an answer that is a list stops the refresh of every source"),
    "protrack": ("renamed", NO_LIST),
    "dcwater": ("renamed", NO_LIST),
    "wssc": ("renamed", NO_LIST),
    "weather alerts": ("error renamed list", NO_LIST),
    "tides": ("error renamed list", "an answer without its list is kept 6 hours"),
    "plowed streets": ("renamed", "an answer without its list drops the last good one"),
    "Metro alerts": ("error renamed list", NO_LIST),
    "Metro elevators": ("error renamed list", NO_LIST),
    "Metro trains due": ("error renamed list", NO_LIST),
    "Metro train positions": ("error renamed list", NO_LIST),
    "Metrobus stops": (
        "error renamed list",
        "an answer without its list is kept a day",
    ),
    "Metrobus due": ("error renamed list", NO_LIST),
    "Metrobus positions": ("error renamed list", NO_LIST),
    "bikeshare bikes": ("error renamed list", NO_LIST),
    "bikeshare alerts": ("error renamed list", NO_LIST),
    "DC 311 services": ("error renamed", "an answer that is no list is kept a day"),
}

# Modules that ask outside but give no reading that could be good news by mistake.
NOT_FEEDS = {
    "core/auth_views.py": "sign-in",
    "core/oidc_login.py": "sign-in",
    "core/garmin.py": "sends a route to the rider's own account",
    "core/wahoo.py": "sends a route to the rider's own account",
    "core/feedback.py": "sends the rider's words",
    "core/closure_feed.py": "posts closures, reads none",
    "core/share_links.py": "opens a link the rider pasted, and says when it cannot",
    "core/street_photo.py": "a picture of a street",
    "core/open_data_export.py": "a maintainer's export",
    "core/micromobility.py": "reads through core.gbfs",
    "core/geocode.py": "our own server, not an outside feed",
    "core/routing.py": "our own server, not an outside feed",
    "core/management/commands/check_operations.py": "our own server, not an outside feed",
}


class Clock:
    now = AT

    def __call__(self) -> float:
        return self.now

    def utc(self) -> datetime:
        return datetime.fromtimestamp(self.now, UTC)


@dataclass(frozen=True)
class Reader:
    make: Callable[[Clock], Callable[[], str]]  # a fresh reader; calling it reads and answers
    hit: str  # the part of the address that names the feed being broken
    good: object  # its answer with news in it: JSON, text or bytes
    empty: object  # its answer on a quiet day; None where it is never empty
    rest: dict = field(default_factory=dict)  # the other addresses it needs, always working
    later: float = 60  # seconds until a good answer is read again (and old, where that is said)
    fresh: str = UNKNOWN  # said when the first read fails
    kept: str = UNKNOWN  # said when a read fails after a good one
    clear: str = CLEAR  # said on a quiet day
    not_tried: tuple = ()


def said(found, stale=False) -> str:
    return OLD if stale else NEWS if found else CLEAR


# --- One adapter a module: read again now, and say what a rider would be told ------------------


def sky(module, part: str, news: Callable, clock):
    reader = module(clock=clock, later=lambda *_: None)
    where = [(-77.02, 38.9, 0.0)] if module is weather.Weather else [(-77.02, 38.9)]

    def say():
        found = reader.check(where)
        return UNKNOWN if part in found["unchecked"] else said(news(found))

    return say


def tide(clock):
    reader = tides.Tides(clock=clock)
    return lambda: NEWS if reader.near([(-77.023, 38.874)]) else SILENT


def plows(clock):
    reader = plowed_streets.Feed(clock=clock)
    return lambda: NEWS if reader.current(wait=True) else SILENT


def metro(part: str, clock):
    # The train positions' reader, with the settings the app gives it, or Metro's own.
    keys = ("urls", "daily", "builder", "ttl", "grace") if part == "positions" else ()
    live = wmata_live.Live(wall=clock, **{k: getattr(wmata_trains.client, f"_{k}") for k in keys})

    def say():
        found = live.snapshot()
        if found is None:
            return UNKNOWN
        return said(getattr(found, "trains" if part == "positions" else part), found.stale)

    return say


def bus(what: str, asked, clock):
    budget = wmata_live.LocalBudget(per_min=1000, per_s=1000)
    buses = wmata_bus.Buses(budget=budget, wall=clock)

    def say():
        found = getattr(buses, what)(*asked)
        if what == "stop":
            return NEWS if found else SILENT
        return UNKNOWN if found is None else said(found.value)

    return say


def bikes(part: str, clock):
    cache = gbfs.Gbfs(clock=clock, wall=clock)

    def say():
        try:
            found = cache.snapshot()
        except gbfs.Unavailable:
            return UNKNOWN
        value = getattr(found, part)
        return UNKNOWN if value is None else said(value, found.stale)

    return say


def arrivals(clock):
    config = live_arrivals.FeedConfig("bus", "https://feeds.example/trips", "")
    feeds = live_arrivals.Feeds(clock=clock, wall=clock, configs=lambda: {"bus": config})

    def say():
        found = feeds.reading(config)
        return UNKNOWN if found is None else said(found.at_stop, found.stale(clock()))

    return say


def closures(source: str, clock):
    def say():
        always = {"sleep": lambda _s: None, "now": clock.utc}
        try:
            if source in workzones.FEEDS:
                workzones.refresh(**always)
            else:
                closure_sources.refresh(**always, placer=Placer(), force=True, only=(source,))
        except workzones.FeedError:
            pass  # the run fails so that the operator looks; riders are told by the snapshot
        found = workzones.snapshot(clock.utc())
        status = found.status.get(source, workzones.UNAVAILABLE)
        if status == workzones.UNAVAILABLE:
            return UNKNOWN
        mine = [x for x in (*found.zones, *found.notices) if x.source == source]
        return said(mine, status == workzones.STALE)

    return say


class Reads(Claude):
    """Claude finds the one closure wherever the page's words still hold it."""

    def create(self, **request):
        self.closures = [TREE] if self.words in request["messages"][0]["content"] else []
        return super().create(**request)


def agent(key: str, words: str, clock):
    closure_agent.SOURCES = (closure_agent.BY_KEY[key],)  # put back by the `world` fixture
    claude = Reads([])
    claude.words = words

    def say():
        ran(client=claude, get_json=lambda url: None, now=clock.utc())
        if ReviewedClosure.objects.filter(ended_at__isnull=True).exists():
            return NEWS
        pages = BikeshareFeedCache.objects.get(key=closure_agent.KEY).payload["pages"]
        read = (pages.get(key) or {}).get("good_at") == clock.utc().isoformat()
        return CLEAR if read else UNKNOWN

    return say


def report_311(clock):
    def say():
        try:
            dc311.send("pothole", 38.91, -77.02, "Pothole")
        except dc311.NotSent as why:
            return CLEAR if why.code == "no_service" else UNKNOWN
        return NEWS

    return say


# --- The answers ------------------------------------------------------------------------------


def saved(name: str):
    text = (DATA / name).read_text()
    return text if name.endswith("html") else json.loads(text)


def features(props: dict, kind: str = "", line: list | None = None) -> dict:
    shape = {"type": kind, "coordinates": line}
    return {"features": [{"properties": props, "attributes": props, "geometry": shape}]}


def series(kind: str, step: int, inches: float) -> dict:
    times = [AT + step * n for n in range(-24, 200)]
    return {kind: {"time": times, "precipitation": [inches] * len(times)}}


def heat(values: list) -> dict:
    return {"properties": {"wetBulbGlobeTemperature": {"values": values}}}


def trips(*found) -> bytes:
    return gtfs_rt.encode(gtfs_rt.Feed(None, found))


rain, hours = partial(series, "minutely_15", 900), partial(series, "hourly", 3600)
NONE = {"type": "FeatureCollection", "features": []}
NWS, METEO = "api.weather.gov/", "open-meteo"
TORNADO = {"id": "a", "status": "Actual", "messageType": "Alert", "event": "Tornado Warning"}
WARNING = features({**TORNADO, "severity": "Extreme"})
GRID = {"properties": {"forecastGridData": f"https://{NWS}gridpoints/LWX/1,1"}}
HOT = [{"validTime": "2026-10-15T00:00:00+00:00/P2D", "value": 30}]
TIDES = {"predictions": [{"t": "2026-10-15 20:05", "v": "2.39", "type": "H"}]}
STATIONS = {"stations": [{"id": "8594900", "name": "DC", "lat": 38.8733, "lng": -77.02}]}
STORM = {"STORM_TYPE": "SNOW STORM", "EVENT_START": (AT - 36_000) * 1000, "STATUS": "O"}
PLOWED = {"attributes": {"ROUTEID": "HP-1"}, "geometry": {"paths": [[[-77, 38.9], [-77, 38.91]]]}}
PLOWS = {
    "FeatureServer/7/": features({"ROUTENAME": "HP-1", "COMPLETIONPERCENTAGE": 100}),
    "Hvplowrtes": {"features": [PLOWED]},
    **dict.fromkeys(("NHSplowrtes", "Ltplowrtes", "SnowData"), NONE),
}
WMATA = {
    "jStations": saved("wmata/stations.json"),
    "GetPrediction": saved("wmata/predictions.json"),
    "json/Incidents": saved("wmata/incidents.json"),
    "ElevatorIncidents": saved("wmata/elevators.json"),
    "StandardRoutes": saved("wmata/standard-routes.json"),
    "TrainPositions?": saved("wmata/train-positions.json"),
}
BIKES = {f"/{f.name}": saved(f"gbfs/{f.name}") for f in (DATA / "gbfs").glob("*.json")}
SOON = trip("t", stop("s", int(AT) + 600))
SERVICES = [{"service_code": "S0276", "service_name": "Pothole"}]
SQUARE = [[-77.0, 38.9], [-77.0, 38.901], [-76.999, 38.901], [-77.0, 38.9]]
DIG = {"OBJECTID": 1, "ActivityStart": AT * 1000, "ActivityFinish": (AT + 4e6) * 1000}
PIPE = {"OBJECTID": 1, "PROJECT_STATUS": "Construction Started"}
PIPE["EST_CONSTR_END_DATE"] = DIG["ActivityFinish"]
NEWSROOM = saved("closures/mpd-newsroom.html")
QUIET_LIST = "<html><body><table><tr><th>Alert</th></tr></table></body></html>"
no_advisory = partial(re.sub, "(?i)traffic advisory", "Community Meeting")
NO_ALERTS = {"total": "0", "data": []}
A_DAY, KEEP = 24 * 3600, weather.KEEP_S
now, ride = weather.Weather, ride_weather.Hours

READERS: dict[str, Reader] = {
    "weather alerts": Reader(
        partial(sky, now, "alerts", lambda f: f["alerts"]),
        *(f"{NWS}alerts", WARNING, NONE, {METEO: rain(0)}, KEEP),
    ),
    "rain on the way": Reader(
        partial(sky, now, "rain", lambda f: f["rain"]), METEO, rain(0.1), rain(0), {NWS: NONE}, KEEP
    ),
    "ride forecast": Reader(
        partial(sky, ride, "forecast", lambda f: any(f["cells"][0]["rain_in"])),
        *(METEO, hours(0.1), hours(0), {NWS: GRID}, KEEP),
    ),
    "heat stress": Reader(
        partial(sky, ride, "wbgt", lambda f: any(f["cells"][0]["wbgt_f"])),
        *("gridpoints", heat(HOT), heat([]), {METEO: hours(0), f"{NWS}points": GRID}, KEEP),
    ),
    "tides": Reader(
        tide, "datagetter", TIDES, None, {"stations.json": STATIONS}, A_DAY, SILENT, SILENT
    ),
    # The last good answer is kept for an hour (KEEP_GOOD_S).
    "plowed streets": Reader(
        plows, "FeatureServer/3/", features(STORM), NONE, PLOWS, 600, SILENT, NEWS, SILENT
    ),
    "other agencies' arrivals": Reader(
        arrivals, "feeds.example", trips(SOON), trips(), later=live_arrivals.STALE_S + 60, kept=OLD
    ),
    "DC 311 services": Reader(
        report_311, "services.json", SERVICES, [], {"requests.json": [{"token": "1"}]}, A_DAY
    ),
}
for name, part, hit, items, later, kept in (
    ("Metro alerts", "incidents", "json/Incidents", "Incidents", 60, OLD),
    ("Metro elevators", "outages", "ElevatorIncidents", "ElevatorIncidents", 60, OLD),
    ("Metro trains due", "trains", "GetPrediction", "Trains", 60, OLD),
    ("Metro stations", "stations", "jStations", None, A_DAY, UNKNOWN),
    ("Metro train positions", "positions", "TrainPositions?", "TrainPositions", 60, UNKNOWN),
):
    quiet = items and {items: []}
    READERS[name] = Reader(partial(metro, part), hit, WMATA[hit], quiet, WMATA, later, kept=kept)
for name, what, asked, hit, items in (
    ("Metrobus due", "predictions", ["1001195"], "jPredictions", "Predictions"),
    ("Metrobus positions", "positions", ["B10"], "jBusPositions", "BusPositions"),
):
    good = saved(f"wmata/bus-{what}.json")
    READERS[name] = Reader(partial(bus, what, asked), hit, good, {items: []})
READERS["Metrobus stops"] = Reader(
    partial(bus, "stop", [(-76.9895, 38.8897), "B10"]),
    "jStops",
    saved("wmata/bus-stops.json"),
    {"Stops": []},
    later=A_DAY,
    **dict.fromkeys(("fresh", "kept", "clear"), SILENT),
)
DOCKS = {"data": {"alerts": [{"summary": "Docks closed downtown"}]}}
for name, part, hit, good, empty, kept in (
    ("bikeshare docks", "stations", "/station_information.json", None, None, OLD),
    # No quiet day: with no dock listed, what each holds is not known.
    ("bikeshare bikes", "status", "/station_status.json", None, None, UNKNOWN),
    ("bikeshare alerts", "alerts", "/system_alerts.json", DOCKS, {"data": {"alerts": []}}, UNKNOWN),
):
    good, made = good or BIKES[hit], partial(bikes, part)
    READERS[name] = Reader(made, hit, good, empty, BIKES, 90, kept=kept)
for name, hit, good, empty, rest in (
    # Virginia's and Delaware's work zones are read by the same code at another address.
    ("md", "ritis.org", saved("workzones/wzdx-v4-sample.geojson"), NONE, {}),
    ("dc", "TOPS", saved("closures/tops-permits.geojson"), NONE, {}),
    ("mpd", "/newsroom", NEWSROOM, no_advisory(NEWSROOM), {"/release": ADVISORY}),
    ("alertdc", "hsema", saved("closures/alertdc-list.html"), QUIET_LIST, {}),
    ("nps", "developer.nps.gov", saved("closures/nps-alerts.json"), NO_ALERTS, {}),
    ("sha", "Active", saved("closures/sha-road-closures.geojson"), NONE, {"Planned": NONE}),
    ("moco", "montgomery", saved("closures/moco-road-closures.geojson"), NONE, {}),
    ("protrack", "ProTrack", {"features": [protrack()]}, NONE, {}),
    ("dcwater", "dcwater.com", features(DIG, "Polygon", [SQUARE]), NONE, {}),
    ("wssc", "wsscwater.com", features(PIPE, "LineString", SQUARE[:2]), NONE, {}),
):
    later = 60 + closure_sources.STALE_AFTER_S.get(name, workzones.STALE_AFTER_S)
    READERS[name] = Reader(partial(closures, name), hit, good, empty, rest, later, kept=OLD)
UNITS = saved("closures/nps-units-alerts.json")
ROAD = ("<p>Oak Road is closed</p>", "<p>No roads are closed</p>")
ALL_OPEN = "<h4>Little Falls (MP 4.7)</h4><ul><li><span>Open</span>, towpath</li></ul>"
NO_LINKS = '<nav><a href="/parks">Parks</a></nav>'
AA_NONE = '<div class="alerts-list-paragraph"></div>'
for name, key, words, hit, good, empty, rest in (
    ("C&O Canal page", "choh", "Dam No. 5", "/choh", CHOH_PAGE, ALL_OPEN, {}),
    ("NOVA Parks page", "nova", "Falls", "nova", NOVA_HOME, NO_LINKS, {"/alert/": NOVA_ALERT}),
    ("Anne Arundel page", "aacounty", "Jumpers Hole", "aacounty", AA_PAGE, AA_NONE, {}),
    ("NPS alerts", "rocr", "Beach Drive", "developer", UNITS, NO_ALERTS, {"/rocr": "<p>Park</p>"}),
    ("MPD advisories page", "mpd", "Holiday Market", "/newsroom", MPD_SEARCH)
    + (no_advisory(MPD_SEARCH), {"/release/": MPD_MARKET}),
    # One of the many pages whose whole text goes to Claude. Whether an error page says "nothing
    # is closed" is then Claude's to tell, so only what the code itself can see is tried.
    ("a page read by Claude", "fcpa", "Oak Road", "", *ROAD, {}),
):
    skip = ("html", "error", "cut") if not hit else ()
    # An hour on, a closure already entered stays: nothing said it is over.
    made = partial(agent, key, words)
    READERS[name] = Reader(made, hit, good, empty, rest, 3600, kept=NEWS, not_tried=skip)


# --- The bad answers --------------------------------------------------------------------------


def sent(good, share: float = 1.0) -> http.client.HTTPResponse:
    """The reply as `http.client` gives it: its true length named, a `share` of it received."""
    body = good if isinstance(good, bytes) else good.encode() if isinstance(good, str) else None
    body = json.dumps(good).encode() if body is None else body
    wire = b"HTTP/1.1 200 OK\r\nContent-Length: %d\r\n\r\n" % len(body)
    wire += body[: int(len(body) * share)]
    response = http.client.HTTPResponse(SimpleNamespace(makefile=lambda _mode: io.BytesIO(wire)))
    response.begin()
    return response


def renamed(good):
    """The same JSON with its lists and objects under new names, as in a feed's new version."""
    if isinstance(good, list):
        return {"data": good}
    return {k + "_v2" if isinstance(v, list | dict) else k: v for k, v in good.items()}


ERROR = {"error": {"code": 500, "message": "Unable to complete the operation"}}
FAULTS: dict[str, Callable] = {
    "timeout": lambda good: TimeoutError("timed out"),
    "500": lambda good: urllib.error.HTTPError("", 500, "Server Error", {}, None),
    "html": lambda good: sent("<!DOCTYPE html><html><body><h1>We'll be right back</h1></body>"),
    "blank": lambda good: sent(b""),
    "cut": lambda good: sent(good, 0.6),
    "error": lambda good: sent(ERROR),
    "renamed": lambda good: sent(renamed(good)),
    "list": lambda good: sent([]),
}


@pytest.fixture
def world(monkeypatch, settings, db):
    """The clock, and the network: `replies` gives each part of an address its reply."""
    clock, replies = Clock(), {}

    def opened(self, request, data=None, timeout=None):
        found = next(reply for part, reply in replies.items() if part in request.full_url)()
        if isinstance(found, Exception):
            raise found
        return found

    monkeypatch.setattr(urllib.request.OpenerDirector, "open", opened)
    monkeypatch.setattr(timezone, "now", clock.utc)
    monkeypatch.setattr(dc311, "time", SimpleNamespace(monotonic=clock))
    monkeypatch.setattr(closure_agent, "SOURCES", ())
    monkeypatch.setattr(closure_agent, "place", lambda *_: [ON_MAP])
    monkeypatch.setattr(workzones, "road_line", lambda *_: None)
    monkeypatch.delenv(workzones.TOKEN_ENV, raising=False)
    monkeypatch.delenv(closure_sources.NPS_KEY_ENV, raising=False)
    settings.WMATA_API_KEY = settings.DC311_API_KEY = "not-a-real-key"
    workzones.forget()
    dc311.forget_services()
    yield clock, replies
    workzones.forget()
    dc311.forget_services()


def start(name: str, world, monkeypatch):
    reader, (clock, replies) = READERS[name], world
    if name in ("nps", "NPS alerts"):
        monkeypatch.setenv(closure_sources.NPS_KEY_ENV, "not-a-real-key")

    def reply(body, fault=sent) -> None:
        replies.clear()
        others = {part: good for part, good in reader.rest.items() if part != reader.hit}
        replies.update({part: partial(sent, good) for part, good in others.items()})
        replies[reader.hit] = partial(fault, body)

    return reader, reader.make(clock), clock, reply


def cases():
    for name, reader in READERS.items():
        broken, why = KNOWN.get(name, ("", ""))
        for fault in FAULTS:
            other = {"renamed": str | bytes, "list": str | bytes | list}.get(fault, ())
            if fault in reader.not_tried or isinstance(reader.good, other):
                continue  # a shape only an answer of the other kind can have
            marks = pytest.mark.xfail(reason=why, strict=True) if fault in broken.split() else ()
            yield pytest.param(name, fault, marks=marks, id=f"{name}-{fault}")


@pytest.mark.parametrize(("name", "fault"), list(cases()))
def test_a_broken_feed_is_not_all_clear(name, fault, world, monkeypatch) -> None:
    reader, say, clock, reply = start(name, world, monkeypatch)
    reply(reader.good, FAULTS[fault])
    first = say()
    assert first == reader.fresh, f"{name}: a first read that is {fault!r} says {first!r}"
    clock.now += 700  # past every pause after a failure
    reply(reader.good)
    then = say()
    assert then == NEWS, f"{name}: working again after {fault!r}, it still says {then!r}"
    clock.now += reader.later
    reply(reader.good, FAULTS[fault])
    last = say()
    assert last == reader.kept, f"{name}: {fault!r} after a good read says {last!r}"


@pytest.mark.parametrize("name", [n for n, r in READERS.items() if r.empty is not None])
def test_a_feed_with_nothing_in_it_is_clear(name, world, monkeypatch) -> None:
    reader, say, clock, reply = start(name, world, monkeypatch)
    for body, expected in ((reader.empty, reader.clear), (reader.good, NEWS)) * 2:
        reply(body)
        found = say()
        assert found == expected, f"{name}: says {found!r}, not {expected!r}"
        clock.now += 700 + reader.later


def test_every_module_that_asks_outside_is_tried_or_excused() -> None:
    """A new reader fails here until it has a row in `READERS` (or a reason in `NOT_FEEDS`)."""
    clients = {"urllib.request", "http.client", "requests", "httpx", "aiohttp", "urllib3"}
    asks = set()
    for path in [*(SRC / "core").rglob("*.py"), *(SRC / "routemaker").rglob("*.py")]:
        for node in ast.walk(ast.parse(path.read_text())):
            names = {a.name for a in node.names} if isinstance(node, ast.Import) else set()
            # A module that borrows another's fetch or cache asks outside too.
            borrows = isinstance(node, ast.Attribute) and node.attr in ("http_get", "Live", "Gbfs")
            if names & clients or getattr(node, "module", None) in clients or borrows:
                asks.add(str(path.relative_to(SRC)))
    tried = (closure_agent, closure_sources, dc311, gbfs, live_arrivals, plowed_streets)
    tried += (ride_weather, tides, weather, wmata_bus, wmata_live, wmata_trains, workzones)
    covered = {str(Path(m.__file__).relative_to(SRC)) for m in tried} | set(NOT_FEEDS)
    assert asks - covered == set(), "asks outside, but no broken feed is tried on it"
    assert covered - asks == set(), "no longer asks outside: take it off the list"
    assert set(closure_sources.READERS) <= set(READERS), "a closure source with no row"
    assert set(KNOWN) <= set(READERS)
