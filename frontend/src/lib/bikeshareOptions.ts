/**
 * Go's Bikeshare options (the owner, 2026-10-11: "select a destination. It will find the destination then offer
 * the options for routing to it with stations", "only if youre in bikeshare mode"; and 21:04: the options
 * lettered, on the map and by key).
 *
 * A Bikeshare answer lists up to three pick-up and drop-off pairs (`bikeshare.options`, #94), the first being
 * the plan routed, and after them one that leaves an e-bike outside a dock where that is allowed. Go shows them as buttons lettered A, B, C, each named by the option's own `text`; a press
 * re-plans that pair (its stations and ending). A re-plan's answer lists only the pair asked for, so the first
 * answer's list is kept for the same start and end. The ranking is the server's, unchanged.
 */
import type { BikeshareOption, BikesharePlan } from "./api.ts";
import type { Ending } from "./dials.ts";
import { formatDistance, formatDuration } from "./format.ts";
import { haversineM, type LonLat } from "./geo.ts";
import { t, tEs } from "./i18n.ts";
import type { Pins } from "./stations.ts";

/** The options kept for one trip: its start, end and ride type (`key`). */
export interface KeptOptions {
  key: string;
  options: BikeshareOption[];
}

/**
 * The trip a list belongs to: the plan's start and end, and its ride type, so Bikeshare's list is never shown
 * on a Rebalance Ride, nor Rebalance's on Bikeshare (review of PR #110).
 */
export function optionsKey(points: readonly LonLat[], preset: string): string {
  // A Rebalance Ride has the start alone (2026-11-07): its trip is its start.
  if (points.length < (preset === "rebalance" ? 1 : 2)) return "";
  const a = points[0];
  const b = points[points.length - 1];
  return `${preset}:${a[0]},${a[1]}>${b[0]},${b[1]}`;
}

/**
 * The list to show after an answer: a full list (two or more) is the answer's own, fresh; an answer of one
 * pair (a re-plan of one option) keeps the list kept for the same trip, and another ride type's answer (no
 * bikeshare plan) leaves the list as it was. The key holds the ride type, so Bikeshare's list is never kept
 * for a Rebalance Ride's answer, nor the other way round; Go shows a list only for the trip and ride type
 * on screen.
 */
export function keepOptions(kept: KeptOptions | null, plan: BikesharePlan | null, key: string): KeptOptions | null {
  const fresh = plan?.options ?? [];
  if (!key) return null;
  if (!plan) return kept;
  if (fresh.length > 1) return { key, options: fresh };
  if (kept && kept.key === key) return kept;
  return fresh.length > 0 ? { key, options: fresh } : null;
}

function samePair(a: BikeshareOption, b: BikeshareOption): boolean {
  return a.pickup_station === b.pickup_station && a.dropoff_station === b.dropoff_station && a.ending === b.ending;
}

/** The option the shown plan rides: its answer's chosen pair, found in the kept list; -1 if none. */
export function pickedOption(options: readonly BikeshareOption[], plan: BikesharePlan | null): number {
  const chosen = plan?.options?.find((o) => o.chosen) ?? plan?.options?.[0];
  if (!chosen) return -1;
  return options.findIndex((o) => samePair(o, chosen));
}

/**
 * The station pins that plan an option (lib/stations.ts withStations): each end's station, held to the trip's
 * start and end; none where the option has no station (a free e-bike, or an outside-dock ending), so the
 * server picks as it did for the first answer.
 */
export function optionPins(option: BikeshareOption, points: readonly LonLat[]): Pins {
  const pins: Pins = {};
  // One point is a Rebalance Ride's start alone (lib/stations.ts activePins holds both pins to it).
  if (points.length < 1) return pins;
  if (option.pickup_station) pins.pickup = { id: option.pickup_station, name: option.pickup.name, at: points[0] };
  if (option.dropoff_station) pins.dropoff = { id: option.dropoff_station, name: option.dropoff.name, at: points[points.length - 1] };
  return pins;
}

/** A new end this near the last is the same trip's (its bike rack, a nudged pin); our default (unmeasured), metres. */
const SAME_END_M = 300;

/**
 * Whether Go goes back to ending at a dock: leaving the bike outside one costs extra, so it is picked for one
 * destination and never carried to the next. `was`: the last end planned and its ending.
 */
export function endingLapses(was: { end: LonLat; ending: Ending | undefined } | null, end: LonLat): boolean {
  return was !== null && was.ending === "outside_dock" && haversineM(was.end, end) > SAME_END_M;
}

/** An option's few facts (Go's rows). The picked one's are its plan's own, routed; another's ride is an estimate. */
export interface OptionFacts {
  name: string;
  total: string;
  walk: string | null;
  bikes: string | null;
  ride: string;
  distance: string;
  estimated: boolean;
  /** Where the bike is left, and how far that is from the destination: a line each. */
  end: string[];
}

function bikesWords(count: number | null, ebike: boolean): string {
  if (count === null) return t("Bikes unknown");
  if (count === 1) return t("1 bike");
  return ebike ? t("{n} e-bikes", { n: count }) : t("{n} bikes", { n: count });
}

