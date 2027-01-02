"""Closures a RouteMaker reviewer entered or confirmed (v0.7.0 closures).

The feeds (`core.workzones`, `core.closure_sources`) cover Maryland's and Virginia's work zones and
DC's permits and advisories. What they miss - a trail closed for a bridge repair, a street a rider
found fenced off - a reviewer enters here, or confirms from a rider's report:

- **Who.** An instance admin, for now (review 2026-10-16: one club's reviewer would close roads
  map-wide). A guild reviewer role (`RoleMapping.Permission.REVIEWER`) is kept out behind
  `GUILD_REVIEWERS`, False; PLAN.md says when it may be turned on.
- **Entering.** The road panel's "Mark closed": the road piece or its whole named stretch
  (`stress_edits.named_stretch`), or a drawn line through the API, with a reason, start and end
  dates (the region's days: from the start of the first to the end of the last) and a source
  link. The ways' lines are kept as the segment table has them then (`ReviewedClosure.lines`).
  It is closed to people on foot too unless the reviewer says the sidewalk stays open
  (`on_foot` false; routing hunt 4, C4-1): the closures entered here are mostly trails, where
  there is no traffic but the people on them. Closed on foot by default (`_make`, `create`,
  `confirm_report` and a null row in `zones_of`) is Claude's default, not measured.
- **Reports.** A rider reports a closure through the existing short Suggest form, its "Closed"
  reason (`signed_out_suggestions.REASONS`): a `StressSuggestion` of kind `closure`, listed here
  for a reviewer (`open_reports`), never with the levels. Confirming makes the closure from the
  report's road piece; rejecting deletes the report.
- **Using.** `zones()` gives each closure not ended as `routemaker.workzones.Zone`s, source
  `reviewer` (credited "Confirmed by a RouteMaker reviewer"), kind closed: the snapshot adds them
  beside the feeds' (`core.workzones._load`), so the planner routes round them and the closure
  check and saved-route alerts name them exactly as a feed's.

- **Agent closures.** An agent that reads the park agencies' alerts every few hours enters a
  closure through the site's connector (`mcp/routemaker_mcp.py` mark_closed, the owner,
  2026-11-28: "an agent that would check things periodically") with `agent_key`, the alert it
  follows. An alert with no last day gets one day (`AGENT_DAYS`): the agent moves the last day
  on to the end of tomorrow (`extend`) at each check while the alert is still posted, and ends
  the closure when it is gone. So a tree down across a trail closes it for today's rides and
  tomorrow's at most, not for a ride planned a week out, however long the agency's page takes to
  clear. The worker's dated ones are kept at most `AGENT_AHEAD_DAYS` ahead. One live closure per
  key.

Every write is one audit row. A rider's report keeps no account (it comes from the short form);
the reviewer's account is on the row for the admin, never in what a rider reads.
"""

from __future__ import annotations

import json
import math
import re
from datetime import date, datetime, time, timedelta
from urllib.parse import urlparse

from django.db import connection, transaction
from django.utils import timezone

from routemaker import workzones as rules
from routemaker import zones as time_zones

from . import accounts, audit, road_names, stress_edits
from .models import AuditLogEntry, ReviewedClosure, StressSuggestion

