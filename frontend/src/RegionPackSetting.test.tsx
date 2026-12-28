// Settings' fallback maps, the popout, as the rider sees it (rendered, not read as source).
import { beforeEach, test } from "node:test";
import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { act, useState } from "react";
import { rowsOf as stored } from "./testSupport/browserStorage.ts";
import { click, render } from "./testSupport/render.ts";
import { cutSquares, filesOf, listing, madeNetwork, squareServer } from "./testSupport/squareMaps.ts";
import { RegionPackDialog } from "./RegionPackDialog.tsx";
import { RegionPackSetting } from "./RegionPackSetting.tsx";
import { forgetFixes, noteFix } from "./lib/seenFixes.ts";
import { downloadPack, downloads, forgetPackList, keptPacks, type KeptPack, type PackInfo, type PackList, type PackStore } from "./lib/regionPack.ts";

const MB = 1024 * 1024;
const square = (w: number, s: number, e: number, n: number): [number, number][] => [[w, s], [e, s], [e, n], [w, n], [w, s]];
const area = (w: number, s: number, e: number, n: number, far = false) => ({ shape: [[square(w, s, e, n)]], far });
const packOf = (id: string, name: string, mb: number, shape: PackInfo["area"], replaces: string[] = []): PackInfo => ({
  id,
  name,
  bytes: mb * MB,
  sha256: id,
  url: `/offline-packs/x/${id}.json.gz`,
  area: shape,
  replaces,
});
const LIST: PackList = {
  buildId: "20261220T125405Z",
  levelFactor: [1],
  levelFactors: null,
  box: [-78.05, 38.2, -76.02, 39.72],
  packs: [
    packOf("dc-nova", "Washington and Northern Virginia", 32, area(-78.05, 38.2, -76.95, 39.1), ["beltway", "nova", "all"]),
    packOf("baltimore-somd", "Baltimore and Southern Maryland", 28, area(-76.95, 38.2, -76.02, 39.72), ["baltimore", "rest", "all"]),
    packOf("frederick-cumberland", "Frederick to Cumberland", 17, area(-79.49, 39.1, -76.95, 39.72), ["nw-exurbs", "md-west", "all"]),
    packOf("pittsburgh", "Greater Pittsburgh", 20, area(-80.53, 39.43, -78.6, 41.18)),
    packOf("va-central-valley", "Central Virginia and Shenandoah Valley", 29, area(-79.49, 37.1, -76.02, 38.2), ["va-central", "va-valley"]),
    packOf("southwest-florida", "Southwest Florida", 15, area(-82.75, 25.65, -80.7, 27.45, true)),
  ],
};
const kept = (id: string, bytes: number, name = id): KeptPack => ({ id, name, buildId: LIST.buildId, bytes, sha256: id, levelFactor: [1], key: id });

/** The popout with All areas open, no place known, so no area is picked. */
async function popout(list: PackList | null, onPhone: KeptPack[]) {
  const screen = await render(<RegionPackDialog open list={list} kept={onPhone} onClose={() => undefined} onKept={() => undefined} spot={() => null} />);
  if (list) await click(screen.button("All areas"));
  return screen;
}

/** Each row as shown: its name, its line and its buttons; those kept first, then every area. */
const rows = (screen: Awaited<ReturnType<typeof popout>>) =>
  [...screen.container.ownerDocument.querySelectorAll(".region-pack-list li")].map((li) => [...li.children].map((el) => el.textContent).join(" | "));
/** A button of the list of what is kept. */
const inKept = (screen: Awaited<ReturnType<typeof popout>>, name: string) => [...screen.container.querySelectorAll<HTMLElement>("section button")].find((b) => b.getAttribute("aria-label") === name)!;

