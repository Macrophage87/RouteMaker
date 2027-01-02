"""Place search and place names: the self-hosted Photon, and our own route network.

PLAN.md:60 and :65: Photon is reachable only through the API, which proxies it
under a per-client limit, since Photon has no notion of a client and cannot
limit anyone itself. Both endpoints work signed out (PLAN.md's owner
amendments of 2026-09-27).

This module is the proxy's client and its answer's shape. It is not an open
proxy: the Photon URL is built here from a fixed path and from nothing but the
parameters named below - the query, an optional location bias, a result count
and a language this index was imported with - and every search is fenced to
the map's areas (`routemaker.coverage`) by Photon's own `bbox` parameter, with each
result checked against the areas again on the way out. What comes back is a small list
of `{name, label, lon, lat, kind, osm_type, osm_id, osm_key, osm_value, way_in}`, never
Photon's own GeoJSON, so nothing Photon adds to its answer reaches a visitor by
accident.

Naming a route point is not Photon's nearest object. Photon keeps a way as one
point at its centroid, so the nearest object to a point on a trail is as often
a house on the next street (round-1 review: eight trail points, none named for
their trail). A point is named from the road or trail it snaps to on our own
graph - the standard router's `/locate`, which gives each edge's OSM names -
and only when no named edge is within `EDGE_NAME_RADIUS_M` does Photon supply
a nearby place, worded "near X".
"""

from __future__ import annotations

import http.client
import json
import re
import urllib.error
import urllib.parse
import urllib.request

from django.conf import settings

from core import boundary_stones, place_kinds, spot_search
from routemaker import coverage
from routemaker.describe import ROUTE_NUMBER
from routemaker.geo import Point, haversine

# Photon's data is OpenStreetMap's (ODbL); the geocoder itself is Photon. Brief, as
# every credit is (OWNER-DECISIONS 306); docs/SOURCES.md has the full references.
ATTRIBUTION = (
    "© OpenStreetMap contributors (ODbL)",
    "Photon",
)

# More than a typeahead can show and a small, bounded answer.
MAX_RESULTS = 10
DEFAULT_RESULTS = 6
# Photon is asked for a few more than are shown, since near-identical rows
# (one street's several ways) are folded into one; Photon's own ceiling is
# compose's `-max-results 10`.
PHOTON_MAX_RESULTS = 10
OVERFETCH = 4

# How strongly a search prefers places near its bias point. Photon 1.3.0 (what
# rtuszik/photon-docker:2.4.0 ships) takes `zoom` and `location_bias_scale`
# with lat/lon (docs/api-v1.md, "Location Bias"; defaults 12 and 0.4) and uses
# them twice (src/main/java/de/komoot/photon/...):
# 1. Candidates. opensearch/OpenSearchSearchHandler.buildQuery asks OpenSearch
#    for round(max(6, limit) * 1.5) hits - 15 for our limit of 10 - scored
#    text + 30*scale*importance + 30*(1-scale)*nearness (IMPORTANCE_FACTOR = 30
#    in OpenSearchSearchHandler; the exp decay in opensearch/SearchQueryBuilder
#    .addLocationBias, radius and decay radius from query/SearchRequestBase).
# 2. Final order. Those hits are re-scored and sorted (OpenSearchSearchHandler
#    .search): importance (0-1, opensearch/OpenSearchResult
#    .adjustScoreByImportance) + (1-scale)*nearness (OpenSearchResult
#    .adjustScoreByLocationBias: from 1 down to 0.9 linearly inside the radius,
#    0.9 halving every decay radius outside) + how well the name matches the
#    query (0-1, searcher/QueryReranker) + the OpenSearch score normalised to
#    0-1 (opensearch/ResultScorer.adjustByNormalizedOpenSearchScore).
# The radius is 0.1*2.2^(18-zoom) km and the decay radius max(8, radius*(zoom-3))
# km (query/SearchRequestBase). Photon's zoom 12 is 11 km and 102 km: nearness
# still half at 113 km, barely a preference across a coverage box about 170 km
# wide.
# Zoom 14: 2.3 km and 26 km, nearness half at about 28 km, so across town
# should beat Baltimore; an exact far match ("BWI Airport" from DC) is expected
# to stay listed - to be checked against the real index on a running stack.
BIAS_ZOOM = 14
# 0.2: nearness counts up to 0.8 in the final order (0.6 at Photon's default)
# beside importance's 1.0, and 24 against importance's 6 in picking candidates,
# so nearby places are among the 15 Photon re-ranks.
BIAS_SCALE = 0.2

# A town crowded out by its own name (the routing hunt 4, G4-1): with the bias above,
# "Leesburg, VA" searched from Ashburn Metro found a clinic and three Leesburg Pikes 0.6
# to 4.3 mi (1 to 7 km) away, and the town 9 mi (15 km) away was not among the 15
# candidates Photon re-ranks; "Urbana, MD" from Frederick found only Urbana Pike. Where a
# biased answer has rows named with the typed name (the text before the first comma) but
# none named just that, the query is asked once more without the bias, and its towns,
# villages and neighbourhoods so named go first. A typed name ending with a street word
# ("Wisconsin Ave") is a street search and is not asked again; if the second ask fails,
# the biased answer stands. Which rows trigger the second ask is Claude's default, not
# measured against the live index (BIAS_ZOOM and BIAS_SCALE are unchanged). Photon's
# `type` for a place is one of these (a town or village is "city"); a place=* node may
# carry another.
PLACE_KINDS = frozenset({"city", "district", "locality"})
# In a biased search a town named just what was typed (`named_town`) goes first, and a
# biased answer whose rows share some but not all of its words is asked again unbiased
# (`crowded_out`): "Virginia Beach" from DC listed Lake Barcroft Beach first (2026-12-26).
# Our defaults, unmeasured; docs/DEVELOPMENT.md has the rest.

# Two results with the same name and the same kind of OSM tag (its key) this
# close together are one place to a rider: a street split into ways tagged
# tertiary and unclassified ("Union Station Drive Northeast" twice), a
# station's twin nodes. The same name on another kind of place - a park and
# its notice board - stays a row of its own.
SAME_PLACE_M = 300
# ...unless the two rows are at the very same point: one park mapped twice, as
# leisure=park and as boundary=protected_area or national_park, has the same
# name at identical coordinates, and as two rows it pushed the useful row below
# it ("Great Falls Park" twice, then its Visitor Center third; the 2026-11-08
# hunt, G6). A notice board in a park is a separate node metres away.
SAME_POINT_M = 2

