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

test("a walk along a line that crosses itself, its place on it jumping ahead, stays a walk", () => {
  const route = bikeshareRoute();
  // Out east, round a loop, and back over the first stretch 500 m along it.
  route.geometry = { type: "LineString", coordinates: [at(0), at(500), at(1000), at(1000, 300), at(500, 300), at(500), at(500, -600)] };
  const trip = rideTripOf(route, [at(0, -80), at(500, -600)])!;
  const model = rideModel(route);
  let state = tripRideStart(trip);
  for (let s = 0; s < 240; s += 1) {
    const east = 380 + s * 1.4;
    state = tripStep(model, trip, state, { point: east <= 500 ? at(east) : at(500, -(east - 500)), accuracyM: 6, at: s * 1000 } as RideFix, "full").state;
    assert.ok(state.walking, `ended after ${s} s`);
  }
});

test("at the dock, no bike yet: to take one is said, and no turn of the ride till the rider leaves it", () => {
  const route = bikeshareRoute();
  const [first] = route.description!;
  route.description = [{ ...first, to_m: 40 }, { ...first, from_m: 40, street: "B Street", turn: "left", text: "B Street" }] as typeof route.description;
  const trip = rideTripOf(route, [at(0, -80), at(2000, -300)])!;
  const model = rideModel(route);
  let state = tripRideStart(trip);
  const said: string[] = [];
  const go = (point: LonLat, s: number) => {
    const out = tripStep(model, trip, state, { point, accuracyM: 6, speedMs: null, headingDeg: null, at: s * 1000 }, "full");
    state = out.state;
    said.push(...out.notes, ...out.events.map((e) => e.spoken));
  };
  for (let s = 0; s <= 60; s += 1) go(at(0, -80 + Math.min(80, s * 1.4)), s);
  for (let s = 61; s <= 120; s += 1) go(at((s % 3) * 2), s);
  assert.ok(state.atDock);
  assert.match(said.at(-1)!, /[Tt]ake a/, said.join(" | "));
  for (let s = 121; s <= 130; s += 1) go(at((s - 120) * 4), s);
  assert.match(said.at(-1)!, /B Street/, said.join(" | "));
});
