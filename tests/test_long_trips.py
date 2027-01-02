"""Very long trips planned in the background (`core.long_trips`): what the site asks of them, and
the runner. The whole flow runs over the fake router of tests/test_long_ways.py; the runner's
trouble over a planner that answers what each test says."""

from __future__ import annotations

import dataclasses
import io
import logging
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

import pytest
from django.db import connection
from django.utils import timezone
from test_accounts import addr, make_user, send, signed_in
from test_long_trip_join import stretch
from test_long_ways import (  # noqa: F401 - fixtures, used by name
    END,
    NORTH,
    START,
    answer,
    atlas,
    by,
    corridors,
    metres,
    no_closures,
    way,
)
from test_route_api import router, segments  # noqa: F401 - fixtures, used by name

from config import procrastinate
from core import account_deletion, geocode, long_trips, long_ways, ratelimit, routing
from core.long_trips import Refused, Runner
from core.models import LongTrip, LongTripStretch, ValhallaUpstream
from routemaker.geo import haversine_lonlat as metres_between

pytestmark = pytest.mark.django_db(transaction=True)
DIALS = routing.Dials()
LINE = by(START, END)


@pytest.fixture(autouse=True)
def quick(settings, monkeypatch):
    """The feature on, no closures read, and no wait longer than a moment."""
    settings.LONG_TRIPS = True
    monkeypatch.setattr(long_trips, "WAIT_STEP_S", 0.01)
    monkeypatch.setattr(long_trips, "SLOT_GAP_S", 0.0)
    monkeypatch.setattr(long_trips, "AWAY_FIRST_S", 0.01)
    monkeypatch.setattr(long_trips, "BEAT_S", 0.0)
    monkeypatch.setattr(long_trips, "_memory_free", lambda: True)
    monkeypatch.setattr(geocode, "towns_near", lambda *args, **kwargs: [])


@pytest.fixture
def user():
    return make_user()


@pytest.fixture(autouse=True)
def locks_let_go(monkeypatch):
    """Each runner made lets its lock go at the end, however its test ended."""
    made = []
    init = Runner.__init__

    def kept(self, *args) -> None:
        init(self, *args)
        made.append(self)

    monkeypatch.setattr(Runner, "__init__", kept)
    yield
    for runner in made:
        runner._lock.close()


def start(user, **fields) -> str:
    asked = {"picked_start": True, "picked_end": True, **fields}
    return long_trips.create(user, [START, END], ["Home", "Bay"], "default", DIALS, **asked)["id"]


def planning(user, nights=(), **fields) -> LongTrip:
    """A trip whose way is picked, on a straight line of 134 miles: five stretches."""
    key = start(user)
    one = {
        **dataclasses.asdict(way(LINE)),
        "stress_m": {"1": 0.0, "2": 0.0, "3": 0.0, "4": 0.0, "5": 0.0},
        **fields,
    }
    LongTrip.objects.filter(key=key).update(state="pick", ways=[one])
    long_trips.pick(user, key, 0, nights)
    return LongTrip.objects.get(key=key)


class Planner:
    """Stands in for `routing.plan_onward`: a straight answer between two cuts, `says` first."""

    def __init__(self, monkeypatch, says=None, rates=None) -> None:
        """`rates`, where stretches are to be compared: the (total, LTS 4, LTS 3 and over) of each
        searched line, of the router's own and of the picked way's, or what says them of a line."""
        self.made: dict[tuple, bool] = {}
        self.calls: list[tuple] = []
        self.dials: list[routing.Dials] = []
        self.says = says
        monkeypatch.setattr(routing, "plan_onward", self)

        def rate_line(line, _preset, _dials):
            routing.check_cancel()
            if rates is None:
                return None
            quick = self.made.get(tuple(map(tuple, line)))
            said = rates(line) if callable(rates) else rates[2 if quick is None else quick]
            return long_ways.Rating(*map(float, said))

        monkeypatch.setattr(long_ways, "rate_line", rate_line)

    def __call__(self, points, preset, dials=None, quick=False, candidates=True, **_):
        routing.check_cancel()
        self.calls.append((round(points[0][0], 1), quick))
        self.dials.append(dials)
        line = by(tuple(points[0]), tuple(points[1]))
        said = self.says(len(self.calls), points, quick) if self.says else None
        if isinstance(said, Exception):
            raise said
        self.made[tuple(said or line)] = quick
        return planned(said or line, quick)


