"""Bikeshare docks and free e-bikes on the map (v0.7.0; core.micromobility).

GET /api/bikeshare/docks reads the sampled GBFS fixtures through a fake network.
"""

from __future__ import annotations

import json
import re
from dataclasses import replace
from datetime import date
from itertools import combinations
from pathlib import Path

import pytest
from test_bikeshare_nearby import dock, street
from test_gbfs import Clock, FakeNetwork, feed_wall

from core import gbfs, micromobility

REPO = Path(__file__).resolve().parents[1]
DOCKS = "/api/bikeshare/docks"
pytestmark = pytest.mark.usefixtures("every_area")
# The systems whose docks are the Bureau of Transportation Statistics' list.
BTS = ["danville", "chestertown", "susquecycle", "hershey", "lancaster", "wyoways", "meadville"]
BTS_NORTH = ["mover", "newhaven", "minuteman", "port", "portland", "cdphp"]
VIEW = "-77.06,38.88,-76.99,38.93"  # the sampled stations' part of DC


@pytest.fixture
def feeds(monkeypatch, db):
    net = FakeNetwork()
    monkeypatch.setattr(gbfs, "client", gbfs.Gbfs(net, Clock(), wall=feed_wall))
    return net


# --- The operators ------------------------------------------------------------------------


def test_every_system_is_on_by_default():
    # Lime (internal-only) and Veo (no published data terms) were left out (the owner, 2026-10-15);
    # POGOH is CC BY 4.0 (the owner, 2026-12-19), with Capital Bikeshare's defaults: one switch.
    first = ["cabi", "pogoh", "rva", "indego", *BTS]
    ids = [o.id for o in micromobility.OPERATORS]
    assert ids[: len(first)] == first
    live = {"citibike", "wolfride", "bluebikes", "reddy"}
    assert set(ids[len(first) :]) == {*live, *BTS_NORTH, "ithaca", "valleybike"}
    assert [o.id for o in micromobility.OPERATORS if micromobility.usable(o)] == ids
    assert [o.id for o in micromobility.OPERATORS if o.on_by_default] == ids
    pogoh = micromobility.BY_ID["pogoh"]
    assert pogoh.credit == "POGOH" and pogoh.docked
    assert pogoh.hosts == frozenset({"pittsburgh.publicbikesystem.net"})
    assert gbfs.allowed_url(pogoh.discovery_url or "", pogoh.hosts)


def test_each_operator_serves_its_own_area():
    cabi, pogoh = micromobility.BY_ID["cabi"], micromobility.BY_ID["pogoh"]
    assert cabi.area and pogoh.area
    # Capital Bikeshare's docks, from Reston to Bowie and Gaithersburg to Mount Vernon, are inside
    # its area; the sampled ones too.
    for lon, lat in [(-77.36, 38.96), (-76.84, 38.95), (-77.20, 39.14), (-77.07, 38.71)]:
        assert micromobility.serves(cabi, (lon, lat, lon, lat)), (lon, lat)
    sample = json.loads((REPO / "tests/data/gbfs/station_information.json").read_text())
    for station in sample["data"]["stations"]:
        point = (station["lon"], station["lat"]) * 2
        assert micromobility.serves(cabi, point) and not micromobility.serves(pogoh, point)
    # A view of Pittsburgh never asks Capital Bikeshare, one of DC never asks POGOH.
    assert not micromobility.serves(cabi, micromobility.parse_bbox(PITTSBURGH))
    assert micromobility.serves(pogoh, micromobility.parse_bbox(PITTSBURGH))


def test_an_operator_without_a_licence_is_never_fetched():
    unlicensed = micromobility.Operator(
        id="other",
        name="Other",
        initial="O",
        colour="#000000",
        discovery_url="https://example.com/gbfs.json",
        hosts=frozenset({"example.com"}),
        licensed=False,
        on_by_default=False,
        docked=False,
        credit="Other",
        area=(0.0, 0.0, 1.0, 1.0),
    )
    assert not micromobility.usable(unlicensed) and micromobility.client_for(unlicensed) is None


