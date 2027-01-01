"""Which roads the re-rate agent asks about first.

The owner, 2026-12-27: "It looks like our reratings are needing over a thousand roads a day, we
should make a mechanism for triaging these roads."

A road's worth is how far its level is expected to move times its length up to `LENGTH_CAP_M`:
the nights' money goes first where the map would change most. No road is dropped: one that would
hardly move (a new count on a road already at LTS 4) waits behind the others.

The trained rating model says how far a street's level is from what raters would give its facts
of the day (`likely_misses`; the owner, 2026-12-31). On 4,133 roads re-rated on 2026-12-24 in
places it never learned from, the first tenth in its order held 90% of the moves of a level or
more, and in the order by what changed (`MOVES`) 51%. `MOVES` still orders what the model cannot
read: a path, a service road, or a road whose class is not known here.
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator, Mapping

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

    model = street_model.model()
    asked = [way for way, (highway, _) in streets.items() if model.reads(highway)]
    names, near = _same_roads(schema, asked, model.features.NEXT)
    # The map's tables hold no road class: the highest asked about of a name stands for them all.
    size = model.features.ROAD_CLASS
    classes: dict[str, str] = {}
    for way in sorted(asked, key=lambda way: size[streets[way][0].removesuffix("_link")]):
        if way in names:
            classes[names[way]] = streets[way][0]
    roads = street_model.Roads(set(classes))
    for way, name, row in _facts(schema, near):
        if row["map_class"] == "road" and name in classes:
            roads.add(way, _group(row, classes[name], name))
    out = {}
    for way, _, row in _facts(schema, dict.fromkeys(asked)):
        highway, level = streets[way]
        group = _group(row, highway, names.get(way))
        chances = model.chances(group, roads.others(way, group))
        out[way] = street_model.expected_miss(chances, level)
    return out


def _group(row: dict, highway: str, name: str | None) -> dict:
    from . import rating_export

    tags = {"highway": highway}
    if name:
        tags["name"] = name
    if row["road_speed_mph"] is not None:
        # The table holds a speed only where one is known: posted, not assumed.
        tags["maxspeed"] = f"{row['road_speed_mph']} mph"
    return rating_export.one_street(row, tags)


def _facts(schema: str, ways: Mapping[int, str | None]) -> Iterator[tuple[int, str | None, dict]]:
    """(way, its name in `ways`, its facts on the live map)."""
    from . import rating_export, segment_info

    have = segment_info.live_columns(schema)
    columns = ", ".join(c if c in have else f"NULL AS {c}" for c in rating_export.FACT_COLUMNS)
    ids = list(ways)
    with connection.cursor() as cursor:
        for start in range(0, len(ids), CHUNK):
            cursor.execute(
                f"SELECT DISTINCT ON (osm_way_id) osm_way_id, {columns}, "
                "ST_X(ST_StartPoint(geometry)) AS lon, ST_Y(ST_StartPoint(geometry)) AS lat, "
                f"ST_Length(geometry::geography) AS length_m FROM {schema}.segment "
                "WHERE osm_way_id = ANY(%s) "
                "ORDER BY osm_way_id, stress_tier DESC, stress_half DESC, ordinal",
                [ids[start : start + CHUNK]],
            )
            names = [column[0] for column in cursor.description]
            for values in cursor.fetchall():
                row = dict(zip(names, values, strict=True))
                yield row["osm_way_id"], ways[row["osm_way_id"]], row


def _same_roads(schema: str, asked: list[int], reach: float) -> tuple[dict, dict]:
    """{way: its road's name} for `asked`, and for every way of those names within `reach`."""
    with connection.cursor() as cursor:
        cursor.execute("SELECT to_regclass(%s)", [f"{schema}.offline_way"])
        if cursor.fetchone()[0] is None:
            return {}, {}
        cursor.execute(
            f"SELECT osm_way_id, name FROM {schema}.offline_way "
            "WHERE osm_way_id = ANY(%s) AND name <> ''",
            [asked],
        )
        names = dict(cursor.fetchall())
        cursor.execute(
            f"""WITH asked AS MATERIALIZED (
                    SELECT DISTINCT name, ST_X(ST_StartPoint(geometry)) AS x,
                           ST_Y(ST_StartPoint(geometry)) AS y
                    FROM {schema}.offline_way WHERE osm_way_id = ANY(%s) AND name <> '')
                SELECT DISTINCT o.osm_way_id, o.name
                FROM {schema}.offline_way o JOIN asked USING (name)
                WHERE abs(ST_X(ST_StartPoint(o.geometry)) - x)
                    + abs(ST_Y(ST_StartPoint(o.geometry)) - y) < %s""",
            [asked, reach],
        )
        return names, dict(cursor.fetchall())


def worth(changed: str, step: float | None, length_m: float, miss: float | None = None) -> float:
    """`miss`: the model's, where it can read the road. Our note alone being wrong moves nothing
    the model reads."""
    what = kinds(changed)
    move = expected_move(what, step) if miss is None or what == {"note"} else miss
    return move * min(length_m, LENGTH_CAP_M)
