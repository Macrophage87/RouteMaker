"""Very long trips over the API (/api/me/long-trips) and the site's own assistant connector
(`plan_long_trip`, `pick_long_way`, `cancel_long_trip`). The planning itself is
tests/test_long_trips.py's."""

from __future__ import annotations

import dataclasses
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

import pytest
from django.db import connection
from django.test import Client
from django.utils import timezone
from test_accounts import addr, make_user, send, signed_in
from test_connector import call, mcp, tokens_for
from test_long_trips import (  # noqa: F401 - fixtures, used by name
    DIALS,
    LINE,
    Planner,
    locks_let_go,
    planning,
    quick,
    user,
    work,
)
from test_long_ways import END, START, by, way

from core import long_trips, ratelimit
from core.connector import mcp_module
from core.models import ConnectorDraft, LongTrip, SavedRoute, SharedRoute

pytestmark = pytest.mark.django_db(transaction=True)
URL = "/api/me/long-trips"
MODULE = mcp_module()


@pytest.fixture(autouse=True)
def the_whole_line_is_on_the_map(monkeypatch):
    """The planning tests' line ends off the New Jersey coast."""
    from core.api import coverage_areas

    monkeypatch.setattr(coverage_areas, "inside", lambda lon, lat: True)
    monkeypatch.setattr(coverage_areas, "one_area", lambda points: "here")


def asked(**changes) -> dict:
    plan = {"points": [list(START), list(END)], "preset": "default", "stress": 70}
    plan |= changes.pop("plan", {})
    return {"plan": plan, "names": ["Home", "Bay"], "places": "picked", **changes}


def found(key: str, line=LINE, ways=1, **fields) -> None:
    """The trip's ways, as the runner leaves them."""
    one = {
        **dataclasses.asdict(way(line)),
        "stress_m": {"1": 0.0, "2": 0.0, "3": 1609.344, "4": 0.0, "5": 0.0},
        **fields,
    }
    LongTrip.objects.filter(key=key).update(state="pick", ways=[one] * ways)


# --- The API -----------------------------------------------------------------------------------


def test_a_trip_from_start_to_its_route(monkeypatch):
    Planner(monkeypatch)
    client, _user, csrf = signed_in()
    started = send(client, "post", URL, asked(day_mi=50), csrf)
    assert started.status_code == 201, started.content
    assert set(started.json()) == {"id", "state"} and started.json()["state"] == "finding"
    one = f"{URL}/{started.json()['id']}"
    assert LongTrip.objects.get().plan["day_mi"] == 50

    read = client.get(one, **addr())
    assert read.status_code == 200 and "no-store" in read["Cache-Control"]
    assert (read.json()["names"], read.json()["waiting"]) == (["Home", "Bay"], False)
    early = client.get(f"{one}/route", **addr())
    assert (early.status_code, early.json()["code"]) == (409, "not_ready")

    found(started.json()["id"])
    nights = [{"point": [-76.0, 39.05], "name": "Camp"}]
    picked = send(client, "post", f"{one}/pick", {"way": 0, "nights": nights}, csrf)
    assert picked.status_code == 200, picked.content
    assert (picked.json()["state"], picked.json()["nights"]) == ("planning", nights)
    work()

    listed = client.get(URL, **addr()).json()["trips"]
    assert [trip["state"] for trip in listed] == ["done"]
    assert "line" not in listed[0]["ways"][0]
    route = client.get(f"{one}/route", **addr()).json()
    assert route["fixed"] is True and route["name"] == "Home to Bay"
    assert send(client, "post", "/api/me/routes", route, csrf).status_code == 201

    assert send(client, "delete", one, None, csrf).status_code == 204
    gone = client.get(one, **addr())
    assert (gone.status_code, gone.json()["code"]) == (404, "not_found")
    assert send(client, "delete", one, None, csrf).status_code == 404


