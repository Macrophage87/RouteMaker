"""Where a route rides a sidewalk, end to end: the rebuild's sidewalk decision in real tiles.

The owner, 2026-12-10: "Make a rerate. But test and make sure not to put people onto
sidewalks unless there isn't a reasonable alternative. Make sure that this logic is well
tested. Connectors are obviously fine, but we don't want people taking up sidewalks in
general." And: "A road bike along a road in a city is a major problem, while a novice biker
riding on a sidepath along a major arterial road is not."

tests/test_tile_build_sidewalk_price.py checks the price alone, with the `rm:` tags written by
hand. Here every scenario starts from plain OSM tags and road ratings and runs the chain the
rebuild runs: `pipeline.trail_closures` finds the ridden footways and their links,
`pipeline.run.decide_sidewalks` sorts them (side paths a rater rates, last resorts, calm
roads' sidewalks priced as last resorts, bicycle-open sidewalks beside calm roads),
`pipeline.run.raise_ridden_sidewalks` rates them, and `pipeline.run.sidewalk_way_derived`
tells each graph (the standard graph, Road Bike's paved graph, the e-bike graph) what the
transform prices. One tile build holds every scenario, each with its own way ids; a scenario's
graph decides which derived tags its ways carry. Then a route between two side streets, at
the ride type's own costing, says which ways it rode.

Like the other real-tile suites it needs `valhalla_build_tiles`, `valhalla_service` and
`osmium` on PATH and skips without them (fails, with ROUTEMAKER_REQUIRE_TILE_BUILD=1). The
pipeline image has no pytest, so it also runs as a script: scripts/check_tile_build_access.sh
runs it there.
"""

from __future__ import annotations

import math
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass, field, replace
from pathlib import Path
from types import SimpleNamespace
from xml.sax.saxutils import quoteattr

import test_tile_build_access as tba

sys.path.insert(0, str(tba.REPO / "src"))
from core import presets  # noqa: E402
from pipeline import run, variants  # noqa: E402
from pipeline import trail_closures as tc  # noqa: E402
from pipeline.extract import Way, derived_tags  # noqa: E402
from routemaker.stress import Stress, StressResult  # noqa: E402

LAT0, LON0 = 38.95, -77.0
STANDARD, PAVED, EBIKE = variants.Variant.STANDARD, variants.Variant.PAVED, variants.Variant.EBIKE

SIDEWALK = {"highway": "footway", "footway": "sidewalk"}
CROSSWALK = {"highway": "footway", "footway": "crossing"}
RESIDENTIAL = {"highway": "residential"}
TRAIL = {"highway": "cycleway", "bicycle": "designated", "surface": "asphalt"}


def rated(tier: int, half: bool = False, speed: float | None = None) -> StressResult:
    """A formula's rating."""
    return StressResult(tier=Stress(tier), rule="formula", half=half, speed_mph=speed)


def row(tier: int, half: bool = False) -> StressResult:
    """An override row's (a rater's) rating."""
    return replace(
        rated(tier, half),
        rule="override: stress adjustment 1",
        adjustment=SimpleNamespace(half=half),
    )


# Long enough that a way's price per meter decides, not the two crosswalks.
LENGTH_M = 2000.0
# A block: a trail ending mid-block on a sidewalk is this far from the corners.
BLOCK_M = 200.0


@dataclass
class Scene:
    """One scenario: a road `length_m` east to west with a sidewalk 8 m north of it joined by
    crosswalks at both ends, a side street south from each end of the road (where the route
    starts and ends), and what else the scenario adds."""

    name: str
    road: dict[str, str] | None
    road_rating: StressResult | None
    sidewalk: dict[str, str] = field(default_factory=lambda: dict(SIDEWALK))
    sidewalk_rating: StressResult | None = None
    # A calm street this far north of the road (meters), joined to the road's two ends.
    parallel_m: float | None = None
    # A trail from the north ending on the sidewalk's middle, with no other way out:
    # the route starts on the trail.
    trail_onto_sidewalk: bool = False
    # In place of the road: two dead-end streets joined end to end by the sidewalk (a
    # connector between cul-de-sacs, `connector_m` long), and a long way round on streets.
    culdesac: bool = False
    connector_m: float = 100.0
    # The road's (and its sidewalk's) length, meters.
    length_m: float = LENGTH_M
    variant: variants.Variant = STANDARD
    preset: str = "default"
    stress: int | None = None
    # Whether the route rides the sidewalk.
    rides: bool = False


