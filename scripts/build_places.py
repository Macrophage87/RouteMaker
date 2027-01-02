#!/usr/bin/env python3
"""Write the places to see (points of interest) for Plan's "Places to see" tab and Go's Sights.

Owner request (2026-10-14, "Points of interest tab, and farm stands as food" in
the v0.7.0 plan): "Could a points of interest tab be planned as well. Let's
categorize by things like museums, lighthouses, gardens, farmers markets, etc."
Built from the project's own extract, like the water and food files, and read
by frontend/src/lib/places.ts.

Categories, from the OSM wiki's tag definitions
(<https://wiki.openstreetmap.org/wiki/Tag:tourism%3Dmuseum>,
<https://wiki.openstreetmap.org/wiki/Tag:tourism%3Dgallery>,
<https://wiki.openstreetmap.org/wiki/Key:historic>,
<https://wiki.openstreetmap.org/wiki/Key:memorial>,
<https://wiki.openstreetmap.org/wiki/Tag:man_made%3Dlighthouse>,
<https://wiki.openstreetmap.org/wiki/Tag:leisure%3Dgarden>,
<https://wiki.openstreetmap.org/wiki/Key:garden:type>,
<https://wiki.openstreetmap.org/wiki/Tag:tourism%3Dviewpoint>,
<https://wiki.openstreetmap.org/wiki/Tag:amenity%3Dmarketplace>,
<https://wiki.openstreetmap.org/wiki/Tag:shop%3Dfarm>,
<https://wiki.openstreetmap.org/wiki/Tag:tourism%3Dzoo>,
<https://wiki.openstreetmap.org/wiki/Tag:tourism%3Daquarium>,
<https://wiki.openstreetmap.org/wiki/Tag:waterway%3Dwaterfall>,
<https://wiki.openstreetmap.org/wiki/Tag:natural%3Dpeak>,
<https://wiki.openstreetmap.org/wiki/Key:bridge>,
<https://wiki.openstreetmap.org/wiki/Tag:man_made%3Dbridge>,
<https://wiki.openstreetmap.org/wiki/Key:craft>,
<https://wiki.openstreetmap.org/wiki/Tag:tourism%3Dwine_cellar>), each with
its code in the file:

- "museum": tourism=museum or tourism=gallery.
- "historic": historic=monument, memorial, castle, fort, ruins or
  battlefield; or historic=building with tourism=attraction. A memorial that
  is a plaque, a stolperstein, a bench or a blue plaque (memorial=*) is left
  out: there are thousands and they are not a ride's destination. A ghost bike
  is not a sight; it has its own file (below).
- "lighthouse": man_made=lighthouse.
- "garden": leisure=garden (not garden:type=residential, private or
  community, which are not open to visitors), and any garden:type=arboretum.
- "viewpoint": tourism=viewpoint.
- "market": amenity=marketplace and shop=farm (farmers markets and farm
  stands; also in the Food file, scripts/build_food.py).
- "zoo": tourism=zoo, tourism=aquarium, and amenity=nature_centre (in use in
  OSM for nature centres; the PC refresh checks its count on taginfo).
- "nature": waterway=waterfall, and natural=peak with a name that at least
  PEAK_WIKIS wikis cover ("How well known", below): most named peaks are
  hilltops with nothing to ride to, and in West Virginia they were nearly
  half of all the places.
- "bridge": bridge=covered on a named way, or man_made=bridge with a tourism
  or historic tag.
- "drink": craft=brewery, winery or cider where the public can taste (also
  tagged amenity=pub, bar, biergarten or restaurant, or tasting=yes, or
  tourism=attraction or wine_cellar), and shop=wine with craft=winery. A
  production site with none of those is left out: unclear access is closed.

Every place needs a name (an unnamed viewpoint or ruin is no help in a list).
Public only: an access tag other than yes, public, permissive, designated or
customers leaves it out, as do disused=yes and abandoned=yes; places inside
airports, military sites and prisons are left out by the water layer's rule
and code. A place mapped twice (a node in its building) is one: the same name
within SAME_PLACE_M, about 200 ft (60 m), keeps the element with more details,
the node on a tie. When tags fit two categories, the first in CATEGORIES wins.

How well known ("s"): how many Wikipedias and their sister wikis cover the
place, from the item its OSM wikidata=* tag names (Wikidata's sitelinks count,
<https://www.wikidata.org/wiki/Wikidata:Licensing>, CC0). The map shows the
best known first. --wikidata asks Wikidata for the counts (network); without
it, a place keeps the count the file already has for it, and a place new to the
file has none, so give it when the map gains an area.

More to read: every card has a link (the owner, 2026-12-26: "Add links to more
information for all the attractions"). "web" is the place's website (website,
contact:website or url). "w" is the title of its English Wikipedia article: the
one its Wikidata item names, else the one its OSM wikipedia=en:* tag names if it
exists, else the only article within ARTICLE_NEAR_M whose title is the place's
name (`name_key`; an article on a town never counts). All three come from
Wikidata (CC0), under --wikidata; without it a place keeps the title the file
has. "c" is the town, for the card's first line and, with neither link, for a web
search of the name: its addr:city, else the nearest city within CITY_NEAR_M, else
the nearest city, town or village.

What it is ("t"), where the tags say more than the category's own words (`kind_of`,
KINDS): a peak rather than a waterfall, a statue rather than a historic site.

A brief description ("d"; the owner, 2026-12-26: "Links and a brief description")
comes from a hand list, scripts/place_descriptions.py, laid over the places.

Ghost bikes (memorial=ghost_bike) are memorials to riders killed there, not
sights (the owner, 2026-12-26: "Don't drop the ghost bikes, but they should be
something other than siteseeing", and "Put the person's name if known. Many
riders know the person"). They go to ghost-bikes.json beside the places file:
position and the person's name (`person_on`), left out where nobody is named
("Ghost Bike Memorial"). scripts/ghost_bikes.py then lays a hand list over them:
the ones OpenStreetMap misses, names, short texts and news links.

Kept: name, category, opening_hours and website, as the Food file keeps them.
A covered bridge (bridge=covered) is marked "cv" and named by its bridge:name
where it has one (the way's own name is usually the road's): the Scenic layer
(v0.8.0, frontend/src/lib/scenicLayer.ts) draws the
covered bridges and the viewpoints from this file. Nodes, ways and
multipolygon relations are read; an area (a closed way or a relation) sits at
the point deepest inside it, over all its outer rings with their holes
(`representative_point`; the 2026-11-08 hunt, G4), and an open way halfway
along it. Coordinates are rounded to 5 decimals, about 3 ft (1 m).

Run from the repository root with the development venv (osmium is in
requirements-dev.txt), with the rebuild's extract:

    .venv311/bin/python scripts/build_places.py \\
        --pbf <DATA_ROOT>/extracts/source.osm.pbf [--wikidata]

It writes frontend/src/amenity-data/places.json and ghost-bikes.json
(frontend/src/amenity-data/README.md).
"""

