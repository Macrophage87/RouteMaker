"""The road layers of the states from Pennsylvania to Maine and the Carolinas
(`routemaker.state_layers`).

Made-up records in the layers' own fields and values (read 2026-12-24), through the installer
(`--state-layer`) and back with the rebuild's own loader and matcher.
"""

from __future__ import annotations

import gzip
import json
import subprocess
import sys

import pytest
from rebuild_fixtures import REPO

from pipeline import agency_signals
from pipeline.conflation import RoadFeature, overlay_road_facts, road_facts_by_way
from pipeline.run import ReferenceData
from routemaker import agency_roads as A
from routemaker import state_layers as S

SCRIPT = REPO / "scripts" / "install_reference_data.py"
ROAD = [[-72.0, 42.0], [-72.0, 42.01]]
# The other side of a divided road, about 25 m west, and one about 125 m west.
BESIDE = [[-72.0003, 42.0], [-72.0003, 42.01]]
APART = [[-72.0015, 42.0], [-72.0015, 42.01]]
# The road going on past its end.
ON = [[-72.0, 42.01], [-72.0, 42.02]]


def feature(line, kind="LineString", **properties) -> dict:
    return {
        "type": "Feature",
        "geometry": {"type": kind, "coordinates": line},
        "properties": properties,
    }


def layer(tmp_path, name: str, *features: dict):
    path = tmp_path / f"{name}.geojson.gz"
    with gzip.open(path, "wt") as out:
        json.dump({"type": "FeatureCollection", "features": list(features)}, out)
    return path


def install(tmp_path, *args) -> subprocess.CompletedProcess:
    command = [sys.executable, str(SCRIPT), "--data-root", str(tmp_path / "data")]
    return subprocess.run([*command, *map(str, args)], capture_output=True, text=True)


def installed(tmp_path, name: str) -> list[dict]:
    return json.loads((tmp_path / "data" / "reference" / name).read_text())


def counts(tmp_path, name: str, *features: dict) -> list[tuple[int, int | None]]:
    accept = ["--accept-terms", name] if S.ROADS[name].terms else []
    done = install(tmp_path, "--state-layer", layer(tmp_path, name, *features), *accept)
    assert "wrote" in done.stdout, done.stderr
    return [(row["aadt"], row["year"]) for row in installed(tmp_path, "volume.json")]


def section(**more) -> dict:
    record = {
        "route_id": "R1",
        "begin_point": "0",
        "end_point": "0.1",
        "f_system": "4",
        "facility_type": "2",
        "speed_limit": "35",
        "through_lanes": "4",
        "ownership": "1",
        "line": {"type": "LineString", "coordinates": ROAD},
    }
    return {**record, **more}


# -- speeds: a filled default is not a posted limit


def test_pennsylvanias_filled_25_is_not_read() -> None:
    def speed(jurisdiction: str, limit: int):
        record = {"JURIS": jurisdiction, "SPEED_LIMIT": limit, "ST_RT_NO": "0019"}
        facts = S.road_facts("penndot-roadwayadmin", record)
        return facts.speed_mph if facts else None

    assert speed("1", 25) == speed("5", 25) == {"posted": 25}
    assert speed("4", 25) is None and speed("3", 25) is None
    assert speed("1", 0) is None


def test_a_speed_is_read_only_where_its_record_says_it_is_posted() -> None:
    def speed(name: str, **record):
        facts = S.road_facts(name, record)
        return facts.speed_mph.get("posted") if facts else None

    assert speed("mainedot-roads", speed_lim=45, speedsrc="Posted") == 45
    assert speed("mainedot-roads", speed_lim=45, speedsrc="Unposted") is None
    signed = {"CERT_NO": "100729-04"}
    assert speed("vtrans-speed", SPEED_LIMIT=40, **signed) == 40
    # Without a speed certificate the limit is VTrans' own default, filled in.
    assert speed("vtrans-speed", SPEED_LIMIT=50, SPEED_LIMIT_DEFAULT=50) is None
    assert speed("vtrans-speed", SPEED_LIMIT=50, CERT_NO=" ") is None
    zone = {"RECURRENT_SPEED_ZONE": "School Zone"}
    assert speed("vtrans-speed", SPEED_LIMIT=25, **zone, **signed) is None
    assert speed("vtrans-speed", SPEED_LIMIT=None, SPEED_LIMIT_DEFAULT=50) is None
    assert speed("ctdot-speed", SpeedLimit=30) == 30
    town = {"Roadway_Type": "Road", "Functional_Class": "17-Urban Major Collector"}
    assert speed("nysdot-roadway", Posted_Speed_Limit_MPH=40, **town) == 40
    assert speed("nysdot-roadway", Posted_Speed_Limit_MPH=55, **town) is None


