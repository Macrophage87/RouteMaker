"""Paths and trails a bicycle is routed on that it should not be.

OWNER-DECISIONS 278, 280, 281, decided in 290 and 291. A path where cycling is
not allowed is neither routed nor drawn as a bike facility, and a trail only a
mountain bike rides is not a standard route's LTS 1 path.

The rebuild marks such a way `rm:no_bicycle=<reason>` and the transform closes
it to bicycles on every graph that does not reopen the reason. Reasons written
here (singletrack, cbd_sidewalk and zoo live in their own modules):

- `private`: `access` private/permit/customers/restricted, or `bicycle`
  private/permit/residents, with no bicycle tag that says yes.
- `sac_scale`: a hiking-difficulty rating on a way open to bicycles, no
  bicycle tag (Valhalla does not read the rating for a bicycle, so a rated
  path is open unless this closes it). Paved exempt.
- `informal`: `informal=yes`, no bicycle tag.
- `foot_designated`: a `path` designated for foot, no bicycle tag. Paved exempt.
- `trail_visibility`: intermediate or worse, no bicycle tag. Paved exempt.
- `hiking_route`: a `path` in hiking/foot route relations and no bicycle route
  relation, no bicycle tag. Paved exempt.
- `natural_surface`: a `path` on a natural surface, no bicycle tag, no exemption,
  on no `route=mtb` loop.
- `snowmobile`: a `path` open to snowmobiles, no bicycle tag, no foot tag that says
  yes, no exemption, on no bicycle or `route=mtb` route. Mostly Maine.
- `park_path`: a plain `highway=path` (no bicycle, surface, smoothness signal)
  inside a park or protected-area polygon (291(1)); kept elsewhere.
- `mtb`: the mountain-bike class below, and a path on a `route=mtb` loop that the
  hiking-route, park-path or natural-surface rule would otherwise close (hunt A2;
  the natural surface since terrain hunt 2, T1, the owner's "Yes" of 2026-11-08).
- `dismount`: a `bicycle=dismount` connector that is not short (291(5)), nor a tunnel's
  footway of up to `TUNNEL_KEEP_M`.

Never touched: cycleways, sidewalks, crossings, steps, and ways upstream's
transform already leaves closed (`upstream_open`).

Exemptions from the natural-surface rules: hard surface or gravel, fine_gravel,
compacted; membership of an ncn/icn bicycle route (not rcn: the Cross County
Trail is rcn and holds its rough sections); smoothness good or excellent;
tracktype grade 1-3; width >= 2 m; mtb:scale 0.

Mountain-bike class (280, 281, 291(2)), section by section: a non-exempt path or
footway whose surface is natural, or smoothness bad or worse, or mtb:scale
>= 1, or sac_scale beyond hiking. Rated singletrack keeps its own reason and
stays closed everywhere; the rest is closed on the standard graphs and open on
the off-road graph Gravel and Mountain Goat ride (Variant.OFFROAD).
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field

from . import facility, singletrack, surfaces
from . import tags as osm_tags

PRIVATE = "private"
SAC_SCALE = "sac_scale"
INFORMAL = "informal"
FOOT_DESIGNATED = "foot_designated"
TRAIL_VISIBILITY = "trail_visibility"
HIKING_ROUTE = "hiking_route"
NATURAL_SURFACE = "natural_surface"
SNOWMOBILE = "snowmobile"
PARK_PATH = "park_path"
MTB = "mtb"
DISMOUNT = "dismount"

TAG_REASONS = (
    PRIVATE,
    SAC_SCALE,
    INFORMAL,
    FOOT_DESIGNATED,
    TRAIL_VISIBILITY,
    HIKING_ROUTE,
    NATURAL_SURFACE,
    SNOWMOBILE,
    PARK_PATH,
    MTB,
    DISMOUNT,
)

CANDIDATE_HIGHWAY = frozenset({"path", "footway", "pedestrian", "bridleway"})
PRIVATE_ACCESS = frozenset({"private", "permit", "customers", "restricted", "military"})
PRIVATE_BICYCLE = frozenset({"private", "permit", "residents"})

NATURAL_SURFACES = frozenset(
    {
        "ground",
        "dirt",
        "earth",
        "grass",
        "mud",
        "sand",
        "woodchips",
        "unpaved",
        "rock",
        "pebblestone",
        "clay",
        "soil",
        "snow",
        "ice",
        "grass_paver",
    }
)
LOOSE_EXEMPT_SURFACES = frozenset({"gravel", "fine_gravel", "compacted"})
# Every hard surface (OWNER-DECISIONS 440, `routemaker.surfaces`); a wooden
# deck counts only on a bike path's bridge or boardwalk (`is_hard_surface`).
HARD_SURFACES = surfaces.PAVED_SURFACES
OPEN_USE = frozenset({"yes", "designated", "official", "permissive"})
SMOOTH_ENOUGH = frozenset({"excellent", "good"})
BAD_SMOOTHNESS = frozenset({"bad", "very_bad", "horrible", "very_horrible", "impassable"})
TRACKTYPE_FIRM = frozenset({"grade1", "grade2", "grade3"})
POOR_VISIBILITY = frozenset({"intermediate", "bad", "poor", "horrible", "very_bad", "no"})
DEMANDING_SAC_SCALE = frozenset(
    {
        "mountain_hiking",
        "demanding_mountain_hiking",
        "alpine_hiking",
        "demanding_alpine_hiking",
        "difficult_alpine_hiking",
    }
)
# bicycle values the vendored upstream transform opens a way on
UPSTREAM_BICYCLE_OPEN = frozenset(
    {
        "yes",
        "designated",
        "use_sidepath",
        "permissive",
        "destination",
        "dismount",
        "lane",
        "track",
        "shared",
        "shared_lane",
        "sidepath",
        "share_busway",
        "allowed",
        "private",
        "official",
        "permit",
        "residents",
    }
)
UPSTREAM_ACCESS_CLOSED = frozenset(
    {"no", "agricultural", "discouraged", "forestry", "emergency", "psv"}
)
# Upstream's `vehicle` table, which from 3.6.2 is its `motor_vehicle` table
# (lua/vendor/graph_upstream.lua, `vehicle = motor_vehicle`): what a way's
# `vehicle` value says about a bicycle when no bicycle tag speaks.
UPSTREAM_VEHICLE_ACCESS = {
    **dict.fromkeys(("no", "agricultural", "discouraged", "forestry"), False),
    **dict.fromkeys(
        (
            "yes",
            "private",
            "permissive",
            "delivery",
            "designated",
            "destination",
            "customers",
            "official",
            "public",
            "restricted",
            "allowed",
            "permit",
            "residents",
        ),
        True,
    ),
}
# Values its table does not know, which this project's remap closes as it does the same `access`.
REMAP_VEHICLE_CLOSES = frozenset({"emergency", "psv"})
HIKING_ROUTES = frozenset({"hiking", "foot", "walking"})
KEEPING_NETWORKS = frozenset({"ncn", "icn"})
DISMOUNT_KEEP_M = 150.0
# A longer signed walk is kept through a tunnel, where the road beside it is often the only other
# way: the sidewalk beside Beach Drive under the Zoo, 818 ft (249 m), is the way through once the
# Zoo Loop Trail is shut for the night (Stephen, 2027-01-02). Our default, unmeasured.
TUNNEL_KEEP_M = 300.0


@dataclass(frozen=True)
class WayRoutes:
    """What the route relations of an extract say about one way."""

    hiking: bool = False
    bicycle_networks: frozenset[str] = field(default_factory=frozenset)
    # in a `route=mtb` relation (`pipeline.route_relations`): no bicycle route, but the
    # mountain-bike class where the hiking-route, park-path or natural-surface rule would
    # close the way
    mtb: bool = False
    # in an off-road vehicle route relation (`pipeline.route_relations.ORV_ROUTES`): read
    # only by the NPS rule, for a preserve's designated ORV trails
    # (`restricted_areas.nps_orv_trail`)
    orv: bool = False
    # the names of its hiking route relations (the NPS rule keeps the Florida Trail closed)
    hiking_names: frozenset[str] = field(default_factory=frozenset)

    @property
    def bicycle_route(self) -> bool:
        return bool(self.bicycle_networks)

    @property
    def keeping_route(self) -> bool:
        return bool(self.bicycle_networks & KEEPING_NETWORKS)


NO_ROUTES = WayRoutes()


def width_m(tags: dict[str, str]) -> float | None:
    return osm_tags.parse_width_m(tags.get("width"))


def is_hard_surface(tags: dict[str, str]) -> bool:
    """The hard-surface exemption: paved (`routemaker.surfaces`), but a wooden
    deck only where it is a cycleway's or a bicycle=designated path's bridge or
    boardwalk, so a wooden footbridge on a hiking path keeps its closure
    (OWNER-DECISIONS 440: nothing about access widens)."""
    return surfaces.is_hard_for_access(tags)


def is_natural_surface(tags: dict[str, str]) -> bool:
    return (tags.get("surface") or "") in NATURAL_SURFACES


def mtb_scale(tags: dict[str, str]) -> int | None:
    known = [
        g for key in singletrack.SCALE_KEYS if (g := singletrack.grade(tags.get(key))) is not None
    ]
    return max(known) if known else None


def upstream_open(tags: dict[str, str]) -> bool:
    """Whether the shipped transform (upstream's, with this project's remap)
    leaves a candidate way open to bicycles, from the tags alone. Access lists
    are narrowed first (`tags.narrow_access_lists`). Then: the bicycle table;
    then `vehicle`, which upstream reads for bicycles from 3.6.2
    (valhalla/valhalla#5802) - a public grant (`yes`, `designated`, ...) opens
    the way, a restricted one (`private`, `delivery`, ...) only where the class
    and `access` leave it open (the remap's `vehicle_reopens_for_bicycle`
    closes the rest), and `no`, `agricultural`, `forestry` or `discouraged`
    (and `emergency` or `psv`, in the remap) close it; then access; then
    impassability (`smoothness=impassable` closes from 3.6.0,
    valhalla/valhalla#5023); then the class default (path open; footway,
    pedestrian, bridleway closed), whatever `sac_scale` says, which
    upstream does not read for a bicycle."""
    highway = tags.get("highway")
    if highway not in CANDIDATE_HIGHWAY:
        return False
    tags = osm_tags.narrow_access_lists(tags)
    bicycle = tags.get("bicycle")
    if bicycle is not None:
        # A list still standing after the narrowing is grants alone, which
        # upstream reads part by part (valhalla/valhalla#5560).
        return any(part.strip() in UPSTREAM_BICYCLE_OPEN for part in bicycle.split(";"))
    vehicle = tags.get("vehicle")
    if vehicle is not None:
        parts = [part.strip() for part in vehicle.split(";")]
        if any(UPSTREAM_VEHICLE_ACCESS.get(part) for part in parts):
            if all(part in osm_tags.PERMISSIVE_ACCESS for part in parts):
                return True
            return highway == "path" and tags.get("access") not in UPSTREAM_ACCESS_CLOSED
        if UPSTREAM_VEHICLE_ACCESS.get(vehicle) is False or vehicle in REMAP_VEHICLE_CLOSES:
            return False
    if tags.get("access") in UPSTREAM_ACCESS_CLOSED:
        return False
    if tags.get("impassable") == "yes" or tags.get("smoothness") == "impassable":
        return False
    # `sac_scale` is not read for a bicycle at all (FOLLOWUP-VALHALLA-36-LEFTOVERS,
    # item 3): upstream's transform reads it only in its ferry-and-rail branch
    # (lua/vendor/graph_upstream.lua), the parser keeps it for the pedestrian
    # costing alone, and a 3.9.1 tile build shows a footway with
    # `sac_scale=hiking` closed and a path with `mountain_hiking` open
    # (tests/test_tile_build_access.py). This model used to call the first open
    # and the second closed, so the trail rules skipped the path, which stayed
    # routable; it now takes the `sac_scale` reason like any other rated path.
    return highway == "path"


def kept_by_class(tags: dict[str, str]) -> bool:
    """A sidewalk, crossing or sidepath: never touched."""
    return facility._sidewalk_or_crossing(tags) or bool(
        {tags.get(key) for key in facility.CROSSING_KEYS} & {"sidewalk", "crossing"}
    )


def hard_or_loose(tags: dict[str, str]) -> bool:
    return is_hard_surface(tags) or (tags.get("surface") or "") in LOOSE_EXEMPT_SURFACES


def has_exemption(tags: dict[str, str], routes: WayRoutes) -> bool:
    if hard_or_loose(tags) or routes.keeping_route:
        return True
    if tags.get("smoothness") in SMOOTH_ENOUGH or tags.get("tracktype") in TRACKTYPE_FIRM:
        return True
    width = width_m(tags)
    if width is not None and width >= 2.0:
        return True
    return mtb_scale(tags) == 0


def is_mtb_class(tags: dict[str, str], routes: WayRoutes = NO_ROUTES) -> bool:
    """The mountain-bike class; rated singletrack is singletrack's own."""
    if tags.get("highway") not in CANDIDATE_HIGHWAY:
        return False
    if kept_by_class(tags) or singletrack.is_singletrack(tags):
        return False
    if hard_or_loose(tags) or routes.keeping_route:
        return False
    if tags.get("tracktype") in TRACKTYPE_FIRM:
        return False
    width = width_m(tags)
    if width is not None and width >= 2.0:
        return False
    # mtb:scale of 1 or more is not asked here: such a way that is not paved or
    # gravel is rated singletrack, which returned above and is closed everywhere.
    scale = mtb_scale(tags)
    if tags.get("smoothness") in BAD_SMOOTHNESS or tags.get("sac_scale") in DEMANDING_SAC_SCALE:
        return True
    if tags.get("smoothness") in SMOOTH_ENOUGH or scale == 0:
        return False
    return is_natural_surface(tags)


# The bicycle values that let a bike onto a trail without saying it was built for one.
ALLOWED_BICYCLE = frozenset({"yes", "permissive"})


def _unsurfaced_wild_trail(tags: dict[str, str], routes: WayRoutes, in_park: bool) -> bool:
    """A plain path bikes may use, inside a park or protected area or on a hiking route,
    that says nothing of its surface: the mountain-bike class, not an LTS 1 path.

    The owner, 2026-12-01, on CREW Flint Pen Strand (Bonita Springs, FL), whose trails
    carry only `highway=path`, a name and the `bicycle=yes` the land manager's rule gave
    them: "Why are these MTB trails not listed as such?" (he chose the general rule). The
    same plain path with no bicycle tag is closed as `park_path` or `hiking_route`, and
    adding the land manager's yes made it a standard route's calm path instead. An unknown
    surface there is most likely dirt, so the yes opens it as the plain-path rules would
    for a mountain-bike loop: open on the off-road and Mountain Bike graphs, off the
    standard ones. `bicycle=designated` is a built bike path and is left out, as is any
    way with a surface, smoothness, tracktype or width tag, or on a bicycle route."""
    if tags.get("highway") != "path" or tags.get("bicycle") not in ALLOWED_BICYCLE:
        return False
    if not (in_park or routes.hiking) or routes.bicycle_route:
        return False
    return _says_nothing_of_surface(tags) and mtb_scale(tags) is None


def _says_nothing_of_surface(tags: dict[str, str]) -> bool:
    """No surface, smoothness, tracktype or width tag."""
    return all(tags.get(key) is None for key in ("surface", "smoothness", "tracktype")) and (
        width_m(tags) is None
    )


def verdict(
    tags: dict[str, str], routes: WayRoutes = NO_ROUTES, in_park: bool = False
) -> str | None:
    """The rm:no_bicycle reason these rules give a way, or None. First match
    wins. singletrack, cbd_sidewalk, zoo and dismount are decided elsewhere and
    take precedence."""
    if not upstream_open(tags) or kept_by_class(tags):
        return None
    bicycle = tags.get("bicycle")
    if bicycle == "dismount":
        # The dismount rule decides it (`dismount_reasons`: walk a short one, close a long
        # one), never the mountain-bike class: a dirt trail signed "dismount" was opened, and
        # ridden, on the off-road and Mountain Bike graphs (terrain hunt 3, T3-1). Unclear
        # bicycle access is closed (the owner's rule).
        return None
    if bicycle is not None and bicycle not in PRIVATE_BICYCLE:
        if is_mtb_class(tags, routes) or _unsurfaced_wild_trail(tags, routes, in_park):
            return MTB
        return None
    if tags.get("access") in PRIVATE_ACCESS or bicycle in PRIVATE_BICYCLE:
        return PRIVATE
    if routes.keeping_route:
        return None
    hard = is_hard_surface(tags)
    if tags.get("sac_scale") is not None and not hard:
        return SAC_SCALE
    if tags.get("informal") == "yes":
        return INFORMAL
    if tags.get("highway") != "path":
        return None
    if tags.get("foot") in ("designated", "official") and not hard:
        return FOOT_DESIGNATED
    if tags.get("trail_visibility") in POOR_VISIBILITY and not hard:
        return TRAIL_VISIBILITY
    if routes.hiking and not routes.bicycle_route and not hard:
        if not routes.mtb:
            return HIKING_ROUTE
        # On a mountain-bike loop too, the hiking route is the mountain-bike class instead
        # (hunt A2, 2026-11-08), a natural surface included (terrain hunt 2, T1: below).
        return MTB
    if has_exemption(tags, routes):
        return None
    if is_natural_surface(tags):
        # An unrated dirt path on a `route=mtb` loop is the mountain-bike class, not closed
        # everywhere (terrain hunt 2, T1). The owner, 2026-11-08, asked whether such a trail
        # counts as open to bikes: "Yes, it's most likely that these are very easy trails
        # that nobody bothers to rate." Membership is the same evidence of bicycle use a
        # rating is (`pipeline.trail_closures.RATING_OPENS`), and before this the better-
        # mapped trail (its dirt surface tagged) was closed to Mountain Bike while the same
        # way with no surface tag, in a park, was open to it. Closed on the standard graphs
        # still; open on the off-road and Mountain Bike graphs and drawn on the layer.
        return MTB if routes.mtb else NATURAL_SURFACE
    snow = tags.get("snowmobile") in OPEN_USE and tags.get("foot") not in OPEN_USE
    if snow and not (routes.bicycle_route or routes.mtb):
        return SNOWMOBILE
    if in_park and not routes.bicycle_route and _says_nothing_of_surface(tags):
        # A plain path on a mountain-bike loop in a park: the mountain-bike class (A2).
        return MTB if routes.mtb else PARK_PATH
    return None


# -- bicycle=dismount connectors ----------------------------------------------


def is_dismount(tags: dict[str, str]) -> bool:
    return tags.get("highway") in CANDIDATE_HIGHWAY and tags.get("bicycle") == "dismount"


def is_tunnel_walk(tags: dict[str, str]) -> bool:
    """A footway signed walk-your-bike in a tunnel."""
    return (
        is_dismount(tags)
        and tags.get("highway") == "footway"
        and tags.get("footway") in (None, "sidewalk")
        and tags.get("tunnel") == "yes"  # not a passage through a building
        and tags.get("indoor") in (None, "no")
    )


def dismount_chains(
    ways: Iterable[tuple[int, dict[str, str], Sequence[int], float]],
) -> dict[int, float]:
    """Length in metres of the connected run of dismount ways each way is part
    of (ways sharing a node are one connector). `ways` is (id, tags, node ids,
    length in metres)."""
    parent: dict[int, int] = {}

    def find(a: int) -> int:
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a

    members = []
    for osm_id, tags, node_ids, length in ways:
        if is_dismount(tags):
            parent[osm_id] = osm_id
            members.append((osm_id, node_ids, length))
    by_node: dict[int, int] = {}
    for osm_id, node_ids, _length in members:
        for node in node_ids:
            other = by_node.setdefault(node, osm_id)
            if other != osm_id:
                parent[find(osm_id)] = find(other)
    totals: dict[int, float] = defaultdict(float)
    for osm_id, _nodes, length in members:
        totals[find(osm_id)] += length
    return {osm_id: totals[find(osm_id)] for osm_id, _nodes, _length in members}


def dismount_reasons(
    chains: dict[int, float], open_air: dict[int, float] | None = None
) -> tuple[set[int], set[int]]:
    """(kept and flagged walk-your-bike, closed): under DISMOUNT_KEEP_M stays, and under
    TUNNEL_KEEP_M where no more than that is outside a tunnel. `open_air` is the chains with each
    tunnel walk (`is_tunnel_walk`) counted as no length; without it, no chain is in a tunnel."""
    outside = chains if open_air is None else open_air
    kept = {
        osm_id
        for osm_id, metres in chains.items()
        if outside[osm_id] < DISMOUNT_KEEP_M and metres < TUNNEL_KEEP_M
    }
    return kept, set(chains) - kept
