/**
 * The planner's two sliders, its ride-time choice, and Cargo Bike's load.
 *
 * The API owns what each position does (src/core/presets.py); this is where
 * each slider starts on each ride type, what its ends and middle are called,
 * and how a position travels in the link. The starts are the API's own
 * (`Preset.stress`, `Preset.hills`, `CARGO_CARRYING_STRESS`), repeated here
 * so the sliders can sit at them before any route has come back; every
 * route's `dials` says what the API actually planned with.
 * tests/test_presets.py reads STARTS and holds it equal to the API's table.
 */
import type { LonLat } from "./geo.ts";
import { isTransit, onFoot, partsOf, runs, usesBikeshare, type PresetId, type RideId } from "./presets.ts";
import { DEFAULT_MTB_LEVEL, defaultMtbPreferred, fitMtbLevel, mtbLevelOf, mtbPreferredOf } from "./mtbMode.ts";
import { t } from "./i18n.ts";
import { offersStartTime } from "./startTime.ts";

export type When = "weekend" | "weekday_rush" | "weekday_offpeak" | "night";
export type Carrying = "cargo" | "people";
/** Bikeshare's bike (OWNER-DECISIONS 243): the operator's classic, or its e-bike. */
export type Bike = "classic" | "ebike";
/** Bikeshare e-bike's ending (OWNER-DECISIONS 244): at a dock, or at the destination outside one. */
export type Ending = "dock" | "outside_dock";

/** A trip's own dials, not the ride's: left out where the ride type and sliders are kept (account settings, own ride types). */
export const TRIP_DIALS: readonly (keyof Dials)[] = ["pickupStation", "dropoffStation", "avoidStations", "transitOption", "targetDistanceM", "systemWeightKg", "ridingSpeedKmh", "loop", "outAndBack", "party", "ending"];

