"""The extract's ways into rail stations, its platforms and its ferry landings
(`routemaker.station_links`)."""

from __future__ import annotations

from pathlib import Path

import osmium

from routemaker import station_links

from . import node_index, stage_timing

# The nodes `WaysIn` reads: osmium's tag filter lets only these through on its own pass.
WAYS_IN_TAGS = (
    ("railway", "subway_entrance"),
    ("railway", "train_station_entrance"),
    ("railway", "station"),
    ("highway", "elevator"),
)


class WaysIn(osmium.SimpleHandler):
    """The stations, their entrances and the elevators, as points. Tests each node's own
    tags against `WAYS_IN_TAGS`, so a shared pass may hand it any node with a `railway` or
    `highway` tag (`extract.Riders.node_keys`) and it finds what the tag filter lets
    through and nothing else."""

    KEYS = ("railway", "highway")

    def __init__(self) -> None:
        super().__init__()
        self.entrances: list[tuple[float, float]] = []
        self.stations: list[tuple[float, float]] = []
        self.elevators: list[tuple[float, float]] = []

    def node(self, node) -> None:  # noqa: N802 - osmium's callback name
        if not any(node.tags.get(key) == value for key, value in WAYS_IN_TAGS):
            return
        if not node.location.valid():
            return
        tags = {tag.k: tag.v for tag in node.tags}
        point = (node.location.lon, node.location.lat)
        if station_links.is_station(tags):
            self.stations.append(point)
        elif station_links.is_way_in(tags):
            self.entrances.append(point)
        elif tags.get("highway") == "elevator":
            self.elevators.append(point)

    def result(self) -> list[tuple[float, float]]:
        return station_links.ways_in(self.entrances, self.stations, self.elevators)


class Platforms(osmium.SimpleHandler):
    """The node ids of every rail platform in service. Reads only `railway=platform` ways
    (`station_links.is_platform`), so a shared pass may hand it any way with a `railway`
    tag."""

    KEYS = ("railway",)

    def __init__(self) -> None:
        super().__init__()
        self.nodes: set[int] = set()

    def way(self, way) -> None:  # noqa: N802 - osmium's callback name
        if station_links.is_platform({tag.k: tag.v for tag in way.tags}):
            self.nodes.update(node.ref for node in way.nodes)


class Docks(osmium.SimpleHandler):
    """The ends of every ferry that takes bicycles (`station_links.takes_bikes`), as points.
    Reads only ways with a `route` tag."""

    KEYS = ("route",)

    def __init__(self) -> None:
        super().__init__()
        self.points: list[tuple[float, float]] = []

    def way(self, way) -> None:  # noqa: N802 - osmium's callback name
        if len(way.nodes) < 2 or not station_links.takes_bikes({t.k: t.v for t in way.tags}):
            return
        for node in (way.nodes[0], way.nodes[-1]):
            if node.location.valid():
                self.points.append((node.lon, node.lat))


@stage_timing.step
def read_docks(pbf: str | Path) -> list[tuple[float, float]]:
    """The ends of every ferry that takes bicycles, for `station_links.dock_links`."""
    handler = Docks()
    with node_index.beside(pbf) as idx:
        handler.apply_file(str(pbf), locations=True, idx=idx)
    return handler.points


@stage_timing.step
def read_ways_in(pbf: str | Path) -> list[tuple[float, float]]:
    """Every rail station's ways in from the extract (`station_links.ways_in`): only the
    nodes the tag filter lets through are read in Python, as `agency_signals` reads signals."""
    handler = WaysIn()
    processor = osmium.FileProcessor(str(pbf), osmium.osm.NODE).with_filter(
        osmium.filter.TagFilter(*WAYS_IN_TAGS)
    )
    for node in processor:
        handler.node(node)
    return handler.result()


@stage_timing.step
def read_platform_nodes(pbf: str | Path) -> set[int]:
    """The node ids of every rail platform in service (`station_links.is_platform`), for
    `station_links.platform_walks`."""
    handler = Platforms()
    processor = osmium.FileProcessor(str(pbf), osmium.osm.WAY).with_filter(
        osmium.filter.TagFilter(("railway", "platform"))
    )
    for way in processor:
        handler.way(way)
    return handler.nodes
