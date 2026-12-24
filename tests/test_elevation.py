from __future__ import annotations

import pytest

from pipeline.elevation import (
    HGT_1ARCSEC_SIDE,
    THREEDEP_URL,
    CellAbsent,
    ElevationTileInvalid,
    ensure_tiles,
    expected_bytes,
    fetch_3dep,
    gdalwarp_command,
    threedep_cell,
    tile_for,
    tiles_covering,
    validate_size,
)


def test_tile_naming_for_the_dc_area() -> None:
    assert tile_for(-77.03, 38.90).stem == "N38W078"


def test_reader_needs_a_latitude_band_subdirectory() -> None:
    """A flat directory reads as no coverage rather than as an error, and every
    route then reports zero gain."""
    tile = tile_for(-77.03, 38.90)
    assert tile.path("/data/elevation") == "/data/elevation/N38/N38W078.hgt"


def test_coverage_box_includes_its_edges() -> None:
    tiles = tiles_covering(west=-78.0, south=38.0, east=-76.0, north=39.0)
    assert len(tiles) == 3 * 2
    assert tile_for(-77.0, 38.5) in tiles


def test_resample_produces_a_pixel_is_point_grid() -> None:
    """HGT samples sit on arc-second nodes, so the extent is outset by half a
    pixel. Warping to exactly one degree across 3601 columns gives a pixel size
    of 1/3601 and displaces every sample by up to half an arc-second - about 12 m
    here - which GDAL writes with only a corner-alignment warning.

    The values are asserted, not just the flags: the earlier version checked that
    the string "-te" appeared in the argv and never looked at the numbers.
    """
    command = gdalwarp_command("in.tif", "out.hgt", tile_for(-77.03, 38.90))

    size_index = command.index("-ts")
    assert command[size_index + 1 : size_index + 3] == ["3601", "3601"]

    extent = [float(v) for v in command[command.index("-te") + 1 :][:4]]
    west, south, east, north = extent
    half = 0.5 / 3600

    assert west == pytest.approx(-78 - half, abs=1e-9)
    assert south == pytest.approx(38 - half, abs=1e-9)
    assert east == pytest.approx(-77 + half, abs=1e-9)
    assert north == pytest.approx(39 + half, abs=1e-9)

    # The property all of that exists for: pixel size is exactly one arc-second
    # and the first sample centre lands on the tile's own corner.
    pixel = (east - west) / 3601
    assert pixel == pytest.approx(1 / 3600, rel=1e-9)
    assert west + pixel / 2 == pytest.approx(-78, abs=1e-9)

    assert "SRTMHGT" in command

    # The resampling kernel, pinned. `near` writes a file GDAL is equally happy
    # with and the same size, so nothing downstream can tell: it takes the
    # nearest 3DEP sample instead of interpolating, which on a one-arcsecond
    # source resampled to one-arcsecond nodes displaces every value by up to
    # half a pixel - the same 12 to 15 m shift the half-pixel outset above
    # exists to remove, reintroduced by the kernel. On a 15 percent pitch that
    # is nearly 2 m of elevation error against a 3 m gain hysteresis and a grade
    # cap a mass ride is planned around.
    assert command[command.index("-r") + 1] == "bilinear"


def test_truncated_file_is_rejected_not_read_as_flat() -> None:
    """Zeroes from a short read are indistinguishable from flat terrain.

    The size is a literal rather than the module's own arithmetic fed back into
    its own validator: 3601 * 3601 * 2. Changing expected_bytes to use four-byte
    samples left the earlier version of this test green.
    """
    assert validate_size(25_934_402) == HGT_1ARCSEC_SIDE
    assert expected_bytes() == 25_934_402
    with pytest.raises(ValueError, match="matches no supported HGT grid"):
        validate_size(25_934_400)


