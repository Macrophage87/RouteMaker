"""A spot fixed graph is the graph a build at the new levels makes, in real tiles.

`pipeline.graph_patch` writes new levels into a finished graph's edges. A small town is built
twice for every variant, at its old levels and at its new ones, the first is patched, and every
byte of the two is compared: only the header's checksum of the extract and shortcut edges, which
no bicycle uses, may differ. A new Valhalla release must pass this before `graph_patch.LAYOUT`
names it.

Like tests/test_tile_build_access.py, whose helpers it uses, it needs `valhalla_build_tiles`,
`valhalla_service` and `osmium` on PATH and skips without them.
"""

from __future__ import annotations

import json
import os
import struct
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

import osmium
import test_tile_build_access as tiles_test

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "src"))

from pipeline import graph_patch, tiles  # noqa: E402
from pipeline.variants import Variant  # noqa: E402

SIDE = 24
ROADS = (
    {"highway": "residential"},
    {"highway": "secondary", "maxspeed": "35 mph", "lanes": "4"},
    {"highway": "tertiary", "surface": "asphalt"},
    {"highway": "primary", "oneway": "yes", "lanes": "3", "maxspeed": "45 mph"},
    {"highway": "unclassified", "surface": "gravel"},
    {"highway": "service", "service": "alley"},
    {"highway": "tertiary", "cycleway": "lane", "maxspeed": "30 mph"},
    {"highway": "residential", "bicycle": "no"},
    {"highway": "trunk", "bicycle": "yes"},
    {"highway": "residential", "oneway": "yes", "oneway:bicycle": "no"},
    {"highway": "secondary", "bicycle": "use_sidepath"},
    {"highway": "cycleway"},
)
STEPS = graph_patch.STEPS[:-1]
AVOIDED, UNEXPLAINED = 1, 13  # a residential road and a secondary one


