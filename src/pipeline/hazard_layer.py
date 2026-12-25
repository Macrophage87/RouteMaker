"""Known road hazards onto the ways and segments they cover (v0.10.0; `routemaker.hazards`).

Three inputs, one column (`segment.hazard`, the kinds):

- the way's own tags (`hazards.way_kinds`): a cobbled surface, `embedded_rails`;
- the extract's street-running rails (`read_rails`): a tram line, or an embedded or
  disused tram railway, matched onto the roads it lies along with the agency blocks'
  rules (`conflation.conflate_blocks`; never a trail, a service or track way never,
  since a rail line has no street name to agree with);
- the reviewed list (`fixtures/hazards/`, `hazards.load`): way ids, or a street between
  two cross streets, applied to each segment piece whose middle lies between them.

Never read by the classifier: a marked road keeps its stress rating. The graph prices a
way with a hazard as LTS 4 (`way_has_hazard`, `rm:hazard`; the owner, 2026-10-19: "Roads
with hazards like this should get a major penalty. You only need to show it if it's routed
on"): a hazard in its tags or a rail along it, or a listed stretch covering at least half
of it (hunt X5, 2026-11-08: one listed block no longer prices a whole long way). The route
marks the stretches it rides (`core.route_hazards`).
"""

from __future__ import annotations

import logging
import math
from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

import osmium

from routemaker import agency_roads, hazards

from . import conflation, node_index, stage_timing

logger = logging.getLogger(__name__)

RAIL_AGENCY = "osm-street-rail"
# A listed stretch reaches this far either side of the line between its two junctions,
# so a street drawn with a bend is still inside it; never along it, past a junction.
STRETCH_WIDTH_M = 20.0
# A piece is on the stretch when this much of it is, or half of it.
ON_STRETCH_M = 20.0
SAMPLES = 8


class Rails(osmium.SimpleHandler):
    """The street-running rail lines, (way id, line). Reads only ways with a `railway`
    tag (`hazards.is_street_rail`), so a shared pass may hand it only those
    (`extract.Riders.way_keys`)."""

    KEYS = ("railway",)

    def __init__(self) -> None:
        super().__init__()
        self.lines: list[tuple[int, list[tuple[float, float]]]] = []

    def way(self, w) -> None:  # noqa: N802 - osmium's callback name
        tags = {tag.k: tag.v for tag in w.tags}
        if not hazards.is_street_rail(tags):
            return
        points = [(n.lon, n.lat) for n in w.nodes if n.location.valid()]
        if len(points) >= 2:
            self.lines.append((w.id, points))


@stage_timing.step
def read_rails(pbf: str | Path) -> list[tuple[int, list[tuple[float, float]]]]:
    """Every street-running rail line of the extract, (way id, line)."""
    handler = Rails()
    # The node index in a file beside the extract, not in memory (`node_index`).
    with node_index.beside(pbf) as idx:
        handler.apply_file(str(pbf), locations=True, idx=idx)
    return handler.lines


def rail_ways(
    ways: Sequence,
    rails: Sequence[tuple[int, Sequence[tuple[float, float]]]],
    trail_ways: frozenset[int] = frozenset(),
) -> set[int]:
    """The roads a street-running rail line lies along."""
    if not rails:
        return set()
    features = [
        conflation.RoadFeature(
            feature_id=f"rail/{way_id}",
            coordinates=[tuple(c) for c in line],
            facts=agency_roads.RoadFacts(agency=RAIL_AGENCY, name=None),
        )
        for way_id, line in rails
    ]
    entries = [
        (way.osm_id, way.coordinates, way.osm_id in trail_ways)
        for way in ways
        if way.tags.get("highway") not in agency_roads.UNBUILT_HIGHWAYS
    ]
    required = {
        way.osm_id for way in ways if way.tags.get("highway") in agency_roads.NAME_REQUIRED_HIGHWAYS
    }
    result = conflation.conflate_blocks(
        entries, features, {way.osm_id: way.name for way in ways}, name_required=required
    )
    logger.info(
        "street rails: %d lines, %d matched onto %d roads",
        len(features),
        len(features) - len(result.unmatched_features),
        len(result.matched),
    )
    return set(result.matched)


@dataclass(frozen=True)
class Stretch:
    """The listed stretch of a street: from one junction to the other, and this far either
    side of the line between them. Never past either junction, so the block beyond is not
    marked."""

    a: tuple[float, float]
    b: tuple[float, float]
    width_m: float = STRETCH_WIDTH_M

    def _local(self, point: Sequence[float]) -> tuple[float, float]:
        scale = 111_320.0 * max(0.1, math.cos(math.radians(self.a[1])))
        return ((point[0] - self.a[0]) * scale, (point[1] - self.a[1]) * 111_320.0)

    def holds(self, point: Sequence[float]) -> bool:
        bx, by = self._local(self.b)
        px, py = self._local(point)
        length2 = bx * bx + by * by
        if length2 == 0:
            return math.hypot(px, py) <= self.width_m
        t = (px * bx + py * by) / length2
        return 0.0 <= t <= 1.0 and abs(px * by - py * bx) / math.sqrt(length2) <= self.width_m