def test_sources_says_why_lime_and_veo_are_left_out():
    sources = (REPO / "docs" / "SOURCES.md").read_text()
    section = re.search(
        r"^## Other bikeshare and e-bike operators.*?\n(.*?)(?=^## )", sources, re.S | re.M
    )
    assert section, "docs/SOURCES.md has no section for the operators left out"
    text = section.group(1)
    assert "Lime" in text and "Veo" in text and "2026-10-15" in text


def test_every_licensed_operator_has_its_licence_recorded_in_sources():
    sources = (REPO / "docs" / "SOURCES.md").read_text()
    for o in micromobility.OPERATORS:
        if not o.licensed:
            continue
        # One section for those whose docks are all the Bureau's list; it names each.
        title = o.credit if o.id in [*BTS, *BTS_NORTH] else o.name
        section = re.search(rf"^## {re.escape(title)}\n(.*?)(?=^## )", sources, re.S | re.M)
        assert section and o.name in f"{title}{section.group(1)}", f"no section for {o.name}"
        # Or, where its area is not on the map yet, the credit it gets then.
        credit = rf"^- Credit(?:, from its area's first map on [^`\n]*)?: `{re.escape(o.credit)}`"
        assert "- Licence:" in section.group(1) and re.search(credit, section.group(1), re.M)


def test_the_front_end_knows_the_same_operators():
    """frontend/src/lib/bikeshareDocks.ts KNOWN_OPERATORS: the same ids, names, initials and
    colours, so the Layers sheet before the server answers is the registry's."""
    text = (REPO / "frontend" / "src" / "lib" / "bikeshareDocks.ts").read_text()
    block = re.search(r"KNOWN_OPERATORS: readonly OperatorInfo\[\] = \[(.*?)\n\];", text, re.S)
    assert block, "KNOWN_OPERATORS not found"
    licensed = dict(re.findall(r'id: "([^"]+)".*?licensed: (true|false)', block.group(1)))
    assert licensed == {o.id: str(o.licensed).lower() for o in micromobility.OPERATORS}
    known = re.findall(
        r'id: "([^"]+)", name: "([^"]+)", initial: "([^"]+)", colour: "([^"]+)"', block.group(1)
    )
    assert known == [(o.id, o.name, o.initial, o.colour) for o in micromobility.OPERATORS]


def test_each_operator_has_an_initial_and_a_colour():
    """A colour of its own each, and, since colour is never the only cue, another initial than any
    system that can be in one view of docks with it."""
    operators = micromobility.OPERATORS
    assert all(len(o.initial) == 1 for o in operators)
    assert len({o.colour for o in operators}) == len(operators)
    for a, b in combinations(operators, 2):
        west, south, east, north = a.area
        near = (
            west - micromobility.MAX_SPAN_LON,
            south - micromobility.MAX_SPAN_LAT,
            east + micromobility.MAX_SPAN_LON,
            north + micromobility.MAX_SPAN_LAT,
        )
        assert a.initial != b.initial or not micromobility.serves(b, near), (a.id, b.id)
    assert all(re.fullmatch(r"#[0-9a-f]{6}", o.colour) for o in micromobility.OPERATORS)


# --- The view -----------------------------------------------------------------------------


@pytest.mark.parametrize(
    "text",
    ["", "1,2,3", "a,b,c,d", "-77,38,-78,39", "-77.3,38.8,-77.0,38.9", "-77.1,38.6,-77.0,38.9"],
)
def test_a_view_must_be_four_numbers_and_small(text):
    with pytest.raises(ValueError):
        micromobility.parse_bbox(text)


def test_docks_in_the_view_with_their_counts():
    snapshot = street(
        dock("Open", 0, 7, 3, ebikes=2),
        dock("Shut", 100, 4, 4, installed=False),
        dock("Silent", 200, 4, 4, age=3 * 3600),
        dock("Far", 50_000, 4, 4),
    )
    lon, lat = snapshot.stations[0].lon, snapshot.stations[0].lat
    box = (lon - 0.01, lat - 0.01, lon + 0.01, lat + 0.01)
    docks = {d.name: d for d in micromobility.docks_in(snapshot, box)}
    assert set(docks) == {"Open", "Shut", "Silent"}
    assert (docks["Open"].classic, docks["Open"].ebikes, docks["Open"].docks) == (5, 2, 3)
    assert docks["Shut"].closed and docks["Silent"].closed and not docks["Open"].closed


