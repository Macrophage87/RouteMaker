"""The topo lines' contour build (scripts/build_contours.py; docs/MTB-TOPO-PLAN.md, slice 4).

No network and no GDAL: the cells, URLs, levels, the layer split's SQL (run on SQLite here,
the dialect ogr2ogr is told to use) and the command list are checked as data; the front end's
reading of the same numbers is frontend/src/lib/topoLines.test.ts. An end-to-end run on a
real 3DEP window is recorded in docs/OPERATIONS.md, "Topo lines".
"""

from __future__ import annotations

import importlib.util
import io
import json
import re
import sqlite3
import sys
import urllib.error
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
SCRIPT = REPO / "scripts" / "build_contours.py"
FRONTEND = REPO / "frontend" / "src" / "lib" / "topoLines.ts"

spec = importlib.util.spec_from_file_location("build_contours", SCRIPT)
assert spec and spec.loader
mod = importlib.util.module_from_spec(spec)
sys.modules["build_contours"] = mod
spec.loader.exec_module(mod)


def test_the_box_is_the_coverage() -> None:
    settings = (REPO / "src" / "config" / "settings.py").read_text()
    for name, value in (
        ("COVERAGE_BBOX", mod.BBOX),
        ("SOUTHWEST_FLORIDA_BBOX", mod.SOUTHWEST_FLORIDA_BBOX),
    ):
        found = re.search(rf"^{name} = \(([^)]*)\)", settings, re.M)
        assert found, name
        assert value == tuple(float(v) for v in found.group(1).split(",")), name


def test_every_area_the_settings_know_has_boxes() -> None:
    """The settings' separate areas are the script's; each joined area is read from its file."""
    settings = (REPO / "src" / "config" / "settings.py").read_text()
    joined = re.search(r"^KNOWN_JOINED_AREAS = \(([^)]*)\)", settings, re.M)
    assert joined
    for name in [n.strip().strip('"') for n in joined.group(1).split(",") if n.strip()]:
        listed = json.loads((REPO / "src" / "config" / "areas" / f"{name}.json").read_text())
        assert mod.boxes([name]) == [tuple(float(v) for v in b) for b in listed["boxes"]]
    assert set(mod.SEPARATE_AREAS) == {"dc-baltimore", "southwest-florida"}


def test_the_areas_come_from_the_flag_then_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("RM_COVERAGE_AREAS", raising=False)
    assert mod.area_names() == ["dc-baltimore"]
    monkeypatch.setenv("RM_COVERAGE_AREAS", "dc-baltimore, virginia,southwest-florida")
    assert mod.area_names() == ["dc-baltimore", "virginia", "southwest-florida"]
    assert mod.area_names("southwest-florida") == ["southwest-florida"]
    boxes = mod.boxes(mod.area_names())
    assert boxes[0] == mod.BBOX and boxes[-1] == mod.SOUTHWEST_FLORIDA_BBOX and len(boxes) == 4
    with pytest.raises(SystemExit):
        mod.boxes(["atlantis"])


def test_a_joined_area_is_read_from_the_areas_dir(tmp_path: Path) -> None:
    """In the container only the script is mounted: the areas folder is named with --areas-dir."""
    (tmp_path / "somewhere.json").write_text(json.dumps({"boxes": [[-79, 37, -78, 38]]}))
    assert mod.boxes(["somewhere"], tmp_path) == [(-79.0, 37.0, -78.0, 38.0)]


def test_the_cells_cover_the_box_and_nothing_more() -> None:
    assert mod.cells() == ["n40w079", "n40w078", "n40w077", "n39w079", "n39w078", "n39w077"]
    # A box on whole degrees takes exactly its own cells.
    assert mod.cells((-78.0, 38.0, -77.0, 39.0)) == ["n39w078"]
    assert mod.cells((-77.5, 38.5, -76.5, 39.5)) == ["n40w078", "n40w077", "n39w078", "n39w077"]
    assert (
        mod.cell_url("n39w078")
        == "https://prd-tnm.s3.amazonaws.com/StagedProducts/Elevation/13/TIFF/current/n39w078/USGS_13_n39w078.tif"
    )


def test_levels_are_whole_feet_every_20_ft_from_20() -> None:
    feet = mod.levels_ft()
    assert (
        feet[0] == 20
        and feet[-1] == 14500
        and all(b - a == 20 for a, b in zip(feet, feet[1:], strict=False))
    )
    for ft, m in zip(feet, mod.levels_m(feet), strict=True):
        assert round(m / 0.3048) == ft


