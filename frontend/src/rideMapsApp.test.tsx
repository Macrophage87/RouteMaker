/** The maps for no signal along planned rides, turned on, in the whole App: a route left on screen, started or saved has its own. */
import "./testSupport/browserStorage.ts";
import { test } from "node:test";
import assert from "node:assert/strict";
import { openApp, plannedRoute, type Page } from "./testSupport/openApp.ts";
import { click } from "./testSupport/render.ts";
import { cutSquares, filesOf, listing, madeNetwork, squareServer } from "./testSupport/squareMaps.ts";
import { RIDE_MAPS_AFTER_MS } from "./useRideMaps.ts";

const FILES = filesOf(cutSquares(madeNetwork(60, 50)));
const server = squareServer({ files: FILES, list: listing(FILES, []) });
const LINK = "#p=-77.10000,38.87000;-77.09000,38.88000&preset=default&v=2";
const SAVED = { id: 7, name: "Mine", source: "plan", distance_m: 5000, preset: "default", created_at: "2026-12-01T00:00:00Z", updated_at: "2026-12-01T00:00:00Z", tags: [], fixed: false, archived_at: null };

// The wait on screen: a moment, or as good as never.
let onScreenMs = 1e6;
const real = globalThis.setTimeout;
globalThis.setTimeout = ((run: () => void, ms?: number, ...rest: []) => real(run, ms === RIDE_MAPS_AFTER_MS ? onScreenMs : ms, ...rest)) as typeof setTimeout;

const tap = async (page: Page, name: string | RegExp) => click(await page.until(() => page.all("button", name)[0]));
const kept = () => JSON.parse(localStorage.getItem("routemaker.regionPacks") ?? "[]").flatMap((k: { squares: object }) => Object.keys(k.squares));

async function planned(signedIn = false) {
  const page = await openApp({
    mode: signedIn ? "plan" : "go",
    hash: LINK,
    stored: { "routemaker.regionPackRides": JSON.stringify({ auto: true, limitMb: 250 }) },
    answer: (path, body: any) => {
      if (/^\/(api\/offline\/packs|offline-packs)/.test(path)) return server.fetcher(path);
      // Empty: the route's own map is kept without them all being tried again.
      if (/^\/(tiles|basemap)/.test(path)) return new Response(new Uint8Array(1));
      if (path === "/api/me") return { signed_in: signedIn };
      if (path === "/api/me/routes") return body ? SAVED : { routes: [] };
      return path === "/api/route" ? plannedRoute(body.points) : null;
    },
  });
  sessionStorage.setItem("routemaker.start-on-computer", "yes");
  await page.until(() => page.all("button", "Start ride")[0]);
  await page.wait(300);
  return page;
}

for (const { how, signedIn, act } of [
  { how: "left on screen", act: null },
  { how: "started", act: (page: Page) => tap(page, "Start ride") },
  { how: "saved on the phone", act: (page: Page) => tap(page, "Save route") },
  {
    how: "saved to My routes",
    signedIn: true,
    act: async (page: Page) => {
      await tap(page, "Save route");
      await tap(page, "Save");
    },
  },
]) {
  test(`${how}: its map is kept`, async () => {
    onScreenMs = act ? 1e6 : 400;
    const page = await planned(signedIn);
    if (act) {
      assert.deepEqual(kept(), [], "not before");
      await act(page);
    }
    const has = () => kept().length > 0;
    // Saved on the phone, the base map is asked for again for some 11 seconds first.
    await page.until(has).catch(() => page.until(has));
    assert.deepEqual(kept(), ["-309_155"]);
    await page.unmount();
  });
}

test("a ride resumed while its plan gets no answer holds the squares along its own line", async () => {
  onScreenMs = 1e6;
  const first = await planned();
  await tap(first, "Start ride");
  const left = await first.until(() => localStorage.getItem("routemaker.ride-left"));
  await first.unmount();
  const page = await openApp({
    mode: "go",
    hash: LINK,
    stored: {
      "routemaker.ride-left": left,
      "routemaker.regionPacks": JSON.stringify([{ id: "rides", name: "Along your rides", buildId: "b", bytes: 5, sha256: "", levelFactor: [1], key: "rides", kind: "rides", squares: { "-309_155": [5, "a".repeat(64)] } }]),
    },
    answer: (path) => (path === "/api/me" ? { signed_in: false } : /^\/(tiles|basemap)/.test(path) ? new Response(new Uint8Array(1)) : null),
  });
  sessionStorage.setItem("routemaker.start-on-computer", "yes");
  await tap(page, /Resume/);
  const used = await page.until(() => localStorage.getItem("routemaker.regionPackRidesUsed"));
  assert.ok(JSON.parse(used)["-309_155"] > 0);
  await page.unmount();
});

test("a route planned on the phone with no signal is not also called the last route", async () => {
  onScreenMs = 400;
  const first = await planned();
  await first.until(() => kept().length > 0);
  const maps = localStorage.getItem("routemaker.regionPacks")!;
  await first.unmount();
  onScreenMs = 1e6;
  Object.defineProperty(navigator, "onLine", { configurable: true, value: false });
  try {
    const page = await openApp({
      mode: "go",
      // Not the route saved above, whose kept answer would show instead.
      hash: LINK.replace("-77.09000", "-77.09100"),
      stored: { "routemaker.regionPacks": maps },
      answer: () => {
        throw new TypeError("Failed to fetch");
      },
    });
    await page.until(() => /Offline route, planned on this phone/.test(page.container.textContent!));
    assert.doesNotMatch(page.container.textContent!, /showing your last route/);
    await page.unmount();
  } finally {
    delete (navigator as { onLine?: boolean }).onLine;
  }
});
