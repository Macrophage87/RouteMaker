"""`manage.py rebuild_preflight` (`pipeline.preflight`): every input a later stage reads,
checked in the first minute, one numbered line each (build hardening, 2026-12-23)."""

from __future__ import annotations

import gzip
import io
import json
import zipfile
from pathlib import Path

import pytest
from django.core.management import call_command
from rebuild_fixtures import write_reference_data
from shapely.geometry import box

from pipeline import preflight


def _urban(path: Path, *boxes) -> Path:
    path.write_text(
        json.dumps(
            {
                "type": "FeatureCollection",
                "features": [
                    {"type": "Feature", "properties": {}, "geometry": box(*b).__geo_interface__}
                    for b in boxes
                ],
            }
        )
    )
    return path


def test_each_check_is_one_numbered_line_and_the_summary_comes_last() -> None:
    def refused():
        raise preflight.Refused("the file\nis gone")

    def broken():
        raise KeyError("x")

    lines: list[str] = []
    failed = preflight.run(
        [("one", lambda: None), ("two", refused), ("three", broken)], out=lines.append
    )
    assert failed == 2
    assert lines == [
        "Test 1 of 3: one ... PASS",
        "Test 2 of 3: two ... FAIL: the file is gone",
        "Test 3 of 3: three ... FAIL: KeyError: 'x'",
        "REBUILD PREFLIGHT: 2 OF 3 FAILED",
    ]
    lines.clear()
    assert preflight.run([("one", lambda: None)], out=lines.append) == 0
    assert lines[-1] == "REBUILD PREFLIGHT: ALL 1 PASSED"


def test_an_area_the_urban_areas_were_never_installed_for_is_named(tmp_path) -> None:
    """Launch risk A2: urban areas installed before maryland-delaware fail the build ~1 h in."""
    path = _urban(tmp_path / "urban-areas.geojson", (-77.1, 38.8, -76.9, 39.0))
    areas = [
        ("dc-baltimore", box(-78.05, 38.2, -76.02, 39.72)),
        ("maryland-delaware", box(-75.8, 38.4, -75.0, 39.8)),
    ]
    assert preflight.uncovered_areas(path, areas) == ["maryland-delaware"]


def test_check_urban_fails_with_the_fix(tmp_path, settings) -> None:
    settings.REBUILD_REFERENCE_DIR = tmp_path
    _urban(tmp_path / "urban-areas.geojson", (0, 0, 1, 1))
    with pytest.raises(
        preflight.Refused, match="no urban areas for dc-baltimore, or only part of it; reinstall"
    ):
        preflight.check_urban()


PITTSBURGH = (-80.6, 39.7, -79.0, 41.0)
PHILADELPHIA = (-76.2, 39.7, -74.9, 40.4)
WILMINGTON = (-75.8, 38.4, -75.0, 39.85)


def test_a_sliver_of_an_older_area_does_not_cover_a_new_one(tmp_path, caplog) -> None:
    """Installed for Delaware, the file keeps a strip of Philadelphia's urban area: the new
    area touches a polygon, and all but the strip would read as country."""
    from pipeline import urban_areas

    path = tmp_path / "urban-areas.geojson"
    national = [box(-75.7, 39.6, -74.95, 40.3), box(-80.3, 40.2, -79.7, 40.7)]
    areas = [("maryland-delaware", box(*WILMINGTON)), ("philadelphia", box(*PHILADELPHIA))]

    old = [PITTSBURGH, WILMINGTON]
    urban_areas.write(urban_areas.clipped(national, old), path, old)
    assert preflight.uncovered_areas(path, areas[:1]) == []
    assert preflight.uncovered_areas(path, areas) == ["philadelphia"]

    urban_areas.write(
        urban_areas.clipped(national, [*old, PHILADELPHIA]), path, [*old, PHILADELPHIA]
    )
    assert preflight.uncovered_areas(path, areas) == []
    assert not caplog.records


def test_a_file_from_before_the_boxes_keeps_the_old_check_and_warns(tmp_path, caplog) -> None:
    path = _urban(tmp_path / "urban-areas.geojson", WILMINGTON)
    assert preflight.uncovered_areas(path, [("philadelphia", box(*PHILADELPHIA))]) == []
    assert "does not say which map areas it was cut to" in caplog.text


