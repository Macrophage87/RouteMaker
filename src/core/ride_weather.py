"""The hour-by-hour weather at a few points along a route, for the ride weather sheet.

Stephen, 2026-12-03: "some sort of weather popup that would show and respond to the current issues
at hand. For instance, if it's hot out, what's the WBGT going to be soon, for cold, look at
windchill and that effect. Rain potential etc." The page ranks the issues (lib/rideWeather.ts);
this module only fetches the numbers it needs, by the hour, from yesterday to two days ahead, so
the sheet's "Leaving" time can move without asking again.

- **Open-Meteo** (`/v1/forecast`, the service core.weather already asks for rain; data CC BY 4.0,
  free for non-commercial apps): air temperature, dew point, wind and gusts and their direction,
  rain amount and chance, snow depth, the WMO weather code (thunder, freezing rain) and
  visibility, and the reference evapotranspiration (FAO-56 ET0: how fast open ground dries). The
  past day comes too (`past_days=1`): rain or melt before a freeze is what makes ice, and rain
  that has not yet dried leaves puddles and soft dirt trails (Stephen 2026-12-05: "rain over the
  last 24 hours or so matters, for fenders and of going on natural trails").
- **NWS gridpoint forecast** (api.weather.gov `/points` then `/gridpoints`): the Wet Bulb Globe
  Temperature (NDFD, 2.5 km, 7 days; Open-Meteo has none) and the chance of thunder. The heat line
  is left out where the NWS does not answer, never estimated from air temperature alone.

Privacy is core.weather's: points arrive in a POST body, are rounded to 0.01 degree before anything
is asked, answers are kept in memory by rounded cell for `KEEP_S` seconds and nothing is written.
"""

from __future__ import annotations

import json
import logging
import threading
import time
import urllib.parse
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

from . import weather

logger = logging.getLogger(__name__)

FORECAST_URL = weather.RAIN_URL
POINTS_URL = "https://api.weather.gov/points"
# The hours asked of Open-Meteo, as the page reads them (names kept short in the answer).
HOURLY = {
    "temperature_2m": "temp_f",
    "dew_point_2m": "dew_f",
    "wind_speed_10m": "wind_mph",
    "wind_gusts_10m": "gust_mph",
    "wind_direction_10m": "wind_from",
    # Not `precipitation`, which counts snow as water too; showers are added to it (parse_forecast).
    "rain": "rain_in",
    "showers": "showers_in",
    "precipitation_probability": "rain_pct",
    "snow_depth": "snow_in",
    # New snow in the hour, inches (with `precipitation_unit` inch): the ice card says how much
    # fell in the last day (the owner, 2026-12-07: "there's been x inches of snow in the last 24h").
    "snowfall": "snowfall_in",
    "weather_code": "code",
    "visibility": "vis_mi",
    "et0_fao_evapotranspiration": "et_in",
}
# Open-Meteo gives snow depth and visibility in feet when asked for imperial units.
FEET_TO = {"snow_in": 12.0, "vis_mi": 1 / 5280}
# Decimal places kept; an hour's drying is a few thousandths of an inch, and rain and showers are
# rounded once added.
PLACES = {"et_in": 3, "rain_in": 3, "showers_in": 3}
FORECAST_DAYS = 3
# The NWS's grid fields kept, by the page's names; NWS answers in degrees Celsius and percent.
GRID_FIELDS = {"wetBulbGlobeTemperature": "wbgt_f", "probabilityOfThunder": "thunder_pct"}
MAX_GRID_POINTS = 6

Fetch = Callable[[str, float], bytes]
Cell = tuple[float, float]


def _hour_values(series: object, hours: Sequence[int], field: str) -> list[float | None]:
    """An NWS grid series ({validTime: "start/PTnH", value}) spread over the given unix hours."""
    out: list[float | None] = [None] * len(hours)
    values = series.get("values") if isinstance(series, dict) else None
    if not isinstance(values, list):
        return out
    index = {h: i for i, h in enumerate(hours)}
    for item in values:
        if not isinstance(item, dict) or not isinstance(item.get("value"), int | float):
            continue
        start_text, _, length = str(item.get("validTime", "")).partition("/")
        start = weather._when(start_text)
        span = _duration_hours(length)
        if start is None or span is None:
            continue
        value = float(item["value"])
        if field == "wbgt_f":
            value = round(value * 9 / 5 + 32, 1)
        for k in range(span):
            at = int((start + timedelta(hours=k)).timestamp())
            if at in index:
                out[index[at]] = value
    return out


