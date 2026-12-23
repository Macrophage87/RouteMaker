"""Featured routes posts (core.route_posts; the owner, 2026-10-19 and 2026-10-24: "each blog post as
a shareable website where the seen thumbnail is the map").

A post is written in the admin by an instance admin, from one of their saved routes, which is
copied then (owned by no account, kept permanently, no weight). Its page has, in this order, the
title, the row of figures, the map, the four buttons, the elevation and stress charts, the
description, who it is for and the highlighted sections; its link preview's picture is the map an
admin's browser sent, else the route's line drawing. Drafts are admins' only, withdrawn posts say
so, and seasonal posts lead the list in season and wait in a fold out of it.
"""

from __future__ import annotations

import base64
import importlib
import json
import re
import struct
from datetime import date
from decimal import Decimal
from itertools import count
from pathlib import Path

import pytest
from django.conf import settings
from django.core.exceptions import ValidationError
from django.test import Client
from django.utils import timezone

from core import route_posts, share_preview
from core.models import (
    AuditLogEntry,
    MyGo,
    RoutePost,
    RoutePostPhoto,
    RoutePostSection,
    SavedRoute,
    Session,
    SharedRoute,
    User,
)

REPO = Path(__file__).resolve().parents[1]
db = pytest.mark.django_db(transaction=True)
_ids = count(98000)

START = (-77.0365, 38.8977)
LINE = [[START[0] + i * 0.0004, START[1] + i * 0.0003, 10.0 + i] for i in range(60)]
ANSWER = {
    "geometry": {"type": "LineString", "coordinates": [p[:2] for p in LINE]},
    "distance_m": 3218.7,
    "duration_s": 840.0,
    "climb_m": 59.0,
    "descent_m": 0.0,
    "preset": "group-ride",
    "stress_m": {"1": 2000.0, "2": 1218.7},
    "dials": {"stress": 50, "hills": 0, "system_weight_kg": 92.0},
    "effort_m": 3400.0,
    "candidates": [{"distance_m": 1}],
}
INPUTS = {
    "hash": f"#p={START[0]},{START[1]};{LINE[-1][0]},{LINE[-1][1]}&preset=group-ride",
    "points": [list(START), LINE[-1][:2]],
    "preset": "group-ride",
    "dials": {"stress": 50},
}


def make_user(**fields) -> User:
    return User.objects.create(discord_user_id=next(_ids), **fields)


def signed_in(user: User) -> Client:
    client = Client(enforce_csrf_checks=True)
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


def saved_route(user: User, **changes) -> SavedRoute:
    fields = {
        "name": "Mall loop",
        "source": "plan",
        "line": LINE,
        "distance_m": 3218.7,
        "inputs": INPUTS,
        "answer": ANSWER,
    }
    return SavedRoute.objects.create(user=user, **{**fields, **changes})


def make_post(author: User | None = None, **changes) -> RoutePost:
    author = author or make_user(is_instance_admin=True)
    fields = {
        "slug": "mall-loop",
        "title": "A loop round the Mall",
        "abstract": "Flat and calm.\n\nGood in the morning.",
        "audience": "New riders & families.",
        "status": RoutePost.Status.PUBLISHED,
        "author": author,
        "published_at": timezone.now(),
    }
    post = RoutePost(**{**fields, **changes})
    route_posts.freeze(post, saved_route(author))
    post.save()
    return post


# ---- Seasons ----


@db
def test_each_view_reads_only_the_heavy_fields_it_serves() -> None:
    """A photo or an upload reads neither the post's link picture nor the shared route; the page
    and the GPX read the route but not its stored GPX or picture; the list no pictures."""
    post = make_post()
    RoutePost.objects.filter(pk=post.pk).update(thumbnail=b"jpeg", thumbnail_key="k")

    bare = route_posts._post(post.slug)
    assert "thumbnail" in bare.get_deferred_fields()
    assert not RoutePost.route.is_cached(bare)

    page = route_posts._post(post.slug, route=True)
    assert RoutePost.route.is_cached(page)
    assert {"gpx", "preview_png"} <= page.route.get_deferred_fields()
    assert "line" not in page.route.get_deferred_fields()
    assert "thumbnail" in page.get_deferred_fields()

    assert bytes(route_posts._post(post.slug, thumbnail=True).thumbnail) == b"jpeg"

    shown, _later = route_posts.listed(timezone.localdate())
    assert [p.pk for p in shown] == [post.pk]
    assert "thumbnail" in shown[0].get_deferred_fields()


def season(start: str, end: str) -> RoutePost:
    return RoutePost(season_start=start, season_end=end)


def test_a_season_window_and_one_that_wraps_past_new_year() -> None:
    blossoms = season("03-20", "04-15")
    assert route_posts.in_season(blossoms, date(2027, 4, 1))
    assert not route_posts.in_season(blossoms, date(2027, 4, 16))
    lights = season("12-01", "01-06")
    assert route_posts.in_season(lights, date(2026, 12, 25))
    assert route_posts.in_season(lights, date(2027, 1, 6))
    assert not route_posts.in_season(lights, date(2027, 2, 1))
    assert route_posts.in_season(season("", ""), date(2027, 1, 1)) is None
    assert route_posts.season_words(blossoms) == "Best 20 Mar to 15 Apr"


@pytest.mark.parametrize("value", ["3-20", "13-01", "02-30", "aa-bb", ""])
def test_a_season_day_is_a_real_month_and_day(value: str) -> None:
    assert route_posts.season_day(value) is None
    assert route_posts.season_day("02-29") == (2, 29)


# ---- Picking the route ----


@db
def test_the_route_is_copied_owned_by_no_one_kept_for_good_and_without_weight() -> None:
    post = make_post()
    row = post.route
    assert row.owner_id is None and row.keep == "forever" and row.preview_image
    key = post.stats[route_posts.RIDE_KEY]
    assert row.line == LINE and row.inputs == {**INPUTS, "hash": f"{INPUTS['hash']}&k={key}"}
    assert row.answer["dials"]["system_weight_kg"] is None and row.answer["effort_m"] is None
    assert row.answer["candidates"] is None
    assert post.stats["distance_m"] == 3218.7 and post.stats["preset"] == "group-ride"
    assert (post.start_lon, post.start_lat) == (LINE[0][0], LINE[0][1])


@db
def test_a_route_with_no_planned_answer_or_from_home_is_refused() -> None:
    author = make_user(is_instance_admin=True)
    assert "Plan this route" in route_posts.route_problem(saved_route(author, answer=None), author)
    assert route_posts.route_problem(saved_route(author), author) is None
    MyGo.objects.create(user=author, home_lat=START[1], home_lon=START[0])
    assert "Home" in route_posts.route_problem(saved_route(author), author)


# ---- The page ----


@db
def test_the_page_is_laid_out_as_the_owner_asked() -> None:
    post = make_post()
    RoutePostSection.objects.create(post=post, position=2, heading="Coffee", body="At the end.")
    RoutePostSection.objects.create(post=post, position=1, heading="The Mall", body="Wide paths.")
    response = Client().get("/routes/mall-loop")
    assert response.status_code == 200
    body = response.content.decode()
    order = [
        "<h1>A loop round the Mall</h1>",
        'class="figures"',
        'id="post-map"',
        route_posts.OPEN_LABEL,
        route_posts.GPX_LABEL,
        route_posts.GARMIN_LABEL,
        route_posts.WAHOO_LABEL,
        'id="post-charts"',
        "About this ride",
        "Who it's for",
        "The Mall",
        "Coffee",
    ]
    places = [body.index(part) for part in order]
    assert places == sorted(places)
    assert "<p>Flat and calm.</p><p>Good in the morning.</p>" in body
    assert "New riders &amp; families." in body
    figures = dict(re.findall(r"<dt>([^<]+)</dt><dd>([^<]+)</dd>", body))
    assert figures == {
        "Distance": "2.0 mi (3.2 km)",
        "Climb": "194 ft (59 m)",
        "Descent": "0 ft (0 m)",
        "Riding time": "14 min",
        "Ride type": "Group Ride",
    }
    assert f'href="/s/{post.route_id}#p=' in body and f"&amp;route={post.route_id}" in body
    assert 'href="/routes/mall-loop/route.gpx" download' in body
    assert '<script type="module" src="/post.js"></script>' in body
    assert response["Content-Security-Policy"].startswith("default-src 'self'; script-src 'self'")
    assert 'system_weight_kg": 92' not in body


