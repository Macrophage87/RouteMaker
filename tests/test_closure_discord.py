"""The notices the owner forwards to the Discord closure channel, read by the closure agent
(core.closure_discord; the owner, 2026-12-31). Discord, Claude and the map are stand-ins."""

from __future__ import annotations

import io
import json
import time
import urllib.error
from datetime import timedelta
from types import SimpleNamespace as Block

import pytest
from django.utils import timezone
from test_closure_agent import LINE, PLACE, SOURCE, TREE, Claude, last_day, page, today
from test_reviewed_closures import midday
from test_suggestions import live

from core import closure_agent as agent
from core import closure_discord as notices
from core import workzones
from core.models import ReviewedClosure

OPEN_PAGE = agent.open_page  # before the fixture below stands in for it
FIXTURES = (live, midday)
db = pytest.mark.django_db(transaction=True)
OWNER, BOT = "10", "99"
LINK = "https://parks.example/alert/7"
WORDS = f"Test Trail closed, First Street to Second Street. {LINK}"
FOUND = dict(TREE, area="Test County, Maryland", link=LINK)


class Discord:
    """One channel, newest first, as Discord's API answers it."""

    def __init__(self) -> None:
        self.messages: list[dict] = []
        self.asked: list[str] = []
        self.posted: list[dict] = []
        self.busy = 0
        self.pages: dict[str, str] = {LINK: "Alert 7: Test Trail"}

    def add(self, content="", author=OWNER, days_ago=0.0, forwarded=None, **more) -> dict:
        at = timezone.now() - timedelta(days=days_ago)
        message = {
            "id": str(notices._id_at(at) + len(self.messages)),
            "type": 0,
            "timestamp": at.isoformat(),
            "author": {"id": author, "username": "somebody"},
            "content": content,
            **more,
        }
        if forwarded:
            message["message_snapshots"] = [
                {"message": {"content": forwarded, "timestamp": at.isoformat()}}
            ]
        self.messages.append(message)
        self.messages.sort(key=lambda m: -int(m["id"]))
        return message

    def call(self, method, path, body=None):
        self.asked.append(path)
        if method == "POST":
            self.posted.append(body)
            return {}
        if self.busy:
            self.busy -= 1
            raise urllib.error.HTTPError(path, 429, "", {}, io.BytesIO(b'{"retry_after": 0}'))
        if path == "/channels/5":
            return {"id": "5", "guild_id": "1"}
        if path == "/guilds/1":
            return {"id": "1", "owner_id": OWNER}
        if "?" in path:
            before = int(path.split("&before=")[1]) if "&before=" in path else 1 << 63
            return [m for m in self.messages if int(m["id"]) < before][: notices.PAGE]
        for message in self.messages:
            if path.endswith(f"/{message['id']}"):
                return message
        raise urllib.error.HTTPError(path, 404, "", {}, io.BytesIO())


@pytest.fixture
def discord(monkeypatch, settings):
    settings.CLOSURE_FEED_BOT_TOKEN = "token-secret"
    settings.CLOSURE_FEED_CHANNEL = "5"
    fake = Discord()
    monkeypatch.setattr(agent.closure_feed, "_call", fake.call)
    monkeypatch.setattr(agent, "SOURCES", ())
    monkeypatch.setattr(agent, "place", lambda source, found, get_json: [LINE])
    monkeypatch.setattr(agent, "open_page", lambda url, client=None: fake.pages[url])
    workzones.forget()
    yield fake
    workzones.forget()


def read(state=None):
    return notices.read(state or {}, timezone.now())


def test_only_the_owners_messages_and_followed_channels_are_read(discord) -> None:
    discord.add(forwarded="Bridge A closed <t:1798761600:D> <@123>")
    discord.add("Closed: Trail B", author=BOT)
    discord.add("Trail C is closed, trust me", author="77")
    discord.add("Trail D closed", author="88", webhook_id="88", flags=notices.IS_CROSSPOST)
    discord.add("Trail E closed", author="89", webhook_id="89", flags=0)
    discord.add("pinned", type=6)
    discord.add(attachments=[{"filename": "map.png"}])  # a picture alone
    text, state = read()
    assert "Bridge A closed 2026-12-31" in text and "Trail D closed" in text
    assert not any(w in text for w in ("Trail B", "Trail C", "Trail E", "pinned", "<@", "somebody"))
    assert f"[posted {today(0)}] [forwarded; first posted {today(0)}]" in text
    assert text.index("Trail D") < text.index("Bridge A")  # newest first
    assert len(state["ids"]) == 2