from __future__ import annotations

import argparse
import heapq
import http.client
import json
import math
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter
from collections.abc import Callable, Iterable
from dataclasses import dataclass, replace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_water_restrooms as water  # noqa: E402  (shared box, text and secured-area rules)
import ghost_bikes  # noqa: E402  (the hand list laid over OpenStreetMap's ghost bikes)
import place_descriptions  # noqa: E402  (the hand list of short descriptions)

REPO = Path(__file__).resolve().parents[1]
OUT = REPO / "frontend" / "src" / "amenity-data" / "places.json"
GHOST_BIKES_NAME = "ghost-bikes.json"  # written beside the places file
ALSO_FOUND = "ghost-bikes-found.json, a hand list with a source for each"
SOURCE = "OpenStreetMap contributors, ODbL 1.0"
COVERAGE_BBOX = water.COVERAGE_BBOX

# In the order a tie is settled, with the words the build prints.
CATEGORIES = {
    "museum": "museums and galleries",
    "historic": "historic sites and monuments",
    "lighthouse": "lighthouses",
    "garden": "gardens and arboretums",
    "viewpoint": "viewpoints",
    "market": "farmers markets and farm stands",
    "zoo": "zoos, aquariums and nature centers",
    "nature": "waterfalls and peaks",
    "bridge": "covered and notable bridges",
    "drink": "breweries, wineries and cideries",
}
# What a place is, where that is not the category's own word: museum, historic site, garden, market
# and waterfall (frontend/src/lib/places.ts CATEGORIES and KINDS). In use on 2026-12-26, each by 30
# places or more.
KINDS = frozenset({
    "gallery", "farm", "peak", "memorial", "war", "statue", "monument", "ruins", "battlefield",
    "fort", "botanical",
})  # fmt: skip
OPEN_ACCESS = frozenset({"yes", "public", "permissive", "designated", "customers"})
HISTORIC = frozenset({"monument", "memorial", "castle", "fort", "ruins", "battlefield"})
SMALL_MEMORIALS = frozenset({"plaque", "stolperstein", "bench", "blue_plaque"})
# Words a ghost bike's mapped name can be made of without naming anybody.
NOT_A_NAME = frozenset(
    "a an and at bicycle bicyclist bike biker cyclist dead died fallen for ghost here in "
    "intersection killed memorial memory of rider roadside the to unidentified unknown "
    "unnamed white".split()
)
# "Ghost bike memorial for", before the person's name, and "ghost bike" after it.
_BIKE = r"(?:(?:white|memorial)\s+)*(?:ghost\s*(?:bike|bicycle)|memorial)(?:\s+memorial)?"
_BEFORE_NAME = re.compile(
    rf"^{_BIKE}\s*(?:[:\u2013-]|(?:in\s+(?:loving\s+)?memory\s+of|for|of|to|honoring)\b)\s*", re.I
)
_AFTER_NAME = re.compile(rf"(?:'s|\u2019s)?\s*[,:\u2013-]?\s*\(?\b{_BIKE}\)?$", re.I)
# A peak is a place to see when this many wikis cover it. Our default, unmeasured.
PEAK_WIKIS = 3
WIKIDATA_URL = "https://query.wikidata.org/sparql"
WIKIDATA_BATCH = 400
# Items Wikidata may fail to know (a mistyped or deleted item in OSM) before the answer counts as
# incomplete. Our default, unmeasured.
WIKIDATA_MISSING = 0.02
# An untagged place's article sits this near it. Our default.
ARTICLE_NEAR_M = 500.0
# This near when only part of the title is the name: "George Washington (Fairbanks)" is not every
# statue of him nearby (2026-12-26, one wrong of 66 found; the right ones sat within 110 m).
ARTICLE_PART_NEAR_M = 150.0
# Sites whose address now opens something else: each showed a casino or betting page in a
# place's name on 2026-12-26. OpenStreetMap still has them; take one out once it is fixed.
TAKEN_OVER = frozenset(
    {
        "hdgcoloredschool.net",
        "honfleurgallery.com",
        "veteransmuseummov.org",
        "wearethelemoncollective.com",
    }
)

