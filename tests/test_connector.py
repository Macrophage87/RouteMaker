"""The site's own MCP connector (core.connector; the owner, 2026-10-19: "Build it, v0.10.0"): an
assistant app registers, the rider allows it on the site's page, the app trades the code for
tokens, and /mcp plans routes and adds them to that rider's My routes, and does nothing else."""

from __future__ import annotations

import base64
import hashlib
import json
import secrets
import urllib.parse

import pytest
from django.test import Client
from django.utils import timezone
from test_accounts import addr, make_user, send, signed_in
from test_mcp_server import encode_polyline, straight_answer
from test_route_api import VERTICES, router, segments, standard_router

from core import connector
from core.models import (
    AuditLogEntry,
    ConnectorClient,
    ConnectorDraft,
    ConnectorGrant,
    MyGo,
    RoutePost,
    SavedRoute,
    SharedRoute,
)

db = pytest.mark.django_db

REDIRECT = "https://claude.ai/api/mcp/auth_callback"
# The route API's planner stand-in, used by name below.
FIXTURES = (router, segments)


def register(redirect=REDIRECT, **extra):
    return Client().post(
        "/oauth/register",
        data=json.dumps({"client_name": "Claude", "redirect_uris": [redirect], **extra}),
        content_type="application/json",
        **addr(),
    )


def pkce() -> tuple[str, str]:
    verifier = secrets.token_urlsafe(48)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest())
    return verifier, challenge.rstrip(b"=").decode()


def authorize_params(client_id, challenge, **changes) -> dict:
    return {
        "response_type": "code",
        "client_id": client_id,
        "redirect_uri": REDIRECT,
        "code_challenge": challenge,
        "code_challenge_method": "S256",
        "state": "st4te",
        "scope": "routes",
        **changes,
    }


def allow(user=None, answer="allow"):
    """Register, sign in, open the consent page and answer it: (rider's client, user, the
    redirect's query, the client id, the verifier)."""
    client_id = register().json()["client_id"]
    verifier, challenge = pkce()
    browser, user, csrf = signed_in(user)
    params = authorize_params(client_id, challenge)
    page = browser.get("/oauth/authorize", params, **addr())
    assert page.status_code == 200, page.content
    # What the page's form sends besides the rider's answer.
    sent = {"reads_routes": "1"} if 'name="reads_routes" value="1"' in page.content.decode() else {}
    if 'name="organizes_routes" value="1"' in page.content.decode():
        sent["organizes_routes"] = "1"
    answered = browser.post(
        "/oauth/authorize",
        {**params, **sent, "answer": answer, "csrfmiddlewaretoken": csrf},
        HTTP_X_CSRFTOKEN=csrf,
        **addr(),
    )
    assert answered.status_code == 302, answered.content
    location = urllib.parse.urlsplit(answered["Location"])
    assert f"{location.scheme}://{location.netloc}{location.path}" == REDIRECT
    return browser, user, dict(urllib.parse.parse_qsl(location.query)), client_id, verifier


def a_grant(user) -> ConnectorGrant:
    """A grant made directly, for the draft store's own tests."""
    app = ConnectorClient.objects.create(
        client_id=f"rmc_{secrets.token_hex(4)}", name="x", redirect_uris=[REDIRECT]
    )
    return ConnectorGrant.objects.create(
        user=user, client=app, redirect_uri=REDIRECT, code_challenge="x"
    )


def trade(**form):
    return Client().post("/oauth/token", form, **addr())


def tokens_for(user=None):
    _browser, user, query, client_id, verifier = allow(user)
    r = trade(
        grant_type="authorization_code",
        code=query["code"],
        redirect_uri=REDIRECT,
        client_id=client_id,
        code_verifier=verifier,
    )
    assert r.status_code == 200, r.content
    return user, r.json(), client_id


def mcp(token, method, params=None, msg_id=1):
    message = {"jsonrpc": "2.0", "method": method, "params": params or {}}
    if msg_id is not None:
        message["id"] = msg_id
    extra = {"HTTP_AUTHORIZATION": f"Bearer {token}"} if token else {}
    return Client().post(
        "/mcp", data=json.dumps(message), content_type="application/json", **extra, **addr()
    )


def call(token, name, arguments):
    r = mcp(token, "tools/call", {"name": name, "arguments": arguments})
    assert r.status_code == 200, r.content
    return r.json()["result"]


@pytest.fixture
def planner(monkeypatch):
    """The planner stands in for Valhalla: a straight line through the points."""
    sent = []

    def route(self, body):
        sent.append(body)
        return straight_answer(body)

    monkeypatch.setattr(connector.InProcessApi, "route", route)
    return sent


@db
class TestSignIn:
    def test_discovery_names_the_endpoints(self) -> None:
        resource = Client().get("/.well-known/oauth-protected-resource", **addr()).json()
        assert resource["resource"].endswith("/mcp")
        server = Client().get("/.well-known/oauth-authorization-server", **addr()).json()
        assert server["authorization_endpoint"].endswith("/oauth/authorize")
        assert server["code_challenge_methods_supported"] == ["S256"]
        assert server["registration_endpoint"].endswith("/oauth/register")

    def test_registration_takes_https_or_localhost_only(self) -> None:
        assert register().status_code == 201
        assert register("http://localhost:33418/callback").status_code == 201
        assert register("http://evil.example/cb").status_code == 400
        assert register("javascript:alert(1)").status_code == 400
        assert register("https://user:pw@claude.ai/cb").status_code == 400

    def test_signed_out_goes_to_the_site_s_sign_in_and_back(self) -> None:
        client_id = register().json()["client_id"]
        _verifier, challenge = pkce()
        r = Client().get("/oauth/authorize", authorize_params(client_id, challenge), **addr())
        assert r.status_code == 302
        target = urllib.parse.urlsplit(r["Location"])
        assert target.path == "/auth/login"
        back = urllib.parse.parse_qs(target.query)["next"][0]
        assert back.startswith("/oauth/authorize?") and client_id in back

    def test_the_page_says_what_it_allows_and_cannot_be_framed(self) -> None:
        client_id = register().json()["client_id"]
        _verifier, challenge = pkce()
        browser, _user, _csrf = signed_in()
        page = browser.get("/oauth/authorize", authorize_params(client_id, challenge), **addr())
        text = page.content.decode()
        assert "Allow Claude to plan routes?" in text and "add routes to your My routes" in text
        # The owner, 2026-11-02 (my_routes): it may read My routes, never change them.
        assert "read your saved routes, when you ask it to plan from one" in text
        assert "tag, archive or restore your saved routes, when you ask it to" in text
        assert "can't rename or re-save your saved routes, delete one in any other way" in text
        assert "claude.ai" in text
        assert "frame-ancestors 'none'" in page["Content-Security-Policy"]
        assert "form-action 'self' https://claude.ai" in page["Content-Security-Policy"]

    def test_an_unregistered_return_address_is_never_sent_anything(self) -> None:
        client_id = register().json()["client_id"]
        _verifier, challenge = pkce()
        browser, _user, _csrf = signed_in()
        params = authorize_params(client_id, challenge, redirect_uri="https://evil.example/cb")
        r = browser.get("/oauth/authorize", params, **addr())
        assert r.status_code == 400 and "Location" not in r

    def test_pkce_is_required(self) -> None:
        client_id = register().json()["client_id"]
        browser, _user, _csrf = signed_in()
        params = authorize_params(client_id, "x" * 43, code_challenge_method="plain")
        r = browser.get("/oauth/authorize", params, **addr())
        assert r.status_code == 400 and "Location" not in r and b"PKCE" in r.content

    def test_the_consent_needs_the_csrf_token(self) -> None:
        client_id = register().json()["client_id"]
        _verifier, challenge = pkce()
        browser, user, _csrf = signed_in()
        params = authorize_params(client_id, challenge)
        r = browser.post("/oauth/authorize", {**params, "answer": "allow"}, **addr())
        assert r.status_code == 403
        assert not ConnectorGrant.objects.filter(user=user).exists()

    def test_don_t_allow_sends_access_denied(self) -> None:
        _browser, user, query, _client_id, _verifier = allow(answer="deny")
        assert query == {"error": "access_denied", "state": "st4te"}
        assert not ConnectorGrant.objects.filter(user=user).exists()

    def test_the_code_works_once_with_its_verifier_and_only_digests_are_kept(self) -> None:
        _browser, user, query, client_id, verifier = allow()
        assert query["state"] == "st4te" and query["iss"]
        form = {
            "grant_type": "authorization_code",
            "code": query["code"],
            "redirect_uri": REDIRECT,
            "client_id": client_id,
        }
        r = trade(**form, code_verifier=verifier)
        assert r.status_code == 200 and r["Cache-Control"] == "no-store"
        tokens = r.json()
        assert tokens["token_type"] == "Bearer" and tokens["expires_in"] == 3600
        row = ConnectorGrant.objects.get(user=user)
        stored = json.dumps([row.access_digest, row.refresh_digest, row.spent_code_digest])
        assert tokens["access_token"] not in stored and query["code"] not in stored
        again = trade(**form, code_verifier=verifier)
        assert again.status_code == 400 and again.json()["error"] == "invalid_grant"

    def test_a_refresh_token_is_replaced_each_time(self) -> None:
        _user, tokens, client_id = tokens_for()
        first = trade(
            grant_type="refresh_token", refresh_token=tokens["refresh_token"], client_id=client_id
        )
        assert first.status_code == 200
        assert mcp(tokens["access_token"], "ping").status_code == 401
        assert mcp(first.json()["access_token"], "ping").status_code == 200
        second = trade(
            grant_type="refresh_token",
            refresh_token=first.json()["refresh_token"],
            client_id=client_id,
        )
        assert second.status_code == 200

    def test_another_app_cannot_use_the_code(self) -> None:
        _browser, _user, query, _client_id, verifier = allow()
        other = register(client_name="Other app").json()["client_id"]
        r = trade(
            grant_type="authorization_code",
            code=query["code"],
            redirect_uri=REDIRECT,
            client_id=other,
            code_verifier=verifier,
        )
        assert r.status_code == 400


