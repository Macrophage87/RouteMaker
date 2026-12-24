// The ride map's other labels, larger in a ride by the street names' share (the accessibility review, 2026-10-29).
import { test } from "node:test";
import assert from "node:assert/strict";
import { expression, latest as spec } from "@maplibre/maplibre-gl-style-spec";
import { MTB_LABEL, MTB_LABEL_LAYER_ID, PARK_NAME_LAYER_ID, PLACE_LABEL_LAYER_IDS, ROAD_LABEL, SPOT_LAYER_ID, placeLabelPaint, roadLabelPaint } from "../stressStyle.js";
import { applyRideLabelSizes, LARGE_NAME_LAYERS, RIDE_LABEL_SCALE, RIDE_SCALED_LABEL_LAYERS, scaledTextSize } from "./rideLabelSize.ts";
import { STEEP_GRADE_LAYER, steepGradeLayer } from "./steepGrades.ts";
import { MILES_LAYER, milesLayer } from "./trailMiles.ts";
import { basemapLayers } from "./mapFlavour.ts";
import { RAIL_LAYERS, railLayers } from "./railLayer.ts";
import { stopLayers } from "./transitStops.ts";
import { CLIMBS_MARKER_LAYER, climbMarkerLayer } from "./climbs.ts";

const sizeOf = (layer: Record<string, unknown>) => (layer.layout as Record<string, unknown>)["text-size"];

test("grades, mile markers, mountain-bike names and climbs go up by the street names' share (20 / 15)", () => {
  assert.equal(RIDE_LABEL_SCALE, 20 / 15);
  assert.deepEqual([...RIDE_SCALED_LABEL_LAYERS].sort(), [STEEP_GRADE_LAYER, MILES_LAYER, MTB_LABEL_LAYER_ID, CLIMBS_MARKER_LAYER, RAIL_LAYERS.names].sort());
  assert.equal(scaledTextSize(sizeOf(steepGradeLayer()), RIDE_LABEL_SCALE), 17);
  assert.equal(scaledTextSize(sizeOf(milesLayer()), RIDE_LABEL_SCALE), 16);
  assert.equal(scaledTextSize(MTB_LABEL.size, RIDE_LABEL_SCALE), 20);
  // A zoom curve keeps its stops; only its sizes go up.
  const climb = sizeOf(climbMarkerLayer()) as unknown[];
  assert.deepEqual(scaledTextSize(climb, RIDE_LABEL_SCALE), [...climb.slice(0, 4), 12, climb[5], 15]);
  assert.deepEqual(scaledTextSize(["step", ["zoom"], 10, 14, 13], 2), ["step", ["zoom"], 20, 14, 26]);
  assert.deepEqual(scaledTextSize(["get", "size"], 2), ["get", "size"], "anything else is left as it is");
});

test("the map sets them in a ride and puts each back after, as layers come and go", () => {
  // A stand-in map with the grades and a climbs' zoom curve on it; the mile markers come later.
  const sizes = new Map<string, unknown>([
    [STEEP_GRADE_LAYER, 13],
    [CLIMBS_MARKER_LAYER, sizeOf(climbMarkerLayer())],
  ]);
  let sets = 0;
  const map = {
    getPaintProperty: () => undefined,
    setPaintProperty: () => assert.fail("no halo here"),
    getLayer: (id: string) => (sizes.has(id) ? { id } : undefined),
    getLayoutProperty: (id: string) => sizes.get(id),
    setLayoutProperty: (id: string, _name: string, value: unknown) => void (sets++, sizes.set(id, value)),
  };
  const base: Record<string, unknown> = {};
  applyRideLabelSizes(map, true, base, false);
  assert.equal(sizes.get(STEEP_GRADE_LAYER), 17);
  assert.deepEqual(sizes.get(CLIMBS_MARKER_LAYER), scaledTextSize(sizeOf(climbMarkerLayer()), RIDE_LABEL_SCALE));
  // A layer that comes during the ride goes up too; the ones up already are left alone.
  sizes.set(MILES_LAYER, 12);
  sets = 0;
  applyRideLabelSizes(map, true, base, false);
  assert.equal(sizes.get(MILES_LAYER), 16);
  assert.equal(sets, 1);
  // After the ride each is back at its own size.
  applyRideLabelSizes(map, false, base, false);
  assert.deepEqual(Object.fromEntries(sizes), { [STEEP_GRADE_LAYER]: 13, [CLIMBS_MARKER_LAYER]: sizeOf(climbMarkerLayer()), [MILES_LAYER]: 12 });
});

