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
) -> list[dict] | None:
    """The whole answer to a search for such a spot, or None: the name search's, unchanged.
    `named` is the name search and `spot` finds the place typed after a comma."""
    from core import geocode

    corner = None
    try:
        ours = trail_places.mile_rows(q, near)
        if not ours and (at := trail_places.at_town(q)) is not None:
            ours = _at_town(at, named)
        if not ours and (corner := street_corners.asked(q, trail_places.whole_name)) is not None:
            if corner.place is not None and not _is_state(corner.place):
                near = spot(corner.place)
            ours = street_corners.rows(corner, near) if near is not None else []
    except geocode.Unavailable:
        return None
    if not ours:
        return None
    try:
        found = named(q)
    except geocode.Unavailable:
        return ours
    place = street_corners.named_place(q, corner, ours, found) if corner else None
    if place is None:
        return ours + found
    if not corner.sure:
        return found
    return [place, *ours, *(row for row in found if row is not place)]


def _at_town(at: trail_places.At, named: Callable[[str], list[dict]]) -> list[dict]:
    """...at a town, or a station, named just what was typed."""
    from core import geocode

    lead = geocode.plain_name(geocode.lead_name(at.town))
    town = next(
        (
            row
            for row in named(at.town)
            if geocode.named_town(row, at.town)
            or (row["osm_key"], row["osm_value"]) in geocode.STATIONS
            and geocode.plain_name(row["name"]) == lead
        ),
        None,
    )
    return trail_places.town_rows(at, town) if town is not None else []


def _is_state(place: str) -> bool:
    """Whether a state alone was typed after the comma, which is nowhere to look near."""
    from core import geocode

    states = geocode.STATE_NAMES
    return place != "dc" and place in {*states, *(name.casefold() for name in states.values())}