def test_federal_speeds_leave_out_the_figures_that_are_defaults() -> None:
    def speed(state: str, **more):
        facts = S.hpms_facts(state, section(**more))
        return facts.speed_mph.get(A.REPORTED) if facts else None

    assert speed("nj") == 35
    assert speed("nj", speed_limit="999") is None and speed("nj", speed_limit="0") is None
    assert speed("me") is None
    assert speed("ri", speed_limit="25") == 25
    assert speed("ri", speed_limit="25", ownership="3") is None
    assert speed("ny", speed_limit="55", urban_id="63217") is None
    assert speed("ny", speed_limit="55", urban_id="99999") == 55
    assert speed("ny", speed_limit="55", urban_id="63217", f_system="3") == 55
    # Local roads, ramps and the other side's copy say nothing.
    assert S.hpms_facts("nj", section(f_system="7")) is None
    assert S.hpms_facts("nj", section(facility_type="4")) is None
    assert S.hpms_facts("nj", section(facility_type="6")) is None


class _Way:
    def __init__(self, **tags) -> None:
        self.osm_id, self.tags, self.coordinates = 1, tags, [tuple(p) for p in ROAD]
        self.name = None


def overlaid(way: _Way, *facts: A.RoadFacts):
    blocks = [RoadFeature(f"b{n}", way.coordinates, f, layer=str(n)) for n, f in enumerate(facts)]
    found, _ = road_facts_by_way([way], [(1, way.coordinates, False)], blocks)
    return overlay_road_facts([way], found).get(1)


def test_a_reported_speed_only_fills_a_gap_and_yields_to_a_posted_one() -> None:
    reported = S.hpms_facts("ct", section(speed_limit="45"))
    posted = S.road_facts("ctdot-speed", {"SpeedLimit": 30})
    empty = overlaid(_Way(highway="secondary"), reported)
    assert (empty.tags["maxspeed"], empty.sources["maxspeed"]) == ("45 mph", A.HPMS_AGENCY)
    tagged = overlaid(_Way(highway="secondary", maxspeed="35 mph"), reported)
    assert (tagged.tags["maxspeed"], tagged.sources["maxspeed"]) == ("35 mph", "osm")
    both = overlaid(_Way(highway="secondary", maxspeed="35 mph"), reported, posted)
    assert both.tags["maxspeed"] == "30 mph"


def test_speed_and_lanes_are_each_credited_to_the_record_that_gave_them() -> None:
    federal = S.hpms_facts("ct", section(speed_limit="45", through_lanes="4"))
    posted = S.road_facts("ctdot-speed", {"SpeedLimit": 30})
    for order in ((federal, posted), (posted, federal)):
        found = overlaid(_Way(highway="secondary"), *order)
        assert (found.tags["maxspeed"], found.sources["maxspeed"]) == ("30 mph", "ctdot")
        assert (found.tags["lanes:forward"], found.sources["lanes"]) == ("2", "hpms")


# -- lanes


def test_federal_lanes_only_fill_a_gap_and_yield_to_a_states() -> None:
    federal = S.hpms_facts("ny", section(through_lanes="6"))
    record = {"Direction": "0", "Roadway_Type": "Route"}
    record |= {"Travel_Lanes_Pr_Dir": 2, "Travel_Lanes_NonPr_Dir": 2}
    state = S.road_facts("nysdot-roadway", record)
    tagged = overlaid(_Way(highway="secondary", lanes="2"), federal)
    assert (tagged.tags["lanes"], tagged.sources["lanes"]) == ("2", "osm")
    assert "lanes:forward" not in tagged.tags
    both = overlaid(_Way(highway="secondary", lanes="2"), federal, state)
    assert (both.tags["lanes:forward"], both.sources["lanes"]) == ("2", "nysdot")
    # A one-way street alone is the whole road, whoever gave its speed.
    street = _Way(highway="secondary", oneway="yes")
    posted = S.road_facts("ctdot-speed", {"SpeedLimit": 30})
    assert overlaid(street, posted, S.hpms_facts("ct", section())).tags["lanes"] == "4"