SOURCE = "reviewer"
REASON_MAX = 500
URL_MAX = 500
# A drawn line: at most this many points and this long (6.2 mi).
LINE_MAX_POINTS = 200
LINE_MAX_M = 10_000.0
# The worker's longer line is cut into pieces of at most this (`pieces`): a little under the
# limit, as a piece is measured a segment at a time.
LINE_PIECE_M = LINE_MAX_M * 0.99
# At most this many closures in force at once, so the router's limits are not swamped by entries.
OPEN_MAX = 200
# At most this many in force at once entered by one account, not counting those an admin's Yes at
# a permit's survey spot entered (their reason starts `PERMIT_REASON`; core.survey_spots).
OPEN_PER_ACCOUNT = 20
PERMIT_REASON = "Closed under DDOT permit "
# Whether a guild reviewer role may review closures (off: instance admins only; PLAN.md).
GUILD_REVIEWERS = False
# At most this far ahead a closure may be entered to start or end (about two years).
AHEAD_MAX = timedelta(days=750)
# An agent closure with no last day lasts this many days, today counted, until the agent moves
# it on (`extend`): the owner, 2026-11-28, "downed trees usually last about a day, so it's
# important to people riding today, but maybe not a week into the future". 1 is our default,
# unmeasured.
AGENT_DAYS = 1
# One entered this late in the day runs through tomorrow too, so it does not lapse at midnight
# before the next check extends it: our default, unmeasured.
AGENT_LATE_HOURS = 3
# The worker's agent closure (`core.closure_agent`): its last day is at most this many days
# ahead, and it starts within them. A person's and an assistant's closures are not held to it. The
# agent reads its page every hour and moves the day on while the page still lists it, so a page
# that names a far day (or is wrong) holds a way for weeks, not years. A closure kept short of
# the agency's own last day reads "at least through" (`open_ended`). Our default, unmeasured.
AGENT_AHEAD_DAYS = 28
AGENT_KEY_MAX = 100
# The advisory lock that takes closure entries one at a time (`_make`).
ENTRY_LOCK = 0x52434C4F  # "RCLO"


# The worker's closure agent (`core.closure_agent`) acts as no account: the rows it writes have no
# `created_by`, their audit rows no actor. Only code can pass it; no request can.
class _Worker:
    is_authenticated = True
    is_active = True

    def __repr__(self) -> str:
        return "WORKER"


WORKER = _Worker()
# At most this many agent closures in force at once from the worker: our default, unmeasured.
WORKER_OPEN_MAX = 60


def _account(user):
    """The account a row and its audit row name: none for the worker."""
    return None if user is WORKER else user


class Forbidden(stress_edits.EditRefused):
    status = 403
    code = "not_reviewer"


class Conflict(stress_edits.EditRefused):
    status = 409
    code = "conflict"


def may_review(user) -> bool:
    """An active instance admin (and, with `GUILD_REVIEWERS`, a reviewer role in a usable
    server)."""
    if user is None or not getattr(user, "is_authenticated", False):
        return False
    if not getattr(user, "is_active", False):
        return False
    if getattr(user, "is_banned", False) or getattr(user, "is_deleted", False):
        return False
    if getattr(user, "is_instance_admin", False):
        return True
    return GUILD_REVIEWERS and bool(getattr(user, "_reviewer_guild_ids", frozenset()))


# --- What a reviewer sends ---------------------------------------------------------------


def _zone_info(line=None):
    """The zone a closure's days are read in: its own place's, by its line; with none, the
    service's (the agent's runs)."""
    return time_zones.zone_at(float(line[0][0]), float(line[0][1])) if line else time_zones.EASTERN


def _zone_of(closure_id: int):
    lines = ReviewedClosure.objects.filter(pk=closure_id).values_list("lines", flat=True).first()
    return _zone_info((lines or [None])[0])


def _day(value, field: str) -> date | None:
    if value in (None, ""):
        return None
    if not isinstance(value, str):
        raise stress_edits.Invalid("Give the date as YYYY-MM-DD.", field)
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise stress_edits.Invalid("Give the date as YYYY-MM-DD.", field) from None


def window(
    start_day, end_day, now: datetime | None = None, hours: str = "", zone=None
) -> tuple[datetime, datetime | None]:
    """The closure's window from its dates in the days of its place (`zone`): from the
    start of the first (today where none is given) to the end of the last (None: until a reviewer
    ends it). `hours` ("06:30-19:00") are a one-day closure's own, where the agency gives them."""
    now = now or timezone.now()
    zone = zone or _zone_info()
    first = _day(start_day, "start") or now.astimezone(zone).date()
    last = _day(end_day, "end")
    start = datetime.combine(first, time(0), zone)
    end = None if last is None else datetime.combine(last + timedelta(days=1), time(0), zone)
    if hours and first == last:
        opens, shuts = (time.fromisoformat(part) for part in hours.split("-"))
        start, end = datetime.combine(first, opens, zone), datetime.combine(last, shuts, zone)
    if end is not None and end <= start:
        raise stress_edits.Invalid("The last day is before the first.", "end")
    if end is not None and end <= now:
        raise stress_edits.Invalid("That closure is over already: the last day is past.", "end")
    if start > now + AHEAD_MAX or (end is not None and end > now + AHEAD_MAX):
        raise stress_edits.Invalid("A closure can be entered up to two years ahead.", "start")
    return start, end


