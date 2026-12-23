"""DC's closures, read for the planner: DDOT's TOPS permits, MPD traffic advisories,
AlertDC's traffic items and the National Park Service's alerts (v0.7.0 plan, "DC
closures source").

The WZDx registry has no DC feed (`routemaker.workzones`), so DC's closures come from
four sources of four kinds. Each becomes either a `workzones.Zone` (the same closure
model the Maryland and Virginia feeds fill) or a `Notice`, a line of text with a link
shown under "Check before you go" and never routed round:

- **DDOT occupancy permits (TOPS)**, source "dc", CC BY 4.0 (confirmed by the owner,
  2026-10-15). One representative point a permit (DDOT's own note: no extent; start
  and end times unreliable). A permit marked `IsRoadClosed` closes the block its point
  is snapped to (`block_of`: the way, between the two junctions either side of the
  point). `BikeLaneLength` > 0 without a road closure is a "Bike lane blocked" warning
  (`workzones.LANE`), not a closure. Lane-only travel closures are ignored. Active
  permits only (`ACTIVE_STATUSES`, and not past `ExpirationDate`).
- **MPD "TRAFFIC ADVISORY" releases** (mpdc.dc.gov) and **AlertDC traffic items**
  (trainingtrack.hsema.dc.gov/NRss/RssFeed/AlertDCList, an HTML list), sources "mpd"
  and "alertdc": text. Each "X from A to B" (or "between A and B") under a time window
  becomes a `Segment`, which
  `core.closure_sources` matches to the ways of X between the two cross streets. A line
  that will not parse, a segment with no window, or one whose streets cannot be found
  is kept as text with the link (`Notice`), never guessed. Only traffic and road items
  are read (`is_traffic`, `traffic_advisory_links`): every other alert type, crime
  first, is dropped before its text is looked at, and is never stored, logged or shown.
- **NPS alerts** (developer.nps.gov/api/v1/alerts), source "nps": text with a category
  and no geometry, so each becomes a park-level notice (`PARKS`), never a closure.

Pure: no network, no database. `core.closure_sources` fetches and resolves.

None of the four hosts answers through the proxy this was written behind: the parsers
were built on saved sample pages shaped as the plan and DDOT's wiki describe them
(tests/data/closures), not on live downloads. docs/OPERATIONS.md, "DC closures", has the
first check to run on a machine that reaches them.
"""

from __future__ import annotations

import html
import math
import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from urllib.parse import urlencode, urljoin, urlsplit
from xml.etree import ElementTree

from . import workzones as wz
from .ridetime import ZONE

# --- Notices ("Check before you go") ----------------------------------------------


@dataclass(frozen=True)
class Area:
    """Where a notice applies: a park (by NPS park code) or the District."""

    name: str
    # Where its marker goes on the map; None for the District (no marker).
    point: tuple[float, float] | None
    # (west, south, east, north) boxes that together cover it, roughly: a route with a
    # point in any of them passes through it.
    boxes: tuple[tuple[float, float, float, float], ...]
    url: str


DC_AREA = "dc"
# The District, its bounding box: a quick first test only. Its corners take in Takoma Park,
# Silver Spring, Bethesda, Arlington and Alexandria, so a route counts as in the District only
# with a point inside its boundary (`in_district`; routing hunt 4, C4-3).
DC_BOX = (-77.1198, 38.7916, -76.9094, 38.9955)

# The parks along the region's routes (the plan: Rock Creek, the National Mall, the GW
# Parkway with the Mount Vernon Trail, the C&O Canal, Anacostia Park). The boxes are a
# rough cover drawn by hand from the parks' published maps: a route that passes near,
# not only through, a park may be shown its notice, which is only text to check.
PARKS: dict[str, Area] = {
    "rocr": Area(
        "Rock Creek Park",
        (-77.0525, 38.9406),
        ((-77.065, 38.905, -77.025, 38.992),),
        "https://www.nps.gov/rocr/planyourvisit/conditions.htm",
    ),
    "nama": Area(
        "National Mall and Memorial Parks",
        (-77.0353, 38.8895),
        ((-77.056, 38.878, -77.008, 38.894),),
        "https://www.nps.gov/nama/planyourvisit/conditions.htm",
    ),
    "gwmp": Area(
        "George Washington Memorial Parkway",
        (-77.0405, 38.8650),
        (
            (-77.100, 38.705, -77.035, 38.800),
            (-77.060, 38.800, -77.030, 38.885),
            (-77.205, 38.880, -77.060, 38.975),
        ),
        "https://www.nps.gov/gwmp/planyourvisit/conditions.htm",
    ),
    "choh": Area(
        "C&O Canal National Historical Park",
        (-77.1012, 38.9187),
        # Georgetown to Cumberland, the later boxes from OSM's outline of the park.
        (
            (-77.255, 38.900, -77.055, 39.005),
            (-77.560, 38.990, -77.250, 39.160),
            (-77.520, 39.084, -77.440, 39.266),
            (-77.560, 39.260, -77.520, 39.310),
            (-77.620, 39.301, -77.560, 39.315),
            (-77.710, 39.305, -77.620, 39.333),
            (-77.750, 39.320, -77.710, 39.429),
            (-77.790, 39.333, -77.750, 39.505),
            (-77.830, 39.429, -77.790, 39.607),
            (-77.890, 39.492, -77.830, 39.621),
            (-77.950, 39.588, -77.890, 39.626),
            (-78.050, 39.597, -77.950, 39.655),
            (-78.200, 39.647, -78.050, 39.702),
            (-78.300, 39.617, -78.200, 39.687),
            (-78.380, 39.606, -78.300, 39.646),
            (-78.440, 39.579, -78.380, 39.634),
            (-78.500, 39.513, -78.440, 39.596),
            (-78.580, 39.516, -78.500, 39.534),
            (-78.660, 39.525, -78.580, 39.549),
            (-78.720, 39.534, -78.660, 39.568),
            (-78.780, 39.561, -78.720, 39.652),
        ),
        "https://www.nps.gov/choh/planyourvisit/conditions.htm",
    ),
    "anac": Area(
        "Anacostia Park",
        (-76.9745, 38.8780),
        ((-77.000, 38.860, -76.940, 38.920),),
        "https://www.nps.gov/anac/planyourvisit/conditions.htm",
    ),
}
AREAS: dict[str, Area] = {
    **PARKS,
    DC_AREA: Area("Washington, DC", None, (DC_BOX,), "https://dc.gov/"),
}


@dataclass(frozen=True)
class Notice:
    """A closure or alert with no place the router can use: shown as text with its link."""

    notice_id: str
    source: str  # "nps", "mpd" or "alertdc"
    title: str
    text: str
    url: str | None
    area: str  # a key of AREAS
    start: datetime | None = None
    end: datetime | None = None
    published: datetime | None = None
    category: str | None = None

    def to_json(self) -> dict:
        return {
            "id": self.notice_id,
            "source": self.source,
            "title": self.title,
            "text": self.text,
            "url": self.url,
            "area": self.area,
            "start": _iso(self.start),
            "end": _iso(self.end),
            "published": _iso(self.published),
            "category": self.category,
        }

    @classmethod
    def from_json(cls, row: Mapping) -> Notice:
        return cls(
            notice_id=row["id"],
            source=row["source"],
            title=row["title"],
            text=row.get("text") or "",
            url=row.get("url"),
            area=row["area"],
            start=wz._when(row.get("start")),
            end=wz._when(row.get("end")),
            published=wz._when(row.get("published")),
            category=row.get("category"),
        )


def _iso(value: datetime | None) -> str | None:
    return None if value is None else value.isoformat()


def notice_active(notice: Notice, at: datetime) -> bool:
    if notice.start is not None and at < notice.start - timedelta(hours=12):
        return False
    return not (notice.end is not None and at >= notice.end)


def _in_boxes(lon: float, lat: float, boxes) -> bool:
    return any(w <= lon <= e and s <= lat <= n for w, s, e, n in boxes)


def in_district(lon: float, lat: float) -> bool:
    """Whether a point is inside the District's boundary (core/geodata/dc-boundary.geojson,
    the one Mass Ride's border check and the DC no-bike ways read), after the box test."""
    from . import bike_bans, cbd

    return _in_boxes(lon, lat, (DC_BOX,)) and cbd.in_polygons((lon, lat), bike_bans.dc_polygons())


def area_of(key: str) -> Area | None:
    """A notice's area: a park, the District, or a deer-management closure's
    (`routemaker.deer_closures`)."""
    from . import deer_closures

    return AREAS.get(key) or deer_closures.areas().get(key)


def notices_along(
    notices: Iterable[Notice], coordinates: Sequence[Sequence[float]], at: datetime
) -> list[Notice]:
    """The notices in force at `at` whose area the line passes through, parks first. A
    deer-management closure's (v0.12.3) counts only inside its window and where the line runs
    along the roads or trails it closes."""
    from . import deer_closures

    found, deer = [], []
    for notice in notices:
        area = area_of(notice.area)
        if area is None:
            continue
        if notice.source in deer_closures.SOURCES:
            if deer_closures.in_force(notice, at):
                deer.append(notice)
            continue
        if not notice_active(notice, at):
            continue
        if notice.area == DC_AREA:
            # A District-wide notice (MPD, AlertDC) only for a route that enters the District.
            if any(in_district(c[0], c[1]) for c in coordinates):
                found.append(notice)
        elif any(_in_boxes(c[0], c[1], area.boxes) for c in coordinates):
            found.append(notice)
    found += [
        n for n in deer_closures.first_each(deer) if deer_closures.runs_along(n.area, coordinates)
    ]
    return sorted(found, key=lambda n: (n.area == DC_AREA, n.source, n.notice_id))


