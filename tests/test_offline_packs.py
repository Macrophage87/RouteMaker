"""Region packs for riding off grid (core.offline_packs, pipeline.offline_packs), 2026-11-13.
Synthetic ways only."""

from __future__ import annotations

import gzip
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
def test_each_pack_holds_its_regions_ways_and_current_names_the_build(
    ways, tmp_path, settings
) -> None:
    settings.TILES_DIR = tmp_path
    out = tmp_path / "offline-packs"
    found = builder.build_packs(SCHEMA, out, "20261113T030000Z", settings.COVERAGE_BBOX)
    by_id = {p["id"]: p for p in found["packs"]}

    def names(region: str) -> set[str]:
        build = out / found["dir"]
        raw = gzip.decompress((build / by_id[region]["file"]).read_bytes())
        # The order and spacing the phone's own reader needs (frontend lib/packReader.ts).
        assert re.match(
            rb'\{"v":1,"nodes":\[[^"]*\],"edges":\[[^"]*\],"shapes":\[[^"]*\],"names":', raw
        )
        graph = json.loads(raw)
        return set(graph["names"])

    assert names("dc-nova") == {"K Street", "Wilson Boulevard", "Queen Street"}, (
        "Arlington is inside the Beltway; Martinsburg is south of the Potomac"
    )
    assert names("baltimore-somd") == {"Charles Street", "Annapolis Road", "La Plata Road"}
    assert names("frederick-cumberland") == {"River Road"}, "Potomac, Maryland"
    assert set(by_id) == {"dc-nova", "baltimore-somd", "frederick-cumberland"}, "no whole map"
    assert all(p["bytes"] > 0 and len(p["sha256"]) == 64 for p in found["packs"])
    assert found["dir"] == "packs-20261113T030000Z"
    assert offline_packs.manifest()["build_id"] == "20261113T030000Z"
    # The same map gives the same bytes.
    again = builder.build_packs(SCHEMA, out, "20261113T040000Z", settings.COVERAGE_BBOX)
    assert [p["sha256"] for p in again["packs"]] == [p["sha256"] for p in found["packs"]]


@db
def test_two_builds_are_kept_and_a_half_written_one_never_served(ways, tmp_path, settings) -> None:
    out = tmp_path / "offline-packs"
    import os

    stale = out / "packs-20261101T000000Z.part"
    stale.mkdir(parents=True)
    os.utime(stale, (0, 0))
    for build in ("20261110T000000Z", "20261111T000000Z", "20261112T000000Z"):
        builder.build_packs(SCHEMA, out, build, settings.COVERAGE_BBOX)
    kept = sorted(p.name for p in out.iterdir())
    # A half-written build from more than a day ago goes; the manifest names the newest.
    assert kept == ["manifest.json", "packs-20261111T000000Z", "packs-20261112T000000Z"]
    assert json.loads((out / "manifest.json").read_text())["dir"] == "packs-20261112T000000Z"


@db
def test_a_retry_with_the_same_build_keeps_its_packs_and_the_tile_pruning_never_touches_them(
    ways, tmp_path, settings
) -> None:
    from pipeline import retention

    tiles = tmp_path / "tiles"
    out = tiles / "offline-packs"
    first = builder.build_packs(SCHEMA, out, "20261113T030000Z", settings.COVERAGE_BBOX)
    written = (out / first["dir"] / "dc-nova.json.gz").stat().st_mtime_ns
    again = builder.build_packs(SCHEMA, out, "20261113T030000Z", settings.COVERAGE_BBOX)
    assert again["packs"] == first["packs"]
    assert (out / first["dir"] / "dc-nova.json.gz").stat().st_mtime_ns == written
    # The worker's prune after every rebuild walks every folder under tiles as a router's.
    retention.prune_tile_builds(tiles, keep=0, protect=["20261113T030000Z"])
    assert (out / first["dir"] / "dc-nova.json.gz").is_file()


@db
def test_packs_of_the_same_build_drawn_for_the_old_areas_are_built_again(
    ways, tmp_path, settings
) -> None:
    """build_offline_packs run for the map already live, after the areas were drawn again
    (2026-12-20): the old packs are not listed as they were (the API has no area for them)."""
    out = tmp_path / "offline-packs"
    folder = out / "packs-20261113T030000Z"
    folder.mkdir(parents=True)
    (folder / "beltway.json.gz").write_bytes(b"old")
    old = [{"id": "beltway", "name": "Inside the Beltway", "file": "beltway.json.gz"}]
    (folder / "packs.json").write_text(json.dumps(old))
    found = builder.build_packs(SCHEMA, out, "20261113T030000Z", settings.COVERAGE_BBOX)
    assert [p["id"] for p in found["packs"]] == [r.id for r in offline_packs.regions()]
    # Beside the old folder, which a manifest may name, never over it.
    assert found["dir"] == "packs-20261113T030000Z-2"
    assert (folder / "beltway.json.gz").exists()