# A railway's line - its track, mapped in pieces - is not somewhere to ride to. Photon finds
# it by its area's names, so "Takoma Metro" gave three rows all titled "Metro - Red Line"
# (the 2026-11-12 backlog, Go item 8), and a pick read "to Metro - Red Line". Such a way is
# never a row; its station is (STATION_WORDS).
RAIL_LINES = frozenset(
    {"rail", "subway", "light_rail", "tram", "narrow_gauge", "monorail", "funicular"}
)
# A station: Photon's tag for it, for the station ask and for folding its twins.
STATIONS = frozenset({("railway", "station"), ("railway", "halt"), ("public_transport", "station")})
# A typed name that ends with one of these asks for a station ("Takoma Metro", "Union
# station"): when rows were found but none is a station named in what was typed, Photon is asked
# once more for stations so named, and they go first. Our default, unmeasured.
STATION_WORDS = frozenset({"metro", "station", "subway", "estación", "estacion"})
# ...or with a train's or a railroad's ("Exton train station", "Aberdeen Amtrak", "Timonium light
# rail"): OpenStreetMap's name is the place's alone, so Photon finds nothing by them. "Rail" counts
# after its kind or before a station word: "Burke Rail" may be a bar.
TRAIN_WORDS = frozenset({"train", "amtrak", "marc", "vre", "septa", "patco"})
RAIL_KINDS = frozenset({"light", "commuter", "regional"})
OTHER_STATIONS = frozenset({"police", "fire", "gas", "bus", "service", "power"})
# The states, by what is typed after a place ("Exton, PA station").
STATE_NAMES = {
    "va": "Virginia",
    "md": "Maryland",
    "dc": "District of Columbia",
    "d.c.": "District of Columbia",
    "de": "Delaware",
    "wv": "West Virginia",
    "pa": "Pennsylvania",
    "nj": "New Jersey",
    "fl": "Florida",
    "ny": "New York",
    "ct": "Connecticut",
    "ri": "Rhode Island",
    "ma": "Massachusetts",
    "vt": "Vermont",
    "nh": "New Hampshire",
    "me": "Maine",
    "nc": "North Carolina",
    "sc": "South Carolina",
    "ga": "Georgia",
}
# How many stations that ask takes.
STATION_ASK_LIMIT = 3

# An area found by a search - a park, a refuge, a campus, a battlefield - is one
# point at its middle (Photon keeps a way or relation at its centroid), which the
# router snaps to whatever road edge is nearest, whatever its stress and even a
# dead end, when a calm gate was a few hundred metres away (the 2026-11-08 hunt,
# G1: "Occoquan Regional Park" rode the busy road and back; "Patuxent Research
# Refuge" is the middle of many square miles). Such a result is moved to a way in
# the same search found inside it: a row named for the area ("Occoquan Regional
# Park Boat Launch", "Great Falls Park Visitor Center") that is a visitor centre,
# an entrance or gate, parking, a trailhead or a boat launch, inside the area's
# extent. The row keeps the area's name and label, and says what it went to in
# `way_in`. An area with none found stays at its middle (a calm-edge snap needs
# the router's stress for each edge near it, which this module does not have).
AREA_KEYS = frozenset({"leisure", "landuse", "historic", "natural", "tourism"})
AREA_VALUES = {
    "boundary": frozenset({"protected_area", "national_park"}),
    "amenity": frozenset({"university", "college", "school", "hospital"}),
}
# tourism=information is not among them: it is a notice board, a trail map or a
# guidepost as often as a visitor centre (information=office, which Photon does not
# give), and "Great Falls Park Trail Map", a board on an inner hiking trail, was taken
# as the park's way in ahead of its visitor centre (the second 2026-11-08 hunt, P2).
# A visitor or nature centre still counts by its name (ARRIVAL_WORDS).
ARRIVAL_TAGS = frozenset(
    {
        ("amenity", "parking"),
        ("amenity", "bicycle_parking"),
        ("amenity", "ranger_station"),
        ("highway", "trailhead"),
        ("leisure", "slipway"),
        ("barrier", "gate"),
        ("entrance", "main"),
        ("entrance", "yes"),
    }
)
ARRIVAL_WORDS = re.compile(
    r"\b(visitor('?s)? (center|centre)|nature (center|centre)|entrance|gate|parking|trailhead"
    r"|boat (launch|ramp))\b",
    re.IGNORECASE,
)
# A way in this far outside the extent Photon gives still counts (a gate on the
# boundary, an extent rounded inwards); with no extent, this far from the middle.
EXTENT_SLACK_M = 50
NO_EXTENT_REACH_M = 1500

# How far from the point Photon may look for a place to say it is near, in km.
REVERSE_RADIUS_KM = 0.25
# Go's tapped-spot card asks for the spot's street address (Stephen 2026-10-29: "provide
# the address if possible"): the nearest house number within this, in km (about 130 ft).
# Further off, the number is a building across the block, and the card keeps the street.
ADDRESS_RADIUS_KM = 0.04
# The 311 log's county lookup (`area`) takes any object within this: a county is wide, and a
# rural road may have nothing Photon knows within REVERSE_RADIUS_KM.
AREA_RADIUS_KM = 2

# How far from the point a named edge of the route network may be and still
# name it. A point dropped on a trail snaps within a few metres; past 25 m the
# nearest named edge is as likely the street beside the trail.
EDGE_NAME_RADIUS_M = 25
# The router's own answer is small and quick - tens of milliseconds warm - but
# on a loaded host its first answers took up to 2 s (2026-09-28), and a point
# whose lookup times out falls back to "near X".
LOCATE_TIMEOUT_S = 3.0

# A sidepath and the road it runs beside are drawn a few metres apart, so a
# point dropped on the pair cannot say which it meant; within this much of the
# nearest named edge, a named trail is preferred, as the more particular name
# (the Custis Trail beside Washington Boulevard, 2.6 m apart at one sample).
TRAIL_PREFERENCE_M = 5

# Edge uses that are a crossing of water, not a place on land to be named for.
FERRY_USES = frozenset({"ferry", "rail_ferry"})

# Edge uses (Valhalla's classification.use) that are a trail or path to a rider.
TRAIL_USES = frozenset({"cycleway", "path", "footway", "mountain_bike", "bridleway", "pedestrian"})

# The most of Photon's answer that is read. Ten results with full address
# fields are a few kilobytes.
MAX_ANSWER_BYTES = 256 * 1024


class Unavailable(Exception):
    """Photon did not answer, or answered with something that is not a result."""


def _bbox_param(near: tuple[float, float] | None = None) -> str:
    """Photon's one `bbox`: the area the bias point is in, else the area alone when the
    map has one, else the rectangle around them all (each result is checked against the
    areas themselves on the way out, `inside`)."""
    box = coverage.box_of(*near) if near is not None else None
    if box is None:
        box = coverage.envelope()
    west, south, east, north = box
    return f"{west},{south},{east},{north}"


def inside(lon: float, lat: float) -> bool:
    return coverage.inside(lon, lat)


