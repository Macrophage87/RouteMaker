"""Bikeshare routed with whichever system is local (Stephen, 2026-12-27: "It shouldn't be hard to
tell which bikeshare to use, they are separated by at least a hundred miles"), Richmond's docks
with no live counts among them ("You can still route to the dock in Richmond. If there's no bikes
there, press the dock not working button")."""

from __future__ import annotations

import importlib.util
import json
from dataclasses import replace
from datetime import date, datetime
from itertools import combinations
from pathlib import Path

import pytest
from test_bikeshare import DUPONT, UNION
from test_bikeshare_api import Routers, world  # noqa: F401
from test_gbfs import Clock
from test_route_api import db, post
from test_transit import CAPITOL_HILL, SHARE, Straight, schedule  # noqa: F401
from test_transit import _dock as transit_dock

from core import bikeshare, gbfs, micromobility, routing, transit
from core.models import BikeshareFeedCache
from routemaker import lang, ridetime
from routemaker.geo import Point, haversine

REPO = Path(__file__).resolve().parents[1]
pytestmark = pytest.mark.usefixtures("weekday_clock", "every_area")

# In Richmond: by the Capitol, and out on Main Street by Morris Street.
CAPITOL = [-77.4360, 37.5400]
FAN = [-77.4580, 37.5480]
PITTSBURGH = [-79.9500, 40.4400]
PHILADELPHIA = [-75.1640, 39.9530]
BALTIMORE = [-76.6122, 39.2904]


def rva() -> gbfs.Snapshot:
    return micromobility.snapshot_for(CAPITOL)


def by_distance(point) -> list[gbfs.Station]:
    here = Point(*point)
    return sorted(rva().stations, key=lambda s: haversine(here, Point(s.lon, s.lat)))


# --- Which system -----------------------------------------------------------------------------


def test_only_harrisburgs_and_hersheys_areas_meet() -> None:
    """Both are places without counts, so a view of the two says one availability."""
    meet = [
        {a.id, b.id}
        for a, b in combinations(micromobility.OPERATORS, 2)
        if micromobility.serves(a, b.area)
    ]
    assert meet == [{"susquecycle", "hershey"}]


def test_where_two_areas_meet_the_nearest_dock_decides() -> None:
    """East of Harrisburg, in both areas: whichever's dock is nearer, one system for the ride."""
    both = [micromobility.BY_ID[i] for i in ("susquecycle", "hershey")]
    near = {"susquecycle": [-76.83, 40.265], "hershey": [-76.75, 40.265]}
    for system, point in near.items():
        assert all(micromobility._off_m(o, point) == 0.0 for o in both)
        assert micromobility.routing_for(point).id == system
        assert micromobility.snapshot_for(point).system.id == system
    # In winter Harrisburg's is closed, and Hershey's is the one left.
    assert micromobility.routing_for(near["susquecycle"], date(2027, 1, 15)).id == "hershey"


def test_a_system_whose_docks_cannot_be_read_does_not_win_the_overlap(monkeypatch) -> None:
    class Down:
        def snapshot(self):
            raise gbfs.Unavailable("down")

    monkeypatch.setitem(micromobility._clients, "susquecycle", Down())
    assert micromobility.routing_for([-76.83, 40.265]).id == "hershey"


@pytest.mark.parametrize(
    ("point", "system"),
    [
        (UNION, "cabi"),
        (PITTSBURGH, "pogoh"),
        (CAPITOL, "rva"),
        # Outside every area: the nearest one's, whose docks are then too far off.
        (BALTIMORE, "cabi"),
        ([-77.46, 38.0], "rva"),
        ([-79.39, 36.586], "danville"),
        ([-76.066, 39.21], "chestertown"),
        ([-76.8844, 40.2606], "susquecycle"),
        ([-76.6735, 40.2655], "hershey"),
        ([-76.3056, 40.038], "lancaster"),
        ([-75.965, 40.33], "wyoways"),
        ([-80.15, 41.638], "meadville"),
        ([-73.9857, 40.7484], "citibike"),
        ([-74.0431, 40.7178], "citibike"),  # Jersey City
        ([-73.125, 40.912], "wolfride"),
        ([-73.8615, 41.0762], "mover"),
        ([-71.0589, 42.3601], "bluebikes"),
        ([-72.9279, 41.3083], "newhaven"),
        ([-72.6412, 42.3251], "valleybike"),
        ([-71.3489, 42.4604], "minuteman"),
        ([-70.8773, 42.8126], "port"),
        ([-70.2568, 43.6591], "portland"),
        ([-73.7562, 42.6526], "cdphp"),
        ([-76.5019, 42.4440], "ithaca"),
        ([-78.8784, 42.8864], "reddy"),
    ],
)
def test_a_ride_uses_the_system_where_it_starts(point, system) -> None:
    assert micromobility.routing_for(point).id == system


