import { test } from "node:test";
import assert from "node:assert/strict";
import { cellStore, RETRY_MS, type Box } from "./cellStore.ts";
import { haversineM, type LonLat } from "./geo.ts";
import { CELL_LAYERS, splitLayer } from "./mapCells.mjs";
import { cellSite } from "../testSupport/cellSite.ts";

const URL_ = "/assets/cells-1.json";
/** Zoom 9 squares: x 146 is 77.34 W to 76.64 W, y 195 is 38.82 N to 39.37 N. */
const DC: Box = [-77.1, 38.85, -77.0, 38.95];
const DC_AND_SOUTH: Box = [-77.1, 38.75, -77.0, 38.95];
const EMPTY: Box = [-60, 38.85, -59.9, 38.95];

const cell = (at: number[]) => ({ at: at.map(String), rows: at.map((n) => ({ n })) });
const SITE: Record<string, unknown> = {
  [URL_]: {
    zoom: 9,
    layers: {
      a: { count: 4, cells: { "146/195": "a-north.json", "146/196": "a-south.json" } },
      b: { count: 2, cells: { "146/195": "b-north.json" } },
    },
  },
  "/assets/a-north.json": cell([1, 5, 9]),
  "/assets/a-south.json": cell([0, 5]),
  "/assets/b-north.json": cell([2, 7]),
};

function site(limit?: number) {
  const asked: string[] = [];
  const down = new Set<string>();
  const slow = new Map<string, Promise<void>>();
  const get = async (url: string) => {
    asked.push(url);
    await slow.get(url);
    if (down.has(url)) throw new TypeError("Failed to fetch");
    return url in SITE ? Response.json(SITE[url]) : new Response("", { status: 404 });
  };
  return { asked, down, slow, store: cellStore(URL_, { fetch: get, limit, earlyMs: 5 }) };
}
const places = (rows: unknown[]) => rows.map((row) => (row as { n: number }).n);

test("map cells: a row in two squares comes once, and rows keep the file's order, across the layers cut from it", async () => {
  const { store } = site();
  const one = await store.rows(["a"], DC_AND_SOUTH);
  assert.deepEqual([places(one.rows), one.complete], [[0, 1, 5, 9], true]);
  assert.deepEqual(places((await store.rows(["a", "b"], DC_AND_SOUTH)).rows), [0, 1, 2, 5, 7, 9]);
});

test("map cells: the squares a real cut writes join back to the file's rows", async () => {
  const doc = [[-77.5, 39], [-76, 38.5], [-77, 38.9], [-77.05, 38.7]].map((from) => ({ line: [from, [-77, 38.8]] }));
  const { cells } = splitLayer({ name: "l", file: "", rows: (d: typeof doc) => d, geometry: (r: { line: number[][] }) => ({ type: "LineString", coordinates: r.line }), places: () => (r: unknown) => String(doc.indexOf(r as never)) } as never, doc as never);
  const files = Object.fromEntries([...cells.keys()].map((key) => [key, `${key.replace("/", "-")}.json`]));
  const store = cellStore(URL_, {
    fetch: async (url: string) => new Response(url === URL_ ? JSON.stringify({ zoom: 9, layers: { l: { count: 4, cells: files } } }) : cells.get(url.slice(8, -5).replace("-", "/"))),
  });
  assert.deepEqual((await store.rows(["l"], [-78, 38, -75, 40])).rows, doc);
});

test("map cells: a square not listed is empty and complete; one that failed is not, and is asked for again later", async (t) => {
  t.mock.timers.enable({ apis: ["Date"], now: 1_000_000 });
  const { store, asked, down } = site();
  assert.deepEqual(await store.rows(["a"], EMPTY), { rows: [], complete: true, count: 4, all: false });
  assert.deepEqual(asked, [URL_], "nothing fetched for it");
  down.add("/assets/a-south.json");
  for (let i = 0; i < 2; i++) {
    const got = await store.rows(["a"], DC_AND_SOUTH);
    assert.deepEqual([places(got.rows), got.complete], [[1, 5, 9], false]);
  }
  assert.equal(asked.filter((url) => url.endsWith("a-south.json")).length, 1, "not again at once");
  down.clear();
  t.mock.timers.tick(RETRY_MS);
  assert.equal((await store.rows(["a"], DC_AND_SOUTH)).complete, true);
});

