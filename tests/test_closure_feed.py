"""The closure agent's posts to Discord #closure-feed (core.closure_feed): the owner, 2026-12-03,
"When a trail is automatically marked closed or open have it post in closure-feed on
routemaker". Discord is a stand-in here: nothing leaves the test."""

from __future__ import annotations

import urllib.error
from datetime import datetime
from types import SimpleNamespace

from core import closure_feed as feed
from routemaker import ridetime

ZONE = ridetime.ZONE
HOOK = "https://discord.example/api/webhooks/1/secret"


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
        "🚧 **Closed**: Pimmit View Park bridge closed: flood damage"
        " (Fairfax County Park Authority)",
        "Thu Dec 3 through Thu Dec 10",
        "Notice: <https://www.fairfaxcounty.gov/parks/park-alerts>",
        "Map: <https://beta.example.org/#at=-77.20030,38.91470>",
    ]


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


def test_off_without_a_webhook_and_a_failure_changes_nothing(settings, monkeypatch, caplog) -> None:
    sent = []
    monkeypatch.setattr(feed, "_post", lambda body: sent.append(body) or 204)
    change = [(closure(), True, False), (closure(), False, False)]
    settings.CLOSURE_FEED_WEBHOOK_URL = ""
    assert feed.post(change, ZONE) is False and not sent
    settings.CLOSURE_FEED_WEBHOOK_URL = HOOK
    assert feed.post([], ZONE) is False and not sent
    assert feed.post(change, ZONE) is True and len(sent) == 1  # one message for the page

    def down(body):
        raise urllib.error.URLError(HOOK)

    monkeypatch.setattr(feed, "_post", down)
    assert feed.post(change, ZONE) is False
    # Odd data does not stop the agent either.
    assert feed.post([(None, True, False)], ZONE) is False
    assert "secret" not in caplog.text  # the address is never logged
