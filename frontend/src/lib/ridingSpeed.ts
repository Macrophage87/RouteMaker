/**
 * The rider's own riding speed (the owner, 2026-10-27: "Some people who ride much faster than the defaults
 * would like to be able to override the speed as an advanced feature").
 *
 * A slider on Plan's main page (the owner, 2027-01-01) and in the ride settings: the ride type's own pace (the default),
 * or a speed on the flat from `SPEED_MIN_MPH` to `SPEED_MAX_MPH`. The route is then chosen and timed at it (the API's
 * `cycling_speed_kmh`, core presets.rider_speed): distance costs a faster rider less time and each stop and turn more, so
 * the route may have fewer of them, and the time, the arrival clock and the ride's to-go times follow. Mass Ride keeps its speed band and a
 * share bike its own pace; the API ignores the speed there.
 *
 * Moved, it holds for this trip only. Each ride type's default is kept in this browser and the account's settings
 * ("speeds", lib/accountSettings.ts), and changes only by the signed-in rider's Make default for this ride type (the owner, 2027-01-02:
 * "Keeping a new speed saved should be a deliberate choice, not something done automatically"). Never in a plan link, which the reader's page plans again at their own speed; a saved
 * route or route post keeps the times it was planned with.
 */
import type { Dials } from "./dials.ts";
import type { PresetId, RideId } from "./presets.ts";
import { KMH_PER_MPH, formatSpeed, formatSpeedOneUnit } from "./format.ts";
import { browserStore, type KeyValueStore } from "./accessMode.ts";
import { t } from "./i18n.ts";

/** One speed for every ride type, as kept before each had its own (RidingSpeeds.all): read, no longer set. */
export const SPEED_STORAGE_KEY = "routemaker.speed";
export const SPEEDS_STORAGE_KEY = "routemaker.speeds";
/** The picker's range, whole mph: below the slowest ride type's pace is not "faster", and 30 mph is a fast pack. */
export const SPEED_MIN_MPH = 6;
export const SPEED_MAX_MPH = 30;
/**
 * What the key holds once the rider picked the ride type's own again: kept, not removed, so the account's
 * settings carry `speed: null` and another signed-in device goes back too instead of putting its own back.
 */
export const SPEED_OWN = "own";

/** Whole mph in the picker's range, or null for anything else (the ride type's own). */
export function speedOf(value: unknown): number | null {
  const mph = typeof value === "string" && value.trim() !== "" ? Number(value) : value;
  if (typeof mph !== "number" || !Number.isInteger(mph) || mph < SPEED_MIN_MPH || mph > SPEED_MAX_MPH) return null;
  return mph;
}

/** The kept "all ride types" setting: the speed, null once set back to the ride type's own, undefined when never set. */
export function speedSetting(raw: string | null): number | null | undefined {
  if (raw === null) return undefined;
  if (raw === SPEED_OWN) return null;
  return speedOf(raw) ?? undefined;
}

/**
 * The rider's speeds by ride type, each kept on its own (2027-01-01: a road bike and a cargo bike are not ridden at one
 * speed); null is a ride type set back to its own. Keyed as the ride types are
 * picked (RideId), so Own E-bike + transit has its own. `all` is the one speed kept for every ride type before that: a ride
 * type not set since still goes by it, so a speed set then plans the same routes.
 */
export interface RidingSpeeds {
  all: number | null;
  by: Readonly<Record<string, number | null>>;
}

/** The speeds by ride type in a stored or answered value; what is not one is left out. */
export function speedsOf(value: unknown): Record<string, number | null> {
  const out: Record<string, number | null> = {};
  if (!value || typeof value !== "object" || Array.isArray(value)) return out;
  for (const [id, mph] of Object.entries(value)) if (/^[a-z][a-z0-9-]{0,31}(:[a-z]{1,16})?$/.test(id) && (mph === null || speedOf(mph) !== null)) out[id] = mph === null ? null : speedOf(mph);
  return out;
}

/** The kept speeds by ride type, or undefined where none was ever set. */
export function speedsSetting(raw: string | null): Record<string, number | null> | undefined {
  if (raw === null) return undefined;
  try {
    return speedsOf(JSON.parse(raw));
  } catch {
    return undefined;
  }
}

export function readSpeeds(store: KeyValueStore | null = browserStore()): RidingSpeeds {
  try {
    return { all: speedOf(store?.getItem(SPEED_STORAGE_KEY) ?? null), by: speedsSetting(store?.getItem(SPEEDS_STORAGE_KEY) ?? null) ?? {} };
  } catch {
    return { all: null, by: {} };
  }
}

/** A ride type's speed in mph, or null for its own. */
export const speedFor = (speeds: RidingSpeeds, ride: RideId): number | null => (ride in speeds.by ? speeds.by[ride] : speeds.all);

