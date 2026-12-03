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
        source_url="https://www.fairfaxcounty.gov/parks/park-alerts",
        lines=[[[-77.2004, 38.9147], [-77.2003, 38.9147], [-77.2002, 38.9147]]],
    )
    return SimpleNamespace(**{**base, **changes})


def test_a_closure_posts_what_when_the_notice_and_the_spot() -> None:
    body = feed.message(closure(), True, ZONE, "https://beta.example.org")
    assert body["content"].splitlines() == [
        "🚧 **Closed**: Pimmit View Park bridge closed: flood damage"
        " (Fairfax County Park Authority)",
        "Thu Dec 3 through Thu Dec 10",
        "Notice: <https://www.fairfaxcounty.gov/parks/park-alerts>",
        "Map: <https://beta.example.org/#at=-77.20030,38.91470>",
    ]
    assert body["allowed_mentions"] == {"parse": []}  # an agency's words ping nobody


def test_an_undated_closure_and_a_reopening_say_so() -> None:
    undated = feed.message(closure(start=None), True, ZONE, "", open_ended=True)["content"]
    assert "Until the agency reopens it" in undated and "Map:" not in undated
    reopened = feed.message(closure(), False, ZONE)["content"]
    assert reopened.startswith("✅ **Reopened**: Pimmit View Park bridge")
    assert "no longer lists it" in reopened and "through" not in reopened


def test_off_without_a_webhook_and_a_failure_changes_nothing(settings, monkeypatch, caplog) -> None:
    sent = []
    monkeypatch.setattr(feed, "_post", lambda body: sent.append(body) or 204)
    settings.CLOSURE_FEED_WEBHOOK_URL = ""
    assert feed.post(closure(), True, ZONE) is False and not sent
    settings.CLOSURE_FEED_WEBHOOK_URL = HOOK
    assert feed.post(closure(), True, ZONE) is True and len(sent) == 1

    def down(body):
        raise urllib.error.URLError(HOOK)

    monkeypatch.setattr(feed, "_post", down)
    assert feed.post(closure(), True, ZONE) is False
    assert "secret" not in caplog.text  # the address is never logged
