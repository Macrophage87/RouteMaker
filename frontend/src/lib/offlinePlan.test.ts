// Go with no signal (lib/offlinePlan.ts): a new route planned on the phone over a kept fallback map.
// Synthetic networks only, never a ride.
import { test, beforeEach } from "node:test";
import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { gzipSync } from "node:zlib";
import type { LonLat } from "./geo.ts";
import { CORRIDOR_GRAPH_VERSION, GRAPH_DEG, type CorridorGraph } from "./offlineRouter.ts";
import {
  OFFLINE_ROUTE_SAID,
  forgetOfflinePlan,
  offlinePlannable,
  planOffline,
  planOn,
  releaseOfflinePack,
  watchPlanner,
} from "./offlinePlan.ts";
import { plannerReachable } from "./plannerOut.ts";
import { packForPlan } from "./openPacks.ts";
import { downloadPack, fetchPackList, keptPacks, type PackStore } from "./regionPack.ts";

const items = new Map<string, string>();
Object.defineProperty(globalThis, "localStorage", {
  configurable: true,
  value: {
    getItem: (k: string) => items.get(k) ?? null,
    setItem: (k: string, v: string) => void items.set(k, v),
    removeItem: (k: string) => void items.delete(k),
  },
});
beforeEach(() => {
  items.clear();
  forgetOfflinePlan();
});

const LAT = 38.9;
const LON = -77.0;
const at = (eastM: number, northM: number): LonLat => [LON + eastM / (111_195 * Math.cos((LAT * Math.PI) / 180)), LAT + northM / 111_195];

/** Streets 200 m apart, `cols` x `rows`, LTS 1 except where `level` says; Row N east-west, Col N north-south. */
function grid(cols: number, rows: number, level: (from: number, to: number) => number = () => 2): CorridorGraph {
  const nodes: number[] = [];
  const id = (c: number, r: number) => r * cols + c;
  for (let r = 0; r < rows; r++) for (let c = 0; c < cols; c++) {
    const p = at(c * 200, r * 200);
    nodes.push(Math.round(p[0] / GRAPH_DEG), Math.round(p[1] / GRAPH_DEG));
  }
  const names: string[] = [];
  const name = (n: string) => (names.includes(n) ? names.indexOf(n) : names.push(n) - 1);
  const edges: number[] = [];
  for (let r = 0; r < rows; r++) for (let c = 0; c < cols; c++) {
    if (c + 1 < cols) edges.push(id(c, r), id(c + 1, r), 200, level(id(c, r), id(c + 1, r)), 0, name(`Row ${r}`));
    if (r + 1 < rows) edges.push(id(c, r), id(c, r + 1), 200, level(id(c, r), id(c, r + 1)), 0, name(`Col ${c}`));
  }
  return { v: CORRIDOR_GRAPH_VERSION, nodes, edges, names };
}

const FACTORS = [1, 1, 1, 1, 1.2, 1.5, 2, 3, 4, 6, 12];
const NO_DIALS = { loop: undefined, targetDistanceM: undefined };

test("planned on the phone only from place to place, never a loop or a trip with a timetable", () => {
  const two = [at(0, 0), at(400, 400)];
  assert.equal(offlinePlannable("default", NO_DIALS, two), true);
  assert.equal(offlinePlannable("bike-transit", NO_DIALS, two), true, "to a station only, which planOffline checks");
  assert.equal(offlinePlannable("bikeshare", NO_DIALS, two), true);
  assert.equal(offlinePlannable("bikeshare", { ...NO_DIALS, party: 2 }, two), false, "one rider");
  assert.equal(offlinePlannable("bikeshare", NO_DIALS, [...two, at(0, 0)]), false, "no stops");
  assert.equal(offlinePlannable("bikeshare-transit", NO_DIALS, two), false);
  assert.equal(offlinePlannable("default", { loop: true }, two), false, "a loop is shaped by the server");
  assert.equal(offlinePlannable("default", { targetDistanceM: 20000 }, two), false);
  assert.equal(offlinePlannable("default", NO_DIALS, [at(0, 0)]), false);
});