def test_the_installers_boxes_cover_every_area_the_settings_build(tmp_path, monkeypatch) -> None:
    """Every joined area on, as the installer and the preflight each read them."""
    import importlib.util

    from config import settings as site
    from pipeline import census_setting, urban_areas

    script = Path(__file__).parents[1] / "scripts" / "install_reference_data.py"
    spec = importlib.util.spec_from_file_location("install_reference_data", script)
    install = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(install)
    joined = {name: site._joined_area(name) for name in site.KNOWN_JOINED_AREAS}
    names = [*site.KNOWN_COVERAGE_AREAS, *joined]
    monkeypatch.setenv("RM_COVERAGE_AREAS", ",".join(names))
    boxes = install.coverage_boxes()
    target = tmp_path / "urban-areas.geojson"
    urban_areas.write([box(*b) for b in boxes], target, boxes)
    areas = census_setting.area_shapes(site.COVERAGE_BBOX, joined, site.KNOWN_COVERAGE_AREAS)
    assert len(areas) == len(names)
    assert preflight.uncovered_areas(target, areas) == []


def test_a_built_state_with_no_speed_law_is_refused(monkeypatch) -> None:
    from pipeline import states

    preflight.check_state_laws()
    monkeypatch.setattr(states, "required_states", lambda: ("DC", "OH", "MD", "KY"))
    with pytest.raises(preflight.Refused, match="no speed law for OH, KY"):
        preflight.check_state_laws()
    names = [what for what, _check in preflight.checks(None)]
    assert "a speed law for every state built" in names


def test_boxes_are_covered_by_the_union_and_a_gap_is_named() -> None:
    covered = [(0, 0, 1, 1), (1, 0, 2, 1)]
    areas = [("across", [(0.5, 0.2, 1.5, 0.8)]), ("past", [(0, 0, 1, 1), (1.5, 0, 2.5, 1)])]
    assert preflight.boxes_not_covered(covered, areas) == ["past"]


def test_a_wilderness_file_built_before_an_area_was_added_is_refused(
    tmp_path, settings, monkeypatch
) -> None:
    """Its wilderness trails would open to bikes with nothing said."""
    from pipeline import restricted_areas

    path = tmp_path / "wilderness.geojson"
    monkeypatch.setattr(restricted_areas, "WILDERNESS_FILE", path)
    path.write_text(json.dumps({"boxes": [settings.COVERAGE_BBOX], "features": []}))
    settings.COVERAGE_AREAS = {"dc-baltimore": settings.COVERAGE_BBOX}
    settings.COVERAGE_JOINED = {}
    preflight.check_wilderness()
    settings.COVERAGE_JOINED = {"up-north": {"boxes": ((-72.0, 43.0, -71.0, 45.0),)}}
    with pytest.raises(preflight.Refused, match="does not cover up-north; run scripts/build_wild"):
        preflight.check_wilderness()
    settings.COVERAGE_JOINED = {}
    settings.COVERAGE_AREAS = {**settings.COVERAGE_AREAS, "far-away": (-90.0, 30.0, -89.0, 31.0)}
    with pytest.raises(preflight.Refused, match="does not cover far-away"):
        preflight.check_wilderness()
    path.write_text(json.dumps({"features": []}))
    with pytest.raises(preflight.Refused, match="does not say which boxes"):
        preflight.check_wilderness()


def test_the_laws_and_wilderness_from_north_carolina_to_florida_are_in(settings, monkeypatch):
    """A stand-in for the areas' own files: the states' laws, and boxes at each state's ends."""
    from pipeline import source

    south = {
        "carolinas": (("NC", "SC"), ((-84.3, 35.0, -75.5, 35.6), (-81.2, 32.05, -80.4, 32.35))),
        "georgia": (("GA",), ((-85.5, 34.0, -83.1, 34.99), (-84.8, 30.7, -81.4, 32.0))),
        "florida": (("FL",), ((-87.5, 30.3, -84.4, 30.7), (-82.1, 24.95, -80.2, 25.6))),
    }
    for area, (states, boxes) in south.items():
        monkeypatch.setitem(source.AREA_STATES, area, states)
        settings.COVERAGE_JOINED = {**settings.COVERAGE_JOINED, area: {"boxes": boxes}}
    preflight.check_state_laws()
    preflight.check_wilderness()


