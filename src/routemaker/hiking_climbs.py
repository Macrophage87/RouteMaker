"""Which climbs are hiking trails, not rides, and so are left off the Climbs layer.

The owner, 2027-01-02, asked for hiking trails to come off the climbs list ("yes", to "hiking
trails taken off the list"): two of the White Mountains' Category 1 climbs were the Moat Mountain
trails, and Equinox Mountain's Summit Trail was drawn as a paved path. Their tags do not close
them: the Forest Service allows bicycles on its trails (`bicycle=yes`), and a plain
`highway=path` is open by default. Being allowed is not being ridden, so a steep trail needs a
sign that bikes ride it.

A climb is a hiking trail when it averages `STEEP_PCT` or more and most of it is on trails with
no such sign (`unridden`). The signs: built or signed for bikes (`highway=cycleway`,
`bicycle=designated`), on a bicycle or mountain-bike route, rated for mountain bikes up to 3 on
both scales, or a paved or gravel surface. Nor is a trail open to motorcycles or ATVs a hiking
trail, and a road or a track never is one.

10% is our default, unmeasured. It is the average grade trail builders commonly quote from IMBA
as the most a lasting trail should have. On the file of 2027-01-02 a floor of 12% would have kept
the Moat Mountain and Attitash Trail (11.9%), and 8% would have dropped 790 more climbs.

This decides the Climbs layer and Mountain Goat's search for climbs, which read one file. No
trail is closed by it: the routers' access is untouched.
"""

from __future__ import annotations

from collections.abc import Mapping

from . import trailaccess

STEEP_PCT = 10.0
# The hardest mountain-bike rating that still says riders climb it: 4 and up is mapped on trails
# like Moat Mountain's ledges.
RIDDEN_MAX_SCALE = 3
MOTOR_KEYS = ("motorcycle", "atv", "ohv")
TRAIL_HIGHWAYS = ("path", "footway", "bridleway")


def unridden(
    tags: Mapping[str, str], routes: trailaccess.WayRoutes = trailaccess.NO_ROUTES
) -> bool:
    """Whether a way is a trail with no sign that bikes ride it (see the module)."""
    tags = dict(tags)
    if tags.get("highway") not in TRAIL_HIGHWAYS or trailaccess.kept_by_class(tags):
        return False
    if tags.get("bicycle") == "designated" or routes.bicycle_route or routes.mtb:
        return False
    if any(tags.get(key) in trailaccess.OPEN_USE for key in MOTOR_KEYS):
        return False
    if trailaccess.hard_or_loose(tags):
        return False
    scale = trailaccess.mtb_scale(tags)
    return scale is None or scale > RIDDEN_MAX_SCALE


def is_hike(grade_pct: float, unridden_share: float) -> bool:
    """Whether a climb is a hiking trail: steep, and mostly on trails with no sign of bikes."""
    return grade_pct >= STEEP_PCT and unridden_share > 0.5
