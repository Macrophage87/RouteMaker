/**
 * The region packs for riding off grid (Stephen, 2026-11-12: "the one mile would be a default, with a whole region pack
 * an optional download. Potentially split it by subregion"): the whole road network of a riding area, downloaded in
 * Settings' Maps for no signal and kept on this device, so a ride with no signal finds its way back to the route even
 * beyond the mile kept with the route (lib/offlineWayBack.ts).
 *
 * Any number of areas can be kept (Stephen, 2026-11-15: "a popout where you can download one or all, and delete one or
 * all from your phone to save space. It should tell you what's on it"). "All" is the one whole-map pack, not every area
 * (the areas overlap a mile at their borders, so the one file is smaller), and keeping it removes the separate areas.
 * A ride opens only the kept pack that covers the rider (packFor), one at a time, so a phone never holds two in memory.
 *
 * The packs are listed by GET /api/offline/packs and served as gzip JSON (core/offline_packs.py), each with the area it
 * covers. Each is kept compressed in IndexedDB (REGION_PACK_DB) under its id, checked against its checksum, and opened
 * (unzipped and read) only for a ride. Their names, sizes and areas are also kept in localStorage, so Settings and a
 * ride with no signal know them without opening the database. Map data only: nothing about the rider.
 */
import type { LonLat } from "./geo.ts";
import { readableGraph, type CorridorGraph } from "./offlineRouter.ts";
import { t } from "./i18n.ts";

export const REGION_PACK_DB = "routemaker-region-pack";
const STATUS_KEY = "routemaker.regionPacks";
// v0.27.0 kept one pack, under this key and the database's "pack" key: read as kept until it is replaced or deleted.
const LEGACY_STATUS_KEY = "routemaker.regionPack";
const LEGACY_DB_KEY = "pack";
const AREAS_KEY = "routemaker.regionPackAreas";

// ---- Words (Settings > Riding; Go and Ride's 20 languages) ----------------------------------------------------------

export const PACK_LABEL = t("Map for no signal");
export const PACK_HELP = `${t(
  "With no signal, a ride finds its way back to the route on this phone: near the route always, and anywhere in an area downloaded here. Each updates when the map does.",
)} ${t("In a downloaded area, Go also plans new routes with no signal.")}`;
export const PACK_MANAGE = t("Manage");
export const PACK_NONE_KEPT = t("None on this phone");
export const PACK_ON_PHONE = t("On this phone");
export const PACK_IN_ALL = t("Part of the whole map");
export const PACK_DOWNLOAD = t("Download");
export const PACK_DELETE = t("Delete");
export const downloadName = (name: string) => t("Download {name}", { name });
export const deleteName = (name: string) => t("Delete {name}", { name });
export const PACK_DELETE_ALL = t("Delete all");
export const PACK_CLOSE = t("Close");
export const PACK_WAITING = t("Waiting…");
export const PACK_DOWNLOADING = t("Downloading…");
export const PACK_KEPT = t("Kept on this phone.");
export const PACK_FAILED = t("Could not download it. Try again with a signal.");
export const PACK_NO_ROOM = t("Not enough room on this phone.");
export const PACK_NO_LIST = t("Needs a signal to list the maps.");
export const PACK_MAP_LABEL = t("Map of the areas");

/** "On this phone: 31 MB" */
export const onPhoneText = (size: string) => t("On this phone: {size}", { size });
/** "Download all (69 MB)" */
export const downloadAllText = (size: string) => t("Download all ({size})", { size });
/** "Map of Nov 15, 2026" from a build id such as 20261115T125405Z; "" when it is not one. */
export function mapDateText(buildId: string, locale?: string): string {
  const m = /^(\d{4})(\d{2})(\d{2})T/.exec(buildId);
  if (!m) return "";
  const date = new Date(Date.UTC(Number(m[1]), Number(m[2]) - 1, Number(m[3]), 12));
  const day = date.toLocaleDateString(locale, { month: "short", day: "numeric", year: "numeric", timeZone: "UTC" });
  return t("Map of {date}", { date: day });
}

