// Every plan setting survives everything that carries a plan: the link, a saved route, a shared one, a GPX file, going
// back to the ride type's settings, and each request. The plans (tests/data/full_plans.json) have every setting off its
// default; tests/test_plan_carriers.py takes the same ones through the connector. A .tsx because tsc checks those and
// leaves .test.ts out: SETTINGS must name every key of Dials, so a new setting fails `npm run build` until it is here,
// and then this test until a plan in the file has it.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync, writeFileSync } from "node:fs";
import { isDeepStrictEqual } from "node:util";
import type { RouteResponse } from "./lib/api.ts";
import { requestNeighbours, routeRequestBody } from "./lib/api.ts";
import { loopShapesBody, offersBikeLoop } from "./lib/bikeLoop.ts";
import { startDials, type Dials } from "./lib/dials.ts";
import { panelView } from "./lib/dialsPanel.ts";
import type { LonLat } from "./lib/geo.ts";
import { writeGpx } from "./lib/gpx.ts";
import { parseGpx } from "./lib/gpxParse.ts";
import { rideAfterImport } from "./lib/gpxEdit.ts";
import { planFromGpx } from "./lib/gpxPlan.ts";
import { exportOf } from "./lib/gpxText.ts";
import { requestNearest } from "./lib/nearest.ts";
import { REACH_DEFAULT, reachBody, reachOffered } from "./lib/reach.ts";
import { decodePlan, encodePlan, type Plan } from "./lib/planHash.ts";
import { VIA_MARKS, importedKinds } from "./lib/pointKinds.ts";
import type { PresetId } from "./lib/presets.ts";
import { PAGE_NOTES, type NoteIcon, type RouteNote } from "./lib/routeNotes.ts";
import { planSave } from "./lib/savedRoutes.ts";
import { newSharedId, readShared, sharedBody } from "./lib/sharedRoutes.ts";
import { choose } from "./lib/rideTypeDialog.ts";
import { savedOpening } from "./lib/standIn.ts";
import { requestStopOrder } from "./lib/stopOrder.ts";

const SETTINGS = Object.keys({
  stress: 1, hills: 1, when: 1, carrying: 1, assist: 1, trailsOff: 1, fewerTurns: 1, turnSeconds: 1, bendWeight: 1, paved: 1, avoidFerries: 1, waitWeight: 1,
  sharpTurnWeight: 1, easyMtb: 1, targetDistanceM: 1, startAt: 1, systemWeightKg: 1, ridingSpeedKmh: 1, loop: 1,
  outAndBack: 1, mtbLevel: 1, mtbPreferred: 1, atvTrails: 1, bike: 1, ending: 1, pickupStation: 1, dropoffStation: 1,
  transitOption: 1, closureBypass: 1, barrierAvoid: 1, closuresNow: 1, ice: 1, noviceLegs: 1, noviceHop: 1, rideSize: 1,
  party: 1,
  // Not avoidStations: the docks found broken on a ride under way, sent by its re-plan alone (App.tsx newPickup).
} satisfies Record<Exclude<keyof Dials, "avoidStations">, 1>);