test("map cells: a manifest that failed is not an empty map", async (t) => {
  t.mock.timers.enable({ apis: ["Date"], now: 1_000_000 });
  const { store, down } = site();
  down.add(URL_);
  assert.deepEqual(await store.rows(["a"], EMPTY), { rows: [], complete: false, count: 0, all: false });
  down.clear();
  t.mock.timers.tick(RETRY_MS);
  assert.equal((await store.rows(["a"], EMPTY)).complete, true);
});

test("map cells: requests at the same time share one fetch, and a kept square is not fetched again", async () => {
  const { store, asked } = site();
  await Promise.all([store.rows(["a"], DC), store.rows(["a"], DC_AND_SOUTH)]);
  await store.rows(["a"], DC);
  assert.deepEqual([...asked].sort(), ["/assets/a-north.json", "/assets/a-south.json", URL_]);
});

test("map cells: past the limit the least recently used square is let go, never one the answer needed", async () => {
  const { store, asked } = site(1);
  await store.rows(["a"], DC_AND_SOUTH);
  await store.rows(["a"], DC_AND_SOUTH);
  assert.equal(asked.length, 3, "both squares kept");
  await store.rows(["b"], DC);
  await store.rows(["a"], DC);
  assert.equal(asked.filter((url) => url.endsWith("a-north.json")).length, 2, "fetched again");
  assert.equal(asked.filter((url) => url === URL_).length, 1, "the manifest stays");
});

test("map cells: a slow square does not hold back the others", async () => {
  const { store, slow } = site();
  let arrive = () => {};
  slow.set("/assets/a-south.json", new Promise((resolve) => (arrive = resolve)));
  let answered = false;
  let all: Promise<{ rows: unknown[] }> | undefined;
  const early = await new Promise<unknown[]>((resolve) => {
    all = store.rows(["a"], DC_AND_SOUTH, resolve);
    void all.then(() => (answered = true));
  });
  assert.deepEqual([places(early), answered], [[1, 5, 9], false]);
  arrive();
  assert.deepEqual(places((await all!).rows), [0, 1, 5, 9]);
});

test("map cells: squares of two builds join: a row both have comes once, in the file's order, whichever place each gives it", async () => {
  const files: Record<string, unknown> = {
    [URL_]: { zoom: 9, layers: { a: { count: 3, cells: { "146/195": "a-new.json", "146/196": "a-old.json" } } } },
    "/assets/a-new.json": { at: ["1|w1", "3|r9"], rows: [{ n: "w1" }, { n: "r9" }] },
    "/assets/a-old.json": { at: ["2|r9", "4|w4"], rows: [{ n: "r9" }, { n: "w4" }] },
  };
  const { rows } = await cellStore(URL_, { fetch: async (url: string) => Response.json(files[url]) }).rows(["a"], DC_AND_SOUTH);
  assert.deepEqual(rows, [{ n: "w1" }, { n: "r9" }, { n: "w4" }]);
});

/** A map with closed sites in four squares and another layer's `a`, and what is asked of it. */
function keepSite() {
  const asked: string[] = [];
  const manifest = {
    zoom: 9,
    layers: { closed: { count: 1, cells: { "146/195": "c.json", "145/195": "west.json", "10/10": "far.json" } }, "closed-gated": { count: 1, cells: { "146/196": "g.json" } }, a: { count: 1, cells: { "146/195": "a.json" } } },
  };
  return { asked, store: cellStore(URL_, { fetch: async (url: string) => (asked.push(url.slice(8)), Response.json(manifest)) }) };
}

