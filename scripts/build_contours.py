#!/usr/bin/env python3
"""Build the topo lines' contour archive (docs/MTB-TOPO-PLAN.md, slice 4; OWNER-DECISIONS 454).

The owner, 2026-10-10 (5:34 pm): "For topo, have the lines scale with zoom." So the
contours are drawn at a spacing that follows the zoom:

- zoom 7: every 1,000 ft (305 m); zoom 8: every 500 ft (152 m); zoom 9: every 200 ft (61 m)
  (the owner, 2026-12-17: "show topo lines at every map zoom, just reduce the frequency of
  the lines"; zoom 7 is the map's lowest);
- zoom 10 to 12: every 100 ft (30 m), every 500 ft an index line;
- zoom 13: every 40 ft (12 m), every 200 ft an index line;
- zoom 14 and in: every 20 ft (6 m), every 100 ft an index line;

every fifth line an index line, heavier and labelled in feet (metres in brackets). The
front end draws them (frontend/src/lib/topoLines.ts); this script makes the data.

Source: USGS 3DEP 1/3 arc-second DEM (about 33 ft (10 m) a pixel), one GeoTIFF per
one-degree cell on The National Map's public bucket
(https://prd-tnm.s3.amazonaws.com/StagedProducts/Elevation/13/TIFF/current/, read
2026-10-11: the four cells over the coverage are 370 to 500 MB each, last modified
April and May 2026). U.S. public domain (docs/SOURCES.md, "USGS 3D Elevation Program").

What it does, in a work directory (default `<out>/.contours-work`, which the edge refuses like
any unlisted path; deleted at the end, downloads and all, unless `--keep-work`, because
scripts/beta/ship-data.sh copies the whole basemap directory; a kept one makes a re-run download
nothing):

1. downloads the cells covering every box of the map's areas (`RM_COVERAGE_AREAS`, or
   `--areas`: the home box `settings.COVERAGE_BBOX`, a joined area's boxes from
   `src/config/areas/<name>.json`, Southwest Florida's box), each checked against the
   bucket's Content-Length (3DEP publishes no checksum) and opened with `gdalinfo`; a cell
   the bucket's own listing proves it does not have (open sea) is skipped and named;
2. for each box, mosaics its cells (`gdalbuildvrt`) and clips to the box (`gdal_translate`),
   one box at a time, so two areas far apart never make one huge empty raster;
3. traces every 20 ft contour of each box with `gdal_contour`, at fixed levels given in metres
   (the DEM's unit) so each line is exactly a whole number of feet;
4. splits the lines into three layers by the coarsest spacing each belongs to (`c100`:
   multiples of 100 ft; `c40`: of 40 ft but not 100; `c20`: the rest), each tiled only
   from the zoom it is first drawn at, so the zoom 10 tiles carry the 100 ft lines
   alone; and three overview layers below zoom 10 (`c1000`, `c500`, `c200`), each every
   multiple of its spacing, tiled at its one zoom (7, 8, 9); and
5. writes `contours.pmtiles` (GDAL's PMTiles driver, zoom 7 to 14; MapLibre overzooms
   past 14) into the output directory, through a temporary name, so the edge never
   serves half a file.

Each feature has one property, `ele_ft` (an integer). The layer split and the tile
zooms are this file's; the drawing (which lines show at which zoom, which are index
lines, widths and labels) is topoLines.ts's, and tests/test_build_contours.py holds the
two to the same numbers.

Needs GDAL 3.8 or later with the PMTiles driver (`ogr2ogr --formats` lists "PMTiles"),
for instance Ubuntu 24.04's gdal-bin (3.8.4) or the pinned container below. Runs on the
owner's host as the last step before a release reaches the beta (the owner: "Rebuild
should be the last step before it's on the beta"); docs/OPERATIONS.md, "Topo lines",
has the commands, the disk and the time.

Usage:
    RM_COVERAGE_AREAS=dc-baltimore,virginia,southwest-florida \
    python3 scripts/build_contours.py --out ${DATA_ROOT}/basemap [--work DIR] [--keep-work]
    python3 scripts/build_contours.py --print-plan   # boxes, cells, URLs, levels; no network
    python3 scripts/build_contours.py --areas dc-baltimore,virginia --print-plan
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import shutil
import subprocess
import sys
import urllib.error
import urllib.request
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path

# settings.COVERAGE_BBOX (west, south, east, north); tests/test_build_contours.py holds
# the two equal, as tests/test_basemap.py does for scripts/fetch_basemap.sh.
BBOX = (-78.05, 38.2, -76.02, 39.72)
# settings.SOUTHWEST_FLORIDA_BBOX, held equal by the same test. A joined area's boxes are read
# from its file in src/config/areas/, as the build reads them (settings.KNOWN_JOINED_AREAS).
SOUTHWEST_FLORIDA_BBOX = (-82.75, 25.65, -80.70, 27.45)
SEPARATE_AREAS = {"dc-baltimore": BBOX, "southwest-florida": SOUTHWEST_FLORIDA_BBOX}
# In the repository; in the container (docs/OPERATIONS.md, "Topo lines") it is mounted and
# named with --areas-dir, since only the script is beside it there.
_HERE = Path(__file__).resolve()
AREAS_DIR = (
    _HERE.parents[1] / "src" / "config" / "areas" if len(_HERE.parents) > 1 else Path("areas")
)

THREEDEP_13_URL = (
    "https://prd-tnm.s3.amazonaws.com/StagedProducts/Elevation/13/TIFF/current/"
    "{cell}/USGS_13_{cell}.tif"
)
# The bucket's listing of one cell's folder: how a cell is proved absent (`proved_absent`).
LISTING_URL = "https://prd-tnm.s3.amazonaws.com/?list-type=2&prefix={prefix}&max-keys=3"
CELL_PREFIX = "StagedProducts/Elevation/13/TIFF/current/{cell}/"
# Washington's cell, always published: were it not listed either, the folders have moved and an
# empty listing proves nothing.
KNOWN_CELL = "n39w078"

FEET_PER_METRE = 1 / 0.3048
METRES_PER_FOOT = 0.3048

# The finest spacing traced, and the coarser ones the zooms draw (feet).
BASE_INTERVAL_FT = 20
# Lowest and highest line traced: tidewater to Mount Whitney CA (14,505 ft), the highest point
# of the lower 48. A level with no ground at it yields no line and costs nothing measurable (a
# 4,000 by 4,000 test DEM, GDAL 3.8.4: the same lines and time as with 5,800). Zero is left out:
# it traces the shoreline of every tidal river, which the base map already draws.
MIN_LEVEL_FT = 20
MAX_LEVEL_FT = 14500


@dataclass(frozen=True)
class Band:
    """One tile layer: the lines whose coarsest spacing is `interval_ft`, tiled from `minzoom`."""

    layer: str
    interval_ft: int
    minzoom: int


# Coarsest first: a line goes in the first band whose spacing divides its elevation.
BANDS = (
    Band("c100", 100, 10),
    Band("c40", 40, 13),
    Band("c20", 20, 14),
)
MAXZOOM = 14


@dataclass(frozen=True)
class Overview:
    """A zoomed-out layer: every line on a multiple of `interval_ft`, tiled at `zoom` alone.

    Apart from BANDS (which split the lines), so the zoom 10 to 14 layers are as before and a
    front end older than these reads a new archive unchanged."""

    layer: str
    interval_ft: int
    zoom: int


OVERVIEWS = (
    Overview("c1000", 1000, 7),
    Overview("c500", 500, 8),
    Overview("c200", 200, 9),
)
MINZOOM = min([b.minzoom for b in BANDS] + [o.zoom for o in OVERVIEWS])
# The archive's metadata. The look is drawn in topoLines.ts, written for this app; the
# map's attribution credits "USGS 3DEP" already (frontend/src/lib/credits.json).
NAME = "RouteMaker contours"
ATTRIBUTION = "USGS 3DEP"
DESCRIPTION = (
    "Contours every 20 ft from the USGS 3DEP 1/3 arc-second DEM; "
    "ele_ft is the elevation in feet. Layers c100, c40 and c20 by coarsest spacing; "
    "c1000, c500 and c200 every multiple, at zoom 7, 8 and 9."
)
OUTPUT_NAME = "contours.pmtiles"


def cells(bbox: Sequence[float] = BBOX) -> list[str]:
    """The 3DEP one-degree cells covering `bbox`, named by their north-west corner
    (`n39w078` covers 38-39 N, 78-77 W), north to south, west to east."""
    west, south, east, north = bbox
    out = []
    for top in range(math.ceil(north), math.floor(south), -1):
        if top - 1 >= north:
            continue
        for left in range(math.floor(west), math.ceil(east)):
            ns = "n" if top >= 0 else "s"
            ew = "w" if left < 0 else "e"
            out.append(f"{ns}{abs(top):02d}{ew}{abs(left):03d}")
    return out


def area_names(value: str | None = None) -> list[str]:
    """The areas to draw: `--areas`, else RM_COVERAGE_AREAS, else the home area alone (as the
    settings read RM_COVERAGE_AREAS)."""
    raw = value if value is not None else (os.environ.get("RM_COVERAGE_AREAS") or "dc-baltimore")
    return [n.strip() for n in raw.split(",") if n.strip()]


def boxes(
    names: Sequence[str], areas_dir: Path | None = None
) -> list[tuple[float, float, float, float]]:
    """Every box of the named areas, in order: the home box and Southwest Florida's from the
    constants above, a joined area's from its file in `areas_dir` (default AREAS_DIR)."""
    areas_dir = areas_dir or AREAS_DIR
    out: list[tuple[float, float, float, float]] = []
    for name in names:
        if name in SEPARATE_AREAS:
            out.append(SEPARATE_AREAS[name])
            continue
        path = areas_dir / f"{name}.json"
        if not path.exists():
            raise SystemExit(f"unknown area {name!r}: not {sorted(SEPARATE_AREAS)} and no {path}")
        for box in json.loads(path.read_text())["boxes"]:
            west, south, east, north = (float(v) for v in box)
            out.append((west, south, east, north))
    return out


