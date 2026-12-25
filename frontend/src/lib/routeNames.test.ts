// The route's own street names (the owner, 2026-10-25: "Put the name of the road or path on the route itself"): the
// description's named stretches cut out of the line and named along it, in the street names' style.
import { test } from "node:test";
import assert from "node:assert/strict";
import type { DescriptionEntry, RouteResponse } from "./api.ts";
import { ROUTE_NAME_LAYER_ID, ROUTE_NAME_MIN_M, ROUTE_NAME_SOURCE_ID, addRouteNames, setRouteNames, namedStretches, routeNameFeatures, routeNameLayer, routeNamePaint, sliceLine } from "./routeNames.ts";
import { RIDE_LABEL_LAYERS } from "./rideLabelOrder.ts";
import { BLAZE_LABEL, ROAD_LABEL, contrastRatio } from "../stressStyle.js";

// A straight line east along the equator, about 1,113 m long (0.01 degrees), its vertices every 0.001 degrees.
const LINE: [number, number][] = Array.from({ length: 11 }, (_, i) => [i / 1000, 0]);

function stretch(from_m: number, to_m: number, street: string | null, facility: DescriptionEntry["facility"] = null): DescriptionEntry {
  return { kind: "stretch", from_m, to_m, street, facility } as DescriptionEntry;
}

function route(description: DescriptionEntry[]): Pick<RouteResponse, "geometry" | "distance_m" | "leg_ends" | "description"> {
  return { geometry: { type: "LineString", coordinates: LINE }, distance_m: 1000, leg_ends: [0, LINE.length - 1], description };
}

test("each named stretch is cut out of the line, scaled from the description's metres to the line's", () => {
  const r = route([stretch(0, 500, "R Street Northwest"), stretch(500, 1000, "Rock Creek Trail", "path")]);
  const out = routeNameFeatures(r);
  assert.equal(out.features.length, 2);
  assert.deepEqual(out.features.map((f) => f.properties), [
    { name: "R Street Northwest", path: false },
    { name: "Rock Creek Trail", path: true },
  ]);
  // The description's 1,000 m is the line's full length, so the join is half way, at 0.005 degrees.
  const first = out.features[0].geometry.coordinates;
  assert.deepEqual(first[0], [0, 0]);
  assert.ok(Math.abs(first[first.length - 1][0] - 0.005) < 1e-9);
  assert.ok(Math.abs(out.features[1].geometry.coordinates[0][0] - 0.005) < 1e-9);
  assert.deepEqual(out.features[1].geometry.coordinates.at(-1), [0.01, 0]);
});

test("unnamed ways, junctions and other entries are not named", () => {
  const r = route([
    stretch(0, 300, "unnamed path"),
    stretch(300, 600, null),
    { ...stretch(600, 600, "Junction Street"), kind: "junction" } as DescriptionEntry,
    stretch(600, 1000, "this part of the route"),
  ]);
  assert.deepEqual(routeNameFeatures(r).features, []);
});

test("one street in several stretches is named as one; a stretch too short to hold its name is left out", () => {
  const r = route([stretch(0, 400, "16th Street Northwest"), stretch(400, 800, "16th Street Northwest"), stretch(800, 810, "Tiny Alley"), stretch(810, 1000, "U Street Northwest")]);
  const names = namedStretches(r).map((s) => s.name);
  assert.deepEqual(names, ["16th Street Northwest", "U Street Northwest"]);
  assert.ok(namedStretches(r).every((s) => s.toM - s.fromM >= ROUTE_NAME_MIN_M));
});

test("no route, no description or a greyed route: nothing named", () => {
  assert.deepEqual(routeNameFeatures(null).features, []);
  assert.deepEqual(routeNameFeatures(route([])).features, []);
});

test("sliceLine keeps the vertices inside and ends on the cut points", () => {
  const along = [0, 100, 200, 300];
  const coords: [number, number][] = [[0, 0], [1, 0], [2, 0], [3, 0]];
  assert.deepEqual(sliceLine(coords, along, 50, 250), [[0.5, 0], [1, 0], [2, 0], [2.5, 0]]);
});

test("the layer is in the street names' face, size and halo; the ride's size is theirs", () => {
  const plan = routeNameLayer("src", false, false);
  assert.equal(plan.layout["symbol-placement"], "line");
  assert.deepEqual(plan.layout["text-font"], [ROAD_LABEL.font]);
  assert.equal(plan.layout["text-size"], ROAD_LABEL.size);
  assert.equal(routeNameLayer("src", true, false).layout["text-size"], ROAD_LABEL.rideSize);
  assert.equal(plan.paint["text-halo-width"], ROAD_LABEL.haloWidth);
});

