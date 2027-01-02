"""How the planner traces its own routed legs (`core.routing.trace_leg`): the matches it asks the
router for, in turn. Free of Django, so tests/test_tile_build_trace_corners.py asks real tiles the
same way."""

from __future__ import annotations

# The map snap `trace_leg` falls back to looks this far from each point for an edge (audit
# round 3, S29): the leg's shape is the router's own, so it lies on the graph, and Valhalla's
# default 50 m only made each match slower. A snap refused at this radius is asked again at the
# default, except on a leg past `core.routing.CLOSE_SNAP_ONLY_M`. GPX matching
# (core.map_match, core.follow) keeps its own 50 m: a rider's track is not on the graph.
SNAP_RADIUS_M = 10
# The map snap matches every point of the leg's shape (Valhalla's meili
# `interpolation_distance`, 10 m by default, valhalla/*.json). Meili skips a point within that
# of the last one it matched and joins the matches by the shortest way, so where a street
# corner has a crosswalk node on each arm a few metres from the junction, the junction's own
# point was skipped and the corner was cut over the two crosswalks and the corner sidewalk:
# some 15 m of last-resort footway (LTS 4) drawn red at a quiet corner of the route (the
# owner, 2026-12-05, 10th St NE at Otis St NE: "There's still some random lts4 at
# intersections"). The shape is the router's own, so every point lies on the graph and none
# needs skipping. GPX matching (core.map_match, core.follow) keeps the default: a rider's
# track is not on the graph, and matching every noisy point there made it worse (#878).
INTERPOLATION_M = 0
# The matches `trace_leg` asks for, in turn: (shape_match, trace_options or None).
MATCHES: tuple[tuple[str, dict | None], ...] = (
    ("edge_walk", None),
    (
        "map_snap",
        {"search_radius": SNAP_RADIUS_M, "interpolation_distance": INTERPOLATION_M},
    ),
    ("map_snap", {"interpolation_distance": INTERPOLATION_M}),
)
