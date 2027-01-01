"""Parsing OpenStreetMap tag values into the quantities the classifier reads.

Every parser here returns `None` rather than a guess when a tag is missing or
unreadable. The defaulting happens once, in `stress`, where the rule is to err
toward the higher-stress reading; scattering defaults through the parsers would
hide which values were measured and which were assumed.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from .geo import METRES_PER_FOOT

MPH_PER_KMH = 0.621371

# A `maxspeed` value that names the law rather than a sign (OSM's `US:urban`, `US:rural`,
# `US-MD:urban`, and the `DC:urban` some mappers write): no number was posted, so the way is
# read as unposted, at the statutory default of the state the value or the way names
# (`routemaker.state_law`), and the speed is an assumption (review 2026-12-02, R13: read as a
# sign, `US:urban` was 25 mph "measured" in the District, whose law says 20, and in Florida,
# whose law says 30).
_ZONE_VALUE = re.compile(r"^([A-Za-z]{2})(?:-([A-Za-z]{2}))?:[A-Za-z_]+$")
# Posted speeds OSM writes in words: `walk`, a walking-pace sign.
IMPLICIT_MAXSPEED_MPH = {
    "walk": 5.0,
}


def is_zone_maxspeed(value: str | None) -> bool:
    """Whether a `maxspeed` value names a legal zone (`US:urban`) rather than a sign."""
    return bool(value) and _ZONE_VALUE.match(value.strip()) is not None


def zone_maxspeed_kind(value: str | None) -> str | None:
    """The zone a zone value names, lower case (`US:rural` is "rural"), or None."""
    match = _ZONE_VALUE.match((value or "").strip())
    return value.strip().rsplit(":", 1)[1].lower() if match and value else None


def zone_maxspeed_state(value: str | None) -> str | None:
    """The state a zone value names (`US-MD:urban` and `MD:urban` name Maryland), or None
    where it names the country only (`US:urban`) or is not a zone value."""
    match = _ZONE_VALUE.match((value or "").strip())
    if not match:
        return None
    country, state = match.group(1).upper(), match.group(2)
    if state:
        return state.upper()
    return None if country == "US" else country


_SPEED = re.compile(r"^\s*(\d+(?:\.\d+)?)\s*(mph|km/h|kmh|kph)?\s*$", re.I)


def maxspeed_is_unitless(value: str | None) -> bool:
    """Whether a `maxspeed` value is a bare number with no unit.

    Kept separate from the parse so the classifier can record the unit as an
    assumption: the number was surveyed, the unit was not.
    """
    if not value or value in IMPLICIT_MAXSPEED_MPH or is_zone_maxspeed(value):
        return False
    match = _SPEED.match(value)
    return bool(match) and not match.group(2)


def parse_maxspeed_mph(value: str | None) -> float | None:
    """Posted speed in mph.

    A bare number is read as **mph**, not as km/h. That is the opposite of the
    OSM convention, and it is deliberate for this deployment. The coverage area
    is a single US metro, where the number on the sign is in miles per hour and
    `maxspeed=45` is a US mapper omitting the unit rather than a 45 km/h zone -
    which does not exist here. Reading it as km/h turned 45 into 28 mph and
    dropped a 45 mph arterial to LTS2, which is the lower-stress reading of an
    ambiguous tag; the plan's rule for every ambiguous input is to err toward the
    higher-stress reading. The unit is recorded as an assumption so a reviewer
    can see which tier rested on it.

    If the coverage area ever leaves the United States this has to change with
    it, which is why it is one function and one comment rather than a constant.
    """
    if not value or is_zone_maxspeed(value):
        return None
    if value in IMPLICIT_MAXSPEED_MPH:
        return IMPLICIT_MAXSPEED_MPH[value]
    match = _SPEED.match(value)
    if not match:
        return None
    number = float(match.group(1))
    unit = (match.group(2) or "").lower()
    return number * MPH_PER_KMH if unit in {"km/h", "kmh", "kph"} else number


# The posted-speed keys the router reads (lua/vendor/graph_upstream.lua's
# `normalize_speed`), all of them a sign in mph here.
POSTED_SPEED_KEYS = ("maxspeed", "maxspeed:forward", "maxspeed:backward", "maxspeed:advisory")
# The directional limits, read where a way has no plain `maxspeed` (`posted_maxspeed`).
DIRECTIONAL_SPEED_KEYS = ("maxspeed:forward", "maxspeed:backward")


def _fastest(values: list[str]) -> str | None:
    """The part of `values`, each perhaps a `;` list, with the highest speed."""
    best: str | None = None
    best_mph = -1.0
    for value in values:
        for part in value.split(";"):
            mph = parse_maxspeed_mph(part.strip())
            if mph is not None and mph > best_mph:
                best, best_mph = part.strip(), mph
    return best


def posted_maxspeed(tags: dict[str, str]) -> str | None:
    """The posted speed the classifier reads, as written on the way, or None.

    `maxspeed`, a `;` list read as its largest part (`maxspeed=25;35` is a road
    posted 35 on part of it, the RL-8 rule for lanes); where it is absent, the
    higher of `maxspeed:forward` and `maxspeed:backward`, which the router reads
    too. A way tagged only by direction or as a list was read as unposted and
    took the class default (review 2026-10-29). A plain `maxspeed` wins over the
    directional keys because the District's street layer writes its speed there
    (`agency_roads`), and that record is meant to win over OSM's tags.
    """
    plain = tags.get("maxspeed")
    # A zone value (`US:urban`) is not a posted speed: the way is unposted, and the classifier
    # reads the zone's law (`stress.zone_law_mph`).
    if plain and not is_zone_maxspeed(plain):
        return _fastest([plain]) or plain
    return _fastest([tags[key] for key in DIRECTIONAL_SPEED_KEYS if tags.get(key)])


def maxspeed_in_mph_words(value: str | None) -> str | None:
    """A posted speed rewritten so the router reads it as `parse_maxspeed_mph`
    does, or None where it already does (review RL-5).

    The router's tag transform reads a bare number as km/h and knows the unit
    only as a lower-case "mph" at the end, so `maxspeed=45` was a 45 mph road
    to the classifier and a 28 mph (45 km/h) edge to the router, and so was
    `45 MPH`. The rebuild writes them `45 mph` into the extract the router is
    built from, the one reading both now share.
    """
    if not value or value in IMPLICIT_MAXSPEED_MPH or is_zone_maxspeed(value):
        return None
    match = _SPEED.match(value)
    if not match:
        return None
    unit = match.group(2)
    if unit is not None and (unit.lower() != "mph" or value.endswith("mph")):
        return None
    return f"{match.group(1)} mph"


def parse_int(value: str | None) -> int | None:
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return None


def parse_lanes(value: str | None) -> int | None:
    """A lane count, a `;` list read as its largest part (review RL-8).

    `lanes=2;3` is a road that carries two lanes on one stretch and three on
    another, or a mapper unsure which; read as an int it was unreadable and fell
    back to the one assumed lane. The largest part is the higher-stress reading.
    """
    if value is None:
        return None
    parts = [n for part in str(value).split(";") if (n := parse_int(part)) is not None]
    return max(parts) if parts else None


# The width forms OSM actually carries here, and the one place they are read.
# Whitespace is stripped first, as in the Lua, so "3 ft" and "3ft" are one case.
_WIDTH_COMMA = re.compile(r"^(\d+),(\d+)$")
_WIDTH_FEET_INCHES = re.compile(r"^(\d+\.?\d*)'(\d+\.?\d*)\"?$")
_WIDTH_FEET = re.compile(r"^(\d+\.?\d*)(?:'|ft|feet)$")
_WIDTH_METRES = re.compile(r"^(\d+\.?\d*)m?$")


def parse_width_m(value: str | None) -> float | None:
    """Width in metres, or None when the value cannot be read.

    Deliberately the same grammar as `M.parse_width_m` in
    `lua/routemaker_remap.lua`, value for value, and pinned against the same
    table of cases that the Lua suite uses. The two parsers read the same OSM
    tags on the same extract - this one for `shoulder:*:width` and
    `cycleway:*:width`, the Lua one for a bollard's `maxwidth` - and while they
    disagreed the disagreement ran in the dangerous direction both ways:
    `"8 feet"` came back as 8.0 *metres* here, a twenty-six-foot shoulder, which
    clears Furth's widest criterion and rates a road low-stress on a tag that
    says nothing of the kind; while `"2.4m"`, `"1,5"` and `5'6"` came back as
    None here and parsed correctly in the Lua, so a surveyed width was silently
    an unsurveyed one on this side of the pipeline.

    The module's rule holds: anything this cannot read is None, never a guess.
    A bare number is metres, which is OSM's convention for `width` and is the
    opposite of the `maxspeed` decision one function up - `maxspeed` has a US
    sign behind it and width does not.
    """
    if not value:
        return None
    text = "".join(str(value).lower().split())

    # Comma as the decimal separator: "1,5" is one and a half metres. Only when
    # it separates digits and appears once, so a list like "1,5,2" is refused
    # rather than guessed at.
    if comma := _WIDTH_COMMA.match(text):
        text = f"{comma.group(1)}.{comma.group(2)}"

    # Feet, with or without inches: 5'6", 3', 3ft, 3feet.
    if match := _WIDTH_FEET_INCHES.match(text):
        return (
            float(match.group(1)) * METRES_PER_FOOT + float(match.group(2)) * METRES_PER_FOOT / 12
        )
    if match := _WIDTH_FEET.match(text):
        return float(match.group(1)) * METRES_PER_FOOT

    # Metres, with or without the unit spelled out.
    match = _WIDTH_METRES.match(text)
    return float(match.group(1)) if match else None


# An access list (`bicycle=no;yes`, `access=private;no`) is read as its most
# restrictive part. Valhalla 3.6.1 began reading such lists part by part and
# letting any part that grants access win (valhalla/valhalla#5560), and this
# project reads unclear access as closed, so the tag transform narrows them
# before anything reads them (`narrow_access_lists` in lua/routemaker_remap.lua,
# the same keys: every one upstream reads part by part for a bicycle,
# held to this function by tests/test_lua_remap.py). The same rule: `no` if any
# part is `no`, else the first part that is not a plain grant, else the list.
ACCESS_LIST_KEYS = (
    "access",
    "vehicle",
    "vehicle:forward",
    "vehicle:backward",
    "bicycle",
    "bicycle:forward",
    "bicycle:backward",
    "bicycle_road",
    "cycleway",
)
PERMISSIVE_ACCESS = frozenset({"yes", "permissive", "designated", "official", "public", "allowed"})


def most_restrictive(value: str | None) -> str | None:
    """An access value with any `;` list reduced to its most restrictive part."""
    if value is None or ";" not in value:
        return value
    parts = [part.strip() for part in value.split(";")]
    if "no" in parts:
        return "no"
    return next((part for part in parts if part and part not in PERMISSIVE_ACCESS), value)


def narrow_access_lists(tags: Mapping[str, str]) -> dict[str, str]:
    """A copy of `tags` with every access list narrowed, as the transform does."""
    narrowed = dict(tags)
    for key in ACCESS_LIST_KEYS:
        value = narrowed.get(key)
        if value is not None:
            narrowed[key] = most_restrictive(value)
    return narrowed


# Buses are motor traffic (FOLLOWUP-BUS-ROADS, review of wip/pre-rebuild,
# 2026-10-06). A road closed to motor vehicles but open to buses
# (`motor_vehicle=no` + `bus=yes` or `psv=designated`: Exchange Ave and Fayette
# St in Baltimore, Neabsco Stream Dr) still carries them, so it is neither
# car-free (`facility.closed_to_motor_traffic`, `facility.car_free_when`) nor
# capped by the motor-restriction rule (`stress.motor_restriction`, 444): it is
# rated as the road its class and speed make it. Only `yes` and `designated`,
# the values that put buses on the road as a matter of course; `bus=no`,
# `psv=permit` and the like leave the way as its other tags read it.
BUS_KEYS = ("bus", "psv")
BUS_OPEN_VALUES = frozenset({"yes", "designated"})


# So are trucks, coaches and taxis (the owner, 2026-12-30: "Truck 219 is listed as closed
# to traffic. It obviously isn't"). US 219 Truck at Ridgway PA is `motor_vehicle=no` +
# `hgv=designated`, OSM's way of writing a truck-only road: the more specific key wins.
COMMERCIAL_KEYS = (*BUS_KEYS, "coach", "tourist_bus", "hgv", "goods", "taxi")


def _every_part_in(value: str | None, values: frozenset[str]) -> bool:
    """Whether a tag is there and every part of its `;` list is one of `values`."""
    return value is not None and all(part.strip() in values for part in value.split(";"))


def open_to_commercial_traffic(tags: Mapping[str, str]) -> bool:
    """Whether a way's own tags put buses, trucks or taxis on it (a `COMMERCIAL_KEYS` key
    `yes` or `designated`); a list (`designated;yes`) only where every part is one."""
    return any(_every_part_in(tags.get(key), BUS_OPEN_VALUES) for key in COMMERCIAL_KEYS)


# `motorcar`, `motor_vehicle` or `vehicle` values that let the public drive a road
# whose broader tag is `no`. Not `official`: authorized vehicles only.
CAR_OPEN_VALUES = frozenset({"yes", "designated", "permissive"})


def open_to_cars(tags: Mapping[str, str]) -> bool:
    """Whether a way's own tags open it to cars by name: `motorcar`, else `motor_vehicle`,
    else `vehicle`, the most specific key winning. `access=no` + `motor_vehicle=yes` +
    `bicycle=yes` (US 60 in Huntington WV) is an ordinary road that only its walkers and
    horses are kept off."""
    for key in ("motorcar", "motor_vehicle", "vehicle"):
        if key in tags:
            return _every_part_in(tags[key], CAR_OPEN_VALUES)
    return False


# `oneway` values that make a way one-way. Exactly these: `oneway=no` is a
# mapper stating the street is two-way, and `reversible` and `alternating` are
# streets whose direction changes, where both sides are in use over a day.
ONEWAY_VALUES = frozenset({"yes", "1", "-1", "true"})
# The junctions that are one-way without a `oneway` tag: OSM implies it on a
# roundabout and mappers mostly leave the tag off (1,089 of the region's 2,729
# roundabout road ways, 2026-09-25 extract). Upstream's graph forces them
# one-way (lua/vendor/graph_upstream.lua; `pipeline.variants.ONEWAY_JUNCTIONS`
# is the same set), and OWNER-DECISIONS 228 has stress and junction pricing
# read them so too, region-wide.
ONEWAY_JUNCTIONS = frozenset({"roundabout", "circular"})


def is_oneway(tags: Mapping[str, str]) -> bool:
    """Whether traffic runs one way only: a `oneway` tag that says so, or a
    roundabout or circular junction not tagged `oneway=no` (OWNER-DECISIONS
    228). The one reading of one-way for the classifier, the segment table's
    `road_oneway` and `road_lanes`, the divided-road pairing and the agency
    overlay (`agency_roads`); the graph's own reading is
    `pipeline.variants.is_motor_oneway`."""
    if tags.get("oneway") in ONEWAY_VALUES:
        return True
    return tags.get("junction") in ONEWAY_JUNCTIONS and tags.get("oneway") != "no"


DIRECTIONAL_LANE_KEYS = ("lanes:forward", "lanes:backward")


def lanes_per_direction(tags: dict[str, str]) -> int | None:
    """Through lanes in the direction of travel.

    `lanes` counts both directions on a two-way road, so comparing a raw `lanes`
    value against a Furth table built on per-direction counts reads every two-way
    street as one class worse than it is.

    Where both directional keys are present the *larger* of the two is returned,
    rather than whichever of them is read first. They are not alternatives, they
    are the two directions, and a way is scored once for both: one tier is
    stored per way and a rider uses the way in either direction. So
    `lanes=4, lanes:forward=1, lanes:backward=3` is a road that carries three
    lanes one way round, and returning the forward 1 read it as a single-lane
    street - LTS3 on the mixed-traffic table where its mirror image, the same
    road with the two values swapped, came out LTS4. Taking the maximum is this
    module's rule of erring toward the higher-stress reading of an ambiguous
    input, and it is what makes the tier independent of which side a mapper
    happened to tag first.
    """
    total = parse_lanes(tags.get("lanes"))
    if is_oneway(tags):
        return _one_way_through_lanes(tags, total)
    through = _two_way_through(tags, total)
    if through:
        return max(1, max(through))
    if total is None:
        return None
    return max(1, total // 2)


def lanes_fewer_direction(tags: dict[str, str]) -> int | None:
    """The through lanes of the quieter direction of a two-way road where it has fewer than
    the busier one (`lanes_per_direction`), e.g. 1 on `lanes:forward=2, lanes:backward=1`;
    None on a one-way, on a road the same each way, or where the directions are not mapped.
    Said beside the busier count ("2 one way, 1 the other"), never read by the classifier."""
    if is_oneway(tags):
        return None
    through = [max(1, n) for n in _two_way_through(tags, parse_lanes(tags.get("lanes")))]
    if len(through) == 2 and min(through) < max(through):
        return min(through)
    return None


def _two_way_through(tags: dict[str, str], total: int | None) -> list[int]:
    """A two-way road's through lanes by direction, where `lanes:forward` or `lanes:backward`
    is mapped (less the turn bays OSM marks); empty where neither is."""
    directional = [
        value for key in DIRECTIONAL_LANE_KEYS if (value := parse_lanes(tags.get(key))) is not None
    ]
    if len(directional) == 1 and total is not None and not is_oneway(tags):
        # One direction tagged on a two-way road whose total is known: the
        # other direction is the rest (review RL-8). `lanes=4` with only
        # `lanes:forward=1` carries three the other way, not one. A centre
        # turn lane (`lanes:both_ways`) is in the total and in neither.
        shared = parse_lanes(tags.get("lanes:both_ways")) or 0
        directional.append(total - shared - directional[0])
    if directional:
        through = [
            _less_turn_bays(tags, key, value)
            for key, value in zip(DIRECTIONAL_LANE_KEYS, _directional_values(tags), strict=True)
            if value is not None
        ]
        # A direction filled in from the total (RL-8) has no key of its own to read turns from.
        through += directional[len(through) :]
        return through
    return []


def _one_way_through_lanes(tags: dict[str, str], total: int | None) -> int | None:
    """Through lanes on a one-way: the with-flow direction's own count (`lanes:forward`,
    or `lanes:backward` on `oneway=-1`), else `lanes` less the contraflow count, else
    `lanes`. A directional key on a one-way is a contraflow lane (a bus or bike lane)
    or the with-flow lanes beside one, never the larger of two directions: the larger
    of them read a lone `lanes:backward=1` contraflow bus lane as the one through lane
    of a four-lane one-way. A contraflow count with no total leaves the through lanes
    unknown."""
    with_flow, contraflow = DIRECTIONAL_LANE_KEYS
    if tags.get("oneway") == "-1":
        with_flow, contraflow = contraflow, with_flow
    flowing = parse_lanes(tags.get(with_flow))
    if flowing is not None:
        return max(1, _less_turn_bays(tags, with_flow, flowing))
    if total is None:
        return None
    against = parse_lanes(tags.get(contraflow))
    if against is not None:
        return max(1, _less_turn_bays(tags, with_flow, total - against))
    # A one-way's lanes all run one way, so its `turn:lanes` is read against `lanes` as
    # a direction's is against its own key: a turn bay is not a through lane (review
    # 2026-12-02, R16: three lanes with a left bay took the wide one-way floor).
    return max(1, _less_turn_bays(tags, "lanes", total))


def _directional_values(tags: dict[str, str]) -> list[int | None]:
    return [parse_lanes(tags.get(key)) for key in DIRECTIONAL_LANE_KEYS]


def _less_turn_bays(tags: dict[str, str], key: str, count: int) -> int:
    """`count` lanes one way less the turn-only lanes OSM maps that way (`turn:<key>`, e.g.
    `turn:lanes:forward=left|through;right`), where it lists exactly `count` lanes: a turn bay is
    not a through lane (the owner, 2026-11-13, of K Street NE: "one lane each way with the
    occasional turning lane"). A lane marked `through`, `none` or nothing carries through
    traffic. A list of another length is about other lanes, and the count stands."""
    turns = tags.get(f"turn:{key}")
    if not turns:
        return count
    lanes = turns.split("|")
    if len(lanes) != count:
        return count
    through = sum(
        1
        for lane in lanes
        if not lane.strip() or {"through", "none"} & {part.strip() for part in lane.split(";")}
    )
    return max(1, through)


# `no_parking`, `no_stopping` and `no_standing` all say parking is absent.
# Reading them as present flipped the bike-lane width threshold from 1.7 m to
# 4.1 m and, worse, removed "parking" from the assumed list - so the result
# claimed the input was measured while reading it backwards.
PARKING_ABSENT_VALUES = frozenset(
    {"no", "none", "separate", "no_parking", "no_stopping", "no_standing"}
)


def _parking_side_keys(side: str) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """(the presence keys that speak for one side, most specific first; the
    orientation keys read as presence where none of those is tagged).

    The current scheme (`parking:<side>`, `parking:both`) before the older one
    (`parking:lane:<side>`, `parking:lane:both`, `parking:lane`), the cycleway
    side model's precedence (`CYCLEWAY_SIDE_KEYS`)."""
    return (
        (
            f"parking:{side}",
            "parking:both",
            f"parking:lane:{side}",
            "parking:lane:both",
            "parking:lane",
        ),
        (f"parking:{side}:orientation", "parking:both:orientation"),
    )


def parking_on_side(tags: dict[str, str], side: str) -> bool | None:
    """Whether parking runs along one side ("left" or "right"); None where no
    presence key speaks for it."""
    presence, orientation = _parking_side_keys(side)
    value = _first(tags, presence) or _first(tags, orientation)
    if value is None:
        return None
    return value not in PARKING_ABSENT_VALUES


def has_parking_lane(tags: dict[str, str], sides: Sequence[str] = ("left", "right")) -> bool | None:
    """Whether on-street parking runs alongside, which changes the bike-lane table.

    Returns None when nothing in the tags speaks to it, since absence of a
    `parking:*` tag is not evidence that parking is absent.

    Only the presence keys, side by side (`parking_on_side`), and only on `sides`:
    the classifier passes the sides its painted lane is on (`provision_sides`).
    Hunt 2, S2 and S3 (2026-11-08): every value under the `parking:*` prefixes
    counted, so the current scheme's `parking:both=no` + `parking:both:reason=
    bike_lane` read as parking present (`bike_lane` is no absent value), and so did
    any `:markings`, `:fee` or `:zone` beside a `no`. And the side was not asked,
    so a one-way's left-side lane with `parking:left=no` and `parking:right=lane`
    was a door-zone lane: each rated LTS 3 where the lane is LTS 2 at 30 mph.
    `parking:condition:*` is not evidence that parking exists, and is not read.

    Parking on any of `sides` is parking alongside; else a side that says none is
    none; else unknown.
    """
    found = [parking_on_side(tags, side) for side in sides]
    if True in found:
        return True
    if False in found:
        return False
    return None


# The `cycleway` values that describe a facility *on this way*, split by how much
# separation the facility gives, because the two sets score on different tables.
# They live here rather than in `stress` because `cycleway_provision` has to rank
# one side of a road against the other before the classifier sees either, and
# ranking needs to know which values are facilities and how much they give;
# `stress` imports both names and reads them at the facility step.
#
# `separate` is deliberately absent from both, and its absence is the whole of
# the rule these sets encode: a cycleway value has to describe a facility this
# way carries. `cycleway=separate` says the opposite - that the facility is
# mapped as a way of its own, somewhere off to the side - so it is a pointer to
# another OSM object and says nothing whatever about the carriageway. Reading it
# as a separated track here rated the roadway by the facility next to it: a
# 45 mph six-lane primary tagged `cycleway=separate` came out LTS1, where the
# same road bare comes out LTS4, and it shut the volume gate too because a
# cycleway value counts as a provision. The separate way is in the extract and
# is classified on its own merits - it is trail-class, so it returns LTS1 at the
# top of `classify` - so the low-stress reading is already in the graph, on the
# object that earned it. The roadway is scored as the roadway it is.
#
# `has_parking_lane` reads the same OSM idiom the same way: `parking:*=separate`
# is in its `absent` set, because there too the value means "recorded
# elsewhere", not "present here".
#
# `left` and `right` are absent for a related reason: they are key suffixes
# (`cycleway:left=lane`), never values, and the side record only ever holds the
# value half of a tag. Listing them here could only ever match a way tagged
# `cycleway=left`, which is not a thing a mapper writes.
SEPARATED_CYCLEWAY = frozenset({"track", "opposite_track"})
PAINTED_CYCLEWAY = frozenset({"lane", "opposite_lane", "buffered_lane"})

SIDES = ("left", "right")

# The key forms that speak for one side of the road, most specific first. The
# order is the precedence and it is the whole of the side model: a side key
# answers for its side alone, `:both` answers for each side the side key leaves
# unsaid, and the bare key answers for whatever is left. `cycleway=track` with
# `cycleway:right=no` is therefore a track on the left and nothing on the right
# - the mapper's refinement of the general tag - and never "a track, somewhere".
#
# `lua/routemaker_remap.lua` carries the same table as `M.CYCLEWAY_SIDE_KEYS`,
# and `tests/test_lua_remap.py` holds the two to one another.
CYCLEWAY_SIDE_KEYS = {side: (f"cycleway:{side}", "cycleway:both", "cycleway") for side in SIDES}
CYCLEWAY_SIDE_WIDTH_KEYS = {
    side: (f"cycleway:{side}:width", "cycleway:both:width", "cycleway:width") for side in SIDES
}
# Every key form a cycleway value arrives in, for readers that ask about the
# way as a whole rather than about one side of it.
CYCLEWAY_KEYS = ("cycleway", "cycleway:both", "cycleway:left", "cycleway:right")


def _first(tags: dict[str, str], keys: tuple[str, ...]) -> str | None:
    """The value of the most specific key present, read in precedence order."""
    for key in keys:
        if value := tags.get(key):
            return value
    return None


def _first_width(tags: dict[str, str], keys: tuple[str, ...]) -> float | None:
    """The most specific surveyed width, read in precedence order."""
    for key in keys:
        if (width := parse_width_m(tags.get(key))) is not None:
            return width
    return None


def _facility_rank(value: str | None) -> int:
    """How much separation one side's value gives. Higher is better."""
    if value in SEPARATED_CYCLEWAY:
        return 2
    if value in PAINTED_CYCLEWAY:
        return 1
    return 0


@dataclass(frozen=True)
class CyclewaySide:
    """What one side of the road carries: one value and one width.

    `value` is the tag value the precedence settles on, or None when no key
    speaks for the side. `width_m` is the side's own surveyed width, read with
    the same precedence, and it is dropped when the side declares something that
    is not a facility: a side saying `no` has nothing, so it has no lane to be
    wide. A side nobody has spoken for keeps a width somebody surveyed, since the
    survey is the only fact about it.
    """

    value: str | None
    width_m: float | None
    # The side's own `cycleway:<side>:oneway` says it runs against the way's
    # traffic: the modern tagging of a contraflow lane (`cycleway_sides`).
    against_traffic: bool = False
    # The side's own `cycleway:<side>:oneway=no`: a two-way lane or track on one
    # side of the road, which a rider going either way may use (`_directions`).
    two_way: bool = False

    @property
    def rank(self) -> int:
        return _facility_rank(self.value)

    @property
    def contraflow(self) -> bool:
        """The facility runs against a one-way's traffic: an `opposite*` value, or
        a side whose own `oneway` points against the traffic (review RL-2)."""
        return self.against_traffic or bool(self.value and self.value.startswith("opposite"))


_FORWARD_VALUES = frozenset({"yes", "true", "1"})


def _first_key(tags: dict[str, str], keys: tuple[str, ...]) -> str | None:
    """The most specific key present, read in precedence order (`_first`'s key)."""
    for key in keys:
        if tags.get(key):
            return key
    return None


def _against_traffic(tags: dict[str, str], key: str | None) -> bool:
    """Whether the facility a side's value came from (`key`) is one-way against
    a one-way road's traffic.

    `cycleway:left=lane` + `cycleway:left:oneway=-1` is OSM's current form of
    the contraflow lane the older scheme wrote `cycleway:left=opposite_lane`.
    The `:oneway` is read at the level of the key the value came from, never
    another: a bare `cycleway:oneway` qualifies only the bare `cycleway`, so
    it never makes a `cycleway:right=lane` with the traffic a contraflow one.
    The traffic runs against the way's nodes on `oneway=-1`, so there a
    facility tagged `oneway=yes` is the contraflow one.
    """
    if key is None or not is_oneway(tags):
        return False
    facility = tags.get(f"{key}:oneway")
    if facility == "-1":
        return tags.get("oneway") != "-1"
    if facility in _FORWARD_VALUES:
        return tags.get("oneway") == "-1"
    return False


def cycleway_sides(tags: dict[str, str]) -> dict[str, CyclewaySide]:
    """The two sides of the road, each resolved on its own by the precedence."""
    sides = {}
    for side in SIDES:
        value = _first(tags, CYCLEWAY_SIDE_KEYS[side])
        width = _first_width(tags, CYCLEWAY_SIDE_WIDTH_KEYS[side])
        if value is not None and _facility_rank(value) == 0:
            width = None
        key = _first_key(tags, CYCLEWAY_SIDE_KEYS[side])
        against = _against_traffic(tags, key)
        # Read at the key the value came from, as `_against_traffic` reads it.
        two_way = key is not None and tags.get(f"{key}:oneway") == "no"
        sides[side] = CyclewaySide(value, width, against, two_way)
    return sides


@dataclass(frozen=True)
class Provision:
    """The facility on the worst direction a rider may be made to use.

    `values` are the resolved values of the sides that set it and `width_m` the
    narrowest surveyed width among those sides, or None if none is surveyed.
    """

    rank: int
    values: frozenset[str]
    width_m: float | None


def _directions(tags: dict[str, str], sides: dict[str, CyclewaySide]) -> list[list[CyclewaySide]]:
    """The directions of bicycle travel, each as the sides that can serve it.

    On a two-way street each side is one direction. On a one-way street there
    is one direction and either side serves it.

    But a contraflow facility (`CyclewaySide.contraflow`) is the contraflow
    rider's alone, and the with-flow rider has only what the other sides carry -
    the contraflow rider can use that and the contraflow facility besides, so
    the with-flow direction is the weaker of the two and the one scored.
    Measured, before this: `oneway=yes` + `oneway:bicycle=no` +
    `cycleway:left=opposite_lane` took the one-way union and rated the painted
    lane, though the rider travelling with the traffic has no lane at all.

    Whatever the tagging says it with (review RL-2): the same lane without
    `oneway:bicycle=no`, which the older scheme left implied, and the modern
    `cycleway:left=lane` + `cycleway:left:oneway=-1`, each still took the union
    and came out a tier calmer than the first form.

    A two-way facility on one side (`cycleway:right=track` +
    `cycleway:right:oneway=no`, the usual tagging of a two-way protected track
    along a two-way road) serves both directions (hunt 3, stress 1). Read as one
    direction's, the other direction had nothing and the way was mixed traffic:
    LTS 3 at 30 mph on a road the map draws a track along.
    """
    left, right = sides["left"], sides["right"]
    if not is_oneway(tags):
        return [
            [left] + ([right] if right.two_way else []),
            [right] + ([left] if left.two_way else []),
        ]
    return [[s for s in (left, right) if not s.contraflow]]


def cycleway_provision(tags: dict[str, str]) -> Provision:
    """The cycleway provision the way is scored on: **the worst direction**.

    Each direction takes the best facility among the sides that serve it, and
    the way takes the weakest direction, because one tier is stored per way and
    a rider uses it either way round. The width follows the same shape: within
    a direction the widest surveyed lane among the sides that give its best
    facility, since one rider has the choice of both, and across directions the
    narrowest, since a rider may be made to use either. Only the sides that set
    the provision enter it, so a track's width on one side never rates the
    painted lane on the other.

    Measured, before this, on a 35 mph four-lane two-way secondary where the
    bare road is LTS4: `cycleway=track` with `cycleway:right=no` came out LTS1,
    because the general key was unioned into the right side and the best value
    kept. The right side says `no`, and the side key is the more specific tag.
    """
    return _provision(_directions(tags, cycleway_sides(tags)), min)


def best_direction_provision(tags: dict[str, str]) -> Provision:
    """The provision on the **best** direction, for the map alone (the review of
    17f69082): where `cycleway_provision` takes the weakest direction, this takes
    the strongest, and on a one-way street the contraflow rider's direction, every
    side, is one of them. So a contraflow-only lane (11th Street NW's
    `cycleway:left=lane` + `cycleway:left:oneway=-1`) is drawn as the lane it is,
    while the tier and the routing price (`facility.facility`, `rm:facility`) stay
    on the rider with the traffic, who has none."""
    sides = cycleway_sides(tags)
    directions = _directions(tags, sides)
    if is_oneway(tags):
        directions.append([sides["left"], sides["right"]])
    return _provision(directions, max)


def _provision(directions: list[list[CyclewaySide]], pick) -> Provision:
    """The provision of the direction `pick` (min: the worst, max: the best) ranks
    first, and its width the same way round across the directions that give it."""
    ranked = []
    for candidates in directions:
        best = max((s.rank for s in candidates), default=0)
        at_best = [s for s in candidates if s.rank == best]
        surveyed = [s.width_m for s in at_best if s.width_m is not None]
        ranked.append((best, at_best, max(surveyed) if surveyed else None))
    rank = pick(best for best, _, _ in ranked)
    used = [(sides, width) for best, sides, width in ranked if best == rank]
    widths = [width for _, width in used if width is not None]
    return Provision(
        rank,
        frozenset(s.value for sides, _ in used for s in sides if s.value is not None),
        pick(widths) if widths else None,
    )


# A side's buffer, by the same precedence as its value: the side's own key, then
# `:both`, then the bare key.
CYCLEWAY_SIDE_BUFFER_KEYS = {
    side: (f"cycleway:{side}:buffer", "cycleway:both:buffer", "cycleway:buffer") for side in SIDES
}
_NO_BUFFER = frozenset({"no", "none", "0"})


def side_buffered(tags: dict[str, str], side: str) -> bool:
    """Whether one side's lane has a buffer: its value is `buffered_lane`, or the
    buffer key that speaks for the side says something other than no."""
    if _first(tags, CYCLEWAY_SIDE_KEYS[side]) == "buffered_lane":
        return True
    buffer = _first(tags, CYCLEWAY_SIDE_BUFFER_KEYS[side])
    return buffer is not None and buffer not in _NO_BUFFER


def provision_sides(tags: dict[str, str]) -> tuple[str, ...]:
    """The sides ("left", "right") whose facility sets `cycleway_provision`: on a
    two-way street the sides at the weakest direction's rank, on a one-way the
    sides at the best rank among those the with-flow rider may use (a contraflow
    side is not one, `_directions`). For the parking beside the lane scored
    (`has_parking_lane`; hunt 2, S3)."""
    sides = cycleway_sides(tags)
    rank = cycleway_provision(tags).rank
    serving = [n for n in SIDES if not (is_oneway(tags) and sides[n].contraflow)]
    return tuple(n for n in serving if sides[n].rank == rank)


def cycleway_values(tags: dict[str, str]) -> set[str]:
    """The cycleway values describing the provision a rider may be made to use.

    One rule, the same one `cycleway_width_m`, `has_shoulder` and
    `shoulder_width_m` keep: **score the worst side a rider may be made to use.**

    On a two-way street each side is a direction. A rider heading one way is on
    the left-hand side and heading the other way is on the right, and one tier
    is stored per way, so the way's provision is the *weaker* of its two sides.
    A side with no facility - no key speaking for it, or the most specific key
    that does saying `no` - is no facility, and a one-sided lane on a two-way
    street is therefore mixed traffic for the direction that does not have it.

    On a one-way street there is only one direction of travel, so a facility on
    either side is the facility of the only trip anyone makes on the way. That
    is most of the District's protected network, where `cycleway:left=
    opposite_lane` and `cycleway:left=track` on a one-way street are how a
    contraflow lane is tagged. The carve-out declines for a contraflow facility
    (an `opposite*` value, or a side whose own `oneway` runs against the
    traffic): it is the contraflow rider's alone, and the with-flow rider is
    scored on what is left, however the contraflow is tagged (review RL-2).

    Returns the weaker direction's values, so an absent or `no` side answers
    with what it says rather than with the other side's facility.
    """
    return set(cycleway_provision(tags).values)


def cycleway_width_m(tags: dict[str, str]) -> float | None:
    """The surveyed width of the provision the way is scored on.

    A width belongs to its side: `cycleway:left:width` is the left lane's,
    `cycleway:both:width` each side's unless that side has its own, and
    `cycleway:width` whatever is left. The sides compared are the ones that set
    the provision. On a two-way street with a lane each side the narrower is
    the answer - a rider is on whichever side the route uses, and the tile
    build does not know which - while a track's width never stands in for the
    painted lane opposite it. On a one-way street with a lane each side the one
    rider has the wider. A side with no surveyed width does not enter either
    comparison.
    """
    return cycleway_provision(tags).width_m


# The shoulder keys, split into levels the way the cycleway keys are, most
# specific first: each level is a presence key and its width key.
SHOULDER_SIDE_LEVELS = {
    side: (
        (f"shoulder:{side}", f"shoulder:{side}:width"),
        ("shoulder:both", "shoulder:both:width"),
        ("shoulder", "shoulder:width"),
    )
    for side in SIDES
}

SHOULDER_ABSENT = frozenset({"no", "none"})


def _shoulder_levels(tags: dict[str, str], side: str) -> list[tuple[str | None, float | None]]:
    """One side's (presence, width) at each level, most specific first.

    The bare `shoulder` key also takes a side as its value (`shoulder=right`),
    and then it speaks for the named side only, and says `no` for the other.
    """
    levels = []
    for presence_key, width_key in SHOULDER_SIDE_LEVELS[side]:
        value, width = tags.get(presence_key) or None, parse_width_m(tags.get(width_key))
        if presence_key == "shoulder" and value in SIDES and value != side:
            value, width = "no", None
        levels.append((value, width))
    return levels


def _shoulder_on_side(tags: dict[str, str], side: str) -> tuple[bool | None, float | None]:
    """Whether one side of the road has a shoulder, and how wide it is.

    The first level that says anything about the side answers for it - a
    presence key or a surveyed width, and the width is presence on its own. So
    `shoulder=yes` + `shoulder:width=2.4` + `shoulder:right=no` has no shoulder
    on the right: the side key is the more specific tag, and the general width
    measured the shoulder that exists, on the left. Within one level a width
    beats a `no`; see `has_shoulder`. A side found present takes the most
    specific width surveyed for it at that level or below.

    Returns (None, None) when nothing speaks for the side.
    """
    levels = _shoulder_levels(tags, side)
    for index, (value, width) in enumerate(levels):
        if width is None and value is None:
            continue
        if width is None and value in SHOULDER_ABSENT:
            return False, None
        below = [w for _, w in levels[index:] if w is not None]
        return True, below[0] if below else None
    return None, None


def _shoulder_directions(tags: dict[str, str]) -> list[list[tuple[bool | None, float | None]]]:
    left, right = (_shoulder_on_side(tags, side) for side in SIDES)
    if is_oneway(tags):
        return [[left, right]]
    return [[left], [right]]


def has_shoulder(tags: dict[str, str]) -> bool | None:
    """Whether a rider going either way along the road has a shoulder to sit in.

    Each side is read on its own and the sides are then combined by
    `cycleway_provision`'s rule, which is this module's one rule for a provision
    that can be tagged per side: **score the worst side a rider may be made to
    use.** On a two-way street the two sides are the two directions of travel,
    one tier is stored per way, and a shoulder on the right only is nothing at
    all to a rider heading the other way - so both sides have to have one. On a
    one-way street there is one direction and one side in use, so either side
    answers for the way.

    Returns None only when nothing in the tags speaks to shoulders at all, since
    absence of a `shoulder:*` tag is not evidence that shoulders are absent. A
    way that says something about one side and nothing about the other has
    spoken, and the answer for the way is False.

    Within a side the keys are a general tag and refinements of it, and the most
    specific one that speaks answers: a way carrying `shoulder=no` *and*
    `shoulder:right=yes` has a shoulder on the right, and a way carrying
    `shoulder=yes` and `shoulder:right=no` has none there.

    A surveyed width counts as presence on its own. `shoulder:width=2.4` with no
    presence key is a mapper who measured the shoulder and did not separately
    assert that it exists; reading that as "no shoulder tagged" threw away the
    only measurement on the way, and it is the measurement, not the presence
    key, that the bike-lane table needs.

    That includes the contradictory pair at one level, and deliberately:
    `shoulder=no` together with `shoulder:width` reads as **present**. The two
    tags disagree, and the width is the survey - somebody went and measured a
    shoulder, which is not a thing to do to a road that has none. It errs toward
    the lower-stress reading on a contradiction, which is the one place in this
    module that happens, and it is bounded - the width still has to clear
    `RIDEABLE_SHOULDER_M` before `stress` credits anything for it. A `no` on a
    *more specific* key than the width is not a contradiction but a refinement,
    and the side has nothing.
    """
    directions = _shoulder_directions(tags)
    if all(present is None for sides in directions for present, _ in sides):
        return None
    return all(any(present for present, _ in sides) for sides in directions)


def shoulder_width_m(tags: dict[str, str]) -> float | None:
    """The surveyed width of the shoulder on the worst direction.

    The narrowest across directions rather than the first: on a two-way street
    with a shoulder on each side a rider is on whichever side the route uses,
    and the tile build does not know which. Within one direction - both sides
    of a one-way street - the rider has the wider of the two, so adding a
    narrower second shoulder never takes the first one away. A width belongs to
    its side, so a side with no shoulder contributes none, and a side with no
    surveyed width does not enter the comparison.
    """
    widths = []
    for sides in _shoulder_directions(tags):
        surveyed = [width for present, width in sides if present and width is not None]
        if surveyed:
            widths.append(max(surveyed))
    return min(widths) if widths else None