def planned(line, quick=False, busy_m=0.0) -> dict:
    """The planner's answer along `line`."""
    long = metres(line)
    one = stretch("kenyon-warder")
    step = {**one["description"][0], "from_m": 0, "to_m": round(long), "street": "Long Road"}
    step["text"] = "0.0 to 9.9 mi (0.0 to 9.9 km): Long Road, low stress (LTS 1)."
    return {
        **one,
        "geometry": {"type": "LineString", "coordinates": [list(p) for p in line]},
        "distance_m": long,
        "stress_m": {**one["stress_m"], "1": long - busy_m, "3": busy_m, "4": 0.0},
        "stress_spans": [{**one["stress_spans"][0], "from_m": 0, "to_m": round(long)}],
        "description": [step],
        "description_overview": [step],
        "leg_ends": [len(line) - 1],
        "provisional": quick,
    }


def work(turns=20) -> None:
    """The runner, until there is nothing to do."""
    runner = Runner()
    try:
        for _ in range(turns):
            if not runner.turn():
                return
        raise AssertionError("the runner never finished")
    finally:
        runner._lock.close()


def stretches(trip) -> list[tuple[int, bool]]:
    return list(trip.stretches.order_by("n").values_list("n", "plain"))


# --- What the site asks ------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("code", "fields"),
    [
        ("location_start", {"picked_start": False}),
        ("location_end", {"picked_end": False}),
        ("two_points", {"points": [START, (-76, 39), END]}),
        ("ride_type", {"preset": "gravel"}),
        ("not_long", {"points": [START, (-75.0, 39.0)]}),
        ("too_long", {"points": [START, (-105.0, 39.0)]}),
    ],
)
def test_a_trip_that_cannot_be_planned_is_refused(user, code, fields):
    asked = {"points": [START, END], "preset": "default", **fields}
    with pytest.raises(Refused) as refused:
        long_trips.create(
            user,
            asked["points"],
            ["A", "B"],
            asked["preset"],
            DIALS,
            picked_start=asked.get("picked_start", True),
            picked_end=asked.get("picked_end", True),
        )
    assert refused.value.code == code
    assert not LongTrip.objects.exists()


def test_two_open_trips_an_account_and_ten_waiting_on_the_site(user):
    start(user)
    key = start(user)
    with pytest.raises(Refused, match="two_open"):
        start(user)
    long_trips.cancel(user, key)
    for _ in range(4):
        other = make_user()
        start(other)
        start(other)
    start(user)
    with pytest.raises(Refused, match="queue_full"):
        start(make_user())


def test_ten_trips_are_kept_the_oldest_going_first(user, monkeypatch):
    # More starts than an hour takes.
    monkeypatch.setattr(
        ratelimit, "LONG_TRIP_STARTS", ratelimit.Limit("long-trip", requests=99, window_s=3600)
    )
    for _ in range(11):
        key = start(user)
        LongTrip.objects.filter(key=key).update(state="done")
    newest = [trip["id"] for trip in long_trips.listed(user)]
    assert len(newest) <= 10 and newest[0] == key


def test_another_account_finds_nothing(user):
    trip = planning(user)
    other = make_user()
    assert long_trips.listed(other) == []
    assert long_trips.get(other, trip.key) is None
    assert long_trips.cancel(other, trip.key) is False
    for ask in (
        lambda: long_trips.pick(other, trip.key, 0),
        lambda: long_trips.retry(other, trip.key),
        lambda: long_trips.route(other, trip.key),
    ):
        with pytest.raises(Refused, match="not_found"):
            ask()
    assert LongTrip.objects.get().state == "planning"


def test_an_expired_trip_is_gone_and_deleted(user):
    key = start(user)
    LongTrip.objects.update(expires_at=timezone.now() - timedelta(seconds=1))
    assert long_trips.get(user, key) is None
    with pytest.raises(Refused, match="not_found"):
        long_trips.route(user, key)
    assert Runner().turn() is False
    assert not LongTrip.objects.exists()


def test_the_worker_deletes_expired_trips_without_the_routing_code(user, monkeypatch):
    start(user)
    # An import of it fails, as the small worker has no room for it.
    monkeypatch.setitem(sys.modules, "core.long_trips", None)
    LongTrip.objects.update(expires_at=timezone.now() - timedelta(seconds=1))
    procrastinate.degraded_guild_sweep(0)
    assert not LongTrip.objects.exists()


def test_deleting_the_account_deletes_its_trips(user):
    planning(user)
    account_deletion.delete_account(user)
    assert not LongTrip.objects.exists()


