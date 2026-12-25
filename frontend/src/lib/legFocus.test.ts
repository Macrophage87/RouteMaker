// The leg ridden now drawn over the rest (lib/legFocus.ts), and the ride's lingering and next stop (lib/navigate.ts).
import { test } from "node:test";
import assert from "node:assert/strict";
import { LATER_LEG_OPACITY, focusFeatures, focusedOpacity, focusSortKey } from "./legFocus.ts";
import { ROUTE_STRESS_SOURCE_ID, setRouteSections } from "./mapGlue.ts";
import { sectionFeatures, routeSections } from "./routeColours.ts";
import { haversineM, type LonLat } from "./geo.ts";
import { legFocusOf } from "./nearStops.ts";
import { nextStopShown, rideModel, toGo, type RideModel } from "./navigate.ts";
import { LINGER_MS, lingerStep } from "./nearStops.ts";
import type { RouteResponse } from "./api.ts";
import { quickestOrder, type StopOrderResult } from "./stopOrder.ts";

const KX = 111_195 * Math.cos((38.9 * Math.PI) / 180);
const along = (east: number, north = 0): LonLat => [-77.05 + east / KX, 38.9 + north / 111_195];
/** A 3 km line due east, a vertex every 100 m. */
const LINE: LonLat[] = Array.from({ length: 31 }, (_, i) => along(i * 100));

type Piece = { properties: { focus?: number; key?: string }; geometry: { coordinates: LonLat[] } };
const lengthOf = (c: LonLat[]) => c.slice(1).reduce((sum, p, i) => sum + haversineM(c[i], p), 0);

test("focusFeatures: the route's line cut at the leg's ends, the leg 1 and the rest 0; unchanged with no leg", () => {
  const line = { type: "Feature" as const, properties: {}, geometry: { type: "LineString", coordinates: LINE } };
  assert.equal(focusFeatures(line, LINE, null), line);
  const cut = focusFeatures(line, LINE, { fromM: 450, toM: 1250 }) as { features: Piece[] };
  assert.deepEqual(
    cut.features.map((f) => f.properties.focus),
    [0, 1, 0],
  );
  const [ridden, leg, later] = cut.features.map((f) => lengthOf(f.geometry.coordinates));
  assert.ok(Math.abs(ridden - 450) < 1 && Math.abs(leg - 800) < 1 && Math.abs(later - 1750) < 1, `${ridden} ${leg} ${later}`);
});

test("focusFeatures: stress sections keep their own properties, each placed along the route by the vertices it shares", () => {
  const spans = [
    { from_m: 0, to_m: 1050, tier: 1, facility: null },
    { from_m: 1050, to_m: 3000, tier: 3, facility: null },
  ];
  const sections = sectionFeatures(routeSections(LINE, spans as never));
  const cut = focusFeatures(sections, LINE, { fromM: 900, toM: 2000 }) as { features: Piece[] };
  const shown = cut.features.map((f) => [f.properties.key, f.properties.focus, Math.round(lengthOf(f.geometry.coordinates))]);
  const first = sections.features[0].properties.key;
  const second = sections.features[1].properties.key;
  assert.notEqual(first, second);
  assert.deepEqual(shown, [
    [first, 0, 900],
    [first, 1, Math.round(lengthOf(sections.features[0].geometry.coordinates)) - 900],
    [second, 1, 2000 - Math.round(lengthOf(sections.features[0].geometry.coordinates))],
    [second, 0, 1000],
  ]);
});

test("a route layer's opacity is its own on the leg and LATER_LEG_OPACITY of it off it; plain numbers with no leg", () => {
  assert.equal(LATER_LEG_OPACITY, 0.35);
  assert.equal(focusedOpacity(0.8, null), 0.8);
  assert.equal(focusedOpacity(0, { fromM: 0, toM: 10 }), 0);
  assert.deepEqual(focusedOpacity(0.8, { fromM: 0, toM: 10 }), ["*", 0.8, ["case", ["==", ["get", "focus"], 0], LATER_LEG_OPACITY, 1]]);
  assert.equal(focusSortKey(null), undefined);
});

test("setRouteSections with a leg: the sections drawn in pieces, the route layers faded off the leg and the leg sorted on top", () => {
  const paint: Record<string, unknown> = {};
  const layout: Record<string, unknown> = {};
  let data: { features: Piece[] } | null = null;
  const map = {
    getLayer: () => ({}),
    getSource: (id: string) => (id === ROUTE_STRESS_SOURCE_ID ? { setData: (d: never) => void (data = d) } : undefined),
    setPaintProperty: (id: string, name: string, value: unknown) => void (paint[`${id}.${name}`] = value),
    setLayoutProperty: (id: string, name: string, value: unknown) => void (layout[`${id}.${name}`] = value),
  };
  const route = { geometry: { type: "LineString", coordinates: LINE }, stress_spans: [{ from_m: 0, to_m: 3000, tier: 1, facility: null }] };
  setRouteSections(map as never, route as never, false, undefined, { fromM: 500, toM: 1500 });
  assert.deepEqual(
    data!.features.map((f) => f.properties.focus),
    [0, 1, 0],
  );
  for (const id of ["route-stress", "route-halo", "route-casing", "route-band"]) assert.ok(Array.isArray(paint[`${id}.line-opacity`]), id);
  assert.deepEqual(layout["route-stress.line-sort-key"], ["coalesce", ["get", "focus"], 1]);
  // No leg (a ride to one place, or Plan): as before.
  setRouteSections(map as never, route as never, false);
  assert.equal(data!.features.length, 1);
  assert.equal(paint["route-stress.line-opacity"], 1);
  assert.equal(layout["route-stress.line-sort-key"], undefined);
});

