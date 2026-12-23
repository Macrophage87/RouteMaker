/**
 * The phone's loader of the map cells (mapCells.mjs, mapCellsPlugin.mjs): a layer's rows in a box, from the zoom 9
 * squares the box touches. Load it on demand (`import("./cellStore.ts")`): the first load has no room for it.
 *
 * A square the manifest does not list has no rows. One that could not be fetched is never taken for that: the answer
 * says it is not complete, and the square is asked for again RETRY_MS later at the soonest.
 */
import { mapCellsManifestUrl } from "virtual:map-cells";
import { corridorTiles } from "./corridor.ts";
import { lonLatToTile, type LonLat } from "./geo.ts";

/** [west, south, east, north]. */
export type Box = readonly [number, number, number, number];

export interface CellRows {
  rows: unknown[];
  /** False while a square asked for could not be loaded. */
  complete: boolean;
  /** The layers' rows in the whole map (the manifest's); 0 too when the manifest could not be loaded. */
  count: number;
  /** Every square the layers have was asked for: `rows` is the whole map's, if complete. */
  all: boolean;
}

interface Cell {
  /** Each row's place in the layer's whole file, as text that sorts so; after a "|", if any, what it is known by. */
  at: string[];
  rows: unknown[];
}
interface Manifest {
  zoom: number;
  layers: Record<string, { count: number; cells: Record<string, string> }>;
}

/** A failed file's wait before the next try (our default, unmeasured). */
export const RETRY_MS = 30_000;
/** Squares kept in memory (our default): several views' worth; the last answer's are kept however many they are. */
export const CELLS_IN_MEMORY = 16;
/** How long an answer waits for slow squares before `early` is shown what is in (our default). */
const EARLY_MS = 2_000;
const CLOSED = ["closed", "closed-gated"];
/** The layers fetched along a route for a ride with no signal: those the map always draws, and the places to eat. */
const ROUTE_LAYERS = [...CLOSED, "food"];
/** How far either side of a route its squares are fetched for, and `nearest`'s first ring: a mile, in meters (our default). */
export const ROUTE_M = 1_609;
/** corridorTiles samples the line at up to `m` apart, so its boxes can stop 11% short of `m` from a slanting line. */
const SLANT = 1.12;

