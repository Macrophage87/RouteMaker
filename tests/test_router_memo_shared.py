"""The router's answers kept in the memcached the api's workers share (`core.router_memo`),
against a real memcached and the deployment's own client settings (`settings.caches_for`), so
what the real client or its bytes-only serde refuses, a test here sees refused."""

from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import sys
import threading
import time
import zlib
from contextvars import copy_context
from datetime import timedelta
from pathlib import Path

import pytest
from django.utils import timezone

from config.settings import caches_for
from core import parallel, refine, route_cache, router_memo, routing

SRC = Path(__file__).resolve().parent.parent / "src"
ANSWER = {
    "trip": {
        "legs": [{"shape": "a\\b\u00e9\U0001f6b2", "elevation": [1.1, 0.30000000000000004, None]}],
        "summary": {"length": 1e-07, "time": 12345678901234567890, "has_toll": False},
    }
}


def _port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


@pytest.fixture(scope="module")
def memcached():
    """A memcached of the tests' own, with beta's settings (compose.beta.yaml)."""
    binary = shutil.which("memcached")
    if binary is None:
        if os.environ.get("CI"):
            pytest.fail("CI installs memcached (.github/workflows/ci.yml); it is not here")
        pytest.skip("no memcached here (CI installs it; apt-get install memcached)")
    port = _port()
    process = subprocess.Popen(
        [binary, "-l", "127.0.0.1", "-p", str(port), "-u", "nobody"]
        + ["-m", "48", "-t", "2", "-c", "64", "-U", "0"]
    )
    for _ in range(100):
        try:
            socket.create_connection(("127.0.0.1", port), 1).close()
            break
        except OSError:
            time.sleep(0.05)
    yield f"127.0.0.1:{port}"
    process.terminate()
    process.wait(10)


@pytest.fixture
def shared(memcached, settings, monkeypatch):
    """The api as on beta: the answers shared, one build served."""
    settings.ROUTE_CACHE_TTL_S = 120
    settings.CACHES = caches_for(memcached)
    monkeypatch.setattr(router_memo, "_read_stamps", lambda: {"standard": "build@then"})
    router_memo.clear()
    route_cache.clear()
    token = router_memo.begin_plan()
    client = router_memo._shared()
    yield client
    router_memo.end_plan(token)
    client.close()
    router_memo.clear()
    route_cache.clear()


def _key(n: int = 1) -> str:
    name = router_memo.key("standard", "http://r", "route", {"locations": [{"lon": n}]})
    assert name is not None
    return name


def _another_worker(memcached: str, code: str) -> str:
    """What `code` prints in a process of its own, on the same memcached."""
    setup = (
        "import django, json\n"
        "from django.conf import settings\n"
        "from config.settings import caches_for\n"
        f"settings.configure(CACHES=caches_for({memcached!r}), ROUTE_CACHE_TTL_S=120)\n"
        "django.setup()\n"
        "from core import router_memo\n"
    )
    done = subprocess.run(
        [sys.executable, "-c", setup + code], cwd=SRC, capture_output=True, text=True, timeout=60
    )
    assert done.returncode == 0, done.stderr
    return done.stdout


def test_another_worker_reads_the_routers_answer_exactly(shared, memcached) -> None:
    router_memo.put(_key(), ANSWER, 2.5)
    said = _another_worker(
        memcached,
        f"found = router_memo.get({_key()!r})\nprint(json.dumps(found), router_memo.size())",
    )
    assert said == json.dumps(ANSWER) + " 0\n"
    assert router_memo.size() == 0, "no copy in this worker's own memory"


def test_a_route_asked_by_another_worker_is_not_asked_again(shared, monkeypatch) -> None:
    sent = []
    at = [10.0]

    def transport(url, payload, timeout):
        sent.append(payload)
        at[0] += 2.5
        return json.loads(json.dumps(ANSWER))

    monkeypatch.setattr(routing, "_transport", transport)
    monkeypatch.setattr(routing.timing, "now", lambda: at[0])
    deadline = routing.Deadline(routing.clock() + 30, 30)
    request = {"locations": [{"lon": 1.0, "lat": 2.0}], "costing": "bicycle"}
    first = routing._call("standard", "route", request, deadline)
    first["trip"]["legs"] = "changed by its reader"
    monkeypatch.setattr(router_memo, "_client", None)  # as a worker that has asked nothing yet
    router_memo.begin_window()
    assert routing._call("standard", "route", request, deadline) == ANSWER
    assert len(sent) == 1
    assert router_memo.replayed_s() == pytest.approx(2.5)