/** Set for one trip or kept on the device: in the route request, never in a link or a file (each one's own comment in lib/dials.ts). */
const TRIP_KEYS = ["startAt", "systemWeightKg", "ridingSpeedKmh", "closureBypass", "closuresNow", "barrierAvoid", "ice", "pickupStation", "dropoffStation", "transitOption", "noviceHop"];
const TRIP_ONLY = { "this trip's, or this device's": TRIP_KEYS };
const ROUTE_ONLY = { "the route request's alone (lib/dials.ts)": ["barrierAvoid", "ice"], "private, and used by the plan alone": ["systemWeightKg"] };
const FOR_NOW = { "worked out for now, as the API does": ["startAt"] };
/** Settings a carrier leaves out on purpose, by why. A row that is no longer true fails, as a loss with no row does. */
const DROPPED: Record<string, Record<string, string[]>> = {
  link: TRIP_ONLY,
  "saved route": TRIP_ONLY,
  "shared link": TRIP_ONLY,
  // No dropoffStation: only the Rebalance Ride has it here, which the file leaves out (below).
  GPX: {
    "this trip's, or this device's": TRIP_KEYS.filter((k) => k !== "dropoffStation"),
    "a file is a new plan, without notes (App openImported)": ["notes"],
    "the file's own line has them, and Follow the file exactly rides it": ["exact", "drawn"],
    "no page says a file keeps these; a link and a saved route do": ["targetDistanceM", "rideSize", "bike", "ending", "party", "noviceLegs", "icons"],
  },
  "ride type's settings": {
    "the sliders, which it resets": ["stress", "hills", "fewerTurns", "turnSeconds", "bendWeight", "waitWeight", "sharpTurnWeight", "targetDistanceM", "rideSize"],
    "the loop goes with them (an owner's decision)": ["loop", "outAndBack"],
  },
  "new ride type": {
    "the ride type says which bike (lib/presets.ts EbikeId)": ["bike"],
    "the old ride type's own (lib/rideTypeDialog.ts choose)": ["stress", "hills", "carrying", "assist", "targetDistanceM", "mtbLevel on mountain-bike", "mtbPreferred", "atvTrails", "ending", "noviceLegs", "rideSize"],
    "kept outside the page's dials": TRIP_KEYS.filter((k) => k !== "startAt"),
  },
  "alternatives request": { "never asked for with drawn legs (App neighboursAfter)": ["drawn"] },
  "stop order request": { ...ROUTE_ONLY, ...FOR_NOW, "it orders the stops alone": ["vias", "drawn", "exact"] },
  "nearest request": { ...ROUTE_ONLY, ...FOR_NOW, "each place is a ride of its own": ["loop", "targetDistanceM", "vias", "drawn", "exact"], "ridden as Default, no docks or transit": ["bike", "ending", "pickupStation", "dropoffStation", "transitOption", "noviceLegs", "noviceHop"] },
  "loop request": { ...ROUTE_ONLY, "it makes the points and the length": ["loop", "outAndBack", "targetDistanceM", "vias", "drawn", "exact"], "the API's loop search takes none of them": ["bendWeight", "waitWeight", "sharpTurnWeight", "mtbPreferred", "atvTrails"] },
  "reach request": {
    ...ROUTE_ONLY, ...FOR_NOW,
    "rings go every way from each point": ["loop", "outAndBack", "targetDistanceM", "vias", "drawn", "exact"],
    "the API's rings take none of them": ["bendWeight", "waitWeight", "sharpTurnWeight", "easyMtb", "mtbLevel", "mtbPreferred", "atvTrails", "rideSize", "party", "ending", "pickupStation", "dropoffStation"],
    "the e-bike is Bikeshare's `assist`": ["bike on rebalance"],
  },
};
/** Losses nobody decided on. Fixed, a row has to go (the test fails until it does); decided, it moves to DROPPED. */
const KNOWN: Record<string, Record<string, string[]>> = {};

type Kept = Record<string, unknown>;
interface FullPlan { preset: PresetId; points: LonLat[]; vias: number[]; drawn: number[]; exact: number[]; names: Record<string, string>; icons: Record<string, NoteIcon>; details: Record<string, string>; notes: RouteNote[]; dials: Dials; link: string; request: Kept; nearest: Kept; loop?: Kept; reach?: Kept }
const FILE = new URL("../../tests/data/full_plans.json", import.meta.url);
const file = JSON.parse(readFileSync(FILE, "utf8")) as { answered: string[]; plans: FullPlan[] };
const PLANS = file.plans.map((p) => ({ ...{ vias: [], drawn: [], exact: [], names: {}, icons: {}, details: {}, notes: [] }, ...p }));

const numbered = <T,>(byIndex: Record<string, T>) => new Map(Object.entries(byIndex).map(([i, v]) => [Number(i), v] as const));
/** The plan's points as the page holds them, each mark on its pair. */
function onPage(p: FullPlan): LonLat[] {
  PAGE_NOTES.list = p.notes;
  const points = VIA_MARKS.nameAt(VIA_MARKS.markAt(p.points.map(([lon, lat]) => [lon, lat] as LonLat), p.vias), numbered(p.names));
  return VIA_MARKS.markExact(VIA_MARKS.markDrawn(VIA_MARKS.detailsAt(VIA_MARKS.iconAt(points, numbered(p.icons)), numbered(p.details)), p.drawn), p.exact);
}
const flat = ({ dials, ...rest }: Partial<Plan>): Kept => Object.fromEntries(Object.entries({ ...rest, ...dials }).map(([k, v]) => [k, v instanceof Map ? Object.fromEntries(v) : v]));
const wanted = ({ link: _l, request: _r, nearest: _n, loop: _o, reach: _h, ...plan }: FullPlan): Kept => flat(plan as unknown as Partial<Plan>);
/** Whether a plan's setting is off its ride type's default (a locked slider never is, Mass Ride's traffic). */
const isSet = (p: FullPlan, k: string, v: unknown) => v != null && v !== false && (typeof v !== "object" || Object.keys(v as object).length > 0) && v !== (startDials(p.preset) as unknown as Kept)[k];

