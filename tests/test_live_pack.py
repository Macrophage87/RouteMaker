"""One packed copy of each agency's predictions for every api worker (core.live_pack, and
core.live_arrivals.Feeds with `shared`). Each `worker` below is a `Feeds` with nothing in memory, as
another process of the api is."""

from __future__ import annotations

import gc
import mmap
import os
import signal
import subprocess
import sys
import threading
import time
import weakref
from dataclasses import replace
from pathlib import Path

import pytest
from test_live_arrivals import (
    BUSTIME,
    CONFIGS,
    NOW,
    SECRET,
    URL,
    Clock,
    Fetcher,
    feed,
    stop,
    trip,
)

from core import live_arrivals, live_pack

CLIENT = live_arrivals.client  # the api's own, before conftest puts another in its place
CONFIG = CONFIGS["wmata-bus"]
SOON = int(NOW) + 120
FIRST = feed(trip("b1", stop("1002", SOON), stop("1003", SOON + 60)))
SECOND = feed(trip("b2", stop("1001", SOON), stop("1003", SOON + 90)))


@pytest.fixture
def folder(tmp_path) -> Path:
    path = tmp_path / "live"
    path.mkdir()
    return path


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def worker(folder, clock):
    def one(fetch, config=CONFIG, where=lambda: folder):
        shared = live_pack.Shared(where)
        return live_arrivals.Feeds(fetch, clock, lambda: {"x": config}, lambda: NOW, shared)

    return one


def packs(folder: Path) -> list[Path]:
    return sorted(folder.glob("*.pack"))


def said(reading) -> dict:
    return dict(reading.at_stop)


# --- The pack ---------------------------------------------------------------------------------


def test_a_pack_answers_with_each_stops_predictions_and_each_trips_way() -> None:
    body = feed(
        trip("t0", stop("1001", SOON), canceled=True),
        trip("t1", stop("é", SOON), stop("1002", SOON + 60, skipped=True), stop("1003")),
        trip("t2", route=""),
        trip("t3", stop("1001", SOON + 5), stop("é", SOON + 9), stop("", SOON), route="1001"),
    )
    reading = live_pack.packed(body)
    assert said(reading) == {"é": [(SOON, 0, 0), (SOON + 9, 2, 1)], "1001": [(SOON + 5, 2, 0)]}
    assert "1002" not in reading.at_stop and "nowhere" not in reading.at_stop
    assert reading.at_stop.get("B10") is None  # a route's id is no stop's
    # A stop with nothing to say of it still says where the trip goes.
    assert reading.trip(0) == live_pack.Trip("B10", True, ("é", "1002", "1003"))
    assert reading.trip(2) == live_pack.Trip("1001", True, ("1001", "é", ""))
    assert reading.timestamp == NOW
    assert said(live_pack.packed(feed())) == {}


def test_a_time_no_clock_has_is_no_prediction() -> None:
    body = feed(trip("t", stop("1001", -5), stop("1002", 1 << 40), stop("1003", SOON)))
    assert said(live_pack.packed(body)) == {"1003": [(SOON, 0, 2)]}


def test_a_large_feeds_pack_is_small() -> None:
    """The point of it: these 32,000 calls took about 10 MB as Python objects."""
    calls = [
        [stop(str(5000 + (t * 7 + s) % 2000), SOON + s) for s in range(16)] for t in range(2000)
    ]
    data = live_pack.packed(feed(*(trip(f"t{i}", *c) for i, c in enumerate(calls)))).data
    assert len(data) < 32_000 * 14


@pytest.mark.parametrize("cut", [0, 7, 40, -1])
def test_part_of_a_pack_is_refused(cut) -> None:
    with pytest.raises(live_pack.Damaged):
        live_pack.Index(live_pack.packed(FIRST).data[:cut])


# --- One fetch for every worker ---------------------------------------------------------------