def _census(directory: Path, states=("DC",)) -> Path:
    from pipeline.chunks import STATE_FIPS
    from routemaker import setting

    directory.mkdir(parents=True, exist_ok=True)
    for state in states:
        with zipfile.ZipFile(directory / setting.blocks_file_name(STATE_FIPS[state]), "w") as z:
            z.writestr("blocks.dbf", b"")
        with gzip.open(directory / setting.wac_file_name(state), "wt") as out:
            out.write("w_geocode,C000\n")
    return directory


def test_census_files_are_checked_for_what_the_count_reads(tmp_path) -> None:
    from pipeline.chunks import STATE_FIPS
    from routemaker import setting

    directory = _census(tmp_path / "census")
    assert preflight.census_problems(directory, ("DC",)) == []
    assert "missing from" in preflight.census_problems(directory, ("DC", "MD"))[0]
    with zipfile.ZipFile(directory / setting.blocks_file_name(STATE_FIPS["DC"]), "w") as z:
        z.writestr("a.dbf", b"")
        z.writestr("b.dbf", b"")
    with gzip.open(directory / setting.wac_file_name("DC"), "wt") as out:
        out.write("geocode,jobs\n")
    problems = preflight.census_problems(directory, ("DC",))
    assert any("holds 2 .dbf files, not one" in p for p in problems)
    assert any("has no w_geocode, C000 column" in p for p in problems)


def test_a_missing_binary_is_named() -> None:
    with pytest.raises(preflight.Refused, match="not on PATH: osmium"):
        preflight.check_binaries(lambda name: None if name == "osmium" else f"/bin/{name}")


def test_a_sentinel_street_the_roadway_block_lacks_is_caught_before_the_build(
    tmp_path, settings
) -> None:
    from types import SimpleNamespace

    from pipeline.run import sentinel_street_problems

    class Reference:
        road_blocks = (
            SimpleNamespace(feature_id="1", facts=SimpleNamespace(name="CONNECTICUT AVE NW")),
        )

    settings.REBUILD_SENTINEL_LTS4_STREET = "NOT A STREET NW"
    assert sentinel_street_problems(Reference()) == [
        "the installed Roadway Block has no block named NOT A STREET NW, so its sentinel "
        "cannot be checked"
    ]
    settings.REBUILD_SENTINEL_LTS4_STREET = ""
    assert sentinel_street_problems(Reference()) == []
    settings.REBUILD_SENTINEL_LTS4_STREET = "Connecticut Ave NW"
    assert sentinel_street_problems(Reference()) == []


@pytest.mark.django_db
def test_the_command_passes_on_a_good_install_and_fails_on_a_broken_one(
    tmp_path, settings, monkeypatch
) -> None:
    reference = write_reference_data(tmp_path)
    _urban(reference / "urban-areas.geojson", settings.COVERAGE_BBOX)
    settings.REBUILD_REFERENCE_DIR = reference
    settings.REBUILD_CROSSINGS_FIXTURE = reference / "crossings.json"
    settings.REBUILD_ALLOW_NO_AGENCY_LTS = True
    settings.REBUILD_ALLOW_NO_NCR = True
    settings.REBUILD_VOLUME_MIN_ROWS = 0
    settings.REBUILD_CENSUS_DIR = None
    monkeypatch.setattr(preflight, "check_binaries", lambda: None)

    out = io.StringIO()
    call_command("rebuild_preflight", stdout=out)
    lines = out.getvalue().splitlines()
    assert all(line.endswith("... PASS") for line in lines[:-1]), lines
    assert lines[-1] == f"REBUILD PREFLIGHT: ALL {len(lines) - 1} PASSED"

    (reference / "volume.json").unlink()
    out = io.StringIO()
    with pytest.raises(SystemExit) as exited:
        call_command("rebuild_preflight", "--census-dir", str(tmp_path / "none"), stdout=out)
    assert exited.value.code == 1
    text = out.getvalue()
    assert "reference data in" in text and "volume.json is absent" in text
    assert "Census files in" in text and "missing from" in text
    assert text.splitlines()[-1].startswith("REBUILD PREFLIGHT: ")
    assert "FAILED" in text.splitlines()[-1]
