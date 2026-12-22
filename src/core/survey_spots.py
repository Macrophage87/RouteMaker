"""Survey spots on the map, the answers riders give there, and each rider's count.

The owner, 2026-11-25: riders tap a highlighted stretch whose rating was a low-confidence call (or
pass one on a ride) and answer a few questions about it; "If you've put in the survey once, it
doesn't show up any more for that spot"; the count of spots filled in is for a Freezing Saddles
side prize, on the honor system: a spot counts when the rider says they were there today.

The spot list is `fixtures/survey/spots.json` (scripts/make_survey_spots.py; questions in
`routemaker.survey`). A spot's point is the middle of its `point_way` on the live map, read from
the live segment table once per map (the table's oid changes when a rebuild swaps it in).

What is kept:
- An answer (`SurveyAnswer`): the spot, the day, the answers (a time of day only as a range such
  as "AM rush", never the time). No account.
- A rider's count (`SurveyTally`): how many spots they answered and how many counted. No spot, no
  day, no ride, no point. Which spots a rider answered is kept on their device only
  (frontend/src/lib/surveySpots.ts), which leaves them off its map.
- One answer per spot per day (`SurveyAnswerCode`): a one-way code of the account and the spot,
  keyed with that day's random salt (`SurveyDaySalt`); a second answer the same day is refused.
  The code names neither, and codes and salts are deleted once their day is over (`prune`).
Answers are evidence for the next re-rate, never a rating by themselves.

Permit spots (the owner, 2026-12-14): a DDOT TOPS permit that allows closing the road is flagged,
never routed round, as most close nothing. One in force now that runs `PERMIT_MIN_DAYS` or more
in all becomes a spot for each block it names, with one question, "Is this road closed?" (Fully
open, Debris no delays, Open with delays, Fully closed; the owner, 2026-12-16: only Fully closed
is a Yes, the other three a No). They are
read from the closure feed's copy each time (`core.workzones.snapshot`), so they come and go with
the permits. An answer keeps no account, so one rider's Yes never closes a road by itself: an
instance admin's Yes enters a reviewer closure at once, through the permit's last day, with the
permit as its source; anyone else's Yes is a closure report for an admin to confirm
(`core.reviewed_closures.open_reports`). A No hides the spot on that rider's device; an admin's
No hides it for everyone for `PERMIT_NO_DAYS`. A spot with a reviewer closure on it is not shown.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import math
import secrets
import threading
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from functools import cache
from pathlib import Path

from django.conf import settings
from django.db import DatabaseError, IntegrityError, connection, transaction

from pipeline.schema import validate_schema_name
from routemaker import workzones as rules
from routemaker.survey import (
    QUESTIONS,
    ROAD_CLOSED,
    ROAD_CLOSED_OLD,
    ROAD_SHUT,
    TIME,
    WHEN,
    answer_problems,
)

logger = logging.getLogger(__name__)

SPOTS_FILE = Path(__file__).resolve().parents[2] / "fixtures" / "survey" / "spots.json"
METRES_PER_MILE = 1609.344
# The whole list fits one answer (about 6,000 points): the layer fetches it once.
MAX_IN_BOX = 10_000
MAX_NEAR = 50
MAX_RADIUS_MI = 15.0
#: The answer that makes a spot count toward the rider's total (the honor system).
COUNTS_WHEN = "today"


#: A road-closure permit becomes a spot when it runs this many days or more, start to end: our
#: default, unmeasured (most permits that may close a road are short and close nothing).
PERMIT_MIN_DAYS = 30
#: An admin's No hides a permit spot from everyone for this many days, then it may be asked again
#: (the work may start later): our default, unmeasured.
PERMIT_NO_DAYS = 14
#: A reviewer closure this near a permit spot's point is taken to be its closure: our default,
#: unmeasured.
PERMIT_CLOSURE_NEAR_M = 30.0
PERMIT_PREFIX = "permit-"


class Unavailable(Exception):
    """This host has no spot file, or no live map to place the spots on."""


@dataclass(frozen=True, slots=True)
class Spot:
    id: str
    road: str
    state: str
    county: str
    questions: tuple[str, ...]
    point_way: int
    level: tuple[float, float]


@cache
def spots() -> dict[str, Spot]:
    try:
        doc = json.loads(SPOTS_FILE.read_text())
    except FileNotFoundError as e:
        raise Unavailable("no survey spot file") from e
    return {
        s["id"]: Spot(
            id=s["id"],
            road=s["road"],
            state=s["state"],
            county=s["county"],
            questions=tuple(s["questions"]),
            point_way=int(s["point_way"]),
            level=(float(s["level"][0]), float(s["level"][1])),
        )
        for s in doc["spots"]
    }


_lock = threading.Lock()
_points: dict[str, tuple[int, dict[str, tuple[float, float]]]] = {}


def points() -> dict[str, tuple[float, float]]:
    """Each spot's (lon, lat) on the live map; a spot whose way is gone from the map is left out."""
    schema = validate_schema_name(settings.SEGMENT_SCHEMA_LIVE)
    with connection.cursor() as cursor:
        cursor.execute("SELECT to_regclass(%s)::oid", [f"{schema}.segment"])
        oid = cursor.fetchone()[0]
    if oid is None:
        raise Unavailable("no live map")
    known = _points.get(schema)
    if known is not None and known[0] == oid:
        return known[1]
    with _lock:
        by_way: dict[int, list[str]] = {}
        for s in spots().values():
            by_way.setdefault(s.point_way, []).append(s.id)
        with connection.cursor() as cursor:
            cursor.execute(
                f"""
                SELECT DISTINCT ON (osm_way_id) osm_way_id,
                       ST_X(ST_LineInterpolatePoint(geometry, 0.5)),
                       ST_Y(ST_LineInterpolatePoint(geometry, 0.5))
                FROM {schema}.segment
                WHERE osm_way_id = ANY(%s)
                ORDER BY osm_way_id, ST_Length(geometry::geography) DESC
                """,
                [list(by_way)],
            )
            found = {
                spot_id: (float(x), float(y))
                for way, x, y in cursor.fetchall()
                for spot_id in by_way[way]
            }
        _points[schema] = (oid, found)
        return found


