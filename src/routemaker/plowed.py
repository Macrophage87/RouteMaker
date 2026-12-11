"""DC streets the city's plows have finished, read as clear of snow and ice on a plan for it.

The owner, 2026-12-09, asked whether "the dc plowed roads integration" was on beta, and said
"yes" to building it: streets DC's plow tracker shows plowed count as clear in the ice and snow
pricing (`routemaker.ice_spots`), and trails and protected lanes stay with the riders' reports.

What DC publishes, all on its own public map server (maps2.dcgis.dc.gov, read 2026-12-09):

- DPW's plow routes: 71 heavy-plow routes ("HP-1" to "HP-71", 3,659 street segments) and 6
  National Highway System routes ("NHS-1" to "NHS-6") as street lines, and 82 light-plow
  (residential) areas ("LP-201" and on, an area's number after "LP-") as polygons.
- DPW's "GeoTab Route Completion Percentage": each of those 159 routes' share done, from the
  plows' own GPS (the same trucks the public plow tracker map shows). The street-by-street map
  itself (Geotab Citizen Insights) is not published between storms and has no open data.
- DPW's storm events: when a storm's work started and ended. A drill, training, or salting
  alone is not a storm the plows go out for (`plow_event`).
- DDOT's "Snow Condition Assessment": a block's condition as an inspector saw it, on DC's own
  4-step scale (1 clear, wet or dry; 2 snow or slush with wheel tracks bare; 3 snow or slush
  covered; 4 icy or snow covered, impassable), and its ice (green passable, yellow icy, red).

So a street counts as plowed while a storm's work is on, or ended at most KEEP_AFTER_STORM_H
ago, and either an inspector saw its block clear within BLOCK_FRESH_H, or it lies on a plow route
at least DONE_PCT done. An inspector's fresh word that a block is not clear wins over the route.
A route's percentage does not say which of its streets are left, so a route nearly done counts
whole (our default, unmeasured).

Only a street counts: a way the router calls a road, without a separated cycle track on it. A
trail, a side path or a protected lane is never plowed by these crews (DDOT clears protected
lanes on its own schedule, after the travel lanes), so it keeps its ice price and the riders'
reports. Riders' own reports are never lifted: a rider who saw ice on a plowed street saw what
is there now.

The owner, 2026-12-09, on steering onto them: "It makes sense to include them actually, because
during a snowstorm most commute traffic stops and travel is mostly done by locals trying to get
around." So while plowing counts, every DC way not shown plowed (a street not yet done, a trail,
a protected lane, a federal road DC does not plow) costs UNPLOWED_S_PER_M more on a plan for
ice, and a route leans onto the plowed streets. Busy roads keep their own stress level.

That price is HELD (UNPLOWED_PRICED off; the owner, 2026-12-09, after a review of the snow
prices: "Hold the price, keep the map layer"): nothing asks the router for the plowed streets and
the search's busier-street guards refuse most of them, so the price rarely moved a route, while
with the whole city unplowed it made every extra metre dearer and so shortened the ways round a
descent or a reported spot; and no plow route had yet read DONE_PCT done in the feed. It comes
back on once a real storm shows the feed fills. The map's plow layer and the clearing of a
plowed street's descents are unchanged (its bridges keep their ice price, `ice_spots`).

Pure: no network, no clock. `core.plowed_streets` reads the feeds and holds them.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field

# A route this far done counts as plowed, percent (our default, unmeasured).
DONE_PCT = 95.0
# A storm left open longer than this after it started no longer counts, days: a row nobody
# closed (our default, unmeasured).
MAX_OPEN_DAYS = 10
# What a metre of DC way not shown plowed costs a plan for ice while plowing counts, seconds of
# flat riding, at the "likely" weight (`ice_spots.scale`): it makes such a way cost about
# two and a half times its length at 11 mph (our default, unmeasured).
UNPLOWED_S_PER_M = 0.3
# Whether that price is charged at all: off until a real storm has tested the feed (the owner,
# 2026-12-09; see the module's note).
UNPLOWED_PRICED = False
# Plowing counts while a storm's work is on and this long after it ends, hours: after that,
# melt, refreeze or the next snow say more than the plows did (our default, unmeasured).
KEEP_AFTER_STORM_H = 48
# An inspector's word on a block counts this long, hours (our default, unmeasured).
BLOCK_FRESH_H = 24
# A spot is on a plowed street line within this, metres: DC's centrelines and OpenStreetMap's
# ways agree to a few metres (our default, unmeasured).
LINE_M = 15.0
# The same where the way's kind is not known (a router's trip, not yet traced): tighter, so a
# side path beside a plowed arterial is not taken for the arterial (our default, unmeasured).
BLIND_LINE_M = 8.0
# The router's `use` of a street the plows clear. An alley, a driveway, a parking aisle, a
# service road and every path are not on a plow route.
STREET_USES = frozenset({"road", "ramp", "turn_channel", "living_street", "culdesac"})
# Roughly where DC is (lon, lat; the District with a margin): a quick first check, and the box a
# map view must touch for DC's feeds to be read. Whether a way is in DC is `in_dc`, by outline.
DC_BOX = (-77.125, 38.79, -76.905, 39.0)

Line = tuple[tuple[float, float], ...]
Ring = tuple[tuple[float, float], ...]


# DPW's event rows are work orders, not snowfalls (the review of 2026-12-09, from the live
# table): most are salting or bridge treatment, and some are training. A row is a storm the
# plows go out for where its STORM_TYPE names one of these (so TRAINING, TRAINING CLASS,
# SNOWPLOW TRAINING, AVALANCHE and DRILL / DRY RUN rows are not) ...
STORM_WORDS = ("STORM", "SLEET", "SNOW", "BLIZZARD", "FREEZING")
NOT_STORM_WORDS = ("DRILL", "DRY RUN", "TRAINING")
# ... and its MOBILIZATION_TYPE is not one of the salt-only kinds seen in the table (Prowl,
# Expanded Prowl, Brine, Partial-Spreading, Full Spreading, Standby). A wording not seen
# before (this season's rows read "Level 3 - Full") counts: which words mean salt only is our
# default, unmeasured, to check at the first storm.
SALT_ONLY_WORDS = ("PROWL", "BRINE", "SPREADING", "STANDBY")


def plow_event(row: dict) -> bool:
    """Whether one of DPW's event rows is a storm its plows go out for (STORM_WORDS,
    SALT_ONLY_WORDS): not training or a drill, and not salting or bridge treatment alone."""
    kind = str(row.get("STORM_TYPE") or "").upper()
    if any(word in kind for word in NOT_STORM_WORDS):
        return False
    if not any(word in kind for word in STORM_WORDS):
        return False
    work = str(row.get("MOBILIZATION_TYPE") or "").upper()
    return "PLOW" in work or not any(word in work for word in SALT_ONLY_WORDS)


def storm_live(events: Iterable[dict], now_ms: float) -> bool:
    """Whether a storm's plowing counts now: an event the plows go out for (`plow_event`),
    started, and either still open or ended at most KEEP_AFTER_STORM_H ago. `events`: DPW's
    rows (STORM_TYPE, MOBILIZATION_TYPE, EVENT_START, EVENT_END, STATUS; times in epoch
    milliseconds)."""
    keep_ms = KEEP_AFTER_STORM_H * 3_600_000
    for row in events:
        if not plow_event(row):
            continue
        start, end = row.get("EVENT_START"), row.get("EVENT_END")
        if not isinstance(start, (int, float)) or start > now_ms:
            continue
        status = str(row.get("STATUS") or "").upper()
        stale = now_ms - start > MAX_OPEN_DAYS * 24 * 3_600_000
        if (
            status == "O"
            and not stale
            and not (isinstance(end, (int, float)) and end + keep_ms < now_ms)
        ):
            return True
        if isinstance(end, (int, float)) and now_ms <= end + keep_ms:
            return True
    return False


def done_routes(rows: Iterable[dict]) -> frozenset[str]:
    """The routes at least DONE_PCT done (ROUTENAME, COMPLETIONPERCENTAGE)."""
    out = set()
    for row in rows:
        name = str(row.get("ROUTENAME") or "").strip()
        pct = row.get("COMPLETIONPERCENTAGE")
        if name and isinstance(pct, (int, float)) and pct >= DONE_PCT:
            out.add(name)
    return frozenset(out)


def routes_left(rows: Iterable[dict]) -> tuple[frozenset[str], frozenset[str]]:
    """The tracked routes not done, for the map: (partly plowed, more than 0% and under
    DONE_PCT; not started, 0%). A route with no percentage is not tracked."""
    partly, none = set(), set()
    for row in rows:
        name = str(row.get("ROUTENAME") or "").strip()
        pct = row.get("COMPLETIONPERCENTAGE")
        if name and isinstance(pct, (int, float)) and pct < DONE_PCT:
            (partly if pct > 0 else none).add(name)
    return frozenset(partly), frozenset(none)


def block_clear(snow: object, ice: object) -> bool | None:
    """What an inspector's block reading says: True clear, False snow or ice left, None no
    reading. The layer's values are written both as its coded names ("1 - SNOW-Clear (Wet or
    Dry)") and as colours ("Green_Snow"); an ice reading of yellow or red is not clear."""
    snow_s, ice_s = str(snow or "").strip().lower(), str(ice or "").strip().lower()
    if not snow_s and not ice_s:
        return None
    if ice_s and not (ice_s.startswith("1") or "green" in ice_s):
        return False
    if snow_s and not (snow_s.startswith("1") or "green" in snow_s):
        return False
    return True


