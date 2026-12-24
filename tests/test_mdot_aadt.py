"""Maryland's traffic counts (FOLLOWUP-MDOT-AADT, OWNER-DECISIONS 429).

The fixture is hand-made in the shape MDOT SHA's AADT Segments layer has (its
field list read from the service's metadata on 2026-10-11): `AADT` the current
year both ways, `AADT_<year>` the earlier years, `LOC_ERROR` "NO ERROR". The
MD 185 row carries the count the layer showed that day for the stretch from the
DC line to MD 410 (OBJECTID 161492, 39,141), so the test reads like the case it
is for. Nothing here downloads anything: the real layer arrives at rebuild time.
"""

from __future__ import annotations

import json
import math
import subprocess
import sys
from pathlib import Path

import pytest

from pipeline.conflation import AgencyFeature, conflate, share_with_carriageways
from pipeline.extract import Way
from routemaker import divided, mdot_aadt

REPO = Path(__file__).resolve().parents[1]
SCRIPT = REPO / "scripts" / "install_reference_data.py"


def mdot_feature(object_id: int, coordinates, aadt, loc_error="NO ERROR", **extra) -> dict:
    properties = {
        "OBJECTID": object_id,
        "ROADNAME": "CONNECTICUT AVE",
        "ID_PREFIX": "MD",
        "ID_RTE_NO": 185,
        "STATION_DESC": "MD185-.10 MI S OF MD410",
        "AADT_2015": 38000,
        "AADT_2022": 37100,
        "AADT_2023": 38200,
        "AADT": aadt,
        "AAWDT_2023": 41000,
        "LOC_ERROR": loc_error,
        **extra,
    }
    return {
        "type": "Feature",
        "id": object_id,
        "properties": properties,
        "geometry": {"type": "LineString", "coordinates": coordinates},
    }


class TestTheYearAndTheRows:
    def test_the_current_count_is_the_year_after_the_newest_dated_field(self) -> None:
        # The layer's description, 2026-10-11: "This data is for the year 2024",
        # with AADT_2015 ... AADT_2023 beside it.
        names = ["OBJECTID", "AADT_2015", "AADT_2023", "AADT", "AAWDT_2023"]
        assert mdot_aadt.current_year(names) == 2024

    def test_weekday_and_text_fields_do_not_date_it(self) -> None:
        assert mdot_aadt.current_year(["AAWDT_2030", "AADT_2030_ANNO", "AADT"]) is None

    @pytest.mark.parametrize(
        ("aadt", "flag", "ok"),
        [
            (39141, "NO ERROR", True),
            (39141, None, True),
            (39141, "no error ", True),
            (39141, "LOCATION ERROR", False),
            (0, "NO ERROR", False),
            (None, "NO ERROR", False),
            ("n/a", "NO ERROR", False),
        ],
    )
    def test_a_row_is_used_only_with_a_count_and_a_placed_line(self, aadt, flag, ok) -> None:
        assert mdot_aadt.usable({"AADT": aadt, "LOC_ERROR": flag}) is ok


def install(tmp_path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(SCRIPT), "--data-root", str(tmp_path / "data"), *args],
        capture_output=True,
        text=True,
    )


class TestTheInstall:
    def write(self, tmp_path) -> str:
        layer = tmp_path / "mdot-sha-aadt.geojson"
        features = [
            mdot_feature(161492, [[-77.0773, 38.9680], [-77.0775, 38.9879]], 39141),
            mdot_feature(2, [[-77.0, 39.0], [-77.0, 39.01]], 5000, loc_error="LOCATION ERROR"),
            mdot_feature(3, [[-77.1, 39.0], [-77.1, 39.01]], 0),
        ]
        layer.write_text(json.dumps({"type": "FeatureCollection", "features": features}))
        return str(layer)

    def test_the_rows_are_marylands_dated_and_the_misplaced_ones_left_out(self, tmp_path) -> None:
        done = install(tmp_path, "--volume", self.write(tmp_path), "--volume-source", "mdot-sha")
        assert "unknown --volume-source" not in done.stderr, done.stderr
        assert "2 rows not installed" in done.stdout
        (row,) = json.loads((tmp_path / "data" / "reference" / "volume.json").read_text())
        assert row["aadt"] == 39141
        assert row["agency"] == "mdot-sha" and row["source"] == "state"
        assert row["year"] == 2024, "read from the layer's fields, not typed"
        assert row["id"].startswith("mdot-sha-mdot-sha-aadt-161492-")

    def test_a_typed_year_still_wins(self, tmp_path) -> None:
        install(
            tmp_path,
            "--volume", self.write(tmp_path), "--volume-source", "mdsha", "--volume-year", "2023",
        )  # fmt: skip
        (row,) = json.loads((tmp_path / "data" / "reference" / "volume.json").read_text())
        assert row["year"] == 2023

    def test_another_agencys_rows_are_not_filtered_on_marylands_flag(self, tmp_path) -> None:
        install(tmp_path, "--volume", self.write(tmp_path), "--volume-source", "vdot")
        rows = json.loads((tmp_path / "data" / "reference" / "volume.json").read_text())
        # VDOT's layer has no LOC_ERROR, so the misplaced row stays; its zero count does not
        # (#1608: a non-positive count is skipped for every agency, not only Maryland's).
        assert len(rows) == 2
        assert all(row["aadt"] > 0 for row in rows)
        assert {row["year"] for row in rows} == {None}