def _metres(a: tuple[float, float], b: tuple[float, float]) -> float:
    lat = math.radians((a[1] + b[1]) / 2)
    dx = (a[0] - b[0]) * 111_320 * math.cos(lat)
    dy = (a[1] - b[1]) * 110_574
    return math.hypot(dx, dy)


def _out(s: Spot, p: tuple[float, float]) -> dict:
    return {
        "id": s.id,
        "road": s.road,
        "county": s.county,
        "lon": round(p[0], 6),
        "lat": round(p[1], 6),
        "level": list(s.level),
        "questions": list(s.questions),
    }


# --- Permit spots ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class PermitSpot:
    id: str
    permit: str
    road: str
    point: tuple[float, float]
    line: tuple[tuple[float, float], ...]
    end: datetime
    url: str


def _now() -> datetime:
    return datetime.now(UTC)


def _permit_zones(now: datetime) -> list[rules.Zone]:
    from . import workzones

    return list(workzones.snapshot(now).zones)


def _closure_lines(now: datetime) -> list[tuple[tuple[float, float], ...]]:
    from . import reviewed_closures

    return [z.line for z in reviewed_closures.zones(now)]


#: What an admin's open answer is kept as: every answer but "closed", and an older app's No (kept
#: as "no" before the four answers).
_OPEN_SAID = sorted({v for v, _ in ROAD_CLOSED.options if v != ROAD_SHUT} | {"no"})


def _held(today) -> set[str]:
    """The permit spots an admin said were open (any answer but "closed", or an older app's No) in
    the last `PERMIT_NO_DAYS` days."""
    from .models import SurveyAnswer

    return set(
        SurveyAnswer.objects.filter(
            spot_id__startswith=PERMIT_PREFIX,
            day__gt=today - timedelta(days=PERMIT_NO_DAYS),
            answers__road_closed__in=_OPEN_SAID,
            answers__reviewer="yes",
        ).values_list("spot_id", flat=True)
    )


