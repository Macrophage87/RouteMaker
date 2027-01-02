"""The ways a rebuild closes to bicycles for the NO-BIKE-PATHS rules.

Pure: it takes the rebuild's ways and what the extract says about routes and
places, and answers which way gets which `rm:no_bicycle` reason
(`routemaker.trailaccess`, `routemaker.zoo`), which short `bicycle=dismount`
connectors stay and are flagged "walk your bike here" (OWNER-DECISIONS 291(5)),
which sidewalks, crosswalks and short footway links are ridden as a last resort
(`routemaker.sidewalks`), and which ways are the Zoo's destination-only
spur. `pipeline.run` calls it from `classify_facilities` and writes the answers
on the extract and the segment table.

NPS units: 36 CFR 4.30, federal law, closes every unpaved way, and every path, track
or bridleway with no surface, in a unit of the National Park System that is not
designated for bicycles (paved ways are never judged)
(`restricted_areas.nps_closures`, `rm:no_bicycle=nps_unpaved`); `closures` gives the
ways it names that reason. A park whose own published rule is stricter still (every
unpaved road, Shenandoah) and its designated routes are in `restricted_areas.NPS_PARK_RULES`.

Federal wilderness: 16 U.S.C. 1133(c), federal law, closes every trail and track inside one
(`restricted_areas.wilderness_closures`, `rm:no_bicycle=wilderness`).

A business district's sidewalks, where the state's law bars riding there (Pennsylvania, 75
Pa.C.S. 3508(b); `business_districts`, `rm:no_bicycle=business_sidewalk`), and every sidewalk where
a state's or city's law bars riding on them all (`rm:no_bicycle=banned_sidewalk`): closed, but
walked where a trail or a short link needs one to reach the street.
"""

from __future__ import annotations

import logging
from collections import Counter
from collections.abc import Collection, Iterable, Mapping, Sequence, Set
from dataclasses import dataclass, field

from routemaker import (
    aisle_links,
    cbd,
    facility,
    gated,
    short_links,
    sidewalks,
    singletrack,
    station_links,
    trailaccess,
    zoo,
)
from routemaker.cbd import Polygon

from .business_districts import NO_BICYCLE as BUSINESS_NO_BICYCLE
from .business_districts import NO_RIDING, WALKABLE
from .extract import Way
from .restricted_areas import (
    ATV_NO_BICYCLE,
    GOLF_NO_BICYCLE,
    MILITARY_NO_BICYCLE,
    NPS_NO_BICYCLE,
    SECURED_NO_BICYCLE,
    STATE_WILDERNESS_NO_BICYCLE,
    TRACK_NO_BICYCLE,
    WILDERNESS_NO_BICYCLE,
    WORKS_NO_BICYCLE,
    Area,
    reopened_by_override,
    ways_inside,
)
from .variants import Variant

logger = logging.getLogger(__name__)

# The hook for per-park rules (OWNER-DECISIONS 291(6): "Tags now, parks after
# review"). The general NPS rule (36 CFR 4.30) now closes every unpaved way, and every
# unsurfaced path, track or bridleway, not designated for bicycles in every NPS unit
# (`restricted_areas.nps_closures`),
# and a park's own published rule is `restricted_areas.NPS_PARK_RULES`.
# Empty on purpose.
PARK_RULES: Mapping[int, str] = {}

