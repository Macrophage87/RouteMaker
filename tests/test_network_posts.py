"""Network and advocacy posts (core.network_posts; the owner, 2026-12-12: "the infrastructure
within the blog, but a separate blog for bike advocacy and network analysis").

A post is an analysis built around maps, charts and data files, not a route: drafts are for
instance admins, unlisted posts are not indexed, withdrawn ones say so; the list groups published
posts by region; figures keep only what draws them; data files download with their own type; an
instance admin's assistant writes drafts through the connector and sends each figure and file to
its own one-time link.
"""

from __future__ import annotations

import json
import struct
import zlib
from itertools import count

import pytest
from django.test import Client
from django.utils import timezone
from test_connector import call, mcp, tokens_for
from test_route_posts import phone_jpeg

from core import network_posts, route_posts
from core.models import (
    AuditLogEntry,
    NetworkPost,
    NetworkPostFigure,
    NetworkPostFile,
    NetworkPostSection,
    Session,
    User,
)

db = pytest.mark.django_db(transaction=True)
_ids = count(99000)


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


def make_post(author: User | None = None, **changes) -> NetworkPost:
    fields = {
        "slug": "dc-barriers",
        "title": "What holds back DC's calm network",
        "summary": "Ten crossings matter most.\n\nMost are on wide avenues.",
        "region": "Washington, DC",
        "status": NetworkPost.Status.PUBLISHED,
        "author": author or make_user(is_instance_admin=True),
        "published_at": timezone.now(),
    }
    return NetworkPost.objects.create(**{**fields, **changes})


def chunk(kind: bytes, data: bytes) -> bytes:
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))


def png(width: int = 2, height: int = 2, extra: bytes = b"") -> bytes:
    """A small grey PNG, with `extra` chunks after its header."""
    raw = b"".join(b"\x00" + b"\x80" * width for _ in range(height))
    return (
        network_posts.PNG_SIGNATURE
        + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 0, 0, 0, 0))
        + extra
        + chunk(b"IDAT", zlib.compress(raw))
        + chunk(b"IEND", b"")
    )


TALKATIVE = (
    chunk(b"tEXt", b"Author\x00Someone at home")
    + chunk(b"eXIf", b"MM\x00*GPS 38.9,-77.0")
    + chunk(b"tIME", b"\x07\xea\x0c\x0c\x00\x00\x00")
    + chunk(b"gAMA", struct.pack(">I", 45455))
    + chunk(b"caBX", b"c2pa manifest")
)


def with_figure(post, data=None, **fields) -> NetworkPostFigure:
    cleaned, kind, (w, h) = network_posts.clean_image(data or png())
    return NetworkPostFigure.objects.create(
        post=post,
        alt_text=fields.pop("alt_text", "Map of the barriers"),
        image=cleaned,
        kind=kind,
        key=fields.pop("key", "0123456789abcdef"),
        width=w,
        height=h,
        **fields,
    )


# ---- Who sees what ----


@db
def test_drafts_are_for_admins_unlisted_is_not_indexed_withdrawn_is_gone() -> None:
    admin = make_user(is_instance_admin=True)
    post = make_post(admin, status=NetworkPost.Status.DRAFT)
    with_figure(post)
    NetworkPostFile.objects.create(post=post, name="ranked.csv", data=b"a,b\n1,2\n", size=8)
    for path in ("/network/dc-barriers", "/network/dc-barriers/files/ranked.csv"):
        assert Client().get(path).status_code == 404
    assert Client().get("/network/dc-barriers/figures/0123456789abcdef.png").status_code == 404
    assert signed_in(make_user()).get("/network/dc-barriers").status_code == 404
    page = signed_in(admin).get("/network/dc-barriers")
    assert page.status_code == 200 and route_posts.DRAFT_NOTE.encode() in page.content
    assert page["Cache-Control"] == "no-store" and page["X-Robots-Tag"] == "noindex"
    assert b"For admins" in page.content
    drafted = signed_in(admin).get("/network/dc-barriers/figures/0123456789abcdef.png")
    assert drafted.status_code == 200 and drafted["Cache-Control"] == "private, no-store"
    assert b"dc-barriers" not in Client().get("/network/").content

    post.status = NetworkPost.Status.UNLISTED
    post.save()
    page = Client().get("/network/dc-barriers")
    assert page.status_code == 200 and page["X-Robots-Tag"] == "noindex"
    assert route_posts.UNLISTED_NOTE.encode() in page.content
    assert b'<meta name="robots" content="noindex">' in page.content
    assert b"For admins" not in page.content
    assert b"dc-barriers" not in Client().get("/network/").content

    post.status = NetworkPost.Status.WITHDRAWN
    post.save()
    page = Client().get("/network/dc-barriers")
    assert page.status_code == 410 and route_posts.WITHDRAWN.encode() in page.content
    assert Client().get("/network/dc-barriers/files/ranked.csv").status_code == 404


@db
def test_signed_out_a_draft_and_a_missing_post_say_the_same_with_the_way_in() -> None:
    make_post(status=NetworkPost.Status.DRAFT)
    draft = Client().get("/network/dc-barriers")
    gone = Client().get("/network/no-such-post")
    assert draft.status_code == gone.status_code == 404
    body = draft.content.decode()
    assert route_posts.SIGN_IN_FOR_DRAFTS in body and network_posts.NOT_FOUND in body
    assert 'href="/auth/login?next=%2Fnetwork%2Fdc-barriers"' in body
    assert body.replace("dc-barriers", "x") == gone.content.decode().replace("no-such-post", "x")


# ---- The pages ----


@db
def test_the_post_page_has_its_parts_in_order_and_escapes_its_words() -> None:
    post = make_post(title="Crossings <b>& gaps</b>", summary="First <script>alert(1)</script>.")
    NetworkPostSection.objects.create(post=post, position=1, heading="The avenues", body="Wide.")
    with_figure(post, alt_text='The "map"', caption="Red is worst", place=0)
    with_figure(post, alt_text="Chart", key="fedcba9876543210", place=1, data=phone_jpeg())
    NetworkPostFigure.objects.create(post=post, alt_text="Waiting", place=0)
    NetworkPostFile.objects.create(
        post=post, name="ranked.csv", title="Ranked list", data=b"a\n" * 600, size=1200
    )
    NetworkPostFile.objects.create(post=post, name="later.geojson")
    page = Client().get("/network/dc-barriers")
    assert page.status_code == 200 and page["Content-Security-Policy"] == route_posts.CSP
    html = page.content.decode()
    assert "<script" not in html and "&lt;script&gt;" in html
    assert "Crossings &lt;b&gt;&amp; gaps&lt;/b&gt;" in html
    order = [
        "<h1>",
        "Washington, DC · ",
        "<p>First &lt;script&gt;",
        'alt="The &quot;map&quot;"',
        "Red is worst",
        "<h2>The avenues</h2>",
        "/figures/fedcba9876543210.jpg",
        '<h2 id="data-h">Data</h2>',
        'href="/network/dc-barriers/files/ranked.csv" download>Ranked list</a> (CSV, 1 KB)',
        "By RouteMaker",
    ]
    at = [html.index(part) for part in order]
    assert at == sorted(at)
    # Not shown until its bytes come.
    assert "Waiting" not in html and "later.geojson" not in html
    # Both blogs in the header, each linking the other.
    assert '<a href="/routes/">Featured routes</a>' in html
    assert '<a href="/network/" aria-current="true">Network and advocacy</a>' in html
    routes = Client().get("/routes/").content.decode()
    assert '<a href="/network/">Network and advocacy</a>' in routes
    # The link preview's picture is the first figure.
    assert '<meta property="og:title" content="Crossings &lt;b&gt;&amp; gaps&lt;/b&gt;">' in html
    assert (
        '<meta property="og:image" content="http://testserver/network/dc-barriers/figures/'
        '0123456789abcdef.png">'
    ) in html
    assert '<meta property="og:description" content="First &lt;script&gt;' in html