def test_a_transit_trip_has_the_system_at_each_end() -> None:
    def ids(*points):
        return [o.id for o in micromobility.routing_near(points)]

    assert ids(UNION, DUPONT) == ["cabi"]
    assert ids(CAPITOL, UNION) == ["cabi", "rva"]
    assert ids([-78.2, 38.9]) == []


def test_one_system_that_cannot_be_read_leaves_the_other(monkeypatch) -> None:
    class Down:
        def snapshot(self):
            raise gbfs.Unavailable("down")

    monkeypatch.setattr(gbfs, "client", Down())
    assert [s.system.name for s in micromobility.snapshots_near([CAPITOL, UNION])] == [
        "RVA Bike Share"
    ]
    with pytest.raises(gbfs.Unavailable):
        micromobility.snapshots_near([UNION, DUPONT])
    assert micromobility.snapshots_near([[-78.2, 38.9]]) == []


# --- The systems from the Bureau of Transportation Statistics' list ------------------------------

DOCK_COUNTS = {
    "danville": 5,
    "chestertown": 2,
    "susquecycle": 10,
    "hershey": 9,
    "lancaster": 18,
    "wyoways": 4,
    "meadville": 8,
    "mover": 54,
    "newhaven": 43,
    "minuteman": 4,
    "port": 5,
    "portland": 40,
    "cdphp": 179,
    "ithaca": 224,
    "valleybike": 69,
}
OWN_SITE = {"ithaca": "Ithaca Bikeshare", "valleybike": "ValleyBike"}


@pytest.mark.parametrize(("system", "docks"), DOCK_COUNTS.items())
def test_each_listed_systems_docks_are_named_places_in_its_area(system, docks) -> None:
    operator = micromobility.BY_ID[system]
    snapshot = micromobility.client_for(operator).snapshot()
    assert len(snapshot.stations) == docks and snapshot.status is None
    west, south, east, north = operator.area
    assert all(west < s.lon < east and south < s.lat < north for s in snapshot.stations)
    names = [s.name for s in snapshot.stations]
    assert len(set(names)) == docks and not {"", "-", "Warehouse", "Danville Holding"} & set(names)
    assert (snapshot.system.id, snapshot.system.counts) == (system, False)
    bureau = "Bureau of Transportation Statistics"
    assert snapshot.system.credit == OWN_SITE.get(system, bureau)
    # Close enough together to ride between: none more than 5 mi (8 km) from another.
    points = [Point(s.lon, s.lat) for s in snapshot.stations]
    for here in points:
        assert min(haversine(here, there) for there in points if there != here) < 8000


def test_a_closed_system_is_in_no_transit_trip_then() -> None:
    reading = [-75.965, 40.33]
    assert [o.id for o in micromobility.routing_near([reading], date(2026, 11, 30))] == ["wyoways"]
    assert micromobility.routing_near([reading], date(2026, 12, 1)) == []


@pytest.mark.parametrize("operator", micromobility.OPERATORS, ids=lambda o: o.id)
def test_a_system_is_hidden_until_its_area_is_on_the_map(operator, settings) -> None:
    summer = date(2027, 7, 1)
    assert micromobility.offered(operator, summer)
    settings.COVERAGE_JOINED = {}
    assert micromobility.offered(operator, summer) == (operator.id in {"cabi", "chestertown"})


# --- A feed that needs a key ---------------------------------------------------------------------

KEYED = "https://feeds.example/systems/ithaca/gbfs.json?key=s3cret"


def keyed_feed(asked: list[str], up: bool = True):
    hub = {"station_id": "h1", "name": "The Commons", "lon": -76.497, "lat": 42.4396}
    root = "https://feeds.example/systems/ithaca"
    status = {"station_id": "h1", "num_bikes_available": 3, "num_docks_available": 5}
    status |= {"is_installed": 1, "is_renting": 1, "is_returning": 1}
    docs = {
        "gbfs": {
            "data": {
                "en": {
                    "feeds": [
                        {"name": n, "url": f"{root}/{n}.json"}
                        for n in ("station_information", "station_status")
                    ]
                }
            }
        },
        "station_information": {"data": {"stations": [hub]}},
        "station_status": {"data": {"stations": [status]}},
    }

    def get(url: str, timeout: float, hosts: frozenset[str]) -> bytes:
        asked.append(url)
        if not up:
            raise gbfs.Unavailable("down")
        return json.dumps(docs[url.partition("?")[0].rsplit("/", 1)[1][:-5]]).encode()

    return get


