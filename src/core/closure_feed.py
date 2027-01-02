"""Each trail closure the closure agent enters or ends, posted to the owner's Discord #closure-feed
(the owner, 2026-12-03: "When a trail is automatically marked closed or open have it post in
closure-feed on routemaker").

Posted by the owner's own bot (the owner, 2026-12-03: "We have a bot that's on the discord"),
whose token the worker is given as CLOSURE_FEED_BOT_TOKEN, to the channel named in
CLOSURE_FEED_CHANNEL (default "closure-feed"; a channel id works too), found among the bot's
servers once a process.
One entry a closure, a page's entries of one run in one message (Discord limits how fast one
channel takes posts): "Closed" when the agent enters it, with its days, the agency's notice and
the spot on the map; "Reopened" when it ends it because the agency no longer lists it. Moving an
open closure on a day is not posted (it would post every closure every day). A closure a person
enters or ends is not posted: this is the agent's feed. "Not on the map" is a closure a page lists
that the agent could not place, posted once (`closure_agent.tell_unplaced`, v0.56.0).

Off unless the worker has the bot's token; the bot needs View Channel and Send Messages in the
channel. The token is a secret and is never printed. A failed post is logged by its kind only and
changes nothing: the closure stands either way.
"""

from __future__ import annotations

import json
import logging
import re
import urllib.error
import urllib.parse
import urllib.request
from datetime import UTC, date, datetime, time, timedelta

from django.conf import settings

from routemaker import zones as time_zones
from routemaker.workzones import clock_span, clock_text

logger = logging.getLogger(__name__)

API = "https://discord.com/api/v10"
TIMEOUT_S = 5  # short: a post waits in the agent's hourly run
CONTENT_MAX = 2000  # Discord's limit for one message
# The spot link's decimals (about 1 m), as the app's other `#at=` links.
LINK_DECIMALS = 5


def _token() -> str:
    return str(getattr(settings, "CLOSURE_FEED_BOT_TOKEN", "") or "").strip()


def enabled() -> bool:
    return bool(_token())


_channel: dict[str, str] = {}  # the channel's id, found once a process


def _call(method: str, path: str, body: dict | None = None):
    request = urllib.request.Request(
        API + path,
        data=json.dumps(body).encode() if body is not None else None,
        headers={
            "Authorization": f"Bot {_token()}",
            "Content-Type": "application/json",
            "User-Agent": "RouteMaker closures (https://github.com/Macrophage87/RouteMaker, 1)",
        },
        method=method,
    )
    with urllib.request.urlopen(request, timeout=TIMEOUT_S) as answer:  # noqa: S310
        return json.loads(answer.read() or b"null")


def channel_id(wanted: str = "") -> str:
    """`wanted` (default CLOSURE_FEED_CHANNEL) as an id, or the id of the text channel of that
    name in the bot's servers. Raises LookupError where there is none, or more than one."""
    wanted = (
        wanted or str(getattr(settings, "CLOSURE_FEED_CHANNEL", "") or "closure-feed")
    ).strip()
    if wanted.isdigit():
        return wanted
    if wanted not in _channel:
        name = wanted.lstrip("#").lower()
        found = [
            str(c["id"])
            for guild in _call("GET", "/users/@me/guilds") or []
            for c in _call("GET", f"/guilds/{urllib.parse.quote(str(guild['id']))}/channels") or []
            if c.get("type") == 0 and str(c.get("name", "")).lower() == name
        ]
        if len(found) != 1:
            raise LookupError(f"{len(found)} text channels named {name}")
        _channel[wanted] = found[0]
    return _channel[wanted]


def _site() -> str:
    # The public site's address, which the worker is given for this (compose.yaml).
    origins = list(getattr(settings, "CSRF_TRUSTED_ORIGINS", []) or [])
    return origins[0].rstrip("/") if origins else ""


def _day(moment, zone) -> str:
    local = moment.astimezone(zone)
    return f"{local:%a %b} {local.day}"


def _what(reason: str) -> str:
    """The agent's "L Street NW closed: ceremony (MPD)" without its "closed", which the post's
    first word says; any other reason as it is."""
    return re.sub(r" closed(?=: | \()", "", reason, count=1)


def _hour(moment, zone) -> str:
    """ "6:30 am" on `zone`'s clock, "6:30 am CT" where it is Central's, or "" at midnight: a
    closure by whole days."""
    if moment.astimezone(zone).time() == time(0):
        return ""
    with time_zones.at(zone):
        return clock_text(moment)


def _lead(start, zone, now: datetime) -> str:
    """ "Closed", or for one that starts later today or tomorrow a clock and when, as its map sign
    has (the owner, 2026-12-31: "a different icon and color")."""
    if start and start > now:
        days = (start.astimezone(zone).date() - now.astimezone(zone).date()).days
        if days < 2:
            when = " ".join(filter(None, ("tomorrow" if days else "today", _hour(start, zone))))
            return f"🕒 **Closes {when}**: "
    return "⛔ **Closed**: "