/** The base map's, stations' and stops' name layers as the app draws them, with the switch's sizes set (`strong`) or not. */
function namedMap() {
  type Named = { id: string; layout?: Record<string, unknown>; paint?: Record<string, unknown> };
  const layers = new Map([...basemapLayers("light", true), ...railLayers(), ...stopLayers()].map((l) => [(l as Named).id, structuredClone(l) as Named]));
  const map = {
    getLayer: (id: string) => layers.get(id),
    getLayoutProperty: (id: string, name: string) => layers.get(id)!.layout![name],
    setLayoutProperty: (id: string, name: string, value: unknown) => void (layers.get(id)!.layout![name] = value),
    getPaintProperty: (id: string, name: string) => layers.get(id)!.paint![name],
    setPaintProperty: (id: string, name: string, value: unknown) => void (layers.get(id)!.paint![name] = value),
  };
  const size = (id: string, zoom: number, properties: Record<string, unknown> = {}) => {
    const compiled = expression.createPropertyExpression(layers.get(id)!.layout!["text-size"] as never, "layout", spec.layout_symbol["text-size"] as never);
    if (compiled.result !== "success") throw new Error(`${id}: ${JSON.stringify(compiled.value)}`);
    return (compiled.value as { evaluate(g: object, f: object): number }).evaluate({ zoom }, { type: 1, properties });
  };
  return { map, layers, size };
}

// The low vision check of 2026-12-24: no name grew with the accessibility switch.
test("the accessibility switch makes every name a third larger out of a ride, neighborhoods 14 px or more, and its halo with it", () => {
  const { map, layers, size } = namedMap();
  const before = structuredClone([...layers.values()]);
  const base: Record<string, unknown> = {};
  applyRideLabelSizes(map, false, base, true);
  for (const zoom of [8, 11, 12, 12.5, 13, 15, 17]) {
    const hood = size("places_subplace", zoom);
    const town = size("places_locality", zoom);
    const large = size("places_locality", zoom, { population_rank: 10 });
    assert.ok(hood >= 14 && town >= 17 && large >= town, `zoom ${zoom}: ${hood}, ${town}, ${large}`);
    assert.equal(size(SPOT_LAYER_ID, zoom), town);
    assert.ok(size(PARK_NAME_LAYER_ID, zoom) >= 18);
  }
  assert.equal(size(RAIL_LAYERS.names, 13), 24);
  assert.equal(size("transit-stop-names", 13, { kind: "marc" }), 24);
  assert.equal(size("pois", 15), ROAD_LABEL.rideSize);
  assert.equal(size("roads_shields", 15), 12, "the route numbers stay quiet (the owner, 2026-11-04)");
  for (const id of [...LARGE_NAME_LAYERS, RAIL_LAYERS.names].filter((id) => layers.has(id))) {
    const halo = layers.get(id)!.paint!["text-halo-width"] as number;
    const was = before.find((l) => l.id === id)!.paint!["text-halo-width"] as number;
    assert.ok(PLACE_LABEL_LAYER_IDS.includes(id) ? halo === placeLabelPaint(id, true)["text-halo-width"] : halo > was, `${id} ${halo}`);
    // MapLibre draws a halo up to a quarter of the text's size.
    for (const zoom of [12, 15, 18]) assert.ok(halo <= size(id, zoom) / 4, `${id} halo ${halo} at ${size(id, zoom)} px`);
  }
  assert.ok(roadLabelPaint(true)["text-halo-width"] <= ROAD_LABEL.rideSize / 4);
  // A ride has its own sizes, and the switch turned off puts everything back.
  applyRideLabelSizes(map, true, base, true);
  assert.equal(size(RAIL_LAYERS.names, 13), 24);
  assert.equal(size("places_subplace", 12), 11);
  assert.equal(size("pois", 15), ROAD_LABEL.size);
  applyRideLabelSizes(map, false, base, false);
  assert.deepEqual([...layers.values()], before);
});