# A web search does better with a city this near than with the village beside the place. Our
# default, unmeasured.
CITY_NEAR_M = 8000.0
DC_BOX = (-77.12, 38.79, -76.9, 39.0)
# The nearby articles are asked for in squares of this many degrees.
ARTICLE_SQUARE = 0.5
# A title's last part that makes it a town's article ("Fort Hunt, Virginia"), not the place's.
STATES = frozenset({
    "virginia", "maryland", "west virginia", "pennsylvania", "delaware", "florida", "ohio",
    "new jersey", "kentucky", "tennessee", "north carolina", "south carolina", "georgia", "alabama",
    "dc",
})  # fmt: skip
TOWNS = frozenset({"city", "town", "village"})
CLOSED_GARDENS = frozenset({"residential", "private", "community"})
CRAFTS = frozenset({"brewery", "winery", "cider"})
TASTING_AMENITY = frozenset({"pub", "bar", "biergarten", "restaurant"})
SAME_PLACE_M = 60.0  # about 200 ft
# Keys that can make a place; the extract's cheap first test.
KEYS = ("tourism", "historic", "man_made", "leisure", "amenity", "shop", "waterway", "natural",
        "bridge", "craft")  # fmt: skip


@dataclass(frozen=True)
class Place:
    osm: str
    lon: float
    lat: float
    category: str
    name: str
    hours: str | None = None
    website: str | None = None
    # bridge=covered (the Scenic layer's covered bridges, v0.8.0).
    covered: bool = False
    # The Wikidata item (its first, where OSM has several), and how many wikis cover it.
    wikidata: str | None = None
    wikis: int = 0
    peak: bool = False
    # Its English Wikipedia article's title: from OSM's tag as read, then as `with_links` finds it.
    article: str | None = None
    # Its town: addr:city as read, then as `with_links` finds it.
    town: str | None = None
    # A KINDS code.
    kind: str | None = None


@dataclass(frozen=True)
class Town:
    name: str
    lon: float
    lat: float
    city: bool = False


@dataclass(frozen=True)
class GhostBike:
    osm: str
    lon: float
    lat: float
    name: str | None = None


def is_ghost_bike(tags: dict[str, str]) -> bool:
    return "ghost_bike" in (tags.get("memorial"), tags.get("memorial:type"), tags.get("historic"))


def person_of(name: str | None) -> str | None:
    """The person a ghost bike's mapped name gives, or None when it names nobody."""
    name = water._text(name)
    if not name:
        return None
    name = _AFTER_NAME.sub("", _BEFORE_NAME.sub("", name)).strip()
    words = re.findall(r"\w+", name.casefold())
    return None if all(w in NOT_A_NAME for w in words) else name


def person_on(tags: dict[str, str]) -> str | None:
    """The person a ghost bike is for: its name, its subject, or a description that opens "Ghost
    bike in memory of", up to the first comma (an age or a date follows). Words that do not all
    read as a name ("an unidentified cyclist who") are not one."""
    if person := person_of(tags.get("name")) or person_of(tags.get("subject")):
        return person
    said = (tags.get("description") or "").strip()
    if not (opening := _BEFORE_NAME.match(said)):
        return None
    name = re.split(r"[,;\n]", said[opening.end() :])[0].strip().rstrip(".")
    words = name.split()
    if not 2 <= len(words) <= 5 or any(w[0].islower() for w in words):
        return None
    return person_of(name)


def ghost_bike(osm: str, tags: dict[str, str], lon: float, lat: float) -> GhostBike | None:
    """A ghost bike standing where a rider passes, named or not; None for anything else."""
    if not (is_ghost_bike(tags) and is_open_to_public(tags) and water.in_coverage(lon, lat)):
        return None
    return GhostBike(osm, round(lon, 5), round(lat, 5), person_on(tags))


def is_dc_boundary_stone(tags: dict[str, str]) -> bool:
    """One of DC's 40 boundary stones, which the map already has (lib/boundaryStones.ts)."""
    return "Boundary Marker of the Original District of Columbia" in tags.get("name", "")


def _historic(tags: dict[str, str]) -> bool:
    kind = tags.get("historic")
    if kind == "memorial" and tags.get("memorial") in SMALL_MEMORIALS:
        return False
    if kind in HISTORIC:
        return True
    return kind == "building" and tags.get("tourism") == "attraction"


def _garden(tags: dict[str, str]) -> bool:
    kind = tags.get("garden:type")
    if kind == "arboretum":
        return True
    return tags.get("leisure") == "garden" and kind not in CLOSED_GARDENS


def _drink(tags: dict[str, str]) -> bool:
    if tags.get("shop") == "wine" and tags.get("craft") == "winery":
        return True
    if tags.get("craft") not in CRAFTS:
        return False
    return (
        tags.get("amenity") in TASTING_AMENITY
        or tags.get("tasting") == "yes"
        or tags.get("tourism") in ("attraction", "wine_cellar")
    )


