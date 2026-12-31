// The map (MapView.tsx), rendered over a stand-in for MapLibre that loads when the test says so: the markers a rider
// sees for a route that came before the map was ready, and when the accuracy circle is drawn again.
import { test, type TestContext } from "node:test";
import assert from "node:assert/strict";
import { registerHooks } from "node:module";
import { act } from "react";
import { featureFilter } from "@maplibre/maplibre-gl-style-spec";
import { click, render } from "./testSupport/render.ts";

// MapLibre needs WebGL: its Map is a stand-in that keeps sources, layers and listeners, and its Marker puts its element
// in the map's box. The labels' fonts are Vite's import.meta.glob, which Node has not.
const STAND_IN = `
import { Point } from "maplibre-gl?real";
export * from "maplibre-gl?real";
export const maps = [];
export class Map {
  constructor(options) {
    this.options = options; this.box = options.container; this.canvas = document.createElement("canvas"); this.sources = {}; this.layers = []; this.heard = {}; this.pans = [];
    maps.push(this);
    return new Proxy(this, { get: (map, name) => (name in map ? map[name] : name === "then" ? undefined : () => undefined) });
  }
  on(type, layer, run) { (this.heard[type] ??= []).push(run ?? layer); return this; }
  once(type, run) { const first = (event) => { this.off(type, first); run(event); }; return this.on(type, first); }
  off(type, layer, run) { this.heard[type] = (this.heard[type] ?? []).filter((h) => h !== (run ?? layer)); return this; }
  fire(type, event) { for (const run of [...(this.heard[type] ?? [])]) run({ type, target: this, ...event }); }
  addControl(control) { this.box.append(control.onAdd(this)); }
  getContainer() { return this.box; }
  getCanvas() { return this.canvas; }
  getCanvasContainer() { return this.box; }
  addSource(id, source) { this.sources[id] = { ...source, draws: 0, setData(data) { this.data = data; this.draws += 1; } }; }
  getSource(id) { return this.sources[id]; }
  addLayer(layer, before) { const at = this.layers.findIndex((l) => l.id === before); this.layers.splice(at < 0 ? this.layers.length : at, 0, layer); }
  getLayer(id) { return this.layers.find((l) => l.id === id); }
  getLayoutProperty(id, name) { return this.getLayer(id)?.layout?.[name]; }
  setLayoutProperty(id, name, value) { const l = this.getLayer(id); l.layout = { ...l.layout, [name]: value }; }
  getPaintProperty(id, name) { return this.getLayer(id)?.paint?.[name]; }
  setPaintProperty(id, name, value) { const l = this.getLayer(id); if (l) l.paint = { ...l.paint, [name]: value }; }
  getLayersOrder() { return this.layers.map((l) => l.id); }
  getStyle() { return { layers: this.layers, sources: this.sources }; }
  hasImage() { return true; }
  getZoom() { return this.zoom ?? 12; }
  getBearing() { return 0; }
  getPitch() { return 0; }
  getPixelRatio() { return 1; }
  getCenter() { return { lng: -77, lat: 38.9 }; }
  getBounds() { return { getWest: () => -77.1, getSouth: () => 38.8, getEast: () => -76.9, getNorth: () => 39 }; }
  project(at) { const [x, y] = Array.isArray(at) ? at : [at.lng, at.lat]; return new Point((x + 77) * 1000, (39 - y) * 1000); }
  panBy(by) { this.pans.push(by); return this; }
  // What MapLibre's own Popup reads.
  _camera = { transform: { getCoveringTilesDetailsProvider: () => ({ allowWorldCopies: () => false }), locationToScreenPoint: () => new Point(195, 10), width: 390, height: 844 } };
  get _canvasContainer() { return this.box; }
  _getUIString() { return "Close popup"; }
  queryRenderedFeatures() { return []; }
}
class Control { onAdd() { return document.createElement("div"); } onRemove() {} }
export { Control as NavigationControl, Control as AttributionControl, Control as ScaleControl };
export class Marker {
  constructor({ element }) { this.element = element; }
  setLngLat(at) { this.at = at; return this; }
  getLngLat() { return this.at; }
  getElement() { return this.element; }
  setRotation() { return this; }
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
const { afterMapDrawn } = await import("./lib/mapDrawn.ts");
const { setStopCardFrame } = await import("./app/mapOverlay.ts");
const { setAccessibility } = await import("./stressStyle.js");
const { maps, Map: StandInMap } = (await import("maplibre-gl")) as unknown as { maps: StandIn[]; Map: { prototype: any } };
interface StandIn {
  zoom?: number;
  layers: { id: string; layout?: Record<string, unknown> }[];
  pans: [number, number][];
  getLayoutProperty(id: string, name: string): unknown;
  fire(type: string, event?: object): void;
  sources: Record<string, unknown>;
  triggerRepaint?: () => void;
  getSource(id: string): { draws: number; data: { features: { geometry: { coordinates: number[][][] } }[] } };
}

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

const noop = () => undefined;
const propsWith = (over: object) =>
  ({
    points: [], route: null, lightMarks: [], stale: false, stressVisible: true, when: null, lineEdit: null, markerReset: 0,
    accuracy: null, junctionFocus: null, rail: { metro: false, marc: false }, federalVisible: false,
    framePadding: () => ({ top: 0, left: 0, bottom: 0, right: 0 }), onStressAvailability: noop, onMapClick: noop, onMovePoint: noop,
    onLineDrop: noop, onRemovePoint: noop, onReady: noop, onCanvasFocus: noop, onFederalStatus: noop, onStationPoint: noop, ...over,
  }) as unknown as Parameters<typeof MapView>[0];

test("a route that comes before the map is ready gets its docks, transit steps, light times and departure once it is", async () => {
  const props = propsWith({ points: [LINE[0], LINE[2]], route: ROUTE, lightMarks: LIGHT });
  const screen = await render(<MapView {...props} />);
  assert.equal(screen.all("img", /First Dock/).length, 0);
  await act(async () => maps[0].fire("load"));
  assert.equal(screen.all("img", /First Dock/).length, 1);
  assert.equal(screen.all("img", /Last Dock/).length, 1);
  assert.equal(screen.all("img", /Union Station/).length, 1);
  assert.equal(screen.container.querySelectorAll(".light-marker").length, 1);
  assert.match(screen.container.querySelector(".departure-label")?.textContent ?? "", /MARC/);
});

test("the map credits the plan's own bikeshare while its walks are drawn, and nothing once it is gone", async () => {
  const props = (credit: string | null) => propsWith({ route: { ...ROUTE, transit: null, bikeshare: credit && { ...ROUTE.bikeshare, credit } } });
  const screen = await render(<MapView {...props("POGOH")} />);
  const map = maps[maps.length - 1];
  await act(async () => map.fire("load"));
  // MapLibre shows a source's attribution while a layer of it is visible.
  const shown = () => [(map.sources["bikeshare-walk"] as { attribution?: string }).attribution, map.getLayoutProperty("bikeshare-walk", "visibility")];
  assert.deepEqual(shown(), ["POGOH", "visible"]);
  await screen.rerender(<MapView {...props(null)} />);
  assert.deepEqual(shown(), ["", "none"]);
});

/** The map with a transit trip of these steps, drawn: its page and its sources. */
async function tripMap(steps: object[]) {
  const route = { ...ROUTE, bikeshare: null, transit: { ...ROUTE.transit, departure: null, steps } };
  const screen = await render(<MapView {...propsWith({ points: [LINE[0], LINE[2]], route })} />);
  const map = maps[maps.length - 1];
  await act(async () => map.fire("load"));
  return { screen, drawn: (id: string) => { const data = map.getSource(id).data as unknown as { type: string; features?: { properties: { draw?: string }; geometry: { coordinates: number[][] } }[] }; return data.type === "Feature" ? [data as never] : (data.features ?? []); } };
}
const RAIL = { mode: "metro", system: "Metro", lines: ["Red Line"], to: "Metro Center", coordinates: [LINE[0], LINE[1]] };

test("Bikeshare + transit marks the docks its share bike is taken from and returned to, in order", async () => {
  const { screen } = await tripMap([
    RAIL,
    { mode: "take", lines: [], to: "Dock One", text: "Walk 1 min to the bikeshare dock at Dock One and take a classic bike.", seconds: 60, coordinates: [LINE[1], [-77.012, 38.912]] },
    { mode: "bikeshare", lines: [], to: "Dock Two", text: "Ride the bikeshare bike 13 min and dock it at Dock Two.", seconds: 780, route_line: true, coordinates: [] },
  ]);
  const docks = [...screen.container.querySelectorAll(".dock-marker")];
  assert.deepEqual(docks.map((d) => [d.querySelector(".dock-badge")?.textContent, d.classList.contains("dock-take")]), [["1", true], ["2", false]]);
  assert.match(screen.get("img", /Dock One/).getAttribute("aria-label")!, /take a classic bike/);
  assert.ok(screen.get("img", /dock it at Dock Two/));
});

test("the walk to a trip's first train is dotted as its other walks are; a ride's line, and a walk the whole way, stay solid", async () => {
  const first = (mode: string) => ({ mode, lines: [], to: "Brookland-CUA", text: "", seconds: 60, route_line: true, coordinates: [] });
  const walk = await tripMap([first("walk"), RAIL]);
  assert.deepEqual(walk.drawn("transit-trip").filter((f) => f.properties.draw === "walk").map((f) => f.geometry.coordinates), [LINE]);
  assert.equal(walk.drawn("route").length, 0);
  for (const steps of [[first("ride"), RAIL], [first("walk")]]) {
    const other = await tripMap(steps);
    assert.equal(other.drawn("transit-trip").filter((f) => f.properties.draw === "walk").length, 0);
    assert.equal(other.drawn("route").length, 1);
  }
});

/** A base map tile that did not come, as MapLibre says it. */
const lostTile = (x: number) => ({ sourceId: "protomaps", tile: { tileID: { canonical: { z: 11, x, y: 783 } } }, error: new Error("no signal") });

test("opened with no signal, where no tile comes, the map still loads and shows a kept route", async () => {
  const screen = await render(<MapView {...propsWith({})} />);
  const map = maps[maps.length - 1];
  // MapLibre says "load" only from a frame it draws, once every tile has come or failed; a failed tile asks for no frame.
  let toCome = 2, drawing = false;
  map.triggerRepaint = () => (drawing = true);
  const lose = async (x: number) => {
    toCome -= 1;
    await act(async () => map.fire("error", lostTile(x)));
    if (drawing && toCome === 0) await act(async () => map.fire("load"));
    drawing = false;
  };
  await lose(585);
  await lose(586);
  await screen.rerender(<MapView {...propsWith({ points: [LINE[0], LINE[2]], route: ROUTE })} />);
  assert.equal(screen.all("img", /First Dock/).length, 1);
});

test("a failure on a loaded map asks for a frame, as the map says it is idle only from one; a failure of drawing asks for none", async () => {
  await render(<MapView {...propsWith({})} />);
  const map = maps[maps.length - 1];
  await act(async () => map.fire("load"));
  let frames = 0;
  map.triggerRepaint = () => (frames += 1);
  await act(async () => map.fire("error", { sourceId: "protomaps", error: new Error("no signal") }));
  assert.equal(frames, 1);
  await act(async () => map.fire("error", { error: new Error("could not draw") }));
  assert.equal(frames, 1);
});

test("the base map lost with the signal is asked for again once it is back, and a map that lost nothing asks for nothing", async (t) => {
  t.mock.timers.enable({ apis: ["setTimeout"] });
  await render(<MapView {...propsWith({})} />);
  const map = maps[maps.length - 1];
  const asked: string[] = [];
  map.sources.protomaps = { url: "pmtiles:///basemap/region.pmtiles", setUrl: (url: string) => asked.push(url) };
  (map as any).refreshTiles = (source: string, tiles: { x: number }[]) => asked.push(`${source} ${tiles.map((tile) => tile.x)}`);
  await act(async () => map.fire("load"));
  const online = () => act(async () => { window.dispatchEvent(new Event("online")); t.mock.timers.tick(1); });
  await online();
  assert.deepEqual(asked, []);
  // The file itself, as the page opened.
  await act(async () => map.fire("error", { sourceId: "protomaps", error: new Error("no signal") }));
  await online();
  assert.deepEqual(asked, ["pmtiles:///basemap/region.pmtiles"]);
  await act(async () => map.fire("error", lostTile(585)));
  await act(async () => t.mock.timers.tick(60_000));
  assert.deepEqual(asked.slice(1), ["protomaps 585"]);
});

test("the background downloads wait for the map's first idle, not only its load", async () => {
  let started = 0;
  afterMapDrawn(() => (started += 1));
  await render(<MapView {...propsWith({})} />);
  const map = maps[maps.length - 1];
  await act(async () => map.fire("load"));
  assert.equal(started, 0, "its tiles are still coming");
  await act(async () => map.fire("idle"));
  assert.equal(started, 1);
  await act(async () => map.fire("idle"));
  assert.equal(started, 1, "once");
});

/** The map with an accuracy circle from the start, `move` to give it another, and the circle now on the map. */
async function circleMap(accuracy: object | null) {
  const screen = await render(<MapView {...propsWith({ accuracy })} />);
  const map = maps[maps.length - 1];
  await act(async () => map.fire("load"));
  const source = () => map.getSource("location-accuracy");
  return {
    map,
    move: (next: object | null) => screen.rerender(<MapView {...propsWith({ accuracy: next })} />),
    draws: () => source().draws,
    /** The circle's east edge (its center and radius in one figure), or null with no circle. */
    edge: () => source().data.features[0]?.geometry.coordinates[0][0][0] ?? null,
  };
}
/** A circle `northM` meters north of a spot in DC. */
const circle = (northM: number, radiusM: number) => ({ centre: [-77, 38.9 + northM / 111_195], radiusM });

test("standing still, a fix a second does not draw the accuracy circle again; a slow drift does, once it is 3 m off", async () => {
  const { move, draws } = await circleMap(circle(0, 8));
  for (const [north, radius] of [[1, 8], [0, 9], [2, 7], [0, 8]]) await move(circle(north, radius));
  assert.equal(draws(), 0);
  // Measured from the circle drawn, not from the last fix.
  for (const north of [1, 2, 2.9]) await move(circle(north, 8));
  assert.equal(draws(), 0);
  await move(circle(3.5, 8));
  assert.equal(draws(), 1);
  await move(circle(13.5, 8));
  assert.equal(draws(), 2);
});

test("from Go to Plan the accuracy circle goes, the one the map loaded with too, and comes back in Go", async () => {
  const { move, edge } = await circleMap(circle(0, 8));
  assert.notEqual(edge(), null);
  await move(null);
  assert.equal(edge(), null);
  await move(circle(0, 8));
  assert.notEqual(edge(), null);
  await move(circle(0, 0));
  assert.equal(edge(), null, "a fix with no accuracy has no circle");
  await move(circle(0, 2));
  assert.notEqual(edge(), null);
});

test("the accuracy circle is right at any zoom: a change of size too small to see from far out is drawn", async () => {
  const { map, move, draws, edge } = await circleMap(circle(0, 5));
  map.zoom = 11;
  const small = edge() as number;
  await move(circle(40, 60));
  assert.ok((edge() as number) - small > 0.0006, "60 m out, not 5");
  map.zoom = 17;
  await act(async () => map.fire("zoomend"));
  assert.equal(draws(), 1);
  await move(circle(40, 57.5));
  assert.equal(draws(), 1, "under 3 m");
  await move(circle(40, 56));
  assert.equal(draws(), 2);
});

test("the mile markers go over the route's names, its arrows under them, both under the hazard marks, and both follow the route, the size and the units", async () => {
  const layers = (await import("./lib/routeMiles.ts")).routeMileLayers();
  const { ROUTE_ARROW_LAYER_IDS } = await import("./lib/routeArrows.ts");
  const { setAccessibility } = await import("./stressStyle.js");
  const { setUnitsForTest, switchUnitsInRide } = await import("./lib/units.ts");
  const [dot, , number] = layers.map((l) => l.id);
  // Straight north, 3.1 km: 1 mile mark, 3 kilometers.
  const line = [[-77, 38.9], [-77, 38.914], [-77, 38.928]];
  const route = { geometry: { type: "LineString", coordinates: line }, distance_m: 3113, leg_ends: [2], legs: [], attribution: [] };
  const screen = await render(<MapView {...propsWith({ route })} />);
  const map = maps[maps.length - 1] as unknown as StandIn & { getLayersOrder(): string[]; getLayer(id: string): { minzoom: number; layout: Record<string, unknown> }; setLayoutProperty: unknown; setLayerZoomRange: unknown };
  const layout: Record<string, unknown> = {};
  const from: Record<string, number> = {};
  map.setLayoutProperty = (id: string, name: string, value: unknown) => (layout[`${id} ${name}`] = value);
  map.setLayerZoomRange = (id: string, min: number) => (from[id] = min);
  // The arrows' module comes on its own.
  const settle = () => act(async () => void (await new Promise((done) => setTimeout(done, 20))));
  const show = async (over: object) => {
    await screen.rerender(<MapView {...propsWith(over)} />);
    await settle();
  };
  await act(async () => map.fire("load"));
  await settle();

  const at = (id: string) => map.getLayersOrder().indexOf(id);
  assert.ok(at("route-line") < at(ROUTE_ARROW_LAYER_IDS[0]) && at(ROUTE_ARROW_LAYER_IDS.at(-1)!) < at("route-name"));
  assert.ok(at("route-name") < at(dot) && at(number) < at("route-hazard-marks"));

  const count = (id: string) => map.getSource(id).data.features.length;
  assert.equal(count("route-miles"), 1);
  const arrows = count("route-arrows");
  assert.ok(arrows > 0);
  await show({ route, stale: true });
  assert.deepEqual([count("route-miles"), count("route-arrows")], [0, 0], "none while a new route is planned");
  const shorter = { ...route, geometry: { type: "LineString", coordinates: line.slice(0, 2) }, distance_m: 1556, leg_ends: [1] };
  await show({ route: shorter });
  assert.ok(count("route-miles") === 0 && count("route-arrows") > 0 && count("route-arrows") < arrows, "the edited route's own");
  await show({ route: null });
  assert.equal(count("route-arrows"), 0);
  await show({ route });

  const sizeOf = (id: string, name: string) => (layout[`${id} ${name}`] ?? map.getLayer(id).layout[name]) as number;
  const size = () => [sizeOf(number, "text-size"), sizeOf(ROUTE_ARROW_LAYER_IDS[0], "icon-size")];
  const [text, arrow] = size();
  await act(async () => setAccessibility(true, { remember: false }));
  await settle();
  assert.ok(size()[0] > text && size()[1] > arrow, "larger with the accessibility switch");
  await act(async () => setAccessibility(false, { remember: false }));
  await settle();
  await show({ route, rideLabels: true });
  assert.ok(size()[0] > text, "a larger number in a ride");
  assert.equal(size()[1], arrow, "the arrows stay as quiet as they were");

  const miles = map.getLayer(ROUTE_ARROW_LAYER_IDS[0]).minzoom;
  await act(async () => void (await switchUnitsInRide("metric")));
  await settle();
  assert.equal(count("route-miles"), 3);
  assert.ok(from[ROUTE_ARROW_LAYER_IDS[0]] > miles, "kilometers are closer: from a nearer zoom");
  setUnitsForTest("us");
});

test("closure signs that would overlap are one with a count and a spoken name, regrouped as the zoom changes", async () => {
  const closure = (id: string, lon: number, severity = "amber") => ({
    id, source: "ddot", source_name: "DDOT", url: null, kind: "closed", severity, title: `${id} St`, road: null, when_text: "", start: null, end: null,
    effect: "none", delay_s: null, effect_text: "Routes go round it.", can_bypass: false, bypassed: false, from_m: null, to_m: null, point: [lon, 38.91], line: [],
  });
  // A potential closure's own dashed sign, and never the solid one's look for a group in force.
  const permit = { ...closure("Permit", -77.08, "red"), effect: "possible" };
  const closures = [permit, { ...permit, id: "R", point: [-77.0415, 38.91] }, closure("P", -77.043), closure("Q", -77.0425), closure("Church", -77.041, "red"), closure("Far", -77.0)];
  const screen = await render(<MapView {...propsWith({ route: { ...ROUTE, bikeshare: null, transit: null, work_zones: { closures } }, permitsOn: true })} />);
  const map = maps[maps.length - 1];
  const zoomTo = (zoom: number) =>
    act(async () => {
      map.zoom = zoom;
      map.fire("zoom");
    });
  const signs = () => [...screen.container.querySelectorAll<HTMLButtonElement>("button.closure-marker")];
  const count = (s: Element) => s.querySelector(".closure-count")?.textContent ?? "";
  const counts = () => signs().map(count).sort();
  await zoomTo(13);
  assert.deepEqual(counts(), ["", "", "4"]);
  const dashed = () => signs().filter((s) => s.querySelector('[stroke-dasharray="4 3"]'));
  assert.deepEqual(dashed().map((s) => [count(s), /^Possible closure: Permit St/.test(s.getAttribute("aria-label")!)]), [["", true]]);
  const heap = signs().find((s) => count(s) === "4")!;
  assert.match(heap.getAttribute("aria-label")!, /^4 closures here\. Road closed: Church St\./, "the worst named first");
  assert.ok(heap.classList.contains("closure-red"));
  // A small zoom, or one that changes no group, leaves every sign as it is.
  const far = signs().find((s) => count(s) === "" && /Far/.test(s.getAttribute("aria-label")!))!;
  await zoomTo(13.1);
  await zoomTo(12.8);
  assert.ok(heap.isConnected && far.isConnected);
  // Zoomed in they part, and the focus goes on with the closure it was on.
  heap.focus();
  await zoomTo(18);
  assert.deepEqual(counts(), ["", "", "", "", "", ""]);
  assert.equal(dashed().length, 2);
  assert.ok(far.isConnected && !heap.isConnected);
  assert.match(document.activeElement?.getAttribute("aria-label") ?? "", /Church St/);
});

test("a winter closure has its own sign, there only zoomed in, and zooming out leaves the focus on the map", async () => {
  const winter = (id: string, lon: number, effect: string) => ({
    id, source: "reviewer", source_name: "gaptrail.org", url: null, kind: "closed", severity: "red", winter: true, title: "Closed", road: null, when_text: "Closed through Mar 31", start: null, end: null,
    effect, delay_s: null, effect_text: "Routes go round it.", can_bypass: false, bypassed: false, from_m: null, to_m: null, point: [lon, 38.91], line: [],
  });
  const lane = { ...winter("lane", -77.3, "none"), winter: false, kind: "lane", severity: "amber", title: "Lane St" };
  const closures = [winter("far", -77.2, "none"), winter("round", -77.04, "routed_round"), lane, winter("by the lane", -77.3, "none")];
  const screen = await render(<MapView {...propsWith({ route: { ...ROUTE, bikeshare: null, transit: null, work_zones: { closures } } })} />);
  const map = maps[maps.length - 1];
  const zoomTo = (zoom: number) =>
    act(async () => {
      map.zoom = zoom;
      map.fire("zoom");
    });
  const signs = () => [...screen.container.querySelectorAll<HTMLButtonElement>("button.closure-winter")];
  await zoomTo(13.9);
  assert.equal(signs().length, 1, "only the one the route goes round");
  const kept = signs()[0];
  await zoomTo(14);
  assert.equal(signs().length, 3, "at 14 itself, though the zoom moved little");
  assert.match(signs()[0].getAttribute("aria-label")!, /^Closed for winter\./);
  const canvas = (map as unknown as { getCanvas(): HTMLCanvasElement }).getCanvas();
  canvas.tabIndex = 0;
  screen.container.append(canvas);
  const at = (n: number) => signs().find((s) => (s.querySelector(".closure-count")?.textContent ?? "1") === String(n) && s !== kept)!;
  at(1).focus();
  await zoomTo(13.95);
  assert.equal(signs().length, 1);
  assert.equal(document.activeElement, canvas, "the focus goes to the map");
  // Joined with one that stays, the focus goes on to that one's sign.
  await zoomTo(14);
  at(2).focus();
  await zoomTo(13.95);
  assert.match(document.activeElement?.getAttribute("aria-label") ?? "", /^Bike lane blocked: Lane St/);
});

test("a closure starting tomorrow has a violet clock sign, not the red barrier (Stephen, 2026-12-31)", async () => {
  const event = { id: "reviewer-57-0", source: "reviewer", source_name: "mpdc.dc.gov", url: null, kind: "closed", severity: "red", soon: "tomorrow 6:30 am", title: "L Street NW: Swearing-In Ceremony", road: null, when_text: "Closed tomorrow 6:30 am to 7 pm", start: null, end: null,
    effect: "none", delay_s: null, effect_text: "Open until then.", can_bypass: false, bypassed: false, from_m: null, to_m: null, point: [-77.023, 38.904], line: [] };
  const screen = await render(<MapView {...propsWith({ route: { ...ROUTE, bikeshare: null, transit: null, work_zones: { closures: [event] } } })} />);
  assert.equal(screen.container.querySelector("button.closure-red"), null);
  const sign = screen.container.querySelector<HTMLButtonElement>("button.closure-soon")!;
  assert.match(sign.innerHTML, /#6d28d9/);
  assert.equal(sign.querySelector(".closure-when")!.textContent, "Tomorrow 6:30 am", "when it starts, on the map itself");
  assert.match(sign.getAttribute("aria-label")!, /^Road closes tomorrow: L Street NW: Swearing-In Ceremony\. Closed tomorrow 6:30 am to 7 pm/);
  await click(sign);
  assert.match([...document.querySelectorAll(".closure-card")].at(-1)!.textContent!, /^Road closes tomorrowL Street NW: Swearing-In CeremonyClosed tomorrow 6:30 am to 7 pmOpen until then\.Source/);
});

test("a closed stretch's line has a white casing, and a winter one's line and casing come at the same zoom as its sign", async () => {
  await render(<MapView {...propsWith({})} />);
  const map = maps[maps.length - 1];
  await act(async () => map.fire("load"));
  type Line = { paint: Record<string, unknown>; filter: unknown };
  const layer = (id: string) => map.layers.find((l) => l.id === id) as unknown as Line;
  assert.equal(layer("closure-casing").paint["line-color"], "#ffffff");
  const shown = (id: string, near: number, zoom: number) => featureFilter(layer(id).filter as never, `layers[${id}].filter`).filter({ zoom } as never, { type: 2, properties: { near, maybe: 0 } } as never);
  for (const id of ["closure-casing", "closure-line"]) {
    assert.deepEqual([shown(id, 0, 12), shown(id, 1, 13), shown(id, 1, 14)], [true, false, true], id);
  }
});

test("a closure's card reads what is closed, until when, what the route does, then the source; a park notice shows its whole text", async () => {
  const closure = { id: "a", source: "ddot", source_name: "DDOT", url: "https://ddot.dc.gov/", kind: "closed", severity: "red", title: "Church St: closed", road: null, when_text: "Closed through Dec 28", start: null, end: null,
    effect: "routed_round", delay_s: 240, effect_text: "Detour adds about 4 min", can_bypass: true, bypassed: false, from_m: null, to_m: null, point: [-77.04, 38.91], line: [] };
  const rest = "Check the park's calendar for changes to ranger programs and locations.";
  const notice = { id: "n", source: "nps", source_name: "NPS alerts", title: "Beach Drive closure", text: `Beach Drive is closed until Jan 4. ${rest}`, url: null, area: "rocr", area_name: "Rock Creek Park", point: [-77.05, 38.94], category: null, when_text: "Posted Dec 20" };
  const screen = await render(<MapView {...propsWith({ route: { ...ROUTE, bikeshare: null, transit: null, work_zones: { closures: [closure], notices: [notice] } } })} />);
  const card = async (selector: string) => {
    await click(screen.container.querySelector<HTMLButtonElement>(selector)!);
    const all = document.querySelectorAll(".closure-card");
    return all[all.length - 1];
  };
  // Its box is at the map's corner here (no layout), so the map moves to bring it clear (popupFit.test.tsx has the sizes).
  const map = maps[maps.length - 1];
  setStopCardFrame({ padding: () => ({ top: 80, left: 0, bottom: 0, right: 0 }), instant: () => true });
  const road = await card("button.closure-red");
  setStopCardFrame(null);
  assert.equal(map.pans[0]?.[1], -8);
  assert.deepEqual([...road.children].map((e) => e.textContent), ["Road closed through Dec 28", "Church St", "Detour adds about 4 min", "Source: DDOT", "Route through anyway"]);
  const park = await card("button.closure-park");
  assert.ok([...park.children].some((e) => e.textContent === `Beach Drive is closed until Jan 4. ${rest}`));
  // Several on one spot: their titles, each opening its whole text.
  await screen.rerender(<MapView {...propsWith({ route: { ...ROUTE, bikeshare: null, transit: null, work_zones: { closures: [], notices: [notice, { ...notice, id: "m", title: "Nature Center closed", text: rest }] } } })} />);
  const folds = [...(await card("button.closure-park")).querySelectorAll("li > details")] as HTMLDetailsElement[];
  assert.deepEqual(folds.map((fold) => [fold.open, fold.querySelector("summary")!.textContent]), [[false, "Beach Drive closure"], [false, "Nature Center closed"]]);
  assert.ok(folds[0].textContent!.includes(`Beach Drive is closed until Jan 4. ${rest}`));
  assert.match(folds[0].textContent!, /Source: NPS alerts/);
});

test("the accessibility switch, turned with the map open, makes the names larger at once and back; a ride keeps its own sizes", async () => {
  const screen = await render(<MapView {...propsWith({ rideLabels: false })} />);
  const map = maps[maps.length - 1];
  // The base map's own layers and the stress overlay come with their tiles, which the stand-in does not draw.
  for (const [id, size] of [["roads_labels_major", 15], ["trail-name", 15], ["places_subplace", 13]] as const) map.layers.push({ id, layout: { "text-size": size, "text-field": ["get", "name"] } });
  await act(async () => map.fire("load"));
  await act(async () => map.fire("styledata"));
  const sizes = () => ["roads_labels_major", "trail-name", "rail-station-names", "places_subplace"].map((id) => map.getLayoutProperty(id, "text-size"));
  assert.deepEqual(sizes(), [15, 15, 18, 13]);
  try {
    await act(async () => void setAccessibility(true));
    assert.deepEqual(sizes(), [20, 20, 24, 17]);
    await screen.rerender(<MapView {...propsWith({ rideLabels: true })} />);
    assert.deepEqual(sizes(), [20, 20, 24, 13]);
    await screen.rerender(<MapView {...propsWith({ rideLabels: false })} />);
    assert.deepEqual(sizes(), [20, 20, 24, 17]);
  } finally {
    await act(async () => void setAccessibility(false));
  }
  assert.deepEqual(sizes(), [15, 15, 18, 13]);
});

/** The map in a ride, its camera kept as MapLibre keeps it: an ease asks for each frame, 60 a second, until its time is up. */
async function rideMap(over: object = {}) {
  const at = (eastPx: number) => [-77 + eastPx / 1000, 39];
  const rider = (eastPx: number, headingDeg: number | null = 90) => ({ rider: { point: at(eastPx), headingDeg }, follow: true, headingUp: true, followReset: 0, rideLabels: true, ...over });
  const screen = await render(<MapView {...propsWith({})} />);
  const map = maps[maps.length - 1] as any;
  let frames = 0, asked = false, ease: { to: any; from: number } | null = null;
  const moves: any[] = [];
  const camera = { center: at(0), bearing: 0 };
  const end = () => {
    if (!ease) return;
    Object.assign(camera, { center: ease.to.center, bearing: ease.to.bearing });
    map.zoom = ease.to.zoom;
    ease = null;
    map.fire("moveend");
  };
  Object.assign(map, {
    getPadding: () => ({ top: 0, bottom: 0, left: 0, right: 0 }),
    getBearing: () => camera.bearing,
    isMoving: () => ease !== null,
    project: ([x, y]: number[]) => ({ x: (x - camera.center[0]) * 1000, y: (camera.center[1] - y) * 1000 }),
    triggerRepaint: () => {
      if (asked) return;
      asked = true;
      setTimeout(() => {
        asked = false;
        frames += 1;
        if (ease && performance.now() - ease.from >= ease.to.duration) end();
        else if (ease) map.triggerRepaint();
      }, 16);
    },
    easeTo: (to: any) => {
      moves.push(to);
      ease = { to, from: performance.now() };
      if (to.duration === 0) end();
      else map.triggerRepaint();
    },
  });
  await act(async () => map.fire("load"));
  const settled = () => act(async () => { while (ease || asked) await new Promise((done) => setTimeout(done, 20)); });
  const show = (props: object) => screen.rerender(<MapView {...propsWith(props)} />);
  /** A fix this far east: the frames its camera move drew. */
  const fix = async (eastPx: number, headingDeg?: number | null) => {
    await show(rider(eastPx, headingDeg));
    frames = 0;
    await settled();
    return frames;
  };
  await fix(0);
  return { screen, map, camera, moves, fix, show, rider, at };
}

test("along a straight the follow camera draws about a frame a pixel and still ends on the rider; a turn has every frame", async () => {
  const { map, camera, moves, fix, at } = await rideMap();
  const own = map.triggerRepaint;
  const straight = await fix(6.5);
  assert.ok(straight >= 4 && straight <= 11, `${straight} frames for 6.5 px`);
  assert.deepEqual(camera.center, at(6.5));
  assert.equal(moves.at(-1).duration, 400, "as long a glide as before");
  assert.equal(map.triggerRepaint, own, "the map draws as it likes again");
  assert.ok((await fix(13, 120)) > straight, "a turn");
  assert.equal(camera.bearing, 120);
});

test("the follow camera skips a move that would not show, and the rider's marker still moves", async () => {
  const { screen, moves, fix } = await rideMap();
  const made = moves.length;
  await fix(2);
  assert.equal(moves.length, made);
  await fix(3.5);
  assert.equal(moves.length, made + 1);
  assert.ok(screen.container.querySelector(".rider-marker"));
});

test("track-up the rider sits two thirds of the way down the map, north-up in its middle, and moves up as the bottom panel grows", async () => {
  const offsets = async (headingUp: boolean) => {
    const { map, moves, fix, show, rider } = await rideMap({ headingUp });
    let bottom = 600;
    map.box.getBoundingClientRect = () => ({ top: 0, bottom, height: 600, left: 0, right: 300, width: 300 });
    await fix(50);
    const before = moves.at(-1).offset;
    bottom = 300;
    await show({ ...rider(50), ridePanelH: 300 });
    return [before, moves.at(-1).offset];
  };
  assert.deepEqual(await offsets(true), [[0, 100], [0, -100]]);
  assert.deepEqual(await offsets(false), [[0, 0], [0, -150]]);
});

test("in the app's corner window the hidden map's camera waits, and after it goes to the rider in one jump", async () => {
  const { moves, fix, camera, at } = await rideMap();
  const made = moves.length;
  const root = document.documentElement.classList;
  await act(async () => root.add("ride-pip"));
  for (const px of [10, 20, 30]) assert.equal(await fix(px), 0);
  assert.equal(moves.length, made);
  await act(async () => root.remove("ride-pip"));
  assert.equal(moves.length, made + 1);
  assert.equal(moves.at(-1).duration, 0);
  assert.deepEqual(camera.center, at(30));
  await fix(36);
  assert.equal(moves.at(-1).duration, 400, "then as ever");
});

test("the map shows new labels without a fade; a ride draws it at 2 pixels a point at most, and its end at the screen's own", async () => {
  const was = window.devicePixelRatio;
  Object.defineProperty(window, "devicePixelRatio", { configurable: true, value: 3 });
  try {
    const screen = await render(<MapView {...propsWith({})} />);
    const map = maps[maps.length - 1] as any;
    let ratio = 3;
    Object.assign(map, { getPixelRatio: () => ratio, setPixelRatio: (to: number) => (ratio = to) });
    assert.equal(map.options.fadeDuration, 0);
    await screen.rerender(<MapView {...propsWith({ rideLabels: true })} />);
    assert.equal(ratio, 2);
    await screen.rerender(<MapView {...propsWith({})} />);
    assert.equal(ratio, 3);
  } finally {
    Object.defineProperty(window, "devicePixelRatio", { configurable: true, value: was });
  }
});

test("a turn of the map turns the ride's compass alone, not the page", async () => {
  const compass = document.createElement("div");
  compass.className = "ride-compass";
  document.body.append(compass);
  const { map, camera } = await rideMap();
  camera.bearing = 45;
  await act(async () => map.fire("rotate"));
  assert.equal(compass.style.getPropertyValue("--map-bearing"), "45");
  assert.equal(document.documentElement.style.getPropertyValue("--map-bearing"), "");
  compass.remove();
});

/** A ride's map over closures: `ride` moves the view north by this many km, a second each time; `asked`: the boxes asked for. */
async function closuresRide(t: TestContext, answer: (box: number[]) => object[] | null) {
  t.mock.timers.enable({ apis: ["setTimeout", "Date"] });
  // happy-dom's window has timers of its own.
  for (const name of ["setTimeout", "clearTimeout"] as const) t.mock.method(window, name, (...args: unknown[]) => (globalThis[name] as (...a: unknown[]) => unknown)(...args));
  const realFetch = globalThis.fetch;
  const asked: number[][] = [];
  globalThis.fetch = (async (input: any) => {
    const url = new URL(String(input?.url ?? input), "http://localhost/");
    if (url.pathname !== "/api/closures/map") return new Response("{}", { status: 503 });
    const box = url.searchParams.get("bbox")!.split(",").map(Number);
    asked.push(box);
    const closures = answer(box);
    return closures ? new Response(JSON.stringify({ closures })) : new Response("{}", { status: 503 });
  }) as typeof fetch;
  let south = 38.9;
  t.mock.method(StandInMap.prototype, "getZoom", () => 16);
  t.mock.method(StandInMap.prototype, "getBounds", () => ({ getWest: () => -77.002, getSouth: () => south, getEast: () => -76.998, getNorth: () => south + 0.007 }));
  const screen = await render(<MapView {...propsWith({ rideLabels: true })} />);
  const map = maps[maps.length - 1] as any;
  const flush = () => act(async () => { for (let i = 0; i < 20; i++) await Promise.resolve(); await new Promise((done) => setImmediate(done)); });
  await act(async () => map.fire("load"));
  await flush();
  return {
    asked,
    signs: () => [...screen.container.querySelectorAll("button.closure-marker")].map((s) => /(\S+) St/.exec(s.getAttribute("aria-label")!)?.[1]),
    async ride(kms: number[]) {
      for (const km of kms) {
        south += km / 111.3;
        await act(async () => { map.fire("moveend"); t.mock.timers.tick(1000); });
        await flush();
      }
    },
    done: () => void (globalThis.fetch = realFetch),
  };
}
const closed = (id: string, lat: number) => ({
  id, source: "ddot", source_name: "DDOT", url: null, kind: "closed", severity: "red", title: `${id} St`, road: null, when_text: "", start: null, end: null,
  effect: "none", delay_s: null, effect_text: "Routes go round it.", can_bypass: false, bypassed: false, from_m: null, to_m: null, point: [-77, lat], line: [],
});

test("a ride asks for the closures 10 km around, draws those near, and asks again only once it leaves them", async (t) => {
  const page = await closuresRide(t, () => [closed("Near", 38.903), closed("Later", 38.93)]);
  try {
    assert.equal(page.asked.length, 1);
    const [w, s, e, n] = page.asked[0];
    assert.ok(Math.abs((n - s) * 111.3 - 10) < 0.1 && Math.abs((e - w) * 111.3 * Math.cos(38.9 * Math.PI / 180) - 10) < 0.1);
    assert.deepEqual(page.signs(), ["Near"]);
    await page.ride(Array(10).fill(0.3));
    assert.deepEqual(page.signs(), ["Later"], "3 km on, from the same answer");
    assert.equal(page.asked.length, 1);
    await page.ride(Array(70).fill(0.3));
    assert.ok(page.asked.length <= 6, `${page.asked.length} in 24 km`);
  } finally {
    page.done();
  }
});

test("where 10 km hold more closures than the server answers with, a ride asks for a smaller box, so none near is missing", async (t) => {
  // The server's most is 60, and the far ones may take the near one's place.
  const many = Array.from({ length: 60 }, (_, i) => closed(`Far${i}`, 38.95));
  const page = await closuresRide(t, ([, s, , n]) => (n - s > 0.06 ? many : [closed("Near", 38.903)]));
  try {
    assert.equal(page.asked.length, 2);
    assert.deepEqual(page.signs(), ["Near"]);
    await page.ride([0.1, 0.1, 0.1]);
    assert.equal(page.asked.length, 2);
  } finally {
    page.done();
  }
});

test("where the smaller box can't be had, the closures already answered are drawn", async (t) => {
  const many = [closed("Near", 38.903), ...Array.from({ length: 59 }, (_, i) => closed(`Far${i}`, 38.95))];
  const page = await closuresRide(t, ([, s, , n]) => (n - s > 0.06 ? many : null));
  try {
    assert.equal(page.asked.length, 2);
    assert.deepEqual(page.signs(), ["Near"]);
  } finally {
    page.done();
  }
});

test("closures that could not be had are asked for again after 15 seconds, not at every fix", async (t) => {
  const page = await closuresRide(t, () => null);
  try {
    await page.ride(Array(14).fill(0.006));
    assert.equal(page.asked.length, 1);
    await page.ride([0.006, 0.006, 0.006]);
    assert.equal(page.asked.length, 2);
  } finally {
    page.done();
  }
});

test("a train missed on a ride: the map's label is the next one's, plain while there is time for it", async () => {
  const minutes = (n: number) => new Date(Date.now() + n * 60_000).toISOString();
  const departure = { ...ROUTE.transit.departure, departs_at: minutes(-5), next_at: minutes(50), arrive_at: minutes(-10), spare_s: 300 };
  const label = async (over: object) => {
    const screen = await render(<MapView {...propsWith({ points: [LINE[0], LINE[2]], route: { ...ROUTE, transit: { ...ROUTE.transit, departure: { ...departure, ...over } } }, rideLabels: true })} />);
    await act(async () => maps[maps.length - 1].fire("load"));
    const classes = screen.container.querySelector(".departure-label")!.classList;
    return ["missed", "close"].filter((name) => classes.contains(name));
  };
  assert.deepEqual(await label({}), []);
  // None after it: the one gone.
  assert.deepEqual(await label({ next_at: null }), ["missed"]);
});