def _near_line(point, line, metres: float) -> bool:
    if len(line) < 2:
        return False
    lat0 = point[1]
    p = rules._xy(point[0], point[1], lat0)
    xy = [rules._xy(a[0], a[1], lat0) for a in line]
    for a, b in zip(xy, xy[1:], strict=False):
        dx, dy = b[0] - a[0], b[1] - a[1]
        seg = dx * dx + dy * dy
        t = 0.0 if seg == 0 else max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / seg))
        if math.hypot(p[0] - a[0] - t * dx, p[1] - a[1] - t * dy) <= metres:
            return True
    return False


def _halfway(line) -> tuple[float, float]:
    """The point halfway along the line by length (a 2-point block's middle, not a corner)."""
    lat0 = line[0][1]
    xy = [rules._xy(p[0], p[1], lat0) for p in line]
    left = rules._length(xy) / 2
    for a, b in zip(xy, xy[1:], strict=False):
        step = math.dist(a, b)
        if step >= left and step > 0:
            f = left / step
            return rules._lonlat(a[0] + f * (b[0] - a[0]), a[1] + f * (b[1] - a[1]), lat0)
        left -= step
    return line[-1]


def permit_spots(now: datetime | None = None) -> dict[str, PermitSpot]:
    """The long road-closure permits in force now, as spots: DDOT's (source "dc", kind closed)
    running `PERMIT_MIN_DAYS` or more from their start, less those an admin said No to lately and
    those a reviewer closure already covers."""
    from . import report_log

    now = now or _now()
    blocks: dict[str, list[rules.Zone]] = {}
    for z in _permit_zones(now):
        if z.source != "dc" or z.kind != rules.CLOSED or z.end is None or len(z.line) < 2:
            continue
        # The permit's length, not the days left: a long permit stays a spot to its last day.
        if z.end - (z.start or now) < timedelta(days=PERMIT_MIN_DAYS) or not rules.active(z, now):
            continue
        blocks.setdefault(z.zone_id.removeprefix("dc-"), []).append(z)
    found: dict[str, PermitSpot] = {}
    for permit, zones in blocks.items():
        # A permit on several blocks (one zone id): each block its own spot, numbered in a
        # fixed order so an answer stays with its block.
        zones.sort(key=lambda z: z.line)
        for n, z in enumerate(zones, 1):
            spot_id = PERMIT_PREFIX + permit + (f"-{n}" if len(zones) > 1 else "")
            if len(spot_id) > 32 or spot_id in found:
                continue
            found[spot_id] = PermitSpot(
                id=spot_id,
                permit=permit,
                road=z.road or "Road",
                point=_halfway(z.line),
                line=z.line,
                end=z.end,
                url=z.url or "",
            )
    if not found:
        return found
    held = _held(report_log.today(now))
    closed = _closure_lines(now)
    return {
        i: s
        for i, s in found.items()
        if i not in held
        and not any(_near_line(s.point, line, PERMIT_CLOSURE_NEAR_M) for line in closed)
    }


def _permit_out(s: PermitSpot) -> dict:
    return {
        "id": s.id,
        "road": s.road,
        "county": "District of Columbia",
        "lon": round(s.point[0], 6),
        "lat": round(s.point[1], 6),
        "level": None,
        "questions": [ROAD_CLOSED.key],
        "permit": s.url or None,
        "permit_until": _last_day(s.end).isoformat(),
    }


def _last_day(end: datetime):
    from routemaker.ridetime import ZONE

    return (end - timedelta(seconds=1)).astimezone(ZONE).date()


def _permits_or_none() -> dict[str, PermitSpot] | None:
    """The permit spots, or None (logged) when the database could not be read."""
    try:
        return permit_spots()
    except DatabaseError:
        logger.warning("survey: the permit spots could not be read", exc_info=True)
        return None


