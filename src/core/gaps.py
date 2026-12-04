"""Gaps in the calm network around a spot, ranked by what fixing each would join, for the
connector's gaps_near (the advocacy toolkit; the owner, 2026-12-04: "Let's build it").

Reads the live `offline_way` table within the radius (`core.offline_network.corridor_ways`), the
junction raters' crossing levels at the busy nodes among them (`JunctionRater`), and finds the
gaps (`pipeline.gap_list`). Each gap gets the homes and jobs within half a mile of it from the
way nearest it (`setting_homes`, `setting_jobs`: the map's own counts, as the place panel shows
them). Map data only: nothing about a rider is read or kept.
"""

from __future__ import annotations

from pipeline import gap_list

from . import offline_network, segment_info

# The area read, around the spot (our default, unmeasured): two miles takes in a neighbourhood
# and its edges; five is the most, a read of tens of thousands of ways.
RADIUS_MI = 2.0
MAX_RADIUS_MI = 5.0
MAX_GAPS = 20


class Unavailable(RuntimeError):
    """The live network cannot be read (not built yet, or the read ran too long)."""


def _cross_stress(nodes: set[int]) -> dict[int, float]:
    from .models import JunctionRater

    rows = JunctionRater.objects.filter(node__in=nodes, cross_stress__isnull=False)
    return {row.node: row.cross_stress for row in rows.only("node", "cross_stress")}


def near(lon: float, lat: float, radius_mi: float = RADIUS_MI, limit: int = 10) -> dict:
    """The gaps within `radius_mi` of the spot, best first: {gaps, radius_mi, ways}."""
    radius_mi = max(0.25, min(float(radius_mi), MAX_RADIUS_MI))
    try:
        ways = offline_network.corridor_ways(
            [(lon, lat), (lon, lat)], width_m=radius_mi * gap_list.METRES_PER_MILE
        )
    except (offline_network.NotBuilt, offline_network.TooSlow) as failed:
        raise Unavailable("the map's network could not be read just now") from failed
    busy_nodes = {
        node for way in ways if way.level2 >= gap_list.BUSY_LEVEL2 for node in way.node_ids
    }
    found = gap_list.find(ways, _cross_stress(busy_nodes), limit=min(limit, MAX_GAPS))
    for gap in found:
        spot = gap["line"][len(gap["line"]) // 2]
        row = segment_info.nearest_row(spot[1], spot[0]) or {}
        gap["homes"] = row.get("setting_homes")
        gap["jobs"] = row.get("setting_jobs")
        gap["line"] = gap_list.line_points(gap["line"], 20)
        gap["words"] = gap_list.describe(gap)
    return {"gaps": found, "radius_mi": radius_mi, "ways": len(ways)}
