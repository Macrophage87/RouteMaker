#!/usr/bin/env python3
"""Write the outlines of the cities and towns whose own 311 website the 311 log names.

    python scripts/build_report311_towns.py <folder of Census zips>

A town inside a county keeps its own streets, so a problem there is the town's. The geocoder's
city is no guide: it can be a mailing address's, which reaches well past the town line. So each
town listed in TOWNS is taken by its outline (core.report_log.town). To add one, list it here, add
its website under the same id in frontend/src/lib/report311Sites.ts, and run this again.

The outlines are the US Census Bureau's 2023 cartographic boundary files (public domain,
docs/SOURCES.md), from https://www2.census.gov/geo/tiger/GENZ2023/shp/: places
(cb_2023_<state FIPS>_place_500k.zip), and for Pennsylvania, whose townships are not places,
county subdivisions (cb_2023_42_cousub_500k.zip). Simplified to 0.0001 degrees (about 30 ft) with
the topology kept, and snapped to 1e-5. Needs shapely.
"""

from __future__ import annotations

import json
import struct
import sys
import zipfile
from pathlib import Path

from shapely import set_precision
from shapely.geometry import MultiPolygon, Polygon, mapping, shape
from shapely.ops import unary_union

OUTPUT = Path(__file__).resolve().parents[1] / "src/core/geodata/report311-towns.geojson"
SIMPLIFY_DEGREES = 0.0001
GRID_DEGREES = 1e-5
FILES = {
    "DE": "cb_2023_10_place_500k",
    "FL": "cb_2023_12_place_500k",
    "MD": "cb_2023_24_place_500k",
    "PA": "cb_2023_42_cousub_500k",
    "VA": "cb_2023_51_place_500k",
    "WV": "cb_2023_54_place_500k",
}

# State: {the log's id: the Census name, "<name>, <county>" where the state has two of it}.
TOWNS: dict[str, dict[str, str]] = {
    "DE": {
        "newark-de": "Newark",
        "dover-de": "Dover",
    },
    "FL": {
        "sarasota-city": "Sarasota",
        "venice": "Venice",
        "north-port": "North Port",
        "longboat-key": "Longboat Key",
        "cape-coral": "Cape Coral",
        "fort-myers": "Fort Myers",
        "bonita-springs": "Bonita Springs",
        "estero": "Estero",
        "fort-myers-beach": "Fort Myers Beach",
        "naples": "Naples",
        "marco-island": "Marco Island",
        "clewiston": "Clewiston",
        "south-bay": "South Bay",
        "punta-gorda": "Punta Gorda",
        "sanibel": "Sanibel",
    },
    "MD": {
        "rockville": "Rockville",
        "gaithersburg": "Gaithersburg",
        "takoma-park": "Takoma Park",
        "frederick-city-md": "Frederick",
        "annapolis": "Annapolis",
        "hagerstown": "Hagerstown",
        "cumberland-md": "Cumberland",
        "frostburg": "Frostburg",
        "laurel-md": "Laurel",
        "college-park": "College Park",
        "bowie": "Bowie",
        "greenbelt": "Greenbelt",
        "hyattsville": "Hyattsville",
        "new-carrollton": "New Carrollton",
        "westminster-md": "Westminster",
        "mount-airy-md": "Mount Airy",
        "aberdeen-md": "Aberdeen",
        "havre-de-grace": "Havre de Grace",
        "bel-air": "Bel Air",
        "easton-md": "Easton",
        "cambridge-md": "Cambridge",
        "la-plata": "La Plata",
        "salisbury-md": "Salisbury",
        "ocean-city-md": "Ocean City",
    },
    "PA": {
        "pittsburgh": "Pittsburgh, Allegheny County",
        "bethel-park": "Bethel Park, Allegheny County",
        "monroeville": "Monroeville, Allegheny County",
        "ross-township": "Ross, Allegheny County",
        "shaler": "Shaler, Allegheny County",
        "mccandless": "McCandless, Allegheny County",
        "hampton-township": "Hampton, Allegheny County",
        "baldwin-borough": "Baldwin borough, Allegheny County",
        "west-mifflin": "West Mifflin, Allegheny County",
        "south-fayette": "South Fayette, Allegheny County",
        "peters-township": "Peters, Washington County",
        "north-strabane": "North Strabane, Washington County",
        "cranberry-township": "Cranberry, Butler County",
        "hempfield-township": "Hempfield, Westmoreland County",
        "murrysville": "Murrysville, Westmoreland County",
        "johnstown": "Johnstown, Cambria County",
        "new-castle": "New Castle, Lawrence County",
        "indiana-borough": "Indiana, Indiana County",
    },
    "VA": {
        "richmond": "Richmond",
        "petersburg": "Petersburg",
        "colonial-heights": "Colonial Heights",
        "hopewell": "Hopewell",
        "charlottesville": "Charlottesville",
        "fredericksburg": "Fredericksburg",
        "williamsburg": "Williamsburg",
        "winchester": "Winchester",
        "harrisonburg": "Harrisonburg",
        "virginia-beach": "Virginia Beach",
        "norfolk": "Norfolk",
        "chesapeake": "Chesapeake",
        "portsmouth": "Portsmouth",
        "danville": "Danville",
        "bristol-va": "Bristol",
        "christiansburg": "Christiansburg",
        "roanoke-city": "Roanoke",
        "newport-news": "Newport News",
        "hampton": "Hampton",
        "poquoson": "Poquoson",
        "leesburg": "Leesburg",
        "herndon": "Herndon",
        "vienna": "Vienna",
        "purcellville": "Purcellville",
        "front-royal": "Front Royal",
        "warrenton": "Warrenton",
        "culpeper": "Culpeper",
        "ashland": "Ashland",
        "strasburg": "Strasburg",
        "woodstock-va": "Woodstock",
        "dumfries": "Dumfries",
        "bridgewater": "Bridgewater",
        "luray": "Luray",
        "orange-va": "Orange",
        "farmville": "Farmville",
    },
    "WV": {
        "morgantown": "Morgantown",
        "charles-town": "Charles Town",
        "huntington-wv": "Huntington",
        "wheeling": "Wheeling",
        "parkersburg": "Parkersburg",
        "beckley": "Beckley",
    },
}


