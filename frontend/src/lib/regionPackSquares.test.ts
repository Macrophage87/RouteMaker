// The maps for no signal made of squares (lib/regionPack.ts, lib/openPacks.ts): kept once however many maps share them,
// resumed, updated and deleted a square at a time, and only those near a plan, a search or a ride opened.
import { beforeEach, test } from "node:test";
import assert from "node:assert/strict";
import { gzipSync } from "node:zlib";
import type { LonLat } from "./geo.ts";
import { SHA, cutSquares, filesOf, listing, madeNetwork, memoryStore, squareServer, type Files, type NamedMap } from "../testSupport/squareMaps.ts";
import { offlineRoute } from "./offlineRouter.ts";
import { forgetOfflinePlan, planOffline } from "./offlinePlan.ts";
import { searchOffline } from "./offlineSearch.ts";
import { openSquares, ridePacks } from "./openPacks.ts";
import { addRide, bytesToGet, clearPackOffer, downloadPack, downloads, fetchPackList, forgetPackList, keepCurrent, keptBytes, keptPacks, keptSquares, packOffer, refreshKeptPacks, removeAll, removePack, rideSquares, setRideMaps, stalePacks, type PackList } from "./regionPack.ts";
import { readRideMaps, ridesBytes } from "./ridePool.ts";

const items = new Map<string, string>();
(globalThis as { window?: unknown }).window ??= globalThis;
Object.defineProperty(globalThis, "localStorage", {
  configurable: true,
  value: { getItem: (k: string) => items.get(k) ?? null, setItem: (k: string, v: string) => void items.set(k, v), removeItem: (k: string) => void items.delete(k) },
});
beforeEach(() => {
  items.clear();
  clearPackOffer();
  forgetPackList();
  forgetOfflinePlan();
});

const NETWORK = madeNetwork(60, 50);
const FILES = filesOf(cutSquares(NETWORK));
const IDS = Object.keys(FILES).sort();
const x = (id: string) => Number(id.split("_")[0]);
// West and east, both with the two columns of squares between them.
const WEST: NamedMap = { id: "west", name: "West", squares: IDS.filter((id) => x(id) <= -308) };
const EAST: NamedMap = { id: "east", name: "East", squares: IDS.filter((id) => x(id) >= -309) };
const SHARED = WEST.squares.filter((id) => EAST.squares.includes(id));
const sha = (id: string, files: Files = FILES) => SHA(files[id]);

async function server(maps: NamedMap[] = [WEST, EAST], files = FILES, build = "20261225T000000Z", bytes = {}) {
  const now = squareServer({ files, list: listing(files, maps, build, bytes) });
  const list = async () => (await fetchPackList(now.fetcher)) as PackList;
  return { now, list };
}
const map = (list: PackList, id: string) => list.packs.find((p) => p.id === id)!;
const settle = async () => {
  while (downloads().active) await new Promise((r) => setTimeout(r, 1));
};

test("the list: maps of the squares the server has; anything odd left out", async () => {
  const { now, list } = await server([WEST, { ...EAST, kind: "corridor", replaces: ["nova"], far: true, squares: [...EAST.squares, "-1_1", "__proto__"] }]);
  const got = await list();
  assert.deepEqual(got.packs.map((p) => [p.id, p.kind, p.replaces, p.area?.far]), [["west", "area", [], false], ["east", "corridor", ["nova"], true]]);
  assert.deepEqual(Object.keys(map(got, "east").squares!), EAST.squares);
  assert.equal(map(got, "west").bytes, WEST.squares.reduce((sum, id) => sum + FILES[id].byteLength, 0));
  now.list = { ...listing(FILES, [WEST]), squares_dir: "https://example.com/" };
  assert.deepEqual((await list()).packs, [], "served from elsewhere: refused");
});

