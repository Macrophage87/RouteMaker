/**
 * The routes to choose from at the top of the traffic slider (OWNER-DECISIONS 265):
 * the planner's answer and up to three others, each a whole route body of its own.
 * Nothing scores scenery; the rider judges it from the map, so each is shown with
 * the figures that are not a matter of taste.
 */
import { climbKnown } from "./climbKnown.ts";
import type { RouteResponse } from "./api.ts";
import { formatClimb, formatDistance, formatDistanceOneUnit, formatDuration, unbroken } from "./format.ts";
import { t, tEs } from "./i18n.ts";
import { NEIGHBOUR_NAME } from "./neighbours.ts";
import { busyShort, turnTotal, unpavedMetres } from "./quickFigures.ts";
import { overTarget, type AnnounceHow } from "./summary.ts";

/** Whether the route's others include the later look's other calm corridors (core/calmer_later.py). */
export function hasCorridors(route: RouteResponse | null): boolean {
  return !!route?.candidates?.some((c) => c.corridor);
}

/** The route without its other corridors (Go keeps the one route found: one control a feature). */
export function withoutCorridors(route: RouteResponse): RouteResponse {
  if (!hasCorridors(route)) return route;
  const others = (route.candidates ?? []).filter((c) => !c.corridor);
  return { ...route, candidates: others.length ? others : null, rank: others.length ? route.rank : null };
}

/** The answer and its candidates, in rank order (the answer first). */
export function routesOf(answer: RouteResponse | null): RouteResponse[] {
  if (!answer) return [];
  return [answer, ...(answer.candidates ?? [])];
}

/** The route chosen: the answer for index 0 or one out of range. */
export function candidateRoute(answer: RouteResponse | null, index: number): RouteResponse | null {
  if (!answer) return null;
  return routesOf(answer)[index] ?? answer;
}

export interface CandidateStats {
  /** 1 for the answer, then 2, 3, 4. */
  rank: number;
  distanceM: number;
  /** LTS 4 and Avoid. */
  lts4M: number;
  lts3M: number;
  trailM: number;
  red: number;
  orange: number;
  /** Null where it is not known (climbKnown). */
  climbM: number | null;
  effortM: number | null;
  /** How far past the rider's target distance it is, or null (within it, or none set). */
  overTargetM: number | null;
  /** Its turns as the directions give them (quickFigures turnTotal), or null with no directions. */
  turns: number | null;
  /** The seconds it waits at signals and stop signs, or null where not sent. */
  waitS: number | null;
  /** Its unpaved metres, or null with no sections. */
  unpavedM: number | null;
}

export function statsOf(route: RouteResponse, rank: number): CandidateStats {
  const stress = route.stress_m ?? {};
  const facility = route.facility_m ?? {};
  const junctions = route.intersections ?? [];
  return {
    rank,
    distanceM: route.distance_m,
    lts4M: (stress["4"] ?? 0) + (stress["5"] ?? 0),
    lts3M: stress["3"] ?? 0,
    trailM: (facility.path ?? 0) + (facility.protected ?? 0),
    red: junctions.filter((j) => j.severity === "red").length,
    orange: junctions.filter((j) => j.severity === "orange").length,
    climbM: climbKnown(route) ? route.climb_m : null,
    effortM: route.effort_m ?? null,
    overTargetM: overTarget(route),
    turns: route.description == null ? null : turnTotal(route),
    waitS: typeof route.junction_delay_s === "number" ? route.junction_delay_s : null,
    unpavedM: unpavedMetres(route.stress_spans),
  };
}

/** Below this (metres) a length reads as 0.0 mi, and is left out of the line. */
const SAID_AS_ZERO_M = 80;

/**
 * One candidate's figures in a sentence, miles first: the radio's description
 * (its name has the distance). A figure that is zero is left out (the a11y
 * review's SF2: "0 higher stress junctions" is read on every arrow press).
 * "Heavy-traffic or best-avoided roads" is LTS 4 and Avoid together.
 */
