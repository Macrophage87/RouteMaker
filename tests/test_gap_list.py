"""Gaps in the calm network (the advocacy toolkit, 2026-12-04): calm islands split by a busy
crossing or a short busy link, ranked by the calm miles a fix would join."""

from __future__ import annotations

from pipeline import gap_list
from pipeline.offline_network import EDGE_WALK, OfflineWay

# About 111 m a 0.001 degree of latitude: the test streets run north to south.
STEP = 0.001


def way(osm_id, nodes, level2, *, x=0.0, flags=0, name=None):
    return OfflineWay(
        osm_id=osm_id,
        node_ids=tuple(nodes),
        coordinates=tuple((x, n * STEP) for n in nodes),
        level2=level2,
        flags=flags,
        direction=0,
        name=name,
    )


def two_islands_across(level2=8, name="Busy Ave"):
    """A calm street from node 0 to 10 and another from 11 to 30, a busy road between them."""
    return [
        way(1, range(0, 11), 2, name="Quiet St"),
        way(2, range(11, 31), 2, name="Calm St"),
        way(3, [10, 11], level2, name=name),
    ]


def test_a_busy_link_between_two_calm_islands_is_a_gap() -> None:
    (gap,) = gap_list.find(two_islands_across())
    assert gap["kind"] == "link"
    assert gap["names"] == ["Busy Ave"]
    assert gap["busy_level"] == 4
    # The smaller island (10 steps, about 1.1 km) is what the fix joins.
    assert 1050 < gap["joins_m"] < 1150
    assert gap["sides_m"][0] > gap["sides_m"][1]
    assert len(gap["line"]) == 2


def test_a_barrier_crossing_between_islands_is_a_gap_unless_rated_calm() -> None:
    ways = [
        way(1, range(0, 11), 2),
        way(2, range(10, 31), 2),
        OfflineWay(
            3, (100, 10, 101), ((-0.001, 0.01), (0.0, 0.01), (0.001, 0.01)), 7, 0, 0, "Pike"
        ),
    ]
    (gap,) = gap_list.find(ways)
    assert gap["kind"] == "crossing"
    assert gap["node"] == 10
    assert gap["names"] == ["Pike"]
    assert gap["busy_level"] == 3.5
    assert gap["fix_m"] == 0
    assert gap["rated_cross"] is None
    # Rated calm to cross: the two streets join, and nothing is left to fix.
    assert gap_list.find(ways, {10: 2.0}) == []
    # Rated busy to cross: still a gap, with the raters' level.
    (rated,) = gap_list.find(ways, {10: 3.0})
    assert rated["rated_cross"] == 3.0


def test_stubs_walked_paths_and_long_busy_stretches_are_not_gaps() -> None:
    # A stub of 3 steps (about 330 m) is under ISLAND_MIN_M.
    stub = [way(1, range(0, 4), 2), way(2, range(4, 30), 2), way(3, [3, 4], 8)]
    assert gap_list.find(stub) == []
    # A calm path you walk is not calm riding: it joins nothing.
    walked = [
        way(1, range(0, 11), 2),
        way(2, range(11, 31), 2),
        way(3, [10, 11], 2, flags=EDGE_WALK),
    ]
    assert gap_list.find(walked) == []
    # A busy stretch longer than LINK_MAX_M is a corridor, not a gap.
    far = [way(1, range(0, 11), 2), way(2, range(20, 40), 2), way(3, range(10, 21), 8)]
    assert gap_list.find(far) == []


def test_the_best_fix_per_mile_ranks_first_and_one_gap_a_pair() -> None:
    ways = [
        way(1, range(0, 11), 2),
        way(2, range(11, 31), 2),
        # Two ways across between the same islands: only the shorter is offered.
        way(3, [10, 11], 8, name="Short Rd"),
        way(4, [0, 500, 30], 8, x=0.0, name="Long Rd"),
        # A third island, longer, joined by a crossing.
        way(5, range(1000, 1040), 2, x=0.01),
        OfflineWay(6, (30, 1000), ((0.0, 0.03), (0.01, 1.0)), 8, 0, 0, "Far Rd"),
    ]
    found = gap_list.find(ways)
    pairs = [g["names"] for g in found]
    assert ["Long Rd"] not in pairs
    assert found == sorted(found, key=lambda g: -g["score"])