export interface Dials {
  stress: number;
  hills: number;
  /** `null` is "when I'm planning": the setting of the moment, worked out by the API. */
  when: When | null;
  /** Cargo Bike only. */
  carrying: Carrying | null;
  /**
   * Cargo Bike (e-bike rules, a faster pace, the same hills start) and Own bike + transit (its bike legs as the E-bike
   * ride type's: 15 mph, its hills start): electric assist.
   */
  assist: boolean;
  /**
   * "Keep to roads, not trails" (OWNER-DECISIONS 463, 463b; 2026-09-26, "Every type,
   * roadways ok"): plan on roadways only, on any ride type, e-bike rides included (463a). Absent is off (trails allowed), except on
   * Mass Ride, which is always trails off (`trailsOffLocked`). It is about the ride,
   * so it stays when the ride type changes.
   */
  trailsOff?: boolean;
  /**
   * "Fewer turns", now a named option's choice or an older link's (`turnSeconds`) (the backlog's "fewer turns" item, 2026-11-12): set by choosing that named option among the routes
   * (lib/neighbours.ts rideDials), and since 2026-11-20 by Plan's own switch in the Ride settings popout (the owner:
   * "Have it pop out to all ride parameters"). In the link and a saved route.
   */
  fewerTurns?: boolean;
  /**
   * "Paved only" (lib/surface.ts; the owner, 2026-11-21: "a surface setting: paved only, gravel, easy MTB, and then
   * MTB2-4 as max"): gravel and dirt avoided wherever pavement runs near. Set by the Surface setting or the "All paved"
   * named option, on the ride types that offer it (`offersPaved`). In the link (paved=1) and a saved route; absent is off.
   */
  paved?: boolean;
  /**
   * "Avoid ferries" (the owner, 2027-01-02: "There should be an 'avoid ferries' check if it's a possibility"): no ferry
   * where there is any way by land. Shown in Plan only on a trip that has to do with one (FerryCheck.tsx). On a bike of
   * the rider's own (`offersAvoidFerries`). In the link (noferry=1) and a saved route; absent is off.
   */
  avoidFerries?: boolean;
  /**
   * "Waiting at lights and stops" (the owner, 2026-11-20: "being able to spend that time riding and not waiting at a
   * light is what matters"): how many seconds of riding a second stopped counts when routes are compared, above the
   * ride type's own (`ownWaitWeight`), up to WAIT_WEIGHT_MAX. Plan only; absent is the ride type's. In the link.
   */
  waitWeight?: number;
  /**
   * "Turns" (Stephen, 2027-01-01: "the turns slider should be for all turn tolerance"): the seconds of riding a turn
   * counts as, 0 to TURN_SECONDS_MAX; sharp turns, U-turns and braking move in step. It took the place of Fewer turns and
   * Sharp turns, which an older link, file or saved ride may still hold. Absent is the ride type's (`ownTurnSeconds`).
   */
  turnSeconds?: number;
  /**
   * "Sharp bends" (Stephen, 2027-01-01: "turning so sharply thst you can't go at speed"): how many seconds of riding each
   * second lost slowing for a tight bend counts as, up to BEND_WEIGHT_MAX in half steps. Absent is off, on every ride type.
   */
  bendWeight?: number;
  /**
   * An older link's "Sharp turns" (the owner, 2026-11-20: "I find sharp turns pretty fun, but I hate standing at lights"): how much a
   * sharp turn's or U-turn's extra and the time a turn loses braking from speed count when routes are compared, 0 to
   * SHARP_TURN_WEIGHT_MAX, below the ride type's own (`ownSharpTurnWeight`) too. Plan only; absent is the ride type's.
   * In the link.
   */
  sharpTurnWeight?: number;
  /**
   * "Easy MTB trails" (the owner, 2026-11-08), Default and Trailmaxxing only (`offersEasyMtb`): also ride the
   * mountain-bike trails rated 0 or 1, or unrated (grass and dirt), on the off-road graph as Gravel does, steering off
   * those rated 2 or harder (core/easy_mtb.py). Absent is off. In the link and a saved route; dropped on other ride types.
   */
  easyMtb?: boolean;
  /**
   * "ATV trails" (the owner, 2026-12-24: "Have a switch, by default off to add atv trails too"), Mountain Bike only
   * (`offersAtvTrails`): the trails shared with ATVs and dirt bikes may be ridden, and a route on one is warned. Absent
   * is off: no ride uses them. Set in Plan alone. In the link (atv=1) and a saved route; dropped on other ride types.
   */
  atvTrails?: boolean;
  /**
   * "Target distance" (OWNER-DECISIONS 256, 271), in metres: a soft goal. The planner
   * finds the least stressful route at or under it, and goes past it only where the
   * extra miles avoid enough stress, never past `TARGET_CEILING_RATIO` times it.
   * Optional, and only at the top of the traffic slider (`offersTargetDistance`);
   * absent is no target, with a ceiling of 1.6 times the router's own route
   * (`core.presets.DEFAULT_CEILING_RATIO`).
   */
  targetDistanceM?: number;
  /**
   * Plan's day and start time (lib/startTime.ts; the owner, 2026-11-13: Plan only), the region's wall clock
   * "2027-07-04T08:00-05:00", with `when` null. Absent is now. Sent as `depart_at`; never in a link or a saved route.
   */
  startAt?: string;
  /**
   * "System weight" (OWNER-DECISIONS 264), in kilograms: rider, bike and load, which
   * the effort the Hills slider avoids is weighed by. Optional, and only at the top
   * of the traffic slider; absent is the default (`SYSTEM_WEIGHT_KG`, or
   * `PASSENGERS_WEIGHT_KG` for Cargo with passengers).
   */
  systemWeightKg?: number;
  /**
   * The rider's own riding speed (lib/ridingSpeed.ts), in km/h: the pace the route is chosen and timed at instead of the
   * ride type's. Added to the request only (App's planDials), never the link; absent is the ride type's own.
   */
  ridingSpeedKmh?: number;
  /** "Make it a loop" (OWNER-DECISIONS 266); a ride ending where it starts is one without it. */
  loop?: boolean;
  /**
   * Plan's "Out and back" (Stephen 2026-11-13, his pick of the Loop control as One way / Loop / Out and back): on a
   * loop, come back the same way rather than by a different way (lib/loop.ts loopWay). In the link; absent is off.
   */
  outAndBack?: boolean;
  /**
   * Mountain Bike only (docs/MTB-TOPO-PLAN.md, slice 6): the hardest trail level, 1 (green) to 4 (red).
   * Absent is the default, level 2 (lib/mtbMode.ts DEFAULT_MTB_LEVEL).
   */
  mtbLevel?: number;
  /**
   * Mountain Bike only (docs/MTB-TOPO-PLAN.md, second pass): the preferred trail level, 1 to 4, never
   * above `mtbLevel`. Absent is the default: 2, or `mtbLevel` where that is lower (lib/mtbMode.ts
   * mtbPreferredOf), so an older link with only the hardest level plans as it did.
   */
  mtbPreferred?: number;
  /** The share-bike ride types only (`offersBike`): the bike. Absent is classic; Bikeshare + transit's is said only as an e-bike. */
  bike?: Bike;
  /**
   * Bikeshare e-bike only (OWNER-DECISIONS 244): end outside a dock, at the destination, where
   * the operator's zone data allows it. Absent is a dock.
   */
  ending?: Ending;
  /**
   * Bikeshare only (OWNER-DECISIONS 466a): the station the rider chose to take a bike from, and
   * the one to return it to, from the nearest-stations lists. Session only: they are added to a
   * request (lib/stations.ts withStations) and are in no link, because a station's bikes change
   * by the minute.
   */
  pickupStation?: string;
  dropoffStation?: string;
  /** Docks the rider found not working on this ride (Stephen, 2026-12-25), by id: the plan uses none of them. As session only as the stations. */
  avoidStations?: readonly string[];
  /**
   * The transit ride types only (TRANSIT-ASSIST): the option the rider chose from the answer's
   * list, by its key (`transit.options[].key`). Session only, like the stations: added to a
   * request (lib/transit.ts withTransitOption), in no link, since a timetable moves on.
   */
  transitOption?: string;
  /**
   * "Route through anyway" (v0.7.0, lib/closureMap.ts): the closures the rider chose to route through, for this
   * plan only. Session only, like the stations: added to the route, Best order and nearest requests
   * (`closureFields`), in no link, and not in dialFields (the other endpoints do not take it).
   */
  closureBypass?: string[];
  /**
   * Cargo and Tandem, "Go around" on a barrier's mark (lib/barriers.ts): the barriers, [lon, lat] as the answer gave
   * them, this plan goes around. Session only, like closureBypass: in the route request (`barrier_avoid`), never a link.
   */
  barrierAvoid?: [number, number][];
  /**
   * v0.9.1, Go and a ride: only the closures known to be on, leaving out DDOT's permits, which say a road may be
   * closed (Stephen, 2026-10-19: "They aren't as useful for on the go routing, but worth keeping for future ride
   * planning"). Plan leaves it off and keeps them. Session only, like closureBypass: in the request, never a link.
   */
  closuresNow?: boolean;
  /**
   * Planned for possible ice or snow (lib/winterRoute.ts; the owner, 2026-12-06): how likely the ride's weather reads
   * it, which scales what the route pays for steep descents and bridges. Set by the app from the weather unless the
   * rider switched the card off. Session only, like closuresNow: in /api/route's request, never a link.
   */
  ice?: "slight" | "possible" | "likely" | "expected";
  /**
   * The transit ride types only (v0.7.0, Novice and Nervous): the bike legs planned as Novice and Nervous
   * plans them, for a novice rider offered transit where only a busy road connects. In the link; absent is off.
   */
  noviceLegs?: boolean;
  /**
   * With `noviceLegs` (v0.11.0): where the Novice route's busiest stretch begins and ends (its `novice.busiest`),
   * sent as novice_hop, so the transit trips also hop past it (board near its start, get off near its end). For the
   * trip the offer was taken on only (App's noviceHopPick, as transitOption): request only, never the link.
   */
  noviceHop?: [LonLat, LonLat];
  /**
   * "Anticipated ride size" (PLAN items 128, 129, 139), Mass Ride only: the riders expected,
   * 100 to 2,000. It sets the group's length, which the corker load is counted over (the
   * owner, 2026-10-10: "Corkers were intended to also have a rollback based on the length of
   * the ride"). Absent is RIDE_SIZE_DEFAULT. Sent as ride_size (dialFields): the route choice
   * prices roads too narrow for it (core.routing choose_by_capacity). It rides in the link (planHash.ts).
   */
  rideSize?: number;
  /**
   * The share-bike ride types only (`offersParty`; Stephen, 2026-12-12: "the number of people in the party, default 1,
   * for bikeshares so you won't go to a dock with only 1 bike if you're in a party of 4"): how many ride together, each
   * on a share bike, 2 to PARTY_MAX; absent is 1. Sent as `party` (core/bikeshare.py: a dock with a bike and a free
   * slot for each); in the link (planHash.ts) and a saved route, never an own ride type (TRIP_DIALS).
   */
  party?: number;
}