/** The areas' names in the page's language, by the server's ids (core/offline_packs.py REGIONS); the server's own name for any other. */
const AREA_NAMES: Readonly<Record<string, string>> = {
  beltway: t("Inside the Beltway"),
  nova: t("Northern Virginia"),
  "nw-exurbs": t("Northwest exurbs"),
  baltimore: t("Baltimore and suburbs"),
  rest: t("Southern Maryland"),
  all: t("Everything"),
  // Virginia's, a joined area (core/offline_packs.py JOINED_REGIONS; the owner, 2026-12-08).
  "va-central": t("Central Virginia"),
  "va-valley": t("Shenandoah Valley"),
  // Western Maryland and Pittsburgh's, a joined area (the owner, 2026-12-10).
  "md-west": t("Western Maryland and West Virginia"),
  pittsburgh: t("Greater Pittsburgh"),
};

export function areaName(id: string, serverName: string): string {
  return AREA_NAMES[id] ?? serverName;
}

// ---- The list ------------------------------------------------------------------------------------------------------

/** Where a pack covers: its outline (null: the box less every outlined area, or the whole box), and whether the Beltway is cut out. */
export interface PackArea {
  outline: LonLat[] | null;
  outsideBeltway: boolean;
  whole: boolean;
  /** A later map area's own pack (Southwest Florida): not part of the whole map, which is the home area. */
  separate?: boolean;
}

/** One pack as GET /api/offline/packs lists it. */
export interface PackInfo {
  id: string;
  name: string;
  bytes: number;
  sha256: string;
  url: string;
  area: PackArea | null;
}

export interface PackList {
  buildId: string;
  packs: PackInfo[];
  levelFactor: number[];
  /** Each ride type's level prices at its starting stress (a server before v0.34.0: none). */
  levelFactors: Record<string, number[]> | null;
  /** The map's box, [west, south, east, north]; null from a server before the areas were listed. */
  box: [number, number, number, number] | null;
}

/** What is kept: which pack, from which map, and its size; the bytes are in the database under `key`. */
export interface KeptPack {
  id: string;
  name: string;
  buildId: string;
  bytes: number;
  sha256: string;
  /** The level prices the list gave with it (the Default ride type), for a ride whose own could not be fetched. */
  levelFactor: number[];
  /** Each ride type's level prices, as the list gave them; absent on a pack kept before v0.34.0. */
  levelFactors?: Record<string, number[]>;
  /** The database key: the pack's id (a v0.27.0 pack: "pack"). */
  key: string;
}

function readArea(raw: unknown): PackArea | null {
  if (!raw || typeof raw !== "object") return null;
  const area = raw as { outline?: unknown; outside_beltway?: unknown; whole?: unknown; separate?: unknown };
  const outline = Array.isArray(area.outline)
    ? (area.outline.filter((p): p is LonLat => Array.isArray(p) && p.length === 2 && p.every((n) => typeof n === "number")) as LonLat[])
    : null;
  return {
    outline: outline && outline.length >= 4 ? outline : null,
    outsideBeltway: area.outside_beltway === true,
    whole: area.whole === true,
    ...(area.separate === true ? { separate: true } : {}),
  };
}

/** The list's `level_factors`: ride type to its prices by level, each a list of numbers; null when absent or unreadable. */
function readFactors(raw: unknown): Record<string, number[]> | null {
  if (!raw || typeof raw !== "object" || Array.isArray(raw)) return null;
  const out: Record<string, number[]> = {};
  for (const [name, list] of Object.entries(raw as Record<string, unknown>)) {
    if (Array.isArray(list) && list.length > 0 && list.every((n) => typeof n === "number" && Number.isFinite(n))) out[name] = list as number[];
  }
  return Object.keys(out).length ? out : null;
}

