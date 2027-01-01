// The ferry crossings on the map, rendered with a stand-in map: those of the areas served, under the roads, named, and
// repainted when the map turns dark.
import { afterEach, test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { createExpression, featureFilter } from "@maplibre/maplibre-gl-style-spec";
import type { Map as MapLibreMap } from "maplibre-gl";
import { act } from "react";
import { render } from "../testSupport/render.ts";
import { baseSurfaces } from "../testSupport/baseSurfaces.ts";
import { COVERAGE_BBOX, setCoverageAreas, settleCoverage } from "../lib/geo.ts";
import { flavourColours } from "../lib/mapFlavour.ts";
import { contrastRatio, setAccessibility, setDarkMap } from "../stressStyle.js";
import { FERRIES_LABEL_LAYER, FERRIES_LINE_LAYER, FERRIES_SOURCE_ID, ferryLayers } from "./FerriesOverlay.ts";
import { Ferries } from "./wildernessNear.ts";

type Ferry = { properties: { name?: string; zoom: number; no_bikes?: true } };
const DATA = JSON.parse(readFileSync(new URL("../amenity-data/ferries.json", import.meta.url), "utf8")) as { features: Ferry[] };
const DELMARVA: [number, number, number, number] = [-77.5, 36.5, -74.9, 38.9];
const realFetch = globalThis.fetch;
settleCoverage();
afterEach(() => {
  globalThis.fetch = realFetch;
  setCoverageAreas([COVERAGE_BBOX]);
  setDarkMap(false);
  setAccessibility(false);
});

type Drawn = { id: string; type: string; paint?: Record<string, unknown>; filter?: unknown; layout?: Record<string, unknown> };

async function show(...answers: Array<object | null>) {
  let asked = 0;
  globalThis.fetch = (async () => {
    const body = answers[Math.min(asked++, answers.length - 1)];
    if (body === null) throw new TypeError("Failed to fetch");
    return new Response(JSON.stringify(body));
  }) as typeof fetch;
  const layers: Drawn[] = ["earth", "water", "roads_tunnels_other_casing", "roads_major"].map((id) => ({ id, type: "fill" }));
  layers.push({ id: "roads_labels_minor", type: "symbol" });
  const sources = new Map<string, { data: { features: Ferry[] } }>();
  const map = {
    getSource: (id: string) => sources.get(id),
    addSource: (id: string, source: { data: { features: Ferry[] } }) => void sources.set(id, source),
    getStyle: () => ({ layers }),
    getLayer: (id: string) => layers.find((l) => l.id === id),
    addLayer: (layer: Drawn, before?: string) => void layers.splice(before ? layers.findIndex((l) => l.id === before) : layers.length, 0, structuredClone(layer)),
    setPaintProperty: (id: string, name: string, value: unknown) => void (layers.find((l) => l.id === id)!.paint![name] = value),
    setLayoutProperty: (id: string, name: string, value: unknown) => void (layers.find((l) => l.id === id)!.layout![name] = value),
    on: () => undefined,
    off: () => undefined,
  };
  await render(<Ferries getMap={() => map as unknown as MapLibreMap} riding={false} actionFor={() => null} />);
  await settle();
  return { layers, names: () => (sources.get(FERRIES_SOURCE_ID)?.data.features ?? []).map((f) => f.properties.name) };
}
const settle = () => act(async () => void (await new Promise((done) => setTimeout(done, 50))));

test("the bay's ferries are drawn where the map reaches them, and no other area's", async () => {
  setCoverageAreas([DELMARVA]);
  const { names } = await show(DATA);
  for (const name of ["Tangier-Reedville Ferry", "Cape May-Lewes Ferry", "Jamestown-Scotland Ferry"]) assert.ok(names().some((n) => n?.replaceAll(/[–—]/g, "-").includes(name.replace(" Ferry", ""))), name);
  assert.ok(!names().some((n) => n?.includes("Staten Island")));
});

test("the crossings go over the water and under every road, their names under the streets'", async () => {
  const { layers } = await show(DATA);
  assert.deepEqual(layers.map((l) => l.id), ["earth", "water", FERRIES_LINE_LAYER, "roads_tunnels_other_casing", "roads_major", FERRIES_LABEL_LAYER, "roads_labels_minor"]);
});

test("a long crossing shows from far out and its name a zoom later; one closed to bikes says so", () => {
  const [line, label] = ferryLayers(false, false);
  const shown = (layer: typeof line, zoom: number, properties: object) => featureFilter(layer.filter as never, "layers[0].filter" as never).filter({ zoom } as never, { type: 2, properties } as never);
  const bay = { zoom: 7, name: "Tangier Ferry" };
  assert.deepEqual([6.9, 7].map((z) => shown(line, z, bay)), [false, true]);
  assert.deepEqual([7.9, 8].map((z) => shown(label, z, bay)), [false, true]);
  assert.equal(shown(line, 10, { zoom: 11 }), false);
  const field = createExpression((label.layout as Record<string, unknown>)["text-field"], "layers[1].layout.text-field") as unknown as { value: { evaluate: (g: object, f: object) => unknown } };
  assert.equal(String(field.value.evaluate({ zoom: 9 }, { type: 2, properties: bay })), "Tangier Ferry");
  assert.equal(String(field.value.evaluate({ zoom: 9 }, { type: 2, properties: { ...bay, no_bikes: true } })), "Tangier Ferry (No bikes)");
});

test("the line is 3:1 or more on the water, light and dark, and repainted in place when the map turns", async () => {
  const ink = (dark: boolean) => ferryLayers(dark, false)[0].paint["line-color"] as string;
  assert.ok(contrastRatio(ink(false), baseSurfaces().water) >= 3);
  assert.ok(contrastRatio(ink(true), flavourColours("dark").water) >= 3);
  const { layers } = await show(DATA);
  await act(async () => setDarkMap(true));
  await act(async () => setAccessibility(true));
  const drawn = layers.filter((l) => l.id.startsWith("ferries"));
  assert.deepEqual(drawn.map((l) => l.paint), ferryLayers(true, true).map((l) => l.paint));
  assert.equal(drawn[1].layout!["text-size"], 15);
});

test("with no signal nothing is drawn, and the ferries come once the phone is back online", async () => {
  setCoverageAreas([DELMARVA]);
  const { layers, names } = await show(null, DATA);
  assert.ok(!layers.some((l) => l.id === FERRIES_LINE_LAYER));
  await act(async () => void window.dispatchEvent(new Event("online")));
  await settle();
  assert.ok(layers.some((l) => l.id === FERRIES_LINE_LAYER));
  assert.ok(names().length > 0);
});
