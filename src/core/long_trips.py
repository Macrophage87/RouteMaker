"""Trips over the planner's limit, planned in the background: what the site asks of them
(`create`, `listed`, `get`, `pick`, `retry`, `cancel`, `route`), and the runner that plans them
(`Runner`, `manage.py run_long_trips`, the `longtrips` container).

The trip's own row is the queue. Its states:

    finding -> pick -> planning -> done      (`failed` from finding or planning, with `error`)

`finding` searches for whole ways (`long_ways.find_ways`) and `pick` waits for the rider, unless
one way was found. `planning` plans the picked way stretch by stretch, each by the planner that
plans any route, between cuts on the way's line. A searched stretch that is no better than the
picked way, or busier, gives way to the picked way's own (`_as_picked`). The stretches are then held
to the whole trip's length and joined (`core.long_trip_join`).

Each finished stretch is saved, so a deploy or a crash loses one at most. Riders' own plans go
first: the runner stops before each router call while one runs (`Watch`).

Every function here that takes a user answers for that user's own trips only. Logs carry states
and counts, never a trip's key, place or name."""

from __future__ import annotations

import dataclasses
import json
import logging
import math
import secrets
import threading
import time
import traceback
import zlib
from collections.abc import Callable, Sequence
from contextlib import contextmanager
from urllib.parse import urlencode

from django.conf import settings
from django.db import DatabaseError, connection, transaction
from django.db.models import Q
from django.utils import timezone

from routemaker import lang
from routemaker.geo import bearing_lonlat
from routemaker.geo import haversine_lonlat as metres_between

from . import long_trip_join, long_ways, parallel, presets, ratelimit, refine, routing
from .calmer_later import FollowUp
from .models import ConnectorDraft, LongTrip, LongTripStretch, ValhallaUpstream

logger = logging.getLogger(__name__)

State = LongTrip.State
MI = long_ways.MI

# --- Limits ---
# One planned and one waiting; finished trips are kept to this many, the oldest going first.
OPEN_MAX = 2
KEPT_MAX = 10
# Trips waiting for the runner, over the whole site.
QUEUE_MAX = 10
NIGHTS_MAX = 20
NAME_MAX = 120
OPEN = (State.FINDING, State.PICK, State.PLANNING)
RUNNING = (State.FINDING, State.PLANNING)
# The whole ways a trip may take to find, for the page's count (`long_ways.search`).
SEARCHES = 6

# --- The runner (our defaults, to be measured on the beta) ---
LOOK_S = 2.0
BEAT_S = 2.0
WAIT_STEP_S = 1.0
# A router call goes ahead after this long behind riders' plans, so a busy day cannot stop a trip.
GIVE_WAY_S = 30.0
# A whole search takes a gigabyte or two of the router's memory for a minute or more: it waits this
# long for a moment when no rider is planning, and for this much memory free on the host.
QUIET_S = 600.0
MEMORY_KIB = 2 * 1024 * 1024
MEMINFO = "/proc/meminfo"
# The long-ride slot is left free this long between two searches, for a rider's long plan.
SLOT_GAP_S = 6.0
# A router that does not answer is asked again after 30 s, doubling to 5 minutes, for 30 minutes.
AWAY_FIRST_S, AWAY_STEP_S, AWAY_S = 30.0, 300.0, 1800.0
STRETCH_BUDGET_S = 120.0
# Work the process died in this many times is not started again until the rider asks.
TRIES = 3
# Of a ride type with no ceiling of its own.
CEILING_RATIO = 1.6
# A searched stretch is kept where its total is no more than the picked way's own, with at most this
# much more LTS 4, and this much more busy road (LTS 3 and over): the rider picked the way on those
# figures. Two readings of one road may differ by `SAME_TOTAL_M`. Our defaults, unmeasured.
MORE_LTS4_M = 50.0
MORE_BUSY_SHARE, MORE_BUSY_M = 0.10, 0.5 * MI
SAME_TOTAL_M = 50.0
# A stretch sets off the way the line runs this far past its cut.
HEADING_M = 30.0
SWEEP_S = 60.0
# pg_advisory locks' keys: the one runner, and the count of trips while one is added.
RUNNER_LOCK = 0x524D4C54
START_LOCK = RUNNER_LOCK + 1

# The rider's dials a stretch is planned with; the rest belong to one day's ride or another type.
DIALS = (
    "stress",
    "hills",
    "carrying",
    "avoid_gravel",
    "fewer_turns",
    "paved",
    "wait_weight",
    "sharp_turn_weight",
    "turn_cost_s",
    "bend_weight",
    "system_weight_kg",
    "cycling_speed_kmh",
    "avoid_ferries",
)
# Those a plan's link names, as frontend/src/lib/planHash.ts writes them.
LINK_DIALS = {
    "fewer_turns": "fewerturns",
    "paved": "paved",
    "avoid_ferries": "noferry",
}


class Refused(Exception):
    """What the rider asked for is not done: `code` says why, `index` which night stop, and
    `retry_after_s` when to ask again, where that is known."""

    def __init__(
        self, code: str, index: int | None = None, retry_after_s: int | None = None
    ) -> None:
        super().__init__(code)
        self.code = code
        self.index = index
        self.retry_after_s = retry_after_s