def notice_when_text(notice: Notice, now: datetime | None, future: bool) -> str:
    if notice.start is not None and notice.end is not None:
        if _local(notice.start).date() == _local(notice.end).date():
            return (
                f"{wz.day_text(notice.start, now)} {wz.clock_text(notice.start)} to "
                f"{wz.clock_text(notice.end)}"
            )
        # A whole day ("All day Sat, Nov 14"), or a night ("today 6:45 pm to tomorrow 4 am").
        start, end = _local(notice.start), _local(notice.end)
        if start.time() == end.time() == time(0) and end.date() - start.date() == timedelta(days=1):
            return f"All day {wz.day_text(notice.start, now)}"
        if (notice.end - notice.start) < timedelta(hours=36):
            return (
                f"{wz.day_text(notice.start, now)} {wz.clock_text(notice.start)} to "
                f"{wz.day_text(notice.end, now)} {wz.clock_text(notice.end)}"
            )
        return f"{wz.date_text(notice.start, now)} to {wz.date_text(notice.end, now)}"
    # With the year where it is not this one (P11): a notice posted in 2023 does not read as new.
    posted = (
        f"Posted {wz.date_text(notice.published, now)}" if notice.published else "No dates given"
    )
    return f"{posted}; it may still apply on your ride day" if future else posted


# --- DDOT's TOPS occupancy permits --------------------------------------------------

# The permit statuses that mean "in force" (DDOT's wiki lists `Status`; the values are
# read case-blind). Anything else (applied, cancelled, expired, closed) is left out.
ACTIVE_STATUSES = frozenset({"active", "issued", "approved"})


@dataclass(frozen=True)
class Permit:
    permit_id: str
    point: tuple[float, float]
    road_closed: bool
    bike_lane_ft: float
    start: datetime | None
    end: datetime | None
    street: str | None
    description: str | None
    # This permit's own record on DC's map server (the owner, 2026-10-17: "can the link take
    # you directly to the permit?"); TOPS itself has no public link to one permit.
    url: str | None = None


# DDOT's "Occupancy Permits (via DDOT TOPS)" layer, as read by core.closure_sources.
TOPS_LAYER = "https://maps2.dcgis.dc.gov/dcgis/rest/services/DDOT/TOPS/MapServer/1"
_ID_FIELDS = ("PERMITNUMBER", "PERMIT_NUMBER", "TRACKINGNUMBER")
# The fields parse_permits reads (10 of the layer's 86), by the layer's names; a name it lacks
# fails the query. Add any field parse_permits starts reading (tests/test_dc_closures.py).
TOPS_FIELDS = (
    "OBJECTID,TrackingNumber,PermitNumber,Status,IsRoadClosed,BikeLaneLength,"
    "EffectiveDate,ExpirationDate,Longitude,Latitude"
)


def permit_url(field: str | None, value) -> str:
    """The permit's record on the TOPS layer, as a page: by its number where the answer
    named the field, else by its object id."""
    if field is None:
        query = {"objectIds": str(value)}
    else:
        quoted = str(value).replace("'", "''")
        query = {"where": f"{field}='{quoted}'"}
    return f"{TOPS_LAYER}/query?{urlencode({**query, 'outFields': '*', 'f': 'html'})}"


def _field_name(attributes: Mapping, *names: str) -> str | None:
    """The answer's own spelling of the first of `names` it has a value for, case-blind."""
    for name in names:
        for key, value in attributes.items():
            if str(key).lower() == name.lower() and value not in (None, ""):
                return str(key)
    return None


def _field(attributes: Mapping, *names: str):
    """The first of `names` present in `attributes`, case-blind."""
    lowered = {str(k).lower(): v for k, v in attributes.items()}
    for name in names:
        value = lowered.get(name.lower())
        if value not in (None, ""):
            return value
    return None


def _tops_date(value) -> datetime | None:
    """An ArcGIS date (epoch milliseconds), an ISO date, or MM/DD/YYYY; local DC time
    where no zone is given."""
    if value in (None, ""):
        return None
    if isinstance(value, int | float):
        return datetime.fromtimestamp(float(value) / 1000.0, UTC)
    text = str(value).strip()
    for pattern in ("%m/%d/%Y %I:%M:%S %p", "%m/%d/%Y %H:%M", "%m/%d/%Y"):
        try:
            return datetime.strptime(text, pattern).replace(tzinfo=ZONE).astimezone(UTC)
        except ValueError:
            continue
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=ZONE).astimezone(UTC)


def _yes(value) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, int | float):
        return value != 0
    return str(value or "").strip().lower() in ("y", "yes", "true", "t", "1")


def _number(value) -> float:
    try:
        return max(0.0, float(value))
    except (TypeError, ValueError):
        return 0.0


def _point_of(feature: Mapping, attributes: Mapping) -> tuple[float, float] | None:
    geometry = feature.get("geometry") or {}
    point = None
    if isinstance(geometry, Mapping):
        if geometry.get("type") == "Point":
            coordinates = geometry.get("coordinates") or []
            if len(coordinates) >= 2:
                point = (coordinates[0], coordinates[1])
        elif "x" in geometry and "y" in geometry:
            point = (geometry["x"], geometry["y"])
    if point is None:
        lon = _field(attributes, "LONGITUDE", "LON", "X")
        lat = _field(attributes, "LATITUDE", "LAT", "Y")
        if lon is not None and lat is not None:
            point = (lon, lat)
    try:
        lon, lat = float(point[0]), float(point[1])  # type: ignore[index]
    except (TypeError, ValueError, IndexError):
        return None
    if not (-78.5 <= lon <= -76 and 38 <= lat <= 40):
        return None  # not in the region (a projected coordinate, or none)
    return (lon, lat)


def parse_permits(document: Mapping, now: datetime) -> list[Permit]:
    """The active permits of a TOPS query answer (GeoJSON or ArcGIS JSON) that matter to
    a bicycle: a road closed, or a bike lane blocked. Lane-only travel closures, and
    permits not active or past their expiration, are left out."""
    features = document.get("features")
    if not isinstance(features, list):
        raise ValueError("not a TOPS answer: no features")
    permits = []
    for feature in features:
        if not isinstance(feature, Mapping):
            continue
        attributes = feature.get("properties") or feature.get("attributes") or {}
        if not isinstance(attributes, Mapping):
            continue
        status = str(_field(attributes, "STATUS", "PERMITSTATUS") or "").strip().lower()
        if status not in ACTIVE_STATUSES:
            continue
        road_closed = _yes(_field(attributes, "ISROADCLOSED", "IS_ROAD_CLOSED"))
        bike_lane = _number(_field(attributes, "BIKELANELENGTH", "BIKE_LANE_LENGTH"))
        if not road_closed and bike_lane <= 0:
            continue
        end = _tops_date(_field(attributes, "EXPIRATIONDATE", "EXPIRATION_DATE"))
        if end is not None and end <= now:
            continue
        point = _point_of(feature, attributes)
        if point is None:
            continue
        permit_id = _field(
            attributes, "PERMITNUMBER", "PERMIT_NUMBER", "TRACKINGNUMBER", "OBJECTID"
        ) or feature.get("id")
        if permit_id is None:
            continue
        id_field = _field_name(attributes, *_ID_FIELDS)
        start = _tops_date(_field(attributes, "EFFECTIVEDATE", "ISSUEDDATE", "ISSUED_DATE"))
        street = _field(
            attributes, "STREETNAME", "STREET_NAME", "FULLSTREETNAME", "STNAME", "STREET"
        )
        description = _field(attributes, "WORKDESCRIPTION", "DESCRIPTION", "PERMITTYPE")
        permits.append(
            Permit(
                permit_id=str(permit_id),
                point=point,
                road_closed=road_closed,
                bike_lane_ft=bike_lane,
                start=start,
                end=end,
                street=_tidy(str(street)) if street else None,
                description=_tidy(str(description))[:200] if description else None,
                url=permit_url(id_field, permit_id),
            )
        )
    return permits


def permit_zone(permit: Permit, line: Sequence[Sequence[float]]) -> wz.Zone:
    """The permit as a zone along `line` (its block): a closure where the road is closed,
    else a bike lane blocked."""
    closed = permit.road_closed
    what = "road closed" if closed else "bike lane blocked"
    title = f"{permit.street}: {what}" if permit.street else what.capitalize()
    return wz.Zone(
        zone_id=f"dc-{permit.permit_id}",
        source="dc",
        kind=wz.CLOSED if closed else wz.LANE,
        penalty_s=0.0,
        line=tuple((float(p[0]), float(p[1])) for p in line),
        road=permit.street,
        description=permit.description,
        start=permit.start,
        end=permit.end,
        reason="road closed by a DDOT permit" if closed else "bike lane blocked by a DDOT permit",
        title=f"{title} (permit {permit.permit_id})",
        url=permit.url or wz.SOURCE_LINKS["dc"],
    )


# --- A permit's block ---------------------------------------------------------------

# Two lines meet where they come this close (OSM ways share a node).
MEET_M = 2.0
# A block shorter than this is widened to it, centred on the point, so a permit at a
# junction still marks a stretch the router can leave out.
MIN_BLOCK_M = 30.0


def _xy(lon: float, lat: float, lat0: float) -> tuple[float, float]:
    return wz._xy(lon, lat, lat0)


