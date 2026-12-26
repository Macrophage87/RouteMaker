import { strict as assert } from "node:assert";
import { test } from "node:test";
import { createExpression } from "@maplibre/maplibre-gl-style-spec";
import {
  BLAZE_BAND, ROUTE_BLAZE_LAYER, ROUTE_BLAZE_RIM_LAYER, ROUTE_TRAIL_LAYER_IDS, ROUTE_TRAIL_SIGN_LAYER,
  ROUTE_BLAZE_SOURCE, ROUTE_TRAIL_SOURCE, ROUTE_BAND_LAYER_ID, addRouteBand, addRouteTrails, setRouteTrails,
  routeBlazeFeatures, routeBlazeLayers, routeTrailFeatures, routeTrailLayers,
} from "./routeTrailLayers.ts";
import { BLAZE_LABEL, MTB_ATV_EDGE, MTB_SIGN, closeIn, contrastRatio, mtbSignImage, setAccessibility } from "../stressStyle.js";
import { paintAt } from "../testSupport/paintAt.ts";
import { ROUTE_BAND_WIDTH, ROUTE_LINE_WIDTH } from "./routeColours.ts";
import { setRouteSections } from "./mapGlue.ts";
import { focusedOpacity } from "./legFocus.ts";

// Stephen, 2026-11-07, of the ribbon's trail colours and rocks: "Put that on the main track too", "and map, makes it
// easy to tell you're on a mtb trail".
const route = {
  geometry: { type: "LineString" as const, coordinates: [[-77, 38.9], [-77, 38.91], [-77, 38.92]] as [number, number][] },
  distance_m: 2224,
  stress_spans: [{ from_m: 0, to_m: 2224, tier: 1, facility: "path" as const }],
  trail_levels: [
    { from_m: 0, to_m: 1112, level: 3 },
    { from_m: 1112, to_m: 2224, level: 0 },
    { from_m: 100, to_m: 200, level: 9 },
  ],
};

test("each trail stretch is a line along the route in its trail's color, unrated in the unrated trails' brown", () => {
  const { features } = routeTrailFeatures(route as never);
  assert.deepEqual(
    features.map((f) => [f.properties.level, f.properties.color]),
    [
      [3, "#1c1917"],
      [0, "#7a5536"],
    ],
  );
  const first = features[0]!.geometry.coordinates;
  assert.ok(Math.abs(first[0]![1] - 38.9) < 1e-6 && Math.abs(first[first.length - 1]![1] - 38.91) < 1e-4);
  assert.deepEqual(routeTrailFeatures(null).features, []);
  assert.deepEqual(routeTrailFeatures({ ...route, trail_levels: null } as never).features, []);
});

test("a trail is a solid line in its color with the map's own signs along it, and no stones", () => {
  const [edge, line, signs, ...rest] = routeTrailLayers() as { id: string; type: string; layout: Record<string, unknown>; paint: Record<string, unknown> }[];
  assert.deepEqual([edge!.id, line!.id, signs!.id, rest.length], [...ROUTE_TRAIL_LAYER_IDS, 0]);
  assert.deepEqual([line!.paint["line-color"], line!.paint["line-width"], line!.paint["line-dasharray"]], [["get", "color"], closeIn(ROUTE_LINE_WIDTH), undefined]);
  // Its white edge shows past it on both sides, so a red trail with a red blaze still reads.
  assert.equal(paintAt(edge as never, "line-color", {}, 14), "#ffffff");
  assert.equal(paintAt(edge as never, "line-color", { atv: true }, 14), MTB_ATV_EDGE);
  for (const zoom of [14, 18]) assert.ok((paintAt(edge as never, "line-width", {}, zoom) as number) >= (paintAt(line as never, "line-width", {}, zoom) as number) + 2);
  assert.equal(signs!.type, "symbol");
  assert.deepEqual(signs!.layout["icon-image"], mtbSignImage());
  assert.deepEqual(signs!.layout["symbol-spacing"], MTB_SIGN.spacing);
  // The signs' image is picked by the tiles' own property, absent on an unrated trail.
  assert.deepEqual(routeTrailFeatures(route as never).features.map((f) => f.properties.mtb_level), [3, undefined]);
});

// The owner, 2026-12-26: "For shared ATV trails ... have that white be a caution yellow".
test("the part of a trail shared with ATVs carries `atv`, as its hazard on the route says; the rest, and another hazard, do not", () => {
  const hazards = [{ from_m: 400, to_m: 1500, kinds: ["atv"] }, { from_m: 0, to_m: 300, kinds: ["cobbles"] }];
  const { features } = routeTrailFeatures({ ...route, trail_levels: route.trail_levels.slice(0, 2), road_hazards: hazards } as never);
  const metres = (at: [number, number]) => Math.round(((at[1] - 38.9) / 0.02) * 2224);
  assert.deepEqual(
    features.map((f) => [metres(f.geometry.coordinates[0]!), metres(f.geometry.coordinates.at(-1)!), f.properties.level, f.properties.atv]),
    [
      [0, 400, 3, undefined],
      [400, 1112, 3, true],
      [1112, 1500, 0, true],
      [1500, 2224, 0, undefined],
    ],
  );
});

