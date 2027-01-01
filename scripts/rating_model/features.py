"""The facts the rating model reads, as numbers, from the same records the AI raters read.

`street` takes one street group (a line of a rating run's units.jsonl), `side_path` one of its side
path groups, and `junction` one junction (a line of its items.jsonl). A fact nobody recorded is NaN,
which the model handles itself. Names are read only to find the other stretches of a road. The order
of the numbers is the model's: change it only with a new training run.
"""

from __future__ import annotations

import json
import math
from collections import defaultdict

NAN = float("nan")

ROAD_CLASS = {
    "motorway": 7,
    "trunk": 6,
    "primary": 5,
    "secondary": 4,
    "tertiary": 3,
    "unclassified": 2,
    "road": 1.5,
    "residential": 1,
    "living_street": 0,
}
# Homes or jobs a square mile, in the raters' bands.
DENSITY = {
    "<250": 0,
    "250-1k": 1,
    "1k-3k": 2,
    "1k-4k": 2,
    "3k-6k": 3,
    "3k-8k": 3,
    "4k-10k": 3,
    "6k+": 4,
    "8k+": 4,
    "10k+": 4,
}
FROM_MAP = "from the map"
BANDS = ((250, "<250"), (1000, "250-1k"), (3000, "1k-3k"), (8000, "3k-8k"))


def _number(value) -> float:
    """The first number in a tag such as "35 mph" or "2;3", else NaN."""
    try:
        return float(str(value).split(";")[0].split(" ")[0])
    except ValueError:
        return NAN


def _log(count) -> float:
    return math.log10(max(count, 10)) if count else NAN


def _density(band) -> float:
    return NAN if band is None else DENSITY.get(band, 3)


def _is_number(value) -> bool:
    return isinstance(value, int | float)


def with_local_records(unit: dict) -> dict:
    """The group with a missing count or speed filled from its raters' local records."""
    count = speed = None
    for record in unit.get("agency_records") or []:
        per_day = record.get("count_per_day")
        if per_day:
            newest = record.get("newest")
            middle = per_day.get("middle") if isinstance(per_day, dict) else per_day
            value = newest if _is_number(newest) else middle
            if _is_number(value):
                if record.get("one_direction") and not unit.get("oneway"):
                    value *= 2
                count = max(count or 0, value)
        if _is_number(record.get("speed_mph")):
            speed = max(speed or 0, record["speed_mph"])
    filled = dict(unit)
    if count and not unit.get("aadt"):
        filled["aadt"] = count
    if speed and not unit.get("speed_mph"):
        filled["speed_mph"] = speed
    return filled


def from_map(group: dict) -> dict:
    """A line of the map's own lists (`manage.py rating_export`) as a rating run's street."""
    known, tags = group["facts"], group["tags"]
    counts = group.get("count_per_day") or {}
    posted = known.get("speed_source") not in (None, "legal default")
    source = (
        "default" if "lanes" in known.get("assumed", ()) else "osm" if "lanes" in tags else "agency"
    )
    lane = known.get("bike_facility") in ("lane", "protected")
    # As the rating runs group them: a minor street known to be quiet, or not counted, is one of
    # many alike (F), its name left out; the others are streets of their own (D).
    alike = (
        tags.get("highway") in ("residential", "living_street", "unclassified", "road")
        and (counts.get("median") or 0) < 400
        and not (posted and known.get("speed_mph"))
        and not lane
    )
    name = None if alike else tags.get("name")
    unit = {
        "id": ("D" if name else "F") + group["group"],
        "kind": FROM_MAP,
        "name": name,
        "highway": tags.get("highway"),
        "town_or_country": "town" if known.get("town") else "country",
        "speed_mph": known.get("speed_mph") if posted else None,
        "legal_default_mph": None if posted else known.get("default_speed_mph"),
        "through_lanes_each_way": known.get("lanes"),
        "lanes_each_way_source": source if "lanes" in known else None,
        "oneway": known.get("oneway") or None,
        "aadt": counts.get("median"),
        "aadt_year": known.get("count_year"),
        "count_warning": known.get("count_check"),
        "traffic_estimate": group.get("count_estimate"),
        "painted_or_protected_lane": known.get("bike_facility"),
        "unpaved": known.get("unpaved"),
        "homes_per_sq_mi": _band(group.get("homes_per_sq_mi")),
        "jobs_per_sq_mi": _band(group.get("jobs_per_sq_mi")),
        "miles": group["miles"],
        "longest_way_mi": group.get("longest_way_mi"),
        "ways": group["ways"],
        "near": f"{group['lat']:.3f},{group['lon']:.3f}",
        "osm_tags": {k: v for k, v in tags.items() if k not in ("name", "highway")},
        "level": group.get("level"),
    }
    return {k: v for k, v in unit.items() if v is not None}