test("a blazed trail on the route is named in its blaze, readable on its halo; any other name is the street names' grey", async () => {
  // Stephen, 2026-12-25: the route's names were dark along a trail whose turn card showed an orange blaze.
  const { expression, latest } = await import("@maplibre/maplibre-gl-style-spec");
  for (const strong of [false, true]) {
    const paint = routeNamePaint(strong);
    const says = (property: "text-color" | "text-halo-color", properties: object) => {
      const compiled = expression.createExpression(paint[property] as never, latest.paint_symbol[property] as never);
      assert.equal(compiled.result, "success");
      return String((compiled.value as unknown as { evaluate: (g: object, f: object) => unknown }).evaluate({ zoom: 14 }, { properties }));
    };
    for (const [blaze, color] of Object.entries(BLAZE_LABEL.light)) {
      assert.equal(says("text-color", { path: true, blaze }), color);
      assert.ok(contrastRatio(color, says("text-halo-color", { path: true, blaze })) >= 4.5, blaze);
    }
    assert.equal(says("text-halo-color", { path: true, blaze: "white" }), BLAZE_LABEL.darkHalo);
    for (const path of [true, false]) assert.equal(says("text-color", { path }), strong ? ROAD_LABEL.strongColor : ROAD_LABEL.color);
  }
});

test("a trail with its blaze on most of its way is one name in that color; two colors are two names", () => {
  const blazed = (from: number, to: number, street: string, blaze?: string, onto?: string) => ({ ...stretch(from, to, street, "path"), blaze, ...(onto ? { turn: { onto } } : {}) }) as DescriptionEntry;
  const names = (...entries: DescriptionEntry[]) => routeNameFeatures(route(entries)).features.map((f) => f.properties);
  assert.deepEqual(names(blazed(0, 200, "Orange Trail"), blazed(200, 800, "Orange Trail", "orange"), blazed(800, 1000, "Orange Trail")), [{ name: "Orange Trail", path: true, blaze: "orange" }]);
  assert.deepEqual(names(blazed(0, 500, "Ridge Trail", "orange"), blazed(500, 1000, "Ridge Trail", "white")).map((p) => p.blaze), ["orange", "white"]);
  assert.deepEqual(names(blazed(0, 100, "Valley Trail", "white"), blazed(100, 1000, "Valley Trail")), [{ name: "Valley Trail", path: true }]);
  // The blaze is the turn's trail's, not this street's.
  assert.deepEqual(names(blazed(0, 1000, "Park Road", "red", "Red Trail")), [{ name: "Park Road", path: true }]);
});

test("a street on the route is named short, as the other streets are; a path as written but in a ride", async () => {
  // The owner, 2026-12-24: short street names everywhere on the map, trail names as written.
  const { expression } = await import("@maplibre/maplibre-gl-style-spec");
  const says = (ride: boolean, properties: object) => {
    const field = expression.createExpression(routeNameLayer("src", ride, false).layout["text-field"] as never, { type: "string" } as never);
    assert.equal(field.result, "success");
    return (field.value as unknown as { evaluate: (g: object, f: object) => string }).evaluate({ zoom: 14 }, { properties });
  };
  assert.equal(says(false, { name: "14th Street Northwest", path: false }), "14th St NW");
  assert.equal(says(false, { name: "Metropolitan Branch Trail", path: true }), "Metropolitan Branch Trail");
  assert.equal(says(true, { name: "Metropolitan Branch Trail", path: true }), "Metropolitan Branch Trl");
});

test("in a ride the route's names go up with the street names, on top of them", () => {
  // Over every street name; only the trail mile signs (lib/trailMiles.ts), the route's mile markers (lib/routeMiles.ts)
  // and the stops' names (lib/stopLabels.ts) go above it.
  const at = RIDE_LABEL_LAYERS.indexOf(ROUTE_NAME_LAYER_ID);
  assert.ok(RIDE_LABEL_LAYERS.slice(0, at).length === 3 && RIDE_LABEL_LAYERS.slice(at + 1).every((id) => id === "trail-miles" || id.startsWith("route-mile-") || id === "stop-labels"));
});

test("the names go on the map over the layers added before them, and are refreshed with the route, none while it is stale", () => {
  const sources = new Map<string, { data: unknown; setData(data: unknown): void }>();
  const layers: { id: string; layout?: Record<string, unknown> }[] = [{ id: "route-line" }];
  const map = {
    addSource: (id: string, source: { data: unknown }) => void sources.set(id, { data: source.data, setData(data) { this.data = data; } }),
    addLayer: (layer: object) => void layers.push(layer as { id: string }),
    getSource: (id: string) => sources.get(id),
  };
  const named = route([stretch(0, 500, "R Street Northwest"), stretch(500, 1000, "Rock Creek Trail", "path")]);
  setRouteNames(map, named, false); // before the source is added: nothing to set
  addRouteNames(map, named, true, true);
  assert.deepEqual(layers.map((l) => l.id), ["route-line", ROUTE_NAME_LAYER_ID]);
  assert.deepEqual(layers[1], routeNameLayer(ROUTE_NAME_SOURCE_ID, true));
  const names = () => (sources.get(ROUTE_NAME_SOURCE_ID)!.data as ReturnType<typeof routeNameFeatures>).features.map((f) => f.properties.name);
  assert.deepEqual(names(), []);
  setRouteNames(map, named, false);
  assert.deepEqual(names(), ["R Street Northwest", "Rock Creek Trail"]);
  setRouteNames(map, named, true);
  assert.deepEqual(names(), []);
});