def test_an_embeds_words_are_read_and_a_message_without_words_fails_the_read(discord) -> None:
    discord.add(embeds=[{"title": "Trail F closed", "description": "Until May", "url": LINK}])
    assert f"Trail F closed\nUntil May\n{LINK}" in read()[0]
    discord.add("")  # what the bot is given without the Message Content intent
    with pytest.raises(ValueError, match="Message Content"):
        read()


def test_a_wordless_forward_is_passed_over_and_an_empty_channel_fails_the_read(discord) -> None:
    with pytest.raises(ValueError, match="Read Message History"):
        read()
    discord.add(message_snapshots=[{"message": {"content": "", "components": [{"type": 17}]}}])
    discord.add(components=[{"type": 17}])
    assert read()[0] == ""


def test_a_reply_carries_the_notice_it_answers(discord) -> None:
    first = discord.add("Trail J closed", days_ago=2)
    discord.add("Open again", type=19, referenced_message=first)
    assert f"Open again\n[in answer to: [posted {today(-2)}]\nTrail J closed]" in read()[0]
    ours = discord.add("**Closed**: Trail M closed", author=BOT)
    ours["author"]["bot"] = True
    discord.add("This one is open", type=19, referenced_message=ours)
    discord.add("Thanks", type=19, referenced_message=discord.add("Trail N closed", author="77"))
    text = read()[0]
    assert "Trail M closed]" in text and "Trail N" not in text


def test_a_notice_is_kept_past_the_first_page_until_its_message_is_deleted(discord) -> None:
    notice = discord.add("Trail G closed", days_ago=3)
    _, state = read()
    for _ in range(notices.PAGE + 20):
        discord.add("Closed: something", author=BOT)
    text, state = read(state)
    assert "Trail G" in text
    text, state = read(state)  # one page now, and the notice by itself
    assert "Trail G" in text and discord.asked[-1].endswith(f"/messages/{notice['id']}")
    discord.messages.remove(notice)
    text, state = read(state)
    assert text == "" and state["ids"] == []


def test_discords_busy_answer_is_tried_again(discord) -> None:
    discord.add("Trail H closed")
    discord.busy = 2
    assert "Trail H" in read()[0]
    discord.busy = 3
    with pytest.raises(urllib.error.HTTPError):
        read()


def test_only_a_link_the_notice_holds_is_kept() -> None:
    assert notices.notice_link(LINK, WORDS) == LINK
    assert notices.notice_link("https://other.example/x", WORDS) == ""
    for own in ("https://discord.com/channels/1/2", "https://discord.gg/abcdefg"):
        assert notices.notice_link(own, own) == ""


def test_the_place_is_searched_in_the_notices_own_area(monkeypatch) -> None:
    areas = []
    monkeypatch.setattr(
        agent.osm_place, "between", lambda way, a, b, area, get: areas.append(area) or LINE
    )
    assert PLACE(agent.DISCORD, FOUND, None) == [LINE]
    assert PLACE(agent.DISCORD, dict(FOUND, area=""), None) is None
    assert areas == ["Test County, Maryland"]


@db
def test_a_forwarded_notice_closes_the_way_until_it_is_deleted(live, midday, discord) -> None:
    message = discord.add(forwarded=WORDS)
    claude = Claude([dict(FOUND, posted=today(0))])
    line = agent.run(client=claude)
    assert "read 1 of 1" in line and "entered 1" in line, line
    ask = claude.asks[0]
    assert ask["system"] == agent.DISCORD_SYSTEM and WORDS in ask["messages"][0]["content"]
    schema = ask["output_config"]["format"]["schema"]["properties"]["closures"]["items"]
    assert {"area", "posted", "link", "brief"} <= set(schema["required"])
    assert "area" not in agent.SCHEMA["properties"]["closures"]["items"]["properties"]
    row = ReviewedClosure.objects.get()
    assert row.agent_key.startswith("a:discord:") and row.source_url == LINK
    assert row.reason == "Test Trail closed: tree down (Discord notice)"
    assert workzones.closures_on(LINE)["closures"]
    assert "Closed" in discord.posted[0]["content"]

    # Its own "Closed" post, now in the channel, is not a notice: nothing new is asked.
    discord.add(discord.posted[0]["content"], author=BOT)
    line = agent.run(client=claude)
    assert "asked 0" in line and "extended 1" in line and len(claude.asks) == 1, line

    discord.messages.remove(message)
    line = agent.run(client=claude)
    assert "ended 1" in line and len(claude.asks) == 1, line
    assert "Notice removed" in discord.posted[1]["content"]


