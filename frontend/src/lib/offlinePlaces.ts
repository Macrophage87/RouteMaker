/**
 * The bikeshare docks and transit stops kept with the fallback maps (Stephen, 2026-12-28: "Why not keep bikeshare and
 * transit locations in there?"): where they are, for the map, the place search and a bikeshare trip planned on the phone
 * (lib/offlineShare.ts) when our server cannot be reached. Never a bike count or a timetable: a kept one would be wrong.
 *
 * One small file for each kept square (lib/squares.ts), from GET /api/offline/places, in a database of its own: the maps'
 * deletes every key no map claims (regionPack.ts dropUnnamed). Fetched once a map is in, asked for again at the maps' own check,
 * deleted once no kept map has the square. Metro and the Penn Line come with the app (lib/railData.ts). Map data only.
 */
import type { DockInfo, DocksAnswer } from "./bikeshareDocks.ts";
import type { LonLat } from "./geo.ts";
import { doneOf, keptDatabase, resultOf } from "./keptDatabase.ts";
import { readJson, writeJson } from "./localJson.ts";
import { keptSquares } from "./regionPack.ts";
import { SQUARE_DEG, milesTo, squareXY } from "./squares.ts";
import type { MapStop } from "./transitStops.ts";

export interface ShareSystem {
  id: string;
  name: string;
  ebikes: boolean;
  classic: boolean;
}
type DockRow = [system: number, id: string, name: string, lon: number, lat: number];
type StopRow = [system: number, name: string, lon: number, lat: number, kind: "rail" | "bus" | "ferry", bike: "yes" | "no" | "unclear"];

/** One square's, as kept; a part the server could not read yet is null. */
export interface SquarePlaces {
  systems: ShareSystem[];
  docks: DockRow[] | null;
  stop_systems: string[];
  stops: StopRow[] | null;
}

/** Where they are kept: IndexedDB in the app, a stand-in in tests. */
export interface PlacesStore {
  get(id: string): Promise<SquarePlaces | null>;
  put(id: string, places: SquarePlaces): Promise<void>;
  delete(ids: readonly string[]): Promise<void>;
  keys(): Promise<string[]>;
}

const db = keptDatabase("routemaker-offline-places", (made) => void made.createObjectStore("square"));
const change = (act: (store: IDBObjectStore) => void) =>
  db("square", "readwrite", async (tx) => {
    act(tx.objectStore("square"));
    await doneOf(tx);
  });

const indexedDbPlaces: PlacesStore = {
  get: async (id) => (await db("square", "readonly", (tx) => resultOf<SquarePlaces | undefined>(tx.objectStore("square").get(id)))) ?? null,
  put: (id, places) => change((s) => void s.put(places, id)),
  delete: (ids) => change((s) => ids.forEach((id) => s.delete(id))),
  keys: async () => (await db("square", "readonly", (tx) => resultOf(tx.objectStore("square").getAllKeys()))).map(String),
};
let store: PlacesStore = indexedDbPlaces;
export function setPlacesStoreForTest(next: PlacesStore | null): void {
  store = next ?? indexedDbPlaces;
}

/** When each square's last came whole; 0 with a part missing, asked for again at the next check. */
const AT_KEY = "routemaker.offlinePlaces";
const HOUR_MS = 3_600_000;
/** On Wi-Fi a copy this old is asked for again (the maps' own check is every 12 h); else only one a month old. Our defaults. */
export const PLACES_FRESH_MS = 11 * HOUR_MS;
export const PLACES_OLD_MS = 30 * 24 * HOUR_MS;
const AT_ONCE = 4;
/** Asked to slow down: waited out this many times at most, this long at most. */
const WAITS = 5;
const WAIT_MOST_S = 60;

const isRows = (v: unknown, width: number): v is unknown[][] => Array.isArray(v) && v.every((row) => Array.isArray(row) && row.length >= width && typeof row[0] === "number");

/** The answer, checked; null where it is not one (a Wi-Fi sign-in page). */
export function readPlaces(body: unknown): SquarePlaces | null {
  const b = body as Partial<SquarePlaces> | null;
  if (!b || !Array.isArray(b.systems) || !Array.isArray(b.stop_systems) || b.docks === undefined || b.stops === undefined) return null;
  if ((b.docks !== null && !isRows(b.docks, 5)) || (b.stops !== null && !isRows(b.stops, 6))) return null;
  return { systems: b.systems, docks: b.docks, stop_systems: b.stop_systems, stops: b.stops };
}

/** The part the server could not read stays as it was kept. */
function merged(now: SquarePlaces, was: SquarePlaces | null): SquarePlaces {
  const docks = now.docks || !was ? now : was;
  const stops = now.stops || !was ? now : was;
  return { systems: docks.systems, docks: docks.docks, stop_systems: stops.stop_systems, stops: stops.stops };
}

let running: Promise<void> | null = null;
let again = false;

/**
 * Brings the kept squares' docks and stops up to date: what is missing or old is fetched, what no kept map has goes.
 * `wifi`: the phone may fetch what is only half a day old. One at a time; a call meanwhile runs once more after. Never throws.
 */
export function keepPlaces(wifi = false, fetcher: typeof fetch = fetch): Promise<void> {
  if (running) {
    again = true;
    return running;
  }
  running = update(wifi, fetcher)
    .catch(() => undefined)
    .then(async () => {
      while (again) {
        again = false;
        await update(false, fetcher).catch(() => undefined);
      }
    })
    .finally(() => (running = null));
  return running;
}

