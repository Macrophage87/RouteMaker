// The ride after a train starts once the fixes say the rider is off it, up on the street (lib/offTrain.ts).
import { test } from "node:test";
import assert from "node:assert/strict";
import type { LonLat } from "./geo.ts";
import { CLEAR_TRACK_M, OFF_TRAIN_START, clearOfTrack, offForSure, offRule, offStep, offTrainStep, type OffTrain } from "./offTrain.ts";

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

/** A bus's last block, from 400 m west to its stop at 0, 0; `path`: [east, north, m/s, seconds] of each stretch. When its rider's ride is planned and shown (`ready`), may start by itself, and may be offered, seconds. */
function offBus(path: [number, number, number, number?][], says = true, everyS = 1, accuracyM = 8): { ready: number | null; sure: number | null; offered: number | null; halted: OffTrain["halted"] } {
  const leg = { bus: true, ferry: false, track: null, stops: [place(-400, 0), place(0, 0)].map((point, i) => ({ name: `${i}`, point, after_s: 60 * i })) };
  let state = OFF_TRAIN_START;
  let [s, east, north_] = [0, -400, 0];
  let ready: number | null = null;
  let sure: number | null = null;
  let offered: number | null = null;
  const go = (speedMs: number) => {
    s += 1;
    if (s % everyS > 0) return;
    const fix = { point: place(east, north_), accuracyM, speedMs: says ? speedMs : null, headingDeg: null, at: s * 1000 };
    state = offStep(leg, state, fix, true);
    if (state.off) offered ??= s;
    if (!state.ready) ready = null;
    else ready ??= s;
    if (offForSure(leg, state)) sure ??= s;
  };
  for (const [toEast, toNorth, speedMs, standS = 0] of path) {
    const steps = Math.round(Math.hypot(toEast - east, toNorth - north_) / speedMs);
    const [fromEast, fromNorth] = [east, north_];
    for (let i = 1; i <= steps; i += 1) {
      [east, north_] = [fromEast + ((toEast - fromEast) * i) / steps, fromNorth + ((toNorth - fromNorth) * i) / steps];
      go(speedMs);
    }
    for (let i = 0; i < standS; i += 1) go(0);
  }
  return { ready, sure, offered, halted: state.halted };
}

test("off a bus: the ride after it is ready about 30 s from its halt at the stop, or up to 60 m past it, also where it came by a light or round the block, with speeds or without", () => {
  for (const says of [true, false]) {
    for (const everyS of [1, 7]) {
      for (const [name, atS, path] of [
        ["at the stop", 40, [[0, 0, 10, 60]]],
        ["45 m past it, 15 m aside", 45, [[45, 15, 10, 60]]],
        ["a cyclist off at 20 s", 40, [[0, 0, 10, 20], [200, 0, 4.9]]],
        ["and back along the street", 40, [[0, 0, 10, 20], [-200, 0, 4.9]]],
        ["held 40 s, 60 m short", 86, [[-60, 0, 10, 40], [0, 0, 10, 60]]],
        ["by it, and round to it", 90, [[60, 20, 10], [110, -20, 4.5], [0, -30, 4.5], [0, 0, 4.5, 60]]],
      ] as [string, number, [number, number, number, number?][]][]) {
        const { ready, sure } = offBus(path, says, everyS);
        const how = `${name}, ${says ? "" : "no "}speeds, every ${everyS} s: ${ready}, ${sure}, at the stop ${atS}`;
        assert.ok(ready !== null && ready >= atS + 20 && ready <= atS + 40, how);
        // It starts as they set off, standing there or not.
        assert.ok(path.at(-1)![3] ? sure === null : sure !== null && sure <= atS + 40, how);
      }
    }
  }
});

test("off a bus between tall buildings, on rough fixes: as soon", () => {
  const { ready } = offBus([[0, 0, 10, 80]], true, 1, 35);
  assert.ok(ready !== null && ready <= 75, `${ready}`);
});