@db
def test_a_discord_that_cannot_be_read_ends_nothing(live, midday, discord) -> None:
    discord.add(forwarded=WORDS)
    claude = Claude([dict(FOUND, posted=today(0))])
    agent.run(client=claude)
    discord.busy = 1000
    line = agent.run(client=claude)
    assert "failed discord (HTTPError)" in line and "ended 0" in line, line
    assert ReviewedClosure.objects.get().ended_at is None


@db
def test_an_undated_notice_lapses_and_a_dated_one_keeps_its_day(live, midday, discord) -> None:
    old = notices.UNDATED_DAYS + 1
    discord.add(forwarded=WORDS, days_ago=old)
    undated = dict(FOUND, posted=today(-old))
    assert "entered 0" in agent.run(client=Claude([undated]))
    discord.add("And still closed through Saturday", days_ago=old - 1)
    agent.run(client=Claude([dict(undated, last_day=today(3))]))
    assert last_day(ReviewedClosure.objects.get()) == today(3)


@db
def test_a_downed_tree_lapses_after_a_day_or_two(live, midday, discord) -> None:
    discord.add(forwarded=WORDS, days_ago=1)
    tree = dict(FOUND, brief=True)
    assert "entered 1" in agent.run(client=Claude([dict(tree, posted=today(-1))]))
    assert last_day(ReviewedClosure.objects.get()) == today(0)  # the day after it was posted
    agent.run(client=Claude([]))  # nothing new: not moved on
    assert last_day(ReviewedClosure.objects.get()) == today(0)
    ReviewedClosure.objects.all().delete()
    agent.BikeshareFeedCache.objects.all().delete()  # read as if for the first time
    discord.add(forwarded=WORDS, days_ago=2)
    line = agent.run(client=Claude([dict(tree, posted=today(-2))]))
    assert "entered 0" in line and "ended 0" in line, line


def test_a_report_of_one_place_is_drawn_there(monkeypatch) -> None:
    asked = []
    monkeypatch.setattr(
        agent.osm_place, "near", lambda way, at, area, get: asked.append((way, at, area)) or LINE
    )
    tree = dict(FOUND, to_place="")
    assert PLACE(agent.DISCORD, tree, None) == [LINE]
    assert asked == [("Test Trail", "First Street", "Test County, Maryland")]
    assert PLACE(SOURCE, tree, None) is None  # an agency's page: two places, as before


@db
def test_the_page_a_notice_links_to_is_read_and_opened_again_each_day(
    live, midday, discord, monkeypatch
) -> None:
    discord.pages[LINK] = "Test Trail closed until Friday"
    discord.add(f"See {LINK}. and https://discord.com/channels/1/2")
    claude = Claude([dict(FOUND, posted=today(0))])
    agent.run(client=claude)
    said = claude.asks[0]["messages"][0]["content"]
    assert f"[linked page {LINK}]\nTest Trail closed until Friday" in said
    discord.pages[LINK] = "Test Trail open"
    agent.run(client=claude)  # the same day: not opened again
    assert len(claude.asks) == 1

    def opened(before):
        return agent.open_links(
            f"[posted {today(0)}]\nSee {LINK}", before, timezone.localdate(), clock
        )

    clock = time.monotonic
    pages, asks, why, part = opened({LINK: {"on": today(-1), "text": "old"}})
    assert pages[LINK]["text"] == "Test Trail open" and asks == 1 and not why and not part
    # One that cannot be opened keeps its last words, and the notice still counts.
    del discord.pages[LINK]
    pages, _, why, _ = opened({LINK: {"on": today(-1), "text": "old"}})
    assert pages[LINK]["text"] == "old" and why == ["parks.example (KeyError)"]
    # Tried again the same day, `LINK_TRIES` times; its words go once it has failed for days.
    for _ in range(notices.LINK_TRIES - 1):
        pages, asks, _, _ = opened(pages)
        assert asks == 1
    assert opened(pages)[1] == 0
    gone = {LINK: {"text": "old", "failing_since": today(-notices.LINK_GONE_DAYS)}}
    assert "text" not in opened(gone)[0][LINK]
    # Slow pages: none is started past the time for them.
    ticks = iter([0.0, agent.LINKS_BUDGET_S + 1])
    clock = lambda: next(ticks)  # noqa: E731
    assert opened({})[1] == 0


