"""Which override files are live (`routemaker.override_manifest`; review 2026-12-02, R9)."""

from __future__ import annotations

import importlib.util
import json

import pytest
from rebuild_fixtures import REPO

from routemaker import agency_roads, override_manifest

OVERRIDES = REPO / "fixtures" / "overrides"


def _load_script():
    spec = importlib.util.spec_from_file_location(
        "load_overrides", REPO / "scripts" / "load_overrides.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_manifest_lists_every_file_once_with_a_state() -> None:
    entries = override_manifest.read(OVERRIDES)
    assert entries is not None
    assert {e.file for e in entries} == {p.name for p in OVERRIDES.glob("*.json")}
    for entry in entries:
        if entry.facts:
            assert (OVERRIDES.parent / entry.facts).exists(), entry.facts


@pytest.mark.parametrize(
    ("name", "state"),
    [
        ("2026-11-13-retire-arlington-blvd-service-road.json", "draft"),
        ("2026-11-13-retire-darnestown-lts4-pin.json", "draft"),
        ("2026-11-13-retire-md-borrowed-count-pins.json", "draft"),
        ("2026-11-13-trial-retire-panel-edit-2036.json", "trial"),
        ("2026-11-12-owner-side-streets-and-arlington-index.json", "superseded"),
        ("2026-11-10-owner-north-bethesda-bike-lanes.json", "superseded"),
        ("2026-10-14-owner-darnestown-road.json", "superseded"),
        ("2026-11-13-owner-water-street-nw.json", "pending"),
        ("2026-11-12-owner-patuxent-closed-area.json", "pending"),
        ("2026-11-13-owner-md-rerate-1.json", "live"),
        ("2026-11-04-owner-baltimore-city-review.json", "live"),
    ],
)
def test_drafts_trials_and_unloaded_files_are_marked(name, state) -> None:
    """A file whose own status says DRAFT, TRIAL or not loaded on the PC (README) is not
    live, so a fresh host does not load it."""
    entries = {e.file: e for e in override_manifest.read(OVERRIDES)}
    assert entries[name].state == state


def test_no_file_with_a_draft_status_is_live() -> None:
    for path in override_manifest.live_paths(OVERRIDES):
        status = str(json.loads(path.read_text()).get("status") or "")
        assert not status.startswith(("DRAFT", "TRIAL")), path.name


def test_a_live_file_conflicts_with_no_later_live_file() -> None:
    """Loaded in manifest order, no live stress row disagrees in tier with an approved row a
    later live file writes on the same way without retiring it first: the loader would
    refuse that file on a fresh host."""
    from pipeline.overrides import file_rows

    held: dict[int, tuple[str, dict]] = {}
    for path in override_manifest.live_paths(OVERRIDES):
        document = json.loads(path.read_text())
        for entry in document.get("retire") or []:
            if (
                entry["kind"] == "stress"
                and held.get(entry["osm_way_id"], ("", None))[1] == entry["value"]
            ):
                del held[entry["osm_way_id"]]
        rows = file_rows(document) if document.get("groups") else document.get("rows", [])
        for row in rows:
            if row["kind"] != "stress":
                continue
            before = held.get(row["osm_way_id"])
            assert before is None or before[1]["tier"] == row["value"]["tier"], (
                f"{path.name} way {row['osm_way_id']} against {before[0]}"
            )
            held[row["osm_way_id"]] = (path.name, row["value"])


def _folder(tmp_path, files: dict[str, dict], manifest: list[dict] | None):
    folder = tmp_path / "overrides"
    folder.mkdir()
    for name, document in files.items():
        (folder / name).write_text(json.dumps(document))
    if manifest is not None:
        (tmp_path / "overrides-manifest.json").write_text(
            json.dumps({"version": 1, "files": manifest})
        )
    return folder


def test_an_unlisted_file_or_an_unknown_state_is_refused(tmp_path) -> None:
    folder = _folder(
        tmp_path, {"a.json": {}, "b.json": {}}, [{"file": "a.json", "state": "live", "note": "n"}]
    )
    with pytest.raises(override_manifest.ManifestRefused, match="does not list"):
        override_manifest.read(folder)
    (tmp_path / "overrides-manifest.json").write_text(
        json.dumps(
            {
                "version": 1,
                "files": [
                    {"file": "a.json", "state": "live", "note": "n"},
                    {"file": "b.json", "state": "maybe", "note": "n"},
                ],
            }
        )
    )
    with pytest.raises(override_manifest.ManifestRefused, match="state is one of"):
        override_manifest.read(folder)


def test_the_rebuild_reads_an_unlisted_file_as_not_live_and_says_so(tmp_path, caplog) -> None:
    """A file added without its manifest line must not stop a rebuild: not read, with a
    warning. The load step and the test suite still refuse it (strict)."""
    folder = _folder(
        tmp_path,
        {"a.json": {}, "new.json": {}},
        [
            {"file": "a.json", "state": "live", "note": "n"},
            {"file": "gone.json", "state": "live", "note": "n"},
        ],
    )
    with caplog.at_level("WARNING"):
        assert [p.name for p in override_manifest.live_paths(folder)] == ["a.json"]
    assert "new.json" in caplog.text and "gone.json" in caplog.text
    with pytest.raises(override_manifest.ManifestRefused):
        _load_script().chosen(folder, None)


def test_a_folder_without_a_manifest_is_read_whole(tmp_path) -> None:
    folder = _folder(tmp_path, {"b.json": {}, "a.json": {}}, None)
    assert [p.name for p in override_manifest.live_paths(folder)] == ["a.json", "b.json"]


BLOCK = {
    "blockkey": "k1",
    "routename": "SHERIDAN ST NW",
    "withhold": ["speed"],
    "reason": "r",
    "evidence": "e",
}


def test_a_drafts_block_corrections_wait_for_the_owners_go(tmp_path) -> None:
    folder = _folder(
        tmp_path,
        {
            "live.json": {"version": 1, "rows": [], "agency_blocks": [BLOCK]},
            "draft.json": {
                "version": 1,
                "rows": [],
                "agency_blocks": [{**BLOCK, "blockkey": "k2"}],
            },
        },
        [
            {"file": "live.json", "state": "live", "note": "n"},
            {"file": "draft.json", "state": "draft", "note": "n"},
        ],
    )
    assert set(agency_roads.withheld_blocks(folder)) == {"k1"}


def test_the_load_step_loads_the_live_files_in_order_and_refuses_a_draft(tmp_path) -> None:
    script = _load_script()
    folder = _folder(
        tmp_path,
        {"1.json": {}, "2.json": {}, "3.json": {}, "4.json": {}},
        [
            {"file": "2.json", "state": "live", "note": "n"},
            {"file": "1.json", "state": "live", "note": "n"},
            {"file": "3.json", "state": "draft", "note": "not approved"},
            {"file": "4.json", "state": "pending", "note": "the owner's go"},
        ],
    )
    assert [p.name for p in script.chosen(folder, None)] == ["2.json", "1.json"]
    assert [p.name for p in script.chosen(folder, ["4.json"])] == ["4.json"]
    with pytest.raises(SystemExit, match="3.json is draft"):
        script.chosen(folder, ["3.json"])
    assert script.command(7, False)[-3:] == ["-", "--actor", "7"]
    assert script.command(7, True)[-1] == "--confirm"
