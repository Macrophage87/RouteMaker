"""State polygons from the extract's own boundaries, and each way's state
(pipeline.states; OWNER-DECISIONS 137: "From our OSM data (Recommended)")."""

from __future__ import annotations

from types import SimpleNamespace

import osmium
import pytest
from rebuild_fixtures import STATE_BOXES, add_state_boundaries

from pipeline import states
from pipeline.extract import close_writer

db = pytest.mark.django_db


def empty_extract(path):
    writer = osmium.SimpleWriter(str(path))
    try:
        writer.add_node(osmium.osm.mutable.Node(id=1, location=(-77.05, 38.90), tags={}, version=1))
    finally:
        close_writer(writer)


@pytest.fixture
def boundaries(tmp_path):
    source = tmp_path / "empty.osm.pbf"
    empty_extract(source)
    merged = tmp_path / "merged.osm.pbf"
    add_state_boundaries(source, merged)
    return merged


def way(osm_id, *coords):
    return SimpleNamespace(osm_id=osm_id, tags={}, coordinates=list(coords))


class TestRings:
    def test_member_ways_join_end_to_end_either_way_round(self) -> None:
        closed, dropped = states.rings([[1, 2, 3], [5, 4, 3], [5, 6, 1]])
        assert dropped == 0
        assert len(closed) == 1 and set(closed[0]) == {1, 2, 3, 4, 5, 6}
        assert closed[0][0] == closed[0][-1]

    def test_an_open_chain_is_dropped(self) -> None:
        # A relation cut by an extract: the ring never closes.
        assert states.rings([[1, 2, 3], [3, 4]]) == ([], 1)

    def test_two_rings(self) -> None:
        closed, dropped = states.rings([[1, 2, 3, 1], [7, 8, 9], [9, 7]])
        assert (len(closed), dropped) == (2, 0)


class TestBridgedRings:
    # A ring of about 390 km (1 degree of latitude by 1 of longitude near 39.5 N): corners 1 to 4,
    # node 6 is 2.2 km short of corner 3's side, node 5 is 2.6 km short of corner 1.
    AT = {
        1: (-76.0, 39.0),
        2: (-76.0, 40.0),
        3: (-75.0, 40.0),
        4: (-75.0, 39.0),
        5: (-75.97, 39.0),
        6: (-75.0, 39.98),
        7: (-75.5, 39.0),  # 43 km from node 1
        # a stray fragment about 2 km across, far from the ring
        8: (-70.0, 35.0),
        9: (-70.0, 35.01),
        10: (-70.02, 35.0),
        # a fragment lying in the 2.6 km gap between nodes 5 and 1
        11: (-75.979, 39.0),
        12: (-75.985, 39.003),
        13: (-75.991, 39.0),
    }
    SHORT = [[1, 2, 3, 6, 4, 5]]  # closes on itself with one 2.6 km bridge

    def test_a_short_gap_between_two_chains_is_closed(self) -> None:
        closed, dropped, gaps = states.rings_bridged([[1, 2, 3], [6, 4, 5]], self.AT)
        assert dropped == 0 and len(closed) == 1
        assert closed[0][0] == closed[0][-1] and set(closed[0]) == {1, 2, 3, 4, 5, 6}
        assert gaps == pytest.approx([2.2, 2.6], abs=0.1)

    def test_a_chain_that_nearly_closes_on_itself_is_closed(self) -> None:
        closed, dropped, gaps = states.rings_bridged(self.SHORT, self.AT)
        assert (len(closed), dropped, len(gaps)) == (1, 0, 1)
        assert closed[0] == [1, 2, 3, 6, 4, 5, 1]
        assert gaps[0] == pytest.approx(2.6, abs=0.1)

    def test_a_gap_over_the_limit_is_still_dropped(self) -> None:
        assert states.rings_bridged([[1, 2, 3, 4, 7]], self.AT) == ([], 1, [])
        assert states.rings_bridged(self.SHORT, self.AT, max_gap_km=1.0) == ([], 1, [])

    def test_an_end_without_a_location_is_not_bridged(self) -> None:
        at = {k: v for k, v in self.AT.items() if k != 5}
        assert states.rings_bridged(self.SHORT, at) == ([], 1, [])

    def test_a_lone_short_fragment_stays_dropped(self) -> None:
        # Its ends are 2 km apart, but the "ring" it would make is all bridge.
        assert states.rings_bridged([[8, 9, 10]], self.AT) == ([], 1, [])

    def test_a_closed_ring_and_a_stray_fragment_give_what_rings_gives(self) -> None:
        ways = [[1, 2, 3], [4, 3], [4, 1], [8, 9, 10]]
        assert states.rings_bridged(ways, self.AT) == (*states.rings(ways), [])
        assert states.rings(ways)[1] == 1

    def test_closed_rings_are_unchanged(self) -> None:
        for ways in ([[1, 2, 3], [4, 3], [4, 1]], [[1, 2, 3, 1], [8, 9, 10, 8]]):
            assert states.rings_bridged(ways, self.AT) == (*states.rings(ways), [])

    def test_one_failed_bridge_refuses_them_all(self) -> None:
        # A bridgeable chain beside one that cannot be (43 km): both are dropped as before.
        ways = [*self.SHORT, [1, 2, 3, 4, 7]]
        assert states.rings_bridged(ways, self.AT) == (*states.rings(ways), [])

    def test_a_bridge_that_crosses_its_ring_is_refused(self) -> None:
        at = {20: (0.0, 0.0), 21: (0.0, 0.05), 22: (0.05, 0.05), 23: (0.05, 0.0), 24: (0.03, 0.06)}
        chain = [[20, 21, 22, 23, 24]]
        # The closing chord 24 -> 20 crosses the edge 21 -> 22 (7 km, within the limit).
        assert states.rings_bridged(chain, at, max_gap_share=1.0) == ([], 1, [])
        assert states.rings_bridged(chain, {**at, 24: (0.02, -0.01)}, max_gap_share=1.0)[1] == 0

    def test_the_nearest_ends_join_before_a_chain_closes_on_itself(self) -> None:
        # Chain 1..5 would close on itself with a 2.6 km bridge, but a fragment lies in that
        # gap, 0.77 km from each end: the two short bridges win and the fragment is in the ring.
        closed, dropped, gaps = states.rings_bridged([*self.SHORT, [11, 12, 13]], self.AT)
        assert dropped == 0 and len(closed) == 1
        assert {11, 12, 13} <= set(closed[0])
        assert gaps == pytest.approx([0.77, 0.77], abs=0.1)

    def test_the_state_polygon_closes_a_short_gap(self, tmp_path, caplog) -> None:
        source = tmp_path / "gap.osm.pbf"
        writer = osmium.SimpleWriter(str(source))
        try:
            for nid in sorted(self.AT):
                lon, lat = self.AT[nid]
                writer.add_node(
                    osmium.osm.mutable.Node(id=nid, location=(lon, lat), tags={}, version=1)
                )
            writer.add_way(osmium.osm.mutable.Way(id=10, nodes=[1, 2, 3], tags={}, version=1))
            writer.add_way(osmium.osm.mutable.Way(id=11, nodes=[6, 4, 5], tags={}, version=1))
            writer.add_relation(
                osmium.osm.mutable.Relation(
                    id=20,
                    members=[("w", 10, "outer"), ("w", 11, "outer")],
                    tags={"boundary": "administrative", "admin_level": "4", "ISO3166-2": "US-PA"},
                    version=1,
                )
            )
        finally:
            close_writer(writer)
        with caplog.at_level("WARNING", logger="pipeline.states"):
            polygons = states.state_polygons(source)
        assert "PA" in polygons
        assert polygons["PA"].area > 0
        assert any("PA" in r.message and "bridged" in r.message for r in caplog.records)