def test_a_dock_that_does_not_rent_has_no_bikes_and_one_that_takes_none_back_no_slots():
    snapshot = street(
        dock("No rent", 0, 7, 3, ebikes=2, renting=False),
        dock("No return", 100, 7, 3, ebikes=2, returning=False),
    )
    lon, lat = snapshot.stations[0].lon, snapshot.stations[0].lat
    box = (lon - 0.01, lat - 0.01, lon + 0.01, lat + 0.01)
    docks = {d.name: d for d in micromobility.docks_in(snapshot, box)}
    assert not any(d.closed for d in docks.values())
    counts = {name: (d.classic, d.ebikes, d.docks) for name, d in docks.items()}
    assert counts == {"No rent": (0, 0, 3), "No return": (5, 2, 0)}


def test_free_bikes_have_no_ids_and_rounded_positions():
    snapshot = street()
    snapshot = gbfs.Snapshot(
        **{
            **snapshot.__dict__,
            "free_bikes": [gbfs.FreeBike("secret-id", -77.012345678, 38.9087654)],
        }
    )
    assert micromobility.free_bikes_in(snapshot, (-77.1, 38.8, -77.0, 39.0)) == [
        (-77.0123, 38.9088)
    ]


def test_the_counts_are_capped(monkeypatch):
    monkeypatch.setattr(micromobility, "MAX_DOCKS", 2)

    snapshot = street(*(dock(f"D{i}", i * 10, 1, 1) for i in range(5)))
    lon, lat = snapshot.stations[0].lon, snapshot.stations[0].lat
    assert (
        len(micromobility.docks_in(snapshot, (lon - 0.01, lat - 0.01, lon + 0.01, lat + 0.01))) == 2
    )


# --- The endpoint ---------------------------------------------------------------------------


def test_the_endpoint_answers_the_view(client, feeds):
    response = client.get(DOCKS, {"bbox": VIEW})
    assert response.status_code == 200
    assert response["Cache-Control"] == "no-store"
    data = response.json()
    assert data["availability"] in ("live", "stale") and data["as_of"]
    assert data["docks"] and data["credit"] == ["Capital Bikeshare"]
    one = data["docks"][0]
    assert set(one) == {
        "operator",
        "id",
        "name",
        "lon",
        "lat",
        "classic",
        "ebikes",
        "docks",
        "bikes",
        "closed",
        "app_links",
    }
    assert {d["operator"] for d in data["docks"]} == {"cabi"}
    assert all("bike_id" not in b and b["operator"] == "cabi" for b in data["free_bikes"])
    ops = {o["id"]: o for o in data["operators"]}
    assert ops["cabi"]["licensed"] and ops["cabi"]["on_by_default"]
    assert ops["pogoh"]["licensed"] and ops["pogoh"]["on_by_default"]
    assert list(ops) == [o.id for o in micromobility.OPERATORS]
    # Each operator's colour and initial, as the front end draws them (lib/bikeshareDocks.ts
    # KNOWN_OPERATORS, whose test holds it to these).
    assert {k: (o["name"], o["initial"], o["colour"]) for k, o in ops.items()} == {
        "cabi": ("Capital Bikeshare", "C", "#c8102e"),
        "pogoh": ("POGOH", "P", "#00416b"),
        "rva": ("RVA Bike Share", "R", "#5b21b6"),
        "indego": ("Indego", "I", "#0b6b3a"),
        "danville": ("Danville Rides", "D", "#1d4ed8"),
        "chestertown": ("Chestertown Bike Share", "T", "#9d174d"),
        "susquecycle": ("SusqueCycle", "S", "#0f766e"),
        "hershey": ("Hershey Bike Share", "H", "#78350f"),
        "lancaster": ("Bike It Lancaster", "L", "#9a3412"),
        "wyoways": ("WYOways", "W", "#3730a3"),
        "meadville": ("Meadville Bikeshare", "M", "#3f6212"),
        "citibike": ("Citi Bike", "C", "#003b70"),
        "wolfride": ("Wolf Ride", "W", "#990000"),
        "mover": ("Project MOVER", "M", "#0e7490"),
        "bluebikes": ("Bluebikes", "B", "#1d5fa8"),
        "newhaven": ("Ride New Haven", "N", "#4338ca"),
        "valleybike": ("ValleyBike", "V", "#166534"),
        "minuteman": ("Minuteman Bike Share", "M", "#7c2d12"),
        "port": ("Port Bikeshare", "P", "#155e75"),
        "portland": ("Portland Bikeshare", "P", "#1e40af"),
        "cdphp": ("CDPHP Cycle!", "C", "#b45309"),
        "ithaca": ("Ithaca Bikeshare", "I", "#6b21a8"),
        "reddy": ("Reddy Bikeshare", "R", "#b91c1c"),
    }


