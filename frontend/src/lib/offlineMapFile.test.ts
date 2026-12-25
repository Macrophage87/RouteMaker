// The routes kept for offline when the server's base map file (region.pmtiles) is replaced: the app's own keep, last
// ride and map archive, over storage in memory and a server with three builds of the file.
import { phone, putRow, rowsOf } from "../testSupport/browserStorage.ts";
import assert from "node:assert/strict";
import { test } from "node:test";
import { fakeLockManager } from "../testSupport/lockManager.ts";
import { mapFile } from "../testSupport/mapFile.ts";
import type { KeptRange } from "./corridor.ts";
import type { LonLat } from "./geo.ts";
import { lonLatToTile } from "./geo.ts";
import type { KeptRoute } from "./offlineRoutes.ts";

const { clearCorridor, endCorridor, keepCorridor, setCorridorStyle } = await import("./corridorStore.ts");
const { keepLastRide, keepRoute, keptLocks, lastRideAdopter, removeKept, setKeptDeps } = await import("./offlineKeep.ts");
const idb = await import("./offlineRouteStore.ts");
const { deleteRanges } = idb;

const files = Object.fromEntries(["v1", "v2", "v3"].map((tag) => [tag, mapFile(tag, [-77.12, 39], [-76.92, 38.82])]));
const server = { file: "v1", down: false, stop: null as null | (() => void) };
globalThis.fetch = (async (input: string, init?: RequestInit) => {
  if (server.down) throw new TypeError("Failed to fetch");
  if (!String(input).includes(".pmtiles")) return new Response("x");
  const [from, to] = /bytes=(\d+)-(\d+)/.exec(new Headers(init?.headers).get("range") ?? "")!.slice(1).map(Number);
  if (to > 16_384) server.stop?.();
  const body = files[server.file].subarray(from, to + 1);
  return new Response(new Uint8Array(body), { status: 206, headers: { ETag: `"${server.file}"` } });
}) as typeof fetch;
// The waits between two fetches are the walk's own (corridor.test.ts): none here.
const later = globalThis.setTimeout;
globalThis.setTimeout = ((run: () => void) => later(run, 0)) as unknown as typeof setTimeout;
setCorridorStyle("/fonts/{fontstack}/{range}.pbf", "/sprite", [], () => "/tiles/stress/{z}/{x}/{y}.pbf");
let locks = keptLocks(fakeLockManager());
setKeptDeps({ locks });

const A: LonLat[] = [[-77.1, 38.85], [-77.095, 38.855]];
const B: LonLat[] = [[-76.97, 38.95], [-76.965, 38.955]];
const request = (plan: string, line: LonLat[]) => ({ plan, title: plan, distanceM: 700, answer: { geometry: { coordinates: line } }, line });
/** Keep, then wait for what it frees. */
async function keep(plan: string, line: LonLat[], signal?: AbortSignal) {
  const { outcome } = await keepRoute(request(plan, line), signal);
  await locks.exclusive(async () => undefined);
  return outcome;
}

let page = 0;
/** The base map along `line` in the app opened with no signal: the file each tile came from, or "blank". */
async function shown(line: LonLat[]): Promise<string> {
  const { basemapArchive } = (await import(`./corridorStore.ts?page=${(page += 1)}`)) as typeof import("./corridorStore.ts");
  server.down = true;
  const seen = new Set<string>();
  for (const z of [12, 13, 14, 15])
    for (const at of line) {
      const { x, y } = lonLatToTile(at, z);
      const tile = await basemapArchive.getZxy(z, x, y).catch(() => undefined);
      seen.add(tile ? Buffer.from(tile.data).toString("latin1", 0, 2) : "blank");
    }
  server.down = false;
  return [...seen].sort().join();
}

const pieces = () => rowsOf<KeptRange>("routemaker-offline", "ranges");
/** The files the phone holds pieces of. */
const stored = () => [...new Set(pieces().map((r) => r.etag?.replaceAll('"', "")))].sort().join();
const bytes = () => pieces().reduce((sum, r) => sum + r.data.byteLength, 0);
const record = (id: string) => rowsOf<KeptRoute>("routemaker-offline", "routes").find((r) => r.id === id);
const remove = async (id: string) => (await removeKept(id)).freed;

