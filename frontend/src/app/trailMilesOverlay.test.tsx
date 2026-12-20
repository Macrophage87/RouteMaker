// The trail miles on the map (TrailMilesOverlay), rendered with a stand-in map: the posts and each line's computed
// whole miles are drawn as small signs with the figure in them, beside the line, over the route's names and under its
// mile dots, and a tap's card says which is which.
import { test } from "node:test";
import assert from "node:assert/strict";
import { Point, type Map as MapLibreMap } from "maplibre-gl";
import * as spec from "@maplibre/maplibre-gl-style-spec";
import { hexIfColour } from "../testSupport/paintAt.ts";
import { render } from "../testSupport/render.ts";
import { TrailMilesOverlay } from "./trailMilesOverlay.ts";
import { MILE_COMPUTED_ICON, MILE_POST_ICON, milesLayer, parseTrailMiles, SIGN_PADDING } from "../lib/trailMiles.ts";
import { routeTrailLayers, ROUTE_DRAWN_GAPS_LAYER, ROUTE_LINE_LAYER } from "../lib/routeTrailLayers.ts";
import { routeNameLayer } from "../lib/routeNames.ts";
import { bigRadius, markerSizes, routeMileLayers } from "../lib/routeMiles.ts";
import { RIDE_LABEL_SCALE, scaledTextSize } from "../lib/rideLabelSize.ts";
import { STOP_LABEL_LAYER } from "../lib/stopLabels.ts";
import type { LonLat } from "../lib/geo.ts";

const north = (m: number): LonLat => [-77.1, 38.9 + m / 111_195];

type Layer = { id: string; type?: string; paint?: Record<string, unknown>; layout?: Record<string, unknown> };
type Image = { width: number; height: number; data: Uint8Array };

/** A map that keeps its layers in order (one put under `before`, as MapLibre does) and taps a point by its id. */
function standInMap(start: string[] = []) {
  const container = document.createElement("div");
  document.body.appendChild(container);
  const sources = new Map<string, { data: { features: Array<{ properties: { id: string; label: string; computed: boolean } }> } }>();
  const layers: Layer[] = start.map((id) => ({ id }));
  const images = new Map<string, Image>();
  const clicks: Array<(event: unknown) => void> = [];
  const map = {
    getSource: (id: string) => sources.get(id),
    addSource: (id: string, source: never) => void sources.set(id, source),
    getLayer: (id: string) => layers.find((l) => l.id === id),
    getLayersOrder: () => layers.map((l) => l.id),
    addLayer: (layer: Layer, before?: string) => {
      const at = before ? layers.findIndex((l) => l.id === before) : -1;
      layers.splice(at === -1 ? layers.length : at, 0, layer);
    },
    hasImage: (id: string) => images.has(id),
    addImage: (id: string, image: Image) => void images.set(id, image),
    // A layer's tap (the card's own map clicks, with no layer, are left out).
    on: (type: string, layers: unknown, handler?: (event: unknown) => void) => void (type === "click" && handler && layers && clicks.push(handler)),
    off: () => undefined,
    once: () => undefined,
    getContainer: () => container,
    getCanvas: () => container,
    getCanvasContainer: () => container,
    _canvasContainer: container,
    project: () => new Point(100, 100),
    _getUIString: () => "Close popup",
    _camera: { transform: { getCoveringTilesDetailsProvider: () => ({ allowWorldCopies: () => false }), width: 800, height: 600 } },
  };
  const features = () => sources.get("trail-miles")?.data.features ?? [];
  const labels = () => features().map((f) => f.properties.label);
  const marks = () => layers.find((l) => l.id === "trail-miles")!;
  /** The colour at an image's centre and at its left edge's middle. */
  const pixel = (image: Image, x: number, y: number) => {
    const i = (y * image.width + x) * 4;
    return `#${[...image.data.slice(i, i + 3)].map((n) => n.toString(16).padStart(2, "0")).join("")}`;
  };
  /** What the map would draw for the mark `id`: the sign's kind, fill and edge, the figure and its colour. */
  const drawn = (id: string) => {
    const properties = features().find((f) => f.properties.id === id)!.properties;
    const at = (value: unknown, definition: unknown) => {
      const expression = spec.createExpression(value, definition as never);
      if (expression.result !== "success") throw new Error(JSON.stringify(expression.value));
      return hexIfColour(expression.value.evaluate({ zoom: 15 } as never, { type: 1, properties, geometry: [] } as never));
    };
    const layer = marks();
    const icon = String(at(layer.layout!["icon-image"], spec.latest.layout_symbol["icon-image"]));
    const image = images.get(icon)!;
    const middle = Math.floor(image.height / 2);
    return {
      type: layer.type,
      sign: icon,
      fill: pixel(image, Math.floor(image.width / 2), middle),
      edge: pixel(image, 1, middle),
      text: String(at(layer.layout!["text-field"], spec.latest.layout_symbol["text-field"])),
      textColour: at(layer.paint!["text-color"], spec.latest.paint_symbol["text-color"]),
    };
  };
  const tap = (id: string) => clicks.forEach((handler) => handler({ features: [{ properties: { id } }], lngLat: { lng: -77.1, lat: 38.9 }, point: { x: 0, y: 0 } }));
  return { map: map as unknown as MapLibreMap, labels, drawn, tap, container, order: () => layers.map((l) => l.id), marks };
}