@pytest.mark.django_db
@pytest.mark.parametrize("up", [True, False])
def test_a_key_turns_docks_into_live_counts_and_they_are_the_fallback(
    settings, monkeypatch, up
) -> None:
    ithaca = micromobility.BY_ID["ithaca"]
    assert not ithaca.counts
    settings.BIKESHARE_FEEDS = {"ithaca": KEYED}
    monkeypatch.setattr(micromobility, "_clients", {})
    asked: list[str] = []
    monkeypatch.setattr(gbfs, "http_get", keyed_feed(asked, up))
    snapshot = micromobility.client_for(ithaca).snapshot()
    assert ithaca.counts and all(url.endswith("?key=s3cret") for url in asked)
    if up:
        assert [s.name for s in snapshot.stations] == ["The Commons"]
        assert snapshot.status["h1"].bikes == 3 and snapshot.system.counts
    else:
        assert len(snapshot.stations) == 224 and snapshot.status is None
        assert not snapshot.system.counts


def test_only_an_https_feed_is_used_and_only_for_a_system_without_its_own(settings) -> None:
    settings.BIKESHARE_FEEDS = {"ithaca": "http://feeds.example/gbfs.json", "citibike": KEYED}
    assert micromobility.feed_url(micromobility.BY_ID["ithaca"]) is None
    assert micromobility.feed_url(micromobility.BY_ID["citibike"]) is None


@pytest.mark.parametrize(
    "bad",
    [
        "https://[bad",
        "https://u:s3cret@x.example/g",
        "https://x.example:s3cret/g",
        "https://x/\u201dg",
    ],
)
def test_a_mistyped_feed_leaves_the_docks_and_is_said_without_its_key(
    settings, monkeypatch, caplog, bad
) -> None:
    settings.BIKESHARE_FEEDS = {"ithaca": bad, "ithica": bad}
    micromobility._say_unknown_feeds.cache_clear()
    monkeypatch.setattr(micromobility, "_clients", {})
    ithaca = micromobility.BY_ID["ithaca"]
    assert len(micromobility.client_for(ithaca).snapshot().stations) == 224 and not ithaca.counts
    assert "1 of its ids" in caplog.text and "ithaca's" in caplog.text
    assert bad not in caplog.text and "s3cret" not in caplog.text


@pytest.mark.parametrize(
    "url", ["https://elsewhere.example/s3cret?key=s3cret", "https://u:s3cret@elsewhere.example/"]
)
def test_a_refused_address_is_logged_without_its_key(url) -> None:
    with pytest.raises(gbfs.Unavailable) as error:
        gbfs.http_get(url, 1.0)
    assert "elsewhere.example" in str(error.value) and "s3cret" not in str(error.value)


def test_a_transit_trip_cites_the_bikeshare_as_it_was_read(monkeypatch) -> None:
    """With a key the credit is the operator's; with its feed down, its docks have no counts."""
    monkeypatch.setattr(transit, "_ranked", lambda *a, **k: [])
    cdphp = micromobility.BY_ID["cdphp"]
    for system in (
        replace(cdphp.system, counts=True, credit="CDPHP Cycle!"),
        replace(cdphp.system, counts=False),
    ):
        ride = transit.Leg(transit.SHARE, 60.0, ([-73.75, 42.65], [-73.76, 42.66]), "B")
        option = transit.Option("share", (ride,))
        moment = transit.moments_of(datetime(2027, 7, 1, 12, tzinfo=ridetime.ZONE))[0]
        plan = transit.Plan("bikeshare-transit", [option], moment, [], shared=(system,))
        out = transit.block(plan)
        assert out["credits"] == [system.credit]
        assert (bikeshare.no_counts_said(system) in out["notes"]) is (not system.counts)


# --- Reddy: http addresses and a slow clock ------------------------------------------------------


def test_reddys_http_addresses_are_asked_on_https_and_its_slow_clock_is_allowed_for() -> None:
    reddy = micromobility.BY_ID["reddy"]
    root = "reddybikeshare.socialbicycles.com/opendata"
    now, behind = 1_800_000_000, 34 * 60
    feeds = [
        {"name": n, "url": f"http://{root}/{n}.json"}
        for n in ("station_information", "station_status")
    ]
    places = [
        {"station_id": i, "name": i, "lon": -78.87, "lat": 42.88} for i in ("fresh", "silent")
    ]
    last = {"fresh": now - behind - 60, "silent": now - behind - 3 * 3600}
    docs = {
        "gbfs": {"data": {"en": {"feeds": feeds}}},
        "station_information": {"data": {"stations": places}},
        "station_status": {
            "last_updated": now - behind,
            "data": {
                "stations": [
                    {"station_id": i, "num_bikes_available": 4, "last_reported": at}
                    for i, at in last.items()
                ]
            },
        },
    }
    asked: list[str] = []

    def get(url: str, timeout: float) -> bytes:
        asked.append(url)
        return json.dumps(docs[url.rsplit("/", 1)[1][:-5]]).encode()

    def read(slow: bool) -> dict[str, bool]:
        snapshot = gbfs.Gbfs(
            get,
            Clock(),
            discovery_url=reddy.discovery_url,
            wall=lambda: now,
            allowed=gbfs.hosts_only(reddy.hosts),
            slow_clock=slow,
        ).snapshot()
        return {i: snapshot.reporting_stale(s) for i, s in snapshot.status.items()}

    assert reddy.slow_clock and read(True) == {"fresh": False, "silent": True}
    assert read(False) == {"fresh": True, "silent": True}
    assert all(url.startswith("https://") for url in asked)
    # It counts its bikes and not their kinds: either kind is planned, and neither count is claimed.
    status = gbfs.parse_status(docs["station_status"])["fresh"]
    assert (status.bikes_of("ebike"), status.said_of("ebike")) == (4, None)
    assert (status.bikes_of("classic"), status.said_of("classic")) == (4, 4)
    # A feed that stopped is not a slow clock.
    docs["station_status"]["last_updated"] = now - 5 * 3600
    last_hours = now - 5 * 3600
    for station in docs["station_status"]["data"]["stations"]:
        station["last_reported"] = last_hours
    assert read(True) == {"fresh": True, "silent": True}


