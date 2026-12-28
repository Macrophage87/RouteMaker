/** The docks on the map (BikeshareDocks.tsx) over a stand-in map: when a ride, whose map moves at every fix, asks for them. */
import { test, type TestContext } from "node:test";
import assert from "node:assert/strict";
import { act } from "react";
import { render } from "./testSupport/render.ts";
import { Point } from "maplibre-gl";
import { BikeshareDocksOverlay } from "./BikeshareDocks.tsx";
import { stopLayers } from "./app/mapOverlay.ts";
import { DOCK_CLUSTERS, KNOWN_OPERATORS, SYSTEMS_SOURCE, SYSTEM_LABELS } from "./lib/bikeshareDocks.ts";

const CABI = { operator: "cabi", name: "Capital Bikeshare", lon: -77.07, lat: 38.9, stations: 883, bikes: 6045, counts: "live" };

/** The overlay over a view of about 350 by 780 m; `fixes` moves it 6 m a second, and answers how many times it asked. */
async function docksOn(t: TestContext, riding: boolean, up = true, zoom = 16) {
  t.mock.timers.enable({ apis: ["setTimeout", "setInterval"] });
  // happy-dom's window has timers of its own.
  for (const name of ["setTimeout", "setInterval", "clearTimeout", "clearInterval"] as const) t.mock.method(window, name, (...args: unknown[]) => (globalThis[name] as (...a: unknown[]) => unknown)(...args));
  const realFetch = globalThis.fetch;
  const asked: string[] = [];
  const paths: string[] = [];
  globalThis.fetch = (async (input: unknown) => {
    const url = new URL(String(input), "http://localhost/");
    asked.push(url.searchParams.get("bbox")!);
    paths.push(url.pathname);
    if (url.pathname.endsWith("/systems") && up) return new Response(JSON.stringify({ systems: [CABI] }));
    const answer = { availability: "live", as_of: null, docks: [], free_bikes: [], operators: [], credit: [] };
    return new Response(up ? JSON.stringify(answer) : "{}", { status: up ? 200 : 503 });
  }) as typeof fetch;
  let south = 38.9;
  const moved = new Set<() => void>();
  const drawn = new Map<string, unknown>();
  const taps = new Map<string, (event: unknown) => void>();
  const container = document.createElement("div");
  document.body.appendChild(container);
  Object.defineProperties(container, { clientWidth: { value: 390 }, clientHeight: { value: 844 } });
  const own: Record<string, unknown> = {
    on: (type: string, run: (() => void) | string, tap?: (event: unknown) => void) => {
      if (type === "moveend") moved.add(run as () => void);
      if (type === "click" && tap) taps.set(run as string, tap);
    },
    getSource: (id: string) => ({ setData: (data: unknown) => void drawn.set(id, data) }),
    getZoom: () => zoom,
    getBounds: () => ({ getWest: () => -77.002, getSouth: () => south, getEast: () => -76.998, getNorth: () => south + 0.007 }),
    hasImage: () => true,
    getContainer: () => container,
    getCanvas: () => container,
    getCanvasContainer: () => container,
    _canvasContainer: container,
    project: () => new Point(195, 422),
    _getUIString: () => "Close popup",
    _camera: { transform: { getCoveringTilesDetailsProvider: () => ({ allowWorldCopies: () => false }), locationToScreenPoint: () => new Point(195, 422), width: 390, height: 844 } },
    unproject: ([x, y]: [number, number]) => ({ lng: -77.2 + x / 1000, lat: south + (844 - y) / 1000 }),
  };
  const map = new Proxy(own, { get: (it, name) => (name === "then" ? undefined : (it[name as string] ?? (() => undefined))) });
  const settle = () => act(async () => void (await new Promise((done) => setImmediate(done))));
  await render(
    <BikeshareDocksOverlay active getMap={() => map as never} ask={["cabi"]} operators={KNOWN_OPERATORS} pixelRatio={1} riding={riding} onReport={() => undefined} />,
  );
  await settle();
  return {
    asked,
    paths,
    drawn,
    card: () => container.querySelector(".maplibregl-popup"),
    /** A finger on a service's name, some way off the name's own place. */
    async tapName(operator: string) {
      taps.get(SYSTEM_LABELS)!({ features: [{ properties: { operator } }], lngLat: { lng: -76, lat: 38 } });
      await act(async () => void (await import("./app/bikeshareCard.ts")));
      await settle();
    },
    zoomTo: (to: number) => void (zoom = to),
    async fixes(n: number) {
      const before = asked.length;
      for (let i = 0; i < n; i++) {
        south += 6 / 111_300;
        moved.forEach((run) => run());
        t.mock.timers.tick(1000);
        await settle();
      }
      return asked.length - before;
    },
    done: () => {
      globalThis.fetch = realFetch;
      container.remove();
    },
  };
}

test("a ride asks for the docks past the view and then once a minute, not at every fix", async (t) => {
  const page = await docksOn(t, true);
  try {
    const [w, s, e, n] = page.asked[0].split(",").map(Number);
    assert.ok(w <= -77.005 && e >= -76.995 && s <= 38.894 && n >= 38.913, page.asked[0]);
    assert.equal(await page.fixes(50), 0);
    assert.ok((await page.fixes(130)) <= 3);
  } finally {
    page.done();
  }
});

test("docks that could not be had in a ride wait for the minute's ask", async (t) => {
  const page = await docksOn(t, true, false);
  try {
    assert.equal(await page.fixes(50), 0);
    assert.equal(await page.fixes(15), 1);
  } finally {
    page.done();
  }
});

test("off the bike the docks asked for are the view's own, again after each move", async (t) => {
  const page = await docksOn(t, false);
  try {
    assert.equal(page.asked[0], "-77.002,38.9,-76.998,38.907");
    assert.equal(await page.fixes(3), 3);
  } finally {
    page.done();
  }
});

for (const riding of [false, true]) {
  test(`zoomed out the services are asked for, not the docks (${riding ? "in a ride" : "planning"})`, async (t) => {
    const page = await docksOn(t, riding, true, 11.5);
    try {
      assert.deepEqual(page.paths, ["/api/bikeshare/systems"]);
      assert.ok(stopLayers.has(SYSTEM_LABELS) && stopLayers.has(DOCK_CLUSTERS), "a press on one places no point");
      const { features } = page.drawn.get(SYSTEMS_SOURCE) as { features: Array<{ properties: Record<string, unknown>; geometry: { coordinates: number[] } }> };
      assert.deepEqual([features[0].properties.name, features[0].properties.counts], ["Capital Bikeshare", "883 stations · 6,045 bikes"]);
      assert.equal(await page.fixes(3), riding ? 0 : 3);
      page.zoomTo(12.5);
      await page.fixes(1);
      assert.equal(page.paths.at(-1), "/api/bikeshare/docks", "zoomed in: the docks at once");
    } finally {
      page.done();
    }
  });
}

test("a tap on a service's name opens its card, which goes once the docks take over", async (t) => {
  const page = await docksOn(t, false, true, 11.5);
  try {
    await page.tapName("cabi");
    const text = page.card()?.textContent ?? "";
    assert.match(text, /Capital Bikeshare.*883 stations · 6,045 bikes.*Live bike counts.*Get the Capital Bikeshare app.*See docks/);
    page.zoomTo(12.5);
    await page.fixes(1);
    assert.equal(page.card(), null);
  } finally {
    page.done();
  }
});
