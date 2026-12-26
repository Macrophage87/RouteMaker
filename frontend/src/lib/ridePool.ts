/**
 * "Along your rides": the one kept map (lib/regionPack.ts) that rides fill, not the rider by hand. The owner, 2026-12-25:
 * "just automatically download as rides are planned up to a specific limit, then delete to make room", "delete the ones
 * that have not been used least recently". Its limit, whether it fills by itself, and which of its squares go first.
 *
 * A square a map downloaded by hand has too is never deleted here and does not count toward the limit. Which squares
 * were used and when stays in this browser's localStorage: nothing sends it.
 */
import { readJson, writeJson } from "./localJson.ts";
import type { KeptPack } from "./regionPack.ts";

export const RIDES_ID = "rides";
const SETTING_KEY = "routemaker.regionPackRides";
const USED_KEY = "routemaker.regionPackRidesUsed";

/** The limits to choose from, in MB. Our defaults. */
export const RIDE_LIMITS_MB: readonly number[] = [100, 250, 500, 1024];
const DEFAULT_LIMIT_MB = 250;
const MB = 1024 * 1024;

export interface RideMapsSetting {
  /** Planned rides' squares are added by themselves (off unless turned on, our default). */
  auto: boolean;
  limitMb: number;
}

export function readRideMaps(): RideMapsSetting {
  const kept = readJson<Partial<RideMapsSetting>>(SETTING_KEY);
  return { auto: kept?.auto === true, limitMb: RIDE_LIMITS_MB.includes(kept?.limitMb ?? 0) ? kept!.limitMb! : DEFAULT_LIMIT_MB };
}

export const writeRideMaps = (next: RideMapsSetting): void => writeJson(SETTING_KEY, next);

export const rideLimitBytes = (): number => readRideMaps().limitMb * MB;

/** The limit raised to the smallest choice that holds `bytes`, or the largest there is; never lowered. */
export function raiseLimit(bytes: number): void {
  const now = readRideMaps();
  if (bytes <= now.limitMb * MB) return;
  writeRideMaps({ ...now, limitMb: RIDE_LIMITS_MB.find((mb) => mb * MB >= bytes) ?? RIDE_LIMITS_MB.at(-1)! });
}

export const ridesOf = (kept: readonly KeptPack[]): KeptPack | undefined => kept.find((k) => k.id === RIDES_ID);

/** The squares of the maps downloaded by hand. */
export const handSquares = (kept: readonly KeptPack[]): Set<string> => new Set(kept.flatMap((k) => (k.id === RIDES_ID ? [] : Object.keys(k.squares ?? {}))));

/** The squares that count toward the limit, with their sizes. */
function counted(kept: readonly KeptPack[]): [id: string, bytes: number][] {
  const hand = handSquares(kept);
  return Object.entries(ridesOf(kept)?.squares ?? {}).flatMap(([id, [bytes]]) => (hand.has(id) ? [] : [[id, bytes]]));
}

const total = (squares: readonly [string, number][]) => squares.reduce((sum, [, bytes]) => sum + bytes, 0);

/** What of the limit is taken. */
export const ridesBytes = (kept: readonly KeptPack[]): number => total(counted(kept));

const usedAt = (): Record<string, number> => readJson<Record<string, number>>(USED_KEY) ?? {};

/** Notes that these squares of the pool were used now; those of no pool, or gone from it, are forgotten. */
export function noteUsed(kept: readonly KeptPack[], ids: Iterable<string>, nowMs: number = Date.now()): void {
  const squares = ridesOf(kept)?.squares ?? {};
  const before = usedAt();
  const now = new Set(ids);
  const next = Object.keys(squares).map((id) => [id, now.has(id) ? nowMs : (before[id] ?? 0)] as const);
  writeJson(USED_KEY, next.length ? Object.fromEntries(next) : null);
}

/** The squares along the route being ridden: never let go until the ride ends. */
let ridden: ReadonlySet<string> = new Set();
export const setRidden = (ids: Iterable<string>): void => void (ridden = new Set(ids));
/** Whether the ride under way uses all of these. */
export const allRidden = (ids: readonly string[]): boolean => ids.length > 0 && ids.every((id) => ridden.has(id));
/** What the ride under way takes of the limit, but for `ids`. */
export const riddenBytes = (kept: readonly KeptPack[], ids: readonly string[]): number => total(counted(kept).filter(([id]) => ridden.has(id) && !ids.includes(id)));

/** The squares that may go: not those of `keep`, the ride under way or a map downloaded by hand. */
const loose = (kept: readonly KeptPack[], keep: ReadonlySet<string>) => counted(kept).filter(([id]) => !keep.has(id) && !ridden.has(id));

/** How many bytes trimRides could free at most. */
export const looseBytes = (kept: readonly KeptPack[], keep: ReadonlySet<string>): number => total(loose(kept, keep));

/**
 * `kept` with the pool's least recently used squares dropped until it is within `limit` and `free` bytes are freed; only
 * those that may go (loose). The same array where nothing goes.
 */
export function trimRides(kept: KeptPack[], keep: ReadonlySet<string>, limit = rideLimitBytes(), free = 0): KeptPack[] {
  const pool = ridesOf(kept);
  if (!pool) return kept;
  const used = usedAt();
  let over = Math.max(ridesBytes(kept) - limit, free);
  const gone = new Set<string>();
  for (const [id, bytes] of loose(kept, keep).sort((a, b) => (used[a[0]] ?? 0) - (used[b[0]] ?? 0))) {
    if (over <= 0) break;
    gone.add(id);
    over -= bytes;
  }
  if (!gone.size) return kept;
  const left = Object.fromEntries(Object.entries(pool.squares ?? {}).filter(([id]) => !gone.has(id)));
  const bytes = Object.values(left).reduce((sum, [one]) => sum + one, 0);
  return kept.flatMap((k) => (k !== pool ? [k] : bytes ? [{ ...pool, squares: left, bytes }] : []));
}