@db
def test_the_list_groups_published_posts_by_region_with_their_first_figure() -> None:
    author = make_user(is_instance_admin=True)
    dc = make_post(author, sort_weight=2)
    with_figure(dc, place=1, key="1111111111111111")
    with_figure(dc, place=0, key="2222222222222222")
    make_post(author, slug="moco-gaps", title="Montgomery gaps", region="Montgomery County, MD")
    make_post(author, slug="dc-trails", title="DC trails", sort_weight=1)
    make_post(author, slug="hidden", title="Hidden", status=NetworkPost.Status.UNLISTED)
    page = Client().get("/network/")
    html = page.content.decode()
    assert page.status_code == 200 and "<h1>Network and advocacy</h1>" in html
    order = [
        "<h2>Washington, DC</h2>",
        "/figures/2222222222222222.png",
        "What holds back DC",
        "Ten crossings matter most.",
        "DC trails",
        "<h2>Montgomery County, MD</h2>",
        "Montgomery gaps",
    ]
    at = [html.index(part) for part in order]
    assert at == sorted(at)
    assert "1111111111111111" not in html and "Hidden" not in html
    assert (
        '<link rel="alternate" type="application/atom+xml" title="Network and advocacy"'
        ' href="/network/feed.xml">'
    ) in html


@db
def test_an_empty_list_says_so() -> None:
    page = Client().get("/network/")
    assert network_posts.NONE_YET.encode() in page.content


@db
def test_the_feed_lists_published_posts() -> None:
    make_post(summary="Ten <crossings> matter.\nMore.")
    make_post(slug="a-draft", title="A draft", status=NetworkPost.Status.DRAFT)
    feed = Client().get("/network/feed.xml")
    assert feed.status_code == 200
    assert feed["Content-Type"] == "application/atom+xml; charset=utf-8"
    xml = feed.content.decode()
    assert '<feed xmlns="http://www.w3.org/2005/Atom">' in xml
    assert "<title>What holds back DC&#x27;s calm network</title>" in xml
    assert '<link href="http://testserver/network/dc-barriers"/>' in xml
    assert "<summary>Ten &lt;crossings&gt; matter.</summary>" in xml
    assert "<updated>" in xml and "A draft" not in xml
    from xml.etree import ElementTree

    root = ElementTree.fromstring(feed.content)
    assert len(root.findall("{http://www.w3.org/2005/Atom}entry")) == 1


# ---- Figures and files ----


def test_a_png_keeps_only_the_chunks_that_draw_it() -> None:
    raw = png(3, 2, TALKATIVE)
    cleaned, size = network_posts.clean_png(raw)
    assert size == (3, 2)
    for gone in (b"tEXt", b"Someone at home", b"eXIf", b"GPS", b"tIME", b"caBX", b"c2pa"):
        assert gone not in cleaned
    assert b"gAMA" in cleaned and cleaned == png(3, 2, chunk(b"gAMA", struct.pack(">I", 45455)))
    # Not a PNG, a bad CRC, cut short, or something after its end.
    assert network_posts.clean_png(b"GIF89a" + raw[6:]) is None
    broken = bytearray(raw)
    broken[-5] ^= 1
    assert network_posts.clean_png(bytes(broken)) is None
    assert network_posts.clean_png(raw[:-12]) is None
    assert network_posts.clean_png(raw + b"PK\x03\x04") is None
    no_picture = network_posts.PNG_SIGNATURE + raw[8:33] + chunk(b"IEND", b"")
    assert network_posts.clean_png(no_picture) is None


def test_a_jpeg_figure_loses_its_exif_and_sizes_are_capped() -> None:
    cleaned, kind, size = network_posts.clean_image(phone_jpeg())
    assert kind == "jpeg" and size == (4, 3)
    for gone in (b"Exif", b"GPS", b"xmpmeta", b"Shot at home"):
        assert gone not in cleaned
    assert network_posts.clean_image(b"") is None
    big = png(extra=chunk(b"zzZZ", b"x" * network_posts.IMAGE_MAX_BYTES))
    assert network_posts.clean_image(big) is None
    assert network_posts.clean_image(png(network_posts.IMAGE_MAX_EDGE + 1, 1)) is None


@db
def test_a_data_file_downloads_with_its_type_and_name() -> None:
    post = make_post()
    rows = b"listed_as,road\n1,Florida Ave NW\n"
    NetworkPostFile.objects.create(post=post, name="ranked.csv", data=rows, size=len(rows))
    geo = json.dumps({"type": "FeatureCollection", "features": []}).encode()
    NetworkPostFile.objects.create(post=post, name="ranked.geojson", data=geo, size=len(geo))
    got = Client().get("/network/dc-barriers/files/ranked.csv")
    assert got.status_code == 200 and got.content == rows
    assert got["Content-Type"] == "text/csv; charset=utf-8"
    assert got["Content-Disposition"] == 'attachment; filename="ranked.csv"'
    assert got["X-Content-Type-Options"] == "nosniff"
    got = Client().get("/network/dc-barriers/files/ranked.geojson")
    assert got["Content-Type"] == "application/geo+json"
    for missing in ("other.csv", "ranked.CSV", "..%2Franked.csv", "ranked.exe"):
        assert Client().get(f"/network/dc-barriers/files/{missing}").status_code == 404
    figure = with_figure(post)
    shown = Client().get(network_posts.figure_path(post, figure))
    assert shown["Content-Type"] == "image/png" and shown["Cache-Control"] == "public, max-age=3600"
    assert Client().get("/network/dc-barriers/figures/0123456789abcdef.jpg").status_code == 404


def test_a_file_is_refused_for_its_name_kind_or_size() -> None:
    for bad in ("ranked.exe", "Ranked.csv", "../ranked.csv", "ranked", ".csv", "a b.csv"):
        assert network_posts.file_name_problem(bad), bad
    assert network_posts.file_name_problem("ranked-rated.csv") is None
    check = network_posts.check_file
    assert check("a.csv", b"a,b\n") is None and check("a.csv", "﻿a,b\n".encode()) is None
    assert check("a.csv", b"\xff\xfe\x00") and check("a.csv", b"a\x00b")
    assert check("a.json", b"{nope") and check("a.geojson", b"[1, 2]")
    assert check("a.geojson", b'{"type": "Feature"}') is None
    assert check("a.csv", b"a" * (network_posts.FILE_MAX_BYTES + 1))
    assert check("a.csv", b"")


