// Place search with no signal (lib/offlineSearch.ts): saved places on this device, recent places, and a kept map's
// named places and streets. Synthetic places only.
import { test, beforeEach } from "node:test";
import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { gzipSync } from "node:zlib";
import type { LonLat } from "./geo.ts";
import { CORRIDOR_GRAPH_VERSION, GRAPH_DEG } from "./offlineRouter.ts";
import { matchScore, packMatches, savedMatches, searchOffline, words } from "./offlineSearch.ts";
import { forgetOfflinePlan } from "./offlinePlan.ts";
import { ACCOUNT_COPY_KEY, DEVICE_KEY } from "./myGo.ts";
import { FAVORITES_COPY_KEY } from "./favoritePlaces.ts";
import { RECENT_PLACES_KEY } from "./recentPlaces.ts";
import { downloadPack, fetchPackList, type PackStore } from "./regionPack.ts";
import { GeoGate, fetchPlaces, nearestFirst, searchSender, type Place } from "./geocode.ts";
import { OUT } from "./plannerOut.ts";

const items = new Map<string, string>();
// lib/myGo.ts reads window.localStorage, as the page has it.
(globalThis as { window?: unknown }).window ??= globalThis;
Object.defineProperty(globalThis, "localStorage", {
  configurable: true,
  value: {
    getItem: (k: string) => items.get(k) ?? null,
    setItem: (k: string, v: string) => void items.set(k, v),
    removeItem: (k: string) => void items.delete(k),
  },
});
beforeEach(() => {
  items.clear();
  forgetOfflinePlan();
});

const at = (lon: number, lat: number) => [Math.round(lon / GRAPH_DEG), Math.round(lat / GRAPH_DEG)];
// Rock Creek Trail in two stretches far apart, K Street, and three named places.
const GRAPH = {
  v: CORRIDOR_GRAPH_VERSION,
  nodes: [...at(-77.05, 38.95), ...at(-77.049, 38.951), ...at(-77.05, 39.05), ...at(-77.049, 39.051), ...at(-77.03, 38.9), ...at(-77.02, 38.9)],
  edges: [0, 1, 150, 2, 0, 0, 2, 3, 150, 2, 0, 0, 4, 5, 870, 6, 0, 1],
  names: ["Rock Creek Trail", "K Street NW"],
  places: [
    ["Café Rose", 4, ...at(-77.031, 38.901)],
    ["Rock Creek Park", 1, ...at(-77.045, 38.96)],
    ["Kensington", 0, ...at(-77.07, 39.03)],
  ],
  place_kinds: ["town", "park", "trailhead", "station", "food", "shop", "bike", "sight", "place", "peak"],
};

test("words: lower case, no accents or punctuation; each word typed begins a word of the name", () => {
  assert.deepEqual(words("Café  Rose's, N.W."), ["cafe", "rose", "s", "n", "w"]);
  assert.equal(matchScore(words("rock cr"), "Rock Creek Trail"), 2, "begins with it");
  assert.equal(matchScore(words("creek"), "Rock Creek Trail"), 1, "a word of it");
  assert.equal(matchScore(words("reek"), "Rock Creek Trail"), 0, "not inside a word");
  assert.equal(matchScore(words("cafe"), "Café Rose"), 2);
  assert.equal(matchScore([], "Anything"), 0);
});

test("a kept map's places and streets, each street at its stretch nearest the spot", () => {
  const near: LonLat = [-77.05, 39.05];
  const found = packMatches(GRAPH as never, words("rock creek"), near);
  const trail = found.find((f) => f.place.name === "Rock Creek Trail");
  assert.ok(trail);
  assert.equal(trail.place.kind, "street");
  assert.ok(trail.place.lat > 39, "the stretch near the spot, not the one 10 km south");
  const park = found.find((f) => f.place.name === "Rock Creek Park");
  assert.equal(park?.place.kind, "park");
  assert.equal(packMatches(GRAPH as never, words("cafe"), null)[0]?.place.kind, "food");
});

test("a kept map's station is found before the nearer street named for it, and the street when it is asked for", () => {
  const near: LonLat = [-77.0434, 38.9096];
  const graph = {
    ...GRAPH,
    nodes: [...at(-77.0081, 38.8975), ...at(-77.0071, 38.8969)],
    edges: [0, 1, 110, 2, 0, 0],
    names: ["Union Station Drive Northeast"],
    places: [["Union Station", 3, ...at(-77.007414, 38.897766)]],
  };
  const order = (q: string) => packMatches(graph as never, words(q), near).sort((a, b) => a.rank - b.rank || a.distM - b.distM).map((f) => f.place.name);
  assert.deepEqual(order("union station"), ["Union Station", "Union Station Drive Northeast"]);
  assert.deepEqual(order("union station dr"), ["Union Station Drive Northeast"]);
});