// ---- The ride's stops: a 4 km line due east, stops at 1, 2 and 3 km.

const STOPS = [along(0), along(1000), along(2000), along(3000), along(4000)];
function stopsModel(): RideModel {
  const coordinates = Array.from({ length: 41 }, (_, i) => along(i * 100));
  const description = [
    { kind: "stretch", from_m: 0, to_m: 4000, street: "A Street", tier: 1, facility: null, turn: null, text: "A Street" },
    ...[1, 2, 3].map((via) => ({ kind: "via", via, from_m: via * 1000, to_m: via * 1000, street: null, tier: 1, facility: null, turn: null, text: `Stop ${via}.` })),
  ];
  const route = { geometry: { type: "LineString", coordinates }, distance_m: 4000, duration_s: 800, leg_ends: [10, 20, 30, 40], description, stress_spans: [], steps: [] } as unknown as RouteResponse;
  return rideModel(route, []);
}
const noVia = () => false;

test("lingerStep: stopped off the line at a later stop for LINGER_MS counts it and says a stop was jumped; riding past does not", () => {
  const model = stopsModel();
  const near = new WeakSet<LonLat>();
  let linger = null;
  let out = { linger: null as ReturnType<typeof lingerStep>["linger"], reached: null as LonLat | null, jumped: false };
  for (let t = 0; t <= LINGER_MS; t += 3000) {
    out = lingerStep(linger, near, model, 200, STOPS, false, { point: along(3000, 10), speedMs: 0, at: t }, true, noVia);
    linger = out.linger;
  }
  assert.equal(out.reached, STOPS[3]);
  assert.equal(out.jumped, true, "stops 1 and 2 not reached");
  // Riding through at speed: the clock starts again at every fix.
  linger = null;
  let reached: LonLat | null = null;
  for (let t = 0; t <= LINGER_MS + 6000; t += 3000) {
    const step = lingerStep(linger, near, model, 200, STOPS, false, { point: along(3000, 10), speedMs: 5, at: t }, true, noVia);
    linger = step.linger;
    reached = reached ?? step.reached;
  }
  assert.equal(reached, null);
  // The end is never counted by lingering, nor a via point.
  const atEnd = lingerStep({ point: STOPS[4], since: 0 }, near, model, 200, STOPS, false, { point: along(4000), speedMs: 0, at: LINGER_MS }, true, noVia);
  assert.equal(atEnd.reached, null);
  const atVia = lingerStep({ point: STOPS[3], since: 0 }, near, model, 200, STOPS, false, { point: along(3000), speedMs: 0, at: LINGER_MS }, true, (p) => p === STOPS[3]);
  assert.equal(atVia.reached, null);
  // The next stop lingered at is no jump.
  const next = lingerStep({ point: STOPS[1], since: 0 }, near, model, 200, STOPS, false, { point: along(1000, 5), speedMs: 0, at: LINGER_MS }, true, noVia);
  assert.equal(next.reached, STOPS[1]);
  assert.equal(next.jumped, false);
});

test("the next stop is the first not reached; its leg runs from the rider; it is named, or numbered of the plan's", () => {
  const model = stopsModel();
  const near = new WeakSet<LonLat>([STOPS[1]]);
  const reached = (cue: { point?: number | null; stop?: number | null }) => near.has(STOPS[cue.point ?? cue.stop ?? 0]);
  assert.equal(toGo(model, 260).stop?.number, 1);
  assert.equal(toGo(model, 260, reached as never).stop?.number, 2);
  const leg = legFocusOf(model, 260, reached as never);
  assert.equal(leg?.fromM, 250);
  assert.ok(Math.abs((leg?.toM ?? 0) - 2000) < 1);
  assert.equal(legFocusOf(model, 3500), null, "only the end left: drawn as before");
  assert.equal(nextStopShown(2, "Union Market", 3), "Next: Union Market");
  assert.equal(nextStopShown(2, undefined, 3), "Next: Stop 2 of 3");
});

test("quickestOrder: the stops left in Best order's order, the rider first and the end last; none where nothing moves", async () => {
  const here = along(3000, 100);
  const [a, b, end] = [STOPS[1], STOPS[2], STOPS[4]];
  const answer = (order: number[]): StopOrderResult => ({ ok: true, answer: { order, changed: true, by: "straight_line", exact: true, before_s: null, after_s: null, before_m: null, after_m: null } });
  assert.deepEqual(await quickestOrder([here, a, b, end], noVia, async () => answer([0, 2, 1, 3])), [here, b, a, end]);
  assert.equal(await quickestOrder([here, a, end], noVia, async () => answer([0, 1, 2])), null, "one stop: nothing to order");
  assert.equal(await quickestOrder([here, a, b, end], noVia, async () => answer([0, 3, 1, 2])), null, "an end that moved is not taken");
  assert.equal(await quickestOrder([here, a, b, end], noVia, async () => null), null, "no answer in time");
});