def category_of(tags: dict[str, str]) -> str | None:
    """The place's category (a CATEGORIES key), or None when it is none of them."""
    if is_ghost_bike(tags) or is_dc_boundary_stone(tags):
        return None
    tourism = tags.get("tourism")
    if tourism in ("museum", "gallery"):
        return "museum"
    if _historic(tags):
        return "historic"
    if tags.get("man_made") == "lighthouse":
        return "lighthouse"
    if _garden(tags):
        return "garden"
    if tourism == "viewpoint":
        return "viewpoint"
    if tags.get("amenity") == "marketplace" or tags.get("shop") == "farm":
        return "market"
    if tourism in ("zoo", "aquarium") or tags.get("amenity") == "nature_centre":
        return "zoo"
    if tags.get("waterway") == "waterfall" or tags.get("natural") == "peak":
        return "nature"
    if tags.get("bridge") == "covered" or (
        tags.get("man_made") == "bridge" and ("tourism" in tags or "historic" in tags)
    ):
        return "bridge"
    if _drink(tags):
        return "drink"
    return None


def kind_of(category: str, tags: dict[str, str]) -> str | None:
    """The KINDS code that says more than the category does, or None."""
    if category == "museum":
        return "gallery" if tags.get("tourism") == "gallery" else None
    if category == "market":
        return None if tags.get("amenity") == "marketplace" else "farm"
    if category == "nature":
        return None if tags.get("waterway") == "waterfall" else "peak"
    if category == "garden":
        return "botanical" if tags.get("garden:type") == "botanical" else None
    if category != "historic":
        return None
    historic = tags.get("historic")
    if historic in ("memorial", "monument"):
        if "statue" in (tags.get("memorial"), tags.get("artwork_type")):
            return "statue"
        return "war" if tags.get("memorial") == "war_memorial" else historic
    return historic if historic in KINDS else None


def is_open_to_public(tags: dict[str, str]) -> bool:
    access = tags.get("access")
    if access is not None and access not in OPEN_ACCESS:
        return False
    return tags.get("disused") != "yes" and tags.get("abandoned") != "yes"


def classify(osm: str, tags: dict[str, str], lon: float, lat: float) -> Place | None:
    """The place to see, or None when it is not one the tab shows."""
    category = category_of(tags)
    if category is None or not is_open_to_public(tags):
        return None
    covered = category == "bridge" and tags.get("bridge") == "covered"
    # A covered bridge's own name ("Roddy Road Covered Bridge"), not the road's, where mapped.
    name = (covered and water._text(tags.get("bridge:name"))) or water._text(tags.get("name"))
    if not name:
        return None
    if not water.in_coverage(lon, lat):
        return None
    return Place(
        osm=osm,
        lon=round(lon, 5),
        lat=round(lat, 5),
        category=category,
        name=name,
        hours=water._text(tags.get("opening_hours")),
        website=_website(tags),
        covered=covered,
        wikidata=_item(tags.get("wikidata")),
        peak=category == "nature" and tags.get("waterway") != "waterfall",
        article=_article(tags.get("wikipedia")),
        town=water._text(tags.get("addr:city")),
        kind=kind_of(category, tags),
    )


def _item(value: str | None) -> str | None:
    first = (value or "").split(";")[0].strip()
    return first if re.fullmatch(r"Q[1-9]\d*", first) else None


def _website(tags: dict[str, str]) -> str | None:
    """The place's own website, unless someone else has taken the address over."""
    url = water.website_of(tags) or water.website_of({"website": tags.get("url", "")})
    host = (urllib.parse.urlsplit(url).hostname or "").removeprefix("www.") if url else ""
    return None if host in TAKEN_OVER else url


def _article(value: str | None) -> str | None:
    """The title in wikipedia=en:Title, without a section."""
    lang, _, title = (value or "").partition(":")
    return title.split("#")[0].replace("_", " ").strip() or None if lang == "en" else None


def _richness(p: Place) -> tuple[int, int]:
    return (bool(p.hours) + bool(p.website), p.osm.startswith("n"))


def merge_duplicates(places: list[Place]) -> list[Place]:
    """One place per name (and category) within SAME_PLACE_M; see the docstring."""
    kept: dict[tuple[str, str], list[Place]] = {}
    for p in sorted(places, key=_richness, reverse=True):
        group = kept.setdefault((p.name.casefold(), p.category), [])
        twin = next(
            (
                i
                for i, k in enumerate(group)
                if water._metres(p.lon, p.lat, k.lon, k.lat) <= SAME_PLACE_M
            ),
            None,
        )
        if twin is None:
            group.append(p)
        else:
            k = group[twin]
            group[twin] = replace(
                k,
                hours=k.hours or p.hours,
                website=k.website or p.website,
                covered=k.covered or p.covered,
                wikidata=k.wikidata or p.wikidata,
                article=k.article or p.article,
                town=k.town or p.town,
            )
    return [p for group in kept.values() for p in group]


# --- How well known -----------------------------------------------------------------------


