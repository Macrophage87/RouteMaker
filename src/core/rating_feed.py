"""Each level the re-rate agent changes on the map, posted to the owner's private Discord
#rating-changes (the owner, 2026-12-22: "Anytime this happens, have it push to rating-changes, a
private channel in discord").

One post a run (the owner, 2026-12-23: "If there are substantial changes, then it should post a
summary and make a thread with that runs changes"; a run with few or none "can just make a
post"): how many roads were rated and changed, then up to `FEW` changes in the same post, or
more of them in a Discord thread under it. Each change is the road, its levels before and after,
what changed since it was rated, the old and the new evidence (the owner, 2026-12-24: "what was
the old evidence?") and the spot on the map. A re-rate that keeps the level, and a change put back
after a map update, are not changes.

Posted by the bot that posts the closure feed (core.closure_feed, CLOSURE_FEED_BOT_TOKEN) to
RATING_CHANGES_CHANNEL (a name or an id). Where the bot may not make a thread, the changes go in
the channel. Off without the token. A failed post is logged by its kind only and said in the run
line; the changes stand, and `manage.py rerate_drafts --applied` lists them.
"""

from __future__ import annotations

import logging
import time
import urllib.error
from datetime import timedelta

from django.conf import settings
from django.db import connection

from pipeline.schema import validate_schema_name
from routemaker import ridetime

from . import closure_feed, stress_edits
from .models import ScheduledRun, StressEdit

logger = logging.getLogger(__name__)

GAP_S = 1.0  # between messages: Discord takes about five in five seconds on one channel
# The most changes a run lists in its one post; more go in a thread (our default, unmeasured).
FEW = 5
OLD_MAX = 200  # characters of the old evidence shown (our default, unmeasured)
RETRY_MAX_S = 10.0  # the longest wait before the one retry Discord's 429 gets


def _level(step: float) -> str:
    return "Avoid" if step >= 5 else f"LTS {step:g}"


def _before(draft) -> list[float]:
    """The levels the change replaced, over all the draft's ways (`old_step` is one way's)."""
    edit = StressEdit.objects.filter(pk=draft.applied_edit).first()
    if edit is None:
        return [] if draft.old_step is None else [draft.old_step]
    return sorted({float(stress_edits.current_step(row)) for row in edit.before.values()})


def entry(draft, before: list[float], site: str = "", point: tuple | None = None) -> str:
    """One change's lines: the road and its levels, what changed, the old and new evidence, and
    the spot on the map."""
    from .rated_facts_live import NOTE_DISAGREES
    from .rerate_agent import basis  # it imports this module

    new = _level(float(draft.level))
    levels = f"{' and '.join(map(_level, before))} → {new}" if before else new
    changed, old = basis(draft.asked or "")
    if draft.source == draft.Source.SURVEY:
        changed = "riders' survey answers"
    elif draft.source == draft.Source.NEW_LANE:
        changed = "bike lane or side path, never rated before"
    elif draft.source == draft.Source.ESTIMATED:
        changed = "first read by a rater; the level before was our trained model's estimate"
    changed = changed.replace(NOTE_DISAGREES, "our old note did not match the map")
    if len(old) > OLD_MAX:
        old = old[: OLD_MAX - 1].rstrip() + "…"
    lines = [f"**{draft.name or 'Unnamed Road'}**: {levels}"]
    for label, words in (
        ("Changed", changed.replace("->", "→")),
        ("Was", old),
        ("Now", " ".join(str(draft.why or "").split())),
    ):
        if words:
            lines.append(f"{label}: {words}")
    if site and point:
        d = closure_feed.LINK_DECIMALS
        lines.append(f"Map: <{site}/#at={point[0]:.{d}f},{point[1]:.{d}f}>")
    return "\n".join(line for line in lines if line)


def _points(schema: str, ways: list[int]) -> dict[int, tuple]:
    """{way: (lon, lat) halfway along its first piece on the live map}."""
    with connection.cursor() as cursor:
        cursor.execute(
            f"""SELECT osm_way_id, ST_X(p), ST_Y(p) FROM (
                    SELECT DISTINCT ON (osm_way_id) osm_way_id,
                           ST_LineInterpolatePoint(geometry, 0.5) AS p
                    FROM {validate_schema_name(schema)}.segment
                    WHERE osm_way_id = ANY(%s) ORDER BY osm_way_id, ordinal) s""",
            [ways],
        )
        return {way: (x, y) for way, x, y in cursor.fetchall()}