Box = tuple[float, float, float, float]


def _minus(box: Box, cut: Box) -> list[Box]:
    """`box` less `cut`, as up to four boxes (none when `cut` covers it)."""
    w, s, e, n = box
    cw, cs, ce, cn = cut
    if cw >= e or ce <= w or cs >= n or cn <= s:
        return [box]
    out: list[Box] = []
    if cs > s:
        out.append((w, s, e, cs))
    if cn < n:
        out.append((w, cn, e, n))
    mid_s, mid_n = max(s, cs), min(n, cn)
    if cw > w:
        out.append((w, mid_s, cw, mid_n))
    if ce < e:
        out.append((ce, mid_s, e, mid_n))
    return out


def without_overlaps(named: Sequence[tuple[str, Box]]) -> list[tuple[str, Box]]:
    """Each box less the boxes before it, so two areas that share ground (Virginia's west strip
    and Western Maryland's) trace its contours once, not twice."""
    out: list[tuple[str, Box]] = []
    for name, box in named:
        pieces = [box]
        for _, earlier in out:
            pieces = [p for piece in pieces for p in _minus(piece, earlier)]
        out += [(name, p) for p in pieces]
    return out


def cell_url(cell: str) -> str:
    return THREEDEP_13_URL.format(cell=cell)


def levels_ft(
    lo: int = MIN_LEVEL_FT, hi: int = MAX_LEVEL_FT, step: int = BASE_INTERVAL_FT
) -> list[int]:
    return list(range(lo, hi + 1, step))