/** The most riders in a party, as the API's (core/bikeshare.py PARTY_MAX): our default (unmeasured). */
export const PARTY_MAX = 8;

/** Whether the ride type takes a party: those that ride share bikes (Bikeshare, Rebalance Ride, Bikeshare + transit). */
export function offersParty(preset: PresetId): boolean {
  return usesBikeshare(preset) || preset === "bikeshare-transit";
}

/** A party the API will take, 2 to PARTY_MAX, on a ride type that takes one; undefined for one rider or none. */
export function fitParty(preset: PresetId, party: unknown): number | undefined {
  if (!offersParty(preset) || typeof party !== "number" || !Number.isFinite(party)) return undefined;
  const whole = Math.min(PARTY_MAX, Math.round(party));
  return whole >= 2 ? whole : undefined;
}

/** How many ride together: the party, or 1. */
export function partyOf(dials: Pick<Dials, "party">): number {
  const n = dials.party;
  return typeof n === "number" && Number.isInteger(n) && n >= 2 ? Math.min(PARTY_MAX, n) : 1;
}

/** The ride size's range and default, riders (PLAN item 129: the owner's typical range; 128: a proposed 500). */
export const RIDE_SIZE_MIN = 100;
export const RIDE_SIZE_MAX = 2_000;
export const RIDE_SIZE_DEFAULT = 500;
export const RIDE_SIZE_STEP = 50;

/** Whether the ride size applies: Mass Ride only. */
export function offersRideSize(preset: PresetId): boolean {
  return preset === "mass-ride";
}

/** A ride size the chart will take: in range, to the slider's step; undefined where it is not a number. */
export function fitRideSize(riders: unknown): number | undefined {
  if (typeof riders !== "number" || !Number.isFinite(riders)) return undefined;
  const stepped = Math.round(riders / RIDE_SIZE_STEP) * RIDE_SIZE_STEP;
  return Math.min(RIDE_SIZE_MAX, Math.max(RIDE_SIZE_MIN, stepped));
}

/** The ride size a Mass Ride is drawn for: the rider's, or the default. */
export function rideSizeOf(dials: Pick<Dials, "rideSize">): number {
  return fitRideSize(dials.rideSize) ?? RIDE_SIZE_DEFAULT;
}

export const STRESS_MIN = 0;
export const STRESS_MAX = 100;
export const HILLS_MIN = -100;
export const HILLS_MAX = 100;

interface Start {
  stress: number;
  hills: number;
  /** Mass Ride's hills slider stops at the fastest time (PLAN: the seek half is disabled). */
  seek: boolean;
  /**
   * Mountain Goat alone: the slider's right half seeks climbs. On every other ride type it means
   * "fine with hills" (FOLLOWUP-HILLS-TOLERATE, OWNER-DECISIONS 242; `core.presets.Preset.hills_tolerate`).
   */
  climbs?: boolean;
  carrying?: Record<Carrying, number>;
  /** Mass Ride's traffic slider is locked at the most direct roadway (owner, 2026-09-27). */
  stressMax?: number;
  /** An e-bike is offered: Cargo Bike's and Own bike + transit's electric assist, the share-bike types' bike choice. */
  assist?: boolean;
}

/**
 * Where the traffic slider's positions fall, after the rescale of 2026-10-01
 * (OWNER-DECISIONS 163 and 164; src/core/presets.py says why). The old 0-100
 * slider ran to its end at 90; the old positions now sit at 0-80, Default (the
 * old 90) at 70, and the new top end above 80 is the calm detour search.
 * tests/test_calm_slider.py and tests/test_presets.py hold these equal to the API's.
 */
export const STRESS_DEFAULT_AT = 70;
export const STRESS_TODAYS_TOP = 80;
/** Metres of detour accepted per metre of LTS 3 avoided at the top (a proposal for the owner). */
export const CALM_RATE_MAX = 10;
export const CALM_CURVE = 3;

/** How many metres of detour a position accepts per metre of LTS 3 avoided: 0 up to 80, then exponential. */
export function calmRate(stress: number): number {
  if (stress <= STRESS_TODAYS_TOP) return 0;
  const t = (Math.min(stress, STRESS_MAX) - STRESS_TODAYS_TOP) / (STRESS_MAX - STRESS_TODAYS_TOP);
  return Math.round((CALM_RATE_MAX * Math.expm1(CALM_CURVE * t)) / Math.expm1(CALM_CURVE) * 1000) / 1000;
}

/** The most metres a calm detour may add for each metre of LTS 3 it avoids below the top
 * (OWNER-DECISIONS 435, the owner's "One rule"): 1 + 4 x the calm rate over its top, as
 * `core.refine.worth_ratio`; 5 at the top. */
export const WORTH_DEFAULT = 5;
export function worthRatio(stress: number): number {
  return 1 + ((WORTH_DEFAULT - 1) * calmRate(stress)) / CALM_RATE_MAX;
}

export const STARTS: Record<PresetId, Start> = {
  // An LT1 grade of 6% (core.presets DEFAULT_HILLS; Stephen, 2026-12-28: "6 feels more accurate").
  default: { stress: 70, hills: -29, seek: true },
  trailmaxxing: { stress: 100, hills: 0, seek: true },
  "group-ride": { stress: 40, hills: -50, seek: true },
  "mass-ride": { stress: 0, hills: -95, seek: false, stressMax: 0 },
  "mountain-goat": { stress: 40, hills: 100, seek: true, climbs: true },
  // Slice 6: the old top of the traffic slider, hills at "fine with hills" (core.presets MTB_HILLS).
  "mountain-bike": { stress: 80, hills: 50, seek: true },
  gravel: { stress: 70, hills: 0, seek: true },
  // A strong rider: an LT1 grade of about 11% (`core.presets.FAST_HILLS`; Stephen, 2026-10-23: "More for fast").
  fast: { stress: 10, hills: 40, seek: true },
  // Road Bike (Stephen, 2026-11-02): "Balanced" traffic, as Group Ride (core.presets ROAD_BIKE_STRESS).
  "road-bike": { stress: 40, hills: 0, seek: true },
  cargo: { stress: 70, hills: -60, seek: true, carrying: { cargo: 70, people: 80 }, assist: true },
  // Tandem (2026-11-08): the stoker is not in control, so Cargo with passengers' 80 (core.presets TANDEM_STRESS); hills toward avoid.
  tandem: { stress: 80, hills: -40, seek: true },
  // Toward "fine with hills" (242): `core.presets.EBIKE_HILLS`.
  ebike: { stress: 70, hills: 50, seek: true },
  // The classic bike's start; the e-bike's hills start is BIKESHARE_BIKES.ebike.hills.
  bikeshare: { stress: 80, hills: -60, seek: true, assist: true },
  // v0.7.0 Novice and Nervous: the top of the traffic slider, hills at Cargo's gentle -60 (core.presets NOVICE_HILLS).
  novice: { stress: 100, hills: -60, seek: true },
  // The transit ride types' bike legs start as Default's own bike and Bikeshare's classic (core.presets).
  "bike-transit": { stress: 70, hills: -29, seek: true, assist: true },
  "bikeshare-transit": { stress: 80, hills: -60, seek: true, assist: true },
  // Walk and Walk + 🚆🚌 (2026-11-02) ride nothing: Bikeshare + 🚶🚆🚌's start, never used (core.presets ON_FOOT_PRESETS).
  walk: { stress: 80, hills: -60, seek: true },
  "walk-transit": { stress: 80, hills: -60, seek: true },
  // Run (2026-11-02): on foot; its traffic is never used, its hills start where they do not mind climbs (core.presets).
  run: { stress: 80, hills: 0, seek: true },
  // REBALANCE-RIDE: Bikeshare's own start (core.presets REBALANCE), with its bike choice.
  rebalance: { stress: 80, hills: -60, seek: true, assist: true },
};

