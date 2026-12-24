import { test } from "node:test";
import assert from "node:assert/strict";
import { keptChoice, withFollow, withGpxChoice } from "./loadRoute.ts";
import { decodePlan } from "./planHash.ts";

test("a file opens on the ride type chosen (its own sliders kept for the same one), followed as chosen", () => {
  const file = { preset: "default" as const, dials: { loop: true }, name: "a.gpx" };
  assert.deepEqual(withGpxChoice(file, { preset: "default", exact: true }), { ...file, exact: true });
  assert.deepEqual(withGpxChoice(file, { preset: "trailmaxxing", exact: false }), { ...file, preset: "trailmaxxing", dials: undefined, exact: false });
  assert.deepEqual(withGpxChoice({ preset: null, name: "b.gpx" }, { preset: "novice", exact: false }), { preset: "novice", name: "b.gpx", dials: undefined, exact: false });
});

test("an added file's answers are kept on its plan link, which still reads as the same plan", () => {
  const link = "#p=-77.05000,38.90000;-77.04000,38.91000&preset=gravel&v=2";
  assert.deepEqual(keptChoice(withFollow(link, true), "gravel"), { preset: "gravel", exact: true });
  assert.deepEqual(keptChoice(withFollow(link, false), "gravel"), { preset: "gravel", exact: false });
  assert.equal(keptChoice(link, "gravel"), null, "a file saved any other way");
  assert.deepEqual(decodePlan(withFollow(link, true)), decodePlan(link));
});
