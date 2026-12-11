"""Riders' reports of snow and ice, kept and read (`routemaker.winter_reports` holds the rules;
`core.models.WinterReport` the rows; the owner, 2026-12-06).

A report is a spot, a day and a level. Nothing here takes or keeps an account or a time of day,
and the spot is rounded to five places (about 3 ft).

The owner, 2026-12-09, on one rider tapping twice to make a report "agreed": "let's do a once
per session anonymized token to mark a device, similar to shared rides." The page makes a
random token when it opens, keeps it in memory only, and sends it with each report. A row
keeps `mark`: a digest of the token and the row's own key (`_mark`), never the token. A report
from the same page at the same spot on the same day changes that row and adds none.
"""

from __future__ import annotations

import hashlib
import math
import re
import uuid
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


# The most rows one spot, day and level keeps: the first report and one that agrees with it
# (`rules.agreed`); more say nothing new.
SAME_MAX = 2


# A page's token as it is taken: 32 hex digits (`frontend/src/lib/rideWinter.ts`). Anything
# else is read as no token.
TOKEN = re.compile(r"[0-9a-f]{32}")


def token_of(value: object) -> str | None:
    """A sent token where it is one, else None."""
    return value if isinstance(value, str) and TOKEN.fullmatch(value) else None


def _mark(token: str, key: object) -> str:
    """What a row keeps of the page that sent it: a digest of the page's token and the row's
    own key, so it says nothing without the token and no two rows share one."""
    return hashlib.sha256(f"{token}:{key}".encode()).hexdigest()[:32]


def record(
    lon: float, lat: float, level: int, day: date | None = None, token: str | None = None
) -> dict:
    """A rider's report. Levels 1 to 5 are kept, at most SAME_MAX a spot, a day and a level, so
    a second report agrees with the first (`rules.agreed`). A report with the `token` of a page
    that already reported this spot today changes that row's level and adds no row, so one
    rider tapping twice does not agree with themselves; without a token a second report may
    still be the same rider's. 0 clears the current reports near it and keeps no row of its
    own."""
    day = day or report_log.today()
    lon, lat = round(float(lon), PLACES), round(float(lat), PLACES)
    if level == rules.CLEAR:
        found = _live_near(lon, lat, day)
        WinterReport.objects.filter(pk__in=[r.pk for r in found]).update(cleared=day)
        return {"saved": True, "cleared": len(found)}
    here = [
        r
        for r in _live_near(lon, lat, day)
        if r.day == day and rules._metres(lon, lat, r.lon, r.lat) <= rules.SPOT_M
    ]
    if token:
        mine = [r for r in here if r.mark and r.mark == _mark(token, r.pk)]
        if mine:
            WinterReport.objects.filter(pk__in=[r.pk for r in mine]).exclude(level=level).update(
                level=level
            )
            return {"saved": True, "cleared": 0}
    if sum(r.level == level for r in here) >= SAME_MAX:
        return {"saved": True, "cleared": 0}
    key = uuid.uuid4()
    WinterReport.objects.create(
        id=key, lon=lon, lat=lat, day=day, level=level, mark=_mark(token, key) if token else ""
    )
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
# The farthest a target widens it, degrees (about 14 mi): wider, the 2,000 newest reports a
# read keeps could be far from the route.
BOX_PAD_MAX_DEG = 0.2


def _points_box(points: list, reach_m: float = 0.0) -> tuple[float, float, float, float]:
    """The points' box, BOX_PAD_DEG past them, or half `reach_m` (a loop's or target's whole
    length: how far it may stray from its points) where that is farther (review 2026-12-06: a
    long loop from one start read only the reports within 3.5 mi of it)."""
    lons = [float(p[0]) for p in points]
    lats = [float(p[1]) for p in points]
    pad = max(BOX_PAD_DEG, min(reach_m / 2.0 / 111_195.0, BOX_PAD_MAX_DEG))
    return min(lons) - pad, min(lats) - pad, max(lons) + pad, max(lats) + pad


def within(points: list, day: date | None = None, reach_m: float = 0.0) -> list[rules.Report]:
    """Every report of the last two winters inside the points' box (a little past it), for a
    plan to weigh (`routemaker.winter_reports.weigh`). At most 2,000, the newest first."""
    if not points:
        return []
    day = day or report_log.today()
    w, s, e, n = _points_box(points, reach_m)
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