def test_only_the_places_not_kept_are_located(shared, monkeypatch) -> None:
    sent = []

    def call(variant, endpoint, payload, deadline):
        sent.append([p["lon"] for p in payload["locations"]])
        return [{"edges": [{"edge_id": p["lon"]}], "nodes": []} for p in payload["locations"]]

    monkeypatch.setattr(routing, "_call", call)

    def locate(*lons):
        ask = refine.locator("standard", routing.Deadline(routing.clock() + 30, 30), {})
        return ask({"locations": [{"lon": lon, "lat": 38.9} for lon in lons], "costing": "bicycle"})

    first = locate(1.0, 2.0)
    assert locate(3.0, 1.0, 2.0, 1.0)[1:] == [*first, first[0]]
    assert sent == [[1.0, 2.0], [3.0]]


def test_an_answer_lasts_from_when_the_router_gave_it(shared, settings) -> None:
    """Reading one never makes it last longer, and memcached itself lets it go."""
    settings.ROUTE_CACHE_TTL_S = 2
    began = time.monotonic()
    router_memo.put(_key(), ANSWER)
    while time.monotonic() - began < 2.1:
        router_memo.get(_key())
        time.sleep(0.1)
    assert router_memo.get(_key()) is None
    settings.ROUTE_CACHE_TTL_S = 10_000
    kept = []
    shared.set_many, real = lambda items, timeout: kept.append(timeout), shared.set_many
    with router_memo.keeping(False):
        router_memo.put(_key(), ANSWER)
    shared.set_many = real
    assert kept in ([119], [120])


def _lives(client, monkeypatch) -> dict:
    """{name: [the seconds asked of memcached, each time it is kept]}, filled as answers are."""
    kept: dict[str, list[int]] = {}
    real = client.set_many

    def set_many(items, timeout):
        for name in items:
            kept.setdefault(name, []).append(timeout)
        return real(items, timeout)

    monkeypatch.setattr(client, "set_many", set_many)
    return kept


def test_a_plan_of_picked_places_keeps_its_answers_longer(shared, monkeypatch) -> None:
    """30 minutes, its pool's asks' and its later look's too; any plan after it in the same
    worker is back to 2, and no read moves an answer from one life to the other."""
    lives = _lives(shared, monkeypatch)
    with router_memo.keeping(True):
        later = copy_context()
        router_memo.put(_key(1), ANSWER)
        for asked in [parallel.submit(router_memo.put, _key(n), ANSWER) for n in (2, 3)]:
            asked.result()
    look = threading.Thread(target=later.run, args=(router_memo.put, _key(4), ANSWER))
    look.start()
    look.join()
    with router_memo.keeping(False):
        router_memo.put(_key(5), ANSWER)
    with router_memo.keeping(True), router_memo.keeping(False):
        router_memo.put(_key(6), ANSWER)
    with router_memo.keeping(True):
        assert router_memo.get(_key(5)) == ANSWER
    assert router_memo.get(_key(1)) == ANSWER
    assert [lives[f"router:{_key(n)}"] for n in range(1, 5)] == [[1800]] * 4
    assert all(lives[f"router:{_key(n)}"] in ([119], [120]) for n in (5, 6))


def test_a_live_plans_two_minutes_count_from_its_request(shared, monkeypatch) -> None:
    """A later look's answers too (it runs in a copy of the plan's context), and a plan made
    outside `keeping` (a transit trip's ride): none is given two minutes of its own."""
    lives = _lives(shared, monkeypatch)
    now = [1000.0]
    monkeypatch.setattr(router_memo, "_clock", lambda: now[0])
    with router_memo.keeping(False, 1000.0):
        look = copy_context()
        now[0] += 35
        router_memo.put(_key(1), ANSWER)
    now[0] = 1110.0
    look.run(router_memo.put, _key(2), ANSWER)
    now[0] = 1121.0
    look.run(router_memo.put, _key(3), ANSWER)

    def alone() -> None:
        router_memo._arrived.set(None)
        router_memo.begin_plan(1081.0)
        router_memo.put(_key(4), ANSWER)

    copy_context().run(alone)
    assert lives == {
        f"router:{_key(1)}": [85],
        f"router:{_key(2)}": [10],
        f"router:{_key(4)}": [80],
    }