test("the trail's color stops at an Avoid section, whose magenta stays (#1025 review)", () => {
  const spans = [{ from_m: 0, to_m: 600, tier: 2 }, { from_m: 600, to_m: 900, tier: 5 }, { from_m: 900, to_m: 2224, tier: 1 }];
  const { features } = routeTrailFeatures({ ...route, stress_spans: spans, trail_levels: [{ from_m: 0, to_m: 2224, level: 2 }] } as never);
  assert.equal(features.length, 2);
  const lat = (m: number) => 38.9 + (0.02 * m) / 2224;
  assert.ok(Math.abs(features[0]!.geometry.coordinates.at(-1)![1] - lat(600)) < 1e-4);
  assert.ok(Math.abs(features[1]!.geometry.coordinates[0]![1] - lat(900)) < 1e-4);
});

// Stephen, 2026-12-24: "the blaze color as an underglow", "distinguish an underglow for a white blaze vs no blaze".
test("each blazed stretch is a band's line, on any trail; a color the map does not draw, or no field, is none", () => {
  const blazed = { ...route, trail_levels: [], trail_blazes: [{ from_m: 0, to_m: 1112, blaze: "white" }, { from_m: 1112, to_m: 2224, blaze: "plaid" }] };
  assert.deepEqual(routeBlazeFeatures(blazed as never).features.map((f) => f.properties.blaze), ["white"]);
  for (const none of [null, route, { ...route, trail_blazes: null }]) assert.deepEqual(routeBlazeFeatures(none as never).features, []);
});

test("a blaze leaves the band white along a bike lane, whose rails are drawn on it", () => {
  const spans = [{ from_m: 0, to_m: 600, tier: 1, facility: "path" }, { from_m: 600, to_m: 900, tier: 1, facility: "protected" }, { from_m: 900, to_m: 1200, tier: 2, facility: "lane" }, { from_m: 1200, to_m: 2224, tier: 1, facility: "none" }];
  const { features } = routeBlazeFeatures({ ...route, stress_spans: spans, trail_blazes: [{ from_m: 0, to_m: 2224, blaze: "blue" }] } as never);
  const metres = features.map((f) => [f.geometry.coordinates[0]!, f.geometry.coordinates.at(-1)!].map(([, lat]) => Math.round(((lat - 38.9) / 0.02) * 2224)));
  assert.deepEqual(metres, [[0, 600], [1200, 2224]]);
});

// Stephen, 2026-12-24: "instead, where it's white, make it the blaze color".
test("the blaze fills the route's white band inside a rim, a white blaze's rim the wider", () => {
  const [rim, blaze] = routeBlazeLayers() as { id: string; paint: Record<string, unknown> }[];
  assert.deepEqual([rim!.id, blaze!.id], [ROUTE_BLAZE_RIM_LAYER, ROUTE_BLAZE_LAYER]);
  const width = (color: string) => Number(evaluated(blaze!.paint["line-width"], "number", color));
  for (const color of ["red", "white"]) {
    const gap = evaluated(rim!.paint["line-gap-width"], "number", color);
    assert.equal(gap, width(color), "the rim is beside the blaze, not under it, so a faded leg's color is clean");
    assert.equal(Number(gap) + 2 * Number(evaluated(rim!.paint["line-width"], "number", color)), ROUTE_BAND_WIDTH);
  }
  assert.ok(width("red") < ROUTE_BAND_WIDTH && width("red") > ROUTE_LINE_WIDTH + 6);
  assert.ok(width("white") < width("red"));
});

/** A map holding the route's trail and blaze layers, recording what is set on them. */
function paintedMap() {
  const ids: readonly string[] = [...ROUTE_TRAIL_LAYER_IDS, ROUTE_BLAZE_RIM_LAYER, ROUTE_BLAZE_LAYER];
  const set: Array<[string, string, unknown]> = [];
  const record = (id: string, name: string, value: unknown) => void set.push([id, name, value]);
  const map = { getLayer: (id: string) => (ids.includes(id) ? { id } : undefined), getSource: () => undefined, setPaintProperty: record, setLayoutProperty: record };
  const values = (id: string, name: string) => set.filter(([layer, prop]) => layer === id && prop === name).map(([, , value]) => value);
  return { map, values };
}

/** A paint expression's value for a blaze. */
function evaluated(expression: unknown, type: "string" | "number", blaze: string): unknown {
  const made = createExpression(expression as never, { type } as never);
  if (made.result !== "success") throw new Error(JSON.stringify(made.value));
  return made.value.evaluate({ zoom: 14 } as never, { type: 2, properties: { blaze } } as never);
}
const colorOf = (expression: unknown, blaze: string) => String(evaluated(expression, "string", blaze));

