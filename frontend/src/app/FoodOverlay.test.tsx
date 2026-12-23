// The food found on the map (FoodOverlay): every match near the view is a dot, wherever the rider pans, though the list
// has loaded only the nearest.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import type { Map as MapLibreMap } from "maplibre-gl";
import { render } from "../testSupport/render.ts";
import { cellSite, viewMap, waitFor } from "../testSupport/cellSite.ts";
import { FoodOverlay } from "./PlacesSheets.tsx";
import { inBounds, parseFood, searchFood, type FoodSearch } from "../lib/food.ts";

const all = parseFood(JSON.parse(readFileSync(new URL("../amenity-data/food.json", import.meta.url), "utf8")).points);
const { site } = cellSite("food");
globalThis.fetch = site.fetch as typeof fetch;

const view = viewMap([-77.03, 38.9], 13);
let dots: string[] = [];
let source: object | undefined;
let visible = "none";
const setData = (data: { features: Array<{ properties: { id: string } }> }) => void (dots = data.features.map((f) => f.properties.id));
const map = Object.assign(view, {
  on: (type: string, layerOrMove: unknown) => void (type === "move" && view.listeners.add(layerOrMove as () => void)),
  off: (type: string, layerOrMove: unknown) => void (type === "move" && view.listeners.delete(layerOrMove as () => void)),
  getSource: () => source,
  addSource: (_: string, s: { data: never }) => {
    source = { setData };
    setData(s.data);
  },
  getLayer: (id: string) => (source && id === "food-found" ? {} : undefined),
  addLayer: () => undefined,
  setLayoutProperty: (_: string, __: string, value: string) => void (visible = value),
});
const getMap = () => map as unknown as MapLibreMap;
const search: FoodSearch = { query: "pizza", scope: "near", bounds: null, centre: [-77.03, 38.9], route: null };
const results = searchFood(all, search).slice(0, 20);
const expected = () => searchFood(all, search).filter((r) => inBounds(r.place, view.bounds())).map((r) => r.place.id);
const actionFor = () => null;

test("food: the map's dots are every match in the view, after a pan too; none once the sheet closes", async () => {
  const screen = await render(<FoodOverlay getMap={getMap} results={results} search={search} on actionFor={actionFor} />);
  for (const at of [[-77.03, 38.9], [-79.98, 40.44]] as Array<[number, number]>) {
    view.move(at);
    assert.ok(expected().length > 3);
    await waitFor(() => assert.ok(expected().every((id) => dots.includes(id))));
  }
  await screen.rerender(<FoodOverlay getMap={getMap} results={results} search={search} on={false} actionFor={actionFor} />);
  assert.equal(visible, "none");
});

test("food: where the view's squares cannot be had the list's own are the dots", async () => {
  site.down = "";
  view.move([-81.9, 26.6]);
  await render(<FoodOverlay getMap={getMap} results={results} search={search} on actionFor={actionFor} />);
  await waitFor(() => assert.deepEqual(dots, results.map((r) => r.place.id)));
});