def _offline_builder(monkeypatch, names: list[tuple[str, str]]) -> None:
    """build_packs with no database: each region an empty network."""
    from types import SimpleNamespace

    monkeypatch.setattr(
        builder, "regions", lambda: [SimpleNamespace(id=i, name=n) for i, n in names]
    )
    monkeypatch.setattr(builder, "region_wkt", lambda region, box: "")
    monkeypatch.setattr(builder, "region_ways", lambda schema, area: [])
    monkeypatch.setattr(builder, "region_places", lambda schema, area: [])


def test_packs_drawn_again_for_the_live_build_never_take_its_folder_away(
    monkeypatch, tmp_path, settings
) -> None:
    """build_offline_packs run again for the build the manifest names, after the areas were
    drawn again: the folder phones are downloading from stays until the manifest names the
    new one, which is written beside it."""
    out = tmp_path / "offline-packs"
    _offline_builder(monkeypatch, [("beltway", "Inside the Beltway")])
    first = builder.build_packs(SCHEMA, out, "20261113T030000Z", settings.COVERAGE_BBOX)
    assert first["dir"] == "packs-20261113T030000Z"
    live = out / first["dir"] / "beltway.json.gz"

    _offline_builder(monkeypatch, [("dc-nova", "Washington and Northern Virginia")])
    again = builder.build_packs(SCHEMA, out, "20261113T030000Z", settings.COVERAGE_BBOX)
    assert again["dir"] == "packs-20261113T030000Z-2"
    assert json.loads((out / "manifest.json").read_text())["dir"] == again["dir"]
    assert (out / again["dir"] / "dc-nova.json.gz").is_file()
    assert live.is_file(), "the old folder stays for a download under way; _prune takes it later"

    # A retry finds the newest and keeps it; drawn again once more, the next name.
    assert (
        builder.build_packs(SCHEMA, out, "20261113T030000Z", settings.COVERAGE_BBOX)["dir"]
        == again["dir"]
    )
    _offline_builder(monkeypatch, [("pittsburgh", "Greater Pittsburgh")])
    third = builder.build_packs(SCHEMA, out, "20261113T030000Z", settings.COVERAGE_BBOX)
    assert third["dir"] == "packs-20261113T030000Z-3"
    # Two kept (KEEP_BUILDS): the newest and the one before it.
    assert sorted(p.name for p in out.iterdir() if p.is_dir()) == [
        "packs-20261113T030000Z-2",
        "packs-20261113T030000Z-3",
    ]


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
def test_the_list_names_each_pack_and_its_address(ways, tmp_path, settings, client) -> None:
    settings.TILES_DIR = tmp_path
    headers = {"HTTP_X_FORWARDED_FOR": "198.51.100.120"}
    before = client.get("/api/offline/packs", **headers)
    assert before.status_code == 503 and before.json() == {"error": "not_built"}
    builder.build_packs(
        SCHEMA, tmp_path / "offline-packs", "20261113T030000Z", settings.COVERAGE_BBOX
    )
    answer = client.get("/api/offline/packs?preset=novice", **headers)
    assert answer.status_code == 200
    body = answer.json()
    assert body["build_id"] == "20261113T030000Z"
    assert [p["id"] for p in body["packs"]] == [r.id for r in offline_packs.regions()]
    assert body["packs"][0]["url"] == "/offline-packs/packs-20261113T030000Z/dc-nova.json.gz"
    assert len(body["level_factor"]) == 11
    # Each ride type's own prices, so the phone plans a Novice route at Novice's (v0.34.0).
    assert body["level_factors"]["novice"] == body["level_factor"]
    assert set(body["level_factors"]) == set(presets.PRESETS)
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
    replaced = {p["id"]: p["replaces"] for p in body["packs"]}
    assert replaced["dc-nova"] == ["beltway", "nova", "all"]
    assert body["box"] == list(settings.COVERAGE_BBOX)
    foreign = client.get("/api/offline/packs", HTTP_SEC_FETCH_SITE="cross-site", **headers)
    assert foreign.status_code == 403


def test_both_web_servers_serve_only_pack_files_to_this_site() -> None:
    """The Caddyfile (compose) and the beta nginx template serve the same files under the
    same guard: a build's pack files only, never the manifest or `current`, same-site only."""
    from pathlib import Path

    repo = Path(__file__).resolve().parents[1]
    caddy = (repo / "Caddyfile").read_text()
    block = caddy[caddy.index("handle /offline-packs/* {") :]
    block = block[: block.index("\n\t}\n")]
    assert r"path_regexp ^/offline-packs/packs-[0-9]+T[0-9]+Z(-[0-9]+)?/[a-z-]+\.json\.gz$" in block
    # The day-long header has a path matcher, so the refusal's no-store runs after it.
    assert 'header /offline-packs/* Cache-Control "private, max-age=86400"' in block
    assert 'header @foreign Cache-Control "no-store"' in block
    assert "respond @foreign 403" in block and "root * /srv/tiles" in block
    nginx = (repo / "deploy" / "beta" / "nginx-routemaker.conf.template").read_text()
    location = nginx[nginx.index("location ~ ^/offline-packs/") :]
    location = location[: location.index("\n    }\n")]
    assert r"(?P<rm_pack>packs-[0-9]+T[0-9]+Z(?:-[0-9]+)?/[a-z-]+\.json\.gz)$" in location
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
