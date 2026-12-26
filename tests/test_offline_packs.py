"""The maps for no signal: the squares a build writes and the list the API gives of them
(pipeline.offline_packs), and the older whole packs still listed (core.offline_packs), 2026-11-13.
Synthetic ways only."""

from __future__ import annotations

import gzip
import hashlib
import json
import math
import re

import pytest
from django.db import connection

from core import offline_packs, presets
from pipeline import offline_packs as builder
from pipeline.offline_network import offline_way
from pipeline.writers import OfflineWayWriter

db = pytest.mark.django_db(transaction=True)
SCHEMA = "packs_test"
K_LAT = 111_195


def _at(lon: float, lat: float, east_m: float = 0.0, north_m: float = 0.0):
    return (lon + east_m / (K_LAT * math.cos(math.radians(lat))), lat + north_m / K_LAT)


def test_the_packs_are_his_riding_areas_put_together() -> None:
    """Six packs in place of eleven (the owner, 2026-12-20: "We might want to use larger
    chunks"), none the whole map: each a few of the old areas, standing for them."""
    regions = offline_packs.REGIONS
    assert [r.id for r in regions] == [
        "dc-nova",
        "baltimore-somd",
        "frederick-cumberland",
        "pittsburgh",
        "va-central-valley",
        "west-virginia",
        "va-southwest",
        "delmarva",
        "hampton-roads",
    ]
    assert sum(p.outline is None for r in regions for p in r.parts) == 1, "one part is the rest"
    for region in regions:
        assert all(p.outline is None or p.outline[0] == p.outline[-1] for p in region.parts)
        # The part with no outline (the rest of the home box) takes only joined parts beside it
        # (southern St. Mary's, 2026-12-22): nothing else of the home box.
        assert all(p.outline is not None or i == 0 for i, p in enumerate(region.parts))
        assert all(p.area is not None for p in region.parts[1:] if region.parts[0].outline is None)
    # Every old pack is stood for, the whole map by the home box's three.
    standing = {r.id: r.replaces + tuple(x for p in r.parts for x in p.replaces) for r in regions}
    stood = {
        old: [r for r, olds in standing.items() if old in olds]
        for olds in standing.values()
        for old in olds
    }
    assert stood == {
        "beltway": ["dc-nova"],
        "nova": ["dc-nova"],
        "all": ["dc-nova", "baltimore-somd", "frederick-cumberland"],
        "baltimore": ["baltimore-somd"],
        "rest": ["baltimore-somd"],
        "nw-exurbs": ["frederick-cumberland"],
        "md-west": ["frederick-cumberland"],
        "va-central": ["va-central-valley"],
        "va-valley": ["va-central-valley"],
    }


def _covering(lon: float, lat: float) -> list[str]:
    from django.contrib.gis.geos import Point

    return [
        r.id
        for r in offline_packs.regions()
        if offline_packs.region_shape(r).covers(Point(lon, lat))
    ]


def test_the_home_areas_tile_the_box_without_overlap(settings) -> None:
    """Each point of the home box is in one pack's area: the Beltway's in Washington's, the
    northwest exurbs' outline cut by it."""
    from django.contrib.gis.geos import Polygon

    shapes = [offline_packs.region_shape(r) for r in offline_packs.regions()]
    box = Polygon(offline_packs._box_outline(settings.COVERAGE_BBOX))
    total = sum(s.intersection(box).area for s in shapes)
    assert abs(total - box.area) < 1e-6
    assert _covering(-77.03, 38.90) == ["dc-nova"], "downtown DC"
    assert _covering(-77.10, 38.88) == ["dc-nova"], "Arlington"
    assert _covering(-77.06, 38.99) == ["dc-nova"], "Bethesda, inside the Beltway"
    assert _covering(-77.18, 39.00) == ["frederick-cumberland"], "Potomac, Maryland"
    assert _covering(-76.73, 38.96) == ["baltimore-somd"], "Bowie"
    assert _covering(-76.98, 38.53) == ["baltimore-somd"], "La Plata"


