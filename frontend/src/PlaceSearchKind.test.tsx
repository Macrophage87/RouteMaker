// A kind of place in the search box: the nearest of it lead, the names follow, and each row says once what it is.
import { test } from "node:test";
import assert from "node:assert/strict";
import { press, render, type as typeIn } from "./testSupport/render.ts";
import { waitFor } from "./testSupport/cellSite.ts";
import { PlaceSearch } from "./PlaceSearch.tsx";
import { GeoGate, type Place } from "./lib/geocode.ts";

const FROM: [number, number] = [-77.0, 38.91];
const row = (name: string, lon: number, osm_value: string, of_kind = true) => ({ name, label: name, kind: "other", osm_key: "amenity", osm_value, lon, lat: 38.91, of_kind });

async function rowsFor(query: string, results: unknown[], picked: Place[] = []): Promise<string[]> {
  globalThis.fetch = (async () => Response.json({ results, attribution: [] })) as typeof fetch;
  await render(<PlaceSearch variant="go" pointCount={0} full={false} gate={new GeoGate()} bias={() => FROM} origin={() => FROM} onPick={(p) => picked.push(p)} />);
  await typeIn(document.querySelector("input")!, query);
  await waitFor(() => assert.equal(document.querySelectorAll("[role=option]").length, results.length));
  return [...document.querySelectorAll("[role=option] .place-name")].map((r) => r.textContent!.trim());
}

test("pharmacy: the nearest leads though another is named just that, and Enter takes it", async () => {
  const picked: Place[] = [];
  const rows = await rowsFor("pharmacy near me", [row("Pharmacy", -77.05, "pharmacy"), row("CVS", -77.01, "pharmacy"), row("Pharmacy School", -77.001, "university", false)], picked);
  assert.deepEqual(rows, ["CVS Pharmacy", "Pharmacy", "Pharmacy School University"]);
  await press(document.querySelector("input")!, "Enter");
  assert.deepEqual(picked.map((p) => p.name), ["CVS"]);
});

test("restroom: an unnamed one is a Restroom, said once; a named one says both", async () => {
  assert.deepEqual(await rowsFor("restroom", [row("Restroom", -77.001, "toilets"), row("Peirce Barn", -77.01, "toilets")]), ["Restroom", "Peirce Barn Restroom"]);
});
