"""The no-signal squares (pipeline.offline_squares) and the named maps made of them
(core/offline_maps.json), 2026-12-25. Synthetic ways only."""

from __future__ import annotations

import gzip
import json
import random
import re
import struct
from collections import Counter

import pytest

from core import offline_packs
from core.offline_network import graph_of
from pipeline import offline_squares
from pipeline.offline_network import OfflineWay
from pipeline.offline_packs import line_points, map_report


def _way(way_id, nodes, points, *, level2=2, flags=0, direction=0, name=None) -> OfflineWay:
    return OfflineWay(way_id, tuple(nodes), tuple(points), level2, flags, direction, name)


def _town(seed: int = 7) -> list[OfflineWay]:
    """A street grid over sixteen squares: streets with bends, one-ways both ways round, a loop that
    ends where it starts, a street that crosses itself, and dead ends."""
    rng = random.Random(seed)
    at = {
        (i, j): (-77.3 + i * 0.05 + rng.uniform(-0.01, 0.01), 38.7 + j * 0.05)
        for i in range(13)
        for j in range(13)
    }
    node = {key: 5_000_000_000 + n * 37 for n, key in enumerate(at)}
    ways, fresh = [], iter(range(9_000_000_000, 9_100_000_000))
    for i in range(13):
        for keys in ([(i, j) for j in range(13)], [(j, i) for j in range(13)]):
            nodes, points = [], []
            for a, b in zip(keys, keys[1:], strict=False):
                bend = tuple(
                    (p + q) / 2 + rng.uniform(-0.004, 0.004)
                    for p, q in zip(at[a], at[b], strict=True)
                )
                nodes += [node[a], next(fresh)]
                points += [at[a], bend]
            nodes.append(node[keys[-1]])
            points.append(at[keys[-1]])
            ways.append(
                _way(
                    len(ways) + 1,
                    nodes,
                    points,
                    level2=rng.choice((2, 5, 10)),
                    flags=rng.choice((0, 2, 4)),
                    direction=rng.choice((-1, 0, 1)),
                    name=rng.choice((None, "K Street", 'Rock "n" Creek\tPath', "Rue Café\u2028")),
                )
            )
    hub, (x, y) = node[5, 5], at[5, 5]
    loop = [hub, next(fresh), next(fresh), hub]
    ways.append(_way(900, loop, [(x, y), (x + 0.01, y), (x, y + 0.01), (x, y)], direction=-1))
    cross = next(fresh)
    ways.append(
        _way(
            901,
            [next(fresh), cross, next(fresh), next(fresh), cross, next(fresh)],
            [(-77.26, 38.72), (-77.26, 38.73), (-77.25, 38.74), (-77.24, 38.73), (-77.26, 38.73),
             (-77.27, 38.73)],
        )
    )  # fmt: skip
    return ways


def _cut(tmp_path, ways, places=(), name="out"):
    out = tmp_path / name
    out.mkdir()
    found = offline_squares.cut_squares(iter(ways), iter(places), out, tmp_path)
    assert sorted(p.name for p in out.iterdir()) == sorted(f"sq-{s}.json.gz" for s in found)
    return {s: (out / f"sq-{s}.json.gz").read_bytes() for s in found}, found


def _read(files) -> dict[str, dict]:
    return {square: json.loads(gzip.decompress(raw)) for square, raw in files.items()}


def _edges(graph: dict, node) -> list[tuple]:
    """Each stretch as its two nodes (as `node` gives them) and all it carries."""
    found = []
    for i, shape in enumerate(graph["shapes"]):
        a, b, length, level2, flags, name = graph["edges"][6 * i : 6 * i + 6]
        street = graph["names"][name] if name >= 0 else None
        found.append((node(a), node(b), length, level2, flags, street, str(shape)))
    return found


def _joined(squares: dict[str, dict]) -> tuple[int, Counter]:
    """The squares joined as the phone joins them, on the coordinates of their border nodes alone:
    how many junctions, and the stretches between them."""
    ids: dict = {}
    edges: Counter = Counter()
    for square, graph in squares.items():

        def node(i: int, square=square, graph=graph):
            point = tuple(graph["nodes"][2 * i : 2 * i + 2])
            key = point if i < graph["border"] else (*point, square, i)
            return point, ids.setdefault(key, len(ids))

        edges.update(_edges(graph, node))
    return len(ids), edges


def _shape_of(edges: Counter) -> Counter:
    """The stretches with each junction told by its place and what meets there, so two numberings
    of the same network compare equal."""
    meets: dict = {}
    for a, b, *rest in edges.elements():
        meets.setdefault(a, []).append(("from", b[0], *map(str, rest)))
        meets.setdefault(b, []).append(("to", a[0], *map(str, rest)))
    told = {n: (n[0], tuple(sorted(map(str, m)))) for n, m in meets.items()}
    return Counter((told[a], told[b], *rest) for a, b, *rest in edges.elements())


