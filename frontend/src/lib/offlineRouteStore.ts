/**
 * Where the routes kept for offline live (WEB-NAV-plan.md section 8, phase P3; OWNER-DECISIONS 465a;
 * the pure part is lib/offlineRoutes.ts, the keeping itself lib/offlineKeep.ts):
 *
 * - IndexedDB, database OFFLINE_DB: `routes` (one record per kept route: the plan, its API answer,
 *   the tiles and ranges it uses) and `ranges` (the base map's byte ranges, keyed "offset:length" and
 *   the archive's ETag, so routes kept before and after the file was replaced each have their own; those
 *   kept before v0.50.0 are keyed "offset:length" alone).
 * - Cache Storage, bucket OFFLINE_BUCKET: the stress tiles, the style's glyphs and its sprite, by URL.
 *   The service worker reads the glyphs and sprite from it (src/sw/swCore.mjs, the "kept" rule); the
 *   page's stress protocol reads the tiles (corridorStore.ts `corridorStress`).
 *
 * Kept apart from a ride's corridor (corridorStore.ts: CORRIDOR_BUCKET, CORRIDOR_DB), which End ride
 * clears; nothing here is cleared but by the rider's Remove. This module imports nothing of the
 * corridor's, so the corridor can read it (a kept route's ranges answer when the network fails).
 * Nothing here holds a position.
 */
import type { KeptRange, RangeStore } from "./corridor.ts";
import { keptDatabase, resultOf } from "./keptDatabase.ts";
import type { KeptRoute } from "./offlineRoutes.ts";

export const OFFLINE_DB = "routemaker-offline";
/** Also named in src/sw/swCore.mjs (a test holds the two equal). */
export const OFFLINE_BUCKET = "routemaker-offline-v1";
/** How many routes are kept (a count, never a place), so the page knows without opening the database. */
const COUNT_KEY = "routemaker.offlineRoutes";

type Store = "routes" | "ranges";

const db = keptDatabase(OFFLINE_DB, (made) => {
  made.createObjectStore("routes", { keyPath: "id" });
  made.createObjectStore("ranges", { keyPath: "key" });
});

function run<T>(name: Store, mode: IDBTransactionMode, act: (store: IDBObjectStore) => IDBRequest<T>): Promise<T> {
  return db(name, mode, (tx) => resultOf(act(tx.objectStore(name))));
}

// ---- The routes ------------------------------------------------------------------------------------

/** For the list on screen: [] when the database cannot be read. Never for deciding what to free. */
export async function listKept<A = unknown>(): Promise<KeptRoute<A>[]> {
  try {
    return await listKeptOrThrow<A>();
  } catch {
    return [];
  }
}

/**
 * Every kept route, or a throw when the database cannot be read (iOS drops the connection after the app
 * is in the background: "Connection to Indexed Database server lost"). Whatever decides what to free
 * reads this one, so a failed read frees nothing rather than everything.
 */
export async function listKeptOrThrow<A = unknown>(): Promise<KeptRoute<A>[]> {
  const all = await run<KeptRoute<A>[]>("routes", "readonly", (s) => s.getAll() as IDBRequest<KeptRoute<A>[]>);
  writeCount(all.length);
  return all;
}

export async function putKept(route: KeptRoute): Promise<void> {
  await run("routes", "readwrite", (s) => s.put(route));
  await recount();
}

/** Write a kept route's record again, only where it is still there from that keep: one removed meanwhile stays removed. */
export async function rewriteKept(route: KeptRoute): Promise<void> {
  await db("routes", "readwrite", async (tx) => {
    const routes = tx.objectStore("routes");
    const there: KeptRoute | undefined = await resultOf(routes.get(route.id));
    if (there?.savedAt === route.savedAt) await resultOf(routes.put(route));
  });
}

export async function getKept<A = unknown>(id: string): Promise<KeptRoute<A> | undefined> {
  try {
    return await run<KeptRoute<A> | undefined>("routes", "readonly", (s) => s.get(id) as IDBRequest<KeptRoute<A> | undefined>);
  } catch {
    return undefined;
  }
}

export async function deleteKept(id: string): Promise<void> {
  await run("routes", "readwrite", (s) => s.delete(id));
  await recount();
}

/** The count anyKept reads, after a route is kept or removed. */
async function recount(): Promise<void> {
  try {
    writeCount(await run<number>("routes", "readonly", (s) => s.count()));
  } catch {
    // Left as it was: listKept counts again.
  }
}

function writeCount(n: number): void {
  try {
    if (n > 0) localStorage.setItem(COUNT_KEY, String(n));
    else localStorage.removeItem(COUNT_KEY);
  } catch {
    // No storage: the page opens the database when it needs to know.
  }
}

/** Whether any route is kept, as last counted (no database opened). */
export function anyKept(): boolean {
  try {
    return Number(localStorage.getItem(COUNT_KEY) ?? "0") > 0;
  } catch {
    return false;
  }
}

// ---- The base map's ranges -------------------------------------------------------------------------