/** The packs on offer, or null (no signal, not built yet, refused). Never throws. */
export async function fetchPackList(fetcher: typeof fetch = fetch): Promise<PackList | null> {
  try {
    const answer = await fetcher("/api/offline/packs?preset=default");
    if (!answer.ok) return null;
    const body = (await answer.json()) as { build_id?: unknown; packs?: unknown; level_factor?: unknown; level_factors?: unknown; box?: unknown };
    if (typeof body.build_id !== "string" || !Array.isArray(body.packs) || !Array.isArray(body.level_factor)) return null;
    const packs: PackInfo[] = [];
    for (const p of body.packs as Record<string, unknown>[]) {
      if (
        !!p &&
        typeof p.id === "string" &&
        typeof p.name === "string" &&
        typeof p.bytes === "number" &&
        typeof p.sha256 === "string" &&
        typeof p.url === "string" &&
        p.url.startsWith("/offline-packs/")
      ) {
        packs.push({ id: p.id, name: p.name, bytes: p.bytes, sha256: p.sha256, url: p.url, area: readArea(p.area) });
      }
    }
    const box = Array.isArray(body.box) && body.box.length === 4 && body.box.every((n) => typeof n === "number") ? (body.box as [number, number, number, number]) : null;
    const list = { buildId: body.build_id, packs, levelFactor: body.level_factor as number[], levelFactors: readFactors(body.level_factors), box };
    rememberAreas(list);
    // A map kept before the list carried each ride type's prices gets them from the same map's list, so it plans for
    // every ride type without being downloaded again.
    const kept = keptPacks();
    if (list.levelFactors && kept.some((k) => !k.levelFactors && k.buildId === list.buildId)) {
      const levelFactors = list.levelFactors;
      writeKept(kept.map((k) => (!k.levelFactors && k.buildId === list.buildId ? { ...k, levelFactors } : k)));
    }
    return list;
  } catch {
    return null;
  }
}

// ---- What is kept (localStorage) -----------------------------------------------------------------------------------

function read<T>(key: string): T | null {
  try {
    const raw = localStorage.getItem(key);
    return raw ? (JSON.parse(raw) as T) : null;
  } catch {
    return null;
  }
}

function write(key: string, value: unknown): void {
  try {
    if (value === null) localStorage.removeItem(key);
    else localStorage.setItem(key, JSON.stringify(value));
  } catch {
    // Private mode: the packs still work this session; Settings just will not remember them.
  }
}

const isKept = (k: unknown): k is KeptPack => !!k && typeof (k as KeptPack).id === "string" && typeof (k as KeptPack).name === "string";

/** Every kept pack, from localStorage (a v0.27.0 pack too); none when storage is not readable. */
export function keptPacks(): KeptPack[] {
  const now = read<unknown[]>(STATUS_KEY);
  if (Array.isArray(now)) return now.filter(isKept).map((k) => ({ ...k, key: typeof k.key === "string" ? k.key : k.id }));
  const legacy = read<unknown>(LEGACY_STATUS_KEY);
  return isKept(legacy) ? [{ ...legacy, key: LEGACY_DB_KEY }] : [];
}

function writeKept(kept: KeptPack[]): void {
  write(STATUS_KEY, kept);
  write(LEGACY_STATUS_KEY, null);
}

/** The areas of the packs last listed, kept so a ride with no signal can tell which pack covers it. */
export interface Areas {
  box: [number, number, number, number] | null;
  areas: Record<string, PackArea>;
}

/** The areas last listed, for the map in Settings with no signal; null before any list. */
export function storedAreas(): Areas | null {
  return read<Areas>(AREAS_KEY);
}

function rememberAreas(list: PackList): void {
  const areas: Record<string, PackArea> = {};
  for (const pack of list.packs) if (pack.area) areas[pack.id] = pack.area;
  if (Object.keys(areas).length) write(AREAS_KEY, { box: list.box, areas } satisfies Areas);
}

// ---- Which pack covers a place ---------------------------------------------------------------------------------------

function inRing([x, y]: LonLat, ring: readonly LonLat[]): boolean {
  let inside = false;
  for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) {
    const [xi, yi] = ring[i];
    const [xj, yj] = ring[j];
    if (yi > y !== yj > y && x < ((xj - xi) * (y - yi)) / (yj - yi) + xi) inside = !inside;
  }
  return inside;
}

function inBox([x, y]: LonLat, box: Areas["box"]): boolean {
  return !box || (x >= box[0] && x <= box[2] && y >= box[1] && y <= box[3]);
}

