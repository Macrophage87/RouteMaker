/**
 * Which ride types make sense where the trip starts (the owner, 2026-12-23: "Hide options that wouldn't make sense
 * like bikeshare where there isn't one"): bikeshare ones only where a bikeshare routing uses is, transit ones only
 * in reach of a station or bus stop the planner has.
 *
 * Where they are comes from GET /api/coverage (`properties.ride_types`, core/ride_places.py), the same for everyone,
 * and is compared here, on the device: the rider's place is never sent for this. Not loaded, not read, or no place to
 * judge by: nothing is hidden. A list never leaves out the ride type in use (`offered`), and a saved, shared or default
 * choice is never changed.
 *
 * One small store with listeners, so every list of ride types sees the same without passing it through the app.
 */
import { useRef, useSyncExternalStore } from "react";
import type { LonLat } from "./geo.ts";
import { partsOf, type RideId } from "./presets.ts";

/** Rows of squares as runs: {"1945": [-3853, 12]} is twelve squares from x -3853 in row 1945. */
type Rows = Readonly<Record<string, readonly number[]>>;

export interface RidePlaces {
  bikeshare: readonly (readonly number[])[] | null;
  /** Those whose docks say how full they are, which Rebalance Ride needs. */
  rebalance: readonly (readonly number[])[] | null;
  /** Where a station or a bus stop is a bike ride away, and where either is a walk away. */
  transit: { step: number; rail: Rows; bus: Rows; walk: Rows } | null;
}

/** What is there: true too where it is not known. */
export interface Here {
  bikeshare: boolean;
  rebalance: boolean;
  /** In reach by bike. */
  rail: boolean;
  bus: boolean;
  /** Either in reach on foot. */
  walkTransit: boolean;
}

const isRows = (value: unknown): value is Rows => typeof value === "object" && value !== null && Object.values(value).every((row) => Array.isArray(row));

/** GET /api/coverage's `properties.ride_types`; a part missing or not understood is null (hide nothing for it). */
export function parseRidePlaces(properties: Record<string, unknown> | null | undefined): RidePlaces {
  const raw = (properties?.ride_types ?? {}) as { bikeshare?: unknown; rebalance?: unknown; transit?: { step?: unknown; rail?: unknown; bus?: unknown; walk?: unknown } };
  const boxes = (value: unknown) => (Array.isArray(value) && value.every((box) => Array.isArray(box) && box.length === 4) ? value : null);
  const transit = raw.transit;
  return {
    bikeshare: boxes(raw.bikeshare),
    // An older server's one system had counts.
    rebalance: boxes(raw.rebalance ?? raw.bikeshare),
    transit:
      transit && typeof transit.step === "number" && transit.step > 0 && isRows(transit.rail) && isRows(transit.bus) && isRows(transit.walk)
        ? { step: transit.step, rail: transit.rail, bus: transit.bus, walk: transit.walk }
        : null,
  };
}

function inRows(rows: Rows, step: number, [lon, lat]: LonLat): boolean {
  const x = Math.floor(lon / step);
  const row = rows[String(Math.floor(lat / step))] ?? [];
  for (let i = 0; i + 1 < row.length; i += 2) if (x >= row[i] && x < row[i] + row[i + 1]) return true;
  return false;
}

export function whatIsAt(places: RidePlaces | null, at: LonLat | null): Here {
  const { bikeshare = null, rebalance = null, transit = null } = places ?? {};
  if (!at) return { bikeshare: true, rebalance: true, rail: true, bus: true, walkTransit: true };
  const inBoxes = (boxes: RidePlaces["bikeshare"]) => !boxes || boxes.some(([w, s, e, n]) => at[0] >= w && at[0] <= e && at[1] >= s && at[1] <= n);
  return {
    bikeshare: inBoxes(bikeshare),
    rebalance: inBoxes(rebalance),
    rail: !transit || inRows(transit.rail, transit.step, at),
    bus: !transit || inRows(transit.bus, transit.step, at),
    walkTransit: !transit || inRows(transit.walk, transit.step, at),
  };
}

/** Whether a ride type makes sense there. */
export function makesSense(ride: RideId, here: Here): boolean {
  const id = partsOf(ride).preset;
  if (id === "bikeshare") return here.bikeshare;
  if (id === "rebalance") return here.rebalance;
  if (id === "bike-transit") return here.rail || here.bus;
  if (id === "walk-transit") return here.walkTransit;
  return id !== "bikeshare-transit" || (here.bikeshare && (here.rail || here.bus));
}

/** The ride types of a list that make sense there; the one in use (`keep`) always. */
export function offered<Id extends RideId>(ids: readonly Id[], here: Here, keep?: RideId | string | null): Id[] {
  return ids.filter((id) => id === keep || makesSense(id, here));
}

let places: RidePlaces | null = null;
let spot: () => LonLat | null = () => null;
const listeners = new Set<() => void>();
/** One object for each answer, so a list is drawn again only when the answer changes. */
const answers = new Map<string, Here>();

function hereNow(): Here {
  const here = whatIsAt(places, places && spot());
  const key = `${here.bikeshare}${here.rebalance}${here.rail}${here.bus}${here.walkTransit}`;
  if (!answers.has(key)) answers.set(key, here);
  return answers.get(key)!;
}

export function setRidePlaces(next: RidePlaces | null): void {
  places = next;
  lookAgain();
}

/** How to read the place to judge by, as it is when a list is drawn: the trip's start, else the rider, else the map's middle. */
export function setRideSpot(read: () => LonLat | null): void {
  spot = read;
}

/** That place, now; null before the app says how to read it. */
export const rideSpot = (): LonLat | null => spot();

/** Asks again, for a list that opens without the app drawing it anew (Plan's dialog): the start may have moved since. */
export function lookAgain(): void {
  for (const listener of listeners) listener();
}

const subscribe = (listener: () => void) => {
  listeners.add(listener);
  return () => void listeners.delete(listener);
};

/** What is at the trip's start. While `open` it stays what it was when the list opened, so nothing moves under a finger. */
export function useRidePlaces(open = false): Here {
  const now = useSyncExternalStore(subscribe, hereNow, hereNow);
  const held = useRef({ open, here: now });
  if (!open || !held.current.open) held.current = { open, here: now };
  return held.current.here;
}
