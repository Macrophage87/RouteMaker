"""Reading and writing the OSM extract.

The pipeline's first and last contact with OSM data. Everything between - the
stress classifier, the jurisdiction tagger, the border-node inserter - works on
plain dicts and coordinate lists, so it can be tested without a PBF; this module
is the only place that knows what a PBF is.

Derived values are written back as `rm:*` tags, namespaced so they cannot
collide with a real OSM key, and stripped by the Lua transform before Valhalla
sees them.
"""

from __future__ import annotations

import logging
import pickle
import shutil
import time
from array import array
from bisect import bisect_left
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

import osmium

from routemaker import gated
from routemaker.compact import Line

from . import node_index, stage_timing
from .offline_places import OfflinePlace, place_kind

logger = logging.getLogger(__name__)

DERIVED_PREFIX = "rm:"

# Relations this pipeline mints (`write_extract`'s `new_relations`), as
# `borders.SYNTHETIC_NODE_ID_FLOOR` for nodes: OSM's relation ids are still under
# 2**25, and the floor is far below the 2**53 a JSON round trip keeps exactly.
SYNTHETIC_RELATION_ID_FLOOR = 2**40

# Keys the pipeline writes onto a `Way` for its own use, which must never be
# written into an extract. `_jurisdictions` is the only one today: it is an
# in-memory annotation with no consumer in the graph, and an underscore key in
# a PBF would be an invented OSM key sitting on a real way for every later
# reader of that file to trip over. `run.inject_tags` filters them out of the
# tag diff it hands `write_extract`.
INTERNAL_PREFIX = "_"


def close_writer(writer: osmium.SimpleWriter) -> None:
    """Close an osmium writer so a failed write can never end the process.

    pyosmium's writer closes itself again when it is freed, and once a write has
    failed (a full disk, a refused path) that second close throws from a C++
    destructor, which aborts the interpreter (exit 134) at whatever later moment the
    garbage collector frees it: in CI, partway through a later test, with the real
    failure never reported. A writer whose close() fails is therefore kept alive for
    the rest of the process, and the error raised here, where it happened."""
    try:
        writer.close()
    except BaseException:
        import ctypes

        ctypes.pythonapi.Py_IncRef(ctypes.py_object(writer))
        raise


class SourceTags(dict[str, str]):
    """`Way.source_tags`: a read-only dict, so one snapshot can be shared by every
    way that arrived with the same tags (`WayCollector`). A write to a shared
    snapshot would silently rewrite the source of every way sharing it, so writes
    raise instead. Reads, equality, iteration and `json` are a plain dict's."""

    __slots__ = ()

    def _read_only(self, *_args, **_kwargs):
        raise TypeError("Way.source_tags is a snapshot of the source; write Way.tags instead")

    __setitem__ = __delitem__ = __ior__ = _read_only
    clear = pop = popitem = setdefault = update = _read_only

    def __reduce__(self):
        # pickle and copy rebuild through the constructor, not item by item.
        return (type(self), (dict(self),))


class SharedTags(dict[str, str]):
    """One way's tag changes for a variant extract (`write_extract`'s `way_tags`), as
    handed out by `TagSets`: read-only, because one object stands for every way whose
    changes are the same. Reads, equality and iteration are a plain dict's."""

    __slots__ = ()

    def _read_only(self, *_args, **_kwargs):
        raise TypeError("a way's extract tags are shared with other ways; build a new dict")

    __setitem__ = __delitem__ = __ior__ = _read_only
    clear = pop = popitem = setdefault = update = _read_only

    def __reduce__(self):
        # pickle and copy rebuild through the constructor, not item by item; pickle's
        # memo still writes one shared object once, and the reader gets one back.
        return (type(self), (dict(self),))


class TagSets:
    """Hands every way whose extract tag changes are the same, in the same order, one
    shared read-only dict (`SharedTags`), and every equal key or value one string.

    Nearly all of the millions of ways `run.inject_tags` maps per variant carry one of a
    few thousand combinations; shared, each is held once, and pickle's memo sends it to a
    writer once. Order is part of the key, so a way gets back exactly the pairs, in the
    order, it was built with, and the extract is unchanged
    (tests/test_extract_writer_equivalence.py)."""

    def __init__(self) -> None:
        self._sets: dict[tuple[tuple[str, str], ...], SharedTags] = {}
        self._strings: dict[str, str] = {}

    def __len__(self) -> int:
        return len(self._sets)

    def __call__(self, tags: dict[str, str]) -> SharedTags:
        key = tuple(tags.items())
        shared = self._sets.get(key)
        if shared is None:
            strings = self._strings
            key = tuple((strings.setdefault(k, k), strings.setdefault(v, v)) for k, v in key)
            shared = self._sets[key] = SharedTags(key)
        return shared