def fetch_wikis(items: Iterable[str], ask: Callable[[str], dict] | None = None) -> dict[str, int]:
    """How many wikis cover each Wikidata item. Raises when the answer is incomplete, so a
    half-answered run never reads as places nobody has heard of."""
    ask = ask or _ask_wikidata
    wanted = sorted(set(items))
    found: dict[str, int] = {}
    for i in range(0, len(wanted), WIKIDATA_BATCH):
        values = " ".join(f"wd:{q}" for q in wanted[i : i + WIKIDATA_BATCH])
        # An item merged into another answers through the one it now is.
        answer = ask(
            f"SELECT ?i ?n WHERE {{ VALUES ?i {{ {values} }} "
            "?i owl:sameAs?/wikibase:sitelinks ?n }"
        )
        for row in answer["results"]["bindings"]:
            q = row["i"]["value"].rsplit("/", 1)[-1]
            found[q] = max(found.get(q, 0), int(row["n"]["value"]))
    missing = [q for q in wanted if q not in found]
    if len(missing) > WIKIDATA_MISSING * len(wanted):
        raise ValueError(
            f"Wikidata answered for {len(found):,} of {len(wanted):,} items; nothing written. "
            "Run it again, or without --wikidata to keep the counts the file has"
        )
    if missing:
        print(f"not in Wikidata, counted as covered by none: {', '.join(missing)}")
    return found


def _ask_wikidata(query: str) -> dict:
    request = urllib.request.Request(
        WIKIDATA_URL,
        data=urllib.parse.urlencode({"query": query}).encode(),
        headers={
            "User-Agent": "places-data-build/1.0",
            "Accept": "application/sparql-results+json",
        },
    )
    for wait in (10, 30, None):
        try:
            with urllib.request.urlopen(request, timeout=90) as answer:
                return json.load(answer)
        except urllib.error.HTTPError as error:
            if wait is None or error.code not in (429, 500, 502, 503, 504):
                raise
        except (OSError, http.client.HTTPException, json.JSONDecodeError):
            # A timeout, a dropped connection or an answer cut short.
            if wait is None:
                raise
        time.sleep(wait)
    raise AssertionError("unreachable")


def kept_values(path: Path, key: str) -> dict:
    """The values the file already has under `key`, by OSM element."""
    if not path.is_file():
        return {}
    doc = json.loads(path.read_text(encoding="utf-8"))
    return {p["id"]: p[key] for p in doc["points"] if key in p}


def with_wikis(places: list[Place], count: Callable[[Place], int]) -> tuple[list[Place], int]:
    """The places with their counts, less the peaks too few wikis cover, and how many those are."""
    counted = [replace(p, wikis=count(p)) for p in places]
    kept = [p for p in counted if not p.peak or p.wikis >= PEAK_WIKIS]
    return kept, len(counted) - len(kept)


# --- More to read -------------------------------------------------------------------------

_ON_ENWIKI = "?a schema:isPartOf <https://en.wikipedia.org/>; schema:name ?t"


def name_key(name: str) -> str:
    """A name for comparing: no case, accents, punctuation, "the" in front, or "&" for "and"."""
    plain = unicodedata.normalize("NFKD", name.replace("&", " and "))
    plain = "".join(c for c in plain if not unicodedata.combining(c))
    plain = re.sub(r"['\u2019.]", "", plain).casefold()
    return re.sub(r"^the ", "", " ".join(re.findall(r"[^\W_]+", plain)))


def title_keys(title: str) -> set[str]:
    """The names an article's title can stand for: whole, and without what tells it from others of
    the name ("Christ Church (Alexandria, Virginia)"). None for a town's ("Fort Hunt, Virginia")."""
    bare = re.sub(r"\s*\([^)]*\)$", "", title)
    head, _, tail = bare.partition(", ")
    if tail and name_key(tail.split(", ")[-1]) in STATES and bare == title:
        return set()
    return {name_key(title), name_key(bare), name_key(head)} - {""}


def fetch_articles(items: Iterable[str], ask: Callable[[str], dict] | None = None) -> dict:
    """Each Wikidata item's English Wikipedia article, by title; items without one left out."""
    ask = ask or _ask_wikidata
    wanted = sorted(set(items))
    found: dict[str, str] = {}
    for i in range(0, len(wanted), WIKIDATA_BATCH):
        values = " ".join(f"wd:{q}" for q in wanted[i : i + WIKIDATA_BATCH])
        answer = ask(
            f"SELECT ?w ?t WHERE {{ VALUES ?w {{ {values} }} "
            f"?w owl:sameAs?/^schema:about ?a . {_ON_ENWIKI} }}"
        )
        for row in answer["results"]["bindings"]:
            found[row["w"]["value"].rsplit("/", 1)[-1]] = row["t"]["value"]
    return found


def existing_titles(titles: Iterable[str], ask: Callable[[str], dict] | None = None) -> set[str]:
    """Which of the titles OSM names are articles today."""
    ask = ask or _ask_wikidata
    wanted = sorted(set(titles))
    found: set[str] = set()
    for i in range(0, len(wanted), WIKIDATA_BATCH):
        values = " ".join(
            json.dumps(t, ensure_ascii=False) + "@en" for t in wanted[i : i + WIKIDATA_BATCH]
        )
        answer = ask(f"SELECT ?t WHERE {{ VALUES ?t {{ {values} }} {_ON_ENWIKI} }}")
        found |= {row["t"]["value"] for row in answer["results"]["bindings"]}
    return found