def test_one_worker_fetches_and_the_others_map_its_reading(worker, clock, folder) -> None:
    fetch = Fetcher(FIRST)
    workers = [worker(fetch) for _ in range(6)]
    readings = [w.reading(CONFIG) for w in workers]
    assert len(fetch.asked) == 1 and len(packs(folder)) == 1
    assert all(said(r) == said(live_pack.packed(FIRST)) for r in readings)
    # Every one of them, the fetcher's too, is the file's own pages and none of the worker's.
    assert all(isinstance(r.data.obj, mmap.mmap) for r in readings)
    # The time each may keep it is counted from the fetch, not from when it was mapped.
    clock.now += live_arrivals.CACHE_TTL_S - 1
    assert said(worker(fetch).reading(CONFIG)) and len(fetch.asked) == 1
    clock.now += 2
    fetch.body = SECOND
    assert all("1001" in w.reading(CONFIG).at_stop for w in reversed(workers))
    assert len(fetch.asked) == 2 and len(packs(folder)) == 1


def test_a_failure_pauses_every_worker_and_leaves_them_the_last_reading(worker, clock) -> None:
    fetch = Fetcher(FIRST)
    assert worker(fetch).reading(CONFIG)
    clock.now += live_arrivals.CACHE_TTL_S + 1
    fetch.body = live_arrivals.Unavailable("feeds.example.org: HTTP 500")
    for _ in range(3):
        assert "1002" in worker(fetch).reading(CONFIG).at_stop
    assert len(fetch.asked) == 2
    clock.now += live_arrivals.FAILURE_PAUSE_S + 1
    worker(fetch).reading(CONFIG)
    assert len(fetch.asked) == 3


def test_a_feed_that_refuses_our_key_is_left_longer_by_every_worker(
    worker, clock, monkeypatch
) -> None:
    # Swiftly, 2026-12-29: one key, allowed one of its five feeds and refused (403) the others.
    monkeypatch.setenv("EXAMPLE_FEED_KEY", "k-123")
    keyed = replace(CONFIG, key_env="EXAMPLE_FEED_KEY", key_header="api_key")
    for config, status, pause in (
        (keyed, 403, live_arrivals.KEY_PAUSE_S),
        (keyed, 429, live_arrivals.KEY_PAUSE_S),
        (keyed, 500, live_arrivals.FAILURE_PAUSE_S),
        (CONFIG, 403, live_arrivals.FAILURE_PAUSE_S),  # no key to refuse
    ):
        fetch = Fetcher(live_arrivals.Refused(f"feeds.example.org: HTTP {status}", status))
        clock.now += live_arrivals.KEY_PAUSE_S + 1
        assert worker(fetch).reading(config) is None
        clock.now += pause - 1
        assert worker(fetch).reading(config) is None and len(fetch.asked) == 1, status
        clock.now += 2
        worker(fetch).reading(config)
        assert len(fetch.asked) == 2, status


def test_a_replaced_reading_is_let_go_at_once(worker, clock) -> None:
    """Not when Python next looks for cycles: it would keep the old file's pages till then."""
    mine = worker(Fetcher(FIRST))
    gc.disable()
    try:
        old = weakref.ref(mine.reading(CONFIG))
        assert said(old())
        clock.now += live_arrivals.CACHE_TTL_S + 1
        assert mine.reading(CONFIG) and old() is None
    finally:
        gc.enable()


def test_a_time_from_before_the_machine_started_is_not_taken_as_now(worker, clock) -> None:
    fetch = Fetcher(FIRST)
    worker(fetch).reading(CONFIG)
    clock.now = 5.0
    worker(fetch).reading(CONFIG)
    assert len(fetch.asked) == 2


# --- While another worker fetches ---------------------------------------------------------------


def test_while_a_worker_fetches_the_others_answer_from_the_last_reading(worker, clock) -> None:
    started, release = threading.Event(), threading.Event()

    def slow(url, headers, timeout):
        started.set()
        release.wait(10)
        return SECOND

    others = Fetcher(FIRST)
    seen = worker(others)
    seen.reading(CONFIG)
    clock.now += live_arrivals.CACHE_TTL_S + 1
    fetching = threading.Thread(target=worker(slow).reading, args=(CONFIG,))
    fetching.start()
    assert started.wait(10)
    # One that had read the feed, and one that never had: neither waits, nor fetches.
    asked = time.monotonic()
    for one in (seen, worker(others)):
        assert "1002" in one.reading(CONFIG, wait_s=5).at_stop
    assert time.monotonic() - asked < 2
    assert len(others.asked) == 1
    release.set()
    fetching.join(10)
    assert "1001" in seen.reading(CONFIG).at_stop and len(others.asked) == 1


