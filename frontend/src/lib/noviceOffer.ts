/**
 * Novice and Nervous (v0.7.0 plan): where the only way through is a busy road (LTS 3 or worse), or the calm route
 * is a long way round (past 1.5 times the most direct route; there is no distance cap, Stephen 2026-12-11), the
 * route shows "Own bike + transit" and "Bikeshare + transit" beside it at once,
 * each found in the background with its bike legs planned as Novice and Nervous plans them (the transit ride
 * types' `novice_legs`), each with a line naming the busy stretch it avoids. The server says when (core.routing
 * novice_note); this words it, in US units first with metric in brackets.
 */
import type { NoviceNote, RouteResponse } from "./api.ts";
import { fitDials, startDials, type Dials } from "./dials.ts";
import { formatDistance } from "./format.ts";
import type { LonLat } from "./geo.ts";
import { t } from "./i18n.ts";
import type { PresetId } from "./presets.ts";

/** The two ways offered, in the order shown. */
export const NOVICE_TRANSIT_CHOICES: readonly { preset: PresetId; label: string }[] = [
  { preset: "bike-transit", label: "Own bike + transit" },
  { preset: "bikeshare-transit", label: "Bikeshare + transit" },
];

/**
 * A transit ride type's dials for the offer: its own starting sliders, its bike legs as Novice and Nervous's, and
 * (v0.11.0) the busy stretch to hop past, where the route says where it is (`noviceHopOf`).
 */
export function noviceTransitDials(preset: PresetId, hop: [LonLat, LonLat] | null = null): Dials {
  return fitDials(preset, { ...startDials(preset), noviceLegs: true, ...(hop ? { noviceHop: hop } : {}) });
}

/** Where the Novice route's busiest stretch begins and ends (v0.11.0), for the transit trip to hop past it; or null. */
export function noviceHopOf(route: Pick<RouteResponse, "novice"> | null): [LonLat, LonLat] | null {
  const busiest = route?.novice?.busiest;
  return busiest?.from && busiest.to ? [busiest.from, busiest.to] : null;
}

/** The points a transit trip is asked through: its start and its end only (a transit ride type takes two). */
export function noviceTripPoints<P>(points: readonly P[]): P[] {
  return points.length >= 2 ? [points[0], points[points.length - 1]] : [...points];
}

/** A level in words: "LTS 3", "LTS 4", "Avoid". */
function levelWords(level: number): string {
  return level >= 5 ? "Avoid" : `LTS ${level}`;
}

/** The busy road the route cannot avoid, in words: "16th St (LTS 3) for 0.4 mi (0.6 km)". */
export function busiestSaid(note: NoviceNote): string {
  const b = note.busiest;
  if (!b) return `busy roads for ${formatDistance(note.busy_m)}`;
  const road = b.name ?? "a busy road";
  return `${road} (${levelWords(b.level)}) for ${formatDistance(b.metres)}`;
}

/** What each option avoids: the busy stretch, or the long way round where that was the reason. */
function avoidedSaid(note: NoviceNote): string {
  return noviceBusyFlagged(note) ? busiestSaid(note) : "the long way round a calm route takes here";
}

/** Whether the offer shows: Novice and Nervous, and the server's word that only busy roads (or a long way) are left. */
export function noviceOfferShown(route: Pick<RouteResponse, "novice" | "provisional"> | null, preset: PresetId): boolean {
  // Not on Go's first route (v0.7.0, "Faster routing"): the offer is decided on the full plan, so it does not show
  // and then go as the better route arrives (the API sends no `novice` on a first route either).
  return preset === "novice" && route?.provisional !== true && route?.novice?.transit === true;
}

/**
 * Past this much busy riding (metres, about a block) the route has a stretch busier than Novice and Nervous accepts:
 * the server's own line (core.routing NOVICE_BUSY_SLACK_M), so a crossing of a busy road is not flagged.
 */
export const NOVICE_BUSY_SLACK_M = 80;

/**
 * Whether the route still rides a stretch busier than Novice and Nervous accepts, after its walks (Stephen
 * 2026-12-11: "If there's no other way, it should be clearly flagged"): flagged in one short line, up front.
 */
export function noviceBusyFlagged(note: NoviceNote | null | undefined): boolean {
  return !!note && note.busy_m > NOVICE_BUSY_SLACK_M;
}