def articles_near(places: list[Place], ask: Callable[[str], dict] | None = None) -> dict[str, str]:
    """By OSM element, the one article within ARTICLE_NEAR_M whose title is the place's name.
    Two such articles are a guess, so neither."""
    ask = ask or _ask_wikidata
    squares: dict[tuple[int, int], list[Place]] = {}
    for p in places:
        at = (math.floor(p.lon / ARTICLE_SQUARE), math.floor(p.lat / ARTICLE_SQUARE))
        squares.setdefault(at, []).append(p)
    found: dict[str, str] = {}
    margin = 0.01  # past ARTICLE_NEAR_M on each side
    for (x, y), here in sorted(squares.items()):
        west, south = x * ARTICLE_SQUARE - margin, y * ARTICLE_SQUARE - margin
        east, north = (x + 1) * ARTICLE_SQUARE + margin, (y + 1) * ARTICLE_SQUARE + margin
        answer = ask(
            "SELECT ?t ?at WHERE { SERVICE wikibase:box { ?i wdt:P625 ?at . "
            f'bd:serviceParam wikibase:cornerSouthWest "Point({west:.3f} {south:.3f})"'
            "^^geo:wktLiteral . "
            f'bd:serviceParam wikibase:cornerNorthEast "Point({east:.3f} {north:.3f})"'
            f"^^geo:wktLiteral }} ?a schema:about ?i . {_ON_ENWIKI} }}"
        )
        by_name: dict[str, list[tuple[str, float, float]]] = {}
        for row in answer["results"]["bindings"]:
            if at := re.fullmatch(r"Point\((\S+) (\S+)\)", row["at"]["value"], re.I):
                title = row["t"]["value"]
                for key in title_keys(title):
                    by_name.setdefault(key, []).append((title, float(at[1]), float(at[2])))
        for p in here:
            near = {
                title
                for title, lon, lat in by_name.get(name_key(p.name), ())
                if water._metres(p.lon, p.lat, lon, lat)
                <= (ARTICLE_NEAR_M if name_key(title) == name_key(p.name) else ARTICLE_PART_NEAR_M)
            }
            if len(near) == 1:
                found[p.osm] = near.pop()
    return found


def find_articles(places: list[Place], ask: Callable[[str], dict] | None = None) -> dict[str, str]:
    """Each place's English Wikipedia article, by OSM element (the docstring's "More to read")."""
    of_item = fetch_articles((p.wikidata for p in places if p.wikidata), ask)
    real = existing_titles((p.article for p in places if p.article), ask)
    found: dict[str, str] = {}
    for p in places:
        if title := of_item.get(p.wikidata or "") or (p.article if p.article in real else None):
            found[p.osm] = title
    # A place whose item has no article has none to find.
    untagged = [p for p in places if p.osm not in found and not p.wikidata]
    return found | articles_near(untagged, ask)


def with_links(places: list[Place], articles: dict[str, str], towns: list[Town]) -> list[Place]:
    """The places with their articles and their towns."""

    def town_of(p: Place) -> str | None:
        name = p.town or nearest(p)
        # Washington alone finds the state, and a rider here takes it as DC.
        west, south, east, north = DC_BOX
        in_dc = west <= p.lon <= east and south <= p.lat <= north
        if name not in ("Washington", "Washington, D.C."):
            return name
        if in_dc:
            return "Washington DC"
        return "Washington, " + ("Pennsylvania" if p.lat > 39.72 else "Virginia")

    def nearest(p: Place) -> str | None:
        if not towns:
            return None
        away = [(water._metres(p.lon, p.lat, t.lon, t.lat), t) for t in towns]
        cities = [(d, t) for d, t in away if t.city and d <= CITY_NEAR_M]
        return min(cities or away, key=lambda a: a[0])[1].name

    return [replace(p, article=articles.get(p.osm), town=town_of(p)) for p in places]


def read_extract(path: Path) -> tuple[list[Place], list[GhostBike], Counter, list[Town]]:
    """The places in the extract, its ghost bikes, how many secured areas left out, by kind, and
    its towns."""

    def wanted(t) -> bool:
        if is_ghost_bike(t) or (t.get("place") in TOWNS and "name" in t):
            return True
        if not any(k in t for k in KEYS):
            return False
        return category_of(dict(t)) is not None

    elements, secured = read_elements(path, wanted)
    kept, left_out = water.leave_out_secured(elements, secured)
    found = [p for e in kept if (p := classify(e.osm, e.tags, e.lon, e.lat))]
    bikes = [b for e in kept if (b := ghost_bike(e.osm, e.tags, e.lon, e.lat))]
    towns = [
        Town(e.tags["name"], e.lon, e.lat, e.tags["place"] == "city")
        for e in elements
        if e.osm[0] == "n" and e.tags.get("place") in TOWNS and "name" in e.tags
    ]
    return merge_duplicates(found), bikes, left_out, towns


