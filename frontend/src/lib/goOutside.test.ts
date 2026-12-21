// Go's start after a fix outside the map (the owner, 2026-12-21: "Says outside the region when I'm in Florida"):
// the first fix after a flight can be off the map, and Go keeps looking until one is inside.
import { test } from "node:test";
import assert from "node:assert/strict";
import { goHereStart, goOutsideLooksAgain, goStartNone } from "./appMode.ts";
import { LOCATION_OUTSIDE } from "./geolocation.ts";

const fix = (point: [number, number]) => ({ ok: true as const, fix: { point, accuracyM: 10, at: 0 } });

test("a start missing because the fix was outside the map is looked up again", () => {
  // Over Georgia, between the two areas.
  const outside = goStartNone(fix([-83.5, 32.5]));
  assert.deepEqual(outside, { kind: "none", why: "outside" });
  assert.equal(goOutsideLooksAgain(outside), true);
});

test("other starts are not this look-up's", () => {
  assert.equal(goOutsideLooksAgain({ kind: "none", why: "denied" }), false, "a denial stays off");
  assert.equal(goOutsideLooksAgain({ kind: "none" }), false);
  assert.equal(goOutsideLooksAgain({ kind: "idle" }), false);
  assert.equal(goOutsideLooksAgain({ kind: "locating" }), false);
  assert.equal(goOutsideLooksAgain(goHereStart([-81.75, 26.54])), false);
});

test("a fix at Southwest Florida's airport is inside the map", () => {
  assert.deepEqual(goStartNone(fix([-81.755, 26.536])), { kind: "none" });
});

test("the outside notice names no one area", () => {
  assert.equal(LOCATION_OUTSIDE, "Your location is outside the area this map covers.");
});
