import { test } from "node:test";
import assert from "node:assert/strict";
import { GOAL, HOME, PENN, trainRoute } from "../testSupport/trainRide.tsx";
import { CARRY_ON_MS, leftCarriesOn, trainArrivesAt } from "./carryOn.ts";
import type { LonLat } from "./geo.ts";
import { onBoardStart } from "./onBoardStep.ts";
import type { OnwardState } from "./onward.ts";
import { arrivalLongPast } from "./stationQuiet.ts";
import type { LeftRide } from "./rideResume.ts";
import { rideLegOf } from "./rideTrip.ts";

const T0 = 1_000_000_000;
const left = (over: Partial<LeftRide>, mode: "rail" | "bus" | "ferry" = "rail") => ({ route: trainRoute(mode), points: [HOME, GOAL], loop: false, wholeTrip: true, ...over }) as unknown as LeftRide;
/** Boarded at T0: at Penn 500 s on. */
const aboard: OnwardState = { index: 0, since: T0 - 60_000, walk: null, board: { ...onBoardStart(T0 - 60_000), boardedAt: T0 } };
const DUE = T0 + 500_000;

test("a ride left on the train carries on to an hour past its planned arrival; before the station, on a bus or later, it asks", () => {
  assert.equal(leftCarriesOn(left({ past: aboard }), [], T0 + 1000), true);
  assert.equal(leftCarriesOn(left({ past: aboard }), [], DUE + CARRY_ON_MS), true);
  assert.equal(leftCarriesOn(left({ past: aboard }), [], DUE + CARRY_ON_MS + 1), false);
  assert.equal(leftCarriesOn(left({}), [], T0), false, "still riding to the station");
  assert.equal(leftCarriesOn(left({ past: aboard }, "bus"), [], T0), false);
  assert.equal(leftCarriesOn(left({ past: aboard }, "ferry"), [], T0), false);
});

test("not over a link to somewhere else", () => {
  assert.equal(leftCarriesOn(left({ past: aboard }), [HOME, GOAL], T0), true);
  assert.equal(leftCarriesOn(left({ past: aboard }), [HOME, PENN], T0), false);
});

test("the ride after the train carries on from its station; a plain ride asks", () => {
  const plain = { wholeTrip: undefined, points: [PENN, GOAL] as LonLat[] };
  assert.equal(leftCarriesOn(left({ ...plain, station: { point: PENN, at: T0 } }), [], T0 + CARRY_ON_MS), true);
  assert.equal(leftCarriesOn(left(plain), [], T0), false);
});

test("the planned arrival, waited for with the plan's wait, and long past only well after it", () => {
  const parts = rideLegOf(trainRoute(), [HOME, GOAL], false).trip!.onward!;
  assert.equal(trainArrivesAt(parts, { ...aboard, since: T0, board: onBoardStart(T0) }), T0 + 60_000 + 500_000);
  assert.equal(trainArrivesAt(parts, aboard), DUE);
  assert.equal(trainArrivesAt(parts, null), null);
  assert.equal(arrivalLongPast(DUE, DUE + 60_000), false);
  assert.equal(arrivalLongPast(DUE, DUE + 200_000), true);
});