def _band(density: float | None) -> str | None:
    if density is None:
        return None
    return next((b for top, b in BANDS if density < top), "8k+")


# How far, in degrees north plus east (some 8 miles), a road's other stretches are looked for: the
# raters' own reach in round 1, our default.
NEXT = 0.12


def add_other_stretches(units: list[dict]) -> None:
    """Gives each named road `other_stretches`: what its other groups near it say.

    A short stretch often has no count or speed of its own. Give this every group of the area,
    those the model can't read or that no rater rated included.
    """
    roads = defaultdict(list)
    for unit in units:
        if unit["id"][0] == "D" and unit.get("name") and unit.get("near"):
            lat, lon = map(float, unit["near"].split(","))
            roads[unit["name"], unit.get("state")].append((lat, lon, unit))
    for stretches in roads.values():
        for lat, lon, unit in stretches:
            others = [
                other
                for y, x, other in stretches
                if other is not unit and abs(y - lat) + abs(x - lon) < NEXT
            ]
            if others:
                unit["other_stretches"] = what_they_say(others)
                # The map splits a road's groups by level too, so there their number would tell.
                if unit.get("kind") != FROM_MAP:
                    unit["other_stretches"]["groups"] = len(others)


def what_they_say(others: list[dict]) -> dict:
    speeds = sorted(o["speed_mph"] for o in others if o.get("speed_mph"))
    lanes = [o["through_lanes_each_way"] for o in others if o.get("through_lanes_each_way")]
    return {
        "aadt": _middle_count(others),
        "speed_mph": speeds[len(speeds) // 2] if speeds else None,
        "lanes": max(lanes, default=None),
    }


def _traffic(unit: dict) -> int | None:
    """The street's own count, else the state's figure, unless marked as an area's average."""
    estimate = unit.get("traffic_estimate")
    if unit.get("aadt") or not isinstance(estimate, dict) or estimate.get("source") != "hpms":
        return unit.get("aadt")
    marks = ("average", "area_average", "maybe_one_figure_for_many_roads")  # the map's, the raters'
    return None if any(map(estimate.get, marks)) else estimate.get("aadt")


def _middle_count(units: list[dict]) -> int | None:
    """The count half the counted miles are at or below."""
    counts = sorted((c, u["miles"]) for u in units if (c := _traffic(u)))
    half, miles = sum(m for _, m in counts) / 2, 0.0
    for count, length in counts:
        miles += length
        if miles >= half:
            return count
    return None


def _others(unit: dict) -> list[float]:
    others = unit.get("other_stretches") or {}
    own, count = _traffic(unit), others.get("aadt")
    return [
        _log(count),
        _log(own) - _log(count) if own else NAN,
        _number(others.get("speed_mph")),
        _number(others.get("lanes")),
        _number(others.get("groups")),
    ]


def _curb_to_curb(unit: dict) -> tuple[float, float, float]:
    """The raters' local records on feet between curbs, sides with parking and the bike lane."""
    wide = parking = listed = NAN
    for record in unit.get("agency_records") or []:
        width = record.get("middle_width_ft") or record.get("width_ft")
        if width:
            wide = sum(width) / len(width) if isinstance(width, list) else _number(width)
        sides = record.get("sides_with_parking")
        if isinstance(sides, dict):
            sides = max(sides, key=sides.get)
        if sides is not None:
            parking = _number(sides)
        if "bike_lane" in record:
            kinds = record["bike_lane"]
            words = max(kinds, key=kinds.get) if isinstance(kinds, dict) else kinds
            listed = 3 if "protected" in words else 2 if words.startswith("painted") else 1
    return wide, parking, listed


def street(unit: dict) -> list[float]:
    others = _others(unit)
    unit = with_local_records(unit)
    tags = unit.get("osm_tags") or {}
    tag_text = str(tags)
    highway = unit["highway"]
    count = unit.get("aadt") or (unit.get("counts_in_group") or {}).get("median_aadt")
    estimate = unit.get("traffic_estimate")
    estimate = estimate if isinstance(estimate, dict) else {}
    speed = _number(unit.get("speed_mph"))
    legal = _number(unit.get("legal_default_mph"))
    known = speed == speed
    other_speeds = [
        s["speed_mph"]
        for s in unit.get("speeds_differ") or []
        if isinstance(s, dict) and _is_number(s.get("speed_mph"))
    ]
    shoulder = NAN
    wide, parking, listed = _curb_to_curb(unit)
    for record in unit.get("agency_records") or []:
        if "shoulder_ft" in record:
            width = record["shoulder_ft"]
            shoulder = width[0] if isinstance(width, list) else _number(width)
    if shoulder != shoulder:
        tagged = tags.get("shoulder") or tags.get("shoulder:right")
        shoulder = 0 if tagged == "no" else 5 if tagged else NAN
    ref = str(tags.get("ref") or "")
    lane = unit.get("painted_or_protected_lane")
    lanes_from = unit.get("lanes_each_way_source")
    return [
        ROAD_CLASS.get(highway.replace("_link", ""), 1),
        "_link" in highway,
        unit["town_or_country"] == "town",
        speed,
        legal,
        speed if known else legal,
        known,
        _number(unit.get("through_lanes_each_way")),
        lanes_from == "osm",
        lanes_from not in (None, "osm", "default"),
        bool(unit.get("oneway")),
        _log(count),
        _number(str(unit.get("aadt_year") or "")[-4:]),
        bool(unit.get("count_warning")),
        _log(estimate.get("aadt")),
        _log(estimate.get("low")),
        _log(estimate.get("high")),
        lane == "lane",
        lane == "protected",
        "buffer" in tag_text,
        shoulder,
        bool(unit.get("unpaved")),
        _density(unit.get("homes_per_sq_mi")),
        _density(unit.get("jobs_per_sq_mi")),
        unit["miles"],
        unit["ways"],
        unit.get("longest_way_mi") or unit["miles"],
        unit["id"][0] == "F",
        "quiet" in unit["kind"],
        _number(tags.get("lanes")),
        "turn:lanes" in tag_text,
        {"yes": 1, "no": 0}.get(tags.get("lane_markings"), NAN),
        "parking" in tag_text,
        "sidewalk" in tags and tags["sidewalk"] not in ("no", "none"),
        bool(ref),
        ref.startswith("US"),
        "bridge" in tags,
        tags.get("junction") is not None,
        tags.get("access") in ("private", "permit", "destination"),
        {"no": 0, "yes": 1, "designated": 2}.get(tags.get("bicycle"), NAN),
        "dual_carriageway" in tags,
        min(other_speeds) if other_speeds else NAN,
        max(other_speeds) if other_speeds else NAN,
        "name" in unit,
        _number(tags.get("width")),
        *others,
        _log(_traffic(unit) or count),
        {"roads": 0, "census": 0, "hpms": 1}.get(estimate.get("source"), NAN),
        wide,
        parking,
        listed,
    ]


# --- Side paths and protected lanes drawn apart from their street ---


def side_path_from_map(way: int, tags: dict, near: str, miles: float, town: bool, street: dict):
    """One piece of side path as a rating run's group of them. `street`: the facts of the street
    it runs beside, as a run's `beside_street_facts` names them."""
    return {
        "id": f"A{way}",
        "kind": FROM_MAP,
        "near": near,
        "miles": miles,
        "ways": 1,
        "way_kinds": {tags.get("highway"): 1},
        "tags": {key: {value: miles} for key, value in tags.items()},
        "town_or_country": "town" if town else "country",
        "beside_street_facts": [{k: v for k, v in street.items() if v is not None}],
    }


def is_side_path(unit: dict) -> bool:
    """A cycleway, a path or a walk signed for bikes; not a sidewalk or crosswalk bikes may merely
    use, which the map prices by rules of its own (`routemaker.sidewalks`), nor steps."""
    kinds, tags = unit.get("way_kinds") or {}, unit.get("tags") or {}
    half = unit.get("miles", 0) / 2
    main = max(kinds, key=kinds.get, default="steps")
    walk = tags.get("footway") or {}
    sidewalk = walk.get("sidewalk", 0) >= half > 0
    crossing = main != "cycleway" and walk.get("crossing", 0) >= half > 0
    signed = (tags.get("bicycle") or {}).get("designated", 0) >= half
    return main != "steps" and (signed or not (sidewalk or crossing))


def side_path(unit: dict) -> list[float]:
    miles = unit.get("miles") or 0.01
    kinds, tags = unit.get("way_kinds") or {}, unit.get("tags") or {}
    ways = sum(kinds.values()) or 1
    street = (unit.get("beside_street_facts") or [{}])[0]

    def share(key: str, *values: str) -> float:
        return sum((tags.get(key) or {}).get(value, 0) for value in values) / miles

    widths = tags.get("width")
    count = (
        street.get("aadt")
        or (street.get("counts_in_group") or {}).get("median_aadt")
        or (street.get("traffic_estimate") or {}).get("aadt")
    )
    return [
        math.log1p(miles),
        ways,
        kinds.get("cycleway", 0) / ways,
        kinds.get("footway", 0) / ways,
        kinds.get("path", 0) / ways,
        share("footway", "sidewalk"),
        share("footway", "crossing", "traffic_island"),
        share("bicycle", "designated"),
        share("bicycle", "yes", "permissive"),
        share("foot", "no"),
        share("segregated", "yes"),
        share("segregated", "no"),
        share("surface", "asphalt"),
        share("surface", "concrete", "paving_stones"),
        share("oneway", "yes"),
        _number(max(widths, key=widths.get).replace("'", " ")) if widths else NAN,
        unit.get("town_or_country") == "town",
        ROAD_CLASS.get((street.get("highway") or "").removesuffix("_link"), NAN),
        _number(street.get("speed_mph") or street.get("legal_default_mph")),
        _number(street.get("through_lanes_each_way")),
        _log(count),
        bool(street.get("oneway")),
    ]


LEG_CLASS = {
    "trunk": 5,
    "primary": 4,
    "link": 3.5,
    "secondary": 3,
    "tertiary": 2,
    "minor": 1,
    "path": 0,
}
PATHS = ("footway", "path", "cycleway", "pedestrian", "steps", "bridleway", "track")
MINOR = ("residential", "unclassified", "living_street", "service", "road")
FLAGS = (
    "roundabout",
    "five_plus_legs",
    "slip_or_link_leg",
    "ramp_meets_surface",
    "divided_crosses_divided",
    "major_road",
    "complex",
)
ROAD_FACTS = 17


def _group(highway: str | None) -> str:
    highway = highway or ""
    if highway.endswith("_link"):
        return "link"
    if highway in ("motorway", "trunk"):
        return "trunk"
    if highway in PATHS:
        return "path"
    if highway in MINOR:
        return "minor"
    return highway


def _lanes(arm: dict):
    lanes = arm.get("through_lanes_each_way")
    return arm.get("lanes") if lanes is None else lanes


def _legs(item: dict) -> dict[str, list[tuple[dict, dict]]]:
    legs: dict[str, list[tuple[dict, dict]]] = {}
    for leg in item["legs"]:
        for arm in leg["arms"]:
            legs.setdefault(leg["leg"], []).append((leg, arm))
    return legs


def _roads(legs: dict) -> list[str]:
    """The legs with a road for cars, busiest first."""

    def rank(arm: dict) -> tuple:
        facts = (arm.get("level"), arm.get("aadt"), _lanes(arm), arm.get("speed_mph"))
        return tuple(f or 0 for f in facts)

    cars = [k for k, arms in legs.items() if any(_group(a.get("class")) != "path" for _, a in arms)]
    return sorted(cars, key=lambda k: max(rank(a) for _, a in legs[k]), reverse=True)


def names_crossed_road(item: dict) -> bool:
    """Whether the record names any road for cars. Without one, what is crossed is unknown."""
    return bool(_roads(_legs(item)))


def _road(arms: list[tuple[dict, dict]] | None) -> list[float]:
    if arms is None:
        return [NAN] * ROAD_FACTS
    only = [a for _, a in arms]

    def most(values) -> float:
        return max((v for v in values if v is not None), default=NAN)

    count = most(a.get("aadt") for a in only)
    guesses = [a.get("aadt_estimate") for a in only]
    guess = max((g["aadt"] for g in guesses if isinstance(g, dict) and g.get("aadt")), default=NAN)
    turns = " ".join(str(a.get("turn_lanes") or "") for a in only)
    facilities = [a.get("facility") or "none" for a in only]
    return [
        most(a.get("level") for a in only),
        most(_lanes(a) for a in only),
        most(a.get("speed_mph") for a in only),
        math.log10(max(count, 10)) if count == count else NAN,
        math.log10(guess) if guess == guess else NAN,
        max(LEG_CLASS.get(_group(a.get("class")), 1) for a in only),
        any("_link" in (a.get("class") or "") for a in only),
        any(a.get("oneway") for a in only),
        any(leg.get("divided") for leg, _ in arms),
        len(only),
        "lane" in facilities,
        any(f not in ("none", "lane") for f in facilities),
        turns.count("left"),
        "left|left" in turns,
        any(a.get("speed_source") == "posted" for a in only),
        any(a.get("open_to_bikes") is False for a in only),
        any(a.get("class") == "service" for a in only),
    ]


def _sides(legs: dict, main: str | None) -> list[float]:
    """Where the other arms leave the busiest road: right, left, along it, how straight a way
    across, in, out."""
    if main is None:
        return [NAN] * 6
    along = [a for _, a in legs[main]]
    out = [a for a in along if a.get("direction") == "out"]
    heading = (out or along)[0].get("bearing") or 0
    if not out and along[0].get("direction") == "in":
        heading = (heading + 180) % 360
    others = [a for k, arms in legs.items() if k != main for _, a in arms]
    turns = [((a.get("bearing") or 0) - heading) % 360 for a in others]
    straight = 0
    if any(x != y for x in turns for y in turns):
        straight = 180 - min(abs(((x - y) % 360) - 180) for x in turns for y in turns)
    return [
        sum(20 < t < 160 for t in turns),
        sum(200 < t < 340 for t in turns),
        sum(t <= 20 or t >= 340 or 160 <= t <= 200 for t in turns),
        straight,
        sum(a.get("direction") == "in" for a in others),
        sum(a.get("direction") == "out" for a in others),
    ]


def _control(control: dict, text: str) -> int:
    if control.get("traffic_signals") or "traffic_signals" in text:
        return 4
    if "'stop': 'all'" in text or "all_way" in text:
        return 3
    if "'stop'" in text:
        return 2
    return 1 if "give_way" in text else 0


def _approaches(arms: list[dict]) -> list[bool]:
    """Whether a stop sign, a signal or a give-way sign faces traffic on any of these roads."""
    tags = [a.get("approach_tags") or {} for a in arms]
    signs = {t.get("highway") for t in tags}
    signal = "traffic_signals" in signs or any(t.get("crossing") == "traffic_signals" for t in tags)
    return ["stop" in signs, signal, "give_way" in signs]


def _lanes_crossed(arms: list[tuple[dict, dict]]) -> float:
    """The lanes of the busiest road, both ways; a lane each way where none is recorded."""
    only = [a for _, a in arms]
    wide = max((_lanes(a) or 1) * (1 if a.get("oneway") else 2) for a in only)
    if (
        all(a.get("oneway") for a in only)
        and len({a.get("direction") for a in only}) > 1
        and any(leg.get("divided") for leg, _ in arms)
    ):
        wide = 2 * max(_lanes(a) or 1 for a in only)
    return wide


SHAPES = 20


def _crossing(legs: dict, main: str | None) -> list[float]:
    """Who must stop, how much there is to cross, and what the quieter roads are."""
    if main is None:
        return [NAN] * SHAPES
    along = [a for _, a in legs[main]]
    side = [a for k, arms in legs.items() if k != main for _, a in arms]
    cars = [a for a in side if _group(a.get("class")) != "path"]
    crossings = [a.get("approach_tags") or {} for a in along + side]
    lanes = _lanes_crossed(legs[main])
    count = max((a.get("aadt") or 0 for a in along), default=0)
    levels = [a.get("level") or 0 for a in cars]
    services = {a.get("service") for a in cars}
    return [
        lanes,
        count / lanes / 1000 if count else NAN,
        _log(max((a.get("aadt") or 0 for a in cars), default=0)),
        *_approaches(along),
        *_approaches(cars),
        any(t.get("crossing:island") == "yes" for t in crossings),
        any(t.get("crossing") == "uncontrolled" for t in crossings),
        any(
            t.get("crossing:markings") == "no" or t.get("crossing") == "unmarked" for t in crossings
        ),
        any(t.get("crossing:signals") == "yes" for t in crossings),
        len({_group(a.get("class")) for a in cars}),
        sum(level >= 3 for level in levels),
        sum(level <= 1.5 for level in levels),
        bool(services & {"driveway", "parking_aisle"}),
        "alley" in services,
        bool(cars) and all(a.get("class") == "service" for a in cars),
        max((a.get("level") or 0 for a in along), default=0) - max(levels, default=0),
    ]


def _unlit(node):
    """A node's tags without the signal on one that only flashes: it stops no one."""
    if not isinstance(node, dict) or node.get("traffic_signals") != "blinker":
        return node
    return {k: v for k, v in node.items() if "traffic_signals" not in (k, v)}


def junction(item: dict) -> list[float]:
    legs = _legs(item)
    roads = _roads(legs)
    main = roads[0] if roads else None
    second = roads[1] if len(roads) > 1 else None
    arms = [a for legs_arms in legs.values() for _, a in legs_arms]
    paths = [a for a in arms if _group(a.get("class")) == "path"]
    control = item.get("control") or {}
    tags = control.get("node_tags")
    each = tags.values() if isinstance(tags, dict) else [tags]
    each = [_unlit(node) for node in each]
    text = json.dumps(sorted(map(str, each))) if tags else ""
    bearings = [a.get("bearing") or 0 for a in arms]
    opposite = sum(any(abs(((x - y) % 360) - 180) <= 35 for y in bearings) for x in bearings)
    flags = item.get("flags") or {}
    wait = item.get("gap_wait_s")
    side = [a.get("level") or 0 for k, group in legs.items() if k != main for _, a in group]
    return [
        *_road(legs.get(main)),
        *_road(legs.get(second)),
        *_sides(legs, main),
        _control(control, text),
        "island" in text,
        "crossing" in text,
        bool(control.get("flashing_beacon_within_30m")),
        "traffic_signals" in text,
        "uncontrolled" in text,
        bool(control.get("trail_or_protected_lane_here")),
        min(len(arms), 6),
        opposite,
        len(paths),
        len(arms) - len(paths),
        len(roads),
        len(legs),
        any(a.get("crossing_way") for a in paths),
        sum(a.get("class") == "cycleway" for a in paths),
        sum(a.get("open_to_bikes") is False for a in arms),
        *(bool(flags.get(k)) for k in FLAGS),
        NAN if wait is None else wait,
        bool(item.get("blind_entry")),
        max(side or [0]),
        *_crossing(legs, main),
    ]
