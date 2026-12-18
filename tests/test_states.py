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
    # Nodes 1-4 a square about 1 km a side near Marcus Hook; node 5 is 0.3 km past node 4.
    AT = {
        1: (-75.40, 39.800),
        2: (-75.40, 39.809),
        3: (-75.39, 39.809),
        4: (-75.39, 39.800),
        5: (-75.3897, 39.800),
        6: (-75.20, 39.800),  # about 16 km east of node 4
    }

    def test_a_short_gap_between_two_chains_is_closed(self) -> None:
        closed, dropped, gaps = states.rings_bridged([[1, 2, 3], [4, 5]], self.AT)
        assert dropped == 0 and len(closed) == 1
        assert closed[0][0] == closed[0][-1] and set(closed[0]) == {1, 2, 3, 4, 5}
        assert len(gaps) == 2  # 3-4 and 5-1: both ends of the pair are open
        assert max(gaps) < 1.5

    def test_a_chain_that_nearly_closes_on_itself_is_closed(self) -> None:
        closed, dropped, gaps = states.rings_bridged([[1, 2, 3, 4]], self.AT)
        assert (len(closed), dropped, len(gaps)) == (1, 0, 1)
        assert closed[0] == [1, 2, 3, 4, 1]
        assert gaps[0] == pytest.approx(0.85, abs=0.1)

    def test_a_gap_over_the_limit_is_still_dropped(self) -> None:
        closed, dropped, gaps = states.rings_bridged([[1, 2, 3, 4, 6]], self.AT)
        assert (closed, dropped, gaps) == ([], 1, [])
        assert states.rings_bridged([[1, 2, 3, 4]], self.AT, max_gap_km=0.5) == ([], 1, [])

    def test_an_end_without_a_location_is_not_bridged(self) -> None:
        at = {k: v for k, v in self.AT.items() if k != 4}
        assert states.rings_bridged([[1, 2, 3, 4]], at) == ([], 1, [])

    def test_closed_rings_are_unchanged_and_need_no_bridge(self) -> None:
        ways = [[1, 2, 3], [5, 4, 3], [5, 6, 1]]
        assert states.rings_bridged(ways, {}) == (*states.rings(ways), [])
        ways = [[1, 2, 3, 1], [7, 8, 9], [9, 7]]
        assert states.rings_bridged(ways, {}) == (*states.rings(ways), [])

    def test_the_state_polygon_closes_a_short_gap(self, tmp_path, caplog) -> None:
        source = tmp_path / "gap.osm.pbf"
        writer = osmium.SimpleWriter(str(source))
        try:
            for nid, (lon, lat) in self.AT.items():
                writer.add_node(
                    osmium.osm.mutable.Node(id=nid, location=(lon, lat), tags={}, version=1)
                )
            writer.add_way(osmium.osm.mutable.Way(id=10, nodes=[1, 2, 3], tags={}, version=1))
            writer.add_way(osmium.osm.mutable.Way(id=11, nodes=[4, 1], tags={}, version=1))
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
        with caplog.at_level("WARNING"):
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
        assert states.lawless_states({1: "DC", 2: "OH", 3: "DE", 4: "OH"}) == ["DE", "OH"]

    def test_chunks_cover_every_way(self, boundaries, monkeypatch) -> None:
        monkeypatch.setattr(states, "CHUNK", 2)
        polygons = states.state_polygons(boundaries)
        ways = [way(i, (-77.05 + i * 0.001, 38.90)) for i in range(7)]
        assert set(states.way_states(ways, polygons, required=("DC",))) == set(range(7))
