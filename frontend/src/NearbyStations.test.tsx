// The nearest stations to pick up from or return to, as the rider sees them (NearbyStations.tsx).
import { test } from "node:test";
import assert from "node:assert/strict";
import { click, nameOf, render } from "./testSupport/render.ts";
import { NearbyStations } from "./NearbyStations.tsx";
import type { LonLat } from "./lib/geo.ts";

const A: LonLat = [-77.04, 38.91];
const STATION = { station_id: "s1", name: "3rd & H St NE", lon: -77, lat: 38.9, percent_full: 82, distance_m: 320, bikes: 9, ebikes: 2, docks: 2, extra_m: null, on_the_way: null };

test("a station is a button named in one sentence, its facts shown apart, and pressed when chosen", async () => {
  globalThis.fetch = (async () => new Response(JSON.stringify({ action: "pickup", availability: "live", stations: [STATION], credit: "" }))) as typeof fetch;
  const chosen: unknown[] = [];
  const show = (pins: object) => render(<NearbyStations points={[A]} pins={pins} startOnly onChoose={(_action, station) => chosen.push(station?.station_id ?? null)} />);
  const screen = await show({});
  const name = "3rd & H St NE, 82% full: 7 classic, 2 e-bikes, 2 open docks, 0.2 mi (320 m)";
  const button = screen.button(name);
  assert.deepEqual([...button.querySelectorAll(".station-facts > span")].map((s) => s.textContent), ["82% full", "7 classic", "2 e-bikes", "2 open docks", "0.2 mi (320 m)"]);
  assert.equal(button.getAttribute("aria-pressed"), "false");
  assert.equal(screen.get("status").textContent, "1 station, nearest first.");
  assert.ok(screen.get("heading", "Nearby stations to pick up a bike"));
  await click(button);
  const picked = await show({ pickup: { id: "s1", name: "x", at: A } });
  const again = picked.container.querySelector<HTMLElement>(".station-choice")!;
  assert.equal(nameOf(again), name);
  assert.equal(again.getAttribute("aria-pressed"), "true");
  assert.match(picked.container.textContent ?? "", /Chosen/);
  await click(again);
  assert.deepEqual(chosen, ["s1", null]);
});

test("a system with no live counts has no station list", async () => {
  globalThis.fetch = (async () => new Response(JSON.stringify({ action: "pickup", availability: "unknown", counts_published: false, stations: [], credit: "OpenStreetMap" }))) as typeof fetch;
  const screen = await render(<NearbyStations points={[[-77.436, 37.54]]} pins={{}} startOnly onChoose={() => undefined} />);
  assert.equal(screen.text().trim(), "");
});
