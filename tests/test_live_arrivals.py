"""Live arrivals on a stop's card from the agencies' GTFS-realtime (core.gtfs_rt,
core.live_arrivals, GET /api/transit/station-times; v0.46.0). The owner, 2026-12-20: "When
pressing the bus stop, look up the live data". Against the synthetic schedule of
tests/data/transit (Metrobus B10: Lincoln Park 1001, Stanton Park 1002, Union Station Bus Bay
1003) and TripUpdates feeds written here."""

from __future__ import annotations

import email.message
import io
import json
import logging
import re
import urllib.error
import urllib.request
import urllib.response
from dataclasses import replace
from datetime import date
from pathlib import Path

import pytest
from test_transit import FIXTURES, installed, schedule_from  # noqa: F401

from core import gtfs_rt, live_arrivals

REPO = Path(__file__).resolve().parents[1]
STANTON = (-76.9993, 38.8935)
BUS_BAY = (-77.0070, 38.8972)
NOW = 1_790_000_000.0
URL = "https://feeds.example.org/bus/trip-updates.pb"
CONFIGS = {"wmata-bus": live_arrivals.FeedConfig("wmata-bus", URL, "Data: Example")}


@pytest.fixture(scope="module")
def schedule():
    return schedule_from(date(2026, 9, 28))


def stop(stop_id, at=None, skipped=False, sequence=None):
    return gtfs_rt.StopTime(stop_id, sequence, None, at, skipped)


def trip(trip_id, *stops, route="B10", canceled=False):
    return gtfs_rt.TripUpdate(trip_id, route, None, canceled, tuple(stops))


def feed(*trips, made=NOW) -> bytes:
    return gtfs_rt.encode(gtfs_rt.Feed(int(made), tuple(trips)))


class Fetcher:
    def __init__(self, body: bytes | Exception) -> None:
        self.body = body
        self.asked: list[tuple[str, dict]] = []

    def __call__(self, url, headers, timeout):
        self.asked.append((url, headers))
        if isinstance(self.body, Exception):
            raise self.body
        return self.body


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def arrivals(schedule, body, point=STANTON, configs=CONFIGS, now=NOW, clock=None):
    fetch = Fetcher(body)
    feeds = live_arrivals.Feeds(fetch=fetch, clock=clock or Clock(), configs=lambda: configs)
    found = live_arrivals.arrivals(
        schedule, point, bus=True, now=now, feeds_client=feeds, configs=configs
    )
    return found, fetch


# --- Reading the protobuf ---------------------------------------------------------------------


def test_a_trip_updates_feed_reads_back_its_trips_and_times() -> None:
    body = feed(
        trip("t1", stop("1002", 100), stop("1003", 200, skipped=True)),
        trip("t2", stop("1001", 300), canceled=True),
    )
    read = gtfs_rt.parse(body)
    assert read.timestamp == int(NOW)
    assert [(t.trip_id, t.route_id, t.canceled) for t in read.trips] == [
        ("t1", "B10", False),
        ("t2", "B10", True),
    ]
    assert read.trips[0].stops == (
        gtfs_rt.StopTime("1002", None, None, 100, False),
        gtfs_rt.StopTime("1003", None, None, 200, True),
    )


def test_unknown_fields_are_skipped() -> None:
    # A vehicle position entity (field 4) and a header field of 64-bit and 32-bit types.
    header = gtfs_rt._put(1, "2.0") + bytes([0x21]) + bytes(8) + bytes([0x2D]) + bytes(4)
    body = gtfs_rt._put(1, header) + gtfs_rt._put(2, gtfs_rt._put(1, "v") + gtfs_rt._put(4, b""))
    assert gtfs_rt.parse(body).trips == ()


@pytest.mark.parametrize(
    "body",
    [
        b"",
        b"<html><body>Service unavailable</body></html>",
        feed(trip("t1", stop("1002", 100)))[:-3],
        bytes([0x0A, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0x01]),
    ],
)
def test_a_body_that_is_no_feed_is_refused(body) -> None:
    with pytest.raises(gtfs_rt.BadFeed):
        gtfs_rt.parse(body)


# --- The schedule carries the GTFS ids ---------------------------------------------------------


