// Maps for no signal added by themselves along the rides planned (useRideMaps.ts, lib/regionPack.ts keepAlong): a rider
// with the setting on looks at routes, starts one, and rides; what is on the phone after.
import { beforeEach, test, type TestContext } from "node:test";
import assert from "node:assert/strict";
import { act } from "react";
import { render } from "./testSupport/render.ts";
import { cutSquares, filesOf, listing, madeNetwork, squareServer } from "./testSupport/squareMaps.ts";
import type { LonLat } from "./lib/geo.ts";
import { downloads, forgetPackList, keptPacks, setRideMaps } from "./lib/regionPack.ts";
import { keepRideMaps, rideMapsCode, useRideMaps } from "./useRideMaps.ts";

const FILES = filesOf(cutSquares(madeNetwork(60, 50)));
// 6 miles, in one square; and one well north of it.
const SHORT: LonLat[] = [[-77.45, 38.87], [-77.34, 38.87]];
const NORTH: LonLat[] = [[-77.45, 39.37], [-77.34, 39.37]];

/** The browser's database, as a map: only what the app asks of it. */
const bytes = new Map<string, ArrayBuffer>();
const answer = (result: unknown) => {
  const request: any = { result };
  queueMicrotask(() => request.onsuccess?.());
  return request;
};
(globalThis as any).indexedDB = {
  open: () =>
    answer({
      transaction: () => {
        const tx: any = {
          objectStore: () => ({
            put: (value: ArrayBuffer, key: string) => (bytes.set(key, value), answer(key)),
            get: (key: string) => answer(bytes.get(key)),
            delete: (key: string) => (bytes.delete(key), answer(undefined)),
            getAllKeys: () => answer([...bytes.keys()]),
          }),
        };
        setTimeout(() => tx.oncomplete?.(), 0);
        return tx;
      },
    }),
};

let server: ReturnType<typeof squareServer>;
const connect = (type: string | undefined) => Object.defineProperty(navigator, "connection", { configurable: true, value: type && { type } });
const turnOn = (auto: boolean) => localStorage.setItem("routemaker.regionPackRides", JSON.stringify({ auto, limitMb: 250 }));
beforeEach(async () => {
  // The last test's ride, ended as its screen went.
  await settle();
  localStorage.clear();
  bytes.clear();
  forgetPackList();
  connect("wifi");
  server = squareServer({ files: FILES, list: listing(FILES, []) });
  globalThis.fetch = server.fetcher;
});

function Planner({ line, riding = false, ridden = riding ? line : null }: { line: LonLat[] | null; riding?: boolean; ridden?: LonLat[] | null }) {
  useRideMaps(line, riding, ridden);
  return null;
}
// The page's own timer, whatever a test mocks.
const realTimeout = globalThis.setTimeout;
/** Until nothing is left to do, however slow the machine: counted in turns of the event loop, never in time. */
const settle = () =>
  act(async () => {
    // What the hook asked for before this has begun once this has the code.
    await rideMapsCode();
    for (let quiet = 0; quiet < 10; quiet++) {
      await new Promise((r) => realTimeout(r, 0));
      if (downloads().active) quiet = 0;
    }
  });
const wait = async (context: TestContext, ms: number) => {
  // The timers a download waits on are real again.
  await act(async () => (context.mock.timers.tick(ms), context.mock.timers.reset()));
  await settle();
};
const kept = () => keptPacks().flatMap((k) => Object.keys(k.squares ?? {}));

test("a route on screen 15 seconds has its map, however short; one passed over sooner does not", async (context) => {
  turnOn(true);
  context.mock.timers.enable({ apis: ["setTimeout"] });
  const screen = await render(<Planner line={NORTH} />);
  await act(async () => context.mock.timers.tick(14_000));
  await screen.rerender(<Planner line={SHORT} />);
  await act(async () => context.mock.timers.tick(14_000));
  assert.equal(server.lists, 0);
  await wait(context, 1_500);
  assert.deepEqual(kept(), ["-310_155"]);
  assert.equal(bytes.size, 1);
});

