/**
 * The nearest stations to take a bike from or return one to (OWNER-DECISIONS 466, 466a), as plain
 * functions so they can be tested without a browser.
 *
 * Picking up (undocking), three stations that are at least 3/4 full; dropping off (docking),
 * three that are at most 1/4 full. The list comes from the API (POST /api/bikeshare/stations,
 * `core.bikeshare.nearby_stations`), from the operator's live feed alone: nothing is kept, and
 * the rider chooses. Once both ends are placed the stations on the rider's way come first (the
 * owner, 2026-10-11): each is ranked by its walk plus the extra riding it adds, and its label
 * says so in words, "on your way" or "adds 0.1 mi (160 m) of riding", never by colour or an
 * arrow alone. The words are generic ("Nearby stations"): no programme name, no mark.
 */
import type { Dials } from "./dials.ts";
import { formatStationDistance } from "./format.ts";
import type { LonLat } from "./geo.ts";
import { tEs } from "./i18n.ts";
import { usesBikeshare, type PresetId } from "./presets.ts";

export type StationAction = "pickup" | "dropoff";

/** One station of the list (core.api.NearbyStationOut). */
export interface NearbyStation {
  station_id: string;
  name: string;
  lon: number;
  lat: number;
  /** Bikes as a percentage of bikes and free docks. */
  percent_full: number;
  /** Straight line from the point, in metres. */
  distance_m: number;
  bikes: number;
  /** Null where the feed does not tell them apart. */
  ebikes: number | null;
  docks: number;
  /** The riding the station adds, straight-line metres; null (or absent) without the trip's other end. */
  extra_m?: number | null;
  /** It adds under 165 ft (50 m) of riding; null (or absent) without the trip's other end. */
  on_the_way?: boolean | null;
}

/** The answer (core.api.NearbyStationsOut). */
export interface NearbyStationsAnswer {
  action: StationAction;
  availability: "live" | "stale" | "unknown";
  /** False: we have no live counts of the system (Richmond's), so there is never a list. Absent from an older server. */
  counts_published?: boolean;
  stations: NearbyStation[];
  credit: string;
}

/** "0.2 mi (320 m)": the one formatter of units is lib/format.ts. */
export const stationDistance = formatStationDistance;

/**
 * The counts in words, the map's dock label said (v0.7.0, lib/bikeshareDocks.ts): "7 classic, 2 e-bikes,
 * 2 open docks". `bikes` counts e-bikes too.
 */
export function stationCounts(station: Pick<NearbyStation, "bikes" | "ebikes" | "docks">): string {
  return countsOf(station).join(", ");
}

function countsOf({ bikes, ebikes, docks }: Pick<NearbyStation, "bikes" | "ebikes" | "docks">): string[] {
  const open = docks === 1 ? tEs("{n} open dock", { n: 1 }) : tEs("{n} open docks", { n: docks });
  if (ebikes === null) return [bikes === 1 ? tEs("{n} bike", { n: 1 }) : tEs("{n} bikes", { n: bikes }), open];
  return [
    tEs("{n} classic", { n: Math.max(0, bikes - ebikes) }),
    ebikes === 1 ? tEs("{n} e-bike", { n: 1 }) : tEs("{n} e-bikes", { n: ebikes }),
    open,
  ];
}

const fullWords = (percent: number) => tEs("{n}% full", { n: Math.round(percent) });

/** Why a station sits where it does in the list, in words: "on your way", "adds 0.1 mi (160 m) of riding", or null without the trip's other end. */
export function wayWords(station: Pick<NearbyStation, "extra_m" | "on_the_way">): string | null {
  if (station.on_the_way === true) return tEs("on your way");
  if (station.on_the_way === false && typeof station.extra_m === "number") {
    return tEs("adds {distance} of riding", { distance: stationDistance(station.extra_m) });
  }
  return null;
}

/**
 * What a screen reader hears for one station, and what its button says: "Station name, 82% full: 7 classic,
 * 2 e-bikes, 2 open docks, 0.2 mi (320 m)", and, once both ends are placed, ", on your way" or ", adds 0.1 mi
 * (160 m) of riding".
 */
export function stationLabel(
  station: Pick<NearbyStation, "name" | "percent_full" | "bikes" | "ebikes" | "docks" | "distance_m" | "extra_m" | "on_the_way">,
): string {
  const base = `${station.name}, ${fullWords(station.percent_full)}: ${stationCounts(station)}, ${stationDistance(station.distance_m)}`;
  const why = wayWords(station);
  return why ? `${base}, ${why}` : base;
}

