"""The transit timetables, kept current by the worker (docs/OPERATIONS.md, "Transit schedule").

Every few days (`config.procrastinate.refresh_transit_schedule`), or by hand with `manage.py
refresh_transit_schedule`, each feed in transitdata/systems.json is fetched
(scripts/fetch_transit_gtfs.py) and built by itself (scripts/build_transit_schedule.py), and
the lot is put together with what was held before (scripts/merge_transit_schedule.py, which says
when an agency's old timetable is kept). The three run as their own processes: the memory a big
feed takes goes back, and a feed that runs one out of memory or time costs that agency's refresh
alone. The zips live in a temporary folder until each is built.

The schedule is kept in the database, gzipped, in one row of `bikeshare_feed_cache`
(`core.models.BikeshareFeedCache`: one current copy of a third-party feed per key, replaced in
place, in no dump and no data shipment): the worker cannot write the tiles folder the installed
file is in. A second, small row says when the last refresh was and where each agency's timetable
came from. core.transit reads whichever of the row and the file was built later.

A feed marked `by_hand` is never fetched: its zip is one the owner saved in a browser and put in
`settings.TRANSIT_SAVED_DIR`. With none there its agency is left out, or keeps what is held.

WMATA's key goes to the fetch of WMATA's feeds alone, in its environment, and is never stored
or logged.
"""

from __future__ import annotations

import base64
import binascii
import gzip
import io
import json
import logging
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import zlib
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import BinaryIO

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from routemaker.ridetime import ZONE

from .models import BikeshareFeedCache

logger = logging.getLogger(__name__)

SCHEDULE_KEY = "transit-schedule"
STATUS_KEY = "transit-refresh"

# In the api image by docker/api.Dockerfile.
FETCH = settings.BASE_DIR / "scripts" / "fetch_transit_gtfs.py"
BUILD = settings.BASE_DIR / "scripts" / "build_transit_schedule.py"
MERGE = settings.BASE_DIR / "scripts" / "merge_transit_schedule.py"
SEEDS = Path(__file__).resolve().parent / "transitdata" / "seeds"
SYSTEMS_PATH = Path(__file__).resolve().parent / "transitdata" / "systems.json"

# The nightly tick does the work when the last refresh is this old (three days, less an hour for
# a tick that starts early).
REFRESH_EVERY = timedelta(days=3) - timedelta(hours=1)
# One feed's download, and one feed's build (Metrobus, the largest, takes about 10 s of processor
# time, and the beta's worker has half a core). An address that never answers costs its agency
# this long.
FETCH_TIMEOUT_S = 90
BUILD_TIMEOUT_S = 180
# The merge takes about 9 s of processor time on today's 36,827 stops with two copies held, and 38 s
# on 204,841 (measured locally, 2026-12-24).
MERGE_TIMEOUT_S = 600
# The most memory each of the three may take (address space, which runs past what it uses): the
# most used is a build's, one whole feed at a time: 178 MB for Metrobus, 285 MB for Boston's MBTA
# (2026-12-24). The merge, an agency at a time, took 82 MB, and 147 MB on five times the stops.
# The beta's worker has 768 MB in all: a build over this fails alone, and its agency keeps the
# timetable held; a merge over it fails the run, and what is stored stays.
MEMORY_BYTES = 512 * 1024**2
# No feed is started after this long; the rest are carried over and go first the next time. 302
# made-up feeds (40 million stop times) took 10 min on half a processor (2026-12-24, not the beta).
BUDGET_S = 15 * 60
FETCHES_AT_ONCE = 4
# What the three scripts are given of the worker's environment: no password or key.
_ENVIRONMENT = (
    "PATH",
    "HOME",
    "LANG",
    "TMPDIR",
    "HTTP_PROXY",
    "HTTPS_PROXY",
    "NO_PROXY",
    "http_proxy",
    "https_proxy",
    "no_proxy",
    "SSL_CERT_FILE",
    "SSL_CERT_DIR",
)


# Why a `by_hand` feed was not read.
NOT_SAVED = "no file saved by hand that can be read"
# Why a feed was not started: the next refresh starts it first.
NOT_REACHED = "not reached in time"


class NothingFetched(RuntimeError):
    """No feed at all could be fetched, so the refresh does not count as done."""


# --- the stored copy ---------------------------------------------------------------------


def stored_built() -> datetime | None:
    """When the stored schedule was built, without reading it."""
    return (
        BikeshareFeedCache.objects.filter(key=SCHEDULE_KEY)
        .values_list("fetched_at", flat=True)
        .first()
    )


class _Unzipped(io.RawIOBase):
    """The stored schedule's JSON, unzipped as it is read; ValueError where it is broken."""

    def __init__(self, zipped: bytes) -> None:
        self._file = gzip.GzipFile(fileobj=io.BytesIO(zipped))

    def readable(self) -> bool:
        return True

    def read(self, size: int = -1) -> bytes:
        try:
            return self._file.read(size)
        except (OSError, EOFError, zlib.error) as error:
            raise ValueError(f"the stored transit schedule is broken: {error}") from error