def test_a_three_arcsecond_tile_is_rejected_because_skadi_reads_one_dimension() -> None:
    """1201 square is a valid HGT grid and skadi does not read it.

    `src/skadi/sample.cc:27` is `constexpr size_t HGT_DIM = 3601;`, HGT_BYTES
    follows from it, and :74 refuses any RAW tile of another size outright:
    `if (format == format_t::RAW && size != HGT_BYTES) return false;`. That
    refusal is not an error - :626 logs "Corrupt elevation data: <file>" and the
    tile is left out of the cache - so accepting one here produced a cell with
    no elevation that this module had already called ready.
    """
    with pytest.raises(ValueError) as caught:
        validate_size(1201 * 1201 * 2)
    message = str(caught.value)
    assert "1201 x 1201" in message, "the message has to name what was rejected"
    assert str(1201 * 1201 * 2) in message
    assert "3601" in message, "and what was wanted"

    assert expected_bytes(3601) == 25_934_402
    with pytest.raises(ValueError, match="unsupported HGT side length: 1201"):
        expected_bytes(1201)


# --- The stage -------------------------------------------------------------------


class CommandFailedLikeGdal(RuntimeError):
    pass


def warp_writing(side: int):
    """A gdalwarp that leaves a grid of the given side on disk - and, like
    GDAL's SRTMHGT driver, refuses a destination not named for its tile. The
    real driver reads the tile's corner from the file name, so writing to
    `N38W078.hgt.part` exits 1 with "not recognized as a supported file
    format", which is how the first rebuild on a real host died."""
    import re

    def run(command):
        assert command[0] == "gdalwarp"
        from pathlib import Path

        destination = Path(command[-1])
        if not re.fullmatch(r"[NS]\d\d[EW]\d\d\d\.hgt", destination.name, re.IGNORECASE):
            raise CommandFailedLikeGdal(
                f"`{destination}' not recognized as a supported file format."
            )
        destination.write_bytes(b"\0" * (side * side * 2))
        return ""

    return run


def fetch_recording(seen: list):
    def fetch(tile, into):
        seen.append(tile.stem)
        into.mkdir(parents=True, exist_ok=True)
        source = into / f"{tile.stem}.tif"
        source.write_bytes(b"tif")
        return source

    return fetch


def test_the_stage_puts_every_tile_the_box_touches_in_the_band_layout(tmp_path) -> None:
    seen: list = []
    ready = ensure_tiles(
        tmp_path, (-77.5, 38.5, -76.5, 39.2), fetch_recording(seen), warp_writing(3601)
    )
    assert sorted(seen) == ["N38W077", "N38W078", "N39W077", "N39W078"]
    assert {p.relative_to(tmp_path).as_posix() for p in ready} == {
        "N38/N38W077.hgt",
        "N38/N38W078.hgt",
        "N39/N39W077.hgt",
        "N39/N39W078.hgt",
    }
    assert all(p.stat().st_size == 3601 * 3601 * 2 for p in ready)


def test_the_downloaded_sources_are_cleared_once_every_tile_is_in_place(tmp_path) -> None:
    # Review pipeline-9: the scratch grew without end and went into every cloud upload.
    ensure_tiles(tmp_path, (-77.5, 38.5, -77.5, 38.5), fetch_recording([]), warp_writing(3601))
    assert not (tmp_path / ".fetch").exists()


def test_a_3dep_download_has_a_timeout(tmp_path, monkeypatch) -> None:
    # Review pipeline-4: with none, a stalled transfer held the rebuild to its deadline.
    import io
    import urllib.request

    from pipeline import elevation

    asked = []

    def urlopen(url, timeout=None):
        asked.append(timeout)
        return io.BytesIO(b"tif")

    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    got = fetch_3dep(tile_for(-77.03, 38.90), tmp_path)
    assert got.read_bytes() == b"tif" and asked == [elevation.FETCH_TIMEOUT_S]


def test_the_deployments_region_fetches_its_six_tiles(tmp_path) -> None:
    """The region grew to Baltimore and the Mason-Dixon line (PLAN:13, the
    owner's amendment of 2026-09-24) and the elevation stage's download did not;
    v0.7.0's west edge at -78.05 W (all of Martinsburg, West Virginia) adds the
    W079 column, two tiles.

    Read through the stage itself with the deployment's own box, so what is
    pinned is what a first rebuild fetches: the N38 and N39 bands by the W079,
    W078 and W077 columns. 39.72 N is still in the N39 band. The east edge is
    what could have moved it further - see the next test."""
    from django.conf import settings

    seen: list = []
    ensure_tiles(tmp_path, settings.COVERAGE_BBOX, fetch_recording(seen), warp_writing(3601))
    assert sorted(seen) == ["N38W077", "N38W078", "N38W079", "N39W077", "N39W078", "N39W079"]


