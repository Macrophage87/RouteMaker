"""The matchers measured in forked workers give the serial answer bit for bit.

`conflate` and `conflate_blocks` cut the way list into slices, measure each slice in a
forked worker (`pipeline.forked`) when REBUILD_CONFLATION_WORKERS is above 1, and join
the slices in way order. Nothing about the arithmetic changes, so the result must be
the serial one exactly: the same matches, rejections and unmatched lines, in the same
order, every float to the last bit. Compared by `repr`, which writes every float in
full (shortest round trip) and every dict in its insertion order.

The fixture is a seeded synthetic street grid near the District: blocks split where OSM
and the agency split them differently, divided carriageways, a freeway over a street,
names that agree and disagree, trails and service ways, curving streets, and short
connector blocks that only the leftover-block pass covers.
"""

from __future__ import annotations

import dataclasses
import math
import os
import random
import signal
import threading
import time
from concurrent.futures.process import BrokenProcessPool

import pytest

from pipeline import conflation, forked, stage_timing
from pipeline.conflation import AgencyFeature, RoadFeature, conflate, conflate_blocks
from pipeline.rebuild import RebuildTimedOut
from routemaker.agency_roads import DC_AGENCY, RoadFacts

# The real count, before the `_cores` fixture stands in for it.
available_cores = forked.available_cores

ORIGIN_LON, ORIGIN_LAT = -77.02, 38.90
M_PER_DEG = 111_195.0

pytestmark = pytest.mark.skipif(not forked.can_fork(), reason="needs fork")


def pt(east: float, north: float) -> tuple[float, float]:
    return (
        ORIGIN_LON + east / (M_PER_DEG * math.cos(math.radians(ORIGIN_LAT))),
        ORIGIN_LAT + north / M_PER_DEG,
    )


def wobbly(rng: random.Random, a, b, vertices: int, noise_m: float, bend_m: float = 0.0):
    """A line from `a` to `b` (metres) with `vertices` points, noise and a gentle bend."""
    (x0, y0), (x1, y1) = a, b
    out = []
    for k in range(vertices):
        t = k / (vertices - 1)
        bend = bend_m * math.sin(math.pi * t)
        dx, dy = x1 - x0, y1 - y0
        length = math.hypot(dx, dy) or 1.0
        nx, ny = -dy / length, dx / length
        out.append(
            pt(
                x0 + dx * t + nx * bend + rng.uniform(-noise_m, noise_m),
                y0 + dy * t + ny * bend + rng.uniform(-noise_m, noise_m),
            )
        )
    return out