def _duration_hours(text: str) -> int | None:
    """Hours in an ISO 8601 duration such as "PT1H", "P1DT6H"."""
    if not text.startswith("P"):
        return None
    days, _, rest = text[1:].partition("T")
    total = 0
    try:
        if days:
            total += int(days.rstrip("D")) * 24
        if rest:
            total += int(rest.rstrip("H"))
    except ValueError:
        return None
    return total if 0 < total <= 24 * 8 else None


def parse_forecast(doc: object, count: int) -> list[dict]:
    """Open-Meteo's hourly answer for `count` cells, in the page's names and units."""
    docs = doc if isinstance(doc, list) else [doc]
    if len(docs) != count:
        raise weather.Unavailable("answer for the wrong number of points")
    out = []
    for one in docs:
        block = one.get("hourly") if isinstance(one, dict) else None
        times = block.get("time") if isinstance(block, dict) else None
        if not isinstance(times, list) or not times:
            raise weather.Unavailable("no hourly forecast")
        cell = {"time": [int(t) for t in times if isinstance(t, int | float)]}
        if len(cell["time"]) != len(times):
            raise weather.Unavailable("hours without a time")
        for name, short in HOURLY.items():
            raw = block.get(name)
            raw = raw if isinstance(raw, list) and len(raw) == len(times) else [None] * len(times)
            scale = FEET_TO.get(short, 1.0)
            cell[short] = [
                round(v * scale, PLACES.get(short, 2))
                if isinstance(v, int | float) and not isinstance(v, bool)
                else None
                for v in raw
            ]
        showers = cell.pop("showers_in")
        cell["rain_in"] = [
            None if r is None and s is None else round((r or 0.0) + (s or 0.0), 2)
            for r, s in zip(cell["rain_in"], showers, strict=True)
        ]
        out.append(cell)
    return out


