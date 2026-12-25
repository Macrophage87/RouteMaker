import assert from "node:assert/strict";
import { test } from "node:test";
import { STEEP_AGAIN_M, steepDownhills } from "./steepAhead.ts";

/** Heights every 30 m from a grade in percent for each gap. */
const profile = (grades: number[]) => {
  const elevation_m = [100];
  for (const g of grades) elevation_m.push(elevation_m[elevation_m.length - 1] + (g * 30) / 100);
  return { m: elevation_m.map((_, i) => i * 30), elevation_m: elevation_m as (number | null)[] };
};
const found = (profile: unknown, description: unknown[] = []) => steepDownhills({ profile, description } as unknown as Parameters<typeof steepDownhills>[0]);
const flat = (n: number) => Array<number>(n).fill(0);

test("a downhill averaging 10% over 120 m is found where it starts; a gentler, a shorter one or a climb is not", () => {
  assert.deepEqual(found(profile([...flat(5), -11, -11, -11, -11, ...flat(5)])), [150]);
  assert.deepEqual(found(profile([...flat(5), -9, -9, -9, -9, -9, ...flat(5)])), []);
  assert.deepEqual(found(profile([...flat(5), -13, -13, ...flat(5)])), []);
  assert.deepEqual(found(profile([...flat(5), 12, 12, 12, 12, 12, ...flat(5)])), []);
});

test("a long hill, or one that eases for a moment, is one warning; a later one is its own", () => {
  const steep = [-12, -12, -12, -12, -12, -12];
  assert.equal(found(profile([...flat(2), ...steep, 0, 0, ...steep])).length, 1);
  assert.equal(found(profile([...flat(2), ...steep, ...flat(STEEP_AGAIN_M / 30 + 3), ...steep])).length, 2);
});

test("one the ride starts on is not said, nor the rest of that hill", () => {
  assert.deepEqual(steepDownhills({ profile: profile([-12, -12, -12, -12, -12, -12, 0, 0]) } as never), []);
});

test("no heights, or a gap in them, says nothing", () => {
  assert.deepEqual(found(null), []);
  const gap = profile([-12, -12, -12, -12]);
  gap.elevation_m[2] = null;
  assert.deepEqual(found(gap), []);
});

test("a long named trail's drops are the hillside's, not said; a path beside a road's, or a short trail's, are", () => {
  const hill = profile([...flat(5), -12, -12, -12, -12, ...flat(120)]);
  const on = (street: string, to_m: number) => found(hill, [{ kind: "stretch", facility: "path", street, from_m: 0, to_m }]).length;
  assert.equal(on("Great Allegheny Passage", 3800), 0);
  assert.equal(on("path beside Great Seneca Highway", 3800), 1);
  assert.equal(on("Sherrill Drive Trail", 900), 1);
});