test("map cells: along a route, only its squares of the closed sites are fetched, once, and the manifest for the worker to keep", async () => {
  const { asked, store } = keepSite();
  const line: LonLat[] = [[-77.05, 38.9], [-77.05, 38.7]];
  await store.keep(line);
  await store.keep(line);
  assert.deepEqual(asked, ["cells-1.json", "cells-1.json", "c.json", "g.json"]);
  await store.keep(line, undefined, ["a"]);
  assert.deepEqual(asked.slice(4), ["a.json"], "and those of a layer the rider has on");
});

test("map cells: a square within a mile of the route is fetched though the route is not in it, and one further off is not", async () => {
  // The edge between squares 145 and 146 is 77.34375 W; a mile is 0.0186 degrees here.
  for (const [lon, near] of [[-77.33, true], [-77.3, false]] as const) {
    const { asked, store } = keepSite();
    await store.keep([[lon, 38.9], [lon, 38.95]]);
    assert.equal(asked.includes("west.json"), near, String(lon));
  }
});

test("map cells: for a downloaded area every square of the closed sites is fetched, and no other layer's", async () => {
  const { asked, store } = keepSite();
  await store.keep(null);
  assert.deepEqual(asked.slice(2).sort(), ["c.json", "far.json", "g.json", "west.json"]);
});

test("map cells: a square that just failed is asked for again at once when the rider asks", async () => {
  const { store, down } = site();
  down.add("/assets/a-south.json");
  assert.equal((await store.rows(["a"], DC_AND_SOUTH)).complete, false);
  down.clear();
  assert.equal((await store.rows(["a"], DC_AND_SOUTH)).complete, false);
  assert.equal((await store.rows(["a"], DC_AND_SOUTH, undefined, true)).complete, true);
});

type Food = { id: string; x: number; y: number };
const at = (f: Food): LonLat => [f.x, f.y];

test("map cells: the nearest found ring by ring are the whole file's nearest, in a city, in the country and off the map", async () => {
  const { site: food, store } = cellSite("food");
  const everything = (await store().rows(["food"], [-180, -80, 180, 80])).rows as Food[];
  assert.ok(everything.length > 20_000);
  for (const [name, from] of Object.entries<LonLat>({ DC: [-77.03, 38.9], "by a square's corner": [-77.3438, 38.823], "Monterey, Virginia": [-79.58, 38.41], ocean: [-73, 36.5] })) {
    const nearest = (rows: Food[]) => [...rows].sort((a, b) => haversineM(from, at(a)) - haversineM(from, at(b)) || (a.id < b.id ? -1 : 1));
    food.asked.length = 0;
    const got = await store().nearest(["food"], [from], (rows, m) => (rows as Food[]).filter((f) => haversineM(from, at(f)) <= m).length >= 12);
    assert.deepEqual(nearest(got.rows as Food[]).slice(0, 12), nearest(everything).slice(0, 12), name);
    if (name === "DC") assert.ok(food.asked.length <= 2, "one mile holds twelve");
  }
});

test("map cells: every place within a ring of a slanting line is in it", async () => {
  const { store } = cellSite("food");
  const cells = store();
  const everything = (await cells.rows(["food"], [-180, -80, 180, 80])).rows as Food[];
  const line: LonLat[] = [[-77.9, 38.2], [-76.4, 39.5]];
  const steps = Array.from({ length: 4000 }, (_, i): LonLat => [line[0][0] + (1.5 * i) / 3999, line[0][1] + (1.3 * i) / 3999]);
  for (const ring of [1, 3]) {
    let asked = 0;
    const got = await cells.nearest(["food"], line, () => ++asked === ring);
    const ids = new Set((got.rows as Food[]).map((f) => f.id));
    const box = got.m / 80_000;
    const near = everything.filter((f) => f.x > -77.9 - box && f.x < -76.4 + box && steps.some((p) => Math.abs(p[1] - f.y) < box && haversineM(p, at(f)) <= got.m));
    assert.ok(near.length > 100 && near.every((f) => ids.has(f.id)));
  }
});

