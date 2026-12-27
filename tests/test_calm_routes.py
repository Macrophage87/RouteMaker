"""The Calm routes simulation (scripts/analysis/calm_routes) on a made-up town, and its script
for the test box (scripts/cloud/sims/calm-routes.sh) against a fake docker and curl.

The town: nine north-south streets and five east-west ones. The middle north-south one, Main
Street, is busy; every other is calm. Homes are west of it and jobs east, so each trip to a job
crosses Main Street at one of five crossings.
"""

from __future__ import annotations

import ast
import csv
import gzip
import hashlib
import importlib
import io
import json
import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
PACKAGE = REPO / "scripts" / "analysis" / "calm_routes"
SCRIPT = REPO / "scripts" / "cloud" / "sims" / "calm-routes.sh"
sys.path.insert(0, str(REPO / "scripts" / "analysis"))

area, load, names, network, run, sql = (
    importlib.import_module(f"calm_routes.{m}")
    for m in ("area", "load", "names", "network", "run", "sql")
)

WEST, SOUTH, STEP = -77.05, 38.80, 0.002
ACROSS, UP, MAIN = 9, 5, 4
COUNTY = "51999"


def at(i, j):
    return round(WEST + i * STEP, 6), round(SOUTH + j * STEP, 6)


def zipped(path: Path, stem: str, writer_parts: dict[str, io.BytesIO]) -> None:
    with zipfile.ZipFile(path, "w") as z:
        for ext, data in writer_parts.items():
            z.writestr(f"{stem}.{ext}", data.getvalue())


def census(folder: Path) -> None:
    """The outline of a county the town fills, a block in each square of streets, its jobs."""
    import shapefile

    folder.mkdir()
    parts = {k: io.BytesIO() for k in ("shp", "shx", "dbf")}
    with shapefile.Writer(**parts) as w:
        for name in ("GEOID", "NAMELSAD", "STATEFP", "INTPTLAT", "INTPTLON"):
            w.field(name, "C", 40)
        (x0, y0), (x1, y1) = at(-1, -1), at(ACROSS, UP)
        w.poly([[(x0, y0), (x0, y1), (x1, y1), (x1, y0), (x0, y0)]])
        w.record(COUNTY, "Made-up County", "51", "+38.8040000", "-77.0420000")
    zipped(folder / "tl_2020_us_county.zip", "tl_2020_us_county", parts)
    dbf, jobs = io.BytesIO(), ["w_geocode,C000"]
    with shapefile.Writer(dbf=dbf) as w:
        for name in ("GEOID20", "INTPTLON20", "INTPTLAT20"):
            w.field(name, "C", 20)
        for name in ("POP20", "HOUSING20"):
            w.field(name, "N", 9)
        for i in range(ACROSS - 1):
            for j in range(UP - 1):
                geoid, (lon, lat) = f"{COUNTY}{i:05d}{j:05d}", at(i + 0.5, j + 0.2)
                homes = 0 if i >= MAIN else 50
                w.record(geoid, f"{lon:+.7f}", f"{lat:+.7f}", homes * 2, homes)
                if i >= MAIN:
                    jobs.append(f"{geoid},200")
    zipped(folder / area.blocks_name("51"), "tl_2020_51_tabblock20", {"dbf": dbf})
    with gzip.open(folder / area.jobs_name("51", "2022"), "wt") as f:
        f.write("\n".join(jobs) + "\n")


