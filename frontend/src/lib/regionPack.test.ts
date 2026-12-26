// The region packs for riding off grid (lib/regionPack.ts): listed, downloaded and checked, kept (one or several),
// deleted, the one covering the rider opened for a ride, and a phone's packs from before 2026-12-20 replaced by today's.
import { test, beforeEach } from "node:test";
import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { gzipSync } from "node:zlib";
import {
  areaName,
  covers,
  downloadPack,
  downloads,
  fetchPackList,
  keepCurrent,
  keptPacks,
  lastPackCheck,
  packCheckDue,
  packOffer,
  clearPackOffer,
  dismissPackOffer,
  isPhone,
  packUpdateWay,
  PACK_ASK_EVERY_MS,
  PACK_CHECK_EVERY_MS,
  PACK_RETRY_AFTER_FAIL_MS,
  packRetryWaiting,
  refreshKeptPacks,
  stalePacks,
  storedAreas,
  mapDateText,
  packFor,
  removeAll,
  removePack,
  type PackList,
  type PackStore,
} from "./regionPack.ts";
import { openPack, ridePacks } from "./openPacks.ts";

// localStorage, as a phone has it.
const items = new Map<string, string>();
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
  clearPackOffer();
});

const GRAPH = { v: 1, nodes: [-77000000, 38900000, -77001000, 38900000], edges: [0, 1, 87, 2, 0, -1], names: [] };
const GZ = gzipSync(JSON.stringify(GRAPH));
const SHA = createHash("sha256").update(GZ).digest("hex");
const asBuffer = (b: Buffer) => b.buffer.slice(b.byteOffset, b.byteOffset + b.byteLength) as ArrayBuffer;
// Other packs' bytes: the same network, other files.
const GZ2 = gzipSync(JSON.stringify({ ...GRAPH, names: ["Other"] }));
const SHA2 = createHash("sha256").update(GZ2).digest("hex");
const GZ3 = gzipSync(JSON.stringify({ ...GRAPH, names: ["Third"] }));
const SHA3 = createHash("sha256").update(GZ3).digest("hex");

type Ring = [number, number][];
const square = (w: number, s: number, e: number, n: number): Ring => [[w, s], [e, s], [e, n], [w, n], [w, s]];
// Washington and Northern Virginia; Baltimore and Southern Maryland east of it, with a hole (ground in no pack, for the
// test); Frederick to Cumberland across the home box's west edge into Western Maryland; and Southwest Florida, far off.
const DC_NOVA = square(-78, 38.3, -76.95, 39.1);
const BALT = square(-76.95, 38.2, -76.02, 39.72);
const HOLE = square(-76.7, 39.0, -76.5, 39.2);
const FRED = square(-79.5, 39.1, -76.95, 39.72);
const FLORIDA = square(-82.75, 25.65, -80.7, 27.45);
const url = (id: string) => `/offline-packs/packs-20261220T125405Z/${id}.json.gz`;
const LISTED = {
  build_id: "20261220T125405Z",
  built_at: "2026-12-20T12:54:05+00:00",
  graph_v: 1,
  level_factor: [1, 1, 1, 1, 1.2, 1.5, 2, 3, 4, 6, 12],
  box: [-78.05, 38.2, -76.02, 39.72],
  packs: [
    { id: "dc-nova", name: "Washington and Northern Virginia", bytes: GZ.byteLength, sha256: SHA, url: url("dc-nova"), area: { shape: [[DC_NOVA]], far: false }, replaces: ["beltway", "nova", "all"] },
    { id: "baltimore-somd", name: "Baltimore and Southern Maryland", bytes: GZ2.byteLength, sha256: SHA2, url: url("baltimore-somd"), area: { shape: [[BALT, HOLE]], far: false }, replaces: ["baltimore", "rest", "all"] },
    { id: "frederick-cumberland", name: "Frederick to Cumberland", bytes: GZ3.byteLength, sha256: SHA3, url: url("frederick-cumberland"), area: { shape: [[FRED]], far: false }, replaces: ["nw-exurbs", "md-west", "all"] },
    { id: "southwest-florida", name: "Southwest Florida", bytes: 9, sha256: "f", url: url("southwest-florida"), area: { shape: [[FLORIDA]], far: true }, replaces: [] },
    // Refused: not where the packs are served.
    { id: "evil", name: "Elsewhere", bytes: 1, sha256: "0", url: "https://example.com/x.json.gz" },
  ],
};

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
const BYTES: Record<string, Buffer> = { [url("dc-nova")]: GZ, [url("baltimore-somd")]: GZ2, [url("frederick-cumberland")]: GZ3 };
const served = (async (u: string) => (BYTES[u] ? new Response(BYTES[u]) : new Response("", { status: 404 }))) as unknown as typeof fetch;

