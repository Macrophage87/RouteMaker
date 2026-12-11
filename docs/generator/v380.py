"""v0.38.0 (round 6 residuals, the r5 panel of 2026-12-11), the direct guard and its neighbours:
below the top of the slider a first route more than a mile past the most direct one is weighed,
not only one past 1.5 times it (`routing._direct_guard`'s `from_floor`); a ride that holds LTS 4
weighs it at its own weight there (`routing._held_lts4_credit_m`); Tandem weighs a long sidewalk
as Avoid (the owner's call, `presets.EXPOSURE_TANDEM`); a way round rough path is also taken by
the worth rule (`fit_round.worth_round`)."""

import common

FIXES = {
    "ride-types": [
        ("""so a long way round with no dirt or trail is held like any other.""",
         """so a long way round with no dirt or trail is held like any other. Below the top of the slider a route more
than a mile longer than the most direct one is weighed the same way even within 1.5 times it, so a few yards either
side of that line no longer decide the route. On Tandem, Cargo Bike with passengers and Novice and Nervous each
mile of LTS 4 or Avoid a longer route avoids counts as those ride types count it when choosing a route (as 8 miles
of LTS 3), not as 2, so a shorter route is not kept for a long run beside fast traffic.""", 1),
        ("""[400 m] or more of it, the route is planned once more without it and the better kept.""",
         """[400 m] or more of it, the route is planned once more without it and the better kept. The way round is also
kept where it avoids as much busy road and rough path as it adds in miles, a very high stress junction counted once
at the weight the longer-route comparison gives it.""", 1),
    ],
    "stress": [
        ("""Fast, Group Ride and any ride planned faster than
    15 mph [24 km/h] weigh a stretch of sidewalk""",
         """Fast, Group Ride, Tandem and any ride planned faster than
    15 mph [24 km/h] weigh a stretch of sidewalk""", 1),
    ],
}


def apply(name: str, html: str) -> str:
    if common.RELEASE < (0, 38, 0):
        return html
    for old, new, n in FIXES.get(name, []):
        assert html.count(old) == n, (name, old[:60], html.count(old))
        html = html.replace(old, new)
    return html
