// The docks and stops kept with the fallback maps (lib/offlinePlaces.ts), and what they give with our server out of
// reach: the map's docks and stops, the place search, a bikeshare trip (lib/offlineShare.ts). Made-up places only.
import { test, beforeEach } from "node:test";
import assert from "node:assert/strict";
import { gzipSync } from "node:zlib";
import type { LonLat } from "./geo.ts";
import { haversineM } from "./geo.ts";
import { dockCounts, docksPath, loadDocks, setKeptDocks } from "./bikeshareDocks.ts";
import { CORRIDOR_GRAPH_VERSION, GRAPH_DEG } from "./offlineRouter.ts";
import { PLACES_FRESH_MS, PLACES_OLD_MS, keepPlaces, keptDocks, keptStops, placesNear, readPlaces, setPlacesStoreForTest, type SquarePlaces } from "./offlinePlaces.ts";
import { dockedOffline, fallbackSaid, forgetOfflinePlan, planOffline, transitSaid } from "./offlinePlan.ts";
import { dockPairs } from "./offlineShare.ts";
import { searchOffline } from "./offlineSearch.ts";
import { indexedDbStore } from "./regionPack.ts";

const items = new Map<string, string>();
(globalThis as { window?: unknown }).window ??= globalThis;
Object.defineProperty(globalThis, "localStorage", {
  configurable: true,
  value: { getItem: (k: string) => items.get(k) ?? null, setItem: (k: string, v: string) => void items.set(k, v), removeItem: (k: string) => void items.delete(k) },
});

const LAT = 38.9;
const at = (eastM: number, northM: number): LonLat => [-77 + eastM / (111_195 * Math.cos((LAT * Math.PI) / 180)), LAT + northM / 111_195];
const SQUARE = "-308_155";
const NEXT = "-307_155";
const FACTORS = [1, 1, 1, 1, 1.2, 1.5, 2, 3, 4, 6, 12];

/** Streets 200 m apart, 20 x 12. */
const [COLS, ROWS] = [20, 12];
const nodes: number[] = [];
const edges: number[] = [];
for (let r = 0; r < ROWS; r++) for (let c = 0; c < COLS; c++) {
  nodes.push(...at(c * 200, r * 200).map((v) => Math.round(v / GRAPH_DEG)));
  if (c + 1 < COLS) edges.push(r * COLS + c, r * COLS + c + 1, 200, 2, 0, r);
  if (r + 1 < ROWS) edges.push(r * COLS + c, (r + 1) * COLS + c, 200, 2, 0, ROWS + c);
}
const names = [...Array.from({ length: ROWS }, (_, i) => `Row ${i}`), ...Array.from({ length: COLS }, (_, i) => `Col ${i}`)];
const PLACE_KINDS = ["town", "park", "trailhead", "station"];
const MAP = new Uint8Array(gzipSync(JSON.stringify({ v: CORRIDOR_GRAPH_VERSION, nodes, edges, shapes: Array(edges.length / 6).fill(0), names, border: 0, places: [["Mill Station", 3, ...at(2000, 1000).map((v) => Math.round(v / GRAPH_DEG))]], place_kinds: PLACE_KINDS }))).buffer as ArrayBuffer;
const packStore = { get: async () => MAP, put: async () => undefined, delete: async () => undefined };

const dock = (system: number, id: string, eastM: number, northM: number) => [system, id, `Dock ${id}`, ...at(eastM, northM)] as [number, string, string, number, number];
const PLACES: SquarePlaces = {
  systems: [{ id: "made", name: "Made Bikeshare", ebikes: true, classic: true }, { id: "other", name: "Other Bikes", ebikes: true, classic: false }],
  docks: [dock(0, "a", 200, 0), dock(0, "b", 400, 200), dock(0, "y", 3000, 1600), dock(0, "z", 3400, 1800), dock(1, "o", 3600, 2000)],
  stop_systems: ["Made Rail", "Made Bus", "Made Ferry"],
  stops: [
    [0, "Mill Station", ...at(2010, 1000), "rail", "yes"],
    [0, "Mill Hill", ...at(3000, 200), "rail", "no"],
    [1, "Mill Rd & Row St", ...at(1000, 1000), "bus", "unclear"],
    [2, "Mill Landing", ...at(200, 2000), "ferry", "yes"],
  ],
};