/** A ride time's label inside a sentence: only its first letter lowered, so "PM"
 * and "AM" keep the capitals a screen reader says as letters. */
export function whenInSentence(label: string): string {
  return label.charAt(0).toLowerCase() + label.slice(1);
}

export const WHENS: readonly { id: When; label: string }[] = [
  { id: "weekend", get label() { return t("Weekend"); } },
  { id: "weekday_rush", get label() { return t("Weekday rush"); } },
  { id: "weekday_offpeak", get label() { return t("Weekday off-hours"); } },
  // OWNER-DECISIONS 469c: 9 PM to 7 AM on any day; busy-road junctions count for less.
  { id: "night", get label() { return t("Night, 9 PM to 7 AM"); } },
];

// summary is the few words shown on the ride type dialog's choice; hint is the full sentence ("What each does",
// and what a screen reader hears either way), as with the ride types' summary and description.
export const CARRYINGS: readonly { id: Carrying; label: string; hint: string }[] = [
  {
    id: "cargo",
    get label() { return t("Carrying cargo"); },
    get hint() { return t("Quiet roads and bike lanes."); },
  },
  {
    id: "people",
    // OWNER-DECISIONS 241: "Let's also call it passengers, as people bring dogs too."
    // The id stays "people", which links, saved plans and the API carry.
    get label() { return t("Cargo with passengers"); },
    get hint() { return t("People or pets aboard: paths and protected lanes first."); },
  },
];

/** What the load is called in a sentence: "carrying cargo", "cargo with passengers" (the label, lower case). */
export function carryingWords(id: string): string {
  return CARRYINGS.find((c) => c.id === id)?.label.toLowerCase() ?? id;
}

/** Whether the hills slider's right half seeks climbs (Mountain Goat) rather than "fine with hills" (242). */
export function seeksClimbs(preset: PresetId): boolean {
  return STARTS[preset].climbs === true;
}

export function hillsMax(preset: PresetId): number {
  return STARTS[preset].seek ? HILLS_MAX : 0;
}

export function stressMax(preset: PresetId): number {
  return STARTS[preset].stressMax ?? STRESS_MAX;
}

/** Ride types that are always trails off: the switch shows on and cannot change (Mass Ride). */
export function trailsOffLocked(preset: PresetId): boolean {
  return preset === "mass-ride";
}

/**
 * The ride types that offer "Easy MTB trails", and MTB trails up to level 2, 3 or 4 beside it (core/presets.py
 * EASY_MTB_PRESETS; the owner, 2026-11-21: "People here can and should be able to adjust to anything"): every bike of
 * the rider's own on the standard graph. Not Gravel or Mountain Goat (their off-road graph has the trails already), E-bike (its own graph), Mass Ride (always roads), Road Bike (its paved
 * graph) or Mountain Bike (its own levels).
 */
export const EASY_MTB_PRESETS: readonly PresetId[] = ["default", "trailmaxxing", "group-ride", "fast", "cargo", "novice", "tandem"];

/** Whether the ride type offers "Easy MTB trails" (the owner, 2026-11-08: Trailmaxxing, "And default"). */
export function offersEasyMtb(preset: PresetId): boolean {
  return EASY_MTB_PRESETS.includes(preset);
}

/** Whether the ride is planned with "Easy MTB trails": on, on a ride type that offers it, and not trails off (which wins). */
export function easyMtbOn(preset: PresetId, dials: Pick<Dials, "easyMtb" | "trailsOff">): boolean {
  return offersEasyMtb(preset) && dials.easyMtb === true && !trailsAreOff(preset, dials);
}

/**
 * A ride type's own weight on junction waits (core/presets.py WAIT_WEIGHTS): Road Bike 3; Tandem, Cargo Bike, Group
 * Ride and the pleasure ride types 2 (our defaults, not measured; agreed by the owner, 2026-11-20); every other 1. Fast is 1:
 * real time (the owner, the same day).
 */
const WAIT_WEIGHTS: Partial<Record<PresetId, number>> = {
  "road-bike": 3,
  tandem: 2,
  trailmaxxing: 2,
  gravel: 2,
  "mountain-goat": 2,
  "mountain-bike": 2,
  "group-ride": 2,
  cargo: 2,
};
/** The most a rider may weigh waits (core/presets.py MAX_WAIT_WEIGHT). */
export const WAIT_WEIGHT_MAX = 5;

export function ownWaitWeight(preset: PresetId): number {
  return WAIT_WEIGHTS[preset] ?? 1;
}

/** Whether the ride type offers "ATV trails": Mountain Bike alone, the one graph that keeps them (core/routing.py atv_trails). */
export function offersAtvTrails(preset: PresetId): boolean {
  return preset === "mountain-bike";
}

/** Whether the ride type takes "Paved only" (the API's `paved`): a bike of the rider's own, except Road Bike, always paved. */
export function offersPaved(preset: PresetId): boolean {
  return offersStopsAndTurns(preset) && preset !== "road-bike";
}

/** Whether the ride type takes "Avoid ferries": a bike of the rider's own. */
export function offersAvoidFerries(preset: PresetId): boolean {
  return offersStopsAndTurns(preset);
}

