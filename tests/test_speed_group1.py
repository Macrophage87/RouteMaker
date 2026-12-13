"""Routing speed 2026-12-13, group 1: the same answers, sooner.

Each change here only changes when a question is asked of the router or the segment table,
or whether it is asked again: these hold that what is read, and so what is picked, is the
same with the change as without it.
"""

from __future__ import annotations

import threading
from concurrent.futures import Future

import pytest
import test_refine
from test_junctions import LON, approach_around, approach_node, crossroads, node, raw
from test_junctions import answer as locate_answer
from test_native_environment import IMAGE_PINS, read_pins
from test_refine import (
    BASE,
    KY,
    NO_ROUTE,
    analysis,
    asks_through,
    context,
    trail_segments,
    trip_of,
)

from core import junctions, parallel, ratelimit, refine, router_memo, routing
from core.junctions import Control, Road


@pytest.fixture
def pool(settings):
    """The router pool on (3 threads), as served."""
    settings.ROUTER_PARALLEL_CALLS = 3
    return settings


# --- 1. The trail seek's proposals asked together ---------------------------------------


class _SeekByRequest(test_refine.TestTrailSeek):
    """TestTrailSeek's world, answered by what is asked rather than by the order the asks
    arrive in, so a run with the proposals asked together can be held to the run asking
    them one at a time. Its own tests are TestTrailSeek's, and not run again here."""

    __test__ = False

    def world(self, monkeypatch, analyses: dict):
        requests: list[dict] = []
        threads: set[str] = set()
        lock = threading.Lock()

        def call(variant, endpoint, payload, deadline):
            with lock:
                requests.append(payload)
                threads.add(threading.current_thread().name)
            if not asks_through(payload):
                raise NO_ROUTE
            through = [p for p in payload["locations"] if p.get("type") == "through"]
            if len(through) == 4:
                return {"trip": trip_of("a", 4.0)}
            if through[0]["lat"] > BASE[1] + 150 / KY:
                return {"trip": trip_of("c", 4.0)}
            return {"trip": trip_of("b", 4.0)}

        monkeypatch.setattr(
            refine, "analyse", lambda trip, ctx, deadline, **kw: analyses[trip["legs"][0]["shape"]]
        )
        monkeypatch.setattr(routing, "_call", call)
        return requests, threads


def _seek_once(monkeypatch, settings, calls: int):
    case = _SeekByRequest()
    case.asked = []
    case.segments = (
        trail_segments(0.01, 0.04)
        + trail_segments(0.06, 0.09, north_m=-100.0)
        + trail_segments(0.012, 0.038, north_m=180.0)
    )

    def table(schema, guide, width_m, has_facility, when, avoid_unpaved=False, **kw):
        return case.segments

    monkeypatch.setattr(refine.trailseek, "corridor_segments", table)
    route = [(BASE[0] + i * 0.01, BASE[1]) for i in range(11)]
    monkeypatch.setattr(routing, "decode_polyline6", lambda shape: route)
    settings.ROUTER_PARALLEL_CALLS = calls
    analyses = {
        "o": case.orig(),
        "a": analysis("a", "1" * 40, cost_s=3500.0, shift=100),
        "b": analysis("b", "1" * 40, cost_s=3000.0, shift=200),
        "c": analysis("c", "1" * 40, cost_s=4500.0, shift=300),
    }
    requests, threads = case.world(monkeypatch, analyses)
    kept, info = refine.refine(trip_of("o", 4.0), case.seek_context())
    return kept, info, requests, threads


def test_the_seeks_proposals_asked_together_pick_the_same_route(monkeypatch, settings) -> None:
    one_kept, one_info, one_asked, _ = _seek_once(monkeypatch, settings, 1)
    many_kept, many_info, many_asked, threads = _seek_once(monkeypatch, settings, 3)
    assert many_kept == one_kept and many_kept["legs"][0]["shape"] == "b"
    assert many_info["seek"] == one_info["seek"]
    assert len(many_info["seek"]["tried"]) >= 2
    # The same asks, the proposals' first asks on the pool's threads.
    key = repr
    assert sorted(map(key, many_asked)) == sorted(map(key, one_asked))
    assert any(name.startswith("router") for name in threads)