/** Whether `id`'s area holds `here`, by the areas last listed. */
export function covers(id: string, here: LonLat, found: Areas = read<Areas>(AREAS_KEY) ?? { box: null, areas: {} }): boolean {
  const area = found.areas[id];
  if (!area) return false;
  if (area.whole) return inBox(here, found.box);
  const beltway = Object.values(found.areas).find((a) => a.outline && !a.outsideBeltway && !a.separate)?.outline;
  if (area.outline) return inRing(here, area.outline) && !(area.outsideBeltway && beltway && inRing(here, beltway));
  // The map less every outlined area.
  return inBox(here, found.box) && !Object.values(found.areas).some((a) => a.outline && inRing(here, a.outline));
}

/**
 * The kept pack a ride at `here` opens: an area that holds it, else the whole map; else, where the areas are not known
 * (kept before they were listed) or the rider is just outside every kept area, the only one kept. Null: none.
 */
export function packFor(here: LonLat | null | undefined, kept: KeptPack[] = keptPacks()): string | null {
  if (!kept.length) return null;
  if (here) {
    const areas = read<Areas>(AREAS_KEY);
    if (areas) {
      const parts = kept.filter((k) => !areas.areas[k.id]?.whole);
      const holding = parts.find((k) => covers(k.id, here, areas));
      if (holding) return holding.id;
      const whole = kept.find((k) => areas.areas[k.id]?.whole);
      if (whole && covers(whole.id, here, areas)) return whole.id;
    }
  }
  return kept.length === 1 ? kept[0].id : null;
}

// ---- The bytes, in IndexedDB --------------------------------------------------------------------------------------

/** The storage the packs' bytes go to: IndexedDB in the app, a stand-in in tests. */
export interface PackStore {
  put(key: string, bytes: ArrayBuffer): Promise<void>;
  get(key: string): Promise<ArrayBuffer | null>;
  delete(key: string): Promise<void>;
}

let opened: Promise<IDBDatabase> | null = null;

function db(): Promise<IDBDatabase> {
  if (typeof indexedDB === "undefined") return Promise.reject(new Error("no IndexedDB"));
  return (opened ??= new Promise<IDBDatabase>((resolve, reject) => {
    const request = indexedDB.open(REGION_PACK_DB, 1);
    request.onupgradeneeded = () => request.result.createObjectStore("pack");
    request.onsuccess = () => resolve(request.result);
    request.onerror = () => {
      opened = null;
      reject(request.error);
    };
  }));
}

function run<T>(mode: IDBTransactionMode, act: (store: IDBObjectStore) => IDBRequest<T>): Promise<T> {
  return db().then(
    (open) =>
      new Promise<T>((resolve, reject) => {
        const request = act(open.transaction("pack", mode).objectStore("pack"));
        request.onsuccess = () => resolve(request.result);
        request.onerror = () => reject(request.error);
      }),
  );
}

export const indexedDbStore: PackStore = {
  put: async (key, bytes) => {
    await run("readwrite", (s) => s.put(bytes, key));
  },
  get: async (key) => ((await run<ArrayBuffer | undefined>("readonly", (s) => s.get(key) as IDBRequest<ArrayBuffer | undefined>)) ?? null),
  delete: async (key) => {
    await run("readwrite", (s) => s.delete(key));
  },
};

async function sha256Hex(bytes: ArrayBuffer): Promise<string> {
  const digest = new Uint8Array(await crypto.subtle.digest("SHA-256", bytes));
  return Array.from(digest, (b) => b.toString(16).padStart(2, "0")).join("");
}

// ---- Downloads: one at a time, the rest waiting ------------------------------------------------------------------

/** "cancelled": deleted (or Delete all pressed) before it was in, or an area that finished after the whole map was kept. */
export type DownloadOutcome = "kept" | "failed" | "no-room" | "cancelled";

interface Job {
  pack: PackInfo;
  list: PackList;
  fetcher: typeof fetch;
  store: PackStore;
  done: Promise<DownloadOutcome>;
  resolve: (outcome: DownloadOutcome) => void;
  /** Deleted while it downloaded: never kept when it lands. */
  cancelled: boolean;
}

const jobs: Job[] = [];
const listeners = new Set<() => void>();
const tell = () => listeners.forEach((listen) => listen());

