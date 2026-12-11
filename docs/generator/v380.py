"""v0.38.0: the r6 fixes from the residual panel of 2026-12-11 (reports/route-fitness-2026-12-10/r5-panel).
Group E: unpaved path priced for rides planned at speed or minding their surface (`core.fit_round`), Road Bike's
unmapped surface said, Novice's short runs along a busy road walked, its junction trade weighed, and a rating read
at another node of its junction not taken for the turn made (`core.novice_walks`, `routemaker.intersections`)."""

import common

FIXES = {
    "ride-types": [
        # R5 panel cross-cutting 5 (`core.fit_round`, UNPAVED_PATH_KMH, UNPAVED_PATH_FACTOR).
        ("""or harder, a rough unpaved path (dirt, grass and the like) counts as about LTS 2.5; where a route rides 0.25 mi
[400 m] or more of it, the route is planned once more without it and the better kept. The 0.2 mi, 0.25 mi and LTS 2.5
are our defaults, not measured.</p>""",
         """or harder, a rough unpaved path (dirt, grass and the like) counts as about LTS 2.5; where a route rides 0.25 mi
[400 m] or more of it, the route is planned once more without it and the better kept. The 0.2 mi, 0.25 mi and LTS 2.5
are our defaults, not measured. A ride planned faster than 12.4 mph [20 km/h] (E-bike, Tandem, or your own speed
set above it) or on a bike that minds its surface (Fast, Cargo Bike, Tandem, Bikeshare, or All paved on) also counts
each stretch of unpaved path the map knows of, gravel included, as twice its length, and plans once more without it
from 0.25 mi [400 m]. The 12.4 mph is the router's own pace for a gravel bike; the twice is our default, not
measured.</p>""", 1),
        # R5 panel Road Bike 6 (`fit_round.say_unmapped`).
        ("""always available): where a route rides 0.25 mi [400 m] or more of it, the route is planned once more without it and
the better of the two kept.""",
         """always available): where a route rides 0.25 mi [400 m] or more of it, the route is planned once more without it and
the better of the two kept. Where the route still rides such a road of unknown surface, its directions say "surface
not mapped".""", 1),
        # R5 panel Novice 2 and 3 (`novice_walks.ALONG_MIN_M`, `novice_walks.junctions_worth`).
        ("""a way round that stretch and takes it where it rides at least a block less of such road and is no worse otherwise;
where there is none, a road with no sidewalk is still ridden.""",
         """a way round that stretch and takes it where it rides at least a block less of such road and is no worse otherwise;
a busier crossing on the way round counts against the busy road it takes off, at twice that road's weight, and only a
very high stress or Avoid-rated junction rules it out. A stretch ridden along the busy road itself counts from about
80 ft [25 m]; a shorter one, or one that only crosses the road, is a crossing. The 80 ft is our default, not measured.
Where there is no way round, a road with no sidewalk is still ridden.""", 1),
    ],
}


def apply(name: str, html: str) -> str:
    if common.RELEASE < (0, 38, 0):
        return html
    for old, new, n in FIXES.get(name, []):
        assert html.count(old) == n, (name, old[:60], html.count(old))
        html = html.replace(old, new)
    return html