def _everything() -> tuple[dict[str, tuple[float, float]], dict[str, PermitSpot]]:
    """The rated spots' points and the permit spots; Unavailable only when there are neither."""
    permits = _permits_or_none() or {}
    try:
        rated = points()
    except Unavailable:
        if not permits:
            raise
        rated = {}
    return rated, permits


def in_box(west: float, south: float, east: float, north: float, hide=frozenset()) -> list[dict]:
    """The spots in a map view as the layer draws them (id, road, point), leaving out `hide`."""
    rated, permits = _everything()
    table = spots() if rated else {}
    every = [(i, table[i].road, p) for i, p in rated.items()]
    every += [(i, s.road, s.point) for i, s in permits.items()]
    got = [
        {"id": i, "road": road, "lon": round(p[0], 6), "lat": round(p[1], 6)}
        for i, road, p in every
        if i not in hide and west <= p[0] <= east and south <= p[1] <= north
    ]
    got.sort(key=lambda s: s["id"])
    return got[:MAX_IN_BOX]


def near(lon: float, lat: float, miles: float, hide=frozenset()) -> list[dict]:
    """The spots within `miles` of a point, nearest first, at most `MAX_NEAR`, less `hide`."""
    rated, permits = _everything()
    table = spots() if rated else {}
    reach = min(miles, MAX_RADIUS_MI) * METRES_PER_MILE
    got = []
    every = [*rated.items(), *((i, s.point) for i, s in permits.items())]
    for i, p in every:
        if i in hide:
            continue
        d = _metres((lon, lat), p)
        if d <= reach:
            got.append((d, i, p))
    got.sort()
    return [
        {
            **(_permit_out(permits[i]) if i in permits else _out(table[i], p)),
            "away_mi": round(d / METRES_PER_MILE, 2),
        }
        for d, i, p in got[:MAX_NEAR]
    ]


def _q(q) -> dict:
    return {
        "key": q.key,
        "text": q.text,
        "options": [{"value": v, "label": label} for v, label in q.options],
    }


def known(spot_id: str) -> bool:
    """Whether the spot is one to answer now: a rated spot, or a permit spot shown now."""
    if spot_id.startswith(PERMIT_PREFIX):
        permits = _permits_or_none()
        if permits is None:
            raise Unavailable("the permit spots could not be read")
        return spot_id in permits
    return spot_id in spots()


def questions_for(spot_id: str) -> list[dict]:
    """The spot's questions as the card shows them: "When were you last here?", the time of day as
    a range, then the spot's own."""
    if spot_id.startswith(PERMIT_PREFIX):
        return [_q(ROAD_CLOSED)]
    s = spots()[spot_id]
    return [_q(q) for q in (WHEN, TIME, *(QUESTIONS[k] for k in s.questions))]


def mine(user) -> dict:
    """The rider's count: spots answered, and those that counted ("Today"). `done` stays an empty
    list for an older page that reads it: which spots were answered is kept on the device."""
    from .models import SurveyTally

    row = SurveyTally.objects.filter(user=user).first()
    answered, counted = (row.answered, row.counted) if row else (0, 0)
    return {"answered": answered, "count": counted, "done": []}


def _tally(user, counted: bool) -> None:
    """One more answered spot on the rider's count (and one more counted, when it counts)."""
    from django.db.models import F

    from .models import SurveyTally

    SurveyTally.objects.get_or_create(user=user)
    SurveyTally.objects.filter(user=user).update(
        answered=F("answered") + 1, counted=F("counted") + (1 if counted else 0)
    )


ANSWERED_TODAY = "you have already answered this spot today"


def prune(day: date | None = None) -> int:
    """Delete the one-answer-a-day codes and salts of days before `day` (today); how many codes.
    Run at every answer, and nightly by the backup task, so a quiet server drops them too."""
    from . import report_log
    from .models import SurveyAnswerCode, SurveyDaySalt

    day = day or report_log.today()
    deleted, _ = SurveyAnswerCode.objects.filter(day__lt=day).delete()
    SurveyDaySalt.objects.filter(day__lt=day).delete()
    return deleted