let kept: Map<string, SquarePlaces>;
function keepMap(...squares: string[]): void {
  const map = { id: "made", name: "Made up", buildId: "b", bytes: 1, sha256: "s", levelFactor: FACTORS, levelFactors: { bikeshare: FACTORS, "bike-transit": FACTORS }, key: "made", squares: Object.fromEntries(squares.map((id) => [id, [1, `sha${id}`]])) };
  items.set("routemaker.regionPacks", JSON.stringify(squares.length ? [map] : []));
}
beforeEach(() => {
  items.clear();
  forgetOfflinePlan();
  kept = new Map();
  setPlacesStoreForTest({ get: async (id) => kept.get(id) ?? null, put: async (id, p) => void kept.set(id, p), delete: async (ids) => ids.forEach((id) => kept.delete(id)), keys: async () => [...kept.keys()] });
  keepMap(SQUARE);
});

const server = (answer: (square: string) => Response) => {
  const asked: string[] = [];
  const fetcher = (async (url: string) => (asked.push(new URL(url, "http://x").searchParams.get("square")!), answer(asked[asked.length - 1]))) as unknown as typeof fetch;
  return { asked, fetcher };
};
const given = (places: Partial<SquarePlaces> = {}) => () => Response.json({ square: "any", ...PLACES, ...places });

// ---- Kept ----------------------------------------------------------------------------------------------------------

test("each kept square's places are fetched once, asked again when old, and go with the square", async (t) => {
  t.mock.timers.enable({ apis: ["Date"], now: 1_800_000_000_000 });
  keepMap(SQUARE, NEXT);
  const { asked, fetcher } = server(given());
  await keepPlaces(false, fetcher);
  assert.deepEqual(asked.sort(), [SQUARE, NEXT].sort());
  await keepPlaces(true, fetcher);
  assert.equal(asked.length, 2, "fresh");
  t.mock.timers.tick(PLACES_FRESH_MS + 1);
  await keepPlaces(false, fetcher);
  assert.equal(asked.length, 2, "not for a day's change off Wi-Fi");
  await keepPlaces(true, fetcher);
  assert.equal(asked.length, 4);
  t.mock.timers.tick(PLACES_OLD_MS + 1);
  await keepPlaces(false, fetcher);
  assert.equal(asked.length, 6);
  keepMap(NEXT);
  await keepPlaces(false, fetcher);
  assert.deepEqual([...kept.keys()], [NEXT]);
});

test("a part the server cannot read keeps the older copy, and is asked for again", async () => {
  await keepPlaces(false, server(given()).fetcher);
  items.delete("routemaker.offlinePlaces");
  const { asked, fetcher } = server(given({ docks: null, systems: [], stops: [] }));
  await keepPlaces(false, fetcher);
  assert.equal(kept.get(SQUARE)!.docks!.length, 5);
  assert.equal(kept.get(SQUARE)!.systems.length, 2);
  assert.deepEqual(kept.get(SQUARE)!.stops, []);
  await keepPlaces(false, fetcher);
  assert.equal(asked.length, 2);
});

test("a failure, an older server or a sign-in page changes nothing, and is not pressed", async () => {
  kept.set(SQUARE, PLACES);
  keepMap(...Array.from({ length: 12 }, (_, i) => `-${300 + i}_155`));
  for (const answer of [() => new Response("{}", { status: 404 }), () => new Response("<html>Sign in</html>"), () => { throw new TypeError("Failed to fetch"); }]) {
    const { asked, fetcher } = server(answer);
    await keepPlaces(true, fetcher);
    assert.ok(asked.length <= 4, `${asked.length}`);
    assert.deepEqual([...kept.keys()], [SQUARE]);
  }
  assert.equal(readPlaces({ systems: [], stop_systems: [], docks: [[0, "a"]], stops: null }), null);
});

// ---- The map -------------------------------------------------------------------------------------------------------

setKeptDocks(keptDocks);
const VIEW = docksPath({ west: -77, south: 38.9, east: -76.95, north: 38.93 }, 14)!;

test("the map's docks with our server out of reach: the kept ones, never a count of 0", async () => {
  kept.set(SQUARE, PLACES);
  const lost = async () => { throw new TypeError("Failed to fetch"); };
  const answer = await loadDocks(VIEW, lost);
  assert.equal(answer?.docks.length, 5);
  assert.equal(answer!.availability, "unknown");
  assert.ok(answer!.docks.every((d) => dockCounts(d).join() === "Bike and dock counts unknown"));
  const live = { availability: "live", as_of: null, docks: [], free_bikes: [], operators: [], credit: [] };
  assert.equal((await loadDocks(VIEW, async () => ({ ok: true, json: async () => live })))?.docks.length, 0, "the server's word is taken");
  assert.equal(await loadDocks(VIEW, async () => ({ ok: false, status: 422, json: async () => ({}) })), null, "a refusal is not an outage");
  assert.equal((await keptDocks(`${VIEW}&operators=other`))?.docks.length, 1);
  keepMap();
  assert.equal(await loadDocks(VIEW, lost), null, "none kept");
});

