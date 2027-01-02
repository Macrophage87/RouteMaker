/**
 * Trips over 124 mi (the owner, 2027-01-02), planned on the server while the page may be closed (core/long_trips.py): the
 * calls, who may start one, and its words. Loaded on first use, with Plan's card (app/LongTripCard.tsx) and Load route's
 * rows: nothing here runs until the planner answers `very_long`, or a signed-in rider opens Load route.
 *
 * A trip starts and ends only at places the rider picked, their Home or a favorite, never at their live location
 * (`startRefusal`). The words are Plan's, in English and Spanish (tEs).
 */
import { LONGEST_M } from "./api.ts";
import { daysLeft } from "./drafts.ts";
import { FEET_PER_METRE, formatClimbOneUnit, formatDuration, formatRoughOneUnit } from "./format.ts";
import { haversineM, type LonLat } from "./geo.ts";
import { locale, tEs } from "./i18n.ts";
import { presetSaid, rideIdOf, type PresetId } from "./presets.ts";
import { defaultRouteName, type SavedRoute } from "./savedRoutes.ts";
import { csrfFromCookie } from "./stressEditor.ts";

/** How often an open card asks how its trip is doing. */
export const LONG_POLL_MS = 5_000;

export type LongState = "finding" | "pick" | "planning" | "done" | "failed";

/** One whole way found (core.long_trips._said). */
export interface LongWay {
  n: number;
  /** What the way is named for: a trail or a town (`name`), the rider's own settings, or its place in the list. */
  named_for: "trail" | "town" | "own" | "number";
  name: string;
  distance_m: number;
  climb_m: number | null;
  busy_m: number;
  ferries: number;
  ferry_m: number;
  /** Its line as a polyline6, and the middle of each ferry crossing: left out of the list. */
  line?: string;
  boats?: LonLat[];
}

/** A trip as core.long_trips `get` and `listed` say it. */
export interface LongTrip {
  id: string;
  state: LongState;
  names: string[];
  preset: PresetId;
  /** Searches or stretches done, of how many. */
  done: number;
  of: number;
  /** Riders' own plans go first. */
  paused: boolean;
  /** Another long trip is worked on before it. */
  waiting: boolean;
  minutes_left: number | null;
  expires_at: string | null;
  error: string | null;
  picked: number | null;
  totals: { distance_m?: number; climb_m?: number; busy_m?: number; plain?: number };
  ways: LongWay[];
  /** An assistant's finished trip whose draft the lists already show, or that was saved from it: Load route shows that. */
  drafted?: boolean;
}

/** "no": the server refused, `code` saying why (core.long_trips.Refused, or "gone", "signed_out", "busy"). */
export type Asked<T> = { ok: true; got: T } | { ok: false; code: string };

async function ask<T>(method: string, path: string, body?: unknown): Promise<Asked<T>> {
  const token = method === "GET" || typeof document === "undefined" ? null : csrfFromCookie(document.cookie);
  let response: Response;
  let said: unknown = null;
  try {
    response = await fetch(`${window.location.origin}/api/me/long-trips${path}`, {
      method,
      credentials: "same-origin",
      // A delete sent as the page closes still arrives.
      keepalive: method === "DELETE",
      headers: { Accept: "application/json", ...(body === undefined ? {} : { "Content-Type": "application/json" }), ...(token ? { "X-CSRFToken": token } : {}) },
      ...(body === undefined ? {} : { body: JSON.stringify(body) }),
    });
    said = response.status === 204 ? null : await response.json().catch(() => null);
  } catch {
    return { ok: false, code: "unreachable" };
  }
  if (response.ok) return { ok: true, got: said as T };
  const code = (said as { code?: unknown } | null)?.code;
  if (typeof code === "string" && code) return { ok: false, code: code === "not_found" ? "gone" : code };
  return { ok: false, code: response.status === 404 ? "gone" : response.status === 401 || response.status === 403 ? "signed_out" : response.status === 429 ? "busy" : "unreachable" };
}