export function statsLine(stats: CandidateStats): string {
  const parts: string[] = [];
  if (stats.overTargetM !== null) parts.push(tEs("{distance} over your target", { distance: formatDistance(stats.overTargetM) }));
  if (stats.lts4M >= SAID_AS_ZERO_M) parts.push(tEs("{distance} of heavy-traffic or best-avoided roads", { distance: formatDistance(stats.lts4M) }));
  if (stats.lts3M >= SAID_AS_ZERO_M) parts.push(tEs("{distance} of busy roads", { distance: formatDistance(stats.lts3M) }));
  if (stats.red > 0) parts.push(stats.red === 1 ? tEs("1 very high stress junction") : tEs("{count} very high stress junctions", { count: stats.red }));
  if (stats.orange > 0) parts.push(stats.orange === 1 ? tEs("1 higher stress junction") : tEs("{count} higher stress junctions", { count: stats.orange }));
  // The turn burden (the backlog's "fewer turns" item, 2026-11-12): two routes that differ mainly in fiddliness
  // used to read the same here.
  if (stats.turns) parts.push(stats.turns === 1 ? tEs("1 turn") : tEs("{count} turns", { count: stats.turns }));
  if (stats.waitS !== null && stats.waitS >= 30) parts.push(tEs("{time} waiting at lights and stops", { time: formatDuration(stats.waitS) }));
  if (stats.trailM >= SAID_AS_ZERO_M) parts.push(tEs("{distance} on paths and protected lanes", { distance: formatDistance(stats.trailM) }));
  if (stats.unpavedM !== null && stats.unpavedM >= SAID_AS_ZERO_M) parts.push(tEs("{distance} unpaved", { distance: formatDistance(stats.unpavedM) }));
  if (stats.climbM) parts.push(tEs("climb {climb}", { climb: formatClimb(stats.climbM) }));
  if (stats.effortM !== null) parts.push(tEs("effort equal to {distance} on the flat", { distance: formatDistance(stats.effortM) }));
  return parts.join(", ");
}

/**
 * Whether `first` is the calmest of `all` by the figures the line says: no other
 * has less heavy-traffic road, fewer very high stress junctions, less busy road or
 * fewer higher stress junctions. The answer is first by the planner's whole order,
 * which also weighs distance, so it is not always the calmest (the spec review's NIT1).
 */
export function calmestOf(first: CandidateStats, all: readonly CandidateStats[]): boolean {
  return all.every(
    (other) =>
      other.lts4M >= first.lts4M && other.red >= first.red && other.lts3M >= first.lts3M && other.orange >= first.orange,
  );
}

/** What a rank is called, always ending in a separator: "Route 2:", or "Route 1, the calmest:" where it is. */
export function rankName(rank: number, calmest = false): string {
  return rank === 1 && calmest ? tEs("Route 1, the calmest:") : tEs("Route {rank}:", { rank });
}

/** "0.4 mi (0.6 km) more than Route 1", "... less than Route 1", or "the same distance as Route 1". */
export function distanceAgainstFirst(distanceM: number, firstM: number): string {
  const diff = distanceM - firstM;
  if (Math.abs(diff) < SAID_AS_ZERO_M) return tEs("the same distance as Route 1");
  const distance = formatDistance(Math.abs(diff));
  return diff > 0 ? tEs("{distance} more than Route 1", { distance }) : tEs("{distance} less than Route 1", { distance });
}

export interface CandidateRow {
  /** The radio's name: rank, distance, and for the others the difference from Route 1. */
  name: string;
  /** Its description: the full figures. */
  line: string;
}