test("a kept map's nearest branch comes first, though one far away is named just what was typed", () => {
  const near: LonLat = [-77.0434, 38.9096];
  const graph = {
    ...GRAPH,
    names: [],
    places: [["Giant", 5, ...at(-76.78, 38.99)], ["Giant Food", 5, ...at(-77.0425, 38.9105)], ["Kensington", 0, ...at(-77.07, 39.03)], ["Kensington Books", 5, ...at(-77.043, 38.9097)]],
  };
  const order = (q: string) => packMatches(graph as never, words(q), near).sort((a, b) => a.rank - b.rank || a.distM - b.distM).map((f) => f.place.name);
  assert.deepEqual(order("giant"), ["Giant Food", "Giant"]);
  assert.deepEqual(order("kensington"), ["Kensington", "Kensington Books"]);
});

// The v0.54.0 try-out on beta: "Safeway" put one 14 miles off above the shop 0.3 miles away.
test("a far gas station or the like named as a shop is does not come before the nearest shop; a school of its own name still leads", () => {
  const near: LonLat = [-77.0434, 38.9096];
  const graph = {
    ...GRAPH,
    names: [],
    places: [
      ["Safeway", 8, ...at(-76.78, 38.99)],
      ["Safeway", 5, ...at(-77.0425, 38.914)],
      ["Safeway Pharmacy", 5, ...at(-77.03, 38.93)],
      ["Mill College", 8, ...at(-77.02, 38.93)],
      ["Mill College Books", 5, ...at(-77.043, 38.9097)],
      ["Mill College", 4, ...at(-76.9, 38.93)],
    ],
  };
  const found = (q: string) => packMatches(graph as never, words(q), near).sort((a, b) => a.rank - b.rank || a.distM - b.distM).map((f) => f.place);
  const said = (places: Place[]) => places.map((p) => `${p.name} ${p.lon.toFixed(4)}`);
  const [SHOP, PHARMACY, FAR] = ["Safeway -77.0425", "Safeway Pharmacy -77.0300", "Safeway -76.7800"];
  assert.deepEqual(said(found("safeway")), [SHOP, PHARMACY, FAR]);
  // As the search box lists them.
  assert.deepEqual(said(nearestFirst(found("safeway"), near, "safeway")), [SHOP, PHARMACY, FAR]);
  assert.deepEqual(nearestFirst(found("mill college"), near, "mill college").map((p) => `${p.name} ${p.kind}`), ["Mill College place", "Mill College Books shop", "Mill College food"], "though a café far off has its name");
});

// Stephen, 2026-12-29: "Fix the gap."
for (const [map, kinds, station] of [["an older map", GRAPH.place_kinds, 8], ["old and new map squares joined", [...GRAPH.place_kinds, "fuel"], 8], ["a map that says which are gas stations", [...GRAPH.place_kinds, "fuel"], 10]] as const) {
  test(`${map}: a far "Giant" gas station comes after the nearer Giant Food, a college before its nearer bookstore`, () => {
    const near: LonLat = [-77.0434, 38.9096];
    const places = [
      ["Giant", station, ...at(-76.78, 38.99)],
      ["Giant Food", 5, ...at(-77.0425, 38.914)],
      ["Mill College", 8, ...at(-77.02, 38.93)],
      ["Mill College Books", 5, ...at(-77.043, 38.9097)],
    ];
    const listed = (q: string) => {
      const found = packMatches({ ...GRAPH, names: [], places, place_kinds: kinds } as never, words(q), near).sort((a, b) => a.rank - b.rank || a.distM - b.distM).map((f) => f.place);
      const names = found.map((p) => p.name);
      assert.deepEqual(nearestFirst(found, near, q).map((p) => p.name), names, "the search box's order is the same");
      return names;
    };
    assert.deepEqual(listed("giant"), ["Giant Food", "Giant"]);
    assert.deepEqual(listed("mill college"), ["Mill College", "Mill College Books"]);
  });
}

test("saved places: Home and Work by their words or names, then recent places", () => {
  items.set(ACCOUNT_COPY_KEY, JSON.stringify({ open_in: "", ride: "", home: { lon: -77.0, lat: 38.9, label: "Apartment" } }));
  items.set(FAVORITES_COPY_KEY, JSON.stringify({ places: [{ lon: -77.04, lat: 38.92, label: "Office", work: true }, { lon: -77.1, lat: 38.95, label: "Mom's", work: false }] }));
  items.set(RECENT_PLACES_KEY, JSON.stringify([{ name: "Hardware Store", label: "Hardware Store, DC", lon: -77.01, lat: 38.91, kind: "shop", at: Date.now() }]));
  assert.deepEqual(savedMatches(words("home"), null).map((f) => f.place.name), ["Apartment"]);
  assert.deepEqual(savedMatches(words("apart"), null).map((f) => f.place.name), ["Apartment"]);
  assert.deepEqual(savedMatches(words("work"), null).map((f) => f.place.name), ["Office"]);
  assert.deepEqual(savedMatches(words("mom"), null).map((f) => f.place.name), ["Mom's"]);
  const hardware = savedMatches(words("hardware"), null);
  assert.deepEqual(hardware.map((f) => [f.place.name, f.rank]), [["Hardware Store", 1]]);
});

