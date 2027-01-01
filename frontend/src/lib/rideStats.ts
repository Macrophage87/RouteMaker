/**
 * The ride's own figures, for the summary shown at End ride (the owner, 2026-10-20: "When ending a ride, perhaps
 * summary stats rather than programming that ride again"). Kept from the ride's fixes, in memory only, as the ride
 * itself is: nothing is stored or sent.
 *
 * - Distance: the straight line between good fixes (POOR_FIX_M), once the rider has moved MOVE_MIN_M, and more than
 *   either fix's accuracy, from the last one counted, so GPS wander while stopped adds nothing. A jump faster than MAX_SPEED_MS (a bad fix) is not counted.
 * - Moving time: the time of each counted step ridden at MOVING_MIN_MS or more, each step capped at STEP_MAX_MS so a
 *   gap in the fixes is not all taken as riding.
 * - Climbing: the planned route's elevation profile over the stretch ridden along it (fixes carry no reliable
 *   height); off the route, or across a re-plan, nothing is added.
 * - Traffic stress: the metres ridden along the route on each tier of the stretch the rider was on, a half step on its own.
 * - Elevation (the owner, 2026-10-20: "Show elevation too!"): the profile's height where the rider was on the route,
 *   every ELEVATION_STEP_M of the ride's distance, for the summary's chart.
 * - Stretches ridden (lib/rideFeedback.ts): each street and level ridden along the route, its metres and one point on
 *   the route line (never a fix), so the summary can ask "Anything feel different from its rating?".
 * - Road closed presses (lib/roadClosed.ts): the stretches marked, so the summary can offer to send them for review.
 */
import { formatClimb, formatDistance, formatDuration, formatSpeed } from "./format.ts";
import { haversineM, type LonLat } from "./geo.ts";
import { tEs } from "./i18n.ts";
import { POOR_FIX_M, isUnnamed, onHalfStep, pointAt, stretchAt, wayRidden, type RideFix, type RideModel, type RideState } from "./navigate.ts";
import type { RouteProfile } from "./api.ts";
import type { BarKey, BarMetres } from "./stressBar.ts";

/** Moved at least this far from the last counted fix before a step counts (GPS wander while stopped). */
export const MOVE_MIN_M = 8;
/** A step faster than this is a bad fix, not riding. */
export const MAX_SPEED_MS = 25;
/** A step slower than this adds distance but not moving time (walking the bike, waiting at a light). */
export const MOVING_MIN_MS = 1;
/** One step adds at most this much moving time. */
export const STEP_MAX_MS = 30_000;
/** A height is kept for the chart this often along the ride's distance. */
export const ELEVATION_STEP_M = 30;
/** At most this many heights; past it every other one goes and the step doubles. */
const ELEVATION_MAX = 1000;
/** Along-route progress moving further than this past the straight-line step is a jump, not riding. */
const ALONG_SLACK_M = 60;
/** At most this many stretches ridden are kept; past it the shortest goes. */
export const RIDDEN_MOST = 60;

/** One street at one level, ridden along the route (consecutive steps on the same street and level are one). */
export interface RiddenStretch {
  /** The street as Ride says it ("Connecticut Ave", "a path"); null where the route gives none. */
  street: string | null;
  /** Whether it has its own name: "a path" or "an unnamed road" is never added to another one of the same words. */
  named?: boolean;
  /** Its level, 1 to 5 by halves (5 is Avoid). */
  tier: number;
  /** Metres ridden on it. */
  m: number;
  /** A point on the route line where it was first ridden: the road is looked up there, never the rider's own fix. */
  point: LonLat;
}

export interface RideStats {
  startedAt: number;
  distanceM: number;
  movingMs: number;
  climbM: number;
  /** Metres ridden along the route on each tier, a half step under its own key ("3h"), as the route line draws it. */
  stressM: BarMetres;
  /** Heights along the ride (metres along its distance, metres up), for the chart. */
  elevation: { atM: number; m: number }[];
  /** The last counted fix: where, when, and where along which route. */
  last: { point: LonLat; at: number; accuracyM: number; progressM: number | null; model: RideModel | null } | null;
  /** The streets and levels ridden along the route, in the order ridden; absent on figures from before they were kept. */
  ridden?: RiddenStretch[];
  /** The stretches marked by Road closed this ride ([lon, lat] lines), oldest first; absent where none were. */
  closed?: LonLat[][];
}