@db
class TestConnector:
    def test_without_a_token_it_says_where_to_sign_in(self) -> None:
        r = mcp(None, "tools/list")
        assert r.status_code == 401
        assert 'resource_metadata="' in r["WWW-Authenticate"]
        assert mcp("rma_made_up", "tools/list").status_code == 401

    def test_it_introduces_itself_and_offers_no_files(self) -> None:
        _user, tokens, _client_id = tokens_for()
        token = tokens["access_token"]
        hello = mcp(token, "initialize", {"protocolVersion": "2025-06-18"}).json()
        info = hello["result"]["serverInfo"]
        assert info["name"] == "routemaker" and info["title"] == "RouteMaker"
        # The app's logo, from this site's own address (the connector list's icon).
        assert [(i["src"].split("/", 3)[3], i["mimeType"]) for i in info["icons"]] == [
            ("favicon.svg", "image/svg+xml"),
            ("icons/icon-192.png", "image/png"),
            ("icons/icon-512.png", "image/png"),
        ]
        assert all(i["src"].startswith("http://testserver/") for i in info["icons"])
        assert mcp(token, "notifications/initialized", msg_id=None).status_code == 202
        tools = mcp(token, "tools/list").json()["result"]["tools"]
        save = next(t for t in tools if t["name"] == "save_route")
        assert "gpx_file" not in save["inputSchema"]["properties"]

    def test_a_planned_draft_is_saved_to_the_rider_s_own_routes(self, planner) -> None:
        user, tokens, _client_id = tokens_for()
        token = tokens["access_token"]
        planned = call(token, "plan_route", {"points": [[-77.03, 38.9], [-77.02, 38.91]]})
        assert not planned["isError"], planned
        draft = planned["structuredContent"]
        assert draft["saved"] is False and not SavedRoute.objects.filter(user=user).exists()
        # The link opens this exact route, kept as the rider's own shared link.
        route_id = draft["link"].rsplit("route=", 1)[1]
        assert draft["link"].startswith(f"http://testserver/s/{route_id}#p=")
        assert SharedRoute.objects.get(pk=route_id).owner_id == user.pk
        # Drafts live in the database: the next request (any process) finds it.
        revised = call(token, "revise_route", {"draft_id": draft["draft_id"], "stress": 90})
        assert planner[-1]["stress"] == 90 and not revised["isError"]
        new_id = revised["structuredContent"]["draft_id"]
        # The route view (mcp/route_view.html) comes with each draft, its base map keyed to the
        # rider's grant and the draft: another draft's key, or none, draws nothing.
        view = revised["_meta"]["routemaker/route-view"]
        key = view["map_key"]
        box = {"centre": [-77.03, 38.9], "scale": 256 * 2**12, "width": 300, "height": 200}
        drawn = call(token, "route_view_map", {"draft_id": new_id, "key": key, **box})
        assert not drawn["isError"], drawn
        other = call(token, "route_view_map", {"draft_id": draft["draft_id"], "key": key, **box})
        assert other["isError"]
        page = mcp(token, "resources/read", {"uri": "ui://routemaker/route-view.html"}).json()
        assert page["result"]["contents"][0]["mimeType"] == "text/html;profile=mcp-app"
        saved = call(token, "save_route", {"draft_id": new_id, "name": "Rock Creek"})
        assert not saved["isError"], saved
        row = SavedRoute.objects.get(user=user)
        assert row.name == "Rock Creek"

    def test_my_routes_reads_only_the_rider_s_own_and_changes_nothing(self, planner) -> None:
        """The owner, 2026-11-02: the connector may open a saved route ("my commute") by name."""
        user, tokens, _ = tokens_for()
        other, other_tokens, _ = tokens_for()
        token = tokens["access_token"]
        assert ConnectorGrant.objects.get(user=user).reads_routes is True
        planned = call(token, "plan_route", {"points": [[-77.03, 38.9], [-77.02, 38.91]]})
        draft_id = planned["structuredContent"]["draft_id"]
        call(token, "save_route", {"draft_id": draft_id, "name": "Morning commute"})
        theirs = call(other_tokens["access_token"], "my_routes", {})
        assert not theirs["isError"] and theirs["structuredContent"]["routes"] == []
        listed = call(token, "my_routes", {})["structuredContent"]["routes"]
        assert [r["name"] for r in listed] == ["Morning commute"]
        sent = len(planner)
        opened = call(token, "my_routes", {"name": "commute"})
        assert not opened["isError"], opened
        assert opened["structuredContent"]["opened_from"]["route_id"] == listed[0]["route_id"]
        assert len(planner) == sent  # the exact line as kept: not planned again
        stolen = call(
            other_tokens["access_token"], "my_routes", {"route_id": listed[0]["route_id"]}
        )
        assert stolen["isError"] and "no saved route" in stolen["content"][0]["text"]
        assert SavedRoute.objects.filter(user=user).count() == 1
        assert not SavedRoute.objects.filter(user=other).exists()

    def test_routes_are_tagged_archived_and_replaced_on_the_rider_s_word(self, planner) -> None:
        """The owner, 2026-11-07: "add tags to the routes (especially from the MCP server) ...
        let things be archived via the MCP, such as if a new route was suggested"."""
        user, tokens, _ = tokens_for()
        other, other_tokens, _ = tokens_for()
        token = tokens["access_token"]
        assert ConnectorGrant.objects.get(user=user).organizes_routes is True
        planned = call(token, "plan_route", {"points": [[-77.03, 38.9], [-77.02, 38.91]]})
        draft_id = planned["structuredContent"]["draft_id"]
        first = call(
            token, "save_route", {"draft_id": draft_id, "name": "Commute", "tags": ["Commute"]}
        )
        old_id = first["structuredContent"]["saved"]["id"]
        assert first["structuredContent"]["saved"]["tags"] == ["Commute"]
        added = call(
            token, "organize_route", {"route_id": old_id, "add_tags": ["Trail", "commute"]}
        )
        assert added["structuredContent"]["route"]["tags"] == ["Commute", "Trail"]
        listed = call(token, "my_routes", {"tag": "trail"})["structuredContent"]
        assert [r["route_id"] for r in listed["routes"]] == [old_id]
        assert listed["tags_in_use"] == ["Commute", "Trail"]
        # A better route saved in its place archives the old one.
        newer = call(
            token, "save_route", {"draft_id": draft_id, "name": "Commute 2", "replaces": old_id}
        )
        assert not newer["isError"], newer
        row = SavedRoute.objects.get(pk=old_id)
        assert row.archived_at is not None
        assert row.replaced_by_id == newer["structuredContent"]["saved"]["id"]
        listed = call(token, "my_routes", {})["structuredContent"]
        assert [r["name"] for r in listed["routes"]] == ["Commute 2"]
        assert listed["archived_count"] == 1
        archived = call(token, "my_routes", {"archived": True})["structuredContent"]["routes"]
        assert [r["route_id"] for r in archived] == [old_id] and archived[0]["archived"]
        restored = call(token, "organize_route", {"route_id": old_id, "archived": False})
        assert not restored["isError"] and "archived" not in restored["structuredContent"]["route"]
        # Never another rider's.
        theirs = call(
            other_tokens["access_token"], "organize_route", {"route_id": old_id, "archived": True}
        )
        assert theirs["isError"] and SavedRoute.objects.get(pk=old_id).archived_at is None
        assert not SavedRoute.objects.filter(user=other).exists()
        assert SavedRoute.objects.filter(user=user).count() == 2

    def test_a_full_account_asks_the_assistant_to_offer_archiving_never_deletes(
        self, planner
    ) -> None:
        user, tokens, _ = tokens_for()
        token = tokens["access_token"]
        SavedRoute.objects.bulk_create(
            SavedRoute(user=user, name=f"r{i}", line=[[0, 0], [1, 1]], distance_m=1.0, inputs={})
            for i in range(SavedRoute.MAX_PER_ACCOUNT)
        )
        planned = call(token, "plan_route", {"points": [[-77.03, 38.9], [-77.02, 38.91]]})
        draft_id = planned["structuredContent"]["draft_id"]
        out = call(token, "save_route", {"draft_id": draft_id, "name": "One more"})
        text = out["content"][0]["text"]
        assert out["isError"] and "organize_route" in text and "never opened" in text
        assert SavedRoute.objects.filter(user=user).count() == SavedRoute.MAX_PER_ACCOUNT

    def test_a_grant_given_before_organizing_cannot_tag_or_archive(self, planner) -> None:
        """Its consent page said "It can't change or delete your saved routes": it stays so until
        the rider connects again. Saving with tags is still adding."""
        user, tokens, _ = tokens_for()
        ConnectorGrant.objects.filter(user=user).update(organizes_routes=False)
        token = tokens["access_token"]
        planned = call(token, "plan_route", {"points": [[-77.03, 38.9], [-77.02, 38.91]]})
        draft_id = planned["structuredContent"]["draft_id"]
        saved = call(token, "save_route", {"draft_id": draft_id, "name": "A", "tags": ["x"]})
        rid = saved["structuredContent"]["saved"]["id"]
        out = call(token, "organize_route", {"route_id": rid, "archived": True})
        assert out["isError"] and "connects again" in out["content"][0]["text"]
        out = call(token, "save_route", {"draft_id": draft_id, "name": "B", "replaces": rid})
        assert out["isError"] and SavedRoute.objects.filter(user=user).count() == 1
        assert SavedRoute.objects.get(pk=rid).archived_at is None
        # Nor does its save at a full account delete the archived route that makes room.
        SavedRoute.objects.filter(pk=rid).update(archived_at=timezone.now())
        SavedRoute.objects.bulk_create(
            SavedRoute(user=user, name=f"r{i}", line=[[0, 0], [1, 1]], distance_m=1.0, inputs={})
            for i in range(SavedRoute.MAX_PER_ACCOUNT - 1)
        )
        out = call(token, "save_route", {"draft_id": draft_id, "name": "C"})
        assert out["isError"] and SavedRoute.objects.filter(pk=rid).exists()

    def test_ride_conditions_asks_the_site_s_own_weather_check(self, planner, monkeypatch) -> None:
        from core import weather

        asked = []

        def check(self, points):
            asked.append(points)
            return {"alerts": [], "rain": None, "unchecked": []}

        monkeypatch.setattr(weather.Weather, "check", check)
        _user, tokens, _ = tokens_for()
        token = tokens["access_token"]
        planned = call(token, "plan_route", {"points": [[-77.03, 38.9], [-77.02, 38.91]]})
        out = call(token, "ride_conditions", {"draft_id": planned["structuredContent"]["draft_id"]})
        assert not out["isError"], out
        assert out["structuredContent"]["weather"]["checked"] is True
        assert asked and all(len(p) == 3 for p in asked[0])

    def test_a_consent_page_from_before_my_routes_grants_no_read(self) -> None:
        """A page served before v0.18.0 said "It can't read your saved routes" and sends no
        reads_routes: answered after the deploy, its grant still cannot read them."""
        client_id = register().json()["client_id"]
        _verifier, challenge = pkce()
        browser, user, csrf = signed_in()
        params = authorize_params(client_id, challenge)
        answered = browser.post(
            "/oauth/authorize",
            {**params, "answer": "allow", "csrfmiddlewaretoken": csrf},
            HTTP_X_CSRFTOKEN=csrf,
            **addr(),
        )
        assert answered.status_code == 302
        assert ConnectorGrant.objects.get(user=user).reads_routes is False
        assert ConnectorGrant.objects.get(user=user).organizes_routes is False

    def test_a_grant_given_before_my_routes_cannot_read_them(self, planner) -> None:
        """Its consent page said "It can't read your saved routes": it stays so until the rider
        connects again."""
        user, tokens, _ = tokens_for()
        ConnectorGrant.objects.filter(user=user).update(reads_routes=False)
        out = call(tokens["access_token"], "my_routes", {})
        assert out["isError"] and "connects again" in out["content"][0]["text"]

    def test_a_rider_cannot_reach_another_rider_s_draft(self, planner) -> None:
        _a, a_tokens, _ = tokens_for()
        _b, b_tokens, _ = tokens_for()
        planned = call(
            a_tokens["access_token"], "plan_route", {"points": [[-77.03, 38.9], [-77.02, 38.91]]}
        )
        draft_id = planned["structuredContent"]["draft_id"]
        stolen = call(b_tokens["access_token"], "save_route", {"draft_id": draft_id, "name": "x"})
        assert stolen["isError"] and "no draft" in stolen["content"][0]["text"]
        assert not SavedRoute.objects.exists()

    def test_a_ban_ends_every_grant_and_drops_the_drafts(self, planner) -> None:
        user, tokens, _client_id = tokens_for()
        call(tokens["access_token"], "plan_route", {"points": [[-77.03, 38.9], [-77.02, 38.91]]})
        assert ConnectorDraft.objects.filter(user=user).exists()
        user.is_banned = True
        user.save()
        assert not ConnectorGrant.objects.filter(user=user).exists()
        assert mcp(tokens["access_token"], "ping").status_code == 401
        assert not ConnectorDraft.objects.filter(user=user).exists()

    @pytest.mark.usefixtures("weekday_clock")
    def test_a_plan_goes_through_the_site_s_own_route_view(self, segments, router) -> None:
        router(standard_router())
        _user, tokens, _client_id = tokens_for()
        points = [list(VERTICES[0]), list(VERTICES[-1])]
        planned = call(tokens["access_token"], "plan_route", {"points": points})
        assert not planned["isError"], planned
        assert planned["structuredContent"]["summary"]["distance_mi"] > 0

    def test_the_site_s_own_views_answer_in_process(self) -> None:
        user = make_user()
        browser_request = Client().get("/healthz").wsgi_request
        api = connector.InProcessApi(browser_request, user)
        status, payload, _ = api._request("GET", "/api/shared-routes/doesNotExist1")
        assert status == 404 and isinstance(payload, dict)

    def test_each_rider_is_counted_at_their_own_address(self) -> None:
        a, b = make_user(), make_user()
        assert connector.rider_address(a) != connector.rider_address(b)
        from core.ratelimit import client_address

        request = Client().get("/healthz").wsgi_request
        request.META["HTTP_X_FORWARDED_FOR"] = connector.rider_address(a)
        assert client_address(request) != "unknown"

    def test_drafts_are_kept_a_while_and_capped(self) -> None:
        user = make_user()
        store = connector.DatabaseDrafts(user, a_grant(user))
        module = connector.mcp_module()
        plan = module.Plan([(-77.03, 38.9), (-77.02, 38.91)], [], "default", {"a": 1}, None, {})
        ids = [store.put(module.Draft(plan, {}, None, "x")) for _ in range(3)]
        assert store.get(ids[0]).plan.points == [(-77.03, 38.9), (-77.02, 38.91)]
        assert ConnectorDraft.objects.filter(user=user).count() == 3
        assert store.get("dnothere") is None

    def test_a_draft_keeps_its_spur_choice_and_intervals(self) -> None:
        # revise_route reads both back: losing them dropped the interval check and trimmed a
        # spur the rider had asked to keep.
        user = make_user()
        store = connector.DatabaseDrafts(user, a_grant(user))
        module = connector.mcp_module()
        plan = module.Plan([(-77.03, 38.9), (-77.02, 38.91)], [], "default", {"a": 1}, None, {})
        intervals = {"on_minutes": 5, "sets": 4}
        draft_id = store.put(
            module.Draft(plan, {}, None, "x", trim_spurs=False, intervals=intervals)
        )
        kept = store.get(draft_id)
        assert kept.trim_spurs is False
        assert kept.intervals == intervals
        # A draft kept before v0.12.3 has neither key: the module's defaults.
        row = ConnectorDraft.objects.get(draft_id=draft_id)
        row.data = {k: v for k, v in row.data.items() if k not in ("trim_spurs", "intervals")}
        row.save()
        older = store.get(draft_id)
        assert older.trim_spurs is True and older.intervals is None

    def test_a_draft_keeps_its_stops_details(self) -> None:
        # save_route, revise_route and the draft's link all read them back, by point index.
        user = make_user()
        store = connector.DatabaseDrafts(user, a_grant(user))
        module = connector.mcp_module()
        points = [(-77.03, 38.9), (-77.025, 38.905), (-77.02, 38.91)]
        details = {1: "Milk\nEggs"}
        plan = module.Plan(points, [], "default", {}, None, {}, details=details)
        kept = store.get(store.put(module.Draft(plan, {"stop_details": details}, None, "x")))
        assert kept.plan.details == details and kept.options["stop_details"] == details
        assert "sd=1%3AMilk%0AEggs" in kept.fragment({"stress": 70, "hills": 0})

    def test_a_ride_draft_keeps_its_ride_key(self) -> None:
        # revise_route reads it back, so a revised ride link is the same ride.
        user = make_user()
        store = connector.DatabaseDrafts(user, a_grant(user))
        module = connector.mcp_module()
        plan = module.Plan([(-77.03, 38.9), (-77.02, 38.91)], [], "group-ride", {}, None, {})
        key = module.new_ride_key()
        draft_id = store.put(module.Draft(plan, {}, None, "x", ride_key=key))
        assert store.get(draft_id).ride_key == key
        row = ConnectorDraft.objects.get(draft_id=draft_id)
        row.data = {k: v for k, v in row.data.items() if k != "ride_key"}
        row.save()
        assert store.get(draft_id).ride_key is None


