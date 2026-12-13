// Make next (Stephen 2026-12-13: "if not next, set it to next"): the order a re-route follows after it, and the stops
// list with the stop made next first.
import { test } from "node:test";
import assert from "node:assert/strict";
import type { LonLat } from "./geo.ts";
import { followsOrder, inOrder, madeNextOrder, madeNextSaid, pickedFirst, stopBackSaid, undoDropsReplan, UNDO_ON_NOTE } from "./rideStops.ts";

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

// A loop (the 2026-12-13 review): its plan's points end on the stop before home, the end its start (replanKept), so a
// re-route ends on the start, which Make next's order holds second.
test("on a loop, the re-route after Make next follows its order, ending on the start", () => {
  const loop = [start, s1, s2, s3];
  const order = madeNextOrder(loop, s3);
  const rerouted = inOrder([here, s1, s2, s3, start], order);
  assert.deepEqual(rerouted, [here, s3, s1, s2, start], "the start kept last");
  assert.ok(followsOrder(rerouted, order), "Make next settles: its order let go");
  assert.ok(!followsOrder([here, s1, s2, s3, start], order));
});

test("on a loop, Undo's plan order settles, from the loop's own plan or a re-route of it", () => {
  const loop = [start, s1, s2, s3];
  assert.ok(followsOrder(loop, loop, true), "nothing re-routed yet: already in order, the last stop counted");
  assert.ok(!followsOrder([start, s1, s3, s2], loop, true));
  const back = inOrder([here, s3, s1, s2, start], loop);
  assert.deepEqual(back, [here, s1, s2, s3, start]);
  assert.ok(followsOrder(back, loop), "the plan's order back: let go, so Best order and via skipping come back");
  assert.ok(!followsOrder([here, s3, s1, s2, start], loop), "still Make next's: asked again");
});

test("Undo after Mark done or Skip drops only the re-route it asked, and only while that one is the latest", () => {
  assert.equal(undoDropsReplan(true, 7, 7), true, "its own, still under way");
  assert.equal(undoDropsReplan(true, 7, 8), false, "an off-route re-plan asked since is left to come");
  assert.equal(undoDropsReplan(true, null, 7), false, "Done asked none: the one under way is another's");
  assert.equal(undoDropsReplan(false, 7, 7), false, "nothing under way");
});

test("Mark done and Skip say where Undo is; Undo says the stop is back", () => {
  assert.equal(UNDO_ON_NOTE, "Undo is on the note.");
  assert.equal(stopBackSaid({ number: 2, name: "Union Market" }), "Union Market is back.");
  assert.equal(stopBackSaid({ number: 2 }), "Stop 2 is back.");
});