def test_the_seeks_first_asks_are_the_requests_asked_one_at_a_time(pool, monkeypatch) -> None:
    calls = []
    monkeypatch.setattr(
        routing, "_call", lambda variant, endpoint, payload, deadline: calls.append(payload) or {}
    )
    ctx = context()
    ctx.request["locations"] = [{"lon": 0.0, "lat": 0.0}, {"lon": 1.0, "lat": 0.0}]

    class Proposal:
        def __init__(self, vias):
            self.vias = vias

    proposals = [Proposal([(0.2, 0.1)]), Proposal([(0.5, 0.1), (0.6, 0.1)])]
    nearby = [(0.3, 0.0)]
    stop_at = routing.clock() + 30
    futures = refine._seek_first_asks(proposals, nearby, stop_at, ctx, 0)
    assert futures is not None and len(futures) == 2
    for future in futures:
        future.result()
    wanted = [refine._through_request(p.vias, ctx, list(nearby), 0) for p in proposals]
    assert sorted(map(repr, calls)) == sorted(map(repr, wanted))
    # One proposal, or the pool off: asked in the loop as before.
    assert refine._seek_first_asks(proposals[:1], nearby, stop_at, ctx, 0) is None
    pool.ROUTER_PARALLEL_CALLS = 1
    assert refine._seek_first_asks(proposals, nearby, stop_at, ctx, 0) is None


def test_a_seek_that_stops_early_cancels_the_first_asks_not_read(pool, monkeypatch) -> None:
    """Out of time at the first proposal: the first asks of the proposals after it, still
    queued on the pool, are cancelled (as `fewer_repeats` cancels its), so they do not hold
    the router's slots."""
    ctx = context()
    ctx.points = [[0.0, 0.0], [0.01, 0.0]]
    queued = [Future() for _ in range(3)]
    monkeypatch.setattr(refine.trailseek, "corridor_segments", lambda *a, **k: [])
    monkeypatch.setattr(refine.trailseek, "in_band", lambda segments, *a: segments)
    monkeypatch.setattr(refine, "route_spans", lambda *a, **k: ([], 0.0))
    monkeypatch.setattr(refine.trailseek, "find_corridors", lambda *a, **k: ["c"])
    monkeypatch.setattr(refine.trailseek, "points_in_band", lambda *a: [])
    monkeypatch.setattr(refine, "retrace_m", lambda read: 0.0)
    monkeypatch.setattr(refine, "_seek_first_asks", lambda *a: list(queued))

    class Proposal(str):
        vias = ()

    monkeypatch.setattr(
        refine.trailseek, "propose", lambda corridors: [Proposal(n) for n in ("a", "b", "c")]
    )
    monkeypatch.setattr(refine, "_through", lambda *a, **k: ("time", None))
    seek = {"corridors": 0, "asked": 0, "routes": 0, "tried": [], "limited": None}
    kept = refine._seek_leg(0, {"legs": []}, object(), 0.0, routing.clock() + 30, ctx, seek)
    assert kept is None and seek["limited"] == "time" and seek["asked"] == 1
    assert all(future.cancelled() for future in queued)


# --- 1. The two /locate passes -----------------------------------------------------------


def _locate_world():
    """Five junctions: a signal the trace sees, a signal only /locate sees, one with a stop
    sign up its approach, one with nothing, and one the trace calls signalled that /locate
    does not (asked around only after the first pass)."""
    lons = [LON + i * 0.001 for i in range(5)]
    raws = [
        raw(lon=lons[0], signal=True),
        raw(lon=lons[1]),
        raw(lon=lons[2], back_edge_ids=(30,)),
        raw(lon=lons[3]),
        raw(lon=lons[4], signal=True),
    ]
    signalled = locate_answer(crossroads()["edges"], [node(junctions_N(), signal=True)])
    asked: list[tuple[str, float, int]] = []
    lock = threading.Lock()

    def locate(payload: dict) -> list[dict]:
        out = []
        for p in payload["locations"]:
            with lock:
                asked.append((payload["costing"], p["lon"], p["radius"]))
            at = lons.index(p["lon"])
            if at in (0, 1):
                out.append(signalled)
            elif at == 2:
                near = p["radius"] == junctions.LOCATE_RADIUS_M
                out.append(approach_node() if near else approach_around(flag=None, back=True))
            else:
                out.append(crossroads())
        return out

    return raws, locate, asked


