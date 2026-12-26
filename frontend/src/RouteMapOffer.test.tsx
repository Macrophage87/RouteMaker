// A planned route's own map for no signal, offered above Start (RouteMapOffer.tsx), as the rider sees it.
import { beforeEach, test } from "node:test";
import assert from "node:assert/strict";
import { act, useRef } from "react";
import { click, render } from "./testSupport/render.ts";
import { cutSquares, filesOf, listing, madeNetwork, memoryStore, squareServer } from "./testSupport/squareMaps.ts";
import { RegionPackSetting } from "./RegionPackSetting.tsx";
import { RouteMapOffer } from "./RouteMapOffer.tsx";
import type { LonLat } from "./lib/geo.ts";
import { downloads, forgetPackList, keptPacks, setRideMaps, type PackStore } from "./lib/regionPack.ts";

const MB = 1024 * 1024;
const FILES = filesOf(cutSquares(madeNetwork(60, 50)));
const sizes = Object.fromEntries(Object.keys(FILES).map((id) => [id, 6 * MB]));
const listed = () => listing(FILES, [{ id: "west", name: "West", squares: Object.keys(FILES) }], undefined, sizes);
// Through three squares, well inside their edges north and south.
const LINE: LonLat[] = [[-77.1, 38.87], [-76.9, 38.87], [-76.6, 38.87]];
const online = (yes: boolean) => Object.defineProperty(navigator, "onLine", { configurable: true, value: yes });

beforeEach(() => {
  localStorage.clear();
  forgetPackList();
  online(true);
});

function Route({ line = LINE, fetcher, store }: { line?: LonLat[]; fetcher: typeof fetch; store?: PackStore }) {
  const start = useRef<HTMLButtonElement>(null);
  return (
    <div>
      <RouteMapOffer line={line} after={start} fetcher={fetcher} store={store ?? memoryStore()} />
      <button type="button" ref={start}>
        Start ride
      </button>
    </div>
  );
}
const settle = () =>
  act(async () => {
    await new Promise((r) => setTimeout(r, 10));
    while (downloads().active) await new Promise((r) => setTimeout(r, 1));
    await new Promise((r) => setTimeout(r, 10));
  });

test("one line and Add: said politely, no focus taken; added, its squares are under Along your rides and it is not offered again", async () => {
  const now = squareServer({ files: FILES, list: listed() });
  const store = memoryStore();
  const screen = await render(<Route fetcher={now.fetcher} store={store} />);
  await settle();
  const status = screen.container.querySelector('[role="status"]')!;
  assert.equal(status.textContent, "Map for no signal along this route: 18 MB");
  assert.equal(document.activeElement, document.body);
  assert.equal(now.asked.length, 0, "nothing downloaded unasked");
  const add = screen.button("Add");
  add.focus();
  await click(add);
  await settle();
  assert.equal(status.textContent, "Kept on this phone.");
  assert.equal(now.asked.length, 3);
  assert.deepEqual(keptPacks().map((k) => [k.name, Object.keys(k.squares!).length]), [["Along your rides", 3]]);
  assert.equal(document.activeElement, screen.button("Close"), "Add went: the focus on Close");
  await click(screen.button("Close"));
  assert.equal(document.activeElement, screen.button("Start ride"));
  await screen.rerender(<Route line={[...LINE]} fetcher={now.fetcher} store={store} />);
  await settle();
  assert.equal(screen.text(), "Start ride");
  assert.equal(now.lists, 1, "the list asked for once");
});

test("Settings' line for the maps and the offer ask for the list once between them, whichever comes first", async () => {
  const real = globalThis.fetch;
  try {
    for (const offerFirst of [true, false]) {
      forgetPackList();
      const now = squareServer({ files: FILES, list: listed() });
      globalThis.fetch = now.fetcher;
      const parts = [<Route key="offer" fetcher={now.fetcher} />, <RegionPackSetting key="setting" idBase="maps" />];
      const screen = await render(<div>{offerFirst ? parts[0] : parts[1]}</div>);
      await settle();
      await screen.rerender(<div>{parts}</div>);
      await settle();
      assert.ok(screen.button("Add"));
      assert.equal(now.lists, 1);
      await screen.unmount();
    }
  } finally {
    globalThis.fetch = real;
  }
});

test("closed, it is not offered again for that ground; another route is", async () => {
  const now = squareServer({ files: FILES, list: listed() });
  const screen = await render(<Route fetcher={now.fetcher} />);
  await settle();
  await click(screen.button("Close"));
  await screen.rerender(<Route line={LINE.map(([lon, lat]) => [lon, lat + 0.001])} fetcher={now.fetcher} />);
  await settle();
  assert.equal(screen.text(), "Start ride");
  await screen.rerender(<Route line={[[-77.45, 38.87], [-77.26, 38.87]]} fetcher={now.fetcher} />);
  await settle();
  assert.match(screen.text(), /Map for no signal along this route: 12 MB/);
});

/** Three routes about 21 miles long, each through other squares. */
const ROUTES: LonLat[][] = [38.8, 39.05, 39.3].map((lat) => [[-77.4, lat], [-77.0, lat]]);