# --- What the site asks -----------------------------------------------------------------------


def create(
    user,
    points: Sequence[Sequence[float]],
    names: Sequence[str],
    preset: str,
    dials: routing.Dials,
    *,
    picked_start: bool,
    picked_end: bool,
    language: str = "en",
    day_mi: float = long_ways.DAY_MI,
    always_pick: bool = False,
    reuse: bool = False,
    test: bool = False,
) -> dict:
    """Start a trip from the first of `points` to the last; its {"id", "state"}. `picked_start` and
    `picked_end`: that point is a place the rider typed or picked, never their location. `day_mi`:
    how far apart the towns on each way are. `always_pick`: wait for `pick` though only one way is
    found (a caller that adds night stops). `reuse`: answer the newest trip kept for the same places
    and settings, in any state, where there is one (a caller that sends the same call again).
    `test`: an assistant's trip that only checks the app: never in `listed`, and counted apart from
    the rider's own.

    Raises Refused: location_start, location_end, ride_type, two_points, not_long, too_long,
    two_open, queue_full or too_many. The points are the caller's to check against the map's
    area."""
    from .api import MAX_SPAN_M

    if not picked_start:
        raise Refused("location_start")
    if not picked_end:
        raise Refused("location_end")
    if len(points) != 2 or dials.vias:
        raise Refused("two_points")
    if not long_ways.rides(preset, dials):
        raise Refused("ride_type")
    straight_m = metres_between(*points)
    if straight_m <= MAX_SPAN_M:
        raise Refused("not_long")
    if straight_m > settings.LONG_TRIP_MAX_MI * MI:
        raise Refused("too_long")
    plain = routing.Dials()
    asked = {k: getattr(dials, k) for k in DIALS if getattr(dials, k) != getattr(plain, k)}
    plan = {
        "points": [[float(p[0]), float(p[1])] for p in points],
        "names": [_named(name) for name in names],
        "preset": preset,
        "dials": asked,
        "lang": language,
        "day_mi": day_mi,
        "always_pick": always_pick,
        **({"test": True} if test else {}),
    }
    now = timezone.now()
    with transaction.atomic():
        _one_start_at_a_time()
        if reuse and (same := _same(user, plan)) is not None:
            return {"id": same.key, "state": same.state}
        _room(user, test)
        done = _of(_live(user), test).exclude(state__in=OPEN).order_by("-created_at")
        old = list(done.values_list("pk", flat=True)[KEPT_MAX - OPEN_MAX :])
        LongTrip.objects.filter(pk__in=old).delete()
        trip = LongTrip.objects.create(
            key=secrets.token_hex(16),
            user=user,
            plan=plan,
            created_at=now,
            expires_at=now + LongTrip.KEPT,
        )
    return {"id": trip.key, "state": trip.state}


def listed(user) -> list[dict]:
    """The user's trips, newest first, as `get` gives each but for the ways' lines and towns. An
    assistant's test trips are left out."""
    trips = list(_of(_live(user), test=False).defer("answer").order_by("-created_at"))
    drafted = _drafted(user, [trip.key for trip in trips if trip.state == State.DONE])
    return [
        {**_said(trip, lines=False), **({"drafted": True} if trip.key in drafted else {})}
        for trip in trips
    ]


def _drafted(user, keys: list[str]) -> set[str]:
    """Of these trips, those an assistant's draft stands for in Load route: a draft with a working
    link, or one already saved to My routes."""
    if not keys:
        return set()
    drafts = ConnectorDraft.objects.filter(
        user_id=user.pk,
        data__trip__in=keys,
        created_at__gte=timezone.now() - ConnectorDraft.KEPT,
        archived_at__isnull=True,
        shared_links__isnull=False,
        shared_links__revoked_at__isnull=True,
    )
    return set(drafts.values_list("data__trip", flat=True))


def get(user, key: str) -> dict | None:
    """A trip as its page shows it, or None: not this user's, cancelled or expired."""
    trip = _live(user).defer("answer").filter(key=key).first()
    return None if trip is None else _said(trip)


def pick(user, key: str, way: int, nights: Sequence[dict] = ()) -> dict:
    """Plan a trip by its way number `way`, through `nights` ([{"point", "name"}]) in order. Nights
    one after the other at one place (`long_ways.SAME_PLACE_M`) are kept as one stop.

    Raises Refused: not_found, not_ready (not waiting for a pick), way, or nights with the `index`
    of the one too far from the way or out of order (None: over NIGHTS_MAX)."""
    trip = _own(user, key)
    if trip.state != State.PICK:
        raise Refused("not_ready")
    if not 0 <= way < len(trip.ways):
        raise Refused("way")
    if len(nights) > NIGHTS_MAX:
        raise Refused("nights")
    kept: list[dict] = []
    # Which of `nights` each kept one is, for a refusal to name.
    asked: list[int] = []
    for index, night in enumerate(nights):
        point, name = [float(v) for v in night["point"][:2]], _named(night.get("name"))
        if kept and metres_between(kept[-1]["point"], point) < long_ways.SAME_PLACE_M:
            kept[-1]["name"] = kept[-1]["name"] or name
            continue
        kept.append({"point": point, "name": name})
        asked.append(index)
    try:
        cuts = _cuts(trip.ways[way], [night["point"] for night in kept])
    except long_ways.NightRefused as refused:
        raise Refused("nights", asked[refused.index]) from None
    if not _move(trip, State.PICK, State.PLANNING, picked=way, nights=kept, cuts=cuts, asked=[]):
        raise Refused("not_ready")
    return _said(_own(user, key))