/** The speeds with one ride type's set (null: back to its own), kept on this device. */
export function keepSpeed(speeds: RidingSpeeds, ride: RideId, mph: number | null, store: KeyValueStore | null = browserStore()): RidingSpeeds {
  const by = { ...speeds.by, [ride]: mph };
  try {
    // Over what is kept now: another tab may have set another ride type.
    store?.setItem(SPEEDS_STORAGE_KEY, JSON.stringify({ ...readSpeeds(store).by, [ride]: mph }));
  } catch {
    // Not kept: it holds for this visit.
  }
  return { ...speeds, by };
}

/** The speed moved to for this trip, on one ride type: null is the ride type's own. Never stored. */
export interface TripSpeed {
  ride: RideId;
  mph: number | null;
}

/** The speed a ride type is planned at: this trip's where it was moved, else the ride type's default. */
export const speedInUse = (speeds: RidingSpeeds, trip: TripSpeed | null, ride: RideId): number | null => (trip?.ride === ride ? trip.mph : speedFor(speeds, ride));

/** Mph as the API's km/h, to a tenth. */
export const speedKmh = (mph: number): number => Math.round(mph * KMH_PER_MPH * 10) / 10;

/** The dials a plan is sent with: the rider's speed added, or none (the ride type's own). Never in the link. */
export function withSpeed(dials: Dials, mph: number | null): Dials {
  const { ridingSpeedKmh: _ignored, ...rest } = dials;
  return mph === null ? rest : { ...rest, ridingSpeedKmh: speedKmh(mph) };
}

/** The control's state and its change, as App hands it to the ride settings. */
export interface RidingSpeedControl {
  mph: number | null;
  /** The default it starts from: null is the ride type's own. */
  saved: number | null;
  /** For this trip only. */
  onChange: (mph: number | null) => void;
  /** Makes a speed the ride type's default; not given signed out. */
  onSave?: (mph: number | null) => void;
}

/** Whether a ride type takes the rider's speed: not Mass Ride (its speed band) nor a share bike (core presets.rider_speed). */
export function takesRiderSpeed(preset: PresetId): boolean {
  return !["mass-ride", "bikeshare", "rebalance", "bikeshare-transit", "walk", "walk-transit", "run"].includes(preset);
}

/**
 * The flat pace each ride type plans at, km/h, where it is not 18 (the planner's: core presets.planning_speed_kmh;
 * tests/test_presets.py holds the two together). With electric assist, where it takes it, `ASSIST_KMH`.
 */
const OWN_KMH: Partial<Record<PresetId, number>> = { "road-bike": 25, ebike: 24, tandem: 21, trailmaxxing: 20, "group-ride": 20, "mountain-goat": 20, gravel: 20, "mountain-bike": 16, cargo: 14 };
const ASSIST_KMH: Partial<Record<PresetId, number>> = { cargo: 18, "bike-transit": 24 };

/** The ride type's own speed, in whole mph: where the slider starts. */
export function ownSpeedMph(preset: PresetId, assist: boolean): number {
  return Math.round(((assist ? ASSIST_KMH[preset] : undefined) ?? OWN_KMH[preset] ?? 18) / KMH_PER_MPH);
}

/**
 * The Riding speed slider (the owner, 2026-11-21: "Maybe put speed on a slider too"; "Start around 6, there are some
 * very slow cargo bikes"), by whole mph. Not set, it stands at the ride type's own speed;
 * moved back there, it is the ride type's own again. Named under it: the rider's default, else the ride type's own.
 */
export function speedSliderView(mph: number | null, own: number, saved: number | null = null): {
  min: number;
  max: number;
  step: number;
  words: string;
  spoken?: string;
  ends: [string, string, string];
  disabled: boolean;
  how: string;
} {
  return {
    min: SPEED_MIN_MPH,
    max: SPEED_MAX_MPH,
    step: 1,
    words: formatSpeed(speedKmh(mph ?? own)),
    // The name under the slider is not read out, so the value says it.
    spoken: mph === null ? `${t("Ride type's")}: ${formatSpeed(speedKmh(own))}` : mph === saved ? savedWords(saved, own) : undefined,
    ends: [formatSpeedOneUnit(SPEED_MIN_MPH), `${t(saved === null ? "Ride type's" : "Default")}: ${formatSpeedOneUnit(saved ?? own)}`, formatSpeedOneUnit(SPEED_MAX_MPH)],
    disabled: false,
    how: SPEED_HINT(),
  };
}

/** A ride type's default in words, as it is said once made. */
export const savedWords = (saved: number | null, own: number): string => `${t("Default")}: ${formatSpeed(speedKmh(saved ?? own))}`;

export const SPEED_LABEL = (): string => t("Riding speed");
export const SPEED_HINT = (): string => t("Your usual pace on the flat. The faster it is, the more time each stop costs, so your route may have fewer.");