def _get(path: str, params: dict) -> dict:
    """GET Photon's `path` with `params`; the one place this module touches Photon."""
    url = f"{settings.PHOTON_URL.rstrip('/')}{path}?{urllib.parse.urlencode(params, doseq=True)}"
    request = urllib.request.Request(url, headers={"Accept": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=settings.PHOTON_TIMEOUT_S) as response:  # noqa: S310
            body = response.read(MAX_ANSWER_BYTES + 1)
    # A reply cut off part way is an `http.client.HTTPException` (review api-2).
    except (
        TimeoutError,
        urllib.error.URLError,
        ConnectionError,
        OSError,
        http.client.HTTPException,
    ) as error:
        raise Unavailable(str(error)) from error
    if len(body) > MAX_ANSWER_BYTES:
        raise Unavailable("the geocoder's answer is larger than expected")
    try:
        answer = json.loads(body)
    except ValueError as error:
        raise Unavailable("the geocoder did not answer with JSON") from error
    if not isinstance(answer, dict) or not isinstance(answer.get("features"), list):
        raise Unavailable("the geocoder's answer has no features")
    return answer


def _locate(lat: float, lon: float) -> list:
    """The standard router's `/locate` for one point: the one place this module
    touches the router. Raises Unavailable if it does not answer."""
    from . import routing

    payload = {
        "locations": [{"lat": lat, "lon": lon, "radius": EDGE_NAME_RADIUS_M}],
        "costing": "bicycle",
        "verbose": True,
    }
    url = f"{settings.VALHALLA_UPSTREAMS['standard'].rstrip('/')}/locate"
    try:
        answer = routing._transport(url, payload, LOCATE_TIMEOUT_S)
    except (routing.RouterUnavailable, routing.RouterRefused) as error:
        raise Unavailable(str(error)) from error
    if not isinstance(answer, list):
        raise Unavailable("the router's locate answer is not a list")
    return answer


# --- the query -----------------------------------------------------------------

# US street-type abbreviations, and the directions. OSM spells names out
# ("Wilson Boulevard", "North Glebe Road"), and Photon matched "1100 Wilson
# Blvd" to bus stops rather than the address (round-1 review), so the query is
# spelled out before it is sent.
STREET_TYPES = {
    "blvd": "Boulevard",
    "st": "Street",
    "ave": "Avenue",
    "rd": "Road",
    "dr": "Drive",
    "pkwy": "Parkway",
    "hwy": "Highway",
    "ct": "Court",
    "ln": "Lane",
    "pl": "Place",
    "sq": "Square",
    "ter": "Terrace",
}
# "Mt" and "Ft" begin a name as often as they sit inside one ("Mt Vernon Trail", "Ft
# Washington Park", "Ft Hunt Rd", "Mt Rainier"), and OSM spells them out ("Mount Vernon
# Trail", "Fort Hunt Road"); Photon has no synonym list here, so "Mt Airy" or "Ft Totten"
# could rank a business named "Mt ..." first (the second 2026-11-08 hunt, P9). Each is
# spelled out anywhere, after a house number too ("4500 Ft Hunt Rd"), except as the last
# word after a number, where it is a length ("10 ft").
NAME_PREFIXES = {"mt": "Mount", "ft": "Fort"}
DIRECTIONS = {"n": "North", "s": "South", "e": "East", "w": "West"}
QUADRANTS = {"ne": "Northeast", "nw": "Northwest", "se": "Southeast", "sw": "Southwest"}

_TOKEN = re.compile(r"^(?P<word>[A-Za-z]+)\.?(?P<tail>,?)$")


def _word(token: str | None) -> str | None:
    if token is None:
        return None
    match = _TOKEN.match(token)
    return match.group("word").lower() if match else None


def expand_abbreviations(query: str) -> str:
    """The query with US street abbreviations spelled out, where they are
    unambiguously one.

    A street type is expanded after another word, never first: "St Elmo" is a
    saint. "St" in the middle needs more: it is a street at the end of the
    query, before a direction or a comma, or after a number or a letter ("14th
    St", "E St NW") - "Mount St Mary's" keeps its saint. A single-letter
    direction is expanded before a name ("N Glebe Rd") or after a street type
    ("Maple Ave E"), and never before a street type, since "E St" is E Street.
    NE, NW, SE and SW are the District's quadrants wherever they come after a
    word. "Mt" and "Ft" are Mount and Fort anywhere but last after a number
    (NAME_PREFIXES).
    """
    tokens = query.split()
    out = []
    for i, token in enumerate(tokens):
        match = _TOKEN.match(token)
        if not match:
            out.append(token)
            continue
        word, tail = match.group("word").lower(), match.group("tail")
        before = tokens[i - 1] if i else None
        after = tokens[i + 1] if i + 1 < len(tokens) else None
        prev_word, next_word = _word(before), _word(after)
        spelled = None
        if word in NAME_PREFIXES:
            if after is not None or before is None or not before[0].isdigit():
                spelled = NAME_PREFIXES[word]
        elif word in STREET_TYPES and i > 0:
            if word != "st":
                spelled = STREET_TYPES[word]
            elif (
                after is None
                or tail
                or next_word in DIRECTIONS
                or next_word in QUADRANTS
                or (before is not None and (before[0].isdigit() or len(before.rstrip(".,")) == 1))
            ):
                spelled = STREET_TYPES[word]
        elif word in DIRECTIONS:
            if after is not None and next_word not in STREET_TYPES and next_word is not None:
                spelled = DIRECTIONS[word]
            elif prev_word in STREET_TYPES and i > 1:
                spelled = DIRECTIONS[word]
        elif word in QUADRANTS and i > 0:
            spelled = QUADRANTS[word]
        out.append(f"{spelled}{tail}" if spelled else token)
    return " ".join(out)


# --- search ----------------------------------------------------------------------


# A kind of place (core.place_kinds) lists its nearest first, then what is named with its word
# (Stephen 2026-10-14: "Bike shops should be searchable, like restaurants"; the owner, 2026-12-29:
# "people often want categories not specific names"). Photon's /reverse with `include` answers it
# (docs/api-v1.md, "Filter results by category"; every place has the category osm.<key>.<value>),
# but for the kinds of the map's own file. Nothing typed ever goes in the filter.
#
# How far it looks, in km (about 37 mi): at 20 km the country had no bike shop at all
# (Shepherdstown, measured 2026-12-29), and 60 km was no slower.
KIND_RADIUS_KM = 60
# How many lead a search box's rows; a longer ask (Detour and the Eat sheet's Grocery, which
# measure what they get themselves) is all of the kind.
KIND_ROWS = 5
# Two rows of a kind with one name are one only at practically the same spot (a building and its
# node, one long park's two halves at one gate): most of our own places have no name, and two
# restrooms across a park are both "Restroom". Our default.
SAME_SPOT_M = 20
# "The zoo", one word after "the", is the one near the rider, not a neighbourhood called The Falls
# 35 mi away: within this (about 12 mi). Our default.
THE_ONE_M = 20_000
# The rider's own saved places, which no search knows.
SAVED_WORDS = frozenset({"home", "work", "casa", "trabajo"})


def search(
    q: str, *, lat: float | None = None, lon: float | None = None, limit: int, lang: str
) -> list[dict]:
    """Places matching `q` inside the coverage box, nearest `lat, lon` first when given. DC's
    boundary stones come from our own list (core.boundary_stones), under a place named just
    what was typed: the Boundary Stone is a pub too."""
    stones = boundary_stones.asked(q)
    if stones is None:
        asked = place_kinds.asked(q)
        if asked is None:
            return _by_name(q, lat=lat, lon=lon, limit=limit, lang=lang)
        return _by_kind(q, asked, lat=lat, lon=lon, limit=limit, lang=lang)
    near = (lon, lat) if lat is not None and lon is not None else None
    ours = boundary_stones.rows(stones, near)
    try:
        found = _search(q, lat=lat, lon=lon, limit=limit, lang=lang)
    except Unavailable:
        found = []
    others = [row for row in found if not boundary_stones.is_one(row)]
    named = [row for row in others if plain_name(row["name"]) == plain_name(q)]
    return (named + ours + [row for row in others if row not in named])[:limit]


def _by_name(q: str, *, lat: float | None, lon: float | None, limit: int, lang: str) -> list[dict]:
    """The name search, behind a crossing or a trail's mile where one was asked for
    (core.spot_search)."""

    def named(words: str) -> list[dict]:
        return _search(words, lat=lat, lon=lon, limit=limit, lang=lang)

    def spot(place: str) -> tuple[float, float] | None:
        return _spot(place, lat=lat, lon=lon, lang=lang)

    near = (lon, lat) if lat is not None and lon is not None else None
    return spot_search.answer(q, near, named=named, spot=spot)[:limit]


def _by_kind(
    q: str,
    asked: place_kinds.Asked,
    *,
    lat: float | None,
    lon: float | None,
    limit: int,
    lang: str,
) -> list[dict]:
    """The nearest places of the kind asked for (each `of_kind`), near the place named with it
    ("coffee in Bethesda") or the bias point, then the name search's rows; the name search alone
    with nowhere to look near, or where the kind cannot be had. Restrooms, water and repair stands
    are our own file's or none: what Photon has besides, by its tag or its name, may be on private
    land."""
    near = {"lat": lat, "lon": lon, "lang": lang}
    own = asked.kind in place_kinds.OWN
    names = None
    at = (lon, lat) if lat is not None and lon is not None else None
    if asked.place is not None:
        if not own:
            names = _search(q, limit=limit, **near)
            # "Museum in the Community" is a museum's own name.
            whole = f" {plain_name(q)} "
            if any(whole in f" {plain_name(row['name'])} " for row in names):
                return names
        try:
            at = _spot(asked.place, **near)
        except Unavailable:
            if not names:
                raise
            at = None
    if at is None:
        return [] if own else _search(q, limit=limit, **near) if names is None else names
    try:
        kind = _nearest(asked.kind, at, limit if limit > DEFAULT_RESULTS else KIND_ROWS, lang)
    except Unavailable:
        kind = []
    kind = kind[:limit]
    if own:
        return kind
    if names is None and len(kind) < limit:
        try:
            names = _search(asked.words, limit=limit, once=bool(kind), **near)
        except Unavailable:
            if not kind:
                raise
    rest = [
        row
        for row in names or []
        if not any(_same_place(k, row["name"], row, (row["lon"], row["lat"])) for k in kind)
    ]
    return (kind + rest)[:limit]


def _nearest(kind: str, at: tuple[float, float], most: int, lang: str) -> list[dict]:
    """Up to `most` places of a kind within KIND_RADIUS_KM of `at` (lon, lat), nearest first."""
    lon, lat = at
    found = place_kinds.nearest_own(kind, lat, lon, KIND_RADIUS_KM)
    if found is None:
        answer = _get(
            "/reverse",
            {
                "lat": lat,
                "lon": lon,
                "include": ",".join(
                    f"osm.{tag.replace('=', '.')}" for tag in place_kinds.TAGS[kind]
                ),
                "radius": KIND_RADIUS_KM,
                "limit": min(most + OVERFETCH, PHOTON_MAX_RESULTS),
                "lang": lang,
            },
        )
        # An area may have moved to its way in, so they are put in order again.
        found = sorted(
            results(answer, reverse=False, near=at),
            key=lambda row: haversine(Point(*at), Point(row["lon"], row["lat"])),
        )
    rows: list[dict] = []
    for row in found:
        here = (row["lon"], row["lat"])
        if inside(*here) and not any(
            r["name"] == row["name"]
            and haversine(Point(r["lon"], r["lat"]), Point(*here)) <= SAME_SPOT_M
            for r in rows
        ):
            rows.append({**row, "of_kind": True})
            if len(rows) == most:
                break
    return rows


def _spot(
    place: str, *, lat: float | None, lon: float | None, lang: str
) -> tuple[float, float] | None:
    """Where the place named with a kind is, (lon, lat), or None where the words may only describe
    one ("the zoo", "town"). It is a town or a station so named, else any place whose whole name
    was typed (then perhaps where it is: "Union Station Washington"), else one with all of two or
    more words in its name; of each, the nearest. A state is nowhere to be near; DC and New York
    are cities."""
    if place == "dc":
        place = "washington, dc"
    typed = plain_name(expand_abbreviations(place)).split()
    words = [w for w in typed if w != "the"]
    said = " ".join(words)
    states = {*STATE_NAMES, *(name.casefold() for name in STATE_NAMES.values())} - {"new york"}
    if not words or said in states | SAVED_WORDS or place_kinds.kind_of(said) is not None:
        return None
    here = Point(lon, lat) if lat is not None and lon is not None else None
    the_one = len(words) == 1 and words != typed
    spots = []
    for row in _search(place, lat=lat, lon=lon, limit=DEFAULT_RESULTS, lang=lang):
        own = [w for w in plain_name(row["name"]).split() if w != "the"]
        where = {*plain_name(row["label"]).split(), *STATE_NAMES}
        named = own and own == words[: len(own)] and where.issuperset(words[len(own) :])
        if named or _named_station(row, place):
            rank = 0 if row["osm_key"] == "place" or _is_station(row) else 1
        elif len(words) > 1 and set(words) <= set(own):
            rank = 2
        else:
            continue
        away = haversine(here, Point(row["lon"], row["lat"])) if here else 0
        if not the_one or here and away <= THE_ONE_M:
            spots.append((rank, away, (row["lon"], row["lat"])))
    return min(spots, key=lambda spot: spot[:2])[2] if spots else None


def _search(
    q: str, *, lat: float | None, lon: float | None, limit: int, lang: str, once: bool = False
) -> list[dict]:
    """The name search. `once`: Photon's first answer, with no second ask for a town or station."""
    params: dict = {
        "q": expand_abbreviations(q),
        "limit": min(limit + OVERFETCH, PHOTON_MAX_RESULTS),
        "lang": lang,
        "bbox": _bbox_param((lon, lat) if lat is not None and lon is not None else None),
    }
    near = None
    if lat is not None and lon is not None:
        params["lat"] = lat
        params["lon"] = lon
        params["zoom"] = BIAS_ZOOM
        params["location_bias_scale"] = BIAS_SCALE
        near = (lon, lat)
    found = results(_get("/api", params), reverse=False, near=near)
    if once:
        return found[:limit]
    if near is not None and crowded_out(q, found):
        unbiased = {k: v for k, v in params.items() if k not in BIAS_PARAMS}
        try:
            again = results(_get("/api", unbiased), reverse=False)
        except Unavailable:
            # The biased answer is still an answer: a failed second ask must not turn a
            # search that found rows into a 502.
            again = []
        towns = [row for row in again if named_town(row, q)]
        found = towns + [
            row
            for row in found
            if not any(
                _same_place(town, row["name"], row, (row["lon"], row["lat"])) for town in towns
            )
        ]
    if near is not None:
        # A town named just what was typed goes ahead of nearer rows that only share some
        # of its words (the note at PLACE_KINDS); the sort is stable, so the rest keep
        # Photon's order.
        found.sort(key=lambda row: not named_town(row, q))
    wanted = station_part(q)
    if wanted is not None and not any(_named_station(row, q) for row in found):
        try:
            stations = results(
                _get(
                    "/api",
                    {
                        **params,
                        "q": ", ".join(filter(None, (expand_abbreviations(wanted[0]), wanted[1]))),
                        "limit": STATION_ASK_LIMIT,
                        "osm_tag": sorted(f"{key}:{value}" for key, value in STATIONS),
                    },
                ),
                reverse=False,
                near=near,
            )
        except Unavailable:
            stations = []
        # "Trenton train station" is the Trenton Transit Center, after any named just Trenton;
        # "Fairfax Station" is a town, found by its whole name.
        typed = plain_name(expand_abbreviations(wanted[0]))
        whole = any(plain_name(row["name"]) == plain_name(lead_name(q)) for row in found)
        stations = [
            row
            for row in stations
            if _named_station(row, q)
            or not whole
            and _is_station(row)
            and f"{plain_name(row['name'])} ".startswith(f"{typed} ")
        ]
        stations.sort(key=lambda row: not _named_station(row, q))
        found = stations + [
            row
            for row in found
            if not any(
                _same_place(station, row["name"], row, (row["lon"], row["lat"]))
                for station in stations
            )
        ]
    if wanted is not None:
        # Ahead of the town of its name, where the first ask found both.
        found.sort(key=lambda row: not _named_station(row, q))
    split = address_part(q)
    if not found and split is not None:
        # One more question, the address alone; the place at it is found by its number.
        typed, address = split
        found = results(
            _get("/api", {**params, "q": expand_abbreviations(address)}),
            reverse=False,
            near=near,
        )
        found.sort(key=lambda row: not _named_in(row["name"], typed))
    return found[:limit]


BIAS_PARAMS = frozenset({"lat", "lon", "zoom", "location_bias_scale"})


def lead_name(q: str) -> str:
    """The name a query leads with: its text before the first comma, abbreviations spelled
    out ("Leesburg, VA" is Leesburg, "Mt Airy, MD" is Mount Airy)."""
    return " ".join(expand_abbreviations(q.split(",", 1)[0]).split())


def is_town(row: dict) -> bool:
    """Whether a result is a town, village or neighbourhood, not a street or a place in one."""
    return row.get("kind") in PLACE_KINDS or row.get("osm_key") == "place"


def plain_name(text: str) -> str:
    """A name to compare whole: case, apostrophes and other punctuation dropped, single
    spaces ("St. Mary's" and "st marys" are one name)."""
    return " ".join(re.findall(r"\w+", re.sub(r"['\u2019]", "", text).casefold()))


def named_town(row: dict, q: str) -> bool:
    """Whether a result is a town named just what was typed before any comma (the note at
    PLACE_KINDS)."""
    lead = plain_name(lead_name(q))
    return bool(lead) and is_town(row) and plain_name(row["name"]) == lead


def crowded_out(q: str, found: list[dict]) -> bool:
    """Whether a biased answer looks like a town's name crowded out by nearby places named
    with it: some row's name has the typed name in it as whole words ("Leesburg Pike",
    "Leesburg Sterling Family Medicine"), and no row is named just that (G4-1)."""
    lead = lead_name(q).casefold()
    if not re.search(r"[^\W\d_]", lead):
        return False
    # A typed name that ends with a street word ("Wisconsin Ave", "Leesburg Pike") is a
    # street search, not a town's name: its longer namesakes ("Wisconsin Avenue Northwest")
    # are what was asked for, and asking again would only cost a Photon call. A compass
    # point after it ("1600 Pennsylvania Ave NW") does not hide the street word.
    words = [w.rstrip(".,") for w in lead.split()]
    if len(words) > 1 and words[-1] in COMPASS_POINTS:
        words.pop()
    if words[-1] in STREET_WORDS:
        return False
    whole = re.compile(rf"(?<!\w){re.escape(lead)}(?!\w)")
    names = [row["name"].casefold() for row in found]
    if plain_name(lead) in {plain_name(name) for name in names}:
        return False
    return any(whole.search(name) for name in names) or any(
        _shares_some_words(name, lead) for name in names
    )


# A word of three or more letters and no digits ("1600" is not one).
_WORD = re.compile(r"[^\W\d_]{3,}")
# A compass point that may follow a street's name ("Wisconsin Ave NW").
COMPASS_POINTS = frozenset(
    {"n", "s", "e", "w", "ne", "nw", "se", "sw", "north", "south", "east", "west"}
    | {"northeast", "northwest", "southeast", "southwest"}
)


def _shares_some_words(name: str, lead: str) -> bool:
    """Whether a name has some of the typed name's words of three or more letters, but not
    all of them: "Lake Barcroft Beach" for "Virginia Beach", found by "Beach" in its name and
    "Virginia" in its address (the note at PLACE_KINDS)."""
    typed = {w for w in plain_name(lead).split() if _WORD.fullmatch(w)}
    own = set(plain_name(name).split())
    return len(typed) > 1 and bool(typed & own) and not typed <= own


# A house number: digits, perhaps a letter ("4654", "1100A"), perhaps a comma after.
_HOUSE_NUMBER = re.compile(r"^\d+[A-Za-z]?,?$")
# Words that end a street's name, abbreviated or not: an address has one within a few words
# of its number ("4654 Wisconsin Ave"), where "Route 1 Diner" or "CVS 24 Hour Pharmacy" does not.
STREET_WORDS = (
    frozenset(STREET_TYPES)
    | {t.casefold() for t in STREET_TYPES.values()}
    | {"circle", "cir", "way", "pike", "alley", "trail", "row", "walk", "plaza", "crescent"}
)
# How many words after the number a street word may come ("4654 Old Georgetown Rd" is 3).
STREET_WORD_REACH = 4


def address_part(q: str) -> tuple[str, str] | None:
    """A query that names a place and then its street address, as (name, address), or None.

    Riders paste a business as a listing writes it: "Satay Club Asian Restaurant & Sushi
    Bar, 4654 Wisconsin Ave NW, Washington, DC". OSM calls it "Satay Club", and Photon,
    which wants nearly every word typed to be in a place's name or address, found nothing
    (Stephen 2026-11-09). The address alone finds the building, and the place at it. The
    address begins at the first house number after the first word that a street word
    (STREET_WORDS) follows within STREET_WORD_REACH words, before any comma. A query that
    begins with its number is an address already, and gets None. The frontend's
    `hasStreetAddress` (frontend/src/lib/geocode.ts) is the same rule.
    """
    words = q.split()
    for i in range(1, len(words) - 1):
        if not _HOUSE_NUMBER.match(words[i]) or words[i].endswith(","):
            continue
        for word in words[i + 1 : i + 1 + STREET_WORD_REACH]:
            if word.rstrip(".,").casefold() in STREET_WORDS:
                return " ".join(words[:i]).rstrip(","), " ".join(words[i:])
            if word.endswith(","):
                break
    return None


def _named_in(name: str, typed: str) -> bool:
    """Whether every word of three or more letters in `name` is among the words `typed`."""
    typed_words = set(re.findall(r"\w+", typed.casefold()))
    own = [w for w in re.findall(r"\w+", name.casefold()) if len(w) >= 3 and not w.isdigit()]
    return bool(own) and all(w in typed_words for w in own)


# --- names for points ---------------------------------------------------------------


def edge_name(located: list) -> dict | None:
    """The name for a point from a `/locate` answer: {name, kind, way_id}.

    The nearest named edge within EDGE_NAME_RADIUS_M, a named trail winning
    within TRAIL_PREFERENCE_M of it. Ferry edges are not what a point on the
    water is on (round-1 review: a point in the Potomac was named for the
    Georgetown ferry). And when the point is on an unnamed trail - the nearest
    edge of all is a path with no name - a street further off is only what it
    is near: kind "near", which the caller words "near <street>" (round-1
    review: an unnamed cycleway at 0 m took the name of a street 13 m away).
    """
    edges = []
    for location in located[:1]:
        for edge in (location or {}).get("edges") or []:
            info = edge.get("edge_info") or {}
            distance = edge.get("distance")
            if not isinstance(distance, (int, float)) or distance > EDGE_NAME_RADIUS_M:
                continue
            use = ((edge.get("edge") or {}).get("classification") or {}).get("use", "")
            if use in FERRY_USES:
                continue
            names = [n.strip() for n in info.get("names") or [] if isinstance(n, str) and n.strip()]
            # A route number is listed with the street's name on many edges, often first; the
            # name is what a rider calls it.
            name = (
                next((n for n in names if not ROUTE_NUMBER.match(n)), names[0]) if names else None
            )
            edges.append((float(distance), use in TRAIL_USES, name, info.get("way_id")))
    named = [e for e in edges if e[2]]
    if not named:
        return None
    nearest = min(d for d, *_ in named)
    trails = [e for e in named if e[1] and e[0] <= nearest + TRAIL_PREFERENCE_M]
    distance, trail, name, way_id = min(trails or named, key=lambda e: e[0])
    closest = min(edges, key=lambda e: e[0])
    # The nearest edge is a trail and the name is a street further off. (A
    # named trail as the nearest edge would itself be the name: a trail within
    # TRAIL_PREFERENCE_M of the nearest named edge wins.)
    on_unnamed_trail = closest[1] and distance > closest[0] + TRAIL_PREFERENCE_M
    return {
        "name": name,
        "kind": "near" if on_unnamed_trail else "trail" if trail else "street",
        "way_id": way_id if isinstance(way_id, int) and not isinstance(way_id, bool) else None,
    }


def _area(properties: dict, name: str) -> list[str]:
    seen = {name.casefold()}
    rest = []
    for key in ("district", "locality", "city", "county", "state"):
        part = _text(properties, key)
        if part and part.casefold() not in seen:
            seen.add(part.casefold())
            rest.append(part)
    return rest[:2]


def street_address(lat: float, lon: float, *, lang: str) -> dict | None:
    """The nearest house number and street to the point within ADDRESS_RADIUS_KM, as
    {name: "1234 Franklin Street Northeast", label}, or None. Raises Unavailable when
    Photon does not answer."""
    answer = _get(
        "/reverse",
        {
            "lat": lat,
            "lon": lon,
            "lang": lang,
            "limit": 1,
            "radius": ADDRESS_RADIUS_KM,
            "layer": "house",
        },
    )
    for feature in answer.get("features", []):
        if not isinstance(feature, dict) or not isinstance(feature.get("properties"), dict):
            continue
        point = _point(feature)
        if point is None or not inside(*point):
            continue
        if haversine(Point(lon, lat), Point(*point)) > ADDRESS_RADIUS_KM * 1000:
            continue
        properties = feature["properties"]
        number, street = _text(properties, "housenumber"), _text(properties, "street")
        if not number or not street:
            continue
        name = f"{number} {street}"
        return {"name": name, "label": ", ".join([name, *_area(properties, street)])}
    return None


def reverse(lat: float, lon: float, *, lang: str, address: bool = False) -> list[dict]:
    """What the point is on: the named road or trail it snaps to, or failing
    that "near" a place Photon knows. At most one result.

    With `address` (Go's tapped-spot card), a house number within
    ADDRESS_RADIUS_KM names it instead: "1234 Franklin Street Northeast", kind
    "address". Route points never ask, since the nearest house to a point on a
    road is a neighbour's.

    Raises Unavailable only when neither the router nor Photon answered.
    """
    point = {"lon": round(lon, 6), "lat": round(lat, 6)}
    # Photon not answering the address is not asked again (a second timeout): the
    # street from the router names it, with no neighbourhood.
    photon_answered = True
    try:
        found = street_address(lat, lon, lang=lang) if address else None
    except Unavailable:
        found, photon_answered = None, False
    if found is not None:
        return [
            {
                **found,
                **point,
                "kind": "address",
                "osm_type": None,
                "osm_id": None,
                "osm_key": None,
                "osm_value": None,
            }
        ]
    try:
        edge = edge_name(_locate(lat, lon))
        router_answered = True
    except Unavailable:
        edge, router_answered = None, False
    try:
        if not photon_answered:
            raise Unavailable("the geocoder did not answer the address")
        answer = _get(
            "/reverse",
            {"lat": lat, "lon": lon, "lang": lang, "limit": 1, "radius": REVERSE_RADIUS_KM},
        )
        feature = next(
            (
                f
                for f in answer.get("features", [])
                if isinstance(f, dict)
                and (p := _point(f)) is not None
                and inside(*p)
                and isinstance(f.get("properties"), dict)
            ),
            None,
        )
    except Unavailable:
        if not router_answered:
            raise
        feature = None
    properties = feature["properties"] if feature else {}
    if edge is not None:
        name = f"near {edge['name']}" if edge["kind"] == "near" else edge["name"]
        return [
            {
                "name": name,
                "label": ", ".join([name, *_area(properties, edge["name"])]),
                **point,
                "kind": edge["kind"],
                "osm_type": "W" if edge["way_id"] else None,
                "osm_id": edge["way_id"],
                "osm_key": "highway",
                "osm_value": None,
            }
        ]
    if feature is None:
        return []
    name, _label = describe(properties, reverse=True)
    if not name:
        return []
    return [
        {
            "name": f"near {name}",
            "label": ", ".join([f"near {name}", *_area(properties, name)]),
            **point,
            "kind": "near",
            **_osm(properties),
        }
    ]


def towns_near(lat: float, lon: float, *, radius_km: float, lang: str = "en") -> list[dict]:
    """The places within `radius_km` of a point on Photon's "city" layer (cities, towns, villages
    and townships; `results`' rows, each at its own point): those mapped as a city or town
    first, nearest first in each.

    Raises Unavailable when Photon did not answer."""
    answer = _get(
        "/reverse",
        {"lat": lat, "lon": lon, "lang": lang, "limit": 20, "radius": radius_km, "layer": "city"},
    )
    here = Point(lon, lat)
    return sorted(
        results(answer, reverse=True),
        key=lambda row: (
            row["osm_value"] not in ("city", "town"),
            haversine(here, Point(row["lon"], row["lat"])),
        ),
    )


def area(lat: float, lon: float, *, lang: str) -> dict | None:
    """The state, county and city Photon names for a point (its nearest object's), for the 311
    log's site (core.report_log.where); None when Photon knows nothing near it.

    Raises Unavailable when Photon did not answer."""
    answer = _get(
        "/reverse",
        {"lat": lat, "lon": lon, "lang": lang, "limit": 1, "radius": AREA_RADIUS_KM},
    )
    for feature in answer.get("features", []):
        properties = feature.get("properties") if isinstance(feature, dict) else None
        if isinstance(properties, dict):
            return {key: _text(properties, key) for key in ("state", "county", "city")}
    return None


# --- Photon's answer ------------------------------------------------------------------


def _text(properties: dict, key: str) -> str:
    value = properties.get(key)
    return value.strip() if isinstance(value, str) else ""


def _osm(properties: dict) -> dict:
    """The OSM identity and tag of a result, for a client that matches it to
    its own data (a station's bike entrance) or shows what the place is."""
    osm_type = _text(properties, "osm_type")
    osm_id = properties.get("osm_id")
    return {
        "osm_type": osm_type if osm_type in ("N", "W", "R") else None,
        "osm_id": osm_id if isinstance(osm_id, int) and not isinstance(osm_id, bool) else None,
        "osm_key": _text(properties, "osm_key") or None,
        "osm_value": _text(properties, "osm_value") or None,
    }


def _point(feature: dict) -> tuple[float, float] | None:
    geometry = feature.get("geometry")
    if not isinstance(geometry, dict) or geometry.get("type") != "Point":
        return None
    coordinates = geometry.get("coordinates")
    if not isinstance(coordinates, list) or len(coordinates) < 2:
        return None
    try:
        lon, lat = float(coordinates[0]), float(coordinates[1])
    except (TypeError, ValueError):
        return None
    return lon, lat


def describe(properties: dict, *, reverse: bool) -> tuple[str, str]:
    """A short name and a one-line label for a Photon result's properties.

    Search shows what was asked for: a place's own name, or the address with
    its house number. A nearby place named for a route point (`reverse`) never
    carries a house number, since the nearest house to a point on a road is a
    neighbour's, not the point's.
    """
    name = _text(properties, "name")
    street = _text(properties, "street")
    number = _text(properties, "housenumber")
    if not name and street:
        name = street if reverse or not number else f"{number} {street}"
    if not name:
        name = next(
            (
                _text(properties, key)
                for key in ("district", "locality", "city", "county", "state")
                if _text(properties, key)
            ),
            "",
        )
    # A neighbourhood and a town, or a town and a state, is enough to place it.
    return name, ", ".join([name, *_area(properties, name)]) if name else ""


def results(answer: dict, *, reverse: bool, near: tuple[float, float] | None = None) -> list[dict]:
    """Photon's GeoJSON as the API's list: in the box, named, one row per place. An area
    goes to its way in nearest `near` (lon, lat) where one is given (`_go_in`)."""
    out: list[dict] = []
    extents: list = []
    groups: list[list[dict]] = []
    for feature in answer.get("features", []):
        if not isinstance(feature, dict):
            continue
        point = _point(feature)
        if point is None or not inside(*point):
            continue
        properties = feature.get("properties")
        if not isinstance(properties, dict):
            continue
        name, label = describe(properties, reverse=reverse)
        if not name:
            continue
        osm = _osm(properties)
        if (
            osm["osm_key"] == "railway"
            and osm["osm_value"] in RAIL_LINES
            and osm["osm_type"] != "N"
        ):
            continue
        # Only one name, one kind of tag and 300 m (or one name at one point,
        # SAME_POINT_M) make a row a repeat: two Starbucks 417 m apart share a
        # label and are two places (round-1 review), so a label alone folds
        # nothing.
        # A station's twin folded into a row still counts as that station for the rows
        # after it: "Washington Union Station" the station folds into "Union Station",
        # and "Washington Union Station" the attraction folds into it too, in either
        # order. Only the kept row itself folds a same-name repeat, so same-name places
        # never chain 300 m at a time into one row (the PR review).
        seen = {**osm, "name": name, "lon": point[0], "lat": point[1]}
        hits = [i for i, g in enumerate(groups) if _in_group(g, name, osm, point)]
        if hits:
            first, *rest = hits
            groups[first].append(seen)
            for i in reversed(rest):
                groups[first].extend(groups.pop(i))
                out.pop(i)
                extents.pop(i)
            continue
        groups.append([seen])
        row = {
            "name": name,
            "label": label,
            "lon": round(point[0], 6),
            "lat": round(point[1], 6),
            "kind": _text(properties, "type") or "other",
            **osm,
            "way_in": None,
        }
        extents.append(_extent(properties))
        out.append(row)
    if not reverse:
        for row, extent in zip(out, extents, strict=True):
            _go_in(row, extent, out, near)
    return out


def _same_place(row: dict, name: str, osm: dict, point: tuple[float, float]) -> bool:
    apart = haversine(Point(row["lon"], row["lat"]), Point(*point))
    if row["name"].casefold() != name.casefold():
        # One station mapped twice under its short and its long name ("Union Station" and
        # "Washington Union Station", 150 m apart) is one place to a rider.
        return apart <= SAME_PLACE_M and _one_station(row, name, osm)
    if apart <= SAME_POINT_M or row["osm_key"] == osm["osm_key"] and apart <= SAME_PLACE_M:
        return True
    # A station and an attraction, a building or a hall of the same name beside it are the
    # same place too; a street of that name is not.
    # Nor is a neighbourhood or town of the station's name ("Takoma").
    streets = bool({"highway", "place"} & {row["osm_key"], osm["osm_key"]})
    return apart <= SAME_PLACE_M and not streets and _is_station(row) != _is_station(osm)


def _in_group(group: list[dict], name: str, osm: dict, point: tuple[float, float]) -> bool:
    """Whether a row is a repeat of a group's place: of its kept row (the first), or a
    station twin of any row folded into it."""
    if _same_place(group[0], name, osm, point):
        return True
    return any(
        (_is_station(m) or _is_station(osm)) and _same_place(m, name, osm, point) for m in group[1:]
    )


def _is_station(osm: dict) -> bool:
    return (osm.get("osm_key"), osm.get("osm_value")) in STATIONS


def _one_station(row: dict, name: str, osm: dict) -> bool:
    """Two stations, one name inside the other as whole words."""
    if not (_is_station(row) and _is_station(osm)):
        return False
    a, b = sorted((row["name"].casefold(), name.casefold()), key=len)
    return re.search(rf"(?<!\w){re.escape(a)}(?!\w)", b) is not None


_STATE = "|".join(
    re.escape(w) for w in sorted({*STATE_NAMES, *STATE_NAMES.values()}, key=len, reverse=True)
)
_KIND = "|".join(sorted(RAIL_KINDS))
_ASK = rf"(?:(?:{_KIND})\s+rail|rail(?=\s)|{'|'.join(sorted(STATION_WORDS | TRAIN_WORDS))})"
# A place, perhaps its state, the words that ask for its station, and perhaps its state or, after
# a comma, its town: "Exton, PA train station", "Union Station, Washington, DC".
_STATION_ASKED = re.compile(
    rf"(?P<name>[^,]+?)(?:,?\s+(?P<state>{_STATE}))?,?\s+{_ASK}(?:\s+{_ASK})*"
    rf"(?:,?\s+(?P<after>{_STATE})(?:\s+\d{{5}})?|,.*)?",
    re.IGNORECASE,
)


def station_part(q: str) -> tuple[str, str | None] | None:
    """The station a query asks for by a station's or a train's word, and the state typed with
    it, or None: "Takoma Metro" is Takoma, "Exton, PA train station" is Exton in Pennsylvania.
    DC's is left out: there is one city in it."""
    asked = _STATION_ASKED.fullmatch(" ".join(q.split()))
    if asked is None:
        return None
    name = asked["name"]
    words = name.casefold().split()
    if words[-1] in OTHER_STATIONS or set(words) <= STATION_WORDS | TRAIN_WORDS | RAIL_KINDS:
        return None
    said = (asked["state"] or asked["after"] or "").casefold()
    if f"{name} {asked['state']}".casefold() == "west virginia":
        return None
    state = STATE_NAMES.get(said) or said.title() or None
    return name, None if state == STATE_NAMES["dc"] or said == "district of columbia" else state


def _named_station(row: dict, typed: str) -> bool:
    """A station whose name is all in what was typed ("Takoma" in "Takoma Metro")."""
    return _is_station(row) and _named_in(row["name"], typed)


def _extent(properties: dict) -> tuple[float, float, float, float] | None:
    """Photon's `extent` for a way or relation, as (west, south, east, north), or None.
    Photon gives it as [min lon, max lat, max lon, min lat]."""
    extent = properties.get("extent")
    if not isinstance(extent, list) or len(extent) != 4:
        return None
    try:
        west, north, east, south = (float(v) for v in extent)
    except (TypeError, ValueError):
        return None
    if not (west <= east and south <= north):
        return None
    return west, south, east, north


def is_area(row: dict) -> bool:
    """A result that is an area kept as its middle: a way or relation that is a park, a
    reserve, a campus or a battlefield - not a road, a town or a building."""
    if row["osm_type"] not in ("W", "R"):
        return False
    key = row["osm_key"]
    if key in AREA_VALUES:
        return row["osm_value"] in AREA_VALUES[key]
    return key in AREA_KEYS


def is_arrival(row: dict) -> bool:
    """A result that is where a visit starts: a visitor centre, an entrance or gate, parking,
    a trailhead or a boat launch."""
    return (row["osm_key"], row["osm_value"]) in ARRIVAL_TAGS or bool(
        ARRIVAL_WORDS.search(row["name"])
    )


def _inside(row: dict, area: dict, extent) -> bool:
    here = Point(row["lon"], row["lat"])
    if extent is None:
        return haversine(here, Point(area["lon"], area["lat"])) <= NO_EXTENT_REACH_M
    west, south, east, north = extent
    lon = min(max(row["lon"], west), east)
    lat = min(max(row["lat"], south), north)
    return haversine(here, Point(lon, lat)) <= EXTENT_SLACK_M


def named_for(own: str, name: str) -> bool:
    """Whether a row named `own` is named for the area `name`: it starts with the area's
    whole name and goes on after a word's end ("Rock Creek Park Gate", "Rock Creek Park -
    Picnic Grove 1"). "Rock Creek Parkway Parking" is the parkway's lot, not the park's: it
    was taken as Rock Creek Park's way in (the second 2026-11-08 hunt, P3)."""
    own, name = own.casefold(), name.casefold()
    return len(own) > len(name) and own.startswith(name) and not own[len(name)].isalnum()


def _go_in(area: dict, extent, rows: list[dict], near: tuple[float, float] | None = None) -> None:
    """Move an area's row to a way in of it among `rows` (see AREA_KEYS): the one nearest
    `near` (the search's bias point, where the rider is or the map is looking) when given,
    else Photon's first. A long park (Rock Creek, Patapsco Valley, the C&O Canal) has ways
    in miles apart, and Photon's first can be the lot at the far end (the second 2026-11-08
    hunt, P4)."""
    if not is_area(area):
        return
    found = [
        row
        for row in rows
        if row is not area
        and not is_area(row)
        and not row["way_in"]
        and named_for(row["name"], area["name"])
        and is_arrival(row)
        and _inside(row, area, extent)
    ]
    if not found:
        return
    if near is not None:
        here = Point(*near)
        found.sort(key=lambda row: haversine(here, Point(row["lon"], row["lat"])))
    area["way_in"] = found[0]["name"]
    area["lon"], area["lat"] = found[0]["lon"], found[0]["lat"]
