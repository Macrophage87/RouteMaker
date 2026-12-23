"""plan_route's `think` on the site's connector (the owner, 2026-12-19: "Especially on the MCP
server, we should offer a 'time to think' option"; a multi-day trip can wait for a better route):
where the calm search ran out of time, the site's later look (core.calmer_later) is started, and
the same call sent again answers its calmer route, or that the first call's draft stands."""

from __future__ import annotations

import dataclasses
import json
import zlib

import pytest
from django.test import Client
from test_accounts import addr, make_user, signed_in
from test_calmer_later import Shared
from test_connector import call, tokens_for
from test_mcp_server import straight_answer

from core import calmer_later, connector, routing

db = pytest.mark.django_db

POINTS = [[-77.03, 38.9], [-77.02, 38.91]]
TOKEN = "Tk" + "a" * 20
# What a `think` plan sends: with any coordinates, and with names alone.
THINK_LOCATED = {"X-Calmer-Later": "1", "X-Calmer-Think": "1"}
THINK_TYPED = {"X-Calmer-Later": "typed", "X-Calmer-Think": "1"}


@pytest.fixture(autouse=True)
def shared(monkeypatch):
    """The deployment's shared route cache, as compose's memcached gives it."""
    store = Shared()
    monkeypatch.setattr(calmer_later, "_store", lambda: store)
    return store


@pytest.fixture
def planner(monkeypatch):
    """A straight line through the points, its calm search out of time; asked with the later
    look's header, the answer names a look (as `calmer_later.offer` does)."""
    sent: list = []

    def route(self, body, headers=None):
        sent.append((body, headers))
        answer = straight_answer(body)
        answer["calm_search"] = {"limited": "time"}
        if headers and headers.get("X-Calmer-Later") in ("1", "typed"):
            answer["calm_search"]["later"] = TOKEN
            calmer_later.keep(TOKEN, {"state": "looking"}, routing.clock() + 120)
        return answer

    monkeypatch.setattr(connector.InProcessApi, "route", route)
    return sent


def names_found(monkeypatch) -> None:
    """Every place name found at POINTS, in order."""
    found = [tuple(p) for p in POINTS]
    monkeypatch.setattr(connector.mcp_module().Server, "_points", lambda *_args: found)


def think_kept_s(shared) -> float:
    """How long from now the think record is kept (the request's arrival is now in a test)."""
    (until,) = [until for name, (_, until) in shared.kept.items() if name.startswith("think:")]
    return until - routing.clock()


def calmer_route() -> dict:
    """The look's calmer route: the same line, a third shorter, all of it at stress 1."""
    route = straight_answer({"points": POINTS})
    route["distance_m"] *= 2 / 3
    route["stress_m"] = {k: 0.0 for k in route["stress_m"]} | {"1": route["distance_m"]}
    return route


def plan(token, **extra) -> dict:
    out = call(token, "plan_route", {"points": POINTS, **extra})
    assert not out["isError"], out
    return out["structuredContent"]