# --- Richmond's docks -------------------------------------------------------------------------


def test_richmonds_docks_are_places_with_names_and_no_counts() -> None:
    snapshot = rva()
    assert len(snapshot.stations) == 17
    west, south, east, north = micromobility.BY_ID["rva"].area
    assert all(west < s.lon < east and south < s.lat < north for s in snapshot.stations)
    names = [s.name for s in snapshot.stations]
    assert len(set(names)) == 17 and all(" & " in name for name in names)
    assert snapshot.status is None and not snapshot.system.counts
    docks = micromobility.docks_in(snapshot, (-77.5, 37.45, -77.4, 37.6))
    assert len(docks) == 17
    assert all((d.classic, d.ebikes, d.docks, d.closed) == (None,) * 3 + (False,) for d in docks)


def test_a_docks_file_that_cannot_be_read_is_unavailable(tmp_path) -> None:
    system = micromobility.BY_ID["rva"].system
    with pytest.raises(gbfs.Unavailable):
        gbfs.StationFile(tmp_path / "none.json", system).snapshot()
    empty = tmp_path / "empty.json"
    empty.write_text('{"stations": []}')
    with pytest.raises(gbfs.Unavailable):
        gbfs.StationFile(empty, system).snapshot()


@pytest.fixture
def richmond(monkeypatch, segment_schemas):
    """The routers answering by straight lines, and Capital Bikeshare's feed never asked."""

    class Never:
        def snapshot(self):
            raise AssertionError("Capital Bikeshare asked for a ride in Richmond")

    routers = Routers()
    monkeypatch.setattr(routing, "_transport", routers)
    monkeypatch.setattr(gbfs, "client", Never())
    return routers


def asked(**extra) -> dict:
    return {"points": [CAPITOL, FAN], "preset": "bikeshare", "bike": "ebike", **extra}