export function statsStart(now: number): RideStats {
  return { startedAt: now, distanceM: 0, movingMs: 0, climbM: 0, stressM: {}, elevation: [], last: null };
}

/** Walking to a dock (lib/rideTrip.ts): not the ride; the next step starts from the next fix. */
export function statsPause(stats: RideStats): RideStats {
  return stats.last ? { ...stats, last: null } : stats;
}

/** The profile's height `x` metres along the route, or null where it has none. */
export function profileAt(profile: Pick<RouteProfile, "m" | "elevation_m"> | null | undefined, x: number): number | null {
  if (!profile) return null;
  const { m, elevation_m: el } = profile;
  for (let i = 1; i < m.length; i++) {
    if (m[i] >= x) {
      const a = el[i - 1];
      const b = el[i];
      if (a === null || b === null) return null;
      const span = m[i] - m[i - 1];
      return span > 0 ? a + ((b - a) * (x - m[i - 1])) / span : b;
    }
  }
  return null;
}

/** Metres climbed along the profile from `fromM` to `toM` (forward only). */
export function profileGain(profile: Pick<RouteProfile, "m" | "elevation_m"> | null | undefined, fromM: number, toM: number): number {
  if (!profile || !(toM > fromM)) return 0;
  const { m, elevation_m: el } = profile;
  const at = (x: number) => profileAt(profile, x);
  const heights: (number | null)[] = [at(fromM)];
  for (let i = 0; i < m.length; i++) if (m[i] > fromM && m[i] < toM) heights.push(el[i]);
  heights.push(at(toM));
  let gain = 0;
  for (let i = 1; i < heights.length; i++) {
    const a = heights[i - 1];
    const b = heights[i];
    if (a !== null && b !== null && b > a) gain += b - a;
  }
  return gain;
}

/** One fix of the ride, after the ride's own step placed it (`state`) on `model`. */
export function statsStep(
  stats: RideStats,
  fix: RideFix,
  state: Pick<RideState, "progressM" | "off">,
  model: RideModel,
  profile: RouteProfile | null | undefined,
): RideStats {
  if (fix.accuracyM > POOR_FIX_M) return stats;
  const progressM = state.off ? null : state.progressM;
  const here = { point: fix.point, at: fix.at, accuracyM: Math.max(0, fix.accuracyM), progressM, model };
  const last = stats.last;
  if (!last) return { ...stats, last: here, elevation: progressM === null ? stats.elevation : withHeight(stats.elevation, stats.distanceM, profileAt(profile, progressM)) };
  const stepM = haversineM(last.point, fix.point);
  // Moved more than either fix's own wander (a poor fix among tall buildings drifts 10 to 20 m while standing still).
  if (stepM < Math.max(MOVE_MIN_M, here.accuracyM, last.accuracyM)) return stats;
  const dt = fix.at - last.at;
  if (!(dt > 0) || stepM / (dt / 1000) > MAX_SPEED_MS) return { ...stats, last: here };
  const next: RideStats = { ...stats, last: here, distanceM: stats.distanceM + stepM };
  if (stepM / (dt / 1000) >= MOVING_MIN_MS) next.movingMs = stats.movingMs + Math.min(dt, STEP_MAX_MS);
  // Along the same route, forward, by about the step: its climbing and its stress.
  if (last.model === model && last.progressM !== null && progressM !== null) {
    const along = progressM - last.progressM;
    if (along > 0 && along <= stepM + ALONG_SLACK_M) {
      next.climbM = stats.climbM + profileGain(profile, last.progressM, progressM);
      const mid = (last.progressM + progressM) / 2;
      const stretch = stretchAt(model, mid);
      const tier = stretch?.tier ?? null;
      const level = tier !== null && tier >= 1 && tier <= 5 ? Math.round(tier) : null;
      // A half step's own key where the route's sections put one here, as the line draws it.
      const key = (level === null ? "unknown" : level < 5 && onHalfStep(model, mid, level) ? `${level}h` : String(level)) as BarKey;
      next.stressM = { ...stats.stressM, [key]: (stats.stressM[key] ?? 0) + stepM };
      if (stretch && level !== null) next.ridden = withRidden(stats.ridden ?? [], wayRidden(stretch), key.endsWith("h") ? level + 0.5 : level, stepM, pointAt(model, mid), !isUnnamed(stretch.street));
    }
  }
  if (progressM !== null) next.elevation = withHeight(stats.elevation, next.distanceM, profileAt(profile, progressM));
  return next;
}