@db
def test_an_admin_sends_figures_and_files_on_the_page() -> None:
    admin = make_user(is_instance_admin=True)
    post = make_post(admin, status=NetworkPost.Status.DRAFT)
    figure = NetworkPostFigure.objects.create(post=post, alt_text="Map")
    item = NetworkPostFile.objects.create(post=post, name="ranked.csv")
    browser = signed_in(admin)
    page = browser.get("/network/dc-barriers").content.decode()
    assert f'value="figure-{figure.pk}"' in page and f'value="file-{item.pk}"' in page
    csrf = browser.cookies["csrftoken"].value
    from django.core.files.uploadedfile import SimpleUploadedFile

    def send(target, name, data):
        return browser.post(
            "/network/dc-barriers/upload",
            {"item": target, "upload": SimpleUploadedFile(name, data)},
            HTTP_X_CSRFTOKEN=csrf,
        )

    assert send(f"figure-{figure.pk}", "m.png", b"not a picture").status_code == 400
    made = send(f"figure-{figure.pk}", "m.png", png(4, 4, TALKATIVE))
    assert made.status_code == 303 and made["Location"].startswith("/network/dc-barriers")
    figure.refresh_from_db()
    assert figure.kind == "png" and (figure.width, figure.height) == (4, 4)
    assert b"tEXt" not in bytes(figure.image)
    assert send(f"file-{item.pk}", "r.csv", b"a,b\n1,2\n").status_code == 303
    item.refresh_from_db()
    assert bytes(item.data) == b"a,b\n1,2\n" and item.size == 8
    # Riders and signed-out readers cannot send, and the form needs its CSRF token.
    rider = signed_in(make_user())
    refused = rider.post("/network/dc-barriers/upload", {"item": f"file-{item.pk}"})
    assert refused.status_code in (403, 404)
    no_token = Client(enforce_csrf_checks=True)
    no_token.force_login(admin)
    assert no_token.post("/network/dc-barriers/upload", {}).status_code == 403
    assert AuditLogEntry.objects.filter(action="network_post.figure", outcome="refused").exists()


# ---- Drafts sent by an assistant ----

POST = {
    "slug": "dc-barriers",
    "title": "What holds back DC's calm network",
    "summary": "Ten crossings matter most.",
    "region": "Washington, DC",
    "sections": [{"heading": "Method", "body": "Trips between homes and jobs."}],
    "figures": [{"alt_text": "Map of barriers", "caption": "Red is worst", "place": 1}],
    "files": [{"name": "ranked.csv", "title": "Ranked list"}],
}


def admin_token():
    user, tokens, _ = tokens_for(make_user(is_instance_admin=True))
    return user, tokens["access_token"]


@db
def test_only_an_instance_admin_is_offered_the_tool() -> None:
    _user, tokens, _ = tokens_for()
    token = tokens["access_token"]
    names = [t["name"] for t in mcp(token, "tools/list").json()["result"]["tools"]]
    assert "draft_network_post" not in names
    r = mcp(token, "tools/call", {"name": "draft_network_post", "arguments": POST})
    assert r.json()["error"]["code"] == -32602
    rider = make_user()
    assert network_posts.write_draft(rider, POST)[0] is None
    assert not NetworkPost.objects.exists()
    _admin, token = admin_token()
    names = [t["name"] for t in mcp(token, "tools/list").json()["result"]["tools"]]
    assert "draft_network_post" in names


@db
def test_an_assistant_writes_a_draft_and_sends_its_figures_and_files_once() -> None:
    user, token = admin_token()
    out = call(token, "draft_network_post", POST)
    assert not out["isError"], out
    answer = out["structuredContent"]
    assert answer["status"] == "draft"
    assert answer["page"] == "http://testserver/network/dc-barriers"
    post = NetworkPost.objects.get()
    assert post.author_id == user.pk and post.status == NetworkPost.Status.DRAFT
    assert [s.heading for s in post.sections.all()] == ["Method"]
    assert AuditLogEntry.objects.filter(action="network_post.draft").count() == 1
    assert Client().get("/network/dc-barriers").status_code == 404
    [figure_link] = answer["figure_uploads"]
    [file_link] = answer["file_uploads"]
    assert figure_link["place"] == 1 and file_link["name"] == "ranked.csv"
    figure_path = figure_link["upload_url"].removeprefix("http://testserver")
    file_path = file_link["upload_url"].removeprefix("http://testserver")
    assert figure_path.startswith("/network/dc-barriers/figures/send/")
    assert file_path.startswith("/network/dc-barriers/files/send/")

    def send(path, body, kind):
        return Client(enforce_csrf_checks=True).post(path, body, content_type=kind)

    # The wrong type, not a picture, a figure's link used for a file.
    assert send(figure_path, png(), "image/jpeg").status_code == 400
    assert send(figure_path, b"nope", "image/png").status_code == 400
    assert send(file_path, b"a,b\n", "application/pdf").status_code == 400
    swapped = file_path.replace("/files/send/", "/figures/send/")
    assert send(swapped, png(), "image/png").status_code == 404
    made = send(figure_path, png(5, 5, TALKATIVE), "image/png")
    assert made.status_code == 201
    assert send(figure_path, png(), "image/png").status_code == 409
    assert send(file_path, b"a,b\n1,2\n", "text/csv").status_code == 201
    figure = post.figures.get()
    assert figure.width == 5 and b"Someone at home" not in bytes(figure.image)
    page = signed_in(user).get("/network/dc-barriers").content.decode()
    assert made.json()["url"] in page and "ranked.csv" in page

    # Again without replace: refused. With it: rewritten; what was sent stays.
    taken = call(token, "draft_network_post", POST)
    assert taken["isError"] and "send replace" in taken["content"][0]["text"]
    resent = call(token, "draft_network_post", {**POST, "replace": True})
    assert resent["isError"] and "already has its data" in resent["content"][0]["text"]
    again = call(
        token,
        "draft_network_post",
        {**POST, "summary": "Twelve.", "sections": [], "files": [], "replace": True,
         "figures": [{"alt_text": "Chart"}]},
    )  # fmt: skip
    assert not again["isError"], again
    post.refresh_from_db()
    assert post.summary == "Twelve." and not post.sections.exists()
    assert post.figures.count() == 2 and post.files.get().size == 8

    # A post that has left draft is the admin's: refused, and its links no longer fill it.
    waiting = again["structuredContent"]["figure_uploads"][0]["upload_url"]
    for status in ("published", "unlisted", "withdrawn"):
        NetworkPost.objects.filter(pk=post.pk).update(status=status)
        refused = call(token, "draft_network_post", {**POST, "replace": True})
        assert refused["isError"] and "no longer a draft" in refused["content"][0]["text"]
        path = waiting.removeprefix("http://testserver")
        assert send(path, png(), "image/png").status_code == 404
    assert NetworkPost.objects.get().summary == "Twelve."


@db
def test_an_upload_link_runs_out_and_cannot_be_forged() -> None:
    from unittest import mock

    admin = make_user(is_instance_admin=True)
    post, problem = network_posts.write_draft(admin, POST)
    assert problem is None
    path = network_posts.link_path(post, post.files.get())
    later = timezone.now().timestamp() + network_posts.LINK_SECONDS + 60
    with mock.patch("django.core.signing.time.time", return_value=later):
        late = Client().post(path, b"a\n", content_type="text/csv")
    assert late.status_code == 404
    forged = path[:-3] + ("aaa" if not path.endswith("aaa") else "bbb")
    assert Client().post(forged, b"a\n", content_type="text/csv").status_code == 404
    assert post.files.get().data is None