def _project(point, line_xy) -> tuple[float, float]:
    """(distance from the line, metres along it) of `point`'s nearest place on it."""
    best, at, run = math.inf, 0.0, 0.0
    for a, b in zip(line_xy, line_xy[1:], strict=False):
        seg = math.dist(a, b)
        if seg > 0:
            t = max(
                0.0,
                min(
                    1.0,
                    ((point[0] - a[0]) * (b[0] - a[0]) + (point[1] - a[1]) * (b[1] - a[1]))
                    / seg**2,
                ),
            )
            near = (a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1]))
            d = math.dist(point, near)
            if d < best:
                best, at = d, run + t * seg
        run += seg
    return best, at


def _crossings(line_xy, other_xy) -> list[float]:
    """Metres along `line_xy` where `other_xy` meets it: a vertex of either within
    MEET_M of the other, or two segments crossing."""
    found = []
    for p in other_xy:
        d, at = _project(p, line_xy)
        if d <= MEET_M:
            found.append(at)
    run = 0.0
    for a, b in zip(line_xy, line_xy[1:], strict=False):
        seg = math.dist(a, b)
        for c, d in zip(other_xy, other_xy[1:], strict=False):
            hit = _segment_cross(a, b, c, d)
            if hit is not None:
                found.append(run + hit * seg)
        run += seg
    return found


def _segment_cross(a, b, c, d) -> float | None:
    """Where segment a-b crosses c-d, as a fraction of a-b; None if they do not."""
    r = (b[0] - a[0], b[1] - a[1])
    s = (d[0] - c[0], d[1] - c[1])
    denominator = r[0] * s[1] - r[1] * s[0]
    if abs(denominator) < 1e-9:
        return None
    q = (c[0] - a[0], c[1] - a[1])
    t = (q[0] * s[1] - q[1] * s[0]) / denominator
    u = (q[0] * r[1] - q[1] * r[0]) / denominator
    if 0 <= t <= 1 and 0 <= u <= 1:
        return t
    return None


def _point_at(line_xy, distance: float) -> tuple[float, float]:
    run = 0.0
    for a, b in zip(line_xy, line_xy[1:], strict=False):
        seg = math.dist(a, b)
        if seg > 0 and run + seg >= distance:
            t = max(0.0, (distance - run) / seg)
            return (a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1]))
        run += seg
    return line_xy[-1]


def _cut(line_xy, start: float, end: float) -> list[tuple[float, float]]:
    """The part of the line from `start` to `end` metres along it."""
    out = [_point_at(line_xy, start)]
    run = 0.0
    for a, b in zip(line_xy, line_xy[1:], strict=False):
        run += math.dist(a, b)
        if start < run < end:
            out.append(b)
    out.append(_point_at(line_xy, end))
    return [p for i, p in enumerate(out) if i == 0 or p != out[i - 1]]


def block_of(
    point: Sequence[float],
    way: Sequence[Sequence[float]],
    others: Iterable[Sequence[Sequence[float]]],
) -> list[tuple[float, float]] | None:
    """The block of `way` (lon, lat pairs) that `point` lies on: from the nearest
    junction before it to the nearest after it, a junction being where another road
    (`others`) meets the way, or the way's end. None for a way under 1 m."""
    if len(way) < 2:
        return None
    lat0 = way[0][1]
    line = [_xy(p[0], p[1], lat0) for p in way]
    total = wz._length(line)
    if total < 1.0:
        return None
    _d, at = _project(_xy(point[0], point[1], lat0), line)
    stops = {0.0, total}
    for other in others:
        if len(other) < 2:
            continue
        stops.update(_crossings(line, [_xy(p[0], p[1], lat0) for p in other]))
    before = max((s for s in stops if s <= at - 0.5), default=0.0)
    after = min((s for s in stops if s >= at + 0.5), default=total)
    if after - before < MIN_BLOCK_M:
        half = min(MIN_BLOCK_M, total) / 2
        before = max(0.0, at - half)
        after = min(total, before + 2 * half)
        before = max(0.0, after - 2 * half)
    cut = _cut(line, before, after)
    if len(cut) < 2:
        return None
    return [tuple(round(c, 7) for c in wz._lonlat(x, y, lat0)) for x, y in cut]  # type: ignore[misc]


# --- Text: "X from A to B" under a time window ------------------------------------------


@dataclass(frozen=True)
class Segment:
    """One street closed between two cross streets, for a window."""

    street: str
    from_street: str
    to_street: str
    start: datetime | None
    end: datetime | None
    text: str  # the line as published
    # The hours of each day it holds where the window is daily or nightly (`_window`,
    # `workzones.Zone.daily`); None: the whole window.
    daily: tuple[int, int, int, int] | None = None


@dataclass(frozen=True)
class Corner:
    """One junction closed: AlertDC's "15th and P Street NW (Eastbound)"."""

    a: str
    b: str
    text: str  # the line as published


@dataclass
class Advisory:
    """One MPD release or AlertDC item, read: its segments, and what would not parse."""

    advisory_id: str
    source: str  # "mpd" or "alertdc"
    title: str
    url: str | None
    published: datetime | None
    segments: list[Segment]
    unparsed: list[str]
    start: datetime | None = None
    end: datetime | None = None
    # AlertDC's closures at a single junction (`parse_corner`), placed as small areas.
    corners: list[Corner] = field(default_factory=list)
    # A road closure for police activity (`alertdc_kind`): its closures are avoided as one
    # area `POLICE_MARGIN_M` round them all, and none of its text is kept or shown.
    police: bool = False

    def notice(self, lines: Sequence[str] | None = None) -> Notice:
        """The advisory as text under "Check before you go": `lines` (its unparsed ones,
        or the segments that could not be placed), else its title alone."""
        said = [line for line in (self.unparsed if lines is None else lines) if line][:6]
        return Notice(
            notice_id=f"{self.advisory_id}-text",
            source=self.source,
            title=self.title,
            text=" ".join(_sentence(line) for line in said),
            url=self.url,
            area=DC_AREA,
            # Shown from its publication (a line may be for another day of the event)
            # to its last window's end, or for `NOTICE_TTL` where it gives none.
            start=self.published,
            end=max(e for e in (self.end, _notice_end(self)) if e is not None)
            if (self.end or self.published)
            else None,
            published=self.published,
        )


# A text notice with no window of its own is shown for this long after it was published.
NOTICE_TTL = {"mpd": timedelta(days=7), "alertdc": timedelta(hours=12)}


def _notice_end(advisory: Advisory) -> datetime | None:
    if advisory.published is None:
        return None
    return advisory.published + NOTICE_TTL.get(advisory.source, timedelta(days=1))


def _sentence(line: str) -> str:
    line = line.strip()
    return line if line.endswith((".", "!", "?", ":")) else f"{line}."


def _tidy(text: str) -> str:
    return " ".join(html.unescape(text).replace("\xa0", " ").split())


_MONTH_NAMES = {
    "jan": 1,
    "feb": 2,
    "mar": 3,
    "apr": 4,
    "may": 5,
    "jun": 6,
    "jul": 7,
    "aug": 8,
    "sep": 9,
    "oct": 10,
    "nov": 11,
    "dec": 12,
}
_DATE = re.compile(
    r"(?:(?:mon|tues|wednes|thurs|fri|satur|sun)day,?\s+)?"
    r"(?P<month>jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?"
    r"|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\.?\s+"
    r"(?P<day>\d{1,2})(?:st|nd|rd|th)?\b(?:,?\s+(?P<year>\d{4}))?",
    re.I,
)
_TIME = re.compile(
    r"\b(?:(?P<hour>\d{1,2})(?::(?P<minute>\d{2}))?\s*(?P<half>a\.?\s?m\b\.?|p\.?\s?m\b\.?)"
    r"|(?P<word>noon|midnight))",
    re.I,
)
# A first time that leaves its am or pm to the second ("between 4 and 9 p.m.", "6 - 9 pm"), read
# just before it: after a lead-in, so a street's number or a day of the month is not one.
_BARE_TIME = re.compile(
    r"(?:^|\b(?:from|between|of)|[,:;(])\s*(?P<hour>\d{1,2})(?::(?P<minute>\d{2}))?"
    r"\s*(?:-|\u2013|\u2014|\bto\b|\band\b|\buntil\b)\s*$",
    re.I,
)
_OPEN_END = re.compile(r"until further notice|until (?:the )?(?:scene|area|road) is clear", re.I)


# A date written without a year that falls more than this before the day it was posted is
# next year's: a notice posted on Dec 29 about "Friday, January 1" means the coming one, not
# the one gone (audit 2026-10-29: it was dated the year before, already over, and dropped).
ROLLOVER_DAYS = 60


def _dates(text: str, year: int, posted: date | None = None) -> list[date]:
    """The dates in `text`; one without a year takes `year`, or the next where it falls more
    than `ROLLOVER_DAYS` before `posted`."""
    out = []
    for match in _DATE.finditer(text):
        month = _MONTH_NAMES[match.group("month")[:3].lower()]
        day = int(match.group("day"))
        try:
            found = date(int(match.group("year") or year), month, day)
            if (
                not match.group("year")
                and posted is not None
                and found < posted - timedelta(days=ROLLOVER_DAYS)
            ):
                found = date(found.year + 1, month, day)
        except ValueError:
            continue
        out.append(found)
    return out


def _times(text: str) -> list[tuple[int, int]]:
    return [hm for hm, _span in _timed(text)]


