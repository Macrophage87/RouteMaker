import assert from "node:assert/strict";
import { test } from "node:test";
import { closeIn } from "../stressStyle.js";
import { ROUTE_AVOID_LAYER_ID, ROUTE_UNPAVED_LAYER_ID } from "./mapGlue.ts";
import { ROUTE_HALO_WIDTH } from "./routeColours.ts";
import { type RouteLineMap, addRouteLine } from "./routeLine.ts";
import { ROUTE_LINE_LAYER } from "./routeTrailLayers.ts";

type Layer = { id: string; source?: string; paint?: Record<string, unknown> };

function drawn(): { layers: Layer[]; sources: Set<string> } {
  const layers: Layer[] = [];
  const sources = new Set<string>();
  const map = {
    addSource: (id: string) => void sources.add(id),
    getSource: (id: string) => (sources.has(id) ? { setData() {} } : undefined),
    addLayer: (layer: Layer, before?: string) => {
      const at = before ? layers.findIndex(({ id }) => id === before) : -1;
      layers.splice(at < 0 ? layers.length : at, 0, layer);
    },
    getLayer: (id: string) => layers.find((layer) => layer.id === id),
    hasImage: () => true,
    addImage() {},
    setPaintProperty() {},
    setLayoutProperty() {},
    setFilter() {},
  };
  addRouteLine(map as unknown as RouteLineMap, null, false);
  return { layers, sources };
}

test("the route is its casing, halo, sections, their marks, then the plain line, bottom to top", () => {
  const { layers } = drawn();
  const at = ["route-casing", "route-ring", "route-halo", "route-stress", ROUTE_UNPAVED_LAYER_ID, ROUTE_AVOID_LAYER_ID, ROUTE_LINE_LAYER].map((id) => layers.findIndex((layer) => layer.id === id));
  assert.ok(at[0] >= 0);
  assert.deepEqual(at, [...at].sort((a, b) => a - b));
});

test("each layer's source is on the map", () => {
  const { layers, sources } = drawn();
  for (const { id, source } of layers) assert.ok(source && sources.has(source), id);
});

test("the halo is each section's own color and width", () => {
  const paint = drawn().layers.find(({ id }) => id === "route-halo")?.paint;
  assert.deepEqual(paint?.["line-color"], ["get", "halo"]);
  assert.deepEqual(paint?.["line-width"], closeIn(["coalesce", ["get", "haloWidth"], ROUTE_HALO_WIDTH]));
});