def test_lanes_are_read_by_side() -> None:
    def each_way(facts) -> int | None:
        return A.lanes_per_direction(facts) if facts else None

    assert each_way(S.hpms_facts("nj", section(through_lanes="6"))) == 3
    assert each_way(S.hpms_facts("nj", section(through_lanes="2", facility_type="1"))) == 2
    assert not S.hpms_facts("nj", section(facility_type=None)).lanes

    def new_york(direction: str, primary, reverse, **more):
        record = {"Direction": direction, "Roadway_Type": "Route", **more}
        record |= {"Travel_Lanes_Pr_Dir": primary, "Travel_Lanes_NonPr_Dir": reverse}
        return each_way(S.road_facts("nysdot-roadway", record))

    assert new_york("0 - Undivided", 2, 2) == 2
    assert new_york("0 - Undivided", 2, None, One_Way="T") == 2
    assert new_york("0 - Undivided", 2, None) is None
    assert new_york("1 - Divided", 3, None) == new_york("2 - Divided", None, 3) == 3
    assert new_york("1 - Divided", 99, None) is None


def test_neighboring_federal_sections_that_say_the_same_are_one_line(tmp_path) -> None:
    middle, end = [-72.0, 42.01], [-72.0, 42.02]
    path = tmp_path / "hpms-nh.jsonl.gz"
    on = {"type": "LineString", "coordinates": [middle, end]}
    with gzip.open(path, "wt") as out:
        for record in (
            section(begin_point="0.1", line=on),
            section(),
            section(route_id="R2", speed_limit="50"),
        ):
            out.write(json.dumps(record) + "\n")
    install(tmp_path, "--state-layer", path)
    blocks = ReferenceData.load_road_blocks(tmp_path / "data" / "reference" / "roadway.json")
    assert [len(b.coordinates) for b in blocks] == [3, 2]
    assert {b.layer for b in blocks} == {"state-hpms"}


# -- counts: both directions together, real counts only


def test_vermonts_limited_access_sides_are_added(tmp_path) -> None:
    def side(line, route: str, count: int, station: str, status: str = "E") -> dict:
        return feature(
            line, ETE_ID=route, RouteType="I", AADT=count, ATRStation=station, Status=status
        )

    assert counts(
        tmp_path,
        "vtrans-aadt-limited",
        side(ROAD, "I089", 1000, "I089-NB-1-1"),
        side(BESIDE, "I089-S", 1200, "I089-SB-1-1"),
        side(ROAD, "I091", 500, "C026_NB"),  # an interstate's side alone: taken twice
        side(ROAD, "V289", 600, "S6D061_NB"),  # another road's: unread
        side(ROAD, "U007", 9000, "31120757-S"),  # the whole road's
        side(ROAD, "U004", 700, "X", status="H"),  # an average of its neighbors
    ) == [(2200, None), (2200, None), (1000, None), (9000, None)]


def test_maines_counts(tmp_path) -> None:
    def road(line, code: str, name: str, count: int, kind: str = "A", street=None) -> dict:
        return feature(
            line,
            prirtecode=code,
            prirtename=name,
            faadt=count,
            aadt_type=kind,
            strtname=street,
            townname="Lewiston",
        )

    assert counts(
        tmp_path,
        "mainedot-roads",
        road(ROAD, "0001X", "US 1", 4000),  # beside its southbound: one side
        road(BESIDE, "0001S", "US 1 SB", 3500),
        road(ROAD, "0002X", "US 2", 4000),  # no other side: the whole road
        road(ROAD, "0003X", "ST RTE 3", 4000),  # another side near, not beside: unread
        road(APART, "0003S", "ST RTE 3S", 100),
        road(ROAD, "0095S", "INT 95 SB", 5000),  # one side, its other not found
        road(ROAD, "0120271", "RD INV 01 20271", 45, kind="E"),  # an estimate
        road(ROAD, "0025B", "ST RTE 25B", 5000),  # a lettered route's two sides
        road(BESIDE, "025BE", "ST RTE 25BE", 5200),
        # One side alone of anything but an interstate: unread.
        road(ROAD, "0701X", "ST RTE 701 NB", 6000),
        road(ROAD, "0201S", "US 201 SB", 6100),
        road(ROAD, "0111E", "ST RTE 111E", 6200),
        # A route on two one-way streets is not a divided road, however near they run.
        road(ROAD, "0196X", "ST RTE 196", 6932, street="LISBON ST"),
        road(BESIDE, "0196S", "ST RTE 196S", 7834, street="CANAL ST"),
        # A town street with a number a side: unread, whichever side is an estimate.
        road(ROAD, "0120510", "RD INV 01 20510", 12851, street="RUSSELL ST"),
        road(BESIDE, "3202009", "RD INV 3202009", 12493, kind="E", street="RUSSELL ST"),
        # The street going on under another number, and another street beside, change nothing.
        road(ROAD, "0120380", "RD INV 01 20380", 800, street="OAK ST"),
        road(ON, "0120381", "RD INV 01 20381", 900, street="OAK ST"),
        road(BESIDE, "0120382", "RD INV 01 20382", 700, street="ELM ST"),
    ) == [
        (n, None) for n in (7500, 7500, 4000, 10000, 10200, 10200, 800, 900, 700)
    ]  # fmt: skip