def town(folder: Path, cross) -> None:
    """The town's roads.csv and junctions.csv; `cross` is each crossing of Main Street's rating."""
    import shapely

    folder.mkdir()
    streets = [
        (100 + j, 1.0, [at(i, j) for i in range(ACROSS)], f"{j + 1}th Street") for j in range(UP)
    ]
    streets += [
        (200 + i, 1.5, [at(i, j) for j in range(UP)], f"Avenue {i}")
        for i in range(ACROSS)
        if i != MAIN
    ]
    # It goes on past the last street each way: where a busy road only ends, nothing is crossed.
    streets.append((204, 4.0, [at(MAIN, j) for j in range(-1, UP + 1)], "Main Street"))
    # Beside Main Street, and not to be ridden: a last-resort sidewalk and a closed path that
    # would each go around its crossings.
    detour = [at(3, 0), (WEST + 3.5 * STEP, SOUTH - 0.001), at(5, 0)]
    extra = [(300, 1.0, detour, "ordinary: sidewalk", "f"), (301, 1.0, detour, "path", "t")]
    rows = [(w, lts, line, "residential", "f") for w, lts, line, _ in streets] + extra
    with (folder / "roads.csv").open("w", newline="") as f:
        out = csv.writer(f)
        out.writerow(sql.ROADS)
        for way, lts, line, rule, closed in rows:
            geom = shapely.LineString(line).wkb_hex
            out.writerow(
                [way, 0, lts, rule, "none", "road", closed, "f", "f", 25, "", "", geom.lower()]
            )
    with (folder / "junctions.csv").open("w", newline="") as f:
        out = csv.writer(f)
        out.writerow(sql.JUNCTIONS)
        for j in range(UP):
            lon, lat = at(MAIN, j)
            out.writerow([f"j{j}", 900 + j, "stop", "" if cross is None else cross, "", lon, lat])
    tags = {str(w): {"name": n, "highway": "residential"} for w, _, _, n in streets}
    (folder / "names.json").write_text(json.dumps(tags))


def python(script: str, *args, **more):
    environment = {**os.environ, "VERIFY": "1", "CACHE_GB": "0.3"}
    return subprocess.run(
        [sys.executable, "-I", str(PACKAGE / script), *map(str, args)],
        capture_output=True,
        text=True,
        env=environment,
        **more,
    )


@pytest.fixture(scope="module")
def simulated(tmp_path_factory):
    """The town with its crossings rated easy, against the same town with none rated."""
    top = tmp_path_factory.mktemp("calm")
    census(top / "census")
    done = python(
        "area.py",
        top / "census" / "tl_2020_us_county.zip",
        top / "work",
        *("--area", COUNTY, "--buffer-mi", "0"),
    )
    assert done.returncode == 0, done.stderr
    assert [line.split()[0] for line in done.stdout.splitlines()] == ["blocks", "jobs"]
    town(top / "new", 1.0)
    town(top / "old", None)
    done = python(
        "run.py",
        *(top / "work", top / "census", top / "out", top / "new", top / "old"),
        *("--trips", "2000", "--cpus", "2", "--mem-mib", "6000", "--run", "made-up"),
    )
    logs = "\n".join(p.read_text()[-600:] for p in (top / "out" / "logs").iterdir())
    assert done.returncode == 0, done.stdout + logs
    return top


def shares(top: Path, which: str) -> dict:
    import pickle

    with (top / which / "places.pkl").open("rb") as f:
        return pickle.load(f)


def test_every_trip_is_calm_where_the_crossings_are_rated_easy(simulated):
    places = shares(simulated, "new")
    assert places["trips"] == 2000
    # All but a few beside Main Street, whose shortest way is on it.
    assert min(places["calm"].values()) > 0.97 * 2000


def test_an_unrated_crossing_of_a_busy_road_blocks_and_is_counted(simulated):
    places = shares(simulated, "old")
    # Homes are ends too, so a trip that stays west of Main Street is calm either way.
    assert 0 < places["calm"]["a"] < 0.35 * 2000
    easy = shares(simulated, "new")["calm"]["a"]
    assert places["calm"]["a"] + places["unrated"]["a"]["trips"] == easy
    assert places["coverage"]["a"]["barriers"] == UP
    assert places["coverage"]["a"]["barriers_rated"] == 0


def test_the_busy_street_is_the_place_that_breaks_the_trips(simulated):
    with (simulated / "out" / "old-map" / "ranked.csv").open() as f:
        roads = {row["road"] for row in csv.DictReader(f) if row["kind"] == "stretch"}
    assert roads == {"Main St"}


def test_the_summary_sets_the_two_maps_side_by_side(simulated):
    text = (simulated / "out" / "SUMMARY.md").read_text()
    assert text.startswith("# Calm routes: Made-up County\n")
    assert "% of trips have a calm route the whole way" in text
    assert "## Old map against new" in text
    assert "0 lost theirs" in text
    for name in ("ranked.csv", "ranked.geojson", "map.png", "detours.csv", "old-map/map.png"):
        assert (simulated / "out" / name).stat().st_size > 0, name


