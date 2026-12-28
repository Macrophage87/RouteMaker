// The ride after a train starts once the fixes say the rider is off it, up on the street (lib/offTrain.ts).
import { test } from "node:test";
import assert from "node:assert/strict";
import type { LonLat } from "./geo.ts";
import { CLEAR_TRACK_M, OFF_TRAIN_START, clearOfTrack, offRule, offTrainStep } from "./offTrain.ts";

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

/** A track from the west, bending gently, to the stop at 0, 0; `east` and `north` of it, metres. */
const place = (east: number, north_: number): LonLat => [-77 + east / (111_195 * Math.cos((38.9 * Math.PI) / 180)), 38.9 + north_ / 111_195];
const TRACK = [place(-3000, -400), place(-1500, -100), place(-600, 0), place(0, 0)];
const RAIL = { bus: false, ferry: false, track: TRACK, stops: [{ name: "Stop", point: TRACK[TRACK.length - 1], after_s: 0 }] };
const sideFix = (east: number, north_: number, speedMs: number, s = 0, accuracyM = 8) => ({ point: place(east, north_), accuracyM, speedMs, headingDeg: null, at: s * 1000 });

test("clear of the track: to its side, never ahead of its end, on it, on a fix that may be out by as much, or with no track known", () => {
  assert.equal(clearOfTrack(TRACK, sideFix(0, CLEAR_TRACK_M + 5, 8)), true);
  assert.equal(clearOfTrack(TRACK, sideFix(-300, -80, 8)), true);
  assert.equal(clearOfTrack(TRACK, sideFix(-60, 70, 8)), true);
  for (const [east, north_] of [[200, 0], [200, 90], [-300, 40], [0, 40]]) assert.equal(clearOfTrack(TRACK, sideFix(east, north_, 8)), false, `${east}, ${north_}`);
  assert.equal(clearOfTrack(TRACK, sideFix(0, 90, 8, 0, 40)), false);
  assert.equal(clearOfTrack(TRACK, sideFix(0, 110, 8, 0, 40)), true);
  assert.equal(clearOfTrack(TRACK, sideFix(0, 400, 8, 0, 200)), false);
  assert.equal(clearOfTrack(null, sideFix(0, 90, 8)), false);
});

test("a rider who sets off at 18 mph from the first fix is off the train once clear of its track; on it, or at train speed, never", () => {
  const ride = (to: (s: number) => [number, number], speedMs: number, accuracyM = 8, forS = 45) => {
    let state = OFF_TRAIN_START;
    for (let s = 0; s <= forS; s += 1) {
      const fix = sideFix(...to(s), speedMs, s, accuracyM);
      state = offTrainStep(state, fix, true, offRule(RAIL, fix));
      if (state.off) return s;
    }
    return null;
  };
  assert.equal(ride((s) => [0, 8 * s], 8), 15);
  assert.equal(ride((s) => [8 * s, 0], 8), null);
  assert.equal(ride((s) => [-360 + 8 * s, 20], 8), null);
  assert.equal(ride((s) => [0, 20 * s], 20), null);
  // Between tall buildings: a minute of rough fixes, though faster than a walk.
  assert.equal(ride((s) => [0, 5 * s], 5, 35, 120), 60);
});

test("a streetcar rolling to its last stop, a red light on the way: nobody is off it till it is there", () => {
  let state = OFF_TRAIN_START;
  let s = 0;
  const go = (east: number, speedMs: number) => {
    const fix = sideFix(east, 0, speedMs, (s += 1));
    state = offTrainStep(state, fix, true, offRule(RAIL, fix));
  };
  for (let m = -240; m < -100; m += 4) go(m, 4);
  for (let i = 0; i < 45; i += 1) go(-100, 0);
  for (let m = -100; m < -16; m += 4) go(m, 4);
  assert.equal(state.off, false);
  for (let i = 0; i < 12; i += 1) go(0, 0);
  assert.equal(state.off, true);
});
