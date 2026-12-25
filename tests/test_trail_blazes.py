"""A named trail's blaze color, which the map draws its name in (Stephen, 2026-12-21).

`pipeline.trail_routes.way_blaze`: the way's own tags, else its route relations', brought to the
fixed palette (`pipeline.schema.BLAZE_COLORS`), and none where the relations disagree.
"""

from __future__ import annotations

from types import SimpleNamespace

import osmium
import pytest

from core import trail_blazes
from pipeline import trail_routes
from pipeline.extract import close_writer
from pipeline.schema import BLAZE_COLORS


@pytest.mark.parametrize(
    ("value", "color"),
    [
        ("red", "red"),
        ("Red", "red"),
        (" blue ", "blue"),
        ("dark_green", "green"),
        ("light blue", "blue"),
        ("violet", "purple"),
        ("#ff0000", "red"),
        ("#F00", "red"),
        ("#1e90ff", "blue"),
        ("#ffffff", "white"),
        ("#ffd700", "yellow"),
        ("#808080", None),
        ("grey", None),
        ("red;blue", None),
        ("#12345", None),
        ("#gggggg", None),
        ("teal", None),
        ("", None),
        (None, None),
    ],
)
def test_a_color_is_brought_to_the_palette(value, color) -> None:
    assert trail_routes.blaze_color(value) == color


def test_every_named_color_is_in_the_palette() -> None:
    for color in BLAZE_COLORS:
        assert trail_routes.blaze_color(color) == color


def test_osmc_symbol_gives_its_way_color() -> None:
    assert trail_routes.osmc_blaze("red:white:red_bar") == "red"
    assert trail_routes.osmc_blaze("yellow:white:yellow_lower") == "yellow"
    # The line's color is not the paint where the sign shows neither: the foreground is.
    assert trail_routes.osmc_blaze("blue::white_stripe") == "white"
    assert trail_routes.osmc_blaze("gray:gray:white_stripe") == "white"
    assert trail_routes.osmc_blaze(":white:blue_bar") == "blue"
    # The line's color wins where the sign shows it, and where the sign has no color.
    assert trail_routes.osmc_blaze("red:red:white_arrow") == "red"
    assert trail_routes.osmc_blaze("yellow:white:shell") == "yellow"
    assert trail_routes.osmc_blaze("red:red_round:white_bar") == "red"
    assert trail_routes.osmc_blaze("blue:blue_frame:white_dot") == "blue"
    # A black mark is most often a pictogram.
    assert trail_routes.osmc_blaze("red:white:black_arrow") == "red"
    assert trail_routes.osmc_blaze("") is trail_routes.osmc_blaze(None) is None
    assert trail_routes.relation_blaze({"osmc:symbol": "blue:white", "colour": "red"}) == "blue"
    assert trail_routes.relation_blaze({"colour": "#ff8c00"}) == "orange"
    assert trail_routes.relation_blaze({"name": "Trail"}) is None


def test_a_ways_own_blaze_wins() -> None:
    relations = [("Ridge Trail", "red")]
    tags = {"highway": "path", "name": "Ridge Trail", "trailblazed:colour": "blue"}
    assert trail_routes.way_blaze(tags, "Ridge Trail", relations) == "blue"
    tags = {"highway": "path", "osmc:symbol": "yellow:white:yellow_bar"}
    assert trail_routes.way_blaze(tags, "Ridge Trail", relations) == "yellow"
    assert trail_routes.way_blaze({"highway": "path", "colour": "white"}, "Ridge Trail") == "white"


def test_a_cycleways_colour_is_its_paint_not_a_blaze() -> None:
    tags = {"highway": "cycleway", "colour": "green"}
    assert trail_routes.way_blaze(tags, "Metropolitan Branch Trail") is None


def test_a_way_with_no_name_keeps_its_blaze() -> None:
    """Stephen, 2026-12-22: "If the trail is unnamed, then call it Unnamed Trail/Path/Road"."""
    tags = {"highway": "path", "trailblazed:colour": "blue"}
    assert trail_routes.way_blaze(tags, None) == "blue"
    assert trail_routes.way_blaze(tags, None, [("Ridge Trail", "red")]) == "blue"
    # Its relations' only where they agree and none of them names it.
    plain = {"highway": "path"}
    assert trail_routes.way_blaze(plain, None) is None
    assert trail_routes.way_blaze(plain, None, [("", "red"), ("", "red")]) == "red"
    assert trail_routes.way_blaze(plain, None, [("", "red"), ("", "blue")]) is None
    assert trail_routes.way_blaze(plain, None, [("Ridge Trail", "red")]) is None


def test_a_way_of_a_named_trail_of_its_own_color_is_not_an_unnamed_trail() -> None:
    tags = {"highway": "path", "trailblazed:colour": "red"}
    assert trail_routes.way_blaze(tags, None, [("Ridge Trail", "red")]) is None
    assert trail_routes.way_blaze(tags, None, [("", "red")]) == "red"
    assert trail_routes.way_blaze(tags, None, [("", "red"), ("Ridge Trail", "blue")]) == "red"
    assert trail_routes.way_blaze(tags, "Ridge Trail", [("Ridge Trail", "red")]) == "red"