def test_each_line_goes_in_the_layer_of_its_coarsest_spacing() -> None:
    assert [b.layer for b in mod.BANDS] == ["c100", "c40", "c20"]
    assert mod.band_of(500).layer == "c100"
    assert mod.band_of(200).layer == "c100"
    assert mod.band_of(120).layer == "c40"
    assert mod.band_of(60).layer == "c20"
    with pytest.raises(ValueError):
        mod.band_of(30)


def test_the_layer_sql_splits_the_lines_as_band_of_does() -> None:
    """The SQL ogr2ogr runs (SQLite dialect), on a table shaped like gdal_contour's output."""
    db = sqlite3.connect(":memory:")
    db.execute("CREATE TABLE contour (ele_m REAL, geom BLOB)")
    feet = mod.levels_ft(20, 2000)
    db.executemany("INSERT INTO contour VALUES (?, x'00')", [(m,) for m in mod.levels_m(feet)])
    seen: dict[int, str] = {}
    for band in mod.BANDS:
        for ele_ft, _geom in db.execute(mod.band_sql(band)):
            assert ele_ft not in seen, f"{ele_ft} ft in two layers"
            seen[ele_ft] = band.layer
    assert seen == {ft: mod.band_of(ft).layer for ft in feet}


def test_each_overview_holds_every_multiple_of_its_spacing() -> None:
    """Below zoom 10 (the owner, 2026-12-17: "show topo lines at every map zoom, just reduce the
    frequency of the lines"): 1,000 ft at zoom 7, 500 ft at 8, 200 ft at 9, each layer whole."""
    assert [(o.layer, o.interval_ft, o.zoom) for o in mod.OVERVIEWS] == [
        ("c1000", 1000, 7),
        ("c500", 500, 8),
        ("c200", 200, 9),
    ]
    db = sqlite3.connect(":memory:")
    db.execute("CREATE TABLE contour (ele_m REAL, geom BLOB)")
    feet = mod.levels_ft()
    db.executemany("INSERT INTO contour VALUES (?, x'00')", [(m,) for m in mod.levels_m(feet)])
    for o in mod.OVERVIEWS:
        got = [ele for ele, _ in db.execute(mod.overview_sql(o))]
        assert got == [ft for ft in feet if ft % o.interval_ft == 0], o.layer
    assert mod.MINZOOM == 7


def test_the_tiles_carry_each_layer_from_its_own_zoom() -> None:
    conf = mod.tile_conf()
    assert conf == {
        "c100": {"target_name": "c100", "minzoom": 10, "maxzoom": 14},
        "c40": {"target_name": "c40", "minzoom": 13, "maxzoom": 14},
        "c20": {"target_name": "c20", "minzoom": 14, "maxzoom": 14},
        "c1000": {"target_name": "c1000", "minzoom": 7, "maxzoom": 7},
        "c500": {"target_name": "c500", "minzoom": 8, "maxzoom": 8},
        "c200": {"target_name": "c200", "minzoom": 9, "maxzoom": 9},
    }


def test_each_box_is_traced_on_its_own_and_every_box_goes_in_each_layer(tmp_path: Path) -> None:
    """Two areas far apart (the home box and Florida) are never one mosaic: each box gets its own
    mosaic, clip and trace, and each layer takes every box's lines, the first creating the file."""
    home = [tmp_path / "h.tif"]
    florida = [tmp_path / "f1.tif", tmp_path / "f2.tif"]
    cmds = mod.commands(
        tmp_path / "work",
        tmp_path / "out",
        per_box=[(mod.BBOX, home), (mod.SOUTHWEST_FLORIDA_BBOX, florida)],
    )
    tools = [c[0] for c in cmds]
    assert tools == ["gdalbuildvrt", "gdal_translate", "gdal_contour"] * 2 + ["ogr2ogr"] * 13
    assert cmds[0][-1] == str(home[0]) and cmds[3][-2:] == [str(f) for f in florida]
    second = cmds[4]
    projwin = second[second.index("-projwin") + 1 : second.index("-projwin") + 5]
    west, south, east, north = mod.SOUTHWEST_FLORIDA_BBOX
    assert [float(v) for v in projwin] == [west, north, east, south]
    splits = cmds[6:18]
    assert "-update" not in splits[0] and all("-append" in c for c in splits[1:])
    assert [c[-1] for c in splits] == [
        str(tmp_path / "work" / f"contours-{i}.gpkg") for _ in mod.layers() for i in (0, 1)
    ]
    assert [c[c.index("-nln") + 1] for c in splits[::2]] == [
        "c100",
        "c40",
        "c20",
        "c1000",
        "c500",
        "c200",
    ]