def test_the_summary_says_when_the_answer_rests_on_unrated_crossings(simulated, tmp_path):
    done = python("summary.py", simulated / "work", tmp_path, simulated / "old")
    assert done.returncode == 0, done.stderr
    text = (tmp_path / "SUMMARY.md").read_text()
    assert "Read these as a low estimate" in text
    [line] = [x for x in text.splitlines() if "Crossings nobody has rated" in x]
    assert "5 of the 5 points" in line
    assert "more trips would be calm if 2.5 counts as busy" in line


def test_an_area_the_map_does_not_cover_stops_with_a_summary(simulated, tmp_path):
    bare = tmp_path / "bare"
    town(bare, 1.0)
    head = (bare / "roads.csv").read_text().splitlines()[0]
    (bare / "roads.csv").write_text(head + "\n")
    done = python("run.py", simulated / "work", simulated / "census", tmp_path / "out", bare)
    assert done.returncode == 1
    assert "did not finish" in (tmp_path / "out" / "SUMMARY.md").read_text()


def test_an_unknown_county_is_refused(simulated, tmp_path):
    outlines = simulated / "census" / "tl_2020_us_county.zip"
    done = python("area.py", outlines, tmp_path, "--area", "51998")
    assert done.returncode == 2
    assert "51998" in done.stderr


def test_a_far_area_is_measured_from_its_own_middle():
    # Degrees of longitude are 15% wider in Naples than in Washington.
    assert network.center_for(38.8, -77.1) == network.STUDY_CENTER
    assert network.center_for(26.2, -81.8) == (26.2, -81.8)


def test_names_come_from_the_extract(tmp_path):
    import osmium
    from osmium.osm.mutable import Node, Way

    pbf = tmp_path / "town.osm.pbf"
    writer = osmium.SimpleWriter(str(pbf))
    for i in (1, 2):
        writer.add_node(Node(id=i, location=(-77.0 + i / 1000, 38.8)))
    writer.add_way(Way(id=5, nodes=[1, 2], tags={"name": "Main Street", "highway": "primary"}))
    writer.add_way(Way(id=6, nodes=[1, 2], tags={"highway": "proposed"}))
    writer.add_way(Way(id=7, nodes=[1, 2], tags={"name": "Not asked for"}))
    writer.close()
    roads = tmp_path / "roads.csv"
    roads.write_text("osm_way_id,ordinal\n5,0\n5,1\n6,0\n8,0\n")
    assert names.main(str(pbf), str(tmp_path / "names.json"), str(roads)) == 0
    assert json.loads((tmp_path / "names.json").read_text()) == {
        "5": {"name": "Main Street", "highway": "primary"},
        "6": {"name": None, "highway": "proposed"},
    }


@pytest.mark.parametrize("cpus", [1, 2, 8, 16])
@pytest.mark.parametrize("mem", [4096, 8192, 56_000, 120_000])
@pytest.mark.parametrize("maps", [1, 2])
def test_the_plan_stays_inside_the_memory_and_the_cores(cpus, mem, maps):
    beside, workers, cache = run.plan(cpus, mem, maps)
    at_once = 2 if beside else 1
    assert workers >= 1 and workers * at_once <= max(cpus, 1)
    if mem >= 8192:
        assert at_once * (run.MAP_GB + workers * (run.WORKER_GB + cache)) <= mem / 1024


# --- the reads of the database -----------------------------------------------------------

BOX = {"road_box": [-77.1, 38.7, -77.0, 38.9], "junction_box": [-77.1, 38.7, -77.0, 38.9]}


def test_the_reasons_that_leave_a_way_open_are_the_sites():
    from core.segment_info import ACCESS_WORDS

    assert set(sql.OPEN_REASONS) == {k for k, (is_open, _) in ACCESS_WORDS.items() if is_open}


def test_a_table_without_a_needed_column_or_a_bad_schema_is_refused():
    with pytest.raises(SystemExit, match="stress_tier"):
        sql.roads(BOX, "live", ["osm_way_id", "ordinal", "geometry", "stress_rule", "map_class"])
    with pytest.raises(SystemExit, match="schema"):
        sql.roads(BOX, "live; DROP", sql.NEEDED)