# Precedence, first match wins: a rule above has already said what the way is.
# A military area's closure (`restricted_areas.military_closures`) comes first: no graph
# reopens it, the off-road one included, whatever else the way is; and a secured
# federal compound's (`restricted_areas.secured_closures`, owner report 2026-10-06) next,
# and a working site's (`restricted_areas.works_closures`, owner report 2026-10-12), and a
# golf course's (`restricted_areas.golf_closures`, owner report 2026-10-21), and a National
# Park Service unit's (`restricted_areas.nps_closures`, 36 CFR 4.30), and a federal
# wilderness's (`restricted_areas.wilderness_closures`, 16 U.S.C. 1133(c)), and a farm track's
# (`restricted_areas.track_closures`, owner report 2026-10-21), and an ATV and off-road
# motorcycle trail's (`restricted_areas.atv_closures`: shared with off-road vehicles, ridden by
# the Mountain Bike ride type alone, the owner's choice of 2026-12-24).
ORDER = (
    MILITARY_NO_BICYCLE,
    SECURED_NO_BICYCLE,
    WORKS_NO_BICYCLE,
    GOLF_NO_BICYCLE,
    NPS_NO_BICYCLE,
    WILDERNESS_NO_BICYCLE,
    STATE_WILDERNESS_NO_BICYCLE,
    TRACK_NO_BICYCLE,
    ATV_NO_BICYCLE,
    gated.NO_BICYCLE,
    "zoo",
    singletrack.NO_BICYCLE,
    cbd.NO_BICYCLE,
    *trailaccess.TAG_REASONS,
    NO_RIDING,
    BUSINESS_NO_BICYCLE,
)

# Reasons that only the standard graphs close: the off-road graph keeps them
# open (OWNER-DECISIONS 291(2)). Since the owner's choice of 2026-10-19 ("Rated, MTB and
# Gravel") it keeps the drawn singletrack open as well, as the Mountain Bike graph does
# (`offroad_graph_keeps`).
OFFROAD_KEEPS = frozenset({trailaccess.MTB})
# Reasons whose ways the Mountain Bike ride type rides (`segment.mtb_only`). An ATV and
# off-road motorcycle trail is one, behind a switch (the owner, 2026-12-24: riding is legal,
# but "Bikes and off road vehicles don't mix that well"; then "Have a switch, by default off to
# add atv trails too"): the Mountain Bike graph alone keeps it open (`mtb_graph_keeps`), marked
# `rm:atv` (`atv_switched`) so that a ride with the switch off never enters it (the router's
# `exclude_tolls`, `core.routing.atv_trails`), and a route on it is warned
# (`routemaker.hazards.ATV`). It has no difficulty level: the trails' colors rate them for
# ATVs, not bikes (`mtb_level` reads singletrack alone).
MTB_ONLY = frozenset({trailaccess.MTB, singletrack.NO_BICYCLE, ATV_NO_BICYCLE})
# The Mountain Bike graph's own closure (`pipeline.variants.Variant.MTB`): a trail mapped
# closed when wet (`routemaker.mtbmode.closed_when_wet`), closed on that graph alone.
WET = "wet"


def mtb_graph_keeps(reason: str | None, osm_id: int, drawn_singletrack: Set[int]) -> bool:
    """Whether the Mountain Bike graph keeps a closed way open (docs/MTB-TOPO-PLAN.md, slice 6):
    the mountain-bike class (`mtb`), as the off-road graph does, and rated singletrack that
    nothing but its rating closes (`drawn_singletrack`, the ways the mountain-bike layer draws
    in their level's colour). A singletrack way that a tag rule would close without its rating
    (bicycle=no, a hiking-only footpath, private, a park rule, err closed) or a walk-your-bike
    way is not drawn, and so stays closed here too: bike-banned and hiking-only trails always
    stay closed (the owner's defaults of 2026-10-11). An ATV and off-road motorcycle trail
    (`ATV_NO_BICYCLE`) is kept open here alone (the owner, 2026-12-24). Every other reason
    stays closed."""
    if reason in (trailaccess.MTB, ATV_NO_BICYCLE):
        return True
    return reason == singletrack.NO_BICYCLE and osm_id in drawn_singletrack


def atv_switched(variant: Variant, reason: str | None, on_graph: str | None) -> bool:
    """Whether a way is an ATV trail this graph keeps open behind the rider's "ATV trails"
    switch (the owner, 2026-12-24: "Have a switch, by default off to add atv trails too"): the
    rebuild's `reason` is the ATV rule's and the graph's own (`graph_reason`) left it open, which
    only the Mountain Bike graph does. The extract marks it `rm:atv=yes`; lua/graph.lua makes it
    the graph's only toll edge, so the router's `exclude_tolls` keeps a ride with the switch off
    off it, not even as a last resort (`core.routing.atv_trails`)."""
    return variant is Variant.MTB and reason == ATV_NO_BICYCLE and on_graph is None


