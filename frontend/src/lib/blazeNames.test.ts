// The base map's trail names are in their blaze too (Stephen, 2026-12-25: "It mixes blaze colors and black"): one trail
// was named in orange by our layer and in dark grey by the base map's.
import { test } from "node:test";
import assert from "node:assert/strict";
import * as spec from "@maplibre/maplibre-gl-style-spec";
import { basemapLayers } from "./mapFlavour.ts";
import { BLAZE_LABEL, ROAD_LABEL, STRESS_TILE_LAYER, TRAIL_NAME_TILE_LAYER, contrastRatio, roadLabelPaint, setBlazedPaths } from "../stressStyle.js";
import { BASE_PATH_NAMES_LAYER, BASE_PATH_NAMES_MIN_ZOOM, syncBlazeNames, type BlazeNamesMap } from "./blazeNames.ts";

type Props = Record<string, unknown>;
type Paint = Record<string, unknown>;

function says(paint: Paint, property: "text-color" | "text-halo-color", properties: Props): string {
  const compiled = spec.expression.createExpression(paint[property] as never, spec.latest.paint_symbol[property] as never, `layers[0].paint.${property}` as never);
  assert.equal(compiled.result, "success");
  return String((compiled.value as unknown as { evaluate: (g: object, f: object) => unknown }).evaluate({ zoom: 18 }, { properties, type: 2 }));
}

/** A map with the base map's names over the tiles' features, and what was painted on it. */
function fakeMap(tiles: Record<string, Props[]>, zoom = 18) {
  const paint: Paint = { ...(roadLabelPaint(false, false) as Paint) };
  const heard: Record<string, ((event: object) => void)[]> = { idle: [], moveend: [], sourcedata: [] };
  let painted = 0;
  let searched = 0;
  let west = -77;
  const map = {
    getZoom: () => zoom,
    getBounds: () => ({ getWest: () => west, getEast: () => west + 0.005, getSouth: () => 39, getNorth: () => 39.005 }),
    getLayer: (id: string) => id === BASE_PATH_NAMES_LAYER,
    getSource: () => true,
    setPaintProperty: (id: string, name: string, value: unknown) => {
      assert.equal(id, BASE_PATH_NAMES_LAYER);
      painted += 1;
      paint[name] = value;
    },
    querySourceFeatures: (_id: string, { sourceLayer, filter }: { sourceLayer: string; filter: unknown }) => {
      searched += 1;
      const { filter: takes } = spec.featureFilter(filter as never, "layers[0].filter" as never);
      return (tiles[sourceLayer] ?? []).filter((properties) => takes({ zoom } as never, { properties, type: 2 } as never)).map((properties) => ({ properties, geometry: { type: "LineString", coordinates: [[-77, 39], [-77, 39 + Number(properties.m ?? 1) / 1000]] } }));
    },
    on: (event: string, listener: (event: object) => void) => void heard[event].push(listener),
    off: (event: string, listener: (event: object) => void) => void (heard[event] = heard[event].filter((l) => l !== listener)),
  };
  return {
    map: map as unknown as BlazeNamesMap,
    fire: (event: string, data: object = {}) => heard[event].forEach((l) => l(data)),
    color: (name: string, kind = "path") => says(paint, "text-color", { kind, name }),
    halo: (name: string) => says(paint, "text-halo-color", { kind: "path", name }),
    paint,
    painted: () => painted,
    searched: () => searched,
    pan: (degrees: number) => void (west += degrees),
    listeners: () => heard.idle.length + heard.moveend.length + heard.sourcedata.length,
  };
}

test("the base map names paths from the zoom this starts at", () => {
  const layer = (basemapLayers("light", false) as { id: string; minzoom?: number }[]).find((l) => l.id === BASE_PATH_NAMES_LAYER);
  assert.equal(layer?.minzoom, BASE_PATH_NAMES_MIN_ZOOM);
});