@db
class TestRoutePostDrafts:
    """The owner, 2026-10-25: "Enable a mechanism for me to have the blog posts sent directly
    from claude." An instance admin's grant may write Featured routes posts, as drafts only."""

    POINTS = [[-77.03, 38.9], [-77.02, 38.91]]
    POST = {
        "title": "Rock Creek to the river",
        "abstract": "A calm ride.",
        "audience": "Everyone.",
        "sections": [{"heading": "The trail", "body": "Shady.", "from_mile": 0, "to_mile": 0.5}],
    }

    def admin_token(self):
        from test_accounts import make_user

        user, tokens, _ = tokens_for(make_user(is_instance_admin=True))
        return user, tokens["access_token"]

    def test_only_an_instance_admin_is_offered_the_tool(self, planner) -> None:
        _user, tokens, _ = tokens_for()
        token = tokens["access_token"]
        names = [t["name"] for t in mcp(token, "tools/list").json()["result"]["tools"]]
        assert "draft_route_post" not in names
        r = mcp(token, "tools/call", {"name": "draft_route_post", "arguments": self.POST})
        assert r.json()["error"]["code"] == -32602
        assert not RoutePost.objects.exists()
        _admin, admin_token = self.admin_token()
        names = [t["name"] for t in mcp(admin_token, "tools/list").json()["result"]["tools"]]
        assert "draft_route_post" in names

    def test_the_consent_page_says_so_to_an_admin_only(self) -> None:
        from test_accounts import make_user

        for admin in (False, True):
            client_id = register().json()["client_id"]
            _verifier, challenge = pkce()
            browser, _user, _csrf = signed_in(make_user(is_instance_admin=admin))
            page = browser.get("/oauth/authorize", authorize_params(client_id, challenge), **addr())
            assert (b"Featured routes posts as drafts" in page.content) is admin

    def test_a_planned_draft_becomes_a_draft_post(self, planner) -> None:
        user, token = self.admin_token()
        planned = call(token, "plan_route", {"points": self.POINTS})
        out = call(
            token,
            "draft_route_post",
            {**self.POST, "draft_id": planned["structuredContent"]["draft_id"]},
        )
        assert not out["isError"], out
        answer = out["structuredContent"]
        assert answer["slug"] == "rock-creek-to-the-river" and answer["status"] == "draft"
        assert answer["page"] == "http://testserver/routes/rock-creek-to-the-river"
        post = RoutePost.objects.get()
        assert post.status == RoutePost.Status.DRAFT and post.author_id == user.pk
        assert post.saved_route_id is None and post.stats["distance_m"] > 0
        assert post.route.keep == "forever" and post.route.owner_id is None
        assert [(s.heading, float(s.end_mi)) for s in post.sections.all()] == [("The trail", 0.5)]
        assert AuditLogEntry.objects.filter(action="route_post.draft").count() == 1
        # A draft: nobody but an admin sees the page.
        assert Client().get("/routes/rock-creek-to-the-river", **addr()).status_code == 404
        # Nothing went to the admin's My routes.
        assert not SavedRoute.objects.filter(user=user).exists()

    def test_each_described_photo_comes_with_a_link_to_send_its_file_to(self, planner) -> None:
        """The owner, 2026-11-07: "Add photos from an LLM"."""
        _user, token = self.admin_token()
        planned = call(token, "plan_route", {"points": self.POINTS})
        photos = [{"alt_text": "The trail in fall", "section": 1}]
        out = call(
            token,
            "draft_route_post",
            {**self.POST, "photos": photos, "draft_id": planned["structuredContent"]["draft_id"]},
        )
        assert not out["isError"], out
        answer = out["structuredContent"]
        assert answer["photos_waiting"] == 1
        [link] = answer["photo_uploads"]
        assert link["alt_text"] == "The trail in fall" and link["section"] == 1
        prefix = "http://testserver/routes/rock-creek-to-the-river/photos/send/"
        assert link["upload_url"].startswith(prefix)
        assert any("upload_url" in note for note in answer["notes"])

    def test_sending_the_slug_again_rewrites_the_draft_until_it_is_published(self, planner) -> None:
        _user, token = self.admin_token()
        draft_id = call(token, "plan_route", {"points": self.POINTS})["structuredContent"][
            "draft_id"
        ]
        call(token, "draft_route_post", {**self.POST, "draft_id": draft_id})
        # Without replace, a draft at the slug (one written in the admin, say) is left alone.
        taken = call(token, "draft_route_post", {**self.POST, "draft_id": draft_id})
        assert taken["isError"] and "send replace" in taken["content"][0]["text"]
        again = call(
            token,
            "draft_route_post",
            {
                **self.POST,
                "abstract": "Calmer.",
                "sections": [],
                "draft_id": draft_id,
                "replace": True,
            },
        )
        assert not again["isError"], again
        post = RoutePost.objects.get()
        assert post.abstract == "Calmer." and not post.sections.exists()
        # The copy it was rewritten from had no public link, so it went.
        assert SharedRoute.objects.filter(keep="forever").count() == 1
        for status in ("published", "unlisted", "withdrawn"):
            RoutePost.objects.filter(pk=post.pk).update(status=status)
            refused = call(
                token, "draft_route_post", {**self.POST, "draft_id": draft_id, "replace": True}
            )
            assert refused["isError"] and "no longer a draft" in refused["content"][0]["text"]
        assert RoutePost.objects.get().abstract == "Calmer."

    def test_a_line_to_follow_is_planned_as_an_opened_file(self, planner) -> None:
        _user, token = self.admin_token()
        line = [[-77.03, 38.9], [-77.025, 38.905], [-77.02, 38.91]]
        out = call(
            token,
            "draft_route_post",
            {
                **self.POST,
                "follow": {"polyline": encode_polyline(line), "preset": "trailmaxxing"},
            },
        )
        assert not out["isError"], out
        sent = planner[-1]
        assert sent["follow"] == encode_polyline(line) and sent["preset"] == "trailmaxxing"
        assert sent["points"] == [line[0], line[-1]]
        post = RoutePost.objects.get()
        assert post.route.source == "gpx" and post.stats["preset"] == "trailmaxxing"
        # Open in RouteMaker opens it (the owner, 2026-10-25: "It just opens RouteMaker"): the app
        # takes a shared line with a plan link (frontend/src/lib/sharedRoutes.ts isRoute) and
        # opens a followed line from its file (App.tsx openSaved).
        shared = Client().get(f"/api/shared-routes/{post.route_id}", **addr()).json()
        ends = "p=-77.03000,38.90000;-77.02000,38.91000"
        assert shared["inputs"]["hash"] == f"{ends}&preset=trailmaxxing"
        assert shared["gpx"].count("<trkpt") == len(line)
        assert "<name>Rock Creek to the river</name>" in shared["gpx"]

    def test_the_route_is_one_or_the_other(self, planner) -> None:
        _user, token = self.admin_token()
        out = call(token, "draft_route_post", self.POST)
        assert out["isError"] and "one of the two" in out["content"][0]["text"]

    def test_a_route_from_home_is_refused(self, planner) -> None:
        user, token = self.admin_token()
        MyGo.objects.create(user=user, home_lon=self.POINTS[0][0], home_lat=self.POINTS[0][1])
        draft_id = call(token, "plan_route", {"points": self.POINTS})["structuredContent"][
            "draft_id"
        ]
        out = call(token, "draft_route_post", {**self.POST, "draft_id": draft_id})
        assert out["isError"] and connector.POST_ROUTE_REFUSED in out["content"][0]["text"]
        assert not RoutePost.objects.exists()

    def test_a_route_refused_for_home_does_not_say_home_and_stops_after_three(
        self, planner
    ) -> None:
        user, token = self.admin_token()
        MyGo.objects.create(user=user, home_lon=self.POINTS[0][0], home_lat=self.POINTS[0][1])
        draft_id = call(token, "plan_route", {"points": self.POINTS})["structuredContent"][
            "draft_id"
        ]
        for _ in range(3):
            out = call(token, "draft_route_post", {**self.POST, "draft_id": draft_id})
            assert out["isError"] and "Home" not in out["content"][0]["text"]
        # After three, even a route far from Home is not written today.
        far = call(token, "plan_route", {"points": [[-77.1, 38.95], [-77.09, 38.96]]})
        out = call(
            token,
            "draft_route_post",
            {**self.POST, "draft_id": far["structuredContent"]["draft_id"]},
        )
        assert out["isError"] and connector.POST_REFUSED_TODAY in out["content"][0]["text"]
        assert not RoutePost.objects.exists()

    def test_a_stretch_past_the_route_s_end_is_refused(self, planner) -> None:
        _user, token = self.admin_token()
        draft_id = call(token, "plan_route", {"points": self.POINTS})["structuredContent"][
            "draft_id"
        ]
        # An end past the route is held to its length; a start past it is refused.
        held = {"heading": "Whole", "from_mile": 0, "to_mile": 1e6}
        out = call(
            token, "draft_route_post", {**self.POST, "sections": [held], "draft_id": draft_id}
        )
        assert not out["isError"], out
        assert 0 < float(RoutePost.objects.get().sections.get().end_mi) < 5
        long = {"heading": "Far", "from_mile": 50, "to_mile": 60}
        out = call(
            token,
            "draft_route_post",
            {**self.POST, "sections": [long], "draft_id": draft_id, "replace": True},
        )
        assert out["isError"] and "mi long" in out["content"][0]["text"]

    def test_an_admin_no_longer_is_offered_nothing(self, planner) -> None:
        from test_accounts import make_user

        user, token = self.admin_token()
        make_user(is_instance_admin=True)  # the site always keeps one
        user.is_instance_admin = False
        user.save()
        names = [t["name"] for t in mcp(token, "tools/list").json()["result"]["tools"]]
        assert "draft_route_post" not in names