def junctions_N() -> int:
    from test_junctions import N

    return N


def test_the_second_locate_pass_started_early_reads_the_same_nodes(settings) -> None:
    settings.ROUTER_PARALLEL_CALLS = 1
    raws, locate, serial_asked = _locate_world()
    serial = junctions.nodes_at(raws, locate)
    settings.ROUTER_PARALLEL_CALLS = 3
    raws, locate, pooled_asked = _locate_world()
    pooled = junctions.nodes_at(raws, locate)
    assert pooled == serial
    assert [junctions.control_of(pooled[p]) for p in sorted(pooled)] == [
        Control.SIGNAL,
        Control.SIGNAL,
        Control.STOP,
        Control.NONE,
        Control.NONE,
    ]
    around = junctions.APPROACH_RADIUS_M
    serial_around = {lon for costing, lon, radius in serial_asked if radius == around}
    pooled_around = {lon for costing, lon, radius in pooled_asked if radius == around}
    # One at a time: around the nodes the first pass left unsure. Started early: also around
    # the one only /locate shows signalled (its answer is not read), and never around the one
    # the trace shows signalled unless the first pass leaves it unsure.
    assert serial_around == {raws[p].lon for p in (2, 3, 4)}
    assert pooled_around == {raws[p].lon for p in (1, 2, 3, 4)}


def test_a_reading_cut_short_in_the_early_pass_is_cut_short(pool) -> None:
    class Late(Exception):
        pass

    def locate(payload: dict) -> list[dict]:
        if payload["locations"][0]["radius"] == junctions.APPROACH_RADIUS_M:
            raise Late("the clock")
        return [crossroads() for _ in payload["locations"]]

    with pytest.raises(junctions.ReadingCutShort):
        junctions.nodes_at([raw()], locate, cut_short=(Late,))
    # Not where the early answer is one no unsure node needed.
    signalled = locate_answer(crossroads()["edges"], [node(junctions_N(), signal=True)])

    def signal_locate(payload: dict) -> list[dict]:
        if payload["locations"][0]["radius"] == junctions.APPROACH_RADIUS_M:
            raise Late("the clock")
        return [signalled for _ in payload["locations"]]

    found = junctions.nodes_at([raw()], signal_locate, cut_short=(Late,))
    assert junctions.control_of(found[0]) is Control.SIGNAL


# --- 1. fewer_repeats' thinnings asked together --------------------------------------------


def test_the_thinnings_are_the_requests_asked_one_at_a_time(pool, monkeypatch) -> None:
    calls = []
    lock = threading.Lock()

    def call(variant, endpoint, payload, deadline):
        with lock:
            calls.append(payload)
        return {}

    monkeypatch.setattr(routing, "_call", call)
    ctx = context()
    ctx.request["locations"] = [{"lon": float(i), "lat": 0.0} for i in range(3)]
    points = [(0.1 * i, 0.5) for i in range(7)]
    stop_at = routing.clock() + 30
    futures = refine._repeat_asks(points, stop_at, ctx, 1)
    assert futures is not None and len(futures) == len(refine.REPEAT_THINNING)
    for future in futures:
        future.result()
    wanted = [
        refine._through_request((), ctx, points[::step], 1) for step in refine.REPEAT_THINNING
    ]
    assert sorted(map(repr, calls)) == sorted(map(repr, wanted))
    pool.ROUTER_PARALLEL_CALLS = 1
    assert refine._repeat_asks(points, stop_at, ctx, 1) is None


