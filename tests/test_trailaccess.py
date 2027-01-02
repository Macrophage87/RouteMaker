"""NO-BIKE-PATHS tag rules (OWNER-DECISIONS 278, 280, 281, 291)."""

from __future__ import annotations

import pytest

from routemaker import trailaccess as ta
from routemaker.trailaccess import WayRoutes


def v(tags, routes=ta.NO_ROUTES, in_park=False):
    return ta.verdict({"highway": "path", **tags}, routes, in_park)


@pytest.mark.parametrize(
    "tags, reason",
    [
        ({"access": "private"}, "private"),
        ({"access": "military"}, "private"),
        ({"access": "permit"}, "private"),
        ({"access": "customers", "surface": "asphalt"}, "private"),
        ({"bicycle": "permit"}, "private"),
        ({"sac_scale": "hiking"}, "sac_scale"),
        ({"informal": "yes"}, "informal"),
        ({"foot": "designated"}, "foot_designated"),
        ({"trail_visibility": "bad"}, "trail_visibility"),
        ({"trail_visibility": "intermediate"}, "trail_visibility"),
        ({"surface": "dirt"}, "natural_surface"),
        ({"surface": "ground"}, "natural_surface"),
        ({"surface": "grass"}, "natural_surface"),
    ],
)
def test_the_tag_rules_close(tags, reason):
    assert v(tags) == reason


@pytest.mark.parametrize(
    "tags",
    [
        {"sac_scale": "hiking", "surface": "asphalt"},
        {"foot": "designated", "surface": "concrete"},
        {"trail_visibility": "bad", "surface": "paved"},
        {"surface": "gravel"},
        {"surface": "fine_gravel"},
        {"surface": "compacted"},
        {"surface": "dirt", "smoothness": "good"},
        {"surface": "dirt", "tracktype": "grade2"},
        {"surface": "dirt", "width": "2.5"},
        {"surface": "dirt", "mtb:scale": "0"},
        {"surface": "asphalt"},
        {},
    ],
)
def test_the_exemptions_keep_a_way(tags):
    """The last case is a plain path outside a park, kept (291(1))."""
    assert v(tags) is None


SNOW = {"snowmobile": "yes"}


@pytest.mark.parametrize("value", ["yes", "designated", "permissive"])
def test_a_snowmobile_trail_is_closed(value):
    """Maine's winter trails: a path, a name, `snowmobile=yes` and no more."""
    assert v({"name": "Snowmobile Pittsfield Trail", "snowmobile": value}) == "snowmobile"
    assert v({"snowmobile": value}, in_park=True) == "snowmobile"


@pytest.mark.parametrize(
    "tags",
    [
        {"snowmobile": "no"},
        {**SNOW, "bicycle": "yes"},
        {**SNOW, "bicycle": "designated"},
        {**SNOW, "foot": "yes"},
        {**SNOW, "surface": "gravel"},
        {**SNOW, "width": "3"},
        {**SNOW, "tracktype": "grade2"},
    ],
)
def test_a_snowmobile_trail_with_another_use_stays_open(tags):
    assert v(tags) is None


def test_a_snowmobile_trail_on_a_bicycle_route_stays_open():
    assert v(SNOW, WayRoutes(bicycle_networks=frozenset({"rcn"}))) is None
    assert v(SNOW, WayRoutes(mtb=True)) is None


def test_a_snowmobile_track_is_left_to_the_track_rules():
    assert ta.verdict({"highway": "track", **SNOW}) is None


def test_a_plain_path_closes_only_inside_a_park():
    assert v({}, in_park=True) == "park_path"
    assert v({}) is None
    assert v({"surface": "asphalt"}, in_park=True) is None
    assert v({"smoothness": "intermediate"}, in_park=True) is None
    assert v({}, WayRoutes(bicycle_networks=frozenset({"lcn"})), in_park=True) is None


def test_hiking_route_members_close_unless_a_bicycle_route_holds_them():
    hiking = WayRoutes(hiking=True)
    assert v({}, hiking) == "hiking_route"
    assert v({"surface": "asphalt"}, hiking) is None
    both = WayRoutes(hiking=True, bicycle_networks=frozenset({"rcn"}))
    assert v({}, both) is None


