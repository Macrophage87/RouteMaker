"""How long each rebuild stage took and how much memory it held (build-speed fix 0).

Pure observation: nothing here changes what a stage computes or writes. `run_rebuild`
opens one `Recorder` for the attempt and wraps every stage in `Recorder.stage`; the
big prep stages' coarse sub-steps carry `@step`; `run` replaces `subprocess.run` for the
pipeline's binaries so each child's peak memory (its `wait4` rusage) is kept. A runner
that starts its own children (a thread pool of binaries) builds them with
`MeasuredPopen` and hands each to `record_command` when it is reaped.

The recorder is module-wide (`Recorder.active`), and so is its stack of open steps: a
`@step` run in a second thread while another step is open is named as nested in it, so
steps are for the rebuild's own thread. Commands (`run`, `record_command`) may be
recorded from any thread.

Each stage gets one log line and an entry in `<work_dir>/reports/stage-timings.json`,
which a cloud run carries home in `reports.tar`. Memory is the container's cgroup
(`/sys/fs/cgroup/memory.stat` `anon` = heap, `file` = page cache; `memory.peak`), which
counts the worker and every child it starts; without a cgroup v2 only `getrusage` is
recorded. `memory.peak` and `ru_maxrss` only ever rise, so a stage's own high-water mark
is the sampled `anon_max_bytes` / `current_max_bytes`, and the stage whose end value of
`cgroup.peak` is the first to reach the run's peak is where the peak was. A step has its
own `anon_max_bytes`, sampled the same way and read again at its end; a rise between
samples is missed.
"""

from __future__ import annotations

import contextlib
import functools
import json
import logging
import os
import resource
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Iterator, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, TypeVar

logger = logging.getLogger(__name__)

TIMINGS_NAME = "stage-timings.json"
CGROUP = Path("/sys/fs/cgroup")
# How often a running stage's cgroup memory is sampled for its own high-water mark.
# Our default (unmeasured): one small file read every 5 s.
SAMPLE_INTERVAL_S = 5.0
# How many attempts the file keeps, newest last, so a retried attempt does not erase
# the one that failed. Our default (unmeasured).
KEEP_RUNS = 10

# `ru_maxrss` is KiB on Linux and bytes on macOS.
_MAXRSS_UNIT = 1 if sys.platform == "darwin" else 1024

_active: Recorder | None = None
_F = TypeVar("_F", bound=Callable[..., Any])


def _cgroup_memory(root: Path = CGROUP) -> dict[str, int]:
    """The container's memory now, in bytes: `anon`, `file`, `current` and `peak`
    where the cgroup v2 files exist; empty where they do not."""
    found: dict[str, int] = {}
    try:
        for line in (root / "memory.stat").read_text().splitlines():
            key, _, value = line.partition(" ")
            if key in ("anon", "file"):
                found[key] = int(value)
    except (OSError, ValueError):
        return {}
    for name in ("current", "peak"):
        try:
            found[name] = int((root / f"memory.{name}").read_text())
        except (OSError, ValueError):
            pass
    return found


def memory_snapshot(root: Path = CGROUP) -> dict[str, Any]:
    """The cgroup's memory (if any) and this process's and its reaped children's
    largest resident set so far, in bytes."""
    own = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * _MAXRSS_UNIT
    children = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss * _MAXRSS_UNIT
    return {"cgroup": _cgroup_memory(root), "maxrss_bytes": own, "children_maxrss_bytes": children}


def _cpu() -> tuple[float, float]:
    """This process's CPU seconds (every thread), and its reaped children's."""
    times = os.times()
    return time.process_time(), times.children_user + times.children_system


def _own_rss() -> int | None:
    """This process's resident memory now, in bytes (`/proc/self/statm`); None off Linux."""
    try:
        resident = int(Path("/proc/self/statm").read_text().split()[1])
    except (OSError, ValueError, IndexError):
        return None
    return resident * os.sysconf("SC_PAGE_SIZE")


def _gib(value: int | None) -> str:
    return "n/a" if value is None else f"{value / 2**30:.2f} GiB"