test("signed in with no Home on the account, the device's own signed-out Home is not offered", () => {
  items.set(DEVICE_KEY, JSON.stringify({ open_in: "", ride: "", home: { lon: -77.0, lat: 38.9, label: "Old flat" } }));
  assert.deepEqual(savedMatches(words("home"), null).map((f) => f.place.name), ["Old flat"], "signed out: the device's Home");
  items.set(ACCOUNT_COPY_KEY, JSON.stringify({ open_in: "", ride: "" }));
  assert.deepEqual(savedMatches(words("home"), null), []);
});

// ---- With a kept map --------------------------------------------------------------------------------------------

const GZ = gzipSync(JSON.stringify(GRAPH));
const LISTED = {
  build_id: "20261203T000000Z",
  level_factor: [1, 1, 1, 1, 1.2, 1.5, 2, 3, 4, 6, 12],
  box: [-78, 38, -76, 40],
  packs: [{ id: "dc-nova", name: "Washington and Northern Virginia", bytes: GZ.byteLength, sha256: createHash("sha256").update(GZ).digest("hex"), url: "/offline-packs/p/dc-nova.json.gz", area: { shape: [[[[-78, 38], [-76, 38], [-76, 40], [-78, 40], [-78, 38]]]], far: false }, replaces: [] }],
};

async function keep(): Promise<PackStore> {
  const list = await fetchPackList(async () => new Response(JSON.stringify(LISTED)));
  assert.ok(list);
  const bytes = new Map<string, ArrayBuffer>();
  const store: PackStore = { put: async (k, b) => void bytes.set(k, b), get: async (k) => bytes.get(k) ?? null, delete: async (k) => void bytes.delete(k) };
  assert.equal(await downloadPack(list.packs[0], list, (async () => new Response(GZ)) as unknown as typeof fetch, store), "kept");
  return store;
}

test("with no signal the search box finds saved places first, then the kept map's, nearest first", async () => {
  // A saved place named like a street: it comes first.
  items.set(FAVORITES_COPY_KEY, JSON.stringify({ places: [{ lon: -77.0, lat: 38.9, label: "K Street office", work: false }] }));
  // No map kept: saved places alone.
  assert.deepEqual((await searchOffline("k street", [-77.03, 38.9])).map((p) => p.name), ["K Street office"]);
  const store = await keep();
  const offline = (q: string, near: LonLat | undefined) => searchOffline(q, near, store);
  // The kept map's places and streets after the saved ones: the café by its name, accents or not.
  assert.deepEqual((await offline("cafe", [-77.03, 38.9])).map((p) => [p.name, p.kind]), [["Café Rose", "food"]]);
  assert.deepEqual((await offline("kensington", undefined)).map((p) => p.kind), ["town"]);
  const unreachable = async () => ({ ok: false as const, status: 0 });
  const send = searchSender(new GeoGate(), () => [-77.03, 38.9], unreachable, offline);
  const answer = await send("k street");
  assert.ok(answer.ok);
  assert.deepEqual(answer.places.map((p) => p.name), ["K Street office", "K Street NW"]);
  // The server answering, even with nothing: its answer, never the phone's.
  const server = searchSender(new GeoGate(), () => undefined, async () => ({ ok: true as const, places: [], attribution: [] }), offline);
  assert.deepEqual(await server("k street"), { ok: true, places: [], attribution: [] });
  // Refused (a 429): said as before.
  const busy = searchSender(new GeoGate(), () => undefined, async () => ({ ok: false as const, status: 429 }), offline);
  assert.deepEqual(await busy("k street"), { ok: false, status: 429 });
  // The search down (a 502): asked once more, and then the phone's own.
  const down = searchSender(new GeoGate(), () => undefined, async () => ({ ok: false as const, status: 502 }), offline);
  assert.deepEqual(await down("k street"), { ok: false, status: 502 });
  assert.ok((await down("k street")).ok);
  // Another's page (500), or no answer at all with the server out of reach: the phone's own at once.
  const page = searchSender(new GeoGate(), () => undefined, async () => ({ ok: false as const, status: 500 }), offline);
  assert.ok((await page("k street")).ok);
  const stalled = searchSender(new GeoGate(), () => undefined, () => new Promise(() => {}), offline, async () => OUT);
  assert.ok((await stalled("k street")).ok);
  // Nothing found offline: the failure as before.
  const none = searchSender(new GeoGate(), () => undefined, unreachable, async () => []);
  assert.deepEqual(await none("zzz"), { ok: false, status: 0 });
});

test("a firewall's own page for a search counts as the server not reached, our own refusal does not", async () => {
  const ask = (answer: Response) => fetchPlaces("/api/geocode?q=k", async () => answer);
  assert.deepEqual(await ask(new Response("<html>Blocked</html>", { status: 403 })), { ok: false, status: 0 });
  assert.deepEqual(await ask(new Response('{"error":"x"}', { status: 400 })), { ok: false, status: 400 });
});
