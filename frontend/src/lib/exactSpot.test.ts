// Plan's "Exact spot" (Stephen 2026-12-14: "We should prefer the bike infrastructure, but there needs to be a mechanism
// to force a point"): the mark lives on a point's pair and travels in the link (`ex=`, as the connector
// writes it), a saved route, a kept route's key, a stand-in's request and a ride left going.
import { test } from "node:test";
import assert from "node:assert/strict";
import { routeRequestBody, type RouteResponse } from "./api.ts";
import { startDials, type Dials } from "./dials.ts";
import type { LonLat } from "./geo.ts";
import { decodePlan, encodePlan } from "./planHash.ts";
import { VIA_MARKS, ViaMarks, decodeExact, exactIndices } from "./pointKinds.ts";
import { planSave } from "./savedRoutes.ts";
import { keptPlanKey } from "./offlineRoutes.ts";
import { askedKey, savedOpening } from "./standIn.ts";
import { keepLeftRide, leftRide } from "./rideResume.ts";

const route = { geometry: { type: "LineString", coordinates: [[-77.05, 38.889], [-77.007, 38.898]] }, distance_m: 4000 } as unknown as RouteResponse;

test("the link's ex= holds the exact ends by index, as the connector writes it, and reads back", () => {
  const points: LonLat[] = [VIA_MARKS.exact([-77.05, 38.889]), [-77.02, 38.9], VIA_MARKS.exact([-77.007, 38.898])];
  const hash = encodePlan(points, "default", startDials("default"));
  assert.match(hash, /[#&]ex=0,2(&|$)/, "commas bare, sorted, as mcp/routemaker_mcp.py writes `ex=`");
  assert.deepEqual(decodePlan(hash).exact, [0, 2]);
  // The end alone; none at all writes no field, and an older link has none.
  const endOnly: LonLat[] = [[-77.05, 38.889], VIA_MARKS.exact([-77.007, 38.898])];
  assert.deepEqual(decodePlan(encodePlan(endOnly, "default", startDials("default"))).exact, [1]);
  assert.doesNotMatch(encodePlan([[-77.05, 38.889], [-77.007, 38.898]], "default", startDials("default")), /ex=/);
  assert.deepEqual(decodePlan("#p=-77.05000,38.88900;-77.00700,38.89800&preset=default").exact, []);
  // A via pinned too (Stephen 2026-12-14: "Exact spot to pin, given that there's now an override"), on a loop as well.
  const via: LonLat[] = [points[0], VIA_MARKS.exact(VIA_MARKS.via([-77.02, 38.9])), points[2]];
  const withVia = encodePlan(via, "default", { ...startDials("default"), loop: true });
  assert.match(withVia, /[#&]ex=0,1,2(&|$)/);
  assert.deepEqual(decodePlan(withVia).exact, [0, 1, 2]);
});

test("a link's ex= keeps the plan's points only, each once, in order", () => {
  assert.deepEqual(decodeExact("0,2", 3), [0, 2]);
  assert.deepEqual(decodeExact("2,0,0,1,9,x", 3), [0, 1, 2], "a point past the end and junk are left out");
  assert.deepEqual(decodeExact("0", 1), [0]);
  assert.deepEqual(decodeExact("", 3), []);
  assert.deepEqual(decodeExact(null, 3), []);
});

test("the mark stays on its point: Reverse, a move or a kind switch keep it; a toggle is a new pair", () => {
  const marks = new ViaMarks();
  const start = marks.exact([-77.05, 38.889]);
  const end: LonLat = [-77.007, 38.898];
  assert.deepEqual(exactIndices([start, end], marks.isExact), [0]);
  assert.deepEqual(exactIndices([end, start], marks.isExact), [1], "reversed: the same place, now the end");
  assert.equal(marks.isExact(marks.moved(start, [-77.051, 38.889])), true);
  const off = marks.withExact(start, false);
  assert.notEqual(off, start);
  assert.equal(marks.isExact(off), false);
  assert.equal(marks.isExact(start), true, "the old pair is unchanged, for Undo");
  const named = marks.named([-77.0, 38.9], "Home");
  const on = marks.withExact(named, true);
  assert.equal(marks.isExact(on), true);
  assert.equal(marks.nameOf(on), "Home", "every other mark kept");
});

test("a saved route keeps the exact ends in its link, and opens with them", () => {
  const points: LonLat[] = [[-77.05, 38.889], [-77.02, 38.9], VIA_MARKS.exact([-77.007, 38.898])];
  const body = planSave("Commute", route, points, "default", startDials("default"));
  assert.match(body.inputs.hash, /[#&]ex=2(&|$)/);
  const opened = savedOpening(body.inputs.hash);
  assert.deepEqual(opened.plan.exact, [2]);
  assert.equal(VIA_MARKS.isExact(opened.plan.points[2]), true, "marked on the opened pairs");
  // Its quiet requests (today's directions and today's map) ask for that end exactly too.
  assert.deepEqual((JSON.parse(routeRequestBody(opened.plan.points, opened.plan.preset, opened.asked)) as { exact_points?: number[] }).exact_points, [2]);
  // Its key is the page's plan's key: the stand-in answers that plan, and not the same plan without the mark.
  assert.equal(opened.key, keptPlanKey(points, "default", startDials("default"), []));
  assert.notEqual(opened.key, keptPlanKey([points[0], points[1], [-77.007, 38.898]], "default", startDials("default"), []));
});

test("the request a stand-in answers changes with the mark", () => {
  const dials: Dials = startDials("default");
  const plain: LonLat[] = [[-77.05, 38.889], [-77.007, 38.898]];
  const exact: LonLat[] = [plain[0], VIA_MARKS.exact([-77.007, 38.898])];
  const asked = JSON.parse(askedKey(exact, "default", dials, [], [])) as { exact_points?: number[] };
  assert.deepEqual(asked.exact_points, [1]);
  assert.notEqual(askedKey(plain, "default", dials, [], []), askedKey(exact, "default", dials, [], []));
});

test("a ride left going comes back with its exact end, so Resume's re-plans keep it", () => {
  const items = new Map<string, string>();
  const store = { getItem: (k: string) => items.get(k) ?? null, setItem: (k: string, v: string) => void items.set(k, v), removeItem: (k: string) => void items.delete(k) };
  const marks = new ViaMarks();
  const points: LonLat[] = [[-77.05, 38.889], marks.exact([-77.007, 38.898])];
  keepLeftRide({ route, points, loop: false, preset: "default", dials: startDials("default"), fixed: false }, marks, 1000, store);
  const back = new ViaMarks();
  const left = leftRide(back, 2000, store);
  assert.ok(left);
  assert.equal(back.isExact(left.points[1]), true);
  assert.equal(back.isExact(left.points[0]), false);
});
