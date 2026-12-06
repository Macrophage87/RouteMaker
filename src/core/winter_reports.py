"""Riders' reports of snow and ice, kept and read (`routemaker.winter_reports` holds the rules;
`core.models.WinterReport` the rows; the owner, 2026-12-06).

A report is a spot, a day and a level. Nothing here takes or keeps an account or a time of day,
and the spot is rounded to five places (about 3 ft).
"""

from __future__ import annotations

import math
from datetime import date, timedelta

from routemaker import winter_reports as rules

from . import report_log
from .models import WinterReport

PLACES = 5


def _box(lon: float, lat: float, metres: float) -> tuple[float, float, float, float]:
    dlat = metres / 111_195.0
    dlon = dlat / max(math.cos(math.radians(lat)), 0.1)
    return lon - dlon, lat - dlat, lon + dlon, lat + dlat


def _live_near(lon: float, lat: float, day: date):
    """The current, uncleared reports within CLEAR_M of a point."""
    w, s, e, n = _box(lon, lat, rules.CLEAR_M)
    rows = WinterReport.objects.filter(
        cleared__isnull=True,
        day__gte=day - timedelta(days=rules.CURRENT_DAYS),
        lon__gte=w,
        lon__lte=e,
        lat__gte=s,
        lat__lte=n,
    )
    return [r for r in rows if rules._metres(lon, lat, r.lon, r.lat) <= rules.CLEAR_M]


def near_level(lon: float, lat: float, day: date | None = None) -> int | None:
    """The worst current report near a point, which a 0 there would clear; None with none."""
    found = _live_near(lon, lat, day or report_log.today())
    return max((r.level for r in found), default=None)


# How long the server remembers that a client just reported near a spot, seconds: its second
# press there is the same rider, not a second report agreeing (`rules.SINGLE_MAX_S`). Kept
# in memory only, as a keyed digest, and never past two minutes (the privacy rule).
REPEAT_S = 120


def _repeat(client: str | None, lon: float, lat: float) -> bool:
    """Whether this client reported near this spot in the last REPEAT_S; marks it so."""
    if not client:
        return False
    from django.core.cache import caches

    key = f"winter-sent:{client}:{round(lon, 3)}:{round(lat, 3)}"
    return not caches["default"].add(key, 1, REPEAT_S)


def record(
    lon: float, lat: float, level: int, day: date | None = None, client: str | None = None
) -> dict:
    """A rider's report. Levels 1 to 5 are kept, each a row, so a second rider's report
    agrees with the first (`rules.agreed`); the same client's again near the same spot within
    REPEAT_S, or the same spot, day and level with no client, adds nothing. 0 clears the
    current reports near it and keeps no row of its own."""
    day = day or report_log.today()
    lon, lat = round(float(lon), PLACES), round(float(lat), PLACES)
    if level == rules.CLEAR:
        found = _live_near(lon, lat, day)
        WinterReport.objects.filter(pk__in=[r.pk for r in found]).update(cleared=day)
        return {"saved": True, "cleared": len(found)}
    if _repeat(client, lon, lat):
        return {"saved": True, "cleared": 0}
    if client is None:
        same = [r for r in _live_near(lon, lat, day) if r.day == day and r.level == level]
        if any(rules._metres(lon, lat, r.lon, r.lat) <= rules.SPOT_M for r in same):
            return {"saved": True, "cleared": 0}
    WinterReport.objects.create(lon=lon, lat=lat, day=day, level=level)
    return {"saved": True, "cleared": 0}


# The map's marks (`shown`): the most one answer carries, and the widest box asked, degrees.
SHOWN_MAX = 500
SHOWN_SPAN_DEG = 3.0
# A spot goes out to every rider a place coarser than it is kept (about 36 ft, 11 m).
SHOWN_PLACES = 4