def over(day: str, hours: str, line=None) -> bool:
    """Whether a one-day closure's hours (`window`) are past, where its `line` is."""
    shuts = time.fromisoformat(hours.split("-")[1])
    return datetime.combine(date.fromisoformat(day), shuts, _zone_info(line)) <= timezone.now()


def clean_reason(reason) -> str:
    reason = " ".join(str(reason or "").split())
    if not reason:
        raise stress_edits.Invalid("Say why it is closed, in a few words.", "reason")
    if len(reason) > REASON_MAX:
        raise stress_edits.Invalid(f"The reason is at most {REASON_MAX} characters.", "reason")
    return reason


def clean_url(url) -> str:
    url = str(url or "").strip()
    if not url:
        return ""
    parsed = urlparse(url)
    if len(url) > URL_MAX or parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise stress_edits.Invalid("The source link must be a web address (https://...).", "url")
    return url


def _metres(line) -> float:
    lat0 = line[0][1]
    points = [rules._xy(p[0], p[1], lat0) for p in line]
    return sum(math.dist(a, b) for a, b in zip(points, points[1:], strict=False))


def clean_line(line) -> list[list[float]]:
    """A drawn line: 2 to `LINE_MAX_POINTS` points, every one inside the map, at most
    `LINE_MAX_M` long."""
    if not isinstance(line, list) or not 2 <= len(line) <= LINE_MAX_POINTS:
        raise stress_edits.Invalid(
            f"A drawn closure is a line of 2 to {LINE_MAX_POINTS} points.", "line"
        )
    problem = accounts.line_problem(line)
    if problem:
        raise stress_edits.Invalid(problem, "line")
    out = [[float(p[0]), float(p[1])] for p in line]
    if not all(accounts._inside(lon, lat) for lon, lat in out):
        raise stress_edits.Invalid("The line runs outside the area this map covers.", "line")
    if _metres(out) > LINE_MAX_M:
        raise stress_edits.Invalid("A drawn closure is at most 6.2 mi (10 km) long.", "line")
    return out


def pieces(line: list) -> list[list]:
    """The worker's drawn line cut at its points into lines `clean_line` takes, end to end."""
    out: list[list] = [[line[0]]]
    metres = 0.0
    for a, b in zip(line, line[1:], strict=False):
        step = _metres([a, b])
        if len(out[-1]) > 1 and (metres + step > LINE_PIECE_M or len(out[-1]) >= LINE_MAX_POINTS):
            out.append([a])
            metres = 0.0
        out[-1].append(b)
        metres += step
    return out


def way_lines(way_ids: list[int]) -> list[list[list[float]]]:
    """Each way's line from the live segment table, in its pieces' order; NotFound for a way
    the table does not have."""
    schema = stress_edits.live_schema()
    lines = []
    with connection.cursor() as cursor:
        for way_id in way_ids:
            cursor.execute(
                f"SELECT ST_AsGeoJSON(geometry) FROM {schema}.segment "
                "WHERE osm_way_id = %s ORDER BY ordinal",
                [way_id],
            )
            line: list = []
            for (geometry,) in cursor.fetchall():
                coordinates = json.loads(geometry)["coordinates"]
                line.extend(coordinates[1:] if line else coordinates)
            if len(line) < 2:
                raise stress_edits.NotFound("That road is not in the data.")
            lines.append([[round(float(p[0]), 7), round(float(p[1]), 7)] for p in line])
    return lines


