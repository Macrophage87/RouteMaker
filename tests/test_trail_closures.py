"""The rebuild-side orchestration of the NO-BIKE-PATHS closures."""

from __future__ import annotations

from pipeline import trail_closures as tc
from pipeline.extract import Way
from pipeline.variants import Variant
from routemaker.trailaccess import WayRoutes
from routemaker.zoo import spur_ways

# Inside the Zoo outline and outside it.
ZOO = (-77.0495, 38.9290)
ELSEWHERE = (-77.20, 38.80)
# A park and a point inside it.
PARK = (-77.5, 39.5)
PARK_AREA = (
    (-77.6, 39.4, -77.4, 39.6),
    [[(-77.6, 39.4), (-77.4, 39.4), (-77.4, 39.6), (-77.6, 39.6)]],
    [],
)


def way(osm_id, tags, origin=ELSEWHERE, nodes=None, length_deg=0.0005):
    lon, lat = origin
    coords = [(lon, lat), (lon + length_deg, lat)]
    return Way(osm_id, tags, nodes or [osm_id * 10, osm_id * 10 + 1], coords, [0, 1])


def run(ways, routes=None, parks=()):
    return tc.closures(ways, routes or {}, list(parks))


def test_each_rule_gives_its_reason_and_the_rest_are_left_alone():
    ways = [
        way(1, {"highway": "path", "surface": "dirt"}),
        way(2, {"highway": "path", "access": "private"}),
        way(3, {"highway": "path", "surface": "asphalt"}),
        way(4, {"highway": "path", "bicycle": "yes", "surface": "dirt"}),
        way(5, {"highway": "cycleway", "surface": "dirt"}),
        way(6, {"highway": "path", "surface": "dirt", "mtb:scale": "2"}),
    ]
    result = run(ways)
    assert result.reasons == {
        1: "natural_surface",
        2: "private",
        4: "mtb",
        6: "singletrack",
    }
    assert result.mtb_only() == {4, 6}, "a future MTB mode rides both"


def test_an_override_that_reopens_a_mountain_bike_trail_opens_it_and_ends_mtb_only():
    mtb = {"highway": "path", "bicycle": "yes", "surface": "dirt"}
    # Way 7's override wrote bicycle=yes; way 8 carries the same tags from OSM, with
    # no override, and stays closed as the mountain-bike class.
    result = tc.closures([way(7, dict(mtb)), way(8, dict(mtb))], {}, [], reopened={7})
    assert 7 not in result.reasons, "the owner reopened it: open, and drawn to ride"
    assert result.reasons == {8: "mtb"}
    assert result.mtb_only() == {8}


def test_hiking_routes_and_national_bicycle_routes_come_from_the_relations():
    ways = [way(10, {"highway": "path"}), way(11, {"highway": "path", "surface": "dirt"})]
    routes = {
        10: WayRoutes(hiking=True),
        11: WayRoutes(bicycle_networks=frozenset({"ncn"})),
    }
    assert run(ways, routes).reasons == {10: "hiking_route"}


def test_a_mountain_bike_loop_is_the_mountain_bike_class_and_its_rated_trails_stay_drawn():
    # Review of hunt A2 (2026-11-08): with the MTB relation read as nothing, rated
    # singletrack on a hiking-and-MTB loop or in a park lost the mountain-bike layer and
    # the Mountain Bike and off-road graphs (before: not drawn, closed there), and an
    # unrated plain path on a loop in a park closed on every graph as a park path.
    from pipeline.variants import Variant

    loop = WayRoutes(mtb=True)
    hiking_loop = WayRoutes(hiking=True, mtb=True)
    ways = [
        way(40, {"highway": "path", "surface": "dirt", "mtb:scale": "1"}),
        way(41, {"highway": "path", "mtb:scale": "1"}, PARK),
        way(42, {"highway": "path"}, PARK),
        # Terrain hunt 2, T1 (the owner, 2026-11-08: "these are very easy trails that
        # nobody bothers to rate"): an unrated dirt trail on a loop, which was
        # `natural_surface`, closed on every graph, Mountain Bike's included.
        way(43, {"highway": "path", "surface": "dirt"}),
        way(44, {"highway": "path", "surface": "ground"}, PARK),
    ]
    routes = {40: hiking_loop, 41: loop, 42: loop, 43: loop, 44: hiking_loop}
    result = run(ways, routes, [PARK_AREA])
    assert result.reasons == {
        40: "singletrack",
        41: "singletrack",
        42: "mtb",
        43: "mtb",
        44: "mtb",
    }
    assert result.drawn_singletrack == {40, 41}
    assert result.mtb_only() == {40, 41, 42, 43, 44}
    keep = (result.drawn_singletrack, set(), result.offroad_singletrack)
    for osm_id in (40, 41, 42, 43, 44):
        reason = result.reasons[osm_id]
        assert tc.graph_reason(Variant.STANDARD, reason, osm_id, *keep) is not None
        assert tc.graph_reason(Variant.MTB, reason, osm_id, *keep) is None
        assert tc.graph_reason(Variant.OFFROAD, reason, osm_id, *keep) is None


