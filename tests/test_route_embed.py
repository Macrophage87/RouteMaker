"""A shared route's map for other websites (core.route_embed, GET /embed/{id}).

It is the one page another site may frame; it shows only the line, stops and figures; and a route
that starts, ends or stops at its sharer's Home, or a link gone or turned off, shows no map.
"""

from __future__ import annotations

import json
import re
import secrets
from datetime import timedelta
from itertools import count
from pathlib import Path

import pytest
from django.test import Client
from django.utils import timezone

from core import route_embed, shared_routes
from core.models import MyGo, SharedRoute, User

db = pytest.mark.django_db(transaction=True)
_clients = count(1)

LINE = [[-77.03651 + i * 0.0001, 38.89768 + i * 0.0003, 10.0 + i * 0.5] for i in range(100)]
STOP = LINE[50][:2]


def row(**changes) -> SharedRoute:
    fields = {
        "id": secrets.token_hex(16),
        "name": "Home to <the> office",
        "line": LINE,
        "distance_m": 3340.0,
        "inputs": {
            "hash": "#q=plan-inputs",
            "points": [LINE[0][:2], STOP, LINE[-1][:2]],
            "preset": "group-ride",
        },
        "preview_image": True,
        **changes,
    }
    return SharedRoute.objects.create(**fields)


def get(path: str):
    return Client().get(path, HTTP_X_FORWARDED_FOR=f"198.51.100.{next(_clients) % 250}")


def data_of(response) -> dict:
    found = re.search(
        r'<script id="embed-data" type="application/json">(.*?)</script>', response.content.decode()
    )
    return json.loads(found.group(1))


def shows_nothing(response, status: int) -> None:
    body = response.content.decode()
    assert response.status_code == status
    assert "embed-data" not in body and "/s/" not in body and "-77.0" not in body
    assert response["Cache-Control"] == "no-store"


@db
def test_any_site_may_frame_it_and_nothing_else_of_the_site() -> None:
    page = get(f"/embed/{row().pk}")
    assert page.status_code == 200
    assert "X-Frame-Options" not in page
    assert "frame-ancestors *;" in page["Content-Security-Policy"]
    assert "form-action 'none'" in page["Content-Security-Policy"]
    assert not page.cookies
    # The base map's guard reads the page's Referer (Caddyfile /basemap/*).
    assert page["Referrer-Policy"] == "same-origin"
    for path in ("/privacy", "/routes/", "/network/", "/delete-account", "/auth/sign-in"):
        other = get(path)
        assert other["X-Frame-Options"] == "DENY", path
        assert "frame-ancestors *" not in other.get("Content-Security-Policy", ""), path


def test_no_other_page_is_let_out_of_the_framing_rule() -> None:
    # Django marks the response, not the view, so the views cannot be asked: the code is.
    src = Path(route_embed.__file__).parents[1]
    loose = re.compile(r"xframe_options_(?:exempt|sameorigin)|frame-ancestors (?!'none')")
    found = {p.name for p in src.rglob("*.py") if loose.search(p.read_text(encoding="utf-8"))}
    # test_site.py lets only our own pages frame it ('self'), and says nothing else (#2073).
    assert found == {"route_embed.py", "test_site.py"}
    ours = (src / "core/test_site.py").read_text(encoding="utf-8")
    assert "frame-ancestors 'self'\"" in ours and "SAMEORIGIN" in ours


@db
def test_it_shows_the_line_the_stops_and_the_figures_and_never_the_name() -> None:
    kept = row()
    page = get(f"/embed/{kept.pk}")
    data = data_of(page)
    assert data["line"][0] == [-77.03651, 38.89768] and len(data["line"]) == len(LINE)
    assert data["stops"] == [[round(v, 5) for v in STOP]]
    body = page.content.decode()
    assert "2.1 mi (3.3 km)" in body
    assert f'<a href="/s/{kept.pk}"' in body and '<base target="_blank">' in body
    assert "office" not in body and "plan-inputs" not in body


