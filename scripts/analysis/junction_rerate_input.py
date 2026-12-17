#!/usr/bin/env python3
"""The junction raters' input for a re-rate: turn lanes, one intersection an item, reports.

    python scripts/analysis/junction_rerate_input.py --export junctions-20261114.jsonl.gz \\
        --ids ids.txt --out rerate/ [--reports reports.json] [--cache osm-cache/]

The 2026-11-14 junction export (sweep-export/junctions-20261114.README.md) gave raters each
arm's lane count and one-way flag, but not the lanes marked for turning, and it merged nodes
within 30 m that share a road name, which chains along a divided road: 3rd St NW at
Constitution Ave and at Pennsylvania Ave, a block apart, came out as one junction, so the left
rated for Constitution Ave (LTS 4.5) was read for every left at Pennsylvania Ave too (the owner,
2026-12-04: "This is an LTS4 left turn, but it's a protected left."). For the junctions in
`--ids` this:

- adds `turn_lanes` to each road arm that ends at the junction: the lanes marked for turning on
  its approach (`turn:lanes`, or `:forward`/`:backward` for the end that is here), as
  OpenStreetMap has them now (the brief reads lanes marked left only); None otherwise;
- splits an item whose intersection nodes (where two named roads meet, or a signal; crosswalks,
  driveways and paths left out) fall into groups more than `SPLIT_M` apart, meeting different
  roads, into one item per group, each with the arms on its own nodes and the other nodes
  nearest it, and a new id (`j` and its smallest node id, as the export's);
- adds `rider_reports` from `--reports` (`{"<node id>": ["what the rider saw", ...]}`), to the
  item holding that node: what a rider saw on the spot, which the brief weighs as evidence;
- adds `gap_wait_s`, the computed wait for a gap across the busiest road where nothing stops
  it (`routemaker.gap_wait`), for the raters to weigh.

Ways and nodes are read from the OpenStreetMap API in batches (`--cache` keeps them); an arm
whose way is gone from the map is left out. Writes `items.jsonl` (the raters' input) and
`junction-nodes.tsv` (`junction`, `node`, `lon`, `lat`, positions as the map has them now).
Read only: nothing is loaded. `load_junction_raters` replaces every row, so the re-rated
junctions go into the run's full files: each re-rated item's rows REPLACE its old junction's
rows (a split junction's old id and nodes are removed first), never appended beside them.
"""

from __future__ import annotations

import argparse
import gzip
import json
import math
import sys
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from routemaker.gap_wait import item_gap_wait_s  # noqa: E402

API = "https://api.openstreetmap.org/api/0.6"
# Two junction nodes this far apart are two intersections, not the carriageways of one road:
# a divided road's carriageways sit some 10-30 m apart (the export merged at 30 m), a city
# block is 60 m or more. Our default (unmeasured).
SPLIT_M = 40.0
BATCH = 400
TURN_KEYS = ("turn:lanes", "turn:lanes:forward", "turn:lanes:backward")
ROAD_CLASSES = {
    "motorway",
    "trunk",
    "primary",
    "secondary",
    "tertiary",
    "unclassified",
    "residential",
    "living_street",
    "service",
    "motorway_link",
    "trunk_link",
    "primary_link",
    "secondary_link",
    "tertiary_link",
}


def metres(a: tuple[float, float], b: tuple[float, float]) -> float:
    dx = (a[0] - b[0]) * math.cos(math.radians((a[1] + b[1]) / 2)) * 111_320
    dy = (a[1] - b[1]) * 110_540
    return math.hypot(dx, dy)


def fetch(kind: str, ids: list[int], cache: Path | None) -> dict[int, dict]:
    """`kind` ("node" or "way") elements by id: a way's tags and nodes, a node's place and tags."""
    found: dict[int, dict] = {}
    store = cache / f"{kind}s.json" if cache else None
    if store and store.exists():
        found = {int(k): v for k, v in json.loads(store.read_text()).items()}
    wanted = sorted(set(ids) - set(found))
    for start in range(0, len(wanted), BATCH):
        chunk = wanted[start : start + BATCH]
        url = f"{API}/{kind}s.json?{kind}s=" + ",".join(map(str, chunk))
        elements = []
        try:
            elements = _get(url)
        except urllib.error.HTTPError as error:
            if error.code not in (404, 410):
                raise
            for one in chunk:  # a deleted element in the batch: one at a time
                try:
                    elements += _get(f"{API}/{kind}/{one}.json")
                except urllib.error.HTTPError:
                    pass
        for e in elements:
            if e.get("visible", True) is False:
                continue
            if kind == "node":
                found[e["id"]] = {"lon": e["lon"], "lat": e["lat"], "tags": e.get("tags", {})}
            else:
                found[e["id"]] = {"tags": e.get("tags", {}), "nodes": e.get("nodes", [])}
        time.sleep(1)
    if store:
        store.write_text(json.dumps(found))
    return found