def test_new_hampshires_counts(tmp_path) -> None:
    real, guess = "State or Local - Actual Count using TMG methods", "Estimated Count using"
    major = "Major DC, {}, 1-Way Counter"
    other = major.format("Non-Inventory Direction")

    def road(
        line, number: int, route: str, count: int, source: str, dual=None, street=None, station=None
    ):
        return feature(
            line,
            counter_id=station,
            street=street,
            unique_id=number,
            route_id=route,
            aadt=count,
            aadt_source=source,
            dual_carriageway_descr=dual,
        )

    assert counts(
        tmp_path,
        "nhdot-roads",
        road(ROAD, 1, "S0000101__", 9000, real, major.format("Inventory Direction")),
        road(BESIDE, 2, "S0000101_W", 8000, real, other),
        road(ROAD, 3, "U0000003__", 7000, real, "Minor DC, Inventory Direction, 2-Way Counter"),
        road(ROAD, 4, "L1__", 93, guess),
        # One side alone: an interstate's is taken twice, another road's left unread.
        road(ROAD, 5, "I0000093_S", 20000, real, other, "Interstate 93 South"),
        # One counter's figure on both sides may be half of the road or all of it: unread.
        road(ROAD, 7, "S0000016__", 42474, real, major.format("Inventory Direction"), station="9"),
        road(BESIDE, 8, "S0000016_S", 42474, real, other, station="9"),
        road(ROAD, 6, "T00000SP_S", 42474, real, other, "Spaulding Tpke South"),
    ) == [(17000, None), (17000, None), (7000, None), (40000, None)]


@pytest.mark.parametrize(
    ("name", "records", "expected"),
    [
        (
            "ctdot-aadt",
            [
                {"AADT_AADT_VALUE": 124600, "AADT_AADT_YEAR": "2025", "AADT_IIT_X_SECT": "COMB"},
                {"AADT_AADT_VALUE": 64400, "AADT_AADT_YEAR": "2025", "AADT_IIT_X_SECT": "LOG"},
            ],
            [(124600, 2025)],
        ),
        (
            "njdot-aadt",
            [{"CURRENT_AA": 8423, "CURRENT_YE": 2022}, {"CURRENT_AA": 0, "CURRENT_YE": 0}],
            [(8423, 2022)],
        ),
    ],
)
def test_counts_with_a_whole_road_record(tmp_path, name, records, expected) -> None:
    assert counts(tmp_path, name, *(feature(ROAD, OBJECTID=n, **r) for n, r in enumerate(records)))
    assert [(r["aadt"], r["year"]) for r in installed(tmp_path, "volume.json")] == expected


def test_new_yorks_state_layer_waits_for_its_terms(tmp_path) -> None:
    """Both sides repeat the whole road's count, so nothing is added; and the State's terms are
    the owner's to accept."""
    path = layer(
        tmp_path,
        "nysdot-roadway",
        feature(ROAD, OBJECTID=1, AADT_Current_Estimate=9000, AADT_Last_Actual_Count_Year=2022),
        feature(ROAD, OBJECTID=2, AADT_Current_Estimate=800, AADT_Last_Actual_Count_Year=None),
    )
    refused = install(tmp_path, "--state-layer", path)
    assert refused.returncode == 2 and "--accept-terms nysdot-roadway" in refused.stderr
    assert not (tmp_path / "data" / "reference").exists()
    install(tmp_path, "--state-layer", path, "--accept-terms", "nysdot-roadway")
    assert [(r["aadt"], r["year"]) for r in installed(tmp_path, "volume.json")] == [(9000, 2022)]


def test_a_road_layer_with_no_stated_terms_waits_for_the_owner(tmp_path) -> None:
    for name in (
        "vtrans-speed",
        "vtrans-aadt-other",
        "vtrans-aadt-limited",
        "nhdot-roads",
        "mainedot-roads",
    ):
        refused = install(tmp_path, "--state-layer", layer(tmp_path, name))
        assert refused.returncode == 2, name
        assert f"--accept-terms {name}" in refused.stderr


# -- signals