def test_the_built_schedule_names_each_stop_and_route_by_its_gtfs_id(schedule) -> None:
    stanton = next(s for s in schedule.stops if s.name == "Stanton Park")
    assert stanton.ids == ("1002",)
    bus = next(s for s in schedule.systems if s.id == "wmata-bus")
    assert dict(bus.route_ids)["B10"] == "B10"
    assert schedule.stop_by_id(bus.index, "1003").name == "Union Station Bus Bay"
    assert schedule.stop_by_id(bus.index, "nope") is None


# --- Matching a card's stop ---------------------------------------------------------------------


def test_a_stops_next_buses_are_live_by_line_and_way(schedule) -> None:
    body = feed(
        trip("b2", stop("1002", int(NOW) + 11 * 60), stop("1003", int(NOW) + 15 * 60)),
        trip("b1", stop("1001", int(NOW)), stop("1002", int(NOW) + 3 * 60), stop("1003", 0)),
        # Another stop's bus, a skipped stop, a cancelled trip and one too far ahead: left out.
        trip("x1", stop("1001", int(NOW) + 60), stop("1003", int(NOW) + 600)),
        trip("x2", stop("1002", int(NOW) + 120, skipped=True), stop("1003", int(NOW) + 400)),
        trip("x3", stop("1002", int(NOW) + 240), stop("1003", int(NOW) + 500), canceled=True),
        trip("x4", stop("1002", int(NOW) + 3 * 3600), stop("1003", int(NOW) + 3 * 3600 + 60)),
    )
    found, fetch = arrivals(schedule, body)
    assert [(a.system.name, a.route, a.toward, a.credit) for a in found] == [
        ("Metrobus", "B10", "Union Station Bus Bay", "Data: Example")
    ]
    assert [live_arrivals.minutes(at, NOW) for at in found[0].at] == [3, 11]
    out = live_arrivals.as_out(found[0], NOW)
    assert out["minutes"] == [3, 11] and out["line"] == "B10" and out["mode"] == "bus"
    # Each arrival's own time, so the page counts its minutes when it draws them.
    assert out["at"] == [int(NOW) + 3 * 60, int(NOW) + 11 * 60]
    assert all(t.endswith(("am", "pm")) for t in out["times"])
    # The feed has no key to need: none is sent.
    assert fetch.asked == [(URL, {})]


def test_a_feed_that_gives_only_the_next_stop_names_the_route_not_the_way(schedule) -> None:
    found, _ = arrivals(schedule, feed(trip("b1", stop("1002", int(NOW) + 120))))
    assert [(a.route, a.toward) for a in found] == [("B10", None)]
    # With no route id either, nothing names the bus: left out.
    found, _ = arrivals(schedule, feed(trip("b1", stop("1002", int(NOW) + 120), route="")))
    assert found == []


def test_a_bus_goes_where_its_trip_ends_not_where_the_longest_way_of_its_line_does(
    schedule,
) -> None:
    whole = next(p for p in schedule.patterns if p.route == "B10" and len(p.stops) > 2)
    short = replace(
        whole,
        index=len(schedule.patterns),
        stops=whole.stops[:-1],
        runs=tuple(None if r is None else r[:-1] for r in whole.runs),
    )
    both = replace(schedule, patterns=[*schedule.patterns, short])
    ids = [schedule.stops[i].ids[0] for i in whole.stops]
    point = schedule.stops[whole.stops[0]].point
    for ends in (ids, ids[:-1]):
        calls = [stop(i, int(NOW) + 60 * n) for n, i in enumerate(ends, 1)]
        found, _ = arrivals(both, feed(trip("b1", *calls)), point=point)
        assert [a.toward for a in found] == [schedule.stop_by_id(whole.system, ends[-1]).name]


def test_a_route_id_that_names_a_line_far_from_the_trips_stops_keeps_the_timetable(
    schedule,
) -> None:
    # NJ TRANSIT numbers its rail lines in the order of their codes, and its timetable is saved by
    # hand: a line added or left out would give the others' trips each other's names.
    body = feed(trip("b1", stop("1002", int(NOW) + 60), stop("1003", int(NOW) + 300)))
    assert [a.route for a in arrivals(schedule, body)[0]] == ["B10"]
    systems = [
        replace(s, route_ids=tuple((rid, "B11") for rid, _name in s.route_ids))
        for s in schedule.systems
    ]
    assert arrivals(replace(schedule, systems=systems), body)[0] == []


