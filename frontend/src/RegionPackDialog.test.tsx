// Settings' Maps for no signal with maps made of squares, as the rider sees it: what covers here first, what each map
// would add, and a route's own map. An earlier server's whole packs: RegionPackSetting.test.tsx.
import { beforeEach, test } from "node:test";
import assert from "node:assert/strict";
import { act, useState } from "react";
import { click, render, type Screen } from "./testSupport/render.ts";
import { cutSquares, filesOf, listing, madeNetwork, memoryStore, squareServer, type Files, type NamedMap } from "./testSupport/squareMaps.ts";
import { RegionPackDialog } from "./RegionPackDialog.tsx";
import type { LonLat } from "./lib/geo.ts";
import { downloadPack, downloads, fetchPackList, keptPacks, routeMap, type PackList, type PackStore } from "./lib/regionPack.ts";

beforeEach(() => localStorage.clear());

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

async function phone(maps: NamedMap[] = [EAST, WEST, FAR, TRAIL], files: Files = FILES) {
  const now = squareServer({ files, list: listing(files, maps, "20261225T000000Z", sizes) });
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
/** Each group shown: its heading, and its rows as they read. */
const groups = (screen: Screen) =>
  [...screen.container.querySelectorAll(".region-pack-list")].filter((ul) => !ul.closest("[hidden]")).map((ul) => {
    const before = ul.previousElementSibling;
    return [before?.tagName === "H3" ? before.textContent : "", ...[...ul.children].map((li) => li.querySelector(".region-pack-words")!.textContent)];
  });

test("the maps that cover here come first, then the long routes, the rest behind More areas; no Download all", async () => {
  const { now, list, store } = await phone([EAST, WEST, FAR, TRAIL]);
  const screen = await render(<Popout list={list} fetcher={now.fetcher} store={store} />);
  // Here is square -309_155: West's, not East's or Trail's.
  assert.deepEqual(groups(screen), [["Here", "West18 MB"], ["Long routes", "Trail10 MB"]]);
  assert.equal(screen.all("button", /Download all|Update all|Delete all/).length, 0);
  const more = screen.button("More areas");
  assert.equal(more.getAttribute("aria-expanded"), "false");
  await click(more);
  assert.equal(more.getAttribute("aria-expanded"), "true");
  assert.deepEqual(groups(screen).at(-1), ["", "East18 MB", "Southwest Florida2 MB"]);
});

test("at most five cover here; with no place known, or none covering it, every area is listed", async () => {
  const many = Array.from({ length: 7 }, (_, i) => ({ ...WEST, id: `w${i}`, name: `West ${i}` }));
  const { now, list, store } = await phone([...many, TRAIL]);
  const screen = await render(<Popout list={list} fetcher={now.fetcher} store={store} />);
  assert.equal(groups(screen)[0].length, 6);
  await screen.unmount();
  const nowhere = await render(<Popout list={list} fetcher={now.fetcher} store={store} here={null} />);
  assert.deepEqual(groups(nowhere).map((g) => [g[0], g.length - 1]), [["Long routes", 1], ["More areas", 7]]);
});

test("a map that overlaps a kept one says what it would add, and its row stays put with the focus once it is in", async () => {
  const { now, list, store, keep } = await phone();
  await keep("west");
  const screen = await render(<Popout list={list} fetcher={now.fetcher} store={store} here={[-76.7, 38.9]} />);
  assert.match(screen.text(), /On this phone: 18 MB/);
  // East: 9 squares, 3 of them West's. Trail: 5, 3 of them West's.
  assert.deepEqual(groups(screen), [["On this phone", "WestOn this phone · 18 MB"], ["Here", "East12 MB more"], ["Long routes", "Trail4 MB more"]]);
  now.asked.length = 0;
  const get = screen.button("Download East");
  get.focus();
  await click(get);
  await settle();
  assert.equal(now.asked.length, 6);
  assert.match(screen.text(), /Kept on this phone\./);
  assert.match(screen.text(), /On this phone: 30 MB/);
  assert.equal(document.activeElement, screen.button("Delete East"));
  assert.deepEqual(groups(screen).slice(1), [["Here", "EastOn this phone · 18 MB"], ["Long routes", "TrailAlready on this phone"]]);
});

test("a download cut short says so, asks for less the next time, and goes on from there", async () => {
  const { now, list, store } = await phone();
  now.failing = (id) => id === "-308_157";
  const screen = await render(<Popout list={list} fetcher={now.fetcher} store={store} />);
  await click(screen.button("Download West"));
  await settle();
  assert.match(screen.container.querySelector('[role="status"]')!.textContent!, /Could not download it/);
  const left = Number(/West(\d+) MB more/.exec(groups(screen)[0].join())?.[1]);
  assert.ok(left > 0 && left < 18, `${left} MB more`);
  now.failing = null;
  now.asked.length = 0;
  await click(screen.button("Download West"));
  await settle();
  assert.equal(now.asked.length, left / 2);
  assert.ok(screen.button("Delete West"));
});

test("a rebuilt map: Update and Update all at the size of the squares that changed", async () => {
  const { now, list, store, keep } = await phone();
  await keep("west");
  await keep("east");
  const cut = cutSquares(madeNetwork(60, 50));
  now.files = filesOf({ ...cut, "-308_155": { ...cut["-308_155"], names: cut["-308_155"].names.map((n) => `${n} new`) } });
  now.list = listing(now.files, [EAST, WEST], "20261230T000000Z", sizes);
  const next = (await fetchPackList(now.fetcher)) as PackList;
  void list;
  const screen = await render(<Popout list={next} fetcher={now.fetcher} store={store} />);
  assert.deepEqual(groups(screen), [["On this phone", "EastOlder map", "WestOlder map"]]);
  assert.ok(screen.button("Update West (2 MB)"));
  now.asked.length = 0;
  const all = screen.button("Update all (2 MB)");
  all.focus();
  await click(all);
  await settle();
  assert.deepEqual(now.asked, ["-308_155"]);
  assert.equal(document.activeElement, screen.button("Delete all"));
  assert.match(screen.text(), /Map of Dec 30, 2026/);
});

test("a route's own map is listed under its name and can be deleted, the squares of other maps staying", async () => {
  const { now, list, store, keep } = await phone();
  await keep("west");
  const route = routeMap([[-77.1, 38.87], [-76.6, 38.87]], "Route to Union Market", list)!;
  assert.equal(await downloadPack(route, list, now.fetcher, store), "kept");
  const screen = await render(<Popout list={list} fetcher={now.fetcher} store={store} />);
  assert.ok(groups(screen)[0].some((row) => row?.startsWith("Route to Union MarketOn this phone")));
  const before = store.bytes.size;
  await click(screen.button("Delete Route to Union Market"));
  await settle();
  assert.equal(screen.all("button", "Delete Route to Union Market").length, 0);
  assert.ok(store.bytes.size < before && store.bytes.size === WEST.squares.length);
  assert.notEqual(document.activeElement, document.body);
});

test("no signal: the kept maps, and a map of their ground", async () => {
  const { now, store, keep } = await phone();
  await keep("west");
  const screen = await render(<Popout list={null} fetcher={now.fetcher} store={store} />);
  assert.deepEqual(groups(screen), [["", "WestOn this phone · 18 MB"]]);
  assert.ok(screen.get("img", "Map of the areas"));
  assert.match(screen.text(), /Needs a signal to list the maps/);
});

test("the row focused or pressed is the one outlined on the map", async () => {
  const { now, list, store } = await phone();
  const screen = await render(<Popout list={list} fetcher={now.fetcher} store={store} />);
  const outlined = () => screen.container.querySelector(".region-pack-map .shown")?.getAttribute("d") ?? "";
  assert.equal(outlined(), "");
  await act(async () => screen.button("Download West").focus());
  const west = outlined();
  await act(async () => screen.button("Download Trail").focus());
  assert.ok(west && outlined() && outlined() !== west);
});