test("Start has it at once; Save too", async () => {
  turnOn(true);
  const screen = await render(<Planner line={SHORT} />);
  await screen.rerender(<Planner line={SHORT} riding />);
  await settle();
  assert.deepEqual(kept(), ["-310_155"]);
  // Another line while riding: nothing is fetched for it.
  await screen.rerender(<Planner line={NORTH} riding />);
  await settle();
  assert.deepEqual(kept(), ["-310_155"]);
  keepRideMaps(NORTH);
  await settle();
  assert.ok(kept().includes("-310_157"));
});

test("a route shown 15 seconds during a ride has none fetched; the ridden one's squares are let go only after the ride", async (context) => {
  turnOn(true);
  const screen = await render(<Planner line={SHORT} riding />);
  await settle();
  context.mock.timers.enable({ apis: ["setTimeout"] });
  await screen.rerender(<Planner line={NORTH} riding />);
  await wait(context, 16_000);
  assert.deepEqual(kept(), ["-310_155"]);
  // A limit it is over, as the ride goes on and as it ends.
  const pool = JSON.parse(localStorage.getItem("routemaker.regionPacks")!);
  pool[0].squares["-310_155"][0] = 300 * 1024 * 1024;
  localStorage.setItem("routemaker.regionPacks", JSON.stringify(pool));
  await setRideMaps({ auto: true, limitMb: 100 });
  assert.deepEqual(kept(), ["-310_155"]);
  await screen.rerender(<Planner line={SHORT} />);
  await settle();
  assert.deepEqual(kept(), []);
});

for (const { why, auto, type } of [
  { why: "turned off, as it is at first", auto: false, type: "wifi" },
  { why: "on mobile data", auto: true, type: "cellular" },
]) {
  test(`${why}: nothing is downloaded by itself; a start notes the kept squares it uses`, async () => {
    turnOn(auto);
    connect(type);
    localStorage.setItem("routemaker.regionPacks", JSON.stringify([{ id: "rides", name: "Along your rides", buildId: "b", bytes: 5, sha256: "", levelFactor: [1], key: "rides", kind: "rides", squares: { "-310_155": [5, "a".repeat(64)], "-310_157": [5, "b".repeat(64)] } }]));
    const screen = await render(<Planner line={SHORT} riding />);
    await settle();
    await screen.unmount();
    assert.deepEqual([server.lists, server.asked.length], [0, 0]);
    const used = JSON.parse(localStorage.getItem("routemaker.regionPackRidesUsed")!) as Record<string, number>;
    assert.ok(used["-310_155"] > 0 && used["-310_157"] === 0);
  });
}

for (const { why, first } of [
  { why: "comes only after the ride began (resumed, the plan not answered)", first: null },
  { why: "changes in the ride (a re-plan, the next leg)", first: NORTH },
]) {
  test(`the ridden line ${why}: its squares are held until the ride ends, whatever plan is on screen`, async () => {
    turnOn(true);
    connect("cellular");
    localStorage.setItem("routemaker.regionPacks", JSON.stringify([{ id: "rides", name: "Along your rides", buildId: "b", bytes: 300 * 1024 * 1024, sha256: "", levelFactor: [1], key: "rides", kind: "rides", squares: { "-310_155": [300 * 1024 * 1024, "a".repeat(64)] } }]));
    const screen = await render(<Planner line={null} riding ridden={first} />);
    await screen.rerender(<Planner line={null} riding ridden={SHORT} />);
    await settle();
    assert.ok(JSON.parse(localStorage.getItem("routemaker.regionPackRidesUsed")!)["-310_155"] > 0);
    await setRideMaps({ auto: true, limitMb: 100 });
    assert.deepEqual(kept(), ["-310_155"]);
    await screen.rerender(<Planner line={null} />);
    await settle();
    assert.deepEqual(kept(), []);
  });
}
