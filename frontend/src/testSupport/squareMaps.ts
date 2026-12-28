/** Fallback maps made of squares, for tests: a made-up network cut as the server cuts the real one, its list, and a phone's storage. */
import { createHash } from "node:crypto";
import { gzipSync } from "node:zlib";
import type { PackStore } from "../lib/regionPack.ts";

const FIELDS = 6;
export const SHA = (bytes: Uint8Array) => createHash("sha256").update(bytes).digest("hex");

export interface Plain {
  v: number;
  nodes: number[];
  edges: number[];
  shapes: (number[] | 0)[];
  names: string[];
  places: [string, number, number, number][];
  place_kinds: string[];
}

export function randomly(seed: number): () => number {
  let s = seed;
  return () => (s = (Math.imul(s, 1103515245) + 12345) >>> 0) / 4294967296;
}

/** Streets about a mile apart over `cols` x `rows` crossings from [-77.5, 38.75], some missing, of every level. */
export function madeNetwork(cols: number, rows: number, seed = 7): Plain {
  const random = randomly(seed);
  const whole = (n: number) => Math.floor(random() * n);
  const nodes: number[] = [];
  for (let y = 0; y < rows; y++) for (let x = 0; x < cols; x++) nodes.push(-77_500_000 + x * 18_000 + whole(6000), 38_750_000 + y * 14_000 + whole(5000));
  const edges: number[] = [];
  const shapes: (number[] | 0)[] = [];
  const metres = (a: number, b: number) => Math.round(Math.hypot((nodes[a * 2] - nodes[b * 2]) * 0.0866, (nodes[a * 2 + 1] - nodes[b * 2 + 1]) * 0.1112) * 11) / 10;
  const road = (a: number, b: number, name: number) => {
    edges.push(a, b, metres(a, b), 2 + whole(7), whole(8) ? 0 : 4, name);
    shapes.push(whole(2) ? [Math.round((nodes[a * 2] + nodes[b * 2]) / 2), Math.round((nodes[a * 2 + 1] + nodes[b * 2 + 1]) / 2)] : 0);
  };
  for (let y = 0; y < rows; y++) for (let x = 0; x < cols; x++) {
    const n = y * cols + x;
    if (x + 1 < cols && random() < 0.92) road(n, n + 1, y);
    if (y + 1 < rows && random() < 0.92) road(n + cols, n, rows + x);
  }
  const names = [...Array.from({ length: rows }, (_, i) => `Row ${i}`), ...Array.from({ length: cols }, (_, i) => `Col ${i}`)];
  const places: Plain["places"] = [["West Cafe", 1, -77_480_000, 38_760_000], ["East Cafe", 1, nodes[(cols - 1) * 2], nodes[1]]];
  return { v: 1, nodes, edges, shapes, names, places, place_kinds: ["town", "food"] };
}

const squareOf = (x: number, y: number) => `${Math.floor(x / 250_000)}_${Math.floor(y / 250_000)}`;

/** The network cut into squares, each road in that of its first node, the nodes two squares have listed first. */
export function cutSquares(g: Plain): Record<string, Plain & { border: number }> {
  const roads = new Map<string, number[]>();
  const nodeIn = new Map<number, Set<string>>();
  for (let e = 0; e < g.edges.length / FIELDS; e++) {
    const [a, b] = [g.edges[e * FIELDS], g.edges[e * FIELDS + 1]];
    const id = squareOf(g.nodes[a * 2], g.nodes[a * 2 + 1]);
    roads.set(id, [...(roads.get(id) ?? []), e]);
    for (const n of [a, b]) nodeIn.set(n, (nodeIn.get(n) ?? new Set()).add(id));
  }
  const out: Record<string, Plain & { border: number }> = {};
  for (const [id, list] of roads) {
    const used = [...new Set(list.flatMap((e) => [g.edges[e * FIELDS], g.edges[e * FIELDS + 1]]))];
    const border = used.filter((n) => nodeIn.get(n)!.size > 1);
    const order = [...border, ...used.filter((n) => nodeIn.get(n)!.size === 1)];
    const at = new Map(order.map((n, i) => [n, i]));
    const names = [...new Set(list.map((e) => g.edges[e * FIELDS + 5]))];
    out[id] = {
      v: 1,
      nodes: order.flatMap((n) => [g.nodes[n * 2], g.nodes[n * 2 + 1]]),
      edges: list.flatMap((e) => [at.get(g.edges[e * FIELDS])!, at.get(g.edges[e * FIELDS + 1])!, ...g.edges.slice(e * FIELDS + 2, e * FIELDS + 5), names.indexOf(g.edges[e * FIELDS + 5])]),
      shapes: list.map((e) => g.shapes[e]),
      names: names.map((n) => g.names[n]),
      places: g.places.filter((p) => squareOf(p[2], p[3]) === id),
      place_kinds: g.place_kinds,
      border: border.length,
    };
  }
  return out;
}