test("two maps that overlap: the squares they share are fetched and kept once, four files at a time", async () => {
  const { now, list } = await server();
  const got = await list();
  const store = memoryStore();
  const both = [downloadPack(map(got, "west"), got, now.fetcher, store), downloadPack(map(got, "east"), got, now.fetcher, store)];
  assert.deepEqual(downloads(), { active: "west", waiting: ["east"], got: 0, total: 0 });
  assert.deepEqual(await Promise.all(both), ["kept", "kept"]);
  assert.ok(SHARED.length >= 4);
  assert.deepEqual([...now.asked].sort(), IDS, "each once");
  assert.equal(now.most, 4);
  assert.deepEqual([...store.bytes.keys()].sort(), IDS.map((id) => sha(id)).sort());
  assert.equal(keptBytes(keptPacks()), IDS.reduce((sum, id) => sum + FILES[id].byteLength, 0), "counted once");
});

test("what a map would add: only the squares no kept map has", async () => {
  const { now, list } = await server();
  const got = await list();
  assert.equal(bytesToGet([map(got, "east")]), map(got, "east").bytes);
  await downloadPack(map(got, "west"), got, now.fetcher, memoryStore());
  assert.equal(bytesToGet([map(got, "east")]), EAST.squares.filter((id) => !SHARED.includes(id)).reduce((sum, id) => sum + FILES[id].byteLength, 0));
  assert.equal(bytesToGet([map(got, "west")]), 0);
});

test("deleting a map leaves the squares another has; the last one takes them all", async () => {
  const { now, list } = await server();
  const got = await list();
  const store = memoryStore();
  await downloadPack(map(got, "west"), got, now.fetcher, store);
  await downloadPack(map(got, "east"), got, now.fetcher, store);
  await removePack("west", store);
  assert.deepEqual([...store.bytes.keys()].sort(), EAST.squares.map((id) => sha(id)).sort());
  assert.ok(await openSquares(SHARED, store));
  await removePack("east", store);
  assert.equal(store.bytes.size, 0);
  assert.deepEqual(keptPacks(), []);
});

test("a download cut short keeps what came: not a map yet, less to fetch, and the next try fetches only the rest", async () => {
  const { now, list } = await server();
  const got = await list();
  const store = memoryStore();
  now.failing = (id) => now.asked.length > 6 && !!id;
  assert.equal(await downloadPack(map(got, "west"), got, now.fetcher, store), "failed");
  const came = store.bytes.size;
  assert.ok(came >= 3 && came < WEST.squares.length, `${came} came`);
  assert.deepEqual(keptPacks(), [], "not offered to a ride half in");
  assert.ok(bytesToGet([map(got, "west")]) < map(got, "west").bytes);
  now.failing = null;
  now.asked.length = 0;
  assert.equal(await downloadPack(map(got, "west"), got, now.fetcher, store), "kept");
  assert.equal(now.asked.length, WEST.squares.length - came);
  assert.equal(new Set(now.asked).size, now.asked.length);
  assert.equal(items.has("routemaker.regionPacksUnfinished"), false);
});

test("deleting another map leaves a cut-short download's squares; Delete all takes them", async () => {
  const { now, list } = await server();
  const got = await list();
  const store = memoryStore();
  await downloadPack(map(got, "west"), got, now.fetcher, store);
  now.asked.length = 0;
  now.failing = (id) => id === "-306_157";
  assert.equal(await downloadPack(map(got, "east"), got, now.fetcher, store), "failed");
  await removePack("west", store);
  assert.ok(store.bytes.size > 0, "East's");
  await removeAll(store);
  assert.equal(store.bytes.size, 0);
});

test("one lost request does not stop a map; a file that is not what the list says does, and is not kept", async () => {
  const { now, list } = await server();
  const got = await list();
  const store = memoryStore();
  let lost = 0;
  now.failing = () => lost++ === 2;
  assert.equal(await downloadPack(map(got, "west"), got, now.fetcher, store), "kept");
  await removeAll(store);
  now.failing = null;
  now.files = { ...FILES, [WEST.squares[1]]: gzipSync("damaged") };
  assert.equal(await downloadPack(map(got, "west"), got, now.fetcher, store), "failed");
  assert.ok(![...store.bytes.keys()].includes(sha(WEST.squares[1])));
});