test("the map's stops: bus stops only close in", async () => {
  kept.set(SQUARE, PLACES);
  const box = (zoom: number) => `w=-77&s=38.9&e=-76.9&n=39&zoom=${zoom}`;
  assert.deepEqual((await keptStops(box(12), 16))!.map((s) => s.name), ["Mill Station", "Mill Hill", "Mill Landing"]);
  assert.equal((await keptStops(box(16), 16))!.length, 4);
  assert.equal(await keptStops("w=-90&s=38.9&e=-89&n=39&zoom=16", 16), null);
});

// ---- The search ----------------------------------------------------------------------------------------------------

test("the search finds kept docks and stops, a station the map names already once, bus stops last", async () => {
  kept.set(SQUARE, PLACES);
  const found = await searchOffline("mill", at(1000, 1000), 10, packStore);
  assert.equal(found.filter((p) => p.name === "Mill Station").length, 1);
  assert.deepEqual(new Set(found.map((p) => p.name)), new Set(["Mill Station", "Mill Hill", "Mill Landing", "Mill Rd & Row St"]));
  assert.equal(found[found.length - 1].name, "Mill Rd & Row St");
  assert.equal((await searchOffline("dock y", at(0, 0), 10, packStore))[0]?.name, "Dock y");
  assert.ok((await searchOffline("foggy bottom", [-77.05, 38.9], 10, packStore)).some((p) => /Foggy Bottom/.test(p.name)), "Metro's come with the app");
});

// ---- A bikeshare trip ----------------------------------------------------------------------------------------------

const TRIP = [at(0, 0), at(3400, 2000)];

test("a bikeshare trip: walk to a dock, ride, walk on, in one system, its counts unknown", async () => {
  kept.set(SQUARE, PLACES);
  const route = await planOffline(TRIP, "bikeshare", { bike: "classic" }, packStore);
  const plan = route?.bikeshare;
  assert.ok(route && plan);
  assert.deepEqual([plan.start.name, plan.end.name], ["Dock a", "Dock z"], "Other Bikes' dock is nearer the end, and not this system's");
  assert.equal(plan.start.bikes_available, null);
  assert.equal(plan.end.docks_available, null);
  assert.equal(plan.counts_published, false);
  assert.ok(Math.abs(plan.walk_start!.distance_m - 200) < 5, `${plan.walk_start!.distance_m}`);
  assert.ok(Math.abs(plan.walk_end!.distance_m - 200) < 5);
  assert.ok(Math.abs(route.distance_m - 5000) < 10, `${route.distance_m}`);
  assert.ok(Math.abs(route.duration_s - 5000 / (13 / 3.6)) < 60, `at a share bike's pace: ${route.duration_s}`);
  assert.equal(plan.total_s, plan.walk_s + plan.dock_s + plan.ride_s);
  assert.match(plan.notes.join(), /Bike counts unknown/);
});

test("a dock not working: the next nearest; a dock chosen: that one", async () => {
  kept.set(SQUARE, PLACES);
  const plan = async (dials: object) => (await planOffline(TRIP, "bikeshare", { bike: "classic", ...dials }, packStore))?.bikeshare;
  assert.equal((await plan({ avoidStations: ["a"] }))?.start.name, "Dock b");
  assert.equal((await plan({ avoidStations: ["z"] }))?.end.name, "Dock y");
  const chosen = await plan({ pickupStation: "b", dropoffStation: "y" });
  assert.deepEqual([chosen?.start.name, chosen?.end.name], ["Dock b", "Dock y"]);
});