function memoryStore(fail?: Error): PackStore & { bytes: Map<string, ArrayBuffer> } {
  const bytes = new Map<string, ArrayBuffer>();
  return {
    bytes,
    put: async (key, b) => {
      if (fail) throw fail;
      bytes.set(key, b);
    },
    get: async (key) => bytes.get(key) ?? null,
    delete: async (key) => void bytes.delete(key),
  };
}

async function listed(): Promise<PackList> {
  const list = await fetchPackList(async () => json(LISTED));
  assert.ok(list);
  return list;
}
const pack = (list: PackList, id: string) => list.packs.find((p) => p.id === id)!;
const settle = async () => {
  while (downloads().active) await new Promise((r) => setTimeout(r, 1));
  await new Promise((r) => setTimeout(r, 1));
};

test("the list: the packs served from /offline-packs/ only, each with its area and the packs it stands for, and null with no signal or before any are built", async () => {
  const list = await listed();
  assert.deepEqual(
    list.packs.map((p) => p.id),
    ["dc-nova", "baltimore-somd", "frederick-cumberland", "southwest-florida"],
  );
  assert.equal(list.buildId, "20261220T125405Z");
  assert.deepEqual(pack(list, "baltimore-somd").area, { shape: [[BALT, HOLE]], far: false });
  assert.equal(pack(list, "southwest-florida").area?.far, true);
  assert.deepEqual(pack(list, "dc-nova").replaces, ["beltway", "nova", "all"]);
  assert.equal(await fetchPackList(async () => json({ error: "not_built" }, 503)), null);
  assert.equal(
    await fetchPackList(async () => {
      throw new TypeError("Failed to fetch");
    }),
    null,
  );
});

test("a pack is kept only when its checksum matches, and opens to the network for a ride", async () => {
  const list = await listed();
  const store = memoryStore();
  assert.equal(await downloadPack(pack(list, "dc-nova"), list, async () => new Response(Buffer.from("not it")), store), "failed");
  assert.deepEqual(keptPacks(), []);
  assert.equal(await downloadPack(pack(list, "dc-nova"), list, served, store), "kept");
  assert.deepEqual(
    keptPacks().map((k) => [k.id, k.bytes]),
    [["dc-nova", GZ.byteLength]],
  );
  const opened = await openPack("dc-nova", store);
  assert.deepEqual(opened?.graph, GRAPH);
  assert.deepEqual(opened?.levelFactor, LISTED.level_factor);
});

test("several areas are kept side by side; one or all can be deleted", async () => {
  const list = await listed();
  const store = memoryStore();
  await downloadPack(pack(list, "dc-nova"), list, served, store);
  await downloadPack(pack(list, "baltimore-somd"), list, served, store);
  assert.deepEqual(
    keptPacks().map((k) => k.id),
    ["dc-nova", "baltimore-somd"],
  );
  await removePack("dc-nova", store);
  assert.deepEqual(
    keptPacks().map((k) => k.id),
    ["baltimore-somd"],
  );
  assert.deepEqual([...store.bytes.keys()], ["baltimore-somd"]);
  assert.equal(await openPack("dc-nova", store), null);
  await removeAll(store);
  assert.deepEqual(keptPacks(), []);
  assert.equal(store.bytes.size, 0);
});

