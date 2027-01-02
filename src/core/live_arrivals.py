"""Live arrivals on a stop's or station's card, from the agencies' GTFS-realtime (v0.46.0).

The owner, 2026-12-20: "When pressing the bus stop, look up the live data". When a card on the
map's transit layer opens (GET /api/transit/station-times), the server reads the TripUpdates feed
of each system at that stop that publishes one (systems.json `live`), finds the predictions for
the stop by its GTFS stop ids (the schedule's `Stop.ids`, scripts/build_transit_schedule.py), and
returns the next arrivals by line and way, marked live. A system with no feed, no key, no answer,
or no prediction for the stop keeps its timetable times ("scheduled"), as before.

Each feed's URL is in systems.json (docs/SOURCES.md has each one and its terms):

- `url`: the agency's own TripUpdates feed (or its vendor's, where the agency publishes it there);
- `key_env`, `key_header`: a feed that needs a key reads it from that environment variable (the
  host's; `settings` first, as `WMATA_API_KEY` is) and sends it in that header only, never in a
  URL. With no key set the feed is off, and its system's times stay scheduled;
- `key_param`, in place of `key_header`: only for a feed whose agency documents no header, just
  an address parameter (MTA BusTime's `?key=`). The key joins the address as the request is made
  (`request_url`); the caches know the feed by its bare `url`;
- `login`: an NJ TRANSIT service (core.njt_token), whose feed is asked for by POST with its daily
  token. Off unless NJTRANSIT_USERNAME and NJTRANSIT_PASSWORD are both set;
- `credit`: the words its live times carry ("Data: Pittsburgh Regional Transit");
- `rider_terms`: a page of ours with terms a rider agrees to by using its live times, linked from
  the credit (Swiftly's license, section 6, asks for them);
- `urls`: further addresses of the same system, beside `url` (the subway has seven). They are read
  together, each cached, paused and judged fresh or stale on its own, and their arrivals joined;
- `kind`: what the address answers, GTFS-realtime unless said: `septa-rail` or `path` is that
  agency's own JSON (core.live_readers). SEPTA's is asked for the open card's station alone.

Limits: a feed is fetched only while a card is open (each card's request), at most once every
`CACHE_TTL_S` (30 s) for all the API's workers: the one that fetches packs what it read into a file
of this container's, which the others map (core.live_pack). While one refreshes it, the others
answer from its last good reading rather than wait; one that dies fetching holds up no other.
Where the file cannot be written, and for an agency's own JSON (`kind`), each worker fetches and
keeps its own. Each fetch is within `DOWNLOAD_S` from
connecting to its last byte (each socket read within `TIMEOUT_S`) and `MAX_BYTES`, the whole
lookup within `BUDGET_S`; a failed fetch (whatever its error) is not tried again for
`FAILURE_PAUSE_S`, nor one that refuses our key for `KEY_PAUSE_S`. A feed whose header time is more
than `STALE_S` (3 min) old is not shown live.
Only the configured URLs' hosts and ports are fetched (`allowed_hosts`), over HTTPS, and a
redirect off that host is refused, as is any redirect of a POST. What is kept is the feed's
predictions alone, replaced each fetch: never who asked, nor the stop (SEPTA's are held by
station, so only in the memory of the worker that asked), at most `KEPT` addresses. One that no
card has asked for in `STALE_S` is dropped at the next fetch of another. Nothing is logged of a
lookup but a feed's failure (by system): never a key, a password, a token or an address holding
one.

Several systems may name one feed (New York's bus boroughs do): it is fetched once for all.
"""

from __future__ import annotations

import http.client
import json
import logging
import os
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import wait as wait_for
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from functools import lru_cache, partial
from pathlib import Path

from routemaker import zones

from . import gtfs_rt, live_pack, live_readers, njt_token, transit
from .live_pack import Index

logger = logging.getLogger(__name__)

SYSTEMS_PATH = Path(__file__).resolve().parent / "transitdata" / "systems.json"

