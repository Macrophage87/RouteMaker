"""The api's gunicorn hooks (src/config/gunicorn_conf.py): the data files are loaded once in the
master and the collector frozen before the fork; a worker grown past its limit of memory of its
own is retired after its request, but not while a later look for a calmer route runs in it."""

from __future__ import annotations

import atexit
import contextlib
import gc
import logging
import os
import sys
import threading
import time
import types
import weakref
from concurrent.futures import Future

import pytest

from config import gunicorn_conf

MB = 1024 * 1024


class _Worker:
    def __init__(self) -> None:
        self.alive = True
        self.log = logging.getLogger("test.gunicorn")


@pytest.fixture(autouse=True)
def fresh_state(monkeypatch):
    """The module's per-process state starts empty in each test."""
    monkeypatch.setattr(gunicorn_conf, "_worker", None)
    monkeypatch.setattr(gunicorn_conf, "_serving", False)
    monkeypatch.setattr(gunicorn_conf, "_retired_by_look", False)
    monkeypatch.setattr(gunicorn_conf, "_unmeasured_logged", False)


@pytest.fixture
def rss(monkeypatch):
    """Stand the worker's resident set in, in MB."""
    held = {"mb": 0}
    monkeypatch.setattr(gunicorn_conf, "_own_bytes", lambda: held["mb"] * MB)
    monkeypatch.delenv("GUNICORN_RECYCLE_OWN_MB", raising=False)
    return held


@pytest.fixture
def no_look(monkeypatch):
    monkeypatch.setitem(sys.modules, "core.calmer_later", types.SimpleNamespace(_running=set()))


def _after_request() -> _Worker:
    worker = _Worker()
    gunicorn_conf.post_request(worker, None, {}, None)
    return worker


def test_a_worker_over_the_limit_is_retired(rss, no_look) -> None:
    rss["mb"] = 251
    assert _after_request().alive is False


def test_a_worker_at_or_under_the_limit_keeps_serving(rss, no_look) -> None:
    rss["mb"] = 250
    assert _after_request().alive is True
    rss["mb"] = 94
    assert _after_request().alive is True


def test_a_worker_with_a_later_look_running_is_not_retired(rss, monkeypatch) -> None:
    rss["mb"] = 900
    monkeypatch.setitem(
        sys.modules, "core.calmer_later", types.SimpleNamespace(_running={object()})
    )
    assert _after_request().alive is True


def test_a_look_thread_not_yet_in_running_holds_the_worker_too(rss, no_look) -> None:
    # The look's thread is started before the request returns and adds itself to `_running` a
    # moment later (core.calmer_later._run): its thread is read as well.
    rss["mb"] = 900
    release = threading.Event()
    look = threading.Thread(target=release.wait, name="calmer-later", daemon=True)
    look.start()
    try:
        assert _after_request().alive is True
    finally:
        release.set()
        look.join()
    assert _after_request().alive is False


def test_the_limit_comes_from_the_environment(rss, no_look, monkeypatch) -> None:
    rss["mb"] = 400
    monkeypatch.setenv("GUNICORN_RECYCLE_OWN_MB", "500")
    assert _after_request().alive is True
    monkeypatch.setenv("GUNICORN_RECYCLE_OWN_MB", "350")
    assert _after_request().alive is False
    monkeypatch.setenv("GUNICORN_RECYCLE_OWN_MB", "0")  # off
    assert _after_request().alive is True


def test_an_unknown_own_memory_retires_nothing_and_is_logged_once(no_look, monkeypatch, caplog):
    monkeypatch.setattr(gunicorn_conf, "_own_bytes", lambda: None)
    with caplog.at_level(logging.WARNING):
        assert _after_request().alive is True
        assert _after_request().alive is True
    assert caplog.text.count("smaps_rollup") == 1


def test_a_worker_already_leaving_is_left_alone(rss, no_look) -> None:
    rss["mb"] = 900
    worker = _Worker()
    worker.alive = False  # --max-requests, or a shutdown
    gunicorn_conf.post_request(worker, None, {}, None)
    assert worker.alive is False


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="/proc is Linux's")
def test_the_memory_of_its_own_is_read_from_proc() -> None:
    got = gunicorn_conf._own_bytes()
    assert got is not None and 1 * MB < got < 64 * 1024 * MB