def retry(user, key: str) -> dict:
    """Go on with a trip that stopped: from its saved stretches, or its search again.

    Raises Refused: not_found, not_ready (it has not stopped), two_open, queue_full or too_many."""
    with transaction.atomic():
        trip = _own(user, key)
        if trip.state != State.FAILED:
            raise Refused("not_ready")
        _room(user, bool(trip.plan.get("test")))
        state = State.PLANNING if trip.cuts else State.FINDING
        if not _move(trip, State.FAILED, state, asked=[], error=""):
            raise Refused("not_ready")
    return _said(_own(user, key))


def cancel(user, key: str) -> bool:
    """Delete a trip and all that is kept of it, in any state, an assistant's drafts of it and
    their links included; whether there was one. A runner at work on it stops at its next router
    call."""
    from .connector import delete_route_drafts

    with transaction.atomic():
        there = bool(_live(user).filter(key=key).delete()[0])
        if there:
            for draft in ConnectorDraft.objects.filter(user_id=user.pk, data__trip=key):
                delete_route_drafts(draft)
    return there


def route(user, key: str) -> dict:
    """A finished trip as a saved route (`api._route_full`), fixed, to open or to save.

    Raises Refused: not_found or not_ready."""
    trip = _own(user, key)
    if trip.state != State.DONE:
        raise Refused("not_ready")
    answer = _unpacked(trip.answer)
    plan = trip.plan
    inputs = {
        "points": [plan["points"][0], *(n["point"] for n in trip.nights), plan["points"][1]],
        "preset": plan["preset"],
        "dials": answer["dials"],
    }
    return {
        "name": _title(trip),
        "source": "plan",
        "fixed": True,
        "distance_m": answer["distance_m"],
        "line": answer["geometry"]["coordinates"],
        "inputs": {"hash": _link(trip, inputs, answer), **inputs},
        "answer": answer,
        "gpx": "",
        "tags": [],
    }


def _named(name) -> str:
    """A place's name as it is kept: one line, and no NUL, which PostgreSQL refuses."""
    return " ".join(str(name or "").replace("\0", " ").split())[:NAME_MAX]


def _live(user):
    return LongTrip.objects.filter(user_id=user.pk, expires_at__gt=timezone.now())


def _own(user, key: str) -> LongTrip:
    trip = _live(user).filter(key=key).first()
    if trip is None:
        raise Refused("not_found")
    return trip


def _of(trips, test: bool):
    """Of these trips, an assistant's test trips, or the others."""
    marked = Q(plan__has_key="test")
    return trips.filter(marked if test else ~marked)


def _same(user, plan: dict) -> LongTrip | None:
    """The user's newest trip between the same places with the same settings."""
    what = ("points", "preset", "dials", "day_mi")
    for trip in _of(_live(user), bool(plan.get("test"))).defer("answer").order_by("-created_at"):
        if all(trip.plan.get(key) == plan[key] for key in what):
            return trip
    return None


def _one_start_at_a_time() -> None:
    """In a transaction: two trips asked for at once are looked at one after the other."""
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_advisory_xact_lock(%s)", [START_LOCK])


def _room(user, test: bool) -> None:
    """Refuse a trip more than the account or the site takes, and count this start against the
    hour's. In a transaction."""
    _one_start_at_a_time()
    if _of(_live(user), test).filter(state__in=OPEN).count() >= OPEN_MAX:
        raise Refused("two_open")
    if _queue().count() >= QUEUE_MAX:
        raise Refused("queue_full")
    counted = ratelimit.take(ratelimit.LONG_TRIP_STARTS, ratelimit.client_key(f"user:{user.pk}"))
    if not counted.allowed:
        raise Refused("too_many", retry_after_s=counted.retry_after_s)


def _queue():
    """The trips the runner has to work on, in its order."""
    return LongTrip.objects.filter(state__in=RUNNING, expires_at__gt=timezone.now()).order_by(
        "created_at", "pk"
    )


def _title(trip: LongTrip) -> str:
    return " to ".join(name for name in trip.plan["names"] if name)[:NAME_MAX] or "Long trip"