def answer_code(user, spot_id: str, day: date) -> str:
    """The one-way code for this account at this spot on this day: HMAC of the day's random salt
    over the two. It names neither, and once the day's salt is deleted it cannot be worked out."""
    from .models import SurveyDaySalt

    salt, _ = SurveyDaySalt.objects.get_or_create(
        day=day, defaults={"salt": secrets.token_hex(32)}
    )
    return hmac.new(
        bytes.fromhex(salt.salt), f"{user.pk}|{spot_id}".encode(), hashlib.sha256
    ).hexdigest()


def _once_today(user, spot_id: str, day: date) -> bool:
    """Note this account's answer at this spot today; False when it has answered it today
    already. Call inside a transaction, so a refused answer leaves nothing."""
    from .models import SurveyAnswerCode

    prune(day)
    try:
        with transaction.atomic():
            SurveyAnswerCode.objects.create(code=answer_code(user, spot_id, day), day=day)
    except IntegrityError:
        return False
    return True


def record(spot_id: str, answers: object, user, day) -> tuple[str | None, dict | None]:
    """Keep one rider's answers at a spot. (problem, None) when refused, else (None, mine(user)).

    One answer per spot per day (`_once_today`). The page keeps the spots its rider answered and
    does not offer one again; the account keeps only the count (`SurveyTally`).
    """
    from .models import SurveyAnswer

    if spot_id.startswith(PERMIT_PREFIX):
        return record_permit(spot_id, answers, user, day)
    table = spots()
    if spot_id not in table:
        return "no such survey spot", None
    if not isinstance(answers, dict) or not all(
        isinstance(k, str) and isinstance(v, str) for k, v in answers.items()
    ):
        return "answers must be an object of choices", None
    problems = answer_problems(table[spot_id].questions, answers)
    if problems:
        return "; ".join(problems), None
    with transaction.atomic():
        if not _once_today(user, spot_id, day):
            return ANSWERED_TODAY, None
        _tally(user, answers[WHEN.key] == COUNTS_WHEN)
    # Its own transaction and a random key; the count keeps no spot.
    with transaction.atomic():
        SurveyAnswer.objects.create(spot_id=spot_id, day=day, answers=answers)
    return None, mine(user)


def _road_way(point: tuple[float, float]) -> int | None:
    """The road way a permit spot is on: the road nearest its point, halfway along the permit's
    block, so the way running along the block rather than a cross street at its corner; within
    the permit placer's reach, roads only (as `DatabasePlacer.permit_line`)."""
    from .closure_sources import DatabasePlacer

    schema = validate_schema_name(settings.SEGMENT_SCHEMA_LIVE)
    with connection.cursor() as cursor:
        cursor.execute(
            f"""
            WITH spot AS (SELECT ST_SetSRID(ST_MakePoint(%s, %s), 4326) AS g)
            SELECT s.osm_way_id FROM spot, {schema}.segment AS s
            WHERE s.map_class = 'road'
              AND s.geometry && ST_Expand(spot.g, 0.0005)
              AND ST_DWithin(s.geometry::geography, spot.g::geography, %s)
            ORDER BY s.geometry <-> spot.g LIMIT 1
            """,
            [point[0], point[1], DatabasePlacer.SNAP_M],
        )
        row = cursor.fetchone()
    return None if row is None else int(row[0])


#: pg_advisory_xact_lock(key, way): one rider's report at a time on one road, so two Yes answers
#: at once do not both find no open report.
REPORT_LOCK = 0x52535052  # "RSPR"