def records(path: Path) -> list[tuple[dict[str, str], object]]:
    """Each (attributes, geometry) of a zipped polygon shapefile."""
    with zipfile.ZipFile(path) as z:
        shp, dbf = z.read(f"{path.stem}.shp"), z.read(f"{path.stem}.dbf")
    count, header, size = struct.unpack("<IHH", dbf[4:12])
    fields, at = [], 32
    while dbf[at] != 0x0D:
        fields.append((dbf[at : at + 11].split(b"\0")[0].decode(), dbf[at + 16]))
        at += 32
    out, pos = [], 100
    for n in range(count):
        row, col = {}, header + n * size + 1
        for name, width in fields:
            row[name] = dbf[col : col + width].decode("utf-8").strip()
            col += width
        words = struct.unpack(">i", shp[pos + 4 : pos + 8])[0]
        body = shp[pos + 8 : pos + 8 + words * 2]
        pos += 8 + words * 2
        parts, points = struct.unpack("<ii", body[36:44])
        starts = [*struct.unpack(f"<{parts}i", body[44 : 44 + 4 * parts]), points]
        flat = struct.unpack(f"<{points * 2}d", body[44 + 4 * parts :][: points * 16])
        xy = list(zip(flat[::2], flat[1::2], strict=True))
        rings = [xy[a:b] for a, b in zip(starts, starts[1:], strict=False)]
        # Even-odd over the rings: a hole is cut out, a second part is added.
        geometry = Polygon()
        for ring in sorted((Polygon(r).buffer(0) for r in rings), key=lambda p: -p.area):
            geometry = geometry.symmetric_difference(ring)
        out.append((row, geometry))
    return out


def outline(geometry) -> MultiPolygon:
    simple = geometry.simplify(SIMPLIFY_DEGREES, preserve_topology=True)
    simple = unary_union(set_precision(simple, GRID_DEGREES))
    parts = [p for p in getattr(simple, "geoms", [simple]) if isinstance(p, Polygon)]
    return MultiPolygon(parts)


def main() -> int:
    folder = Path(sys.argv[1])
    features = []
    for state, towns in TOWNS.items():
        # A CDP (LSAD 57) is a Census name for a place with no government of its own.
        rows = [r for r in records(folder / f"{FILES[state]}.zip") if r[0]["LSAD"] != "57"]
        for town, wanted in towns.items():
            name, _, county = wanted.partition(", ")
            found = [
                g
                for row, g in rows
                if name in (row["NAME"], row["NAMELSAD"])
                and (not county or row.get("NAMELSADCO") == county)
            ]
            if len(found) != 1:
                raise SystemExit(f"{state} {wanted}: {len(found)} outlines")
            geometry = json.loads(json.dumps(mapping(outline(found[0]))))
            assert shape(geometry).is_valid, town
            features.append(
                {
                    "type": "Feature",
                    "properties": {"id": town, "state": state},
                    "geometry": geometry,
                }
            )
    text = ",\n".join(json.dumps(f, separators=(",", ":")) for f in features)
    OUTPUT.write_text(f'{{"type":"FeatureCollection","features":[\n{text}\n]}}\n')
    print(f"{len(features)} towns, {OUTPUT.stat().st_size:,} bytes")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
