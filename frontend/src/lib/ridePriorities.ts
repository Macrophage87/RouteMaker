/**
 * What a ride type weighs, for the (i) on its tile in Plan (Stephen, 2026-12-28: "have cards to show how it weights each
 * of the various factors on a trip and any special additions"): a card per factor, with its real number, that
 * number as a bar on its own scale ("graphical weights are also needed"), then what the ride type does besides. Read from the dials it starts at, so an own ride type's cards are its
 * own. The figures are core/presets.py's (tests/test_presets.py holds the ones written here to it).
 */
import { CARRYINGS, LT1_GRADE_MAX_PCT, LT1_GRADE_MIN_PCT, WAIT_WEIGHT_MAX, hillsGradePosition, offersStopsAndTurns, seeksClimbs, sharpTurnWeightOf, showsFewerTurns, stressWords, trailsAreOff, waitWeightOf, type Dials } from "./dials.ts";
import { t } from "./i18n.ts";
import { onFoot, runs, type PresetId, type RideId } from "./presets.ts";

export interface Factor {
  name: string;
  /** The weight itself, as the planner uses it: "70 / 100", "8%", "30 s", "3×". */
  value: string;
  /** The same weight on its own scale, 0 to 1, for the bar. */
  share: number;
  line: string;
}

/** The turn charges in seconds (core/presets.py CALM_MANEUVER_PENALTY_S and HIGH_MANEUVER_PENALTY_S). */
const TURN_S = 15;
const FEWER_TURNS_S = 30;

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

const ofHundred = (weight: number) => `${Math.round(weight)} / 100`;

function traffic(preset: PresetId, stress: number): Factor {
  // The slider's own words, but at its top they speak of a target distance, which is Trailmaxxing's.
  const line = preset === "mass-ride" ? t("The group takes the lane.") : preset === "novice" && stress === 100 ? t("Goes far around busy roads.") : stressWords(stress);
  return { name: t("Avoiding traffic"), value: ofHundred(stress), share: stress / 100, line };
}

function hills(preset: PresetId, at: number): Factor {
  if (seeksClimbs(preset) && at > 10) return { name: t("Seeking climbs"), value: ofHundred(at), share: at / 100, line: t("Looks for long, steady climbs.") };
  const grade = hillsGradePosition(at);
  return { name: t("Avoiding hills"), value: `${grade}%`, share: (LT1_GRADE_MAX_PCT - grade) / (LT1_GRADE_MAX_PCT - LT1_GRADE_MIN_PCT), line: t("Climbs past {grade}% count extra.", { grade }) };
}

function surface(preset: PresetId, dials: Dials): Factor {
  const share = dials.paved ? PAVED : (SURFACES[preset] ?? 0.25);
  const line =
    share === 0 ? t("Gravel and dirt cost nothing extra.")
    : share <= 0.1 ? t("Gravel is fine.")
    : share <= 0.25 ? t("Prefers pavement a little.")
    : share <= 0.6 ? t("Avoids rough surfaces.")
    : share < PAVED ? t("Strongly prefers pavement.")
    : t("Avoids gravel and dirt wherever it can.");
  return { name: t("Smooth pavement"), value: ofHundred(share * 100), share, line };
}

function turns(preset: PresetId, dials: Dials): Factor {
  const seconds = dials.fewerTurns === true || (offersStopsAndTurns(preset) && !showsFewerTurns(preset)) ? FEWER_TURNS_S : TURN_S;
  const sharp = sharpTurnWeightOf(preset, dials);
  const each = t("Added for each turn.");
  return { name: t("Fewer turns"), value: `${seconds} s`, share: seconds / FEWER_TURNS_S, line: sharp === 1 ? each : `${each} ${t("Sharp turns count {n}×.", { n: sharp })}` };
}

function waits(preset: PresetId, dials: Dials): Factor {
  const weight = waitWeightOf(preset, dials);
  return { name: t("Shorter waits"), value: `${weight}×`, share: weight / WAIT_WEIGHT_MAX, line: weight === 1 ? t("A wait counts as its real time.") : t("Each minute waited counts as {n}.", { n: weight }) };
}

/** The factor cards, in one order for every ride type, so two are easy to compare; none on foot, which has no dials. */
export function rideFactors(preset: PresetId, dials: Dials): Factor[] {
  if (onFoot(preset) || runs(preset)) return [];
  return [traffic(preset, dials.stress), hills(preset, dials.hills), surface(preset, dials), turns(preset, dials), waits(preset, dials)];
}

const longBike = () => t("Plans around steps, stiles and narrow gaps.");
const worst = () => t("Goes around the worst junctions where it can.");
const wholeWay = () => t("Compares riding the whole way with trains and buses.");
const live = () => t("Uses live WMATA times if you leave now.");
const docks = () => t("Picks the quickest docks with bikes and spaces.");
const crossings = () => t("Prefers signals for crossing busy roads.");

const SPECIAL: Partial<Record<PresetId, () => string[]>> = {
  default: () => [t("Leans toward paths and protected lanes.")],
  novice: () => [t("Treats every road as one level busier."), t("No limit on the detour around heavy traffic."), t("Says where to walk the bike past a busy stretch.")],
  trailmaxxing: () => [t("Aims for your target distance, if set."), t("Warns of any heavy traffic left.")],
  "road-bike": () => [t("Avoids winding trails.")],
  gravel: () => [t("Looks for gravel and dirt, up to a quarter longer."), t("Rides easy mountain-bike trails.")],
  "mountain-bike": () => [t("A trail mile counts as half a road mile."), t("Keeps to trails at your level."), t("Skips trails closed to bikes or when wet."), t("Plans a loop unless you turn it off.")],
  "mountain-goat": () => [t("Goes up to half again as long for a climb.")],
  "group-ride": () => [t("Moves off shared paths and dirt onto quiet roads."), worst()],
  "mass-ride": () => [t("Roads only, no trails."), t("Never against one-way traffic."), worst(), t("Works inside DC only.")],
  fast: () => [t("Takes a busier road only if it saves enough time."), t("Avoids winding trails.")],
  ebike: () => [t("Skips ways closed to e-bikes."), t("Times the trip at an e-bike's pace.")],
  cargo: () => [longBike()],
  tandem: () => [longBike()],
  walk: () => [t("Uses sidewalks, paths and crosswalks."), crossings()],
  "walk-transit": () => [t("Compares walking the whole way with trains and buses."), crossings(), live()],
  run: () => [t("Prefers trails and paths to streets."), t("Looks for fewer traffic lights."), t("Prefers lit ways after dark.")],
  bikeshare: () => [docks()],
  rebalance: () => [t("Moves a bike from a crowded dock to one that needs it.")],
  "bike-transit": () => [wholeWay(), t("Uses only stations a bike can get into."), live()],
  "bikeshare-transit": () => [wholeWay(), docks(), live()],
};

/** What the ride type does besides, a short sentence each. */
export function rideSpecials(id: RideId, preset: PresetId, dials: Dials): string[] {
  const people = dials.carrying === CARRYINGS[1].id;
  return [
    ...(people ? [t("Counts even light traffic, for paths first.")] : []),
    ...(SPECIAL[preset]?.() ?? []),
    ...(id.endsWith(":ebike") ? [t("Times the trip at an e-bike's pace.")] : []),
    ...(preset !== "mass-ride" && trailsAreOff(preset, dials) ? [t("Roads only, no trails.")] : []),
  ];
}
