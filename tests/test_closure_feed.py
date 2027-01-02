"""The closure agent's posts to Discord #closure-feed (core.closure_feed): the owner, 2026-12-03,
"When a trail is automatically marked closed or open have it post in closure-feed on
routemaker". Discord is a stand-in here: nothing leaves the test."""

from __future__ import annotations

import urllib.error
from datetime import datetime
from types import SimpleNamespace

from core import closure_feed as feed
from routemaker import ridetime, zones

ZONE = ridetime.ZONE
TOKEN = "bot-token-secret"


def closure(**changes):
    base = dict(
        reason="Pimmit View Park bridge closed: flood damage (Fairfax County Park Authority)",
        start=datetime(2026, 12, 3, tzinfo=ZONE),
        end=datetime(2026, 12, 11, tzinfo=ZONE),
        open_ended=False,
        source_url="https://www.fairfaxcounty.gov/parks/park-alerts",
        lines=[[[-77.2004, 38.9147], [-77.2003, 38.9147], [-77.2002, 38.9147]]],
    )
    return SimpleNamespace(**{**base, **changes})


def test_a_closure_posts_what_when_the_notice_and_the_spot() -> None:
    text = feed.entry(closure(), True, ZONE, "https://beta.example.org")
    assert text.splitlines() == [
        "⛔ **Closed**: Pimmit View Park bridge: flood damage (Fairfax County Park Authority)",
        "Thu Dec 3 through Thu Dec 10",
        "Notice: <https://www.fairfaxcounty.gov/parks/park-alerts>",
        "Map: <https://beta.example.org/#at=-77.20030,38.91470>",
    ]


def test_a_one_day_event_is_not_construction_and_says_its_one_day() -> None:
    """The owner, 2026-12-31: "This is not construction, it's an event and it's only for one
    day", of a post that read "Closed: L Street NW closed: ..." and "Through Sat Jan 2"."""
    event = closure(
        reason="L Street NW closed: DC Government Swearing-In Ceremony (MPD)",
        start=datetime(2027, 1, 2, tzinfo=ZONE),
        end=datetime(2027, 1, 3, tzinfo=ZONE),
    )
    far = datetime(2026, 12, 31, 16, tzinfo=ZONE)
    assert feed.entry(event, True, ZONE, now=far).splitlines()[:2] == [
        "⛔ **Closed**: L Street NW: DC Government Swearing-In Ceremony (MPD)",
        "Sat Jan 2",
    ]
    # The day before, and earlier that day, it is not closed yet: its own icon and word.
    for now, lead in {
        datetime(2027, 1, 1, 0, 5, tzinfo=ZONE): "🕒 **Closes tomorrow**: L Street NW: ",
        datetime(2027, 1, 2, tzinfo=ZONE): "⛔ **Closed**: ",
    }.items():
        assert feed.entry(event, True, ZONE, now=now).startswith(lead), now
    event.start = datetime(2027, 1, 2, 9, tzinfo=ZONE)
    event.end = datetime(2027, 1, 2, 19, tzinfo=ZONE)
    early = feed.entry(event, True, ZONE, now=datetime(2027, 1, 2, 7, tzinfo=ZONE))
    assert early.startswith("🕒 **Closes today 9 am**: ")
    assert early.splitlines()[1] == "Sat Jan 2, 9 am to 7 pm"
    bare = feed.entry(closure(reason="Trail M closed (NPS)"), True, ZONE)
    assert bare.startswith("⛔ **Closed**: Trail M (NPS)\n")


def test_undated_far_dated_and_reopened_closures_say_so() -> None:
    undated = feed.entry(closure(start=None), True, ZONE, "", undated=True)
    assert undated.splitlines()[1] == "Until the agency reopens it" and "Map:" not in undated
    later = feed.entry(closure(start=datetime(2026, 12, 9, tzinfo=ZONE)), True, ZONE, undated=True)
    assert later.splitlines()[1] == "From Wed Dec 9 until the agency reopens it"
    # Kept 28 days ahead though the agency's day is further: "at least".
    far = feed.entry(closure(start=None, open_ended=True), True, ZONE)
    assert far.splitlines()[1] == "Through at least Thu Dec 10"
    reopened = feed.entry(closure(), False, ZONE)
    assert reopened.startswith("✅ **Reopened**: Pimmit View Park bridge")
    assert reopened.splitlines()[1] == "No longer listed by the agency"


def test_a_pages_changes_go_in_as_few_posts_as_fit() -> None:
    bodies = feed.messages(["a" * 900, "b" * 900, "c" * 900])
    assert [len(b["content"]) for b in bodies] == [1802, 900]
    assert all(
        b["allowed_mentions"] == {"parse": []} for b in bodies
    )  # an agency's words ping nobody