export function cellStore(manifestUrl: string, { fetch: get = (url: string, init?: RequestInit) => fetch(url, init), limit = CELLS_IN_MEMORY, earlyMs = EARLY_MS, worker = globalThis.navigator?.serviceWorker as EventTarget | undefined } = {}) {
  const folder = manifestUrl.slice(0, manifestUrl.lastIndexOf("/") + 1);
  // Loaded or on the way, least recently used first; a failed file leaves it.
  const files = new Map<string, Promise<unknown>>();
  const failedAt = new Map<string, number>();
  const onPhone = new Set<string>();

  /** `again`: the rider asked, so a file that failed a moment ago is tried at once. */
  function load<T>(url: string, again = false): Promise<T> {
    let file = files.get(url);
    if (!file) {
      if (!again && Date.now() - (failedAt.get(url) ?? -Infinity) < RETRY_MS) return Promise.reject(new Error("failed a moment ago"));
      file = get(url).then((r) => (r.ok ? r.json() : Promise.reject(new Error(String(r.status)))));
      file.catch(() => {
        files.delete(url);
        failedAt.set(url, Date.now());
      });
    }
    files.delete(url);
    files.set(url, file);
    return file as Promise<T>;
  }

  // On a first visit the first squares are in before the service worker is: they are asked for again once it has the
  // page, for it to keep (sw/swCore.mjs); the browser's own cache answers. The worker before did not keep `keep`'s.
  const newWorker = () => {
    onPhone.clear();
    for (const url of files.keys()) void get(url).catch(() => undefined);
  };
  worker?.addEventListener("controllerchange", newWorker, { once: true });

  /** The layers' files whose square passes `test`; a square not listed has no rows. */
  const listed = (manifest: Manifest, layers: readonly string[], test: (x: number, y: number) => boolean) =>
    layers.flatMap((layer) =>
      Object.entries(manifest.layers[layer]?.cells ?? {})
        .filter(([key]) => test(...(key.split("/").map(Number) as [number, number])))
        .map(([, file]) => folder + file),
    );

  /** The rows of `layers` in the squares `pick` finds at the manifest's zoom, once each, in their file's order. */
  async function squares(layers: readonly string[], pick: (zoom: number) => (x: number, y: number) => boolean, again: boolean, early?: (rows: unknown[]) => void): Promise<CellRows> {
    let manifest: Manifest;
    try {
      manifest = await load<Manifest>(manifestUrl, again);
    } catch {
      return { rows: [], complete: false, count: 0, all: false };
    }
    const urls = listed(manifest, layers, pick(manifest.zoom));
    const cells: Cell[] = [];
    const joined = () => {
      // By what a row is known by: with no signal a square can be of an older build than the one beside it.
      const known = new Map<string, { at: string; row: unknown }>();
      for (const cell of cells) cell.at.forEach((at, i) => known.set(at.slice(at.indexOf("|") + 1), { at, row: cell.rows[i] }));
      return [...known.values()].sort((a, b) => (a.at < b.at ? -1 : 1)).map(({ row }) => row);
    };
    const slow = early && setTimeout(() => cells.length > 0 && early(joined()), earlyMs);
    await Promise.all(urls.map((url) => load<Cell>(url, again).then((cell) => cells.push(cell), () => undefined)));
    clearTimeout(slow);
    const used = new Set([manifestUrl, ...urls]);
    for (const url of files.keys()) {
      if (files.size <= Math.max(limit + 1, used.size)) break;
      if (!used.has(url)) files.delete(url);
    }
    return {
      rows: joined(),
      complete: cells.length === urls.length,
      count: layers.reduce((n, layer) => n + (manifest.layers[layer]?.count ?? 0), 0),
      all: urls.length === listed(manifest, layers, () => true).length,
    };
  }

  /**
   * The rows of `layers` in the squares `box` touches. Two layers may be asked for together only when they are cut from
   * one file. `early` is called once if a square is slow, with the rows in so far.
   */
  function rows(layers: readonly string[], box: Box, early?: (rows: unknown[]) => void, again = false): Promise<CellRows> {
    const inBox = (zoom: number) => {
      const nw = lonLatToTile([box[0], box[3]], zoom);
      const se = lonLatToTile([box[2], box[1]], zoom);
      return (x: number, y: number) => x >= nw.x && x <= se.x && y >= nw.y && y <= se.y;
    };
    return squares(layers, inBox, again, early);
  }

  /** Which squares hold every place within `m` meters of `line` (a point is a line of one). */
  const within = (line: readonly LonLat[], m: number) => (zoom: number) => {
    const along = new Set(corridorTiles(line, zoom, m * SLANT).map(({ x, y }) => `${x}/${y}`));
    return (x: number, y: number) => along.has(`${x}/${y}`);
  };

  /**
   * The rows near `line`, ring by ring (a mile, then twice as far each time) until `enough` or the whole map. Every row
   * within `m` meters of the line is among them, so none nearer than that is missed; one further off may have others,
   * not loaded, nearer than it. With a square that could not be loaded, the last ring that was whole (`m` 0: none).
   */
  async function nearest(layers: readonly string[], line: readonly LonLat[], enough: (rows: unknown[], m: number) => boolean): Promise<CellRows & { m: number }> {
    let last: CellRows & { m: number } = { rows: [], complete: false, count: 0, all: false, m: 0 };
    for (let m = ROUTE_M; ; m *= 2) {
      const got = await squares(layers, within(line, m), true);
      if (!got.complete) return { ...last, complete: false };
      last = { ...got, m: got.all ? Infinity : m };
      if (got.all || enough(got.rows, m)) return last;
    }
  }

  /**
   * Fetch squares one at a time, for the service worker to keep (sw/swCore.mjs), and the manifest again, which the page
   * may have asked for before it had a worker: those of ROUTE_LAYERS and `more`, the layers the rider has on, along
   * `line`; with none, every closed site's, for a downloaded area (lib/regionPack.ts). Best effort: whether all are in.
   */
  async function keep(line: readonly LonLat[] | null, signal?: AbortSignal, more: readonly string[] = []): Promise<boolean> {
    const manifest = await load<Manifest>(manifestUrl).catch(() => null);
    if (!manifest) return false;
    const urls = line ? listed(manifest, [...ROUTE_LAYERS, ...more], within(line, ROUTE_M)(manifest.zoom)) : listed(manifest, CLOSED, () => true);
    for (const url of [manifestUrl, ...urls]) {
      if (onPhone.has(url)) continue;
      await get(url, { signal })
        .then(async (r) => {
          await r.arrayBuffer();
          if (r.ok) onPhone.add(url);
        })
        .catch(() => undefined);
    }
    return [manifestUrl, ...urls].every((url) => onPhone.has(url));
  }

  return { rows, nearest, keep };
}
export type CellStore = ReturnType<typeof cellStore>;

/** The app's one store, shared by its layers. */
export const mapCells = cellStore(mapCellsManifestUrl);
