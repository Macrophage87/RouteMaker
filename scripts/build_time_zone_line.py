#!/usr/bin/env python3
"""The line between Eastern and Central time, for "which zone is this point in".

Writes one line, north to south, from Lake Superior to the Gulf, in three places that must match
(tests/test_zones.py): src/routemaker/zone_line.json (`routemaker.zones`),
frontend/src/lib/zoneLine.json (lib/zones.ts) and ZONE_LINE in mcp/routemaker_mcp.py.

The rule is 49 CFR 71.5, which follows county and state lines except in Gulf County, Florida, where
it follows the Jackson River and the Intracoastal Waterway. The lines are the Census Bureau's
TIGER/Line 2023 (docs/SOURCES.md, "Time zones"). Download and unzip, each in a folder of its own:

    https://www2.census.gov/geo/tiger/TIGER2023/COUNTY/tl_2023_us_county.zip
    https://www2.census.gov/geo/tiger/TIGER2023/LINEARWATER/tl_2023_12045_linearwater.zip

    python3 scripts/build_time_zone_line.py --counties DIR --water DIR

Run it again only when the Department of Transportation moves the line. Needs pyshp and shapely.
"""

from __future__ import annotations

import argparse
import json
import math
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SERVER = ROOT / "src/routemaker/zone_line.json"
PAGE = ROOT / "frontend/src/lib/zoneLine.json"
CONNECTOR = ROOT / "mcp/routemaker_mcp.py"

# How far the kept line may lie from the county line: about 55 m north to south, 45 m across.
SIMPLIFY_DEG = 0.0005
# The widest gap joined where two sources meet (about 50 m).
JOIN_DEG = 0.0005
# The line's points are kept to this many parts of a degree (11 m).
SCALE = 10_000

AL, FL, GA, IL, IN, KY, MI, MS, TN, WI = "01 12 13 17 18 21 26 28 47 55".split()
# States wholly in Central time that touch the line, and the Central counties of the split states
# named in 49 CFR 71.5(a), (b) and (f).
CENTRAL_STATES = {AL, IL, MS, WI}
CENTRAL_COUNTIES = {
    MI: "Gogebic,Iron,Dickinson,Menominee",
    IN: "Lake,Porter,LaPorte,Starke,Newton,Jasper,Gibson,Posey,Vanderburgh,Warrick,Spencer,Perry",
    FL: "Escambia,Santa Rosa,Okaloosa,Walton,Holmes,Washington,Bay,Jackson,Calhoun",
}
# 71.5(c) and (d) name the Eastern counties along the line instead: what lies west of them, reached
# from the state's western end without crossing one, is Central.
WEST_END = {KY: "Fulton", TN: "Shelby"}
EASTERN_ALONG = {
    KY: "Meade,Hardin,Larue,Taylor,Casey,Pulaski,Wayne",
    TN: "Scott,Morgan,Roane,Rhea,Hamilton",
}
SPLIT = (FL, "Gulf")

# 71.5(f) from the Apalachicola River to Gulf County's west line, where TIGER has no named line:
# up the Jackson River (from where the county line, its first two miles, leaves it; the first point
# is in Franklin County, for the cut to start outside) and across Lake Wimico to Searcy Creek, the
# cut between that and the Intracoastal Waterway's own line, and from its end up Wetappo Creek.
# Read off the county's TIGER water (area water for the river and lake, unnamed lines for the cut).
JACKSON_RIVER_LAKE_WIMICO = [
    (-85.0600, 29.7800),
    (-85.0691, 29.7843),
    (-85.0741, 29.7705),
    (-85.0791, 29.7690),
    (-85.0840, 29.7708),
    (-85.0890, 29.7727),
    (-85.0940, 29.7736),
    (-85.0989, 29.7744),
    (-85.1039, 29.7748),
    (-85.1088, 29.7767),
    (-85.1135, 29.7810),
    (-85.1196, 29.7855),
    (-85.1258, 29.7880),
    (-85.1320, 29.7896),
    (-85.1381, 29.7912),
    (-85.1443, 29.8015),
    (-85.1566, 29.8143),
    (-85.1628, 29.8124),
    (-85.1690, 29.8120),
]
SEARCY_CREEK_TO_WATERWAY = [
    (-85.210407, 29.848673),
    (-85.208631, 29.857055),
    (-85.208976, 29.858766),
    (-85.208797, 29.860094),
    (-85.208680, 29.862358),
    (-85.208359, 29.864591),
    (-85.207808, 29.868517),
    (-85.207911, 29.869907),
    (-85.208812, 29.873505),
    (-85.209247, 29.874466),
]
WETAPPO_CREEK = [
    (-85.3715, 30.0065),
    (-85.3749, 30.0099),
    (-85.3789, 30.0182),
    (-85.3829, 30.0249),
    (-85.3868, 30.0256),
    (-85.3908, 30.0272),
    (-85.3950, 30.0285),
]


def _shapes(folder: Path):
    import shapefile
    from shapely.geometry import shape

    [path] = folder.glob("*.shp")
    with shapefile.Reader(str(path)) as reader:
        for row in reader.iterShapeRecords():
            yield row.record.as_dict(), shape(row.shape.__geo_interface__)


def counties(folder: Path) -> dict[tuple[str, str], object]:
    states = {AL, FL, GA, IL, IN, KY, MI, MS, TN, WI}
    return {
        (row["STATEFP"], row["NAME"]): shape.buffer(0)
        for row, shape in _shapes(folder)
        if row["STATEFP"] in states
    }