def street_grid(seed: int = 20261210):
    """(way entries, names, refs, highway classes, layers, count lines, blocks)."""
    rng = random.Random(seed)
    entries: list = []
    names: dict[int, str | None] = {}
    refs: dict[int, str | None] = {}
    highway: dict[int, str] = {}
    layers: dict[int, int] = {}
    counts: list[AgencyFeature] = []
    blocks: list[RoadFeature] = []
    way_id = 1000
    spacing = 160.0
    streets = 9

    def add_way(coords, name, cls="residential", trail=False, layer=0, ref=None):
        nonlocal way_id
        way_id += 1
        entries.append((way_id, coords, trail))
        names[way_id] = name
        refs[way_id] = ref
        highway[way_id] = cls
        layers[way_id] = layer

    for axis in ("ew", "ns"):
        for n in range(streets):
            name = f"{n + 1} {'ST' if axis == 'ew' else 'AVE'}"
            offset = n * spacing
            span = (streets - 1) * spacing

            def at(along, across=0.0, offset=offset, axis=axis):
                return (along, offset + across) if axis == "ew" else (offset + across, along)

            divided = n % 4 == 1
            # OSM: one way per block, a curve on some, both carriageways where divided.
            for k in range(streets - 1):
                a, b = k * spacing, (k + 1) * spacing
                bend = 6.0 if (n + k) % 5 == 0 else 0.0
                if divided:
                    add_way(wobbly(rng, at(a, 7), at(b, 7), 4, 0.5), name, "primary")
                    add_way(wobbly(rng, at(b, -7), at(a, -7), 4, 0.5), name, "primary")
                else:
                    cls = "service" if (n + k) % 7 == 0 else "residential"
                    add_way(wobbly(rng, at(a), at(b), 5, 0.5, bend), name, cls)
            # A trail beside some streets, a service way beside others.
            if n % 3 == 0:
                add_way(wobbly(rng, at(0, 15), at(span, 15), 12, 1.0), None, "path", trail=True)
            if n % 3 == 2:
                add_way(wobbly(rng, at(40, 11), at(span - 40, 11), 10, 1.0), None, "service")
            # Count lines broken at other places than OSM's, with survey noise: some long
            # corridor lines, some short stubs, some naming another street.
            cut = 0.0
            line_no = 0
            while cut < span:
                length = rng.choice((90.0, 250.0, 400.0, 700.0))
                end = min(span, cut + length)
                line_no += 1
                label = name if rng.random() < 0.6 else ("OTHER RD" if rng.random() < 0.3 else None)
                counts.append(
                    AgencyFeature(
                        feature_id=f"{axis}{n}-{line_no}",
                        coordinates=wobbly(rng, at(cut + 3), at(end - 3), 6, 2.0),
                        aadt=rng.choice((150, 900, 4_000, 12_000, 31_000)),
                        source=rng.choice(("locality", "state", "state")),
                        year=2020 + line_no % 4,
                        agency=rng.choice(("ddot", "mdot-sha", "vdot")),
                        name=label,
                        ref="MD 97" if n == 4 else None,
                    )
                )
                cut = end
            # Blocks: one per OSM block mostly, with a short connector now and then.
            for k in range(streets - 1):
                a, b = k * spacing, (k + 1) * spacing
                if k % 3 == 2:
                    mid = a + 74.0
                    pieces = [(a, mid), (mid, mid + 12.0), (mid + 12.0, b)]
                else:
                    pieces = [(a, b)]
                for p, (u, v) in enumerate(pieces):
                    block_name = name if rng.random() < 0.85 else "OTHER RD"
                    blocks.append(
                        RoadFeature(
                            feature_id=f"b-{axis}{n}-{k}-{p}",
                            coordinates=wobbly(rng, at(u), at(v), 3, 1.5),
                            facts=RoadFacts(
                                agency=DC_AGENCY,
                                name=block_name,
                                functional_class="Interstate" if n == 0 else None,
                            ),
                        )
                    )
    # A freeway over 3 ST, at layer 1, and its count line.
    add_way(
        wobbly(rng, (0, spacing * 2 + 3), (spacing * 8, spacing * 2 + 3), 20, 0.5),
        "WHITEHURST FWY",
        "motorway",
        layer=1,
    )
    counts.append(
        AgencyFeature(
            "fwy-1",
            wobbly(rng, (10, spacing * 2 + 2), (spacing * 8 - 10, spacing * 2 + 2), 9, 1.0),
            37_593,
            "state",
            2023,
            "ddot",
        )
    )
    return entries, names, refs, highway, layers, counts, blocks


def run_conflate(entries, names, refs, highway, layers, counts):
    return conflate(
        entries,
        counts,
        name_required={w for w, c in highway.items() if c == "service"},
        freeway={w for w, c in highway.items() if c == "motorway"},
        layers=layers,
        names={w: (names[w], refs[w]) for w in names},
    )


def run_blocks(entries, names, highway, blocks):
    return conflate_blocks(
        entries,
        blocks,
        names,
        name_required={w for w, c in highway.items() if c == "service"},
        name_free={w for w, c in highway.items() if c == "motorway"},
    )


@pytest.fixture(autouse=True)
def _cores(monkeypatch):
    """Eight cores, whatever the host has, so a forked test forks on a one-core runner."""
    monkeypatch.setattr(forked, "available_cores", lambda: 8)