class Hours:
    """The hourly check, with its per-cell memory (`weather.KEEP_S`). One per process."""

    def __init__(
        self,
        fetch: Fetch = weather.http_get,
        clock: Callable[[], float] = time.time,
        later: Callable[[float, Callable[[], None]], None] | None = None,
    ):
        self.fetch = fetch
        self.clock = clock
        # A sweep drops what is `KEEP_S` old even when no other check comes (core.weather's).
        self.later = later or weather._daemon_timer
        self._sweep_due = False
        self._lock = threading.Lock()
        self._forecast: dict[Cell, tuple[float, dict]] = {}
        self._grid: dict[Cell, tuple[float, dict | None]] = {}
        self._down_until = {"forecast": 0.0, "grid": 0.0}

    def _sweep(self) -> None:
        with self._lock:
            self._sweep_due = False
            now = self.clock()
            self._prune(now)
            kept = [at for at, _ in [*self._forecast.values(), *self._grid.values()]]
            if kept:
                self._schedule(max(0.0, min(kept) + weather.KEEP_S - now))

    def _schedule(self, delay: float = weather.KEEP_S) -> None:
        """A sweep in `delay` seconds, unless one is due (called with the lock held)."""
        if not self._sweep_due:
            self._sweep_due = True
            self.later(delay, self._sweep)

    def _prune(self, now: float) -> None:
        for kept in (self._forecast, self._grid):
            for key in [k for k, (at, _) in kept.items() if now - at >= weather.KEEP_S]:
                del kept[key]

    def _forecast_at(self, cells: list[Cell]) -> list[dict]:
        query = urllib.parse.urlencode(
            {
                "latitude": ",".join(f"{lat:.2f}" for lat, _ in cells),
                "longitude": ",".join(f"{lon:.2f}" for _, lon in cells),
                "hourly": ",".join(HOURLY),
                "past_days": 1,
                "forecast_days": FORECAST_DAYS,
                "temperature_unit": "fahrenheit",
                "wind_speed_unit": "mph",
                "precipitation_unit": "inch",
                "timeformat": "unixtime",
            }
        )
        doc = json.loads(self.fetch(f"{FORECAST_URL}?{query}", weather.TIMEOUT_S))
        return parse_forecast(doc, len(cells))

    def _grid_at(self, at: Cell) -> dict:
        """The NWS grid's own series for a cell: {field: raw series}."""
        lat, lon = at
        where = json.loads(self.fetch(f"{POINTS_URL}/{lat:.2f},{lon:.2f}", weather.TIMEOUT_S))
        props = where.get("properties") if isinstance(where, dict) else None
        url = props.get("forecastGridData") if isinstance(props, dict) else None
        if not isinstance(url, str) or not url.startswith("https://api.weather.gov/gridpoints/"):
            raise weather.Unavailable("no grid for the point")
        grid = json.loads(self.fetch(url, weather.TIMEOUT_S))
        gprops = grid.get("properties") if isinstance(grid, dict) else None
        if not isinstance(gprops, dict):
            raise weather.Unavailable("no grid data")
        return {field: gprops.get(field) for field in GRID_FIELDS}

    def _try(self, what: str, run: Callable[[], object]) -> object | None:
        try:
            return run()
        except (weather.Unavailable, ValueError, TypeError, AttributeError) as error:
            logger.warning("Ride weather: %s did not answer: %s", what, type(error).__name__)
            return None

    def check(self, points: Sequence[tuple[float, float]]) -> dict:
        """Each point's cell, and each cell's hours: {"cells": [...], "at": [cell index per point],
        "unchecked": ["forecast" | "wbgt"]}."""
        now = self.clock()
        at = [weather.cell(lon, lat) for lon, lat in points]
        unique = list(dict.fromkeys(at))
        with self._lock:
            self._prune(now)
            forecast = {c: self._forecast[c][1] for c in unique if c in self._forecast}
            grid = {c: self._grid[c][1] for c in unique if c in self._grid}
            forecast_down = now < self._down_until["forecast"]
            grid_down = now < self._down_until["grid"]
        need = [] if forecast_down else [c for c in unique if c not in forecast]
        # The NWS grid is 2.5 km and changes slowly along a route: a few cells, spread out.
        grid_cells = unique[:: max(1, -(-len(unique) // MAX_GRID_POINTS))]
        need_grid = [] if grid_down else [c for c in grid_cells if c not in grid]
        if need or need_grid:
            # Every grid cell at once (at most MAX_GRID_POINTS), so a slow NWS holds the request
            # for one pair of timeouts, not one per batch (v0.34.0 review).
            with ThreadPoolExecutor(max_workers=len(need_grid) + 1) as pool:
                job = (
                    pool.submit(self._try, "the forecast", lambda: self._forecast_at(need))
                    if need
                    else None
                )
                grids = list(
                    pool.map(
                        lambda c: self._try("the NWS grid", lambda: self._grid_at(c)), need_grid
                    )
                )
                fresh = job.result() if job else None
            with self._lock:
                if need and fresh is None:
                    self._down_until["forecast"] = now + weather.DOWN_S
                for c, one in zip(need, fresh or [], strict=False):
                    forecast[c] = one
                    self._forecast[c] = (now, one)
                # Any grid cell that did not answer: the NWS is left alone for DOWN_S, as a slow
                # NWS would otherwise hold each route's request again (v0.34.0 review).
                if need_grid and any(g is None for g in grids):
                    self._down_until["grid"] = now + weather.DOWN_S
                for c, g in zip(need_grid, grids, strict=True):
                    if g is not None:
                        grid[c] = g
                        self._grid[c] = (now, g)
                if self._forecast or self._grid:
                    self._schedule()
        unchecked = []
        if any(c not in forecast for c in unique):
            unchecked.append("forecast")
        cells = []
        for c in unique:
            one = dict(forecast.get(c) or {"time": []})
            # The nearest grid asked stands for a cell between them.
            near = min(grid, key=lambda g: abs(g[0] - c[0]) + abs(g[1] - c[1]), default=None)
            series = grid.get(near) if near is not None else None
            for field, short in GRID_FIELDS.items():
                one[short] = (
                    _hour_values(series.get(field), one["time"], short)
                    if series
                    else [None] * len(one["time"])
                )
            cells.append(one)
        if not grid:
            unchecked.append("wbgt")
        return {
            "cells": cells,
            "at": [unique.index(c) for c in at],
            "checked": round(now),
            "unchecked": unchecked,
        }


_shared: Hours | None = None


def shared() -> Hours:
    global _shared
    if _shared is None:
        _shared = Hours()
    return _shared


def points_problem(points: object) -> str | None:
    """Why the points cannot be used, or None: up to `weather.MAX_POINTS` of [lon, lat]."""
    if not isinstance(points, list) or not 1 <= len(points) <= weather.MAX_POINTS:
        return f"points is a list of 1 to {weather.MAX_POINTS} [lon, lat]."
    for p in points:
        if (
            not isinstance(p, list)
            or len(p) != 2
            or not all(isinstance(v, int | float) and not isinstance(v, bool) for v in p)
            or not (-180 <= p[0] <= 180 and -90 <= p[1] <= 90)
        ):
            return "Each point is [lon, lat]."
    return None