def west_of(found: dict, state: str) -> set[tuple[str, str]]:
    """The counties of a state reached from its western end without entering one of the Eastern
    counties along the line."""
    stops = {(state, name) for name in EASTERN_ALONG[state].split(",")}
    missing = stops - set(found)
    if missing:
        raise SystemExit(f"no such county: {missing}")
    reached = {(state, WEST_END[state])}
    left = list(reached)
    while left:
        here = left.pop()
        for other in found:
            if other[0] != state or other in reached or other in stops:
                continue
            if found[here].boundary.intersection(found[other].boundary).length > 0.0005:
                reached.add(other)
                left.append(other)
    return reached


def gulf_county(whole, water: Path):
    """Gulf County in two, (Central, Eastern), at the waterway (71.5(f))."""
    from shapely.geometry import LineString, Point
    from shapely.ops import split, unary_union

    named = {"Searcy Crk": [], "Intracoastal Waterway": []}
    for row, shape in _shapes(water):
        if row["FULLNAME"] in named:
            named[row["FULLNAME"]].append(list(shape.coords))
    [searcy] = named["Searcy Crk"]
    south, north = sorted(named["Intracoastal Waterway"], key=lambda c: min(p[1] for p in c))
    # Each runs up the waterway, south-east to north-west.
    path = [
        *JACKSON_RIVER_LAKE_WIMICO,
        *sorted_from(searcy, JACKSON_RIVER_LAKE_WIMICO[-1]),
        *SEARCY_CREEK_TO_WATERWAY,
        *sorted_from(south, SEARCY_CREEK_TO_WATERWAY[-1]),
        *sorted_from(north, WETAPPO_CREEK[0], ends_there=True),
        *WETAPPO_CREEK,
    ]
    parts = list(split(whole, LineString(path)).geoms)
    wewahitchka, port_st_joe = Point(-85.2003, 30.1127), Point(-85.3026, 29.8119)
    [central] = [p for p in parts if p.contains(wewahitchka)]
    eastern = unary_union([p for p in parts if p is not central])
    if not eastern.contains(port_st_joe):
        raise SystemExit("Gulf County was not cut at the waterway")
    return central, eastern


def sorted_from(coords: list, place, ends_there: bool = False) -> list:
    """The line turned to start (or end) at its end nearest `place`."""

    def off(point) -> float:
        return (point[0] - place[0]) ** 2 + (point[1] - place[1]) ** 2

    starts_near = off(coords[0]) < off(coords[-1])
    return coords if starts_near != ends_there else coords[::-1]


def zone_line(county_dir: Path, water_dir: Path):
    from shapely.geometry import LineString
    from shapely.ops import linemerge, unary_union

    found = counties(county_dir)
    central = {key for key in found if key[0] in CENTRAL_STATES}
    for state, names in CENTRAL_COUNTIES.items():
        central |= {(state, name) for name in names.split(",")}
    for state in WEST_END:
        central |= west_of(found, state)
    gulf_central, gulf_eastern = gulf_county(found[SPLIT], water_dir)
    west = unary_union([found[key] for key in central] + [gulf_central])
    east = unary_union(
        [shape for key, shape in found.items() if key not in central and key != SPLIT]
        + [gulf_eastern]
    )
    shared = west.boundary.intersection(east.boundary)
    line = linemerge([part for part in shared.geoms if part.length > 0])
    # Where the waterway meets a county line, the two leave a gap of a few meters: joined here.
    pieces = [list(part.coords) for part in getattr(line, "geoms", [line])]
    whole = max(pieces, key=len)
    pieces.remove(whole)
    whole = whole if whole[0][1] > whole[-1][1] else whole[::-1]
    while pieces:
        near = min(
            pieces, key=lambda c: min(math.dist(c[0], whole[-1]), math.dist(c[-1], whole[-1]))
        )
        pieces.remove(near)
        near = sorted_from(near, whole[-1])
        if math.dist(near[0], whole[-1]) > JOIN_DEG:
            raise SystemExit(f"the line breaks at {whole[-1]}, next {near[0]}")
        whole += near
    line = LineString(whole).simplify(SIMPLIFY_DEG)
    points = [(round(x * SCALE), round(y * SCALE)) for x, y in line.coords]
    return points if points[0][1] > points[-1][1] else points[::-1]


def encode(points: list[tuple[int, int]]) -> str:
    """Google's polyline encoding, latitude first."""
    out = []
    before = (0, 0)
    for x, y in points:
        for step in (y - before[1], x - before[0]):
            value = ~(step << 1) if step < 0 else step << 1
            while value >= 0x20:
                out.append(chr((0x20 | (value & 0x1F)) + 63))
                value >>= 5
            out.append(chr(value + 63))
        before = (x, y)
    return "".join(out)


def connector_text(line: str) -> str:
    """ZONE_LINE as the connector holds it: one string over lines of at most 99 characters."""
    rows = [json.dumps(line[i : i + 76]) for i in range(0, len(line), 76)]
    return "ZONE_LINE = (\n" + "".join(f"    {row}\n" for row in rows) + ")\n"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--counties", type=Path, required=True)
    parser.add_argument("--water", type=Path, required=True)
    args = parser.parse_args()
    points = zone_line(args.counties, args.water)
    line = encode(points)
    text = json.dumps({"line": line}) + "\n"
    SERVER.write_text(text)
    PAGE.write_text(text)
    source = CONNECTOR.read_text()
    replaced, count = re.subn(
        r"^ZONE_LINE = \(\n(?:    .*\n)*\)\n", lambda _: connector_text(line), source, flags=re.M
    )
    if count != 1:
        raise SystemExit("mcp/routemaker_mcp.py has no ZONE_LINE to replace")
    CONNECTOR.write_text(replaced)
    print(f"{len(points)} points, {len(line):,} characters")


if __name__ == "__main__":
    main()