def test_a_timetable_held_by_other_ids_than_its_feeds_stays_scheduled(schedule) -> None:
    # The nights between a release that changes `public_ids` and the timetable's next build.
    body = feed(trip("b1", stop("1002", int(NOW) + 60), stop("1003", int(NOW) + 300)))
    public = {k: replace(c, public_ids=True) for k, c in CONFIGS.items()}
    found, fetch = arrivals(schedule, body, configs=public)
    assert found == [] and fetch.asked == []
    systems = [replace(s, public_ids=True) for s in schedule.systems]
    assert arrivals(replace(schedule, systems=systems), body, configs=public)[0]


def test_a_bus_whose_last_stop_has_moved_off_its_line_is_still_live(schedule) -> None:
    # The one stop left after the card's is only another line's: the card's own still says B10.
    whole = next(p for p in schedule.patterns if p.route == "B10" and len(p.stops) > 2)
    here, end = whole.stops[0], whole.stops[-1]
    other = replace(whole, index=len(schedule.patterns), route="X9")
    patterns = [
        replace(
            p,
            stops=p.stops[: p.stops.index(end)],
            runs=tuple(None if r is None else r[: p.stops.index(end)] for r in p.runs),
        )
        if p.route == "B10" and end in p.stops[1:]
        else p
        for p in schedule.patterns
    ]
    moved = replace(schedule, patterns=[*patterns, other])
    ids = [schedule.stops[i].ids[0] for i in (here, end)]
    body = feed(trip("b1", stop(ids[0], int(NOW) + 60), stop(ids[1], int(NOW) + 300)))
    found, _ = arrivals(moved, body, point=schedule.stops[here].point)
    assert [a.route for a in found] == ["B10"]


def test_a_bus_that_ends_at_the_stop_is_not_one_to_board(schedule) -> None:
    body = feed(trip("b1", stop("1002", int(NOW) + 60), stop("1003", int(NOW) + 300)))
    found, _ = arrivals(schedule, body, point=BUS_BAY)
    assert found == []


def test_a_bus_that_only_lets_riders_off_at_the_stop_is_not_one_to_board(schedule) -> None:
    stanton = next(s.index for s in schedule.stops if s.ids == ("1002",))
    patterns = [
        replace(p, no_board=frozenset({p.stops.index(stanton)})) if stanton in p.stops else p
        for p in schedule.patterns
    ]
    drop_off = replace(schedule, patterns=patterns)
    whole = trip("b1", stop("1002", int(NOW) + 60), stop("1003", int(NOW) + 300))
    only_next = trip("b2", stop("1002", int(NOW) + 120))
    assert arrivals(schedule, feed(whole, only_next))[0]
    assert arrivals(drop_off, feed(whole, only_next))[0] == []


def test_no_feed_no_key_or_no_prediction_is_no_live_times(schedule, settings, monkeypatch) -> None:
    body = feed(trip("b1", stop("1002", int(NOW) + 120), stop("1003", int(NOW) + 300)))
    # A system with no feed configured.
    assert arrivals(schedule, body, configs={})[0] == []
    # A feed that needs a key the host has not set: never fetched.
    keyed = {
        "wmata-bus": live_arrivals.FeedConfig(
            "wmata-bus", URL, "Data: Example", "EXAMPLE_FEED_KEY", "api_key"
        )
    }
    monkeypatch.delenv("EXAMPLE_FEED_KEY", raising=False)
    found, fetch = arrivals(schedule, body, configs=keyed)
    assert found == [] and fetch.asked == []
    # Set: sent in its header, never in the URL.
    monkeypatch.setenv("EXAMPLE_FEED_KEY", "k-123")
    found, fetch = arrivals(schedule, body, configs=keyed)
    assert found and fetch.asked == [(URL, {"api_key": "k-123"})]
    # No prediction for this stop.
    found, _ = arrivals(schedule, feed(trip("b1", stop("1001", int(NOW) + 60))))
    assert found == []