@pytest.mark.django_db
def test_the_reads_give_the_roads_and_crossings_in_the_box(segment_schemas):
    from django.db import connection

    from core.models import JunctionRater
    from routemaker import open_data

    line = "ST_GeomFromText('LINESTRING(%s 38.8, %s 38.81)', 4326)"
    linked = sorted(open_data.LINKED_ROAD_AGENCIES)[0]
    with connection.cursor() as c:
        for way, lon, tier, half, reason, count_from, speed_from in (
            (1, -77.05, 2, True, None, "ddot", "osm"),
            (2, -77.04, 4, False, "private", open_data.MARYLAND, linked),
            (3, -77.03, 1, False, "override_open", None, None),
            (4, -76.05, 1, False, None, None, None),
        ):
            c.execute(
                "INSERT INTO live.segment (osm_way_id, ordinal, geometry, stress_tier, "
                "stress_half, stress_rule, bike_access_reason, volume_source, volume_aadt, "
                f"road_speed_mph, attr_sources) VALUES (%s, 0, {line % (lon, lon)}, %s, %s, 'r', "
                "%s, %s, 900, 25, %s)",
                [way, tier, half, reason, count_from, json.dumps({"maxspeed": speed_from})],
            )
        for node, lon in ((11, -77.05), (12, -76.05)):
            JunctionRater.objects.create(
                junction=f"j{node}", node=node, location=f"SRID=4326;POINT({lon} 38.8)"
            )
        c.execute(
            "SELECT string_agg(column_name, ',') FROM information_schema.columns "
            "WHERE table_schema = 'live' AND table_name = 'segment'"
        )
        have = c.fetchone()[0].split(",")
        read = {}
        for name, query in (("roads", sql.roads(BOX, "live", have)), ("j", sql.junctions(BOX))):
            with c.copy(query) as copy:
                text = b"".join(copy).decode()
            read[name] = list(csv.DictReader(io.StringIO(text)))
    assert tuple(read["roads"][0]) == sql.ROADS
    got = [
        (r["osm_way_id"], r["lts"], r["closed"], r["aadt"], r["speed_mph"]) for r in read["roads"]
    ]
    assert [(w, float(x), *more) for w, x, *more in got] == [
        ("1", 2.5, "f", "900", "25"),
        # An agency's count or speed that we may use but not hand on.
        ("2", 4.0, "t", "", ""),
        ("3", 1.0, "f", "900", "25"),
    ]
    assert tuple(read["j"][0]) == sql.JUNCTIONS
    assert [(r["node"], r["cross_lts"], r["lon"]) for r in read["j"]] == [("11", "", "-77.05")]


# --- the script --------------------------------------------------------------------------

FAKE_DOCKER = r"""#!/usr/bin/env bash
printf 'docker %s\n' "$*" >>"$FAKE_DIR/calls.log"
case "$1" in
  image) [ -e "$FAKE_DIR/built" ] ;;
  build) [ ! -e "$FAKE_DIR/build_fails" ] || { echo "no route to pypi" >&2; exit 1; }
    touch "$FAKE_DIR/built" ;;
  compose)
    case "$*" in
      *information_schema*live_old*) cat "$FAKE_DIR/old_columns" 2>/dev/null ;;
      *information_schema*core_junctionrater*) echo junction,node ;;
      *information_schema*) echo osm_way_id,ordinal,geometry,stress_tier,stress_rule,map_class ;;
      *.segment*) echo osm_way_id,ordinal; [ -e "$FAKE_DIR/no_roads" ] || echo 5,0 ;;
      *core_junctionrater*) echo junction,node; echo j1,11 ;;
    esac ;;
  run)
    for a in "$@"; do case "$a" in *:/work) work=${a%:/work} ;; *:/out) out=${a%:/out} ;; esac; done
    case "$*" in
      *area.py*)
        [ ! -e "$FAKE_DIR/no_county" ] || { echo "not a county's FIPS code: 51998" >&2; exit 2; }
        echo '{"road_box": [0, 0, 1, 1], "junction_box": [0, 0, 1, 1]}' >"$work/area/meta.json"
        echo "blocks https://census.example/tl_2020_51_tabblock20.zip"
        echo "jobs https://census.example/va_wac_S000_JT00_2022.csv.gz" ;;
      *run.py*)
        ls "$work/new" "$work/old" >"$FAKE_DIR/maps_seen"
        [ ! -e "$FAKE_DIR/killed" ] || exit 137
        echo "# Calm routes: Alexandria city" >"$out/SUMMARY.md" ;;
    esac ;;
esac
"""
FAKE_CURL = r"""#!/usr/bin/env bash
printf 'curl %s\n' "$*" >>"$FAKE_DIR/calls.log"
while [ $# -gt 1 ]; do [ "$1" != -o ] || to=$2; shift; done
[ -e "$FAKE_DIR/files/${1##*/}" ] || exit 22
cp "$FAKE_DIR/files/${1##*/}" "$to"
"""