@pytest.mark.parametrize(
    ("status", "code", "body"),
    [
        (400, "location_start", {"places": "location"}),
        (400, "location_start", {"places": ""}),
        (400, "location_end", {"places": "start"}),
        (400, "ride_type", {"plan": {"preset": "gravel"}}),
        (400, "two_points", {"plan": {"points": [list(START), [-76.0, 39.0], list(END)]}}),
        (400, "two_points", {"plan": {"loop": True}}),
        (400, "not_long", {"plan": {"points": [list(START), [-76.0, 39.0]]}}),
        (400, "too_long", {"plan": {"points": [[-81.8, 26.1], [-82.3, 27.3]]}}),
    ],
)
def test_a_trip_that_cannot_be_planned_says_why(settings, status, code, body):
    if code == "too_long":
        # No two places on one map are over the real limit.
        settings.LONG_TRIP_MAX_MI = 130
        body = {"plan": {"points": [list(START), [-74.4, 39.4]]}}
    client, _user, csrf = signed_in()
    refused = send(client, "post", URL, asked(**body), csrf)
    assert (refused.status_code, refused.json().get("code")) == (status, code), refused.content
    assert refused.json()["error"] and not LongTrip.objects.exists()


def test_every_refusal_has_its_words():
    import re
    from pathlib import Path

    from core.api import LONG_TRIP_REFUSALS

    raised = set(re.findall(r'Refused\(\s*"(\w+)"', Path(long_trips.__file__).read_text()))
    assert raised == set(LONG_TRIP_REFUSALS)


def test_a_pick_or_a_retry_that_cannot_be_done_says_why():
    client, mine, csrf = signed_in()
    key = send(client, "post", URL, asked(), csrf).json()["id"]

    def post(path, body):
        answer = send(client, "post", f"{URL}/{key}/{path}", body, csrf)
        return answer.status_code, answer.json()

    assert post("pick", {"way": 0})[1]["code"] == "not_ready"
    assert post("retry", {})[0] == 409
    found(key)
    assert post("pick", {"way": 1})[1]["code"] == "way"
    far = {"point": [-76.0, 39.9], "name": "Far"}
    near = {"point": [-76.0, 39.0], "name": "Near"}
    status, body = post("pick", {"way": 0, "nights": [near, far]})
    assert (status, body["code"], body["index"]) == (400, "nights", 1)
    assert "Night stop 2" in body["error"]
    status, body = post("pick", {"way": 0, "nights": [near] * 21})
    assert (status, body["code"]) == (400, "nights") and "index" not in body
    LongTrip.objects.filter(key=key).update(state="failed", error="router", cuts=[[0, -77, 39, 0]])
    assert post("retry", {})[1]["state"] == "planning"
    assert long_trips.listed(mine)[0]["error"] is None


def test_only_the_owner_signed_in_reaches_a_trip(monkeypatch):
    Planner(monkeypatch)
    _client, owner, _csrf = signed_in()
    key = planning(owner).key
    other, _user, csrf = signed_in()
    assert other.get(URL, **addr()).json()["trips"] == []
    for method, path, body in (
        ("get", "", None),
        ("get", "/route", None),
        ("post", "/pick", {"way": 0}),
        ("post", "/retry", {}),
        ("delete", "", None),
    ):
        url = f"{URL}/{key}{path}"
        answer = (
            other.get(url, **addr()) if method == "get" else send(other, method, url, body, csrf)
        )
        assert (answer.status_code, answer.json()["code"]) == (404, "not_found"), path
        nobody = Client().get(url, **addr()) if method == "get" else None
        if nobody is not None:
            assert (nobody.status_code, nobody.json()["code"]) == (401, "signed_out")
    assert send(other, "post", URL, asked(), None).json()["code"] == "csrf"
    assert LongTrip.objects.get().state == "planning"


def test_an_expired_trip_is_a_404():
    client, _user, csrf = signed_in()
    key = send(client, "post", URL, asked(), csrf).json()["id"]
    LongTrip.objects.update(expires_at=timezone.now() - timedelta(seconds=1))
    assert client.get(f"{URL}/{key}", **addr()).status_code == 404
    assert client.get(URL, **addr()).json()["trips"] == []


def at_once(*asks):
    """Each of `asks` on a thread and a database connection of its own."""

    def run(ask):
        try:
            return ask()
        finally:
            connection.close()

    with ThreadPoolExecutor(len(asks)) as pool:
        return [done.result() for done in [pool.submit(run, ask) for ask in asks]]


