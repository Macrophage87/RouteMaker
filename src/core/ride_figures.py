"""What each setting of a ride type costs, for the graphs behind the (i)s on Plan's ride type
card (Stephen, 2026-12-31: "Basically, we need to explain how we got these values", and "Make
sure these update as logic updates").

Every figure comes from the constants and functions a plan is priced with, at the settings the
rider has, so a changed price changes the graph with no edit here. Only Valhalla's own surface
prices are restated (`SURFACE_SPEED`, `SURFACE_FACTOR`). They are for a typical road, not a
route: the router's real cost also reads each road's speed limit and lanes."""

from __future__ import annotations

from routemaker import calm, hill_cost, intersections, junction_delay

from . import presets, refine, routing

METRES_PER_MILE = 1609.344
# The levels along the traffic graph: LTS 1 to 4.5 by half steps, then Avoid.
LEVELS = (1.0, 1.5, 2.0, 2.5, 3.0, 3.5, 4.0, 4.5, 5.0)
# The hills graph: 0 to 12%, each held for half a mile.
GRADES_PCT = tuple(range(13))
CLIMB_M = METRES_PER_MILE / 2

# Valhalla 3.9.1's bicycle costing (sif/bicyclecost.cc): the share of its pace each bicycle
# type keeps by surface class (`kRoadSurfaceSpeedFactors` and its siblings), the class from
# which `avoid_bad_surfaces` charges it, and what it charges from there up (`kSurfaceFactors`).
COMPACTED, DIRT, GRAVEL, PATH = 3, 4, 5, 6
SURFACE_SPEED = {
    "Road": (1.0, 1.0, 0.9, 0.6, 0.5, 0.3, 0.2),
    "Hybrid": (1.0, 1.0, 1.0, 0.8, 0.6, 0.4, 0.25),
    "Cross": (1.0, 1.0, 1.0, 0.8, 0.7, 0.5, 0.4),
    "Mountain": (1.0, 1.0, 1.0, 1.0, 0.9, 0.75, 0.55),
}
WORST_SURFACE = {"Road": COMPACTED, "Hybrid": DIRT, "Cross": GRAVEL, "Mountain": PATH}
SURFACE_FACTOR = (1.0, 2.5, 4.5, 7.0)


def _pricing(
    exposure: presets.Exposure, stress: int, options: dict, no_trail: bool
) -> calm.Pricing:
    return calm.Pricing(
        use_roads=options["use_roads"],
        rate=presets.calm_rate_for(stress),
        weights=(exposure.lts3, exposure.lts4, exposure.avoid),
        maxcalm=presets.maxcalm_for(stress),
        no_trail=no_trail,
        quiet_cost_s=refine.quiet_cost_per_m({"bicycle": options}),
        junction_weight=refine.intersection_weight(stress),
        lts45_extra=not exposure.lts4_as_avoid,
    )


def road_miles(level: float, exposure: presets.Exposure, pricing: calm.Pricing) -> float:
    """The calm miles a mile of road at `level` counts as, LTS 2's tiebreak included."""
    tier, half = presets.shifted_tier(str(int(level)), level % 1 > 0, exposure.shift)
    miles = calm.multiplier(int(tier), None, pricing, half=half)
    lts2_share = {("1", True): 0.5, ("2", False): 1.0, ("2", True): 0.5}.get((tier, half), 0.0)
    return miles + lts2_share * exposure.lts2 * (calm.multiplier(3, None, pricing) - 1.0)


def junction_miles(
    level: float, exposure: presets.Exposure, pricing: calm.Pricing, stress: int
) -> float:
    """The calm miles a junction rated `level` counts as: its own cost, and a very high stress
    (red) one's detour price (`refine.red_detour_s_for`), which the top of the slider counts
    where it is the larger (`refine.red_price_saved_m`)."""
    cost_ft = intersections.rater_cost_ft(level)
    marked = level >= intersections.RATER_MARK_FROM
    colour = intersections.severity_of(cost_ft) if marked else None
    metres = calm.junction_m(
        cost_ft, presets.shifted_severity(colour, exposure.shift), marked, pricing
    )
    if colour == intersections.RED:
        red_m = refine.red_detour_s_for(stress) * refine.QUIET_COST_FACTOR / pricing.quiet_cost_s
        metres = max(metres, red_m) if pricing.maxcalm else metres + red_m
    return metres / METRES_PER_MILE