test("no room: nothing of the map is left on the phone, and what was kept stays", async () => {
  const { now, list } = await server();
  const got = await list();
  const store = memoryStore();
  await downloadPack(map(got, "west"), got, now.fetcher, store);
  const kept = store.bytes.size;
  let left = 2;
  const full = { ...store, put: async (key: string, b: ArrayBuffer) => {
    if (left-- <= 0) throw new DOMException("full", "QuotaExceededError");
    await store.put(key, b);
  } };
  assert.equal(await downloadPack(map(got, "east"), got, now.fetcher, full), "no-room");
  assert.equal(store.bytes.size, kept);
  assert.deepEqual(keptPacks().map((k) => k.id), ["west"]);
});

/** Where Col `c` meets Row `r`. */
const crossing = (c: number, r: number): LonLat => [NETWORK.nodes[(r * 60 + c) * 2] / 1e6, NETWORK.nodes[(r * 60 + c) * 2 + 1] / 1e6];

const newerFiles = (changed: string[]): Files => {
  const cut = cutSquares(NETWORK);
  return filesOf(Object.fromEntries(Object.entries(cut).map(([id, square]) => [id, changed.includes(id) ? { ...square, names: square.names.map((n) => `${n} new`) } : square])));
};

test("a rebuilt map: only its changed squares are fetched, the old map used until all are in, the old squares then gone", async () => {
  const { now, list } = await server();
  const store = memoryStore();
  const got = await list();
  await downloadPack(map(got, "west"), got, now.fetcher, store);
  await downloadPack(map(got, "east"), got, now.fetcher, store);
  const changed = [SHARED[0], WEST.squares.find((id) => !SHARED.includes(id))!];
  now.files = newerFiles(changed);
  now.list = listing(now.files, [WEST, EAST], "20261230T000000Z");
  const next = await list();
  assert.deepEqual(stalePacks(keptPacks(), next).map((p) => p.id), ["west", "east"]);
  assert.equal(bytesToGet(stalePacks(keptPacks(), next)), changed.reduce((sum, id) => sum + now.files[id].byteLength, 0));
  now.asked.length = 0;
  now.failing = (id) => id === changed[1];
  keepCurrent(next, now.fetcher, store);
  while (downloads().active === "west") await new Promise((r) => setTimeout(r, 1));
  assert.equal(keptPacks().find((k) => k.id === "west")!.buildId, "20261225T000000Z", "one of its squares is not in");
  assert.ok(store.bytes.has(sha(changed[1])));
  await settle();
  now.failing = null;
  keepCurrent(next, now.fetcher, store);
  await settle();
  assert.deepEqual([...new Set(now.asked)].sort(), [...changed].sort());
  assert.deepEqual(stalePacks(keptPacks(), next), []);
  assert.deepEqual([...store.bytes.keys()].sort(), IDS.map((id) => sha(id, now.files)).sort());
});

test("on mobile data an update with nothing to fetch is made without asking; one with is asked for, at what it would fetch", async () => {
  const { now, list } = await server();
  const store = memoryStore();
  const got = await list();
  await downloadPack(map(got, "west"), got, now.fetcher, store);
  now.list = listing(FILES, [{ ...WEST, squares: WEST.squares.slice(1) }], "20261230T000000Z");
  await refreshKeptPacks(now.fetcher, store, Date.now(), { type: "cellular" }, true);
  await settle();
  assert.equal(packOffer(), null);
  assert.equal(Object.keys(keptPacks()[0].squares!).length, WEST.squares.length - 1);
  now.files = newerFiles([WEST.squares[1]]);
  now.list = listing(now.files, [WEST], "20270101T000000Z");
  items.delete("routemaker.regionPacksChecked");
  await refreshKeptPacks(now.fetcher, store, Date.now(), { type: "cellular" }, true);
  assert.equal(packOffer()?.bytes, [WEST.squares[0], WEST.squares[1]].reduce((sum, id) => sum + now.files[id].byteLength, 0));
});