def _timed(text: str) -> list[tuple[tuple[int, int], tuple[int, int]]]:
    """`_times`, each with where it stands in `text`."""
    out = []
    for match in _TIME.finditer(text):
        word = (match.group("word") or "").lower()
        if word:
            out.append(((12, 0) if word == "noon" else (0, 0), match.span()))
            continue
        hour, minute = int(match.group("hour")), int(match.group("minute") or 0)
        if not (1 <= hour <= 12 and 0 <= minute < 60):
            continue
        pm = match.group("half").lower().startswith("p")
        time_of = ((hour % 12) + (12 if pm else 0), minute)
        bare = _BARE_TIME.search(text[: match.start()])
        if bare and 1 <= int(bare.group("hour")) <= 12 and int(bare.group("minute") or 0) < 60:
            first = int(bare.group("hour")) % 12 + (12 if pm else 0), int(bare.group("minute") or 0)
            if first >= time_of:  # "11 to 2 pm" begins in the morning
                first = (first[0] + 12) % 24, first[1]
            out.append((first, bare.span("hour")))
        out.append((time_of, match.span()))
    return out


# A window said to hold each day or night of its days, not straight through them (hunt K6,
# 2026-11-08: "from Sat Nov 14 through Sun Nov 22, 9 pm to 5 am nightly" was read as one closure
# from the 14th at 9 pm to the 22nd at 5 am, and daytime rides were routed round an open street
# all week).
_DAILY = re.compile(
    r"\b(?:nightly|daily|each (?:day|night|evening|morning)|every (?:day|night|evening|morning)"
    r"|per (?:day|night))\b",
    re.I,
)


def _at(day: date, hm: tuple[int, int]) -> datetime:
    return datetime(day.year, day.month, day.day, hm[0], hm[1], tzinfo=ZONE).astimezone(UTC)


def _posted_day(published: datetime | None) -> date:
    """The day an advisory was posted, in DC: the year its dates without one are read in."""
    return (_local(published) if published else datetime.now(ZONE)).date()


def _local(moment: datetime) -> datetime:
    return moment.astimezone(ZONE)


@dataclass
class _Context:
    day: date | None = None
    start: datetime | None = None
    end: datetime | None = None
    windowed: bool = False
    parking: bool = False
    daily: tuple[int, int, int, int] | None = None


def _daily_hours(text: str, timed, spans) -> bool:
    """Whether the window in `text` holds each day of its days at its hours: it says so
    ("nightly", "daily", "each night"), or it gives two days and two times apart from each
    other ("Nov 14 through Nov 22, 9 pm to 5 am"), not each day with its own time ("Nov 14 at
    9 pm through Nov 17 at 5 am", "9 pm Friday, Nov 14 to 5 am Monday, Nov 17")."""
    if _DAILY.search(text):
        return True
    if len(timed) < 2 or len(spans) < 2:
        return False
    days = sorted(spans[:2])
    times = sorted(span for _hm, span in timed[:2])
    return days[1][1] <= times[0][0] or times[1][1] <= days[0][0]


def _window(text: str, context: _Context, posted: date) -> bool:
    """Read the dates and times in `text` into `context`; whether it held a time. A window
    that holds each day at its hours (`_daily_hours`) runs from its first day at the first
    time to its last day at the second (the morning after, for a nightly one), and keeps those
    hours in `context.daily`."""
    days = _dates(text, posted.year, posted)
    if len(days) >= 2 and days[1] < days[0] and not _DATE.search(text).group("year"):
        # Posted in January of a window begun in December: its first day is last year's.
        earlier = _dates(text, days[0].year - 1)
        if earlier and earlier[0] <= days[1]:
            days[0] = earlier[0]
    if days:
        context.day = days[0]
    timed = _timed(text)
    times = [hm for hm, _span in timed]
    if not times:
        if days:
            context.windowed = False
        return False
    if context.day is None:
        context.windowed = False
        return True
    start = _at(days[0] if days else context.day, times[0])
    end = None
    daily = None
    if len(times) >= 2 and not _OPEN_END.search(text):
        end_day = days[1] if len(days) >= 2 else (days[0] if days else context.day)
        spans = [m.span() for m in _DATE.finditer(text)]
        if end_day > (days[0] if days else context.day) and _daily_hours(text, timed, spans):
            daily = (*times[0], *times[1])
        end = _at(end_day, times[1])
        if end <= start or (daily is not None and times[1] <= times[0]):
            # A window past midnight ends the morning after; a nightly one's last night too.
            # The day is added to the local date, not to the UTC moment: on a night the
            # clocks change, 24 hours after "11 pm" is not "5 am" the next morning (hunt 2,
            # T7: March's "11 pm to 5 am" ended at 6 am, November's at 4 am, an hour early).
            end = _at(end_day + timedelta(days=1), times[1])
    context.start, context.end, context.windowed = start, end, True
    context.daily = daily
    return True


_QUADRANT = re.compile(r"\b(N\.?W|N\.?E|S\.?W|S\.?E)\.?$", re.I)
_DIRECTION = re.compile(
    r"^(?:(?:north|south|east|west)bound|inbound|outbound|both directions of|all lanes of"
    r"|the (?:north|south|east|west)bound lanes of)\s+",
    re.I,
)
_SEGMENT = re.compile(
    r"^(?P<street>[A-Za-z0-9][^:;]*?)\s*,?\s+(?:(?:is|are|will be)\s+(?:closed|blocked)"
    r"(?:\s+(?:in both directions|to (?:all |vehicular )?traffic))?\s+)?"
    r"(?:from|between)\s+(?P<a>[^;]+?)\s+(?:to|and|through)\s+(?P<b>[^;]+?)$",
    re.I,
)


def _clean_part(text: str) -> str:
    text = re.sub(r"\([^)]*\)", " ", text)
    text = re.sub(r"\s+", " ", text).strip(" ,.;-–•*")
    text = re.sub(r",\s*(N\.?W|N\.?E|S\.?W|S\.?E)\.?\b", r" \1", text, flags=re.I)
    return text.strip(" ,.")


def _quadrant(text: str) -> str | None:
    match = _QUADRANT.search(text.strip())
    return match.group(1).replace(".", "").upper() if match else None


def _tail_cut(text: str) -> str:
    """The segment's last street without what follows it in a sentence."""
    return re.split(
        r"\s+(?:due to|until|for|from \d|beginning|starting"
        r"|on (?:mon|tues|wednes|thurs|fri|satur|sun)day)\b"
        r"|[.;]\s|,\s+(?=\d{1,2}(?::\d{2})?\s*[ap]\.?m)",
        text,
        maxsplit=1,
        flags=re.I,
    )[0]


def parse_segment(line: str) -> tuple[str, str, str] | None:
    """(street, from, to) of "X from A to B" or "X between A and B", quadrants shared from
    the end of the line; None for anything else (a time window included)."""
    text = _tidy(line).strip(" •*-–")
    text = re.sub(r"^\d+\.\s+", "", text)
    # "X, NW" is one name; a lead-in ("The following street is closed: ", "Due to a
    # crash, ") is not part of it.
    text = re.sub(r",\s*(N\.?W|N\.?E|S\.?W|S\.?E)\b\.?", r" \1", text, flags=re.I)
    text = re.split(r":\s+", text)[-1]
    match = _SEGMENT.match(text)
    if match is None:
        return None
    street, a, b = match.group("street"), match.group("a"), _tail_cut(match.group("b"))
    street = _DIRECTION.sub("", _clean_part(street.split(",")[-1]))
    a, b = _clean_part(a), _clean_part(b)
    if not street or not a or not b:
        return None
    if _times(a) or _times(b) or _dates(a, 2000) or _dates(b, 2000):
        return None
    if max(len(street), len(a), len(b)) > 60 or not re.search(r"[A-Za-z]", street):
        return None
    shared = _quadrant(b) or _quadrant(street)
    if shared:
        street = street if _quadrant(street) else f"{street} {shared}"
        a = a if _quadrant(a) else f"{a} {shared}"
    return street, a, b if _quadrant(b) or not shared else f"{b} {shared}"


def read_lines(
    lines: Sequence[str], published: datetime | None, title: str = ""
) -> tuple[list[Segment], list[str], datetime | None, datetime | None]:
    """The segments of an advisory's lines, each under the window it was published
    under, and the lines with a segment that had no window or would not parse. Emergency
    No Parking lists are skipped: parking is not a closure to a bicycle."""
    context = _Context()
    posted = _posted_day(published)
    _window(title, context, posted)
    segments: list[Segment] = []
    unparsed: list[str] = []
    starts, ends = [], []
    for raw in lines:
        line = _tidy(raw)
        if not line:
            continue
        lowered = line.lower()
        found = parse_segment(line)
        if found is None:
            if "parking" in lowered:
                context.parking = True
                _window(line, context, posted)
                continue
            if re.search(r"clos|detour|blocked|restrict", lowered):
                context.parking = False
            had_time = _window(line, context, posted)
            if not had_time and re.search(r"\b(?:from|between)\b.+\b(?:to|and)\b", lowered):
                if re.search(
                    r"\b(?:street|st|avenue|ave|road|rd|drive|dr|place|pl|bridge|parkway|pkwy|boulevard|blvd|way|circle|court)\b",
                    lowered,
                ):
                    if not context.parking:
                        unparsed.append(line)
            continue
        if context.parking:
            continue
        # A window at the end of the line itself ("..., 4:30 am to 1:30 pm") is its own.
        own = _Context(day=context.day)
        if _times(line) and _window(line, own, posted) and own.windowed:
            start, end, windowed, daily = own.start, own.end, True, own.daily
        else:
            start, end, windowed = context.start, context.end, context.windowed
            daily = context.daily
        if not windowed or start is None:
            unparsed.append(line)
            continue
        street, a, b = found
        segments.append(Segment(street, a, b, start, end, line, daily))
        starts.append(start)
        ends.append(end)
    start = min(starts) if starts else None
    end = max(ends) if ends and all(e is not None for e in ends) else None
    return segments, unparsed, start, end