@pytest.fixture
def parallel(monkeypatch):
    """Three forked workers on any list of two items or more, whatever the cores."""

    def use(workers: int) -> None:
        monkeypatch.setattr(conflation, "WORKERS", workers)
        monkeypatch.setattr(forked, "MIN_PARALLEL_ITEMS", 2)

    return use


@pytest.mark.parametrize("workers", [2, 3, 7])
def test_conflate_in_forked_workers_is_the_serial_answer_bit_for_bit(parallel, workers) -> None:
    entries, names, refs, highway, layers, counts, _blocks = street_grid()
    serial = run_conflate(entries, names, refs, highway, layers, counts)
    # The fixture exercises every part of the result, or the comparison proves little.
    assert len(serial.matched) > 50
    assert serial.rejected
    assert serial.unmatched_features
    assert any(m.feature_id == "fwy-1" for m in serial.matched.values())
    parallel(workers)
    forked_result = run_conflate(entries, names, refs, highway, layers, counts)
    assert repr(forked_result) == repr(serial)
    assert list(forked_result.matched) == list(serial.matched)


@pytest.mark.parametrize("workers", [2, 3, 7])
def test_conflate_blocks_in_forked_workers_is_the_serial_answer_bit_for_bit(
    parallel, workers
) -> None:
    entries, names, _refs, highway, _layers, _counts, blocks = street_grid()
    serial = run_blocks(entries, names, highway, blocks)
    assert len(serial.matched) > 50
    assert serial.unmatched_features
    parallel(workers)
    forked_result = run_blocks(entries, names, highway, blocks)
    assert repr(forked_result) == repr(serial)
    assert list(forked_result.matched) == list(serial.matched)


def test_the_leftover_blocks_in_forked_workers_are_the_serial_ones(parallel) -> None:
    """The short connectors win no probe of a way and are covered only by the leftover
    pass (`_covered_blocks`), which is sliced by block."""
    entries, names, _refs, highway, _layers, _counts, blocks = street_grid()
    serial = conflation._covered_blocks(
        blocks,
        {w: c for w, c, _t in entries},
        {w: () for w, _c, _t in entries},
        conflation.MAX_SEPARATION_M,
        conflation.BEARING_TOLERANCE_DEG,
        conflation.MIN_BLOCK_COVERAGE,
    )
    assert any("-1" == block_id[-2:] for block_id in serial)
    parallel(3)
    assert (
        conflation._covered_blocks(
            blocks,
            {w: c for w, c, _t in entries},
            {w: () for w, _c, _t in entries},
            conflation.MAX_SEPARATION_M,
            conflation.BEARING_TOLERANCE_DEG,
            conflation.MIN_BLOCK_COVERAGE,
        )
        == serial
    )


class _ParentsLine(list):
    """A way's line that only the parent may read: the forked workers read the packed
    copy (`conflation._WayView`), never the extract's own objects, whose pages a read
    would copy (its reference counts)."""

    parent = os.getpid()

    def _check(self) -> None:
        assert os.getpid() == _ParentsLine.parent, "a forked worker read the extract's line"

    def __iter__(self):
        self._check()
        return super().__iter__()

    def __getitem__(self, item):
        self._check()
        return super().__getitem__(item)

    def __len__(self) -> int:
        self._check()
        return super().__len__()


class _ParentsNames(dict):
    """The ways' names, which likewise only the parent may look up."""

    def get(self, key, default=None):
        assert os.getpid() == _ParentsLine.parent, "a forked worker looked up a way's name"
        return super().get(key, default)