def test_through_reads_an_answer_asked_ahead_as_its_own(monkeypatch) -> None:
    read = analysis("t", "1" * 10)
    monkeypatch.setattr(refine, "analyse", lambda trip, ctx, deadline, **kw: read)
    monkeypatch.setattr(
        routing, "_call", lambda variant, endpoint, payload, deadline: {"trip": trip_of("t", 1.0)}
    )
    ctx = context()
    ctx.request["locations"] = [{"lon": 0.0, "lat": 0.0}, {"lon": 1.0, "lat": 0.0}]
    stop_at = routing.clock() + 30
    asked = parallel.done({"trip": trip_of("t", 1.0)})
    assert refine._through((), stop_at, ctx, [(0.5, 0.0)], 0, asked=asked) == refine._through(
        (), stop_at, ctx, [(0.5, 0.0)], 0
    )
    refused: Future = parallel.done(error=NO_ROUTE)
    assert refine._through((), stop_at, ctx, [], 0, asked=refused) == (None, None)


# --- 1. The calm search's alternatives asked beside the first route --------------------------


def test_the_early_alternatives_wanted_is_the_old_rule_less_the_target(monkeypatch) -> None:
    points = [[-77.03, 38.9], [-77.0, 38.92]]
    deadline = routing.Deadline(routing.clock() + 40, 35)
    args = dict(
        request={},
        points=points,
        quick=False,
        fixed=False,
        loop=False,
        long_calm=False,
        preset_name="default",
        long_ride=False,
        climb_seek=False,
        deadline=deadline,
    )
    # Only where the search has a calm rate (the top of the slider).
    assert routing._early_alternates_wanted(100, **args)
    assert not routing._early_alternates_wanted(70, **args)
    assert not routing._early_alternates_wanted(100, **{**args, "request": {"alternates": 3}})
    assert not routing._early_alternates_wanted(100, **{**args, "quick": True})
    assert not routing._early_alternates_wanted(100, **{**args, "points": points * 2})
    assert not routing._early_alternates_wanted(100, **{**args, "preset_name": "mass-ride"})


# --- 2. Router answers kept between plans --------------------------------------------------


@pytest.fixture
def memo(settings, monkeypatch):
    """The router memo on, the served builds as given by `stamps`."""
    settings.ROUTE_CACHE_TTL_S = 120
    router_memo.clear()
    stamps = {"standard": "20261201T000000Z@2026-12-01T00:00:00+00:00"}
    monkeypatch.setattr(router_memo, "_read_stamps", lambda: dict(stamps))
    token = router_memo._stamps.set(None)
    yield stamps
    router_memo._stamps.reset(token)
    router_memo.clear()


def _counting_transport(monkeypatch):
    sent = []

    def transport(url, payload, timeout):
        sent.append(payload)
        return {"trip": {"legs": [{"shape": "abc"}], "summary": {"length": 1.0}}}

    monkeypatch.setattr(routing, "_transport", transport)
    return sent


def test_a_route_asked_again_in_a_later_plan_is_the_routers_answer(memo, monkeypatch) -> None:
    sent = _counting_transport(monkeypatch)
    deadline = routing.Deadline(routing.clock() + 30, 30)
    request = {"locations": [{"lon": 1.0, "lat": 2.0}], "costing": "bicycle"}
    router_memo.begin_plan()
    first = routing._call("standard", "route", request, deadline)
    first["trip"]["legs"][0]["shape"] = "changed by its reader"
    router_memo.begin_plan()
    again = routing._call("standard", "route", dict(request), deadline)
    assert len(sent) == 1
    assert again == {"trip": {"legs": [{"shape": "abc"}], "summary": {"length": 1.0}}}
    # Another request, or another graph, is asked.
    routing._call("standard", "route", {**request, "costing": "auto"}, deadline)
    routing._call("weekend", "route", request, deadline)
    assert len(sent) == 3
    # No time left fails as before, kept or not.
    with pytest.raises(routing.DeadlineExceeded):
        routing._call("standard", "route", request, routing.Deadline(routing.clock() - 1, 30))


