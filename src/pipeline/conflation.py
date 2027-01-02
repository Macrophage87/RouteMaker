"""Matching agency layers onto OSM ways.

Traffic volume is the one classifier input OpenStreetMap structurally lacks, so
every jurisdiction's count layer has to be attached to OSM geometry before the
stress classifier can read it. Plain buffer overlap is not good enough for that,
and fails on exactly the geometries this region is full of: a divided boulevard
whose two carriageways are separate ways, and a sidepath running parallel to the
road it follows. Both put an agency feature within a few metres of two different
OSM ways.

So a match needs three things to agree, not one:

* bearing, so a sidepath running alongside matches the road it parallels only
  when the agency feature actually runs that way too, and a cross street never
  matches;
* overlap, as a fraction of *the way*, so a brief stub of an agency line lying
  on a long road does not describe that road - while a corridor feature running
  well past a short block still describes the block completely;
* exclusivity along the feature, so a single count cannot be claimed by both
  carriageways of a divided road and double the volume on each - while a count
  covering a corridor still reaches every OSM way strung along it, because OSM
  splits a road at every intersection and a global one-feature-one-way rule
  would give the corridor's volume to one block and leave the rest unmeasured.

Precedence when several sources cover the same way is explicit rather than
incidental: a local agency's own layer, then the state's, then the OSM-derived
value. The losers are recorded rather than discarded, because a disagreement
between two agencies about the same road is a thing a reviewer needs to see.
"""

from __future__ import annotations

import functools
import math
import pickle
import re
from array import array
from collections import defaultdict
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass
from itertools import chain

from pipeline import forked
from routemaker import agency_roads, ddot_projects, divided
from routemaker.agency_roads import RoadFacts, WayFacts, names_agree
from routemaker.geo import (
    EARTH_RADIUS_M,
    Point,
    bearing,
    bearing_delta,
    cumulative_distances,
    haversine,
    project_onto_segment,
)

from . import stage_timing

# A match must run within this many degrees of the OSM way. Generous enough for
# survey noise and a curving road, tight enough to exclude a cross street.
BEARING_TOLERANCE_DEG = 25.0

# As a fraction of *the way*, which is what `_overlap` measures and is not the
# same thing as a fraction of the shorter of the two features: a twenty-metre
# agency stub lying on a two-kilometre road scores 1.0 as a fraction of the
# shorter line and 0.01 as a fraction of the way, and it is the way that the
# count is being asked to describe. See `_overlap` for the other direction.
MIN_OVERLAP_FRACTION = 0.5

# A count line whose nearest candidate is a motorway way is the freeway's count, and only
# freeway ways take it (`conflate`'s `freeway`): a surface street running under or beside an
# elevated freeway lies within MAX_SEPARATION_M of its line, with the same bearing.
FREEWAY_LINES_FREEWAY_ONLY = True
# A count line this busy that a freeway on another level is also a candidate for is the
# freeway's (`conflate`'s `layers`). Our default, unmeasured: a freeway count, not a
# street's; Water Street NW took 37,593 under the Whitehurst Freeway.
FREEWAY_STACKED_MIN_AADT = 20_000
# A count under this on a road OSM classes trunk or primary is not read
# (`drop_implausible`): the road's own class says far more traffic, so the line belongs to
# something else or was keyed wrong. Piscataway Road (primary, MD 223) took 40 a day from
# MDOT SHA's "FLORAL PARK RD" section and was rated on it (the methodology audit, area 04,
# 2026-11-13). Our default, unmeasured; MDOT SHA's lowest Maryland-route sections run 32 to
# 45 a day on short spurs that OSM classes below primary.
IMPLAUSIBLE_AADT = 200
IMPLAUSIBLE_CLASSES = frozenset({"trunk", "primary"})

# A ramp's count under this is not read on a trunk or primary road (`conflate`'s `main_roads`): it
# would make a busy road look quiet. Our default, unmeasured.
RAMP_ON_MAIN_AADT = 1_500

# A count on a minor street that is only a side pocket of the bigger road the count line runs
# along is not that street's (`drop_side_pockets`). Our defaults: streets this long in all,
# with no other way out, do not make more than QUIET a day themselves; and the line runs along
# the bigger road at least this many times as far as along the pocket.
POCKET_MAX_M = 2_000.0
POCKET_QUIET_AADT = 1_500
POCKET_BIGGER_SHARE = 3.0
MINOR_HIGHWAYS = frozenset({"residential", "unclassified", "living_street", "road"})
BIGGER_HIGHWAYS = frozenset(
    kind + link
    for kind in ("motorway", "trunk", "primary", "secondary", "tertiary")
    for link in ("", "_link")
)
# The cells `drop_side_pockets` reads streets in, in degrees: wider than POCKET_MAX_M at any
# latitude the map covers, so a cell and its neighbours hold the whole pocket.
POCKET_CELL_DEG = 0.03

# Beyond this the features are not the same road, whatever their bearing.
MAX_SEPARATION_M = 20.0

# Highest first. A locality surveys its own streets more densely than the state
# does, which is the whole reason to prefer it.
SOURCE_PRECEDENCE = ("locality", "state", "osm")

# How many forked workers `conflate` and `conflate_blocks` measure ways in
# (`pipeline.forked`): 1, every way in this process, unless the rebuild sets it from
# REBUILD_CONFLATION_WORKERS (`set_workers`). The answers are the serial ones bit for bit
# at any count: each way is measured by the same code, and the slices are joined in way
# order. DEADLINE is the attempt's own (`RebuildContext.deadline`): the workers are
# killed when it passes. tests/conftest.py puts both back after every test.
WORKERS = 1
DEADLINE: float | None = None
# How many lines a forked worker keeps ready to measure (`_prepare`); our default.
PREPARED_LINES_KEPT = 5_000


def set_workers(count: int, deadline: float | None = None) -> None:
    """Measure ways in up to `count` forked workers, never more than this host's cores
    (`forked.worker_cap`), waiting for them no later than `deadline`."""
    global WORKERS, DEADLINE
    WORKERS = forked.worker_cap(count)
    DEADLINE = deadline


def _as_sequence(ways):
    """`ways` as something that can be indexed: the list or tuple itself, else a list."""
    return ways if isinstance(ways, (list, tuple)) else list(ways)


def _in_way_order(view: WayView, parts: Sequence[Sequence[tuple]]) -> list[tuple]:
    """The answers of `forked.map_slices` over `view`, each led by its entry's number
    (`WayView.number`), as one list in the order the serial measure finds them: the
    slices' order, sorted by number (a stable sort) where the view is ordered by place."""
    found = [answer for part in parts for answer in part]
    if view.reordered:
        found.sort(key=lambda answer: answer[0])
    return found


# The height of the bands a `WayView` orders the ways by (`by_place`), in degrees of
# latitude: about 5.5 km. Our default (unmeasured beyond the synthetic grid of the
# build-memory report, classify-write lens).
PACK_BAND_DEG = 0.05


class WayView:
    """Way entries (`WayEntry`), and what a matcher looks up about each way, as the forked
    workers read them: entry by entry, by its position in the view (`view[position]`,
    `view.has`, `view.get`), and `view.number(position)` the entry's own number in the
    list it was made from.

    Forked workers reading the extract's ways copied nearly the whole heap: a child
    reading a Python object writes its reference count, copying its page, and the ways'
    lines, ids and names are strewn across every page. So when the slices will be forked
    (`forked.will_fork`), the parent first packs what the children read into flat arrays
    (ids, skip flags, set membership, coordinates as doubles, mapping values as indexes
    into their distinct values), and each child builds the entries in its own memory. A
    view made `by_place` orders them in bands of latitude, so each slice is a stretch of
    the map and each agency line is prepared by about one child; a caller puts the
    answers back in way order by `number`.

    The values are the same, so the result is the serial one bit for bit
    (`tests/test_conflation_parallel.py`). Without a fork, or for entries that cannot be
    packed, the view reads the entries as they are: the code path the serial tests run.
    """

    __slots__ = ("_entries", "_flags", "_values", "flat", "ids", "numbers", "skip", "starts")

    def __init__(
        self,
        entries: Sequence[WayEntry],
        packed: bool = False,
        sets: Mapping[str, Collection[int]] | None = None,
        maps: Mapping[str, Mapping[int, object] | None] | None = None,
        by_place: bool = False,
    ) -> None:
        self._entries = entries
        self._flags: dict[str, object] = dict(sets or {})
        self._values: dict[str, object] = dict(maps or {})
        # None: not packed. `numbers` None: each position is the entry's own number.
        self.ids = self.skip = self.starts = self.flat = self.numbers = None
        if not packed:
            return
        order = _by_place(entries) if by_place else range(len(entries))
        ids = array("q")
        skip = bytearray()
        starts = array("q", [0])
        flat = array("d")
        for number in order:
            way_id, coordinates, *rest = entries[number]
            ids.append(way_id)
            skipped = bool(rest and rest[0])
            skip.append(skipped)
            if not skipped:
                flat.extend(chain.from_iterable(coordinates))
                if len(flat) - starts[-1] != 2 * len(coordinates):
                    raise ValueError(f"way {way_id}: a coordinate is not a (lon, lat) pair")
            starts.append(len(flat))
        self.ids, self.skip, self.starts, self.flat = ids, skip, starts, flat
        self.numbers = array("q", order) if by_place else None
        for key, members in self._flags.items():
            self._flags[key] = self._pack_set(members)
        for key, mapping in self._values.items():
            self._values[key] = self._pack_map(mapping)

    @classmethod
    def of(
        cls,
        entries: Sequence[WayEntry],
        fork: bool,
        sets: Mapping[str, Collection[int]] | None = None,
        maps: Mapping[str, Mapping[int, object] | None] | None = None,
        by_place: bool = False,
    ) -> WayView:
        """The view the workers read: packed (and ordered `by_place`) when they will be
        forked (`fork`, from `forked.will_fork`) and the entries can be packed, else the
        entries as they are."""
        if fork:
            try:
                return cls(entries, True, sets, maps, by_place)
            except (TypeError, ValueError, OverflowError):
                pass
        return cls(entries, False, sets, maps)

    @property
    def packed(self) -> bool:
        return self.ids is not None

    @property
    def reordered(self) -> bool:
        """Whether a position may differ from the entry's own number (`number`)."""
        return self.numbers is not None

    def _pack_set(self, members: Collection[int]) -> bytearray:
        return bytearray(way_id in members for way_id in self.ids)  # type: ignore[union-attr]

    def _pack_map(self, mapping: Mapping[int, object] | None):
        if mapping is None:
            return None
        slots: dict[object, int] = {}
        distinct: list[object] = []
        numbers = array("l")
        for way_id in self.ids:  # type: ignore[union-attr]
            value = mapping.get(way_id)
            slot = slots.get(value)
            if slot is None:
                slot = slots[value] = len(distinct)
                distinct.append(value)
            numbers.append(slot)
        # A fresh copy, laid out together: the children read these, not the originals.
        return pickle.loads(pickle.dumps(distinct, pickle.HIGHEST_PROTOCOL)), numbers

    def with_sets(self, **sets: Collection[int]) -> WayView:
        """This view with more sets to look ways up in, the lines packed once."""
        view = WayView.__new__(WayView)
        view._entries, view._values = self._entries, self._values
        view.ids, view.skip, view.starts = self.ids, self.skip, self.starts
        view.flat, view.numbers = self.flat, self.numbers
        view._flags = dict(self._flags)
        for key, members in sets.items():
            view._flags[key] = self._pack_set(members) if self.packed else members
        return view

    def __len__(self) -> int:
        return len(self._entries)

    def number(self, position: int) -> int:
        """The entry's own number in the list the view was made from."""
        return position if self.numbers is None else self.numbers[position]

    def __getitem__(self, position: int):
        """The entry: (id, line, skip) packed, a skipped entry's line empty; else the
        entry itself."""
        if self.ids is None:
            return self._entries[position]
        flat, starts = self.flat, self.starts
        start, stop = starts[position], starts[position + 1]  # type: ignore[index]
        line = list(zip(flat[start:stop:2], flat[start + 1 : stop : 2], strict=True))  # type: ignore[index]
        return self.ids[position], line, bool(self.skip[position])  # type: ignore[index]

    def has(self, key: str, position: int, way_id: int) -> bool:
        """Whether the entry at `position` (id `way_id`) is in the set named `key`."""
        if self.ids is not None:
            return bool(self._flags[key][position])  # type: ignore[index]
        return way_id in self._flags[key]  # type: ignore[operator]

    def get(self, key: str, position: int, way_id: int):
        """The entry at `position`'s (id `way_id`) value in the mapping named `key`, else
        None."""
        mapping = self._values[key]
        if mapping is None:
            return None
        if self.ids is not None:
            distinct, numbers = mapping  # type: ignore[misc]
            return distinct[numbers[position]]
        return mapping.get(way_id)  # type: ignore[attr-defined]