class WayTagTable:
    """A `way_tags` mapping for `write_extract`, packed for the trip to a writer process:
    the way ids sorted in one `array('q')`, beside an `array('I')` of indexes into the
    distinct tag dicts. A dict of millions of ways costs a hash slot and an int object
    for each, once pickled and once more unpickled in each writer; this is 12 bytes a
    way in both. `get` answers as the dict did (`bisect` over the ids)."""

    __slots__ = ("_ids", "_index", "_tags")

    def __init__(self, way_tags: Mapping[int, dict[str, str]]) -> None:
        tags: list[dict[str, str]] = []
        numbers: dict[int, int] = {}
        ids = array("q", sorted(way_tags))
        index = array("I")
        for way_id in ids:
            value = way_tags[way_id]
            number = numbers.get(id(value))
            if number is None:
                number = numbers[id(value)] = len(tags)
                tags.append(value)
            index.append(number)
        self._ids, self._index, self._tags = ids, index, tags

    def __len__(self) -> int:
        return len(self._ids)

    def get(self, way_id: int, default=None):
        ids = self._ids
        at = bisect_left(ids, way_id)
        if at < len(ids) and ids[at] == way_id:
            return self._tags[self._index[at]]
        return default

    def items(self):
        """(way id, tags) for every way, in way id order (the dict it replaced gave them in
        insertion order)."""
        tags, index = self._tags, self._index
        return ((way_id, tags[index[at]]) for at, way_id in enumerate(self._ids))

    def __getstate__(self):
        return self._ids, self._index, self._tags

    def __setstate__(self, state) -> None:
        self._ids, self._index, self._tags = state


@dataclass(slots=True)
class Way:
    """One way, with its tags and the coordinates of its nodes.

    `coordinates` is not parallel to `node_ids`. A clipped extract carries no
    location for nodes that fall outside it, so those nodes have no coordinate
    and the two lists differ in length on exactly the ways at the edge of the
    clip. `located` records which node each coordinate came from, so anything
    that needs to point back at the node list has an index that is right rather
    than one that happens to line up in the middle of the region.
    """

    osm_id: int
    tags: dict[str, str]
    node_ids: list[int]
    # (lon, lat) pairs; `read_ways` gives a `Line`, 16 bytes a point. Never changed in place,
    # nor is `located`: a new one is assigned (`beaches.apply_joins`).
    coordinates: Sequence[tuple[float, float]] = field(default_factory=list)
    # Index into node_ids for each entry in coordinates, in the same order. Ways whose nodes
    # all have a location share one list per length.
    located: Sequence[int] = field(default_factory=list)
    # What the source PBF carried, snapshotted at construction and never
    # written to again.
    #
    # `tags` is the working copy: the override stage rewrites access keys on
    # it, the jurisdiction stage annotates it, and the variants derive from it.
    # `write_extract` rebuilds each way's tags from the source file, so the
    # only tags that reach a variant extract are the ones `inject_tags` hands
    # it as a diff - and diffing the working copy against itself is how an
    # approved access override reached no extract at all: `apply_access` wrote
    # `bicycle=yes` onto `tags`, the variant returned those same tags, and the
    # comparison found nothing to change. Diffed against this snapshot it is a
    # change, which is what it is.
    #
    # Not settable by the caller and not part of equality: it is a snapshot of
    # `tags` as the way was built, which is the one thing it can honestly be.
    # Read-only (`SourceTags`): `read_ways` hands ways that arrived with the same
    # tags one shared snapshot.
    source_tags: SourceTags = field(
        init=False, repr=False, compare=False, default_factory=SourceTags
    )
    # When the way was last edited, from the extract's metadata (Geofabrik's
    # public extracts keep each object's timestamp). One time for the whole way,
    # not per tag; DC-PCI reads it to let an OSM `smoothness` newer than the
    # District's pavement survey stand (`routemaker.pavement.resolve`). None
    # where the file carries no timestamp.
    edited: datetime | None = field(default=None, repr=False, compare=False)

    def __post_init__(self) -> None:
        self.source_tags = SourceTags(self.tags)

    @property
    def name(self) -> str | None:
        return self.tags.get("name")

    def located_points(self) -> list[tuple[int, float, float]]:
        """(node-list index, lon, lat) for every node whose location is known."""
        if len(self.located) != len(self.coordinates):
            raise ValueError(
                f"way {self.osm_id} has {len(self.coordinates)} coordinates but "
                f"{len(self.located)} node indices; they are built together and "
                "must stay in step"
            )
        return [
            (index, lon, lat)
            for index, (lon, lat) in zip(self.located, self.coordinates, strict=True)
        ]


def _edited(w) -> datetime | None:
    """The way's last-edit time, or None where the file has none (osmium gives
    the epoch for a missing timestamp)."""
    try:
        stamp = w.timestamp
    except Exception:  # noqa: BLE001 - metadata is optional in a PBF
        return None
    if stamp is None or stamp.timestamp() <= 0:
        return None
    return stamp if stamp.tzinfo else stamp.replace(tzinfo=UTC)