def test_a_docks_app_link_comes_from_its_feed(feeds, client, monkeypatch):
    link = "https://dc.lft.to/lastmile_qr_scan"
    first = client.get(DOCKS, {"bbox": VIEW}).json()["docks"][0]["id"]

    def linked(url: str, timeout: float) -> bytes:
        body = json.loads(feeds(url, timeout))
        for station in body["data"].get("stations", []):
            if station["station_id"] == first and "lat" in station:
                station["rental_uris"] = {"android": link, "ios": "bcycle://dock"}
        return json.dumps(body).encode()

    monkeypatch.setattr(gbfs, "client", gbfs.Gbfs(linked, Clock(), wall=feed_wall))
    answer = client.get(DOCKS, {"bbox": VIEW}).json()
    links = {d["id"]: d["app_links"] for d in answer["docks"]}
    assert links.pop(first) == {"android": link}
    assert links and not any(links.values())


@pytest.mark.parametrize(
    "bad",
    [
        "http://dc.lft.to/x",
        "javascript:alert(1)",
        "intent://scan/#Intent;scheme=x;end",
        "https://user:pass@dc.lft.to/x",
        "https://dc.lft.to:8443/x",
        "https://dc.lft.to:99999/x",
        "https://dc.lft.to\\@example.com/",
        "https://dc.lft.to/a b",
        "https://localhost/x",
        "https:///x",
        "https://dc.lft.to/" + "a" * 500,
        7,
    ],
)
def test_an_app_link_that_is_not_plain_https_is_dropped(bad):
    assert gbfs.app_links({"android": bad, "web": "https://example.com/a?b=c"}) == {
        "web": "https://example.com/a?b=c"
    }


@pytest.mark.parametrize("value", [None, "https://example.com", [], {}])
def test_a_feed_with_no_app_links_has_none(value):
    assert gbfs.app_links(value) == {}


@pytest.mark.parametrize(
    "params",
    [
        {"bbox": "-78,38,-76,40"},
        {"bbox": VIEW, "operators": "uber"},
        # Left out (the owner, 2026-10-15): no longer operators at all.
        {"bbox": VIEW, "operators": "lime"},
        {"bbox": VIEW, "operators": "cabi,veo"},
        {"bbox": "x"},
    ],
)
def test_bad_views_and_operators_are_refused(client, feeds, params):
    response = client.get(DOCKS, params)
    assert response.status_code == 400 and response.json()["error"]


def test_a_feed_that_is_down_is_unavailable_not_an_error(client, feeds):
    feeds.down = True
    data = client.get(DOCKS, {"bbox": VIEW}).json()
    assert data["availability"] == "unavailable" and data["docks"] == []


# --- POGOH (Pittsburgh; GBFS 2.3, CC BY 4.0) ----------------------------------------------------

