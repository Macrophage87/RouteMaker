"""Gaps in the calm network around a spot, ranked by what fixing each would join, for the
connector's gaps_near (the advocacy toolkit; the owner, 2026-12-04: "Let's build it").

Reads the live `offline_way` table within the radius (`core.offline_network.corridor_ways`), the
junction raters' readings in the area (`JunctionRater`: a calm crossing joins, a hard one
splits, even where only calm streets meet), and finds the gaps (`pipeline.gap_list`); each gap
carries its junction's readings (control, and each movement's level and wait). Each gap gets the
homes and jobs within half a mile of it from the way nearest it (`setting_homes`,
`setting_jobs`: the map's own counts, as the place panel shows them). Map data only: nothing
about a rider is read or kept.
"""

from __future__ import annotations

import math

from pipeline import gap_list

from . import offline_network, segment_info

# The area read, around the spot (our default, unmeasured): two miles takes in a neighbourhood
# and its edges; five is the most, a read of tens of thousands of ways.
RADIUS_MI = 2.0
MAX_RADIUS_MI = 5.0
MAX_GAPS = 20
# The most rated junction nodes read for one ask (our default, unmeasured: a five-mile box of
# the city holds tens of thousands).
MAX_JUNCTION_NODES = 100_000
JUNCTION_FIELDS = (
    "node",
    "junction",
    "control",
    "cross_stress",
    "cross_delay_s",
    "left_stress",
    "left_delay_s",
    "along_stress",
    "along_delay_s",
)


class Unavailable(RuntimeError):
    """The live network cannot be read (not built yet, or the read ran too long)."""


def _junctions(lon: float, lat: float, radius_mi: float) -> dict[int, dict]:
    """The raters' readings of every junction node in the area, by node."""
    from django.contrib.gis.geos import Polygon

    from .models import JunctionRater

    dlat = radius_mi / 69.0
    dlon = dlat / max(0.2, math.cos(math.radians(lat)))
    box = Polygon.from_bbox((lon - dlon, lat - dlat, lon + dlon, lat + dlat))
    box.srid = 4326
    from django.db import DatabaseError, connection, transaction

    query = JunctionRater.objects.filter(location__bboverlaps=box).values_list(*JUNCTION_FIELDS)
    try:
        # Plain tuples under the network read's own time cap (the release review: up to 100,000
        # model objects with no cap could hold a sync worker past its timeout).
        with transaction.atomic(), connection.cursor() as cursor:
            cursor.execute(
                "SELECT set_config('statement_timeout', %s, true)",
                [str(offline_network.TIMEOUT_MS)],
            )
            rows = list(query[:MAX_JUNCTION_NODES])
    except DatabaseError as error:
        if "statement timeout" in str(error) or "canceling statement" in str(error):
            raise Unavailable("the junction ratings could not be read just now") from error
        raise
    node = JUNCTION_FIELDS.index("node")
    return {row[node]: dict(zip(JUNCTION_FIELDS, row, strict=True)) for row in rows}


def _junction_words(rows: list[dict]) -> dict | None:
    """A gap's junction as the raters read it: its control and each movement's level and wait
    (the hardest of its nodes)."""
    if not rows:
        return None

    def most(field):
        values = [r[field] for r in rows if r.get(field) is not None]
        return max(values) if values else None

    out: dict = {"control": next((r["control"] for r in rows if r.get("control")), None)}
    for move in ("cross", "left", "along"):
        level, wait = most(f"{move}_stress"), most(f"{move}_delay_s")
        if level is not None:
            out[move] = {"level": level, "wait_s": None if wait is None else round(wait)}
    return out


def near(lon: float, lat: float, radius_mi: float = RADIUS_MI, limit: int = 10) -> dict:
    """The gaps within `radius_mi` of the spot, best first: {gaps, radius_mi, ways}."""
    radius_mi = max(0.25, min(float(radius_mi), MAX_RADIUS_MI))
    try:
        ways = offline_network.corridor_ways(
            [(lon, lat), (lon, lat)], width_m=radius_mi * gap_list.METRES_PER_MILE
        )
    except (offline_network.NotBuilt, offline_network.TooSlow) as failed:
        raise Unavailable("the map's network could not be read just now") from failed
    junctions = _junctions(lon, lat, radius_mi)
    cross = {n: j["cross_stress"] for n, j in junctions.items() if j["cross_stress"] is not None}
    junction_of = {n: j["junction"] for n, j in junctions.items()}
    found = gap_list.find(ways, cross, limit=min(limit, MAX_GAPS), junction_of=junction_of)
    for gap in found:
        spot = gap["line"][len(gap["line"]) // 2]
        row = segment_info.nearest_row(spot[1], spot[0]) or {}
        gap["homes"] = row.get("setting_homes")
        gap["jobs"] = row.get("setting_jobs")
        gap["line"] = gap_list.line_points(gap["line"], 20)
        # One junction a crossing (a divided road's nodes together); a link's two ends apart.
        groups = (
            [gap.get("nodes") or []] if gap["kind"] == "crossing" else [[n] for n in gap["nodes"]]
        )
        gap["junctions"] = [
            _junction_words([junctions[n] for n in group if n in junctions]) for group in groups
        ]
        gap["words"] = gap_list.describe(gap)
    return {"gaps": found, "radius_mi": radius_mi, "ways": len(ways)}