def test_bad_drafts_are_refused_with_the_reason() -> None:
    admin = User(is_instance_admin=True)
    for change, words in (
        ({"slug": "Not A Slug"}, "slug"),
        ({"region": ""}, "region: required"),
        ({"figures": [{"alt_text": "x", "place": 2}]}, "place is 0"),
        ({"files": [{"name": "x.exe"}]}, "ending .csv"),
        ({"files": [{"name": "a.csv"}, {"name": "a.csv"}]}, "each name once"),
        ({"sections": [{"heading": "A", "marker": "1234"}]}, "section 1, marker"),
        ({"sections": [{"heading": "A", "shape": {"type": "Polygon"}}]}, "section 1, shape"),
        ({"sections": [{"heading": "A", "level": "x" * 25}]}, "section 1, level"),
        ({"sections": [{"heading": "A", "trips": "x" * 25}]}, "section 1, trips"),
        ({"sections": [{"heading": "A", "detour": "x" * 161}]}, "section 1, detour"),
        ({"sections": [{"heading": "A", "chips": ["a"] * 7}]}, "section 1, chips"),
        ({"sections": [{"heading": "A", "chips": ["x" * 25]}]}, "section 1, chips"),
        ({"sections": [{"heading": "A", "chips": [" "]}]}, "section 1, chips"),
        ({"sections": [{"heading": "A", "chips": "4 lanes"}]}, "section 1, chips"),
        ({"sections": [{"heading": "A", "chips": [4]}]}, "section 1, chips"),
    ):
        post, problem = network_posts.write_draft(admin, {**POST, **change})
        assert post is None and words in problem, (change, problem)


@db
def test_an_upload_link_stops_when_its_author_is_no_longer_an_instance_admin() -> None:
    admin = make_user(is_instance_admin=True)
    post, problem = network_posts.write_draft(admin, POST)
    assert problem is None
    path = network_posts.link_path(post, post.files.get())
    for change in ({"is_instance_admin": False}, {"is_banned": True}, {"is_deleted": True}):
        User.objects.filter(pk=admin.pk).update(**change)
        refused = Client().post(path, b"a,b\n", content_type="text/csv")
        assert refused.status_code == 404, change
        User.objects.filter(pk=admin.pk).update(
            is_instance_admin=True, is_banned=False, is_deleted=False
        )
    assert post.files.get().data is None
    assert Client().post(path, b"a,b\n", content_type="text/csv").status_code == 201


@db
def test_a_csv_link_takes_text_plain_and_application_csv() -> None:
    admin = make_user(is_instance_admin=True)
    fields = {**POST, "files": [{"name": "a.csv"}, {"name": "b.csv"}]}
    post, problem = network_posts.write_draft(admin, fields)
    assert problem is None
    for name, kind in (("a.csv", "text/plain"), ("b.csv", "application/csv")):
        path = network_posts.link_path(post, post.files.get(name=name))
        assert Client().post(path, b"a,b\n", content_type=kind).status_code == 201, kind


@db
def test_a_first_draft_racing_another_for_its_slug_is_told_the_slug_is_taken() -> None:
    from unittest import mock

    admin = make_user(is_instance_admin=True)
    first = make_post(admin, status=NetworkPost.Status.DRAFT, summary="The first.")
    # The other draft's row was not there when this one looked, so this one inserts too.
    with mock.patch.object(
        NetworkPost.objects, "select_for_update", return_value=NetworkPost.objects.none()
    ):
        post, problem = network_posts.write_draft(admin, POST)
    assert post is None and problem == network_posts.SLUG_TAKEN
    assert NetworkPost.objects.get().pk == first.pk
    assert NetworkPost.objects.get().summary == "The first."
    assert not AuditLogEntry.objects.filter(action="network_post.draft").exists()


@db
def test_a_file_with_its_data_keeps_its_name_in_the_admin() -> None:
    from core.admin import NetworkPostFileForm

    post = make_post()
    sent = NetworkPostFile.objects.create(post=post, name="ranked.csv", data=b"a\n", size=2)
    form = NetworkPostFileForm(
        {"name": "ranked.json", "title": "Ranked", "position": "1"}, instance=sent
    )
    assert form.is_valid(), form.errors
    assert form.save().name == "ranked.csv"
    waiting = NetworkPostFile.objects.create(post=post, name="later.csv")
    form = NetworkPostFileForm(
        {"name": "later.geojson", "title": "", "position": "2"}, instance=waiting
    )
    assert form.is_valid(), form.errors
    assert form.save().name == "later.geojson"


@db
def test_figures_and_files_say_how_long_to_keep_them_and_run_nothing() -> None:
    admin = make_user(is_instance_admin=True)
    post = make_post(admin, status=NetworkPost.Status.DRAFT)
    figure = with_figure(post)
    NetworkPostFile.objects.create(post=post, name="ranked.csv", data=b"a,b\n", size=4)
    paths = (network_posts.figure_path(post, figure), "/network/dc-barriers/files/ranked.csv")
    sandboxed = "default-src 'none'; sandbox"
    for status, cache in (
        (NetworkPost.Status.DRAFT, "private, no-store"),
        (NetworkPost.Status.UNLISTED, "public, max-age=3600"),
        (NetworkPost.Status.PUBLISHED, "public, max-age=3600"),
    ):
        NetworkPost.objects.filter(pk=post.pk).update(status=status)
        for path in paths:
            got = signed_in(admin).get(path)
            assert got.status_code == 200, (status, path)
            assert got["Content-Security-Policy"] == sandboxed
            assert got["X-Content-Type-Options"] == "nosniff"
            # A file's address stays when its data changes: a shown one is asked again.
            shown_file = "/files/" in path and status != NetworkPost.Status.DRAFT
            assert got["Cache-Control"] == ("no-cache" if shown_file else cache), (status, path)
    # Signed out, or signed in as a rider, a draft's figure and file are not there; nor are a
    # withdrawn post's for anyone.
    NetworkPost.objects.filter(pk=post.pk).update(status=NetworkPost.Status.DRAFT)
    for path in paths:
        assert Client().get(path).status_code == 404
        assert signed_in(make_user()).get(path).status_code == 404
    NetworkPost.objects.filter(pk=post.pk).update(status=NetworkPost.Status.WITHDRAWN)
    for path in paths:
        assert Client().get(path).status_code == 404
        assert signed_in(admin).get(path).status_code == 404


@db
def test_the_feed_leaves_out_characters_xml_cannot_hold() -> None:
    make_post(title="Bad\x01 \x0bbytes\x1f", summary="A\x08 summary\tstays.", byline="Me\x0c")
    feed = Client().get("/network/feed.xml")
    from xml.etree import ElementTree

    root = ElementTree.fromstring(feed.content)
    atom = "{http://www.w3.org/2005/Atom}"
    entry = root.find(f"{atom}entry")
    assert entry.find(f"{atom}title").text == "Bad bytes"
    assert entry.find(f"{atom}summary").text == "A summary\tstays."
    assert entry.find(f"{atom}author/{atom}name").text == "Me"