CACHE_TTL_S = 30.0
FAILURE_PAUSE_S = 30.0
# Each socket read, and the whole download (connecting to the last byte).
TIMEOUT_S = 3.0
DOWNLOAD_S = 3.0
BUDGET_S = 3.5
# A login for a feed's token (core.njt_token), before its feed. The card does not wait for a slow
# one, but its answer is kept: only a few are allowed a day.
# Our default, unmeasured.
LOGIN_S = 10.0
# A feed whose header says it was made longer ago than this is not shown live.
STALE_S = 180
# A feed that refuses our key (`KEY_REFUSED`: not allowed it, or asked too often) counts against the
# same key's other feeds. As long as an attempt is remembered (`_drop_oldest`). Our default.
KEY_PAUSE_S = STALE_S
KEY_REFUSED = frozenset({401, 403, 429})
# Addresses whose last reading is held in each worker, the longest untried dropped first: our
# default (today's feeds are some 30; a system asked by station has one address a station).
KEPT = 100
CHUNK = 64 * 1024
MAX_BYTES = 8_000_000
USER_AGENT = "RouteMaker-transit-live"
# An arrival this far past (seconds) is still "now"; one further ahead (minutes) is left out.
PAST_S = 60
AHEAD_MIN = 90
# Arrivals shown per line and way.
SHOWN = 3
# A trip is its route id's line where that line serves the card's stop, or at least this share of
# the trip's later stops. Our default.
ROUTE_FITS = 0.5
GTFS_RT = "gtfs-rt"

# (url, headers, timeout), and for a POST `form` and `download_s`: as `http_get`.
Fetch = Callable[..., bytes]


class Unavailable(Exception):
    """A feed could not be read."""


class Refused(Unavailable):
    """The host answered with an HTTP error. For a feed with a token that counts as refusing it: how
    NJ TRANSIT does so is not known (core.njt_token)."""

    def __init__(self, message: str, status: int | None = None) -> None:
        super().__init__(message)
        self.status = status


@dataclass(frozen=True)
class FeedConfig:
    system: str  # systems.json id
    url: str
    credit: str
    key_env: str = ""
    key_header: str = ""
    key_param: str = ""
    login: str = ""  # core.njt_token.SERVICES
    kind: str = GTFS_RT  # else one of live_readers.READERS
    urls: tuple[str, ...] = ()  # further addresses, beside `url`
    public_ids: bool = False  # names stops and routes by the numbers riders see
    rider_terms: str = ""  # our page of terms its live times are used under

    @property
    def addresses(self) -> tuple[str, ...]:
        return tuple(dict.fromkeys((self.url, *self.urls)))


@dataclass(frozen=True)
class Arrival:
    system: transit.System
    route: str
    toward: str | None
    at: tuple[int, ...]  # epoch seconds, soonest first
    credit: str
    # Its soonest departure the agency names with nothing live to say of it yet (`joined`).
    waiting: int | None = None
    rider_terms: str = ""


@lru_cache(maxsize=1)
def feeds(path: Path = SYSTEMS_PATH) -> dict[str, FeedConfig]:
    """systems.json's realtime feeds, by system id."""
    out: dict[str, FeedConfig] = {}
    for system in json.loads(path.read_text())["systems"]:
        live = system.get("live")
        if not live:
            continue
        out[system["id"]] = FeedConfig(
            system["id"],
            live["url"],
            live.get("credit", ""),
            live.get("key_env", ""),
            live.get("key_header", ""),
            live.get("key_param", ""),
            live.get("login", ""),
            live.get("kind", GTFS_RT),
            tuple(live.get("urls", ())),
            bool(system.get("public_ids")),
            live.get("rider_terms", ""),
        )
    return out


def _host_port(url: str) -> str:
    """The "host:port" of an https URL (443 where none is given); "" where it has no host."""
    parts = urllib.parse.urlsplit(url)
    try:
        port = parts.port or 443
    except ValueError:
        return ""
    return f"{parts.hostname}:{port}" if parts.hostname else ""


def allowed_hosts(configs: dict[str, FeedConfig] | None = None) -> frozenset[str]:
    """The hosts and ports ("host:443") of the configured feeds: the only ones ever fetched."""
    configs = feeds() if configs is None else configs
    return frozenset(_host_port(u) for c in configs.values() for u in c.addresses) - {""}


def key_for(config: FeedConfig) -> str:
    """The feed's key from the host's environment (or settings), "" where none is set."""
    if not config.key_env:
        return ""
    from django.conf import settings

    value = getattr(settings, config.key_env, "") or os.environ.get(config.key_env, "")
    return str(value).strip()


def available(config: FeedConfig) -> bool:
    """A feed with no key to need, or its key (or login) set."""
    if config.login:
        return njt_token.configured()
    return not config.key_env or bool(key_for(config))


