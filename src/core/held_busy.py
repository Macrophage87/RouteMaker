"""A heavy-traffic stretch a ride that holds LTS 4 still rides, said on the answer.

The r7 panel, 2026-12-11 (Trailmaxxing finding 1): Columbia to Ellicott City on Trailmaxxing
rode 451 m of a 40 mph LTS 4 road, entered by a red left turn, because every way round was
past the ride type's ceiling or refused by the router (`calm_search.limited` "ceiling"), and
nothing in the answer said so. Novice and Nervous flags such a stretch (`routing.novice_note`;
Stephen, 2026-12-11: "If there's no other way, it should be clearly flagged"); Stephen's call
on Trailmaxxing the same day kept its ceiling (measured from the target distance,
`presets.target_ceiling_m`), so the stretch is flagged there too.

`note` reads the answered route's real levels: the metres of LTS 4 and Avoid road ridden, the
longest run of it by the road's name, and why the search stopped, with the ceiling it was
held to, so the rider and a tester can see what decided it. A sidewalk ridden beside such a
road is not counted: it is drawn and said as a sidewalk, not as the road.
"""

from __future__ import annotations

from . import presets

# The ride types flagged: Trailmaxxing (Novice and Nervous has its own note and offer).
PRESETS = frozenset({"trailmaxxing"})
# Ridden LTS 4 and Avoid metres past which the route is flagged: "more than a short link (say
# 100 m)", the r7 panel's figure. Our default, unmeasured; a crossing of a busy road and a
# few metres at a trip's end are under it.
FLAG_MIN_M = 100.0
_HEAVY = ("4", "5")


def applies(preset_name: str | None) -> bool:
    return preset_name in PRESETS and preset_name in presets.PRESETS


def _heavy(cls) -> bool:
    return cls[0] in _HEAVY and not getattr(cls, "sidewalk", False)


def note(pieces: list, classes: list, calm_search: dict | None = None) -> dict | None:
    """What the answer says of the heavy-traffic road it rides, or None where it rides
    FLAG_MIN_M of it or less: `lts4_m` (LTS 4 and Avoid metres ridden, sidewalks left out),
    `busiest` (the longest run on one road: `name`, None where it has none, `metres`, `level`
    4 or 5, and `from` and `to`, [lon, lat], the middles of its first and last pieces),
    `limited` (why the calm search stopped, `calm_search.limited`; None where it ran out),
    `over_ceiling` (it stopped because the ways round were past the ceiling) and `ceiling_m`
    (that ceiling, metres; None with none)."""
    runs: list[list] = []  # [name, metres, worst, first piece, last piece]
    last = None
    total = 0.0
    for piece, cls in zip(pieces, classes, strict=False):
        if not _heavy(cls):
            last = None
            continue
        metres = max(float(piece.metres), 0.0)
        total += metres
        names = getattr(piece, "names", None) or ()
        name = names[0] if names else None
        if last is not None and last[0] == name:
            last[1] += metres
            last[2] = max(last[2], int(cls[0]))
            last[4] = piece
        else:
            last = [name, metres, int(cls[0]), piece, piece]
            runs.append(last)
    if total <= FLAG_MIN_M or not runs:
        return None
    name, metres, worst, first, final = max(runs, key=lambda run: run[1])
    limited = (calm_search or {}).get("limited")
    ceiling = (calm_search or {}).get("ceiling_m")
    return {
        "lts4_m": round(total, 1),
        "busiest": {
            "name": name,
            "metres": round(metres, 1),
            "level": worst,
            "from": [round(first.lon, 6), round(first.lat, 6)],
            "to": [round(final.lon, 6), round(final.lat, 6)],
        },
        "limited": limited,
        "over_ceiling": limited == "ceiling",
        "ceiling_m": round(float(ceiling), 1) if ceiling is not None else None,
    }
