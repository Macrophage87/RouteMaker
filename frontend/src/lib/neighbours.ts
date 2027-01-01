/**
 * Go's "More direct" and "Calmer" (the owner, 2026-10-16, test-riding: "in go mode see if it's possible to change the
 * routing to be one notch more traffic tolerant and one notch less tolerant on routes and show them as options saying
 * what's gained and the tradeoff"). The API plans the trip a step either side of the rider's traffic setting (core.presets
 * stress_notches, POST /api/route/neighbours) once the rider's own route is shown; here each is compared with that
 * route, kept only where it really differs, and given one short line: what it gains, then what it costs.
 * They join Go's routes to choose from after the rider's own, which stays first and chosen. Choosing one rides it and
 * changes no setting: the rider's traffic setting, and the saved default (the Ride sheet's Edit default), stay as
 * they are. Bike-only ride types and plain Bikeshare (its ride between the same docks); not the multimodal trips, and
 * not Mass Ride, whose slider is locked. Go shows the two most consequential of all its options as Start buttons
 * (the owner, 2026-12-16), Less waiting among them.
 */
import type { NeighbourKind, NeighbourOption, RouteResponse } from "./api.ts";
import { t, tEs } from "./i18n.ts";
import { WAIT_WEIGHT_MAX, type Dials } from "./dials.ts";
import { formatDistanceChange, formatDuration, formatMilesChange } from "./format.ts";
import { isTransit, type PresetId } from "./presets.ts";
import { isMtb } from "./mtbMode.ts";
import { turnTotal, unpavedMetres } from "./quickFigures.ts";
import type { StressKey } from "./stressBar.ts";

/**
 * The calmer option is planned at the top of the rider's slider (the owner, 2026-10-19; core.presets stress_notches),
 * named "Calmer" where riders see it (the owner, 2026-12-14: "Let's do more direct and calmer to make it clearer"; it
 * was "Trailmaxxed"). The Trailmaxxing ride type keeps its name. Each name is translated where it is read, so it is
 * in the language in force there (Plan's English included, lib/i18n.ts inPlanEnglish), not the one at load.
 */
export const NEIGHBOUR_NAME: Readonly<Record<NeighbourKind, string>> = {
  get direct() {
    return t("More direct");
  },
  get calmer() {
    return t("Calmer");
  },
  // The backlog's "fewer turns" item (2026-11-12): the rider's own setting with one choice on, named for what it trades.
  get fewer_turns() {
    return t("Fewer turns");
  },
  get paved() {
    return t("All paved");
  },
  // The owner, 2026-12-16: "less stop time" (the rider's own setting with junction waits weighed the most).
  get less_waiting() {
    return t("Less waiting");
  },
};

/**
 * Whether Go shows the option as a Start button of its own above Start ride (app/RoutePanel.tsx NeighbourStarts): the
 * MAX_GO_OPTIONS most consequential (keptNeighbours). Go's others stay rows of its routes chip, as Plan's are.
 */
export function isStartOption(neighbour?: RouteResponse["neighbour"]): boolean {
  return neighbour?.start === true;
}

/** "Fewer turns" is asked for only where the route has at least this many turns (our default, unmeasured). */
export const ASK_FEWER_TURNS_AT = 6;
/** ...and kept only where it has at least this many fewer, and at least a quarter fewer (our defaults, unmeasured). */
export const FEWER_TURNS_BY = 3;
export const FEWER_TURNS_SHARE = 0.25;
/** "All paved" is asked for, and kept, only where it takes at least this much unpaved riding off: 0.1 mi (160 m). */
export const PAVED_BY_M = 160;
/** "Less waiting" is asked for in Go only where the route waits at least this long at junctions, and kept only where it
 * waits at least LESS_WAITING_BY less (our defaults, unmeasured), and rides no longer than the waiting it saves. */
export const ASK_LESS_WAITING_S = 120;
export const LESS_WAITING_BY = 60;

function turnsOf(route: RouteResponse): number {
  return route.description == null ? 0 : turnTotal(route);
}

function unpavedOf(route: RouteResponse): number {
  return unpavedMetres(route.stress_spans) ?? 0;
}

function waitOf(route: RouteResponse): number {
  return route.junction_delay_s ?? 0;
}