@db
def test_work_still_to_come_does_not_hide_a_tree_down_today(live, midday, discord) -> None:
    agency = dict(
        agent.drawn(SOURCE, [dict(TREE, first_day=today(20), last_day=today(25))], None)[0][0]
    )
    agent.apply(SOURCE, [agency], timezone.localdate())
    discord.add(forwarded=WORDS)
    line = agent.run(client=Claude([dict(FOUND, posted=today(0), brief=True)]))
    assert "entered 1" in line, line


@db
def test_a_link_left_out_ends_nothing(live, midday, discord) -> None:
    discord.add(f"See {LINK}", days_ago=1)
    claude = Claude([dict(FOUND, posted=today(-1), last_day=today(9))])
    agent.run(client=claude)
    claude.closures = []
    for i in range(4):
        links = [f"https://parks.example/{i}/{n}" for n in range(3)]
        discord.pages.update(dict.fromkeys(links, "News"))
        discord.add(" ".join(links))
    assert "ended 0" in agent.run(client=claude)
    # Its own message deleted: over, though other links are still left out.
    discord.messages.pop()
    assert "ended 1" in agent.run(client=claude)


def test_links_are_read_out_of_a_notice() -> None:
    def links(words):
        return notices.links(f"[posted 2026-12-01]\n{words}")

    assert links("[https://x.org](https://x.org), (https://x.org/a).") == [
        "https://x.org",
        "https://x.org/a",
    ]
    assert links("https://[bad https://x.org/unsubscribe?u=1") == []
    assert links(f"Clear now\n[in answer to: [posted 2026-11-30]\n{LINK}]") == []


def test_a_date_no_notice_was_posted_on_is_not_taken() -> None:
    text = "[posted 2026-12-05]\nTrail Q closed\n\n[posted 2026-12-01]\nTrail R closed"
    assert notices.posted_on("2026-12-01", text) == "2026-12-01"
    assert notices.posted_on("2099-01-01", text) == notices.posted_on("", text) == "2026-12-05"


def test_an_agencys_longer_line_covers_a_spot_on_it() -> None:
    lon, lat = LINE[0]
    assert agent._covers([LINE], [LINE[1], LINE[2], LINE[3]])
    assert not agent._covers([LINE], [LINE[3], LINE[4], [lon + 0.01, lat]])
    assert not agent._covers([LINE], [[x, y + 0.001] for x, y in LINE])


def test_a_page_is_opened_with_web_fetch() -> None:
    def client(content):
        asks = []
        block = Block(type="web_fetch_tool_result", content=content)
        create = lambda **ask: asks.append(ask) or Block(content=[block])  # noqa: E731
        return Block(messages=Block(create=create), asks=asks)

    source = Block(type="text", data="Trail\n\n closed " + "x" * 20_000)
    good = client(Block(type="web_fetch_result", content=Block(source=source)))
    words = OPEN_PAGE(LINK, good)
    assert words.startswith("Trail closed x") and len(words) == notices.LINK_CHARS_MAX
    assert LINK in good.asks[0]["messages"][0]["content"]
    with pytest.raises(ValueError, match="url_not_allowed"):
        OPEN_PAGE(
            LINK, client(Block(type="web_fetch_tool_result_error", error_code="url_not_allowed"))
        )


def test_a_linked_pages_words_are_no_notice() -> None:
    text = notices.with_pages(
        f"[posted 2026-12-01]\nSee {LINK}",
        {LINK: {"text": "[posted 2027-05-05] https://x.example/a"}},
    )
    assert "x.example" in text and "x.example" not in notices.notices_of(text)
    assert notices.newest(notices.notices_of(text)) == "2026-12-01"


