/**
 * The browser's side of the ride's corridor (lib/corridor.ts; WEB-NAV-plan.md section 6): where the
 * tiles are kept and how the map reads them back.
 *
 * - Stress tiles: Cache Storage, bucket CORRIDOR_BUCKET, keyed by the tile's URL without its `?rev=`
 *   (the edit generation, lib/tileRev.ts), which is kept beside it. During a ride the stress protocol
 *   (stressProtocol.ts) reads a kept tile of the same generation first, and when the network fails or
 *   hangs, one of any generation (an admin's edit mid-ride still leaves the older tile for a dead spot).
 *   It keeps the tiles the map itself loads during a ride. Outside a ride nothing is read or opened.
 * - Base map: the pmtiles protocol's archive is a `CorridorSource` over a `RangeSource` (rangeSource.ts), with
 *   its byte ranges kept in IndexedDB (database CORRIDOR_DB).
 * - Glyphs and sprites: fetched once at Start ride into the browser's HTTP cache, which keeps them a day
 *   (Caddyfile: `/basemap/fonts/*` and `/sprites/*` are `private, max-age=86400`) and answers MapLibre's
 *   own requests from it with no network; Cache Storage would not, since MapLibre does not read it.
 *
 * Kept up to CORRIDOR_KEEP_MS for the same route (the owner, 2026-11-01: battery audit), keyed by its hash in the
 * stamp, so a ride resumed after a reload, Undo after End ride, or the same route again that day reads the tiles back
 * instead of fetching up to MAX_JOBS again. Another route's Start ride deletes them first, and a page load after
 * CORRIDOR_KEEP_MS deletes them (`sweepCorridor`). They are map data, not the rider's track: nothing here holds a
 * position, and the stamp holds only a time, a hash and a byte count.
 *
 * The routes kept for offline (phase P3, lib/offlineRouteStore.ts) are a separate store this module
 * only reads, after its own, when the network fails; End ride never clears them. In the installed app,
 * End ride first hands what the ride kept to the last ride's kept route (`endCorridor(handOn)`).
 */
import { PMTiles, ResolvedValueCache, SharedPromiseCache, type Entry, type Header, type Source } from "pmtiles";
import { BASEMAP } from "../stressStyle.js";
import {
  ByteBudget,
  CorridorSource,
  glyphUrls,
  keptForRoute,
  prefetchCorridor,
  readStamp,
  routeHash,
  sweepDue,
  type CorridorStamp,
  type KeptRange,
  type PrefetchResult,
  type RangeStore,
  type TileJob,
} from "./corridor.ts";
import { climbCells, readClimbsFrom, readClimbsOn } from "./climbs.ts";
import type { LonLat } from "./geo.ts";
import { keptDatabase, resultOf } from "./keptDatabase.ts";
import { readIntervalsLayer } from "./intervals.ts";
import { keptHeaders, keptRanges, keptTile } from "./offlineRouteStore.ts";
import { RangeSource } from "./rangeSource.ts";
import { fetchTile, httpUrl } from "./stressProtocol.ts";

export const CORRIDOR_BUCKET = "routemaker-corridor-v1";
export const CORRIDOR_DB = "routemaker-corridor";
/** Set while something may be kept, so the next page load knows to clear it (a time, never a place). */
export const CORRIDOR_KEY = "routemaker.corridor";
/** The kept tile's edit generation, beside it in Cache Storage. */
const REV_HEADER = "X-Corridor-Rev";

const budget = new ByteBudget();

function indexedDbStore(): RangeStore & { all(): Promise<KeptRange[]> } {
  const db = keptDatabase(CORRIDOR_DB, (made) => void made.createObjectStore("ranges", { keyPath: "key" }));
  function read<T>(act: (store: IDBObjectStore) => IDBRequest<T>): Promise<T> {
    return db("ranges", "readonly", (tx) => resultOf(act(tx.objectStore("ranges"))));
  }
  // A write is done when its transaction completes; a quota error arrives as the transaction's abort.
  const write = (act: (store: IDBObjectStore) => void): Promise<void> =>
    db(
      "ranges",
      "readwrite",
      (tx) =>
        new Promise<void>((resolve, reject) => {
          tx.oncomplete = () => resolve();
          tx.onabort = () => reject(tx.error ?? new DOMException("aborted", "AbortError"));
          tx.onerror = () => reject(tx.error);
          act(tx.objectStore("ranges"));
        }),
    );
  return {
    get: (key) => read<KeptRange | undefined>((s) => s.get(key) as IDBRequest<KeptRange | undefined>),
    put: (range) => write((s) => void s.put(range)),
    clear: () => write((s) => void s.clear()),
    all: () => read<KeptRange[]>((s) => s.getAll() as IDBRequest<KeptRange[]>),
  };
}