def test_signals_are_read_once_and_by_what_they_are(tmp_path) -> None:
    def point(lon: float, **properties) -> dict:
        return feature([lon, 40.0], "Point", **properties)

    files = [
        layer(
            tmp_path, "penndot-signals-2021",
            *(point(-75.0 - n / 100, TSAMS_SIGN=n, DEVICE_STA="Operational") for n in (1, 2)),
        ),
        layer(
            tmp_path, "penndot-signals-live",
            point(-75.01, TSAMS_ID="1", STATUS="Operational"),
            point(-75.03, TSAMS_ID="3", STATUS="Planned"),
        ),
        layer(
            tmp_path, "ctdot-intersections",
            feature(ROAD, INTS_INTER_ID="a", INTS_TRAFFIC_CONTROL="6"),
            feature(ROAD, INTS_INTER_ID="b", INTS_TRAFFIC_CONTROL="13"),
            feature(ROAD, INTS_INTER_ID="c", INTS_TRAFFIC_CONTROL="3"),
        ),
        layer(
            tmp_path, "mainedot-signals",
            point(-70.0, asset_sys_id=7, signal_beacon="Signal"),
            point(-70.1, asset_sys_id=8, signal_beacon="Beacon"),
        ),
    ]  # fmt: skip
    install(tmp_path, "--state-layer", *files)
    rows = installed(tmp_path, "signals.json")
    assert [(r["id"], r["source"], r["kind"]) for r in rows] == [
        ("penndot:1", "penndot", "signal"),
        ("penndot:2", "penndot-2021", "signal"),
        ("ctdot:a", "ctdot", "signal"),
        ("ctdot:b", "ctdot", "hawk"),
        ("mainedot:7", "mainedot", "signal"),
    ]
    assert (rows[2]["lon"], rows[2]["lat"]) == (-72.0, 42.005)
    # None is read until the owner confirms its terms.
    assert not agency_signals.load(tmp_path / "data" / "reference" / "signals.json")


# -- the option


def test_a_missing_file_is_named_before_anything_is_written(tmp_path) -> None:
    held = layer(tmp_path, "ctdot-speed", feature(ROAD, SpeedLimit=30))
    done = install(tmp_path, "--state-layer", held, "--hpms", tmp_path / "hpms-ct.jsonl.gz")
    assert done.returncode == 2 and "no such file: " in done.stderr
    assert "hpms-ct.jsonl.gz" in done.stderr and "ctdot-speed" not in done.stderr
    assert not (tmp_path / "data" / "reference").exists()


def test_a_file_is_known_by_its_layers_name(tmp_path) -> None:
    unknown = install(tmp_path, "--state-layer", layer(tmp_path, "nj-centerlines"))
    assert unknown.returncode == 2 and "no layer is named nj-centerlines" in unknown.stderr
    path = layer(tmp_path, "penndot-roadwayadmin")
    twice = install(tmp_path, "--state-layer", path, "--penndot", path)
    assert twice.returncode == 2 and "replace --penndot" in twice.stderr


# -- North Carolina and South Carolina


def nc_road(line, **more) -> dict:
    """One NCDOT Road Characteristics record: a two-way state road in a town."""
    record = {
        "RouteID": "40001301001",
        "RouteClass": "4",
        "RouteInventory": "0",
        "TravelDirection": "Both",
        "RouteMaintCode": "System",
        "FuncClass": 5,
        "BeginMp1": 0.0,
        "AADT": None,
        "AadtDate": None,
        "FcltyType": None,
        "SpeedLimit": 35,
        "SpeedLimitID": "1074321",
        "ThruLaneCount": 2,
    }
    return feature([line], "MultiLineString", **{**record, **more})


def test_north_carolinas_speed_is_posted_only_with_an_ordinance() -> None:
    def speed(identifier: str | None, **more):
        facts = S.road_facts(
            "ncdot-roads", nc_road(ROAD, SpeedLimitID=identifier, **more)["properties"]
        )
        return facts.speed_mph.get("posted") if facts else None

    assert speed("1074321") == 35
    # No ordinance on file: 35 in a town and 55 outside are filled in.
    assert speed("Statutory") is None and speed("Statutory", SpeedLimit=55) is None
    assert speed("3rd Party (from photo)") is None and speed(None) is None
    assert speed("1074321", RouteClass="9") is None  # a projected road

    def reported(limit: str, state: str = "nc"):
        return S.hpms_facts(state, section(speed_limit=limit)).speed_mph.get(A.REPORTED)

    assert reported("45") == 45 and reported("35") is None and reported("55") is None
    assert reported("35", "sc") == 35


def test_the_carolinas_lanes() -> None:
    def lanes(name: str, properties: dict):
        facts = S.road_facts(name, properties)
        return facts.lanes if facts else None

    def nc(**more):
        return lanes("ncdot-roads", nc_road(ROAD, SpeedLimit=None, **more)["properties"])

    assert nc(ThruLaneCount=4) == {"total": 4, "composite": 4}
    assert nc(ThruLaneCount=2, TravelDirection="One-way") == {"total": 4}
    assert nc(RouteMaintCode="Non-System") == {"total": 2, "composite": 2}
    assert nc(RouteMaintCode="Non-System", FuncClass=7) is None
    # South Carolina's total is both directions, on a divided road too; none left is one-way.
    assert lanes("scdot-lanes", {"Lanes_L": 2, "Lanes_R": 2, "Total_Lane": 4})["total"] == 4
    assert lanes("scdot-lanes", {"Lanes_L": 0, "Lanes_R": 2, "Total_Lane": 2}) == {"total": 4}


