"""The streets commuters would ride, for what the map shows first zoomed out.

Stephen, 2027-01-02: "using LODES data, if everyone in a metro area were to bike to work using
calm routes, what's the most intersecting routes" ... "it does give a good idea of what should be
shown first in crowded" maps. Each metro worked out so has a file in `fixtures/commuter-streets/`
(its README says how it was made): the busiest connecting streets, drawn from zoom 10 or 11 as
the top popular corridors are (`bike_popular` 3, `show`), and the little-used lines left out
there (`stray_zoom`, `hide`). Being top corridors, the shown streets also draw from zoom 12 in a
city. Anywhere with no file keeps the map's other rules. Display only:
routing reads neither column.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from .major_corridors import MAJOR_CLASS

FIXTURE_DIR = Path(__file__).resolve().parents[2] / "fixtures" / "commuter-streets"


@dataclass(frozen=True)
class Streets:
    """OSM way ids. `show`: the first zoom that draws them. `leave_out`: the last that does not."""

    show: dict[int, frozenset[int]]
    leave_out: dict[int, frozenset[int]]


def load(directory: Path = FIXTURE_DIR) -> Streets:
    found = {name: set() for name in ("show_from_10", "show_from_11", "hide_to_10", "hide_to_11")}
    for path in sorted(directory.glob("*.json")):
        data = json.loads(path.read_text())
        if data.get("version") != 1:
            raise ValueError(f"{path}: version must be 1")
        seen: set[int] = set()
        for name, ways in found.items():
            ids = {int(way) for way in data[name]}
            if seen & ids:
                raise ValueError(f"{path}: {name}: way {min(seen & ids)} is in two lists")
            seen |= ids
            ways |= ids
    return Streets(
        show={zoom: frozenset(found[f"show_from_{zoom}"]) for zoom in (10, 11)},
        leave_out={zoom: frozenset(found[f"hide_to_{zoom}"]) for zoom in (10, 11)},
    )


def show(schema: str) -> int:
    """Put the shown streets in the top popular class. After `bike_network.mark_main`: counted as
    drawn there, a street beside a trail made the trail a side path (the Marvin Gaye Trail).
    Returns the rows raised."""
    from django.db import connection

    from .schema import BIKE_POPULAR_COLUMN, validate_schema_name

    validate_schema_name(schema)
    ways = sorted(frozenset().union(*load().show.values()))
    with connection.cursor() as cursor:
        cursor.execute(
            f"UPDATE {schema}.segment SET {BIKE_POPULAR_COLUMN} = %s "
            f"WHERE osm_way_id = ANY(%s::bigint[]) AND {BIKE_POPULAR_COLUMN} < %s",
            [MAJOR_CLASS, ways, MAJOR_CLASS],
        )
        return cursor.rowcount


def hide(cursor, schema: str, zoom: int) -> int:
    """Leave out at `zoom` and further out the little-used lines, and the shown streets that first
    draw one zoom nearer. A little-used line that the map names as a trail, or that is a top
    corridor, stays.
    `bike_network.mark_strays` calls it before it judges that zoom's stray bits."""
    from .schema import BIKE_POPULAR_COLUMN, STRAY_ZOOM_COLUMN, TRAIL_NAME_COLUMN

    streets = load()
    cursor.execute(
        f"UPDATE {schema}.segment SET {STRAY_ZOOM_COLUMN} = %(zoom)s "
        f"WHERE {STRAY_ZOOM_COLUMN} = 0 AND (osm_way_id = ANY(%(late)s::bigint[]) "
        f"OR (osm_way_id = ANY(%(quiet)s::bigint[]) AND {TRAIL_NAME_COLUMN} IS NULL "
        f"AND {BIKE_POPULAR_COLUMN} < {MAJOR_CLASS}))",
        {
            "zoom": zoom,
            "late": sorted(streets.show.get(zoom + 1, ())),
            "quiet": sorted(streets.leave_out.get(zoom, ())),
        },
    )
    return cursor.rowcount