def test_a_pack_spans_the_home_box_and_its_joined_area(settings) -> None:
    """Frederick to Cumberland reaches from Montgomery County into Western Maryland, one area;
    with Western Maryland not served, it is the northwest exurbs alone, so named."""
    from config import settings as config_settings

    settings.COVERAGE_JOINED = {
        name: config_settings._joined_area(name) for name in ("virginia", "western-md-pittsburgh")
    }
    found = {r.id: r for r in offline_packs.regions()}
    assert found["frederick-cumberland"].name == "Frederick to Cumberland"
    assert _covering(-77.41, 39.414) == ["frederick-cumberland"], "Frederick"
    assert _covering(-78.76, 39.65) == ["frederick-cumberland"], "Cumberland"
    assert _covering(-80.0, 40.44) == ["pittsburgh"]
    assert _covering(-77.44, 37.54) == ["va-central-valley"], "Richmond"
    assert _covering(-78.87, 38.45) == ["va-central-valley"], "Harrisonburg"
    area = offline_packs.area_of("frederick-cumberland")
    assert area["far"] is False and len(area["shape"]) == 1, "one polygon across the box's edge"
    assert offline_packs.replaces("frederick-cumberland") == ["nw-exurbs", "all", "md-west"]
    settings.COVERAGE_JOINED = {}
    found = {r.id: r for r in offline_packs.regions()}
    assert list(found) == ["dc-nova", "baltimore-somd", "frederick-cumberland"]
    assert found["frederick-cumberland"].name == "Northwest exurbs"
    # Western Maryland is not in it, so a kept Western Maryland pack is not deleted for it.
    assert offline_packs.replaces("frederick-cumberland") == ["nw-exurbs", "all"]
    assert offline_packs.area_of("pittsburgh") is None


@pytest.fixture
def ways():
    """Streets in downtown DC, Arlington, Baltimore, La Plata, Potomac, Martinsburg and Bowie."""
    from pipeline.schema import SEGMENT_DDL  # noqa: F401 - the table's DDL is the rebuild's own

    with connection.cursor() as cursor:
        cursor.execute(f"DROP SCHEMA IF EXISTS {SCHEMA} CASCADE")
        cursor.execute(f"CREATE SCHEMA {SCHEMA}")
        cursor.execute(
            f"CREATE TABLE {SCHEMA}.offline_way (osm_way_id bigint PRIMARY KEY,"
            " node_ids bigint[] NOT NULL, geometry geometry(LineString, 4326) NOT NULL,"
            " level2 smallint NOT NULL, flags smallint NOT NULL, direction smallint NOT NULL,"
            " name text)"
        )
    writer = OfflineWayWriter.__new__(OfflineWayWriter)
    writer.schema, writer.pending, writer.written = SCHEMA, [], 0
    places = {
        1: ("K Street", (-77.03, 38.90)),
        2: ("Wilson Boulevard", (-77.10, 38.88)),
        3: ("Charles Street", (-76.615, 39.30)),
        4: ("La Plata Road", (-76.98, 38.53)),
        5: ("River Road", (-77.18, 39.00)),
        # Martinsburg, West Virginia: south of the Potomac, so with Northern Virginia.
        6: ("Queen Street", (-77.964, 39.456)),
        # Bowie, Prince George's north of Upper Marlboro: with Baltimore.
        7: ("Annapolis Road", (-76.73, 38.96)),
    }
    for way_id, (name, (lon, lat)) in places.items():
        points = [_at(lon, lat), _at(lon, lat, east_m=200)]
        writer.add(
            offline_way(
                way_id,
                {"highway": "residential", "name": name},
                [way_id * 10, way_id * 10 + 1],
                [0, 1],
                points,
                tier=1,
                half=False,
                access_reason=None,
                walk_bike=False,
                unpaved=False,
                mtb_only=False,
            )
        )
    writer.close()
    yield
    with connection.cursor() as cursor:
        cursor.execute(f"DROP SCHEMA IF EXISTS {SCHEMA} CASCADE")