test("closed on three routes with none added, it is not offered again; an Add starts the count over", async () => {
  const now = squareServer({ files: FILES, list: listed() });
  const store = memoryStore();
  const screen = await render(<Route line={ROUTES[0]} fetcher={now.fetcher} store={store} />);
  const show = async (line: LonLat[]) => {
    await screen.rerender(<Route line={line} fetcher={now.fetcher} store={store} />);
    await settle();
  };
  await settle();
  await click(screen.button("Close"));
  await show(ROUTES[1]);
  await click(screen.button("Close"));
  // The third: added, and its line closed after, which is no refusal.
  await show(ROUTES[2]);
  await click(screen.button("Add"));
  await settle();
  await click(screen.button("Close"));
  for (const end of [[-76.7, 38.8], [-76.5, 38.8], [-76.9, 39.1]] as LonLat[]) {
    await show([[-77.4, 38.8], end]);
    await click(screen.button("Close"));
  }
  await show([[-77.4, 39.05], [-76.5, 39.05]]);
  assert.equal(screen.text(), "Start ride");
  assert.deepEqual(keptPacks().length, 1);
});

test("another route planned while the first one's map downloads: its own offer after, never the first one's Kept", async () => {
  const now = squareServer({ files: FILES, list: listed() });
  const store = memoryStore();
  let go!: () => void;
  const wait = new Promise<void>((r) => (go = r));
  const inner = store.put;
  store.put = async (key, bytes) => (await wait, inner(key, bytes));
  const screen = await render(<Route line={ROUTES[0]} fetcher={now.fetcher} store={store} />);
  await settle();
  await click(screen.button("Add"));
  assert.match(screen.text(), /Downloading/);
  await screen.rerender(<Route line={ROUTES[2]} fetcher={now.fetcher} store={store} />);
  assert.equal(screen.text(), "Start ride");
  go();
  await settle();
  assert.match(screen.text(), /Map for no signal along this route: 18 MBAddStart/);
  assert.equal(screen.button("Add").getAttribute("aria-disabled"), null);
  assert.deepEqual(keptPacks().map((k) => k.name), ["Along your rides"]);
});

test("turned on in Settings: on Wi-Fi nothing is asked; on mobile data, or an iPhone, it still is", async () => {
  const now = squareServer({ files: FILES, list: listed() });
  await setRideMaps({ auto: true, limitMb: 250 }, memoryStore());
  const screen = await render(<Route fetcher={now.fetcher} />);
  await settle();
  assert.equal(screen.text(), "Start ride");
  await screen.unmount();
  for (const [connection, agent] of [[{ type: "cellular" }, "Mozilla/5.0 (Linux; Android 16)"], [undefined, "Mozilla/5.0 (iPhone; CPU iPhone OS 26_0 like Mac OS X)"]] as const) {
    Object.defineProperty(navigator, "connection", { configurable: true, value: connection });
    const agentWas = navigator.userAgent;
    Object.defineProperty(navigator, "userAgent", { configurable: true, value: agent });
    const asked = await render(<Route fetcher={now.fetcher} />);
    await settle();
    assert.match(asked.text(), /Map for no signal along this route/);
    await asked.unmount();
    Object.defineProperty(navigator, "userAgent", { configurable: true, value: agentWas });
    Object.defineProperty(navigator, "connection", { configurable: true, value: undefined });
  }
});

test("a download that fails says so and Add tries again", async () => {
  const now = squareServer({ files: FILES, list: listed() });
  const screen = await render(<Route fetcher={now.fetcher} />);
  await settle();
  now.failing = () => true;
  await click(screen.button("Add"));
  await settle();
  assert.match(screen.text(), /Could not download it\. Try again with a signal\./);
  now.failing = null;
  await click(screen.button("Add"));
  await settle();
  assert.match(screen.text(), /Kept on this phone\./);
});

test("left for the ride while it downloads, the map still comes in", async () => {
  const now = squareServer({ files: FILES, list: listed() });
  const screen = await render(<Route fetcher={now.fetcher} />);
  await settle();
  await click(screen.button("Add"));
  await screen.unmount();
  await settle();
  assert.deepEqual(keptPacks().map((k) => k.name), ["Along your rides"]);
});

for (const { why, line, list, on, asks = on ? 1 : 0 } of [
  { why: "with no signal", line: LINE, list: listed(), on: false },
  { why: "where the server lists whole packs", line: LINE, list: { build_id: "x", level_factor: [1], packs: [] }, on: true },
  { why: "for a route under 10 miles", line: [[-77.4, 38.87], [-77.22, 38.87]] as LonLat[], list: listed(), on: true, asks: 0 },
  { why: "where the map has none of the route's squares", line: [[-70, 41], [-70.3, 41]] as LonLat[], list: listed(), on: true },
]) {
  test(`nothing is offered ${why}`, async () => {
    online(on);
    const now = squareServer({ files: FILES, list });
    const screen = await render(<Route line={line} fetcher={now.fetcher} />);
    await settle();
    assert.equal(screen.text(), "Start ride");
    assert.equal(now.lists, asks);
  });
}

test("a route over the limit is never said to be kept: how much of it is", async () => {
  // 45 MB a square: 100 MB holds two of its three.
  const big = Object.fromEntries(Object.keys(FILES).map((id) => [id, 45 * MB]));
  const now = squareServer({ files: FILES, list: listing(FILES, [], undefined, big) });
  const store = memoryStore();
  await setRideMaps({ auto: false, limitMb: 100 }, store);
  const screen = await render(<Route fetcher={now.fetcher} store={store} />);
  await settle();
  screen.button("Add").focus();
  await click(screen.button("Add"));
  await settle();
  assert.equal(Object.keys(keptPacks()[0].squares!).length, 2);
  assert.equal(screen.get("status").textContent, "On this phone: 90 of 135 MB");
  assert.equal(document.activeElement, screen.button("Close"));
  await click(screen.button("Close"));
  assert.equal(screen.text(), "Start ride");
});