def test_an_east_edge_on_the_tile_line_would_fetch_a_column_of_the_eastern_shore() -> None:
    """Why the box's east edge is -76.02 rather than the round -76.0.

    `tiles_covering` is inclusive of its edges, so a box ending exactly on
    -76.0 touches the W076 column: two more 26 MB tiles, of Cecil County and
    the Eastern Shore, which the region does not include. Havre de Grace, the
    easternmost place the amendment names, is at -76.09."""
    from django.conf import settings

    west, south, east, north = settings.COVERAGE_BBOX
    round_east = {t.stem for t in tiles_covering(west, south, -76.0, north)}
    assert round_east - {t.stem for t in tiles_covering(west, south, east, north)} == {
        "N38W076",
        "N39W076",
    }


def test_a_valid_cached_tile_is_kept_and_not_fetched_again(tmp_path) -> None:
    """Built once and cached on the tiles volume; the weekly rebuild reuses it."""
    seen: list = []
    ensure_tiles(tmp_path, (-77.5, 38.5, -77.5, 38.5), fetch_recording(seen), warp_writing(3601))
    assert seen == ["N38W078"]
    ensure_tiles(tmp_path, (-77.5, 38.5, -77.5, 38.5), fetch_recording(seen), warp_writing(3601))
    assert seen == ["N38W078"], "the second rebuild fetched nothing"


def test_a_truncated_cached_tile_is_replaced_not_trusted(tmp_path) -> None:
    """A short file reads as flat terrain, not as an error; the reader would
    have served zero gain for the cell for as long as the file sat there."""
    short = tmp_path / "N38" / "N38W078.hgt"
    short.parent.mkdir()
    short.write_bytes(b"\0" * 100)
    seen: list = []
    ensure_tiles(tmp_path, (-77.5, 38.5, -77.5, 38.5), fetch_recording(seen), warp_writing(3601))
    assert seen == ["N38W078"]
    assert short.stat().st_size == 3601 * 3601 * 2


def test_a_resample_that_produces_a_bad_grid_leaves_no_tile_behind(tmp_path) -> None:
    with pytest.raises(ElevationTileInvalid, match="matches no supported HGT grid"):
        ensure_tiles(tmp_path, (-77.5, 38.5, -77.5, 38.5), fetch_recording([]), warp_writing(3600))
    assert not (tmp_path / "N38" / "N38W078.hgt").exists()
    assert not any(tmp_path.rglob("*.hgt*")), "no partial tile left anywhere under the directory"


def test_a_partial_left_by_a_killed_build_is_cleared_before_the_next(tmp_path) -> None:
    """The staging copy has to carry the tile's own name, so a build killed
    mid-warp leaves a file named like a tile under the elevation directory.
    The next build clears the staging directory before it starts, so a reader
    scanning the directory never meets it."""
    stale = tmp_path / ".part" / "N39W077.hgt"
    stale.parent.mkdir()
    stale.write_bytes(b"\0" * 10)
    ensure_tiles(tmp_path, (-77.5, 38.5, -77.5, 38.5), fetch_recording([]), warp_writing(3601))
    assert not stale.exists()
    assert sorted(p.relative_to(tmp_path).as_posix() for p in tmp_path.rglob("*.hgt")) == [
        "N38/N38W078.hgt"
    ]


def test_the_stage_refuses_a_three_arcsecond_tile_rather_than_calling_it_ready(tmp_path) -> None:
    """The level it takes effect: a stage that accepted 1201 wrote the tile,
    validated it, returned it as ready, and the tile build then ignored it. The
    rebuild has to stop here instead."""
    with pytest.raises(ElevationTileInvalid, match="1201 x 1201"):
        ensure_tiles(tmp_path, (-77.5, 38.5, -77.5, 38.5), fetch_recording([]), warp_writing(1201))
    assert not (tmp_path / "N38" / "N38W078.hgt").exists()