POGOH_DATA = REPO / "tests" / "data" / "gbfs_pogoh"
# A few seconds after the sample's newest report.
POGOH_NOW = 1797672600
PITTSBURGH = "-80.05,40.40,-79.90,40.48"


class PogohNetwork:
    """A fetch that serves the POGOH sample by URL, and counts what was asked."""

    def __init__(self) -> None:
        self.calls: list[str] = []
        discovery = json.loads((POGOH_DATA / "gbfs.json").read_text())
        self.by_url = {f["url"]: f["name"] for f in discovery["data"]["en"]["feeds"]}

    def __call__(self, url: str, timeout: float) -> bytes:
        self.calls.append(url)
        if url == micromobility.BY_ID["pogoh"].discovery_url:
            return (POGOH_DATA / "gbfs.json").read_bytes()
        return (POGOH_DATA / f"{self.by_url[url]}.json").read_bytes()


@pytest.fixture
def pogoh(monkeypatch):
    net = PogohNetwork()
    operator = micromobility.BY_ID["pogoh"]
    client = gbfs.Gbfs(
        net,
        Clock(),
        discovery_url=operator.discovery_url or "",
        wall=lambda: float(POGOH_NOW),
        allowed=gbfs.hosts_only(operator.hosts),
        system=operator.system,
    )
    monkeypatch.setitem(micromobility._clients, "pogoh", client)
    return net


def test_pogoh_e_bikes_are_its_electric_vehicle_types(pogoh):
    """GBFS 2.3 with no num_ebikes_available: the e-bikes are the electric bicycles in
    vehicle_types_available (EFIT), read from its vehicle_types feed."""
    snapshot = micromobility.client_for(micromobility.BY_ID["pogoh"]).snapshot()
    docks = {d.name: d for d in micromobility.docks_in(snapshot, (-80.1, 40.4, -79.9, 40.5))}
    assert set(docks) == {
        "Eliza Furnace Trail & Swineburne St",
        "Centre Ave & Addison St",
        "Liberty Ave & Gross St",
        "South Side Trail & S 4th St",
    }
    eliza = docks["Eliza Furnace Trail & Swineburne St"]
    assert snapshot.status and all(s.ebikes_known for s in snapshot.status.values())
    assert (eliza.classic, eliza.ebikes, eliza.docks, eliza.closed) == (7, 3, 4, False)
    south = docks["South Side Trail & S 4th St"]
    assert (south.classic, south.ebikes) == (3, 4)
    # Not renting, and silent for days: closed.
    assert docks["Centre Ave & Addison St"].closed
    assert any(url.endswith("/vehicle_types") for url in pogoh.calls)
    assert all(url.startswith("https://pittsburgh.publicbikesystem.net/") for url in pogoh.calls)


def test_a_docked_scooter_is_not_a_bike_and_a_published_e_bike_count_wins():
    types = {
        "FIT": ("bicycle", "human"),
        "EFIT": ("bicycle", "electric_assist"),
        "CHLOE": ("scooter_standing", "electric"),
    }
    listed = [
        {"vehicle_type_id": "FIT", "count": 2},
        {"vehicle_type_id": "EFIT", "count": 3},
        {"vehicle_type_id": "CHLOE", "count": 4},
    ]
    doc = {
        "data": {
            "stations": [
                {"station_id": "a", "num_bikes_available": 9, "vehicle_types_available": listed}
            ]
        }
    }
    status = gbfs.parse_status(doc, types)["a"]
    assert (status.bikes, status.ebikes, status.classic) == (5, 3, 2)
    # Without the types (the feed failed), the published total stands.
    assert gbfs.parse_status(doc)["a"].bikes == 9
    doc["data"]["stations"][0]["num_ebikes_available"] = 1
    assert gbfs.parse_status(doc, types)["a"].ebikes == 1