/** The answer to a plan, as much of it as the page keeps. A stand-in: its dials are the request's own, so this does not see the API echoing one wrongly. */
function answer(p: FullPlan): RouteResponse {
  const dials = Object.fromEntries(file.answered.map((k) => [k, p.request[k] ?? null]));
  const line = [...p.points, p.points[0]!];
  return { preset: p.preset, distance_m: 9000, duration_s: 1800, climb_m: 50, descent_m: 50, attribution: [], geometry: { type: "LineString", coordinates: line }, dials } as unknown as RouteResponse;
}
const blank = Object.fromEntries(SETTINGS.map((k) => [k, undefined]));
const NEXT: Partial<Record<PresetId, PresetId>> = { "mountain-bike": "gravel", cargo: "tandem", trailmaxxing: "default", "mass-ride": "group-ride", bikeshare: "rebalance", "bikeshare-transit": "bikeshare", "bike-transit": "default", rebalance: "bikeshare" };
const reopened = (hash: string) => flat(savedOpening(hash).plan);

const CARRIERS: Record<string, (p: FullPlan) => Kept | null | Promise<Kept>> = {
  link: (p) => flat(decodePlan(encodePlan(onPage(p), p.preset, p.dials, p.vias, undefined, undefined, "q", p.notes))),
  "saved route": (p) => reopened(planSave("x", answer(p), onPage(p), p.preset, p.dials).inputs.hash),
  "shared link": async (p) => {
    const id = newSharedId()!;
    const { json } = sharedBody(id, planSave("x", answer(p), onPage(p), p.preset, p.dials))!;
    const kept = await readShared("", id, async () => new Response(json));
    return reopened((kept as { inputs: { hash: string } }).inputs.hash);
  },
  // A file's route needs two points: a Rebalance Ride's (one) opens as its track alone.
  GPX: (p) => {
    if (p.points.length < 2) return null;
    const opened = planFromGpx(parseGpx(writeGpx(exportOf(answer(p), p.points, p.dials.loop, [], p.vias, numbered(p.names), numbered(p.details)))));
    return flat({ points: opened.points, ...importedKinds(opened.pointNames, opened.points.length), details: new Map(opened.pointDetails), ...rideAfterImport(opened, { preset: "default", dials: startDials("default") }) });
  },
  "ride type's settings": (p) => ({ ...wanted(p), ...blank, ...panelView(p.preset, p.dials).reset }),
  "new ride type": (p) => ({ ...wanted(p), ...blank, ...choose(NEXT[p.preset]!, null, p.dials, null) }),
};

const sent = async (ask: (fetchImpl: (url: string, init: RequestInit) => Promise<Response>) => Promise<unknown>): Promise<string> => {
  let body = "";
  await ask(async (_url, init) => { body = String(init.body); return new Response("{}", { status: 500 }); });
  return body;
};
const PLACE = { id: "n1", kind: "water" as const, point: [-77.03, 38.92] as LonLat, title: "Water", details: [] };
const REQUESTS: Record<string, (p: FullPlan) => string | null | Promise<string | null>> = {
  route: (p) => routeRequestBody(onPage(p), p.preset, { dials: p.dials, vias: p.vias, straight: p.drawn }),
  alternatives: (p) => sent((fetchImpl) => requestNeighbours(onPage(p), p.preset, { dials: p.dials, vias: p.vias, fetchImpl })),
  "stop order": (p) => sent((fetchImpl) => requestStopOrder(onPage(p), p.preset, p.dials, fetchImpl)),
  nearest: (p) => sent((fetchImpl) => requestNearest(p.points[0]!, [PLACE], p.preset, p.dials, fetchImpl)),
  loop: (p) => (offersBikeLoop(p.preset) ? loopShapesBody(p.points[0]!, p.preset, p.dials, 30_000) : null),
  reach: (p) => (reachOffered(p.preset) ? JSON.stringify(reachBody(p.points, p.preset, p.dials, REACH_DEFAULT)) : null),
};