/** Start the trip `plan` asks for (POST /api/route's own body). `places` is always "picked": startRefusal came first. */
export const startTrip = (plan: string, names: readonly string[]) => ask<{ id: string; state: LongState }>("POST", "", { plan: JSON.parse(plan), names, places: "picked" });
/** The rider's trips, newest first, without the ways' lines: small enough to ask for every few seconds. */
export async function listTrips(): Promise<Asked<LongTrip[]>> {
  const asked = await ask<LongTrip[] | { trips?: LongTrip[] }>("GET", "");
  if (!asked.ok) return asked;
  const trips = Array.isArray(asked.got) ? asked.got : asked.got?.trips;
  return Array.isArray(trips) ? { ok: true, got: trips } : { ok: false, code: "unreachable" };
}
export const readTrip = (id: string) => ask<LongTrip>("GET", `/${id}`);
export const pickWay = (id: string, way: number) => ask<LongTrip>("POST", `/${id}/pick`, { way });
export const retryTrip = (id: string) => ask<LongTrip>("POST", `/${id}/retry`);
export const cancelTrip = (id: string) => ask<null>("DELETE", `/${id}`);
/** A finished trip as a saved route, fixed. */
export const readTripRoute = (id: string) => ask<SavedRoute>("GET", `/${id}/route`);

/** Each way's color, on the map and in its box, in the list's order: ColorBrewer's Dark2, which color-blind riders can
 * tell apart, and on dark its light partner, Set2 (Stephen, 2027-01-02). The planner shows three ways at most. */
export const WAY_COLORS = ["#1b9e77", "#d95f02", "#7570b3"];
export const WAY_COLORS_DARK = ["#66c2a5", "#fc8d62", "#8da0cb"];
export const wayColor = (n: number, dark = false): string => (dark ? WAY_COLORS_DARK : WAY_COLORS)[n % WAY_COLORS.length];

/** A way's line, from its polyline6. */
export function wayLine(encoded: string): LonLat[] {
  const line: LonLat[] = [];
  let at = 0;
  const next = () => {
    let value = 0;
    let shift = 0;
    for (;;) {
      const bits = encoded.charCodeAt(at++) - 63;
      value |= (bits & 31) << shift;
      shift += 5;
      if (!(bits >= 32)) return value & 1 ? ~(value >> 1) : value >> 1;
    }
  };
  let lat = 0;
  let lon = 0;
  while (at < encoded.length) {
    lat += next();
    lon += next();
    line.push([lon / 1e6, lat / 1e6]);
  }
  return line;
}

// ---- Who may start one ------------------------------------------------------------------------------------------------

/** What App knows of the plan the planner called too long. */
export interface LongPlan {
  points: readonly LonLat[];
  /** Its request, as JSON (lib/api.ts routeRequestBody). */
  body: string;
  /** Route pressed for it, not a link opened. */
  pressed: boolean;
  names: readonly string[];
  /** The points that came from the live location (App's `fromHere`). */
  located: readonly LonLat[];
  isPicked: (point: LonLat) => boolean;
  /** Home and the favorites: picked when they were set. */
  places: readonly LonLat[];
}

/** A saved place as a plan's point, which a link rounds (our default). */
const SAME_PLACE_M = 30;
const PICKED_KEY = "routemaker.long-trip-picked";
const TRIPS_KEY = "routemaker.long-trips";

const read = (key: string): unknown => {
  try {
    return JSON.parse(sessionStorage.getItem(key) ?? "null");
  } catch {
    return null;
  }
};
const write = (key: string, value: unknown) => {
  try {
    sessionStorage.setItem(key, JSON.stringify(value));
  } catch {
    // No storage: asked for again after a reload.
  }
};

/** Keeps, in this tab alone, that a trip's start and end were picked: the sign-in's trip to Discord and back, or a
 * reload, forgets the page's own marks. */
export const rememberPicked = (points: readonly (readonly number[])[]) => write(PICKED_KEY, points.map(([lon, lat]) => [lon, lat]));