test("standing at the stop: the ride after it is ready and waits for them to set off, however long they stand", () => {
  for (const says of [true, false]) {
    const { ready, sure } = offBus([[0, 0, 10, 60], [0, 400, 4.9]], says);
    assert.ok(ready !== null && ready <= 72, `${ready}`);
    assert.ok(sure !== null && sure >= 100 && sure <= 108, `${sure}`);
    assert.equal(offBus([[0, 0, 10, 200]], says).sure, null);
  }
  // Set off slowly, now at a walk, now a little faster: begun within 40 m, not only once they ride.
  const slow = offBus([[0, 0, 10, 60], ...Array.from({ length: 10 }, (_, i): [number, number, number] => [0, 9 * (i + 1), i % 2 ? 1.5 : 2.7])]).sure;
  assert.ok(slow !== null && slow <= 125, `${slow}`);
  // Pulled up to the stop from a light by it, or gone on from it: not started, and once at a bus's speed no longer ready.
  assert.equal(offBus([[-14, 0, 10, 55], [4, 0, 6, 15]]).sure, null);
  const gone = offBus([[-14, 0, 10, 55], [600, 0, 10]]);
  assert.deepEqual([gone.ready, gone.sure], [null, null]);
});

test("a bus that never halts at the stop: no ride by itself, there or at a halt farther on; it is offered after a minute at a rider's pace. Let off short of it, the ride begins", () => {
  for (const says of [true, false]) {
    for (const speedMs of [7.5, 11]) {
      const { sure, offered, halted } = offBus([[400, 0, speedMs, 30], [900, 0, speedMs, 70]], says);
      assert.equal(sure, null);
      assert.equal(halted, "no");
      if (says) assert.ok(offered !== null && offered >= 1300 / speedMs + 30 + 55, `${offered}`);
    }
  }
  // Let off short of it, or well short, and riding past it at their own pace: begun, once some way past.
  for (const m of [24, 60, 100, 300]) {
    const { sure } = offBus([[-m, 0, 10, 28], [600, 0, 4.9]]);
    const byS = (400 - m) / 10 + 28 + m / 4.9;
    assert.ok(sure !== null && sure > byS + 5 && sure < byS + 15, `${m} m short: ${sure}, by the stop at ${byS}`);
  }
});

test("a bus held at a light by its stop, or creeping on round to it: nobody is off it till it has halted there", () => {
  for (const says of [true, false]) {
    for (const [name, atS, path] of [
      ["a light 14 m short, 55 s", 98, [[-14, 0, 10, 55], [4, 0, 6, 20], [200, 0, 4.9]]],
      ["a light 25 m short, 40 s", 82, [[-25, 0, 10, 40], [0, 0, 4, 20], [200, 0, 4.9]]],
      ["a light 20 m past, 20 s, and round", 111, [[20, 25, 7, 20], [50, 25, 4], [55, -10, 4], [30, -15, 4], [0, 0, 4, 20], [200, 0, 4.9]]],
      ["a light 100 m short, then traffic at 9 mph", 75, [[-100, 0, 10, 20], [0, 0, 4, 20], [200, 0, 4.9]]],
    ] as [string, number, [number, number, number, number?][]][]) {
      const { sure } = offBus(path, says);
      assert.ok(sure !== null && sure >= atS + 10 && sure <= atS + 40, `${name}, ${says ? "" : "no "}speeds: ${sure}, at the stop ${atS}`);
    }
  }
});

test("off a bus and away at once: begun as they set off, not after half a minute", () => {
  const { sure } = offBus([[0, 0, 10, 8], [0, 400, 4.9]]);
  assert.ok(sure !== null && sure <= 40 + 8 + 12, `${sure}`);
});

test("a bus still braking a few metres before its stop has not gone by it", () => {
  // Its halt too short to be seen, the rider off it by bike.
  for (const says of [true, false]) assert.equal(offBus([[0, 0, 10, 1], [300, 0, 4.9]], says).halted, undefined);
  assert.equal(offBus([[300, 0, 10]]).halted, "no");
  // At 17 mph with no speeds, on a rough fix each 5 s: told by the fixes past the stop, some way on too.
  assert.equal(offBus([[400, 0, 7.6]], false, 5, 20).halted, "no");
});

test("a bus on ordinary GPS, still coming to its stop after a halt: nobody is off it, whatever its place wanders", () => {
  // In the queue at its bay, 45 m short, then up to it; after two lights short of it.
  for (const path of [[[-45, 0, 8, 40], [0, 0, 4, 25]], [[-95, 0, 8, 25], [-48, 0, 5, 25], [0, 0, 4, 25]]] as [number, number, number, number][][])
    assert.equal(offBus(path, true, 1, 15).sure, null, JSON.stringify(path));
  // Its place 45 m out while it stands is no leaving: it does not go.
  const leg = { bus: true, ferry: false, track: null, stops: [place(-400, 0), place(0, 0)].map((point, i) => ({ name: `${i}`, point, after_s: 60 * i })) };
  let state = OFF_TRAIN_START;
  for (let s = 1; s <= 80; s += 1) {
    const east = s <= 40 ? -400 + 10 * s : s <= 60 ? 0 : 45;
    state = offStep(leg, state, { point: place(east, 0), accuracyM: 15, speedMs: s <= 40 ? 10 : 0.3, headingDeg: null, at: s * 1000 }, true);
  }
  assert.equal(offForSure(leg, state), false);
});