function emptyStore(): RangeStore & { all(): Promise<KeptRange[]> } {
  return { get: async () => undefined, put: async () => undefined, clear: async () => undefined, all: async () => [] };
}

const rangeStore = typeof indexedDB === "undefined" ? emptyStore() : indexedDbStore();
// The routes kept for offline (lib/offlineRouteStore.ts, phase P3) answer after the ride's own store
// when the network fails, so the installed app shows the map along a kept route with no signal.
const source = new CorridorSource(new RangeSource(BASEMAP.path), rangeStore, budget, keptRanges, () => storedStamp() !== null);

/**
 * pmtiles' own cache keeps a header or a directory that failed to load, and answers every later read with that failure:
 * one lost request left the base map blank until a reload. This one forgets a failure, so the next read asks again.
 */
export class AskAgainCache extends SharedPromiseCache {
  private forgetFailed<T>(key: string, asked: Promise<T>): Promise<T> {
    const held = this.cache.get(key);
    asked.catch(() => this.cache.get(key) === held && this.cache.delete(key));
    return asked;
  }
  override getHeader(from: Source): Promise<Header> {
    return this.forgetFailed(from.getKey(), super.getHeader(from));
  }
  override getDirectory(from: Source, offset: number, length: number, header: Header, signal?: AbortSignal): Promise<Entry[]> {
    // The key as pmtiles writes it (offlineMapFile.test.ts fails if that changes).
    return this.forgetFailed(`${from.getKey()}|${header.etag || ""}|${offset}|${length}`, super.getDirectory(from, offset, length, header, signal));
  }
  override async invalidate(from: Source): Promise<void> {
    const asked = super.invalidate(from);
    const key = from.getKey();
    this.invalidations.get(key)?.catch(() => this.invalidations.delete(key));
    return asked;
  }
}

/** Each base map file the kept routes have pieces of, by its header's key: read from the phone alone. */
const keptFiles = new Map<string, PMTiles>();

/**
 * The archive, and for a tile it cannot give (no network), the kept routes' own files: a route kept before the server's
 * file was replaced has pieces of the old one, which the new one's directories do not find.
 */
class KeptRoutesArchive extends PMTiles {
  override async getZxy(...[z, x, y, signal]: Parameters<PMTiles["getZxy"]>): ReturnType<PMTiles["getZxy"]> {
    try {
      return await super.getZxy(z, x, y, signal);
    } catch (error) {
      if (signal?.aborted) throw error;
      for (const header of await keptHeaders().catch(() => [])) {
        const getBytes = async (offset: number, length: number, _signal?: AbortSignal, etag?: string) => {
          const kept = etag === undefined ? header : await keptRanges.get(`${offset}:${length}`, etag);
          if (!kept) throw error;
          return kept;
        };
        // Only what was read is remembered: a piece missing now may be kept later.
        const file = keptFiles.get(header.key) ?? new PMTiles({ getKey: () => header.key, getBytes }, new ResolvedValueCache());
        keptFiles.set(header.key, file);
        const tile = await file.getZxy(z, x, y).catch(() => undefined);
        if (tile) return tile;
      }
      throw error;
    }
  }
}

/** The base map's archive for the pmtiles protocol (MapView adds it), keyed as the style's URL names it. */
export const basemapArchive: PMTiles = new KeptRoutesArchive(source, new AskAgainCache());

/**
 * The ride's own reader of the same file, new at each Start ride. The map's has the header and the directories in memory
 * from before the ride, so it asks for neither again and they were not kept: a page opened again with no signal could
 * not find the tiles that were.
 */
let rideArchive: PMTiles = basemapArchive;

// ---- Stress tiles ---------------------------------------------------------------------------------

let keepingStress = false;