def test_the_commands_trace_split_and_tile_through_a_temporary_name(tmp_path: Path) -> None:
    cells = [tmp_path / "a.tif", tmp_path / "b.tif"]
    cmds = mod.commands(tmp_path / "work", tmp_path / "out", cells)
    tools = [c[0] for c in cmds]
    assert tools == ["gdalbuildvrt", "gdal_translate", "gdal_contour"] + ["ogr2ogr"] * 7
    contour = cmds[2]
    levels = contour[contour.index("-fl") + 1 : -2]
    assert len(levels) == len(mod.levels_ft()) and float(levels[0]) == pytest.approx(6.096)
    assert "GEOMETRY_NAME=geom" in contour
    # The first band creates the GeoPackage, the others add to it.
    assert "-update" not in cmds[3] and "-update" in cmds[4] and "-update" in cmds[5]
    assert all("-append" in c for c in cmds[4:9])
    tiles = cmds[-1]
    assert tiles[tiles.index("-f") + 1] == "PMTiles"
    conf = next(o for o in tiles if o.startswith("CONF="))
    assert json.loads(conf.removeprefix("CONF=")) == mod.tile_conf()
    assert "MINZOOM=7" in tiles and "SIMPLIFICATION=1" in tiles and "MAXZOOM=14" in tiles
    assert tiles[-2] == str(tmp_path / "out" / ".contours.pmtiles.part"), (
        "never half a file under the served name"
    )
    projwin = cmds[1][cmds[1].index("-projwin") + 1 : cmds[1].index("-projwin") + 5]
    west, south, east, north = mod.BBOX
    assert [float(v) for v in projwin] == [west, north, east, south]


def test_the_front_end_reads_the_same_layers_and_file() -> None:
    text = FRONTEND.read_text()
    for band in mod.BANDS:
        assert (
            f'{{ layer: "{band.layer}", intervalFt: {band.interval_ft}, minzoom: {band.minzoom} }}'
            in text
        )
    assert f'TOPO_PATH = "/basemap/{mod.OUTPUT_NAME}"' in text
    assert f"TOPO_MAX_ZOOM = {mod.MAXZOOM}" in text
    assert f"TOPO_MIN_ZOOM = {mod.MINZOOM}" in text
    for o in mod.OVERVIEWS:
        assert f'{{ layer: "{o.layer}", intervalFt: {o.interval_ft}, zoom: {o.zoom} }}' in text


def test_print_plan_needs_no_network(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("RM_COVERAGE_AREAS", raising=False)
    assert mod.main(["--print-plan"]) == 0
    out = capsys.readouterr().out
    assert "n39w078" in out and "725 levels" in out and "n27w082" not in out
    assert mod.main(["--print-plan", "--areas", "dc-baltimore,virginia,southwest-florida"]) == 0
    out = capsys.readouterr().out
    assert "n38w079" in out and "n27w082" in out


def listing(cell: str, keys: int) -> bytes:
    prefix = mod.CELL_PREFIX.format(cell=cell)
    return (
        f"<ListBucketResult><Prefix>{prefix}</Prefix><KeyCount>{keys}</KeyCount>"
        + "<Contents></Contents>" * keys
        + "</ListBucketResult>"
    ).encode()


def bucket(monkeypatch: pytest.MonkeyPatch, lists, head: int = 404) -> None:
    """A bucket that answers every cell's file with `head`, and a listing as `lists(cell)` says:
    a key count, a body, or an error to raise."""

    def urlopen(request, timeout: int = 0):
        url = request if isinstance(request, str) else request.full_url
        if "list-type" not in url:
            raise urllib.error.HTTPError(url, head, "refused", {}, None)  # type: ignore[arg-type]
        cell = re.search(r"/current/(\w+)/", url).group(1)  # type: ignore[union-attr]
        answer = lists(cell)
        if isinstance(answer, Exception):
            raise answer
        response = io.BytesIO(answer if isinstance(answer, bytes) else listing(cell, answer))
        response.status = 200  # type: ignore[attr-defined]
        return response

    monkeypatch.setattr(mod.urllib.request, "urlopen", urlopen)


def only_known(cell: str) -> int:
    return 3 if cell == mod.KNOWN_CELL else 0


@pytest.mark.parametrize("head", [403, 404])
def test_a_cell_the_listing_proves_absent_is_missing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, head: int
) -> None:
    """3DEP has no all-sea cells, off any area's coast."""
    bucket(monkeypatch, only_known, head)
    with pytest.raises(mod.MissingCell):
        mod.download("n40w072", tmp_path)