/** The time spent riding: the route's time without its junction waits (`junction_delay_s` is inside `duration_s`). */
function ridingOf(route: RouteResponse): number {
  return route.duration_s - waitOf(route);
}

/**
 * Whether a Less waiting option waits LESS_WAITING_BY less than the rider's own route, and adds no more riding time than
 * the waiting it saves (the 2026-12-17 review), so it is never slower overall.
 */
export function lessWaitingEnough(own: RouteResponse, other: RouteResponse): boolean {
  const saved = waitOf(own) - waitOf(other);
  return saved >= LESS_WAITING_BY && ridingOf(other) - ridingOf(own) <= saved;
}

/**
 * The options to ask for beside the rider's own route, in order of want (POST /api/route/neighbours `options`): Go's
 * More direct and Calmer (`go`), then Fewer turns where the route has ASK_FEWER_TURNS_AT turns or more, All
 * paved where it rides PAVED_BY_M unpaved or more, and Go's Less waiting where it waits ASK_LESS_WAITING_S or more.
 * Plan has its traffic slider for the first two and its own wait weight, so asks only Fewer turns and All paved; null
 * where there is nothing to ask.
 */
export function neighbourKinds(final: RouteResponse, go: boolean): NeighbourKind[] | null {
  const kinds: NeighbourKind[] = go ? ["direct", "calmer"] : [];
  // Bikeshare's option is its ride between the same docks: More direct and Calmer only.
  if (final.preset === "bikeshare") return kinds.length ? kinds : null;
  // Not where the route was already planned with Fewer turns (Plan's switch, 2026-11-20): it would be the same route.
  if (turnsOf(final) >= ASK_FEWER_TURNS_AT && final.dials?.fewer_turns !== true && (final.dials?.turn_cost_s ?? 0) < 30) kinds.push("fewer_turns");
  // Nor where it was already planned Paved only (the Surface setting): the API answers none.
  if (unpavedOf(final) >= PAVED_BY_M && final.dials?.paved !== true) kinds.push("paved");
  // Nor where its waits already weigh the most (the Ride settings' Stops).
  if (go && waitOf(final) >= ASK_LESS_WAITING_S && (final.dials?.wait_weight ?? 1) < WAIT_WEIGHT_MAX) kinds.push("less_waiting");
  return kinds.length ? kinds : null;
}

/** Whether a Fewer turns option does what its name says against the rider's own route. */
export function fewerTurnsEnough(own: RouteResponse, other: RouteResponse): boolean {
  const mine = turnsOf(own);
  return mine - turnsOf(other) >= Math.max(FEWER_TURNS_BY, Math.ceil(mine * FEWER_TURNS_SHARE));
}

/** Whether an All paved option takes enough unpaved riding off the rider's own route. */
export function pavedEnough(own: RouteResponse, other: RouteResponse): boolean {
  return unpavedOf(own) - unpavedOf(other) >= PAVED_BY_M;
}

/** Whether two routes read the same on the figures a named option is chosen by: the same turns, unpaved, waits and length. */
function sameNamedFigures(a: RouteResponse, b: RouteResponse): boolean {
  return (
    turnsOf(a) === turnsOf(b) &&
    Math.abs(unpavedOf(a) - unpavedOf(b)) < SAID_M &&
    Math.abs(waitOf(a) - waitOf(b)) < SAID_S &&
    Math.abs(a.distance_m - b.distance_m) < SAID_M
  );
}

/**
 * Whether Go asks for the options at all: the bike-only ride types with a traffic slider to move, and plain Bikeshare
 * (the owner, 21:21: "You can put it on bikeshare, but the multimodal trips will have way too many options"). Not the
 * transit ride types, nor Rebalance Ride, whose docks are the point of it.
 */
export function offersNeighbours(preset: PresetId): boolean {
  // Nor Run (2026-11-02): it has no traffic slider.
  return !isTransit(preset) && preset !== "rebalance" && preset !== "mass-ride" && preset !== "run";
}

/**
 * The dials the options are asked for with, or null where none can be: a Bikeshare plan's are its own docks (the dock
 * picked up from, and the one returned to unless it ends outside a dock), so only the ride between them changes; a plan
 * from a free e-bike has no dock to keep. Every other ride type asks with the plan's own dials.
 */
