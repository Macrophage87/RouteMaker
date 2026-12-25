/**
 * The region packs for riding off grid (Stephen, 2026-11-12: "the one mile would be a default, with a whole region pack
 * an optional download. Potentially split it by subregion"): the whole road network of a riding area, downloaded in
 * Settings' Maps for no signal and kept on this device, so a ride with no signal finds its way back to the route even
 * beyond the mile kept with the route (lib/offlineWayBack.ts).
 *
 * Any number of maps can be kept (Stephen, 2026-11-15: "a popout where you can download one or all, and delete one or
 * all from your phone to save space. It should tell you what's on it"). Since 2026-12-25 they are made of squares
 * (lib/squares.ts), so areas and long routes may overlap ("If they overlap, make sure it's only downloaded once"): a kept
 * map is a list of squares, each kept once under its checksum whichever maps name it, and deleted with the last that
 * does. A whole pack kept from before (one file, under its id) works until the maps that stand for it (`replaces`) are in,
 * and a server that still lists whole packs is read as it was. What is opened of them: lib/openPacks.ts.
 *
 * Listed by GET /api/offline/packs and served as gzip JSON (core/offline_packs.py). Kept compressed in IndexedDB
 * (REGION_PACK_DB), each file checked against its checksum. The maps' names, squares and sizes are also kept in
 * localStorage, so Settings and a ride with no signal know them without opening the database. Map data only: nothing
 * about the rider, but the name and squares of a route whose map the rider added, on this device alone.
 */
import { haversineM, type LonLat } from "./geo.ts";
import { t } from "./i18n.ts";
import { keptDatabase, resultOf } from "./keptDatabase.ts";
import { isIos } from "./installOffer.ts";
import { sizeText } from "./offlineRoutes.ts";
import { keepSquaresOnce } from "./keptSquares.ts";
import { SQUARE_DEG, isSquareId, squareAt, squareXY, squaresAlong } from "./squares.ts";

export const REGION_PACK_DB = "routemaker-region-pack";
const STATUS_KEY = "routemaker.regionPacks";
// v0.27.0 kept one pack, under this key and the database's "pack" key: read as kept until it is replaced or deleted.
const LEGACY_STATUS_KEY = "routemaker.regionPack";
const LEGACY_DB_KEY = "pack";
const AREAS_KEY = "routemaker.regionPackAreas";

// ---- Words (Settings > Riding; Go and Ride's 20 languages) ----------------------------------------------------------

export const PACK_LABEL = t("Map for no signal");
export const PACK_HELP = [
  t("With no signal, a ride finds its way back to the route: always near it, and anywhere in an area downloaded here."),
  t("In a downloaded area, Go also plans new routes with no signal."),
  t("Each area updates when the map does."),
];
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
/** What a map's row says where some of it, or all, is on the phone already, in another map. */
export const moreText = (size: string) => t("{size} more", { size });
export const PACK_ALL_HERE = t("Already on this phone");
export const PACK_CORRIDORS = t("Long routes");
export const PACK_ALL_AREAS = t("All areas");
/** Under the popout's map: before the first tap, where another map covers the same spot, and where none does. */
export const PACK_TAP = t("Tap where you ride.");
export const tapAgainText = (name: string) => t("Tap again for {name}.", { name });
export const PACK_NOT_THERE = t("No map there yet.");
/** The map drawn whole, or the ground near the rider. */
export const PACK_SHOW_ALL = t("Show all");
export const PACK_NEAR_YOU = t("Near you");
/** "12 of 27 MB", as a map downloads. */
export function progressText(done: number, total: number): string {
  const unit = total >= 1024 * 1024 ? 1024 * 1024 : 1024;
  return t("{done} of {size}", { done: String(Math.min(Math.round(done / unit), Math.max(1, Math.round(total / unit)))), size: sizeText(total) });
}
export const PACK_FAILED = t("Could not download it. Try again with a signal.");
export const PACK_NO_ROOM = t("Not enough room on this phone.");
export const PACK_NO_LIST = t("Needs a signal to list the maps.");
export const PACK_MAP_LABEL = t("Map of the areas");