class _Sampler:
    """The highest `anon` and `current` the cgroup reached while a stage ran.

    Its thread runs for the whole stage, so the stage may fork while it runs (the
    fork-based pools of #1591). A forked child gets only the forking thread, never this
    one, and this thread takes no lock a child could inherit held: it reads the cgroup's
    files and waits on its own `Event`, and does not log or touch the recorder."""

    def __init__(self, root: Path, interval: float) -> None:
        self.root = root
        self.interval = interval
        self.anon_max: int | None = None
        self.current_max: int | None = None
        # The highest `anon` while each open step ran, one single-item list per step.
        self._steps: list[list[int]] = []
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def _take(self) -> None:
        now = _cgroup_memory(self.root)
        if "anon" in now:
            self.anon_max = max(self.anon_max or 0, now["anon"])
            for highest in list(self._steps):
                highest[0] = max(highest[0], now["anon"])
        if "current" in now:
            self.current_max = max(self.current_max or 0, now["current"])

    @contextlib.contextmanager
    def step(self) -> Iterator[list[int]]:
        highest = [0]
        self._steps.append(highest)
        try:
            yield highest
        finally:
            # Read at the end too, so the stage and any outer step count what this one held.
            self._take()
            # By identity: two nested steps can hold equal numbers.
            self._steps = [open_step for open_step in self._steps if open_step is not highest]

    def _loop(self) -> None:
        while not self._stop.wait(self.interval):
            self._take()

    def __enter__(self) -> _Sampler:
        self._take()
        if self.anon_max is not None:
            self._thread = threading.Thread(target=self._loop, name="stage-memory", daemon=True)
            self._thread.start()
        return self

    def __exit__(self, *exc: object) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join()
        self._take()