export function neighbourDials(preset: PresetId, dials: Dials, final: RouteResponse): Dials | null {
  if (preset !== "bikeshare") return dials;
  const plan = final.bikeshare;
  const pickup = plan?.start.kind === "dock" ? plan.start.station_id : null;
  const dropoff = plan?.end.kind === "dock" ? plan.end.station_id : null;
  if (!plan || !pickup || (plan.ending !== "outside_dock" && !dropoff)) return null;
  return {
    ...dials,
    bike: plan.bike,
    ending: plan.ending,
    pickupStation: pickup,
    ...(dropoff && plan.ending !== "outside_dock" ? { dropoffStation: dropoff } : { dropoffStation: undefined }),
  };
}

/** An option is shown only where it saves or costs at least this much time (the coordinator, 2026-10-16)... */
export const MIN_TIME_S = 120;
/** ...or moves at least this much riding between stress tiers: 0.3 mi (0.5 km). */
export const MIN_MOVED_M = 483;
/** Below these a figure is not said: under a minute, and under about 250 ft (80 m), which reads as 0.0 mi. */
const SAID_S = 60;
const SAID_M = 80;
/** A trail is named where one route rides at least 0.5 mi (0.8 km) of it and the other next to none. */
const TRAIL_M = 800;
const TRAIL_NONE_M = 160;
/** On Novice and Nervous and Cargo with passengers more direct never means more LTS 4: beyond rounding, it is left out. */
const LTS4_ROUNDING_M = 10;

function tier(route: RouteResponse, t: StressKey): number {
  return route.stress_m?.[t] ?? 0;
}

function lts4(route: RouteResponse): number {
  return tier(route, "4") + tier(route, "5");
}

function busy(route: RouteResponse): number {
  return tier(route, "3") + lts4(route);
}

/** How much riding moved between stress tiers, half the sum of each tier's change (a metre moved counts once). */
export function movedBetweenTiers(own: RouteResponse, other: RouteResponse): number {
  const tiers = new Set([...Object.keys(own.stress_m ?? {}), ...Object.keys(other.stress_m ?? {})] as StressKey[]);
  let sum = 0;
  for (const t of tiers) sum += Math.abs(tier(other, t) - tier(own, t));
  return sum / 2;
}

/** Whether `other` differs enough from `own` to be offered: at least MIN_TIME_S, or MIN_MOVED_M between tiers. */
export function differsEnough(own: RouteResponse, other: RouteResponse): boolean {
  return Math.abs(other.duration_s - own.duration_s) >= MIN_TIME_S || movedBetweenTiers(own, other) >= MIN_MOVED_M;
}

/** The named trails a route rides, metres each, from its description's stretches on paths. */
function trails(route: RouteResponse): Map<string, number> {
  const out = new Map<string, number>();
  for (const entry of route.description ?? []) {
    if (entry.kind !== "stretch" || entry.facility !== "path" || !entry.street) continue;
    out.set(entry.street, (out.get(entry.street) ?? 0) + Math.max(0, entry.to_m - entry.from_m));
  }
  return out;
}

/** The notable trail `other` gains or loses against `own`, the longest change, or null. */
export function trailChange(own: RouteResponse, other: RouteResponse): { name: string; gained: boolean } | null {
  const mine = trails(own);
  const theirs = trails(other);
  let best: { name: string; gained: boolean; m: number } | null = null;
  for (const [name, m] of theirs) {
    if (m >= TRAIL_M && (mine.get(name) ?? 0) < TRAIL_NONE_M && (!best || m > best.m)) best = { name, gained: true, m };
  }
  for (const [name, m] of mine) {
    if (m >= TRAIL_M && (theirs.get(name) ?? 0) < TRAIL_NONE_M && (!best || m > best.m)) best = { name, gained: false, m };
  }
  return best && { name: best.name, gained: best.gained };
}

/** "the Metropolitan Branch Trail", or a name that already starts with "the" as it is. */
function trailName(name: string): string {
  return /^the\s/i.test(name) ? name : tEs("the {trail}", { trail: name });
}

