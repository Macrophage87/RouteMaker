"""Divided-road carriageways (routemaker.divided): OWNER-DECISIONS 109's one-way
relief is for one-way streets, not for one side of a road with a median."""

from __future__ import annotations

import json
import tracemalloc
from pathlib import Path
from types import SimpleNamespace

import pytest

from pipeline.extract import close_writer
from routemaker import divided

# About 20 m of latitude and longitude here.
LAT_20M = 20 / 111_195
LON_20M = 20 / 86_700


def way(osm_id, coords, **tags):
    tags = {"highway": "primary", "name": "Georgia Avenue", "oneway": "yes", **tags}
    return SimpleNamespace(osm_id=osm_id, tags=tags, coordinates=coords)


NORTH = [(-77.03, 39.00), (-77.03, 39.01)]  # 1.1 km, two vertices only
SOUTH = [(-77.03 + LON_20M, 39.01), (-77.03 + LON_20M, 39.00)]


def test_two_opposite_carriageways_of_one_name_are_divided() -> None:
    assert divided.carriageways([way(1, NORTH), way(2, SOUTH)]) == {1, 2}


def test_a_minus_one_way_is_read_in_its_direction() -> None:
    reversed_south = list(reversed(SOUTH))
    assert divided.carriageways([way(1, NORTH), way(2, reversed_south, oneway="-1")]) == {1, 2}
    assert divided.carriageways([way(1, NORTH), way(2, reversed_south)]) == set()


@pytest.mark.parametrize("oneway", [None, "yes"])
def test_a_roundabout_is_never_a_carriageway_nor_one_s_partner(oneway) -> None:
    """OWNER-DECISIONS 228: a roundabout is read one-way for stress; the far arc
    of its ring, running the other way, is not a divided road's other half, nor
    is a ring named for the road through it a carriageway's partner (149 such
    ways in the 2026-09-25 extract were flagged divided, so read two-way)."""
    tags = {"highway": "primary", "name": "Georgia Avenue", "junction": "roundabout"}
    if oneway is not None:
        tags["oneway"] = oneway
    assert not divided._candidate(tags)
    arc = SimpleNamespace(osm_id=2, tags=tags, coordinates=SOUTH)
    assert divided.carriageways([way(1, NORTH), arc]) == set()
    two_arcs = [SimpleNamespace(osm_id=1, tags=tags, coordinates=NORTH), arc]
    assert divided.carriageways(two_arcs) == set()
    # The real carriageways still pair.
    assert divided.carriageways([way(1, NORTH), way(2, SOUTH)]) == {1, 2}


def test_same_direction_or_other_name_or_two_way_is_not() -> None:
    assert divided.carriageways([way(1, NORTH), way(2, list(reversed(SOUTH)))]) == set()
    assert divided.carriageways([way(1, NORTH), way(2, SOUTH, name="Colesville Road")]) == set()
    assert divided.carriageways([way(1, NORTH), way(2, SOUTH, oneway="no")]) == set()
    assert divided.carriageways([way(1, NORTH), way(2, SOUTH, highway="residential")]) == set()
    assert divided.carriageways([way(1, NORTH, name=""), way(2, SOUTH, name="")]) == set()


def test_a_couplet_a_block_apart_is_not() -> None:
    far = [(x + 5 * LON_20M, y) for x, y in SOUTH]  # 100 m east
    assert divided.carriageways([way(1, NORTH), way(2, far)]) == set()


def test_a_street_that_changes_direction_at_a_junction_is_not() -> None:
    # One-way north for a block, then one-way south: head on at the junction.
    first = [(-77.03, 39.00), (-77.03, 39.001)]
    second = [(-77.03, 39.002), (-77.03, 39.001)]
    assert divided.carriageways([way(1, first), way(2, second)]) == set()
    # Short last segments bring the two ends within a step: still head on.
    first = [(-77.03, 39.000), (-77.03, 39.00095), (-77.03, 39.001)]
    second = [(-77.03, 39.002), (-77.03, 39.00105), (-77.03, 39.001)]
    assert divided.carriageways([way(1, first), way(2, second)]) == set()


def test_a_jogged_junction_is_not() -> None:
    # The street carries on 10 m to the east, one-way the other way, beyond
    # the junction: beside it, but not alongside.
    first = [(-77.03, 39.000), (-77.03, 39.001)]
    second = [(-77.03 + LON_20M / 2, 39.0015), (-77.03 + LON_20M / 2, 39.00115)]
    assert divided.carriageways([way(1, first), way(2, second)]) == set()