test("gone by its stop to a light, and round to a bay beside it: nobody is off it 50 m on from the light; a rider let off there is, a little farther", () => {
  assert.equal(offBus([[50, 0, 10, 20], [100, 0, 5]]).sure, null);
  const { sure, ready } = offBus([[50, 0, 10, 20], [50, 200, 4.9]]);
  assert.ok(sure !== null && ready !== null && sure > ready && sure <= 45 + 20 + 25, `${ready}, ${sure}`);
  // Back by the stop from there, it is as from the stop itself.
  const back = offBus([[50, 0, 10, 12], [-200, 0, 4.9]]).sure;
  assert.ok(back !== null && back <= 45 + 12 + 10 + 12, `${back}`);
});

test("a rider who stood half a minute at the stop: begun 20 m on, not 40", () => {
  assert.ok(offBus([[0, 0, 10, 40], [0, 25, 1.3]]).sure !== null);
  assert.equal(offBus([[0, 0, 10, 8], [0, 25, 4.9]]).sure, null);
});

test("walked off between tall buildings, the speeds as rough as the places: a halt is still seen", () => {
  const leg = { bus: true, ferry: false, track: null, stops: [place(-400, 0), place(0, 0)].map((point, i) => ({ name: `${i}`, point, after_s: 60 * i })) };
  let state = OFF_TRAIN_START;
  let sure: number | null = null;
  for (let s = 1; s <= 200 && sure === null; s += 1) {
    const walkedM = Math.max(0, s - 50) * 1.3;
    const speedMs = s <= 40 ? 10 : 2.7;
    state = offStep(leg, state, { point: s <= 40 ? place(-400 + 10 * s, 0) : place(0, walkedM), accuracyM: 35, speedMs, headingDeg: null, at: s * 1000 }, true);
    if (offForSure(leg, state)) sure = s;
  }
  assert.ok(sure !== null && sure <= 125, `${sure}`);
});

test("far past the stop faster than most ride: begun, though never seen leaving a halt", () => {
  // Downhill at 17 mph from a halt too short of the fixes to tell where; a bus's pace, that ends it.
  const { sure } = offBus([[0, 0, 10, 8], [600, 0, 7.4]]);
  assert.ok(sure !== null, `${sure}`);
});

test("on rough fixes leaving takes twice as far as they may be out by; a halt 28 m short of the stop is one at it", () => {
  assert.equal(offBus([[0, 0, 10, 12], [0, 60, 4]], true, 1, 35).sure, null);
  assert.ok(offBus([[0, 0, 10, 12], [0, 90, 4]], true, 1, 35).sure !== null);
  assert.equal(offBus([[-28, 0, 10, 12]]).halted, "short");
});

test("a ferry waiting off its dock, its place wandering: nobody is off it; at the dock they are", () => {
  const leg = { bus: false, ferry: true, track: null, stops: [place(-900, 0), place(0, 0)].map((point, i) => ({ name: `${i}`, point, after_s: 60 * i })) };
  let state = OFF_TRAIN_START;
  let t = 0;
  const at = (east: number, speedMs: number) => {
    const fix = { point: place(east, 0), accuracyM: 20, speedMs, headingDeg: null, at: (t += 1) * 1000 };
    state = offStep(leg, state, fix, true);
  };
  for (let m = -400; m < -230; m += 3) at(m, 3);
  for (let i = 0; i < 15; i += 1) at(-230, 0);
  for (let i = 0; i < 10; i += 1) at(-230 - 5 * i, 1.5);
  assert.equal(offForSure(leg, state), false);
  for (let m = -280; m < 0; m += 3) at(m, 3);
  for (let i = 0; i < 20; i += 1) at(0, 0);
  assert.equal(offForSure(leg, state), false);
  for (let m = 0; m < 60; m += 4) at(m, 4);
  assert.equal(offForSure(leg, state), true);
});