def test_only_national_and_international_routes_keep_a_natural_surface():
    """The Cross County Trail is a regional route and holds its rough sections;
    the C&O towpath is in a national one."""
    dirt = {"surface": "dirt"}
    assert v(dirt, WayRoutes(bicycle_networks=frozenset({"rcn"}))) == "natural_surface"
    assert v(dirt, WayRoutes(bicycle_networks=frozenset({"ncn"}))) is None
    assert v(dirt, WayRoutes(bicycle_networks=frozenset({"icn"}))) is None


def test_an_explicit_bicycle_tag_stands_except_for_the_mtb_class():
    assert v({"bicycle": "designated", "surface": "asphalt"}) is None
    assert v({"bicycle": "yes", "surface": "gravel"}) is None
    assert v({"bicycle": "yes", "surface": "dirt"}) == "mtb"
    assert v({"bicycle": "designated", "surface": "dirt", "access": "private"}) == "mtb"
    assert v({"bicycle": "yes", "smoothness": "very_bad"}) == "mtb"
    assert v({"bicycle": "yes"}) is None
    assert v({"bicycle": "yes", "surface": "dirt", "smoothness": "good"}) is None


def test_the_mtb_class_is_read_section_by_section():
    """A paved section of a rated trail stays open; its dirt section is MTB."""
    assert v({"bicycle": "yes", "surface": "asphalt", "mtb:scale": "2"}) is None
    assert v({"bicycle": "yes", "surface": "dirt", "mtb:scale": "0"}) is None
    assert not ta.is_mtb_class({"highway": "path", "surface": "dirt", "mtb:scale": "2"})
    assert ta.is_mtb_class({"highway": "path", "surface": "dirt", "bicycle": "yes"})
    assert ta.is_mtb_class({"highway": "path", "sac_scale": "mountain_hiking", "bicycle": "yes"})


def test_ways_these_rules_never_touch():
    for tags in (
        {"highway": "cycleway", "surface": "dirt"},
        {"highway": "steps", "surface": "dirt"},
        {"highway": "footway", "footway": "sidewalk", "bicycle": "yes", "surface": "dirt"},
        {"highway": "path", "footway": "crossing", "surface": "dirt"},
    ):
        assert ta.verdict(tags) is None


def test_a_way_upstream_already_closes_is_not_marked():
    assert ta.verdict({"highway": "footway", "access": "private"}) is None
    assert ta.verdict({"highway": "path", "bicycle": "no", "surface": "dirt"}) is None
    assert ta.verdict({"highway": "path", "access": "no", "surface": "dirt"}) is None
    # Upstream reads no `sac_scale` for a bicycle (FOLLOWUP-VALHALLA-36-LEFTOVERS,
    # item 3; a 3.9.1 tile build, tests/test_tile_build_access.py): a rated
    # footway is closed by its class already, and a rated path is open, so it
    # takes the reason. The model had the two the other way round.
    assert ta.verdict({"highway": "footway", "sac_scale": "hiking"}) is None
    assert ta.verdict({"highway": "path", "sac_scale": "mountain_hiking"}) == "sac_scale"
    assert ta.verdict({"highway": "path", "sac_scale": "hiking"}) == "sac_scale"
    assert ta.verdict({"highway": "path", "sac_scale": "hiking", "surface": "asphalt"}) is None


def test_upstream_model_reads_the_tables():
    assert ta.upstream_open({"highway": "path"})
    assert not ta.upstream_open({"highway": "footway"})
    assert ta.upstream_open({"highway": "footway", "bicycle": "dismount"})
    assert not ta.upstream_open({"highway": "path", "bicycle": "none"})
    assert ta.upstream_open({"highway": "path", "access": "no", "bicycle": "yes"})


def test_width_parsing():
    assert ta.width_m({"width": "2"}) == 2.0
    assert ta.width_m({"width": "3 m"}) == 3.0
    assert ta.width_m({"width": "6 ft"}) == pytest.approx(1.8288)
    assert ta.width_m({"width": "8'0\""}) == pytest.approx(2.4384)
    assert ta.width_m({"width": "8 feet"}) == pytest.approx(2.4384)
    assert ta.width_m({"width": "2,5"}) == 2.5
    assert ta.width_m({"width": "wide"}) is None
    assert ta.width_m({}) is None