test("a failed download leaves what was kept; no room says so", async () => {
  const list = await listed();
  const store = memoryStore();
  await downloadPack(pack(list, "dc-nova"), list, served, store);
  assert.equal(await downloadPack({ ...pack(list, "dc-nova"), sha256: "newer" }, list, async () => new Response("", { status: 502 }), store), "failed");
  assert.equal(keptPacks()[0]?.sha256, SHA);
  assert.ok(store.bytes.get("dc-nova"));
  const full = memoryStore(new DOMException("full", "QuotaExceededError"));
  assert.equal(await downloadPack(pack(list, "baltimore-somd"), list, served, full), "no-room");
});

test("bytes that are not a pack open to nothing, not an error", async () => {
  const list = await listed();
  const store = memoryStore();
  await downloadPack(pack(list, "dc-nova"), list, served, store);
  store.bytes.set("dc-nova", asBuffer(gzipSync("{}")));
  assert.equal(await openPack("dc-nova", store), null);
  store.bytes.set("dc-nova", asBuffer(Buffer.from("plain")));
  assert.equal(await openPack("dc-nova", store), null);
});

test("one download at a time: the same pack joins the one under way, another waits its turn", async () => {
  const list = await listed();
  const store = memoryStore();
  let fetches = 0;
  const slow = (async (u: string) => {
    fetches += 1;
    await new Promise((done) => setTimeout(done, 5));
    return served(u);
  }) as unknown as typeof fetch;
  const first = downloadPack(pack(list, "dc-nova"), list, slow, store);
  const again = downloadPack(pack(list, "dc-nova"), list, slow, store);
  const second = downloadPack(pack(list, "baltimore-somd"), list, slow, store);
  assert.equal(again, first);
  assert.deepEqual(downloads(), { active: "dc-nova", waiting: ["baltimore-somd"], got: 0, total: 0 });
  assert.equal(await first, "kept");
  assert.equal(await second, "kept");
  assert.equal(fetches, 2);
  assert.deepEqual(downloads(), { active: null, waiting: [], got: 0, total: 0 });
});

test("a pack deleted while it downloads is not kept when it lands; Delete all stops the rest", async () => {
  const list = await listed();
  const store = memoryStore();
  const slow = (async (u: string) => {
    await new Promise((done) => setTimeout(done, 5));
    return served(u);
  }) as unknown as typeof fetch;
  const one = downloadPack(pack(list, "dc-nova"), list, slow, store);
  const two = downloadPack(pack(list, "baltimore-somd"), list, slow, store);
  await removeAll(store);
  assert.equal(await one, "cancelled");
  assert.equal(await two, "cancelled");
  assert.deepEqual(keptPacks(), []);
  assert.equal(store.bytes.size, 0);
  const three = downloadPack(pack(list, "frederick-cumberland"), list, slow, store);
  await removePack("frederick-cumberland", store);
  assert.equal(await three, "cancelled");
  assert.deepEqual(keptPacks(), []);
});

test("which area holds a place: inside its polygon and none of its holes; one area across the home box's edge", async () => {
  await listed();
  const downtown: [number, number] = [-77.03, 38.9];
  const bowie: [number, number] = [-76.73, 38.96];
  const inHole: [number, number] = [-76.6, 39.1];
  const frederick: [number, number] = [-77.41, 39.41];
  const cumberland: [number, number] = [-78.76, 39.65];
  assert.ok(covers("dc-nova", downtown) && !covers("baltimore-somd", downtown));
  assert.ok(covers("baltimore-somd", bowie));
  assert.ok(!covers("baltimore-somd", inHole), "a hole is not the area's");
  assert.ok(covers("frederick-cumberland", frederick) && covers("frederick-cumberland", cumberland));
  assert.ok(covers("southwest-florida", [-81.79, 26.14]));
  assert.ok(!covers("dc-nova", [-80, 38]), "outside the map");
});