/**
 * The hardest trail level a ride keeps, as the API takes `mtb_level`, or undefined for the default (left out of the
 * link): on Mountain Bike 0 (no mountain-bike trails: the Surface setting's Gravel or Paved only), 1, 3 or 4 (2 is its
 * default); on a ride type with Easy MTB trails on, 2 to 4 (1, the easy trails, is its default).
 */
export function fitTrailLevel(preset: PresetId, dials: Pick<Dials, "mtbLevel" | "easyMtb" | "paved">): number | undefined {
  const level = dials.mtbLevel;
  if (typeof level !== "number" || !Number.isInteger(level)) return undefined;
  if (preset === "mountain-bike") return level >= 0 && level <= 4 && level !== DEFAULT_MTB_LEVEL ? level : undefined;
  return offersEasyMtb(preset) && dials.easyMtb === true && dials.paved !== true && level >= 2 && level <= 4 ? level : undefined;
}

/** Whether the ride type takes Waiting at lights and Fewer turns: a bike of the rider's own, not on foot, a share bike or transit. */
export function offersStopsAndTurns(preset: PresetId): boolean {
  return !onFoot(preset) && !runs(preset) && !isTransit(preset) && !usesBikeshare(preset);
}

/** The ride types that count a turn as 30 s (core/presets.py HIGH_MANEUVER_PENALTY_S), as Fewer turns does. */
const FEWER_TURNS_ALREADY: readonly PresetId[] = ["group-ride", "mass-ride", "road-bike", "tandem"];

const TURN_SECONDS = 15;
const FEWER_TURNS_SECONDS = 30;
/** The most a turn may count as (core/presets.py MAX_TURN_COST_S), and the slider's step. */
export const TURN_SECONDS_MAX = 60;
export const TURN_SECONDS_STEP = 5;

/** The seconds a plain turn counts as on a ride type (core/presets.py own_turn_s). */
export function ownTurnSeconds(preset: PresetId): number {
  return FEWER_TURNS_ALREADY.includes(preset) ? FEWER_TURNS_SECONDS : TURN_SECONDS;
}

/** The rider's seconds a turn, where they differ from the ride type's own and it takes them, else undefined. */
export function fitTurnSeconds(preset: PresetId, seconds: unknown): number | undefined {
  if (!offersStopsAndTurns(preset) || typeof seconds !== "number" || !Number.isFinite(seconds)) return undefined;
  const stepped = Math.max(0, Math.min(TURN_SECONDS_MAX, Math.round(seconds / TURN_SECONDS_STEP) * TURN_SECONDS_STEP));
  return stepped !== ownTurnSeconds(preset) ? stepped : undefined;
}

/** The seconds a turn the plan uses: the rider's, an older Fewer turns, else the ride type's own. */
export function turnSecondsOf(preset: PresetId, dials: Pick<Dials, "turnSeconds" | "fewerTurns">): number {
  return fitTurnSeconds(preset, dials.turnSeconds) ?? (dials.fewerTurns === true ? FEWER_TURNS_SECONDS : ownTurnSeconds(preset));
}

/** The waits and sharp turns sliders' step (the owner, 2026-11-20: "maybe put some fractional levels too, like half"). */
export const WEIGHT_STEP = 0.5;

/** A weight to the sliders' half steps. */
function toStep(weight: number): number {
  return Math.round(weight / WEIGHT_STEP) * WEIGHT_STEP;
}

/** The rider's wait weight where it is above the ride type's own and one the API takes, else undefined. */
export function fitWaitWeight(preset: PresetId, weight: unknown): number | undefined {
  if (!offersStopsAndTurns(preset) || typeof weight !== "number" || !Number.isFinite(weight)) return undefined;
  const stepped = Math.min(WAIT_WEIGHT_MAX, toStep(weight));
  return stepped > ownWaitWeight(preset) ? stepped : undefined;
}

/** The weight the plan uses: the rider's, else the ride type's own. */
export function waitWeightOf(preset: PresetId, dials: Pick<Dials, "waitWeight">): number {
  return fitWaitWeight(preset, dials.waitWeight) ?? ownWaitWeight(preset);
}

/** The most a rider may weigh sharp bends (core/presets.py MAX_BEND_WEIGHT). */
export const BEND_WEIGHT_MAX = 5;

/** Whether the ride type takes Sharp bends: as waits and turns, but not Mass Ride, whose roads are its own search's. */
export function offersBends(preset: PresetId): boolean {
  return offersStopsAndTurns(preset) && preset !== "mass-ride";
}

/** The rider's weight for sharp bends where it is on and the ride type takes it, else undefined. */
export function fitBendWeight(preset: PresetId, weight: unknown): number | undefined {
  if (!offersBends(preset) || typeof weight !== "number" || !Number.isFinite(weight)) return undefined;
  return Math.max(0, Math.min(BEND_WEIGHT_MAX, toStep(weight))) || undefined;
}

/** A ride type's own sharp-turn weight (core/presets.py SHARP_TURN_WEIGHTS): Road Bike 3, Tandem and Cargo Bike 2, every other 1. */
const SHARP_TURN_WEIGHTS: Partial<Record<PresetId, number>> = { "road-bike": 3, tandem: 2, cargo: 2 };
/** The most a rider may weigh sharp turns (core/presets.py MAX_SHARP_TURN_WEIGHT). */
export const SHARP_TURN_WEIGHT_MAX = 5;

export function ownSharpTurnWeight(preset: PresetId): number {
  return SHARP_TURN_WEIGHTS[preset] ?? 1;
}

/** The rider's sharp-turn weight where it differs from the ride type's own and the API takes it (0 to 5), else undefined. */
export function fitSharpTurnWeight(preset: PresetId, weight: unknown): number | undefined {
  if (!offersStopsAndTurns(preset) || typeof weight !== "number" || !Number.isFinite(weight)) return undefined;
  const stepped = Math.max(0, Math.min(SHARP_TURN_WEIGHT_MAX, toStep(weight)));
  return stepped !== ownSharpTurnWeight(preset) ? stepped : undefined;
}

/** The sharp-turn weight the plan uses: the rider's, else the ride type's own. */
export function sharpTurnWeightOf(preset: PresetId, dials: Pick<Dials, "sharpTurnWeight">): number {
  return fitSharpTurnWeight(preset, dials.sharpTurnWeight) ?? ownSharpTurnWeight(preset);
}

/** Whether the ride is planned trails off: the rider's switch, or a ride type that always is. */
export function trailsAreOff(preset: PresetId, dials: Pick<Dials, "trailsOff">): boolean {
  return trailsOffLocked(preset) || dials.trailsOff === true;
}