@db
class TestThink:
    def test_think_starts_a_look_and_the_call_sent_again_answers_its_calmer_route(
        self, planner
    ) -> None:
        token = tokens_for()[1]["access_token"]
        first = plan(token, think=True)
        assert planner[-1][1] == THINK_LOCATED
        assert first["retry_after_s"] == 10 and "has started" in first["think"]
        calmer_later.keep(TOKEN, {"state": "found", "route": calmer_route()}, routing.clock() + 120)
        again = plan(token, think=True)
        assert len(planner) == 1  # the look's route, not a plan made again
        assert "retry_after_s" not in again and "found a calmer route" in again["think"]
        assert again["draft_id"] != first["draft_id"]
        assert again["summary"]["distance_mi"] < first["summary"]["distance_mi"]
        # Its token is forgotten: a third call thinks afresh.
        plan(token, think=True)
        assert len(planner) == 2 and planner[-1][1] == THINK_LOCATED

    def test_a_calmer_route_with_other_corridors_answers_each_as_an_alternative(
        self, planner
    ) -> None:
        # Stephen, 2026-12-22: "Possibly show the different corridors if they exist".
        token = tokens_for()[1]["access_token"]
        plan(token, think=True)
        found = calmer_route()
        other = {**straight_answer({"points": POINTS}), "rank": 2, "corridor": {"name": "W&OD"}}
        found |= {"candidates": [other], "rank": 1}
        calmer_later.keep(TOKEN, {"state": "found", "route": found}, routing.clock() + 120)
        again = plan(token, think=True)
        (row,) = again["alternatives"]["routes"]
        assert row["corridor"] == "W&OD" and row["draft_id"] != again["draft_id"]
        assert "note" not in again["alternatives"]
        assert "found a calmer route" in again["think"]

    def test_a_look_that_found_none_plans_nothing_again(self, planner) -> None:
        # A plan again would not come from the answer cache (a time-limited plan is not kept)
        # and could overrun the call's budget: the first call's draft stands.
        token = tokens_for()[1]["access_token"]
        plan(token, think=True)
        calmer_later.keep(TOKEN, {"state": "none"}, routing.clock() + 120)
        again = plan(token, think=True)
        assert [headers for _, headers in planner] == [THINK_LOCATED]
        assert again == {
            "think": "no calmer route: the first call's draft stands; don't send again"
        }

    def test_a_calmer_route_planned_again_by_a_fix_says_so(self, planner, monkeypatch) -> None:
        server = connector.mcp_module().Server
        real = server._plan_and_fix

        def fixed(self, *args, **kwargs):
            # As a Metro fix or a spur trim does: a plan made again, with no look.
            plan_, *rest = real(self, *args, **kwargs)
            return dataclasses.replace(plan_, answer=dict(plan_.answer)), *rest

        token = tokens_for()[1]["access_token"]
        plan(token, think=True)
        calmer_later.keep(TOKEN, {"state": "found", "route": calmer_route()}, routing.clock() + 120)
        monkeypatch.setattr(server, "_plan_and_fix", fixed)
        again = plan(token, think=True)
        assert "re-planned to add a station or drop an out-and-back" in again["think"]

    def test_the_think_record_has_its_own_name(self, planner, shared) -> None:
        plan(tokens_for()[1]["access_token"], think=True)
        names = sorted(shared.kept)
        assert names[0].startswith("calmer-later:") and names[1].startswith("think:")
        assert len(names) == 2

    def test_a_look_still_running_asks_for_the_call_again(self, planner, monkeypatch) -> None:
        monkeypatch.setattr(connector.mcp_module(), "THINK_WAIT_S", 0.0)
        token = tokens_for()[1]["access_token"]
        plan(token, think=True)
        out = call(token, "plan_route", {"points": POINTS, "think": True})
        assert out["isError"] and "send the same call again in 10 s" in out["content"][0]["text"]
        assert len(planner) == 1

    def test_another_rider_s_same_call_starts_its_own_look(self, planner) -> None:
        plan(tokens_for()[1]["access_token"], think=True)
        plan(tokens_for()[1]["access_token"], think=True)
        assert [headers for _, headers in planner] == [THINK_LOCATED] * 2

    def test_without_think_nothing_changes(self, planner) -> None:
        token = tokens_for()[1]["access_token"]
        out = plan(token)
        assert planner[-1][1] is None
        assert "think" not in out and "retry_after_s" not in out

    def test_a_plan_with_no_look_says_so(self, planner, monkeypatch) -> None:
        monkeypatch.setattr(calmer_later, "_store", lambda: None)
        token = tokens_for()[1]["access_token"]

        def route(self, body, headers=None):
            planner.append((body, headers))
            return straight_answer(body)

        monkeypatch.setattr(connector.InProcessApi, "route", route)
        out = plan(token, think=True)
        assert "no further look" in out["think"] and "retry_after_s" not in out

    def test_a_test_plan_thinks_and_its_drafts_stay_archived(self, planner) -> None:
        user, tokens, _ = tokens_for()
        token = tokens["access_token"]
        plan(token, think=True, test=True)
        calmer_later.keep(TOKEN, {"state": "found", "route": calmer_route()}, routing.clock() + 120)
        again = plan(token, think=True, test=True)
        assert "found a calmer route" in again["think"]
        browser, _user, _csrf = signed_in(user)
        assert browser.get("/api/me/drafts", **addr()).json()["drafts"] == []

    def test_coordinates_think_two_minutes(self, planner, shared) -> None:
        # Coordinates may be the rider's location (the owner, 2026-12-19: five minutes only where
        # no point is): "1", and the token kept the look's two minutes.
        plan(tokens_for()[1]["access_token"], think=True)
        assert planner[-1][1] == THINK_LOCATED
        assert calmer_later.KEEP_S - 5 < think_kept_s(shared) <= calmer_later.KEEP_S

    def test_names_alone_think_five_minutes(self, planner, shared, monkeypatch) -> None:
        names_found(monkeypatch)
        token = tokens_for()[1]["access_token"]
        plan(token, think=True, points=["Union Market", "Mount Vernon"])
        assert planner[-1][1] == THINK_TYPED
        assert calmer_later.KEEP_TYPED_S - 5 < think_kept_s(shared) <= calmer_later.KEEP_TYPED_S

    def test_a_name_and_coordinates_think_two_minutes(self, planner, monkeypatch) -> None:
        names_found(monkeypatch)
        plan(tokens_for()[1]["access_token"], think=True, points=["Union Market", POINTS[1]])
        assert planner[-1][1] == THINK_LOCATED

    def test_think_with_best_order_is_refused(self, planner) -> None:
        token = tokens_for()[1]["access_token"]
        out = call(token, "plan_route", {"points": POINTS, "think": True, "best_order": True})
        assert out["isError"] and planner == []


