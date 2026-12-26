// The Gulf's and the Atlantic's names off the shore (lib/seaNames.ts).
import { test } from "node:test";
import assert from "node:assert/strict";
import { featureFilter, validateStyleMin } from "@maplibre/maplibre-gl-style-spec";
import { basemapLayers, basemapPaintChanges } from "./mapFlavour.ts";
import { buildStyle } from "./mapStyle.ts";
import { SEAS, SEA_NAME_LAYER_ID, seaNamePoints } from "./seaNames.ts";

type Layer = { id: string; filter?: unknown; layout?: Record<string, unknown>; paint?: Record<string, unknown> };
type Feature = { properties: { name: string; zoom: number }; geometry: { coordinates: [number, number] } };

const layers = basemapLayers("light", false) as Layer[];
const style = buildStyle("https://routes.example.org", layers);
const layer = layers.find((l) => l.id === SEA_NAME_LAYER_ID)!;
const features = (style.sources.sea_names as { data: { features: Feature[] } }).data.features;

/** The names the map draws at a zoom, as MapLibre picks them (a filter sees the whole zoom). */
function shownAt(zoom: number): Feature[] {
  const { filter } = featureFilter(layer.filter as never, "layers[0].filter");
  return features.filter((f) => filter({ zoom: Math.floor(zoom) } as never, { type: 1, properties: f.properties } as never));
}

/** Pixels between two places at a zoom. */
function pixels([a, b]: readonly [number, number], [c, d]: readonly [number, number], zoom: number): number {
  const px = (512 * 2 ** zoom) / 360;
  return Math.hypot((c - a) * px, ((d - b) * px) / Math.cos((b * Math.PI) / 180));
}

test("the style with the sea names validates", () => {
  assert.deepEqual(validateStyleMin(style as never), []);
});

test("the sea is named off each beach town, on a phone's width of map, until street level", () => {
  const beaches: Array<[string, string, [number, number]]> = [
    ["Siesta", "Gulf of Mexico", [-82.55, 27.27]],
    ["Venice", "Gulf of Mexico", [-82.46, 27.1]],
    ["Sanibel", "Gulf of Mexico", [-82.1, 26.42]],
    ["Naples", "Gulf of Mexico", [-81.81, 26.14]],
    ["Virginia Beach", "Atlantic Ocean", [-75.97, 36.85]],
    ["Assateague", "Atlantic Ocean", [-75.15, 38.2]],
    ["Ocean City", "Atlantic Ocean", [-75.08, 38.33]],
    ["Rehoboth Beach", "Atlantic Ocean", [-75.075, 38.72]],
  ];
  for (const [beach, sea, at] of beaches) {
    for (const zoom of [7, 8.5, 10, 11.2, 12, 12.5]) {
      const near = shownAt(zoom).filter((f) => pixels(at, f.geometry.coordinates, zoom) < 320);
      assert.ok(near.length > 0, `${beach} at z${zoom}`);
      assert.ok(near.every((f) => f.properties.name === sea));
    }
  }
});

test("each name sits out to sea: west of Naples, south of Sanibel, east of Ocean City", () => {
  for (let zoom = 7; zoom <= 12; zoom += 1) {
    const points = seaNamePoints(SEAS[0].shore, zoom);
    for (const [lon, lat] of points) if (lat > 26.1 && lat < 26.25) assert.ok(lon < -81.8, `z${zoom} ${lon},${lat}`);
    for (const [lon, lat] of seaNamePoints(SEAS[1].shore, zoom)) if (lat > 38.45 && lat < 38.65) assert.ok(lon > -75.06, `z${zoom} ${lon},${lat}`);
    for (const [lon, lat] of points) if (lon > -82.12 && lon < -82.04) assert.ok(lat < 26.43, `z${zoom} ${lon},${lat}`);
  }
});

test("no name on the barrier islands: Siesta Key, Boca Grande, Smith Island, Wreck Island", () => {
  // Land the review found names on; each name's middle and both ends are kept off a box around it.
  const islands = [[-82.565, 27.25, -82.53, 27.29], [-82.26, 26.67, -82.24, 26.73], [-75.93, 37.1, -75.88, 37.13], [-75.8, 37.29, -75.775, 37.34]];
  for (let zoom = 7; zoom <= 12; zoom += 1) {
    const half = (62 * 360) / (512 * 2 ** zoom);
    for (const { shore } of SEAS) {
      for (const [lon, lat] of seaNamePoints(shore, zoom)) {
        for (const [w, s, e, n] of islands) for (const x of [lon - half, lon, lon + half]) assert.ok(!(x > w && x < e && lat > s && lat < n), `z${zoom} ${lon},${lat}`);
      }
    }
  }
});

test("drawn as the base map's own water names, on the light map and the dark", () => {
  const ocean = layers.find((l) => l.id === "water_label_ocean")!;
  assert.deepEqual(layer.paint, ocean.paint);
  const changes = basemapPaintChanges(layers, basemapLayers("dark", false));
  const of = (id: string) => changes.filter((c) => c.id === id).map(({ name, value }) => [name, value]);
  assert.ok(of(SEA_NAME_LAYER_ID).length > 0);
  assert.deepEqual(of(SEA_NAME_LAYER_ID), of("water_label_ocean"));
});