/** Why this plan cannot be a long trip, or null: what the page knows before the server is asked. */
export function startRefusal(plan: LongPlan, signedIn: boolean): string | null {
  const kept = read(PICKED_KEY);
  const known = [...plan.places, ...(Array.isArray(kept) ? (kept as LonLat[]) : [])];
  const isPicked = (point: LonLat) => !plan.located.includes(point) && (plan.isPicked(point) || known.some((place) => haversineM(point, place) <= SAME_PLACE_M));
  const ends = [plan.points[0], plan.points[plan.points.length - 1]];
  const picked = ends.filter(isPicked);
  if (picked.length) rememberPicked(picked);
  const body = JSON.parse(plan.body) as Record<string, unknown>;
  if (plan.points.length > 2 || body.follow || body.straight_legs) return "two_points";
  if (body.loop === true) return "loop";
  if (!isPicked(ends[0])) return "location_start";
  if (!isPicked(ends[1])) return "location_end";
  return signedIn ? null : "signed_out";
}

/** The trip already started in this tab for this very plan: a reload or a second Route shows it, and starts no other. */
export function tripOf(body: string): string | null {
  const kept = read(TRIPS_KEY);
  return (Array.isArray(kept) && (kept as [string, string][]).find(([plan]) => plan === body)?.[1]) || null;
}
/** Keeps which trip a plan started; `id` null forgets it. */
export function keepTrip(body: string, id: string | null): void {
  const kept = read(TRIPS_KEY);
  const rest = (Array.isArray(kept) ? (kept as [string, string][]) : []).filter(([plan]) => plan !== body);
  write(TRIPS_KEY, id === null ? rest : [...rest, [body, id]].slice(-5));
}

// ---- Words ------------------------------------------------------------------------------------------------------------

/** "124 mi", in the rider's own unit. */
const limit = () => formatRoughOneUnit(LONGEST_M);

/** A refusal as a line, by its code; `plan` the request it answers. */
export function refusedSaid(code: string, body?: string): string {
  const distance = limit();
  switch (code) {
    case "location_start":
      return tEs("Pick a start from search or the map. Very long trips can't start from your location.");
    case "location_end":
      return tEs("Pick an end from search or the map. Very long trips can't end at your location.");
    case "two_points":
      return tEs("Over {distance}, use just a start and an end.", { distance });
    case "loop":
      return tEs("Over {distance}, choose One way.", { distance });
    case "signed_out":
      return tEs("Sign in to plan over {distance}.", { distance });
    case "two_open":
      return tEs("You have two long trips open. Cancel one first.");
    case "too_many":
      return tEs("Too many long trips started in the last hour. Try later.");
    case "queue_full":
      return tEs("Too many long trips are waiting. Try later.");
    case "too_long":
      return tEs("Too far, even for a long trip.");
    case "ride_type": {
      const plan = body ? (JSON.parse(body) as { preset: PresetId; assist?: boolean; bike?: string }) : null;
      const ride = plan && rideIdOf(plan.preset, plan);
      if (!ride || ride === "default") return tEs("These ride settings can't plan over {distance} yet.", { distance });
      return tEs("{ride} can't plan over {distance} yet. {everyday} can.", { ride: presetSaid(ride), distance, everyday: presetSaid("default") });
    }
    case "unreachable":
      return tEs("The planner did not answer. Try again shortly.");
    default:
      return tEs("Can't do that right now. Try again shortly.");
  }
}
/** The refusals a second try may get past, as they stand. */
export const mayRetry = (code: string): boolean => !["location_start", "location_end", "two_points", "loop", "signed_out", "ride_type", "too_long", "not_long"].includes(code);

export const tripTitle = (names: readonly string[]): string => defaultRouteName(names[0], names[names.length - 1]);

export function wayName(way: LongWay): string {
  if (way.named_for === "trail") return tEs("By the {trail}", { trail: way.name });
  if (way.named_for === "town") return tEs("Through {town}", { town: way.name });
  return way.named_for === "own" ? tEs("Your settings") : tEs("Way {n}", { n: way.n + 1 });
}