test("every blaze the map draws has a shade, 3:1 or more on its rim, and a white blaze's rim is dark", () => {
  const [rim, blaze] = routeBlazeLayers() as { paint: Record<string, unknown> }[];
  assert.deepEqual(Object.keys(BLAZE_BAND).sort(), Object.keys(BLAZE_LABEL.light).sort());
  for (const color of Object.keys(BLAZE_BAND)) {
    const ratio = contrastRatio(colorOf(blaze!.paint["line-color"], color), colorOf(rim!.paint["line-color"], color));
    assert.ok(ratio >= (color === "white" ? 7 : 3), `${color}: ${ratio.toFixed(2)}:1`);
  }
});

test("the signs are the stronger set with Accessibility on, and the plain ones again with it off", (t) => {
  t.after(() => setAccessibility(false, { remember: false }));
  const { map, values } = paintedMap();
  setAccessibility(true, { remember: false });
  setRouteSections(map as never, route as never, false);
  setAccessibility(false, { remember: false });
  setRouteSections(map as never, route as never, false);
  assert.deepEqual(values(ROUTE_TRAIL_SIGN_LAYER, "icon-image"), [mtbSignImage(true), mtbSignImage(false)]);
  assert.notDeepEqual(mtbSignImage(true), mtbSignImage(false));
});

test("the trail lines, signs and blaze bands are faded with the route's sections: stale, and the later legs on a ride with stops", () => {
  const paint: Array<[string, string, unknown]> = [];
  const ids: readonly string[] = [...ROUTE_TRAIL_LAYER_IDS, ROUTE_BLAZE_RIM_LAYER, ROUTE_BLAZE_LAYER];
  const map = {
    getLayer: (id: string) => (ids.includes(id) ? { id } : undefined),
    getSource: () => undefined,
    setPaintProperty: (id: string, name: string, value: unknown) => void paint.push([id, name, value]),
  };
  const opacities = (id: string) => paint.filter(([layer, name]) => layer === id && (name === "line-opacity" || name === "icon-opacity")).map(([, , value]) => value);
  const focus = { fromM: 0, toM: 1112 };
  setRouteSections(map as never, route as never, false);
  setRouteSections(map as never, route as never, true);
  setRouteSections(map as never, route as never, false, undefined, focus);
  const sections = opacities("route-stress");
  assert.equal(sections.length, 3);
  assert.deepEqual(sections.slice(0, 2), [1, 0.45], "shown, then a stale route dimmed");
  assert.deepEqual(sections[2], focusedOpacity(1, focus), "the later legs faded");
  for (const id of ids) assert.deepEqual(opacities(id), sections, id);
});

/** A map that keeps what is added to it, in order, and each source's data. */
function standInMap() {
  const order: string[] = [];
  const data = new Map<string, { features: unknown[] }>();
  const images = new Set<string>();
  const map = {
    hasImage: (id: string) => images.has(id),
    addImage: (id: string) => { images.add(id); order.push("image"); },
    addSource: (id: string, source: { data: unknown }) => void data.set(id, source.data as never),
    addLayer: (layer: Record<string, unknown>) => void order.push(String(layer.id)),
    getSource: (id: string) => (data.has(id) ? { setData: (next: unknown) => void data.set(id, next as never) } : undefined),
  };
  const drawn = () => [ROUTE_TRAIL_SOURCE, ROUTE_BLAZE_SOURCE].map((id) => data.get(id)!.features.length);
  return { map, order, images, drawn };
}

test("the map draws a route's trails and blazes, a new route's in their place, and none while the route is stale", () => {
  const blazed = { ...route, trail_blazes: [{ from_m: 0, to_m: 1112, blaze: "white" }] };
  const { map, order, images, drawn } = standInMap();
  addRouteBand(map, "route", blazed as never, false);
  assert.deepEqual(order, [ROUTE_BAND_LAYER_ID, ROUTE_BLAZE_RIM_LAYER, ROUTE_BLAZE_LAYER], "the blaze over the white band, which would hide it");
  addRouteTrails(map, blazed as never, false);
  assert.deepEqual(drawn(), [2, 1], "a map made again opens with the route's");
  assert.ok(order.lastIndexOf("image") < order.indexOf(ROUTE_TRAIL_SIGN_LAYER), "the signs' images before their layer");
  assert.ok(images.has("mtb-sign-3") && images.has("mtb-sign-u"));
  setRouteTrails(map, { ...route, trail_levels: [{ from_m: 0, to_m: 500, level: 1 }] } as never, false, null);
  assert.deepEqual(drawn(), [1, 0], "the new route has one trail and no blaze");
  setRouteTrails(map, blazed as never, false, null);
  assert.deepEqual(drawn(), [2, 1]);
  setRouteTrails(map, blazed as never, true, null);
  assert.deepEqual(drawn(), [0, 0], "stale");
  setRouteTrails(map, blazed as never, false, null);
  setRouteTrails(map, null, false, null);
  assert.deepEqual(drawn(), [0, 0], "no route");
});
