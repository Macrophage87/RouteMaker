"""DC's plow feeds, read for plans for ice and held in memory (`routemaker.plowed` has the rules).

A plan never waits for them. `current()` answers what was last read (None before the first
read, between storms, or when DC's server does not answer) and, when that is older than
REFRESH_S, starts one read on a background thread; the next plan gets the new answer. So the
first plan for ice after a quiet spell is priced as before, and the plans after it read the
plows. Between storms one small query a REFRESH_S (DPW's storm events) is all that is asked;
the routes' lines and areas are read only while a storm counts, and kept a day.

Only DPW's and DDOT's own public map server is asked; nothing about a rider or a route is
sent. The plow routes' layer also carries crews' names and truck numbers: those fields are never
asked for.
"""

from __future__ import annotations

import hashlib
import json
import logging
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable

from routemaker import plowed as rules

logger = logging.getLogger(__name__)

USER_AGENT = "RouteMaker (https://github.com/Macrophage87/RouteMaker, 1)"
BASE = "https://maps2.dcgis.dc.gov/dcgis/rest/services"
# DPW's storm events and its routes' share done (the plow trucks' GPS, `routemaker.plowed`).
EVENTS_URL = f"{BASE}/DPW/SnowDashboardProduction/FeatureServer/3/query"
EVENT_FIELDS = "STORM_TYPE,MOBILIZATION_TYPE,EVENT_START,EVENT_END,STATUS"
DONE_URL = f"{BASE}/DPW/SnowDashboardProduction/FeatureServer/7/query"
# The routes: heavy plow and National Highway System streets as lines, light plow as areas.
HEAVY_URL = f"{BASE}/DPW/Hvplowrtes/MapServer/0/query"
NHS_URL = f"{BASE}/DPW/NHSplowrtes/MapServer/0/query"
LIGHT_URL = f"{BASE}/DPW/Ltplowrtes/MapServer/0/query"
# DDOT's inspectors' block readings.
BLOCKS_URL = f"{BASE}/DDOT/SnowData/FeatureServer/1/query"
TIMEOUT_S = 10.0
MAX_BYTES = 8_000_000
# How often the feeds are read again, seconds (DPW's completion table moves as trucks report).
REFRESH_S = 600.0
# How long the routes' lines and areas are kept, seconds: they change between seasons.
SHAPES_KEEP_S = 86_400.0
# The server answers at most this many rows a query, and no layer read here has more than
# 4,000: past MAX_PAGES a read is given up (a server that ignored the offset would loop).
PAGE = 1000
MAX_PAGES = 10
# A read that fails keeps the last good answer this long, seconds: one timeout mid-storm does
# not drop every plowed street (our default).
KEEP_GOOD_S = 3600.0
# Each layer's own row id, to page in a stable order.
ORDER = {
    EVENTS_URL: "OBJECTID",
    DONE_URL: "OBJECTID",
    HEAVY_URL: "OBJECTID",
    NHS_URL: "OBJECTID_12",
    LIGHT_URL: "OBJECTID",
    BLOCKS_URL: "OBJECTID",
}

Fetch = Callable[[str, float], bytes]