def request_url(config: FeedConfig) -> str:
    """The address to ask, with the key where the feed takes it there (`key_param`). For the
    request alone: never kept, logged or raised."""
    if not config.key_param:
        return config.url
    joint = "&" if "?" in config.url else "?"
    return config.url + joint + urllib.parse.urlencode({config.key_param: key_for(config)})


def _allowed(url: str, hosts: frozenset[str]) -> bool:
    parts = urllib.parse.urlsplit(url)
    return parts.scheme == "https" and _host_port(url) in hosts


class _SameHostOnly(urllib.request.HTTPRedirectHandler):
    def __init__(self, hosts: frozenset[str]) -> None:
        super().__init__()
        self.hosts = hosts

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if req.data is not None:
            raise urllib.error.URLError("a redirect of a POST was refused")
        if not _allowed(newurl, self.hosts) or _host_port(newurl) != _host_port(req.full_url):
            raise urllib.error.URLError("a redirect off the feed's host was refused")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def read_body(
    response,
    host: str,
    deadline: float,
    clock: Callable[[], float] = time.monotonic,
) -> bytes:
    """A response's body, read a chunk at a time until `deadline` (on `clock`): a server that
    trickles its bytes is given up on there, not after `MAX_BYTES` reads of `TIMEOUT_S` each."""
    body = bytearray()
    while True:
        if clock() > deadline:
            raise Unavailable(f"{host}: too slow")
        chunk = response.read1(CHUNK) if hasattr(response, "read1") else response.read(CHUNK)
        if not chunk:
            return bytes(body)
        body += chunk
        if len(body) > MAX_BYTES:
            raise Unavailable(f"{host}: larger than expected")


def http_get(
    url: str,
    headers: dict,
    timeout: float,
    hosts: frozenset[str] | None = None,
    download_s: float = DOWNLOAD_S,
    form: dict | None = None,
) -> bytes:
    """GET one feed (POST `form`, where given), within `download_s` in all. Errors name the host
    only."""
    hosts = allowed_hosts() if hosts is None else hosts
    if not _allowed(url, hosts):
        raise Unavailable("not an allowed feed URL")
    host = urllib.parse.urlsplit(url).hostname
    deadline = time.monotonic() + download_s
    opener = urllib.request.build_opener(_SameHostOnly(hosts))
    request = urllib.request.Request(
        url,
        data=None if form is None else urllib.parse.urlencode(form).encode(),
        headers={"Accept": "application/x-protobuf", "User-Agent": USER_AGENT, **headers},
    )
    try:
        with opener.open(request, timeout=min(timeout, download_s)) as response:
            body = read_body(response, host or "", deadline)
    except urllib.error.HTTPError as error:
        raise Refused(f"{host}: HTTP {error.code}", error.code) from None
    except (
        TimeoutError,
        urllib.error.URLError,
        ConnectionError,
        OSError,
        http.client.HTTPException,
    ) as error:
        raise Unavailable(f"{host}: {type(error).__name__}") from None
    return body


# --- One feed's predictions, by stop --------------------------------------------------------


def read(config: FeedConfig, body: bytes, read_at: float) -> Index | live_readers.Board:
    """An address's answer, by its `kind`."""
    if config.kind == GTFS_RT:
        return live_pack.packed(body, read_at)
    return live_readers.READERS[config.kind].parse(body, read_at)


def stale(made: float | None, now: float) -> bool:
    return made is not None and made < now - STALE_S


