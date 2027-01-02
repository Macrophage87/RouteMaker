// A layer's rows as the map moves, from the real squares: what a view can draw is what the whole file has there.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { cellsInView, type CellsSeen } from "./cellsInView.ts";
import { cellSite, viewMap } from "../testSupport/cellSite.ts";

type Row = { id: string; c?: string; l: number; r: number; line: Array<[number, number]> };
const file = (path: string) => JSON.parse(readFileSync(new URL(path, import.meta.url), "utf8"));
const settle = () => new Promise((resolve) => setTimeout(resolve, 20));

const DC: [number, number] = [-77.02, 38.9];
const PITTSBURGH: [number, number] = [-80, 40.44];
const RURAL: [number, number] = [-79.4, 38.45];
const DESKTOP: [number, number] = [1440, 900];

/** The file's order as the squares have it: those of one size to the meter by id (lib/mapCells.mjs). */
const inOrder = (rows: Row[], size: "l" | "r") => [...rows].sort((a, b) => b[size] - a[size] || (a.id < b.id ? -1 : 1));
/** Only the rows that can be in a view here (half of the widest is 1 degree): the whole files do not fit in the tests' memory. */
const near = (rows: Row[]) => rows.filter((r) => r.line.some(([x, y]) => [DC, PITTSBURGH, RURAL].some((at) => Math.abs(x - at[0]) < 1.1 && Math.abs(y - at[1]) < 1.1)));
const CLIMBS = inOrder(near(file("../climb-data/climbs.json").climbs), "r");
const INTERVALS = inOrder(near(file("../interval-data/intervals.json").intervals), "l");
/** The ids of the rows with a point in the view, in order. */
const inView = (rows: Row[], [w, s, e, n]: readonly number[]) => rows.filter((r) => r.line.some(([x, y]) => x >= w && x <= e && y >= s && y <= n)).map((r) => r.id);

test("cells in view: at every zoom the climbs and intervals in the view are the file's, in the file's order", async () => {
  const cases: Array<[string[], Row[]]> = [[["climbs"], CLIMBS.filter((c) => c.c !== "5")], [["climbs", "climbs-5"], CLIMBS], [["intervals"], INTERVALS]];
  for (const [layers, all] of cases) {
    const cells = cellSite(...layers).store();
    let some = 0;
    for (const at of [DC, PITTSBURGH, RURAL]) {
      for (const [zoom, size] of [[9, DESKTOP], [9, undefined], [10.4, undefined], [12, DESKTOP], [15, undefined]] as const) {
        const map = viewMap(at, zoom, size as [number, number] | undefined);
        const seen: CellsSeen[] = [];
        cellsInView(map, cells, layers, 9, (s) => seen.push(s));
        await settle();
        assert.equal(seen.at(-1)?.status, "ready");
        const expected = inView(all, map.bounds());
        some += expected.length;
        assert.deepEqual(inView(seen.at(-1)!.rows as Row[], map.bounds()), expected, `${layers} at ${at}, zoom ${zoom}`);
      }
    }
    assert.ok(some > 300);
  }
});

test("cells in view: a pan inside the squares asked for gives nothing new; past them, only the new ones are fetched", async () => {
  const { site, store } = cellSite("climbs");
  const map = viewMap(DC, 13);
  const seen: CellsSeen[] = [];
  const stop = cellsInView(map, store(), ["climbs"], 9, (s) => seen.push(s));
  await settle();
  assert.ok(site.asked.length >= 1 && site.asked.length <= 2, site.asked.join());
  map.move([-77.03, 38.91]);
  await settle();
  assert.equal(seen.length, 1);
  map.move(PITTSBURGH);
  await settle();
  assert.equal(seen.length, 2);
  assert.equal(new Set(site.asked).size, site.asked.length, "no square twice");
  map.move(DC, 6);
  await settle();
  assert.equal(seen.length, 2, "zoomed out past where it shows, what is held stays and nothing is fetched");
  stop();
  assert.equal(map.listeners.size, 0);
});

test("cells in view: opened zoomed out nothing is fetched, and nothing is said to be loading", async () => {
  const { site, store } = cellSite("climbs");
  const seen: CellsSeen[] = [];
  cellsInView(viewMap(DC, 7), store(), ["climbs"], 9, (s) => seen.push(s));
  await settle();
  assert.deepEqual([seen, site.asked], [[{ rows: [], status: "ready" }], []]);
});

test("cells in view: a square that fails is said, what is drawn stays, and it is tried again later", async (t) => {
  t.mock.timers.enable({ apis: ["Date"], now: 1_000_000 });
  const { site, store } = cellSite("climbs");
  const map = viewMap(DC, 13);
  const seen: CellsSeen[] = [];
  cellsInView(map, store(), ["climbs"], 9, (s) => seen.push(s));
  await settle();
  site.down = "cell-";
  map.move(PITTSBURGH);
  await settle();
  assert.equal(seen[1].status, "unavailable");
  assert.equal(seen[1].rows, seen[0].rows);
  map.move([-80.001, 40.44]);
  await settle();
  assert.equal(seen.length, 2, "not at every move");
  site.down = null;
  t.mock.timers.tick(30_000);
  map.move(PITTSBURGH);
  await settle();
  assert.equal(seen[2].status, "ready");
  assert.ok(seen[2].rows.length > 0);
});

test("cells in view: a layer with no rows anywhere is empty; a view with none of a layer's is not", async () => {
  const rows = (count: number) => ({ rows: async () => ({ rows: [], complete: true, count, all: false }) });
  for (const [count, status] of [[0, "empty"], [5, "ready"]] as const) {
    const seen: CellsSeen[] = [];
    cellsInView(viewMap(DC, 12), rows(count), ["x"], 9, (s) => seen.push(s));
    await settle();
    assert.equal(seen[0].status, status);
  }
});

test("cells in view: a square that failed is tried again when the browser is back online, with no move and no wait", async () => {
  const { site, store } = cellSite("climbs");
  const events = new EventTarget();
  site.down = "cell-";
  const seen: CellsSeen[] = [];
  const stop = cellsInView(viewMap(DC, 13), store(), ["climbs"], 9, (s) => seen.push(s), events);
  await settle();
  assert.equal(seen.at(-1)?.status, "unavailable");
  site.down = null;
  events.dispatchEvent(new Event("online"));
  await settle();
  assert.equal(seen.at(-1)?.status, "ready");
  assert.ok(seen.at(-1)!.rows.length > 0);
  const told = seen.length;
  events.dispatchEvent(new Event("online"));
  await settle();
  assert.equal(seen.length, told, "nothing failed: nothing is asked for");
  stop();
});