def http_get(url: str, timeout: float) -> bytes:
    request = urllib.request.Request(
        url, headers={"Accept": "application/json", "User-Agent": USER_AGENT}
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310
        body = response.read(MAX_BYTES + 1)
    if len(body) > MAX_BYTES:
        raise ValueError("larger than expected")
    return body


class Feed:
    """The held answer and its reads. One per process (`shared`)."""

    def __init__(self, fetch: Fetch = http_get, clock: Callable[[], float] = time.time):
        self.fetch = fetch
        self.clock = clock
        self._lock = threading.Lock()
        self._busy = False
        self._read_at = -1e18
        self._answer: rules.Plowed | None = None
        self._good_at = -1e18
        self._shapes: tuple[float, dict] | None = None

    def _rows(self, url: str, fields: str, where: str = "1=1", geometry: bool = False) -> list:
        out: list = []
        offset = 0
        for _page in range(MAX_PAGES):
            query = {
                "where": where,
                "outFields": fields,
                "orderByFields": ORDER[url],
                "returnGeometry": "true" if geometry else "false",
                "resultOffset": offset,
                "resultRecordCount": PAGE,
                "f": "json",
            }
            if geometry:
                query.update({"outSR": 4326, "geometryPrecision": 6})
            doc = json.loads(self.fetch(f"{url}?{urllib.parse.urlencode(query)}", TIMEOUT_S))
            if "error" in doc:
                raise ValueError("the server answered an error")
            features = doc.get("features") or []
            out.extend(features)
            if not doc.get("exceededTransferLimit") or not features:
                return out
            offset += len(features)
        raise ValueError("more pages than expected")

    def _shapes_now(self, now: float) -> dict:
        """The routes' lines and areas by route name, read once a day."""
        if self._shapes and now - self._shapes[0] < SHAPES_KEEP_S:
            return self._shapes[1]
        by_route: dict[str, list] = {}
        for url in (HEAVY_URL, NHS_URL):
            for f in self._rows(url, "ROUTEID", geometry=True):
                name = str((f.get("attributes") or {}).get("ROUTEID") or "").strip()
                for path in (f.get("geometry") or {}).get("paths") or []:
                    if name and len(path) >= 2:
                        by_route.setdefault(name, []).append(
                            ("line", tuple((float(x), float(y)) for x, y, *_ in path))
                        )
        for f in self._rows(LIGHT_URL, "SNOWAREA", geometry=True):
            area = (f.get("attributes") or {}).get("SNOWAREA")
            rings = (f.get("geometry") or {}).get("rings") or []
            if isinstance(area, (int, float)) and rings:
                by_route.setdefault(f"LP-{int(area)}", []).append(
                    ("area", tuple(tuple((float(x), float(y)) for x, y, *_ in r) for r in rings))
                )
        self._shapes = (now, by_route)
        return by_route

    def _read(self) -> rules.Plowed | None:
        now = self.clock()
        events = [f.get("attributes") or {} for f in self._rows(EVENTS_URL, EVENT_FIELDS)]
        if not rules.storm_live(events, now * 1000):
            return None
        rows = [
            f.get("attributes") or {}
            for f in self._rows(DONE_URL, "ROUTENAME,COMPLETIONPERCENTAGE")
        ]
        done = rules.done_routes(rows)
        partly, none = rules.routes_left(rows)
        shapes = self._shapes_now(now)
        lines = [s for name in done for kind, s in shapes.get(name, []) if kind == "line"]
        areas = [s for name in done for kind, s in shapes.get(name, []) if kind == "area"]

        def of(names, want):
            return tuple(s for name in names for kind, s in shapes.get(name, []) if kind == want)

        clear, snowy = self._blocks(now)
        shapes_at = self._shapes[0] if self._shapes else 0.0
        stamp = hashlib.sha256(
            json.dumps([sorted(done), sorted(clear), sorted(snowy), shapes_at]).encode()
        ).hexdigest()[:16]
        return rules.Plowed(
            lines=rules.Lines.of(lines),
            areas=rules.Areas.of(areas),
            clear_blocks=rules.Lines.of(clear),
            snowy_blocks=rules.Lines.of(snowy),
            stamp=stamp,
            plowed_lines=tuple(lines) + tuple(clear),
            plowed_areas=tuple(areas),
            snowy_lines=tuple(snowy),
            partial_lines=of(partly, "line"),
            partial_areas=of(partly, "area"),
            unplowed_lines=of(none, "line"),
            unplowed_areas=of(none, "area"),
        )

    def _blocks(self, now: float) -> tuple[list, list]:
        """DDOT's inspectors' blocks read in the last BLOCK_FRESH_H, (seen clear, seen not); none
        where the layer does not answer (the routes still count)."""
        # The layer's dates are UTC (ArcGIS stores them so); its server reads a TIMESTAMP as such.
        since = time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(now - rules.BLOCK_FRESH_H * 3600))
        clear: list = []
        snowy: list = []
        try:
            rows = self._rows(
                BLOCKS_URL,
                "SNOW_CONDITION,ICE_CONDITION",
                where=f"last_edited_date >= TIMESTAMP '{since}' AND "
                "(SNOW_CONDITION IS NOT NULL OR ICE_CONDITION IS NOT NULL)",
                geometry=True,
            )
        except Exception as error:  # noqa: BLE001 - the type only: the text can repeat the URL
            logger.warning("DDOT's snow block readings did not answer: %s", type(error).__name__)
            return [], []
        for f in rows:
            a = f.get("attributes") or {}
            seen = rules.block_clear(a.get("SNOW_CONDITION"), a.get("ICE_CONDITION"))
            for path in (f.get("geometry") or {}).get("paths") or []:
                line = tuple((float(x), float(y)) for x, y, *_ in path)
                if seen is True:
                    clear.append(line)
                elif seen is False:
                    snowy.append(line)
        return clear, snowy

    def refresh(self) -> None:
        """Read the feeds now; on a failure keep the last good answer up to KEEP_GOOD_S, then
        nothing (a plan is priced as before)."""
        try:
            answer = self._read()
            good = True
        except Exception as error:  # noqa: BLE001 - the type only: the text can repeat the URL
            logger.warning("DC's plow feeds did not answer: %s", type(error).__name__)
            answer, good = None, False
        with self._lock:
            now = self.clock()
            if good:
                self._answer, self._good_at = answer, now
            elif now - self._good_at > KEEP_GOOD_S:
                self._answer = None
            self._read_at = now
            self._busy = False

    def current(self, wait: bool = False) -> rules.Plowed | None:
        """What was last read, None where that is over KEEP_GOOD_S old (the first plan after a
        gap does not get a past storm's streets); starts a read when it is REFRESH_S old
        (`wait`: read now, for tests and scripts)."""
        with self._lock:
            stale = self.clock() - self._read_at >= REFRESH_S
            start = stale and not self._busy
            if start:
                self._busy = True
        if start:
            if wait:
                self.refresh()
            else:
                threading.Thread(target=self.refresh, daemon=True).start()
        with self._lock:
            return self._answer if self.clock() - self._good_at <= KEEP_GOOD_S else None


_shared: Feed | None = None


def shared() -> Feed:
    global _shared
    if _shared is None:
        _shared = Feed()
    return _shared


def current() -> rules.Plowed | None:
    """DC's plowed streets as last read, for a plan for ice; None when none count."""
    return shared().current()


def stamp() -> str:
    """The held answer's digest, for the route cache's key: "" when none count."""
    answer = current()
    return answer.stamp if answer is not None else ""
