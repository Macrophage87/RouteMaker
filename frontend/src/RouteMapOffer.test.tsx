// A planned route's own map for no signal, offered above Start (RouteMapOffer.tsx), as the rider sees it.
import { beforeEach, test } from "node:test";
import assert from "node:assert/strict";
import { act, useRef } from "react";
import { click, render } from "./testSupport/render.ts";
import { cutSquares, filesOf, listing, madeNetwork, memoryStore, squareServer } from "./testSupport/squareMaps.ts";
import { RouteMapOffer } from "./RouteMapOffer.tsx";
import type { LonLat } from "./lib/geo.ts";
import { downloads, forgetPackList, keptPacks, type PackStore } from "./lib/regionPack.ts";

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
      <RouteMapOffer line={line} place="Union Market" after={start} fetcher={fetcher} store={store ?? memoryStore()} />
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

test("one line and Add: said politely, no focus taken; added, it is kept under the route's name and not offered again", async () => {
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
  assert.deepEqual(keptPacks().map((k) => [k.name, k.kind]), [["Route to Union Market", "route"]]);
  assert.equal(document.activeElement, screen.button("Close"), "Add went: the focus on Close");
  await click(screen.button("Close"));
  assert.equal(document.activeElement, screen.button("Start ride"));
  await screen.rerender(<Route line={[...LINE]} fetcher={now.fetcher} store={store} />);
  await settle();
  assert.equal(screen.text(), "Start ride");
  assert.equal(now.lists, 1, "the list asked for once");
});

test("closed, it is not offered again for that ground; another route is", async () => {
  const now = squareServer({ files: FILES, list: listed() });
  const screen = await render(<Route fetcher={now.fetcher} />);
  await settle();
  await click(screen.button("Close"));
  await screen.rerender(<Route line={LINE.map(([lon, lat]) => [lon, lat + 0.001])} fetcher={now.fetcher} />);
  await settle();
  assert.equal(screen.text(), "Start ride");
  await screen.rerender(<Route line={[[-77.4, 38.87], [-77.3, 38.87]]} fetcher={now.fetcher} />);
  await settle();
  assert.match(screen.text(), /Map for no signal along this route: 6 MB/);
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
  assert.deepEqual(keptPacks().map((k) => k.name), ["Route to Union Market"]);
});

for (const { why, line, list, on } of [
  { why: "with no signal", line: LINE, list: listed(), on: false },
  { why: "where the server lists whole packs", line: LINE, list: { build_id: "x", level_factor: [1], packs: [] }, on: true },
  { why: "where the map has none of the route's squares", line: [[-70, 41], [-70.1, 41]] as LonLat[], list: listed(), on: true },
]) {
  test(`nothing is offered ${why}`, async () => {
    online(on);
    const now = squareServer({ files: FILES, list });
    const screen = await render(<Route line={line} fetcher={now.fetcher} />);
    await settle();
    assert.equal(screen.text(), "Start ride");
    assert.equal(now.lists, on ? 1 : 0);
  });
}