class WayCollector(osmium.SimpleHandler):
    """Collects ways and the node locations they reference.

    Two passes rather than one: a PBF stores nodes before ways, but a way's
    node locations are only needed for ways that survive filtering, and holding
    every node in the extract costs more memory than the rebuild container has.
    So the first pass records which nodes are wanted and the second fills them.
    """

    def __init__(
        self, keep: Callable[[dict[str, str]], bool] | None = None, located: bool = False
    ) -> None:
        super().__init__()
        self.ways: list[Way] = []
        self.wanted_nodes: set[int] = set()
        self._keep = keep or (lambda tags: "highway" in tags)
        # Named places mapped as a closed way (`pipeline.offline_places`): name, kind, the
        # first node and its location, None until the node pass has it.
        self.area_places: list[tuple[str, str, int, tuple[float, float] | None]] = []
        # `located`: the one-pass read (`read_ways` with riders), where osmium's node index
        # hands each way its nodes' locations, so the coordinates are taken here and no
        # node pass or `wanted_nodes` is needed.
        self._located = located
        # `located` where every node has a location, by the way's node count (`_indexes`).
        self._whole: dict[int, list[int]] = {}
        # The one-pass read's kept ways' nodes the index had no location for (a node the
        # file lacks, or one after the way in the file), logged once the pass ends.
        self.unlocated = 0
        # Every kept way is held for the whole of prep, so equal values are stored once
        # (memory lens, 2026-12-10): one object per distinct tag key and value, one
        # `source_tags` snapshot per distinct tag set (`SourceTags` is read-only, so
        # sharing it is safe), and one object per distinct edit time. All are immutable
        # and compare equal to what they replace. These tables are local to one read and
        # are freed with the collector; `sys.intern` is not used because on Python 3.12
        # (the pipeline image) interned strings are never freed, and a long-lived worker
        # would keep every street name of every build.
        self._strings: dict[str, str] = {}
        self._snapshots: dict[tuple[tuple[str, str], ...], SourceTags] = {}
        # Keyed with the zone too: equal instants in two zones compare equal, but are
        # not the same value to a reader of `.isoformat()`.
        self._stamps: dict[tuple[datetime, object], datetime] = {}

    def way(self, w) -> None:  # noqa: N802 - osmium's callback name
        tags = {tag.k: tag.v for tag in w.tags}
        if not self._keep(tags):
            kind = (
                place_kind(tags)
                if "name" in tags and len(w.nodes) > 3 and w.nodes[0].ref == w.nodes[-1].ref
                else None
            )
            if kind is not None:
                first = w.nodes[0].ref
                at = self._point(w.nodes[0]) if self._located else None
                self.area_places.append((tags["name"], kind, first, at))
                if not self._located:
                    self.wanted_nodes.add(first)
            return
        node_ids = [n.ref for n in w.nodes]
        if not self._located:
            self.wanted_nodes.update(node_ids)
        strings = self._strings
        tags = {strings.setdefault(k, k): strings.setdefault(v, v) for k, v in tags.items()}
        edited = _edited(w)
        if edited is not None:
            edited = self._stamps.setdefault((edited, edited.tzinfo), edited)
        way = Way(osm_id=w.id, tags=tags, node_ids=node_ids, edited=edited)
        way.source_tags = self._snapshots.setdefault(tuple(tags.items()), way.source_tags)
        if self._located:
            # What the two-pass read attaches after its node pass: the nodes the file has a
            # location for, with their indices into `node_ids`.
            located: list[int] = []
            coordinates: list[tuple[float, float]] = []
            for index, n in enumerate(w.nodes):
                point = self._point(n)
                if point is not None:
                    located.append(index)
                    coordinates.append(point)
                else:
                    self.unlocated += 1
            way.located = self._indexes(located, len(node_ids))
            way.coordinates = Line(coordinates)
        self.ways.append(way)

    def _indexes(self, located: list[int], nodes: int) -> list[int]:
        """`located`, or the one list ways of `nodes` nodes share where all have a location."""
        return self._whole.setdefault(nodes, located) if len(located) == nodes else located

    def _point(self, n) -> tuple[float, float] | None:
        """A way node's (lon, lat) from osmium's node index, None where the file has no
        such node (a clipped extract's edge). Not kept: a table of every node's pair, freed
        after the read, left holes the ways hold open (~900 bytes a way, 2026-12-24)."""
        location = n.location
        if not location.valid():
            return None
        return location.lon, location.lat


