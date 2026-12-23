"""The api's gunicorn hook: a worker grown past its resident limit is retired after its request,
but not while a later look for a calmer route runs in it (src/config/gunicorn_conf.py)."""

from __future__ import annotations

import logging
import sys
import threading
import types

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


@pytest.fixture
def rss(monkeypatch):
    """Stand the worker's resident set in, in MB."""
    held = {"mb": 0}
    monkeypatch.setattr(gunicorn_conf, "_rss_bytes", lambda: held["mb"] * MB)
    monkeypatch.delenv("GUNICORN_RECYCLE_RSS_MB", raising=False)
    return held


@pytest.fixture
def no_look(monkeypatch):
    monkeypatch.setitem(sys.modules, "core.calmer_later", types.SimpleNamespace(_running=set()))


def _after_request() -> _Worker:
    worker = _Worker()
    gunicorn_conf.post_request(worker, None, {}, None)
    return worker


def test_a_worker_over_the_limit_is_retired(rss, no_look) -> None:
    rss["mb"] = 301
    assert _after_request().alive is False


def test_a_worker_at_or_under_the_limit_keeps_serving(rss, no_look) -> None:
    rss["mb"] = 300
    assert _after_request().alive is True
    rss["mb"] = 170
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
    monkeypatch.setenv("GUNICORN_RECYCLE_RSS_MB", "500")
    assert _after_request().alive is True
    monkeypatch.setenv("GUNICORN_RECYCLE_RSS_MB", "350")
    assert _after_request().alive is False
    monkeypatch.setenv("GUNICORN_RECYCLE_RSS_MB", "0")  # off
    assert _after_request().alive is True


def test_an_unknown_resident_set_retires_nothing(no_look, monkeypatch) -> None:
    monkeypatch.setattr(gunicorn_conf, "_rss_bytes", lambda: None)
    assert _after_request().alive is True


def test_a_worker_already_leaving_is_left_alone(rss, no_look) -> None:
    rss["mb"] = 900
    worker = _Worker()
    worker.alive = False  # --max-requests, or a shutdown
    gunicorn_conf.post_request(worker, None, {}, None)
    assert worker.alive is False


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="/proc is Linux's")
def test_the_resident_set_is_read_from_proc() -> None:
    got = gunicorn_conf._rss_bytes()
    assert got is not None and 1 * MB < got < 64 * 1024 * MB


def test_the_module_sets_no_gunicorn_setting_but_the_hook() -> None:
    # gunicorn applies every module-level name that is one of its settings; the entrypoint's
    # flags are the rest.
    gunicorn_config = pytest.importorskip("gunicorn.config")
    known = gunicorn_config.Config().settings
    assert {name for name in vars(gunicorn_conf) if name in known} == {
        "post_worker_init",
        "pre_request",
        "post_request",
    }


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
