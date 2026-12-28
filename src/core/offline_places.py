"""The bikeshare docks and transit stops of one square of the fallback maps, for a phone to keep
with the map (GET /api/offline/places; Stephen, 2026-12-28: "Why not keep bikeshare and transit
locations in there?").

Places only: never a count of bikes, a timetable or a closure, which a kept copy would have wrong.
The squares are the fallback maps' (`offline_packs.SQUARE_DEG`), and no rider's data is in the
question or the answer. A dock on two squares' shared edge is in one of them.

A part that cannot be read now is None, not a short list: a phone keeps what it is given, and would
keep the gap.

The docks are those of the systems open today (`micromobility.offered`). A phone's copy can outlive
that, by as long as the phone goes without asking again: one taken in the fall still has the docks
of a system closed for the winter.
"""

from __future__ import annotations

import re
from pathlib import Path

from . import gbfs, micromobility, offline_packs, presets, transit

# The answer is about the same for months; a day old is fresh enough. Our default.
KEEP_S = 24 * 3600
# With a part missing: asked again soon. Our default.
KEEP_PART_S = 60

RAIL, BUS, FERRY = "rail", "bus", "ferry"

_SQUARE = re.compile(r"(-?\d{1,3})_(-?\d{1,3})", re.ASCII)


def square_box(square: str) -> micromobility.Box:
    """The square's west, south, east and north. ValueError unless it is one as
    `offline_packs.square_id` writes it, on the globe."""
    found = _SQUARE.fullmatch(square)
    if found:
        x, y = int(found[1]), int(found[2])
        side = offline_packs.SQUARE_DEG
        box = (x * side, y * side, (x + 1) * side, (y + 1) * side)
        on_globe = -180 <= box[0] and box[2] <= 180 and -90 <= box[1] and box[3] <= 90
        if on_globe and offline_packs.square_id(x, y) == square:
            return box
    raise ValueError("square is an id as GET /api/offline/packs lists them: -309_155")


def _in(lon: float, lat: float, box: micromobility.Box) -> bool:
    west, south, east, north = box
    return west <= lon < east and south <= lat < north


def _at(lon: float, lat: float) -> tuple[float, float]:
    return round(lon, 5), round(lat, 5)


def docks(box: micromobility.Box) -> tuple[list[dict], list[list]] | None:
    """The systems with a dock in the square, and the docks; None where one that serves it cannot
    be read. A dock its system says is not on the street is left out."""
    systems: list[dict] = []
    rows: list[list] = []
    for operator in micromobility.OPERATORS:
        if not (
            operator.docked
            and micromobility.offered(operator)
            and micromobility.serves(operator, box)
        ):
            continue
        client = micromobility.client_for(operator)
        assert client is not None  # `offered` is of usable ones
        try:
            snapshot = client.snapshot()
        except gbfs.Unavailable:
            return None
        mine = []
        for station in snapshot.stations:
            status = (snapshot.status or {}).get(station.station_id)
            if _in(station.lon, station.lat, box) and (status is None or status.installed):
                spot = _at(station.lon, station.lat)
                mine.append([len(systems), station.station_id, station.name, *spot])
        if mine:
            systems.append(
                {
                    "id": operator.id,
                    "name": operator.name,
                    "ebikes": presets.BIKE_EBIKE in operator.bikes,
                    "classic": presets.BIKE_CLASSIC in operator.bikes,
                }
            )
            rows += mine
    return systems, rows


def stops(box: micromobility.Box, path: Path, day) -> tuple[list[str], list[list]] | None:
    """The transit systems with a stop in the square, and their stops, those the map draws
    (`transit.stops_in`: no Metro, whose stations the app has); None with no schedule."""
    try:
        schedule = transit.load(path, day)
    except transit.Unavailable:
        return None
    # Metro's typical timetable alone: the others' is missing or has run out.
    if all(system.id == transit.METRO_SYSTEM for system in schedule.systems):
        return None
    found, _ = transit.stops_in(schedule, box)
    systems: dict[str, int] = {}
    rows = []
    for stop in found:
        if _in(*stop.point, box):
            kind = BUS if stop.bus else FERRY if stop.ferry else RAIL
            at = systems.setdefault(stop.system, len(systems))
            rows.append([at, stop.name, *_at(*stop.point), kind, stop.bike])
    return list(systems), rows


def places(square: str, path: Path, day) -> dict:
    """What GET /api/offline/places answers. ValueError on a bad square."""
    box = square_box(square)
    held, called = docks(box), stops(box, path, day)
    return {
        "square": square,
        "systems": held[0] if held else [],
        "docks": held[1] if held else None,
        "stop_systems": called[0] if called else [],
        "stops": called[1] if called else None,
    }