ROAD = {"highway": "secondary", "lanes": "4"}

SCENES = [
    # A calm road: the road, never its sidewalk ("don't bother showing or routing sidewalks on
    # calm roads"), however the sidewalk is tagged or rated.
    Scene("plain sidewalk beside a calm street", RESIDENTIAL, rated(1)),
    Scene("plain sidewalk beside an LTS 2.5 road", ROAD, rated(2, half=True)),
    Scene("plain sidewalk beside a calm street, Novice", RESIDENTIAL, rated(1), preset="novice"),
    Scene(
        "sidewalk an old row rates 2, beside a calm street",
        RESIDENTIAL,
        rated(1),
        sidewalk_rating=row(2),
    ),
    Scene(
        "sidewalk an old row rates 2, beside an LTS 2 road", ROAD, rated(2), sidewalk_rating=row(2)
    ),
    Scene(
        "bicycle=yes sidewalk an old row rates 1.5, beside an LTS 2 road",
        ROAD,
        rated(2),
        sidewalk={**SIDEWALK, "bicycle": "yes"},
        sidewalk_rating=row(1, half=True),
    ),
    Scene(
        "sidewalk an old row rates 1.5, beside a calm street, Novice",
        RESIDENTIAL,
        rated(1),
        sidewalk_rating=row(1, half=True),
        preset="novice",
    ),
    Scene(
        "bicycle=yes segregated=no sidewalk beside a calm street (the Mall)",
        RESIDENTIAL,
        rated(2),
        sidewalk={**SIDEWALK, "bicycle": "yes", "segregated": "no"},
    ),
    Scene(
        "bicycle=yes sidewalk an old row rates 2, beside a calm street",
        RESIDENTIAL,
        rated(1),
        sidewalk={**SIDEWALK, "bicycle": "yes"},
        sidewalk_rating=row(2),
    ),
    # A busy road whose sidewalk is no side path: the road wins at Default.
    Scene("plain sidewalk beside an LTS 3 road", ROAD, rated(3, speed=30)),
    Scene("plain sidewalk beside an LTS 3.5 road", ROAD, rated(3, half=True, speed=35)),
    Scene("plain sidewalk beside an LTS 4 road at 35 mph", ROAD, rated(4, speed=35)),
    # A very stressful road and nothing else: the sidewalk is the reasonable way.
    Scene("plain sidewalk beside an Avoid road", ROAD, rated(5), rides=True),
    Scene("plain sidewalk beside an LTS 4.5 road", ROAD, rated(4, half=True), rides=True),
    Scene("plain sidewalk beside an LTS 4 road at 45 mph", ROAD, rated(4, speed=45), rides=True),
    Scene(
        "plain sidewalk beside an Avoid road, Novice", ROAD, rated(5), preset="novice", rides=True
    ),
    # ... unless a calm street a block over goes the same way (a detour of about a tenth).
    Scene("Avoid road's sidewalk, calm street 100 m over", ROAD, rated(5), parallel_m=100.0),
    Scene(
        "Avoid road's sidewalk, calm street 100 m over, Novice",
        ROAD,
        rated(5),
        parallel_m=100.0,
        preset="novice",
    ),
    # A side path a rater rates as one, beside a busy road: Default and Novice ride it ("a
    # novice biker riding on a sidepath along a major arterial road is not [a problem]").
    Scene(
        "rated side path (2) beside an LTS 4 road",
        ROAD,
        rated(4, speed=40),
        sidewalk_rating=row(2),
        rides=True,
    ),
    Scene(
        "rated side path (2) beside an LTS 4 road, Novice",
        ROAD,
        rated(4, speed=40),
        sidewalk_rating=row(2),
        preset="novice",
        rides=True,
    ),
    Scene(
        "rated side path (1.5) beside an LTS 3 road",
        ROAD,
        rated(3, speed=30),
        sidewalk_rating=row(1, half=True),
        rides=True,
    ),
    # Road Bike and E-bike ride no sidewalk ("A road bike along a road in a city is a major
    # problem"; the owner, 2026-11-14: "road bikes probably never. Ebikes are typically
    # prohibited from sidewalks").
    Scene("Road Bike: Avoid road's sidewalk", ROAD, rated(5), variant=PAVED, preset="road-bike"),
    Scene(
        "Road Bike: rated side path beside an LTS 4 road",
        ROAD,
        rated(4, speed=40),
        sidewalk_rating=row(2),
        variant=PAVED,
        preset="road-bike",
    ),
    Scene("E-bike: Avoid road's sidewalk", ROAD, rated(5), variant=EBIKE, preset="ebike"),
    # A connector: a trail that ends on a calm street's sidewalk keeps it ("Connectors are
    # obviously fine"), on every graph (walked on Road Bike's and the e-bike's).
    Scene(
        "trail ends on a calm street's sidewalk",
        RESIDENTIAL,
        rated(1),
        trail_onto_sidewalk=True,
        length_m=BLOCK_M,
        rides=True,
    ),
    Scene(
        "connector between cul-de-sacs mapped as a sidewalk", None, None, culdesac=True, rides=True
    ),
    Scene(
        "connector between cul-de-sacs mapped as a sidewalk, Novice",
        None,
        None,
        culdesac=True,
        preset="novice",
        rides=True,
    ),
    Scene(
        "connector between cul-de-sacs mapped as a sidewalk, Fast",
        None,
        None,
        culdesac=True,
        preset="fast",
        rides=True,
    ),
    # The owner, 2026-12-11: "Road and ebikes can use connectors" (walked on their graphs).
    # Walked, so priced at walking pace: Road Bike takes a 100 m walk or rides about 0.3 mi
    # round as the router weighs them (CI 2026-12-11 rode round); a short one it walks.
    Scene(
        "Road Bike: connector between cul-de-sacs mapped as a sidewalk",
        None,
        None,
        culdesac=True,
        connector_m=40.0,
        variant=PAVED,
        preset="road-bike",
        rides=True,
    ),
    Scene(
        "E-bike: connector between cul-de-sacs mapped as a sidewalk",
        None,
        None,
        culdesac=True,
        variant=EBIKE,
        preset="ebike",
        rides=True,
    ),
    Scene(
        "Road Bike: trail ends on a calm street's sidewalk",
        RESIDENTIAL,
        rated(1),
        trail_onto_sidewalk=True,
        length_m=BLOCK_M,
        variant=PAVED,
        preset="road-bike",
        rides=True,
    ),
    # A long block: the trail's walk on to the street is never capped, only priced.
    Scene(
        "Road Bike: trail ends mid-block on a long calm street's sidewalk",
        RESIDENTIAL,
        rated(1),
        trail_onto_sidewalk=True,
        variant=PAVED,
        preset="road-bike",
        rides=True,
    ),
    Scene(
        "trail ends on an Avoid road's sidewalk",
        ROAD,
        rated(5),
        trail_onto_sidewalk=True,
        length_m=BLOCK_M,
        rides=True,
    ),
    Scene(
        "E-bike: trail ends on an Avoid road's sidewalk",
        ROAD,
        rated(5),
        trail_onto_sidewalk=True,
        length_m=BLOCK_M,
        variant=EBIKE,
        preset="ebike",
        rides=True,
    ),
]


