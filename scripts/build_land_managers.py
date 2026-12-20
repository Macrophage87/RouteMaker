"""Write an area's trail land managers (`routemaker.more_links`) from a researched list.

The owner, 2026-12-20: "The new areas still point to MORE, which isn't correct. Try to find a
land manager or some relevant map every time you add a mountain trail." Every area beyond the
home box lists the land managers of the places its mountain-bike trails lie in
(docs/OPERATIONS.md, "When the map grows to a new area").

Input: a JSON list, one object per place, as researched from each manager's own site:
  {"osm_park": the place's OpenStreetMap name (a park, forest or protected area) or null,
   "name", "manager", "url", "words": [names its trails carry, lower case],
   "cluster_lonlat": [lon, lat] for trails outside any mapped place, else null,
   "osm_ids": ["relation/123", ...], optional: which of the places of that name is meant}
The script reads each place's outline from OpenStreetMap (Overpass) and writes one ring per
tract, widened about 50 m, to
src/core/geodata/land-managers-<area>.json, which `more_links` loads.

    python3 scripts/build_land_managers.py western-md-pittsburgh managers.json
"""

from __future__ import annotations

import argparse
import json
import pathlib
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parents[1]
OVERPASS = "https://maps.mail.ru/osm/tools/overpass/api/interpreter"
BUFFER = 0.0005
# A trail outside any mapped place is placed by its names only inside this box round it.
CLUSTER_HALF = 0.01


def _overpass(query: str) -> list[dict]:
    data = urllib.parse.urlencode({"data": query}).encode()
    for attempt in range(4):
        try:
            with urllib.request.urlopen(OVERPASS, data=data, timeout=900) as answer:
                return json.load(answer)["elements"]
        except (urllib.error.URLError, OSError):
            if attempt == 3:
                raise
            time.sleep(30 * (attempt + 1))
    return []


def _escape(name: str) -> str:
    """The name as a literal in an Overpass regular expression inside double quotes."""
    name = re.sub(r"([.^$*+?()\[\]{}|])", r"\\\\\1", name)
    return name.replace('"', '\\"')


def tracts(element: dict) -> list[list[list[float]]]:
    """The place's outline, one ring per tract: its outer rings (a relation's member ways joined
    into rings), widened by about 50 m so a trail along the edge counts, and simplified to about
    50 m. A box would take in the towns and private land inside and between a forest's tracts."""
    from shapely.geometry import LineString, Polygon
    from shapely.ops import polygonize, unary_union

    if element["type"] == "way":
        lines = [element["geometry"]]
    else:
        lines = [
            m["geometry"]
            for m in element.get("members", [])
            if m.get("role") == "outer" and m.get("geometry")
        ]
    lines = [LineString([(p["lon"], p["lat"]) for p in line]) for line in lines if len(line) > 1]
    if element["type"] == "way":
        shapes = [Polygon(lines[0].coords)] if len(lines[0].coords) > 3 else []
    else:
        shapes = list(polygonize(unary_union(lines)))
    merged = unary_union([shape.buffer(0) for shape in shapes]).buffer(BUFFER).simplify(BUFFER)
    parts = getattr(merged, "geoms", [merged])
    return [
        [[round(x, 4), round(y, 4)] for x, y in part.exterior.coords]
        for part in parts
        if not part.is_empty
    ]


def _clip(rings: list, boxes: list) -> list:
    """The rings cut to each of the area's boxes: land beyond them is another area's."""
    from shapely.geometry import Polygon, box

    out = []
    for ring in rings:
        shape = Polygon(ring).buffer(0)
        for b in boxes:
            cut = shape.intersection(box(*b))
            for part in getattr(cut, "geoms", [cut]):
                if part.geom_type == "Polygon" and not part.is_empty:
                    out.append([[round(x, 4), round(y, 4)] for x, y in part.exterior.coords])
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("area")
    parser.add_argument("managers", type=pathlib.Path)
    parser.add_argument(
        "--geometry",
        type=pathlib.Path,
        help="a saved Overpass answer (out geom) holding the places, instead of asking Overpass",
    )
    args = parser.parse_args()
    area = json.loads((ROOT / "src/config/areas" / f"{args.area}.json").read_text())
    west = min(b[0] for b in area["boxes"])
    south = min(b[1] for b in area["boxes"])
    east = max(b[2] for b in area["boxes"])
    north = max(b[3] for b in area["boxes"])
    places = json.loads(args.managers.read_text())
    names = sorted({p["osm_park"] for p in places if p.get("osm_park")})
    bbox = f"({south},{west},{north},{east})"
    found: dict[str, list] = {}
    if args.geometry:
        elements = json.loads(args.geometry.read_text())["elements"]
    else:
        elements = []
        for start in range(0, len(names), 15):
            regex = "|".join(_escape(n) for n in names[start : start + 15])
            query = (
                "[out:json][timeout:900];("
                f'wr["boundary"~"^(protected_area|national_park)$"]["name"~"^({regex})$"]{bbox};'
                f'wr["leisure"~"^(park|nature_reserve)$"]["name"~"^({regex})$"]{bbox};'
                ");out geom;"
            )
            elements += _overpass(query)
    # A name many parks share ("Riverview Park"): the list's osm_ids pick the one meant.
    chosen = {i for p in places for i in p.get("osm_ids") or ()}
    pinned = {p["osm_park"] for p in places if p.get("osm_ids")}
    for element in elements:
        name = element.get("tags", {}).get("name")
        if name in pinned and f"{element['type']}/{element['id']}" not in chosen:
            continue
        if name in names:
            found.setdefault(name, []).extend(tracts(element))
    out = []
    for p in places:
        if p.get("osm_park"):
            rings = found.get(p["osm_park"])
            if not rings:
                print(f"no outline on OpenStreetMap: {p['osm_park']}", file=sys.stderr)
                continue
        else:
            lon, lat = p["cluster_lonlat"]
            w, e = lon - CLUSTER_HALF, lon + CLUSTER_HALF
            s_, n = lat - CLUSTER_HALF, lat + CLUSTER_HALF
            rings = [[[w, s_], [e, s_], [e, n], [w, n], [w, s_]]]
        rings = _clip(rings, area["boxes"])
        words = sorted({p["name"].lower(), *(w.lower() for w in p.get("words") or ())})
        out.append(
            {
                "name": p["name"],
                "manager": p["manager"],
                "url": p["url"],
                "words": words,
                "rings": sorted(rings),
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