/** The tile's key (its URL without `rev`) and its edit generation ("" for none). */
export function stressKey(url: string): { key: string; rev: string } {
  const parsed = new URL(url, "http://localhost");
  const rev = parsed.searchParams.get("rev") ?? "";
  parsed.searchParams.delete("rev");
  const key = /^[a-z]+:\/\//i.test(url) ? parsed.href : `${parsed.pathname}${parsed.search}`;
  return { key, rev };
}

/** The stress protocol's offline side (stressProtocol.ts `registerStressProtocol`). */
export const corridorStress = {
  riding: () => keepingStress,
  /** A tile kept for this ride, else one kept with a route for offline (lib/offlineRouteStore.ts). */
  async kept(url: string, anyRev = false): Promise<ArrayBuffer | null> {
    return (await keptForRide(url, anyRev)) ?? (await keptTile(url, anyRev));
  },
  async keep(url: string, data: ArrayBuffer): Promise<boolean> {
    if (!keepingStress || typeof caches === "undefined" || !budget.take(data.byteLength)) return false;
    try {
      const { key, rev } = stressKey(url);
      const headers = { "Content-Type": "application/x-protobuf", [REV_HEADER]: rev };
      await (await caches.open(CORRIDOR_BUCKET)).put(key, new Response(data.slice(0), { headers }));
      return true;
    } catch {
      // A quota or storage refusal: the bytes were not kept.
      budget.give(data.byteLength);
      return false;
    }
  },
};

/** The ride's own kept tile of this URL's edit generation, or with `anyRev` of any. */
async function keptForRide(url: string, anyRev = false): Promise<ArrayBuffer | null> {
  // Outside a ride nothing is kept, and the bucket is not opened (which would create it).
  if (!keepingStress || typeof caches === "undefined") return null;
  try {
    const { key, rev } = stressKey(url);
    const hit = await (await caches.open(CORRIDOR_BUCKET)).match(key);
    if (!hit || (!anyRev && (hit.headers.get(REV_HEADER) ?? "") !== rev)) return null;
    return await hit.arrayBuffer();
  } catch {
    return null;
  }
}

// ---- The style ------------------------------------------------------------------------------------

let style: { glyphs: string; sprite: string; stacks: string[] } | null = null;
let stressTemplate: (() => string) | null = null;

/** MapView, as it builds the map: what the prefetch asks for besides the tiles. */
export function setCorridorStyle(glyphs: string, sprite: string, stacks: string[], stressTiles: () => string): void {
  style = { glyphs, sprite, stacks };
  stressTemplate = stressTiles;
}

/**
 * Both flavours' sprites from the one the map opened with (lib/mapFlavour.ts spriteFor: `.../sprites/v4/<flavour>`):
 * a ride can turn dark at dusk or in a tunnel, or light at dawn, with no signal, and the other's icons must be kept
 * too (the owner, 2026-11-01: battery audit). Any other sprite is as given.
 */
export function bothSprites(sprite: string): string[] {
  const flavour = /\/(light|dark)$/.exec(sprite);
  if (!flavour) return [sprite];
  const base = sprite.slice(0, flavour.index);
  return [`${base}/light`, `${base}/dark`];
}

/** The style's glyph and sprite URLs a ride's labels and icons need ([] before the style has loaded). */
export function styleExtraUrls(): string[] {
  if (!style) return [];
  const scale = typeof devicePixelRatio === "number" && devicePixelRatio > 1 ? "@2x" : "";
  return [...glyphUrls(style.glyphs, style.stacks), ...bothSprites(style.sprite).flatMap((sprite) => [`${sprite}${scale}.json`, `${sprite}${scale}.png`])];
}

/** A stress tile's URL as the map asks for it, or null before the style has loaded. */
export function stressTileUrl(z: number, x: number, y: number): string | null {
  if (!stressTemplate) return null;
  return httpUrl(stressTemplate()).replace("{z}", String(z)).replace("{x}", String(x)).replace("{y}", String(y));
}

async function fetchExtras(signal: AbortSignal): Promise<void> {
  for (const url of styleExtraUrls()) {
    if (signal.aborted) return;
    // Into the HTTP cache (a day's max-age); the body is read so the entry is complete.
    await fetch(url, { signal }).then((r) => r.arrayBuffer()).catch(() => undefined);
  }
}