def test_a_sections_stretch_is_cut_from_the_line_at_its_miles_on_the_routes_own_distance() -> None:
    # 2.0 mi of route over a line of 59 equal steps: mile 0.5 to 1.0 is the line's second quarter.
    stretch = route_posts.section_line(LINE, 2 * 1609.344, 0.5, 1.0)
    assert stretch[0] == pytest.approx([LINE[0][0] + 59 * 0.0004 / 4, LINE[0][1] + 59 * 0.0003 / 4])
    assert stretch[-1] == pytest.approx(
        [LINE[0][0] + 59 * 0.0004 / 2, LINE[0][1] + 59 * 0.0003 / 2]
    )
    assert all(len(p) == 2 for p in stretch) and len(stretch) > 10
    # Past the end it stops at the finish; wholly past it, or backwards, there is none.
    assert route_posts.section_line(LINE, 2 * 1609.344, 1.5, 9.0)[-1] == pytest.approx(LINE[-1][:2])
    assert route_posts.section_line(LINE, 2 * 1609.344, 3.0, 4.0) == []
    assert route_posts.section_line(LINE, 2 * 1609.344, 1.0, 0.5) == []
    assert route_posts.section_line(LINE, 2 * 1609.344, None, None) == []


@db
def test_a_section_with_a_stretch_has_a_small_map_of_it_and_says_where_it_is() -> None:
    post = make_post()
    for position, (heading, start, end) in enumerate(
        [
            ("First", "0.5", "1.0"),
            ("No map", None, None),
            ("Off the end", "3", "4"),
            ("Last", "1.5", "9"),
        ]
    ):
        RoutePostSection.objects.create(
            post=post,
            position=position,
            heading=heading,
            body="Wide paths.",
            start_mi=start and Decimal(start),
            end_mi=end and Decimal(end),
        )
    body = Client().get("/routes/mall-loop").content.decode()
    assert body.count('class="section-map"') == 2
    assert (
        '<h3>First</h3><figure class="section-map" data-section="0">'
        "<figcaption>Mile 0.5 to 1.0 (km 0.8 to 1.6)</figcaption></figure><p>Wide paths.</p>"
    ) in body
    # A stretch past the finish is said, as it is drawn, to end there.
    assert (
        '<h3>Last</h3><figure class="section-map" data-section="1">'
        "<figcaption>Mile 1.5 to 2.0 (km 2.4 to 3.2)</figcaption></figure>"
    ) in body
    assert "<h3>No map</h3><p>" in body and "<h3>Off the end</h3><p>" in body
    data = json.loads(re.search(r'id="post-data"[^>]*>(.*?)</script>', body).group(1))
    lines = data["sections"]
    assert len(lines) == 2
    assert lines[0][0] == pytest.approx(route_posts.section_line(LINE, 3218.7, 0.5, 1.0)[0])
    assert lines[1][-1] == pytest.approx(LINE[-1][:2])
    with pytest.raises(ValidationError):
        RoutePostSection(post=post, heading="Half", start_mi=Decimal("1")).full_clean()
    with pytest.raises(ValidationError):
        RoutePostSection(
            post=post, heading="Back", start_mi=Decimal("2"), end_mi=Decimal("1")
        ).full_clean()


@db
def test_the_link_preview_is_the_map_once_an_admin_made_it() -> None:
    post = make_post()
    tags = dict(
        re.findall(
            r'<meta (?:property|name)="([^"]+)" content="([^"]*)"',
            Client().get("/routes/mall-loop", secure=True).content.decode(),
        )
    )
    assert tags["og:title"] == "A loop round the Mall"
    assert tags["og:image"].endswith(f"/s/{post.route_id}/preview.png")
    assert tags["twitter:card"] == "summary_large_image"
    post.thumbnail, post.thumbnail_key = jpeg(1200, 630), "abc123"
    post.save()
    body = Client().get("/routes/mall-loop").content.decode()
    assert 'og:image" content="http://testserver/routes/mall-loop/thumbnail.jpg?v=abc123"' in body
    assert Client().get("/routes/mall-loop/thumbnail.jpg")["Content-Type"] == "image/jpeg"


@db
def test_drafts_are_for_admins_withdrawn_posts_say_so_and_unlisted_ones_are_not_indexed() -> None:
    admin = make_user(is_instance_admin=True)
    post = make_post(admin, status=RoutePost.Status.DRAFT)
    assert Client().get("/routes/mall-loop").status_code == 404
    assert Client().get("/routes/mall-loop/route.gpx").status_code == 404
    page = signed_in(admin).get("/routes/mall-loop")
    assert page.status_code == 200 and route_posts.DRAFT_NOTE.encode() in page.content
    assert route_posts.THUMBNAIL_LABEL.encode() in page.content
    assert page["Cache-Control"] == "no-store"
    rider = signed_in(make_user()).get("/routes/mall-loop")
    assert rider.status_code == 404
    post.status = RoutePost.Status.UNLISTED
    post.save()
    page = Client().get("/routes/mall-loop")
    assert page.status_code == 200 and page["X-Robots-Tag"] == "noindex"
    assert route_posts.THUMBNAIL_LABEL.encode() not in page.content
    post.status = RoutePost.Status.WITHDRAWN
    post.save()
    page = Client().get("/routes/mall-loop")
    assert page.status_code == 410 and route_posts.WITHDRAWN.encode() in page.content


@db
def test_the_gpx_is_the_exact_line_with_its_credits() -> None:
    make_post()
    response = Client().get("/routes/mall-loop/route.gpx")
    assert response.status_code == 200
    assert response["Content-Disposition"] == 'attachment; filename="mall-loop.gpx"'
    text = response.content.decode()
    assert text.count("<trkpt ") == len(LINE)
    assert f'<trkpt lat="{LINE[0][1]:.6f}" lon="{LINE[0][0]:.6f}"><ele>10.0</ele></trkpt>' in text
    assert '<copyright author="OpenStreetMap contributors">' in text
    from defusedxml import ElementTree

    ElementTree.fromstring(text.encode())


# ---- The link picture ----


def jpeg(width: int, height: int) -> bytes:
    """The smallest frame header a JPEG reader takes the size from."""
    sof = b"\xff\xc0" + struct.pack(">HBHHB", 11, 8, height, width, 1) + b"\x01\x11\x00"
    return b"\xff\xd8\xff\xe0\x00\x04ab" + sof + b"\xff\xd9"


@db
def test_only_an_admin_with_the_csrf_token_sends_the_link_picture() -> None:
    admin = make_user(is_instance_admin=True)
    post = make_post(admin)
    picture = jpeg(1200, 630)
    path = "/routes/mall-loop/thumbnail"
    rider = signed_in(make_user())
    rider_token = "a" * 32
    rider.cookies["csrftoken"] = rider_token
    refused = rider.post(path, picture, content_type="image/jpeg", HTTP_X_CSRFTOKEN=rider_token)
    assert refused.status_code == 404
    client = signed_in(admin)
    assert client.post(path, picture, content_type="image/jpeg").status_code == 403
    client.get("/routes/mall-loop")
    token = client.cookies["csrftoken"].value
    send = lambda body, kind="image/jpeg": client.post(  # noqa: E731
        path, body, content_type=kind, HTTP_X_CSRFTOKEN=token
    )
    assert send(jpeg(800, 600)).status_code == 400
    assert send(picture, "image/png").status_code == 400
    assert send(b"not a picture").status_code == 400
    assert send(picture).status_code == 204
    post.refresh_from_db()
    assert bytes(post.thumbnail) == picture and len(post.thumbnail_key) == 16
    rows = AuditLogEntry.objects.filter(action="route_post.thumbnail")
    assert {r.outcome for r in rows} == {"refused", "allowed"}


def test_a_jpegs_size_is_read_from_its_frame_header() -> None:
    assert route_posts.jpeg_size(jpeg(1200, 630)) == (1200, 630)
    assert route_posts.jpeg_size(b"\x89PNG\r\n") is None


# ---- The list ----


@db
def test_the_list_puts_posts_in_season_first_and_the_rest_in_a_fold(monkeypatch) -> None:
    author = make_user(is_instance_admin=True)
    make_post(author, slug="all-year", sort_weight=5)
    make_post(
        author,
        slug="blossoms",
        season_label="Cherry blossoms",
        season_start="03-20",
        season_end="04-15",
    )
    make_post(
        author,
        slug="lights",
        season_label="Holiday lights",
        season_start="12-01",
        season_end="01-06",
    )
    make_post(author, slug="hidden", status=RoutePost.Status.UNLISTED)
    monkeypatch.setattr(timezone, "localdate", lambda *a: date(2027, 4, 1))
    body = Client().get("/routes/").content.decode()
    fold = body.index(route_posts.OUT_OF_SEASON)
    assert body.index("/routes/blossoms") < body.index("/routes/all-year") < fold
    assert body.index("/routes/lights") > fold
    assert "/routes/hidden" not in body
    assert '<span class="badge">Cherry blossoms</span>' in body