@db
class TestRichmond:
    def test_a_ride_is_planned_dock_to_dock_and_says_to_press_dock_not_working(
        self, client, richmond
    ) -> None:
        response = post(client, asked(party=2))
        assert response.status_code == 200, response.content
        data = response.json()
        plan = data["bikeshare"]
        ids = {s.station_id for s in rva().stations}
        assert {plan["start"]["station_id"], plan["end"]["station_id"]} <= ids
        assert plan["availability"] == "unknown" and plan["counts_published"] is False
        said = (
            "We have no live counts for RVA Bike Share. No bike or space when you get there? "
            "Press Dock not working."
        )
        assert plan["operator"] == "rva"
        assert plan["notes"][plan["note_kinds"].index("counts")] == said
        assert not any("could not be" in note for note in plan["notes"])
        # Said once: the steps have no "(availability unknown)".
        assert not any("unknown" in step["text"] for step in plan["steps"])
        assert plan["steps"][0]["text"].endswith(", take an e-bike.")
        # Its docks are OpenStreetMap's, which the map already credits.
        assert plan["credit"] == "OpenStreetMap"
        assert "Capital Bikeshare" not in json.dumps(data)
        assert sum("OpenStreetMap" in credit for credit in data["attribution"]) == 1

    def test_the_note_is_in_the_riders_language(self, client, richmond) -> None:
        plan = post(client, asked(lang="es")).json()["bikeshare"]
        with lang.speaking("es"):
            said = bikeshare.no_counts_said(rva().system)
        assert "RVA Bike Share" in said and "live counts" not in said and said in plan["notes"]

    def test_dock_not_working_moves_the_pick_up_to_the_next_closest(self, client, richmond) -> None:
        nearest = [s.station_id for s in by_distance(CAPITOL)]
        for broken in range(1, 4):
            plan = post(client, asked(avoid_stations=nearest[:broken])).json()["bikeshare"]
            assert plan["start"]["station_id"] == nearest[broken]

    def test_dock_not_working_moves_the_drop_off_to_another(self, client, richmond) -> None:
        nearest = [s.station_id for s in by_distance(FAN)]
        first = post(client, asked()).json()["bikeshare"]["end"]["station_id"]
        assert first == nearest[0]
        again = post(client, asked(avoid_stations=[first])).json()["bikeshare"]
        assert again["end"]["station_id"] == nearest[1]

    def test_a_dock_the_rider_chose_is_kept(self, client, richmond) -> None:
        second = by_distance(CAPITOL)[1].station_id
        plan = post(client, asked(pickup_station=second)).json()["bikeshare"]
        assert plan["start"]["station_id"] == second

    def test_rebalance_ride_is_refused_plainly(self, client, richmond) -> None:
        response = post(client, {"points": [CAPITOL], "preset": "rebalance"})
        assert response.status_code == 422 and response.json()["code"] == "no_bikeshare"
        assert response.json()["error"] == (
            "Rebalance Ride needs live counts, and we have none for RVA Bike Share. Try Bikeshare."
        )

    def test_a_classic_bike_is_refused_plainly_where_there_is_none(self, client, richmond) -> None:
        response = post(client, asked(bike="classic"))
        assert response.status_code == 422 and response.json() == {
            "error": "RVA Bike Share has only e-bikes. Try Bikeshare e-bike.",
            "code": "no_bikeshare",
        }

    def test_the_station_list_says_there_are_no_counts(self, client, richmond) -> None:
        response = client.post(
            "/api/bikeshare/stations",
            json.dumps({"point": CAPITOL, "action": "pickup"}),
            content_type="application/json",
        )
        data = response.json()
        assert response.status_code == 200, response.content
        assert (data["stations"], data["availability"]) == ([], "unknown")
        assert data["counts_published"] is False

    def test_the_map_shows_its_docks(self, client, richmond) -> None:
        data = client.get("/api/bikeshare/docks", {"bbox": "-77.50,37.47,-77.40,37.58"}).json()
        assert {d["operator"] for d in data["docks"]} == {"rva"} and len(data["docks"]) == 17
        assert data["availability"] == "unknown" and data["credit"] == ["OpenStreetMap"]

    def test_a_place_with_no_dock_in_reach_is_refused(self, client, richmond) -> None:
        """One system's docks for a ride's both ends: no other system's is looked for."""
        response = post(client, asked(points=[CAPITOL, [-77.46, 37.75]]))
        assert response.status_code == 422 and response.json()["code"] == "no_bikeshare"


@db
class TestHershey:
    """A small system, near another."""

    HOME = [-76.6740, 40.2640]
    SQUARE = [-76.7075, 40.2650]

    def test_a_ride_is_planned_between_its_docks(self, client, richmond) -> None:
        body = {"points": [self.HOME, self.SQUARE], "preset": "bikeshare", "bike": "classic"}
        response = post(client, body)
        assert response.status_code == 200, response.content
        data = response.json()
        plan = data["bikeshare"]
        assert (plan["start"]["name"], plan["end"]["name"]) == (
            "Biomedical Research Building",
            "Hummelstown Square",
        )
        said = (
            "We have no live counts for Hershey Bike Share. No bike or space when you get there? "
            "Press Dock not working."
        )
        assert said in plan["notes"] and plan["operator"] == "hershey"
        assert "Bureau of Transportation Statistics" in data["attribution"]

    def test_a_view_of_both_shows_both_and_cites_the_source_once(self, client, richmond) -> None:
        view = {"bbox": "-76.89,40.20,-76.65,40.30"}
        data = client.get("/api/bikeshare/docks", view).json()
        assert {d["operator"] for d in data["docks"]} == {"susquecycle", "hershey"}
        assert data["credit"] == ["Bureau of Transportation Statistics"]

    def test_a_system_closed_for_the_winter_is_not_on_the_map(
        self, client, richmond, monkeypatch
    ) -> None:
        winter = datetime(2027, 1, 15, 12, 0, tzinfo=ridetime.ZONE)
        monkeypatch.setattr(micromobility.timezone, "now", lambda: winter)
        view = {"bbox": "-76.89,40.20,-76.65,40.30"}
        data = client.get("/api/bikeshare/docks", view).json()
        assert {d["operator"] for d in data["docks"]} == {"hershey"}


# --- Closed for the season, and the kinds of bike ---------------------------------------------

READING = [-75.965, 40.33]
HARRISBURG = [-76.8844, 40.2606]
CHESTERTOWN = [-76.066, 39.21]
MEADVILLE = [-80.15, 41.638]


