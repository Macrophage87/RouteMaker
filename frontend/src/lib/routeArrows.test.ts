// Which way the route runs (the owner, 2026-12-24): the arrows along the finished route.
import { test } from "node:test";
import assert from "node:assert/strict";
import { haversineM, type LonLat } from "./geo.ts";
import { RIDE_LABEL_LAYERS } from "./rideLabelOrder.ts";
import { ROUTE_ARROW_LAYER_IDS, routeArrowFeatures, routeArrowLayers, setRouteArrows } from "./routeArrows.ts";
import { routeMileFeatures } from "./routeMiles.ts";
import type { Units } from "./units.ts";

const NORTH_M = 111_195;
/** A point `east` and `north` meters from a spot in DC. */
const at = (east: number, north: number): LonLat => [-77 + east / (NORTH_M * Math.cos((38.9 * Math.PI) / 180)), 38.9 + north / NORTH_M];
const routeOf = (...line: LonLat[]) => ({
  geometry: { type: "LineString" as const, coordinates: line },
  distance_m: line.slice(1).reduce((sum, p, i) => sum + haversineM(line[i], p), 0),
  leg_ends: [line.length - 1],
  description: [],
});
type Route = Parameters<typeof routeArrowFeatures>[0];

/** Each set's arrows as drawn at the zoom it shows from: which way (degrees clockwise from north) and where. */
const sets = (route: Route, focus: { fromM: number; toM: number } | null = null, u: Units = "us") =>
  routeArrowLayers(false, u).map((layer, set) => {
    const mPerPx = (40_075_017 * Math.cos((38.9 * Math.PI) / 180)) / (512 * 2 ** layer.minzoom);
    return {
      px: (a: LonLat, b: LonLat) => haversineM(a, b) / mPerPx,
      arrows: routeArrowFeatures(route, focus, u)
        .features.filter((f) => f.properties.set === set)
        .map((f) => ({ way: Math.round(f.properties.turn + 90 + 360) % 360, at: f.geometry.coordinates })),
    };
  });

test("each arrow points along the line; more of them as the map comes nearer, one set at a time", () => {
  const route = routeOf(at(0, 0), at(0, 5000), at(5000, 5000));
  const counts = sets(route).map(({ arrows }) => {
    for (const a of arrows) assert.equal(a.way, a.at[0] > -77 + 1e-9 ? 90 : 0);
    return arrows.length;
  });
  assert.ok(counts[0] >= 5 && counts.every((n, i) => i === 0 || n >= counts[i - 1]) && counts.at(-1)! > 80, String(counts));
  const layers = routeArrowLayers(false, "us");
  layers.slice(1).forEach((layer, i) => assert.equal(layer.minzoom, layers[i].maxzoom));
});

test("no arrow on a mile's dot (a kilometer's in metric), a stop, a junction's mark or a hazard's", () => {
  const junction = at(0, 1207);
  const route = {
    ...routeOf(at(0, 0), at(0, 2000), at(0, 12_000)),
    leg_ends: [1, 2],
    intersections: [{ lon: junction[0], lat: junction[1] }],
    road_hazards: [{ from_m: 3900, to_m: 4100 }],
  } as unknown as NonNullable<Route>;
  for (const u of ["us", "metric"] as const) {
    const dots = routeMileFeatures(route, u).features;
    for (const { px, arrows } of sets(route, null, u)) {
      assert.ok(arrows.length > 0);
      for (const a of arrows) {
        // An arrow is about 6 px either way along the line; the small dot 5 px, the numbered one 12, a pin 14, a junction's mark 12.
        for (const dot of dots) assert.ok(px(a.at, dot.geometry.coordinates) > (dot.properties.big ? 18 : 11));
        for (const stop of [at(0, 0), at(0, 2000), at(0, 12_000)]) assert.ok(px(a.at, stop) > 20);
        for (const mark of [junction, at(0, 4000)]) assert.ok(px(a.at, mark) > 18);
      }
    }
  }
});

test("out and back on one line, both ways show, apart", () => {
  const route = routeOf(at(0, 0), at(0, 5300), at(0, 0));
  for (const { px, arrows } of sets(route).slice(2)) {
    const out = arrows.filter((a) => a.way === 0);
    const back = arrows.filter((a) => a.way === 180);
    assert.equal(out.length + back.length, arrows.length);
    assert.ok(Math.min(out.length, back.length) >= arrows.length / 4, `${out.length} out, ${back.length} back`);
    for (const a of out) for (const b of back) assert.ok(px(a.at, b.at) > 23);
  }
});

test("in a ride with stops only the leg ridden now has arrows, so a line ridden both ways shows one", () => {
  const route = routeOf(at(0, 0), at(0, 5300), at(0, 0));
  for (const { arrows } of sets(route, { fromM: 0, toM: 5300 }).slice(2)) {
    assert.ok(arrows.length > 0);
    assert.ok(arrows.every((a) => a.way === 0));
  }
});

test("a loop that crosses itself has an arrow near the crossing on each arm, once near enough to ride by", () => {
  const cross = at(0, 0);
  const route = routeOf(at(-1500, 0), at(1500, 0), at(1500, 1500), at(0, 1500), at(0, -1500));
  for (const { px, arrows } of sets(route).slice(4)) {
    const near = arrows.filter((a) => px(a.at, cross) < 120).map((a) => a.way);
    assert.deepEqual([...new Set(near)].sort(), [180, 90]);
  }
});

test("larger with the accessibility switch; the street names, over them, win their place", () => {
  const [plain, strong] = [false, true].map((on) => routeArrowLayers(on, "us")[0].layout);
  assert.ok(strong["icon-size"] > plain["icon-size"]);
  // MapLibre places the top layer first; near enough to ride by, an arrow never overlaps what is placed; it holds no place itself.
  for (const { minzoom, layout } of routeArrowLayers(false, "us")) assert.ok(layout["icon-allow-overlap"] === minzoom < 14 && layout["icon-ignore-placement"]);
  assert.ok(ROUTE_ARROW_LAYER_IDS.every((id) => !RIDE_LABEL_LAYERS.includes(id)), "a ride lifts the names over them");
});

test("no arrows for no route or a line of one point", () => {
  assert.equal(routeArrowFeatures(null).features.length, 0);
  assert.equal(routeArrowFeatures({ ...routeOf(at(0, 0), at(0, 1)), geometry: { type: "LineString", coordinates: [at(0, 0)] } }).features.length, 0);
});

test("a transit trip's later rides have arrows of their own, the train between them none", () => {
  let drawn = { features: [] as { geometry: { coordinates: LonLat } }[] };
  const map = { getSource: () => ({ setData: (data: typeof drawn) => (drawn = data) }), setLayerZoomRange() {}, setLayoutProperty() {} };
  const step = (mode: string, coordinates: LonLat[]) => ({ mode, route_line: false, coordinates, stress_spans: [{ from_m: 0, to_m: 9000, tier: 1, facility: "path" }] });
  const trip = { ...routeOf(at(0, 0), at(0, 40)), transit: { steps: [step("metro", [at(0, 40), at(9000, 40)]), step("ride", [at(9000, 40), at(9000, 3000)])] } };
  setRouteArrows(map as never, trip as never, null);
  assert.ok(drawn.features.length > 0);
  assert.ok(drawn.features.every((f) => haversineM(f.geometry.coordinates, at(9000, f.geometry.coordinates[1] < 38.9 ? 0 : (f.geometry.coordinates[1] - 38.9) * NORTH_M)) < 20));
});
