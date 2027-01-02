// The rider's own riding speed (the owner, 2026-10-27: "Some people who ride much faster than the defaults
// would like to be able to override the speed as an advanced feature"): kept, sent, synced, never linked.
import { test } from "node:test";
import assert from "node:assert/strict";
import { SPEEDS_STORAGE_KEY, SPEED_MAX_MPH, SPEED_MIN_MPH, SPEED_OWN, SPEED_STORAGE_KEY, keepSpeed, ownSpeedMph, readSpeeds, speedFor, speedKmh, speedOf, speedSliderView, takesRiderSpeed, withSpeed } from "./ridingSpeed.ts";
import { dialFields, type Dials } from "./dials.ts";
import { applyToDevice, deviceSettings, parseSettings, planSetting, signInLate } from "./accountSettings.ts";

function memory(): { getItem(k: string): string | null; setItem(k: string, v: string): void; removeItem(k: string): void; data: Map<string, string> } {
  const data = new Map<string, string>();
  return { data, getItem: (k) => data.get(k) ?? null, setItem: (k, v) => void data.set(k, v), removeItem: (k) => void data.delete(k) };
}

const DIALS: Dials = { stress: 70, hills: 0, when: null, carrying: null, assist: false };

test("only whole mph in the picker's range is a speed", () => {
  assert.equal(speedOf(18), 18);
  assert.equal(speedOf("18"), 18);
  for (const bad of [SPEED_MIN_MPH - 1, SPEED_MAX_MPH + 1, 18.5, "", "fast", null, undefined, true]) assert.equal(speedOf(bad), null);
});

test("each ride type keeps its own; one set back to its own says so", () => {
  const store = memory();
  keepSpeed(readSpeeds(store), "road-bike", 20, store);
  assert.equal(speedFor(readSpeeds(store), "road-bike"), 20);
  assert.equal(speedFor(readSpeeds(store), "cargo"), null);
  keepSpeed(readSpeeds(store), "cargo", 8, store);
  keepSpeed(readSpeeds(store), "road-bike", null, store);
  assert.deepEqual(readSpeeds(store), { all: null, by: { "road-bike": null, cargo: 8 } });
});

test("Own E-bike + transit keeps its own, and a second tab's change is not lost", () => {
  const store = memory();
  const tab = readSpeeds(store);
  keepSpeed(readSpeeds(store), "bike-transit:ebike", 15, store);
  keepSpeed(tab, "cargo", 8, store);
  assert.deepEqual(readSpeeds(store).by, { "bike-transit:ebike": 15, cargo: 8 });
  assert.equal(speedFor(readSpeeds(store), "bike-transit"), null);
});

test("the one speed kept before holds on every ride type until that one is set", () => {
  const store = memory();
  store.setItem(SPEED_STORAGE_KEY, "18");
  assert.equal(speedFor(readSpeeds(store), "default"), 18);
  keepSpeed(readSpeeds(store), "cargo", null, store);
  assert.equal(speedFor(readSpeeds(store), "cargo"), null);
  assert.equal(speedFor(readSpeeds(store), "road-bike"), 18);
  store.setItem(SPEED_STORAGE_KEY, SPEED_OWN);
  assert.equal(speedFor(readSpeeds(store), "road-bike"), null);
});

test("a kept value that is not a speed is left out", () => {
  const store = memory();
  for (const bad of ["{", "[20]", "null", '{"cargo":99,"Road Bike":12,"tandem":"fast"}']) {
    store.setItem(SPEEDS_STORAGE_KEY, bad);
    assert.deepEqual(readSpeeds(store), { all: null, by: {} }, bad);
  }
});

test("the request carries it in km/h; the ride type's own sends nothing", () => {
  assert.equal(dialFields(withSpeed(DIALS, 20)).cycling_speed_kmh, speedKmh(20));
  assert.equal(speedKmh(20), 32.2);
  assert.equal("cycling_speed_kmh" in dialFields(withSpeed({ ...DIALS, ridingSpeedKmh: 30 }, null)), false);
});

test("never in the plan setting (nor so a link)", () => {
  assert.doesNotMatch(planSetting("default", withSpeed(DIALS, 20)), /32|speed/i);
});

test("the slider says the speed in force and names the ride type's own", () => {
  const own = ownSpeedMph("road-bike", false);
  assert.equal(speedSliderView(null, own).words, "16 mph (26 km/h)");
  assert.equal(speedSliderView(20, own).words, "20 mph (32 km/h)");
  assert.deepEqual(speedSliderView(20, own).ends, ["6 mph", "Ride type's: 16 mph", "30 mph"]);
  assert.deepEqual(speedSliderView(20, own, 18).ends[1], "Default: 18 mph");
});

test("electric assist moves the ride type's own speed", () => {
  assert.deepEqual([ownSpeedMph("cargo", false), ownSpeedMph("cargo", true), ownSpeedMph("default", true)], [9, 11, 11]);
});

test("signed in they sync, a set-back included", () => {
  const phone = memory();
  phone.setItem(SPEED_STORAGE_KEY, "18");
  keepSpeed(keepSpeed(readSpeeds(phone), "road-bike", 22, phone), "cargo", null, phone);
  const doc = parseSettings(JSON.parse(JSON.stringify(deviceSettings(null, phone, undefined))));
  assert.deepEqual([doc?.speed, doc?.speeds], [18, { "road-bike": 22, cargo: null }]);
  const laptop = memory();
  applyToDevice(doc!, laptop);
  assert.deepEqual(readSpeeds(laptop), readSpeeds(phone));
  applyToDevice({ v: 1, speed: null }, laptop);
  assert.equal(readSpeeds(laptop).all, null);
  assert.equal(parseSettings({ v: 1, speed: 99 })?.speed, undefined);
});

test("an account read late keeps the ride type set here and another device's others", () => {
  const late = signInLate({ v: 1, speeds: { cargo: 8, tandem: 15 } }, { v: 1, speeds: { cargo: 8, "road-bike": 20 } }, { v: 1, speeds: { cargo: 8 } });
  assert.deepEqual(late.doc.speeds, { cargo: 8, tandem: 15, "road-bike": 20 });
  const none = signInLate({ v: 1, topo: true }, { v: 1, speeds: { cargo: 8, "road-bike": 20 } }, { v: 1, speeds: { cargo: 8 } });
  assert.deepEqual(none.doc.speeds, { cargo: 8, "road-bike": 20 }, "an account with none takes all of them");
});

test("offered on own-bike ride types only", () => {
  assert.equal(takesRiderSpeed("default"), true);
  assert.equal(takesRiderSpeed("bike-transit"), true);
  for (const preset of ["mass-ride", "bikeshare", "rebalance", "bikeshare-transit"] as const) assert.equal(takesRiderSpeed(preset), false);
});

// The picker's place under Hills is rendered in languageScope.test.tsx.