class NodeLocator(osmium.SimpleHandler):
    """Second pass: the coordinates of the nodes the first pass asked for, and which of
    them are tagged `button_operated=yes` (`pipeline.signals.button_ways`)."""

    def __init__(self, wanted: set[int], places: bool = False) -> None:
        super().__init__()
        self._wanted = wanted
        self.locations: dict[int, tuple[float, float]] = {}
        self.buttons: set[int] = set()
        self.closed_gates: set[int] = set()
        # Named places mapped as a node (`pipeline.offline_places`), where asked for.
        self._places = places
        self.places: list[OfflinePlace] = []

    def node(self, n) -> None:  # noqa: N802 - osmium's callback name
        if self._places and "name" in n.tags:
            kind = place_kind({t.k: t.v for t in n.tags})
            if kind is not None:
                self.places.append(
                    OfflinePlace(n.tags["name"], kind, n.location.lon, n.location.lat)
                )
        if n.id in self._wanted:
            self.locations[n.id] = (n.location.lon, n.location.lat)
            if n.tags.get("button_operated") == "yes":
                self.buttons.add(n.id)
            if "barrier" in n.tags and gated.is_closed_gate({t.k: t.v for t in n.tags}):
                self.closed_gates.add(n.id)


class NodeTags(osmium.SimpleHandler):
    """The one-pass read's tagged nodes (`read_ways` with riders): the named places, and the
    `button_operated=yes` nodes and closed gates, of which `read_ways` keeps the ones on a
    kept way, as `NodeLocator` keeps only the nodes the first pass asked for. osmium lets
    through only the nodes with one of `KEYS` (or a rider's key), so Python sees a few
    nodes in a hundred rather than every one; each test below is `NodeLocator`'s own."""

    KEYS = ("name", "button_operated", "barrier")

    def __init__(self, places: bool = False) -> None:
        super().__init__()
        self.buttons: set[int] = set()
        self.closed_gates: set[int] = set()
        self._places = places
        self.places: list[OfflinePlace] = []

    def node(self, n) -> None:  # noqa: N802 - osmium's callback name
        if self._places and "name" in n.tags:
            kind = place_kind({t.k: t.v for t in n.tags})
            if kind is not None:
                self.places.append(
                    OfflinePlace(n.tags["name"], kind, n.location.lon, n.location.lat)
                )
        if n.tags.get("button_operated") == "yes":
            self.buttons.add(n.id)
        if "barrier" in n.tags and gated.is_closed_gate({t.k: t.v for t in n.tags}):
            self.closed_gates.add(n.id)


@dataclass
class Riders:
    """Other readers of the extract that take `read_ways`' pass instead of a pass of their
    own (build-speed fix 10, 2026-12-10: the rebuild read the extract about 15 times).

    `handlers` see every object, in file order, as their own `apply_file` would give it
    them; a way comes with its nodes' locations (osmium's node index, the one
    `apply_file(locations=True)` builds), which a reader that does not ask for them never
    reads. `way_handlers` see only the ways with at least one of `way_keys`, and
    `node_handlers` only the nodes with one of `node_keys` or `NodeTags.KEYS`: osmium drops
    the rest before Python is called. So a way or node handler must find nothing in an
    object without one of its own keys, and must test its own tags on what it is given,
    since it also sees the objects let through for the others.

    Every handler sees the objects it would see on its own pass, in the same order, so it
    gives the same answer (tests/test_shared_read.py compares each one against its own
    pass).

    The handlers are one chain (`osmium.apply(reader, *chain)`), and in pyosmium 4
    (checked on 4.3.1) a callback that returns `True`, the bool itself, ends the object's
    way down the chain: no handler after it sees it. That is how the tag filters drop what
    they reject. Any other return value, `None` or a truthy `1` or `"yes"` alike, is
    ignored, for a `SimpleHandler` subclass and a plain object both. So every handler here
    returns None from its callbacks, and one that returned `True` would hide the object
    from every rider after it (tests/test_shared_read.py pins this behavior).
    `WayCollector` comes before the riders and its `way` returns None."""

    handlers: Sequence = ()
    way_keys: tuple[str, ...] = ()
    way_handlers: Sequence = ()
    node_keys: tuple[str, ...] = ()
    node_handlers: Sequence = ()


# What the file's header says of an extract sorted as the one-pass read needs: every node
# before every way. `osmium extract`, `osmium sort` and `osmium cat` of a sorted file write
# it; `osmium merge` and a writer that does not set it do not.
SORTED = "Type_then_ID"


def sorted_for_one_pass(path) -> bool:
    """Whether the extract's header says its nodes come before its ways (`SORTED`)."""
    with osmium.io.Reader(str(path), osmium.osm.NOTHING) as reader:
        return reader.header().get("sorting") == SORTED


