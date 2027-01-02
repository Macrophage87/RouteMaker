"""The areas a way lies inside that change how the stress map draws it, and how
a bicycle may route through it.

Five kinds, read from the same source extract as the ways with pyosmium's
area assembly (multipolygon relations and closed ways alike):

- `military` - `landuse=military` or `military=*`. The owner, 2026-09-29:
  "Don't show roads that most typical people can't ride on, such as within
  military bases, or the pentagon" (OWNER-DECISIONS 88). Many roads inside a
  base carry no access tag of their own (the Pentagon's Connector Road and
  North Rotary Road are plain `tertiary`); the Pentagon itself is
  `landuse=military` + `military=base` (way 916068128). Its roads - not its
  trail-class ways - are left off the map. And closed to bicycles, on every
  graph (`military_closures`, `rm:no_bicycle=military`): the owner reported a
  route through Joint Base Anacostia-Bolling on 2026-10-05, down the base's
  riverside roads and walkways, which carry no access tag of their own. Under
  the standing rule "err closed on bike access" (OWNER-DECISIONS 330), narrowed
  by 437, every road and path inside a military area is closed but a way an
  owner's override reopens, a numbered public route (`ref` US/I/MD/VA/SR/CR/DC
  n, with no access tag against it: US 1 through Fort Belvoir, MD 198 at Fort
  Meade), a way signed for bicycles (`bicycle=designated`) and, in the Pentagon
  reservation (`PUBLIC_EDGE_AREAS`), its listed streets and walkways (437.5).
  A way's own `access=yes` or `bicycle=yes` no longer opens it (437.1-437.3).
  Every way is listed in the rebuild's `military-closures.csv`. The building
  itself (`military=office`) is closed as any base is.
- `secured` - a secured federal compound that is not tagged military: one the
  curated `SECURED_AREAS` list names by its OSM id (the Secret Service's James J.
  Rowley Training Center, `office=government` and nothing else), or a government
  area (`landuse=government`, `office=government` or `government=*`, not a
  building) whose own `access` keeps the public out. The owner, 2026-10-06: "a
  secure secret service compound is also showing trails". Under the same rule
  "err closed on bike access" (OWNER-DECISIONS 330) its roads and paths are closed
  exactly as a military area's (`secured_closures`, `rm:no_bicycle=secured`), with
  the same exceptions: an owner's override, a numbered public road, a way signed
  for bicycles. A prison (`amenity=prison`, not a building or a museum) closes by the same
  rule with one more exception, a named public street through its land (`prison_street`).
  Listed in the rebuild's `secured-closures.csv`. A way inside both
  kinds is the military rule's. A public campus (NIH's visitor-screened Bethesda
  campus aside, see `SECURED_AREAS`) is not caught: an `access=private` alone on a
  commercial or residential area (a gated subdivision, an office park) is no
  government area.
- `cemetery` - `landuse=cemetery` or `amenity=grave_yard`. The owner: "There's
  a lot of cemetary roads, such as arlington national cemetary. We shouldn't
  have these roads on here, even if some of them can be technically ridden. I
  don't want to encourage a cemetary cut through as it's disrespectful." (98).
  Every road and path inside one is left off the map, and routed only to or
  from a point inside it (destination-only, through `rm:cemetery`); a trail
  signed for bicycles (`bicycle=designated`) keeps its place, and so does a
  public road the outline takes in (a numbered road, or a residential-to-trunk
  street no access key restricts; hunt A3, 2026-11-08), judged by the area and the
  class, never the street's name (the owner, 2026-11-08: "Some are named, focus
  more on the area than street names. When in doubt leave it open.").
- `parking` - `amenity=parking`, or `parking=surface` or `multi-storey`. The
  owner: "Also, no need to stripe through all the parking lots." (99). The
  unnamed service roads, footways and paths inside a lot are left off the map;
  routing is unchanged, since a lot can be a fair connector.

- `works` - `landuse=quarry`, `landfill` or `industrial`, or `aeroway=aerodrome`: a
  working site. The owner, 2026-10-12: "A marked climb appears to be a quarry, which isn't
  likely open to the public. Ensure only public roads open to bikes are marked." (the
  Travilah quarry's haul roads, nine `highway=track` ways with no other tag, carried a Cat
  4 climb). Under "err closed on bike access" (OWNER-DECISIONS 330) its ways are closed to
  bicycles on every graph (`works_closures`, `rm:no_bicycle=works`) and left off the map,
  unless the way's own tags open it (`bicycle=yes|designated|permissive`, or with no
  bicycle tag `access=yes|permissive` or a cycleway; `works_open_tags`), it is a numbered
  public road, or an owner's override reopens it. An industrial area holds public streets
  as well as its own drives (an industrial park's roads, a business district's streets and
  sidewalks), so there only its service roads, tracks, unnamed ways of an unclear class
  and untagged walkways close; a public-class street (`WORKS_PUBLIC_HIGHWAY`), a sidewalk
  or a walkway tagged public (`works_walkway_open`), or another named street, stays open
  and is listed. An airport is read as an industrial area (2026-10-23: its airside service
  roads were drawn and routed across National Airport's airfield). Listed in the rebuild's
  `works-closures.csv`.
- `golf` - `leisure=golf_course`. The owner, 2026-10-21, of Woodmont Country Club,
  Rockville: "Still showing some bike paths on private property. These are golf
  courses." A course's cart paths are mapped as plain `highway=path`, `service` or
  `track`, often with no access tag, so the tag rule for a private golf-cart path
  (OWNER-DECISIONS 278, 290) missed them. Under "err closed on bike access" (330)
  every cart path, walkway and drive inside a course closes on every graph
  (`golf_closures`, `rm:no_bicycle=golf`) and leaves the map, as does a way tagged
  as a cart path (`golf=cartpath|path`, `golf_cart=*`) outside a mapped course. A
  public street through a course and its sidewalks stay open, as does a way its own
  tags open to bicycles, a bicycle route, a named trail, a numbered road and what an
  owner's override reopens. Listed in the rebuild's `golf-closures.csv`.
- `park` - `leisure=park` or `nature_reserve`, `boundary=national_park` or
  `protected_area`, or an operator that is the National Park Service. An
  untagged `highway=path` inside one is closed to bicycles, and kept outside
  (OWNER-DECISIONS 291(1); `routemaker.trailaccess`). It is also the public land
  that keeps a farm track open (`track_closures`, below).
- `nps` - a park area that is a unit of the National Park System (`nps_unit`:
  `boundary=national_park` or `protected_area` with an `operator` or `owner` naming the
  National Park Service). This is federal law, not a choice of ours: 36 CFR 4.30 lets a
  bicycle use a park's roads and parking areas open to the public's cars, and elsewhere
  only a route designated for bicycles. So every unpaved way, and every path, track or
  bridleway with no surface, mostly inside one (or leading into one, an end inside, with at
  least NPS_INSIDE_MIN_M inside) closes on every graph (`nps_closures`,
  `rm:no_bicycle=nps_unpaved`) and leaves the map, unless its own tags designate it for
  bicycles (a road `bicycle=designated`; a trail `bicycle=yes|designated|permissive`, or a
  cycleway), it is in a bicycle route relation, the park's own rule designates it
  (`NPS_PARK_RULES`), an owner's override reopens it, or it is an unpaved road open to the
  public's cars (4.30(a); the NPS National Capital Region's road data first,
  `pipeline.nps_roads`, then the OSM tags) in a park whose own rule does not close those too
  (Shenandoah's does). A way with a hard
  surface, whatever its class, and a footway with no surface are never judged. Listed in
  the rebuild's `nps-closures.csv`.

- Federal wilderness, read from the committed `core/geodata/wilderness.geojson` and not from
  OSM (`wilderness_areas`): federal law bars bicycles in it, so every trail and track mostly
  inside one closes on every graph (`wilderness_closures`, `rm:no_bicycle=wilderness`),
  whatever its own bicycle tag says, unless an owner's override or the park's own designation
  opens it. Listed in the rebuild's `wilderness-closures.csv`.

And one rule by class, not by area: a `highway=track` - OSM's farm or forest road - with
no tag that opens it. The owner, 2026-10-21, of rural Montgomery County around Dickerson
and Barnesville: "there's some track roads on the rural part that are likely private roads
that we can't legally use". Under "err closed on bike access" (OWNER-DECISIONS 330) such a
track closes on every graph (`track_closures`, `rm:no_bicycle=track`) and leaves the map,
unless its own tags open it, it lies mostly inside a park or protected area, it carries a
name or a public route number (a public dirt road, or a trail), or it is in a bicycle or
hiking route relation; an owner's override reopens one. A track whose own `access`,
`vehicle` or `bicycle` already closes it is the tag rules' and is not judged here. Listed
in the rebuild's `track-closures.csv`.

And one by tags: a `highway=path` mapped for ATVs and off-road motorcycles (`atv` and
`motorcycle` yes or designated) with no bicycle tag that opens it. Nearly all are in southern
West Virginia, almost certainly the Hatfield-McCoy trails, which list mountain biking among
their uses. Riding is legal, but they are shared with off-road vehicles, so by the owner's
choice (2026-12-24) only the Mountain Bike ride type rides them, with a warning: closed on
every other graph (`atv_closures`, `rm:no_bicycle=atv`; `pipeline.trail_closures.MTB_ONLY`),
unless its own bicycle tag opens it or it is in a bicycle route relation; an owner's override
reopens one. Listed in the rebuild's `atv-closures.csv`.

A way is inside when at least INSIDE_FRACTION of its vertices fall in one of
the kind's areas, outside that area's holes (an island mapped inside a hole is
inside again; `_in_area`); for the military, cemetery and later rules, at least
INSIDE_FRACTION of its length (`_Shapes`, OWNER-DECISIONS 437; the cemetery rule
since hunt A3, 2026-11-08). So a road or a trail that only
borders an area - the Mount Vernon Trail by Arlington National Cemetery and
the Pentagon, a street past a parking lot - is not inside it.
"""

from __future__ import annotations

import json
import logging
import math
import re
from collections import Counter, defaultdict
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import Path

import osmium

from routemaker.classes import TRAIL_CLASS_HIGHWAY
from routemaker.facility import ACCESS_CLOSES, NO_PUBLIC_ACCESS, _length_m
from routemaker.state_law import US_STATE_CODES

from . import node_index
from .placed import near

logger = logging.getLogger(__name__)

Ring = list[tuple[float, float]]
# (bbox, outer rings, inner rings)
Area = tuple[tuple[float, float, float, float], list[Ring], list[Ring]]

MILITARY, CEMETERY, PARKING, PARK = "military", "cemetery", "parking", "park"
SECURED = "secured"
WORKS = "works"
GOLF = "golf"
CAMPUS = "campus"
KINDS = (MILITARY, SECURED, CEMETERY, PARKING, PARK, WORKS, GOLF, CAMPUS)
# The grounds whose own service roads are no cut-through (`campus_ways`): a school's (the
# owner, 2026-11-26) and a hospital's ("it's possible that some hospitals too might have
# that cut through issue too", the same day), then a fire or police station's, a place of
# worship's and a filling station's ("Yes, avoid these cut throughs, but again destination
# only. People obviously go to these places."). Not a university's or a college's, whose
# roads are often the public way across a neighbourhood, nor landuse areas (a residential
# or commercial area takes in public streets and alleys).
CAMPUS_AMENITY = frozenset(
    {"school", "hospital", "fire_station", "police", "place_of_worship", "fuel"}
)

# Land uses that are a working site no one may wander into (owner report 2026-10-12):
# every way inside a quarry or a landfill, and an industrial area's own drives, close.
WORKS_LANDUSE = frozenset({"quarry", "landfill", "industrial"})
# An airport is a working site of the industrial kind (the owner, 2026-10-23, of the lines on
# National Airport's airfield: "there's some airport runways shown" ... "or some service roads
# for it"): its airside service roads and tracks close; its public streets and trails stay open.
WORKS_AEROWAY = frozenset({"aerodrome"})
# The working sites whose every way closes, a named one included; in the others
# (industrial) a named street that is not a service road or a track stays open.
WORKS_ALL_WAYS = frozenset({"quarry", "landfill"})

# The share of a way's vertices that must fall inside for it to count as inside.
INSIDE_FRACTION = 0.5

# `military` values that are no area a road may lie in.
NOT_A_MILITARY_AREA = frozenset({"no"})
PARKING_VALUES = frozenset({"surface", "multi-storey"})
PARK_LEISURE = frozenset({"park", "nature_reserve"})
PARK_BOUNDARY = frozenset({"national_park", "protected_area"})

# The grid cell the areas are indexed by, in degrees (about 1.1 km).
CELL = 0.01


def area_kind(tags, osm: str = "") -> str | None:
    """The kind of area a closed way or a multipolygon is, or None. `osm` is its OSM
    id (`w123` or `r123`), for the curated secured compounds (`SECURED_AREAS`)."""
    if tags.get("landuse") == "military" or (
        tags.get("military") is not None and tags.get("military") not in NOT_A_MILITARY_AREA
    ):
        return MILITARY
    if is_secured_area(tags, osm):
        return SECURED
    if tags.get("landuse") == "cemetery" or tags.get("amenity") == "grave_yard":
        return CEMETERY
    if tags.get("amenity") == "parking" or tags.get("parking") in PARKING_VALUES:
        return PARKING
    # Before the parks: a public course a park agency runs (`operator=National Park
    # Service`, East Potomac) is still a golf course, its cart paths no trail.
    if tags.get("leisure") == "golf_course":
        return GOLF
    if (
        tags.get("leisure") in PARK_LEISURE
        or tags.get("boundary") in PARK_BOUNDARY
        or (tags.get("operator") or "").startswith("National Park Service")
    ):
        return PARK
    if tags.get("landuse") in WORKS_LANDUSE or tags.get("aeroway") in WORKS_AEROWAY:
        return WORKS
    # Last: these amenities were no kind before (2026-11-26), so an area that is also a
    # park or a works site keeps that stricter rule.
    if tags.get("amenity") in CAMPUS_AMENITY:
        return CAMPUS
    return None


def is_military_area(tags) -> bool:
    return area_kind(tags) == MILITARY


# --- Secured federal compounds (owner report 2026-10-06; OWNER-DECISIONS 330) --

# Secured federal compounds OSM does not tag military, nor with an access tag of their
# own, by the area's OSM id (the 2026-10-03 extract; reports/SECURE-AREAS.md lists what
# each closes), with the name the rebuild files them under (stable if OSM renames
# one). Each is fenced, with guarded gates and no public way through.
#
# Keep this list short (OWNER-DECISIONS 446c, the owner: "There's a lot of secure
# buildings in the area. It's the ones that people might think have open pathways
# that we should worry about."): only a campus whose internal roads and paths would
# look open and routable on the map belongs here. A secure building, or a site with
# no inviting internal network, does not (446b: the Social Security Administration's
# Woodlawn campus and the wider White Oak Federal Research Center are not listed).
# A prison mapped `amenity=prison` closes by rule (`prison_area`) and is listed here only
# where its outline is not tagged so. Other government land (`landuse=government` with no
# `access` tag) has no rule: it is as often open grounds as a fence, so a campus that belongs
# here is listed by hand.
SECURED_AREAS = {
    # The owner, 2026-10-06: "a secure secret service compound is also showing
    # trails". The Secret Service's training centre off Powder Mill Rd, Beltsville/
    # Laurel: `office=government` and a name, nothing else (its fence is way
    # 140266648, mapped separately).
    "w437408534": "James J. Rowley Training Center",
    # NIH's main campus, Bethesda: a perimeter fence, every visitor screened at the
    # gate. `amenity=research_institute` only. The Bethesda Trolley Trail through it
    # is `bicycle=designated` and stays open. The outline runs to the curb, so the
    # side path along Rockville Pike lies inside it: its designated pieces stay open
    # and the bicycle=yes crossings between them stay open as links (`WHY_LINK`).
    "w42921793": "National Institutes of Health, Bethesda",
    # NIH's animal centre near Poolesville (`barrier=fence` on the outline itself).
    "w1328156254": "National Institutes of Health Animal Center",
    # The FDA's White Oak campus, Silver Spring: fenced, guarded gates;
    # `landuse=commercial` only. Not the wider Federal Research Center outline
    # (r13305997) round it.
    "r13305996": "FDA White Oak Campus",
    # NIST, Gaithersburg: guarded gates, visitors registered (`landuse=industrial`).
    "w47244898": "National Institute of Standards and Technology",
    # The Naval Academy's Yard, Annapolis (`amenity=university`): a Navy
    # installation, entered at guarded gates.
    "r20613247": "United States Naval Academy",
    # The Department of Homeland Security's Nebraska Avenue Complex, DC.
    "w67282583": "Nebraska Avenue Complex",
    # The White House grounds inside the fence (`landuse=government`): North and
    # South Drive, Jackson Place's court, the Treasury Annex tunnel. Lafayette Park,
    # the Ellipse and Pennsylvania Avenue are outside it.
    "w651696687": "The White House grounds",
    # The state prison complex at Jessup (OWNER-DECISIONS 446b, the owner: "Close the
    # Jessup prison"): the Maryland Department of Public Safety & Correctional Services'
    # outline (`landuse=commercial` only), holding the Correctional Institution for
    # Women, Brockbridge, Dorsey Run, the Pre-Release Unit and the old House of
    # Correction, and House of Correction Rd and Toulson Rd inside it. Brock Bridge Rd's
    # bridge, inside the outline, stays open (`SECURED_PUBLIC_WAYS`); Jessup Rd (MD 175)
    # is outside. Not the department's other outline, w736540664, which is at Sykesville.
    "w1000668306": "Jessup correctional complex",
    # The same department's land at Sykesville (`landuse=government` and a name only),
    # off Slacks Rd beside the Central Maryland Correctional Facility: its farm, service
    # and track roads (Beef Farm Rd among them). Closed under "err closed on bike access"
    # (OWNER-DECISIONS 330) while the owner's answer is pending (447: the orchestrator's
    # pick, "Sykesville land closed"). Slacks Rd, the county road through it, stays open
    # (`SECURED_PUBLIC_WAYS`).
    "w736540664": "Sykesville correctional land",
}
# The same, in areas not built yet (OSM's outlines and tags read 2027-01-02): closed by the same
# rule, but with no floor in `REBUILD_SENTINEL_SECURED_MIN_CLOSED`, so a build without the area
# passes. After an area's first build, move its entry up and give it a floor from
# secured-closures.csv.
SECURED_AREAS_NEW = {
    # The Department of Energy's Savannah River Site: "closed to the public"
    # (https://www.fs.usda.gov/r08/savannah-river/recreation/tours), "restricted to badged
    # personnel" (https://www.srs.gov/general/tour/index.htm). Mapped as a protected area; its main
    # roads are `access=private`, but about 60 mi of tracks and small roads have no tag. SC 125 and
    # US 278 are numbered public roads and stay open.
    "r20818263": "Savannah River Site",
    # Kennedy Space Center: a badge for anyone past the gates
    # (https://www.nasa.gov/centers/kennedy/business/business_visit.html). OSM tags the outline
    # `access=yes`, its main roads private, and its service roads and the Crawlerway not at all.
    "r8013130": "Kennedy Space Center",
}
# Not listed, because a military outline already holds every way inside them (the
# military rule closes them): the National Security Agency (r16132525,
# `landuse=government`, inside Fort George G Meade), the FBI Academy (w1229063221,
# inside Marine Corps Base Quantico). CIA headquarters (w186034091), the Naval
# Observatory, Mount Weather, the NRO, NGA's sites, Liberty Crossing and the DIA are
# `landuse=military` themselves.