# Two one-way carriageways of one street, about 80 ft (24 m) apart (0.00028 deg
# of longitude at 39 N), one running north and one south, and a count line drawn
# between them. MD 185 north of Chevy Chase Circle has this shape.
WEST = [(-77.07760, 38.9700), (-77.07760, 38.9790)]
EAST = [(-77.07732, 38.9790), (-77.07732, 38.9700)]
MIDDLE = [(-77.07746, 38.9700), (-77.07746, 38.9790)]


def carriageway(osm_id, coordinates, name="Connecticut Avenue", highway="primary") -> Way:
    return Way(
        osm_id=osm_id,
        tags={"highway": highway, "name": name, "oneway": "yes"},
        node_ids=list(range(len(coordinates))),
        coordinates=list(coordinates),
    )


def count(agency: str, aadt: int = 39141) -> AgencyFeature:
    return AgencyFeature(
        feature_id=f"{agency}-1", coordinates=MIDDLE, aadt=aadt, source="state", year=2024,
        agency=agency,
    )  # fmt: skip


class TestBothCarriageways:
    def shared(self, ways, agency, agencies=(mdot_aadt.AGENCY,)):
        result = conflate([(w.osm_id, w.coordinates, False) for w in ways], [count(agency)])
        added = share_with_carriageways(
            result,
            divided.count_sides(ways),
            {w.osm_id: w.name for w in ways},
            agencies,
        )
        return result, added

    def test_the_carriageway_conflation_turned_away_takes_marylands_count(self) -> None:
        ways = [carriageway(1, WEST), carriageway(2, EAST)]
        result, added = self.shared(ways, mdot_aadt.AGENCY)
        assert len(result.matched) == 1, "conflation alone counts one carriageway"
        (other,) = {1, 2} - set(result.matched)
        assert set(added) == {other}
        assert added[other].aadt == 39141 and added[other].agency == "mdot-sha"

    @pytest.mark.parametrize("agency", ["vdot", "ddot"])
    def test_virginias_and_dcs_counts_reach_the_other_carriageway_too(self, agency) -> None:
        # The owner, 2026-10-31: the same rule in every state, not Maryland only.
        ways = [carriageway(1, WEST), carriageway(2, EAST)]
        result, added = self.shared(ways, agency, agencies=(mdot_aadt.AGENCY, "vdot", "ddot"))
        (other,) = {1, 2} - set(result.matched)
        assert set(added) == {other}
        assert added[other].aadt == 39141 and added[other].agency == agency

    def test_a_road_counted_along_several_lines_reaches_both_carriageways(self) -> None:
        # Three VDOT count lines along the road, none covering half of either
        # carriageway: the counts-along pass places them, and the carriageway
        # whose claim fails still takes the road's count.
        ways = [carriageway(1, WEST), carriageway(2, EAST)]
        lines = [
            AgencyFeature(
                feature_id=f"vdot-{i}",
                coordinates=[
                    (MIDDLE[0][0], 38.9700 + 0.003 * i),
                    (MIDDLE[0][0], 38.9730 + 0.003 * i),
                ],
                aadt=20_000 + i,
                source="state",
                year=2024,
                agency="vdot",
            )  # fmt: skip
            for i in range(3)
        ]
        result = conflate(
            [(w.osm_id, w.coordinates, False) for w in ways], lines, along_agencies={"vdot"}
        )
        added = share_with_carriageways(
            result, divided.count_sides(ways), {w.osm_id: w.name for w in ways}, {"vdot"}
        )
        assert set(result.matched) | set(added) == {1, 2}
        (other,) = set(added)
        assert added[other].aadt == result.matched[({1, 2} - {other}).pop()].aadt

    def test_an_agency_left_off_the_list_is_left_as_conflation_placed_it(self) -> None:
        ways = [carriageway(1, WEST), carriageway(2, EAST)]
        _result, added = self.shared(ways, "vdot")
        assert added == {}

    def test_both_sides_of_a_divided_residential_street_take_it(self) -> None:
        # Eaglehead Drive and Girdwood Road, Maryland: residential, one side uncounted.
        ways = [carriageway(i, line, highway="residential") for i, line in ((1, WEST), (2, EAST))]
        assert divided.carriageways(ways) == set(), "still no divided road to the stress reading"
        result, added = self.shared(ways, mdot_aadt.AGENCY)
        assert set(result.matched) | set(added) == {1, 2}

    @pytest.mark.parametrize("lane_line", [WEST, WEST[::-1]], ids=["same way", "against it"])
    def test_a_service_lane_beside_its_main_road_does_not(self, lane_line) -> None:
        # East-West Highway: a residential lane beside the two sides of a primary road.
        def moved(line, east):
            return [(x + east, y) for x, y in line]

        lane = carriageway(3, moved(lane_line, -0.00012), highway="residential")
        ways = [carriageway(1, WEST), carriageway(2, EAST), lane]
        assert divided.count_sides(ways) == {1, 2}
        result, added = self.shared(ways, mdot_aadt.AGENCY)
        assert 3 not in added and set(result.matched) | set(added) == {1, 2}

    def test_a_split_street_whose_class_changes_partway_keeps_both_sides(self) -> None:
        # Wilson Point Road: a busier-class half overlaps the residential one's first 100 m.
        ways = [
            carriageway(1, WEST, highway="residential"),
            carriageway(2, EAST, highway="residential"),
            carriageway(3, [(EAST[0][0], 38.9709), (EAST[0][0], 38.9690)], highway="tertiary"),
        ]
        assert 1 in divided.count_sides(ways)

    def test_both_sides_of_a_short_split_round_an_island_take_it(self) -> None:
        # About 60 m, joined at both ends: Merrimac Drive's and Spencer Road's shape.
        south, north = (-77.07746, 38.9700), (-77.07746, 38.9706)
        west = [south, (-77.07753, 38.9702), (-77.07753, 38.9704), north]
        east = [north, (-77.07739, 38.9704), (-77.07739, 38.9702), south]
        ways = [carriageway(1, west), carriageway(2, east)]
        assert divided.carriageways(ways) == set()
        result, added = self.shared(ways, mdot_aadt.AGENCY)
        assert set(result.matched) | set(added) == {1, 2}

    def test_a_way_of_another_name_alongside_does_not_take_it(self) -> None:
        ways = [carriageway(1, WEST), carriageway(2, EAST, name="Service Drive")]
        result, added = self.shared(ways, mdot_aadt.AGENCY)
        assert added == {}, (result.matched, added)

    def test_a_two_way_road_beside_it_is_not_a_carriageway(self) -> None:
        two_way = Way(
            osm_id=2,
            tags={"highway": "primary", "name": "Connecticut Avenue"},
            node_ids=[0, 1],
            coordinates=list(EAST),
        )
        _result, added = self.shared([carriageway(1, WEST), two_way], mdot_aadt.AGENCY)
        assert added == {}