def _said(trip: LongTrip, lines: bool = True) -> dict:
    """What a trip's page and the list show of it."""
    done, of, minutes = 0, 0, None
    if trip.state == State.FINDING:
        done, of = min(max(len(trip.asked) - 1, 0), SEARCHES - 1), SEARCHES
    elif trip.cuts:
        of = len(trip.cuts) - 1
        took = list(trip.stretches.values_list("took_s", flat=True))
        done = of if trip.state == State.DONE else len(took)
        if took and trip.state == State.PLANNING:
            # By its own stretches so far; the joining counts as one.
            minutes = math.ceil(sum(took) / len(took) * (of - done + 1) / 60)
    out = {
        "id": trip.key,
        "state": trip.state,
        "names": trip.plan["names"],
        "preset": trip.plan["preset"],
        "done": done,
        "of": of,
        "paused": trip.paused and trip.state in RUNNING,
        "waiting": trip.state in RUNNING
        and _queue().values_list("pk", flat=True).first() != trip.pk,
        "minutes_left": minutes,
        # Kept while it is worked on.
        "expires_at": None if trip.state in RUNNING else trip.expires_at.isoformat(),
        "error": trip.error or None,
        "picked": trip.picked,
        "nights": trip.nights,
        # {"distance_m", "climb_m", "busy_m", "plain"}; empty until done. `plain`: the stretches
        # not searched for calmer streets; not those searched and kept as picked.
        "totals": trip.totals,
        "ways": [],
        **({"test": True} if trip.plan.get("test") else {}),
    }
    for n, way in enumerate(trip.ways):
        shown = {
            "n": n,
            "named_for": way["named_for"],
            "name": way["name"],
            "distance_m": way["distance_m"],
            "climb_m": way["climb_m"],
            "busy_m": sum(way["stress_m"].get(tier, 0.0) for tier in ("3", "4", "5")),
            "ferries": way["ferries"],
            "ferry_m": way["ferry_m"],
        }
        if lines:
            shown |= {"line": way["line"], "towns": way["towns"], "boats": _boats(way)}
        out["ways"].append(shown)
    return out


def _boats(way: dict) -> list[list[float]]:
    """The middle of each ferry crossing on a way, for its mark on the map."""
    if not way["boats"]:
        return []
    line = routing.decode_polyline6(way["line"])
    along = long_ways._along(line)
    return [list(long_ways._on(line, along, (a + b) / 2)) for a, b in way["boats"]]


def _link(trip: LongTrip, inputs: dict, answer: dict) -> str:
    """The trip's points and ride type as the app's own link (frontend/src/lib/planHash.ts)."""
    from .route_posts import plan_hash

    dials = trip.plan["dials"]
    rest: list[tuple[str, object]] = [
        ("sn", f"{i}:{night['name']}") for i, night in enumerate(trip.nights, 1) if night["name"]
    ]
    rest += [("v", 2), ("stress", answer["dials"]["stress"]), ("hills", answer["dials"]["hills"])]
    if dials.get("carrying"):
        rest.append(("carrying", dials["carrying"]))
    rest += [(name, 1) for key, name in LINK_DIALS.items() if dials.get(key)]
    return f"#{plan_hash(inputs, None, answer)}&{urlencode(rest)}"


# --- Rows --------------------------------------------------------------------------------------


def _packed(value) -> bytes:
    return zlib.compress(json.dumps(value, separators=(",", ":")).encode(), 1)


def _unpacked(stored) -> dict:
    return json.loads(zlib.decompress(bytes(stored)))


def _move(trip: LongTrip, before: str, after: str, **fields) -> bool:
    """The trip's next state, and its seven days again; False where it is no longer in `before`, or
    gone. Always an update: a save would bring a cancelled trip back."""
    return bool(
        LongTrip.objects.filter(pk=trip.pk, state=before).update(
            state=after, paused=False, expires_at=timezone.now() + LongTrip.KEPT, **fields
        )
    )


def _cuts(way: dict, nights: Sequence[Sequence[float]] = ()) -> list[list]:
    return [[c.at_m, *c.point, c.night] for c in long_ways.cut(long_ways.Way(**way), nights)]


# --- The runner --------------------------------------------------------------------------------


class Stopping(Exception):
    """The process is to end: the trip goes on in the next one."""


class Gone(Exception):
    """The trip was cancelled, or changed, under the work."""


class Failed(Exception):
    """The trip stops, `code` saying why: no_way, router, stretch, busy or stopped."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


class Watch:
    """Asked before every router call of a trip's work (`routing.watch_cancel`): ends it where the
    trip is gone or the process is to stop, and waits while riders' own plans run, with the
    search's clock stopped."""

    def __init__(self, trip: LongTrip, stop: threading.Event, pause: routing.Pause) -> None:
        self.trip = trip
        self.stop = stop
        self.pause = pause
        self.cancelled = False
        self.why: type[Exception] = Gone
        # Whether the long-ride slot held is this trip's own (a whole search).
        self.own_long = False
        self.paused = False
        self._beat_at = -math.inf

    def check(self, poll: bool = True) -> None:
        if self.cancelled:
            raise routing.PlanCancelled("the long trip stopped")
        if not poll or parallel.inside() or connection.in_atomic_block:
            return
        self._alive()
        if self._riders():
            self.wait(lambda: not self._riders(), GIVE_WAY_S)

    def wait(self, ready: Callable[[], bool], most_s: float, paused: bool = True) -> bool:
        """Wait until `ready`, at most `most_s`; whether it was. `paused`: the trip's page says so
        meanwhile ("Paused: shorter trips go first")."""
        end = time.monotonic() + most_s
        with self.pause.hold():
            while not ready():
                if time.monotonic() >= end:
                    return False
                self._alive(paused=paused)
                self.stop.wait(WAIT_STEP_S)
            self._alive()
        return True

    def _riders(self) -> bool:
        return ratelimit.riders_planning(own_long=self.own_long)

    def _alive(self, paused: bool = False) -> None:
        """The trip's sign of life, every `BEAT_S`, and the check that it is still there."""
        if self.stop.is_set():
            self._end(Stopping)
        now = time.monotonic()
        if now - self._beat_at < BEAT_S and paused == self.paused:
            return
        self._beat_at, self.paused = now, paused
        here = LongTrip.objects.filter(pk=self.trip.pk, state=self.trip.state)
        if not here.update(beat_at=timezone.now(), paused=paused):
            self._end(Gone)

    def _end(self, why: type[Exception]) -> None:
        self.cancelled, self.why = True, why
        raise routing.PlanCancelled("the long trip stopped")