def _by_place(entries: Sequence[WayEntry]) -> list[int]:
    """The entries' numbers in bands of latitude (`PACK_BAND_DEG`), west to east within
    each, by each line's first point; the entries with no line (skipped or empty) first."""
    floor, band = math.floor, PACK_BAND_DEG
    # A band's entries sort after every entry of the bands south of it: a band's span of
    # longitude (360) is less than the 1000 between bands.
    keys = [
        -math.inf
        if (entry[2:] and entry[2]) or not entry[1]
        else floor(entry[1][0][1] / band) * 1000.0 + (entry[1][0][0] + 180.0)
        for entry in entries
    ]
    return sorted(range(len(keys)), key=keys.__getitem__)


@dataclass(frozen=True)
class AgencyFeature:
    """One agency record: a line, a volume, and where it came from.

    `source` and `agency` are two different facts and both are needed. `source`
    is the *precedence tier* - one of `SOURCE_PRECEDENCE` - and it exists only
    so that two counts covering the same road can be ranked against each other;
    it says that DDOT outranks VDOT on a District street, and nothing else.
    `agency` is who published the count: `ddot`, `vdot`, `mdot-sha`. The
    installer decides both from one `--volume-source` flag and writes both into
    `volume.json`.

    Only the tier was carried for a while, and the derivative paid for it: the
    segment table's `volume_source` column held "state", so an MDOT SHA count
    and a VDOT count were the same string in the published output, and PLAN:31-34
    asks the derivative to be able to say which segments a conditionally
    licensed source influenced. It could not. `agency` is what answers that
    question and `source` is what ranks; neither substitutes for the other.
    """

    feature_id: str
    coordinates: Sequence[tuple[float, float]]
    aadt: int
    source: str
    year: int | None = None
    agency: str | None = None
    # The street and route the agency names the count for, where it does (MDOT SHA's
    # `ROADNAME` and route number as OSM writes a `ref`, "MD 97"); None for a line that
    # names neither (`conflate`'s `names`).
    name: str | None = None
    ref: str | None = None
    # Whether the line is a ramp's own count (`conflate`'s `links`).
    ramp: bool = False


@dataclass(frozen=True)
class Match:
    """One agency feature attached to one OSM way, with everything it carries.

    Everything, because the pipeline stage downstream of this is where the
    provenance stops being recoverable: the feature list is not kept and the
    segment table is the published artefact. `year` and `agency` travelled this
    far and were dropped at the assignment into `aadt_by_way`, which took
    `(aadt, source)` - the volume and its precedence tier - and left a segment
    table that could not name the agency or the vintage of any count in it.
    """

    osm_way_id: int
    feature_id: str
    aadt: int
    source: str
    year: int | None
    score: float
    agency: str | None = None
    # What the agency counted, where `aadt_smoothing` replaced `aadt` with the
    # street's median (OWNER-DECISIONS 285, 296); None where the count stands.
    raw_aadt: int | None = None


@dataclass(frozen=True)
class ConflationResult:
    matched: dict[int, Match]
    # Agency features that lost a contest for a way, kept so a reviewer can see
    # two agencies disagreeing about the same road rather than only the winner.
    rejected: list[tuple[int, Match]]
    unmatched_features: list[str]


def drop_implausible(
    result: ConflationResult, highways: Mapping[int, str | None]
) -> tuple[ConflationResult, list[Match]]:
    """`result` without the counts under IMPLAUSIBLE_AADT on a trunk or primary way
    (`highways`, each way's OSM `highway`), and the matches dropped. Such a way is rated as
    an uncounted one is, and its count is listed with the rejected ones for a reviewer."""
    dropped = [
        match
        for way_id, match in result.matched.items()
        if match.aadt < IMPLAUSIBLE_AADT and highways.get(way_id) in IMPLAUSIBLE_CLASSES
    ]
    if not dropped:
        return result, []
    return _without(result, dropped), dropped


def _metres_along(coordinates: Sequence[tuple[float, float]], line: _PreparedFeature) -> float:
    """How far a way runs along a count line: near it and with its heading there."""
    probes, headings = _probes_with_headings(coordinates, MAX_SEPARATION_M)
    measured = line.measure(probes, _bounds(coordinates))
    near = 0
    for (distance, _along, heading), own in zip(measured or (), headings, strict=False):
        delta = bearing_delta(own, heading)
        near += distance <= MAX_SEPARATION_M and min(delta, 180.0 - delta) <= BEARING_TOLERANCE_DEG
    return near * MAX_SEPARATION_M


def _one_road(roads: Sequence[Mapping[str, str]]) -> bool:
    """Whether these ways' tags are one road's: joined by a shared name or route number."""
    rest = list(roads)
    group = [rest.pop()] if rest else []
    for road in group:
        same = [
            other
            for other in rest
            if (road.get("name") and road.get("name") == other.get("name"))
            or _refs(road.get("ref")) & _refs(other.get("ref"))
        ]
        rest = [other for other in rest if other not in same]
        group.extend(same)
    return bool(group) and not rest


def drop_side_pockets(
    result: ConflationResult, ways: Sequence, features: Sequence[AgencyFeature]
) -> tuple[ConflationResult, list[Match]]:
    """`result` without the counts a minor street took from the bigger road it only hangs
    off, and the matches dropped.

    An agency keeps drawing its line on a road's old course after the road is moved, or draws
    it wide of a bend, and the street lying there then takes the road's count: Flat Creek Road
    and Old Lynbrook Road, Campbell County, are what is left of SR 622's old course and took
    its 4,400 a day; Dutchtown Road, Jefferson County, a loop off PA 36, took PA 36's 4,861.
    None of them leads anywhere but back to a bigger road, so no through traffic uses them.

    A count over POCKET_QUIET_AADT is dropped from a way of MINOR_HIGHWAYS where all of these
    hold: the minor streets it joins are POCKET_MAX_M long or less in all; the bigger roads
    (BIGGER_HIGHWAYS) they meet are one road (`_one_road`) that runs on without them, so the
    pocket is no link of it; no bigger road there, or on the
    count line, has the way's own name; and the count line runs along bigger roads at least
    POCKET_BIGGER_SHARE times as far as along those streets. `ways` need `osm_id`, `tags`,
    `coordinates` and `node_ids`; service roads are not read as a way out.
    """
    kinds = MINOR_HIGHWAYS | BIGGER_HIGHWAYS
    held = {
        way.osm_id: way
        for way in ways
        if way.osm_id in result.matched and way.tags.get("highway") in kinds
    }
    suspects = [
        way
        for way_id, way in held.items()
        if way.tags["highway"] in MINOR_HIGHWAYS and result.matched[way_id].aadt > POCKET_QUIET_AADT
    ]
    if not suspects:
        return result, []

    def cells(way) -> set[tuple[int, int]]:
        return {
            (math.floor(x / POCKET_CELL_DEG), math.floor(y / POCKET_CELL_DEG))
            for x, y in way.coordinates
        }

    wanted = {
        (column + east, row + north)
        for way in suspects
        for column, row in cells(way)
        for east in (-1, 0, 1)
        for north in (-1, 0, 1)
    }
    at_node: dict[int, list] = defaultdict(list)
    for way in ways:
        if way.tags.get("highway") in kinds and not wanted.isdisjoint(cells(way)):
            for node in set(way.node_ids):
                at_node[node].append(way)

    def pocket(start) -> tuple[dict[int, object], dict[int, object]] | None:
        """The minor streets joined to `start` without crossing a bigger road, and the
        bigger roads they meet; None past POCKET_MAX_M."""
        streets, bigger, queue, total = {start.osm_id: start}, {}, [start], 0.0
        for way in queue:
            total += _length_m(way.coordinates)
            if total > POCKET_MAX_M:
                return None
            for node in way.node_ids:
                met = [w for w in at_node[node] if w.tags["highway"] in BIGGER_HIGHWAYS]
                if met:
                    bigger.update((w.osm_id, w) for w in met)
                    continue
                for other in at_node[node]:
                    if other.osm_id not in streets:
                        streets[other.osm_id] = other
                        queue.append(other)
        return streets, bigger

    def runs_on(bigger: Mapping[int, object]) -> bool:
        """Whether these ways of one road join up along that road, with no minor street."""
        names = {way.tags["name"] for way in bigger.values() if way.tags.get("name")}
        refs = {ref for way in bigger.values() for ref in _refs(way.tags.get("ref"))}
        first = next(iter(bigger.values()))
        seen, queue = {first.osm_id}, [first]
        for way in queue:
            for other in (w for node in way.node_ids for w in at_node[node]):
                if other.osm_id in seen or other.tags["highway"] not in BIGGER_HIGHWAYS:
                    continue
                if other.tags.get("name") in names or refs & set(_refs(other.tags.get("ref"))):
                    seen.add(other.osm_id)
                    queue.append(other)
        return seen.issuperset(bigger)

    by_feature: dict[str, list] = defaultdict(list)
    for way_id, way in held.items():
        if way.tags["highway"] in BIGGER_HIGHWAYS:
            by_feature[result.matched[way_id].feature_id].append(way)
    line_of = {feature.feature_id: feature.coordinates for feature in features}
    prepared: dict[str, _PreparedFeature] = {}
    dropped = []
    for way in suspects:
        found = pocket(way)
        if found is None or not found[1]:
            continue
        streets, bigger = found
        if not _one_road([road.tags for road in bigger.values()]) or not runs_on(bigger):
            continue
        match = result.matched[way.osm_id]
        roads = bigger | {road.osm_id: road for road in by_feature[match.feature_id]}
        name = way.tags.get("name")
        if name and any(road.tags.get("name") == name for road in roads.values()):
            continue
        if match.feature_id not in prepared:
            prepared[match.feature_id] = _PreparedFeature(
                line_of[match.feature_id], MAX_SEPARATION_M
            )
        line = prepared[match.feature_id]
        on_roads = sum(_metres_along(road.coordinates, line) for road in roads.values())
        on_streets = sum(_metres_along(street.coordinates, line) for street in streets.values())
        if on_roads and on_roads >= POCKET_BIGGER_SHARE * on_streets:
            dropped.append(match)
    return _without(result, dropped), dropped