class Feeds:
    """Each feed's last reading, kept `CACHE_TTL_S`; one fetch at a time per feed. While a
    fetch is in flight (or after one fails) the feed's last good reading is the answer; whether
    it is still fresh enough to show is the caller's to judge (`stale`).

    With `shared`, a GTFS-realtime feed's readings, and when it was last fetched, are every
    worker's; without it, or where it fails, this one's own."""

    def __init__(
        self,
        fetch: Fetch | None = None,
        clock: Callable[[], float] = time.monotonic,
        configs: Callable[[], dict[str, FeedConfig]] = feeds,
        wall: Callable[[], float] = time.time,
        shared: live_pack.Shared | None = None,
    ) -> None:
        self._shared = shared
        self._fetch = fetch
        self._clock = clock
        self._wall = wall
        self._configs = configs
        self._lock = threading.Lock()
        self._locks: dict[str, threading.Lock] = {}
        # url -> (when last fetched, whether that fetch worked, seconds to wait before the next)
        self._tried: dict[str, tuple[float, bool, float]] = {}
        # url -> its last good reading
        self._good: dict[str, Index | live_readers.Board] = {}

    def clear(self) -> None:
        with self._lock:
            self._tried.clear()
            self._good.clear()

    def _fresh(self, url: str) -> bool:
        return self._recent(self._tried.get(url))

    def _recent(self, tried: tuple[float, bool, float] | None) -> bool:
        return tried is not None and 0 <= self._clock() - tried[0] < tried[2]

    def _drop_oldest(self) -> None:
        """Drop the addresses past `KEPT`, and those no card has asked for in `STALE_S` (too old
        to show); one being fetched stays."""
        with self._lock:
            by_age = sorted(list(self._tried.items()), key=lambda item: item[1][0])
            for place, (url, (tried, _ok, _wait)) in enumerate(by_age):
                if place >= len(by_age) - KEPT and self._clock() - tried <= STALE_S:
                    continue
                lock = self._locks.get(url)
                if lock is None or not lock.locked():
                    for held in (self._tried, self._good, self._locks):
                        held.pop(url, None)

    def reading(
        self, config: FeedConfig, wait_s: float = DOWNLOAD_S + 0.5
    ) -> Index | live_readers.Board | None:
        """The predictions of the feed's `url` now (its last good reading while fresh, or while
        another request refreshes it), or None. Waits at most `wait_s` for a fetch another
        request has in flight when there is no reading yet."""
        if not available(config):
            return None
        url = config.url
        if self._fresh(url):
            return self._good.get(url)
        with self._lock:
            lock = self._locks.setdefault(url, threading.Lock())
        if not lock.acquire(blocking=False):
            # Another request is fetching it: its last good reading, rather than wait, where that is
            # fresh enough to show (systems sharing a feed ask for it at once).
            last = self._good.get(url)
            if last is not None and not stale(last.timestamp, self._wall()):
                return last
            if not lock.acquire(timeout=wait_s):
                return None
        try:
            if self._fresh(url):
                return self._good.get(url)
            # An answer for one station is never shared: it would say which was asked for.
            shared = self._shared.feed(url) if self._shared and config.kind == GTFS_RT else None
            if shared is None:
                self._refresh(config)
            else:
                with shared:
                    self._refresh_shared(config, shared, wait_s)
            found = self._good.get(url)
        finally:
            lock.release()
        self._drop_oldest()
        return found

    def _refresh(self, config: FeedConfig, shared: live_pack.SharedFeed | None = None) -> None:
        """Fetch the feed, for every worker where `shared` (whose lock this one holds)."""
        url, ok, wait_s = config.url, False, FAILURE_PAUSE_S
        try:
            fetch = self._fetch or partial(http_get, hosts=allowed_hosts(self._configs()))
            if config.login:
                found = self._logged_in(config, fetch)
            else:
                headers = {config.key_header: key_for(config)} if config.key_header else {}
                if config.kind != GTFS_RT:
                    headers["Accept"] = "application/json"
                body = fetch(request_url(config), headers, TIMEOUT_S)
                found = read(config, body, self._wall())
            self._good[url] = (
                found if shared is None else shared.keep(found, self._clock(), CACHE_TTL_S)
            )
            ok, wait_s = True, CACHE_TTL_S
        except (Unavailable, njt_token.NoToken, gtfs_rt.BadFeed) as error:
            # The system and why, never the stop asked for, the key or who asked.
            logger.warning("live arrivals: %s: %s", config.system, error)
            if config.key_env and getattr(error, "status", None) in KEY_REFUSED:
                wait_s = KEY_PAUSE_S
        except Exception as error:  # noqa: BLE001 - any failure is the timetable's times
            # Its type alone: an unexpected error's words could carry the URL or the key.
            logger.warning("live arrivals: %s: %s", config.system, type(error).__name__)
        self._tried[url] = (self._clock(), ok, wait_s)
        if shared is not None and not ok:
            shared.failed(self._clock(), wait_s)
            last = shared.reading()  # one another worker read, where this one has none or older
            if last is not None:
                self._good[url] = last

    def _refresh_shared(
        self, config: FeedConfig, shared: live_pack.SharedFeed, wait_s: float
    ) -> None:
        """The workers' last reading, where one of them fetched it lately; else fetch it for them
        all, unless another is at it: then the last reading, waiting only where there is none new
        enough to show."""
        url = config.url
        if self._take(url, shared):
            return
        if not shared.lock():
            last = shared.reading()
            if last is not None:
                self._good[url] = last
            last = self._good.get(url)
            if last is not None and not stale(last.timestamp, self._wall()):
                return
            if not shared.lock(wait_s):
                return
        if self._take(url, shared):  # fetched while this one came to its turn
            return
        self._refresh(config, shared)
        if self._shared is not None:
            self._shared.forget(self._clock(), STALE_S)

    def _take(self, url: str, shared: live_pack.SharedFeed) -> bool:
        """Whether a worker tried the feed lately, and its last good reading then taken. One that
        worked but whose reading is missing or damaged counts for nothing."""
        tried = shared.tried()
        if tried is None or not self._recent(tried):
            return False
        last = shared.reading()
        if last is not None:
            self._good[url] = last
        elif tried[1]:
            return False
        self._tried[url] = tried
        return True

    def _logged_in(self, config: FeedConfig, fetch: Fetch) -> Index:
        """A feed behind a login (core.njt_token)."""

        def login(url: str, form: dict) -> bytes:
            headers = {"Accept": "application/json"}
            return fetch(url, headers, LOGIN_S, form=form, download_s=LOGIN_S)

        token = njt_token.token(config.login, login, self._wall)
        try:
            return read(
                config, fetch(config.url, {}, TIMEOUT_S, form={"token": token}), self._wall()
            )
        except (Refused, gtfs_rt.BadFeed):
            njt_token.refused(config.login, token)
            raise