def test_two_asked_for_at_once_are_counted_one_after_the_other():
    client, mine, csrf = signed_in()
    send(client, "post", URL, asked(), csrf)
    clients = [signed_in(mine) for _ in range(3)]
    answers = at_once(*(lambda c=c, t=t: send(c, "post", URL, asked(), t) for c, _u, t in clients))
    assert sorted(a.status_code for a in answers) == [201, 429, 429]
    assert {a.json().get("code") for a in answers} == {None, "two_open"}
    assert LongTrip.objects.count() == 2


def test_two_picks_at_once_plan_one():
    client, mine, csrf = signed_in()
    key = send(client, "post", URL, asked(), csrf).json()["id"]
    found(key, ways=2)
    pairs = [(signed_in(mine), n) for n in (0, 1)]
    answers = at_once(
        *(
            lambda c=c, t=t, n=n: send(c, "post", f"{URL}/{key}/pick", {"way": n}, t)
            for (c, _u, t), n in pairs
        )
    )
    assert sorted(a.status_code for a in answers) == [200, 409]


def test_the_site_s_queue_and_the_hour_s_starts_are_limited(monkeypatch):
    client, mine, csrf = signed_in()
    monkeypatch.setattr(long_trips, "QUEUE_MAX", 0)
    full = send(client, "post", URL, asked(), csrf)
    assert (full.status_code, full.json()["code"]) == (503, "queue_full")
    monkeypatch.setattr(long_trips, "QUEUE_MAX", 10)
    for _ in range(ratelimit.LONG_TRIP_STARTS.requests):
        key = send(client, "post", URL, asked(), csrf).json()["id"]
        long_trips.cancel(mine, key)
    spent = send(client, "post", URL, asked(), csrf)
    assert (spent.status_code, spent.json()["code"]) == (429, "too_many")
    assert int(spent["Retry-After"]) > 0 and not LongTrip.objects.exists()


def test_reuse_answers_the_trip_already_there():
    client, _user, csrf = signed_in()
    first = send(client, "post", URL, asked(), csrf).json()["id"]
    assert send(client, "post", URL, asked(reuse=True), csrf).json()["id"] == first
    other = send(client, "post", URL, asked(reuse=True, plan={"stress": 80}), csrf).json()["id"]
    assert other != first


def test_an_assistant_s_test_trips_are_not_listed_and_take_no_place():
    client, mine, csrf = signed_in()
    hidden = [send(client, "post", URL, asked(test=True), csrf).json()["id"] for _ in range(2)]
    assert client.get(URL, **addr()).json()["trips"] == []
    assert client.get(f"{URL}/{hidden[0]}", **addr()).json()["test"] is True
    assert send(client, "post", URL, asked(test=True), csrf).json()["code"] == "two_open"
    assert send(client, "post", URL, asked(), csrf).status_code == 201
    assert len(long_trips.listed(mine)) == 1


def test_a_name_postgres_cannot_keep_is_cleaned():
    client, _user, csrf = signed_in()
    assert send(client, "post", URL, asked(names=["A\x00b", "C"]), csrf).status_code == 201
    assert LongTrip.objects.get().plan["names"] == ["A b", "C"]


def test_off_there_is_nothing_there_and_route_says_no_more_than_before(settings):
    client, mine, csrf = signed_in()
    key = send(client, "post", URL, asked(), csrf).json()["id"]
    body = {"points": [list(START), list(END)], "preset": "default"}

    def route():
        return send(Client(), "post", "/api/route", body, None)

    assert route().status_code == 400 and route().json()["code"] == "very_long"
    settings.LONG_TRIPS = False
    assert set(route().json()) == {"error"} and "too long" in route().json()["error"]
    for c in (client, Client()):
        for path in ("", f"/{key}", f"/{key}/route"):
            assert c.get(URL + path, **addr()).status_code == 404
    assert send(client, "post", URL, asked(), csrf).status_code == 404
    assert send(client, "post", f"{URL}/{key}/pick", {"way": 0}, csrf).status_code == 404
    assert send(client, "delete", f"{URL}/{key}", None, csrf).status_code == 404