/** "On this phone: 31 MB" */
export const onPhoneText = (size: string) => t("On this phone: {size}", { size });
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
 * The maps' names in the page's language, by the server's own (English) name (core/offline_packs.py REGIONS); as the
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
  // Since 2026-12-25, those with roads today. Any other is shown as the server names it until it has its words here.
  Washington: t("Washington"),
  "Delmarva and the Beaches": t("Delmarva and the Beaches"),
  "Richmond and Central Virginia": t("Richmond and Central Virginia"),
  "Hampton Roads and Williamsburg": t("Hampton Roads and Williamsburg"),
  "Shenandoah and the Quiet Zone": t("Shenandoah and the Quiet Zone"),
  "Roanoke and Southwest Virginia": t("Roanoke and Southwest Virginia"),
  "Frederick, Cumberland and Gettysburg": t("Frederick, Cumberland and Gettysburg"),
  Pittsburgh: t("Pittsburgh"),
  "C&O Canal and Great Allegheny Passage": t("C&O Canal and Great Allegheny Passage"),
  "Skyline Drive and Blue Ridge Parkway": t("Skyline Drive and Blue Ridge Parkway"),
  "US Bike Route 76 across Virginia": t("US Bike Route 76 across Virginia"),
  "East Coast Greenway, North Carolina line to DC": t("East Coast Greenway, North Carolina line to DC"),
  "TransVirginia, DC to Damascus": t("TransVirginia, DC to Damascus"),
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

/** A map's squares: each one's size and checksum. */
export type Squares = Record<string, [bytes: number, sha256: string]>;

/** One map as GET /api/offline/packs lists it: a list of squares, or (an earlier server) one whole pack. */
export interface PackInfo {
  id: string;
  name: string;
  bytes: number;
  sha256: string;
  url: string;
  area: PackArea | null;
  /** The packs of earlier maps it stands for (core/offline_packs.py Region.replaces). */
  replaces: string[];
  /** Its squares; absent on a whole pack, which alone has a `sha256` and `url`. */
  squares?: Squares;
  /** "route": one the rider added for a planned route (routeMap), never listed. */
  kind?: "area" | "corridor" | "route";
}