def test_a_kept_route_counts_the_routers_time_for_it(memo, monkeypatch) -> None:
    """A repeat plan answered from the memo counts the router's time as the first did, so the
    first route's time (`routing._sidewalks_router`'s budget) is not ~0 on a hit (#1701)."""
    at = [10.0]

    def transport(url, payload, timeout):
        at[0] += 2.5  # the router's time for it
        return {"trip": {"legs": [{"shape": "abc"}], "summary": {"length": 1.0}}}

    monkeypatch.setattr(routing, "_transport", transport)
    monkeypatch.setattr(routing.timing, "now", lambda: at[0])
    deadline = routing.Deadline(routing.clock() + 30, 30)
    request = {"locations": [{"lon": 1.0, "lat": 2.0}]}
    router_memo.begin_plan()
    routing._call("standard", "route", request, deadline)
    assert router_memo.replayed_s() == 0.0, "asked of the router: nothing replayed"
    router_memo.begin_plan()
    before = router_memo.replayed_s()
    routing._call("standard", "route", request, deadline)
    assert router_memo.replayed_s() - before == pytest.approx(2.5)
    # A plan begins with nothing replayed.
    router_memo.begin_plan()
    assert router_memo.replayed_s() == 0.0


def test_sibling_plans_hits_are_not_counted_in_each_others_window(memo, monkeypatch, pool) -> None:
    """Two plans run beside each other from one context (`_plan_twice`'s weekend plan,
    `_fast_ahead`) each count only their own kept answers (`begin_window`)."""
    at = [10.0]

    def transport(url, payload, timeout):
        at[0] += 2.5 if payload["locations"][0]["lon"] == 1.0 else 4.0
        return {"trip": {"legs": [{"shape": "abc"}], "summary": {"length": 1.0}}}

    monkeypatch.setattr(routing, "_transport", transport)
    monkeypatch.setattr(routing.timing, "now", lambda: at[0])
    deadline = routing.Deadline(routing.clock() + 30, 30)
    first = {"locations": [{"lon": 1.0, "lat": 2.0}]}
    second = {"locations": [{"lon": 3.0, "lat": 2.0}]}
    router_memo.begin_plan()
    routing._call("standard", "route", first, deadline)
    routing._call("standard", "route", second, deadline)
    router_memo.begin_plan()
    started = threading.Barrier(2)
    hit = threading.Barrier(2)

    def sibling(request):
        router_memo.begin_window()
        started.wait(5)
        routing._call("standard", "route", dict(request), deadline)
        hit.wait(5)
        return router_memo.replayed_s()

    one = parallel.submit(sibling, first)
    two = parallel.submit(sibling, second)
    assert one.result(5) == pytest.approx(2.5)
    assert two.result(5) == pytest.approx(4.0)


def test_nothing_kept_is_read_after_a_map_swap(memo, monkeypatch) -> None:
    sent = _counting_transport(monkeypatch)
    deadline = routing.Deadline(routing.clock() + 30, 30)
    request = {"locations": [{"lon": 1.0, "lat": 2.0}]}
    router_memo.begin_plan()
    routing._call("standard", "route", request, deadline)
    memo["standard"] = "20261208T000000Z@2026-12-08T00:00:00+00:00"
    router_memo.begin_plan()
    routing._call("standard", "route", request, deadline)
    assert len(sent) == 2


def test_a_router_call_after_a_plan_returns_is_not_kept(memo, monkeypatch) -> None:
    """A gunicorn sync worker serves every request on one thread: once `plan` returns, a
    `/route` call outside a plan keeps nothing and reads nothing kept (so none can be an
    answer kept under builds read before a map swap)."""
    sent = _counting_transport(monkeypatch)
    deadline = routing.Deadline(routing.clock() + 30, 30)
    request = {"locations": [{"lon": 1.0, "lat": 2.0}]}

    def inner(*args):
        routing._call("standard", "route", request, deadline)
        return {"inside": router_memo._stamps.get() is not None}

    monkeypatch.setattr(routing, "_plan_with_memo", inner)
    assert routing.plan([[1.0, 2.0], [1.1, 2.1]], "default") == {"inside": True}
    assert router_memo._stamps.get() is None
    for _ in range(2):
        routing._call("standard", "route", request, deadline)
    assert len(sent) == 3
    # A plan that fails puts its builds back too.

    def failing(*args):
        raise RuntimeError("boom")

    monkeypatch.setattr(routing, "_plan_with_memo", failing)
    with pytest.raises(RuntimeError):
        routing.plan([[1.0, 2.0], [1.1, 2.1]], "default")
    assert router_memo._stamps.get() is None