const data = () =>
  parseTrailMiles({
    trails: [{ n: "Capital Crescent Trail", s: 0, l: [north(0), north(5000)] }],
    markers: [{ id: "n1", x: north(1609)[0], y: north(1609)[1], t: "Capital Crescent Trail", m: 1 }],
  });

test("each post and each other whole mile is a small sign with the figure in it, never a route mile's dot; a tap says which is which", async () => {
  const stand = standInMap();
  await render(<TrailMilesOverlay getMap={() => stand.map} data={data()} pixelRatio={2} />);
  // Mile 0 is 1 mi from the post, mile 2 too: both marked; mile 3 as well.
  assert.deepEqual(stand.labels(), ["1", "0", "2", "3"]);
  // A symbol (a sign stretched round the figure), not a circle as the route's mile dots are.
  assert.equal(stand.marks().type, "symbol");
  assert.equal(stand.marks().layout!["icon-text-fit"], "both");
  assert.deepEqual(stand.drawn("n1"), { type: "symbol", sign: MILE_POST_ICON, fill: "#5b4a2f", edge: "#ffffff", text: "1", textColour: "#ffffff" }, "a post: a brown sign, the figure in white");
  assert.deepEqual(stand.drawn("c1"), { type: "symbol", sign: MILE_COMPUTED_ICON, fill: "#ffffff", edge: "#5b4a2f", text: "2", textColour: "#5b4a2f" }, "a computed mile: white with a brown edge, the figure in brown");
  stand.tap("n1");
  assert.match(stand.container.textContent ?? "", /Mile marker 1\.From OpenStreetMap\./);
  stand.tap("c1");
  assert.match(stand.container.textContent ?? "", /Capital Crescent TrailAbout mile 2\.\W*$/);
});

test("beside the line, a sign's near edge clears the route's biggest mile dot, in a ride and with the accessibility switch too", () => {
  const layout = milesLayer().layout as Record<string, unknown>;
  const [offsetEm] = layout["text-offset"] as number[];
  for (const ride of [false, true]) {
    for (const strong of [false, true]) {
      const textSize = ride ? (scaledTextSize(layout["text-size"], RIDE_LABEL_SCALE) as number) : (layout["text-size"] as number);
      // The sign starts its padding before the figure, which starts offset ems (of its own size) right of the point.
      const nearEdge = offsetEm * textSize - SIGN_PADDING[3];
      const size = markerSizes(ride, strong);
      const radius = spec.createExpression(bigRadius(size.big), spec.latest.paint_circle["circle-radius"] as never);
      if (radius.result !== "success") throw new Error(JSON.stringify(radius.value));
      // A three-digit mile's dot, the widest, and its ring outside it.
      const dot = (radius.value.evaluate({ zoom: 15 } as never, { type: 1, properties: { n: 100 }, geometry: [] } as never) as number) + size.ring;
      assert.ok(nearEdge > dot, `ride ${ride}, strong ${strong}: the sign at ${nearEdge} px, the dot to ${dot} px`);
    }
  }
});

test("on a route: the signs go over the route's line and names, under its stops' names, mile dots and marks", async () => {
  // MapView's load, bottom first: the casing, the line and its trail layers, the route's names, its mile dots.
  const route = [
    "route-casing",
    ROUTE_LINE_LAYER,
    ROUTE_DRAWN_GAPS_LAYER,
    ...routeTrailLayers().map((l) => String(l.id)),
    String(routeNameLayer().id),
    STOP_LABEL_LAYER,
    ...routeMileLayers().map((l) => l.id),
    "route-hazard",
  ];
  const stand = standInMap(["base", ...route]);
  await render(<TrailMilesOverlay getMap={() => stand.map} data={data()} pixelRatio={1} />);
  const order = stand.order();
  const at = order.indexOf("trail-miles");
  assert.ok([ROUTE_LINE_LAYER, ROUTE_DRAWN_GAPS_LAYER, ...routeTrailLayers().map((l) => String(l.id))].every((id) => order.indexOf(id) < at), "over the route's line");
  // Just over the route's names: the higher layer is placed first, so a name never hides a sign.
  assert.equal(order[at - 1], String(routeNameLayer().id));
  assert.ok([STOP_LABEL_LAYER, ...routeMileLayers().map((l) => l.id), "route-hazard"].every((id) => order.indexOf(id) > at), "under its stops' names, mile dots and marks");
});

test("with no route on the map, the signs go on top", async () => {
  const stand = standInMap(["base"]);
  await render(<TrailMilesOverlay getMap={() => stand.map} data={data()} pixelRatio={1} />);
  assert.deepEqual(stand.order(), ["base", "trail-miles"]);
});