/** `plan`: the plan shown, for its bike and its time at the docks; `picked`: it is this option's own. */
export function optionFacts(option: BikeshareOption, plan: BikesharePlan, picked: boolean): OptionFacts {
  const { pickup, dropoff } = option;
  const docks = plan.dock_s ?? 0;
  const loose = pickup.kind === "free_bike";
  const start = picked ? plan.start : pickup;
  const walkS = picked ? (plan.walk_start?.duration_s ?? 0) : pickup.walk_s;
  const endM = picked ? (plan.walk_end?.distance_m ?? 0) : dropoff.walk_m;
  // The words for a loose e-bike start a line here ("Walk to the e-bike parked outside a dock" has them within one).
  const looseName = t("the e-bike parked outside a dock").replace(/^the /, "");
  // A trip with stops ends its first ride at stop 1, and a Rebalance Ride at its dock.
  const onward = !plan.rebalance && !plan.later?.length && !plan.later_note && dropoff.kind === "dock" && endM > 0;
  return {
    name: loose ? looseName.charAt(0).toUpperCase() + looseName.slice(1) : pickup.name,
    total: formatDuration(picked ? plan.total_s : option.total_s),
    walk: walkS > 0 ? formatDuration(walkS) : null,
    // With no counts of the system the plan's note says so, once.
    bikes: loose || plan.counts_published === false ? null : bikesWords(start.availability === "unknown" ? null : (start.bikes_available ?? null), plan.bike === "ebike"),
    ride: formatDuration(picked ? plan.ride_s : Math.max(0, option.total_s - pickup.walk_s - dropoff.walk_s - docks)),
    distance: formatDistance(picked ? plan.ride_m : option.ride_m),
    estimated: !picked && option.estimated,
    end: [
      ...(dropoff.kind === "dock" ? [t("Return at {dock}", { dock: dropoff.name })] : [t("Leave at your destination, extra fee")]),
      ...(onward ? [t("{distance} to your destination", { distance: formatDistance(endM) })] : []),
    ],
  };
}

/** Where every option that ends at a dock returns the bike to the same one, its place in the list (the picked one's, if it can be): said once, above them. Else -1. */
export function sharedEnd(options: readonly BikeshareOption[], picked: number): number {
  const docked = options.filter((o) => o.ending === "dock");
  if (docked.length === 0 || docked.some((o) => o.dropoff_station !== docked[0].dropoff_station)) return -1;
  return options[picked]?.ending === "dock" ? picked : options.indexOf(docked[0]);
}

/** A lettered option's name, as the map's pin says it: "B: <the option's text>". */
export function optionName(letter: string, option: BikeshareOption): string {
  return `${letter}: ${option.text}`;
}

/** What is said when an option is picked (always: it re-plans). */
export function optionSaid(letter: string, option: BikeshareOption): string {
  return tEs("Option {letter}: picking up at {place}. Planning it.", { letter, place: option.pickup.name });
}

// ---- A free-floating e-bike (follow-up review of PR #95) ----

/**
 * Whether an option is replayed from the first answer instead of re-planned: a free-floating e-bike has no
 * pick-up station id to ask for again, so its pins would leave the pick-up to the server, which may plan the
 * best option again (another e-bike, or a dock). The server offers such an option only as the plan's own
 * start, the first answer's (`core.bikeshare._options`, #94), so that answer is the option's plan.
 */
export function replaysFirst(option: BikeshareOption): boolean {
  return option.pickup_station === null;
}

/** The pins that replay the first answer: none, as the first answer was asked for. */
export const FIRST_ANSWER_PINS: Pins = {};

function stable(value: unknown): unknown {
  if (Array.isArray(value)) return value.map(stable);
  if (value && typeof value === "object") {
    return Object.fromEntries(
      Object.keys(value as Record<string, unknown>)
        .sort()
        .map((k) => [k, stable((value as Record<string, unknown>)[k])]),
    );
  }
  return value;
}

/**
 * A plan as sent (its points, ride type and dials, the chosen stations with them), for matching a request to
 * the first answer. Unlike the link's key it holds the stations, so a pinned re-plan never matches it.
 */
export function sentPlanKey(points: readonly LonLat[], preset: string, dials: object): string {
  // A dock ending is the default, sent or not (an option's press sets it), so it is the same plan either way. Go's
  // closuresNow (v0.9.1) is left out as the plan's key leaves it out: a plan made in Plan is the same plan in Go.
  const { ending, closuresNow: _now, ...rest } = dials as { ending?: unknown; closuresNow?: unknown };
  return JSON.stringify(stable([points, preset, ending === undefined || ending === "dock" ? rest : { ...rest, ending }]));
}

/** The answer that listed a trip's options, kept to replay a free-floating e-bike's option. */
export interface FirstAnswer<R> {
  /** sentPlanKey of the plan it answered. */
  key: string;
  /** optionsKey of its trip. */
  trip: string;
  route: R;
}

/**
 * Whether an answer is kept as the first answer: a Bikeshare answer listing two or more options is the
 * answer the list is kept from (keepOptions' "fresh" rule), so it is the one to replay.
 */
export function keepsFirst(plan: BikesharePlan | null): boolean {
  return (plan?.options?.length ?? 0) > 1;
}

/**
 * The route to answer a request with, without asking the planner: the first answer, only when a free e-bike's
 * option asked for it (`asked`, its key) and the request is exactly the plan it answered. Else null (sent).
 */
export function replayFor<R>(first: FirstAnswer<R> | null, asked: string | null, requestKey: string): R | null {
  if (!first || asked === null || asked !== first.key || requestKey !== first.key) return null;
  return first.route;
}

/** What is said when a free e-bike's option is shown again from the first answer (nothing is re-planned). */
export function optionReplaySaid(letter: string, option: BikeshareOption): string {
  return tEs("Option {letter}: picking up at {place}, as first planned.", { letter, place: option.pickup.name });
}

/**
 * Said when a free e-bike's option cannot be shown again (the ride's settings changed since the first answer):
 * it is not re-planned, since asking again could plan another bike or a dock.
 */
export function stationlessUnavailable(letter: string): string {
  return tEs("Option {letter}, an e-bike outside a dock, came from the first plan, and the ride's settings have changed since, so it cannot be planned again.", { letter });
}
