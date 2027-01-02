// The time zone lines on the map, rendered with a stand-in map: none while the areas are all in one zone; the
// Eastern/Central line, near the areas and no further, once they reach well past it on both sides; each name on its side.
import { afterEach, test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { featureFilter, validateStyleMin } from "@maplibre/maplibre-gl-style-spec";
import type { Map as MapLibreMap } from "maplibre-gl";
import { act } from "react";
import { render } from "../testSupport/render.ts";
import { baseSurfaces } from "../testSupport/baseSurfaces.ts";
import { COVERAGE_BBOX, SOUTHWEST_FLORIDA_BBOX, setCoverageAreas, setCoverageRings, settleCoverage, type Box, type LonLat } from "../lib/geo.ts";
import { flavourColours } from "../lib/mapFlavour.ts";
import { CENTRAL, EASTERN, zoneAt } from "../lib/zones.ts";
import { contrastRatio, setAccessibility, setDarkMap } from "../stressStyle.js";
import { LABEL_WHOLE_ZOOM, LABEL_ZOOMS, TIME_ZONES_LABEL_LAYER, TIME_ZONES_LINE_LAYER, TIME_ZONES_SOURCE_ID, timeZoneLayers, timeZonesGeoJson } from "./TimeZonesOverlay.ts";
import { TimeZones } from "./wildernessNear.ts";

/** An area's own outline, as the site serves it (src/config/areas). */
function outline(name: string): number[][] {
  const { geometry } = JSON.parse(readFileSync(new URL(`../../../src/config/areas/${name}-outline.geojson`, import.meta.url), "utf8"));
  return geometry.type === "Polygon" ? geometry.coordinates[0] : geometry.coordinates[0][0];
}
const box = ([w, s, e, n]: Box): number[][] => [[w, s], [e, s], [e, n], [w, n], [w, s]];
const EAST = [box(COVERAGE_BBOX), box(SOUTHWEST_FLORIDA_BBOX)];

settleCoverage();
afterEach(() => {
  setCoverageAreas([COVERAGE_BBOX]);
  setDarkMap(false);
  setAccessibility(false);
});

type Feature = ReturnType<typeof timeZonesGeoJson>["features"][number];
type Drawn = { id: string; type: string; paint?: Record<string, unknown>; layout?: Record<string, unknown> };
const settle = () => act(async () => void (await new Promise((done) => setTimeout(done, 50))));

async function show() {
  const layers: Drawn[] = ["earth", "water", "roads_tunnels_other_casing", "roads_major"].map((id) => ({ id, type: "fill" }));
  layers.push({ id: "roads_labels_minor", type: "symbol" }, { id: "route-line", type: "line" });
  const sources = new Map<string, { data: { features: Feature[] }; setData: (data: { features: Feature[] }) => void }>();
  let sets = 0;
  const map = {
    getSource: (id: string) => sources.get(id),
    addSource: (id: string, { data }: { data: { features: Feature[] } }) => {
      const source = { data, setData: (next: typeof data) => void ((source.data = next), (sets += 1)) };
      sources.set(id, source);
    },
    getStyle: () => ({ layers }),
    getLayer: (id: string) => layers.find((l) => l.id === id),
    addLayer: (layer: Drawn, before?: string) => void layers.splice(before ? layers.findIndex((l) => l.id === before) : layers.length, 0, structuredClone(layer)),
    setPaintProperty: (id: string, name: string, value: unknown) => void (layers.find((l) => l.id === id)!.paint![name] = value),
    setLayoutProperty: (id: string, name: string, value: unknown) => void (layers.find((l) => l.id === id)!.layout![name] = value),
    on: () => undefined,
    off: () => undefined,
  };
  const getMap = () => map as unknown as MapLibreMap;
  const screen = await render(<TimeZones getMap={getMap} served={false} />);
  await settle();
  return {
    layers,
    ids: () => layers.map((l) => l.id),
    features: () => sources.get(TIME_ZONES_SOURCE_ID)?.data.features ?? null,
    sets: () => sets,
    again: async () => {
      await screen.rerender(<TimeZones getMap={getMap} served />);
      await settle();
    },
  };
}
const linePoints = (features: Feature[]) => features.filter((f) => f.geometry.type === "LineString").flatMap((f) => f.geometry.coordinates as LonLat[]);
const names = (features: Feature[]) => features.filter((f) => f.geometry.type === "Point").map((f) => ({ ...(f.properties as { z: number; name: string }), at: f.geometry.coordinates as LonLat }));

test("with every area in Eastern time nothing is added to the map, Georgia's strip of Alabama included", async () => {
  setCoverageRings(EAST);
  const today = await show();
  assert.equal(today.features(), null);
  assert.ok(!today.ids().some((id) => id.startsWith("time-zones")));
  setCoverageRings([...EAST, outline("carolinas"), outline("georgia")]);
  assert.ok(outline("georgia").some((p) => zoneAt(p as LonLat) === CENTRAL), "its outline does cross the line");
  assert.deepEqual(timeZonesGeoJson().features, []);
});

test("with the Panhandle the line is there, near the areas only, under the roads and the route", async () => {
  setCoverageRings([...EAST, outline("florida")]);
  const { ids, features } = await show();
  assert.deepEqual(ids(), ["earth", "water", TIME_ZONES_LINE_LAYER, "roads_tunnels_other_casing", "roads_major", TIME_ZONES_LABEL_LAYER, "roads_labels_minor", "route-line"]);
  const lats = linePoints(features()!).map((p) => p[1]);
  assert.ok(Math.min(...lats) < 29.8, "to the Gulf");
  assert.ok(Math.max(...lats) > 30.71 && Math.max(...lats) < 31.2, `a little past Florida's north edge, not on to Lake Superior: ${Math.max(...lats)}`);
});

test("the line comes when the site's answer does, late too", async () => {
  setCoverageRings(EAST);
  const stand = await show();
  setCoverageRings([...EAST, outline("florida")]);
  await stand.again();
  assert.ok(stand.ids().includes(TIME_ZONES_LINE_LAYER));
  assert.equal(stand.sets(), 0, "its source is added once");
});

test("each name stands in its own zone: Central west, Eastern east, letters far out", () => {
  setCoverageRings([...EAST, outline("georgia"), outline("florida")]);
  const all = names(timeZonesGeoJson().features);
  const zone: Record<string, string> = { ET: EASTERN, "Eastern time": EASTERN, CT: CENTRAL, "Central time": CENTRAL };
  for (const { name, at } of all) assert.equal(zoneAt(at), zone[name], `${name} at ${at}`);
  for (let z = LABEL_ZOOMS[0]; z <= LABEL_ZOOMS[1]; z += 1) {
    const here = all.filter((n) => n.z === z);
    const pair = z < LABEL_WHOLE_ZOOM ? ["CT", "ET"] : ["Central time", "Eastern time"];
    assert.deepEqual([...new Set(here.map((n) => n.name))].sort(), pair, `zoom ${z}`);
    assert.equal(here.filter((n) => n.name === pair[0]).length, here.length / 2, "in pairs");
  }
  // Up the Chattahoochee the line runs north and south.
  const river = all.filter((n) => n.z === 9 && n.at[1] > 31.2 && n.at[1] < 32.2);
  const lons = (name: string) => river.filter((n) => n.name === name).map((n) => n.at[0]);
  assert.ok(lons("Central time").length > 0 && Math.max(...lons("Central time")) < Math.min(...lons("Eastern time")));
});

test("the names of one zoom show at a time, the nearest past either end", () => {
  const [, label] = timeZoneLayers(false, false);
  const shown = (zoom: number, z?: number) => featureFilter(label.filter as never, "layers[0].filter" as never).filter({ zoom } as never, { type: 1, properties: z === undefined ? {} : { z } } as never);
  assert.deepEqual([[9, 9], [9.9, 9], [10, 9], [3, 4], [17, 14]].map(([zoom, z]) => shown(zoom, z)), [true, true, false, true, true]);
  assert.equal(shown(9), false, "the line itself has no name");
});

test("3:1 or more on land and water (names 4.5:1 on their halo), light and dark, and repainted in place as the map turns", async () => {
  for (const dark of [false, true]) {
    const surfaces = dark ? flavourColours("dark") : baseSurfaces();
    for (const strong of [false, true]) {
      const [line, label] = timeZoneLayers(dark, strong);
      for (const under of ["earth", "water"] as const) assert.ok(contrastRatio(line.paint["line-color"] as string, surfaces[under] as string) >= 3, `${under} ${dark}`);
      assert.ok(contrastRatio(label.paint["text-color"] as string, label.paint["text-halo-color"] as string) >= 4.5);
      assert.deepEqual(validateStyleMin({ version: 8, glyphs: "/{fontstack}/{range}", sources: { [TIME_ZONES_SOURCE_ID]: { type: "geojson", data: "x" } }, layers: [line, label] } as never), []);
    }
  }
  setCoverageRings([...EAST, outline("florida")]);
  const { layers } = await show();
  await act(async () => setDarkMap(true));
  await act(async () => setAccessibility(true));
  const drawn = layers.filter((l) => l.id.startsWith("time-zones"));
  assert.deepEqual(drawn.map((l) => l.paint), timeZoneLayers(true, true).map((l) => l.paint));
  assert.equal(drawn[1].layout!["text-size"], 15);
});

test("the same areas are worked out once, however often the map asks", () => {
  setCoverageRings([...EAST, outline("florida")] as LonLat[][]);
  const first = timeZonesGeoJson();
  assert.ok(first.features.length > 0);
  assert.equal(timeZonesGeoJson(), first);
});