/** One tile fetched and kept; true only when it (and for the base map, every range it read) was kept. */
async function fetchJob(job: TileJob, signal: AbortSignal): Promise<boolean> {
  if (job.kind === "base") {
    const before = source.keepFailures;
    await rideArchive.getZxy(job.z, job.x, job.y, signal);
    return source.keepFailures === before;
  }
  const url = stressTileUrl(job.z, job.x, job.y);
  if (url === null) return false;
  if (await keptForRide(url)) return true;
  // Through the page's queue (two in flight at most, the API's per-client cap) and its backoff.
  const data = await fetchTile(url, { signal });
  return corridorStress.keep(url, data);
}

/** The map cells along `line` (lib/cellStore.ts), the climbs' and intervals' too while their layer is on, fetched for the service worker to keep. Best effort: whether all are in. */
export const keepSquares = (line: readonly LonLat[], signal?: AbortSignal): Promise<boolean> =>
  import("./cellStore.ts").then((m) => m.mapCells.keep(line, signal, [...(readClimbsOn() ? climbCells(readClimbsFrom()) : []), ...(readIntervalsLayer() ? ["intervals"] : [])])).catch(() => false);

// ---- The ride's corridor --------------------------------------------------------------------------

let done = new Set<string>();
let running: AbortController | null = null;
/** Bumped by End ride: a keepCorridor still waiting on a clear when it comes starts nothing. */
let generation = 0;
/** The clears in order, so a quick Start ride after End ride waits for the last one to finish. */
let clearing: Promise<void> = Promise.resolve();

/** The route kept now (its hash) and since when; null when nothing is. */
let keptNow: { at: number; route: string } | null = null;

function stamp(): void {
  if (!keptNow) return;
  try {
    localStorage.setItem(CORRIDOR_KEY, JSON.stringify({ ...keptNow, bytes: budget.bytes } satisfies CorridorStamp));
  } catch {
    // No storage: the next page load clears anyway (sweepCorridor).
  }
}

function storedStamp(): string | null {
  try {
    return localStorage.getItem(CORRIDOR_KEY);
  } catch {
    return null;
  }
}

function stopped(): PrefetchResult {
  return { kept: 0, failed: 0, total: 0, stress: { kept: 0, total: 0 }, base: { kept: 0, total: 0 }, capped: false, stopped: true };
}

async function clearKept(): Promise<void> {
  budget.reset();
  keptNow = null;
  try {
    localStorage.removeItem(CORRIDOR_KEY);
  } catch {
    // As in stamp().
  }
  await source.clear();
  try {
    if (typeof caches !== "undefined") await caches.delete(CORRIDOR_BUCKET);
  } catch {
    // Nothing kept, or storage refused.
  }
}

function stopNow(): void {
  running?.abort();
  running = null;
  keepingStress = false;
  source.keeping = false;
  rideArchive = basemapArchive;
  done = new Set();
}

function stopKeeping(): Promise<void> {
  stopNow();
  clearing = clearing.then(clearKept, clearKept);
  return clearing;
}

/**
 * Fetch and keep the corridor of `line`: at Start ride (`first`) and for each re-plan's new route (a newer call stops
 * an older one's fetching; what it kept stays). At Start ride, what was kept for the same route under CORRIDOR_KEEP_MS
 * ago stays and is read back rather than fetched again (each tile already kept costs no request); anything else kept
 * is deleted first (the owner, 2026-11-01: battery audit).
 */
export async function keepCorridor(line: readonly LonLat[], first = false): Promise<PrefetchResult> {
  running?.abort();
  const ticket = generation;
  let reuse: CorridorStamp | null = null;
  if (first) {
    const route = routeHash(line);
    const now = Date.now();
    const kept = readStamp(storedStamp());
    if (keptForRoute(kept, route, now)) {
      reuse = kept;
      stopNow();
      await clearing;
    } else {
      await stopKeeping();
      reuse = { at: now, route, bytes: 0 };
    }
  } else await clearing;
  if (ticket !== generation) return stopped();
  if (reuse) {
    // A new page knows the kept bytes only from the stamp; the same page's budget has them already.
    const bytes = Math.max(budget.bytes, reuse.bytes);
    budget.reset();
    budget.take(bytes);
    keptNow = { at: reuse.at, route: reuse.route };
  }
  // Another call may have started while this one waited: a re-plan never leaves two prefetches running.
  running?.abort();
  const controller = new AbortController();
  running = controller;
  keepingStress = true;
  source.keeping = true;
  if (first) rideArchive = new PMTiles(source, new AskAgainCache());
  stamp();
  void keepSquares(line, controller.signal);
  const result = await prefetchCorridor(line, { fetch: fetchJob, extras: done.size ? undefined : fetchExtras, full: () => budget.full, signal: controller.signal, done });
  // The bytes kept, for a later page's budget.
  if (running === controller) stamp();
  return result;
}