@db
def test_the_in_process_plan_carries_the_look_s_header(monkeypatch) -> None:
    """The header reaches the site's own route view as Go's does (`calmer_later.asked`)."""
    from types import SimpleNamespace

    from django.http import JsonResponse

    seen = []

    def view(request):
        seen.append(
            (calmer_later.asked(request), calmer_later.typed(request), calmer_later.think(request))
        )
        return JsonResponse({})

    monkeypatch.setattr(
        connector, "resolve", lambda path: SimpleNamespace(func=view, args=(), kwargs={})
    )
    api = connector.InProcessApi(Client().get("/healthz").wsgi_request, make_user())
    api._request("POST", "/api/route", {}, headers={"X-Calmer-Later": "1"})
    api._request("POST", "/api/route", {})
    api._request("POST", "/api/route", {}, headers=connector.mcp_module().think_header(True))
    api._request("POST", "/api/route", {}, headers=connector.mcp_module().think_header(False))
    assert seen == [
        (True, False, False),
        (False, False, False),
        (True, True, True),
        (True, False, True),
    ]


def test_the_standalone_server_thinks_the_same_way(monkeypatch) -> None:
    """mcp/routemaker_mcp.py run on its own (its `Api` over HTTP) keeps the look's token in its
    own memory, for the look's two minutes (coordinates), and reads the look over GET."""
    module = connector.mcp_module()
    api = module.Api("http://localhost")
    asked: list = []
    looks = iter([{"state": "looking"}, {"state": "found", "route": calmer_route()}])

    def request(method, path, body=None, headers=None, timeout=30):
        asked.append((method, path, headers))
        if method == "GET":
            return 200, next(looks), {}
        answer = straight_answer(body)
        answer["calm_search"] = {"limited": "time", "later": TOKEN if headers else None}
        return 200, answer, {}

    monkeypatch.setattr(api, "_request", request)
    monkeypatch.setattr(module, "THINK_POLL_S", 0.0)
    body = {"points": POINTS, "preset": "default"}

    def plan_thinking() -> tuple[dict, dict]:
        think: dict = {}
        token = module.THINK.set(think)
        try:
            return module.thought_route(api, body), think
        finally:
            module.THINK.reset(token)

    first, think = plan_thinking()
    assert think == {"state": "looking"} and asked[-1][2] == THINK_LOCATED
    again, think = plan_thinking()
    assert think["state"] == "found" and again["distance_m"] < first["distance_m"]
    assert [m for m, _, _ in asked] == ["POST", "GET", "GET"]
    assert asked[1][1] == f"/api/route/calmer/{TOKEN}"
    assert api.thought(body) is None


@pytest.mark.parametrize(
    ("given", "header", "keep_s"),
    [
        (POINTS, "1", calmer_later.KEEP_S),
        (["Union Market", "Mount Vernon"], "typed", calmer_later.KEEP_TYPED_S),
    ],
)
def test_the_standalone_server_thinks_by_what_points_it_was_given(
    monkeypatch, given, header, keep_s
) -> None:
    # Names alone are places; coordinates may be the rider's location (the owner, 2026-12-19:
    # "Longer for typed places" only where no point is): two minutes, "1".
    module = connector.mcp_module()
    sent = module.think_header(module.think_typed(given))
    assert sent == {"X-Calmer-Later": header, "X-Calmer-Think": "1"}
    api = module.Api("http://localhost")
    now = [100.0]
    monkeypatch.setattr(module.time, "monotonic", lambda: now[0])
    body = {"points": POINTS}
    api.keep_thought(body, TOKEN, started=40.0, typed=module.think_typed(given))
    now[0] = 40.0 + keep_s - 1
    assert api.thought(body) == TOKEN
    now[0] = 40.0 + keep_s
    assert api.thought(body) is None