def _xy(lon: float, lat: float, lat0: float) -> tuple[float, float]:
    k = math.pi / 180 * 6_371_000.0
    return lon * k * math.cos(math.radians(lat0)), lat * k


def _to_segment_m(p: tuple[float, float], a: tuple[float, float], b: tuple[float, float]) -> float:
    lat0 = p[1]
    px, py = _xy(p[0], p[1], lat0)
    ax, ay = _xy(a[0], a[1], lat0)
    bx, by = _xy(b[0], b[1], lat0)
    dx, dy = bx - ax, by - ay
    span = dx * dx + dy * dy
    t = 0.0 if span == 0 else max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / span))
    return math.hypot(px - (ax + t * dx), py - (ay + t * dy))


# Grid cell for the line index, degrees (about 220 m north-south).
_CELL = 0.002


def _cell(lon: float, lat: float) -> tuple[int, int]:
    return math.floor(lon / _CELL), math.floor(lat / _CELL)


@dataclass
class Lines:
    """Street lines, indexed by grid cell for `near`."""

    cells: dict = field(default_factory=dict)

    @classmethod
    def of(cls, lines: Iterable[Line]) -> Lines:
        out = cls()
        for line in lines:
            for a, b in zip(line, line[1:], strict=False):
                lo_x, hi_x = sorted((a[0], b[0]))
                lo_y, hi_y = sorted((a[1], b[1]))
                for i in range(_cell(lo_x, lo_y)[0], _cell(hi_x, hi_y)[0] + 1):
                    for j in range(_cell(lo_x, lo_y)[1], _cell(hi_x, hi_y)[1] + 1):
                        out.cells.setdefault((i, j), []).append((a, b))
        return out

    def near(self, lon: float, lat: float, within_m: float) -> bool:
        i, j = _cell(lon, lat)
        for di in (-1, 0, 1):
            for dj in (-1, 0, 1):
                for a, b in self.cells.get((i + di, j + dj), ()):
                    if _to_segment_m((lon, lat), a, b) <= within_m:
                        return True
        return False


