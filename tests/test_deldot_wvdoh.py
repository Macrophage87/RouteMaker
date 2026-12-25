"""DelDOT's and WVDOH's road layers, for the Maryland and Delaware and West Virginia areas.

Made-up records in the layers' own fields and values (DelDOT FirstMap `DE_Roadways_Main` 15
and 20 and `DE_Assets` 10; WVDOH `Publication_LRS` 63, 74, 70 and 2, read 2026-12-22): the
parse (`agency_roads.parse_deldot`, `parse_wvdoh`, `deldot_count`, `wvdoh_count`) and the
install (`--deldot`, `--wvdoh`, `--volume-source deldot|wvdoh`) read back with the production
loader.
"""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys

from rebuild_fixtures import REPO

from pipeline.run import ReferenceData
from routemaker import agency_roads as A

SCRIPT = REPO / "scripts" / "install_reference_data.py"

# Two carriageways of US 13 near Dover about 60 m apart, and one road recorded forward only.
US13_F = [[-75.5300, 39.1000], [-75.5300, 39.1400]]
US13_R = [[-75.5307, 39.1000], [-75.5307, 39.1400]]
SR4_F = [[-75.6000, 39.7000], [-75.6000, 39.7050]]
# US 119's two carriageways near Charleston, and a two-way county route.
US119_NB = [[-81.6000, 38.3000], [-81.6000, 38.3200]]
US119_SB = [[-81.6006, 38.3000], [-81.6006, 38.3200]]
CR_00 = [[-81.7000, 38.4000], [-81.7000, 38.4050]]


def feature(object_id: int, coordinates, **properties) -> dict:
    return {
        "type": "Feature",
        "geometry": {"type": "LineString", "coordinates": coordinates},
        "properties": {"OBJECTID": object_id, **properties},
    }


def write(path, features) -> str:
    path.write_text(json.dumps({"type": "FeatureCollection", "features": features}))
    return str(path)


def install(tmp_path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(SCRIPT), "--data-root", str(tmp_path / "data"), *args],
        capture_output=True,
        text=True,
    )