@pytest.mark.parametrize("types_doc", [None, {"data": {"vehicle_types": "garbage"}}, ["x"]])
def test_e_bikes_are_unknown_where_neither_count_nor_vehicle_types_can_be_read(types_doc):
    """No num_ebikes_available and no readable vehicle_types: the e-bikes (and so the classic
    bikes) are unknown on the map, not 0."""
    status = json.loads((POGOH_DATA / "station_status.json").read_text())
    docs = {
        "station_information": json.loads((POGOH_DATA / "station_information.json").read_text()),
        "station_status": status,
    }
    if types_doc is not None:
        docs[gbfs.TYPES_FEED] = types_doc
    snapshot = gbfs.Gbfs(lambda url, timeout: b"", Clock())._build(
        docs, frozenset(), set(), float(POGOH_NOW), float(POGOH_NOW)
    )
    assert (gbfs.TYPES_FEED in snapshot.failed) == (types_doc is not None)
    assert snapshot.status and not any(s.ebikes_known for s in snapshot.status.values())
    open_docks = [
        d for d in micromobility.docks_in(snapshot, (-80.1, 40.4, -79.9, 40.5)) if not d.closed
    ]
    assert open_docks and all(d.ebikes is None and d.classic is None for d in open_docks)
    assert all(d.docks is not None for d in open_docks)
    # A published count is known whatever the types.
    assert (
        gbfs.parse_status({"data": {"stations": [{"station_id": "a"}]}})["a"].ebikes_known is False
    )
    known = {"station_id": "a", "num_bikes_available": 2, "num_ebikes_available": 0}
    assert gbfs.parse_status({"data": {"stations": [known]}})["a"].ebikes_known


def test_capital_bikeshare_reads_no_vehicle_types(feeds):
    gbfs.client.snapshot()
    assert not any("vehicle_types" in url for url in feeds.calls)


def test_a_view_outside_pittsburgh_never_asks_pogoh(client, feeds, pogoh):
    data = client.get(DOCKS, {"bbox": VIEW, "operators": "cabi,pogoh"}).json()
    assert pogoh.calls == []
    assert data["credit"] == ["Capital Bikeshare"]
    assert {d["operator"] for d in data["docks"]} == {"cabi"}
    assert not micromobility.serves(micromobility.BY_ID["pogoh"], micromobility.parse_bbox(VIEW))


def test_a_pittsburgh_view_shows_pogoh_docks_credited_to_pogoh(client, feeds, pogoh):
    data = client.get(DOCKS, {"bbox": PITTSBURGH, "operators": "cabi,pogoh"}).json()
    assert data["availability"] == "live" and data["as_of"] == POGOH_NOW
    assert data["credit"] == ["POGOH"]
    assert {d["operator"] for d in data["docks"]} == {"pogoh"} and len(data["docks"]) == 4
    eliza = next(d for d in data["docks"] if d["id"] == "2")
    assert (eliza["classic"], eliza["ebikes"], eliza["docks"]) == (7, 3, 4)
    # Asked for nothing but the defaults: both, so Pittsburgh's docks show.
    default = client.get(DOCKS, {"bbox": PITTSBURGH}).json()
    assert {d["operator"] for d in default["docks"]} == {"pogoh"}
    # Capital Bikeshare alone: nothing of it is near Pittsburgh, and its feed is not asked.
    feeds.calls.clear()
    alone = client.get(DOCKS, {"bbox": PITTSBURGH, "operators": "cabi"}).json()
    assert alone["docks"] == [] and alone["credit"] == [] and feeds.calls == []
    assert alone["availability"] == "unavailable"


def test_pogoh_down_on_a_pittsburgh_view_is_unavailable(client, feeds, pogoh, monkeypatch):
    def down(url: str, timeout: float) -> bytes:
        raise gbfs.Unavailable("down")

    operator = micromobility.BY_ID["pogoh"]
    monkeypatch.setitem(
        micromobility._clients,
        "pogoh",
        gbfs.Gbfs(
            down,
            Clock(),
            discovery_url=operator.discovery_url or "",
            wall=lambda: float(POGOH_NOW),
            allowed=gbfs.hosts_only(operator.hosts),
        ),
    )
    data = client.get(DOCKS, {"bbox": PITTSBURGH, "operators": "cabi,pogoh"}).json()
    assert data["availability"] == "unavailable" and data["as_of"] is None
    assert data["docks"] == [] and data["credit"] == []