# A preloaded worker's /proc/self/smaps_rollup (trimmed): 412 MB resident, of which 52 MB its own.
_ROLLUP = """\
55d4c0a1e000-7ffd8a9f5000 ---p 00000000 00:00 0                          [rollup]
Rss:              421888 kB
Pss:              118272 kB
Shared_Clean:      30720 kB
Shared_Dirty:     337920 kB
Private_Clean:      4096 kB
Private_Dirty:     49152 kB
Referenced:       421888 kB
Anonymous:        391168 kB
Swap:                  0 kB
"""


def test_the_measure_is_the_private_pages_not_the_shared_ones() -> None:
    assert gunicorn_conf._private_kb(_ROLLUP) == 4096 + 49152


def test_a_rollup_without_both_private_lines_is_not_a_measure() -> None:
    assert gunicorn_conf._private_kb("Rss: 421888 kB\nPrivate_Dirty: 49152 kB\n") is None
    assert gunicorn_conf._private_kb("") is None


def test_no_rollup_is_no_measure_not_the_resident_set(monkeypatch) -> None:
    # With the app preloaded the resident set counts the pages shared with the master: every
    # worker would be over the limit.
    real_open = open

    def no_rollup(path, *args, **kwargs):
        if path == "/proc/self/smaps_rollup":
            raise FileNotFoundError(path)
        return real_open(path, *args, **kwargs)

    monkeypatch.setattr("builtins.open", no_rollup)
    assert gunicorn_conf._own_bytes() is None


def test_the_module_sets_no_gunicorn_setting_but_the_hook() -> None:
    # gunicorn applies every module-level name that is one of its settings; the entrypoint's
    # flags are the rest.
    gunicorn_config = pytest.importorskip("gunicorn.config")
    known = gunicorn_config.Config().settings
    assert {name for name in vars(gunicorn_conf) if name in known} == {
        "preload_app",
        "when_ready",
        "post_worker_init",
        "pre_request",
        "post_request",
        "worker_exit",
    }


@pytest.fixture(autouse=True)
def _own_gc_threshold():
    """`post_worker_init` sets the whole process's: put the test run's back."""
    before = gc.get_threshold()
    yield
    gc.set_threshold(*before)


def test_a_worker_collects_garbage_less_often() -> None:
    gunicorn_conf.post_worker_init(None)
    assert gc.get_threshold() == gunicorn_conf.GC_THRESHOLD == (50_000, 10, 10)


class _Plan:
    """What a finished plan leaves behind, held by the error of a call that was refused."""


def _plan_with_a_refused_call() -> weakref.ref:
    plan = _Plan()
    future = Future()
    future.set_exception(ValueError("no path"))
    with contextlib.suppress(ValueError):
        future.result()
    return weakref.ref(plan)


@pytest.mark.parametrize("ends", ["request", "look"])
def test_a_plan_held_by_a_refused_call_is_freed_as_it_ends(rss, no_look, ends) -> None:
    rss["mb"] = 1
    worker = _Worker()
    gunicorn_conf.post_worker_init(worker)
    try:
        gc.collect()
        left = _plan_with_a_refused_call()
        assert left() is not None, "the error's traceback holds it"
        made = [[] for _ in range(gunicorn_conf.GC_THRESHOLD[0] + 1)]  # as a plan's readings do
        del made
        if ends == "request":
            gunicorn_conf.post_request(worker, None, {}, None)
        else:
            gunicorn_conf.retire_after_look()
        assert left() is None
    finally:
        gunicorn_conf._worker = None


def test_a_small_request_is_not_followed_by_a_collection(rss, no_look, monkeypatch) -> None:
    rss["mb"] = 1
    ran = []
    monkeypatch.setattr(gunicorn_conf.gc, "get_count", lambda: (900, 0, 0))
    monkeypatch.setattr(gunicorn_conf.gc, "collect", lambda: ran.append(1))
    gunicorn_conf.post_request(_Worker(), None, {}, None)
    assert not ran


def test_the_app_is_preloaded() -> None:
    assert gunicorn_conf.preload_app is True


