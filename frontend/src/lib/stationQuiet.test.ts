import { test } from "node:test";
import assert from "node:assert/strict";
import type { LonLat } from "./geo.ts";
import type { OnwardPart } from "./onward.ts";
import { CARRIED_MS, OFF_AT_START, clearlyOff, stationOfParts, stationQuietStart, stationQuietStep, type StationQuiet } from "./stationQuiet.ts";

const STOP: LonLat = [-77, 38.9];
const north = (m: number): LonLat => [-77, 38.9 + m / 111_195];
const at = (m: number, s: number, speedMs: number | null = null, accuracyM = 8) => ({ point: north(m), accuracyM, heading: null, speedMs, at: s * 1000 });
const run = (state: StationQuiet, ...fixes: ReturnType<typeof at>[]) => fixes.reduce(stationQuietStep, state);
const start = () => stationQuietStart({ point: STOP, at: 0 });

test("a ride from anywhere but a station is never quiet", () => {
  assert.equal(run(stationQuietStart(null), at(10, 1), at(9000, 2, 25)).quiet, false);
});

test("quiet in the circle, over once a sure fix is out of it, and not back on returning", () => {
  const near = run(start(), at(0, 1, 1), at(240, 100, 4));
  assert.equal(near.quiet, true);
  assert.equal(run(near, at(400, 101, 4, 90)).quiet, true, "a rough fix does not end it");
  const out = run(near, at(260, 104, 4));
  assert.equal(out.quiet, false);
  assert.equal(out.station!.left, true);
  assert.equal(run(out, at(100, 200, 4)).quiet, false);
  assert.equal(stationQuietStart(out.station).quiet, false, "nor on Resume");
});

/** A fix a second from `m` at second `s`, going from `from` to `to` m/s over `forS` seconds; the state, and where and when it ends. */
function along(state: StationQuiet, m: number, s: number, from: number, to: number, forS: number) {
  let quietAll = true;
  for (let i = 1; i <= forS; i += 1) {
    const speed = from + ((to - from) * i) / forS;
    m += speed;
    s += 1;
    state = stationQuietStep(state, at(m, s, speed));
    quietAll &&= state.quiet;
  }
  return { state, m, s, quietAll };
}

test("carried past on the train, standing at the stop or slowing into it: quiet at speed and through its stops, over once off it", () => {
  for (const accelS of [20, 40]) {
    // Slowing in from 120 m short, 40 s at the stop, then away: at the slower one, out of the circle under 35 mph.
    const slowing = along(start(), -120, 0, 10, 0, 24);
    const stood = along(slowing.state, slowing.m, slowing.s, 0, 0, 40);
    const gone = along(stood.state, stood.m, stood.s, 0, 17, accelS);
    const riding = along(gone.state, gone.m, gone.s, 17, 25, 100);
    assert.ok(slowing.quietAll && stood.quietAll && gone.quietAll && riding.quietAll, `${accelS} s`);
    assert.equal(riding.state.station!.left, undefined, "a page reloaded on the train is as quiet");
    const next = along(riding.state, riding.m, riding.s, 25, 0, 30);
    const standing = along(next.state, next.m, next.s, 0, 0, 40);
    assert.ok(next.quietAll && standing.quietAll, "the next station");
    const on = along(standing.state, standing.m, standing.s, 0, 25, 40);
    assert.ok(on.quietAll);
    assert.equal(along(on.state, on.m, on.s, 1, 1, CARRIED_MS / 1000 + 1).state.quiet, false, "off it");
    // It only stood long: away again, quiet again.
    const long = along(on.state, on.m, on.s, 0, 0, 200);
    assert.equal(long.state.quiet, false);
    assert.equal(along(long.state, long.m, long.s, 0, 25, 40).state.quiet, true);
  }
});