/** What each plan has and which of it was lost: "setting", or "setting on ride type" where only some plans lose it. */
class Tally {
  private readonly rows: { key: string; preset: string; lost: boolean }[] = [];
  add = (key: string, preset: string, lost: boolean) => this.rows.push({ key, preset, lost });
  /** Fails unless what was lost is exactly what the two lists say. */
  check(carrier: string) {
    const kept = new Set(this.rows.filter((r) => !r.lost).map((r) => r.key));
    const lost = [...new Set(this.rows.filter((r) => r.lost).map((r) => (kept.has(r.key) ? `${r.key} on ${r.preset}` : r.key)))];
    const listed = [DROPPED, KNOWN].flatMap((list) => Object.values(list[carrier] ?? {}).flat());
    assert.deepEqual(lost.filter((k) => !listed.includes(k)), [], `${carrier} loses these: carry them, or say in DROPPED why not`);
    assert.deepEqual(listed.filter((k) => !lost.includes(k)), [], `${carrier} carries these now: take their rows out`);
  }
}

test("the plans have every setting off its default, and their link and requests are the page's own", async () => {
  const set = new Set(PLANS.flatMap((p) => Object.entries(p.dials).filter(([k, v]) => isSet(p, k, v)).map(([k]) => k)));
  assert.deepEqual(SETTINGS.filter((k) => !set.has(k)), [], "add it to a plan's dials in tests/data/full_plans.json, then run this test with UPDATE_PLANS=1");
  const parts = Object.keys(decodePlan("")).filter((k) => k !== "dials");
  assert.deepEqual(parts.filter((k) => !PLANS.some((p) => isSet(p, k, wanted(p)[k]))), [], "add this part of a plan to one in the file");
  const made = [];
  for (const [i, p] of PLANS.entries()) {
    const body = async (name: string): Promise<Kept | undefined> => JSON.parse((await REQUESTS[name]!(p)) ?? "null") ?? undefined;
    const link = encodePlan(onPage(p), p.preset, p.dials, p.vias, undefined, undefined, "q", p.notes);
    made.push(JSON.parse(JSON.stringify({ ...file.plans[i], link, request: await body("route"), nearest: await body("nearest"), loop: await body("loop"), reach: await body("reach") })) as FullPlan);
  }
  // Only what the page makes is rewritten. A setting it no longer sends still fails below until DROPPED says why.
  if (process.env.UPDATE_PLANS) {
    const plans = made.map((p) => `    {\n${Object.entries(p).map(([k, v]) => `      ${JSON.stringify(k)}: ${JSON.stringify(v)}`).join(",\n")}\n    }`);
    writeFileSync(FILE, `{\n  "answered": ${JSON.stringify(file.answered)},\n  "plans": [\n${plans.join(",\n")}\n  ]\n}\n`);
  } else for (const [i, p] of made.entries()) assert.deepEqual(file.plans[i], p, `${p.preset}: the page's link or requests changed. If that is meant, run this test with UPDATE_PLANS=1, which rewrites them in tests/data/full_plans.json`);
});

for (const [carrier, carry] of Object.entries(CARRIERS)) {
  test(`${carrier}: every setting comes back`, async () => {
    const tally = new Tally();
    for (const p of PLANS) {
      const got = await carry(p);
      if (got === null) continue;
      for (const [k, v] of Object.entries(wanted(p))) if (isSet(p, k, v)) tally.add(k, p.preset, !isDeepStrictEqual(got[k], v));
    }
    tally.check(carrier);
  });
}

for (const [request, body] of Object.entries(REQUESTS)) {
  test(`${request} request: every setting changes what is sent`, async () => {
    const tally = new Tally();
    for (const p of PLANS) {
      const full = await body(p);
      if (full === null) continue;
      const without: [string, FullPlan][] = SETTINGS.filter((k) => isSet(p, k, (p.dials as unknown as Kept)[k])).map((k) => [k, { ...p, dials: { ...p.dials, [k]: undefined } as Dials }]);
      for (const k of ["vias", "drawn", "exact"] as const) if (p[k].length) without.push([k, { ...p, [k]: [] }]);
      for (const [k, less] of without) tally.add(k, p.preset, (await body(less)) === full);
    }
    tally.check(`${request} request`);
  });
}