class Runner:
    """Works on one trip at a time, the oldest first, a search or a stretch at a turn."""

    def __init__(self, stop: threading.Event | None = None) -> None:
        self.stop = stop or threading.Event()
        # The one runner's lock has a connection of its own: what else uses the thread's may close
        # it (`ratelimit.release`), and the lock with it.
        self._lock = connection.copy()
        self._swept = -math.inf

    def run(self) -> None:
        """Until `stop`. With LONG_TRIPS off it only deletes what has expired."""
        while not self.stop.is_set():
            worked = False
            try:
                worked = self.turn()
            except DatabaseError as error:
                # A restart of PostgreSQL: the next turn connects again.
                logger.warning("long trips: the database did not answer (%s)", type(error).__name__)
                connection.close()
                self._lock.close()
            if not worked:
                self.stop.wait(LOOK_S)
        self._lock.close()

    def turn(self) -> bool:
        """One look at the queue; whether there was work."""
        if time.monotonic() - self._swept >= SWEEP_S:
            self._swept = time.monotonic()
            if count := LongTrip.drop_expired():
                logger.info("long trips: %d expired", count)
        if not settings.LONG_TRIPS or not self._only_one():
            return False
        trip = _queue().defer("answer").first()
        if trip is None:
            return False
        self.work(trip)
        return True

    def _only_one(self) -> bool:
        """Whether this is the one runner: the lock is held as long as its connection lives."""
        if self._lock.connection is not None and self._lock.is_usable():
            return True
        self._lock.close()
        with self._lock.cursor() as cursor:
            cursor.execute("SELECT pg_try_advisory_lock(%s)", [RUNNER_LOCK])
            held = bool(cursor.fetchone()[0])
        if not held:
            self._lock.close()
        return held

    def work(self, trip: LongTrip) -> None:
        """A trip's next piece of work, whatever becomes of it."""
        before = trip.state
        try:
            with routing.pausable() as pause:
                watch = Watch(trip, self.stop, pause)
                token = routing.watch_cancel(watch)
                try:
                    if trip.state == State.FINDING:
                        _find(trip, watch)
                    else:
                        _plan(trip, watch)
                except routing.PlanCancelled:
                    raise watch.why from None
                finally:
                    routing.unwatch_cancel(token)
        except Stopping:
            logger.info("long trips: stopped while %s", before)
        except Gone:
            logger.info("long trips: one cancelled while %s", before)
        except DatabaseError:
            raise
        except Exception as error:
            code = error.code if isinstance(error, Failed) else "internal"
            if code == "internal":
                # Where, never what: an error's words may hold a place.
                at = traceback.extract_tb(error.__traceback__)[-1]
                logger.error(
                    "long trips: %s at %s:%s", type(error).__name__, at.filename, at.lineno
                )
            logger.warning("long trips: one failed while %s (%s)", before, code)
            _move(trip, before, State.FAILED, error=code)


def _dials(trip: LongTrip) -> routing.Dials:
    return routing.Dials(**trip.plan["dials"], when=long_ways.WHEN)


def _ask(trip: LongTrip, what: str) -> None:
    """Write down what is about to start. Started `TRIES` times and never finished, it has most
    likely ended the process each time: the trip stops there."""
    if trip.asked.count(what) >= TRIES:
        raise Failed("stopped")
    trip.asked = [*trip.asked, what]
    _keep(trip, asked=trip.asked)


def _keep(trip: LongTrip, **fields) -> None:
    if not LongTrip.objects.filter(pk=trip.pk, state=trip.state).update(**fields):
        raise Gone


@contextmanager
def _a_try(trip: LongTrip, what: str):
    """`_ask`, for work a new process does again: an orderly stop is not counted."""
    _ask(trip, what)
    try:
        yield
    except routing.PlanCancelled:
        LongTrip.objects.filter(pk=trip.pk, state=trip.state).update(asked=trip.asked[:-1])
        raise


# --- Finding ---


def _memory_free() -> bool:
    try:
        with open(MEMINFO) as file:
            free = next(line for line in file if line.startswith("MemAvailable:"))
        return int(free.split()[1]) >= MEMORY_KIB
    except (OSError, StopIteration, ValueError):
        # Not Linux, or not a host that says.
        return True


