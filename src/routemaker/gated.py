"""Streets behind a closed gate (the owner, 2026-11-25, of Southwest Florida: "There's also a
lot of roads that are in housing complexes only open to people who are residents or
guests").

OSM often tags only the entrance of a gated community: a gate node closed to the public
(`barrier=gate` or `lift_gate` with `access=private`, ...) or the entrance drive itself
(`access=private`), with the streets behind it
left untagged, so the router reads them as public and rides through. Here the streets are
read as the gate says: a group of streets that reaches the rest of the street network
only through closed gates is closed too. The owner, 2026-11-26: "Have them closed, like
with restricted areas in dc, but with a different color." So they close to bicycles on
every graph (`rm:no_bicycle=gated`, `pipeline.trail_closures`) and leave the stress map,
as a military base's roads do; the map shades the community in its own colour, and a
trip point inside one is routed to its gate (`scripts/build_restricted_sites.py`, kind
`gated`). An owner's override with a bicycle key reopens a street.

What counts as reaching the network: a through road (tertiary or above, or an
unclassified road) in the group. A gate closes only what it shuts off from that network:
a group of streets is gated when a closed gate or private entrance drive stands between
it and a group that holds a through road. A private driveway off a street group whose
own link to a through road is missing (cut at the map's edge, or along a track) shuts
nothing off, so the group is left open (2026-11-28: such driveways had closed public
streets such as Cods Point Rd). The cost: a real gated community whose public
neighbourhood reaches a through road only along a track or past the map's edge is left
open too. A public neighbourhood always holds a through road, or is joined to
one by a street with no gate; a gated community's own streets are residential and service
roads. A street OSM tags itself (any `access`, or a bicycle tag) keeps its own tags, and
paths and footways are not streets here: a footpath out of the community does not open
its streets.

A community's own paths are private like its streets (`private_paths`; the owner,
2026-11-26: "There are also several bike trails on places that are in private complexes,
such as near bonita bay boulevard"): a path tagged `access=private` (or `residents`),
whatever its bicycle tag but `permissive` (Bonita Bay's are `access=private` +
`bicycle=designated`: the residents' bike paths), and an untagged path whose network of
paths meets streets only where they are private or behind a gate. Both close as the
streets do, and an override's bicycle key reopens one.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence

GATE_BARRIERS = frozenset({"gate", "lift_gate", "swing_gate", "sliding_gate", "entrance"})
CLOSED_VALUES = frozenset({"private", "no", "residents", "permit"})
# The keys a gate is closed by: the general one and the motor keys a community gate is
# usually tagged with.
GATE_KEYS = ("access", "motor_vehicle", "motorcar", "vehicle")
STREETS = frozenset({"residential", "service", "living_street", "unclassified", "road"})
THROUGH = frozenset(
    {
        "motorway",
        "motorway_link",
        "trunk",
        "trunk_link",
        "primary",
        "primary_link",
        "secondary",
        "secondary_link",
        "tertiary",
        "tertiary_link",
        "unclassified",
    }
)
# The paths `private_paths` reads, and the access values that make one private.
PATHS = frozenset({"path", "footway", "cycleway", "bridleway", "pedestrian"})
PRIVATE_PATH_ACCESS = frozenset({"private", "residents"})
# The `rm:no_bicycle` reason of a street behind a closed gate.
NO_BICYCLE = "gated"


def is_closed_gate(tags: Mapping[str, str]) -> bool:
    """A gate node closed to the public: a gate barrier one of `GATE_KEYS` closes, and no
    bicycle grant on the gate itself."""
    if tags.get("barrier") not in GATE_BARRIERS:
        return False
    if tags.get("bicycle") in {"yes", "designated", "permissive"}:
        return False
    return any(tags.get(key) in CLOSED_VALUES for key in GATE_KEYS)


def private_entrance(tags: Mapping[str, str]) -> bool:
    """A street OSM closes itself (an entrance drive tagged `access=private`), but not one
    open to bicycles (a car-free road: `access=no` + `bicycle=yes`)."""
    if tags.get("bicycle") in {"yes", "designated", "permissive"}:
        return False
    return tags.get("access") in CLOSED_VALUES and tags.get("highway") in STREETS


class _Sets:
    def __init__(self) -> None:
        self.parent: dict[int, int] = {}

    def find(self, x: int) -> int:
        self.parent.setdefault(x, x)
        root = x
        while self.parent[root] != root:
            root = self.parent[root]
        while self.parent[x] != root:
            self.parent[x], x = root, self.parent[x]
        return root

    def union(self, a: int, b: int) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.parent[ra] = rb


def behind_gates(
    ways: Iterable[tuple[int, Mapping[str, str], Sequence[int]]], gates: set[int]
) -> set[int]:
    """The street ways (id, tags, node ids) that reach the network only through `gates`
    and carry no access or bicycle tag of their own: the ways to close."""
    streets = [
        (osm_id, tags, nodes)
        for osm_id, tags, nodes in ways
        if tags.get("highway") in STREETS | THROUGH and len(nodes) >= 2
    ]

    # A street OSM closes itself (the entrance drive tagged `access=private`) is a gate
    # along its whole length: nothing is joined along it, and what it touches is gated.
    def closes(tags: Mapping[str, str]) -> bool:
        return private_entrance(tags)

    sets = _Sets()
    for _, tags, nodes in streets:
        if closes(tags):
            for n in nodes:
                sets.find(n)
            continue
        for a, b in zip(nodes, nodes[1:], strict=False):
            # A gate splits the street network: nothing is joined across it.
            if a not in gates and b not in gates:
                sets.union(a, b)
            else:
                sets.find(a), sets.find(b)
    public: set[int] = set()
    for _, tags, nodes in streets:
        if tags.get("highway") in THROUGH:
            public |= {sets.find(n) for n in nodes if n not in gates}
    # A gate only gates what it shuts off from the public network: the closed gates and
    # private entrance drives joined to one another form one barrier, and the street
    # groups that barrier touches are gated only when one of them is public. A private
    # driveway off a cut-off street group (its link to a through road lost at the map's
    # edge, or along a track) is no gate: it shuts nothing off from anywhere.
    barrier = _Sets()
    for _, tags, nodes in streets:
        if closes(tags):
            for a, b in zip(nodes, nodes[1:], strict=False):
                barrier.union(a, b)
    touched: dict[int, set[int]] = {}
    for _, tags, nodes in streets:
        roots = {sets.find(n) for n in nodes if n not in gates}
        if closes(tags):
            touched.setdefault(barrier.find(nodes[0]), set()).update(roots)
            continue
        for n in nodes:
            if n in gates:
                touched.setdefault(barrier.find(n), set()).update(roots)
    # Gating passes on through barrier after barrier (an entry drive, then the gatehouse
    # gate; a gated enclave inside a gated community) until nothing more is gated.
    # (A private drive's own interior nodes land in `gated` too; harmless, as only
    # untagged streets are closed below.)
    # A walk outward from the public groups, each barrier and group visited once: the
    # whole map's barriers in one linear pass (a repeat-until-nothing-changes loop over
    # every barrier ran for hours on the full map, 2026-11-28).
    barriers_of: dict[int, list[int]] = {}
    for key, roots in touched.items():
        for root in roots:
            barriers_of.setdefault(root, []).append(key)
    seen = {key for key, roots in touched.items() if roots & public}
    queue = list(seen)
    gated: set[int] = set()
    while queue:
        for root in touched[queue.pop()] - public:
            if root in gated:
                continue
            gated.add(root)
            for key in barriers_of[root]:
                if key not in seen:
                    seen.add(key)
                    queue.append(key)
    closed: set[int] = set()
    for osm_id, tags, nodes in streets:
        if tags.get("highway") not in STREETS or tags.get("highway") in THROUGH:
            continue
        if "access" in tags or "bicycle" in tags:
            continue
        roots = {sets.find(n) for n in nodes if n not in gates}
        # Every part of the way lies behind a gate: a way that runs through the gate
        # itself, out to the public side, is left as it is.
        if roots and roots <= gated and not roots & public:
            closed.add(osm_id)
    return closed


def private_paths(
    ways: Iterable[tuple[int, Mapping[str, str], Sequence[int]]], closed_streets: set[int]
) -> set[int]:
    """The paths (id, tags, node ids) inside a private community: those tagged private
    (`PRIVATE_PATH_ACCESS`) but `bicycle=permissive`, and the untagged ones (no access or
    bicycle key) whose path network meets streets only where they are the community's:
    in `closed_streets` (the streets `behind_gates` closes). A network that meets no
    street at all, or a public one anywhere, is left as it is."""
    ways = list(ways)
    closed: set[int] = set()
    untagged: list[tuple[int, Sequence[int]]] = []
    for osm_id, tags, nodes in ways:
        if tags.get("highway") not in PATHS or len(nodes) < 2:
            continue
        if tags.get("access") in PRIVATE_PATH_ACCESS:
            if tags.get("bicycle") != "permissive":
                closed.add(osm_id)
        elif "access" not in tags and "bicycle" not in tags:
            untagged.append((osm_id, nodes))
    if not untagged:
        return closed
    sets = _Sets()
    path_nodes: set[int] = set()
    for _osm_id, tags, nodes in ways:
        if tags.get("highway") not in PATHS or len(nodes) < 2:
            continue
        path_nodes.update(nodes)
        for a, b in zip(nodes, nodes[1:], strict=False):
            sets.union(a, b)
    private: set[int] = set()
    public: set[int] = set()
    for osm_id, tags, nodes in ways:
        if tags.get("highway") not in STREETS | THROUGH:
            continue
        # Only the community's streets say a path is the community's: a private
        # driveway off a public street is no evidence a sidewalk past it is private.
        shut = osm_id in closed_streets
        roots = {sets.find(n) for n in nodes if n in path_nodes}
        (private if shut else public).update(roots)
    for osm_id, nodes in untagged:
        root = sets.find(nodes[0])
        if root in private and root not in public:
            closed.add(osm_id)
    return closed