test("nothing kept: the map of the areas, each with its size and Download, and no Download all", async () => {
  const screen = await popout(LIST, []);
  assert.equal(screen.all("heading", /On this phone/).length, 0);
  assert.ok(screen.get("img", "Map of the areas"));
  assert.deepEqual(rows(screen), [
    "Washington and Northern Virginia 32 MB | Download",
    "Baltimore and Southern Maryland 28 MB | Download",
    "Frederick to Cumberland 17 MB | Download",
    "Greater Pittsburgh 20 MB | Download",
    "Central Virginia and Shenandoah Valley 29 MB | Download",
    "Southwest Florida 15 MB | Download",
  ]);
  assert.ok(screen.button("Download Frederick to Cumberland"));
  assert.equal(screen.all("button", /Download all|Long routes/).length, 0);
  assert.equal(screen.all("button", "Delete all").length, 0, "nothing to delete");
  assert.equal(screen.all("button", /Everything/).length, 0, "no whole-map pack");
});

test("two areas kept: what is on the phone, the map's date, Delete for each, and Delete all", async () => {
  const screen = await popout(LIST, [kept("dc-nova", 32 * MB), kept("pittsburgh", 20 * MB)]);
  const text = screen.text();
  assert.match(text, /On this phone: 52 MB/);
  assert.match(text, /Map of Dec 20, 2026/);
  assert.ok(inKept(screen, "Delete Washington and Northern Virginia"));
  assert.ok(inKept(screen, "Delete Greater Pittsburgh"));
  assert.ok(screen.button("Download Baltimore and Southern Maryland"));
  assert.ok(screen.button("Delete all"));
});

test("every area kept: nothing to download", async () => {
  const screen = await popout(
    LIST,
    LIST.packs.map((p) => kept(p.id, p.bytes)),
  );
  assert.equal(screen.all("button", /^Download/).length, 0);
  assert.ok(screen.button("Delete all"));
});

test("a pack kept from an earlier map is listed first, with its Delete, until today's are in", async () => {
  const screen = await popout(LIST, [kept("all", 70 * MB, "Everything")]);
  assert.equal(rows(screen)[0], "Everything Older map | Update | Delete");
  assert.ok(screen.button("Update Everything (77 MB)"), "the three packs standing for it");
  assert.ok(screen.button("Delete Everything"));
  assert.ok(screen.button("Download Washington and Northern Virginia"));
});

test("no signal: the kept areas are still shown and can be deleted", async () => {
  const screen = await popout(null, [kept("dc-nova", 32 * MB, "Washington and Northern Virginia")]);
  assert.match(screen.text(), /Needs a signal to list the maps/);
  assert.ok(screen.button("Delete Washington and Northern Virginia"));
  assert.equal(screen.all("button", /^Download/).length, 0);
});

test("while several download, the areas being fetched wait (none kept twice); a kept area can still be deleted", async () => {
  let land!: () => void;
  const held = new Promise<void>((done) => (land = done));
  const fetcher = (async () => {
    await held;
    return new Response("x");
  }) as unknown as typeof fetch;
  const store = { put: async () => undefined, get: async () => null, delete: async () => undefined };
  const missing = LIST.packs.filter((p) => p.id !== "dc-nova");
  const done = missing.map((p) => downloadPack(p, LIST, fetcher, store));
  const screen = await popout(LIST, [kept("dc-nova", 32 * MB)]);
  assert.equal(screen.button("Download Greater Pittsburgh").getAttribute("aria-disabled"), "true", "marked, not disabled, so focus stays");
  assert.match(screen.text(), /Waiting…/);
  const del = inKept(screen, "Delete Washington and Northern Virginia");
  assert.equal(del.getAttribute("aria-disabled"), "false");
  await act(async () => {
    land();
    await Promise.all(done);
  });
});

// ---- Update, Delete and a failed download, with the bytes as the phone keeps them ----------------------------------

beforeEach(() => localStorage.clear());

const sha = (text: string) => createHash("sha256").update(text).digest("hex");
const buffer = (text: string) => new TextEncoder().encode(text).buffer as ArrayBuffer;
const text = (bytes: ArrayBuffer | undefined) => (bytes ? new TextDecoder().decode(bytes) : undefined);