def entry(
    closure,
    opened: bool,
    zone,
    site: str = "",
    undated: bool = False,
    now: datetime | None = None,
) -> str:
    """One closure's lines: what, when, the agency's notice and the spot on the map. `undated`:
    the agency gave no last day."""
    # Not 🚧, which reads (and copies) as "Construction": a closure may be an event, a slide or
    # winter (the owner, 2026-12-31, of a swearing-in: "This is not construction, it's an event").
    lead = _lead(closure.start, zone, now or datetime.now(UTC)) if opened else "✅ **Reopened**: "
    lines = [lead + _what(closure.reason)]
    first = _day(closure.start, zone) if closure.start else ""
    # From a notice forwarded to the channel (core.closure_discord), not an agency's page.
    ours = str(getattr(closure, "agent_key", "") or "").startswith("a:discord:")
    if opened and undated and ours:
        lines.append(
            (f"From {first}, for" if first else "For") + " up to two weeks: no last day given"
        )
    elif opened and undated:
        lines.append((f"From {first} until" if first else "Until") + " the agency reopens it")
    elif opened and closure.end:
        # The end is the midnight after the last day, so the last day is a second before it. One
        # kept nearer than the agency's day (`open_ended`) reads "at least through" it.
        last = _day(closure.end - timedelta(seconds=1), zone)
        through = "through at least" if closure.open_ended else "through"
        if first == last and not closure.open_ended:
            # One day, perhaps weeks off: "through" it read as closed from now on.
            whole = not (_hour(closure.start, zone) and _hour(closure.end, zone))
            with time_zones.at(zone):
                opens, closes = clock_span(closure.start, closure.end)
            lines.append(last if whole else f"{last}, {opens} to {closes}")
        else:
            lines.append(
                f"{first} {through} {last}" if first and first != last else f"{through} {last}"
            )
    elif not opened:
        lines.append(
            "Notice removed, or says it is open" if ours else "No longer listed by the agency"
        )
    if closure.source_url:
        lines.append(f"Notice: <{closure.source_url}>")
    point = _middle(closure.lines)
    if site and point:
        d = LINK_DECIMALS
        lines.append(f"Map: <{site}/#at={point[0]:.{d}f},{point[1]:.{d}f}>")
    lines[1:2] = [lines[1][:1].upper() + lines[1][1:]] if len(lines) > 1 else []
    return "\n".join(lines)


def unplaced_entry(text: str, first: str, last: str, url: str) -> str:
    """One closure that could not be placed: what, when (YYYY-MM-DD or "") and its notice."""
    days = [f"{d:%a %b} {d.day}" for d in map(date.fromisoformat, filter(None, (first, last)))]
    lines = [f"⚠️ **Not on the map**: {text}"]
    if first and last and first != last:
        lines.append(f"{days[0]} through {days[1]}")
    elif last:
        lines.append(days[0] if first else f"Through {days[0]}")
    elif first:
        lines.append(f"From {days[0]}, no last day given")
    if url:
        lines.append(f"Notice: <{url}>")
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
        {"content": c, "allowed_mentions": {"parse": []}}
        for c in out
    ]


def _middle(lines) -> list | None:
    line = (lines or [[]])[0]
    return line[len(line) // 2] if line else None


def _post(body: dict) -> int:
    try:
        _call("POST", f"/channels/{channel_id()}/messages", body)
        return 200
    except urllib.error.HTTPError as error:
        return error.code


def _send(entries) -> bool:
    """Posts the entries `entries()` gives in as few messages as fit; False where Discord did not
    take one. Stops at the first failure, so an unreachable Discord costs one timeout."""
    try:
        for body in messages(entries()):
            status = _post(body)
            if status >= 300:
                logger.warning("closure feed: Discord answered %s", status)
                return False
    except Exception as failed:  # noqa: BLE001 - a failed post changes nothing
        # The reason only, never the token.
        logger.warning("closure feed: not posted (%s)", type(failed).__name__)
        return False
    return True


def post(changes: list[tuple], zone_of) -> bool:
    """Posts one page's run of changes, each (closure, opened, undated), its days and hours in the
    time of its place (`zone_of(closure)`); False where it is off,
    there is nothing to post, or Discord did not take one."""
    if not changes or not enabled():
        return False
    return _send(
        lambda: [entry(c, opened, zone_of(c), _site(), undated) for c, opened, undated in changes]
    )


def post_unplaced(rows: list[tuple]) -> int:
    """Posts a run's closures that could not be placed, each `unplaced_entry`'s arguments, one
    message at a time; how many, from the first, Discord took."""
    if not enabled():
        return 0
    entries = [unplaced_entry(*row) for row in rows]
    done = 0
    while done < len(entries):
        n = 1
        while done + n < len(entries) and len(messages(entries[done : done + n + 1])) == 1:
            n += 1
        if not _send(lambda batch=entries[done : done + n]: batch):
            break
        done += n
    return done
