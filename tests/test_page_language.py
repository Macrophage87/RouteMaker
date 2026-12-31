"""The sign-in pages and an embedded map's page in Spanish (core.page_language), without a database:
the views are called with the rate limit and the account's sign-ins stood in for."""

from __future__ import annotations

import re
from types import SimpleNamespace

import pytest
from django.contrib.sessions.backends.signed_cookies import SessionStore
from django.test import RequestFactory

from core import page_language, ratelimit, route_embed, share_preview, sign_in_views
from routemaker import lang

ENGLISH = re.compile(
    r"\b(?:the|sign|account|link|linked|not|with|any|back|this|your|open|map|climb)\b", re.I
)


def words(response) -> str:
    """What the page shows and names, its styles and addresses left out."""
    html = re.sub(r"<style>.*?</style>", "", response.content.decode(), flags=re.S)
    labels = re.findall(r'(?:aria-label|alt)="([^"]*)"', html)
    return " | ".join([re.sub(r"<[^>]+>", " ", html), *labels])


@pytest.fixture
def ask(monkeypatch):
    monkeypatch.setattr(ratelimit, "hit", lambda *_: SimpleNamespace(allowed=True, retry_after_s=0))
    monkeypatch.setattr(sign_in_views, "available", lambda _p: True)
    monkeypatch.setattr(sign_in_views, "linked", lambda _u: ["discord", "google"])

    def call(view, path, language="", signed_in=False, session=None, **kwargs):
        request = RequestFactory().get(path, HTTP_ACCEPT_LANGUAGE=language)
        request.session = SessionStore()
        request.session.update(session or {})
        request.user = SimpleNamespace(is_authenticated=signed_in, is_active=True, pk=1)
        return view(request, **kwargs)

    return call


@pytest.mark.parametrize(
    "header, chosen, expected",
    [
        ("es-US,es;q=0.9,en;q=0.8", None, "es"),
        ("en-US,en;q=0.9,es;q=0.8", None, "en"),
        ("fr-FR,es;q=0.8,en;q=0.5", None, "es"),
        ("fr", None, "en"),
        ("", None, "en"),
        ("en-US", "es", "es"),
        ("es-US", "en", "en"),
        ("es-US", "fr", "en"),
    ],
)
def test_the_apps_choice_first_then_the_browsers(header, chosen, expected):
    request = RequestFactory().get("/", HTTP_ACCEPT_LANGUAGE=header)
    assert page_language.page_language(request, chosen) == expected


def test_the_choice_of_sign_ins_in_spanish(ask):
    page = ask(sign_in_views.choose, "/auth/sign-in?lang=es&next=/x")
    html = page.content.decode()
    assert '<html lang="es">' in html and "<h1>Inicie sesión en RouteMaker</h1>" in html
    assert ">Iniciar sesión con Google</a>" in html
    # Its links carry the language on.
    assert 'href="/auth/google/start?next=%2Fx&amp;lang=es"' in html
    assert not ENGLISH.search(words(page))
    english = ask(sign_in_views.choose, "/auth/sign-in").content.decode()
    assert '<html lang="en">' in english and 'href="/auth/google/start"' in english


def test_the_sign_in_methods_in_spanish(ask):
    page = ask(sign_in_views.sign_ins, "/auth/sign-ins?lang=es", signed_in=True)
    html = page.content.decode()
    assert "Google: vinculado" in html and "Apple: no vinculado" in html
    assert 'aria-label="Desvincular Google">Desvincular</button>' in html
    assert '<input type="hidden" name="lang" value="es">' in html
    assert not ENGLISH.search(words(page))
    plain = ask(sign_in_views.sign_ins, "/auth/sign-ins", signed_in=True).content.decode()
    assert 'name="lang"' not in plain and 'aria-label="Unlink Google">Unlink</button>' in plain


def test_back_from_the_provider_the_language_is_the_one_it_was_started_in(ask):
    kept = {sign_in_views.PENDING_KEY: {"provider": "apple", "lang": "es"}}
    page = ask(
        sign_in_views.provider_callback, "/auth/google/callback", session=kept, provider="google"
    )
    assert page.status_code == 400
    assert "El inicio de sesión se canceló o no terminó. No se cambió nada." in words(page)


def test_an_embedded_map_in_spanish(ask, monkeypatch):
    row = SimpleNamespace(
        pk="ab", source="plan", inputs={"preset": "group-ride"}, distance_m=3340.0, answer=None,
        line=[[-77.0, 38.9], [-77.01, 38.91]], last_opened_at=route_embed.timezone.now(),
    )  # fmt: skip
    monkeypatch.setattr(share_preview, "_live_row", lambda _id: (row, 200))
    monkeypatch.setattr(share_preview, "climb_of", lambda _row: 30.0)
    monkeypatch.setattr(route_embed, "embeddable", lambda _row: True)
    page = ask(route_embed.embed_page, "/embed/ab", "es-MX", route_id="ab")
    html = page.content.decode()
    assert '<html lang="es">' in html and ">Abrir en RouteMaker</a>" in html
    assert "2.1 mi (3.3 km) · 98 ft (30 m) de subida" in html
    assert "<title>Paseo en grupo, 2.1 mi (3.3 km) | RouteMaker</title>" in html
    assert page["Vary"] == "Accept-Language"
    english = ask(route_embed.embed_page, "/embed/ab", route_id="ab").content.decode()
    assert '<html lang="en">' in english and ">Open in RouteMaker</a>" in english
    monkeypatch.setattr(share_preview, "_live_row", lambda _id: (None, 410))
    gone = ask(route_embed.embed_page, "/embed/ab", "es", route_id="ab")
    assert "El dueño desactivó este enlace." in words(gone)


def test_every_ride_type_of_an_embed_has_its_spanish():
    from routemaker.lang_es_plan import ES_PLAN

    assert [name for name in share_preview.RIDE_NAMES.values() if name not in ES_PLAN] == []
    assert lang.language() == "en"