test("a ride opens the kept pack that covers the rider, one at a time; the only one kept where the areas are not known", async () => {
  const list = await listed();
  const store = memoryStore();
  await downloadPack(pack(list, "dc-nova"), list, served, store);
  await downloadPack(pack(list, "frederick-cumberland"), list, served, store);
  assert.equal(packFor([-77.03, 38.9]), "dc-nova");
  assert.equal(packFor([-78.76, 39.65]), "frederick-cumberland", "Cumberland, beyond the home box, in the same pack");
  assert.equal(packFor([-76.73, 38.96]), null, "no kept area holds Bowie");
  const ride = ridePacks(store);
  const first = ride.open([-77.03, 38.9]);
  assert.equal(ride.open([-77.02, 38.91]), first, "held while it still covers");
  assert.deepEqual((await first)?.graph, GRAPH);
  assert.deepEqual((await ride.open([-77.41, 39.41]))?.graph.names, ["Third"]);
  // Kept before the areas were listed: the only one kept.
  await removePack("frederick-cumberland", store);
  items.delete("routemaker.regionPackAreas");
  assert.equal(packFor([-76.73, 38.96]), "dc-nova");
});

test("the map's date, from the build id", () => {
  assert.equal(mapDateText("20261115T125405Z", "en-US"), "Map of Nov 15, 2026");
  assert.equal(mapDateText("not a build"), "");
});

test("an area's name is the page's words for the server's; a name it does not know, as the server gives it", () => {
  assert.equal(areaName("dc-nova", "Washington and Northern Virginia"), "Washington and Northern Virginia");
  assert.equal(areaName("somewhere", "Somewhere new"), "Somewhere new");
});

// A phone's packs from before 2026-12-20 (the eleven areas and Everything), kept until the packs that stand for them
// are in, and then deleted, bytes and all.
const OLD_BELTWAY: Ring = [[-77.2, 38.8], [-76.9, 38.8], [-76.9, 39.0], [-77.2, 39.0], [-77.2, 38.8]];
const OLD_NOVA: Ring = [[-78, 38.3], [-76.8, 38.3], [-76.8, 39.1], [-78, 39.1], [-78, 38.3]];
const OLD_AREAS = {
  box: [-78.05, 38.2, -76.02, 39.72],
  areas: {
    beltway: { outline: OLD_BELTWAY, outsideBeltway: false, whole: false },
    nova: { outline: OLD_NOVA, outsideBeltway: true, whole: false },
    rest: { outline: null, outsideBeltway: false, whole: false },
    all: { outline: null, outsideBeltway: false, whole: true },
  },
};
const oldKept = (id: string, key = id) => ({ id, name: id === "all" ? "Everything" : "Inside the Beltway", buildId: "20261218T135804Z", bytes: 5, sha256: `old-${id}`, levelFactor: [1], key });

test("packs from before 2026-12-20: still opened for a ride by their old areas until today's are in", () => {
  items.set("routemaker.regionPacks", JSON.stringify([oldKept("beltway"), oldKept("nova")]));
  items.set("routemaker.regionPackAreas", JSON.stringify(OLD_AREAS));
  assert.equal(packFor([-77.03, 38.9]), "beltway");
  assert.equal(packFor([-77.47, 38.75]), "nova", "the Beltway cut out of Northern Virginia, as it was");
  assert.ok(storedAreas()?.areas.nova.old);
});

test("Everything kept: today's three home packs are downloaded in its place, and it is deleted once all three are in", async () => {
  const store = memoryStore();
  store.bytes.set("all", asBuffer(GZ));
  items.set("routemaker.regionPacks", JSON.stringify([oldKept("all")]));
  items.set("routemaker.regionPackAreas", JSON.stringify(OLD_AREAS));
  const list = await listed();
  assert.deepEqual(
    stalePacks(keptPacks(), list).map((p) => p.id),
    ["dc-nova", "baltimore-somd", "frederick-cumberland"],
  );
  // The old area is kept beside the listed ones, so a ride still opens Everything meanwhile.
  assert.equal(packFor([-76.73, 38.96]), "all");
  await downloadPack(pack(list, "dc-nova"), list, served, store);
  assert.deepEqual(keptPacks().map((k) => k.id), ["all", "dc-nova"], "kept until every pack standing for it is in");
  assert.equal(packFor([-77.03, 38.9]), "dc-nova", "today's pack before the old one");
  assert.equal(packFor([-76.73, 38.96]), "all");
  await downloadPack(pack(list, "baltimore-somd"), list, served, store);
  await downloadPack(pack(list, "frederick-cumberland"), list, served, store);
  assert.deepEqual(keptPacks().map((k) => k.id), ["dc-nova", "baltimore-somd", "frederick-cumberland"]);
  assert.deepEqual([...store.bytes.keys()].sort(), ["baltimore-somd", "dc-nova", "frederick-cumberland"], "no orphan bytes");
  // The next list forgets the old area.
  await listed();
  assert.equal(storedAreas()?.areas.all, undefined);
});

