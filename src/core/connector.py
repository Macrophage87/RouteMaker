"""The site's own MCP connector: route planning in Claude (or any assistant app) on the web and the
phone, at <site>/mcp (the owner, 2026-10-19: "It's deployed to a website, shouldn't it work
anywhere?", then "Build it, v0.10.0").

`mcp/routemaker_mcp.py` is the assistant's side: the tools, the Metro check, the loop builder and
the drafts. Run on a rider's own computer it plans through the site's API over HTTP. Here the
same module runs inside the site, and three things change:

- It reaches the API in-process (`InProcessApi`), as the signed-in rider, so a route is exactly
  the app's and each rider is counted against their own rate limits, not those of the
  assistant's servers, whose one address every rider would share.
- Drafts are kept in the database (`core.models.ConnectorDraft`), since gunicorn's processes
  share nothing: each app's own, for a week (`ConnectorDraft.KEPT`, our default), with the
  link each plan makes and its GPX link going with it, and all of them when the app is
  disconnected. The rider finds them in Load route beside My routes (`core.api` /me/drafts).
- A call answers inside one web request, which gunicorn ends at 100 s: the module plans again
  only while another long plan still fits, and says so when it stops.

Sign-in is OAuth 2.1 with PKCE, which is what an assistant app speaks: the app registers itself
(RFC 7591), sends the rider to /oauth/authorize, where the rider signs in with Discord as usual
and allows it on a page of this site, and trades the code for tokens at /oauth/token. Only
SHA-256 digests of the code and the tokens are kept. A grant can plan, add routes to My routes
and, where the rider allowed it (`ConnectorGrant.reads_routes`, from v0.18.0), read them to plan
from (my_routes) and, on the rider's word, tag, archive or restore them (organize_route, and
save_route's `replaces`; the owner, 2026-11-07). It signs nobody in to the site, and renames,
re-saves or deletes no saved route. An instance
admin's grant can also write Featured routes posts as drafts (draft_route_post,
core.route_posts.write_draft; the owner, 2026-10-25: "Enable a mechanism for me to have the blog
posts sent directly from claude"), and Network and advocacy posts as drafts (draft_network_post,
core.network_posts.write_draft); publishing stays theirs, in the admin.

The endpoint speaks MCP's Streamable HTTP transport in its plainest form: each POST carries one
JSON-RPC message and is answered with one JSON body, with no stream and no session.
"""

from __future__ import annotations

import base64
import hashlib
import importlib.util
import json
import logging
import math
import re
import secrets
import sys
import time
import urllib.parse
from datetime import timedelta
from functools import cache

from django.conf import settings
from django.contrib.sessions.backends.base import SessionBase
from django.db import transaction
from django.db.models import Q
from django.http import HttpResponse, HttpResponseRedirect, JsonResponse
from django.test import RequestFactory
from django.urls import resolve, reverse
from django.utils import timezone
from django.utils.crypto import constant_time_compare, salted_hmac
from django.utils.html import format_html, format_html_join
from django.utils.safestring import mark_safe
from django.views.decorators.csrf import csrf_exempt

from . import cue_cards, proposal_picture, ratelimit, route_picture, route_view_map, usage
from .models import ConnectorClient, ConnectorDraft, ConnectorGrant, SharedRoute

logger = logging.getLogger(__name__)

SCOPE = "routes"
CODE_LIFETIME = timedelta(minutes=5)
ACCESS_LIFETIME = timedelta(hours=1)
# A refresh token used again this soon after it was traded (two chats refreshing at once, or an
# app retrying an answer the network lost) gets the same new pair again; used again later, it
# ends the grant. A minute is our default, unmeasured.
REFRESH_REUSE_GRACE = timedelta(seconds=60)
TOKEN_SALT = "connector.rotated-token"
THINK_SALT = "connector.think"
QUEUED_SALT = "connector.queued"
REFRESH_LIFETIME = timedelta(days=30)
# What one tools/call may spend: gunicorn ends a request at 100 s (docker/api-entrypoint.sh); 55 s
# was sized under its old 60 s and is kept, so a call plans again no later than it did.
CALL_BUDGET_S = 55
# Of the call's budget, the seconds a plan leaves for the work after it (saving the draft,
# drawing the route): a long ride at Trailmaxxing's top could otherwise plan for 90 s of
# gunicorn's 100 (#1693). Our default, unmeasured.
AFTER_PLAN_S = 15
# How much later a plan's budget may start where a loop search went before it (`loop_miles`), so
# that the longest one (50 s) still ends inside CALL_BUDGET_S, unless its last reads run into
# `routing.ANSWER_READS_S`. Our default.
LOOP_HEAD_START_S = 5
MAX_REDIRECT_URIS = 5
MAX_BODY_BYTES = 64 * 1024
# What draft_route_post says of a route the admin's own checks refuse for their Home.
POST_ROUTE_REFUSED = "this route cannot be a post; pick another, or pick the route in the admin"
POST_REFUSED_TODAY = "no more post drafts today; write the post in the admin"


def _digest(secret: str) -> str:
    return hashlib.sha256(secret.encode()).hexdigest()


def _origin(request) -> str:
    return request.build_absolute_uri("/").rstrip("/")


def _no_store(response):
    response["Cache-Control"] = "no-store"
    response["Pragma"] = "no-cache"
    return response


# --- The assistant's module --------------------------------------------------------------------


