import { test } from "node:test";
import assert from "node:assert/strict";
import { holdWinter } from "./winterHold.ts";
import { WINTER_HOLD_MS, areaOf, iceCounts, iceLevelFor } from "./winterRoute.ts";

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
  assert.equal(iceLevelFor(dc, "full", "default", DC, T0), "likely");
  assert.equal(iceLevelFor(dc, "full", "default", NAPLES, T0), undefined);
  assert.equal(holdWinter(dc, null, areaOf(NAPLES), T0 + 1000), null);
});

test("the rider's switch, a run and a transit trip are not adjusted", () => {
  const held = holdWinter(null, "expected", areaOf(DC), T0);
  assert.equal(iceLevelFor(held, "off", "default", DC, T0), undefined);
  assert.equal(iceLevelFor(held, "full", "run", DC, T0), undefined);
  assert.equal(iceLevelFor(held, "full", "bike-transit", DC, T0), undefined);
  assert.equal(iceLevelFor(held, "full", "novice", DC, T0), "expected");
  assert.equal(iceLevelFor(null, "full", "default", DC, T0), undefined);
});

test("reduced asks the plan one level down, to a quarter where ice is only possible", () => {
  const at = (level: "possible" | "likely" | "expected") => iceLevelFor(holdWinter(null, level, areaOf(DC), T0), "reduced", "default", DC, T0);
  assert.deepEqual([at("expected"), at("likely"), at("possible")], ["likely", "possible", "slight"]);
});

test("the card counts what is still on the route", () => {
  assert.equal(iceCounts(null), null);
  assert.equal(iceCounts({ ice: null }), null);
  const spots = [
    { kind: "bridge" as const, from_m: 10, to_m: 90, grade_pct: null },
    { kind: "descent" as const, from_m: 200, to_m: 400, grade_pct: 7 },
    { kind: "bridge" as const, from_m: 900, to_m: 1200, grade_pct: null },
    { kind: "report" as const, from_m: 950, to_m: 950, grade_pct: null, level: 2, days_ago: 0 },
    // A spot known only from earlier days is priced, not counted as a report.
    { kind: "report" as const, from_m: 990, to_m: 990, grade_pct: null, level: null, days_ago: null },
  ];
  assert.deepEqual(iceCounts({ ice: { level: "likely", spots } }), { descents: 1, bridges: 2, reports: 1 });
});

test("a lapsed level is no longer asked for, and another start time is read afresh", () => {
  const held = holdWinter(null, "likely", areaOf(DC), T0, "now");
  assert.equal(iceLevelFor(held, "full", "default", DC, T0 + WINTER_HOLD_MS + 1), undefined);
  assert.equal(holdWinter(held, null, areaOf(DC), T0 + 1000, "1796569200000"), null);
  assert.equal(holdWinter(held, "possible", areaOf(DC), T0 + 1000, "1796569200000")?.level, "possible");
});
