"""The closure notices the owner forwards to the Discord closure channel, read for the closure
agent (the owner, 2026-12-31: "make it so the closure check will also check the closure
notifications on Discord and add those forwarded into the map").

The channel is the one the agent posts to (`core.closure_feed`: same bot, same token). Read from it:
messages by the server's owner, forwarded or written there, and posts of an announcement channel it
follows, which only someone who manages the channel's webhooks can add. Everyone else's are left
alone, as the server is open to anyone and a closure here moves routes; so are the bot's own posts,
which are what the agent already closed.

A notice counts until its message is deleted, a newer one says the way is open, its last day passes
or, with no last day, `UNDATED_DAYS` after it was posted (`BRIEF_DAYS` for a downed tree and the
like). The bot posts here daily, so the ids of the notices found are kept and one that has scrolled
past the page read is asked for by itself. The bot needs Read Message History there, and the
Message Content intent.

The page a notice links to is read too (`with_pages`; the owner, 2026-12-31: "It would also likely
include agency pages as well"). Anthropic's web fetch opens it (`core.closure_agent.open_page`), not
the worker, which reaches only the hosts it is allowed.
"""

from __future__ import annotations

import json
import re
import time
import urllib.error
from datetime import datetime, timedelta
from urllib.parse import urlsplit

from . import closure_feed
from . import reviewed_closures as rc

# All our defaults, unmeasured. The first read goes back FIRST_DAYS; a notice is kept KEEP_DAYS at
# most, the newest KEEP_MAX of them.
UNDATED_DAYS = 14
# A tree, ice, high water: the owner, 2026-11-28, "downed trees usually last about a day".
BRIEF_DAYS = 1
FIRST_DAYS = 30
KEEP_DAYS = 180
KEEP_MAX = 50
PAGE = 100  # Discord's limit on one read
PAGES_MAX = 10
# The pages linked to: how many of one notice's and of all, how much of each is kept, how many
# failed opens a day, and the days of them after which its old words are dropped.
LINKS_PER_NOTICE = 3
LINKS_MAX = 10
LINK_CHARS_MAX = 20_000
LINK_TRIES = 3
LINK_GONE_DAYS = 3
TRIES = 3
WAIT_MAX_S = 5.0
LINKED = "[linked page"

DISCORD_EPOCH_MS = 1_420_070_400_000
IS_CROSSPOST = 1 << 1
WORDS = (0, 19)  # a message and a reply; the other types are Discord's own ("pinned a message")


def _get(path: str):
    """One read, waited for and tried again where Discord says it is asked too fast."""
    for left in reversed(range(TRIES)):
        try:
            return closure_feed._call("GET", path)
        except urllib.error.HTTPError as error:
            if error.code != 429 or not left:
                raise
            try:
                wait = float(json.loads(error.read() or b"{}").get("retry_after", 1))
            except (AttributeError, TypeError, ValueError):
                wait = 1.0
            time.sleep(min(wait, WAIT_MAX_S))


def _id_at(moment: datetime) -> int:
    return (int(moment.timestamp() * 1000) - DISCORD_EPOCH_MS) << 22


def _day(stamp) -> str:
    return datetime.fromisoformat(str(stamp)).astimezone(rc._zone_info()).date().isoformat()


def _when(found: re.Match) -> str:
    moment = datetime.fromtimestamp(int(found.group(1)), rc._zone_info())
    return f"{moment:%Y-%m-%d %H:%M}"


def plain(text: str) -> str:
    """Discord's marks as words: a time as its date, no mention of a person, role or channel."""
    text = re.sub(r"<t:(\d{1,11})(?::\w)?>", _when, text)
    text = re.sub(r"<(?:@[!&]?|#)\d+>", "", text)
    return re.sub(r"<a?:(\w+):\d+>", r"\1", text).strip()


def _words(body: dict) -> str:
    parts = [body.get("content")]
    for embed in body.get("embeds") or []:
        parts += [embed.get("title"), embed.get("description"), embed.get("url")]
        for field in embed.get("fields") or []:
            parts += [field.get("name"), field.get("value")]
    return plain("\n".join(str(p) for p in parts if p))


def notice(message: dict, answered: str = "") -> str:
    """One message as Claude reads it, or "" where it holds no words (a picture alone). No name.
    `answered`: the notice it replies to."""
    head = f"[posted {_day(message['timestamp'])}]"
    bodies = [message]
    for shot in message.get("message_snapshots") or []:
        inner = shot.get("message") or {}
        bodies.append(inner)
        if inner.get("timestamp"):
            head += f" [forwarded; first posted {_day(inner['timestamp'])}]"
    kinds = ("content", "embeds", "attachments", "sticker_items", "poll", "components")
    if len(bodies) == 1 and not any(message.get(k) for k in kinds):
        raise ValueError("a message without its words: is the bot's Message Content intent on?")
    words = "\n".join(filter(None, map(_words, bodies)))
    # A date written in a notice is not when it was posted: only `head` is a mark of ours.
    words = re.sub(r"(?m)^\[(posted|linked page) ", r"(\1 ", words)
    if words and answered:
        words += f"\n[in answer to: {answered}]"
    return f"{head}\n{words}" if words else ""