def levels_m(feet: Iterable[int]) -> list[float]:
    """The levels in the DEM's metres, to the micrometre, so a traced line rounds back to
    its whole number of feet."""
    return [round(ft * METRES_PER_FOOT, 6) for ft in feet]


def band_of(ele_ft: int) -> Band:
    """The layer a line goes in: the coarsest spacing that divides its elevation."""
    for band in BANDS:
        if ele_ft % band.interval_ft == 0:
            return band
    raise ValueError(f"{ele_ft} ft is not on the {BASE_INTERVAL_FT} ft grid")


def _ele(source_layer: str) -> str:
    return f"CAST(ROUND({source_layer}.ele_m * {FEET_PER_METRE!r}) AS INTEGER)"


def band_sql(band: Band, source_layer: str = "contour") -> str:
    """The OGR SQL (SQLite dialect) that picks one band's lines and gives them `ele_ft`."""
    ele = _ele(source_layer)
    coarser = [b.interval_ft for b in BANDS[: BANDS.index(band)]]
    where = [f"({ele}) % {band.interval_ft} = 0"]
    where += [f"({ele}) % {c} != 0" for c in coarser]
    return f"SELECT {ele} AS ele_ft, geom FROM {source_layer} WHERE " + " AND ".join(where)


def overview_sql(overview: Overview, source_layer: str = "contour") -> str:
    """The OGR SQL for one overview layer: every line on a multiple of its spacing."""
    ele = _ele(source_layer)
    return (
        f"SELECT {ele} AS ele_ft, geom FROM {source_layer} "
        f"WHERE ({ele}) % {overview.interval_ft} = 0"
    )


