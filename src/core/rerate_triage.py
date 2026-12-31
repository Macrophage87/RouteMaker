"""Which roads the re-rate agent asks about first.

The owner, 2026-12-27: "It looks like our reratings are needing over a thousand roads a day, we
should make a mechanism for triaging these roads."

A road's worth is how far its level is expected to move times its length up to `LENGTH_CAP_M`:
the nights' money goes first where the map would change most. No road is dropped: one that would
hardly move (a new count on a road already at LTS 4) waits behind the others.

The trained rating model says how far a street's level is from what raters would give its facts
of the day (`likely_misses`; the owner, 2026-12-31). On 4,133 roads re-rated on 2026-12-24 in
places it never learned from, the first tenth in its order held 70% of the moves of a level or
more, and in the order by what changed (`MOVES`) 51%. `MOVES` still orders what the model cannot
read: a path, a service road, or a road whose class is not known here.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping

from django.db import connection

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
CHUNK = 1000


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


def likely_misses(schema: str, streets: Mapping[int, tuple[str, float]]) -> dict[int, float]:
    """{way: how far the model expects a rater's level to be from the one the map has}, for
    `streets` ({way: (its class, its level)}), from the live map's facts. From the piece the
    rater is shown (the highest level, then the first)."""
    from routemaker import street_model

    from . import rating_export, segment_info

    model = street_model.model()
    ways = [way for way, (highway, _) in streets.items() if model.reads(highway)]
    have = segment_info.live_columns(schema)
    columns = ", ".join(c if c in have else f"NULL AS {c}" for c in rating_export.FACT_COLUMNS)
    out = {}
    with connection.cursor() as cursor:
        for start in range(0, len(ways), CHUNK):
            cursor.execute(
                f"SELECT DISTINCT ON (osm_way_id) osm_way_id, {columns}, "
                "ST_X(ST_StartPoint(geometry)) AS lon, ST_Y(ST_StartPoint(geometry)) AS lat, "
                f"ST_Length(geometry::geography) AS length_m FROM {schema}.segment "
                "WHERE osm_way_id = ANY(%s) "
                "ORDER BY osm_way_id, stress_tier DESC, stress_half DESC, ordinal",
                [ways[start : start + CHUNK]],
            )
            names = [column[0] for column in cursor.description]
            for values in cursor.fetchall():
                row = dict(zip(names, values, strict=True))
                highway, level = streets[row["osm_way_id"]]
                tags = {"highway": highway}
                if row["road_speed_mph"] is not None:
                    # The table holds a speed only where one is known: posted, not assumed.
                    tags["maxspeed"] = f"{row['road_speed_mph']} mph"
                chances = model.chances(rating_export.one_street(row, tags))
                out[row["osm_way_id"]] = street_model.expected_miss(chances, level)
    return out


def worth(changed: str, step: float | None, length_m: float, miss: float | None = None) -> float:
    """`miss`: the model's, where it can read the road. Our note alone being wrong moves nothing
    the model reads."""
    what = kinds(changed)
    move = expected_move(what, step) if miss is None or what == {"note"} else miss
    return move * min(length_m, LENGTH_CAP_M)
