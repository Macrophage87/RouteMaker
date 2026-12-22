"""Each level the re-rate agent changes on the map, posted to the owner's private Discord
#rating-changes (the owner, 2026-12-22: "Anytime this happens, have it push to rating-changes, a
private channel in discord").

Posted by the bot that posts the closure feed (core.closure_feed, CLOSURE_FEED_BOT_TOKEN) to
RATING_CHANGES_CHANNEL (a name or an id): the road, its level before and after, the rater's note
and the spot on the map. A draft that keeps the level, and a change put back after a map update,
post nothing. Off without the token. A failed post is logged by its kind only and said in the run
line; the change stands, and `manage.py rerate_drafts --applied` lists it.
"""

from __future__ import annotations

import logging
import time

from django.conf import settings
from django.db import connection

from pipeline.schema import validate_schema_name

from . import closure_feed, stress_edits
from .models import StressEdit

logger = logging.getLogger(__name__)

GAP_S = 1.0  # between messages: Discord takes about five in five seconds on one channel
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
    """One change's lines: the road and its levels, why, and the spot on the map."""
    new = _level(float(draft.level))
    levels = f"{' and '.join(map(_level, before))} → {new}" if before else new
    # One paragraph: `post` counts the entries a message took by their blank-line joins.
    why = " ".join(str(draft.why or "").split())
    lines = [f"**{draft.name or 'Unnamed Road'}**: {levels}", why]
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


def post(drafts: list, schema: str, sleep=time.sleep) -> int:
    """Posts the drafts whose level changed, several in a message; how many were not posted (0
    where the feed is off). Stops at the first failure."""
    if not drafts or not closure_feed.enabled():
        return 0
    changed = drafts
    sent = 0
    try:
        before = {d.pk: _before(d) for d in drafts}
        changed = [d for d in drafts if before[d.pk] != [float(d.level)]]
        site = closure_feed._site()
        try:
            points = _points(schema, [d.osm_way_id for d in changed])
        except Exception as failed:  # noqa: BLE001 - posted without the map links
            logger.warning("rating feed: no map links (%s)", type(failed).__name__)
            points = {}
        entries = [entry(d, before[d.pk], site, points.get(d.osm_way_id)) for d in changed]
        for i, body in enumerate(closure_feed.messages(entries)):
            if i:
                sleep(GAP_S)
            status = closure_feed._post(body, settings.RATING_CHANGES_CHANNEL)
            if status == 429:
                sleep(min(closure_feed._wait.get("s", 1.0), RETRY_MAX_S))
                status = closure_feed._post(body, settings.RATING_CHANGES_CHANNEL)
            if status >= 300:
                logger.warning("rating feed: Discord answered %s", status)
                break
            sent += body["content"].count("\n\n") + 1
    except Exception as failed:  # noqa: BLE001 - a failed post changes nothing
        # The kind only, never the token.
        logger.warning("rating feed: not posted (%s)", type(failed).__name__)
    return len(changed) - sent
