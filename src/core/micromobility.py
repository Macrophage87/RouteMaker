"""Bikeshare docks and free e-bikes on the map (v0.7.0, "Bikeshare docks on the map").

The owner, 2026-10-13 17:29 UTC: "If someone is on a bikeshare mode, show bikeshare docks (and
free ebikes) on the map. The docks should show with emojis a bike for regular, some sort of
electric symbol for ebike, and the number of empty slots." Then 17:58 UTC: "Allow the other ebike
services to also show up on the map, but only show cabi by default", and 17:59 UTC: "Make them
show up with a similar color perhaps on the map".

GET /api/bikeshare/docks answers for the rider's map view only: the docks and free e-bikes inside
a bounded box (`MAX_SPAN_LON`, `MAX_SPAN_LAT`), at most `MAX_DOCKS` and `MAX_FREE_BIKES` of each,
read from each operator's one shared live copy (`core.gbfs`), and kept nowhere. That is a live
view for the map, not the data handed on as a dataset (the Capital Bikeshare Data License
Agreement forbids hosting or distributing the data as a stand-alone dataset; docs/SOURCES.md).
A free bike's id is never passed on, and its position is rounded to about 36 ft (11 m).

Zoomed out, GET /api/bikeshare/systems answers with one line per system in the view instead
(Stephen, 2026-12-27: "show the bikeshare's name, with the number of stations and bikes"):
`system_in`, its totals now.

The operators (`OPERATORS`), all with Capital Bikeshare's defaults (one Layers switch shows them
all): Capital Bikeshare; from v0.45.0 Pittsburgh's POGOH; from v0.53.0 the public docked systems
with no feed we may use, whose docks are places without counts: Richmond's from OpenStreetMap,
seven smaller ones from the Bureau of Transportation Statistics (scripts/build_bikeshare_docks.py;
those left out, and why, are in docs/SOURCES.md), and Philadelphia's Indego, with a live feed;
from v0.56.0 New York's, upstate's and New England's (Stephen, 2026-12-31: "Has bikeshare and
transit been built for these new areas? If not, do so."). One whose feed needs a key is its docks
without counts until the deployment has it (`feed_url`; "The key might take some time, put the dock
locations on as a fallback until they do.").

Routing uses the one local to the trip (`routing_for`; v0.53.0, Stephen, 2026-12-27: "It shouldn't
be hard to tell which bikeshare to use, they are separated by at least a hundred miles"). Each has
an `area` and is asked only for a view or a trip there, so one in DC alone never contacts POGOH. Two
areas may overlap (Harrisburg's and Hershey's): there it is the one with the nearest dock. A ride
takes and returns its bike in one system. A system is left out of routing, the ride types and the
map while it is closed for its season (`closed_months`) and where its area is not on this
deployment's map (`offered`). A trip that starts in the area of one closed for its season, and of no
open one, is told so (`closed_here`), never sent to the next city's docks.
Lime and Veo were left out (the owner, 2026-10-15): Lime's feed is internal-only and Veo
publishes no data terms, so neither has terms that allow display (docs/SOURCES.md). Another
operator is added only once its licence has been read, confirmed by the owner and recorded in
docs/SOURCES.md, with `licensed` set here (tests/test_micromobility.py holds every licensed
operator to a section of docs/SOURCES.md); a listed operator that is not licensed is never
contacted. Each operator has a colour near its own and an initial, so colour is never the only
cue; no logos.
"""

from __future__ import annotations

import logging
import re
import threading
import urllib.parse
from dataclasses import dataclass, replace
from datetime import date
from functools import lru_cache
from pathlib import Path

from django.conf import settings
from django.utils import timezone

from routemaker import coverage, ridetime
from routemaker.geo import Point, haversine

from . import gbfs, presets

logger = logging.getLogger(__name__)

# The largest view answered, in degrees: about 13 by 14 miles (21 by 22 km) at DC's
# latitude, the map at about zoom 11 on a large screen. The map asks from zoom 12 in.
MAX_SPAN_LON = 0.25
MAX_SPAN_LAT = 0.2
# More than the densest view has: 2,167 of Citi Bike's 2,520 docks (2027-01-01).
MAX_DOCKS = 3000
MAX_FREE_BIKES = 500
# A free bike's position, rounded: 4 decimals is about 36 ft (11 m).
FREE_BIKE_DECIMALS = 4