/** Called whenever a download starts, ends or is added; the unsubscribe. */
export function onDownloads(listen: () => void): () => void {
  listeners.add(listen);
  return () => void listeners.delete(listen);
}

/** The pack downloading now and those waiting their turn, by id. */
export function downloads(): { active: string | null; waiting: string[] } {
  return { active: jobs[0]?.pack.id ?? null, waiting: jobs.slice(1).map((j) => j.pack.id) };
}

/**
 * Download `pack`, check it against its checksum, and keep it (in place of the same area's older map); the outcome.
 * One at a time for the whole app: a pack already downloading or waiting is joined, any other waits its turn. The whole
 * map, once kept, removes the separate areas.
 */
export function downloadPack(pack: PackInfo, list: PackList, fetcher: typeof fetch = fetch, store: PackStore = indexedDbStore): Promise<DownloadOutcome> {
  const same = jobs.find((j) => j.pack.sha256 === pack.sha256);
  if (same) return same.done;
  let resolve!: (outcome: DownloadOutcome) => void;
  const done = new Promise<DownloadOutcome>((r) => (resolve = r));
  jobs.push({ pack, list, fetcher, store, done, resolve, cancelled: false });
  if (jobs.length === 1) void next();
  tell();
  return done;
}

async function next(): Promise<void> {
  const job = jobs[0];
  if (!job) return;
  const outcome = await fetchAndKeep(job);
  jobs.shift();
  job.resolve(outcome);
  tell();
  void next();
}

/** Stop the waiting downloads (not the one under way). */
export function cancelWaiting(): void {
  for (const job of jobs.splice(1)) job.resolve("cancelled");
  tell();
}

async function fetchAndKeep(job: Job): Promise<DownloadOutcome> {
  const { pack, list, fetcher, store } = job;
  let bytes: ArrayBuffer;
  try {
    const answer = await fetcher(pack.url);
    if (!answer.ok) return "failed";
    bytes = await answer.arrayBuffer();
    if ((await sha256Hex(bytes)) !== pack.sha256) return "failed";
  } catch {
    return "failed";
  }
  try {
    await store.put(pack.id, bytes);
  } catch (error) {
    return error instanceof DOMException && error.name === "QuotaExceededError" ? "no-room" : "failed";
  }
  const before = keptPacks();
  // Deleted while it downloaded, or an area landing after the whole map was kept (which holds it): not kept.
  const holds =
    !pack.area?.whole && !pack.area?.separate && before.some((k) => k.id !== pack.id && (storedAreas()?.areas[k.id]?.whole ?? k.id === "all"));
  if (job.cancelled || holds) {
    if (!before.some((k) => k.key === pack.id)) await store.delete(pack.id).catch(() => undefined);
    return "cancelled";
  }
  const kept: KeptPack = { id: pack.id, name: pack.name, buildId: list.buildId, bytes: bytes.byteLength, sha256: pack.sha256, levelFactor: list.levelFactor, ...(list.levelFactors ? { levelFactors: list.levelFactors } : {}), key: pack.id };
  // The whole map stands for every area: the separate ones are removed once it is in.
  // A later area's own pack (separate) is not in it, so it stays.
  const gone = pack.area?.whole
    ? before.filter((k) => k.id !== pack.id && !storedAreas()?.areas[k.id]?.separate)
    : before.filter((k) => k.id === pack.id && k.key !== pack.id);
  writeKept([...before.filter((k) => k.id !== pack.id && !gone.includes(k)), kept]);
  for (const k of gone) await store.delete(k.key).catch(() => undefined);
  return "kept";
}

/** Remove one kept pack. */
export async function removePack(id: string, store: PackStore = indexedDbStore): Promise<void> {
  // Its download under way (a newer map) is not kept when it lands; one waiting is dropped.
  if (jobs[0]?.pack.id === id) jobs[0].cancelled = true;
  for (let i = jobs.length - 1; i >= 1; i--) if (jobs[i].pack.id === id) jobs.splice(i, 1)[0].resolve("cancelled");
  tell();
  const before = keptPacks();
  const gone = before.filter((k) => k.id === id);
  writeKept(before.filter((k) => k.id !== id));
  for (const k of gone) await store.delete(k.key).catch(() => undefined);
}