test("the Beltway and Northern Virginia kept, v0.27.0's one key among them: one pack in their place, the old bytes gone", async () => {
  const store = memoryStore();
  store.bytes.set("pack", asBuffer(GZ));
  store.bytes.set("nova", asBuffer(GZ));
  items.set("routemaker.regionPacks", JSON.stringify([oldKept("beltway", "pack"), oldKept("nova")]));
  const list = await listed();
  const started = keepCurrent(list, served, store, 1_000);
  assert.deepEqual(
    started.map((p) => p.id),
    ["dc-nova"],
  );
  await settle();
  assert.deepEqual(keptPacks().map((k) => k.id), ["dc-nova"]);
  assert.deepEqual([...store.bytes.keys()], ["dc-nova"]);
  assert.equal(lastPackCheck(), 1_000);
});

test("Southwest Florida is its own pack, far off the home map, standing for nothing", async () => {
  const list = await listed();
  assert.equal(pack(list, "southwest-florida").area?.far, true);
  assert.ok(!covers("baltimore-somd", [-81.79, 26.14]));
  items.set("routemaker.regionPacks", JSON.stringify([{ ...oldKept("southwest-florida"), sha256: "f" }]));
  assert.equal(packFor([-81.79, 26.14]), "southwest-florida");
  assert.deepEqual(stalePacks(keptPacks(), list), [], "the same pack, the same checksum");
});

// Keeping the backup current (the owner, 2026-12-14: "Then we need a way to refresh our backup"): a kept map rebuilt
// since it was downloaded is downloaded again in the background when due, with no control to press.

test("the check is due with a map kept, at most twice a day", () => {
  const now = Date.UTC(2026, 11, 14, 12);
  assert.equal(packCheckDue(0, null, now), false, "nothing kept: nothing to refresh");
  assert.equal(packCheckDue(1, null, now), true, "never checked");
  assert.equal(packCheckDue(1, now - 60_000, now), false, "checked a minute ago");
  assert.equal(packCheckDue(1, now - PACK_CHECK_EVERY_MS, now), true);
  assert.equal(packCheckDue(1, now + 3_600_000, now), true, "the clock went back");
});

// The owner, 2026-12-20: "We should automatically update over wifi, or at least prompt for an update if out of date".
test("by itself on Wi-Fi, a cable, or a computer that does not say; the rider is asked on mobile data, a data saver, or a phone that does not say", () => {
  assert.equal(packUpdateWay({ type: "wifi" }, true), "auto");
  assert.equal(packUpdateWay({ type: "ethernet" }, false), "auto");
  assert.equal(packUpdateWay({ type: "cellular" }, true), "ask");
  assert.equal(packUpdateWay({ type: "cellular" }, false), "ask", "a computer on a phone's hotspot that says so");
  assert.equal(packUpdateWay({ type: "wifi", saveData: true }, true), "ask");
  assert.equal(packUpdateWay(null, true), "ask", "an iPhone: no navigator.connection");
  assert.equal(packUpdateWay(null, false), "auto", "Safari or Firefox on a computer");
  assert.equal(packUpdateWay({ saveData: false }, false), "auto", "desktop Chrome: no type");
  assert.equal(packUpdateWay({ type: "unknown" }, true), "ask");
  assert.equal(packUpdateWay({ type: "unknown" }, false), "auto");
});

