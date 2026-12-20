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
- `credit`: the words its live times carry ("Data: Pittsburgh Regional Transit").

Limits: a feed is fetched only while a card is open (each card's request), at most once every
`CACHE_TTL_S` (30 s) per feed in each API worker (one fetch shared by the requests that wait for
it), each fetch within `TIMEOUT_S` and `MAX_BYTES`, the whole lookup within `BUDGET_S`; a failed
fetch is not tried again for `FAILURE_PAUSE_S`. Only the hosts of the configured URLs are
fetched (`allowed_hosts`), over HTTPS, and a redirect off that host is refused. What is kept is
the feed's predictions alone, replaced each fetch: never the stop asked for, nor who asked, and
nothing is logged of a lookup but a feed's failure (by system).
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
from concurrent.futures import TimeoutError as FutureTimeout
from dataclasses import dataclass
from datetime import UTC, datetime
from functools import lru_cache
from pathlib import Path

from . import gtfs_rt, transit

logger = logging.getLogger(__name__)

SYSTEMS_PATH = Path(__file__).resolve().parent / "transitdata" / "systems.json"

CACHE_TTL_S = 30.0
FAILURE_PAUSE_S = 30.0
TIMEOUT_S = 3.0
BUDGET_S = 3.5
MAX_BYTES = 8_000_000
USER_AGENT = "RouteMaker-transit-live"
# An arrival this far past (seconds) is still "arriving"; one further ahead (minutes) is left out.
PAST_S = 60
AHEAD_MIN = 90
# Arrivals shown per line and way.
SHOWN = 3

Fetch = Callable[[str, dict, float], bytes]


class Unavailable(Exception):
    """A feed could not be read."""


@dataclass(frozen=True)
class FeedConfig:
    system: str  # systems.json id
    url: str
    credit: str
    key_env: str = ""
    key_header: str = ""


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
        )
    return out


def allowed_hosts(configs: dict[str, FeedConfig] | None = None) -> frozenset[str]:
    """The hosts of the configured feeds: the only ones ever fetched."""
    configs = feeds() if configs is None else configs
    return frozenset(urllib.parse.urlsplit(c.url).hostname or "" for c in configs.values()) - {""}


def key_for(config: FeedConfig) -> str:
    """The feed's key from the host's environment (or settings), "" where none is set."""
    if not config.key_env:
        return ""
    from django.conf import settings

    value = getattr(settings, config.key_env, "") or os.environ.get(config.key_env, "")
    return str(value).strip()


def available(config: FeedConfig) -> bool:
    """A feed with no key to need, or its key set."""
    return not config.key_env or bool(key_for(config))


def _allowed(url: str, hosts: frozenset[str]) -> bool:
    parts = urllib.parse.urlsplit(url)
    return parts.scheme == "https" and (parts.hostname or "") in hosts


class _SameHostOnly(urllib.request.HTTPRedirectHandler):
    def __init__(self, hosts: frozenset[str]) -> None:
        super().__init__()
        self.hosts = hosts

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        old = urllib.parse.urlsplit(req.full_url).hostname
        if not _allowed(newurl, self.hosts) or urllib.parse.urlsplit(newurl).hostname != old:
            raise urllib.error.URLError("a redirect off the feed's host was refused")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def http_get(url: str, headers: dict, timeout: float, hosts: frozenset[str] | None = None) -> bytes:
    """GET one feed, its key (if any) in `headers`. Errors name the host only."""
    hosts = allowed_hosts() if hosts is None else hosts
    if not _allowed(url, hosts):
        raise Unavailable("not an allowed feed URL")
    host = urllib.parse.urlsplit(url).hostname
    opener = urllib.request.build_opener(_SameHostOnly(hosts))
    request = urllib.request.Request(
        url, headers={"Accept": "application/x-protobuf", "User-Agent": USER_AGENT, **headers}
    )
    try:
        with opener.open(request, timeout=timeout) as response:
            body = response.read(MAX_BYTES + 1)
    except urllib.error.HTTPError as error:
        raise Unavailable(f"{host}: HTTP {error.code}") from None
    except (
        TimeoutError,
        urllib.error.URLError,
        ConnectionError,
        OSError,
        http.client.HTTPException,
    ) as error:
        raise Unavailable(f"{host}: {type(error).__name__}") from None
    if len(body) > MAX_BYTES:
        raise Unavailable(f"{host}: larger than expected")
    return body


# --- One feed's predictions, by stop --------------------------------------------------------


@dataclass(frozen=True)
class Index:
    """A feed's predictions: per GTFS stop id, (time, trip number, the stop's place in its trip)."""

    trips: tuple[gtfs_rt.TripUpdate, ...]
    at_stop: dict[str, list[tuple[int, int, int]]]


