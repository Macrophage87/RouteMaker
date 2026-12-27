"""The test site's address goes to an instance admin and to nobody else (core.test_site)."""

from __future__ import annotations

import itertools

import pytest
from django.http import HttpResponse
from django.test import Client
from django.utils import timezone

from core import test_site
from core.models import Session, User

ADDRESS = "https://box.example.net"
SECRET = "box.example"
_next_id = itertools.count(770_000)


def signed_in(*, admin: bool) -> Client:
    user = User.objects.create(discord_user_id=next(_next_id), is_instance_admin=admin)
    client = Client()
    client.force_login(user)
    now = timezone.now()
    Session.objects.create(
        session_key=client.session.session_key,
        user=user,
        issued_epoch=user.session_epoch,
        created_at=now,
        last_seen_at=now,
    )
    return client


def test_only_a_site_s_address_is_taken(settings) -> None:
    for good in (ADDRESS, ADDRESS + "/", " HTTPS://Box.example.net "):
        settings.TEST_SITE_URL = good
        assert test_site.address() == ADDRESS
    for bad in (
        "",
        "http://box.example.net",
        "https://box.example.net/x",
        "https://box.example.net; script-src *",
        "https://box.example.net\r\nX-A: b",
        "https://*.example.net",
        "https://u@box.example.net",
        "<b>",
    ):
        settings.TEST_SITE_URL = bad
        assert test_site.address() == ""
        assert "connect-src 'none'" in test_site.page()["Content-Security-Policy"]


def _everything(response: HttpResponse) -> str:
    return response.content.decode() + str(response.serialize_headers())


@pytest.mark.django_db
def test_anonymous_and_ordinary_accounts_get_no_address(settings) -> None:
    settings.TEST_SITE_URL = ADDRESS
    for client, status in ((Client(), 401), (signed_in(admin=False), 403)):
        for path in ("/api/test-site", "/api/me"):
            answer = client.get(path)
            assert SECRET not in _everything(answer)
            assert answer.status_code == (status if path == "/api/test-site" else 200)


@pytest.mark.django_db
def test_an_instance_admin_gets_a_page_that_may_ask_that_address_alone(settings) -> None:
    settings.TEST_SITE_URL = ADDRESS
    admin = signed_in(admin=True)
    answer = admin.get("/api/test-site")
    assert answer.status_code == 200
    assert f"<p>{ADDRESS}</p>" in answer.content.decode()
    policy = answer["Content-Security-Policy"]
    assert f"default-src 'none'; connect-src {ADDRESS};" in policy
    assert "frame-ancestors 'self'" in policy and answer["X-Frame-Options"] == "SAMEORIGIN"
    assert answer["Cache-Control"] == "no-store"
    # The answer every page asks for does not carry it, an admin's own included.
    assert SECRET not in _everything(admin.get("/api/me"))
    assert admin.get("/api/test-site", HTTP_SEC_FETCH_SITE="cross-site").status_code == 403

    settings.TEST_SITE_URL = ""
    assert "<p></p>" in admin.get("/api/test-site").content.decode()