async function update(wifi: boolean, fetcher: typeof fetch): Promise<void> {
  const held = new Set(await store.keys());
  const at = readJson<Record<string, number>>(AT_KEY) ?? {};
  const kept = keptSquares();
  const gone = [...held].filter((id) => !kept.has(id));
  if (gone.length) await store.delete(gone);
  const left = Object.fromEntries(Object.entries(at).filter(([id]) => kept.has(id) && held.has(id)));
  if (Object.keys(left).length !== Object.keys(at).length) writeJson(AT_KEY, left);
  const oldMs = wifi ? PLACES_FRESH_MS : PLACES_OLD_MS;
  const due = [...kept.keys()].filter((id) => !(Date.now() - (left[id] ?? 0) < oldMs));
  let next = 0;
  let waits = 0;
  let stopped = false;
  const work = async () => {
    while (!stopped && next < due.length) {
      const id = due[next++];
      const ask = () => fetcher(`/api/offline/places?square=${id}`).catch(() => null);
      let answer = await ask();
      while (answer?.status === 429 && waits++ < WAITS) {
        await new Promise((r) => setTimeout(r, Math.min(Number(answer!.headers.get("Retry-After")) || 1, WAIT_MOST_S) * 1000));
        answer = await ask();
      }
      const now = answer?.ok ? readPlaces(await answer.json().catch(() => null)) : null;
      // No signal, an older server or one in trouble: the rest at the next check.
      if (!now) stopped = true;
      // Deleted meanwhile: not kept.
      else if (keptSquares().has(id)) {
        await store.put(id, merged(now, await store.get(id)));
        writeJson(AT_KEY, { ...readJson<Record<string, number>>(AT_KEY), [id]: now.docks && now.stops ? Date.now() : 0 });
      }
    }
  };
  await Promise.all(Array.from({ length: AT_ONCE }, work));
}

// ---- What is kept --------------------------------------------------------------------------------------------------

export interface KeptDock {
  system: ShareSystem;
  id: string;
  name: string;
  at: LonLat;
}
export interface KeptPlaces {
  docks: KeptDock[];
  stops: MapStop[];
}
/** At most this many squares are read at once, those nearest first. Our default. */
const MOST_SQUARES = 16;

async function placesOf(ids: readonly string[], takes: (lon: number, lat: number, bus: boolean) => boolean = () => true): Promise<KeptPlaces> {
  const out: KeptPlaces = { docks: [], stops: [] };
  // One after another: a wide view's squares together would be many megabytes at once.
  for (const square of ids) {
    const places = await store.get(square).catch(() => null);
    for (const [system, id, name, lon, lat] of places?.docks ?? []) {
      if (places!.systems[system] && takes(lon, lat, false)) out.docks.push({ system: places!.systems[system], id, name, at: [lon, lat] });
    }
    for (const [system, name, lon, lat, kind, bike] of places?.stops ?? []) {
      if (takes(lon, lat, kind === "bus")) out.stops.push({ system: places!.stop_systems[system] ?? "", name, lon, lat, bus: kind === "bus", bike, ...(kind === "ferry" ? { ferry: true } : {}) });
    }
  }
  return out;
}

/** The kept docks and stops of the squares within `miles` of any of `points`; of some kept squares with none. Never throws. */
export function placesNear(points: readonly LonLat[], miles: number): Promise<KeptPlaces> {
  const near = [...keptSquares().keys()]
    .map((id) => ({ id, far: points.length ? milesTo(id, points.map((p) => [p]), miles) : 0 }))
    .filter(({ far }) => far <= miles)
    .sort((a, b) => a.far - b.far);
  return placesOf(near.slice(0, MOST_SQUARES).map(({ id }) => id));
}

type Box = readonly [west: number, south: number, east: number, north: number];

/** The kept docks and stops in a box; null where the phone keeps none of its squares. Never throws. */
export async function placesIn(box: Box, buses = true): Promise<KeptPlaces | null> {
  const ids = [...keptSquares().keys()].filter((id) => {
    const [x, y] = squareXY(id);
    return x * SQUARE_DEG <= box[2] && (x + 1) * SQUARE_DEG >= box[0] && y * SQUARE_DEG <= box[3] && (y + 1) * SQUARE_DEG >= box[1];
  });
  const [w, s, e, n] = box;
  return ids.length ? placesOf(ids, (lon, lat, bus) => (buses || !bus) && lon >= w && lon <= e && lat >= s && lat <= n) : null;
}

/** GET /api/bikeshare/docks's answer (`path`, bikeshareDocks.ts docksPath) from what is kept, its counts unknown; null for none. */
export async function keptDocks(path: string): Promise<DocksAnswer | null> {
  const asked = new URL(path, "http://phone").searchParams;
  const box = (asked.get("bbox") ?? "").split(",").map(Number);
  const operators = asked.get("operators")?.split(",");
  const found = box.length === 4 && box.every(Number.isFinite) ? await placesIn(box as unknown as Box) : null;
  const docks = (found?.docks ?? [])
    .filter((d) => !operators || operators.includes(d.system.id))
    .map((d): DockInfo => ({ operator: d.system.id, id: d.id, name: d.name, lon: d.at[0], lat: d.at[1], classic: null, ebikes: null, docks: null, closed: false }));
  return docks.length ? { availability: "unknown", as_of: null, docks, free_bikes: [], operators: [], credit: [], kept: true } : null;
}

/** GET /api/transit/stops's stops (`box`, transitStops.ts stopsBox) from what is kept; null for none. */
export async function keptStops(box: string, busZoom: number): Promise<MapStop[] | null> {
  const asked = new URLSearchParams(box);
  const [w, s, e, n, zoom] = ["w", "s", "e", "n", "zoom"].map((k) => Number(asked.get(k)));
  const stops = (await placesIn([w, s, e, n], zoom >= busZoom))?.stops;
  return stops?.length ? stops : null;
}