def shown(west: float, south: float, east: float, north: float, day: date | None = None) -> list:
    """The current, uncleared reports inside a box, for the map (the owner, 2026-12-06: "The
    community snow reports should show up on the map too"): each a spot, its level and its
    age in days, the worst first, one a spot and a day. A box wider than SHOWN_SPAN_DEG is
    narrowed about its middle."""
    day = day or report_log.today()
    if east - west > SHOWN_SPAN_DEG:
        west, east = (west + east - SHOWN_SPAN_DEG) / 2, (west + east + SHOWN_SPAN_DEG) / 2
    if north - south > SHOWN_SPAN_DEG:
        south, north = (south + north - SHOWN_SPAN_DEG) / 2, (south + north + SHOWN_SPAN_DEG) / 2
    rows = WinterReport.objects.filter(
        cleared__isnull=True,
        day__gte=day - timedelta(days=rules.CURRENT_DAYS),
        day__lte=day,
        lon__gte=west,
        lon__lte=east,
        lat__gte=south,
        lat__lte=north,
    ).order_by("-level", "-day")[:SHOWN_MAX]
    return [
        {
            "lon": round(r.lon, SHOWN_PLACES),
            "lat": round(r.lat, SHOWN_PLACES),
            "level": r.level,
            "days_ago": (day - r.day).days,
        }
        for r in rows
    ]


# How far past the plan's points their box reaches, degrees (about 3.5 mi, 5.5 km).
BOX_PAD_DEG = 0.05


def _points_box(points: list) -> tuple[float, float, float, float]:
    lons = [float(p[0]) for p in points]
    lats = [float(p[1]) for p in points]
    pad = BOX_PAD_DEG
    return min(lons) - pad, min(lats) - pad, max(lons) + pad, max(lats) + pad


def within(points: list, day: date | None = None) -> list[rules.Report]:
    """Every report of the last two winters inside the points' box (a little past it), for a
    plan to weigh (`routemaker.winter_reports.weigh`). At most 2,000, the newest first."""
    if not points:
        return []
    day = day or report_log.today()
    w, s, e, n = _points_box(points)
    rows = WinterReport.objects.filter(
        day__gte=day - timedelta(days=rules.MEMORY_DAYS),
        lon__gte=w,
        lon__lte=e,
        lat__gte=s,
        lat__lte=n,
    ).order_by("-day")[:2000]
    return [
        rules.Report(
            r.lon, r.lat, r.level, (day - r.day).days, r.cleared is not None, r.cleared == r.day
        )
        for r in rows
    ]


def fresh_within(points: list, day: date | None = None) -> list[rules.Report]:
    """The uncleared reports from today and yesterday (`rules.FRESH_DAYS`) inside the points'
    box, for the level they read by themselves (`rules.level_from`): few rows, by the day's
    index, on every bike plan."""
    if not points:
        return []
    day = day or report_log.today()
    w, s, e, n = _points_box(points)
    rows = WinterReport.objects.filter(
        cleared__isnull=True,
        day__gte=day - timedelta(days=rules.FRESH_DAYS),
        day__lte=day,
        lon__gte=w,
        lon__lte=e,
        lat__gte=s,
        lat__lte=n,
    ).order_by("-level", "-day")[:500]
    return [rules.Report(r.lon, r.lat, r.level, (day - r.day).days, False, False) for r in rows]


def stamp(fresh_only: bool = False, day: date | None = None) -> str:
    """What changes when a report is added or cleared: part of a cached plan's key. A plan not
    asked for ice reads only the fresh reports (`fresh_within`), so its key counts only those,
    by the day's index, and a report anywhere older does not clear it."""
    from django.db.models import Count, Max

    rows = WinterReport.objects.all()
    if fresh_only:
        day = day or report_log.today()
        rows = rows.filter(day__gte=day - timedelta(days=rules.FRESH_DAYS))
    found = rows.aggregate(n=Count("id"), day=Max("day"), cleared=Count("cleared"))
    return f"{found['n']}:{found['day']}:{found['cleared']}"


def prune(day: date | None = None) -> int:
    """Deletes the reports no plan reads any more (older than `rules.MEMORY_DAYS`, two winters):
    the nightly task's (`config.procrastinate.nightly_backup`). The number deleted."""
    day = day or report_log.today()
    deleted, _ = WinterReport.objects.filter(
        day__lt=day - timedelta(days=rules.MEMORY_DAYS)
    ).delete()
    return deleted
