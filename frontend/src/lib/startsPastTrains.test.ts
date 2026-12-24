import { test } from "node:test";
import assert from "node:assert/strict";
import type { LonLat } from "./geo.ts";
import type { RideTrip } from "./rideTrip.ts";
import { startsPastTrains } from "./stationQuiet.ts";

const at = (m: number): LonLat => [-77, 38.9 + m / 111_195];
const rest = (alight: LonLat, metres: number | null = 1000) => ({ alight, metres }) as RideTrip["rest"];
const parts = (from: number, to: number) => ({ parts: [{ kind: "transit", leg: { stops: [{ point: at(from) }, { point: at(to) }] } }] }) as unknown as RideTrip["approach"];

test("ride, train, ride: the last station only, and not where the trip begins or another train is to come", () => {
  const trip = { rest: rest(at(9000)), approach: null };
  assert.equal(startsPastTrains(trip, at(0), at(9200)), "rest");
  assert.equal(startsPastTrains(trip, at(0), at(9300)), null);
  assert.equal(startsPastTrains(trip, at(0), at(100)), null);
  assert.equal(startsPastTrains(trip, at(8900), at(9000)), null, "a round trip's own start");
  assert.equal(startsPastTrains({ ...trip, rest: rest(at(9000), null) }, at(0), at(9000)), null);
  assert.equal(startsPastTrains(null, at(0), at(0)), null);
});

test("train, then the ride: that ride begins; on a share bike, the walk to its dock first", () => {
  const trip = { rest: null, approach: parts(0, 9000) };
  assert.equal(startsPastTrains(trip, at(9050), at(9200)), "line");
  assert.equal(startsPastTrains(trip, at(9050), at(50)), null);
  assert.equal(startsPastTrains({ ...trip, shareBike: true }, at(9050), at(9200)), null);
});