def clean_agent_key(value) -> str:
    """An agent closure's alert key: letters, digits and `:._-`, at most `AGENT_KEY_MAX`."""
    value = str(value or "").strip()
    if not value:
        return ""
    if len(value) > AGENT_KEY_MAX or not all(c.isalnum() or c in ":._-" for c in value):
        raise stress_edits.Invalid(
            f"The alert key is at most {AGENT_KEY_MAX} letters, digits and ':._-'.", "agent_key"
        )
    return value


def _ways(way_ids) -> list[int]:
    if not isinstance(way_ids, list) or not way_ids:
        raise stress_edits.Invalid("Choose the road that is closed.", "osm_way_ids")
    if len(way_ids) > stress_edits.MAX_STRETCH_WAYS:
        raise stress_edits.Invalid(
            f"A closure is at most {stress_edits.MAX_STRETCH_WAYS} road pieces.", "osm_way_ids"
        )
    if not all(isinstance(w, int) and not isinstance(w, bool) and w > 0 for w in way_ids):
        raise stress_edits.Invalid("A road piece is named by its OSM way id.", "osm_way_ids")
    return list(dict.fromkeys(way_ids))


# --- Entering, confirming, ending --------------------------------------------------------


def _forget() -> None:
    from . import workzones

    workzones.forget()


def _check(user, worker=True) -> None:
    if user is WORKER:
        if worker:
            return
        raise Forbidden("The agent only enters, extends and ends its own closures.")
    if not may_review(user):
        raise Forbidden("Only a RouteMaker reviewer can enter or confirm a closure.")


def _make(
    user,
    way_ids,
    line,
    reason,
    start,
    end,
    url,
    report=None,
    on_foot=True,
    agent_key="",
    winter=False,
    hours="",
) -> ReviewedClosure:
    # on_foot=True: closed on foot unless the reviewer says otherwise - Claude's default, not
    # measured (C4-1). `create` and `confirm_report` pass the same default on.
    reason = clean_reason(reason)
    url = clean_url(url)
    agent_key = clean_agent_key(agent_key)
    open_ended = bool(agent_key) and end in (None, "")
    if line is not None and way_ids:
        raise stress_edits.Invalid("Send the road pieces or a drawn line, not both.", "line")
    if line is not None:
        drawn = pieces(line) if user is WORKER else [line]
        ways, lines, road = [], [clean_line(piece) for piece in drawn], ""
    else:
        ways = _ways(way_ids)
        lines = way_lines(ways)
        road = road_names.name_of(stress_edits.live_schema(), ways[0])[:200]
    zone = _zone_info((lines or [None])[0])
    far = False
    if user is WORKER and not open_ended:
        soonest = timezone.now().astimezone(zone).date() + timedelta(AGENT_AHEAD_DAYS)
        if (_day(start, "start") or soonest) > soonest:
            raise stress_edits.Invalid(
                f"An agent closure starts within {AGENT_AHEAD_DAYS} days.", "start"
            )
        far = _day(end, "end") > soonest
    if open_ended:
        # No last day from the agency: `AGENT_DAYS` from the first day (today where later).
        local = timezone.now().astimezone(zone)
        today = local.date()
        first = max(_day(start, "start") or today, today)
        days = AGENT_DAYS - 1
        if first == today and local.hour >= 24 - AGENT_LATE_HOURS:
            days += 1
        end = (first + timedelta(days=days)).isoformat()
    if far:
        end, open_ended = soonest.isoformat(), True  # "at least through" it, moved on later
    begins, ends = window(start, end, hours=hours, zone=zone)
    now = timezone.now()
    with transaction.atomic():
        # One entry at a time: the counts below are not row locks, so two entries at once (the
        # worker and an assistant's mark_closed) could both pass them.
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_advisory_xact_lock(%s)", [ENTRY_LOCK])
        live = ReviewedClosure.objects.filter(ended_at__isnull=True).exclude(end__lte=now)
        if live.count() >= OPEN_MAX:
            raise Conflict(f"{OPEN_MAX} closures are in force already. End one first.")
        if agent_key and live.filter(agent_key=agent_key).exists():
            raise Conflict("A closure for that alert is in force already: extend it instead.")
        if user is WORKER:
            if live.filter(created_by__isnull=True).exclude(agent_key="").count() >= (
                WORKER_OPEN_MAX
            ):
                raise Conflict(f"The agent has {WORKER_OPEN_MAX} closures in force already.")
        elif (
            not reason.startswith(PERMIT_REASON)
            and live.filter(created_by=user).exclude(reason__startswith=PERMIT_REASON).count()
            >= OPEN_PER_ACCOUNT
        ):
            raise Conflict(
                f"You have {OPEN_PER_ACCOUNT} closures in force or to come. End one first."
            )
        return ReviewedClosure.objects.create(
            created_by=_account(user),
            osm_way_ids=ways,
            lines=lines,
            road=road,
            reason=reason,
            start=begins,
            end=ends,
            source_url=url,
            report=report,
            on_foot=bool(on_foot),
            agent_key=agent_key,
            open_ended=open_ended,
            winter=bool(winter),
        )


