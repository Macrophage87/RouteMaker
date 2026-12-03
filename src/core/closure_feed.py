"""Each trail closure the closure agent enters or ends, posted to the owner's Discord #closure-feed
(the owner, 2026-12-03: "When a trail is automatically marked closed or open have it post in
closure-feed on routemaker").

One message a closure: "Closed" when the agent enters it, with its days, the agency's notice and
the spot on the map; "Reopened" when it ends it because the agency no longer lists it. Moving an
open closure on a day is not posted (it would post every closure every day). A closure a person
enters or ends is not posted: this is the agent's feed.

Off unless the deployment sets CLOSURE_FEED_WEBHOOK_URL (the channel's settings, Integrations,
Webhooks). The address is a secret and is never printed. A failed post is logged by its kind
only and changes nothing: the closure stands either way.
"""

from __future__ import annotations

import http.client
import json
import logging
import urllib.error
import urllib.request
from datetime import timedelta

from django.conf import settings

logger = logging.getLogger(__name__)

TIMEOUT_S = 15
CONTENT_MAX = 2000  # Discord's limit for one message
# The spot link's decimals (about 1 m), as the app's other `#at=` links.
LINK_DECIMALS = 5


def enabled() -> bool:
    return bool(str(getattr(settings, "CLOSURE_FEED_WEBHOOK_URL", "") or "").strip())


def _site() -> str:
    origins = list(getattr(settings, "CSRF_TRUSTED_ORIGINS", []) or [])
    return origins[0].rstrip("/") if origins else ""


def _day(moment, zone) -> str:
    local = moment.astimezone(zone)
    return f"{local:%a %b} {local.day}"


def message(closure, opened: bool, zone, site: str = "", open_ended: bool = False) -> dict:
    """The post for one closure: what, when, the agency's notice and the spot on the map."""
    lines = [("🚧 **Closed**: " if opened else "✅ **Reopened**: ") + closure.reason]
    if opened and open_ended:
        lines.append("Until the agency reopens it (no end date given)")
    elif opened and closure.end:
        # The end is the midnight after the last day, so the last day is a second before it.
        last = _day(closure.end - timedelta(seconds=1), zone)
        first = _day(closure.start, zone) if closure.start else ""
        lines.append(f"{first} through {last}" if first and first != last else f"Through {last}")
    elif not opened:
        lines.append("The agency no longer lists it.")
    if closure.source_url:
        lines.append(f"Notice: <{closure.source_url}>")
    point = _middle(closure.lines)
    if site and point:
        d = LINK_DECIMALS
        lines.append(f"Map: <{site}/#at={point[0]:.{d}f},{point[1]:.{d}f}>")
    return {
        "content": "\n".join(lines)[:CONTENT_MAX],
        "username": "RouteMaker closures",
        # The reason holds an agency's words: nobody is pinged by them.
        "allowed_mentions": {"parse": []},
    }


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


def post(closure, opened: bool, zone, open_ended: bool = False) -> bool:
    """Posts one closure; False where it is off or Discord did not take it."""
    if not enabled():
        return False
    try:
        status = _post(message(closure, opened, zone, _site(), open_ended))
    except (
        urllib.error.URLError,
        TimeoutError,
        OSError,
        ValueError,
        http.client.HTTPException,
    ) as failed:
        # The reason only, never the address.
        logger.warning("closure feed: Discord could not be reached (%s)", type(failed).__name__)
        return False
    if status >= 300:
        logger.warning("closure feed: Discord answered %s", status)
        return False
    return True