def test_nights_are_cuts_and_a_far_one_is_refused(user):
    nights = [{"point": [-76.0, 39.05], "name": "Camp"}, {"point": [-75.2, 39.0], "name": ""}]
    trip = planning(user, nights)
    assert [cut[1:] for cut in trip.cuts if cut[3] is not None] == [
        [-76.0, 39.05, 0],
        [-75.2, 39.0, 1],
    ]
    LongTrip.objects.update(state="pick")
    for bad, index in (([{"point": [-76.0, 39.9]}], 0), ([nights[1], nights[0]], 1)):
        with pytest.raises(Refused) as refused:
            long_trips.pick(user, trip.key, 0, bad)
        assert (refused.value.code, refused.value.index) == ("nights", index)
    with pytest.raises(Refused, match="way"):
        long_trips.pick(user, trip.key, 1)


def test_nights_running_at_one_place_are_one_stop(user, monkeypatch):
    Planner(monkeypatch)
    camp, by_it = [-76.0, 39.0], [-76.0, 39.0005]
    town = {"point": [-75.2, 39.0], "name": "To\0wn"}
    trip = planning(user, [{"point": camp}, {"point": by_it, "name": "Ca\0mp"}, town])
    assert trip.nights == [{"point": camp, "name": "Ca mp"}, {**town, "name": "To wn"}]
    work()
    route = long_trips.route(user, trip.key)
    assert len(route["inputs"]["points"]) - 1 == len(route["answer"]["leg_ends"]) == 3
    # A refusal names the night as it was asked for.
    LongTrip.objects.update(state="pick")
    with pytest.raises(Refused) as refused:
        nights = [{"point": camp}, {"point": by_it}, {"point": [-75.5, 39.9]}]
        long_trips.pick(user, trip.key, 0, nights)
    assert refused.value.index == 2


def test_a_ways_ferries_are_marked_at_their_middle():
    crossing = [[10_000.0, 12_000.0]]
    ((lon, lat),) = long_trips._boats(dataclasses.asdict(way(NORTH, boats=crossing)))
    along_m = metres_between(NORTH[0], (lon, lat))
    assert 9_000 < along_m < 12_000
    assert long_trips._boats(dataclasses.asdict(way(NORTH))) == []


# --- The whole flow ----------------------------------------------------------------------------


def corridor_router():
    """The atlas, and between two cuts the north road."""
    fake = atlas()
    whole = fake.answers["route"]
    fake.sent = []

    def route(payload):
        ends = [(p["lon"], p["lat"]) for p in payload["locations"]]
        if START in ends and END in ends:
            return whole(payload)
        fake.sent.append(payload)
        inside = [p for p in NORTH if ends[0][0] < p[0] < ends[-1][0]]
        return answer([ends[0], *inside, ends[-1]])

    fake.answers["route"] = route
    return fake


@pytest.mark.usefixtures("corridors", "no_closures")
def test_a_trip_from_start_to_my_routes(router):  # noqa: F811
    client, user, csrf = signed_in()
    router(corridor_router())
    key = start(user)
    work()
    said = long_trips.get(user, key)
    assert said["state"] == "pick" and len(said["ways"]) == 3
    north = next(w["n"] for w in said["ways"] if routing.decode_polyline6(w["line"]) == NORTH)
    assert all("line" not in w for w in long_trips.listed(user)[0]["ways"])

    said = long_trips.pick(user, key, north, [{"point": [-75.5, 39.35], "name": "Camp"}])
    assert (said["state"], said["done"], said["waiting"]) == ("planning", 0, False)
    with pytest.raises(Refused, match="not_ready"):
        long_trips.route(user, key)
    work()

    said = long_trips.get(user, key)
    assert said["state"] == "done", said["error"]
    assert said["done"] == said["of"] >= 5
    assert said["totals"]["distance_m"] == pytest.approx(metres(NORTH), rel=0.01)
    assert not LongTripStretch.objects.exists()

    route = long_trips.route(user, key)
    assert route["fixed"] is True and route["name"] == "Home to Bay"
    assert len(route["inputs"]["points"]) == 3 and "sn=1%3ACamp" in route["inputs"]["hash"]
    line = route["line"]
    assert metres_between(line[0], START) < 20 and metres_between(line[-1], END) < 20
    assert len(route["answer"]["leg_ends"]) == 2
    saved = send(client, "post", "/api/me/routes", route, csrf)
    assert saved.status_code in (200, 201), saved.content[:300]
    kept = client.get(f"/api/me/routes/{saved.json()['id']}", **addr()).json()
    assert kept["fixed"] is True and kept["line"] == line
    assert kept["distance_m"] == route["distance_m"]


@pytest.mark.usefixtures("corridors", "no_closures")
def test_one_way_is_planned_without_a_pick_unless_the_caller_wants_it(router):  # noqa: F811
    for always, state in ((False, "planning"), (True, "pick")):
        fake = atlas()
        fake.answers["route"] = answer(by(START, END))
        router(fake)
        user = make_user()
        key = start(user, always_pick=always)
        runner = Runner()
        runner.turn()
        runner._lock.close()
        assert long_trips.get(user, key)["state"] == state
        long_trips.cancel(user, key)