def test_the_master_loads_each_data_file_then_freezes(monkeypatch) -> None:
    called = []
    for module, name in gunicorn_conf.SHARED_LOADS:
        monkeypatch.setattr(f"{module}.{name}", lambda what=f"{module}.{name}": called.append(what))
    monkeypatch.setattr(gunicorn_conf, "_urlconf", lambda: called.append("urlconf"))
    monkeypatch.setattr(gunicorn_conf, "_catalogs", lambda: called.append("catalogs"))
    monkeypatch.setattr("django.db.connections.close_all", lambda: called.append("close"))
    monkeypatch.setattr(gc, "freeze", lambda: called.append("freeze"))
    gunicorn_conf.when_ready(types.SimpleNamespace(log=logging.getLogger("test.arbiter")))
    assert called == [
        *(f"{module}.{name}" for module, name in gunicorn_conf.SHARED_LOADS),
        "urlconf",
        "catalogs",
        "close",
        "freeze",
    ]


def test_the_loads_are_the_big_files_every_plan_or_tool_reads() -> None:
    assert {
        ("routemaker.restricted_sites", "sites"),
        ("core.barriers", "snapshot"),
        ("core.hillseek", "load"),
        ("core.intervals_near", "load"),
    } <= set(gunicorn_conf.SHARED_LOADS)


def test_a_load_that_fails_is_logged_and_the_rest_still_run(monkeypatch, caplog) -> None:
    called = []

    def missing():
        raise FileNotFoundError("climbs.json")

    for module, name in gunicorn_conf.SHARED_LOADS:
        monkeypatch.setattr(f"{module}.{name}", lambda what=name: called.append(what))
    monkeypatch.setattr("core.hillseek.load", missing)
    monkeypatch.setattr(gunicorn_conf, "_urlconf", lambda: None)
    monkeypatch.setattr(gunicorn_conf, "_catalogs", lambda: None)
    monkeypatch.setattr(gc, "freeze", lambda: called.append("freeze"))
    with caplog.at_level(logging.WARNING):
        gunicorn_conf.when_ready(types.SimpleNamespace(log=logging.getLogger("test.arbiter")))
    assert "Not preloaded: core.hillseek.load: climbs.json" in caplog.text
    assert "Traceback" not in caplog.text
    assert called[-1] == "freeze" and "spots" in called


def _socket_fds() -> int | None:
    """The sockets this process holds open, or None without /proc."""
    try:
        fds = os.listdir("/proc/self/fd")
    except OSError:
        return None
    count = 0
    for fd in fds:
        try:
            count += os.readlink(f"/proc/self/fd/{fd}").startswith("socket:")
        except OSError:  # the fd listdir itself held, closed since
            pass
    return count


def test_the_real_loads_open_no_connection_and_start_no_thread(monkeypatch) -> None:
    # What the master holds at the fork is shared by every worker: no thread, no open
    # database connection and no other socket may be among it.
    from django.db import connections

    monkeypatch.setattr(gc, "freeze", lambda: None)
    # Another test's sweep timer (core.weather, core.route_cache) may end or start its next here:
    # what those start is theirs.
    theirs = set(threading.enumerate()) - {threading.current_thread()}
    started = []
    start = threading.Thread.start

    def watched(thread: threading.Thread) -> None:
        (theirs.add if threading.current_thread() in theirs else started.append)(thread)
        start(thread)

    monkeypatch.setattr(threading.Thread, "start", watched)
    sockets = _socket_fds()
    gunicorn_conf.when_ready(types.SimpleNamespace(log=logging.getLogger("test.arbiter")))
    assert started == []
    assert all(connection.connection is None for connection in connections.all())
    if sockets is None:
        pytest.skip("no /proc/self/fd")
    assert _socket_fds() == sockets


