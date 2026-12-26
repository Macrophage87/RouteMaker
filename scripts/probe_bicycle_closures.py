#!/usr/bin/env python3
"""After a swap: do the serving routers keep singletrack closed to bicycles?

The rebuild's VALIDATE_TILES stage checks the staged tiles before the swap
(`pipeline.run.assert_bicycle_closures_reached_the_tiles`). This asks the same
question of what is actually being served, which also catches a router that was
never restarted onto the new build (docs/OPERATIONS.md, "After a rebuild:
restart the routers"). Run it in the `rebuild` container, which has this
script, the rebuild's reports and the routers' addresses:

    docker compose exec -T rebuild python3 scripts/probe_bicycle_closures.py locate
    docker compose exec -T rebuild python3 scripts/probe_bicycle_closures.py trip \\
        --preset default --from=-77.0063,38.8973 --to=-76.6158,39.3074 \\
        --avoid-ways <reports>/singletrack-ways.txt --host <allowed host>

where <reports> is the serving build's reports folder, which `locate` prints:
/data/rebuild/cloud-reports/<build id>/reports after a cloud build, else
/data/rebuild/reports.

`locate` reads the probes VALIDATE_TILES wrote (`bicycle-closure-probes.csv`) and asks
every router, with one pedestrian `/locate` each, whether any probed way has an
edge a bicycle may use. Pedestrian, because a bicycle locate finds no edge on a
closed way, which a missed snap also produces; the way's own edges then say
`access.bicycle` (SINGLETRACK-review-r0, finding 7). Exit 1 if any is open, or
if a router that keeps trails found none of the probed ways at all.

`trip` plans a route through the api, as the planner would, map-matches its
geometry on the router that served it and reports the distance it rides on the
ways it must avoid. Exit 1 if that is more than nothing.

Bounded: at most MAX_PROBES probes, and every request has a timeout. It reads
and writes nothing else.
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from pipeline import tiles  # noqa: E402
from pipeline.tiles import built_as  # noqa: E402

DATA_ROOT = Path(os.environ.get("DATA_ROOT", "/data"))
# A local rebuild writes its reports here; a cloud build's are unpacked by
# scripts/cloud/import-result.sh to rebuild/cloud-reports/<build id>/reports/ and
# this folder keeps whatever the last local rebuild wrote (serving_reports).
REPORTS = DATA_ROOT / "rebuild" / "reports"
CLOUD_REPORTS = DATA_ROOT / "rebuild" / "cloud-reports"
TILES = DATA_ROOT / "tiles"
ROUTERS = {
    "standard": os.environ.get("VALHALLA_STANDARD_URL", "http://valhalla-standard:8002"),
    "no-trail": os.environ.get("VALHALLA_NO_TRAIL_URL", "http://valhalla-no-trail:8002"),
    "ebike": os.environ.get("VALHALLA_EBIKE_URL", "http://valhalla-ebike:8002"),
    "weekend": os.environ.get("VALHALLA_WEEKEND_URL", "http://valhalla-weekend:8002"),
    "offroad": os.environ.get("VALHALLA_OFFROAD_URL", "http://valhalla-offroad:8002"),
    "mtb": os.environ.get("VALHALLA_MTB_URL", "http://valhalla-mtb:8002"),
    "paved": os.environ.get("VALHALLA_PAVED_URL", "http://valhalla-paved:8002"),
    "paved-weekend": os.environ.get(
        "VALHALLA_PAVED_WEEKEND_URL", "http://valhalla-paved-weekend:8002"
    ),
}
OFFROAD = "offroad"
MTB = "mtb"
PAVED = "paved"
PAVED_WEEKEND = "paved-weekend"
# Behind the compose profile `offroad`: skipped where they are not running.
PROFILED = (OFFROAD, MTB, PAVED, PAVED_WEEKEND)
# The off-road graph reopens the mountain-bike class on purpose.
OFFROAD_KEEPS = ("mtb",)
# The Mountain Bike graph (docs/MTB-TOPO-PLAN.md, slice 6) also reopens rated singletrack
# that nothing but its rating closes (pipeline.trail_closures.mtb_graph_keeps). The probe
# file marks those probes (`mtb_graph_open` = 1), so that router is still held to the
# undrawn singletrack. A file from a rebuild before that column leaves out every singletrack
# probe on it instead (MTB_KEEPS); the rebuild's own readback held the undrawn ones closed.
MTB_KEEPS = ("mtb", "singletrack")
KEEPS = {OFFROAD: OFFROAD_KEEPS, MTB: MTB_KEEPS}
# The gate writes 40 singletracks, 20 OSM closures and 8 per NO-BIKE-PATHS reason
# (pipeline.run.CLOSURE_GATE_*): 204 on the 2026-11-03 build, so 200 refused it.
MAX_PROBES = 400
TIMEOUT_S = 60
MILE_M = 1609.344


def serving_reports(tiles: Path = TILES, cloud_reports: Path = CLOUD_REPORTS) -> Path:
    """The reports of the build being served: the cloud build's own when the standard
    graph's `current` names a build whose reports import-result.sh unpacked, else the
    local rebuild's. Without this, after a cloud build the probe read the last local
    rebuild's list, which named ways the new build no longer has (2026-11-03: five
    false OPENs from a 2026-10-11 list)."""
    # A spot fixed copy (<build>-1, manage.py spot_fix_routers) has the closures of its build.
    cloud = cloud_reports / built_as(tiles / "standard" / "current") / "reports"
    return cloud if (cloud / "bicycle-closure-probes.csv").is_file() else REPORTS


def _post(url: str, body: dict, headers: dict[str, str] | None = None) -> object:
    request = urllib.request.Request(
        url, json.dumps(body).encode(), {"Content-Type": "application/json", **(headers or {})}
    )
    with urllib.request.urlopen(request, timeout=TIMEOUT_S) as response:
        return json.load(response)


def read_probes(path: Path) -> list[tiles.ClosureProbe]:
    return read_probe_file(path)[0]


def read_probe_file(path: Path) -> tuple[list[tiles.ClosureProbe], set[int] | None]:
    """The probes, and the way ids the Mountain Bike graph opens on purpose (None where the
    file predates the `mtb_graph_open` column). The off-road graph's are `offroad_opens`."""
    with path.open(newline="") as handle:
        reader = csv.DictReader(handle)
        rows = list(reader)
        marked = "mtb_graph_open" in (reader.fieldnames or ())
    probes = [
        tiles.ClosureProbe(
            int(row["way_id"]), float(row["lon"]), float(row["lat"]), row.get("reason") or ""
        )
        for row in rows
    ]
    if len(probes) > MAX_PROBES:
        raise SystemExit(f"{len(probes)} probes in {path}; at most {MAX_PROBES}")
    mtb_open = {int(row["way_id"]) for row in rows if row.get("mtb_graph_open") == "1"}
    return probes, (mtb_open if marked else None)