@pytest.fixture
def box(tmp_path):
    """A box with a map, no Census file yet, and census.gov up."""
    fake = tmp_path / "fake"
    (fake / "files").mkdir(parents=True)
    for name, text in (("docker", FAKE_DOCKER), ("curl", FAKE_CURL)):
        (fake / name).write_text(text)
        (fake / name).chmod(0o755)
    for name in ("tl_2020_us_county.zip", "tl_2020_51_tabblock20.zip"):
        with zipfile.ZipFile(fake / "files" / name, "w") as z:
            z.writestr("a.dbf", name)
    jobs = b"w_geocode,C000\n"
    (fake / "files" / "va_wac_S000_JT00_2022.csv.gz").write_bytes(gzip.compress(jobs))
    digest = hashlib.sha256(jobs).hexdigest()
    (fake / "files" / "va_wac_S000_JT00_2022.csv.sha256sum").write_text(f"{digest}  va.csv\n")
    (tmp_path / "data" / "extracts").mkdir(parents=True)
    (tmp_path / "data" / "extracts" / "source.osm.pbf").write_text("pbf")
    (tmp_path / "build").mkdir()
    (tmp_path / "runs").mkdir()
    return tmp_path


def simulate(box, *args, **environment):
    fake = box / "fake"
    done = subprocess.run(
        ["bash", str(SCRIPT), box / "build", box / "data", box / "out", *args],
        capture_output=True,
        text=True,
        env={
            "PATH": os.environ["PATH"],
            "HOME": str(box),
            "FAKE_DIR": str(fake),
            "CLOUD_DOCKER": str(fake / "docker"),
            "CLOUD_CURL": str(fake / "curl"),
            "CLOUD_RUNS": str(box / "runs"),
            "SIM_SCHEMA": "live",
            "SIM_RUN": "cloud-20261226",
            "SIM_CPUS": "8",
            "SIM_MEM_MIB": "50000",
            **environment,
        },
    )
    calls = fake / "calls.log"
    return done, calls.read_text().splitlines() if calls.exists() else []


needs_bash = pytest.mark.skipif(shutil.which("bash") is None, reason="needs bash")


def left_over(box):
    return [p.name for p in (box / "runs").iterdir() if p.name.startswith(".calm-routes")]


@needs_bash
def test_a_run_checks_first_then_reads_downloads_and_simulates(box):
    done, calls = simulate(box, "--area", "51510")
    assert done.returncode == 0, done.stdout + done.stderr
    lines = done.stdout.splitlines()
    assert sum(x.startswith("Test ") for x in lines) == 8
    assert lines[-1] == "calm-routes: PASSED"
    assert (box / "out" / "SUMMARY.md").read_text().startswith("# Calm routes: Alexandria")
    # Every read is in a read-only transaction, and no file with the password is opened.
    reads = [c for c in calls if c.startswith("docker compose")]
    assert reads and all("default_transaction_read_only=on" in c for c in reads)
    runs = [c for c in calls if c.startswith("docker run")]
    assert len(runs) == 2
    for c in runs:
        assert "--network none" in c and "--memory 50000m" in c and "--cpus 8" in c
    assert "--cpus 8 --mem-mib 50000 --run cloud-20261226" in runs[1]
    assert (box / "fake" / "maps_seen").read_text().split().count("roads.csv") == 1
    assert left_over(box) == []


@needs_bash
def test_the_census_files_are_downloaded_once_and_a_damaged_one_again(box):
    done, calls = simulate(box, "--area", "51510")
    assert done.returncode == 0
    assert sum(c.startswith("curl") for c in calls) == 4  # with the jobs file's checksum
    (box / "fake" / "calls.log").unlink()
    done, calls = simulate(box, "--area", "51510")
    assert done.returncode == 0
    assert not any(c.startswith("curl") for c in calls)
    (box / "runs" / ".census-sims" / "tl_2020_51_tabblock20.zip").write_text("damaged")
    done, calls = simulate(box, "--area", "51510")
    assert done.returncode == 0
    assert [c.split()[-1].rsplit("/", 1)[1] for c in calls if c.startswith("curl")] == [
        "tl_2020_51_tabblock20.zip"
    ]


