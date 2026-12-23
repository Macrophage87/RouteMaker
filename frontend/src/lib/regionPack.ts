/**
 * The region packs for riding off grid (Stephen, 2026-11-12: "the one mile would be a default, with a whole region pack
 * an optional download. Potentially split it by subregion"): the whole road network of a riding area, downloaded in
 * Settings' Maps for no signal and kept on this device, so a ride with no signal finds its way back to the route even
 * beyond the mile kept with the route (lib/offlineWayBack.ts).
 *
 * Any number of areas can be kept (Stephen, 2026-11-15: "a popout where you can download one or all, and delete one or
 * all from your phone to save space. It should tell you what's on it"); "all" is every area, one after another. Since
 * 2026-12-20 the areas are larger (the owner: "We might want to use larger chunks") and there is no whole-map pack: a
 * ride opens only the kept pack that covers the rider (packFor), whole, one at a time, so a phone never holds two in
 * memory. A pack kept from before stays until the packs that stand for it (`replaces`) are in (keepCurrent).
 *
 * The packs are listed by GET /api/offline/packs and served as gzip JSON (core/offline_packs.py), each with the area it
 * covers. Each is kept compressed in IndexedDB (REGION_PACK_DB) under its id, checked against its checksum, and opened
 * (unzipped and read) only for a ride. Their names, sizes and areas are also kept in localStorage, so Settings and a
 * ride with no signal know them without opening the database. Map data only: nothing about the rider.
 */
import type { LonLat } from "./geo.ts";
import { readableGraph, type CorridorGraph } from "./offlineRouter.ts";
import { t } from "./i18n.ts";
import { isIos } from "./installOffer.ts";
import { keepSquaresOnce } from "./keptSquares.ts";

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
/** "Download all (147 MB)" */
export const downloadAllText = (size: string) => t("Download all ({size})", { size });
/** A kept area whose map has been rebuilt: "On this phone · older map". */
export const PACK_OLDER_MAP = t("Older map");
/** A kept area's newer map, now; its name and size for a screen reader ("Update Greater Pittsburgh (20 MB)"). */
export const PACK_UPDATE = t("Update");
export const updateName = (name: string, size: string) => t("Update {name} ({size})", { name, size });
/** "Update all (61 MB)": every kept area's newer map. */
export const updateAllText = (size: string) => t("Update all ({size})", { size });
/** "Map of Nov 15, 2026" from a build id such as 20261115T125405Z; "" when it is not one. */
export function mapDateText(buildId: string, locale?: string): string {
  const m = /^(\d{4})(\d{2})(\d{2})T/.exec(buildId);
  if (!m) return "";
  const date = new Date(Date.UTC(Number(m[1]), Number(m[2]) - 1, Number(m[3]), 12));
  const day = date.toLocaleDateString(locale, { month: "short", day: "numeric", year: "numeric", timeZone: "UTC" });
  return t("Map of {date}", { date: day });
}

/**
 * The areas' names in the page's language, by the server's own (English) name (core/offline_packs.py REGIONS); as the
 * server names it for any other. Those of packs before 2026-12-20 too, for one kept from then.
 */
const AREA_NAMES: Readonly<Record<string, string>> = {
  "Washington and Northern Virginia": t("Washington and Northern Virginia"),
  "Baltimore and Southern Maryland": t("Baltimore and Southern Maryland"),
  "Frederick to Cumberland": t("Frederick to Cumberland"),
  "Greater Pittsburgh": t("Greater Pittsburgh"),
  "Central Virginia and Shenandoah Valley": t("Central Virginia and Shenandoah Valley"),
  "West Virginia": t("West Virginia"),
  "Southwest Virginia": t("Southwest Virginia"),
  "Delmarva": t("Delmarva"),
  "Hampton Roads and Southside": t("Hampton Roads and Southside"),
  // Frederick to Cumberland where Western Maryland is not served.
  "Northwest exurbs": t("Northwest exurbs"),
  // Before 2026-12-20.
  "Inside the Beltway": t("Inside the Beltway"),
  "Northern Virginia": t("Northern Virginia"),
  "Baltimore and suburbs": t("Baltimore and suburbs"),
  "Southern Maryland": t("Southern Maryland"),
  Everything: t("Everything"),
  "Central Virginia": t("Central Virginia"),
  "Shenandoah Valley": t("Shenandoah Valley"),
  "Western Maryland and West Virginia": t("Western Maryland and West Virginia"),
};

