"""A stretch on a mountain-bike trail, said as one on the ride types that are not Mountain Bike.

The r7 panel, 2026-12-11 (Gravel finding 2.3): Shady Grove to Riley's Lock on Gravel rode 4.1 mi
of the Muddy Branch Greenway Trail, natural surface, and all 11 of its cues read "low stress
(LTS 1), unpaved", the words a crushed-stone towpath gets. Stephen, the same day, asked
whether Gravel should ride it: "Level 1 and unrated singletrack tend to be essentially natural
surface trails in most places. Unlikely to be outside the range of a gravel bike." So Gravel
keeps riding the trails its graph opens (rated up to level 1 and unrated,
`routemaker.singletrack.OFFROAD_MAX_LEVEL`; level 2 and harder stay Mountain Bike's), priced
as the gravel path beside them is: no charge of its own (`fit_round.rules_for` prices rough
path only on the ride types that do not ride dirt on purpose). What changes is the word: a
stretch on such a trail says "natural-surface trail" where it said "unpaved", from the same
spans the ribbon draws (`routing.trail_level_spans`), on every ride type that can be on one
but Mountain Bike, whose rider chose them.
"""

from __future__ import annotations

from routemaker import describe

# The stretch's words, in the description's catalogs (`routemaker.lang_*`).
NATURAL_WORDS = "natural-surface trail"
# A stretch says so where at least half of it, or this much, is on such a trail: the floor
# the surface word itself has (`describe.PARTLY_UNPAVED_M`, a tenth of a mile).
MIN_M = describe.PARTLY_UNPAVED_M


def traced_m(leg_runs: list, pieces: list) -> float:
    """The route's length in the pieces' own measure, as `routing.trail_level_spans` adds it
    up: each traced piece's metres, an untraced leg its metres."""
    at = 0.0
    for run in leg_runs:
        if isinstance(run, tuple):
            at += sum(pieces[i].metres for i in range(run[0], run[1]))
        else:
            at += float(run or 0.0)
    return at


def say_natural(
    entries: list[dict] | None,
    spans: list[dict] | None,
    measured_m: float,
    total_m: float | None,
) -> list[dict] | None:
    """`entries` (a route description, `routing.describe_route`) with each stretch that rides
    a mountain-bike trail (`spans`: `routing.trail_level_spans`, any level, unrated too) for
    half its length or MIN_M saying NATURAL_WORDS in place of its surface word ("unpaved",
    "partly unpaved"), or after its traffic words where it had none, and flagged
    `natural_trail_m`. `measured_m` (`traced_m`) and `total_m` place the spans as the
    description places its stretches (scaled to the router's length)."""
    if not entries or not spans or measured_m <= 0:
        return entries
    from routemaker.lang import t

    scale = (total_m / measured_m) if total_m else 1.0
    words = t(NATURAL_WORDS)
    out = []
    for entry in entries:
        if entry.get("kind") == "stretch":
            start, end = float(entry["from_m"]), float(entry["to_m"])
            overlap = sum(
                max(0.0, min(end, s["to_m"] * scale) - max(start, s["from_m"] * scale))
                for s in spans
            )
            if overlap > 0 and (overlap >= MIN_M or overlap >= (end - start) / 2.0):
                entry = {**entry, "natural_trail_m": round(overlap)}
                surface = entry.get("surface")
                said = f", {t(surface)}." if surface else None
                for key in ("text", "text_lanes_hidden"):
                    text = entry.get(key)
                    if not isinstance(text, str) or not text.endswith("."):
                        continue
                    if said and text.endswith(said):
                        entry[key] = f"{text[: -len(said)]}, {words}."
                    else:
                        entry[key] = f"{text[:-1]}, {words}."
        out.append(entry)
    return out