def test_the_in_process_api_answers_every_call_the_tools_make() -> None:
    """Each `self.api.<name>` the tools use is the site's own here, not only in the HTTP Api."""
    import re
    from pathlib import Path

    source = (
        Path(connector.__file__).resolve().parents[2] / "mcp" / "routemaker_mcp.py"
    ).read_text()
    used = set(re.findall(r"self\.api\.([a-z_]+)", source)) - {"base"}
    assert used and {"reach", "nearest"} <= used
    assert [name for name in sorted(used) if not hasattr(connector.InProcessApi, name)] == []


@db
class TestReachThroughTheSiteConnector:
    """reach and compare_places through /mcp and the site's own /api/reach and /api/nearest."""

    def test_reach_draws_its_rings_with_the_site_s_reach(self, monkeypatch) -> None:
        from core import reach

        asked = []

        def rings(points, preset_name, dials, **kwargs):
            asked.append((points, preset_name, kwargs))
            group = {"point": None, "rings": [], "metro_stations": ["Union Station"]}
            return {
                "preset": preset_name,
                "minutes": kwargs["minutes"],
                "direction": kwargs["direction"],
                "combine": kwargs["combine"],
                "stress_used": 70,
                "groups": [group],
                "calm": None,
                "calm_offered": True,
                "unplaced": [],
            }

        monkeypatch.setattr(reach, "reach", rings)
        _user, tokens, _ = tokens_for()
        out = call(tokens["access_token"], "reach", {"points": [[-77.006, 38.897]]})
        assert not out["isError"], out
        assert asked and asked[0][1] == "default"
        assert out["structuredContent"]["groups"][0]["metro_stations"] == ["Union Station"]

    def test_compare_places_asks_the_site_s_nearest_search(self, monkeypatch) -> None:
        from core import nearest

        asked = []

        def distances(points, preset_name, dials, started=None):
            asked.append((preset_name, dials.stress, started))
            return {"by": "riding", "places": [{"distance_m": 3000, "time_s": 600}]}

        monkeypatch.setattr(nearest, "distances", distances)
        _user, tokens, _ = tokens_for()
        out = call(
            tokens["access_token"],
            "compare_places",
            {
                "places": [[-77.04, 38.90], [-77.03, 38.90]],
                "destinations": [{"place": [-77.00, 38.89]}],
            },
        )
        assert not out["isError"], out
        # Default rides below Low-stress: its own row and the calm one, a place.
        assert [(p, s) for p, s, _ in asked] == [("default", None), ("default", 80)] * 2
        rows = out["structuredContent"]["places"]
        assert [t["minutes"] for row in rows for t in row["trips"]] == [10.0, 10.0]

    def test_each_riding_time_counts_its_own_budget_inside_the_call_s(self, monkeypatch) -> None:
        """compare_places asks up to twelve rows one after another: the later ones are not left
        with what the first ones spent, and none runs past the /mcp call's budget."""
        from core import nearest, routing

        user = make_user()
        outer = Client().get("/healthz").wsgi_request
        seen = []

        def distances(points, preset_name, dials, started=None):
            seen.append(started)
            return {"by": "riding", "places": [{"distance_m": 3000, "time_s": 600}]}

        monkeypatch.setattr(nearest, "distances", distances)
        body = {"points": [[-77.04, 38.90], [-77.00, 38.89]], "preset": "default"}
        outer.routing_started = routing.clock() - 20
        connector.InProcessApi(outer, user).nearest(body)
        assert seen[-1] >= outer.routing_started + 19
        outer.routing_started = routing.clock() - 50
        connector.InProcessApi(outer, user).nearest(body)
        cap = outer.routing_started + connector.CALL_BUDGET_S - nearest.NEAREST_BUDGET_S
        assert seen[-1] == pytest.approx(cap)

    def test_a_plan_after_a_loop_search_gets_a_little_of_its_time_back(self, monkeypatch) -> None:
        from core import routing

        outer = Client().get("/healthz").wsgi_request
        outer.routing_started = routing.clock() - 24
        api = connector.InProcessApi(outer, make_user())
        seen = []

        def request(method, path, body=None, headers=None, timeout=30, started=None):
            seen.append((path, started))
            return 200, {"shapes": [{"points": [], "via_points": []}]}, {}

        monkeypatch.setattr(api, "_request", request)
        api.route({"points": []})
        api.loop_shapes({})
        api.route({"points": []})
        assert [path for path, _ in seen] == [
            "/api/route",
            "/api/route/loop-shapes",
            "/api/route",
        ]
        assert seen[0][1] == outer.routing_started
        assert seen[2][1] == outer.routing_started + connector.LOOP_HEAD_START_S


@db
def test_a_registration_grants_nothing_by_itself() -> None:
    client_id = register().json()["client_id"]
    assert ConnectorClient.objects.filter(client_id=client_id).exists()
    assert not ConnectorGrant.objects.exists()