def test_a_bad_feed_or_failed_fetch_is_the_timetable_and_waits_before_trying_again(
    schedule,
) -> None:
    for body in (b"<html>oops</html>", live_arrivals.Unavailable("feeds.example.org: HTTP 500")):
        clock = Clock()
        fetch = Fetcher(body)
        feeds = live_arrivals.Feeds(fetch=fetch, clock=clock, configs=lambda: CONFIGS)

        def ask(feeds=feeds):
            return live_arrivals.arrivals(
                schedule, STANTON, True, NOW, feeds_client=feeds, configs=CONFIGS
            )

        assert ask() == []
        clock.now += live_arrivals.FAILURE_PAUSE_S - 1
        assert ask() == [] and len(fetch.asked) == 1
        clock.now += 2
        ask()
        assert len(fetch.asked) == 2


def test_a_feed_is_read_once_in_its_cache_time(schedule) -> None:
    body = feed(trip("b1", stop("1002", int(NOW) + 120), stop("1003", int(NOW) + 300)))
    clock = Clock()
    fetch = Fetcher(body)
    feeds = live_arrivals.Feeds(fetch=fetch, clock=clock, configs=lambda: CONFIGS)
    for _ in range(3):
        live_arrivals.arrivals(schedule, STANTON, True, NOW, feeds_client=feeds, configs=CONFIGS)
    assert len(fetch.asked) == 1
    clock.now += live_arrivals.CACHE_TTL_S + 1
    live_arrivals.arrivals(schedule, STANTON, True, NOW, feeds_client=feeds, configs=CONFIGS)
    assert len(fetch.asked) == 2


# --- Only the configured hosts, over HTTPS ------------------------------------------------------


def test_only_a_configured_feeds_host_is_fetched(monkeypatch) -> None:
    hosts = live_arrivals.allowed_hosts(CONFIGS)
    assert hosts == {"feeds.example.org:443"}
    opened: list[str] = []
    monkeypatch.setattr(
        urllib.request.OpenerDirector, "open", lambda self, req, timeout=None: opened.append(req)
    )
    for url in (
        "https://elsewhere.example.org/bus.pb",
        "http://feeds.example.org/bus/trip-updates.pb",
        "file:///etc/passwd",
        # The configured host on another port.
        "https://feeds.example.org:8443/bus/trip-updates.pb",
    ):
        with pytest.raises(live_arrivals.Unavailable):
            live_arrivals.http_get(url, {}, 1.0, hosts)
    assert opened == []
    # A redirect off the feed's host is refused.
    handler = live_arrivals._SameHostOnly(hosts)
    request = urllib.request.Request(URL)
    with pytest.raises(urllib.error.URLError):
        handler.redirect_request(request, None, 302, "Found", {}, "https://evil.example.com/x")
    with pytest.raises(urllib.error.URLError):
        handler.redirect_request(
            request, None, 302, "Found", {}, "https://feeds.example.org:8443/bus/trip-updates.pb"
        )
    # The port as configured, written out, is the same feed.
    assert live_arrivals._allowed("https://feeds.example.org:443/bus/trip-updates.pb", hosts)


def test_every_configured_feed_is_https_credited_and_its_key_documented() -> None:
    configs = live_arrivals.feeds()
    systems = {s["id"] for s in json.loads(live_arrivals.SYSTEMS_PATH.read_text())["systems"]}
    operations = (REPO / "docs" / "OPERATIONS.md").read_text()
    sources = (REPO / "docs" / "SOURCES.md").read_text()
    assert configs and set(configs) <= systems
    # Metro's trains are WMATA's own predictions (core.wmata_live), not a feed here.
    assert "wmata-rail" not in configs
    for config in configs.values():
        assert config.url.startswith("https://"), config.system
        assert config.credit, config.system
        assert config.url in sources, config.system
        if config.key_env:
            # The header, or the address only where the agency documents no header.
            assert bool(config.key_header) != bool(config.key_param), config.system
            assert config.key_env in operations, config.system


def test_swiftlys_times_come_with_the_rider_terms_its_license_asks_for() -> None:
    # Section 6 of its API license: every rider's terms. The page and its section exist.
    swiftly = [c for c in live_arrivals.feeds().values() if "goswift.ly" in c.url]
    assert len(swiftly) == 5
    for config in swiftly:
        assert "Swiftly" in config.credit, config.system
        page, _, section = config.rider_terms.partition("#")
        html = (REPO / "frontend" / "public" / page.lstrip("/")).read_text()
        found = re.search(rf'<h2 id="{section}">.*?(?=<h2)', html, re.S)
        # In view, not folded behind "More".
        assert found and "<details" not in found[0], config.system