@db
def test_list_cards_show_the_map_on_top_without_the_preview_pictures_word_band() -> None:
    author = make_user(is_instance_admin=True)
    make_post(author, slug="preview")
    drawn = make_post(author, slug="drawn")
    RoutePost.objects.filter(pk=drawn.pk).update(thumbnail=b"jpeg", thumbnail_key="k")
    body = Client().get("/routes/").content.decode()
    cards = {slug: body[body.index(f'href="/routes/{slug}"') :] for slug in ("preview", "drawn")}
    # The map comes first in each card, before its title.
    for card in cards.values():
        assert card.index("<img") < card.index("<h2>")
    # The route's preview picture shows only its map part (its band repeats the card's words) ...
    banded = cards["preview"][: cards["preview"].index(">", cards["preview"].index("<img"))]
    assert 'class="banded"' in banded
    assert f".card img.banded{{aspect-ratio:1200/{share_preview.MAP_H}}}" in body
    # ... while an admin's drawn map (no band) shows whole.
    whole = cards["drawn"][: cards["drawn"].index(">", cards["drawn"].index("<img"))]
    assert "banded" not in whole


@db
def test_an_empty_list_says_so() -> None:
    assert route_posts.NONE_YET.encode() in Client().get("/routes/").content


# ---- The admin ----


@db
def test_an_instance_admin_writes_a_post_from_their_saved_route_in_the_admin() -> None:
    admin = make_user(is_instance_admin=True)
    saved = saved_route(admin)
    other = saved_route(make_user())
    client = signed_in(admin)
    url = f"/{settings.ADMIN_PATH}core/routepost/add/"
    page = client.get(url)
    assert page.status_code == 200
    token = client.cookies["csrftoken"].value
    fields = {
        "csrfmiddlewaretoken": token,
        "title": "Mall loop",
        "slug": "mall-loop",
        "status": "published",
        "abstract": "Flat.",
        "audience": "",
        "byline": "RouteMaker",
        "season_label": "",
        "season_start": "03-20",
        "season_end": "",
        "sort_weight": "0",
        "sections-TOTAL_FORMS": "1",
        "sections-INITIAL_FORMS": "0",
        "sections-MIN_NUM_FORMS": "0",
        "sections-MAX_NUM_FORMS": "1000",
        "sections-0-position": "1",
        "sections-0-heading": "The Mall",
        "sections-0-body": "Wide paths.",
        "photos-TOTAL_FORMS": "0",
        "photos-INITIAL_FORMS": "0",
        "photos-MIN_NUM_FORMS": "0",
        "photos-MAX_NUM_FORMS": "1000",
    }
    refused = client.post(url, {**fields, "saved_route": str(other.pk)})
    assert refused.status_code == 200 and not RoutePost.objects.exists()
    refused = client.post(url, {**fields, "saved_route": str(saved.pk)})
    assert b"Give both days, or neither." in refused.content
    done = client.post(url, {**fields, "saved_route": str(saved.pk), "season_start": ""})
    assert done.status_code == 302
    post = RoutePost.objects.get()
    assert post.author == admin and post.route.line == LINE and post.published_at
    assert post.sections.get().heading == "The Mall"
    assert Client().get("/routes/mall-loop").status_code == 200
    # Another admin edits it: their list lacks the author's saved route, and the post keeps it.
    second = signed_in(make_user(is_instance_admin=True))
    shown = second.get(f"/{settings.ADMIN_PATH}core/routepost/{post.pk}/change/")
    assert shown.status_code == 200, shown.content[:300]
    edit = {
        **fields,
        "csrfmiddlewaretoken": second.cookies["csrftoken"].value,
        "season_start": "",
        "title": "Mall loop, fixed",
        "saved_route": "",
        "sections-TOTAL_FORMS": "0",
    }
    kept_route = post.route_id
    assert (
        second.post(f"/{settings.ADMIN_PATH}core/routepost/{post.pk}/change/", edit).status_code
        == 302
    )
    post.refresh_from_db()
    assert post.title == "Mall loop, fixed" and post.route_id == kept_route
    assert post.saved_route_id == saved.pk
    # A section's stretch must start on the route, or it would get no map.
    past = {
        **edit,
        "sections-TOTAL_FORMS": "1",
        "sections-0-start_mi": "5",
        "sections-0-end_mi": "6",
    }
    refused = second.post(f"/{settings.ADMIN_PATH}core/routepost/{post.pk}/change/", past)
    assert refused.status_code == 200 and b"The route is 2.0 mi long." in refused.content


@db
def test_a_new_route_drops_the_old_picture_and_no_weight_comes_with_the_plan() -> None:
    author = make_user(is_instance_admin=True)
    post = make_post(author, thumbnail=jpeg(1200, 630), thumbnail_key="abc")
    assert post.thumbnail is None and post.thumbnail_key == ""
    heavy = saved_route(author, inputs={**INPUTS, "dials": {"stress": 50, "systemWeightKg": 90}})
    route_posts.freeze(post, heavy)
    assert post.route.inputs["dials"] == {"stress": 50}


@db
def test_a_drafts_picture_is_never_kept_by_a_shared_cache() -> None:
    admin = make_user(is_instance_admin=True)
    post = make_post(admin, status=RoutePost.Status.DRAFT)
    RoutePost.objects.filter(pk=post.pk).update(thumbnail=jpeg(1200, 630), thumbnail_key="k")
    client = signed_in(admin)
    assert client.get("/routes/mall-loop/thumbnail.jpg")["Cache-Control"] == "private, no-store"
    RoutePost.objects.filter(pk=post.pk).update(status=RoutePost.Status.WITHDRAWN)
    for path in ("/routes/mall-loop/thumbnail.jpg", "/routes/mall-loop/route.gpx"):
        assert Client().get(path).status_code == 404


@db
def test_open_in_routemaker_opens_the_route_kept_before_with_no_plan_link() -> None:
    # The owner, 2026-10-25: "It just opens RouteMaker". An assistant's followed line was kept
    # with no plan link and no file; the app takes neither (frontend/src/lib/sharedRoutes.ts
    # isRoute) and opened empty. The migration mends the posts' routes kept so.
    from django.apps import apps

    post = make_post(status=RoutePost.Status.DRAFT, published_at=None)
    SharedRoute.objects.filter(pk=post.route_id).update(
        source="gpx", inputs={"points": [LINE[0], LINE[-1]], "preset": "trailmaxxing"}, gpx=""
    )
    plain = make_post(slug="mall-loop-2")
    kept = SharedRoute.objects.get(pk=plain.route_id)
    step = importlib.import_module("core.migrations.0047_route_post_openable_routes")
    step.mend(apps, None)
    row = SharedRoute.objects.get(pk=post.route_id)
    ends = ";".join(f"{p[0]:.5f},{p[1]:.5f}" for p in (LINE[0], LINE[-1]))
    assert row.inputs["hash"] == f"p={ends}&preset=trailmaxxing"
    assert row.gpx == route_posts.line_gpx(post.title, LINE)
    # A route that opened already is left as it was.
    again = SharedRoute.objects.get(pk=plain.route_id)
    assert (again.inputs, again.gpx) == (kept.inputs, kept.gpx) and again.gpx == ""


# ---- Ride keys (the owner, 2026-10-29: "All rides should have a key.") ----

# frontend/src/lib/rideSeal.ts: a new key is 16 bytes, 22 characters (the owner, 2026-10-29).
KEY_RE = re.compile(r"^[A-Za-z0-9_-]{22}$")
NOT_A_RIDE = {
    **INPUTS,
    "preset": "default",
    "hash": INPUTS["hash"].replace("group-ride", "default"),
}


def _fragment_key(link: str) -> str | None:
    from urllib.parse import parse_qs

    values = parse_qs(link.split("#", 1)[1]).get("k") if "#" in link else None
    return values[0] if values else None


def _not_a_ride(author: User, slug: str) -> RoutePost:
    post = RoutePost(slug=slug, title="Not a ride", abstract="x", author=author)
    answer = {**ANSWER, "preset": "default"}
    route_posts.freeze(post, saved_route(author, inputs=NOT_A_RIDE, answer=answer))
    post.save()
    return post