@db
class TestReview:
    """The connector review's findings (2026-10-19)."""

    def test_allow_works_when_the_browser_sends_the_site_s_origin(self) -> None:
        client_id = register().json()["client_id"]
        _verifier, challenge = pkce()
        browser, _user, csrf = signed_in()
        params = authorize_params(client_id, challenge)
        page = browser.get("/oauth/authorize", params, **addr())
        # A no-referrer page makes browsers post "Origin: null", which the CSRF check refuses.
        assert page["Referrer-Policy"] == "same-origin"
        answered = browser.post(
            "/oauth/authorize",
            {**params, "answer": "allow", "csrfmiddlewaretoken": csrf},
            HTTP_ORIGIN="http://testserver",
            **addr(),
        )
        assert answered.status_code == 302 and "code=" in answered["Location"]

    @pytest.mark.parametrize(
        "changes",
        [
            {"response_type": "token"},
            {"code_challenge_method": "plain"},
            {"resource": "https://elsewhere.example/mcp"},
        ],
    )
    def test_a_bad_request_is_answered_here_not_redirected(self, changes) -> None:
        client_id = (
            Client()
            .post(
                "/oauth/register",
                data=json.dumps({"client_name": "x", "redirect_uris": ["https://evil.example/l"]}),
                content_type="application/json",
                **addr(),
            )
            .json()["client_id"]
        )
        _verifier, challenge = pkce()
        params = authorize_params(
            client_id, challenge, redirect_uri="https://evil.example/l", **changes
        )
        r = Client().get("/oauth/authorize", params, **addr())
        assert r.status_code == 400 and "Location" not in r

    def test_a_redirect_host_cannot_carry_csp_text(self) -> None:
        assert register("https://a.com;script-src */cb").status_code == 400
        assert register("https://a.com,b.com/cb").status_code == 400

    def test_the_same_app_registers_once(self) -> None:
        assert register().json()["client_id"] == register().json()["client_id"]
        assert ConnectorClient.objects.count() == 1

    def test_a_wrong_verifier_spends_the_code(self) -> None:
        _browser, user, query, client_id, verifier = allow()
        form = {
            "grant_type": "authorization_code",
            "code": query["code"],
            "redirect_uri": REDIRECT,
            "client_id": client_id,
        }
        assert trade(**form, code_verifier="wrong" * 10).status_code == 400
        assert trade(**form, code_verifier=verifier).status_code == 400
        assert not ConnectorGrant.objects.filter(user=user).exists()

    def test_a_replayed_code_ends_the_grant_it_bought(self) -> None:
        _browser, _user, query, client_id, verifier = allow()
        form = {
            "grant_type": "authorization_code",
            "code": query["code"],
            "redirect_uri": REDIRECT,
            "client_id": client_id,
            "code_verifier": verifier,
        }
        tokens = trade(**form).json()
        assert trade(**form).status_code == 400
        assert mcp(tokens["access_token"], "ping").status_code == 401

    def test_a_refresh_token_used_twice_at_once_gets_the_same_new_pair(self) -> None:
        # Two chats refreshing together, or an app retrying an answer the network lost.
        _user, tokens, client_id = tokens_for()
        old = tokens["refresh_token"]
        first = trade(grant_type="refresh_token", refresh_token=old, client_id=client_id).json()
        second = trade(grant_type="refresh_token", refresh_token=old, client_id=client_id)
        assert second.status_code == 200, second.content
        again = second.json()
        assert again["refresh_token"] == first["refresh_token"]
        assert again["access_token"] == first["access_token"]
        assert mcp(first["access_token"], "ping").status_code == 200
        # The new pair goes on as usual.
        third = trade(
            grant_type="refresh_token", refresh_token=first["refresh_token"], client_id=client_id
        )
        assert third.status_code == 200
        # The first token, two trades old, is refused.
        assert (
            trade(grant_type="refresh_token", refresh_token=old, client_id=client_id).status_code
            == 400
        )

    def test_the_new_pair_depends_on_the_sites_secret(self) -> None:
        from django.test import override_settings

        from core import connector

        _user, _tokens, _client_id = tokens_for()
        grant = ConnectorGrant.objects.get()
        pair = connector._rotated(grant, "rmr_old")
        assert connector._rotated(grant, "rmr_old") == pair
        assert connector._rotated(grant, "rmr_other") != pair
        with override_settings(SECRET_KEY="another-secret-" + "x" * 40):
            other = connector._rotated(grant, "rmr_old")
        assert other[0] != pair[0] and other[1] != pair[1]

    def test_a_refresh_token_used_again_past_the_grace_ends_the_grant(self) -> None:
        from datetime import timedelta

        from core import connector

        _user, tokens, client_id = tokens_for()
        old = tokens["refresh_token"]
        new = trade(grant_type="refresh_token", refresh_token=old, client_id=client_id).json()
        grant = ConnectorGrant.objects.get()
        late = connector.REFRESH_REUSE_GRACE + timedelta(seconds=1)
        ConnectorGrant.objects.filter(pk=grant.pk).update(
            access_expires_at=grant.access_expires_at - late
        )
        assert (
            trade(grant_type="refresh_token", refresh_token=old, client_id=client_id).status_code
            == 400
        )
        assert not ConnectorGrant.objects.exists()
        assert mcp(new["access_token"], "ping").status_code == 401

    def test_signing_out_everywhere_ends_grants(self) -> None:
        from core.revocation import bump_session_epoch

        user, tokens, _client_id = tokens_for()
        bump_session_epoch(user, "test")
        assert mcp(tokens["access_token"], "ping").status_code == 401

    def test_an_id_that_is_not_a_string_or_number_is_refused(self) -> None:
        _user, tokens, _client_id = tokens_for()
        r = mcp(tokens["access_token"], "ping", msg_id=[1])
        assert r.status_code == 400 and r.json()["error"]["code"] == -32600

    def test_only_unsigned_requests_count_against_the_address(self, monkeypatch) -> None:
        from core import ratelimit

        _user, tokens, _client_id = tokens_for()
        tight = ratelimit.Limit(scope="connector-ip-test", requests=1, window_s=60)
        monkeypatch.setattr(ratelimit, "CONNECTOR_ADDRESS", tight)
        one = {"HTTP_X_FORWARDED_FOR": "203.0.113.7"}  # claude.ai's riders share addresses

        def ping(token=None):
            auth = {"HTTP_AUTHORIZATION": f"Bearer {token}"} if token else {}
            body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "ping"})
            return (
                Client()
                .post("/mcp", data=body, content_type="application/json", **auth, **one)
                .status_code
            )

        assert ping() == 401
        assert ping() == 429
        assert ping(tokens["access_token"]) == 200

    def test_in_process_plans_count_from_when_the_mcp_request_began(self, monkeypatch) -> None:
        user = make_user()
        outer = Client().get("/healthz").wsgi_request
        outer.routing_started = 12.5
        seen = []

        def view(request):
            seen.append(request.routing_started)
            from django.http import JsonResponse

            return JsonResponse({})

        api = connector.InProcessApi(outer, user)
        from types import SimpleNamespace

        match = SimpleNamespace(func=view, args=(), kwargs={})
        monkeypatch.setattr(connector, "resolve", lambda _path: match)
        api._request("GET", "/api/geocode?q=x")
        assert seen == [12.5]

    def test_the_sweep_clears_what_will_never_be_used(self) -> None:
        from datetime import timedelta

        from django.utils import timezone

        user = make_user()
        old = timezone.now() - timedelta(days=8)
        ConnectorDraft.objects.create(user=user, draft_id="dold", data={})
        ConnectorDraft.objects.filter(draft_id="dold").update(created_at=old)
        app = ConnectorClient.objects.create(
            client_id="rmc_old", name="x", redirect_uris=[REDIRECT]
        )
        ConnectorClient.objects.filter(pk=app.pk).update(created_at=old)
        _user, tokens, _client_id = tokens_for()
        assert connector.sweep_connector() == 2
        assert mcp(tokens["access_token"], "ping").status_code == 200


