"""Elevation tiles in the layout Valhalla's skadi reader expects.

Two details cost a rebuild each if they are wrong, and both are easy to get
wrong from memory.

The reader wants latitude-band subdirectories, so a tile lives at
`<dir>/N38/N38W077.hgt` and not at `<dir>/N38W077.hgt`. A flat directory reads as
no coverage at all rather than as an error, and every route then reports zero
gain.

And 3DEP one-arcsecond tiles are 3612 by 3612 with a six-pixel overlap per side,
so trimming the overlap by hand yields 3600 by 3600 while the HGT format needs
3601. The resample with an explicit extent and size is what produces the right
grid; the trim is not a step.
"""

from __future__ import annotations

import logging
import math
import re
import shutil
import urllib.error
import urllib.request
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

logger = logging.getLogger(__name__)

# Skadi has one dimension and no other. `src/skadi/sample.cc:27` is
# `constexpr size_t HGT_DIM = 3601;`, HGT_BYTES is derived from it, and :74
# refuses any RAW tile whose size is not exactly that:
# `if (format == format_t::RAW && size != HGT_BYTES) return false;`. The refusal
# is not an error - :626 logs "Corrupt elevation data: <file>" and the tile is
# simply left out of the cache - so a 1201-square tile is a cell with no
# elevation at all, reported as a warning in a build log nobody reads.
#
# This module used to accept 1201 as well, and the rebuild fixture defaulted to
# it, so the elevation stage wrote three-arcsecond tiles, validated them, called
# them ready, and the tile build ignored every one.
HGT_1ARCSEC_SIDE = 3601
SUPPORTED_SIDES = (HGT_1ARCSEC_SIDE,)


@dataclass(frozen=True)
class TileName:
    """The one-degree tile containing a coordinate."""

    lat: int
    lon: int

    @property
    def stem(self) -> str:
        ns = "N" if self.lat >= 0 else "S"
        ew = "E" if self.lon >= 0 else "W"
        return f"{ns}{abs(self.lat):02d}{ew}{abs(self.lon):03d}"

    @property
    def band(self) -> str:
        """The latitude-band subdirectory the reader expects."""
        ns = "N" if self.lat >= 0 else "S"
        return f"{ns}{abs(self.lat):02d}"

    def path(self, root: str = "", suffix: str = ".hgt") -> str:
        prefix = f"{root.rstrip('/')}/" if root else ""
        return f"{prefix}{self.band}/{self.stem}{suffix}"


def tile_for(lon: float, lat: float) -> TileName:
    """The tile whose south-west corner contains this coordinate."""
    return TileName(lat=math.floor(lat), lon=math.floor(lon))


def tiles_covering(west: float, south: float, east: float, north: float) -> list[TileName]:
    """Every tile needed for a bounding box, inclusive of its edges."""
    return [
        TileName(lat=lat, lon=lon)
        for lat in range(math.floor(south), math.floor(north) + 1)
        for lon in range(math.floor(west), math.floor(east) + 1)
    ]


# HGT is pixel-is-point: the samples sit *on* arc-second nodes, so the raster
# extent is outset by half a pixel on every side. GDAL's reader computes the
# origin as `swLon - 0.5/(N-1)`, giving a pixel size of exactly 1/3600 across
# 3601 columns.
HALF_PIXEL_DEG = 0.5 / 3600


def gdalwarp_command(source: str, destination: str, tile: TileName) -> list[str]:
    """The resample that produces a correct HGT grid.

    Explicit extent and size rather than a trim: the source carries a six-pixel
    overlap per side, and removing it arithmetically lands on 3600 rather than
    the 3601 the format requires.

    The extent is outset by half a pixel because HGT is pixel-is-point. Warping
    to exactly one degree across 3601 columns gives a pixel size of 1/3601 and
    puts every sample up to half an arc-second from its nominal node - about
    15 m north-south and 12 m east-west here, with the error reversing sign
    across the tile. GDAL writes that file anyway with only a corner-alignment
    warning, so it is exactly the quiet failure this module exists to prevent:
    on a 15 percent pitch a 12 m horizontal shift is nearly 2 m of elevation
    error, against a 3 m gain hysteresis and a grade cap a mass ride is planned
    around.
    """
    return [
        "gdalwarp",
        "-t_srs",
        "EPSG:4326",
        "-te",
        f"{tile.lon - HALF_PIXEL_DEG:.10f}",
        f"{tile.lat - HALF_PIXEL_DEG:.10f}",
        f"{tile.lon + 1 + HALF_PIXEL_DEG:.10f}",
        f"{tile.lat + 1 + HALF_PIXEL_DEG:.10f}",
        "-ts",
        str(HGT_1ARCSEC_SIDE),
        str(HGT_1ARCSEC_SIDE),
        "-r",
        "bilinear",
        "-ot",
        "Int16",
        "-of",
        "SRTMHGT",
        source,
        destination,
    ]


