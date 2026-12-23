"""Tide times near a route, for the ride weather sheet.

Stephen, 2026-12-05: "Add tides, which matters for some rides close to the coast, but these are
minor." Low paths and roads by tidal water (the Mount Vernon Trail and Hains Point on the tidal
Potomac, Florida's bay and gulf shores) can flood around high tide.

- **NOAA CO-OPS** (api.tidesandcurrents.noaa.gov, US government work, public domain): the list of
  tide prediction stations (metadata API, about 3,500 stations, kept in memory for a day) and each
  station's predicted highs and lows (`product=predictions&interval=hilo`), from yesterday to three
  days ahead, kept in memory for `KEEP_S`.

A route gets the one station nearest any of its points, when that is within `NEAR_M` of the line
(OUR DEFAULT: tide stations sit at the shore, so a route that close runs by the water). NOAA is
asked only for a station's id, never for a place, so nothing of the route leaves the server.
"""

from __future__ import annotations

import json
import logging
import math
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout
from datetime import UTC, datetime, timedelta

from . import feed_sense, weather

logger = logging.getLogger(__name__)

STATIONS_URL = (
    "https://api.tidesandcurrents.noaa.gov/mdapi/prod/webapi/stations.json?type=tidepredictions"
)
PREDICTIONS_URL = "https://api.tidesandcurrents.noaa.gov/api/prod/datagetter"
# The station list is about 2 MB.
MAX_BYTES = 6_000_000
STATIONS_KEEP_S = 24 * 3600.0
KEEP_S = 6 * 3600.0
DOWN_S = 300.0
# A route this close to a tide station runs by tidal water (OUR DEFAULT, unmeasured).
NEAR_M = 1500.0
# How long a weather request waits for the tides: they are minor, so a slow NOAA never holds the
# sheet (OUR DEFAULT). The ask goes on in the background and its answer is kept for the next one.
WAIT_S = 3.0
# Yesterday to three days ahead, as core.ride_weather's hours, plus a day: an answer kept 6 hours
# still covers a ride left for two days ahead (v0.35.1 review).
RANGE_HOURS = 120

Fetch = Callable[[str, float], bytes]
Station = tuple[str, str, float, float]  # id, name, lat, lon