def offroad_opens(path: Path) -> set[int] | None:
    """The way ids the off-road graph opens on purpose (`offroad_graph_open`), or None where
    the file predates that column (the graph then keeps the mountain-bike class alone)."""
    with path.open(newline="") as handle:
        reader = csv.DictReader(handle)
        rows = list(reader)
        if "offroad_graph_open" not in (reader.fieldnames or ()):
            return None
    return {int(row["way_id"]) for row in rows if row.get("offroad_graph_open") == "1"}


def held_on(
    name: str, probes: list, mtb_open: set[int] | None, offroad_open: set[int] | None = None
) -> list:
    """The probes a router must find closed: all but what its graph opens on purpose. The
    off-road graph also keeps the low-level rated singletrack since the owner's choice of
    2026-10-19 (pipeline.trail_closures.offroad_graph_keeps; `offroad_graph_open`)."""
    if name == MTB and mtb_open is not None:
        return [p for p in probes if p.way_id not in mtb_open]
    if name == OFFROAD and offroad_open is not None:
        return [p for p in probes if p.way_id not in offroad_open]
    return [p for p in probes if p.reason not in KEEPS.get(name, ())]


def locate(args: argparse.Namespace) -> int:
    probes, mtb_open = read_probe_file(args.probes)
    offroad_open = offroad_opens(args.probes)
    if not probes:
        print(f"no probes in {args.probes}: the last rebuild had no closure to check")
        return 0
    failed = False
    for name, url in ROUTERS.items():
        held = held_on(name, probes, mtb_open, offroad_open)
        try:
            answer = _post(f"{url}/locate", tiles.closure_locate_request(held))
        except urllib.error.URLError as error:
            # The off-road and Mountain Bike routers are behind the compose profile
            # `offroad`, off on the small host and the beta: no container, so no name or
            # no listener.
            # That alone is skipped (REBUILD-BUNDLE operations review, S6); an HTTP
            # error from a running router, or any other router unreachable, still fails.
            if name not in PROFILED or isinstance(error, urllib.error.HTTPError):
                raise
            print(f"{name}: not running, skipped ({error.reason})")
            continue
        readback = tiles.closure_readback(held, answer)
        verdict = "ok"
        if readback.open_to_bicycles:
            verdict = "OPEN: " + " ".join(str(w) for w in readback.open_to_bicycles)
            failed = True
        elif name != "no-trail" and not readback.found:
            verdict = "FOUND NONE: is this router serving the new build?"
            failed = True
        print(f"{name}: {readback.probed} probed, {readback.found} found, {verdict}")
    return 1 if failed else 0