def test_the_zoo_is_closed_except_its_spur_the_streets_and_the_cycleway():
    spur = sorted(spur_ways())[0]
    ways = [
        way(20, {"highway": "footway", "bicycle": "no"}, ZOO),
        way(21, {"highway": "service"}, ZOO),
        way(22, {"highway": "tertiary"}, ZOO),
        way(23, {"highway": "cycleway", "bicycle": "designated"}, ZOO),
        way(spur, {"highway": "footway", "bicycle": "no"}, ZOO),
    ]
    result = run(ways)
    assert result.reasons == {20: "zoo", 21: "zoo"}
    assert result.destination_only == {spur}


def test_a_zoo_way_is_closed_whatever_it_would_otherwise_be():
    result = run([way(30, {"highway": "path", "surface": "dirt", "mtb:scale": "3"}, ZOO)])
    assert result.reasons == {30: "zoo"}


def test_parks_close_plain_paths_only_inside():
    inside = way(40, {"highway": "path"}, (-77.5, 39.5))
    outside = way(41, {"highway": "path"}, (-77.1, 39.1))
    park = (
        (-77.6, 39.4, -77.4, 39.6),
        [[(-77.6, 39.4), (-77.4, 39.4), (-77.4, 39.6), (-77.6, 39.6)]],
        [],
    )
    result = run([inside, outside], parks=[park])
    assert result.reasons == {40: "park_path"}


def test_short_dismount_connectors_stay_flagged_and_long_ones_close():
    dismount = {"highway": "footway", "bicycle": "dismount"}
    short = way(50, dismount, length_deg=0.0005)  # about 40 m
    long_ = way(51, dismount, nodes=[900, 901], length_deg=0.004)  # about 350 m
    result = run([short, long_])
    assert result.walk_bike == {50}
    assert result.reasons == {51: "dismount"}


# The sidewalk beside Beach Drive under the Zoo (OSM way 388355200), its tags and line.
ZOO_TUNNEL_TAGS = {
    "highway": "footway",
    "bicycle": "dismount",
    "foot": "yes",
    "est_width": "1",
    "layer": "-1",
    "surface": "concrete",
    "tunnel": "yes",
}
ZOO_TUNNEL_LINE = [
    (-77.0483518, 38.9243621),
    (-77.0478898, 38.9247556),
    (-77.047564, 38.9250368),
    (-77.0472256, 38.9252615),
    (-77.0467043, 38.9255079),
    (-77.0463127, 38.9256984),
    (-77.046153, 38.9257832),
]


def test_the_sidewalk_under_the_zoo_is_walked_and_priced_as_a_sidewalk():
    """Stephen, 2027-01-02: the way through when the Zoo Loop Trail is shut. The Zoo's outline
    is beside it, not over it."""
    count = len(ZOO_TUNNEL_LINE)
    tunnel = Way(388355200, ZOO_TUNNEL_TAGS, list(range(count)), ZOO_TUNNEL_LINE, [*range(count)])
    bare = {k: v for k, v in ZOO_TUNNEL_TAGS.items() if k != "tunnel"}
    outdoors = Way(61, bare, list(range(50, 50 + count)), ZOO_TUNNEL_LINE, [*range(count)])
    short = way(62, {"highway": "footway", "bicycle": "dismount", "tunnel": "yes"})
    result = run([tunnel, outdoors, short])
    assert result.walk_bike == {388355200, 62}
    assert result.reasons == {61: "dismount"}
    # A short one keeps the price it had.
    assert result.tunnel_walks == {388355200}


def test_a_dismount_dirt_trail_is_never_the_mtb_class():
    # T3-1: a bicycle tag made the way the mountain-bike class, opened on the MTB graphs.
    dismount = {"highway": "path", "surface": "dirt", "bicycle": "dismount"}
    short = way(52, dismount, length_deg=0.0005)  # about 40 m
    long_ = way(53, dismount, nodes=[910, 911], length_deg=0.004)  # about 350 m
    result = run([short, long_])
    assert result.walk_bike == {52}
    assert result.reasons == {53: "dismount"}
    for variant in (Variant.OFFROAD, Variant.MTB):
        assert tc.graph_reason(variant, "dismount", 53, set(), set()) == "dismount"