/** Remove every kept pack, and the downloads waiting. */
export async function removeAll(store: PackStore = indexedDbStore): Promise<void> {
  cancelWaiting();
  if (jobs[0]) jobs[0].cancelled = true;
  const before = keptPacks();
  writeKept([]);
  for (const k of before) await store.delete(k.key).catch(() => undefined);
}

// ---- Opening a pack for a ride -----------------------------------------------------------------------------------

/** Unzip gzip bytes (DecompressionStream, in every browser the app supports). */
async function gunzip(bytes: ArrayBuffer): Promise<string> {
  const stream = new Blob([bytes]).stream().pipeThrough(new DecompressionStream("gzip"));
  return await new Response(stream).text();
}

export interface OpenedPack {
  graph: CorridorGraph;
  levelFactor: number[];
  /** Each ride type's prices, where the pack was kept with them. */
  levelFactors?: Record<string, number[]>;
}

/** Kept pack `id`'s network and its stored level prices, for a ride; null when it is not kept or cannot be read. */
export async function openPack(id: string, store: PackStore = indexedDbStore): Promise<OpenedPack | null> {
  const kept = keptPacks().find((k) => k.id === id);
  if (!kept) return null;
  try {
    const bytes = await store.get(kept.key);
    if (!bytes) return null;
    const graph = JSON.parse(await gunzip(bytes)) as unknown;
    return readableGraph(graph) ? { graph, levelFactor: kept.levelFactor, ...(kept.levelFactors ? { levelFactors: kept.levelFactors } : {}) } : null;
  } catch {
    return null;
  }
}

/**
 * The kept packs for one ride: `open(here)` opens the one covering the rider, held for the ride while it stays the one
 * that covers; another area's lets the first go, so only one is ever in memory. A failed open is tried again next time.
 */
export function ridePacks(store: PackStore = indexedDbStore) {
  let held: { id: string; open: Promise<OpenedPack | null> } | null = null;
  return {
    any: () => keptPacks().length > 0,
    open(here: LonLat | null | undefined): Promise<OpenedPack | null> | null {
      const id = packFor(here);
      if (!id) return null;
      if (held?.id !== id) {
        const mine = { id, open: openPack(id, store) };
        held = mine;
        void mine.open.then((pack) => {
          if (!pack && held === mine) held = null;
        });
      }
      return held.open;
    },
  };
}

// ---- Keeping the kept maps current, quietly ------------------------------------------------------------------------

const CHECKED_KEY = "routemaker.regionPacksChecked";
const FAILED_KEY = "routemaker.regionPacksFailed";

/**
 * How often the phone asks whether a kept map was rebuilt, when it has one and a signal: about twice a day. The list is
 * a few kilobytes; a pack is downloaded again only when its checksum changed (the same network gives the same bytes,
 * pipeline/offline_packs.py), so a map that did not change costs nothing. Our default, unmeasured.
 */
export const PACK_CHECK_EVERY_MS = 12 * 3_600_000;
/** After the app opens, the check waits this long, so it never competes with the first map and route. Our default. */
export const PACK_CHECK_DELAY_MS = 30_000;

/**
 * After a download failed, the next background try waits this long, so a lasting failure (a bad checksum, a missing
 * file) never pulls a whole map on every return to the app. Settings' Manage still tries at once. Our default, unmeasured.
 */
export const PACK_RETRY_AFTER_FAIL_MS = 3_600_000;

/** What the browser says of the connection (navigator.connection, where it is known). */
export interface ConnectionHint {
  saveData?: boolean;
  type?: string;
}

/**
 * Whether to ask for the list now (the owner, 2026-12-14, after a ride's no-signal way back drew a calm path red from
 * an old map: "Then we need a way to refresh our backup"): only with a map kept, never on a data saver or a mobile data
 * connection the browser names (a whole map is tens of megabytes; Settings' Manage still updates there), and only when
 * the last check is PACK_CHECK_EVERY_MS old, or never was, or the clock went back.
 */
