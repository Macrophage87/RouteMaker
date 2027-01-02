"""The live work-zone feeds: fetched by the worker, kept as one shared copy, read by the planner.

FOLLOWUP-WORKZONES (OWNER-DECISIONS 341-349). `routemaker.workzones` reads the
feeds; this module is the part that touches the network and the database.

- **Fetching.** The worker's `refresh_work_zones` task (config.procrastinate, every
  `REFRESH_MINUTES` minutes: 346's "about 5 min, without overburdening the feed")
  calls `refresh()`, which reads each configured feed with up to `TRIES` tries, and
  keeps the last good copy of a feed that fails. Maryland needs no key. Virginia's
  feed needs the owner's SmarterRoads key, read from the environment variable
  `SMARTERROADS_TOKEN` on the worker only (346: "the key stays server-side only");
  without it Virginia is off and nothing is asked of VDOT. The key is never logged:
  every message names the feed, not its URL.
- **Placing.** A line the feed gives only by its ends (Maryland's MultiPoint) is put on the
  road between them (`place`): the router's way by car from one end to the other, kept only
  when it is the road the feed names (`rules.road_fits`). Each place is remembered with the
  feed's copy, so a refresh routes only what is new, and at most `MAX_NEW_PLACES` of them in
  `PLACE_BUDGET_S`; what is not yet placed (or met the router down) is placed at a later
  refresh. A zone on a road no bicycle may use (an Interstate, or a road the map bars:
  `without_barred`) is not kept at all, and one that runs onto such a road is cut where it does.
- **Keeping.** One row of `core.models.BikeshareFeedCache` under the key `KEY`
  (`BikeshareFeedCache.WORKZONES`; the model says why it shares that table), replaced
  at each refresh: the zones as parsed (not the raw feed), when each feed was last
  read, and whether its last read failed. No history is kept; the table is left out of
  the nightly dump and refills itself.
- **Reading.** The planner asks `snapshot()`, which reads that row at most once every
  `READ_TTL_S` seconds a process. A feed read within `STALE_AFTER_S` is current;
  within `DROP_AFTER_S` it is used and labelled stale; older, or never read, its
  zones are not used and the planner says work zones there could not be checked
  (346: "if the feed is suspended, the planner labels it unavailable").
"""

from __future__ import annotations

import json
import logging
import math
import os
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from functools import lru_cache, reduce
from pathlib import Path

from routemaker import coverage, lang
from routemaker import workzones as rules
from routemaker import zones as time_zones
from routemaker.lang import t

from . import feed_sense

logger = logging.getLogger(__name__)

KEY = "workzones"  # its row in `bikeshare_feed_cache`: BikeshareFeedCache.WORKZONES
REFRESH_MINUTES = 5
TRIES = 3
RETRY_WAIT_S = 2.0
TIMEOUT_S = 20.0
MAX_BYTES = 30_000_000
STALE_AFTER_S = 20 * 60.0
DROP_AFTER_S = 2 * 60 * 60.0
READ_TTL_S = 60.0
USER_AGENT = "RouteMaker-work-zones"
# Putting the feeds' end-to-end lines on the road (`place`): at most this many router calls a
# refresh, inside this much of it, each with this timeout.
MAX_NEW_PLACES = 50
PLACE_BUDGET_S = 2 * 60.0
PLACE_TIMEOUT_S = 10.0
TOKEN_ENV = "SMARTERROADS_TOKEN"

# The WZDx Feed Registry's entries (datahub.transportation.gov, read 2026-10-11):
# Maryland's v4.1 feed, public, refreshed every minute; VDOT's v4 feed through
# SmarterRoads, which takes the subscriber's key as `token`.
FEEDS = {
    "md": "https://filter.ritis.org/wzdx_v4.1/mdot.geojson",
    "va": (
        "https://data.511-atis-ttrip-prod.iteriscloud.com/smarterRoads/workzone/"
        "workZoneJSON/current/workZone.json"
    ),
    # DelDOT's work zones (WZDx v4.1, published by HaulHub, CC0 in its feed_info; checked
    # 2026-12-22: every zone a LineString, nearly all with `vehicle_impact` "unknown", read as
    # "lane closures not stated").
    "de": "https://wzdx.e-dot.com/del_dot_feed_wzdx_v4.1.geojson",
}
NEEDS_TOKEN = frozenset({"va"})
# A feed whose state the home box does not reach, read only once the map serves its joined
# area (`coverage.joined`), so the worker asks nothing of a host before its area is built and no
# plan is told that feed is down.
FEED_AREAS = {"de": "maryland-delaware"}


def wanted_here(source: str) -> bool:
    """Whether the map serves `source`'s area (`FEED_AREAS`; the home area's always)."""
    return source not in FEED_AREAS or FEED_AREAS[source] in coverage.joined()


def public() -> frozenset[str]:
    """The feeds read without a key, where their area is served."""
    return frozenset(s for s in FEEDS if s not in NEEDS_TOKEN and wanted_here(s))


CURRENT, STALE, UNAVAILABLE = "current", "stale", "unavailable"

Fetch = Callable[[str, float], bytes]


class FeedError(Exception):
    """A feed could not be read; the message never carries the URL or the key."""


def token() -> str:
    return os.environ.get(TOKEN_ENV, "").strip()


def configured() -> dict[str, str]:
    """The feeds to read, with their URLs (the key added where one is needed)."""
    out = {}
    for source, url in FEEDS.items():
        if not wanted_here(source):
            continue
        if source in NEEDS_TOKEN:
            key = token()
            if not key:
                continue
            url = f"{url}?{urllib.parse.urlencode({'token': key})}"
        out[source] = url
    return out


