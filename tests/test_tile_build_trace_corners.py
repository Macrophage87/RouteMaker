"""A routed leg traced round a street corner stays on the streets, in real Valhalla tiles.

The owner, 2026-12-05, riding 10th St NE onto Otis St NE: "There's still some random lts4 at
intersections". The route's line went round the corner on the road, but its colours came from
a map snap of that line (`core.routing.trace_leg`'s fallback when an edge walk is refused),
and the snap skipped the junction's own point, within 10 m of the crosswalk node before it,
and joined the points either side by the shortest way: over the two crosswalks and the corner
sidewalk, some 15 m of last-resort footway (LTS 4), drawn red at a quiet corner. The planner's
snap now matches every point of its own line (`routemaker.trace_match.INTERPOLATION_M`).

This builds that corner as OSM maps it there: two quiet streets meeting square, a crosswalk
node on each about 9 m from the junction, the crosswalks and the corner sidewalk between them
(ridden only as a last resort), and asks the tiles to trace the route's line round it with
each map snap `trace_leg` asks for. No footway may be in the match.

Like tests/test_tile_build_access.py, it needs `valhalla_build_tiles`, `valhalla_service`
and `osmium` on PATH and skips without them (fails, with ROUTEMAKER_REQUIRE_TILE_BUILD=1).
The pipeline image has no pytest, so it also runs as a script:
scripts/check_tile_build_access.sh runs it there.
"""

from __future__ import annotations

import math
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from xml.sax.saxutils import quoteattr

import test_tile_build_access as tba

sys.path.insert(0, str(tba.REPO / "src"))
from routemaker import trace_match  # noqa: E402

LAT0, LON0 = 38.9344, -76.9928
STREET = {"highway": "residential", "rm:stress_tier": "1"}
LAST_RESORT = {
    "highway": "footway",
    "footway": "sidewalk",
    "rm:trail_class": "yes",
    "rm:sidewalk": "last_resort",
    "rm:stress_tier": "4",
}
CROSSING = {**LAST_RESORT, "footway": "crossing"}
FOOT_USES = {"footway", "sidewalk", "pedestrian_crossing", "pedestrian"}

# Metres east and north of the junction, as at 10th St NE and Otis St NE.
NODES = {
    1: (0, -300),  # 10th St, south
    2: (0, -9),  # 10th St's crosswalk node
    3: (0, 0),  # the junction
    4: (9, 0),  # Otis St's crosswalk node
    5: (300, 0),  # Otis St, east
    11: (-6, -9),  # 10th St's crosswalk, west end
    12: (6, -9),  # 10th St's crosswalk, east end: the corner sidewalk starts
    13: (9, -3),  # Otis St's crosswalk, south end: the corner sidewalk ends
    14: (9, 6),  # Otis St's crosswalk, north end
    15: (6, -300),  # the sidewalk down 10th St
    16: (300, -3),  # the sidewalk along Otis St
}
WAYS = [
    (101, [1, 2, 3], STREET),
    (102, [3, 4, 5], STREET),
    (201, [11, 2, 12], CROSSING),
    (202, [13, 4, 14], CROSSING),
    (203, [12, 13], LAST_RESORT),
    (204, [15, 12], LAST_RESORT),
    (205, [13, 16], LAST_RESORT),
]
# The route's line as the router drew it: up 10th St, round the corner, along Otis St.
LINE = [(0, -40), (0, -9), (0, 0), (9, 0), (80, 0)]


def _at(east: float, north: float) -> tuple[float, float]:
    lon = LON0 + east / (111_320 * math.cos(math.radians(LAT0)))
    return lon, LAT0 + north / 110_570


def _osm() -> str:
    lines = ['<?xml version="1.0" encoding="UTF-8"?>', '<osm version="0.6" generator="t">']
    for node, (east, north) in sorted(NODES.items()):
        lon, lat = _at(east, north)
        lines.append(f'<node id="{node}" version="1" lat="{lat:.7f}" lon="{lon:.7f}"/>')
    for way, refs, tags in WAYS:
        lines.append(f'<way id="{way}" version="1">')
        lines += [f'<nd ref="{ref}"/>' for ref in refs]
        lines += [f"<tag k={quoteattr(k)} v={quoteattr(v)}/>" for k, v in tags.items()]
        lines.append("</way>")
    lines.append("</osm>")
    return "\n".join(lines) + "\n"


def _matched(port: int, options: dict | None) -> list[tuple[int, str]]:
    body = {
        "shape": [{"lon": lon, "lat": lat} for lon, lat in (_at(*p) for p in LINE)],
        "shape_match": "map_snap",
        "costing": "bicycle",
        "filters": {"attributes": ["edge.way_id", "edge.use"], "action": "include"},
    }
    if options is not None:
        body["trace_options"] = options
    traced = tba._post(port, "trace_attributes", body)
    return [(edge["way_id"], edge["use"]) for edge in traced["edges"]]


def test_a_traced_corner_stays_on_the_streets(tmp_path: Path) -> None:
    missing = tba.missing_binaries()
    if missing:
        tba._skip_or_fail(missing)
    (tmp_path / "tiles").mkdir()
    (tmp_path / "fixture.osm").write_text(_osm())
    port = tba._free_port()
    config = tba._config(tmp_path, tba.REPO / "lua", port)
    env = {**tba.os.environ, "ROUTEMAKER_LUA_DIR": str(tba.REPO / "lua")}
    subprocess.run(
        ["osmium", "cat", "-O", str(tmp_path / "fixture.osm"), "-o", str(tmp_path / "f.osm.pbf")],
        check=True,
        capture_output=True,
        timeout=60,
    )
    built = subprocess.run(
        ["valhalla_build_tiles", "-c", str(config), str(tmp_path / "f.osm.pbf")],
        capture_output=True,
        text=True,
        timeout=tba.BUILD_TIMEOUT_S,
        env=env,
        preexec_fn=tba._limits,
    )
    assert built.returncode == 0, built.stderr[-2000:]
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
        for match, options in trace_match.MATCHES:
            if match != "map_snap":
                continue
            matched = _matched(port, options)
            ways = [way for way, _ in matched]
            if any(use in FOOT_USES for _, use in matched) or ways[0] != 101 or ways[-1] != 102:
                wrong.append(f"map snap {options}: {matched}")
        assert not wrong, "the corner was cut over the crosswalks:\n" + "\n".join(wrong)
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
            test_a_traced_corner_stays_on_the_streets(Path(work))
        except AssertionError as error:
            print(f"FAIL trace corners: {error}")
            return 1
    print("ok   trace corners: a routed leg traced round a corner stays on the streets")
    return 0


if __name__ == "__main__":
    sys.exit(main())