@db
class TestClosedForTheSeason:
    @pytest.fixture(autouse=True)
    def winter(self, monkeypatch, weekday_clock, richmond) -> None:
        now = datetime(2027, 1, 15, 12, 0, tzinfo=ridetime.ZONE)
        monkeypatch.setattr(micromobility.timezone, "now", lambda: now)

    @pytest.mark.parametrize(
        ("start", "name"),
        [
            (READING, "WYOways"),
            (HARRISBURG, "SusqueCycle"),
            (CHESTERTOWN, "Chestertown Bike Share"),
            (MEADVILLE, "Meadville Bikeshare"),
        ],
    )
    @pytest.mark.parametrize("preset", ["bikeshare", "rebalance"])
    def test_a_trip_from_there_is_told_so_and_no_other_citys_docks_are_looked_for(
        self, client, start, name, preset
    ) -> None:
        points = [start] if preset == "rebalance" else [start, [start[0] + 0.01, start[1]]]
        response = post(client, {"points": points, "preset": preset})
        assert response.status_code == 422, response.content
        assert response.json()["error"] == f"{name} is closed for the season."

    def test_where_an_open_system_is_too_the_open_one_is_used(self) -> None:
        between = [-76.75, 40.265]
        assert micromobility.closed_here(between) is None
        assert micromobility.routing_for(between).id == "hershey"

    def test_it_is_open_again_in_its_season(self) -> None:
        assert micromobility.closed_here(READING).id == "wyoways"
        assert micromobility.closed_here(READING, date(2027, 6, 1)) is None


def kinds() -> dict[str, set[str]]:
    return {o.id: set(o.bikes) for o in micromobility.OPERATORS if len(o.bikes) == 1}


def test_the_kinds_of_bike_known_and_either_accepted_where_they_are_not() -> None:
    """docs/SOURCES.md says where each is read."""
    ebikes = ("rva", "mover", "newhaven", "valleybike", "ithaca")
    classic = ("chestertown", "wolfride", "minuteman")
    assert kinds() == {i: {"ebike"} for i in ebikes} | {i: {"classic"} for i in classic}
    for operator in micromobility.OPERATORS:
        for bike in ("classic", "ebike"):
            refused = bikeshare.no_such_bike(operator.system, bike)
            assert (refused is None) is (bike in operator.bikes)
    chestertown = micromobility.BY_ID["chestertown"].system
    assert bikeshare.no_such_bike(chestertown, "ebike") == (
        "Chestertown Bike Share has only classic bikes. Try Bikeshare."
    )


def test_a_transit_trip_takes_only_a_kind_the_system_has() -> None:
    near = (1500.0, 1500.0, 1)
    assert transit._docks(CAPITOL, FAN, rva(), *near, "classic") is None
    assert transit._docks(CAPITOL, FAN, rva(), *near, "ebike") is not None


# --- Indego -----------------------------------------------------------------------------------

INDEGO = micromobility.BY_ID["indego"]
HOST = "https://gbfs.bcycle.com/2/bcycle_indego"


def indego_feed(url: str, timeout: float) -> bytes:
    """Made-up stations in the shape of Indego's GBFS 2.1 feeds (2026-12-27)."""
    names = ("station_information", "station_status")
    docs = {
        "gbfs": {"en": {"feeds": [{"name": n, "url": f"{HOST}/{n}.json"} for n in names]}},
        "station_information": {
            "stations": [
                {"station_id": "i1", "name": "A St", "lon": -75.164, "lat": 39.953},
                {"station_id": "ev", "name": "An event", "lon": -75.12473, "lat": 39.82759},
            ]
        },
        "station_status": {
            "stations": [
                {
                    "station_id": "i1",
                    "num_bikes_available": 6,
                    "num_bikes_available_types": {"electric": 5, "smart": 0, "classic": 1},
                    "num_docks_available": 9,
                    "is_installed": 1,
                    "is_renting": 1,
                    "is_returning": 1,
                    "last_reported": 1798358400,
                }
            ]
        },
    }
    name = url.rsplit("/", 1)[1].removesuffix(".json")
    return json.dumps({"last_updated": 1798358400, "ttl": 0, "data": docs[name]}).encode()


def test_indego_is_routed_with_near_philadelphia() -> None:
    assert micromobility.offered(INDEGO) and micromobility.client_for(INDEGO) is not None
    assert micromobility.routing_for(PHILADELPHIA).id == "indego"
    assert [o.id for o in micromobility.routing_near([PHILADELPHIA])] == ["indego"]


def test_indegos_e_bikes_are_read_from_its_own_field_and_an_event_far_off_is_no_dock() -> None:
    client = gbfs.Gbfs(
        indego_feed,
        Clock(),
        discovery_url=INDEGO.discovery_url,
        wall=lambda: 1798358460.0,
        allowed=gbfs.hosts_only(INDEGO.hosts),
        system=INDEGO.system,
        area=INDEGO.area,
    )
    snapshot = client.snapshot()
    assert [s.name for s in snapshot.stations] == ["A St"]
    status = snapshot.status["i1"]
    assert (status.classic, status.ebikes, status.docks, status.ebikes_known) == (1, 5, 9, True)
    assert snapshot.system.name == "Indego"


# --- The shared copy ----------------------------------------------------------------------------


