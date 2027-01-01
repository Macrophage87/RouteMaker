#!/usr/bin/env python3
"""The federal wilderness areas that touch the map's areas, from Wilderness Connect, and New York's
own in the Adirondack and Catskill Parks, from the USGS Protected Areas Database.

Bicycles are not allowed in federally designated Wilderness: the Wilderness Act, 16 U.S.C. 1133(c)
("no other form of mechanical transport"), and each agency's own rule (36 CFR 261.18 for the
national forests, 36 CFR 4.30 for the parks, 50 CFR 35.5 for the refuges). Two committed files:

- `src/core/geodata/wilderness.geojson`, read by the map rebuild, which closes the trails inside
  (`pipeline.restricted_areas.wilderness_closures`); simplified to about 5 m.
- `frontend/src/amenity-data/wilderness.json`, drawn on the map; simplified to about 10 m.

    python3 scripts/build_wilderness.py            # fetch and write both
    python3 scripts/build_wilderness.py --check    # say what would change, write nothing

Source: "Wilderness Areas in the United States", Wilderness Connect, University of Montana (ArcGIS
item 52c7896cdfab4660a595e6f6a7ef0e4d), redrawn yearly from the agencies' own boundaries: "This data
is available for public use of any kind. Crediting Wilderness Connect is requested." Run it when a
map area is added (it takes every area's boxes, served yet or not) and once a year. The first file
records the boxes asked for (`boxes`), and the rebuild's preflight refuses a map area outside them.
It refuses to drop an area the committed file has unless given --allow-fewer. Needs shapely.

New York's (`fetch_new_york`): PAD-US 4.1, "These data are in the public domain" (its metadata;
DEC's own layer may not be redistributed). Bicycles are barred in the Adirondacks' wilderness
(6 NYCRR 196.7(b)) and the Catskills' (the Catskill Park State Land Master Plan); in the
Adirondacks' primitive and canoe areas, but for public roads and the roads DEC opens to them
(196.7(c), (d)), so there the rule closes trails alone (`trails_only`) and the map's picture
leaves them out. The Catskills' primitive bicycle corridors are open to bicycles, and are gaps
in the wilderness round them.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.parse
import urllib.request
from datetime import UTC, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from build_campsites import every_box  # noqa: E402

REPO = Path(__file__).resolve().parents[1]
RULE_FILE = REPO / "src" / "core" / "geodata" / "wilderness.geojson"
MAP_FILE = REPO / "frontend" / "src" / "amenity-data" / "wilderness.json"
LAYER = (
    "https://services1.arcgis.com/ERdCHt0sNM6dENSD/arcgis/rest/services/"
    "Wilderness_Areas_in_the_United_States/FeatureServer/0"
)
FIELDS = "NAME,STATE,Agency,URL,WID"
CREDIT = "Wilderness Connect, University of Montana"
NEW_YORK_LAYER = (
    "https://services.arcgis.com/v01gqwM5QqNysAAi/arcgis/rest/services/"
    "Manager_Name_PADUS/FeatureServer/0"
)
NEW_YORK_CREDIT = (
    "U.S. Geological Survey, Protected Areas Database of the United States (PAD-US) 4.1"
)
# DEC's Forest Preserve units as PAD-US holds them, by the classes the rules name.
NEW_YORK_WHERE = (
    "State_Nm='NY' AND Category='Fee' AND Loc_Ds='FOREST PRESERVE' AND "
    "(Des_Tp='SW' OR Unit_Nm LIKE '%Primitive Area' OR Unit_Nm LIKE '%Canoe Area')"
)
# Its former all-season roads are open to bicycles (Adirondack Park State Land Master Plan, November
# 2025, "Primitive", Bicycles (b)), and the data does not say which they are.
NEW_YORK_LEFT_OUT = frozenset({"Essex Chain Lakes Primitive Area"})
# The Catskill Park lies south of this latitude, the Adirondack Park north of it.
PARKS_PARTED_AT = 42.8
ADIRONDACK_RULE = "6 NYCRR 196.7; Adirondack Park State Land Master Plan"
CATSKILL_RULE = "Catskill Park State Land Master Plan"
# Degrees of simplification: about 5 m for the rule, 10 m for the picture. Our defaults.
RULE_TOLERANCE = 0.00005
MAP_TOLERANCE = 0.0001
# The layer allows about 60 of these questions a minute, and says so with a 429 in the body:
# wait and ask again. Our defaults.
TRIES = 4
BUSY_WAIT_S = 30


def fetch(box) -> list[dict]:
    """The layer's areas whose shape touches the box, as GeoJSON features in WGS 84."""
    query = {
        "where": "1=1",
        "geometry": ",".join(str(v) for v in box),
        "geometryType": "esriGeometryEnvelope",
        "inSR": "4326",
        "outSR": "4326",
        "outFields": FIELDS,
        "geometryPrecision": "6",
        "f": "geojson",
    }
    ask = urllib.request.Request(
        f"{LAYER}/query?{urllib.parse.urlencode(query)}",
        headers={"User-Agent": "wilderness-data-build/1.0"},
    )
    for _ in range(TRIES):
        with urllib.request.urlopen(ask, timeout=120) as answer:
            doc = json.loads(answer.read())
        if doc.get("error", {}).get("code") != 429:
            break
        time.sleep(BUSY_WAIT_S)
    if "features" not in doc:
        raise ValueError(f"the layer gave no features: {str(doc)[:200]}")
    if doc.get("exceededTransferLimit") or doc.get("properties", {}).get("exceededTransferLimit"):
        raise ValueError("the layer cut its answer short: ask for a smaller box")
    return doc["features"]


