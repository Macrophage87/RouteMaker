// The place whose name was typed leads the search box, ahead of a nearer street named for it, and Enter picks it.
import { test } from "node:test";
import assert from "node:assert/strict";
import { press, render, type as typeIn } from "./testSupport/render.ts";
import { waitFor } from "./testSupport/cellSite.ts";
import { PlaceSearch } from "./PlaceSearch.tsx";
import { GeoGate, type Place } from "./lib/geocode.ts";

const place = (name: string, osm_key: string, osm_value: string, lon: number, lat: number) => ({ name, label: `${name}, Near Northeast, NoMa`, kind: "other", osm_key, osm_value, lon, lat });
const results = [
  place("Union Station", "railway", "station", -77.007414, 38.897766),
  place("Union Station Plaza", "leisure", "park", -77.006481, 38.896517),
  place("Union Station Drive Northeast", "highway", "tertiary", -77.007625, 38.897189),
];
globalThis.fetch = (async () => Response.json({ results, attribution: [] })) as typeof fetch;

test("Union Station typed from the Lincoln Memorial: the station is the first row, and Enter goes there", async () => {
  const from: [number, number] = [-77.0502, 38.8893];
  const picked: Place[] = [];
  await render(<PlaceSearch variant="go" pointCount={0} full={false} gate={new GeoGate()} bias={() => from} origin={() => from} onPick={(p) => picked.push(p)} />);
  const input = document.querySelector("input")!;
  await typeIn(input, "Union Station");
  await waitFor(() => assert.equal(document.querySelectorAll("[role=option]").length, 3));
  assert.match(document.querySelector("[role=option]")!.textContent ?? "", /^Union Station\s*Rail station/);
  await press(input, "Enter");
  assert.deepEqual(picked.map((p) => p.name), ["Union Station"]);
});