def offroad_graph_keeps(reason: str | None, osm_id: int, offroad_singletrack: Set[int]) -> bool:
    """Whether the off-road graph (Gravel, Mountain Goat) keeps a closed way open: the
    mountain-bike class, and, since the owner's choice of 2026-10-19 ("Rated, MTB and
    Gravel"), the drawn rated singletrack up to `singletrack.OFFROAD_MAX_LEVEL`
    (`offroad_singletrack`), which the Mountain Bike graph keeps too."""
    return reason in OFFROAD_KEEPS or (
        reason == singletrack.NO_BICYCLE and osm_id in offroad_singletrack
    )


def graph_reason(
    variant: Variant,
    reason: str | None,
    osm_id: int,
    drawn_singletrack: Set[int],
    wet_closed: Set[int],
    offroad_singletrack: Set[int] = frozenset(),
) -> str | None:
    """The `rm:no_bicycle` reason a way carries on one graph, or None for open: the
    rebuild's reason, less what the off-road graph keeps open (`OFFROAD_KEEPS`) and what the
    Mountain Bike graph keeps open (`mtb_graph_keeps`); on the Mountain Bike graph a way
    mapped closed when wet is closed (`WET`) whatever else it is."""
    if variant is Variant.OFFROAD and reason is not None:
        if reason in OFFROAD_KEEPS:
            reason = None
        elif offroad_graph_keeps(reason, osm_id, offroad_singletrack):
            # Rated singletrack (2026-10-19), and closed when wet as on the Mountain Bike graph.
            reason = WET if osm_id in wet_closed else None
    if variant is Variant.MTB:
        if mtb_graph_keeps(reason, osm_id, drawn_singletrack):
            reason = None
        if reason is None and osm_id in wet_closed:
            reason = WET
    return reason


@dataclass
class TrailClosures:
    # way id -> the `rm:no_bicycle` reason, from every rule here
    reasons: dict[int, str] = field(default_factory=dict)
    # short bicycle=dismount connectors kept, flagged for the route description
    walk_bike: set[int] = field(default_factory=set)
    # of those, the tunnel footways kept only by the longer limit (`trailaccess.TUNNEL_KEEP_M`),
    # which the graph prices as the sidewalks they are, so a way to ride round one wins
    tunnel_walks: set[int] = field(default_factory=set)
    # sidewalks, crosswalks and short footway links ridden as a last resort
    # (`routemaker.sidewalks`; the owner, 2026-10-20)
    sidewalk_rides: set[int] = field(default_factory=set)
    # the short links among them, where a bike way stops (`sidewalks.links`)
    sidewalk_links: set[int] = field(default_factory=set)
    # footways into rail stations (`routemaker.station_links`) and short informal
    # connectors (`sidewalks.is_informal_connector`), walked, each also in `walk_bike`
    walk_links: set[int] = field(default_factory=set)
    # walkways at rail platforms that `bicycle=yes` opens (`station_links.platform_walks`),
    # walked, not ridden as a path; each also in `walk_bike`
    platform_walks: set[int] = field(default_factory=set)
    # the Zoo spur: open, destination-only
    destination_only: set[int] = field(default_factory=set)
    # parking aisles where a trail ends, routed as plain service roads
    # (`routemaker.aisle_links`; the owner, 2026-10-26)
    aisle_links: set[int] = field(default_factory=set)
    # short links the trail rules close, reopened (`routemaker.short_links`; the owner,
    # 2026-10-28): way id -> walked (True) or ridden (False); their reasons are lifted
    short_links: dict[int, bool] = field(default_factory=dict)
    # those of them the off-road and Mountain Bike graphs already rode (the mountain-bike
    # class): walked on the standard graphs alone
    short_links_mtb: set[int] = field(default_factory=set)
    # rated singletrack that nothing but the rating closes: the map draws it on the
    # mountain-bike trail layer, in its level's colour (OWNER-DECISIONS 456; `drawn_singletrack`)
    drawn_singletrack: set[int] = field(default_factory=set)
    # the drawn singletrack the off-road graph rides too: up to singletrack.OFFROAD_MAX_LEVEL
    # (the owner's choice of 2026-10-19; `offroad_graph_keeps`)
    offroad_singletrack: set[int] = field(default_factory=set)

    def reason(self, osm_id: int) -> str | None:
        return self.reasons.get(osm_id)

    def mtb_only(self) -> set[int]:
        return {osm_id for osm_id, reason in self.reasons.items() if reason in MTB_ONLY}

    def counts(self) -> Counter:
        return Counter(self.reasons.values())


