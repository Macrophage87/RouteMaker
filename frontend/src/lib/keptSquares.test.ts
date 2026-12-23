// What was kept for no signal before the app had squares gets them once, when a worker that keeps them has the page.
import { test } from "node:test";
import assert from "node:assert/strict";
import { cellSite } from "../testSupport/cellSite.ts";
import { CELL_CACHE as WORKERS } from "../sw/swCore.mjs";
import { CELL_CACHE, keepSquaresOnce } from "./keptSquares.ts";
import { keptRoutesSquares, setKeptDeps, type KeptStore } from "./offlineKeep.ts";

const stores = new Map<string, Map<string, Response>>();
const open = (name: string) => stores.get(name) ?? stores.set(name, new Map()).get(name)!;
Object.defineProperty(globalThis, "caches", {
  configurable: true,
  value: {
    has: async (name: string) => stores.has(name),
    open: async (name: string) => ({ match: async (key: string) => open(name).get(key), put: async (key: string, value: Response) => void open(name).set(key, value) }),
  },
});
const worker = Object.assign(new EventTarget(), { controller: {} as object | null });
Object.defineProperty(globalThis, "navigator", { configurable: true, value: { serviceWorker: worker } });

test("the squares' cache is the service worker's", () => assert.equal(CELL_CACHE, WORKERS));

test("a route kept before the update gets its squares once the new worker is there: again after a failure, then never", async (t) => {
  const { site } = cellSite("closed", "closed-gated", "food");
  t.mock.method(globalThis, "fetch", site.fetch);
  let areas = 0;
  let read = 0;
  const routes = [{ answer: { geometry: { coordinates: [[-77.03, 38.9], [-77.03, 38.901]] } } }, { answer: null }];
  setKeptDeps({ store: { anyKept: () => true, listKeptOrThrow: async () => (read++, routes) } as unknown as KeptStore });
  const run = () => keepSquaresOnce([async () => ++areas > 0, keptRoutesSquares]);
  await run();
  assert.deepEqual([areas, site.asked], [0, []], "the old worker still has the page: it would not keep them");

  stores.set(CELL_CACHE, new Map());
  site.down = "cell-food-";
  await run();
  assert.deepEqual(site.asked.map((name) => name.replace(/-\d+-\d+-\w+\.json$/, "")), ["cell-closed", "cell-closed-gated"]);
  site.down = null;
  await run();
  assert.match(site.asked[2], /^cell-food-/);
  assert.equal(site.asked.length, 3, "only the one that failed");
  await run();
  assert.deepEqual([areas, read], [2, 2], "done once");
});