# Public roads a secured compound's outline takes in, by OSM way id (2026-10-03
# extract): open, listed for the owner. Goddard's outline (r4237285) reaches past
# its fence over Good Luck Rd and Soil Conservation Rd, the county roads to its
# visitor centre and Greenbelt Rd (the owner keeps them open, 446). The Jessup
# complex's (w1000668306) takes in Brock Bridge Rd's bridge, the county road through
# Jessup (446b). The Sykesville land's (w736540664) takes in Slacks Rd, the Carroll
# County road through it (447, owner to confirm). The Savannah River Site's outline takes in
# roads along its north edge, which OSM leaves open to all (one tagged `bicycle=yes`), and Kennedy
# Space Center's the roads to its visitor complex and refuge, tagged `access=permissive` (both
# the owner to confirm). A way renumbered upstream closes (err closed).
SECURED_PUBLIC_WAYS = {
    521217842: "Good Luck Road",
    1413238483: "Good Luck Road",
    1413238484: "Good Luck Road",
    1413238485: "Good Luck Road",
    50935645: "Soil Conservation Road",
    1415647164: "Soil Conservation Road",
    78343985: "Brock Bridge Road (its bridge, Jessup)",
    11537133: "Slacks Road (Sykesville)",
    1021005795: "Slacks Road (Sykesville)",
    1021005796: "Slacks Road (its bridge, Sykesville)",
    110346455: "Slacks Road (its bridge, Sykesville)",
    12092252: "State Highway 1 (Savannah River Site, north edge)",
    743755844: "State Highway 1 (Savannah River Site, north edge)",
    650060283: "State Highway 1 (Savannah River Site, north edge)",
    650060284: "State Highway 1 (its link at SC 19)",
    650062908: "State Highway 1 (its link at SC 125)",
    12083880: "Main Street (Jackson SC)",
    12093413: "Main Street (Jackson SC)",
    12098092: "Main Street (Jackson SC)",
    12087447: "Mount Beulah Road (Savannah River Site, north edge)",
    81164844: "NASA Parkway West (to the visitor complex)",
    1108956892: "NASA Parkway West (to the visitor complex)",
    1175221541: "NASA Parkway West (to the visitor complex)",
    168662379: "NASA Parkway West (to the visitor complex)",
    47653719: "Kennedy Parkway North (the refuge's end)",
    134713252: "Kennedy Parkway North (the refuge's end)",
    168662785: "Kennedy Parkway North (the refuge's end)",
}
# The public way in to the Goddard Visitor Center (OWNER-DECISIONS 446, the owner: "For
# goddard, there's a visitor center, but other than that it's closed to the public"),
# by OSM way id (2026-10-03 extract): from Greenbelt Rd (MD 193) at Goddard Dr, ICESat
# Rd and its two turn lanes up to the gate, where ICESat Rd turns `access=private`; WMAP
# Rd to the centre's driveway loop; the aisles of its two `access=customers` lots; and
# the two short footways from the south lot to the centre's plaza. Everything else in
# Goddard stays closed, the Goddard Center Bikeway (1527307168, 1527307170, 1527307171)
# among it. Open only while the way's own tags do not close it; a way renumbered
# upstream closes (err closed, 330).
SECURED_VISITOR_WAYS = {
    108840488: "Greenbelt Rd turn lane into ICESat Rd",
    108840489: "Greenbelt Rd turn lane into ICESat Rd",
    406118615: "ICESat Road",
    708340400: "ICESat Road",
    521457474: "ICESat Road, to the gate",
    165477134: "WMAP Road",
    6095432: "Visitor Center driveway",
    165478931: "Visitor Center driveway",
    6106122: "Visitor Center driveway loop",
    6095437: "Visitor Center south lot aisle",
    6100947: "Visitor Center south lot aisle",
    1168519810: "Visitor Center north lot entrance",
    1338313092: "Visitor Center north lot aisle",
    1168519811: "Visitor Center north lot aisle",
    1171520445: "footway, south lot to the Visitor Center plaza",
    1171520552: "footway, south lot to the Visitor Center plaza",
}
# The public way in to the Kennedy Space Center Visitor Complex and its car park, which the
# center's outline takes in: the service ways with no `access` tag that connect to the two public
# entrances south of it (read from OSM, 2027-01-02). The bus lanes, the service road on north and
# the lots tagged private or no stay closed.
# fmt: off
KSC_VISITOR_WAYS = frozenset(
    {
    37434421, 211220826, 211220827, 211220828, 211220830, 211220831, 211220832, 211220833,
    211220834, 211220835, 211220836, 211220837, 211220838, 211220839, 211220840, 211220841,
    211220842, 211220843, 211220845, 211220846, 211220847, 211220848, 211220849, 211220851,
    266933258, 266933259, 266933261, 522657294, 522657295, 522657296, 522657298, 522657299,
    522657302, 522657303, 522657304, 522657305, 522657306, 523360202, 523360203, 523360204,
    523360209, 523360215, 523360221, 523360222, 523360223, 523360224, 523360225, 523372380,
    523372386, 523372388, 523372391, 785499951, 785499952, 785499953, 785499954, 1211566838,
    1211745856, 1301523740, 1301523741,
    }
)
# fmt: on
# The values of a government area's own `access` that keep the public out:
# `routemaker.facility.NO_PUBLIC_ACCESS` (no, private, military, restricted, permit).
SECURED_ACCESS = NO_PUBLIC_ACCESS


def government_area(tags) -> bool:
    """A government site: `landuse=government`, `office=government` or a
    `government=*` (not `no`)."""
    return (
        tags.get("landuse") == "government"
        or tags.get("office") == "government"
        or tags.get("government") not in (None, "no")
    )


def prison_area(tags) -> bool:
    """A prison's grounds: `amenity=prison`, but not a building's outline (a city jail, whose
    ways are its corridors) nor an old prison run as a museum."""
    return (
        tags.get("amenity") == "prison"
        and tags.get("building") is None
        and tags.get("tourism") is None
    )


def is_secured_area(tags, osm: str = "") -> bool:
    """A secured federal compound: one `SECURED_AREAS` names, a prison's grounds
    (`prison_area`), or a government area
    (not a building) whose own `access` keeps the public out (Goddard Space Flight
    Center: `government=aerospace access=private`). An `access=private` alone, on a
    gated subdivision, an office park or a private lot, is no government area and
    is not caught."""
    if osm in SECURED_AREAS or osm in SECURED_AREAS_NEW or prison_area(tags):
        return True
    return _shut_government_area(tags)


def _shut_government_area(tags) -> bool:
    return (
        tags.get("building") is None
        and government_area(tags)
        and tags.get("access") in SECURED_ACCESS
    )


class _NamedArea(tuple):
    """An `Area` that also knows its OSM name and id (`w123` or `r123`), for the
    report; it unpacks as the plain three-tuple everything else reads."""

    name: str = ""
    osm: str = ""
    landuse: str = ""
    # A unit of the National Park System (`nps_unit`), for the NPS rule (`nps_closures`).
    nps: bool = False
    # A prison's grounds (`prison_area`), for its named public streets (`secured_closures`).
    prison: bool = False
    # The agency that manages a wilderness (`wilderness_areas`): FS, NPS or FWS, or New York's DEC.
    agency: str = ""
    # A state's own rule for its wilderness, and whether it bars bicycles from trails alone.
    rule: str = ""
    trails_only: bool = False


def named_area(
    area: Area,
    name: str = "",
    osm: str = "",
    landuse: str = "",
    public: bool = True,
    nps: bool = False,
    prison: bool = False,
) -> _NamedArea:
    named = _NamedArea(area)
    named.name, named.osm, named.landuse, named.public = name, osm, landuse, public
    named.nps, named.prison = nps, prison
    return named


# A protected area that is private land under an easement (a farm under an agricultural or
# conservation easement in Montgomery County's Agricultural Reserve), not land the public may
# enter: its own `ownership` or `access`, or a `protection_title` naming an easement.
PRIVATE_OWNERSHIP = frozenset({"private"})
PRIVATE_AREA_ACCESS = frozenset({"private", "no"})


# Areas whose OSM outline names the National Park Service, but where nearly all the land is
# someone else's, so neither its bicycle rule nor "public land" holds inside the outline. The
# Service says nothing in 36 CFR applies to private land inside the Upper Delaware's boundary
# (https://www.nps.gov/upde/learn/management/lawsandpolicies.htm), where it owns about 31 acres
# (https://catalog.data.gov/dataset/upde-corridor-segments). New Jersey's Pinelands Commission
# runs the Pinelands reserve, and the state says Wharton State Forest in it has hundreds of miles
# of sand roads for mountain biking
# (https://dep.nj.gov/parksandforests/state-park/wharton-state-forest/). Of the Timucuan
# preserve in Jacksonville "Federal ownership amounts to 8,430 acres, just 18%"; the rest is state
# and city parks and over 300 private owners'
# (https://www.nps.gov/places/timucuan-ecological-and-historical-preserve.htm). So its foot
# trails on the Service's own land are left to their own tags.
NOT_NPS_LAND_BY_NAME = frozenset(
    {
        "pinelands national reserve",
        "upper delaware scenic and recreational river",
        "timucuan ecological & historic preserve",
        "timucuan ecological and historic preserve",
    }
)


def _name(tags) -> str:
    return (tags.get("name") or "").strip().lower()


def public_land(tags) -> bool:
    """A park or protected area the public may enter, as far as its own tags say: not
    `ownership=private`, not `access=private|no`, and no easement in `protection_title`; nor
    one in `NOT_NPS_LAND_BY_NAME`. Only the track rule reads it (`track_closures`)."""
    if _name(tags) in NOT_NPS_LAND_BY_NAME:
        return False
    if tags.get("ownership") in PRIVATE_OWNERSHIP or tags.get("access") in PRIVATE_AREA_ACCESS:
        return False
    return "easement" not in (tags.get("protection_title") or "").lower()


# The National Park Service's Wikidata item, which `operator:wikidata` / `owner:wikidata`
# may carry where the name is spelled another way.
NPS_WIKIDATA = "Q308439"
NPS_NAMES = ("national park service",)
NPS_ABBREVIATIONS = frozenset({"nps", "us nps", "u.s. nps"})


def _names_nps(value: str | None) -> bool:
    text = (value or "").strip().lower()
    return text in NPS_ABBREVIATIONS or any(name in text for name in NPS_NAMES)


# Units the Service runs that OSM maps with no `operator`/`owner` naming it, by name (lower
# case). Prince William Forest Park: OSM's boundary (r22864840) carries no operator (the
# owner, 2026-12-13: "Add Prince William Forest by name"; an OSM fix is drafted for him).
# Three in Georgia the same way (read in OSM 2027-01-02): Chickamauga Battlefield (w391694531),
# Andersonville (r7837273) and Fort Frederica (r11083578).
NPS_UNITS_BY_NAME = frozenset(
    {
        "prince william forest park",
        "chickamauga and chattanooga national military park",
        "andersonville national historic site",
        "fort frederica national monument",
    }
)
# Units left out by name, though OSM names the Service. Harriet Tubman Underground Railroad
# National Historical Park: until its OSM outline is checked (owner 2026-12-13); it may take
# in refuge land the Service does not run.
NPS_EXCLUDED_BY_NAME = NOT_NPS_LAND_BY_NAME | {
    "harriet tubman underground railroad national historical park"
}


def nps_unit(tags) -> bool:
    """A unit of the National Park System, as OSM maps one: `boundary=national_park` or
    `protected_area` whose `operator` or `owner` names the National Park Service
    ("National Park Service", "United States National Park Service", "NPS"), or whose
    `operator:wikidata` / `owner:wikidata` is the Service's item (`NPS_WIKIDATA`), or whose
    name is in `NPS_UNITS_BY_NAME`; never one in `NPS_EXCLUDED_BY_NAME`. A county or state
    park, or a national forest (the Forest Service), is not one, whatever its boundary tag
    says. The NPS rule reads it (`nps_closures`)."""
    if tags.get("boundary") not in PARK_BOUNDARY:
        return False
    name = _name(tags)
    if name in NPS_EXCLUDED_BY_NAME:
        return False
    if name in NPS_UNITS_BY_NAME:
        return True
    return any(_names_nps(tags.get(key)) for key in ("operator", "owner")) or any(
        tags.get(key) == NPS_WIKIDATA for key in ("operator:wikidata", "owner:wikidata")
    )


class _Areas(osmium.SimpleHandler):
    def __init__(self, frontages=None) -> None:
        super().__init__()
        # The business buildings and land, read in the same pass (`pipeline.business_districts`).
        self.frontages = frontages
        self.areas: dict[str, list[Area]] = {kind: [] for kind in KINDS}
        # Military multipolygon relations, by id and name, to name the ones the area
        # assembly dropped (`unassembled_military`).
        self.military_relations: dict[int, str] = {}

    def relation(self, r) -> None:  # noqa: N802 - osmium's callback name
        if r.tags.get("type") in ("multipolygon", "boundary") and is_military_area(r.tags):
            self.military_relations[r.id] = r.tags.get("name") or ""

    def area(self, a) -> None:
        if self.frontages is not None:
            self.frontages.area(a)
        osm = f"{'w' if a.from_way() else 'r'}{a.orig_id()}"
        kind = area_kind(a.tags, osm)
        if kind is None:
            return
        outers: list[Ring] = []
        inners: list[Ring] = []
        for outer in a.outer_rings():
            outers.append([(n.lon, n.lat) for n in outer])
            for inner in a.inner_rings(outer):
                inners.append([(n.lon, n.lat) for n in inner])
        points = [p for ring in outers for p in ring]
        if not points:
            return
        xs, ys = [p[0] for p in points], [p[1] for p in points]
        area = ((min(xs), min(ys), max(xs), max(ys)), outers, inners)
        self.areas[kind].append(
            named_area(
                area,
                a.tags.get("name") or "",
                osm,
                a.tags.get("landuse") or a.tags.get("aeroway") or "",
                public=kind != PARK or public_land(a.tags),
                nps=kind == PARK and nps_unit(a.tags),
                prison=kind == SECURED
                and prison_area(a.tags)
                and not _shut_government_area(a.tags),
            )
        )


def restricted_areas(pbf: str | Path, frontages=None) -> dict[str, list[Area]]:
    """Every military, secured, cemetery, parking, park, works, golf and campus area in
    an extract, by kind. `frontages` (`business_districts.Frontages`) collects the business
    buildings and land from the same pass."""
    if frontages is not None:
        frontages.read_points(pbf)
    handler = _Areas(frontages)
    # The node index in a file beside the extract, not in memory (`node_index`).
    with node_index.beside(pbf) as idx:
        handler.apply_file(str(pbf), locations=True, idx=idx)
    dropped = unassembled_military(handler.military_relations, handler.areas[MILITARY])
    if dropped:
        # osmium assembles no area from a multipolygon with a ring that does not
        # close (broken upstream, or a member way missing from the extract), and
        # says nothing: every way inside such a base would be rated as a public road.
        logger.warning(
            "military multipolygons with no assembled area (their ways are not closed by "
            "the military rule): %s",
            ", ".join(f"r{rid} {name}".strip() for rid, name in dropped),
        )
    return handler.areas


def unassembled_military(
    relations: Mapping[int, str], areas: Sequence[Area]
) -> list[tuple[int, str]]:
    """The military relations (id, name) that no assembled area came from."""
    assembled = {getattr(area, "osm", "") for area in areas}
    return sorted((rid, name) for rid, name in relations.items() if f"r{rid}" not in assembled)


def _in_ring(point: tuple[float, float], ring: Ring) -> bool:
    x, y = point
    inside = False
    for (x1, y1), (x2, y2) in zip(ring, ring[1:] + ring[:1], strict=False):
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            inside = not inside
    return inside


def _in_area(point: tuple[float, float], area: Area) -> bool:
    """Inside when more of the area's outer rings hold the point than its inner
    rings do. A hole takes out what its outer ring holds and no more: an island
    mapped as an outer ring inside a hole is inside again, where "inside an outer
    and in no hole" called the whole island outside (the likely reason Spesutie
    Island Road at Aberdeen Proving Ground came out of the v0.8.0 rebuild rated
    rather than closed; not yet checked against the extract). Two outer
    rings that overlap (an invalid multipolygon OSM still carries) hold their
    overlap, a hole in one of them included."""
    (west, south, east, north), outers, inners = area
    x, y = point
    if not (west <= x <= east and south <= y <= north):
        return False
    held = sum(1 for r in outers if _in_ring(point, r))
    return held > 0 and held > sum(1 for r in inners if _in_ring(point, r))


