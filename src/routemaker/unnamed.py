"""What a way with no name is called: "Unnamed Trail", "Unnamed Path" or "Unnamed Road".

Stephen, 2026-12-22: "If the trail is unnamed, then call it Unnamed Trail/Path/Road", of the
blue-blazed shortcuts at CREW Flint Pen Strand, which the map and the directions passed over: a
blaze is shown only on a trail's name. Made up when shown and never stored: a stored name chains
long trails, names climbs and goes out in the open data, so every "Unnamed Trail" would be one.

A Road is a way for motor traffic. A Trail is a natural-surface or mountain-bike path, a track or
a bridleway. A Path is any other. Read from the segment row, which keeps no highway tag: a
bridleway from its rule's words, and a track, which is not trail class, from the unpaved mark every
track without a surface has (`routemaker.stress.inferred_unpaved`). An unpaved service road has the
same mark, so a blazed one is a Trail too; an unblazed one is told by the router's `use`.
"""

from __future__ import annotations

UNNAMED_TRAIL = "Unnamed Trail"
UNNAMED_PATH = "Unnamed Path"
UNNAMED_ROAD = "Unnamed Road"
NAMES = (UNNAMED_TRAIL, UNNAMED_PATH, UNNAMED_ROAD)

# How `routemaker.stress.trail_rule` begins on a bridleway.
_BRIDLEWAY_RULE = "trail-class way (bridleway"
# Valhalla's `use` of a trail, and of the other ways that are no road.
_TRAIL_USES = frozenset({"track", "mountain_bike", "bridleway"})


class UnnamedName(str):
    """The name shown for a blazed way with none, and its `blaze`: two of one name but not one
    color are two trails (`routemaker.describe`)."""

    blaze: str

    def __new__(cls, name: str, blaze: str) -> UnnamedName:
        made = super().__new__(cls, name)
        made.blaze = blaze
        return made

    def __getnewargs__(self) -> tuple[str, str]:
        """Both of `__new__`'s arguments, so a copy or a pickle can be made."""
        return str(self), self.blaze


def name_key(name: str) -> str:
    """A name as two pieces of one street share it: lower case, with an `UnnamedName`'s blaze."""
    return f"{name.lower()} {name.blaze}" if isinstance(name, UnnamedName) else name.lower()


def unnamed_name(row: dict, use: str | None = None, path: bool = False) -> str:
    """The name for a segment row (`is_trail_class`, `mtb_only`, `is_unpaved`, `facility`,
    `stress_rule` and `trail_blaze`; a missing one is not known). `use` is the router's word for
    the way, where asked, and `path` whether that is a path's. A blazed way is read from its row
    alone, so the map, the directions and the road panel agree on it."""
    blazed = bool(row.get("trail_blaze"))
    if row.get("mtb_only") or str(row.get("stress_rule") or "").startswith(_BRIDLEWAY_RULE):
        return UNNAMED_TRAIL
    if use in _TRAIL_USES and not blazed:
        return UNNAMED_TRAIL
    off_road = row.get("is_trail_class") or row.get("facility") == "path" or (path and not blazed)
    if row.get("is_unpaved") is True and (off_road or blazed):
        return UNNAMED_TRAIL
    return UNNAMED_PATH if off_road else UNNAMED_ROAD


# `unnamed_name` of a blazed row in SQL, over the segment table as `s` (tests/test_unnamed.py
# holds the two equal).
UNNAMED_NAME_SQL = (
    f"CASE WHEN s.mtb_only OR s.is_unpaved IS TRUE "
    f"OR starts_with(s.stress_rule, '{_BRIDLEWAY_RULE}') THEN '{UNNAMED_TRAIL}' "
    f"WHEN s.is_trail_class OR s.facility = 'path' THEN '{UNNAMED_PATH}' "
    f"ELSE '{UNNAMED_ROAD}' END"
)
