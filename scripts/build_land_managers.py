"""Write an area's trail land managers (`routemaker.more_links`) from a researched list.

The owner, 2026-12-20: "The new areas still point to MORE, which isn't correct. Try to find a
land manager or some relevant map every time you add a mountain trail." Every area beyond the
home box lists the land managers of the places its mountain-bike trails lie in
(docs/OPERATIONS.md, "When the map grows to a new area").

Input: a JSON list, one object per place, as researched from each manager's own site:
  {"osm_park": the place's OpenStreetMap name (a park, forest or protected area) or null,
   "name", "manager", "url", "words": [names its trails carry, lower case],
   "cluster_lonlat": [lon, lat] for trails outside any mapped place, else null}
The script reads each place's outline from OpenStreetMap (Overpass) and writes one box per
tract (outer rings that touch are one tract), padded about 200 m, to
src/core/geodata/land-managers-<area>.json, which `more_links` loads.

    python3 scripts/build_land_managers.py western-md-pittsburgh managers.json
"""

from __future__ import annotations

import argparse
import json
import pathlib
import re
import sys
import urllib.parse
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parents[1]
OVERPASS = "https://maps.mail.ru/osm/tools/overpass/api/interpreter"
PAD = 0.002
# A trail outside any mapped place is placed by its names only inside this box round it.
CLUSTER_HALF = 0.01


def _overpass(query: str) -> list[dict]:
    data = urllib.parse.urlencode({"data": query}).encode()
    with urllib.request.urlopen(OVERPASS, data=data, timeout=900) as answer:
        return json.load(answer)["elements"]


def _escape(name: str) -> str:
    """The name as a literal in an Overpass regular expression inside double quotes."""
    name = re.sub(r"([.^$*+?()\[\]{}|])", r"\\\\\1", name)
    return name.replace('"', '\\"')


def _bbox(points) -> list[float]:
    lons = [p["lon"] for p in points]
    lats = [p["lat"] for p in points]
    return [min(lons), min(lats), max(lons), max(lats)]


def _touch(a, b) -> bool:
    return a[0] <= b[2] + PAD and b[0] <= a[2] + PAD and a[1] <= b[3] + PAD and b[1] <= a[3] + PAD


def tracts(element: dict) -> list[list[float]]:
    """One box per tract: a way's own box; a relation's outer rings, merged where they touch."""
    if element["type"] == "way":
        rings = [_bbox(element["geometry"])]
    else:
        rings = [
            _bbox(m["geometry"])
            for m in element.get("members", [])
            if m.get("role") == "outer" and m.get("geometry")
        ]
    merged: list[list[float]] = []
    for box in rings:
        joined = [m for m in merged if _touch(m, box)]
        for m in joined:
            merged.remove(m)
            box = [min(box[0], m[0]), min(box[1], m[1]), max(box[2], m[2]), max(box[3], m[3])]
        merged.append(box)
    return [
        [round(w - PAD, 4), round(s - PAD, 4), round(e + PAD, 4), round(n + PAD, 4)]
        for w, s, e, n in merged
    ]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("area")
    parser.add_argument("managers", type=pathlib.Path)
    args = parser.parse_args()
    area = json.loads((ROOT / "src/config/areas" / f"{args.area}.json").read_text())
    west = min(b[0] for b in area["boxes"])
    south = min(b[1] for b in area["boxes"])
    east = max(b[2] for b in area["boxes"])
    north = max(b[3] for b in area["boxes"])
    places = json.loads(args.managers.read_text())
    names = sorted({p["osm_park"] for p in places if p.get("osm_park")})
    bbox = f"({south},{west},{north},{east})"
    found: dict[str, list[list[float]]] = {}
    for start in range(0, len(names), 40):
        regex = "|".join(_escape(n) for n in names[start : start + 40])
        query = (
            "[out:json][timeout:900];("
            f'wr["boundary"~"^(protected_area|national_park)$"]["name"~"^({regex})$"]{bbox};'
            f'wr["leisure"~"^(park|nature_reserve)$"]["name"~"^({regex})$"]{bbox};'
            ");out geom;"
        )
        for element in _overpass(query):
            name = element.get("tags", {}).get("name")
            if name in names:
                found.setdefault(name, []).extend(tracts(element))
    out = []
    for p in places:
        if p.get("osm_park"):
            boxes = found.get(p["osm_park"])
            if not boxes:
                print(f"no outline on OpenStreetMap: {p['osm_park']}", file=sys.stderr)
                continue
        else:
            lon, lat = p["cluster_lonlat"]
            boxes = [[lon - CLUSTER_HALF, lat - CLUSTER_HALF, lon + CLUSTER_HALF, lat + CLUSTER_HALF]]
        boxes = [
            b for b in boxes if b[0] <= east and west <= b[2] and b[1] <= north and south <= b[3]
        ]
        words = sorted({p["name"].lower(), *(w.lower() for w in p.get("words") or ())})
        out.append(
            {
                "name": p["name"],
                "manager": p["manager"],
                "url": p["url"],
                "words": words,
                "boxes": sorted(boxes),
                # Only a cluster's own trail names place it, not its box (a box round a
                # point holds other land too).
                "places_by_box": bool(p.get("osm_park")),
            }
        )
    target = ROOT / "src/core/geodata" / f"land-managers-{args.area}.json"
    target.write_text(json.dumps(out, indent=1, ensure_ascii=False) + "\n")
    print(f"{len(out)} places -> {target.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
