"""The Census files box-rebuild.sh --census downloads for the road panel's Setting line.

    census_files.py AREAS     one line per file: "blocks URL" or "wac URL"

AREAS is the run's RM_COVERAGE_AREAS (comma-separated). Its states are
`pipeline.source.AREA_STATES` (the District counts as a state); for each, the 2020 TIGER/Line
blocks (`TABBLOCK20`) and the LEHD LODES jobs file (WAC, all jobs `S000`, job type `JT00`) for
the year `routemaker.setting` names (docs/SOURCES.md, "U.S. Census Bureau").
Standard library only, so it runs on the box's own Python.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from pipeline.chunks import STATE_FIPS  # noqa: E402 - needs the path above
from pipeline.source import AREA_STATES  # noqa: E402
from routemaker import setting  # noqa: E402

# The file names are `routemaker.setting`'s, which the rebuild looks for in REBUILD_CENSUS_DIR.
BLOCKS = "https://www2.census.gov/geo/tiger/TIGER{year}/TABBLOCK20/{name}"
WAC = "https://lehd.ces.census.gov/data/lodes/{version}/{st}/wac/{name}"


def states(areas: str) -> list[str]:
    names = [name.strip() for name in areas.split(",") if name.strip()]
    unknown = [name for name in names if name not in AREA_STATES]
    if unknown:
        raise SystemExit(f"census_files.py: no states known for {', '.join(unknown)}")
    return list(dict.fromkeys(state for name in names for state in AREA_STATES[name]))


def files(areas: str) -> list[tuple[str, str]]:
    version = setting.LODES_VERSION.replace(" ", "")
    out = []
    for state in states(areas):
        name = setting.blocks_file_name(STATE_FIPS[state])
        out.append(("blocks", BLOCKS.format(year=setting.BLOCKS_YEAR, name=name)))
        name = setting.wac_file_name(state)
        out.append(("wac", WAC.format(version=version, st=state.lower(), name=name)))
    return out


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("usage: census_files.py AREAS")
    for kind, url in files(sys.argv[1]):
        print(kind, url)
