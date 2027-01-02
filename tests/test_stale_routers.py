"""`check_operations` flags a router still on an older build after a swap (review 2026-10-29).

valhalla_service does not reload tiles, so after a swap the routers serve the
previous build until something restarts them. These drive the comparison with
fake rows and a fake `/status`, so no database or router is needed.
"""

from __future__ import annotations

import http.client
import importlib.util
import os
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest

from core.management.commands.check_operations import ROUTER_RESTART_GRACE, stale_routers

NOW = datetime(2026, 10, 29, 12, 0, tzinfo=UTC)
PROMOTED_AT = 1_761_000_000

SERVE = Path(__file__).resolve().parents[1] / "valhalla" / "shared" / "serve.py"
_spec = importlib.util.spec_from_file_location("shared_serve", SERVE)
serve = importlib.util.module_from_spec(_spec)
sys.modules["shared_serve"] = serve
_spec.loader.exec_module(serve)


def deployment(tmp_path, variant: str = "standard"):
    build = tmp_path / variant / "20261027T080000Z"
    build.mkdir(parents=True)
    (build / "tiles.tar").write_bytes(b"")
    os.utime(build / "tiles.tar", (PROMOTED_AT, PROMOTED_AT))
    os.symlink("20261027T080000Z", tmp_path / variant / "current")
    return tmp_path


def row(variant: str = "standard", age: timedelta = timedelta(hours=2)):
    return SimpleNamespace(
        variant=variant,
        url=f"http://valhalla-{variant}:8002",
        build_id="20261027T080000Z",
        updated_at=NOW - age,
    )


def test_a_router_that_loaded_the_promoted_tiles_is_fine(tmp_path) -> None:
    tiles = deployment(tmp_path)
    assert stale_routers([row()], tiles, NOW, status=lambda url: PROMOTED_AT) == []


def test_a_router_still_on_the_old_tiles_is_reported(tmp_path) -> None:
    tiles = deployment(tmp_path)
    lines = stale_routers([row()], tiles, NOW, status=lambda url: PROMOTED_AT - 7 * 86400)
    assert len(lines) == 1
    assert "standard is not serving build 20261027T080000Z" in lines[0]
    assert "restart" in lines[0]


def test_inside_the_grace_after_a_swap_nothing_is_said(tmp_path) -> None:
    tiles = deployment(tmp_path)
    recent = row(age=ROUTER_RESTART_GRACE - timedelta(minutes=1))
    assert stale_routers([recent], tiles, NOW, status=lambda url: 1) == []


def test_a_router_that_does_not_answer_is_left_to_the_other_checks(tmp_path) -> None:
    tiles = deployment(tmp_path)
    assert stale_routers([row()], tiles, NOW, status=lambda url: None) == []


def test_tiles_this_container_cannot_see_are_skipped(tmp_path) -> None:
    asked = []
    lines = stale_routers([row("weekend")], tmp_path, NOW, status=asked.append)
    assert lines == [] and asked == [], "it asked a router it had nothing to compare with"


@pytest.mark.parametrize(
    "failure",
    [http.client.IncompleteRead(b'{"tileset_last'), http.client.BadStatusLine("garbled")],
)
def test_a_router_whose_status_answer_breaks_off_is_left_to_the_other_checks(
    monkeypatch, failure
) -> None:
    from core.management.commands import check_operations

    def urlopen(*_args, **_kwargs):
        raise failure

    monkeypatch.setattr(check_operations.urllib.request, "urlopen", urlopen)
    assert check_operations.router_tileset_modified("http://router:8002") is None


def test_a_packed_graph_is_compared_by_the_time_its_map_keeps(tmp_path) -> None:
    tiles = deployment(tmp_path)
    build = "20261027T080000Z"
    (tiles / "standard" / build / "tiles.tar").unlink()
    store = tiles / "shared" / build
    store.mkdir(parents=True)
    (store / "store.bin").write_bytes(b"")
    (store / "standard.map").write_bytes(
        serve.GraphMap(1, 2, PROMOTED_AT * 10**9, bytes(32), [(1, 1)], []).to_bytes("standard")
    )
    assert stale_routers([row()], tiles, NOW, status=lambda url: PROMOTED_AT) == []
    (late,) = stale_routers([row()], tiles, NOW, status=lambda url: PROMOTED_AT - 86400)
    assert "standard is not serving build" in late