def test_an_arrival_carries_its_feeds_rider_terms_and_others_none(schedule) -> None:
    soon = trip("b1", stop("1002", int(NOW) + 180), stop("1003", int(NOW) + 600))
    found, _ = arrivals(schedule, feed(soon))
    assert live_arrivals.as_out(found[0], NOW)["rider_terms"] is None
    terms = "/about/acknowledgements.html#swiftly"
    asked = {k: replace(c, rider_terms=terms) for k, c in CONFIGS.items()}
    found, _ = arrivals(schedule, feed(soon), configs=asked)
    assert live_arrivals.as_out(found[0], NOW)["rider_terms"] == terms


def test_the_feeds_written_down_for_systems_not_on_the_map_yet_are_ready_to_paste(
    tmp_path,
) -> None:
    sources = (REPO / "docs" / "SOURCES.md").read_text()
    blocks = [json.loads(f"{{{b}}}") for b in re.findall(r'^"live": \{.*\}$', sources, re.M)]
    systems = [{"id": f"s{i}", **block} for i, block in enumerate(blocks)]
    path = tmp_path / "systems.json"
    path.write_text(json.dumps({"systems": systems}))
    (mta,) = live_arrivals.feeds(path).values()
    live_arrivals.feeds.cache_clear()
    assert (mta.url, mta.key_env, mta.key_param) == (BUSTIME.url, "MTA_BUS_API_KEY", "key")
    assert mta.credit == "Data: MTA, may not be real time"
    # Off until its systems join the map.
    assert mta.url not in {c.url for c in live_arrivals.feeds().values()}


def test_nj_transits_feeds_are_off_without_the_account_and_ask_only_its_own_services(
    settings,
) -> None:
    configs = {k: c for k, c in live_arrivals.feeds().items() if c.login}
    # Its rail feed has no light rail, so the River LINE stays on the timetable.
    assert set(configs) == {"njt-rail", "njt-atlantic-city-line", "njt-bus"}
    assert [k for k, c in configs.items() if c.public_ids] == ["njt-bus"]
    for config in configs.values():
        assert config.credit == "Data: NJ TRANSIT, may not be real time"
        login_url = live_arrivals.njt_token.SERVICES[config.login].login_url
        assert live_arrivals._allowed(login_url, live_arrivals.allowed_hosts({"s": config}))
        assert not live_arrivals.available(config)
    settings.NJTRANSIT_USERNAME, settings.NJTRANSIT_PASSWORD = "name", "word"
    assert all(live_arrivals.available(c) for c in configs.values())


# --- A key that can only go in the address (MTA BusTime) -----------------------------------------

BUSTIME = live_arrivals.FeedConfig(
    "wmata-bus",
    "https://gtfsrt.prod.obanyc.com/tripUpdates",
    "Data: MTA, may not be real time",
    key_env="MTA_BUS_API_KEY",
    key_param="key",
)
SECRET = "s3cret &/key"


def reply(url: str, code: int, body: bytes = b"", **headers) -> urllib.response.addinfourl:
    message = email.message.Message()
    for name, value in headers.items():
        message[name] = value
    out = urllib.response.addinfourl(io.BytesIO(body), message, url, code)
    out.msg = "reply"
    return out


def test_a_key_the_agency_takes_only_in_the_address_joins_it_at_the_request(
    schedule, settings
) -> None:
    configs = {"wmata-bus": BUSTIME}
    body = feed(trip("b1", stop("1002", int(NOW) + 120), stop("1003", int(NOW) + 300)))
    found, fetch = arrivals(schedule, body, configs=configs)
    assert found == [] and fetch.asked == []  # no key, no feed
    settings.MTA_BUS_API_KEY = SECRET
    fetch = Fetcher(body)
    feeds = live_arrivals.Feeds(fetch=fetch, clock=Clock(), configs=lambda: configs)
    found = live_arrivals.arrivals(schedule, STANTON, True, NOW, feeds, configs)
    assert fetch.asked == [(BUSTIME.url + "?key=s3cret+%26%2Fkey", {})]
    # The caches and the answer know the feed by its bare address; its credit is as written.
    assert set(feeds._good) == set(feeds._tried) == set(feeds._locks) == {BUSTIME.url}
    out = live_arrivals.as_out(found[0], NOW)
    assert out["credit"] == "Data: MTA, may not be real time" and "s3cret" not in str(out)