def _at(east: float, north: float) -> tuple[float, float]:
    lon = LON0 + east / (111_320 * math.cos(math.radians(LAT0)))
    return lon, LAT0 + north / 110_570


@dataclass
class Built:
    xml: str
    # Per scene: start, end and the sidewalk's way id.
    where: dict[str, tuple[tuple[float, float], tuple[float, float], int]]


def _scene_ways(index: int, scene: Scene) -> tuple[list[Way], dict[int, StressResult], tuple]:
    """The scene's ways (plain OSM tags, lon/lat), the ratings of its roads and rated
    sidewalks, and its start, end and sidewalk id."""
    north0 = index * 700.0
    base = 10_000 * (index + 1)
    points: dict[tuple[float, float], int] = {}

    def node(east: float, north: float) -> int:
        key = (east, north)
        if key not in points:
            points[key] = base + len(points)
        return points[key]

    ways: list[Way] = []
    ratings: dict[int, StressResult] = {}

    def add(osm_id: int, tags: dict[str, str], line: list[tuple[float, float]]) -> None:
        nodes = [node(e, n + north0) for e, n in line]
        coords = [_at(e, n + north0) for e, n in line]
        ways.append(Way(osm_id, dict(tags), nodes, coords, list(range(len(nodes)))))

    way = base
    if scene.culdesac:
        gap = scene.connector_m
        add(way, RESIDENTIAL, [(0.0, -150.0), (0.0, 0.0)])
        add(way + 1, scene.sidewalk, [(0.0, 0.0), (gap / 2, 0.0), (gap, 0.0)])
        add(way + 2, RESIDENTIAL, [(gap, 0.0), (gap, -150.0)])
        add(way + 3, RESIDENTIAL, [(0.0, -150.0), (0.0, -500.0), (gap, -500.0), (gap, -150.0)])
        for street in (way, way + 2, way + 3):
            ratings[street] = rated(1)
        return ways, ratings, (_at(0, north0 - 140), _at(gap, north0 - 140), way + 1)
    length = scene.length_m
    road = [(float(e), 0.0) for e in range(0, int(length) + 1, 100)]
    beside = [(float(e), 8.0) for e in range(0, int(length) + 1, 100)]
    add(way, scene.road, road)
    if scene.road_rating is not None:
        ratings[way] = scene.road_rating
    add(way + 1, scene.sidewalk, beside)
    if scene.sidewalk_rating is not None:
        ratings[way + 1] = scene.sidewalk_rating
    add(way + 2, CROSSWALK, [road[0], beside[0]])
    add(way + 3, CROSSWALK, [beside[-1], road[-1]])
    add(way + 4, RESIDENTIAL, [(0.0, -150.0), road[0]])
    add(way + 5, RESIDENTIAL, [road[-1], (length, -150.0)])
    for side in (way + 4, way + 5):
        ratings[side] = rated(1)
    start, end = _at(0, north0 - 140), _at(length, north0 - 140)
    if scene.parallel_m is not None:
        far = scene.parallel_m
        add(way + 6, RESIDENTIAL, [road[0], (0.0, far)])
        add(way + 7, RESIDENTIAL, [(0.0, far), (length / 2, far), (length, far)])
        add(way + 8, RESIDENTIAL, [(length, far), road[-1]])
        for calm in (way + 6, way + 7, way + 8):
            ratings[calm] = rated(1)
    if scene.trail_onto_sidewalk:
        add(way + 9, TRAIL, [(length / 2, 300.0), (length / 2, 8.0)])
        ratings[way + 9] = rated(1)
        start = _at(length / 2, north0 + 290)
    return ways, ratings, (start, end, way + 1)