def script():
    spec = importlib.util.spec_from_file_location("install_reference_data", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def deldot_speed(limit: str, source: str, **more) -> dict:
    record = {"SPEED_LIMIT": limit, "VALUE_TEXT": source, "MAINT_RD": "00411"}
    record.update(more)
    return record


def deldot_lanes(lanes: str, status: str, road: str = "NC-00001-F", **more) -> dict:
    record = {
        "ROAD": road,
        "THRU_LANES": lanes,
        "DIVIDED_STATUS": status,
        "SURFACE_TYPE": "Asphalt",
    }
    record.update(more)
    return record


# -- DelDOT --------------------------------------------------------------------------------


def test_only_a_posted_or_resolved_delaware_limit_is_read() -> None:
    """The speed layer holds the Code's default and unsourced rows too: only a sign or a
    resolution is the road's own limit, so the default never wins over OSM's."""
    assert A.parse_deldot(deldot_speed("40", "Posted Signage")).speed_mph == {"posted": 40}
    assert A.parse_deldot(deldot_speed("35", "Resolution")).speed_mph == {"posted": 35}
    assert A.parse_deldot(deldot_speed("50", "Delaware Code")) is None
    assert A.parse_deldot(deldot_speed("25", "Unknown")) is None
    building = deldot_speed("45", "Posted Signage", ROAD_STATUS="Construction (build has ...)")
    assert A.parse_deldot(building) is None
    assert A.parse_deldot(deldot_speed("40", "Posted Signage")).agency == A.DELDOT_AGENCY


def test_delaware_lanes_are_read_by_record_kind() -> None:
    two_way = A.parse_deldot(deldot_lanes("2", "Bi-Directional"))
    assert A.lanes_per_direction(two_way) == 1
    paired = A.parse_deldot(deldot_lanes("2", "Divided"), other_recorded=True)
    assert A.lanes_per_direction(paired) == 2
    forward_only = A.parse_deldot(deldot_lanes("4", "Divided"))
    assert A.lanes_per_direction(forward_only) == 2
    # A one-way record's lanes are left to OSM; its surface is still read.
    one_way = A.parse_deldot(deldot_lanes("2", "Oneway"))
    assert one_way.lanes == {} and one_way.surface == "asphalt"
    # A toll plaza's or a junction's 20 is no count.
    assert A.parse_deldot(deldot_lanes("20", "Bi-Directional")).lanes == {}


def test_delaware_surfaces() -> None:
    def surface(value: str | None) -> str | None:
        facts = A.parse_deldot(deldot_lanes("", "Bi-Directional", SURFACE_TYPE=value))
        return facts.surface if facts else None

    assert surface("Composite") == "asphalt"
    assert surface("CRCP") == "concrete"
    assert surface("Surface Treated") == "chipseal"
    assert surface("Brick") == "bricks"
    assert surface(None) is None


def test_a_delaware_count_is_both_ways_dated_by_its_last_count() -> None:
    record = {"CURRENT_AADT": 51978, "CURRENT_YEAR": 2025, "YEAR_LAST_COUNTED": 2005}
    assert A.deldot_count(record) == (51978, 2005)
    assert A.deldot_count({"CURRENT_AADT": 900, "CURRENT_YEAR": 2025}) == (900, 2025)
    assert A.deldot_count({"CURRENT_AADT": 0}) is None


def test_delaware_layers_install_by_carriageway(tmp_path) -> None:
    speed = write(
        tmp_path / "deldot-speed.geojson",
        [
            feature(1, US13_F, **deldot_speed("55", "Posted Signage")),
            feature(2, US13_F, **deldot_speed("50", "Delaware Code")),
        ],
    )
    lanes = write(
        tmp_path / "deldot-lanes.geojson",
        [
            feature(1, US13_F, **deldot_lanes("2", "Divided", "NC-00001-F")),
            feature(2, US13_R, **deldot_lanes("2", "Divided", "NC-00001-R")),
            feature(3, SR4_F, **deldot_lanes("4", "Divided", "NC-00004-F")),
        ],
    )
    counts = write(
        tmp_path / "deldot-aadt.geojson",
        [feature(1, US13_F, CURRENT_AADT=51978, CURRENT_YEAR=2025, YEAR_LAST_COUNTED=2017)],
    )
    # A record in two boxes' files installs once.
    run = install(
        tmp_path,
        *("--deldot", speed, "--deldot", lanes, "--deldot", lanes),
        *("--volume", counts, "--volume-source", "deldot", "--aadt-property", "CURRENT_AADT"),
    )
    reference = tmp_path / "data" / "reference"
    assert (reference / "roadway.json").exists(), run.stderr
    blocks = ReferenceData.load_road_blocks(reference / "roadway.json")
    by_id = {block.feature_id: block.facts for block in blocks}
    assert set(by_id) == {"deldot-1-1-0", "deldot-2-1-0", "deldot-2-2-0", "deldot-2-3-0"}
    assert {facts.agency for facts in by_id.values()} == {A.DELDOT_AGENCY}
    assert by_id["deldot-1-1-0"].speed_mph == {"posted": 55}
    assert A.lanes_per_direction(by_id["deldot-2-1-0"]) == 2
    assert A.lanes_per_direction(by_id["deldot-2-2-0"]) == 2
    assert A.lanes_per_direction(by_id["deldot-2-3-0"]) == 2
    (row,) = json.loads((reference / "volume.json").read_text())
    assert (row["aadt"], row["year"], row["agency"], row["source"]) == (
        51978,
        2017,
        "deldot",
        "state",
    )


# -- WVDOH ---------------------------------------------------------------------------------


def wv(route: str = "01201190000NB", **more) -> dict:
    record = {"ROUTE_ID": route, "RH_TO_DATE": None, "LocError": "NO ERROR"}
    record.update(more)
    return record


def test_a_replaced_or_unplaced_wv_record_is_left_out() -> None:
    assert A.parse_wvdoh(wv(SPEED_LIMIT_MPH=45)).speed_mph == {"posted": 45}
    assert A.parse_wvdoh(wv(SPEED_LIMIT_MPH=45, RH_TO_DATE=1635418211000)) is None
    assert A.parse_wvdoh(wv(SPEED_LIMIT_MPH=45, LocError="ROUTE NOT FOUND")) is None
    assert A.wvdoh_count(wv(AADT=1600, RH_TO_DATE=1635418211000)) is None


def test_wv_lanes_are_the_road_s_total_on_a_carriageway_s_record_too() -> None:
    """Each direction's record repeats the road's total: I-79's NB and SB records say 4
    where it is two lanes each way, US 119's NB record says 2 on a two-lane road. Read
    once each way, not twice (they were read as 8 and 4)."""
    interstate = A.parse_wvdoh(wv("04100790000NB", NUM_THROUGH_LANES=4))
    assert interstate.lanes == {"total": 4, "composite": 4}
    assert A.lanes_per_direction(interstate) == 2
    two_lane = A.parse_wvdoh(wv(NUM_THROUGH_LANES=2))
    assert A.lanes_per_direction(two_lane) == 1
    whole = A.parse_wvdoh(wv("02000640000", NUM_THROUGH_LANES=2))
    assert whole.lanes == two_lane.lanes
    # A climbing lane's odd total reads up, as on the whole road's records.
    climbing = A.parse_wvdoh(wv("06100640000EB", NUM_THROUGH_LANES=5))
    assert climbing.lanes == {"total": 6, "composite": 5}
    assert A.parse_wvdoh(wv(NUM_THROUGH_LANES=0)) is None


def test_a_wv_divided_bridge_reads_two_lanes_each_way_not_four() -> None:
    """New River Gorge Bridge (US 19, Fayette County): two one-way carriageways, OSM
    lanes=2 on each, WVDOH's NB and SB records 4 each. Each carriageway reads two through
    lanes its way (the build read 4 each way)."""
    for direction in ("NB", "SB"):
        bridge = A.parse_wvdoh(wv(f"10000190000{direction}", NUM_THROUGH_LANES=4))
        assert bridge.lanes == {"total": 4, "composite": 4}
        assert A.lanes_per_direction(bridge) == 2


def test_wv_surfaces_follow_the_layer_s_domain() -> None:
    def surface(code: float) -> str | None:
        facts = A.parse_wvdoh(wv(SURFACE_TYPE=code))
        return facts.surface if facts else None

    assert surface(1.3) == "gravel"
    assert surface(2.2) == "chipseal"
    assert surface(3.0) == "concrete"
    assert surface(7.0) == "asphalt"
    assert surface(11.0) is None  # other


def test_a_wv_carriageway_count_is_the_road_s_and_takes_the_newer_one(tmp_path) -> None:
    """Each direction's record holds the road's count both ways: US 119's NB (2025) and SB
    (2020) records over one stretch carry 1,600 and 1,000, and Logan County's SB record
    of 98,000 (2020) lay under NB's 10,600 (2025) and was installed as 108,211. Where the
    other direction's record beside it is newer, the older one takes its count and year on
    its own line; neither is doubled or added to the other. A replaced record is not
    installed."""
    assert A.wvdoh_count(wv(AADT=1600, AADT_YEAR="2025")) == (1600, 2025)
    assert A.wvdoh_count(wv(AADT=1600, AADT_YEAR="2025"), (1000, 2020)) == (1600, 2025)
    older = wv("01201190000SB", AADT=1000, AADT_YEAR="2020")
    assert A.wvdoh_count(older, (1600, 2025)) == (1600, 2025)
    assert A.wvdoh_count(older, (1600, None)) == (1000, 2020)
    # The whole road's record has no other direction to take from.
    assert A.wvdoh_count(wv("02000640000", AADT=5000, AADT_YEAR="2024"), (9, 2025)) == (
        5000,
        2024,
    )
    path = tmp_path / "wvdoh-aadt-1.geojson"
    write(
        path,
        [
            feature(1, US119_NB, **wv("23201190000NB", AADT=10600, AADT_YEAR="2025")),
            feature(2, US119_SB, **wv("23201190000SB", AADT=98000, AADT_YEAR="2020")),
            feature(3, CR_00, **wv("02000640000", AADT=5000, AADT_YEAR="2024")),
            feature(4, CR_00, **wv("02000640000", AADT=4000, RH_TO_DATE=1552579433000)),
        ],
    )
    rows = script().volume_rows(path, "wvdoh", None, "AADT")
    by_line = {row["coordinates"][0][0]: (row["aadt"], row["year"]) for row in rows}
    # Both carriageways keep a line, the SB one carrying NB's 2025 count, not 98,000.
    assert by_line == {-81.6: (10600, 2025), -81.6006: (10600, 2025), -81.7: (5000, 2024)}


def test_a_wv_carriageway_partly_beside_the_newer_one_keeps_its_whole_line(tmp_path) -> None:
    """SB's 2020 record runs on 2.2 km past the end of NB's two records (2025 and 2024),
    which run beside 60% of it, enough to pair: SB's whole line is installed with the
    newest NB count and year, so the stretch with no NB record beside it keeps a count,
    and the year is NB's 2025, not a blend."""
    sb = [[-81.6006, 38.3000], [-81.6006, 38.3500]]
    nb_on = [[-81.6000, 38.3200], [-81.6000, 38.3300]]
    path = tmp_path / "wvdoh-aadt-1.geojson"
    write(
        path,
        [
            feature(1, US119_NB, **wv("23201190000NB", AADT=10600, AADT_YEAR="2025")),
            feature(2, nb_on, **wv("23201190000NB", AADT=12000, AADT_YEAR="2024")),
            feature(3, sb, **wv("23201190000SB", AADT=9800, AADT_YEAR="2020")),
        ],
    )
    module = script()
    rows = module.volume_rows(path, "wvdoh", None, "AADT")
    (south,) = [row for row in rows if row["coordinates"][0][0] == -81.6006]
    assert south["coordinates"] == sb
    assert (south["aadt"], south["year"]) == (10600, 2025)
    assert all(isinstance(row["year"], int) for row in rows)
    # NB beside a fifth of it, less than half: SB keeps its own count.
    far = [[-81.6006, 38.3000], [-81.6006, 38.4000]]
    write(
        path,
        [
            feature(1, US119_NB, **wv("23201190000NB", AADT=10600, AADT_YEAR="2025")),
            feature(3, far, **wv("23201190000SB", AADT=9800, AADT_YEAR="2020")),
        ],
    )
    rows = module.volume_rows(path, "wvdoh", None, "AADT")
    assert sorted((row["aadt"], row["year"]) for row in rows) == [(9800, 2020), (10600, 2025)]


def test_a_wv_county_stand_in_count_is_not_installed() -> None:
    """The 2021 records with an empty `REAL_ESTIMATE` and no `PREVIOUS_AADT` carry one
    figure per county (Kanawha's county routes all 4,200): not a count of the road."""
    stand_in = wv("20400010000", AADT=4200, AADT_YEAR="2021", REAL_ESTIMATE="")
    assert A.wvdoh_placeholder_count(stand_in)
    assert A.wvdoh_count(stand_in) is None
    counted = wv("20400010000", AADT=4200, AADT_YEAR="2021", REAL_ESTIMATE=None)
    assert A.wvdoh_count(counted) == (4200, 2021)
    later = wv("20400010000", AADT=4200, AADT_YEAR="2024", REAL_ESTIMATE="", PREVIOUS_AADT=4100)
    assert A.wvdoh_count(later) == (4200, 2024)


def test_wv_layers_install_and_load(tmp_path) -> None:
    speed = write(
        tmp_path / "wvdoh-speed-1.geojson", [feature(1, US119_NB, **wv(SPEED_LIMIT_MPH=55))]
    )
    lanes = write(
        tmp_path / "wvdoh-lanes-1.geojson",
        [
            feature(1, US119_NB, **wv(NUM_THROUGH_LANES=4)),
            feature(2, US119_SB, **wv("01201190000SB", NUM_THROUGH_LANES=4)),
            feature(3, CR_00, **wv("02000640000", NUM_THROUGH_LANES=2, RH_TO_DATE=1)),
        ],
    )
    surface = write(
        tmp_path / "wvdoh-surface-1.geojson",
        [feature(1, CR_00, **wv("02000640000", SURFACE_TYPE=2.2))],
    )
    run = install(
        tmp_path, "--wvdoh", speed, "--wvdoh", lanes, "--wvdoh", surface, "--wvdoh", lanes
    )
    reference = tmp_path / "data" / "reference"
    assert (reference / "roadway.json").exists(), run.stderr
    blocks = ReferenceData.load_road_blocks(reference / "roadway.json")
    by_id = {block.feature_id: block.facts for block in blocks}
    assert set(by_id) == {"wvdoh-1-1-0", "wvdoh-2-1-0", "wvdoh-2-2-0", "wvdoh-3-1-0"}
    assert {facts.agency for facts in by_id.values()} == {A.WVDOH_AGENCY}
    assert by_id["wvdoh-1-1-0"].speed_mph == {"posted": 55}
    assert A.lanes_per_direction(by_id["wvdoh-2-2-0"]) == 2
    assert by_id["wvdoh-3-1-0"].surface == "chipseal"


def test_both_are_state_layers_held_to_state_roads() -> None:
    assert {A.DELDOT_AGENCY, A.WVDOH_AGENCY} <= A.STATE_ROAD_AGENCIES


# Morgantown (western-md-pittsburgh, served and rated without WVDOH) and a line running from
# Davis (also served) west into Randolph County (the west-virginia area).
MORGANTOWN = [[-79.9600, 39.6300], [-79.9600, 39.6350]]
DAVIS_WEST = [[-79.4400, 39.0500], [-79.6000, 39.0500]]


def test_wv_rows_stay_off_ground_already_served(tmp_path) -> None:
    """A WVDOH box reaches western-md-pittsburgh's Morgantown and Davis: the install keeps a
    record near Charleston, drops one in Morgantown, and keeps only the west-virginia part of
    one crossing out of Davis, for road facts and counts alike."""
    module = script()
    assert module.clip_to_own_ground("wvdoh", US119_NB) == [US119_NB]
    assert module.clip_to_own_ground("wvdoh", MORGANTOWN) == []
    (piece,) = module.clip_to_own_ground("wvdoh", DAVIS_WEST)
    assert piece[-1] == DAVIS_WEST[-1] and -79.6 < piece[0][0] < -79.44
    # Agencies with no area of their own are installed wherever their files reach.
    assert module.clip_to_own_ground("vdot", MORGANTOWN) == [MORGANTOWN]
    speed = write(
        tmp_path / "wvdoh-speed-1.geojson",
        [
            feature(1, US119_NB, **wv(SPEED_LIMIT_MPH=55)),
            feature(2, MORGANTOWN, **wv("06100730000", SPEED_LIMIT_MPH=25)),
        ],
    )
    run = install(tmp_path, "--wvdoh", speed)
    reference = tmp_path / "data" / "reference"
    assert (reference / "roadway.json").exists(), run.stderr
    ids = {block.feature_id for block in ReferenceData.load_road_blocks(reference / "roadway.json")}
    assert ids == {"wvdoh-1-1-0"}
    counts = tmp_path / "wvdoh-aadt-1.geojson"
    write(
        counts,
        [
            feature(1, CR_00, **wv("02000640000", AADT=5000, AADT_YEAR="2024")),
            feature(2, MORGANTOWN, **wv("06100730000", AADT=9000, AADT_YEAR="2024")),
        ],
    )
    rows = module.volume_rows(counts, "wvdoh", None, "AADT")
    assert [row["aadt"] for row in rows] == [5000]


def test_a_maryland_section_in_two_box_files_is_installed_once(tmp_path) -> None:
    """MDOT SHA is fetched per box (home and Eastern Shore): a section in both files is one
    count line, and the home file's rows are what they were before the shore was fetched."""
    module = script()
    section = {"AADT": 12000, "AADT_2023": 11000, "LOC_ERROR": None}
    kent = [[-76.10, 38.97], [-75.95, 38.97]]
    annapolis = [[-76.49, 38.98], [-76.48, 38.98]]
    # Two parts of one section under one object id, in one file, stay two lines.
    home = write(
        tmp_path / "mdot-sha-aadt.geojson",
        [
            feature(7, kent, **section),
            feature(8, annapolis, **section),
            feature(8, kent, **section),
        ],
    )
    shore = write(tmp_path / "mdot-sha-aadt-shore.geojson", [feature(7, kent, **section)])
    alone = module.volume_rows(tmp_path / "mdot-sha-aadt.geojson", "mdot-sha", 2024, "AADT")
    seen: set = set()
    first = module.volume_rows(tmp_path / "mdot-sha-aadt.geojson", "mdot-sha", 2024, "AADT", seen)
    second = module.volume_rows(
        tmp_path / "mdot-sha-aadt-shore.geojson", "mdot-sha", 2024, "AADT", seen
    )
    assert first == alone and len(first) == 3
    assert second == []
    assert home and shore


def test_a_wv_carriageway_does_not_take_the_next_stretch_s_count(tmp_path) -> None:
    """NB (2020) lies beside SB's 5,200 (2020) for all but its last 20 m or so, where the next
    SB record, 24,000 (2025), begins: NB keeps its own 5,000."""
    nb = [[-81.6000, 38.3000], [-81.6000, 38.3900]]
    beside = [[-81.6006, 38.3000], [-81.6006, 38.3898]]
    onward = [[-81.6006, 38.3898], [-81.6006, 38.4300]]
    path = tmp_path / "wvdoh-aadt-1.geojson"
    write(
        path,
        [
            feature(1, nb, **wv("23201190000NB", AADT=5000, AADT_YEAR="2020")),
            feature(2, beside, **wv("23201190000SB", AADT=5200, AADT_YEAR="2020")),
            feature(3, onward, **wv("23201190000SB", AADT=24000, AADT_YEAR="2025")),
        ],
    )
    rows = script().volume_rows(path, "wvdoh", None, "AADT")
    (north,) = [row for row in rows if row["coordinates"][0][0] == -81.6]
    assert (north["aadt"], north["year"]) == (5000, 2020)
