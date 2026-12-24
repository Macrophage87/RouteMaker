"""State polygons from the rebuild's own extract, and each way's state.

OWNER-DECISIONS 108 and 112 give an unposted way its state's statutory speed
default, which needs to know the state. That was read from the `jurisdiction`
table's state layer, which a fresh deployment does not have until an instance
admin enters it - and live had none (review r1, B1: `select count(*) from
jurisdiction` is 0), so every way would have fallen back to the old class
tables in silence. The owner, 2026-09-30 (OWNER-DECISIONS 137): "From our OSM
data (Recommended)".

So each rebuild derives the states itself, from the `boundary=administrative`,
`admin_level=4` relations in the merged extract it is building from - the
unclipped one, whose relations are complete (`pipeline.source`: the clip
truncates a relation at the region's edge). Nothing is downloaded and the
`jurisdiction` table is not written: it stays the admin's, for the authority
layers it was made for, and the rebuild's answer is a function of the extract
alone, like everything else it computes.

A relation is named by its `ISO3166-2` tag (`US-DC` -> `DC`). Its member ways
are joined end to end into rings; an outer ring that does not close is
dropped and reported (a relation cut by an extract), except that a gap of at most
`MAX_GAP_KM` between open ends is closed with a straight segment and a warning
(Geofabrik's Pennsylvania extract lacks three Delaware River ways, a 2.5 km gap far from
any area built); an inner ring is a hole. Two passes over the file (`boundary_lines`):
the relations, then the nodes and ways together, with the nodes' locations kept in a node
index in a file beside the extract rather than in memory, so memory is the boundaries' and
not the region's. Before 2026-12-10 the second pass was two (the member ways,
then every node of the merged file through a Python callback, 150-400 s); the
answer is the same (tests/test_shared_read.py compares the two).

`way_states` places each way by its middle vertex in PostGIS, one state at a time
in chunks, and a vertex on a shared boundary goes to the state
whose law reads the higher town default (`state_law.boundary_rank`) - Maryland
or Virginia before the District, and a state with no law entry before the
District too - which is this project's rule for an ambiguous input. It logs
the count per state and the time, and refuses when a required state is
missing: a rebuild that would read every District street at the old table is
not one to publish.
"""

from __future__ import annotations

import json
import logging
import math
import shutil
import tempfile
import time
from collections import Counter, defaultdict
from collections.abc import Iterable, Sequence
from pathlib import Path

from routemaker import state_law

from . import source, stage_timing

logger = logging.getLogger(__name__)

# The states whose absence refuses the rebuild: None means the states of the map areas
# being built (`required_states`, from `pipeline.source.AREA_STATES`); tests pin a toy
# list. Every state of an area that is on is required, so a boundary that fails to close
# (Florida's, West Virginia's) stops the build rather than reading its ways at the generic
# tables (review 2026-12-02, R7).
REQUIRED_STATES: tuple[str, ...] | None = None
CHUNK = 50_000
# The longest gap between two open ends of an outer chain that `rings_bridged` closes with a
# straight segment. Our default (unmeasured): a cut extract drops whole boundary ways, and the
# one seen (Pennsylvania's Delaware River ways) left 2.5 km. 10 km is four times that, yet
# a sliver of a state, and a real cut at the region's edge leaves tens of km, which stay
# dropped.
MAX_GAP_KM = 10.0
# The most a ring's bridged gaps may be of its length: PA's 2.5 km of about 1,500 km is 0.2%.
# A stray fragment that closes on itself, or a ring mostly made of bridges, is not a boundary.
MAX_GAP_SHARE = 0.02


# A state with at least this many placed ways and not one of them in the urban
# list was left out when the list was made: West Virginia's towns read as rural
# for that reason (urban-areas.json was made 2026-09-25, before WV joined), which
# gave Martinsburg's streets the rural defaults. Real coverage has towns in every
# state it reaches.
MIN_WAYS_FOR_URBAN_CHECK = 1_000


def states_without_urban(
    state_of: dict[int, str], urban_way_ids, min_ways: int = MIN_WAYS_FOR_URBAN_CHECK
) -> list[str]:
    """The states with at least `min_ways` placed ways and none in `urban_way_ids`."""
    totals: Counter = Counter(state_of.values())
    urban: Counter = Counter(s for way_id, s in state_of.items() if way_id in urban_way_ids)
    return sorted(s for s, n in totals.items() if n >= min_ways and not urban.get(s))