/** IndexedDB as the phone has it: the bytes under each key. */
function memoryStore(): PackStore & { bytes: Map<string, ArrayBuffer> } {
  const bytes = new Map<string, ArrayBuffer>();
  return {
    bytes,
    put: async (key, b) => void bytes.set(key, b),
    get: async (key) => bytes.get(key) ?? null,
    delete: async (key) => void bytes.delete(key),
    keys: async () => [...bytes.keys()],
  };
}

/** The list with each pack's bytes as `served` gives them. */
const listOf = (served: Record<string, string>, buildId = LIST.buildId): PackList => ({
  ...LIST,
  buildId,
  packs: LIST.packs.map((p) => (served[p.id] ? { ...p, sha256: sha(served[p.id]) } : p)),
});
const serving = (served: Record<string, string>, gate: Promise<void> = Promise.resolve()) =>
  (async (url: string) => {
    await gate;
    const id = /\/([^/]+)\.json\.gz$/.exec(url)?.[1] ?? "";
    return served[id] ? new Response(served[id]) : new Response("", { status: 404 });
  }) as unknown as typeof fetch;

/** The popout as Settings holds it: what is kept read again after each change. */
function Popout({ list, fetcher, store }: { list: PackList | null; fetcher: typeof fetch; store: PackStore }) {
  const [onPhone, setOnPhone] = useState(() => keptPacks());
  return <RegionPackDialog open list={list} kept={onPhone} onClose={() => undefined} onKept={() => setOnPhone(keptPacks())} fetcher={fetcher} store={store} spot={() => null} />;
}

/** Let the downloads under way land, and the popout show it. */
const settle = () =>
  act(async () => {
    while (downloads().active) await new Promise((r) => setTimeout(r, 1));
    await new Promise((r) => setTimeout(r, 5));
  });

test("a kept area of an older map says so, and Update fetches the new one now, the old one kept until it is in", async () => {
  const store = memoryStore();
  const older = listOf({ "dc-nova": "dc of Dec 18" }, "20261218T135804Z");
  assert.equal(await downloadPack(older.packs[0], older, serving({ "dc-nova": "dc of Dec 18" }), store), "kept");
  let land!: () => void;
  const gate = new Promise<void>((done) => (land = done));
  const newer = listOf({ "dc-nova": "dc of Dec 20" });
  const screen = await render(<Popout list={newer} fetcher={serving({ "dc-nova": "dc of Dec 20" }, gate)} store={store} />);

  assert.equal(rows(screen)[0], "Washington and Northern Virginia Older map | Update | Delete");
  assert.equal(screen.all("button", /^Update all/).length, 0, "one alone: its own Update");

  const update = screen.button("Update Washington and Northern Virginia (32 MB)");
  update.focus();
  await click(update);
  assert.match(rows(screen)[0], /Downloading…/);
  assert.equal(screen.button("Update Washington and Northern Virginia (32 MB)").getAttribute("aria-disabled"), "true");
  assert.equal(text(store.bytes.get("dc-nova")), "dc of Dec 18", "the old map stays until the new one is in");

  land();
  await settle();
  assert.equal(rows(screen)[0], "Washington and Northern Virginia 32 MB | Delete");
  assert.match(screen.text(), /Kept on this phone\./);
  assert.equal(text(store.bytes.get("dc-nova")), "dc of Dec 20");
  assert.equal(screen.all("button", /^Update/).length, 0);
  assert.equal(screen.container.ownerDocument.activeElement, screen.button("Delete Washington and Northern Virginia"), "Update gone: the focus on its Delete");
});

test("a new map whose checksum does not match is not kept: the old one stays and it can be tried again", async () => {
  const store = memoryStore();
  const older = listOf({ "dc-nova": "dc of Dec 18" }, "20261218T135804Z");
  await downloadPack(older.packs[0], older, serving({ "dc-nova": "dc of Dec 18" }), store);
  const newer = listOf({ "dc-nova": "dc of Dec 20" });
  const screen = await render(<Popout list={newer} fetcher={serving({ "dc-nova": "cut off mid-way" })} store={store} />);
  await click(screen.button("Update Washington and Northern Virginia (32 MB)"));
  await settle();
  assert.match(screen.text(), /Could not download it\. Try again with a signal\./);
  assert.equal(text(store.bytes.get("dc-nova")), "dc of Dec 18");
  assert.equal(rows(screen)[0], "Washington and Northern Virginia Could not download it. Try again with a signal. | Update | Delete");
});