export function areaName(_id: string, serverName: string): string {
  return AREA_NAMES[serverName] ?? serverName;
}

// ---- The list ------------------------------------------------------------------------------------------------------

/** Where a pack covers: its polygons, each its outer ring then any holes ([lon, lat]); no two packs' areas overlap. */
export interface PackArea {
  shape: LonLat[][][];
  /** Far off the home map (Southwest Florida): listed, not drawn. */
  far: boolean;
  /** A pack kept from before 2026-12-20, no longer listed: its area as it was, until the packs standing for it are in. */
  old?: boolean;
}

/** One pack as GET /api/offline/packs lists it. */
export interface PackInfo {
  id: string;
  name: string;
  bytes: number;
  sha256: string;
  url: string;
  area: PackArea | null;
  /** The packs of earlier maps it stands for (core/offline_packs.py Region.replaces). */
  replaces: string[];
}

export interface PackList {
  buildId: string;
  packs: PackInfo[];
  levelFactor: number[];
  /** Each ride type's level prices at its starting stress (a server before v0.34.0: none). */
  levelFactors: Record<string, number[]> | null;
  /** The home box, [west, south, east, north]: only an area kept from before 2026-12-20 needs it. */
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

const isPoint = (p: unknown): p is LonLat => Array.isArray(p) && p.length === 2 && p.every((n) => typeof n === "number" && Number.isFinite(n));
const isRing = (r: unknown): r is LonLat[] => Array.isArray(r) && r.length >= 4 && r.every(isPoint);

function readArea(raw: unknown): PackArea | null {
  if (!raw || typeof raw !== "object") return null;
  const area = raw as { shape?: unknown; far?: unknown };
  if (!Array.isArray(area.shape)) return null;
  const shape = area.shape.filter((polygon): polygon is LonLat[][] => Array.isArray(polygon) && polygon.length > 0 && polygon.every(isRing));
  return shape.length ? { shape, far: area.far === true } : null;
}

/** An area as a phone kept it before 2026-12-20 ({outline, outside_beltway, whole, separate}), read as a shape among `all`. */
interface OldArea {
  outline?: unknown;
  outsideBeltway?: unknown;
  whole?: unknown;
  separate?: unknown;
}

function boxRing(box: Areas["box"]): LonLat[] | null {
  if (!box) return null;
  const [w, s, e, n] = box;
  return [[w, s], [e, s], [e, n], [w, n], [w, s]];
}

/** The holes of an old area are cut from it ("less"), not drawn: covers reads every ring after the first as one. */
function fromOld(area: OldArea, all: Record<string, OldArea>, box: Areas["box"]): PackArea | null {
  const box_ = boxRing(box);
  const others = Object.values(all).filter((a) => a !== area && !a.separate && !a.whole && isRing(a.outline));
  const beltway = others.find((a) => !a.outsideBeltway)?.outline as LonLat[] | undefined;
  let polygon: LonLat[][] | null = null;
  if (area.whole) polygon = box_ ? [box_] : null;
  else if (isRing(area.outline)) polygon = area.outsideBeltway && beltway ? [area.outline, beltway] : [area.outline];
  else if (box_) polygon = [box_, ...others.map((a) => a.outline as LonLat[])];
  if (!polygon) return null;
  // Far: a later area's box (Southwest Florida), well away from the home box.
  const far = area.separate === true && !!box && polygon[0].every(([x, y]) => x < box[0] - 3 || x > box[2] + 3 || y < box[1] - 3 || y > box[3] + 3);
  return { shape: [polygon], far, old: true };
}

/** The areas as kept: one kept before 2026-12-20 read into the shapes of today's. */
function readAreas(raw: unknown): Areas | null {
  if (!raw || typeof raw !== "object") return null;
  const found = raw as { box?: unknown; areas?: unknown };
  const box = Array.isArray(found.box) && found.box.length === 4 && found.box.every((n) => typeof n === "number") ? (found.box as Areas["box"]) : null;
  if (!found.areas || typeof found.areas !== "object") return null;
  const all = found.areas as Record<string, unknown>;
  const areas: Record<string, PackArea> = {};
  for (const [id, area] of Object.entries(all)) {
    if (!area || typeof area !== "object") continue;
    const read = "shape" in area ? readArea(area) : fromOld(area as OldArea, all as Record<string, OldArea>, box);
    if (read) areas[id] = "shape" in area && (area as PackArea).old ? { ...read, old: true } : read;
  }
  return { box, areas };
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
        const replaces = Array.isArray(p.replaces) ? p.replaces.filter((r): r is string => typeof r === "string") : [];
        packs.push({ id: p.id, name: p.name, bytes: p.bytes, sha256: p.sha256, url: p.url, area: readArea(p.area), replaces });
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
  return readAreas(read<unknown>(AREAS_KEY));
}

/** The listed areas, and those of packs still kept that the list no longer has (kept from an earlier map), as they were. */
function rememberAreas(list: PackList): void {
  const areas: Record<string, PackArea> = {};
  for (const pack of list.packs) if (pack.area) areas[pack.id] = pack.area;
  if (!Object.keys(areas).length) return;
  const before = storedAreas();
  for (const k of keptPacks()) {
    const was = before?.areas[k.id];
    if (!areas[k.id] && was) areas[k.id] = { ...was, old: true };
  }
  write(AREAS_KEY, { box: list.box ?? before?.box ?? null, areas } satisfies Areas);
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

/** Whether `id`'s area holds `here`, by the areas last listed: inside a polygon's outer ring and none of its holes. */
export function covers(id: string, here: LonLat, found: Areas | null = storedAreas()): boolean {
  const area = found?.areas[id];
  if (!area) return false;
  return area.shape.some(([outer, ...holes]) => inRing(here, outer) && !holes.some((hole) => inRing(here, hole)));
}

/**
 * The kept pack a ride at `here` opens: one whose area holds it, today's before one kept from an earlier map; else, where
 * the areas are not known (kept before they were listed) or the rider is just outside every kept area, the only one
 * kept. Null: none.
 */
export function packFor(here: LonLat | null | undefined, kept: KeptPack[] = keptPacks()): string | null {
  if (!kept.length) return null;
  if (here) {
    const areas = storedAreas();
    if (areas) {
      const ordered = [...kept.filter((k) => !areas.areas[k.id]?.old), ...kept.filter((k) => areas.areas[k.id]?.old)];
      const holding = ordered.find((k) => covers(k.id, here, areas));
      if (holding) return holding.id;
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
  /** Every key held, so bytes no kept pack names (left by an earlier map or a stopped app) can be deleted too. */
  keys?(): Promise<string[]>;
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
  keys: async () => (await run<IDBValidKey[]>("readonly", (s) => s.getAllKeys())).filter((k): k is string => typeof k === "string"),
};

async function sha256Hex(bytes: ArrayBuffer): Promise<string> {
  const digest = new Uint8Array(await crypto.subtle.digest("SHA-256", bytes));
  return Array.from(digest, (b) => b.toString(16).padStart(2, "0")).join("");
}

// ---- Downloads: one at a time, the rest waiting ------------------------------------------------------------------

/** "cancelled": deleted (or Delete all pressed) before it was in. */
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
 * Download `pack`, check it against its checksum, and keep it (in place of the same area's older map, and of a pack from
 * an earlier map once every pack standing for it is in); the outcome. One at a time for the whole app: a pack already
 * downloading or waiting is joined, any other waits its turn.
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
    // Nothing half-written stays (a kept pack under the same key, an older map of it, stays).
    if (!keptPacks().some((k) => k.key === pack.id)) await store.delete(pack.id).catch(() => undefined);
    return error instanceof DOMException && error.name === "QuotaExceededError" ? "no-room" : "failed";
  }
  const before = keptPacks();
  // Deleted while it downloaded: not kept.
  if (job.cancelled) {
    if (!before.some((k) => k.key === pack.id)) await store.delete(pack.id).catch(() => undefined);
    return "cancelled";
  }
  const kept: KeptPack = { id: pack.id, name: pack.name, buildId: list.buildId, bytes: bytes.byteLength, sha256: pack.sha256, levelFactor: list.levelFactor, ...(list.levelFactors ? { levelFactors: list.levelFactors } : {}), key: pack.id };
  // The same area under another key (v0.27.0's "pack"), and each pack from an earlier map that the list no longer has
  // once every listed pack standing for it is kept (Everything, once Washington's, Baltimore's and Frederick's are in).
  const now = new Set([...before.map((k) => k.id), pack.id]);
  const listed = new Set(list.packs.map((p) => p.id));
  const replaced = (id: string) => {
    const standing = list.packs.filter((p) => p.replaces.includes(id));
    return !listed.has(id) && standing.length > 0 && standing.every((p) => now.has(p.id));
  };
  const gone = before.filter((k) => (k.id === pack.id && k.key !== pack.id) || (k.id !== pack.id && replaced(k.id)));
  writeKept([...before.filter((k) => k.id !== pack.id && !gone.includes(k)), kept]);
  for (const k of gone) if (k.key !== pack.id) await store.delete(k.key).catch(() => undefined);
  void keepClosedSites();
  return "kept";
}

/** The closed sites of the whole map (about 1.6 MB), which the map draws with no signal; the download does not wait. */
const keepClosedSites = () => import("./cellStore.ts").then((m) => m.mapCells.keep(null)).catch(() => false);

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
  await sweep(store);
}

/** Remove every kept pack, and the downloads waiting. */
export async function removeAll(store: PackStore = indexedDbStore): Promise<void> {
  cancelWaiting();
  if (jobs[0]) jobs[0].cancelled = true;
  const before = keptPacks();
  writeKept([]);
  for (const k of before) await store.delete(k.key).catch(() => undefined);
  await sweep(store);
}

/**
 * Delete the bytes no kept pack names: a pack from an earlier map whose delete did not finish, one left by an app closed
 * mid-way. The download under way is left to land (and be dropped then, if it was deleted).
 */
async function sweep(store: PackStore): Promise<void> {
  if (!store.keys) return;
  const keep = new Set(keptPacks().map((k) => k.key));
  if (jobs[0]) keep.add(jobs[0].pack.id);
  try {
    for (const key of await store.keys()) if (!keep.has(key)) await store.delete(key).catch(() => undefined);
  } catch {
    // The database could not be read: what was kept is still gone from the list.
  }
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

/**
 * What the browser says of the connection (navigator.connection, where it is known). Chrome and the Android app's
 * WebView name the type ("wifi", "cellular", ...); desktop Chrome names it only on ChromeOS; Safari (the iPhone's every
 * browser) and Firefox have no navigator.connection (MDN browser-compat-data, api/NetworkInformation.json).
 */
export interface ConnectionHint {
  saveData?: boolean;
  type?: string;
  addEventListener?: (type: "change", listener: () => void) => void;
  removeEventListener?: (type: "change", listener: () => void) => void;
}

/** The browser's connection, or null where it has none. */
export function browserConnection(nav: Navigator | undefined = typeof navigator !== "undefined" ? navigator : undefined): ConnectionHint | null {
  return (nav as (Navigator & { connection?: ConnectionHint }) | undefined)?.connection ?? null;
}

/** A phone or tablet (an iPhone, an iPad, Android): where an unnamed connection may be mobile data. */
export function isPhone(nav: { userAgent?: string; platform?: string; maxTouchPoints?: number } | undefined = typeof navigator !== "undefined" ? navigator : undefined): boolean {
  if (!nav?.userAgent) return false;
  return isIos(nav.userAgent, nav.platform ?? "", nav.maxTouchPoints ?? 0) || /Android|Mobi/i.test(nav.userAgent);
}

/**
 * How a rebuilt kept map is brought up to date (the owner, 2026-12-20: "We should automatically update over wifi, or
 * at least prompt for an update if out of date"): by itself ("auto") on Wi-Fi or a cable, and on a computer whose
 * browser does not say; else the rider is asked ("ask"): on mobile data, a data saver, or a phone that does not say
 * (an iPhone), since a map is tens of megabytes.
 */
export function packUpdateWay(connection: ConnectionHint | null | undefined, phone: boolean): "auto" | "ask" {
  if (connection?.saveData === true) return "ask";
  if (connection?.type === "wifi" || connection?.type === "ethernet") return "auto";
  if (connection?.type === "cellular") return "ask";
  return phone ? "ask" : "auto";
}

/**
 * Whether to ask for the list now (the owner, 2026-12-14, after a ride's no-signal way back drew a calm path red from
 * an old map: "Then we need a way to refresh our backup"): only with a map kept, and only when the last check is
 * PACK_CHECK_EVERY_MS old, or never was, or the clock went back. A check that only asked the rider is not counted, so
 * moving onto Wi-Fi updates at once.
 */
export function packCheckDue(keptCount: number, lastCheckedMs: number | null, nowMs: number): boolean {
  if (keptCount === 0) return false;
  if (lastCheckedMs == null || !Number.isFinite(lastCheckedMs) || lastCheckedMs > nowMs) return true;
  return nowMs - lastCheckedMs >= PACK_CHECK_EVERY_MS;
}

/**
 * The listed packs whose kept copy is of an older map: the same area with another checksum, and those standing for a
 * kept pack the list no longer has (Washington and Northern Virginia for Inside the Beltway) that are not kept yet.
 */
export function stalePacks(kept: readonly KeptPack[], list: PackList): PackInfo[] {
  const out: PackInfo[] = [];
  for (const k of kept) for (const p of updatesFor(k.id, kept, list)) if (!out.includes(p)) out.push(p);
  return out;
}

/**
 * What brings kept pack `id` up to `list`'s map: its own newer copy, or, for a pack the list no longer has, the listed
 * packs standing for it that are not kept yet. None: it is current (or the list has nothing for it).
 */
export function updatesFor(id: string, kept: readonly KeptPack[], list: PackList): PackInfo[] {
  const k = kept.find((one) => one.id === id);
  if (!k) return [];
  const fresh = list.packs.find((p) => p.id === k.id);
  if (fresh) return fresh.sha256 !== k.sha256 ? [fresh] : [];
  const keptIds = new Set(kept.map((one) => one.id));
  return list.packs.filter((p) => p.replaces.includes(k.id) && !keptIds.has(p.id));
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

/** Download `stale` from `list`; the check counts as made once each is in, and a failure waits PACK_RETRY_AFTER_FAIL_MS. */
function getStale(stale: PackInfo[], list: PackList, fetcher: typeof fetch, store: PackStore, nowMs: number): Promise<DownloadOutcome[]> {
  return Promise.all(stale.map((pack) => downloadPack(pack, list, fetcher, store))).then((outcomes) => {
    if (!outcomes.includes("failed")) write(CHECKED_KEY, nowMs);
    else write(FAILED_KEY, nowMs);
    return outcomes;
  });
}

/**
 * Download again each kept map `list` shows rebuilt (the one kept stays until the new one is in); the packs started.
 * The check counts as made once each is in, or none was stale; a download that failed is tried at the next check.
 */
export function keepCurrent(list: PackList, fetcher: typeof fetch = fetch, store: PackStore = indexedDbStore, nowMs: number = Date.now()): PackInfo[] {
  const stale = stalePacks(keptPacks(), list);
  if (!stale.length) {
    write(CHECKED_KEY, nowMs);
    // Kept before the app kept them, or changed since; one the phone has costs no request.
    if (keptPacks().length) void keepClosedSites();
  } else void getStale(stale, list, fetcher, store, nowMs);
  return stale;
}

/** Ask for the list and keep the kept maps current (keepCurrent); the packs started, none with no signal. Never throws. */
export async function updateKeptPacks(fetcher: typeof fetch = fetch, store: PackStore = indexedDbStore, nowMs: number = Date.now()): Promise<PackInfo[]> {
  const list = await fetchPackList(fetcher);
  return list ? keepCurrent(list, fetcher, store, nowMs) : [];
}

// ---- Asking the rider, where the map is not updated by itself ----------------------------------------------------

const DISMISSED_KEY = "routemaker.regionPackOfferDismissed";
/** While the rider is asked, the list is asked for again at most this often (a newer map, or one updated elsewhere). Our default. */
export const PACK_ASK_EVERY_MS = 3_600_000;

/** The rebuilt kept maps the rider is asked to update: the list they are from and the packs to download. */
export interface PackOffer {
  list: PackList;
  packs: PackInfo[];
  bytes: number;
}

let offered: { list: PackList; at: number } | null = null;
const offerListeners = new Set<() => void>();
let offerShown: PackOffer | null = null;

function setOffered(next: { list: PackList; at: number } | null): void {
  offered = next;
  offerListeners.forEach((listen) => listen());
}

/**
 * What to ask the rider now: the kept maps the last list shows rebuilt, unless the rider closed the notice for that
 * map's build; null for none. The same object while nothing changed (for useSyncExternalStore).
 */
export function packOffer(): PackOffer | null {
  const list = offered?.list;
  const packs = list && read<string>(DISMISSED_KEY) !== list.buildId ? stalePacks(keptPacks(), list) : [];
  if (!list || !packs.length) return (offerShown = null);
  const same = offerShown && offerShown.list === list && offerShown.packs.length === packs.length && offerShown.packs.every((p, i) => p === packs[i]);
  if (!same) offerShown = { list, packs, bytes: packs.reduce((sum, p) => sum + p.bytes, 0) };
  return offerShown;
}

/** Called when the offer may have changed (a list, a close, a download); the unsubscribe. */
export function onPackOffer(listen: () => void): () => void {
  offerListeners.add(listen);
  const stop = onDownloads(listen);
  return () => {
    offerListeners.delete(listen);
    stop();
  };
}

/** The rider closed the notice: not again until the next map's build. */
export function dismissPackOffer(): void {
  if (offered) write(DISMISSED_KEY, offered.list.buildId);
  offerListeners.forEach((listen) => listen());
}

/** The rider pressed Update: download the offer's packs; the outcomes. */
export function takePackOffer(offer: PackOffer, fetcher: typeof fetch = fetch, store: PackStore = indexedDbStore, nowMs: number = Date.now()): Promise<DownloadOutcome[]> {
  return getStale(offer.packs, offer.list, fetcher, store, nowMs);
}

/** Forget the offer (tests, and a list showing nothing stale). */
export function clearPackOffer(): void {
  setOffered(null);
}

/**
 * The check, when it is due (packCheckDue): on Wi-Fi (packUpdateWay "auto") the rebuilt kept maps are downloaded; else
 * the rider is asked (packOffer), the list fetched at most every PACK_ASK_EVERY_MS. The packs it started downloading.
 * Never throws.
 */
export async function refreshKeptPacks(
  fetcher: typeof fetch = fetch,
  store: PackStore = indexedDbStore,
  nowMs: number = Date.now(),
  connection: ConnectionHint | null = browserConnection(),
  phone: boolean = isPhone(),
): Promise<PackInfo[]> {
  if (!packCheckDue(keptPacks().length, lastPackCheck(), nowMs)) return [];
  const way = packUpdateWay(connection, phone);
  if (way === "auto" && packRetryWaiting(lastPackFailure(), nowMs)) return [];
  if (way === "ask" && offered && offered.at <= nowMs && nowMs - offered.at < PACK_ASK_EVERY_MS) return [];
  const list = await fetchPackList(fetcher);
  if (!list) return [];
  if (way === "auto") {
    if (offered) setOffered(null);
    return keepCurrent(list, fetcher, store, nowMs);
  }
  // Not asked about: 1.6 MB once, then only what a new map changed.
  void keepClosedSites();
  if (!stalePacks(keptPacks(), list).length) {
    write(CHECKED_KEY, nowMs);
    setOffered(null);
  } else setOffered({ list, at: nowMs });
  return [];
}

/**
 * Keep the maps current with no control to press: checked a while after the app opens, when the phone comes back
 * online, when the app comes back to the front, and when the connection changes (onto Wi-Fi), each only when due
 * (refreshKeptPacks). With it, once, the squares of what was kept before the app had squares (lib/keptSquares.ts); the
 * kept routes' come by `keepRoutes` (lib/offlineKeep.ts keptRoutesSquares). The unsubscribe.
 */
export function watchPackUpdates(win: Window, keepRoutes: () => Promise<boolean>): () => void {
  const connection = browserConnection(win.navigator);
  const check = () => {
    if (win.navigator.onLine === false) return;
    void keepSquaresOnce([async () => keptPacks().length === 0 || (await keepClosedSites()), keepRoutes]).catch(() => undefined);
    void refreshKeptPacks(fetch, indexedDbStore, Date.now(), browserConnection(win.navigator), isPhone(win.navigator));
  };
  const shown = () => {
    if (win.document.visibilityState === "visible") check();
  };
  const timer = win.setTimeout(check, PACK_CHECK_DELAY_MS);
  win.addEventListener("online", check);
  win.document.addEventListener("visibilitychange", shown);
  connection?.addEventListener?.("change", check);
  return () => {
    win.clearTimeout(timer);
    win.removeEventListener("online", check);
    win.document.removeEventListener("visibilitychange", shown);
    connection?.removeEventListener?.("change", check);
  };
}