# --- The runner --------------------------------------------------------------------------------


def test_a_stretch_is_planned_from_its_cuts_as_they_are(user, monkeypatch):
    planner = Planner(monkeypatch)
    trip = planning(user, [{"point": [-75.9, 39.0], "name": ""}])
    work()
    assert [x for x, _ in planner.calls] == [round(cut[1], 1) for cut in trip.cuts[:-1]]
    for dials, cut in zip(planner.dials, trip.cuts, strict=False):
        assert dials.exact == (0, 1) and dials.when == "weekday_offpeak" and not dials.trail_touch
        # Setting off as the line runs, due east, but free at a night stop.
        east = None if cut[3] is not None else pytest.approx(90, abs=1)
        assert dials.heading == east
    assert long_trips.route(user, trip.key)["answer"]["description"][0]["street"] == "Long Road"


def test_a_runner_that_dies_goes_on_from_the_next_stretch(user, monkeypatch):
    class Killed(BaseException):
        pass

    planner = Planner(monkeypatch)
    trip = planning(user)
    runner = Runner()
    for _ in range(3):
        runner.turn()
    planner.says = lambda *_: (_ for _ in ()).throw(Killed())
    with pytest.raises(Killed):
        runner.turn()
    runner._lock.close()
    assert stretches(trip) == [(0, False), (1, False), (2, False)]
    planner.says, before = None, len(planner.calls)
    work()
    assert len(planner.calls) - before == len(trip.cuts) - 1 - 3
    assert LongTrip.objects.get().state == "done"


def test_a_stretch_that_kills_the_runner_each_time_stops_the_trip(user, monkeypatch):
    class Killed(BaseException):
        pass

    Planner(monkeypatch, lambda *_: (_ for _ in ()).throw(Killed()))
    trip = planning(user)
    for _ in range(long_trips.TRIES):
        runner = Runner()
        with pytest.raises(Killed):
            runner.turn()
        runner._lock.close()
    work()
    assert long_trips.get(user, trip.key)["error"] == "stopped"
    long_trips.retry(user, trip.key)
    assert LongTrip.objects.get().state == "planning"


def test_a_search_cut_short_is_not_asked_again_but_by_the_rider(user, monkeypatch):
    class Killed(BaseException):
        pass

    asked = []

    def finding(*args, searching, **kwargs):
        searching("own")
        asked.append(1)
        raise Killed

    monkeypatch.setattr(long_ways, "find_ways", finding)
    key = start(user)
    runner = Runner()
    with pytest.raises(Killed):
        runner.turn()
    runner._lock.close()
    work()
    said = long_trips.get(user, key)
    assert (said["state"], said["error"], len(asked)) == ("failed", "stopped", 1)
    assert long_trips.retry(user, key)["state"] == "finding"


def test_a_new_map_plans_every_stretch_again(user, monkeypatch):
    planner = Planner(monkeypatch)
    ValhallaUpstream.objects.update_or_create(variant="standard", defaults={"build_id": "one"})
    trip = planning(user)
    runner = Runner()
    for _ in range(3):
        runner.turn()
    runner._lock.close()
    ValhallaUpstream.objects.filter(variant="standard").update(build_id="two")
    planner.calls.clear()
    work()
    assert len(planner.calls) == len(trip.cuts) - 1
    done = LongTrip.objects.get()
    assert (done.state, done.build, done.cuts) == ("done", "two", trip.cuts)


def test_a_cancel_in_the_middle_ends_at_the_next_router_call(user, monkeypatch):
    def cancelled(call, *_):
        if call == 2:
            long_trips.cancel(user, trip.key)
            routing.check_cancel()

    planner = Planner(monkeypatch, cancelled)
    trip = planning(user)
    work()
    assert len(planner.calls) == 2
    assert not LongTrip.objects.exists() and not LongTripStretch.objects.exists()


def test_told_to_stop_it_ends_at_the_next_router_call_and_keeps_the_trip(user, monkeypatch):
    stop = threading.Event()

    def stopped(call, *_):
        if call == 2:
            stop.set()
            routing.check_cancel()

    Planner(monkeypatch, stopped)
    trip = planning(user)
    Runner(stop).run()
    trip.refresh_from_db()
    assert trip.state == "planning" and stretches(trip) == [(0, False)]
    assert trip.asked == ["stretch 0"], "an orderly stop is no failed try"


def watching(trip) -> long_trips.Watch:
    return long_trips.Watch(trip, threading.Event(), routing.Pause())