def surface_miles(surface: int, options: dict, kmh: float) -> float:
    """The paved miles a mile of `surface` counts as on a quiet path."""
    bike = options["bicycle_type"]
    paved = 1.1 + 0.9 * options["use_roads"]
    charged = 0.0
    if surface >= WORST_SURFACE[bike]:
        charged = (
            options.get("avoid_bad_surfaces", 0.0) * SURFACE_FACTOR[surface - WORST_SURFACE[bike]]
        )
    # The router keeps whole km/h.
    pace = [int(kmh * share + 0.5) for share in SURFACE_SPEED[bike]]
    return (paved + charged) / paved * pace[0] / pace[surface]


def turn_s(load: float, sharp: float, kind: int, own_s: float, weight: float, ms: float) -> float:
    """What a turn counts as, seconds of riding (`refine.turn_m`), ridden up to at full pace."""
    lost = refine.turn_lost_s(kind, ms, ms)
    return own_s * load + weight * (refine.TURN_RANK_S * sharp + lost)


def figures(preset: str, dials: routing.Dials) -> dict:
    """Every graph's figures for a ride type at `dials`."""
    ride = presets.PRESETS[preset]
    stress = presets.stress_start(preset, dials.carrying) if dials.stress is None else dials.stress
    hills = ride.hills if dials.hills is None else dials.hills
    assist = bool(dials.assist) and ride.assist_speed_kmh is not None
    costing = routing.ride_costing(preset, stress, hills, assist, dials)
    options = costing["bicycle"]
    kmh = presets.planning_speed_kmh(costing)
    ms = kmh / 3.6
    no_trail = routing.ride_variant(preset, dials) == presets.Variant.NO_TRAIL.value
    exposure = presets.exposure_for(preset, dials.carrying)
    pricing = _pricing(exposure, stress, options, no_trail)

    lt1 = hill_cost.lt1_grade_for(hills)
    mass_kg = presets.system_weight_for(preset, dials.carrying, dials.system_weight_kg)
    watts = routing.assist_watts_for(preset, assist)
    flat_s = CLIMB_M / ms
    climbs = [
        hill_cost.window_cost_s(CLIMB_M, g / 100, mass_kg, ms, lt1, assist_w=watts)
        for g in GRADES_PCT
    ]

    own_s = max(refine.TURN_RANK_S, float(options.get("maneuver_penalty") or 0.0))
    sharp = presets.sharp_turn_weight_for(preset, dials.sharp_turn_weight)
    wait = presets.wait_weight_for(preset, dials.wait_weight)
    stop_s = junction_delay.STOP_DELAY_S + junction_delay.stop_speed_extra_s(kmh)
    city_s = junction_delay.CITY_RED_S[True][0]
    suburb_s = junction_delay.SUBURBAN_BIG_SIGNAL_S
    suburb_weight = min(
        wait * junction_delay.SUBURBAN_SIGNAL_WEIGHT,
        max(junction_delay.MAX_STACKED_WEIGHT, junction_delay.SUBURBAN_SIGNAL_WEIGHT),
    )
    # Road Bike's own map reads packed gravel as loose (lua/routemaker_remap.lua).
    gravel = GRAVEL if options["bicycle_type"] == "Road" else COMPACTED
    return {
        "mph": round(kmh / 1.609344, 1),
        "road": [round(road_miles(n, exposure, pricing), 2) for n in LEVELS],
        "junction": [round(junction_miles(n, exposure, pricing, stress), 2) for n in LEVELS],
        "avoid_entry": round(calm.avoid_entry_m(pricing) / METRES_PER_MILE, 2),
        "entry_from": 4.0 if exposure.lts4_as_avoid else 5.0,
        "junction_weight": round(pricing.junction_weight, 2),
        "red_minutes": round(refine.red_detour_s_for(stress) / 60),
        "climb_time": [round(1 + t / flat_s, 2) for t, _ in climbs],
        "climb": [round(1 + (t + p) / flat_s, 2) for t, p in climbs],
        "surface": [round(surface_miles(s, options, kmh), 2) for s in (0, gravel, DIRT, PATH)],
        "bike": options["bicycle_type"],
        "turn": [
            round(turn_s(load, extra, kind, own_s, sharp, ms))
            for load, extra, kind in (
                (1.0, 0.0, 10),
                (1.0 + refine.JOG_TURN_EXTRA, 0.0, 10),
                (1.0, refine.SHARP_TURN_EXTRA, 11),
                (1.0, refine.U_TURN_EXTRA, 12),
            )
        ],
        "wait_shown": [round(stop_s), round(city_s), round(suburb_s)],
        "wait": [round(stop_s * wait), round(city_s * wait), round(suburb_s * suburb_weight)],
    }