@dataclass(frozen=True)
class Operator:
    id: str
    name: str
    # The map marker's letter and colour (white letter on it; contrast checked in the front end).
    initial: str
    colour: str
    # The operator's GBFS discovery feed and the hosts its feeds are on; None until known.
    discovery_url: str | None
    hosts: frozenset[str]
    # The feed's licence read, confirmed by the owner and recorded in docs/SOURCES.md.
    licensed: bool
    on_by_default: bool
    # Docked (stations) as well as free bikes.
    docked: bool
    credit: str
    # Where its docks are (west, south, east, north, with room to grow): a view or a trip outside
    # it is not asked of its feed, and a station outside it is not a dock.
    area: tuple[float, float, float, float]
    # Its docks in a file of the repository (`GEODATA`), for an operator with no feed we may use:
    # places only, no counts.
    docks_file: str | None = None
    ebike_page: str | None = None
    # Its own rules let an e-bike end outside a dock, locked to a public bike rack. Read on each
    # one's site (docs/SOURCES.md), never inferred from its feed; False until read.
    outside_docks: bool = False
    # The kinds of bike it has, from its own or its city's page (docs/SOURCES.md). Both until known.
    bikes: frozenset[str] = gbfs.BOTH_BIKES
    # The months it is off the street (1 to 12). Each is our default, unmeasured: none of these
    # systems publishes its dates (docs/SOURCES.md says what each rests on).
    closed_months: frozenset[int] = frozenset()
    # Its feed's clock runs behind, so its stations' reports are timed by the feed's own.
    slow_clock: bool = False

    @property
    def counts(self) -> bool:
        """Whether we have its counts of bikes and free docks."""
        return self.docks_file is None or feed_url(self) is not None

    @property
    def system(self) -> gbfs.System:
        return gbfs.System(
            name=self.name,
            credit=self.credit,
            counts=self.counts,
            ebike_page=self.ebike_page,
            id=self.id,
            bikes=self.bikes,
            outside_docks=self.outside_docks,
        )


def feed_url(operator: Operator) -> str | None:
    """The live feed this deployment has been given for an operator that publishes none openly
    (`BIKESHARE_FEEDS`, its key in it: a secret, never logged or sent to a rider)."""
    url = settings.BIKESHARE_FEEDS.get(operator.id) if operator.docks_file is not None else None
    return url if url and _fetchable(url) else None


def _fetchable(url: str) -> bool:
    """A plain https address, with no name and password in it."""
    try:
        parts = urllib.parse.urlsplit(url)
        plain = parts.scheme == "https" and parts.hostname and parts.port is None
    except ValueError:
        return False
    return bool(plain) and not parts.username and re.fullmatch(r"[!-~]+", url) is not None


BTS = "Bureau of Transportation Statistics"


def _places(
    id: str,
    name: str,
    initial: str,
    colour: str,
    area: tuple[float, float, float, float],
    closed_months: frozenset[int] = frozenset(),
    bikes: frozenset[str] = gbfs.BOTH_BIKES,
    *,
    credit: str = BTS,
    outside_page: str | None = None,
) -> Operator:
    """A docked system whose docks are a list of places, the Bureau's or `credit`'s (Stephen,
    2026-12-27: "Generally, add every transit system and bikeshare with the map"). Each `area` is
    its docks' with about 5 to 10 mi (8 to 16 km) of room (our default, unmeasured).
    `outside_page`: its own page letting an e-bike end outside a dock."""
    return Operator(
        id=id,
        name=name,
        initial=initial,
        colour=colour,
        discovery_url=None,
        hosts=frozenset(),
        licensed=True,  # docs/SOURCES.md, under its `credit` or its name
        on_by_default=True,
        docked=True,
        credit=credit,
        area=area,
        docks_file=f"docks-{id}.json",
        ebike_page=outside_page,
        outside_docks=outside_page is not None,
        closed_months=closed_months,
        bikes=bikes,
    )