export function packCheckDue(keptCount: number, lastCheckedMs: number | null, nowMs: number, connection?: ConnectionHint | null): boolean {
  if (keptCount === 0) return false;
  if (connection?.saveData === true || connection?.type === "cellular") return false;
  if (lastCheckedMs == null || !Number.isFinite(lastCheckedMs) || lastCheckedMs > nowMs) return true;
  return nowMs - lastCheckedMs >= PACK_CHECK_EVERY_MS;
}

/** The listed packs whose kept copy is of an older map: the same area, another checksum. */
export function stalePacks(kept: readonly KeptPack[], list: PackList): PackInfo[] {
  const out: PackInfo[] = [];
  for (const k of kept) {
    const fresh = list.packs.find((p) => p.id === k.id);
    if (fresh && fresh.sha256 !== k.sha256 && !out.includes(fresh)) out.push(fresh);
  }
  return out;
}

/** When a background download last failed; null: never (or storage not readable). */
export function lastPackFailure(): number | null {
  const at = read<number>(FAILED_KEY);
  return typeof at === "number" ? at : null;
}

/** Whether a failed download is recent enough that the background check waits (PACK_RETRY_AFTER_FAIL_MS). */
export function packRetryWaiting(lastFailedMs: number | null, nowMs: number): boolean {
  return lastFailedMs != null && Number.isFinite(lastFailedMs) && lastFailedMs <= nowMs && nowMs - lastFailedMs < PACK_RETRY_AFTER_FAIL_MS;
}

/** When the kept maps were last checked against the list; null: never (or storage not readable). */
export function lastPackCheck(): number | null {
  const at = read<number>(CHECKED_KEY);
  return typeof at === "number" ? at : null;
}

/**
 * Download again each kept map `list` shows rebuilt (the one kept stays until the new one is in); the packs started.
 * The check counts as made once each is in, or none was stale; a download that failed is tried at the next check.
 */
export function keepCurrent(list: PackList, fetcher: typeof fetch = fetch, store: PackStore = indexedDbStore, nowMs: number = Date.now()): PackInfo[] {
  const stale = stalePacks(keptPacks(), list);
  if (!stale.length) write(CHECKED_KEY, nowMs);
  else
    void Promise.all(stale.map((pack) => downloadPack(pack, list, fetcher, store))).then((outcomes) => {
      if (!outcomes.includes("failed")) write(CHECKED_KEY, nowMs);
      else write(FAILED_KEY, nowMs);
    });
  return stale;
}

/** Ask for the list and keep the kept maps current (keepCurrent); the packs started, none with no signal. Never throws. */
export async function updateKeptPacks(fetcher: typeof fetch = fetch, store: PackStore = indexedDbStore, nowMs: number = Date.now()): Promise<PackInfo[]> {
  const list = await fetchPackList(fetcher);
  return list ? keepCurrent(list, fetcher, store, nowMs) : [];
}

/** The check, when it is due (packCheckDue); the packs it started downloading. Never throws. */
export async function refreshKeptPacks(
  fetcher: typeof fetch = fetch,
  store: PackStore = indexedDbStore,
  nowMs: number = Date.now(),
  connection: ConnectionHint | null = typeof navigator !== "undefined" ? ((navigator as Navigator & { connection?: ConnectionHint }).connection ?? null) : null,
): Promise<PackInfo[]> {
  if (!packCheckDue(keptPacks().length, lastPackCheck(), nowMs, connection)) return [];
  if (packRetryWaiting(lastPackFailure(), nowMs)) return [];
  return updateKeptPacks(fetcher, store, nowMs);
}

/**
 * Keep the maps current with no control to press: checked a while after the app opens, when the phone comes back
 * online, and when the app comes back to the front, each only when due (refreshKeptPacks). The unsubscribe.
 */
export function watchPackUpdates(win: Window = window): () => void {
  const check = () => {
    if (win.navigator.onLine !== false) void refreshKeptPacks();
  };
  const shown = () => {
    if (win.document.visibilityState === "visible") check();
  };
  const timer = win.setTimeout(check, PACK_CHECK_DELAY_MS);
  win.addEventListener("online", check);
  win.document.addEventListener("visibilitychange", shown);
  return () => {
    win.clearTimeout(timer);
    win.removeEventListener("online", check);
    win.document.removeEventListener("visibilitychange", shown);
  };
}