def _rider_chain(riders: Riders, idx: str, collector=None, tagged=None) -> tuple[list, int]:
    """The handlers of the pass the riders take, and the entities it reads: osmium's node
    index first, then (in the one-pass read) the way collector, the riders that see
    everything, the way filter and the way riders, the node filter, the tagged-node reader
    and the node riders."""
    if riders.way_handlers and not riders.way_keys:
        raise ValueError("way handlers ride along only behind the keys they read")
    if any(hasattr(h, "area") for h in (*riders.handlers, *riders.way_handlers)):
        raise ValueError("an area reader needs osmium's area assembly, which this pass has not")
    locations = osmium.NodeLocationsForWays(osmium.index.create_map(idx))
    locations.ignore_errors()
    chain: list = [locations]
    if collector is not None:
        chain.append(collector)
    chain += riders.handlers
    if riders.way_handlers:
        ways_filter = osmium.filter.KeyFilter(*riders.way_keys)
        ways_filter.enable_for(osmium.osm.WAY)
        chain += [ways_filter, *riders.way_handlers]
    # Last in the chain: a filter drops what it rejects for every handler after it. The way
    # filter is enabled for ways alone, so every node passes it.
    node_keys = (*NodeTags.KEYS, *riders.node_keys) if tagged is not None else riders.node_keys
    if tagged is not None or riders.node_handlers:
        nodes_filter = osmium.filter.KeyFilter(*node_keys)
        nodes_filter.enable_for(osmium.osm.NODE)
        chain.append(nodes_filter)
        if tagged is not None:
            chain.append(tagged)
        chain += riders.node_handlers
    entities = osmium.osm.NODE | osmium.osm.WAY
    if any(hasattr(handler, "relation") for handler in riders.handlers):
        entities |= osmium.osm.RELATION
    return chain, entities


def _read_in_one_pass(path, keep, button_nodes, closed_gates, places, riders: Riders) -> list[Way]:
    """`read_ways` with riders: one pass, the node locations from osmium's index.

    Needs an extract whose nodes come before its ways, which is OSM's own order and that of
    every file osmium-tool's `extract` writes (the rebuild's clipped extract is one); a
    node after the way that uses it would leave that way without its location. So the
    file's header must say so (`SORTED`); where it does not, the ways are read in two
    passes, as without riders, and the riders in a pass of their own (the review of
    #1613, 2026-12-10)."""
    with node_index.beside(path) as idx:
        return _read_in_one_pass_with(path, keep, button_nodes, closed_gates, places, riders, idx)


def _read_in_one_pass_with(path, keep, button_nodes, closed_gates, places, riders, idx):
    if not sorted_for_one_pass(path):
        chain, entities = _rider_chain(riders, idx)
        logger.warning(
            "%s does not say its nodes come before its ways (no sorting=%s in its header): "
            "the ways read in two passes and the other readers in a third",
            path,
            SORTED,
        )
        ways = _read_in_two_passes(path, keep, button_nodes, closed_gates, places)
        with osmium.io.Reader(str(path), entities) as reader:
            osmium.apply(reader, *chain)
        del chain
        return ways
    collector = WayCollector(keep, located=True)
    tagged = NodeTags(places=places is not None)
    chain, entities = _rider_chain(riders, idx, collector, tagged)
    with osmium.io.Reader(str(path), entities) as reader:
        osmium.apply(reader, *chain)
    # The index (its file) is let go here, before `node_index.beside` removes it.
    del chain
    if collector.unlocated:
        # On an `osmium extract -s smart` clip every kept way is complete, so this is 0;
        # more says the file is not what the rebuild expects.
        logger.warning(
            "%s: %d node(s) of the kept ways have no location in the file",
            path,
            collector.unlocated,
        )
    else:
        logger.info("%s: every node of the kept ways located in one pass", path)

    if places is not None:
        places.extend(tagged.places)
        for name, kind, _first, at in collector.area_places:
            if at is not None:
                places.append(OfflinePlace(name, kind, at[0], at[1]))
    # The two-pass read keeps only the tagged nodes the first pass asked for: a kept way's,
    # or a place's first node.
    candidates = tagged.buttons | tagged.closed_gates
    if candidates and (button_nodes is not None or closed_gates is not None):
        asked: set[int] = set()
        for way in collector.ways:
            asked.update(candidates.intersection(way.node_ids))
        asked.update(first for _name, _kind, first, _at in collector.area_places)
        if button_nodes is not None:
            button_nodes.update(tagged.buttons & asked)
        if closed_gates is not None:
            closed_gates.update(tagged.closed_gates & asked)
    return collector.ways


@stage_timing.step
def read_ways(
    path: str | Path,
    keep: Callable[[dict[str, str]], bool] | None = None,
    button_nodes: set[int] | None = None,
    closed_gates: set[int] | None = None,
    places: list[OfflinePlace] | None = None,
    riders: Riders | None = None,
) -> list[Way]:
    """Every way the filter keeps, with its node coordinates attached. `button_nodes`, where
    given, gains the ways' nodes tagged `button_operated=yes`, read in the same node pass
    (the beg buttons, `pipeline.signals.button_ways`; the owner, 2026-11-08).

    With `riders` (`Riders`), in one pass with osmium's node index, and the riders read in
    the same pass; without, in two (the ways, then the nodes they use), which needs no
    index and no particular order in the file."""
    if riders is not None:
        return _read_in_one_pass(path, keep, button_nodes, closed_gates, places, riders)
    return _read_in_two_passes(path, keep, button_nodes, closed_gates, places)