test("a phone or tablet, from its browser", () => {
  const iphone = "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 Mobile/15E148 Safari/604.1";
  const android = "Mozilla/5.0 (Linux; Android 14; Pixel 8; wv) AppleWebKit/537.36 (KHTML, like Gecko) Version/4.0 Chrome/131.0 Mobile Safari/537.36";
  const mac = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 Safari/605.1.15";
  assert.equal(isPhone({ userAgent: iphone }), true);
  assert.equal(isPhone({ userAgent: android }), true, "the Android app's WebView");
  assert.equal(isPhone({ userAgent: mac, platform: "MacIntel", maxTouchPoints: 5 }), true, "an iPad, which says it is a Mac");
  assert.equal(isPhone({ userAgent: mac, platform: "MacIntel", maxTouchPoints: 0 }), false);
});

test("a stale kept map is the same area with another checksum; one no pack stands for is left as it is", async () => {
  const list = await listed();
  const kept = [
    { id: "dc-nova", name: "B", buildId: "20261101T000000Z", bytes: 1, sha256: "old", levelFactor: [], key: "dc-nova" },
    { id: "baltimore-somd", name: "N", buildId: "20261220T125405Z", bytes: 1, sha256: SHA2, levelFactor: [], key: "baltimore-somd" },
    { id: "gone", name: "G", buildId: "20261101T000000Z", bytes: 1, sha256: "x", levelFactor: [], key: "gone" },
  ];
  assert.deepEqual(
    stalePacks(kept, list).map((p) => p.id),
    ["dc-nova"],
  );
});

test("a kept map rebuilt on the server is downloaded again in the background, and not again until due", async () => {
  const store = memoryStore();
  // Kept from an older map: another checksum than the list's.
  const older = gzipSync(JSON.stringify({ ...GRAPH, names: ["Before the retag"] }));
  const olderSha = createHash("sha256").update(older).digest("hex");
  await downloadPack({ ...pack(await listed(), "dc-nova"), sha256: olderSha }, { ...(await listed()), buildId: "20261101T000000Z" }, async () => new Response(older), store);
  assert.equal(keptPacks()[0].sha256, olderSha);
  items.delete("routemaker.regionPacksChecked");
  const asked: string[] = [];
  const server = (async (u: string) => {
    asked.push(u);
    return u.startsWith("/api/offline/packs") ? json(LISTED) : served(u);
  }) as unknown as typeof fetch;
  const now = Date.UTC(2026, 11, 14, 12);
  const started = await refreshKeptPacks(server, store, now, { type: "wifi" });
  assert.deepEqual(
    started.map((p) => p.id),
    ["dc-nova"],
  );
  await settle();
  assert.equal(keptPacks()[0].sha256, SHA);
  assert.equal(keptPacks()[0].buildId, "20261220T125405Z");
  assert.deepEqual(asked, ["/api/offline/packs?preset=default", url("dc-nova")]);
  assert.equal(lastPackCheck(), now);
  // Within the half day: no request at all.
  assert.deepEqual(await refreshKeptPacks(server, store, now + 60_000, { type: "wifi" }), []);
  assert.equal(asked.length, 2);
  // Due again, the map unchanged: the list only, nothing downloaded.
  assert.deepEqual(await refreshKeptPacks(server, store, now + PACK_CHECK_EVERY_MS, { type: "wifi" }), []);
  assert.equal(asked.length, 3);
});

test("with no signal or nothing kept, the background check asks nothing", async () => {
  const asked: string[] = [];
  const offline = (async (u: string) => {
    asked.push(u);
    throw new TypeError("Failed to fetch");
  }) as unknown as typeof fetch;
  assert.deepEqual(await refreshKeptPacks(offline, memoryStore(), Date.now(), null), []);
  assert.deepEqual(asked, [], "nothing kept");
  items.set("routemaker.regionPacks", JSON.stringify([{ id: "dc-nova", name: "B", buildId: "x", bytes: 1, sha256: "old", levelFactor: [], key: "dc-nova" }]));
  assert.deepEqual(await refreshKeptPacks(offline, memoryStore(), Date.now(), null), []);
  assert.equal(asked.length, 1);
  assert.equal(lastPackCheck(), null, "not counted as checked, so it is asked again with a signal");
});

