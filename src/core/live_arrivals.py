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
- `credit`: the words its live times carry ("Data: Pittsburgh Regional Transit").

Limits: a feed is fetched only while a card is open (each card's request), at most once every
`CACHE_TTL_S` (30 s) per feed in each API worker; while one request refreshes it, the others
answer from its last good reading rather than wait. Each fetch is within `DOWNLOAD_S` from
connecting to its last byte (each socket read within `TIMEOUT_S`) and `MAX_BYTES`, the whole
lookup within `BUDGET_S`; a failed fetch (whatever its error) is not tried again for
`FAILURE_PAUSE_S`. A feed whose header time is more than `STALE_S` (3 min) old is not shown
live. Only the configured URLs' hosts and ports are fetched (`allowed_hosts`), over HTTPS, and a
redirect off that host is refused, as is any redirect of a POST. What is kept is the feed's
predictions alone, replaced each fetch: never the stop asked for, nor who asked, and nothing is
logged of a lookup but a feed's failure (by system): never a key, a password, a token or an
address holding one.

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
from dataclasses import dataclass
from datetime import UTC, datetime
from functools import lru_cache, partial
from pathlib import Path

from . import gtfs_rt, njt_token, transit

logger = logging.getLogger(__name__)

SYSTEMS_PATH = Path(__file__).resolve().parent / "transitdata" / "systems.json"

CACHE_TTL_S = 30.0
FAILURE_PAUSE_S = 30.0
# Each socket read, and the whole download (connecting to the last byte).
TIMEOUT_S = 3.0
DOWNLOAD_S = 3.0
BUDGET_S = 3.5
# A feed whose header says it was made longer ago than this is not shown live.
STALE_S = 180
CHUNK = 64 * 1024
MAX_BYTES = 8_000_000
USER_AGENT = "RouteMaker-transit-live"
# An arrival this far past (seconds) is still "now"; one further ahead (minutes) is left out.
PAST_S = 60
AHEAD_MIN = 90
# Arrivals shown per line and way.
SHOWN = 3

# (url, headers, timeout), and for a POST `form` and `download_s`: as `http_get`.
Fetch = Callable[..., bytes]


class Unavailable(Exception):
    """A feed could not be read."""


class Refused(Unavailable):
    """The host answered 401 or 403."""


@dataclass(frozen=True)
class FeedConfig:
    system: str  # systems.json id
    url: str
    credit: str
    key_env: str = ""
    key_header: str = ""
    key_param: str = ""
    login: str = ""  # core.njt_token.SERVICES


@dataclass(frozen=True)
class Arrival:
    system: transit.System
    route: str
    toward: str | None
    at: tuple[int, ...]  # epoch seconds, soonest first
    credit: str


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
    return frozenset(_host_port(c.url) for c in configs.values()) - {""}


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
        kind = Refused if error.code in (401, 403) else Unavailable
        raise kind(f"{host}: HTTP {error.code}") from None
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


@dataclass(frozen=True)
class Index:
    """A feed's predictions: per GTFS stop id, (time, trip number, the stop's place in its trip)."""

    trips: tuple[gtfs_rt.TripUpdate, ...]
    at_stop: dict[str, list[tuple[int, int, int]]]
    # When the feed was made (its header's time; when it was read where the header has none).
    timestamp: float | None = None

    def stale(self, now: float) -> bool:
        return self.timestamp is not None and self.timestamp < now - STALE_S


def index(feed: gtfs_rt.Feed, read_at: float | None = None) -> Index:
    at_stop: dict[str, list[tuple[int, int, int]]] = {}
    for number, trip in enumerate(feed.trips):
        if trip.canceled:
            continue
        for pos, stop in enumerate(trip.stops):
            # Boarding: a departure time first (an arrival where only that is given).
            when = stop.departure or stop.arrival
            if stop.skipped or not stop.stop_id or not when:
                continue
            at_stop.setdefault(stop.stop_id, []).append((when, number, pos))
    stamp = feed.timestamp if feed.timestamp else read_at
    return Index(feed.trips, at_stop, None if stamp is None else float(stamp))


class Feeds:
    """Each feed's last reading, kept `CACHE_TTL_S`; one fetch at a time per feed. While a
    fetch is in flight (or after one fails) the feed's last good reading is the answer; whether
    it is still fresh enough to show is the caller's to judge (`Index.stale`)."""

    def __init__(
        self,
        fetch: Fetch | None = None,
        clock: Callable[[], float] = time.monotonic,
        configs: Callable[[], dict[str, FeedConfig]] = feeds,
        wall: Callable[[], float] = time.time,
    ) -> None:
        self._fetch = fetch
        self._clock = clock
        self._wall = wall
        self._configs = configs
        self._lock = threading.Lock()
        self._locks: dict[str, threading.Lock] = {}
        # url -> (when last fetched, whether that fetch worked)
        self._tried: dict[str, tuple[float, bool]] = {}
        # url -> its last good reading
        self._good: dict[str, Index] = {}

    def clear(self) -> None:
        with self._lock:
            self._tried.clear()
            self._good.clear()

    def _fresh(self, url: str) -> bool:
        tried = self._tried.get(url)
        if tried is None:
            return False
        ttl = CACHE_TTL_S if tried[1] else FAILURE_PAUSE_S
        return self._clock() - tried[0] < ttl

    def reading(self, config: FeedConfig, wait_s: float = DOWNLOAD_S + 0.5) -> Index | None:
        """The feed's predictions now (its last good reading while fresh, or while another
        request refreshes it), or None. Waits at most `wait_s` for a fetch another request has
        in flight when there is no reading yet."""
        if not available(config):
            return None
        url = config.url
        if self._fresh(url):
            return self._good.get(url)
        with self._lock:
            lock = self._locks.setdefault(url, threading.Lock())
        if not lock.acquire(blocking=False):
            # Another request is fetching it: its last good reading, rather than wait.
            if url in self._good:
                return self._good[url]
            if not lock.acquire(timeout=wait_s):
                return None
        try:
            if self._fresh(url):
                return self._good.get(url)
            ok = False
            try:
                fetch = self._fetch or partial(http_get, hosts=allowed_hosts(self._configs()))
                if config.login:
                    feed = self._logged_in(config, fetch)
                else:
                    headers = {config.key_header: key_for(config)} if config.key_header else {}
                    feed = gtfs_rt.parse(fetch(request_url(config), headers, TIMEOUT_S))
                self._good[url] = index(feed, self._wall())
                ok = True
            except (Unavailable, njt_token.NoToken, gtfs_rt.BadFeed) as error:
                # The system and why, never the stop asked for, the key or who asked.
                logger.warning("live arrivals: %s: %s", config.system, error)
            except Exception as error:  # noqa: BLE001 - any failure is the timetable's times
                # Its type alone: an unexpected error's words could carry the URL or the key.
                logger.warning("live arrivals: %s: %s", config.system, type(error).__name__)
            self._tried[url] = (self._clock(), ok)
            return self._good.get(url)
        finally:
            lock.release()

    def _logged_in(self, config: FeedConfig, fetch: Fetch) -> gtfs_rt.Feed:
        """A feed behind a login (core.njt_token), the login and the feed within one `DOWNLOAD_S`:
        after a slow login the next request finds the token kept."""
        deadline = self._clock() + DOWNLOAD_S

        def post(url: str, form: dict, accept: str = "application/json") -> bytes:
            left = deadline - self._clock()
            if left <= 0:
                raise Unavailable("no time left after the login")
            return fetch(url, {"Accept": accept}, TIMEOUT_S, form=form, download_s=left)

        token = njt_token.token(config.login, post, self._wall)
        try:
            return gtfs_rt.parse(post(config.url, {"token": token}, "application/x-protobuf"))
        except (Refused, gtfs_rt.BadFeed):
            njt_token.refused(config.login, token)
            raise


client = Feeds()


def _in_pool(feeds_client: Feeds, config: FeedConfig) -> Index | None:
    """A feed's reading in a pool thread, whose own database connection (core.njt_token's) is
    closed after it."""
    from django.db import connections

    try:
        return feeds_client.reading(config)
    finally:
        connections.close_all()


# --- A card's arrivals -----------------------------------------------------------------------


def _pattern_for(schedule, system: int, platforms, trip: gtfs_rt.TripUpdate, pos: int, route):
    """The scheduled pattern through the card's stop that this trip runs: the one holding most of
    its later stops (by their GTFS ids), its route's first, then one that lets riders on here, then
    the longest; and whether that one lets riders on here. (None, True) where no
    pattern leaving here holds any of them (a feed that gives only the next stop): its way is
    then not said."""
    later = set()
    for stop in trip.stops[pos + 1 :]:
        found = schedule.stop_by_id(system, stop.stop_id)
        if found is not None:
            later.add(found.index)
    if not later:
        return None, True
    best, best_key, best_boards = None, None, True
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
            key = (overlap, named, boards, len(pattern.stops))
            if best_key is None or key > best_key:
                best, best_key, best_boards = pattern, key, boards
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
    found: dict[tuple[str, str | None], list[int]] = {}
    for stop_id in ids:
        for when, number, pos in reading.at_stop.get(stop_id, ()):
            if not now - PAST_S <= when <= now + AHEAD_MIN * 60:
                continue
            trip = reading.trips[number]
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
            times = found.setdefault((route, toward), [])
            if when not in times:
                times.append(when)
    out = []
    for (route, toward), times in found.items():
        out.append(Arrival(system, route, toward, tuple(sorted(times)[:SHOWN]), ""))
    order = {name: i for i, (_rid, name) in enumerate(system.route_ids)}
    out.sort(key=lambda a: (order.get(a.route, len(order)), a.route, a.at[0]))
    return out


def arrivals(
    schedule,
    point,
    bus: bool = False,
    now: float | None = None,
    feeds_client: Feeds | None = None,
    configs: dict[str, FeedConfig] | None = None,
) -> list[Arrival]:
    """The live arrivals at a card's stops (`transit.card_stops`), each system that has a feed,
    its key and a prediction there; [] where none. Feeds are read at once, within `BUDGET_S`."""
    feeds_client = client if feeds_client is None else feeds_client
    configs = feeds() if configs is None else configs
    now = time.time() if now is None else now
    wanted = []
    for system_index, platforms in transit.card_stops(schedule, point, bus).items():
        system = schedule.systems[system_index]
        config = configs.get(system.id)
        if config is None or not available(config) or not any(p.ids for p in platforms):
            continue
        wanted.append((system, platforms, config))
    if not wanted:
        return []
    # A thread for each feed this card asks for (not a pool shared by every card, where one slow
    # server held the others' places); each fetch ends within its own `DOWNLOAD_S`.
    pool = ThreadPoolExecutor(max_workers=len(wanted), thread_name_prefix="live-arrivals")
    try:
        futures = [(w, pool.submit(_in_pool, feeds_client, w[2])) for w in wanted]
        wait_for([f for _w, f in futures], timeout=BUDGET_S)
    finally:
        pool.shutdown(wait=False, cancel_futures=True)
    urls = [c.url for c in configs.values()]
    out: list[Arrival] = []
    for (system, platforms, config), future in futures:
        if not future.done():
            continue
        try:
            reading = future.result(timeout=0)
            if reading is None or reading.stale(now):
                continue
            shared = urls.count(config.url) > 1
            found_here = system_arrivals(schedule, system, platforms, reading, now, shared)
        except Exception as error:  # noqa: BLE001 - one system's failure leaves the others
            logger.warning("live arrivals: %s: %s", config.system, type(error).__name__)
            continue
        for found in found_here:
            out.append(Arrival(found.system, found.route, found.toward, found.at, config.credit))
    return out


def minutes(at: int, now: float) -> int:
    return max(0, int((at - now) // 60))


def clock(at: int) -> str:
    """An epoch time as the local clock: "5:42 pm"."""
    local = datetime.fromtimestamp(at, UTC).astimezone(transit.ZONE)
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
    }