OPERATORS: tuple[Operator, ...] = (
    Operator(
        id="cabi",
        name="Capital Bikeshare",
        initial="C",
        colour="#c8102e",
        discovery_url=gbfs.DISCOVERY_URL,
        hosts=gbfs.ALLOWED_HOSTS,
        licensed=True,  # docs/SOURCES.md, "Capital Bikeshare" (OWNER-DECISIONS 300, 466)
        on_by_default=True,
        docked=True,
        credit=gbfs.CREDIT,
        # Its docks run from Reston and Tysons to Bowie, Gaithersburg to National Harbor and
        # Mount Vernon (about -77.40 to -76.84, 38.70 to 39.15); the box gives room for more.
        area=(-77.6, 38.6, -76.6, 39.3),
        ebike_page=gbfs.CAPITAL_BIKESHARE.ebike_page,
        outside_docks=True,
    ),
    Operator(
        id="pogoh",
        name="POGOH",
        initial="P",
        colour="#00416b",
        discovery_url="https://pittsburgh.publicbikesystem.net/customer/gbfs/v2/gbfs.json",
        hosts=frozenset({"pittsburgh.publicbikesystem.net"}),
        licensed=True,  # docs/SOURCES.md, "POGOH" (CC BY 4.0; the owner, 2026-12-19)
        # As Capital Bikeshare's: one Layers switch shows both. False gives POGOH a switch of its
        # own, off by default (lib/bikeshareSection.ts).
        on_by_default=True,
        docked=True,
        credit="POGOH",
        # Its 59 docks lie within -80.02 to -79.89, 40.41 to 40.48 (2026-12-19); the box gives
        # 11 to 13 mi (18 to 21 km) of room each way for new docks (our default, unmeasured).
        area=(-80.25, 40.25, -79.65, 40.65),
    ),
    Operator(
        id="rva",
        name="RVA Bike Share",
        initial="R",
        colour="#5b21b6",
        discovery_url=None,
        hosts=frozenset(),
        licensed=True,  # docs/SOURCES.md, "RVA Bike Share" (OpenStreetMap, ODbL)
        on_by_default=True,
        docked=True,
        credit="OpenStreetMap",  # where its docks are from
        # Its docks lie within -77.48 to -77.41, 37.48 to 37.57 (2026-12-27); the box gives 5 to
        # 10 mi (8 to 16 km) of room each way (our default, unmeasured).
        area=(-77.65, 37.4, -77.25, 37.7),
        docks_file="docks-rva.json",
        # Its site's terms bar scripts, so its counts are not read. Riders may look (Stephen,
        # 2026-12-27: "Richmond does have a live map"): the app links to its map
        # (frontend/src/lib/bikeshareDocks.ts).
        bikes=frozenset({presets.BIKE_EBIKE}),
    ),
    Operator(
        id="indego",
        name="Indego",
        initial="I",
        colour="#0b6b3a",
        discovery_url="https://gbfs.bcycle.com/2/bcycle_indego/gbfs.json",
        hosts=frozenset({"gbfs.bcycle.com"}),
        licensed=True,  # the owner, 2026-12-27: docs/SOURCES.md, "Indego"
        on_by_default=True,
        docked=True,
        credit="Indego",
        # Philadelphia west of the Delaware River's bend and Lower Merion, where it is growing
        # (our default, unmeasured). The feed's "Philadelphia Marathon" entry, at a made-up place
        # in New Jersey (-75.1247, 39.8276), is outside it.
        area=(-75.35, 39.85, -74.95, 40.15),
    ),
    _places("danville", "Danville Rides", "D", "#1d4ed8", (-79.55, 36.45, -79.25, 36.7)),
    _places(
        "chestertown",
        "Chestertown Bike Share",
        "T",
        "#9d174d",
        (-76.2, 39.1, -75.95, 39.32),
        # "During peak winter months" its bikes are taken in (Chestertown Spy, 2026-09-15).
        closed_months=frozenset({12, 1, 2}),
        bikes=frozenset({presets.BIKE_CLASSIC}),
    ),
    _places(
        "susquecycle",
        "SusqueCycle",
        "S",
        "#0f766e",
        (-77.02, 40.15, -76.74, 40.38),
        # Its 2025 report speaks of "extending the operating season" and gives no dates.
        closed_months=frozenset({12, 1, 2, 3}),
    ),
    _places("hershey", "Hershey Bike Share", "H", "#78350f", (-76.84, 40.15, -76.54, 40.38)),
    _places("lancaster", "Bike It Lancaster", "L", "#9a3412", (-76.45, 39.92, -76.15, 40.16)),
    _places(
        "wyoways",
        "WYOways",
        "W",
        "#3730a3",
        (-76.1, 40.21, -75.83, 40.44),
        # Its page: "closed for the Season" (read 2026-12-24), back "with warmer weather".
        closed_months=frozenset({12, 1, 2, 3}),
    ),
    _places(
        "meadville",
        "Meadville Bikeshare",
        "M",
        "#3f6212",
        (-80.28, 41.52, -80.0, 41.75),
        # April to November (a Shared-Use Mobility Center case study, 2022, revised 2025).
        closed_months=frozenset({12, 1, 2, 3}),
    ),
    # New York, its suburbs, upstate and New England (v0.56.0). Each box is its docks' (2027-01-01)
    # with some miles of room (our default, unmeasured), short of the next system's.
    Operator(
        id="citibike",
        name="Citi Bike",
        initial="C",
        colour="#003b70",
        discovery_url="https://gbfs.citibikenyc.com/gbfs/2.3/gbfs.json",
        hosts=frozenset({"gbfs.citibikenyc.com", "gbfs.lyft.com"}),
        licensed=True,  # docs/SOURCES.md, "Citi Bike"
        on_by_default=True,
        docked=True,
        credit="Citi Bike",
        area=(-74.2, 40.5, -73.7, 40.95),
    ),
    Operator(
        id="wolfride",
        name="Wolf Ride",
        initial="W",
        colour="#990000",
        discovery_url="https://stonybrook.publicbikesystem.net/customer/gbfs/v2/gbfs.json",
        hosts=frozenset({"stonybrook.publicbikesystem.net"}),
        licensed=True,  # docs/SOURCES.md, "Wolf Ride"
        on_by_default=True,
        docked=True,
        credit="Wolf Ride",
        area=(-73.2, 40.85, -73.05, 40.97),
        bikes=frozenset({presets.BIKE_CLASSIC}),
        # April 1 to December 15 (the university's page); its feed says the rest of December.
        closed_months=frozenset({1, 2, 3}),
    ),
    _places(
        "mover",
        "Project MOVER",
        "M",
        "#0e7490",
        (-73.98, 40.96, -73.75, 41.28),
        # Paused December 19, 2025, to April 2026 (Yonkers Times).
        closed_months=frozenset({1, 2, 3}),
        bikes=frozenset({presets.BIKE_EBIKE}),
    ),
    Operator(
        id="bluebikes",
        name="Bluebikes",
        initial="B",
        colour="#1d5fa8",
        discovery_url="https://gbfs.bluebikes.com/gbfs/2.3/gbfs.json",
        hosts=frozenset({"gbfs.bluebikes.com", "gbfs.lyft.com"}),
        licensed=True,  # docs/SOURCES.md, "Bluebikes"
        on_by_default=True,
        docked=True,
        credit="Bluebikes",
        area=(-71.28, 42.15, -70.75, 42.6),
    ),
    _places(
        "newhaven",
        "Ride New Haven",
        "N",
        "#4338ca",
        (-73.05, 41.2, -72.8, 41.42),
        bikes=frozenset({presets.BIKE_EBIKE}),
    ),
    _places(
        "valleybike",
        "ValleyBike",
        "V",
        "#166534",
        (-72.9, 42.0, -72.4, 42.48),
        # Earlier winters it was put away; none of this one's dates were found.
        closed_months=frozenset({12, 1, 2, 3}),
        bikes=frozenset({presets.BIKE_EBIKE}),
        credit="ValleyBike",
    ),
    _places(
        "minuteman",
        "Minuteman Bike Share",
        "M",
        "#7c2d12",
        (-71.55, 42.38, -71.29, 42.56),
        # April 1 to November 30 (Acton's page).
        closed_months=frozenset({12, 1, 2, 3}),
        bikes=frozenset({presets.BIKE_CLASSIC}),
    ),
    _places(
        "port",
        "Port Bikeshare",
        "P",
        "#155e75",
        (-70.97, 42.73, -70.78, 42.88),
        # "Returns this spring" (April 2026); no dates published.
        closed_months=frozenset({12, 1, 2, 3}),
    ),
    _places(
        "portland",
        "Portland Bikeshare",
        "P",
        "#1e40af",
        (-70.38, 43.58, -70.15, 43.75),
        # Out seven months of the year (Bicycle Coalition of Maine, April 2025).
        closed_months=frozenset({12, 1, 2, 3}),
    ),
    _places(
        "cdphp",
        "CDPHP Cycle!",
        "C",
        "#b45309",
        (-74.35, 42.5, -73.55, 43.5),
        # April 1, 2026 (CDTA); put away on November 23, 2025.
        closed_months=frozenset({12, 1, 2, 3}),
        outside_page="https://www.cdphpcycle.org/",
    ),
    _places(
        "ithaca",
        "Ithaca Bikeshare",
        "I",
        "#6b21a8",
        (-76.62, 42.36, -76.38, 42.56),
        bikes=frozenset({presets.BIKE_EBIKE}),
        credit="Ithaca Bikeshare",
        outside_page="https://ithacabikeshare.org/",
    ),
    Operator(
        id="reddy",
        name="Reddy Bikeshare",
        initial="R",
        colour="#b91c1c",
        discovery_url="https://reddybikeshare.socialbicycles.com/opendata/gbfs.json",
        hosts=frozenset({"reddybikeshare.socialbicycles.com"}),
        licensed=True,  # docs/SOURCES.md, "Reddy Bikeshare"
        on_by_default=True,
        docked=True,
        credit="Reddy Bikeshare",
        area=(-79.15, 42.78, -78.65, 43.2),
        # On a winter pause until "early Spring" (its site, 2026-12-24); March 17 in 2026.
        closed_months=frozenset({12, 1, 2}),
        slow_clock=True,  # 34 min behind on 2026-12-24 and 2027-01-01
    ),
)
GEODATA = Path(__file__).resolve().parent / "geodata"
BY_ID = {o.id: o for o in OPERATORS}