def test_a_live_plans_answer_is_gone_when_its_life_ends(shared, settings) -> None:
    """Memcached's own clock: read by a plan of picked places, it still goes."""
    settings.ROUTE_CACHE_TTL_S = 4
    with router_memo.keeping(True):
        router_memo.put(_key(1), ANSWER)
    with router_memo.keeping(False):
        router_memo.put(_key(2), ANSWER)
    with router_memo.keeping(True):
        assert router_memo.get(_key(2)) == ANSWER
        time.sleep(4.1)
        assert router_memo.get(_key(2)) is None
    assert router_memo.get(_key(1)) == ANSWER


def test_only_json_is_read_and_anything_else_is_a_miss(shared) -> None:
    name = router_memo._shared_name(_key())
    junk = (b"not ours", zlib.compress(b"[1]"), zlib.compress(b'["x", 1]'), zlib.compress(b"\xff"))
    for stored in junk:
        shared.set(name, stored, 60)
        assert router_memo.get(_key()) is None
    router_memo.put(_key(), ANSWER)
    assert json.loads(zlib.decompress(shared.get(name)))[1] == ANSWER
    assert router_memo.get_many([_key(), None, _key()]) == [ANSWER, None, ANSWER]


def test_other_code_reads_nothing_kept_before_it(shared, monkeypatch) -> None:
    router_memo.put(_key(), ANSWER)
    monkeypatch.setattr(route_cache, "_code_memo", ["another release"])
    assert router_memo.get(_key()) is None


def test_an_answer_past_memcacheds_item_limit_is_left_out(shared) -> None:
    import random

    rng = random.Random(1)
    big = [rng.random() for _ in range(150_000)]
    router_memo.put_many({_key(1): big, _key(2): ANSWER})
    assert router_memo.get_many([_key(1), _key(2)]) == [None, ANSWER]


