"""The packed schedule (core.transit_pack) answers as one held as plain lists does, and one pack is
made for all the api's processes."""

from __future__ import annotations

import fcntl
import io
import json
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import UTC, date, datetime
from pathlib import Path

import pytest
from test_transit import BALTIMORE, CAPITOL_HILL, DOWNTOWN, NOMA, at, doc_from, plan_bike

from core import transit, transit_pack

DAY = date(2026, 9, 30)
NOON = at(2026, 9, 30, 12, 0)
WORLD = (-180, -90, 180, 90)


@pytest.fixture(autouse=True)
def folder(tmp_path, monkeypatch) -> Path:
    """A temporary folder of this test's own, and nothing read before."""
    monkeypatch.setattr(transit.tempfile, "gettempdir", lambda: str(tmp_path))
    monkeypatch.setattr(transit, "_stored_built", lambda: None)
    monkeypatch.setattr(transit, "_loaded", None)
    monkeypatch.setattr(transit, "_broken", {})
    return tmp_path / f"routemaker-transit-{os.getuid()}"


def without(doc: dict, system: str) -> dict:
    """`doc` with a system's timetable ended before DAY."""
    row = next(s for s in doc["systems"] if s["id"] == system)
    return {
        **doc,
        "systems": [{**s, "last_day": "2026-09-29"} if s is row else s for s in doc["systems"]],
    }


def two_of(doc: dict) -> dict:
    """`doc` with its second system's rows gone, so that what follows is renumbered."""
    return without(without(doc, "wmata-bus"), "wmata-rail")


def same(a: transit.Schedule, b: transit.Schedule) -> bool:
    """Equal, their notes by their words."""
    return a.note == b.note and replace(a, said=()) == replace(b, said=())


def installed(tmp_path: Path, doc: dict) -> Path:
    path = tmp_path / "transit-schedule.json"
    path.write_text(json.dumps(doc))
    return path


@pytest.fixture(params=["whole", "no bus", "typical Metro"])
def pair(request, tmp_path, monkeypatch) -> tuple[transit.Schedule, transit.Schedule]:
    """The schedule in force on DAY, packed and as plain lists."""
    doc = {"whole": dict, "no bus": lambda d: without(d, "wmata-bus"), "typical Metro": two_of}[
        request.param
    ](doc_from())
    path = installed(tmp_path, doc)
    packed = transit.load(path, DAY)
    monkeypatch.setattr(transit, "_loaded", None)
    monkeypatch.setattr(
        transit, "_copy", lambda path, key: (key, transit.parse_json(path.open("rb")))
    )
    listed = transit.load(path, DAY)
    assert packed.packed is not None and listed.packed is None
    return packed, listed


def test_every_row_and_index_is_the_lists(pair) -> None:
    packed, listed = pair
    assert same(packed, listed)
    assert [s.index for s in packed.stops] == list(range(len(listed.stops)))
    for stop in listed.stops:
        assert packed.at_stop.get(stop.index, ()) == listed.at_stop.get(stop.index, ())
        for boarding in (True, False):
            assert packed.serves(stop.index, boarding) == listed.serves(stop.index, boarding)
        for stop_id in (*stop.ids, "none"):
            assert packed.stop_by_id(stop.system, stop_id) == listed.stop_by_id(
                stop.system, stop_id
            )
        assert packed.near(stop.point, 900) == listed.near(stop.point, 900)
        assert packed.near(stop.point, 9000, 400) == listed.near(stop.point, 9000, 400)
    for system in packed.systems:
        ours = [stop for stop in listed.stops if stop.system == system.index]
        assert packed.stops_of(system.index) == listed.stops_of(system.index) == ours
    assert list(packed.rail_stops()) == list(listed.rail_stops())
    assert packed.stops[-1] == listed.stops[-1] and packed.stops[2:5] == listed.stops[2:5]
    with pytest.raises(IndexError):
        packed.stops[len(listed.stops)]


def test_every_answer_is_the_lists(pair) -> None:
    packed, listed = pair
    for box, zoom in ((WORLD, 16), (WORLD, 12), ((-77.05, 38.85, -76.95, 38.95), 16)):
        assert transit.map_stops(packed, box, zoom) == transit.map_stops(listed, box, zoom)
    for when in (NOON, at(2026, 10, 3, 9, 0), at(2026, 10, 1, 1, 30)):
        moment = transit.moment_of(when)
        assert transit.closed_stations(packed, moment) == transit.closed_stations(listed, moment)
        for a, b in ((CAPITOL_HILL, DOWNTOWN), (NOMA, BALTIMORE)):
            assert plan_bike(packed, a, b, when) == plan_bike(listed, a, b, when)
    points = [stop.point for stop in listed.stops]
    for point in points:
        for bus in (True, False):
            assert transit.station_times(packed, point, NOON, bus) == transit.station_times(
                listed, point, NOON, bus
            )
    rail = [stop.point for stop in listed.rail_stops()][:3]
    assert same(*(transit.with_elevators_out(s, rail) for s in pair))
    assert same(packed, listed), "an elevator out is that copy's alone"
    sunday = [transit.with_metro_day(s, DAY, "sunday") for s in pair]
    assert same(*sunday)