@db
class TestGpx:
    def test_a_draft_s_gpx_downloads_from_its_link_and_nothing_else_does(self, planner) -> None:
        _user, tokens, _client_id = tokens_for()
        token = tokens["access_token"]
        planned = call(token, "plan_route", {"points": [[-77.03, 38.9], [-77.02, 38.91]]})
        draft_id = planned["structuredContent"]["draft_id"]
        gpx = call(token, "gpx_route", {"draft_id": draft_id, "name": "Rock Creek"})
        assert not gpx["isError"], gpx
        link = gpx["structuredContent"]["gpx_link"]
        assert link.startswith("http://testserver/mcp/gpx/")
        r = Client().get(urllib.parse.urlsplit(link).path, **addr())
        assert r.status_code == 200 and r["Content-Type"] == "application/gpx+xml"
        assert 'filename="rock-creek.gpx"' in r["Content-Disposition"]
        assert b"<trkpt" in r.content and b"Rock Creek" in r.content
        path = urllib.parse.urlsplit(link).path
        assert Client().get(path[:-2] + "xx", **addr()).status_code == 404

    def test_a_banned_rider_s_link_stops_working(self, planner) -> None:
        user, tokens, _client_id = tokens_for()
        token = tokens["access_token"]
        planned = call(token, "plan_route", {"points": [[-77.03, 38.9], [-77.02, 38.91]]})
        draft_id = planned["structuredContent"]["draft_id"]
        link = call(token, "gpx_route", {"draft_id": draft_id})["structuredContent"]["gpx_link"]
        user.is_banned = True
        user.save()
        assert Client().get(urllib.parse.urlsplit(link).path, **addr()).status_code == 404

    def test_the_gpx_link_names_no_account_and_no_route(self, planner) -> None:
        import zlib

        user, tokens, _client_id = tokens_for()
        token = tokens["access_token"]
        planned = call(token, "plan_route", {"points": [[-77.03, 38.9], [-77.02, 38.91]]})
        draft_id = planned["structuredContent"]["draft_id"]
        link = call(token, "gpx_route", {"draft_id": draft_id, "name": "Rock Creek"})[
            "structuredContent"
        ]["gpx_link"]
        secret = urllib.parse.urlsplit(link).path.rsplit("/", 1)[1]
        readable = []
        for part in secret.split(".") + secret.split(":"):
            try:
                raw = base64.urlsafe_b64decode(part + "=" * (-len(part) % 4))
            except ValueError:
                continue
            for text in (raw, zlib.decompress(raw) if raw[:1] == b"x" else b""):
                readable.append(text.decode("latin-1"))
        assert not any("Rock Creek" in text or '"u"' in text for text in readable)
        # The file still has its name.
        r = Client().get(urllib.parse.urlsplit(link).path, **addr())
        assert r.status_code == 200 and 'filename="rock-creek.gpx"' in r["Content-Disposition"]

    def test_a_gpx_link_opens_only_with_its_own_digest(self, planner) -> None:
        user, tokens, _client_id = tokens_for()
        token = tokens["access_token"]
        first = call(token, "plan_route", {"points": [[-77.03, 38.9], [-77.02, 38.91]]})
        second = call(token, "plan_route", {"points": [[-77.04, 38.9], [-77.02, 38.92]]})
        draft_id = first["structuredContent"]["draft_id"]
        other_id = second["structuredContent"]["draft_id"]
        link = call(token, "gpx_route", {"draft_id": draft_id})["structuredContent"]["gpx_link"]
        path = urllib.parse.urlsplit(link).path
        assert Client().get(path, **addr()).status_code == 200
        head, digest = path.rsplit(".", 1)
        flipped = digest[:10] + ("0" if digest[10] != "0" else "1") + digest[11:]
        grant = ConnectorGrant.objects.get(user=user)
        other_app = a_grant(user)
        wrong = [
            f"{head}.{flipped}",
            # Another draft's digest on this draft's id, and this draft's on another's.
            f"{head}.{connector._gpx_mac(user.pk, grant.pk, other_id)}",
            f"/mcp/gpx/{other_id}.{digest}",
            # The digest another app of the same rider would have.
            f"{head}.{connector._gpx_mac(user.pk, other_app.pk, draft_id)}",
        ]
        for bad in wrong:
            r = Client().get(bad, **addr())
            assert r.status_code == 404 and b"no longer kept" in r.content, bad

    def test_the_gpx_link_stops_with_its_draft_after_a_week(self, planner) -> None:
        from datetime import timedelta

        from django.utils import timezone

        _user, tokens, _client_id = tokens_for()
        token = tokens["access_token"]
        planned = call(token, "plan_route", {"points": [[-77.03, 38.9], [-77.02, 38.91]]})
        draft_id = planned["structuredContent"]["draft_id"]
        link = call(token, "gpx_route", {"draft_id": draft_id})["structuredContent"]["gpx_link"]
        path = urllib.parse.urlsplit(link).path
        ConnectorDraft.objects.update(
            created_at=timezone.now() - timedelta(days=7) + timedelta(hours=1)
        )
        assert Client().get(path, **addr()).status_code == 200
        ConnectorDraft.objects.update(
            created_at=timezone.now() - timedelta(days=7) - timedelta(hours=1)
        )
        r = Client().get(path, **addr())
        assert r.status_code == 404 and b"no longer kept" in r.content

    def test_a_draft_s_picture_draws_from_its_link_and_needs_its_own_digest(self, planner) -> None:
        """The owner, 2026-11-10: "Also allow for an image if requested so it can be shared"."""
        user, tokens, _client_id = tokens_for()
        token = tokens["access_token"]
        planned = call(token, "plan_route", {"points": [[-77.03, 38.9], [-77.02, 38.91]]})
        draft_id = planned["structuredContent"]["draft_id"]
        view = planned["_meta"]["routemaker/route-view"]
        picture = call(token, "route_picture", {"draft_id": draft_id})
        assert not picture["isError"], picture
        link = picture["structuredContent"]["picture_link"]
        assert view["picture_link"] == link
        # Under /mcp/gpx/, whose token the access logs already take out.
        assert link.startswith("http://testserver/mcp/gpx/") and link.endswith(".png")
        assert [c["type"] for c in picture["content"]] == ["image", "text"]
        assert base64.b64decode(picture["content"][0]["data"]).startswith(b"\x89PNG")
        path = urllib.parse.urlsplit(link).path
        r = Client().get(path, **addr())
        assert r.status_code == 200 and r["Content-Type"] == "image/png"
        assert r.content.startswith(b"\x89PNG") and "no-store" in r["Cache-Control"]
        # The GPX digest does not open the picture, nor the picture's the GPX file.
        grant = ConnectorGrant.objects.get(user=user)
        gpx_mac = connector._gpx_mac(user.pk, grant.pk, draft_id)
        assert Client().get(f"/mcp/gpx/{draft_id}.{gpx_mac}.png", **addr()).status_code == 404
        picture_mac = path.rsplit("/", 1)[1].removesuffix(".png").split(".")[1]
        assert Client().get(f"/mcp/gpx/{draft_id}.{picture_mac}", **addr()).status_code == 404
        assert Client().post(path, **addr()).status_code == 405

    def test_cue_images_open_from_their_links_each_page_with_its_own_digest(self, planner) -> None:
        """The owner, 2026-11-10: turn cues "sized for a phone from the mcp"."""
        user, tokens, _client_id = tokens_for()
        token = tokens["access_token"]
        planned = call(token, "plan_route", {"points": [[-77.03, 38.9], [-77.02, 38.91]]})
        draft_id = planned["structuredContent"]["draft_id"]
        cards = call(token, "cue_cards", {"draft_id": draft_id})
        assert not cards["isError"], cards
        links = cards["structuredContent"]["links"]
        assert len(links) == cards["structuredContent"]["images"] >= 1
        assert all(c["type"] == "image" for c in cards["content"][:-1])
        path = urllib.parse.urlsplit(links[0]).path
        assert path.startswith("/mcp/gpx/") and path.endswith("-cues-1.png")
        r = Client().get(path, **addr())
        assert r.status_code == 200 and r["Content-Type"] == "image/png"
        assert r.content.startswith(b"\x89PNG") and "no-store" in r["Cache-Control"]
        # A page past the last, and the picture's digest, open nothing.
        assert (
            Client().get(path.replace("-cues-1.png", "-cues-99.png"), **addr()).status_code == 404
        )
        # The dark images (the owner, 2026-11-10: "Let people export in either"): their own links.
        dark = call(token, "cue_cards", {"draft_id": draft_id, "dark": True})
        dark_path = urllib.parse.urlsplit(dark["structuredContent"]["links"][0]).path
        assert dark_path.endswith("-cues-dark-1.png")
        shaded = Client().get(dark_path, **addr())
        assert shaded.status_code == 200 and shaded.content != r.content
        assert "-cues-dark-1.png" in shaded["Content-Disposition"]
        grant = ConnectorGrant.objects.get(user=user)
        picture_mac = connector._picture_mac(user.pk, grant.pk, draft_id)
        wrong = f"/mcp/gpx/{draft_id}.{picture_mac}-cues-1.png"
        assert Client().get(wrong, **addr()).status_code == 404
        ConnectorGrant.objects.filter(user=user).delete()
        assert Client().get(path, **addr()).status_code == 404

    def test_stop_names_given_to_cue_cards_are_kept_and_drawn_by_the_links(self, planner) -> None:
        """The owner, 2026-11-10: "make sure stops are listed"."""
        from core import cue_cards

        _user, tokens, _client_id = tokens_for()
        token = tokens["access_token"]
        points = [[-77.03, 38.9], [-77.025, 38.905], [-77.02, 38.91]]
        planned = call(token, "plan_route", {"points": points})
        draft_id = planned["structuredContent"]["draft_id"]
        cards = call(token, "cue_cards", {"draft_id": draft_id, "stop_names": {"1": "Coffee"}})
        assert not cards["isError"], cards
        named_id = cards["structuredContent"]["draft_id"]
        assert named_id != draft_id
        stored = ConnectorDraft.objects.get(draft_id=named_id).data["plan"]
        assert stored["names"] == {"1": "Coffee"}
        # Asked again with the same name: the stored draft already has it, no new one.
        again = call(token, "cue_cards", {"draft_id": named_id, "stop_names": {"1": "Coffee"}})
        assert again["structuredContent"]["draft_id"] == named_id
        seen = []
        real = cue_cards.draw

        def spy(*args, **kwargs):
            seen.append(args[3])
            return real(*args, **kwargs)

        cue_cards.draw = spy
        try:
            path = urllib.parse.urlsplit(again["structuredContent"]["links"][0]).path
            assert Client().get(path, **addr()).status_code == 200
        finally:
            cue_cards.draw = real
        assert seen == [{1: "Coffee"}]

    def test_a_picture_link_stops_with_its_draft_and_its_app(self, planner) -> None:
        from datetime import timedelta

        user, tokens, _client_id = tokens_for()
        token = tokens["access_token"]
        planned = call(token, "plan_route", {"points": [[-77.03, 38.9], [-77.02, 38.91]]})
        draft_id = planned["structuredContent"]["draft_id"]
        link = call(token, "route_picture", {"draft_id": draft_id})["structuredContent"]
        path = urllib.parse.urlsplit(link["picture_link"]).path
        ConnectorDraft.objects.update(created_at=timezone.now() - timedelta(days=7, hours=1))
        r = Client().get(path, **addr())
        assert r.status_code == 404 and b"no longer kept" in r.content
        ConnectorDraft.objects.update(created_at=timezone.now())
        assert Client().get(path, **addr()).status_code == 200
        # Another rider's digest for the same draft id opens nothing.
        other = make_user()
        grant = ConnectorGrant.objects.get(user=user)
        foreign = connector._picture_mac(other.pk, grant.pk, draft_id)
        assert Client().get(f"/mcp/gpx/{draft_id}.{foreign}.png", **addr()).status_code == 404
        ConnectorGrant.objects.filter(user=user).delete()
        assert Client().get(path, **addr()).status_code == 404

    def test_picture_and_cue_links_are_rate_limited_per_address_even_when_refused(
        self, planner
    ) -> None:
        """ratelimit.ROUTE_PICTURES and CUE_CARDS (our defaults): a wrong digest counts too, so
        guessing links costs the same as opening them (the v0.25.0 review)."""
        from core import ratelimit

        user, tokens, _client_id = tokens_for()
        token = tokens["access_token"]
        planned = call(token, "plan_route", {"points": [[-77.03, 38.9], [-77.02, 38.91]]})
        draft_id = planned["structuredContent"]["draft_id"]
        grant = ConnectorGrant.objects.get(user=user)
        wrong = connector._picture_mac(make_user().pk, grant.pk, draft_id)
        here = {"HTTP_X_FORWARDED_FOR": "203.0.113.41"}
        picture = f"/mcp/gpx/{draft_id}.{wrong}.png"
        for _ in range(ratelimit.ROUTE_PICTURES.requests):
            assert Client().get(picture, **here).status_code == 404
        refused = Client().get(picture, **here)
        assert refused.status_code == 429 and refused.has_header("Retry-After")
        there = {"HTTP_X_FORWARDED_FOR": "203.0.113.42"}
        cue = f"/mcp/gpx/{draft_id}.{wrong}-cues-1.png"
        for _ in range(ratelimit.CUE_CARDS.requests):
            assert Client().get(cue, **there).status_code == 404
        refused = Client().get(cue, **there)
        assert refused.status_code == 429 and refused.has_header("Retry-After")