export type Files = Record<string, Uint8Array>;
export const filesOf = (squares: Record<string, unknown>): Files => Object.fromEntries(Object.entries(squares).map(([id, square]) => [id, new Uint8Array(gzipSync(JSON.stringify(square)))]));

export interface NamedMap {
  id: string;
  name: string;
  squares: string[];
  kind?: "area" | "corridor";
  replaces?: string[];
  far?: boolean;
}

/** GET /api/offline/packs over `files`; `bytes`: sizes to list in place of the made-up files' own. */
export function listing(files: Files, maps: NamedMap[], buildId = "20261225T000000Z", bytes: Record<string, number> = {}) {
  return {
    build_id: buildId,
    graph_v: 1,
    level_factor: [1, 1, 1, 1.1, 1.3, 1.8, 2.6, 4, 6, 8, 14],
    packs: [],
    squares_dir: `/offline-packs/packs-${buildId}/`,
    squares: Object.fromEntries(Object.entries(files).map(([id, file]) => [id, [bytes[id] ?? file.byteLength, SHA(file)]])),
    maps: maps.map((m) => ({ kind: "area", far: false, replaces: [], ...m })),
  };
}

export type Listing = ReturnType<typeof listing>;

/** A server with `now`'s list and files, both changeable; `asked` every square's id asked for. */
export function squareServer(now: { files: Files; list: unknown }) {
  const asked: string[] = [];
  const state = { ...now, asked, lists: 0, failing: null as ((id: string) => boolean) | null, atOnce: 0, most: 0 };
  const fetcher = (async (url: string) => {
    if (url.startsWith("/api/offline/packs")) {
      state.lists++;
      return Response.json(state.list);
    }
    // The docks and stops of a kept square (lib/offlinePlaces.ts): not a map file.
    if (url.startsWith("/api/offline/places")) return new Response("", { status: 404 });
    const id = /\/sq-(.+)\.json\.gz$/.exec(url)?.[1] ?? "";
    asked.push(id);
    state.most = Math.max(state.most, ++state.atOnce);
    await new Promise((done) => setTimeout(done, 1));
    state.atOnce--;
    if (state.failing?.(id)) throw new TypeError("Failed to fetch");
    return state.files[id] ? new Response(state.files[id] as Uint8Array<ArrayBuffer>) : new Response("", { status: 404 });
  }) as unknown as typeof fetch;
  return Object.assign(state, { fetcher });
}

/** The phone's database, `gets` the reads of it. */
export function memoryStore(): PackStore & { bytes: Map<string, ArrayBuffer>; gets: string[]; keys(): Promise<string[]> } {
  const bytes = new Map<string, ArrayBuffer>();
  const gets: string[] = [];
  return {
    bytes,
    gets,
    put: async (key, b) => void bytes.set(key, b),
    get: async (key) => (gets.push(key), bytes.get(key) ?? null),
    delete: async (key) => void bytes.delete(key),
    keys: async () => [...bytes.keys()],
  };
}