/**
 * The option's line against the rider's own route: what it gains, then what it costs, US units first.
 * "4 min faster, 0.6 mi (1.0 km) more on busier streets"; "0.9 mi (1.4 km) less on busy streets, 3 min
 * longer"; a notable trail gained or left is named last of its side ("on the Metropolitan Branch Trail"). Empty where
 * it gains nothing, and such an option is not offered.
 */
export function tradeoffLine(own: RouteResponse, other: RouteResponse, kind?: NeighbourKind): string {
  const gains: string[] = [];
  const costs: string[] = [];
  // A named option says first what it is named for: "5 fewer turns", "0.6 mi (1.0 km) less unpaved".
  const fewer = turnsOf(own) - turnsOf(other);
  if (kind === "fewer_turns" && fewer > 0) gains.push(fewer === 1 ? tEs("1 fewer turn") : tEs("{count} fewer turns", { count: fewer }));
  const dUnpaved = unpavedOf(other) - unpavedOf(own);
  if (kind === "paved" && dUnpaved <= -SAID_M) gains.push(tEs("{distance} less unpaved", { distance: formatDistanceChange(dUnpaved) }));
  const dWait = waitOf(other) - waitOf(own);
  if (kind === "less_waiting" && dWait <= -SAID_S) gains.push(tEs("{time} less waiting", { time: formatDuration(-dWait) }));
  const dt = other.duration_s - own.duration_s;
  const time = formatDuration(Math.abs(dt));
  if (dt <= -SAID_S) gains.push(tEs("{time} faster", { time }));
  const dBusy = busy(other) - busy(own);
  if (dBusy <= -SAID_M) gains.push(tEs("{distance} less on busy streets", { distance: formatDistanceChange(dBusy) }));
  if (dBusy >= SAID_M) {
    const d4 = lts4(other) - lts4(own);
    // In words, never as a level number (the review's 8): heavy-traffic roads where those grow, else busier streets.
    const distance = formatDistanceChange(dBusy);
    costs.push(d4 >= SAID_M ? tEs("{distance} more on heavy-traffic roads", { distance }) : tEs("{distance} more on busier streets", { distance }));
  }
  if (dt >= SAID_S) costs.push(tEs("{time} longer", { time }));
  const trail = trailChange(own, other);
  if (trail?.gained) gains.push(tEs("on {trail}", { trail: trailName(trail.name) }));
  if (gains.length === 0) return "";
  if (trail && !trail.gained) costs.push(tEs("leaves {trail}", { trail: trailName(trail.name) }));
  return [...gains, ...costs].join(", ");
}

/** Whether the ride must never be offered more LTS 4 to be more direct: Novice and Nervous, Cargo with passengers. */
function holdsLts4(preset: PresetId, dials: Pick<Dials, "carrying"> | undefined): boolean {
  return preset === "novice" || (preset === "cargo" && dials?.carrying === "people");
}

/** Go's route choice holds at most this many rows: the rider's own, its routes to choose from, then the options. */
export const MAX_ROWS = 4;
/** Go's options as Start buttons above Start ride (isStartOption): two at most. */
export const MAX_GO_OPTIONS = 2;
/** The options' own order: asked for, kept and shown in it (Go's Starts too, whichever two they are). */
const KIND_ORDER: readonly NeighbourKind[] = ["direct", "calmer", "fewer_turns", "paved", "less_waiting"];

/**
 * How consequential an option is against the rider's own route (the owner, 2026-12-16: "just show the 2 most
 * consequential differences"), net of what it costs: its largest gain as a share of that figure on the rider's own
 * route (of time, busy riding, turns, unpaved riding and junction waits), less the time it adds as a share of the
 * rider's own time, less the busy riding it adds as a share of the rider's own length. 0 to 1, never below 0. Our
 * default, unmeasured: one share of gain weighs as much as one share of cost.
 */
export function consequence(own: RouteResponse, other: RouteResponse): number {
  const share = (mine: number, theirs: number) => (mine > 0 ? Math.max(0, 1 - theirs / mine) : 0);
  const gain = Math.max(
    share(own.duration_s, other.duration_s),
    share(busy(own), busy(other)),
    share(turnsOf(own), turnsOf(other)),
    share(unpavedOf(own), unpavedOf(other)),
    share(waitOf(own), waitOf(other)),
  );
  const added = (mine: number, theirs: number, of: number) => (of > 0 ? Math.max(0, theirs - mine) / of : 0);
  const timeCost = added(own.duration_s, other.duration_s, own.duration_s);
  // Where it adds busy riding (More direct, mostly): a share of the whole ride, as the rider's own may have none.
  const busyCost = added(busy(own), busy(other), own.distance_m);
  return Math.max(0, gain - timeCost - busyCost);
}

