// A word for food in the search box lists the places to eat nearest the rider first, from the map's squares near them.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { render, type as typeIn } from "./testSupport/render.ts";
import { cellSite, waitFor } from "./testSupport/cellSite.ts";
import { PlaceSearch } from "./PlaceSearch.tsx";
import { GeoGate, type Place } from "./lib/geocode.ts";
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

test("the places found are counted as listed, five of the kind at most, with a saved place but not an empty box's", async () => {
  const from: [number, number] = [-79.58, 38.41];
  const row = (name: string, i: number, of_kind: boolean) => ({ name, label: name, kind: "house", lon: from[0] + i / 1000, lat: from[1], of_kind });
  const results = [...[1, 2, 3, 4].map((i) => row(`Tacos ${i}`, i, true)), row("Taco Lane", 9, false)];
  const home: Place = { name: "Home", label: "Home", kind: "home", lon: -79.6, lat: 38.4 };
  const cells = globalThis.fetch;
  globalThis.fetch = (async (url: string) => (String(url).includes("/api/") ? Response.json({ results, attribution: [] }) : cells(url))) as typeof fetch;
  const screen = await render(<PlaceSearch variant="go" pointCount={0} full={false} gate={new GeoGate()} bias={() => from} origin={() => from} onPick={() => {}} savedFor={() => ({ places: [home], exact: null })} />);
  assert.doesNotMatch(screen.text(), /places? found/);
  await typeIn(document.querySelector("input")!, "tacos");
  await waitFor(() => assert.match(screen.text(), /7 places found\./));
  const rows = [...document.querySelectorAll("[role=option] .place-name")].map((r) => r.textContent!.trim());
  assert.equal(rows.length, 7);
  assert.match(rows[0], /^Home/);
  assert.match(rows[6], /^Taco Lane/);
});

test("Home alone matching the words is a place found, not nothing", async () => {
  const from: [number, number] = [-79.58, 38.41];
  globalThis.fetch = (async () => Response.json({ results: [], attribution: [] })) as typeof fetch;
  const home: Place = { name: "Home", label: "Home", kind: "home", lon: -79.6, lat: 38.4 };
  const screen = await render(<PlaceSearch variant="go" pointCount={0} full={false} gate={new GeoGate()} bias={() => from} onPick={() => {}} savedFor={() => ({ places: [home], exact: null })} />);
  await typeIn(document.querySelector("input")!, "home");
  await waitFor(() => assert.match(screen.text(), /1 place found\./));
  assert.doesNotMatch(screen.text(), /Nothing found/);
});