# --- Zoomed out: each system's name and totals ---------------------------------------------------

SYSTEMS = "/api/bikeshare/systems"
REGION = "-81,36,-74,42"


def test_zoomed_out_each_system_has_its_stations_and_the_bikes_to_take(client, feeds, pogoh):
    response = client.get(SYSTEMS, {"bbox": REGION, "operators": "cabi,pogoh,rva"})
    assert response.status_code == 200 and response["Cache-Control"] == "no-store"
    found = {s["operator"]: s for s in response.json()["systems"]}
    assert list(found) == ["cabi", "pogoh", "rva"]
    # The bikes are those of the docks' own labels, added up.
    docks = client.get(DOCKS, {"bbox": PITTSBURGH}).json()["docks"]
    assert found["pogoh"]["name"] == "POGOH" and found["pogoh"]["stations"] == len(docks)
    assert found["pogoh"]["bikes"] == sum(d["classic"] + d["ebikes"] for d in docks) > 0
    # Richmond's are places only: no count is made up.
    assert found["rva"]["stations"] > 0 and found["rva"]["bikes"] is None
    assert [s["counts"] for s in found.values()] == ["live", "live", "none"]


def test_a_system_is_named_in_the_view_and_counted_whole(client, feeds):
    whole = client.get(SYSTEMS, {"bbox": REGION, "operators": "cabi"}).json()["systems"][0]
    west = whole["lon"] - 0.0001
    part = client.get(SYSTEMS, {"bbox": f"-78,36,{west},39.5", "operators": "cabi"}).json()
    assert part["systems"][0]["lon"] <= west
    assert part["systems"][0]["stations"] == whole["stations"]
    assert part["systems"][0]["bikes"] == whole["bikes"]
    none = client.get(SYSTEMS, {"bbox": "-77.6,38.6,-77.59,38.61", "operators": "cabi"}).json()
    assert none["systems"] == []


def test_a_station_that_does_not_rent_adds_no_bikes(feeds):
    snapshot = gbfs.client.snapshot()
    view = micromobility.parse_bbox(REGION, any_size=True)
    before = micromobility.system_in(snapshot, view)
    status = next(
        s
        for s in snapshot.status.values()
        if s.bikes and s.renting and s.installed and not snapshot.reporting_stale(s)
    )
    shut = {**snapshot.status, status.station_id: replace(status, renting=False)}
    after = micromobility.system_in(replace(snapshot, status=shut), view)
    assert before.bikes - after.bikes == status.bikes and after.stations == before.stations


def test_a_system_says_when_its_counts_are_old_or_out_for_now(feeds):
    snapshot = gbfs.client.snapshot()
    view = micromobility.parse_bbox(REGION, any_size=True)
    assert micromobility.system_in(replace(snapshot, stale=True), view).counts == "stale"
    out = replace(snapshot, status=None, failed=frozenset({"station_status"}))
    assert micromobility.system_in(out, view).counts == "out"


def test_a_bad_view_is_refused_and_a_system_that_cannot_be_read_left_out(client, feeds):
    for params in ({"bbox": "1,2,3"}, {"bbox": REGION, "operators": "nope"}):
        assert client.get(SYSTEMS, params).status_code == 400
    feeds.down = True
    answer = client.get(SYSTEMS, {"bbox": REGION, "operators": "cabi,rva"}).json()
    assert [s["operator"] for s in answer["systems"]] == ["rva"]


@pytest.mark.parametrize(("month", "closed"), [(1, True), (6, False)])
def test_a_system_closed_for_the_winter_is_named_as_closed(client, db, monkeypatch, month, closed):
    monkeypatch.setattr(micromobility, "_today", lambda: date(2027, month, 15))
    answer = client.get(SYSTEMS, {"bbox": REGION, "operators": "chestertown,hershey"}).json()
    found = {s["operator"]: s["closed"] for s in answer["systems"]}
    assert found == {"chestertown": closed, "hershey": False}