test("a route with a stop: legs end at the stop, turns are said, and the stress line is the levels ridden", () => {
  // Col 2 from Row 0 to Row 1 is LTS 3.5 (level 7).
  const g = grid(5, 4, (a, b) => (a === 2 && b === 7 ? 7 : 2));
  const route = planOn(g, FACTORS, [at(0, 0), at(400, 200), at(800, 600)], "default");
  assert.ok(route);
  assert.equal(route.offline, true);
  assert.equal(route.phone_plan, true, "the whole of it, not only a way back");
  assert.equal(route.preset, "default");
  assert.equal(route.leg_ends?.length, 2);
  const coords = route.geometry.coordinates;
  const stop = coords[route.leg_ends![0]];
  assert.ok(Math.abs(stop[0] - at(400, 200)[0]) < 1e-5 && Math.abs(stop[1] - at(400, 200)[1]) < 1e-5, "first leg ends at the stop");
  assert.ok(Math.abs(route.distance_m - 1400) < 3, `${route.distance_m}`);
  assert.ok(route.duration_s > 0);
  // The description: each leg sets off on a street ("Continue on ..."), then says each turn.
  assert.ok(route.description);
  assert.equal(route.description[0].turn, null);
  assert.equal(route.description[0].street, "Row 0");
  assert.ok(route.description.filter((d) => d.turn !== null).length >= 2);
  assert.ok(route.description.every((d, i) => i === 0 || d.from_m >= route.description![i - 1].from_m), "in order along the route");
  // The spans cover the line, in order, whole levels unless a half step.
  const spans = route.stress_spans ?? [];
  assert.equal(spans[0].from_m, 0);
  assert.ok(Math.abs(spans[spans.length - 1].to_m - route.distance_m) < 1e-6);
  for (let i = 1; i < spans.length; i++) assert.ok(Math.abs(spans[i].from_m - spans[i - 1].to_m) < 1e-6);
  const total = Object.values(route.stress_m).reduce((a, b) => a + (b ?? 0), 0);
  assert.ok(Math.abs(total - route.distance_m) < 1e-6);
});

test("a half step is drawn as its lower level and a half; Avoid as level 5", () => {
  const g = grid(3, 1, () => 9);
  const route = planOn(g, FACTORS, [at(0, 0), at(400, 0)], "default");
  assert.ok(route);
  assert.deepEqual(
    route.stress_spans?.map((s) => [s.tier, s.half === true]),
    [[4, true]],
  );
  const avoid = planOn(grid(3, 1, () => 10), FACTORS, [at(0, 0), at(400, 0)], "default");
  assert.deepEqual(avoid?.stress_spans?.map((s) => [s.tier, s.half === true]), [[5, false]]);
});

test("no way to a point: no route (the rider is told the planner cannot be reached, as before)", () => {
  assert.equal(planOn(grid(3, 3), FACTORS, [at(0, 0), at(9000, 9000)], "default"), null);
});

// ---- From a kept map --------------------------------------------------------------------------------------------

const GRAPH = grid(6, 6);
const GZ = gzipSync(JSON.stringify(GRAPH));
const SHA = createHash("sha256").update(GZ).digest("hex");
const AREA: [number, number][] = [
  [-77.01, 38.89],
  [-76.98, 38.89],
  [-76.98, 38.92],
  [-77.01, 38.92],
  [-77.01, 38.89],
];
const LISTED = {
  build_id: "20261201T000000Z",
  level_factor: FACTORS,
  box: [-78, 38, -76, 40],
  packs: [{ id: "dc-nova", name: "Washington and Northern Virginia", bytes: GZ.byteLength, sha256: SHA, url: "/offline-packs/p/dc-nova.json.gz", area: { shape: [[AREA]], far: false }, replaces: [] }],
};

