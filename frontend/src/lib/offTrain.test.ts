// The ride after a train starts once the fixes say the rider is off it, up on the street (lib/offTrain.ts).
import { test } from "node:test";
import assert from "node:assert/strict";
import type { LonLat } from "./geo.ts";
import { OFF_TRAIN_START, offTrainStep } from "./offTrain.ts";

const north = (m: number): LonLat => [-77.0, 38.9 + m / 111_195];
/** Fixes each `everyS` for `forS` at `speedMs`; when the ride may start (seconds), or null. */
function offAfter(over: { speedMs: number; accuracyM: number; forS?: number; everyS?: number; says?: boolean; near?: boolean }): number | null {
  const { speedMs, accuracyM, forS = 180, everyS = 1, says = true, near = true } = over;
  let state = OFF_TRAIN_START;
  for (let t = 0; t <= forS; t += everyS) {
    state = offTrainStep(state, { point: north(t * speedMs), accuracyM, speedMs: says ? speedMs : null, headingDeg: null, at: t * 1000 }, near);
    if (state.off) return t;
  }
  return null;
}

test("a few sure fixes at a walk, or standing, are off the train; one is not", () => {
  assert.equal(offAfter({ speedMs: 1.3, accuracyM: 10 }), 8);
  assert.equal(offAfter({ speedMs: 0, accuracyM: 10, says: false }), 8);
  assert.equal(offAfter({ speedMs: 4.5, accuracyM: 12, says: false }), 8);
  assert.equal(offTrainStep(OFF_TRAIN_START, { point: north(0), accuracyM: 5, speedMs: 0, headingDeg: null, at: 0 }, true).off, false);
});

test("never on a moving train, whether its fixes give a speed, are rough, or come seldom", () => {
  for (const speedMs of [9, 15, 25, 35]) {
    for (const accuracyM of [10, 40]) {
      assert.equal(offAfter({ speedMs, accuracyM }), null, `${speedMs} m/s, ${accuracyM} m`);
      if (speedMs > 9) assert.equal(offAfter({ speedMs, accuracyM, says: false, everyS: 5 }), null, `${speedMs} m/s, ${accuracyM} m, no speed`);
    }
  }
});

test("between tall buildings, where the fixes stay rough: after about a minute of them, moving or not", () => {
  assert.equal(offAfter({ speedMs: 0, accuracyM: 40 }), 60);
  assert.equal(offAfter({ speedMs: 1.3, accuracyM: 40, says: false }), 60);
  // Worse than that, or none at all, never.
  assert.equal(offAfter({ speedMs: 0, accuracyM: 80 }), null);
  assert.equal(offAfter({ speedMs: 0, accuracyM: 40, everyS: 60, forS: 600 }), null);
});

test("not away from the stop, and again not once the train carries the rider on", () => {
  assert.equal(offAfter({ speedMs: 1, accuracyM: 5, near: false }), null);
  let state = OFF_TRAIN_START;
  const fix = (t: number, m: number, speedMs: number | null) => (state = offTrainStep(state, { point: north(m), accuracyM: 8, speedMs, headingDeg: null, at: t * 1000 }, true));
  for (let t = 0; t <= 60; t += 1) fix(t, 0, null);
  assert.equal(state.off, true);
  for (let t = 61; t <= 80; t += 1) fix(t, (t - 60) * 15, null);
  assert.equal(state.off, false);
});
