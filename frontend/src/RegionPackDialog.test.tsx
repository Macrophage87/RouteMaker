// Settings' maps for no signal with maps made of squares, as the rider sees and presses it: the map picks, the card under
// it downloads, the lists say the same. An earlier server's whole packs: RegionPackSetting.test.tsx.
import { beforeEach, test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { act, useState } from "react";
import { click, render, type Screen } from "./testSupport/render.ts";
import { cutSquares, filesOf, listing, madeNetwork, memoryStore, squareServer, type Files, type NamedMap } from "./testSupport/squareMaps.ts";
import { RegionPackDialog } from "./RegionPackDialog.tsx";
import { MAP_H, MAP_W } from "./RegionPackMap.tsx";
import type { LonLat } from "./lib/geo.ts";
import { addRide, downloadPack, downloads, fetchPackList, forgetPackList, keptPacks, setRideMaps, type PackList, type PackStore } from "./lib/regionPack.ts";

beforeEach(() => {
  localStorage.clear();
  forgetPackList();
});

const FILES = filesOf(cutSquares(madeNetwork(60, 50)));
const IDS = Object.keys(FILES).sort();
const x = (id: string) => Number(id.split("_")[0]);
const MB = 1024 * 1024;
const sizes = Object.fromEntries(IDS.map((id) => [id, 2 * MB]));
const HERE: LonLat = [-77.05, 38.9];
const WEST: NamedMap = { id: "west", name: "West", squares: IDS.filter((id) => x(id) <= -308) }; // 9 squares, 18 MB
const EAST: NamedMap = { id: "east", name: "East", squares: IDS.filter((id) => x(id) >= -308) }; // 9 squares, 18 MB
const TRAIL: NamedMap = { id: "trail", name: "Trail", kind: "corridor", squares: IDS.filter((id) => id.endsWith("_157")) }; // 5 squares
const FAR: NamedMap = { id: "southwest-florida", name: "Southwest Florida", far: true, squares: ["-306_156"] };

async function phone(maps: NamedMap[] = [EAST, WEST, FAR, TRAIL], files: Files = FILES, bytes: Record<string, number> = sizes) {
  const now = squareServer({ files, list: listing(files, maps, "20261225T000000Z", bytes) });
  const list = (await fetchPackList(now.fetcher)) as PackList;
  const store = memoryStore();
  const keep = async (id: string) => assert.equal(await downloadPack(list.packs.find((p) => p.id === id)!, list, now.fetcher, store), "kept");
  return { now, list, store, keep };
}

function Popout({ list, fetcher, store, here = HERE }: { list: PackList | null; fetcher: typeof fetch; store: PackStore; here?: LonLat | null }) {
  const [kept, setKept] = useState(() => keptPacks());
  return <RegionPackDialog open list={list} kept={kept} onClose={() => undefined} onKept={() => setKept(keptPacks())} fetcher={fetcher} store={store} spot={() => here} />;
}
const settle = () =>
  act(async () => {
    while (downloads().active) await new Promise((r) => setTimeout(r, 1));
    await new Promise((r) => setTimeout(r, 5));
  });
/** The card under the map: its words, and its button's. */
const card = (screen: Screen) => [...(screen.container.querySelector(".region-pack-card")?.children ?? [])].filter((el) => !el.getAttribute("aria-hidden")).map((el) => [...el.childNodes].map((n) => n.textContent).join(" | "));
const cardButton = (screen: Screen) => screen.container.querySelector<HTMLElement>(".region-pack-card button")!;
/** A list's rows as they read: "kept", "routes" or "areas". */
const rowsOf = (screen: Screen, name: RegExp) => {
  const heading = [...screen.container.querySelectorAll("h3")].find((h) => name.test(h.textContent!))!;
  const list = heading.parentElement!.tagName === "SECTION" ? heading.parentElement! : document.getElementById(heading.querySelector("button")!.getAttribute("aria-controls")!)!;
  return [...list.querySelectorAll("li")].map((li) => li.querySelector(".region-pack-words")!.textContent);
};
const map = (screen: Screen) => screen.get("img", "Map of the areas");
const outlined = (screen: Screen) => map(screen).querySelector(".picked")?.getAttribute("d") ?? "";
const under = (screen: Screen) => screen.container.querySelector(".region-pack-under p")!.textContent;

// The map drawn at twice its own size, at 10,20 on the page.
const [ZOOM, LEFT, TOP] = [2, 10, 20];
SVGSVGElement.prototype.getBoundingClientRect = () => ({ left: LEFT, top: TOP, width: MAP_W * ZOOM, height: MAP_H * ZOOM }) as DOMRect;
/** A finger on the map, `right` and `down` pixels from the town or dot at `on`. */
async function tapAt(screen: Screen, on: Element, right = 0, down = 0) {
  const [x, y] = [Number(on.getAttribute("cx")), Number(on.getAttribute("cy"))];
  await act(async () => void map(screen).dispatchEvent(new MouseEvent("click", { bubbles: true, clientX: LEFT + x * ZOOM + right, clientY: TOP + y * ZOOM + down })));
}
const me = (screen: Screen) => map(screen).querySelector(".region-pack-here")!;
const town = (screen: Screen, name: string) => [...map(screen).querySelectorAll(".region-pack-town")].find((g) => g.textContent === name)!.querySelector("circle")!;

test("opened, the area round the rider is picked and outlined: one press of Download has it", async () => {
  const { now, list, store } = await phone();
  const screen = await render(<Popout list={list} fetcher={now.fetcher} store={store} />);
  assert.deepEqual(card(screen), ["West | 18 MB", "Download"]);
  assert.ok(outlined(screen));
  assert.equal(under(screen), "Tap where you ride.");
  assert.equal(document.activeElement?.tagName, "H2", "Enter at once downloads nothing");
  assert.equal(screen.all("button", /^Download/).length, 1, "no list open at first");
  const get = cardButton(screen);
  get.focus();
  await click(get);
  await settle();
  assert.deepEqual(card(screen), ["West | On this phone · 18 MB", "Delete"]);
  assert.equal(document.activeElement, get, "the focus stays on the card's button");
  assert.equal(screen.get("status").textContent, "Kept on this phone.");
  assert.deepEqual(rowsOf(screen, /On this phone: 18 MB/), ["West 18 MB"]);
  assert.ok(map(screen).querySelector(".kept")!.getAttribute("d"));
});

test("a tap picks the area whose middle is nearest, the same spot again the next one, then the first; never a long route", async () => {
  const { now, list, store } = await phone();
  // Between the two, in the squares both have.
  const between: LonLat = [-76.93, 38.9];
  const screen = await render(<Popout list={list} fetcher={now.fetcher} store={store} here={between} />);
  assert.deepEqual(card(screen)[0], "West | 18 MB");
  const west = outlined(screen);
  await tapAt(screen, me(screen));
  assert.equal(card(screen)[0], "West | 18 MB", "the first tap at home keeps home");
  assert.equal(under(screen), "Tap again for East.");
  await tapAt(screen, me(screen), 9, -9);
  assert.equal(card(screen)[0], "East | 18 MB");
  assert.notEqual(outlined(screen), west);
  assert.equal(under(screen), "Tap again for West.");
  await tapAt(screen, me(screen));
  assert.equal(card(screen)[0], "West | 18 MB");
  // Another spot, East's alone: Baltimore.
  await tapAt(screen, town(screen, "Baltimore"));
  assert.equal(card(screen)[0], "East | 18 MB");
  assert.equal(under(screen), "");
});

test("a tap beside the ground is on it; one well off says there is no map there, the card staying", async () => {
  const { now, list, store } = await phone();
  const screen = await render(<Popout list={list} fetcher={now.fetcher} store={store} />);
  await tapAt(screen, me(screen), -5000, 0);
  assert.equal(under(screen), "No map there yet.");
  assert.equal(card(screen)[0], "West | 18 MB");
  const right = Math.max(...[...map(screen).querySelector(".ground")!.getAttribute("d")!.matchAll(/([\d.]+),/g)].map((m) => Number(m[1])));
  await tapAt(screen, me(screen), (right - Number(me(screen).getAttribute("cx"))) * ZOOM + 15);
  assert.equal(card(screen)[0], "East | 18 MB");
});

test("with no place known nothing is picked until a tap; a place outside every map the same", async () => {
  const { now, list, store } = await phone();
  for (const here of [null, [-60, 30] as LonLat]) {
    const screen = await render(<Popout list={list} fetcher={now.fetcher} store={store} here={here} />);
    assert.deepEqual(card(screen), []);
    assert.equal(outlined(screen), "");
    assert.equal(under(screen), "Tap where you ride.");
    await tapAt(screen, town(screen, "Baltimore"));
    assert.equal(card(screen)[0], "East | 18 MB");
    await screen.unmount();
  }
});

test("the keyboard's way: All areas opens, a row's name shows it on the map, its button downloads it", async () => {
  const { now, list, store } = await phone();
  const screen = await render(<Popout list={list} fetcher={now.fetcher} store={store} />);
  const west = outlined(screen);
  const all = screen.button("All areas");
  assert.equal(all.getAttribute("aria-expanded"), "false");
  assert.equal(screen.button("Long routes").getAttribute("aria-expanded"), "false");
  await click(all);
  assert.equal(all.getAttribute("aria-expanded"), "true");
  assert.deepEqual(rowsOf(screen, /All areas/), ["West 18 MB", "East 18 MB", "Southwest Florida 2 MB"], "the nearest first");
  assert.equal(screen.button("West 18 MB").getAttribute("aria-pressed"), "true");
  await click(screen.button("East 18 MB"));
  assert.equal(screen.button("East 18 MB").getAttribute("aria-pressed"), "true");
  assert.equal(screen.button("West 18 MB").getAttribute("aria-pressed"), "false");
  assert.notEqual(outlined(screen), west);
  assert.equal(card(screen)[0], "East | 18 MB");
  const get = screen.container.querySelector<HTMLElement>('[data-focus="areas:east"]')!;
  assert.equal(get.getAttribute("aria-label"), "Download East");
  get.focus();
  await click(get);
  await settle();
  assert.equal(document.activeElement, get);
  assert.equal(get.getAttribute("aria-label"), "Delete East");
  await click(screen.button("Long routes"));
  assert.deepEqual(rowsOf(screen, /Long routes/), ["Trail 4 MB more"]);
});

test("a map that overlaps a kept one downloads only what it adds; one wholly here has nothing to download", async () => {
  const { now, list, store, keep } = await phone();
  await keep("west");
  const screen = await render(<Popout list={list} fetcher={now.fetcher} store={store} here={[-76.7, 38.9]} />);
  // East: 9 squares, 3 of them West's.
  assert.deepEqual(card(screen), ["East | 12 MB more", "Download"]);
  now.asked.length = 0;
  await click(cardButton(screen));
  await settle();
  assert.equal(now.asked.length, 6);
  assert.deepEqual(rowsOf(screen, /On this phone: 30 MB/), ["West 18 MB", "East 18 MB"]);
  await click(screen.button("Long routes"));
  assert.deepEqual(rowsOf(screen, /Long routes/), ["Trail Already on this phone"]);
  assert.equal(screen.all("button", "Download Trail").length, 0);
});

test("a download shows how far it is in the card and the row, and says only its start and its end", async () => {
  const { now, list, store } = await phone();
  const screen = await render(<Popout list={list} fetcher={now.fetcher} store={store} />);
  await click(screen.button("All areas"));
  // Let through one at a time.
  const waiting: (() => void)[] = [];
  const inner = store.put;
  store.put = async (key, bytes) => {
    await new Promise<void>((go) => waiting.push(go));
    return inner(key, bytes);
  };
  const said: string[] = [];
  const status = screen.get("status");
  const note = () => {
    if (status.textContent !== said.at(-1)) said.push(status.textContent!);
  };
  await click(cardButton(screen));
  note();
  assert.equal(cardButton(screen).getAttribute("aria-disabled"), "true");
  const lines: string[] = [];
  for (let i = 0; i < 9; i++) {
    await act(async () => {
      while (!waiting.length) await new Promise((r) => setTimeout(r, 1));
      lines.push(card(screen)[0]);
      assert.equal(rowsOf(screen, /All areas/)[0], card(screen)[0].replace(" | ", " "));
      waiting.shift()!();
      await new Promise((r) => setTimeout(r, 8));
    });
    note();
    if (i === 3) assert.match(screen.container.querySelector<HTMLElement>(".region-pack-card .region-pack-bar span")!.style.width, /^44\.4%$/);
  }
  await settle();
  note();
  assert.deepEqual(lines, [0, 2, 4, 6, 8, 10, 12, 14, 16].map((mb) => `West | ${mb} of 18 MB`));
  assert.deepEqual(said, ["Downloading…", "Kept on this phone."]);
  assert.equal(screen.container.querySelector(".region-pack-bar"), null);
});

test("a download cut short says so where it was pressed, asks for less the next time, and goes on from there", async () => {
  const { now, list, store } = await phone();
  now.failing = (id) => id === "-308_157";
  const screen = await render(<Popout list={list} fetcher={now.fetcher} store={store} />);
  await click(cardButton(screen));
  await settle();
  assert.equal(card(screen)[0], "West | Could not download it. Try again with a signal.");
  assert.match(screen.get("status").textContent!, /Could not download it/);
  now.failing = null;
  now.asked.length = 0;
  await click(cardButton(screen));
  await settle();
  assert.ok(now.asked.length > 0 && now.asked.length < 9, `${now.asked.length} asked for again`);
  assert.deepEqual(card(screen)[1], "Delete");
});

test("rebuilt maps: Update in the card and Update all, at the size of the squares that changed", async () => {
  const { now, store, keep } = await phone();
  await keep("west");
  await keep("east");
  const cut = cutSquares(madeNetwork(60, 50));
  now.files = filesOf({ ...cut, "-308_155": { ...cut["-308_155"], names: cut["-308_155"].names.map((n) => `${n} new`) } });
  now.list = listing(now.files, [EAST, WEST], "20261230T000000Z", sizes);
  const next = (await fetchPackList(now.fetcher)) as PackList;
  const screen = await render(<Popout list={next} fetcher={now.fetcher} store={store} />);
  assert.deepEqual(card(screen), ["West | Older map", "Update"]);
  assert.equal(cardButton(screen).getAttribute("aria-label"), "Update West (2 MB)");
  assert.deepEqual(rowsOf(screen, /On this phone/), ["West Older map", "East Older map"]);
  now.asked.length = 0;
  const all = screen.button("Update all (2 MB)");
  all.focus();
  await click(all);
  await settle();
  assert.deepEqual(now.asked, ["-308_155"]);
  assert.match(document.activeElement!.textContent!, /^On this phone/, "the button went: the focus on the list's heading, where Enter deletes nothing");
  assert.match(screen.text(), /Map of Dec 30, 2026/);
});

test("the rides' map is one row with what it takes of its limit; deleted, the other maps' squares stay", async () => {
  const { now, list, store, keep } = await phone();
  await keep("west");
  assert.equal(await addRide([[-77.1, 38.87], [-76.6, 38.87]], now.fetcher, store), "kept");
  assert.equal(await addRide([[-77.1, 38.87], [-76.45, 38.9]], now.fetcher, store), "kept");
  const screen = await render(<Popout list={list} fetcher={now.fetcher} store={store} />);
  assert.deepEqual(rowsOf(screen, /On this phone: 22 MB/), ["West 18 MB", "Along your rides 4 of 250 MB"]);
  await click(screen.button(/^Along your rides/));
  assert.deepEqual(card(screen), ["Along your rides | 4 of 250 MB", "Delete"]);
  const del = screen.container.querySelector<HTMLElement>('[data-focus="kept:rides"]')!;
  assert.equal(del.getAttribute("aria-label"), "Delete Along your rides");
  del.focus();
  await click(del);
  await settle();
  assert.equal(screen.all("button", /Along your rides/).length, 0);
  assert.equal(card(screen)[0], "West | On this phone · 18 MB", "back to home's");
  assert.equal(store.bytes.size, WEST.squares.length);
  assert.match(document.activeElement!.textContent!, /^On this phone/);
});

test("maps for planned rides: off at first, a switch and a limit; lowered, the oldest go at once", async () => {
  const big = Object.fromEntries(IDS.map((id) => [id, 60 * MB]));
  const { now, list, store } = await phone(undefined, FILES, big);
  const screen = await render(<Popout list={list} fetcher={now.fetcher} store={store} />);
  const auto = screen.get("switch", "Add maps for rides I plan");
  assert.equal(auto.getAttribute("aria-checked"), "false");
  assert.equal(screen.all("combobox", /./).length, 0);
  await click(auto);
  assert.equal(auto.getAttribute("aria-checked"), "true");
  const limit = screen.get("combobox", /^Keep up to/) as HTMLSelectElement;
  assert.deepEqual([...limit.options].map((o) => o.textContent), ["100 MB", "250 MB", "500 MB", "1 GB"]);
  assert.equal(limit.value, "250");
  await act(async () => void (await addRide([[-77.45, 38.87], [-77.05, 38.87]], now.fetcher, store)));
  await screen.unmount();
  const again = await render(<Popout list={list} fetcher={now.fetcher} store={store} />);
  assert.equal(again.get("switch", "Add maps for rides I plan").getAttribute("aria-checked"), "true", "remembered");
  assert.deepEqual(rowsOf(again, /On this phone/), ["Along your rides 120 of 250 MB"]);
  const choose = async (mb: string) => {
    const select = again.get("combobox", /^Keep up to/) as HTMLSelectElement;
    await act(async () => {
      select.value = mb;
      select.dispatchEvent(new Event("change", { bubbles: true }));
    });
    await settle();
  };
  await choose("1024");
  assert.deepEqual(rowsOf(again, /On this phone/), ["Along your rides 120 MB of 1 GB"]);
  await choose("100");
  assert.deepEqual(rowsOf(again, /On this phone: 60 MB/), ["Along your rides 60 of 100 MB"]);
  assert.equal(store.bytes.size, 1);
  await setRideMaps({ auto: false, limitMb: 250 }, store);
});

test("an earlier server's whole packs: no switch for planned rides, which could add nothing, though it was left on; the limit stays with a kept rides' map", async () => {
  const pack = { id: "dc-nova", name: "Washington and Northern Virginia", bytes: 29 * MB, sha256: "a".repeat(64), url: "/offline-packs/packs-20261225T141750Z/dc-nova.json.gz" };
  const old = (await fetchPackList((async () => Response.json({ build_id: "20261225T141750Z", level_factor: [1], packs: [pack] })) as typeof fetch)) as PackList;
  const { now, list, store } = await phone([EAST, WEST]);
  await setRideMaps({ auto: true, limitMb: 250 }, store);
  const screen = await render(<Popout list={old} fetcher={now.fetcher} store={store} />);
  assert.ok(screen.button("All areas"), "the packs are still on offer");
  assert.equal(screen.all("switch", /./).length, 0);
  assert.equal(screen.all("combobox", /^Keep up to/).length, 0);
  assert.doesNotMatch(screen.container.textContent!, /Wi-Fi/);
  await screen.unmount();
  // With squares listed it is there, as left.
  const newer = await render(<Popout list={list} fetcher={now.fetcher} store={store} />);
  assert.equal(newer.get("switch", "Add maps for rides I plan").getAttribute("aria-checked"), "true");
  await newer.unmount();
  assert.equal(await addRide([[-77.2, 38.9], [-76.9, 38.9]], now.fetcher, store), "kept");
  const kept = await render(<Popout list={old} fetcher={now.fetcher} store={store} />);
  assert.equal(kept.all("switch", /./).length, 0);
  assert.ok(kept.get("combobox", /^Keep up to/));
});

test("no signal: the kept maps on the map and in the list, to look at and delete", async () => {
  const { now, store, keep } = await phone();
  await keep("west");
  const screen = await render(<Popout list={null} fetcher={now.fetcher} store={store} />);
  assert.deepEqual(rowsOf(screen, /On this phone: 18 MB/), ["West 18 MB"]);
  assert.equal(under(screen), "Needs a signal to list the maps.");
  assert.deepEqual(card(screen), ["West | On this phone · 18 MB", "Delete"]);
  assert.equal(screen.all("button", /All areas|Long routes|^Download/).length, 0);
});

test("from Virginia to Maine: opened on what is near, Show all and back; a row far off is brought into view", async () => {
  const maps = (JSON.parse(readFileSync(new URL("../../src/core/offline_maps.json", import.meta.url), "utf8")) as { maps: NamedMap[] }).maps;
  assert.equal(maps.length, 40);
  const all = Object.fromEntries([...new Set(maps.flatMap((m) => m.squares))].map((id, i) => [id, new Uint8Array([i % 251, i >> 8])]));
  const { now, list, store } = await phone(maps, all, Object.fromEntries(Object.keys(all).map((id, i) => [id, 200_000 + ((i * 7919) % 1_400_000)])));
  const screen = await render(<Popout list={list} fetcher={now.fetcher} store={store} />);
  const towns = () => [...map(screen).querySelectorAll(".region-pack-town")].map((g) => g.textContent);
  assert.equal(card(screen)[0].split(" | ")[0], "Washington");
  assert.ok(towns().includes("Baltimore") && !towns().includes("Boston"), towns().join());
  await click(screen.button("Show all"));
  assert.ok(towns().includes("Boston") && !towns().includes("Fort Myers"));
  await tapAt(screen, town(screen, "Boston"));
  assert.equal(card(screen)[0].split(" | ")[0], "Boston");
  await click(screen.button("Near you"));
  assert.ok(!towns().includes("Boston"));
  await click(screen.button("All areas"));
  assert.equal(rowsOf(screen, /All areas/).length, 30);
  await click(screen.button(/^Vermont/));
  assert.ok(towns().includes("Burlington") && towns().includes("Washington"));
  await click(screen.button(/^Southwest Florida/));
  assert.ok(towns().includes("Fort Myers") && !towns().includes("Washington"), "far off: alone");
  await click(screen.button("Show all"));
  assert.ok(towns().includes("Boston"));
});

test("a rider in Southwest Florida opens on it", async () => {
  const { now, list, store } = await phone([EAST, WEST, { ...FAR, squares: ["-327_106", "-328_106"] }], { ...FILES, "-327_106": new Uint8Array([1]), "-328_106": new Uint8Array([2]) });
  const screen = await render(<Popout list={list} fetcher={now.fetcher} store={store} here={[-81.7, 26.6]} />);
  assert.match(card(screen)[0], /^Southwest Florida/);
  assert.ok(town(screen, "Fort Myers"));
});