def test_the_ride_link_types_and_keys_are_the_front_ends() -> None:
    group = (REPO / "frontend/src/lib/rideGroup.ts").read_text()
    assert 'return preset === "mass-ride" || preset === "group-ride";' in group
    assert set(route_posts.RIDE_LINK_TYPES) == {"mass-ride", "group-ride"}
    keys = {route_posts.new_ride_key() for _ in range(20)}
    assert len(keys) == 20 and all(KEY_RE.match(k) for k in keys)
    assert (
        len(base64.urlsafe_b64decode(next(iter(keys)) + "==")) == route_posts.RIDE_KEY_BYTES == 16
    )
    # An older link's 43-character key is still a key; anything else is not.
    assert route_posts.RIDE_KEY_RE.fullmatch("A" * 43) and route_posts.RIDE_KEY_RE.fullmatch(
        "A" * 22
    )
    assert not route_posts.RIDE_KEY_RE.fullmatch("A" * 30)


@db
@pytest.mark.parametrize("preset", ["group-ride", "mass-ride"])
def test_a_ride_posts_link_carries_a_ride_key(preset) -> None:
    author = make_user(is_instance_admin=True)
    inputs = {**INPUTS, "preset": preset, "hash": INPUTS["hash"].replace("group-ride", preset)}
    post = RoutePost(
        slug=f"ride-{preset}",
        title="A ride",
        abstract="x",
        author=author,
        status=RoutePost.Status.PUBLISHED,
        published_at=timezone.now(),
    )
    route_posts.freeze(post, saved_route(author, inputs=inputs))
    post.save()
    key = post.stats[route_posts.RIDE_KEY]
    assert KEY_RE.match(key)
    assert _fragment_key(route_posts.open_link(post)) == key
    assert route_posts.open_link(post).endswith(f"&k={key}&route={post.route_id}")
    # The page's Open in RouteMaker button carries it too.
    page = Client().get(f"/routes/{post.slug}").content.decode()
    assert f"k={key}" in page


@db
def test_a_ride_post_made_from_a_route_with_no_plan_link_carries_a_ride_key() -> None:
    hash_ = route_posts.plan_hash(INPUTS, LINE, ANSWER, "K" * 43)
    assert hash_.endswith("&preset=group-ride&k=" + "K" * 43)
    assert "k=" not in route_posts.plan_hash(NOT_A_RIDE, LINE, {}, "K" * 43)
    admin = make_user(is_instance_admin=True)
    inputs = {k: v for k, v in INPUTS.items() if k != "hash"}
    route = {"source": "plan", "line": LINE, "distance_m": 3218.7, "inputs": inputs}
    post, problem = route_posts.write_draft(
        admin, {"title": "Ride", "slug": "ride", "abstract": "x"}, {**route, "answer": ANSWER}
    )
    assert problem is None
    assert _fragment_key(route_posts.open_link(post)) == post.stats[route_posts.RIDE_KEY]


@db
def test_a_ride_post_keeps_the_same_key_when_its_route_changes() -> None:
    post = make_post()
    key = post.stats[route_posts.RIDE_KEY]
    first_route = post.route_id
    # The admin picks another saved route: a new copy, the same key.
    other = saved_route(post.author, inputs={**INPUTS, "points": [list(START), LINE[30][:2]]})
    route_posts.freeze(post, other)
    post.save()
    post.refresh_from_db()
    assert post.route_id != first_route
    assert post.stats[route_posts.RIDE_KEY] == key
    assert _fragment_key(route_posts.open_link(post)) == key
    # Rendered again, the link is the same.
    assert route_posts.open_link(post) == route_posts.open_link(RoutePost.objects.get(pk=post.pk))
    # An assistant sending the draft again keeps it too.
    admin = make_user(is_instance_admin=True)
    route = {"source": "plan", "line": LINE, "distance_m": 3218.7, "inputs": INPUTS}
    fields = {"title": "Ride", "slug": "ride-again", "abstract": "x"}
    made, _ = route_posts.write_draft(admin, fields, {**route, "answer": ANSWER})
    sent = made.stats[route_posts.RIDE_KEY]
    again, problem = route_posts.write_draft(
        admin, {**fields, "replace": True}, {**route, "answer": ANSWER, "line": LINE[:40]}
    )
    assert problem is None and again.stats[route_posts.RIDE_KEY] == sent
    assert _fragment_key(route_posts.open_link(again)) == sent


@db
def test_a_ride_post_that_changes_ride_type_is_another_ride() -> None:
    """Group Ride to Mass Ride is another ride with its own key, as the app's presetSecret and
    the assistant's revise_route make it; back to a plain ride type, no key."""
    post = make_post()
    group = post.stats[route_posts.RIDE_KEY]
    assert post.stats["preset"] == "group-ride"
    mass_inputs = {**INPUTS, "preset": "mass-ride", "hash": INPUTS["hash"].replace("group", "mass")}
    route_posts.freeze(post, saved_route(post.author, inputs=mass_inputs))
    post.save()
    mass = post.stats[route_posts.RIDE_KEY]
    assert KEY_RE.match(mass) and mass != group
    assert _fragment_key(route_posts.open_link(post)) == mass
    # The same ride type again keeps the Mass Ride's key.
    route_posts.freeze(post, saved_route(post.author, inputs=mass_inputs))
    assert post.stats[route_posts.RIDE_KEY] == mass
    # Not a ride: no key kept, and none in the link.
    answer = {**ANSWER, "preset": "default"}
    route_posts.freeze(post, saved_route(post.author, inputs=NOT_A_RIDE, answer=answer))
    post.save()
    assert route_posts.RIDE_KEY not in post.stats and "k=" not in route_posts.open_link(post)


@db
def test_a_ride_post_never_carries_the_saved_routes_own_key() -> None:
    author = make_user(is_instance_admin=True)
    own = "R" * 43
    inputs = {**INPUTS, "hash": f"{INPUTS['hash']}&k={own}"}
    post = RoutePost(slug="ride-own", title="A ride", abstract="x", author=author)
    route_posts.freeze(post, saved_route(author, inputs=inputs))
    assert post.stats[route_posts.RIDE_KEY] != own
    assert route_posts.open_link(post).count("k=") == 1
    assert _fragment_key(route_posts.open_link(post)) == post.stats[route_posts.RIDE_KEY]


@db
def test_a_post_that_is_not_a_ride_has_no_ride_key() -> None:
    post = _not_a_ride(make_user(is_instance_admin=True), "not-a-ride")
    assert route_posts.RIDE_KEY not in post.stats
    assert "k=" not in route_posts.open_link(post)


@db
def test_ride_posts_kept_before_get_their_keys() -> None:
    from django.apps import apps

    ride = make_post()
    # As kept before: no key in the link or the stats.
    SharedRoute.objects.filter(pk=ride.route_id).update(inputs=INPUTS)
    RoutePost.objects.filter(pk=ride.pk).update(
        stats={k: v for k, v in ride.stats.items() if k != route_posts.RIDE_KEY}
    )
    plain = _not_a_ride(make_user(is_instance_admin=True), "plain")
    step = importlib.import_module("core.migrations.0053_route_post_ride_keys")
    step.give_keys(apps, None)
    ride = RoutePost.objects.select_related("route").get(pk=ride.pk)
    key = ride.stats[route_posts.RIDE_KEY]
    assert KEY_RE.match(key) and _fragment_key(route_posts.open_link(ride)) == key
    # Run again: the key stays.
    step.give_keys(apps, None)
    ride = RoutePost.objects.select_related("route").get(pk=ride.pk)
    assert ride.stats[route_posts.RIDE_KEY] == key
    assert route_posts.open_link(ride).count("k=") == 1
    plain = RoutePost.objects.select_related("route").get(pk=plain.pk)
    assert route_posts.RIDE_KEY not in plain.stats and "k=" not in route_posts.open_link(plain)


@db
def test_a_saved_files_post_opens_its_line_never_the_riders_own_file() -> None:
    author = make_user(is_instance_admin=True)
    saved = saved_route(author, source="gpx", gpx="<gpx><!-- the rider's own file --></gpx>")
    post = RoutePost(slug="mall-file", title="Mall file", abstract="x", author=author)
    route_posts.freeze(post, saved)
    assert post.route.gpx == route_posts.line_gpx("Mall file", LINE)
    assert "rider's own" not in post.route.gpx


@db
def test_a_rider_cannot_reach_the_posts_admin() -> None:
    client = signed_in(make_user())
    assert client.get(f"/{settings.ADMIN_PATH}core/routepost/").status_code == 404


# ---- What the page relies on ----


def test_the_buttons_icons_are_the_apps() -> None:
    source = (REPO / "frontend" / "src" / "lib" / "iconPaths.ts").read_text()
    for name in ("routes", "download"):
        drawn = re.search(rf'^  "{name}": "(.+)",$', source, re.M).group(1).replace('\\"', '"')
        assert drawn == route_posts.ICONS[name]