def index(feed: gtfs_rt.Feed) -> Index:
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
    return Index(feed.trips, at_stop)


class Feeds:
    """Each feed's last reading, kept `CACHE_TTL_S`; one fetch at a time per feed."""

    def __init__(
        self,
        fetch: Fetch | None = None,
        clock: Callable[[], float] = time.monotonic,
        configs: Callable[[], dict[str, FeedConfig]] = feeds,
    ) -> None:
        self._fetch = fetch
        self._clock = clock
        self._configs = configs
        self._lock = threading.Lock()
        self._locks: dict[str, threading.Lock] = {}
        # url -> (when read, its index, or None for a failure)
        self._kept: dict[str, tuple[float, Index | None]] = {}

    def clear(self) -> None:
        with self._lock:
            self._kept.clear()

    def _fresh(self, url: str) -> tuple[bool, Index | None]:
        kept = self._kept.get(url)
        if kept is None:
            return False, None
        age = self._clock() - kept[0]
        ttl = CACHE_TTL_S if kept[1] is not None else FAILURE_PAUSE_S
        return age < ttl, kept[1]

    def reading(self, config: FeedConfig) -> Index | None:
        """The feed's predictions now (from the cache when fresh), or None."""
        if not available(config):
            return None
        fresh, value = self._fresh(config.url)
        if fresh:
            return value
        with self._lock:
            lock = self._locks.setdefault(config.url, threading.Lock())
        with lock:
            fresh, value = self._fresh(config.url)
            if fresh:
                return value
            value = None
            try:
                headers = {config.key_header: key_for(config)} if config.key_env else {}
                if self._fetch is not None:
                    body = self._fetch(config.url, headers, TIMEOUT_S)
                else:
                    hosts = allowed_hosts(self._configs())
                    body = http_get(config.url, headers, TIMEOUT_S, hosts)
                value = index(gtfs_rt.parse(body))
            except (Unavailable, gtfs_rt.BadFeed) as error:
                # The system and why, never the stop asked for, the key or who asked.
                logger.warning("live arrivals: %s: %s", config.system, error)
            self._kept[config.url] = (self._clock(), value)
            return value


client = Feeds()
_pool = ThreadPoolExecutor(max_workers=4, thread_name_prefix="live-arrivals")


# --- A card's arrivals -----------------------------------------------------------------------


def _pattern_for(schedule, system: int, platforms, trip: gtfs_rt.TripUpdate, pos: int, route):
    """The scheduled pattern through the card's stop that this trip runs: the one holding most of
    its later stops (by their GTFS ids), its route's first, then the longest. None where no
    pattern leaving here holds any of them (a feed that gives only the next stop): its way is
    then not said."""
    later = set()
    for stop in trip.stops[pos + 1 :]:
        found = schedule.stop_by_id(system, stop.stop_id)
        if found is not None:
            later.add(found.index)
    if not later:
        return None
    best, best_key = None, None
    for platform in platforms:
        for p_index, at in schedule.at_stop.get(platform.index, ()):
            pattern = schedule.patterns[p_index]
            if pattern.system != system:
                continue
            overlap = len(later.intersection(pattern.stops[at + 1 :]))
            if overlap == 0:
                continue
            key = (overlap, route is not None and pattern.route == route, len(pattern.stops))
            if best_key is None or key > best_key:
                best, best_key = pattern, key
    return best


def system_arrivals(
    schedule, system: transit.System, platforms, reading: Index, now: float
) -> list[Arrival]:
    """One system's next arrivals at the card's platforms, by line and way."""
    route_names = dict(system.route_ids)
    ids = {i for p in platforms for i in p.ids}
    found: dict[tuple[str, str | None], list[int]] = {}
    for stop_id in ids:
        for when, number, pos in reading.at_stop.get(stop_id, ()):
            if not now - PAST_S <= when <= now + AHEAD_MIN * 60:
                continue
            trip = reading.trips[number]
            named = route_names.get(trip.route_id) if trip.route_id else None
            pattern = _pattern_for(schedule, system.index, platforms, trip, pos, named)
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
    futures = [(w, _pool.submit(feeds_client.reading, w[2])) for w in wanted]
    deadline = time.monotonic() + BUDGET_S
    out: list[Arrival] = []
    for (system, platforms, config), future in futures:
        try:
            reading = future.result(timeout=max(0.0, deadline - time.monotonic()))
        except FutureTimeout:
            continue
        if reading is None:
            continue
        for found in system_arrivals(schedule, system, platforms, reading, now):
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
        "minutes": [minutes(a, now) for a in arrival.at],
        "times": [clock(a) for a in arrival.at],
        "color": arrival.system.color(arrival.route),
        "credit": arrival.credit,
    }