def read_elements(
    path: Path, wanted: Callable[..., bool]
) -> tuple[list[water.Element], list[water.SecuredArea]]:
    """The extract's elements whose tags are `wanted`, each at its point, and its secured areas
    (also scripts/build_campsites.py's reader)."""
    import osmium

    elements: list[water.Element] = []
    secured: list[water.SecuredArea] = []

    class Handler(osmium.SimpleHandler):
        def node(self, n):
            if wanted(n.tags):
                elements.append(
                    water.Element(f"n{n.id}", dict(n.tags), n.location.lon, n.location.lat)
                )

        def way(self, w):
            if not wanted(w.tags):
                return
            nodes = [nd for nd in w.nodes if nd.location.valid()]
            closed = len(nodes) > 1 and nodes[0].ref == nodes[-1].ref
            if closed:
                nodes = nodes[:-1]
            if not nodes:
                return
            points = [(nd.location.lon, nd.location.lat) for nd in nodes]
            if closed and len(points) >= 3:
                lon, lat = representative_point([[points]])
            else:
                lon, lat = middle_of_line(points)
            elements.append(water.Element(f"w{w.id}", dict(w.tags), lon, lat))

        def area(self, a):
            t = a.tags
            try:
                if not a.from_way() and wanted(t):
                    polygons = []
                    for outer in a.outer_rings():
                        ring = [(n.lon, n.lat) for n in outer]
                        holes = [[(n.lon, n.lat) for n in inner] for inner in a.inner_rings(outer)]
                        polygons.append([ring[:-1] or ring, *(h[:-1] or h for h in holes)])
                    if polygons:
                        lon, lat = representative_point(polygons)
                        elements.append(water.Element(f"r{a.orig_id()}", dict(t), lon, lat))
                    return
                if not ("aeroway" in t or "landuse" in t or "military" in t or "amenity" in t):
                    return
                kind = water.secured_kind(dict(t))
                if kind is None:
                    return
                for outer in a.outer_rings():
                    ring = tuple((n.lon, n.lat) for n in outer)
                    holes = tuple(
                        tuple((n.lon, n.lat) for n in inner) for inner in a.inner_rings(outer)
                    )
                    secured.append(water.SecuredArea(kind, ring, holes))
            except osmium.InvalidLocationError:
                return

    Handler().apply_file(str(path), locations=True)
    return elements, secured


# --- Where an area sits -------------------------------------------------------------------
#
# A way or relation used to sit at its outer ring's vertex mean, and a relation at its
# first outer ring's only. The mean is pulled towards densely noded edges (a shoreline), and
# for a U or L shape it falls outside the area (the 2026-11-08 hunt, G4: a horseshoe garden
# round a pond sat in the pond); a battlefield of many parcels sat in whichever came first.
# "Places to see" adds the point as a through via (App.tsx addSightStop), which the router
# snaps to the nearest edge, so a point outside the area routes to whatever lies beside it.
# Now an area sits at its pole of inaccessibility (Mapbox's polylabel: the point inside it
# farthest from its edges), over every outer ring with its holes, the largest such circle
# winning: a point always inside the area, as deep in it as it goes.

# How close to the best point polylabel stops, in degrees of latitude (about 1 m).
POLE_PRECISION = 1e-5


def _plane(rings, lat0: float):
    """Rings in a local plane: lon scaled by cos(lat0), so distances are alike both ways."""
    k = math.cos(math.radians(lat0))
    return [[(x * k, y) for x, y in ring] for ring in rings], k


def _ring_distance(x: float, y: float, rings) -> float:
    """Signed distance from (x, y) to the polygon's edges: positive inside, negative out."""
    inside = False
    best = math.inf
    for ring in rings:
        n = len(ring)
        for i in range(n):
            ax, ay = ring[i]
            bx, by = ring[(i + 1) % n]
            if (ay > y) != (by > y) and x < (bx - ax) * (y - ay) / (by - ay) + ax:
                inside = not inside
            dx, dy = bx - ax, by - ay
            t = 0.0 if dx == dy == 0 else ((x - ax) * dx + (y - ay) * dy) / (dx * dx + dy * dy)
            t = min(max(t, 0.0), 1.0)
            best = min(best, math.hypot(x - (ax + t * dx), y - (ay + t * dy)))
    return best if inside else -best


def pole_of(rings) -> tuple[float, float, float]:
    """(lon, lat, depth): the point of a polygon (outer ring first, then its holes, each a
    list of (lon, lat)) farthest inside it, and how far that is from its nearest edge in the
    plane's degrees. Mapbox's polylabel, on a grid refined where it can still do better."""
    outer = [p for p in rings[0]]
    lat0 = sum(y for _, y in outer) / len(outer)
    plane, k = _plane(rings, lat0)
    xs = [x for x, _ in plane[0]]
    ys = [y for _, y in plane[0]]
    west, east, south, north = min(xs), max(xs), min(ys), max(ys)
    size = min(east - west, north - south)
    if size <= 0:
        return outer[0][0], outer[0][1], 0.0

    def cell(x, y, h):
        d = _ring_distance(x, y, plane)
        return (-(d + h * math.sqrt(2)), x, y, h, d)

    queue = []
    h = size / 2
    x = west
    while x < east:
        y = south
        while y < north:
            heapq.heappush(queue, cell(x + h, y + h, h))
            y += size
        x += size
    # The centroid of the outer ring's area, then the bounding box's middle, as first guesses.
    area = cx = cy = 0.0
    ring = plane[0]
    for i in range(len(ring)):
        ax, ay = ring[i]
        bx, by = ring[(i + 1) % len(ring)]
        f = ax * by - bx * ay
        cx += (ax + bx) * f
        cy += (ay + by) * f
        area += f * 3
    best = cell(cx / area, cy / area, 0) if area else cell(xs[0], ys[0], 0)
    middle = cell((west + east) / 2, (south + north) / 2, 0)
    if middle[4] > best[4]:
        best = middle
    for _ in range(20000):
        if not queue:
            break
        c = heapq.heappop(queue)
        if c[4] > best[4]:
            best = c
        if -c[0] - best[4] <= POLE_PRECISION:
            continue
        half = c[3] / 2
        for dx in (-half, half):
            for dy in (-half, half):
                heapq.heappush(queue, cell(c[1] + dx, c[2] + dy, half))
    return best[1] / k, best[2], best[4]