# --- The connector -----------------------------------------------------------------------------

GLENMONT = "Glenmont Metro"
# Places only these tests' search knows.
PLACES = {"Bay": END, "Near": (-76.0, 39.0)}
ASK = {"start": GLENMONT, "end": "Bay"}


@pytest.fixture
def assistant(monkeypatch):
    point = MODULE.Server._point

    monkeypatch.setattr(
        MODULE.Server,
        "_point",
        lambda self, value, *rest: (
            PLACES[value]
            if isinstance(value, str) and value in PLACES
            else point(self, value, *rest)
        ),
    )
    mine, tokens, _ = tokens_for()

    def ask(tool, /, **arguments):
        answer = call(tokens["access_token"], tool, arguments)
        if answer["isError"]:
            return answer["content"][0]["text"]
        return answer["structuredContent"]

    ask.token, ask.user = tokens["access_token"], mine
    return ask


def whole_line():
    """From the trip's own start, which a station's entrance is."""
    return by(tuple(LongTrip.objects.get().plan["points"][0]), END)


TOWNS = [
    {"mile": 52.0, "point": [-76.0, 39.0], "name": "Chester"},
    {"mile": 90.0, "point": [-75.2, 39.0], "name": "Dover"},
]


def test_an_assistant_plans_a_trip_in_steps(assistant, monkeypatch):
    Planner(monkeypatch)
    camp = {
        "id": "a",
        "x": -76.01,
        "y": 39.02,
        "k": "h",
        "n": "Towpath Camp",
        "web": "https://c.org",
    }
    monkeypatch.setattr(MODULE, "load_campsites", lambda: [camp, {**camp, "y": 41.0}])
    one = assistant("plan_long_trip", **ASK, stress=80, miles_a_day=45)
    assert one["state"] == "finding" and one["retry_after_s"] == 60
    assert one["points_taken_as"][0]["asked"] == GLENMONT
    # The same call again is about the same trip, and nothing is planned before the ways are found.
    assert (
        assistant("plan_long_trip", **ASK, stress=80, miles_a_day=45)["trip_id"] == one["trip_id"]
    )
    assert assistant("pick_long_way", trip_id=one["trip_id"], way=1)["state"] == "finding"
    plan = LongTrip.objects.get().plan
    assert plan["names"] == [GLENMONT, "Bay"] and plan["day_mi"] == 45 and plan["always_pick"]
    assert plan["dials"] == {"stress": 80}

    found(one["trip_id"], whole_line(), ways=2, named_for="trail", name="South Trail", towns=TOWNS)
    ways = assistant("plan_long_trip", **ASK, stress=80, miles_a_day=45)
    assert "retry_after_s" not in ways and [w["way"] for w in ways["ways"]] == [1, 2]
    first = ways["ways"][0]
    assert first["name"] == "By the South Trail" and first["busy_roads"] == "1.0 mi (1.6 km)"
    assert " mi (" in first["distance"] and " ft (" in first["climb"] and first["ferries"] == 0
    assert [(t["name"], "campsites" in t) for t in first["towns"]] == [
        ("Chester", True),
        ("Dover", False),
    ]
    site = first["towns"][0]["campsites"]
    assert [(s["name"], s["kind"], s["web"]) for s in site] == [
        ("Towpath Camp", "hiker-biker", "https://c.org")
    ]
    assert "OpenStreetMap" in ways["credit"]

    nights = [{"name": "chester"}, {"name": "Motel", "lon_lat": [-75.2, 39.01]}]
    pick = {"trip_id": one["trip_id"], "way": 2, "nights": nights}
    assert "give lon_lat" in assistant("pick_long_way", **{**pick, "nights": [{"name": "Nowhere"}]})
    picked = assistant("pick_long_way", **pick)
    assert picked["state"] == "planning" and picked["retry_after_s"] >= 30
    assert LongTrip.objects.get().nights[0]["point"] == [-76.0, 39.0]
    assert "already planned by way 2" in assistant("pick_long_way", **{**pick, "way": 1})
    work()

    done = assistant("pick_long_way", **pick)
    assert done["state"] == "done" and done["nights"] == ["chester", "Motel"]
    assert "not checked" in done["notes"][0]
    # Asked again it is the same draft and the same link.
    again = assistant("plan_long_trip", trip_id=one["trip_id"])
    assert (again["draft_id"], again["link"]) == (done["draft_id"], done["link"])
    assert ConnectorDraft.objects.count() == SharedRoute.objects.count() == 1
    shared = Client().get(f"/api/shared-routes/{done['link'].rsplit('route=', 1)[1]}", **addr())
    assert shared.status_code == 200 and len(shared.json()["inputs"]["points"]) == 4
    # Kept by the draft's own tools; saved, it is its exact line.
    assert assistant("route_segments", draft_id=done["draft_id"])["segments"]
    noted = assistant(
        "route_notes",
        draft_id=done["draft_id"],
        notes=[{"kind": "caution", "text": "Busy bridge", "at_mile": 20}],
    )
    assistant("save_route", draft_id=noted["draft_id"], name="Coast")
    assert SavedRoute.objects.get().fixed is True


