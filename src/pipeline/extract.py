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

from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

import osmium

from routemaker import gated

from . import stage_timing
from .offline_places import OfflinePlace, place_kind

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
    coordinates: list[tuple[float, float]] = field(default_factory=list)
    # Index into node_ids for each entry in coordinates, in the same order.
    located: list[int] = field(default_factory=list)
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

    def __init__(self, keep: Callable[[dict[str, str]], bool] | None = None) -> None:
        super().__init__()
        self.ways: list[Way] = []
        self.wanted_nodes: set[int] = set()
        self._keep = keep or (lambda tags: "highway" in tags)
        # Named places mapped as a closed way (`pipeline.offline_places`): name, kind and the
        # first node, placed once the node pass has its location.
        self.area_places: list[tuple[str, str, int]] = []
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
                self.area_places.append((tags["name"], kind, first))
                self.wanted_nodes.add(first)
            return
        node_ids = [n.ref for n in w.nodes]
        self.wanted_nodes.update(node_ids)
        strings = self._strings
        tags = {strings.setdefault(k, k): strings.setdefault(v, v) for k, v in tags.items()}
        edited = _edited(w)
        if edited is not None:
            edited = self._stamps.setdefault((edited, edited.tzinfo), edited)
        way = Way(osm_id=w.id, tags=tags, node_ids=node_ids, edited=edited)
        way.source_tags = self._snapshots.setdefault(tuple(tags.items()), way.source_tags)
        self.ways.append(way)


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


@stage_timing.step
def read_ways(
    path: str | Path,
    keep: Callable[[dict[str, str]], bool] | None = None,
    button_nodes: set[int] | None = None,
    closed_gates: set[int] | None = None,
    places: list[OfflinePlace] | None = None,
) -> list[Way]:
    """Every way the filter keeps, with its node coordinates attached. `button_nodes`, where
    given, gains the ways' nodes tagged `button_operated=yes`, read in the same node pass
    (the beg buttons, `pipeline.signals.button_ways`; the owner, 2026-11-08)."""
    collector = WayCollector(keep)
    collector.apply_file(str(path))

    locator = NodeLocator(collector.wanted_nodes, places=places is not None)
    locator.apply_file(str(path))
    if places is not None:
        # The named places a phone searches with no signal (`pipeline.offline_places`): nodes, then
        # closed ways at their first node.
        places.extend(locator.places)
        for name, kind, first in collector.area_places:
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
        way.located = [index for index, _ in located]
        way.coordinates = [point for _, point in located]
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


@stage_timing.step
def write_extract(
    source: str | Path,
    destination: str | Path,
    way_tags: dict[int, dict[str, str]],
    new_nodes: list[tuple[int, float, float, dict[str, str]]],
    way_node_ids: dict[int, list[int]],
    drop_ways: set[int] | None = None,
    node_tags: dict[int, dict[str, str]] | None = None,
    new_relations: Sequence[tuple[int, list[tuple[str, int, str]], dict[str, str]]] = (),
) -> None:
    """Write a new extract with derived tags, inserted nodes, and ways dropped.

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
    """
    drop_ways = drop_ways or set()
    node_tags = node_tags or {}
    # osmium refuses to open an existing file for writing, and the variant
    # extracts are rewritten in the same work directory every week: the second
    # rebuild on a real box failed here, at INJECT_TAGS, on last week's file.
    # The source extracts the plan retains for rollback are the inputs, not
    # these; these are scratch.
    Path(destination).unlink(missing_ok=True)
    writer = osmium.SimpleWriter(str(destination))
    try:

        class Copier(osmium.SimpleHandler):
            def __init__(self) -> None:
                super().__init__()
                self.flushed = False
                self.highest_source_node_id = 0
                self.highest_source_relation_id = 0

            def flush_new_nodes(self) -> None:
                """Append the minted nodes to the end of the node block."""
                if self.flushed:
                    return
                self.flushed = True
                for node_id, lon, lat, tags in sorted(new_nodes):
                    if node_id <= self.highest_source_node_id:
                        # Appending only keeps the block sorted while the
                        # reserved range stays above every id OSM has issued. If
                        # that ever stops being true the extract is silently
                        # unsorted, and the tile build fails a stage later with a
                        # message that says nothing about node ids.
                        raise ValueError(
                            f"minted node {node_id} is not above the highest source node id "
                            f"{self.highest_source_node_id}; the reserved range has been "
                            "overtaken and borders.SYNTHETIC_NODE_ID_FLOOR needs raising"
                        )
                    writer.add_node(
                        osmium.osm.mutable.Node(
                            id=node_id, location=(lon, lat), tags=tags, version=1
                        )
                    )

            def node(self, n) -> None:  # noqa: N802
                self.highest_source_node_id = max(self.highest_source_node_id, n.id)
                extra = node_tags.get(n.id)
                if extra:
                    tags = {tag.k: tag.v for tag in n.tags}
                    tags.update(extra)
                    writer.add_node(n.replace(tags=tags))
                else:
                    writer.add_node(n)

            def way(self, w) -> None:  # noqa: N802
                self.flush_new_nodes()
                if w.id in drop_ways:
                    return
                tags = {tag.k: tag.v for tag in w.tags}
                tags.update(way_tags.get(w.id, {}))
                nodes = way_node_ids.get(w.id) or [n.ref for n in w.nodes]
                writer.add_way(
                    osmium.osm.mutable.Way(id=w.id, nodes=nodes, tags=tags, version=w.version)
                )

            def relation(self, r) -> None:  # noqa: N802
                self.flush_new_nodes()
                self.highest_source_relation_id = max(self.highest_source_relation_id, r.id)
                writer.add_relation(r)

        copier = Copier()
        copier.apply_file(str(source))
        # An extract with no ways and no relations never reaches either flush
        # point. Unreachable for a real region and cheap to be right about.
        copier.flush_new_nodes()
        for relation_id, members, tags in sorted(new_relations):
            if relation_id <= copier.highest_source_relation_id:
                raise ValueError(
                    f"minted relation {relation_id} is not above the highest source relation "
                    f"id {copier.highest_source_relation_id}; SYNTHETIC_RELATION_ID_FLOOR "
                    "needs raising"
                )
            writer.add_relation(
                osmium.osm.mutable.Relation(id=relation_id, members=members, tags=tags, version=1)
            )
    finally:
        close_writer(writer)


def iter_segments(
    way: Way, max_points: int = 64
) -> Iterator[tuple[int, list[tuple[float, float]]]]:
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