/** The rows of the picker, or null where there is only one route (the picker is not shown). */
export function candidateRows(answer: RouteResponse | null): CandidateRow[] | null {
  const routes = routesOf(answer);
  if (routes.length < 2) return null;
  const stats = routes.map((route, i) => statsOf(route, i + 1));
  // Go's More direct and Calmer (lib/neighbours.ts) are named for what they are, with their tradeoff as the line, and
  // are not weighed for "the calmest" (they are another setting's routes). With only them, Route 1 is the rider's own.
  const own = stats.filter((_s, i) => !routes[i].neighbour);
  const calmest = calmestOf(stats[0], own);
  const yours = own.length === 1;
  return stats.map((s, i) => {
    const neighbour = routes[i].neighbour;
    if (neighbour) return { name: NEIGHBOUR_NAME[neighbour.kind], line: neighbour.line };
    const distance = formatDistance(s.distanceM);
    const name =
      i === 0
        ? `${yours ? YOUR_SETTING : rankName(1, calmest)} ${distance}`
        : `${corridorName(rankName(s.rank), routes[i].corridor?.name)} ${distance}, ${distanceAgainstFirst(s.distanceM, stats[0].distanceM)}`;
    return { name, line: statsLine(s) };
  });
}

/** A route to choose from on Plan's phone sheet: a name and one short line. The chosen one's full words are in Details. */
export interface ShortRow {
  /** "Route 1, the calmest", with its time beside it. */
  name: string;
  time: string;
  /** "8.4 mi · ↑ 410 ft · 320 ft busy". */
  line: string;
  /** The same as read, the distance and climb in both units. */
  said: string;
}

/** The picker's rows, short, in the same order (candidateRows). */
export function shortRows(answer: RouteResponse | null): ShortRow[] {
  return (candidateRows(answer) ?? []).map(({ name }, i) => {
    const route = routesOf(answer)[i];
    const climb = climbKnown(route) ? formatClimb(route.climb_m) : null;
    const busy = busyShort(route.stress_m);
    return {
      // Without its distance, which is on the line under it.
      name: name.replace(/: \d.*/, ""),
      time: unbroken(formatDuration(route.duration_s)),
      line: unbroken([formatDistanceOneUnit(route.distance_m), climb && `↑\u00a0${climb.split(" (")[0]}`, busy].filter(Boolean).join(" · ")),
      said: [formatDistance(route.distance_m), climb && `${t("Climb")} ${climb}`, busy].filter(Boolean).join(", "),
    };
  });
}

/** "Route 2, via W&OD Trail:" for another corridor with a name; the rank's name otherwise. */
function corridorName(name: string, way: string | null | undefined): string {
  return way ? tEs("{route}, via {way}:", { route: name.slice(0, -1), way }) : name;
}

/** The rider's own route's name where the others are only More direct and Calmer. */
export const YOUR_SETTING = tEs("Your setting:");

/** The hint the group is described by, read once on entering it: the target only where one is set. */
export function candidatesHint(answer: RouteResponse | null): string {
  const target = answer?.calm_search?.target_distance_m;
  const routes = routesOf(answer);
  // Left out only where every other route is More direct or Calmer.
  const calm = !(routes.length > 1 && routes.slice(1).every((r) => r.neighbour));
  const first = !calm
    ? ""
    : target
      ? `${tEs("Each is about as calm as the first, and no further over your target distance.")} `
      : `${tEs("Each is about as calm as the first.")} `;
  const notch = routes.some((r) => r.neighbour) ? `${NEIGHBOURS_HINT} ` : "";
  return `${first}${notch}${tEs("The map shows the one chosen, and the route description below follows it.")}`;
}

/** What More direct and Calmer are, in the group's hint (read once, on entering the group). */
export const NEIGHBOURS_HINT = tEs(
  "More direct is planned more traffic tolerant than your traffic setting, and Calmer at the calmest setting. Choosing one rides it and keeps your setting.",
);

/**
 * How the route is announced (summary.ts announceRoute): chosen by the rider ("Route 2
 * of 3 chosen: ..."), or on arrival with how many others there are to choose from.
 */
export function announceHow(answer: RouteResponse | null, index: number, chosen: boolean): AnnounceHow {
  const routes = routesOf(answer);
  if (routes.length < 2) return {};
  const at = Math.min(Math.max(index, 0), routes.length - 1);
  if (!chosen) return { others: routes.length - 1 };
  const neighbour = routes[at].neighbour;
  return { chosen: { rank: at + 1, of: routes.length, ...(neighbour ? { name: NEIGHBOUR_NAME[neighbour.kind] } : {}) } };
}
