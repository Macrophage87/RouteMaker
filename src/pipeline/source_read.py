"""The rebuild's readers of the clipped extract, in one pass (build-speed fix 10, 2026-12-10).

The rebuild read its extract about fifteen times (the build-speed audit's classification
lens): the ways, then every node through a Python callback for their locations, then once
each for the trail route relations, the scenic route relations, the street-running rails
(with a node index of its own), the stations' ways in, the platforms, and, at the facility
classes, the hiking and bicycle route relations. `read_source` reads all of them in one pass
(`extract.read_ways` with `extract.Riders`): one node index, built once, gives the ways
their coordinates and the rails their lines; osmium's tag filters let through to Python
only the nodes and ways a reader looks at.

Each reader is the class its own pass uses and finds the same things in the same order
(tests/test_shared_read.py compares every one against its own pass on a fixture).

Left on passes of their own: the restricted areas (`restricted_areas.restricted_areas`) and
the beaches need osmium's area assembly, and their areas would then be held from here to the
facility stage, several hundred megabytes through every stage between (their own pass builds
and drops them there); the agency signals need the reference data's bounds, which are loaded
after this read; the highest node id is osmium-tool's, in C++; the variant extracts are
writes; and the state boundaries are read from the merged extract, not this one
(`states.boundary_lines`).
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from routemaker.trailaccess import WayRoutes

from . import extract, hazard_layer, route_relations, scenic_layer, stage_timing, trail_routes
from . import station_links as station_ways
from .offline_places import OfflinePlace


@dataclass
class SourceRead:
    ways: list[extract.Way]
    # `trail_routes.read_routes`
    trail_routes: trail_routes.Routes
    # `scenic_layer.read_routes`
    scenic_routes: dict[int, set[str]]
    # `hazard_layer.read_rails`
    street_rails: list[tuple[int, list[tuple[float, float]]]]
    # `station_links.read_ways_in`
    station_ways_in: list[tuple[float, float]]
    # `station_links.read_platform_nodes`
    platform_nodes: set[int]
    # `station_links.read_docks`
    ferry_docks: list[tuple[float, float]]
    # `route_relations.read_routes`
    way_routes: dict[int, WayRoutes]


@stage_timing.step
def read_source(
    pbf: str | Path,
    button_nodes: set[int] | None = None,
    closed_gates: set[int] | None = None,
    places: list[OfflinePlace] | None = None,
    shared: bool = True,
) -> SourceRead:
    """`extract.read_ways(pbf, ...)` and the other readers above, in one pass; with
    `shared` False (REBUILD_SHARED_READ=0, the rollback), each on its own pass, as up to
    v0.36."""
    if not shared:
        return SourceRead(
            ways=extract.read_ways(
                pbf, button_nodes=button_nodes, closed_gates=closed_gates, places=places
            ),
            trail_routes=trail_routes.read_routes(pbf),
            scenic_routes=scenic_layer.read_routes(pbf),
            street_rails=hazard_layer.read_rails(pbf),
            station_ways_in=station_ways.read_ways_in(pbf),
            platform_nodes=station_ways.read_platform_nodes(pbf),
            ferry_docks=station_ways.read_docks(pbf),
            way_routes=route_relations.read_routes(pbf),
        )
    members = trail_routes.RouteMembers()
    scenic = scenic_layer.RouteRelations()
    relations = route_relations.RouteRelations()
    rails = hazard_layer.Rails()
    platforms = station_ways.Platforms()
    docks = station_ways.Docks()
    ways_in = station_ways.WaysIn()
    ways = extract.read_ways(
        pbf,
        button_nodes=button_nodes,
        closed_gates=closed_gates,
        places=places,
        riders=extract.Riders(
            handlers=(members, scenic, relations),
            way_keys=tuple(dict.fromkeys((*rails.KEYS, *platforms.KEYS, *docks.KEYS))),
            way_handlers=(rails, platforms, docks),
            node_keys=ways_in.KEYS,
            node_handlers=(ways_in,),
        ),
    )
    return SourceRead(
        ways=ways,
        trail_routes=trail_routes.routes_of(members),
        scenic_routes=scenic_layer.labels_of(scenic),
        street_rails=rails.lines,
        station_ways_in=ways_in.result(),
        platform_nodes=platforms.nodes,
        ferry_docks=docks.points,
        way_routes=route_relations.routes_of(relations),
    )