@pytest.mark.parametrize(
    "lists",
    [
        lambda cell: 3,  # the cell is there: its file was refused
        lambda cell: 0,  # nothing is listed anywhere: the folders have moved
        lambda cell: b"<html>sign in</html>",
        lambda cell: listing("n01w001", 0),  # some other folder's answer
    ],
)
def test_a_refused_cell_not_proved_absent_stops_the_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, lists
) -> None:
    bucket(monkeypatch, lists)
    with pytest.raises(SystemExit, match="does not prove"):
        mod.download("n40w072", tmp_path)


def test_a_failed_listing_or_a_server_error_stops_the_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bucket(monkeypatch, lambda cell: urllib.error.URLError("no route"))
    with pytest.raises(urllib.error.URLError):
        mod.download("n40w072", tmp_path)
    bucket(monkeypatch, only_known, head=503)
    with pytest.raises(SystemExit, match="HTTP 503"):
        mod.download("n40w072", tmp_path)


def test_the_work_directory_may_not_be_the_output_or_above_it(tmp_path: Path) -> None:
    """The work directory is deleted at the end (scripts/beta/ship-data.sh copies the whole
    basemap directory), so it may never be the basemap directory or one above it."""
    out = tmp_path / "basemap"
    for work in (out, tmp_path):
        with pytest.raises(SystemExit):
            mod.main(["--out", str(out), "--work", str(work)])
    assert not out.exists(), "refused before anything is made"


def test_a_missing_cell_is_skipped_in_any_area_and_named(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """The rest of the box is still drawn, and the run ends by naming what it left out."""

    def download(cell: str, into: Path) -> Path:
        if cell == "n39w077":
            raise mod.MissingCell(cell)
        return into / f"{cell}.tif"

    traced = []

    def commands(work: Path, out: Path, per_box) -> list:
        traced.extend(f.stem for _, files in per_box for f in files)
        (out / f".{mod.OUTPUT_NAME}.part").write_bytes(b"x")
        return []

    monkeypatch.setattr(mod, "check_gdal", lambda: None)
    monkeypatch.setattr(mod.subprocess, "run", lambda *a, **k: None)
    monkeypatch.setattr(mod, "download", download)
    monkeypatch.setattr(mod, "commands", commands)
    # `main` clears a stale .part before it asks for the commands, so the one above stays.
    argv = ["--out", str(tmp_path / "out"), "--work", str(tmp_path / "w"), "--areas"]
    assert mod.main([*argv, "dc-baltimore"]) == 0
    assert traced == ["n40w079", "n40w078", "n40w077", "n39w079", "n39w078"]
    assert "does not publish, no lines there: n39w077" in capsys.readouterr().out

    def missing(cell: str, into: Path) -> Path:
        raise mod.MissingCell(cell)

    monkeypatch.setattr(mod, "download", missing)
    with pytest.raises(SystemExit, match="no 3DEP cells"):
        mod.main([*argv, "dc-baltimore"])


def test_no_ground_is_traced_twice() -> None:
    """Virginia's west strip and Western Maryland's boxes share ground: each piece is traced once,
    and together the pieces still cover every box."""
    from shapely.geometry import box as shape

    names = ["dc-baltimore", "virginia", "western-md-pittsburgh"]
    named = [(n, b) for n in names for b in mod.boxes([n])]
    pieces = mod.without_overlaps(named)
    for i, (_, a) in enumerate(pieces):
        for _, b in pieces[i + 1 :]:
            assert shape(*a).intersection(shape(*b)).area < 1e-9
    whole = shape(*named[0][1]).union(shape(*named[1][1]))
    for _, b in named[2:]:
        whole = whole.union(shape(*b))
    total = sum(shape(*p).area for _, p in pieces)
    assert abs(total - whole.area) < 1e-9
    assert mod.without_overlaps([("a", (0.0, 0.0, 1.0, 1.0)), ("b", (0.2, 0.2, 0.8, 0.8))]) == [
        ("a", (0.0, 0.0, 1.0, 1.0))
    ]