def test_the_extracts_boundaries_become_one_polygon_a_state(boundaries) -> None:
    polygons = states.state_polygons(boundaries)
    assert set(polygons) == set(STATE_BOXES)
    west, east, south, north = STATE_BOXES["DC"]
    assert polygons["DC"].extent == pytest.approx((west, south, east, north))


def test_a_relation_without_a_state_code_is_ignored(tmp_path) -> None:
    source = tmp_path / "e.osm.pbf"
    empty_extract(source)
    add_state_boundaries(source, source, {"XX": (-1.0, 1.0, -1.0, 1.0)})
    assert set(states.state_polygons(source)) == {"XX"}
    assert states._state_code({"ISO3166-2": "GB-ENG"}) is None
    assert states._state_code({"ISO3166-2": "US-dc"}) == "DC"
    assert states._state_code({"ISO3166-2": "US-DC-001"}) is None


def test_an_inner_ring_is_a_hole(tmp_path) -> None:
    path = tmp_path / "hole.osm.pbf"
    writer = osmium.SimpleWriter(str(path))
    try:
        square = {
            1: (0.0, 0.0),
            2: (4.0, 0.0),
            3: (4.0, 4.0),
            4: (0.0, 4.0),
            5: (1.0, 1.0),
            6: (2.0, 1.0),
            7: (2.0, 2.0),
            8: (1.0, 2.0),
        }
        for node_id, location in square.items():
            writer.add_node(
                osmium.osm.mutable.Node(id=node_id, location=location, tags={}, version=1)
            )
        writer.add_way(osmium.osm.mutable.Way(id=1, nodes=[1, 2, 3, 4, 1], tags={}, version=1))
        writer.add_way(osmium.osm.mutable.Way(id=2, nodes=[5, 6, 7, 8, 5], tags={}, version=1))
        tags = {"boundary": "administrative", "admin_level": "4", "ISO3166-2": "US-DC"}
        writer.add_relation(
            osmium.osm.mutable.Relation(
                id=1, members=[("w", 1, "outer"), ("w", 2, "inner")], tags=tags, version=1
            )
        )
    finally:
        close_writer(writer)
    dc = states.state_polygons(path)["DC"]
    assert dc.area == pytest.approx(16.0 - 1.0)


