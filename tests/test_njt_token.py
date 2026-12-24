"""NJ TRANSIT's daily token (core.njt_token) and its feeds behind it (core.live_arrivals). Every
answer here is made up: nothing asks NJ TRANSIT, and the login's real answer is not yet known."""

from __future__ import annotations

import json
import logging
import threading
import urllib.parse
import urllib.request

import pytest
from test_live_arrivals import NOW, STANTON, Clock, feed, reply, schedule, stop, trip  # noqa: F401

from core import live_arrivals, njt_token
from core.models import BikeshareFeedCache

RAIL = live_arrivals.FeedConfig(
    "wmata-bus",
    "https://raildata.njtransit.com/api/GTFSRT/getTripUpdates",
    "Data: NJ TRANSIT, may not be real time",
    login="njt-rail",
)
LOGIN = njt_token.SERVICES["njt-rail"].login_url
BODY = feed(trip("b1", stop("1002", int(NOW) + 120), stop("1003", int(NOW) + 300)))
HOUR = 3600


@pytest.fixture(autouse=True)
def account(settings):
    settings.NJTRANSIT_USERNAME, settings.NJTRANSIT_PASSWORD = "rider-name", "pa&ss word"


class Njt:
    """A stand-in for one service: its login gives tok-1, tok-2, ...; its feed answers `body`."""

    def __init__(self, body=BODY) -> None:
        self.body, self.login = body, None
        self.asked: list[tuple[str, dict]] = []
        self.logins = 0
        self.clock = Clock()
        self.slow = 0.0

    def __call__(self, url, headers, timeout, form, download_s=live_arrivals.DOWNLOAD_S):
        self.asked.append((url, form))
        if url == LOGIN:
            self.logins += 1
            self.clock.now += self.slow
            if self.slow > download_s:  # as `read_body`
                raise live_arrivals.Unavailable("h: too slow")
            if self.login is not None:
                raise self.login
            return json.dumps({"Authenticated": "True", "UserToken": f"tok-{self.logins}"}).encode()
        found = self.body(form["token"]) if callable(self.body) else self.body
        if isinstance(found, Exception):
            raise found
        return found

    def worker(self, wall=NOW) -> live_arrivals.Feeds:
        """A worker with nothing in memory, at `wall`."""
        return live_arrivals.Feeds(
            self, self.clock, configs=lambda: {"wmata-bus": RAIL}, wall=lambda: wall
        )

    def read(self, wall=NOW):
        return self.worker(wall).reading(RAIL)


def row() -> BikeshareFeedCache:
    return BikeshareFeedCache.objects.get(key="njt-rail")


# --- The login's answer ----------------------------------------------------------------------


@pytest.mark.parametrize(
    "answer",
    [
        {"Authenticated": "True", "UserToken": "tok"},
        {"authenticated": True, "usertoken": " tok "},
        {"token": "tok"},
    ],
)
def test_a_token_is_found_in_the_likely_answers(answer) -> None:
    assert njt_token.token_in(json.dumps(answer).encode()) == "tok"


@pytest.mark.parametrize(
    "answer",
    [
        b"",
        b"<html>hush</html>",
        b"\xff\xfe",
        b'["hush"]',
        b'{"errorMessage": "hush"}',
        b'{"Authenticated": "False", "UserToken": "hush"}',
        b'{"UserToken": null}',
        b'{"UserToken": 5}',
    ],
)
def test_any_other_answer_is_no_token_and_is_not_repeated(answer) -> None:
    with pytest.raises(njt_token.NoToken) as error:
        njt_token.token_in(answer)
    assert "hush" not in str(error.value)


# --- One token for every worker --------------------------------------------------------------


def test_off_unless_the_name_and_the_password_are_both_set(settings) -> None:
    njt = Njt()
    settings.NJTRANSIT_PASSWORD = ""
    assert njt.read() is None and njt.asked == []


@pytest.mark.django_db
def test_one_login_serves_every_worker_until_the_token_is_nearly_a_day_old() -> None:
    njt = Njt()
    assert njt.read() is not None
    assert njt.asked == [
        (LOGIN, {"username": "rider-name", "password": "pa&ss word"}),
        (RAIL.url, {"token": "tok-1"}),
    ]
    assert njt.read(NOW + 22 * HOUR) is not None and njt.logins == 1
    assert njt.read(NOW + 23 * HOUR + 1) is not None and njt.logins == 2
    assert njt.asked[-1] == (RAIL.url, {"token": "tok-2"})
    # Kept sealed.
    assert "tok-" not in str(row().payload)