def test_it_waits_for_a_riders_plan_and_then_goes_on(user, monkeypatch):
    trip = planning(user)
    watch = watching(trip)
    left = [4]

    def riders(own_long=False):
        left[0] -= 1
        if left[0] == 1:
            assert long_trips.get(user, trip.key)["paused"] is True
        return left[0] > 0

    monkeypatch.setattr(ratelimit, "riders_planning", riders)
    watch.check()
    assert left[0] == 0
    assert watch.pause.stopped_s > 0, "the search's clock stood still"
    assert long_trips.get(user, trip.key)["paused"] is False


def test_after_half_a_minute_one_call_goes_through(user, monkeypatch):
    trip = planning(user)
    watch = watching(trip)
    monkeypatch.setattr(ratelimit, "riders_planning", lambda own_long=False: True)
    now = [1000.0]
    monkeypatch.setattr(time, "monotonic", lambda: now[0])
    monkeypatch.setattr(watch.stop, "wait", lambda s: now.__setitem__(0, now[0] + 1))
    for _ in range(2):
        before = now[0]
        watch.check()
        assert now[0] - before == long_trips.GIVE_WAY_S


def test_what_counts_as_a_riders_plan(settings):
    settings.ROUTING_CONCURRENCY = 3
    # On a connection of its own, as another process's is: a session's own locks count as one.
    with ThreadPoolExecutor(1) as other:
        taken = other.submit(
            ratelimit.take_background, ratelimit.CALMER_LATER_IN_FLIGHT, ratelimit.SITE_WIDE
        ).result()
        try:
            assert taken and not ratelimit.riders_planning()
            plan = ratelimit.take_background(ratelimit.ROUTING_IN_FLIGHT, 7)
            assert plan and ratelimit.riders_planning()
            ratelimit.release(plan)
        finally:
            other.submit(lambda: connection.close()).result()
    far = ratelimit.take_background(ratelimit.LONG_ROUTING_IN_FLIGHT, ratelimit.SITE_WIDE)
    assert ratelimit.riders_planning() and not ratelimit.riders_planning(own_long=True)
    ratelimit.release(far)


def test_one_runner_of_two_works(user, monkeypatch):
    Planner(monkeypatch)
    trip = planning(user)
    one, two = Runner(), Runner()
    assert one.turn() is True
    assert two.turn() is False
    assert len(stretches(trip)) == 1
    one._lock.close()
    assert two.turn() is True
    two._lock.close()


def test_off_it_plans_nothing(user, settings):
    start(user)
    settings.LONG_TRIPS = False
    assert Runner().turn() is False
    assert LongTrip.objects.get().state == "finding"


def test_a_router_away_is_asked_again_then_the_trip_stops_with_its_stretches(user, monkeypatch):
    def away(call, *_):
        return routing.RouterUnavailable("gone") if call in (2, 3) else None

    planner = Planner(monkeypatch, away)
    trip = planning(user)
    work()
    assert LongTrip.objects.get().state == "done"
    assert len(planner.calls) == len(trip.cuts) - 1 + 2
    long_trips.cancel(user, trip.key)

    trip = planning(user)
    planner.says = lambda call, *_: None if call == 1 else routing.RouterUnavailable("gone")
    planner.calls.clear()
    monkeypatch.setattr(long_trips, "AWAY_S", 0.05)
    work()
    said = long_trips.get(user, trip.key)
    assert (said["state"], said["error"], said["done"]) == ("failed", "router", 1)
    planner.says = None
    assert long_trips.retry(user, trip.key)["done"] == 1
    work()
    assert LongTrip.objects.get().state == "done"


def test_a_stretch_out_of_time_takes_the_routers_own_way(user, monkeypatch):
    def slow(_call, points, quick):
        if points[0][0] > -76.0 and not quick:
            return routing.DeadlineExceeded("slow")

    Planner(monkeypatch, slow)
    trip = planning(user)
    work()
    plain = sum(cut[1] > -76.0 for cut in trip.cuts[:-1])
    assert 0 < plain < len(trip.cuts) - 1
    assert long_trips.get(user, trip.key)["totals"]["plain"] == plain


def test_a_cut_nothing_leads_from_is_dropped(user, monkeypatch):
    trip = planning(user)
    bad = trip.cuts[2][1:3]
    planner = Planner(
        monkeypatch, lambda _call, points, _quick: routing.NoRoute("x") if bad in points else None
    )
    work()
    done = LongTrip.objects.get()
    assert done.state == "done" and len(done.cuts) == len(trip.cuts) - 1
    assert bad not in [cut[1:3] for cut in done.cuts]
    # One that leads nowhere at all stops the trip, and a night stop is never dropped.
    long_trips.cancel(user, trip.key)
    trip = planning(user, [{"point": [-75.75, 39.0], "name": ""}])
    planner.says = lambda _c, points, _q: routing.NoRoute("x") if [-75.75, 39.0] in points else None
    work()
    assert long_trips.get(user, trip.key)["error"] == "stretch"