def mtb_level(reason: str | None, tags: dict[str, str]) -> int | None:
    """The difficulty level the rebuild writes (`segment.mtb_level`; OWNER-DECISIONS 456):
    `routemaker.singletrack.mtb_level` on a way closed as rated singletrack, None on every
    other. So a level always means closed on every graph, and the legend's "Not used for
    routes" holds for every coloured line: a mountain-bike-class way whose rating the
    singletrack rule does not read (`S2`, `0-2`) stays the grey dashes the off-road graph
    rides (review of slice 2)."""
    return singletrack.mtb_level(tags) if reason == singletrack.NO_BICYCLE else None


def drawn_singletrack(tags: dict[str, str], routes: trailaccess.WayRoutes, in_park: bool) -> bool:
    """Whether a rated singletrack way is drawn on the mountain-bike trail layer
    (OWNER-DECISIONS 454, 456; docs/MTB-TOPO-PLAN.md, slice 2): only where the rating is
    all that closes it. The tag rules it would meet without the rating (`trailaccess.
    verdict`: private, a park path, a footpath for walkers, err closed and the rest) and a
    walk-your-bike way keep it off the map, as they keep any other trail off it, so the
    layer never draws a trail a bicycle may not be allowed on ("err closed", 330). The
    mountain-bike class (`mtb`) is no such rule: it is the layer's own. A way upstream's
    own access reading already closes (`bicycle=no`, a footway with no bicycle tag) is not
    drawn either: `verdict` answers None for it only because there is nothing left to close.

    A natural surface with no bicycle tag (`natural_surface`) is no such rule on a rated
    trail (the owner's choice of 2026-10-19, "Rated, MTB and Gravel"): a difficulty rating
    means mappers saw bicycles ride it. Unrated, it stays closed (`trailaccess.verdict`)."""
    if trailaccess.is_dismount(tags) or not trailaccess.upstream_open(tags):
        return False
    return trailaccess.verdict(tags, routes, in_park) in RATING_OPENS


# The tag rules' answers that a difficulty rating does not overrule into a closure: none,
# the mountain-bike class, a natural surface with no bicycle tag (2026-10-19) and a
# snowmobile trail.
RATING_OPENS = (
    None,
    trailaccess.MTB,
    trailaccess.NATURAL_SURFACE,
    trailaccess.SNOWMOBILE,
)


def park_paths(ways: Iterable[Way], park_areas: list[Area]) -> set[int]:
    """The plain `highway=path` ways inside a park or protected area."""
    placed = [(way.osm_id, way.tags, way.coordinates) for way in ways]
    return ways_inside(placed, park_areas, lambda tags: tags.get("highway") == "path")