def test_the_forked_workers_read_packed_ways_not_the_extracts_objects(parallel) -> None:
    """Neither the ways' lines and names nor the agency lines' coordinates are read in a
    worker, in either pass of `conflate` or `conflate_blocks` or the leftover blocks."""
    entries, names, refs, highway, layers, counts, blocks = street_grid()
    serial_counts = run_conflate(entries, names, refs, highway, layers, counts)
    serial_blocks = run_blocks(entries, names, highway, blocks)
    guarded = [(w, _ParentsLine(c), t) for w, c, t in entries]
    counts = [dataclasses.replace(f, coordinates=_ParentsLine(f.coordinates)) for f in counts]
    blocks = [dataclasses.replace(f, coordinates=_ParentsLine(f.coordinates)) for f in blocks]
    parallel(3)
    _ParentsLine.parent = os.getpid()
    counted = conflate(
        guarded,
        counts,
        name_required={w for w, c in highway.items() if c == "service"},
        freeway={w for w, c in highway.items() if c == "motorway"},
        layers=layers,
        names=_ParentsNames({w: (names[w], refs[w]) for w in names}),
    )
    assert repr(counted) == repr(serial_counts)
    assert repr(run_blocks(guarded, _ParentsNames(names), highway, blocks)) == repr(serial_blocks)


def test_a_packed_view_reads_as_the_ways_and_lookups_it_packs() -> None:
    entries, names, refs, highway, _layers, _counts, _blocks = street_grid()
    entries = entries + [(99, [(1.5, -2.25)]), (100, [], True)]
    service = {w for w, c in highway.items() if c == "service"}
    paired = {w: (names[w], refs[w]) for w in names}
    plain = conflation._WayView(entries, False, {"service": service}, {"names": paired})
    packed = conflation._WayView(entries, True, {"service": service}, {"names": paired})
    later_plain = plain.with_sets(odd={w for w, *_ in entries if w % 2})
    later_packed = packed.with_sets(odd={w for w, *_ in entries if w % 2})
    assert len(packed) == len(entries)
    for number, (way_id, coordinates, *rest) in enumerate(entries):
        got_id, got_line, got_trail = packed[number]
        assert (got_id, got_line, got_trail) == (way_id, list(coordinates), bool(rest and rest[0]))
        assert all(type(lon) is float and type(lat) is float for lon, lat in got_line)
        for view, plain_view in ((packed, plain), (later_packed, later_plain)):
            assert view.has("service", number, way_id) == plain_view.has("service", number, way_id)
            assert view.get("names", number, way_id) == plain_view.get("names", number, way_id)
        assert later_packed.has("odd", number, way_id) == later_plain.has("odd", number, way_id)
    assert plain[0] is entries[0]


def _whose(start: int, stop: int) -> tuple[int, int, int]:
    return start, stop, os.getpid()


def test_the_slices_run_in_forked_children_and_come_back_in_order() -> None:
    parts = forked.map_slices(_whose, 103, workers=3, min_items=2)
    assert [(start, stop) for start, stop, _pid in parts] == forked.slices(103, 12)
    assert parts[0][0] == 0 and parts[-1][1] == 103
    assert all(pid != os.getpid() for _s, _e, pid in parts)


def test_one_worker_or_a_short_list_runs_here_in_one_call() -> None:
    assert forked.map_slices(_whose, 103, workers=1, min_items=2) == [(0, 103, os.getpid())]
    assert forked.map_slices(_whose, 10, workers=4, min_items=11) == [(0, 10, os.getpid())]
    assert forked.map_slices(_whose, 0, workers=4, min_items=0) == [(0, 0, os.getpid())]


def test_slices_cover_the_range_in_order_without_gaps() -> None:
    for count in (1, 2, 7, 100, 101):
        for pieces in (1, 3, 8, 200):
            parts = forked.slices(count, pieces)
            assert parts[0][0] == 0 and parts[-1][1] == count
            assert all(a[1] == b[0] for a, b in zip(parts, parts[1:], strict=False))
            assert all(stop > start for start, stop in parts)
            assert len(parts) == min(pieces, count)


def test_run_apart_runs_the_task_in_a_child_and_hands_its_answer_back(monkeypatch) -> None:
    # Even on a host of one core: the point is the child's memory, not its speed.
    monkeypatch.setattr(forked, "RUN_APART", True)
    parent = os.getpid()
    answer = forked.run_apart(lambda: (os.getpid(), {"facts": [1, 2.5, None]}))
    assert answer[0] != parent
    assert answer[1] == {"facts": [1, 2.5, None]}