/**
 * The offer's one lead line, or null where none is made (review F7: the answer first). A busy stretch kept is
 * flagged by its road and length, and where there is more than one, by how many and the whole length; the reason,
 * every stretch by name (noviceStretchLines) and the way past it are its detail, on tap (noviceFlagDetail).
 */
export function noviceOfferText(route: Pick<RouteResponse, "novice"> | null, preset: PresetId): string | null {
  const note = route?.novice;
  if (!noviceOfferShown(route ?? null, preset) || !note) return null;
  if (!noviceBusyFlagged(note)) return t("Calm route is long here: transit can shorten it.");
  const b = note.busiest;
  const distance = formatDistance(b ? b.metres : note.busy_m);
  const lead = b?.name ? t("Busy road ahead: {street}, {distance}.", { street: b.name, distance }) : t("Busy road ahead: {distance}.", { distance });
  // More than the one stretch named: how many there are and the whole of it, so "0.8 mi" is never read as the trip's
  // busy road where it has 4.9 mi (the R7 panel, Novice 2.4: Bowie to Jug Bay). Each is named in the detail.
  const count = note.stretches?.length ?? 0;
  return count > 1 ? `${lead} ${t("{count} busy stretches, {distance} in all.", { count, distance: formatDistance(note.busy_m) })}` : lead;
}

/**
 * Every busy stretch the route rides, the worst first, each by its road, level and length: "White House Road
 * (LTS 4), 0.1 mi (0.2 km)". Shown under the flag's detail in Plan; empty where the route has one stretch or none
 * (the line has said it).
 */
export function noviceStretchLines(route: Pick<RouteResponse, "novice"> | null, preset: PresetId): string[] {
  const note = route?.novice;
  if (!noviceOfferShown(route ?? null, preset) || !noviceBusyFlagged(note)) return [];
  const runs = note?.stretches ?? [];
  if (runs.length < 2) return [];
  return runs.map((run) => {
    const level = levelWords(run.level);
    return run.name ? `${run.name} (${level}), ${formatDistance(run.metres)}` : `${level}, ${formatDistance(run.metres)}`;
  });
}

/**
 * The flag's detail, shown on tap, or null where nothing busy is kept: why it stays and that transit can skip it.
 * Novice and Nervous has no distance cap of its own (Stephen 2026-12-11: "No cap"), so the calmer way is only ever
 * too long against the rider's own target distance (the API's `over_ceiling`); otherwise no calmer way was found.
 */
export function noviceFlagDetail(route: Pick<RouteResponse, "novice"> | null, preset: PresetId): string | null {
  const note = route?.novice;
  if (!noviceOfferShown(route ?? null, preset) || !noviceBusyFlagged(note)) return null;
  return note?.over_ceiling
    ? t("A calmer way here is too far past your target distance. Transit can skip the busy road.")
    : t("No calmer way was found here. Transit can skip the busy road.");
}

/** Each option's trip, found in the background as the offer shows. */
export type NoviceTrip = { kind: "finding" } | { kind: "found"; minutes: number } | { kind: "none" };

/** An option's one line: "about 34 min door to door, avoiding 16th Street Northwest (LTS 3) for 0.4 mi (0.6 km)." */
export function noviceTripLine(trip: NoviceTrip | undefined, note: NoviceNote): string {
  const avoiding = `avoiding ${avoidedSaid(note)}`;
  if (!trip || trip.kind === "finding") return `Finding a trip, ${avoiding}.`;
  if (trip.kind === "none") return `No trip found just now; it would avoid ${avoidedSaid(note)}.`;
  return `About ${trip.minutes} min door to door, ${avoiding}.`;
}

/** An option's shown words, short (the full line is its description): "About 34 min", "Finding…", "None now". */
export function noviceTripShort(trip: NoviceTrip | undefined): string {
  if (!trip || trip.kind === "finding") return "Finding…";
  if (trip.kind === "none") return "None now";
  return `About ${trip.minutes} min`;
}

/** An answer as the option's trip: its door-to-door minutes, or none. */
export function noviceTripOf(answer: { ok: true; route: RouteResponse } | { ok: false }): NoviceTrip {
  const minutes = answer.ok ? answer.route.transit?.minutes : undefined;
  return typeof minutes === "number" ? { kind: "found", minutes } : { kind: "none" };
}

/** Said when a choice is taken. */
export function noviceTransitSaid(label: string): string {
  return `${label}, with the bike legs planned for a novice rider.`;
}