def _read_in_two_passes(path, keep, button_nodes, closed_gates, places) -> list[Way]:
    """`read_ways` without riders: the ways, then the nodes they use."""
    collector = WayCollector(keep)
    collector.apply_file(str(path))

    locator = NodeLocator(collector.wanted_nodes, places=places is not None)
    locator.apply_file(str(path))
    if places is not None:
        # The named places a phone searches with no signal (`pipeline.offline_places`): nodes, then
        # closed ways at their first node.
        places.extend(locator.places)
        for name, kind, first, _ in collector.area_places:
            at = locator.locations.get(first)
            if at is not None:
                places.append(OfflinePlace(name, kind, at[0], at[1]))
    if button_nodes is not None:
        button_nodes.update(locator.buttons)
    if closed_gates is not None:
        # The gate nodes closed to the public (`routemaker.gated`).
        closed_gates.update(locator.closed_gates)

    for way in collector.ways:
        located = [
            (index, locator.locations[node_id])
            for index, node_id in enumerate(way.node_ids)
            if node_id in locator.locations
        ]
        way.located = collector._indexes([index for index, _ in located], len(way.node_ids))
        way.coordinates = Line(point for _, point in located)
    return collector.ways


def derived_tags(values: dict[str, object]) -> dict[str, str]:
    """Namespace derived values so they cannot collide with a real OSM key."""
    out = {}
    for key, value in values.items():
        if value is None:
            continue
        if isinstance(value, bool):
            value = "yes" if value else "no"
        out[f"{DERIVED_PREFIX}{key}"] = str(value)
    return out


def highest_node_id(source: str | Path) -> int:
    """The highest node id in an extract, 0 where it has no nodes.

    `write_extract` refuses a minted node id that is not above it. The variant
    extracts are all written from one source, so `inject_tags` reads this once
    and hands it to every write rather than each write finding it again.

    Read by osmium-tool's `osmium fileinfo -e`, which the pipeline image installs,
    in its own C++; where the binary is missing (a laptop without osmium-tool) by a
    pass over the nodes in Python, which gives the same number
    (tests/test_extract_writer_equivalence.py checks the two agree)."""
    binary = shutil.which("osmium")
    if binary is None:
        return _highest_node_id_in_python(source)
    # `subprocess.run(capture_output=True, text=True, check=True)`, recorded in the
    # stage timings like every other binary the rebuild runs.
    result = stage_timing.run([binary, "fileinfo", "-e", "-g", "data.maxid.nodes", str(source)])
    return int(result.stdout.strip())


def _highest_node_id_in_python(source: str | Path) -> int:
    """`highest_node_id` without osmium-tool: every node through a Python callback."""

    class Highest(osmium.SimpleHandler):
        def __init__(self) -> None:
            super().__init__()
            self.value = 0

        def node(self, n) -> None:  # noqa: N802 - osmium's callback name
            if n.id > self.value:
                self.value = n.id

    highest = Highest()
    highest.apply_file(str(source))
    return highest.value