def closures(
    ways: Iterable[Way],
    routes: Mapping[int, trailaccess.WayRoutes],
    park_areas: list[Area],
    zoo_polygon: list[Polygon] | None = None,
    military: Collection[int] = frozenset(),
    secured: Collection[int] = frozenset(),
    reopened: Collection[int] = frozenset(),
    works: Collection[int] = frozenset(),
    golf: Collection[int] = frozenset(),
    tracks: Collection[int] = frozenset(),
    atv: Collection[int] = frozenset(),
    behind_gates: Collection[int] = frozenset(),
    beach_paths: Collection[int] = frozenset(),
    nps: Collection[int] = frozenset(),
    wilderness: Collection[int] = frozenset(),
    state_wilderness: Collection[int] = frozenset(),
    business: Collection[int] = frozenset(),
    banned: Collection[int] = frozenset(),
) -> TrailClosures:
    """Every NO-BIKE-PATHS closure, by way, and the ways `military` names (closed
    inside a military area, owner report 2026-10-05) and `secured` names (closed
    inside a secured federal compound, 2026-10-06) and `works` names (closed inside a
    quarry, a landfill or an industrial area, 2026-10-12) and `golf` names (a golf
    course's cart paths and drives, 2026-10-21) and `tracks` names (a farm or forest
    track with no sign it is public, 2026-10-21) and `atv` names (an ATV and off-road
    motorcycle trail, shared with off-road vehicles: the Mountain Bike graph's alone) and `nps`
    names (unpaved or a trail in a National Park Service unit, not designated for bicycles:
    36 CFR 4.30) and `wilderness` names (a trail or track in a federal wilderness: 16 U.S.C.
    1133(c)), of which `state_wilderness` are New York's own (6 NYCRR 196.7),
    and `behind_gates` names (a street
    behind a closed gate, 2026-11-26, `routemaker.gated`) under their own reasons. `business`
    names the sidewalks a state's law closes in a business district and `banned` those a law
    closes everywhere (`business_districts`), where no other rule does.

    `reopened` are the ways an approved access override wrote a bicycle key on. A
    mountain-bike-class way whose override lets a bicycle through is open, and so
    not `mtb_only` either: the map draws it as a way to ride, as the router rides it
    ("err closed", reopened by override with evidence; OWNER-DECISIONS 330). Any
    other bicycle key already ends the tag rules' closures (`trailaccess.verdict`)."""
    ways = list(ways)
    result = TrailClosures()
    in_park = park_paths(ways, park_areas)
    walks = [
        (way.osm_id, way.tags, way.node_ids, facility._length_m(way.coordinates))
        for way in ways
        if trailaccess.is_dismount(way.tags)
    ]
    chains = trailaccess.dismount_chains(walks)
    tunnels = {osm_id for osm_id, tags, _nodes, _m in walks if trailaccess.is_tunnel_walk(tags)}
    open_air = trailaccess.dismount_chains(
        (osm_id, tags, nodes, 0.0 if osm_id in tunnels else metres)
        for osm_id, tags, nodes, metres in walks
    )
    kept, long_dismount = trailaccess.dismount_reasons(chains, open_air)
    spur = zoo.spur_ways()
    for way in ways:
        osm_id, tags = way.osm_id, way.tags
        if osm_id in spur and not (
            osm_id in military
            or osm_id in secured
            or osm_id in works
            or osm_id in golf
            or osm_id in tracks
            or osm_id in atv
            or osm_id in nps
            or osm_id in wilderness
            or osm_id in behind_gates
        ):
            # Open and destination-only: no rule closes it (and nothing but the
            # Zoo rule would), so it is not asked.
            result.destination_only.add(osm_id)
            continue
        reason = None
        if osm_id in military:
            reason = MILITARY_NO_BICYCLE
        elif osm_id in secured:
            reason = SECURED_NO_BICYCLE
        elif osm_id in works:
            reason = WORKS_NO_BICYCLE
        elif osm_id in golf:
            reason = GOLF_NO_BICYCLE
        elif osm_id in nps:
            reason = NPS_NO_BICYCLE
        elif osm_id in wilderness:
            reason = (
                STATE_WILDERNESS_NO_BICYCLE if osm_id in state_wilderness else WILDERNESS_NO_BICYCLE
            )
        elif osm_id in tracks:
            reason = TRACK_NO_BICYCLE
        elif osm_id in atv:
            reason = ATV_NO_BICYCLE
        elif osm_id in behind_gates:
            reason = gated.NO_BICYCLE
        elif zoo.closed_way(osm_id, tags, way.coordinates, zoo_polygon):
            reason = zoo.NO_BICYCLE
        elif singletrack.is_singletrack(tags):
            reason = singletrack.NO_BICYCLE
            if drawn_singletrack(
                tags, routes.get(osm_id, trailaccess.NO_ROUTES), osm_id in in_park
            ):
                result.drawn_singletrack.add(osm_id)
                level = singletrack.mtb_level(tags)
                if level is not None and level <= singletrack.OFFROAD_MAX_LEVEL:
                    result.offroad_singletrack.add(osm_id)
        elif cbd.barred_sidewalk(tags, way.coordinates):
            reason = cbd.NO_BICYCLE
        elif station_links.is_escalator(tags):
            # Never by bicycle (WMATA: "Use the elevators (never escalators)"); upstream
            # opens steps by class (`routemaker.station_links`, the owner, 2026-10-20).
            reason = station_links.ESCALATOR
        elif osm_id in beach_paths:
            # A beach path along the tide line (`pipeline.beaches`) is the beach riding it
            # was built for, not a mountain-bike trail: its sand surface put it in the
            # mountain-bike class (the owner, 2026-12-02, "turn beaches off as mtb trails").
            # The places above (military, secured, works...) still close it.
            reason = None
        else:
            way_routes = routes.get(osm_id, trailaccess.NO_ROUTES)
            reason = trailaccess.verdict(tags, way_routes, osm_id in in_park)
            if reason == trailaccess.MTB and osm_id in reopened and reopened_by_override(tags):
                reason = None
            if reason is None and osm_id in long_dismount:
                reason = trailaccess.DISMOUNT
            if reason is None and osm_id in banned:
                reason = NO_RIDING
            if reason is None and osm_id in business:
                reason = BUSINESS_NO_BICYCLE
        if reason is not None:
            result.reasons[osm_id] = reason
        elif osm_id in kept:
            result.walk_bike.add(osm_id)
            if osm_id in tunnels and chains[osm_id] >= trailaccess.DISMOUNT_KEEP_M:
                result.tunnel_walks.add(osm_id)
    return result