test("map cells: a word nothing near matches looks at the whole map; a square that fails gives the last whole ring, never 'none'", async () => {
  const { site: food, store } = cellSite("food");
  const got = await store().nearest(["food"], [[-77.03, 38.9]], () => false);
  assert.deepEqual([got.all, got.m, got.rows.length === got.count], [true, Infinity, true]);
  const near = store();
  await near.nearest(["food"], [[-77.03, 38.9]], () => true);
  food.down = "cell-";
  const cut = await near.nearest(["food"], [[-77.03, 38.9]], () => false);
  assert.ok(!cut.complete && cut.m >= 1_609 && cut.rows.length > 0);
  const none = await store().nearest(["food"], [[-77.03, 38.9]], () => true);
  assert.deepEqual([none.complete, none.m, none.rows], [false, 0, []]);
});

test("map cells: on a first visit, what loaded before the service worker had the page is asked for once more, for it to keep", async () => {
  const worker = new EventTarget();
  const asked: string[] = [];
  const store = cellStore(URL_, {
    worker,
    fetch: async (url: string) => {
      asked.push(url);
      return Response.json(SITE[url]);
    },
  });
  await store.rows(["a"], DC);
  const first = [...asked];
  assert.deepEqual(first, [URL_, "/assets/a-north.json"]);
  worker.dispatchEvent(new Event("controllerchange"));
  assert.deepEqual(asked.slice(first.length).sort(), [...first].sort());
  worker.dispatchEvent(new Event("controllerchange"));
  assert.equal(asked.length, 2 * first.length, "an update later asks for nothing");
});

test("map cells: a climb or an interval measured anew comes once from an older build's square beside a new one", async () => {
  // Both cross from square 146/195 into 146/196; the older build's south square stands in for the new one's.
  const line = [[-77, 38.9], [-77, 38.7]];
  for (const [name, list, size] of [["climbs", "climbs", "r"], ["intervals", "intervals", "l"]] as const) {
    const layer = CELL_LAYERS.find((l) => l.name === name)!;
    const cut = (of: number) => splitLayer(layer, { version: 1, [list]: [{ id: "a", c: "1", [size]: of, line }, { id: "b", c: "1", [size]: 100, line }] } as never).cells;
    const [older, newer] = [cut(90), cut(120)];
    const cells = { "146/195": "north.json", "146/196": "south.json" };
    const text: Record<string, string> = {
      [URL_]: JSON.stringify({ zoom: 9, layers: { [name]: { count: 2, cells } } }),
      "/assets/north.json": newer.get("146/195")!,
      "/assets/south.json": older.get("146/196")!,
    };
    const got = await cellStore(URL_, { fetch: async (url: string) => new Response(text[url]) }).rows([name], DC_AND_SOUTH);
    assert.equal(got.complete, true);
    assert.deepEqual((got.rows as Array<{ id: string }>).map((r) => r.id).sort(), ["a", "b"], name);
  }
});

test("map cells: what was fetched to keep before a new service worker has the page is fetched again for it", async () => {
  const worker = new EventTarget();
  const asked: string[] = [];
  const manifest = { zoom: 9, layers: { closed: { count: 1, cells: { "146/195": "c.json" } } } };
  const store = cellStore(URL_, { worker, fetch: async (url: string) => (asked.push(url.slice(8)), Response.json(manifest)) });
  assert.equal(await store.keep(null), true);
  worker.dispatchEvent(new Event("controllerchange"));
  asked.length = 0;
  assert.equal(await store.keep(null), true);
  assert.deepEqual(asked, ["cells-1.json", "c.json"]);
});