def test_colour_alone_is_no_blaze_on_a_way_with_no_name() -> None:
    """It may be the paving's; `osmc:symbol` is a blaze as `trailblazed:colour` is."""
    paving = {"highway": "footway", "colour": "red"}
    assert trail_routes.way_blaze(paving, None) is None
    assert trail_routes.way_blaze(paving, "Ridge Trail") == "red"
    symbol = {"highway": "path", "osmc:symbol": "blue:white:blue_bar"}
    assert trail_routes.way_blaze(symbol, None) == "blue"


@pytest.mark.parametrize("key", ["name", "mtb:name", "ref"])
def test_a_named_way_the_map_does_not_label_has_no_blaze(key) -> None:
    tags = {"highway": "track", "trailblazed:colour": "red", key: "Ridge Trail"}
    assert trail_routes.way_blaze(tags, None, [("", "red")]) is None


def test_the_relation_of_the_trails_own_name_settles_it() -> None:
    relations = [("Ridge Trail (north)", "red"), ("Park Loop", "blue")]
    assert trail_routes.way_blaze({"highway": "path"}, "Ridge Trail", relations) == "red"
    # Named so but recording no color: none, not the other relation's.
    relations = [("Ridge Trail", ""), ("Park Loop", "blue")]
    assert trail_routes.way_blaze({"highway": "path"}, "Ridge Trail", relations) is None


def test_relations_that_agree_give_their_color_and_disagreeing_ones_none() -> None:
    agree = [("Park Loop", "orange"), ("Long Walk", "orange"), ("Bike Route", "")]
    assert trail_routes.way_blaze({"highway": "path"}, "Connector", agree) == "orange"
    disagree = [("Park Loop", "orange"), ("Long Walk", "white")]
    assert trail_routes.way_blaze({"highway": "path"}, "Connector", disagree) is None
    assert trail_routes.way_blaze({"highway": "path"}, "Connector", []) is None


def test_a_name_that_says_a_color_takes_no_other_from_a_trail_sharing_its_way() -> None:
    both = [("White Loop Trail", "white"), ("Orange Trail", "orange")]
    assert trail_routes.way_blaze({}, "White Loop", both) == "white"
    assert trail_routes.way_blaze({}, "Red Trail", [("Long Traverse", "white")]) is None
    assert trail_routes.way_blaze({}, "Blue-Red Connector", [("Loop", "blue")]) == "blue"
    # A place's color is not the trail's.
    for name in ("White Oak Trail", "Green Ridge Trail", "Black Hill Trail"):
        assert trail_routes.way_blaze({}, name, [("Long Traverse", "orange")]) == "orange"
    # The trail's own relation still settles it.
    assert trail_routes.way_blaze({}, "Red Trail", [("Red Trail", "white")]) == "white"


def test_the_extracts_route_relations_give_each_way_its_blazes(tmp_path) -> None:
    path = tmp_path / "blazes.osm.pbf"
    writer = osmium.SimpleWriter(str(path))
    try:
        for node_id in (1, 2):
            writer.add_node(
                osmium.osm.mutable.Node(id=node_id, location=(-77 + node_id / 100, 38.9), version=1)
            )
        for way_id in (1, 2, 3):
            writer.add_way(osmium.osm.mutable.Way(id=way_id, nodes=[1, 2], version=1))
        relations = [
            ({"type": "route", "route": "hiking", "name": "Red", "osmc:symbol": "red:white"}, 1),
            ({"type": "route", "route": "mtb", "name": "Loop", "colour": "#0000ff"}, 2),
            ({"type": "route", "route": "foot;bicycle", "name": "Plain"}, 2),
            ({"type": "route", "route": "road", "name": "Highway", "colour": "red"}, 3),
        ]
        for relation_id, (tags, way_id) in enumerate(relations, start=1):
            writer.add_relation(
                osmium.osm.mutable.Relation(
                    id=relation_id, members=[("w", way_id, "")], tags=tags, version=1
                )
            )
    finally:
        close_writer(writer)
    blazes = trail_routes.read_routes(path).blazes
    assert blazes[1] == (("Red", "red"),)
    assert sorted(blazes[2]) == [("Loop", "blue"), ("Plain", "")]
    assert 3 not in blazes, "a road route is no trail"


def _pieces(*ways: tuple[int, float]) -> list:
    return [SimpleNamespace(way_id=way, metres=metres) for way, metres in ways]


def test_ridden_spans_join_neighbors_of_one_color_and_leave_out_the_unblazed() -> None:
    pieces = _pieces((1, 100.4), (2, 50.2), (3, 30.0), (4, 20.0))
    spans = trail_blazes.ridden_spans([(0, 4)], pieces, {1: "white", 2: "white", 4: "red"})
    assert spans == [
        {"from_m": 0, "to_m": 151, "blaze": "white"},
        {"from_m": 181, "to_m": 201, "blaze": "red"},
    ]


def test_ridden_spans_count_an_untraced_leg_and_do_not_join_over_it() -> None:
    pieces = _pieces((1, 100.0), (1, 50.0))
    assert trail_blazes.ridden_spans([(0, 1), 40.0, (1, 2)], pieces, {1: "blue"}) == [
        {"from_m": 0, "to_m": 100, "blaze": "blue"},
        {"from_m": 140, "to_m": 190, "blaze": "blue"},
    ]


def test_ridden_spans_are_empty_without_blazes_or_in_a_color_the_map_does_not_draw() -> None:
    pieces = _pieces((1, 100.0))
    assert trail_blazes.ridden_spans([(0, 1)], pieces, {}) == []
    assert trail_blazes.ridden_spans([(0, 1)], pieces, {1: "teal"}) == []