function memoryStore(): PackStore & { gets: number } {
  const bytes = new Map<string, ArrayBuffer>();
  const store = {
    gets: 0,
    put: async (key: string, b: ArrayBuffer) => void bytes.set(key, b),
    get: async (key: string) => {
      store.gets++;
      return bytes.get(key) ?? null;
    },
    delete: async (key: string) => void bytes.delete(key),
  };
  return store;
}

async function keep(listed: object = LISTED): Promise<ReturnType<typeof memoryStore>> {
  const list = await fetchPackList(async () => new Response(JSON.stringify(listed)));
  assert.ok(list);
  const store = memoryStore();
  const served = (async () => new Response(GZ)) as unknown as typeof fetch;
  assert.equal(await downloadPack(list.packs[0], list, served, store), "kept");
  return store;
}

test("with no map kept, nothing is planned on the phone", async () => {
  assert.equal(await planOffline([at(0, 0), at(600, 600)], "default", NO_DIALS, memoryStore()), null);
});

test("with the area's map kept, Go's plan is found on the phone, once: asked again, the same route without a search", async () => {
  const store = await keep();
  const points = [at(0, 0), at(600, 600)];
  assert.equal(packForPlan(points), "dc-nova");
  const route = await planOffline(points, "default", NO_DIALS, store);
  assert.ok(route);
  assert.equal(route.offline, true);
  assert.ok(Math.abs(route.distance_m - 1200) < 3);
  const again = await planOffline(points, "default", NO_DIALS, store);
  assert.equal(again, route);
  assert.equal(store.gets, 1, "the map opened once");
  // Let go (the planner answered): opened again the next time a plan needs it.
  releaseOfflinePack();
  await planOffline([at(0, 0), at(800, 600)], "default", NO_DIALS, store);
  assert.equal(store.gets, 2);
});

test("a plan reaching outside the kept area, or a ride type the phone does not plan, is not planned on the phone", async () => {
  const store = await keep();
  // 5 km east: outside the area's outline.
  assert.equal(packForPlan([at(0, 0), at(5000, 0)]), null);
  assert.equal(await planOffline([at(0, 0), at(5000, 0)], "default", NO_DIALS, store), null);
  assert.equal(await planOffline([at(0, 0), at(600, 600)], "bike-transit", NO_DIALS, store), null);
});

test("the planner is called back only when /healthz answers, and never throws", async () => {
  assert.equal(await plannerReachable((async () => new Response("ok")) as unknown as typeof fetch), true);
  assert.equal(await plannerReachable((async () => new Response("degraded", { status: 503 })) as unknown as typeof fetch), false);
  assert.equal(
    await plannerReachable((async () => {
      throw new TypeError("Failed to fetch");
    }) as unknown as typeof fetch),
    false,
  );
  // A Wi-Fi sign-in page answers for everything.
  assert.equal(await plannerReachable((async () => new Response("<html>Sign in</html>")) as unknown as typeof fetch), false);
  // A request that never answers is given up on.
  const hang = ((_: string, init?: RequestInit) =>
    new Promise((_resolve, reject) => init?.signal?.addEventListener("abort", () => reject(new DOMException("aborted", "AbortError"))))) as unknown as typeof fetch;
  assert.equal(await plannerReachable(hang, 20), false);
});

test("the line says it is the phone's route, and rougher, whatever put the planner out of reach", () => {
  assert.match(OFFLINE_ROUTE_SAID, /^Planned on this phone/);
  assert.doesNotMatch(OFFLINE_ROUTE_SAID, /signal/);
});

