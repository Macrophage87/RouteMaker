/**
 * What a ride type weighs, for the (i) on its tile in Plan (Stephen, 2026-12-28: "have cards to show how it weights each
 * of the various factors on a trip and any special additions"): a card per factor, with its real number, that
 * number as a bar on its own scale ("graphical weights are also needed"), then what the ride type does besides. Read from the dials it starts at, so an own ride type's cards are its
 * own. The figures are core/presets.py's (tests/test_presets.py holds the ones written here to it).
 */
import { BENDS_LABEL, TURNS_LABEL } from "./dialsPanel.ts";
import { BEND_WEIGHT_MAX, LT1_GRADE_MAX_PCT, fitBendWeight, offersBends, WAIT_WEIGHT_MAX, hillsGradePosition, offersTargetDistance, seeksClimbs, sharpTurnWeightOf, TURN_SECONDS_MAX, turnSecondsOf, stressWords, trailsAreOff, waitWeightOf, type Dials } from "./dials.ts";
import { t } from "./i18n.ts";
import type { GraphId } from "./rideFigures.ts";
import { onFoot, runs, type PresetId } from "./presets.ts";
import { levelOf, offersTrails, surfaceOf } from "./surface.ts";

export interface Factor {
  id: GraphId | "trails";
  /** It has a graph of what it costs (RideTypeGraph.tsx). Not a climb seeker's hills, nor what a Mass Ride or a run weighs its own way. */
  graph?: true;
  name: string;
  /** The weight itself, as the planner uses it: "70 of 100", "Up to 8%", "30 sec", "3×". */
  value?: string;
  /** The same weight on its own scale, 0 to 1, for the bar. */
  share: number;
  line: string;
  /** Mountain Goat's climb seeking: its (i) says how far it goes for climbs, no graph of costs. In a color of its own (Stephen, 2026-12-28: "that's uncommon"). */
  climbs?: true;
}

/** Steps of Mountain Goat's hills setting to each 1% of extra distance (core/presets.py seek_distance_ratio). */
export const SEEK_PER_PCT = 2;

/** From this grade a ride type is "more climb tolerant than most" (Stephen, 2026-12-28, of 8%). */
const TOLERANT_PCT = 8;

/** Each ride type's `avoid_bad_surfaces`, where it is not Everyday's 0.25. */
export const SURFACES: Partial<Record<PresetId, number>> = {
  trailmaxxing: 0.1,
  "mountain-goat": 0.1,
  gravel: 0,
  "mountain-bike": 0,
  fast: 0.75,
  "road-bike": 0.9,
  cargo: 0.6,
  tandem: 0.6,
  bikeshare: 0.6,
  rebalance: 0.6,
  "bikeshare-transit": 0.6,
};
/** "Paved only" (core/presets.py PAVED_SURFACE_AVOIDANCE). */
const PAVED = 0.9;

/** A run's wait at a light, and what its trail time counts (core/presets.py WAIT_WEIGHTS, core/run_plan.py TRAIL_WEIGHT). */
const RUN_WAIT = 3;
const RUN_TRAIL = 0.7;
/** The ride types that count heavy traffic (LTS 4) 8 times a busy road, where the others count it twice (core/presets.py exposure_for). */
export const HEAVY_8: readonly PresetId[] = ["trailmaxxing", "tandem", "mountain-bike", "bikeshare", "rebalance", "bikeshare-transit"];

const ofHundred = (weight: number) => t("{n} of 100", { n: Math.round(weight) });
const withPeople = (dials: Dials) => dials.carrying === "people";

function traffic(preset: PresetId, stress: number): Factor {
  // The slider's own words, shorter from 75 up, where they speak of a target distance or go on.
  const line =
    preset === "mass-ride" ? t("The group takes the lane.")
    : preset === "novice" && stress === 100 ? t("Goes far around busy roads.")
    : stress === 100 ? t("The least stressful route.")
    : stress >= 75 && stress <= 80 ? t("Low-stress, unless much longer.")
    : stressWords(stress);
  return { id: "traffic", ...(preset !== "mass-ride" && { graph: true }), name: t("Avoiding traffic"), value: ofHundred(stress), share: stress / 100, line };
}

