import assert from "node:assert/strict";
import test from "node:test";
import type { Dials } from "./dials.ts";
import { iceOffDials, iceOffRestores, iceUndoHolds, type IceUndo } from "./iceUndo.ts";

type Undo = IceUndo<number[][], { name: string }, string, number[][]>;

const points = [
  [-77.03, 38.9],
  [-77.0, 38.91],
];
const file = { name: "ride.gpx" };
const undo: Undo = { points, preset: "default", imported: null, mode: "off", ice: undefined, stand: "saved line", fixed: null };

test("Off on a loaded route the card planned again brings it back (#1667, #1668); Full, Reduced or no undo is the mode alone", () => {
  assert.equal(iceOffRestores("off", undo), true);
  assert.equal(iceOffRestores("full", undo), false);
  assert.equal(iceOffRestores("reduced", undo), false);
  assert.equal(iceOffRestores("off", null), false);
});

test("Off plans with today's dials, at the ice the loaded route was shown with", () => {
  // Full pressed at 60 traffic; the slider moved to 80 since. Off keeps 80 and drops Full's level.
  const now = { traffic: 80, ice: "likely" } as unknown as Dials;
  assert.deepEqual(iceOffDials(now, undefined), { traffic: 80 });
  assert.ok(!("ice" in iceOffDials(now, undefined)));
  // Shown with a lower level held (saved priced for less): that level, not Full's.
  assert.deepEqual(iceOffDials(now, "slight"), { traffic: 80, ice: "slight" });
});

test("the undo holds while the plan is the loaded route's: same points and ride type, or the same file unedited", () => {
  assert.equal(iceUndoHolds(undo, { points, preset: "default", imported: null, importEdited: true }), true);
  assert.equal(iceUndoHolds(undo, { points, preset: "road-bike", imported: null, importEdited: true }), false);
  assert.equal(iceUndoHolds(undo, { points: [...points], preset: "default", imported: null, importEdited: true }), false);
  // A file's points moved by a fitting round, the file not edited: still the loaded route.
  const fromFile: Undo = { ...undo, imported: file };
  assert.equal(iceUndoHolds(fromFile, { points: [...points], preset: "default", imported: file, importEdited: false }), true);
  assert.equal(iceUndoHolds(fromFile, { points: [...points], preset: "default", imported: file, importEdited: true }), false);
  assert.equal(iceUndoHolds(fromFile, { points: [...points], preset: "default", imported: { name: "other.gpx" }, importEdited: false }), false);
});
