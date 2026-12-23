"""The timezone database fetched before a rebuild (`pipeline.tiles.TIMEZONE_CACHE`).

`valhalla_build_timezones` downloads about 100 MB from GitHub at BUILD_TILES, hours into a
rebuild. A cloud box fetches it first (`python -m pipeline.tiles fetch-timezones`), so a
GitHub outage fails in minute one, and then every graph copies that file.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from rebuild_fixtures import FakeBinaries, write_sqlite_database
from test_pipeline_end_to_end import (  # noqa: F401 - fixtures
    NOT_SWAPPED,
    run_pipeline,
    states,
    workspace,
)

from pipeline import tiles
from pipeline.variants import Variant

pytestmark = pytest.mark.django_db(transaction=True)


def test_a_fetched_timezone_database_is_copied_and_nothing_downloads_it(
    workspace,  # noqa: F811
    states,  # noqa: F811
) -> None:
    source, root = workspace
    fetched = root / "work" / tiles.TIMEZONE_CACHE
    write_sqlite_database(fetched, tiles.TIMEZONE_TABLE)
    binaries = FakeBinaries()

    run_pipeline(source, root, binaries=binaries, skip=NOT_SWAPPED)

    assert not [c for c in binaries.calls if c[0] == "sh"], "no download at BUILD_TILES"
    copies = [c for c in binaries.calls if c[0] == "cp" and c[1] == str(fetched)]
    assert len(copies) == len(Variant), "every graph copies the fetched file"
    assert all(Path(c[2]).name == "tz_world.sqlite" for c in copies)