def _without(result: ConflationResult, dropped: Sequence[Match]) -> ConflationResult:
    """`result` with these matches listed as rejected instead."""
    gone = {match.osm_way_id for match in dropped}
    return ConflationResult(
        matched={w: m for w, m in result.matched.items() if w not in gone},
        rejected=result.rejected + [(m.osm_way_id, m) for m in dropped],
        unmatched_features=result.unmatched_features,
    )


def _mean_bearing(coordinates: Sequence[tuple[float, float]]) -> float | None:
    if len(coordinates) < 2:
        return None
    first, last = coordinates[0], coordinates[-1]
    return bearing(Point(*first), Point(*last))


def _length_m(coordinates: Sequence[tuple[float, float]]) -> float:
    return sum(
        haversine(Point(*a), Point(*b)) for a, b in zip(coordinates, coordinates[1:], strict=False)
    )


def _densify(
    coordinates: Sequence[tuple[float, float]], spacing_m: float
) -> list[tuple[float, float]]:
    """Add points along each segment so sampling does not depend on vertex count.

    An agency line drawn with two vertices and an OSM way drawn with forty
    describe the same road; sampling raw vertices would weight them differently
    and, on a two-vertex line, would test two points for a kilometre of road.
    """
    if len(coordinates) < 2:
        return list(coordinates)
    out: list[tuple[float, float]] = [coordinates[0]]
    for a, b in zip(coordinates, coordinates[1:], strict=False):
        length = haversine(Point(*a), Point(*b))
        steps = max(1, int(length // spacing_m))
        for step in range(1, steps + 1):
            t = step / steps
            out.append((a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t))
    return out


def _overlap(
    way: Sequence[tuple[float, float]],
    feature: Sequence[tuple[float, float]],
    tolerance_m: float,
) -> tuple[float, tuple[float, float] | None, float]:
    """How much of the way runs near the feature, and where on the feature.

    Returns (fraction of the way within `tolerance_m` of the feature, the span of
    the feature the way covers as a pair of fractions, the mean distance of the
    near probes from the feature). The span is what makes exclusivity work along
    a corridor rather than across it; the mean distance is what lets `conflate`
    break a tie on geometry - which of two equally-plausible candidates actually
    runs closer to the feature - rather than on the order `ways` happened to be
    listed in.

    Measured over the way rather than over the shorter of the two, which is what
    the module claimed and is not the same thing. The question being decided is
    whether this count describes this way: a corridor running well past a short
    block describes the block completely, while a twenty-metre stub lying on a
    two-kilometre road does not describe the road - and as a fraction of the
    shorter line that stub scored 1.0. The earlier test for it passed only
    because the distance measure was broken in the opposite direction.

    Distance is measured to the line, not to its nearest vertex. The first
    version compared vertex against vertex, which real data never satisfies: an
    agency survey line and an OSM way describe the same road with entirely
    different vertices, so a coincident pair scored 0.0 unless someone had built
    both fixtures from one coordinate list - which every test did.
    """
    if len(way) < 2 or len(feature) < 2:
        return 0.0, None, float("inf")

    return _PreparedFeature(feature, tolerance_m).overlap(
        _probes(way, tolerance_m), _bounds(way), tolerance_m
    )[:3]


def _ranked_share(
    measured: Sequence[tuple[float, float]], tolerance_m: float, total_m: float
) -> float:
    """The share of a way `conflate` ranks a candidate by (hunt D3): the near probes over
    the probes, leaving out the way's run on past an end of the line. `measured` is each
    probe's (distance to the line, position along it as a fraction), in the way's order.

    The probes before the way's first near probe are left out where that probe lies at an
    end of the line (within `tolerance_m` of it), and likewise the probes after the last:
    there the way runs on past the line rather than away from it, which says nothing
    against its describing the stretch it does run along. An arterial whose OSM way runs
    past a count line's ends then scores 1.0, as a side street lying wholly beside the line
    does, and the nearer of the two wins. Only near probes are read, whose distances and
    positions the prepared measure gives exactly as the exhaustive one does."""
    near = [slot for slot, (distance, _along) in enumerate(measured) if distance <= tolerance_m]
    if not near:
        return 0.0
    end = tolerance_m / total_m if total_m else 1.0

    def at_an_end(slot: int) -> bool:
        along = measured[slot][1]
        return along <= end or along >= 1.0 - end

    first, last = near[0], near[-1]
    left_out = (first if at_an_end(first) else 0) + (
        len(measured) - 1 - last if at_an_end(last) else 0
    )
    return len(near) / (len(measured) - left_out)


def _overlap_fraction(
    way: Sequence[tuple[float, float]],
    feature: Sequence[tuple[float, float]],
    tolerance_m: float,
) -> float:
    """The fraction alone, for tests that state the measure without the span."""
    return _overlap(way, feature, tolerance_m)[0]


# How much of a stretch of an agency feature a second way may also claim before
# the two are taken to be lying alongside each other rather than end to end.
# Generous, because two OSM ways meeting at an intersection legitimately share
# the junction itself.
MAX_SPAN_REUSE = 0.25


def _claim(
    claimed: dict[str, list[tuple[float, float]]],
    feature_id: str,
    span: tuple[float, float] | None,
) -> bool:
    """Whether this way may take this feature, recording the stretch if so.

    The rule the module docstring states, and the one the first version got
    wrong. That version consumed the whole feature on the first match, so a
    corridor count reached one block of the road and every other block along it
    went unmeasured - which on an arterial is most of it. Consuming nothing would
    be worse in the other direction: both carriageways of a divided road would
    each take the full count and double the volume.

    So what is consumed is the stretch of the feature the way runs along. A way
    end to end with the first takes a different stretch and matches; a way lying
    alongside it wants the same stretch and does not.
    """
    if span is None:
        return False
    taken = claimed.setdefault(feature_id, [])
    low, high = span
    width = high - low
    for other_low, other_high in taken:
        shared = min(high, other_high) - max(low, other_low)
        if shared > 0 and (width == 0.0 or shared / width > MAX_SPAN_REUSE):
            return False
    taken.append(span)
    return True


# The index's cell, about a kilometre: small against the region, large
# against the forty-metre tolerance, so a way falls in a handful of cells.
INDEX_CELL_DEG = 0.01

# Metres per degree of latitude on the sphere `routemaker.geo` measures on.
_METRES_PER_DEGREE = EARTH_RADIUS_M * math.pi / 180.0

# The widening is doubled. It only has to be at least the tolerance; a
# generous one costs a few extra exact measurements and a tight one would
# silently drop a real match, so the error is put on the cheap side.
_INDEX_SLACK = 2.0


def _bounds(coordinates: Sequence[tuple[float, float]]) -> tuple[float, float, float, float]:
    xs = [x for x, _ in coordinates]
    ys = [y for _, y in coordinates]
    return min(xs), min(ys), max(xs), max(ys)


def _margins(south: float, north: float, tolerance_m: float) -> tuple[float, float]:
    """How far to widen a box, in degrees of (longitude, latitude), so that
    anything within `tolerance_m` of it lies inside: in latitude the tolerance
    in degrees, in longitude that divided by the cosine of the box's latitude
    furthest from the equator, where a degree of longitude is shortest - both
    times `_INDEX_SLACK`."""
    margin_lat = _INDEX_SLACK * tolerance_m / _METRES_PER_DEGREE
    widest = max(abs(south), abs(north)) + margin_lat
    margin_lon = margin_lat / max(math.cos(math.radians(min(widest, 89.0))), 1e-6)
    return margin_lon, margin_lat


def _probes(coordinates: Sequence[tuple[float, float]], tolerance_m: float) -> list[Point]:
    """The points along a way that `_overlap` measures, every `tolerance_m`."""
    return [Point(*point) for point in _densify(coordinates, tolerance_m)]


# The shortest stretch a heading is taken over: a one-metre segment in a curve
# points anywhere.
_MIN_HEADING_SPAN_M = 8.0


def _probes_with_headings(
    coordinates: Sequence[tuple[float, float]], spacing_m: float
) -> tuple[list[Point], list[float]]:
    """`_probes` and, for each, the bearing of the way there.

    The bearing of the segment the probe lies on, widened to the neighbouring
    vertices where the segment is shorter than `_MIN_HEADING_SPAN_M`.
    """
    points = [Point(*point) for point in coordinates]
    probes: list[Point] = []
    headings: list[float] = []
    for number in range(len(points) - 1):
        low, high = number, number + 1
        while haversine(points[low], points[high]) < _MIN_HEADING_SPAN_M and (
            low > 0 or high < len(points) - 1
        ):
            if low > 0:
                low -= 1
            if (
                high < len(points) - 1
                and haversine(points[low], points[high]) < _MIN_HEADING_SPAN_M
            ):
                high += 1
        heading = bearing(points[low], points[high])
        a, b = coordinates[number], coordinates[number + 1]
        length = haversine(points[number], points[number + 1])
        steps = max(1, int(length // spacing_m))
        if number == 0:
            probes.append(points[0])
            headings.append(heading)
        for step in range(1, steps + 1):
            t = step / steps
            probes.append(Point(a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t))
            headings.append(heading)
    return probes, headings


class _PreparedFeature:
    """An agency line made ready to be measured against many ways.

    `distance_to_line` is the measure, and on the real data it was the whole
    cost of the stage: it recomputes the line's cumulative length on every
    call - hundreds of haversines for a many-vertex VDOT line, once per probe
    of every candidate way - and then projects the probe onto every segment,
    kilometres of them, to find the few within the tolerance.

    This computes the same answer. The cumulative lengths are computed once,
    by the same function. And a probe is projected only onto the segments
    whose box, widened by `_margins`, contains it. The distance measured is a
    haversine from the probe to a point inside the segment's own box, and a
    haversine is never less than the latitude between its two points in
    metres, nor - to well inside the doubled margin - the longitude scaled by
    the cosine of the latitude. So a segment outside that widened box is
    further than the tolerance from the probe, and can never be the
    probe's nearest segment *and* within the tolerance. If the nearest segment
    is within the tolerance it is therefore among those measured, with every
    other segment that ties it, in the same order - so the first nearest is the
    same segment, measured by the same `project_onto_segment`, giving the same
    distance and the same position along the line. If it is not within the
    tolerance, the nearest of the measured segments is no nearer, and the
    probe is not near either way. Which is the only thing `_overlap` asks.
    """

    __slots__ = ("cumulative", "segments", "total")

    def __init__(self, coordinates: Sequence[tuple[float, float]], tolerance_m: float) -> None:
        points = [Point(*point) for point in coordinates]
        self.cumulative = cumulative_distances(points)
        self.total = self.cumulative[-1]
        self.segments = []
        for position, (a, b) in enumerate(zip(points, points[1:], strict=False)):
            south, north = min(a.lat, b.lat), max(a.lat, b.lat)
            margin_lon, margin_lat = _margins(south, north, tolerance_m)
            self.segments.append(
                (
                    min(a.lon, b.lon) - margin_lon,
                    south - margin_lat,
                    max(a.lon, b.lon) + margin_lon,
                    north + margin_lat,
                    position,
                    a,
                    b,
                )
            )

    def measure(
        self, probes: Sequence[Point], box: tuple[float, float, float, float]
    ) -> list[tuple[float, float, float]] | None:
        """(distance to the line, position along it as a fraction, bearing of
        the nearest segment) for each probe, or None when no segment of the
        line can be near any probe.

        The distance is the nearest measured segment's, whether or not it is
        within the tolerance; the caller applies the tolerance. A probe that no
        measured segment's widened box holds is at infinity.
        """
        west, south, east, north = box
        # The segments that can be near any probe at all: every probe lies in
        # the way's box, so a segment whose widened box misses it is out.
        segments = [
            segment
            for segment in self.segments
            if segment[0] <= east
            and segment[2] >= west
            and segment[1] <= north
            and segment[3] >= south
        ]
        if not segments:
            return None

        cumulative, total = self.cumulative, self.total
        measured = []
        for probe in probes:
            lon, lat = probe[0], probe[1]
            best, best_along, best_segment = float("inf"), 0.0, None
            for seg_west, seg_south, seg_east, seg_north, index, a, b in segments:
                if lon < seg_west or lon > seg_east or lat < seg_south or lat > seg_north:
                    continue
                distance, t = project_onto_segment(probe, a, b)
                if distance < best:
                    along = cumulative[index] + (cumulative[index + 1] - cumulative[index]) * t
                    best, best_along = distance, along / total if total else 0.0
                    best_segment = (a, b)
            heading = bearing(*best_segment) if best_segment else 0.0
            measured.append((best, best_along, heading))
        return measured

    def overlap(
        self,
        probes: Sequence[Point],
        box: tuple[float, float, float, float],
        tolerance_m: float,
    ) -> tuple[float, tuple[float, float] | None, float, float]:
        """`_overlap` of the way whose probes these are and whose box `box` is, and the
        share of the way that `conflate` ranks by (`_ranked_share`)."""
        measured = self.measure(probes, box)
        if measured is None:
            return 0.0, None, float("inf"), 0.0

        positions = []
        distances = []
        near = 0
        for best, best_along, _heading in measured:
            if best <= tolerance_m:
                near += 1
                positions.append(best_along)
                distances.append(best)

        fraction = near / len(probes)
        span = (min(positions), max(positions)) if positions else None
        mean_distance = sum(distances) / len(distances) if distances else float("inf")
        ranked = _ranked_share(
            [(best, best_along) for best, best_along, _heading in measured], tolerance_m, self.total
        )
        return fraction, span, mean_distance, ranked


def _prepare(
    prepared: dict[int, _PreparedFeature],
    position: int,
    line: Sequence[tuple[float, float]],
    tolerance_m: float,
    view: WayView,
) -> None:
    """Make the line at `position` ready to measure. Where `view` is in order of
    place, a full table is mostly lines the worker has gone past, so it is emptied; in any
    other order each line may be wanted again at any time, and all are kept."""
    _make_room(prepared, view)
    prepared[position] = _PreparedFeature(line, tolerance_m)


def _make_room(prepared: dict[int, _PreparedFeature], view: WayView) -> None:
    """Empty a full table of ready lines, where `view` is in order of place (`_prepare`)."""
    if view.reordered and len(prepared) >= PREPARED_LINES_KEPT:
        prepared.clear()


class _FeatureIndex:
    """Which features lie within a distance of a line's bounding box.

    A grid of `INDEX_CELL_DEG` cells. Each feature is entered in every cell
    its bounding box covers once widened by the tolerance: in latitude by the
    tolerance in degrees, in longitude by that divided by the cosine of the
    box's latitude furthest from the equator, where a degree of longitude is
    shortest. `near` returns the features entered in any cell the line's box
    covers, in input order.
    """

    def __init__(self, features: Sequence[AgencyFeature], tolerance_m: float) -> None:
        self._cells: dict[tuple[int, int], list[int]] = {}
        for position, feature in enumerate(features):
            if len(feature.coordinates) < 2:
                continue
            west, south, east, north = _bounds(feature.coordinates)
            margin_lon, margin_lat = _margins(south, north, tolerance_m)
            for cell in self._covered(
                west - margin_lon, south - margin_lat, east + margin_lon, north + margin_lat
            ):
                self._cells.setdefault(cell, []).append(position)

    @staticmethod
    def _covered(west: float, south: float, east: float, north: float):
        for column in range(
            math.floor(west / INDEX_CELL_DEG), math.floor(east / INDEX_CELL_DEG) + 1
        ):
            for row in range(
                math.floor(south / INDEX_CELL_DEG), math.floor(north / INDEX_CELL_DEG) + 1
            ):
                yield column, row

    def near(self, coordinates: Sequence[tuple[float, float]]) -> list[int]:
        if len(coordinates) < 2:
            return []
        found: set[int] = set()
        for cell in self._covered(*_bounds(coordinates)):
            found.update(self._cells.get(cell, ()))
        return sorted(found)


WayEntry = (
    tuple[int, Sequence[tuple[float, float]]] | tuple[int, Sequence[tuple[float, float]], bool]
)


@stage_timing.step
def conflate(
    ways: Sequence[WayEntry],
    features: Sequence[AgencyFeature],
    bearing_tolerance_deg: float = BEARING_TOLERANCE_DEG,
    min_overlap: float = MIN_OVERLAP_FRACTION,
    max_separation_m: float = MAX_SEPARATION_M,
    along_counts: bool = True,
    along_agencies: Collection[str] | None = None,
    name_required: Collection[int] = (),
    freeway: Collection[int] = (),
    layers: Mapping[int, int] | None = None,
    names: Mapping[int, tuple[str | None, str | None]] | None = None,
    links: Collection[int] | None = None,
    main_roads: Collection[int] = (),
) -> ConflationResult:
    """Attach agency features to OSM ways.

    `name_required` are the ways that may take a count line only where its street name
    agrees with theirs, as `conflate_blocks` reads them: a service road or a track
    (`agency_roads.NAME_REQUIRED_HIGHWAYS`), which runs beside a street all the time and
    is not that street. A count line carries no name (`volume.json` has none), so such a
    way takes no count at all, in either pass. And candidates rank by the share of the way
    within reach of the line leaving out the part of the way that runs on past the line's
    ends (`_ranked_share`), and then by how close they run: a short way lying wholly beside
    an arterial's count line scored 1.0 against the arterial's 0.9-0.98 (its OSM way runs
    past the line's ends), won the line first, and exclusivity then refused the arterial
    the same stretch, so the side street took 42,000 a day and the arterial went uncounted
    (hunt D3, 2026-11-08). Measured inside the line's ends both score 1.0 and the arterial,
    on the line, is the nearer. The share that must reach `min_overlap` is still the whole
    way's, so a way that only touches the end of a line is no candidate.

    `freeway` are the motorway ways (`highway=motorway`, not its links): a count line whose
    nearest candidate is one of them is that freeway's count, and so is a line of at least
    FREEWAY_STACKED_MIN_AADT a day that a freeway way on another level (`layers`, each
    way's OSM layer, a bridge with none read as 1) is a candidate for: the PC's read of the
    live data found Water Street's own way nearest the freeway's line, under the freeway at
    layer 2, and no other way takes it
    (FREEWAY_LINES_FREEWAY_ONLY). Water Street NW ran under the Whitehurst Freeway, scored
    1.00 against the freeway's 37,593-a-day line and was rated LTS 4 on it; the owner,
    2026-11-13: "water street is definitely not a high stress road", then "If I say that a
    road is incorrectly rated that means that I feel the formula is wrong. ... Or the raw
    data".

    `names` is each way's OSM name and ref. A line that names its street (`AgencyFeature`
    `name`) is no candidate for a named way whose name disagrees with it, unless the two
    share a route number (`same_road`): MDOT SHA draws one count's section on past its own
    road, so "THIRD AVE (CO 675), MD 97 TO OBRECHT RD (AHEAD)" gave Obrecht Road Third
    Avenue's 6,152 a day, and "MONOCACY BLVD (CO 413)" gave Gas House Pike 9,374 (the
    borrowed-counts check, 2026-11-13; the owner: "Or the raw data"). A way left with no
    count is rated as any uncounted road is.

    `links` are the slip roads (`slip_road`): a line that is a ramp's own count
    (`AgencyFeature.ramp`) goes to them. Any other way takes one only where no slip road took
    it, no other line gives the way a count (a ramp OSM draws as a street), and it is not one of
    `main_roads` (the trunk and primary ways) with a count under RAMP_ON_MAIN_AADT: US 11/15 north
    of Harrisburg took 234 a day from the ramp beside it (PennDOT's route 8037), the road's
    own line there having failed the end-to-end bearing test on a bend. None: ramps are read
    as any line is.

    `along_counts` adds the second pass (`_along_counts`) for the ways no single count line
    was a candidate for; it never changes or rejects a first-pass match, and lists a way it
    refuses for a claimed stretch in `rejected`, as the first pass does. It reads only
    the lines of `along_agencies` (None: every line). The owner approved it for VDOT's
    counts (2026-10-31); since 2026-11-13 it reads every agency's, by his rule that a
    misrated road means the raw data or the formula is wrong ("Don't use my calls as
    one-offs but guides to inference"): Kennedy Street NW east of Georgia Avenue, one OSM
    way past several of DDOT's block lines, took none of them and kept DDOT's 2020 LTS 4,
    where the line it lies along carries 6,272 a day.
    Its ways are ranked before any claims, as the first pass's are, so the input order
    decides nothing.

    One count may reach several ways along a corridor and may not reach two ways
    lying alongside each other. See `_claim` for where that line is drawn.

    `ways` takes an optional third element per entry: whether the way is trail
    class. A motor-vehicle AADT is not an attribute of a shared-use path, so a
    trail is excluded from the candidate set outright rather than being left to
    win or lose a tie - with the Mount Vernon Trail 15 m from the GW Parkway
    (well inside `max_separation_m`), a trail included as an ordinary candidate
    could out-rank the roadway on bearing and overlap alone, and exclusivity
    would then deny the count to both real roadway blocks. The flag defaults to
    False for the two-element form, which is why an existing caller that has not
    been updated to pass it does not fail outright - the exclusion, and the
    fix, simply do not apply until it does. Callers should pass
    `variants.is_trail_class(way.tags)` here.

    Remaining ties - same precedence, same overlap - are broken by which
    candidate runs geometrically closer to the feature, not by the order `ways`
    was given in. The defect this replaces: reversing the order of two
    equally-plausible candidates in the input list used to reverse which one
    won, because Python's stable sort otherwise falls through to input order
    once the ranking key is exhausted. The key now ends in the way id and the
    feature id, so it is never exhausted: candidates alike on geometry as well
    are decided by id, which is arbitrary but is the same arbitrary answer on
    every rebuild of the same extract.
    """
    candidates: list[
        tuple[float, int, AgencyFeature, tuple[float, float] | None, float, float]
    ] = []

    # Every way was measured against every feature, which on the real region is
    # a million ways by forty-five thousand count lines: the first rebuild on a
    # real host spent hours here and would have spent weeks. A pair can only
    # score if some probe on the way lies within `max_separation_m` of the
    # feature, so a feature whose box, widened by that distance, misses the
    # way's box cannot be a candidate. The index answers exactly that question
    # and only ever answers it generously, so the candidates are the ones the
    # exhaustive loop found; they are sorted by a total key below, so the order
    # the index returns them in cannot matter either.
    bearings = [_mean_bearing(feature.coordinates) for feature in features]
    index = _FeatureIndex(features, max_separation_m)
    # Built on first use and kept: a feature is a candidate for every way along
    # it, and a way's probes are the same whichever feature they are measured
    # against. What `_PreparedFeature` saves is described there.
    # A forked worker keeps only so many at once (`_make_room`).
    prepared: dict[int, _PreparedFeature] = {}

    nameless = frozenset(name_required)
    ways = _as_sequence(ways)
    # What the workers read of the ways, packed and ordered by place when they are
    # forked (`WayView`), and the lines' own coordinates by position, which they prepare.
    freeways = frozenset(freeway)
    view = WayView.of(
        ways,
        forked.will_fork(len(ways), WORKERS),
        sets={"nameless": nameless, "freeway": freeways},
        maps={"names": names},
        by_place=True,
    )
    lines = WayView.of(
        [(position, f.coordinates) for position, f in enumerate(features)], view.packed
    )

    # The candidates of the ways at `view[start:stop]`, each as (way number, ...), then in
    # the index's order, a feature by its position in `features`: a pure measure of each
    # way, so the slices can be measured in forked workers (`pipeline.forked`) and put
    # back in way order.
    def measure_ways(start: int, stop: int) -> list:
        found = []
        for at in range(start, stop):
            way_id, coordinates, *rest = view[at]
            is_trail = rest[0] if rest else False
            if is_trail or view.has("nameless", at, way_id):
                continue
            way_bearing = _mean_bearing(coordinates)
            if way_bearing is None:
                continue
            probes = box = None
            for position in index.near(coordinates):
                feature = features[position]
                feature_bearing = bearings[position]
                if feature_bearing is None:
                    continue
                # A one-way pair runs in opposite directions along the same road, so
                # a 180 degree disagreement is still the same alignment.
                delta = bearing_delta(way_bearing, feature_bearing)
                if min(delta, 180.0 - delta) > bearing_tolerance_deg:
                    continue
                if position not in prepared:
                    _prepare(prepared, position, lines[position][1], max_separation_m, view)
                if probes is None:
                    probes = _probes(coordinates, max_separation_m)
                    box = _bounds(coordinates)
                overlap, span, mean_distance, ranked = prepared[position].overlap(
                    probes, box, max_separation_m
                )
                if overlap < min_overlap:
                    continue
                if names is not None and not same_road(view.get("names", at, way_id), feature):
                    continue
                found.append(
                    (view.number(at), overlap, way_id, position, span, mean_distance, ranked)
                )
        return found

    measured = _in_way_order(
        view, forked.map_slices(measure_ways, len(view), WORKERS, deadline=DEADLINE)
    )
    candidates.extend(
        (overlap, way_id, features[position], span, mean_distance, ranked)
        for _number, overlap, way_id, position, span, mean_distance, ranked in measured
    )
    del measured

    # A ramp's count line goes to a slip road first (`links`).
    ramps = frozenset(f.feature_id for f in (features if links is not None else ()) if f.ramp)
    slip_roads = frozenset(links or ())
    off_ramp = [c for c in candidates if c[2].feature_id in ramps and c[1] not in slip_roads]
    if off_ramp:
        candidates = [c for c in candidates if c[2].feature_id not in ramps or c[1] in slip_roads]

    # A freeway's count line goes to the freeway only (FREEWAY_LINES_FREEWAY_ONLY).
    # A line is a freeway's where a freeway way is its nearest candidate: a street's own line
    # beside a freeway stays the street's.
    nearest: dict[str, tuple[float, bool]] = {}
    for _o, way_id, feature, _span, mean_distance, _ranked in candidates:
        mine = (mean_distance, way_id not in freeways)
        if feature.feature_id not in nearest or mine < nearest[feature.feature_id]:
            nearest[feature.feature_id] = mine
    freeway_lines = (
        {fid for fid, (_d, street) in nearest.items() if not street}
        if FREEWAY_LINES_FREEWAY_ONLY and freeways
        else set()
    )
    if FREEWAY_LINES_FREEWAY_ONLY and freeways and layers is not None:
        # Stacked: the line cannot tell an elevated freeway from the street beneath it.
        levels: dict[str, tuple[set[int], set[int]]] = {}
        for _o, way_id, feature, *_r in candidates:
            if feature.aadt < FREEWAY_STACKED_MIN_AADT:
                continue
            fw, st = levels.setdefault(feature.feature_id, (set(), set()))
            (fw if way_id in freeways else st).add(layers.get(way_id, 0))
        freeway_lines |= {fid for fid, (fw, st) in levels.items() if fw and st and fw != st}
    # Held back, not dropped: a freeway's line that no freeway way takes after all (K Street
    # NW's own 23,366 line, a freeway on another layer within reach) goes back to the
    # streets it was a candidate for, after every other line has been placed.
    held = []
    if freeway_lines:
        held = [c for c in candidates if c[1] not in freeways and c[2].feature_id in freeway_lines]
        candidates = [
            c for c in candidates if c[1] in freeways or c[2].feature_id not in freeway_lines
        ]

    # Best first: precedence, then overlap inside the line's ends (hunt D3), then how
    # close the way actually runs to the feature - geometry breaking the tie rather
    # than input order.
    #
    # And the ids last, so the key is never exhausted. Three candidates alike on
    # all three measures is not a contrived case: a divided carriageway plus a
    # ramp drawn from the same survey line, or one agency's line lying over a
    # block split into equal ways, gives identical overlap and identical mean
    # distance, and the sort then fell through to input order - which is the
    # order `read_ways` happened to return the extract in, so the same data
    # clipped twice could attach the count to a different way. The ids decide it
    # instead: arbitrary, but the same arbitrary answer every rebuild.
    def rank(
        candidate: tuple[float, int, AgencyFeature, tuple[float, float] | None, float, float],
    ):
        _overlap, way_id, feature, _span, mean_distance, ranked = candidate
        try:
            precedence = SOURCE_PRECEDENCE.index(feature.source)
        except ValueError:
            precedence = len(SOURCE_PRECEDENCE)
        return (precedence, -ranked, mean_distance, way_id, feature.feature_id)

    matched: dict[int, Match] = {}
    rejected: list[tuple[int, Match]] = []
    used_features: set[str] = set()
    claimed: dict[str, list[tuple[float, float]]] = {}

    def place(chosen) -> None:
        for overlap, way_id, feature, span, _mean_distance, _ranked in sorted(chosen, key=rank):
            match = Match(
                osm_way_id=way_id,
                feature_id=feature.feature_id,
                aadt=feature.aadt,
                source=feature.source,
                year=feature.year,
                score=overlap,
                agency=feature.agency,
            )
            if way_id in matched or not _claim(claimed, feature.feature_id, span):
                rejected.append((way_id, match))
                continue
            matched[way_id] = match
            used_features.add(feature.feature_id)

    place(candidates)
    # Only a line whose nearest candidate is a street goes back: a second line on the freeway
    # itself (its other direction, an overlapping section) that no freeway way took is still
    # the freeway's, never the street's beneath it (Water Street NW again, review of #1240).
    street_nearest = {fid for fid, (_d, street) in nearest.items() if street}
    place(
        [
            c
            for c in held
            if c[2].feature_id in street_nearest and c[2].feature_id not in used_features
        ]
    )
    candidates += held
    # The freeway's lines a freeway way did take, and those nearest a freeway, stay off the
    # streets in the next pass too.
    taken = {m.feature_id for w, m in matched.items() if w in freeways}
    freeway_lines = (taken | (freeway_lines - street_nearest)) & freeway_lines

    # The ways no single count line was a candidate for at all (`_along_counts`). A street
    # beside a freeway does not take the freeway's line this way either.
    contested = {way_id for _overlap, way_id, *_rest in candidates}
    # A feature by its position, for the answers that come back from a forked worker:
    # the same objects there as here, inherited by the fork.
    position_of = {id(feature): position for position, feature in enumerate(features)}
    along_view = view.with_sets(contested=contested, slip=slip_roads)

    # The counts of the ways at `along_view[start:stop]` from the lines they run along, as
    # (way number, ...); a pure measure of each way, as `measure_ways` is.
    def along_ways(start: int, stop: int) -> list:
        found = []
        for at in range(start, stop):
            way_id, coordinates, *rest = along_view[at]
            if (
                along_view.has("contested", at, way_id)
                or along_view.has("nameless", at, way_id)
                or (rest and rest[0])
                or len(coordinates) < 2
            ):
                continue
            _make_room(prepared, along_view)
            along = _along_counts(
                coordinates,
                features,
                index,
                prepared,
                along_agencies,
                bearing_tolerance_deg,
                min_overlap,
                max_separation_m,
                skip=(frozenset() if along_view.has("freeway", at, way_id) else freeway_lines)
                | (frozenset() if along_view.has("slip", at, way_id) else ramps),
                lines=lines,
                keep=None
                if names is None
                else functools.partial(same_road, along_view.get("names", at, way_id)),
            )
            if along is not None:
                chosen, coverage, distance, spans = along
                found.append(
                    (
                        along_view.number(at),
                        way_id,
                        position_of[id(chosen)],
                        coverage,
                        distance,
                        spans,
                    )
                )
        return found

    found = [
        (way_id, features[position], coverage, distance, spans)
        for _number, way_id, position, coverage, distance, spans in (
            _in_way_order(
                along_view,
                forked.map_slices(along_ways, len(along_view), WORKERS, deadline=DEADLINE),
            )
            if along_counts
            else ()
        )
    ]
    found.sort(
        key=lambda item: (
            _precedence(item[1]),
            -item[2],
            item[3],
            item[0],
        )
    )
    for way_id, feature, coverage, _distance, spans in found:
        match = Match(
            osm_way_id=way_id,
            feature_id=feature.feature_id,
            aadt=feature.aadt,
            source=feature.source,
            year=feature.year,
            score=coverage,
            agency=feature.agency,
        )
        # All the stretches or none: tried on copies of the lines' own claims first. A way
        # refused here is rejected as in the first pass, so `share_with_carriageways` can
        # still give the other carriageway of a divided road its share.
        trial = {fid: list(claimed.get(fid, ())) for fid, _span in spans}
        if not all(_claim(trial, fid, span) for fid, span in spans):
            rejected.append((way_id, match))
            continue
        claimed.update(trial)
        matched[way_id] = match
        used_features.add(feature.feature_id)

    main = frozenset(main_roads)
    place(
        [
            c
            for c in off_ramp
            if c[2].feature_id not in used_features
            and (c[1] not in main or c[2].aadt >= RAMP_ON_MAIN_AADT)
        ]
    )

    unmatched = [f.feature_id for f in features if f.feature_id not in used_features]
    return ConflationResult(matched=matched, rejected=rejected, unmatched_features=unmatched)


def _refs(ref: str | None) -> set[str]:
    """A `ref` as a set of route numbers, "I-95;MD 97" as {"I95", "MD97"}."""
    return {re.sub(r"[^A-Z0-9]", "", part.upper()) for part in (ref or "").split(";")} - {""}


def same_road(way: tuple[str | None, str | None] | None, feature: AgencyFeature) -> bool:
    """Whether a count line may be a way's count by the names they carry (`conflate`'s
    `names`): yes unless both name a street, the names disagree (`names_agree`), and they
    share no route number. Georgia Avenue is MDOT SHA's "ROXBURY MILLS RD (MD 97)" north
    of Brookeville, both MD 97; Obrecht Road is not "THIRD AVE (CO 675)"."""
    if way is None or not feature.name:
        return True
    name, ref = way
    if names_agree(name, feature.name) is not False:
        return True
    return bool(_refs(ref) & _refs(feature.ref))


def slip_road(tags: Mapping[str, str]) -> bool:
    """Whether a way may be a ramp (`conflate`'s `links`): `highway=*_link`, or a way with no
    name and no route number, as OSM draws some ramps."""
    return tags.get("highway", "").endswith("_link") or not (tags.get("name") or tags.get("ref"))


def way_layer(tags: Mapping[str, str]) -> int:
    """A way's level for `conflate`'s `layers`: its OSM `layer`, a bridge with none read as
    1, a tunnel with none as -1, else 0."""
    try:
        return int(tags["layer"])
    except (KeyError, ValueError):
        pass
    if tags.get("bridge", "no") != "no":
        return 1
    if tags.get("tunnel", "no") != "no":
        return -1
    return 0


def _precedence(feature: AgencyFeature) -> int:
    try:
        return SOURCE_PRECEDENCE.index(feature.source)
    except ValueError:
        return len(SOURCE_PRECEDENCE)


# The Virginia ratings review (the owner, 2026-10-31, "Let's go with all these", item R1):
# Fairfax's counted quiet streets were LTS 1 on 1,101 mi and LTS 2 on 486 mi of the same
# kind, the difference being whether the count reached the way at all. Two things kept it
# off. The bearing gate above reads a way end to end, so a curving subdivision street
# (Falstaff Road, way 61242835: 0.58 of it along one count line) points nowhere near the
# line it follows. And a way that runs past several count lines - OSM and VDOT break a
# street at different junctions - is under half covered by each (Victoria Road, way
# 8813727: 0.36, 0.20, 0.20 and 0.17 of it), so none of them is a candidate.
#
# So a way no count line was a candidate for is measured again the way `conflate_blocks`
# measures a block layer: probe by probe, against the count line it runs along there,
# with the heading taken locally. The lines that win `MIN_BLOCK_PROBES` of its probes are
# the ones it lies along; where they between them cover `min_overlap` of the way, the way
# takes the count most of its length carries (`_typical_count`: the median weighted by the
# probes each line wins, the lower of two at a tie, from the best-ranked source among them).
# It took the highest until 2026-11-13, the opposite of `aadt_smoothing`, which lowers a
# count above its street's median as "probably bunching by the intersection"; the
# methodology audit (area 04, suggestion 4) found about 30 mi taking a busier link's count
# that way, and the owner asked for the audit's changes ("Let's implement all the
# reccomended changes in logic"). Each line's
# stretch is claimed as in the first pass, so a way lying alongside one that already took
# that stretch - the other carriageway, a frontage road - still does not.
def _along_counts(
    coordinates: Sequence[tuple[float, float]],
    features: Sequence[AgencyFeature],
    index: _FeatureIndex,
    prepared: dict[int, _PreparedFeature],
    agencies: Collection[str] | None,
    bearing_tolerance_deg: float,
    min_overlap: float,
    max_separation_m: float,
    skip: Collection[str] = frozenset(),
    keep: Callable[[AgencyFeature], bool] | None = None,
    lines: Sequence[WayEntry] | None = None,
) -> tuple[AgencyFeature, float, float, list[tuple[str, tuple[float, float]]]] | None:
    """The count a way left without a candidate would take from the lines it runs along:
    the line, how much of the way they cover, the mean probe distance, and each line's
    stretch to claim; or None. Claims nothing (`conflate` ranks the ways first). `keep`
    says which lines may count for this way (`conflate`'s `names`). `lines` is the lines'
    coordinates by position as (position, coordinates), as the forked workers read them
    (`WayView`); None reads each feature's own."""
    near = [
        position
        for position in index.near(coordinates)
        if (agencies is None or features[position].agency in agencies)
        and features[position].feature_id not in skip
        and (keep is None or keep(features[position]))
    ]
    if not near:
        return None
    probes, headings = _probes_with_headings(coordinates, max_separation_m)
    box = _bounds(coordinates)
    best: list[tuple[float, int] | None] = [None] * len(probes)
    alongs: dict[int, list[float]] = {}
    positions: list[list[float]] = [[] for _ in probes]
    for position in near:
        if position not in prepared:
            line = features[position].coordinates if lines is None else lines[position][1]
            prepared[position] = _PreparedFeature(line, max_separation_m)
        measured = prepared[position].measure(probes, box)
        if measured is None:
            continue
        for slot, (distance, along, heading) in enumerate(measured):
            if distance > max_separation_m:
                continue
            delta = bearing_delta(headings[slot], heading)
            if min(delta, 180.0 - delta) > bearing_tolerance_deg:
                continue
            if best[slot] is None or (distance, position) < best[slot]:
                best[slot] = (distance, position)
                positions[slot] = [along]
    distances: dict[int, list[float]] = {}
    for slot, choice in enumerate(best):
        if choice is not None:
            alongs.setdefault(choice[1], []).extend(positions[slot])
            distances.setdefault(choice[1], []).append(choice[0])
    lying_along = {
        position: spots
        for position, spots in alongs.items()
        if len(spots) >= min(MIN_BLOCK_PROBES, len(probes))
    }
    covered = sum(len(spots) for spots in lying_along.values()) / len(probes)
    if not lying_along or covered < min_overlap:
        return None
    spans = [
        (features[position].feature_id, (min(spots), max(spots)))
        for position, spots in sorted(lying_along.items())
    ]
    near_by = [d for position in lying_along for d in distances[position]]
    chosen = _typical_count(features, lying_along)
    return chosen, min(1.0, covered), sum(near_by) / len(near_by), spans


def _typical_count(
    features: Sequence[AgencyFeature], lying_along: Mapping[int, list[float]]
) -> AgencyFeature:
    """Of the lines a way lies along, the best-ranked source's line whose count is the median
    weighted by how much of the way each covers (probes won), the lower one at a tie."""
    best = min(_precedence(features[position]) for position in lying_along)
    ranked = sorted(
        (
            (features[position].aadt, features[position].feature_id, len(spots), position)
            for position, spots in lying_along.items()
            if _precedence(features[position]) == best
        )
    )
    total = sum(weight for _aadt, _fid, weight, _position in ranked)
    running = 0
    for _aadt, _fid, weight, position in ranked:
        running += weight
        if 2 * running >= total:
            return features[position]
    return features[ranked[-1][3]]


@stage_timing.step
def share_with_carriageways(
    result: ConflationResult,
    carriageway_ids: Collection[int],
    names: Mapping[int, str | None],
    agencies: Collection[str],
) -> dict[int, Match]:
    """The opposite carriageway's share of a count, for the named agencies only.

    `conflate` lets one stretch of a count line be claimed once, so of a divided
    road's two one-way carriageways only one takes the count and the other is
    rejected (`_claim`). The count is the road's, both directions together, and
    the classifier reads it as that (`routemaker.stress`, VOLUME_QUIET and
    VOLUME_BUSY are bidirectional thresholds), so the carriageway left without
    one is graded as an uncounted road. FOLLOWUP-MDOT-AADT's first case is
    exactly that shape: MD 185 north of Chevy Chase Circle is two one-way
    carriageways (PLAN.md, the 2026-10-05 check), and with one of them counted
    the other would stay LTS 3 "for want of a count" (OWNER-DECISIONS 429).

    So a way rejected for a count line keeps it when the way is one carriageway
    of a road drawn as two (`carriageway_ids`, from `routemaker.divided.count_sides`),
    it has no count of its own, and the way that took that stretch is a
    carriageway of the same street (`names`, compared without the quadrant).
    Each carriageway then carries the road's count, which is a statement about
    the road, not a doubled volume: nothing sums counts across ways.

    Limited to `agencies`; the rebuild passes every installed agency's (the owner,
    2026-10-31: VDOT's and DDOT's too, as MDOT SHA's since OWNER-DECISIONS 429).
    Returns the added matches by way id; `result` is not changed.
    """
    wanted = frozenset(agencies)
    pairs = frozenset(carriageway_ids)
    holders: dict[str, list[int]] = {}
    for way_id, match in result.matched.items():
        holders.setdefault(match.feature_id, []).append(way_id)
    added: dict[int, Match] = {}
    for way_id, match in result.rejected:
        if match.agency not in wanted or way_id in result.matched or way_id in added:
            continue
        if way_id not in pairs or not names.get(way_id):
            continue
        street = divided.street_name(names[way_id] or "")
        if any(
            other in pairs and divided.street_name(names.get(other) or "") == street
            for other in holders.get(match.feature_id, ())
        ):
            added[way_id] = match
    return added


# -- block layers: a road's facts, not a count ------------------------------------
#
# `conflate` attaches one number to one way and lets a count be claimed once,
# which is right for a bidirectional AADT and wrong for everything else an
# agency's block layer says. A posted speed or a lane count describes every way
# along the block: both carriageways of a divided boulevard are drawn as a
# single block, and each of them is that speed. And OSM ways and agency blocks
# do not break at the same places - a way can run for three blocks - so "the
# fraction of the way near this one feature" is not the question either, and a
# way matched to three blocks at a third apiece would match none.
#
# So the question put here is per stretch of the way: for each probe along it,
# which block is the one it is running along? The nearest, preferring a block
# whose street name agrees. A way's blocks are those that won enough of its
# probes to be a block it lies along rather than one it merely crosses, and the
# way is matched when they between them cover it.

# A block must win at least this many of a way's probes - one every
# `MAX_SEPARATION_M`, so about two spans of that, forty metres of the way - to
# count as one of its blocks. Not a fraction of the way: a way can run past
# twenty blocks and each is a twentieth of it, and still every one of them is
# the road the way lies along. What the count excludes is a block that only
# touches the way's end, as a way ending beside a block's end shares a probe or
# two with it.
MIN_BLOCK_PROBES = 2

# Of a way's length, how much the blocks it lies along must cover for the way to
# count as matched. The same half as `MIN_OVERLAP_FRACTION`.
MIN_BLOCK_COVERAGE = 0.5

# A name that agrees outranks one nobody has, which outranks one that
# disagrees; geometry then decides between candidates of equal rank.
_NAME_AGREES, _NAME_UNKNOWN, _NAME_DISAGREES = 0, 1, 2


@dataclass(frozen=True)
class RoadFeature:
    """One agency block: a line, a name and the facts it records."""

    feature_id: str
    coordinates: Sequence[tuple[float, float]]
    facts: RoadFacts
    # The layer it was installed from (`scripts/install_reference_data.py`): a way's
    # probes are contested within a layer, so one layer's record never hides another's
    # drawn on the same line (`road_facts_by_way`). None for a block installed without one.
    layer: str | None = None


@dataclass(frozen=True)
class BlockShare:
    """One block a way lies along, and how much of the way it covers."""

    feature_id: str
    share: float
    names_agree: bool | None
    # Whether the way runs with the block's digitising direction (most of the
    # probes the block won point the way the block's line does) or against it.
    # DC's outbound is the line's direction, so this says which of the block's
    # two directions is the way's (`routemaker.agency_roads.aggregate`).
    along: bool | None = None


@dataclass(frozen=True)
class BlockConflation:
    # Way id -> the blocks it lies along, most covering first.
    matched: dict[int, tuple[BlockShare, ...]]
    # Way id -> the fraction of the way those blocks cover.
    coverage: dict[int, float]
    # Blocks that won no probe on any matched way: the agency's miles that OSM
    # does not have a way for, or that the geometry did not reconcile.
    unmatched_features: list[str]


@stage_timing.step
def conflate_blocks(
    ways: Sequence[WayEntry],
    features: Sequence[RoadFeature],
    way_names: Mapping[int, str | None] | None = None,
    name_required: Collection[int] = (),
    name_free: Collection[int] | None = None,
    bearing_tolerance_deg: float = BEARING_TOLERANCE_DEG,
    min_coverage: float = MIN_BLOCK_COVERAGE,
    min_probes: int = MIN_BLOCK_PROBES,
    max_separation_m: float = MAX_SEPARATION_M,
    view: WayView | None = None,
) -> BlockConflation:
    """Attach agency blocks to the OSM ways that lie along them.

    A block is not claimed once: a one-way carriageway of a divided road and its
    opposite carriageway each take the block, and each share says whether its
    way runs with the block's line or against it (`BlockShare.along`), so each
    carriageway is given its own direction's facts. Trail-class ways are never candidates,
    for the reason given at `conflate`.

    `name_required` is the ways that may take a block only where its street name
    agrees with the way's: a service road or a farm track, which runs beside a
    street all the time (a parking aisle, a driveway, an alley behind the
    houses) and is not that street. Measured on Baltimore, where the unnamed
    service ways beside streets took 118 miles of the street's 25 mph. A block of a
    name-required layer (`agency_roads.NAME_REQUIRED_AGENCIES`) holds every way to that, or
    to the same street-type words (`same_street_types`).

    `name_free` is the ways a block naming a different street does *not* veto;
    every other way may not take such a block. A frontage road lies beside a
    freeway with the same heading a few metres away, and without the veto a
    large mistake follows: DC's 36th Place NE, beside New York Avenue, took that
    avenue's 45 mph, three lanes and 53,745 vehicles a day and went from LTS 1
    to LTS 4. A way whose block has no name, or that has none itself, is not
    vetoed (nothing contradicts it). The free ways are the classes agencies and
    OSM name differently on purpose - `agency_roads.NAME_FREE_HIGHWAYS`: an
    interstate is "Anacostia Freeway" to OSM and "INTERSTATE 295" to DC - and a
    way left unmatched falls back to OSM's own tags, the safe answer. The few
    free ways are passed rather than the many vetoed ones (review r1: a vetoed
    set held nearly every way id in the region). `None` vetoes nothing, for a
    layer whose names are not worth comparing.

    Where one of a way's blocks has a name that agrees, a block naming a
    different street is dropped from its shares even though it won probes
    (review r1: a free way kept a cross street's block beside its own). And a
    free way takes a block naming a different street only where the block is
    itself a freeway by the agency's class (`agency_roads.FREEWAY_CLASSES`;
    review r2: Canal Road NW, a trunk road, took the block of M Street NW, the
    arterial it runs into, and went from 35 to 20 mph).

    `view` is `block_view` of the same `ways`, `way_names`, `name_required` and
    `name_free`, for a caller that matches several layers to the same ways and so packs
    them once; None makes it here.
    """
    veto = name_free is not None
    index = _FeatureIndex(features, max_separation_m)  # type: ignore[arg-type]
    prepared: dict[int, _PreparedFeature] = {}

    matched: dict[int, tuple[BlockShare, ...]] = {}
    coverage: dict[int, float] = {}
    used: set[str] = set()
    # Only the matched ways' lines are kept, for the leftover-block pass below.
    lines_by_id: dict[int, Sequence[tuple[float, float]]] = {}

    ways = _as_sequence(ways)
    # What the workers read of the ways, packed and ordered by place when they are forked
    # (`WayView`), and the blocks' own coordinates by position, which they prepare.
    if view is None:
        view = block_view(ways, way_names, name_required, name_free)
    elif len(view) != len(ways):
        raise ValueError("conflate_blocks: `view` is not of these ways")
    lines = WayView.of(
        [(position, f.coordinates) for position, f in enumerate(features)], view.packed
    )

    # The ways at `view[start:stop]` that match, as (way number, shares, coverage): a pure
    # measure of each way, so the slices can be measured in forked workers
    # (`pipeline.forked`) and put back in way order.
    def measure_ways(start: int, stop: int) -> list:
        found = []
        for at in range(start, stop):
            way_id, coordinates, *rest = view[at]
            if rest and rest[0]:
                continue
            if len(coordinates) < 2:
                continue
            match = _block_shares(at, way_id, coordinates)
            if match is not None:
                found.append((view.number(at), *match))
        return found

    def _block_shares(at: int, way_id: int, coordinates: Sequence[tuple[float, float]]):
        near = index.near(coordinates)
        if not near:
            return None
        way_name = view.get("names", at, way_id)
        vetoed = veto and not view.has("free", at, way_id)
        probes, headings = _probes_with_headings(coordinates, max_separation_m)
        box = _bounds(coordinates)

        # Per probe: the best (rank, distance, id, with) among the blocks near
        # it. "Near" includes running the same way: the probe's heading and the
        # block's at its nearest point agree to within the tolerance, taken
        # locally, because a long way that bends has no single bearing and a
        # block meeting a way at a junction crosses it rather than lying along it.
        # `with` is whether the way's heading there is the block's, not its reverse.
        best: list[tuple[int, float, str, bool] | None] = [None] * len(probes)
        agreement: dict[str, bool | None] = {}
        for position in near:
            feature = features[position]
            if position not in prepared:
                _prepare(prepared, position, lines[position][1], max_separation_m, view)
            measured = prepared[position].measure(probes, box)
            if measured is None:
                continue
            agrees = names_agree(way_name, feature.facts.name)
            if agrees is not True and (
                view.has("required", at, way_id)
                or (
                    feature.facts.agency in agency_roads.NAME_REQUIRED_AGENCIES
                    and not agency_roads.same_street_types(way_name, feature.facts.name)
                )
            ):
                continue
            if veto and agrees is False and (vetoed or not _freeway_block(feature)):
                continue
            agreement[feature.feature_id] = agrees
            rank = _NAME_UNKNOWN if agrees is None else _NAME_AGREES if agrees else _NAME_DISAGREES
            for slot, (distance, _along, heading) in enumerate(measured):
                if distance > max_separation_m:
                    continue
                delta = bearing_delta(headings[slot], heading)
                if min(delta, 180.0 - delta) > bearing_tolerance_deg:
                    continue
                candidate = (rank, distance, feature.feature_id, delta <= 90.0)
                if best[slot] is None or candidate < best[slot]:
                    best[slot] = candidate

        wins: dict[str, list[int]] = {}
        for choice in best:
            if choice is not None:
                tally = wins.setdefault(choice[2], [0, 0])
                tally[0] += 1
                tally[1] += int(choice[3])
        shares = [
            BlockShare(block, count / len(probes), agreement.get(block), with_line * 2 >= count)
            for block, (count, with_line) in wins.items()
            if count >= min(min_probes, len(probes))
        ]
        if any(share.names_agree is True for share in shares):
            shares = [share for share in shares if share.names_agree is not False]
        covered = sum(share.share for share in shares)
        if covered < min_coverage:
            return None
        shares.sort(key=lambda share: (-share.share, share.feature_id))
        return tuple(shares), min(1.0, covered)

    found = _in_way_order(
        view, forked.map_slices(measure_ways, len(view), WORKERS, deadline=DEADLINE)
    )
    for number, shares, covered in found:
        way_id, coordinates, *_rest = ways[number]
        matched[way_id] = shares
        coverage[way_id] = covered
        lines_by_id[way_id] = coordinates
        used.update(share.feature_id for share in shares)
    del found

    # A block that won no probe may still lie along a matched way: a twelve-metre
    # connector between two long blocks falls between the way's probes and is
    # described by its neighbours. So the blocks left over are measured the other
    # way round, by probes along the block, against the ways that were matched:
    # it is covered if half of it runs along one with the heading its own has.
    leftover = [f for f in features if f.feature_id not in used and len(f.coordinates) >= 2]
    if leftover and matched:
        used.update(
            _covered_blocks(
                leftover,
                lines_by_id,
                matched,
                max_separation_m,
                bearing_tolerance_deg,
                min_coverage,
            )
        )

    unmatched = [f.feature_id for f in features if f.feature_id not in used]
    return BlockConflation(matched=matched, coverage=coverage, unmatched_features=unmatched)


def block_view(
    ways: Sequence[WayEntry],
    way_names: Mapping[int, str | None] | None = None,
    name_required: Collection[int] = (),
    name_free: Collection[int] | None = None,
) -> WayView:
    """The ways as `conflate_blocks`' workers read them, with its arguments' lookups
    (`WayView`): packed and ordered by place when they will be forked. A caller matching
    several layers to the same ways makes it once and passes it to each call (`view`)."""
    ways = _as_sequence(ways)
    return WayView.of(
        ways,
        forked.will_fork(len(ways), WORKERS),
        sets={"required": frozenset(name_required), "free": frozenset(name_free or ())},
        maps={"names": way_names or {}},
        by_place=True,
    )


def _freeway_block(feature: RoadFeature) -> bool:
    """Whether a differently named block may still be a free way's: always for a
    layer that classes no road (Montgomery's stress records, a city's facility
    lines), and for the street-block layers only where the block is a freeway."""
    if feature.facts.agency not in agency_roads.CLASSED_AGENCIES:
        return True
    return feature.facts.functional_class in agency_roads.FREEWAY_CLASSES


def _held_to_the_city(
    result: BlockConflation,
    tags_of: Mapping[int, Mapping[str, str]],
    by_id: Mapping[str, RoadFeature],
) -> BlockConflation:
    """`result` with a city layer's blocks (`agency_roads.CITY_ONLY_AGENCIES`) taken
    off a freeway, a trunk road or their slip roads, and off a way they cover less
    than `CITY_MIN_COVERAGE` of (one crossing the city line). A way left with no
    block is unmatched."""
    matched = dict(result.matched)
    coverage = dict(result.coverage)
    for way_id, shares in result.matched.items():
        city = [
            share
            for share in shares
            if by_id[share.feature_id].facts.agency in agency_roads.CITY_ONLY_AGENCIES
        ]
        if not city:
            continue
        barred = tags_of.get(way_id, {}).get("highway") in agency_roads.CITY_BARRED_HIGHWAYS
        if not barred and sum(share.share for share in city) >= agency_roads.CITY_MIN_COVERAGE:
            continue
        kept = tuple(share for share in shares if share not in city)
        if kept:
            matched[way_id] = kept
            coverage[way_id] = min(1.0, sum(share.share for share in kept))
        else:
            del matched[way_id]
            del coverage[way_id]
    return BlockConflation(matched, coverage, result.unmatched_features)


def _joined(results: Sequence[BlockConflation]) -> BlockConflation:
    """The layers' matches as one: a way's shares from every layer, its coverage the
    best any one layer gives."""
    if len(results) == 1:
        return results[0]
    matched: dict[int, tuple[BlockShare, ...]] = {}
    coverage: dict[int, float] = {}
    unmatched: list[str] = []
    for result in results:
        for way_id, shares in result.matched.items():
            matched[way_id] = matched.get(way_id, ()) + shares
            coverage[way_id] = max(coverage.get(way_id, 0.0), result.coverage[way_id])
        unmatched.extend(result.unmatched_features)
    for way_id, shares in matched.items():
        matched[way_id] = tuple(sorted(shares, key=lambda share: (-share.share, share.feature_id)))
    return BlockConflation(matched, coverage, unmatched)


def _held_to_state_roads(
    result: BlockConflation,
    tags_of: Mapping[int, Mapping[str, str]],
    by_id: Mapping[str, RoadFeature],
) -> BlockConflation:
    """`result` with a state DOT layer's blocks (`agency_roads.STATE_ROAD_AGENCIES`) taken
    off any way that is not of a state road's class (`STATE_ROAD_HIGHWAYS`). A way left
    with no block is unmatched."""
    matched = dict(result.matched)
    coverage = dict(result.coverage)
    for way_id, shares in result.matched.items():
        if tags_of.get(way_id, {}).get("highway") in agency_roads.STATE_ROAD_HIGHWAYS:
            continue
        kept = tuple(
            share
            for share in shares
            if by_id[share.feature_id].facts.agency not in agency_roads.STATE_ROAD_AGENCIES
        )
        if len(kept) == len(shares):
            continue
        if kept:
            matched[way_id] = kept
            coverage[way_id] = min(1.0, sum(share.share for share in kept))
        else:
            del matched[way_id]
            del coverage[way_id]
    return BlockConflation(matched, coverage, result.unmatched_features)


def _turn_directions(ways: Sequence, matched: Mapping[int, object]) -> dict[int, frozenset[str]]:
    """The directions each matched way has a turn-only lane in, by OSM: on its own tags
    (`agency_roads.osm_turn_directions`) or on a short way of its name split off at either
    end (`agency_roads.split_bay_directions`). Ways without node ids (the analysis scripts'
    stand-ins) are read on their own tags alone."""
    names = {way.tags.get("name") for way in ways if way.osm_id in matched} - {None, ""}
    ends: dict[int, list] = defaultdict(list)
    for way in ways:
        nodes = getattr(way, "node_ids", None)
        if nodes and len(nodes) >= 2 and way.tags.get("name") in names:
            ends[nodes[0]].append(way)
            if nodes[-1] != nodes[0]:
                ends[nodes[-1]].append(way)
    out: dict[int, frozenset[str]] = {}
    for way in ways:
        if way.osm_id not in matched:
            continue
        found = agency_roads.osm_turn_directions(way.tags)
        nodes = getattr(way, "node_ids", None)
        if nodes and len(nodes) >= 2 and way.tags.get("name"):
            joined = {
                other.osm_id: other
                for node in (nodes[0], nodes[-1])
                for other in ends.get(node, ())
                if other.osm_id != way.osm_id and other.tags.get("name") == way.tags.get("name")
            }
            if joined:
                found |= agency_roads.split_bay_directions(
                    nodes,
                    way.tags.get("name"),
                    (
                        (other.tags, other.node_ids, _length_m(other.coordinates))
                        for other in joined.values()
                    ),
                )
        out[way.osm_id] = found
    return out


def road_facts_by_way(
    ways: Sequence,
    entries: Sequence[WayEntry],
    blocks: Sequence[RoadFeature],
    withheld: Mapping[str, Collection[str]] | None = None,
    directions: Mapping[str, str] | None = None,
) -> tuple[dict[int, WayFacts], BlockConflation]:
    """What the agency street blocks say about each way they lie along.

    `ways` are the extract's ways (`osm_id`, `tags`, `name`) and `entries` the
    same ways as `conflate_blocks` takes them. The one place the matching rules
    are wired - service and track ways need an agreeing name, every class but a
    freeway's is vetoed by a disagreeing one, a road that is only proposed
    takes no block (`agency_roads.UNBUILT_HIGHWAYS`) - shared by the rebuild
    and the analysis scripts so the two cannot drift apart.

    `withheld` is the block facts the owner withholds (OWNER-DECISIONS 197) by
    installed block id (`agency_roads.resolve_withheld`); by default the
    checked-in ones (`agency_roads.withheld_blocks`) found among `blocks`. The
    rebuild resolves them itself, to warn of one that is not found. `directions`
    is the owner's direction per installed block id, from the same resolution.
    """
    if withheld is None:
        resolved = agency_roads.resolve_withheld(
            agency_roads.withheld_blocks(), ((block.feature_id, block.facts) for block in blocks)
        )
        withheld = resolved.by_block
        if directions is None:
            directions = resolved.directions
    unbuilt = {
        way.osm_id for way in ways if way.tags.get("highway") in agency_roads.UNBUILT_HIGHWAYS
    }
    if unbuilt:
        entries = [entry for entry in entries if entry[0] not in unbuilt]
    names = {way.osm_id: way.name for way in ways}
    required = {
        way.osm_id for way in ways if way.tags.get("highway") in agency_roads.NAME_REQUIRED_HIGHWAYS
    }
    free = {
        way.osm_id for way in ways if way.tags.get("highway") in agency_roads.NAME_FREE_HIGHWAYS
    }
    # One contest per layer: a state DOT publishes its speeds, lanes and shoulders as
    # separate layers on one centerline, and in a single contest the record nearest each
    # probe takes it, so on a shared line one layer took every probe and the others none.
    layers: dict[str | None, list[RoadFeature]] = defaultdict(list)
    for block in blocks:
        layers[block.layer].append(block)
    # The ways packed once for every layer's call (`block_view`).
    entries = _as_sequence(entries)
    view = block_view(entries, names, required, free)
    result = _joined(
        [
            conflate_blocks(
                entries, group, names, name_required=required, name_free=free, view=view
            )
            for group in layers.values()
        ]
    )
    del view
    by_id = {block.feature_id: block for block in blocks}
    tags_of = {way.osm_id: way.tags for way in ways}
    result = _held_to_the_city(result, tags_of, by_id)
    result = _held_to_state_roads(result, tags_of, by_id)
    turn_directions = _turn_directions(ways, result.matched)
    facts: dict[int, WayFacts] = {}
    for way_id, shares in result.matched.items():
        agreements = [share.names_agree for share in shares]
        names = (
            None if all(a is None for a in agreements) else all(a is not False for a in agreements)
        )
        facts[way_id] = agency_roads.aggregate(
            [(share.feature_id, by_id[share.feature_id].facts, share.along) for share in shares],
            names,
            osm_forward=agency_roads.osm_forward(tags_of.get(way_id, {})),
            withheld=withheld,
            directions=directions,
            turn_directions=turn_directions.get(way_id, frozenset()),
            shares=[share.share for share in shares],
            osm_lanes=agency_roads._int(tags_of.get(way_id, {}).get("lanes")),
        )
    return facts, result


@stage_timing.step
def overlay_road_facts(
    ways: Sequence,
    facts_by_way: Mapping[int, WayFacts],
    divided_ways: Collection[int] = (),
    separate_roads: Collection[int] = (),
    rows: Collection[str] = agency_roads.ROWS_190,
    urban_ways: Collection[int] = (),
) -> dict[int, agency_roads.Overlay]:
    """The overlay (`agency_roads.overlay`) for each way a block reached, with
    what the ways sharing a block say about each other (`agency_roads.
    block_context`), each way's divided-road flag and its length. The one place
    the overlay is wired, shared by the rebuild and the analysis scripts.

    `ways` are the extract's ways (`osm_id`, `tags`, `coordinates`);
    `divided_ways` is `routemaker.divided.carriageways`' result and
    `separate_roads` `routemaker.facility.separate_pairs`' second. `rows` is
    the OWNER-DECISIONS 190 rows applied (`agency_roads.overlay`); `urban_ways` the ways in
    town.

    Row C4 is guarded with a wider carriageway pairing as well
    (`routemaker.divided.carriageway_pairs`): with the District's direction now
    the graph's (OWNER-DECISIONS 216), a carriageway made two-way would be
    routed against its traffic. Only the streets of the matched one-ways are
    searched.
    """
    ways = list(ways)
    tags_of = {way.osm_id: way.tags for way in ways if way.osm_id in facts_by_way}
    lines = {way.osm_id: way.coordinates for way in ways if way.osm_id in facts_by_way}
    context = agency_roads.block_context(facts_by_way, tags_of, separate_roads, lines)
    one_way_streets = {
        tags["name"]
        for tags in tags_of.values()
        if tags.get("name") and agency_roads.osm_forward(tags) is not None
    }
    pairs = divided.carriageway_pairs(ways, one_way_streets) if one_way_streets else set()
    overlays: dict[int, agency_roads.Overlay] = {}
    project_lanes = ddot_projects.project_lane_ways()
    for way in ways:
        facts = facts_by_way.get(way.osm_id)
        if facts is None:
            continue
        overlays[way.osm_id] = agency_roads.overlay(
            dict(way.tags),
            facts,
            separate_road=way.osm_id in context.separate or way.osm_id in separate_roads,
            divided=way.osm_id in divided_ways or way.osm_id in pairs,
            paired=way.osm_id in context.paired,
            side_lane=way.osm_id in context.side_lane,
            length_m=_length_m(way.coordinates),
            rows=rows,
            project_lane=way.osm_id in project_lanes,
            urban=way.osm_id in urban_ways,
        )
    return overlays


def block_count(
    way_id: int,
    tags,
    facts: WayFacts,
    result: BlockConflation,
    counted: Collection[int],
    side_lanes: Collection[int] = (),
) -> Match | None:
    """The block's daily count as the way's count, where it may stand for it:
    the block has one, no count layer reached the way (`counted`; DDOT's own
    counts are the newer survey and are never replaced), and the way is not a
    slip road nor a side lane (`side_lanes`, `agency_roads.block_context`;
    `agency_roads.block_count_applies`)."""
    if (
        not facts.aadt
        or way_id in counted
        or not agency_roads.block_count_applies(tags, side_lane=way_id in side_lanes)
    ):
        return None
    return Match(
        osm_way_id=way_id,
        feature_id=result.matched[way_id][0].feature_id,
        aadt=facts.aadt,
        source="inventory",
        year=facts.aadt_year,
        score=result.coverage[way_id],
        agency=facts.agency,
    )


class _Line:
    """A way's line, for the index that finds ways near a block."""

    __slots__ = ("coordinates",)

    def __init__(self, coordinates: Sequence[tuple[float, float]]) -> None:
        self.coordinates = coordinates


def _covered_blocks(
    blocks: Sequence[RoadFeature],
    lines: Mapping[int, Sequence[tuple[float, float]]],
    matched: Mapping[int, object],
    tolerance_m: float,
    bearing_tolerance_deg: float,
    min_coverage: float,
) -> set[str]:
    """The blocks that run along an already matched way for half their length."""
    ids = sorted(matched)
    index = _FeatureIndex([_Line(lines[way_id]) for way_id in ids], tolerance_m)  # type: ignore[list-item]
    prepared: dict[int, _PreparedFeature] = {}
    spacing = max(tolerance_m / 4.0, 1.0)
    # The matched ways' lines by their position in `ids`, and the blocks' own, ordered by
    # place, packed when the blocks are measured in forked workers (`WayView`).
    fork = forked.will_fork(len(blocks), WORKERS)
    matched_lines = WayView.of([(way_id, lines[way_id]) for way_id in ids], fork)
    block_lines = WayView.of(
        [(n, block.coordinates) for n, block in enumerate(blocks)], fork, by_place=True
    )

    # The numbers in `blocks` of the covered blocks at `block_lines[start:stop]`: each
    # block measured alone, so the slices can be measured in forked workers
    # (`pipeline.forked`).
    def measure_blocks(start: int, stop: int) -> list[int]:
        found = []
        for at in range(start, stop):
            coordinates = block_lines[at][1]
            probes, headings = _probes_with_headings(coordinates, spacing)
            box = _bounds(coordinates)
            along = [False] * len(probes)
            for position in index.near(coordinates):
                if position not in prepared:
                    line = matched_lines[position][1]
                    _prepare(prepared, position, line, tolerance_m, block_lines)
                measured = prepared[position].measure(probes, box)
                if measured is None:
                    continue
                for slot, (distance, _along, heading) in enumerate(measured):
                    if along[slot] or distance > tolerance_m:
                        continue
                    delta = bearing_delta(headings[slot], heading)
                    if min(delta, 180.0 - delta) <= bearing_tolerance_deg:
                        along[slot] = True
            if sum(along) / len(probes) >= min_coverage:
                found.append(block_lines.number(at))
        return found

    covered: set[str] = set()
    for part in forked.map_slices(measure_blocks, len(blocks), WORKERS, deadline=DEADLINE):
        covered.update(blocks[number].feature_id for number in part)
    return covered