export function offersAssist(preset: PresetId): boolean {
  // A share bike's assist is its bike choice, not Cargo Bike's toggle.
  return STARTS[preset].assist === true && !offersBike(preset);
}

/** The ride type a transit or share-bike plan's own detour or nearby search rides as: an own bike with a motor is an e-bike. */
export function plainPreset(dials: Pick<Dials, "assist">, preset: PresetId): PresetId {
  return preset === "bike-transit" && dials.assist ? "ebike" : "default";
}

/** Own bike + transit's hills start with electric assist: the E-bike ride type's (core.presets transit_hills). */
export function assistHills(preset: PresetId, assist: boolean): number {
  return STARTS[assist && preset === "bike-transit" ? "ebike" : preset].hills;
}

/**
 * Where each bike's hills slider starts on Bikeshare: a classic is hill-averse (as Cargo
 * Bike's), an e-bike barely minds a hill. `core.presets.BIKESHARE_BIKES`, which
 * tests/test_presets.py holds this to.
 */
export const BIKESHARE_HILLS: Record<Bike, number> = { classic: -60, ebike: -20 };

export function offersBike(preset: PresetId): boolean {
  return usesBikeshare(preset) || preset === "bikeshare-transit";
}

export function isBike(value: unknown): value is Bike {
  return value === "classic" || value === "ebike";
}

/**
 * What the API takes for a target distance (metres): `core.presets.TARGET_DISTANCE_MIN_M`
 * and `TARGET_DISTANCE_MAX_M`, and the ceilings (`DEFAULT_CEILING_RATIO`,
 * `TARGET_CEILING_RATIO`), which tests/test_plan_constants.py holds this to.
 */
export const TARGET_MIN_M = 1_000;
export const TARGET_MAX_M = 1_000_000;
/** A Run loop's longest target from a start alone, core/run_plan.py RUN_TARGET_MAX_M (31 mi). */
export const RUN_TARGET_MAX_M = 50_000;
export const DEFAULT_CEILING_RATIO = 1.6;
export const TARGET_CEILING_RATIO = 1.25;
/**
 * What a rider's target distance is multiplied by for the plan's hard limit (`core.presets.target_ceiling_ratio`):
 * 1.25, but on Trailmaxxing its own 1.6, measured from the target (Stephen 2026-12-11: the ceiling "shouldn't" be "an
 * increase from direct distance, but should from target distance").
 */
export function targetCeilingRatio(preset?: PresetId): number {
  return preset === "trailmaxxing" ? DEFAULT_CEILING_RATIO : TARGET_CEILING_RATIO;
}
/** The system weight's range and defaults (kg): `routemaker.effort`, which tests/test_presets.py holds this to. */
// OWNER-DECISIONS 337: "The weight range must include everyone", for every ride type;
// 338: a total outside it is planned with the nearer limit, not refused; 352: silently,
// and the top raised to 700 kg (1,543 lb), "people who ride pedicabs with 2
// passengers".
export const SYSTEM_WEIGHT_MIN_KG = 25;
export const SYSTEM_WEIGHT_MAX_KG = 700;
export const SYSTEM_WEIGHT_KG = 90;
export const PASSENGERS_WEIGHT_KG = 120;

/**
 * A system weight the API will take, to a tenth of a kilogram, or undefined. The
 * tenth is kept so pounds typed come back as typed (lib/dialsPanel.ts parseWeight);
 * the request sends it rounded to whole kilograms (dialFields), which the API's
 * range is checked on.
 */
export function fitWeight(kg: unknown): number | undefined {
  if (typeof kg !== "number" || !Number.isFinite(kg) || kg <= 0) return undefined;
  // Outside the range, the nearer limit (OWNER-DECISIONS 338).
  return Math.min(SYSTEM_WEIGHT_MAX_KG, Math.max(SYSTEM_WEIGHT_MIN_KG, Math.round(kg * 10) / 10));
}

/** Whether the "Target distance" dial applies: the top of the traffic slider, on a ride type whose slider moves. */
export function offersTargetDistance(preset: PresetId, stress: number): boolean {
  return stressMax(preset) >= STRESS_MAX && stress >= STRESS_MAX;
}

/** A target distance the API will take, or undefined (not a number, or out of range). */
export function fitTarget(metres: unknown): number | undefined {
  if (typeof metres !== "number" || !Number.isFinite(metres)) return undefined;
  const whole = Math.round(metres);
  return whole >= TARGET_MIN_M && whole <= TARGET_MAX_M ? whole : undefined;
}

export function carries(preset: PresetId): boolean {
  return STARTS[preset].carrying !== undefined;
}

/** Where the sliders start on a ride type, for what the bike carries. */
export function startDials(
  preset: PresetId,
  carrying: Carrying | null = null,
  when: When | null = null,
  assist = false,
  bike: Bike | null = null,
): Dials {
  const start = STARTS[preset];
  const load = start.carrying ? (carrying ?? "cargo") : null;
  const chosen: Bike | null = offersBike(preset) ? (bike ?? "classic") : null;
  return {
    stress: load && start.carrying ? start.carrying[load] : start.stress,
    // Electric assist does not soften the hills start: a heavy cargo bike's
    // motor rarely cancels a climb (the owner, 2026-09-27). Bikeshare's e-bike does:
    // hills barely count on it.
    hills: chosen ? BIKESHARE_HILLS[chosen] : assistHills(preset, assist),
    when,
    carrying: load,
    assist: offersAssist(preset) && assist,
    // Bikeshare + transit names only an e-bike: its classic plan is asked for, linked and kept as it always was.
    ...(chosen && !(chosen === "classic" && isTransit(preset)) ? { bike: chosen } : {}),
  };
}

function clamp(value: number, min: number, max: number): number {
  return Math.min(max, Math.max(min, Math.round(value)));
}

/** Where the sliders start on a ride type as the rider picks it: an e-bike type with its motor on, a regular one with it off. */
export function rideStart(id: RideId, when: When | null = null): Dials {
  const { preset, ebike } = partsOf(id);
  return startDials(preset, null, when, ebike, ebike ? "ebike" : null);
}

