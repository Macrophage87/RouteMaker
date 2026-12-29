// A crossing and a trail's mile in the search box: they lead with what they are, in the page's language, and Enter takes the first.
import { test } from "node:test";
import assert from "node:assert/strict";
import { press, render, type as typeIn } from "./testSupport/render.ts";
import { waitFor } from "./testSupport/cellSite.ts";
import { PlaceSearch } from "./PlaceSearch.tsx";
import { GeoGate, type Place } from "./lib/geocode.ts";
import { ES } from "./i18n/es.ts";
import { setCatalogForTest, setLanguageForTest } from "./lib/i18n.ts";

const FROM: [number, number] = [-77.0, 38.91];
const own = (name: string, osm_value: string) => ({ name, label: name, kind: "other", osm_type: null, osm_id: null, osm_key: null, osm_value, lon: -77.03195, lat: 38.91696 });
const shop = { name: "U Street Corner Shop", label: "U Street Corner Shop, Washington", kind: "house", osm_type: "N", osm_id: 5, osm_key: "shop", osm_value: "convenience", lon: -77.001, lat: 38.91 };

async function rowsFor(query: string, results: unknown[], picked: Place[] = []): Promise<string[]> {
  globalThis.fetch = (async () => Response.json({ results, attribution: [] })) as typeof fetch;
  await render(<PlaceSearch variant="go" pointCount={0} full={false} gate={new GeoGate()} bias={() => FROM} origin={() => FROM} onPick={(p) => picked.push(p)} />);
  await typeIn(document.querySelector("input")!, query);
  await waitFor(() => assert.equal(document.querySelectorAll("[role=option]").length, results.length));
  return [...document.querySelectorAll("[role=option] .place-name")].map((r) => r.textContent!.trim());
}

test("U and 14th: the crossing leads a nearer shop, and Enter takes it", async () => {
  const picked: Place[] = [];
  const rows = await rowsFor("U and 14th", [own("U Street Northwest & 14th Street Northwest", "intersection"), shop], picked);
  assert.deepEqual(rows, ["U Street Northwest & 14th Street Northwest Intersection", "U Street Corner Shop Shop"]);
  await press(document.querySelector("input")!, "Enter");
  assert.deepEqual(picked.map((p) => [p.name, p.lon, p.lat]), [["U Street Northwest & 14th Street Northwest", -77.03195, 38.91696]]);
});

test("a trail's mile says so", async () => {
  assert.deepEqual(await rowsFor("CCT mile 3", [own("Capital Crescent Trail mile 3", "trail_mile")]), ["Capital Crescent Trail mile 3 Trail mile"]);
});

test("...and in Spanish on a Spanish page", async () => {
  setCatalogForTest("es", ES);
  setLanguageForTest("es");
  try {
    assert.deepEqual(await rowsFor("CCT mile 3", [own("Capital Crescent Trail mile 3", "trail_mile")]), ["Capital Crescent Trail mile 3 Milla del sendero"]);
  } finally {
    setLanguageForTest("en");
  }
});