def _find(trip: LongTrip, watch: Watch) -> None:
    """The whole ways. A search is never repeated by itself: each costs the router a gigabyte or
    two, and one that ended the process would again. So a trip found half searched stops, and the
    rider may try again."""
    if trip.asked:
        raise Failed("stopped")
    held: list | None = None
    free_until = -math.inf

    def give_back() -> None:
        nonlocal held, free_until
        slot, held, watch.own_long = held, None, False
        if slot:
            ratelimit.release(slot)
            free_until = time.monotonic() + SLOT_GAP_S

    def take() -> bool:
        nonlocal held
        held = ratelimit.take_background(ratelimit.LONG_ROUTING_IN_FLIGHT, ratelimit.SITE_WIDE)
        watch.own_long = held is not None
        return held is not None

    def searching(key: str) -> None:
        # Nobody is planning: the gap between two searches is no pause to a rider.
        watch.wait(lambda: time.monotonic() >= free_until, 2 * SLOT_GAP_S, paused=False)
        if not watch.wait(_memory_free, AWAY_S):
            raise Failed("busy")
        watch.wait(lambda: not ratelimit.riders_planning(), QUIET_S)
        if not watch.wait(take, AWAY_S):
            raise Failed("busy")
        _ask(trip, key)

    plan = trip.plan
    try:
        ways = long_ways.find_ways(
            plan["points"],
            plan["preset"],
            _dials(trip),
            day_mi=plan["day_mi"],
            searching=searching,
            # The slot is the search's alone: rating the way takes as long, on small requests.
            searched=give_back,
        )
    except routing.PlanCancelled:
        raise
    except (routing.NoRoute, routing.TooLong):
        raise Failed("no_way") from None
    except (routing.RouterUnavailable, routing.DeadlineExceeded):
        raise Failed("router") from None
    finally:
        give_back()
    found = [dataclasses.asdict(way) for way in ways]
    logger.info("long trips: %d searches, %d ways", len(trip.asked), len(found))
    state, more = State.PICK, {}
    if len(found) == 1 and not plan["always_pick"]:
        state, more = State.PLANNING, {"picked": 0, "cuts": _cuts(found[0])}
    if not _move(trip, State.FINDING, state, ways=found, asked=[], **more):
        raise Gone


# --- Planning ---


def _plan(trip: LongTrip, watch: Watch) -> None:
    """The next stretch, or the join."""
    build = (
        ValhallaUpstream.objects.filter(variant="standard")
        .values_list("build_id", flat=True)
        .first()
        or ""
    )
    if build != trip.build:
        # A new map: every stretch again, from the same cuts, so a trip is never on two.
        trip.stretches.all().delete()
        trip.build, trip.asked = build, []
        _keep(trip, build=build, asked=[])
    have = set(trip.stretches.values_list("n", flat=True))
    left = [n for n in range(len(trip.cuts) - 1) if n not in have]
    if left:
        with _a_try(trip, f"stretch {left[0]}"):
            _plan_stretch(trip, watch, left[0])
        return
    settle = _to_settle(trip)
    if settle:
        for n in settle:
            with _a_try(trip, f"plain {n}"):
                _plan_plain(trip, watch, n)
        return
    with _a_try(trip, "join"):
        _finish(trip)


def _heading(trip: LongTrip, line: list, along: list[float], n: int) -> float | None:
    """The way the picked line runs at stretch `n`'s start; None at a night stop, which the rider
    may leave as they like."""
    at_m, *place, night = trip.cuts[n]
    if night is not None:
        return None
    return bearing_lonlat(place, long_ways._at(line, along, at_m + HEADING_M))


def _patiently(watch: Watch, ask: Callable):
    """What `ask` answers, through a router that is away for a while. Raises DeadlineExceeded where
    the router is there and out of time."""
    away_until = time.monotonic() + AWAY_S
    step_s = AWAY_FIRST_S
    while True:
        try:
            return ask()
        except routing.RouterTimedOut as error:
            raise routing.DeadlineExceeded(str(error)) from None
        except routing.RouterUnavailable:
            if time.monotonic() + step_s > away_until:
                raise Failed("router") from None
            logger.warning("long trips: the router is away, %.0f s", step_s)
            until = time.monotonic() + step_s
            watch.wait(lambda until=until: time.monotonic() >= until, 2 * step_s)
            step_s = min(2 * step_s, AWAY_STEP_S)


def _planned(trip: LongTrip, watch: Watch, n: int, end: int, quick: bool) -> dict:
    """The planner's answer from cut `n` to cut `end`. `quick`: the router's own way, at the
    traffic slider the picked way was found with, so that it is that way again. Raises NoRoute,
    TooLong or DeadlineExceeded where there is no answer to be had."""
    line = routing.decode_polyline6(trip.ways[trip.picked]["line"])
    dials = dataclasses.replace(
        _dials(trip),
        # Every cut is where the last stretch ended, never moved to a better spot near it.
        exact=(0, 1),
        heading=_heading(trip, line, long_ways._along(line), n),
        # A cut on a dirt trail does not open dirt trails to this stretch alone.
        trail_touch=False,
        # No date was given: no ferry's season is checked, as the finished trip's card says.
        ferry_seasons=False,
    )
    stress = dials.stress
    if quick:
        stress = long_ways.found_at(trip.ways[trip.picked]["key"], stress)
    points = [trip.cuts[n][1:3], trip.cuts[end][1:3]]

    def ask() -> dict:
        budget = FollowUp(budget_s=STRETCH_BUDGET_S)
        with lang.speaking(trip.plan["lang"]), routing.following_up(budget):
            answered = routing.plan_onward(
                points,
                trip.plan["preset"],
                dials=dataclasses.replace(dials, stress=stress),
                quick=quick,
                candidates=False,
            )
        if stress != dials.stress:
            # The trip is at the rider's own slider, whatever found a part of it.
            own = long_ways._sliders(trip.plan["preset"], dials)[0]
            answered["dials"] = {**answered["dials"], "stress": own}
        return answered

    return _patiently(watch, ask)