def layers() -> list[tuple[str, str]]:
    """Every tile layer and its SQL: the bands, then the overviews."""
    return [(b.layer, band_sql(b)) for b in BANDS] + [(o.layer, overview_sql(o)) for o in OVERVIEWS]


def tile_conf() -> dict:
    """The MVT/PMTiles driver's CONF: each band tiled from its own zoom, each overview at its
    one zoom."""
    conf = {
        band.layer: {"target_name": band.layer, "minzoom": band.minzoom, "maxzoom": MAXZOOM}
        for band in BANDS
    }
    for o in OVERVIEWS:
        conf[o.layer] = {"target_name": o.layer, "minzoom": o.zoom, "maxzoom": o.zoom}
    return conf


def commands(
    work: Path,
    out: Path,
    cell_files: Sequence[Path] | None = None,
    per_box: Sequence[tuple[Sequence[float], Sequence[Path]]] | None = None,
) -> list[list[str]]:
    """Every GDAL command after the downloads, in order: per box (with its own cells) a
    mosaic, a clip and a trace; then the layer split over every box's lines, and the tiles.
    `cell_files` alone means the home box."""
    if per_box is None:
        per_box = [(BBOX, cell_files or [])]
    bands = work / "bands.gpkg"
    temporary = out / f".{OUTPUT_NAME}.part"
    levels = [str(level) for level in levels_m(levels_ft())]
    cmds: list[list[str]] = []
    traced: list[Path] = []
    for index, (box, files) in enumerate(per_box):
        lines = work / f"contours-{index}.gpkg"
        traced.append(lines)
        cmds += _box_commands(
            work / f"mosaic-{index}.vrt",
            work / f"clip-{index}.tif",
            lines,
            files,
            box,
            levels,
        )
    for index, (layer, sql) in enumerate(layers()):
        for number, lines in enumerate(traced):
            first = index == 0 and number == 0
            cmds.append(
                [
                    "ogr2ogr",
                    "-f",
                    "GPKG",
                    *([] if first else ["-update", "-append"]),
                    "-dialect",
                    "SQLite",
                    "-sql",
                    sql,
                    "-nln",
                    layer,
                    str(bands),
                    str(lines),
                ]
            )
    cmds.append(_tiles_command(temporary, bands))
    return cmds


def _box_commands(
    vrt: Path,
    clip: Path,
    lines: Path,
    cell_files: Sequence[Path],
    box: Sequence[float],
    levels: list[str],
) -> list[list[str]]:
    """One box: mosaic its cells, clip to it, trace its lines."""
    west, south, east, north = box
    return [
        ["gdalbuildvrt", "-overwrite", str(vrt), *map(str, cell_files)],
        [
            "gdal_translate",
            "-projwin",
            str(west),
            str(north),
            str(east),
            str(south),
            "-co",
            "TILED=YES",
            "-co",
            "COMPRESS=DEFLATE",
            "-co",
            "BIGTIFF=IF_SAFER",
            str(vrt),
            str(clip),
        ],
        [
            "gdal_contour",
            "-a",
            "ele_m",
            "-nln",
            "contour",
            "-f",
            "GPKG",
            "-lco",
            "GEOMETRY_NAME=geom",
            "-fl",
            *levels,
            str(clip),
            str(lines),
        ],
    ]