def test_the_edges_serve_the_posts_script_and_the_build_writes_it() -> None:
    caddy = (REPO / "Caddyfile").read_text()
    nginx = (REPO / "deploy" / "beta" / "nginx-routemaker.conf.template").read_text()
    vite = (REPO / "frontend" / "vite.config.ts").read_text()
    assert re.search(r"@frontend path [^\n]* /post\.js\n", caddy)
    assert 'header /post.js Cache-Control "no-cache"' in caddy
    assert re.search(r"location = /post\.js \{[^}]*no-cache", nginx)
    assert 'chunk.name === "post" ? "post.js"' in vite


# ---- Photos ----


def segment(marker: int, payload: bytes) -> bytes:
    return bytes((0xFF, marker)) + struct.pack(">H", len(payload) + 2) + payload


def phone_jpeg(width: int = 4, height: int = 3) -> bytes:
    """A JPEG as a phone writes one: Exif with a GPS position, XMP, a colour profile and a comment
    around the picture's own segments, a scan with stuffed bytes and a restart, and junk after."""
    sof = struct.pack(">BHHB", 8, height, width, 1) + b"\x01\x11\x00"
    return (
        b"\xff\xd8"
        + segment(0xE0, b"JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00")
        + segment(0xE1, b"Exif\x00\x00GPSLatitude 38.8977 GPSLongitude -77.0365")
        + segment(0xE1, b"http://ns.adobe.com/xap/1.0/\x00<x:xmpmeta>DateTimeOriginal")
        + segment(0xE2, b"ICC_PROFILE\x00 iPhone camera")
        + segment(0xFE, b"Shot at home")
        + segment(0xDB, b"\x00" + bytes(range(64)))
        + segment(0xC0, sof)
        + segment(0xDA, b"\x01\x01\x00\x00\x3f\x00")
        + b"\x12\xff\x00\x34\xff\xd0\x56"
        + b"\xff\xd9"
        + b"PK\x03\x04 a hidden archive"
    )


def test_a_photo_keeps_only_what_draws_it() -> None:
    raw = phone_jpeg()
    cleaned = route_posts.clean_jpeg(raw)
    assert cleaned is not None and route_posts.jpeg_size(cleaned) == (4, 3)
    for gone in (b"Exif", b"GPS", b"xmpmeta", b"ICC_PROFILE", b"Shot at home", b"PK"):
        assert gone not in cleaned
    assert b"JFIF" in cleaned and b"\x12\xff\x00\x34\xff\xd0\x56\xff\xd9" in cleaned
    assert cleaned.endswith(b"\xff\xd9")
    assert route_posts.clean_jpeg(b"\x89PNG\r\n\x1a\n") is None
    assert route_posts.clean_jpeg(raw[:40]) is None
    assert route_posts.clean_jpeg(raw[: raw.index(b"\xff\xd9")]) is None


# A 16 by 12 photo as Pillow writes it with Exif (camera, date) and a comment, and the same
# photo written without them: what clean_jpeg makes of the first must be the second, byte for byte.
CAMERA_JPEG = base64.b64decode(
    "/9j/4AAQSkZJRgABAQAAAQABAAD/4QBORXhpZgAATU0AKgAAAAgAAgEPAAIAAAALAAAAJgEyAAIAAAAUAAAAMgAAAA"
    "BQaG9uZU1ha2VyAAAyMDI2OjEwOjI1IDA3OjAwOjAwAP/+AAthIGNvbW1lbnT/2wBDAAYEBQYFBAYGBQYHBwYIChAK"
    "CgkJChQODwwQFxQYGBcUFhYaHSUfGhsjHBYWICwgIyYnKSopGR8tMC0oMCUoKSj/2wBDAQcHBwoIChMKChMoGhYaKC"
    "goKCgoKCgoKCgoKCgoKCgoKCgoKCgoKCgoKCgoKCgoKCgoKCgoKCgoKCgoKCgoKCj/wAARCAAMABADASIAAhEBAxEB"
    "/8QAHwAAAQUBAQEBAQEAAAAAAAAAAAECAwQFBgcICQoL/8QAtRAAAgEDAwIEAwUFBAQAAAF9AQIDAAQRBRIhMUEGE1"
    "FhByJxFDKBkaEII0KxwRVS0fAkM2JyggkKFhcYGRolJicoKSo0NTY3ODk6Q0RFRkdISUpTVFVWV1hZWmNkZWZnaGlq"
    "c3R1dnd4eXqDhIWGh4iJipKTlJWWl5iZmqKjpKWmp6ipqrKztLW2t7i5usLDxMXGx8jJytLT1NXW19jZ2uHi4+Tl5u"
    "fo6erx8vP09fb3+Pn6/8QAHwEAAwEBAQEBAQEBAQAAAAAAAAECAwQFBgcICQoL/8QAtREAAgECBAQDBAcFBAQAAQJ3"
    "AAECAxEEBSExBhJBUQdhcRMiMoEIFEKRobHBCSMzUvAVYnLRChYkNOEl8RcYGRomJygpKjU2Nzg5OkNERUZHSElKU1"
    "RVVldYWVpjZGVmZ2hpanN0dXZ3eHl6goOEhYaHiImKkpOUlZaXmJmaoqOkpaanqKmqsrO0tba3uLm6wsPExcbHyMnK"
    "0tPU1dbX2Nna4uPk5ebn6Onq8vP09fb3+Pn6/9oADAMBAAIRAxEAPwCp/wAhf/sJ/wDpV/8AbP8A0P8A3vv1bK7+z7"
    "45U821lx5sWcZx0YHswycH3IOQSDVrU1H/AEnTLTUJebqWaWGVv+emxYyGP+0d5ye+ATzkn62dONJxoNXhN2S/laTe"
    "nlpddYu1tLcvx6k5Xmt1+PT+u/5//9k="
)
PLAIN_JPEG = base64.b64decode(
    "/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAAYEBQYFBAYGBQYHBwYIChAKCgkJChQODwwQFxQYGBcUFhYaHSUfGhsjHB"
    "YWICwgIyYnKSopGR8tMC0oMCUoKSj/2wBDAQcHBwoIChMKChMoGhYaKCgoKCgoKCgoKCgoKCgoKCgoKCgoKCgoKCgo"
    "KCgoKCgoKCgoKCgoKCgoKCgoKCgoKCj/wAARCAAMABADASIAAhEBAxEB/8QAHwAAAQUBAQEBAQEAAAAAAAAAAAECAw"
    "QFBgcICQoL/8QAtRAAAgEDAwIEAwUFBAQAAAF9AQIDAAQRBRIhMUEGE1FhByJxFDKBkaEII0KxwRVS0fAkM2JyggkK"
    "FhcYGRolJicoKSo0NTY3ODk6Q0RFRkdISUpTVFVWV1hZWmNkZWZnaGlqc3R1dnd4eXqDhIWGh4iJipKTlJWWl5iZmq"
    "KjpKWmp6ipqrKztLW2t7i5usLDxMXGx8jJytLT1NXW19jZ2uHi4+Tl5ufo6erx8vP09fb3+Pn6/8QAHwEAAwEBAQEB"
    "AQEBAQAAAAAAAAECAwQFBgcICQoL/8QAtREAAgECBAQDBAcFBAQAAQJ3AAECAxEEBSExBhJBUQdhcRMiMoEIFEKRob"
    "HBCSMzUvAVYnLRChYkNOEl8RcYGRomJygpKjU2Nzg5OkNERUZHSElKU1RVVldYWVpjZGVmZ2hpanN0dXZ3eHl6goOE"
    "hYaHiImKkpOUlZaXmJmaoqOkpaanqKmqsrO0tba3uLm6wsPExcbHyMnK0tPU1dbX2Nna4uPk5ebn6Onq8vP09fb3+P"
    "n6/9oADAMBAAIRAxEAPwCp/wAhf/sJ/wDpV/8AbP8A0P8A3vv1bK7+z745U821lx5sWcZx0YHswycH3IOQSDVrU1H/"
    "AEnTLTUJebqWaWGVv+emxYyGP+0d5ye+ATzkn62dONJxoNXhN2S/laTenlpddYu1tLcvx6k5Xmt1+PT+u/5//9k="
)


def test_a_real_photo_cleaned_is_the_same_photo_written_with_nothing_else() -> None:
    assert b"PhoneMaker" in CAMERA_JPEG and b"a comment" in CAMERA_JPEG
    assert route_posts.clean_jpeg(CAMERA_JPEG) == PLAIN_JPEG
    assert route_posts.clean_jpeg(PLAIN_JPEG) == PLAIN_JPEG