def usable(operator: Operator) -> bool:
    """Whether the operator's docks may be read and shown: licensed, and its feed or file known."""
    return operator.licensed and (
        operator.discovery_url is not None or operator.docks_file is not None
    )


def _today() -> date:
    return timezone.now().astimezone(ridetime.ZONE).date()


def offered(operator: Operator, day: date | None = None) -> bool:
    """Whether riders are shown and routed to it on `day` (today): usable, not closed for its
    season, and on this deployment's map."""
    return _on_map(operator) and not _closed(operator, day)


def _on_map(operator: Operator) -> bool:
    west, south, east, north = operator.area
    return usable(operator) and coverage.inside((west + east) / 2, (south + north) / 2)


def _closed(operator: Operator, day: date | None) -> bool:
    return (day or _today()).month in operator.closed_months


def named(operator: Operator, day: date | None = None) -> bool | None:
    """Whether a zoomed-out map names it: None no; else whether it is closed for the winter."""
    return _closed(operator, day) if _on_map(operator) else None


def closed_here(point, day: date | None = None) -> Operator | None:
    """The system closed for its season on `day` (today) whose area holds the point, where no open
    one's does; else None."""
    here = [o for o in OPERATORS if o.docked and _on_map(o) and _off_m(o, point) == 0.0]
    return here[0] if here and all(_closed(o, day) for o in here) else None