test("a kept route still shows its base map with no signal after the map file is replaced and another route is kept", async () => {
  assert.equal(await keep("#a", A), "kept");
  assert.equal(await shown(A), "v1");
  server.file = "v2";
  assert.equal(await shown(A), "v1");
  assert.equal(await keep("#b", B), "kept");
  assert.deepEqual([await shown(A), await shown(B)], ["v1", "v2"]);
});

test("a ride in the installed app after the map file is replaced leaves the kept routes' base map too", async () => {
  server.file = "v3";
  // End ride hands the ride's map to the last ride.
  await keepLastRide(request("#ride", B));
  await keepCorridor(B, true);
  await endCorridor(lastRideAdopter());
  // The ride's own copy, which stays a day, would answer too.
  await clearCorridor();
  await remove("#b");
  assert.deepEqual([await shown(A), await shown(B), stored()], ["v1", "v3", "v1,v3"]);
});

test("a keep cut short, or with no room on the phone, leaves the old base map, and a later one frees it", async () => {
  const cut = new AbortController();
  let asked = 0;
  server.stop = () => (asked += 1) === 4 && cut.abort();
  assert.equal(await keep("#a", A, cut.signal), "partial");
  server.stop = null;
  assert.ok(!(await shown(A)).includes("blank"));
  phone.full = "ranges";
  await keep("#a", A);
  phone.full = null;
  assert.ok(!(await shown(A)).includes("blank"));
  assert.equal(await keep("#a", A), "kept");
  assert.deepEqual([await shown(A), stored()], ["v3", "v3"]);
});

for (const [browser, manager] of [["with Web Locks", fakeLockManager()], ["without Web Locks", undefined]] as const)
  test(`${browser}, a route kept again frees its old pieces but another route's, and a removed one frees all its own`, async () => {
    locks = keptLocks(manager);
    setKeptDeps({ locks });
    await remove("last-ride");
    await remove("#a");
    assert.equal(pieces().length, 0);
    server.file = "v1";
    await keep("#a", A);
    const alone = { pieces: pieces().length, stored: bytes(), shown: record("#a")!.bytes };
    await keep("#a", A);
    assert.equal(pieces().length, alone.pieces, "the same file: nothing more");
    // The same way under another plan: every piece of v1 is both routes'.
    await keep("#a2", A);
    server.file = "v2";
    await keep("#a", A);
    assert.equal(stored(), "v1,v2");
    assert.equal(record("#a")!.ranges.filter((key) => key.includes("v1")).length, 0);
    assert.equal(record("#a2")!.ranges.filter((key) => pieces().some((r) => r.key === key)).length, alone.pieces, "all still there");
    const { bytes: listed } = record("#a2")!;
    assert.ok(listed < alone.shown, "the pieces #a had fetched are not counted again");
    await keep("#a2", A);
    assert.deepEqual([await shown(A), stored(), pieces().length], ["v2", "v2", alone.pieces]);
    assert.ok(record("#a2")!.bytes >= listed, "pieces its size never counted are not taken off it");
    await remove("#a2");
    for (const file of ["v3", "v1", "v2"]) {
      server.file = file;
      await keep("#a", A);
    }
    assert.deepEqual([await shown(A), stored()], ["v2", "v2"]);
    assert.ok(Math.abs(bytes() - alone.stored) < alone.stored / 5, "storage does not grow");
    assert.ok(Math.abs(record("#a")!.bytes - alone.shown) < alone.shown / 5, "nor the size in the list");
    await remove("#a");
    assert.equal(pieces().length, 0);
  });