def test_dismount_connectors_keep_when_short_by_chain_length():
    dismount = {"highway": "footway", "bicycle": "dismount"}
    ways = [
        (1, dismount, [10, 11], 100.0),
        (2, dismount, [20, 21], 100.0),
        (3, dismount, [21, 22], 100.0),
        (4, dismount, [30, 31], 150.0),
        (5, {"highway": "footway"}, [40, 41], 900.0),
    ]
    chains = ta.dismount_chains(ways)
    assert set(chains) == {1, 2, 3, 4}
    assert chains[2] == chains[3] == 200.0
    kept, closed = ta.dismount_reasons(chains)
    assert kept == {1}
    assert closed == {2, 3, 4}


def test_a_longer_walk_is_kept_through_a_tunnel():
    """Stephen, 2027-01-02: the 818 ft (249 m) sidewalk beside Beach Drive under the Zoo."""
    walk = {"highway": "footway", "bicycle": "dismount"}
    tunnel = {**walk, "tunnel": "yes"}
    assert ta.is_tunnel_walk(tunnel)
    for other in (
        {"tunnel": "no"},
        {"tunnel": "building_passage"},
        {"indoor": "yes"},
        {"highway": "path"},
        {"bicycle": "no"},
    ):
        assert not ta.is_tunnel_walk({**tunnel, **other}), other

    def kept(*chain: tuple[dict, float]) -> bool:
        ways = [(i, tags, [i, i + 1], metres) for i, (tags, metres) in enumerate(chain)]
        open_air = [(i, t, n, 0.0 if ta.is_tunnel_walk(t) else m) for i, t, n, m in ways]
        stays, closed = ta.dismount_reasons(ta.dismount_chains(ways), ta.dismount_chains(open_air))
        assert not (stays and closed), "a chain is kept or closed whole"
        return bool(stays)

    assert kept((tunnel, 249.0))
    assert kept((walk, 40.0), (tunnel, 249.0))
    assert not kept((tunnel, 300.0))
    assert not kept((walk, 249.0))
    assert not kept((walk, 160.0), (tunnel, 50.0)), "too long outside the tunnel"


def test_more_exemptions_and_rules_pinned():
    assert v({"bicycle": "residents"}) == "private"
    ncn = WayRoutes(bicycle_networks=frozenset({"ncn"}))
    assert v({"sac_scale": "hiking"}, ncn) is None
    assert v({"informal": "yes"}, ncn) is None
    assert v({"surface": "dirt", "tracktype": "grade3"}) is None
    assert v({"surface": "dirt", "tracktype": "grade4"}) == "natural_surface"
    assert v({"surface": "dirt", "smoothness": "intermediate"}) == "natural_surface"
    assert v({"surface": "wood"}, in_park=True) is None
    assert v({"bicycle": "yes", "smoothness": "bad"}) == "mtb"
    assert v({"sac_scale": "hiking", "surface": "concrete:plates"}) is None
    assert v({"bicycle": "yes", "surface": "asphalt", "smoothness": "bad"}) is None
    assert v({"bicycle": "yes", "surface": "gravel", "smoothness": "very_bad"}) is None


def _relation_routes(**tags) -> WayRoutes:
    from pipeline.route_relations import is_mtb_route, route_kinds

    relation = {"type": "route", **tags}
    hiking, network = route_kinds(relation)
    return WayRoutes(
        hiking=hiking,
        bicycle_networks=frozenset(() if network is None else (network,)),
        mtb=is_mtb_route(relation),
    )