/** The same facts apart, as its button shows them under the name: a fact a cell. */
export function stationFacts(station: NearbyStation): string[] {
  const why = wayWords(station);
  return [fullWords(station.percent_full), ...countsOf(station), stationDistance(station.distance_m), ...(why ? [why] : [])];
}

/** The section's heading. */
export function stationsHeading(action: StationAction): string {
  return action === "pickup" ? tEs("Nearby stations to pick up a bike") : tEs("Nearby stations to return a bike");
}

/** The one line that says what the list is; the status line says its order. */
export function stationsLede(action: StationAction): string {
  return action === "pickup" ? tEs("At least 3/4 full, so likely a bike.") : tEs("At most 1/4 full, so likely a space.");
}

/** What the status line says once a list has loaded. */
export function stationsListed(count: number, directed: boolean): string {
  if (count === 1) return directed ? tEs("1 station, on your way first.") : tEs("1 station, nearest first.");
  return directed ? tEs("{count} stations, on your way first.", { count }) : tEs("{count} stations, nearest first.", { count });
}

/** Said when the list is empty, or could not be had. */
export function stationsEmpty(action: StationAction, availability: NearbyStationsAnswer["availability"]): string {
  if (availability === "unknown") return tEs("Station counts are unavailable right now.");
  return action === "pickup"
    ? tEs("No station nearby is at least 3/4 full right now.")
    : tEs("No station nearby is at most 1/4 full right now.");
}

/** The reading's age, said once under a list. */
export function stationsFreshness(availability: NearbyStationsAnswer["availability"]): string {
  return availability === "stale"
    ? tEs("Not live: counts are a minute or two old.")
    : tEs("Live counts, about a minute old at most.");
}

/** What is said when a station is chosen, or the choice is cleared. */
export function chosenSaid(action: StationAction, station: NearbyStation | null): string {
  if (action === "pickup") return station ? tEs("{station} chosen for the pick-up.", { station: station.name }) : tEs("The pick-up station is chosen for you again.");
  return station ? tEs("{station} chosen for the drop-off.", { station: station.name }) : tEs("The drop-off station is chosen for you again.");
}

// --- Choosing one ---------------------------------------------------------------

/** A station the rider chose, and the point it was chosen for: moving that point forgets it. */
export interface Pin {
  id: string;
  name: string;
  at: LonLat;
}

export interface Pins {
  pickup?: Pin;
  dropoff?: Pin;
}

function samePoint(a: LonLat, b: LonLat | undefined): boolean {
  return b !== undefined && a[0] === b[0] && a[1] === b[1];
}

/**
 * The pins that still hold: the start and end unmoved, on Bikeshare. A Rebalance Ride has the start alone and its
 * drop-off is chosen at the pick-up dock (2026-11-07, lib/rebalanceDock.ts): its pick-up pin alone.
 */
export function activePins(preset: PresetId, points: readonly LonLat[], pins: Pins): Pins {
  if (!usesBikeshare(preset)) return {};
  const active: Pins = {};
  if (pins.pickup && samePoint(pins.pickup.at, points[0])) active.pickup = pins.pickup;
  if (pins.dropoff && preset !== "rebalance" && points.length >= 2 && samePoint(pins.dropoff.at, points[points.length - 1])) {
    active.dropoff = pins.dropoff;
  }
  return active;
}

/** The dials a plan is sent with: the chosen stations added, or none. Never in the link. */
export function withStations(dials: Dials, pins: Pins): Dials {
  const { pickupStation: _p, dropoffStation: _d, ...rest } = dials;
  return {
    ...rest,
    ...(pins.pickup ? { pickupStation: pins.pickup.id } : {}),
    ...(pins.dropoff ? { dropoffStation: pins.dropoff.id } : {}),
  };
}

/**
 * The trip's other end, which a list is ranked toward: the destination (or first stop) for the pick-up list and
 * the start (or last stop) for the drop-off list; null until both are placed (the list is then by distance).
 */
export function listToward(action: StationAction, points: readonly LonLat[]): LonLat | null {
  if (points.length < 2) return null;
  // With stops (v0.22.0), toward the trip's own other end: the first stop from the start, the last stop from the end.
  return action === "pickup" ? points[1]! : points[points.length - 2]!;
}

/** Which points the lists are for: the start (pick-up) once placed, and the end (drop-off) once a second is. */
export function listPoint(action: StationAction, points: readonly LonLat[]): LonLat | null {
  if (action === "pickup") return points.length >= 1 ? points[0]! : null;
  return points.length >= 2 ? points[points.length - 1]! : null;
}

/** Whether there are stations to choose from: not where the plan's system has no live counts to list them by. */
export function hasStationLists(plan: { counts_published?: boolean } | null): boolean {
  return plan?.counts_published !== false;
}