client = Feeds(shared=live_pack.Shared(partial(transit._pack_folder, "live")))


def _in_pool(feeds_client: Feeds, config: FeedConfig) -> Index | None:
    """A feed's reading in a pool thread, whose own database connection (core.njt_token's) is
    closed after it."""
    from django.db import connections

    try:
        return feeds_client.reading(config)
    finally:
        connections.close_all()


# --- A card's arrivals -----------------------------------------------------------------------

Times = dict[tuple[str, str | None], list[int]]  # (line, toward) -> epoch seconds


def _pattern_for(schedule, system: int, platforms, trip: live_pack.Trip, pos: int, route):
    """The scheduled pattern through the card's stop that this trip runs: the one holding most of
    its later stops (by their `ids`), its route's first, then one that lets riders on here, then
    one that ends where the trip does, then the longest; and whether that one lets riders on here.
    (None, True) where no pattern leaving here holds any of them (a feed that gives only the next
    stop): its way is then not said. (None, False) where `route`, by its id the trip's own, serves
    neither this stop nor enough of those (`ROUTE_FITS`): the id has changed hands since our
    timetable was made."""
    later = set()
    for stop_id in trip.stops[pos + 1 :]:
        found = schedule.stop_by_id(system, stop_id)
        if found is not None:
            later.add(found.index)
    if not later:
        return None, True
    last = schedule.stop_by_id(system, trip.stops[-1])
    best, best_key, best_boards = None, None, True
    own = 0  # the most of them a pattern of its route holds
    for platform in platforms:
        for p_index, at in schedule.at_stop.get(platform.index, ()):
            pattern = schedule.patterns[p_index]
            if pattern.system != system:
                continue
            overlap = len(later.intersection(pattern.stops[at + 1 :]))
            if overlap == 0:
                continue
            boards = pattern.boards_at(at)
            named = route is not None and pattern.route == route
            own = max(own, overlap if named else 0)
            ends = last is not None and pattern.stops[-1] == last.index
            key = (overlap, named, boards, ends, len(pattern.stops))
            if best_key is None or key > best_key:
                best, best_key, best_boards = pattern, key, boards
    if route is not None and own < len(later) * ROUTE_FITS:
        # Not a way of its line from here, as on a detour or where its last stop has moved: then at
        # least a stop of its line, or on to its line's stops.
        def serves(stop: int) -> bool:
            return any(
                (p := schedule.patterns[p_index]).system == system and p.route == route
                for p_index, _at in schedule.at_stop.get(stop, ())
            )

        here = schedule.stop_by_id(system, trip.stops[pos])
        if not (here is not None and serves(here.index)) and (
            sum(map(serves, later)) < len(later) * ROUTE_FITS
        ):
            return None, False
    return best, best_boards