def fetch_new_york() -> list[dict]:
    """New York's wilderness, primitive and canoe areas, in the shape `fetch` gives."""
    query = {
        "where": NEW_YORK_WHERE,
        "outSR": "4326",
        "outFields": "Unit_Nm,Des_Tp,Source_PAID",
        "geometryPrecision": "6",
        "f": "geojson",
    }
    ask = urllib.request.Request(
        f"{NEW_YORK_LAYER}/query?{urllib.parse.urlencode(query)}",
        headers={"User-Agent": "wilderness-data-build/1.0"},
    )
    with urllib.request.urlopen(ask, timeout=120) as answer:
        doc = json.loads(answer.read())
    if not doc.get("features") or doc.get("properties", {}).get("exceededTransferLimit"):
        raise ValueError(f"PAD-US gave no whole answer: {str(doc)[:200]}")
    return new_york_areas(doc["features"])


def new_york_areas(features: list[dict]) -> list[dict]:
    """PAD-US's features with this file's properties, each with its park's rule."""
    from shapely.geometry import shape

    out = []
    for f in features:
        p = f["properties"]
        name = " ".join(p["Unit_Nm"].split()).replace("Mckenzie", "McKenzie")
        if name in NEW_YORK_LEFT_OUT:
            continue
        adirondacks = shape(f["geometry"]).bounds[1] > PARKS_PARTED_AT
        own = {
            "WID": p["Source_PAID"],
            "NAME": name,
            "Agency": "NYSDEC",
            "URL": "",
            "rule": ADIRONDACK_RULE if adirondacks else CATSKILL_RULE,
        }
        if p["Des_Tp"] != "SW":
            own["trails_only"] = True
        out.append({"type": "Feature", "properties": own, "geometry": f["geometry"]})
    return out


def shaped(features: list[dict], tolerance: float) -> list[dict]:
    """The features simplified, polygons only, by name, with the properties the map uses."""
    import shapely
    from shapely.geometry import mapping, shape

    out = []
    for f in sorted(features, key=lambda f: (f["properties"]["NAME"], str(f["properties"]["WID"]))):
        geom = shapely.make_valid(shape(f["geometry"])).simplify(tolerance)
        geom = shapely.set_precision(geom, 1e-5)
        # make_valid can leave a collection of polygons and stray lines: two levels deep at most.
        pieces = [g for part in shapely.get_parts(geom) for g in shapely.get_parts(part)]
        parts = [g for g in pieces if g.geom_type == "Polygon" and g.area > 0]
        if not parts:
            raise ValueError(f"{f['properties']['NAME']}: nothing left of its shape")
        geom = shapely.MultiPolygon(parts) if len(parts) > 1 else parts[0]
        p = f["properties"]
        out.append(
            {
                "type": "Feature",
                "properties": {
                    "id": f"w{p['WID']}",
                    "name": " ".join(p["NAME"].split()),
                    "agency": p["Agency"],
                    "url": p["URL"],
                    **{key: p[key] for key in ("rule", "trails_only") if key in p},
                },
                "geometry": json.loads(json.dumps(mapping(geom))),
            }
        )
    return out


def text(features: list[dict], day: str, boxes=None) -> str:
    """One area per line, so a change reads as one. `boxes`: what the file covers, recorded."""
    facts = {
        "credit": f"{CREDIT}; {NEW_YORK_CREDIT}",
        "source": f"{LAYER} {NEW_YORK_LAYER}",
        "fetched": day,
    }
    if boxes is not None:
        facts["boxes"] = [list(box) for box in boxes]
    head = json.dumps(facts)[1:-1]
    lines = ",\n".join(json.dumps(f, separators=(",", ":"), ensure_ascii=False) for f in features)
    return f'{{"type":"FeatureCollection",{head},"features":[\n{lines}\n]}}\n'


def names(path: Path) -> dict[str, str]:
    if not path.is_file():
        return {}
    doc = json.loads(path.read_text())
    return {f["properties"]["id"]: f["properties"]["name"] for f in doc["features"]}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true", help="write nothing")
    parser.add_argument("--allow-fewer", action="store_true", help="let an area drop out")
    args = parser.parse_args(argv)
    boxes = every_box()
    found = {f["properties"]["WID"]: f for box in boxes for f in fetch(box)}
    features = [*found.values(), *fetch_new_york()]
    rule = shaped(features, RULE_TOLERANCE)
    # A primitive or canoe area has roads open to bicycles: "No bikes" would be wrong there.
    whole = [f for f in features if not f["properties"].get("trails_only")]
    drawn = shaped(whole, MAP_TOLERANCE)
    had, has = names(RULE_FILE), {f["properties"]["id"]: f["properties"]["name"] for f in rule}
    gone = [had[i] for i in had if i not in has]
    print(
        f"{len(has)} wilderness areas; new: {[has[i] for i in has if i not in had]}; gone: {gone}"
    )
    if (gone or not has) and not args.allow_fewer:
        print("refused: an area dropped out (--allow-fewer if that is right)", file=sys.stderr)
        return 1
    if not args.check:
        day = datetime.now(UTC).date().isoformat()
        for path, part, covers in ((RULE_FILE, rule, boxes), (MAP_FILE, drawn, None)):
            path.write_text(text(part, day, covers), encoding="utf-8")
            print(f"{path.relative_to(REPO)}: {path.stat().st_size:,} bytes")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