def _off_m(operator: Operator, point) -> float:
    """How far the point is outside the operator's area, in metres; 0 inside it."""
    west, south, east, north = operator.area
    lon, lat = point[0], point[1]
    nearest = Point(min(max(lon, west), east), min(max(lat, south), north))
    return haversine(Point(lon, lat), nearest)


def _to_dock_m(operator: Operator, point) -> float:
    """How far the operator's nearest dock is, in metres; infinite where they cannot be read."""
    client = client_for(operator)
    try:
        stations = client.snapshot().stations if client is not None else []
    except gbfs.Unavailable:
        stations = []
    here = Point(point[0], point[1])
    return min((haversine(here, Point(s.lon, s.lat)) for s in stations), default=float("inf"))


def routing_for(point, day: date | None = None) -> Operator:
    """The operator a bikeshare ride from here uses on `day` (today): the one whose area holds the
    point, by the nearest dock where two do; else the nearest one's (whose docks are then too far
    off, and the plan says so). Ask `closed_here` first."""
    docked = [o for o in OPERATORS if o.docked and offered(o, day)]
    here = [o for o in docked if _off_m(o, point) == 0.0]
    if len(here) > 1:
        return min(here, key=lambda o: _to_dock_m(o, point))
    # The home area's is always on the map.
    return here[0] if here else min(docked, key=lambda o: _off_m(o, point))


def routing_near(points, day: date | None = None) -> list[Operator]:
    """The operators whose areas hold any of the points: those a trip by transit can use, each at
    its own end."""
    return [
        o
        for o in OPERATORS
        if o.docked and offered(o, day) and any(_off_m(o, point) == 0.0 for point in points)
    ]


