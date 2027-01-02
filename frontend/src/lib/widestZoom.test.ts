import assert from "node:assert/strict";
import { test } from "node:test";
import { mercX, mercY } from "./coveredConstrain.ts";
import type { Box } from "./geo.ts";
import { widestZoom } from "./widestZoom.ts";

const DC_BALTIMORE: Box = [-77.9, 38.2, -76.02, 39.72];
const FLORIDA_TO_MAINE: Box = [-83.7, 25.65, -66.93, 47.46];
const LOWER_48: Box = [-124.8, 24.5, -66.9, 49.4];
const PHONE = [390, 844] as const;
const DESKTOP = [1400, 900] as const;

test("the whole covered area fits on a phone and a desktop at the widest zoom, with room over the phone's sheet", () => {
  const [w, s, e, n] = FLORIDA_TO_MAINE;
  for (const [width, height] of [[PHONE[0], 500], DESKTOP]) {
    const world = 512 * 2 ** widestZoom(FLORIDA_TO_MAINE, width, width === 390 ? PHONE[1] : height);
    assert.ok((mercX(e) - mercX(w)) * world < width, `${width} px wide`);
    assert.ok((mercY(s) - mercY(n)) * world < height, `${height} px high`);
  }
});

test("the limit moves out as the map grows, and a small map keeps zoom 7", () => {
  assert.equal(widestZoom(DC_BALTIMORE, ...DESKTOP), 7);
  assert.ok(widestZoom(FLORIDA_TO_MAINE, ...PHONE) < 4);
  assert.ok(widestZoom(LOWER_48, ...PHONE) < widestZoom(FLORIDA_TO_MAINE, ...PHONE));
  assert.equal(widestZoom(LOWER_48, 320, 568), 2, "never past the widest tiles");
});

test("a map not laid out yet keeps zoom 7", () => assert.equal(widestZoom(FLORIDA_TO_MAINE, 0, 0), 7));