def test_south_carolinas_lowest_speeds_are_not_read() -> None:
    assert S.road_facts("scdot-speed", {"Regulatory": 25}).speed_mph == {"posted": 25}
    assert S.road_facts("scdot-speed", {"Regulatory": 15}) is None


def test_north_carolinas_short_records_are_joined(tmp_path) -> None:
    path = layer(
        tmp_path,
        "ncdot-roads",
        nc_road(ON, BeginMp1=0.7),
        nc_road(ROAD, SpeedLimitID="1070001"),  # another ordinance, the same limit
        nc_road(APART, RouteID="40001302001"),
        nc_road(BESIDE, RouteID="40001303001", SpeedLimit=45),
    )
    done = install(tmp_path, "--state-layer", path, "--accept-terms", "ncdot-roads")
    assert "wrote" in done.stdout, done.stderr
    rows = installed(tmp_path, "roadway.json")
    assert [row["coordinates"] for row in rows] == [[*ROAD, ON[1]], APART, BESIDE]
    assert len({row["id"] for row in rows}) == 3


def test_the_carolinas_counts(tmp_path) -> None:
    def road(line, count: int, begin: float = 0.0, **more):
        return nc_road(line, AADT=count, AadtDate="2025", BeginMp1=begin, **more)

    assert counts(
        tmp_path,
        "ncdot-roads",
        road(ROAD, 5000),
        road(ON, 5000, 0.7),
        # A divided road's count is the whole road's, on its inventory side alone.
        road(ROAD, 20000, RouteID="20000001001", TravelDirection="One-way"),
        road(BESIDE, 9000, RouteID="20400001001", RouteInventory="4"),
        # The second street of a couplet has its own.
        road(APART, 7000, RouteID="20400015001", RouteInventory="4", FcltyType="Couplet"),
        road(APART, 800, RouteID="80000015001", RouteClass="80"),
        road(APART, 800, RouteID="90000015001", RouteClass="9"),
    ) == [(20000, 2025), (7000, 2025), (5000, 2025), (800, 2025)]
    ramps = [row.get("ramp", False) for row in installed(tmp_path, "volume.json")]
    assert ramps == [False, False, False, True]
    assert counts(tmp_path, "scdot-aadt", feature(ROAD, FactoredAA=5100, FactoredA1=2025)) == [
        (5100, 2025)
    ]


def test_a_layer_of_lanes_alone_is_read(tmp_path) -> None:
    path = layer(tmp_path, "scdot-lanes", feature(ROAD, Lanes_L=1, Lanes_R=1, Total_Lane=2))
    install(tmp_path, "--state-layer", path, "--accept-terms", "scdot-lanes")
    (row,) = installed(tmp_path, "roadway.json")
    assert row["facts"]["lanes"] == {"total": 2, "composite": 2}


def test_the_carolinas_layers_wait_for_their_terms(tmp_path) -> None:
    for name in (
        "ncdot-roads", "ncdot-signals", "ncdot-intersections",
        "scdot-speed", "scdot-lanes", "scdot-aadt", "scdot-signals",
    ):  # fmt: skip
        refused = install(tmp_path, "--state-layer", layer(tmp_path, name))
        assert refused.returncode == 2 and f"--accept-terms {name}" in refused.stderr, name


def test_the_carolinas_signals(tmp_path) -> None:
    def point(number: int, **properties) -> dict:
        return feature([-80.0, 34.0 + number / 100], "Point", **properties)

    def crossing(number: int, source: str) -> dict:
        names = {"KeyIntersectionID": f"T{number}", "TrafficControlSource": source}
        return point(number, TrafficControlType=5, **names)

    spot = [[-81.0, 34.0]]
    files = [
        layer(
            tmp_path, "ncdot-signals",
            point(1, Signal="02-0186", Flasher="Flasher"),
            point(2, Signal="02-0187", Flasher="Signal"),
        ),
        layer(tmp_path, "ncdot-intersections", crossing(3, "NCDOT"), crossing(4, "Local")),
        layer(
            tmp_path, "scdot-signals",
            feature(spot, "MultiPoint", FID=1, Has_Signal="X", Has_Flashe=" "),
            feature(spot, "MultiPoint", FID=2, Has_Signal=" ", Has_Flashe="X"),
        ),
    ]  # fmt: skip
    accept = [a for f in files for a in ("--accept-terms", S.slug(f))]
    install(tmp_path, "--state-layer", *files, *accept)
    rows = installed(tmp_path, "signals.json")
    assert [row["id"] for row in rows] == ["ncdot:02-0187", "ncdot:T4", "scdot:1"]
    assert (rows[2]["lon"], rows[2]["lat"]) == (-81.0, 34.0)
    assert "scdot" in agency_signals.REPORT_ONLY
    assert not agency_signals.load(tmp_path / "data" / "reference" / "signals.json")