# One client per other operator, made the first time it is asked for (Capital Bikeshare's is
# `gbfs.client`). Each keeps its live copy as that one does, shared by every worker
# (`gbfs.DatabaseStore.of`).
Client = gbfs.Gbfs | gbfs.StationFile | gbfs.LiveOrPlaces
_clients: dict[str, Client] = {}
_clients_lock = threading.Lock()


def client_for(operator: Operator) -> Client | None:
    """The operator's docks as they are now, or None when they may not be read."""
    if not usable(operator):
        return None
    if operator.id == "cabi":
        return gbfs.client
    with _clients_lock:
        found = _clients.get(operator.id)
        if found is None:
            found = _clients[operator.id] = _client(operator)
        return found


@lru_cache(maxsize=1)
def _say_unknown_feeds() -> None:
    """Once a process: an id in `BIKESHARE_FEEDS` that no docks-only bikeshare has."""
    known = {o.id for o in OPERATORS if o.docks_file is not None}
    if unknown := len(settings.BIKESHARE_FEEDS.keys() - known):
        logger.warning("BIKESHARE_FEEDS: %d of its ids are no docks-only bikeshare's", unknown)


def _client(operator: Operator) -> Client:
    _say_unknown_feeds()
    if operator.docks_file is None:
        return _live(operator, operator.discovery_url or "", operator.hosts, operator.system)
    path, url = GEODATA / operator.docks_file, feed_url(operator)
    places = replace(operator.system, counts=False)
    if url is None:
        if operator.id in settings.BIKESHARE_FEEDS:  # its value is a secret
            logger.warning("BIKESHARE_FEEDS: %s's is no plain https address", operator.id)
        return gbfs.StationFile(path, places)
    system = replace(operator.system, credit=operator.name)
    hosts = frozenset({urllib.parse.urlsplit(url).hostname or ""})
    return gbfs.LiveOrPlaces(_live(operator, url, hosts, system), gbfs.StationFile(path, places))


def _live(
    operator: Operator, discovery_url: str, hosts: frozenset[str], system: gbfs.System
) -> gbfs.Gbfs:
    # A key given in the discovery feed's address goes on the other feeds' too.
    key = urllib.parse.urlsplit(discovery_url).query

    def fetch(url: str, timeout: float) -> bytes:
        if key and not urllib.parse.urlsplit(url).query:
            url = f"{url}?{key}"
        return gbfs.http_get(url, timeout, hosts)

    return gbfs.Gbfs(
        fetch,
        discovery_url=discovery_url,
        store=gbfs.DatabaseStore.of(operator.id),
        allowed=gbfs.hosts_only(hosts),
        system=system,
        area=operator.area,
        slow_clock=operator.slow_clock,
    )


def snapshot_for(point) -> gbfs.Snapshot:
    """The docks of the system a bikeshare ride from here uses. Raises `gbfs.Unavailable`."""
    client = client_for(routing_for(point))
    assert client is not None  # `routing_for` picks a usable one
    return client.snapshot()


def snapshots_near(
    points, avoid: list[str] | None = None, day: date | None = None
) -> list[gbfs.Snapshot]:
    """The docks of each system a transit trip between the points can use, less the stations the
    rider found not working. Raises `gbfs.Unavailable` only where none of them can be read."""
    found: list[gbfs.Snapshot] = []
    failed: gbfs.Unavailable | None = None
    for operator in routing_near(points, day):
        client = client_for(operator)
        assert client is not None
        try:
            found.append(gbfs.without_stations(client.snapshot(), avoid))
        except gbfs.Unavailable as error:
            failed = error
    if failed is not None and not found:
        raise failed
    return found


Box = tuple[float, float, float, float]  # west, south, east, north


def parse_bbox(text: str, any_size: bool = False) -> Box:
    """The view as west,south,east,north in degrees: in range, and not too big for docks (any
    size, for systems)."""
    parts = text.split(",")
    if len(parts) != 4:
        raise ValueError("bbox is west,south,east,north")
    try:
        west, south, east, north = (float(p) for p in parts)
    except ValueError as error:
        raise ValueError("bbox is four numbers") from error
    if not (-180 <= west < east <= 180 and -90 <= south < north <= 90):
        raise ValueError("bbox is west,south,east,north, each in range, west before east")
    if any_size:
        return west, south, east, north
    if east - west > MAX_SPAN_LON or north - south > MAX_SPAN_LAT:
        raise ValueError("zoom in: the view is too large to show docks")
    return west, south, east, north