def _whole(ways) -> tuple[int, Counter]:
    graph = graph_of(ways)
    points = list(zip(graph["nodes"][::2], graph["nodes"][1::2], strict=True))
    return len(points), Counter(_edges(graph, lambda i: (points[i], i)))


@pytest.mark.parametrize("run_ids", [7, 2_000_000])
def test_the_squares_joined_are_the_network_cut_whole(tmp_path, monkeypatch, run_ids) -> None:
    """However much is held in memory at a time."""
    monkeypatch.setattr(offline_squares, "RUN_IDS", run_ids)
    monkeypatch.setattr(offline_squares, "SAMPLE_EVERY", 3)
    monkeypatch.setattr(offline_squares, "SPILL_BYTES", run_ids)
    ways = _town()
    files, _ = _cut(tmp_path, ways)
    squares = _read(files)
    assert len(squares) == 16
    count, edges = _joined(squares)
    whole_count, whole = _whole(ways)
    assert count == whole_count and _shape_of(edges) == _shape_of(whole)
    for square, graph in squares.items():
        assert 0 < graph["border"] <= len(graph["nodes"]) / 2
        x, y = map(int, square.split("_"))
        for i in range(0, len(graph["edges"]), 6):
            at = graph["edges"][i]
            lon, lat = graph["nodes"][2 * at : 2 * at + 2]
            # In the square of its first point, as ridden.
            assert (lon // 250_000, lat // 250_000) == (x, y)


def test_a_square_is_in_the_layout_the_phone_reads(tmp_path) -> None:
    ways = [_way(1, [1, 2], [(-77.03, 38.9), (-77.02, 38.9)], name="K Street")]
    places = [
        ("Zoo", "sight", -77.05, 38.93),
        ("Bus", "no such kind", -77.05, 38.93),
        ("Cafe", "food", -77.04, 38.91),
        ("Cafe", "food", -77.04, 38.91),
        ("Far", "town", -80.0, 38.9),
    ]
    files, found = _cut(tmp_path, ways, places)
    assert list(found) == ["-309_155"], "a square with places and no road is left out"
    raw = gzip.decompress(files["-309_155"])
    # The order and spacing the phone's own reader needs (frontend lib/packReader.ts).
    assert re.fullmatch(
        rb'\{"v":1,"nodes":\[[^"]*\],"edges":\[[^"]*\],"shapes":\[[^"]*\],"names":\["K Street"\]'
        rb',"places":\[.*\],"place_kinds":\["town",.*\],"border":0\}',
        raw,
    )
    graph = json.loads(raw)
    # The corridor's own answer, with the places and the border count.
    assert {k: graph[k] for k in ("v", "nodes", "edges", "shapes", "names")} == graph_of(ways)
    assert graph["places"] == [
        ["Cafe", 4, -77040000, 38910000],
        ["Zoo", 7, -77050000, 38930000],
    ]
    assert found["-309_155"]["bytes"] == len(files["-309_155"])


def test_the_same_network_gives_the_same_bytes(tmp_path, monkeypatch) -> None:
    ways = _town()
    first, found = _cut(tmp_path, ways)
    monkeypatch.setattr(offline_squares, "SPILL_BYTES", 100)
    again, same = _cut(tmp_path, ways, name="again")
    assert first == again and found == same
    # And a street far from the others changes only its own square.
    more, _ = _cut(
        tmp_path, [*ways, _way(950, [1, 2], [(-77.29, 38.71), (-77.28, 38.71)])], name="more"
    )
    assert {s for s in more if more[s] != first[s]} == {"-310_154"}


def test_two_border_junctions_on_the_same_spot_stay_apart(tmp_path) -> None:
    """A road and the bridge over it meet the line between two squares at one point: joined on
    coordinates they would be one crossing, so the later id moves by a millionth of a degree, the
    same in both squares."""
    spot = (-77.0, 38.9)
    ways = [
        _way(1, [10, 200], [(-77.01, 38.9), spot], name="Bridge"),
        _way(2, [200, 11], [spot, (-76.99, 38.9)], name="Bridge"),
        _way(3, [12, 100], [(-77.01, 38.91), spot], name="Road"),
        _way(4, [100, 13], [spot, (-76.99, 38.91)], name="Road"),
        # A third junction already on the next spot along: passed over.
        _way(5, [14, 300], [(-77.01, 38.92), (-76.999999, 38.9)], name="Path"),
        _way(6, [300, 15], [(-76.999999, 38.9), (-76.99, 38.92)], name="Path"),
    ]
    squares = _read(_cut(tmp_path, ways)[0])
    assert set(squares) == {"-309_155", "-308_155"}
    for graph in squares.values():
        assert graph["border"] == 3
        at = {}
        for a, b, *_, street, _ in _edges(graph, lambda i, g=graph: (i, g["nodes"][2 * i])):
            at.update((street, x) for i, x in (a, b) if i < 3)
        assert at == {"Road": -77000000, "Bridge": -76999998, "Path": -76999999}
    count, _ = _joined(squares)
    assert count == 9


def test_points_are_read_from_either_kind_of_wkb() -> None:
    points = ((-77.03, 38.9), (-77.0212345, 38.9000001))
    flat = [v for p in points for v in p]
    assert line_points(struct.pack("<BII4d", 1, 2, 2, *flat)) == points
    assert line_points(struct.pack(">BII4d", 0, 2, 2, *flat)) == points
    assert line_points(struct.pack("<BIII4d", 1, 2 | 0x20000000, 4326, 2, *flat)) == points


# --- the named maps -------------------------------------------------------------------------------


def _pairs(squares) -> set[tuple[int, int]]:
    return {tuple(map(int, s.split("_"))) for s in squares}


def test_every_map_is_well_formed() -> None:
    maps = offline_packs.named_maps()
    assert Counter(m.kind for m in maps) == {"area": 30, "corridor": 10}
    assert [m.kind for m in maps] == ["area"] * 30 + ["corridor"] * 10
    for key in ("id", "name"):
        assert len({getattr(m, key) for m in maps}) == len(maps), key
    for found in maps:
        assert re.fullmatch(r"[a-z0-9-]+", found.id), found.id
        assert found.squares and len(set(found.squares)) == len(found.squares), found.id
        assert all(re.fullmatch(r"-?\d+_-?\d+", s) for s in found.squares), found.id
        # On the East Coast: 24 to 48 N, 84 to 66 W.
        assert all(-336 <= x < -264 and 96 <= y < 192 for x, y in _pairs(found.squares)), found.id
    assert [m.id for m in maps if m.far] == ["southwest-florida"]


@pytest.mark.parametrize(
    "corridor", [m for m in offline_packs.named_maps() if m.kind == "corridor"], ids=lambda m: m.id
)
def test_a_corridor_has_no_holes(corridor) -> None:
    """Its squares meet side to side from one end to the other: a corner is no way through."""
    left = _pairs(corridor.squares)
    at = [left.pop()]
    while at:
        x, y = at.pop()
        beside = {(x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)} & left
        left -= beside
        at.extend(beside)
    assert not left


def test_every_old_pack_has_maps_in_its_place(settings) -> None:
    """Or a phone that kept it would never be offered newer ground for it."""
    settings.COVERAGE_AREAS = {
        "dc-baltimore": settings.COVERAGE_BBOX,
        "southwest-florida": settings.SOUTHWEST_FLORIDA_BBOX,
    }
    old = {r.id for r in offline_packs.REGIONS} | {"southwest-florida"}
    for region in offline_packs.REGIONS:
        old |= {*region.replaces, *(i for p in region.parts for i in p.replaces)}
    stood = {i for m in offline_packs.named_maps() for i in m.replaces}
    assert stood == old


def test_an_old_pack_is_replaced_by_one_or_two_maps() -> None:
    """An update brings every map standing for a kept pack: never three times what the phone had."""
    standing: dict[str, list[str]] = {}
    for m in offline_packs.named_maps():
        for old in m.replaces:
            standing.setdefault(old, []).append(m.id)
    washington, baltimore = ["washington"], ["baltimore"]
    northwest = ["washington", "cumberland"]
    central = ["richmond", "shenandoah-quiet-zone"]
    assert standing == {
        "dc-nova": washington,
        "nova": washington,
        "beltway": washington,
        "baltimore-somd": baltimore,
        "baltimore": baltimore,
        "rest": washington + baltimore,
        "all": washington + baltimore,
        "frederick-cumberland": northwest,
        "nw-exurbs": northwest,
        "md-west": ["cumberland"],
        "va-central-valley": central,
        "va-central": central,
        "va-valley": ["shenandoah-quiet-zone"],
        "va-southwest": ["southwest-virginia"],
        "hampton-roads": ["hampton-roads"],
        "delmarva": ["delmarva"],
        "west-virginia": ["west-virginia"],
        "pittsburgh": ["pittsburgh"],
        "southwest-florida": ["southwest-florida"],
    }


def test_a_map_is_listed_once_three_quarters_of_it_is_built(monkeypatch) -> None:
    squares = tuple(f"-300_{y}" for y in range(100, 120))
    found = offline_packs.NamedMap("m", "M", "area", squares)
    monkeypatch.setattr(offline_packs, "named_maps", lambda: (found,))
    (listed,) = offline_packs.listed_maps({*squares[:15], "-1_1"})
    assert listed.squares == squares[:15], "only what the build has"
    assert offline_packs.listed_maps(set(squares[:14])) == []
    assert offline_packs.listed_maps(set()) == []
    built = {s: {"bytes": 1_000_000, "sha256": ""} for s in (*squares[:15], "-1_1")}
    assert map_report(built) == [
        "m: 15 squares, 15.0 MB",
        "in no listed map: 1 squares, 1.0 MB (-1_1)",
    ]
