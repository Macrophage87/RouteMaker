"""Which roads the re-rate agent asks about first.

The owner, 2026-12-27: "It looks like our reratings are needing over a thousand roads a day, we
should make a mechanism for triaging these roads."

A road's worth is how far its level is expected to move, for what changed on a road at that
level (`MOVES`), times its length up to `LENGTH_CAP_M`: the nights' money goes first where the
map would change most. Before, the longest road went first whatever had changed. No road is
dropped: one that would hardly move (a new count on a road already at LTS 4) waits behind the
others.
"""

from __future__ import annotations

from collections.abc import Iterable

# The mean size of a level's move, by what changed and the level the road had: LTS 1-1.5, 2-2.5,
# 3-3.5, 4 and up. Measured on the 28,205 ways re-rated on 2026-12-24
# (fixtures/overrides/2026-12-24-facts-changed-rerate.json). None: too few to say.
MOVES: dict[str, tuple[float | None, ...]] = {
    "count new": (0.75, 0.42, 0.29, 0.09),
    "count moved": (0.09, 0.56, 0.34, 0.13),
    "lanes moved": (0.28, 0.27, 0.24, 0.21),
    "lanes unmapped": (0.36, 0.12, 0.15, None),
    "speed new": (0.18, 0.17, 0.29, 0.10),
    "speed moved": (None, None, 0.36, 0.11),
    "class": (0.74, 0.27, 0.25, 0.09),
    "facility": (None, 0.71, 0.50, None),
    # Our default, unmeasured: the road's facts did not move, only our note was wrong.
    "note": (0.1, 0.1, 0.1, 0.1),
}
MOVE_UNKNOWN = 0.2  # our default, unmeasured
# A long rural way would outrank every city street (our default, unmeasured: a mile).
LENGTH_CAP_M = 1609.0


def kinds(changed: str) -> frozenset[str]:
    """What moved, from the queue's words (`rated_facts.changes`,
    `rated_facts_live.note_disagrees`)."""
    from .rated_facts_live import NOTE_DISAGREES

    facts, note, _ = changed.partition(NOTE_DISAGREES)
    found = {"note"} if note else set()
    for part in filter(None, (p.strip() for p in facts.split("; "))):
        if part.startswith("count "):
            found.add("count new" if part.startswith("count now") else "count moved")
        elif part.startswith("speed "):
            if "none read now" in part:
                found.add("speed lost")
            else:
                found.add("speed new" if part.startswith("speed now") else "speed moved")
        elif part.startswith("lanes each way"):
            found.add("lanes unmapped" if "unmapped" in part else "lanes moved")
        elif part.startswith("class "):
            found.add("class")
        elif part.startswith("bike facility"):
            found.add("facility")
        else:
            found.add("other")
    return frozenset(found)


def expected_move(what: Iterable[str], step: float | None) -> float:
    """How far the level is expected to move: the most any one of its changes would."""
    band = 1 if step is None else 0 if step < 2 else 1 if step < 3 else 2 if step < 4 else 3
    found = [MOVES.get(kind, (None,) * 4)[band] for kind in what]
    return max((MOVE_UNKNOWN if m is None else m for m in found), default=MOVE_UNKNOWN)


def worth(changed: str, step: float | None, length_m: float) -> float:
    return expected_move(kinds(changed), step) * min(length_m, LENGTH_CAP_M)