def test_the_offroad_graph_keeps_only_the_mtb_class_open():
    assert tc.OFFROAD_KEEPS == {"mtb"}
    assert tc.MTB_ONLY == {"mtb", "singletrack", "atv"}
    assert "zoo" not in tc.OFFROAD_KEEPS and "private" not in tc.OFFROAD_KEEPS


def test_park_rules_hook_is_empty_until_a_compendium_is_read():
    assert dict(tc.PARK_RULES) == {}


def test_rated_singletrack_is_drawn_on_the_mtb_layer_only_where_its_rating_alone_closes_it():
    """OWNER-DECISIONS 456 (docs/MTB-TOPO-PLAN.md, slice 2): the mountain-bike layer draws rated
    singletrack in its level's colour, but never a trail the tag rules would close without the
    rating ("err closed", 330; 456d: trails closed for access stay closed)."""
    dirt = {"highway": "path", "surface": "dirt"}
    in_park = (-77.5, 39.5)
    ways = [
        way(20, {**dirt, "bicycle": "yes", "mtb:scale": "2"}),
        way(21, {**dirt, "bicycle": "designated", "mtb:scale:imba": "3"}),
        way(22, {"highway": "bridleway", "bicycle": "permissive", "mtb:scale": "1"}),
        # No bicycle tag on a natural surface: closed as natural_surface without the rating,
        # but rated, so drawn (the owner's choice of 2026-10-19, "Rated, MTB and Gravel").
        way(23, {**dirt, "mtb:scale": "2"}),
        way(24, {**dirt, "bicycle": "no", "mtb:scale": "2"}),
        way(25, {**dirt, "access": "private", "mtb:scale": "1"}),
        way(26, {**dirt, "bicycle": "dismount", "mtb:scale": "1"}),
        way(27, {"highway": "footway", "surface": "dirt", "mtb:scale": "3"}),
        # A plain path inside a park: the park-path rule.
        way(28, {"highway": "path", "mtb:scale": "1"}, in_park),
    ]
    park = (
        (-77.6, 39.4, -77.4, 39.6),
        [[(-77.6, 39.4), (-77.4, 39.4), (-77.4, 39.6), (-77.6, 39.6)]],
        [],
    )
    result = run(ways, parks=[park])
    assert {w for w, r in result.reasons.items() if r == "singletrack"} == set(range(20, 29))
    assert result.drawn_singletrack == {20, 21, 22, 23}
    # Every drawn one is mountain-bike only, so only the mountain-bike layer draws it.
    assert result.drawn_singletrack <= result.mtb_only()


def test_a_paved_rated_trail_is_neither_singletrack_nor_drawn_as_one():
    result = run([way(30, {"highway": "path", "surface": "asphalt", "mtb:scale": "2"})])
    assert result.reasons == {} and result.drawn_singletrack == set()


def test_a_level_is_written_on_rated_singletrack_alone_so_it_always_means_closed_everywhere():
    """Review of slice 2: `is_singletrack` reads a value's leading number, the level reading
    any number. A way the singletrack rule does not call singletrack (`S2`, `0-2`) keeps no
    level, so it stays the grey dots the off-road graph rides (or an open trail), never a line the
    legend says is not used for routes; one rated off the scale (IMBA 5) is level 4."""
    dirt = {"highway": "path", "surface": "dirt", "bicycle": "yes"}
    cases = {
        40: ({**dirt, "mtb:scale": "S2"}, "mtb", None),
        # Read as 0 by the access rules (exempt: a gravel trail), so open and no level.
        41: ({**dirt, "mtb:scale": "0-2"}, None, None),
        42: ({**dirt, "mtb:scale:imba": "5"}, "singletrack", 4),
        43: ({**dirt, "mtb:scale": "7"}, "singletrack", 4),
        44: ({**dirt, "mtb:scale": "2"}, "singletrack", 2),
        45: ({**dirt, "mtb:scale": "0", "mtb:scale:imba": "3"}, "singletrack", 3),
        # Not a mountain-bike way at all: no level whatever its rating.
        46: ({"highway": "path", "surface": "asphalt", "mtb:scale": "3"}, None, None),
    }
    result = run([way(i, tags) for i, (tags, _, _) in cases.items()])
    for osm_id, (tags, reason, level) in cases.items():
        assert result.reason(osm_id) == reason, osm_id
        assert tc.mtb_level(result.reason(osm_id), tags) == level, osm_id
    # Every way with a level is singletrack, closed on every graph (not OFFROAD_KEEPS).
    assert all(result.reason(i) not in tc.OFFROAD_KEEPS for i in (42, 43, 44, 45))


