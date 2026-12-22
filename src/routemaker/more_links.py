"""The trail page's one link for a mountain-bike trail: MORE (Mid-Atlantic Off-Road
Enthusiasts) in the DC-Baltimore area, the land manager's own page in other areas.

OWNER-DECISIONS 454: "Link to MORE for trailheads and trail info." The owner's defaults of
2026-10-11 for the Mountain Bike ride type: "one MORE link per trail system where MORE has a
page, else one general link", and "the trail page links to MORE's conditions". MORE's trail
pages give the system's trailheads, maps, and the links its riders use for the day's
conditions (the park's own page, its Facebook group, the MORE trail liaison), so one link
serves both.

The systems and their pages are MORE's own list, https://more-mtb.org/collections/trails
(pages 1 and 2, read 2026-10-11), limited to systems inside the planner's coverage
(`settings.COVERAGE_BBOX`) or at its edge; skills parks and pump tracks are left out, as a
route does not end on one by way of its trails. A trail is matched to a system by the names
OSM gives it (the way's `name`, `mtb:name` or `ref`, `segment.mtb_name`): each system lists
the words its trails are named with. Where no name matches, the general link is given,
never a guess.

MORE covers the Mid-Atlantic only. The owner, 2026-12-09: "MTB Trails in florida still refer
to MORE. Find the actual land manager and refer to those trails. For instance CREW." Outside
the home area a trail links to the agency or trust that manages its land (`LAND_MANAGERS`,
each read 2026-12-09 from the manager's own site): the page where it describes the trails and
where bikes may go. A trail is placed by its names as above, else by
the land it lies on: the smallest preserve outline box (OpenStreetMap's, read 2026-12-09)
that holds it. Where neither places it, no link is given: MORE's guide is not about it.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

GENERAL_URL = "https://more-mtb.org/collections/trails"
GENERAL_LABEL = "MORE trail guide and conditions"
_PAGE = "https://more-mtb.org/products/"


@dataclass(frozen=True)
class System:
    name: str
    slug: str
    # Lower-case words or phrases a trail's OSM name carries in this system.
    words: tuple[str, ...]

    @property
    def url(self) -> str:
        return _PAGE + self.slug


# MORE's slug for each system, as its trail list links it (read 2026-10-11).
SYSTEMS = (
    System("Andrew Leitch Park", "andrew-leitch-park", ("andrew leitch",)),
    System("Annapolis Waterworks", "waterworks-park", ("waterworks",)),
    System("Bacon Ridge", "bacon-ridge", ("bacon ridge",)),
    System("Black Hill Regional Park", "black-hill-regional-park", ("black hill",)),
    System("Cabin John Park", "cabin-john-park", ("cabin john",)),
    System("Cedarville State Forest", "cedarville-state-forest", ("cedarville",)),
    System("Conway Robinson", "conway-robinson", ("conway robinson",)),
    System("Cosca Regional Park", "cosca-regional-park", ("cosca",)),
    System(
        "Crownsville Hospital Memorial Park", "crownsville-hospital-memorial-park", ("crownsville",)
    ),
    System("Edgar Tillett", "edgar-tillet", ("tillett",)),
    System("Fairland Recreational Park", "fairland-recreational-park", ("fairland",)),
    System("Fort Dupont - Fort Circle Parks", "fort-dupont", ("fort dupont", "fort circle")),
    System("Fountainhead Regional Park", "fountainhead-regional-park", ("fountainhead",)),
    System("Fred Crabtree", "fred-crabtree", ("crabtree",)),
    System("Frederick Watershed", "frederick-watershed", ("frederick watershed",)),
    System("Gambrill State Park", "gambrill-state-park", ("gambrill",)),
    System(
        "Gerry Connolly Cross County Trail (GCCCT)",
        "cross-county-trail-cct",
        ("cross county trail", "gerry connolly"),
    ),
    System("Gillis Falls", "gillis-falls", ("gillis falls",)),
    System("Greenbrier State Park", "greenbrier-state-park", ("greenbrier",)),
    System("Hashawha", "hashawha", ("hashawha",)),
    System("Hoyles Mill/Diabase Trail", "hoyles-mill-diabase-trail", ("hoyles mill", "diabase")),
    System("James Long Park", "james-long-park", ("james long",)),
    System("Jug Bay - Patuxent River Park", "jug-bay-patuxent-river-park", ("jug bay",)),
    System("Lake Accotink", "lake-accotink", ("accotink",)),
    System("Lake Fairfax Park", "lake-fairfax-park", ("lake fairfax",)),
    System("Laurel Hill", "laurel-hill", ("laurel hill",)),
    System("Little Bennett Regional Park", "little-bennett-regional-park", ("little bennett",)),
    System(
        "Little Gunpowder Falls State Park",
        "little-gunpowder-falls-state-park",
        ("little gunpowder",),
    ),
    System("Loch Raven", "loch-raven", ("loch raven",)),
    System("Locust Shade", "locust-shade", ("locust shade",)),
    System("Meadowood Recreation Area", "meadowood-recreation-area", ("meadowood",)),
    System("Monocacy Natural Resources Area", "monocacy-natural-resources-area", ("monocacy",)),
    System("Mount Vernon Park", "mt-vernon-park", ("mount vernon park", "mt vernon park")),
    System("Muddy Branch Park", "muddy-branch-park", ("muddy branch",)),
    System("Northwest Branch Park", "northwest-branch-park", ("northwest branch",)),
    System("Paint Branch Trail", "paint-branch", ("paint branch",)),
    System("Patapsco Valley State Park", "patapsco-valley-state-park", ("patapsco",)),
    System("Patuxent River State Park", "patuxent-river-state-park", ("patuxent river state",)),
    System("Pepco Trail", "pepco-trail", ("pepco",)),
    System("Prince William Forest Park", "prince-william-forest-park", ("prince william forest",)),
    System("Rivers Edge at Brunswick", "rivers-edge-at-brunswick", ("rivers edge",)),
    System("Rockburn Branch Park", "rockburn-branch-park", ("rockburn",)),
    System("Rosaryville State Park", "rosaryville-state-park", ("rosaryville",)),
    System("Schaeffer Farms", "schaeffer-arms", ("schaeffer farm",)),
    System("Seneca Bluffs Trail", "seneca-bluffs-trail", ("seneca bluffs",)),
    System("Seneca Greenway", "seneca-greenway", ("seneca greenway", "seneca creek greenway")),
    System("Seneca Ridge Trail (SRT)", "seneca-ridge-trail-srt", ("seneca ridge",)),
    System("Severn Run", "severn-run", ("severn run",)),
    System("Upper Rock Creek Park", "upper-rock-creek-park", ("upper rock creek",)),
    System("Wakefield Park", "wakefield-park", ("wakefield",)),
    System("Wheaton Regional Park", "wheaton-regional-park", ("wheaton",)),
    System("Windy Ridge", "windy-ridge", ("windy ridge",)),
)

_SPACE = re.compile(r"[^a-z0-9]+")


def _normal(text: str) -> str:
    return " " + _SPACE.sub(" ", text.lower()).strip() + " "


# Outside the home box: the land manager of each trail system the Southwest Florida and
# Virginia maps draw mountain-bike trails in, with their own page.
@dataclass(frozen=True)
class LandManager:
    name: str
    # The manager as the link names it, short enough for one line on a phone.
    manager: str
    url: str
    words: tuple[str, ...]
    # (west, south, east, north) boxes: the preserve's outline on OpenStreetMap, one box per
    # tract where its tracts lie apart.
    boxes: tuple[tuple[float, float, float, float], ...]
    # A catch-all for the manager's land (a trail named only "CREW"): a box that holds the
    # trail places it more closely.
    fallback: bool = False
    # Its words place a trail only inside its boxes: for a name another place shares
    # (Richmond's Belle Isle) or a long trail that leaves the manager's land (the Tuscarora
    # Trail runs on into West Virginia and Pennsylvania).
    words_within_boxes: bool = False
    # Whether its boxes place an unnamed trail. Off where the box only bounds a long trail's
    # name and holds towns and other land (the Tuscarora Trail's).
    places_by_box: bool = True
    # The place's outline, one ring of (lon, lat) per box, in the boxes' order, where it is
    # known: a point in a box but outside its ring (a town between a forest's tracts) is not on
    # the manager's land.
    rings: tuple[tuple[tuple[float, float], ...], ...] = ()

    def holds(self, lon: float, lat: float) -> bool:
        return self.size_holding(lon, lat) is not None

    @property
    def label(self) -> str:
        # Each page is the manager's own description of the trails and where bikes may go (the
        # owner, 2026-12-09: "Try to find the trail description for each").
        return f"{self.name} on {self.manager}: trails and rules"

    def size_holding(self, lon: float, lat: float) -> float | None:
        """The area of the smallest of its boxes that holds the point; None where none does."""
        sizes = [
            (east - west) * (north - south)
            for i, (west, south, east, north) in enumerate(self.boxes)
            if west <= lon <= east
            and south <= lat <= north
            and (not self.rings or _in_ring(self.rings[i], lon, lat))
        ]
        return min(sizes, default=None)


def _in_ring(ring, lon: float, lat: float) -> bool:
    """Whether the point lies inside the ring (even-odd rule)."""
    inside = False
    for (x1, y1), (x2, y2) in zip(ring, ring[1:] + ring[:1], strict=True):
        if (y1 > lat) != (y2 > lat) and lon < x1 + (lat - y1) * (x2 - x1) / (y2 - y1):
            inside = not inside
    return inside


_FSP = "https://www.floridastateparks.org/parks-and-trails/"
_VSP = "https://www.dcr.virginia.gov/state-parks/"
_ALBEMARLE_MTB = "https://www.albemarle.org/government/parks-recreation/trails/mountain-biking"
# The George Washington and Jefferson National Forests' biking page (read 2026-12-12: bikes on
# open and gated forest roads and on its trails, not in Wilderness; no e-bikes on them). The
# forest has no page of its own for Big Schloss or the Tuscarora Trail.
_GWJ_BIKING = "https://www.fs.usda.gov/r08/gwj/recreation/opportunities/biking"
LAND_MANAGERS: dict[str, tuple[LandManager, ...]] = {
    # Virginia beyond the home box (the owner, 2026-12-12: "I don't think MORE tracks mtb
    # trails this far south, so let's find a real resource for that"). Each page read
    # 2026-12-12 from the manager's (or its park partner's) own site, the page that
    # describes its bike trails. Placed by name; the systems added later the same day (the
    # owner: "Ragged Mountain, Massanutten Resort, Chippokes, Big Schloss and Tuscarora, plus
    # Belle Isle State Park with a box") carry boxes: the extent of their mountain-bike trails
    # on the PC's Virginia map (live.segment, 2026-12-12), padded about 0.002 degrees and cut
    # to Virginia's own boxes (src/config/areas/virginia.json).
    # Parks whose managers publish no bike-trail page (Poor Farm,
    # Waller Mill, Dorey) are left out rather than linked to a guess.
    "virginia": (
        LandManager(
            "James River Park",
            "Friends of James River Park",
            "https://jamesriverpark.org/mountain-biking-in-the-james-river-park/",
            ("james river park", "buttermilk"),
            (),
        ),
        LandManager(
            "Pocahontas State Park",
            "Virginia State Parks",
            _VSP + "pocahontas",
            ("pocahontas state",),
            (),
        ),
        LandManager(
            "Powhatan State Park",
            "Virginia State Parks",
            _VSP + "powhatan",
            ("powhatan state",),
            (),
        ),
        LandManager(
            "Bear Creek Lake State Park",
            "Virginia State Parks",
            _VSP + "bear-creek-lake",
            ("bear creek lake",),
            (),
        ),
        LandManager(
            "Holliday Lake State Park",
            "Virginia State Parks",
            _VSP + "holliday-lake",
            ("holliday lake",),
            (),
        ),
        LandManager(
            "Lake Anna State Park", "Virginia State Parks", _VSP + "lake-anna", ("lake anna",), ()
        ),
        LandManager(
            "York River State Park",
            "Virginia State Parks",
            _VSP + "york-river",
            ("york river state",),
            (),
        ),
        LandManager(
            "Shenandoah River State Park",
            "Virginia State Parks",
            _VSP + "shenandoah-river",
            ("shenandoah river state", "raymond r andy guest"),
            (),
        ),
        LandManager("Walnut Creek Park", "Albemarle County", _ALBEMARLE_MTB, ("walnut creek",), ()),
        LandManager("Preddy Creek Park", "Albemarle County", _ALBEMARLE_MTB, ("preddy creek",), ()),
        LandManager("Biscuit Run Park", "Albemarle County", _ALBEMARLE_MTB, ("biscuit run",), ()),
        LandManager(
            "Observatory Hill",
            "UVA Facilities",
            "https://www.fm.virginia.edu/resources/ohill-trails.html",
            ("observatory hill", "o hill", "ohill"),
            (),
        ),
        LandManager(
            "Freedom Park",
            "James City County",
            "https://www.jamescitycountyva.gov/2891/Freedom-Park",
            ("freedom park",),
            (),
        ),
        LandManager(
            "Sherando Park",
            "Frederick County",
            "https://fcva.us/departments/parks-recreation/parks/sherando-park",
            ("sherando",),
            (),
        ),
        LandManager(
            "Chippokes State Park",
            "Virginia State Parks",
            _VSP + "chippokes-plantation",
            ("chippokes", "chipoax"),
            ((-76.7400, 37.1265, -76.7055, 37.1495),),
        ),
        LandManager(
            # Northern Neck, not Richmond's Belle Isle (James River Park): its names count only
            # inside its box; the box places its unnamed trails too.
            "Belle Isle State Park",
            "Virginia State Parks",
            _VSP + "belle-isle",
            (
                "belle isle",
                "neck fields",
                "watch house",
                "watchhouse",
                "white oak swamp",
                "porpoise creek",
                "mud creek",
                "bluebird",
                "brewer s",
            ),
            ((-76.6195, 37.7705, -76.5845, 37.7895),),
            words_within_boxes=True,
        ),
        LandManager(
            # The city's page; its Trails page names Ragged Mountain as an exception to "All
            # City trails are for biking" (read 2026-12-12), so the page is the rule to read.
            "Ragged Mountain",
            "Charlottesville Parks",
            "https://charlottesville.gov/669/Ragged-Mountain-Natural-Area",
            ("ragged mountain",),
            ((-78.5570, 38.0210, -78.5455, 38.0345),),
        ),
        LandManager(
            # Private: the Western Slope's numbered trails need a resort or SVBC trail pass.
            "Massanutten Western Slope",
            "Massanutten Resort",
            "https://massresort.com/play/mountain-biking/western-slope",
            ("massanutten resort", "western slope"),
            ((-78.7600, 38.4080, -78.7375, 38.4455),),
        ),
        LandManager(
            "Big Schloss",
            "U.S. Forest Service",
            _GWJ_BIKING,
            ("big schloss", "wolf gap", "tibbet knob"),
            ((-78.7600, 38.8610, -78.6090, 39.0060),),
        ),
        LandManager(
            # In Virginia only: the trail runs on into West Virginia (Sleepy Creek) and
            # Pennsylvania, other managers' land.
            "Tuscarora Trail",
            "U.S. Forest Service",
            _GWJ_BIKING,
            ("tuscarora",),
            ((-78.6310, 38.8600, -78.3255, 39.0875),),
            words_within_boxes=True,
            places_by_box=False,
        ),
        LandManager(
            "Elizabeth Furnace",
            "U.S. Forest Service",
            "https://fs.usda.gov/r08/gwj/recreation/elizabeth-furnace-recreation-area",
            ("elizabeth furnace", "massanutten trail", "signal knob", "mudhole gap"),
            (),
        ),
    ),
    "southwest-florida": (
        # CREW's own page for each of its trail systems bikes may use (its Biking page, read
        # 2026-12-09: Bird Rookery Swamp, Flint Pen Strand and Cypress Dome; no bikes at CREW
        # Marsh). A trail named only "CREW" gets the Biking page.
        LandManager(
            "Flint Pen Strand",
            "CREW Trust",
            "https://crewtrust.org/flint-pen-strand-2/",
            ("flint pen",),
            ((-81.7250, 26.3321, -81.6581, 26.4518),),
        ),
        LandManager(
            "Bird Rookery Swamp",
            "CREW Trust",
            "https://crewtrust.org/bird-rookery-swamp-trail/",
            ("bird rookery",),
            ((-81.6665, 26.3024, -81.5951, 26.3703),),
        ),
        LandManager(
            "Cypress Dome",
            "CREW Trust",
            "https://crewtrust.org/cypress-dome-trails/",
            ("cypress dome",),
            (),
        ),
        LandManager(
            "CREW trails",
            "CREW Trust",
            "https://crewtrust.org/biking/",
            ("crew", "corkscrew regional"),
            (),
            fallback=True,
        ),
        LandManager(
            "Caloosahatchee Regional Park",
            "Lee County Parks",
            "https://www.leefl.gov/parks/parks/crp",
            ("caloosahatchee regional",),
            ((-81.6640, 26.7192, -81.6400, 26.7335),),
        ),
        LandManager(
            "Pepper Ranch Preserve",
            "Conservation Collier",
            "https://colliercountyfl.gov/government/public-services/divisions/conservation-collier"
            "/preserve-information/pepper-ranch-preserve",
            ("pepper ranch",),
            ((-81.5296, 26.4235, -81.4653, 26.4582),),
        ),
        LandManager(
            "Carlton Reserve",
            "Sarasota County",
            "https://www.scgov.net/Home/Components/FacilityDirectory/FacilityDirectory/604/41",
            ("carlton reserve", "mabry carlton"),
            ((-82.3667, 27.1215, -82.2047, 27.1817),),
        ),
        LandManager(
            "Myakkahatchee Creek Environmental Park",
            "North Port",
            "https://northportfl.gov/Community-Recreation/Parks-Facilities/Parks/Park-Pages"
            "/Myakkahatchee-Creek-Environmental-Park",
            ("myakkahatchee",),
            ((-82.2073, 27.1117, -82.1916, 27.1210),),
        ),
        LandManager(
            "Oscar Scherer State Park",
            "Florida State Parks",
            _FSP + "oscar-scherer-state-park/experiences-amenities",
            ("oscar scherer",),
            ((-82.4780, 27.1674, -82.4490, 27.1962),),
        ),
        LandManager(
            "Myakka River State Park",
            "Florida State Parks",
            _FSP + "myakka-river-state-park/experiences-amenities",
            ("myakka river state",),
            ((-82.3519, 27.1791, -82.1551, 27.2987),),
        ),
        LandManager(
            "Collier-Seminole State Park",
            "Florida State Parks",
            _FSP + "collier-seminole-state-park/experiences-amenities",
            ("collier seminole",),
            ((-81.6218, 25.9323, -81.5709, 26.0058),),
        ),
        LandManager(
            # The owner gave the page, 2026-12-09.
            "Picayune Strand State Forest",
            "Florida Forest Service",
            "https://www.fdacs.gov/Forest-Wildfire/Our-Forests/State-Forests"
            "/Picayune-Strand-State-Forest",
            ("picayune",),
            ((-81.6708, 25.9597, -81.4570, 26.1544),),
        ),
        LandManager(
            "Big Cypress National Preserve",
            "NPS",
            "https://www.nps.gov/bicy/planyourvisit/bicycling.htm",
            ("big cypress",),
            ((-81.3833, 25.6127, -80.8282, 26.2595),),
        ),
        LandManager(
            "Babcock/Webb WMA",
            "FWC",
            "https://myfwc.com/recreation/lead/babcockwebb/things-to-do/",
            ("babcock webb", "cecil m webb", "cecil webb"),
            ((-81.9739, 26.7989, -81.7597, 26.9468),),
        ),
    ),
    # The 2026-12-22 areas: a first manager each, read 2026-12-22 from its own page (each says
    # where its trails allow bikes), placed by name. More as their mountain-bike trails are
    # found on the map; West Virginia State Parks', Delaware State Parks' and the Monongahela
    # National Forest's pages refused this reader and are left out until read.
    "virginia-rest": (
        LandManager(
            "New River Trail State Park",
            "Virginia State Parks",
            _VSP + "new-river-trail",
            ("new river trail",),
            (),
        ),
    ),
    "west-virginia": (
        LandManager(
            "New River Gorge",
            "NPS",
            "https://www.nps.gov/neri/planyourvisit/biking.htm",
            ("new river gorge",),
            (),
        ),
    ),
    "maryland-delaware": (
        LandManager(
            "Tuckahoe State Park",
            "Maryland DNR",
            "https://dnr.maryland.gov/publiclands/Pages/eastern/tuckahoe.aspx",
            ("tuckahoe",),
            (),
        ),
    ),
}


# Areas whose land managers are many: written by scripts/build_land_managers.py from a list
# researched on each manager's own site, one file per area. The owner, 2026-12-20: "The new
# areas still point to MORE, which isn't correct. Try to find a land manager or some relevant
# map every time you add a mountain trail."
GEODATA = Path(__file__).resolve().parents[1] / "core" / "geodata"


def _from_file(area: str) -> tuple[LandManager, ...]:
    """An area's land managers from its file: each place's outline. Its names count only
    inside it: a park's name ("North Park", "South Park") is often another place's too."""
    rows = json.loads((GEODATA / f"land-managers-{area}.json").read_text())
    managers = []
    for row in rows:
        rings = tuple(tuple((x, y) for x, y in ring) for ring in row["rings"])
        boxes = tuple(
            (
                min(x for x, _ in r),
                min(y for _, y in r),
                max(x for x, _ in r),
                max(y for _, y in r),
            )
            for r in rings
        )
        managers.append(
            LandManager(
                row["name"],
                row["manager"],
                row["url"],
                tuple(row["words"]),
                boxes,
                words_within_boxes=True,
                places_by_box=row.get("places_by_box", True),
                rings=rings,
            )
        )
    return tuple(managers)


for _file in sorted(GEODATA.glob("land-managers-*.json")):
    _area = _file.stem.removeprefix("land-managers-")
    LAND_MANAGERS[_area] = LAND_MANAGERS.get(_area, ()) + _from_file(_area)


def _by_words(candidates, names):
    texts = [_normal(n) for n in names if n and n.strip()]
    found = None
    for candidate in candidates:
        for word in candidate.words:
            needle = _normal(word)
            if any(needle in text for text in texts) and (found is None or len(word) > found[0]):
                found = (len(word), candidate)
    return found[1] if found else None


def manager_for(
    area: str, *names: str | None, point: tuple[float, float] | None = None
) -> LandManager | None:
    """The land manager of a trail outside the home area: by its names (longest match), else
    the smallest preserve box that holds `point` ((lon, lat)); None where neither does. A
    catch-all name match (`fallback`) yields to a box that holds the trail."""
    candidates = LAND_MANAGERS.get(area, ())
    by_words = [
        m for m in candidates if not m.words_within_boxes or (point is not None and m.holds(*point))
    ]
    found = _by_words(by_words, names)
    if (found is None or found.fallback) and point is not None:
        holding = [(m.size_holding(*point), m) for m in candidates if m.places_by_box]
        holding = [(size, m) for size, m in holding if size is not None]
        found = min(holding, key=lambda pair: pair[0], default=(None, found))[1]
    return found


def system_for(*names: str | None) -> System | None:
    """The MORE system a trail's names place it in: the first system whose words appear, as
    whole words, in any of the names; None where none does. The longest match wins, so
    "Seneca Ridge" is never read as a shorter system's word."""
    return _by_words(SYSTEMS, names)


HOME = "dc-baltimore"


def link_for(
    *names: str | None, area: str | None = None, point: tuple[float, float] | None = None
) -> dict | None:
    """The link the trail page gives: `{"label", "url", "system"}`. In the home area (or
    with no area known) the system's MORE page where its names place it, else MORE's trail
    guide (`system` null). In another area the land manager's page (`manager_for`), else
    None."""
    if area is not None and area != HOME:
        manager = manager_for(area, *names, point=point)
        if manager is None:
            return None
        return {"label": manager.label, "url": manager.url, "system": manager.name}
    system = system_for(*names)
    if system is None:
        return {"label": GENERAL_LABEL, "url": GENERAL_URL, "system": None}
    return {
        "label": f"{system.name} on MORE: trailheads, trail info and conditions",
        "url": system.url,
        "system": system.name,
    }
