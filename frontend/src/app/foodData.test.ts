// Find food from the map's squares: the lists are what the whole file would give, in a city, in the country and along a
// route, and what is not known is not said.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { findFood, foodNear, foodWithin } from "./foodData.ts";
import { parseFood, searchFood, type FoodSearch } from "../lib/food.ts";
import { haversineM, type LonLat } from "../lib/geo.ts";
import { NEAREST_CANDIDATES } from "../lib/nearest.ts";
import type { CellStore } from "../lib/cellStore.ts";
import { cellSite } from "../testSupport/cellSite.ts";

const all = parseFood(JSON.parse(readFileSync(new URL("../amenity-data/food.json", import.meta.url), "utf8")).points);
const DC: LonLat = [-77.03, 38.9];
const MONTEREY: LonLat = [-79.58, 38.41];
const STAUNTON: LonLat = [-79.07, 38.15];
/** The page's one store, as the app loads it. */
const page = async (store: () => CellStore) => {
  const one = store();
  return async () => one;
};
const near = (query: string, centre: LonLat, more: Partial<FoodSearch> = {}): FoodSearch => ({ query, scope: "near", bounds: null, centre, route: null, ...more });

test("food: the first results are the whole file's, whatever the word and wherever the rider", async () => {
  const { store } = cellSite("food");
  const cells = await page(store);
  const route = { line: [[-79.6, 38.2], [-79.3, 38.45], [-78.9, 38.45]] as LonLat[], speedMps: 5 };
  for (const search of [
    ...["", "pizza", "crab", "farm stand", "ethiopian", "no such food"].flatMap((q) => [near(q, DC), near(q, MONTEREY)]),
    near("", MONTEREY, { route }),
    near("pizza", DC, { route }),
    near("coffee", MONTEREY, { route, fromRider: true }),
  ]) {
    const whole = searchFood(all, search);
    const found = (await findFood(search, 20, cells))!;
    const name = `"${search.query}" at ${search.centre}${search.route ? " on a route" : ""}`;
    assert.ok(found.results.length >= Math.min(20, whole.length), name);
    assert.deepEqual(found.results, whole.slice(0, found.results.length), name);
    // A count is the true one, or none.
    if (found.total !== null) assert.equal(found.total, whole.length, name);
    if (search.query === "") assert.equal(found.total, all.length, name);
    assert.equal(found.empty, false);
  }
});

test("food: pizza in the city looks near by and says no count; a word with no match looks everywhere before it says none", async () => {
  const { site, store } = cellSite("food");
  assert.equal((await findFood(near("pizza", DC), 20, await page(store)))!.total, null);
  assert.ok(site.asked.length <= 4, site.asked.join());
  assert.deepEqual(await findFood(near("no such food", DC), 20, await page(store)), { results: [], total: 0, empty: false });
});

test("food: in the map's view, every match and their count", async () => {
  const { store } = cellSite("food");
  const search = near("pizza", DC, { scope: "view", bounds: [-77.1, 38.85, -76.95, 38.95] });
  const whole = searchFood(all, search);
  assert.ok(whole.length > 20);
  assert.deepEqual(await findFood(search, 20, await page(store)), { results: whole, total: whole.length, empty: false });
});

test("food: with no signal, what was looked at before still lists; the rest is unavailable, never 'none'", async () => {
  const { site, store } = cellSite("food");
  const cells = await page(store);
  await findFood(near("", DC), 20, cells);
  site.down = "cell-";
  assert.deepEqual((await findFood(near("", DC), 20, cells))!.results.length >= 20, true);
  const rare = (await findFood(near("ethiopian", DC), 500, cells))!;
  assert.equal(rare.total, null);
  assert.deepEqual(rare.results, searchFood(all, near("ethiopian", DC)).slice(0, rare.results.length));
  assert.equal(await findFood(near("", STAUNTON), 20, cells), null);
  assert.equal(await findFood(near("", STAUNTON, { scope: "view", bounds: [-79.1, 38.1, -79, 38.2] }), 20, cells), null);
  assert.equal(await foodNear(STAUNTON, "pizza", cells), null);
  assert.equal(await foodWithin(STAUNTON, 1609, cells), null);
});

test("food: Detour's and the search box's nearest, and a spot's within a mile, are the whole file's", async () => {
  const { store } = cellSite("food");
  const cells = await page(store);
  const m = (p: { lon: number; lat: number }, from: LonLat) => haversineM(from, [p.lon, p.lat]);
  for (const from of [DC, MONTEREY]) {
    for (const query of ["", "tacos"]) {
      const whole = searchFood(all, near(query, from)).map((r) => r.place).sort((a, b) => m(a, from) - m(b, from)).slice(0, NEAREST_CANDIDATES);
      const got = (await foodNear(from, query, cells))!.sort((a, b) => m(a, from) - m(b, from)).slice(0, NEAREST_CANDIDATES);
      assert.deepEqual(got.map((p) => m(p, from)), whole.map((p) => m(p, from)));
    }
    const mile = (list: typeof all) => list.filter((p) => m(p, from) <= 1609).map((p) => p.id);
    assert.deepEqual(mile((await foodWithin(from, 1609, cells))!), mile(all));
  }
});