def trusted(message: dict, owner: str) -> bool:
    if message.get("type") not in WORDS:
        return False
    if message.get("webhook_id"):
        return bool(int(message.get("flags") or 0) & IS_CROSSPOST)
    return str((message.get("author") or {}).get("id")) == owner


def read(state: dict, now: datetime) -> tuple[str, dict]:
    """The channel's notices as one text, newest first, and what to remember for the next read:
    `ids` of the notices, `last` message seen, and `full` where older ones may be left out. Any
    failed read raises, so no closure is ended."""
    where = f"/channels/{closure_feed.channel_id()}"
    guild = _get(where)["guild_id"]
    owner = str(_get(f"/guilds/{guild}")["owner_id"])
    since = int(state.get("last") or _id_at(now - timedelta(days=FIRST_DAYS)))
    seen: dict[int, dict] = {}
    before = ""
    for _ in range(PAGES_MAX):
        page = _get(f"{where}/messages?limit={PAGE}{before}")
        if not page and not seen:
            # What Discord answers a bot without Read Message History; the bot posts here daily.
            raise ValueError("no messages: has the bot Read Message History there?")
        seen.update((int(m["id"]), m) for m in page)
        if len(page) < PAGE or min(seen) <= since:
            break
        before = f"&before={min(seen)}"
    known = {int(i) for i in state.get("ids") or []}
    oldest = _id_at(now - timedelta(days=KEEP_DAYS))
    for missing in known - set(seen):
        if missing < oldest:
            continue
        try:
            seen[missing] = _get(f"{where}/messages/{missing}")
        except urllib.error.HTTPError as error:
            if error.code != 404:
                raise  # 404: deleted, so its notice is over
    texts = {}
    for i in sorted(seen, reverse=True):
        if (i > since or i in known) and trusted(seen[i], owner) and len(texts) < KEEP_MAX:
            first = seen[i].get("referenced_message") or {}
            # Or one of the bot's own "Closed" posts, as what is answered alone.
            bot = (first.get("author") or {}).get("bot") and not first.get("webhook_id")
            answered = notice(first) if first and (bot or trusted(first, owner)) else ""
            if text := notice(seen[i], answered):
                texts[i] = text
    full = len(texts) >= KEEP_MAX
    return "\n\n".join(texts.values()), {
        "ids": [str(i) for i in texts],
        "last": str(max([since, *seen])),
        "full": full,
    }


def links(text: str) -> list[str]:
    """The web addresses in the notices, newest first, at most `LINKS_PER_NOTICE` of each: not
    Discord's, our own site's, one to unsubscribe, or one in a post that a notice answers."""
    ours = urlsplit(closure_feed._site()).hostname
    out: dict[str, None] = {}
    for one in re.split(
        r"(?m)^(?=\[posted )", re.sub(r"(?s)\n\[in answer to:.*?(?=\n\n\[posted |\Z)", "", text)
    ):
        mine = []
        for url in re.findall(r"https?://[^\s<>()\[\]\"]+", one):
            url = url.rstrip(".,;:!?}*_'")
            try:
                host = urlsplit(url).hostname
            except ValueError:
                continue
            if host and host != ours and "unsubscribe" not in url.lower() and notice_link(url, one):
                mine.append(url)
        out.update(dict.fromkeys(list(dict.fromkeys(mine))[:LINKS_PER_NOTICE]))
    return list(out)


def with_pages(text: str, pages: dict) -> str:
    """The notices, then the words of each page they link to that was opened."""
    return text + "".join(
        f"\n\n{LINKED} {url}]\n{page['text']}" for url, page in pages.items() if page.get("text")
    )


def notices_of(text: str) -> str:
    """The notices alone, as before `with_pages`."""
    return text.split(f"\n\n{LINKED} ")[0]


def posted_on(day: str, text: str) -> str:
    """`day` where a notice was posted then, else the newest notice's: a linked page's words
    can't keep a closure going."""
    return day if day and f"\n[posted {day}]" in f"\n{text}" else newest(text)


def newest(text: str) -> str:
    """The newest notice's day, for a closure whose own Claude did not give."""
    return max(re.findall(r"(?m)^\[posted (\d{4}-\d\d-\d\d)\]", text), default="")


def notice_link(link, text: str) -> str:
    """`link` where the notices hold it and it leads out of Discord, else ""."""
    link = str(link or "").strip()
    if not re.fullmatch(r"https?://[^\s<>]{4,480}", link) or link not in text:
        return ""
    return "" if re.match(r"https?://([\w-]+\.)*discord(app)?\.(com|gg)\b", link) else link