@stage_timing.step
def write_extract(
    source: str | Path,
    destination: str | Path,
    way_tags: Mapping[int, dict[str, str]] | WayTagTable,
    new_nodes: list[tuple[int, float, float, dict[str, str]]],
    way_node_ids: dict[int, list[int]],
    drop_ways: set[int] | None = None,
    node_tags: dict[int, dict[str, str]] | None = None,
    new_relations: Sequence[tuple[int, list[tuple[str, int, str]], dict[str, str]]] = (),
    highest_source_node_id: int | None = None,
) -> None:
    """Write a new extract with derived tags, inserted nodes, and ways dropped.

    `way_tags` is read only through `.get`: a dict, or the same mapping packed as a
    `WayTagTable`, writes the same file.

    `node_tags` adds derived tags to source nodes by id (`pipeline.signals`'
    `rm:crossing_signal`), merged over the node's own; its ids and location are
    untouched.

    `new_relations` are (id, members as (type "n"/"w", ref, role), tags), the
    no-U-turn restrictions at medians' ends (`routemaker.divided.median_uturns`),
    written after every source relation: their ids come from
    SYNTHETIC_RELATION_ID_FLOOR up, above every relation id OSM has issued, and
    the file stays sorted only while that holds, as for the minted nodes.

    Way ids are never minted or altered here, which is what keeps the segment
    key, the trace join and anchor reconciliation pointing at the same things
    across rebuilds. Only tags and node lists change.

    The minted nodes are written after every source node and before the first
    way, which is the only position that produces a file valhalla_build_tiles
    will read. An OSM file is ordered nodes, then ways, then relations, and
    within a block by ascending id; the parser rejects anything else outright
    with "Detected unsorted input data" rather than sorting it. Writing them up
    front, as the first version did, put ids above every source id at the head of
    the node block.

    A source node with no tags to add never reaches Python: an id filter hands
    it straight to the writer, in pyosmium's C++, in file order. That is nearly
    every object in an extract, and the per-node Python call was most of this
    function's time, eight times over (one write per graph variant). The file
    written is the same, byte for byte, as the one the per-node callback wrote
    (tests/test_extract_writer_equivalence.py keeps that writer as the reference
    and compares SHA-256). `highest_source_node_id` is `highest_node_id(source)`, read once
    by the caller for all the variants; left out, it is read here, and only when
    there are nodes to mint.
    """
    drop_ways = drop_ways or set()
    node_tags = node_tags or {}
    # osmium refuses to open an existing file for writing, and the variant
    # extracts are rewritten in the same work directory every week: the second
    # rebuild on a real box failed here, at INJECT_TAGS, on last week's file.
    # The source extracts the plan retains for rollback are the inputs, not
    # these; these are scratch.
    Path(destination).unlink(missing_ok=True)
    minted_nodes = sorted(new_nodes)
    if minted_nodes:
        if highest_source_node_id is None:
            highest_source_node_id = highest_node_id(source)
        node_id = minted_nodes[0][0]
        if node_id <= highest_source_node_id:
            # Appending only keeps the block sorted while the reserved range
            # stays above every id OSM has issued. If that ever stops being true
            # the extract is silently unsorted, and the tile build fails a stage
            # later with a message that says nothing about node ids.
            raise ValueError(
                f"minted node {node_id} is not above the highest source node id "
                f"{highest_source_node_id}; the reserved range has been "
                "overtaken and borders.SYNTHETIC_NODE_ID_FLOOR needs raising"
            )
    writer = osmium.SimpleWriter(str(destination))
    try:
        flushed = False

        def flush_new_nodes() -> None:
            """Append the minted nodes to the end of the node block."""
            nonlocal flushed
            if flushed:
                return
            flushed = True
            for node_id, lon, lat, tags in minted_nodes:
                writer.add_node(
                    osmium.osm.mutable.Node(id=node_id, location=(lon, lat), tags=tags, version=1)
                )

        # Only the nodes with tags to add pass the filter and come to the loop;
        # every other node goes to the writer as it is read. Ways and relations
        # all come to the loop (the filter is for nodes alone).
        tagged = osmium.filter.IdFilter([node for node, extra in node_tags.items() if extra])
        processor = (
            osmium.FileProcessor(str(source))
            .with_filter(tagged.enable_for(osmium.osm.NODE))
            .handler_for_filtered(writer)
        )
        highest_source_relation_id = 0
        for obj in processor:
            if obj.is_way():
                flush_new_nodes()
                if obj.id in drop_ways:
                    continue
                # A way's tags and node list are handed to the writer as
                # pyosmium's own lists where nothing changes them, rather
                # than copied into Python ones first: the same tags in the same
                # order, the same node ids, at a third of the cost. OSM allows a
                # key once per object, so the source's tag list and a dict made
                # from it hold the same pairs.
                extra = way_tags.get(obj.id)
                if extra:
                    tags = {tag.k: tag.v for tag in obj.tags}
                    tags.update(extra)
                else:
                    tags = obj.tags
                nodes = way_node_ids.get(obj.id) or obj.nodes
                writer.add_way(
                    osmium.osm.mutable.Way(id=obj.id, nodes=nodes, tags=tags, version=obj.version)
                )
            elif obj.is_node():
                tags = {tag.k: tag.v for tag in obj.tags}
                tags.update(node_tags[obj.id])
                writer.add_node(obj.replace(tags=tags))
            elif obj.is_relation():
                flush_new_nodes()
                highest_source_relation_id = max(highest_source_relation_id, obj.id)
                writer.add_relation(obj)
        # An extract with no ways and no relations never reaches either flush
        # point. Unreachable for a real region and cheap to be right about.
        flush_new_nodes()
        for relation_id, members, tags in sorted(new_relations):
            if relation_id <= highest_source_relation_id:
                raise ValueError(
                    f"minted relation {relation_id} is not above the highest source relation "
                    f"id {highest_source_relation_id}; SYNTHETIC_RELATION_ID_FLOOR "
                    "needs raising"
                )
            writer.add_relation(
                osmium.osm.mutable.Relation(id=relation_id, members=members, tags=tags, version=1)
            )
    finally:
        close_writer(writer)


def _write_pickled(blob: bytes) -> None:
    """`write_extract` in an `ExtractWriters` process, from its pickled arguments."""
    args, kwargs = pickle.loads(blob)
    write_extract(*args, **kwargs)