@db
class TestWayStates:
    def test_each_way_takes_the_state_its_middle_vertex_is_in(self, boundaries) -> None:
        polygons = states.state_polygons(boundaries)
        ways = [
            way(1, (-77.05, 38.90), (-77.04, 38.90), (-77.03, 38.90)),  # the District
            way(2, (-76.95, 38.90), (-76.94, 38.90)),  # Virginia
            way(3, (-77.05, 39.00), (-77.04, 39.00)),  # Maryland
            way(4, (-76.50, 38.00), (-76.40, 38.00)),  # in no state
            way(5),  # no geometry
        ]
        placed = states.way_states(ways, polygons, required=("DC", "MD", "VA"))
        assert placed == {1: "DC", 2: "VA", 3: "MD"}

    def test_a_vertex_on_a_shared_boundary_takes_the_higher_default(self, boundaries) -> None:
        """Western and Eastern Avenues and Southern Avenue run on the District
        line; a middle vertex on it goes to Maryland (or Virginia), whose
        default is the higher reading."""
        polygons = states.state_polygons(boundaries)
        on_dc_va = way(1, (-77.00, 38.89), (-77.00, 38.90), (-77.00, 38.91))
        on_dc_md = way(2, (-77.06, 38.95), (-77.05, 38.95), (-77.04, 38.95))
        inside = way(3, (-77.05, 38.90), (-77.04, 38.90))
        placed = states.way_states([on_dc_va, on_dc_md, inside], polygons, required=("DC",))
        assert placed == {1: "VA", 2: "MD", 3: "DC"}

    def test_a_missing_required_state_refuses(self, boundaries) -> None:
        polygons = states.state_polygons(boundaries)
        del polygons["MD"]
        with pytest.raises(states.StatesMissing, match="no state polygon for MD"):
            states.way_states([way(1, (-77.05, 38.90))], polygons, required=("DC", "MD", "VA"))

    def test_a_required_state_holding_no_way_refuses(self, boundaries) -> None:
        polygons = states.state_polygons(boundaries)
        with pytest.raises(states.StatesMissing, match="no way placed in MD"):
            states.way_states(
                [way(1, (-77.05, 38.90)), way(2, (-76.95, 38.90))],
                polygons,
                required=("DC", "MD", "VA"),
            )

    def test_the_required_states_are_the_states_of_the_areas_built(self) -> None:
        """Every state of an area that is on is required (review 2026-12-02, R7): Florida's
        boundary failing to close stops a build with Florida in it, and West Virginia's
        stops every build, rather than reading their ways at the generic tables."""
        from conftest import REAL_REQUIRED_STATES

        assert REAL_REQUIRED_STATES is None, "None: the configured areas decide"
        assert states.required_states(("dc-baltimore",)) == ("DC", "MD", "VA", "WV")
        assert states.required_states(("dc-baltimore", "southwest-florida"))[-1] == "FL"

    def test_a_florida_build_refuses_when_florida_places_no_way(
        self, boundaries, monkeypatch
    ) -> None:
        monkeypatch.setattr(states, "REQUIRED_STATES", None)
        monkeypatch.setattr(states, "required_states", lambda areas=None: ("DC", "FL"))
        polygons = states.state_polygons(boundaries)
        with pytest.raises(states.StatesMissing, match="no state polygon for FL"):
            states.way_states([way(1, (-77.05, 38.90))], polygons)

    def test_every_area_state_has_its_law(self) -> None:
        """A new state is a law entry and an adapter: an area may not name a state the law
        table does not know."""
        from pipeline import source
        from routemaker import state_law

        for area_states in source.AREA_STATES.values():
            for state in area_states:
                assert state_law.law(state) is not None, state
                assert state in source.GEOFABRIK_REGION

    def test_boundary_rank_puts_the_higher_default_first(self) -> None:
        """The District's 20 ranks last; a state with no law entry (Ohio) reads the
        generic tables' 30, so it ranks before the District, not after it (R17)."""
        from routemaker.state_law import boundary_rank

        order = sorted(["DC", "OH", "VA", "MD", "WV", "FL"], key=boundary_rank)
        assert order[-1] == "DC"
        assert order.index("OH") < order.index("DC")
        assert order.index("MD") < order.index("VA")

    def test_a_placed_state_with_no_law_is_named(self) -> None:
        assert states.lawless_states({1: "DC", 2: "OH", 3: "KY", 4: "OH"}) == ["KY", "OH"]

    def test_chunks_cover_every_way(self, boundaries, monkeypatch) -> None:
        monkeypatch.setattr(states, "CHUNK", 2)
        polygons = states.state_polygons(boundaries)
        ways = [way(i, (-77.05 + i * 0.001, 38.90)) for i in range(7)]
        assert set(states.way_states(ways, polygons, required=("DC",))) == set(range(7))