# --- MPD's releases -------------------------------------------------------------------

MPD_BASE = "https://mpdc.dc.gov"
TRAFFIC_ADVISORY = re.compile(r"traffic\s+advisory", re.I)


class _Links(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.links: list[tuple[str, str]] = []
        self._href: str | None = None
        self._text: list[str] = []

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            self._href = dict(attrs).get("href")
            self._text = []

    def handle_data(self, data):
        if self._href is not None:
            self._text.append(data)

    def handle_endtag(self, tag):
        if tag == "a" and self._href is not None:
            self.links.append((self._href, _tidy(" ".join(self._text))))
            self._href = None


def traffic_advisory_links(listing: str, base: str = MPD_BASE) -> list[tuple[str, str]]:
    """(title, url) of each "TRAFFIC ADVISORY" release in MPD's newsroom listing (HTML)
    or feed (RSS), newest first as listed. Every other release - crime ones first - is
    passed over on its title, and its page is never fetched."""
    found: list[tuple[str, str]] = []
    if listing.lstrip().startswith("<?xml") or "<rss" in listing[:500]:
        for item in _rss_items(listing):
            if TRAFFIC_ADVISORY.search(item["title"]) and item["link"]:
                found.append((item["title"], item["link"]))
    else:
        parser = _Links()
        parser.feed(listing)
        for href, text in parser.links:
            if href and TRAFFIC_ADVISORY.search(text):
                url = href if href.startswith("http") else f"{base.rstrip('/')}/{href.lstrip('/')}"
                found.append((text, url))
    seen: set[str] = set()
    out = []
    for title, url in found:
        if url.startswith(base) and url not in seen:
            seen.add(url)
            out.append((title, url))
    return out


_BLOCK_TAGS = frozenset(
    {
        "p",
        "li",
        "br",
        "div",
        "h1",
        "h2",
        "h3",
        "h4",
        "h5",
        "h6",
        "tr",
        "ul",
        "ol",
        "table",
        "section",
        "article",
    }
)


class _Text(HTMLParser):
    """A page's text as lines, block by block; its <title>, first <h1> and dates."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.lines: list[str] = []
        self._line: list[str] = []
        self._skip = 0
        self.h1: str | None = None
        self._in_h1 = False
        self._h1: list[str] = []
        self.published: str | None = None
        self._in_date = False

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        if tag in ("script", "style", "nav", "header", "footer", "noscript"):
            self._skip += 1
        if tag in _BLOCK_TAGS:
            self._flush()
        if tag == "h1" and self.h1 is None:
            self._in_h1 = True
        if tag == "meta" and attributes.get("property") in (
            "article:published_time",
            "og:updated_time",
        ):
            self.published = self.published or attributes.get("content")
        if "date-display-single" in (attributes.get("class") or "") or tag == "time":
            self._in_date = True
            if attributes.get("datetime"):
                self.published = self.published or attributes["datetime"]

    def handle_endtag(self, tag):
        if tag in ("script", "style", "nav", "header", "footer", "noscript") and self._skip:
            self._skip -= 1
        if tag in _BLOCK_TAGS:
            self._flush()
        if tag == "h1" and self._in_h1:
            self._in_h1 = False
            self.h1 = _tidy(" ".join(self._h1))
        if tag in ("span", "time"):
            self._in_date = False

    def handle_data(self, data):
        if self._skip:
            return
        self._line.append(data)
        if self._in_h1:
            self._h1.append(data)
        if self._in_date and self.published is None and _dates(data, 2000):
            self.published = _tidy(data)

    def _flush(self):
        text = _tidy(" ".join(self._line))
        if text:
            self.lines.append(text)
        self._line = []

    def close(self):
        super().close()
        self._flush()


def _published(text: str | None) -> datetime | None:
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
        return (parsed if parsed.tzinfo else parsed.replace(tzinfo=ZONE)).astimezone(UTC)
    except ValueError:
        pass
    days = _dates(text, datetime.now(ZONE).year)
    if days:
        return datetime(days[0].year, days[0].month, days[0].day, 12, tzinfo=ZONE).astimezone(UTC)
    return None


def parse_mpd_release(page: str, url: str, title: str | None = None) -> Advisory | None:
    """One MPD release page, read: None if it is not a traffic advisory (it is then not
    read further, nor kept)."""
    parser = _Text()
    parser.feed(page)
    parser.close()
    heading = title or parser.h1 or ""
    if not TRAFFIC_ADVISORY.search(heading):
        return None
    published = _published(parser.published)
    lines = mpd_release_body(parser.lines, parser.h1)
    segments, unparsed, start, end = read_lines(lines, published, heading)
    node = re.sub(r"[^A-Za-z0-9]+", "-", url.rsplit("/", 1)[-1]).strip("-") or "release"
    return Advisory(
        advisory_id=f"mpd-{node}",
        source="mpd",
        title=_title(heading),
        url=url,
        published=published,
        segments=segments,
        unparsed=unparsed,
        start=start,
        end=end,
    )


def mpd_release_body(lines: list[str], heading: str | None) -> list[str]:
    """An MPD release's body: the lines after its heading, up to the page's own footer lines."""
    if heading and heading in lines:
        lines = lines[lines.index(heading) + 1 :]
    stop = next(
        (
            i
            for i, line in enumerate(lines)
            if re.match(r"^(?:###|related content|share this)", line, re.I)
        ),
        len(lines),
    )
    return lines[:stop]


def _title(heading: str) -> str:
    heading = _tidy(heading)
    if heading.isupper():
        heading = heading.title()
    return heading[:160]


# --- AlertDC --------------------------------------------------------------------------

# An item is read only if it is about traffic or a road. These are checked first, on its
# title and categories; an item with any word of `NOT_TRAFFIC` is dropped whatever else
# it says, before its text is read further, and is never stored, logged or shown (but for a
# road closure, `alertdc_kind`, and a peaceful protest's, `is_peaceful_protest`).
TRAFFIC_WORDS = re.compile(
    r"\b(?:traffic|road(?:way)?s?\s+(?:closures?|closed|closing)|road closures?"
    r"|street\s+(?:closure|closed)"
    r"|lanes?\s+(?:closure|closed|blocked)|closed to traffic|bridge (?:opening|lift|closure)|detour"
    r"|ddot|closure)\b",
    re.I,
)
# Crime words: these, with "police activity" and barricades, mark an item that is not traffic.
CRIME_WORDS = (
    r"shoot\w*|stab\w*|robber\w*|homicide|murder|suspect\w*|missing|crime|burglar\w*"
    r"|assault\w*|lookout|armed|weapon\w*|gun\w*|shelter in place|arrest\w*|carjack\w*"
    r"|sexual|abduct\w*|amber alert|endangered|wanted"
)
NOT_TRAFFIC = re.compile(rf"\b(?:{CRIME_WORDS}|police activity|barricade\w*)\b", re.I)
TRAFFIC_CATEGORIES = re.compile(r"traffic|transport|road", re.I)


# A road closure for police activity (Stephen 2026-11-12, of a shooting's road closures at
# Logan Circle: "Police activity closures should generally be treated like tornadoes"; "Avoid
# those closures by a wide margin"). An item with a crime word is read only where its title
# says it closes a road; then only its closures are kept, under the plain words `POLICE_TITLE`,
# and nothing else it says is stored, logged or shown. A crime alert with no road closure in
# its title ("Crime Alert 1st District") is dropped unread, as before.
ROAD_CLOSURE_TITLE = re.compile(
    r"\b(?:road|street)\s+closures?\b|\bclosed to traffic\b|\b(?:road|street)s?\s+closed\b", re.I
)
POLICE_TITLE = "Police activity"
# How far round a police closure routes keep (our default, 2026-11-12, unmeasured: about
# 1,000 ft, two or three DC blocks, as police cordons often run past the streets listed).
POLICE_MARGIN_M = 305.0
# A closure at one junction for anything else (a crash, a fire): the junction itself.
CORNER_MARGIN_M = 30.0
# A police closure with no end of its own drops off this long after AlertDC posted it, unless
# a reopening update ends it sooner (our default, 2026-11-12, unmeasured).
POLICE_MAX_AGE = timedelta(hours=3)


# A protest's road closures (Stephen 2026-11-13: "Sometimes police activity closures are due
# to a protest (possibly the one we'd be riding on). That obviously needs a lot less caution
# than an active shooter"). An item that names a protest and no violence is an ordinary
# closure: its streets are avoided as listed, with no wide area round them. "Police activity"
# and "barricades" alone are not violence here, as AlertDC uses both of crowd control. Its
# updates are still matched as a police item's are, and with no end of its own it drops off
# after `POLICE_MAX_AGE`; with no closure that reads, it is dropped, as a police item is.
PROTEST_WORDS = re.compile(
    r"\b(?:protest\w*|demonstrat(?:ion|ions|ors?)|first amendment|rall(?:y|ies)|vigils?"
    r"|march(?:es|ers|ing)|(?-i:march)|sit-ins?|picket\w*)\b",
    re.I,
)
VIOLENCE_WORDS = re.compile(
    rf"\b(?:{CRIME_WORDS}|shots?|violen\w*|riot\w*|fight\w*|brawl\w*|clash\w*|kill\w*|dead"
    r"|death|fatal\w*|struck|hostage|standoff|tear gas|pepper|hit[- ]and[- ]run|unrest"
    r"|police[- ]involved|bomb\w*|explosi\w*|suspicious|injur\w*|(?<!cease-)fire)\b",
    re.I,
)


def is_peaceful_protest(*texts: str) -> bool:
    """Whether an AlertDC item names a protest and, anywhere in it, no violence."""
    return any(PROTEST_WORDS.search(t) for t in texts) and not any(
        VIOLENCE_WORDS.search(t) for t in texts
    )


def alertdc_kind(title: str, categories: Sequence[str]) -> str | None:
    """ "traffic" for a traffic or road item (`is_traffic`), "police" for a road closure whose
    title also has a crime word (read for its closures only), None for anything else."""
    if is_traffic(title, categories):
        return "traffic"
    crime = NOT_TRAFFIC.search(title) or any(NOT_TRAFFIC.search(c) for c in categories)
    if crime and (ROAD_CLOSURE_TITLE.search(title) or _REOPENED.search(title)):
        return "police"
    return None


def is_traffic(title: str, categories: Sequence[str]) -> bool:
    """Whether an AlertDC item is a traffic or road item: a traffic category, or a
    traffic word in its title; never one with a crime word."""
    if NOT_TRAFFIC.search(title) or any(NOT_TRAFFIC.search(c) for c in categories):
        return False
    if categories and any(TRAFFIC_CATEGORIES.search(c) for c in categories):
        return True
    if categories:
        return False
    return bool(TRAFFIC_WORDS.search(title))


def _rss_items(text: str) -> list[dict]:
    try:
        root = ElementTree.fromstring(text.encode("utf-8") if isinstance(text, str) else text)
    except ElementTree.ParseError as error:
        raise ValueError("not an RSS feed") from error
    items = []
    for item in root.iter("item"):
        items.append(
            {
                "title": _tidy(item.findtext("title") or ""),
                "link": (item.findtext("link") or "").strip(),
                "guid": (item.findtext("guid") or "").strip(),
                "description": item.findtext("description") or "",
                "pubDate": (item.findtext("pubDate") or "").strip(),
                "categories": [_tidy(c.text or "") for c in item.findall("category")],
            }
        )
    return items


# AlertDC's public list (trainingtrack.hsema.dc.gov/NRss/RssFeed/AlertDCList) is an HTML
# table, not RSS (checked 2026-11-01): one row an alert, its local date and time ("11/1/2026
# 5:56 AM"), the title linking to /NRss/RssFeed/AlertDetails/<id>, then the alert's text.
ALERTDC_BASE = "https://trainingtrack.hsema.dc.gov/"
_ROW = re.compile(r"<tr\b[^>]*>(.*?)</tr>", re.I | re.S)
_CELL = re.compile(r"<td\b[^>]*>(.*?)</td>", re.I | re.S)
_LINK = re.compile(r"<a\b[^>]*href=\"(?P<href>[^\"]+)\"[^>]*>(?P<title>.*?)</a>", re.I | re.S)
_TAG = re.compile(r"<[^>]+>")


def _list_items(text: str) -> list[dict]:
    """AlertDC's HTML list as the same items `_rss_items` gives; no categories."""
    items = []
    for row in _ROW.findall(text):
        cells = _CELL.findall(row)
        link = _LINK.search(row)
        if len(cells) < 2 or link is None:
            continue
        try:
            published = datetime.strptime(_tidy(_TAG.sub(" ", cells[0])), "%m/%d/%Y %I:%M %p")
        except ValueError:
            published = None
        href = html.unescape(link.group("href"))
        body = _LINK.sub(" ", cells[1])
        items.append(
            {
                "title": _tidy(_TAG.sub(" ", link.group("title"))),
                "link": urljoin(ALERTDC_BASE, href),
                "guid": href.rstrip("/").rsplit("/", 1)[-1],
                "description": "".join(f"<p>{html.escape(line)}</p>" for line in _list_lines(body)),
                "published": published,
                "categories": [],
            }
        )
    older: datetime | None = None
    for item in reversed(items):  # oldest first, as `_list_time` needs
        if item["published"] is not None:
            item["published"] = older = _list_time(item["published"], older)
    # No rows is a quiet day only on a page that still looks like the list; links to alerts
    # that were not read, or no table at all, mean the page changed shape.
    if not items and ("AlertDetails" in text or "<table" not in text.lower()):
        raise ValueError("not an AlertDC list")
    return items


def _list_time(local: datetime, older: datetime | None) -> datetime:
    """A row's local time in UTC. In the hour the clocks go back (1:00 to 2:00 AM twice),
    the reading that keeps the list in order is taken: the earliest at or after the row
    below it (the list is newest first)."""
    readings = sorted({local.replace(tzinfo=ZONE, fold=f).astimezone(UTC) for f in (0, 1)})
    if older is not None:
        for reading in readings:
            if reading >= older:
                return reading
    return readings[0]


def _list_lines(body: str) -> list[str]:
    """An alert's text as lines: AlertDC breaks lines with "&#xA;" and starts list lines
    with a bullet ("&#x2022;"), so "the following road closures:" is one line a block."""
    text = re.sub(r"\[AlertDC\]", " ", html.unescape(_TAG.sub(" ", body)), flags=re.I)
    lines = (_tidy(line).strip(" \u2022*-") for line in re.split(r"[\n\u2022]", text))
    return [line for line in lines if line]


def _alertdc_items(text: str) -> list[dict]:
    """The items of AlertDC's RSS feed or of its HTML list, whichever was sent."""
    head = text.lstrip()[:500].lower()
    if head.startswith("<?xml") or "<rss" in head:
        items = _rss_items(text)
        for item in items:
            try:
                item["published"] = parsedate_to_datetime(item["pubDate"]).astimezone(UTC)
            except (TypeError, ValueError):
                item["published"] = None
        return items
    return _list_items(text)


# AlertDC's own wording: "MPD reports the 2700 block of Naylor Road, SE, between Alabama
# Avenue and Marion Barry Avenue is closed ...", turned into "X between A and B"; a bulleted
# line ("4800 block of Connecticut Avenue, NW, between Ellicott and Cumberland Streets")
# under "the following road closures:" is one too.
_ALERT_BLOCK = re.compile(
    r"^(?:MPD reports\s+(?:that\s+)?)?(?:the\s+)?(?P<block>\d+\s+block\s+of\s+)?"
    r"(?P<street>[A-Za-z0-9].*?)\s*,?\s+between\s+(?P<a>.+?)\s+and\s+(?P<b>.+?)"
    r"(?P<closed>\s+(?:(?:is|are)\s+(?:now\s+|still\s+)?|remains?\s+)(?:closed|blocked)\b.*|\s*$)",
    re.I,
)
# "... and the 2700 block of Naylor Road, SE, between A and B has reopened to traffic."
_REOPENED_BLOCK = re.compile(
    r"\b\d+\s+block\s+of\s+(?P<street>[A-Za-z0-9].*?)\s*,?\s+between\s+(?P<a>.+?)\s+and\s+"
    r"(?P<b>.+?)\s+(?:has|have|is|are)\s+(?:been\s+|now\s+)?re-?opened\b",
    re.I,
)
# "between Ellicott and Cumberland Streets": the plural names both cross streets.
_PLURAL_TYPE = re.compile(r"\s(Street|Avenue|Road|Place|Drive|Court|Terrace)s\b", re.I)
# A sentence saying a road is open; never read as a closure.
_REOPENED = re.compile(r"\bre-?opened\b|\b(?:remains?|is|are)\s+(?:now\s+)?open\b", re.I)
_UPDATE_PREFIX = re.compile(r"^(?:\[AlertDC\]\s*)?(?:(?:final\s+)?update\s*:\s*)?", re.I)


def _incident(title: str) -> str:
    """An item's title without AlertDC's tag, "Update:"/"Final Update:" and plurals, so
    an update and the alert it follows share one key."""
    key = _UPDATE_PREFIX.sub("", _tidy(title)).lower()
    return re.sub(r"\b(closure|crash)e?s\b", r"\1", key)


def _between(street: str, a: str, b: str) -> tuple[str, str, str] | None:
    """(street, from, to) of AlertDC's "street between a and b"."""
    b = _tail_cut(b).rstrip(" .")
    plural = _PLURAL_TYPE.search(b)
    if plural and not _PLURAL_TYPE.search(a) and " " not in a.strip():
        a, b = f"{a} {plural.group(1)}", _PLURAL_TYPE.sub(r" \1", b)
    return parse_segment(f"{street} between {a} and {b}")


def _closed_segment(sentence: str) -> tuple[str, str, str] | None:
    """(street, from, to) a sentence closes; None for a road said to be open."""
    text = _tidy(sentence)
    if _REOPENED.search(text):
        return None
    block = _ALERT_BLOCK.match(text)
    if block and (block.group("block") or block.group("closed").strip()):
        if re.search(r"\blanes?\s+(?:of|on)\b", block.group("street"), re.I):
            return None  # a lane closed leaves the road open
        return _between(block.group("street"), block.group("a"), block.group("b"))
    return parse_segment(sentence)


def _strip_tags(text: str) -> list[str]:
    parser = _Text()
    parser.feed(text)
    parser.close()
    return parser.lines


# AlertDC items older than this, with no end of their own, are past (a crash's closure).
ALERTDC_MAX_AGE = timedelta(hours=12)


def parse_alertdc(feed: str, now: datetime) -> list[Advisory]:
    """AlertDC's traffic and road items as advisories; every other item dropped unread.
    `feed` is the RSS feed or the HTML list (`_alertdc_items`). A sentence saying a road
    has reopened is never a closure; an item that only says so (no closure of its own)
    ends the same stretch in the earlier items of its incident, or, naming no stretch,
    the whole incident."""
    read = []
    for item in _alertdc_items(feed):
        kind = alertdc_kind(item["title"], item["categories"])
        if kind is None:
            continue
        # Police wording: matched to its updates by place, dropped with no closure that
        # reads, and ended after POLICE_MAX_AGE, whether or not it is a peaceful protest.
        wording = kind == "police" or bool(NOT_TRAFFIC.search(item["description"]))
        # A police item whose title says only that roads reopened is read for that alone.
        reopen_only = wording and not ROAD_CLOSURE_TITLE.search(item["title"])
        if reopen_only and not _REOPENED.search(item["title"]):
            continue  # a crime word in the text of an item that closes no road: dropped
        item["police_wording"] = wording
        # A peaceful protest's closures are ordinary closures, with no wide area.
        item["police"] = wording and not is_peaceful_protest(
            item["title"], item["description"], *item["categories"]
        )
        lines = _strip_tags(item["description"]) or [item["title"]]
        sentences = [s for line in lines for s in re.split(r"(?<=[.!?])\s+", line) if s]
        # A "Final Update" never closes anything; nor do the bulleted lines under a
        # "the following road closures have reopened:" lead-in. Those stretches reopen.
        final = bool(re.search(r"\bfinal\s+update\b", item["title"], re.I))
        closes, reopened, under_open, under_closed = [], set(), False, False
        for sentence in sentences:
            text = _tidy(sentence)
            if text.endswith(":"):
                under_open = bool(_REOPENED.search(text))
                # "the following road closures:", never "signals are out at the following
                # intersections:" (review of #1175: an open junction read as closed).
                under_closed = not under_open and bool(_CLOSURE_LEAD.search(text))
            m = _REOPENED_BLOCK.search(text)
            if m:
                stretch = _between(m.group("street"), m.group("a"), m.group("b"))
                if stretch:
                    reopened.add(stretch)
                continue
            stretch = _closed_segment(sentence)
            if stretch is None:
                corner = _closed_corner(sentence)
                if corner is None:
                    continue
                if (final and not _still_closed(text)) or under_open:
                    reopened.add(corner)
                elif under_closed or re.search(r"\bclosed\b", text, re.I):
                    closes.append((sentence, corner))
                continue
            block = _ALERT_BLOCK.match(text)
            bullet = block is not None and not block.group("closed").strip()
            still = re.search(r"\b(?:is|are|remains?)\s+(?:now\s+|still\s+)?closed\b", text, re.I)
            if (final and not still) or (under_open and bullet):
                reopened.add(stretch)
            else:
                closes.append((sentence, stretch))
        if reopen_only:
            closes = []
        says_open = final or reopen_only or any(_REOPENED.search(s) for s in sentences)
        read.append((item, sentences, closes, says_open and not closes, reopened))
    # An item that names stretches reopened ends them in the earlier items of its incident
    # (a partial update keeps its own closures); one that only says the road is open, naming
    # none, ends the whole incident.
    reopenings = [
        (_incident_of(item), item["published"], stretches)
        for item, _s, _c, reopening, stretches in read
        if reopening or stretches
    ]
    advisories = []
    for item, sentences, closes, reopening, _stretches in read:
        if reopening:
            continue
        published, key = item["published"], _incident_of(item)
        ended: set | None = set()
        for other, when, stretches in reopenings:
            if other != key or (published and when and when < published):
                continue
            if not stretches:
                ended = None
                break
            ended |= stretches
        if ended is None:
            continue
        kept = [(s, f) for s, f in closes if f not in ended]
        if closes and not kept:
            continue
        police, wording = item["police"], item["police_wording"]
        segments = [
            Segment(*f, published, _alert_end(s, published), s) for s, f in kept if len(f) == 3
        ]
        corners = [Corner(f[0], f[1], s) for s, f in kept if len(f) == 2]
        if wording and not (segments or corners):
            continue  # a police item with no closure that reads: nothing of it is kept
        unparsed = [] if (segments or corners or wording) else (sentences[:4] or [item["title"]])
        ends = [s.end for s in segments]
        end = max(ends) if ends and all(e is not None for e in ends) and not corners else None
        if wording and end is None and published is not None:
            end = published + POLICE_MAX_AGE
        if published is not None and end is None and now - published > ALERTDC_MAX_AGE:
            continue
        if end is not None and end <= now:
            continue
        guid = item["guid"] or item["link"] or item["title"]
        advisories.append(
            Advisory(
                advisory_id="alertdc-" + re.sub(r"[^A-Za-z0-9]+", "-", guid)[-60:].strip("-"),
                source="alertdc",
                title=POLICE_TITLE if police else _title(item["title"]),
                # Not the police alert's own page, which carries what happened: the card links
                # AlertDC itself (`workzones.SOURCE_LINKS`).
                url=None if police else (item["link"] or None),
                published=published,
                segments=segments,
                unparsed=unparsed,
                start=published,
                end=end,
                corners=corners,
                police=police,
            )
        )
    return advisories


# A lead-in naming closures: "MPD reports the following road closures:".
_CLOSURE_LEAD = re.compile(r"\b(?:closures?|closed|closing|blocked)\b", re.I)


def _incident_of(item: Mapping) -> str:
    """The key an item shares with its updates (`_incident`). A police item's updates are
    titled each their own way ("Road Closures / Police Activity (15th and P Streets, NW)",
    "Update: Police Activity (15th and P Streets, NW) - Roads Reopened"), so theirs is the
    place in the title's brackets."""
    if item.get("police_wording", item.get("police")):
        places = re.findall(r"\(([^()]*)\)", item["title"])
        if places:
            return "police|" + _tidy(places[-1]).lower()
    return _incident(item["title"])


def _still_closed(text: str) -> bool:
    return bool(re.search(r"\b(?:is|are|remains?)\s+(?:now\s+|still\s+)?closed\b", text, re.I))


# AlertDC's closures at one junction, a bulleted line each: "15th and P Street NW
# (Eastbound)", "14th Street and P Street, NW", "the intersection of 15th and Q Streets NW",
# "14th St & P St NW".
_CORNER = re.compile(
    r"^(?:the\s+)?(?:intersection\s+of\s+)?(?P<a>[A-Za-z0-9][A-Za-z0-9 .'-]*?)\s+(?:and|&)\s+"
    r"(?P<b>[A-Za-z0-9][A-Za-z0-9 .'-]*?)(?:\s*,?\s*(?P<quad>N\.?W|N\.?E|S\.?W|S\.?E)\.?)?"
    r"(?:\s*\((?:north|south|east|west)bound\))?(?:\s+(?:is|are)\s+(?:now\s+)?closed\b.*)?\.?$",
    re.I,
)
_STREET_TYPE = re.compile(
    r"\b(Street|St|Avenue|Ave|Road|Rd|Place|Pl|Drive|Dr|Court|Ct|Terrace|Ter|Boulevard|Blvd"
    r"|Parkway|Pkwy|Circle|Way|Lane|Ln)s?\.?$",
    re.I,
)


def parse_corner(line: str) -> tuple[str, str] | None:
    """(street, cross street) of a junction closure ("15th and P Street NW (Eastbound)" is
    ("15th Street NW", "P Street NW")); None for anything else. A bare first name takes the
    second's street type ("15th and P Streets"); the quadrant is shared."""
    text = _tidy(line).strip(" •*-–")
    text = re.split(r":\s+", text)[-1]
    if _times(text) or _dates(text, 2000) or re.search(r"\b(?:between|from)\b", text, re.I):
        return None
    match = _CORNER.match(text)
    if match is None:
        return None
    a, b = match.group("a").strip(" ,."), match.group("b").strip(" ,.")
    quad = (match.group("quad") or "").replace(".", "").upper()
    if not quad:
        quad = _quadrant(b) or ""
        b = _QUADRANT.sub("", b).strip(" ,") if quad else b
    if max(len(a), len(b)) > 40 or not a or not b:
        return None
    # Each a name: every word capitalised or a number ("Martin Luther King Jr Avenue",
    # "15th"), never a sentence ("There is a crash at Georgia Avenue").
    if not all(re.match(r"[A-Z0-9]", w) for w in f"{a} {b}".split()):
        return None
    kind = _STREET_TYPE.search(b)
    if kind is None:
        return None  # "Smith and Jones": not a junction we can tell
    if _STREET_TYPE.search(a) is None:
        a = f"{a} {kind.group(1)}"
    b = re.sub(r"\b(Street|Avenue|Road|Place|Drive|Court|Terrace)s\b", r"\1", b, flags=re.I)
    if quad:
        a, b = f"{a} {quad}", f"{b} {quad}"
    return a, b


def _closed_corner(sentence: str) -> tuple[str, str] | None:
    """(street, cross street) a sentence closes at one junction; None for an open road."""
    text = _tidy(sentence)
    if _REOPENED.search(text) or re.search(r"\blanes?\b", text, re.I):
        return None
    return parse_corner(text)


def area_ring(
    points: Sequence[Sequence[float]], margin_m: float
) -> tuple[tuple[float, float], ...] | None:
    """The outline round `points` at `margin_m` (`workzones.area_ring`)."""
    return wz.area_ring(points, margin_m)


def _short(name: str) -> str:
    """ "15th Street NW" as "15th St NW" for a closure's title."""
    for long, short in (("Street", "St"), ("Avenue", "Ave"), ("Road", "Rd"), ("Place", "Pl")):
        name = re.sub(rf"\b{long}\b", short, name)
    return name


def corner_title(corner: Corner) -> str:
    """ "15th St & P St NW": the quadrant said once, at the end."""
    a, b = _short(corner.a), _short(corner.b)
    quad = _quadrant(a)
    if quad and _quadrant(b) == quad:
        a = _QUADRANT.sub("", a).strip()
    return f"{a} & {b}"


def area_zone(
    advisory: Advisory,
    index: int,
    points: Sequence[Sequence[float]],
    margin_m: float,
    near: str,
) -> wz.Zone | None:
    """An advisory's closed corners or blocks (`points`) as one area closure `margin_m` round
    them. `near` names where, in plain words: "15th St & P St NW". A police closure says only
    "Police activity: streets closed near ..." (never what happened) and closes the way on
    foot too, as a cordon does."""
    ring = area_ring(points, margin_m)
    if ring is None:
        return None
    if advisory.police:
        title = f"{POLICE_TITLE}: streets closed near {near}"
    else:
        title = f"{near} closed"
    return wz.Zone(
        zone_id=f"{advisory.advisory_id}-area{index}",
        source=advisory.source,
        kind=wz.CLOSED,
        penalty_s=0.0,
        line=ring,
        road=near,
        description=POLICE_TITLE if advisory.police else advisory.title,
        start=advisory.start,
        end=advisory.end,
        reason=f"closed ({wz.SOURCES[advisory.source]})",
        title=title,
        url=advisory.url,
        published=advisory.published,
        on_foot=True if advisory.police else None,
        margin_m=margin_m,
        core=tuple((float(p[0]), float(p[1])) for p in points) if margin_m > wz.CORE_M else (),
    )


def _alert_end(sentence: str, published: datetime | None) -> datetime | None:
    """The end an AlertDC sentence gives ("until 6 pm"), on the day it was published."""
    if published is None or _OPEN_END.search(sentence):
        return None
    match = re.search(r"\buntil\b(.*)", sentence, re.I)
    if not match:
        return None
    times = _times(match.group(1))
    if not times:
        return None
    local = _local(published)
    days = _dates(match.group(1), local.year, local.date())
    day = days[0] if days else local.date()
    end = _at(day, times[0])
    if end <= published:
        # The next local day at that time, not 24 hours on, which is an hour off on the
        # night the clocks change (hunt 2, T7).
        end = _at(day + timedelta(days=1), times[0])
    return end


# --- Placing a segment on the map -------------------------------------------------------

_WORDS = {
    "st": "street",
    "str": "street",
    "ave": "avenue",
    "av": "avenue",
    "rd": "road",
    "dr": "drive",
    "blvd": "boulevard",
    "pl": "place",
    "ct": "court",
    "ter": "terrace",
    "terr": "terrace",
    "pkwy": "parkway",
    "pky": "parkway",
    "hwy": "highway",
    "sq": "square",
    "cir": "circle",
    "ln": "lane",
    "br": "bridge",
    "brg": "bridge",
    "expy": "expressway",
    "fwy": "freeway",
    "mem": "memorial",
    "nw": "northwest",
    "ne": "northeast",
    "sw": "southwest",
    "se": "southeast",
    "n": "north",
    "s": "south",
    "e": "east",
    "w": "west",
}
QUADRANT_WORDS = frozenset({"northwest", "northeast", "southwest", "southeast"})


def street_key(name: str, quadrant: bool = True) -> str:
    """A street's name as two sources must share it: "Constitution Ave., NW" and
    "Constitution Avenue Northwest" are both "constitution avenue northwest". A lone
    letter street ("E St") keeps its letter; a leading "St" is a saint. Without
    `quadrant`, the District's quadrant is left off."""
    tokens = re.findall(r"[a-z0-9]+", name.lower().replace("&", " and "))
    out = []
    for i, token in enumerate(tokens):
        if token == "st" and i == 0 and len(tokens) > 1:
            out.append("saint")
        elif (
            token in ("n", "s", "e", "w")
            and i + 1 < len(tokens)
            and tokens[i + 1]
            in (
                "st",
                "street",
            )
        ):
            out.append(token)  # E Street
        else:
            out.append(_WORDS.get(token, token))
    if not quadrant:
        out = [t for t in out if t not in QUADRANT_WORDS]
    return " ".join(out)


def names_match(found: str, wanted: str) -> bool:
    """Whether a way's name is the wanted street: the same, or the same but for a
    quadrant one of them leaves out."""
    a, b = street_key(found), street_key(wanted)
    if a == b:
        return True
    a_quadrant = set(a.split()) & QUADRANT_WORDS
    b_quadrant = set(b.split()) & QUADRANT_WORDS
    if a_quadrant and b_quadrant and a_quadrant != b_quadrant:
        return False
    return street_key(found, quadrant=False) == street_key(wanted, quadrant=False)


def meeting_points(
    lines: Iterable[Sequence[Sequence[float]]], others: Iterable[Sequence[Sequence[float]]]
) -> list[tuple[float, float]]:
    """Where any of `lines` meets any of `others` (a shared vertex, or a crossing), as
    (lon, lat), one a junction (points within 15 m are one)."""
    others = [o for o in others if len(o) >= 2]
    found: list[tuple[float, float]] = []
    for line in lines:
        if len(line) < 2:
            continue
        lat0 = line[0][1]
        xy = [_xy(p[0], p[1], lat0) for p in line]
        for other in others:
            for at in _crossings(xy, [_xy(p[0], p[1], lat0) for p in other]):
                x, y = _point_at(xy, at)
                point = wz._lonlat(x, y, lat0)
                if all(_metres(point, f) > 15.0 for f in found):
                    found.append(point)
    return found


def _metres(a: Sequence[float], b: Sequence[float]) -> float:
    lat0 = (a[1] + b[1]) / 2
    return math.dist(_xy(a[0], a[1], lat0), _xy(b[0], b[1], lat0))


# A closed stretch between two cross streets is at least this long and at most this.
MIN_SEGMENT_M = 30.0
MAX_SEGMENT_M = 5_000.0


def pick_ends(
    starts: Sequence[Sequence[float]], ends: Sequence[Sequence[float]]
) -> tuple[tuple[float, float], tuple[float, float]] | None:
    """The nearest pair of a junction with the first cross street and one with the second,
    within `MIN_SEGMENT_M` to `MAX_SEGMENT_M` of each other; None where there is none."""
    best = None
    for a in starts:
        for b in ends:
            d = _metres(a, b)
            if MIN_SEGMENT_M <= d <= MAX_SEGMENT_M and (best is None or d < best[0]):
                best = (d, (float(a[0]), float(a[1])), (float(b[0]), float(b[1])))
    return None if best is None else (best[1], best[2])


# --- The segments as zones ------------------------------------------------------------


def segment_zone(advisory: Advisory, index: int, segment: Segment, line) -> wz.Zone:
    """A placed segment as a closure."""
    name = wz.SOURCES[advisory.source]
    return wz.Zone(
        zone_id=f"{advisory.advisory_id}-{index}",
        source=advisory.source,
        kind=wz.CLOSED,
        penalty_s=0.0,
        line=tuple((float(p[0]), float(p[1])) for p in line),
        road=segment.street,
        description=advisory.title,
        start=segment.start,
        end=segment.end,
        daily=segment.daily,
        reason=f"closed ({name})",
        title=f"{segment.street} closed, {segment.from_street} to {segment.to_street}",
        url=advisory.url,
        published=advisory.published,
    )


# --- NPS alerts -----------------------------------------------------------------------

NPS_PARKS = ("rocr", "nama", "gwmp", "choh", "anac")
# A link's host: dotted names of letters, digits and hyphens, nothing else (no port, no
# second scheme).
_HOST = re.compile(r"(?:[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.)+[a-z]{2,}")


def web_link(url: str) -> bool:
    """An https link a rider can open: a real host, and no second address run into it. An NPS
    alert once linked "https://www.nps.govhttos://www.nps.gov/rocr" (a typo'd link pasted after
    the site's own address); such a link is dropped for the park's page, never repaired."""
    try:
        parts = urlsplit(url)
    except ValueError:
        return False
    host = parts.netloc.lower()
    return (
        parts.scheme == "https"
        and _HOST.fullmatch(host) is not None
        and "://" not in url[len("https://") :]
    )


# The alert categories that can close the way (NPS: Danger, Caution, Information, Park
# Closure); "Information" is left out.
NPS_CATEGORIES = frozenset({"park closure", "danger", "caution"})


def parse_nps(document: Mapping) -> list[Notice]:
    """The NPS API's alerts for the parks in `NPS_PARKS`, as park-level notices."""
    data = document.get("data")
    if not isinstance(data, list):
        raise ValueError("not an NPS alerts answer: no data")
    notices = []
    for alert in data:
        if not isinstance(alert, Mapping):
            continue
        category = _tidy(str(alert.get("category") or ""))
        park = str(alert.get("parkCode") or "").strip().lower()
        if category.lower() not in NPS_CATEGORIES or park not in PARKS:
            continue
        title = _tidy(str(alert.get("title") or ""))
        if not title or alert.get("id") in (None, ""):
            continue
        text = " ".join(_strip_tags(str(alert.get("description") or "")))[:400]
        url = str(alert.get("url") or "").strip() or PARKS[park].url
        notices.append(
            Notice(
                notice_id=f"nps-{alert['id']}",
                source="nps",
                title=title[:160],
                text=text,
                url=url if web_link(url) else PARKS[park].url,
                area=park,
                published=_published(str(alert.get("lastIndexedDate") or "") or None),
                category=category,
            )
        )
    return notices


__all__ = [
    "AREAS",
    "area_of",
    "Advisory",
    "Notice",
    "PARKS",
    "Permit",
    "Segment",
    "block_of",
    "is_traffic",
    "mpd_release_body",
    "notices_along",
    "parse_alertdc",
    "parse_mpd_release",
    "parse_nps",
    "parse_permits",
    "parse_segment",
    "permit_zone",
    "read_lines",
    "segment_zone",
    "traffic_advisory_links",
]
