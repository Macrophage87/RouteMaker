// A word for food in the search box lists the places to eat nearest the rider first, from the map's squares near them.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { render, type as typeIn } from "./testSupport/render.ts";
import { cellSite, waitFor } from "./testSupport/cellSite.ts";
import { PlaceSearch } from "./PlaceSearch.tsx";
import { GeoGate } from "./lib/geocode.ts";
import { parseFood, searchFood } from "./lib/food.ts";

const all = parseFood(JSON.parse(readFileSync(new URL("./amenity-data/food.json", import.meta.url), "utf8")).points);
const { site } = cellSite("food");
globalThis.fetch = (async (url: string) => (String(url).includes("/api/") ? Response.json({ places: [], attribution: [] }) : site.fetch(url))) as typeof fetch;

test("tacos, typed near Monterey, Virginia: the nearest places that have them lead, however far", async () => {
  const from: [number, number] = [-79.58, 38.41];
  const expected = searchFood(all, { query: "tacos", scope: "near", bounds: null, centre: from, route: null }).slice(0, 5).map((r) => r.place.name);
  const screen = await render(<PlaceSearch variant="go" pointCount={0} full={false} gate={new GeoGate()} bias={() => from} origin={() => from} onPick={() => {}} />);
  await typeIn(document.querySelector("input")!, "tacos");
  await waitFor(() => assert.ok(expected.every((name) => screen.text().includes(name)), screen.text()));
});