def _or_none(trip: LongTrip, watch: Watch, n: int, end: int) -> tuple[dict, bool] | None:
    """(answer, whether it is the router's own way) from cut `n` to cut `end`; None where there is
    neither."""
    for quick in (False, True):
        try:
            return _planned(trip, watch, n, end, quick), quick
        except routing.PlanCancelled:
            raise
        except (routing.NoRoute, routing.TooLong, routing.DeadlineExceeded) as error:
            logger.info(
                "long trips: a stretch %s: %s", "plain" if quick else "", type(error).__name__
            )
    return None


def _rating(trip: LongTrip, watch: Watch, line: Sequence) -> long_ways.Rating | None:
    """A line's rating; None where it cannot be had."""
    try:
        return _patiently(
            watch, lambda: long_ways.rate_line(line, trip.plan["preset"], _dials(trip))
        )
    except routing.PlanCancelled:
        raise
    except routing.DeadlineExceeded:
        return None


def _held(one: long_ways.Rating, picked: long_ways.Rating) -> bool:
    """Whether a stretch rides no more busy road than the rider picked, but for a little."""
    return (
        one.lts4_m <= picked.lts4_m + MORE_LTS4_M
        and one.busy_m <= (1 + MORE_BUSY_SHARE) * picked.busy_m + MORE_BUSY_M
    )


def _no_worse(searched: long_ways.Rating, picked: long_ways.Rating) -> bool:
    return searched.total_m <= picked.total_m + SAME_TOTAL_M and _held(searched, picked)


def _as_picked(trip: LongTrip, watch: Watch, n: int, end: int, searched: dict) -> dict | None:
    """The router's own way from cut `n` to cut `end`, where it is to stand in place of the
    `searched` one; None where the search made the picked way no worse, or nothing can tell.

    The picked way's own line is rated first, which routes nothing; only a searched stretch that
    fails against it costs a plan. The router's answer is then the one it is held to, as the night
    stops off the way are ridden to in both. Where that answer strays from the picked way onto
    busier road and the searched one does not, the searched one stays."""
    found = _rating(trip, watch, searched["geometry"]["coordinates"])
    if found is None:
        return None
    line = routing.decode_polyline6(trip.ways[trip.picked]["line"])
    along = long_ways._along(line)
    begin_m, end_m = trip.cuts[n][0], trip.cuts[end][0]
    way = _rating(trip, watch, long_ways.part(line, along, begin_m, end_m))
    if way is not None and _no_worse(found, way):
        return None
    try:
        answered = _planned(trip, watch, n, end, quick=True)
    except routing.PlanCancelled:
        raise
    except (routing.NoRoute, routing.TooLong, routing.DeadlineExceeded):
        return None
    own = _rating(trip, watch, answered["geometry"]["coordinates"])
    if own is None or _no_worse(found, own):
        return None
    off_way = any(
        metres_between(place, long_ways._on(line, along, at_m)) > long_ways.SAME_PLACE_M
        for at_m, *place, _night in (trip.cuts[n], trip.cuts[end])
    )
    if way is not None and not off_way and _held(found, way) and not _held(own, way):
        return None
    return answered


def _plan_stretch(trip: LongTrip, watch: Watch, n: int) -> None:
    began = time.monotonic()
    cuts, end = trip.cuts, n + 1
    found = _or_none(trip, watch, n, end)
    if found is None and n + 2 < len(cuts) and cuts[n + 1][3] is None:
        # The cut itself may be the trouble: as one with the next stretch.
        end = n + 2
        found = _or_none(trip, watch, n, end)
        cuts = cuts[: n + 1] + cuts[n + 2 :]
    if found is None:
        raise Failed("stretch")
    answered, plain = found
    kept = False
    if not plain and (own := _as_picked(trip, watch, n, end, answered)) is not None:
        # A search that ran out of time did not show there is nothing calmer.
        kept = not answered["provisional"]
        answered, plain = own, not kept
    _save(trip, n, answered, plain, time.monotonic() - began, cuts, kept)
    logger.info(
        "long trips: stretch %d of %d%s", n + 1, len(cuts) - 1, ", as picked" if kept else ""
    )


def _plan_plain(trip: LongTrip, watch: Watch, n: int) -> None:
    """Put the router's own way back on stretch `n`."""
    row = trip.stretches.defer("answer").get(n=n)
    try:
        answered = _planned(trip, watch, n, n + 1, quick=True)
    except routing.PlanCancelled:
        raise
    except (routing.NoRoute, routing.TooLong, routing.DeadlineExceeded):
        # There is none to put back: the stretch stays as it is, and is not asked about again.
        trip.stretches.filter(n=n).update(plain=True)
        return
    _save(trip, n, answered, True, row.took_s, trip.cuts)


