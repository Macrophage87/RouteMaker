// A place search that failed is asked again when the rider asks again: the same words typed over it, or Enter.
// v0.50.0 sent nothing for the same words, so the box kept saying "not available" until the words changed.
import { test } from "node:test";
import assert from "node:assert/strict";
import { press, render, type as typeIn } from "./testSupport/render.ts";
import { waitFor } from "./testSupport/cellSite.ts";
import { PlaceSearch } from "./PlaceSearch.tsx";
import { GeoGate } from "./lib/geocode.ts";

const charleston = { name: "Charleston", label: "Charleston, West Virginia", kind: "city", osm_key: "place", osm_value: "city", lon: -81.633, lat: 38.35 };
let down = true;
let asked = 0;
// A 500 is not retried by itself (a 502 or 503 is, once), so the rider's own try is the only one.
globalThis.fetch = (async () => {
  asked += 1;
  return down ? new Response("", { status: 500 }) : Response.json({ results: [charleston], attribution: [] });
}) as typeof fetch;

const NOT_AVAILABLE = /Place search is not available right now/;
const settle = () => new Promise((resolve) => setTimeout(resolve, 600));

async function failedSearch() {
  down = true;
  asked = 0;
  const near: [number, number] = [-81.6, 38.3];
  await render(<PlaceSearch variant="go" pointCount={0} full={false} gate={new GeoGate()} bias={() => near} onPick={() => {}} />);
  const input = document.querySelector("input")!;
  await typeIn(input, "Charleston");
  await waitFor(() => assert.match(document.body.textContent ?? "", NOT_AVAILABLE));
  assert.equal(asked, 1);
  down = false;
  return input;
}

const placesShown = () => [...document.querySelectorAll("[role=option]")].map((o) => o.textContent ?? "");

test("the same words typed again after a failed search ask again, and the place found shows", async () => {
  const input = await failedSearch();
  await typeIn(input, "Charleston");
  await waitFor(() => assert.ok(placesShown().some((row) => row.startsWith("Charleston"))));
  assert.equal(asked, 2);
  assert.doesNotMatch(document.body.textContent ?? "", NOT_AVAILABLE);
});

test("Enter after a failed search asks again", async () => {
  const input = await failedSearch();
  await press(input, "Enter");
  await waitFor(() => assert.ok(placesShown().some((row) => row.startsWith("Charleston"))));
  assert.equal(asked, 2);
});

test("Enter with a modifier key held after a failed search asks nothing more", async () => {
  const input = await failedSearch();
  for (const held of ["ctrlKey", "metaKey", "altKey", "shiftKey"] as const) await press(input, "Enter", { [held]: true });
  await settle();
  assert.equal(asked, 1);
  assert.match(document.body.textContent ?? "", NOT_AVAILABLE);
});

test("places found are kept: the same words typed again ask nothing more", async () => {
  const input = await failedSearch();
  await typeIn(input, "Charleston");
  await waitFor(() => assert.ok(placesShown().some((row) => row.startsWith("Charleston"))));
  await typeIn(input, "Charleston");
  await settle();
  assert.equal(asked, 2);
  assert.ok(placesShown().some((row) => row.startsWith("Charleston")));
});