@pytest.mark.django_db(transaction=True)
def test_each_system_has_a_shared_copy_and_a_turn_of_its_own() -> None:
    cabi, pogoh = gbfs.DatabaseStore(), gbfs.DatabaseStore.of("pogoh")
    cabi.save(gbfs.Stored(1.0, {"a": 1}, (), (), None))
    assert pogoh.load() is None
    pogoh.save(gbfs.Stored(2.0, {"b": 2}, (), (), None))
    pogoh.mark_failed(3.0)
    assert (cabi.load().docs, pogoh.load().docs) == ({"a": 1}, {"b": 2})
    assert cabi.load().failed_wall is None and pogoh.load().failed_wall == 3.0
    keys = {cabi.key, pogoh.key}
    assert set(BikeshareFeedCache.objects.values_list("key", flat=True)) == keys and len(keys) == 2
    stores = [cabi, *(gbfs.DatabaseStore.of(o.id) for o in micromobility.OPERATORS)]
    assert len({s._lock_key for s in stores}) == len(stores)
    assert all(-(2**63) <= s._lock_key < 2**63 for s in stores)
    longest = BikeshareFeedCache._meta.get_field("key").max_length
    assert all(len(s.key) <= longest for s in stores)


# --- Bikeshare + transit ------------------------------------------------------------------------


def test_a_share_ride_never_crosses_two_systems(schedule) -> None:  # noqa: F811
    """A train between two cities: each end's docks are its own city's, and no ride takes a bike in
    one and returns it in the other."""
    richmond = rva()
    both = (SHARE, richmond)
    # Within one city, that city's docks, whichever is listed first.
    for docks in (both, both[::-1]):
        found = transit._docks(CAPITOL, FAN, docks, 1500.0, 1500.0, 1, "ebike")
        assert {p.station_id for p in found} <= {s.station_id for s in richmond.stations}
        found = transit._docks([-76.9945, 38.8836], [-77.0310, 38.8968], docks, 900.0, 900.0, 1)
        assert found[0].station_id == "a"
    # Two docks of different systems, each right at its end: no ride.
    near = replace(
        gbfs.Snapshot(0.0, [transit_dock("z", "Z", *FAN, 5, 5)[0]], status=None),
        system=micromobility.BY_ID["pogoh"].system,
    )
    only = replace(richmond, stations=by_distance(CAPITOL)[:1])
    assert transit._docks(CAPITOL, FAN, (only, near), 1500.0, 900.0, 1, "ebike") is None


def test_a_transit_trip_says_it_has_no_counts_only_of_a_system_it_rides(
    schedule,  # noqa: F811
    monkeypatch,
) -> None:
    when = datetime(2026, 9, 30, 8, 0, tzinfo=ridetime.ZONE)
    downtown = [-77.0310, 38.8968]
    plan = transit.plan_bikeshare(
        schedule, CAPITOL_HILL, downtown, when, Straight(), (SHARE, rva())
    )
    said = bikeshare.no_counts_said(rva().system)
    assert not any("availability is unknown" in note for note in plan.notes)
    ridden = replace(plan, chosen=next(i for i, o in enumerate(plan.options) if o.direct))
    block = transit.block(ridden, schedule)
    assert block["credits"] == ["Capital Bikeshare"] and said not in block["notes"]
    # The same ride were it Richmond's.
    richmond = micromobility.BY_ID["rva"]
    monkeypatch.setattr(micromobility, "routing_for", lambda point, day=None: richmond)
    block = transit.block(ridden, schedule)
    assert block["credits"] == ["OpenStreetMap"] and block["notes"].count(said) == 1
    assert block["note_kinds"][block["notes"].index(said)] == "warning"
    # Your own bike parked at the first station, a share bike at the other end: said there too.
    own = replace(ridden, mode="bike-transit")
    assert said in transit.block(own, schedule)["notes"]


# --- The docks file's builder --------------------------------------------------------------------

spec = importlib.util.spec_from_file_location(
    "build_bikeshare_docks", REPO / "scripts" / "build_bikeshare_docks.py"
)
builder = importlib.util.module_from_spec(spec)
spec.loader.exec_module(builder)


def way(name, *nodes, path=False):
    return (name, path, [(i, lon, lat) for i, lon, lat in nodes])


def test_a_dock_is_named_by_its_street_and_the_nearest_one_that_meets_it() -> None:
    main = way(
        "West Main Street", (1, -77.4600, 37.547), (2, -77.4570, 37.547), (3, -77.4550, 37.547)
    )
    morris = way("South Morris Street", (2, -77.4570, 37.547), (4, -77.4570, 37.544))
    other = way("Far Avenue", (1, -77.4600, 37.547), (5, -77.4600, 37.544))
    trail = way("A Trail", (6, -77.4580, 37.54702), (7, -77.4560, 37.54702), path=True)
    ways = [main, morris, other, trail]
    # Beside the trail, on the street; the nearer corner.
    assert builder.named((-77.4573, 37.54702), ways) == "W Main St & S Morris St"
    # One street's two halves are no corner.
    east = way("East Main Street", (2, -77.4570, 37.547), (8, -77.4540, 37.547))
    assert builder.named((-77.4573, 37.54702), [main, east]) == "W Main St"
    assert builder.named((-77.40, 37.50), ways) is None