test("Delete takes the bytes off the phone, with any a pack from an earlier map left behind", async () => {
  const store = memoryStore();
  const list = listOf({ "dc-nova": "dc", pittsburgh: "pgh" });
  await downloadPack(list.packs[0], list, serving({ "dc-nova": "dc" }), store);
  await downloadPack(list.packs[3], list, serving({ pittsburgh: "pgh" }), store);
  // Inside the Beltway's bytes, from before 2026-12-20, whose delete never finished.
  store.bytes.set("beltway", buffer("old beltway"));
  const screen = await render(<Popout list={list} fetcher={serving({})} store={store} />);

  await click(screen.button("Delete Washington and Northern Virginia"));
  await settle();
  assert.deepEqual([...store.bytes.keys()], ["pittsburgh"]);
  assert.deepEqual(rows(screen), ["Greater Pittsburgh 20 MB | Delete"]);
  assert.match(screen.text(), /On this phone: 20 MB/);

  store.bytes.set("pack", buffer("v0.27.0's one pack"));
  await click(screen.button("Delete Greater Pittsburgh"));
  await settle();
  assert.equal(store.bytes.size, 0, "nothing left in the database");
  assert.equal(screen.all("heading", /On this phone/).length, 0);
});

test("a download that fails leaves nothing behind", async () => {
  const store = memoryStore();
  const list = listOf({ "dc-nova": "dc" });
  const screen = await render(<Popout list={list} fetcher={serving({ "dc-nova": "half of dc" })} store={store} />);
  await click(screen.button("All areas"));
  await click(screen.button("Download Washington and Northern Virginia"));
  await settle();
  assert.match(screen.text(), /Could not download it\. Try again with a signal\./);
  assert.equal(store.bytes.size, 0);
  assert.deepEqual(keptPacks(), []);
  assert.equal(rows(screen)[0], "Washington and Northern Virginia Could not download it. Try again with a signal. | Download");
  await screen.unmount();

  // No room: the half-written pack is taken out again.
  const full: PackStore = {
    ...store,
    put: async (key, b) => {
      store.bytes.set(key, b);
      throw new DOMException("full", "QuotaExceededError");
    },
  };
  const again = await render(<Popout list={list} fetcher={serving({ "dc-nova": "dc" })} store={full} />);
  await click(again.button("All areas"));
  await click(again.button("Download Washington and Northern Virginia"));
  await settle();
  assert.match(again.text(), /Not enough room on this phone\./);
  assert.equal(store.bytes.size, 0);
});

test("deleting a pack kept from an earlier map, whose row goes with it, leaves the focus in the popout, not on the page", async () => {
  const store = memoryStore();
  const older: PackList = { ...LIST, buildId: "20261101T120000Z", packs: [{ ...packOf("all", "Everything", 70, area(-80.53, 37.1, -76.02, 41.18)), sha256: sha("everything") }] };
  assert.equal(await downloadPack(older.packs[0], older, serving({ all: "everything" }), store), "kept");
  const screen = await render(<Popout list={listOf({})} fetcher={serving({})} store={store} />);

  const del = screen.button("Delete Everything");
  del.focus();
  await click(del);
  await settle();
  assert.equal(screen.all("button", "Delete Everything").length, 0, "the row went with its pack");
  const focused = screen.container.ownerDocument.activeElement;
  assert.equal(focused, screen.get("heading", "Fallback map"), "nothing kept: the popout's own heading");
});