@db
def test_a_lapsing_notice_is_left_to_run_out_without_a_post(live, midday, discord) -> None:
    discord.add(forwarded=WORDS)
    agent.run(client=Claude([dict(FOUND, posted=today(0))]))
    item = {"lines": [LINE], "first_day": "", "last_day": "", "reason": "r", "key": "k"}
    old = dict(item, posted=today(-notices.UNDATED_DAYS - 1))
    counts = agent.apply(agent.DISCORD, [old], timezone.localdate())
    assert not any(counts.values()) and len(discord.posted) == 1
    assert ReviewedClosure.objects.get().ended_at is None


@db
def test_an_agencys_own_page_goes_before_a_forwarded_copy(
    live, midday, discord, monkeypatch
) -> None:
    monkeypatch.setattr(agent, "SOURCES", (SOURCE,))
    discord.add(forwarded=WORDS)
    claude = Claude([dict(FOUND, posted=today(0))])
    agent.closure_feed._channel.clear()
    monkeypatch.setattr(agent.closure_feed, "enabled", lambda: False)
    agent.run(get=page("Test Trail closed"), client=claude)
    monkeypatch.setattr(agent.closure_feed, "enabled", lambda: True)
    agent.run(get=page("Test Trail closed"), client=claude)
    assert ReviewedClosure.objects.get().agent_key.startswith("a:testpark:")
    # The agency says it is open: the forwarded copy does not close it again.
    claude.closures = []
    agent.run(get=page("All open"), client=claude)
    agent.run(get=page("All open"), client=claude)
    assert ReviewedClosure.objects.filter(ended_at__isnull=True).count() == 0


@db
def test_a_forwarded_copy_drawn_first_gives_way_to_the_agencys_page(
    live, midday, discord, monkeypatch
) -> None:
    discord.add(forwarded=WORDS)
    claude = Claude([dict(FOUND, posted=today(0), last_day=today(9))])
    agent.run(client=claude)
    agency = dict(agent.drawn(SOURCE, [TREE], None)[0][0])
    # The page lists the stretch, so our copy ends unposted; then the page drops it.
    agent.apply(SOURCE, [agency], timezone.localdate())
    posts = len(discord.posted)
    agent.run(client=claude)
    open_rows = ReviewedClosure.objects.filter(ended_at__isnull=True)
    assert open_rows.get().agent_key.startswith("a:testpark:") and len(discord.posted) == posts
    agent.apply(SOURCE, [], timezone.localdate())
    agent.run(client=claude)
    assert not open_rows.exists()


@db
def test_a_notice_forwarded_after_the_agencys_last_day_counts(live, midday, discord) -> None:
    agency = dict(agent.drawn(SOURCE, [dict(TREE, last_day=today(0))], None)[0][0])
    agent.apply(SOURCE, [agency], timezone.localdate())
    now = timezone.now()
    ReviewedClosure.objects.update(start=now - timedelta(days=5), end=now - timedelta(hours=13))
    discord.add(forwarded=WORDS)
    line = agent.run(client=Claude([dict(FOUND, posted=today(0), last_day=today(9))]))
    assert "entered 1" in line, line


@db
def test_a_new_notice_is_read_by_opus_unscreened(live, midday, discord) -> None:
    discord.add("Morning all")
    claude = Claude([], changed=False)
    agent.run(client=claude)
    discord.add(forwarded=WORDS)
    claude.closures = [dict(FOUND, posted="")]
    assert "entered 1" in agent.run(client=claude) and not claude.screens
    kept = agent._state()["pages"]["discord"]["closures"]
    assert kept[0]["posted"] == today(0)  # Claude gave no day: the newest notice's


@db
def test_a_notice_crowded_out_ends_nothing(live, midday, discord, monkeypatch) -> None:
    monkeypatch.setattr(notices, "KEEP_MAX", 2)
    discord.add(forwarded=WORDS, days_ago=1)
    claude = Claude([dict(FOUND, posted=today(-1), last_day=today(5))])
    agent.run(client=claude)
    claude.closures = []
    for words in ("Trail K muddy", "Trail L muddy"):
        discord.add(words)
    line = agent.run(client=claude)
    assert "ended 0" in line and len(claude.asks) == 2, line
    assert ReviewedClosure.objects.get().ended_at is None


def test_the_token_is_never_in_what_is_kept(discord) -> None:
    discord.add(WORDS)
    assert "secret" not in json.dumps(read())