def test_a_narrow_median_still_counts() -> None:
    near = [(x - LON_20M + LON_20M / 4, y) for x, y in SOUTH]  # 5 m apart
    assert divided.carriageways([way(1, NORTH), way(2, near)]) == {1, 2}


def test_the_approved_45_m_is_the_limit() -> None:
    """Item 132 approved "within about 45 m": 40 m apart is a divided road,
    50 m is not."""
    forty = [(x + LON_20M, y) for x, y in SOUTH]
    fifty = [(x + LON_20M * 1.5, y) for x, y in SOUTH]
    assert divided.carriageways([way(1, NORTH), way(2, forty)]) == {1, 2}
    assert divided.carriageways([way(1, NORTH), way(2, fifty)]) == set()


@pytest.mark.parametrize("highway", ["trunk", "primary", "secondary", "tertiary", "unclassified"])
def test_every_divided_class_is_read(highway) -> None:
    pair = [way(1, NORTH, highway=highway), way(2, SOUTH, highway=highway)]
    assert divided.carriageways(pair) == {1, 2}


def ring(radius_m, lon0=-77.03, lat0=39.00, n=24):
    """A circle, counter-clockwise, as two one-way halves joined end to end."""
    import math

    pts = [
        (
            lon0 + radius_m * math.cos(2 * math.pi * i / n) / 86_700,
            lat0 + radius_m * math.sin(2 * math.pi * i / n) / 111_195,
        )
        for i in range(n + 1)
    ]
    pts[-1] = pts[0]
    half = n // 2
    return pts[: half + 1], pts[half:]


def test_a_small_same_named_circle_is_not_a_divided_road() -> None:
    """Ward, Tenley and Blair Circles, and a one-way loop road: the two halves
    face each other across the ring (review r1)."""
    first, second = ring(20)
    circle = [way(1, first, name="Ward Circle"), way(2, second, name="Ward Circle")]
    assert divided.carriageways(circle) == set()
    whole = way(3, first + second[1:], name="Blair Circle")
    assert divided.carriageways([whole]) == set()


def test_a_long_way_needs_two_points_alongside_and_a_short_one_its_one() -> None:
    """MIN_ALONGSIDE (2), and the fallback for a way too short to have two
    sample points: a 6 m stub 11 m short of a long carriageway's start is
    alongside it at one point. The stub is divided on its one point; the long
    way, alongside at one only, is not (review r2)."""
    long_north = [(-77.03, 39.000), (-77.03, 39.002)]
    stub = [(-77.03 + LON_20M, 38.99990), (-77.03 + LON_20M, 38.99985)]
    assert divided.carriageways([way(1, long_north), way(2, stub)]) == {2}


def test_a_short_pair_that_does_not_close_is_still_divided() -> None:
    """Only a closed ring is a loop: 300 m of median, not joined at the ends."""
    north = [(-77.03, 39.000), (-77.03, 39.0027)]
    south = [(-77.03 + LON_20M, 39.0027), (-77.03 + LON_20M, 39.000)]
    assert divided.carriageways([way(1, north), way(2, south)]) == {1, 2}


def test_a_long_pair_joined_at_both_ends_is_still_divided() -> None:
    """A median over 1 km: the carriageways close a ring too, but a long one."""
    north = [(-77.03, 39.00), (-77.03, 39.01)]
    south = [
        (-77.03, 39.01),
        (-77.03 + LON_20M, 39.009),
        (-77.03 + LON_20M, 39.001),
        (-77.03, 39.00),
    ]
    assert divided.carriageways([way(1, north), way(2, south)]) == {1, 2}
    short_north = [(-77.03, 39.000), (-77.03, 39.003)]
    short_south = [
        (-77.03, 39.003),
        (-77.03 + LON_20M, 39.0025),
        (-77.03 + LON_20M, 39.0005),
        (-77.03, 39.000),
    ]
    assert divided.carriageways([way(1, short_north), way(2, short_south)]) == set()


# -- the wider reading that guards row C4 (`carriageway_pairs`) --------------------

C4_FIXTURE = Path(__file__).parent / "data" / "c4_carriageways.json"


def c4_ways():
    data = json.loads(C4_FIXTURE.read_text())
    ways = [
        SimpleNamespace(
            osm_id=w["id"], tags=w["tags"], coordinates=[tuple(c) for c in w["coordinates"]]
        )
        for w in data["ways"]
    ]
    return data, ways