# --- The picked way's own version ---------------------------------------------------------------


PICKED = (100_000, 100, 10_000)


def north_or_south(_call, points, quick):
    return round_by(points, -0.01 if quick else 0.01)


@pytest.mark.parametrize(
    ("searched", "own", "stays", "asks"),
    [
        # Better by the total, and by no more busy road than the limits: 50 m of LTS 4, and a
        # tenth and half a mile of LTS 3 and over.
        ((99_000, 150, 11_800), (100_000, 100, 10_000), True, False),
        # The same road read twice.
        ((100_020, 100, 10_000), (100_000, 100, 10_000), True, False),
        ((101_000, 100, 10_000), (100_000, 100, 10_000), False, True),
        ((90_000, 151, 10_000), (100_000, 100, 10_000), False, True),
        ((90_000, 100, 11_900), (100_000, 100, 10_000), False, True),
        # The router's own way, asked for, is worse than the picked way's line was.
        ((101_000, 100, 10_000), (105_000, 100, 10_000), True, True),
        # It strays onto busier road than the rider picked, and the searched one does not.
        ((101_000, 100, 10_000), (95_000, 400, 10_000), True, True),
        ((90_000, 300, 10_000), (95_000, 400, 10_000), True, True),
        # Both do.
        ((96_000, 300, 10_000), (95_000, 400, 10_000), False, True),
    ],
)
def test_a_stretch_the_search_made_worse_is_kept_as_picked(
    user, monkeypatch, searched, own, stays, asks
):
    planner = Planner(monkeypatch, north_or_south, (searched, own, PICKED))
    trip = planning(user)
    kept = []
    finish = long_trips._finish
    monkeypatch.setattr(
        long_trips,
        "_finish",
        lambda trip: kept.extend(trip.stretches.values_list("kept", "plain")) or finish(trip),
    )
    work()
    count = len(trip.cuts) - 1
    assert kept == [(not stays, False)] * count
    # One plan more where the searched one fails, and none where it does not.
    assert len(planner.calls) == count * (1 + asks)
    said = long_trips.get(user, trip.key)
    assert said["state"] == "done"
    assert said["totals"]["plain"] == 0, "it was searched"


def test_a_night_off_the_way_is_held_to_the_routers_way_to_it(user, monkeypatch):
    """The picked way's line leaves out the ride to the night stop, so beside one the two that go
    there are held to each other alone."""
    searched, own = (119_000, 100, 10_000), (115_000, 400, 10_000)
    Planner(monkeypatch, north_or_south, (searched, own, PICKED))
    trip = planning(user, [{"point": [-75.75, 39.1], "name": "Camp"}])
    runner = Runner()
    for _ in trip.cuts[1:]:
        runner.turn()
    runner._lock.close()
    night = next(n for n, cut in enumerate(trip.cuts) if cut[3] is not None)
    assert list(trip.stretches.filter(kept=True).values_list("n", flat=True).order_by("n")) == [
        night - 1,
        night,
    ]


def test_the_picked_way_is_asked_for_at_the_slider_that_found_it(user, monkeypatch):
    worse = ((101_000, 100, 10_000), PICKED, PICKED)
    planner = Planner(monkeypatch, north_or_south, worse)
    trip = planning(user, key="dial 40")
    work()
    asked = [
        (quick, one.stress) for (_x, quick), one in zip(planner.calls, planner.dials, strict=True)
    ]
    assert set(asked) == {(False, None), (True, 40)}
    answered = long_trips.route(user, trip.key)["answer"]
    assert answered["dials"]["stress"] == long_ways._sliders("default", DIALS)[0]


def test_a_trip_stopped_while_a_stretch_is_compared_plans_that_one_again(user, monkeypatch):
    runner = Runner()

    def says(_call, points, quick):
        if quick and len(planner.calls) == 4:
            runner.stop.set()
            routing.check_cancel()
        return north_or_south(_call, points, quick)

    planner = Planner(monkeypatch, says, ((101_000, 100, 10_000), PICKED, PICKED))
    trip = planning(user)
    runner.turn()
    runner.turn()
    runner._lock.close()
    trip.refresh_from_db()
    assert trip.state == "planning" and trip.asked.count("stretch 1") == 0
    assert stretches(trip) == [(0, False)]
    work()
    assert LongTrip.objects.get().state == "done"


