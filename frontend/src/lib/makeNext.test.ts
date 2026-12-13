// Make next (Stephen 2026-12-13: "if not next, set it to next"): the order a re-route follows after it, and the stops
// list with the stop made next first.
import { test } from "node:test";
import assert from "node:assert/strict";
import type { LonLat } from "./geo.ts";
import { followsOrder, inOrder, madeNextOrder, madeNextSaid, pickedFirst } from "./rideStops.ts";

const start: LonLat = [0, 0];
const s1: LonLat = [1, 0];
const via: LonLat = [1.5, 0];
const s2: LonLat = [2, 0];
const s3: LonLat = [3, 0];
const end: LonLat = [4, 0];
const here: LonLat = [0.5, 0];

test("a re-route after Make next has that stop first and the rest in the plan's order, the rider's place and the end kept", () => {
  const plan = [start, s1, via, s2, s3, end];
  const order = madeNextOrder(plan, s3);
  assert.deepEqual(inOrder([here, s1, via, s2, s3, end], order), [here, s3, s1, via, s2, end]);
  assert.ok(followsOrder([here, s3, s1, via, s2, end], order));
  assert.ok(!followsOrder([here, s1, via, s2, s3, end], order));
});

test("a point the order does not hold keeps its place; Undo's order puts the plan's back", () => {
  const placed: LonLat = [1.4, 0];
  assert.deepEqual(inOrder([here, s3, placed, s1, s2, end], [start, s1, s2, s3, end]), [here, s1, placed, s2, s3, end]);
  assert.deepEqual(inOrder([here, end], [s1]), [here, end]);
});

test("the stops ahead with the one made next first, the rest as they were", () => {
  const stops = [{ point: s1 }, { point: s2 }, { point: s3 }];
  assert.deepEqual(pickedFirst(stops, s3).map((s) => s.point), [s3, s1, s2]);
  assert.equal(pickedFirst(stops, null), stops);
  assert.equal(pickedFirst(stops, [9, 9]), stops);
  assert.equal(madeNextSaid({ number: 3, name: "Botanic Garden" }), "Botanic Garden is next.");
  assert.equal(madeNextSaid({ number: 3 }), "Stop 3 is next.");
});
