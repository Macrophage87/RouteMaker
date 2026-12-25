// Ride's End MTB (lib/mtbDone.ts; the owner, 2026-11-08): shown while a mountain-bike trail is ahead, and every
// re-plan after the press sends mtb_done, kept with the ride for a Resume.
import { test } from "node:test";
import assert from "node:assert/strict";
import { routeRequestBody } from "./api.ts";
import type { LonLat } from "./geo.ts";
import { mtbTrailAhead } from "./mtbDone.ts";
import { rideReplans } from "./rideResume.ts";

const LINE: LonLat[] = [
  [-77.05, 38.9],
  [-77.02, 38.9],
];
const TRAILS = { trail_levels: [{ from_m: 1000, to_m: 2500, level: 2 }] };

test("shown only while a mountain-bike trail is on the route ahead", () => {
  assert.equal(mtbTrailAhead(TRAILS, 0), true);
  assert.equal(mtbTrailAhead(TRAILS, 2000), true);
  assert.equal(mtbTrailAhead(TRAILS, 2600), false);
  assert.equal(mtbTrailAhead(TRAILS, null), true);
  assert.equal(mtbTrailAhead({ trail_levels: [] }, 0), false);
  assert.equal(mtbTrailAhead({ trail_levels: null }, null), false);
  assert.equal(mtbTrailAhead(null, 0), false);
});

test("a ride's re-plan after the press sends mtb_done; a plan never does", () => {
  assert.equal(JSON.parse(routeRequestBody(LINE, "mountain-bike", { rideReplan: true, mtbDone: true })).mtb_done, true);
  assert.equal(JSON.parse(routeRequestBody(LINE, "mountain-bike", { rideReplan: true })).mtb_done, undefined);
  assert.equal(JSON.parse(routeRequestBody(LINE, "mountain-bike", { mtbDone: true })).mtb_done, undefined);
});

test("kept with the ride for a Resume, and only when pressed", () => {
  assert.deepEqual(rideReplans(false, [], false, false, true), { mtbDone: true });
  assert.deepEqual(rideReplans(false, [], false, false, false), {});
});

test("a trail piece the route walks is no mountain biking to end", () => {
  const walk = (from_m: number, to_m: number) => ({ ...TRAILS, description: [{ kind: "walk", from_m, to_m }] }) as never;
  assert.equal(mtbTrailAhead(walk(1000, 2500), 0), false);
  assert.equal(mtbTrailAhead(walk(1000, 1200), 0), true);
});