def test_the_review_s_c4_carriageways_are_pairs() -> None:
    """The combined correctness review: South Capitol Street SW 910656491 (its
    opposite carriageway is named Southeast), 910656606 and 1122669898, E Street
    NW 6056366 (57 to 65 m from its partner) and H Street NW 50511181 (52 m) are
    carriageways that row C4 made two-way. With OWNER-DECISIONS 216 that would
    route against their traffic. The stress reading (item 109) is unchanged."""
    data, ways = c4_ways()
    pairs = divided.carriageway_pairs(ways)
    assert set(data["review"]) <= pairs
    assert not set(data["couplet"]) & pairs
    assert not set(data["review"]) <= divided.carriageways(ways)
    # The search limited to the streets asked about finds the same.
    names = {w.tags["name"] for w in ways if w.osm_id in data["review"]}
    assert set(data["review"]) <= divided.carriageway_pairs(ways, names)
    assert divided.carriageway_pairs(ways, {"Nowhere Street"}) == set()


def test_a_street_either_side_of_a_quadrant_line_is_one_street() -> None:
    assert divided.street_name("South Capitol Street Southwest") == "South Capitol Street"
    assert divided.street_name("South Capitol Street Southeast") == "South Capitol Street"
    assert divided.street_name("H Street NW") == "H Street"
    assert divided.street_name("Georgia Avenue") == "Georgia Avenue"
    pair = [
        way(1, NORTH, name="South Capitol Street Southwest"),
        way(2, SOUTH, name="South Capitol Street Southeast"),
    ]
    assert divided.carriageway_pairs(pair) == {1, 2}
    # The stress reading too, since 2026-11-13: North Capitol Street's carriageways are
    # "Northeast" on one side and "Northwest" on the other, and are one divided road.
    assert divided.carriageways(pair) == {1, 2}