def expected_bytes(side: int = HGT_1ARCSEC_SIDE) -> int:
    """HGT is raw big-endian int16 with no header, so size alone validates shape.

    One supported side, because skadi has one: sample.cc:27.
    """
    if side not in SUPPORTED_SIDES:
        raise ValueError(f"unsupported HGT side length: {side}")
    return side * side * 2


def validate_size(byte_count: int) -> int:
    """Return the side length implied by a file size, or raise.

    A truncated download is otherwise indistinguishable from flat terrain: the
    reader returns zeroes and every route reports no climbing. So is a grid of
    the wrong shape, which skadi drops with a warning rather than an error
    (sample.cc:74 and :626).
    """
    if byte_count == expected_bytes(HGT_1ARCSEC_SIDE):
        return HGT_1ARCSEC_SIDE
    side = math.isqrt(byte_count // 2)
    shape = f"{side} x {side}" if side * side * 2 == byte_count else "no square grid"
    raise ValueError(
        f"{byte_count} bytes matches no supported HGT grid ({shape}); skadi reads one "
        f"dimension only, {HGT_1ARCSEC_SIDE} x {HGT_1ARCSEC_SIDE} = "
        f"{expected_bytes(HGT_1ARCSEC_SIDE)} bytes, and ignores every other tile"
    )


# --- The stage ----------------------------------------------------------------
#
# Everything above describes a correct tile. This is what puts one on disk. It
# is a stage of the weekly rebuild even though the data is cached, because the
# guard that matters - a known steep edge reporting a nonzero grade after the
# build - can only be reached if the directory the build reads was populated
# first, and "populated" has to be checked every week rather than assumed from
# the week before: a truncated file reads as flat terrain, not as an error.

# USGS 3DEP 1 arc-second, as staged on The National Map's public bucket. One
# GeoTIFF per one-degree cell, named by its north-west corner in lower case,
# which is the same cell the HGT tile is named by (its south-west corner plus
# one degree of latitude) - so N38W078 is fetched as n39w078.
THREEDEP_URL = (
    "https://prd-tnm.s3.amazonaws.com/StagedProducts/Elevation/1/TIFF/current/"
    "{cell}/USGS_1_{cell}.tif"
)
# The bucket's listing of one cell's folder: how a cell is proved absent (`proved_absent`).
LISTING_URL = "https://prd-tnm.s3.amazonaws.com/?list-type=2&prefix={prefix}&max-keys=3"
CELL_PREFIX = "StagedProducts/Elevation/1/TIFF/current/{cell}/"
# Washington's cell, always published: were it not listed either, the folders have moved and an
# empty listing proves nothing.
KNOWN_CELL = "n39w078"


class ElevationTileInvalid(RuntimeError):
    """A tile on disk is not a readable HGT grid."""


class CellAbsent(Exception):
    """The bucket's listing proves 3DEP publishes no such cell: open sea, or land abroad
    it does not cover, where the map has no roads."""


def threedep_cell(tile: TileName) -> str:
    """The 3DEP product cell that covers an HGT tile."""
    lat = tile.lat + 1
    ns = "n" if lat >= 0 else "s"
    ew = "e" if tile.lon >= 0 else "w"
    return f"{ns}{abs(lat):02d}{ew}{abs(tile.lon):03d}"


# How long one 3DEP download may go without an answer or a byte, seconds.
FETCH_TIMEOUT_S = 120


def listed_empty(cell: str) -> bool | None:
    """Whether the bucket lists nothing in a cell's folder; None where the answer is no such
    listing. scripts/build_contours.py has a copy, since it runs alone in its container."""
    prefix = CELL_PREFIX.format(cell=cell)
    with urllib.request.urlopen(  # noqa: S310
        LISTING_URL.format(prefix=prefix), timeout=FETCH_TIMEOUT_S
    ) as response:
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


def fetch_3dep(tile: TileName, into: Path) -> Path:
    """Download the 3DEP source raster for one tile. Raises CellAbsent only where the cell is
    proved absent; any other failure is raised as it came, and stops the rebuild.

    NOT EXECUTED IN THIS ENVIRONMENT: outbound access to the USGS bucket is
    denied by the network policy, so this has been run against nothing. The URL
    pattern is The National Map's documented staged-products layout.
    """
    cell = threedep_cell(tile)
    into.mkdir(parents=True, exist_ok=True)
    destination = into / f"USGS_1_{cell}.tif"
    if destination.exists():
        return destination
    partial = destination.with_suffix(".tif.part")
    # A timeout, so a stalled transfer fails the tile rather than holding the rebuild until
    # its own deadline (review pipeline-4).
    try:
        with urllib.request.urlopen(  # noqa: S310
            THREEDEP_URL.format(cell=cell), timeout=FETCH_TIMEOUT_S
        ) as response:
            with partial.open("wb") as out:
                shutil.copyfileobj(response, out)
    except urllib.error.HTTPError as error:
        if error.code in (403, 404) and proved_absent(cell):
            raise CellAbsent(cell) from error
        raise
    partial.replace(destination)
    return destination


def ensure_tiles(
    directory: Path,
    bbox: Sequence[float],
    fetch: Callable[[TileName, Path], Path],
    run: Callable[[Sequence[str]], str],
) -> list[Path]:
    """Make every HGT tile the coverage box needs present and valid.

    A tile already on disk is validated by size and kept. A missing or
    truncated one is fetched, resampled with `gdalwarp_command` into a
    temporary name, validated, and only then moved into place, so a build that
    starts while a fetch is failing sees either a valid tile or no tile - never
    a short one, which the reader treats as flat terrain.

    A cell `fetch` proves absent (CellAbsent: open sea) gets a tile of zeros, sea level. The
    readers interpolate within one tile, and tiles share their edge posts, so the zeros never
    touch a grade on the published ground beside them. The tile is kept like any other: should
    USGS publish the cell later, delete the file and the next rebuild fetches it.

    Returns the tiles' paths, in the reader's band layout.
    """
    west, south, east, north = bbox
    directory = Path(directory)
    scratch = directory / ".fetch"
    # The resample's destination, which has to carry the tile's own name:
    # GDAL's SRTMHGT driver reads the tile's corner from the file name and
    # refuses anything else, `N38W078.hgt.part` included ("not recognized as a
    # supported file format", after a full warp). So the temporary name is a
    # directory rather than a suffix. It stays inside `directory`, which is
    # its own bind mount in the rebuild container, so the move into place is a
    # rename on one filesystem; and it is cleared before and after, because a
    # warp killed half way leaves a file named like a tile.
    staging = directory / ".part"
    shutil.rmtree(staging, ignore_errors=True)
    ready: list[Path] = []

    for tile in tiles_covering(west, south, east, north):
        destination = directory / tile.path()
        if destination.exists():
            try:
                validate_size(destination.stat().st_size)
                ready.append(destination)
                continue
            except ValueError:
                destination.unlink()

        destination.parent.mkdir(parents=True, exist_ok=True)
        partial = staging / destination.name
        partial.parent.mkdir(parents=True, exist_ok=True)
        try:
            source = fetch(tile, scratch)
        except CellAbsent:
            logger.warning(
                "elevation: 3DEP publishes no cell for %s; written as sea level (0 m): %s",
                tile.stem,
                destination,
            )
            partial.write_bytes(bytes(expected_bytes()))
        else:
            run(gdalwarp_command(str(source), str(partial), tile))
        if not partial.exists():
            raise ElevationTileInvalid(f"gdalwarp produced nothing at {partial}")
        try:
            validate_size(partial.stat().st_size)
        except ValueError as error:
            partial.unlink()
            raise ElevationTileInvalid(f"{tile.stem}: {error}") from error
        partial.replace(destination)
        ready.append(destination)

    shutil.rmtree(staging, ignore_errors=True)
    # Every tile is in place: the downloaded sources are not needed again, and left there
    # they grew without end and went into every cloud upload (review pipeline-9).
    shutil.rmtree(scratch, ignore_errors=True)
    return ready
