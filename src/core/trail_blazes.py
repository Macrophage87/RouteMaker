"""A trail's blaze color in the directions.

Stephen, 2026-12-21: "Add colored blazes for directions".

The map draws a named trail's name in its blaze color (`segment.trail_blaze`,
`pipeline.trail_routes.way_blaze`; frontend/src/stressStyle.js BLAZE_LABEL). The directions name the
same trails, so a stretch whose street is such a trail carries the color too, as `blaze` (one of
`pipeline.schema.BLAZE_COLORS`), and Go's steps and Ride's turn card show it beside the name. The
words and the voice are unchanged. The color is the first piece's of the stretch that carries the
stretch's name; none where its pieces of that name record two colors. A stretch with none has no
`blaze` key, so a description built before the rebuild (no column) is as it was. A blazed way with
no name is "Unnamed Trail" there (`core.routing.unnamed_blazed_names`; Stephen, 2026-12-22).
"""

from __future__ import annotations

from pipeline.schema import BLAZE_COLORS
from routemaker.unnamed import UnnamedName


def ridden_spans(leg_runs: list, pieces: list, blazes: dict[int, str]) -> list[dict]:
    """The blazed trails the route rides, mountain-bike trail or not: [{from_m, to_m, blaze}] in
    whole metres, measured and joined as `routing.trail_level_spans`, for the band beside the
    route line (Stephen, 2026-12-24: "the blaze color as an underglow"). A color the map does
    not draw is left out."""
    if not blazes:
        return []
    spans: list[dict] = []
    at = 0.0
    for run in leg_runs:
        if not isinstance(run, tuple):
            at += float(run or 0.0)
            continue
        for index in range(run[0], run[1]):
            start, at = at, at + pieces[index].metres
            blaze = blazes.get(pieces[index].way_id)
            if blaze not in BLAZE_COLORS:
                continue
            last = spans[-1] if spans else None
            if last and last["blaze"] == blaze and abs(last["to_m"] - start) < 0.5:
                last["to_m"] = at
            else:
                spans.append({"from_m": start, "to_m": at, "blaze": blaze})
    return [
        {"from_m": round(s["from_m"]), "to_m": round(s["to_m"]), "blaze": s["blaze"]}
        for s in spans
        if round(s["to_m"]) > round(s["from_m"])
    ]


def piece_spans(
    leg_runs: list,
    pieces: list,
    names_of,
    blazes: dict[int, str],
) -> list[tuple[float, float, frozenset[str], str | None]]:
    """Each traced piece of a blazed way's run as (from_m, to_m, its names in lower case, its
    way's blaze or None), along the traced pieces as `routing.trail_level_spans` measures them;
    `names_of(piece)` the names the description gives it (`routing._piece_names`). Empty where no
    way of the route has a blaze."""
    if not blazes:
        return []
    spans = []
    at = 0.0
    for run in leg_runs:
        if not isinstance(run, tuple):
            at += float(run or 0.0)
            continue
        for index in range(run[0], run[1]):
            piece = pieces[index]
            start, at = at, at + piece.metres
            names = frozenset(str(n).strip().lower() for n in names_of(piece) if n)
            if names:
                spans.append((start, at, names, blazes.get(piece.way_id)))
    return spans


def stretch_blaze(
    start: float, end: float, street: str, spans: list, scale: float = 1.0
) -> str | None:
    """The blaze of the stretch [start, end) named `street`: the first piece's in it that carries
    the name, or None where it has none or its pieces of that name record two colors."""
    key = street.strip().lower()
    colors = [
        blaze
        for s_from, s_to, names, blaze in spans
        if key in names and s_to * scale > start + 0.5 and s_from * scale < end - 0.5
    ]
    if not colors or colors[0] is None:
        return None
    if len({c for c in colors if c is not None}) > 1:
        return None
    return colors[0] if colors[0] in BLAZE_COLORS else None


def say_blazes(
    entries: list[dict] | None,
    spans: list,
    measured_m: float,
    total_m: float | None,
) -> list[dict] | None:
    """`entries` (a route description, `routing.describe_route`) with each stretch whose shown
    name (its turn's `onto`, else its `street`) is a blazed trail given `blaze`.
    `measured_m` (`trail_words.traced_m`) and `total_m` place the pieces as
    the description places its stretches (scaled to the router's length)."""
    if not entries or not spans or measured_m <= 0:
        return entries
    scale = (total_m / measured_m) if total_m else 1.0
    out = []
    for entry in entries:
        # The name the directions show for the stretch: the turn's "onto" where it has one (Go's
        # steps, Ride's card), else its street; the chip is drawn after that name, so its color is
        # that name's.
        street = (entry.get("turn") or {}).get("onto") or entry.get("street")
        if entry.get("kind") == "stretch" and isinstance(street, str) and street.strip():
            # A made-up name carries its own color: the next trail may share the name in another.
            blaze = (
                street.blaze
                if isinstance(street, UnnamedName)
                else stretch_blaze(
                    float(entry["from_m"]), float(entry["to_m"]), street, spans, scale
                )
            )
            if blaze:
                entry = {**entry, "blaze": blaze}
        out.append(entry)
    return out
