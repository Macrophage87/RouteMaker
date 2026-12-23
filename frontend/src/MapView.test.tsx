// The map (MapView.tsx), rendered over a stand-in for MapLibre that loads when the test says so: the markers a rider
// sees for a route that came before the map was ready.
import { test } from "node:test";
import assert from "node:assert/strict";
import { registerHooks } from "node:module";
import { act } from "react";
import { render } from "./testSupport/render.ts";

// MapLibre needs WebGL: its Map is a stand-in that keeps sources, layers and listeners, and its Marker puts its element
// in the map's box. The labels' fonts are Vite's import.meta.glob, which Node has not.
const STAND_IN = `
export * from "maplibre-gl?real";
export const maps = [];
export class Map {
  constructor({ container }) {
    this.box = container; this.canvas = document.createElement("canvas"); this.sources = {}; this.layers = []; this.heard = {};
    maps.push(this);
    return new Proxy(this, { get: (map, name) => (name in map ? map[name] : name === "then" ? undefined : () => undefined) });
  }
  on(type, layer, run) { (this.heard[type] ??= []).push(run ?? layer); return this; }
  off(type, layer, run) { this.heard[type] = (this.heard[type] ?? []).filter((h) => h !== (run ?? layer)); return this; }
  fire(type) { for (const run of [...(this.heard[type] ?? [])]) run({ type, target: this }); }
  addControl(control) { this.box.append(control.onAdd(this)); }
  getContainer() { return this.box; }
  getCanvas() { return this.canvas; }
  getCanvasContainer() { return this.box; }
  addSource(id, source) { this.sources[id] = { ...source, setData() {} }; }
  getSource(id) { return this.sources[id]; }
  addLayer(layer) { this.layers.push(layer); }
  getLayer(id) { return this.layers.find((l) => l.id === id); }
  getLayersOrder() { return this.layers.map((l) => l.id); }
  getStyle() { return { layers: this.layers, sources: this.sources }; }
  hasImage() { return true; }
  getZoom() { return 12; }
  getBearing() { return 0; }
  getPitch() { return 0; }
  getPixelRatio() { return 1; }
  getCenter() { return { lng: -77, lat: 38.9 }; }
  getBounds() { return { getWest: () => -77.1, getSouth: () => 38.8, getEast: () => -76.9, getNorth: () => 39 }; }
  project([x, y]) { return { x: (x + 77) * 1000, y: (39 - y) * 1000 }; }
  queryRenderedFeatures() { return []; }
}
class Control { onAdd() { return document.createElement("div"); } onRemove() {} }
export { Control as NavigationControl, Control as AttributionControl, Control as ScaleControl };
export class Marker {
  constructor({ element }) { this.element = element; }
  setLngLat(at) { this.at = at; return this; }
  getLngLat() { return this.at; }
  getElement() { return this.element; }
  addTo(map) { map.getContainer().append(this.element); return this; }
  remove() { this.element.remove(); return this; }
  on() { return this; }
}
`;
registerHooks({
  resolve(specifier, context, next) {
    if (specifier === "maplibre-gl") return { url: "stand-in:maplibre-gl", shortCircuit: true };
    if (specifier === "maplibre-gl?real") return next("maplibre-gl", { ...context, parentURL: import.meta.url });
    return next(specifier, context);
  },
  load(url, context, next) {
    if (url === "stand-in:maplibre-gl") return { format: "module", source: STAND_IN, shortCircuit: true };
    if (url.endsWith("/lib/mapGlyphAssets.ts")) return { format: "module", source: "export const mapGlyphRequest = undefined;", shortCircuit: true };
    return next(url, context);
  },
});
const { MapView } = await import("./MapView.tsx");
const { maps } = (await import("maplibre-gl")) as unknown as { maps: { fire(type: string): void }[] };

const LINE = [[-77, 38.9], [-77.01, 38.91], [-77.02, 38.92]];
const ROUTE = {
  geometry: { type: "LineString", coordinates: LINE },
  distance_m: 2000, attribution: [],
  legs: [],
  bikeshare: {
    bike: "classic", summary: "", availability: "live",
    start: { kind: "dock", name: "First Dock", lon: -77, lat: 38.9, bikes: 3, docks: 4 },
    end: { kind: "dock", name: "Last Dock", lon: -77.02, lat: 38.92, bikes: 3, docks: 4 },
    legs: [], walks: [],
  },
  transit: {
    minutes: 30, scheduled: true, credits: [],
    steps: [{ mode: "rail", system: "MARC", lines: ["Penn"], to: "Union Station", coordinates: LINE }],
    departure: { system: "MARC", departs_at: "2026-12-23T12:42:00Z", source: "scheduled", spare_s: 600, point: LINE[0] },
  },
};
const LIGHT = [{ kind: "sunset", at: Date.UTC(2026, 11, 23, 21, 50), where: "during", alongM: 1000, point: LINE[1] }];

test("a route that comes before the map is ready gets its docks, transit steps, light times and departure once it is", async () => {
  const noop = () => undefined;
  const props = {
    points: [LINE[0], LINE[2]], route: ROUTE, lightMarks: LIGHT, stale: false, stressVisible: true, when: null, lineEdit: null, markerReset: 0,
    accuracy: null, junctionFocus: null, rail: { metro: false, marc: false }, federalVisible: false,
    framePadding: () => ({ top: 0, left: 0, bottom: 0, right: 0 }), onStressAvailability: noop, onMapClick: noop, onMovePoint: noop,
    onLineDrop: noop, onRemovePoint: noop, onReady: noop, onCanvasFocus: noop, onFederalStatus: noop, onStationPoint: noop,
  } as unknown as Parameters<typeof MapView>[0];
  const screen = await render(<MapView {...props} />);
  assert.equal(screen.all("img", /First Dock/).length, 0);
  await act(async () => maps[0].fire("load"));
  assert.equal(screen.all("img", /First Dock/).length, 1);
  assert.equal(screen.all("img", /Last Dock/).length, 1);
  assert.equal(screen.all("img", /Union Station/).length, 1);
  assert.equal(screen.container.querySelectorAll(".light-marker").length, 1);
  assert.match(screen.container.querySelector(".departure-label")?.textContent ?? "", /MARC/);
});
