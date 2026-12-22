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

BLOCKS = (
    "https://www2.census.gov/geo/tiger/TIGER{year}/TABBLOCK20/tl_{year}_{fips:02d}_tabblock20.zip"
)
WAC = "https://lehd.ces.census.gov/data/lodes/{version}/{st}/wac/{st}_wac_S000_JT00_{year}.csv.gz"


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
        out.append(("blocks", BLOCKS.format(year=setting.BLOCKS_YEAR, fips=STATE_FIPS[state])))
        st = state.lower()
        out.append(("wac", WAC.format(version=version, st=st, year=setting.LODES_YEAR)))
    return out


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("usage: census_files.py AREAS")
    for kind, url in files(sys.argv[1]):
        print(kind, url)