test("no signal: deleting an area, whose row goes with it, leaves the focus on the list's heading, where Enter deletes no more", async () => {
  const store = memoryStore();
  const today = listOf({ "dc-nova": "dc", pittsburgh: "pgh" });
  const served = serving({ "dc-nova": "dc", pittsburgh: "pgh" });
  for (const pack of today.packs.filter((p) => p.id === "dc-nova" || p.id === "pittsburgh"))
    assert.equal(await downloadPack(pack, today, served, store), "kept");
  const screen = await render(<Popout list={null} fetcher={served} store={store} />);
  const focused = () => screen.container.ownerDocument.activeElement;

  const first = inKept(screen, "Delete Washington and Northern Virginia");
  first.focus();
  await click(first);
  await settle();
  assert.equal(screen.all("button", "Delete Washington and Northern Virginia").length, 0, "the row went with its pack");
  assert.equal(focused(), screen.get("heading", "On this phone: 20 MB"));

  const last = screen.button("Delete Greater Pittsburgh");
  last.focus();
  await click(last);
  await settle();
  assert.equal(focused(), screen.get("heading", "Fallback map"));
});

test("Settings opened on Wi-Fi: a kept map whose bytes the browser cleared is fetched again", async () => {
  const files = filesOf(cutSquares(madeNetwork(20, 20)));
  const list = listing(files, [{ id: "west", name: "West", squares: Object.keys(files) }]);
  const now = squareServer({ files, list });
  const real = globalThis.fetch;
  globalThis.fetch = now.fetcher;
  Object.defineProperty(navigator, "connection", { configurable: true, value: { type: "wifi" } });
  localStorage.setItem("routemaker.regionPacks", JSON.stringify([{ ...kept("west", 5, "West"), buildId: list.build_id, sha256: "", kind: "area", squares: list.squares }]));
  await render(<RegionPackSetting idBase="maps" />);
  await act(async () => new Promise((r) => setTimeout(r, 100)));
  await settle();
  assert.deepEqual([...now.asked].sort(), Object.keys(files).sort());
  assert.equal(stored("routemaker-region-pack", "pack").length, now.asked.length);
  globalThis.fetch = real;
});

test("Download maps on Wi-Fi: off until turned on, then the map round the rider comes at once, and it is remembered", async () => {
  const files = filesOf(cutSquares(madeNetwork(20, 20)));
  const now = squareServer({ files, list: listing(files, [{ id: "west", name: "West", squares: Object.keys(files) }]) });
  const real = globalThis.fetch;
  globalThis.fetch = now.fetcher;
  Object.defineProperty(navigator, "connection", { configurable: true, value: { type: "wifi" } });
  noteFix([-77.45, 38.8]);
  try {
    forgetPackList();
    const screen = await render(<RegionPackSetting idBase="maps" />);
    await act(async () => new Promise((r) => setTimeout(r, 50)));
    const auto = screen.get("switch", "Download maps on Wi-Fi");
    assert.equal(auto.getAttribute("aria-checked"), "false");
    assert.equal(now.asked.length, 0, "nothing by itself before that");
    await click(auto);
    await act(async () => new Promise((r) => setTimeout(r, 100)));
    await settle();
    assert.equal(auto.getAttribute("aria-checked"), "true");
    assert.ok(now.asked.includes("-310_155"), "the rider's own square");
    assert.match(screen.text(), /On this phone: /);
    await screen.unmount();
    const again = await render(<RegionPackSetting idBase="maps" />);
    assert.equal(again.get("switch", "Download maps on Wi-Fi").getAttribute("aria-checked"), "true");
    await again.unmount();
    // A phone that never says what it is on (an iPhone): a switch that could do nothing is not shown.
    Object.defineProperty(navigator, "connection", { configurable: true, value: undefined });
    const agent = Object.getOwnPropertyDescriptor(navigator, "userAgent");
    Object.defineProperty(navigator, "userAgent", { configurable: true, value: "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X)" });
    const iphone = await render(<RegionPackSetting idBase="maps" />);
    assert.equal(iphone.all("switch", /./).length, 0);
    await iphone.unmount();
    if (agent) Object.defineProperty(navigator, "userAgent", agent);
    else delete (navigator as { userAgent?: string }).userAgent;
  } finally {
    globalThis.fetch = real;
    forgetFixes();
  }
});
