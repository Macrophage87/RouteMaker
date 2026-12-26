// Go and Plan's "Map for no signal is out of date", as the rider sees it (rendered, not read as source). The owner,
// 2026-12-20: "We should automatically update over wifi, or at least prompt for an update if out of date".
import { beforeEach, test } from "node:test";
import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { gzipSync } from "node:zlib";
import { act } from "react";
import { click, render } from "./testSupport/render.ts";
import { RegionPackNotice } from "./RegionPackNotice.tsx";
import { cutSquares, filesOf, listing as squareListing, madeNetwork, memoryStore as squareStore, squareServer } from "./testSupport/squareMaps.ts";
import { PACK_ASK_EVERY_MS, addRide, clearPackOffer, forgetPackList, downloads, keptPacks, packOffer, refreshKeptPacks, type PackStore } from "./lib/regionPack.ts";

const MB = 1024 * 1024;
const fresh = gzipSync(JSON.stringify({ v: 1, nodes: [-77000000, 38900000, -77001000, 38900000], edges: [0, 1, 87, 2, 0, -1], names: [] }));
const SHA = createHash("sha256").update(fresh).digest("hex");
const url = (build: string) => `/offline-packs/packs-${build}/dc-nova.json.gz`;
const square: [number, number][] = [[-78, 38.3], [-76.95, 38.3], [-76.95, 39.1], [-78, 39.1], [-78, 38.3]];
const listing = (build: string) => ({
  build_id: build,
  graph_v: 1,
  level_factor: [1],
  packs: [{ id: "dc-nova", name: "Washington and Northern Virginia", bytes: 32 * MB, sha256: SHA, url: url(build), area: { shape: [[square]], far: false }, replaces: [] }],
});

let build = "20261220T125405Z";
const asked: string[] = [];
// A test that looks at the button mid-download holds the pack here until it lets it go.
let held: Promise<void> = Promise.resolve();
const server = (async (u: string) => {
  asked.push(u);
  if (u.startsWith("/api/offline/packs")) return new Response(JSON.stringify(listing(build)), { headers: { "Content-Type": "application/json" } });
  if (u.startsWith("/offline-packs/")) await held;
  return u.startsWith("/offline-packs/") ? new Response(fresh) : new Response("", { status: 404 });
}) as unknown as typeof fetch;

function memoryStore(): PackStore {
  const bytes = new Map<string, ArrayBuffer>();
  return { put: async (k, b) => void bytes.set(k, b), get: async (k) => bytes.get(k) ?? null, delete: async (k) => void bytes.delete(k) };
}

const settle = async () => {
  await act(async () => {
    while (downloads().active) await new Promise((r) => setTimeout(r, 1));
    await new Promise((r) => setTimeout(r, 1));
  });
};

const NOW = Date.UTC(2026, 11, 20, 12);

beforeEach(() => {
  localStorage.clear();
  clearPackOffer();
  asked.length = 0;
  held = Promise.resolve();
  build = "20261220T125405Z";
  // Washington kept from an earlier map: another checksum than the list's.
  localStorage.setItem(
    "routemaker.regionPacks",
    JSON.stringify([{ id: "dc-nova", name: "Washington and Northern Virginia", buildId: "20261101T000000Z", bytes: 30 * MB, sha256: "old", levelFactor: [1], key: "dc-nova" }]),
  );
});

test("on Wi-Fi the kept map is updated by itself, with nothing to press", async () => {
  const screen = await render(<RegionPackNotice fetcher={server} />);
  await act(async () => void (await refreshKeptPacks(server, memoryStore(), NOW, { type: "wifi" }, true)));
  await settle();
  assert.equal(keptPacks()[0].sha256, SHA, "the new map is kept");
  assert.doesNotMatch(screen.text(), /out of date/);
  assert.equal(screen.all("button", /Update/).length, 0);
});

test("on mobile data the rider is asked; Update downloads it and the notice goes", async () => {
  const store = memoryStore();
  const screen = await render(<RegionPackNotice fetcher={server} store={store} />);
  await act(async () => void (await refreshKeptPacks(server, store, NOW, { type: "cellular" }, true)));
  assert.deepEqual(asked, ["/api/offline/packs?preset=default"], "nothing downloaded by itself");
  assert.match(screen.text(), /Map for no signal is out of date/);
  const status = screen.container.ownerDocument.querySelector('[role="status"]');
  assert.match(status?.textContent ?? "", /out of date/, "said politely, not as an alert");
  const update = screen.button("Update (32 MB)");
  assert.notEqual(screen.container.ownerDocument.activeElement, update, "the focus is not taken");
  assert.ok(screen.button("Close"));
  let release!: () => void;
  held = new Promise((r) => (release = r));
  await click(update);
  const busy = screen.button("Downloading…");
  assert.equal(busy, update, "the same button stays, so the focus is not lost");
  assert.equal(busy.getAttribute("aria-disabled"), "true");
  release();
  await settle();
  assert.equal(keptPacks()[0].sha256, SHA);
  assert.deepEqual(asked.slice(1), [url(build)]);
  assert.doesNotMatch(screen.text(), /out of date/);
});

test("an iPhone, which does not say what it is on, is asked too", async () => {
  const screen = await render(<RegionPackNotice fetcher={server} />);
  await act(async () => void (await refreshKeptPacks(server, memoryStore(), NOW, null, true)));
  assert.ok(screen.button("Update (32 MB)"));
});

test("Close keeps it away for that map, and it comes back for the next one", async () => {
  const screen = await render(<RegionPackNotice fetcher={server} />);
  await act(async () => void (await refreshKeptPacks(server, memoryStore(), NOW, { type: "cellular" }, true)));
  await click(screen.button("Close"));
  assert.doesNotMatch(screen.text(), /out of date/);
  assert.equal(packOffer(), null);
  // Asked again later: the same build stays closed.
  await act(async () => void (await refreshKeptPacks(server, memoryStore(), NOW + PACK_ASK_EVERY_MS, { type: "cellular" }, true)));
  assert.doesNotMatch(screen.text(), /out of date/);
  // A newer map is built: asked again.
  build = "20261227T000000Z";
  await act(async () => void (await refreshKeptPacks(server, memoryStore(), NOW + 2 * PACK_ASK_EVERY_MS, { type: "cellular" }, true)));
  assert.match(screen.text(), /Map for no signal is out of date/);
  assert.ok(screen.button("Update (32 MB)"));
});

test("the maps along the rider's rides out of date: asked once, and Update brings them in", async () => {
  localStorage.clear();
  forgetPackList();
  const [files, newer] = [filesOf(cutSquares(madeNetwork(60, 50))), filesOf(cutSquares(madeNetwork(60, 50, 9)))];
  const now = squareServer({ files, list: squareListing(files, []) });
  const store = squareStore();
  assert.equal(await addRide([[-77.45, 38.8], [-76.6, 39.2]], now.fetcher, store), "kept");
  now.files = newer;
  now.list = squareListing(newer, [], "20270101T000000Z");
  await refreshKeptPacks(now.fetcher, store, NOW, { type: "cellular" }, true);
  const screen = await render(<RegionPackNotice fetcher={now.fetcher} store={store} />);
  assert.match(screen.text(), /Map for no signal is out of date/);
  await click(screen.button(/^Update/));
  await settle();
  assert.doesNotMatch(screen.text(), /out of date/);
  assert.equal(keptPacks()[0].buildId, "20270101T000000Z");
});