class Recorder:
    """One rebuild attempt's timings. `path` None logs only."""

    def __init__(
        self,
        path: Path | None = None,
        label: dict[str, Any] | None = None,
        cgroup: Path = CGROUP,
        interval: float = SAMPLE_INTERVAL_S,
    ) -> None:
        self.path = path
        self.cgroup = cgroup
        self.interval = interval
        self.run: dict[str, Any] = {
            "started_at": datetime.now(UTC).isoformat(timespec="seconds"),
            **(label or {}),
            "stages": [],
        }
        self._current: dict[str, Any] | None = None
        self._sampler: _Sampler | None = None
        self._steps: list[str] = []
        self._lock = threading.Lock()

    @contextlib.contextmanager
    def active(self) -> Iterator[Recorder]:
        """Make this the recorder `step` and `run` report to, for the attempt."""
        global _active
        previous, _active = _active, self
        try:
            yield self
        finally:
            _active = previous

    @contextlib.contextmanager
    def stage(self, name: str) -> Iterator[None]:
        entry: dict[str, Any] = {"stage": name, "outcome": "running", "steps": {}, "commands": []}
        with self._lock:
            self._current = entry
            self.run["stages"].append(entry)
        wall, (cpu, children) = time.monotonic(), _cpu()
        # Made before the `try`, so `finally` has it even when starting it fails.
        sampler = self._sampler = _Sampler(self.cgroup, self.interval)
        try:
            with sampler:
                yield
            entry["outcome"] = "completed"
        except BaseException:
            entry["outcome"] = "failed"
            raise
        finally:
            cpu_end, children_end = _cpu()
            entry.update(
                wall_s=round(time.monotonic() - wall, 3),
                cpu_s=round(cpu_end - cpu, 3),
                children_cpu_s=round(children_end - children, 3),
                anon_max_bytes=sampler.anon_max,
                current_max_bytes=sampler.current_max,
                memory_end=memory_snapshot(self.cgroup),
            )
            with self._lock:
                self._current = None
            self._sampler = None
            self._log(entry)
            for path, totals in entry["steps"].items():
                if totals.get("quiet"):
                    logger.info(
                        "step %s: %d calls, %.1f s wall, %.1f s cpu in all",
                        path,
                        totals["calls"],
                        totals["wall_s"],
                        totals["cpu_s"],
                    )
            self.write()

    def _log(self, entry: dict[str, Any]) -> None:
        end = entry["memory_end"]
        logger.info(
            "stage %s %s: %.1f s wall, %.1f s cpu (+%.1f s children); memory anon max %s, "
            "in use max %s; at end anon %s, file cache %s, cgroup peak %s; maxrss %s, "
            "children maxrss %s",
            entry["stage"],
            entry["outcome"],
            entry["wall_s"],
            entry["cpu_s"],
            entry["children_cpu_s"],
            _gib(entry["anon_max_bytes"]),
            _gib(entry["current_max_bytes"]),
            _gib(end["cgroup"].get("anon")),
            _gib(end["cgroup"].get("file")),
            _gib(end["cgroup"].get("peak")),
            _gib(end["maxrss_bytes"]),
            _gib(end["children_maxrss_bytes"]),
        )

    @contextlib.contextmanager
    def step(self, name: str, quiet: bool = False) -> Iterator[None]:
        """A sub-step of the running stage. Nested steps are named by their path
        (`outer > inner`); repeated calls add up under one name. A `quiet` step logs
        no line of its own per call, only its totals when the stage ends.

        The stack of open steps is this recorder's, shared by every thread: a step
        is for the rebuild's own thread, not for steps run concurrently in threads."""
        sampler = self._sampler
        if self._current is None or sampler is None:
            yield
            return
        self._steps.append(name)
        path = " > ".join(self._steps)
        wall, (cpu, children) = time.monotonic(), _cpu()
        highest = [0]
        try:
            with sampler.step() as highest:
                yield
        finally:
            self._steps.pop()
            cpu_end, children_end = _cpu()
            spent = time.monotonic() - wall
            memory = _cgroup_memory(self.cgroup)
            anon_max = max(highest[0], memory["anon"]) if "anon" in memory else None
            with self._lock:
                if self._current is not None:
                    totals = self._current["steps"].setdefault(
                        path, {"calls": 0, "wall_s": 0.0, "cpu_s": 0.0, "children_cpu_s": 0.0}
                    )
                    totals["calls"] += 1
                    totals["wall_s"] = round(totals["wall_s"] + spent, 3)
                    totals["cpu_s"] = round(totals["cpu_s"] + cpu_end - cpu, 3)
                    totals["children_cpu_s"] = round(
                        totals["children_cpu_s"] + children_end - children, 3
                    )
                    if anon_max is not None:
                        totals["anon_max_bytes"] = max(totals.get("anon_max_bytes", 0), anon_max)
                    totals["anon_end_bytes"] = memory.get("anon")
                    totals["file_end_bytes"] = memory.get("file")
                    if quiet:
                        totals["quiet"] = True
            if not quiet:
                logger.info(
                    "step %s: %.1f s wall, %.1f s cpu; anon %s, highest %s, file cache %s",
                    path,
                    spent,
                    cpu_end - cpu,
                    _gib(memory.get("anon")),
                    _gib(anon_max),
                    _gib(memory.get("file")),
                )

    def command(self, record: dict[str, Any]) -> None:
        with self._lock:
            if self._current is not None:
                self._current["commands"].append(record)
        logger.info(
            "command %s: exit %s, %.1f s wall, %.1f s cpu, peak resident %s "
            "(worker resident at spawn %s)",
            record["command"],
            record["exit"],
            record["wall_s"],
            record["cpu_s"] or 0.0,
            _gib(record["maxrss_bytes"]),
            _gib(record["worker_rss_at_spawn_bytes"]),
        )

    def write(self) -> None:
        """Rewrite the file with the earlier attempts it held and this one. A report,
        never a reason for the rebuild to fail."""
        if self.path is None:
            return
        try:
            runs = []
            try:
                runs = json.loads(self.path.read_text()).get("runs", [])
            except (OSError, ValueError, AttributeError):
                pass
            runs = [run for run in runs if run.get("started_at") != self.run["started_at"]]
            runs = (runs + [self.run])[-KEEP_RUNS:]
            self.path.parent.mkdir(parents=True, exist_ok=True)
            temporary = self.path.with_suffix(".json.tmp")
            with self._lock:
                temporary.write_text(json.dumps({"runs": runs}, indent=1) + "\n")
            temporary.replace(self.path)
        except Exception:  # noqa: BLE001 - a report must not fail the rebuild
            logger.exception("stage timings could not be written to %s", self.path)


def forget_in_child() -> None:
    """In a forked child (`pipeline.forked.start_child`): record nothing. The child
    inherits a copy of the parent's recorder; a `@step` or `record_command` there would
    write into that copy, which the parent never reads, and log lines for steps the
    parent is already timing as a whole. Called first in the child, in its only thread."""
    global _active
    _active = None