test("a square kept from two builds is opened from the newest", async () => {
  const { now, list } = await server();
  const store = memoryStore();
  const got = await list();
  await downloadPack(map(got, "west"), got, now.fetcher, store);
  now.files = newerFiles(IDS);
  now.list = listing(now.files, [WEST, EAST], "20261230T000000Z");
  const next = await list();
  await downloadPack(map(next, "east"), next, now.fetcher, store);
  assert.equal(keptSquares().get(SHARED[0])!.sha256, sha(SHARED[0], now.files));
  const opened = await openSquares([SHARED[0]], store);
  assert.ok(opened!.graph.names.every((n) => n.endsWith(" new")));
});

const old = (id: string) => ({ id, name: id, buildId: "20261220T000000Z", bytes: 5, sha256: `old-${id}`, levelFactor: listing({}, []).level_factor, key: id });
const box = (w: number, s: number, e: number, n: number) => ({ shape: [[[[w, s], [e, s], [e, n], [w, n], [w, s]]]], far: false });

test("a whole pack kept from before works until the maps standing for it are in, then goes; one with a map's own id is replaced by it", async () => {
  const { now, list } = await server([{ ...WEST, replaces: ["dc-nova"] }, EAST]);
  const store = memoryStore();
  const whole = filesOf({ whole: NETWORK }).whole;
  for (const id of ["dc-nova", "east"]) await store.put(id, new Uint8Array(whole).buffer);
  items.set("routemaker.regionPacks", JSON.stringify([old("dc-nova"), old("east")]));
  items.set("routemaker.regionPackAreas", JSON.stringify({ box: null, areas: { "dc-nova": box(-77.6, 38.7, -76.9, 39.5), east: box(-76.9, 38.7, -76, 39.5) } }));
  const got = await list();
  const trip = [crossing(4, 4), crossing(12, 14)];
  const route = await planOffline(trip, "default", { loop: undefined, targetDistanceM: undefined }, store);
  assert.ok(route, "planned on the whole pack");
  assert.deepEqual(stalePacks(keptPacks(), got).map((p) => p.id), ["west", "east"]);
  now.failing = () => true;
  assert.equal(await downloadPack(map(got, "west"), got, now.fetcher, store), "failed");
  assert.ok(store.bytes.has("dc-nova"));
  now.failing = null;
  assert.equal(await downloadPack(map(got, "west"), got, now.fetcher, store), "kept");
  assert.deepEqual(keptPacks().map((k) => k.id), ["east", "west"]);
  assert.equal(store.bytes.has("dc-nova"), false);
  assert.equal(await downloadPack(map(got, "east"), got, now.fetcher, store), "kept");
  assert.deepEqual([...store.bytes.keys()].sort(), IDS.map((id) => sha(id)).sort(), "no whole pack's bytes left");
  forgetOfflinePlan();
  const again = await planOffline(trip, "default", { loop: undefined, targetDistanceM: undefined }, store);
  assert.deepEqual(again?.geometry, route.geometry);
});

test("a server back to whole packs leaves a kept map of squares as it is", async () => {
  const { now, list } = await server();
  const got = await list();
  await downloadPack(map(got, "west"), got, now.fetcher, memoryStore());
  now.list = { build_id: "20261231T000000Z", level_factor: [1], packs: [{ id: "west", name: "West", bytes: 1, sha256: "a", url: "/offline-packs/p/west.json.gz" }] };
  assert.deepEqual(stalePacks(keptPacks(), await list()), []);
});

const DIALS = { loop: undefined, targetDistanceM: undefined };

test("a trip across two kept maps is planned, the whole network's route; with one of them deleted it is not", async () => {
  const only = [{ ...WEST, squares: WEST.squares.filter((id) => x(id) <= -309) }, { ...EAST, squares: EAST.squares.filter((id) => x(id) > -309) }];
  const { now, list } = await server(only);
  const store = memoryStore();
  const got = await list();
  await downloadPack(map(got, "west"), got, now.fetcher, store);
  const trip = [crossing(8, 10), crossing(40, 24)];
  assert.equal(await planOffline(trip, "default", DIALS, store), null);
  await downloadPack(map(got, "east"), got, now.fetcher, store);
  const route = await planOffline(trip, "default", DIALS, store);
  const g = { ...NETWORK, edges: NETWORK.edges };
  const truth = offlineRoute(g, { speedMps: 5, unpavedSpeedFactor: 0.8, walkMps: 1.3, levelFactor: got.levelFactor }, trip[0], trip[1]);
  assert.ok(truth);
  assert.deepEqual(route?.geometry.coordinates, truth.line);
  await removePack("east", store);
  assert.equal(await planOffline(trip, "default", DIALS, store), null);
});