def test_words_name_the_roads_and_miles() -> None:
    (gap,) = gap_list.find(two_islands_across())
    words = gap_list.describe(gap)
    assert words.startswith("A calm link along 0.07 mi of Busy Ave (LTS 4) would join 0.69 mi")
    assert gap_list.line_points([[0, i] for i in range(100)], 5) == [
        [0, 0],
        [0, 25],
        [0, 50],
        [0, 74],
        [0, 99],
    ]


def test_a_divided_road_is_one_crossing() -> None:
    """A dual carriageway puts each side street on its own node, joined across the median by a
    short calm piece: the two nodes are one crossing (the review, 2026-12-04)."""
    lat = 0.01
    ways = [
        way(1, range(0, 11), 2),
        OfflineWay(2, (10, 50), ((0.0, lat), (0.0, lat + 0.0002)), 2, 0, 0, None),
        OfflineWay(
            3,
            tuple([50] + list(range(12, 31))),
            tuple([(0.0, lat + 0.0002)] + [(0.0, n * STEP) for n in range(12, 31)]),
            2,
            0,
            0,
            None,
        ),
        OfflineWay(4, (100, 10, 101), ((-0.001, lat), (0.0, lat), (0.001, lat)), 8, 1, 1, "Pike"),
        OfflineWay(
            5,
            (103, 50, 102),
            ((0.001, lat + 0.0002), (0.0, lat + 0.0002), (-0.001, lat + 0.0002)),
            8,
            1,
            1,
            "Pike",
        ),
    ]
    (gap,) = gap_list.find(ways)
    assert gap["kind"] == "crossing" and gap["names"] == ["Pike"]
    assert len(gap["line"]) == 2


def test_lts_two_and_a_half_is_busy() -> None:
    (gap,) = gap_list.find(two_islands_across(level2=5))
    assert gap["kind"] == "link" and gap["busy_level"] == 2.5


def test_a_hard_junction_of_calm_streets_is_a_gap() -> None:
    """Intersections are often the worse gap (the owner, 2026-12-04): calm streets meeting at a
    junction the raters found hard to cross are split there, but a street ridden straight on
    through it is not (the review, 2026-12-04)."""
    ways = [
        way(1, range(0, 11), 2, name="Oak St"),
        way(2, range(10, 31), 2, name="Oak St"),
        OfflineWay(3, (10, 200, 201), ((0.0, 0.01), (0.01, 0.01), (0.02, 0.01)), 2, 0, 0, "Elm St"),
    ]
    assert gap_list.find(ways) == []
    assert gap_list.find(ways, {10: 2.0}) == []
    (gap,) = gap_list.find(ways, {10: 3.5})
    assert gap["kind"] == "crossing" and gap["nodes"] == [10]
    assert gap["busy_level"] == 3.5
    # Oak St straight on stays one island; Elm St is the other side.
    assert gap["sides_m"][0] > 3000
    assert gap_list.describe(gap).startswith(
        "A calm crossing at Elm St and Oak St (rated LTS 3.5 to cross"
    )


def test_a_busy_junctions_rating_on_its_alley_node_splits_nothing() -> None:
    """The raters' rating is copied to every node of a junction, an alley's too: at a busy
    road's junction it never splits the calm streets at those other nodes."""
    ways = [
        way(1, range(0, 11), 2),
        way(2, range(10, 31), 2),
        OfflineWay(
            3, (100, 10, 101), ((-0.001, 0.01), (0.0, 0.01), (0.001, 0.01)), 8, 0, 0, "Pike"
        ),
        OfflineWay(4, (9, 300), ((0.0, 0.009), (0.001, 0.009)), 2, 0, 0, None),
    ]
    (gap,) = gap_list.find(ways, {10: 4, 9: 4}, junction_of={10: "j9", 9: "j9"})
    assert gap["names"] == ["Pike"]