def _lonlat(text: str) -> list[float]:
    lon, lat = (float(part) for part in text.split(","))
    return [lon, lat]


def trip(args: argparse.Namespace) -> int:
    avoid = set(args.avoid_way)
    if args.avoid_ways:
        avoid |= {int(line) for line in args.avoid_ways.read_text().split() if line.strip()}
    if not avoid:
        raise SystemExit("name the ways to avoid: --avoid-way ID or --avoid-ways FILE")
    route = _post(
        f"{args.api}/api/route",
        {"points": [args.start, args.end], "preset": args.preset, "confirm_long": True},
        {"Host": args.host, "X-Forwarded-Proto": "https"},
    )
    coordinates = route["geometry"]["coordinates"]
    # Bicycle costing: the route only uses edges a bicycle may ride, and on a
    # router that still serves open singletrack those edges include it.
    matched = _post(
        f"{ROUTERS[route['variant']]}/trace_attributes",
        {
            "shape": [{"lon": lon, "lat": lat} for lon, lat, *_ in coordinates],
            "costing": "bicycle",
            "shape_match": "map_snap",
            "filters": {"attributes": ["edge.way_id", "edge.length"], "action": "include"},
        },
    )
    on_avoided: dict[int, float] = {}
    for edge in matched.get("edges", []):
        if edge.get("way_id") in avoid:
            on_avoided[edge["way_id"]] = on_avoided.get(edge["way_id"], 0.0) + 1000 * float(
                edge.get("length") or 0.0
            )
    metres = sum(on_avoided.values())
    print(
        f"{args.preset} on {route['variant']}: {route['distance_m'] / MILE_M:.1f} mi, "
        f"{metres / MILE_M:.2f} mi [{metres / 1000:.2f} km] on the ways to avoid"
        + (
            ": " + ", ".join(f"{w} {m:.0f} m" for w, m in sorted(on_avoided.items()))
            if on_avoided
            else ""
        )
    )
    return 1 if metres > 0 else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    commands = parser.add_subparsers(dest="command", required=True)
    probe = commands.add_parser("locate", help="the rebuild's closure probes, on every router")
    probe.add_argument(
        "--probes",
        type=Path,
        default=None,
        help="default: the serving build's bicycle-closure-probes.csv (serving_reports)",
    )
    probe.set_defaults(handler=locate)
    ride = commands.add_parser("trip", help="a planned route, and its distance on avoided ways")
    ride.add_argument("--preset", required=True)
    ride.add_argument(
        "--from", dest="start", type=_lonlat, required=True, help="lon,lat, written --from=LON,LAT"
    )
    ride.add_argument("--to", dest="end", type=_lonlat, required=True, help="--to=LON,LAT")
    ride.add_argument("--avoid-way", type=int, action="append", default=[])
    ride.add_argument("--avoid-ways", type=Path, help="a file of way ids, one per line")
    ride.add_argument("--api", default="http://api:8000")
    ride.add_argument(
        "--host",
        default=(os.environ.get("DJANGO_ALLOWED_HOSTS", "localhost").split(",")[0].strip()),
        help="a host the api allows (DJANGO_ALLOWED_HOSTS)",
    )
    ride.set_defaults(handler=trip)
    args = parser.parse_args(argv)
    if args.command == "locate" and args.probes is None:
        args.probes = serving_reports() / "bicycle-closure-probes.csv"
        print(f"probes: {args.probes}")
    return args.handler(args)


if __name__ == "__main__":
    sys.exit(main())