def test_a_cached_three_arcsecond_tile_is_replaced_rather_than_trusted(tmp_path) -> None:
    """And one already on disk from before this was fixed is not kept."""
    stale = tmp_path / "N38" / "N38W078.hgt"
    stale.parent.mkdir()
    stale.write_bytes(b"\0" * (1201 * 1201 * 2))
    seen: list = []
    ensure_tiles(tmp_path, (-77.5, 38.5, -77.5, 38.5), fetch_recording(seen), warp_writing(3601))
    assert seen == ["N38W078"], "the stale tile was kept"
    assert stale.stat().st_size == 3601 * 3601 * 2


def test_the_3dep_cell_is_named_by_its_north_west_corner() -> None:
    """3DEP names a cell by its north-west corner; HGT names the same cell by its
    south-west one. N38W078 is the cell whose 3DEP product is n39w078."""
    assert threedep_cell(tile_for(-77.03, 38.90)) == "n39w078"
    assert THREEDEP_URL.format(cell="n39w078") == (
        "https://prd-tnm.s3.amazonaws.com/StagedProducts/Elevation/1/TIFF/current/"
        "n39w078/USGS_1_n39w078.tif"
    )


# --- Cells 3DEP does not publish ---------------------------------------------------


def bucket(monkeypatch, keys, code: int = 404) -> None:
    """A bucket that answers every cell's file with `code`, and lists `keys(cell)` files in its
    folder (an exception is raised, bytes are the answer itself)."""
    import io
    import re
    import urllib.error
    import urllib.request

    def urlopen(url, timeout=None):
        if "list-type" not in url:
            raise urllib.error.HTTPError(url, code, "refused", {}, None)
        prefix = re.search(r"prefix=([^&]+)", url).group(1)
        found = keys(prefix.rstrip("/").rsplit("/", 1)[1])
        if isinstance(found, Exception):
            raise found
        if not isinstance(found, bytes):
            found = f"<Prefix>{prefix}</Prefix><KeyCount>{found}</KeyCount>".encode()
        response = io.BytesIO(found)
        response.status = 200
        return response

    monkeypatch.setattr(urllib.request, "urlopen", urlopen)


def all_but_the_sea(cell: str) -> int:
    return 0 if cell == "n41w072" else 3


SEA = (-71.5, 40.5, -71.5, 40.5)


def no_warp(command):
    raise AssertionError("nothing to resample")


def test_a_cell_proved_absent_is_a_sea_level_tile(tmp_path, monkeypatch, caplog) -> None:
    """USGS publishes no cell that is all sea (n41w072, off Montauk): its 404 stopped the build."""
    bucket(monkeypatch, all_but_the_sea)
    [tile] = ensure_tiles(tmp_path, SEA, fetch_3dep, no_warp)
    assert tile == tmp_path / "N40" / "N40W072.hgt"
    assert tile.read_bytes() == bytes(expected_bytes())
    assert "no cell for N40W072" in caplog.text
    assert not (tmp_path / ".part").exists() and not (tmp_path / ".fetch").exists()


@pytest.mark.parametrize(
    ("keys", "code"),
    [
        (lambda cell: 3, 404),  # the cell is there: its file was refused
        (lambda cell: 0, 404),  # nothing is listed anywhere: the folders have moved
        (lambda cell: b"<html>sign in</html>", 403),
        (lambda cell: OSError("no route"), 404),
        (all_but_the_sea, 503),
    ],
)
def test_a_failed_fetch_is_never_sea(tmp_path, monkeypatch, keys, code) -> None:
    bucket(monkeypatch, keys, code)
    with pytest.raises(OSError) as raised:  # HTTPError is one
        ensure_tiles(tmp_path, SEA, fetch_3dep, no_warp)
    assert not isinstance(raised.value, CellAbsent)
    assert not list(tmp_path.rglob("*.hgt"))


def test_a_sea_tile_leaves_the_ground_beside_it_alone(tmp_path) -> None:
    """The climbs' reader, a hair inside a 100 m tile whose neighbor is sea: no slope to 0."""
    import struct

    from pipeline.climb_layer import HgtElevation

    for name, metres in (("N40W073", 100), ("N40W072", 0)):
        path = tmp_path / "N40" / f"{name}.hgt"
        path.parent.mkdir(exist_ok=True)
        path.write_bytes(struct.pack(">h", metres) * (3601 * 3601))
    ground = HgtElevation(tmp_path)
    assert ground.at(-72.0001, 40.5) == 100
    assert ground.at(-71.9999, 40.5) == 0