def test_an_id_two_stops_share_is_the_last_ones(tmp_path) -> None:
    doc = doc_from()
    first, last = [s for s in doc["stops"] if s["system"] == 0][:2]
    first["ids"], last["ids"] = ["one", "both"], ["both", "other"]
    listed = transit.parse(doc)
    packed = transit._read(installed(tmp_path, doc))
    assert packed.packed is not None and listed.packed is None
    for stop_id in ("one", "both", "other"):
        assert packed.stop_by_id(0, stop_id) == listed.stop_by_id(0, stop_id)
    assert packed.stop_by_id(0, "both").index == 1


def test_the_map_stops_are_cut_at_their_most(pair, monkeypatch) -> None:
    monkeypatch.setattr(transit, "MAP_STOPS_MAX", 2)
    packed, listed = pair
    found = transit.map_stops(packed, WORLD, 16)
    assert found == transit.map_stops(listed, WORLD, 16)
    assert found[1] and len(found[0]) == 2


def test_one_process_packs_and_the_next_only_maps(tmp_path, monkeypatch, folder) -> None:
    path = installed(tmp_path, doc_from())
    first = transit._read(path)
    assert len(list(folder.glob("*.pack"))) == 1
    monkeypatch.setattr(transit, "pack", lambda *_: pytest.fail("packed again"))
    monkeypatch.setattr(transit, "_loaded", None)
    second = transit._read(path)
    assert second is not first and second == first


def test_a_damaged_pack_is_made_again(tmp_path, monkeypatch, folder) -> None:
    path = installed(tmp_path, doc_from())
    transit._read(path)
    (pack,) = folder.glob("*.pack")
    for body in (b"", bytes(pack.stat().st_size), pack.read_bytes()[:-9]):
        pack.write_bytes(body)
        monkeypatch.setattr(transit, "_loaded", None)
        assert transit._read(path) == transit.with_typical_metro(transit.parse(doc_from()))