function hills(preset: PresetId, at: number, stress: number): Factor {
  if (seeksClimbs(preset) && at >= 0) {
    // In words, no number (Stephen, 2026-12-28: "take the number off and put that description on the card"): core/presets.py
    // seek_distance_ratio, but at the top of the traffic slider the calm search decides (lib/dialsPanel.ts SEEK_CALM_NOTE).
    const line = at === 0 ? t("Adds no distance to find climbs.") : stress === 100 ? t("Climbs only choose between equally calm routes.") : t("Will add up to {n}% more distance to find the most climbing.", { n: Math.round(at / SEEK_PER_PCT) });
    return { id: "hills", name: t("Seeking climbs"), share: stress === 100 ? 0 : at / 100, line, climbs: true };
  }
  const grade = hillsGradePosition(at);
  return { id: "hills", graph: true, name: t("Climb tolerance"), value: t("Up to {grade}%", { grade }), share: grade / LT1_GRADE_MAX_PCT, line: grade >= TOLERANT_PCT ? t("More than most riders.") : t("Steeper climbs count extra.") };
}

function surface(preset: PresetId, dials: Dials): Factor {
  const share = dials.paved ? PAVED : (SURFACES[preset] ?? 0.25);
  const line =
    preset === "group-ride" && !dials.paved ? t("Dirt counts more than a busy street.")
    : share === 0 ? t("Gravel and dirt cost nothing extra.")
    : share <= 0.1 ? t("Gravel is fine.")
    : share <= 0.25 ? t("Prefers pavement a little.")
    : share <= 0.6 ? t("Avoids rough surfaces.")
    : share < PAVED ? t("Strongly prefers pavement.")
    : t("Avoids gravel and dirt.");
  return { id: "surface", graph: true, name: t("Smooth pavement"), value: ofHundred(share * 100), share, line };
}

function turns(preset: PresetId, dials: Dials): Factor {
  const seconds = turnSecondsOf(preset, dials);
  const sharp = sharpTurnWeightOf(preset, dials);
  const each = t("Each turn counts as this much more.");
  return { id: "turns", graph: true, name: TURNS_LABEL(), value: t("{n} sec", { n: seconds }), share: seconds / TURN_SECONDS_MAX, line: sharp === 1 || seconds === 0 ? each : `${each} ${t("Sharp turns: {n}× the extra.", { n: sharp })}` };
}

function bends(weight: number): Factor {
  return { id: "bends", graph: true, name: BENDS_LABEL(), value: weight === 0 ? t("Off") : `${weight}×`, share: weight / BEND_WEIGHT_MAX, line: weight === 0 ? t("Bends cost nothing extra.") : t("Each second lost slowing counts as {n}.", { n: weight }) };
}

function waits(weight: number): Factor {
  return { id: "waits", name: t("Waiting at lights and stops"), value: `${weight}×`, share: weight / WAIT_WEIGHT_MAX, line: weight === 1 ? t("No extra weight.") : t("Each minute counts as {n}.", { n: weight }) };
}

/** The factor cards, in one order for every ride type, so two are easy to compare; a walk has none. */
export function rideFactors(preset: PresetId, dials: Dials): Factor[] {
  if (onFoot(preset)) return [];
  if (runs(preset)) return [{ id: "trails", name: t("Trails over streets"), value: `${Math.round((1 - RUN_TRAIL) * 100)}%`, share: 1 - RUN_TRAIL, line: t("Trail time counts this much less.") }, waits(RUN_WAIT)];
  const all = [traffic(preset, dials.stress), hills(preset, dials.hills, dials.stress), surface(preset, dials), turns(preset, dials), ...(offersBends(preset) ? [bends(fitBendWeight(preset, dials.bendWeight) ?? 0)] : [])];
  // Mass Ride's own search (road capacity) weighs no waits.
  return preset === "mass-ride" ? all : [...all, { ...waits(waitWeightOf(preset, dials)), graph: true }];
}

const longBike = () => t("Plans around steps, stiles and narrow gaps.");
const worst = () => t("Goes around the worst junctions where it can.");
const wholeWay = () => t("Compares with riding all the way.");
const live = () => t("Uses live WMATA times if you leave now.");
const docks = () => t("Picks the quickest docks with bikes and spaces.");
const crossings = () => t("Prefers signals for crossing busy roads.");
const roadsOnly = () => t("Roads only, no trails.");