@db
def test_the_index_is_the_current_page_and_names_its_address_and_feed() -> None:
    post = make_post()
    index = Client().get("/network/").content.decode()
    assert '<a href="/network/" aria-current="page">Network and advocacy</a>' in index
    assert '<link rel="canonical" href="http://testserver/network/">' in index
    assert network_posts.FEED_LINK in index
    page = Client().get(post.get_absolute_url()).content.decode()
    assert '<a href="/network/" aria-current="true">Network and advocacy</a>' in page
    assert network_posts.FEED_LINK in page
    routes = Client().get("/routes/").content.decode()
    assert '<a href="/routes/" aria-current="page">Featured routes</a>' in routes


def test_the_tool_s_slug_has_the_pattern_the_server_checks() -> None:
    import re

    from core.connector import mcp_module

    [tool] = [t for t in mcp_module().TOOLS if t["name"] == "draft_network_post"]
    pattern = re.compile(tool["inputSchema"]["properties"]["slug"]["pattern"])
    for slug in ("dc-barriers", "a1", "x"):
        assert pattern.search(slug) and route_posts.SLUG_RE.fullmatch(slug)
    for slug in ("Not-A-Slug", "a--b", "-a", "a-", "a_b", ""):
        assert not pattern.search(slug) and not route_posts.SLUG_RE.fullmatch(slug)


# ---- Sections: words, anchors, the headline map ----

LINE = {"type": "LineString", "coordinates": [[-77.06, 38.923], [-77.05, 38.923], [-77.04, 38.923]]}


def test_a_body_has_subheadings_bullets_and_paragraphs_all_escaped() -> None:
    body = (
        "Calvert St <b>bridge</b>.\nSecond line.\n\n## Nearest calm detour\n"
        "- Woodley Rd & 2.8 mi\n- No <i>calm</i> crossing\nAfter the list.\n\n##\n-\n"
    )
    assert network_posts._body(body) == (
        "<p>Calvert St &lt;b&gt;bridge&lt;/b&gt;.<br>Second line.</p>"
        "<h3>Nearest calm detour</h3>"
        "<ul><li>Woodley Rd &amp; 2.8 mi</li><li>No &lt;i&gt;calm&lt;/i&gt; crossing</li></ul>"
        "<p>After the list.</p><p>##<br>-</p>"
    )
    assert network_posts._body("") == ""


@pytest.mark.parametrize(
    ("body", "html"),
    [
        (
            "See [DC <b>gaps</b>](/network/dc-low-stress-network-barriers#calvert-st).",
            '<p>See <a href="/network/dc-low-stress-network-barriers#calvert-st">'
            "DC &lt;b&gt;gaps&lt;/b&gt;</a>.</p>",
        ),
        (
            "- [MoCo](https://example.org/a?b=1&c=2)",
            '<ul><li><a href="https://example.org/a?b=1&amp;c=2" rel="noopener">MoCo</a></li></ul>',
        ),
        (
            '[a](https://x.org/"onmouseover=1)',
            '<p><a href="https://x.org/&quot;onmouseover=1" rel="noopener">a</a></p>',
        ),
        # A subheading's link is a link too.
        (
            "## See [DC](/network/dc-gaps)",
            '<h3>See <a href="/network/dc-gaps">DC</a></h3>',
        ),
        # One level of balanced parentheses stays in the address.
        (
            "[Foo](https://en.wikipedia.org/wiki/Foo_(bar))",
            '<p><a href="https://en.wikipedia.org/wiki/Foo_(bar)" rel="noopener">Foo</a></p>',
        ),
        # Any other target stays as typed.
        ("[x](javascript:alert(1))", "<p>[x](javascript:alert(1))</p>"),
        ("[x](JavaScript:alert(1))", "<p>[x](JavaScript:alert(1))</p>"),
        ("[y](http://example.org)", "<p>[y](http://example.org)</p>"),
        ("[z](/routes/r)", "<p>[z](/routes/r)</p>"),
        ("[w](network/a)", "<p>[w](network/a)</p>"),
        ("[e](//evil.com)", "<p>[e](//evil.com)</p>"),
        ("[a](/network/../admin)", "<p>[a](/network/../admin)</p>"),
        ("[a](/network//evil.com)", "<p>[a](/network//evil.com)</p>"),
        ("[a](/network/a\\b)", "<p>[a](/network/a\\b)</p>"),
        ("[a](https://x.org/((a)))", "<p>[a](https://x.org/((a)))</p>"),
        # Nested brackets: only the inner pair is a link.
        ("[a [b](/network/c)]", '<p>[a <a href="/network/c">b</a>]</p>'),
        # A newline inside the brackets ends the line first: no link.
        ("[a\nb](/network/c)", "<p>[a<br>b](/network/c)</p>"),
    ],
)
def test_a_body_links_to_posts_and_https_pages_and_leaves_other_targets_as_text(
    body: str, html: str
) -> None:
    assert network_posts._body(body) == html


def test_a_detour_links_but_a_card_s_level_chips_and_trips_stay_text() -> None:
    section = NetworkPostSection(
        heading="Calvert St",
        level="[Busy](/network/a)",
        chips=["[c](/network/b)"],
        trips="[t](/network/c)",
        detour="Via [Woodley Rd](/network/woodley)",
    )
    card = network_posts._card(section, "calvert-st", "")
    assert 'Via <a href="/network/woodley">Woodley Rd</a></p>' in card
    assert '<span class="fact level">[Busy](/network/a)</span>' in card
    assert '<span class="fact">[c](/network/b)</span>' in card
    assert '<span class="trips">[t](/network/c)</span>' in card


@db
def test_the_summary_links_on_the_page_and_shows_only_its_words_in_the_list_and_feed() -> None:
    make_post(summary="By county: [Montgomery](/network/moco-gaps) and more.")
    html = Client().get("/network/dc-barriers").content.decode()
    assert '<p>By county: <a href="/network/moco-gaps">Montgomery</a> and more.</p>' in html
    assert '<meta property="og:description" content="By county: Montgomery and more.">' in html
    assert "<p>By county: Montgomery and more.</p>" in Client().get("/network/").content.decode()
    xml = Client().get("/network/feed.xml").content.decode()
    assert "<summary>By county: Montgomery and more.</summary>" in xml


def test_anchors_come_from_headings_once_each_and_never_the_page_s_own() -> None:
    sections = [
        NetworkPostSection(heading=h)
        for h in ("Calvert St NW bridge", "Calvert St NW bridge", "Data H", "!!!", "Overview")
    ]
    assert network_posts.section_ids(sections) == [
        "calvert-st-nw-bridge",
        "calvert-st-nw-bridge-2",
        "data-h-2",
        "section-4",
        "overview-2",
    ]


def test_a_shape_is_a_small_point_or_line_in_longitude_and_latitude() -> None:
    clean = network_posts.clean_shape
    assert clean(None) == (None, None)
    assert clean({"type": "Point", "coordinates": [-77.0123456789, 38.9, 12]}) == (
        {"type": "Point", "coordinates": [-77.012346, 38.9]},
        None,
    )
    multi = {"type": "MultiLineString", "coordinates": [LINE["coordinates"]], "extra": "x"}
    assert clean(multi)[0] == {"type": "MultiLineString", "coordinates": [LINE["coordinates"]]}
    too_many = [[-77 + i / 1e4, 38.9] for i in range(network_posts.SHAPE_POINTS_MAX + 1)]
    for bad in (
        {"type": "Polygon", "coordinates": [LINE["coordinates"]]},
        {"type": "Point", "coordinates": [200, 38.9]},
        {"type": "Point", "coordinates": [float("nan"), 38.9]},
        {"type": "Point", "coordinates": [True, 38.9]},
        {"type": "Point", "coordinates": [10**400, 38.9]},
        {"type": "LineString", "coordinates": [[-77, 38.9]]},
        {"type": "LineString", "coordinates": too_many},
        {"type": "MultiLineString", "coordinates": []},
        {"type": "MultiLineString", "coordinates": [[[-77, 38.9], "x"]]},
        "LineString",
    ):
        assert clean(bad)[0] is None and "shape:" in clean(bad)[1], bad