def test_a_schedule_being_packed_elsewhere_leaves_the_one_held_in_use(tmp_path, folder) -> None:
    path = installed(tmp_path, doc_from())
    old = transit._read(path)
    path.write_text(json.dumps({**doc_from(), "built": "2026-12-01T00:00:00-05:00"}))
    key = transit._copies(path)[0]
    with (folder / transit._pack_name(path, key)).with_suffix(".lock").open("w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        assert transit._read(path) is old
    new = transit._read(path)
    assert new is not old and new == old


def test_a_new_worker_uses_the_pack_before_while_another_packs(
    tmp_path, monkeypatch, folder
) -> None:
    path = installed(tmp_path, doc_from())
    old = transit._read(path)
    path.write_text(json.dumps({**two_of(doc_from()), "built": "2026-12-01T00:00:00-05:00"}))
    key = transit._copies(path)[0]
    monkeypatch.setattr(transit, "_loaded", None)  # as a worker just forked
    with (folder / transit._pack_name(path, key)).with_suffix(".lock").open("w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        assert transit._read(path) == old
        assert transit._read(path) == old, "still packing"
    new = transit._read(path)
    assert new != old and transit._loaded == (key, new)


def stored_later(monkeypatch, *built: int) -> list[tuple]:
    """The database's copy, replaced by the next of `built` (days of December) each time it is
    opened, the last then staying; their keys."""
    keys = [("stored", datetime(2026, 12, n, tzinfo=UTC)) for n in built]
    left = keys[:]

    def opened(_path, _key):
        key = left.pop(0) if len(left) > 1 else left[0]
        return key, io.BytesIO(json.dumps(doc_from()).encode())

    monkeypatch.setattr(transit, "_opened", opened)
    return keys


def test_one_replaced_as_it_is_packed_waits_for_the_new_ones_lock(
    tmp_path, monkeypatch, folder
) -> None:
    """One process packs the new schedule; another, which last saw the one before it, opens the
    new one too. They hold different locks at first, and must not write one file at once."""
    (new,) = stored_later(monkeypatch, 2)
    old = ("stored", datetime(2026, 12, 1, tzinfo=UTC))
    real, packed = transit.pack, []
    begun, again = threading.Event(), threading.Event()

    def slow(doc, path):
        packed.append(path)
        if len(packed) > 1:
            again.set()
        begun.set()
        again.wait(0.5)  # the time the other has to go wrong
        real(doc, path)

    monkeypatch.setattr(transit, "pack", slow)
    with ThreadPoolExecutor(2) as pool:
        first = pool.submit(transit._packed, tmp_path, new)
        assert begun.wait(10)
        second = pool.submit(transit._packed, tmp_path, old)
        answers = [first.result(30), second.result(30)]
    assert len(packed) == 1
    assert [key for key, _schedule in answers] == [new, new]
    assert all(schedule == transit.parse(doc_from()) for _key, schedule in answers)
    assert not list(folder.glob("*.part"))


def test_one_replaced_as_it_is_packed_elsewhere_leaves_the_one_held_in_use(
    tmp_path, monkeypatch, folder
) -> None:
    held = transit._read(installed(tmp_path, doc_from()))
    (new,) = stored_later(monkeypatch, 2)
    whole = folder / transit._pack_name(tmp_path, new)
    whole.with_suffix(".part").write_bytes(b"half")
    monkeypatch.setattr(
        transit, "_copies", lambda _path: [("stored", datetime(2026, 12, 1, tzinfo=UTC))]
    )
    with whole.with_suffix(".lock").open("w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        assert transit._read(tmp_path) is held
        assert whole.with_suffix(".part").read_bytes() == b"half"


def test_one_replaced_at_every_try_is_held_as_before(tmp_path, monkeypatch, caplog) -> None:
    keys = stored_later(monkeypatch, *range(2, 3 + transit.PACK_TRIES))
    key, schedule = transit._copy(tmp_path, ("stored", datetime(2026, 12, 1, tzinfo=UTC)))
    assert key == keys[-1] and schedule.packed is None
    assert "is not packed" in caplog.text


def test_what_a_killed_process_left_half_written_is_deleted(tmp_path, folder) -> None:
    folder.mkdir(mode=0o700)
    left, being_written = folder / "left.part", folder / "now.part"
    for part in (left, being_written):
        part.write_bytes(b"half")
    hours_ago = time.time() - transit.PART_KEPT_S - 60
    os.utime(left, (hours_ago, hours_ago))
    transit._read(installed(tmp_path, doc_from()))
    assert list(folder.glob("*.part")) == [being_written]


def test_a_pack_deleted_while_it_is_read_stays_readable(tmp_path, folder) -> None:
    path = installed(tmp_path, doc_from())
    held = transit._read(path)
    for n in range(1, 4):
        path.write_text(json.dumps(doc_from()) + " " * n)
        transit._read(path)
    packs = list(folder.glob("*.pack"))
    assert len(packs) == transit.PACKS_KEPT
    for pack in packs:
        pack.unlink()
    assert held == transit.parse(doc_from())
    assert not list(folder.glob("*.part"))


@pytest.mark.parametrize("why", ["others may write there", "no room", "rows not by system"])
def test_a_schedule_that_cannot_be_packed_is_held_as_before(
    tmp_path, monkeypatch, folder, caplog, why
) -> None:
    doc = doc_from()
    if why == "others may write there":
        folder.mkdir()
        folder.chmod(0o777)
    elif why == "no room":

        def full(*_args):
            raise OSError(28, "No space left on device")

        monkeypatch.setattr(transit, "pack", full)
    else:
        doc["patterns"].append(doc["patterns"][0])
    schedule = transit._read(installed(tmp_path, doc))
    assert schedule.packed is None and schedule == transit.parse(doc)
    assert "is not packed" in caplog.text
    assert not list(folder.glob("*.part"))


def test_the_master_packs_and_holds_nothing(tmp_path, settings, folder) -> None:
    settings.TRANSIT_SCHEDULE_PATH = tmp_path / "transit-schedule.json"
    transit.preload()  # none is installed: nothing to do, and nothing said
    assert not folder.exists()
    installed(tmp_path, doc_from())
    transit.preload()
    assert len(list(folder.glob("*.pack"))) == 1 and transit._loaded is None


def test_a_worker_keeps_a_bounded_number_of_rows(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(transit_pack, "STOPS_KEPT", 3)
    schedule = transit._read(installed(tmp_path, doc_from()))
    assert len(list(schedule.stops)) > 3
    assert schedule.stops._make.cache_info().currsize == 3