def system_arrivals(
    schedule,
    system: transit.System,
    platforms,
    reading: Index,
    now: float,
    shared: bool = False,
) -> list[Arrival]:
    """One system's next arrivals at the card's platforms, by line and way. In a feed `shared`
    with other systems, a trip whose route is not this system's is another's, not one to name by
    its stops."""
    route_names = dict(system.route_ids)
    # Only the platforms where some bus lets riders on: elsewhere none is one to board.
    ids = {i for p in platforms if schedule.serves(p.index, True) for i in p.ids}
    found: Times = {}
    waiting: Times = {}
    for stop_id in ids:
        for when, number, pos in reading.at_stop.get(stop_id, ()):
            if not now - PAST_S <= when <= now + AHEAD_MIN * 60:
                continue
            trip = reading.trip(number)
            named = route_names.get(trip.route_id) if trip.route_id else None
            if shared and trip.route_id and named is None:
                continue
            pattern, boards = _pattern_for(schedule, system.index, platforms, trip, pos, named)
            if not boards:
                continue
            if pattern is None and pos == len(trip.stops) - 1 and len(trip.stops) > 1:
                continue  # the trip ends here
            route = named or (pattern.route if pattern is not None else None)
            if route is None:
                continue
            toward = schedule.stops[pattern.stops[-1]].name if pattern is not None else None
            # A trip with no train yet (live_pack.Trip.assigned) is only the timetable's time.
            times = (found if trip.assigned else waiting).setdefault((route, toward), [])
            if when not in times:
                times.append(when)
    return listed(system, found, waiting, now)


def board_arrivals(
    schedule, system: transit.System, platforms, board, now: float, kind: str
) -> list[Arrival]:
    """As `system_arrivals`, from an agency's own JSON (core.live_readers); a train whose own
    prediction is stale is left out."""
    found: Times = {}
    waiting: Times = {}
    for call in live_readers.READERS[kind].calls(schedule, system, platforms, board):
        if now - PAST_S <= call.at <= now + AHEAD_MIN * 60 and not stale(call.made, now):
            times = (found if call.live else waiting).setdefault((call.route, call.toward), [])
            if call.at not in times:
                times.append(call.at)
    return listed(system, found, waiting, now)


def joined(system: transit.System, answers: list[list[Arrival]]) -> list[Arrival]:
    """One system's arrivals from each of its addresses, as one list, with no live time that would
    hide an earlier train. The card drops the timetable's row for a line and way said live, so a
    way is said live only up to its first departure with nothing live to say (`Arrival.waiting`),
    and not at all where that one is first: its timetable row then stays. A frequent line's row
    ("every 8 min") is the whole line's and goes with any live time of it, so there a way that
    must keep its row keeps the line's."""
    found: Times = {}
    waiting: Times = {}
    for arrival in (a for answer in answers for a in answer):
        key = (arrival.route, arrival.toward)
        times = found.setdefault(key, [])
        times.extend(at for at in arrival.at if at not in times)
        if arrival.waiting is not None:
            waiting.setdefault(key, []).append(arrival.waiting)
    out, scheduled = [], set()
    for arrival in listed(system, found, waiting):
        first = arrival.waiting
        at = tuple(at for at in arrival.at if first is None or at <= first)
        if at:
            out.append(replace(arrival, at=at))
        else:
            scheduled.add(arrival.route)
    if system.mode in transit.FREQUENT_MODES:
        out = [a for a in out if a.route not in scheduled]
    return out


def listed(
    system: transit.System, found: Times, waiting: Times | None = None, now: float = 0
) -> list[Arrival]:
    """The next `SHOWN` of each line and way, in the system's order of its lines, and its soonest
    departure in `waiting` from `now` on (the timetable's row says none that is past)."""
    firsts = {
        way: min(ahead)
        for way, times in (waiting or {}).items()
        if (ahead := [at for at in times if at >= now])
    }
    out = []
    for route, toward in dict.fromkeys((*found, *firsts)):
        way = (route, toward)
        at = tuple(sorted(found.get(way, ()))[:SHOWN])
        if at or way in firsts:
            out.append(Arrival(system, route, toward, at, "", firsts.get(way)))
    order = {name: i for i, (_rid, name) in enumerate(system.route_ids)}
    out.sort(
        key=lambda a: (order.get(a.route, len(order)), a.route, a.at[0] if a.at else a.waiting)
    )
    return out