def test_many_threads_share_few_connections(shared, memcached) -> None:
    """Every thread reads its own answers, on the pool's six connections at most."""
    wrong, done, hits = [], [], []

    def work(n: int) -> None:
        for i in range(30):
            name = _key(n * 1000 + i)
            router_memo.put(name, {"n": n, "i": i, "pad": "x" * 5000})
            done.append(n)
            # A miss is allowed (more threads than connections), a wrong answer never.
            found = router_memo.get(name)
            if found is not None:
                hits.append(n)
            if found not in (None, {"n": n, "i": i, "pad": "x" * 5000}):
                wrong.append(name)

    threads = [threading.Thread(target=copy_context().run, args=(work, n)) for n in range(12)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert wrong == [] and len(done) == 12 * 30 and len(hits) > 30
    host, port = memcached.split(":")
    with socket.create_connection((host, int(port)), 5) as asked:
        asked.sendall(b"stats\r\n")
        said = b""
        while not said.endswith(b"END\r\n"):
            said += asked.recv(65536)
    # Ours, the route cache's in this thread, this one and memcached's own.
    assert int(said.split(b"curr_connections ")[1].split()[0]) <= 6 + 4


def test_the_clients_of_six_workers_fit_memcacheds_connections() -> None:
    options = caches_for("memcached:11211")[route_cache.SHARED]["OPTIONS"]
    # The request's own thread, the router pool's and a later look's.
    assert (
        options["use_pooling"] and options["max_pool_size"] >= parallel.DEFAULT_PARALLEL_CALLS + 2
    )
    # Six workers' pools, and two more clients each (the answer cache's own, a look's).
    assert 6 * (options["max_pool_size"] + 2) <= 64


def test_a_memcached_that_is_down_costs_little_and_keeps_nothing(settings, monkeypatch) -> None:
    settings.ROUTE_CACHE_TTL_S = 120
    settings.CACHES = caches_for(f"127.0.0.1:{_port()}")
    router_memo.clear()
    began = time.monotonic()
    for i in range(200):
        router_memo.put(f"n{i}", ANSWER)
        assert router_memo.get(f"n{i}") is None
    assert time.monotonic() - began < 2
    assert router_memo.size() == 0


def test_a_memcached_that_hangs_costs_little(settings) -> None:
    """One that takes the connection and never answers: each call gives up in a quarter second,
    and the client then leaves it alone."""
    with socket.create_server(("127.0.0.1", 0)) as hung:
        settings.ROUTE_CACHE_TTL_S = 120
        settings.CACHES = caches_for(f"127.0.0.1:{hung.getsockname()[1]}")
        router_memo.clear()
        began = time.monotonic()
        for i in range(200):
            assert router_memo.get(f"n{i}") is None
        assert time.monotonic() - began < 2


def test_a_slow_memcached_is_left_alone_for_a_while(settings, monkeypatch) -> None:
    now = [1000.0]
    asked = []

    class Slow:
        def get_many(self, names):
            asked.append(names)
            now[0] += router_memo.SHARED_SLOW_S * 2
            return {}

    monkeypatch.setattr(router_memo, "_clock", lambda: now[0])
    monkeypatch.setattr(router_memo, "_shared", Slow)
    router_memo.clear()
    for _ in range(50):
        assert router_memo.get("n") is None
    assert len(asked) == router_memo.SHARED_SLOW_RUN
    now[0] += router_memo.SHARED_REST_S
    router_memo.get("n")
    assert len(asked) == router_memo.SHARED_SLOW_RUN + 1
    router_memo.clear()


@pytest.mark.django_db
def test_a_graph_just_swapped_keeps_nothing_until_its_router_has_restarted() -> None:
    """The row is written before the router restarts, so for a while its answers are still the
    map before's, under the new build's name."""
    from core.models import ValhallaUpstream

    ValhallaUpstream.objects.all().delete()
    for variant in ("standard", "weekend"):
        ValhallaUpstream.objects.create(variant=variant, url="http://r", build_id="b2")
    long_ago = timezone.now() - timedelta(seconds=router_memo.SETTLE_S + 1)
    ValhallaUpstream.objects.filter(variant="weekend").update(updated_at=long_ago)
    assert list(router_memo._read_stamps()) == ["weekend"]


def test_a_workers_own_answers_are_swept_when_they_expire(settings, monkeypatch) -> None:
    """Where no cache is shared, a quiet worker keeps none past its life."""
    settings.ROUTE_CACHE_TTL_S = 120
    now = [1000.0]
    timers = []
    monkeypatch.setattr(router_memo, "_clock", lambda: now[0])
    monkeypatch.setattr(route_cache, "_later", lambda delay, run: timers.append((delay, run)))
    monkeypatch.setattr(router_memo, "_sweep_at", None)
    router_memo.clear()
    router_memo.put("a", ANSWER)
    now[0] += 60
    router_memo.put("b", ANSWER)
    assert router_memo.get("a") == ANSWER, "a read does not make it last longer"
    assert [delay for delay, _ in timers] == [120]
    now[0] += 60
    timers.pop()[1]()
    assert router_memo.size() == 1 and [delay for delay, _ in timers] == [60]
    now[0] += 60
    timers.pop()[1]()
    assert router_memo.size() == 0 and timers == []


def test_a_workers_own_answers_have_both_lives(settings, monkeypatch) -> None:
    settings.ROUTE_CACHE_TTL_S = 120
    now = [1000.0]
    timers = []
    monkeypatch.setattr(router_memo, "_clock", lambda: now[0])
    monkeypatch.setattr(route_cache, "_later", lambda delay, run: timers.append((delay, run)))
    monkeypatch.setattr(router_memo, "_sweep_at", None)
    router_memo.clear()
    with router_memo.keeping(True):
        router_memo.put("picked", ANSWER)
    router_memo.put("live", ANSWER)
    assert [delay for delay, _ in timers] == [1800, 120], "the live one's sweep does not wait"
    now[0] += 120
    timers.pop()[1]()
    assert router_memo.size() == 1 and router_memo.get("picked") == ANSWER
    now[0] += 1680
    for _, run in list(timers):
        run()
    assert router_memo.size() == 0