def test_two_docks_at_one_corner_are_told_apart() -> None:
    main = way("Main Street", (1, -77.460, 37.547), (2, -77.457, 37.547))
    docks = [
        {"id": 9, "lon": -77.4580, "lat": 37.547, "capacity": 8},
        {"id": 8, "lon": -77.4581, "lat": 37.547, "capacity": None},
    ]
    built = builder.build(docks, [main])["stations"]
    assert [(s["station_id"], s["name"], s.get("capacity")) for s in built] == [
        ("osm-node-8", "Main St (1)", None),
        ("osm-node-9", "Main St (2)", 8),
    ]


OSM = """<?xml version="1.0"?><osm version="0.6">
<node id="1" lat="37.5470" lon="-77.4600"/><node id="2" lat="37.5470" lon="-77.4570"/>
<node id="3" lat="37.5440" lon="-77.4570"/>
<node id="10" lat="37.5470" lon="-77.4572"><tag k="amenity" v="bicycle_rental"/>
 <tag k="network" v="{network}"/><tag k="capacity" v="12"/></node>
<node id="7687696012" lat="37.5471" lon="-77.4590"><tag k="amenity" v="bicycle_rental"/>
 <tag k="network" v="{network}"/></node>
<way id="20"><nd ref="1"/><nd ref="2"/><tag k="highway" v="residential"/>
 <tag k="name" v="West Main Street"/></way>
<way id="21"><nd ref="2"/><nd ref="3"/><tag k="highway" v="residential"/>
 <tag k="name" v="South Morris Street"/></way></osm>"""


def test_the_builder_reads_an_extract_and_leaves_out_docks_that_are_gone(tmp_path) -> None:
    pytest.importorskip("osmium")
    source, out = tmp_path / "in.osm", tmp_path / "out.json"
    source.write_text(OSM.format(network=builder.NETWORK))
    assert builder.main(["--pbf", str(source), "--out", str(out)]) == 0
    built = json.loads(out.read_text())["stations"]
    assert [(s["station_id"], s["name"], s["capacity"]) for s in built] == [
        ("osm-node-10", "W Main St & S Morris St", 12)
    ]
    # A map without Richmond keeps the file as it is.
    source.write_text(OSM.format(network="Another"))
    before = out.read_text()
    assert builder.main(["--pbf", str(source), "--out", str(out)]) == 0
    assert out.read_text() == before


def test_the_committed_file_has_none_of_the_docks_that_are_gone() -> None:
    ids = {s.station_id for s in rva().stations}
    assert len(builder.GONE) == 4
    assert not ids & {f"osm-node-{node}" for node in builder.GONE}


def row(system: str, name: str, lon: float = -76.0, **more) -> dict:
    return {
        "system_id": system,
        "fac_name": name,
        "bike_id": name,
        "longitude": str(lon),
        "latitude": "40.0",
        "asofdate": "202608",
        **more,
    }


def test_the_builder_writes_each_listed_systems_file_and_keeps_one_that_shrank(tmp_path) -> None:
    """The Bureau's rows: a name in either of two fields, storage left out, no half-read file."""
    danville = [
        row("133", "-", bike_id="Main St Plaza"),
        row("133", "-", bike_id="Danville Holding"),
        row("133", "Sandy Creek", lon=-76.1),
    ]
    kept = tmp_path / "docks-hershey.json"
    kept.write_text(json.dumps({"stations": [{"station_id": str(n)} for n in range(5)]}))
    before = kept.read_text()
    rows = [*danville, row("173", "A"), row("173", "B"), row("43", "Another system")]
    assert builder.main(["--bts", "--bts-out", str(tmp_path)], fetch=lambda: rows) == 0
    built = json.loads((tmp_path / "docks-danville.json").read_text())
    assert [(s["station_id"], s["name"]) for s in built["stations"]] == [
        ("bts-133-main-st-plaza", "Main St Plaza"),
        ("bts-133-sandy-creek", "Sandy Creek"),
    ]
    assert "as of 2026-08" in built["source"]
    assert kept.read_text() == before
    assert not (tmp_path / "docks-lancaster.json").exists()


def test_the_builder_writes_a_file_for_every_system_that_reads_one() -> None:
    files = {o.id for o in micromobility.OPERATORS if o.docks_file}
    assert files == {"rva", *builder.BTS, *builder.HUBS}
    assert set(DOCK_COUNTS) == {*builder.BTS, *builder.HUBS}