/** The base map file's first piece, which every reader of it asks for first (pmtiles). */
const HEADER = "0:16384";

/** A range as this store keeps it: its key names the file (its ETag) too. */
export function ofFile(range: KeptRange): KeptRange {
  return { ...range, key: `${range.key} ${range.etag}` };
}

/** The header of each base map file a kept route has pieces of, the last kept first. */
export async function keptHeaders(): Promise<KeptRange[]> {
  if (!anyKept()) return [];
  const all = await run<(KeptRange & { at?: number })[]>("ranges", "readonly", (s) => s.getAll(IDBKeyRange.bound(HEADER, `${HEADER} \uffff`)));
  return all.sort((a, b) => (b.at ?? 0) - (a.at ?? 0));
}

/**
 * The kept ranges, for the archive's source when the network fails (corridor.ts CorridorSource `fallback`): of the file
 * with this ETag, or, for the header asked with none, of the file kept last.
 */
export const keptRanges: Pick<RangeStore, "get"> = {
  async get(key: string, etag?: string): Promise<KeptRange | undefined> {
    // With nothing kept, the database is not opened: a first open takes about a second, and a base map
    // refusal held back that long keeps MapLibre's style from loading (DEVELOPMENT, N5).
    if (!anyKept()) return undefined;
    if (etag === undefined) return (await keptHeaders())[0];
    const read = (name: string) => run<KeptRange | undefined>("ranges", "readonly", (s) => s.get(name) as IDBRequest<KeptRange | undefined>);
    const kept = (await read(`${key} ${etag}`)) ?? (await read(key));
    return kept?.etag === etag ? kept : undefined;
  },
};

/** Every kept range's key (for the sweep of what no route names). */
export async function rangeKeys(): Promise<string[]> {
  return (await run<IDBValidKey[]>("ranges", "readonly", (s) => s.getAllKeys())).map(String);
}

/** Every URL in the kept routes' bucket, absolute ([] when there is none: it is not created). */
export async function tileKeys(): Promise<string[]> {
  if (typeof caches === "undefined" || !(await caches.has(OFFLINE_BUCKET))) return [];
  return (await (await caches.open(OFFLINE_BUCKET)).keys()).map((r) => r.url);
}

/** Whether the bucket exists at all (no bucket is created by asking). */
export async function hasBucket(): Promise<boolean> {
  try {
    return typeof caches !== "undefined" && (await caches.has(OFFLINE_BUCKET));
  } catch {
    return false;
  }
}

export async function putRange(range: KeptRange): Promise<void> {
  await run("ranges", "readwrite", (s) => s.put({ ...range, at: Date.now() }));
}

export async function deleteRanges(keys: readonly string[]): Promise<void> {
  if (!keys.length) return;
  await db("ranges", "readwrite", (tx) => Promise.all(keys.map((key) => resultOf(tx.objectStore("ranges").delete(key)))));
}

// ---- The tiles, glyphs and sprite ------------------------------------------------------------------

/**
 * A kept stress tile, for the stress protocol when the network fails: of this URL's edit generation
 * (`?rev=`), or with `anyRev` of any (an admin's edit since it was kept still leaves the older tile).
 */
export async function keptTile(url: string, anyRev = false): Promise<ArrayBuffer | null> {
  try {
    if (typeof caches === "undefined" || !anyKept()) return null;
    const cache = await caches.open(OFFLINE_BUCKET);
    const hit = (await cache.match(url)) ?? (anyRev ? await cache.match(url, { ignoreSearch: true }) : undefined);
    return hit ? await hit.arrayBuffer() : null;
  } catch {
    return null;
  }
}

export async function hasTile(url: string): Promise<boolean> {
  try {
    if (typeof caches === "undefined") return false;
    return !!(await (await caches.open(OFFLINE_BUCKET)).match(url));
  } catch {
    return false;
  }
}

export async function putTile(url: string, response: Response): Promise<void> {
  await (await caches.open(OFFLINE_BUCKET)).put(url, response);
}

export async function deleteTiles(urls: readonly string[]): Promise<void> {
  if (!urls.length || typeof caches === "undefined") return;
  const cache = await caches.open(OFFLINE_BUCKET);
  await Promise.all(urls.map((url) => cache.delete(url)));
}

// ---- Asking the browser to keep it ------------------------------------------------------------------

/** `navigator.storage.persist()`, asked at the rider's press (plan section 8): true, false, or null where there is none. */
export async function askPersist(): Promise<boolean | null> {
  try {
    const storage = typeof navigator === "undefined" ? undefined : navigator.storage;
    if (!storage?.persist) return null;
    if (await storage.persisted?.()) return true;
    return await storage.persist();
  } catch {
    return null;
  }
}

export async function persisted(): Promise<boolean | null> {
  try {
    const storage = typeof navigator === "undefined" ? undefined : navigator.storage;
    return storage?.persisted ? await storage.persisted() : null;
  } catch {
    return null;
  }
}