def _tags_for(scene: Scene, ways: list[Way], ratings: dict[int, StressResult]) -> dict[int, dict]:
    """Every way's tags as the scene's graph gets them, from the rebuild's own functions."""
    closures = tc.closures(ways, {}, [])
    tc.add_sidewalk_rides(closures, ways)
    sets = run.decide_sidewalks(
        ways,
        ratings,
        closures.sidewalk_rides,
        closures.sidewalk_links,
        closed=set(closures.reasons),
    )
    stress = dict(ratings)
    for way in ways:
        if way.osm_id not in stress and variants.is_trail_class(way.tags):
            stress[way.osm_id] = rated(1)
    run.raise_ridden_sidewalks(stress, sets.rides, sets.last_resort)
    run.raise_ridden_sidewalks(stress, sets.calm, sets.calm, over_rows=True)
    run.raise_ridden_sidewalks(stress, sets.calm_road_bike, over_rows=True)
    out = {}
    for way in ways:
        tags = dict(way.tags)
        rating = stress.get(way.osm_id)
        if rating is not None:
            tags["rm:stress_tier"] = str(int(rating.tier))
            half = rating.adjustment.half if rating.adjustment is not None else rating.half
            if half:
                tags["rm:stress_half"] = "yes"
        if variants.is_trail_class(way.tags):
            tags["rm:trail_class"] = "yes"
        tags.update(derived_tags(run.sidewalk_way_derived(scene.variant, way.osm_id, sets)))
        out[way.osm_id] = tags
    return out