def serves(operator: Operator, box: Box) -> bool:
    """Whether the view meets the operator's area."""
    west, south, east, north = box
    a_west, a_south, a_east, a_north = operator.area
    return west <= a_east and a_west <= east and south <= a_north and a_south <= north


def _inside(lon: float, lat: float, box: Box) -> bool:
    west, south, east, north = box
    return west <= lon <= east and south <= lat <= north


@dataclass(frozen=True)
class Dock:
    id: str
    name: str
    lon: float
    lat: float
    classic: int | None  # None: availability unknown
    ebikes: int | None
    docks: int | None  # free slots
    bikes: int | None  # of both kinds: known where the feed does not tell them apart
    closed: bool
    app_links: dict[str, str]  # into the operator's app (gbfs.app_links)


@dataclass(frozen=True)
class SystemTotals:
    lon: float
    lat: float
    stations: int
    bikes: int | None  # None: no counts of it
    # "live"; "stale"; "none": no live feed, only its stations; "out": not to be had now.
    counts: str


def system_in(snapshot: gbfs.Snapshot, box: Box) -> SystemTotals | None:
    """The whole system's stations and the bikes at them that can be taken now, placed at the
    middle of its docks, or of those in the view where that middle is outside it. None: it has no
    dock in the view. Bikes parked away from a dock are not counted: a feed's list of them may
    hold docked ones too."""
    seen = [s for s in snapshot.stations if _inside(s.lon, s.lat, box)]
    if not seen:
        return None

    def middle(stations: list[gbfs.Station]) -> tuple[float, float]:
        n = len(stations)
        return sum(s.lon for s in stations) / n, sum(s.lat for s in stations) / n

    lon, lat = middle(snapshot.stations)
    if not _inside(lon, lat, box):
        lon, lat = middle(seen)
    bikes = None
    if snapshot.status is not None:
        found = (snapshot.status.get(s.station_id) for s in snapshot.stations)
        bikes = sum(
            s.bikes
            for s in found
            if s is not None and s.installed and s.renting and not snapshot.reporting_stale(s)
        )
    if bikes is not None:
        counts = "stale" if snapshot.stale else "live"
    else:
        counts = "none" if "station_status" in snapshot.unlisted else "out"
    return SystemTotals(lon, lat, len(snapshot.stations), bikes, counts)


def docks_in(snapshot: gbfs.Snapshot, box: Box) -> list[Dock]:
    """The docks in the box with their counts now; a dock not in service, or silent for half an
    hour, is closed (its counts are not trusted); one that only rents has no slots, one that only
    takes bikes back has no bikes. At most MAX_DOCKS."""
    out: list[Dock] = []
    for station in snapshot.stations:
        if not _inside(station.lon, station.lat, box):
            continue
        status = snapshot.status.get(station.station_id) if snapshot.status is not None else None
        if snapshot.status is None:
            counts = (None, None, None, None, False)
        elif (
            status is None
            or snapshot.reporting_stale(status)
            or not status.installed
            or not (status.renting or status.returning)
        ):
            counts = (0, 0, 0, 0, True)
        else:
            classic = status.classic if status.ebikes_known else None
            ebikes = min(status.ebikes, status.bikes) if status.ebikes_known else None
            counts = (
                classic if status.renting else 0,
                ebikes if status.renting else 0,
                status.docks if status.returning else 0,
                status.bikes if status.renting else 0,
                False,
            )
        out.append(
            Dock(
                station.station_id,
                station.name,
                station.lon,
                station.lat,
                *counts,
                station.app_links,
            )
        )
        if len(out) >= MAX_DOCKS:
            break
    return out


def free_bikes_in(snapshot: gbfs.Snapshot, box: Box) -> list[tuple[float, float]]:
    """The free e-bikes in the box, positions rounded, no ids. At most MAX_FREE_BIKES."""
    out: list[tuple[float, float]] = []
    for bike in snapshot.free_bikes or []:
        if _inside(bike.lon, bike.lat, box):
            out.append((round(bike.lon, FREE_BIKE_DECIMALS), round(bike.lat, FREE_BIKE_DECIMALS)))
            if len(out) >= MAX_FREE_BIKES:
                break
    return out