test("only the squares near a plan are read, never more than 35 MB of them, and more of them only where those find no way", async () => {
  const sizes = Object.fromEntries(IDS.map((id) => [id, 9_000_000]));
  const { now, list } = await server([{ id: "all", name: "All", squares: IDS }], FILES, undefined, sizes);
  const store = memoryStore();
  const got = await list();
  await downloadPack(map(got, "all"), got, now.fetcher, store);
  const trip = [crossing(4, 4), crossing(12, 14)];
  assert.ok(await planOffline(trip, "default", DIALS, store));
  assert.ok(store.gets.length <= 3, `${store.gets.length} squares of 9 MB`);
  assert.equal(store.gets[0], sha("-310_155"));
});

test("a place search opens the squares round the spot, and more of those kept only where they name nothing", async () => {
  const { now, list } = await server([{ id: "all", name: "All", squares: IDS }]);
  const store = memoryStore();
  const got = await list();
  await downloadPack(map(got, "all"), got, now.fetcher, store);
  const west: LonLat = [-77.45, 38.8];
  assert.deepEqual((await searchOffline("west cafe", west, store)).map((p) => p.name), ["West Cafe"]);
  const near = store.gets.length;
  assert.ok(near < IDS.length);
  assert.deepEqual((await searchOffline("east cafe", west, store)).map((p) => [p.name, p.kind]), [["East Cafe", "food"]]);
  assert.equal(store.gets.length, near + IDS.length);
  await searchOffline("west cafe", west, store);
  assert.equal(store.gets.length, near + IDS.length, "those held serve the next");
});

test("a ride opens what is near and ahead, reads nothing more until the rider nears other squares, then opens those; nothing before the first need", async () => {
  // 57 miles, the cap making each opening only part of it.
  const sizes = Object.fromEntries(IDS.map((id) => [id, 9_000_000]));
  const { now, list } = await server([{ id: "all", name: "All", squares: IDS }], FILES, undefined, sizes);
  const store = memoryStore();
  const got = await list();
  await downloadPack(map(got, "all"), got, now.fetcher, store);
  const line: LonLat[] = Array.from({ length: 54 }, (_, i) => [-77.47 + i * 0.02, 38.87]);
  const packs = ridePacks(store);
  const ahead = (i: number) => ({ line, progressM: i * 1731 });
  const idle = () => new Promise((r) => setTimeout(r, 20));
  for (let i = 0; i < line.length; i++) packs.moved(line[i], () => assert.fail("nothing is open"));
  assert.equal(store.gets.length, 0, "a ride with a signal reads nothing");
  assert.ok(await packs.open(line[0], ahead(0)));
  const first = store.gets.length;
  assert.ok(first <= 3 && store.gets.includes(sha("-310_155")), `${first} read`);
  let asked = 0;
  const opens: number[] = [];
  for (let i = 1; i < line.length; i++) {
    const before = store.gets.length;
    packs.moved(line[i], () => (asked++, ahead(i)));
    await idle();
    if (store.gets.length > before) opens.push(store.gets.length - before);
  }
  assert.ok(asked >= 4 && asked <= 5, `asked at ${asked} of ${line.length} positions: only on crossing into a square`);
  assert.ok(opens.length >= 1 && opens.every((n) => n <= 3), `opened ${opens}`);
  assert.ok(store.gets.includes(sha("-306_155")), "the far end's squares, by the time the rider is there");
  const at = store.gets.length;
  await packs.open(line.at(-1)!, ahead(53));
  assert.equal(store.gets.length, at, "held");
  assert.ok(packs.more(line.at(-1)!), "no way found: more, once");
  assert.equal(packs.more(line.at(-1)!), null);
});

