"""A spot fixed graph is the graph a build at the new levels makes, in real tiles.

`pipeline.graph_patch` writes new levels into a finished graph's edges. A small town is built
twice for every variant, at its old levels and at its new ones, each from the extracts the
build's own `inject_tags` writes. The first is patched, and every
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
from dataclasses import dataclass, field
from pathlib import Path
from types import SimpleNamespace

import osmium
import test_tile_build_access as tiles_test

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "src"))

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.test_settings")

from pipeline import extract, graph_patch, overrides, run, tiles  # noqa: E402
from pipeline.rebuild import Stage  # noqa: E402
from pipeline.variants import Variant  # noqa: E402
from routemaker.stress import Stress, StressResult  # noqa: E402

SIDE = 24
SHORTCUT = 1 << 60  # an edge's last word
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
STEPS = (1, 1.5, 2, 2.5, 3, 3.5, 4, 4.5)
CHANGED, SAME = "changed", "same"
RESIDENTIAL = {"highway": "residential"}
SECONDARY = {"highway": "secondary", "maxspeed": "35 mph", "lanes": "4"}


@dataclass
class Road:
    """One way: its level when built and now, what the live table says of it (`facts`), what the
    build knows besides (`hidden`), and whether it is `CHANGED`, `SAME` or left (words of why)."""

    tags: dict
    old: float
    new: float
    expect: str
    band: str | None = None
    facts: dict = field(default_factory=dict)
    hidden: str = ""
    nodes: list = field(default_factory=list)


WHY_HIDDEN, WHY_PRICE = "do not explain", "would not price"
SPECIAL = [
    Road(RESIDENTIAL, 2, 5, "Avoid"),
    Road(SECONDARY, 2, 4, WHY_HIDDEN, hidden="surface"),
    # An override opens it, so a build prices its level, and its own tags would not.
    Road({**RESIDENTIAL, "access": "private"}, 2, 4, WHY_PRICE, hidden="access"),
    # Walked on every graph but the off-road two, which alone it fits: changed in none.
    Road(RESIDENTIAL, 2, 4, WHY_HIDDEN, hidden="walked"),
    # Closed on every graph but Mass Ride's, where alone it has a price.
    Road(SECONDARY, 2, 4, CHANGED, hidden="mass ride only"),
    Road(SECONDARY, 2, 4, WHY_HIDDEN, hidden="hazard"),
    Road(SECONDARY, 2, 4, WHY_HIDDEN, facts={"hazard": True}),
    Road({"highway": "footway", "footway": "sidewalk"}, 3, 2, "a sidewalk", hidden="sidewalk"),
    Road({**RESIDENTIAL, "electric_bicycle": "no"}, 1, 3, CHANGED),
    Road(RESIDENTIAL, 1, 2, SAME),
    Road(SECONDARY, 4.5, 4, SAME),
]


def expected(tags: dict, old: float, new: float, hazard: bool) -> str:
    """What lua/routemaker_remap.lua makes of a change on a way with nothing hidden."""

    def price(step: float, least: float = 2) -> float:
        return max(4 if step == 4.5 else step, least)

    if tags["highway"] == "cycleway" or price(old) == price(new):
        return SAME
    least = 4 if hazard else 3 if tags.get("service") == "alley" else 2
    if tags.get("bicycle") == "no" or price(old, least) == price(new, least):
        return WHY_PRICE
    return CHANGED


def town() -> tuple[dict, dict[int, Road]]:
    """(node positions, {way: road}): a grid of streets, each a way of two blocks, a road of long
    blocks out of town, and the special ways, each on its own."""
    places, roads = {}, {}

    def way(points, road: Road) -> None:
        for x, y in points:
            places[1 + x + 1000 * y] = (-77 + x * 0.0009, 38.9 + y * 0.0007)
        road.nodes = [1 + x + 1000 * y for x, y in points]
        roads[len(roads) + 1] = road

    def street(points, tags: dict) -> None:
        number = len(roads) + 1
        # Every pair of levels in turn, 1 in 8 of them unchanged.
        old, new = STEPS[number % 8], STEPS[number // 8 % 8]
        facts = {
            "facility": "path"
            if tags["highway"] == "cycleway"
            else ("none", "lane")[number % 7 == 0],
            "car_free": frozenset(["weekend"] if number % 11 == 0 else []),
            "hazard": number % 13 == 0,
            "surveyed": number % 5 == 0,
        }
        band = (None, "fair", "poor")[number // 5 % 3 if number % 5 == 0 else 0]
        expect = expected(tags, old, new, facts["hazard"])
        hidden = "hazard" if facts["hazard"] else ""
        way(points, Road(dict(tags), old, new, expect, band, facts, hidden))

    for line in range(SIDE):
        for block in range(0, SIDE - 1, 2):
            street([(block + i, line) for i in range(3)], ROADS[line % len(ROADS)])
            street([(line, block + i) for i in range(3)], ROADS[(line * 5 + 2) % len(ROADS)])
    for block in range(20):
        street([(SIDE + 10 * block, 0), (SIDE + 10 * block + 10, 0)], ROADS[block // 2 % 5])
    for index, road in enumerate(SPECIAL):
        way([(SIDE + 10 * index, 9), (SIDE + 10 * index + 3, 9)], road)
    return places, roads


def extracts(work: Path, source: Path, roads: dict[int, Road], levels: dict) -> dict:
    """{variant: its extract}, as the build writes them from `source` with the ways at `levels`."""

    def hidden(what: str) -> set[int]:
        return {way for way, road in roads.items() if road.hidden == what}

    context = run.RebuildContext(
        source_pbf=source, work_dir=work, reference_dir=work, tiles_dir=work, checkpoints=False
    )
    context.ways = extract.read_ways(source)
    context.reference = SimpleNamespace(
        agency_signal_list=(),
        sidepath_bridge_ids=frozenset(),
        mass_ride_only_bridge_ids=frozenset(hidden("mass ride only")),
        bridge_bicycle_legal=dict.fromkeys(hidden("mass ride only"), True),
    )
    context.stress_by_way = {
        way: StressResult(tier=Stress(int(step)), half=step != int(step), rule="")
        for way, step in levels.items()
    }
    context.facility_by_way = {w: r.facts.get("facility", "none") for w, r in roads.items()}
    context.car_free_by_way = {w: r.facts.get("car_free", frozenset()) for w, r in roads.items()}
    context.pci_by_way = {w: SimpleNamespace(applied=r.band) for w, r in roads.items() if r.band}
    context.hazard_inputs = (hidden("hazard"), {})
    context.reviewer_surface_by_way = dict.fromkeys(hidden("surface"), "gravel")
    context.short_links = dict.fromkeys(hidden("walked"), True)
    context.short_links_mtb = hidden("walked")
    # As the roads were: a build may price a sidewalk beside a changed road anew, which the
    # patch does not and the command says (`router_fix._beside`).
    context.sidewalk_sets = run.SidewalkSets(rides=hidden("sidewalk"), links=set())
    rows = [overrides.Override("access", way, {"bicycle": "yes"}) for way in hidden("access")]
    overrides.apply_access(context.ways, rows)
    run.build_handlers(context)[Stage.INJECT_TAGS]()
    return {variant: context.variant_pbf(variant) for variant in Variant}


def write(path: Path, places: dict, roads: dict[int, Road]) -> None:
    writer = osmium.SimpleWriter(str(path), overwrite=True)
    for key in sorted(places):
        writer.add_node(osmium.osm.mutable.Node(id=key, location=places[key]))
    for way, road in roads.items():
        writer.add_way(osmium.osm.mutable.Way(id=way, nodes=road.nodes, tags=road.tags))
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


def build(work: Path, source: Path) -> Path:
    work.mkdir()
    config = tiles_test._config(work, REPO / "lua", 0)
    valhalla(["valhalla_build_tiles", "-c", str(config), str(source)])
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
                shortcut = struct.unpack_from("<Q", x, at + 40)[0] & SHORTCUT
                if x[at : at + 48] != y[at : at + 48] and not shortcut:
                    problems.append(f"{name}: the edge at {at} differs")
    return problems


def test_a_patched_graph_is_the_graph_built_at_the_new_levels(tmp_path) -> None:
    missing = tiles_test.missing_binaries()
    if missing:
        tiles_test._skip_or_fail(missing)
    places, roads = town()
    source = tmp_path / "source.osm.pbf"
    write(source, places, roads)
    configs = tmp_path / "conf"
    configs.mkdir()
    for variant in Variant:
        name = f"valhalla-{variant.value}.json"
        config = json.loads((REPO / "valhalla" / name).read_text())
        config["mjolnir"]["graph_lua_name"] = str(REPO / "lua" / "graph.lua")
        (configs / name).write_text(json.dumps(config))

    def graphs(name: str, levels: dict) -> dict:
        made = extracts(tmp_path / name, source, roads, levels)
        return {v: build(tmp_path / f"{v.value}-{name}", made[v]) for v in Variant}

    old = graphs("old", {w: r.old for w, r in roads.items()})
    # A way left for the next build keeps its old level.
    done = (CHANGED, SAME)
    new = graphs("new", {w: r.new if r.expect in done else r.old for w, r in roads.items()})
    fixes = [
        graph_patch.Way(w, r.old, r.new, **r.facts) for w, r in roads.items() if r.old != r.new
    ]
    (tmp_path / "model").mkdir()
    plan = graph_patch.plan(old, fixes, source, tmp_path / "model", configs, valhalla)

    # Every way ends in one of the three, and in the one it should.
    ended = {**dict.fromkeys(plan.changed, CHANGED), **dict.fromkeys(plan.same, SAME)} | plan.left
    assert len(ended) == len(plan.changed) + len(plan.same) + len(plan.left) == len(fixes)
    wrong = {w: (roads[w], got) for w, got in ended.items() if roads[w].expect not in got}
    assert not wrong, list(wrong.items())[:5]
    assert len(plan.changed) > 100 and len(plan.same) > 20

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
        if roads[w].tags["highway"] == "secondary"
        and roads[w].old < 3
        and roads[w].new in (4, 4.5)
        and not roads[w].hidden
    )
    lon, lat = (sum(places[n][i] for n in roads[way].nodes[:2]) / 2 for i in (0, 1))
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