def stored() -> tuple[datetime, BinaryIO] | None:
    """The stored schedule's build time and JSON, or None. ValueError where it is broken."""
    row = BikeshareFeedCache.objects.filter(key=SCHEDULE_KEY).first()
    if row is None or row.fetched_at is None:
        return None
    try:
        return row.fetched_at, _Unzipped(base64.b64decode(row.payload["gzip"]))
    except (binascii.Error, KeyError, TypeError) as error:
        raise ValueError(f"the stored transit schedule is broken: {error}") from error


def status() -> dict:
    """The last refresh: "built", "completed" (ISO times), "feeds", each agency's outcome by
    system id, and "unread", what was held and damaged (scripts/merge_transit_schedule.py
    `merge`). {} before the first."""
    row = BikeshareFeedCache.objects.filter(key=STATUS_KEY).first()
    return row.payload if row is not None and isinstance(row.payload, dict) else {}


def _store(body: bytes, outcome: dict, fetched: int) -> None:
    built = datetime.fromisoformat(outcome["built"])
    now = timezone.now().isoformat()
    with transaction.atomic():
        before = status()
        BikeshareFeedCache.objects.update_or_create(
            key=SCHEDULE_KEY,
            defaults={
                "payload": {"gzip": base64.b64encode(body).decode("ascii")},
                "fetched_at": built,
            },
        )
        BikeshareFeedCache.objects.update_or_create(
            key=STATUS_KEY,
            defaults={
                "payload": {
                    **outcome,
                    "checked": now,
                    "completed": now if fetched else before.get("completed"),
                },
                "fetched_at": built,
            },
        )


# --- the refresh -------------------------------------------------------------------------