@db
def test_a_build_writes_its_squares_and_the_manifest_names_them(ways, tmp_path, settings) -> None:
    settings.TILES_DIR = tmp_path
    out = tmp_path / "offline-packs"
    with connection.cursor() as cursor:
        cursor.execute(
            f"CREATE TABLE {SCHEMA}.offline_place (name text NOT NULL, kind text NOT NULL,"
            " geometry geometry(Point, 4326) NOT NULL)"
        )
        cursor.execute(
            f"INSERT INTO {SCHEMA}.offline_place VALUES"
            " ('Lincoln Park', 'park', ST_SetSRID(ST_Point(-76.99, 38.89), 4326)),"
            " ('White House', 'sight', ST_SetSRID(ST_Point(-77.0365, 38.8977), 4326))"
        )
    found = builder.build_packs(SCHEMA, out, "20261113T030000Z")
    assert found["v"] == 2 and "packs" not in found
    assert found["dir"] == "packs-20261113T030000Z"
    assert offline_packs.manifest() == found
    folder = out / found["dir"]
    streets = {}
    for square, facts in found["squares"].items():
        raw = (folder / f"sq-{square}.json.gz").read_bytes()
        assert facts == {"bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}
        graph = json.loads(gzip.decompress(raw))
        streets[square] = (graph["names"], [p[0] for p in graph["places"]])
    assert streets == {
        # Downtown DC and Arlington share a square; Lincoln Park's has no road here.
        "-309_155": (["K Street", "Wilson Boulevard"], ["White House"]),
        "-307_157": (["Charles Street"], []),
        "-308_154": (["La Plata Road"], []),
        "-309_156": (["River Road"], []),
        "-312_157": (["Queen Street"], []),
        "-307_155": (["Annapolis Road"], []),
    }
    left = {p.name for p in folder.iterdir()} - {f"sq-{s}.json.gz" for s in streets}
    assert left == {"squares.json"}, "nothing of the work left"
    # The same map gives the same bytes.
    again = builder.build_packs(SCHEMA, out, "20261113T040000Z")
    assert again["squares"] == found["squares"]


@db
def test_two_builds_are_kept_and_a_half_written_one_never_served(ways, tmp_path) -> None:
    out = tmp_path / "offline-packs"
    import os

    stale = out / "packs-20261101T000000Z.part"
    stale.mkdir(parents=True)
    os.utime(stale, (0, 0))
    for build in ("20261110T000000Z", "20261111T000000Z", "20261112T000000Z"):
        builder.build_packs(SCHEMA, out, build)
    kept = sorted(p.name for p in out.iterdir())
    # A half-written build from more than a day ago goes; the manifest names the newest.
    assert kept == ["manifest.json", "packs-20261111T000000Z", "packs-20261112T000000Z"]
    assert json.loads((out / "manifest.json").read_text())["dir"] == "packs-20261112T000000Z"


@db
def test_a_retry_with_the_same_build_keeps_its_squares_and_the_tile_pruning_never_touches_them(
    ways, tmp_path
) -> None:
    from pipeline import retention

    tiles = tmp_path / "tiles"
    out = tiles / "offline-packs"
    first = builder.build_packs(SCHEMA, out, "20261113T030000Z")
    square = out / first["dir"] / "sq--309_155.json.gz"
    written = square.stat().st_mtime_ns
    again = builder.build_packs(SCHEMA, out, "20261113T030000Z")
    assert again["squares"] == first["squares"] and again["dir"] == first["dir"]
    assert square.stat().st_mtime_ns == written
    # The worker's prune after every rebuild walks every folder under tiles as a router's.
    retention.prune_tile_builds(tiles, keep=0, protect=["20261113T030000Z"])
    assert square.is_file()


@db
def test_a_build_cut_again_never_takes_its_folder_away(ways, tmp_path, monkeypatch) -> None:
    """build_offline_packs run for the map already live, whose folder holds whole packs (or
    squares of another size): the folder phones are downloading from stays, the new one is written
    beside it."""
    out = tmp_path / "offline-packs"
    folder = out / "packs-20261113T030000Z"
    folder.mkdir(parents=True)
    (folder / "dc-nova.json.gz").write_bytes(b"old")
    (folder / "packs.json").write_text("[]")
    found = builder.build_packs(SCHEMA, out, "20261113T030000Z")
    assert found["dir"] == "packs-20261113T030000Z-2"
    assert (folder / "dc-nova.json.gz").exists()
    # A retry finds the newest and keeps it; cut another way, the next name.
    assert builder.build_packs(SCHEMA, out, "20261113T030000Z")["dir"] == found["dir"]
    monkeypatch.setattr(builder, "SQUARE_DEG", 0.125)
    third = builder.build_packs(SCHEMA, out, "20261113T030000Z")
    assert third["dir"] == "packs-20261113T030000Z-3"
    # Two kept (KEEP_BUILDS): the newest and the one before it.
    assert sorted(p.name for p in out.iterdir() if p.is_dir()) == [
        "packs-20261113T030000Z-2",
        "packs-20261113T030000Z-3",
    ]


@db
def test_an_empty_table_leaves_the_last_build_listed(ways, tmp_path) -> None:
    out = tmp_path / "offline-packs"
    builder.build_packs(SCHEMA, out, "20261113T030000Z")
    before = (out / "manifest.json").read_text()
    with connection.cursor() as cursor:
        cursor.execute(f"TRUNCATE {SCHEMA}.offline_way")
    with pytest.raises(RuntimeError, match="no ways"):
        builder.build_packs(SCHEMA, out, "20261114T030000Z")
    assert (out / "manifest.json").read_text() == before
    assert [p.name for p in out.iterdir() if p.is_dir()] == ["packs-20261113T030000Z"]


@db
def test_a_pricing_that_fails_keeps_the_last_build_listed(ways, tmp_path, monkeypatch) -> None:
    """Never squares without prices in place of priced ones; the deadline reaches the pricing."""
    out = tmp_path / "offline-packs"
    builder.build_packs(SCHEMA, out, "20261113T030000Z")
    before = (out / "manifest.json").read_text()

    def dies(schema, deadline=None):
        raise RuntimeError(f"no prices by {deadline}")
        yield

    monkeypatch.setattr(builder, "read_prices", dies)
    with pytest.raises(RuntimeError, match="no prices by 12.5"):
        builder.build_packs(SCHEMA, out, "20261114T030000Z", deadline=12.5)
    assert (out / "manifest.json").read_text() == before
    assert not (out / "packs-20261114T030000Z").exists()


def test_a_rebuild_whose_squares_fail_says_so_in_its_result(tmp_path, monkeypatch, settings):
    """The swap stands and the drift report is written; then the stage fails by name."""
    from pathlib import Path

    from pipeline import run
    from pipeline.rebuild import RebuildFailed, Stage, run_rebuild

    context = run.RebuildContext(
        source_pbf=Path("x"), work_dir=tmp_path, reference_dir=tmp_path, deadline=99.0
    )
    context.tiles_dir = tmp_path
    asked, reported = [], []

    def fails(*args, deadline=None):
        asked.append(deadline)
        raise RuntimeError("a pricing worker died")

    monkeypatch.setattr(builder, "build_packs", fails)
    monkeypatch.setattr(run.reconcile, "drift_report", lambda *a: reported.append(a))
    handlers = run.build_handlers(context, load_overrides=lambda: [])
    with pytest.raises(RebuildFailed) as failed:
        run_rebuild(handlers, skip=frozenset(Stage) - {Stage.RECONCILE})
    assert failed.value.stage is Stage.RECONCILE
    assert "no-signal squares not built" in str(failed.value)
    assert "a pricing worker died" in str(failed.value)
    assert asked == [99.0] and len(reported) == 1


def test_a_region_with_nothing_left_of_it_has_no_area(monkeypatch) -> None:
    from django.contrib.gis.geos import MultiPolygon

    region = offline_packs.regions()[0]
    monkeypatch.setattr(offline_packs, "region_shape", lambda r: MultiPolygon())
    assert offline_packs.area_of(region.id) is None


def test_a_manifest_of_another_version_lists_nothing(tmp_path, settings) -> None:
    settings.TILES_DIR = tmp_path
    (tmp_path / "offline-packs").mkdir()
    (tmp_path / "offline-packs" / "manifest.json").write_text('{"v": 99, "dir": "packs-x"}')
    assert offline_packs.manifest() is None


@db
def test_the_list_names_the_maps_and_their_squares(ways, tmp_path, settings, client) -> None:
    settings.TILES_DIR = tmp_path
    headers = {"HTTP_X_FORWARDED_FOR": "198.51.100.120"}
    before = client.get("/api/offline/packs", **headers)
    assert before.status_code == 503 and before.json() == {"error": "not_built"}
    found = builder.build_packs(SCHEMA, tmp_path / "offline-packs", "20261113T030000Z")
    maps = {m.id: m for m in offline_packs.named_maps()}
    # As if the build had all of Washington's squares and all but one of the TransVirginia's.
    route = maps["transvirginia"].squares
    whole = dict.fromkeys((*maps["washington"].squares, *route), {"bytes": 5, "sha256": "ab"})
    del whole[route[0]]
    builder.write_manifest(
        tmp_path / "offline-packs", found["dir"], "20261113T030000Z", found["squares"] | whole
    )
    answer = client.get("/api/offline/packs?preset=novice", **headers)
    assert answer.status_code == 200
    body = answer.json()
    assert body["build_id"] == "20261113T030000Z" and body["graph_v"] == 1
    assert body["packs"] == [], "a phone from before the squares lists nothing"
    assert body["squares_dir"] == "/offline-packs/packs-20261113T030000Z/"
    assert body["squares"]["-309_155"] == [5, "ab"]
    charles = found["squares"]["-307_157"]
    assert body["squares"]["-307_157"] == [charles["bytes"], charles["sha256"]]
    assert body["maps"] == [
        {
            "id": "washington",
            "name": "Washington",
            "kind": "area",
            "far": False,
            "squares": list(maps["washington"].squares),
            "replaces": list(maps["washington"].replaces),
        },
        {
            "id": "transvirginia",
            "name": "TransVirginia, DC to Damascus",
            "kind": "corridor",
            "far": False,
            "squares": list(route[1:]),
            "replaces": [],
        },
    ]
    # By level, then the junctions' four (`offline_network.junction_prices`).
    assert len(body["level_factor"]) == 15
    # Each ride type's own prices, so the phone plans a Novice route at Novice's (v0.34.0).
    assert body["level_factors"]["novice"] == body["level_factor"]
    assert set(body["level_factors"]) == set(presets.PRESETS)
    assert body["box"] == list(settings.COVERAGE_BBOX)
    foreign = client.get("/api/offline/packs", HTTP_SEC_FETCH_SITE="cross-site", **headers)
    assert foreign.status_code == 403


@db
def test_a_manifest_of_whole_packs_is_listed_as_it_was(tmp_path, settings, client) -> None:
    """A deployment keeps its whole packs until its next map ships."""
    settings.TILES_DIR = tmp_path
    (tmp_path / "offline-packs").mkdir()
    packs = [
        {
            "id": r.id,
            "name": r.name,
            "file": f"{r.id}.json.gz",
            "bytes": 10 + i,
            "ways": 3,
            "places": 0,
            "sha256": f"{i:064}",
        }
        for i, r in enumerate(offline_packs.regions())
    ]
    manifest = {
        "v": 1,
        "build_id": "20261113T030000Z",
        "dir": "packs-20261113T030000Z",
        "built_at": "2026-11-13T04:00:00+00:00",
        "graph_v": 1,
        "packs": packs,
    }
    (tmp_path / "offline-packs" / "manifest.json").write_text(json.dumps(manifest, indent=1))
    answer = client.get("/api/offline/packs", HTTP_X_FORWARDED_FOR="198.51.100.121")
    assert answer.status_code == 200
    body = answer.json()
    assert list(body) == [
        "build_id", "built_at", "graph_v", "packs", "level_factor", "level_factors", "box",
    ]  # fmt: skip
    assert [p["id"] for p in body["packs"]] == ["dc-nova", "baltimore-somd", "frederick-cumberland"]
    first = body["packs"][0]
    assert {k: v for k, v in first.items() if k != "area"} == {
        "id": "dc-nova",
        "name": "Washington and Northern Virginia",
        "bytes": 10,
        "sha256": "0" * 64,
        "url": "/offline-packs/packs-20261113T030000Z/dc-nova.json.gz",
        "replaces": ["beltway", "nova", "all"],
    }
    # Each pack's area, for the phone's map and its pick of the pack to open for a ride.
    areas = {p["id"]: p["area"] for p in body["packs"]}
    washington = areas["dc-nova"]
    assert washington["far"] is False
    ring = washington["shape"][0][0]
    assert ring[0] == ring[-1] and len(washington["shape"]) == 1, "the Beltway and NoVA as one"
    # Baltimore and Southern Maryland is the rest of the box: drawn in full, not left to the phone.
    assert areas["baltimore-somd"]["shape"][0][0][0] != areas["baltimore-somd"]["shape"][0][0][1]
    # What a phone from before 2026-12-20 reads: each pack its own outline, none the whole map,
    # so it never takes one pack for the whole home box.
    assert washington["outline"] == washington["shape"][0][0]
    assert not any(areas[i]["whole"] or areas[i]["outside_beltway"] for i in areas)


def test_both_web_servers_serve_only_pack_files_to_this_site() -> None:
    """The Caddyfile (compose) and the beta nginx template serve the same files under the
    same guard: a build's squares or packs only, never the manifest, same-site only."""
    from pathlib import Path

    repo = Path(__file__).resolve().parents[1]
    caddy = (repo / "Caddyfile").read_text()
    block = caddy[caddy.index("handle /offline-packs/* {") :]
    block = block[: block.index("\n\t}\n")]
    names = re.search(r"@unlisted not path_regexp (\S+)", block)[1]
    # The day-long header has a path matcher, so the refusal's no-store runs after it.
    assert 'header /offline-packs/* Cache-Control "private, max-age=86400"' in block
    assert 'header @foreign Cache-Control "no-store"' in block
    assert "respond @foreign 403" in block and "root * /srv/tiles" in block
    nginx = (repo / "deploy" / "beta" / "nginx-routemaker.conf.template").read_text()
    location = nginx[nginx.index("location ~ ^/offline-packs/") :]
    location = location[: location.index("\n    }\n")]
    theirs = re.match(r"location ~ (\S+) \{", location)[1]
    folder = "/offline-packs/packs-20261113T030000Z"
    for rule in (names, theirs):
        for served in ("/dc-nova", "-2/dc-nova", "/sq--309_155", "-2/sq-3_-4"):
            assert re.search(rule, f"{folder}{served}.json.gz"), (rule, served)
        for refused in (
            "/offline-packs/manifest.json",
            f"{folder}/squares.json",
            f"{folder}/packs.json",
            f"{folder}/sq--309.json.gz",
            f"{folder}/sq--309_155.json.gz.part",
            f"{folder}.part/sq--309_155.json.gz",
            f"{folder}/../sq--309_155.json.gz",
        ):
            assert not re.search(rule, refused), (rule, refused)
    assert "$rmbeta_basemap_foreign" in location
    # A named capture: the same-site map is a regex map, which resets $1 (#1295).
    assert "alias @DATA_ROOT@/tiles/offline-packs/$rm_pack;" in location


def test_a_later_area_is_a_pack_of_its_own(settings) -> None:
    """Southwest Florida (the owner, 2026-11-23) is its own pack, its box the outline, with
    nothing cut out of it, far off the home map; the home regions are unchanged."""
    home_ids = [r.id for r in offline_packs.regions()]
    settings.COVERAGE_AREAS = {
        "dc-baltimore": settings.COVERAGE_BBOX,
        "southwest-florida": settings.SOUTHWEST_FLORIDA_BBOX,
    }
    *home, florida = offline_packs.regions()
    assert [r.id for r in home] == home_ids
    assert (florida.id, florida.name, florida.far) == (
        "southwest-florida",
        "Southwest Florida",
        True,
    )
    area = offline_packs.area_of("southwest-florida")
    (ring,) = area["shape"][0]
    box = offline_packs._box_outline(settings.SOUTHWEST_FLORIDA_BBOX)
    assert len(area["shape"]) == 1 and {tuple(p) for p in ring} == set(box)
    assert area["far"] is True and offline_packs.area_of("dc-nova")["far"] is False


def test_the_valley_and_western_maryland_split_the_strip() -> None:
    """The two parts over the 2026-12-17 strip meet at the West Virginia line, not repeat."""
    from shapely.geometry import Polygon
    from shapely.geometry import box as shape

    a, b = Polygon(offline_packs._VA_VALLEY), Polygon(offline_packs._MD_WEST)
    assert a.is_valid and b.is_valid
    assert a.intersection(b).area < 1e-9
    assert abs(a.union(b).area - shape(-79.49, 38.2, -78.05, 39.72).area) < 1e-9