def _inside(lon: float, lat: float, ring: Ring) -> bool:
    inside = False
    for (x1, y1), (x2, y2) in zip(ring, ring[1:] + ring[:1], strict=False):
        if (y1 > lat) != (y2 > lat) and lon < (x2 - x1) * (lat - y1) / (y2 - y1) + x1:
            inside = not inside
    return inside


@dataclass
class Areas:
    """Light-plow areas: each its bounding box and rings (an even count of crossings is out)."""

    areas: list = field(default_factory=list)

    @classmethod
    def of(cls, areas: Iterable[Sequence[Ring]]) -> Areas:
        out = cls()
        for rings in areas:
            points = [p for ring in rings for p in ring]
            if not points:
                continue
            box = (
                min(p[0] for p in points),
                min(p[1] for p in points),
                max(p[0] for p in points),
                max(p[1] for p in points),
            )
            out.areas.append((box, tuple(rings)))
        return out

    def holds(self, lon: float, lat: float) -> bool:
        for (w, s, e, n), rings in self.areas:
            if w <= lon <= e and s <= lat <= n:
                if sum(_inside(lon, lat, ring) for ring in rings) % 2 == 1:
                    return True
        return False


@dataclass
class Plowed:
    """What DC's feeds say now: the finished routes' lines and areas, and the blocks an
    inspector saw clear or not clear. `stamp`: a short digest of it, for the route cache."""

    lines: Lines = field(default_factory=Lines)
    areas: Areas = field(default_factory=Areas)
    clear_blocks: Lines = field(default_factory=Lines)
    snowy_blocks: Lines = field(default_factory=Lines)
    stamp: str = ""
    # The same as drawn on the map (`shown`): plowed lines (finished routes and blocks seen
    # clear), finished light-plow areas, and blocks seen not clear.
    plowed_lines: tuple = ()
    plowed_areas: tuple = ()
    snowy_lines: tuple = ()
    # The tracked routes not yet done (the owner, 2026-12-09: "We should mark unplowed, but
    # tracked streets too"; "Unplowed is more relevant"; "If it's unplowed or partially plowed,
    # show a higher density of sprinkles"): partly plowed, and not started, lines and areas.
    partial_lines: tuple = ()
    partial_areas: tuple = ()
    unplowed_lines: tuple = ()
    unplowed_areas: tuple = ()

    def empty(self) -> bool:
        return not (self.lines.cells or self.areas.areas or self.clear_blocks.cells)

    def at(self, lon: float, lat: float, within_m: float, with_areas: bool = True) -> bool:
        """Whether the street at (lon, lat) is plowed: off a block seen not clear, and on a
        block seen clear, a finished route's line, or (`with_areas`) a finished area."""
        w, s, e, n = DC_BOX
        if not (w <= lon <= e and s <= lat <= n):
            return False
        if self.snowy_blocks.near(lon, lat, within_m):
            return False
        if self.clear_blocks.near(lon, lat, within_m) or self.lines.near(lon, lat, within_m):
            return True
        return with_areas and self.areas.holds(lon, lat)