# -- Georgia and Florida (the fields and values read 2027-01-02)


@pytest.mark.parametrize(
    "name, kept, dropped",
    [
        (
            "hillsborough-posted-speed",
            [{"STREET": "Lithia Pinecrest Rd", "Speed_Limi": 45}],
            [{"STREET": "Lithia Pinecrest Rd", "Speed_Limi": 0}],
        ),
        (
            "miami-dade-streets",
            [
                {"SNAME": "SW 72ND AVE", "SPEEDLIMIT": 40, "CLASS": "3", "MAINTCODE": "CO"},
                {"SNAME": "SW 64TH CT", "SPEEDLIMIT": 25, "CLASS": "5", "MAINTCODE": "CO"},
            ],
            [
                # The local streets' default, one that agrees on half its miles, a state road.
                {"SNAME": "SW 64TH CT", "SPEEDLIMIT": 30, "CLASS": "5", "MAINTCODE": "CO"},
                {"SNAME": "SW 72ND AVE", "SPEEDLIMIT": 45, "CLASS": "3", "MAINTCODE": "CO"},
                {"SNAME": "SW 8TH ST", "SPEEDLIMIT": 40, "CLASS": "2", "MAINTCODE": "SR"},
            ],
        ),
        (
            "palm-beach-streets",
            [{"STREET": "Jog Rd", "SPEED_LIM": 45, "RESP_AUTH": "COUNTY"}],
            [
                {"STREET": "Jog Rd", "SPEED_LIM": 35, "RESP_AUTH": "COUNTY"},
                {"STREET": "Any Ln", "SPEED_LIM": 30, "RESP_AUTH": "PRI"},
                {"STREET": "Any St", "SPEED_LIM": 50, "RESP_AUTH": "MUN"},
            ],
        ),
        (
            "orlando-streets",
            [{"FullStreetName": "EDGEWATER DR", "Speed": 35}],
            [{"FullStreetName": "ANY ST", "Speed": 25}, {"FullStreetName": "I 4", "Speed": 55}],
        ),
        (
            "st-pete-streets",
            [
                {"FULLNAME": "CENTRAL AVE", "SPEEDLIMIT": "30", "ROADTYPE": "ARTERIAL"},
                {"FULLNAME": "4TH AVE N", "SPEEDLIMIT": "25", "ROADTYPE": "RESIDENTIAL"},
            ],
            [{"FULLNAME": "4TH AVE N", "SPEEDLIMIT": "30", "ROADTYPE": "RESIDENTIAL"}],
        ),
    ],
)
def test_florida_s_street_files_fill_gaps_without_their_defaults(
    tmp_path, name, kept, dropped
) -> None:
    files = [feature(ROAD, **properties) for properties in [*kept, *dropped]]
    install(tmp_path, "--state-layer", layer(tmp_path, name, *files))
    rows = installed(tmp_path, "roadway.json")
    speed = S.FLORIDA_STREETS[name].speed
    assert [r["facts"]["speed_mph"] for r in rows] == [{A.REPORTED: int(p[speed])} for p in kept]
    # Matched apart from the state's own record, which covers some of the same streets.
    assert {r["layer"] for r in rows} == {S.ROADS[name].agency} <= A.GAP_AGENCIES
    assert all(r["facts"]["name"] for r in rows)


def test_a_florida_county_s_limit_yields_to_osm_s_and_needs_the_street_s_name(tmp_path) -> None:
    record = feature(ROAD, STREET="Bloomingdale Ave", Speed_Limi=45)
    install(tmp_path, "--state-layer", layer(tmp_path, "hillsborough-posted-speed", record))
    blocks = ReferenceData.load_road_blocks(tmp_path / "data" / "reference" / "roadway.json")

    def limit(**tags) -> str | None:
        way = _Way(highway="secondary", **tags)
        way.name = tags["name"]
        found, _ = road_facts_by_way([way], [(1, way.coordinates, False)], blocks)
        overlay = overlay_road_facts([way], found).get(1)
        return (overlay.tags if overlay else way.tags).get("maxspeed")

    assert limit(name="Bloomingdale Avenue") == "45 mph"
    assert limit(name="Bloomingdale Avenue", maxspeed="40 mph") == "40 mph"
    assert limit(name="Bell Shoals Road") is None


