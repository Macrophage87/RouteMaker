// Save, Share and the files write out the route on screen only while it is the plan's (the 2026-12-02 review, PL-04):
// Plan with a ride type or slider changed and no Update route kept the old line under the new settings.
import { test } from "node:test";
import assert from "node:assert/strict";
import { STILL_PLANNING, UPDATE_FIRST, notWrittenOut, writeOut } from "./planFirst.ts";

const CURRENT = { stale: false, samePoints: true, edited: false, ridden: false };

test("the route as planned is written out", () => {
  assert.equal(notWrittenOut(CURRENT), null);
});

test("Plan changed since it was routed (another ride type, a slider, a point): Update route first", () => {
  assert.equal(notWrittenOut({ ...CURRENT, edited: true }), UPDATE_FIRST);
  assert.equal(notWrittenOut({ ...CURRENT, samePoints: false }), UPDATE_FIRST);
});

test("still being planned: said so, nothing written", () => {
  assert.equal(notWrittenOut({ ...CURRENT, stale: true, edited: true }), STILL_PLANNING);
});

test("a ride's own route is the route, whatever the plan", () => {
  assert.equal(notWrittenOut({ stale: true, samePoints: false, edited: true, ridden: true }), null);
});

test("Go has no Update route: a route not yet the plan's is said to be still on its way", () => {
  assert.equal(notWrittenOut({ ...CURRENT, samePoints: false, go: true }), STILL_PLANNING);
});

test("the gate Save and the files go through: an edited plan writes nothing and says what to do", () => {
  const said: string[] = [];
  assert.equal(writeOut({ ...CURRENT, edited: true }, (line) => said.push(line)), false);
  assert.deepEqual(said, [UPDATE_FIRST]);
  assert.equal(writeOut(CURRENT, (line) => said.push(line)), true);
  assert.deepEqual(said, [UPDATE_FIRST], "nothing said for the route as planned");
});