def test_an_assistant_s_two_nights_in_one_town_are_one_stop(assistant):
    key = assistant("plan_long_trip", **ASK)["trip_id"]
    found(key, whole_line(), towns=TOWNS)
    pick = {"trip_id": key, "way": 1, "nights": [{"name": "Chester"}, {"name": "Chester"}]}
    for _ in range(2):  # the same call again is about the same trip
        assert assistant("pick_long_way", **pick)["state"] == "planning"
    assert [night["name"] for night in LongTrip.objects.get().nights] == ["Chester"]


def test_a_finished_trip_over_a_link_s_usual_size_still_has_its_link(assistant, monkeypatch):
    from core import shared_routes

    Planner(monkeypatch)
    trip = planning(assistant.user)
    work()
    monkeypatch.setattr(shared_routes, "MAX_BYTES", 100)
    assert "link" in assistant("plan_long_trip", trip_id=trip.key)


@pytest.fixture
def drafted(assistant, monkeypatch):
    """A finished trip an assistant made a draft of: its key and the draft as it was given."""
    Planner(monkeypatch)
    trip = planning(assistant.user)
    work()
    return trip.key, assistant("plan_long_trip", trip_id=trip.key)


def test_a_finished_trip_with_a_draft_is_one_row_in_load_route(assistant, drafted):
    key, draft = drafted
    browser, _user, _csrf = signed_in(assistant.user)

    def rows():
        trips = browser.get(URL, **addr()).json()["trips"]
        drafts = browser.get("/api/me/drafts", **addr()).json()["drafts"]
        return [t["id"] for t in trips if not t.get("drafted")], len(drafts)

    assert rows() == ([], 1)
    # The card still finds the trip by its id.
    assert [t["id"] for t in browser.get(URL, **addr()).json()["trips"]] == [key]
    assistant("archive_draft", draft_id=draft["draft_id"])
    assert rows() == ([key], 0)


def test_cancelling_a_trip_deletes_its_draft_revisions_and_link(assistant, drafted):
    key, draft = drafted
    note = {"kind": "caution", "text": "Busy bridge", "at_mile": 20}
    assistant("route_notes", draft_id=draft["draft_id"], notes=[note])
    assert ConnectorDraft.objects.count() == 2
    assert assistant("cancel_long_trip", trip_id=key)["cancelled"] is True
    assert not ConnectorDraft.objects.exists() and not SharedRoute.objects.exists()


def test_deleting_the_draft_in_load_route_deletes_its_trip(assistant, drafted):
    browser, _user, csrf = signed_in(assistant.user)
    row = browser.get("/api/me/drafts", **addr()).json()["drafts"][0]
    done = send(browser, "delete", f"/api/me/drafts/{row['id']}", None, csrf)
    assert done.status_code == 200
    assert not LongTrip.objects.exists() and not ConnectorDraft.objects.exists()