def create(
    user,
    way_ids=None,
    reason="",
    start=None,
    end=None,
    url="",
    line=None,
    on_foot=True,
    agent_key="",
    winter=False,
    hours="",
) -> ReviewedClosure:
    """A closure a reviewer enters (an agent's with `agent_key`). `hours`: `window`'s, the worker's
    alone. Raises EditRefused."""
    _check(user)
    closure = _make(
        user,
        way_ids,
        line,
        reason,
        start,
        end,
        url,
        on_foot=on_foot,
        agent_key=agent_key,
        winter=winter,
        hours=hours,
    )
    audit.record(
        _account(user), "closure_enter", "reviewed_closure", closure.pk,
        AuditLogEntry.Outcome.ALLOWED,
    )  # fmt: skip
    _forget()
    return closure


def _open_report(report_id: int) -> StressSuggestion:
    report = (
        StressSuggestion.objects.select_for_update()
        .filter(pk=report_id, kind=StressSuggestion.Kind.CLOSURE)
        .first()
    )
    if report is None:
        raise stress_edits.NotFound("That closure report is not there.")
    if report.status not in (StressSuggestion.Status.PENDING, StressSuggestion.Status.SENT):
        raise Conflict(f"That report was {report.get_status_display().lower()} already.")
    return report


def confirm_report(
    user, report_id: int, reason="", start=None, end=None, url="", on_foot=True
) -> ReviewedClosure:
    """Confirm a rider's report: the closure on its road piece, and the report approved."""
    _check(user, worker=False)
    with transaction.atomic():
        report = _open_report(report_id)
        closure = _make(
            user,
            [report.osm_way_id],
            None,
            reason or fixed_words(report),
            start,
            end,
            url,
            report,
            on_foot,
        )
        report.status = StressSuggestion.Status.APPROVED
        report.decided_at = timezone.now()
        report.decided_by = user
        report.save(update_fields=["status", "decided_at", "decided_by"])
    audit.record(
        user, "closure_confirm", "reviewed_closure", closure.pk, AuditLogEntry.Outcome.ALLOWED,
        detail=f"report {report.pk}",
    )  # fmt: skip
    _forget()
    return closure


def reject_report(user, report_id: int) -> StressSuggestion:
    _check(user, worker=False)
    with transaction.atomic():
        report = _open_report(report_id)
        report.status = StressSuggestion.Status.DELETED
        report.decided_at = timezone.now()
        report.decided_by = user
        report.save(update_fields=["status", "decided_at", "decided_by"])
    audit.record(
        user, "closure_reject", "stress_suggestion", report.pk, AuditLogEntry.Outcome.ALLOWED
    )
    return report