# A square of the map this many degrees a side (about 17 by 13 miles here), with at least
# this many main road ways: `uncounted_squares`. Our defaults: on the 2026-12-23 map they
# picked out 63 of 207 squares while Virginia's count file covered Northern Virginia only,
# and 8, at the map's West Virginia edge, with the statewide one.
COUNT_SQUARE_DEG = 0.25
COUNT_SQUARE_MIN_WAYS = 20
MAIN_ROADS = frozenset({"trunk", "primary", "secondary"})


def uncounted_squares(ways, state_of: dict[int, str], counted) -> dict[str, list[tuple]]:
    """By state, the squares of the map (their south-west corners, latitude first) that have
    main roads and not one traffic count (`counted`, way ids): an agency's count file that
    does not reach all the ground the map does."""
    squares: dict[tuple, list[int]] = {}
    for way in ways:
        state = state_of.get(way.osm_id)
        if state is None or way.tags.get("highway") not in MAIN_ROADS or not way.coordinates:
            continue
        lon, lat = way.coordinates[0]
        key = (state, int(lat // COUNT_SQUARE_DEG), int(lon // COUNT_SQUARE_DEG))
        found = squares.setdefault(key, [0, 0])
        found[0] += 1
        found[1] += way.osm_id in counted
    empty: dict[str, list[tuple]] = {}
    for (state, lat, lon), (roads, with_count) in sorted(squares.items()):
        if roads >= COUNT_SQUARE_MIN_WAYS and not with_count:
            empty.setdefault(state, []).append((lat * COUNT_SQUARE_DEG, lon * COUNT_SQUARE_DEG))
    return empty


def required_states(areas: Sequence[str] | None = None) -> tuple[str, ...]:
    """The states of the named map areas (the configured `COVERAGE_AREAS` and
    `COVERAGE_JOINED` when None). A joined area's states are required too: Pennsylvania's
    boundary failing to close would otherwise read Pittsburgh at the generic tables."""
    if areas is None:
        from django.conf import settings

        areas = (
            *(getattr(settings, "COVERAGE_AREAS", None) or ("dc-baltimore",)),
            *(getattr(settings, "COVERAGE_JOINED", None) or ()),
        )
    return tuple(dict.fromkeys(s for area in areas for s in source.AREA_STATES.get(area, ())))


def lawless_states(state_of: dict[int, str]) -> list[str]:
    """The placed states with no `state_law` entry: their ways read the generic tables."""
    return sorted({s for s in state_of.values() if state_law.law(s) is None})


# The outlines of the cities with a speed default of their own (`state_law.PLACE_LAW`), by
# `code`: US Census places, simplified to about 30 ft (docs/SOURCES.md).
PLACE_OUTLINES = Path(__file__).resolve().parents[1] / "core" / "geodata" / "place-outlines.geojson"


def way_places(ways: Sequence, state_of: dict[int, str], path: Path = PLACE_OUTLINES) -> dict:
    """{way id: its city's code} for the ways whose city's law sets its own speed default, by
    the middle vertex `way_states` places a way by, among the ways of the city's own state."""
    import numpy as np
    import shapely
    from shapely.geometry import shape

    built = set(state_of.values())
    wanted = {code: law for code, law in state_law.PLACE_LAW.items() if law.place_in in built}
    if not wanted:
        return {}
    outlines = {
        feature["properties"]["code"]: shape(feature["geometry"])
        for feature in json.loads(path.read_text())["features"]
    }
    found: dict[int, str] = {}
    for code, law in wanted.items():
        outline = outlines[code]
        placed = [
            (way.osm_id, *way.coordinates[len(way.coordinates) // 2])
            for way in ways
            if way.coordinates and state_of.get(way.osm_id) == law.place_in
        ]
        if not placed:
            continue
        ids, xs, ys = zip(*placed, strict=True)
        shapely.prepare(outline)
        inside = shapely.contains_xy(outline, np.array(xs), np.array(ys))
        found.update((ids[i], code) for i in np.flatnonzero(inside))
    if found:
        logger.info("ways read at their city's own speed law: %s", dict(Counter(found.values())))
    return found


class StatesMissing(RuntimeError):
    """A required state's polygon is not in the extract, or placed no way."""


def _state_code(tags) -> str | None:
    iso = tags.get("ISO3166-2") or ""
    if iso.upper().startswith("US-") and len(iso) == 5:
        return iso[3:].upper()
    return None


def _boundary_members(pbf) -> dict[str, list[tuple[str, int]]]:
    """{state: [(role, member way id)]}: the first pass, over the relations alone."""
    import osmium

    members: dict[str, list[tuple[str, int]]] = defaultdict(list)

    class Relations(osmium.SimpleHandler):
        def relation(self, r):
            tags = r.tags
            if tags.get("boundary") != "administrative" or tags.get("admin_level") != "4":
                return
            state = _state_code(tags)
            if state is None:
                return
            for m in r.members:
                if m.type == "w":
                    members[state].append((m.role or "outer", m.ref))

    Relations().apply_file(str(pbf))
    return members


def read_boundaries(pbf) -> dict[str, list[tuple[str, list[int]]]]:
    """{state: [(role, node ids of one member way)]}, from the extract. With `read_nodes`,
    three passes; the rebuild reads both in two (`boundary_lines`), and these stay for
    scripts/build_dc_boundary.py and as the reference the two-pass read is tested against."""
    import osmium

    members = _boundary_members(pbf)
    wanted = {ref for rows in members.values() for _, ref in rows}
    refs: dict[int, list[int]] = {}

    class Ways(osmium.SimpleHandler):
        def way(self, w):
            if w.id in wanted:
                refs[w.id] = [n.ref for n in w.nodes]

    Ways().apply_file(str(pbf))
    return {
        state: [(role, refs[ref]) for role, ref in rows if ref in refs]
        for state, rows in members.items()
    }


# The node index of the second pass (`boundary_lines`): every node of the file, 16 bytes
# each, in a file (libosmium's `sparse_file_array`), not in memory. The merged extract
# holds hundreds of millions of nodes, which in memory would be gigabytes.
NODE_INDEX = "sparse_file_array"
# The temporary folder the index is written in, beside the merged extract.
SCRATCH_PREFIX = "state-nodes-"
# The free disk beside the merged extract the two-pass read needs, as a multiple of the
# extract's size: the index is 16 bytes a node, which on OSM's PBFs is up to about twice
# the file (a node is 8 to 10 bytes of PBF). Our default (unmeasured), from the review of
# #1613 (2026-12-10). Short of it, the three-pass read, which needs no disk.
DISK_FACTOR = 2.5


def _remove_stale_scratch(folder: Path) -> None:
    """The index folders a killed rebuild left (a hard kill skips the cleanup of
    `TemporaryDirectory`): no other reader writes there, and one is the size of the
    merged extract's nodes."""
    for stale in folder.glob(f"{SCRATCH_PREFIX}*"):
        if stale.is_dir():
            logger.warning("removing %s, a state node index a stopped rebuild left", stale)
            shutil.rmtree(stale, ignore_errors=True)


def _room_for_index(pbf: Path) -> bool:
    """Whether the disk beside `pbf` has DISK_FACTOR times its size free."""
    needed = DISK_FACTOR * pbf.stat().st_size
    free = shutil.disk_usage(pbf.parent).free
    if free >= needed:
        return True
    logger.warning(
        "state boundaries: %.1f GB free beside %s, short of the %.1f GB (%.1f times the "
        "file) the node index may take; reading them in three passes instead",
        free / 1e9,
        pbf,
        needed / 1e9,
        DISK_FACTOR,
    )
    return False


def boundary_lines(
    pbf, shared: bool = True
) -> tuple[dict[str, list[tuple[str, list[int]]]], dict[int, tuple[float, float]]]:
    """`read_boundaries` and `read_nodes` of its member ways' nodes, in two passes: the
    relations, then the nodes and ways together. osmium keeps every node's location in a
    node index in a temporary file beside `pbf` (removed at once) and hands each way its
    nodes' locations, so the only Python callback is one per way, and none per node.

    The same answer as the three-pass read: the same member ways' node lists, and a
    location for exactly the member nodes the file holds (a node the file lacks has no
    location in the index either: the merge cut it), from the same stored coordinates
    (tests/test_shared_read.py).

    The three-pass read instead with `shared` False (REBUILD_SHARED_READ=0) or where the
    disk beside `pbf` has less than DISK_FACTOR times its size free. Either way, index
    folders a killed rebuild left beside `pbf` are removed first."""
    import osmium

    pbf = Path(pbf)
    _remove_stale_scratch(pbf.parent)
    if not shared or not _room_for_index(pbf):
        boundaries = read_boundaries(pbf)
        nodes = {n for rows in boundaries.values() for _, ids in rows for n in ids}
        return boundaries, read_nodes(pbf, nodes)

    members = _boundary_members(pbf)
    wanted = {ref for rows in members.values() for _, ref in rows}
    refs: dict[int, list[int]] = {}
    at: dict[int, tuple[float, float]] = {}
    unlocated: set[int] = set()

    class Ways(osmium.SimpleHandler):
        def way(self, w):
            if w.id in wanted:
                refs[w.id] = [n.ref for n in w.nodes]
                for n in w.nodes:
                    if n.location.valid():
                        at[n.ref] = (n.lon, n.lat)
                    else:
                        unlocated.add(n.ref)

    if wanted:
        with tempfile.TemporaryDirectory(dir=pbf.parent, prefix=SCRATCH_PREFIX) as scratch:
            Ways().apply_file(
                str(pbf), locations=True, idx=f"{NODE_INDEX},{Path(scratch) / 'nodes.idx'}"
            )
    if unlocated:
        # A node the merge cut, or one after its way in the file (`osmium merge` keeps
        # its inputs' order). The three-pass read has no location for the first either.
        logger.warning(
            "state boundaries: %d member way node(s) have no location in %s",
            len(unlocated),
            pbf,
        )
    boundaries = {
        state: [(role, refs[ref]) for role, ref in rows if ref in refs]
        for state, rows in members.items()
    }
    return boundaries, at


def read_nodes(pbf, node_ids: set[int]) -> dict[int, tuple[float, float]]:
    import osmium

    at: dict[int, tuple[float, float]] = {}

    class Nodes(osmium.SimpleHandler):
        def node(self, n):
            if n.id in node_ids:
                at[n.id] = (n.location.lon, n.location.lat)

    Nodes().apply_file(str(pbf))
    return at


def _chains(ways: Iterable[list[int]]) -> tuple[list[list[int]], list[list[int]]]:
    """Member ways joined end to end: (closed rings, open chains left over)."""
    pending = [list(w) for w in ways if len(w) >= 2]
    closed: list[list[int]] = []
    open_chains: list[list[int]] = []
    while pending:
        ring = pending.pop()
        while ring[0] != ring[-1]:
            for i, w in enumerate(pending):
                if w[0] == ring[-1]:
                    ring += w[1:]
                elif w[-1] == ring[-1]:
                    ring += w[-2::-1]
                elif w[-1] == ring[0]:
                    ring = w[:-1] + ring
                elif w[0] == ring[0]:
                    ring = w[:0:-1] + ring
                else:
                    continue
                pending.pop(i)
                break
            else:
                break
        if ring[0] == ring[-1] and len(ring) >= 4:
            closed.append(ring)
        else:
            open_chains.append(ring)
    return closed, open_chains


def rings(ways: Iterable[list[int]]) -> tuple[list[list[int]], int]:
    """Member ways joined end to end: (closed rings, open chains dropped)."""
    closed, open_chains = _chains(ways)
    return closed, len(open_chains)


def _km(a: tuple[float, float], b: tuple[float, float]) -> float:
    """Great-circle distance in km between two (lon, lat) points."""
    lon1, lat1, lon2, lat2 = map(math.radians, (*a, *b))
    h = math.sin((lat2 - lat1) / 2) ** 2 + (
        math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    )
    return 2 * 6371.0088 * math.asin(math.sqrt(h))


def _ring_km(ring: list[int], at: dict[int, tuple[float, float]]) -> float:
    """Length in km of a ring's segments between nodes that have a location."""
    pts = [at[n] for n in ring if n in at]
    return sum(_km(p, q) for p, q in zip(pts, pts[1:], strict=False))


def _simple_ring(ring: list[int], at: dict[int, tuple[float, float]]) -> bool:
    """Whether the ring is a valid, simple polygon (a bridge chord may cross its ring)."""
    from django.contrib.gis.geos import LinearRing, Polygon

    pts = [at[n] for n in ring if n in at]
    if len(pts) < 4 or pts[0] != pts[-1]:
        return False
    return bool(LinearRing(pts).simple and Polygon(pts).valid)


def rings_bridged(
    ways: Iterable[list[int]],
    at: dict[int, tuple[float, float]],
    max_gap_km: float = MAX_GAP_KM,
    max_gap_share: float = MAX_GAP_SHARE,
    state: str = "",
) -> tuple[list[list[int]], int, list[float]]:
    """`rings`, then the open chains' gaps closed with straight segments where short:
    (closed rings, open chains dropped, the bridged gaps in km). The shortest gap between
    two open ends (of one chain or two) goes first, so a chain is joined to its nearest
    neighbour; an end with no location is not bridged.

    The bridged answer is taken only if every chain is used (none dropped), each bridged
    ring's gaps are at most `max_gap_share` of its length, and each is a valid simple polygon.
    Otherwise it is exactly `rings`' answer, with a warning: a cut extract must not turn a
    stray fragment into a sliver of a state, which would stop the required-state refusal."""
    closed, chains = _chains(ways)
    if not chains:
        return closed, 0, []
    plain = (closed, len(chains), [])
    bridged = list(closed)
    gaps: list[float] = []
    spent = [0.0] * len(chains)  # the gap km already in each chain
    while chains:
        best: tuple[float, int, int, bool, bool] | None = None
        # O(n^3) in the open chains, which are a handful (PA has one).
        for i, a in enumerate(chains):
            for j in range(i if len(a) >= 3 else i + 1, len(chains)):
                b = chains[j]
                for a_end in (True, False) if i != j else (True,):
                    for b_end in (True, False) if i != j else (False,):
                        p = at.get(a[-1] if a_end else a[0])
                        q = at.get(b[-1] if b_end else b[0])
                        if p is None or q is None:
                            continue
                        d = _km(p, q)
                        if d <= max_gap_km and (best is None or d < best[0]):
                            best = (d, i, j, a_end, b_end)
        if best is None:
            break
        d, i, j, a_end, b_end = best
        km = spent[i] + d
        a = chains[i]
        if i == j:
            ring = a + [a[0]]
            chains.pop(i)
            spent.pop(i)
        else:
            b = chains.pop(j)
            km += spent.pop(j)
            chains.pop(i)
            spent.pop(i)
            a = a if a_end else a[::-1]  # a now ends at the bridged end
            b = b[::-1] if b_end else b  # b now starts at the bridged end
            ring = a + b
        if d > 0:
            gaps.append(d)
        if ring[0] != ring[-1]:
            chains.append(ring)
            spent.append(km)
        elif km <= max_gap_share * _ring_km(ring, at) and _simple_ring(ring, at):
            bridged.append(ring)
        else:
            chains.append(ring)  # not a plausible ring: the whole bridge is refused
            break
    if chains:
        if gaps:
            logger.warning(
                "state %s: bridging %d gap(s) in the outer boundary refused (%d chain(s) left "
                "open, or a ring too gappy or not simple); dropping its open chains as usual",
                state or "?",
                len(gaps),
                len(chains),
            )
        return plain
    return bridged, 0, gaps


@stage_timing.step
def state_polygons(pbf) -> dict[str, object]:
    """{state: GEOS MultiPolygon (SRID 4326)} from the extract's boundaries, read in two
    passes unless REBUILD_SHARED_READ=0 (`boundary_lines`)."""
    from django.conf import settings
    from django.contrib.gis.geos import MultiPolygon, Polygon

    shared = getattr(settings, "REBUILD_SHARED_READ", True)

    started = time.monotonic()
    boundaries, at = boundary_lines(pbf, shared)
    out: dict[str, object] = {}
    for state, rows in sorted(boundaries.items()):
        shapes = {}
        for role in ("outer", "inner"):
            ids = [ids for r, ids in rows if (r == "inner") == (role == "inner")]
            if role == "outer":
                closed, dropped, gaps = rings_bridged(ids, at, max_gap_km=MAX_GAP_KM, state=state)
                if gaps:
                    logger.warning(
                        "state %s: %d gap(s) in the outer boundary bridged with straight "
                        "segments; longest %.2f km (limit %.0f km)",
                        state,
                        len(gaps),
                        max(gaps),
                        MAX_GAP_KM,
                    )
            else:
                closed, dropped = rings(ids)
            if dropped:
                logger.warning(
                    "state %s: %d %s chain(s) do not close and were dropped", state, dropped, role
                )
            polys = []
            for ring in closed:
                coords = [at[n] for n in ring if n in at]
                if len(coords) >= 4 and coords[0] == coords[-1]:
                    polys.append(Polygon(coords, srid=4326))
            shapes[role] = polys
        if not shapes["outer"]:
            logger.warning("state %s: no closed outer ring; not placed", state)
            continue
        geometry = MultiPolygon(shapes["outer"], srid=4326).buffer(0)
        for hole in shapes["inner"]:
            geometry = geometry.difference(hole)
        if geometry.geom_type == "Polygon":
            geometry = MultiPolygon(geometry, srid=4326)
        geometry.srid = 4326
        out[state] = geometry
    logger.info(
        "state polygons from %s: %s in %.1f s",
        pbf,
        ", ".join(sorted(out)) or "none",
        time.monotonic() - started,
    )
    return out


@stage_timing.step
def way_states(
    ways: Sequence, polygons: dict, required: Sequence[str] | None = None
) -> dict[int, str]:
    """Each way's state by its middle vertex; refuses a missing required state
    (`required`, REQUIRED_STATES when not given)."""
    from django.db import connection

    if required is None:
        required = REQUIRED_STATES if REQUIRED_STATES is not None else required_states()
    missing = [s for s in required if s not in polygons]
    if missing:
        raise StatesMissing(
            f"no state polygon for {', '.join(missing)} in the extract's admin_level=4 "
            "boundaries; the District's and the states' speed defaults (OWNER-DECISIONS 108, "
            "112) cannot be applied, so the rebuild stops here"
        )
    started = time.monotonic()
    result: dict[int, str] = {}
    points = [
        (way.osm_id, *way.coordinates[len(way.coordinates) // 2]) for way in ways if way.coordinates
    ]
    with connection.cursor() as cursor:
        cursor.execute("DROP TABLE IF EXISTS rm_states")
        cursor.execute("CREATE TEMP TABLE rm_states (state text, geom geometry)")
        try:
            for state, geometry in polygons.items():
                cursor.execute(
                    "INSERT INTO rm_states VALUES (%s, ST_GeomFromEWKB(%s))",
                    [state, bytes(geometry.ewkb)],
                )
            # One state at a time, in rank order, each asked only about the ways no earlier
            # state took: PostGIS keeps an outline prepared only while the next test is
            # against the same one, and states whose boxes overlap took turns.
            left = points
            for state in sorted(polygons, key=state_law.boundary_rank):
                for start in range(0, len(left), CHUNK):
                    chunk = left[start : start + CHUNK]
                    cursor.execute(
                        """SELECT p.id
                           FROM unnest(%s::bigint[], %s::float8[], %s::float8[]) AS p(id, lon, lat)
                           JOIN rm_states AS s ON s.state = %s
                            AND ST_Covers(s.geom, ST_SetSRID(ST_MakePoint(p.lon, p.lat), 4326))""",
                        [
                            [p[0] for p in chunk],
                            [p[1] for p in chunk],
                            [p[2] for p in chunk],
                            state,
                        ],
                    )
                    result.update((osm_id, state) for (osm_id,) in cursor.fetchall())
                left = [p for p in left if p[0] not in result]
        finally:
            cursor.execute("DROP TABLE IF EXISTS rm_states")
    counts = Counter(result.values())
    logger.info(
        "way states: %s; %d of %d ways outside every state; %.1f s",
        ", ".join(f"{s} {n:,}" for s, n in sorted(counts.items())) or "none",
        len(points) - len(result),
        len(points),
        time.monotonic() - started,
    )
    empty = [s for s in required if not counts.get(s)]
    if empty:
        raise StatesMissing(
            f"no way placed in {', '.join(empty)}: its polygon is in the extract but holds no "
            "way, which is a broken boundary, not a region without roads"
        )
    return result
