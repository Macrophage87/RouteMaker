// The Wilderness areas on the map, rendered with a stand-in map: nothing is fetched until the view reaches one, then
// they are drawn under the roads and the route, named with "No bikes", and repainted when the map turns dark.
import { afterEach, test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import type { Map as MapLibreMap } from "maplibre-gl";
import { act } from "react";
import { render } from "../testSupport/render.ts";
import { COVERAGE_BBOX, setCoverageAreas, settleCoverage, type Box } from "../lib/geo.ts";
import { ROUTE_LINE_LAYER } from "../lib/routeTrailLayers.ts";
import { BASEMAP_SOURCE_ID } from "../lib/mapStyle.ts";
import { featureFilter } from "@maplibre/maplibre-gl-style-spec";
import { PARK_NAME_LAYER_ID, parkNameLayer, setAccessibility, setDarkMap } from "../stressStyle.js";
import { NEAR_ZOOM, WILDERNESS_BOXES, Wilderness } from "./wildernessNear.ts";
import { WILDERNESS_EDGE_LAYER, WILDERNESS_LABEL_LAYER, WILDERNESS_MIN_ZOOM, WILDERNESS_SOURCE_ID, WILDERNESS_TINT_LAYER, wildernessLayers } from "./WildernessOverlay.ts";

const DATA = JSON.parse(readFileSync(new URL("../amenity-data/wilderness.json", import.meta.url), "utf8")) as { features: Array<{ properties: { name: string }; geometry: { coordinates: unknown } }> };
const SHENANDOAH = [-78.4, 38.5];
const DC = [-77.03, 38.9];
const CATSKILLS = [-74.3, 42.1];
const VIRGINIA: Box = [-79.9, 37.5, -77, 39.2];
const NEW_YORK: Box = [-79.8, 40.5, -71.8, 45.1];
settleCoverage();
const realFetch = globalThis.fetch;
afterEach(() => {
  globalThis.fetch = realFetch;
  setCoverageAreas([COVERAGE_BBOX]);
  setDarkMap(false);
  setAccessibility(false);
});

/** Answers the file with `answers` in turn (null: no signal), and counts the asks. */
function serve(...answers: Array<object | null>) {
  let asked = 0;
  globalThis.fetch = (async () => {
    const body = answers[Math.min(asked++, answers.length - 1)];
    if (body === null) throw new TypeError("Failed to fetch");
    return new Response(JSON.stringify(body));
  }) as typeof fetch;
  return () => asked;
}

interface Drawn {
  id: string;
  type?: string;
  source?: string;
  paint?: Record<string, unknown>;
  filter?: unknown;
  layout?: Record<string, unknown>;
}

/** A map 0.4 degrees across at zoom 11, wider or narrower with the zoom. */
function standInMap(at: number[], zoom: number) {
  const layers: Drawn[] = [
    { id: "water", type: "fill", source: BASEMAP_SOURCE_ID },
    { id: "roads_tunnels_other_casing", type: "line", source: BASEMAP_SOURCE_ID },
    { id: "roads_major", type: "line", source: BASEMAP_SOURCE_ID },
    { id: "stress-1", type: "line", source: "stress" },
    { id: "roads_labels_minor", type: "symbol", source: BASEMAP_SOURCE_ID },
    parkNameLayer(BASEMAP_SOURCE_ID) as Drawn,
    { id: ROUTE_LINE_LAYER, type: "line", source: "route" },
  ];
  const sources = new Map<string, unknown>();
  const moves = new Set<() => void>();
  const map = {
    getZoom: () => zoom,
    getBounds: () => {
      const half = 0.2 * 2 ** (11 - zoom);
      return { getWest: () => at[0] - half, getEast: () => at[0] + half, getSouth: () => at[1] - half, getNorth: () => at[1] + half };
    },
    getSource: (id: string) => sources.get(id),
    addSource: (id: string, source: unknown) => void sources.set(id, source),
    getStyle: () => ({ layers }),
    getLayer: (id: string) => layers.find((l) => l.id === id),
    addLayer: (layer: Drawn, before?: string) => void layers.splice(before ? layers.findIndex((l) => l.id === before) : layers.length, 0, structuredClone(layer)),
    setPaintProperty: (id: string, name: string, value: unknown) => void (layers.find((l) => l.id === id)!.paint![name] = value),
    setLayoutProperty: (id: string, name: string, value: unknown) => void (layers.find((l) => l.id === id)!.layout![name] = value),
    getFilter: (id: string) => layers.find((l) => l.id === id)!.filter,
    setFilter: (id: string, filter: unknown) => void (layers.find((l) => l.id === id)!.filter = filter),
    on: (type: string, f: () => void) => void (type === "moveend" && moves.add(f)),
    off: (_: string, f: () => void) => void moves.delete(f),
  };
  return {
    map: map as unknown as MapLibreMap,
    layers,
    named: () => ((sources.get(WILDERNESS_SOURCE_ID) as { data: typeof DATA } | undefined)?.data.features ?? []).map((f) => f.properties.name),
    order: () => layers.map((l) => l.id),
    /** Moves the map; the areas' code and file come after. */
    go: async (to: number[], z: number) => {
      [at, zoom] = [to, z];
      await act(async () => moves.forEach((f) => f()));
      await settle();
    },
  };
}
const settle = () => act(async () => void (await new Promise((done) => setTimeout(done, 20))));
const show = async (stand: ReturnType<typeof standInMap>) => {
  await render(<Wilderness getMap={() => stand.map} />);
  await settle();
};

test("nothing is fetched in a DC view, nor zoomed far out; near Shenandoah the areas are, once", async () => {
  const asked = serve(DATA);
  const stand = standInMap(DC, 11.2);
  await show(stand);
  await stand.go([-76.6, 39.3], 11);
  await stand.go(SHENANDOAH, 7);
  assert.equal(asked(), 0);
  assert.ok(!stand.order().includes(WILDERNESS_TINT_LAYER));
  await stand.go(SHENANDOAH, 10);
  assert.equal(asked(), 1);
  assert.ok(stand.order().includes(WILDERNESS_TINT_LAYER));
  await stand.go(DC, 11);
  await stand.go(SHENANDOAH, 12);
  assert.equal(asked(), 1, "kept for the visit");
});

test("an area the map does not serve yet is not drawn, though the map pans to it; once served it is", async () => {
  serve(DATA);
  setCoverageAreas([VIRGINIA]);
  const today = standInMap(CATSKILLS, 10);
  await show(today);
  assert.ok(today.named().includes("Shenandoah Wilderness"));
  assert.ok(!today.named().includes("Slide Mountain Wilderness"));
  setCoverageAreas([VIRGINIA, NEW_YORK]);
  const next = standInMap(CATSKILLS, 10);
  await show(next);
  for (const name of ["Shenandoah Wilderness", "Slide Mountain Wilderness", "High Peaks Wilderness"]) assert.ok(next.named().includes(name), name);
});

test("the tint and edge are under the roads, stress lines and route; the name gives way to the streets' names", async () => {
  serve(DATA);
  const stand = standInMap(SHENANDOAH, 11);
  await show(stand);
  assert.deepEqual(stand.order(), [
    "water",
    WILDERNESS_TINT_LAYER,
    WILDERNESS_EDGE_LAYER,
    "roads_tunnels_other_casing",
    "roads_major",
    "stress-1",
    WILDERNESS_LABEL_LAYER,
    "roads_labels_minor",
    PARK_NAME_LAYER_ID,
    ROUTE_LINE_LAYER,
  ]);
});

test("the label is the area's name over No bikes, smaller", async () => {
  serve(DATA);
  const stand = standInMap(SHENANDOAH, 11);
  await show(stand);
  const field = stand.layers.find((l) => l.id === WILDERNESS_LABEL_LAYER)!.layout!["text-field"];
  assert.deepEqual(field, ["format", ["get", "name"], {}, "\n", {}, "No bikes", { "font-scale": 0.82 }]);
  assert.ok(DATA.features.every((f) => f.properties.name.endsWith("Wilderness")));
});

test("the base map's own name of a wilderness gives way to ours; every other park keeps its name", async () => {
  serve(DATA);
  const stand = standInMap(SHENANDOAH, 11);
  await show(stand);
  const { filter } = featureFilter(stand.layers.find((l) => l.id === PARK_NAME_LAYER_ID)!.filter as never, "layers[0].filter" as never);
  const named = (name: string) => filter({ zoom: 11 } as never, { type: 1, properties: { kind: "nature_reserve", min_zoom: 9, name } } as never);
  assert.equal(named("Ramsey's Draft Wilderness"), false);
  assert.equal(named("Shenandoah National Park"), true);
  assert.equal(named("Oak Hill"), true);
});

test("the map turning dark, and the accessibility switch, repaint the areas in place", async () => {
  serve(DATA);
  const stand = standInMap(SHENANDOAH, 11);
  await show(stand);
  const paints = () => stand.layers.filter((l) => l.id.startsWith("wilderness")).map((l) => l.paint);
  assert.deepEqual(paints(), wildernessLayers(false, false).map((l) => l.paint));
  await act(async () => setDarkMap(true));
  assert.deepEqual(paints(), wildernessLayers(true, false).map((l) => l.paint));
  await act(async () => setAccessibility(true));
  assert.deepEqual(paints(), wildernessLayers(true, true).map((l) => l.paint));
  assert.equal(stand.order().filter((id) => id === WILDERNESS_TINT_LAYER).length, 1);
});

test("with no signal nothing is drawn, and the areas come once the phone is back online", async () => {
  const asked = serve(null, DATA);
  const stand = standInMap(SHENANDOAH, 11);
  await show(stand);
  assert.ok(!stand.order().includes(WILDERNESS_TINT_LAYER));
  await act(async () => void window.dispatchEvent(new Event("online")));
  await settle();
  assert.equal(asked(), 2);
  assert.ok(stand.order().includes(WILDERNESS_TINT_LAYER));
});

test("the first load's boxes hold every area in the file, and its zoom is the layers'", () => {
  assert.equal(NEAR_ZOOM, WILDERNESS_MIN_ZOOM);
  const points = (c: unknown): number[][] => (Array.isArray(c) && typeof c[0] === "number" ? [c as number[]] : (c as unknown[]).flatMap(points));
  for (const f of DATA.features) {
    const all = points(f.geometry.coordinates);
    assert.ok(WILDERNESS_BOXES.some(([w, s, e, n]) => all.every(([x, y]) => x > w && x < e && y > s && y < n)), f.properties.name);
  }
});