def end_now(user, closure_id: int) -> ReviewedClosure:
    """End a closure at once: it leaves routing within a minute (the snapshot's read)."""
    _check(user)
    with transaction.atomic():
        closure = ReviewedClosure.objects.select_for_update().filter(pk=closure_id).first()
        if closure is None:
            raise stress_edits.NotFound("That closure is not there.")
        if closure.ended_at is not None:
            raise Conflict("That closure was ended already.")
        closure.ended_at = timezone.now()
        closure.ended_by = _account(user)
        closure.save(update_fields=["ended_at", "ended_by"])
    audit.record(
        _account(user), "closure_end", "reviewed_closure", closure.pk, AuditLogEntry.Outcome.ALLOWED
    )
    _forget()
    from . import saved_route_alerts

    # Riders' My routes stop naming it now, not at the next check.
    saved_route_alerts.drop(z.zone_id for z in zones_of(closure))
    return closure


def extend(
    user, closure_id: int, end_day=None, start_day=None, winter: bool | None = None, hours=""
) -> ReviewedClosure:
    """Move a closure's last day on to `end_day`, tomorrow there where none is given (an
    agent's, while its alert is still up). A closure that lasts to that day already is left as
    it is, so the agent may ask at every check; to end one sooner, `end_now`. An open-ended one
    given a last day takes that day, even a sooner one, and reads "through" it from then on.
    The worker's takes the days its agency's page gives, sooner or later: the last (`end_day`),
    and the first (`start_day`, the worker's alone, as `hours`). `winter`, where given, is
    whether the page now says it is closed only for the winter."""
    _check(user)
    zone = _zone_of(closure_id)
    today = timezone.now().astimezone(zone).date()
    first = _day(start_day, "start") if user is WORKER else None
    last = _day(end_day, "end") or max(today + timedelta(days=1), first or today)
    with transaction.atomic():
        closure = ReviewedClosure.objects.select_for_update().filter(pk=closure_id).first()
        if closure is None:
            raise stress_edits.NotFound("That closure is not there.")
        now = timezone.now()
        if closure.ended_at is not None or (closure.end is not None and closure.end <= now):
            raise Conflict("That closure is over already: enter it again.")
        far = user is WORKER and last > today + timedelta(AGENT_AHEAD_DAYS)
        if far:
            last = today + timedelta(AGENT_AHEAD_DAYS)
        begins, ends = window(
            first and first.isoformat(), last.isoformat(), hours=hours if first else "", zone=zone
        )
        before = (closure.start, closure.end, closure.open_ended, closure.winter)
        if winter is not None:
            closure.winter = winter
        if first:
            closure.start = begins
        if far:
            # Kept short of the agency's far day: "at least through" the day it is moved to.
            closure.end, closure.open_ended = ends, True
        elif end_day and (closure.open_ended or user is WORKER):
            # The agency has given a last day now: its day stands, sooner or later than the one
            # moved on each read, and the closure reads "through" it.
            closure.end, closure.open_ended = ends, False
        elif closure.end is not None and ends > closure.end:
            closure.end = ends  # never past: `window` refuses a last day already gone
        if (closure.start, closure.end, closure.open_ended, closure.winter) == before:
            return closure  # it has those days already: nothing to write
        if closure.end is not None and closure.end <= closure.start:
            raise stress_edits.Invalid("The last day is before the first.", "end")
        closure.extended_at = now
        closure.save(update_fields=["start", "end", "open_ended", "winter", "extended_at"])
    audit.record(
        _account(user), "closure_extend", "reviewed_closure", closure.pk,
        AuditLogEntry.Outcome.ALLOWED, detail=f"to {last.isoformat()}",
    )  # fmt: skip
    _forget()
    return closure


# --- What the planner and the reviewer read -----------------------------------------------


def live_rows(now: datetime | None = None):
    """The closures not ended and not past, in force now or later."""
    from django.db.models import Q

    now = now or timezone.now()
    return ReviewedClosure.objects.filter(ended_at__isnull=True).filter(
        Q(end__isnull=True) | Q(end__gt=now)
    )


def _title(closure: ReviewedClosure) -> str:
    """What the card names. A drawn stretch has no road, so an agent's says what it closed and why,
    from its reason: "L Street NW: swearing-in ceremony" of "L Street NW closed: swearing-in
    ceremony (MPD)"; the card names the source itself."""
    if closure.road:
        return f"{closure.road}: closed"
    if not closure.agent_key:
        return "Closed"
    said = closure.reason
    if closure.agent_key.startswith("a:"):  # the server's agent ends each with its source
        said = re.sub(r" \([^()]*\)$", "", said)
    return re.sub(r" closed(?=: |$)", "", said, count=1)[:200] or "Closed"