@cache
def mcp_module():
    """`mcp/routemaker_mcp.py`, loaded once from the repository (or the image's copy of it)."""
    path = settings.BASE_DIR / "mcp" / "routemaker_mcp.py"
    spec = importlib.util.spec_from_file_location("routemaker_mcp", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules["routemaker_mcp"] = module  # its dataclasses look themselves up there
    spec.loader.exec_module(module)
    return module


def rider_address(user) -> str:
    """The address a rider's in-process requests are counted as: one of their own, in a
    private IPv6 range (fd00::/8), so each rider has their own budget (the limits count an IPv6
    client by its /64)."""
    uid = int(user.pk)
    return f"fd00:524d:{(uid >> 16) & 0xFFFF:x}:{uid & 0xFFFF:x}::1"


class InProcessApi:
    """The module's `Api`, answered by the site's own views in this process, as the rider."""

    def __init__(self, request, user, organizes: bool = False):
        module = mcp_module()
        # Whether the grant may organize My routes (ConnectorGrant.organizes_routes): only then
        # does a save at a full account make room by deleting the longest-archived route.
        self.organizes = organizes
        self._module = module
        self.base = _origin(request)
        # When the /mcp request began: the site's plan budget counts from it, so the plan that
        # follows a few place searches still ends inside gunicorn's 100 s.
        self._started = getattr(request, "routing_started", None)
        self._loop_found = False
        self._host = request.get_host()
        self._secure = request.is_secure()
        self.user = user

    def _request(self, method: str, path: str, body=None, headers=None, timeout=30, started=None):
        """`started`: when the site's budget for this one request counts from; absent, from
        when the /mcp request began."""
        if started is None:
            started = self._started
        factory = RequestFactory()
        address = rider_address(self.user)
        meta = {
            "HTTP_HOST": self._host,
            "REMOTE_ADDR": address,
            "HTTP_X_FORWARDED_FOR": address,
            "HTTP_ACCEPT": "application/json",
            "wsgi.url_scheme": "https" if self._secure else "http",
        }
        if method == "GET":
            request = factory.get(path, **meta)
        else:
            request = factory.generic(
                method, path, data=json.dumps(body or {}), content_type="application/json", **meta
            )
        for name, value in (headers or {}).items():
            request.META["HTTP_" + name.upper().replace("-", "_")] = value
        request.user = self.user
        request.session = SessionBase()
        request._dont_enforce_csrf_checks = True
        if started is not None:
            request.routing_started = started
        match = resolve(urllib.parse.urlsplit(path).path)
        response = match.func(request, *match.args, **match.kwargs)
        try:
            payload = json.loads(response.content or b"null")
        except ValueError:
            payload = None
        return response.status_code, payload, response

    def route(self, body: dict, headers: dict | None = None) -> dict:
        from . import routing

        # A long calm ride's plan counts from the /mcp request's start, and ends with
        # AFTER_PLAN_S of the call's budget left, but no shorter than any long ride's (#1693).
        with routing.long_calm_capped(CALL_BUDGET_S - AFTER_PLAN_S):
            return self._route(body, headers)

    def _route(self, body: dict, headers: dict | None = None) -> dict:
        from . import calmer_later, routing

        # A long trip told to wait its turn is Busy at once (no worker sleeps on it), and its
        # resends, taken by any worker, say how long it has waited (`X-Queued-S`).
        queued = self._queued_name(body)
        since = calmer_later.read(queued, "queued").get("since")
        asked = dict(headers or {})
        if isinstance(since, (int, float)):
            asked["X-Queued-S"] = str(max(0, int(time.time() - since)))
        started = self._started
        if self._loop_found and started is not None:
            # The loop search took the first part of the call: the plan's budget counts from
            # after it, but for LOOP_HEAD_START_S at most.
            started = min(routing.clock(), started + LOOP_HEAD_START_S)
        for attempt in range(2):
            status, payload, response = self._request(
                "POST", "/api/route", body, headers=asked or None, started=started
            )
            if status == 200 and isinstance(payload, dict):
                if since is not None:
                    calmer_later.keep(queued, {}, routing.clock(), "queued")
                return payload
            code = payload.get("code") if isinstance(payload, dict) else None
            if status in (429, 503) and code == "long_queued":
                if not isinstance(since, (int, float)):
                    calmer_later.keep(
                        queued,
                        {"since": time.time()},
                        routing.clock() + self._module.QUEUE_KEEP_S,
                        "queued",
                    )
                raise self._module.long_queued()
            if attempt or status not in (429, 503) or code == "long_ride_timed_out":
                break
            # Busy (parallel calls share the rider's two plans in flight): one short wait.
            try:
                wait = float(response.get("Retry-After", "2"))
            except (TypeError, ValueError):
                wait = 2.0
            time.sleep(min(3.0, max(0.5, wait)))
        message = payload.get("error") if isinstance(payload, dict) else payload
        code = payload.get("code") if isinstance(payload, dict) else None
        if code == "long_ride_timed_out":
            raise self._module.ToolError(
                f"the site ran out of time planning this long ride ({message}). Try fewer"
                " points, a lower stress setting, or plan it in two halves."
            )
        if code == "very_long":
            raise self._module.ToolError(
                f"this trip is over {self._module.MAX_SPAN_MI} mi in a straight line: plan it in"
                " steps with plan_long_trip"
            )
        if status in (429, 503):
            retry = self._module.retry_after(response, 5.0)
            raise self._module.Busy("The route planner", math.ceil(retry))
        raise self._module.ToolError(self._module.refusal(status, message))

    def calmer(self, token):
        return self._module.Api.calmer(self, token)

    def _queued_name(self, body: dict) -> str:
        """The shared cache's name for this rider's long trip of `body` waiting its turn: a keyed
        digest, so it says nothing of the ride; what it keeps is the first wait's time alone,
        for QUEUE_KEEP_S (180 s) at most."""
        digest = salted_hmac(QUEUED_SALT, f"{self.user.pk}:{self._module._body_key(body)}")
        return digest.hexdigest()[:40]

    def _thought_name(self, body: dict) -> str:
        """The shared cache's name for a `think` plan of `body` by this rider: a keyed digest,
        so it says nothing of the ride."""
        digest = salted_hmac(THINK_SALT, f"{self.user.pk}:{self._module._body_key(body)}")
        return digest.hexdigest()[:40]

    def thought(self, body: dict) -> str | None:
        """The later look's token for this rider's `think` plan of `body`, kept in the shared
        cache (any worker may take the call sent again) no longer than the look itself."""
        from . import calmer_later

        token = calmer_later.read(self._thought_name(body), "think").get("token")
        return token if isinstance(token, str) else None

    def keep_thought(
        self, body: dict, token: str | None, started: float = 0.0, typed: bool = False
    ) -> None:
        """`started` is the standalone server's; the plan's arrival here is the request's. Kept
        as long as the look: five minutes for names alone (`typed`), else two."""
        from . import calmer_later, routing

        arrived = self._started if self._started is not None else routing.clock()
        until = arrived + calmer_later.keep_s(typed) if token is not None else routing.clock()
        calmer_later.keep(self._thought_name(body), {"token": token}, until, "think")

    def geocode(self, query, near=None):
        return self._module.Api.geocode(self, query, near)

    def closure_list(self):
        return self._module.Api.closure_list(self)

    def closure_write(self, path, body):
        return self._module.Api.closure_write(self, path, body)

    def reach(self, body):
        return self._module.Api.reach(self, body)

    def nearest(self, body):
        """One matrix row (POST /api/nearest). compare_places asks for one or two a place, one
        after another, so each has the nearest search's own budget from when it is asked,
        not what is left of the /mcp request's, and still ends inside the call's budget."""
        from . import nearest, routing

        def budget():
            # Counted again for each try, so a wait for a busy answer is not taken from it.
            started = routing.clock()
            if self._started is not None:
                started = min(started, self._started + CALL_BUDGET_S - nearest.NEAREST_BUDGET_S)
            return {"started": started}

        status, payload, _ = self._module.patient_request(
            self, "POST", "/api/nearest", body, what="Riding times", fresh_kw=budget
        )
        if status != 200 or not isinstance(payload, dict):
            message = payload.get("error") if isinstance(payload, dict) else payload
            raise self._module.ToolError(
                f"the riding times could not be found ({status}): {message}"
            )
        return payload

    def scenic_roads(self, near, miles, designation=""):
        return self._module.Api.scenic_roads(self, near, miles, designation)

    def loop_shapes(self, body):
        found = self._module.Api.loop_shapes(self, body)
        self._loop_found = True
        return found

    def climbs_near(self, near, miles, **filters):
        return self._module.Api.climbs_near(self, near, miles, **filters)

    def intervals_near(self, near, miles, **filters):
        return self._module.Api.intervals_near(self, near, miles, **filters)

    def survey_spots_near(self, near, miles):
        return self._module.Api.survey_spots_near(self, near, miles)

    def corridor(self, line):
        return self._module.Api.corridor(self, line)

    def junction_at(self, point):
        return self._module.Api.junction_at(self, point)

    def gaps(self, body):
        return self._module.Api.gaps(self, body)

    def closures_map(self, box, permits):
        return self._module.Api.closures_map(self, box, permits)

    def shared_fragment(self, route_id):
        return self._module.Api.shared_fragment(self, route_id)

    def shared_route(self, route_id):
        return self._module.Api.shared_route(self, route_id)

    def weather_check(self, points):
        return self._module.Api.weather_check(self, points)

    def saved_routes(self):
        """The rider's own My routes (the owner chose this read, 2026-11-02): names and
        figures, read as the app's My routes reads them."""
        return self._module.Api.saved_routes(self)

    def saved_route(self, route_id):
        return self._module.Api.saved_route(self, route_id)

    def long_trip(self, method, path="", body=None):
        return self._module.Api.long_trip(self, method, path, body)

    def share_long(self, body: dict) -> str:
        """`share` for a very long trip's route, which may be as large as a saved one."""
        from .accounts import ROUTE_MAX_BYTES
        from .api import _add_shared_route, errors_as_json

        view = errors_as_json(
            ratelimit.rate_limited(ratelimit.SHARED_ROUTE_WRITES)(
                lambda r: _add_shared_route(r, max_bytes=ROUTE_MAX_BYTES)
            )
        )
        address = rider_address(self.user)
        request = RequestFactory().post(
            "/api/shared-routes",
            data=json.dumps(body),
            content_type="application/json",
            HTTP_HOST=self._host,
            REMOTE_ADDR=address,
            HTTP_X_FORWARDED_FOR=address,
        )
        request.user = self.user
        response = view(request)
        if response.status_code != 201:
            message = json.loads(response.content or b"{}").get("error")
            raise self._module.ToolError(
                f"its link was not made ({response.status_code}): {message}"
            )
        return body["id"]

    def share(self, body: dict) -> str:
        """Keep the exact route under its link id, as the app's Share does: the rider's own
        link (theirs to turn off from My routes), counted against their own limit."""
        return self._module.Api.share(self, body)

    def save(self, body: dict) -> dict:
        """Add to the rider's My routes through My routes' own checks and limits (adding only:
        never a new version of a route already saved)."""
        from .api import _add_saved_route, errors_as_json

        factory = RequestFactory()
        address = rider_address(self.user)
        request = factory.post(
            "/api/me/routes",
            data=json.dumps(body),
            content_type="application/json",
            HTTP_HOST=self._host,
            REMOTE_ADDR=address,
            HTTP_X_FORWARDED_FOR=address,
        )
        request.user = self.user
        view = errors_as_json(
            ratelimit.user_rate_limited(ratelimit.ACCOUNT_WRITES)(
                lambda r: _add_saved_route(r, versions=False, prune=self.organizes)
            )
        )
        response = view(request)
        try:
            payload = json.loads(response.content or b"null")
        except ValueError:
            payload = None
        if response.status_code in (200, 201) and isinstance(payload, dict):
            return payload
        message = payload.get("error") if isinstance(payload, dict) else payload
        propose = payload.get("propose") if isinstance(payload, dict) else None
        if isinstance(propose, dict):
            # A full account (the owner, 2026-11-07): the assistant may not delete, so it offers
            # to archive the route longest unopened, which the next save then makes room from.
            last = str(propose.get("opened_at") or "")[:10]
            since = (
                f"last opened {last}"
                if last
                else f"never opened, saved {propose['created_at'][:10]}"
            )
            message = (
                f'{message} The route unopened longest is "{propose["name"]}" (route_id'
                f" {propose['id']}, {since}): ask the rider whether to archive it with"
                " organize_route (a full account deletes the longest archived first), then save"
                " again"
            )
        raise self._module.ToolError(
            f"the site did not save it ({response.status_code}): {message}"
        )

    def change_route(self, route_id: int, change: dict) -> dict:
        """Tag, archive or restore one of the rider's saved routes (organize_route, and
        save_route's `replaces`), through My routes' own checks, as the rider's Load route does
        (the owner, 2026-11-07: "let things be archived via the MCP")."""
        from .api import _change_saved_route, errors_as_json

        # Tags and archived alone: the consent page promises no renames.
        change = {k: v for k, v in change.items() if k in ("tags", "archived")}
        factory = RequestFactory()
        address = rider_address(self.user)
        request = factory.patch(
            f"/api/me/routes/{int(route_id)}",
            data=json.dumps(change),
            content_type="application/json",
            HTTP_HOST=self._host,
            REMOTE_ADDR=address,
            HTTP_X_FORWARDED_FOR=address,
        )
        request.user = self.user
        view = errors_as_json(
            ratelimit.user_rate_limited(ratelimit.ACCOUNT_WRITES)(
                lambda r: _change_saved_route(r, int(route_id))
            )
        )
        response = view(request)
        try:
            payload = json.loads(response.content or b"null")
        except ValueError:
            payload = None
        if response.status_code == 200 and isinstance(payload, dict):
            return payload
        message = payload.get("error") if isinstance(payload, dict) else payload
        raise self._module.ToolError(
            f"the site did not change it ({response.status_code}): {message}"
        )

    def draft_post(self, fields: dict, route: dict) -> dict:
        """Write a Featured routes post as a draft (core.route_posts.write_draft), counted
        against the rider's account writes."""
        from . import route_posts

        decision = ratelimit.hit(
            ratelimit.ACCOUNT_WRITES, ratelimit.client_key(f"user:{self.user.pk}")
        )
        if not decision.allowed:
            raise self._module.ToolError(
                f"too many changes just now; wait {decision.retry_after_s} seconds"
            )
        # A route at the admin's Home is refused in words that do not name Home, and only a few
        # times a day: the route is the caller's to choose, point by point.
        home_key = ratelimit.client_key(f"connector-post-home:{self.user.pk}")
        if not ratelimit.hit(ratelimit.CONNECTOR_POST_HOME, home_key, cost=0).allowed:
            raise self._module.ToolError(POST_REFUSED_TODAY)
        post, problem = route_posts.write_draft(self.user, fields, route)
        if problem == route_posts.HOME_REFUSAL:
            ratelimit.hit(ratelimit.CONNECTOR_POST_HOME, home_key)
            problem = POST_ROUTE_REFUSED
        if problem:
            raise self._module.ToolError(f"the site did not keep the post: {problem}")
        return {
            "slug": post.slug,
            "status": post.status,
            "page": f"{self.base}{post.get_absolute_url()}",
            "admin": self.base + reverse("routemaker_admin:core_routepost_change", args=[post.pk]),
            "figures": dict(route_posts.figures(post)),
            "sections": post.sections.count(),
            "photos_waiting": post.photos.filter(image__isnull=True).count(),
            # Each waiting photo's own link, for the assistant to send its file to.
            "photo_uploads": [
                {
                    "alt_text": photo.alt_text,
                    "section": photo.place,
                    "upload_url": self.base + route_posts.photo_link_path(post, photo),
                }
                for photo in post.photos.filter(image__isnull=True).order_by("place", "position")
            ],
        }

    def draft_network_post(self, fields: dict) -> dict:
        """Write a Network and advocacy post as a draft (core.network_posts.write_draft),
        counted against the rider's account writes."""
        from . import network_posts

        decision = ratelimit.hit(
            ratelimit.ACCOUNT_WRITES, ratelimit.client_key(f"user:{self.user.pk}")
        )
        if not decision.allowed:
            raise self._module.ToolError(
                f"too many changes just now; wait {decision.retry_after_s} seconds"
            )
        post, problem = network_posts.write_draft(self.user, fields)
        if problem:
            raise self._module.ToolError(f"the site did not keep the post: {problem}")
        return {
            "slug": post.slug,
            "status": post.status,
            "page": f"{self.base}{post.get_absolute_url()}",
            "admin": self.base
            + reverse("routemaker_admin:core_networkpost_change", args=[post.pk]),
            "sections": post.sections.count(),
            # Each waiting figure's and file's own link, for the assistant to send its bytes to.
            "figure_uploads": [
                {
                    "alt_text": figure.alt_text,
                    "place": figure.place,
                    "upload_url": self.base + network_posts.link_path(post, figure),
                }
                for figure in post.figures.filter(image__isnull=True).defer("image")
            ],
            "file_uploads": [
                {
                    "name": item.name,
                    "upload_url": self.base + network_posts.link_path(post, item),
                }
                for item in post.files.filter(data__isnull=True).defer("data")
            ],
        }


class DatabaseDrafts:
    """The module's draft store, in `ConnectorDraft`: the rider's own, drafted through this one
    app (`grant`), kept `ConnectorDraft.KEPT`. Another app the rider connected finds none of
    them."""

    def __init__(self, user, grant):
        self.user = user
        self.grant_id = getattr(grant, "pk", grant)

    def _rows(self):
        return ConnectorDraft.objects.filter(user=self.user, grant_id=self.grant_id)

    def _row(self, draft_id: str):
        if self.grant_id is None:
            return None
        return (
            self._rows()
            .filter(draft_id=draft_id, created_at__gte=timezone.now() - ConnectorDraft.KEPT)
            .first()
        )

    def get(self, draft_id: str):
        module = mcp_module()
        row = self._row(draft_id)
        if row is None:
            return None
        data = row.data
        plan = module.Plan(
            points=[tuple(p) for p in data["plan"]["points"]],
            vias=list(data["plan"]["vias"]),
            preset=data["plan"]["preset"],
            answer=data["plan"]["answer"],
            check=data["plan"]["check"],
            sent=data["plan"]["sent"],
            # The stops' names (a link's `sn=`, cue_cards' stop_names); none before v0.25.0.
            names={int(k): str(v) for k, v in (data["plan"].get("names") or {}).items()},
            details={int(k): str(v) for k, v in (data["plan"].get("details") or {}).items()},
        )
        # JSON keeps a dict's keys as strings: the stops' names and icons are by point index, and
        # a string index failed every later use ("'<' not supported between 'int' and 'str'" on
        # save_route of a route with stop icons, Stephen 2026-11-22).
        options = dict(data["options"])
        for key in ("stop_names", "stop_icons", "stop_details"):
            if isinstance(options.get(key), dict):
                options[key] = {int(k): v for k, v in options[key].items()}
        return module.Draft(
            plan,
            options,
            data["limit"],
            data["name"],
            # Drafts kept before v0.12.3 have neither: the module's defaults.
            trim_spurs=data.get("trim_spurs", True),
            intervals=data.get("intervals"),
            ride_key=data.get("ride_key"),
            trip=data.get("trip"),
        )

    def put(self, draft) -> str:
        plan = draft.plan
        data = {
            "plan": {
                "points": [list(p) for p in plan.points],
                "vias": list(plan.vias),
                "preset": plan.preset,
                # The alternatives are not needed again and are most of an answer's size.
                "answer": {k: v for k, v in plan.answer.items() if k != "candidates"},
                "check": plan.check,
                "sent": plan.sent,
                "names": {str(k): v for k, v in (plan.names or {}).items()},
                "details": {str(k): v for k, v in (plan.details or {}).items()},
            },
            "options": draft.options,
            "limit": draft.limit,
            "name": draft.name,
            "trim_spurs": draft.trim_spurs,
            "intervals": draft.intervals,
            "ride_key": draft.ride_key,
            "trip": draft.trip,
        }
        # 128 random bits: an id seen in a transcript cannot be walked to its neighbours.
        draft_id = f"d{secrets.token_hex(16)}"
        # The route's first draft: only each route's newest revision is listed (my_drafts, and
        # Load route in the app).
        before = self._row(draft.revises) if getattr(draft, "revises", None) else None
        root = (before.root or before.draft_id) if before is not None else None
        # A test call's draft is archived as it is made, and a revision of an archived route
        # stays archived (the owner, 2026-11-12: agents' test routes kept out of Load route).
        archived = mcp_module().TEST_CALL.get() or (
            before is not None and before.archived_at is not None
        )
        with transaction.atomic():
            ConnectorDraft.objects.create(
                user=self.user,
                grant_id=self.grant_id,
                draft_id=draft_id,
                data=data,
                root=root,
                archived_at=timezone.now() if archived else None,
            )
            drop_stale_drafts()
            mine = ConnectorDraft.objects.filter(user=self.user)
            extra = mine.order_by("-created_at", "-pk")[ConnectorDraft.MAX_PER_USER :]
            mine.filter(pk__in=[row.pk for row in extra]).delete()
        return draft_id

    def shared(self, draft_id: str, route_id: str) -> None:
        """The link the module made for this draft (a SharedRoute) goes with the draft."""
        row = self._row(draft_id)
        if row is not None:
            SharedRoute.objects.filter(pk=route_id, owner=self.user).update(connector_draft=row)

    def for_trip(self, trip_id: str) -> tuple[str, str | None] | None:
        """The draft kept of a very long trip's route, and its link's id, or None."""
        row = (
            self._rows()
            .filter(data__trip=trip_id, created_at__gte=timezone.now() - ConnectorDraft.KEPT)
            .only("pk", "draft_id")
            .order_by("-created_at", "-pk")
            .first()
        )
        if row is None:
            return None
        link = row.shared_links.order_by("-created_at").values_list("pk", flat=True).first()
        return row.draft_id, link

    def listing(self, archived: bool = False) -> list[dict]:
        """Each route's newest draft not saved, newest first (my_drafts): `draft_id`, `draft`,
        `made` and `route_id` (its link's, or None). The archived ones instead with `archived`."""
        rows = []
        for row in newest_drafts(self._rows(), archived=archived):
            draft = self.get(row.draft_id)
            if draft is None:
                continue
            link = row.shared_links.order_by("-created_at").values_list("pk", flat=True).first()
            rows.append(
                {"draft_id": row.draft_id, "draft": draft, "made": row.created_at, "route_id": link}
            )
        return rows

    def saved(self, draft_id: str) -> None:
        """The route was saved to My routes: it and its earlier drafts are no longer listed."""
        row = self._row(draft_id)
        if row is not None:
            mark_saved(row)

    def archive(self, draft_id: str, archived: bool = True) -> bool:
        """Archive the draft's route, every revision (or restore it); whether it was found."""
        row = self._row(draft_id)
        if row is None:
            return False
        root = row.root or row.draft_id
        ConnectorDraft.objects.filter(Q(root=root) | Q(draft_id=root), user_id=row.user_id).update(
            archived_at=timezone.now() if archived else None
        )
        return True

    def name_gpx(self, draft_id: str, name: str) -> bool:
        """Keep the name the GPX link's file is given; whether the draft is still kept."""
        row = self._row(draft_id)
        if row is None:
            return False
        row.data = {**row.data, "gpx_name": name}
        row.save(update_fields=["data"])
        return True


def newest_drafts(rows, archived: bool = False) -> list:
    """Of these drafts, each route's newest still kept and not saved (its later revisions
    included), newest first: those not archived, or only the archived ones with `archived`."""
    kept = rows.filter(created_at__gte=timezone.now() - ConnectorDraft.KEPT).order_by(
        "-created_at", "-pk"
    )
    seen: set[str] = set()
    out = []
    fields = ("pk", "draft_id", "root", "created_at", "saved_at", "archived_at", "grant_id")
    for row in kept.only(*fields):
        root = row.root or row.draft_id
        if root in seen:
            continue
        seen.add(root)
        if row.saved_at is None and (row.archived_at is not None) == archived:
            out.append(row)
    return out


def linked_revision(row):
    """`row`, or where no link was ever made for it (stop names given to cue_cards, a share the
    site refused), the newest earlier revision of its route with one, still kept and not saved;
    None without any."""
    if row.shared_links.exists():
        return row
    root = row.root or row.draft_id
    return (
        ConnectorDraft.objects.filter(
            Q(root=root) | Q(draft_id=root),
            user_id=row.user_id,
            created_at__gte=timezone.now() - ConnectorDraft.KEPT,
            saved_at__isnull=True,
            shared_links__isnull=False,
        )
        .order_by("-created_at", "-pk")
        .first()
    )


def mark_saved(row) -> None:
    """The route this draft is was saved: it and the earlier drafts of its route are no longer
    listed. A later revision is a new draft, listed again."""
    root = row.root or row.draft_id
    ConnectorDraft.objects.filter(
        Q(root=root) | Q(draft_id=root), user_id=row.user_id, created_at__lte=row.created_at
    ).update(saved_at=timezone.now())


def delete_route_drafts(row) -> None:
    """Delete this draft and every other revision of its route, the account's own, with their
    links (SharedRoute.connector_draft cascades)."""
    root = row.root or row.draft_id
    ConnectorDraft.objects.filter(Q(root=root) | Q(draft_id=root), user_id=row.user_id).delete()


def _drafts_deleted(by_model: dict) -> int:
    return by_model.get(ConnectorDraft._meta.label, 0)


def drop_stale_drafts(now=None) -> int:
    """Delete every rider's drafts past `ConnectorDraft.KEPT`, and with them their links
    (SharedRoute.connector_draft); how many drafts."""
    now = now or timezone.now()
    _count, by_model = ConnectorDraft.objects.filter(
        created_at__lt=now - ConnectorDraft.KEPT
    ).delete()
    return _drafts_deleted(by_model)


# --- The MCP endpoint --------------------------------------------------------------------------


def grant_for(request) -> ConnectorGrant | None:
    """The live grant whose access token is the request's Bearer token, or None."""
    header = request.META.get("HTTP_AUTHORIZATION", "")
    scheme, _, token = header.partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        return None
    grant = (
        ConnectorGrant.objects.select_related("user")
        .filter(access_digest=_digest(token.strip()), access_expires_at__gt=timezone.now())
        .first()
    )
    if grant is None or not grant.user.is_active:
        return None
    return grant


def _unauthorized(request):
    response = JsonResponse({"error": "sign in to RouteMaker to use this connector"}, status=401)
    response["WWW-Authenticate"] = (
        f'Bearer resource_metadata="{_origin(request)}/.well-known/oauth-protected-resource"'
    )
    return response


def _too_many(decision) -> JsonResponse:
    response = JsonResponse({"error": "too many requests; try again shortly"}, status=429)
    response["Retry-After"] = str(decision.retry_after_s)
    return response


@csrf_exempt
def mcp_endpoint(request):
    """POST /mcp: one JSON-RPC message in, its answer out. A rider's calls are counted against
    the rider (CONNECTOR_CALLS); only requests without a valid token are counted against the
    address, since every claude.ai rider arrives from the same few."""
    if request.method != "POST":
        response = HttpResponse(status=405)
        response["Allow"] = "POST"
        return response
    grant = grant_for(request)
    if grant is None:
        counted = ratelimit.hit(
            ratelimit.CONNECTOR_ADDRESS, ratelimit.client_key(ratelimit.client_address(request))
        )
        return _unauthorized(request) if counted.allowed else _too_many(counted)
    counted = ratelimit.hit(
        ratelimit.CONNECTOR_CALLS, ratelimit.client_key(rider_address(grant.user))
    )
    if not counted.allowed:
        return _too_many(counted)
    if len(request.body) > MAX_BODY_BYTES:
        return JsonResponse({"error": "request too large"}, status=413)
    module = mcp_module()
    try:
        message = json.loads(request.body)
    except ValueError:
        return JsonResponse(module._error(None, -32700, "parse error"), status=400)
    ConnectorGrant.objects.filter(pk=grant.pk).update(last_used_at=timezone.now())
    user = grant.user
    server = module.Server(
        lambda: InProcessApi(request, user, organizes=grant.organizes_routes),
        drafts=DatabaseDrafts(user, grant),
        files=False,
        gpx_link=lambda draft_id, name: gpx_link(request, user, grant, draft_id, name),
        posts=bool(getattr(user, "is_instance_admin", False)),
        icons=server_icons(request),
        routes_read=grant.reads_routes,
        routes_organize=grant.organizes_routes,
        basemap=route_view_map.draw,
        view_key=lambda draft_id: _view_key(user.pk, grant.pk, draft_id),
        picture=route_picture.draw,
        proposal_picture=proposal_picture.draw,
        picture_link=lambda draft_id: picture_link(request, user, grant, draft_id),
        cue_cards=cue_cards,
        cue_cards_link=lambda draft_id, page, dark=False: cue_cards_link(
            request, user, grant, draft_id, page, dark
        ),
        long_trips=settings.LONG_TRIPS,
    )
    msg_id = message.get("id") if isinstance(message, dict) else None
    if msg_id is not None and (isinstance(msg_id, bool) or not isinstance(msg_id, (str, int))):
        return JsonResponse(module._error(None, -32600, "id: a string or a number"), status=400)
    calls = {}
    if msg_id is not None:
        calls[msg_id] = module.Call(deadline=time.monotonic() + CALL_BUDGET_S)
    try:
        answer = module.handle(server, message, send=lambda _note: None, calls=calls)
    except Exception as error:  # noqa: BLE001 - a bug is an answer, not the site's error page
        logger.exception("connector call failed")
        answer = module._error(msg_id, -32603, f"internal error: {type(error).__name__}")
    if answer is None:
        return HttpResponse(status=202)  # a notification: nothing to answer
    _count_tool_call(module, message, answer)
    return _no_store(JsonResponse(answer))


mcp_endpoint.limits = ratelimit.CONNECTOR_CALLS


def _count_tool_call(module, message, answer) -> None:
    """Adds one to today's "assistant connector" total (core.usage) for a tools/call of one of
    the connector's own tools that answered, unless it is marked `test: true` (an agent checking
    the app). Neither the tool's name nor its arguments are kept."""
    if not isinstance(message, dict) or message.get("method") != "tools/call":
        return
    if (
        not isinstance(answer, dict)
        or "error" in answer
        or (answer.get("result") or {}).get("isError")
    ):
        return
    params = message.get("params")
    name = params.get("name") if isinstance(params, dict) else None
    arguments = params.get("arguments") if isinstance(params, dict) else None
    if isinstance(arguments, dict) and arguments.get("test") is True:
        return
    ours = {t["name"] for t in (*module.TOOLS, *module.LONG_TRIP_TOOLS)}
    if isinstance(name, str) and name in ours:
        usage.tally(usage.CONNECTOR)


def server_icons(request) -> list[dict]:
    """The app's icons (frontend/public), as serverInfo names them. claude.ai's connector list
    does not read them yet: it shows the favicon Google's favicon service has for the domain
    (docs/OPERATIONS.md, "The connector's icon"). Other apps, and claude.ai later, may."""
    origin = _origin(request)
    return [
        {"src": f"{origin}/favicon.svg", "mimeType": "image/svg+xml", "sizes": ["any"]},
        {"src": f"{origin}/icons/icon-192.png", "mimeType": "image/png", "sizes": ["192x192"]},
        {"src": f"{origin}/icons/icon-512.png", "mimeType": "image/png", "sizes": ["512x512"]},
    ]


# --- A draft's GPX ------------------------------------------------------------------------------

GPX_SALT = "core.connector.gpx"
VIEW_SALT = "core.connector.route-view"
# The draft's id, then the keyed digest (`_gpx_mac`).
GPX_TOKEN_RE = re.compile(r"(d[0-9a-f]{32})\.([0-9a-f]{64})")


def _view_key(user_id, grant_id, draft_id: str) -> str:
    """The key the route view sends back to route_view_map (mcp/routemaker_mcp.py): only the
    view has it (it travels in the result's _meta), so the model cannot have pictures drawn."""
    message = f"{user_id}:{grant_id}:{draft_id}"
    return salted_hmac(VIEW_SALT, message, algorithm="sha256").hexdigest()


def _gpx_mac(user_id, grant_id, draft_id: str) -> str:
    message = f"{user_id}:{grant_id}:{draft_id}"
    return salted_hmac(GPX_SALT, message, algorithm="sha256").hexdigest()


def gpx_link(request, user, grant, draft_id: str, name: str) -> str:
    """A link that downloads the rider's draft as GPX, good while the draft is kept (a week) and
    the app that drafted it is connected. Garmin and Wahoo never fetch it (the server sends them
    the route itself: core.garmin_courses, core.wahoo_routes). A person opens it from the
    assistant app, on any device and often in that app's own browser, signed in to nothing
    here, so it carries no sign-in of its own. It is the draft's random id and a keyed digest
    (SECRET_KEY) of that id with the rider and the app: nothing in it can be read, and it opens
    that one file and nothing else. The file's name is kept on the draft, not in the link."""
    if not DatabaseDrafts(user, grant).name_gpx(draft_id, name):
        raise mcp_module().ToolError(
            f"no draft {draft_id} (drafts last only a while; plan it again)"
        )
    return f"{_origin(request)}/mcp/gpx/{draft_id}.{_gpx_mac(user.pk, grant.pk, draft_id)}"


def _gpx_gone():
    return _page("This link has expired", format_html("<p>{}</p>", GPX_GONE), status=404)


@ratelimit.rate_limited(ratelimit.SHARED_ROUTE_READS)
def draft_gpx(request, token: str):
    """GET /mcp/gpx/<token>: the draft as a .gpx download, while the draft is kept; with .png on
    the end, its picture (draft_picture)."""
    if request.method != "GET":
        return HttpResponse(status=405, headers={"Allow": "GET"})
    if token.endswith(".png"):
        return draft_picture(request, token)
    found = GPX_TOKEN_RE.fullmatch(token)
    if found is None:
        return _gpx_gone()
    draft_id, mac = found.groups()
    row = (
        ConnectorDraft.objects.select_related("user")
        .filter(
            draft_id=draft_id,
            grant__isnull=False,
            created_at__gte=timezone.now() - ConnectorDraft.KEPT,
        )
        .first()
    )
    if (
        row is None
        or not row.user.is_active
        or not constant_time_compare(mac, _gpx_mac(row.user_id, row.grant_id, draft_id))
        # Disconnecting the app drops its drafts; this holds even where a draft was left behind.
        or not ConnectorGrant.objects.filter(pk=row.grant_id, user_id=row.user_id).exists()
    ):
        return _gpx_gone()
    draft = DatabaseDrafts(row.user, row.grant_id).get(draft_id)
    if draft is None:
        return _gpx_gone()
    module = mcp_module()
    name = str(row.data.get("gpx_name") or draft.name)[:120]
    response = HttpResponse(
        module.gpx_text(name, draft.plan.line), content_type="application/gpx+xml"
    )
    response["Content-Disposition"] = f'attachment; filename="{module.gpx_slug(name)}.gpx"'
    response["X-Content-Type-Options"] = "nosniff"
    return _no_store(response)


# --- A draft's picture ----------------------------------------------------------------------------

PICTURE_SALT = "core.connector.picture"


def _picture_mac(user_id, grant_id, draft_id: str) -> str:
    message = f"{user_id}:{grant_id}:{draft_id}"
    return salted_hmac(PICTURE_SALT, message, algorithm="sha256").hexdigest()


def picture_link(request, user, grant, draft_id: str) -> str:
    """A link that opens the draft's map and graphs as a PNG (core.route_picture), to share
    (the owner, 2026-11-10), made as the GPX link is: the draft's id and a keyed digest, good
    while the draft is kept and the app is connected. The picture is drawn when the link is
    opened, in memory: nothing is kept for it. It sits under /mcp/gpx/, so the api's and the beta's
    access logs already take its token out (config.access_log, the nginx template)."""
    return f"{_origin(request)}/mcp/gpx/{draft_id}.{_picture_mac(user.pk, grant.pk, draft_id)}.png"


CUES_SALT = "core.connector.cue-cards"
# A dark image's link says so (`-cues-dark-N`; the owner, 2026-11-10: "export in either").
CUES_TOKEN_RE = re.compile(r"(d[0-9a-f]{32})\.([0-9a-f]{64})-cues-(dark-)?([1-9][0-9]?)\.png")


def _cues_mac(user_id, grant_id, draft_id: str) -> str:
    message = f"{user_id}:{grant_id}:{draft_id}"
    return salted_hmac(CUES_SALT, message, algorithm="sha256").hexdigest()


def cue_cards_link(request, user, grant, draft_id: str, page: int, dark: bool = False) -> str:
    """A link that opens one of the draft's phone cue images (core.cue_cards), page from 1, light
    or dark, made as the picture's: drawn when opened, in memory, nothing kept."""
    mac = _cues_mac(user.pk, grant.pk, draft_id)
    shade = "dark-" if dark else ""
    return f"{_origin(request)}/mcp/gpx/{draft_id}.{mac}-cues-{shade}{int(page)}.png"


def draft_picture(request, token: str):
    """GET /mcp/gpx/<token>.png (by way of draft_gpx, which checks the method): the draft's map
    and graphs, or with -cues-N one of its phone cue images, while the draft is kept."""
    cues = CUES_TOKEN_RE.fullmatch(token)
    if cues is not None:
        return draft_cue_card(request, *cues.groups())
    return _draft_map_picture(request, token)


@ratelimit.rate_limited(ratelimit.CUE_CARDS)
def draft_cue_card(request, draft_id: str, mac: str, dark: str | None, page: str):
    return _draft_cue_card(draft_id, mac, page, dark=bool(dark))


@ratelimit.rate_limited(ratelimit.ROUTE_PICTURES)
def _draft_map_picture(request, token: str):
    found = GPX_TOKEN_RE.fullmatch(token.removesuffix(".png"))
    if found is None or not token.endswith(".png"):
        return _gpx_gone()
    draft_id, mac = found.groups()
    row = (
        ConnectorDraft.objects.select_related("user")
        .filter(
            draft_id=draft_id,
            grant__isnull=False,
            created_at__gte=timezone.now() - ConnectorDraft.KEPT,
        )
        .first()
    )
    if (
        row is None
        or not row.user.is_active
        or not constant_time_compare(mac, _picture_mac(row.user_id, row.grant_id, draft_id))
        or not ConnectorGrant.objects.filter(pk=row.grant_id, user_id=row.user_id).exists()
    ):
        return _gpx_gone()
    draft = DatabaseDrafts(row.user, row.grant_id).get(draft_id)
    if draft is None:
        return _gpx_gone()
    module = mcp_module()
    png = route_picture.draw(module.draft_view(draft, draft_id), draft.plan.line)
    if png is None:
        return _gpx_gone()
    response = HttpResponse(png, content_type="image/png")
    name = str(row.data.get("gpx_name") or draft.name)[:120]
    response["Content-Disposition"] = f'inline; filename="{module.gpx_slug(name)}.png"'
    response["X-Content-Type-Options"] = "nosniff"
    return _no_store(response)


def _draft_cue_card(draft_id: str, mac: str, page: str, dark: bool = False):
    row = (
        ConnectorDraft.objects.select_related("user")
        .filter(
            draft_id=draft_id,
            grant__isnull=False,
            created_at__gte=timezone.now() - ConnectorDraft.KEPT,
        )
        .first()
    )
    if (
        row is None
        or not row.user.is_active
        or not constant_time_compare(mac, _cues_mac(row.user_id, row.grant_id, draft_id))
        or not ConnectorGrant.objects.filter(pk=row.grant_id, user_id=row.user_id).exists()
    ):
        return _gpx_gone()
    draft = DatabaseDrafts(row.user, row.grant_id).get(draft_id)
    if draft is None:
        return _gpx_gone()
    module = mcp_module()
    # The stops' names are the plan's own (cue_cards keeps the names it is given on the draft).
    args = module.cue_card_args(draft, module.cue_card_names(draft.plan, None))
    n = int(page)
    if not 1 <= n <= cue_cards.count(*args):
        return _gpx_gone()
    # Only the one image is drawn.
    png = cue_cards.draw(*args, only=[n], dark=dark)[0]
    response = HttpResponse(png, content_type="image/png")
    name = str(row.data.get("gpx_name") or draft.name)[:120]
    shade = "-dark" if dark else ""
    response["Content-Disposition"] = (
        f'inline; filename="{module.gpx_slug(name)}-cues{shade}-{n}.png"'
    )
    response["X-Content-Type-Options"] = "nosniff"
    return _no_store(response)


GPX_GONE = "The route is no longer kept. Ask the assistant to plan it again for a new link."


# --- OAuth: discovery ---------------------------------------------------------------------------


@ratelimit.rate_limited(ratelimit.CONNECTOR_ADDRESS)
def protected_resource(request):
    """RFC 9728: where this resource's sign-in is."""
    origin = _origin(request)
    return JsonResponse(
        {
            "resource": f"{origin}/mcp",
            "authorization_servers": [origin],
            "scopes_supported": [SCOPE],
            "bearer_methods_supported": ["header"],
            "resource_name": "RouteMaker",
        }
    )


@ratelimit.rate_limited(ratelimit.CONNECTOR_ADDRESS)
def authorization_server(request):
    """RFC 8414: the sign-in's endpoints."""
    origin = _origin(request)
    return JsonResponse(
        {
            "issuer": origin,
            "authorization_endpoint": f"{origin}/oauth/authorize",
            "token_endpoint": f"{origin}/oauth/token",
            "registration_endpoint": f"{origin}/oauth/register",
            "scopes_supported": [SCOPE],
            "response_types_supported": ["code"],
            "grant_types_supported": ["authorization_code", "refresh_token"],
            "code_challenge_methods_supported": ["S256"],
            "authorization_response_iss_parameter_supported": True,
            "token_endpoint_auth_methods_supported": ["none", "client_secret_post"],
        }
    )


# --- OAuth: registration ------------------------------------------------------------------------


def redirect_uri_allowed(uri: str) -> bool:
    """An https address, or an app on the rider's own computer (http to localhost), with no
    fragment and no user name in it."""
    try:
        parts = urllib.parse.urlsplit(uri)
    except ValueError:
        return False
    if parts.fragment or parts.username or parts.password or not parts.hostname:
        return False
    if not re.fullmatch(r"[A-Za-z0-9.-]+|[0-9A-Fa-f:]+", parts.hostname):
        return False  # no spaces, ";" or "," that could reach the consent page's CSP
    try:
        parts.port  # noqa: B018 - raises on a port that is not a number
    except ValueError:
        return False
    if len(uri) > 500:
        return False
    if parts.scheme == "https":
        return True
    return parts.scheme == "http" and parts.hostname in ("localhost", "127.0.0.1", "::1")


def _oauth_error(error: str, description: str, status: int = 400):
    return _no_store(
        JsonResponse({"error": error, "error_description": description}, status=status)
    )


def _registered(client: ConnectorClient, method: str) -> dict:
    return {
        "client_id": client.client_id,
        "client_id_issued_at": int(client.created_at.timestamp()),
        "client_name": client.name,
        "redirect_uris": client.redirect_uris,
        "grant_types": ["authorization_code", "refresh_token"],
        "response_types": ["code"],
        "token_endpoint_auth_method": method,
        "scope": SCOPE,
    }


@csrf_exempt
@ratelimit.rate_limited(ratelimit.CONNECTOR_REGISTER)
def register(request):
    """POST /oauth/register (RFC 7591): an assistant app introduces itself."""
    if request.method != "POST":
        return HttpResponse(status=405, headers={"Allow": "POST"})
    if len(request.body) > 8 * 1024:
        return _oauth_error("invalid_client_metadata", "too large")
    try:
        body = json.loads(request.body)
    except ValueError:
        body = None
    if not isinstance(body, dict):
        return _oauth_error("invalid_client_metadata", "send the app's details as a JSON object")
    uris = body.get("redirect_uris")
    if (
        not isinstance(uris, list)
        or not 1 <= len(uris) <= MAX_REDIRECT_URIS
        or not all(isinstance(u, str) and redirect_uri_allowed(u) for u in uris)
    ):
        return _oauth_error(
            "invalid_redirect_uri", "redirect_uris: 1 to 5 https (or http://localhost) addresses"
        )
    name = body.get("client_name")
    name = name.strip()[:120] if isinstance(name, str) else ""
    method = body.get("token_endpoint_auth_method") or "none"
    if method not in ("none", "client_secret_post"):
        return _oauth_error("invalid_client_metadata", "token_endpoint_auth_method: none")
    if method == "none":
        # Every rider who adds the connector registers the same app: one row serves them all.
        same = ConnectorClient.objects.filter(
            name=name, redirect_uris=uris, secret_digest=""
        ).first()
        if same is not None:
            return _no_store(JsonResponse(_registered(same, method), status=201))
    client_id = "rmc_" + secrets.token_urlsafe(24)
    secret = "rmcs_" + secrets.token_urlsafe(32) if method == "client_secret_post" else ""
    client = ConnectorClient.objects.create(
        client_id=client_id,
        name=name,
        redirect_uris=uris,
        secret_digest=_digest(secret) if secret else "",
    )
    out = _registered(client, method)
    if secret:
        out["client_secret"] = secret
        out["client_secret_expires_at"] = 0
    return _no_store(JsonResponse(out, status=201))


# --- OAuth: the rider's consent -----------------------------------------------------------------

AUTHORIZE_FIELDS = ("client_id", "redirect_uri", "state", "code_challenge", "scope", "resource")


def _redirect_with(uri: str, **params) -> HttpResponseRedirect:
    parts = urllib.parse.urlsplit(uri)
    query = urllib.parse.parse_qsl(parts.query, keep_blank_values=True)
    query += [(k, v) for k, v in params.items() if v]
    response = HttpResponseRedirect(
        urllib.parse.urlunsplit(parts._replace(query=urllib.parse.urlencode(query)))
    )
    response.allowed_schemes = ["http", "https"]
    return response


def _page(title: str, body, status: int = 200, form_to: str = "") -> HttpResponse:
    """A plain page of this site's, readable without the app's scripts."""
    html = format_html(
        """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex">
<title>{} - RouteMaker</title>
<style>
body {{ font: 18px/1.5 system-ui, sans-serif; margin: 0 auto; max-width: 34rem;
  padding: 1.5rem 1rem; color: #1a1a1a; background: #fff; }}
h1 {{ font-size: 1.5rem; margin-top: 0; }}
ul {{ padding-left: 1.25rem; }}
.actions {{ display: flex; flex-wrap: wrap; gap: 0.75rem; margin-top: 1.5rem; }}
button {{ font: inherit; min-height: 44px; min-width: 44px; padding: 0.5rem 1.25rem;
  border-radius: 6px; border: 2px solid #1a1a1a; background: #fff; color: #1a1a1a; }}
button.allow {{ background: #1a1a1a; color: #fff; }}
button:focus-visible {{ outline: 3px solid #0b57d0; outline-offset: 2px; }}
@media (prefers-color-scheme: dark) {{
  body {{ background: #121212; color: #eee; }}
  button {{ background: #121212; color: #eee; border-color: #eee; }}
  button.allow {{ background: #eee; color: #121212; }}
  button:focus-visible {{ outline-color: #8ab4f8; }}
}}
</style>
</head>
<body>
<main>
<h1>{}</h1>
{}
</main>
</body>
</html>""",
        title,
        title,
        body,
    )
    response = HttpResponse(html, status=status)
    response["Content-Security-Policy"] = (
        "default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; frame-ancestors 'none';"
        f" form-action 'self'{(' ' + form_to) if form_to else ''}"
    )
    response["X-Frame-Options"] = "DENY"
    # Not no-referrer: a form posted from such a page sends "Origin: null", which Django's CSRF
    # check refuses. same-origin is the site's own policy.
    response["Referrer-Policy"] = "same-origin"
    return _no_store(response)


def _refusal(message: str) -> HttpResponse:
    return _page("This sign-in can't go ahead", format_html("<p>{}</p>", message), status=400)


def _checked_authorize(request, params):
    """The app and its return address, or a page saying why not. Nothing is sent back to an
    address that is not the app's own."""
    client = ConnectorClient.objects.filter(client_id=params.get("client_id") or "").first()
    if client is None:
        return None, _refusal("The assistant app is not known here. Add the connector again.")
    redirect_uri = params.get("redirect_uri") or ""
    if redirect_uri not in client.redirect_uris:
        return None, _refusal("The assistant app gave a return address it did not register.")
    # These are answered on a page of this site, not by sending the browser on: anyone can
    # register an app, so a redirect here would make the site an open redirect (RFC 9700 4.11.2).
    if params.get("response_type", "code") != "code":
        return None, _refusal("The assistant app asked for a kind of sign-in this site doesn't do.")
    challenge = params.get("code_challenge") or ""
    if params.get("code_challenge_method") != "S256" or not 43 <= len(challenge) <= 128:
        return None, _refusal("The assistant app's sign-in is missing its PKCE check (S256).")
    resource = params.get("resource")
    if resource and resource.rstrip("/") != f"{_origin(request)}/mcp":
        return None, _refusal("The assistant app asked to use something other than RouteMaker.")
    return client, None


@ratelimit.rate_limited(ratelimit.CONNECTOR_ADDRESS)
def authorize(request):
    """GET: the consent page (signing in first if needed). POST: the rider's answer."""
    params = request.GET if request.method == "GET" else request.POST
    client, refusal = _checked_authorize(request, params)
    if refusal is not None:
        return refusal
    redirect_uri = params["redirect_uri"]
    user = request.user
    if not user.is_authenticated or not user.is_active:
        if request.method != "GET":
            return _refusal("You are signed out. Start again from the assistant app.")
        return HttpResponseRedirect(
            "/auth/login?" + urllib.parse.urlencode({"next": request.get_full_path()})
        )
    if request.method == "POST":
        if request.POST.get("answer") != "allow":
            return _redirect_with(redirect_uri, error="access_denied", state=params.get("state"))
        code = secrets.token_urlsafe(32)
        ConnectorGrant.objects.create(
            user=user,
            client=client,
            redirect_uri=redirect_uri,
            code_digest=_digest(code),
            code_challenge=params["code_challenge"],
            code_expires_at=timezone.now() + CODE_LIFETIME,
            # Only a page that said it may read My routes sends this: one served before v0.18.0
            # and answered after it said "It can't read your saved routes".
            reads_routes=request.POST.get("reads_routes") == "1",
            # Likewise: only a page from v0.22.0 on said it may tag and archive them.
            organizes_routes=request.POST.get("organizes_routes") == "1",
        )
        return _redirect_with(
            redirect_uri, code=code, state=params.get("state"), iss=_origin(request)
        )
    if request.method != "GET":
        return HttpResponse(status=405, headers={"Allow": "GET, POST"})
    from django.middleware.csrf import get_token

    target = urllib.parse.urlsplit(redirect_uri)
    hidden = format_html_join(
        "\n",
        '<input type="hidden" name="{}" value="{}">',
        (
            (name, params.get(name))
            for name in (*AUTHORIZE_FIELDS, "code_challenge_method", "response_type")
            if params.get(name)
        ),
    )
    body = format_html(
        """<p><strong>{app}</strong> is asking to use RouteMaker for you.
If you allow it, it can:</p>
<ul>
<li>plan routes with RouteMaker's routing, each with a link to it that lasts a week</li>
<li>add routes to your My routes, when you ask it to</li>
<li>read your saved routes, when you ask it to plan from one</li>
<li>tag, archive or restore your saved routes, when you ask it to (a full account makes room
by deleting the route archived longest)</li>
{posts}</ul>
<p>It can't rename or re-save your saved routes, delete one in any other way, sign in to the
site as you, or change anything else.</p>
<p>After you answer you'll go back to <strong>{host}</strong>.</p>
<form method="post" action="/oauth/authorize">
<input type="hidden" name="csrfmiddlewaretoken" value="{csrf}">
<input type="hidden" name="reads_routes" value="1">
<input type="hidden" name="organizes_routes" value="1">
{hidden}
<div class="actions">
<button type="submit" name="answer" value="allow" class="allow">Allow</button>
<button type="submit" name="answer" value="deny">Don't allow</button>
</div>
</form>""",
        app=client.name or "An assistant app",
        posts=mark_safe(
            "<li>write Featured routes posts as drafts, for you to publish in the admin</li>\n"
            "<li>write Network and advocacy posts as drafts, for you to publish in the admin</li>\n"
        )
        if getattr(user, "is_instance_admin", False)
        else "",
        host=target.hostname,
        csrf=get_token(request),
        hidden=hidden,
    )
    return _page(
        f"Allow {client.name or 'this assistant app'} to plan routes?",
        body,
        form_to=f"{target.scheme}://{target.netloc}",
    )


# --- OAuth: tokens ------------------------------------------------------------------------------


def _client_from(request) -> ConnectorClient | None:
    client = ConnectorClient.objects.filter(client_id=request.POST.get("client_id") or "").first()
    if client is None:
        return None
    if client.secret_digest:
        secret = request.POST.get("client_secret") or ""
        if not secrets.compare_digest(_digest(secret), client.secret_digest):
            return None
    return client


def _rotated(grant: ConnectorGrant, refresh_token: str) -> tuple[str, str]:
    """The pair a refresh token is traded for: made from it (and the site's secret), so the same
    token traded again inside `REFRESH_REUSE_GRACE` gets the same pair, with none of it stored."""

    def made(kind: str) -> str:
        mac = salted_hmac(TOKEN_SALT, f"{kind}:{grant.pk}:{refresh_token}", algorithm="sha256")
        return base64.urlsafe_b64encode(mac.digest()).rstrip(b"=").decode()

    return "rma_" + made("access"), "rmr_" + made("refresh")


def _tokens(access: str, refresh: str, expires_in: int) -> JsonResponse:
    return _no_store(
        JsonResponse(
            {
                "access_token": access,
                "token_type": "Bearer",
                "expires_in": expires_in,
                "refresh_token": refresh,
                "scope": SCOPE,
            }
        )
    )


def _issue(grant: ConnectorGrant, pair: tuple[str, str] | None = None) -> JsonResponse:
    access, refresh = pair or (
        "rma_" + secrets.token_urlsafe(32),
        "rmr_" + secrets.token_urlsafe(32),
    )
    now = timezone.now()
    grant.access_digest = _digest(access)
    grant.access_expires_at = now + ACCESS_LIFETIME
    grant.refresh_digest = _digest(refresh)
    grant.refresh_expires_at = now + REFRESH_LIFETIME
    grant.save(
        update_fields=[
            "access_digest",
            "access_expires_at",
            "refresh_digest",
            "refresh_expires_at",
            "code_digest",
            "code_expires_at",
            "spent_code_digest",
            "previous_refresh_digest",
        ]
    )
    return _tokens(access, refresh, int(ACCESS_LIFETIME.total_seconds()))


def _reissue(client, presented: str, now) -> JsonResponse | None:
    """The same pair again for a refresh token traded inside `REFRESH_REUSE_GRACE` whose pair
    has not been traded on since; None otherwise."""
    grant = (
        ConnectorGrant.objects.select_for_update(of=("self",))
        .select_related("user")
        .filter(previous_refresh_digest=_digest(presented), client=client)
        .first()
    )
    if grant is None or not grant.user.is_active or grant.access_expires_at is None:
        return None
    access, refresh = _rotated(grant, presented)
    traded_at = grant.access_expires_at - ACCESS_LIFETIME
    if now - traded_at > REFRESH_REUSE_GRACE or not constant_time_compare(
        grant.refresh_digest or "", _digest(refresh)
    ):
        return None
    return _tokens(access, refresh, int((grant.access_expires_at - now).total_seconds()))


def _pkce_matches(verifier: str, challenge: str) -> bool:
    if not 43 <= len(verifier) <= 128:
        return False
    made = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=")
    return secrets.compare_digest(made.decode(), challenge)


@csrf_exempt
@ratelimit.rate_limited(ratelimit.CONNECTOR_ADDRESS)
def token(request):
    """POST /oauth/token: a code (with its PKCE verifier) or a refresh token for new tokens."""
    if request.method != "POST":
        return HttpResponse(status=405, headers={"Allow": "POST"})
    client = _client_from(request)
    if client is None:
        return _oauth_error("invalid_client", "unknown app, or a wrong secret", status=401)
    kind = request.POST.get("grant_type")
    now = timezone.now()
    with transaction.atomic():
        if kind == "authorization_code":
            digest = _digest(request.POST.get("code") or "")
            grant = (
                ConnectorGrant.objects.select_for_update(of=("self",))
                .select_related("user")
                .filter(code_digest=digest, client=client)
                .first()
            )
            if grant is None:
                # A code traded once and seen again: someone else has a copy, so the tokens
                # it bought stop working too.
                ConnectorGrant.objects.filter(spent_code_digest=digest, client=client).delete()
                return _oauth_error("invalid_grant", "the code is not valid, or was used")
            # Whatever happens next, the code is spent: a wrong guess does not get another.
            grant.code_digest = None
            grant.spent_code_digest = digest
            fresh = grant.code_expires_at is not None and grant.code_expires_at > now
            grant.code_expires_at = None
            if not fresh:
                grant.delete()
                return _oauth_error("invalid_grant", "the code is not valid, or was used")
            refused = None
            if request.POST.get("redirect_uri") != grant.redirect_uri:
                refused = "the return address does not match"
            elif not _pkce_matches(request.POST.get("code_verifier") or "", grant.code_challenge):
                refused = "the code verifier does not match"
            elif not grant.user.is_active:
                refused = "the account can no longer sign in"
            if refused:
                grant.delete()
                return _oauth_error("invalid_grant", refused)
            return _issue(grant)
        if kind == "refresh_token":
            presented = request.POST.get("refresh_token") or ""
            digest = _digest(presented)
            grant = (
                ConnectorGrant.objects.select_for_update(of=("self",))
                .select_related("user")
                .filter(refresh_digest=digest, client=client, refresh_expires_at__gt=now)
                .first()
            )
            if grant is None:
                again = _reissue(client, presented, now) if presented else None
                if again is not None:
                    return again
                # An old refresh token used again after it was rotated: end the grant.
                ConnectorGrant.objects.filter(
                    previous_refresh_digest=digest, client=client
                ).delete()
                return _oauth_error("invalid_grant", "the refresh token is not valid")
            if not grant.user.is_active:
                return _oauth_error("invalid_grant", "the refresh token is not valid")
            grant.previous_refresh_digest = digest
            # A new refresh token each time; the old one stops working past the grace.
            return _issue(grant, _rotated(grant, presented))
    return _oauth_error("unsupported_grant_type", "authorization_code or refresh_token")


# --- Clearing up -------------------------------------------------------------------------------


def sweep_connector() -> int:
    """Delete what will never be used again (the membership sweep's backstop): drafts past their
    week, with their links, grants whose code expired untraded or whose refresh token expired, and
    apps a day old with no grant left. Drafts hold route points, often a rider's home, so the
    five-minute sweep drops stale ones as well (`drop_stale_drafts`)."""
    now = timezone.now()
    drafts = drop_stale_drafts(now)
    untraded, _ = ConnectorGrant.objects.filter(
        refresh_digest__isnull=True, created_at__lt=now - CODE_LIFETIME - timedelta(hours=1)
    ).delete()
    lapsed, _ = ConnectorGrant.objects.filter(refresh_expires_at__lt=now).delete()
    apps, _ = ConnectorClient.objects.filter(
        grants__isnull=True, created_at__lt=now - timedelta(days=1)
    ).delete()
    return drafts + untraded + lapsed + apps