@pytest.mark.parametrize(
    "link, kept", [("#q=x&via=1&v=2", [2, 3]), ("#q=x&via=1,3", [2]), ("#q=x", [1, 2, 3])]
)
def test_a_dragged_point_is_not_numbered_as_a_stop(link: str, kept: list[int]) -> None:
    points = [LINE[i * 20][:2] for i in range(5)]
    shared = SharedRoute(line=LINE, inputs={"hash": link, "points": points})
    assert route_embed._stops(shared) == [points[i] for i in kept]


@db
def test_it_sends_the_ratings_the_line_is_drawn_from_and_no_words_of_the_answer() -> None:
    span = {"from_m": 0, "to_m": 900, "tier": 1, "facility": "path"}
    hazard = {"from_m": 5, "to_m": 9, "kinds": ["rails"], "road": "Elm Road", "text": "Rails."}
    kept = row(answer={"stress_spans": [{**span, "road": "Elm Road"}], "road_hazards": [hazard]})
    page = get(f"/embed/{kept.pk}?layers=stress")
    look = data_of(page)["route"]
    assert {key: look["stress_spans"][0][key] for key in span} == span
    assert look["road_hazards"] == [{"from_m": 5, "to_m": 9, "kinds": ["rails"]}]
    assert "Elm Road" not in page.content.decode()
    # A Mass Ride's rider capacity is left out, so the line is in the key's stress colors.
    mass = row(answer={"stress_spans": [{**span, "rpm": 90}]})
    assert "rpm" not in data_of(get(f"/embed/{mass.pk}"))["route"]["stress_spans"][0]
    # An opened file's ratings may be along another line than the file's.
    opened = row(source="gpx", answer={"stress_spans": [span]})
    assert data_of(get(f"/embed/{opened.pk}"))["route"] == {}
    # Junk a hand-made share may hold.
    junk = row(answer={"stress_spans": ["x", {}, span], "road_hazards": [{"from_m": 1}]})
    look = data_of(get(f"/embed/{junk.pk}"))["route"]
    assert len(look["stress_spans"]) == 1 and look["road_hazards"] == []
    # A route with no answer: the plain line.
    assert data_of(get(f"/embed/{row(answer=None).pk}"))["route"] == {}


def test_a_very_long_line_is_thinned_and_keeps_both_ends() -> None:
    line = [[i / 1e5, 1.0] for i in range(25_000)]
    sent = route_embed._line(line)
    assert len(sent) <= route_embed.MAX_POINTS + 1
    assert sent[0] == line[0] and sent[-1] == line[-1]


@db
def test_a_route_at_its_sharers_home_has_no_map() -> None:
    owner = User.objects.create(discord_user_id=98_001)
    for home, status in ((LINE[0], 404), (STOP, 404), (LINE[-1], 404), (LINE[25], 200)):
        MyGo.objects.update_or_create(
            user=owner, defaults={"home_lon": home[0], "home_lat": home[1]}
        )
        page = get(f"/embed/{row(owner=owner).pk}")
        assert page.status_code == status, home
        if status == 404:
            shows_nothing(page, 404)
    # Signed out, the sharer's page said so.
    shows_nothing(get(f"/embed/{row(preview_image=False).pk}"), 404)


@db
def test_a_link_gone_or_turned_off_has_no_map() -> None:
    shows_nothing(get(f"/embed/{secrets.token_hex(16)}"), 404)
    shows_nothing(get("/embed/not-an-id"), 404)
    old = timezone.now() - shared_routes.KEEP - timedelta(days=1)
    shows_nothing(get(f"/embed/{row(last_opened_at=old).pk}"), 404)
    off = row()
    shared_routes.revoke(off, timezone.now())
    page = get(f"/embed/{off.pk}")
    shows_nothing(page, 410)
    assert shared_routes.REVOKED in page.content.decode()


@db
def test_a_view_counts_as_an_open_at_most_once_a_day() -> None:
    now = timezone.now()
    stale, fresh = now - timedelta(days=200), now - timedelta(hours=2)
    a, b = row(last_opened_at=stale), row(last_opened_at=fresh)
    get(f"/embed/{a.pk}")
    get(f"/embed/{b.pk}")
    a.refresh_from_db()
    b.refresh_from_db()
    assert a.last_opened_at >= now
    assert b.last_opened_at == fresh
