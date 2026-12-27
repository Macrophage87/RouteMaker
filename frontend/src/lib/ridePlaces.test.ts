// Which ride types make sense where (the owner, 2026-12-23: "Hide options that wouldn't make sense like bikeshare where
// there isn't one"), from GET /api/coverage's `properties.ride_types` (core/ride_places.py), read on the device.
import { test } from "node:test";
import assert from "node:assert/strict";
import { makesSense, offered, parseRidePlaces, whatIsAt } from "./ridePlaces.ts";
import { PRESETS } from "./presets.ts";

// One box, and squares of 0.02 degrees: rail in row 1945 from x -3853, twelve of them; buses in two runs of row 1332; on foot, the first two of rail's.
const PLACES = parseRidePlaces({
  map_data: "2026-12-18",
  ride_types: { bikeshare: [[-77.4, 38.7, -76.8, 39.2]], transit: { step: 0.02, rail: { "1945": [-3853, 12] }, bus: { "1332": [-4100, 2, -4094, 3] }, walk: { "1945": [-3853, 2] } } },
});
const ALL = { bikeshare: true, rebalance: true, rail: true, bus: true, walkTransit: true };

test("a place is in the box or not, and in a run of squares or between two", () => {
  assert.deepEqual(whatIsAt(PLACES, [-77.03, 38.91]), { bikeshare: true, rebalance: true, rail: true, bus: false, walkTransit: true });
  assert.deepEqual(whatIsAt(PLACES, [-77.0, 38.89]), { bikeshare: true, rebalance: true, rail: false, bus: false, walkTransit: false }, "the row under");
  assert.deepEqual(whatIsAt(PLACES, [-81.87, 26.65]), { bikeshare: false, rebalance: false, rail: false, bus: true, walkTransit: false });
  assert.deepEqual(whatIsAt(PLACES, [-81.93, 26.65]), { bikeshare: false, rebalance: false, rail: false, bus: false, walkTransit: false }, "between the runs");
});

test("what is not known hides nothing: nothing served, half of it, nonsense, or no place to judge by", () => {
  for (const raw of [null, undefined, {}, { ride_types: null }, { ride_types: { bikeshare: "x", transit: { step: 0, rail: {}, bus: {}, walk: {} } } }, { ride_types: { transit: { step: 0.02, rail: 3 } } }]) {
    assert.deepEqual(whatIsAt(parseRidePlaces(raw), [-81.87, 26.65]), ALL, JSON.stringify(raw));
  }
  assert.deepEqual(whatIsAt(null, [-81.87, 26.65]), ALL);
  assert.deepEqual(whatIsAt(PLACES, null), ALL);
  assert.deepEqual(whatIsAt(parseRidePlaces({ ride_types: { bikeshare: [] } }), [-77.03, 38.91]), { bikeshare: false, rebalance: false, rail: true, bus: true, walkTransit: true }, "each part on its own");
});

test("bikeshare rides and Rebalance need bikeshare, transit rides a stop in reach by bike or on foot, and every other type nothing", () => {
  const without = (here: typeof ALL) => PRESETS.map((p) => p.id).filter((id) => !makesSense(id, here));
  assert.deepEqual(without(ALL), []);
  assert.deepEqual(without({ bikeshare: false, rebalance: false, rail: true, bus: true, walkTransit: true }), ["bikeshare", "bikeshare-transit", "rebalance"]);
  assert.deepEqual(without({ bikeshare: true, rebalance: true, rail: true, bus: false, walkTransit: false }), ["walk-transit"]);
  assert.deepEqual(without({ bikeshare: true, rebalance: true, rail: false, bus: false, walkTransit: false }), ["bike-transit", "bikeshare-transit", "walk-transit"]);
  assert.deepEqual(offered(["default", "bikeshare", "rebalance"], { bikeshare: false, rebalance: false, rail: true, bus: true, walkTransit: true }, "bikeshare"), ["default", "bikeshare"], "the one in use stays");
});

test("a system with no counts has Bikeshare and no Rebalance Ride", () => {
  const places = parseRidePlaces({ ride_types: { bikeshare: [[-77.6, 38.6, -76.6, 39.3], [-77.65, 37.4, -77.25, 37.7]], rebalance: [[-77.6, 38.6, -76.6, 39.3]] } });
  const richmond = whatIsAt(places, [-77.44, 37.54]);
  assert.deepEqual(offered(["bikeshare", "rebalance"], richmond), ["bikeshare"]);
  assert.deepEqual(offered(["bikeshare", "rebalance"], whatIsAt(places, [-77.03, 38.91])), ["bikeshare", "rebalance"]);
});