/** What each does besides; a line the rider's own dials would make false is left out. */
const SPECIAL: Partial<Record<PresetId, (dials: Dials) => (string | false)[]>> = {
  default: (d) => [!d.trailsOff && t("Leans toward paths and protected lanes.")],
  novice: () => [t("Treats every road as one level busier."), t("No limit on the detour around heavy traffic."), t("Says where to walk the bike past a busy stretch.")],
  trailmaxxing: (d) => [offersTargetDistance("trailmaxxing", d.stress) && t("Aims for your target distance, if set."), t("Warns if heavy traffic is left.")],
  "road-bike": () => [t("Avoids winding trails.")],
  gravel: (d) => [!d.trailsOff && !d.paved && t("Looks for gravel and dirt, up to a quarter longer.")],
  "mountain-bike": (d) => {
    const trails = !d.trailsOff && !d.paved && d.mtbLevel !== 0;
    return [trails && t("A trail mile counts as half a road mile."), trails && t("Skips trails closed to bikes or marked closed when wet."), d.loop === true && t("Plans a loop unless you turn it off.")];
  },
  "group-ride": () => [t("Takes roads over shared paths and dirt."), worst()],
  "mass-ride": () => [roadsOnly(), t("Prefers roads wide enough for the group."), t("Never against one-way traffic."), worst(), t("Works inside DC only.")],
  fast: (d) => [d.stress <= 10 && t("Takes a busier road if it saves enough time."), t("Avoids winding trails.")],
  ebike: () => [t("Skips ways closed to e-bikes.")],
  cargo: () => [longBike()],
  tandem: () => [longBike()],
  walk: () => [t("Uses sidewalks, paths and crosswalks."), crossings()],
  "walk-transit": () => [t("Compares with walking all the way."), crossings(), live()],
  run: () => [t("Prefers lit ways after dark.")],
  bikeshare: () => [docks()],
  rebalance: () => [t("Moves a bike from a crowded dock to one that needs it.")],
  "bike-transit": () => [wholeWay(), t("Takes your bike aboard, or parks it if not allowed."), live()],
  "bikeshare-transit": () => [wholeWay(), docks(), live()],
};

/** What the ride type does besides, a short sentence each. */
export function rideSpecials(preset: PresetId, dials: Dials): string[] {
  const people = withPeople(dials);
  return [
    (people || HEAVY_8.includes(preset)) && t("Heavy traffic counts 8× a busy road."),
    people && t("Counts light traffic a little too."),
    ...(SPECIAL[preset]?.(dials) ?? []),
    (preset === "ebike" || dials.assist || dials.bike === "ebike") && t("Times the trip at an e-bike's pace."),
    preset !== "mass-ride" && trailsAreOff(preset, dials) && roadsOnly(),
  ].filter((line): line is string => typeof line === "string");
}

export type Way = "road" | "path" | "gravel" | "unrated" | 1 | 2 | 3 | 4;

/**
 * What it plans on, smoothest first (Stephen, 2026-12-28: "what's routed on for instance roads, gravel, and unranked and
 * easy mtb trails"): the graph it takes (core/presets.py variant_for_ride) and its Surface setting. A walk has none.
 */
export function rideWays(preset: PresetId, dials: Dials): Way[] {
  if (onFoot(preset)) return [];
  if (trailsAreOff(preset, dials)) return ["road"];
  if (dials.paved || preset === "road-bike") return ["road", "path"];
  const ways: Way[] = ["road", "path", "gravel"];
  // Their off-road graph has the easy and unrated trails open (OFFROAD_PRESETS).
  if (preset === "gravel" || preset === "mountain-goat") return [...ways, 1, "unrated"];
  // With a motor it is the e-bike graph, which has no mountain-bike trails.
  const level = dials.assist ? 0 : levelOf(surfaceOf(preset, dials));
  if (level === 0) return ways;
  // Mountain Bike counts an unrated trail as level 2 (core/mtb.py).
  const unrated = preset !== "mountain-bike" || level >= 2;
  return [...ways, 1, ...(unrated ? (["unrated"] as const) : []), ...([2, 3, 4] as const).filter((n) => n <= level)];
}

/** Whether its Surface setting can add mountain-bike trails it does not ride now. */
export const canAddTrails = (preset: PresetId, dials: Dials) => offersTrails(preset) && !dials.assist && !trailsAreOff(preset, dials) && !rideWays(preset, dials).includes(1);

export function wayName(way: Way): string {
  if (way === "road") return t("Roads");
  if (way === "path") return t("Paths");
  if (way === "gravel") return t("Gravel and dirt");
  if (way === "unrated") return t("Unrated MTB trails");
  if (way === 1) return t("Easy MTB trails");
  return t("Level {n} MTB trails", { n: way });
}