def _save(
    trip: LongTrip,
    n: int,
    answered: dict,
    plain: bool,
    took_s: float,
    cuts: list,
    kept: bool = False,
) -> None:
    """Keep a stretch, and the cuts it leaves, together, where the trip is still there. `kept`: it
    was searched, and the router's own way is the better one (`_as_picked`)."""
    from .api import _clean_answer

    answer, problem = _clean_answer(answered)
    if problem:
        raise Failed("stretch")
    with transaction.atomic():
        here = LongTrip.objects.select_for_update().filter(pk=trip.pk, state=trip.state)
        if not here.exists():
            raise Gone
        LongTripStretch.objects.update_or_create(
            trip=trip,
            n=n,
            defaults={
                # An answer whose time ran out before it was read is not a searched one either.
                "plain": not kept and (plain or bool(answer["provisional"])),
                "kept": kept,
                "took_s": took_s,
                "distance_m": answer["distance_m"],
                "answer": _packed(answer),
            },
        )
        here.update(cuts=cuts)


def _stretches(trip: LongTrip):
    """Each stretch's row with its answer, one in memory at a time."""
    for row in trip.stretches.order_by("n").iterator(chunk_size=1):
        answer = _unpacked(row.answer)
        row.answer = None
        yield row, answer


def _to_settle(trip: LongTrip) -> list[int]:
    """The stretches to put the router's own way back on, for the whole trip's sake: both beside a
    cut the trip rides back over, or, where the trip is longer than it may be, the one that gained
    the least calm for its extra miles."""
    way = trip.ways[trip.picked]
    rows, retraced, gains = [], set(), []
    before: list | None = None
    for row, answer in _stretches(trip):
        rows.append(row)
        line = answer["geometry"]["coordinates"]
        a_m, b_m = trip.cuts[row.n][0], trip.cuts[row.n + 1][0]
        if before is not None and trip.cuts[row.n][3] is None and _retraced(before, line):
            retraced |= {row.n - 1, row.n}
        before = line
        extra_m = row.distance_m - (b_m - a_m)
        if not (row.plain or row.kept) and extra_m > 0:
            way_busy_m = sum(max(0.0, min(b, b_m) - max(a, a_m)) for a, b in way["busy"])
            busy_m = sum(answer["stress_m"][tier] for tier in ("3", "4", "5"))
            gains.append(((way_busy_m - busy_m) / extra_m, row.n))
    own = {row.n for row in rows if row.plain or row.kept}
    if retraced - own:
        return sorted(retraced - own)
    ratio = presets.PRESETS[trip.plan["preset"]].ceiling_ratio or CEILING_RATIO
    limit_m = max(ratio * min(w["distance_m"] for w in trip.ways), way["distance_m"])
    # There and back to each night stop off the way, which the rider asked for.
    line = routing.decode_polyline6(way["line"])
    along = long_ways._along(line)
    limit_m += sum(
        2 * metres_between(place, long_ways._at(line, along, at_m))
        for at_m, *place, night in trip.cuts
        if night is not None
    )
    if sum(row.distance_m for row in rows) > limit_m and gains:
        return [min(gains)[1]]
    return []


def _retraced(before: list, after: list) -> bool:
    """Whether the second line goes back over the first where they meet (`refine.joined_retrace_m`,
    on the lines)."""

    def marks(line: list) -> list[tuple[float, float, float, float]]:
        out, along = [], 0.0
        for p, q in zip(line, line[1:], strict=False):
            metres = metres_between(p, q)
            if along > refine.CUT_REACH_M:
                break
            out.append((along, (p[0] + q[0]) / 2, (p[1] + q[1]) / 2, metres))
            along += metres
        return out

    def twice(found: list) -> float:
        return refine._retrace_of(found, [0] * len(found), [])

    tail, head = marks(before[::-1])[::-1], marks(after)
    return twice(tail + head) - twice(tail) - twice(head) > refine.RETRACE_SLACK_M


def _finish(trip: LongTrip) -> None:
    """The stretches as one route."""
    from .api import _clean_answer

    parts, plain, kept = [], 0, 0
    for row, answer in _stretches(trip):
        parts.append(answer)
        plain += row.plain
        kept += row.kept
    nights = [cut[3] is not None for cut in trip.cuts[1:-1]]
    with lang.speaking(trip.plan["lang"]):
        joined = long_trip_join.join(parts, nights)
    whole, problem = _clean_answer(joined)
    # As joined: the schema would write back the empty fields left out to make it fit.
    answer = {**(whole or {}), **joined}
    if problem:
        raise Failed("join")
    if not long_trip_join.fits(answer):
        logger.warning("long trips: one is too large to save")
    del parts, joined, whole
    stress = answer["stress_m"]
    totals = {
        "distance_m": answer["distance_m"],
        "climb_m": answer["climb_m"],
        "busy_m": sum(stress[tier] for tier in ("3", "4", "5")),
        "plain": plain,
    }
    with transaction.atomic():
        if not _move(trip, State.PLANNING, State.DONE, answer=_packed(answer), totals=totals):
            raise Gone
        trip.stretches.all().delete()
    logger.info(
        "long trips: done, %d stretches, %d plain, %d as picked, %.0f mi",
        len(nights) + 1,
        plain,
        kept,
        answer["distance_m"] / MI,
    )