def test_off_without_the_bots_token_and_a_failure_changes_nothing(
    settings, monkeypatch, caplog
) -> None:
    sent = []
    monkeypatch.setattr(feed, "_post", lambda body: sent.append(body) or 204)
    change = [(closure(), True, False), (closure(), False, False)]
    settings.CLOSURE_FEED_BOT_TOKEN = ""
    assert feed.post(change, lambda closure: ZONE) is False and not sent
    settings.CLOSURE_FEED_BOT_TOKEN = TOKEN
    assert feed.post([], lambda closure: ZONE) is False and not sent
    assert (
        feed.post(change, lambda closure: ZONE) is True and len(sent) == 1
    )  # one message for the page

    def down(body):
        raise urllib.error.URLError(TOKEN)

    monkeypatch.setattr(feed, "_post", down)
    assert feed.post(change, lambda closure: ZONE) is False
    # Odd data does not stop the agent either.
    assert feed.post([(None, True, False)], lambda closure: ZONE) is False
    assert "secret" not in caplog.text  # the token is never logged


def test_the_channel_is_found_by_name_among_the_bots_servers(settings, monkeypatch) -> None:
    calls = []
    answers = {
        "/users/@me/guilds": [{"id": "1"}],
        "/guilds/1/channels": [
            {"id": "7", "type": 0, "name": "general"},
            {"id": "9", "type": 0, "name": "closure-feed"},
            {"id": "8", "type": 4, "name": "closure-feed"},  # a category, not a text channel
        ],
    }
    monkeypatch.setattr(feed, "_channel", {})
    monkeypatch.setattr(
        feed, "_call", lambda method, path, body=None: calls.append(path) or answers.get(path)
    )
    settings.CLOSURE_FEED_CHANNEL = "closure-feed"
    assert feed.channel_id() == "9"
    assert feed.channel_id() == "9" and len(calls) == 2  # found once a process
    settings.CLOSURE_FEED_CHANNEL = "1234"
    assert feed.channel_id() == "1234"  # an id is taken as it is
    settings.CLOSURE_FEED_CHANNEL = "missing"
    try:
        feed.channel_id()
    except LookupError:
        pass
    else:
        raise AssertionError("a channel that is not there was found")
    monkeypatch.setattr(feed, "_channel", {})
    settings.CLOSURE_FEED_CHANNEL = "closure-feed"
    posted = []
    monkeypatch.setattr(
        feed,
        "_call",
        lambda method, path, body=None: posted.append((method, path)) or answers.get(path),
    )
    assert feed._post({"content": "x"}) == 200
    assert posted[-1] == ("POST", "/channels/9/messages")


def test_a_closure_not_on_the_map_says_what_when_and_its_notice() -> None:
    text = "Mount Vernon Trail closed, Four Mile Run to 3rd Street: rebuild (NPS)"
    url = "https://www.nps.gov/gwmp/"
    assert feed.unplaced_entry(text, "2026-12-22", "", url).splitlines() == [
        f"⚠️ **Not on the map**: {text}",
        "From Tue Dec 22, no last day given",
        f"Notice: <{url}>",
    ]
    days = {
        ("2026-12-22", "2026-12-24"): "Tue Dec 22 through Thu Dec 24",
        ("2026-12-22", "2026-12-22"): "Tue Dec 22",
        ("", "2026-12-24"): "Through Thu Dec 24",
    }
    for (first, last), said in days.items():
        assert feed.unplaced_entry(text, first, last, "").splitlines()[1:] == [said]
    assert feed.unplaced_entry(text, "", "", "").count("\n") == 0


def test_unplaced_closures_discord_did_not_take_are_counted_out(settings, monkeypatch) -> None:
    settings.CLOSURE_FEED_BOT_TOKEN = TOKEN
    sent = []

    def second_refused(body):
        sent.append(body["content"])
        return 429 if len(sent) == 2 else 200

    monkeypatch.setattr(feed, "_post", second_refused)
    rows = [("x" * 900, "", "", "")] * 5
    assert feed.post_unplaced(rows) == 2 and len(sent) == 2  # two fit one message
    sent.clear()
    monkeypatch.setattr(feed, "_post", lambda body: sent.append(body) or 200)
    assert feed.post_unplaced(rows) == 5 and len(sent) == 3
    assert feed.post_unplaced([]) == 0


def test_a_central_closure_posts_its_own_hours() -> None:
    central = zones.CENTRAL
    event = closure(
        start=datetime(2027, 7, 6, 6, 30, tzinfo=central),
        end=datetime(2027, 7, 6, 19, tzinfo=central),
    )
    text = feed.entry(event, True, central, now=datetime(2027, 7, 6, 5, tzinfo=central))
    assert text.startswith("🕒 **Closes today 6:30 am CT**: ")
    assert text.splitlines()[1] == "Tue Jul 6, 6:30 am to 7 pm CT"