@pytest.mark.django_db
def test_a_token_sealed_under_another_key_is_no_token(settings) -> None:
    njt = Njt()
    njt.read()
    settings.NJTRANSIT_TOKEN_KEY = bytes(32)
    assert njt.read(NOW + 10) is None and njt.logins == 1
    assert njt.read(NOW + HOUR) is not None and njt.logins == 2


@pytest.mark.django_db
@pytest.mark.parametrize("refusal", [live_arrivals.Refused("h: HTTP 500"), b"<html>no</html>"])
def test_a_refused_token_is_renewed(refusal) -> None:
    njt = Njt()
    njt.read()
    njt.body = lambda token: refusal if token == "tok-1" else BODY
    assert njt.read(NOW + HOUR) is None and njt.logins == 1
    assert njt.read(NOW + HOUR + 30) is not None and njt.logins == 2


@pytest.mark.django_db
def test_a_brand_new_token_that_is_refused_is_kept_and_not_renewed_straight_away() -> None:
    njt = Njt(live_arrivals.Refused("h: HTTP 403"))
    for after in range(0, njt_token.FIRST_GAP_S, 30):
        assert njt.read(NOW + after) is None
    assert njt.logins == 1
    # The outage over, the same token works, with no login.
    njt.body = BODY
    assert njt.read(NOW + njt_token.FIRST_GAP_S - 1) is not None and njt.logins == 1


@pytest.mark.django_db
def test_an_outage_that_is_not_a_refusal_keeps_the_token() -> None:
    njt = Njt(live_arrivals.Unavailable("h: TimeoutError"))
    for after in range(0, 6 * HOUR, HOUR):
        assert njt.read(NOW + after) is None
    assert njt.logins == 1


@pytest.mark.django_db
def test_a_refusal_does_not_mark_the_token_another_worker_has_since_got() -> None:
    njt = Njt()
    njt.read()
    njt_token.refused("njt-rail", "an-older-token")
    assert row().payload["refused"] is False


