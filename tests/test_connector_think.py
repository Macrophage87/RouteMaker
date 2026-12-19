"""plan_route's `think` on the site's connector (the owner, 2026-12-19: "Especially on the MCP
server, we should offer a 'time to think' option"; a multi-day trip can wait for a better route):
where the calm search ran out of time, the site's later look (core.calmer_later) is started, and
the same call sent again answers its calmer route, or that the first call's draft stands."""

from __future__ import annotations

import dataclasses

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
        if headers == {"X-Calmer-Later": "typed"}:
            answer["calm_search"]["later"] = TOKEN
            calmer_later.keep(TOKEN, {"state": "looking"}, routing.clock() + 120)
        return answer

    monkeypatch.setattr(connector.InProcessApi, "route", route)
    return sent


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
        assert planner[-1][1] == {"X-Calmer-Later": "typed"}
        assert first["retry_after_s"] == 10 and "has started" in first["think"]
        calmer_later.keep(TOKEN, {"state": "found", "route": calmer_route()}, routing.clock() + 120)
        again = plan(token, think=True)
        assert len(planner) == 1  # the look's route, not a plan made again
        assert "retry_after_s" not in again and "found a calmer route" in again["think"]
        assert again["draft_id"] != first["draft_id"]
        assert again["summary"]["distance_mi"] < first["summary"]["distance_mi"]
        # Its token is forgotten: a third call thinks afresh.
        plan(token, think=True)
        assert len(planner) == 2 and planner[-1][1] == {"X-Calmer-Later": "typed"}

    def test_a_look_that_found_none_plans_nothing_again(self, planner) -> None:
        # A plan again would not come from the answer cache (a time-limited plan is not kept)
        # and could overrun the call's budget: the first call's draft stands.
        token = tokens_for()[1]["access_token"]
        plan(token, think=True)
        calmer_later.keep(TOKEN, {"state": "none"}, routing.clock() + 120)
        again = plan(token, think=True)
        assert [headers for _, headers in planner] == [{"X-Calmer-Later": "typed"}]
        assert again == {
            "think": "no calmer route: the first call's draft stands; don't send again"
        }

    def test_a_calmer_route_planned_again_by_a_fix_says_so(self, planner, monkeypatch) -> None:
        server = connector.mcp_module().Server
        real = server._plan_and_fix

        def fixed(self, *args, **kwargs):
            # As a Metro fix or a spur trim does: a plan made again, with no look.
            plan_, notes = real(self, *args, **kwargs)
            return dataclasses.replace(plan_, answer=dict(plan_.answer)), notes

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
        assert [headers for _, headers in planner] == [{"X-Calmer-Later": "typed"}] * 2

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
        seen.append(calmer_later.asked(request))
        return JsonResponse({})

    monkeypatch.setattr(
        connector, "resolve", lambda path: SimpleNamespace(func=view, args=(), kwargs={})
    )
    api = connector.InProcessApi(Client().get("/healthz").wsgi_request, make_user())
    api._request("POST", "/api/route", {}, headers={"X-Calmer-Later": "1"})
    api._request("POST", "/api/route", {})
    api._request("POST", "/api/route", {}, headers=connector.mcp_module().THINK_HEADER)
    assert seen == [True, False, True]


def test_the_standalone_server_thinks_the_same_way(monkeypatch) -> None:
    """mcp/routemaker_mcp.py run on its own (its `Api` over HTTP) keeps the look's token in its
    own memory, for the look's five minutes, and reads the look over GET."""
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
    assert think == {"state": "looking"} and asked[-1][2] == {"X-Calmer-Later": "typed"}
    again, think = plan_thinking()
    assert think["state"] == "found" and again["distance_m"] < first["distance_m"]
    assert [m for m, _, _ in asked] == ["POST", "GET", "GET"]
    assert asked[1][1] == f"/api/route/calmer/{TOKEN}"
    assert api.thought(body) is None


def test_the_standalone_server_keeps_a_token_five_minutes_from_the_plan_s_start(
    monkeypatch,
) -> None:
    # The connector's points are places it is given, never the rider's location (the owner,
    # 2026-12-19: "Longer for typed places"): the look's own five minutes.
    module = connector.mcp_module()
    assert module.THINK_KEEP_S == calmer_later.KEEP_TYPED_S
    api = module.Api("http://localhost")
    now = [100.0]
    monkeypatch.setattr(module.time, "monotonic", lambda: now[0])
    body = {"points": POINTS}
    api.keep_thought(body, TOKEN, started=40.0)
    assert api.thought(body) == TOKEN
    now[0] = 40.0 + module.THINK_KEEP_S
    assert api.thought(body) is None


@db
def test_the_think_record_lasts_the_typed_look_s_five_minutes(monkeypatch, shared) -> None:
    clock = [1000.0]
    monkeypatch.setattr(routing, "clock", lambda: clock[0])
    api = connector.InProcessApi(Client().get("/healthz").wsgi_request, make_user())
    api._started = clock[0]
    body = {"points": POINTS}
    api.keep_thought(body, TOKEN)
    clock[0] += calmer_later.KEEP_TYPED_S - 1
    assert api.thought(body) == TOKEN
    clock[0] += 1
    assert api.thought(body) is None