@pytest.mark.parametrize(
    ("answer", "said"),
    [
        (lambda url: reply(url, 403), "HTTP 403"),
        (lambda url: reply(url, 500, url.encode()), "HTTP 500"),
        (lambda url: reply(url, 302, Location=url.replace("gtfsrt", "evil")), "URLError"),
        (lambda url: reply(url, 302, Location=url), "HTTP 302"),  # round and round
        (lambda url: reply(url, 200, url.encode()), ""),
        (lambda url: ValueError(url), "ValueError"),
        (lambda url: OSError(url), "OSError"),
    ],
)
def test_a_key_in_the_address_is_never_said(settings, monkeypatch, caplog, answer, said) -> None:
    settings.MTA_BUS_API_KEY = SECRET
    asked = []

    def https_open(self, request):
        asked.append(request.full_url)
        found = answer(request.full_url)
        if isinstance(found, Exception):
            raise found
        return found

    monkeypatch.setattr(urllib.request.HTTPSHandler, "https_open", https_open)
    feeds = live_arrivals.Feeds(clock=Clock(), configs=lambda: {"wmata-bus": BUSTIME})
    with caplog.at_level(logging.DEBUG):
        assert feeds.reading(BUSTIME) is None
    assert asked and all(url.startswith(BUSTIME.url + "?key=s3cret") for url in asked)
    assert "live arrivals: wmata-bus: " in caplog.text and said in caplog.text
    assert "s3cret" not in caplog.text and "?key" not in caplog.text
    # A real 403 from the agency is the key refused: left for longer than another failure.
    longer = said == "HTTP 403"
    assert (feeds._tried[BUSTIME.url][2] == live_arrivals.KEY_PAUSE_S) == longer


def test_a_feed_several_systems_share_is_fetched_once_and_names_only_their_own_routes(
    schedule,
) -> None:
    body = feed(
        trip("b1", stop("1002", int(NOW) + 120), stop("1003", int(NOW) + 300)),
        # Another borough's bus at the same stop.
        trip("m1", stop("1002", int(NOW) + 180), stop("1003", int(NOW) + 360), route="M60"),
    )
    six = {f"borough-{n}": replace(CONFIGS["wmata-bus"], system=f"b{n}") for n in range(5)}
    found, fetch = arrivals(schedule, body, configs=CONFIGS | six)
    assert [(a.route, len(a.at)) for a in found] == [("B10", 1)]
    # A feed of one system's own still names a bus by its stops where its route id is unknown.
    assert [len(a.at) for a in arrivals(schedule, body)[0]] == [2]
    feeds = live_arrivals.Feeds(fetch=(once := Fetcher(body)), clock=Clock())
    assert len({id(feeds.reading(c)) for c in six.values()}) == 1
    assert len(once.asked) == len(fetch.asked) == 1


def test_a_stop_with_no_data_has_no_live_time_but_still_says_the_way(schedule) -> None:
    # NO_DATA (relation 2): the stop is named, with no arrival or departure.
    no_data = gtfs_rt._put(2, gtfs_rt._put(4, "1003") + gtfs_rt._put(5, 2))
    first = gtfs_rt._put(
        2, gtfs_rt._put(3, gtfs_rt._put(2, int(NOW) + 120)) + gtfs_rt._put(4, "1002")
    )
    descriptor = gtfs_rt._put(1, gtfs_rt._put(1, "b1") + gtfs_rt._put(5, "B10"))
    entity = gtfs_rt._put(1, "1") + gtfs_rt._put(3, descriptor + first + no_data)
    body = feed() + gtfs_rt._put(2, entity)
    assert "1003" not in live_arrivals.read(CONFIGS["wmata-bus"], body, NOW).at_stop
    found, _ = arrivals(schedule, body)
    assert [(a.route, a.toward) for a in found] == [("B10", "Union Station Bus Bay")]


