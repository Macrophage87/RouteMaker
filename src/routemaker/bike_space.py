"""What a road has for bikes beyond its facility class, for the road card's Bike lane line only.

`segment.facility` (`routemaker.facility`) keeps the four classes routing prices, so a road with a
lane on one side, sharrows or a shoulder is `none` there, and so is a road no source describes. The
owner, 2026-12-26: "bike infrastructure needs to be a headline fact". This keeps those apart, as a
short code in `segment.bike_space`; null where the tags say nothing. Never read by the classifier
or the graph.
"""

from __future__ import annotations

from collections.abc import Mapping

from .classes import MOTOR_ONLY_HIGHWAY, TRAIL_CLASS_HIGHWAY
from .facility import Facility, _road_facility, declares_separate
from .stress import RIDEABLE_SHOULDER_M, lane_is_buffered
from .tags import (
    SIDES,
    cycleway_sides,
    cycleway_values,
    has_shoulder,
    is_oneway,
    shoulder_width_m,
)

BUFFERED = "buffered"
LANE_ONE_SIDE = "lane_one_side"
PROTECTED_ONE_SIDE = "protected_one_side"
ONE_SIDE_AND_SEPARATE = "one_side_and_separate"
SEPARATE = "separate"
BUS = "bus"
SHARROWS = "sharrows"
SHOULDER = "shoulder"
NONE = "none"
CODES = (
    BUFFERED,
    LANE_ONE_SIDE,
    PROTECTED_ONE_SIDE,
    ONE_SIDE_AND_SEPARATE,
    SEPARATE,
    BUS,
    SHARROWS,
    SHOULDER,
    NONE,
)

_BUS_VALUES = frozenset({"share_busway", "opposite_share_busway"})
_NONE_VALUES = frozenset({"no", "none"})


def bike_space(tags: Mapping[str, str]) -> str | None:
    """The code for a road's tags as the classifier read them (an agency's record written in);
    None on a path, on a painted or protected road with nothing to add, and where nothing is
    said."""
    highway = tags.get("highway")
    if highway is None or highway in TRAIL_CLASS_HIGHWAY or highway in MOTOR_ONLY_HIGHWAY:
        return None
    tags = dict(tags)
    both = _road_facility(tags, min)
    if both is Facility.LANE:
        return BUFFERED if lane_is_buffered(tags, cycleway_values(tags)) else None
    if both is not Facility.NONE:
        return None
    separate = declares_separate(tags)
    if not is_oneway(tags):
        # A one-way's lane against its traffic is `facility_shown`'s.
        best = _road_facility(tags, max)
        if best is not Facility.NONE and separate:
            return ONE_SIDE_AND_SEPARATE
        if best is not Facility.NONE:
            return LANE_ONE_SIDE if best is Facility.LANE else PROTECTED_ONE_SIDE
    if separate:
        return SEPARATE
    values = [cycleway_sides(tags)[side].value for side in SIDES]
    if _BUS_VALUES & set(values):
        return BUS
    if "shared_lane" in values:
        return SHARROWS
    width = shoulder_width_m(tags)
    if has_shoulder(tags) and (width is None or width >= RIDEABLE_SHOULDER_M):
        return SHOULDER
    if all(value in _NONE_VALUES for value in values):
        return NONE
    return None