@pytest.mark.django_db
@pytest.mark.parametrize("failing", ["login", "feed"])
def test_no_more_than_eight_logins_in_any_24_hours(failing) -> None:
    njt = Njt()
    if failing == "login":
        njt.login = live_arrivals.Unavailable("h: HTTP 500")
    else:
        njt.body = b"<html>down</html>"
    sent = []
    for after in range(0, 48 * HOUR, 300):
        before = njt.logins
        njt.read(NOW + after)
        sent += [after] * (njt.logins - before)
    assert max(sum(1 for t in sent if s <= t < s + 24 * HOUR) for s in sent) == 8
    # Each gap twice the last.
    assert [at // 60 for at in sent[:8]] == [0, 5, 15, 35, 75, 155, 315, 635]


@pytest.mark.django_db
def test_it_keeps_working_for_days_on_about_a_login_a_day() -> None:
    njt = Njt()
    assert all(njt.read(NOW + after) for after in range(0, 10 * 24 * HOUR, 2 * HOUR))
    assert njt.logins <= 11


@pytest.mark.django_db
def test_the_old_token_serves_its_last_hour_when_its_renewal_fails() -> None:
    njt = Njt()
    njt.read()
    njt.login = live_arrivals.Unavailable("h: TimeoutError")
    late = NOW + njt_token.KEEP_S
    assert njt.read(late) is None and njt.logins == 2
    assert njt.read(late + 30) is not None and njt.logins == 2
    assert njt.read(NOW + njt_token.DAY_S) is None


@pytest.mark.django_db
def test_the_two_services_count_and_keep_apart() -> None:
    for name in njt_token.SERVICES:
        njt_token.token(name, lambda url, form: b'{"UserToken": "tok"}', lambda: NOW)
    kept = BikeshareFeedCache.objects.filter(key__in=njt_token.SERVICES)
    assert [len(r.payload["logins"]) for r in kept] == [1, 1]
    # Neither's sealed token opens as the other's.
    rail = njt_token.SERVICES["njt-rail"]
    bus = BikeshareFeedCache.objects.get(key="njt-bus").payload["token"]
    assert njt_token._unseal(bus, rail) is None


@pytest.mark.django_db
def test_a_login_slower_than_a_card_waits_still_gives_its_token() -> None:
    njt = Njt()
    njt.slow = live_arrivals.BUDGET_S + 1
    assert njt.read() is not None
    assert njt.read(NOW + 30) is not None and njt.logins == 1


@pytest.mark.django_db(transaction=True)
def test_the_others_do_not_wait_for_the_one_login_which_is_counted_before_it_is_sent() -> None:
    from django.db import connections

    started, release, found = threading.Event(), threading.Event(), []

    def login(url, form):
        started.set()
        assert release.wait(10)
        return b'{"UserToken": "tok"}'

    def first():
        try:
            found.append(njt_token.token("njt-rail", login, lambda: NOW))
        finally:
            connections.close_all()

    thread = threading.Thread(target=first)
    thread.start()
    try:
        assert started.wait(10)
        assert row().payload["logins"] == [NOW]  # committed, the answer still to come
        with pytest.raises(njt_token.NoToken):
            njt_token.token("njt-rail", pytest.fail, lambda: NOW + 1)
    finally:
        release.set()
        thread.join(10)
    assert found == ["tok"]
    assert njt_token.token("njt-rail", pytest.fail, lambda: NOW + 2) == "tok"


@pytest.mark.django_db(transaction=True)
def test_a_cards_pool_thread_closes_its_database_connection(schedule, monkeypatch) -> None:  # noqa: F811
    from django.db import connections

    held = []
    real = live_arrivals.Feeds.reading

    def reading(self, config):
        found = real(self, config)
        held.append(connections["default"])  # the thread's own
        assert held[-1].connection is not None
        return found

    monkeypatch.setattr(live_arrivals.Feeds, "reading", reading)
    njt = Njt()
    configs = {"wmata-bus": RAIL}
    found = live_arrivals.arrivals(schedule, STANTON, True, NOW, njt.worker(), configs)
    assert [a.credit for a in found] == ["Data: NJ TRANSIT, may not be real time"]
    assert len(held) == 1 and held[0].connection is None


# --- Over the wire: only POST, only its own host, and nothing said -----------------------------


SECRETS = ("rider-name", "pa&ss", "pa%26ss", "tok-secret")


def wire(monkeypatch, answers):
    """Each request made, answered by `answers(request)`; urllib's redirects are its own."""
    asked = []

    def https_open(self, request):
        asked.append(request)
        found = answers(request)
        if isinstance(found, Exception):
            raise found
        return found

    monkeypatch.setattr(urllib.request.HTTPSHandler, "https_open", https_open)
    return asked


def logged_in(request):
    return reply(request.full_url, 200, b'{"Authenticated": "True", "UserToken": "tok-secret"}')


@pytest.mark.django_db
def test_the_login_and_the_feed_are_posted_as_forms(monkeypatch) -> None:
    asked = wire(
        monkeypatch,
        lambda r: logged_in(r) if r.full_url == LOGIN else reply(r.full_url, 200, BODY),
    )
    feeds = live_arrivals.Feeds(configs=lambda: {"wmata-bus": RAIL}, wall=lambda: NOW)
    assert feeds.reading(RAIL) is not None
    assert [(r.get_method(), r.full_url) for r in asked] == [("POST", LOGIN), ("POST", RAIL.url)]
    assert [dict(urllib.parse.parse_qsl(r.data.decode())) for r in asked] == [
        {"username": "rider-name", "password": "pa&ss word"},
        {"token": "tok-secret"},
    ]


@pytest.mark.django_db
@pytest.mark.parametrize("stage", ["login", "feed"])
@pytest.mark.parametrize("fault", [301, 303, 307, 308, 401, 500, "echo", ValueError, OSError])
def test_a_failure_says_no_secret_and_a_post_is_never_redirected(
    monkeypatch, caplog, stage, fault
) -> None:
    def answers(request):
        if stage == "feed" and request.full_url == LOGIN:
            return logged_in(request)
        words = f"{request.full_url} {request.data!r} tok-secret"
        if fault == "echo":
            return reply(request.full_url, 200, words.encode())
        if isinstance(fault, type):
            return fault(words)
        return reply(request.full_url, fault, words.encode(), Location=RAIL.url + "/elsewhere")

    asked = wire(monkeypatch, answers)
    feeds = live_arrivals.Feeds(configs=lambda: {"wmata-bus": RAIL}, wall=lambda: NOW)
    with caplog.at_level(logging.INFO):
        assert feeds.reading(RAIL) is None
    assert [r.full_url for r in asked] == [LOGIN, RAIL.url][: 1 if stage == "login" else 2]
    assert "live arrivals: wmata-bus: " in caplog.text
    assert not [s for s in SECRETS if s in caplog.text]


@pytest.mark.django_db
def test_the_login_goes_only_to_a_configured_feeds_host(monkeypatch) -> None:
    asked = wire(monkeypatch, logged_in)
    elsewhere = live_arrivals.FeedConfig("x", "https://feeds.example.org/x", "", login="njt-rail")
    feeds = live_arrivals.Feeds(configs=lambda: {"x": elsewhere}, wall=lambda: NOW)
    assert feeds.reading(elsewhere) is None and asked == []