# --- The card's answer ---------------------------------------------------------------------------


@pytest.mark.django_db
def test_the_cards_answer_carries_live_arrivals_and_none_for_a_time_asked(
    client,
    installed,  # noqa: F811
    monkeypatch,
) -> None:
    from test_transit import at

    from core import api

    pinned = at(2026, 9, 30, 8, 0)
    monkeypatch.setattr(api.timezone, "now", lambda: pinned)
    now = pinned.timestamp()
    body = feed(
        trip("b1", stop("1002", int(now) + 300), stop("1003", int(now) + 600)), made=now - 20
    )
    fetch = Fetcher(body)
    monkeypatch.setattr(live_arrivals, "feeds", lambda path=None: CONFIGS)
    monkeypatch.setattr(
        live_arrivals, "client", live_arrivals.Feeds(fetch=fetch, configs=lambda: CONFIGS)
    )
    asked = {"lon": STANTON[0], "lat": STANTON[1], "bus": 1}
    answer = client.get("/api/transit/station-times", asked)
    assert answer.status_code == 200
    assert answer["Cache-Control"] == "public, max-age=15"
    found = answer.json()["arrivals"]
    assert [(a["system"], a["line"], a["toward"], a["credit"]) for a in found] == [
        ("Metrobus", "B10", "Union Station Bus Bay", "Data: Example")
    ]
    assert found[0]["minutes"] in ([4], [5])
    assert found[0]["at"] == [int(now) + 300]
    # A time asked for is the timetable's alone: nothing fetched.
    later = client.get("/api/transit/station-times", {**asked, "at": "2026-09-30T08:00:00"})
    assert later.json()["arrivals"] == []
    assert len(fetch.asked) == 1


@pytest.mark.django_db
def test_a_fetch_failing_in_any_way_keeps_the_timetable_and_waits_before_trying_again(
    client,
    installed,  # noqa: F811
    monkeypatch,
    caplog,
) -> None:
    """A review's blocker: an error no one expected (http.client's ValueError on a key with a bad
    character) once answered 500 and lost the card's timetable, and was tried again each card."""
    from test_transit import at

    from core import api

    monkeypatch.setattr(api.timezone, "now", lambda: at(2026, 9, 30, 8, 0))
    fetch = Fetcher(ValueError("Invalid header value b'k\\n-secret'"))
    clock = Clock()
    monkeypatch.setattr(live_arrivals, "feeds", lambda path=None: CONFIGS)
    feeds = live_arrivals.Feeds(fetch=fetch, clock=clock, configs=lambda: CONFIGS)
    monkeypatch.setattr(live_arrivals, "client", feeds)
    asked = {"lon": STANTON[0], "lat": STANTON[1], "bus": 1}
    answer = client.get("/api/transit/station-times", asked)
    assert answer.status_code == 200
    assert answer.json()["arrivals"] == [] and answer.json()["lines"]
    # Logged by system and the error's type alone: never its words (here, a key).
    assert "wmata-bus: ValueError" in caplog.text and "secret" not in caplog.text
    client.get("/api/transit/station-times", asked)
    assert len(fetch.asked) == 1
    clock.now += live_arrivals.FAILURE_PAUSE_S + 1
    client.get("/api/transit/station-times", asked)
    assert len(fetch.asked) == 2


def test_a_failure_reading_one_systems_arrivals_leaves_the_card(schedule, monkeypatch) -> None:
    body = feed(trip("b1", stop("1002", int(NOW) + 120), stop("1003", int(NOW) + 300)))

    def broken(*_args):
        raise KeyError("x")

    monkeypatch.setattr(live_arrivals, "system_arrivals", broken)
    found, _ = arrivals(schedule, body)
    assert found == []


def test_a_stale_feed_is_not_shown_live(schedule) -> None:
    trips = (trip("b1", stop("1002", int(NOW) + 120), stop("1003", int(NOW) + 300)),)
    found, _ = arrivals(schedule, feed(*trips, made=NOW - live_arrivals.STALE_S - 1))
    assert found == []
    found, _ = arrivals(schedule, feed(*trips, made=NOW - live_arrivals.STALE_S + 30))
    assert [a.route for a in found] == ["B10"]