def test_only_the_segments_that_draw_a_photo_are_kept() -> None:
    raw = phone_jpeg()
    jfif_with_words = segment(0xE0, b"JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x02\x01" + b"GPS 38.88")
    unknown = segment(0xF0, b"GPS 38.889,-77.035")
    adobe = segment(0xEE, b"Adobe\x00\x64\x00\x00\x00\x00\x01" + b"GPS 38.88")
    cleaned = route_posts.clean_jpeg(raw[:2] + jfif_with_words + unknown + adobe + raw[2:])
    assert cleaned is not None and b"GPS" not in cleaned
    assert b"\xff\xe0\x00\x10JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00" in cleaned
    assert b"\xff\xee\x00\x0eAdobe" in cleaned


def admin_client(admin: User):
    client = signed_in(admin)
    client.get("/routes/mall-loop")
    token = client.cookies["csrftoken"].value
    return client, lambda data: client.post(  # noqa: E731
        "/routes/mall-loop/photos", data, HTTP_X_CSRFTOKEN=token
    )


def upload(data: bytes = b"", name: str = "photo.jpg"):
    from django.core.files.uploadedfile import SimpleUploadedFile

    return SimpleUploadedFile(name, data or phone_jpeg(), content_type="image/jpeg")


@db
def test_an_admin_adds_a_photo_on_the_page_with_its_alt_text_and_readers_see_it() -> None:
    admin = make_user(is_instance_admin=True)
    post = make_post(admin)
    RoutePostSection.objects.create(post=post, position=1, heading="The Mall", body="Wide.")
    page = signed_in(admin).get("/routes/mall-loop").content.decode()
    assert route_posts.PHOTO_ADD_LABEL in page and '<option value="1">Highlight: The Mall' in page
    assert route_posts.PHOTO_ADD_LABEL not in Client().get("/routes/mall-loop").content.decode()
    rider = signed_in(make_user())
    rider.cookies["csrftoken"] = "b" * 32
    refused = rider.post(
        "/routes/mall-loop/photos",
        {"photo": upload(), "alt_text": "x"},
        HTTP_X_CSRFTOKEN="b" * 32,
    )
    assert refused.status_code == 404
    client, send = admin_client(admin)
    assert client.post("/routes/mall-loop/photos", {"photo": upload()}).status_code == 403
    assert send({"photo": upload(), "alt_text": ""}).status_code == 400
    assert send({"photo": upload(b"\x89PNG\r\n\x1a\n"), "alt_text": "A path"}).status_code == 400
    big = phone_jpeg(route_posts.PHOTO_MAX_EDGE + 1, 10)
    assert send({"photo": upload(big), "alt_text": "A path"}).status_code == 400
    for place in ("2", "²", "9" * 30):
        assert send({"photo": upload(), "alt_text": "A path", "place": place}).status_code == 400
    made = send(
        {"photo": upload(), "alt_text": "The path by the Reflecting Pool", "caption": "Early"}
    )
    assert made.status_code == 201
    under = send({"photo": upload(), "alt_text": "Cherry trees & a bench", "place": "1"})
    assert under.status_code == 201
    first, second = RoutePostPhoto.objects.order_by("id")
    assert b"GPS" not in bytes(first.image) and b"Exif" not in bytes(first.image)
    assert (first.width, first.height, first.place, second.place) == (4, 3, 0, 1)
    body = Client().get("/routes/mall-loop").content.decode()
    about = body[body.index('id="about-h"') : body.index('id="highlights-h"')]
    assert (
        f'<figure class="photo"><img src="/routes/mall-loop/photos/{first.key}.jpg" '
        'alt="The path by the Reflecting Pool" width="4" height="3" loading="lazy" '
        'decoding="async"><figcaption>Early</figcaption></figure>'
    ) in about
    highlight = body[body.index("<h3>The Mall</h3>") :]
    assert 'alt="Cherry trees &amp; a bench"' in highlight
    served = Client().get(made.json()["url"])
    assert served.status_code == 200 and served["Content-Type"] == "image/jpeg"
    assert served["Cache-Control"] == "public, max-age=3600"
    assert bytes(served.content) == bytes(first.image)
    assert Client().get("/routes/mall-loop/photos/0123456789abcdef.jpg").status_code == 404
    rows = AuditLogEntry.objects.filter(action="route_post.photo")
    assert {r.outcome for r in rows} == {"refused", "allowed"}
    # A draft's photos are the admin's alone, never kept by a shared cache.
    post.status = RoutePost.Status.DRAFT
    post.save()
    assert Client().get(made.json()["url"]).status_code == 404
    assert client.get(made.json()["url"])["Cache-Control"] == "private, no-store"


@db
def test_an_assistant_describes_photos_and_the_admin_adds_their_files() -> None:
    admin = make_user(is_instance_admin=True)
    route = {"source": "plan", "line": LINE, "distance_m": 3218.7, "inputs": INPUTS}
    route["answer"] = ANSWER
    fields = {
        "title": "A loop round the Mall",
        "slug": "mall-loop",
        "abstract": "Flat.",
        "sections": [{"heading": "The Mall"}],
        "photos": [
            {"alt_text": "The Capitol from the west", "caption": "Morning"},
            {"alt_text": "Cherry trees", "section": 1},
        ],
    }
    bad = {**fields, "photos": [{"alt_text": "x", "section": 2}]}
    assert route_posts.write_draft(admin, bad, route)[1] == (
        "photo 1: section is 0 (About this ride) or 1 to 1."
    )
    assert (
        "alt_text: required"
        in route_posts.write_draft(admin, {**fields, "photos": [{"caption": "c"}]}, route)[1]
    )
    post, problem = route_posts.write_draft(admin, fields, route)
    assert problem is None and post.photos.filter(image__isnull=True).count() == 2
    page = signed_in(admin).get("/routes/mall-loop").content.decode()
    assert "Waiting for its photo:</strong> The Capitol from the west (About this ride)" in page
    assert "Cherry trees (Highlight: The Mall)" in page
    assert 'class="photo"' not in page
    capitol = post.photos.get(alt_text="The Capitol from the west")
    _client, send = admin_client(admin)
    for wrong in ("999999", "²", "9" * 30):
        assert send({"photo": upload(), "photo_id": wrong}).status_code == 400
    assert send({"photo": upload(), "photo_id": str(capitol.pk)}).status_code == 201
    capitol.refresh_from_db()
    assert capitol.key and capitol.caption == "Morning"
    assert send({"photo": upload(), "photo_id": str(capitol.pk)}).status_code == 400
    page = signed_in(admin).get("/routes/mall-loop").content.decode()
    assert page.count('class="photo"') == 1 and "Waiting for its photo" in page
    # Sent again: the photo with its file stays, the one still waiting is described again.
    again = {**fields, "replace": True, "photos": [{"alt_text": "Trees in bloom", "section": 1}]}
    post, problem = route_posts.write_draft(admin, again, route)
    assert problem is None
    assert sorted(post.photos.values_list("alt_text", flat=True)) == [
        "The Capitol from the west",
        "Trees in bloom",
    ]
    # Sent without photos: all stay.
    post, _ = route_posts.write_draft(admin, {**fields, "replace": True, "photos": None}, route)
    del fields["photos"]
    post, _ = route_posts.write_draft(admin, {**fields, "replace": True}, route)
    assert post.photos.count() == 2
    many = [{"alt_text": f"{n}"} for n in range(route_posts.PHOTOS_MAX)]
    _, problem = route_posts.write_draft(admin, {**fields, "replace": True, "photos": many}, route)
    assert problem == f"A post has at most {route_posts.PHOTOS_MAX} photos; this one has 1 already."


@db
def test_the_admin_lists_a_posts_photos_to_describe_again_or_delete() -> None:
    admin = make_user(is_instance_admin=True)
    post = make_post(admin)
    RoutePostPhoto.objects.create(post=post, alt_text="Waiting one")
    shown = signed_in(admin).get(f"/{settings.ADMIN_PATH}core/routepost/{post.pk}/change/")
    assert shown.status_code == 200
    assert (
        b"Waiting for its file: add it on the post&#x27;s page, or the assistant" in shown.content
    )


