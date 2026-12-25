// The walk to a share bike's dock, fix by fix (tripRide.ts).
import { test } from "node:test";
import assert from "node:assert/strict";
import { at, bikeshareRoute } from "../testSupport/shareRide.ts";
import type { LonLat } from "./geo.ts";
import { rideModel, type RideFix } from "./navigate.ts";
import { rideTripOf } from "./rideTrip.ts";
import { tripRideStart, tripStep } from "./tripRide.ts";

test("a walk back to a dock, beside the line the ride will take, stays a walk until the dock", () => {
  const route = bikeshareRoute();
  // The rider is 400 m along the line; the dock is at its start, behind them.
  route.bikeshare!.walk_start = { ...route.bikeshare!.walk_start!, geometry: { type: "LineString", coordinates: [at(400, -10), at(0)] }, distance_m: 400, duration_s: 300 };
  const points: LonLat[] = [at(400, -10), at(2000, -300)];
  const trip = rideTripOf(route, points)!;
  assert.ok(trip.shareDocks);
  const model = rideModel(route);
  let state = tripRideStart(trip);
  const fix = (east: number, s: number): RideFix => ({ point: at(east, -5), accuracyM: 6, at: s * 1000 }) as RideFix;
  let s = 0;
  for (let east = 400; east > 40; east -= 1.4, s += 1) {
    state = tripStep(model, trip, state, fix(east, s), "full").state;
    assert.ok(state.walking, `the walk ended ${Math.round(east)} m from the dock`);
  }
  for (let i = 0; i < 40 && !state.atDock; i += 1, s += 1) state = tripStep(model, trip, state, fix(Math.max(0, 40 - i * 1.4), s), "full").state;
  assert.ok(state.atDock, "and the dock is reached");
});

test("a bike taken elsewhere, ridden along the line, still ends the walk", () => {
  const route = bikeshareRoute();
  const trip = rideTripOf(route, [at(0, -80), at(2000, -300)])!;
  const model = rideModel(route);
  let state = tripRideStart(trip);
  for (let s = 0; s < 30; s += 1) state = tripStep(model, trip, state, { point: at(300 + s * 4.5), accuracyM: 6, at: s * 1000 } as RideFix, "full").state;
  assert.ok(!state.walking);
});

test("a slow rider who skipped the dock (6.3 mph, under a riding pace) ends the walk within half a minute", () => {
  const route = bikeshareRoute();
  const trip = rideTripOf(route, [at(0, -80), at(2000, -300)])!;
  const model = rideModel(route);
  let state = tripRideStart(trip);
  let s = 0;
  for (; s < 60 && state.walking; s += 1) state = tripStep(model, trip, state, { point: at(300 + s * 2.8), accuracyM: 6, at: s * 1000 } as RideFix, "full").state;
  assert.ok(!state.walking && s <= 30, `${s} s`);
});

test("walking on along the line past the dock, not riding, stays a walk", () => {
  const route = bikeshareRoute();
  const trip = rideTripOf(route, [at(0, -80), at(2000, -300)])!;
  const model = rideModel(route);
  let state = tripRideStart(trip);
  for (let s = 0; s < 120; s += 1) state = tripStep(model, trip, state, { point: at(300 + s * 1.4), accuracyM: 6, at: s * 1000 } as RideFix, "full").state;
  assert.ok(state.walking);
});