def build_fixture(scenes: list[Scene] = SCENES) -> Built:
    nodes: dict[int, tuple[float, float]] = {}
    all_ways = []
    where = {}
    for index, scene in enumerate(scenes):
        ways, ratings, placed = _scene_ways(index, scene)
        tags = _tags_for(scene, ways, ratings)
        for way in ways:
            for node_id, coord in zip(way.node_ids, way.coordinates, strict=True):
                nodes[node_id] = coord
            all_ways.append((way.osm_id, list(way.node_ids), tags[way.osm_id]))
        where[scene.name] = placed
    lines = ['<?xml version="1.0" encoding="UTF-8"?>', '<osm version="0.6" generator="t">']
    for node, (lon, lat) in sorted(nodes.items()):
        lines.append(f'<node id="{node}" version="1" lat="{lat:.7f}" lon="{lon:.7f}"/>')
    for way, refs, tags in sorted(all_ways):
        lines.append(f'<way id="{way}" version="1">')
        lines += [f'<nd ref="{ref}"/>' for ref in refs]
        lines += [f"<tag k={quoteattr(k)} v={quoteattr(v)}/>" for k, v in sorted(tags.items())]
        lines.append("</way>")
    lines.append("</osm>")
    return Built("\n".join(lines) + "\n", where)


def _ways_ridden(port: int, start, end, scene: Scene) -> set[int]:
    options = presets.costing(scene.preset, stress=scene.stress)
    body = {
        "locations": [{"lon": start[0], "lat": start[1]}, {"lon": end[0], "lat": end[1]}],
        "costing": "bicycle",
        "costing_options": options,
    }
    shape = tba._post(port, "route", body)["trip"]["legs"][0]["shape"]
    traced = tba._post(
        port,
        "trace_attributes",
        {
            "encoded_polyline": shape,
            "shape_match": "edge_walk",
            "costing": "bicycle",
            "costing_options": body["costing_options"],
            "filters": {"attributes": ["edge.way_id"], "action": "include"},
        },
    )
    return {edge["way_id"] for edge in traced["edges"]}


def test_a_route_rides_a_sidewalk_only_where_nothing_reasonable_is_left(tmp_path: Path) -> None:
    missing = tba.missing_binaries()
    if missing:
        tba._skip_or_fail(missing)
    built = build_fixture()
    (tmp_path / "tiles").mkdir()
    (tmp_path / "fixture.osm").write_text(built.xml)
    port = tba._free_port()
    config = tba._config(tmp_path, tba.REPO / "lua", port)
    env = {**tba.os.environ, "ROUTEMAKER_LUA_DIR": str(tba.REPO / "lua")}
    subprocess.run(
        ["osmium", "cat", "-O", str(tmp_path / "fixture.osm"), "-o", str(tmp_path / "f.osm.pbf")],
        check=True,
        capture_output=True,
        timeout=60,
    )
    done = subprocess.run(
        ["valhalla_build_tiles", "-c", str(config), str(tmp_path / "f.osm.pbf")],
        capture_output=True,
        text=True,
        timeout=tba.BUILD_TIMEOUT_S,
        env=env,
        preexec_fn=tba._limits,
    )
    assert done.returncode == 0, done.stderr[-2000:]
    service = subprocess.Popen(
        ["valhalla_service", str(config), "1"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        env=env,
        preexec_fn=tba._limits,
    )
    try:
        deadline = time.monotonic() + 30
        while True:
            try:
                tba._post(port, "status", {})
                break
            except OSError:
                if time.monotonic() > deadline:
                    raise RuntimeError("valhalla_service did not come up") from None
                time.sleep(0.2)
        wrong = []
        for scene in SCENES:
            start, end, sidewalk = built.where[scene.name]
            try:
                ridden = sidewalk in _ways_ridden(port, start, end, scene)
            except OSError as error:
                body = getattr(error, "read", lambda: b"")().decode(errors="replace")[:200]
                wrong.append(f"{scene.name}: no route ({error}; {body})")
                continue
            if ridden != scene.rides:
                wrong.append(f"{scene.name}: {'rode' if ridden else 'did not ride'} the sidewalk")
        assert not wrong, "\n".join(wrong)
    finally:
        service.kill()
        service.wait(timeout=10)


def main() -> int:
    """The test without pytest (the pipeline image has none): exit 0 held, 1 failed, 2 missing."""
    missing = tba.missing_binaries()
    if missing:
        print(f"no {', '.join(missing)} on PATH")
        return 2
    with tempfile.TemporaryDirectory() as work:
        try:
            test_a_route_rides_a_sidewalk_only_where_nothing_reasonable_is_left(Path(work))
        except AssertionError as error:
            print(f"FAIL sidewalk routes: {error}")
            return 1
    print("ok   sidewalk routes: a sidewalk is ridden only where nothing reasonable is left")
    return 0


if __name__ == "__main__":
    sys.exit(main())