def representative_point(polygons) -> tuple[float, float]:
    """The place's point for an area of one or more polygons (each its outer ring, then its
    holes): the deepest point of the polygon that holds the deepest one."""
    poles = [pole_of(p) for p in polygons if p and len(p[0]) >= 3]
    lon, lat, _ = max(poles, key=lambda p: p[2])
    return lon, lat


def middle_of_line(points) -> tuple[float, float]:
    """The point halfway along an open way (a covered bridge on a road's way)."""
    steps = [math.dist(a, b) for a, b in zip(points, points[1:], strict=False)]
    half = sum(steps) / 2
    for (a, b), step in zip(zip(points, points[1:], strict=False), steps, strict=True):
        if step and half <= step:
            t = half / step
            return a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t
        half -= step
    return points[-1]


def _sort_key(p: Place | GhostBike) -> tuple[str, int]:
    return (p.osm[0], int(p.osm[1:]))


def document(places: list[Place]) -> dict:
    """The file the front end reads: short keys, absent fields left out."""
    points = []
    for p in sorted(places, key=_sort_key):
        d: dict = {"id": p.osm, "x": p.lon, "y": p.lat, "k": p.category, "n": p.name}
        if p.kind:
            d["t"] = p.kind
        if p.hours:
            d["h"] = p.hours
        if p.website:
            d["web"] = p.website
        if p.covered:
            d["cv"] = 1
        if p.wikis:
            d["s"] = p.wikis
        if p.article:
            d["w"] = p.article
        if p.town:
            d["c"] = p.town
        points.append(d)
    return {"source": SOURCE, "points": points}


def ghost_bikes_document(bikes: list[GhostBike], found: Iterable[dict] = ()) -> dict:
    """OpenStreetMap's ghost bikes with the hand list `found` (scripts/ghost_bikes.py) over them."""
    here = [e for e in found if "lat" not in e or water.in_coverage(e["lon"], e["lat"])]
    points = []
    for b in sorted(bikes, key=_sort_key):
        d: dict = {"id": b.osm, "x": b.lon, "y": b.lat}
        if b.name:
            d["n"] = b.name
        points.append(d)
    return {"source": SOURCE, "also": ALSO_FOUND, "points": ghost_bikes.merge(points, here)}


def write_document(doc: dict, out: Path) -> int:
    """Write the file, one place per line; its size in bytes."""
    lines = [json.dumps(p, ensure_ascii=False, separators=(",", ":")) for p in doc["points"]]
    text = (
        '{"source":'
        + json.dumps(doc["source"])
        + (',"also":' + json.dumps(doc["also"]) if "also" in doc else "")
        + ',"points":[\n'
        + ",\n".join(lines)
        + ("\n" if lines else "")
        + "]}\n"
    )
    out.parent.mkdir(parents=True, exist_ok=True)
    data = text.encode("utf-8")
    out.write_bytes(data)
    return len(data)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--pbf", type=Path, required=True, help="<DATA_ROOT>/extracts/source.osm.pbf"
    )
    parser.add_argument("--out", type=Path, default=OUT)
    parser.add_argument(
        "--wikidata",
        action="store_true",
        help="ask Wikidata how well known each is, and for its article (network)",
    )
    args = parser.parse_args(argv)
    places, bikes, left_out, towns = read_extract(args.pbf)
    if args.wikidata:
        wikis = fetch_wikis(p.wikidata for p in places if p.wikidata)
        places, low = with_wikis(places, lambda p: wikis.get(p.wikidata or "", 0))
        articles = find_articles(places)
    else:
        had = kept_values(args.out, "s")
        places, low = with_wikis(places, lambda p: had.get(p.osm, 0))
        articles = kept_values(args.out, "w")
    places = with_links(places, articles, towns)
    doc = document(places)
    doc["points"], undescribed = place_descriptions.lay(doc["points"], place_descriptions.load())
    size = write_document(doc, args.out)
    by = Counter(p.category for p in places)
    kinds = ", ".join(f"{words} {by[k]}" for k, words in CATEGORIES.items() if by[k])
    print(f"{len(places)} places ({kinds or 'none'})")
    print(
        f"{sum(1 for p in places if p.wikis)} covered by a wiki"
        + ("" if args.wikidata else " (counts kept from the file; --wikidata asks again)")
        + f"; peaks under {PEAK_WIKIS} wikis left out: {low}"
    )
    print(
        f"links: {sum(1 for p in places if p.website)} websites, "
        f"{sum(1 for p in places if p.article)} Wikipedia articles, "
        f"{sum(1 for p in places if not (p.website or p.article))} with a web search only"
    )
    print(
        f"{sum(1 for p in doc['points'] if 'd' in p)} with a description; "
        f"{undescribed} in place-descriptions.json for no place of that name here"
    )
    lo = ", ".join(f"{k} {n}" for k, n in sorted(left_out.items())) or "none"
    print(f"left out inside airports, military sites and prisons: {sum(left_out.values())} ({lo})")
    print(f"{args.out}: {size:,} bytes")
    ghosts = args.out.with_name(GHOST_BIKES_NAME)
    doc = ghost_bikes_document(bikes, ghost_bikes.load())
    size = write_document(doc, ghosts)
    named = sum(1 for p in doc["points"] if "n" in p)
    print(
        f"{len(doc['points'])} ghost bikes, {named} with the person's name "
        f"({len(bikes)} in the extract)"
    )
    print(f"{ghosts}: {size:,} bytes")
    return 0


if __name__ == "__main__":
    sys.exit(main())