def _get(url: str) -> list[dict]:
    for attempt in range(4):
        try:
            request = urllib.request.Request(
                url, headers={"User-Agent": "routemaker-junctions/1.0"}
            )
            with urllib.request.urlopen(request, timeout=60) as answer:
                return json.load(answer)["elements"]
        except urllib.error.HTTPError:
            raise
        except OSError:
            time.sleep(5 * (attempt + 1))
    raise OSError(f"could not read {url}")


def groups(core: dict[int, tuple[float, float]]) -> list[set[int]]:
    """Junction nodes linked when within SPLIT_M of another in the group (single linkage)."""
    left = set(core)
    out = []
    while left:
        seed = left.pop()
        group, todo = {seed}, [seed]
        while todo:
            here = todo.pop()
            near = {n for n in left if metres(core[here], core[n]) <= SPLIT_M}
            left -= near
            group |= near
            todo.extend(near)
        out.append(group)
    return out


def turn_lanes(way: dict, here: set[int]) -> str | None:
    """The lanes marked for turning on the way's approach to this junction, or None.

    `turn:lanes` describes the lanes where a way ends, in its direction of travel: a one-way's
    (or `:forward`) at its last node, `:backward` at its first. A way that runs on to another
    intersection keeps the lanes of the end it reaches there, not of this one."""
    tags, ends = way.get("tags", {}), way.get("nodes", [])
    if not ends:
        return None
    # A one-way drawn against the traffic leaves at its last node: its lanes are the first node's.
    if ends[-1] in here and tags.get("oneway") != "-1":
        oneway = tags.get("oneway") in ("yes", "1", "true")
        return tags.get("turn:lanes" if oneway else "turn:lanes:forward") or (
            tags.get("turn:lanes") if not oneway and "lanes:forward" not in tags else None
        )
    if ends[0] in here:
        return tags.get("turn:lanes:backward") or (
            tags.get("turn:lanes") if tags.get("oneway") == "-1" else None
        )
    return None


def _with_turn_lanes(item: dict, ways: dict) -> None:
    here = set(item["osm_nodes"])
    for leg in item["legs"]:
        for arm in leg["arms"]:
            if arm.get("class") in ROAD_CLASSES:
                arm["turn_lanes"] = turn_lanes(ways.get(arm["osm_way"], {}), here)


def items_of(item: dict, ways: dict, nodes: dict, reports: dict[str, list[str]]) -> list[dict]:
    """The item with turn lanes on its arms, split into one item per intersection."""
    placed = {n: (nodes[n]["lon"], nodes[n]["lat"]) for n in item["osm_nodes"] if n in nodes}
    names = {n: _roads_at(n, item, ways) for n in placed}
    core = {
        n: p
        for n, p in placed.items()
        if len(names[n]) >= 2 or nodes[n]["tags"].get("highway") == "traffic_signals"
    }
    parts = _same_roads_joined(groups(core) if core else [], names)
    if len(parts) <= 1:
        _with_turn_lanes(item, ways)
        _add_reports(item, reports)
        item["gap_wait_s"] = item_gap_wait_s(item)
        return [item]
    # Crosswalk, driveway and path nodes go with the nearest intersection.
    fixed = [frozenset(g) for g in parts]
    for n, p in placed.items():
        if n not in core:
            at = min(range(len(fixed)), key=lambda i: min(metres(p, core[c]) for c in fixed[i]))
            parts[at].add(n)
    out = []
    for part in sorted(parts, key=min):
        piece = json.loads(json.dumps(item))
        piece["id"] = f"j{min(part)}"
        piece["split_from"] = item["id"]
        piece["osm_nodes"] = sorted(part)
        mine = set(part)
        legs = []
        for leg in piece["legs"]:
            arms = [
                a for a in leg["arms"] if mine & set(ways.get(a["osm_way"], {}).get("nodes", []))
            ]
            if arms:
                legs.append({**leg, "arms": arms})
        piece["legs"] = legs
        piece["control"] = piece.get("control") or {}
        tags = piece["control"].get("node_tags") or {}
        piece["control"]["node_tags"] = {k: v for k, v in tags.items() if int(k) in mine}
        piece["control"]["traffic_signals"] = any(
            v.get("highway") == "traffic_signals" or v.get("crossing") == "traffic_signals"
            for v in piece["control"]["node_tags"].values()
        )
        pts = [placed[n] for n in part]
        piece["lon"] = round(sum(p[0] for p in pts) / len(pts), 6)
        piece["lat"] = round(sum(p[1] for p in pts) / len(pts), 6)
        _with_turn_lanes(piece, ways)
        _add_reports(piece, reports)
        piece["gap_wait_s"] = item_gap_wait_s(piece)
        out.append(piece)
    return out