def http_get(url: str, timeout: float) -> bytes:
    request = urllib.request.Request(
        url, headers={"Accept": "application/json", "User-Agent": USER_AGENT}
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310
            body = feed_sense.body(response, MAX_BYTES + 1)
    except urllib.error.HTTPError as error:
        raise FeedError(f"HTTP {error.code}") from None
    except Exception as error:  # noqa: BLE001 - every failure is a FeedError
        # The reason's type only, whatever went wrong (a URLError, an SSL error, an
        # http.client IncompleteRead or InvalidURL): their text can repeat the URL,
        # and with it the key. One feed failing never stops the other's refresh.
        raise FeedError(type(error).__name__) from None
    if len(body) > MAX_BYTES:
        raise FeedError("larger than expected")
    return body


def read_feed(
    source: str, url: str, fetch: Fetch = http_get, sleep=time.sleep, now: datetime | None = None
) -> tuple[list[rules.Zone], str | None]:
    """One feed's zones, with up to `TRIES` tries, and why the feed's own update date says it
    has stopped being fed (`feed_sense.frozen`), or None."""
    last: Exception | None = None
    for attempt in range(TRIES):
        if attempt:
            sleep(RETRY_WAIT_S * attempt)
        try:
            document = json.loads(fetch(url, TIMEOUT_S))
            feed_sense.rows(document, "features")
            zones = rules.parse_feed(document, source)
        except (FeedError, *feed_sense.MISREAD) as error:
            last = error
            continue
        return zones, feed_sense.frozen(document, now or _now())
    raise FeedError(f"{source}: {last}")


def _now() -> datetime:
    return datetime.now(UTC)


def road_line(a, b, roads) -> list | None:
    """The road from `a` to `b` (lon, lat): the router's way by car, asked both ways round for
    a one-way road, kept only when it is the road the feed means (`rules.road_fits`), thinned
    to `rules.PLACED_TOLERANCE_M`; None where there is none such. RouterUnavailable where the
    router could not be asked."""
    from django.conf import settings

    from . import routing

    url = f"{settings.VALHALLA_UPSTREAMS['standard'].rstrip('/')}/route"
    chord = rules.line_m([a, b])
    for start, end in ((a, b), (b, a)):
        payload = {
            "locations": [{"lon": start[0], "lat": start[1]}, {"lon": end[0], "lat": end[1]}],
            "costing": "auto",
            "directions_type": "maneuvers",
            "units": "kilometers",
        }
        try:
            answer = routing._transport(url, payload, PLACE_TIMEOUT_S)
        except routing.RouterRefused:
            continue  # no way that direction (a one-way road): RouterUnavailable is raised
        legs = (answer.get("trip") or {}).get("legs") or []
        if len(legs) != 1:
            continue
        shape = [list(p) for p in routing.decode_polyline6(legs[0].get("shape", ""))]
        if len(shape) < 2:
            continue
        maneuvers = legs[0].get("maneuvers") or []
        routed = float((legs[0].get("summary") or {}).get("length") or 0.0) * 1000
        named = sum(
            float(m.get("length") or 0.0) * 1000
            for m in maneuvers
            if any(rules.road_named(str(n), roads) for n in m.get("street_names") or [])
        )
        names_known = bool(roads) and any(m.get("street_names") for m in maneuvers)
        if rules.road_fits(chord, routed, named, names_known):
            shape = shape if start == a else shape[::-1]
            return rules.simplify_m(shape, rules.PLACED_TOLERANCE_M)
    return None


def place(zones, kept: dict | None, now: datetime, out_of_time=lambda: False, find=None):
    """`zones` with each line the feed gave only by its ends (`from_ends`) put on the road
    (`road_line`), and the places used, to keep with the feed's copy. A line not put on the
    road stays the feed's straight line; one longer than `rules.DRAW_STRAIGHT_M` marks the zone
    `approximate`, and the map does not draw it. A router failure is not remembered; two in a
    row stop the look-ups for this refresh."""
    from dataclasses import replace

    from . import routing
    from .closure_sources import PlaceLater, Places

    find = find or road_line
    failed = 0  # router failures in a row: two stop the look-ups for this refresh

    def look(a, b, roads):
        nonlocal failed
        try:
            line = find(a, b, roads)
        except routing.RouterUnavailable:
            failed += 1
            raise PlaceLater from None
        failed = 0
        return line

    places = Places(kept, now, MAX_NEW_PLACES, lambda: failed >= 2 or out_of_time())
    out = []
    for zone in zones:
        if zone.from_ends and len(zone.line) == 2 and rules.gaps(zone.line):
            a, b = zone.line
            key = "road:{:.6f},{:.6f}:{:.6f},{:.6f}:{}".format(*a, *b, "|".join(zone.roads))
            piece = places.get(key, lambda a=a, b=b, roads=zone.roads: look(a, b, roads))
            if piece:
                zone = replace(zone, line=rules.join_pieces(zone.line, {0: piece}))
            else:
                zone = replace(zone, approximate=rules.line_m(zone.line) > rules.DRAW_STRAIGHT_M)
        out.append(zone)
    return out, places.used


def without_barred(zones, schema: str | None = None) -> list:
    """`zones` less those on roads the map bars to bicycles (the live segment table's
    map_class 'barred': a motorway or its ramp, a road tagged bicycle=no, MDOT SHA's
    prohibited roads), each checked at its `rules.barred_samples`: a sample is on a barred
    road when its nearest road within `rules.BARRED_NEAR_M` is barred. Nearest, so a street
    through an interchange or a frontage road beside a motorway is not barred. A zone at least
    `rules.BARRED_SHARE` barred is dropped; one that starts or ends on a barred road keeps
    the rest (`rules.open_part`). One query for all of them; all kept as they are where the
    table cannot be read."""
    from dataclasses import replace

    from django.conf import settings
    from django.db import DatabaseError, connection, transaction

    from pipeline.schema import validate_schema_name

    ids, at, lons, lats = [], [], [], []
    for index, zone in enumerate(zones):
        for k, p in enumerate(rules.barred_samples(zone.line)):
            ids.append(index)
            at.append(k)
            lons.append(p[0])
            lats.append(p[1])
    if not ids:
        return list(zones)
    try:
        schema = validate_schema_name(schema or settings.SEGMENT_SCHEMA_LIVE)
        with transaction.atomic(), connection.cursor() as cursor:
            cursor.execute(
                f"""
                WITH p AS (
                    SELECT z, k, ST_SetSRID(ST_MakePoint(x, y), 4326) AS g
                    FROM unnest(%s::int[], %s::int[], %s::float8[], %s::float8[]) AS t(z, k, x, y)
                )
                SELECT p.z, p.k, coalesce(near.map_class = 'barred', false)
                FROM p LEFT JOIN LATERAL (
                    SELECT s.map_class FROM {schema}.segment AS s
                    WHERE s.geometry && ST_Expand(p.g, 0.0003)
                      AND ST_DWithin(s.geometry::geography, p.g::geography, %s)
                    ORDER BY ST_Distance(s.geometry::geography, p.g::geography) LIMIT 1
                ) AS near ON true
                ORDER BY p.z, p.k
                """,
                [ids, at, lons, lats, rules.BARRED_NEAR_M],
            )
            rows = cursor.fetchall()
    except (DatabaseError, ValueError) as error:
        logger.info(
            "work zones: the map's barred roads could not be read (%s)", type(error).__name__
        )
        return list(zones)
    barred: dict[int, list[bool]] = {}
    for z, _k, flag in rows:
        barred.setdefault(z, []).append(bool(flag))
    out = []
    for index, zone in enumerate(zones):
        line = rules.open_part(zone.line, barred.get(index, []))
        if line is None:
            continue
        out.append(zone if line is zone.line else replace(zone, line=tuple(line)))
    return out


def refresh(fetch: Fetch = http_get, sleep=time.sleep, now: Callable[[], datetime] = _now) -> str:
    """Read every configured feed and replace the shared copy. A feed that fails keeps
    its last good zones and the time they were read. Returns a line for the run row.

    The copy is saved first, then the run fails (FeedError) when a configured feed's last
    good read is older than `STALE_AFTER_S`, or it has none (review OPS-3): a feed down
    for good used to leave every run a success while the planner called its zones stale,
    so nothing alerted. One failed tick inside the twenty minutes is not a failure."""
    from .models import BikeshareFeedCache

    row = BikeshareFeedCache.objects.filter(key=KEY).first()
    payload = row.payload if row is not None and isinstance(row.payload, dict) else {}
    feeds = dict(payload.get("feeds") or {})
    said = []
    wanted = configured()
    for source in list(feeds):
        if source not in wanted:
            del feeds[source]  # Virginia's key removed: its zones go with it
    end = time.monotonic() + PLACE_BUDGET_S

    def out_of_time() -> bool:
        return time.monotonic() >= end

    doubted = []
    for source, url in wanted.items():
        try:
            zones, frozen = read_feed(source, url, fetch, sleep, now())
        except FeedError as error:
            logger.warning("work zones: the %s feed could not be read (%s)", source, error)
            kept = feeds.get(source) or {}
            feeds[source] = {**kept, "failed_at": now().isoformat()}
            said.append(f"{source} failed")
            continue
        # Roads bicycles may not use (the owner, 2026-10-25): an Interstate by name before it is
        # placed, a road the map bars once it is on the road.
        zones = [zone for zone in zones if not rules.on_interstate(zone)]
        zones, placed = place(zones, (feeds.get(source) or {}).get("placed"), now(), out_of_time)
        zones = without_barred(zones)
        # A feed that still answers but has stopped making sense (`core.feed_sense`): a read of
        # none from a usually busy feed is not taken while its last copy is in use (not a small
        # share: zones in force now can fall a long way when a night's work ends); a feed its
        # publisher stopped updating is taken but flagged. Both fail the run.
        kept = feeds.get(source) or {}
        kept_at = rules._when(kept.get("read_at"))
        why = None
        if kept.get("zones") and kept_at and (now() - kept_at).total_seconds() <= DROP_AFTER_S:
            why = feed_sense.doubt(kept.get("counts"), len(zones), shrink=False)
        if why is not None:
            logger.warning("work zones: the %s feed %s; its last copy kept", source, why)
            feeds[source] = {**kept, "failed_at": now().isoformat()}
            said.append(f"{source} {why}")
            doubted.append(source)
            continue
        feeds[source] = {
            "read_at": now().isoformat(),
            "failed_at": None,
            "zones": [zone.to_json() for zone in zones],
            "placed": placed,
            "counts": feed_sense.remember(kept.get("counts"), len(zones), shrink=False),
        }
        said.append(f"{source} {len(zones)} zones")
        if frozen is not None:
            logger.warning("work zones: the %s feed is %s", source, frozen)
            said.append(f"{source} {frozen}")
            doubted.append(source)
    BikeshareFeedCache.objects.update_or_create(
        key=KEY,
        defaults={"payload": {"feeds": feeds}, "fetched_at": now(), "failed_at": None},
    )
    forget()
    line = "work zones: " + (", ".join(said) if said else "no feed configured")
    stale = []
    for source in wanted:
        when = rules._when(feeds[source].get("read_at"))
        if when is None or (now() - when).total_seconds() > STALE_AFTER_S:
            stale.append(source)
    problems = []
    if stale:
        problems.append(f"no good read in {STALE_AFTER_S / 60:.0f} minutes: {', '.join(stale)}")
    if doubted:
        problems.append(f"read did not make sense: {', '.join(doubted)}")
    if problems:
        raise FeedError(f"{line}; {'; '.join(problems)}")
    return line


@dataclass(frozen=True)
class Snapshot:
    zones: tuple[rules.Zone, ...] = ()
    # source -> CURRENT, STALE or UNAVAILABLE, for every configured feed.
    status: dict[str, str] = field(default_factory=dict)
    read_at: dict[str, str | None] = field(default_factory=dict)
    # DC's park-level and text-only notices (`core.closure_sources`, v0.7.0).
    notices: tuple = ()


_lock = threading.Lock()
_cached: tuple[float, Snapshot] | None = None


# The snapshot itself, not its id(): an id can be reused once a snapshot is collected.
_stamp: tuple[Snapshot, int, str] | None = None


def closures_stamp(now: datetime | None = None) -> str:
    """A short fingerprint of the closures in force now that routes go round (DDOT's permits
    and blocked bike lanes left out): it changes when one starts, ends or is added. A ride asks
    for it each minute and checks its line again only when it changes (Stephen 2026-11-12:
    sudden closures, a crash or police activity, offered a reroute)."""
    import hashlib

    global _stamp
    found = snapshot()
    moment = now or _now()
    minute = int(moment.timestamp() // 60)
    with _lock:
        if _stamp is not None and _stamp[0] is found and _stamp[1] == minute:
            return _stamp[2]
    # Each closure's id, end and line: an area that grows keeps its id (review of #1175).
    rows = sorted(
        json.dumps([z.zone_id, z.end.isoformat() if z.end else None, z.line, z.daily])
        for z in found.zones
        if z.kind in (rules.CLOSED, rules.UNKNOWN)
        and not rules.possible(z)
        and rules.active(z, moment)
    )
    stamp = hashlib.sha256("\n".join(rows).encode()).hexdigest()[:16]
    with _lock:
        _stamp = (found, minute, stamp)
    return stamp


def forget() -> None:
    global _cached
    with _lock:
        _cached = None


def _load(now: datetime) -> Snapshot:
    from routemaker import (
        ddot_advisories,
        deer_closures,
        fcpa,
        park_alerts,
        purple_line,
        trail_hours,
    )

    from . import closure_sources, reviewed_closures
    from .models import BikeshareFeedCache

    rows = {r.key: r for r in BikeshareFeedCache.objects.filter(key__in=[KEY, closure_sources.KEY])}
    zones: list[rules.Zone] = []
    notices: list = []
    status: dict[str, str] = {}
    read_at: dict[str, str | None] = {}
    # A row the worker has never written is a source not running here at all (a
    # checkout, or a deployment before its first refresh). Nothing is said of it.
    row = rows.get(KEY)
    if row is not None:
        payload = row.payload if isinstance(row.payload, dict) else {}
        feeds = payload.get("feeds") or {}
        # The feeds the worker reads: Maryland always, Virginia where the worker has the
        # key (the API does not hold it, so it goes by what the worker stored).
        for source in sorted(set(feeds) | public()):
            feed = feeds.get(source) or {}
            when = rules._when(feed.get("read_at"))
            read_at[source] = feed.get("read_at")
            age = None if when is None else (now - when).total_seconds()
            if age is None or age > DROP_AFTER_S:
                status[source] = UNAVAILABLE
                continue
            status[source] = CURRENT if age <= STALE_AFTER_S else STALE
            for row_zone in feed.get("zones") or []:
                try:
                    zones.append(rules.Zone.from_json(row_zone))
                except (KeyError, TypeError, ValueError):
                    continue
    row = rows.get(closure_sources.KEY)
    if row is not None:
        payload = row.payload if isinstance(row.payload, dict) else {}
        more, notices, more_status, more_read = closure_sources.load(payload, now)
        zones.extend(more)
        status.update(more_status)
        read_at.update(more_read)
    # The closures a reviewer entered or confirmed (v0.7.0; core.reviewed_closures): read from
    # their own table, so always current; named only while there are some. A failure to read
    # them leaves the feeds' zones in use.
    # Their "read at" is when they last changed, so the snapshot (and the route cache's key
    # made from it) stays the same while they do.
    try:
        reviewed = reviewed_closures.zones(now)
        changed = reviewed_closures.changed_at() if reviewed else None
    except Exception:  # noqa: BLE001 - the feeds' zones still stand
        logger.warning("reviewed closures could not be read", exc_info=True)
        reviewed, changed = [], None
    if reviewed:
        zones.extend(reviewed)
        status[reviewed_closures.SOURCE] = CURRENT
        read_at[reviewed_closures.SOURCE] = (changed or now).isoformat()
    # DDOT's project traffic advisories (v0.12.4; routemaker.ddot_advisories): read by hand
    # into a file; "read at" is the day the file last changed, and the file is stale once that
    # is more than `STALE_DAYS` ago (audit 2026-10-29), its closures still used.
    today = now.date()
    advised = ddot_advisories.zones(now)
    if advised:
        zones.extend(advised)
        read = ddot_advisories.updated()
        status[ddot_advisories.SOURCE] = STALE if ddot_advisories.stale(read, today) else CURRENT
        read_at[ddot_advisories.SOURCE] = read
    # The Purple Line's construction updates (v0.13.0; routemaker.purple_line), read the same way.
    building = purple_line.zones(now)
    if building:
        zones.extend(building)
        read = purple_line.updated()
        status[purple_line.SOURCE] = STALE if ddot_advisories.stale(read, today) else CURRENT
        read_at[purple_line.SOURCE] = read
    # The Fairfax County Park Authority's Park Alerts (v0.22.0; routemaker.fcpa), the same way.
    parks = fcpa.zones(now)
    if parks:
        zones.extend(parks)
        read = fcpa.updated()
        status[fcpa.SOURCE] = STALE if ddot_advisories.stale(read, today) else CURRENT
        read_at[fcpa.SOURCE] = read
    # The park agencies' trail alerts (v0.26.0; routemaker.park_alerts), the same way.
    trails = park_alerts.zones(now)
    if trails:
        zones.extend(trails)
        read = park_alerts.updated()
        status[park_alerts.SOURCE] = STALE if ddot_advisories.stale(read, today) else CURRENT
        read_at[park_alerts.SOURCE] = read
    # The trails shut at set hours every day (v0.57.0; routemaker.trail_hours), made from the clock.
    shut = trail_hours.zones(now)
    if shut:
        zones.extend(shut)
        status[trail_hours.SOURCE] = STALE if trail_hours.stale(today) else CURRENT
        read_at[trail_hours.SOURCE] = trail_hours.updated()
    # The parks' deer-management closures (v0.12.3; routemaker.deer_closures): published
    # schedules, so notices made from the clock, with no feed to read.
    notices = [*notices, *deer_closures.notices(now)]
    return Snapshot(tuple(zones), status, read_at, tuple(notices))


def snapshot(now: datetime | None = None) -> Snapshot:
    """The zones the planner may use, and each feed's status. Never raises: a database
    error is a snapshot with every feed unavailable."""
    global _cached
    clock = time.monotonic()
    with _lock:
        if _cached is not None and clock - _cached[0] < READ_TTL_S:
            return _cached[1]
    try:
        found = _load(now or _now())
    except Exception:  # noqa: BLE001 - a plan is answered without work zones
        logger.warning("work zones could not be read", exc_info=True)
        # Every feed served here, one that needs a key too: a ride hears only of its own states'.
        found = Snapshot(status={s: UNAVAILABLE for s in FEEDS if wanted_here(s)})
    with _lock:
        _cached = (clock, found)
    return found


# --- The planner's side ----------------------------------------------------------

# Seconds of the plan's budget a re-route round penalty zones needs, at least.
REROUTE_MIN_S = 4.0


def ride_moment(when: str, now: datetime | None = None) -> datetime:
    """The moment the plan's ride is taken to start, for the zones' windows: now, where
    the ride-time dial is on the setting of the moment (a ride planned to go now);
    otherwise the start of the dial's next window (`routemaker.ridetime.soonest_start`):
    on a Monday afternoon, today's 16:00 rush and tonight's 21:00, not next Tuesday's
    (routing hunt 4, C4-2). Weekend keeps the soonest of its instants
    (`routemaker.ridetime.soonest_instant`): tomorrow's Sunday 11:00 on a Saturday night, not
    next Saturday 09:00, which the router is still asked (hunt 3, T3-7)."""
    from routemaker import ridetime

    now = now or _now()
    if ridetime.when_at(now) == when:
        return now
    if when == ridetime.WEEKEND:
        return ridetime.soonest_instant(when, now).astimezone(UTC)
    return ridetime.soonest_start(when, now).astimezone(UTC)


# The map area each closure source covers (`routemaker.coverage`, by name); a source not named
# covers the home area, DC to Baltimore, where every source read today is (the Maryland and
# Virginia feeds, the District's and Montgomery County's, the NPS alerts, the reviewers'). A plan
# says only what its own area's sources say, and where its area has none, that closures are not
# checked there (review 2026-12-02, R5: a Southwest Florida ride said "Maryland's feed not
# available" when that feed was down, and nothing of Florida having no source). A source for a
# new area is named here with it.
# The closures RouteMaker's reviewers confirmed may be anywhere on the map (`EVERY_AREA`), but
# are not a source of an area's closures: an area with only them has none. An area the closure
# agent reads pages for (Southwest Florida: FDOT District One's RoadWatch and local pages) has
# those and no feed, and a route there says so (`pages_only`).
EVERY_AREA = "*"
SOURCE_AREAS: dict[str, str] = {"reviewer": EVERY_AREA}  # `reviewed_closures.SOURCE`


# The home area's map runs over several states, so there a source is told of only on a ride that
# enters a state it covers: with Maryland's feed down, that is nothing to a ride in Richmond.
# `REST` is the home area outside the outlines below, Maryland and the District: what a source not
# named here covers. A state the map grows into needs its outline, or it counts as `REST`.
REST = "MD, DC"
SOURCE_STATES: dict[str, frozenset[str]] = {
    "md": frozenset({REST}),
    "va": frozenset({"VA"}),
    "fcpa": frozenset({"VA"}),
    "de": frozenset({"DE"}),
    "nps": frozenset({REST, "VA", "DE"}),
    "park_alert": frozenset({REST, "VA"}),
}
STATE_OUTLINES = Path(__file__).resolve().parent / "geodata" / "state-outlines.geojson"
_outlines_lock = threading.Lock()  # a prepared shape is not safe to share between threads


@lru_cache(maxsize=1)
def _outlines() -> tuple[dict, object]:
    """Each outlined state's shape, and all of them as one, prepared for quick tests."""
    from django.contrib.gis.geos import GEOSGeometry

    shapes = {
        f["properties"]["state"]: GEOSGeometry(json.dumps(f["geometry"]))
        for f in json.loads(STATE_OUTLINES.read_text())["features"]
    }
    whole = reduce(lambda a, b: a.union(b), shapes.values())
    return {state: shape.prepared for state, shape in shapes.items()}, whole.prepared


def _states(points) -> set[str]:
    """The states the line through `points` enters, `REST` for any of it outside the outlines."""
    return _states_on(tuple((float(p[0]), float(p[1])) for p in points))


@lru_cache(maxsize=4)  # one plan asks several times of its one line
def _states_on(points: tuple[tuple[float, float], ...]) -> set[str]:
    from django.contrib.gis.geos import LineString, Point

    line = LineString(points, srid=4326) if len(points) > 1 else Point(points[0], srid=4326)
    with _outlines_lock:
        shapes, whole = _outlines()
        found = {state for state, shape in shapes.items() if shape.intersects(line)}
        return found if whole.covers(line) else found | {REST}


def _covers(source: str, states: set[str]) -> bool:
    return bool(SOURCE_STATES.get(source, {REST}) & states)


def source_area(source: str) -> str:
    """The map area `source` covers (`SOURCE_AREAS`)."""
    return SOURCE_AREAS.get(source, coverage.HOME)


def _area_of(points) -> str | None:
    """The one map area `points` are in, or None (outside the map, or across two)."""
    return coverage.one_area(points) if points else None


def status_for(status: dict[str, str], points) -> dict[str, str]:
    """`status` with only the sources that cover the area `points` are in and, in the home
    area, a state the line through them enters; all of it where they are in no one area."""
    area = _area_of(points)
    if area is None:
        return dict(status)
    states = _states(points) if area == coverage.HOME else None
    return {
        s: v
        for s, v in status.items()
        if source_area(s) == EVERY_AREA
        or (source_area(s) == area and (states is None or _covers(s, states)))
    }


def agent_reads(area: str) -> bool:
    """Whether the closure agent reads pages for the map area `area` (`core.closure_agent.SOURCES`,
    those the map serves), such as FDOT District One's RoadWatch in Southwest Florida."""
    from . import closure_agent  # imported when asked: it is a heavier module than this one

    return any(
        (s.map_area or coverage.HOME) == area and closure_agent.served(s)
        for s in closure_agent.SOURCES
    )


def _agent_covers(area: str, points) -> bool:
    """`agent_reads` for the ride: in the home area, whose joined areas have pages of their own,
    for a part of it `points` are in. A new one has none until level 4 (docs/OPERATIONS.md)."""
    if area != coverage.HOME:
        return agent_reads(area)
    parts = {coverage.joined_area_of(p[0], p[1]) or coverage.HOME for p in points}
    return any(agent_reads(part) for part in parts)


def _own_feed(area: str, points) -> bool:
    if area != coverage.HOME:
        return area in SOURCE_AREAS.values()
    states = _states(points)
    return any(_covers(feed, states) for feed in FEEDS)


def unsourced(points) -> bool:
    """Whether the map area `points` are in has no closure source of its own, not even the
    closure agent's pages (`_agent_covers`)."""
    area = _area_of(points)
    return area is not None and not _own_feed(area, points) and not _agent_covers(area, points)


def pages_only(points) -> bool:
    """Whether the map area `points` are in has its closures from the closure agent's pages
    alone (`_agent_covers`), with no work-zone feed of its own."""
    area = _area_of(points)
    return area is not None and not _own_feed(area, points) and _agent_covers(area, points)


def plan_zones(
    points,
    when: str,
    now: datetime | None = None,
    bypass=(),
    reserve=(0.0, 0),
    now_only: bool = False,
    at: datetime | None = None,
    on_foot: bool = False,
    reach_m: float = 0.0,
) -> rules.PlanZones | None:
    """The zones in force for a plan through `points` with the ride-time dial at `when`;
    None where work zones are not running (no refresh has ever been stored).

    Closures follow the ride, not today (v0.7.0): they are matched against the dial's
    moment, and one with no end given "may still apply" on a later ride and is not
    routed round. `bypass` names the closures the rider chose to route through. DDOT's
    permits (`rules.possible`) are never routed round, only flagged on the plan's map;
    `now_only` (Go and a ride, v0.9.1) leaves them out altogether. `at` is the ride's own
    moment where the plan has one (a run's or a trip's departure), instead of the dial's.
    `on_foot` (Run, Walk, Walk + transit) routes round only the closures whose source says
    they close the way on foot too (`rules.for_plan`). `reach_m`: how far from `points` the
    plan can go, where that is past `rules.BOX_MARGIN_M` (`rules.for_plan`)."""
    found = snapshot()
    if not found.status:
        return None
    now = now or _now()
    plan = rules.for_plan(
        found.zones,
        at or ride_moment(when, now),
        points,
        found.status,  # `with_work_zones` tells the ride's own part of it, by its line
        now=now,
        bypass=bypass,
        reserve=reserve,
        now_only=now_only,
        on_foot=on_foot,
        reach_m=reach_m,
        crossings=zone_crossings,
    )
    plan.notices = list(found.notices)
    return plan


# --- Where the map's ways cross a closure (hunt K4/Q2, 2026-11-08) ---------------------------
#
# The router leaves out every edge that meets a closure's strip, whole and both ways, with no
# test of bridge, tunnel or layer: a cross street met mid-closure lost its whole block, and a
# trail passing under a closed road (or a road over a closed trail) lost its whole edge. Each
# closure's line is checked against the map's ways (the live segment table) clipped to its
# strip, and the strip is cut where one crosses it (`rules.crossing_cuts`, `rules.line_rings`).
# Lines change seldom, so each line's cuts are kept for `CROSSINGS_TTL_S` (by the table they
# came from), at most `CROSSINGS_MOST` of them. A table that cannot be read cuts nothing.

CROSSINGS_TTL_S = 60 * 60.0
CROSSINGS_MOST = 5_000
# The map's classes a cut is made for: the ways a bicycle may ride (not a sidewalk, a hallway or
# a motorway).
CROSSING_CLASSES = ("road", "alley")
_crossings_lock = threading.Lock()
_crossings: dict[tuple, tuple[float, tuple[float, ...]]] = {}


def crossings(lines, schema: str | None = None) -> list[tuple[float, ...]]:
    """For each line of [lon, lat] pairs, the metres along it where a way of the map crosses
    it (`rules.crossing_cuts`), in order; () for each where the table cannot be read."""
    from django.conf import settings
    from django.db import connection, transaction

    from pipeline.schema import validate_schema_name

    lines = [tuple((float(p[0]), float(p[1])) for p in line) for line in lines]
    try:
        schema = validate_schema_name(schema or settings.SEGMENT_SCHEMA_LIVE)
    except (ValueError, AttributeError):
        return [() for _ in lines]
    clock = time.monotonic()
    out: list[tuple[float, ...] | None] = []
    wanted: list[int] = []
    with _crossings_lock:
        for index, line in enumerate(lines):
            kept = _crossings.get((schema, line))
            if kept is not None and clock - kept[0] < CROSSINGS_TTL_S:
                out.append(kept[1])
            else:
                out.append(None)
                if len(line) >= 2:
                    wanted.append(index)
    if wanted:
        parts: dict[int, list] = {i: [] for i in wanted}
        try:
            with transaction.atomic(), connection.cursor() as cursor:
                cursor.execute(
                    f"""
                    WITH z AS (
                        SELECT i, ST_SetSRID(ST_GeomFromGeoJSON(g), 4326) AS line
                        FROM unnest(%s::int[], %s::text[]) AS t(i, g)
                    ), b AS (
                        SELECT i, ST_Buffer(line::geography, %s)::geometry AS strip FROM z
                    )
                    SELECT b.i, ST_AsGeoJSON(ST_Intersection(s.geometry, b.strip), 7)
                    FROM b JOIN {schema}.segment AS s
                      ON s.geometry && b.strip AND ST_Intersects(s.geometry, b.strip)
                    WHERE s.map_class = ANY(%s)
                    """,
                    [
                        wanted,
                        [
                            json.dumps({"type": "LineString", "coordinates": lines[i]})
                            for i in wanted
                        ],
                        rules.HALF_WIDTH_M,
                        list(CROSSING_CLASSES),
                    ],
                )
                rows = cursor.fetchall()
        except Exception as error:  # noqa: BLE001 - a strip uncut is as it was before
            logger.info(
                "closures: the map's crossings could not be read (%s)", type(error).__name__
            )
            return [() if found is None else found for found in out]
        for index, clipped in rows:
            parts[index].extend(_line_parts(clipped))
        with _crossings_lock:
            if len(_crossings) + len(wanted) > CROSSINGS_MOST:
                _crossings.clear()
            for index in wanted:
                cuts = rules.crossing_cuts(lines[index], parts[index])
                _crossings[(schema, lines[index])] = (clock, cuts)
                out[index] = cuts
    return [() if found is None else found for found in out]


def _line_parts(text) -> list[list]:
    """The lines of a GeoJSON geometry (a LineString, a MultiLineString, or a collection of
    them); none for a point."""
    try:
        geometry = json.loads(text) if isinstance(text, str) else text
    except (TypeError, ValueError):
        return []
    if not isinstance(geometry, dict):
        return []
    kind = geometry.get("type")
    if kind == "LineString":
        return [geometry.get("coordinates") or []]
    if kind == "MultiLineString":
        return list(geometry.get("coordinates") or [])
    if kind == "GeometryCollection":
        return [part for g in geometry.get("geometries") or [] for part in _line_parts(g)]
    return []


def zone_crossings(zones) -> dict[str, tuple[float, ...]]:
    """`crossings` of each zone's line, by its id (`rules.for_plan`'s `crossings`)."""
    zones = list(zones)
    return {
        zone.zone_id: cuts
        for zone, cuts in zip(zones, crossings([z.line for z in zones]), strict=True)
        if cuts
    }


def blocked_rings(lines) -> list[list[list[float]]]:
    """The rings of the roads the rider marked closed (`blocked_lines`), as many of the
    latest as fit the router's polygon limits, in the order given. Each is trimmed
    `rules.TRIM_M` at its ends and cut where a way crosses it, as a closure is (hunt K4/Q2,
    2026-11-08: left out whole and untrimmed, a marked road took the cross streets at both
    ends with it); a line's rings fit together or not at all."""
    rings: list[list[list[float]]] = []
    used_m, used_vertices = 0.0, 0
    lines = list(lines)
    cuts = crossings(lines) if lines else []
    for line, cut in zip(reversed(lines), reversed(cuts), strict=True):
        own = rules.line_rings(line, rules.TRIM_M, crossings=cut)
        if not own:
            continue
        perimeter, vertices = rules.budget_used(own)
        if (
            used_m + perimeter > rules.PERIMETER_BUDGET_M
            or used_vertices + vertices > rules.MAX_VERTICES
        ):
            break
        used_m += perimeter
        used_vertices += vertices
        rings.extend(own[::-1])
    return rings[::-1]


def left_rings(line, near=()) -> list[list[list[float]]]:
    """The strips of the stretch of the planned line a rider just left on a re-route
    (`routing.Dials.left`): trimmed `rules.TRIM_M` at its ends and cut where a way crosses it, as
    a marked road is (`blocked_rings`), and never within `rules.NEAR_POINT_M` of `near` (the
    rider), so the street they turned onto, and its corner, stay open."""
    if len(line) < 2:
        return []
    cut = crossings([line])[0]
    return rules.line_rings(line, rules.TRIM_M, near, crossings=cut)


# A route rides back along the stretch the rider left (`rides_left`) where this much of it, past
# the rider's corner (`rules.NEAR_POINT_M`) and its trimmed ends, lies within `LEFT_NEAR_M` of the
# route's line: more than a cross street takes crossing it. Our default, unmeasured.
LEFT_RIDDEN_M = 40.0
LEFT_NEAR_M = rules.HALF_WIDTH_M
LEFT_STEP_M = 5.0


def rides_left(coordinates, line, near=()) -> bool:
    """Whether the route's line (lon, lat pairs) runs along the stretch the rider left
    (`left_rings`' `line`) for `LEFT_RIDDEN_M` or more, outside what `left_rings` keeps open."""
    if len(coordinates) < 2 or len(line) < 2:
        return False
    lat0 = line[0][1]
    stretch = [rules._xy(p[0], p[1], lat0) for p in line]
    if rules._length(stretch) <= 2 * rules.TRIM_M:
        return False
    rider = [rules._xy(p[0], p[1], lat0) for p in near]
    samples = [
        s
        for s in rules._samples(rules._trim(stretch, rules.TRIM_M), LEFT_STEP_M)
        if all(math.dist(s, r) > rules.NEAR_POINT_M for r in rider)
    ]
    if not samples:
        return False
    xs = [x for x, _ in samples]
    ys = [y for _, y in samples]
    pad = LEFT_NEAR_M
    route = [rules._xy(c[0], c[1], lat0) for c in coordinates]
    segments = [
        (a, b)
        for a, b in zip(route, route[1:], strict=False)
        if max(a[0], b[0]) >= min(xs) - pad
        and min(a[0], b[0]) <= max(xs) + pad
        and max(a[1], b[1]) >= min(ys) - pad
        and min(a[1], b[1]) <= max(ys) + pad
    ]
    ridden = sum(
        1 for s in samples if any(rules._to_segment(s, a, b) <= LEFT_NEAR_M for a, b in segments)
    )
    return ridden * LEFT_STEP_M >= LEFT_RIDDEN_M


def foot_zones(
    points,
    when: str,
    at: datetime | None = None,
    blocked_lines=(),
    bypass=(),
    now_only=False,
    reach_m: float = 0.0,
    on_foot: bool = True,
) -> tuple[rules.PlanZones | None, list[list[list[float]]]]:
    """The closures a plan on foot (Run, Walk, Walk + transit) leaves out, as a ride's are
    (`routing.plan`): the roads the rider marked closed on this outing (`blocked_lines`) take
    the router's polygon budget first, and the closures that close the way on foot
    (`rules.for_plan`, `on_foot`) fit the rest; the others are warned of on the route. DDOT's
    permits are never routed round. (The zones, None where work zones are not running; the
    rings for the router's `exclude_polygons`.) With `on_foot` False, the closures to bicycles
    instead: a transit trip's candidate rides (`transit.RoutingServices`, hunt 2 C3)."""
    blocked = blocked_rings(blocked_lines)
    plan = plan_zones(
        points,
        when,
        bypass=bypass,
        reserve=rules.budget_used(blocked),
        now_only=now_only,
        at=at,
        on_foot=on_foot,
        reach_m=reach_m,
    )
    if plan is None:
        return None, blocked
    plan.blocked = blocked
    plan.exclude = list(plan.exclude) + blocked
    return plan, list(plan.exclude)


def _trip_line(trip: dict) -> list[tuple[float, float]]:
    from routemaker import trace_junctions

    line: list[tuple[float, float]] = []
    for leg in trip.get("legs") or []:
        shape = trace_junctions.decode_polyline6(leg.get("shape", ""))
        line.extend(shape[1:] if line else shape)
    return line


def _trip_time(trip: dict) -> float:
    return float((trip.get("summary") or {}).get("time") or 0.0)


def drop_exclusions(request: dict, plan: rules.PlanZones) -> None:
    """Take the closures out of the request, where the router found no route round them:
    they are then warned of on the route as closures that could not be left out."""
    request.pop("exclude_polygons", None)
    plan.unexcluded.extend(plan.excluded)
    plan.excluded = []
    plan.exclude = []
    plan.rings = {}
    # The roads the rider marked closed on this ride stay out (v0.8.2, `blocked_lines`).
    if plan.blocked:
        request["exclude_polygons"] = list(plan.blocked)
        plan.exclude = list(plan.blocked)


def drop_closures(request: dict, plan: rules.PlanZones, zone_ids) -> list[rules.Zone]:
    """Take only the closures named by `zone_ids` out of the request (and the plan's
    `exclude`), warned of on the route as `drop_exclusions` warns of them all; the other
    closures, and the roads the rider marked closed, stay out. The closures taken out."""
    ids = set(zone_ids)
    dropped = [z for z in plan.excluded if z.zone_id in ids]
    if not dropped:
        return []
    rest = plan.exclude[plan.closure_ring_count() :]
    kept = [z for z in plan.excluded if z.zone_id not in ids]
    exclude = [ring for zone in kept for ring in plan.rings_of(zone)]
    plan.rings = {z.zone_id: plan.rings_of(z) for z in kept}
    plan.excluded = kept
    plan.unexcluded.extend(dropped)
    plan.exclude = exclude + list(rest)
    if plan.exclude:
        request["exclude_polygons"] = list(plan.exclude)
    else:
        request.pop("exclude_polygons", None)
    return dropped


def drop_farthest(request: dict, plan: rules.PlanZones, points) -> list[rules.Zone]:
    """Where the router refused the closures' polygons as past its limits (Valhalla's 167
    and 176): the half of the excluded closures farthest from the rider's `points` taken out
    (`drop_closures`), at least one. The closures taken out."""
    if not plan.excluded:
        return []
    stops = [list(p) for p in points]
    order = sorted(plan.excluded, key=lambda z: rules._stops_distance(z, stops))
    count = max(1, len(order) // 2)
    return drop_closures(request, plan, [z.zone_id for z in order[-count:]])


def drop_rings(request: dict, plan: rules.PlanZones | None, rings) -> int:
    """Take the given rings of the roads the rider marked closed (or the dirt-trail strips
    beside them, `plan.blocked`) out of the request and the plan. How many were."""
    gone = [list(map(list, ring)) for ring in rings]
    if not gone:
        return 0

    def keep(ring) -> bool:
        return [list(p) for p in ring] not in gone

    before = list(request.get("exclude_polygons") or [])
    after = [ring for ring in before if keep(ring)]
    if plan is not None:
        plan.blocked = [ring for ring in plan.blocked if keep(ring)]
        plan.exclude = [ring for ring in plan.exclude if keep(ring)]
    if after:
        request["exclude_polygons"] = after
    else:
        request.pop("exclude_polygons", None)
    return len(before) - len(after)


def at_stops(edges, plan: rules.PlanZones | None, request: dict) -> tuple[list[str], list]:
    """The closures, and the other rings of the request (the roads the rider marked closed,
    the dirt-trail strips), that meet one of `edges`: the router's candidate edges at the
    destination and each via ([lon, lat] shapes), which the router can never arrive on while
    a ring meets them (Valhalla 3.9.1 marks a polygon-excluded edge `percent_along` 0, so
    `AvoidAsDestinationEdge` always holds; hunt K2/Q3). (closure ids, rings)."""
    edges = [e for e in edges if len(e) >= 2]
    if not edges:
        return [], []
    ids = []
    if plan is not None:
        for zone in plan.excluded:
            if any(rules.line_meets_ring(e, r) for r in plan.rings_of(zone) for e in edges):
                ids.append(zone.zone_id)
    # The closures' own rings come first in the request (`rules.PlanZones.exclude`).
    skip = plan.closure_ring_count() if plan is not None else 0
    others = [
        ring
        for ring in (request.get("exclude_polygons") or [])[skip:]
        if any(rules.line_meets_ring(e, ring) for e in edges)
    ]
    return ids, others


def settle_penalties(answer: dict, request: dict, plan: rules.PlanZones, reroute, time_left_s):
    """Where the router's route runs along zones with a penalty, ask once for the route
    with them left out as well, and keep it where its time is no more than the first
    route's time plus their penalties (342(4): a penalty, not an exclusion). Returns the
    answer to use; the request then carries the zones left out, so every later search
    leaves them out too, and `plan.avoided` names them.

    `reroute(request) -> answer` asks the router; `time_left_s()` is the budget left.
    A refusal or a missed budget keeps the first route."""
    if not plan.passable:
        return answer
    trip = answer.get("trip") or {}
    line = _trip_line(trip)
    passages = rules.along(line, plan.passable)
    if not passages or time_left_s() < REROUTE_MIN_S:
        return answer
    used_m, used_vertices = rules.budget_used(plan.exclude)
    zones = list({p.zone.zone_id: p.zone for p in passages}.values())
    centre = line[len(line) // 2]
    rings, fitted, _left = rules.fit_polygons(zones, centre, used_m, used_vertices)
    if not rings:
        return answer
    trial = {**request, "exclude_polygons": list(plan.exclude) + rings}
    try:
        other = reroute(trial)
    except Exception as error:  # noqa: BLE001 - the first route stands
        logger.info("work zones: no route round the penalty zones (%s)", type(error).__name__)
        return answer
    penalty = sum(zone.penalty_s for zone in fitted)
    if not (other.get("trip") or {}).get("legs"):
        return answer
    if _trip_time(other["trip"]) > _trip_time(trip) + penalty:
        return answer
    request["exclude_polygons"] = trial["exclude_polygons"]
    plan.exclude = trial["exclude_polygons"]
    plan.avoided = fitted
    return other


# --- The delay each closure makes (v0.7.0, "Closures on the map") ----------------------

# At most this many extra routes a plan asks to work out the closures' delays.
MAX_DELAY_ROUTES = 4


def _legs(answer) -> bool:
    return bool(((answer or {}).get("trip") or {}).get("legs"))


def measure_delays(
    answer: dict, request: dict, plan: rules.PlanZones | None, reroute, time_left_s
) -> None:
    """What each closure does to this route, and the time its detour adds.

    The closures the plan left out are asked again without them, once: those the route
    would then take are the ones that changed it (`plan.affecting`), and the time the
    way round adds is the difference. Where several did, each is asked alone. A closure
    the rider chose to route through is asked the other way: the time going round it
    would add. Each extra route needs `REROUTE_MIN_S` of the budget left, and at most
    `MAX_DELAY_ROUTES` are asked; a delay not worked out is None ("Your route goes round
    it"). `reroute(request) -> answer`; nothing here changes the route."""
    if plan is None or not _legs(answer):
        return
    base = _trip_time(answer["trip"])
    rings = list(request.get("exclude_polygons") or [])
    asked = 0

    def ask(polygons) -> dict | None:
        nonlocal asked
        if asked >= MAX_DELAY_ROUTES or time_left_s() < REROUTE_MIN_S:
            return None
        asked += 1
        trial = {k: v for k, v in request.items() if k not in ("exclude_polygons", "alternates")}
        if polygons:
            trial["exclude_polygons"] = polygons
        try:
            other = reroute(trial)
        except Exception as error:  # noqa: BLE001 - the delay is then not known
            logger.info("closures: a delay could not be worked out (%s)", type(error).__name__)
            return None
        return other if _legs(other) else None

    count = len(plan.excluded)
    # Each closure's rings, in `excluded`'s order at the start of `exclude` (one or more each:
    # `rules.zone_rings`), and where each closure's own start.
    offsets, owned = [], 0
    for zone in plan.excluded:
        offsets.append(owned)
        owned += len(plan.rings.get(zone.zone_id, [None]))
    if count and len(rings) >= owned:
        free = ask(rings[owned:])
        if free is not None:
            passing = rules.along(_trip_line(free["trip"]), plan.excluded)
            ids = list(dict.fromkeys(p.zone.zone_id for p in passing))
            plan.affecting = set(ids)
            # The standard way, through the closures that changed the route (v0.8.2): shown
            # beside the detour, since a closure marked may not really be closed.
            if ids:
                plan.through = free["trip"]
            if len(ids) == 1:
                plan.delays[ids[0]] = max(0.0, base - _trip_time(free["trip"]))
            else:
                for zone_id in ids:
                    index = next(i for i, z in enumerate(plan.excluded) if z.zone_id == zone_id)
                    first = offsets[index]
                    last = first + len(plan.rings.get(zone_id, [None]))
                    other = ask(rings[:first] + rings[last:])
                    plan.delays[zone_id] = (
                        None if other is None else max(0.0, base - _trip_time(other["trip"]))
                    )
    if plan.bypassed:
        line = _trip_line(answer["trip"])
        passing = rules.along(line, plan.bypassed)
        for zone in {p.zone.zone_id: p.zone for p in passing}.values():
            ring = rules.polygon(zone)
            if ring is None:
                continue
            other = ask(rings + [ring])
            plan.delays[zone.zone_id] = (
                None if other is None else max(0.0, _trip_time(other["trip"]) - base)
            )


# --- Where the detour leaves the standard way (v0.8.2) ---------------------------------

# A route vertex this far from the standard way is off it; a stretch off it shorter than
# PARTED_MIN_M is the same road drawn two ways, not a detour.
PARTED_M = 25.0
PARTED_MIN_M = 60.0
# The standard way's line is cut into points this far apart, in cells this wide.
_STEP_M = 10.0
_CELL_M = 30.0


def _walk(line, lat0: float) -> list[tuple[float, tuple[float, float]]]:
    """The line in steps of at most `_STEP_M`: (metres along, (x, y)) each."""
    points = [rules._xy(lon, lat, lat0) for lon, lat in line]
    out = [(0.0, points[0])]
    walked = 0.0
    for a, p in zip(points, points[1:], strict=False):
        gap = math.dist(a, p)
        steps = max(1, math.ceil(gap / _STEP_M))
        for k in range(1, steps + 1):
            t = k / steps
            out.append((walked + gap * t, (a[0] + (p[0] - a[0]) * t, a[1] + (p[1] - a[1]) * t)))
        walked += gap
    return out


def _cells(walk) -> dict[tuple[int, int], list[tuple[float, tuple[float, float]]]]:
    grid: dict[tuple[int, int], list] = {}
    for metres, p in walk:
        grid.setdefault((int(p[0] // _CELL_M), int(p[1] // _CELL_M)), []).append((metres, p))
    return grid


def _nearest(grid, p, reach: float) -> tuple[float, float] | None:
    """(distance, metres along) of the grid's nearest step to `p` within `reach`, or None."""
    cx, cy = int(p[0] // _CELL_M), int(p[1] // _CELL_M)
    cells = math.ceil(reach / _CELL_M)
    best = None
    for dx in range(-cells, cells + 1):
        for dy in range(-cells, cells + 1):
            for metres, q in grid.get((cx + dx, cy + dy), ()):
                d = math.dist(p, q)
                if d <= reach and (best is None or d < best[0]):
                    best = (d, metres)
    return best


def parting_spans(line, other, lat0: float | None = None) -> list[tuple[float, float, tuple]]:
    """The stretches of `line` (lon, lat pairs) off `other` for at least `PARTED_MIN_M`:
    (metres along where it was last on it, metres where it is back on it or ends, that
    last point on it as (x, y)). Empty where either has under two points."""
    if len(line) < 2 or len(other) < 2:
        return []
    lat0 = line[0][1] if lat0 is None else lat0
    grid = _cells(_walk(other, lat0))
    reach = PARTED_M + _STEP_M / 2
    out = []
    walk = _walk(line, lat0)
    on: tuple[float, tuple] | None = walk[0] if _nearest(grid, walk[0][1], reach) else None
    off_from: float | None = None
    for metres, p in walk:
        if _nearest(grid, p, reach):
            if off_from is not None and on is not None and metres - off_from >= PARTED_MIN_M:
                out.append((on[0], metres, on[1]))
            off_from = None
            on = (metres, p)
        elif off_from is None:
            off_from = metres
    # Off it to the end (the detour reaches the end another way).
    end = walk[-1][0]
    if off_from is not None and on is not None and end - off_from >= PARTED_MIN_M:
        out.append((on[0], end, on[1]))
    return out


def parting_points(line, standard) -> list[float]:
    """Metres along `line` where it leaves `standard` for at least `PARTED_MIN_M`."""
    return [start for start, _end, _p in parting_spans(line, standard)]


# How far on along the standard way a closure may begin and still be said where the route
# parts from it. Further, the rider sees no closure there and the words only puzzle: a route
# that left the standard way 4 km short of one said so at a corner with nothing closed. The
# plan's list of closures has it either way. Our default, unmeasured.
PARTING_NEAR_M = 500.0


def closure_partings(line, standard, passages) -> list[tuple[float, rules.Zone]]:
    """Where `line` (the detour) leaves `standard` for a closure it goes round, and that
    closure: each stretch of the standard way off the detour that runs along one of
    `passages` (the closures on the standard way), placed on the detour where the two
    part. A stretch with no closure on it (a route that differs for another reason) has
    none, nor one whose closure begins more than PARTING_NEAR_M on."""
    if len(line) < 2 or len(standard) < 2:
        return []
    lat0 = line[0][1]
    grid = _cells(_walk(line, lat0))
    out = []
    for start, end, point in parting_spans(standard, line, lat0):
        near = min(end, start + PARTING_NEAR_M)
        zone = next((p.zone for p in passages if p.from_m < near and p.to_m > start), None)
        if zone is None:
            continue
        found = _nearest(grid, point, PARTED_M + _STEP_M)
        if found is not None:
            out.append((found[1], zone))
    return out


# --- The route's words and the map's closures ----------------------------------------


def _entry(
    passage: rules.Passage | None,
    scale: float,
    text: str | None = None,
    stale: bool = False,
    note: str = "",
    at_m: float | None = None,
    zone: rules.Zone | None = None,
    said: str | None = None,
) -> dict:
    """A description entry (`routemaker.describe`'s shape), kind "workzone": a zone on
    the route at its metres scaled to the router's length, or, with no passage, a line
    at the start (the feeds that could not be read, a notice to check), or at `at_m`
    with `text`: where the route leaves the standard way for a closure, `zone` (v0.8.2).
    A zone's sentence is short, as Ride says it; its source and until when are its
    `citation`, shown in small text and never read out (the owner, 2026-10-17). `said` is its
    sentence where it is not `rules.heads_up`'s."""
    at = (at_m or 0.0) if passage is None else passage.from_m * scale
    to = at if passage is None else passage.to_m * scale
    if passage is not None:
        zone = passage.zone
    cited = None
    if zone is not None:
        if passage is not None:
            text = said or rules.heads_up(zone)
        cited = rules.citation(zone) + (t(note) if note else "")
        cited += stale_note(zone.source) if stale else ""
    return {
        "kind": "workzone",
        "from_m": round(at),
        "to_m": round(to),
        "from_mi": round(at / 1609.344, 2),
        "to_mi": round(to / 1609.344, 2),
        "street": None if zone is None else rules.said_road(zone),
        "tier": None,
        "facility": None,
        "turn": None,
        "severity": None if zone is None else rules.severity(zone),
        "via": None,
        "group": None,
        "surface": None,
        "text": text,
        "text_lanes_hidden": None,
        "citation": cited,
    }


STALE_NOTE = " This feed was last read more than 20 minutes ago."
BYPASS_NOTE = " You chose to route through it."
MAY_APPLY_NOTE = " No end time is given, so it may still apply on your ride day."


def stale_note(source: str) -> str:
    """The stale label for a source: the work zones' twenty minutes, a DC source's own, or a
    hand-read file's days (`ddot_advisories.STALE_DAYS`)."""
    from routemaker import ddot_advisories, fcpa, park_alerts, purple_line, trail_hours

    from . import closure_sources

    if source in (ddot_advisories.SOURCE, purple_line.SOURCE, fcpa.SOURCE, park_alerts.SOURCE):
        span = t("{n} days", n=ddot_advisories.STALE_DAYS)
        return t(" This source was last read more than {span} ago.", span=span)
    if source == trail_hours.SOURCE:
        span = t("{n} days", n=trail_hours.STALE_DAYS)
        return t(" This source was last read more than {span} ago.", span=span)
    limit = closure_sources.STALE_AFTER_S.get(source)
    if limit is None:
        return t(STALE_NOTE)
    minutes = round(limit / 60)
    if minutes >= 120:
        span = t("{n} hours", n=minutes // 60)
    else:
        span = t("{n} minutes", n=minutes)
    return t(" This source was last read more than {span} ago.", span=span)


def _merge(description: list[dict] | None, added: list[dict]) -> list[dict] | None:
    """The description with `added` in route order, each before the entry that starts
    where it is; None stays None."""
    if description is None or not added:
        return description
    out: list[dict] = []
    pending = sorted(added, key=lambda e: e["from_m"])
    for entry in description:
        while pending and pending[0]["from_m"] <= entry["from_m"]:
            out.append(pending.pop(0))
        out.append(entry)
    out.extend(pending)
    return out


def unchecked_text(status: dict[str, str]) -> str | None:
    """'Work zones could not be checked ...' for the feeds not in use; None where all are.
    `status` is the ride's area's sources (`status_for`); an area with none of its own says
    `no_source_text` instead (`unsourced`).

    A permits source (`rules.POSSIBLE_SOURCES`, DDOT's TOPS) is never named: permits are
    never routed round and give no warning or cue (owner), so their feed being down
    changes nothing on the route."""
    names = [
        lang.es(NAMES.get(s, s))
        for s, v in sorted(status.items())
        if v == UNAVAILABLE and s not in rules.POSSIBLE_SOURCES
    ]
    if not names:
        return None
    return t(
        "Work zones could not be checked for this route: {names} not available.",
        names=t(" and ").join(names),
    )


def no_source_text() -> str:
    """What a route says where its map area has no closure source of its own (`unsourced`)."""
    return t("Road closures are not checked in this area: RouteMaker has no closure source here.")


def pages_only_text() -> str:
    """What a route says where its map area's closures come only from the closure agent's
    pages (`pages_only`): what is read there, and that no work-zone feed is."""
    return t("Closures here come only from agency and park websites, checked hourly.")


def area_text(points, status: dict[str, str] | None) -> str | None:
    """What a route through `points` says of its closure sources: none in its area
    (`no_source_text`), its area's pages alone (`pages_only_text`), or its feeds that are
    down (`unchecked_text`)."""
    if unsourced(points):
        return no_source_text()
    if pages_only(points):
        return pages_only_text()
    return unchecked_text(status_for(status, points)) if status else None


NAMES = {
    "md": "Maryland's feed",
    "va": "Virginia's feed",
    "de": "Delaware's feed",
    "dc": "DDOT's permits",
    "protrack": "DDOT's capital projects",
    "dcwater": "DC Water's work zones",
    "wssc": "WSSC Water's construction",
    "sha": "Maryland's Road Closure Reporter",
    "moco": "Montgomery County's road closures",
    "mpd": "MPD's traffic advisories",
    "alertdc": "AlertDC",
    "nps": "the NPS alerts",
    "reviewer": "the closures RouteMaker's reviewers confirmed",
    "ddot_advisory": "DDOT's project advisories",
    "purple_line": "the Purple Line's construction updates",
    "fcpa": "Fairfax County's park alerts",
    "park_alert": "the park agencies' trail alerts",
    "trail_hours": "the posted trail hours",
}

# How near the route a closure in force is drawn on its map, metres (a closure further
# off has no effect worth showing).
MAP_NEAR_M = 400.0
# At most this many closures are drawn for a route, nearest first.
MAP_MOST = 60
# The kinds the map draws: closures in red, blocked bike lanes in amber. A rideable
# work zone with a penalty is a heads-up in the words, not a closure on the map.
MAP_KINDS = (rules.CLOSED, rules.UNKNOWN, rules.LANE)


class _RouteIndex(rules.RouteGrid):
    """The route's segments in a coarse grid of lon/lat cells (`rules.RouteGrid`, which
    `rules.along` uses too), so each zone is measured against the few segments near it, not the
    whole line. A 100 mi loop's box covers most of DC, and measuring every zone's every point
    against every segment of it took the plan past the web server's 60 s (the MCP tester,
    2026-10-19). Built once per route."""

    def __init__(self, coordinates, margin_m: float):
        super().__init__(coordinates)
        self.margin_m = margin_m

    def near(self, zone: rules.Zone) -> float:
        """How near the zone comes to the route's line, metres; inf when no segment of the
        line comes within `margin_m` of the zone's box."""
        lons = [lon for lon, _lat in zone.line]
        lats = [lat for _lon, lat in zone.line]
        # A little over the margin, so a segment just inside it is never missed.
        dlat = self.margin_m * 1.1 / 111_195.0
        dlon = dlat / max(math.cos(math.radians(max(abs(min(lats)), abs(max(lats))))), 0.01)
        found = self.segments(
            min(lons) - dlon, min(lats) - dlat, max(lons) + dlon, max(lats) + dlat
        )
        if not found:
            return math.inf
        lat0 = zone.line[0][1]
        segments = [
            (
                rules._xy(self.coordinates[i][0], self.coordinates[i][1], lat0),
                rules._xy(self.coordinates[i + 1][0], self.coordinates[i + 1][1], lat0),
            )
            for i in found
        ]
        return min(
            rules._distance_to_line(rules._xy(lon, lat, lat0), [a, b])
            for lon, lat in zone.line
            for a, b in segments
        )


def _effect(zone: rules.Zone, plan: rules.PlanZones, on_route: set[str]) -> str:
    zone_id = zone.zone_id
    if any(z.zone_id == zone_id for z in plan.possible):
        return rules.POSSIBLE
    if any(z.zone_id == zone_id for z in plan.bypassed):
        return rules.BYPASSED
    if any(z.zone_id == zone_id for z in plan.uncertain):
        return rules.MAY_APPLY if zone_id in on_route else rules.NO_EFFECT
    if zone_id in on_route:
        return rules.ON_ROUTE
    if zone_id in plan.affecting:
        return rules.ROUTED_ROUND
    return rules.NO_EFFECT


def _with_instead(
    zone: rules.Zone, text: str, effect: str | None = None, on_foot: bool = False
) -> str:
    """A shut trail's effect words, then the other way there is (`trail_hours.instead`)."""
    from routemaker import trail_hours

    if effect not in (None, rules.ON_ROUTE) or on_foot:
        return text  # a route that goes round may be on that other way already
    other = trail_hours.instead(zone)
    return f"{text.rstrip('.')}. {other}" if other else text


def closure_row(
    zone: rules.Zone,
    effect: str,
    delay_s: float | None,
    now: datetime | None,
    future: bool,
    passage: rules.Passage | None = None,
    scale: float = 1.0,
    on_foot: bool = False,
) -> dict:
    """One closure as the map and its card show it (the API's `ClosureOut`). One whose line is
    still a long straight line between the feed's points (`approximate`) is given no line, and
    its marker stands at the first of them, not in the blocks between."""
    a = zone.line[(len(zone.line) - 1) // 2]
    b = zone.line[len(zone.line) // 2]
    middle = zone.line[0] if zone.approximate else ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
    possible = effect == rules.POSSIBLE
    title, title_lang = (_possible_title(zone), None) if possible else _shown_title(zone)
    row = {
        "id": zone.zone_id,
        "source": zone.source,
        "source_name": rules.source_text(zone, now),
        "url": zone.url or rules.SOURCE_LINKS.get(zone.source),
        "kind": zone.kind,
        "severity": "amber" if zone.kind == rules.LANE else "red",
        "winter": zone.winter,
        "title": title,
        "road": zone.road,
        "when_text": rules.when_text(zone, now, future, possible=possible),
        "start": None if zone.start is None else zone.start.isoformat(),
        "end": None if zone.end is None else zone.end.isoformat(),
        "effect": effect,
        "delay_s": None if delay_s is None else round(delay_s),
        "effect_text": _with_instead(
            zone, rules.effect_text(zone, effect, delay_s, on_foot), effect, on_foot
        ),
        "can_bypass": zone.kind in (rules.CLOSED, rules.UNKNOWN) and effect != rules.POSSIBLE,
        "bypassed": effect == rules.BYPASSED,
        "from_m": None if passage is None else round(passage.from_m * scale),
        "to_m": None if passage is None else round(passage.to_m * scale),
        "point": [round(middle[0], 6), round(middle[1], 6)],
        "line": [] if zone.approximate else [[round(p[0], 6), round(p[1], 6)] for p in zone.line],
    }
    if title_lang:
        row["title_lang"] = title_lang
    return row


# --- Closures on the map with no route (v0.12.0) -----------------------------------
#
# The owner, 2026-10-23 (Lake Frank): "When a closure happens, we should get one of those red
# construction symbols", "with a red path on the closed parts", "or orange for construction you
# can get around"; "Disable the DC ones by default as those aren't that reliable"; "We can link
# to a website and automatically remove them once the end date happens". So the map draws the
# closures in force now in the view, route or no route: closed in red, a blocked bike lane or a
# rideable work zone in orange. Potential closures (permits, planned work) only with Plan's
# Potential closures switch on. A closure past its end is not in force (`rules.active`), so it
# leaves the map at the next ask.

# The kinds drawn with no route: the route map's, and a rideable work zone (orange).
AREA_KINDS = (*MAP_KINDS, rules.PENALTY)
# At most this many in one view (each is a marker a keyboard reaches): red first, winter
# closures after the rest in force, then nearest the view's middle.
AREA_MOST = 60
# The largest view asked about, degrees (about 21 by 21 mi here).
AREA_MAX_LON = 0.4
AREA_MAX_LAT = 0.3

AREA_EFFECT_TEXT = {
    # The card says "Road closed" once, in its heading (P11).
    rules.CLOSED: "Routes go round it.",
    rules.UNKNOWN: (
        "Every lane closed. The agency does not say if bikes can pass. Routes go round it."
    ),
    rules.LANE: "Bike lane blocked, road open.",
    rules.PENALTY: "Still rideable, with care. Routes count it as slower.",
}


def parse_area(text: str) -> tuple[float, float, float, float]:
    """The view as west,south,east,north in degrees: in range, and not too big."""
    parts = text.split(",")
    if len(parts) != 4:
        raise ValueError("bbox is west,south,east,north")
    try:
        west, south, east, north = (float(p) for p in parts)
    except ValueError as error:
        raise ValueError("bbox is four numbers") from error
    if not (-180 <= west < east <= 180 and -90 <= south < north <= 90):
        raise ValueError("bbox is west,south,east,north, each in range, west before east")
    if east - west > AREA_MAX_LON or north - south > AREA_MAX_LAT:
        raise ValueError("zoom in: the view is too large to show closures")
    return west, south, east, north


def _meets_box(a, b, box) -> bool:
    """Whether the segment a-b has any point in `box` (Liang-Barsky clipping): a closure fed as
    only its two ends still shows when the view is zoomed in on its middle (v0.12.0 review)."""
    west, south, east, north = box
    (x0, y0), (x1, y1) = a, b
    dx, dy = x1 - x0, y1 - y0
    low, high = 0.0, 1.0
    for p, q in ((-dx, x0 - west), (dx, east - x0), (-dy, y0 - south), (dy, north - y0)):
        if p == 0:
            if q < 0:
                return False
        elif p < 0:
            low = max(low, q / p)
        else:
            high = min(high, q / p)
        if low > high:
            return False
    return True


def area_rows(
    box, permits: bool = False, now: datetime | None = None, soon: bool = False
) -> list[dict]:
    """The closures in force now with any part of their line in `box`, as the map and its card
    show them (`closure_row`, effect "none", with words for the map instead of a route's). `soon`:
    also those that start later today or tomorrow (`rules.soon`), not permits or construction; a
    trail's daily closing only in the hour before it (`trail_hours.closing_soon`)."""
    from routemaker import trail_hours

    now = now or _now()
    west, south, east, north = box
    cx, cy = (west + east) / 2, (south + north) / 2
    rows = []
    every = snapshot().zones
    for zone in every:
        if zone.kind not in AREA_KINDS or len(zone.line) < 2:
            continue
        possible = rules.possible(zone)
        starts = None
        if not rules.active(zone, now):
            if soon and not possible and zone.kind != rules.PENALTY:
                if zone.source != trail_hours.SOURCE or trail_hours.closing_soon(zone, now, every):
                    starts = rules.soon(zone, now)
            if starts is None:
                continue
        if possible and (not permits or zone.kind == rules.PENALTY):
            continue
        lons = [lon for lon, _lat in zone.line]
        lats = [lat for _lon, lat in zone.line]
        if max(lons) < west or min(lons) > east or max(lats) < south or min(lats) > north:
            continue
        if not any(_meets_box(a, b, box) for a, b in zip(zone.line, zone.line[1:], strict=False)):
            continue
        effect = rules.POSSIBLE if possible else rules.NO_EFFECT
        row = closure_row(zone, effect, None, now, False)
        if zone.kind == rules.PENALTY:
            row["severity"] = "amber"
        row["can_bypass"] = False
        if starts:
            row["soon"] = starts
            row["effect_text"] = lang.es("Open until then.")
        elif not possible:
            row["effect_text"] = _with_instead(zone, lang.es(AREA_EFFECT_TEXT[zone.kind]))
        rows.append(row)
    rows.sort(
        key=lambda r: (
            r["effect"] == rules.POSSIBLE,
            "soon" in r,
            r["winter"],  # last of those in force, as the map hides them zoomed out
            r["severity"] != "red",
            (r["point"][0] - cx) ** 2 + (r["point"][1] - cy) ** 2,
            r["id"],
        )
    )
    return rows[:AREA_MOST]


def _possible_title(zone: rules.Zone) -> str:
    """A permit's title (v0.9.1): what it may close, never "closed"; the stored title says
    "road closed", so it is not used."""
    road = zone.road or lang.es("Road")
    if zone.kind == rules.LANE:
        return lang.es("{road}: bike lane may be blocked", road=road)
    return lang.es("{road}: may close", road=road)


def _title(zone: rules.Zone) -> str:
    road = zone.road or lang.es("Road")
    if zone.kind == rules.LANE:
        return lang.es("{road}: bike lane blocked", road=road)
    if zone.kind == rules.UNKNOWN:
        return lang.es("{road}: every lane closed", road=road)
    if zone.kind == rules.PENALTY:
        return lang.es("{road}: construction", road=road)
    return lang.es("{road}: closed", road=road)


def _shown_title(zone: rules.Zone) -> tuple[str, str | None]:
    """The zone's own title, else `_title`, and "en" where a Spanish card holds the agency's
    English. A stored title that only says closed is ours, so it is worded."""
    title = zone.title
    if not title:
        return _title(zone), None
    if not lang.spanish():
        return title, None
    if title == "Closed":
        return lang.es("Closed"), None
    if title.endswith(": closed"):
        return lang.es("{road}: closed", road=title.removesuffix(": closed")), None
    return title, "en"


def notice_row(notice, now: datetime | None, future: bool) -> dict:
    """One "Check before you go" notice (the API's `ClosureNoticeOut`)."""
    from routemaker import dc_closures as dc

    area = dc.area_of(notice.area)
    return {
        "id": notice.notice_id,
        "source": notice.source,
        "source_name": rules.SOURCES.get(notice.source, notice.source),
        "title": notice.title,
        "text": notice.text,
        "url": notice.url or (area.url if area else None),
        "area": notice.area,
        "area_name": area.name if area else None,
        "point": None if area is None or area.point is None else list(area.point),
        "category": notice.category,
        "when_text": dc.notice_when_text(notice, now, future),
    }


def map_rows(coordinates, plan: rules.PlanZones, passages, scale: float, now) -> list[dict]:
    """The closures to draw for a route: on it, or in force within `MAP_NEAR_M` of it."""
    if len(coordinates) < 2:
        return []
    # A closure ridden in two stretches is one row, at the first.
    on_route = {p.zone.zone_id: p for p in reversed(passages)}
    index = _RouteIndex(coordinates, MAP_NEAR_M)
    rows = []
    for zone in plan.every_zone():
        if zone.kind not in MAP_KINDS:
            continue
        near = 0.0 if zone.zone_id in on_route else index.near(zone)
        if near > MAP_NEAR_M:
            continue
        effect = _effect(zone, plan, set(on_route))
        row = closure_row(
            zone,
            effect,
            plan.delays.get(zone.zone_id),
            now,
            plan.future,
            on_route.get(zone.zone_id),
            scale,
            plan.on_foot,
        )
        rows.append((near, row))
    # DDOT's permits after every other closure, so the ones a layer may hide never crowd a
    # real closure out of the map's MAP_MOST (v0.9.1).
    rows.sort(key=lambda r: (r[1]["effect"] == rules.POSSIBLE, r[0], r[1]["id"]))
    return [row for _near, row in rows[:MAP_MOST]]


def with_work_zones(body: dict, plan: rules.PlanZones | None, now: datetime | None = None) -> dict:
    """The route's body with its work zones and closures: a heads-up in the description
    at each zone the route runs along, in route order, and `work_zones`, the summary (the
    zones on the route, how many it was routed round, each feed's status, the sources,
    the disclaimer, the closures to draw on its map and the "Check before you go"
    notices). `work_zones` is null where the plan read no zones."""
    if plan is None:
        body["work_zones"] = None
        return body
    from routemaker import avoid_junctions as geometry
    from routemaker import dc_closures as dc

    now = now or _now()
    coordinates = (body.get("geometry") or {}).get("coordinates") or []
    # The closures routed round are checked against the route too (audit 2026-10-29): one
    # the route still runs along, where its strip missed part of the road, is warned of as
    # a closure that could not be left out, not counted as routed round. Those that changed
    # the route (`plan.affecting`) are left out of the check: the standard way through them
    # (`plan.through`) runs along them on purpose, and the detour does not.
    off = [z for z in plan.excluded if z.zone_id not in plan.affecting]
    missed = {p.zone.zone_id: p.zone for p in rules.along(coordinates, off)}
    if missed:
        logger.info("closures: the route runs along %d closure(s) it was to go round", len(missed))
    passages = rules.along(
        coordinates,
        [
            *plan.passable,
            *plan.unexcluded,
            *missed.values(),
            *plan.bypassed,
            *plan.uncertain,
            *plan.lanes,
        ],
    )
    line_m = geometry.line_length_m(coordinates)
    scale = (body.get("distance_m") or 0.0) / line_m if line_m > 0 else 1.0
    bypassed = {z.zone_id for z in plan.bypassed}
    uncertain = {z.zone_id for z in plan.uncertain}

    def note(zone: rules.Zone) -> str:
        if zone.zone_id in bypassed:
            return BYPASS_NOTE
        if zone.zone_id in uncertain:
            return MAY_APPLY_NOTE
        return ""

    def words(zone: rules.Zone) -> str:
        if zone.zone_id in bypassed or zone.zone_id in uncertain:
            return rules.heads_up(zone)
        return rules.on_it_words(zone, plan.on_foot)

    added = [
        _entry(
            p,
            scale,
            stale=plan.status.get(p.zone.source) == STALE,
            note=note(p.zone),
            said=words(p.zone),
        )
        for p in passages
    ]
    # Where this route leaves the standard way for a closure it goes round (v0.8.2): "Going
    # around a closure on Oak Street.", a hazard Ride says as the two lines part.
    if plan.through is not None and plan.affecting:
        standard = _trip_line(plan.through)
        on_standard = [
            p for p in rules.along(standard, plan.excluded) if p.zone.zone_id in plan.affecting
        ]
        for at, zone in closure_partings(coordinates, standard, on_standard):
            stale = plan.status.get(zone.source) == STALE
            added.append(
                _entry(None, scale, rules.split_words(zone), stale, at_m=at * scale, zone=zone)
            )
    notices = []
    if plan.notices and plan.at is not None:
        notices = dc.notices_along(plan.notices, coordinates, plan.at)
    for notice in reversed(notices):
        said = t(
            "Check before you go: {title} ({source}).",
            title=notice.title,
            source=rules.SOURCES.get(notice.source),
        )
        if notice.url:
            said += f" {notice.url}"
        added.insert(0, _entry(None, scale, said))
    status = status_for(plan.status, coordinates)
    unchecked = area_text(coordinates, plan.status)
    if unchecked:
        added.insert(0, _entry(None, scale, unchecked))
    if passages:
        added.insert(0, _entry(None, scale, t(rules.DISCLAIMER)))
    for key in ("description", "description_overview"):
        body[key] = _merge(body.get(key), added)
    stale = sorted(s for s, v in status.items() if v == STALE)
    body["work_zones"] = {
        "on_route": [
            {
                "id": p.zone.zone_id,
                "kind": p.zone.kind,
                "penalty_s": p.zone.penalty_s,
                "road": p.zone.road,
                "description": p.zone.description,
                "reason": p.zone.reason,
                "from_m": round(p.from_m * scale),
                "to_m": round(p.to_m * scale),
                "start": None if p.zone.start is None else p.zone.start.isoformat(),
                "end": None if p.zone.end is None else p.zone.end.isoformat(),
                "source": p.zone.source,
                "warning": p.zone.kind in (rules.CLOSED, rules.UNKNOWN),
                "text": rules.heads_up(p.zone),
                "bypassed": p.zone.zone_id in bypassed,
                "may_still_apply": p.zone.zone_id in uncertain,
            }
            for p in passages
        ],
        "routed_round": len(plan.excluded) - len(missed) + len(plan.avoided),
        "status": status,
        "stale": [lang.es(NAMES.get(s, s)) for s in stale],
        "unchecked": unchecked,
        "sources": [rules.SOURCES[s] for s in sorted(status) if s in rules.SOURCES],
        "disclaimer": t(rules.DISCLAIMER),
        "ride_at": None if plan.at is None else plan.at.isoformat(),
        "closures": map_rows(coordinates, plan, passages, scale, now),
        "notices": [notice_row(n, now, plan.future) for n in notices],
    }
    return body


# --- A route through a road the rider marked closed (hunt K1, 2026-11-08) ------------------
#
# Valhalla lets a polygon-excluded edge be the route's first edge (3.9.1 marks it `percent_along`
# 0, and `AvoidAsOriginEdge` skips it only from its very start), so Ride's "Go round", which
# marks the road 100 to 600 ft ahead and re-plans from the rider, rode straight through the
# stretch it had just marked wherever the rider's edge ran on past it (a rural road, a trail, a
# bridge, a long block). The answer is checked against the marked lines (`routing.plan_onward`):
# one that runs along one is planned again setting off the other way, and where that still runs
# along it, the route says so.

BLOCKED_TEXT = "The road you marked closed is on this route: no way round it was found."


# How near a marked road the route's line must run to ride it: the strip's own half width, not
# `rules.ALONG_M`, so a sidepath or a parallel street 20 to 50 ft off it is not taken for it
# (review of hunt K1, 2026-11-08).
BLOCKED_NEAR_M = rules.HALF_WIDTH_M


def through_blocked(coordinates, lines) -> list[rules.Passage]:
    """The roads the rider marked closed (`blocked_lines`) that the route's line runs along
    (`rules.along`, within `BLOCKED_NEAR_M`), in route order."""
    if len(coordinates) < 2 or not lines:
        return []
    marked = [
        rules.Zone(
            f"blocked-{i}",
            "rider",
            rules.CLOSED,
            0.0,
            tuple(map(tuple, line)),
            None,
            None,
            None,
            None,
        )  # fmt: skip
        for i, line in enumerate(lines)
        if len(line) >= 2
    ]
    return rules.along(coordinates, marked, BLOCKED_NEAR_M)


def warn_blocked(body: dict, passages) -> dict:
    """The route's description with a red line where it runs along a road the rider marked
    closed, for want of a way round it."""
    from routemaker import avoid_junctions as geometry

    coordinates = (body.get("geometry") or {}).get("coordinates") or []
    line_m = geometry.line_length_m(coordinates)
    scale = (body.get("distance_m") or 0.0) / line_m if line_m > 0 else 1.0
    added = []
    for passage in passages:
        entry = _entry(None, scale, t(BLOCKED_TEXT), at_m=passage.from_m * scale)
        entry["to_m"] = round(passage.to_m * scale)
        entry["to_mi"] = round(passage.to_m * scale / 1609.344, 2)
        entry["severity"] = "red"
        added.append(entry)
    for key in ("description", "description_overview"):
        body[key] = _merge(body.get(key), added)
    return body


# --- A kept line against the closures in force at the ride ---------------------------
#
# v0.7.0 plan, "GPX export as close to identical as possible, closure warning first", and its
# CORRECTION: a saved route, a shared link, an opened GPX or a plan left open keeps its line
# verbatim, so a closure that came in after it was planned is not routed round. When such a
# route is opened, on Start ride, and before a GPX download or a save, the page sends the line
# here and is told the closures it runs along, to offer "Reroute around them".
#
# The DC sources (v0.7.0 "DC closures source": DDOT permits, MPD, AlertDC, NPS) feed the same
# check: their closures are in the snapshot beside the work zones, and it is matched at the
# plan's ride time (its When dial) where the page sends one, not only now. A closure the rider
# chose to route through ("Route through anyway", for that plan) is not asked about again.


def _until_words(zone: rules.Zone, future: bool = False) -> str:
    with time_zones.for_place(zone.line):
        return _until_said(zone, future)


def _until_said(zone: rules.Zone, future: bool) -> str:
    if zone.source == rules.TRAIL_HOURS and zone.daily is not None:
        # Its season's last day is not when it opens: it does each morning.
        shuts, opens = rules.daily_clocks(zone)
        return lang.es("{opens} to {closes} each day", opens=shuts, closes=opens)
    if zone.end is None:
        if zone.source == "reviewer":
            return lang.es("until a reviewer ends it")
        if future:
            return lang.es("no end date given, so it may still apply on your ride day")
        return lang.es("no end date given")
    last = rules.last_day(zone.source, zone.end)
    # Always with its year: `now` is any other year.
    date = rules.date_text(last or zone.end, datetime(1970, 1, 2, tzinfo=UTC))
    if last is None:
        return lang.es("until {date}", date=date)
    if zone.open_ended:
        return lang.es("at least through {date}", date=date)
    return lang.es("through {date}", date=date)


def _mi_km(metres: float) -> str:
    return f"{metres / 1609.344:.1f} mi ({metres / 1000:.1f} km)"


def closures_on(
    line,
    at: datetime | None = None,
    when: str | None = None,
    bypass=(),
    now: datetime | None = None,
    now_only: bool = False,
) -> dict:
    """The closures in force at the ride that `line` runs along, in line order.

    The ride is `at`, else the plan's ride-time dial `when` (its next moment, as the
    planner matches it: `ride_moment`), else now. A closure is a work zone or DC closure
    closed to bicycles, or with every lane closed and bicycles not mentioned (the planner
    treats both as closures: `rules.severity` red). Each comes with its stretch along the
    line (`from_m`, `to_m`, on the line as sent; one ridden in two stretches comes twice) and
    one line of words: street, from and to along the route, until when. One with no end given,
    on a ride later than now, says it "may still apply" (`may_still_apply`). The ids in
    `bypass` are left out of `closures` and listed in `bypassed`. The closures that may happen,
    DDOT's permits
    (`rules.possible`), are never asked about (v0.9.1, the owner: "flag, but not necessarily
    stop anyone"); `now_only` is accepted and changes nothing more.

    Additive to the dialog's first contract (v0.7.0): each closure's card fields (`title`,
    `source_key`, `source_name`, `url`, `when_text`, `line`), `lanes` (blocked bike lanes
    along the line: warnings, never closures), `notices` ("Check before you go": NPS park
    alerts and advisories that could not be placed) and `ride_at`.
    """
    from routemaker import dc_closures as dc

    found = snapshot()
    now = now or _now()
    moment = at or (ride_moment(when, now) if when else now)
    future = rules.is_future(moment, now)
    skip = set(bypass)
    zones = [
        z
        for z in found.zones
        if z.kind in MAP_KINDS
        and rules.active(z, rules.reached(z, moment, line[0]))
        and not rules.possible(z)
    ]
    passages = rules.along(line, zones) if zones else []
    closures, bypassed, lanes = [], [], []
    for p in passages:
        zone = p.zone
        uncertain = future and not zone.firm_end and zone.kind == rules.CLOSED
        road = zone.road or lang.es("A road with no name in the feed")
        title, title_lang = _shown_title(zone)
        row = {
            "id": zone.zone_id,
            "kind": zone.kind,
            "road": zone.road,
            "from_m": round(p.from_m),
            "to_m": round(p.to_m),
            "end": None if zone.end is None else zone.end.isoformat(),
            "source": rules.source_name(zone),
            "text": lang.es(
                "{road}, from {start} to {end} along the route, {until}.",
                road=road,
                start=_mi_km(p.from_m),
                end=_mi_km(p.to_m),
                until=_until_words(zone, future),
            ),
            "may_still_apply": uncertain,
            "title": title,
            "source_key": zone.source,
            "open_ended": zone.open_ended,
            "source_name": rules.source_text(zone, now),
            "url": zone.url or rules.SOURCE_LINKS.get(zone.source),
            "when_text": rules.when_text(zone, now, future),
            "line": [[round(c[0], 6), round(c[1], 6)] for c in zone.line],
        }
        if title_lang:
            row["title_lang"] = title_lang
        if zone.kind == rules.LANE:
            lanes.append(row)
        elif zone.zone_id in skip:
            bypassed.append(row)
        else:
            closures.append(row)
    notices = dc.notices_along(found.notices, line, moment) if found.notices else []
    return {
        "closures": closures,
        "unchecked": area_text(line, found.status),
        "ride_at": moment.isoformat(),
        "bypassed": bypassed,
        "lanes": lanes,
        "notices": [notice_row(n, now, future) for n in notices],
    }