def zones_of(closure: ReviewedClosure) -> list[rules.Zone]:
    """The closure's Zones. Closed to people on foot too unless the reviewer said the sidewalk
    stays open: a row with no say (null) is one from before C4-1, closed on foot."""
    road = closure.road or None
    # Null reads as closed on foot: Claude's default, not measured (C4-1).
    on_foot = closure.on_foot is not False
    title = _title(closure)
    out = []
    for index, line in enumerate(closure.lines or []):
        if not isinstance(line, list) or len(line) < 2:
            continue
        out.append(
            rules.Zone(
                zone_id=f"{SOURCE}-{closure.pk}-{index}",
                source=SOURCE,
                kind=rules.CLOSED,
                penalty_s=0.0,
                line=tuple((float(p[0]), float(p[1])) for p in line),
                road=road,
                description=closure.reason,
                start=closure.start,
                end=closure.end,
                reason=closure.reason,
                title=title,
                url=closure.source_url or None,
                published=closure.created_at,
                on_foot=on_foot,
                open_ended=bool(closure.open_ended),
                winter=bool(closure.winter),
            )
        )
    return out


def zones(now: datetime | None = None) -> list[rules.Zone]:
    return [zone for row in live_rows(now).order_by("pk") for zone in zones_of(row)]


def changed_at() -> datetime | None:
    """When the reviewed closures last changed: the newest one entered, extended or ended
    (None: none). A closure is only ever entered, extended or ended, so this moves exactly when
    the rows do."""
    from django.db.models import Max

    found = ReviewedClosure.objects.aggregate(
        made=Max("created_at"), ended=Max("ended_at"), extended=Max("extended_at")
    )
    times = [t for t in found.values() if t is not None]
    return max(times) if times else None


def summary(closure: ReviewedClosure, now: datetime | None = None) -> dict:
    """One closure as the reviewer's list shows it (no account)."""
    now = now or timezone.now()
    shown = zones_of(closure)
    return {
        "id": closure.pk,
        "road": closure.road or "A drawn stretch",
        "osm_way_ids": list(closure.osm_way_ids or []),
        "reason": closure.reason,
        "start": None if closure.start is None else closure.start.isoformat(),
        "end": None if closure.end is None else closure.end.isoformat(),
        "url": closure.source_url or None,
        "when_text": rules.when_text(shown[0], now, False) if shown else "",
        "from_report": closure.report_id is not None,
        "agent_key": closure.agent_key or None,
        "winter": bool(closure.winter),
        "point": None if not shown else list(shown[0].line[len(shown[0].line) // 2]),
    }


def open_reports(limit: int = 100) -> list[StressSuggestion]:
    return list(
        StressSuggestion.objects.filter(
            kind=StressSuggestion.Kind.CLOSURE,
            status__in=(StressSuggestion.Status.PENDING, StressSuggestion.Status.SENT),
        ).order_by("created_at", "pk")[:limit]
    )


def fixed_words(report: StressSuggestion) -> str:
    """The report's one-tap reasons in their fixed words, never the rider's own text: what a
    confirmed closure's public reason starts as."""
    from .signed_out_suggestions import REASONS

    return "; ".join(REASONS[r] for r in report.reasons or [] if r in REASONS and r != "other")


def report_summary(report: StressSuggestion) -> dict:
    return {
        "id": report.pk,
        "osm_way_id": report.osm_way_id,
        "road": report.road_name or "An unnamed road",
        "reason": report.reason,
        "reason_fixed": fixed_words(report),
        "lat": report.lat,
        "lon": report.lon,
        "created_at": report.created_at.isoformat(),
    }


__all__ = [
    "SOURCE",
    "confirm_report",
    "create",
    "end_now",
    "extend",
    "may_review",
    "open_reports",
    "reject_report",
    "zones",
]