def test_with_no_reading_yet_a_worker_waits_for_the_one_fetching(worker) -> None:
    started, release = threading.Event(), threading.Event()

    def slow(url, headers, timeout):
        started.set()
        release.wait(10)
        return FIRST

    fetching = threading.Thread(target=worker(slow).reading, args=(CONFIG,))
    fetching.start()
    assert started.wait(10)
    second = Fetcher(FIRST)
    assert worker(second).reading(CONFIG, wait_s=0.1) is None  # no longer than it may
    threading.Timer(0.2, release.set).start()
    assert "1002" in worker(second).reading(CONFIG, wait_s=10).at_stop
    fetching.join(10)
    assert second.asked == []


def test_a_worker_killed_while_fetching_holds_up_no_other(worker, folder) -> None:
    code = """
import sys, time
from pathlib import Path
from core import live_pack
feed = live_pack.Shared(lambda: Path(sys.argv[1])).feed(sys.argv[2])
assert feed.lock()
print("locked", flush=True)
time.sleep(60)
"""
    env = {**os.environ, "PYTHONPATH": str(Path(live_pack.__file__).parents[1])}
    with subprocess.Popen(
        [sys.executable, "-c", code, str(folder), URL], stdout=subprocess.PIPE, env=env
    ) as other:
        assert other.stdout.readline() == b"locked\n"
        fetch = Fetcher(FIRST)
        assert worker(fetch).reading(CONFIG, wait_s=0) is None and fetch.asked == []
        other.send_signal(signal.SIGKILL)
        other.wait(10)
        assert worker(fetch).reading(CONFIG, wait_s=0) and len(fetch.asked) == 1


# --- Shared files that are missing, damaged or not to be had ------------------------------------


def flip(path: Path) -> None:
    data = bytearray(path.read_bytes())
    data[-1] ^= 1
    path.write_bytes(data)


@pytest.mark.parametrize(
    "spoil",
    [
        flip,
        lambda path: path.write_bytes(path.read_bytes()[:-9]),
        lambda path: path.write_bytes(b""),
        lambda path: path.write_bytes(b"another version's" * 9),
        lambda path: path.unlink(),
    ],
)
def test_a_damaged_or_missing_reading_is_fetched_again(worker, folder, spoil) -> None:
    fetch = Fetcher(FIRST)
    worker(fetch).reading(CONFIG)
    (path,) = packs(folder)
    # (Replaced, not written over: a worker's own mapped copy is never changed under it.)
    spoiled = folder / "spoiled"
    spoiled.write_bytes(path.read_bytes())
    spoil(spoiled)
    path.unlink()
    if spoiled.exists():
        spoiled.replace(path)
    assert "1002" in worker(fetch).reading(CONFIG).at_stop
    assert len(fetch.asked) == 2
    assert "1002" in worker(fetch).reading(CONFIG).at_stop and len(fetch.asked) == 2


def test_with_no_folder_each_worker_keeps_its_own(worker, clock, caplog) -> None:
    def none() -> Path:
        raise PermissionError("not this user's own")

    fetch = Fetcher(FIRST)
    workers = [worker(fetch, where=none) for _ in range(2)]
    for _ in range(3):
        assert all("1002" in w.reading(CONFIG).at_stop for w in workers)
    assert len(fetch.asked) == 2
    clock.now += live_arrivals.CACHE_TTL_S + 1
    assert workers[0].reading(CONFIG) and len(fetch.asked) == 3
    assert caplog.text.count("not shared") == 2  # said once a worker


def test_a_full_disk_leaves_each_worker_its_own_reading(worker, folder, clock, monkeypatch) -> None:
    fetch = Fetcher(FIRST)
    worker(fetch).reading(CONFIG)
    clock.now += live_arrivals.CACHE_TTL_S + 1

    def full(self, data):
        self.touch()
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(Path, "write_bytes", full)
    fetch.body = SECOND
    first, second = worker(fetch), worker(fetch)
    # The old reading is not passed off as the new one.
    assert "1001" in first.reading(CONFIG).at_stop and "1001" in second.reading(CONFIG).at_stop
    assert len(fetch.asked) == 3
    assert "1001" in first.reading(CONFIG).at_stop and len(fetch.asked) == 3
    assert not packs(folder) and not list(folder.glob("*.part"))


