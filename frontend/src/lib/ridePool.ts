/**
 * "Along your rides": the one kept map (lib/regionPack.ts) that rides fill, not the rider by hand. The owner, 2026-12-25:
 * "just automatically download as rides are planned up to a specific limit, then delete to make room", "delete the ones
 * that have not been used least recently". Its limit, whether it fills by itself, and which of its squares go first.
 *
 * A square a map downloaded by hand claims too is never deleted here and does not count toward the limit. Which squares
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

/** Who claims a file, in place of a map's id, for squares still downloading to the rides' own map. */
export const RIDES_COMING = "rides, coming";

/** Every file on the phone by its database key, with the maps that claim it, and those whose bytes are gone (lib/regionPack.ts claims). */
export interface Claims {
  by: ReadonlyMap<string, ReadonlySet<string>>;
  lost: ReadonlySet<string>;
}

interface Counted {
  id: string;
  bytes: number;
  /** Nothing else claims it: its bytes are freed when it goes. */
  alone: boolean;
}

/** The pool's squares that count toward the limit: on the phone, and for the rides alone. */
function counted(kept: readonly KeptPack[], { by, lost }: Claims): Counted[] {
  return Object.entries(ridesOf(kept)?.squares ?? {}).flatMap(([id, [bytes, sha256]]) => {
    const others = [...(by.get(sha256) ?? [])].filter((one) => one !== RIDES_ID);
    return lost.has(sha256) || others.some((one) => one !== RIDES_COMING) ? [] : [{ id, bytes, alone: !others.length }];
  });
}

const total = (squares: readonly Counted[]) => squares.reduce((sum, { bytes }) => sum + bytes, 0);

/** What of the limit is taken. */
export const ridesBytes = (kept: readonly KeptPack[], claims: Claims): number => total(counted(kept, claims));

const usedAt = (): Record<string, number> => readJson<Record<string, number>>(USED_KEY) ?? {};

/** Notes that these squares of the pool were used now; those of no pool, or gone from it, are forgotten. */
export function noteUsed(kept: readonly KeptPack[], ids: Iterable<string>, nowMs: number = Date.now()): void {
  const squares = ridesOf(kept)?.squares ?? {};
  const before = usedAt();
  const now = new Set(ids);
  const next = Object.keys(squares).map((id) => [id, now.has(id) ? nowMs : (before[id] ?? 0)] as const);
  writeJson(USED_KEY, next.length ? Object.fromEntries(next) : null);
}

/** The squares along every line the ride under way has had: never let go until it ends. */
let ridden: ReadonlySet<string> = new Set();
export const setRidden = (ids: Iterable<string>): void => void (ridden = new Set(ids));
export const holdRidden = (ids: Iterable<string>): void => setRidden([...ridden, ...ids]);
/** Whether the ride under way uses all of these. */
export const allRidden = (ids: readonly string[]): boolean => ids.length > 0 && ids.every((id) => ridden.has(id));
/** The pool's squares the ride under way holds, with their bytes: what it takes of the limit. */
export const riddenSquares = (kept: readonly KeptPack[], claims: Claims): Map<string, number> => new Map(counted(kept, claims).flatMap(({ id, bytes }) => (ridden.has(id) ? [[id, bytes] as const] : [])));

const NONE: ReadonlySet<string> = new Set();
/** The squares that may go: not those of `keep`, the ride under way, or anything else that claims them. */
const loose = (kept: readonly KeptPack[], claims: Claims, keep: ReadonlySet<string>) => counted(kept, claims).filter(({ id, alone }) => alone && !keep.has(id) && !ridden.has(id));

/** How many bytes trimRides could free at most. */
export const looseBytes = (kept: readonly KeptPack[], claims: Claims, keep: ReadonlySet<string>): number => total(loose(kept, claims, keep));

/**
 * `kept` with the pool's least recently used squares dropped until it is within `limit` and `free` bytes are freed; only
 * those that may go (loose). The same array where nothing goes.
 */
export function trimRides(kept: KeptPack[], claims: Claims, keep: ReadonlySet<string> = NONE, limit = rideLimitBytes(), free = 0): KeptPack[] {
  const pool = ridesOf(kept);
  if (!pool) return kept;
  const used = usedAt();
  let over = Math.max(ridesBytes(kept, claims) - limit, free);
  const gone = new Set<string>();
  for (const { id, bytes } of loose(kept, claims, keep).sort((a, b) => (used[a.id] ?? 0) - (used[b.id] ?? 0))) {
    if (over <= 0) break;
    gone.add(id);
    over -= bytes;
  }
  if (!gone.size) return kept;
  const left = Object.fromEntries(Object.entries(pool.squares ?? {}).filter(([id]) => !gone.has(id)));
  const bytes = Object.values(left).reduce((sum, [one]) => sum + one, 0);
  return kept.flatMap((k) => (k !== pool ? [k] : bytes ? [{ ...pool, squares: left, bytes }] : []));
}