def test_run_apart_passes_a_childs_error_on(monkeypatch) -> None:
    monkeypatch.setattr(forked, "RUN_APART", True)

    def fails():
        raise ValueError("no facts")

    with pytest.raises(ValueError, match="no facts"):
        forked.run_apart(fails)


def test_run_apart_runs_here_when_turned_off(monkeypatch) -> None:
    monkeypatch.setattr(forked, "RUN_APART", False)
    assert forked.run_apart(os.getpid) == os.getpid()


def _fails(start: int, stop: int) -> None:
    raise ValueError(f"slice {start}-{stop}")


def test_a_worker_error_reaches_the_caller() -> None:
    with pytest.raises(ValueError, match="slice 0-"):
        forked.map_slices(_fails, 50, workers=2, min_items=2)


def test_the_worker_count_never_exceeds_this_hosts_cores(monkeypatch) -> None:
    monkeypatch.setattr(forked, "available_cores", lambda: 3)
    conflation.set_workers(10_000, deadline=12.5)
    assert (conflation.WORKERS, conflation.DEADLINE) == (3, 12.5)
    conflation.set_workers(0)
    assert (conflation.WORKERS, conflation.DEADLINE) == (1, None)


def test_the_cores_are_the_ones_this_process_may_use(monkeypatch) -> None:
    monkeypatch.setattr(os, "process_cpu_count", lambda: 2, raising=False)
    monkeypatch.setattr(os, "cpu_count", lambda: 64)
    assert available_cores() == 2
    monkeypatch.delattr(os, "process_cpu_count", raising=False)
    assert available_cores() == 64
    monkeypatch.setattr(os, "cpu_count", lambda: None)
    assert available_cores() == 1


def test_the_rebuild_sets_one_worker_unless_told_otherwise(monkeypatch) -> None:
    """Unset or empty is 1, the old single-process path: only the cloud box turns it up."""
    from test_tile_build_retry import load_settings_module

    for value in (None, "", "  "):
        if value is None:
            monkeypatch.delenv("REBUILD_CONFLATION_WORKERS", raising=False)
        else:
            monkeypatch.setenv("REBUILD_CONFLATION_WORKERS", value)
        module = load_settings_module("config_settings_conflation_workers")
        assert module.REBUILD_CONFLATION_WORKERS == 1
    monkeypatch.setenv("REBUILD_CONFLATION_WORKERS", "4")
    module = load_settings_module("config_settings_conflation_workers")
    assert module.REBUILD_CONFLATION_WORKERS == 4


def _the_first_slice_dies(start: int, stop: int) -> None:
    if start == 0:
        os.kill(os.getpid(), signal.SIGKILL)
    time.sleep(60)


@pytest.mark.skipif(not forked.can_fork(), reason="no fork on this platform")
def test_a_dead_child_fails_the_stage_at_once_under_the_job_workers_handlers() -> None:
    """Regression (review of #1591): procrastinate's asyncio loop makes SIGTERM a no-op
    Python handler, and a forked child inherited it, so when one child died the pool's
    SIGTERM to the others did nothing and the rebuild waited on them forever. Each child
    now restores the default first, so the dead child is `BrokenProcessPool` at once."""
    previous = signal.signal(signal.SIGTERM, lambda *_args: None)
    try:
        started = time.monotonic()
        with pytest.raises(BrokenProcessPool):
            forked.map_slices(_the_first_slice_dies, 40, workers=3, min_items=2)
        assert time.monotonic() - started < 10
    finally:
        signal.signal(signal.SIGTERM, previous)


def _signal_state(start: int, stop: int) -> tuple[bool, bool, int]:
    return (
        signal.getsignal(signal.SIGTERM) is signal.SIG_DFL,
        signal.getsignal(signal.SIGINT) is signal.SIG_DFL,
        signal.set_wakeup_fd(-1),
    )