def _report(s: PermitSpot) -> None:
    """A rider's Yes: a closure report on the permit's road for an admin to confirm, unless one is
    open there already. No account on it: the answer is anonymous. Called in a transaction."""
    from . import stress_edits, suggestions
    from .models import StressSuggestion
    from .signed_out_suggestions import CLOSED, REASONS

    way = _road_way(s.point)
    if way is None:
        return
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_advisory_xact_lock(%s, %s)", [REPORT_LOCK, way % 2**31])
    open_ = (StressSuggestion.Status.PENDING, StressSuggestion.Status.SENT)
    if StressSuggestion.objects.filter(
        kind=StressSuggestion.Kind.CLOSURE, osm_way_id=way, status__in=open_
    ).exists():
        return
    try:
        row, name = suggestions._road(way)
    except stress_edits.EditRefused:
        return
    tier = int(row[stress_edits.TIER_COLUMN])
    half = row.get(stress_edits.HALF_COLUMN) is True
    StressSuggestion.objects.create(
        kind=StressSuggestion.Kind.CLOSURE,
        osm_way_id=way,
        lat=float(s.point[1]),
        lon=float(s.point[0]),
        road_name=name or s.road,
        current_tier=tier,
        current_half=half,
        tier=tier,
        half=half,
        reasons=[CLOSED],
        reason=(
            f"{REASONS[CLOSED]}. A rider answered Fully closed at a survey spot:"
            f" DDOT permit {s.permit}"
            f" allows closing it through {_last_day(s.end).isoformat()}"
            + (f" ({s.url})" if s.url else "")
        ),
    )


def _close(user, s: PermitSpot) -> None:
    """An admin's Yes: a reviewer closure on the permit's block through its last day, or the
    furthest a closure may be entered ahead, whichever is sooner. It is not one of the admin's
    own `OPEN_PER_ACCOUNT`."""
    from routemaker.ridetime import ZONE

    from . import reviewed_closures

    furthest = (_now() + reviewed_closures.AHEAD_MAX).astimezone(ZONE).date() - timedelta(days=1)
    reviewed_closures.create(
        user,
        line=[[float(p[0]), float(p[1])] for p in s.line],
        reason=f"{reviewed_closures.PERMIT_REASON}{s.permit}, seen on the spot",
        end=min(_last_day(s.end), furthest).isoformat(),
        url=s.url,
    )


def record_permit(spot_id: str, answers: object, user, day) -> tuple[str | None, dict | None]:
    """One answer at a permit spot: {"road_closed": one of `ROAD_CLOSED`'s four}, or an older
    app's "yes" or "no", kept as "closed" or "open". Only "closed" is a Yes (a report, or an
    admin's closure); "open", "debris" and "delays" are a No. See the module's notes. The answer
    is `closed` when it closed the road (an admin's Yes)."""
    from . import reviewed_closures, stress_edits
    from .models import SurveyAnswer

    permits = _permits_or_none()
    if permits is None:
        raise Unavailable("the permit spots could not be read")
    s = permits.get(spot_id)
    if s is None:
        return "no such survey spot", None
    if not isinstance(answers, dict) or set(answers) != {ROAD_CLOSED.key}:
        return "road_closed: required, and nothing else", None
    said = answers[ROAD_CLOSED.key]
    # Not a string (a list or an object) is refused before any lookup: neither hashes.
    if not isinstance(said, str):
        return "road_closed: not one of the choices", None
    said = ROAD_CLOSED_OLD.get(said, said)
    if said not in {v for v, _ in ROAD_CLOSED.options}:
        return "road_closed: not one of the choices", None
    if not reviewed_closures.may_review(user):
        with transaction.atomic():
            if not _once_today(user, spot_id, day):
                return ANSWERED_TODAY, None
            _tally(user, False)
            SurveyAnswer.objects.create(spot_id=spot_id, day=day, answers={ROAD_CLOSED.key: said})
            if said == ROAD_SHUT:
                _report(s)
        return None, mine(user)
    if said == ROAD_SHUT:
        try:
            _close(user, s)
        except stress_edits.EditRefused as refused:
            return str(refused), None
    with transaction.atomic():
        SurveyAnswer.objects.create(
            spot_id=spot_id, day=day, answers={ROAD_CLOSED.key: said, "reviewer": "yes"}
        )
    return None, {**mine(user), "closed": said == ROAD_SHUT}