const LINE: LonLat[] = [[-77.1, 38.87], [-76.9, 38.87], [-76.6, 38.87]];
const pool = () => keptPacks().find((k) => k.id === "rides");
const poolIds = () => Object.keys(pool()?.squares ?? {}).sort();
const missing = (store: { bytes: Map<string, ArrayBuffer> }) => keptPacks().flatMap((k) => Object.values(k.squares ?? {})).filter(([, key]) => !store.bytes.has(key)).length;

test("a route's squares join the rides' own map: only those the phone lacks, updated by themselves, deleted alone", async () => {
  const { now, list } = await server();
  const store = memoryStore();
  const got = await list();
  await downloadPack(map(got, "west"), got, now.fetcher, store);
  assert.equal(rideSquares(LINE.slice(0, 2), got).pack, null, "all of it kept in West");
  assert.ok(rideSquares(LINE, got).gap);
  now.asked.length = 0;
  assert.equal(await addRide(LINE, now.fetcher, store), "kept");
  assert.ok(now.asked.length > 0 && now.asked.every((id) => !WEST.squares.includes(id)));
  assert.deepEqual(poolIds(), [...now.asked].sort());
  assert.equal(rideSquares(LINE, got).pack, null);
  assert.ok(rideSquares([[-76.6, 38.87], [-75.2, 38.87]], got, []).gap, "off the map in part: what exists");
  assert.equal(rideSquares([[-75.4, 38.87], [-75.2, 38.87]], got, []).pack, null, "none of it");
  now.files = newerFiles([poolIds()[0]]);
  now.list = listing(now.files, [WEST, EAST], "20261230T000000Z");
  const next = await list();
  assert.deepEqual(stalePacks(keptPacks(), next).map((p) => p.id), ["rides"]);
  keepCurrent(next, now.fetcher, store);
  await settle();
  assert.equal(pool()!.squares![poolIds()[0]][1], sha(poolIds()[0], now.files));
  await removePack("rides", store);
  assert.deepEqual([...store.bytes.keys()].sort(), WEST.squares.map((id) => sha(id)).sort());
});

// Rows of the made-up network, each its own squares: 30 MB a square, so 100 MB holds three.
const ROWS: LonLat[][] = [38.87, 39.12, 39.37].map((lat) => [[-77.45, lat], [-77.05, lat]]);
const BIG = Object.fromEntries(IDS.map((id) => [id, 30 * 1024 * 1024]));
const row = (n: number) => ["-310", "-309"].map((cell) => `${cell}_${155 + n}`);

test("over the limit the squares used least recently go first: a ride opened with no signal counts, a map downloaded by hand is never touched", async (context) => {
  const { now, list } = await server([{ id: "hand", name: "Hand", squares: row(0) }], FILES, undefined, BIG);
  const store = memoryStore();
  const got = await list();
  context.mock.timers.enable({ apis: ["Date"], now: Date.now() });
  const later = () => context.mock.timers.tick(60_000);
  await setRideMaps({ auto: false, limitMb: 250 }, store);
  for (const line of ROWS) {
    assert.equal(await addRide(line, now.fetcher, store), "kept");
    later();
  }
  assert.deepEqual(poolIds(), ROWS.flatMap((_, n) => row(n)).sort(), "180 MB");
  // The oldest is opened for want of a signal.
  await openSquares(row(0), store);
  later();
  await setRideMaps({ auto: false, limitMb: 100 }, store);
  assert.deepEqual(poolIds().filter((id) => row(1).includes(id)), [], "the least recently used, at once");
  assert.ok(row(0).every((id) => poolIds().includes(id)));
  assert.ok(ridesBytes(keptPacks()) <= 100 * 1024 * 1024);
  assert.equal(store.bytes.size, poolIds().length, "their bytes gone too");
  // Row 0 is downloaded by hand: it no longer counts, and stays whatever is added.
  assert.equal(await downloadPack(map(got, "hand"), got, now.fetcher, store), "kept");
  for (const n of [1, 2]) {
    later();
    await addRide(ROWS[n], now.fetcher, store);
    assert.ok(row(n).every((id) => poolIds().includes(id)), "never the route's being added");
  }
  assert.ok(row(0).every((id) => poolIds().includes(id)));
  assert.equal(missing(store), 0);
});

