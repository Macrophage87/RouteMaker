"""New York state parkways closed to bicycles by the state parks' own rules.

OpenStreetMap leaves parts of them open: a stretch that isn't a motorway often carries no
`bicycle` tag. The rules are 9 NYCRR 415.5 (Long Island: "Pedestrians, horses, bicycles ...
are prohibited from using any parkway") and 397.3 (Niagara):
https://parks.ny.gov/documents/inside-our-agency/Rulemaking/OPRHPRegulations9NYCRRSubtitleI.pdf
The parkways are those listed in 9 NYCRR 384.8 and 397.3, by their OpenStreetMap names: the
Robert Moses State Parkway in Niagara is now the Niagara Scenic Parkway, and the South State
Parkway is mapped as South Parkway. Left open on purpose: Montauk Point State Parkway, which New
York's transportation department signs as State Bicycle Route 27
(https://dot.ny.gov/bicycle/maps), and the Lake Ontario State Parkway, whose region has no such
rule. Ramps stay open: few carry a parkway's name.
"""

from __future__ import annotations

from collections.abc import Collection, Iterable

from .facility import BICYCLE_ALLOWED

NO_BICYCLE = "state_parkway"

# Each region's parkways by name, and a box (west, south, east, north) around it: Brooklyn has
# an Ocean Parkway and a Bay Parkway of its own, open to bicycles.
PARKWAYS: tuple[tuple[tuple[float, float, float, float], frozenset[str]], ...] = (
    (
        (-73.78, 40.5, -71.8, 41.0),
        frozenset(
            {
                "Bay Parkway",
                "Bethpage State Parkway",
                "Heckscher State Parkway",
                "Loop Parkway",
                "Meadowbrook State Parkway",
                "Northern State Parkway",
                "Ocean Parkway",
                "Robert Moses Causeway",
                "Robert Moses State Parkway",
                "Sagtikos State Parkway",
                "Southern State Parkway",
                "Sunken Meadow State Parkway",
                "Wantagh State Parkway",
            }
        ),
    ),
    (
        (-79.1, 42.7, -78.8, 43.35),
        frozenset(
            {
                "Niagara Scenic Parkway",
                "Niagara Scenic Parkway Spur",
                "Robert Moses State Parkway",
                "South Parkway",
                "West River Parkway",
            }
        ),
    ),
)
# A motorway is closed already; a residential street of the same name is a town's, and a path
# beside a parkway (the Ocean Parkway Coastal Greenway) is for riding.
ROADS = frozenset({"trunk", "primary", "secondary", "tertiary", "unclassified"})


def closed_ways(ways: Iterable, reopened: Collection[int] = frozenset()) -> set[int]:
    """The ways the rules close, except one tagged as open to bicycles or in `reopened` (an
    owner's access override)."""
    found = set()
    for way in ways:
        tags = way.tags
        if (
            tags.get("highway") not in ROADS
            or tags.get("bicycle") in BICYCLE_ALLOWED
            or way.osm_id in reopened
            or not way.coordinates
        ):
            continue
        lon, lat = way.coordinates[0]
        if any(
            tags.get("name") in names and west <= lon <= east and south <= lat <= north
            for (west, south, east, north), names in PARKWAYS
        ):
            found.add(way.osm_id)
    return found