def test_a_feed_with_no_header_time_is_as_old_as_its_reading(schedule) -> None:
    body = gtfs_rt.encode(
        gtfs_rt.Feed(None, (trip("b1", stop("1002", int(NOW) + 120), stop("1003", 0)),))
    )
    feeds = live_arrivals.Feeds(fetch=Fetcher(body), clock=Clock(), wall=lambda: NOW - 10)
    reading = feeds.reading(CONFIGS["wmata-bus"])
    assert reading is not None and reading.timestamp == NOW - 10
    assert not live_arrivals.stale(reading.timestamp, NOW)
    assert live_arrivals.stale(reading.timestamp, NOW + live_arrivals.STALE_S)


class Trickle:
    """A response that sends its body a few bytes at a time, each read taking a second."""

    def __init__(self, clock: Clock) -> None:
        self.clock = clock
        self.reads = 0

    def read1(self, size: int) -> bytes:
        self.reads += 1
        self.clock.now += 1.0
        return b"x" * 10


def test_a_server_that_trickles_its_feed_is_given_up_on_at_the_overall_deadline() -> None:
    clock = Clock()
    response = Trickle(clock)
    deadline = clock.now + live_arrivals.DOWNLOAD_S
    with pytest.raises(live_arrivals.Unavailable, match="too slow"):
        live_arrivals.read_body(response, "feeds.example.org", deadline, clock)
    # Each read stays within its socket timeout, but the download ends at the deadline.
    assert response.reads == int(live_arrivals.DOWNLOAD_S) + 1


def test_a_whole_body_is_read_in_chunks_and_a_huge_one_refused(monkeypatch) -> None:
    class Body:
        def __init__(self, data: bytes) -> None:
            self.data = data

        def read1(self, size: int) -> bytes:
            chunk, self.data = self.data[:size], self.data[size:]
            return chunk

    data = bytes(range(256)) * 1000
    assert live_arrivals.read_body(Body(data), "h", float("inf")) == data
    monkeypatch.setattr(live_arrivals, "MAX_BYTES", 1000)
    with pytest.raises(live_arrivals.Unavailable, match="larger"):
        live_arrivals.read_body(Body(data), "h", float("inf"))


def test_while_a_feed_is_refreshed_others_get_its_last_reading_at_once(schedule) -> None:
    import threading

    body = feed(trip("b1", stop("1002", int(NOW) + 120), stop("1003", int(NOW) + 300)))
    release = threading.Event()
    started = threading.Event()
    calls = []

    def fetch(url, headers, timeout):
        calls.append(url)
        if len(calls) == 2:
            started.set()
            release.wait(5)
        return body

    clock = Clock()
    wall = [NOW]
    feeds = live_arrivals.Feeds(
        fetch=fetch, clock=clock, configs=lambda: CONFIGS, wall=lambda: wall[0]
    )
    config = CONFIGS["wmata-bus"]
    first = feeds.reading(config)
    assert first is not None
    clock.now += live_arrivals.CACHE_TTL_S + 1
    refresher = threading.Thread(target=feeds.reading, args=(config,))
    refresher.start()
    assert started.wait(5)
    # The refresh is in flight: another card is answered from the last reading, not held.
    assert feeds.reading(config) is first
    # One too old to show is no answer: the card waits for the new one, as its time allows (three
    # NJ TRANSIT systems share a feed, and all but one were "scheduled" after a quiet spell).
    wall[0] += live_arrivals.STALE_S + 1
    assert feeds.reading(config, wait_s=0.05) is None
    release.set()
    refresher.join(5)
    assert len(calls) == 2


def test_a_card_waits_no_longer_than_its_budget_for_a_slow_feed(schedule, monkeypatch) -> None:
    import threading
    import time as real_time

    release = threading.Event()

    def slow(url, headers, timeout):
        release.wait(5)
        raise live_arrivals.Unavailable("slow")

    monkeypatch.setattr(live_arrivals, "BUDGET_S", 0.2)
    feeds = live_arrivals.Feeds(fetch=slow, clock=Clock(), configs=lambda: CONFIGS)
    started = real_time.monotonic()
    found = live_arrivals.arrivals(
        schedule, STANTON, True, NOW, feeds_client=feeds, configs=CONFIGS
    )
    assert found == [] and real_time.monotonic() - started < 1.0
    release.set()