/** To the hundred feet: a whole way's climb is no finer. */
const roughClimb = (metres: number) => formatClimbOneUnit((Math.round((metres * FEET_PER_METRE) / 100) * 100) / FEET_PER_METRE);

/** What the ways are compared by. Ferries only where one of them rides one. */
export const wayLabels = (ways: readonly LongWay[]): string[] => [tEs("Distance"), tEs("Climb"), tEs("Busy roads"), ...(ways.some((way) => way.ferries > 0) ? [tEs("Ferries")] : [])];

/** A way's figures under those labels. */
export function wayFacts(way: LongWay, ways: readonly LongWay[]): { label: string; value: string }[] {
  const values = [
    formatRoughOneUnit(way.distance_m),
    way.climb_m === null ? "–" : roughClimb(way.climb_m),
    formatRoughOneUnit(way.busy_m),
    way.ferries > 0 ? `${way.ferries}, ${formatRoughOneUnit(way.ferry_m)}` : "0",
  ];
  return wayLabels(ways).map((label, i) => ({ label, value: values[i] }));
}

/** The card's steps, and which one a trip is on; a finished trip is past the last. */
export const tripSteps = () => [tEs("Find ways"), tEs("Pick a way"), tEs("Plan it")];
export function stepOf(trip: LongTrip): number {
  if (trip.state === "done") return 3;
  if (trip.state === "pick") return 1;
  return trip.state === "planning" || trip.picked !== null ? 2 : 0;
}

/** What is going on, in one line: shown big, and said when it changes. */
export function tripLead(trip: LongTrip): string {
  const n = Math.min(trip.done + 1, trip.of);
  switch (trip.state) {
    case "finding":
      return trip.waiting ? tEs("Waiting for another long trip.") : trip.paused ? tEs("Paused: shorter trips go first.") : tEs("Finding ways: {n} of {of}", { n, of: trip.of });
    case "pick":
      return tEs("Pick a way");
    case "planning":
      if (trip.waiting) return tEs("Waiting for another long trip.");
      if (trip.paused) return tEs("Paused: shorter trips go first.");
      return trip.done >= trip.of ? tEs("Putting it together") : tEs("Stretch {n} of {of}", { n, of: trip.of });
    case "done":
      return tEs("Ready: {distance}", { distance: formatRoughOneUnit(trip.totals.distance_m ?? 0) });
    default:
      return trip.error === "no_way" ? tEs("No way found between these places.") : tEs("Planning stopped.");
  }
}

const day = (iso: string) => new Date(iso).toLocaleDateString(locale(), { month: "short", day: "numeric" });

/** The lines under it. */
export function tripLines(trip: LongTrip): string[] {
  const lines: string[] = [];
  const working = trip.state === "finding" || trip.state === "planning";
  if (trip.state === "planning" && trip.paused && !trip.waiting && trip.done < trip.of) lines.push(tEs("Stretch {n} of {of}", { n: trip.done + 1, of: trip.of }));
  if (trip.state === "planning" && trip.minutes_left !== null && !trip.waiting) lines.push(tEs("About {time} left", { time: formatDuration(trip.minutes_left * 60) }));
  if (working) lines.push(tEs("You can close this page. Find it in Load route."));
  // What a stopped search found is not kept: only finished stretches are.
  if (trip.state === "failed" && trip.error !== "no_way" && trip.picked !== null) lines.push(tEs("What's finished is kept."));
  if (trip.state === "done") {
    if (trip.expires_at) lines.push(tEs("Kept until {date}. Save it to keep it.", { date: day(trip.expires_at) }));
    lines.push(tEs("Not checked: weekend streets, seasons, ferry times."));
    const plain = trip.totals.plain ?? 0;
    if (plain === 1) lines.push(tEs("1 stretch not searched for calmer streets."));
    else if (plain > 1) lines.push(tEs("{n} stretches not searched for calmer streets.", { n: plain }));
  }
  return lines;
}

/** Days until a finished trip is deleted. */
export const tripDaysLeft = (trip: LongTrip, now?: number): number | null => (trip.expires_at ? daysLeft(trip.expires_at, now) : null);
