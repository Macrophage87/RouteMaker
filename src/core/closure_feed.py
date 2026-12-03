"""Each trail closure the closure agent enters or ends, posted to the owner's Discord #closure-feed
(the owner, 2026-12-03: "When a trail is automatically marked closed or open have it post in
closure-feed on routemaker").

One entry a closure, a page's entries of one run in one message (Discord limits a webhook to a few
posts a second): "Closed" when the agent enters it, with its days, the agency's notice and
the spot on the map; "Reopened" when it ends it because the agency no longer lists it. Moving an
open closure on a day is not posted (it would post every closure every day). A closure a person
enters or ends is not posted: this is the agent's feed.

Off unless the deployment sets CLOSURE_FEED_WEBHOOK_URL (the channel's settings, Integrations,
Webhooks). The address is a secret and is never printed. A failed post is logged by its kind
only and changes nothing: the closure stands either way.
"""

from __future__ import annotations

import json
import logging
import urllib.error
import urllib.request
from datetime import timedelta

from django.conf import settings

logger = logging.getLogger(__name__)

TIMEOUT_S = 5  # short: a post waits in the agent's hourly run
CONTENT_MAX = 2000  # Discord's limit for one message
# The spot link's decimals (about 1 m), as the app's other `#at=` links.
LINK_DECIMALS = 5


def enabled() -> bool:
    return bool(str(getattr(settings, "CLOSURE_FEED_WEBHOOK_URL", "") or "").strip())


def _site() -> str:
    # The public site's address, which the worker is given for this (compose.yaml).
    origins = list(getattr(settings, "CSRF_TRUSTED_ORIGINS", []) or [])
    return origins[0].rstrip("/") if origins else ""


def _day(moment, zone) -> str:
    local = moment.astimezone(zone)
    return f"{local:%a %b} {local.day}"


def entry(closure, opened: bool, zone, site: str = "", undated: bool = False) -> str:
    """One closure's lines: what, when, the agency's notice and the spot on the map. `undated`:
    the agency gave no last day."""
    lines = [("🚧 **Closed**: " if opened else "✅ **Reopened**: ") + closure.reason]
    first = _day(closure.start, zone) if closure.start else ""
    if opened and undated:
        lines.append((f"From {first} until" if first else "Until") + " the agency reopens it")
    elif opened and closure.end:
        # The end is the midnight after the last day, so the last day is a second before it. One
        # kept nearer than the agency's day (`open_ended`) reads "at least through" it.
        last = _day(closure.end - timedelta(seconds=1), zone)
        through = "through at least" if closure.open_ended else "through"
        lines.append(
            f"{first} {through} {last}" if first and first != last else f"{through} {last}"
        )
    elif not opened:
        lines.append("No longer listed by the agency")
    if closure.source_url:
        lines.append(f"Notice: <{closure.source_url}>")
    point = _middle(closure.lines)
    if site and point:
        d = LINK_DECIMALS
        lines.append(f"Map: <{site}/#at={point[0]:.{d}f},{point[1]:.{d}f}>")
    lines[1:2] = [lines[1][:1].upper() + lines[1][1:]] if len(lines) > 1 else []
    return "\n".join(lines)


def messages(entries: list[str]) -> list[dict]:
    """The page's entries in as few posts as fit Discord's length (one Discord request each)."""
    out: list[str] = []
    for text in entries:
        text = text[:CONTENT_MAX]
        if out and len(out[-1]) + 2 + len(text) <= CONTENT_MAX:
            out[-1] += "\n\n" + text
        else:
            out.append(text)
    return [
        # The reasons hold an agency's words: nobody is pinged by them.
        {"content": c, "username": "RouteMaker closures", "allowed_mentions": {"parse": []}}
        for c in out
    ]


def _middle(lines) -> list | None:
    line = (lines or [[]])[0]
    return line[len(line) // 2] if line else None


def _post(body: dict) -> int:
    request = urllib.request.Request(
        settings.CLOSURE_FEED_WEBHOOK_URL,
        data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json", "User-Agent": "RouteMaker closures"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_S) as answer:  # noqa: S310
            return answer.status
    except urllib.error.HTTPError as error:
        return error.code


def post(changes: list[tuple], zone) -> bool:
    """Posts one page's run of changes, each (closure, opened, undated), in as few messages as fit;
    False where it is off, there is nothing to post, or Discord did not take one. Stops at the
    first failure, so an unreachable Discord costs one timeout a page."""
    if not changes or not enabled():
        return False
    try:
        site = _site()
        bodies = messages([entry(c, opened, zone, site, undated) for c, opened, undated in changes])
        for body in bodies:
            status = _post(body)
            if status >= 300:
                logger.warning("closure feed: Discord answered %s", status)
                return False
    except Exception as failed:  # noqa: BLE001 - a failed post changes nothing
        # The reason only, never the address.
        logger.warning("closure feed: not posted (%s)", type(failed).__name__)
        return False
    return True