def test_a_trip_cancelled_while_a_stretch_is_compared_is_gone(user, monkeypatch):
    def rates(line):
        long_trips.cancel(user, trip.key)
        routing.check_cancel()

    Planner(monkeypatch, rates=rates)
    trip = planning(user)
    work()
    assert not LongTrip.objects.exists() and not LongTripStretch.objects.exists()


def test_a_router_away_while_a_stretch_is_compared_is_waited_for(user, monkeypatch):
    away = [routing.RouterUnavailable("gone"), routing.RouterUnavailable("gone")]

    def rates(line):
        if away:
            raise away.pop()
        return PICKED

    Planner(monkeypatch, north_or_south, rates)
    planning(user)
    work()
    assert not away and LongTrip.objects.get().state == "done"


def test_stretches_kept_as_picked_are_not_put_back_twice(user, monkeypatch):
    """The whole-trip length check has nothing left to do to one: it is the router's own already."""

    def says(_call, points, quick):
        return round_by(points, 0.3)

    planner = Planner(monkeypatch, says, ((101_000, 100, 10_000), PICKED, PICKED))
    trip = planning(user)
    work()
    assert LongTrip.objects.get().state == "done"
    assert len(planner.calls) == 2 * (len(trip.cuts) - 1)


@pytest.mark.usefixtures("corridors", "no_closures")
def test_a_tiny_stretch_sends_no_trace_that_crashes_the_router(router, user):  # noqa: F811
    """Two beds 100 m or so apart make a stretch under 0.2 mi (Valhalla 3.9.1 and a short
    `/trace_route` by edge walk with heights)."""
    fake = corridor_router()
    router(fake)
    beds = [{"point": [x, 39.0], "name": ""} for x in (-75.75, -75.7485)]
    trip = planning(user, beds)
    spans = [b[0] - a[0] for a, b in zip(trip.cuts, trip.cuts[1:], strict=False)]
    assert min(spans) < 320
    work()
    assert LongTrip.objects.get().state == "done"
    traces = [payload for url, payload in fake.calls if "trace" in url]
    assert traces and "trace_route" not in fake.endpoints()
    assert not any("elevation_interval" in payload for payload in traces)


def round_by(points, north):
    a, b = tuple(points[0]), tuple(points[1])
    return by(a, (a[0] + 0.1, a[1] + north), (b[0] - 0.1, b[1] + north), b)


def test_over_the_length_it_may_be_the_worst_bought_miles_go_back(user, monkeypatch):
    """Each stretch goes round by 20 miles or so; the one that gained no calm by it goes back to
    the router's own way first, and no more go back than must."""
    first = {}

    def says(_call, points, quick):
        if not quick:
            # The third stretch is as busy as the way; the rest are calm.
            first.setdefault(points[0][0], len(first))
            return round_by(points, 0.2)

    planner = Planner(monkeypatch, says)
    make = planned
    monkeypatch.setattr(
        "test_long_trips.planned",
        lambda line, quick: make(
            line, quick, metres(LINE) / 5 if not quick and len(first) == 3 else 0.0
        ),
    )
    whole = metres(LINE)
    trip = planning(user, busy=[[0.0, whole]])
    work()
    plain = [x for x, quick in planner.calls if quick]
    assert plain[0] == round(trip.cuts[2][1], 1)
    done = long_trips.get(user, trip.key)["totals"]
    limit_m = long_trips.CEILING_RATIO * whole
    assert done["distance_m"] <= limit_m < done["distance_m"] + 2 * 0.2 * 111_195
    assert done["plain"] == len(plain) < len(trip.cuts) - 1


def test_two_stretches_that_ride_back_over_each_other_go_plain(user, monkeypatch):
    def says(_call, points, quick):
        """The second stretch sets off back along the first, to the corner before the cut."""
        a, b = tuple(points[0]), tuple(points[1])
        if not quick and len(planner.calls) == 2:
            corner = by(tuple(trip.cuts[0][1:3]), a)[-2]
            return by(a, corner, (corner[0], 39.01), b)

    planner = Planner(monkeypatch, says)
    trip = planning(user)
    work()
    assert [x for x, quick in planner.calls if quick] == [
        round(trip.cuts[0][1], 1),
        round(trip.cuts[1][1], 1),
    ]
    assert LongTrip.objects.get().state == "done"


def test_a_search_waits_for_memory_and_gives_the_long_slot_back(user, monkeypatch):
    free = iter([False, False, True, True])
    monkeypatch.setattr(long_trips, "_memory_free", lambda: next(free))
    held = []

    def finding(*args, searching, searched, **kwargs):
        for key in ("own", "dial 40"):
            searching(key)
            held.append(ratelimit.running(ratelimit.LONG_ROUTING_IN_FLIGHT))
            searched()
        raise routing.NoRoute("none")

    monkeypatch.setattr(long_ways, "find_ways", finding)
    key = start(user)
    work()
    assert held == [1, 1] and next(free, None) is None
    assert ratelimit.running(ratelimit.LONG_ROUTING_IN_FLIGHT) == 0
    assert long_trips.get(user, key)["error"] == "no_way"