def _same_roads_joined(parts: list[set[int]], names: dict[int, set]) -> list[set[int]]:
    """Groups where the same roads meet are one intersection: a divided road with a wide median
    crosses another at two nodes more than SPLIT_M apart. Two intersections a block apart meet
    different roads (3rd St at Constitution Ave, 3rd St at Pennsylvania Ave)."""
    joined: list[tuple[frozenset, set[int]]] = []
    for part in parts:
        roads = frozenset().union(*(names[n] for n in part))
        for seen, group in joined:
            if seen == roads:
                group |= part
                break
        else:
            joined.append((roads, set(part)))
    return [group for _, group in joined]


def _roads_at(node: int, item: dict, ways: dict) -> set:
    """The roads meeting at the node: their names (a driveway or a path not counting)."""
    roads = set()
    for leg in item["legs"]:
        for arm in leg["arms"]:
            way = ways.get(arm["osm_way"], {})
            if (
                arm.get("class") in ROAD_CLASSES
                and arm.get("class") != "service"
                and node in way.get("nodes", ())
            ):
                roads.add(arm.get("name") or arm.get("ref") or arm["osm_way"])
    return roads


def _add_reports(item: dict, reports: dict[str, list[str]]) -> None:
    said = [text for n in item["osm_nodes"] for text in reports.get(str(n), [])]
    if said:
        item["rider_reports"] = said


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--export", required=True, type=Path)
    parser.add_argument("--ids", type=Path, help="junction ids, one a line (default: all)")
    parser.add_argument("--reports", type=Path)
    parser.add_argument("--cache", type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    wanted = set(args.ids.read_text().split()) if args.ids else None
    reports = json.loads(args.reports.read_text()) if args.reports else {}
    opener = gzip.open if args.export.suffix == ".gz" else open
    with opener(args.export, "rt") as lines:
        items = [i for i in map(json.loads, lines) if wanted is None or i["id"] in wanted]
    if args.cache:
        args.cache.mkdir(parents=True, exist_ok=True)
    way_ids = [a["osm_way"] for i in items for leg in i["legs"] for a in leg["arms"]]
    ways = fetch("way", way_ids, args.cache)
    nodes = fetch("node", [n for i in items for n in i["osm_nodes"]], args.cache)
    args.out.mkdir(parents=True, exist_ok=True)
    split = written = 0
    with (
        open(args.out / "items.jsonl", "w") as out,
        open(args.out / "junction-nodes.tsv", "w") as tsv,
    ):
        tsv.write("junction\tnode\tlon\tlat\n")
        for item in items:
            pieces = items_of(item, ways, nodes, reports)
            split += len(pieces) > 1
            for piece in pieces:
                out.write(json.dumps(piece) + "\n")
                written += 1
                for n in piece["osm_nodes"]:
                    if n in nodes:
                        tsv.write(f"{piece['id']}\t{n}\t{nodes[n]['lon']}\t{nodes[n]['lat']}\n")
    print(f"{len(items)} junctions read, {split} split, {written} items written to {args.out}")


if __name__ == "__main__":
    main()