test("after a failed download the background check waits an hour, so a lasting failure never pulls a map on every return", () => {
  const now = 1_000_000_000;
  assert.equal(packRetryWaiting(null, now), false);
  assert.equal(packRetryWaiting(now - 60_000, now), true);
  assert.equal(packRetryWaiting(now - PACK_RETRY_AFTER_FAIL_MS, now), false);
  assert.equal(packRetryWaiting(now + 60_000, now), false, "a clock that went back does not hold the check");
});

test("on mobile data a rebuilt map is not downloaded: the rider is asked, the check is not counted, and Wi-Fi then updates at once", async () => {
  const store = memoryStore();
  const older = gzipSync(JSON.stringify({ ...GRAPH, names: ["Before the retag"] }));
  const olderSha = createHash("sha256").update(older).digest("hex");
  await downloadPack({ ...pack(await listed(), "dc-nova"), sha256: olderSha }, { ...(await listed()), buildId: "20261101T000000Z" }, async () => new Response(older), store);
  items.delete("routemaker.regionPacksChecked");
  const asked: string[] = [];
  const server = (async (u: string) => {
    asked.push(u);
    return u.startsWith("/api/offline/packs") ? json(LISTED) : served(u);
  }) as unknown as typeof fetch;
  const now = Date.UTC(2026, 11, 14, 12);
  assert.deepEqual(await refreshKeptPacks(server, store, now, { type: "cellular" }, true), []);
  assert.deepEqual(asked, ["/api/offline/packs?preset=default"], "the list only, a few kilobytes");
  assert.deepEqual(packOffer()?.packs.map((p) => p.id), ["dc-nova"]);
  assert.equal(packOffer()?.bytes, GZ.byteLength);
  assert.equal(lastPackCheck(), null, "a check that only asked does not push back the next");
  // Coming back to the app within the hour: the list is not asked for again.
  assert.deepEqual(await refreshKeptPacks(server, store, now + 60_000, { type: "cellular" }, true), []);
  assert.equal(asked.length, 1);
  // An iPhone, which does not say: asked too.
  assert.deepEqual(await refreshKeptPacks(server, store, now + PACK_ASK_EVERY_MS, null, true), []);
  assert.equal(asked.length, 2);
  // Onto Wi-Fi: downloaded at once, and the question goes.
  const started = await refreshKeptPacks(server, store, now + PACK_ASK_EVERY_MS + 1, { type: "wifi" }, true);
  assert.deepEqual(started.map((p) => p.id), ["dc-nova"]);
  await settle();
  assert.equal(keptPacks()[0].sha256, SHA);
  assert.equal(packOffer(), null);
  assert.equal(lastPackCheck(), now + PACK_ASK_EVERY_MS + 1);
});

test("closed, the question stays away for that map's build and comes back for the next", async () => {
  items.set("routemaker.regionPacks", JSON.stringify([{ id: "dc-nova", name: "B", buildId: "x", bytes: 1, sha256: "old", levelFactor: [], key: "dc-nova" }]));
  const now = Date.UTC(2026, 11, 14, 12);
  let body: unknown = LISTED;
  const server = (async () => json(body)) as unknown as typeof fetch;
  await refreshKeptPacks(server, memoryStore(), now, { type: "cellular" }, true);
  assert.ok(packOffer());
  dismissPackOffer();
  assert.equal(packOffer(), null);
  await refreshKeptPacks(server, memoryStore(), now + PACK_ASK_EVERY_MS, { type: "cellular" }, true);
  assert.equal(packOffer(), null, "the same build: still closed");
  body = { ...LISTED, build_id: "20261227T000000Z" };
  await refreshKeptPacks(server, memoryStore(), now + 2 * PACK_ASK_EVERY_MS, { type: "cellular" }, true);
  assert.equal(packOffer()?.list.buildId, "20261227T000000Z");
});