@db
@pytest.mark.parametrize(
    ("typed", "keep_s"), [(False, calmer_later.KEEP_S), (True, calmer_later.KEEP_TYPED_S)]
)
def test_the_think_record_lasts_as_long_as_its_look(monkeypatch, shared, typed, keep_s) -> None:
    clock = [1000.0]
    monkeypatch.setattr(routing, "clock", lambda: clock[0])
    api = connector.InProcessApi(Client().get("/healthz").wsgi_request, make_user())
    api._started = clock[0]
    body = {"points": POINTS}
    api.keep_thought(body, TOKEN, typed=typed)
    clock[0] += keep_s - 1
    assert api.thought(body) == TOKEN
    clock[0] += 1
    assert api.thought(body) is None


# --- A long trip waiting its turn (503 `long_queued`) on the site's connector -----------------


def queued_api(monkeypatch, answers: list) -> tuple:
    """An InProcessApi whose /api/route answers from `answers`, noting each call's headers, on
    a wall clock and routing clock of the test's own."""
    from django.http import JsonResponse

    heard: list = []

    def request(self, method, path, body=None, headers=None, started=None):
        heard.append(dict(headers or {}))
        status, payload = answers.pop(0)
        response = JsonResponse(payload, status=status)
        response["Retry-After"] = "5"
        return status, payload, response

    monkeypatch.setattr(connector.InProcessApi, "_request", request)
    clock = [1000.0]
    monkeypatch.setattr(routing, "clock", lambda: clock[0])
    monkeypatch.setattr(connector.time, "time", lambda: clock[0] + 5e8)
    slept: list = []
    monkeypatch.setattr(connector.time, "sleep", slept.append)
    api = connector.InProcessApi(Client().get("/healthz").wsgi_request, make_user())
    return api, heard, clock, slept


QUEUED = (503, {"error": "The planner is busy; long trips wait their turn.", "code": "long_queued"})
LONG_BODY = {"points": [[-77.0063, 38.8973], [-76.6157, 39.3076]], "preset": "default"}


@db
def test_a_queued_long_trip_is_busy_at_once_on_the_site_s_connector(monkeypatch) -> None:
    module = connector.mcp_module()
    api, heard, _, slept = queued_api(monkeypatch, [QUEUED])
    with pytest.raises(module.Busy) as refused:
        api.route(LONG_BODY)
    assert refused.value.retry_after_s == module.QUEUE_RETRY_S == 15
    assert "is busy; long trips wait their turn" in str(refused.value)
    assert slept == [] and heard == [{}]


@db
def test_a_queued_long_trip_resent_says_how_long_it_has_waited(monkeypatch, shared) -> None:
    module = connector.mcp_module()
    api, heard, clock, _ = queued_api(monkeypatch, [QUEUED, QUEUED, (200, {"ok": 1})])
    with pytest.raises(module.Busy):
        api.route(LONG_BODY)
    clock[0] += 20
    with pytest.raises(module.Busy):
        api.route(LONG_BODY)
    clock[0] += 25
    assert api.route(LONG_BODY) == {"ok": 1}
    assert heard == [{}, {"X-Queued-S": "20"}, {"X-Queued-S": "45"}]
    # Planned: the wait is forgotten.
    assert not any(name.startswith("queued:") for name in shared.kept)


@db
def test_a_queued_long_trip_is_kept_by_a_keyed_digest_for_three_minutes(
    monkeypatch, shared
) -> None:
    module = connector.mcp_module()
    api, heard, clock, _ = queued_api(monkeypatch, [QUEUED, QUEUED])
    with pytest.raises(module.Busy):
        api.route(LONG_BODY)
    ((name, (stored, until)),) = shared.kept.items()
    assert name == "queued:" + api._queued_name(LONG_BODY)
    assert "-77.0063" not in name and "38.8973" not in name
    assert set(json.loads(zlib.decompress(stored))) == {"since"}
    # Keyed by the rider: another's same trip is another name.
    other = connector.InProcessApi(Client().get("/healthz").wsgi_request, make_user())
    assert other._queued_name(LONG_BODY) != api._queued_name(LONG_BODY)
    assert until - clock[0] == module.QUEUE_KEEP_S <= 180
    clock[0] += module.QUEUE_KEEP_S
    with pytest.raises(module.Busy):
        api.route(LONG_BODY)
    assert heard[-1] == {}