def test_a_marker_sits_on_a_point_or_halfway_along_the_longest_line() -> None:
    at = network_posts.marker_at
    assert at({"type": "Point", "coordinates": [-77.0, 38.9]}) == [-77.0, 38.9]
    assert at({"type": "LineString", "coordinates": [[0, 0], [0.02, 0], [0.02, 0.02]]}) == [
        0.02,
        0.0,
    ]
    short_then_long = [[[0, 0], [0, 1]], [[5, 5], [9, 5]]]
    assert at({"type": "MultiLineString", "coordinates": short_then_long}) == [7.0, 5.0]


def test_street_view_looks_from_a_point_or_halfway_along_the_longest_line() -> None:
    url = network_posts.street_view_url
    base = "https://www.google.com/maps/@?api=1&map_action=pano&viewpoint="
    # A point: its own place, to 5 decimals, and no heading.
    point = {"type": "Point", "coordinates": [-77.0123456, 38.9123456]}
    assert url(point) == base + "38.91235,-77.01235"
    # A line: halfway along, looking along it (east, then north, then west, then south).
    east = {"type": "LineString", "coordinates": [[-77.06, 38.9], [-77.04, 38.9]]}
    assert url(east) == base + "38.90000,-77.05000&heading=90"
    north = {"type": "LineString", "coordinates": [[-77.0, 38.9], [-77.0, 38.91], [-77.0, 38.92]]}
    assert url(north) == base + "38.91000,-77.00000&heading=0"
    west = {"type": "LineString", "coordinates": [[-77.04, 38.9], [-77.06, 38.9]]}
    assert url(west) == base + "38.90000,-77.05000&heading=270"
    south = {"type": "LineString", "coordinates": [[-77.0, 38.92], [-77.0, 38.9]]}
    assert url(south) == base + "38.91000,-77.00000&heading=180"
    # Halfway falls inside the second of three steps, which heads north-east.
    bend = {"type": "LineString", "coordinates": [[0, 0], [1, 0], [2, 1], [3, 1]]}
    assert url(bend) == base + "0.50000,1.50000&heading=45"
    # Halfway on a corner looks along the street the line turns onto.
    corner = {"type": "LineString", "coordinates": [[0, 0], [0.01, 0], [0.01, 0.01]]}
    assert url(corner) == base + "0.00000,0.01000&heading=0"
    # Lengths are on the ground: at 60 degrees north a degree east is half a degree north, so
    # halfway along 0.02 east then 0.01 north is where the line turns north.
    turn = {"type": "LineString", "coordinates": [[10, 60], [10.02, 60], [10.02, 60.01]]}
    assert url(turn) == base + "60.00000,10.02000&heading=0"
    # Several lines: the longest, whichever comes first.
    lines = {"type": "MultiLineString", "coordinates": [[[0, 0], [0, 1]], [[5, 5], [9, 5]]]}
    assert url(lines) == base + "5.00000,7.00000&heading=90"


@db
def test_places_are_ranked_cards_beside_the_map_and_other_sections_are_closed_folds() -> None:
    post = make_post(summary="Nine places hold it back.")
    NetworkPostSection.objects.create(
        post=post, position=1, heading="Calvert St NW bridge", marker="1", shape=LINE,
        body="## Nearest calm detour\n- None of any length.", level="Very busy",
        chips=["4 lanes", "25 mph", "No <bike> lane"], trips="+423 trips",
        detour="Woodley Rd & Cathedral Ave, +2.8 mi",
    )  # fmt: skip
    NetworkPostSection.objects.create(post=post, position=2, heading="How we measured it")
    point = {"type": "Point", "coordinates": [-77.015, 38.912]}
    NetworkPostSection.objects.create(
        post=post, position=3, heading="R.I. Ave <at> N.J. Ave", marker="A", shape=point
    )
    NetworkPostSection.objects.create(
        post=post, position=4, heading="The other side", body="Some say <no>."
    )
    with_figure(post, alt_text="Overview map", place=0)
    with_figure(post, alt_text="Second chart", key="fedcba9876543210", place=0)
    with_figure(post, alt_text="Calvert detours", key="00000000000000aa", place=1)
    html = Client().get("/network/dc-barriers").content.decode()
    order = [
        "<p>Nine places hold it back.</p>",
        # The map's place, hidden till its script draws it and from screen readers, with the
        # figure standing in for it...
        '<div id="overview" class="network-layout"><div class="map-side">'
        '<div id="network-map" class="network-map" aria-hidden="true" hidden></div>'
        '<figure class="photo lead"><a href="/network/dc-barriers/figures/0123456789abcdef.png"',
        # ...then the places in the order sent, each a closed card with its facts...
        '<section class="places" aria-labelledby="places-h"><h2 id="places-h">The places, ranked',
        '<li class="place" id="calvert-st-nw-bridge"><details><summary class="place-btn">'
        '<span class="mark">1</span> <span class="place-main"><span class="place-title">'
        'Calvert St NW bridge</span> <span class="facts"><span class="fact level">Very busy'
        '</span> <span class="fact">4 lanes</span> <span class="fact">25 mph</span> '
        '<span class="fact">No &lt;bike&gt; lane</span></span></span> '
        '<span class="trips">+423 trips</span></summary>',
        # ...and its words first, with its own figures, then the detour, then a Street View
        # link last (escaped, a new tab, named for the place).
        '<div class="place-body"><h3>Nearest calm detour</h3>',
        "/figures/00000000000000aa.png",
        '<p class="detour"><strong>Nearest calm detour:</strong>'
        " Woodley Rd &amp; Cathedral Ave, +2.8 mi</p>"
        '<p><a class="street-view" href="https://www.google.com/maps/@?'
        'api=1&amp;map_action=pano&amp;viewpoint=38.92300,-77.05000&amp;heading=90"'
        ' target="_blank" rel="noopener noreferrer" aria-label="Street View of Calvert St NW'
        ' bridge (Google, opens in a new tab)">Street View</a></p></div>',
        '<li class="place" id="ri-ave-at-nj-ave"><details><summary class="place-btn">'
        '<span class="mark">A</span> <span class="place-main"><span class="place-title">'
        "R.I. Ave &lt;at&gt; N.J. Ave</span></span></summary>"
        '<div class="place-body"><p><a class="street-view" href="https://www.google.com/maps/@?'
        'api=1&amp;map_action=pano&amp;viewpoint=38.91200,-77.01500" target="_blank"'
        ' rel="noopener noreferrer" aria-label="Street View of R.I. Ave &lt;at&gt; N.J. Ave'
        ' (Google, opens in a new tab)">Street View</a></p></div></details></li></ol></section>'
        "</div>",
        '<figure class="photo"><a href="/network/dc-barriers/figures/fedcba9876543210.png"',
        '<details class="post-fold" id="how-we-measured-it"><summary><h2>How we measured it</h2>'
        "</summary></details>",
        '<details class="post-fold" id="the-other-side"><summary><h2>The other side</h2></summary>'
        "<p>Some say &lt;no&gt;.</p></details>",
        '<script id="network-data" type="application/json">',
        '<script type="module" src="/post.js"></script>',
    ]
    at = [html.index(part) for part in order]
    assert at == sorted(at)
    assert "In this post" not in html and "Back to the map" not in html
    assert html.count("Calvert St NW bridge</span>") == 1
    tag = '<script id="network-data" type="application/json">'
    data = json.loads(html.split(tag)[1].split("<")[0])
    assert data == {
        "sections": [
            {
                "id": "calvert-st-nw-bridge",
                "heading": "Calvert St NW bridge",
                "marker": "1",
                "at": [-77.05, 38.923],
                "shape": LINE,
            },
            {
                "id": "ri-ave-at-nj-ave",
                "heading": "R.I. Ave <at> N.J. Ave",
                "marker": "A",
                "at": [-77.015, 38.912],
                "shape": point,
            },
        ]
    }
    # The heading's angle brackets are escaped inside the page's data too.
    assert "R.I. Ave \\u003Cat\\u003E" in html


