import { test } from "node:test";
import assert from "node:assert/strict";
import { bearingGap, followGapMs, followMoveNeeded, mapPixelRatio, type FollowMove } from "./followCamera.ts";

const AT_REST: FollowMove = {
  riderPx: [200, 400],
  targetPx: [200, 400],
  bearingNow: 90,
  bearingWant: 90,
  zoomNow: 16,
  zoomWant: 16,
  first: false,
  unsettled: false,
};

test("a rider stood still, the camera already on them, makes no camera move", () => {
  assert.equal(followMoveNeeded(AT_REST), false);
  assert.equal(followMoveNeeded({ ...AT_REST, riderPx: [201.5, 401.5], bearingWant: 92 }), false);
});

test("a rider moved 3 px or more on screen moves the camera", () => {
  assert.equal(followMoveNeeded({ ...AT_REST, riderPx: [203, 400] }), true);
  assert.equal(followMoveNeeded({ ...AT_REST, riderPx: [200, 396] }), true);
});

test("a heading turned 3 degrees or more moves the camera, across north too", () => {
  assert.equal(followMoveNeeded({ ...AT_REST, bearingWant: 93 }), true);
  assert.equal(followMoveNeeded({ ...AT_REST, bearingNow: 359, bearingWant: 1 }), false);
  assert.equal(followMoveNeeded({ ...AT_REST, bearingNow: 358, bearingWant: 2 }), true);
  assert.equal(bearingGap(-179, 179), 2);
});

test("a new zoom, the first fix followed, a reset or an unsettled map always moves the camera", () => {
  assert.equal(followMoveNeeded({ ...AT_REST, zoomWant: 16.5 }), true);
  assert.equal(followMoveNeeded({ ...AT_REST, first: true }), true);
  assert.equal(followMoveNeeded({ ...AT_REST, unsettled: true }), true);
});

test("a ride or Roam draws the map at a pixel ratio of at most 2; off the bike at the screen's own", () => {
  assert.equal(mapPixelRatio(3, true), 2);
  assert.equal(mapPixelRatio(1.5, true), 1.5);
  assert.equal(mapPixelRatio(3, false), 3);
  assert.equal(mapPixelRatio(Number.NaN, true), 1);
});

test("a small move is drawn in about a frame a pixel, 8 at least; a turn, a zoom, a far move or a first one in every frame", () => {
  const moved = (px: number, over: Partial<FollowMove> = {}) => followGapMs({ ...AT_REST, riderPx: [200 + px, 400], ...over });
  assert.equal(moved(6.5), 50);
  assert.equal(moved(3), 50);
  assert.equal(moved(12.5), 32);
  // A slight turn swings the road ahead, at the map's top, by 14 px.
  assert.ok(moved(3, { bearingWant: 92, targetPx: [200, 560] }) < 45);
  for (const over of [{ bearingWant: 93 }, { zoomWant: 15 }, { first: true }, { unsettled: true }]) assert.equal(moved(6.5, over), 0);
  assert.equal(moved(30), 0);
});