def _metres(a: Sequence[float], b: Sequence[float]) -> float:
    scale = math.cos(math.radians((a[1] + b[1]) / 2))
    return math.hypot((b[0] - a[0]) * 111_320.0 * scale, (b[1] - a[1]) * 111_320.0)


def _inside_m(stretch: Stretch, piece: Sequence[Sequence[float]]) -> tuple[float, float]:
    """(metres of the piece inside the stretch, the piece's metres), sampled along it."""
    inside = total = 0.0
    for a, b in zip(piece, piece[1:], strict=False):
        metres = _metres(a, b)
        total += metres
        held = sum(
            stretch.holds((a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t))
            for t in (i / SAMPLES + 0.5 / SAMPLES for i in range(SAMPLES))
        )
        inside += metres * held / SAMPLES
    return inside, total


def _junction(street_ways: Sequence, cross_ways: Sequence) -> tuple[float, float] | None:
    """Where the street meets the cross street: the mean of the nodes they share."""
    cross_nodes = {node for way in cross_ways for node in way.node_ids}
    points = []
    for way in street_ways:
        # A way built by hand (a test) may leave `located` empty with every node located.
        located_at = way.located or (
            range(len(way.coordinates)) if len(way.coordinates) == len(way.node_ids) else ()
        )
        for index, located in enumerate(located_at):
            if way.node_ids[located] in cross_nodes:
                points.append(way.coordinates[index])
    if not points:
        return None
    return (sum(p[0] for p in points) / len(points), sum(p[1] for p in points) / len(points))


def listed_by_way(
    ways: Sequence, entries: Iterable[hazards.ListedHazard]
) -> dict[int, list[tuple[Stretch | None, tuple[str, ...]]]]:
    """Each listed way's (stretch, or None for the whole way, kinds). A street whose cross
    street is not found is logged and left out, never guessed."""
    by_name: dict[str, list] = defaultdict(list)
    for way in ways:
        if way.name:
            by_name[way.name].append(way)
    out: dict[int, list[tuple[Stretch | None, tuple[str, ...]]]] = defaultdict(list)
    for entry in entries:
        for way_id in entry.ways:
            out[way_id].append((None, entry.kinds))
        if not entry.street or not entry.between:
            continue
        street = by_name.get(entry.street, [])
        ends = [_junction(street, by_name.get(cross, [])) for cross in entry.between]
        if not street or None in ends:
            logger.warning(
                "hazard list %s: %s between %s and %s not found in the extract; left out",
                entry.id,
                entry.street,
                *entry.between,
            )
            continue
        stretch = Stretch(ends[0], ends[1])  # type: ignore[arg-type]
        for way in street:
            out[way.osm_id].append((stretch, entry.kinds))
    return dict(out)


def piece_hazard(
    tags: Mapping[str, str],
    on_rails: bool,
    listed: Sequence[tuple[Stretch | None, tuple[str, ...]]],
    piece: Sequence[tuple[float, float]],
    atv: bool = False,
) -> str | None:
    """`segment.hazard` for one piece of a way; `atv` a trail shared with ATVs and dirt bikes
    (`restricted_areas.atv_trail`), never priced (`way_has_hazard` leaves it out)."""
    osm = hazards.way_kinds(tags)
    if on_rails:
        osm.add(hazards.RAILS)
    if atv:
        osm.add(hazards.ATV)
    hand: set[str] = set()
    for stretch, kinds in listed:
        if stretch is None:
            hand.update(kinds)
            continue
        inside, total = _inside_m(stretch, piece)
        if inside > 0 and (inside >= ON_STRETCH_M or inside * 2 >= total):
            hand.update(kinds)
    return hazards.encode(osm, hand)


# The share of a way's length a listed stretch must cover for the graph to price the
# whole way (`way_has_hazard`): half, as a street-running rail line must lie along half
# a way to be matched onto it (`conflation.MIN_BLOCK_COVERAGE`).
PRICED_SHARE = 0.5


def way_has_hazard(
    way, on_rails: bool, listed: Sequence[tuple[Stretch | None, tuple[str, ...]]]
) -> bool:
    """Whether the graph prices the way for a hazard (`rm:hazard`, as LTS 4 over the whole
    way): its own tags, a street rail along it, a listing of the whole way, or listed
    stretches covering at least PRICED_SHARE of its length.

    A way's graph tags are the whole way's, so a stretch cannot be priced alone. Until hunt
    X5 (2026-11-08) one listed block anywhere on a long multi-block way priced all of it
    LTS 4, and the route went round a street the map draws calm with nothing on the map to
    say why (hazards are shown only on a route that rides one: the owner, 2026-10-19, "You
    only need to show it if it's routed on"). A shorter stretch is now left unpriced and
    marked where a route rides it (`piece_hazard`, `core.route_hazards`)."""
    if on_rails or hazards.way_kinds(way.tags):
        return True
    if not listed:
        return False
    if any(stretch is None for stretch, _kinds in listed):
        return True
    coords = list(way.coordinates)
    if len(coords) < 2:
        return False
    total = sum(_metres(a, b) for a, b in zip(coords, coords[1:], strict=False))
    if total <= 0:
        return False
    inside = sum(_inside_m(stretch, coords)[0] for stretch, _kinds in listed)
    return min(inside, total) >= PRICED_SHARE * total