/** A position the API will take for this ride type, whatever a link said. */
export function fitDials(preset: PresetId, dials: Partial<Dials>): Dials {
  const start = startDials(
    preset,
    dials.carrying ?? null,
    dials.when ?? null,
    dials.assist === true,
    isBike(dials.bike) ? dials.bike : null,
  );
  const stress = typeof dials.stress === "number" && Number.isFinite(dials.stress) ? dials.stress : start.stress;
  const hills = typeof dials.hills === "number" && Number.isFinite(dials.hills) ? dials.hills : start.hills;
  return {
    stress: clamp(stress, STRESS_MIN, stressMax(preset)),
    hills: clamp(hills, HILLS_MIN, hillsMax(preset)),
    when: start.when,
    carrying: start.carrying,
    assist: start.assist,
    ...(start.bike ? { bike: start.bike } : {}),
    // Only an e-bike can end outside a dock, and never on Rebalance Ride (it ends where a bike is needed) or beside transit.
    ...(start.bike === "ebike" && dials.ending === "outside_dock" && preset === "bikeshare" ? { ending: "outside_dock" as const } : {}),
    ...(dials.trailsOff === true ? { trailsOff: true } : {}),
    // The Surface setting (lib/surface.ts): Paved only or Easy MTB trails, never both (Paved only wins).
    ...(offersPaved(preset) && dials.paved === true ? { paved: true } : {}),
    ...(offersAvoidFerries(preset) && dials.avoidFerries === true ? { avoidFerries: true } : {}),
    ...(offersEasyMtb(preset) && dials.easyMtb === true && !(offersPaved(preset) && dials.paved === true) ? { easyMtb: true } : {}),
    ...(offersAtvTrails(preset) && dials.atvTrails === true ? { atvTrails: true } : {}),
    // Fewer turns and the rider's wait weight (2026-11-20), on a ride type that takes them.
    ...(offersStopsAndTurns(preset) && dials.fewerTurns === true && typeof dials.turnSeconds !== "number" ? { fewerTurns: true } : {}),
    ...(fitTurnSeconds(preset, dials.turnSeconds) !== undefined ? { turnSeconds: fitTurnSeconds(preset, dials.turnSeconds) } : {}),
    ...(fitBendWeight(preset, dials.bendWeight) !== undefined ? { bendWeight: fitBendWeight(preset, dials.bendWeight) } : {}),
    ...(fitWaitWeight(preset, dials.waitWeight) !== undefined ? { waitWeight: fitWaitWeight(preset, dials.waitWeight) } : {}),
    ...(fitSharpTurnWeight(preset, dials.sharpTurnWeight) !== undefined ? { sharpTurnWeight: fitSharpTurnWeight(preset, dials.sharpTurnWeight) } : {}),
    ...(fitTarget(dials.targetDistanceM) !== undefined ? { targetDistanceM: fitTarget(dials.targetDistanceM) } : {}),
    ...(dials.loop === true ? { loop: true } : {}),
    // A start time stays with the plan through a change of ride type, except onto one planned from the docks now.
    ...(typeof dials.startAt === "string" && offersStartTime(preset) ? { startAt: dials.startAt } : {}),
    // Not on Run (lib/loop.ts loopWays).
    ...(dials.outAndBack === true && !runs(preset) ? { outAndBack: true } : {}),
    ...(isTransit(preset) && !onFoot(preset) && dials.noviceLegs === true ? { noviceLegs: true } : {}),
    ...(isTransit(preset) && !onFoot(preset) && dials.noviceLegs === true && dials.noviceHop ? { noviceHop: dials.noviceHop } : {}),
    // The hardest trail level (the Surface setting), only when it is not the ride type's default (the link stays short).
    ...(fitTrailLevel(preset, dials) !== undefined ? { mtbLevel: fitTrailLevel(preset, dials) } : {}),
    // Mountain Bike's preferred level likewise, held to the hardest; left out where it is the default (min(2, hardest)),
    // and with no trails at all (level 0).
    ...(preset === "mountain-bike" && dials.mtbLevel !== 0 && fitMtbLevel(dials.mtbPreferred) !== undefined && mtbPreferredOf(dials) !== defaultMtbPreferred(mtbLevelOf(dials))
      ? { mtbPreferred: mtbPreferredOf(dials) }
      : {}),
    ...(offersRideSize(preset) && fitRideSize(dials.rideSize) !== undefined && fitRideSize(dials.rideSize) !== RIDE_SIZE_DEFAULT
      ? { rideSize: fitRideSize(dials.rideSize) }
      : {}),
    ...(fitParty(preset, dials.party) !== undefined ? { party: fitParty(preset, dials.party) } : {}),
  };
}