def test_georgia_s_counts_are_the_ones_counted_that_year(tmp_path) -> None:
    def road(aadt: int, mark: str = "A", kind: int = 2, system: int = 4) -> dict:
        return feature(
            ROAD, aadt=aadt, aadt_vt=mark, data_year=2025, facility_type=kind, f_system=system
        )

    assert counts(
        tmp_path, "gdot-hpms-counts-2025",
        road(8100), road(9100, mark="B"), road(700, kind=4), road(2250, system=7),
        road(0), road(5100, kind=1),
    ) == [(8100, 2025), (5100, 2025)]  # fmt: skip


def test_georgia_s_2023_counts_need_their_terms_accepted(tmp_path) -> None:
    def road(aadt: int, kind: str = "Actual", error: str = "NO ERROR") -> dict:
        return feature(ROAD, AADT=aadt, YEAR=2023, Statistics_Type=kind, LOC_ERROR=error)

    refused = install(tmp_path, "--state-layer", layer(tmp_path, "gdot-aadt-2023", road(8100)))
    assert refused.returncode == 2 and "--accept-terms gdot-aadt-2023" in refused.stderr
    assert counts(
        tmp_path, "gdot-aadt-2023",
        road(8100), road(9100, "Estimated"), road(900, "Calculated"),
        road(700, error="ZERO LENGTH EXTENT"),
    ) == [(8100, 2023)]  # fmt: skip


def test_georgia_s_and_florida_s_signals(tmp_path) -> None:
    def point(lon: float, **properties) -> dict:
        return feature([lon, 27.0], "Point", **properties)

    table, kinds = "ENG.SIGNAL_DATA.", "ENG.SIGNAL_TYPE_DESC_LOOKUP.SIG_TYP_DESC"
    files = [
        layer(
            tmp_path, "fdot-signals",
            *(point(-80 - n / 100, FID=n, VALUE_=f"0{n}") for n in range(1, 6)),
            point(-80.1, FID=6, VALUE_="N/A"),
        ),
        layer(
            tmp_path, "miami-dade-signals",
            point(-80.2, ASSETID="4", ASSETTYPE=1, CNSTRSTAT=3),
            point(-80.3, ASSETID="5", ASSETTYPE=1, CNSTRSTAT=6),
            point(-80.4, ASSETID="6", ASSETTYPE=2, CNSTRSTAT=3),
        ),
        layer(
            tmp_path, "palm-beach-signals",
            *(
                feature(
                    [[-80.05, 26.0 + n / 100]], "MultiPoint",
                    **{f"{table}INT_NO": n, f"{table}SIGNAL_STATUS": status, kinds: kind},
                )
                for n, status, kind in (
                    (1, "ACTIVE", "FULL SIGNAL"),
                    (2, "MAINTAINED BY OTHERS", "MID BLOCK PEDESTRIAN SIGNAL"),
                    (3, "PROPOSED", "FULL SIGNAL"),
                    (4, "ACTIVE", "SCHOOL ZONE FLASHERS"),
                )
            ),
        ),
        layer(
            tmp_path, "orange-signals",
            point(-81.3, FID=1, Type="Orlando traffic signal"),
            point(-81.4, FID=2, Type="Flashing Beacon"),
        ),
        layer(
            tmp_path, "atlanta-signals",
            point(-84.3, GLOBALID="a", PHB="Yes"), point(-84.4, GLOBALID="b", PHB=None),
        ),
    ]  # fmt: skip
    refused = install(tmp_path, "--state-layer", *files)
    assert refused.returncode == 2 and "--accept-terms atlanta-signals" in refused.stderr
    install(tmp_path, "--state-layer", *files, "--accept-terms", "atlanta-signals")
    assert [(r["id"], r["kind"]) for r in installed(tmp_path, "signals.json")] == [
        ("fdot:2", "signal"), ("fdot:3", "hawk"), ("fdot:5", "signal"),
        ("fl-miami-dade:4", "signal"),
        ("fl-palm-beach:1", "signal"), ("fl-palm-beach:2", "hawk"),
        ("fl-orange:1", "signal"),
        ("ga-atlanta:a", "hawk"), ("ga-atlanta:b", "signal"),
    ]  # fmt: skip
    # Florida's are public records; Atlanta's are not read until the owner confirms its terms.
    read = agency_signals.load(tmp_path / "data" / "reference" / "signals.json")
    assert {s.source for s in read} == {"fdot", "fl-miami-dade", "fl-palm-beach", "fl-orange"}