test("each ride type is planned at its own prices; a map kept without them plans only Default", async () => {
  // Row 0 is LTS 4 (level 8), row 1 calm: Default prices LTS 4 as calm and rides straight along row 0; Novice's steep
  // LTS 4 price sends it round by row 1 (800 m, not 400 m).
  const busy = grid(3, 2, (from, to) => (from < 3 && to < 3 ? 8 : 2));
  const gz = gzipSync(JSON.stringify(busy));
  const flat = FACTORS.map(() => 1);
  const steep = flat.map((f, level) => (level === 8 ? 10 : f));
  const listed = (extra: object) => ({
    ...LISTED,
    level_factor: flat,
    ...extra,
    packs: [{ ...LISTED.packs[0], bytes: gz.byteLength, sha256: createHash("sha256").update(gz).digest("hex") }],
  });
  const keepBusy = async (extra: object) => {
    const list = await fetchPackList(async () => new Response(JSON.stringify(listed(extra))));
    assert.ok(list);
    const store = memoryStore();
    assert.equal(await downloadPack(list.packs[0], list, (async () => new Response(gz)) as unknown as typeof fetch, store), "kept");
    return store;
  };
  const points = [at(0, 0), at(400, 0)];
  // Kept before the list carried each ride type's prices: Novice is not planned at Default's.
  let store = await keepBusy({});
  assert.ok(Math.abs((await planOffline(points, "default", NO_DIALS, store))!.distance_m - 400) < 3);
  assert.equal(await planOffline(points, "novice", NO_DIALS, store), null);
  forgetOfflinePlan();
  // Kept with them: Novice at its own prices goes round the busy row.
  store = await keepBusy({ level_factors: { default: flat, novice: steep } });
  assert.ok(Math.abs((await planOffline(points, "novice", NO_DIALS, store))!.distance_m - 800) < 3);
  // The stress slider moved from Novice's start: not planned on the phone (its prices would be wrong).
  assert.equal(await planOffline(points, "novice", { ...NO_DIALS, stress: 99 }, store), null);
});

test("a map kept before the prices came gets them from the same map's list", async () => {
  await keep();
  assert.equal(keptPacks()[0].levelFactors, undefined);
  await fetchPackList(async () => new Response(JSON.stringify({ ...LISTED, level_factors: { novice: FACTORS } })));
  assert.deepEqual(keptPacks()[0].levelFactors, { novice: FACTORS });
  // Another map's list leaves it alone.
  items.clear();
  await keep();
  await fetchPackList(async () => new Response(JSON.stringify({ ...LISTED, build_id: "20261301T000000Z", level_factors: { novice: FACTORS } })));
  assert.equal(keptPacks()[0].levelFactors, undefined);
});

test("the planner is asked again quietly: less and less often while it answers but cannot plan, and still after it is back", async () => {
  const had = Object.getOwnPropertyDescriptor(globalThis, "window");
  Object.defineProperty(globalThis, "window", { configurable: true, value: new EventTarget() });
  const error = (kind: "router-down" | "no-route", status: number) => ({ ok: false as const, error: { kind, status, title: "", message: "" } });
  const at: number[] = [];
  let backs = 0;
  let answer: ReturnType<typeof error> = error("router-down", 502);
  let there = false;
  const stop = watchPlanner(async () => (at.push(performance.now()), answer), () => void backs++, async () => there, 20);
  const wait = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms));
  await wait(90);
  assert.equal(at.length, 0, "our server out of reach: the plan is not asked for");
  there = true;
  await wait(260);
  assert.ok(at.length >= 2 && at.length <= 4, `${at.length} asked, each gap twice the last`);
  assert.equal(backs, 0);
  // The planner working, even to refuse the plan: its word is taken.
  answer = error("no-route", 422);
  window.dispatchEvent(new Event("online"));
  window.dispatchEvent(new Event("online"));
  await wait(30);
  assert.ok(backs >= 1);
  assert.equal(new Set(at.slice(-backs).map((t) => Math.floor(t))).size, backs, "never two at once, however often the signal comes and goes");
  await wait(60);
  assert.ok(backs >= 2, "checked on, should the plan asked for again fail");
  stop();
  const last = at.length;
  await wait(60);
  assert.equal(at.length, last);
  if (had) Object.defineProperty(globalThis, "window", had);
  else delete (globalThis as { window?: unknown }).window;
});