test("ridden off, no speed brings the quiet back: a fast descent, or one wrong GPS speed", () => {
  const out = along(start(), 0, 0, 5, 5, 60);
  assert.equal(out.state.quiet, false);
  assert.equal(stationQuietStep(out.state, at(305, 61, 40)).quiet, false);
  assert.equal(along(out.state, out.m, out.s, 5, 19, 60).state.quiet, false);
  // Nor one wrong speed on the way out of the circle, past the fix it is on.
  const near = along(start(), 0, 0, 4, 4, 30);
  const wrong = stationQuietStep(near.state, at(200, 31, 40));
  assert.equal(stationQuietStep(wrong, at(260, 45, 4)).quiet, false);
  // Ridden for a while near the station, then down a hill out of it.
  const about = along(start(), -240, 0, 5, 5, 50);
  assert.equal(along(about.state, about.m, about.s, 5, 18, 40).state.quiet, false);
});

test("train speed is worked out where the fixes carry none, never from two rough guesses apart", () => {
  const every5 = [0, 5, 10, 15, 20, 25].map((s) => at(s * 25, s));
  assert.equal(run(start(), ...every5).quiet, true);
  assert.equal(run(start(), at(0, 0, null, 90), at(150, 6, null, 90), at(300, 60, 4)).quiet, false);
});

test("a trip that starts with a train: its line begins at the train's last stop, a bus's is no station", () => {
  const train = (bus: boolean) => [{ kind: "transit", leg: { bus, stops: [{ name: "A", point: [-77.1, 38.9], after_s: 0 }, { name: "B", point: STOP, after_s: 300 }] } }] as unknown as OnwardPart[];
  assert.deepEqual(stationOfParts(train(false), 7), { point: STOP, at: 7 });
  assert.equal(stationOfParts(train(true), 7), null);
  assert.equal(stationOfParts([{ kind: "transit", leg: { bus: false, ferry: true, stops: [{ name: "Dock", point: STOP }] } }] as unknown as Parameters<typeof stationOfParts>[0], 7), null, "a dock has no exits to choose from");
  assert.equal(stationOfParts([], 7), null);
});

test("off a bus for sure: 40 m along the ride's line, or 150 m from the stop; not while about it, nor by a rough fix", () => {
  const stop = { point: [-77, 38.9] as [number, number], at: 0, getOff: ["Get off here: K St."] };
  const fix = (northM: number, accuracyM = 8) => ({ point: [-77, 38.9 + northM / 111_195] as [number, number], accuracyM, speedMs: 4, headingDeg: null, at: 0 });
  const on = (progressM: number, off = false) => ({ off, progressM });
  const at30 = clearlyOff(stop, OFF_AT_START, on(30), fix(30));
  assert.deepEqual([at30.off, at30.fromM], [false, 30]);
  assert.equal(clearlyOff(stop, at30, on(69), fix(69)).off, false);
  assert.equal(clearlyOff(stop, at30, on(70), fix(70)).off, true);
  // Off its line, or on one planned since: only by how far they are.
  assert.equal(clearlyOff(stop, at30, on(100, true), fix(100)).off, false);
  assert.equal(clearlyOff(stop, at30, null, fix(140)).off, false);
  assert.equal(clearlyOff(stop, at30, null, fix(151)).off, true);
  assert.equal(clearlyOff(stop, at30, on(400), fix(400, 200)).off, false);
  // Begun 200 m out and coming in: not till they go from there.
  const out = clearlyOff(stop, OFF_AT_START, null, fix(200));
  assert.equal(out.off, false);
  assert.equal(clearlyOff(stop, out, null, fix(160)).off, false);
  assert.equal(clearlyOff(stop, clearlyOff(stop, out, null, fix(160)), null, fix(201)).off, true);
  // Two minutes in one place, a cafe by the stop; not a minute and a half, nor walking about.
  const later = (s: number, northM: number) => ({ ...fix(northM), at: s * 1000 });
  const sat = clearlyOff(stop, OFF_AT_START, null, later(0, 90));
  assert.equal(clearlyOff(stop, sat, null, later(90, 95)).off, false);
  assert.equal(clearlyOff(stop, sat, null, later(120, 95)).off, true);
  assert.equal(clearlyOff(stop, clearlyOff(stop, sat, null, later(60, 50)), null, later(120, 90)).off, false);
  // No circle of quiet as round a train's station.
  assert.equal(stationQuietStart(stop).quiet, false);
});