@pytest.mark.skipif(not forked.can_fork(), reason="no fork on this platform")
def test_a_child_starts_with_default_signals_and_no_wakeup_fd() -> None:
    """The parent as procrastinate's event loop leaves it: no-op handlers for SIGTERM and
    SIGINT and a wakeup fd on its own pipe. Every child starts without any of it. (The
    test above passes on the parent's own kill of the children too; this one is the
    reset alone.)"""
    read_end, write_end = os.pipe()
    os.set_blocking(write_end, False)
    previous_term = signal.signal(signal.SIGTERM, lambda *_args: None)
    previous_int = signal.signal(signal.SIGINT, lambda *_args: None)
    previous_fd = signal.set_wakeup_fd(write_end)
    try:
        states = forked.map_slices(_signal_state, 40, workers=2, min_items=2)
    finally:
        signal.set_wakeup_fd(previous_fd)
        signal.signal(signal.SIGTERM, previous_term)
        signal.signal(signal.SIGINT, previous_int)
        os.close(read_end)
        os.close(write_end)
    assert len(states) > 1
    assert all(state == (True, True, -1) for state in states)


def _sleeps(start: int, stop: int) -> int:
    time.sleep(60)
    return start


@pytest.mark.skipif(not forked.can_fork(), reason="no fork on this platform")
def test_the_children_are_killed_when_the_attempts_budget_runs_out() -> None:
    started = time.monotonic()
    with pytest.raises(RebuildTimedOut, match="budget ran out"):
        forked.map_slices(_sleeps, 40, workers=2, min_items=2, deadline=started + 1.0)
    assert time.monotonic() - started < 10


def test_a_deadline_already_past_still_runs_a_serial_list_here() -> None:
    """One worker is the old path: no pool to wait on, so no deadline to keep here (the
    stage boundaries keep it, as before)."""
    assert forked.map_slices(_whose, 10, workers=1, deadline=0.0) == [(0, 10, os.getpid())]


@stage_timing.step
def _timed_in_a_slice(start: int, stop: int) -> int:
    return stop - start


def _slice_sees_a_recorder(start: int, stop: int) -> tuple[bool, int]:
    return stage_timing._active is not None, _timed_in_a_slice(start, stop)


@pytest.mark.skipif(not forked.can_fork(), reason="no fork on this platform")
def test_the_stage_timings_are_the_parents_and_survive_the_fork(parallel, tmp_path) -> None:
    """#1587's timings with #1591's forks: the stage's memory sampler thread is alive at
    the fork (a fake cgroup starts it), the children record nothing (their inherited
    recorder is dropped), and `conflate`'s own step is timed once, in the parent, with the
    answer still the serial one."""
    root = tmp_path / "cgroup"
    root.mkdir()
    (root / "memory.stat").write_text("anon 100\nfile 10\n")
    (root / "memory.current").write_text("110")
    (root / "memory.peak").write_text("120")
    entries, names, refs, highway, layers, counts, _blocks = street_grid()
    serial = run_conflate(entries, names, refs, highway, layers, counts)
    parallel(2)
    recorder = stage_timing.Recorder(None, cgroup=root, interval=0.001)
    with recorder.active(), recorder.stage("conflate_agency"):
        sampler = [t for t in threading.enumerate() if t.name == "stage-memory"]
        assert sampler and sampler[0].is_alive()
        seen = forked.map_slices(_slice_sees_a_recorder, 40, workers=2, min_items=2)
        forked_result = run_conflate(entries, names, refs, highway, layers, counts)
    assert len(seen) > 1 and all(recorded is False for recorded, _ in seen)
    assert sum(size for _, size in seen) == 40
    assert repr(forked_result) == repr(serial)
    (stage,) = recorder.run["stages"]
    assert stage["outcome"] == "completed"
    assert stage["steps"]["conflation.conflate"]["calls"] == 1
    assert not any("_timed_in_a_slice" in path for path in stage["steps"])