test("a route over the limit alone: the squares nearest its start, and it is not asked for again", async () => {
  const { now, list } = await server([], FILES, undefined, BIG);
  const store = memoryStore();
  await setRideMaps({ auto: false, limitMb: 100 }, store);
  // East to west, the length of the network.
  const long: LonLat[] = [[-76.45, 38.87], [-77.45, 38.87]];
  assert.equal(await addRide(long, now.fetcher, store), "kept");
  assert.deepEqual(poolIds(), ["-306_155", "-307_155", "-308_155"]);
  assert.equal(rideSquares(long, await list()).pack, null);
});

test("a full phone: the rides' oldest squares make room once, then it stops", async () => {
  const { now, list } = await server();
  const store = memoryStore();
  await list();
  await addRide(ROWS[0], now.fetcher, store);
  const cap = store.bytes.size;
  const full = { ...store, put: async (key: string, b: ArrayBuffer) => {
    if (store.bytes.size >= cap) throw new DOMException("full", "QuotaExceededError");
    await store.put(key, b);
  } };
  const next: LonLat[] = [[-77.45, 39.37], [-77.3, 39.37]];
  assert.equal(await addRide(next, now.fetcher, full), "kept");
  assert.ok(poolIds().includes("-310_157") && !poolIds().includes("-310_155"));
  const got = await list();
  assert.equal(await downloadPack(map(got, "west"), got, now.fetcher, full), "no-room");
  assert.equal(missing(store), 0);
});

test("the question about an update is the same object while its files are, for a map the list does not name", async () => {
  const { now, list } = await server();
  const store = memoryStore();
  await list();
  await addRide(LINE, now.fetcher, store);
  now.files = newerFiles(IDS);
  now.list = listing(now.files, [WEST, EAST], "20261230T000000Z");
  await refreshKeptPacks(now.fetcher, store, Date.now(), { type: "cellular" }, true);
  assert.ok(packOffer());
  assert.equal(packOffer(), packOffer());
});

test("an old pack's ground that the maps for it leave out joins the rides' map before it goes, the limit raised to hold it", async () => {
  const only = { ...WEST, squares: WEST.squares.filter((id) => x(id) <= -309), replaces: ["dc-nova"] };
  const { now, list } = await server([only, EAST], FILES, undefined, Object.fromEntries(IDS.map((id) => [id, 60 * 1024 * 1024])));
  const store = memoryStore();
  await setRideMaps({ auto: false, limitMb: 100 }, store);
  await store.put("dc-nova", new Uint8Array(filesOf({ whole: NETWORK }).whole).buffer);
  items.set("routemaker.regionPacks", JSON.stringify([old("dc-nova")]));
  // Its east side reaches 0.02 degrees into the next column, its south lies along the squares' own edge.
  items.set("routemaker.regionPackAreas", JSON.stringify({ box: null, areas: { "dc-nova": box(-77.5, 38.75, -76.98, 39.6) } }));
  const got = await list();
  const left = IDS.filter((id) => x(id) === -308);
  assert.deepEqual(stalePacks(keptPacks(), got).map((p) => [p.id, Object.keys(p.squares!).length]), [["rides", left.length], ["west", only.squares.length]]);
  now.failing = (id) => id === left[0];
  keepCurrent(got, now.fetcher, store);
  await settle();
  assert.ok(keptPacks().some((k) => k.id === "dc-nova"), "one square is not in: the old pack stays");
  assert.deepEqual(stalePacks(keptPacks(), got).map((p) => p.id), ["rides"]);
  now.failing = null;
  keepCurrent(got, now.fetcher, store);
  await settle();
  assert.deepEqual(keptPacks().map((k) => k.id).sort(), ["rides", "west"]);
  assert.deepEqual(poolIds(), left);
  assert.deepEqual([left.length, readRideMaps().limitMb], [3, 250]);
});

