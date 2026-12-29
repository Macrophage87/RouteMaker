"""The place search's rows from the map's own roads and trails, ahead of the name search's: a
crossing (`core.street_corners`), a trail's mile and a trail at a town (`core.trail_places`).
"""

from __future__ import annotations

from collections.abc import Callable

from core import street_corners, trail_places

Point = tuple[float, float]  # lon, lat


def answer(
    q: str,
    near: Point | None,
    *,
    named: Callable[[str], list[dict]],
    spot: Callable[[str], Point | None],
) -> list[dict]:
    """The rows of a search for a name: such a spot's, where one was asked for, then the name
    search's. `named` is the name search and `spot` finds the place typed after a comma."""
    from core import geocode

    ours = trail_places.mile_rows(q, near) or _at_town(q, named)
    corner = None if ours else street_corners.asked(q, trail_places.whole_name)
    if corner is not None and corner.looks < 2:
        # "Busboys and Poets": the roads are read only where no place is named so.
        found = named(q)
        if street_corners.named_place(q, corner, found, []):
            return found
        return _crossings(corner, near, spot) + found
    if corner is not None:
        ours = _crossings(corner, near, spot)
    try:
        found = named(q)
    except geocode.Unavailable:
        if not ours:
            raise
        return ours
    place = street_corners.named_place(q, corner, found, ours) if corner and ours else None
    if place is None:
        return ours + found
    return [place, *ours, *(row for row in found if row is not place)]


def _crossings(
    corner: street_corners.Corner, near: Point | None, spot: Callable[[str], Point | None]
) -> list[dict]:
    """...near the place typed after a comma, or the search's point where it is not one."""
    if corner.place is not None:
        near = spot(corner.place) or near
    return street_corners.rows(corner, near) if near is not None else []


def _at_town(q: str, named: Callable[[str], list[dict]]) -> list[dict]:
    """A trail at a town, a station or a place named just what was typed. A street so named is a
    crossing's."""
    from core.geocode import lead_name, plain_name

    at = trail_places.at_town(q)
    if at is None:
        return []
    place = plain_name(lead_name(at.town))
    # The name search has a town before anything else of its name.
    for row in named(at.town):
        if row["osm_key"] != "highway" and plain_name(row["name"]) == place:
            return trail_places.town_rows(at, row)
    return []