@db
def test_a_place_with_a_marker_and_no_shape_is_a_card_on_a_page_with_no_script() -> None:
    post = make_post()
    NetworkPostSection.objects.create(post=post, position=1, heading="One", marker="1")
    NetworkPostSection.objects.create(post=post, position=2, heading="Method", body="Counted.")
    html = Client().get("/network/dc-barriers").content.decode()
    assert '<li class="place" id="one"><details><summary class="place-btn">' in html
    assert '<details class="post-fold" id="method">' in html
    assert "<script" not in html and 'id="network-map"' not in html
    # No shape, so nowhere to look: no Street View link.
    assert "Street View" not in html
    # No map to sit beside: the list alone, not an empty map column.
    assert (
        '<div id="overview"><section class="places"' in html
        and 'class="network-layout"' not in html
    )


@db
def test_a_post_without_shapes_has_no_map_and_no_script() -> None:
    post = make_post()
    NetworkPostSection.objects.create(post=post, position=1, heading="One", body="- a\n- b")
    NetworkPostSection.objects.create(post=post, position=2, heading="Two")
    with_figure(post, place=0)
    html = Client().get("/network/dc-barriers").content.decode()
    assert "<script" not in html and 'id="network-map"' not in html and "photo lead" not in html
    assert '<a href="#one">One</a>' in html and "Back to the map" not in html
    assert '<section id="one"><h2>One</h2><ul><li>a</li><li>b</li></ul></section>' in html


@db
def test_an_assistant_sends_shapes_and_markers_and_moves_figures_with_drop_figures() -> None:
    _, token = admin_token()
    sections = [
        {"heading": "Calvert St NW bridge", "marker": "1", "shape": LINE, "body": "- Wide."},
        {"heading": "Method"},
    ]
    out = call(token, "draft_network_post", {**POST, "sections": sections, "files": []})
    assert not out["isError"], out
    post = NetworkPost.objects.get()
    first = post.sections.get(position=1)
    assert (first.marker, first.shape) == ("1", LINE)
    assert post.sections.get(position=2).shape is None
    # Its figure sent at place 1 stays there on a replace...
    path = out["structuredContent"]["figure_uploads"][0]["upload_url"]
    sent = Client().post(path.removeprefix("http://testserver"), png(), content_type="image/png")
    assert sent.status_code == 201
    moved = {**POST, "sections": sections, "files": [], "replace": True}
    moved["figures"] = [{"alt_text": "Map of barriers", "place": 2}]
    kept = call(token, "draft_network_post", moved)
    assert not kept["isError"], kept
    assert sorted(post.figures.values_list("place", flat=True)) == [1, 2]
    # ...and drop_figures deletes them all, so each is described and sent again at its place.
    dropped = call(token, "draft_network_post", {**moved, "drop_figures": True})
    assert not dropped["isError"], dropped
    [link] = dropped["structuredContent"]["figure_uploads"]
    assert link["place"] == 2
    assert list(post.figures.values_list("place", "image")) == [(2, None)]
    # A rewrite refused for another reason keeps its figures.
    sent_file = {**moved, "drop_figures": True, "files": [{"name": "a.csv"}]}
    post.files.create(name="a.csv", data=b"a\n", size=2)
    stuck = call(token, "draft_network_post", sent_file)
    assert stuck["isError"] and post.figures.count() == 1
    # Without replace it does nothing to another draft: the slug is taken.
    refused = call(token, "draft_network_post", {**moved, "replace": False, "drop_figures": True})
    assert refused["isError"] and post.figures.count() == 1


@db
def test_the_admin_checks_a_section_s_shape() -> None:
    from django.core.exceptions import ValidationError

    post = make_post()
    section = NetworkPostSection(post=post, heading="A", shape={"type": "Polygon"})
    with pytest.raises(ValidationError):
        section.full_clean()
    section.shape = {"type": "Point", "coordinates": [-77.0, 38.9]}
    section.full_clean()


def test_chips_are_a_few_short_trimmed_texts() -> None:
    clean = network_posts.clean_chips
    assert clean(None) == ([], None)
    assert clean([" 4 lanes ", "25 mph"]) == (["4 lanes", "25 mph"], None)
    assert clean(["x" * 24] * 6)[1] is None
    for bad in (["x" * 25], ["a"] * 7, [""], "4 lanes", [None], {"a": 1}):
        assert clean(bad)[0] == [] and "chips:" in clean(bad)[1], bad


@db
def test_an_assistant_sends_a_place_s_card_facts() -> None:
    _, token = admin_token()
    place = {
        "heading": "Florida Ave NW",
        "marker": "4",
        "shape": LINE,
        "level": " Very busy ",
        "chips": ["4 lanes", " 25 mph", "21,000 cars/day", "No bike lane"],
        "trips": "+423 trips",
        "detour": "T St NW, +0.7 mi",
    }
    out = call(token, "draft_network_post", {**POST, "sections": [place, {"heading": "Method"}]})
    assert not out["isError"], out
    first, method = NetworkPost.objects.get().sections.all()
    assert (first.level, first.chips, first.trips, first.detour) == (
        "Very busy",
        ["4 lanes", "25 mph", "21,000 cars/day", "No bike lane"],
        "+423 trips",
        "T St NW, +0.7 mi",
    )
    assert (method.level, method.chips, method.trips, method.detour) == ("", [], "", "")


@db
def test_the_admin_takes_chips_one_per_line_and_checks_them() -> None:
    from core.admin import NetworkPostSectionForm

    post = make_post()
    form = NetworkPostSectionForm(
        data={"position": 1, "heading": "A", "marker": "1", "chips": "4 lanes\n\n 25 mph \n"},
        instance=NetworkPostSection(post=post),
    )
    assert form.is_valid(), form.errors
    assert form.save().chips == ["4 lanes", "25 mph"]
    again = NetworkPostSectionForm(instance=NetworkPostSection.objects.get())
    assert again.initial["chips"] == "4 lanes\n25 mph"
    long = NetworkPostSectionForm(
        data={"position": 1, "heading": "A", "chips": "x" * 25},
        instance=NetworkPostSection(post=post),
    )
    assert not long.is_valid() and "chips" in long.errors