export interface PackList {
  buildId: string;
  /** Every square the server has, and where; absent where it lists whole packs. */
  squares?: Squares;
  squaresDir?: string;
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
  /** The database key of a whole pack: its id (a v0.27.0 pack: "pack"). */
  key: string;
  /** The squares of a map made of them, each in the database under its checksum. */
  squares?: Squares;
  kind?: PackInfo["kind"];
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

const isSquare = (v: unknown): v is [number, string] => Array.isArray(v) && typeof v[0] === "number" && typeof v[1] === "string" && /^[0-9a-f]{64}$/.test(v[1]);

/** The list's `squares` and `maps` (a server since 2026-12-25), or null where it lists whole packs. */
function readMaps(body: { squares?: unknown; squares_dir?: unknown; maps?: unknown }): { squares: Squares; squaresDir: string; maps: PackInfo[] } | null {
  const dir = body.squares_dir;
  if (typeof dir !== "string" || !/^\/offline-packs\/[\w-]+\/$/.test(dir) || !Array.isArray(body.maps) || !body.squares || typeof body.squares !== "object") return null;
  const squares: Squares = {};
  for (const [id, square] of Object.entries(body.squares)) if (isSquareId(id) && isSquare(square)) squares[id] = [square[0], square[1]];
  const maps: PackInfo[] = [];
  for (const m of body.maps as Record<string, unknown>[]) {
    if (!m || typeof m.id !== "string" || typeof m.name !== "string" || !Array.isArray(m.squares)) continue;
    const map = mapOf(m.id, m.name, m.squares as string[], squares, m.kind === "corridor" ? "corridor" : "area");
    if (!map) continue;
    const replaces = Array.isArray(m.replaces) ? m.replaces.filter((r): r is string => typeof r === "string") : [];
    maps.push({ ...map, replaces, area: { ...map.area!, far: m.far === true } });
  }
  return { squares, squaresDir: dir, maps };
}

/** A map of those of `ids` that `squares` has, or null for none. */
function mapOf(id: string, name: string, ids: readonly string[], squares: Squares, kind: PackInfo["kind"]): PackInfo | null {
  const has = ids.filter((square) => Object.hasOwn(squares, square));
  if (!has.length) return null;
  const own = Object.fromEntries(has.map((square) => [square, squares[square]]));
  return { id, name, bytes: bytesOf(own), sha256: "", url: "", area: squaresArea(has), replaces: [], squares: own, kind };
}

const bytesOf = (squares: Squares): number => Object.values(squares).reduce((sum, [bytes]) => sum + bytes, 0);

/** Squares as a shape to draw: a box for each run of them side by side. */
export function squaresArea(ids: Iterable<string>): PackArea {
  const rows = new Map<number, number[]>();
  for (const id of ids) {
    const [x, y] = squareXY(id);
    rows.set(y, [...(rows.get(y) ?? []), x]);
  }
  const shape: LonLat[][][] = [];
  for (const [y, xs] of rows) {
    xs.sort((a, b) => a - b);
    for (let i = 0, from = 0; i < xs.length; i++) {
      if (xs[i + 1] === xs[i] + 1) continue;
      const [w, e, s, n] = [xs[from] * SQUARE_DEG, (xs[i] + 1) * SQUARE_DEG, y * SQUARE_DEG, (y + 1) * SQUARE_DEG];
      shape.push([[[w, s], [e, s], [e, n], [w, n], [w, s]]]);
      from = i + 1;
    }
  }
  return { shape, far: false };
}

/** A list this old is asked for again before a download: the server's files may have moved. Our default. */
const LIST_FRESH_MS = 3_600_000;
let lastList: { list: PackList; at: number } | null = null;
let asking: Promise<PackList | null> | null = null;

/** The list last fetched since the app opened, else fetched once now; `fresh`: fetched again where it is old. Null with no signal. */
export async function packListOnce(fetcher: typeof fetch = fetch, fresh = false): Promise<PackList | null> {
  if (lastList && !(fresh && Date.now() - lastList.at > LIST_FRESH_MS)) return lastList.list;
  asking ??= fetchPackList(fetcher).finally(() => (asking = null));
  return asking;
}

/** For tests: no list fetched yet. */
export function forgetPackList(): void {
  lastList = null;
}

/** The packs on offer, or null (no signal, not built yet, refused). Never throws. */
export async function fetchPackList(fetcher: typeof fetch = fetch): Promise<PackList | null> {
  try {
    const answer = await fetcher("/api/offline/packs?preset=default");
    if (!answer.ok) return null;
    const body = (await answer.json()) as { build_id?: unknown; packs?: unknown; level_factor?: unknown; level_factors?: unknown; box?: unknown; squares?: unknown; squares_dir?: unknown; maps?: unknown };
    if (typeof body.build_id !== "string" || !Array.isArray(body.packs) || !Array.isArray(body.level_factor)) return null;
    const made = readMaps(body);
    const packs: PackInfo[] = made?.maps ?? [];
    for (const p of made ? [] : (body.packs as Record<string, unknown>[])) {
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
    const list: PackList = { buildId: body.build_id, packs, levelFactor: body.level_factor as number[], levelFactors: readFactors(body.level_factors), box, ...(made ? { squares: made.squares, squaresDir: made.squaresDir } : {}) };
    lastList = { list, at: Date.now() };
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

/** Every kept map, from localStorage (a v0.27.0 pack too); none when storage is not readable. */
export function keptPacks(): KeptPack[] {
  const now = read<unknown[]>(STATUS_KEY);
  if (Array.isArray(now)) return now.filter(isKept).map((k) => ({ ...k, key: typeof k.key === "string" ? k.key : k.id }));
  const legacy = read<unknown>(LEGACY_STATUS_KEY);
  return isKept(legacy) ? [{ ...legacy, key: LEGACY_DB_KEY }] : [];
}

/** The kept whole packs, from before maps were made of squares. */
export const keptWhole = (kept: readonly KeptPack[] = keptPacks()): KeptPack[] => kept.filter((k) => !k.squares);

/** A kept square: its bytes' key and size, and the newest kept map that has it, for its prices. */
export interface KeptSquare {
  sha256: string;
  bytes: number;
  map: KeptPack;
}

/** Every kept square by id; one kept from two builds is the newest's. */
export function keptSquares(kept: readonly KeptPack[] = keptPacks()): Map<string, KeptSquare> {
  const out = new Map<string, KeptSquare>();
  for (const map of kept) {
    for (const [id, [bytes, sha256]] of Object.entries(map.squares ?? {})) {
      const was = out.get(id);
      if (!was || was.map.buildId < map.buildId) out.set(id, { sha256, bytes, map });
    }
  }
  return out;
}

/** What `kept` takes on the phone: a square in several maps once. */
export function keptBytes(kept: readonly KeptPack[]): number {
  const squares = new Map(kept.flatMap((k) => Object.values(k.squares ?? {}).map(([bytes, sha256]) => [sha256, bytes] as const)));
  return [...squares.values()].reduce((sum, bytes) => sum + bytes, 0) + keptWhole(kept).reduce((sum, k) => sum + k.bytes, 0);
}

/** What downloading `packs` would fetch: not what the phone has, in another map or from a download cut short. */
export function bytesToGet(packs: readonly PackInfo[], kept: readonly KeptPack[] = keptPacks()): number {
  const has = new Set([...kept.flatMap((k) => shasOf(k.squares)), ...Object.values(unfinished()).flatMap((u) => u.got)]);
  let sum = 0;
  for (const pack of packs) {
    if (!pack.squares) sum += pack.bytes;
    for (const [bytes, sha256] of Object.values(pack.squares ?? {})) {
      if (has.has(sha256)) continue;
      has.add(sha256);
      sum += bytes;
    }
  }
  return sum;
}

const shasOf = (squares: Squares | undefined): string[] => Object.values(squares ?? {}).map(([, sha256]) => sha256);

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
  // A map's squares say where it covers: only whole packs' areas are kept.
  for (const pack of list.packs) if (pack.area && !pack.squares) areas[pack.id] = pack.area;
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

/** Whether a map made of squares has the one holding `here`, or a whole pack's area holds it. */
export const mapHolds = (map: PackInfo | KeptPack, here: LonLat): boolean =>
  map.squares ? Object.hasOwn(map.squares, squareAt(here)) : "area" in map ? !!map.area && inArea(map.area, here) : covers(map.id, here);

const inArea = (area: PackArea, here: LonLat): boolean => area.shape.some(([outer, ...holes]) => inRing(here, outer) && !holes.some((hole) => inRing(here, hole)));

/** The middle of a map's ground: the mean of its squares, or of a whole pack's box. */
export function middleOf(map: PackInfo | KeptPack): LonLat | null {
  if (map.squares) {
    const all = Object.keys(map.squares).map(squareXY);
    return [(all.reduce((sum, [x]) => sum + x + 0.5, 0) / all.length) * SQUARE_DEG, (all.reduce((sum, [, y]) => sum + y + 0.5, 0) / all.length) * SQUARE_DEG];
  }
  const points = ("area" in map && map.area ? map.area.shape : []).flatMap((polygon) => polygon[0]);
  if (!points.length) return null;
  const mid = (axis: 0 | 1) => (Math.min(...points.map((p) => p[axis])) + Math.max(...points.map((p) => p[axis]))) / 2;
  return [mid(0), mid(1)];
}

/** The areas (never a long route or a route's own map) that hold `here`, the one it is nearest the middle of first. */
export function areasAt<T extends PackInfo | KeptPack>(here: LonLat, maps: readonly T[]): T[] {
  const miles = (map: T) => {
    const mid = middleOf(map);
    return mid ? haversineM(here, mid) : Infinity;
  };
  return maps
    .filter((map) => (map.kind ?? "area") === "area" && mapHolds(map, here))
    .map((map) => ({ map, miles: miles(map) }))
    .sort((a, b) => a.miles - b.miles)
    .map(({ map }) => map);
}

/** Whether `id`'s area holds `here`, by the areas last listed: inside a polygon's outer ring and none of its holes. */
export function covers(id: string, here: LonLat, found: Areas | null = storedAreas()): boolean {
  const area = found?.areas[id];
  return !!area && inArea(area, here);
}

/**
 * The kept whole pack a ride at `here` opens: one whose area holds it, today's before one kept from an earlier map; else, where
 * the areas are not known (kept before they were listed) or the rider is just outside every kept area, the only one
 * kept. Null: none.
 */
export function packFor(here: LonLat | null | undefined, kept: KeptPack[] = keptWhole()): string | null {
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

const db = keptDatabase(REGION_PACK_DB, (made) => void made.createObjectStore("pack"));

function run<T>(mode: IDBTransactionMode, act: (store: IDBObjectStore) => IDBRequest<T>): Promise<T> {
  return db("pack", mode, (tx) => resultOf(act(tx.objectStore("pack"))));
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

// ---- Downloads: one map at a time, the rest waiting ------------------------------------------------------------------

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
  /** Of the squares the phone did not have as it started: bytes in, and all of them. 0 of 0 for a whole pack. */
  got: number;
  total: number;
}

const jobs: Job[] = [];
const listeners = new Set<() => void>();
const tell = () => listeners.forEach((listen) => listen());

/** Called whenever a download starts, ends, is added or has one more square in; the unsubscribe. */
export function onDownloads(listen: () => void): () => void {
  listeners.add(listen);
  return () => void listeners.delete(listen);
}

/** The pack downloading now, how far it is (bytes; a total of 0 is not known), and those waiting their turn, by id. */
export function downloads(): { active: string | null; waiting: string[]; got: number; total: number } {
  return { active: jobs[0]?.pack.id ?? null, waiting: jobs.slice(1).map((j) => j.pack.id), got: jobs[0]?.got ?? 0, total: jobs[0]?.total ?? 0 };
}

/** Whether two maps, listed or kept, are of the same files. */
function sameFiles(a: Pick<PackInfo, "sha256" | "squares">, b: Pick<PackInfo, "sha256" | "squares">): boolean {
  if (!a.squares || !b.squares) return !a.squares && !b.squares && a.sha256 === b.sha256;
  const [one, two] = [a.squares, b.squares];
  const ids = Object.keys(one);
  return ids.length === Object.keys(two).length && ids.every((id) => two[id]?.[1] === one[id][1]);
}

/**
 * Download `pack`, check it against its checksum, and keep it (in place of the same area's older map, and of a pack from
 * an earlier map once every pack standing for it is in); the outcome. One at a time for the whole app: a pack already
 * downloading or waiting is joined, any other waits its turn.
 */
export function downloadPack(pack: PackInfo, list: PackList, fetcher: typeof fetch = fetch, store: PackStore = indexedDbStore): Promise<DownloadOutcome> {
  const same = jobs.find((j) => (pack.squares || j.pack.squares ? j.pack.id === pack.id && sameFiles(j.pack, pack) : j.pack.sha256 === pack.sha256));
  if (same) return same.done;
  let resolve!: (outcome: DownloadOutcome) => void;
  const done = new Promise<DownloadOutcome>((r) => (resolve = r));
  jobs.push({ pack, list, fetcher, store, done, resolve, cancelled: false, got: 0, total: 0 });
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

/** One file of a map, and the database key it is kept under. */
interface Part {
  key: string;
  sha256: string;
  url: string;
  bytes: number;
}

/** This many squares are fetched side by side. Our default. */
const AT_ONCE = 4;

/** One file fetched, checked and stored; a square that fails is asked for once more, so one lost request does not stop a map. */
async function fetchPart(part: Part, tries: number, fetcher: typeof fetch, store: PackStore): Promise<DownloadOutcome> {
  let bytes: ArrayBuffer | null = null;
  for (let left = tries; left > 0 && !bytes; left--) {
    try {
      const answer = await fetcher(part.url);
      const got = answer.ok ? await answer.arrayBuffer() : null;
      if (got && (await sha256Hex(got)) === part.sha256) bytes = got;
    } catch {
      // No signal, or cut off.
    }
  }
  if (!bytes) return "failed";
  try {
    await store.put(part.key, bytes);
    return "kept";
  } catch (error) {
    return error instanceof DOMException && error.name === "QuotaExceededError" ? "no-room" : "failed";
  }
}

/**
 * Every file of the job's map the phone does not have, then the map kept in one step: the one it stands for is ridden
 * until all are in. A map of squares cut short keeps those that came, for the next try.
 */
async function fetchAndKeep(job: Job): Promise<DownloadOutcome> {
  const { pack, list, fetcher, store } = job;
  let parts: Part[] = [{ key: pack.id, sha256: pack.sha256, url: pack.url, bytes: pack.bytes }];
  if (pack.squares) {
    const got = noteUnfinished(pack);
    const has = new Set(store.keys ? await store.keys().catch(() => []) : [...got, ...keptPacks().flatMap((k) => shasOf(k.squares))]);
    parts = Object.entries(pack.squares)
      .filter(([, [, sha256]]) => !has.has(sha256))
      .map(([id, [bytes, sha256]]) => ({ key: sha256, sha256, url: `${list.squaresDir ?? ""}sq-${id}.json.gz`, bytes }));
    job.total = parts.reduce((sum, part) => sum + part.bytes, 0);
    tell();
  }
  let stopped: DownloadOutcome | null = null;
  let at = 0;
  const fetchNext = async () => {
    while (!stopped && !job.cancelled && at < parts.length) {
      const part = parts[at++];
      const outcome = await fetchPart(part, pack.squares ? 2 : 1, fetcher, store);
      if (outcome !== "kept") stopped ??= outcome;
      else if (pack.squares) {
        noteUnfinished(pack, part.sha256);
        job.got += part.bytes;
        tell();
      }
    }
  };
  await Promise.all(Array.from({ length: AT_ONCE }, fetchNext));
  const before = keptPacks();
  // Deleted while it downloaded: not kept. No room: nothing half-kept takes what there is. Failed: squares stay, for the next try.
  if (job.cancelled || stopped) {
    const outcome: DownloadOutcome = job.cancelled ? "cancelled" : stopped!;
    if (outcome !== "failed") forgetUnfinished(pack.id);
    // Over: it no longer claims its files.
    job.cancelled = true;
    if (!(pack.squares && outcome === "failed")) await dropUnnamed(store, pack.squares ? shasOf(pack.squares) : [pack.id]);
    return outcome;
  }
  const kept: KeptPack = {
    id: pack.id,
    name: pack.name,
    buildId: list.buildId,
    bytes: pack.bytes,
    sha256: pack.sha256,
    levelFactor: list.levelFactor,
    ...(list.levelFactors ? { levelFactors: list.levelFactors } : {}),
    key: pack.id,
    ...(pack.squares ? { squares: pack.squares, kind: pack.kind } : {}),
  };
  // The same map as it was, and each pack from an earlier map that the list no longer has once every listed map standing
  // for it is kept (Everything, once Washington's, Baltimore's and Frederick's are in).
  const listed = new Map(list.packs.map((p) => [p.id, p]));
  const now = new Set([...before.filter((k) => !k.squares === !listed.get(k.id)?.squares).map((k) => k.id), pack.id]);
  const replaced = (id: string) => {
    const standing = list.packs.filter((p) => p.replaces.includes(id));
    return !listed.has(id) && standing.length > 0 && standing.every((p) => now.has(p.id));
  };
  const gone = before.filter((k) => k.id === pack.id || replaced(k.id));
  writeKept([...before.filter((k) => !gone.includes(k)), kept]);
  forgetUnfinished(pack.id);
  await dropUnnamed(store, gone.flatMap(keysOf));
  void keepClosedSites();
  return "kept";
}

const keysOf = (k: KeptPack): string[] => (k.squares ? shasOf(k.squares) : [k.key]);

// ---- A download of squares cut short -------------------------------------------------------------------------------

const UNFINISHED_KEY = "routemaker.regionPacksUnfinished";
/** Squares of a map whose download was cut short are kept this long for the next try. Our default. */
export const UNFINISHED_KEEP_MS = 7 * 24 * 3_600_000;

/** The maps whose download has not finished, and the squares that came. */
function unfinished(nowMs = Date.now()): Record<string, { at: number; got: string[] }> {
  const all = read<Record<string, { at: number; got: string[] }>>(UNFINISHED_KEY) ?? {};
  return Object.fromEntries(Object.entries(all).filter(([, u]) => Array.isArray(u?.got) && nowMs - u.at < UNFINISHED_KEEP_MS));
}

/** Lets go of the squares of downloads cut short too long ago. */
async function dropOldUnfinished(store: PackStore = indexedDbStore): Promise<void> {
  const [all, still] = [read<object>(UNFINISHED_KEY), unfinished()];
  if (!all || Object.keys(all).length === Object.keys(still).length) return;
  write(UNFINISHED_KEY, Object.keys(still).length ? still : null);
  await dropUnnamed(store);
}

/** Notes a map's download under way, with one more square in it; the squares that had come. */
function noteUnfinished(pack: PackInfo, sha256?: string): string[] {
  const all = unfinished();
  const got = all[pack.id]?.got ?? [];
  if (sha256) got.push(sha256);
  write(UNFINISHED_KEY, { ...all, [pack.id]: { at: Date.now(), got } });
  return got;
}

function forgetUnfinished(id: string | null): void {
  const { [id ?? ""]: _, ...rest } = unfinished();
  write(UNFINISHED_KEY, id !== null && Object.keys(rest).length ? rest : null);
}

/**
 * Delete the bytes nothing names: no kept map, no download under way, waiting or cut short lately. Every one in the
 * database, or `candidates` where it cannot be listed.
 */
async function dropUnnamed(store: PackStore, candidates: readonly string[] = []): Promise<void> {
  const named = new Set(keptPacks().flatMap(keysOf));
  // A map deleted while it downloaded has no claim; the one replaced meanwhile is still named by the kept maps.
  for (const { pack, cancelled } of jobs) if (!cancelled) for (const key of pack.squares ? shasOf(pack.squares) : [pack.id]) named.add(key);
  for (const { got } of Object.values(unfinished())) for (const key of got) named.add(key);
  try {
    for (const key of store.keys ? await store.keys() : candidates) if (!named.has(key)) await store.delete(key).catch(() => undefined);
  } catch {
    // The database could not be read: what was deleted is still gone from the list.
  }
}

/** The closed sites of the whole map (about 1.6 MB), which the map draws with no signal; the download does not wait. */
const keepClosedSites = () => import("./cellStore.ts").then((m) => m.mapCells.keep(null)).catch(() => false);

/** Remove one kept map, and the squares no other kept map has. */
export async function removePack(id: string, store: PackStore = indexedDbStore): Promise<void> {
  // Its download under way (a newer map) is not kept when it lands; one waiting is dropped.
  if (jobs[0]?.pack.id === id) jobs[0].cancelled = true;
  for (let i = jobs.length - 1; i >= 1; i--) if (jobs[i].pack.id === id) jobs.splice(i, 1)[0].resolve("cancelled");
  tell();
  const before = keptPacks();
  writeKept(before.filter((k) => k.id !== id));
  forgetUnfinished(id);
  await dropUnnamed(store, before.filter((k) => k.id === id).flatMap(keysOf));
}

/** Remove every kept map, and the downloads waiting. */
export async function removeAll(store: PackStore = indexedDbStore): Promise<void> {
  cancelWaiting();
  if (jobs[0]) jobs[0].cancelled = true;
  const before = keptPacks();
  writeKept([]);
  forgetUnfinished(null);
  await dropUnnamed(store, before.flatMap(keysOf));
}

// ---- A planned route's own map -----------------------------------------------------------------------------------

/**
 * "maybe offer to add on the squares that would cover most of a planned route before starting" (Stephen, 2026-12-25).
 * The map of a route: the listed squares it passes through, with the next ones where it runs near their edge
 * (lib/squares.ts squaresAlong). Null where the phone has all of those it passes through that the list has.
 */
export function routeMap(line: readonly LonLat[], name: string, list: PackList, kept: readonly KeptPack[] = keptPacks()): PackInfo | null {
  if (!list.squares) return null;
  const { passed, all } = squaresAlong(line);
  const has = keptSquares(kept);
  // A whole pack kept from before stands for the squares its area holds the route in.
  const [areas, whole] = [storedAreas(), keptWhole(kept)];
  const inWhole = (id: string) => whole.length > 0 && line.every((p) => squareAt(p) !== id || whole.some((k) => covers(k.id, p, areas)));
  if (!passed.some((id) => Object.hasOwn(list.squares!, id) && !has.has(id) && !inWhole(id))) return null;
  return mapOf(`route:${passed.sort().join(" ")}`, name, all, list.squares, "route");
}

const ROUTES_ASKED_KEY = "routemaker.regionPackRoutesAsked";
/** At most this many routes' answers are kept. Our default. */
const ROUTES_ASKED = 40;

/** Whether a route's map was closed or added before: not offered again. */
export const routeAsked = (id: string): boolean => (read<string[]>(ROUTES_ASKED_KEY) ?? []).includes(id);

export function rememberRouteAsked(id: string): void {
  write(ROUTES_ASKED_KEY, [id, ...(read<string[]>(ROUTES_ASKED_KEY) ?? []).filter((one) => one !== id)].slice(0, ROUTES_ASKED));
}

/** A shorter route is not offered its map: the mile kept with every route is enough of a net there. Our default. */
export const ROUTE_OFFER_MIN_MILES = 10;
/** Closed on this many routes with none added in between, the offer is not made again: Settings has the maps. Our default. */
export const ROUTE_OFFER_CLOSES = 3;
const ROUTES_CLOSED_KEY = "routemaker.regionPackRoutesClosed";

export const routeOffersStopped = (): boolean => (read<number>(ROUTES_CLOSED_KEY) ?? 0) >= ROUTE_OFFER_CLOSES;

/** The rider's answer to an offer: closed counts toward ROUTE_OFFER_CLOSES, Add starts the count over. */
export function noteRouteAnswer(answer: "add" | "close"): void {
  write(ROUTES_CLOSED_KEY, answer === "add" ? null : (read<number>(ROUTES_CLOSED_KEY) ?? 0) + 1);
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
  // A server back to listing whole packs has nothing newer for a map of squares.
  if (k.squares && !list.squares) return [];
  // A route's map, or one no longer listed: its own squares as they are now.
  const fresh = list.packs.find((p) => p.id === k.id) ?? (k.squares && mapOf(k.id, k.name, Object.keys(k.squares), list.squares!, k.kind));
  if (fresh) return sameFiles(fresh, k) ? [] : [fresh];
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
  if (!same) offerShown = { list, packs, bytes: bytesToGet(packs) };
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
  // Nothing to fetch (a square dropped, or already here in another map): brought up to date without asking.
  const stale = stalePacks(keptPacks(), list);
  const free = stale.filter((pack) => bytesToGet([pack]) === 0);
  for (const pack of free) void downloadPack(pack, list, fetcher, store);
  if (stale.length === free.length) {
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
    void dropOldUnfinished();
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