/** The stretches ridden with one more step: added to the last where it is the same street and level, else a new one. */
export function withRidden(ridden: readonly RiddenStretch[], street: string | null, tier: number, m: number, point: LonLat, named = street !== null): RiddenStretch[] {
  const last = ridden[ridden.length - 1];
  if (last && last.street === street && last.tier === tier) return [...ridden.slice(0, -1), { ...last, m: last.m + m }];
  const next = [...ridden, { street, named, tier, m, point }];
  if (next.length <= RIDDEN_MOST) return next;
  // The shortest goes, never the one being ridden.
  let drop = 0;
  for (let i = 1; i < next.length - 1; i++) if (next[i].m < next[drop].m) drop = i;
  return next.filter((_, i) => i !== drop);
}

/** The ride's figures with one more Road closed stretch (RideMode's press). */
export function withClosedStretch(stats: RideStats, line: LonLat[]): RideStats {
  return { ...stats, closed: [...(stats.closed ?? []), line] };
}

/** The heights with one more where it is ELEVATION_STEP_M (or the thinned step) past the last; thinned past ELEVATION_MAX. */
function withHeight(heights: RideStats["elevation"], atM: number, m: number | null): RideStats["elevation"] {
  if (m === null) return heights;
  const last = heights[heights.length - 1];
  const step = heights.length > 1 ? Math.max(ELEVATION_STEP_M, (heights[heights.length - 1].atM - heights[0].atM) / ELEVATION_MAX) : ELEVATION_STEP_M;
  if (last && atM - last.atM < step) return heights;
  const next = [...heights, { atM, m }];
  return next.length > ELEVATION_MAX ? next.filter((_, i) => i % 2 === 0 || i === next.length - 1) : next;
}

/** The lowest and highest of the heights kept, or null with fewer than two. */
export function elevationSpan(stats: Pick<RideStats, "elevation">): { lo: number; hi: number } | null {
  if (stats.elevation.length < 2) return null;
  let lo = Infinity;
  let hi = -Infinity;
  for (const h of stats.elevation) {
    lo = Math.min(lo, h.m);
    hi = Math.max(hi, h.m);
  }
  return { lo, hi };
}

export interface RideSummaryRow {
  name: string;
  value: string;
}

/** The summary's rows, US units first with metric in brackets; elapsed time only where it differs from moving time. */
export function summaryRows(stats: RideStats, now: number): RideSummaryRow[] {
  const elapsedS = Math.max(0, (now - stats.startedAt) / 1000);
  const movingS = stats.movingMs / 1000;
  const rows: RideSummaryRow[] = [{ name: tEs("Distance"), value: formatDistance(stats.distanceM) }];
  if (movingS >= 30) {
    rows.push({ name: tEs("Moving time"), value: formatDuration(movingS) });
    rows.push({ name: tEs("Average speed"), value: formatSpeed((stats.distanceM / movingS) * 3.6) });
  }
  if (formatDuration(elapsedS) !== formatDuration(movingS) || movingS < 30) rows.push({ name: tEs("Total time"), value: formatDuration(elapsedS) });
  if (Math.round(stats.climbM) >= 1) rows.push({ name: tEs("Climbing"), value: formatClimb(stats.climbM) });
  return rows;
}