# The closures a short link lifts (`routemaker.short_links`; the owner, 2026-10-28, "Ride
# paved/unknown, walk dirt"): what the tag rules say of a trail's surface, rating or kind,
# and a farm track's or a working site's place. Never a private way, a military or secured
# area, a golf course, the Zoo, singletrack, the CBD's sidewalks, an escalator, a long
# dismount chain, an informal path (`sidewalks` walks short ones) or an agency prohibition.
# A National Park Service unit's (36 CFR 4.30) is lifted only on a link that touches a
# trail, and always walked (`NPS_WALKED`): a bicycle walked is a pedestrian, which the law
# allows, so a short walkway from a street to the Mount Vernon Trail still joins them.
# Never a federal wilderness's: its rules bar possessing a bicycle, walked or ridden. Nor New
# York's own: its rule bars riding alone, but no walk with a bicycle is planned through one.
SHORT_LINK_REOPENS = frozenset(
    {
        trailaccess.MTB,
        trailaccess.NATURAL_SURFACE,
        trailaccess.PARK_PATH,
        trailaccess.FOOT_DESIGNATED,
        trailaccess.TRAIL_VISIBILITY,
        trailaccess.HIKING_ROUTE,
        trailaccess.SAC_SCALE,
        TRACK_NO_BICYCLE,
        WORKS_NO_BICYCLE,
        NPS_NO_BICYCLE,
    }
)
# Of those, the ones lifted only on a link that touches a trail (the owner, 2026-10-29: "Keep
# short farm tracks and working-site links only where they connect to a trail"): between two
# streets a short farm lane or works road is the likely private case "err closed" shuts.
SHORT_LINK_TRAIL_ONLY = frozenset({TRACK_NO_BICYCLE, WORKS_NO_BICYCLE, NPS_NO_BICYCLE})
# The reasons whose short links are walked whatever their surface: the law allows no ride.
NPS_WALKED = frozenset({NPS_NO_BICYCLE})