def test_nothing_is_kept_outside_a_plan_with_the_cache_off_or_a_graph_unpromoted(
    memo, settings, monkeypatch
) -> None:
    sent = _counting_transport(monkeypatch)
    deadline = routing.Deadline(routing.clock() + 30, 30)
    request = {"locations": [{"lon": 1.0, "lat": 2.0}]}
    for _ in range(2):
        routing._call("standard", "route", request, deadline)
    assert len(sent) == 2
    memo.clear()
    router_memo.begin_plan()
    for _ in range(2):
        routing._call("standard", "route", request, deadline)
    assert len(sent) == 4
    settings.ROUTE_CACHE_TTL_S = 0
    memo["standard"] = "x@y"
    router_memo.begin_plan()
    for _ in range(2):
        routing._call("standard", "route", request, deadline)
    assert len(sent) == 6 and router_memo.size() == 0


def test_a_refusal_is_not_kept(memo, monkeypatch) -> None:
    sent = []

    def transport(url, payload, timeout):
        sent.append(payload)
        raise routing.RouterRefused(400, 442, "no path")

    monkeypatch.setattr(routing, "_transport", transport)
    router_memo.begin_plan()
    deadline = routing.Deadline(routing.clock() + 30, 30)
    for _ in range(2):
        with pytest.raises(routing.RouterRefused):
            routing._call("standard", "route", {"locations": []}, deadline)
    assert len(sent) == 2 and router_memo.size() == 0


def test_the_memo_keeps_to_its_size(memo, settings) -> None:
    settings.ROUTER_MEMO_BYTES = 4096
    router_memo.begin_plan()
    names = [router_memo.key("standard", "u", "route", {"n": i}) for i in range(50)]
    for name in names:
        router_memo.put(name, {"blob": name * 4})
    assert 0 < router_memo.size() < 50
    assert router_memo.get(names[-1]) == {"blob": names[-1] * 4}
    assert router_memo.get(names[0]) is None


def test_a_later_plans_locate_asks_only_the_places_not_kept(memo, monkeypatch) -> None:
    sent = []

    def call_locate(variant, endpoint, payload, deadline):
        sent.append([p["lon"] for p in payload["locations"]])
        return [{"edges": [{"edge_id": p["lon"]}], "nodes": []} for p in payload["locations"]]

    monkeypatch.setattr(routing, "_call", call_locate)
    deadline = routing.Deadline(routing.clock() + 30, 30)

    def payload(*lons):
        return {
            "locations": [{"lon": lon, "lat": 38.9, "radius": 1} for lon in lons],
            "verbose": True,
            "costing": "bicycle",
        }

    router_memo.begin_plan()
    first = refine.locator("standard", deadline, {})(payload(1.0, 2.0))
    router_memo.begin_plan()
    again = refine.locator("standard", deadline, {})(payload(3.0, 1.0, 2.0))
    assert sent == [[1.0, 2.0], [3.0]]
    assert again[1:] == first and again[0]["edges"][0]["edge_id"] == 3.0
    # All kept: no call, the plan's clock still checked.
    router_memo.begin_plan()
    assert refine.locator("standard", deadline, {})(payload(2.0)) == [first[1]]
    assert len(sent) == 2
    with pytest.raises(routing.DeadlineExceeded):
        refine.locator("standard", routing.Deadline(routing.clock() - 1, 30), {})(payload(2.0))
    # Another costing is another question.
    router_memo.begin_plan()
    refine.locator("standard", deadline, {})({**payload(1.0), "costing": "auto"})
    assert sent[-1] == [1.0]


# --- 4. The junctions' roads read once a plan ------------------------------------------------