def _street(piece) -> bool:
    """Whether a traced piece is a street the plows clear: a road, with no separated cycle
    track mapped on it (`calm.Road.cycle_lane`)."""
    road = getattr(piece, "road", None)
    return (
        getattr(piece, "use", "") in STREET_USES and getattr(road, "cycle_lane", "") != "separated"
    )


def in_dc(lon: float, lat: float) -> bool:
    """Whether a spot is in the District: inside its own outline (`bike_bans.dc_polygons`), not
    only DC_BOX, which takes in Rosslyn, Bethesda, Silver Spring and Old Town (the review of
    2026-12-09: their ways were priced as unplowed DC ways)."""
    w, s, e, n = DC_BOX
    if not (w <= lon <= e and s <= lat <= n):
        return False
    from routemaker import bike_bans, cbd

    return cbd.in_polygons((lon, lat), bike_bans.dc_polygons())


def unplowed_m(pieces: Sequence, plowed: Plowed | None) -> float:
    """The metres of a traced route on DC ways not shown plowed, while plowing counts
    (`plowed` not None) and the price is on (UNPLOWED_PRICED); 0 otherwise."""
    if plowed is None or not UNPLOWED_PRICED:
        return 0.0
    return sum(
        float(getattr(p, "metres", 0.0) or 0.0)
        for p in pieces
        if in_dc(float(p.lon), float(p.lat))
        and not (_street(p) and plowed.at(float(p.lon), float(p.lat), LINE_M))
    )


def on_pieces(pieces: Sequence, plowed: Plowed | None) -> Callable[[float, float], bool] | None:
    """Whether a stretch (from_m, to_m) of a traced route rides plowed streets only: every
    piece it touches a street (`STREET_USES`) on a plowed street (`Plowed.at`). None where
    nothing is plowed. `pieces`: `core.routing.Piece`s (metres, use, lon, lat) in order."""
    if plowed is None or plowed.empty():
        return None
    spans: list[tuple[float, float, bool]] = []
    at = 0.0
    for piece in pieces:
        metres = float(getattr(piece, "metres", 0.0) or 0.0)
        ok = _street(piece) and plowed.at(float(piece.lon), float(piece.lat), LINE_M)
        spans.append((at, at + metres, ok))
        at += metres

    def cleared(from_m: float, to_m: float) -> bool:
        touched = [ok for a, b, ok in spans if b > from_m and a < max(to_m, from_m + 1e-6)]
        return bool(touched) and all(touched)

    return cleared


# A stretch of a router's trip is read every this many metres (our default).
_STEP_M = 20.0


