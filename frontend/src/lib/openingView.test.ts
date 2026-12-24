import { afterEach, test } from "node:test";
import assert from "node:assert/strict";
import { AREAS_KEY, keepAreas, readLastSpot, restoreAreas, roundSpot, writeLastSpot } from "./openingView.ts";
import { LAST_SPOT_KEY } from "./lastSpot.ts";
import { COVERAGE_BBOX, SOUTHWEST_FLORIDA_BBOX, insideCoverage, setCoverageAreas, type LonLat } from "./geo.ts";

// The built-in areas back after each test, a failed one too.
afterEach(() => setCoverageAreas([COVERAGE_BBOX, SOUTHWEST_FLORIDA_BBOX]));

function memoryStore(): { getItem(k: string): string | null; setItem(k: string, v: string): void; data: Map<string, string> } {
  const data = new Map<string, string>();
  return { data, getItem: (k) => data.get(k) ?? null, setItem: (k, v) => void data.set(k, v) };
}

const PITTSBURGH: LonLat = [-79.99581, 40.44062];
const BALTIMORE: LonLat = [-76.61219, 39.29038];
const pittsburghBox: [number, number, number, number] = [-80.3, 39.5, -77.9, 40.7];

test("the last spot is kept to about 1 km and read back", () => {
  setCoverageAreas([COVERAGE_BBOX]);
  const store = memoryStore();
  writeLastSpot(BALTIMORE, store);
  assert.equal(store.data.get(LAST_SPOT_KEY), "-76.61,39.29");
  assert.deepEqual(readLastSpot(store), [-76.61, 39.29]);
  assert.deepEqual(roundSpot(BALTIMORE), [-76.61, 39.29]);
});

test("a spot off the map is neither kept nor opened at", () => {
  setCoverageAreas([COVERAGE_BBOX]);
  const store = memoryStore();
  writeLastSpot([-0.12, 51.5], store);
  assert.equal(store.data.has(LAST_SPOT_KEY), false);
  store.setItem(LAST_SPOT_KEY, "-0.12,51.5");
  assert.equal(readLastSpot(store), null);
  store.setItem(LAST_SPOT_KEY, "junk");
  assert.equal(readLastSpot(store), null);
  assert.equal(readLastSpot(null), null);
});

test("the areas kept last visit put a spot beyond DC-Baltimore on the map before the API answers", () => {
  const store = memoryStore();
  setCoverageAreas([COVERAGE_BBOX, pittsburghBox]);
  writeLastSpot(PITTSBURGH, store);
  const [w, s, e, n] = pittsburghBox;
  keepAreas([[[w, s], [e, s], [e, n], [w, n], [w, s]]], store);
  assert.ok(store.data.has(AREAS_KEY));
  // A new visit: only the built-in area until the API answers.
  setCoverageAreas([COVERAGE_BBOX]);
  assert.equal(insideCoverage(PITTSBURGH), false);
  restoreAreas(store);
  assert.equal(insideCoverage(PITTSBURGH), true);
  assert.deepEqual(readLastSpot(store), [-80, 40.44]);
});

test("kept areas come before the built-in ones, so an area the cache lacks keeps its points", () => {
  setCoverageAreas([COVERAGE_BBOX, SOUTHWEST_FLORIDA_BBOX]);
  const store = memoryStore();
  const [w, s, e, n] = pittsburghBox;
  keepAreas([[[w, s], [e, s], [e, n], [w, n], [w, s]]], store);
  restoreAreas(store);
  assert.equal(insideCoverage(PITTSBURGH), true);
  assert.equal(insideCoverage([-81.8, 26.13]), true);
  assert.equal(insideCoverage(BALTIMORE), true);
});

test("a spot that rounds to just outside an area is not kept", () => {
  setCoverageAreas([[-76.996, 38.9, -76.9, 39]]);
  const store = memoryStore();
  assert.equal(insideCoverage([-76.9955, 38.95]), true);
  writeLastSpot([-76.9955, 38.95], store);
  assert.equal(store.data.has(LAST_SPOT_KEY), false);
});

test("unreadable kept areas leave the built-in ones", () => {
  setCoverageAreas([COVERAGE_BBOX]);
  const store = memoryStore();
  store.setItem(AREAS_KEY, "{not json");
  restoreAreas(store);
  store.setItem(AREAS_KEY, JSON.stringify([[[1, 2]]]));
  restoreAreas(store);
  store.setItem(AREAS_KEY, "[]");
  restoreAreas(store);
  assert.equal(insideCoverage(BALTIMORE), true);
  assert.equal(insideCoverage(PITTSBURGH), false);
});