class _Index:
    """The areas by grid cell, so a point is tested against the few near it."""

    def __init__(self, areas: Sequence[Area]) -> None:
        self.cells: dict[tuple[int, int], list[Area]] = defaultdict(list)
        for area in areas:
            west, south, east, north = area[0]
            for gx in range(int(west // CELL), int(east // CELL) + 1):
                for gy in range(int(south // CELL), int(north // CELL) + 1):
                    self.cells[(gx, gy)].append(area)

    def contains(self, point: tuple[float, float]) -> bool:
        near = self.cells.get((int(point[0] // CELL), int(point[1] // CELL)), ())
        return any(_in_area(point, area) for area in near)

    def containing(self, point: tuple[float, float]) -> list[Area]:
        near = self.cells.get((int(point[0] // CELL), int(point[1] // CELL)), ())
        return [area for area in near if _in_area(point, area)]


def _inside(coords: Sequence[tuple[float, float]], index: _Index) -> bool:
    return bool(coords) and sum(1 for p in coords if index.contains(p)) >= INSIDE_FRACTION * len(
        coords
    )


class _Shapes:
    """A kind's areas as shapely geometries, for the share of a way's *length*
    that lies inside them (the military rule; OWNER-DECISIONS 437: "measure
    inside a base by the share of a way's length inside the polygon ... not by
    vertices"). Counting vertices let a road that only follows a fence count as
    inside: Telegraph Rd 51806786 at Quantico has both of its vertices on the
    boundary and none of its length inside, and South Fern St 346101190 at the
    Pentagon is 13% inside. A stretch that runs along the boundary is not
    inside; holes (inner rings) are outside, as `_in_area` reads them, and an
    outer ring inside a hole (an island) is inside again: each hole is taken out
    of the outer rings that hold it, not out of the whole area."""

    def __init__(self, areas: Sequence[Area]) -> None:
        # Imported here: the api image imports pipeline modules but not this one's
        # military rule, and shapely is a pipeline-image package.
        import shapely
        from shapely.geometry import Polygon

        def polygonal(rings: Sequence[Ring]):
            parts = []
            for ring in rings:
                if len(ring) < 3:
                    continue
                valid = shapely.make_valid(Polygon(ring))
                parts.extend(
                    g
                    for g in shapely.get_parts(valid)
                    if g.geom_type in ("Polygon", "MultiPolygon")
                )
            return shapely.union_all(parts) if parts else None

        def solid(outers: Sequence[Ring], inners: Sequence[Ring]):
            # Each outer ring less the holes it holds. A hole subtracted from the
            # union of every outer ring also took out an island mapped as an outer
            # ring inside it, so the island's roads were outside the base and rated
            # as public roads (the likely case of Spesutie Island at Aberdeen
            # Proving Ground in the v0.8.0 rebuild; `_in_area`).
            holes = [h for h in (polygonal([ring]) for ring in inners) if h is not None]
            parts = []
            for ring in outers:
                piece = polygonal([ring])
                if piece is None or piece.is_empty:
                    continue
                held = [h for h in holes if not h.is_empty and piece.covers(h)]
                if held:
                    piece = piece.difference(shapely.union_all(held))
                parts.append(piece)
            return shapely.union_all(parts) if parts else None

        self._shapely = shapely
        self.areas: list[Area] = []
        geoms = []
        for area in areas:
            _, outers, inners = area
            geom = solid(outers, inners)
            if geom is None or geom.is_empty:
                continue
            shapely.prepare(geom)
            self.areas.append(area)
            geoms.append(geom)
        self.geoms = geoms
        self.tree = shapely.STRtree(geoms) if geoms else None

    def _inside_m(self, line, geom) -> float:
        if geom.contains_properly(line):
            return _length_m(list(line.coords))
        if not geom.intersects(line):
            return 0.0
        pieces = line.intersection(geom).difference(geom.boundary)
        return sum(
            _length_m(list(part.coords))
            for part in self._shapely.get_parts(pieces)
            if part.geom_type == "LineString"
        )

    def share(self, coords: Sequence[tuple[float, float]]) -> tuple[float, Area | None]:
        """(The share of the way's length inside any of the areas, the area that
        holds most of it.) A way of one point, or of no length, is inside if
        its point is."""
        shapely = self._shapely
        if self.tree is None or not coords:
            return 0.0, None
        total = _length_m(coords)
        if len(coords) < 2 or total <= 0:
            point = shapely.Point(coords[0])
            for i in self.tree.query(point):
                if self.geoms[i].contains_properly(point):
                    return 1.0, self.areas[i]
            return 0.0, None
        line = shapely.LineString(coords)
        best, best_m, inside = None, 0.0, []
        for i in self.tree.query(line):
            geom = self.geoms[i]
            metres = self._inside_m(line, geom)
            if metres <= 0:
                continue
            inside.append(geom)
            if metres > best_m:
                best, best_m = self.areas[i], metres
        if not inside:
            return 0.0, None
        if len(inside) > 1:
            # Overlapping areas (Bolling's old outline inside JBAB): the union, so
            # no stretch counts twice.
            best_m = self._inside_m(line, shapely.union_all(inside))
        return min(1.0, best_m / total), best

    def end_inside(self, coords: Sequence[tuple[float, float]]) -> bool:
        """Whether either end of the way lies in (or on the edge of) one of the areas."""
        if self.tree is None or not coords:
            return False
        for end in {coords[0], coords[-1]}:
            point = self._shapely.Point(end)
            if any(self.geoms[i].covers(point) for i in self.tree.query(point)):
                return True
        return False

    def holders(self, coords: Sequence[tuple[float, float]]) -> list[Area]:
        """Every area some of the way's length lies in (its point, for a way of one point),
        the one that holds most of it first."""
        shapely = self._shapely
        if self.tree is None or not coords:
            return []
        if len(coords) < 2 or _length_m(coords) <= 0:
            point = shapely.Point(coords[0])
            return [
                self.areas[i]
                for i in self.tree.query(point)
                if self.geoms[i].contains_properly(point)
            ]
        line = shapely.LineString(coords)
        found = []
        for i in self.tree.query(line):
            metres = self._inside_m(line, self.geoms[i])
            if metres > 0:
                found.append((metres, int(i)))
        found.sort(key=lambda item: (-item[0], item[1]))
        return [self.areas[i] for _m, i in found]


def ways_inside(
    ways: Iterable[tuple[int, dict[str, str], Sequence[tuple[float, float]]]],
    areas: Sequence[Area],
    counts,
) -> set[int]:
    """The ways `counts(tags)` asks about that lie inside one of `areas`."""
    if not areas:
        return set()
    index = _Index(areas)
    return {
        osm_id
        for osm_id, tags, coords in near(ways, areas)
        if tags.get("highway") is not None and counts(tags) and _inside(coords, index)
    }


def _road(tags) -> bool:
    return tags.get("highway") not in TRAIL_CLASS_HIGHWAY


def _not_a_signed_trail(tags) -> bool:
    return tags.get("bicycle") != "designated"


def _lot_way(tags) -> bool:
    """A lot's own ways: its unnamed service roads, footways and paths. A named
    way inside a lot's outline - the Ellipse Road, Capitol Circle Drive (a
    car-free road, OWNER-DECISIONS 67) - is a street of its own and stays."""
    if tags.get("name") or tags.get("bicycle") == "designated":
        return False
    return tags.get("highway") in ("service", "footway", "path", "pedestrian", "steps")


def roads_inside(ways, areas: Sequence[Area]) -> set[int]:
    """The roads (not trail-class ways) inside a military area."""
    return ways_inside(ways, areas, _road)


# How much of a public-class street must lie outside a cemetery for it to be a street the
# outline takes in rather than one of the cemetery's own drives (`_cemetery_public_road`).
CEMETERY_LEAVES_M = 10.0
# The public classes a cemetery's own drives are mapped at too: a street of one of them that the
# outline wholly takes in is a drive, named or not; one of any other public class is not.
CEMETERY_DRIVE_HIGHWAY = frozenset({"residential", "living_street", "unclassified"})


def _cemetery_public_road(tags, inside_share: float, length_m: float) -> bool:
    """A public road a cemetery's outline takes in: a numbered public road
    (`public_route`), or a public-class street (`GOLF_STREET_HIGHWAY`: residential
    up to trunk) that no access key keeps to some (`WORKS_CLOSING_ACCESS`) and that
    either leaves the outline (`CEMETERY_LEAVES_M` of it outside) or is of tertiary
    class or above. A cemetery's own drives stay inside (OWNER-DECISIONS 98):
    mapped as service roads (Arlington's Eisenhower Drive), with
    `access=private`/`destination`, or as residential streets wholly inside the
    outline (review of hunt A3: the first fix let those out by class alone).

    By the area and the class, never the name. The owner, 2026-11-08, of the
    cemetery edge streets: "Some are named, focus more on the area than street
    names. When in doubt leave it open." A drive is as often named as a street, so
    a name proves nothing either way: a named residential drive wholly inside is
    held, as before, and a tertiary-or-above street wholly inside, which the
    mapper's class calls a through street, is the doubt case and stays open, named
    or not (before: held where it had no name)."""
    if public_route(tags):
        return True
    if tags.get("highway") not in GOLF_STREET_HIGHWAY or any(
        tags.get(key) in WORKS_CLOSING_ACCESS for key in ACCESS_KEYS
    ):
        return False
    if (1.0 - inside_share) * length_m >= CEMETERY_LEAVES_M:
        return True
    return tags.get("highway") not in CEMETERY_DRIVE_HIGHWAY


def cemetery_ways(ways, areas: Sequence[Area]) -> set[int]:
    """Every road and path inside a cemetery, a trail signed for bicycles and a
    public road aside (`_cemetery_public_road`).

    Inside is at least INSIDE_FRACTION of the way's *length* (`_Shapes`), the
    military rule's test (OWNER-DECISIONS 437), not of its vertices. Counting
    vertices made a public street whose nodes OSM shares with a cemetery's outline
    (an outline glued to the curb) inside on some edges, and a long two-node way
    with one end just inside it inside whatever its length; each became
    destination-only for routing (`rm:cemetery`) and was left off the map (hunt
    A3, 2026-11-08). A stretch along the outline is not inside."""
    rows = [
        (osm_id, tags, coords)
        for osm_id, tags, coords in near(ways, areas)
        if tags.get("highway") is not None and coords and _not_a_signed_trail(tags)
    ]
    if not areas or not rows:
        return set()
    shapes = _Shapes(areas)
    held = set()
    for osm_id, tags, coords in rows:
        share = shapes.share(coords)[0]
        if share >= INSIDE_FRACTION and not _cemetery_public_road(tags, share, _length_m(coords)):
            held.add(osm_id)
    return held


def campus_ways(ways, areas: Sequence[Area]) -> set[int]:
    """The own service roads of a school, a hospital, a fire or police station, a place of
    worship or a filling station (CAMPUS_AMENITY): a bus loop, a drop-off lane, an
    emergency entrance, a station's apron, a forecourt, the drives, by at least
    INSIDE_FRACTION of their length inside the grounds. Destination-only for routing
    (`rm:campus_grounds`): reached to or from a point on them (an end, a stop or a via),
    never a cut-through. The owner, after a route was sent round a school's bus loop:
    "keep it to service roads in front of a school. Allow with a
    destination, stop, or via." and "cutting through school grounds feels weird as an
    adult if you don't have a reason to go there"; then "some hospitals too might have
    that cut through issue too", and of the stations, places of worship and filling
    stations, "People obviously go to these places", so only as a destination. Public
    streets, paths on the grounds and a way signed for bicycles stay as they are; so does
    the map, which still draws them."""
    rows = [
        (osm_id, coords)
        for osm_id, tags, coords in near(ways, areas)
        if tags.get("highway") == "service"
        and coords
        and _not_a_signed_trail(tags)
        and not public_route(tags)
    ]
    if not areas or not rows:
        return set()
    shapes = _Shapes(areas)
    return {osm_id for osm_id, coords in rows if shapes.share(coords)[0] >= INSIDE_FRACTION}


def parking_ways(ways, areas: Sequence[Area]) -> set[int]:
    """A parking lot's own ways inside it."""
    return ways_inside(ways, areas, _lot_way)


# --- Military areas closed to bicycles (owner report 2026-10-05; OWNER-DECISIONS 330,
# 437) --

# The `rm:no_bicycle` reason of a way inside a military area.
MILITARY_NO_BICYCLE = "military"
# A way's own tags that give the public a bicycle there (what the report says the
# tags meant). Inside a military area only `bicycle=designated`, a way signed for
# bicycles (the Anacostia Riverwalk past the Navy Yard, the Fairfax County Parkway
# Trail through Fort Belvoir), still keeps a way open (OWNER-DECISIONS 437.1: "only an
# explicit bicycle permission on the way itself"). `access=yes` or `permissive` alone
# no longer does (437.1, Fort Belvoir's main post and Fort Detrick: "These roads aren't
# open to the public, but could be used by people with access ... it's a better option
# to just disable this for all"), and nor does `bicycle=yes` or `permissive` (437.2,
# JBAB's sidewalks: "Same."; 437.3, APG's `access=private bicycle=yes` roads and
# Quantico's mountain-bike network: "Close.").
PUBLIC_BICYCLE = frozenset({"yes", "designated", "permissive"})
PUBLIC_ACCESS = frozenset({"yes", "permissive"})
SIGNED_FOR_BICYCLES = frozenset({"designated"})
# A numbered public road: Interstate, US, any state's own (`state_law.US_STATE_CODES`, whether
# or not its speed law is entered), Virginia's State Route secondary system, county; a county
# number in brackets, as New Jersey's are mapped ("(664)"); and a Pennsylvania township road
# ("T476": three digits, so not a taxiway or tank trail "T1"). Not a base's own numbers
# (Quantico's `MCB 1`).
PUBLIC_REF = re.compile(
    rf"^(?:(?:{'|'.join(('I', 'US', 'SR', 'CR', *sorted(US_STATE_CODES)))})[ -]?\d"
    r"|\(\d{3,4}\)$|T[ -]?\d{3}$)",
    re.IGNORECASE,
)
# Access keys any of which, at a closing value, keeps a numbered road closed.
ACCESS_KEYS = ("access", "vehicle", "bicycle", "motor_vehicle")
# The keys that can keep a *bicycle* off a way signed for bicycles. Not
# `motor_vehicle`: `bicycle=designated motor_vehicle=no` is an ordinary shared-use
# path (the Jeff Todd Way side path and the Fairfax County Parkway Trail at Fort
# Belvoir), the same keys `open_to_bicycles` reads outside a base.
BICYCLE_ACCESS_KEYS = ("access", "vehicle", "bicycle")
WHY_BASE_ONLY = "closed: signed for bicycles but inside the secured post (OWNER-DECISIONS 438.1)"
WHY_PENDING_REVIEW = (
    "closed: signed for bicycles inside a base; closed until the community confirms it is "
    "public (OWNER-DECISIONS 439)"
)
# Ways signed for bicycles that stay closed inside a base, by OSM way id (2026-10-03
# extract; REBUILD-BUNDLE-fix3-recheck), each with its reason; checked ahead of
# `signed_for_bicycles`. An approved override row still reopens one.
DESIGNATED_BASE_ONLY = {
    # OWNER-DECISIONS 438.1: "The bike paths that would only be open to those
    # authorized on base are the ones I want to leave out." A 21 m marked crossing
    # 547 m inside the main post that joins only Belvoir Rd (access=permissive, closed
    # by 437.1) and two footways.
    1322746319: WHY_BASE_ONLY,
    # OWNER-DECISIONS 439, on the borderline ways: "I don't ride much there, so I'll
    # wait for community input." Err closed (330) until there is evidence
    # (PLAN FOLLOWUP-BASE-COMMUNITY-REVIEW). A 2.2 km (1.38 mi) cycleway at Fort
    # Belvoir, 450 m in, that joins the Jeff Todd Way trail toward Woodlawn.
    704730666: WHY_PENDING_REVIEW,
    # The side path beside Russell Rd at MCB Quantico, 1.8 km in (0.34 mi).
    1117514150: WHY_PENDING_REVIEW,
    1117514151: WHY_PENDING_REVIEW,
    1117514152: WHY_PENDING_REVIEW,
    1117514153: WHY_PENDING_REVIEW,
    1117514154: WHY_PENDING_REVIEW,
}
# Installations OSM shows public ways in (the area's OSM id, `w` way or `r`
# relation). The owner, 2026-10-05: "There are parts of the pentagon reservation you
# can bike to"; OWNER-DECISIONS 437.5 ("Agree"): open South Fern St and S Eads St,
# keep North Rotary Rd closed, keep open only the walkways around the Pentagon
# Memorial, the transit centre and the trail links, and close the other interior
# walkways. So inside the reservation only `PENTAGON_OPEN_WAYS` (and a numbered
# road, VA 110) stay open.
PUBLIC_EDGE_AREAS = {"w916068128": "The Pentagon reservation"}
# OWNER-DECISIONS 437.5, by OSM way id (2026-10-03 extract; REBUILD-BUNDLE-fix3 lists
# them with their tags). A way renumbered upstream closes (err closed), and the
# rebuild names it (`pentagon_open_missing`).
PENTAGON_STREETS = {
    # South Fern Street. Its southern way, 346101190, is 89% outside the reservation
    # and is not judged here at all.
    44486932: "South Fern Street",
    345304597: "South Fern Street",
    346101170: "South Fern Street",
    1311964684: "South Fern Street",
    1311964685: "South Fern Street",
    # South Eads Street.
    8797265: "South Eads Street",
    345398628: "South Eads Street",
    732977786: "South Eads Street",
}
PENTAGON_WALKWAYS = {
    # Around the Pentagon Memorial: the bicycle=yes sidewalk and crossing on its west
    # side and the signed crossing to the 27 Trail. The memorial's own paths are
    # bicycle=no or pedestrian, and stay closed.
    433350216: "Pentagon Memorial, west sidewalk to the 27 Trail",
    1022785581: "Pentagon Memorial, west sidewalk",
    904635692: "Pentagon Memorial, crossing",
    1099367498: "Pentagon Memorial, 27 Trail crossing",
    # The transit centre: the walkways between the bus bays and the Metro entrance.
    438981665: "Transit centre walkway",
    438981666: "Transit centre walkway",
    1154847317: "Transit centre sidewalk",
    1154847318: "Transit centre walkway",
    1154847319: "Transit centre walkway",
    1154847320: "Transit centre walkway",
    # The trail links: the 27 Trail, the 9/11 National Memorial Trail, and the
    # bicycle=yes links between them and the Route 110 side.
    548580375: "27 Trail",
    1022785577: "9/11 National Memorial Trail",
    1022785578: "Trail link (9/11 National Memorial Trail)",
    639490277: "Trail link (27 Trail)",
    669611250: "Trail link, east sidewalk",
    1357847574: "Trail link, east sidewalk",
    1354339762: "Trail link, east sidewalk",
    1354339763: "Trail link, east crossing",
}
PENTAGON_OPEN_WAYS = {**PENTAGON_STREETS, **PENTAGON_WALKWAYS}

CLOSED, OPEN = "closed", "open"
WHY_OVERRIDE = "open: an approved access override reopens it (owner's evidence)"
WHY_SIGNED = "open: signed for bicycles (bicycle=designated)"
WHY_PUBLIC_ROUTE = "open: a numbered public road; owner to confirm"
WHY_EDGE_PATH = "open: the Pentagon's public streets and walkways (OWNER-DECISIONS 437.5)"
WHY_CLOSED = "closed: inside a military area"
WHY_TAGGED_OPEN = (
    "closed: inside a military area; its own access/bicycle tag no longer opens it "
    "(OWNER-DECISIONS 437)"
)
WHY_NAMED_ROAD = "closed: a named road with no access tag; owner to check whether it is public"


@dataclass(frozen=True)
class MilitaryWay:
    """A way inside a military area, and what the rule did with it."""

    way_id: int
    installation: str
    highway: str
    name: str
    length_m: float
    status: str
    why: str
    tags: str = ""
    # The share of the way's length inside the area (OWNER-DECISIONS 437).
    share: float = 1.0

    @property
    def closed(self) -> bool:
        return self.status == CLOSED


def _closing_access(tags, keys: Sequence[str] = ACCESS_KEYS) -> bool:
    return any(tags.get(key) in NO_PUBLIC_ACCESS for key in keys)


def public_permission(tags) -> bool:
    """The way's own tags give the public a bicycle. Inside a military area this
    no longer opens a way (437); it only names why a closed one is listed."""
    if tags.get("bicycle") in PUBLIC_BICYCLE:
        return True
    return tags.get("access") in PUBLIC_ACCESS and tags.get("bicycle") is None


def signed_for_bicycles(tags) -> bool:
    """`bicycle=designated`, with no `access`, `vehicle` or `bicycle` key against
    it: the one permission a way's own tags still carry inside a military area
    (OWNER-DECISIONS 437.1). `motor_vehicle=no` keeps cars off, not bicycles."""
    return tags.get("bicycle") in SIGNED_FOR_BICYCLES and not _closing_access(
        tags, BICYCLE_ACCESS_KEYS
    )


def public_route(tags) -> bool:
    """A numbered public road with no access tag that keeps anyone out. A ref that
    carries a public number beside a base's own (`SR 641;MCB 3`, two short pieces of
    Montezuma Ave at Quantico) counts: the public number is the state's road."""
    refs = [part.strip() for part in (tags.get("ref") or "").split(";")]
    if not any(PUBLIC_REF.match(ref) for ref in refs):
        return False
    return not _closing_access(tags)


BICYCLE_KEYS = ("bicycle", "bicycle:forward", "bicycle:backward")


def reopened_by_override(tags) -> bool:
    """The (override-written) tags give a bicycle a way through."""
    return any(tags.get(key) in PUBLIC_BICYCLE for key in BICYCLE_KEYS)


def _shown_tags(tags) -> str:
    keys = ("access", "bicycle", "foot", "motor_vehicle", "ref", "service", "footway", "golf")
    return " ".join(f"{k}={tags[k]}" for k in keys if tags.get(k) is not None)


def _label(area) -> str:
    return getattr(area, "name", "") or getattr(area, "osm", "") or "unnamed military area"


def military_closures(
    ways, areas: Sequence[Area], reopened: Collection[int] = frozenset()
) -> list[MilitaryWay]:
    """Every highway way inside a military area, closed or (with the reason) left
    open. `ways` are `(osm_id, tags, coordinates)`, the tags as the overrides left
    them; `reopened` are the ways an approved access override wrote a bicycle key
    on (the owner's evidence, OWNER-DECISIONS 330: reopen manually).

    A way is inside when at least INSIDE_FRACTION of its *length* is
    (OWNER-DECISIONS 437; `_Shapes`). Inside, only these stay open: an override's
    bicycle permission, a numbered public road, the Pentagon's listed streets and
    walkways (437.5), and a way signed for bicycles (`bicycle=designated`) unless
    `DESIGNATED_BASE_ONLY` lists it (438.1, 439). A way
    inside an ordinary area and the Pentagon reservation (the building) is judged
    by the ordinary rule."""
    if not areas:
        return []
    edge = [a for a in areas if getattr(a, "osm", "") in PUBLIC_EDGE_AREAS]
    ordinary = [a for a in areas if getattr(a, "osm", "") not in PUBLIC_EDGE_AREAS]
    strict = _Shapes(ordinary) if ordinary else None
    lenient = _Shapes(edge) if edge else None
    out: list[MilitaryWay] = []
    for osm_id, tags, coords in near(ways, areas):
        highway = tags.get("highway")
        if highway is None or not coords:
            continue
        share, area = strict.share(coords) if strict is not None else (0.0, None)
        at_edge = False
        if share < INSIDE_FRACTION:
            share, area = lenient.share(coords) if lenient is not None else (0.0, None)
            if share < INSIDE_FRACTION:
                continue
            at_edge = True
        if osm_id in reopened and reopened_by_override(tags):
            status, why = OPEN, WHY_OVERRIDE
        elif public_route(tags):
            status, why = OPEN, WHY_PUBLIC_ROUTE
        elif at_edge and osm_id in PENTAGON_OPEN_WAYS:
            status, why = OPEN, WHY_EDGE_PATH
        elif osm_id in DESIGNATED_BASE_ONLY:
            status, why = CLOSED, DESIGNATED_BASE_ONLY[osm_id]
        elif signed_for_bicycles(tags):
            status, why = OPEN, WHY_SIGNED
        else:
            status, why = CLOSED, WHY_CLOSED
            if public_permission(tags):
                why = WHY_TAGGED_OPEN
            elif (
                highway not in TRAIL_CLASS_HIGHWAY
                and highway not in ("service", "track")
                and tags.get("name")
                and not _closing_access(tags)
            ):
                why = WHY_NAMED_ROAD
        out.append(
            MilitaryWay(
                osm_id,
                _label(area),
                highway,
                tags.get("name") or "",
                round(_length_m(coords), 1),
                status,
                why,
                _shown_tags(tags),
                round(share, 3),
            )
        )
    return out


def pentagon_open_missing(found: Sequence[MilitaryWay]) -> list[int]:
    """The listed Pentagon ways (437.5) the rule did not find open in the
    reservation: renumbered or re-drawn upstream, so closed (err closed) until the
    list is updated. Warned about, by id."""
    seen = {m.way_id for m in found if m.why == WHY_EDGE_PATH}
    return sorted(set(PENTAGON_OPEN_WAYS) - seen)


# The `rm:no_bicycle` reason of a way inside a secured federal compound.
SECURED_NO_BICYCLE = "secured"
WHY_SECURED = "closed: inside a secured federal compound"
WHY_SECURED_PUBLIC_ROAD = (
    "open: a public road the compound's outline takes in (SECURED_PUBLIC_WAYS); owner to confirm"
)
WHY_SECURED_VISITOR = (
    "open: the public way in to the Goddard Visitor Center and its parking "
    "(SECURED_VISITOR_WAYS; OWNER-DECISIONS 446)"
)
WHY_KSC_VISITOR = (
    "open: the public way in to the Kennedy Space Center Visitor Complex and its parking "
    "(KSC_VISITOR_WAYS)"
)
WHY_SECURED_TAGGED_OPEN = (
    "closed: inside a secured federal compound; its own access/bicycle tag does not open it "
    "(OWNER-DECISIONS 437, as on a base)"
)
# A prison mapped as one (`prison_area`). Its land may be a farm of several square miles with a
# county road through it, so a named public street there stays open and is listed, as one in an
# industrial area does (`works_street`), rather than close as inside a base or a compound listed
# by hand. Our default (2026-12-24): the prison's own drives close, so such a street leads to a
# gate at worst, where closing it would cut a public road.
WHY_PRISON = "closed: inside a prison's grounds"
WHY_PRISON_ROAD = (
    "open: a named public street through a prison's grounds; owner to check it is public"
)


def prison_street(tags) -> bool:
    """A named street of a public class with no access key that keeps it to some."""
    return (
        bool(tags.get("name"))
        and tags.get("highway") not in TRAIL_CLASS_HIGHWAY
        and works_street(tags)
    )


def _secured_label(area) -> str:
    osm = getattr(area, "osm", "")
    listed = SECURED_AREAS.get(osm) or SECURED_AREAS_NEW.get(osm)
    return listed or getattr(area, "name", "") or osm or "unnamed secured area"


def secured_closures(
    ways,
    areas: Sequence[Area],
    reopened: Collection[int] = frozenset(),
    skip: Collection[int] = frozenset(),
) -> list[MilitaryWay]:
    """Every highway way inside a secured federal compound (`SECURED`), closed or
    (with the reason) left open, by the military rule (owner report 2026-10-06; "err
    closed on bike access", OWNER-DECISIONS 330): inside is at least INSIDE_FRACTION
    of the way's length, and only an override's bicycle permission, a numbered
    public road, a public road the outline takes in (`SECURED_PUBLIC_WAYS`), the
    public way in to the Goddard Visitor Center (`SECURED_VISITOR_WAYS`, 446) or to
    Kennedy's (`KSC_VISITOR_WAYS`) and a way signed for bicycles stay open (Powder Mill Rd runs
    outside the Rowley fence, and is not inside it), and in a prison that no other compound
    holds, a named public street (`prison_street`). `skip` are the ways the military rule
    already judged (a way inside both kinds is the base's)."""
    if not areas:
        return []
    # A compound listed by hand or kept shut by its own tags is judged first, so a prison
    # mapped inside it (Jessup) does not open its roads.
    prisons, others = [], []
    for area in areas:
        listed = getattr(area, "osm", "") in SECURED_AREAS.keys() | SECURED_AREAS_NEW.keys()
        by_rule = getattr(area, "prison", False) and not listed
        (prisons if by_rule else others).append(area)
    strict = _Shapes(others) if others else None
    lenient = _Shapes(prisons) if prisons else None
    out: list[MilitaryWay] = []
    for osm_id, tags, coords in near(ways, areas):
        highway = tags.get("highway")
        if highway is None or not coords or osm_id in skip:
            continue
        share, area = strict.share(coords) if strict is not None else (0.0, None)
        in_prison = False
        if share < INSIDE_FRACTION:
            share, area = lenient.share(coords) if lenient is not None else (0.0, None)
            if share < INSIDE_FRACTION:
                continue
            in_prison = True
        if osm_id in reopened and reopened_by_override(tags):
            status, why = OPEN, WHY_OVERRIDE
        elif public_route(tags):
            status, why = OPEN, WHY_PUBLIC_ROUTE
        elif in_prison and prison_street(tags):
            status, why = OPEN, WHY_PRISON_ROAD
        elif osm_id in SECURED_PUBLIC_WAYS and not _closing_access(tags):
            status, why = OPEN, WHY_SECURED_PUBLIC_ROAD
        elif osm_id in SECURED_VISITOR_WAYS and not _closing_access(tags):
            status, why = OPEN, WHY_SECURED_VISITOR
        elif osm_id in KSC_VISITOR_WAYS and not _closing_access(tags):
            status, why = OPEN, WHY_KSC_VISITOR
        elif signed_for_bicycles(tags):
            status, why = OPEN, WHY_SIGNED
        else:
            status, why = CLOSED, WHY_PRISON if in_prison else WHY_SECURED
            if public_permission(tags):
                why = WHY_SECURED_TAGGED_OPEN
            elif (
                highway not in TRAIL_CLASS_HIGHWAY
                and highway not in ("service", "track")
                and tags.get("name")
                and not _closing_access(tags)
            ):
                why = WHY_NAMED_ROAD
        out.append(
            MilitaryWay(
                osm_id,
                _secured_label(area),
                highway,
                tags.get("name") or "",
                round(_length_m(coords), 1),
                status,
                why,
                _shown_tags(tags),
                round(share, 3),
            )
        )
    return out


# --- Short links between open paths (the owner, 2026-11-20) ------------------------------
#
# The owner, of the side path along Rockville Pike by the Medical Center Metro: "the path in
# front of medical center isn't [routable]". NIH's outline (w42921793) runs to the curb, so
# the side path lies inside it. Its `bicycle=designated` pieces stay open (`WHY_SIGNED`), but
# the two crossings that join them over NIH's entrances (Wilson Ln, the delivery entrance)
# are `footway=crossing bicycle=yes` and were closed, cutting the path into islands. A
# closed way the rule would otherwise leave to a bicycle by its own tags
# (`public_permission`), on a trail-class way, in a run of such ways no longer than
# LINK_MAX_M whose way ends meet ways open to bicycles at two or more nodes, joins open
# paths and leads nowhere inside: it reopens. Secured compounds only: on a base the owner
# closed `bicycle=yes` ways outright (OWNER-DECISIONS 437.2, 437.3), so a base keeps that
# rule until he says otherwise. A link that meets an open way at one node only (a
# sidewalk into the campus) stays closed, as does any way with no bicycle permission of its
# own. Our default, unmeasured: 50 m (about 165 ft), the width of a wide entrance with its
# kerbs, as the trail-crosswalk rule (`routemaker.sidewalks.trail_crossings`) uses.
LINK_MAX_M = 50.0
WHY_LINK = (
    "open: a short link with its own bicycle permission between two open paths (a crossing "
    "over an entrance), not a way inside"
)


def open_links(
    found: Sequence[MilitaryWay],
    node_ids: Mapping[int, Sequence[int]],
    open_nodes: Collection[int],
) -> set[int]:
    """The closed ways of `found` that are short links between open ways (`WHY_LINK`).
    `node_ids` maps a way to its nodes (the candidates' at least); `open_nodes` are the
    nodes of every way open to bicycles, inside an area or out."""
    candidates = {
        m.way_id: m
        for m in found
        if m.closed
        and m.why == WHY_SECURED_TAGGED_OPEN
        and m.highway in TRAIL_CLASS_HIGHWAY
        and m.way_id in node_ids
    }
    parent = {w: w for w in candidates}

    def find(w: int) -> int:
        while parent[w] != w:
            parent[w] = parent[parent[w]]
            w = parent[w]
        return w

    by_node: dict[int, list[int]] = defaultdict(list)
    for way_id in candidates:
        for node in set(node_ids[way_id]):
            by_node[node].append(way_id)
    for ways_here in by_node.values():
        for other in ways_here[1:]:
            parent[find(other)] = find(ways_here[0])
    runs: dict[int, list[int]] = defaultdict(list)
    for way_id in candidates:
        runs[find(way_id)].append(way_id)
    open_nodes = open_nodes if isinstance(open_nodes, (set, frozenset)) else set(open_nodes)
    out: set[int] = set()
    for run in runs.values():
        if sum(candidates[w].length_m for w in run) > LINK_MAX_M:
            continue
        # Only the ways' ends count: a footway that crosses an open road partway along
        # and stops on a closed way inside joins nothing.
        ends = {node_ids[w][i] for w in run if node_ids[w] for i in (0, -1)}
        if len(ends & open_nodes) >= 2:
            out.update(run)
    return out


def with_open_links(found: Sequence[MilitaryWay], links: Collection[int]) -> list[MilitaryWay]:
    """`found` with the ways in `links` open for `WHY_LINK`."""
    return [
        replace(m, status=OPEN, why=WHY_LINK) if m.way_id in links and m.closed else m
        for m in found
    ]


def secured_missing(areas: Sequence[Area]) -> list[str]:
    """The curated compounds (`SECURED_AREAS`) the extract has no area for: deleted
    or renumbered upstream, so not closed until the list is updated. Warned about;
    VALIDATE_SEGMENTS's floors refuse the build."""
    seen = {getattr(area, "osm", "") for area in areas}
    return sorted(set(SECURED_AREAS) - seen)


# --- Working sites closed to bicycles (owner report 2026-10-12; OWNER-DECISIONS 330) --

# The `rm:no_bicycle` reason of a way inside a quarry, a landfill or an industrial area.
WORKS_NO_BICYCLE = "works"
WHY_WORKS = "closed: inside a working site (quarry, landfill, industrial area or airport)"
WHY_WORKS_TAGGED_OPEN = "open: its own access/bicycle tag lets the public ride it"
WHY_WORKS_STREET = (
    "open: a public street or path in an industrial area; owner to check it is public"
)
WHY_WORKS_DC_STREET = (
    "open: a public street in DDOT's Roadway Block records (DC data wins over OSM, "
    "OWNER-DECISIONS 190)"
)
# Access values that keep a way in an industrial area closed, beyond `NO_PUBLIC_ACCESS`:
# a way only for the site's customers, deliveries or own destinations is not a public
# street a rider may use (unclear bike access is closed, OWNER-DECISIONS 330).
WORKS_CLOSING_ACCESS = NO_PUBLIC_ACCESS | frozenset(
    {"destination", "customers", "delivery", "agricultural", "forestry"}
)


def _works_label(area) -> str:
    landuse = getattr(area, "landuse", "") or "works"
    name = getattr(area, "name", "") or getattr(area, "osm", "")
    return f"{name} ({landuse})" if name else landuse


# The classes that are a public street in an industrial area, named or not: a landuse
# outline drawn over a whole business district holds its streets and their sidewalks (the
# v0.7.0 staging rebuild closed 1,188 footways and 111 residential streets in industrial
# areas). Only the site's own drives - service roads, tracks, and an unnamed way of an
# unclear class - close there unless their tags open them. A walkway (`WORKS_WALKWAY`)
# is a street's only when it says so (`works_walkway_open`).
WORKS_PUBLIC_HIGHWAY = frozenset(
    {
        "residential",
        "living_street",
        "tertiary",
        "tertiary_link",
        "secondary",
        "secondary_link",
        "primary",
        "primary_link",
        "trunk",
        "trunk_link",
        "cycleway",
    }
)
WORKS_WALKWAY = frozenset({"footway", "path", "pedestrian"})
# A walkway that is part of a street: its sidewalk or a crossing of it.
WORKS_STREET_FOOTWAY = frozenset({"sidewalk", "crossing"})
WORKS_WALKWAY_KEYS = (*ACCESS_KEYS, "foot")


def works_walkway_open(tags) -> bool:
    """A footway, path or pedestrian way in an industrial area that is public: a street's
    sidewalk or crossing (`footway=sidewalk|crossing`), or tagged open to bicycles or the
    public (`foot`, `bicycle` or `access` yes, designated or permissive), and kept to no
    one by `foot` or any access key (`WORKS_CLOSING_ACCESS`). An untagged walkway between
    a site's buildings is the site's own, and closes (unclear access is closed,
    OWNER-DECISIONS 330)."""
    if any(tags.get(key) in WORKS_CLOSING_ACCESS for key in WORKS_WALKWAY_KEYS):
        return False
    return tags.get("footway") in WORKS_STREET_FOOTWAY or any(
        tags.get(key) in PUBLIC_BICYCLE for key in ("foot", "bicycle", "access")
    )


def works_street(tags) -> bool:
    """A way in an industrial area that is not one of the site's own drives: a street
    of a public class (`WORKS_PUBLIC_HIGHWAY`), a public walkway (`works_walkway_open`),
    or any other named way that is not a service road or a track, public unless its
    tags say otherwise (`access`, `vehicle`, `bicycle` or `motor_vehicle` in
    `WORKS_CLOSING_ACCESS`: no, private, destination, customers ...)."""
    highway = tags.get("highway")
    if highway in WORKS_WALKWAY:
        return works_walkway_open(tags)
    return (
        highway in WORKS_PUBLIC_HIGHWAY
        or (bool(tags.get("name")) and highway not in ("service", "track"))
    ) and not any(tags.get(key) in WORKS_CLOSING_ACCESS for key in ACCESS_KEYS)


def works_open_tags(tags) -> bool:
    """The way's own tags let the public ride it: a bicycle tag that opens it
    (`bicycle=yes|designated|permissive`, which outranks `access`), or, with no bicycle
    tag, `access=yes|permissive` or a cycleway (signed for bicycles by its class) with
    no `access` or `vehicle` key that keeps the public out."""
    if tags.get("bicycle") is not None:
        return tags.get("bicycle") in PUBLIC_BICYCLE
    if _closing_access(tags, ("access", "vehicle")):
        return False
    return tags.get("access") in PUBLIC_ACCESS or tags.get("highway") == "cycleway"


# A bare `highway=track` with at least this much of its length inside a quarry or a
# landfill is one of its haul roads, even when most of it runs outside the mapped
# outline (the Travilah quarry's ways 1379220535 and 1379220571 failed the rebuild of
# 2026-10-16 at under half inside; "err closed on bike access", OWNER-DECISIONS 330).
HAUL_TRACK_MIN_INSIDE_M = 30.0


def _haul_track_in_pit(tags, coords, share: float) -> bool:
    """A track with no tag that opens it, `HAUL_TRACK_MIN_INSIDE_M` or more of it inside
    a quarry or a landfill (`share` of its length)."""
    if tags.get("highway") != "track" or works_open_tags(tags) or public_route(tags):
        return False
    return share * _length_m(coords) >= HAUL_TRACK_MIN_INSIDE_M


def works_closures(
    ways,
    areas: Sequence[Area],
    reopened: Collection[int] = frozenset(),
    skip: Collection[int] = frozenset(),
    dc_streets: Collection[int] = frozenset(),
) -> list[MilitaryWay]:
    """Every highway way inside a working site (`WORKS`: a quarry, a landfill or an
    industrial area), closed or (with the reason) left open (owner report 2026-10-12;
    "err closed on bike access", OWNER-DECISIONS 330). Inside is at least
    INSIDE_FRACTION of the way's length. Open: an override's bicycle permission, a
    numbered public road, a public street DDOT's Roadway Block records hold (`dc_streets`,
    the ways matched to a District block: DC data wins over OSM, OWNER-DECISIONS 190,
    named in OSM or not), a way whose own tags let the public ride it
    (`works_open_tags`), and, in an industrial area only, a public-class street or path,
    or another named way that is not a service road or a track, not kept to
    destinations or customers (`works_street`). Everything else closes: a haul road
    tagged `highway=track` and nothing else among it. `skip` are the ways the military
    and secured rules already judged."""
    if not areas:
        return []
    all_ways = [a for a in areas if getattr(a, "landuse", "") in WORKS_ALL_WAYS]
    industrial = [a for a in areas if getattr(a, "landuse", "") not in WORKS_ALL_WAYS]
    strict = _Shapes(all_ways) if all_ways else None
    lenient = _Shapes(industrial) if industrial else None
    out: list[MilitaryWay] = []
    for osm_id, tags, coords in near(ways, areas):
        highway = tags.get("highway")
        if highway is None or not coords or osm_id in skip:
            continue
        share, area = strict.share(coords) if strict is not None else (0.0, None)
        in_industrial = False
        if share < INSIDE_FRACTION and not _haul_track_in_pit(tags, coords, share):
            share, area = lenient.share(coords) if lenient is not None else (0.0, None)
            if share < INSIDE_FRACTION:
                continue
            in_industrial = True
        if osm_id in reopened and reopened_by_override(tags):
            status, why = OPEN, WHY_OVERRIDE
        elif public_route(tags):
            status, why = OPEN, WHY_PUBLIC_ROUTE
        elif osm_id in dc_streets:
            status, why = OPEN, WHY_WORKS_DC_STREET
        elif works_open_tags(tags):
            status, why = OPEN, WHY_WORKS_TAGGED_OPEN
        elif in_industrial and works_street(tags):
            status, why = OPEN, WHY_WORKS_STREET
        else:
            status, why = CLOSED, WHY_WORKS
        out.append(
            MilitaryWay(
                osm_id,
                _works_label(area),
                highway,
                tags.get("name") or "",
                round(_length_m(coords), 1),
                status,
                why,
                _shown_tags(tags),
                round(share, 3),
            )
        )
    return out


# --- Golf courses closed to bicycles (owner report 2026-10-21; OWNER-DECISIONS 330) ----

# The `rm:no_bicycle` reason of a golf course's cart path, walkway or drive.
GOLF_NO_BICYCLE = "golf"
WHY_GOLF = "closed: inside a golf course (a cart path, walkway or drive)"
WHY_GOLF_CARTPATH = "closed: tagged as a golf cart path"
WHY_GOLF_TAGGED_OPEN = "open: its own access/bicycle tag lets the public ride it"
WHY_GOLF_ROUTE = "open: part of a bicycle or hiking route relation"
WHY_GOLF_TRAIL = "open: a trail that runs on outside the course under the same name"
WHY_GOLF_TRAIL_LINK = "open: an unnamed piece (a bridge, a link) between trail ways"
WHY_GOLF_STREET = "open: a public street or its sidewalk through the course"
WHY_GOLF_DC_STREET = WHY_WORKS_DC_STREET
# The tags that say a way is a cart path wherever it lies: `golf=cartpath` (and the
# older `golf=path`), or `golf_cart=designated` on a path, a drive or a track (a public
# street may carry `golf_cart=yes` where carts share it).
GOLF_CARTPATH = frozenset({"cartpath", "path"})
GOLF_CART_WAY = TRAIL_CLASS_HIGHWAY | {"service", "track"}
# The longest unnamed piece between trail ways that is read as the trail's own bridge or
# link; a longer one that leaves a trail and comes back to it is a cart path's loop.
GOLF_TRAIL_LINK_MAX_M = 100.0
# The trail classes a public trail through a course may be mapped as.
GOLF_TRAIL_HIGHWAY = frozenset({"path", "cycleway", "footway"})
GOLF_STREET_HIGHWAY = WORKS_PUBLIC_HIGHWAY - {"cycleway"}


def golf_cartpath(tags) -> bool:
    """Tagged as a golf course's cart path (`golf=cartpath|path`, or a path, drive or
    track designated for golf carts)."""
    return tags.get("golf") in GOLF_CARTPATH or (
        tags.get("golf_cart") == "designated" and tags.get("highway") in GOLF_CART_WAY
    )


def golf_open_tags(tags) -> bool:
    """The way's own tags let the public ride it: a bicycle tag that opens it
    (`bicycle=yes|designated|permissive`, which outranks `access`), or, with no bicycle
    tag, `access=yes|permissive` with no `vehicle` key against it. Unlike a working
    site's (`works_open_tags`), a cycleway's class alone does not: a cart path is
    sometimes mapped as one."""
    if tags.get("bicycle") is not None:
        return tags.get("bicycle") in PUBLIC_BICYCLE
    if _closing_access(tags, ("access", "vehicle")):
        return False
    return tags.get("access") in PUBLIC_ACCESS


def golf_street(tags) -> bool:
    """A public street through a course, or its sidewalk or crossing: a public-class
    street (`GOLF_STREET_HIGHWAY`) or another named way that is not a service road, a
    track or a trail class, kept to no one by an access key (`WORKS_CLOSING_ACCESS`).
    A course's own drives and walks are none of these."""
    highway = tags.get("highway")
    if highway in WORKS_WALKWAY:
        return tags.get("footway") in WORKS_STREET_FOOTWAY and not any(
            tags.get(key) in WORKS_CLOSING_ACCESS for key in WORKS_WALKWAY_KEYS
        )
    return (
        highway in GOLF_STREET_HIGHWAY
        or (
            bool(tags.get("name"))
            and highway not in ("service", "track")
            and highway not in TRAIL_CLASS_HIGHWAY
        )
    ) and not any(tags.get(key) in WORKS_CLOSING_ACCESS for key in ACCESS_KEYS)


def golf_closures(
    ways,
    areas: Sequence[Area],
    reopened: Collection[int] = frozenset(),
    skip: Collection[int] = frozenset(),
    dc_streets: Collection[int] = frozenset(),
    trail_routes: Collection[int] = frozenset(),
) -> list[MilitaryWay]:
    """Every highway way inside a golf course (`GOLF`, at least INSIDE_FRACTION of its
    length), and every way tagged as a cart path (`golf_cartpath`) wherever it lies,
    closed or (with the reason) left open (owner report 2026-10-21: Woodmont Country
    Club's cart paths drawn as bike paths; "err closed on bike access", OWNER-DECISIONS
    330). Open: an override's bicycle permission, a numbered public road, a street
    DDOT's Roadway Block records hold (`dc_streets`), a way whose own tags let the public
    ride it (`golf_open_tags`), and, unless tagged as a cart path: a way in a bicycle or
    hiking route relation (`trail_routes`), a public trail through the course (a path,
    cycleway or footway whose name a trail outside the course also carries, so a named
    cart path that stays on the course closes), an unnamed trail piece (a bridge, a short
    link, up to GOLF_TRAIL_LINK_MAX_M) both of whose ends meet such a trail, and a public
    street or its sidewalk (`golf_street`). Everything else closes. `skip` are the ways
    the military, secured and works rules already judged."""
    shapes = _Shapes(areas) if areas else None
    found = []
    outside_trail_names: set[str] = set()
    # The vertices of the trails a bridge or a link may join: every named trail outside a
    # course, and (below) the open trails inside one.
    trail_points: set[tuple[float, float]] = set()
    # Away from every course, only a cart path and a named trail are read.
    for osm_id, tags, coords in near(
        ways,
        areas,
        also=lambda tags: golf_cartpath(tags) or tags.get("highway") in GOLF_TRAIL_HIGHWAY,
    ):
        highway = tags.get("highway")
        if highway is None or not coords or osm_id in skip:
            continue
        share, area = shapes.share(coords) if shapes is not None else (0.0, None)
        cartpath = golf_cartpath(tags)
        if share < INSIDE_FRACTION and not cartpath:
            if highway in GOLF_TRAIL_HIGHWAY and tags.get("name"):
                outside_trail_names.add(tags["name"])
                trail_points.update(coords)
            continue
        found.append((osm_id, tags, coords, share, area, cartpath))

    def through_trail(tags) -> bool:
        return tags.get("highway") in GOLF_TRAIL_HIGHWAY and tags.get("name") in outside_trail_names

    for osm_id, tags, coords, _share, _area, cartpath in found:
        if not cartpath and (osm_id in trail_routes or through_trail(tags)):
            trail_points.update(coords)
    out: list[MilitaryWay] = []
    for osm_id, tags, coords, share, area, cartpath in found:
        highway = tags.get("highway")
        if osm_id in reopened and reopened_by_override(tags):
            status, why = OPEN, WHY_OVERRIDE
        elif public_route(tags):
            status, why = OPEN, WHY_PUBLIC_ROUTE
        elif osm_id in dc_streets:
            status, why = OPEN, WHY_GOLF_DC_STREET
        elif golf_open_tags(tags):
            status, why = OPEN, WHY_GOLF_TAGGED_OPEN
        elif cartpath:
            status, why = CLOSED, WHY_GOLF_CARTPATH
        elif osm_id in trail_routes:
            status, why = OPEN, WHY_GOLF_ROUTE
        elif through_trail(tags):
            status, why = OPEN, WHY_GOLF_TRAIL
        elif (
            highway in GOLF_TRAIL_HIGHWAY
            and not tags.get("name")
            and coords[0] in trail_points
            and coords[-1] in trail_points
            and _length_m(coords) <= GOLF_TRAIL_LINK_MAX_M
        ):
            status, why = OPEN, WHY_GOLF_TRAIL_LINK
        elif golf_street(tags):
            status, why = OPEN, WHY_GOLF_STREET
        else:
            status, why = CLOSED, WHY_GOLF
        if area is not None and share >= INSIDE_FRACTION:
            site = getattr(area, "name", "") or getattr(area, "osm", "") or "golf course"
        else:
            site = "golf cart path"
        out.append(
            MilitaryWay(
                osm_id,
                site,
                highway,
                tags.get("name") or "",
                round(_length_m(coords), 1),
                status,
                why,
                _shown_tags(tags),
                round(share, 3),
            )
        )
    return out


# --- Farm and forest tracks closed to bicycles (owner report 2026-10-21; OWNER-DECISIONS
# 330) ---------------------------------------------------------------------------------

# The `rm:no_bicycle` reason of a track with nothing that says the public may use it.
TRACK_NO_BICYCLE = "track"
WHY_TRACK = "closed: a farm or forest track with no sign it is public"
WHY_TRACK_TAGGED_OPEN = "open: its own access/bicycle tag lets the public ride it"
WHY_TRACK_PARK = "open: mostly inside a park or protected area"
WHY_TRACK_ROUTE = "open: part of a bicycle or hiking route relation"
WHY_TRACK_NAMED = "open: named, so possibly a public dirt road or a trail; owner to check"
# A `motor_vehicle` value that makes a track a road the public may drive, and so ride.
PUBLIC_MOTOR_VEHICLE = frozenset({"yes", "permissive", "designated"})


# The `access` / `vehicle` values that already keep a bicycle off a track (or keep it to
# those with a right to be there), under the tag rules: the public kept out
# (`NO_PUBLIC_ACCESS`), and what upstream closes outright (agricultural, forestry, ...).
TRACK_CLOSED_ACCESS = NO_PUBLIC_ACCESS | ACCESS_CLOSES
# The `bicycle` values that already close a track or keep it to those with a right to be
# there (the map hides them as private, `routemaker.facility`).
TRACK_CLOSED_BICYCLE = frozenset({"no", "private", "permit", "residents", "use_sidepath"})


def track_closed_by_tags(tags) -> bool:
    """The track's own tags already speak against a bicycle: a bicycle tag that closes it
    (`TRACK_CLOSED_BICYCLE`), or, with no bicycle tag that opens it, an `access` or
    `vehicle` value in `TRACK_CLOSED_ACCESS`. The tag rules (the map's private reading,
    upstream's access tables) have it already. Any other bicycle value (`dismount`,
    `unknown`) is judged here like no tag at all."""
    bicycle = tags.get("bicycle")
    if bicycle in TRACK_CLOSED_BICYCLE:
        return True
    if bicycle in PUBLIC_BICYCLE:
        return False
    return any(tags.get(key) in TRACK_CLOSED_ACCESS for key in ("access", "vehicle"))


def track_open_tags(tags) -> bool:
    """The track's own tags let the public ride it: a bicycle tag that opens it
    (`bicycle=yes|designated|permissive`, which outranks the rest), or, with no bicycle
    tag, `access`, `vehicle` or `motor_vehicle` yes or permissive (`motor_vehicle` also
    designated). A foot permission alone does not: walkers welcome says nothing of bicycles."""
    if tags.get("bicycle") is not None:
        return tags.get("bicycle") in PUBLIC_BICYCLE
    return (
        tags.get("access") in PUBLIC_ACCESS
        or tags.get("vehicle") in PUBLIC_ACCESS
        or tags.get("motor_vehicle") in PUBLIC_MOTOR_VEHICLE
    )


def track_closures(
    ways,
    park_areas: Sequence[Area],
    reopened: Collection[int] = frozenset(),
    skip: Collection[int] = frozenset(),
    trail_routes: Collection[int] = frozenset(),
) -> list[MilitaryWay]:
    """Every `highway=track` (OSM's farm or forest road) the tag rules leave open,
    closed or (with the reason) left open (owner report 2026-10-21: farm tracks around
    Dickerson and Barnesville "likely private roads that we can't legally use"; "err
    closed on bike access", OWNER-DECISIONS 330). Open: an override's bicycle permission,
    a numbered public road, a track whose own tags let the public ride it
    (`track_open_tags`), one at least INSIDE_FRACTION of whose length lies in a park or
    protected area the public may enter (`park_areas`: county, state and national parks,
    nature reserves; not private land under an easement, `public_land`), a
    way in a bicycle or hiking route relation (`trail_routes`), and a named track (a
    public dirt road, or a trail on an old farm road). Everything else closes. A track
    whose `access`, `vehicle` or `bicycle` already keeps the public off
    (`NO_PUBLIC_ACCESS`, or upstream's agricultural and forestry) is the tag rules'
    and is not listed; `skip` are the ways the area rules already judged."""
    public = [area for area in park_areas if getattr(area, "public", True)]
    shapes = None
    out: list[MilitaryWay] = []
    for osm_id, tags, coords in ways:
        if tags.get("highway") != "track" or not coords or osm_id in skip:
            continue
        if track_closed_by_tags(tags):
            continue
        share, area = (0.0, None)
        if osm_id in reopened and reopened_by_override(tags):
            status, why = OPEN, WHY_OVERRIDE
        elif public_route(tags):
            status, why = OPEN, WHY_PUBLIC_ROUTE
        elif track_open_tags(tags):
            status, why = OPEN, WHY_TRACK_TAGGED_OPEN
        elif osm_id in trail_routes:
            status, why = OPEN, WHY_TRACK_ROUTE
        elif tags.get("name"):
            status, why = OPEN, WHY_TRACK_NAMED
        else:
            # Built on the first track that needs it: most of a region's tracks are
            # opened by their tags or name first, or the extract holds no park at all.
            if shapes is None and public:
                shapes = _Shapes(public)
            share, area = shapes.share(coords) if shapes is not None else (0.0, None)
            if share >= INSIDE_FRACTION:
                status, why = OPEN, WHY_TRACK_PARK
            else:
                status, why = CLOSED, WHY_TRACK
        place = (getattr(area, "name", "") or getattr(area, "osm", "")) if area else ""
        out.append(
            MilitaryWay(
                osm_id,
                place or ("park" if why == WHY_TRACK_PARK else "track"),
                "track",
                tags.get("name") or "",
                round(_length_m(coords), 1),
                status,
                why,
                _shown_tags(tags),
                round(share, 3),
            )
        )
    return out


# --- ATV and off-road motorcycle trails: shared with off-road vehicles ----------------
#
# A `highway=path` mapped for ATVs and off-road motorcycles (`atv` and `motorcycle` yes or
# designated) with no bicycle tag that opens it. On the 2026-12-24 trial map: 508 ways, 853
# mi, nearly all in southern West Virginia and almost certainly the Hatfield-McCoy trail
# system, which lists mountain biking, hiking and horseback riding among its uses beside ATVs
# (American Trails, https://www.americantrails.org/resources/hatfield-mccoy-regional-recreation-area-west-virginia).
# So riding is legal; the owner, 2026-12-24: "Bikes and off road vehicles don't mix that
# well", then "So maybe we could include them with a warning". They are open to the Mountain
# Bike ride type alone (`pipeline.trail_closures.mtb_graph_keeps`), closed on every other
# graph, and a route on one is warned "Shared with ATVs and dirt bikes. A trail permit may be
# required." (`routemaker.hazards.ATV`): W. Va. Code 20-14-8(a) says "a person" needs a permit,
# and whether a cyclist does is unconfirmed. `atv` alone is not enough: a community's golf-cart
# paths in Caroline County, Maryland, carry `atv=yes` with no motorcycle tag and stay open.
# Only `highway=path`: a track, service road or street with ATV tags is left to the other
# rules (Virginia's ATV tracks are `bicycle=designated`).

# The `rm:no_bicycle` reason of an ATV and off-road motorcycle trail.
ATV_NO_BICYCLE = "atv"
WHY_ATV = "closed but to Mountain Bike rides: shared with off-road vehicles (the owner's choice)"
WHY_ATV_ROUTE = "open: part of a bicycle route relation"
# The `atv` / `motorcycle` values that mark a path built for them.
ATV_MOTOR_VALUES = frozenset({"yes", "designated"})


def atv_trail(tags) -> bool:
    """A `highway=path` mapped for ATVs and off-road motorcycles (`atv` and `motorcycle`
    yes or designated)."""
    return (
        tags.get("highway") == "path"
        and bool(_values(tags.get("atv")) & ATV_MOTOR_VALUES)
        and bool(_values(tags.get("motorcycle")) & ATV_MOTOR_VALUES)
    )


def _values(value) -> set[str]:
    """A tag's values, lowercased, split on ';'."""
    return {part.strip().lower() for part in str(value or "").split(";") if part.strip()}


def _atv_shown_tags(tags) -> str:
    shown = " ".join(f"{k}={tags[k]}" for k in ("atv", "motorcycle") if tags.get(k) is not None)
    return " ".join(part for part in (_shown_tags(tags), shown) if part)


def atv_closures(
    ways,
    reopened: Collection[int] = frozenset(),
    skip: Collection[int] = frozenset(),
    bicycle_routes: Collection[int] = frozenset(),
) -> list[MilitaryWay]:
    """Every ATV and off-road motorcycle trail (`atv_trail`) the tag rules leave open,
    closed to all but the Mountain Bike ride type or (with the reason) left open: shared with
    off-road vehicles, the owner's choice of 2026-12-24. Open: an
    override's bicycle permission, a bicycle tag that opens it
    (`bicycle=yes|designated|permissive`), and a way in a bicycle route relation
    (`bicycle_routes`). A trail whose own `access`, `vehicle` or `bicycle` already keeps
    the public off is the tag rules' and is not listed; `skip` are the ways the area rules
    already judged."""
    out: list[MilitaryWay] = []
    for osm_id, tags, coords in ways:
        if not atv_trail(tags) or not coords or osm_id in skip:
            continue
        if track_closed_by_tags(tags):
            continue
        if osm_id in reopened and reopened_by_override(tags):
            status, why = OPEN, WHY_OVERRIDE
        elif any(tags.get(key) in PUBLIC_BICYCLE for key in BICYCLE_KEYS) or (
            tags.get("access") in PUBLIC_ACCESS and tags.get("bicycle") is None
        ):
            status, why = OPEN, WHY_TRACK_TAGGED_OPEN
        elif osm_id in bicycle_routes:
            status, why = OPEN, WHY_ATV_ROUTE
        else:
            status, why = CLOSED, WHY_ATV
        out.append(
            MilitaryWay(
                osm_id,
                tags.get("name") or "ATV trail",
                "path",
                tags.get("name") or "",
                round(_length_m(coords), 1),
                status,
                why,
                _atv_shown_tags(tags),
                0.0,
            )
        )
    return out


# --- National Park Service units: 36 CFR 4.30 ------------------------------------------
#
# Federal law, not a choice of ours. 36 CFR 4.30(a): "The use of a bicycle is permitted on
# park roads and in parking areas that are otherwise open for motor vehicle use by the
# public"; (b)-(d): elsewhere (a trail, an administrative road) only on a route the park has
# designated for bicycles. OSM rarely tags a park's trails or fire roads `bicycle=no`, so the
# tag rules left them open (Shenandoah's Skyland Fire Road up Bushytop, the Fork Mountain and
# Blakey Ridge fire roads).
#
# A pending rule, checked 2026-12-13 (recheck before each release, docs/OPERATIONS.md): the
# Service's proposed rule "Bicycle Use in Park Areas" (Federal Register document 2026-17902,
# 1 September 2026; comments closed 2 November 2026; no final rule known as of 2026-12-13)
# would make it easier for a park to designate service roads, paths and, under conditions,
# natural-surface trails for bicycles. It leaves Class 2 e-bikes out and Wilderness as it is.
# It does not change the test here (open to the public's cars, or designated), but a park's
# designations may change soon: a new one goes in `NPS_PARK_RULES` with its source.
#
# Paved stays as the other rules leave it (the owner, 2026-12-13: "Leave paved roads
# untouched"): a way with a hard surface is never judged, whatever its class, and neither is
# a footway or pedestrian way with no surface (mostly sidewalks). Judged: an unpaved way, and
# a path, track or bridleway with no surface ("err closed on bike access").

# The `rm:no_bicycle` reason of a way the NPS rule closes.
NPS_NO_BICYCLE = "nps_unpaved"
NPS_RULE = "36 CFR 4.30"
NPS_RULE_URL = "https://www.ecfr.gov/current/title-36/chapter-I/part-4/section-4.30"
# The pending rule (above), for the docs and the dry run.
NPS_PENDING_RULE = (
    "NPS proposed rule 'Bicycle Use in Park Areas', Federal Register 2026-17902 "
    "(1 Sept 2026; comments closed 2 Nov 2026; no final rule known as of 2026-12-13)"
)
WHY_NPS = (
    "closed: unpaved, or a trail, in a National Park Service unit and not designated for "
    "bicycles (36 CFR 4.30)"
)
WHY_NPS_UNPAVED_ROAD = (
    "closed: an unpaved road in a park whose own rule closes every unpaved road to "
    "bicycles (36 CFR 4.30; the park's published rule)"
)
WHY_NPS_UNPAVED_PARKING = (
    "closed: an unpaved parking area in a park whose own rule allows bicycles on its paved "
    "areas only (36 CFR 4.30; the park's published rule)"
)
WHY_NPS_NCR_NOT_PUBLIC = (
    "closed: NPS NCR road data: not open to public (no public vehicles, authorized vehicles "
    "only, or closed), and not designated for bicycles (36 CFR 4.30)"
)
WHY_NPS_TAGGED_OPEN = (
    "open: its own bicycle tag (a road's designated; a trail's yes, designated or permissive)"
)
WHY_NPS_CYCLEWAY = "open: a cycleway, a route built and designated for bicycles"
WHY_NPS_ROUTE = "open: part of a bicycle route relation"
WHY_NPS_PUBLIC_ROAD = (
    "open: an unpaved park road open to the public's motor vehicles (36 CFR 4.30(a))"
)
WHY_NPS_PARKING = "open: a parking area's aisle, open to the public's cars (36 CFR 4.30(a))"
WHY_NPS_NCR_PUBLIC = "open: NPS NCR road data: open to public (36 CFR 4.30(a))"
WHY_NPS_NCR_BIKES = (
    "open: NPS NCR road data: no public vehicles, open to pedestrians and bicycles (designated)"
)
# A park's designated route (`NPS_PARK_RULES`), and a preserve's designated off-road vehicle
# trail; the park, the route and the source follow the prefix.
WHY_NPS_PARK_ROUTE = "open: a route the park designates for bicycles"
WHY_NPS_PRESERVE_ORV = (
    "open: a designated off-road vehicle trail, which the preserve opens to bicycles"
)
# A preserve's unnamed track, read as one of its ORV trails (`NpsParkRule.unnamed_tracks`).
WHY_NPS_PRESERVE_TRACK = "open: Big Cypress ORV trail (preserve designation)"
# A South Florida Water Management District levee or canal-bank road (`nps_sfwmd_levee`).
WHY_NPS_SFWMD_LEVEE = "open: SFWMD levee, open to bicycles (owner 2026-12-13)"
# The owner, 2026-12-13: "Cyclists can follow the levees built and maintained by the South
# Florida Water Management District and used by the Florida Trail to connect to Lake
# Okeechobee."
SFWMD_LEVEE_SOURCE = "https://floridahikes.com/biking-the-florida-trail/"

# The open reasons, by kind, for the dry run's before/after table
# (scripts/analysis/nps_closures_count.py): which source opened the way.
NPS_OPEN_KINDS = (
    ("NCR public", (WHY_NPS_NCR_PUBLIC,)),
    ("NCR bikes", (WHY_NPS_NCR_BIKES,)),
    ("tags", (WHY_NPS_TAGGED_OPEN, WHY_NPS_CYCLEWAY)),
    ("route", (WHY_NPS_ROUTE,)),
    ("park table", (WHY_NPS_PARK_ROUTE,)),
    ("preserve ORV", (WHY_NPS_PRESERVE_ORV,)),
    ("preserve ORV track", (WHY_NPS_PRESERVE_TRACK,)),
    ("SFWMD levee", (WHY_NPS_SFWMD_LEVEE,)),
    ("cars-open OSM", (WHY_NPS_PUBLIC_ROAD, WHY_NPS_PARKING)),
    ("override", (WHY_OVERRIDE,)),
)


def nps_open_kind(why: str) -> str | None:
    """The kind of an open reason (`NPS_OPEN_KINDS`), or None for a closed one."""
    for kind, prefixes in NPS_OPEN_KINDS:
        if any(why.startswith(prefix) for prefix in prefixes):
            return kind
    return None


# The trail classes judged with no `surface` ("err closed"); a footway or pedestrian way with
# none is mostly a sidewalk, and is left to the other rules.
NPS_SILENT_TRAIL_HIGHWAY = frozenset({"path", "track", "bridleway"})
# A walkway that is part of a road: its crosswalk (`footway=crossing`) is ridden on the
# road's own surface.
NPS_ROAD_FOOTWAY = frozenset({"crossing"})
# The classes that are a public road when no access key keeps the public's cars off.
NPS_PUBLIC_ROAD_HIGHWAY = WORKS_PUBLIC_HIGHWAY - {"cycleway"} | {"unclassified"}
# `access` / `vehicle` / `motor_vehicle` values that keep the public's motor vehicles off a
# road: a gated fire road or an administrative road is no "park road open for motor vehicle
# use by the public".
NPS_CLOSED_TO_CARS = TRACK_CLOSED_ACCESS | frozenset(
    {"no", "destination", "delivery", "official", "emergency", "permit"}
)
# Bicycle values that open a trail here (4.30: designated for bicycles). A park road (a judged
# way not of a trail class, `NPS_TRAIL_HIGHWAY`: a fire road is a track or a service road) opens
# by its own tag only with `designated`: designation is the legal test, and OSM's `bicycle=yes`
# on a fire road (Shenandoah's Red Gate Fire Road) is no designation.
NPS_OPEN_BICYCLE = PUBLIC_BICYCLE
NPS_ROAD_OPEN_BICYCLE = frozenset({"designated"})
# A way under INSIDE_FRACTION inside a unit that leads into it (an end inside) is judged all the
# same when at least this much of it lies inside (our default, unmeasured): Fork Mountain Fire
# Road, mostly outside Shenandoah, stayed open. A way that only clips a unit (both ends outside)
# is not. A way cannot be split, so one judged this way closes whole.
NPS_INSIDE_MIN_M = 100.0
# The classes an NCR "open to public" record may open: the road it describes. A trail that
# runs beside a park road (a path along Beach Drive or Park Central Road) lies within the
# match distance of the road's line but is not that road (PR 1699 review).
NPS_TRAIL_HIGHWAY = frozenset({"path", "footway", "bridleway", "pedestrian", "cycleway", "steps"})
NPS_NCR_ROAD_HIGHWAY = (NPS_PUBLIC_ROAD_HIGHWAY | {"road", "service", "track"}) - NPS_TRAIL_HIGHWAY

# Units that are a trail's corridor, by OSM name (lower case): only the trail itself is the
# Service's there, the land around it is a state park's, a national forest's or private
# (the owner: state park and national forest land must not be affected; PR 1699 review). A
# way is the trail when its name, or a hiking route relation's, holds one of the words.
NPS_TRAIL_CORRIDOR_UNITS: dict[str, tuple[str, ...]] = {
    "appalachian national scenic trail": ("appalachian trail", "appalachian national scenic"),
}

# What the NPS National Capital Region's road data (`pipeline.nps_roads`) says of the road a
# way lies along: open to the public's cars, closed to them but designated for pedestrians
# and bicycles, or not public. "Unknown" and "Other" are not recorded: the OSM tags decide.
NCR_PUBLIC = "public"
NCR_BIKES = "bikes"
NCR_NOT_PUBLIC = "not_public"


@dataclass(frozen=True)
class NpsRoute:
    """A route a park designates for bicycles, as its own page names it: a way whose OSM name
    holds one of `names` (lower case) and whose middle lies in one of `boxes` (west, south,
    east, north), so the same name elsewhere does not match. With `within`, (lon, lat,
    metres), only a way every point of which lies that close to the point opens: a way cannot
    be split, so one that runs past the limit stays closed (err closed)."""

    label: str
    names: tuple[str, ...]
    boxes: tuple[tuple[float, float, float, float], ...]
    within: tuple[float, float, float] | None = None

    def matches(self, tags, coords) -> bool:
        name = (tags.get("name") or "").lower()
        if not name or not any(word in name for word in self.names):
            return False
        lon, lat = coords[len(coords) // 2]
        if not any(w <= lon <= e and s <= lat <= n for w, s, e, n in self.boxes):
            return False
        if self.within is None:
            return True
        from routemaker.geo import haversine_lonlat

        anchor_lon, anchor_lat, metres = self.within
        return all(haversine_lonlat((x, y), (anchor_lon, anchor_lat)) <= metres for x, y in coords)


@dataclass(frozen=True)
class NpsParkRule:
    """One park's published bicycle rule, read from its own page (`url`) on `checked`.

    `kind` is "park" or "preserve". A national preserve allows more uses than a park, so
    its table may open more (`orv_trails`), but 36 CFR 4.30 applies all the same: a route
    opens only where the preserve designates it. `closes_unpaved_roads`: the park's rule
    closes every unpaved road, the ones open to cars included. `routes`: the routes it
    designates for bicycles, by name. `orv_trails`: the preserve's designated off-road
    vehicle trails are open to bicycles too (`nps_orv_trail` finds them)."""

    name: str
    kind: str
    url: str
    checked: str
    closes_unpaved_roads: bool = False
    routes: tuple[NpsRoute, ...] = ()
    orv_trails: bool = False
    # Every unnamed `highway=track` is one of the preserve's ORV trails, with the decision's
    # source and the date it was checked ("" for none).
    unnamed_tracks: str = ""
    unnamed_tracks_checked: str = ""
    # Trails that stay closed whatever the above opens: a way so named, or in a hiking route
    # relation so named (lower-case words).
    keep_closed: tuple[str, ...] = ()
    # The South Florida Water Management District's levees and canal-bank roads open
    # (`nps_sfwmd_levee`), the Florida Trail's levee sections too: the source, and the date
    # it was checked ("" for none).
    sfwmd_levees: str = ""
    sfwmd_levees_checked: str = ""
    note: str = ""


# Shenandoah's Rapidan Fire Road leaves Skyline Drive by its gate south of Big Meadows (OSM's
# "Rapidan Road" ways 20391812/20391813 at the drive, then "Rapidan Fire Road"); the park
# allows "approximately one mile", to a signed turnaround.
_RAPIDAN_GATE = (-78.4398, 38.5169)
_MILE_M = 1609.344

# Each park's own rule, by the unit's OSM name (lower case), each page read 2026-12-13. The
# place to add a park's new designations (the pending rule above may bring some).
NPS_PARK_RULES: dict[str, NpsParkRule] = {
    "shenandoah national park": NpsParkRule(
        name="Shenandoah National Park",
        kind="park",
        url="https://www.nps.gov/shen/planyourvisit/biking.htm",
        checked="2026-12-13",
        # "permitted along Skyline Drive and on all paved areas"; trails, grassy areas and
        # unpaved roads are not, but for the Rapidan Fire Road.
        closes_unpaved_roads=True,
        routes=(
            NpsRoute(
                "Rapidan Fire Road, about one mile from Skyline Drive at Big Meadows",
                ("rapidan fire road", "rapidan road"),
                ((-78.50, 38.45, -78.30, 38.60),),
                within=(*_RAPIDAN_GATE, _MILE_M),
            ),
        ),
        note="Rapidan Fire Road only for its first mile or so from Big Meadows: a way that "
        "runs past a mile from the gate stays closed (it cannot be split).",
    ),
    "everglades national park": NpsParkRule(
        name="Everglades National Park",
        kind="park",
        url="https://www.nps.gov/ever/planyourvisit/bicycling.htm",
        checked="2026-12-13",
        # The page: "main park roads, the Shark Valley tram road, the Old Ingraham Highway,
        # the Long Pine Key Nature Trail, and the Snake Bight and Rowdy Bend trails"; the
        # last three "not currently maintained", still listed. Main park roads are paved.
        routes=(
            NpsRoute(
                "Everglades' listed bike routes",
                (
                    "shark valley",
                    "old ingraham",
                    "long pine key",
                    "snake bight",
                    "rowdy bend",
                ),
                ((-81.20, 25.00, -80.30, 25.85),),
            ),
        ),
        sfwmd_levees=SFWMD_LEVEE_SOURCE,
        sfwmd_levees_checked="2026-12-13",
    ),
    "big cypress national preserve": NpsParkRule(
        name="Big Cypress National Preserve",
        kind="preserve",
        url="https://www.nps.gov/bicy/planyourvisit/bicycling.htm",
        checked="2026-12-13",
        # The page: the Fire Prairie Trail, Bear Island Grade, Nobles Grade, "established
        # roads" (open to cars: 4.30(a) here) and the designated off-road vehicle trails.
        routes=(
            NpsRoute(
                "Big Cypress' listed bike routes",
                ("fire prairie", "bear island grade", "nobles grade"),
                ((-81.60, 25.60, -80.80, 26.40),),
            ),
        ),
        orv_trails=True,
        # The owner, 2026-12-13 (PR 1699), answering "open all of Big Cypress's unnamed
        # tracks as ORV trails, but keep the Florida Trail closed": yes. Named ways (the
        # L-28 Interceptor levee) are left to the rule.
        unnamed_tracks="owner decision 2026-12-13 (PR 1699), from "
        "https://www.nps.gov/bicy/planyourvisit/bicycling.htm (designated ORV trails)",
        unnamed_tracks_checked="2026-12-13",
        keep_closed=("florida trail", "blue trail", "yellow trail", "red trail"),
        sfwmd_levees=SFWMD_LEVEE_SOURCE,
        sfwmd_levees_checked="2026-12-13",
        note="Designated ORV trails are found by their OSM tags (atv, motor_vehicle, ohv or "
        "4wd_only designated/yes/permissive), an ORV route relation, or a name with 'ORV' "
        "or 'Grade'; the Service publishes no ORV trail layer we could find (2026-12-13), and "
        "keeps its secondary ORV trails closed, which OSM may not show.",
    ),
    # North Carolina to Florida, each page read 2027-01-02. A park whose rule is 4.30 as it
    # stands (its roads and parking areas open to cars, and no trail) needs no entry: the Blue
    # Ridge Parkway ("No trails or administrative roads"), Kings Mountain, Cowpens, Ninety Six,
    # Moores Creek, Fort Pulaski, Canaveral, Biscayne, De Soto, Carl Sandburg and others. Nor do
    # Congaree and Kennesaw Mountain, which allow paved roads only: their unpaved roads are
    # gated ones, closed already, and the strict flag would reach a county's gravel road that an
    # outline takes in. The Chattahoochee's designated routes are tagged for bicycles in OSM.
    "great smoky mountains national park": NpsParkRule(
        name="Great Smoky Mountains National Park",
        kind="park",
        url="https://www.nps.gov/grsm/learn/management/compendium.htm",
        checked="2027-01-02",
        # "When closed seasonally to motor vehicles, remain open" to bicycles: these roads. And
        # the Gatlinburg and Oconaluftee River trails, and the graveled parts of the Deep Creek
        # and Indian Creek trails.
        routes=(
            NpsRoute(
                "the park roads open to bicycles when closed to cars for the season",
                (
                    "heintooga",
                    "kuwohi road",
                    "clingmans dome road",
                    "forge creek road",
                    "balsam mountain road",
                    "straight fork road",
                    "little greenbrier road",
                    "parson branch road",
                    "rich mountain road",
                    "roaring fork motor nature trail",
                    "upper tremont road",
                    "cades cove loop",
                ),
                ((-84.01, 35.42, -83.03, 35.85),),
            ),
            NpsRoute(
                "the Gatlinburg and Oconaluftee River trails",
                ("gatlinburg trail", "oconaluftee river trail"),
                ((-84.01, 35.42, -83.03, 35.85),),
            ),
            NpsRoute(
                "the graveled parts of the Deep Creek and Indian Creek trails",
                ("deep creek trail", "indian creek trail"),
                ((-83.48, 35.45, -83.38, 35.54),),
            ),
        ),
        note="Past their gravel OSM tags the Deep Creek and Indian Creek trails bicycle=no (read "
        "2027-01-02), which this table never reopens.",
    ),
    "cape lookout national seashore": NpsParkRule(
        name="Cape Lookout National Seashore",
        kind="park",
        url="https://www.nps.gov/calo/planyourvisit/ferry.htm",
        checked="2027-01-02",
        # "Bicycle use is allowed on North Core Banks and South Core Banks, on designated
        # routes open for off-road motor vehicle use".
        # OSM names the islands' sand road and its beach ramps, and gives them no vehicle tag.
        orv_trails=True,
        routes=(
            NpsRoute(
                "the off-road vehicle routes of Core Banks",
                ("back road", "ramp"),
                ((-76.56, 34.57, -76.35, 34.83),),
            ),
        ),
    ),
    "cumberland island national seashore": NpsParkRule(
        name="Cumberland Island National Seashore",
        kind="park",
        url="https://www.nps.gov/cuis/planyourvisit/biking.htm",
        checked="2027-01-02",
        # "Bikes can be ridden on roads that are not marked private", "north on the main park
        # road" (Grand Avenue, which the wilderness outline covers), on no trail, and nowhere
        # else in the wilderness: the other roads named here are south of it.
        routes=(
            NpsRoute(
                "Cumberland Island's main road",
                ("grand avenue",),
                ((-81.50, 30.71, -81.40, 30.98),),
            ),
            NpsRoute(
                "Cumberland Island's roads south of the wilderness",
                ("coleman avenue", "stafford beach road", "old house road"),
                ((-81.50, 30.71, -81.40, 30.815),),
            ),
        ),
        note="The beach between Dungeness and Sea Camp is open to bicycles; "
        "no way is mapped there.",
    ),
    "chickamauga and chattanooga national military park": NpsParkRule(
        name="Chickamauga and Chattanooga National Military Park",
        kind="park",
        url="https://www.nps.gov/chch/learn/management/superintendents-compendium.htm",
        checked="2027-01-02",
        routes=(
            NpsRoute(
                "Chickamauga's administrative roads open to bicycles",
                (
                    "dalton ford",
                    "thedford ford",
                    "dyer service",
                    "mullis",
                    "snodgrass",
                    "vittetoe",
                ),
                ((-85.30, 34.88, -85.20, 34.96),),
            ),
        ),
        note="Its Green Trail is open only from the visitor center to Glenn-Kelly Road, which OSM "
        "does not mark off, so it stays closed (err closed). Lookout Mountain's outline is "
        "mapped as a plain park, so nothing is judged there.",
    ),
}

# The tags that mark an off-road vehicle trail open to such vehicles.
NPS_ORV_KEYS = ("atv", "motor_vehicle", "ohv", "4wd_only")
NPS_ORV_VALUES = frozenset({"designated", "yes", "permissive"})
_ORV_NAME = re.compile(r"\b(orv|grade)\b", re.IGNORECASE)


def nps_orv_trail(osm_id: int, tags, orv_routes: Collection[int] = frozenset()) -> bool:
    """An off-road vehicle trail as OSM shows one: an ORV key designated, yes or permissive
    (`NPS_ORV_KEYS`), a member of an ORV route relation (`orv_routes`), or a name with "ORV"
    or "Grade" in it (Big Cypress' trails are grades)."""
    return (
        any(tags.get(key) in NPS_ORV_VALUES for key in NPS_ORV_KEYS)
        or osm_id in orv_routes
        or bool(_ORV_NAME.search(tags.get("name") or ""))
    )


_LEVEE_NAME = re.compile(r"^L-\d+|levee|interceptor", re.IGNORECASE)
SFWMD_NAMES = ("south florida water management district", "sfwmd")


def nps_sfwmd_levee(tags) -> bool:
    """A South Florida Water Management District levee or canal-bank road, as the way's own
    tags show one: a name that starts "L-<number>" or holds "Levee" or "Interceptor" (the
    L-28 Interceptor), an `operator` or `owner` naming the District, or `man_made=dyke` or
    `embankment=levee` on the way. A dyke mapped as its own way under the road is not read
    (the way is not split by it)."""
    name = tags.get("name") or ""
    ref = tags.get("ref") or ""
    if _LEVEE_NAME.search(name) or _LEVEE_NAME.search(ref):
        return True
    if any(
        any(word in (tags.get(key) or "").lower() for word in SFWMD_NAMES)
        for key in ("operator", "owner")
    ):
        return True
    return tags.get("man_made") == "dyke" or tags.get("embankment") == "levee"


def nps_park_rule(area) -> NpsParkRule | None:
    """The park's own rule (`NPS_PARK_RULES`), by the unit's OSM name."""
    return NPS_PARK_RULES.get((getattr(area, "name", "") or "").strip().lower())


def nps_unpaved(tags) -> bool:
    """Unpaved, as far as the tags say: a `surface` that is no hard surface
    (`routemaker.surfaces.is_paved_surface`: gravel, fine gravel, compacted, dirt, ground,
    grass, sand, `unpaved`...), or, with no `surface`, a `tracktype` other than grade1.
    A way with neither is not called unpaved here (a trail is judged by its class)."""
    from routemaker import surfaces

    surface = tags.get("surface")
    if surface:
        return not surfaces.is_paved_surface(surface)
    tracktype = tags.get("tracktype")
    return bool(tracktype) and tracktype != "grade1"


def nps_candidate(tags) -> bool:
    """A way the NPS rule judges: an unpaved way of any class (`nps_unpaved`), or a path,
    track or bridleway with no `surface` (`NPS_SILENT_TRAIL_HIGHWAY`, err closed). Never a
    way with a hard surface, whatever its class (paved roads, paths and footways stay as the
    other rules leave them), a way with no surface whose `tracktype` is grade1 (paved), a
    footway or pedestrian way with no surface (mostly sidewalks), or a crosswalk."""
    from routemaker import surfaces

    highway = tags.get("highway")
    if highway is None or highway in CLOSED_CLASSES:
        return False
    if tags.get("footway") in NPS_ROAD_FOOTWAY:
        return False
    surface = tags.get("surface")
    if surface and surfaces.is_paved_surface(surface):
        return False
    if not surface and tags.get("tracktype") == "grade1":
        # A grade1 track is paved ("solid, usually a paved or heavily compacted hardcore
        # surface"): left as the other rules leave it (PR 1699 review).
        return False
    if nps_unpaved(tags):
        return True
    return not surface and highway in NPS_SILENT_TRAIL_HIGHWAY


def nps_public_road(tags) -> bool:
    """An unpaved road 4.30(a) leaves open: a public road class (`NPS_PUBLIC_ROAD_HIGHWAY`)
    or a numbered public road, or a service road or track whose own `motor_vehicle`,
    `vehicle` or `access` lets the public drive it, and no `access`, `vehicle` or
    `motor_vehicle` value that keeps the public's cars off (`NPS_CLOSED_TO_CARS`: a gated fire
    road, an administrative road)."""
    highway = tags.get("highway")
    if any(tags.get(key) in NPS_CLOSED_TO_CARS for key in ("access", "vehicle", "motor_vehicle")):
        return False
    if highway in NPS_PUBLIC_ROAD_HIGHWAY or public_route(tags):
        return True
    if highway in ("service", "track"):
        return (
            tags.get("motor_vehicle") in PUBLIC_MOTOR_VEHICLE
            or tags.get("vehicle") in PUBLIC_ACCESS
            or tags.get("access") in PUBLIC_ACCESS
        )
    return False


def nps_parking(tags) -> bool:
    """A parking area's aisle (`service=parking_aisle`) no access key keeps the public's
    cars off: 4.30(a) lets a bicycle use it, gravel or not, in every park."""
    return (
        tags.get("highway") == "service"
        and tags.get("service") == "parking_aisle"
        and not any(
            tags.get(key) in NPS_CLOSED_TO_CARS for key in ("access", "vehicle", "motor_vehicle")
        )
    )


def _kept_closed(rule: NpsParkRule, osm_id: int, tags, hiking_names) -> bool:
    """The way is a trail the park's table keeps closed (`NpsParkRule.keep_closed`), by its
    own name or a hiking route relation's: the table opens nothing on it."""
    if not rule.keep_closed:
        return False
    names = [(tags.get("name") or "").lower()]
    names += [name.lower() for name in hiking_names.get(osm_id, ())]
    return any(word in name for name in names for word in rule.keep_closed)


def nps_trail_corridor(area) -> tuple[str, ...] | None:
    """The trail's words when `area` is a trail corridor unit (`NPS_TRAIL_CORRIDOR_UNITS`)."""
    return NPS_TRAIL_CORRIDOR_UNITS.get((getattr(area, "name", "") or "").strip().lower())


def nps_is_corridor_trail(words: Collection[str], osm_id: int, tags, hiking_names) -> bool:
    """The way is the corridor's trail itself: its name, or a hiking route relation's, holds
    one of `words`."""
    names = [(tags.get("name") or "").lower()]
    names += [name.lower() for name in hiking_names.get(osm_id, ())]
    return any(word in name for name in names for word in words)


def _nps_verdict(
    osm_id: int,
    tags,
    coords,
    rules: Sequence[NpsParkRule],
    reopened: Collection[int],
    bicycle_routes: Collection[int],
    orv_routes: Collection[int],
    ncr: Mapping[int, str],
    hiking_names: Mapping[int, Collection[str]],
) -> tuple[str, str]:
    """(status, why) for one judged way; `rules` are the rules of every park that holds
    some of it (`nps_closures` gives the order). A wilderness or other unit overlapping a
    park does not hide the park's rule: its strict flag and its routes apply all the same."""
    if osm_id in reopened and reopened_by_override(tags):
        return OPEN, WHY_OVERRIDE
    trail = tags.get("highway") in NPS_TRAIL_HIGHWAY
    if tags.get("bicycle") in (NPS_OPEN_BICYCLE if trail else NPS_ROAD_OPEN_BICYCLE):
        return OPEN, WHY_NPS_TAGGED_OPEN
    if tags.get("highway") == "cycleway":
        return OPEN, WHY_NPS_CYCLEWAY
    if osm_id in bicycle_routes:
        return OPEN, WHY_NPS_ROUTE
    levee = next((rule for rule in rules if rule.sfwmd_levees), None)
    if levee is not None and nps_sfwmd_levee(tags):
        # The Florida Trail's levee sections included: only its other sections stay closed.
        return (
            OPEN,
            f"{WHY_NPS_SFWMD_LEVEE} ({levee.sfwmd_levees}, checked {levee.sfwmd_levees_checked})",
        )
    strict = any(rule.closes_unpaved_roads for rule in rules)
    # A trail any of the parks keeps closed is opened by none of their tables.
    if any(_kept_closed(rule, osm_id, tags, hiking_names) for rule in rules):
        rules = ()
    for rule in rules:
        for route in rule.routes:
            if route.matches(tags, coords):
                return (
                    OPEN,
                    f"{WHY_NPS_PARK_ROUTE}: {route.label} ({rule.url}, checked {rule.checked})",
                )
    for rule in rules:
        if rule.orv_trails and nps_orv_trail(osm_id, tags, orv_routes):
            return OPEN, f"{WHY_NPS_PRESERVE_ORV} ({rule.name}: {rule.url}, checked {rule.checked})"
    for rule in rules:
        if rule.unnamed_tracks and tags.get("highway") == "track" and not tags.get("name"):
            return (
                OPEN,
                f"{WHY_NPS_PRESERVE_TRACK} ({rule.unnamed_tracks}, checked "
                f"{rule.unnamed_tracks_checked})",
            )
    verdict = ncr.get(osm_id)
    if verdict == NCR_PUBLIC and tags.get("highway") not in NPS_NCR_ROAD_HIGHWAY:
        # A trail beside a public park road is not that road: its own tags decide.
        verdict = None
    if verdict == NCR_BIKES:
        return OPEN, WHY_NPS_NCR_BIKES
    if verdict == NCR_PUBLIC:
        return (CLOSED, WHY_NPS_UNPAVED_ROAD) if strict else (OPEN, WHY_NPS_NCR_PUBLIC)
    if verdict == NCR_NOT_PUBLIC:
        return CLOSED, WHY_NPS_NCR_NOT_PUBLIC
    if nps_parking(tags):
        # Shenandoah: "on all paved areas" only, so its gravel parking areas close.
        return (CLOSED, WHY_NPS_UNPAVED_PARKING) if strict else (OPEN, WHY_NPS_PARKING)
    if nps_public_road(tags):
        return (CLOSED, WHY_NPS_UNPAVED_ROAD) if strict else (OPEN, WHY_NPS_PUBLIC_ROAD)
    return CLOSED, WHY_NPS


def nps_closures(
    ways,
    park_areas: Sequence[Area],
    reopened: Collection[int] = frozenset(),
    skip: Collection[int] = frozenset(),
    bicycle_routes: Collection[int] = frozenset(),
    ncr: Mapping[int, str] | None = None,
    orv_routes: Collection[int] = frozenset(),
    hiking_names: Mapping[int, Collection[str]] | None = None,
) -> list[MilitaryWay]:
    """Every judged way (`nps_candidate`: unpaved, or a path, track or bridleway with no
    surface) at least INSIDE_FRACTION of whose length lies in a National Park Service unit
    (`park_areas` with `nps` set, `nps_unit`), or that leads into one (an end inside) with at
    least NPS_INSIDE_MIN_M inside, closed or (with the reason) left open, under
    36 CFR 4.30: bicycles may use a park's roads and parking areas open to the public's cars,
    and elsewhere only a route designated for bicycles.

    A way under INSIDE_FRACTION inside with both ends outside only clips the unit: not judged.
    One that the OSM tags show is a public road open to cars (`nps_public_road`) is the
    county's or the state's road, not the park's: not judged, even in a park whose rule closes
    every unpaved road, unless the NCR data says the public may not drive it
    (`NCR_NOT_PUBLIC`). A way cannot be split: one judged by its meters inside closes whole.

    Open, first match: an override's bicycle permission; a trail (`NPS_TRAIL_HIGHWAY`) whose
    own `bicycle` tag is yes, designated or permissive, or a road whose own tag is designated
    (`NPS_ROAD_OPEN_BICYCLE`), or a `highway=cycleway`; a way in a bicycle route relation
    (`bicycle_routes`: the C&O Canal towpath on U.S. Bicycle Route 50); a route the park's
    own rule designates (`NPS_PARK_RULES`), or in a preserve that opens them, a designated
    off-road vehicle trail (`nps_orv_trail`, `orv_routes`). Then the NPS National Capital
    Region's road data (`ncr`, way id to `NCR_PUBLIC` / `NCR_BIKES` / `NCR_NOT_PUBLIC`,
    `pipeline.nps_roads`) wins over OSM's tags for whether the public may drive the road:
    public opens (4.30(a)), designated for bicycles opens, not public closes. Where it has no
    answer, a parking aisle or an unpaved road the OSM tags open to the public's cars stays
    open (`nps_parking`, `nps_public_road`). A road or parking aisle open to cars closes all
    the same in a park whose rule closes every unpaved road (`NpsParkRule.closes_unpaved_roads`:
    Shenandoah). An NCR "open to public" record opens only a road class
    (`NPS_NCR_ROAD_HIGHWAY`), never a trail beside the road. The rules of every park holding
    some of the way apply (an overlapping wilderness does not hide Shenandoah's). In a trail
    corridor unit (`NPS_TRAIL_CORRIDOR_UNITS`: the Appalachian Trail) only the trail itself is
    judged.
    Everything else judged closes. A way whose own tags already keep a bicycle off
    (`track_closed_by_tags`) is the tag rules' and is not listed; `skip` are the ways the
    area rules before this one judged."""
    units = [area for area in park_areas if getattr(area, "nps", False)]
    if not units:
        return []
    ncr = ncr or {}
    hiking_names = hiking_names or {}
    # A trail corridor unit (the Appalachian Trail's) judges only its trail: other ways are
    # measured against the other units alone.
    shapes = _Shapes(units)
    plain = [area for area in units if nps_trail_corridor(area) is None]
    plain_shapes = _Shapes(plain) if len(plain) < len(units) else shapes
    out: list[MilitaryWay] = []
    for osm_id, tags, coords in near(ways, units):
        if not coords or osm_id in skip or not nps_candidate(tags):
            continue
        if track_closed_by_tags(tags):
            continue
        holders = shapes.holders(coords)
        corridor = [
            area
            for area in holders
            if (words := nps_trail_corridor(area)) is not None
            and nps_is_corridor_trail(words, osm_id, tags, hiking_names)
        ]
        measured = shapes if corridor else plain_shapes
        share, area = measured.share(coords)
        if area is None:
            continue
        if share < INSIDE_FRACTION and (
            share * _length_m(coords) < NPS_INSIDE_MIN_M
            or not measured.end_inside(coords)
            or (nps_public_road(tags) and ncr.get(osm_id) != NCR_NOT_PUBLIC)
        ):
            continue
        rules = []
        for holder in holders:
            rule = nps_park_rule(holder)
            if rule is not None and rule not in rules:
                rules.append(rule)
        status, why = _nps_verdict(
            osm_id, tags, coords, rules, reopened, bicycle_routes, orv_routes, ncr, hiking_names
        )
        out.append(
            MilitaryWay(
                osm_id,
                getattr(area, "name", "") or getattr(area, "osm", "") or "NPS unit",
                tags.get("highway") or "",
                tags.get("name") or "",
                round(_length_m(coords), 1),
                status,
                why,
                _nps_shown_tags(tags),
                round(share, 3),
            )
        )
    return out


def nps_designated(found: Sequence[MilitaryWay]) -> set[int]:
    """The ways the rule opens as designated for bicycles by a source OSM's tags do not
    carry (a park's table, a preserve's ORV trails, the NCR data's "Yes Pedestrians and
    Bicycles"): the rebuild writes `bicycle=designated` on them where they carry no bicycle
    tag, so the trail rules ride them too."""
    kinds = {"park table", "preserve ORV", "preserve ORV track", "SFWMD levee", "NCR bikes"}
    return {m.way_id for m in found if not m.closed and nps_open_kind(m.why) in kinds}


def _nps_shown_tags(tags) -> str:
    """The report's tags: the access keys, and the surface the rule read."""
    surface = " ".join(f"{k}={tags[k]}" for k in ("surface", "tracktype") if tags.get(k))
    return " ".join(part for part in (_shown_tags(tags), surface) if part)


def nps_summary(found: Sequence[MilitaryWay]) -> list[tuple[str, int, float, int, float]]:
    """Per NPS unit (or wilderness area): (unit, ways closed, closed miles, ways left open,
    open miles), the unit with the most closed miles first. The dry run prints it (scripts/analysis/
    nps_closures_count.py) and the rebuild logs it."""
    closed: Counter = Counter()
    closed_m: Counter = Counter()
    opened: Counter = Counter()
    opened_m: Counter = Counter()
    for m in found:
        if m.closed:
            closed[m.installation] += 1
            closed_m[m.installation] += m.length_m
        else:
            opened[m.installation] += 1
            opened_m[m.installation] += m.length_m
    units = sorted({m.installation for m in found}, key=lambda u: (-closed_m[u], u))
    return [
        (u, closed[u], closed_m[u] / 1609.344, opened[u], opened_m[u] / 1609.344) for u in units
    ]


# --- Federally designated Wilderness: 16 U.S.C. 1133(c) ---------------------------------
#
# Federal law, not a choice of ours. The Wilderness Act, 16 U.S.C. 1133(c): within any
# wilderness area there shall be "no other form of mechanical transport". Each agency's rule
# (all read on ecfr.gov, 2026-12-24): 36 CFR 261.18(b) prohibits "Possessing or using a hang
# glider or bicycle" in a National Forest Wilderness; 36 CFR 4.30(h)(2), in a park,
# "Possessing a bicycle in a wilderness area established by Federal statute"; 50 CFR 35.5, in
# a refuge, "no other form of mechanized transport". OSM rarely says so: most national forest
# wilderness trails carry no bicycle tag, and Ramseys Draft Trail says `bicycle=yes`. A bicycle
# walked is possessed all the same, so no short link through one is reopened
# (`trail_closures.SHORT_LINK_REOPENS`).

# The `rm:no_bicycle` reason of a way the wilderness rule closes.
WILDERNESS_NO_BICYCLE = "wilderness"
# New York's own, in the Adirondack and Catskill Parks: state law, not the Act. 6 NYCRR 196.7(b),
# "The operation of bicycles is prohibited" in the Adirondacks' wilderness areas; (c) and (d), in
# its primitive areas and the St. Regis Canoe Area "except on existing roads legally open to the
# public or where specifically allowed by the department", so there only trails close
# (`trails_only`). The Catskill Park State Land Master Plan: in wilderness, public use of
# "bicycles ... will be prohibited". All read 2027-01-01 (docs/SOURCES.md).
STATE_WILDERNESS_NO_BICYCLE = "state_wilderness"
WHY_STATE_WILDERNESS = "closed: in New York State wilderness, where bicycles are barred ("
WHY_STATE_DESIGNATED = "open: tagged for bicycles in a primitive or canoe area (6 NYCRR 196.7)"
# The trails DEC itself opens to bicycles in the St. Regis Canoe Area, by OSM way id (read
# 2027-01-01): its Unit Management Plan, June 2006, p. 83, "Open the Fish Pond Truck Trail and the
# St. Regis Pond Truck Trail to mountain bike use"
# (https://extapps.dec.ny.gov/docs/lands_forests_pdf/srcafinal.pdf). The rest of the Fish Pond one
# is mapped as tracks, which the rule leaves alone. The St. Regis Pond one, 1,400 ft from the Fish
# Pond one to the pond's fish dam, is mapped as a canoe carry; 1227055199, `bicycle=yes`, is the
# plan's ski trail by Bone Pond, not opened. A way renumbered upstream closes (err closed).
STATE_OPENED_WAYS = {
    1227046412: "Fish Pond Truck Trail",
    1227055145: "Fish Pond Truck Trail",
    1328262677: "Fish Pond Truck Trail",
    1049195472: "St. Regis Pond Truck Trail",
}
WHY_STATE_OPENED = (
    "open: the state's own plan opens it to bicycles (STATE_OPENED_WAYS; St. Regis Canoe Area"
    " Unit Management Plan, 2006, p. 83)"
)
# Written by scripts/build_wilderness.py from Wilderness Connect and PAD-US (docs/SOURCES.md).
WILDERNESS_FILE = Path(__file__).resolve().parents[1] / "core" / "geodata" / "wilderness.geojson"
# Only what lies more than this far inside the boundary counts as inside (our default,
# unmeasured). The boundary and OSM's lines are each some metres off, and legal trails and roads
# run along a boundary: Shenandoah Mountain Trail by Ramseys Draft, Petites Gap Road between
# Thunder Ridge and James River Face.
WILDERNESS_MARGIN_M = 30.0
WHY_WILDERNESS = "closed: in a federal wilderness, where bicycles are barred (16 U.S.C. 1133(c)"
# The managing agency's own rule, by the file's `agency`.
WILDERNESS_AGENCY_RULE = {"FS": "36 CFR 261.18", "NPS": "36 CFR 4.30", "FWS": "50 CFR 35.5"}
WHY_WILDERNESS_PARK = "open: the park's own designation or road data opens it (nps-closures.csv)"
# The kinds of NPS opening (`NPS_OPEN_KINDS`) that are the park's own word, not OSM's.
WILDERNESS_PARK_KINDS = frozenset(
    {
        "park table",
        "preserve ORV",
        "preserve ORV track",
        "SFWMD levee",
        "NCR public",
        "NCR bikes",
    }
)


def wilderness_areas(path: Path = WILDERNESS_FILE) -> list[Area]:
    """The federal wilderness areas, and New York's, each drawn in by WILDERNESS_MARGIN_M (from
    its holes too), with its name and agency. Raises where the file is missing or holds no area:
    without it the trails inside would open silently. An area too narrow to have anything that far
    inside is left out."""
    import shapely
    from shapely.geometry import shape

    features = json.loads(path.read_text(encoding="utf-8"))["features"]
    if not features:
        raise ValueError(f"{path} holds no wilderness area: run scripts/build_wilderness.py")
    out: list[Area] = []
    for feature in features:
        name = feature["properties"]["name"]
        whole = shapely.make_valid(shape(feature["geometry"]))
        if not whole.area > 0:
            raise ValueError(f"{path}: {name} has no polygon")
        _, south, _, north = whole.bounds
        # Metres, near enough over one area, to draw it in by; then degrees again.
        scale = (111_320.0 * math.cos(math.radians((south + north) / 2)), 111_320.0)
        inner = shapely.transform(whole, lambda p, k=scale: p * k).buffer(-WILDERNESS_MARGIN_M)
        inner = shapely.transform(inner, lambda p, k=scale: p / k)
        parts = [g for g in shapely.get_parts(inner) if not g.is_empty]
        if not parts:
            continue
        area = named_area(
            (
                inner.bounds,
                [list(g.exterior.coords) for g in parts],
                [list(ring.coords) for g in parts for ring in g.interiors],
            ),
            name,
            feature["properties"]["id"],
        )
        area.agency = feature["properties"]["agency"]
        area.rule = feature["properties"].get("rule", "")
        area.trails_only = feature["properties"].get("trails_only", False)
        out.append(area)
    return out


def wilderness_candidate(tags) -> bool:
    """A way the wilderness rule judges: a trail class (`NPS_TRAIL_HIGHWAY`) or a track,
    whatever its surface, or a service road an access key keeps the public's cars off
    (`NPS_CLOSED_TO_CARS`). Never a road that may be open to cars: the boundaries are drawn
    round the roads."""
    highway = tags.get("highway")
    if highway == "service":
        return any(
            tags.get(key) in NPS_CLOSED_TO_CARS for key in ("access", "vehicle", "motor_vehicle")
        )
    return highway == "track" or highway in NPS_TRAIL_HIGHWAY


def wilderness_park_opened(found: Sequence[MilitaryWay]) -> set[int]:
    """The ways the NPS rule (`nps_closures`) opened from the park's own published designation
    or data (`WILDERNESS_PARK_KINDS`: Everglades' Snake Bight Trail), which stay open; one it
    opened from OSM's tags or a route relation is judged by the wilderness rule."""
    return {
        m.way_id for m in found if not m.closed and nps_open_kind(m.why) in WILDERNESS_PARK_KINDS
    }


def wilderness_closures(
    ways,
    areas: Sequence[Area],
    reopened: Collection[int] = frozenset(),
    skip: Collection[int] = frozenset(),
    park_opened: Collection[int] = frozenset(),
) -> list[MilitaryWay]:
    """Every judged way (`wilderness_candidate`) at least INSIDE_FRACTION of whose length lies
    in a wilderness (`wilderness_areas`: more than WILDERNESS_MARGIN_M inside), closed
    or (with the reason) left open. A way cannot be split, so one mostly outside stays open
    whole, and is not listed.

    The law outranks the way's own `bicycle=yes` or `designated`. Open: an owner's override
    (`reopened`), what the park itself opens (`park_opened`, `wilderness_park_opened`) and what
    New York's own plan does (`STATE_OPENED_WAYS`). A way whose own tags already close it
    (`track_closed_by_tags`) is the tag rules' and is not listed; `skip` are the ways the rules
    before this one judged, or in a park closed. In a `trails_only` area a track or service road
    is not judged, and a trail tagged `bicycle=designated` is taken as one the department
    allows."""
    if not areas:
        return []
    shapes = _Shapes(areas)
    out: list[MilitaryWay] = []
    for osm_id, tags, coords in near(ways, areas):
        if not coords or osm_id in skip or not wilderness_candidate(tags):
            continue
        if track_closed_by_tags(tags):
            continue
        share, area = shapes.share(coords)
        if area is None or share < INSIDE_FRACTION:
            continue
        if area.trails_only and tags.get("highway") not in NPS_TRAIL_HIGHWAY:
            continue
        if osm_id in reopened and reopened_by_override(tags):
            status, why = OPEN, WHY_OVERRIDE
        elif osm_id in park_opened:
            status, why = OPEN, WHY_WILDERNESS_PARK
        elif osm_id in STATE_OPENED_WAYS:
            status, why = OPEN, WHY_STATE_OPENED
        elif area.trails_only and tags.get("bicycle") == "designated":
            status, why = OPEN, WHY_STATE_DESIGNATED
        elif area.rule:
            status, why = CLOSED, f"{WHY_STATE_WILDERNESS}{area.rule})"
        else:
            rule = WILDERNESS_AGENCY_RULE.get(area.agency)
            status, why = CLOSED, f"{WHY_WILDERNESS}{f'; {rule}' if rule else ''})"
        out.append(
            MilitaryWay(
                osm_id,
                area.name,
                tags.get("highway") or "",
                tags.get("name") or "",
                round(_length_m(coords), 1),
                status,
                why,
                _nps_shown_tags(tags),
                round(share, 3),
            )
        )
    return out


def state_wilderness_closed(found: Sequence[MilitaryWay]) -> set[int]:
    """Of `wilderness_closures`, the ways a state's own rule closes, not federal law."""
    return {m.way_id for m in found if m.closed and m.why.startswith(WHY_STATE_WILDERNESS)}


# Ways a bicycle may ride outside a base, for `through_networks`' entry points.
CLOSED_CLASSES = frozenset({"motorway", "motorway_link", "construction", "proposed"})


def open_to_bicycles(tags) -> bool:
    """A way outside every base a bicycle may ride, by its own tags."""
    if tags.get("highway") in CLOSED_CLASSES:
        return False
    return not any(tags.get(key) in NO_PUBLIC_ACCESS for key in ("access", "bicycle", "vehicle"))


# The reasons a way inside a base may stay open and still meet the outside network
# at two or more points (`through_networks`): a numbered public road, a way signed
# for bicycles, an owner override, the Pentagon's listed ways, a secured compound's
# listed public roads and the Goddard Visitor Center's way in (446: ICESat Rd meets
# Greenbelt Rd at three points, its own end and two turn lanes), and a named public street
# through a prison's grounds (`prison_street`).
THROUGH_EXCEPTIONS = frozenset(
    {
        WHY_PUBLIC_ROUTE,
        WHY_SIGNED,
        WHY_OVERRIDE,
        WHY_EDGE_PATH,
        WHY_SECURED_PUBLIC_ROAD,
        WHY_SECURED_VISITOR,
        WHY_KSC_VISITOR,
        WHY_PRISON_ROAD,
        WHY_LINK,
    }
)


def through_networks(
    found: Sequence[MilitaryWay],
    node_ids: Mapping[int, Sequence[int]],
    outside_open: Collection[int],
    exceptions: Collection[str] = THROUGH_EXCEPTIONS,
) -> list[tuple[list[int], list[int]]]:
    """The open networks inside a base a route could pass *through*: each
    connected set of open in-base ways that holds a way open for a reason other
    than `exceptions` and meets `outside_open` (bicycle-open ways outside every
    base) at two or more nodes, as `(way ids, entry nodes)`. Empty is the pass
    (OWNER-DECISIONS 437: the Fort Belvoir and Fort Detrick networks that joined the
    public streets at 21 and more points)."""
    inside = {m.way_id: m for m in found}
    open_in = {m.way_id for m in found if not m.closed}
    by_node: dict[int, list[int]] = defaultdict(list)
    for way_id, nodes in node_ids.items():
        if way_id in open_in or (way_id in outside_open and way_id not in inside):
            for node in set(nodes):
                by_node[node].append(way_id)
    parent = {w: w for w in open_in}

    def find(w: int) -> int:
        while parent[w] != w:
            parent[w] = parent[parent[w]]
            w = parent[w]
        return w

    for ways_here in by_node.values():
        here = [w for w in ways_here if w in open_in]
        for other in here[1:]:
            parent[find(other)] = find(here[0])
    members: dict[int, list[int]] = defaultdict(list)
    for w in open_in:
        members[find(w)].append(w)
    entries: dict[int, set[int]] = defaultdict(set)
    for node, ways_here in by_node.items():
        here = [w for w in ways_here if w in open_in]
        if here and any(w not in open_in for w in ways_here):
            entries[find(here[0])].add(node)
    out = []
    for root, ways_in in members.items():
        if len(entries[root]) < 2:
            continue
        if all(inside[w].why in exceptions for w in ways_in):
            continue
        out.append((sorted(ways_in), sorted(entries[root])))
    return sorted(out)


def _cell(text: str) -> str:
    return '"' + text.replace('"', '""') + '"' if any(c in text for c in ',"\n') else text


def military_report_csv(found: Sequence[MilitaryWay], place: str = "installation") -> str:
    """`<DATA_ROOT>/rebuild/reports/military-closures.csv`: every way the rule
    looked at, so the owner can see what is closed and what was left open. The
    secured compounds' `secured-closures.csv` is the same, its `place` column
    `facility`."""
    lines = [f"way_id,{place},highway,name,length_m,status,why,tags"]
    for m in sorted(found, key=lambda m: (m.installation, m.status, m.way_id)):
        fields = [str(m.way_id), m.installation, m.highway, m.name, f"{m.length_m:.1f}"]
        lines.append(",".join(_cell(f) for f in [*fields, m.status, m.why, m.tags]))
    return "\n".join(lines) + "\n"


def military_summary(found: Sequence[MilitaryWay], what: str = "military areas") -> str:
    """One log line: closed and left-open ways and miles, the biggest installations."""
    closed = [m for m in found if m.closed]
    opened = [m for m in found if not m.closed]
    by_site: Counter = Counter()
    for m in closed:
        by_site[m.installation] += m.length_m
    top = ", ".join(f"{site} {metres / 1609.344:.1f} mi" for site, metres in by_site.most_common(6))
    return (
        f"{what}: {len(closed)} ways closed to bicycles "
        f"({sum(m.length_m for m in closed) / 1609.344:.1f} mi), {len(opened)} left open "
        f"({sum(m.length_m for m in opened) / 1609.344:.1f} mi, listed for the owner); "
        f"most closed: {top or 'none'}"
    )