def test_the_c4_band_is_wider_and_has_its_limit() -> None:
    """C4_PAIR_M, 100 m: a pair 90 m apart is one road for the guard (South
    Capitol Street at the Suitland Parkway junction, 88 m); 110 m is not."""
    ninety = [(x + LON_20M * 3.5, y) for x, y in SOUTH]  # 90 m apart
    beyond = [(x + LON_20M * 4.5, y) for x, y in SOUTH]  # 110 m
    assert divided.carriageway_pairs([way(1, NORTH), way(2, ninety)]) == {1, 2}
    assert divided.carriageways([way(1, NORTH), way(2, ninety)]) == set()
    assert divided.carriageway_pairs([way(1, NORTH), way(2, beyond)]) == set()
    # A band wider than a cell is searched across two cells: here the pair sits
    # two cells apart (a 0.001 degree cell is about 86 m east-west).
    west = [(-77.03001, 39.00), (-77.03001, 39.01)]
    east = [(-77.03001 + LON_20M * 4.75, 39.01), (-77.03001 + LON_20M * 4.75, 39.00)]
    assert int(east[0][0] // divided.CELL_DEG) - int(west[0][0] // divided.CELL_DEG) == 2
    assert divided.carriageway_pairs([way(1, west), way(2, east)]) == {1, 2}


def test_the_c4_guard_reads_residential_boulevards_but_not_other_names() -> None:
    pair = [way(1, NORTH, highway="residential"), way(2, SOUTH, highway="residential")]
    assert divided.carriageway_pairs(pair) == {1, 2}
    other = [way(1, NORTH), way(2, SOUTH, name="Colesville Road")]
    assert divided.carriageway_pairs(other) == set()
    same_way = [way(1, NORTH), way(2, list(reversed(SOUTH)))]
    assert divided.carriageway_pairs(same_way) == set()


# MD 144 (Frederick Road) at the Beltway's ramps in Catonsville, as OSM maps it
# (2026-10-24): two carriageways round a 130 m island between the ramp signal (W)
# and the merge (E), with Woodlawn Avenue (N) off the westbound one, and the road
# two-way either side. Coordinates (lon, lat).
W = (-76.72374, 39.27373)
E = (-76.72291, 39.27392)
N = (-76.72322, 39.27389)
FREDERICK = {"highway": "primary", "name": "Frederick Road", "oneway": "yes"}
FREDERICK_WAYS = {
    # way id: (tags, points)
    425007805: ({**FREDERICK, "oneway": "no"}, [(-76.72395, 39.27370), W]),
    425007803: (FREDERICK, [N, (-76.72365, 39.27380), W]),
    425007808: (
        FREDERICK,
        [
            W,
            (-76.72363, 39.27369),
            (-76.72349, 39.27373),
            (-76.72320, 39.27381),
            (-76.72305, 39.27386),
            (-76.72303, 39.27387),
            E,
        ],
    ),
    425007797: (FREDERICK, [E, N]),
    425007800: ({**FREDERICK, "oneway": "no"}, [(-76.72230, 39.27405), E]),
    5318288: ({"highway": "residential", "name": "Woodlawn Avenue"}, [N, (-76.72392, 39.27582)]),
}


def frederick(changes=None):
    """The ways as `extract.Way`s, one node per distinct point; `changes` maps a way
    id to tags merged over its own, or to None to leave it out."""
    from pipeline.extract import Way

    changes = changes or {}
    nodes: dict[tuple, int] = {}
    built = []
    for osm_id, (tags, points) in FREDERICK_WAYS.items():
        if osm_id in changes and changes[osm_id] is None:
            continue
        refs = [nodes.setdefault(p, len(nodes) + 1) for p in points]
        merged = {**tags, **changes.get(osm_id, {})}
        built.append(Way(osm_id, merged, refs, list(points), list(range(len(points)))))
    return built, nodes


def test_the_u_turns_round_frederick_roads_island_are_found() -> None:
    """The owner, 2026-10-24: the route turned across the median. Down Woodlawn
    Avenue, right onto the westbound carriageway, and round the island's west end
    onto the eastbound one at the ramp signal; or along the eastbound one and round
    its east end onto the westbound one to reach Woodlawn. The two noses only."""
    ways, nodes = frederick()
    assert divided.median_uturns(ways) == [
        (425007803, nodes[W], 425007808),
        (425007808, nodes[E], 425007797),
    ]


def test_a_contraflow_carriageway_has_no_u_turn() -> None:
    contraflow = lambda tags: tags.get("oneway:bicycle") == "no"  # noqa: E731
    ways, nodes = frederick({425007797: {"oneway:bicycle": "no"}})
    assert divided.median_uturns(ways, contraflow) == [(425007803, nodes[W], 425007808)]


def test_a_minus_one_carriageway_is_read_in_its_direction() -> None:
    ways, nodes = frederick({425007797: {"oneway": "-1"}})
    # Mapped backwards and tagged -1 it is the same carriageway: reversed here.
    for way in ways:
        if way.osm_id == 425007797:
            way.node_ids.reverse()
            way.coordinates.reverse()
    assert (425007808, nodes[E], 425007797) in divided.median_uturns(ways)


def test_a_median_that_ends_in_a_point_keeps_its_u_turn() -> None:
    """With no road on beyond the east nose, turning round there is the only way
    back."""
    ways, nodes = frederick({425007800: None})
    assert divided.median_uturns(ways) == [(425007803, nodes[W], 425007808)]


def test_other_names_and_classes_and_two_way_roads_are_not_u_turns() -> None:
    ways, _ = frederick({425007797: {"name": "Woodlawn Avenue"}})
    assert [u for u in divided.median_uturns(ways) if u[2] == 425007797] == []
    ways, _ = frederick({425007803: {"highway": "residential"}})
    assert [u for u in divided.median_uturns(ways) if u[0] == 425007803] == []
    ways, _ = frederick({425007803: {"oneway": "no"}})
    assert [u for u in divided.median_uturns(ways) if u[0] == 425007803] == []


def test_a_turn_off_a_carriageway_is_not_a_u_turn() -> None:
    """A carriageway carrying straight on, or turning off to a side road, at the
    noses and at Woodlawn Avenue: nothing between the two halves of one road
    within OPPOSITE_COS of head on but the U-turns."""
    ways, _ = frederick()
    found = divided.median_uturns(ways)
    assert all({a, b} <= {425007803, 425007808, 425007797} for a, _, b in found)
    assert (425007797, frederick()[1][N], 425007803) not in found


@pytest.mark.parametrize(
    "beyond",
    [
        {"highway": "proposed"},
        {"highway": "construction"},
        {"highway": "motorway_link"},
        {"highway": "footway"},
        {"highway": "primary", "access": "private"},
        {"highway": "primary", "bicycle": "no"},
    ],
)
def test_a_way_on_no_bicycle_can_take_leaves_the_nose_a_dead_end(beyond) -> None:
    """Review of #450: a nose with only a proposed road, a ramp, a footway or a
    closed road beyond it is a dead end, and keeps its U-turn."""
    ways, nodes = frederick({425007800: {**beyond, "oneway": "no", "name": "Beyond"}})
    assert divided.median_uturns(ways) == [(425007803, nodes[W], 425007808)]


def test_a_variant_that_drops_the_way_on_keeps_the_u_turn() -> None:
    """`pipeline.run.median_restrictions` reads one variant's ways after its drops:
    without the road beyond the east nose, only the west nose is restricted, and
    each restriction is from, via, to with the plain no-U-turn tags."""
    from pipeline import extract, run

    ways, nodes = frederick()
    kept = [way for way in ways if way.osm_id != 425007800]
    assert run.median_restrictions(kept) == [
        (
            extract.SYNTHETIC_RELATION_ID_FLOOR,
            [("w", 425007803, "from"), ("n", nodes[W], "via"), ("w", 425007808, "to")],
            {"type": "restriction", "restriction": "no_u_turn"},
        )
    ]
    assert len(run.median_restrictions(ways)) == 2


def test_the_rebuild_writes_the_restrictions_into_every_graph(tmp_path) -> None:
    """The rebuild's extract stage (`pipeline.run`, INJECT_TAGS) hands the median ends'
    restrictions to `write_extract`, so each variant's extract carries them."""
    import osmium
    from rebuild_fixtures import write_reference_data
    from test_tile_build_median_uturns import POINTS, WAYS

    from pipeline.extract import read_ways
    from pipeline.rebuild import Stage
    from pipeline.run import RebuildContext, ReferenceData, build_handlers
    from pipeline.variants import Variant

    source_pbf = tmp_path / "source.osm.pbf"
    writer = osmium.SimpleWriter(str(source_pbf))
    try:
        for node_id, location in sorted(POINTS.items()):
            writer.add_node(osmium.osm.mutable.Node(id=node_id, location=location, version=1))
        for way_id, refs, tags in sorted(WAYS):
            writer.add_way(osmium.osm.mutable.Way(id=way_id, nodes=refs, tags=tags, version=1))
    finally:
        close_writer(writer)
    reference_dir = write_reference_data(tmp_path)
    context = RebuildContext(
        source_pbf=source_pbf,
        work_dir=tmp_path / "work",
        reference_dir=reference_dir,
        tiles_dir=tmp_path / "tiles",
    )
    context.ways = read_ways(source_pbf)
    context.ways_by_id = {w.osm_id: w for w in context.ways}
    context.reference = ReferenceData.load(reference_dir, context.ways)
    handlers = build_handlers(context, load_overrides=lambda: [])
    handlers[Stage.APPLY_OVERRIDES]()
    handlers[Stage.INJECT_TAGS]()

    for variant in Variant:
        found = [
            (tuple((m.type, m.ref, m.role) for m in r.members), dict(r.tags))
            for r in osmium.FileProcessor(str(context.variant_pbf(variant)), osmium.osm.RELATION)
        ]
        assert found == [
            ((("w", 425007803, "from"), ("n", 2, "via"), ("w", 425007808, "to")),
             {"type": "restriction", "restriction": "no_u_turn"}),
            ((("w", 425007808, "from"), ("n", 9, "via"), ("w", 425007797, "to")),
             {"type": "restriction", "restriction": "no_u_turn"}),
        ], variant  # fmt: skip


def test_roads_elsewhere_cost_the_u_turn_rule_little_memory() -> None:
    """Only the ends of carriageways need their other ways listed. Every node of every road
    was listed once, gigabytes on the whole map (2026-12-23)."""
    ways, _ = frederick()
    want = divided.median_uturns(ways)
    street = {"highway": "residential", "name": "Elsewhere"}
    places = [(-77.0, 39.0 + i / 10000) for i in range(10)]
    far = [
        type(ways[0])(
            osm_id=10**9 + w,
            tags=street,
            node_ids=list(range(10**10 + w * 10, 10**10 + w * 10 + 10)),
            located=list(range(10)),
            coordinates=places,
        )
        for w in range(3000)
    ]
    tracemalloc.start()
    try:
        assert divided.median_uturns(ways + far) == want
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    assert peak < 1_000_000, "about 8 MB when every node is listed"