def _tiles_command(temporary: Path, bands: Path) -> list[str]:
    """Every box's layers into one PMTiles archive, through the temporary name."""
    return [
        "ogr2ogr",
        "-f",
        "PMTiles",
        "-dsco",
        f"MINZOOM={MINZOOM}",
        "-dsco",
        f"MAXZOOM={MAXZOOM}",
        "-dsco",
        f"CONF={json.dumps(tile_conf(), separators=(',', ':'))}",
        # Drop the DEM's pixel zigzags (in tile units): unsimplified, one line could pass MapLibre's
        # 65,535 vertices a bucket and draw stray straight lines (a test build, 2026-12-17).
        "-dsco",
        "SIMPLIFICATION=1",
        "-dsco",
        f"NAME={NAME}",
        "-dsco",
        f"DESCRIPTION={DESCRIPTION}",
        "-dsco",
        "TYPE=overlay",
        "-t_srs",
        "EPSG:3857",
        str(temporary),
        str(bands),
    ]


class MissingCell(Exception):
    """The bucket's listing proves it has no such cell (3DEP publishes no all-sea cells)."""


def listed_empty(cell: str) -> bool | None:
    """Whether the bucket lists nothing in a cell's folder; None where the answer is no such
    listing. `pipeline.elevation` has a copy, since this script runs alone in its container."""
    prefix = CELL_PREFIX.format(cell=cell)
    with urllib.request.urlopen(LISTING_URL.format(prefix=prefix), timeout=60) as response:  # noqa: S310
        body = response.read().decode("utf-8", "replace")
        if response.status != 200 or f"<Prefix>{prefix}</Prefix>" not in body:
            return None
    count = re.search(r"<KeyCount>(\d+)</KeyCount>", body)
    if count is None:
        return None
    return int(count.group(1)) == 0 and "<Contents>" not in body


def proved_absent(cell: str) -> bool:
    """Only the listing's own word that the folder is empty, while KNOWN_CELL's is not. A failed
    or refused listing raises or is False: it proves nothing."""
    return listed_empty(cell) is True and listed_empty(KNOWN_CELL) is False


def remote_size(url: str) -> int | None:
    request = urllib.request.Request(url, method="HEAD")
    with urllib.request.urlopen(request, timeout=60) as response:  # noqa: S310 (a fixed https URL)
        length = response.headers.get("Content-Length")
    return int(length) if length else None


def download(cell: str, into: Path) -> Path:
    """One cell, resumable only by starting again: a file whose size matches the bucket's
    is kept; anything else is fetched afresh through a `.part` name. MissingCell only where the
    cell is proved absent; a request refused or failed any other way stops the run, so a passing
    build never ships a hole."""
    url = cell_url(cell)
    into.mkdir(parents=True, exist_ok=True)
    target = into / f"USGS_13_{cell}.tif"
    try:
        size = remote_size(url)
    except urllib.error.HTTPError as error:
        if error.code in (403, 404) and proved_absent(cell):
            raise MissingCell(cell) from error
        raise SystemExit(
            f"{cell}: HTTP {error.code} for {url}, and the bucket's listing does not prove the"
            " cell absent; try again later"
        ) from error
    if target.exists() and size is not None and target.stat().st_size == size:
        print(f"  {cell}: have it ({size:,} bytes)")
        return target
    partial = target.with_name(target.name + ".part")
    print(f"  {cell}: downloading {url}")
    with urllib.request.urlopen(url, timeout=120) as response, partial.open("wb") as handle:  # noqa: S310
        shutil.copyfileobj(response, handle, length=1 << 20)
    if size is not None and partial.stat().st_size != size:
        partial.unlink()
        raise SystemExit(f"{cell}: got {partial.stat().st_size} bytes, the bucket says {size}")
    partial.replace(target)
    return target


def run(cmd: Sequence[str]) -> None:
    print("  $ " + " ".join(cmd[:4]) + (" ..." if len(cmd) > 4 else ""))
    subprocess.run(cmd, check=True)


def check_gdal() -> None:
    for tool in ("gdalinfo", "gdalbuildvrt", "gdal_translate", "gdal_contour", "ogr2ogr"):
        if shutil.which(tool) is None:
            raise SystemExit(
                f"{tool} is not on PATH: install GDAL 3.8+ (docs/OPERATIONS.md, 'Topo lines')"
            )
    formats = subprocess.run(["ogr2ogr", "--formats"], check=True, capture_output=True, text=True)
    if "PMTiles" not in formats.stdout:
        raise SystemExit("this GDAL has no PMTiles driver: GDAL 3.8 or later is needed")