def summary(night, changed: int, now, done: bool = True) -> str:
    """The run's lines: `night` is the agent's `Tally`; `done` is False for a run cut short."""
    day = now.astimezone(ridetime.ZONE)
    words = [f"{night.rated:,} road{'' if night.rated == 1 else 's'} rated"]
    words.append(f"{changed:,} changed level" if changed else "no levels changed")
    if night.disputed:
        words.append(f"{night.disputed:,} disputed")
    left = {why: n for why, n in night.left.items() if n}
    if left:
        words.append(f"{sum(left.values()):,} left for later nights")
    lines = [f"**Nightly re-rate, {day:%a %b} {day.day}**: {', '.join(words)}."]
    if left:
        lines.append("Left: " + ", ".join(f"{n:,} {why}" for why, n in left.items()) + ".")
    if night.usd:
        lines.append(f"${night.usd:.2f} tonight, ${night.month_usd:.2f} this month.")
    if night.failed:
        lines.append(f"⚠️ {night.failed:,} could not be rated.")
    if night.off:
        lines.append("⚠️ Off: no Claude credentials.")
    if not done:
        lines.append("⚠️ The run stopped early.")
    if not _facts_checked(now):
        lines.append("⚠️ The facts check before it did not finish tonight, so roads may be missing.")
    return "\n".join(lines)


def _facts_checked(now) -> bool:
    """Whether the last facts check, which makes the agent's list, finished tonight."""
    last = (
        ScheduledRun.objects.filter(task="check_rated_facts", started_at__lte=now)
        .order_by("-started_at")
        .first()
    )
    return bool(last and last.succeeded and last.started_at >= now - timedelta(hours=12))


def _send(path: str, body: dict, sleep):
    """One Discord request; tried once more after the wait Discord asks for."""
    try:
        return closure_feed._call("POST", path, body)
    except urllib.error.HTTPError as error:
        if error.code != 429:
            raise
        sleep(min(float((error.headers or {}).get("Retry-After") or 1), RETRY_MAX_S))
        return closure_feed._call("POST", path, body)


def _entries(changed: list, before: dict, schema: str) -> list[str]:
    try:
        points = _points(schema, [d.osm_way_id for d in changed])
    except Exception as failed:  # noqa: BLE001 - posted without the map links
        logger.warning("rating feed: no map links (%s)", type(failed).__name__)
        points = {}
    site = closure_feed._site()
    return [entry(d, before[d.pk], site, points.get(d.osm_way_id)) for d in changed]


def post(night, schema: str, now, done: bool = True, sleep=time.sleep) -> bool:
    """Posts the run (the module docstring); False where Discord did not take all of it."""
    if not closure_feed.enabled():
        return True
    try:
        before = {d.pk: _before(d) for d in night.changes}
        changed = [d for d in night.changes if before[d.pk] != [float(d.level)]]
        head = summary(night, len(changed), now, done)
        entries = _entries(changed, before, schema)
        channel = f"/channels/{closure_feed.channel_id(settings.RATING_CHANGES_CHANNEL)}"
        whole = closure_feed.messages([head, *entries])
        if len(changed) <= FEW and len(whole) == 1:
            _send(f"{channel}/messages", whole[0], sleep)
            return True
        [first] = closure_feed.messages([head])
        sent = _send(f"{channel}/messages", first, sleep)
        day = now.astimezone(ridetime.ZONE)
        under = channel
        try:
            thread = _send(
                f"{channel}/messages/{sent['id']}/threads",
                {"name": f"Rating changes, {day:%b} {day.day}"},
                sleep,
            )
            under = f"/channels/{thread['id']}"
        except urllib.error.HTTPError as error:
            logger.warning("rating feed: no thread (Discord answered %s)", error.code)
        for body in closure_feed.messages(entries):
            sleep(GAP_S)
            try:
                _send(f"{under}/messages", body, sleep)
            except urllib.error.HTTPError as error:
                if error.code != 403 or under == channel:
                    raise
                # It may start a thread but not write in one.
                under = channel
                _send(f"{under}/messages", body, sleep)
        return True
    except Exception as failed:  # noqa: BLE001 - a failed post changes nothing
        # The kind only, never the token.
        kind = getattr(failed, "code", None) or type(failed).__name__
        logger.warning("rating feed: not posted (%s)", kind)
        return False