def town() -> tuple[dict, dict, dict, dict]:
    """(node positions, {way: its nodes}, {way: its tags}, {way: (old, new, band, facts)}): a grid
    of streets, each a way of two blocks, and a road of long blocks out of town."""
    places, nodes, tags, levels = {}, {}, {}, {}

    def node(x, y):
        key = 1 + x + 1000 * y
        places[key] = (-77 + x * 0.0009, 38.9 + y * 0.0007)
        return key

    def way(points, road):
        number = len(nodes) + 1
        nodes[number], tags[number] = [node(*p) for p in points], dict(road)
        old = STEPS[number * 5 % 8]
        new = STEPS[number * 3 % 8] if number % 3 else old
        facts = {
            "facility": "path"
            if road["highway"] == "cycleway"
            else ("none", "lane")[number % 7 == 0],
            "car_free": frozenset(["weekend"] if number % 11 == 0 else []),
            "hazard": number % 13 == 0,
            "surveyed": number % 5 == 0,
        }
        levels[number] = [
            old,
            new,
            (None, "fair", "poor")[number // 5 % 3 if number % 5 == 0 else 0],
            facts,
        ]

    for line in range(SIDE):
        for block in range(0, SIDE - 1, 2):
            way([(block + i, line) for i in range(3)], ROADS[line % len(ROADS)])
            way([(line, block + i) for i in range(3)], ROADS[(line * 5 + 2) % len(ROADS)])
    for block in range(20):
        way([(SIDE + 10 * block, 0), (SIDE + 10 * block + 10, 0)], ROADS[block // 2 % 5])
    levels[AVOIDED] = [2, 5, None, levels[AVOIDED][3] | {"surveyed": False}]
    return places, nodes, tags, levels


def write(path: Path, places: dict, nodes: dict, tags: dict) -> None:
    writer = osmium.SimpleWriter(str(path), overwrite=True)
    for key in sorted(places):
        writer.add_node(osmium.osm.mutable.Node(id=key, location=places[key]))
    for way, refs in nodes.items():
        if tags.get(way) is not None:
            writer.add_way(osmium.osm.mutable.Way(id=way, nodes=refs, tags=tags[way]))
    writer.close()


def valhalla(command: list) -> None:
    done = subprocess.run(
        command,
        capture_output=True,
        text=True,
        timeout=300,
        env={**os.environ, "ROUTEMAKER_LUA_DIR": str(REPO / "lua")},
    )
    assert done.returncode == 0, (done.stdout + done.stderr)[-3000:]
    assert "ROUTEMAKER-VIOLATION" not in done.stdout + done.stderr


def build(work: Path, places, nodes, tags) -> Path:
    work.mkdir()
    config = tiles_test._config(work, REPO / "lua", 0)
    write(work / "town.osm.pbf", places, nodes, tags)
    valhalla(["valhalla_build_tiles", "-c", str(config), str(work / "town.osm.pbf")])
    with tarfile.open(work / "tiles.tar", "w") as tar:
        for path in sorted((work / "tiles").rglob("*.gph")):
            tar.add(path, path.relative_to(work / "tiles").as_posix())
    return work / "tiles.tar"


def unlike(patched: Path, built: Path) -> list[str]:
    """What differs beyond the checksum and shortcuts."""
    problems = []
    with tarfile.open(patched) as a, tarfile.open(built) as b:
        if a.getnames() != b.getnames():
            return ["not the same tiles"]
        for name in a.getnames():
            x, y = a.extractfile(name).read(), b.extractfile(name).read()
            if len(x) != len(y):
                problems.append(f"{name}: not the same size")
                continue
            (counts,) = struct.unpack_from("<Q", x, 40)
            (transitions,) = struct.unpack_from("<I", x, 48)
            first = 272 + 32 * (counts & 0x1FFFFF) + 8 * (transitions & 0x3FFFFF)
            last = first + 48 * (counts >> 21 & 0x1FFFFF)
            if (x[:88], x[96:first], x[last:]) != (y[:88], y[96:first], y[last:]):
                problems.append(f"{name}: differs outside its edges")
            for at in range(first, last, 48):
                shortcut = struct.unpack_from("<Q", x, at + 40)[0] & graph_patch.SHORTCUT
                if x[at : at + 48] != y[at : at + 48] and not shortcut:
                    problems.append(f"{name}: the edge at {at} differs")
    return problems


def test_a_patched_graph_is_the_graph_built_at_the_new_levels(tmp_path) -> None:
    missing = tiles_test.missing_binaries()
    if missing:
        tiles_test._skip_or_fail(missing)
    places, nodes, tags, levels = town()
    source = tmp_path / "source.osm.pbf"
    write(source, places, nodes, tags)
    configs = tmp_path / "conf"
    configs.mkdir()
    for variant in Variant:
        name = f"valhalla-{variant.value}.json"
        config = json.loads((REPO / "valhalla" / name).read_text())
        config["mjolnir"]["graph_lua_name"] = str(REPO / "lua" / "graph.lua")
        (configs / name).write_text(json.dumps(config))

    def at(which: int, variant: Variant) -> dict:
        out = {}
        for way, (old, new, band, facts) in levels.items():
            step = new if which and way not in (AVOIDED, UNEXPLAINED) else old
            own = tags[way]
            if way == UNEXPLAINED:
                own = {**own, "surface": "sett"}  # as an override or a reviewer's row would
            fixed = graph_patch.Way(way, step, **facts)
            out[way] = graph_patch.model_tags(variant, own, fixed, step, band)
        return out

    old = {v: build(tmp_path / f"{v.value}-old", places, nodes, at(0, v)) for v in Variant}
    new = {v: build(tmp_path / f"{v.value}-new", places, nodes, at(1, v)) for v in Variant}
    levels[UNEXPLAINED][1] = 1 if levels[UNEXPLAINED][0] > 3 else 4
    fixes = [graph_patch.Way(w, n, **f) for w, (o, n, _b, f) in levels.items() if o != n]
    (tmp_path / "model").mkdir()
    plan = graph_patch.plan(old, fixes, source, tmp_path / "model", configs, valhalla)

    assert plan.left.keys() == {AVOIDED, UNEXPLAINED}, plan.left
    assert "Avoid" in plan.left[AVOIDED] and "do not explain" in plan.left[UNEXPLAINED]
    assert len(plan.changed) > 100
    for variant in Variant:
        assert plan.writes[variant], variant
        before = old[variant].parent
        config = json.loads((configs / f"valhalla-{variant.value}.json").read_text())
        (before / "build-config.json").write_text(json.dumps(config))
        after = tmp_path / f"{variant.value}-patched"
        graph_patch.write_graph(before, after, plan.writes[variant], {"from": before.name})
        problems = unlike(after / "tiles.tar", new[variant])
        assert not problems, f"{variant.value}: {problems[:5]}, {len(problems)} in all"

    # The router reads the patched tar, and says the new level of a road and its old access.
    way = next(
        w
        for w in sorted(plan.changed)
        if tags[w]["highway"] == "secondary"
        and levels[w][0] < 3
        and levels[w][1] in (4, 4.5)
        and not levels[w][3]["hazard"]
    )
    lon, lat = (sum(places[n][i] for n in nodes[way][:2]) / 2 for i in (0, 1))
    seen = []
    for graph in (before, after):
        config = json.loads(tiles_test._config(graph, REPO / "lua", 0).read_text())
        config["mjolnir"]["tile_extract"] = str(graph / "tiles.tar")
        config["mjolnir"]["tile_dir"] = str(graph / "none")
        (graph / "serve.json").write_text(json.dumps(config))
        request = {"locations": [{"lon": lon, "lat": lat, "radius": 5}], "verbose": True,
                   "costing": "bicycle"}  # fmt: skip
        done = subprocess.run(
            ["valhalla_service", str(graph / "serve.json"), "locate", json.dumps(request)],
            capture_output=True,
            text=True,
            timeout=60,
        )
        found = [e for e in tiles._locate_response(done.stdout)[0]["edges"]
                 if e["edge_info"]["way_id"] == way]  # fmt: skip
        seen.append([(e["edge"]["speeds"]["default"], e["edge"]["access"]) for e in found])
    was, now = seen
    assert was and all(speed < 100 for speed, _access in was)
    assert {speed for speed, _access in now} == {140}
    assert [access for _speed, access in was] == [access for _speed, access in now]


def main() -> int:
    """The test without pytest (the pipeline image has none): exit 0 held, 1 failed, 2 missing."""
    missing = tiles_test.missing_binaries()
    if missing:
        print(f"no {', '.join(missing)} on PATH")
        return 2
    with tempfile.TemporaryDirectory() as work:
        try:
            test_a_patched_graph_is_the_graph_built_at_the_new_levels(Path(work))
        except AssertionError as error:
            print(f"FAIL spot fix: {error}")
            return 1
    print("ok   spot fix: a patched graph is the graph a build at the new levels makes")
    return 0


if __name__ == "__main__":
    sys.exit(main())
