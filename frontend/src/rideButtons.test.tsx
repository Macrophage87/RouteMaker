// The ride's side buttons as the rider sees them (Stephen 2026-12-27: "Simplicity should be the default, unless people
// are intentionally going down the rabbit hole"): few in view, the rest in More, live sharing never hidden while on.
import { test } from "node:test";
import assert from "node:assert/strict";
import { act, type ComponentProps } from "react";
import { click, press, render } from "./testSupport/render.ts";
import { RIDE_MORE_NAME, RideMode } from "./RideMode.tsx";
import type { RouteResponse } from "./lib/api.ts";
import { startDials } from "./lib/dials.ts";
import type { LonLat } from "./lib/geo.ts";
import { railLeastPx } from "./lib/railFit.ts";
import { readRidePrefs } from "./lib/rideOutput.ts";
import { setTopoLines, topoLinesOn } from "./lib/topoLines.ts";

const LINE: LonLat[] = Array.from({ length: 50 }, (_, i) => [-77.05 + i * 0.0005, 38.9]);
const ROUTE = { geometry: { type: "LineString", coordinates: LINE }, distance_m: 2150, duration_s: 500, preset: "default", stress_spans: [{ from_m: 0, to_m: 2150, tier: 2, facility: null }], description: [], steps: [] } as unknown as RouteResponse;
const noWatch = { isSecureContext: true, geolocation: { watchPosition: () => 1, clearWatch: () => {}, getCurrentPosition: () => {} } };
const noop = () => {};
const ride = (over: Partial<ComponentProps<typeof RideMode>> = {}) => (
  <div className="app">
    <RideMode route={ROUTE} points={[LINE[0], LINE[LINE.length - 1]]} loop={false} preset="default" dials={startDials("default")} prefs={readRidePrefs(null)} onPrefs={noop} follow onFollow={noop}
      headingUp={false} onHeadingUp={noop} textSize="normal" onTextSize={noop} onView={noop} onEnd={noop} geoEnv={noWatch as never} {...over} />
  </div>
);
type Screen = Awaited<ReturnType<typeof render>>;
const words = (buttons: Iterable<Element>) => [...buttons].map((b) => b.querySelector(".ride-word")?.textContent ?? b.textContent);
const inRail = (screen: Screen) => words(screen.container.querySelectorAll(".ride-rail > button, .ride-rail > .ride-pop > button"));
const inMore = (screen: Screen) => words(screen.container.querySelectorAll(".ride-more-bubbles button"));
const LIVE = ".broadcast-hold";

test("Text and Share live are in More, first, and a press there does it and closes More", async () => {
  let shared = 0;
  const sizes: string[] = [];
  const screen = await render(ride({ onBroadcast: async () => ((shared += 1), ""), onTextSize: (size) => void sizes.push(size) }));
  assert.ok(!inRail(screen).includes("Text") && !inRail(screen).includes("Share live"), inRail(screen).join());
  assert.deepEqual(inMore(screen).slice(0, 2), ["Text", "Share live"]);
  assert.ok(!inMore(screen).includes("Topo"));
  const more = screen.get("button", RIDE_MORE_NAME);
  await click(more);
  await click(screen.button("Large text"));
  assert.deepEqual(sizes, ["large"]);
  await press(more, "t");
  assert.deepEqual(sizes, ["large", "large"], "T works with More closed");
  assert.equal(more.getAttribute("aria-expanded"), "false");
  await click(more);
  await click(screen.button(/^Share live/));
  assert.equal(shared, 1);
  assert.equal(more.getAttribute("aria-expanded"), "false");
});

for (const [who, on] of [["the leader's", { broadcasting: true }], ["a follower's", { passingOn: true }]] as const) {
  test(`while the ride is shared live, ${who} Share live stays beside the map, lit, with the riders' count`, async () => {
    const screen = await render(ride({ onBroadcast: async () => "", ...on, riders: 3 }));
    assert.ok(inRail(screen).includes("Share live"));
    assert.ok(!inMore(screen).includes("Share live"));
    const live = screen.container.querySelector(LIVE)!;
    assert.ok(live.classList.contains("ride-round-on"));
    assert.match(live.getAttribute("aria-label") ?? "", /^Share live: .*3 riders/);
    // Sharing over: back in More.
    await screen.rerender(ride({ onBroadcast: async () => "" }));
    assert.ok(!inRail(screen).includes("Share live") && inMore(screen).includes("Share live"));
  });
}

test("with no room for Share live beside the map, More itself shows the ride is shared", async () => {
  const proto = window.HTMLElement.prototype;
  const offset = Object.getOwnPropertyDescriptor(proto, "offsetHeight");
  Object.defineProperty(proto, "offsetHeight", { configurable: true, get: () => 44 });
  Object.defineProperty(proto, "clientHeight", { configurable: true, get: () => railLeastPx(1) });
  try {
    const screen = await render(ride({ onBroadcast: async () => "", broadcasting: true, riders: 3 }));
    assert.ok(inMore(screen).includes("Share live"));
    const more = screen.container.querySelector(".ride-settings-button")!;
    assert.ok(more.classList.contains("ride-round-on"));
    assert.match(more.getAttribute("aria-label") ?? "", /^More: .*Share live: on\..*3 riders/);
  } finally {
    if (offset) Object.defineProperty(proto, "offsetHeight", offset);
    delete (proto as { clientHeight?: number }).clientHeight;
  }
});

test("Topo lines are a switch in Ride settings, on only once the server has them, the reason under it if not", async () => {
  const realFetch = globalThis.fetch;
  let topo: () => Promise<unknown> = async () => { throw new Error("offline"); };
  globalThis.fetch = (async (url: string) => (/topo|contour/.test(String(url)) ? topo() : { ok: false, json: async () => ({}) })) as typeof fetch;
  setTopoLines(false, { remember: false });
  try {
    const screen = await render(ride());
    await click(screen.get("button", RIDE_MORE_NAME));
    await click(screen.button("Ride settings"));
    const row = () => screen.container.querySelector<HTMLElement>(".ride-settings-dialog .ride-topo")!;
    const turn = async () => {
      await click(row().querySelector<HTMLButtonElement>("[role=switch]")!);
      await act(async () => void (await new Promise((resolve) => setTimeout(resolve, 20))));
    };
    const on = () => row().querySelector("[role=switch]")!.getAttribute("aria-checked");
    await turn();
    assert.equal(on(), "false");
    assert.match(row().textContent ?? "", /Topo lines need a connection\./);
    topo = async () => ({ ok: false });
    await turn();
    assert.match(row().textContent ?? "", /Topo lines are not available on this server yet\./);
    // Opened again, the old reason is gone.
    await click(screen.button("Done"));
    await click(screen.button("Ride settings"));
    assert.equal(row().querySelector(".hint"), null);
    topo = async () => ({ ok: true });
    await turn();
    assert.equal(on(), "true");
    assert.equal(topoLinesOn(), true, "the same switch as Map layers'");
    assert.equal(row().querySelector(".hint"), null);
    await turn();
    assert.equal(on(), "false");
  } finally {
    setTopoLines(false, { remember: false });
    globalThis.fetch = realFetch;
  }
});