class ExtractWriters:
    """Runs `write_extract` calls up to `workers` at a time, each in its own process.

    The eight variant extracts are written from one source and share nothing, so
    they can be written side by side on a box's idle cores. Each write runs in a
    fresh process: spawned, not forked, so a child never keeps the parent's whole
    heap alive under copy-on-write while the parent goes on working out the next
    variant's tags, and each pool process runs one write and exits
    (`max_tasks_per_child=1`), so no write inherits another's leftover memory. At
    most `workers` writes are pending at once, so the parent never holds more than
    that many variants' arguments besides the one it is working out, and `submit`
    waits for a slot before taking another.

    `workers` of 1 writes in this process, one call at a time, as before. The
    file each call writes does not depend on the number: a call reads only its
    own arguments and the source.

    `deadline` is the rebuild's (a `clock` instant, as `RebuildContext.deadline`):
    waiting for a write ends there with `RebuildTimedOut` and the writers are
    stopped. A write in this process (`workers` of 1) is not cut short, as before.

    Used as a context manager; leaving the block waits for every write and
    raises the first one's error, in the order they were submitted.
    """

    def __init__(
        self,
        workers: int,
        deadline: float | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if workers < 1:
            raise ValueError(f"extract writers must be at least 1, not {workers}")
        self._workers = workers
        self._deadline = deadline
        self._clock = clock
        self._pool = None
        self._pending: list = []

    def __enter__(self) -> ExtractWriters:
        if self._workers > 1:
            import multiprocessing
            from concurrent.futures import ProcessPoolExecutor

            self._pool = ProcessPoolExecutor(
                max_workers=self._workers,
                mp_context=multiprocessing.get_context("spawn"),
                max_tasks_per_child=1,
            )
        return self

    def _remaining(self) -> float | None:
        """Seconds left before the deadline, None with no deadline."""
        if self._deadline is None:
            return None
        remaining = self._deadline - self._clock()
        if remaining <= 0:
            self._timed_out()
        return remaining

    def _timed_out(self) -> None:
        from .rebuild import RebuildTimedOut

        raise RebuildTimedOut("the rebuild's time ran out while variant extracts were written")

    def _result(self, future, timeout: float | None = None) -> None:
        """A write's outcome, with a broken pool explained."""
        from concurrent.futures.process import BrokenProcessPool

        try:
            future.result(timeout=timeout)
        except BrokenProcessPool as error:
            # A writer died without raising: most likely the out-of-memory killer.
            raise RuntimeError(
                "a variant extract writer process died before finishing (most likely "
                "out of memory); set REBUILD_EXTRACT_WRITERS=1 to write them one at a "
                "time in the rebuild's own process (docs/OPERATIONS.md, 'Variant "
                "extract writers')"
            ) from error

    def submit(self, *args, **kwargs) -> None:
        if self._pool is None:
            write_extract(*args, **kwargs)
            return
        from concurrent.futures import FIRST_COMPLETED, wait

        while sum(1 for future in self._pending if not future.done()) >= self._workers:
            done, _ = wait(self._pending, timeout=self._remaining(), return_when=FIRST_COMPLETED)
            if not done:
                self._timed_out()
        # A write that has already failed fails the stage now, not after the rest.
        for future in self._pending:
            if future.done():
                self._result(future)
        # Pickled here, so that arguments that cannot be sent fail in this process, at
        # this call, rather than in the pool's feeder thread.
        blob = pickle.dumps((args, kwargs), protocol=pickle.HIGHEST_PROTOCOL)
        self._pending.append(self._pool.submit(_write_pickled, blob))

    def __exit__(self, kind, error, trace) -> None:
        if self._pool is None:
            return
        from concurrent.futures import TimeoutError as FutureTimeout

        finished = False
        try:
            if error is None:
                for future in self._pending:
                    try:
                        wait_for = None if future.done() else self._remaining()
                        self._result(future, timeout=wait_for)
                    except FutureTimeout:
                        self._timed_out()
            finished = True
        finally:
            if not finished or error is not None:
                # Leaving early (a failure or the deadline): stop the writes still
                # running rather than wait for files nothing will read.
                for process in list((getattr(self._pool, "_processes", None) or {}).values()):
                    process.terminate()
            self._pool.shutdown(wait=True, cancel_futures=True)


def iter_segments(
    way: Way, max_points: int = 64
) -> Iterator[tuple[int, Sequence[tuple[float, float]]]]:
    """Split a way's geometry into segment-sized pieces with their ordinals.

    The segment key is (way id, ordinal), so the ordinal has to be a function of
    position within the way and nothing else: anything that depended on the
    clip polygon or on neighbouring data would renumber segments week to week
    and orphan every anchor attached to them.
    """
    coordinates = way.coordinates
    if len(coordinates) < 2:
        return
    for ordinal, start in enumerate(range(0, len(coordinates) - 1, max_points - 1)):
        piece = coordinates[start : start + max_points]
        if len(piece) >= 2:
            yield ordinal, piece