# --- What is kept, and for how long -------------------------------------------------------------


def test_the_files_name_no_address_key_or_station(worker, folder, settings) -> None:
    settings.MTA_BUS_API_KEY = SECRET
    assert worker(Fetcher(FIRST), BUSTIME).reading(BUSTIME)
    kept = b"".join(p.name.encode() + p.read_bytes() for p in folder.iterdir())
    assert len(list(folder.iterdir())) == 2 and b"1002" in kept
    for word in (b"s3cret", b"obanyc", b"key", b"wmata", b"b1"):
        assert word not in kept
    # SEPTA's answer is one station's: no file says that it was asked for, or when.
    for path in folder.iterdir():
        path.unlink()
    septa = live_arrivals.FeedConfig(
        "septa", "https://rail.example.org/x?station=Jefferson", "", kind="septa-rail"
    )
    assert worker(Fetcher(b'{"Jefferson": []}'), septa).reading(septa)
    assert list(folder.iterdir()) == []


def test_a_feed_no_card_asks_for_is_deleted_at_the_next_fetch(worker, folder, clock) -> None:
    other = live_arrivals.FeedConfig("other", "https://feeds.example.org/other", "")
    worker(Fetcher(FIRST)).reading(CONFIG)
    (old,) = packs(folder)
    clock.now += live_arrivals.STALE_S - 1
    worker(Fetcher(FIRST), other).reading(other)
    assert len(packs(folder)) == 2
    clock.now += live_arrivals.CACHE_TTL_S + 1
    # Not while a worker is fetching it, whose lock would go with it.
    with live_pack.Shared(lambda: folder).feed(URL) as fetching:
        assert fetching.lock()
        worker(Fetcher(FIRST), other).reading(other)
        assert old.exists()
    clock.now += live_arrivals.CACHE_TTL_S + 1
    worker(Fetcher(FIRST), other).reading(other)
    assert not old.exists() and old.with_suffix(".tried").read_bytes() == b""


def test_the_api_shares_its_readings_in_a_folder_of_its_own(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(live_arrivals.transit.tempfile, "gettempdir", lambda: str(tmp_path))
    with CLIENT._shared.feed(URL):
        (made,) = tmp_path.iterdir()
    assert made.name == f"routemaker-live-{os.getuid()}" and made.stat().st_mode & 0o777 == 0o700


def test_a_worker_waits_for_a_fetch_rather_than_take_a_reading_too_old_to_show(folder) -> None:
    now, started, go = [1000.0], threading.Event(), threading.Event()

    def worker(fetch):
        return live_arrivals.Feeds(
            fetch, lambda: now[0], lambda: {"x": CONFIG}, lambda: NOW + now[0] - 1000,
            live_pack.Shared(lambda: folder),
        )  # fmt: skip

    def slow(*_asked):
        started.set()
        assert go.wait(10)
        return feed(trip("b2", stop("1001", SOON)), made=NOW + 600)

    worker(Fetcher(FIRST)).reading(CONFIG)
    now[0] += 600
    first = threading.Thread(target=worker(slow).reading, args=(CONFIG,))
    first.start()
    assert started.wait(10)
    release = threading.Timer(0.3, go.set)
    release.start()
    found = worker(pytest.fail).reading(CONFIG)
    first.join(10)
    assert found.timestamp == NOW + 600


def test_a_new_reading_leaves_the_one_still_mapped_whole(worker, clock, folder) -> None:
    held = worker(Fetcher(FIRST)).reading(CONFIG)
    before, was = said(held), packs(folder)[0].stat().st_ino
    clock.now += live_arrivals.CACHE_TTL_S + 1
    shorter = feed(trip("b3", stop("1", SOON)))
    assert said(worker(Fetcher(shorter)).reading(CONFIG)) != before
    assert said(held) == before and packs(folder)[0].stat().st_ino != was


def test_what_a_worker_killed_in_its_first_fetch_left_is_deleted(worker, folder) -> None:
    (folder / "gone.tried").touch()
    (folder / "gone.pack").write_bytes(b"x")
    (folder / "gone.part").write_bytes(b"x")
    worker(Fetcher(FIRST)).reading(CONFIG)
    assert [p.name for p in folder.glob("gone.*")] == ["gone.tried"]