def http_get(url: str, timeout: float) -> bytes:
    """core.weather's, with room for the station list."""
    request = urllib.request.Request(
        url, headers={"Accept": "application/json", "User-Agent": weather.USER_AGENT}
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310
            body = response.read(MAX_BYTES + 1)
    except urllib.error.HTTPError as error:
        raise weather.Unavailable(f"HTTP {error.code}") from None
    except Exception as error:  # noqa: BLE001 - the type only: the text can repeat the URL
        raise weather.Unavailable(type(error).__name__) from None
    if len(body) > MAX_BYTES:
        raise weather.Unavailable("larger than expected")
    return body


def distance_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6_371_000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def parse_stations(doc: object) -> list[Station]:
    rows = doc.get("stations") if isinstance(doc, dict) else None
    out: list[Station] = []
    for row in rows if isinstance(rows, list) else []:
        if not isinstance(row, dict):
            continue
        sid, name, lat, lon = row.get("id"), row.get("name"), row.get("lat"), row.get("lng")
        if (
            isinstance(sid, str)
            and sid.isdigit()
            and isinstance(name, str)
            and isinstance(lat, int | float)
            and isinstance(lon, int | float)
        ):
            out.append((sid, name.strip(), float(lat), float(lon)))
    return out


def parse_predictions(doc: object) -> list[dict]:
    """[{"t": unix seconds, "high": bool}] from CO-OPS hilo predictions (GMT times)."""
    rows = doc.get("predictions") if isinstance(doc, dict) else None
    out = []
    for row in rows if isinstance(rows, list) else []:
        if not isinstance(row, dict) or row.get("type") not in ("H", "L"):
            continue
        try:
            at = datetime.strptime(str(row.get("t")), "%Y-%m-%d %H:%M").replace(tzinfo=UTC)
        except ValueError:
            continue
        out.append({"t": round(at.timestamp()), "high": row["type"] == "H"})
    return out


class Tides:
    """The station list and each station's highs and lows, kept in memory. One per process."""

    def __init__(self, fetch: Fetch = http_get, clock: Callable[[], float] = time.time):
        self.fetch = fetch
        self.clock = clock
        self._lock = threading.Lock()
        self._stations: tuple[float, list[Station]] | None = None
        self._events: dict[str, tuple[float, list[dict]]] = {}
        self._down_until = 0.0
        self._pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="tides")

    def _station_list(self, now: float) -> list[Station] | None:
        with self._lock:
            if self._stations and now - self._stations[0] < STATIONS_KEEP_S:
                return self._stations[1]
        doc = json.loads(self.fetch(STATIONS_URL, weather.TIMEOUT_S * 2))
        stations = parse_stations(doc)
        if not stations:
            raise weather.Unavailable("no stations")
        with self._lock:
            self._stations = (now, stations)
        return stations

    def _events_at(self, sid: str, now: float) -> list[dict]:
        with self._lock:
            kept = self._events.get(sid)
            if kept and now - kept[0] < KEEP_S:
                return kept[1]
        begin = (datetime.fromtimestamp(now, UTC) - timedelta(days=1)).strftime("%Y%m%d")
        query = urllib.parse.urlencode(
            {
                "product": "predictions",
                "datum": "MLLW",
                "station": sid,
                "begin_date": begin,
                "range": RANGE_HOURS,
                "interval": "hilo",
                "units": "english",
                "time_zone": "gmt",
                "format": "json",
                "application": "RouteMaker",
            }
        )
        document = json.loads(self.fetch(f"{PREDICTIONS_URL}?{query}", weather.TIMEOUT_S))
        feed_sense.rows(document, "predictions")
        events = parse_predictions(document)
        with self._lock:
            for key in [k for k, (at, _) in self._events.items() if now - at >= KEEP_S]:
                del self._events[key]
            self._events[sid] = (now, events)
        return events

    def near(self, points: Sequence[tuple[float, float]]) -> dict | None:
        """The nearest tide station within NEAR_M of the points ([lon, lat]) and its highs and
        lows: {"station": name, "at": point index, "events": [...]}; None where there is none or
        NOAA did not answer."""
        now = self.clock()
        if now < self._down_until or not points:
            return None
        try:
            stations = self._station_list(now)
            best: tuple[float, Station, int] | None = None
            for i, (lon, lat) in enumerate(points):
                for st in stations or []:
                    # A cheap box first: about 0.02 degree is 2 km.
                    if abs(st[2] - lat) > 0.02 or abs(st[3] - lon) > 0.03:
                        continue
                    d = distance_m(lat, lon, st[2], st[3])
                    if d <= NEAR_M and (best is None or d < best[0]):
                        best = (d, st, i)
            if best is None:
                return None
            _, (sid, name, _, _), i = best
            events = self._events_at(sid, now)
        except (weather.Unavailable, ValueError, TypeError, AttributeError) as error:
            logger.warning("Tides: NOAA did not answer: %s", type(error).__name__)
            self._down_until = now + DOWN_S
            return None
        return {"station": name, "at": i, "events": events} if events else None

    def near_soon(self, points: Sequence[tuple[float, float]], wait: float = WAIT_S) -> dict | None:
        """`near`, waiting at most `wait` seconds; None past it (the answer is kept for later)."""
        try:
            return self._pool.submit(self.near, list(points)).result(timeout=wait)
        except FutureTimeout:
            logger.warning("Tides: NOAA slow, left out of this answer")
            return None


# The page's shore samples: one about every 400 m of the line still to ride (lib/rideWeather.ts).
MAX_SHORE = 300


def shore_problem(shore: object) -> str | None:
    """Why the shore samples cannot be used, or None: up to MAX_SHORE of [lon, lat]."""
    if not isinstance(shore, list) or not 1 <= len(shore) <= MAX_SHORE:
        return f"shore is a list of 1 to {MAX_SHORE} [lon, lat]."
    for p in shore:
        if (
            not isinstance(p, list)
            or len(p) != 2
            or not all(isinstance(v, int | float) and not isinstance(v, bool) for v in p)
            or not (-180 <= p[0] <= 180 and -90 <= p[1] <= 90)
        ):
            return "each shore sample is [lon, lat]."
    return None


_shared: Tides | None = None


def shared() -> Tides:
    global _shared
    if _shared is None:
        _shared = Tides()
    return _shared