def test_busy_by_tier_kept_reads_each_point_once(monkeypatch) -> None:
    asked = []

    def busy(points):
        asked.append([(lon, lat) for _i, lon, lat in points])
        return {i for i, lon, _lat in points if lon > 1.5}

    monkeypatch.setattr(junctions, "busy_by_tier", busy)
    memo: dict = {}
    first = [(0, 1.0, 0.0), (1, 2.0, 0.0)]
    assert junctions.busy_by_tier_kept(first, memo) == {1}
    second = [(0, 2.0, 0.0), (1, 3.0, 0.0), (2, 1.0, 0.0)]
    assert junctions.busy_by_tier_kept(second, memo) == {0, 1} == busy(second)
    assert asked[:2] == [[(1.0, 0.0), (2.0, 0.0)], [(3.0, 0.0)]]


def test_a_tier_read_that_failed_is_not_kept(monkeypatch) -> None:
    results = [junctions.TiersUnread(), {0}]
    monkeypatch.setattr(junctions, "busy_by_tier", lambda points: results.pop(0))
    memo: dict = {}
    assert junctions.busy_by_tier_kept([(5, 1.0, 0.0)], memo) == set()
    assert junctions.busy_by_tier_kept([(5, 1.0, 0.0)], memo) == {5}


def test_roads_by_way_kept_reads_each_way_and_point_once(monkeypatch) -> None:
    asked = []

    def roads(wanted, when, with_facility):
        asked.append((list(wanted), when, with_facility))
        # Way 99 is not in the table.
        return {(i, way): Road(tier=way % 5) for i, way, _lon, _lat in wanted if way != 99}

    monkeypatch.setattr(junctions, "roads_by_way", roads)
    memo: dict = {}
    first = [(0, 10, 1.0, 0.0), (0, 99, 1.0, 0.0), (1, 12, 2.0, 0.0)]
    assert junctions.roads_by_way_kept(first, "weekend", True, memo) == {
        (0, 10): Road(tier=0),
        (1, 12): Road(tier=2),
    }
    # Another candidate: the shared junction under another position, and one new way.
    second = [(3, 12, 2.0, 0.0), (4, 99, 1.0, 0.0), (5, 13, 3.0, 0.0)]
    got = junctions.roads_by_way_kept(second, "weekend", True, memo)
    assert got == {(3, 12): Road(tier=2), (5, 13): Road(tier=3)} == roads(second, "weekend", True)
    assert [len(a[0]) for a in asked[:2]] == [3, 1]
    # Another ride time or facility reading is another question.
    junctions.roads_by_way_kept(second[:1], "weekday_peak", True, memo)
    junctions.roads_by_way_kept(second[:1], "weekend", False, memo)
    assert [len(a[0]) for a in asked[3:]] == [1, 1]


def test_the_plan_hands_its_road_memo_to_the_junction_reading(monkeypatch) -> None:
    seen = {}

    def events_of(raws, when, with_facility, locate, group=False, **kw):
        seen["memo"] = kw["memo"]
        return []

    monkeypatch.setattr(refine.junctions, "events_of", events_of)
    ctx = context()
    assert refine.events_of_raws([], ctx, ctx.deadline) == []
    assert seen["memo"] is ctx.junction_roads


# --- 5. The busy routing slot's wait ------------------------------------------------------------


def test_a_busy_routing_slot_asks_for_two_seconds() -> None:
    assert ratelimit.ROUTING_IN_FLIGHT.deployment_retry_s == ratelimit.ROUTING_BUSY_RETRY_S == 2
    # A long ride's slot is held for tens of seconds: its wait is as it was.
    assert ratelimit.LONG_ROUTING_IN_FLIGHT.deployment_retry_s == ratelimit.DEPLOYMENT_BUSY_RETRY_S


# --- 6. The compiled database driver ----------------------------------------------------------


def test_the_images_install_psycopgs_compiled_driver_at_its_version() -> None:
    pins, _ = read_pins(IMAGE_PINS.read_text())
    assert pins.get("psycopg-binary") == pins["psycopg"]