def on_line(legs: Sequence[tuple[Sequence[tuple[float, float]], float]], plowed: Plowed | None):
    """`on_pieces` for a router's trip not yet traced, from its legs, each (its line of (lon,
    lat), its length in metres as the router gives it, which the elevation profile counts by):
    every point every _STEP_M along the stretch within BLIND_LINE_M of a plowed line or a block
    seen clear. Light-plow areas are not read: a line alone does not tell a street from a path
    through the same area. None where nothing is plowed."""
    if plowed is None or plowed.empty():
        return None
    line: list[tuple[float, float]] = []
    along: list[float] = []
    offset = 0.0
    for points, length_m in legs:
        own = [0.0]
        for a, b in zip(points, points[1:], strict=False):
            x = math.radians(b[0] - a[0]) * math.cos(math.radians((a[1] + b[1]) / 2))
            own.append(own[-1] + 6_371_000.0 * math.hypot(x, math.radians(b[1] - a[1])))
        # Measured as the profile is: each leg stretched to the router's own length.
        k = length_m / own[-1] if own[-1] > 0 and length_m > 0 else 1.0
        line.extend(points)
        along.extend(offset + m * k for m in own)
        offset += length_m if length_m > 0 else own[-1]
    if len(line) < 2:
        return None

    def point(m: float) -> tuple[float, float]:
        for k in range(1, len(along)):
            if along[k] >= m:
                span = along[k] - along[k - 1]
                t = 0.0 if span == 0 else (m - along[k - 1]) / span
                a, b = line[k - 1], line[k]
                return a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1])
        return line[-1]

    def cleared(from_m: float, to_m: float) -> bool:
        steps = max(1, math.ceil((to_m - from_m) / _STEP_M))
        return all(
            plowed.at(*point(from_m + (to_m - from_m) * k / steps), BLIND_LINE_M, with_areas=False)
            for k in range(steps + 1)
        )

    return cleared


# The widest box the map is answered for, degrees (about 20 mi): a whole-region view gets its
# middle (our default).
SHOWN_SPAN_DEG = 0.3
# Places the map's points are given to (about 30 ft, under a street's half width: a halo needs no
# more), with points that fall together dropped: a storm sends every tracked route in view.
SHOWN_PLACES = 4


def _touches(points, w: float, s: float, e: float, n: float) -> bool:
    return any(w <= x <= e and s <= y <= n for x, y in points) or (
        min(x for x, _ in points) <= e
        and max(x for x, _ in points) >= w
        and min(y for _, y in points) <= n
        and max(y for _, y in points) >= s
    )


SHOWN_KEYS = ("plowed", "areas", "partial", "partial_areas", "unplowed", "unplowed_areas")


def shown(plowed: Plowed | None, west: float, south: float, east: float, north: float) -> dict:
    """What the map draws in a box (the owner, 2026-12-09: "Show plow status on the map during a
    snowstorm"): `storm` whether plowing counts now; `plowed` the plowed streets' lines and
    `areas` the finished light-plow areas' rings; `partial` and `partial_areas` the tracked
    routes partly plowed; `unplowed` and `unplowed_areas` those not started, with the blocks an
    inspector saw not clear among `unplowed`; each touching the box, points to SHOWN_PLACES;
    `box` the box answered. A box wider than SHOWN_SPAN_DEG is narrowed about its middle, and
    `box` says so, for the map to ask again once its view leaves it."""
    if plowed is None:
        return {key: [] for key in SHOWN_KEYS} | {"storm": False}
    if east - west > SHOWN_SPAN_DEG:
        west, east = (west + east - SHOWN_SPAN_DEG) / 2, (west + east + SHOWN_SPAN_DEG) / 2
    if north - south > SHOWN_SPAN_DEG:
        south, north = (south + north - SHOWN_SPAN_DEG) / 2, (south + north + SHOWN_SPAN_DEG) / 2

    def out(line):
        points: list[list[float]] = []
        for x, y in line:
            point = [round(x, SHOWN_PLACES), round(y, SHOWN_PLACES)]
            if not points or point != points[-1]:
                points.append(point)
        return points

    box = (west, south, east, north)

    def lines_in(lines):
        return [out(line) for line in lines if line and _touches(line, *box)]

    def rings_in(all_rings):
        return [
            [out(r) for r in rings]
            for rings in all_rings
            if rings and _touches([p for r in rings for p in r], *box)
        ]

    return {
        "storm": True,
        "box": [round(v, SHOWN_PLACES) for v in box],
        "plowed": lines_in(plowed.plowed_lines),
        "areas": rings_in(plowed.plowed_areas),
        "partial": lines_in(plowed.partial_lines),
        "partial_areas": rings_in(plowed.partial_areas),
        # A block an inspector saw snowy or icy is drawn as not plowed.
        "unplowed": lines_in(plowed.unplowed_lines + plowed.snowy_lines),
        "unplowed_areas": rings_in(plowed.unplowed_areas),
    }
