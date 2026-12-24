import { test } from "node:test";
import assert from "node:assert/strict";
import type { LonLat } from "./geo.ts";
import type { OnwardPart } from "./onward.ts";
import { CARRIED_MS, stationOfParts, stationQuietStart, stationQuietStep, type StationQuiet } from "./stationQuiet.ts";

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

test("carried past on the train: quiet at speed and through its stops, over once off it", () => {
  const riding = run(start(), at(100, 1, 25), at(2000, 80, 25));
  assert.equal(riding.quiet, true);
  assert.equal(run(riding, at(2010, 120, 0)).quiet, true, "standing at a station");
  assert.equal(run(riding, at(2010, 80 + CARRIED_MS / 1000 + 1, 1)).quiet, false);
});

test("train speed is worked out where the fixes carry none, never from two rough guesses apart", () => {
  assert.equal(run(start(), at(0, 0), at(600, 20)).quiet, true);
  assert.equal(run(start(), at(0, 0, null, 90), at(150, 6, null, 90), at(300, 60, 4)).quiet, false);
});

test("a trip that starts with a train: its line begins at the train's last stop, a bus's is no station", () => {
  const train = (bus: boolean) => [{ kind: "transit", leg: { bus, stops: [{ name: "A", point: [-77.1, 38.9], after_s: 0 }, { name: "B", point: STOP, after_s: 300 }] } }] as unknown as OnwardPart[];
  assert.deepEqual(stationOfParts(train(false), 7), { point: STOP, at: 7 });
  assert.equal(stationOfParts(train(true), 7), null);
  assert.equal(stationOfParts([], 7), null);
});