/**
 * The options to offer beside `answer`, more direct first, each a route tagged with its kind, setting and line. Kept
 * only where it does what its name says (More direct saves at least a minute, Calmer takes at least 250 ft (80 m) off
 * busy riding), differs enough from every route already in the choice (the answer, its routes to choose from, and a
 * kept option), and, on a ride that holds LTS 4, a more direct one adds none. Each line is against the rider's own
 * route, the answer. The choice stays at MAX_ROWS rows and the options come before the answer's own last routes to
 * choose from (the owner, 2026-10-19: "I never see the options"; at the top of the slider the router's three filled
 * it), except the first `keepRouter` of those, the one the rider has already chosen and those before it. In Go
 * (`go`), the MAX_GO_OPTIONS most consequential (`consequence`) are Start buttons of their own (isStartOption), shown
 * in the kinds' own order so each keeps its place; the others are rows of the routes chip there, in the rows the
 * router's own routes leave, never in their place (the 2026-12-14 review, S2). In Go an option is checked for
 * sameness against the router's routes first, and against the other options only once they are ranked, against
 * those shown (the 2026-12-17 review): one left out never holds another back.
 */
export function keptNeighbours(
  answer: RouteResponse,
  options: readonly NeighbourOption[],
  preset: PresetId,
  dials?: Pick<Dials, "carrying">,
  keepRouter = 0,
  go = false,
): RouteResponse[] {
  const shown = [answer, ...(answer.candidates ?? [])];
  const room = MAX_ROWS - 1 - (go ? shown.length - 1 : Math.min(keepRouter, shown.length - 1));
  const kept: RouteResponse[] = [];
  // A named option differs in what it is named for, which time and stress may not show; it is left out only where a
  // route already in the choice reads the same.
  const same = (kind: NeighbourKind, route: RouteResponse) => (r: RouteResponse) =>
    kind !== "direct" && kind !== "calmer" ? sameNamedFigures(r, route) : !differsEnough(r, route);
  for (const option of [...options].sort((a, b) => KIND_ORDER.indexOf(a.kind) - KIND_ORDER.indexOf(b.kind))) {
    // Go's Starts and rows are chosen after (keptNeighbours' doc).
    if (!go && kept.length >= room) continue;
    const route = option.route;
    if ((go ? shown : [...shown, ...kept]).some(same(option.kind, route))) continue;
    if (option.kind === "direct" && route.duration_s > answer.duration_s - SAID_S) continue;
    if (option.kind === "calmer" && busy(route) > busy(answer) - SAID_M) continue;
    if (option.kind === "fewer_turns" && !fewerTurnsEnough(answer, route)) continue;
    if (option.kind === "paved" && !pavedEnough(answer, route)) continue;
    if (option.kind === "less_waiting" && !lessWaitingEnough(answer, route)) continue;
    // Never more heavy traffic to be more direct, nor for fewer turns or pavement, on a ride that holds LTS 4.
    if (option.kind !== "calmer" && holdsLts4(preset, dials) && lts4(route) > lts4(answer) + LTS4_ROUNDING_M) continue;
    const line = tradeoffLine(answer, route, option.kind);
    if (!line) continue;
    kept.push({ ...route, neighbour: { kind: option.kind, stress: option.stress, line } });
  }
  if (!go) return kept;
  // Ranked by consequence (a stable sort: a tie keeps the kinds' order); each is shown only where none shown already
  // reads the same, the Starts first, then the rows in the kinds' order.
  const shownOptions: RouteResponse[] = [];
  const fresh = (r: RouteResponse) => !shownOptions.some(same(r.neighbour!.kind, r));
  for (const r of [...kept].sort((a, b) => consequence(answer, b) - consequence(answer, a))) {
    if (shownOptions.length < MAX_GO_OPTIONS && fresh(r)) shownOptions.push(r);
  }
  const starts = kept.filter((r) => shownOptions.includes(r));
  const rows: RouteResponse[] = [];
  for (const r of kept) {
    if (rows.length < room && !starts.includes(r) && fresh(r)) {
      rows.push(r);
      shownOptions.push(r);
    }
  }
  // The Starts in the kinds' order, not by rank, so each keeps its place (the 2026-12-17 review).
  return [...starts.map((r) => ({ ...r, neighbour: { ...r.neighbour!, start: true } })), ...rows];
}