# ---- Figures drawn live from a data file (the owner, 2026-12-22: "Can these images be made
# interactive as well, with the option to keep and see the static image?") ----

AREAS = {
    "kind": "areas",
    "name": "ward",
    "value": "stress",
    "bins": [1, 2, 3],
    "colors": ["#1A9850", "#fee08b", "#d73027"],
    "labels": ["Calm", "Busy", "Very busy"],
    "extra": ["trips"],
}
POINTS = {
    "kind": "points",
    "name": "crossing",
    "value": "stress",
    "size": "trips",
    "bins": [1, 3],
    "colors": ["#1a9850", "#d73027"],
}
TRIPS_CSV = b"place,before\nA,1\n"
BARS = {
    "kind": "bars",
    "category": "place",
    "series": [
        {"key": "before", "label": "Before", "color": "#9ca3af"},
        {"key": "after", "label": "After", "color": "#15803d"},
    ],
    "unit": "trips",
}


def test_a_view_is_checked_and_kept_to_what_draws_it() -> None:
    clean = network_posts.clean_view
    assert clean(None, "") == (None, None)
    made, problem = clean({**AREAS, "note": "dropped"}, "wards.geojson")
    assert problem is None and "note" not in made and made["colors"][0] == "#1a9850"
    assert clean(POINTS, "crossings.json")[1] is None
    assert clean(BARS, "trips.csv")[1] is None
    for view, name, words in (
        (AREAS, "", "come together"),
        (None, "wards.geojson", "come together"),
        (AREAS, "wards.exe", "data_file"),
        ({**AREAS, "kind": "pie"}, "wards.geojson", "kind is areas, points or bars"),
        (AREAS, "wards.csv", "areas reads a .geojson or .json file"),
        (BARS, "trips.geojson", "bars reads a .csv or .json file"),
        ({**AREAS, "value": 3}, "w.json", "value is a property's name"),
        ({**AREAS, "name": ""}, "w.json", "name is a property's name"),
        ({**AREAS, "bins": [3, 2, 1]}, "w.json", "bins, 1 to 8 numbers, ascending"),
        ({**AREAS, "bins": [1, "2", 3]}, "w.json", "ascending"),
        ({**AREAS, "bins": list(range(9)), "colors": ["#000000"] * 9}, "w.json", "bins"),
        ({**AREAS, "colors": ["red", "#fee08b", "#d73027"]}, "w.json", "colors"),
        ({**AREAS, "colors": ["#1a9850"]}, "w.json", 'one "#rrggbb" for each bin'),
        ({**AREAS, "labels": ["Calm"]}, "w.json", "labels"),
        ({**AREAS, "extra": ["a", "b", "c", "d", "e"]}, "w.json", "extra"),
        ({**POINTS, "size": 4}, "w.json", "size"),
        ({**BARS, "series": []}, "t.csv", "series, a list of 1 to 8"),
        ({**BARS, "series": [{"key": "a", "color": "#fff"}]}, "t.csv", "color"),
        ({**BARS, "category": None}, "t.csv", "category"),
        ({**BARS, "unit": "x" * 17}, "t.csv", "unit"),
    ):
        made, problem = clean(view, name)
        assert made is None and words in problem, (view, name, problem)


@db
def test_an_assistant_names_a_figure_s_data_file_and_view_and_bad_ones_are_refused() -> None:
    _, token = admin_token()
    sent = {
        **POST,
        "files": [{"name": "wards.geojson"}, {"name": "trips.csv"}],
        "figures": [
            {"alt_text": "Wards by stress", "data_file": "wards.geojson", "view": AREAS},
            {"alt_text": "Trips", "place": 1, "data_file": "trips.csv", "view": BARS},
            {"alt_text": "A picture only"},
        ],
    }
    out = call(token, "draft_network_post", sent)
    assert not out["isError"], out
    wards, trips, plain = NetworkPost.objects.get().figures.order_by("position")
    assert wards.data_file == "wards.geojson" and wards.view["kind"] == "areas"
    assert trips.view == BARS and (plain.data_file, plain.view) == ("", None)
    for figure, words in (
        ({"alt_text": "x", "data_file": "other.geojson", "view": AREAS}, "not one of the files"),
        ({"alt_text": "x", "data_file": "wards.geojson", "view": {**AREAS, "bins": [2, 1]}},
         "figure 1, view: bins"),
        ({"alt_text": "x", "view": AREAS}, "come together"),
    ):  # fmt: skip
        refused = call(token, "draft_network_post", {**sent, "replace": True, "figures": [figure]})
        assert refused["isError"] and words in refused["content"][0]["text"], refused


@db
def test_a_live_figure_has_its_switch_its_picture_and_its_data_and_runs_the_script() -> None:
    post = make_post()
    NetworkPostSection.objects.create(post=post, position=1, heading="Trips")
    NetworkPostFile.objects.create(post=post, name="trips.csv", data=TRIPS_CSV, size=17)
    NetworkPostFile.objects.create(post=post, name="wards.geojson")  # its data not sent yet
    live = with_figure(
        post, alt_text="Trips before and after", place=1, data_file="trips.csv", view=BARS
    )
    waiting = with_figure(
        post, alt_text="Wards", key="fedcba9876543210", data_file="wards.geojson", view=AREAS
    )
    html = Client().get("/network/dc-barriers").content.decode()
    assert '<script type="module" src="/post.js"></script>' in html
    assert f'<figure class="photo live" data-view="figure-data-{live.pk}">' in html
    assert (
        '<div class="view-switch" role="group" aria-label="Show the figure as" hidden>'
        '<button type="button" aria-pressed="true">Interactive</button>'
        '<button type="button" aria-pressed="false">Image</button></div>'
    ) in html
    # The picture stays, with its alt text, as the fallback and the Image choice.
    assert 'alt="Trips before and after"' in html and 'alt="Wards"' in html
    start = html.index(f'<script id="figure-data-{live.pk}" type="application/json">')
    data = json.loads(html[html.index(">", start) + 1 : html.index("</script>", start)])
    assert data == {"view": BARS, "data": "/network/dc-barriers/files/trips.csv"}
    # A figure whose data file has not come yet is only its picture.
    assert f'"figure-data-{waiting.pk}"' not in html
    assert html.count('class="view-switch"') == 1


@db
def test_a_post_whose_figures_are_only_pictures_has_no_script() -> None:
    post = make_post()
    NetworkPostFile.objects.create(post=post, name="trips.csv", data=TRIPS_CSV, size=17)
    with_figure(post, place=0)
    html = Client().get("/network/dc-barriers").content.decode()
    assert "<script" not in html and "photo live" not in html


@db
def test_the_admin_checks_a_figure_s_view() -> None:
    from django.core.exceptions import ValidationError

    post = make_post()
    figure = NetworkPostFigure(post=post, alt_text="A", data_file="w.geojson", view={"kind": "pie"})
    with pytest.raises(ValidationError):
        figure.full_clean()
    figure.view = AREAS
    figure.full_clean()
    assert figure.view["colors"][0] == "#1a9850"
