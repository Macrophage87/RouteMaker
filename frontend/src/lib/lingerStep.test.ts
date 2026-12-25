// A later stop counted by lingering (nearStops.ts lingerStep) only off the planned line, never one the route rides through
// next; and a re-route's new order (stopOrder.ts quickestOrder) keeps every stop and via point not reached.
import assert from "node:assert/strict";
import { test } from "node:test";
import type { DescriptionEntry, RouteResponse } from "./api.ts";
import type { LonLat } from "./geo.ts";
import { rideModel, type RideFix } from "./navigate.ts";
import { LINGER_MS, lingerStep, type Linger } from "./nearStops.ts";
import { quickestOrder, type StopOrderResult } from "./stopOrder.ts";

const M_PER_DEG = 111_195;
const LAT = 38.9;
const KX = M_PER_DEG * Math.cos((LAT * Math.PI) / 180);

/** A point `east` and `north` metres from the origin. */
function at(east: number, north: number): LonLat {
  return [-77.05 + east / KX, LAT + north / M_PER_DEG];
}

function entry(from: number, to: number, extra: Partial<DescriptionEntry> = {}): DescriptionEntry {
  return { kind: "stretch", from_m: from, to_m: to, from_mi: from / 1609.344, to_mi: to / 1609.344, street: "A Street", tier: 1, facility: null, turn: null, text: "A Street.", ...extra };
}

/** A route along `coordinates` with a stop at each vertex in `stops` (metres along it given), the end last. */
function route(coordinates: LonLat[], stops: { vertex: number; atM: number }[], lengthM: number): RouteResponse {
  const description: DescriptionEntry[] = [entry(0, lengthM)];
  stops.forEach((s, i) => description.push({ ...entry(s.atM, s.atM), kind: "via", via: i + 1, text: `Stop ${i + 1}.` }));
  description.sort((a, b) => a.from_m - b.from_m);
  return {
    preset: "standard",
    variant: "standard",
    geometry: { type: "LineString", coordinates },
    distance_m: lengthM,
    duration_s: lengthM / 5,
    climb_m: 0,
    descent_m: 0,
    stress_m: {} as RouteResponse["stress_m"],
    attribution: [],
    leg_ends: [...stops.map((s) => s.vertex), coordinates.length - 1],
    description,
  } as RouteResponse;
}

/** Stays at `point` for 40 s, a fix a second, stopped; the last step's answer. */
function stay(step: (linger: Linger | null, fix: Pick<RideFix, "point" | "speedMs" | "at">) => ReturnType<typeof lingerStep>, point: LonLat) {
  let linger: Linger | null = null;
  let out: ReturnType<typeof lingerStep> | null = null;
  for (let s = 0; s <= LINGER_MS / 1000 + 10; s += 1) {
    out = step(linger, { point, speedMs: 0, at: 1_000_000 + s * 1000 });
    linger = out.linger;
    if (out.reached) break;
  }
  return out as ReturnType<typeof lingerStep>;
}

// Out 2 km east and back on the same street: stop 1 at the far end, stop 2 at 500 m reached on the way back (the line
// passes it at 500 m on the way out), the end at the start.
const OUT_BACK_POINTS = [at(0, 0), at(2000, 0), at(500, 10), at(0, 10)];
const outBack = () => rideModel(route([at(0, 0), at(500, 0), at(2000, 0), at(500, 10), at(0, 10)], [{ vertex: 2, atM: 2000 }, { vertex: 3, atM: 3500 }], 4000));

test("on the line, resting by a stop the route reaches later (an interval's start) does not count it", () => {
  const model = outBack();
  const near = new WeakSet<LonLat>();
  const out = stay((linger, fix) => lingerStep(linger, near, model, 500, OUT_BACK_POINTS, false, fix, false), at(500, 5));
  assert.equal(out.reached, null);
  assert.equal(out.jumped, false);
});

test("off the line by the stretch just ahead, a later stop the route rides through next is not counted either", () => {
  const model = outBack();
  const near = new WeakSet<LonLat>();
  // 40 m off the line at 450 m: the line's next 500 m passes stop 2's place.
  const out = stay((linger, fix) => lingerStep(linger, near, model, 450, OUT_BACK_POINTS, false, fix, true), at(480, 40));
  assert.equal(out.reached, null);
});

test("off the line, staying at a later stop away from the line ahead counts it, out of order; the jumped one stays", () => {
  // East 1 km to stop 1, north 800 m to stop 2, on north to the end.
  const points = [at(0, 0), at(1000, 0), at(1000, 800), at(1000, 1000)];
  const model = rideModel(route([at(0, 0), at(1000, 0), at(1000, 800), at(1000, 1000)], [{ vertex: 1, atM: 1000 }, { vertex: 2, atM: 1800 }], 2000));
  const near = new WeakSet<LonLat>();
  // Left the line at 100 m and cut across to stop 2.
  const out = stay((linger, fix) => lingerStep(linger, near, model, 100, points, false, fix, true), at(1020, 800));
  assert.equal(out.reached, points[2]);
  assert.equal(out.jumped, true, "stop 1 not reached");
  assert.equal(near.has(points[1]), false, "stop 1 is not taken as reached");
  // The same place on the line, staying: nothing.
  const onLine = stay((linger, fix) => lingerStep(linger, new WeakSet(), model, 100, points, false, fix, false), at(1020, 800));
  assert.equal(onLine.reached, null);
  // Begun off the line, it goes on through a re-route made while the rider stays (the new line starts there).
  let linger: Linger | null = null;
  let reached: LonLat | null = null;
  for (let s = 0; s <= LINGER_MS / 1000 + 2 && !reached; s += 1) {
    const step = lingerStep(linger, new WeakSet(), model, 100, points, false, { point: at(1020, 800), speedMs: 0, at: s * 1000 }, s < 8);
    linger = step.linger;
    reached = step.reached;
  }
  assert.equal(reached, points[2]);
});

const answer = (order: number[]): StopOrderResult => ({ ok: true, answer: { order, changed: true } }) as StopOrderResult;

test("a re-route's quickest order keeps every stop and via point not reached, the end last", async () => {
  const here = at(0, 0);
  const a = at(100, 0);
  const via = at(150, 0);
  const b = at(200, 0);
  const c = at(300, 0);
  const end = at(400, 0);
  const isVia = (p: LonLat) => p === via;
  const points = [here, a, via, b, c, end];
  let asked: readonly LonLat[] = [];
  const out = await quickestOrder(points, isVia, async (stops) => {
    asked = stops;
    return answer([0, 2, 1, 3, 4]);
  });
  assert.deepEqual(asked, [here, a, b, c, end], "every stop left, the via point kept out of the ask");
  assert.ok(out);
  assert.deepEqual(out, [here, b, via, a, c, end], "B first, the via point on its leg, nothing dropped");
  // An answer that would drop a stop is not taken: the plan's order stays.
  assert.equal(await quickestOrder(points, isVia, async () => answer([0, 2, 1, 4])), null);
  assert.equal(await quickestOrder(points, isVia, async () => answer([0, 2, 2, 3, 4])), null);
  // No answer: the plan's order.
  assert.equal(await quickestOrder(points, isVia, async () => null), null);
});