test("a blazed trail's base map name is in its blaze; other paths, and a street of that name, stay the street names' grey", () => {
  const m = fakeMap({
    [STRESS_TILE_LAYER]: [{ name: "Orange Trail", blaze: "orange" }, { name: "Orange Trail" }, { name: "Plain Trail" }, { name: "Valley Trail", blaze: "white", m: 1 }, { name: "Valley Trail", m: 9 }, { name: "Ridge Trail", blaze: "orange" }, { name: "Ridge Trail", blaze: "white" }],
    [TRAIL_NAME_TILE_LAYER]: [{ trail_name: "Long Trail", blaze: "white" }],
  });
  const stop = syncBlazeNames(m.map);
  m.fire("idle");
  assert.equal(m.color("Orange Trail"), BLAZE_LABEL.light.orange);
  assert.equal(m.color("Long Trail"), BLAZE_LABEL.light.white);
  assert.equal(m.halo("Long Trail"), BLAZE_LABEL.darkHalo);
  assert.equal(m.halo("Orange Trail"), ROAD_LABEL.halo);
  // Two colors in view (which piece is which cannot be told by name), and a blaze on a tenth of the trail.
  for (const name of ["Plain Trail", "Valley Trail", "Ridge Trail", "Footpath"]) assert.equal(m.color(name), ROAD_LABEL.color, name);
  assert.equal(m.color("Orange Trail", "minor_road"), ROAD_LABEL.color);
  assert.equal(says(m.paint, "text-color", { kind: "path" }), ROAD_LABEL.color, "a path with no name is no error");
  // The same names: nothing is painted, so the base map's tiles are not laid out again.
  const before = m.painted();
  m.fire("moveend");
  m.fire("idle");
  assert.equal(m.painted(), before);
  stop();
  assert.equal(m.listeners(), 0);
  assert.equal(roadLabelPaint(false, false)["text-color"], ROAD_LABEL.color);
});

test("the switch and the dark map, which paint the street names again, keep the blazes, each 4.5:1 on its halo", () => {
  setBlazedPaths(Object.fromEntries(Object.keys(BLAZE_LABEL.light).map((blaze) => [blaze, [`${blaze} trail`]])));
  for (const dark of [false, true]) {
    for (const strong of [false, true]) {
      const paint = roadLabelPaint(strong, dark) as Paint;
      for (const [blaze, shade] of Object.entries(dark ? BLAZE_LABEL.dark : BLAZE_LABEL.light)) {
        const properties = { kind: "path", name: `${blaze} trail` };
        assert.equal(says(paint, "text-color", properties), shade);
        assert.ok(contrastRatio(shade, says(paint, "text-halo-color", properties)) >= 4.5, `${blaze} dark ${dark}`);
      }
    }
  }
  setBlazedPaths({});
});

test("a stress tile that loads is looked at before the map settles, other data and a zoomed-out map are not", async () => {
  const tiles = { [STRESS_TILE_LAYER]: [{ name: "Orange Trail", blaze: "orange" }] };
  const [near, far] = [fakeMap(tiles), fakeMap(tiles, 13)];
  const stops = [near, far].map((m) => syncBlazeNames(m.map));
  near.fire("sourcedata", { sourceId: "protomaps", tile: {} });
  far.fire("sourcedata", { sourceId: "stress", tile: {} });
  await new Promise((done) => setTimeout(done, 200));
  assert.equal(near.painted() + far.painted(), 0);
  near.fire("sourcedata", { sourceId: "stress", tile: {} });
  await new Promise((done) => setTimeout(done, 200));
  assert.equal(near.color("Orange Trail"), BLAZE_LABEL.light.orange);
  stops.forEach((stop) => stop());
});

test("a ride's small moves within the same tiles search nothing; a move onto other tiles does", () => {
  const m = fakeMap({ [STRESS_TILE_LAYER]: [{ name: "Orange Trail", blaze: "orange" }] });
  const stop = syncBlazeNames(m.map);
  m.fire("idle");
  const first = m.searched();
  assert.ok(first > 0);
  for (let i = 0; i < 5; i += 1) {
    m.pan(0.00005);
    m.fire("moveend");
    m.fire("idle");
  }
  assert.equal(m.searched(), first);
  m.pan(0.05);
  m.fire("moveend");
  m.fire("idle");
  assert.equal(m.searched(), first * 2);
  stop();
});