/**
 * The answer with the options after as many of its own routes to choose from as still fit in MAX_ROWS rows (the
 * options have their room first, keptNeighbours); the answer itself where there are none. In Go (`go`) every one of
 * its own routes stays, then the options that are rows, then the Start buttons' last, in the kinds' order, so the
 * routes chip's rows (withoutStartOptions) keep their indices.
 */
export function withNeighbours(answer: RouteResponse | null, kept: readonly RouteResponse[], go = false): RouteResponse | null {
  if (!answer || kept.length === 0) return answer;
  if (go) {
    const starts = kept.filter((r) => isStartOption(r.neighbour));
    const rows = kept.filter((r) => !isStartOption(r.neighbour));
    return { ...answer, candidates: [...(answer.candidates ?? []), ...rows, ...starts] };
  }
  const own = (answer.candidates ?? []).slice(0, Math.max(0, MAX_ROWS - 1 - kept.length));
  return { ...answer, candidates: [...own, ...kept] };
}

/**
 * Said once, through the app's polite region, when the options arrive: "More direct and Calmer added to the route
 * choice.", or, where they took the place of the answer's own last routes (`displaced` of them, said before as part of
 * its count), "More direct and Calmer replace the last 2 routes." In Go (`go`), its two Starts are buttons
 * above Start ride: "More direct and Calmer added above Start ride. Fewer turns added to the route choice." (the
 * 2026-12-14 review, S3). `above`: the names are those Starts.
 */
export function neighboursSaid(kept: readonly RouteResponse[], displaced = 0, go = false, above = false): string {
  if (go) {
    const starts = neighboursSaid(kept.filter((r) => isStartOption(r.neighbour)), 0, false, true);
    const rows = neighboursSaid(kept.filter((r) => !isStartOption(r.neighbour)));
    return [starts, rows].filter(Boolean).join(" ");
  }
  const names = kept.flatMap((r) => (r.neighbour ? [NEIGHBOUR_NAME[r.neighbour.kind]] : []));
  if (names.length === 0) return "";
  const who = names.reduce((first, second) => tEs("{first} and {second}", { first, second }));
  if (displaced === 1) return names.length === 1 ? tEs("{who} replaces the last route.", { who }) : tEs("{who} replace the last route.", { who });
  if (displaced > 1) return names.length === 1 ? tEs("{who} replaces the last {count} routes.", { who, count: displaced }) : tEs("{who} replace the last {count} routes.", { who, count: displaced });
  return above ? tEs("{who} added above Start ride.", { who }) : tEs("{who} added to the route choice.", { who });
}

/** How many of the answer's own routes to choose from gave way to the options in `picked` (withNeighbours). */
export function displacedBy(answer: RouteResponse | null, picked: RouteResponse | null, kept: readonly RouteResponse[]): number {
  const own = answer?.candidates?.length ?? 0;
  const left = (picked?.candidates?.length ?? 0) - kept.length;
  return Math.max(0, own - left);
}

/**
 * The dials a ride on `shown` re-plans with (Ride mode's re-routes): the option's own traffic setting where the rider
 * chose one, so a re-route keeps to it; the plan's dials otherwise. A copy: the plan's dials, and the saved default,
 * are never changed by choosing.
 */