@needs_bash
def test_the_rebuilds_copy_of_a_block_file_is_used(box):
    cache = box / "runs" / ".census"
    cache.mkdir()
    name = "tl_2020_51_tabblock20.zip"
    body = (box / "fake" / "files" / name).read_bytes()
    (cache / name).write_bytes(body)
    (cache / "SHA256SUMS").write_text(f"{hashlib.sha256(body).hexdigest()}  {name}\n")
    done, calls = simulate(box, "--area", "51510")
    assert done.returncode == 0
    assert not any(c.startswith("curl") and name in c for c in calls)


@needs_bash
def test_a_jobs_file_that_fails_the_census_checksum_stops_the_run(box):
    (box / "fake" / "files" / "va_wac_S000_JT00_2022.csv.sha256sum").write_text("0" * 64 + "  x\n")
    done, _ = simulate(box, "--area", "51510")
    assert done.returncode == 1
    assert "calm-routes: FAILED" in done.stderr
    assert "va_wac_S000_JT00_2022" in (box / "out" / "SUMMARY.md").read_text()
    assert not (box / "runs" / ".census-sims" / "va_wac_S000_JT00_2022.csv.gz").exists()


@needs_bash
def test_compare_reads_the_old_map_too_and_needs_one(box):
    done, _ = simulate(box, "--area", "51510", "--compare")
    assert done.returncode == 2
    assert "SIM_OLD_SCHEMA is empty" in done.stderr
    (box / "fake" / "old_columns").write_text(",".join(sql.NEEDED))
    done, calls = simulate(box, "--area", "51510", "--compare", SIM_OLD_SCHEMA="live_old")
    assert done.returncode == 0, done.stderr
    assert (box / "fake" / "maps_seen").read_text().split().count("roads.csv") == 2
    assert any("/work/new /work/old" in c for c in calls)


@needs_bash
@pytest.mark.parametrize(
    ("flag", "code", "words"),
    [
        ("build_fails", 2, "no route to pypi"),
        ("no_county", 2, "51998"),
        ("no_roads", 1, "does not cover it"),
        ("killed", 1, "exit 137"),
    ],
)
def test_what_stops_a_run_is_in_its_summary(box, flag, code, words):
    (box / "fake" / flag).touch()
    done, _ = simulate(box, "--area", "51510")
    assert done.returncode == code
    assert words in (box / "out" / "SUMMARY.md").read_text()
    assert done.stderr.splitlines()[-1] == "calm-routes: FAILED"
    assert left_over(box) == []


@needs_bash
@pytest.mark.parametrize(
    "args",
    [[], ["--area"], ["--area", "Alexandria"], ["--area", "51510", "--trips", "0"], ["--nope"]],
)
def test_bad_arguments_are_refused_before_anything_runs(box, args):
    done, calls = simulate(box, *args)
    assert done.returncode == 2
    assert not any("compose" in c or "docker run" in c for c in calls)


@needs_bash
def test_the_script_parses_and_shellcheck_is_clean_when_available():
    subprocess.run(["bash", "-n", SCRIPT], check=True)
    if shutil.which("shellcheck"):
        done = subprocess.run(
            ["shellcheck", "-x", SCRIPT], cwd=REPO, capture_output=True, text=True
        )
        assert done.returncode == 0, done.stdout


def test_the_images_pins_are_exact():
    for line in (REPO / "docker" / "requirements-calm-routes.txt").read_text().splitlines():
        if line and not line.startswith("#"):
            assert "==" in line, line


def test_no_module_reads_a_fixed_place_on_disk():
    for path in PACKAGE.glob("*.py"):
        strings = [
            n.value
            for n in ast.walk(ast.parse(path.read_text()))
            if isinstance(n, ast.Constant) and isinstance(n.value, str)
        ]
        assert not [s for s in strings if s.startswith(("/mnt", "/home", "/tmp"))], path.name