@db
class TestDraftKeeping:
    """A draft holds the route's points, often the rider's door: kept a week (our default for the
    owner's "something that might last a week"), and dropped with its links when the app is
    disconnected."""

    POINTS = [[-77.03, 38.9], [-77.02, 38.91]]

    def plan(self, token) -> dict:
        planned = call(token, "plan_route", {"points": self.POINTS})
        assert not planned["isError"], planned
        return planned["structuredContent"]

    @staticmethod
    def age(hours: float) -> None:
        from datetime import timedelta

        from django.utils import timezone

        then = timezone.now() - timedelta(hours=hours)
        ConnectorDraft.objects.update(created_at=then)
        SharedRoute.objects.update(created_at=then, last_opened_at=then)

    def test_a_draft_is_kept_a_week_and_then_dropped(self, planner) -> None:
        _user, tokens, _ = tokens_for()
        token = tokens["access_token"]
        draft = self.plan(token)
        self.age(7 * 24 - 1)
        assert not call(token, "revise_route", {"draft_id": draft["draft_id"]})["isError"]
        self.age(7 * 24 + 1)
        later = call(token, "save_route", {"draft_id": draft["draft_id"], "name": "x"})
        assert later["isError"] and "no draft" in later["content"][0]["text"]
        connector.sweep_connector()
        assert not ConnectorDraft.objects.exists()
        assert not SavedRoute.objects.exists()

    def test_a_draft_s_link_goes_with_its_draft_and_says_so(self, planner) -> None:
        _user, tokens, _ = tokens_for()
        route_id = self.plan(tokens["access_token"])["link"].rsplit("route=", 1)[1]
        assert Client().get(f"/api/shared-routes/{route_id}", **addr()).status_code == 200
        self.age(7 * 24 + 1)
        gone = Client().get(f"/api/shared-routes/{route_id}", **addr())
        assert gone.status_code == 404 and gone.json()["code"] == "not_found"
        assert "no longer kept" in gone.json()["error"]
        preview = Client().get(f"/s/{route_id}", HTTP_USER_AGENT="Slackbot 1.0", **addr())
        assert preview.status_code == 404 and b"no longer kept" in preview.content
        assert not SharedRoute.objects.filter(pk=route_id).exists()

    def test_draft_ids_are_long_random_values(self, planner) -> None:
        import re

        _user, tokens, _ = tokens_for()
        assert re.fullmatch(r"d[0-9a-f]{32}", self.plan(tokens["access_token"])["draft_id"])

    def test_another_app_of_the_same_rider_cannot_reach_the_draft(self, planner) -> None:
        user, first, _ = tokens_for()
        _same, second, _ = tokens_for(user)
        draft_id = self.plan(first["access_token"])["draft_id"]
        other = call(second["access_token"], "save_route", {"draft_id": draft_id, "name": "x"})
        assert other["isError"] and "no draft" in other["content"][0]["text"]
        assert not SavedRoute.objects.exists()

    def test_disconnecting_an_app_drops_its_drafts_and_links(self, planner) -> None:
        browser, user, query, client_id, verifier = allow()
        tokens = trade(
            grant_type="authorization_code",
            code=query["code"],
            redirect_uri=REDIRECT,
            client_id=client_id,
            code_verifier=verifier,
        ).json()
        token = tokens["access_token"]
        draft = self.plan(token)
        route_id = draft["link"].rsplit("route=", 1)[1]
        gpx = call(token, "gpx_route", {"draft_id": draft["draft_id"]})["structuredContent"]
        # Another app of the same rider keeps its own.
        _same, kept_tokens, _ = tokens_for(user)
        kept = self.plan(kept_tokens["access_token"])
        apps = browser.get("/api/me/connected-apps", **addr()).json()["apps"]
        first = ConnectorGrant.objects.filter(user=user).order_by("created_at").first()
        assert first.pk in [a["id"] for a in apps]
        csrf = browser.cookies["csrftoken"].value
        r = send(browser, "post", f"/api/me/connected-apps/{first.pk}/delete", {}, csrf)
        assert r.status_code == 200
        assert list(ConnectorDraft.objects.values_list("draft_id", flat=True)) == [kept["draft_id"]]
        gone = Client().get(f"/api/shared-routes/{route_id}", **addr())
        assert gone.status_code == 404 and "no longer kept" in gone.json()["error"]
        page = Client().get(urllib.parse.urlsplit(gpx["gpx_link"]).path, **addr())
        assert page.status_code == 404 and b"no longer kept" in page.content
        kept_id = kept["link"].rsplit("route=", 1)[1]
        assert Client().get(f"/api/shared-routes/{kept_id}", **addr()).status_code == 200

    def test_signing_out_everywhere_drops_every_app_s_drafts_and_links(self, planner) -> None:
        from core.revocation import bump_session_epoch

        user, tokens, _ = tokens_for()
        token = tokens["access_token"]
        draft = self.plan(token)
        gpx = call(token, "gpx_route", {"draft_id": draft["draft_id"]})["structuredContent"]
        bump_session_epoch(user, "test")
        assert not ConnectorDraft.objects.exists()
        route_id = draft["link"].rsplit("route=", 1)[1]
        assert Client().get(f"/api/shared-routes/{route_id}", **addr()).status_code == 404
        path = urllib.parse.urlsplit(gpx["gpx_link"]).path
        assert Client().get(path, **addr()).status_code == 404

    def test_a_new_link_for_a_draft_link_still_goes_with_the_draft(self, planner) -> None:
        from django.utils import timezone

        from core import shared_routes

        _user, tokens, _ = tokens_for()
        route_id = self.plan(tokens["access_token"])["link"].rsplit("route=", 1)[1]
        fresh = shared_routes.regenerate(SharedRoute.objects.get(pk=route_id), timezone.now())
        assert fresh.connector_draft_id is not None
        self.age(7 * 24 + 1)
        assert Client().get(f"/api/shared-routes/{fresh.pk}", **addr()).status_code == 404
        connector.sweep_connector()
        assert not SharedRoute.objects.filter(pk=fresh.pk).exists()