# --- the Mountain Bike graph (docs/MTB-TOPO-PLAN.md, slice 6) ---


def test_the_mtb_graph_keeps_the_mtb_class_and_drawn_singletrack_only():
    drawn = {7}
    assert tc.mtb_graph_keeps("mtb", 1, drawn)
    assert tc.mtb_graph_keeps("singletrack", 7, drawn)
    # Singletrack that another rule would close (bicycle=no, hiking-only, private, err
    # closed) is not drawn, and stays closed: unclear access is closed.
    assert not tc.mtb_graph_keeps("singletrack", 8, drawn)
    for reason in ("private", "sac_scale", "foot_designated", "hiking_route", "zoo",
                   "military_no_bicycle", "dismount", None):  # fmt: skip
        assert not tc.mtb_graph_keeps(reason, 7, drawn), reason


def test_graph_reason_per_variant():
    from pipeline.variants import Variant

    drawn, wet = {7}, {9, 7}
    for variant in Variant:
        got = tc.graph_reason(variant, "private", 1, drawn, wet)
        assert got == "private", variant
    assert tc.graph_reason(Variant.STANDARD, "mtb", 1, drawn, wet) == "mtb"
    assert tc.graph_reason(Variant.OFFROAD, "mtb", 1, drawn, wet) is None
    # The owner's choice of 2026-10-19 ("Rated, MTB and Gravel"): the off-road graph keeps
    # drawn singletrack up to its level (`offroad_singletrack`), closed when wet; never undrawn.
    assert tc.graph_reason(Variant.OFFROAD, "singletrack", 7, drawn, wet, {7}) == tc.WET
    assert tc.graph_reason(Variant.OFFROAD, "singletrack", 7, drawn, set(), {7}) is None
    assert tc.graph_reason(Variant.OFFROAD, "singletrack", 7, drawn, set()) == "singletrack"
    assert tc.graph_reason(Variant.OFFROAD, "singletrack", 8, drawn, wet, {7}) == "singletrack"
    assert tc.graph_reason(Variant.STANDARD, "singletrack", 7, drawn, set()) == "singletrack"
    assert tc.graph_reason(Variant.MTB, "mtb", 1, drawn, wet) is None
    assert tc.graph_reason(Variant.MTB, "singletrack", 8, drawn, wet) == "singletrack"
    # Drawn singletrack mapped closed when wet: closed on the Mountain Bike graph alone.
    assert tc.graph_reason(Variant.MTB, "singletrack", 7, drawn, wet) == tc.WET
    assert tc.graph_reason(Variant.MTB, None, 9, drawn, wet) == tc.WET
    assert tc.graph_reason(Variant.OFFROAD, None, 9, drawn, wet) is None
    assert tc.graph_reason(Variant.STANDARD, None, 9, drawn, wet) is None


def test_the_offroad_graph_keeps_low_level_drawn_singletrack():
    """The owner's choice of 2026-10-19, "Rated, MTB and Gravel": Gravel's graph rides the
    drawn rated singletrack up to OFFROAD_MAX_LEVEL, and the mountain-bike class."""
    from routemaker import singletrack

    dirt = {"highway": "path", "surface": "dirt"}
    easy = str(singletrack.OFFROAD_MAX_LEVEL)
    result = run(
        [way(60, {**dirt, "mtb:scale:imba": easy}), way(61, {**dirt, "mtb:scale:imba": "4"})]
    )
    assert result.drawn_singletrack == {60, 61}
    assert result.offroad_singletrack == {60}
    assert tc.offroad_graph_keeps("mtb", 1, set())
    assert tc.offroad_graph_keeps("singletrack", 60, result.offroad_singletrack)
    assert not tc.offroad_graph_keeps("singletrack", 61, result.offroad_singletrack)
    assert not tc.offroad_graph_keeps("private", 60, result.offroad_singletrack)


def test_a_beach_path_is_not_a_mountain_bike_trail():
    """The owner, 2026-12-02: "turn beaches off as mtb trails". The tide-line path
    (`routemaker.beaches.BEACH_PATH_TAGS`) is sand, which made it the mountain-bike class;
    the same tags off a beach still are."""
    from routemaker.beaches import BEACH_PATH_TAGS

    ways = [way(1, dict(BEACH_PATH_TAGS)), way(2, dict(BEACH_PATH_TAGS))]
    result = tc.closures(ways, {}, [], beach_paths={1})
    assert result.reasons == {2: "mtb"}
    assert result.mtb_only() == {2}
    # A place that closes it still does.
    closed = tc.closures([way(1, dict(BEACH_PATH_TAGS))], {}, [], military={1}, beach_paths={1})
    assert 1 in closed.reasons