def test_the_page_knows_whether_trips_are_planned_from_what_it_asks_anyway(settings):
    assert Client().get("/api/me", **addr()).json()["long_trips"] is True
    settings.LONG_TRIPS = False
    assert Client().get("/api/me", **addr()).json()["long_trips"] is False


def test_a_test_trip_and_its_draft_stay_out_of_load_route(assistant, monkeypatch):
    Planner(monkeypatch)
    key = assistant("plan_long_trip", **ASK, test=True)["trip_id"]
    found(key, whole_line())
    assistant("pick_long_way", trip_id=key, way=1)
    work()
    assert assistant("pick_long_way", trip_id=key, way=1)["draft_id"]
    browser, _user, _csrf = signed_in(assistant.user)
    assert browser.get(URL, **addr()).json()["trips"] == []
    assert browser.get("/api/me/drafts", **addr()).json()["drafts"] == []
    assert assistant("cancel_long_trip", trip_id=key) == {"trip_id": key, "cancelled": True}
    assert not LongTrip.objects.exists()
    assert "gone" in assistant("cancel_long_trip", trip_id=key)


def test_a_trip_that_stopped_is_tried_again_only_when_asked(assistant):
    key = assistant("plan_long_trip", **ASK)["trip_id"]
    LongTrip.objects.update(state="failed", error="router")
    stopped = assistant("plan_long_trip", **ASK)
    assert stopped["trip_id"] == key and "did not answer" in stopped["stopped"]
    assert "retry_after_s" not in stopped
    assert assistant("plan_long_trip", trip_id=key, again=True)["state"] == "finding"
    assert "stopped" in assistant("plan_long_trip", trip_id=key, again=True)


def test_an_assistant_never_starts_or_ends_at_coordinates(assistant):
    for at in ([-77.05, 39.06], "39.06, -77.05", "39.06° N 77.05° W"):
        for which in ("start", "end"):
            said = assistant("plan_long_trip", **{**ASK, which: at})
            assert "never starts or ends at the rider's location" in said
            assert said.startswith(f"{which} is a place name")
    assert "missing argument 'start'" in assistant("plan_long_trip", end="Bay")
    assert not LongTrip.objects.exists()


def test_refusals_say_what_to_do(assistant):
    near = {"start": GLENMONT, "end": "Near"}
    assert "Use plan_route" in assistant("plan_long_trip", **near)
    assert "trailmaxxing" in assistant("plan_long_trip", **ASK, preset="gravel")
    assert "plan_long_trip" in assistant("plan_route", points=[GLENMONT, list(END)])
    assistant("plan_long_trip", **ASK)
    assistant("plan_long_trip", **ASK, stress=80)
    assert "cancel_long_trip" in assistant("plan_long_trip", **ASK, stress=90)
    other = planning(make_user())
    assert "gone" in assistant("pick_long_way", trip_id=other.key, way=1)


def test_the_tools_and_their_words_are_there_only_when_the_site_plans_them(assistant, settings):
    names = MODULE.LONG_TRIP_NAMES

    def offered():
        listed = mcp(assistant.token, "tools/list").json()["result"]["tools"]
        said = mcp(assistant.token, "initialize").json()["result"]["instructions"]
        return names & {tool["name"] for tool in listed}, "plan_long_trip" in said

    assert offered() == (names, True)
    settings.LONG_TRIPS = False
    assert offered() == (set(), False)
    gone = mcp(assistant.token, "tools/call", {"name": "plan_long_trip", "arguments": ASK})
    assert gone.json()["error"]["code"] == -32602
    # On a rider's own computer nobody is signed in: never offered.
    assert not names & {tool["name"] for tool in MODULE.Server().tools()}


def test_the_ride_types_offered_are_the_ones_the_site_plans():
    from core import long_ways, presets

    planned = {name for name in presets.PRESETS if long_ways.rides(name, DIALS)}
    assert planned == set(MODULE.LONG_TRIP_PRESETS)


def test_the_map_s_own_campsites_are_read():
    near = MODULE.campsites_near((-77.86, 39.5159))
    assert near and near[0]["name"] == "Opequon Junction" and near[0]["kind"] == "hiker-biker"
    assert len(near) <= MODULE.CAMPSITES_A_TOWN