def add_short_links(result: TrailClosures, ways: Iterable[Way]) -> None:
    """Reopen the short links the trail rules close (`routemaker.short_links`), once every
    closure is in `result.reasons`, the agency prohibitions included, and before the
    sidewalk links, which may then lead on through them. A walked one is in `walk_bike`."""
    ways = list(ways)
    found = short_links.links(
        [
            (
                way.osm_id,
                way.tags,
                way.node_ids,
                node_coordinates(way)
                if short_links.is_candidate(
                    way.tags, result.reasons.get(way.osm_id), SHORT_LINK_REOPENS
                )
                else (),
            )
            for way in ways
        ],
        result.reasons,
        SHORT_LINK_REOPENS,
        closed=result.destination_only,
        trail_only=SHORT_LINK_TRAIL_ONLY,
    )
    for osm_id, walk in list(found.items()):
        reason = result.reasons.pop(osm_id)
        if reason in NPS_WALKED:
            walk = found[osm_id] = True
        if walk:
            result.walk_bike.add(osm_id)
            if reason in OFFROAD_KEEPS:
                result.short_links_mtb.add(osm_id)
    result.short_links = found


def add_sidewalk_rides(result: TrailClosures, ways: Iterable[Way]) -> None:
    """Find the footways ridden as a last resort (`routemaker.sidewalks`) once every closure
    is in `result.reasons`, the agency prohibitions included, and the short informal
    connectors a link walks (`sidewalks.is_informal_connector`), opened as walk-your-bike
    links (`walk_links`, `walk_bike`). A sidewalk the law bars riding on
    (`business_districts`) takes part as any sidewalk does, but a link over one is walked, not
    ridden: a rider on foot is a pedestrian."""
    ways = list(ways)
    # An informal connector closed only for being informal, by the trail rules
    # (`trailaccess.INFORMAL`) or by upstream (a footway with no bicycle tag): `links` may
    # open it, walked (Glen Haven Park, as the owner reported). One the rules leave open
    # (on a national bicycle route) is ridden already and left alone.
    walkable = {
        way.osm_id
        for way in ways
        if sidewalks.is_informal_connector(way.tags)
        and (
            result.reasons.get(way.osm_id) == trailaccess.INFORMAL
            or (way.osm_id not in result.reasons and trailaccess.upstream_open(way.tags) is False)
        )
    }
    barred = barred_sidewalks(result, ways)
    closed = (set(result.reasons) - walkable - barred) | result.destination_only
    placed = [
        (
            way.osm_id,
            way.tags,
            way.node_ids,
            node_coordinates(way) if sidewalks.takes_part(way.tags) else (),
        )
        for way in ways
    ]
    found = set(sidewalks.links(placed, closed=closed, walkable=walkable))
    # Street-end cut-throughs (the owner, 2026-10-28), ridden as the links are.
    found |= set(sidewalks.cut_throughs(placed, closed=closed | walkable))
    # Crosswalks that carry a trail across a road (the owner, 2026-11-19), priced as links.
    found |= sidewalks.trail_crossings(placed, closed=closed | walkable)
    # A trail's few-metre join to a crosswalk or sidewalk at a corner (Ashburn Village Blvd),
    # priced as a link.
    found |= sidewalks.stubs(placed, closed=closed | walkable)
    # Short footways that close a gap between open ways the network joins only far round
    # (the owner, 2026-11-20), priced as links.
    found |= sidewalks.gap_links(
        placed,
        closed=closed | walkable,
        locate=lambda index: node_coordinates(ways[index]),
        also_open=found,
    )
    walked = found & (walkable | barred)
    walk(result, walked)
    result.sidewalk_links = found - walked
    result.sidewalk_rides = result.sidewalk_links | {
        way.osm_id
        for way in ways
        if way.osm_id not in closed and way.osm_id not in barred and sidewalks.rideable(way.tags)
    }