@db
class TestDraftsListed:
    """Drafts are listed beside the saved routes, each route's newest revision, until they go
    (the owner, 2026-11-09: "They should be listed just like saved routes, just ones that
    disappear"), with Save in Load route and at the end of a ride on one."""

    POINTS = [[-77.03, 38.9], [-77.02, 38.91]]

    def plan(self, token, name="Sandwich loop") -> dict:
        planned = call(token, "plan_route", {"points": self.POINTS, "name": name})
        assert not planned["isError"], planned
        return planned["structuredContent"]

    @staticmethod
    def route_id(draft: dict) -> str:
        return draft["link"].rsplit("route=", 1)[1]

    def test_only_each_route_s_newest_revision_is_listed(self, planner) -> None:
        user, tokens, _ = tokens_for()
        token = tokens["access_token"]
        first = self.plan(token)
        revised = call(token, "revise_route", {"draft_id": first["draft_id"]})
        revised = revised["structuredContent"]
        other = self.plan(token, "Bakery")
        browser, _user, _csrf = signed_in(user)
        listed = browser.get("/api/me/drafts", **addr()).json()["drafts"]
        assert [d["id"] for d in listed] == [self.route_id(other), self.route_id(revised)]
        row = listed[1]
        assert row["name"] == "Sandwich loop" and row["distance_m"] > 0
        made = timezone.datetime.fromisoformat(row["created_at"])
        until = timezone.datetime.fromisoformat(row["expires_at"])
        assert until - made == ConnectorDraft.KEPT == timezone.timedelta(days=7)
        # The assistant finds the same two.
        mine = call(token, "my_drafts", {})["structuredContent"]["drafts"]
        assert [d["draft_id"] for d in mine] == [other["draft_id"], revised["draft_id"]]
        assert mine[1]["days_left"] == 7 and mine[1]["link"] == revised["link"]
        found = call(token, "my_drafts", {"search": "sandwich"})["structuredContent"]["drafts"]
        assert [d["draft_id"] for d in found] == [revised["draft_id"]]

    def test_a_revision_with_no_link_leaves_the_route_listed(self, planner) -> None:
        """Stop names given to cue_cards make a revision with no link of its own: Load route
        lists the route by its newest linked revision, until it is saved or deleted."""
        user, tokens, _ = tokens_for()
        token = tokens["access_token"]
        points = [[-77.03, 38.9], [-77.025, 38.905], [-77.02, 38.91]]
        planned = call(token, "plan_route", {"points": points, "name": "Coffee ride"})
        first = planned["structuredContent"]
        named = {"draft_id": first["draft_id"], "stop_names": {"1": "Coffee"}}
        call(token, "cue_cards", named)
        browser, _user, csrf = signed_in(user)

        def listed() -> list:
            return [d["id"] for d in browser.get("/api/me/drafts", **addr()).json()["drafts"]]

        route_id = self.route_id(first)
        assert listed() == [route_id]
        # A link the rider turned off brings back no earlier one.
        revised = call(token, "revise_route", {"draft_id": first["draft_id"]})["structuredContent"]
        newest = SharedRoute.objects.filter(pk=self.route_id(revised))
        newest.update(revoked_at=timezone.now())
        assert listed() == []
        ConnectorDraft.objects.filter(draft_id=revised["draft_id"]).delete()
        assert listed() == [route_id]
        shared = browser.get(f"/api/shared-routes/{route_id}", **addr()).json()
        body = {k: shared[k] for k in ("name", "source", "line", "distance_m", "inputs")}
        r = send(browser, "post", "/api/me/routes", {**body, "from_draft": route_id}, csrf)
        assert r.status_code == 201, r.content
        assert listed() == []

    def test_drafts_are_not_shared_links_and_are_only_the_rider_s(self, planner) -> None:
        user, tokens, _ = tokens_for()
        self.plan(tokens["access_token"])
        browser, _user, _csrf = signed_in(user)
        assert browser.get("/api/me/shared-routes", **addr()).json()["links"] == []
        stranger, _other, _ = signed_in()
        assert stranger.get("/api/me/drafts", **addr()).json()["drafts"] == []
        assert Client().get("/api/me/drafts", **addr()).status_code in (401, 403)

    def test_where_a_route_starts_and_ends_is_listed_to_its_rider_alone(self, planner) -> None:
        """Load route folds a trip's versions by their ends, which are often a home: they are in
        the rider's own lists, never in an assistant's answer or a link."""
        user, tokens, _ = tokens_for()
        token = tokens["access_token"]
        draft = self.plan(token)
        route_id = self.route_id(draft)
        line = SharedRoute.objects.get(pk=route_id).line
        ends = [[round(v, 4) for v in p[:2]] for p in (line[0], line[-1])]
        browser, _user, _csrf = signed_in(user)
        [listed] = browser.get("/api/me/drafts", **addr()).json()["drafts"]
        assert listed["ends"] == ends
        saved = call(token, "save_route", {"draft_id": draft["draft_id"], "name": "Kept"})
        rid = saved["structuredContent"]["saved"]["id"]
        [row] = browser.get("/api/me/routes", **addr()).json()["routes"]
        assert row["figures"]["ends"] == ends
        answers = [
            saved,
            call(token, "my_routes", {}),
            call(token, "organize_route", {"route_id": rid, "add_tags": ["x"]}),
            call(token, "my_drafts", {}),
        ]
        for answer in answers:
            assert not answer["isError"]
            text = json.dumps(answer)
            assert '"ends"' not in text and "figures" not in text
        assert str(ends[0][0]) not in json.dumps(answers[1:3])
        # Anyone else with the link, and another rider's own lists.
        given = Client().get(f"/api/shared-routes/{route_id}", **addr()).json()
        assert "ends" not in given and "figures" not in given
        stranger, _other, _ = signed_in()
        assert stranger.get("/api/me/drafts", **addr()).json()["drafts"] == []
        assert stranger.get("/api/me/routes", **addr()).json()["routes"] == []

    def test_saving_from_the_app_stops_listing_the_draft(self, planner) -> None:
        user, tokens, _ = tokens_for()
        draft = self.plan(tokens["access_token"])
        route_id = self.route_id(draft)
        browser, _user, csrf = signed_in(user)
        shared = browser.get(f"/api/shared-routes/{route_id}", **addr()).json()
        assert shared["draft_until"]
        # Only its owner is offered Save: anyone else with the link sees a shared route.
        assert "draft_until" not in Client().get(f"/api/shared-routes/{route_id}", **addr()).json()
        body = {k: shared[k] for k in ("name", "source", "line", "distance_m", "inputs")}
        r = send(browser, "post", "/api/me/routes", {**body, "from_draft": route_id}, csrf)
        assert r.status_code == 201, r.content
        assert browser.get("/api/me/drafts", **addr()).json()["drafts"] == []
        assert SavedRoute.objects.filter(user=user, name="Sandwich loop").count() == 1
        # A later revision is a new draft, listed again.
        token = tokens["access_token"]
        again = call(token, "revise_route", {"draft_id": draft["draft_id"]})
        listed = browser.get("/api/me/drafts", **addr()).json()["drafts"]
        assert [d["id"] for d in listed] == [self.route_id(again["structuredContent"])]

    def test_another_rider_s_draft_is_not_marked_saved(self, planner) -> None:
        user, tokens, _ = tokens_for()
        draft = self.plan(tokens["access_token"])
        route_id = self.route_id(draft)
        stranger, _other, csrf = signed_in()
        shared = Client().get(f"/api/shared-routes/{route_id}", **addr()).json()
        body = {k: shared[k] for k in ("name", "source", "line", "distance_m", "inputs")}
        r = send(stranger, "post", "/api/me/routes", {**body, "from_draft": route_id}, csrf)
        assert r.status_code == 201
        browser, _user, _csrf = signed_in(user)
        assert len(browser.get("/api/me/drafts", **addr()).json()["drafts"]) == 1
        bad = send(stranger, "post", "/api/me/routes", {**body, "from_draft": "nope"}, csrf)
        assert bad.status_code == 400

    def test_a_saved_draft_keeps_no_ride_key(self, planner) -> None:
        user, tokens, _ = tokens_for()
        draft = self.plan(tokens["access_token"])
        route_id = self.route_id(draft)
        browser, _user, csrf = signed_in(user)
        shared = browser.get(f"/api/shared-routes/{route_id}", **addr()).json()
        inputs = {**shared["inputs"], "hash": shared["inputs"]["hash"] + "&k=abc&ride=1&lead=x"}
        body = {k: shared[k] for k in ("name", "source", "line", "distance_m")}
        r = send(
            browser,
            "post",
            "/api/me/routes",
            {**body, "inputs": inputs, "from_draft": route_id},
            csrf,
        )
        assert r.status_code == 201, r.content
        kept = SavedRoute.objects.get(user=user).inputs["hash"]
        assert kept == shared["inputs"]["hash"] and "k=" not in kept

    def test_opening_a_draft_puts_it_on_top(self, planner) -> None:
        user, tokens, _ = tokens_for()
        first = self.plan(tokens["access_token"], "First")
        self.plan(tokens["access_token"], "Second")
        browser, _user, _csrf = signed_in(user)
        assert (
            browser.get(f"/api/shared-routes/{self.route_id(first)}", **addr()).status_code == 200
        )
        listed = browser.get("/api/me/drafts", **addr()).json()["drafts"]
        on_top = max(listed, key=lambda d: d["opened_at"])
        assert on_top["name"] == "First"

    def test_deleting_a_draft_drops_every_revision_and_link(self, planner) -> None:
        user, tokens, _ = tokens_for()
        token = tokens["access_token"]
        first = self.plan(token)
        revised = call(token, "revise_route", {"draft_id": first["draft_id"]})["structuredContent"]
        other = self.plan(token, "Bakery")
        browser, _user, csrf = signed_in(user)
        stranger, _other, stranger_csrf = signed_in()
        path = f"/api/me/drafts/{self.route_id(revised)}"
        assert send(stranger, "delete", path, {}, stranger_csrf).status_code == 404
        assert send(browser, "delete", path, {}, csrf).status_code == 200
        listed = browser.get("/api/me/drafts", **addr()).json()["drafts"]
        assert [d["id"] for d in listed] == [self.route_id(other)]
        for gone in (first, revised):
            link = f"/api/shared-routes/{self.route_id(gone)}"
            assert Client().get(link, **addr()).status_code == 404
        late = call(token, "save_route", {"draft_id": revised["draft_id"], "name": "x"})
        assert late["isError"]

    def test_save_route_stops_listing_the_draft(self, planner) -> None:
        _user, tokens, _ = tokens_for()
        token = tokens["access_token"]
        draft = self.plan(token)
        saved = call(token, "save_route", {"draft_id": draft["draft_id"], "name": "Kept"})
        assert not saved["isError"], saved
        assert call(token, "my_drafts", {})["structuredContent"]["drafts"] == []

    def test_a_route_with_named_stops_and_icons_saves_with_both(self, planner) -> None:
        """Stephen 2026-11-22: "RouteMaker still won't save a route that has stop icons." Before:
        a draft kept its stops' names and icons by index, and JSON made each index a string, so
        save_route failed ("'<' not supported between instances of 'int' and 'str'"). After: it
        saves, its link with both."""
        user, tokens, _ = tokens_for()
        token = tokens["access_token"]
        link = "#p=-77.03,38.9;-77.025,38.905;-77.02,38.91&sn=1:Coffee&si=1:coffee&preset=default"
        opened = call(token, "open_link", {"link": link})
        assert not opened["isError"], opened
        draft = opened["structuredContent"]["draft_id"]
        revised = call(token, "revise_route", {"draft_id": draft, "stop_icons": {"1": "water"}})
        assert not revised["isError"], revised
        for kept in (draft, revised["structuredContent"]["draft_id"]):
            saved = call(token, "save_route", {"draft_id": kept, "name": "Kept"})
            assert not saved["isError"], saved
        first, second = SavedRoute.objects.filter(user=user).order_by("pk")
        assert "sn=1%3ACoffee" in first.inputs["hash"] and "si=1%3Acoffee" in first.inputs["hash"]
        assert "sn=1%3ACoffee" in second.inputs["hash"] and "si=1%3Awater" in second.inputs["hash"]

    def test_a_test_or_archived_draft_is_not_listed_in_load_route(self, planner) -> None:
        """The owner, 2026-11-12: "When a test route is made from an agent, it somehow keeps
        loading on my account in beta. Archive them when done." Before: every agent plan was
        listed in Load route. After: a `test` plan, its revisions, and an archived draft are not."""
        user, tokens, _ = tokens_for()
        token = tokens["access_token"]
        kept = self.plan(token, "Bakery")
        tested = call(
            token,
            "plan_route",
            {"points": self.POINTS, "name": "Agent check", "test": True},
        )["structuredContent"]
        revised = call(token, "revise_route", {"draft_id": tested["draft_id"]})
        revised = revised["structuredContent"]
        browser, _user, _csrf = signed_in(user)
        listed = browser.get("/api/me/drafts", **addr()).json()["drafts"]
        assert [d["id"] for d in listed] == [self.route_id(kept)]
        archived = call(token, "my_drafts", {"archived": True})["structuredContent"]["drafts"]
        assert [d["draft_id"] for d in archived] == [revised["draft_id"]]
        # Archive when done: every revision; restore brings it back.
        out = call(token, "archive_draft", {"draft_id": kept["draft_id"]})
        assert not out["isError"], out
        assert browser.get("/api/me/drafts", **addr()).json()["drafts"] == []
        call(token, "archive_draft", {"draft_id": kept["draft_id"], "archived": False})
        listed = browser.get("/api/me/drafts", **addr()).json()["drafts"]
        assert [d["id"] for d in listed] == [self.route_id(kept)]
        # Another rider's app cannot archive this rider's draft.
        _other, other_tokens, _ = tokens_for()
        stranger_token = other_tokens["access_token"]
        stranger = call(stranger_token, "archive_draft", {"draft_id": kept["draft_id"]})
        assert stranger["isError"]
        # Archived drafts still go at a week.
        ConnectorDraft.objects.update(created_at=timezone.now() - ConnectorDraft.KEPT)
        assert call(token, "my_drafts", {"archived": True})["structuredContent"]["drafts"] == []

    def test_an_expired_draft_is_not_listed(self, planner) -> None:
        user, tokens, _ = tokens_for()
        self.plan(tokens["access_token"])
        ConnectorDraft.objects.update(created_at=timezone.now() - ConnectorDraft.KEPT)
        browser, _user, _csrf = signed_in(user)
        assert browser.get("/api/me/drafts", **addr()).json()["drafts"] == []
        assert call(tokens["access_token"], "my_drafts", {})["structuredContent"]["drafts"] == []


@db
class TestConnectedApps:
    """Settings lists the apps a rider connected, each with Disconnect (the owner, 2026-10-19)."""

    def test_the_rider_sees_their_apps_and_disconnects_one(self) -> None:
        browser, user, query, client_id, verifier = allow()
        tokens = trade(
            grant_type="authorization_code",
            code=query["code"],
            redirect_uri=REDIRECT,
            client_id=client_id,
            code_verifier=verifier,
        ).json()
        _other, _other_tokens, _ = tokens_for()  # another rider's app: not listed here
        apps = browser.get("/api/me/connected-apps", **addr()).json()["apps"]
        assert [a["name"] for a in apps] == ["Claude"]
        csrf = browser.cookies["csrftoken"].value
        r = send(browser, "post", f"/api/me/connected-apps/{apps[0]['id']}/delete", {}, csrf)
        assert r.status_code == 200 and r.json() == {"apps": []}
        assert mcp(tokens["access_token"], "ping").status_code == 401
        assert ConnectorGrant.objects.exclude(user=user).count() == 1

    def test_another_rider_s_app_cannot_be_disconnected(self) -> None:
        _user, tokens, _ = tokens_for()
        grant = ConnectorGrant.objects.get()
        browser, _me, csrf = signed_in()
        send(browser, "post", f"/api/me/connected-apps/{grant.pk}/delete", {}, csrf)
        assert mcp(tokens["access_token"], "ping").status_code == 200

    def test_signed_out_sees_nothing(self) -> None:
        assert Client().get("/api/me/connected-apps", **addr()).status_code == 401


@db
def test_a_long_calm_plan_leaves_the_call_time_for_its_draft(monkeypatch) -> None:
    """#1693: a long ride at Trailmaxxing's top is planned in-process with no more than the
    call's budget less AFTER_PLAN_S, but never less than any other long ride's, so it is not
    cut off by gunicorn's 100 s nor given less than before; outside the connector it is 90 s."""
    from django.test import RequestFactory

    from core import routing

    budgets = []

    def answer(self, method, path, body=None, **_kw):
        budgets.append(
            (
                routing.plan_budget_s(True, True),
                routing.plan_budget_s(True, False),
                routing.plan_budget_s(False, False),
            )
        )
        return 200, {"route": "ok"}, None

    monkeypatch.setattr(connector.InProcessApi, "_request", answer)
    outer = RequestFactory().get("/mcp")
    outer.routing_started = routing.clock()
    # A rider, as in production: the queue's name for a long trip is keyed by who asks.
    api = connector.InProcessApi(outer, make_user())
    assert api.route({"points": []}) == {"route": "ok"}
    capped = connector.CALL_BUDGET_S - connector.AFTER_PLAN_S
    expected = max(capped, routing.LONG_PLAN_BUDGET_S)
    assert budgets == [(expected, routing.LONG_PLAN_BUDGET_S, routing.PLAN_BUDGET_S)]
    assert capped < routing.LONG_CALM_RIDE_BUDGET_S
    assert routing.plan_budget_s(True, True) == routing.LONG_CALM_RIDE_BUDGET_S