class TestCutAtJunctions:
    """A section's count stops at a busy junction either side of its station (Bucklodge Road
    took Barnesville Road's 5,641 from past such a junction; the methodology audit, area 04)."""

    MILE = 1609.344 / (111_320.0 * math.cos(math.radians(39.0)))

    def section(self, count, begin=0.0, end=3.0, station=0.5, route=117):
        line = [(-77.4 + begin * self.MILE, 39.0), (-77.4 + end * self.MILE, 39.0)]
        props = {
            "AADT": count,
            "ID_PREFIX": "MD",
            "ID_RTE_NO": route,
            "COUNTY_DESC": "MONTGOMERY",
            "BEGIN_SECTION": begin,
            "END_SECTION": end,
            "ID_MP": station,
        }
        return line, props

    def side_road(self, count, at_mile=1.5):
        x = -77.4 + at_mile * self.MILE
        return [(x, 39.0), (x, 39.01)], {"AADT": count, "ID_PREFIX": "CO", "ID_RTE_NO": 9}

    def test_a_busy_junction_ends_the_count(self) -> None:
        cut = mdot_aadt.cut_at_junctions([self.section(5641), self.side_road(3000)])
        assert cut[0][0] == pytest.approx((-77.4, 39.0))
        assert cut[0][-1][0] == pytest.approx(-77.4 + 1.5 * self.MILE, abs=1e-6)
        assert len(cut[1]) == 2  # the side road has no junction of its own

    def test_a_quiet_junction_does_not(self) -> None:
        cut = mdot_aadt.cut_at_junctions([self.section(5641), self.side_road(800)])
        assert cut[0][-1][0] == pytest.approx(-77.4 + 3 * self.MILE)

    def test_a_station_that_cannot_be_placed_keeps_the_whole_line(self) -> None:
        line, props = self.section(5641)
        props = {**props, "ID_MP": None}
        cut = mdot_aadt.cut_at_junctions([(line, props), self.side_road(3000)])
        assert cut[0][-1][0] == pytest.approx(-77.4 + 3 * self.MILE)