@pytest.mark.django_db(transaction=True)
def test_the_master_reads_the_junction_medians_and_closes_its_connection(monkeypatch) -> None:
    from django.contrib.gis.geos import Point
    from django.db import connection

    from core import junction_raters
    from core.models import JunctionRater

    def rate(seconds: float) -> None:
        JunctionRater.objects.all().delete()
        JunctionRater.objects.create(
            junction="j1",
            node=1,
            location=Point(-77.0, 38.9, srid=4326),
            control="signal",
            cross_delay_s=seconds,
        )

    rate(30)
    monkeypatch.setattr(gc, "freeze", lambda: None)
    monkeypatch.setattr(junction_raters, "_memo", None)
    gunicorn_conf.when_ready(types.SimpleNamespace(log=logging.getLogger("test.arbiter")))
    assert connection.connection is None

    # A worker forked from it uses those medians, until other ratings are loaded.
    read = junction_raters._read_medians
    monkeypatch.setattr(junction_raters, "_read_medians", lambda: pytest.fail("read again"))
    assert junction_raters.medians() == {("signal", "cross"): 30.0}
    monkeypatch.setattr(junction_raters, "_read_medians", read)
    rate(50)
    assert junction_raters.medians() == {("signal", "cross"): 50.0}


def test_a_look_that_ends_retires_the_worker_it_grew(rss, no_look) -> None:
    rss["mb"] = 900
    worker = _Worker()
    gunicorn_conf._worker = worker
    try:
        gunicorn_conf.retire_after_look()
    finally:
        gunicorn_conf._worker = None
    assert worker.alive is False


def test_the_ending_look_does_not_count_its_own_thread(rss, no_look) -> None:
    rss["mb"] = 900
    worker = _Worker()
    gunicorn_conf._worker = worker
    look = threading.Thread(target=gunicorn_conf.retire_after_look, name=gunicorn_conf._LOOK_THREAD)
    try:
        look.start()
        look.join()
    finally:
        gunicorn_conf._worker = None
    assert worker.alive is False


def test_the_look_names_match_core_calmer_later() -> None:
    later = pytest.importorskip("core.calmer_later")
    assert later.LOOK_THREAD == gunicorn_conf._LOOK_THREAD
    assert isinstance(later._running, set)


def test_a_look_ending_mid_request_leaves_the_retire_to_post_request(rss, no_look) -> None:
    rss["mb"] = 900
    worker = _Worker()
    gunicorn_conf.post_worker_init(worker)
    gunicorn_conf.pre_request(worker, None)
    try:
        gunicorn_conf.retire_after_look()
        assert worker.alive is True
    finally:
        gunicorn_conf.post_request(worker, None, {}, None)
        gunicorn_conf._worker = None
    assert worker.alive is False


def test_a_new_look_started_after_a_look_retired_the_worker_keeps_it(rss, monkeypatch) -> None:
    rss["mb"] = 900
    later = types.SimpleNamespace(_running=set())
    monkeypatch.setitem(sys.modules, "core.calmer_later", later)
    worker = _Worker()
    gunicorn_conf.post_worker_init(worker)
    try:
        gunicorn_conf.retire_after_look()
        assert worker.alive is False
        later._running.add(object())  # a request raced in and started a new look
        gunicorn_conf.post_request(worker, None, {}, None)
    finally:
        gunicorn_conf._worker = None
    assert worker.alive is True


def _left(code) -> tuple[int, bytes]:
    """A forked child that leaves through the hook as gunicorn's worker does, by `sys.exit(code)`:
    its exit code, and what was written on the way."""
    read, write = os.pipe()
    pid = os.fork()
    if pid == 0:
        status = 99  # the hook did not end the process
        try:
            atexit.register(os.write, write, b"atexit ")
            threading.Thread(target=lambda: (time.sleep(0.1), os.write(write, b"thread "))).start()
            try:
                sys.exit(code)
            finally:
                gunicorn_conf.worker_exit(None, types.SimpleNamespace(pid=os.getpid()))
        finally:
            os._exit(status)
    os.close(write)
    with os.fdopen(read, "rb") as said:
        written = said.read()
    return os.waitstatus_to_exitcode(os.waitpid(pid, 0)[1]), written


def test_a_leaving_worker_joins_its_threads_and_skips_the_teardown() -> None:
    assert _left(0) == (0, b"thread atexit ")


def test_a_worker_that_could_not_start_leaves_as_before() -> None:
    assert _left(3)[0] == 99


def test_the_exit_hook_never_ends_the_master() -> None:
    # gunicorn calls it in the master for a worker that is already gone.
    try:
        sys.exit(0)
    except SystemExit:
        gunicorn_conf.worker_exit(None, types.SimpleNamespace(pid=os.getpid() + 1))