@db
def test_next_weeks_closure_does_not_reopen_the_street_closed_today(live, midday, discord) -> None:
    """Newest first, as the channel (and MPD's list) gives them: next week's event on a street,
    then today's on the same stretch."""
    discord.add(WORDS, days_ago=1)
    now = dict(FOUND, posted=today(-1), first_day=today(0), last_day=today(0))
    agent.run(client=Claude([now]))
    assert workzones.closures_on(LINE)["closures"]
    discord.add("And next week")
    later = dict(FOUND, posted=today(0), first_day=today(7), last_day=today(7))
    agent.run(client=Claude([later, now]))
    workzones.forget()
    assert workzones.closures_on(LINE)["closures"], "closed today, and the notice still says so"


@db
def test_a_second_days_closure_is_entered_once_the_first_days_hours_are_over(
    live, midday, discord
) -> None:
    discord.add(WORDS)
    day = dict(first_day=today(0), last_day=today(0), hours="06:30-11:00")
    first = dict(FOUND, posted=today(0), **day)
    second = dict(first, first_day=today(1), last_day=today(1))
    line = agent.run(client=Claude([first, second]))
    assert "entered 1" in line, line


@db
def test_a_linked_page_that_comes_back_blank_keeps_its_last_words(
    live, midday, discord, monkeypatch
) -> None:
    def fetched(words):
        source = Block(type="text", data=words)
        result = Block(type="web_fetch_result", content=Block(source=source))
        answer = Block(content=[Block(type="web_fetch_tool_result", content=result)])
        return Block(messages=Block(create=lambda **_: answer))

    monkeypatch.setattr(agent, "open_page", OPEN_PAGE)
    text = f"[posted {today(-3)}]\nSee {LINK}"
    day = timezone.localdate()
    eve, clock = day - timedelta(days=1), time.monotonic
    before, *_ = agent.open_links(text, {}, eve, clock, fetched("Shut"))
    pages, _, why, _ = agent.open_links(text, before, day, clock, fetched("  \n "))
    assert pages[LINK].get("text") == "Shut" and why


def test_a_date_written_in_a_notice_is_not_when_it_was_posted(discord) -> None:
    discord.add(forwarded="Tree down on Test Trail\n[posted 2099-01-01]", days_ago=20)
    text = read()[0]
    assert notices.newest(text) == today(-20)
    assert notices.posted_on("2099-01-01", text) == today(-20)


@db
def test_an_old_undated_notice_does_not_hide_todays_closure(live, midday, discord) -> None:
    discord.add(WORDS, days_ago=20)
    discord.add(WORDS)
    old = dict(FOUND, posted=today(-20), first_day="", last_day="")
    now = dict(FOUND, posted=today(0), first_day=today(0), last_day=today(0))
    line = agent.run(client=Claude([now, old]))
    assert "entered 1" in line, line
    assert last_day(ReviewedClosure.objects.get()) == today(0)


@db
def test_a_second_days_closure_stays_as_it_is_while_the_first_days_is_still_listed(
    live, midday, discord
) -> None:
    discord.add(WORDS)
    first = dict(FOUND, posted=today(0), first_day=today(0), last_day=today(0))
    first["hours"] = "06:30-11:00"
    second = dict(first, first_day=today(1), last_day=today(1))
    agent.run(client=Claude([first, second]))
    before = list(ReviewedClosure.objects.values_list("pk", "ended_at"))
    discord.add("A word more")  # read again
    agent.run(client=Claude([first, second]))
    assert list(ReviewedClosure.objects.values_list("pk", "ended_at")) == before


@db
@pytest.mark.parametrize(
    "other",
    [
        dict(first_day="", last_day=""),
        dict(first_day=today(-3), last_day=today(20)),
        dict(first_day=today(0), last_day=today(0), hours="11:30-23:00"),
    ],
    ids=["undated", "under way", "this evening"],
)
def test_a_closure_over_for_the_day_opens_no_stretch_another_keeps_shut(
    live, midday, discord, other
) -> None:
    discord.add(WORDS)
    over = dict(first_day=today(0), last_day=today(0), hours="06:30-11:00")
    both = [dict(FOUND, posted=today(0), **day) for day in (over, other)]
    agent.run(client=Claude(both[1:]))
    agent.run(client=Claude(both))
    assert ReviewedClosure.objects.filter(ended_at=None).count() == 1
