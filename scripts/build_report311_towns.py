#!/usr/bin/env python3
"""Write the outlines of the cities and towns whose own 311 website the 311 log names.

    python scripts/build_report311_towns.py <folder of Census zips>

A town inside a county keeps its own streets, so a problem there is the town's. The geocoder's
city is no guide: it can be a mailing address's, which reaches well past the town line. So each
town listed in TOWNS is taken by its outline (core.report_log.town). To add one, list it here, add
its website under the same id in frontend/src/lib/report311Sites.ts, and run this again.

The outlines are the US Census Bureau's 2023 cartographic boundary files (public domain,
docs/SOURCES.md), from https://www2.census.gov/geo/tiger/GENZ2023/shp/: places
(cb_2023_<state FIPS>_place_500k.zip), and for Pennsylvania, New Jersey and New England, whose
townships and towns are not places, county subdivisions (cb_2023_<state FIPS>_cousub_500k.zip).
New York's cities are places; its towns ("town:") are county subdivisions
(cb_2023_36_cousub_500k.zip) less the villages in them, which keep their own streets.
Simplified to 0.0001 degrees (about 30 ft) with the topology kept, and snapped to 1e-5.
Needs shapely.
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
    "CT": "cb_2023_09_cousub_500k",
    "MA": "cb_2023_25_cousub_500k",
    "ME": "cb_2023_23_cousub_500k",
    "NH": "cb_2023_33_cousub_500k",
    "NJ": "cb_2023_34_cousub_500k",
    "RI": "cb_2023_44_cousub_500k",
    "VT": "cb_2023_50_cousub_500k",
    "NY": "cb_2023_36_place_500k",
    "NC": "cb_2023_37_place_500k",
    "SC": "cb_2023_45_place_500k",
    "GA": "cb_2023_13_place_500k",
}

# State: {the log's id: the Census name, "<name>, <county>" where the state has two of it, or
# "<name>, *" for one place in two counties, joined}.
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
        "jacksonville-fl": "Jacksonville",
        "miami": "Miami",
        "tampa": "Tampa",
        "orlando": "Orlando",
        "st-petersburg": "St. Petersburg",
        "hialeah": "Hialeah",
        "port-st-lucie": "Port St. Lucie",
        "tallahassee": "Tallahassee",
        "fort-lauderdale": "Fort Lauderdale",
        "pembroke-pines": "Pembroke Pines",
        "hollywood-fl": "Hollywood",
        "gainesville-fl": "Gainesville",
        "miramar-fl": "Miramar",
        "palm-bay": "Palm Bay",
        "coral-springs": "Coral Springs",
        "west-palm-beach": "West Palm Beach",
        "lakeland-fl": "Lakeland",
        "pompano-beach": "Pompano Beach",
        "clearwater-fl": "Clearwater",
        "miami-gardens": "Miami Gardens",
        "davie-fl": "Davie",
        "palm-coast": "Palm Coast",
        "boca-raton": "Boca Raton",
        "plantation-fl": "Plantation",
        "deltona": "Deltona",
        "sunrise-fl": "Sunrise",
        "key-west": "Key West",
        "miami-beach": "Miami Beach",
        "daytona-beach": "Daytona Beach",
        "pensacola": "Pensacola",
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
        "philadelphia": "Philadelphia, Philadelphia County",
        "reading": "Reading city, Berks County",
        "erie-pa": "Erie, Erie County",
        "upper-darby": "Upper Darby, Delaware County",
        "bensalem": "Bensalem, Bucks County",
        "abington": "Abington, Montgomery County",
        "lancaster-pa": "Lancaster city, Lancaster County",
        "bristol-township": "Bristol township, Bucks County",
        "millcreek": "Millcreek, Erie County",
        "haverford": "Haverford, Delaware County",
        "harrisburg": "Harrisburg, Dauphin County",
        "york-pa": "York city, York County",
        "altoona": "Altoona, Blair County",
        "middletown-township-bucks": "Middletown township, Bucks County",
        "manheim-township": "Manheim township, Lancaster County",
        "norristown": "Norristown borough, Montgomery County",
        "hampden-township": "Hampden township, Cumberland County",
        "warminster": "Warminster township, Bucks County",
        "york-township": "York township, York County",
        "swatara": "Swatara township, Dauphin County",
        "east-hempfield": "East Hempfield township, Lancaster County",
        "warrington-pa": "Warrington township, Bucks County",
        "montgomery-township-pa": "Montgomery township, Montgomery County",
        "upper-moreland": "Upper Moreland township, Montgomery County",
        "lower-providence": "Lower Providence township, Montgomery County",
        "exeter-township-pa": "Exeter township, Berks County",
        "upper-providence-montgomery": "Upper Providence township, Montgomery County",
        "marple": "Marple township, Delaware County",
        "west-goshen": "West Goshen township, Chester County",
        "dover-township-pa": "Dover township, York County",
        "pottstown": "Pottstown borough, Montgomery County",
        "carlisle": "Carlisle borough, Cumberland County",
        "muhlenberg-township": "Muhlenberg township, Berks County",
        "west-whiteland": "West Whiteland township, Chester County",
        "lower-allen": "Lower Allen township, Cumberland County",
        "buckingham-township-pa": "Buckingham township, Bucks County",
        "whitpain": "Whitpain township, Montgomery County",
        "lower-southampton": "Lower Southampton township, Bucks County",
        "phoenixville": "Phoenixville borough, Chester County",
        "whitemarsh": "Whitemarsh township, Montgomery County",
        "allentown": "Allentown, Lehigh County",
        "bethlehem": "Bethlehem city, *",
        "scranton": "Scranton, Lackawanna County",
        "wilkes-barre": "Wilkes-Barre city, Luzerne County",
        "state-college": "State College, Centre County",
        "ferguson-township": "Ferguson township, Centre County",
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
    "NJ": {
        "trenton": "Trenton, Mercer County",
        "cherry-hill": "Cherry Hill, Camden County",
        "camden-nj": "Camden, Camden County",
        "gloucester-township": "Gloucester, Camden County",
        "vineland": "Vineland, Cumberland County",
        "atlantic-city": "Atlantic City, Atlantic County",
        "princeton": "Princeton, Mercer County",
        "ocean-city-nj": "Ocean City, Cape May County",
        "washington-township-gloucester-nj": "Washington township, Gloucester County",
        "egg-harbor-township": "Egg Harbor township, Atlantic County",
        "galloway-nj": "Galloway township, Atlantic County",
        "pennsauken": "Pennsauken township, Camden County",
        "ewing-nj": "Ewing township, Mercer County",
        "deptford": "Deptford township, Gloucester County",
        "willingboro": "Willingboro township, Burlington County",
        "lawrence-township-mercer-nj": "Lawrence township, Mercer County",
        "west-windsor-nj": "West Windsor township, Mercer County",
        "east-windsor-nj": "East Windsor township, Mercer County",
        "lower-township-nj": "Lower township, Cape May County",
        "moorestown": "Moorestown township, Burlington County",
        "medford-nj": "Medford township, Burlington County",
        "millville-nj": "Millville city, Cumberland County",
        "jersey-city": "Jersey City, Hudson County",
        "paterson": "Paterson, Passaic County",
        "elizabeth-nj": "Elizabeth, Union County",
        "edison": "Edison, Middlesex County",
        "woodbridge-nj": "Woodbridge, Middlesex County",
        "toms-river": "Toms River, Ocean County",
        "lakewood-nj": "Lakewood, Ocean County",
        "clifton": "Clifton, Passaic County",
        "hoboken": "Hoboken, Hudson County",
        "union-nj": "Union township, Union County",
        "middletown-nj": "Middletown township, Monmouth County",
        "parsippany": "Parsippany-Troy Hills township, Morris County",
        "wayne-nj": "Wayne township, Passaic County",
        "howell-nj": "Howell township, Monmouth County",
        "east-orange": "East Orange city, Essex County",
        "bloomfield-nj": "Bloomfield township, Essex County",
        "plainfield-nj": "Plainfield city, Union County",
        "sayreville": "Sayreville borough, Middlesex County",
        "kearny": "Kearny town, Hudson County",
        "linden-nj": "Linden city, Union County",
        "west-orange": "West Orange township, Essex County",
        "livingston-nj": "Livingston township, Essex County",
        "fort-lee": "Fort Lee borough, Bergen County",
        "fair-lawn": "Fair Lawn borough, Bergen County",
        "jackson-nj": "Jackson township, Ocean County",
        "summit-nj": "Summit city, Union County",
        "cranford": "Cranford township, Union County",
        "morristown-nj": "Morristown town, Morris County",
        "roxbury-nj": "Roxbury township, Morris County",
        "mount-olive-nj": "Mount Olive township, Morris County",
    },
    "NY": {
        "nyc": "New York",
        "hempstead-town": "town:Hempstead town",
        "islip": "town:Islip town",
        "oyster-bay": "town:Oyster Bay town",
        "babylon": "town:Babylon town",
        "huntington-ny": "town:Huntington town",
        "poughkeepsie": "Poughkeepsie",
        "buffalo": "Buffalo",
        "syracuse": "Syracuse",
        "albany": "Albany",
        "schenectady": "Schenectady",
        "utica": "Utica",
        "troy-ny": "Troy",
        "niagara-falls": "Niagara Falls",
        "ithaca": "Ithaca",
        "kingston-ny": "Kingston",
        "amherst-ny": "town:Amherst town",
        "cheektowaga": "town:Cheektowaga town",
        "new-rochelle": "New Rochelle",
        "mount-vernon-ny": "Mount Vernon",
        "north-hempstead": "town:North Hempstead town",
        "long-beach-ny": "Long Beach",
        "southampton-town": "town:Southampton town",
        "clarkstown": "town:Clarkstown town",
        "jamestown-ny": "Jamestown",
        "glens-falls": "Glens Falls",
        "rome-ny": "Rome",
        "clifton-park": "town:Clifton Park town",
    },
    "MA": {
        "boston": "Boston",
        "worcester": "Worcester",
        "springfield-ma": "Springfield",
        "cambridge-ma": "Cambridge",
        "lowell": "Lowell",
        "brockton": "Brockton",
        "lynn": "Lynn",
        "quincy": "Quincy",
        "somerville": "Somerville",
        "lawrence-ma": "Lawrence",
        "framingham": "Framingham",
        "haverhill-ma": "Haverhill",
        "chicopee": "Chicopee",
        "weymouth": "Weymouth Town",
        "revere": "Revere",
        "peabody": "Peabody",
        "methuen": "Methuen Town",
        "barnstable": "Barnstable Town",
        "pittsfield-ma": "Pittsfield",
        "attleboro": "Attleboro",
        "everett-ma": "Everett",
        "salem-ma": "Salem",
        "westfield-ma": "Westfield",
        "leominster": "Leominster",
        "fitchburg": "Fitchburg",
        "beverly-ma": "Beverly",
        "woburn": "Woburn",
        "plymouth-ma": "Plymouth",
        "amherst-ma": "Amherst Town",
        "natick": "Natick",
        "watertown-ma": "Watertown Town",
        "gloucester-ma": "Gloucester",
    },
    "CT": {
        "bridgeport": "Bridgeport",
        "hartford": "Hartford",
        "waterbury": "Waterbury",
        "norwalk": "Norwalk",
        "greenwich-ct": "Greenwich",
        "fairfield-ct": "Fairfield",
        "hamden": "Hamden",
        "meriden": "Meriden",
        "milford-ct": "Milford",
        "stratford-ct": "Stratford",
        "enfield-ct": "Enfield",
        "groton-ct": "Groton",
    },
    "RI": {
        "providence": "Providence",
        "warwick": "Warwick",
        "cranston": "Cranston",
        "pawtucket": "Pawtucket",
        "east-providence": "East Providence",
        "cumberland-ri": "Cumberland",
        "south-kingstown": "South Kingstown",
        "newport-ri": "Newport",
        "westerly": "Westerly",
    },
    "NH": {
        "manchester-nh": "Manchester",
        "nashua": "Nashua",
        "concord-nh": "Concord",
        "dover-nh": "Dover",
        "salem-nh": "Salem",
        "merrimack-nh": "Merrimack",
        "keene": "Keene",
        "lebanon-nh": "Lebanon",
    },
    "VT": {
        "burlington-vt": "Burlington",
        "south-burlington": "South Burlington",
        "essex-vt": "Essex",
        "rutland": "Rutland city",
        "montpelier": "Montpelier",
    },
    "ME": {
        "portland-me": "Portland",
        "lewiston": "Lewiston",
        "bangor": "Bangor",
        "auburn-me": "Auburn",
    },
    "NC": {
        "charlotte-nc": "Charlotte",
        "raleigh": "Raleigh",
        "greensboro-nc": "Greensboro",
        "durham-nc": "Durham",
        "winston-salem": "Winston-Salem",
        "fayetteville-nc": "Fayetteville",
        "cary": "Cary",
        "wilmington-nc": "Wilmington",
        "high-point": "High Point",
        "concord-nc": "Concord",
        "asheville": "Asheville",
        "chapel-hill": "Chapel Hill",
        "carrboro": "Carrboro",
        "gastonia": "Gastonia",
        "apex-nc": "Apex",
        "jacksonville-nc": "Jacksonville",
        "brevard-nc": "Brevard",
        "hendersonville-nc": "Hendersonville",
        "wake-forest": "Wake Forest",
        "mooresville-nc": "Mooresville",
        "davidson-nc": "Davidson",
    },
    "SC": {
        "charleston-sc": "Charleston",
        "columbia-sc": "Columbia",
        "north-charleston": "North Charleston",
        "mount-pleasant-sc": "Mount Pleasant",
        "rock-hill": "Rock Hill",
        "greenville-sc": "Greenville",
        "summerville-sc": "Summerville",
        "goose-creek": "Goose Creek",
        "hilton-head": "Hilton Head Island",
        "beaufort-sc": "Beaufort",
    },
    "GA": {
        "atlanta": "Atlanta",
        "columbus-ga": "Columbus",
        "augusta-ga": "Augusta-Richmond County consolidated government (balance)",
        "macon-ga": "Macon-Bibb County",
        "savannah": "Savannah",
        "athens-ga": "Athens-Clarke County unified government (balance)",
        "south-fulton": "South Fulton",
        "sandy-springs": "Sandy Springs",
        "roswell-ga": "Roswell",
        "johns-creek": "Johns Creek",
        "alpharetta": "Alpharetta",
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
        places = [r for r in records(folder / f"{FILES[state]}.zip") if r[0]["LSAD"] != "57"]
        for town, wanted in towns.items():
            name, _, county = wanted.removeprefix("town:").partition(", ")
            rows = places
            if wanted.startswith("town:"):
                rows = records(folder / f"{FILES[state].replace('place', 'cousub')}.zip")
            found = [
                g
                for row, g in rows
                if name in (row["NAME"], row["NAMELSAD"])
                and (county in ("", "*") or row.get("NAMELSADCO") == county)
            ]
            if county == "*":
                found = [unary_union(found)]
            if rows is not places:
                found = [g.difference(unary_union([v for _, v in places])) for g in found]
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