test("a dock across a river is as far as the bridge: the walk is found on the map, not in a straight line", async () => {
  // The same streets, rows 0 to 5 joined to the rest only at the last column.
  const cut = edges.reduce<number[]>((out, _, i) => (i % 6 || (Math.floor(edges[i] / COLS) === 5 && Math.floor(edges[i + 1] / COLS) === 6 && edges[i] % COLS !== COLS - 1) ? out : [...out, ...edges.slice(i, i + 6)]), []);
  const river = new Uint8Array(gzipSync(JSON.stringify({ v: CORRIDOR_GRAPH_VERSION, nodes, edges: cut, shapes: Array(cut.length / 6).fill(0), names, border: 0, places: [], place_kinds: PLACE_KINDS }))).buffer as ArrayBuffer;
  kept.set(SQUARE, { ...PLACES, docks: [dock(0, "far", 0, 1200), dock(0, "near", 0, 400), dock(0, "z", 3400, 1800)] });
  const plan = (await planOffline([at(0, 1000), at(3400, 2000)], "bikeshare", {}, { ...packStore, get: async () => river }))?.bikeshare;
  assert.equal(plan?.start.name, "Dock near");
  assert.ok(plan.walk_start!.distance_m < 700, `${plan.walk_start!.distance_m}`);
});

test("walking as quick as the trip by bike is said", async () => {
  kept.set(SQUARE, { ...PLACES, docks: [dock(0, "a", 0, 600), dock(0, "b", 800, 600)] });
  const plan = (await planOffline([at(0, 0), at(800, 0)], "bikeshare", {}, packStore))?.bikeshare;
  assert.ok(plan?.walk_instead && plan.walk_instead.duration_s < plan.total_s);
  assert.deepEqual(plan.note_kinds, ["counts", "walk_instead"]);
  kept.set(SQUARE, PLACES);
  assert.equal((await planOffline(TRIP, "bikeshare", {}, packStore))?.bikeshare?.walk_instead, null);
});

test("no bikeshare trip with no dock in reach, none kept, or for a party", async () => {
  kept.set(SQUARE, { ...PLACES, docks: [dock(0, "a", 200, 0), dock(1, "o", 3400, 2000)] });
  assert.equal(await planOffline(TRIP, "bikeshare", { bike: "classic" }, packStore), null, "the other end's is another system's");
  kept.set(SQUARE, { ...PLACES, docks: null });
  assert.equal(await planOffline(TRIP, "bikeshare", {}, packStore), null);
  kept.set(SQUARE, PLACES);
  assert.equal(await planOffline(TRIP, "bikeshare", { party: 2 }, packStore), null);
});

test("a system with no classic bikes is not one for a classic bike", async () => {
  kept.set(SQUARE, PLACES);
  const { docks } = await placesNear([at(3600, 2000)], 2);
  assert.equal(dockPairs(at(3600, 2000), at(0, 0), docks, { bike: "ebike" })[0], undefined, "the nearest system has one dock");
  assert.equal(dockPairs(at(3600, 2000), at(0, 0), docks, { bike: "classic" })[0]?.from.name, "Dock z");
});

test("on a ride, another drop-off dock: the ride there and the walk on, both on the phone", async (t) => {
  t.mock.method(indexedDbStore, "get", async () => MAP);
  const end = at(3400, 2000);
  const found = await dockedOffline(at(1000, 0), at(3000, 1600), end, "default", "classic");
  assert.ok(found?.walk);
  assert.ok(haversineM(found.route.geometry.coordinates.at(-1)!, at(3000, 1600)) < 30);
  assert.ok(Math.abs(found.walk.distance_m - 800) < 20, `${found.walk.distance_m}`);
  assert.equal((await dockedOffline(at(1000, 0), at(3000, 1600), null, "default", "classic"))?.walk, null);
  assert.equal(await dockedOffline(at(1000, 0), at(90_000, 1600), end, "default"), null);
});

// ---- Transit -------------------------------------------------------------------------------------------------------

test("own bike + transit: a ride to a station is planned, a trip anywhere else is not, and the times are not made up", async () => {
  kept.set(SQUARE, PLACES);
  const to = (end: LonLat) => planOffline([at(0, 0), end], "bike-transit", {}, packStore);
  const route = await to(at(3000, 200));
  assert.ok(route);
  assert.equal(route.transit, undefined);
  assert.match(fallbackSaid(route), /^Train and bus times need a connection\./);
  assert.ok(await to(at(200, 2000)), "a ferry dock");
  assert.equal(await to(at(1000, 1000)), null, "a bus stop");
  assert.equal(await to(at(3600, 1400)), null);
  assert.equal(transitSaid("default", TRIP), null);
  assert.match(transitSaid("bike-transit", TRIP)!, /You can plan a ride to a station\.$/);
  assert.equal(transitSaid("walk-transit", TRIP), "Train and bus times need a connection.");
  keepMap();
  assert.equal(transitSaid("bike-transit", TRIP), null, "no map kept: the error as before");
});