test("a route removed while its old pieces are freed stays removed", async () => {
  server.file = "v1";
  await keep("#a", A);
  server.file = "v2";
  let removed: Promise<unknown> | null = null;
  const store = { ...idb, getRange: idb.keptRanges.get };
  const deleteThenRemove = async (keys: readonly string[]) => {
    await deleteRanges(keys);
    removed ??= removeKept("#a");
    await removed;
  };
  setKeptDeps({ store: { ...store, deleteRanges: deleteThenRemove } });
  await keep("#a", A);
  assert.ok(removed, "removed during the freeing");
  await locks.exclusive(async () => undefined);
  setKeptDeps({ store });
  assert.equal(record("#a"), undefined);
  assert.equal(pieces().length, 0);
});

test("a route kept before v0.49.0, its pieces keyed by place alone, shows with no signal and is freed like any other", async () => {
  await keep("#b", B);
  // As that version stored them: no ETag in the key.
  const old = (key: string) => key.split(" ")[0];
  for (const range of pieces()) putRow("routemaker-offline", "ranges", { ...range, key: old(range.key) });
  const before = record("#b")!;
  putRow("routemaker-offline", "routes", { ...before, ranges: before.ranges.map(old) });
  await locks.exclusive(() => deleteRanges(before.ranges));
  assert.ok(pieces().every((r) => !r.key.includes(" ")));
  assert.equal(await shown(B), "v2");
  server.file = "v1";
  await keep("#a", A);
  assert.deepEqual([await shown(A), await shown(B)], ["v1", "v2"]);

  // Already lost: another file's header in place of its own. Kept again, it is back.
  putRow("routemaker-offline", "ranges", { ...pieces().find((r) => r.key.startsWith("0:16384 "))!, key: "0:16384" });
  assert.equal(await shown(B), "blank");
  await keep("#b", B);
  assert.deepEqual([await shown(A), await shown(B), stored()], ["v1", "v1", "v1"]);
  await remove("#a");
  await remove("#b");
  assert.equal(pieces().length, 0);
});

/** The base map file's tile at `at`, from a page's archive: its file, or "blank". */
async function tileAt({ basemapArchive }: typeof import("./corridorStore.ts"), at: LonLat): Promise<string> {
  const { x, y } = lonLatToTile(at, 14);
  const tile = await basemapArchive.getZxy(14, x, y).catch(() => undefined);
  return tile ? Buffer.from(tile.data).toString("latin1", 0, 2) : "blank";
}
const newPage = async () => (await import(`./corridorStore.ts?page=${(page += 1)}`)) as typeof import("./corridorStore.ts");

test("a page that read the base map with no signal, its file or a part of it, reads it once the signal is back", async () => {
  server.file = "v1";
  const opened = await newPage();
  server.down = true;
  assert.equal(await tileAt(opened, A[0]), "blank");
  server.down = false;
  assert.equal(await tileAt(opened, A[0]), "v1");
  // The other end of the map: the header is known, this part's directory is not.
  server.down = true;
  assert.equal(await tileAt(opened, B[0]), "blank");
  server.down = false;
  assert.equal(await tileAt(opened, B[0]), "v1");
  // The file replaced as the signal goes: its new header is lost too, then comes.
  server.file = "v2";
  server.stop = () => (server.down = true);
  assert.equal(await tileAt(opened, [-77, 38.9]), "blank");
  [server.down, server.stop] = [false, null];
  assert.equal(await tileAt(opened, [-77, 38.9]), "v2");
});

test("a ride's map shows in the page opened again with no signal, before Resume, though the map had read the file before the ride", async () => {
  server.file = "v1";
  const riding = await newPage();
  assert.equal(await tileAt(riding, A[0]), "v1");
  riding.setCorridorStyle("/fonts/{fontstack}/{range}.pbf", "/sprite", [], () => "/tiles/stress/{z}/{x}/{y}.pbf");
  await riding.keepCorridor(A, true);
  server.down = true;
  const again = await newPage();
  assert.deepEqual([await tileAt(again, A[0]), await tileAt(again, A[1])], ["v1", "v1"]);
  assert.equal(await tileAt(again, B[0]), "blank", "only the ride's own");
  server.down = false;
  await riding.clearCorridor();
});
