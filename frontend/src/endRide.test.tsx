/** End ride, as the rider meets it: a slide until arrived, then Done. The summary after it: goLeaveRoute.test.tsx. */
import { test } from "node:test";
import assert from "node:assert/strict";
import { act } from "react";
import { click, press, render, type } from "./testSupport/render.ts";
import { RideMode, SLIDE_TO_END_HINT } from "./RideMode.tsx";
import { startDials } from "./lib/dials.ts";
import { readRidePrefs } from "./lib/rideOutput.ts";
import { statsStart } from "./lib/rideStats.ts";
import { RideSummaryCard } from "./RideSummaryCard.tsx";

type Props = Parameters<typeof RideMode>[0];
type LonLat = [number, number];
const M = 111_195;
const at = (m: number): LonLat => [-77.05, 38.9 + m / M];
const ROUTE = { geometry: { type: "LineString", coordinates: [at(0), at(400)] }, distance_m: 400, duration_s: 100, preset: "default", stress_spans: [], description: [], steps: [] };

async function riding(over: Partial<Props> = {}) {
  let send: ((p: unknown) => void) | null = null;
  let stopped = 0;
  const ends: unknown[][] = [];
  const geo = { isSecureContext: true, geolocation: { watchPosition: (ok: (p: unknown) => void) => ((send = ok), 1), clearWatch: () => void (stopped += 1), getCurrentPosition: () => {} } };
  const screen = await render(
    <RideMode
      route={ROUTE as never}
      points={[at(0), at(400)]}
      loop={false}
      preset="default"
      dials={startDials("default")}
      prefs={{ ...readRidePrefs(null), output: "neither" }}
      onPrefs={() => {}}
      follow
      onFollow={() => {}}
      headingUp={false}
      onHeadingUp={() => {}}
      textSize="normal"
      onTextSize={() => {}}
      onView={() => {}}
      onEnd={(...args: unknown[]) => void ends.push(args)}
      geoEnv={geo as never}
      {...over}
    />,
  );
  let clock = Date.now();
  const fix = (m: number) =>
    act(async () => {
      clock += 1000;
      send!({ coords: { longitude: at(m)[0], latitude: at(m)[1], accuracy: 5, speed: 5, heading: 0 }, timestamp: clock });
    });
  return { screen, ends, fix, stopped: () => stopped, slides: () => [...screen.container.querySelectorAll<HTMLInputElement>(".ride-slide-range")] };
}

test("riding, End ride is a slide: a tap on it springs back and says how, letting go short of the end too, and the arrows to its end end the ride", async () => {
  const r = await riding();
  await r.fix(0);
  assert.equal(r.screen.all("heading", /^Ride mode/).length, 1);
  assert.equal(r.screen.all("button", /Done|^End ride/).length, 0, "nothing one tap ends");
  const [slide, ...more] = r.slides();
  assert.equal(more.length, 0, "one End control");
  assert.equal(slide.getAttribute("aria-label"), "End ride: slide to end");
  assert.match(slide.parentElement!.textContent!, /^Slide to end/);
  const pointer = (name: string) => act(async () => void slide.dispatchEvent(new window.PointerEvent(name, { bubbles: true }) as unknown as Event));
  // A tap in the middle jumps the range there.
  await pointer("pointerdown");
  await type(slide, "50");
  await pointer("pointerup");
  assert.equal(slide.value, "0");
  assert.ok(r.screen.text().includes(SLIDE_TO_END_HINT));
  // Slid part way and let go.
  await pointer("pointerdown");
  await type(slide, "25");
  assert.equal(slide.value, "25");
  await pointer("pointerup");
  assert.equal(slide.value, "0");
  // A key that moves nothing does not let the next tap through.
  await press(slide, "a");
  await type(slide, "100");
  assert.equal(slide.value, "0");
  assert.deepEqual([r.ends.length, r.stopped()], [0, 0]);
  for (const to of ["25", "50", "75", "100"]) {
    await press(slide, "ArrowRight");
    await type(slide, to);
  }
  assert.equal(r.ends.length, 1);
  assert.equal(r.stopped(), 1, "the location is no longer read");
});

test("arrived, End ride is Done, still named End ride, and one tap ends the ride", async () => {
  const r = await riding();
  for (let m = 0; m <= 395; m += 5) await r.fix(m);
  assert.equal(r.slides().length, 0);
  await click(r.screen.button("Done: End ride"));
  assert.equal(r.ends.length, 1);
});

test("on foot it ends a walk, on a Run a run", async () => {
  for (const [preset, name] of [["walk", "End walk"], ["run", "End run"]] as const) {
    const r = await riding({ route: { ...ROUTE, preset } as never, preset: preset as never, trip: { onFoot: { coordinates: ROUTE.geometry.coordinates, turns: [], to: null }, approach: null, finish: null, departure: null, rest: null, asPlanned: true } as never });
    assert.equal(r.slides()[0].getAttribute("aria-label"), `${name}: slide to end`);
    await r.screen.unmount();
  }
});

test("the summary leads with where, how far and how long, the chart and stress folded under Details; its figures are a tab stop only where they scroll", async () => {
  const stats = { ...statsStart(0), distanceM: 1609.344, movingMs: 600_000, stressM: { 1: 1609 }, elevation: [{ atM: 0, m: 10 }, { atM: 1609, m: 30 }] };
  const card = <RideSummaryCard stats={stats as never} endedAt={600_000} destination="Union Station" onDone={() => {}} onUndo={() => {}} onReports={() => {}} />;
  const height = Object.getOwnPropertyDescriptor(Element.prototype, "scrollHeight");
  for (const tall of [false, true]) {
    Object.defineProperty(Element.prototype, "scrollHeight", { configurable: true, get: () => (tall ? 900 : 0) });
    try {
      const screen = await render(card);
      const body = screen.container.querySelector(".ride-summary-body")!;
      assert.match(body.firstElementChild!.textContent!, /^Union Station · 1\.0 mi.* · 10 min/);
      const details = body.querySelector("details")!;
      assert.equal(details.open, false);
      assert.equal(details.querySelector("summary")!.textContent, "Details");
      assert.match(details.querySelector("svg")!.getAttribute("aria-label")!, /^Elevation along the ride\. Lowest .*Highest /);
      assert.ok(details.querySelector(".stress-bar"));
      assert.deepEqual([body.getAttribute("role"), body.getAttribute("tabindex")], tall ? ["group", "0"] : [null, null]);
      assert.ok(!body.contains(screen.button("Done")) && !body.contains(screen.button("Keep riding")), "always in view, outside what scrolls");
      await screen.unmount();
    } finally {
      if (height) Object.defineProperty(Element.prototype, "scrollHeight", height);
      else delete (Element.prototype as { scrollHeight?: unknown }).scrollHeight;
    }
  }
});