def _step_name(function: Callable[..., Any]) -> str:
    """`module.function`, or `module.Class.method`: the module's last part, and the
    name inside it without the enclosing function of a nested one (`run.read_ways`)."""
    module = (function.__module__ or "").rpartition(".")[2]
    name = function.__qualname__.rpartition("<locals>.")[2]
    return f"{module}.{name}" if module else name


def step(function: _F | None = None, *, quiet: bool = False) -> Any:
    """Time a coarse sub-step into the running stage, named `module.function`
    (`_step_name`). Outside a rebuild it is a plain call. `@step` is for a function
    called a handful of times per rebuild, never per way; `@step(quiet=True)` for one
    called per batch (a COPY of 10,000 rows), which is summed and logged once, at the
    stage's end."""

    def decorate(function: _F) -> _F:
        name = _step_name(function)

        @functools.wraps(function)
        def timed(*args, **kwargs):
            recorder = _active
            if recorder is None:
                return function(*args, **kwargs)
            with recorder.step(name, quiet=quiet):
                return function(*args, **kwargs)

        return timed  # type: ignore[return-value]

    return decorate if function is None else decorate(function)


if hasattr(os, "wait4"):

    class MeasuredPopen(subprocess.Popen):
        """`Popen` that reaps its child with `wait4`, keeping the child's rusage, and
        notes the worker's resident memory as it starts the child
        (`rss_at_spawn`). A runner of its own (a thread pool of binaries) starts
        children with it and passes each to `record_command` once reaped.

        The child's `ru_maxrss` counts the worker's resident set carried into the
        child until its `exec` (Linux keeps the larger), so it is the child's own
        peak only where it is larger than `rss_at_spawn`."""

        rusage: resource.struct_rusage | None = None

        def __init__(self, *args, **kwargs) -> None:
            self.rss_at_spawn = _own_rss()
            super().__init__(*args, **kwargs)

        def _try_wait(self, wait_flags):
            try:
                pid, status, rusage = os.wait4(self.pid, wait_flags)
            except ChildProcessError:
                return (self.pid, 0)
            if pid == self.pid:
                self.rusage = rusage
            return (pid, status)

else:  # pragma: no cover - not POSIX
    MeasuredPopen = subprocess.Popen  # type: ignore[assignment,misc]


def _label(command: Sequence[str]) -> str:
    """The binary, and the config it was given (which names the graph variant)."""
    words = [Path(str(command[0])).name]
    for flag, value in zip(command, command[1:], strict=False):
        if flag == "-c":
            words.append(Path(str(value)).name)
            break
    return " ".join(words)


def run(command: Sequence[str], timeout: float | None = None) -> subprocess.CompletedProcess:
    """`subprocess.run(command, capture_output=True, text=True, check=True,
    timeout=timeout)`, step for step (CPython's own `run` on POSIX), with the child's
    peak memory and CPU recorded into the running stage."""
    started = time.monotonic()
    process = MeasuredPopen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    try:
        with process:
            try:
                stdout, stderr = process.communicate(timeout=timeout)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
                raise
            except BaseException:
                process.kill()
                raise
            code = process.poll()
    finally:
        record_command(command, process, time.monotonic() - started)
    if code:
        raise subprocess.CalledProcessError(code, process.args, output=stdout, stderr=stderr)
    return subprocess.CompletedProcess(process.args, code, stdout, stderr)


def record_command(command: Sequence[str], process: subprocess.Popen, wall: float) -> None:
    """Record a reaped child (`MeasuredPopen`) into the running stage: its exit (minus
    the signal that killed it, as `Popen` gives it), wall seconds, its own CPU seconds,
    its peak resident memory and the worker's at its start. Safe from any thread;
    nothing outside a rebuild."""
    recorder = _active
    if recorder is None:
        return
    usage = getattr(process, "rusage", None)
    recorder.command(
        {
            "command": _label(command),
            "exit": process.returncode,
            "wall_s": round(wall, 3),
            "cpu_s": None if usage is None else round(usage.ru_utime + usage.ru_stime, 3),
            "maxrss_bytes": None if usage is None else usage.ru_maxrss * _MAXRSS_UNIT,
            "worker_rss_at_spawn_bytes": getattr(process, "rss_at_spawn", None),
        }
    )