export function rideDials(planDials: Dials, shown: RouteResponse | null): Dials {
  const neighbour = shown?.neighbour;
  if (!neighbour) return planDials;
  // A named option's re-plans keep its choice too ("Fewer turns", "All paved", "Less waiting").
  const dials: Dials = {
    ...planDials,
    stress: neighbour.stress,
    ...(neighbour.kind === "fewer_turns" ? { fewerTurns: true } : {}),
    ...(neighbour.kind === "paved" ? { paved: true } : {}),
    ...(neighbour.kind === "less_waiting" ? { waitWeight: WAIT_WEIGHT_MAX } : {}),
  };
  // All paved and Easy MTB trails are never both (the Surface setting, 2026-11-21): All paved wins.
  // In place of the rider's own Turns setting, which would win over it.
  if (neighbour.kind === "fewer_turns") delete dials.turnSeconds;
  if (neighbour.kind === "paved") {
    delete dials.easyMtb;
    // A harder trail level goes with Easy MTB trails, but on Mountain Bike, where it is its own.
    if (!isMtb(shown.preset)) delete dials.mtbLevel;
  }
  return dials;
}

/** The minus sign figures are signed with ("−4 min"), not a hyphen. */
export const MINUS = "\u2212";

function signed(delta: number, figure: string): string {
  return `${delta < 0 ? MINUS : "+"}${figure}`;
}

/**
 * More direct's or Calmer's short figures for its Start button (the owner, 2026-12-14: "Too many words. Do a "Direct
 * <start icon>" then show - 4 min, + 4 mi busy"): time and busy riding against the rider's own route, signed, gains
 * first: "−4 min, +0.6 mi busy", "−0.9 mi busy, +3 min". The rider's first unit alone, compact (miles, or kilometres
 * in metric); no trail named and no kind of road: tradeoffLine says those, in Plan's rows. A figure under what is said
 * (a minute, about 250 ft (80 m)) is left out. A named option says first what it is named for ("−5 turns", "−0.6 mi
 * unpaved", "−2 min waiting"), then its cost: two figures at most.
 */
export function shortTradeoff(own: RouteResponse, other: RouteResponse, kind?: NeighbourKind): string {
  const gains: string[] = [];
  const costs: string[] = [];
  const fewer = turnsOf(own) - turnsOf(other);
  if (kind === "fewer_turns" && fewer > 0) gains.push(t("{change} turns", { change: signed(-fewer, String(fewer)) }));
  const dUnpaved = unpavedOf(other) - unpavedOf(own);
  if (kind === "paved" && dUnpaved <= -SAID_M) gains.push(t("{change} unpaved", { change: signed(dUnpaved, formatMilesChange(dUnpaved)) }));
  const dWait = waitOf(other) - waitOf(own);
  if (kind === "less_waiting" && dWait <= -SAID_S) gains.push(t("{change} waiting", { change: signed(dWait, formatDuration(-dWait)) }));
  const dt = other.duration_s - own.duration_s;
  if (Math.abs(dt) >= SAID_S) (dt < 0 ? gains : costs).push(signed(dt, formatDuration(Math.abs(dt))));
  const d = busy(other) - busy(own);
  if (Math.abs(d) >= SAID_M) (d < 0 ? gains : costs).push(t("{change} busy", { change: signed(d, formatMilesChange(d)) }));
  const figures = [...gains, ...costs];
  return (figures.length > 2 ? [gains[0], costs[0] ?? gains[1]] : figures).join(", ");
}

/** One Start: its row in the choice (0 is the rider's own route), its kind and its short figures (shortTradeoff). */
export interface NeighbourStart {
  index: number;
  kind: NeighbourKind;
  short: string;
}

/** Go's Starts in `picked` (withNeighbours), in their order, each with its row in the choice; or none. */
export function neighbourStarts(picked: RouteResponse | null): NeighbourStart[] {
  if (!picked) return [];
  return (picked.candidates ?? []).flatMap((route, i) =>
    route.neighbour && isStartOption(route.neighbour) ? [{ index: i + 1, kind: route.neighbour.kind, short: shortTradeoff(picked, route, route.neighbour.kind) }] : [],
  );
}

/**
 * `picked` without Go's option Starts: Go's routes chip (the radio group), where those are Start buttons of their
 * own. They come last (withNeighbours), so each row keeps its index. The same object where there are none.
 */
export function withoutStartOptions(picked: RouteResponse | null): RouteResponse | null {
  if (!picked?.candidates?.some((route) => isStartOption(route.neighbour))) return picked;
  return { ...picked, candidates: picked.candidates.filter((route) => !isStartOption(route.neighbour)) };
}