def _luminance(hex_colour: str) -> float:
    channels = [int(hex_colour.lstrip("#")[i : i + 2], 16) / 255 for i in (0, 2, 4)]
    lin = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def _contrast(a: str, b: str) -> float:
    hi, lo = sorted((_luminance(a), _luminance(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def _vars(block: str) -> dict[str, str]:
    return dict(re.findall(r"(--[\w-]+):(#[0-9a-fA-F]+)", block))


def _hex6(colour: str) -> str:
    colour = colour.lower()
    return "#" + "".join(ch * 2 for ch in colour[1:]) if len(colour) == 4 else colour


def test_the_page_takes_the_apps_theme_class_and_agrees_with_the_apps_stylesheet() -> None:
    # The owner, 2026-11-01: the theme follows sunrise and sunset, or the rider's Colors choice.
    # The post page's script sets the app's class (frontend/src/post/main.ts); the app's
    # stylesheet, which the charts bring, sets --bg by the same class, so the page's text never
    # lands on the other theme's background.
    style = route_posts.STYLE
    assert ":root.theme-dark{" + route_posts.DARK_VARS + "}" in style
    # Before the script, the phone's own theme; once it has decided light, the phone's dark no
    # longer applies.
    assert (
        "@media (prefers-color-scheme:dark){:root:not(.theme-light){" + route_posts.DARK_VARS + "}}"
        in style
    )
    light = _vars(style[: style.index("}")])
    dark = _vars(route_posts.DARK_VARS)
    for theme in (light, dark):
        bg = _hex6(theme["--bg"])
        for name in ("--ink", "--muted", "--accent"):
            assert _contrast(_hex6(theme[name]), bg) >= 4.5, name
        assert _contrast(_hex6(theme["--badge-ink"]), _hex6(theme["--badge"])) >= 4.5
        assert _contrast(_hex6(theme["--accent-ink"]), _hex6(theme["--accent"])) >= 4.5
    app_css = (REPO / "frontend/src/styles.css").read_text()
    app_light = _vars(
        app_css[app_css.index(":root {") : app_css.index("}", app_css.index(":root {"))].replace(
            ": ", ":"
        )
    )
    dark_at = app_css.index(":root.theme-dark {")
    app_dark = _vars(app_css[dark_at : app_css.index("}", dark_at)].replace(": ", ":"))
    assert _hex6(app_light["--bg"]) == _hex6(light["--bg"])
    assert _hex6(app_dark["--bg"]) == _hex6(dark["--bg"])


# ---- Where a photo was taken (the owner, 2026-11-07: "Don't remove location data, as people
# want to know where they are taken. It's no more sensitive than sharing the route") ----

LINCOLN = (38.88929, -77.05018)


def located_jpeg(lat: float, lon: float, *, little: bool = False) -> bytes:
    """A phone's photo whose Exif says where it was taken, big- or little-endian, with the
    degrees, minutes and seconds a camera writes."""
    fmt = "<" if little else ">"

    def dms(value: float) -> bytes:
        value = abs(value)
        d = int(value)
        m = int((value - d) * 60)
        s = round(((value - d) * 60 - m) * 60 * 1000)
        return struct.pack(fmt + "6I", d, 1, m, 1, s, 1000)

    def entry(tag, kind, many, value: bytes) -> bytes:
        return struct.pack(fmt + "HHI", tag, kind, many) + value

    gps_at, data_at = 26, 26 + 2 + 4 * 12 + 4
    tiff = (
        (b"II" if little else b"MM")
        + struct.pack(fmt + "HI", 42, 8)
        + struct.pack(fmt + "H", 1)
        + entry(0x8825, 4, 1, struct.pack(fmt + "I", gps_at))
        + bytes(4)
        + struct.pack(fmt + "H", 4)
        + entry(1, 2, 2, (b"N" if lat >= 0 else b"S") + bytes(3))
        + entry(2, 5, 3, struct.pack(fmt + "I", data_at))
        + entry(3, 2, 2, (b"E" if lon >= 0 else b"W") + bytes(3))
        + entry(4, 5, 3, struct.pack(fmt + "I", data_at + 24))
        + bytes(4)
        + dms(lat)
        + dms(lon)
    )
    raw = phone_jpeg()
    return raw[:2] + segment(0xE1, b"Exif\x00\x00" + tiff) + raw[2:]


def test_where_a_photo_was_taken_is_read_from_its_exif_either_byte_order() -> None:
    for little in (False, True):
        lat, lon = route_posts.exif_spot(located_jpeg(*LINCOLN, little=little))
        assert (round(lat, 5), round(lon, 5)) == LINCOLN
    assert route_posts.exif_spot(phone_jpeg()) is None
    assert route_posts.exif_spot(PLAIN_JPEG) is None
    # A phone that had no fix writes the GPS block with nothing in it (zero denominators).
    empty = located_jpeg(*LINCOLN).replace(struct.pack(">I", 1000), struct.pack(">I", 0))
    assert route_posts.exif_spot(empty) is None
    for broken in (b"", b"\xff\xd8", located_jpeg(*LINCOLN)[:40], b"\x89PNG\r\n\x1a\n"):
        assert route_posts.exif_spot(broken) is None


def test_the_served_photo_carries_where_it_was_taken_and_nothing_else_from_the_camera() -> None:
    cleaned = route_posts.clean_jpeg(located_jpeg(*LINCOLN))
    assert route_posts.exif_spot(cleaned) is None
    photo = RoutePostPhoto(lat=LINCOLN[0], lon=LINCOLN[1])
    served = route_posts.with_spot(cleaned, photo)
    assert route_posts.exif_spot(served) == pytest.approx(LINCOLN, abs=1e-6)
    assert route_posts.jpeg_size(served) == (4, 3)
    assert served.index(b"Exif") > served.index(b"JFIF")
    assert route_posts.with_spot(cleaned, RoutePostPhoto()) == cleaned


@db
def test_a_photo_added_on_the_page_shows_where_it_was_taken_but_never_at_home() -> None:
    admin = make_user(is_instance_admin=True)
    make_post(admin)
    _client, send = admin_client(admin)
    sent = send(
        {"photo": upload(), "alt_text": "The Memorial", "lat": "38.88929", "lon": "-77.05018"}
    )
    assert sent.status_code == 201
    photo = RoutePostPhoto.objects.get()
    assert (photo.lat, photo.lon) == LINCOLN
    assert b"GPS" not in bytes(photo.image)
    page = Client().get("/routes/mall-loop").content.decode()
    assert (
        f'<a class="taken" href="/#at=-77.05018,38.88929">{route_posts.TAKEN_HERE_LABEL}</a>'
        in page
    )
    # The maps get it too, as a pop-out on the route's map and a pointer on a section's.
    data = json.loads(re.search(r'id="post-data"[^>]*>(.*?)</script>', page).group(1))
    assert data["photos"] == [
        {
            "url": sent.json()["url"],
            "lon": LINCOLN[1],
            "lat": LINCOLN[0],
            "alt": "The Memorial",
            "caption": "",
        }
    ]
    served = Client().get(sent.json()["url"]).content
    assert route_posts.exif_spot(served) == pytest.approx(LINCOLN, abs=1e-6)
    # The file's own Exif counts when the browser sent no spot.
    assert send({"photo": upload(located_jpeg(*LINCOLN)), "alt_text": "Again"}).status_code == 201
    assert RoutePostPhoto.objects.get(alt_text="Again").lat == LINCOLN[0]
    # Nonsense is no spot.
    for lat, lon in (("91", "0"), ("nan", "1"), ("0", "0"), ("x", "y")):
        send({"photo": upload(), "alt_text": f"Odd {lat}", "lat": lat, "lon": lon})
        assert RoutePostPhoto.objects.get(alt_text=f"Odd {lat}").lat is None
    # At the author's Home, the photo is kept and where it was taken is not.
    MyGo.objects.update_or_create(
        user=admin, defaults={"home_lat": LINCOLN[0], "home_lon": LINCOLN[1]}
    )
    send({"photo": upload(located_jpeg(*LINCOLN)), "alt_text": "At home"})
    home = RoutePostPhoto.objects.get(alt_text="At home")
    assert home.key and home.lat is None and home.lon is None
    served = Client().get(f"/routes/mall-loop/photos/{home.key}.jpg").content
    assert route_posts.exif_spot(served) is None
    page = Client().get("/routes/mall-loop").content.decode()
    data = json.loads(re.search(r'id="post-data"[^>]*>(.*?)</script>', page).group(1))
    assert f"/routes/mall-loop/photos/{home.key}.jpg" not in {p["url"] for p in data["photos"]}


def described_draft(admin):
    route = {"source": "plan", "line": LINE, "distance_m": 3218.7, "inputs": INPUTS}
    route["answer"] = ANSWER
    fields = {
        "title": "A loop round the Mall",
        "slug": "mall-loop",
        "abstract": "Flat.",
        "photos": [{"alt_text": "The Memorial"}, {"alt_text": "The Pool"}],
    }
    post, problem = route_posts.write_draft(admin, fields, route)
    assert problem is None
    return post


@db
def test_an_assistant_sends_a_described_photos_file_to_its_own_link_once() -> None:
    admin = make_user(is_instance_admin=True)
    post = described_draft(admin)
    memorial, pool = post.photos.order_by("position")
    link = route_posts.photo_link_path(post, memorial)
    assert link.startswith("/routes/mall-loop/photos/send/")
    send = lambda path, body, kind="image/jpeg": Client(enforce_csrf_checks=True).post(  # noqa: E731
        path, body, content_type=kind
    )
    assert send(link, b"\x89PNG\r\n\x1a\n").status_code == 400
    assert send(link, phone_jpeg(), "application/octet-stream").status_code == 400
    too_wide = phone_jpeg(route_posts.PHOTO_MAX_EDGE + 1, 10)
    assert send(link, too_wide).status_code == 400
    made = send(link, located_jpeg(*LINCOLN))
    assert made.status_code == 201 and made.json()["located"] is True
    memorial.refresh_from_db()
    assert memorial.key and (memorial.lat, memorial.lon) == LINCOLN
    assert b"Exif" not in bytes(memorial.image)
    # Once only, and only for its own photo and post.
    assert send(link, phone_jpeg()).status_code == 409
    other = make_post(admin, slug="other-loop")
    assert send(link.replace("mall-loop", "other-loop"), phone_jpeg()).status_code == 404
    forged = link[:-3] + ("aaa" if not link.endswith("aaa") else "bbb")
    assert send(forged, phone_jpeg()).status_code == 404
    assert other.photos.count() == 0
    # A spot in the query string is never read (the proxy logs it): the photo waits, unfilled.
    path = route_posts.photo_link_path(post, pool)
    queried = Client().post(
        path + "?lat=38.8893&lon=-77.0502", phone_jpeg(), content_type="image/jpeg"
    )
    assert queried.status_code == 201 and queried.json()["located"] is False
    pool.refresh_from_db()
    assert pool.lat is None
    pool.image = None
    pool.save()
    # A spot sent as headers counts when the file has none.
    spotted = Client().post(
        path,
        phone_jpeg(),
        content_type="image/jpeg",
        headers={"X-Photo-Lat": "38.8893", "X-Photo-Lon": "-77.0502"},
    )
    assert spotted.status_code == 201
    pool.refresh_from_db()
    assert (pool.lat, pool.lon) == (38.8893, -77.0502)
    rows = AuditLogEntry.objects.filter(action="route_post.photo", detail="upload link")
    assert {r.outcome for r in rows} == {"refused", "allowed"}


@db
def test_an_upload_link_runs_out() -> None:
    from unittest import mock

    admin = make_user(is_instance_admin=True)
    post = described_draft(admin)
    link = route_posts.photo_link_path(post, post.photos.first())
    later = timezone.now().timestamp() + route_posts.PHOTO_LINK_SECONDS + 60
    with mock.patch("django.core.signing.time.time", return_value=later):
        refused = Client().post(link, phone_jpeg(), content_type="image/jpeg")
    assert refused.status_code == 404
    assert post.photos.filter(image__isnull=False).count() == 0


@db
def test_an_upload_link_is_for_an_active_instance_admins_post() -> None:
    admin = make_user(is_instance_admin=True)
    post = described_draft(admin)
    link = route_posts.photo_link_path(post, post.photos.first())
    for change in ({"is_instance_admin": False}, {"is_banned": True}, {"is_deleted": True}):
        type(admin).objects.filter(pk=admin.pk).update(**change)
        answer = Client().post(link, phone_jpeg(), content_type="image/jpeg")
        assert answer.status_code == 404, change
        type(admin).objects.filter(pk=admin.pk).update(
            is_instance_admin=True, is_banned=False, is_deleted=False
        )
    assert Client().post(link, phone_jpeg(), content_type="image/jpeg").status_code == 201


@db
def test_signed_out_a_draft_and_a_missing_post_say_the_same_with_the_way_in() -> None:
    admin = make_user(is_instance_admin=True)
    make_post(admin, status=RoutePost.Status.DRAFT)
    draft = Client().get("/routes/mall-loop")
    missing = Client().get("/routes/no-such-post")
    assert draft.status_code == missing.status_code == 404
    for response, slug in ((draft, "mall-loop"), (missing, "no-such-post")):
        body = response.content.decode()
        assert route_posts.SIGN_IN_FOR_DRAFTS in body
        assert f'href="/auth/login?next=%2Froutes%2F{slug}"' in body
        assert response["Cache-Control"] == "no-store"
    assert draft.content.decode().replace("mall-loop", "x") == missing.content.decode().replace(
        "no-such-post", "x"
    )
    # Signed in, a rider who is not an admin is not told to sign in.
    rider = signed_in(make_user()).get("/routes/mall-loop").content.decode()
    assert route_posts.SIGN_IN_FOR_DRAFTS not in rider and route_posts.NOT_FOUND in rider
    assert "mall-loop" in signed_in(admin).get("/routes/mall-loop").content.decode()


@db
def test_an_upload_link_fills_a_draft_only_never_a_published_post() -> None:
    admin = make_user(is_instance_admin=True)
    post = described_draft(admin)
    link = route_posts.photo_link_path(post, post.photos.first())
    RoutePost.objects.filter(pk=post.pk).update(status=RoutePost.Status.PUBLISHED)
    assert Client().post(link, phone_jpeg(), content_type="image/jpeg").status_code == 404
    assert post.photos.filter(image__isnull=False).count() == 0


@db
def test_a_link_for_a_photo_described_again_is_gone() -> None:
    admin = make_user(is_instance_admin=True)
    post = described_draft(admin)
    link = route_posts.photo_link_path(post, post.photos.first())
    post.photos.all().delete()
    assert Client().post(link, phone_jpeg(), content_type="image/jpeg").status_code == 404


@db
def test_two_sends_at_once_fill_a_photo_once() -> None:
    admin = make_user(is_instance_admin=True)
    post = described_draft(admin)
    first, second = (RoutePostPhoto.objects.get(pk=p.pk) for p in [post.photos.first()] * 2)
    cleaned = route_posts.clean_jpeg(phone_jpeg())
    empty = lambda: RoutePostPhoto.objects.filter(pk=first.pk, image__isnull=True)  # noqa: E731
    route_posts._keep_photo(first, cleaned, (4, 3), LINCOLN, only_if=empty())
    route_posts._keep_photo(second, cleaned, (4, 3), None, only_if=empty())
    assert first.pk is not None and second.pk is None
    assert RoutePostPhoto.objects.get(pk=first.pk).lat == LINCOLN[0]


@db
def test_an_upload_link_never_keeps_a_spot_at_the_authors_home() -> None:
    admin = make_user(is_instance_admin=True)
    MyGo.objects.update_or_create(
        user=admin, defaults={"home_lat": LINCOLN[0], "home_lon": LINCOLN[1]}
    )
    post = described_draft(admin)
    memorial, pool = post.photos.order_by("position")
    send = lambda path, body: Client().post(path, body, content_type="image/jpeg")  # noqa: E731
    by_exif = send(route_posts.photo_link_path(post, memorial), located_jpeg(*LINCOLN))
    by_link = Client().post(
        route_posts.photo_link_path(post, pool),
        phone_jpeg(),
        content_type="image/jpeg",
        headers={"X-Photo-Lat": str(LINCOLN[0]), "X-Photo-Lon": str(LINCOLN[1])},
    )
    assert by_exif.status_code == by_link.status_code == 201
    assert by_exif.json()["located"] is False and by_link.json()["located"] is False
    assert not post.photos.filter(lat__isnull=False).exists()


@db
def test_a_photo_at_the_senders_home_keeps_no_spot_even_on_anothers_post() -> None:
    author = make_user(is_instance_admin=True)
    make_post(author)
    sender = make_user(is_instance_admin=True)
    MyGo.objects.update_or_create(
        user=sender, defaults={"home_lat": LINCOLN[0], "home_lon": LINCOLN[1]}
    )
    _client, send = admin_client(sender)
    made = send({"photo": upload(located_jpeg(*LINCOLN)), "alt_text": "Near the sender's home"})
    assert made.status_code == 201
    assert RoutePostPhoto.objects.get().lat is None


def test_map_picture_rules_leave_photo_markers_alone():
    """The post map's sizing and hiding rules reach only its own preview picture.

    A descendant `img` selector also matched the photo thumbnails and the pop-out picture
    inside the live map, which then showed as a blank box (v0.22.2).
    """
    css = (Path(__file__).resolve().parents[1] / "frontend/src/post/post.css").read_text()
    for rules in (route_posts.STYLE, css):
        assert not re.search(r"\.post-map(\.map-ready)?\s+img\b", rules)
    assert ".post-map>img" in route_posts.STYLE
    assert re.search(r"\.post-map\.map-ready\s*>\s*img", css)
