"""Which junctions to rate first (`manage.py junction_priority`).

The owner, 2026-12-19: "Can we maybe make a prioritized list of junctions that should be rated
and then work from there?" Each exported junction (`core.junction_export`) gets a tier from its
legs' levels on the live map, the owner's tiers (he may revise them):

- **skip**: every leg a bicycle may ride is level 4 or more (the owner: "4+ against 4+ is unlikely
  to be ridden"; a calm path or street meeting it keeps it in), no car road meets there (paths,
  sidewalks and crosswalks joining: nothing to cross), or the junction is rated already
  (`JunctionRater` holds one of its nodes) and its facts have not moved since
  (`JunctionRatedFacts.changed` empty).
- **1**: a calm leg (level 2.5 or less, road or path) meets a busy one (a car road rated 3 or
  more), or a ramp or slip lane is there: where the formula is most often wrong and riders most
  often cross.
- **2**: any other junction with a leg at 3 or more.
- **3**: quiet junctions (every leg 2.5 or less), grouped by a signature of their traits as the
  first run grouped its quiet ones (`signature`): one representative a group is rated, and its
  rating is copied to the others at export.

Within a tier, the busiest road there first (its level, then its count). A junction whose legs
have no level on the live map counts as quiet.
"""

from __future__ import annotations

from collections.abc import Mapping

from routemaker import junction_items as ji

CALM = 2.5
BUSY = 3.0
SKIP_FROM = 4.0
TIERS = ("1", "2", "3", "skip")
COMPLEX_FLAGS = ("ramp_meets_surface", "slip_or_link_leg", "divided_crosses_divided")


def _legs(item: Mapping) -> list[tuple[bool, bool, float | None, int]]:
    """Each leg: (rideable, a car road, its hardest level, its largest count). A car road's
    level is its roads' alone: a sidewalk or crosswalk beside it (often rated 4) is not
    traffic, and counting it put some 39,700 driveway-meets-sidewalk junctions in tier 1 (the
    2026-12-20 list)."""
    out = []
    for leg in item.get("legs") or []:
        arms = leg.get("arms") or []
        roads = [a for a in arms if a.get("class") in ji.ROAD_CLASSES]
        levels = [a["level"] for a in (roads or arms) if a.get("level") is not None]
        counts = [a.get("aadt") or 0 for a in arms]
        out.append(
            (
                any(a.get("open_to_bikes", True) for a in arms),
                bool(roads),
                max(levels) if levels else None,
                max(counts, default=0),
            )
        )
    return out


def busiest(item: Mapping) -> tuple[float, int]:
    """The busiest road there: (its level, its count)."""
    roads = [(level or 0.0, count) for _, car, level, count in _legs(item) if car]
    return max(roads, default=(0.0, 0))


def complex_kind(item: Mapping) -> bool:
    """A ramp, a slip lane or divided crossing divided: rated by Opus first (the pilot)."""
    flags = item.get("flags") or {}
    return any(flags.get(f) for f in COMPLEX_FLAGS)


def tier_of(item: Mapping) -> tuple[str, str]:
    """(tier, the reason in words), from the item's facts alone."""
    legs = _legs(item)
    if not any(car for _, car, _, _ in legs):
        return "skip", "no car road: paths or sidewalks join"
    ridden = [level for rideable, _, level, _ in legs if rideable]
    if ridden and all(level is not None and level >= SKIP_FROM for level in ridden):
        return "skip", "every rideable leg is level 4 or more"
    flags = item.get("flags") or {}
    if flags.get("ramp_meets_surface") or flags.get("slip_or_link_leg"):
        return "1", "a ramp or slip lane"
    busy = any(car and level is not None and level >= BUSY for _, car, level, _ in legs)
    calm = any(level is not None and level <= CALM for rideable, _, level, _ in legs if rideable)
    if busy and calm:
        return "1", "a calm leg meets a busy one"
    if busy:
        return "2", "a busy leg"
    return "3", "quiet"


def _speed_band(speed: int | None) -> str:
    if speed is None:
        return "?"
    for top in (25, 30, 35):
        if speed <= top:
            return f"<={top}"
    return ">35"


# Our default: a quiet group's junctions share a band of the busiest road's cars a day. Without
# it, 10% of 600 members rated on their own were a level or more from their group (2026-12-22).
COUNT_BANDS = (1_000, 3_000, 6_000, 10_000, 15_000)


def _count_band(count: int | None) -> str:
    if not count:
        return "count?"
    for top in COUNT_BANDS:
        if count < top:
            return f"count<{top}"
    return f"count>={COUNT_BANDS[-1]}"


def signature(item: Mapping) -> str:
    """The traits a quiet junction's rating rests on: its control, how many car legs, each
    road leg's class, the hardest level, the most lanes each way, the fastest speed band,
    the band of the busiest road's traffic count, whether a road is one-way or divided, and
    whether a path meets it. Two quiet junctions alike in all of these get one rating (the first
    run's quiet groups, F2 of the token trial, which had no count band)."""
    classes, lanes, speeds, counts = [], [0], [], []
    oneway, divided, path = False, False, False
    level = 0.0
    for leg in item.get("legs") or []:
        arms = leg.get("arms") or []
        roads = [a for a in arms if a.get("class") in ji.ROAD_CLASSES]
        if not roads:
            path = path or any(a.get("open_to_bikes", True) for a in arms)
            continue
        classes.append(roads[0]["class"])
        lanes += [a.get("through_lanes_each_way") or 0 for a in roads]
        speeds += [a["speed_mph"] for a in roads if a.get("speed_mph") is not None]
        counts += [a["aadt"] for a in roads if a.get("aadt")]
        level = max([level] + [a["level"] for a in roads if a.get("level") is not None])
        oneway = oneway or any(a.get("oneway") for a in roads)
        divided = divided or bool(leg.get("divided"))
    return "|".join(
        [
            ji.control_tagged(item),
            f"legs{min(len(classes), 5)}",
            "+".join(sorted(classes)),
            f"L{level:g}",
            f"lanes{max(lanes)}",
            _speed_band(max(speeds) if speeds else None),
            _count_band(max(counts, default=0)),
            "oneway" if oneway else "twoway",
            "divided" if divided else "",
            "path" if path else "",
        ]
    )


def sort_key(item: Mapping) -> tuple:
    level, count = busiest(item)
    return (-level, -count, item.get("id", ""))