def barred_sidewalks(result: TrailClosures, ways: Iterable[Way]) -> set[int]:
    """The sidewalks closed only by a law against riding on them, which may be walked."""
    return {
        way.osm_id
        for way in ways
        if result.reasons.get(way.osm_id) in WALKABLE and sidewalks.rideable(way.tags)
    }


def walk(result: TrailClosures, walked: Set[int]) -> None:
    """Open `walked` as walk-your-bike links, lifting their closures."""
    for osm_id in walked:
        result.reasons.pop(osm_id, None)
    result.walk_links |= walked
    result.walk_bike |= walked


def add_station_links(
    result: TrailClosures,
    ways: Iterable[Way],
    ways_in: Iterable[tuple[float, float]],
    docks: Iterable[tuple[float, float]],
) -> None:
    """Open the footways into Metro and MARC stations, and from the ferry landings `docks`, as
    walk-your-bike links (`routemaker.station_links`; the owner, 2026-10-20, 2026-12-27),
    after every closure is in `result.reasons` and the ridden sidewalks are found
    (`add_sidewalk_rides`), and flag them `walk_bike`. A sidewalk the law bars
    riding on may be part of one: it is walked."""
    ways = list(ways)
    barred = barred_sidewalks(result, ways)
    placed = [
        (
            way.osm_id,
            way.tags,
            way.node_ids,
            node_coordinates(way) if sidewalks.is_link_candidate(way.tags) else (),
        )
        for way in ways
    ]
    closed = (set(result.reasons) - barred) | result.destination_only
    found = set(station_links.links(placed, ways_in, closed=closed))
    from_docks = set(station_links.dock_links(placed, docks, closed=closed))
    # A footway already ridden stays ridden.
    from_docks -= result.sidewalk_rides | result.sidewalk_links
    logger.info("footways walked from ferry landings: %d ways", len(from_docks))
    found |= from_docks
    walk(result, found)
    # Walked, not ridden: a station's or landing's footway is no last-resort sidewalk.
    result.sidewalk_rides -= found
    result.sidewalk_links -= found


def add_platform_walks(
    result: TrailClosures, ways: Iterable[Way], platform_nodes: set[int]
) -> None:
    """Walk the `bicycle=yes` walkways at rail platforms (`station_links.platform_walks`;
    the owner, 2026-10-27, Kensington's wheelchair ramp drawn as a bike path), after every
    closure is in `result.reasons`, and flag them `walk_bike`."""
    found = station_links.platform_walks(
        [
            (
                way.osm_id,
                way.tags,
                way.node_ids,
                node_coordinates(way) if station_links.is_platform_walk_candidate(way.tags) else (),
            )
            for way in ways
        ],
        platform_nodes,
        closed=set(result.reasons) | result.destination_only,
    )
    result.platform_walks = found
    result.walk_bike |= found
    result.sidewalk_rides -= found
    result.sidewalk_links -= found


def add_aisle_links(result: TrailClosures, ways: Iterable[Way]) -> None:
    """Find the parking aisles that join a trail's dead end to another
    bicycle-open way (`routemaker.aisle_links`), after every closure is in `result.reasons`,
    so a link never leads onto a way something closes."""
    result.aisle_links = aisle_links.links(
        [
            (
                way.osm_id,
                way.tags,
                way.node_ids,
                node_coordinates(way) if aisle_links.is_candidate(way.tags) else (),
            )
            for way in ways
        ],
        closed=set(result.reasons) | result.destination_only,
    )


def node_coordinates(way: Way) -> Sequence[tuple[float, float] | None]:
    """A coordinate per node id, None where the extract carries no location."""
    if len(way.located) == len(way.node_ids):
        return way.coordinates
    coords: list[tuple[float, float] | None] = [None] * len(way.node_ids)
    for index, lon, lat in way.located_points():
        coords[index] = (lon, lat)
    return coords