def test_the_gap_between_two_searches_is_not_told_as_a_pause(user, monkeypatch):
    """The page said "Paused: shorter trips go first" after every search, with nobody planning."""
    monkeypatch.setattr(long_trips, "SLOT_GAP_S", 0.05)
    told = []
    alive = long_trips.Watch._alive

    def heard(self, paused=False):
        told.append(paused)
        alive(self, paused)

    monkeypatch.setattr(long_trips.Watch, "_alive", heard)

    def finding(*args, searching, searched, **kwargs):
        for key in ("own", "dial 40"):
            searching(key)
            searched()
        raise routing.NoRoute("none")

    monkeypatch.setattr(long_ways, "find_ways", finding)
    start(user)
    work()
    assert len(told) > 8 and not any(told), "it waited, and said nothing of it"


@pytest.mark.usefixtures("corridors", "no_closures")
def test_the_long_slot_is_held_through_a_search_and_not_its_rating(router, user):  # noqa: F811
    fake = atlas()
    held = {"route": [], "trace_attributes": []}

    def watched(endpoint, answers):
        def asked(payload):
            held[endpoint].append(ratelimit.running(ratelimit.LONG_ROUTING_IN_FLIGHT))
            return answers(payload)

        return asked

    for endpoint in held:
        fake.answers[endpoint] = watched(endpoint, fake.answers[endpoint])
    router(fake)
    key = start(user)
    work()
    assert long_trips.get(user, key)["state"] == "pick"
    assert set(held["route"]) == {1} and set(held["trace_attributes"]) == {0}


@pytest.mark.usefixtures("corridors", "no_closures")
def test_a_trip_is_joined_without_the_router(router, user, monkeypatch):  # noqa: F811
    """Its stretches planned, a router away or restarting costs it nothing."""
    fake = router(corridor_router())
    key = start(user)
    work()
    long_trips.pick(user, key, 0)
    trip = LongTrip.objects.get()
    runner = Runner()
    while trip.stretches.count() < len(trip.cuts) - 1 or long_trips._to_settle(trip):
        assert runner.turn()
        trip.refresh_from_db()
    runner._lock.close()

    def away(_payload):
        raise routing.RouterUnavailable("gone")

    monkeypatch.setattr(long_trips, "AWAY_S", 0.0)
    fake.answers = dict.fromkeys(fake.answers, away)
    asked = len(fake.calls)
    work()
    assert long_trips.get(user, key)["state"] == "done"
    assert len(fake.calls) == asked


def test_memory_free_is_read_from_the_host(tmp_path, monkeypatch):
    monkeypatch.undo()
    file = tmp_path / "meminfo"
    monkeypatch.setattr(long_trips, "MEMINFO", str(file))
    for kib, enough in ((3_000_000, True), (2_000_000, False)):
        file.write_text(f"MemTotal: 16000000 kB\nMemAvailable:   {kib} kB\n")
        assert long_trips._memory_free() is enough


def test_the_log_holds_no_place_and_no_id(user, monkeypatch):
    def says(call, *_):
        if call == 3:
            raise ValueError("at -76.1234, Home")

    Planner(monkeypatch, says)
    log = io.StringIO()
    handler = logging.StreamHandler(log)
    long_trips.logger.addHandler(handler)
    try:
        trip = planning(user)
        work()
    finally:
        long_trips.logger.removeHandler(handler)
    assert long_trips.get(user, trip.key)["error"] == "internal"
    assert "ValueError" in log.getvalue() and "stretch 2" in log.getvalue()
    for secret in ("76.1", "Home", "Bay", trip.key, "39.0"):
        assert secret not in log.getvalue()


def test_the_command_runs_until_told_to_stop(monkeypatch):
    from django.core.management import call_command

    ran = []
    monkeypatch.setattr(Runner, "run", lambda self: ran.append(self.stop.is_set()))
    monkeypatch.setattr("signal.signal", lambda *args: ran.append(args[0].name))
    call_command("run_long_trips")
    assert ran == ["SIGTERM", "SIGINT", False]


def test_both_tables_are_left_out_of_a_backup():
    names = {model._meta.db_table for model in (LongTrip, LongTripStretch)}
    assert names <= set(procrastinate.BACKUP_EXCLUDED_TABLES)
    with connection.cursor() as cursor:
        for name in names:
            cursor.execute("SELECT to_regclass(%s)", [name])
            assert cursor.fetchone()[0] == name