test("a map the browser half cleared, or an earlier release's app did, is fetched again at the next check", async () => {
  const { now, list } = await server();
  const store = memoryStore();
  const got = await list();
  await downloadPack(map(got, "west"), got, now.fetcher, store);
  for (const id of WEST.squares.slice(0, 3)) store.bytes.delete(sha(id));
  now.asked.length = 0;
  await refreshKeptPacks(now.fetcher, store, Date.now(), { type: "wifi" }, true);
  await settle();
  assert.deepEqual([...now.asked].sort(), WEST.squares.slice(0, 3).sort());
  assert.equal(missing(store), 0);
  now.asked.length = 0;
  items.delete("routemaker.regionPacksChecked");
  await refreshKeptPacks(now.fetcher, store, Date.now(), { type: "wifi" }, true);
  await settle();
  assert.deepEqual(now.asked, [], "and once only");
});

test("a build with less ground takes none from a kept map; what it still has is updated", async () => {
  const { now, list } = await server();
  const store = memoryStore();
  const got = await list();
  await downloadPack(map(got, "west"), got, now.fetcher, store);
  const newer = newerFiles(IDS);
  now.files = Object.fromEntries(WEST.squares.slice(0, 2).map((id) => [id, newer[id]]));
  now.list = listing(now.files, [], "20261230T000000Z");
  await refreshKeptPacks(now.fetcher, store, Date.now(), { type: "wifi" }, true);
  await settle();
  const west = keptPacks()[0].squares!;
  assert.deepEqual(Object.keys(west).sort(), WEST.squares);
  assert.equal(west[WEST.squares[0]][1], sha(WEST.squares[0], newer));
  assert.equal(west[WEST.squares[5]][1], sha(WEST.squares[5]));
  assert.equal(missing(store), 0);
  assert.deepEqual(stalePacks(keptPacks(), await list()), []);
});

test("a map deleted while it updates, then downloaded again, is kept", async () => {
  const { now, list } = await server();
  const store = memoryStore();
  const got = await list();
  await downloadPack(map(got, "west"), got, now.fetcher, store);
  now.files = newerFiles(IDS);
  now.list = listing(now.files, [WEST, EAST], "20261230T000000Z");
  const next = await list();
  void downloadPack(map(next, "west"), next, now.fetcher, store);
  const gone = removePack("west", store);
  assert.equal(await downloadPack(map(next, "west"), next, now.fetcher, store), "kept");
  await gone;
  assert.deepEqual(keptPacks().map((k) => k.id), ["west"]);
  assert.equal(missing(store), 0);
});

for (const wait of [0, 5, 20]) {
  test(`a map deleted slowly while one that shares its squares downloads ${wait} ms later: that one is kept whole`, async () => {
    const { now, list } = await server();
    const store = memoryStore();
    const got = await list();
    await downloadPack(map(got, "west"), got, now.fetcher, store);
    const inner = store.delete;
    store.delete = async (key) => {
      await new Promise((r) => setTimeout(r, 3));
      await inner(key);
    };
    const gone = removePack("west", store);
    await new Promise((r) => setTimeout(r, wait));
    assert.equal(await downloadPack(map(got, "east"), got, now.fetcher, store), "kept");
    await gone;
    assert.equal(missing(store), 0);
  });
}

test("a second tab deletes a map while this one downloads another that shares its squares: kept whole", async () => {
  const other = (await import("./regionPack.ts?tab=2" as string)) as typeof import("./regionPack.ts");
  const { now, list } = await server();
  const store = memoryStore();
  const got = await list();
  await downloadPack(map(got, "west"), got, now.fetcher, store);
  // West's squares go as this tab sees them there, before it has claimed them.
  const keys = store.keys;
  let first = true;
  store.keys = async () => {
    const held = await keys();
    if (first) {
      first = false;
      await other.removePack("west", { ...store, keys });
    }
    return held;
  };
  assert.equal(await downloadPack(map(got, "east"), got, now.fetcher, store), "kept");
  assert.deepEqual(keptPacks().map((k) => k.id), ["east"]);
  assert.equal(missing(store), 0);
});