/** The request's dial fields. `when` is left out when the API is to work it out. */
export function dialFields(dials: Dials): Record<string, string | number | boolean | LonLat[] | string[]> {
  const fields: Record<string, string | number | boolean | LonLat[] | string[]> = { stress: dials.stress, hills: dials.hills };
  if (dials.when) fields.when = dials.when;
  if (dials.carrying) fields.carrying = dials.carrying;
  if (dials.assist) fields.assist = true;
  if (dials.trailsOff) fields.trails_off = true;
  if (dials.fewerTurns) fields.fewer_turns = true;
  if (typeof dials.turnSeconds === "number") fields.turn_cost_s = dials.turnSeconds;
  if (dials.bendWeight) fields.bend_weight = dials.bendWeight;
  if (dials.paved) fields.paved = true;
  if (dials.avoidFerries) fields.avoid_ferries = true;
  // The rider's wait weight, only above the ride type's own (the API takes 1 to 10 and counts at most 5).
  if (typeof dials.waitWeight === "number" && Number.isFinite(dials.waitWeight) && dials.waitWeight > 1) {
    fields.wait_weight = Math.min(WAIT_WEIGHT_MAX, dials.waitWeight);
  }
  // The rider's sharp-turn weight, 0 included (fitDials keeps it only where it differs from the ride type's own).
  if (typeof dials.sharpTurnWeight === "number" && Number.isFinite(dials.sharpTurnWeight)) {
    fields.sharp_turn_weight = Math.max(0, Math.min(SHARP_TURN_WEIGHT_MAX, dials.sharpTurnWeight));
  }
  // "Easy MTB trails" (fitDials keeps it on Default and Trailmaxxing alone); absent is off.
  if (dials.easyMtb) fields.easy_mtb = true;
  // "ATV trails" (fitDials keeps it on Mountain Bike alone); absent is off.
  if (dials.atvTrails) fields.atv_trails = true;
  const target = fitTarget(dials.targetDistanceM);
  if (target !== undefined) fields.target_distance_m = target;
  const weight = fitWeight(dials.systemWeightKg);
  // The API takes whole kilograms (core.api, StrictInt).
  if (weight !== undefined) fields.system_weight_kg = Math.round(weight);
  if (typeof dials.ridingSpeedKmh === "number" && Number.isFinite(dials.ridingSpeedKmh)) fields.cycling_speed_kmh = dials.ridingSpeedKmh;
  if (dials.loop) fields.loop = true;
  // Plan's start time (lib/startTime.ts): Washington's wall clock, which the API reads as such.
  if (dials.startAt) fields.depart_at = dials.startAt;
  if (dials.outAndBack) fields.out_and_back = true;
  // The hardest trail level (fitDials keeps it where the ride type takes it): Mountain Bike's 0 to 4, absent 2; with
  // Easy MTB trails, 2 to 4, absent 1.
  const level = typeof dials.mtbLevel === "number" && Number.isInteger(dials.mtbLevel) && dials.mtbLevel >= 0 && dials.mtbLevel <= 4 ? dials.mtbLevel : undefined;
  if (level !== undefined) fields.mtb_level = level;
  // The preferred level (fitDials holds it to the hardest); absent is min(2, the hardest), as the API's. None with no trails.
  const preferred = fitMtbLevel(dials.mtbPreferred);
  if (preferred !== undefined && level !== 0) fields.mtb_preferred = Math.min(preferred, level ?? DEFAULT_MTB_LEVEL);
  if (dials.bike) fields.bike = dials.bike;
  if (dials.bike === "ebike" && dials.ending === "outside_dock") fields.ending = "outside_dock";
  if (dials.bike && dials.pickupStation) fields.pickup_station = dials.pickupStation;
  if (dials.bike && dials.dropoffStation && dials.ending !== "outside_dock") {
    fields.dropoff_station = dials.dropoffStation;
  }
  if (dials.avoidStations?.length) fields.avoid_stations = [...dials.avoidStations];
  if (dials.transitOption) fields.transit_option = dials.transitOption;
  if (dials.noviceLegs) fields.novice_legs = true;
  if (dials.noviceLegs && dials.noviceHop) fields.novice_hop = dials.noviceHop;
  // Mass Ride's ride size (fitDials keeps it on that ride type alone); absent is 500, as the API's.
  const rideSize = fitRideSize(dials.rideSize);
  if (rideSize !== undefined) fields.ride_size = rideSize;
  // A party on share bikes (fitDials keeps it on those ride types alone); absent is 1, as the API's.
  if (partyOf(dials) > 1) fields.party = partyOf(dials);
  return fields;
}

/** The closure choices a request sends with its dials (`closureBypass`, `closuresNow`): /api/route, Best order and nearest. */
export function closureFields(dials: Dials): { closure_bypass?: string[]; closures_now?: true } {
  return {
    // "Route through anyway" (v0.7.0, lib/closureMap.ts): this plan's only, in the request, never in a link.
    ...(dials.closureBypass?.length ? { closure_bypass: dials.closureBypass } : {}),
    // Go and a ride: only the closures known to be on, not DDOT's permits.
    ...(dials.closuresNow ? { closures_now: true as const } : {}),
  };
}

/**
 * The bottom of the traffic slider is traffic tolerant, not "fastest" (the
 * owner, 2026-09-28: "Let's make the current setting a traffic tolerant one
 * and then build a full fastest custom. There should be a warning going at
 * this setting."). At or below this position the panel and the route summary
 * say so.
 */
export const TRAFFIC_TOLERANT_MAX = 10;
export const TRAFFIC_TOLERANT_WARNING = (): string => t("Traffic tolerant: this route may use busy, fast roads.");

/** Whether a position warns: the bottom of the slider, on a ride type whose slider moves. */
export function warnsTrafficTolerant(preset: PresetId, stress: number): boolean {
  return stressMax(preset) > 0 && stress <= TRAFFIC_TOLERANT_MAX;
}

/** Where the calm detour words change: the old top is "low-stress", past it the route goes out of its way. */
export const CALM_FAR_FROM = 95;

/** The words for a stress position: both ends and the middle are named. */
export function stressWords(stress: number): string {
  if (stress <= TRAFFIC_TOLERANT_MAX) return t("Traffic tolerant");
  if (stress < 30) return t("Direct, some busy streets");
  if (stress <= 50) return t("Balanced");
  if (stress < 75) return t("Prefers quiet streets and paths");
  if (stress <= STRESS_TODAYS_TOP) return t("Low-stress, unless avoiding busy streets takes much longer");
  if (stress < CALM_FAR_FROM) return t("Calm: will go well out of the way to avoid busy roads");
  if (stress < STRESS_MAX) return t("Calmest: detours many times the straight line to avoid busy roads");
  return t("Calmest: the least stressful route, aiming at your target distance");
}

/** The rider's LT1 grade (percent) the hills slider sets: 1% at full avoid to 15% at the far end, in a straight line
 * (`routemaker.hill_cost.lt1_grade_for`; Stephen, 2026-10-23: "Maybe 0-15% ... or 1-15"). */
export const LT1_GRADE_MIN_PCT = 1;
export const LT1_GRADE_MAX_PCT = 15;
export function lt1GradePct(hills: number): number {
  const share = (Math.min(Math.max(hills, HILLS_MIN), HILLS_MAX) - HILLS_MIN) / (HILLS_MAX - HILLS_MIN);
  return LT1_GRADE_MIN_PCT + (LT1_GRADE_MAX_PCT - LT1_GRADE_MIN_PCT) * share;
}

/** The hills dial's grade, whole percent: its place on the slider, which shows grade percent. */
export function hillsGradePosition(hills: number): number {
  return Math.round(lt1GradePct(hills));
}

/** The hills dial at a whole-percent grade on the slider (the inverse of `hillsGradePosition`). */
export function hillsAtGrade(pct: number): number {
  const share = (pct - LT1_GRADE_MIN_PCT) / (LT1_GRADE_MAX_PCT - LT1_GRADE_MIN_PCT);
  return Math.round(HILLS_MIN + (HILLS_MAX - HILLS_MIN) * Math.min(Math.max(share, 0), 1));
}

/** The hills slider in words: the grade it sets, whole percent; Mountain Goat's right half seeks climbs. */
export function hillsWords(hills: number, climbs: boolean): string {
  if (climbs && hills > 0) return hills < 80 ? t("Some extra climbing") : t("Seeks hills");
  return t("Easy up to {grade}%", { grade: Math.round(lt1GradePct(hills)) });
}

export function isWhen(value: unknown): value is When {
  return typeof value === "string" && WHENS.some((w) => w.id === value);
}

export function isCarrying(value: unknown): value is Carrying {
  return value === "cargo" || value === "people";
}