def _run(script: Path, *args, timeout: float, extra: dict[str, str] | None = None) -> str | None:
    """Run one of the scripts; None when it worked, else why not, in a few words."""
    env = {k: os.environ[k] for k in _ENVIRONMENT if k in os.environ} | (extra or {})
    try:
        done = subprocess.run(
            # A shell sets the limit, then becomes the script (`preexec_fn` is not thread-safe).
            [
                "/bin/sh",
                "-c",
                f'ulimit -v {MEMORY_BYTES // 1024} && exec "$@"',
                "sh",
                sys.executable,
                str(script),
                *map(str, args),
            ],
            env=env,
            capture_output=True,
            text=True,
            errors="replace",
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return f"no answer in {timeout:.0f} s"
    if done.returncode == 0:
        return None
    # "leetran: https://...: HTTP 403", or a traceback's last line.
    said = (done.stderr.strip().splitlines() or [f"exit {done.returncode}"])[-1]
    return said.rsplit(": ", 1)[-1].removesuffix("; try again")[:200]


def _held(folder: Path) -> datetime | None:
    """Write the schedules held now, installed and stored, for the merge: the later built first.
    Answers when that one was built; None for none."""
    from . import transit

    copies: list[tuple[datetime, BinaryIO]] = []
    path = Path(settings.TRANSIT_SCHEDULE_PATH)
    try:
        copies.append((transit.file_built(path), path.open("rb")))
    except OSError:
        pass
    try:
        if (row := stored()) is not None:
            copies.append(row)
    except ValueError as error:
        logger.warning("%s", error)
    copies.sort(key=lambda copy: copy[0], reverse=True)
    names = ["held.json", "held-older.json"]
    newest = None
    for built, body in copies:
        held = folder / names[0]
        try:
            with body, held.open("wb") as out:
                shutil.copyfileobj(body, out, 1024 * 1024)
        except ValueError as error:
            logger.warning("%s", error)
            held.unlink()
            continue
        names.pop(0)
        newest = newest or built
    return newest


def _one_feed(folder: Path, systems: list[dict], start: str, ends: float, building) -> str | None:
    """Fetch one feed, or read the one saved by hand, and build each system it holds; None, or
    why not."""
    feed = systems[0]["feed"]
    if feed.get("by_hand"):
        saved = Path(settings.TRANSIT_SAVED_DIR) / feed["file"]
        if not os.access(saved, os.R_OK):
            return NOT_SAVED
        if time.monotonic() > ends:
            return NOT_REACHED
        whys = [_build(folder, s["id"], saved, start, building) for s in systems]
        return next((why for why in whys if why), None)
    extra = {}
    if feed.get("key_env"):
        key = os.environ.get(feed["key_env"], "").strip()
        if not key:
            return f"no {feed['key_env']}"
        extra = {feed["key_env"]: key}
    if time.monotonic() > ends:
        return NOT_REACHED
    with tempfile.TemporaryDirectory(dir=folder) as scratch:
        why = _run(
            FETCH, "--only", systems[0]["id"], "--out-dir", scratch,
            timeout=FETCH_TIMEOUT_S, extra=extra,
        )  # fmt: skip
        if why:
            return why
        for system in systems:
            why = _build(folder, system["id"], Path(scratch) / feed["file"], start, building) or why
    return why


def _build(folder: Path, system: str, zipped: Path, start: str, building) -> str | None:
    # One at a time: each takes up to a few hundred MB.
    with building:
        why = _run(
            BUILD, "--feed", f"{system}={zipped}",
            "--date", start, "--out", folder / f"{system}.json",
            timeout=BUILD_TIMEOUT_S,
        )  # fmt: skip
    return f"it could not be built: {why}" if why else None


def _listed() -> list[dict]:
    """systems.json's systems, but for those whose map area is not served (transit.off_map)."""
    from . import transit

    off = transit.off_map()
    systems = json.loads(SYSTEMS_PATH.read_text())["systems"]
    return [s for s in systems if s["id"] not in off]


def refresh() -> str:
    """Fetch and build every feed, put them together with what is held, and store the result.
    Answers the run's detail; raises `NothingFetched`, with the carried-over schedule stored,
    where no feed could be fetched."""
    listed = _listed()
    feeds: dict[str, list[dict]] = {}
    for system in listed:
        feeds.setdefault(system["feed"]["file"], []).append(system)
    before = status().get("feeds") or {}

    def reached(systems: list[dict]) -> bool:
        return all((before.get(s["id"]) or {}).get("why") != NOT_REACHED for s in systems)

    # Those out of time in the last refresh first, so no feed is always the one left out.
    turns = sorted(feeds.values(), key=reached)
    start = (timezone.now().astimezone(ZONE).date() - timedelta(days=1)).isoformat()
    building = threading.Lock()
    ends = time.monotonic() + BUDGET_S
    with tempfile.TemporaryDirectory(prefix="transit-") as scratch:
        folder = Path(scratch)
        newest = _held(folder)
        (folder / "before.json").write_text(json.dumps(before))
        with ThreadPoolExecutor(FETCHES_AT_ONCE) as pool:
            whys = pool.map(lambda s: _one_feed(folder, s, start, ends, building), turns)
            failed = {
                system["id"]: why
                for systems, why in zip(turns, whys, strict=True)
                for system in systems
                if why
            }
        (folder / "failed.json").write_text(json.dumps(failed))
        (folder / "listed.json").write_text(json.dumps([s["id"] for s in listed]))
        (folder / "seeds").mkdir()
        for system in listed:
            seed = SEEDS / system["feed"]["file"]
            if system["id"] in failed and seed.exists():
                _build(folder / "seeds", system["id"], seed, start, building)
        # The latest built copy is the one read: later than any held, one built by a PC whose clock
        # is ahead included.
        built = datetime.now(UTC)
        if newest is not None:
            built = max(built, newest + timedelta(milliseconds=1))
        why = _run(
            MERGE, folder, "--date", start, "--built", built.isoformat(), timeout=MERGE_TIMEOUT_S
        )
        if why:
            raise RuntimeError(f"the timetables could not be put together: {why}")
        outcome = json.loads((folder / "outcome.json").read_text())
        body = (folder / "schedule.json.gz").read_bytes()
    # A file saved by hand says nothing of the network, and only the owner can renew it.
    for system in listed:
        if system["feed"].get("by_hand"):
            outcome["feeds"][system["id"]]["fetched"] = False
    fetched = sum(o["fetched"] for o in outcome["feeds"].values())
    _store(body, outcome, fetched)
    for line in outcome["unread"]:
        logger.warning("%s", line)
    detail = " | ".join([summary(outcome["feeds"]), *outcome["unread"]])
    if not fetched:
        raise NothingFetched(f"no feed could be fetched (is outbound traffic blocked?): {detail}")
    return detail


def not_fetched(feeds: dict[str, dict]) -> list[str]:
    """A line for each agency whose timetable is not its own newly fetched feed."""
    words = {"held": "kept the one held", "seed": "used the committed copy", "none": "left out"}
    return [
        f"{sid}: {o['why'] or 'not fetched'}; {words[o['from']]}"
        + (f", to {o['ends']}" if o.get("ends") else "")
        for sid, o in feeds.items()
        if o["from"] in words
    ]


def summary(feeds: dict[str, dict]) -> str:
    missed = not_fetched(feeds)
    return " | ".join([f"{len(feeds) - len(missed)} of {len(feeds)} timetables fetched", *missed])


def refresh_if_due() -> str:
    """`refresh`, unless one of the same systems was completed under three days ago and its schedule
    is there: a restored database has neither row (no dump carries them), and a system comes or goes
    with systems.json or the map's areas (`_listed`)."""
    last = status()
    completed = last.get("completed")
    if (
        completed
        and set(last.get("feeds") or {}) == {s["id"] for s in _listed()}
        and stored_built() is not None
        and timezone.now() - datetime.fromisoformat(completed) < REFRESH_EVERY
    ):
        return f"not due: refreshed {completed[:16]}"
    return refresh()
