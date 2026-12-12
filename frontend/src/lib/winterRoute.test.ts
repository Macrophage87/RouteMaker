import { test } from "node:test";
import assert from "node:assert/strict";
import { holdWinter } from "./winterHold.ts";
import { WINTER_HOLD_MS, areaOf, fileNeedsIce, iceLevelFor, savedNeedsIce } from "./winterRoute.ts";

const DC: [number, number] = [-77.03, 38.9];
const NAPLES: [number, number] = [-81.8, 26.14];
const T0 = Date.UTC(2026, 11, 6, 12);

test("a level the weather reads is held, and only rises while it is held", () => {
  const first = holdWinter(null, "likely", areaOf(DC), T0);
  assert.equal(first?.level, "likely");
  // The adjusted route's own weather reads a step lower: the level stays, so the plan does not flip back.
  assert.equal(holdWinter(first, "possible", areaOf(DC), T0 + 60_000), first);
  assert.equal(holdWinter(first, null, areaOf(DC), T0 + 60_000), first);
  assert.equal(holdWinter(first, "expected", areaOf(DC), T0 + 60_000)?.level, "expected");
});

test("a held level lapses after three hours without the weather saying so again, and is renewed while it does", () => {
  const first = holdWinter(null, "possible", areaOf(DC), T0);
  assert.equal(holdWinter(first, null, areaOf(DC), T0 + WINTER_HOLD_MS + 1), null);
  const again = holdWinter(first, "possible", areaOf(DC), T0 + WINTER_HOLD_MS - 60_000);
  assert.equal(again?.at, T0 + WINTER_HOLD_MS - 60_000);
  assert.equal(holdWinter(again, null, areaOf(DC), T0 + WINTER_HOLD_MS + 60_000), again);
});

test("a plan somewhere else is not adjusted for ice seen here", () => {
  const dc = holdWinter(null, "likely", areaOf(DC), T0);
  assert.equal(iceLevelFor(dc, "full", DC, T0), "likely");
  assert.equal(iceLevelFor(dc, "full", NAPLES, T0), undefined);
  assert.equal(holdWinter(dc, null, areaOf(NAPLES), T0 + 1000), null);
});

test("every ride type is adjusted, a run and a walk too, unless the rider chose off", () => {
  const held = holdWinter(null, "expected", areaOf(DC), T0);
  assert.equal(iceLevelFor(held, "off", DC, T0), undefined);
  assert.equal(iceLevelFor(held, "full", DC, T0), "expected");
  assert.equal(iceLevelFor(null, "full", DC, T0), undefined);
});

test("reduced asks the plan one level down, to a quarter where ice is only possible", () => {
  const at = (level: "possible" | "likely" | "expected") => iceLevelFor(holdWinter(null, level, areaOf(DC), T0), "reduced", DC, T0);
  assert.deepEqual([at("expected"), at("likely"), at("possible")], ["likely", "possible", "slight"]);
});

test("a lapsed level is no longer asked for, and another start time is read afresh", () => {
  const held = holdWinter(null, "likely", areaOf(DC), T0, "now");
  assert.equal(iceLevelFor(held, "full", DC, T0 + WINTER_HOLD_MS + 1), undefined);
  assert.equal(holdWinter(held, null, areaOf(DC), T0 + 1000, "1796569200000"), null);
  assert.equal(holdWinter(held, "possible", areaOf(DC), T0 + 1000, "1796569200000")?.level, "possible");
});

test("a saved route shown as saved asks to be adjusted only when a level is held that its answer was not priced for (the owner, 2026-12-11)", () => {
  // No level held (no winter, another area, the card turned off): never asked.
  assert.equal(savedNeedsIce(null, undefined), false);
  assert.equal(savedNeedsIce({ level: "likely", applied: true }, undefined), false);
  // Saved on a day without ice, or asked but not priced (a Mass Ride, a plan out of time): asked.
  assert.equal(savedNeedsIce(null, "possible"), true);
  assert.equal(savedNeedsIce(undefined, "slight"), true);
  assert.equal(savedNeedsIce({ level: "expected", applied: false }, "possible"), true);
  // Saved priced at a lower level than today's: asked; at the same or a higher one, or an older answer without
  // `applied` (read as applied): not.
  assert.equal(savedNeedsIce({ level: "possible", applied: true }, "likely"), true);
  assert.equal(savedNeedsIce({ level: "slight" }, "possible"), true);
  assert.equal(savedNeedsIce({ level: "likely", applied: true }, "likely"), false);
  assert.equal(savedNeedsIce({ level: "expected" }, "possible"), false);
});

test("an opened file's route asks to be adjusted whenever a level is held and it follows the file (the owner, 2026-12-11)", () => {
  // Followed, by the rules or exactly: its line is never priced for ice, so asked while a level is held.
  assert.equal(fileNeedsIce({ follows_file: true }, "slight"), true);
  assert.equal(fileNeedsIce({ follows_file: true }, "expected"), true);
  // No level held: never asked.
  assert.equal(fileNeedsIce({ follows_file: true }, undefined), false);
  // Planned from the file's points (adjusted, or the planner could not follow it), or nothing shown yet: not asked.
  assert.equal(fileNeedsIce({ follows_file: false }, "likely"), false);
  assert.equal(fileNeedsIce({}, "likely"), false);
  assert.equal(fileNeedsIce(null, "likely"), false);
});