def addresses(config: FeedConfig, platforms) -> list[FeedConfig]:
    """What a card at `platforms` reads of a system: each of its addresses, as a config of its own.
    One asked by station carries the station in its query, which no log line or error repeats."""
    reader = live_readers.READERS.get(config.kind)
    if reader is not None and reader.query is not None:
        return [replace(config, url=f"{config.url}?{reader.query(platforms)}", urls=())]
    return [replace(config, url=url, urls=()) for url in config.addresses]


def arrivals(
    schedule,
    point,
    bus: bool = False,
    now: float | None = None,
    feeds_client: Feeds | None = None,
    configs: dict[str, FeedConfig] | None = None,
    ferry: bool = False,
) -> list[Arrival]:
    """The live arrivals at a card's stops (`transit.card_stops`), each system that has a feed,
    its key and a prediction there; [] where none. Feeds are read at once, within `BUDGET_S`."""
    feeds_client = client if feeds_client is None else feeds_client
    configs = feeds() if configs is None else configs
    now = time.time() if now is None else now
    wanted = []
    for system_index, platforms in transit.card_stops(schedule, point, bus, ferry).items():
        system = schedule.systems[system_index]
        config = configs.get(system.id)
        if config is None or not available(config) or not any(p.ids for p in platforms):
            continue
        if config.public_ids != system.public_ids:
            # A timetable built before systems.json said which: its ids are other stops' numbers.
            continue
        wanted.append((system, platforms, config))
    if not wanted:
        return []
    # A thread for each address this card asks for (not a pool shared by every card, where one slow
    # server held the others' places); each fetch ends within its own `DOWNLOAD_S`.
    asked = [(w, one) for w in wanted for one in addresses(w[2], w[1])]
    pool = ThreadPoolExecutor(max_workers=len(asked), thread_name_prefix="live-arrivals")
    try:
        futures = [(w, one, pool.submit(_in_pool, feeds_client, one)) for w, one in asked]
        wait_for([f for _w, _one, f in futures], timeout=BUDGET_S)
    finally:
        pool.shutdown(wait=False, cancel_futures=True)
    urls = [url for c in configs.values() for url in c.addresses]
    answers: dict[str, list[list[Arrival]]] = {}
    for (system, platforms, config), one, future in futures:
        if not future.done():
            continue
        try:
            reading = future.result(timeout=0)
            # Each address by its own age: a stale one is left out, never joined as fresh.
            if reading is None or stale(reading.timestamp, now):
                continue
            if isinstance(reading, live_readers.Board):
                here = board_arrivals(schedule, system, platforms, reading, now, config.kind)
            else:
                # (An address asked by station, whose own is not the configured one, is a `Board`.)
                shared = urls.count(one.url) > 1
                here = system_arrivals(schedule, system, platforms, reading, now, shared)
        except Exception as error:  # noqa: BLE001 - one system's failure leaves the others
            logger.warning("live arrivals: %s: %s", config.system, type(error).__name__)
            continue
        answers.setdefault(system.id, []).append(here)
    out: list[Arrival] = []
    for system, _platforms, config in wanted:
        for found in joined(system, answers.get(system.id, [])):
            out.append(replace(found, credit=config.credit, rider_terms=config.rider_terms))
    return out


def minutes(at: int, now: float) -> int:
    return max(0, int((at - now) // 60))


def clock(at: int) -> str:
    """An epoch time as the station's clock (`zones.here`): "5:42 pm"."""
    local = datetime.fromtimestamp(at, UTC).astimezone(zones.here())
    suffix = "am" if local.hour < 12 else "pm"
    return f"{(local.hour % 12) or 12}:{local.minute:02d} {suffix}"


def as_out(arrival: Arrival, now: float) -> dict:
    """The API's form of an arrival (core.api LiveArrivalOut)."""
    return {
        "system": arrival.system.name,
        "mode": arrival.system.mode,
        "line": arrival.route,
        "toward": arrival.toward,
        "at": list(arrival.at),
        "minutes": [minutes(a, now) for a in arrival.at],
        "times": [clock(a) for a in arrival.at],
        "color": arrival.system.color(arrival.route),
        "credit": arrival.credit,
        "rider_terms": arrival.rider_terms or None,
    }
