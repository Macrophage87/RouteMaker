// On another line's train by Wi-Fi fixes alone (the owner, 2026-12-28: "On Wi-Fi positions alone, the app does not notice a Green Line
// train taken instead of a Yellow one"): two fixes wholly off the track, the second farther from it, say so; a wrong
// hotspot, and city Wi-Fi's errors on the right train, do not.
import { test } from "node:test";
import assert from "node:assert/strict";
import type { TransitStep } from "./api.ts";
import type { LonLat } from "./geo.ts";
import { onBoardLeg } from "./onBoard.ts";
import type { OnwardPart, OnwardState } from "./onward.ts";
import { missedNow, onwardStart, onwardStep } from "./onwardFollow.ts";

const GALLERY: LonLat = [-77.0219, 38.8983];
const ARCHIVES: LonLat = [-77.0219, 38.8937];
const LENFANT: LonLat = [-77.0219, 38.8848];
const PENTAGON: LonLat = [-77.0537, 38.8695];
const WATERFRONT: LonLat = [-77.0175, 38.8764];
const NAVY_YARD: LonLat = [-77.0051, 38.8765];
// The Yellow Line's way over the river.
const TRACK: LonLat[] = [GALLERY, [-77.0219, 38.896], ARCHIVES, [-77.0219, 38.889], LENFANT, [-77.0222, 38.8815], [-77.0245, 38.8795], [-77.0375, 38.8745], [-77.045, 38.871], PENTAGON];
const legOf = (coordinates: LonLat[] = TRACK, mode = "metro") =>
  onBoardLeg({ mode, system: "Metro", lines: ["Yellow Line"], toward: "Huntington", wait_s: 60, every_min: 8, coordinates, stops: [["Gallery Place", GALLERY, 0], ["Archives", ARCHIVES, 60], ["L'Enfant Plaza", LENFANT, 180], ["Pentagon", PENTAGON, 480]].map(([name, point, after_s]) => ({ name, point, after_s })) } as unknown as TransitStep)!;
const north = ([lon, lat]: LonLat, m: number): LonLat => [lon, lat + m / 111_195];

/** Fixes [seconds, place, accuracy], the clock between them; what the rider is told of a stop missed. */
function told(fixes: [number, LonLat, number][], leg = legOf()) {
  const parts = [{ kind: "transit", leg, said: "" }] as unknown as OnwardPart[];
  let state: OnwardState = onwardStart(parts, 0);
  const missed: [number, string][] = [];
  for (let t = 1; t <= fixes[fixes.length - 1][0] + 60; t += 1) {
    const f = fixes.find(([s]) => s === t);
    const out = onwardStep(parts, state, t * 1000, f ? { point: f[1], accuracyM: f[2], speedMs: null, headingDeg: null, at: t * 1000 } : null, "full");
    state = out.state;
    if (out.missed) missed.push([t, out.missed]);
  }
  return { missed, state };
}
const ABOARD: [number, LonLat, number][] = [[30, GALLERY, 80], [120, ARCHIVES, 120], [150, ARCHIVES, 90], [220, LENFANT, 100], [245, north(LENFANT, 60), 150]];

test("the Green Line for the Yellow: told at the second station off it, whatever the fixes' accuracy; back at the shared one, taken back", () => {
  const { missed, state } = told([...ABOARD, [340, WATERFRONT, 200], [450, NAVY_YARD, 280]]);
  assert.deepEqual(missed, [[450, "You may have passed L'Enfant Plaza. Get off and go back, or plan again."]]);
  assert.ok(missedNow(state));
  assert.equal(missedNow(told([...ABOARD, [340, WATERFRONT, 200], [450, NAVY_YARD, 280], [800, LENFANT, 100]]).state), null);
});

test("the wrong way from the first stop: that stop is the one named", () => {
  const { missed } = told([[30, GALLERY, 80], [180, [-77.0166, 38.9062], 150], [260, [-77.0063, 38.9075], 150]]);
  assert.match(missed[0]?.[1] ?? "", /passed Gallery Place\./);
});

test("on the right train: one hotspot 2 miles off, the same one again, or a run of them from somewhere no train could be says nothing", () => {
  const far = north(LENFANT, -3200);
  assert.deepEqual(told([...ABOARD, [270, far, 60], [340, PENTAGON, 150]]).missed, []);
  assert.deepEqual(told([...ABOARD, [270, far, 60], [295, far, 60], [320, far, 60], [345, far, 60]]).missed, []);
  assert.deepEqual(told([...ABOARD, ...[0, 1, 2, 3, 4].map((i): [number, LonLat, number] => [270 + i * 25, north(far, -i * 300), 60])]).missed, []);
});

test("a circle that reaches the track says nothing, nor do two fixes no farther apart than they may be out by", () => {
  assert.deepEqual(told([...ABOARD, [340, WATERFRONT, 400], [450, WATERFRONT, 400]]).missed, []);
  assert.deepEqual(told([...ABOARD, [340, WATERFRONT, 200], [370, north(WATERFRONT, -150), 200]]).missed, []);
});

test("a track drawn with long straight pieces, and a bus or a ferry, which have none, are not judged by it", () => {
  // Drawn straight across a bend the train really takes, 1.2 km out.
  const mid: LonLat = [-77.0, 38.95];
  const coarse: LonLat[] = [[-77.05, 38.95], [-77.0499, 38.95], mid, [-76.9501, 38.95], [-76.95, 38.95]];
  const leg = { ...legOf(coarse), stops: [0, 2, 4].map((i, k) => ({ name: `S${k}`, point: coarse[i], after_s: k * 300 })) };
  assert.deepEqual(told([[30, coarse[0], 80], [150, [-77.035, 38.957], 80], [220, [-77.025, 38.961], 80], [300, mid, 80]], leg).missed, []);
  assert.deepEqual(told([...ABOARD, [340, WATERFRONT, 200], [450, NAVY_YARD, 280]], legOf(TRACK, "bus")).missed, []);
});