def print_plan(names: Sequence[str] | None = None, areas_dir: Path | None = None) -> None:
    names = list(names) if names is not None else area_names()
    print(f"areas {','.join(names)}")
    for _, box in without_overlaps([(n, b) for n in names for b in boxes([n], areas_dir)]):
        print(f"box {box}")
        for cell in cells(box):
            print(f"  {cell}  {cell_url(cell)}")
    feet = levels_ft()
    print(f"levels {feet[0]}-{feet[-1]} ft every {BASE_INTERVAL_FT} ft ({len(feet)} levels)")
    for band in BANDS:
        print(
            f"  layer {band.layer}: coarsest spacing {band.interval_ft} ft,"
            f" tiled from zoom {band.minzoom}"
        )
    for o in OVERVIEWS:
        print(f"  layer {o.layer}: every {o.interval_ft} ft, tiled at zoom {o.zoom}")


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument(
        "--out", type=Path, help="the directory contours.pmtiles goes in (${DATA_ROOT}/basemap)"
    )
    parser.add_argument(
        "--work", type=Path, help="the work directory (default <out>/.contours-work)"
    )
    parser.add_argument(
        "--keep-work",
        action="store_true",
        help="keep the work directory (the downloads, the clipped DEM and the line files)",
    )
    parser.add_argument(
        "--print-plan",
        action="store_true",
        help="print the boxes, cells, URLs and levels, and exit",
    )
    parser.add_argument(
        "--areas",
        help="the areas, comma separated (default RM_COVERAGE_AREAS, else dc-baltimore)",
    )
    parser.add_argument(
        "--areas-dir",
        type=Path,
        help="where the joined areas' <name>.json files are (default src/config/areas)",
    )
    args = parser.parse_args(argv)
    names = area_names(args.areas)
    if args.print_plan:
        print_plan(names, args.areas_dir)
        return 0
    if args.out is None:
        parser.error("--out is required")
    out: Path = args.out
    work: Path = args.work or out / ".contours-work"
    if out.resolve().is_relative_to(work.resolve()):
        parser.error(
            "--work must be its own directory, not --out or above it: it is deleted at the end"
        )
    # Before anything is made: an unknown area stops here.
    area_boxes = without_overlaps(
        [(name, box) for name in names for box in boxes([name], args.areas_dir)]
    )
    check_gdal()
    out.mkdir(parents=True, exist_ok=True)
    work.mkdir(parents=True, exist_ok=True)
    print(f"1. 3DEP 1/3 arc-second cells for {','.join(names)}")
    have: dict[str, Path | None] = {}
    skipped: list[str] = []
    per_box: list[tuple[tuple[float, float, float, float], list[Path]]] = []
    for _, box in area_boxes:
        files: list[Path] = []
        for cell in cells(box):
            if cell not in have:
                try:
                    path = download(cell, work / "src")
                except MissingCell:
                    print(f"  {cell}: not published (the bucket lists nothing), skipped")
                    have[cell] = None
                    skipped.append(cell)
                else:
                    subprocess.run(["gdalinfo", str(path)], check=True, capture_output=True)
                    have[cell] = path
            found = have[cell]
            if found is not None:
                files.append(found)
        if files:
            per_box.append((box, files))
        else:
            print(f"  box {box}: no cells, skipped")
    if not per_box:
        raise SystemExit("no 3DEP cells for any box")
    print("2-5. mosaic, clip, contours (per box), layers, tiles")
    temporary = out / f".{OUTPUT_NAME}.part"
    for stale in (temporary, work / "bands.gpkg", *work.glob("contours-*.gpkg")):
        if stale.exists():
            stale.unlink()
    for cmd in commands(work, out, per_box=per_box):
        run(cmd)
    os.chmod(temporary, 0o644)
    temporary.replace(out / OUTPUT_NAME)
    print(f"wrote {out / OUTPUT_NAME} ({(out / OUTPUT_NAME).stat().st_size:,} bytes)")
    if skipped:
        # Open sea, or land abroad that 3DEP does not cover: no lines there either way.
        print(f"cells 3DEP does not publish, no lines there: {', '.join(skipped)}")
    if not args.keep_work:
        shutil.rmtree(work)
    return 0


if __name__ == "__main__":
    sys.exit(main())