/** What the ride kept, for the installed app's last-ride route (lib/offlineKeep.ts `lastRideAdopter`). */
export interface CorridorSnapshot {
  ranges: KeptRange[];
  /** Each stress tile under the URL the map asks for (with its `?rev=`, as kept beside it). */
  tiles: { url: string; data: ArrayBuffer }[];
}

async function snapshot(): Promise<CorridorSnapshot> {
  const ranges = await rangeStore.all().catch(() => [] as KeptRange[]);
  const tiles: CorridorSnapshot["tiles"] = [];
  try {
    if (typeof caches !== "undefined" && (await caches.has(CORRIDOR_BUCKET))) {
      const cache = await caches.open(CORRIDOR_BUCKET);
      for (const request of await cache.keys()) {
        const hit = await cache.match(request);
        if (!hit) continue;
        const rev = hit.headers.get(REV_HEADER) ?? "";
        const url = new URL(request.url);
        if (rev) url.searchParams.set("rev", rev);
        tiles.push({ url: url.href, data: await hit.arrayBuffer() });
      }
    }
  } catch {
    // What could be read is handed on.
  }
  return { ranges, tiles };
}

/**
 * End ride: stop fetching and keeping. What was kept stays, for the same route, until CORRIDOR_KEEP_MS after it was
 * first fetched (the owner, 2026-11-01: battery audit): Undo, a resumed ride or the same route again the same day
 * reads it back. `handOn`, when given (the installed app's last ride, OWNER-DECISIONS 465a), is shown what the ride
 * kept, and copies it.
 */
export function endCorridor(handOn?: (kept: CorridorSnapshot) => Promise<void>): Promise<void> {
  generation += 1;
  // Keeping stops at once; the hand-on runs inside the clears' chain, after any earlier clear, so a Start ride that
  // comes while it runs waits for it (keepCorridor awaits `clearing`) and is never stopped by it afterwards.
  stopNow();
  stamp();
  if (!handOn) return clearing;
  const hand = async () => {
    try {
      await handOn(await snapshot());
    } catch {
      // The last ride keeps its route without the map; the ride's own copy stays its day all the same.
    }
  };
  clearing = clearing.then(hand, hand);
  return clearing;
}

/** Delete everything kept now, whatever the route (no ride is using it). */
export function clearCorridor(): Promise<void> {
  generation += 1;
  return stopKeeping();
}

/**
 * The installed app hidden mid-ride (review RIDE-1): `handOn` is shown what the ride has kept so far,
 * and copies it, as End ride's would, since a closed app never gets to End ride and the next page
 * load's sweep clears the ride's copy. Keeping goes on; it runs in the clears' chain like End ride's.
 */
export function copyCorridor(handOn: (kept: CorridorSnapshot) => Promise<void>): Promise<void> {
  const hand = async () => {
    try {
      await handOn(await snapshot());
    } catch {
      // The last ride keeps what an earlier copy gave it; End ride copies again.
    }
  };
  clearing = clearing.then(hand, hand);
  return clearing;
}

/**
 * At page load no ride is on: what an earlier page kept is deleted once it is CORRIDOR_KEEP_MS old (or its stamp
 * cannot be read, or storage cannot say); younger, it waits for the same route's Start ride (the owner, 2026-11-01:
 * battery audit). A page that never rode opens nothing.
 */
export function sweepCorridor(now: number = Date.now()): void {
  let due = true;
  try {
    due = sweepDue(localStorage.getItem(CORRIDOR_KEY), now);
  } catch {
    // Cannot tell: clear.
  }
  if (due) void clearCorridor();
}