def test_a_mountain_bike_relation_makes_the_mountain_bike_class_not_a_bicycle_route():
    # Hunt A2 (2026-11-08): a `route=mtb` relation counted as a bicycle route, so an
    # unrated plain path on an MTB loop inside a park escaped the park-path and
    # hiking-route closures (before: both None, open on every standard graph). The first
    # fix made the relation give nothing, which closed those loops on every graph and took
    # rated singletrack on them off the mountain-bike layer (review of the B branch). Now
    # the relation puts the way in the mountain-bike class where those rules would close
    # it: closed on the standard graphs, ridden by the off-road and Mountain Bike graphs.
    mtb = _relation_routes(route="mtb", network="lcn")
    assert not mtb.bicycle_route and mtb.mtb
    assert v({}, mtb, in_park=True) == "mtb"
    assert v({}, _relation_routes(route="hiking;mtb")) == "mtb"
    # The hiking half still counts without the MTB half; and outside a park, off any
    # hiking route, a plain path on a loop is left as it was. (A dirt surface on the loop
    # is the mountain-bike class too since T1 of terrain hunt 2: the test below.)
    assert v({}, _relation_routes(route="hiking")) == "hiking_route"
    assert v({"surface": "dirt"}, _relation_routes(route="hiking;mtb")) == "mtb"
    assert v({}, mtb) is None
    # A bicycle route still lifts them, and a `bicycle;mtb` route counts by its bicycle
    # half (a national route that is also an MTB route stays national).
    assert v({}, _relation_routes(route="bicycle", network="lcn"), in_park=True) is None
    both = _relation_routes(route="bicycle;mtb", network="ncn")
    assert v({}, both, in_park=True) is None
    assert both.keeping_route


@pytest.mark.parametrize("surface", ["dirt", "ground", "earth", "mud"])
@pytest.mark.parametrize("in_park", [False, True])
@pytest.mark.parametrize("hiking", [False, True])
def test_an_unrated_dirt_trail_on_a_mountain_bike_loop_is_the_mountain_bike_class(
    surface, in_park, hiking
):
    # Terrain hunt 2, T1. The owner, 2026-11-08, asked whether an unrated dirt trail on a
    # mapped MTB route counts as open to bikes: "Yes, it's most likely that these are very
    # easy trails that nobody bothers to rate." Before: `natural_surface`, closed on every
    # graph, Mountain Bike's included, while the same way with no surface tag in a park
    # was `mtb` (so the better-mapped trail was the one Mountain Bike could not ride).
    # After: `mtb`, closed on the standard graphs, open on the off-road and Mountain Bike
    # graphs.
    loop = WayRoutes(hiking=hiking, mtb=True)
    assert v({"surface": surface}, loop, in_park=in_park) == "mtb"
    # Off a loop the rules close it as before.
    assert v({"surface": surface}, WayRoutes(hiking=hiking), in_park=in_park) == (
        "hiking_route" if hiking else "natural_surface"
    )
    # A gravel-trail rating of 0 still opens it on every graph, loop or not.
    assert v({"surface": surface, "mtb:scale": "0"}, WayRoutes(mtb=True)) is None


def test_a_bike_allowed_path_with_no_surface_in_a_reserve_is_the_mountain_bike_class():
    """CREW Flint Pen Strand (the owner, 2026-12-01): `highway=path`, a name and
    `bicycle=yes`, inside a protected area and on a hiking route."""
    yes = {"bicycle": "yes", "name": "Yellow North Trail"}
    assert v(yes, in_park=True) == "mtb"
    assert v(yes, WayRoutes(hiking=True)) == "mtb"
    assert v({"bicycle": "permissive"}, in_park=True) == "mtb"
    # Outside a park and off a hiking route it stays the path it was.
    assert v(yes) is None
    # A surface, smoothness, tracktype, width or rating says what the way is.
    assert v({**yes, "surface": "asphalt"}, in_park=True) is None
    assert v({**yes, "surface": "compacted"}, in_park=True) is None
    assert v({**yes, "smoothness": "good"}, in_park=True) is None
    assert v({**yes, "tracktype": "grade1"}, in_park=True) is None
    assert v({**yes, "width": "3"}, in_park=True) is None
    assert v({**yes, "mtb:scale": "0"}, in_park=True) is None
    # A built bike path, or one on a bicycle route, is not.
    assert v({"bicycle": "designated"}, in_park=True) is None
    lcn = WayRoutes(bicycle_networks=frozenset({"lcn"}))
    assert v(yes, lcn, in_park=True) is None


def test_a_rated_snowmobile_trail_stays_on_the_mountain_bike_layer():
    from pipeline.trail_closures import drawn_singletrack

    assert drawn_singletrack({"highway": "path", **SNOW, "mtb:scale": "1"}, ta.NO_ROUTES, False)
