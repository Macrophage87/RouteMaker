/**
 * What each ride type puts first, for the (i) on its tile in Plan (Stephen, 2026-12-28: "add an info box to all of them
 * that explains what's prioritized in each"): a few short lines, the most important first. They say what
 * core/presets.py sets for the ride type; where its hills slider starts is read from STARTS, so it cannot drift.
 */
import { BIKESHARE_HILLS, STARTS, hillsGradePosition } from "./dials.ts";
import { t } from "./i18n.ts";
import type { RideId } from "./presets.ts";

const climbs = (hills: number) => t("Gentle climbs, up to {grade}%", { grade: hillsGradePosition(hills) });
const quiet = () => t("Quiet streets and paths, even if slower");
const calm = () => t("Calm roads and paths, even if longer");
const balanced = () => t("Quiet roads, if not much longer");
const smooth = () => t("Smooth pavement");
const noBarriers = () => t("No narrow barriers");
const fewerTurns = () => t("Fewer turns");
const soonest = () => t("Getting there soonest");
const docks = () => t("Quickest docks with bikes and spaces");
const onFoot = () => t("Sidewalks, paths and crosswalks");

const PRIORITIES: Record<RideId, () => string[]> = {
  default: () => [quiet(), climbs(STARTS.default.hills)],
  novice: () => [t("Avoiding heavy traffic, however far"), climbs(STARTS.novice.hills)],
  trailmaxxing: () => [t("The least traffic stress, even if longer"), t("Your target distance, if set"), climbs(STARTS.trailmaxxing.hills)],
  "road-bike": () => [t("Pavement, not gravel or dirt"), t("Fewer stops and sharp turns"), balanced(), climbs(STARTS["road-bike"].hills)],
  gravel: () => [t("Gravel and dirt, up to a quarter longer"), quiet(), climbs(STARTS.gravel.hills)],
  "mountain-bike": () => [t("Trails at your level"), t("Calm roads to link them")],
  "mountain-goat": () => [t("Climbs worth the detour, up to half again as long"), balanced()],
  "group-ride": () => [balanced(), t("Roads over shared paths and dirt"), t("Fewer turns and stops"), climbs(STARTS["group-ride"].hills)],
  "mass-ride": () => [t("Roads, never trails"), t("The flattest streets"), fewerTurns()],
  fast: () => [t("The most direct way, whatever the traffic"), smooth()],
  ebike: () => [t("Ways open to e-bikes"), quiet(), t("A direct way over hills")],
  cargo: () => [quiet(), noBarriers(), climbs(STARTS.cargo.hills), smooth()],
  tandem: () => [calm(), noBarriers(), fewerTurns(), climbs(STARTS.tandem.hills)],
  walk: () => [onFoot()],
  "walk-transit": () => [soonest(), onFoot()],
  run: () => [t("Trails, paths and quiet streets"), t("Fewer traffic lights"), t("Lit ways after dark")],
  bikeshare: () => [docks(), calm(), climbs(BIKESHARE_HILLS.classic)],
  "bikeshare:ebike": () => [docks(), calm(), climbs(BIKESHARE_HILLS.ebike)],
  "bike-transit": () => [soonest(), t("Stations a bike can get into"), quiet()],
  "bike-transit:ebike": () => [soonest(), t("Stations a bike can get into"), quiet()],
  "bikeshare-transit": () => [soonest(), calm()],
  "bikeshare-transit:ebike": () => [soonest(), calm()],
  rebalance: () => [t("Moving bikes to docks that need them"), calm(), climbs(BIKESHARE_HILLS.classic)],
  "rebalance:ebike": () => [t("Moving bikes to docks that need them"), calm(), climbs(BIKESHARE_HILLS.ebike)],
  "Roads over shared paths and dirt": "Calles antes que senderos compartidos y tierra",
};

/** Its priorities; `people` is Cargo with passengers. */
export function ridePriorities(id: RideId, people = false): string[] {
  return people ? [t("Paths and protected lanes, even if longer"), ...PRIORITIES.cargo().slice(1)] : PRIORITIES[id]();
}
